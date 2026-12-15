"""S3 선택과 집계, 계보의 경계 검증."""
import copy
import pytest
from experiments import s3_stage1 as s


def make_row(scenario, policy, seed, selected=None, payload=160):
    comp = scenario in s.COMPOSITIONS
    labels = (f'p1-vo{s.COMPOSITIONS[scenario][0]}-be{s.COMPOSITIONS[scenario][1]}',) if comp else s.phase_labels(scenario)
    phases = [dict(label=x, start_us=1_000_000 if i == 0 else i*6_000_000,
                   end_us=18_000_000 if comp else (i+1)*6_000_000, kpi_sta_ids=list(range(1,s.COMPOSITIONS[scenario if comp else s.PHASE_COMPOSITIONS[scenario][i]][0]+1))) for i,x in enumerate(labels)]
    k = {x: dict(worst_vo_p95_us=110 if policy == 'P1star' else 100,
                 be_txops=80 if policy == 'P1star' else 100,
                 be_txops_sta=40 if policy == 'P1star' else 50,
                 be_txops_ap=40 if policy == 'P1star' else 50,
                 vo_drops_retry=0, vo_drops_lifetime=0) for x in labels}
    actions = {}
    if policy == 'P2':
        actions = {i: selected['p2_by_composition'][c] for i,c in zip((1,6,12),s.PHASE_COMPOSITIONS[scenario])}
    elif policy != 'P0':
        actions = {1: selected['p1star_by_scenario'][scenario] if policy == 'P1star' else policy}
    decisions=[]
    effective=s.parse_combo_label(s.CANDIDATES["M4"])
    for i in range(18):
        action = {'kind':'param', **s.jsonable(s.ParamAction(pedca=s.parse_combo_label(s.CANDIDATES[actions[i]])).to_dict())} if i in actions else None
        if action is not None: effective=action['pedca']
        decisions.append(dict(window=i,start_us=i*1_000_000,end_us=(i+1)*1_000_000,action=action,applied=action is not None,rejection=None,
                              obs=None if i == 0 else {'num_active_pedca':4},
                              info=None if i == 0 else {'bss_params':[{'pedca':effective}]}))
    return dict(vo_msdu_bytes=payload,vo_flow={'msdu_bytes':payload,'split_bytes':1500},scenario=scenario,policy=policy,seed=seed,episode_us=18_000_000,window_us=1_000_000,num_windows=18,
                wall_s=0,started_utc='2026-10-29T00:00:00+00:00',finished_utc='2026-10-29T00:00:01+00:00',hostname='test',fingerprint='a'*64,phase_kpi=k,phases=phases,kpi={'worst_vo_p95_us':None if scenario == 'vo4_be12' else 100},
                window_vo_samples=[{str(i):[110 if policy == "P1star" else 100] for i in range(1,13)} for _ in range(18)],decisions=decisions,
                config_summary=dict(num_sta_total=24,num_vo_total=12,seed=seed,seed_was_given=True),source_sha256={},plan_sha256='b'*64)


def test_plan_round_trip(tmp_path):
    p=tmp_path/'plan.json'; digest=s.create_plan(p)
    assert s.verify_plan(p)==digest
    value=s.read_json(p); value['selection_runs']=149; s.atomic_json(p,value)
    with pytest.raises(ValueError): s.verify_plan(p)


def test_selection_and_gate():
    rows={key:make_row(*key) for key in s.axes('selection')}
    assert len(rows)==150
    for row in rows.values(): s.validate_row(row,'selection')
    selected=s.select(rows,'b'*64)
    assert set(selected['p2_by_composition'].values())=={'M1'}
    ev={key:make_row(*key,selected) for key in s.axes('evaluation')}
    assert len(ev)==50
    for row in ev.values(): s.validate_row(row,'evaluation',selected)
    report=s.summarize(ev,'c'*64)
    phase=report['scenarios']['S3a']['phases'][s.phase_labels('S3a')[0]]
    assert phase['gate_pass']
    assert phase['policies']['P1star']['be']['be_txops']['loss_at_least_10pct']
    assert report['scenarios']['S3a']['policy_changes']['P2']==[0]*5
    assert phase['policies']['P1star']['per_seed_relative_regret_pct']['mean']==pytest.approx(10)
    assert report['scenarios']['S3a']['episode_worst_sta_p95_us']['P0']['mean']==100


def test_rejection_and_schedule_are_validated():
    selected={'p2_by_composition':dict.fromkeys(s.COMPOSITIONS,'M1'), 'p1star_by_scenario':dict.fromkeys(s.PHASE_COMPOSITIONS,'M1')}
    row=make_row('S3a','P2',9,selected)
    row['decisions'][6]['rejection']='bad'
    with pytest.raises(ValueError): s.validate_row(row,'evaluation',selected)
    row=make_row('S3a','P2',9,selected); row['decisions'][6]['action']=None
    with pytest.raises(ValueError): s.validate_row(row,'evaluation',selected)


def test_checkpoint_detects_mutation_and_orphan(tmp_path, monkeypatch):
    monkeypatch.setattr(s,"validate_execution",lambda *args: None)
    key=('vo4_be12','M1',1); row=make_row(*key); directory=tmp_path/'selection'; directory.mkdir()
    file=directory/s.row_file(key); s.atomic_json(file,row)
    s.atomic_json(tmp_path/'selection_manifest.json',dict(format=1,stage='selection',rows={file.name:s.file_sha(file)},source_sha256={},plan_sha256='b'*64,vo_msdu_bytes=160))
    assert len(s.checkpoint(tmp_path,'selection')[0])==1
    file.write_text('{}')
    with pytest.raises(ValueError): s.checkpoint(tmp_path,'selection')


def test_transition_uses_per_station_raw_samples():
    row=make_row('S3a','M1',1)
    for window in row['window_vo_samples'][6:8]:
        for i in range(1,13): window[str(i)]=[10]*10
    row['window_vo_samples'][6]['1']=[10]*20
    row['window_vo_samples'][7]['1']=[1000]
    row['window_vo_samples'][6]['2']=[50]*10
    row['window_vo_samples'][7]['2']=[50]*10
    assert s.transition_p95(row,6)==50
    assert s.parameter_changes([{'applied':True,'action':1},{'applied':True,'action':1},{'applied':True,'action':2}])==1
    assert s.relative([0]*5,[0]*5) is None


def test_approval_missing_fails(tmp_path):
    with pytest.raises((ValueError,FileNotFoundError)):
        s.verify_approval(tmp_path/'missing','a'*64)


def test_policy_factories_accept_actions():
    selected={'p2_by_composition':dict.fromkeys(s.COMPOSITIONS,'M1'), 'p1star_by_scenario':dict.fromkeys(s.PHASE_COMPOSITIONS,'M1')}
    for name in ('P0','M1','P1star','P2'):
        spec=s.policy(name,'S3a',selected)
        assert spec.make() is not None


def test_selector_uses_mean_of_per_seed_maximum():
    rows={key:make_row(*key) for key in s.axes('selection')}
    for (scenario, name, seed), row in rows.items():
        if scenario not in s.PHASE_COMPOSITIONS: continue
        labels=s.phase_labels(scenario)
        values=([100,300,100] if seed == 1 else [300,100,100] if seed == 2 else [100,100,100]) if name == 'M1' else ([200]*3 if name == 'M2' else [500]*3)
        for label,value in zip(labels,values): row['phase_kpi'][label]['worst_vo_p95_us']=value
    result=s.select(rows,'b'*64)
    assert result['p1star_by_scenario']=={'S3a':'M2','S3b':'M2'}
    assert result['p1star_scores']['S3a']['M1']==pytest.approx(4/3)


def test_full_lifecycle_and_resume(tmp_path, monkeypatch):
    from concurrent.futures import Future
    from types import SimpleNamespace
    calls=[]
    class Pool:
        def __init__(self, max_workers): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def submit(self, fn, task):
            calls.append(task[:3]); f=Future()
            try: f.set_result(fn(task))
            except Exception as e: f.set_exception(e)
            return f
    def fake_worker(task):
        scen,pol,seed,selected,digest,sources,payload=task
        row=make_row(scen,pol,seed,selected,payload)
        row['plan_sha256']=digest; row['source_sha256']=sources
        return row
    monkeypatch.setattr(s,'validate_execution',lambda *args: None)
    monkeypatch.setattr(s,'ProcessPoolExecutor',Pool)
    monkeypatch.setattr(s,'worker',fake_worker)
    monkeypatch.setattr(s,'source_hashes',lambda: {})
    monkeypatch.setattr(s,'committed_sources',lambda value: None)
    monkeypatch.setattr(s,'committed',lambda path: s.file_sha(path))
    monkeypatch.setattr(s,'verify_approval',lambda path, digest: {'decisions':{'gate_threshold_pct':10},'gate_scope':[160], 'absolute_ms_threshold':None})
    monkeypatch.setattr(s,'git',lambda *args: b'1'*40)
    plan=tmp_path/'plan.json'; evaluation=tmp_path/'eval.json'; out=tmp_path/'out'
    common=['--plan',str(plan),'--eval-plan',str(evaluation),'--out',str(out)]
    s.main(['plan',*common]); s.main(['select',*common])
    assert len(calls)==150 and {x[2] for x in calls}==set(s.SELECTION_SEEDS)
    s.main(['select',*common,'--resume']); assert len(calls)==150
    manifest_path=out/'msdu160'/'selection_manifest.json'; manifest=s.read_json(manifest_path)
    missing=next(iter(manifest['rows'])); del manifest['rows'][missing]
    (out/'msdu160'/'selection'/missing).unlink(); s.atomic_json(manifest_path,manifest)
    s.main(['select',*common,'--resume']); assert len(calls)==151
    s.main(['freeze-eval',*common]); s.main(['evaluate',*common])
    assert len(calls)==201 and {x[2] for x in calls[151:]}==set(s.EVAL_SEEDS)
    s.main(['evaluate',*common,'--resume']); assert len(calls)==201
    s.main(['summarize',*common]); assert (out/'msdu160'/'summary.json').is_file()
    value=s.read_json(evaluation); value['seeds']=[1]; s.atomic_json(evaluation,value)
    with pytest.raises(ValueError): s.main(['evaluate',*common,'--resume'])
    assert len(calls)==201


def test_effective_params_and_observation_guard():
    row=make_row('vo4_be12','M1',1)
    row['decisions'][3]['info']['bss_params'][0]['pedca']={'aifsn':999}
    with pytest.raises(ValueError): s.validate_row(row,'selection')
    row=make_row('vo4_be12','M1',1); row['decisions'][2]['obs']={}
    with pytest.raises(ValueError): s.validate_row(row,'selection')


def test_zero_be_reference_is_undefined():
    selected={'p2_by_composition':dict.fromkeys(s.COMPOSITIONS,'M1'), 'p1star_by_scenario':dict.fromkeys(s.PHASE_COMPOSITIONS,'M1')}
    rows={key:make_row(*key,selected) for key in s.axes('evaluation')}
    phase=s.phase_labels('S3b')[1]
    for key,row in rows.items():
        if key[0]=='S3b':
            for f in ('be_txops','be_txops_ap','be_txops_sta'): row['phase_kpi'][phase][f]=0
    result=s.summarize(rows,'c'*64)['scenarios']['S3b']['phases'][phase]['policies']['P1star']['be']['be_txops']
    assert result['relative_change_pct'] is None and result['loss_at_least_10pct'] is None


def test_resume_preflight_rejects_corruption_before_pool(tmp_path, monkeypatch):
    class ForbiddenPool:
        def __init__(self, **kwargs): pytest.fail("손상된 기록에서 워커 시작")
    monkeypatch.setattr(s,'validate_execution',lambda *args: None)
    monkeypatch.setattr(s,'ProcessPoolExecutor',ForbiddenPool)
    monkeypatch.setattr(s,'git',lambda *args: b'1'*40)
    out=tmp_path/'out'; directory=out/'selection'; directory.mkdir(parents=True)
    key=('vo4_be12','M1',1); row=make_row(*key); file=directory/s.row_file(key)
    s.atomic_json(file,row)
    manifest=dict(format=1,stage='selection',rows={file.name:s.file_sha(file)},source_sha256={},plan_sha256='b'*64,execution_git_sha='1'*40,vo_msdu_bytes=160)
    path=out/'selection_manifest.json'; s.atomic_json(path,manifest)
    with pytest.raises(ValueError): s.run_stage('selection',out,'b'*64,{'changed':'c'*64},resume=True)
    orphan=directory/'orphan.json'; orphan.write_text('{}')
    with pytest.raises(ValueError): s.run_stage('selection',out,'b'*64,{},resume=True)
    orphan.unlink(); manifest['rows'][file.name]='c'*64; s.atomic_json(path,manifest)
    with pytest.raises(ValueError): s.run_stage('selection',out,'b'*64,{},resume=True)
    assert not (out/'.selection.lock').exists()


def test_cli_approval_rejected_before_pool(tmp_path,monkeypatch):
    class ForbiddenPool:
        def __init__(self, **kwargs): pytest.fail("승인 없이 워커 시작")
    monkeypatch.setattr(s,'ProcessPoolExecutor',ForbiddenPool)
    monkeypatch.setattr(s,'committed',lambda path:s.file_sha(path))
    plan=tmp_path/'plan.json'; s.create_plan(plan)
    with pytest.raises((FileNotFoundError,ValueError)):
        s.main(['select','--plan',str(plan),'--out',str(tmp_path/'out')])


def test_s3b_factory_turns_off_be_middle_phase():
    bss=s.scenario('S3b').build(1).bss[0]
    assert bss.num_sta==24 and bss.num_vo==12
    for i in range(1,13):
        assert i not in bss.activity_windows
    for i in range(13,25):
        assert bss.activity_windows[i]==((0,6_000_000),(12_000_000,18_000_000))


def test_short_real_static_partial_vo_has_undefined_episode_kpi():
    spec=s.s3_static_intel(4,12,episode_us=200_000,window_us=100_000,warmup_windows=1,name='short')
    result=s.run_episode(spec,s.policy('M1','short'),1)
    assert s.jsonable(result.kpi)['worst_vo_p95_us'] is None
    assert result.decisions[1]['action']['pedca']==s.parse_combo_label(s.CANDIDATES['M1'])
    effective=result.decisions[1]['info']['bss_params'][0]['pedca']
    assert all(effective[k]==v for k,v in result.decisions[1]['action']['pedca'].items())
    assert isinstance(result.decisions[1]['obs']['num_active_pedca'],int)


def test_execution_commit_validates_source_and_plan(monkeypatch):
    source=b'source'; plan=b'plan'; head='1'*40
    path=s.REPO/'experiments/plans/s3_stage1/plan.json'
    manifest={'execution_git_sha':head,'source_sha256':{'pedca_sim/a.py':s.sha(source)},'plan_sha256':s.sha(plan)}
    def fake_git(*args):
        assert args[0]=='show'
        return source if args[1].endswith('pedca_sim/a.py') else plan
    monkeypatch.setattr(s,'git',fake_git)
    s.validate_execution(manifest,path)
    manifest['source_sha256']['pedca_sim/a.py']='0'*64
    with pytest.raises(ValueError): s.validate_execution(manifest,path)
    manifest['execution_git_sha']='fake'
    with pytest.raises(ValueError): s.validate_execution(manifest,path)


def test_p0_effective_default_parameters_are_checked():
    selected={'p2_by_composition':dict.fromkeys(s.COMPOSITIONS,'M1'), 'p1star_by_scenario':dict.fromkeys(s.PHASE_COMPOSITIONS,'M1')}
    row=make_row('S3a','P0',9,selected)
    s.validate_row(row,'evaluation',selected)
    row['decisions'][7]['info']['bss_params'][0]['pedca'] = dict(row['decisions'][7]['info']['bss_params'][0]['pedca'], cwmin=999)
    with pytest.raises(ValueError, match='실제 적용 파라미터 불일치'):
        s.validate_row(row,'evaluation',selected)


@pytest.mark.parametrize('payload',s.PAYLOADS)
def test_actual_scenario_flow_and_worker_inspect(payload,monkeypatch):
    from types import SimpleNamespace
    scenario=s.scenario('S3b',payload)
    cfg=scenario.build(9); flow=cfg.bss[0].vo_flows[0]
    assert (flow.msdu_bytes,flow.split_bytes)==(payload,1500)
    row=make_row('S3b','P0',9,payload=payload)
    def fake_episode(spec,pol,seed,inspect):
        inspect(SimpleNamespace(sim=SimpleNamespace(cfg=spec.build(seed))),None)
        return SimpleNamespace(**{k:row[k] for k in ('scenario','policy','seed','episode_us','window_us','num_windows','wall_s','fingerprint','kpi','phase_kpi','phases','window_vo_samples','decisions','config_summary')})
    monkeypatch.setattr(s,'run_episode',fake_episode)
    result=s.worker(('S3b','P0',9,None,'b'*64,{},payload))
    assert result['vo_flow']=={'msdu_bytes':payload,'split_bytes':1500}
    bad=copy.deepcopy(result); bad['vo_flow']['msdu_bytes']=160 if payload!=160 else 1600
    with pytest.raises(ValueError): s.validate_row(bad,'evaluation',payload=payload)


def test_cross_payload_selection_eval_and_manifest_rejected(tmp_path,monkeypatch):
    rows={key:make_row(*key,payload=1600) for key in s.axes('selection')}
    with pytest.raises(ValueError): s.select(rows,'b'*64,payload=160)
    selection=s.select(rows,'b'*64,payload=1600)
    assert s.eval_value(selection,'c'*64,'b'*64)['vo_msdu_bytes']==1600
    evaluation={key:make_row(*key,selected=selection,payload=1600) for key in s.axes('evaluation')}
    with pytest.raises(ValueError): s.summarize(evaluation,'c'*64,payload=160)
    result=s.summarize(evaluation,'c'*64,payload=1600)
    assert result['vo_msdu_bytes']==1600 and result['scenarios']['S3a']['mean_phase_regret_pct']['P1star']['mean']==pytest.approx(10)
    monkeypatch.setattr(s,'validate_execution',lambda *args: None)
    s.atomic_json(tmp_path/'selection_manifest.json',dict(format=1,stage='selection',rows={},vo_msdu_bytes=1600))
    with pytest.raises(ValueError): s.checkpoint(tmp_path,'selection',payload=160)


def test_plan_sizes_and_dry_run(capsys,tmp_path):
    plan=s.plan_value()
    assert plan['vo_msdu_bytes']==[160,1600,16000]
    assert (plan['total_selection_runs'],plan['total_evaluation_runs'])==(450,150)
    s.main(['dry-run','--out',str(tmp_path),'--workers','12'])
    data=__import__('json').loads(capsys.readouterr().out)
    assert data['estimated_total_hours']==pytest.approx(600*371/12/3600)
    assert data['payloads']==[160,1600,16000]


def test_approval_gate_scope_and_threshold_required(tmp_path,monkeypatch):
    evidence=tmp_path/'evidence'; evidence.write_text('evidence')
    approval={'plan_sha256':'a'*64,'decisions':{'gate_threshold_pct':10,'scenarios':['S3a','S3b'],'primary_metric':'maximum phase relative regret','p1star_static_reference':'selected composition three-seed mean p95'},'evidence':{'path':str(evidence),'sha256':s.file_sha(evidence)},'task_a_manifest':'unused','task_a_manifest_sha256':'unused'}
    p=tmp_path/'approval.json'; monkeypatch.setattr(s,'verify_task_a',lambda *args:None)
    s.atomic_json(p,approval)
    with pytest.raises(ValueError): s.verify_approval(p,'a'*64)
    approval['gate_scope']=[160]; s.atomic_json(p,approval)
    with pytest.raises(ValueError): s.verify_approval(p,'a'*64)
    approval['absolute_ms_threshold']=0; s.atomic_json(p,approval)
    with pytest.raises(ValueError): s.verify_approval(p,'a'*64)
    approval['absolute_ms_threshold']=None; approval['decisions']['gate_threshold_pct']=12
    s.atomic_json(p,approval); assert s.verify_approval(p,'a'*64)==approval


def test_frozen_gate_and_applicability(tmp_path):
    rows={key:make_row(*key,payload=1600) for key in s.axes('selection')}
    selected=s.select(rows,'b'*64,payload=1600)
    gate={'gate_scope':[160], 'gate_threshold_pct':9, 'absolute_ms_threshold':0.02}
    path=tmp_path/'eval.json'; s.freeze_eval(selected,'c'*64,'b'*64,path,gate)
    s.verify_eval_plan(path,selected,'c'*64,'b'*64,gate=gate)
    changed=dict(gate,gate_threshold_pct=8)
    with pytest.raises(ValueError): s.verify_eval_plan(path,selected,'c'*64,'b'*64,gate=changed)
    ev={key:make_row(*key,selected=selected,payload=1600) for key in s.axes('evaluation')}
    out=s.summarize(ev,'d'*64,payload=1600,gate=gate)
    assert out['gate_applicable'] is False
    assert out['scenarios']['S3a']['gate_draft']=='NOT APPLICABLE'
    assert out['scenarios']['S3a']['phases'][s.phase_labels('S3a')[0]]['gate_pass'] is None
    assert out['scenarios']['S3a']['phases'][s.phase_labels('S3a')[0]]['gate_numeric_conditions_met'] is False
    numeric_gate=dict(gate,absolute_ms_threshold=None)
    out=s.summarize(ev,'d'*64,payload=1600,gate=numeric_gate)
    phase=out['scenarios']['S3a']['phases'][s.phase_labels('S3a')[0]]
    assert phase['gate_numeric_conditions_met'] is True and phase['gate_pass'] is None
    gate=dict(gate,gate_scope=[1600],absolute_ms_threshold=0.005)
    out=s.summarize(ev,'d'*64,payload=1600,gate=gate)
    assert out['gate_applicable'] is True
    assert out['scenarios']['S3a']['phases'][s.phase_labels('S3a')[0]]['gate_pass']


def test_custom_plan_anchors_default_eval_plan(tmp_path,capsys):
    custom=tmp_path/'other'/'plan.json'
    expected=tmp_path/'other'/'msdu1600'/'eval_plan.json'
    s.atomic_json(expected,{'placeholder':True})
    s.main(['dry-run','--plan',str(custom),'--vo-msdu-bytes','1600','--out',str(tmp_path)])
    data=__import__('json').loads(capsys.readouterr().out)
    assert data['eval_plan_exists'] is True
