"""밀도 판정의 paired 산술·행 검증·기준 경계를 합성 runs.csv로 고정한다."""
from copy import deepcopy
import math

import pytest

from experiments import density_judgment as dj


def synthetic_rows(density=4):
    """기본 p95=[100,200,300], 권고1 차이=[-20,-10,-30], 권고2 차이=-5."""
    combos=[dj.og.DEFAULT_COMBO, *[c for c in dj.og.coarse_grid() if c.label in dj.FIXED]]
    rows=[]
    for c in combos:
        for seed in (3,1,2):  # 파일 순서가 달라도 paired는 seed로 붙여야 한다.
            delta=0 if c==dj.og.DEFAULT_COMBO else ({1:-20,2:-10,3:-30}[seed] if c.label==dj.FIXED[0] else -5)
            row={k:1.0 for k in dj.og.ORACLE_KPI_KEYS}
            row.update(combo=c.label,num_sta=16,num_vo=density,seed=seed,**c.pedca_fields(),
                is_default=c==dj.og.DEFAULT_COMBO,grid='coarse',episode_us=5_000_000,
                vo_msdu_bytes=160,bandwidth_mhz=80,cfg_sta_view=c.label,cfg_pedca_aifsn=c.aifsn,
                cfg_num_pedca=density,cfg_ap_edca_cwmax_be=63,worst_vo_p95_us=100*seed+delta,worst_vo_sta=1,
                fingerprint=f'{c.label}-{seed}',wall_s=1.0,be_txops=100,be_txops_sta=80,be_txops_ap=20,
                drops_retry=0,drops_lifetime=0,vo_drops_retry=0,vo_drops_lifetime=0,
                ds_transmitted=100,pedca_txops=50)
            rows.append(row)
    return combos,rows


def write_cli_sources(root):
    for density in dj.DENSITIES:
        _,examples=synthetic_rows(density)
        rows=[]
        for c in dj.og.coarse_grid():
            for seed in (1,2,3):
                rows.append(dict(examples[0],combo=c.label,cfg_sta_view=c.label,cfg_pedca_aifsn=c.aifsn,
                    **c.pedca_fields(),seed=seed,worst_vo_p95_us=1000+seed*(c.psrc_threshold*10+c.cwmin),
                    is_default=c==dj.og.DEFAULT_COMBO))
        directory=root/f'oracle_grid_density_vo{density}'
        directory.mkdir(parents=True)
        dj.og.write_runs(directory/'runs.csv',rows)


def write_run_manifest(root, path, *, damage=None):
    import hashlib
    import json
    from pathlib import Path

    commit='bcb944d29fd4dedfd4d83b30ab1f7c44e10854cf'
    runs=[]
    for density in dj.DENSITIES:
        out=(root/f'oracle_grid_density_vo{density}').resolve()
        digest=hashlib.sha256((out/'runs.csv').read_bytes()).hexdigest()
        runs.append(dict(commit=commit,num_vo=density,out=str(out),returncode=0,
            runs_sha256=digest,started_kst='2026-10-28T14:00:00+09:00',
            finished_kst='2026-10-28T14:10:00+09:00',wall_s=600.0))
    if damage=='hash':
        runs[0]['runs_sha256']='0'*64
    elif damage=='unfinished':
        runs[0]['returncode']=1
    elif damage=='commit':
        runs[0]['commit']='different-commit'
    elif damage=='vo':
        runs[0]['num_vo']=8
    elif damage=='resume':
        runs.insert(0,dict(commit=commit,num_vo=4,out=runs[0]['out'],
                           started_kst='2026-10-28T13:50:00+09:00'))
    elif damage=='progress':
        runs.append(dict(commit=commit,num_vo=4,out=runs[0]['out'],
                         started_kst='2026-10-28T14:20:00+09:00'))
    manifest=dict(commit=commit,source_sha256={'experiments/oracle_grid.py':'a'*64},runs=runs,
        preflight=[dict(num_vo=v,config_summary={
            'num_bss':1,'num_sta':[16],'num_vo':[v],'num_pedca':[v],
            'legacy_ds_slot_aifsn':[False],'phy_model':'ideal',
        }) for v in dj.DENSITIES])
    if damage=='preflight':
        manifest['preflight'][0]['config_summary']['legacy_ds_slot_aifsn']=[True]
    if damage=='source_empty':
        manifest['source_sha256']={}
    path.write_text(json.dumps(manifest),encoding='utf-8')


def test_synthetic_csv_preserves_pairing_and_t_ci(tmp_path):
    combos,rows=synthetic_rows()
    path=tmp_path/'runs.csv';dj.og.write_runs(path,rows)
    loaded,bad=dj.og.load_runs(path)
    assert not bad
    table,levers,ranks,costs,conditions=dj.analyze_density(loaded,4,combos,(1,2,3))
    fixed=next(r for r in table if r['role']=='고정 권고' and r['combo']==dj.FIXED[0])
    assert fixed['delta_default_us_mean']==pytest.approx(-20)
    assert fixed['delta_default_us_ci95_half']==pytest.approx(4.303*10/math.sqrt(3))
    assert fixed['gain_pct']==pytest.approx(10)
    assert fixed['p95_us_mean']==pytest.approx(180)
    other=next(r for r in table if r['role']=='고정 권고' and r['combo']==dj.FIXED[1])
    assert other['delta_best_us_mean']==pytest.approx(15)
    assert other['relative_best_pct']==pytest.approx(15/180*100)
    occupancy=next(r for r in costs if r['metric']=='ds_occupancy_pct')
    conversion=next(r for r in costs if r['metric']=='ds_conversion_pct')
    assert occupancy['value_mean']==pytest.approx(100*81/5_000_000*100)
    assert conversion['value_mean']==50


@pytest.mark.parametrize('damage', [
    'missing', 'duplicate', 'density', 'readback', 'ap_readback',
    'grid', 'default_flag', 'nan',
])
def test_incomplete_or_inconsistent_input_is_refused(damage):
    combos,rows=synthetic_rows()
    if damage=='missing': rows.pop()
    if damage=='duplicate': rows.append(deepcopy(rows[0]))
    if damage=='density': rows[0]['num_vo']=8
    if damage=='readback': rows[0]['cfg_num_pedca']=3
    if damage=='ap_readback': rows[0]['cfg_ap_edca_cwmax_be']=31
    if damage=='grid': rows[0]['grid']='full'
    if damage=='default_flag': rows[0]['is_default']=not rows[0]['is_default']
    if damage=='nan': rows[0]['worst_vo_p95_us']=math.nan
    with pytest.raises(ValueError): dj.analyze_density(rows,4,combos,(1,2,3))


def test_nonpositive_baseline_p95_and_negative_p95_are_refused():
    combos,rows=synthetic_rows()
    for row in rows:
        row[dj.MAIN]=0
    with pytest.raises(ValueError, match='기본값 평균 p95가 0 이하'):
        dj.analyze_density(rows,4,combos,(1,2,3))

    combos,rows=synthetic_rows()
    rows[0][dj.MAIN]=-1
    with pytest.raises(ValueError, match='음수일 수 없다'):
        dj.analyze_density(rows,4,combos,(1,2,3))


def test_cost_and_wide_ci_criteria_are_explicit():
    combos,rows=synthetic_rows()
    for r in rows:
        if r['combo']==dj.FIXED[0]:
            r.update(be_txops=99,be_txops_sta=88,be_txops_ap=11)
    conditions=dj.analyze_density(rows,4,combos,(1,2,3))[-1]
    total=dj.classify(conditions,be_scope='total',wide_ci_priority='K2')
    either=dj.classify(conditions,be_scope='either',wide_ci_priority='K2')
    assert next(r for r in total if r['combo']==dj.FIXED[0])['verdict']=='K2'
    assert next(r for r in either if r['combo']==dj.FIXED[0])['verdict']=='K1'
    wide=dj.classify(conditions,be_scope='total',wide_ci_priority='K3')
    assert next(r for r in wide if r['combo']==dj.FIXED[1])['verdict']=='K3'


def test_zero_be_sta_reference_is_undefined_not_zero_percent():
    combos,rows=synthetic_rows(16)
    for r in rows: r['be_txops_sta']=0
    costs=dj.analyze_density(rows,16,combos,(1,2,3))[3]
    assert all(math.isnan(r['change_pct']) for r in costs if r['metric']=='be_txops_sta')


def test_vo16_zero_be_allows_ap_share_nan_and_keeps_costs_undefined():
    combos,rows=synthetic_rows(16)
    for row in rows:
        row.update(be_txops=0,be_txops_sta=0,be_txops_ap=0,ap_txop_share=math.nan)
    table,_,_,costs,conditions=dj.analyze_density(rows,16,combos,(1,2,3))
    for metric in ('be_txops','be_txops_sta','be_txops_ap','ap_txop_share'):
        assert all(math.isnan(row['change_pct']) for row in costs if row['metric']==metric)
    share=next(row for row in costs if row['metric']=='ap_txop_share')
    assert math.isnan(share['value_mean']) and math.isnan(share['delta_mean'])
    assert dj.ci_text(share,'value')=='— [—, —]'
    assert all(not row['k1_be_total'] and not row['k1_be_sta'] and not row['k1_be_ap']
               for row in conditions)
    assert all(isinstance(row['k2_latency'],bool) for row in conditions)
    assert next(row for row in table if row['role']=='기본값')['p95_us_mean']>0


@pytest.mark.parametrize('damage', ['nonzero_share_nan','zero_share_inf','other_kpi_nan'])
def test_only_zero_be_ap_share_nan_is_allowed(damage):
    combos,rows=synthetic_rows(16)
    for row in rows:
        row.update(be_txops=0,be_txops_sta=0,be_txops_ap=0,ap_txop_share=math.nan)
    if damage=='nonzero_share_nan':
        rows[0]['be_txops_ap']=1
        rows[0]['be_txops']=1
    elif damage=='zero_share_inf':
        rows[0]['ap_txop_share']=math.inf
    else:
        rows[0]['drops_retry']=math.nan
    with pytest.raises(ValueError):
        dj.analyze_density(rows,16,combos,(1,2,3))


def test_lever_ci_counts_seeds_not_combinations():
    combos=dj.og.coarse_grid()
    rows=[]
    _,example=synthetic_rows()
    for c in combos:
        for seed in (1,2,3):
            row=dict(example[0], combo=c.label, cfg_sta_view=c.label,cfg_pedca_aifsn=c.aifsn,
                     **c.pedca_fields(),seed=seed,
                     worst_vo_p95_us=1000+seed*(c.psrc_threshold*10+c.cwmin),
                     is_default=c==dj.og.DEFAULT_COMBO)
            rows.append(row)
    levers=dj.analyze_density(rows,4,combos,(1,2,3))[1]
    p=next(r for r in levers if r['contrast']=='QSRC 1: PSRC 4−1')
    assert p['pairs']==6 and p['effect_n']==3
    assert p['effect_mean']==60
    assert p['effect_ci95_half']==pytest.approx(4.303*30/math.sqrt(3))


@pytest.mark.parametrize('gap,expected', [(19.9,'K2'),(20.0,'K1')])
def test_k1_latency_uses_the_declared_ten_percent_boundary(gap, expected):
    combos,rows=synthetic_rows()
    for r in rows:
        r[dj.MAIN]=240 if r['combo']==dj.og.DEFAULT_COMBO.label else (200+gap if r['combo']==dj.FIXED[0] else 200)
    conditions=dj.analyze_density(rows,4,combos,(1,2,3))[-1]
    verdicts=dj.classify(conditions,be_scope='total',wide_ci_priority='K2')
    assert next(r for r in verdicts if r['combo']==dj.FIXED[0])['verdict']==expected


@pytest.mark.parametrize('be_total,vo_drops,expected', [(90,0,'K1'),(91,0,'K2'),(100,1,'K1')])
def test_k1_cost_boundary_and_vo_drops(be_total, vo_drops, expected):
    combos,rows=synthetic_rows()
    for r in rows:
        if r['combo']==dj.FIXED[0]:
            r['be_txops']=be_total
            r['vo_drops_lifetime']=vo_drops
    conditions=dj.analyze_density(rows,4,combos,(1,2,3))[-1]
    verdicts=dj.classify(conditions,be_scope='total',wide_ci_priority='K2')
    assert next(r for r in verdicts if r['combo']==dj.FIXED[0])['verdict']==expected


def test_a_single_seed_cannot_support_a_ci_judgment():
    combos,rows=synthetic_rows()
    with pytest.raises(ValueError, match="CI95"):
        dj.analyze_density([r for r in rows if r['seed']==1],4,combos,(1,))


def test_cli_reads_four_complete_grids_and_writes_auditable_tables(tmp_path, capsys):
    """네 합성 runs.csv → 표 1~3·기준·해시. 실제 실험 결과와 경로를 분리한다."""
    import csv
    import hashlib
    import json
    root=tmp_path/'synthetic';out=tmp_path/'report'
    write_cli_sources(root)
    assert dj.main(['--root',str(root),'--out',str(out)])==0
    capsys.readouterr()
    for name,count in [('table1',20),('table2_levers',32),('table2_ranks',288),('table3_costs',88),('criteria',8)]:
        with (out/(name+'.csv')).open() as f:
            assert len(list(csv.DictReader(f)))==count
    manifest=json.loads((out/'manifest.json').read_text())
    assert manifest['be_scope']=='total' and manifest['wide_ci_priority']=='K2'
    assert manifest['lineage']=='unverified' and manifest['run_manifest'] is None
    assert len(manifest['sources'])==4
    for source in manifest['sources']:
        assert source['rows']==216
        from pathlib import Path
        assert source['sha256']==hashlib.sha256(Path(source['path']).read_bytes()).hexdigest()
    assert '현재 표본에서 열세 미확인' in (out/'summary.md').read_text()


def test_cli_snapshots_verified_run_lineage(tmp_path, capsys):
    import json
    root=tmp_path/'synthetic';out=tmp_path/'report';run_manifest=root/'run.json'
    write_cli_sources(root)
    write_run_manifest(root,run_manifest)
    assert dj.main(['--root',str(root),'--out',str(out),'--run-manifest',str(run_manifest)])==0
    capsys.readouterr()
    report=json.loads((out/'manifest.json').read_text())
    lineage=report['run_manifest']
    assert report['lineage']=='verified'
    assert lineage['commit']=='bcb944d29fd4dedfd4d83b30ab1f7c44e10854cf'
    assert len(lineage['source_sha256'])==1 and len(lineage['runs'])==4
    assert lineage['runs'][0]['started_kst']=='2026-10-28T14:00:00+09:00'
    assert lineage['runs'][0]['finished_kst']=='2026-10-28T14:10:00+09:00'
    assert len(lineage['sha256'])==64


def test_cli_allows_unfinished_run_followed_by_successful_resume(tmp_path, capsys):
    import json
    root=tmp_path/'synthetic';out=tmp_path/'report';run_manifest=root/'run.json'
    write_cli_sources(root)
    write_run_manifest(root,run_manifest,damage='resume')
    assert dj.main(['--root',str(root),'--out',str(out),'--run-manifest',str(run_manifest)])==0
    capsys.readouterr()
    saved=json.loads((out/'manifest.json').read_text())['run_manifest']['runs']
    assert 'returncode' not in saved[0]
    assert saved[1]['returncode']==0


@pytest.mark.parametrize('damage', ['hash','unfinished','commit','source_empty','progress','vo','preflight'])
def test_cli_rejects_broken_run_lineage(tmp_path, capsys, damage):
    root=tmp_path/'synthetic';out=tmp_path/'report';run_manifest=root/'run.json'
    write_cli_sources(root)
    write_run_manifest(root,run_manifest,damage=damage)
    with pytest.raises(SystemExit) as exc:
        dj.main(['--root',str(root),'--out',str(out),'--run-manifest',str(run_manifest)])
    assert exc.value.code==2
    assert 'error:' in capsys.readouterr().err
