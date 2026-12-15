"""결정 124 기본 P-EDCA 비효율 재측정 러너 — 사전 고정 설계·끔 후보·분석·재현 대조·실행 안전장치.

실제 5 s 실행은 하지 않는다. 끔 후보의 동등성(설정 단계 끔·메뉴 K = 15 `OFF`의 env 경로와 지문까지 같음)은 짧은 에피소드
(0.2 s)로 본다. 나머지는 합성 행이다.
"""
from copy import deepcopy
import json

import pytest

from experiments import default_inefficiency as di
from experiments import density_seed48 as ds
from experiments import oracle_grid as og
from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.menu import BE_AIFSN_DEFAULT, MENU_V2_BE_OFF, parse_combo_label
from pedca_sim.harness.kpi import result_fingerprint
from pedca_sim.harness.report import mean_ci95
from pedca_sim.scenarios import intel_1144_config, intel_num_vo
from pedca_sim.simulator import Simulator

SHORT_US = 200_000


# ======================================================================
# 합성 행
# ======================================================================
def synthetic_rows(cell):
    rows = []
    for index, label in enumerate(di.CANDIDATES):
        for seed in di.SEEDS:
            row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
            if label == di.OFF:
                row.update({c: None for c in di.OFF_UNDEFINED_COLUMNS}, is_default=False, grid='pedca_off',
                           cfg_num_pedca=0, pedca_on=False, ds_transmitted=0, pedca_txops=0)
            else:
                combo = og.Combo(**parse_combo_label(label))
                row.update(**combo.pedca_fields(), is_default=combo == og.DEFAULT_COMBO, grid='coarse',
                           cfg_sta_view=label, cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=cell['num_vo'], pedca_on=True)
            row.update(combo=label, num_sta=cell['num_sta'], num_vo=cell['num_vo'], seed=seed,
                episode_us=5_000_000, vo_msdu_bytes=cell['vo_msdu_bytes'], bandwidth_mhz=80,
                cfg_ap_edca_cwmax_be=63, cfg_be_aifsn_sta=3, cfg_be_aifsn_ap=3,
                worst_vo_p95_us=1000 + index * 100 + seed, worst_vo_p99_us=1200 + index * 100 + seed, worst_vo_sta=1,
                fingerprint='a' * 64, wall_s=1.0, be_txops=100, be_txops_sta=80, be_txops_ap=20,
                ap_txop_share=.2, drops_retry=0, drops_lifetime=0, vo_drops_retry=0, vo_drops_lifetime=0)
            rows.append({c: row[c] for c in di.RUN_COLUMNS})
    return rows


def as_reference(rows):
    """결정 20 형식(`oracle_grid.RUN_COLUMNS`)의 다섯 후보 행."""
    return [{c: r[c] for c in og.RUN_COLUMNS} for r in rows if r['combo'] in ds.LABELS]


def plan_file(tmp_path):
    path = tmp_path / 'plan.json'
    di.write_json(path, di.make_plan())
    return path


# ======================================================================
# 1. 사전 고정 설계
# ======================================================================
def test_plan_shape_cells_candidates_and_comparisons():
    plan = di.load_plan(di.DEFAULT_PLAN)
    assert plan['decision'] == 'DECISIONS.md 결정 124 (2026-11-20)'
    ids = [c['cell_id'] for c in plan['cells']]
    assert len(ids) == len(set(ids)) == 18
    assert plan['cells'][:15] == ds.cells()                     # 결정 20 15셀 그대로·같은 순서
    assert ids[15:] == ['n4_vo1_msdu160', 'n8_vo2_msdu160', 'n12_vo3_msdu160']
    assert all(c['num_vo'] == intel_num_vo(c['num_sta']) for c in plan['cells'][15:])
    assert dict(cell_id='n16_vo4_msdu160', num_sta=16, num_vo=4, vo_msdu_bytes=160) in ds.cells()
    assert plan['candidate_labels'] == list(di.CANDIDATES) == [
        'a2_cw7-7_ds0_p1_q2', 'a2_cw7-7_ds0_p4_q1', 'a2_cw3-7_ds0_p4_q1', 'a1_cw3-7_ds0_p4_q1',
        'a2_cw1-3_ds0_p4_q1', 'nopedca_be3', 'a2_cw7-7_ds0_p1_q1', 'a2_cw7-7_ds0_p4_q2']
    assert list(di.CANDIDATES[:5]) == list(ds.LABELS)
    assert plan['run_count'] == 18 * 8 * 5 == 720
    assert plan['seeds'] == [4, 5, 6, 7, 8] and plan['episode_us'] == 5_000_000 and plan['bandwidth_mhz'] == 80
    assert plan['num_bss'] == 1 and plan['phy_model'] == 'ideal'
    pairs = [(c['candidate'], c['reference']) for c in plan['comparisons']]
    assert pairs[:7] == list(ds.PAIRS) and len(pairs) == len(set(pairs)) == 12
    assert pairs[7:] == [('nopedca_be3', di.DEFAULT), (di.QSRC_ONLY, di.DEFAULT), (di.PSRC_ONLY, di.DEFAULT),
                         (di.BUNDLE, di.QSRC_ONLY), (di.BUNDLE, di.PSRC_ONLY)]
    assert plan['multiplicity']['nominal_pair_cell_comparisons'] == 216
    assert plan['multiplicity']['interaction_contrasts'] == 18
    assert plan['confidence'] == dict(method='paired seed Student-t CI95', n=5, t=2.776)
    assert plan['criteria'] == ds.make_plan()['criteria']
    assert plan['metric'] == 'worst_vo_p95_us' and plan['secondary_metric'] == 'worst_vo_p99_us'
    assert plan['reproduction']['excluded_columns'] == {'wall_s': di.REPRODUCTION_EXCLUDED['wall_s']}
    assert set(plan['reproduction']['compared_columns']) == set(og.RUN_COLUMNS) - {'wall_s'}


@pytest.mark.parametrize('field,value', [('seeds', [1, 2, 3]), ('episode_us', 1), ('run_count', 719),
    ('candidate_labels', list(reversed(di.CANDIDATES))), ('comparisons', []), ('metric', 'worst_vo_p99_us'),
    ('decision', 'DECISIONS.md 결정 20 (2026-10-29)'), ('cells', ds.cells())])
def test_plan_mutation_rejected(tmp_path, field, value):
    path = plan_file(tmp_path)
    plan = di.make_plan()
    plan[field] = value
    di.write_json(path, plan)
    with pytest.raises(ValueError, match='사전 고정'):
        di.load_plan(path)


def test_single_knob_and_bundle_labels_parse_to_intended_fields():
    base = og.DEFAULT_COMBO
    assert (base.psrc_threshold, base.qsrc_threshold) == (1, 2)
    assert di.QSRC_ONLY == base.with_(qsrc_threshold=1).label
    assert di.PSRC_ONLY == base.with_(psrc_threshold=4).label
    assert di.BUNDLE == base.with_(psrc_threshold=4, qsrc_threshold=1).label
    for label, changed in ((di.QSRC_ONLY, {'qsrc_threshold': 1}), (di.PSRC_ONLY, {'psrc_threshold': 4}),
                           (di.BUNDLE, {'psrc_threshold': 4, 'qsrc_threshold': 1})):
        fields = parse_combo_label(label)
        assert {k: v for k, v in fields.items() if v != base.pedca_fields()[k]} == changed
        assert label in {c.label for c in og.coarse_grid()}
        assert di.oracle_task(di.Task(label, 8, 2, 4, 160)).combo.pedca_fields() == fields
    defs = {d['label']: d for d in di.candidate_definitions()}
    assert defs[di.OFF]['kind'] == 'pedca_off' and defs[di.OFF]['pedca_fields'] is None
    assert all(d['kind'] == 'pedca' for k, d in defs.items() if k != di.OFF)


# ======================================================================
# 2. 끔 후보 = 메뉴 K = 15 `OFF` = 설정 단계 끔
# ======================================================================
def test_off_label_is_the_menu_off_item_and_decision72_label():
    from experiments import cwds_be_nopedca as nb

    assert di.OFF == 'nopedca_be3' == MENU_V2_BE_OFF.labels[di.OFF_INDEX] == nb.OFF_BE3
    assert MENU_V2_BE_OFF.names[di.OFF_INDEX] == 'OFF' and MENU_V2_BE_OFF.is_off(di.OFF_INDEX)
    assert BE_AIFSN_DEFAULT == 3


@pytest.fixture(scope='module')
def short_off_runs():
    """8 STA·VO 2(BE 6)·160 B·0.2 s — 정적 끔(t = 0) / 설정 단계 끔 / env에 메뉴 `OFF`를 첫 창부터 계속."""
    n, v, msdu, seed = 8, 2, 160, 4
    sim = Simulator(og.build_config(og.DEFAULT_COMBO, n, seed, episode_us=SHORT_US, vo_msdu_bytes=msdu, num_vo=v))
    members_before = sum(s.pedca_enabled for s in sim.stations)
    di.apply_off(sim)
    views = dict(members_before=members_before, members=sum(s.pedca_enabled for s in sim.stations),
                 be=di.be_aifsn_views(sim))
    static = sim.run()
    config_off = Simulator(intel_1144_config(n, msdu, pedca=False, seed=seed, sim_time_us=SHORT_US,
                                             bandwidth_mhz=80, num_vo=v)).run()
    env = PedcaEnv(intel_1144_config(n, msdu, pedca=True, seed=seed, sim_time_us=SHORT_US, num_vo=v),
                   window_us=50_000, enforce_standard_actions=True)
    env.reset(seed)
    step = env.step(MENU_V2_BE_OFF[di.OFF_INDEX])
    first_info = step.info.get('pedca_members')
    while not step.terminated:
        step = env.step(MENU_V2_BE_OFF[di.OFF_INDEX])
    # env의 첫 행동은 첫 창(50 ms, `reset`이 설정 그대로 돌린다) 끝에 걸린다. 같은 설정을 그 시각까지 돌린 뒤
    # `apply_off`를 거는 정적 실행이 env 경로의 맞대기 짝이다(적대적 검증 2026-11-23 — 아래 시험 독스트링).
    delayed = Simulator(intel_1144_config(n, msdu, pedca=True, seed=seed, sim_time_us=SHORT_US, num_vo=v))
    delayed.run_until(50_000)
    di.apply_off(delayed)
    return dict(views=views, static=static, config_off=config_off, env=env.sim.collect(), first_info=first_info,
                delayed=delayed.run())


def test_off_builds_no_pedca_member_and_be_aifsn_3(short_off_runs):
    views = short_off_runs['views']
    assert views['members_before'] == 2 and views['members'] == 0
    assert views['be'] == (BE_AIFSN_DEFAULT, BE_AIFSN_DEFAULT)
    assert short_off_runs['first_info']['set'] == 'off' and short_off_runs['first_info']['members'] == []
    kpi = og.oracle_kpi(short_off_runs['static'])
    assert kpi['ds_transmitted'] == 0 and kpi['pedca_txops'] == 0 and kpi['be_txops'] > 0


def test_off_equals_config_off_and_menu_off_through_env(short_off_runs):
    """정적 끔(t = 0) = 설정 단계 끔, 그리고 env의 메뉴 끔 = 같은 시각(첫 결정, 50 ms)에 `apply_off`를 건 정적 실행.

    env는 첫 창을 설정 그대로(P-EDCA 켜짐) 돌린 뒤 첫 행동을 건다. 2026-11-23 전(옛 타이밍)에는 이 seed의 첫 창에
    P-EDCA 사건이 없어 env 결과가 t = 0 끔과도 우연히 같았지만, 표준 타이밍(결정 126, 127, 130)에서는 첫 창 11.6 ms에
    STA 1의 DS-CTS가 나가 궤적이 갈린다 — 맞댈 짝은 '같은 시각에 끔'이다(적대적 검증 2026-11-23 실측: 표준·재현 프리셋
    둘 다 env = 50 ms 끔, 재현 프리셋만 env = t = 0 끔)."""
    fp = result_fingerprint(short_off_runs['static'])
    assert fp == result_fingerprint(short_off_runs['config_off'])
    assert result_fingerprint(short_off_runs['env']) == result_fingerprint(short_off_runs['delayed'])
    assert og.oracle_kpi(short_off_runs['delayed']) == og.oracle_kpi(short_off_runs['env'])
    assert fp != result_fingerprint(short_off_runs['env'])  # 첫 창의 P-EDCA 사건이 실제로 있다(위 독스트링)


def test_run_task_rows_for_off_and_pedca_candidates(monkeypatch, tmp_path):
    monkeypatch.setattr(di, 'EPISODE_US', SHORT_US)
    cell = dict(cell_id='short', num_sta=8, num_vo=2, vo_msdu_bytes=160)
    off = di.run_task(di.Task(di.OFF, 8, 2, 4, 160))
    assert tuple(off) == di.RUN_COLUMNS
    assert all(off[c] is None for c in di.OFF_UNDEFINED_COLUMNS)
    assert (off['pedca_on'], off['grid'], off['is_default'], off['cfg_num_pedca']) == (False, 'pedca_off', False, 0)
    assert (off['ds_transmitted'], off['pedca_txops'], off['cfg_be_aifsn_sta'], off['cfg_be_aifsn_ap']) == (0, 0, 3, 3)
    base_task = di.Task(di.DEFAULT, 8, 2, 4, 160)
    pedca = di.run_task(base_task)
    reference = og.run_task(di.oracle_task(base_task))
    assert {c: pedca[c] for c in og.RUN_COLUMNS if c != 'wall_s'} == {c: reference[c] for c in og.RUN_COLUMNS if c != 'wall_s'}
    assert (pedca['pedca_on'], pedca['cfg_be_aifsn_sta'], pedca['cfg_be_aifsn_ap']) == (True, 3, 3)
    assert pedca['cfg_num_pedca'] == 2
    for row in (off, pedca):
        di.validate_row(row, cell, 'short')
    path = tmp_path / 'runs.csv'
    di.write_runs(path, [off, pedca])
    back, bad = di.load_runs(path)
    assert bad == 0 and back[0]['combo'] == di.OFF and all(back[0][c] is None for c in di.OFF_UNDEFINED_COLUMNS)
    assert [di.row_sha256(r) for r in back] == [di.row_sha256(off), di.row_sha256(pedca)]


# ======================================================================
# 3. runs.csv 검사
# ======================================================================
@pytest.mark.parametrize('mutation', ['duplicate', 'missing', 'wrongseed', 'wrongview', 'offparam', 'offds',
                                      'offmember', 'offon', 'pedcaoff', 'beaifsn', 'nan', 'besum', 'zerop95'])
def test_csv_corruption_rejected(tmp_path, mutation):
    cell = di.cells()[15]
    rows = synthetic_rows(cell)
    off = next(i for i, r in enumerate(rows) if r['combo'] == di.OFF)
    if mutation == 'duplicate': rows.append(deepcopy(rows[0]))
    elif mutation == 'missing': rows.pop()
    elif mutation == 'wrongseed': rows[0]['seed'] = 1
    elif mutation == 'wrongview': rows[0]['cfg_sta_view'] = 'bad'
    elif mutation == 'offparam': rows[off]['cwmin'] = 7
    elif mutation == 'offds': rows[off]['ds_transmitted'] = 1
    elif mutation == 'offmember': rows[off]['cfg_num_pedca'] = 1
    elif mutation == 'offon': rows[off]['pedca_on'] = True
    elif mutation == 'pedcaoff': rows[0]['pedca_on'] = False
    elif mutation == 'beaifsn': rows[0]['cfg_be_aifsn_ap'] = 5
    elif mutation == 'nan': rows[0][di.METRIC] = float('nan')
    elif mutation == 'besum': rows[0]['be_txops_ap'] = 19
    elif mutation == 'zerop95': rows[0][di.METRIC] = 0
    path = tmp_path / 'runs.csv'
    di.write_runs(path, rows)
    with pytest.raises(ValueError):
        di.read_rows(path, cell, complete=True)


def test_complete_cell_round_trips_and_partial_needs_resume(tmp_path):
    cell = di.cells()[0]
    path = tmp_path / 'runs.csv'
    di.write_runs(path, synthetic_rows(cell))
    assert len(di.read_rows(path, cell, complete=True)) == 40
    di.write_runs(path, synthetic_rows(cell)[:3])
    assert len(di.read_rows(path, cell, complete=False)) == 3
    with pytest.raises(ValueError, match='누락'):
        di.read_rows(path, cell, complete=True)


# ======================================================================
# 4. 분석
# ======================================================================
def test_analysis_matches_decision20_for_its_seven_pairs_and_adds_five():
    cell = di.cells()[1]
    rows = synthetic_rows(cell)
    for r in rows:
        r[di.METRIC] += 7 * r['seed'] * (r['combo'] == ds.LABELS[2])
        r['be_txops'] -= 3 * (r['combo'] == ds.LABELS[3])
        r['be_txops_sta'] -= 3 * (r['combo'] == ds.LABELS[3])
    ours = di.analyze_cell(rows, cell, pairs=ds.PAIRS)
    theirs = ds.analyze_cell(as_reference(rows), cell)
    assert ours == theirs
    records = di.analyze_cell(list(reversed(rows)), cell)
    assert [(r['candidate'], r['reference']) for r in records] == list(di.PAIRS)
    assert records[:7] == theirs
    off = records[7]
    expected = mean_ci95([(1500 + s) - (1000 + s) for s in di.SEEDS])
    assert (off['candidate'], off['reference']) == (di.OFF, di.DEFAULT)
    assert off['delta_reference_us_mean'] == expected['mean'] and off['k1_i_pair'] is True
    assert all('best' not in key for key in off)


def test_analysis_requires_every_seed():
    cell = di.cells()[1]
    rows = [r for r in synthetic_rows(cell) if not (r['combo'] == di.OFF and r['seed'] == 8)]
    with pytest.raises(ValueError, match='seed'):
        di.analyze_cell(rows, cell)


def test_interaction_contrast_is_paired_per_seed():
    cell = di.cells()[2]
    rows = synthetic_rows(cell)
    value = {di.DEFAULT: lambda s: 1000 + s, di.QSRC_ONLY: lambda s: 900 + 2 * s,
             di.PSRC_ONLY: lambda s: 1000 + s * s, di.BUNDLE: lambda s: 800 + 3 * s}
    for r in rows:
        if r['combo'] in value:
            r[di.METRIC] = value[r['combo']](r['seed'])
            r['worst_vo_p99_us'] = 2 * value[r['combo']](r['seed'])
    got = di.interaction_cell(rows, cell)
    per_seed = [((800 + 3 * s) - (900 + 2 * s)) - ((1000 + s * s) - (1000 + s)) for s in di.SEEDS]
    stats = mean_ci95(per_seed)
    assert json.loads(got['p95_per_seed_us']) == per_seed
    assert got['p95_interaction_us_mean'] == stats['mean']
    assert got['p95_interaction_us_ci95_low'] == stats['ci95_low']
    assert got['p99_interaction_us_mean'] == mean_ci95([2 * x for x in per_seed])['mean']
    assert got['p95_psrc_effect_at_q1_us_mean'] == mean_ci95([(800 + 3 * s) - (900 + 2 * s) for s in di.SEEDS])['mean']
    assert got['p95_psrc_effect_at_q2_us_mean'] == mean_ci95([s * s - s for s in di.SEEDS])['mean']
    assert got['p95_interaction_ci_excludes_zero'] == (not stats['ci95_low'] <= 0 <= stats['ci95_high'])
    # 쌍마다 같은 기록: 묶음 − QSRC만 의 paired Δ = 상호작용의 첫 항
    pair = next(r for r in di.analyze_cell(rows, cell) if (r['candidate'], r['reference']) == (di.BUNDLE, di.QSRC_ONLY))
    assert pair['delta_reference_us_mean'] == got['p95_psrc_effect_at_q1_us_mean']


# ======================================================================
# 5. 재현 대조
# ======================================================================
def test_compare_rows_exact_match_ignores_wall_s_and_nan_pairs():
    cell = di.cells()[0]
    new = synthetic_rows(cell)
    ref = as_reference(new)
    for r in new:
        r['wall_s'] = 99.0
        r['ap_txop_share'] = float('nan')
    for r in ref:
        r['ap_txop_share'] = float('nan')
    got = di.compare_rows(new, ref, cell['cell_id'])
    assert got['compared'] == got['matched_rows'] == 25 and got['mismatches'] == []
    assert got['missing_in_new'] == got['missing_in_reference'] == []


@pytest.mark.parametrize('column,value', [('worst_vo_p95_us', 1004.0000000001), ('worst_vo_p99_us', 1.0),
    ('be_txops', 101), ('vo_drops_retry', 1), ('ds_transmitted', 2.0), ('fingerprint', 'b' * 64),
    ('worst_vo_sta', 2), ('be_txops_sta', 81.0)])
def test_compare_rows_reports_each_mismatch(column, value):
    cell = di.cells()[0]
    new = synthetic_rows(cell)
    ref = as_reference(new)
    ref[3][column] = value
    got = di.compare_rows(new, ref, cell['cell_id'])
    assert got['compared'] == 25 and got['matched_rows'] == 24
    assert [(m['combo'], m['seed'], m['column']) for m in got['mismatches']] == [(ref[3]['combo'], ref[3]['seed'], column)]


def test_compare_rows_reports_missing_rows():
    cell = di.cells()[0]
    new = synthetic_rows(cell)
    ref = as_reference(new)[1:]
    new = [r for r in new if not (r['combo'] == ds.LABELS[4] and r['seed'] == 8)]
    got = di.compare_rows(new, ref, cell['cell_id'])
    assert got['missing_in_new'] == [[ds.LABELS[4], 8]]
    assert got['missing_in_reference'] == [[ds.LABELS[0], 4]]
    assert got['compared'] == 23


def test_reproduce_end_to_end_on_files(tmp_path):
    reference, out = tmp_path / 'd20', tmp_path / 'out'
    for cell in ds.cells()[:2]:
        rows = synthetic_rows(cell)
        (reference / cell['cell_id']).mkdir(parents=True)
        og.write_runs(reference / cell['cell_id'] / 'runs.csv', as_reference(rows))
        (out / cell['cell_id']).mkdir(parents=True)
        di.write_runs(out / cell['cell_id'] / 'runs.csv', rows)
    ids = [c['cell_id'] for c in ds.cells()[:2]]
    value = di.reproduce(out, reference, cell_ids=ids)
    assert value['verdict'] == 'exact_match' and value['totals']['compared'] == 50 and not value['complete']
    assert json.loads((out / 'reproduction.json').read_text())['verdict'] == 'exact_match'
    path = out / ids[1] / 'runs.csv'
    rows = di.load_runs(path)[0]
    rows[0]['worst_vo_p95_us'] += 0.5
    di.write_runs(path, rows)
    value = di.reproduce(out, reference, cell_ids=ids, report=tmp_path / 'r.json')
    assert value['verdict'] == 'mismatch' and value['mismatch_count'] == 1
    assert value['mismatches'][0]['column'] == 'worst_vo_p95_us'
    with pytest.raises(ValueError, match='결정 20에 없는'):
        di.reproduce(out, reference, cell_ids=['n4_vo1_msdu160'])


# ======================================================================
# 6. 실행 안전장치(합성 실행)
# ======================================================================
def mock_execution(monkeypatch):
    calls = []
    monkeypatch.setattr(di, 'committed_plan', lambda p: 'a' * 40)
    monkeypatch.setattr(di, 'committed_sources', lambda sources: None)
    monkeypatch.setattr(di, 'validate_execution_commit', lambda *args: None)
    monkeypatch.setattr(di, 'source_hashes', lambda: {'source': 'a' * 64})
    monkeypatch.setattr(di.platform, 'platform', lambda: 'synthetic-test')
    monkeypatch.setattr(di.dc, 'menu_processes', lambda: [])
    by_key = {(c['num_sta'], c['num_vo'], c['vo_msdu_bytes'], r['combo'], r['seed']): r
              for c in di.cells() for r in synthetic_rows(c)}

    def fake_task(task):
        calls.append(task)
        return by_key[(task.num_sta, task.num_vo, task.vo_msdu_bytes, task.candidate, task.seed)]
    monkeypatch.setattr(di, 'run_task', fake_task)
    monkeypatch.setattr(og, 'run_task', lambda *a: pytest.fail('합성 실행에서 시뮬레이터를 돌리면 안 된다'))
    return calls


def test_dry_run_never_starts_and_estimates_wall_time(tmp_path, monkeypatch, capsys):
    path = plan_file(tmp_path)
    monkeypatch.setattr(di, 'committed_plan', lambda p: pytest.fail('실행 금지'))
    out = tmp_path / 'out'
    di.run_plan(path, out, 12, dry_run=True)
    printed = json.loads(capsys.readouterr().out)
    assert printed['run_count'] == 720 and printed['cells'] == 18 and printed['comparisons'] == 12
    assert len(printed['executions']) == 18
    assert all(e['seeds'] == [4, 5, 6, 7, 8] and e['episode_us'] == 5_000_000 and e['bandwidth_mhz'] == 80
               for e in printed['executions'])
    est = printed['wall_estimate']
    assert est['ideal_s'] == pytest.approx(sum(og.task_cost_s(c['num_sta'], 5_000_000) * 40 / 12 for c in di.cells()))
    assert est['rounds_s'] == pytest.approx(sum(og.task_cost_s(c['num_sta'], 5_000_000) * 4 for c in di.cells()))
    assert not out.exists()


def test_real_run_requires_committed_plan(tmp_path, monkeypatch):
    path = plan_file(tmp_path)
    monkeypatch.setattr(di, 'ROOT', tmp_path)
    monkeypatch.setattr(di, 'git', lambda *a: b'different' if a[0] == 'show' else b'abc\n')
    with pytest.raises(ValueError, match='커밋'):
        di.committed_plan(path)
    monkeypatch.setattr(di, 'git', lambda *a: path.read_bytes() if a[0] == 'show' else b'abc\n')
    assert di.committed_plan(path) == 'abc'

    def missing(*a):   # HEAD에 계획 파일이 아예 없다
        raise di.subprocess.CalledProcessError(128, 'git')
    monkeypatch.setattr(di, 'git', missing)
    with pytest.raises(ValueError, match='커밋'):
        di.committed_plan(path)
    # 실제 실행 경로도 같은 검사로 멈추고 결과 폴더를 만들지 않는다
    with pytest.raises(ValueError, match='커밋'):
        di.run_plan(path, tmp_path / 'out', 1)
    assert not (tmp_path / 'out').exists()


def test_mocked_run_resume_summary_and_merge(tmp_path, monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path / 'out'
    di.run_plan(plan, out, 1)
    assert len(calls) == 720
    manifest = json.loads((out / 'run_manifest.json').read_text())
    assert manifest['experiment'] == 'default_inefficiency' and manifest['execution_git_sha'] == 'a' * 40
    assert all(r['rows'] == 40 and r['status'] == 'completed' for r in manifest['cells'].values())
    assert all(r['execution']['function'] == 'experiments.default_inefficiency.execute' for r in manifest['cells'].values())
    di.run_plan(plan, out, 1, resume=True)
    assert len(calls) == 720
    with pytest.raises(ValueError, match='--resume'):
        di.run_plan(plan, out, 1)
    di.summarize(plan, out)
    assert len((out / 'comparisons.csv').read_text().splitlines()) == 216 + 1
    assert len((out / 'interactions.csv').read_text().splitlines()) == 18 + 1
    assert json.loads((out / 'summary_manifest.json').read_text())['rows'] == 216
    # 호스트 분할 → 병합 → 요약
    ids = di.normalize_cell_ids()
    split = tmp_path / 'split'
    di.run_plan(plan, split / 'a', 1, cell_ids=ids[:9], manifest_name='run_manifest_a.json')
    di.run_plan(plan, split / 'b', 1, cell_ids=ids[9:], manifest_name='run_manifest_b.json')
    with pytest.raises(ValueError, match='18셀'):
        di.summarize(plan, split / 'a')
    merged = di.merge_manifests(plan, tmp_path / 'merged', [split / 'a', split / 'b'])
    assert merged['selected_cells'] == ids and set(merged['cells']) == set(ids)
    di.summarize(plan, tmp_path / 'merged')
    assert (tmp_path / 'merged' / 'comparisons.csv').read_text() == (out / 'comparisons.csv').read_text()


@pytest.mark.parametrize('case', ['overlap', 'missing'])
def test_merge_rejects_overlap_or_missing(tmp_path, monkeypatch, case):
    mock_execution(monkeypatch)
    plan = plan_file(tmp_path)
    ids = di.normalize_cell_ids()
    a = ids[:9]
    b = [ids[0], *ids[9:]] if case == 'overlap' else ids[9:-1]
    di.run_plan(plan, tmp_path / 'a', 1, cell_ids=a, manifest_name='run_manifest_a.json')
    di.run_plan(plan, tmp_path / 'b', 1, cell_ids=b, manifest_name='run_manifest_b.json')
    with pytest.raises(ValueError, match='중복' if case == 'overlap' else '빠졌다'):
        di.merge_manifests(plan, tmp_path / 'merged', [tmp_path / 'a', tmp_path / 'b'])


@pytest.mark.parametrize('mutation', ['source', 'csvsha', 'missingcsv', 'manifestless', 'checkpoint', 'rows'])
def test_resume_rejects_lineage_mismatch_before_launch(tmp_path, monkeypatch, mutation):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path / 'out'
    di.run_plan(plan, out, 1)
    first = di.cells()[0]['cell_id']
    manifest_path = out / 'run_manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if mutation == 'source': monkeypatch.setattr(di, 'source_hashes', lambda: {'source': 'b' * 64})
    elif mutation == 'csvsha':
        p = out / first / 'runs.csv'
        p.write_text(p.read_text().replace('aaaa', 'bbbb'))
    elif mutation == 'missingcsv': (out / first / 'runs.csv').unlink()
    elif mutation == 'manifestless': manifest_path.unlink()
    elif mutation == 'checkpoint':
        rec = manifest['cells'][first]
        rec['row_checkpoints'][next(iter(rec['row_checkpoints']))] = '0' * 64
        di.write_json(manifest_path, manifest)
    elif mutation == 'rows':
        manifest['cells'][first]['rows'] = 25
        di.write_json(manifest_path, manifest)
    with pytest.raises(ValueError):
        di.run_plan(plan, out, 1, resume=True)
    assert len(calls) == 720
    assert not (out / '.run_manifest.json.lock').exists()


def test_partial_cell_resumes_only_missing_rows(tmp_path, monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path / 'out'
    cell = di.cells()[16]
    di.run_plan(plan, out, 1, cell_ids=[cell['cell_id']])
    path = out / 'run_manifest.json'
    manifest = json.loads(path.read_text())
    rec = manifest['cells'][cell['cell_id']]
    partial = synthetic_rows(cell)[:7]
    rec.update(status='failed', returncode=1,
               row_checkpoints={di.row_checkpoint_key(r): di.row_sha256(r) for r in partial})
    di.write_json(path, manifest)
    di.write_runs(out / cell['cell_id'] / 'runs.csv', partial)
    di.run_plan(plan, out, 1, resume=True, cell_ids=[cell['cell_id']])
    assert len(calls) == 40 + 33
    rec = json.loads(path.read_text())['cells'][cell['cell_id']]
    assert rec['status'] == 'completed' and [a['status'] for a in rec['attempts']] == ['failed']


def test_existing_lock_prevents_run(tmp_path, monkeypatch):
    calls = mock_execution(monkeypatch)
    plan, out = plan_file(tmp_path), tmp_path / 'out'
    out.mkdir()
    (out / '.run_manifest.json.lock').write_text('host 1')
    with pytest.raises(ValueError, match='잠금'):
        di.run_plan(plan, out, 1)
    assert calls == []


def test_uncommitted_source_rejected(monkeypatch):
    monkeypatch.setattr(di, 'git', lambda *args: b'changed')
    with pytest.raises(ValueError, match='HEAD'):
        di.committed_sources({'source': 'a' * 64})
    assert 'experiments/default_inefficiency.py' in di.source_hashes()
    assert 'pedca_sim/agent/menu.py' in di.source_hashes()


# ======================================================================
# 7. 적대적 검증(2026-11-20, 별도 패스)에서 고정한 것
# ======================================================================
def _reference_tree(tmp_path, cell):
    reference = tmp_path / 'd20'
    (reference / cell['cell_id']).mkdir(parents=True)
    rows = synthetic_rows(cell)
    og.write_runs(reference / cell['cell_id'] / 'runs.csv', as_reference(rows))
    return reference, rows


def test_reproduce_partial_rows_are_not_exact_match_and_cli_fails(tmp_path):
    """고친 결함: 고른 셀의 새 행이 빠져도 `exact_match`·종료 코드 0이었다(10/375행만 돌린 실측에서 40행 누락인데 exact_match).

    이제 빠진 행이 있으면 `partial_match`이고 CLI는 1로 끝난다. 셀마다 25행 전부면 `exact_match`·0.
    """
    cell = ds.cells()[0]
    reference, rows = _reference_tree(tmp_path, cell)
    out = tmp_path / 'out'
    (out / cell['cell_id']).mkdir(parents=True)
    partial = [r for r in rows if r['seed'] == 5]
    di.write_runs(out / cell['cell_id'] / 'runs.csv', partial)
    value = di.reproduce(out, reference, cell_ids=[cell['cell_id']])
    assert value['verdict'] == 'partial_match' and value['totals']['compared'] == 5
    assert value['totals']['missing_in_new'] == 20 and value['mismatch_count'] == 0
    argv = ['reproduce', '--out', str(out), '--reference', str(reference), '--cells', cell['cell_id']]
    assert di.main(argv) == 1
    # 셀 CSV가 통째로 없으면(전체 실행 뒤 한 셀 누락) 역시 정확히 같음이 아니다
    (out / cell['cell_id'] / 'runs.csv').unlink()
    assert di.reproduce(out, reference, cell_ids=[cell['cell_id']])['verdict'] == 'nothing_compared'
    di.write_runs(out / cell['cell_id'] / 'runs.csv', rows)
    assert di.reproduce(out, reference, cell_ids=[cell['cell_id']])['verdict'] == 'exact_match'
    assert di.main(argv) == 0
    # 메모리 행 경로도 같은 규칙
    assert di.reproduce(out, reference, cell_ids=[cell['cell_id']], report=tmp_path / 'r.json',
                        new_rows_by_cell={cell['cell_id']: partial})['verdict'] == 'partial_match'


def test_compare_rows_rejects_duplicate_keys():
    """고친 결함: 같은 (후보, seed) 새 행이 둘이면 dict로 접혀 뒤 행이 앞 행의 불일치를 가렸다."""
    cell = di.cells()[0]
    new = synthetic_rows(cell)
    ref = as_reference(new)
    bad = deepcopy(new[0])
    bad[di.METRIC] += 1.0
    with pytest.raises(ValueError, match='둘 이상'):
        di.compare_rows([bad, *new], ref, cell['cell_id'])
    with pytest.raises(ValueError, match='둘 이상'):
        di.compare_rows(new, [*ref, deepcopy(ref[0])], cell['cell_id'])


def test_reproduce_never_writes_into_or_compares_against_reference_itself(tmp_path):
    cell = ds.cells()[0]
    reference, rows = _reference_tree(tmp_path, cell)
    before = sorted(p.name for p in reference.rglob('*'))
    with pytest.raises(ValueError, match='결정 20 기록 폴더'):
        di.reproduce(reference, reference, cell_ids=[cell['cell_id']])
    with pytest.raises(ValueError, match='결정 20 기록 폴더'):
        di.reproduce(tmp_path / 'out', reference, cell_ids=[cell['cell_id']], report=reference / 'x.json',
                     new_rows_by_cell={cell['cell_id']: rows})
    assert sorted(p.name for p in reference.rglob('*')) == before


def test_zero_be_cell_leaves_be_cost_undefined_for_off_and_pedca(tmp_path):
    """BE 없는 셀(VO 전원): 끔 행도 BE 비용 미정(None) — 0 % 같은 값을 지어내지 않는다. AP 몫 NaN은 이때만 허용."""
    cell = di.cell_by_id('n4_vo4_msdu160')
    rows = synthetic_rows(cell)
    for r in rows:
        r.update(be_txops=0, be_txops_sta=0, be_txops_ap=0, ap_txop_share=float('nan'))
    path = tmp_path / 'runs.csv'
    di.write_runs(path, rows)
    back = di.read_rows(path, cell, complete=True)
    records = {(r['candidate'], r['reference']): r for r in di.analyze_cell(back, cell)}
    for r in records.values():
        assert r['be_cost_defined'] is False and r['k1_be_total'] is None
        assert r['be_txops_change_pct'] is None and r['be_txops_warning_ge10pct'] is None
    off = records[(di.OFF, di.DEFAULT)]
    assert off['delta_reference_us_mean'] == 500.0 and off['k1_i_pair'] is True
    # 혼합 셀에서는 정의된다 — 끔이 BE를 늘리면 양수 변화
    mixed_cell = di.cell_by_id('n4_vo1_msdu160')
    mixed = synthetic_rows(mixed_cell)
    for r in mixed:
        if r['combo'] == di.OFF:
            r.update(be_txops=120, be_txops_sta=96, be_txops_ap=24)
    rec = next(r for r in di.analyze_cell(mixed, mixed_cell) if (r['candidate'], r['reference']) == (di.OFF, di.DEFAULT))
    assert rec['be_cost_defined'] is True and rec['be_txops_change_pct'] == pytest.approx(20.0)


def test_interaction_ci_uses_t_2776_for_five_seeds():
    cell = di.cells()[3]
    rows = synthetic_rows(cell)
    bump = {4: 0.0, 5: 3.0, 6: -1.0, 7: 7.0, 8: 2.0}
    for r in rows:
        if r['combo'] == di.BUNDLE:
            r[di.METRIC] += bump[r['seed']]
    got = di.interaction_cell(rows, cell)
    contrast = json.loads(got['p95_per_seed_us'])
    # 합성 행: 네 칸의 index·seed 항은 상쇄되고 (묶음 1 − QSRC만 6 − PSRC만 7 + 기본값 0) × 100 = −1200이 남는다
    assert contrast == [bump[s] - 1200 for s in di.SEEDS]
    mean = sum(contrast) / 5
    std = (sum((x - mean) ** 2 for x in contrast) / 4) ** 0.5
    assert got['p95_interaction_us_ci95_half'] == pytest.approx(2.776 * std / 5 ** 0.5)


def test_pedca_candidate_be_aifsn_columns_equal_effective_views():
    """P-EDCA 후보 행의 BE AIFSN 두 칸은 설정에서 읽는다 — 실효 뷰와 같아야 끔 행(실효 뷰에서 읽음)과 같은 뜻이다."""
    for label in di.PEDCA_CANDIDATES:
        cfg = og.build_config(di._COMBOS[label], 8, 4, episode_us=SHORT_US, vo_msdu_bytes=160, num_vo=2)
        assert di.be_aifsn_views(Simulator(cfg)) == (cfg.bss[0].edca.aifsn['BE'], cfg.bss[0].ap_edca.aifsn['BE']) == (3, 3)


@pytest.mark.parametrize('num_sta,num_vo,seed', [(4, 4, 5), (4, 1, 6)])
def test_off_equals_config_off_in_all_vo_and_standard_cells(monkeypatch, num_sta, num_vo, seed):
    """BE 없는 전원 VO 셀과 1144r1 표준 셀에서도 러너의 끔 행 = 설정 단계 끔(지문·KPI). 짧은 에피소드."""
    monkeypatch.setattr(di, 'EPISODE_US', SHORT_US)
    row = di.run_off_task(di.Task(di.OFF, num_sta, num_vo, seed, 160))
    ref = Simulator(intel_1144_config(num_sta, 160, pedca=False, seed=seed, sim_time_us=SHORT_US,
                                      bandwidth_mhz=80, num_vo=num_vo)).run()
    assert row['fingerprint'] == result_fingerprint(ref)
    kpi = og.oracle_kpi(ref)
    assert all(row[k] == kpi[k] or (row[k] != row[k] and kpi[k] != kpi[k]) for k in kpi)
    assert (row['be_txops'] == 0) == (num_vo == num_sta)
