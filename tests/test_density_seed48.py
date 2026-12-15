"""독립 seed 검증의 사전 고정·paired 계산·손상 방어를 합성 행으로 검사한다."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from experiments import density_seed48 as ds
from experiments import oracle_grid as og
from pedca_sim.harness.report import mean_ci95


def synthetic_rows(cell):
    rows = []
    combos = {c.label:c for c in og.coarse_grid()}
    for index, label in enumerate(ds.LABELS):
        combo = combos[label]
        for seed in ds.SEEDS:
            row = {key:1.0 for key in og.ORACLE_KPI_KEYS}
            row.update(combo=label, num_sta=cell['num_sta'], num_vo=cell['num_vo'], seed=seed,
                **combo.pedca_fields(), is_default=combo == og.DEFAULT_COMBO,
                grid='coarse', episode_us=5_000_000, vo_msdu_bytes=cell['vo_msdu_bytes'],
                bandwidth_mhz=80, cfg_sta_view=label, cfg_pedca_aifsn=combo.aifsn,
                cfg_num_pedca=cell['num_vo'], cfg_ap_edca_cwmax_be=63,
                worst_vo_p95_us=1000+index*100+seed, worst_vo_p99_us=1200+index*100+seed, worst_vo_sta=1,
                fingerprint='a'*64, wall_s=1.0, be_txops=100, be_txops_sta=80, be_txops_ap=20,
                ap_txop_share=.2, drops_retry=0, drops_lifetime=0, vo_drops_retry=0,
                vo_drops_lifetime=0)
            rows.append(row)
    return rows


def plan_file(tmp_path):
    path = tmp_path/'plan.json'
    ds.write_json(path, ds.make_plan())
    return path


def test_exact_fixed_design_and_tracked_plan():
    plan = ds.load_plan(ds.DEFAULT_PLAN)
    assert len(ds.cells()) == len({c['cell_id'] for c in ds.cells()}) == 15
    assert plan['run_count'] == 15*5*5 == 375
    assert plan['seeds'] == [4,5,6,7,8]
    assert len(ds.PAIRS) == len(set(ds.PAIRS)) == 7
    assert ds.PAIRS[3] == (ds.LABELS[4], ds.LABELS[2])
    assert plan['confidence']['t'] == 2.776


@pytest.mark.parametrize('field,value', [('seeds',[1,2,3]), ('episode_us',1),
    ('candidate_labels',list(reversed(ds.LABELS))), ('comparisons',[]), ('run_count',374),
    ('original_execution_source','other'), ('metric','worst_vo_p99_us')])
def test_design_mutation_rejected(tmp_path, field, value):
    path = plan_file(tmp_path)
    plan = ds.make_plan()
    plan[field] = value
    ds.write_json(path,plan)
    with pytest.raises(ValueError,match='사전 고정'):
        ds.load_plan(path)


def test_dry_run_never_starts_or_creates_results(tmp_path,monkeypatch,capsys):
    path = plan_file(tmp_path)
    monkeypatch.setattr(ds,'committed_plan',lambda p:pytest.fail('실행 금지'))
    out = tmp_path/'out'
    ds.run_plan(path,out,12,dry_run=True)
    printed = json.loads(capsys.readouterr().out)
    assert printed['run_count'] == 375
    assert len(printed['executions']) == 15
    assert all(e['function']=='experiments.oracle_grid.execute' and e['seeds']==[4,5,6,7,8]
               and e['episode_us']==5_000_000 and e['bandwidth_mhz']==80 for e in printed['executions'])
    assert not out.exists()



def test_partition_selection_is_persisted_and_fixed_on_resume(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    chosen = [ds.cells()[0]['cell_id'], ds.cells()[1]['cell_id']]
    ds.run_plan(plan,out,1,cell_ids=chosen,manifest_name='run_manifest_laptop.json')
    manifest_path = out/'run_manifest_laptop.json'
    manifest = json.loads(manifest_path.read_text())
    assert manifest['selected_cells']==chosen
    assert set(manifest['cells'])==set(chosen)
    assert len(calls)==50
    with pytest.raises(ValueError,match='범위'):
        ds.run_plan(plan,out,1,resume=True,cell_ids=[chosen[0]],manifest_name='run_manifest_laptop.json')
    assert len(calls)==50
    with pytest.raises(ValueError,match='중복 셀'):
        ds.run_plan(plan,out,1,dry_run=True,cell_ids=[chosen[0],chosen[0]])

def test_committed_plan_requires_byte_match(tmp_path,monkeypatch):
    path = plan_file(tmp_path)
    monkeypatch.setattr(ds,'ROOT',tmp_path)
    monkeypatch.setattr(ds,'git',lambda *a: b'different' if a[0]=='show' else b'abc\n')
    with pytest.raises(ValueError,match='커밋'):
        ds.committed_plan(path)
    monkeypatch.setattr(ds,'git',lambda *a: path.read_bytes() if a[0]=='show' else b'abc\n')
    assert ds.committed_plan(path) == 'abc'


@pytest.mark.parametrize('mutation',['duplicate','missing','wrongseed','wrongview','wrongbandwidth','nan','fingerprint','negativecount','besum','zerop95'])
def test_csv_corruption_rejected(tmp_path,mutation):
    cell = ds.cells()[0]
    rows = synthetic_rows(cell)
    if mutation == 'duplicate': rows.append(deepcopy(rows[0]))
    elif mutation == 'missing': rows.pop()
    elif mutation == 'wrongseed': rows[0]['seed'] = 1
    elif mutation == 'wrongview': rows[0]['cfg_sta_view'] = 'bad'
    elif mutation == 'wrongbandwidth': rows[0]['bandwidth_mhz'] = 20
    elif mutation == 'nan': rows[0][ds.METRIC] = float('nan')
    elif mutation == 'fingerprint': rows[0]['fingerprint'] = 'bad'
    elif mutation == 'negativecount': rows[0]['be_txops_sta'] = -1
    elif mutation == 'besum': rows[0]['be_txops_ap'] = 19
    elif mutation == 'zerop95': rows[0][ds.METRIC] = 0
    path = tmp_path/'runs.csv'
    og.write_runs(path,rows)
    with pytest.raises(ValueError):
        ds.read_rows(path,cell,complete=True)


def test_partial_rows_allowed_only_on_resume_and_broken_row_never_dropped(tmp_path):
    cell = ds.cells()[0]
    path = tmp_path/'runs.csv'
    og.write_runs(path,synthetic_rows(cell)[:3])
    assert len(ds.read_rows(path,cell,complete=False)) == 3
    with path.open('a') as f: f.write('broken,line\n')
    with pytest.raises(ValueError,match='손상'):
        ds.read_rows(path,cell,complete=False)


def test_paired_join_and_no_winner_selection():
    cell = ds.cells()[1]
    rows = synthetic_rows(cell)
    for r in rows:
        if r['combo']==ds.LABELS[2]: r[ds.METRIC] = 1100+10*r['seed']
        if r['combo']==ds.LABELS[1]: r[ds.METRIC] = 1000+r['seed']
        # 극단적으로 더 좋은 제삼 후보도 비교쌍 기준을 바꾸지 않는다.
        if r['combo']==ds.LABELS[3]: r[ds.METRIC] = 1
    records = ds.analyze_cell(list(reversed(rows)),cell)
    r = records[1]
    expected = mean_ci95([100+9*s for s in ds.SEEDS])
    assert r['candidate']==ds.LABELS[2] and r['reference']==ds.LABELS[1]
    assert r['delta_reference_us_mean'] == expected['mean']
    assert r['delta_reference_us_ci95_low'] == expected['ci95_low']
    assert r['k1_i_pair'] is True
    assert all('best' not in key for key in r)


def test_be_total_threshold_and_separate_warning():
    cell = ds.cells()[1]
    rows = synthetic_rows(cell)
    for r in rows:
        if r['combo'] != ds.LABELS[0]:
            r[ds.METRIC] = 900
            r['be_txops'] = 95
            r['be_txops_sta'] = 80
            r['be_txops_ap'] = 15
    r = ds.analyze_cell(rows,cell)[0]
    assert r['k1_be_total'] is False
    assert r['be_txops_ap_warning_ge10pct'] is True
    assert r['k2_pair_latency_no_k1'] is True
    for row in rows:
        if row['combo'] != ds.LABELS[0]: row['be_txops'] = 90
    assert ds.analyze_cell(rows,cell)[0]['k1_be_total'] is True


def test_no_be_undefined_and_wide_ci_with_k2():
    cell = ds.cells()[0]
    rows = synthetic_rows(cell)
    for r in rows:
        r['be_txops']=r['be_txops_sta']=r['be_txops_ap']=0
        r['ap_txop_share']=float('nan')
        r[ds.METRIC] = 1000 + ((r['seed']-6)*100 if r['combo']==ds.LABELS[1] else 0)
    r = ds.analyze_cell(rows,cell)[0]
    assert r['k1_be_total'] is None
    assert r['be_txops_change_pct'] is None
    assert r['be_cost_defined'] is False
    assert r['k2_pair_latency_no_k1'] is True
    assert r['k3_wide_ci'] is True


def mock_execution(monkeypatch):
    calls = []
    monkeypatch.setattr(ds,'committed_plan',lambda p:'a'*40)
    monkeypatch.setattr(ds,'committed_sources',lambda sources:None)
    monkeypatch.setattr(ds,'validate_execution_commit',lambda *args:None)
    monkeypatch.setattr(ds,'source_hashes',lambda:{'source':'a'*64})
    monkeypatch.setattr(ds.platform,'platform',lambda:'synthetic-test')
    monkeypatch.setattr(ds.dc,'menu_processes',lambda:[])
    rows_by_cell = {(c['num_sta'], c['num_vo'], c['vo_msdu_bytes']): synthetic_rows(c) for c in ds.cells()}
    rows_by_key = { (key, row['combo'], row['seed']): row
        for key, rows in rows_by_cell.items() for row in rows }
    def fake_task(task):
        key = (task.num_sta, task.num_vo, task.vo_msdu_bytes)
        row = rows_by_key[(key, task.combo.label, task.seed)]
        calls.append((key, task.combo.label, task.seed))
        return row
    monkeypatch.setattr(og,'run_task',fake_task)
    monkeypatch.setattr(og,'run_grid',lambda *a,**k:pytest.fail('oracle_grid.run_grid must not be used'))
    monkeypatch.setattr(og,'summarize_dir',lambda *a,**k:pytest.fail('oracle ranking/summary must not be used'))
    monkeypatch.setattr(og,'combo_stats',lambda *a,**k:pytest.fail('oracle candidate ranking must not be used'))
    monkeypatch.setattr(og,'menu_candidates',lambda *a,**k:pytest.fail('oracle candidate ranking must not be used'))
    return calls


def test_mocked_run_manifest_resume_and_summary(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    assert len(calls)==375
    manifest = json.loads((out/'run_manifest.json').read_text())
    assert manifest['execution_git_sha']=='a'*40
    assert manifest['original_execution_source']=='bcb944d'
    assert all(r['rows']==25 and r['status']=='completed' for r in manifest['cells'].values())
    assert all(r['execution']['function']=='experiments.oracle_grid.execute' and 'command' not in r
               for r in manifest['cells'].values())
    ds.run_plan(plan,out,1,resume=True)
    assert len(calls)==375
    ds.summarize(plan,out)
    assert len((out/'comparisons.csv').read_text().splitlines())==106
    assert json.loads((out/'summary_manifest.json').read_text())['rows']==105


@pytest.mark.parametrize('mutation',['source','csvsha','missingcsv','manifestless','checkpoint'])
def test_resume_rejects_lineage_mismatch_before_launch(tmp_path,monkeypatch,mutation):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    if mutation=='source': monkeypatch.setattr(ds,'source_hashes',lambda:{'source':'b'*64})
    elif mutation=='csvsha':
        p = out/ds.cells()[0]['cell_id']/'runs.csv'
        p.write_text(p.read_text().replace('aaaa','bbbb'))
    elif mutation=='missingcsv': (out/ds.cells()[0]['cell_id']/'runs.csv').unlink()
    elif mutation=='manifestless': (out/'run_manifest.json').unlink()
    elif mutation=='checkpoint':
        manifest_path = out/'run_manifest.json'
        manifest = json.loads(manifest_path.read_text())
        first = manifest['cells'][ds.cells()[0]['cell_id']]
        first['row_checkpoints'][next(iter(first['row_checkpoints']))] = '0'*64
        ds.write_json(manifest_path,manifest)
    with pytest.raises(ValueError): ds.run_plan(plan,out,1,resume=True)
    assert len(calls)==375
    assert not (out/'.runner.lock').exists()



def test_csv_row_without_manifest_checkpoint_fails_closed(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    cell = ds.cells()[0]
    manifest_path = out/'run_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    record = manifest['cells'][cell['cell_id']]
    record['status'] = 'failed'
    record.pop('returncode',None)
    record.pop('rows',None)
    record.pop('csv_sha256',None)
    record['row_checkpoints'].pop(next(iter(record['row_checkpoints'])))
    ds.write_json(manifest_path,manifest)
    with pytest.raises(ValueError,match='고아 행'):
        ds.run_plan(plan,out,1,resume=True)
    assert len(calls)==375


def test_execution_commit_must_contain_plan_and_sources(tmp_path,monkeypatch):
    plan = plan_file(tmp_path)
    source = tmp_path/'source.py'
    source.write_text('committed source',encoding='utf-8')
    source_digest = ds.sha256(source)
    monkeypatch.setattr(ds,'ROOT',tmp_path)
    def fake_git(*args):
        path = args[1].split(':',1)[1]
        return (plan if path=='plan.json' else source).read_bytes()
    monkeypatch.setattr(ds,'git',fake_git)
    ds.validate_execution_commit('a'*40,plan,{'source.py':source_digest})
    source.write_text('changed source',encoding='utf-8')
    with pytest.raises(ValueError,match='기록 SHA'):
        ds.validate_execution_commit('a'*40,plan,{'source.py':source_digest})


def test_all_existing_cells_are_preflighted_before_any_resume_task(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    last = ds.cells()[-1]
    path = out/last['cell_id']/'runs.csv'
    rows = og.load_runs(path)[0]
    rows[0][ds.METRIC] += 1
    og.write_runs(path,rows)
    with pytest.raises(ValueError,match='checkpoint'):
        ds.run_plan(plan,out,1,resume=True)
    assert len(calls)==375


def partition_manifest(root, selected, host, *, sources=None, plan_sha256='b'*64):
    root.mkdir(parents=True,exist_ok=True)
    sources = {'source':'a'*64} if sources is None else sources
    records = {}
    for cell_id in selected:
        cell = next(c for c in ds.cells() if c['cell_id']==cell_id)
        csv_path = root/cell_id/'runs.csv'
        csv_path.parent.mkdir(parents=True,exist_ok=True)
        og.write_runs(csv_path,synthetic_rows(cell))
        rows = ds.read_rows(csv_path,cell,complete=True)
        records[cell_id] = dict(status='completed',returncode=0,rows=25,
            csv_sha256=ds.sha256(csv_path),row_checkpoints={
                ds.row_checkpoint_key(row):ds.row_sha256(row) for row in rows},
            execution={'runs_csv':str(csv_path)})
    manifest = dict(format=2,plan_sha256=plan_sha256,source_sha256=sources,
        original_execution_source='bcb944d',execution_git_sha='c'*40,
        host=host,hosts=[host],selected_cells=selected,started_utc='2026-10-29T00:00:00+00:00',
        cells=records)
    path=root/f'run_manifest_{host}.json'
    ds.write_json(path,manifest)
    return path


def test_merge_disjoint_partitions_copies_csvs_and_preserves_receipts(tmp_path,monkeypatch):
    plan = plan_file(tmp_path)
    monkeypatch.setattr(ds,'source_hashes',lambda:{'source':'a'*64})
    monkeypatch.setattr(ds,'validate_execution_commit',lambda *args:None)
    ids = ds.normalize_cell_ids()
    left = partition_manifest(tmp_path/'laptop',ids[:7],'laptop',plan_sha256=ds.sha256(plan))
    right = partition_manifest(tmp_path/'mini',ids[7:],'mini',plan_sha256=ds.sha256(plan))
    out=tmp_path/'combined'
    merged=ds.merge_manifests(plan,out,[left.parent,right.parent])
    assert merged['selected_cells']==ids and set(merged['cells'])==set(ids)
    assert merged['hosts']==['laptop','mini']
    assert [r['sha256'] for r in merged['merge_receipts']]==[ds.sha256(left),ds.sha256(right)]
    assert all((out/cell_id/'runs.csv').is_file() for cell_id in ids)
    assert json.loads((out/'run_manifest.json').read_text())['merge_receipts']==merged['merge_receipts']


@pytest.mark.parametrize('case',['overlap','missing','source'])
def test_merge_rejects_overlap_missing_or_wrong_source(tmp_path,monkeypatch,case):
    plan=plan_file(tmp_path)
    monkeypatch.setattr(ds,'source_hashes',lambda:{'source':'a'*64})
    monkeypatch.setattr(ds,'validate_execution_commit',lambda *args:None)
    ids=ds.normalize_cell_ids()
    if case=='overlap':
        first=partition_manifest(tmp_path/'a',ids[:8],'a',plan_sha256=ds.sha256(plan))
        second=partition_manifest(tmp_path/'b',[ids[0],*ids[8:]],'b',plan_sha256=ds.sha256(plan))
        expected='중복'
    elif case=='missing':
        first=partition_manifest(tmp_path/'a',ids[:7],'a',plan_sha256=ds.sha256(plan))
        second=partition_manifest(tmp_path/'b',ids[7:-1],'b',plan_sha256=ds.sha256(plan))
        expected='빠졌다'
    else:
        first=partition_manifest(tmp_path/'a',ids[:7],'a',plan_sha256=ds.sha256(plan))
        second=partition_manifest(tmp_path/'b',ids[7:],'b',sources={'source':'d'*64},plan_sha256=ds.sha256(plan))
        expected='계획·실행 소스'
    with pytest.raises(ValueError,match=expected):
        ds.merge_manifests(plan,tmp_path/'combined',[first,second])

def test_existing_lock_prevents_run(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    out.mkdir()
    (out/'.run_manifest.json.lock').write_text('host 1')
    with pytest.raises(ValueError,match='잠금'):
        ds.run_plan(plan,out,1)
    assert calls==[]


def test_uncommitted_source_rejected(monkeypatch):
    monkeypatch.setattr(ds,'git',lambda *args:b'changed')
    with pytest.raises(ValueError,match='HEAD'):
        ds.committed_sources({'source':'a'*64})


@pytest.mark.parametrize('mutation',['returncode','rows','gitsha','sourcesha'])
def test_completed_manifest_metadata_corruption_rejected(tmp_path,monkeypatch,mutation):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    path = out/'run_manifest.json'
    manifest = json.loads(path.read_text())
    r = manifest['cells'][ds.cells()[0]['cell_id']]
    if mutation=='returncode': r['returncode']=1
    elif mutation=='rows': r['rows']=24
    elif mutation=='gitsha': manifest['execution_git_sha']='bad'
    elif mutation=='sourcesha': manifest['source_sha256']={'source':'bad'}
    ds.write_json(path,manifest)
    with pytest.raises(ValueError): ds.run_plan(plan,out,1,resume=True)
    assert len(calls)==375


def test_partial_attempt_history_preserved(tmp_path,monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path/'out'
    ds.run_plan(plan,out,1)
    path = out/'run_manifest.json'
    manifest = json.loads(path.read_text())
    cell = ds.cells()[0]
    old = manifest['cells'][cell['cell_id']]
    old['status']='failed'
    old['returncode']=1
    old['attempts']=[{'status':'running','started_utc':'earlier'}]
    partial = synthetic_rows(cell)[:3]
    old['row_checkpoints'] = {ds.row_checkpoint_key(row):ds.row_sha256(row) for row in partial}
    ds.write_json(path,manifest)
    og.write_runs(out/cell['cell_id']/'runs.csv',partial)
    ds.run_plan(plan,out,1,resume=True)
    history = json.loads(path.read_text())['cells'][cell['cell_id']]['attempts']
    assert [r['status'] for r in history]==['running','failed']
    assert len(calls)==397
