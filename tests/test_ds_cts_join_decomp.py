"""결정 136 DS-CTS 합류 분해 러너(4-1j) — 조건 훅 되읽기·4-1 경로 동등성·합류 효과·분석 항등식·실행 안전장치.

실제 5 s 실행은 하지 않는다. 시뮬레이터를 쓰는 시험은 짧은 에피소드(`default_inefficiency.EPISODE_US`를 바꾼다)로 돌고,
나머지는 합성 행이다.
"""
import json
import subprocess
from pathlib import Path

import pytest

from experiments import default_inefficiency as di
from experiments import ds_cts_join_decomp as j
from experiments import oracle_grid as og
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.config import PAPER_PPDU_MODEL, PedcaConfig, PhyConfig, TimingConfig, apply_paper_timing, paper_timing
from pedca_sim.harness.kpi import result_fingerprint
from pedca_sim.harness.report import mean_ci95
from pedca_sim.simulator import Simulator


def _in_git_checkout() -> bool:
    """저장소 뿌리가 git 작업 트리인가 — 러너의 `run`·앵커는 소스 계보(`git rev-parse HEAD`·`git status`)를 기록한다."""
    root = Path(__file__).resolve().parents[1]
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True)
    except OSError:
        return False
    return out.returncode == 0 and Path(out.stdout.strip()).resolve() == root


#: git 작업 트리가 아니면(예: 내보낸 폴더) 소스 계보를 쓰는 시험만 건너뛴다.
NEEDS_GIT = pytest.mark.skipif(not _in_git_checkout(), reason="git 작업 트리가 아니다(러너가 소스 계보를 git으로 기록한다)")

SHORT_US = 100_000


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(di, 'EPISODE_US', SHORT_US)


# ======================================================================
# 1. 셀·열
# ======================================================================
def test_cells_are_the_fourteen_mixed_4_1_cells_in_order():
    ids = j.cell_ids()
    assert len(ids) == 14
    assert all(c['num_vo'] != c['num_sta'] for c in j.cells())
    excluded = [c['cell_id'] for c in di.cells() if c['cell_id'] not in ids]
    assert sorted(excluded) == sorted(['n4_vo4_msdu160', 'n16_vo16_msdu160', 'n16_vo16_msdu1600', 'n16_vo16_msdu16000'])
    assert ids == [c['cell_id'] for c in di.cells() if c['cell_id'] in ids]       # 4-1 순서
    assert all(j.cell_id_of(c) == c['cell_id'] for c in j.cells())


def test_columns_are_the_45_4_1_columns_then_condition_columns():
    assert j.RUN_COLUMNS[:len(di.RUN_COLUMNS)] == di.RUN_COLUMNS and len(di.RUN_COLUMNS) == 45
    assert j.RUN_COLUMNS[45:] == ('condition', 'timing', 'ds_cts_join', 'cfg_sifs_us', 'cfg_ppdu_model', 'cfg_join_all')
    assert 'wall_s' not in j.REPRODUCTION_COLUMNS and len(j.REPRODUCTION_COLUMNS) == 44
    assert {'pedca_on', 'cfg_be_aifsn_sta', 'cfg_be_aifsn_ap', 'fingerprint'} <= set(j.REPRODUCTION_COLUMNS)


# ======================================================================
# 2. 조건 훅 되읽기
# ======================================================================
@pytest.mark.parametrize('condition', list(j.CONDITIONS))
def test_condition_hook_reads_back_timing_ppdu_and_join_on_every_station(short, condition):
    timing, join = j.CONDITIONS[condition]
    cfg = j._build(j.Task(j.CANDIDATE, condition, 8, 2, 4, 160))
    sim = Simulator(cfg)
    back = j.read_condition(sim, condition)
    want_sifs = paper_timing().sifs_time if timing == 'paper' else 16
    want_ppdu = PAPER_PPDU_MODEL if timing == 'paper' else PhyConfig().ppdu_model
    assert back == dict(condition=condition, timing=timing, ds_cts_join=join, cfg_sifs_us=want_sifs,
                        cfg_ppdu_model=want_ppdu, cfg_join_all=join)
    assert want_sifs == (13 if timing == 'paper' else 16)
    assert all(s.pedca_params.legacy_ds_cts_join is join for s in sim.stations)
    assert sim.config_summary()['legacy_ds_cts_join'] == [join]
    assert cfg.pedca.legacy_ds_cts_join is join
    # 다른 실행으로 새지 않는다: 기본 객체는 그대로이고, 다음에 만든 표준 설정은 표준이다.
    assert PedcaConfig().legacy_ds_cts_join is False and TimingConfig().sifs_time == 16
    fresh = Simulator(j._build(j.Task(j.CANDIDATE, 'std_nojoin', 8, 2, 4, 160)))
    assert j.read_condition(fresh, 'std_nojoin')['cfg_join_all'] is False


def test_read_condition_refuses_a_simulator_that_does_not_match(short):
    sim = Simulator(j._build(j.Task(j.CANDIDATE, 'std_join', 8, 2, 4, 160)))
    for other in ('std_nojoin', 'paper_join', 'paper_nojoin'):
        with pytest.raises(RuntimeError):
            j.read_condition(sim, other)
    sim.stations[1].pedca_params = PedcaConfig(legacy_ds_cts_join=False)   # STA 하나만 다른 뷰
    with pytest.raises(RuntimeError):
        j.read_condition(sim, 'std_join')
    paper_cfg = apply_paper_timing(og.build_config(og.DEFAULT_COMBO, 8, 4, episode_us=SHORT_US, num_vo=2))
    with pytest.raises(RuntimeError):
        j.apply_condition(paper_cfg, 'std_nojoin')       # 표준 조건은 표준 설정만 받는다
    with pytest.raises(ValueError):
        j.apply_condition(paper_cfg, 'bogus')


# ======================================================================
# 3. 4-1 경로와의 동등성
# ======================================================================
def test_std_nojoin_m4_row_equals_the_4_1_row(short):
    row = j.run_task(j.Task(j.CANDIDATE, 'std_nojoin', 8, 2, 4, 160))
    ref = di.run_task(di.Task(di.DEFAULT, 8, 2, 4, 160))
    assert tuple(row) == j.RUN_COLUMNS
    assert {c: row[c] for c in j.REPRODUCTION_COLUMNS} == {c: ref[c] for c in j.REPRODUCTION_COLUMNS}
    oracle = og.run_task(di.oracle_task(di.Task(di.DEFAULT, 8, 2, 4, 160)))
    assert row['fingerprint'] == oracle['fingerprint']


def test_off_row_equals_run_off_task(short):
    row = j.run_task(j.Task(j.OFF, 'std_nojoin', 8, 2, 4, 160))
    ref = di.run_off_task(di.Task(di.OFF, 8, 2, 4, 160))
    assert {c: row[c] for c in j.REPRODUCTION_COLUMNS} == {c: ref[c] for c in j.REPRODUCTION_COLUMNS}
    assert (row['condition'], row['ds_cts_join'], row['cfg_sifs_us']) == ('std_nojoin', False, 16)


def test_paper_join_rows_equal_apply_paper_timing_on_the_4_1_config(short):
    """옛 칸 = 4-1 설정에 `apply_paper_timing`만 입힌 것(앵커 재현의 전제)."""
    for combo in (j.CANDIDATE, j.OFF):
        row = j.run_task(j.Task(combo, 'paper_join', 8, 2, 4, 160))
        cfg = apply_paper_timing(og.build_config(og.DEFAULT_COMBO, 8, 4, episode_us=SHORT_US, vo_msdu_bytes=160,
                                                 bandwidth_mhz=80, num_vo=2))
        sim = Simulator(cfg)
        if combo == j.OFF:
            di.apply_off(sim)
        assert row['fingerprint'] == result_fingerprint(sim.run())
        assert (row['cfg_sifs_us'], row['cfg_ppdu_model'], row['cfg_join_all']) == (13, PAPER_PPDU_MODEL, True)


def test_join_flag_changes_the_trajectory_where_ds_cts_frames_occur(short):
    """혼합 셀 16/8/160 seed 4, 0.1 s 옛 타이밍: 합류를 켜고 끄면 궤적이 갈린다(DS-CTS가 실제로 나간다)."""
    on = j.run_task(j.Task(j.CANDIDATE, 'paper_join', 16, 8, 4, 160))
    off = j.run_task(j.Task(j.CANDIDATE, 'paper_nojoin', 16, 8, 4, 160))
    assert on['ds_transmitted'] > 0 and off['ds_transmitted'] > 0
    assert on['fingerprint'] != off['fingerprint']


def test_off_runs_only_under_its_timing_default_condition_and_unknowns_are_refused():
    with pytest.raises(ValueError):
        j.run_task(j.Task(j.OFF, 'std_join', 8, 2, 4, 160))
    with pytest.raises(ValueError):
        j.run_task(j.Task(j.CANDIDATE, 'bogus', 8, 2, 4, 160))
    with pytest.raises(ValueError):
        j.run_task(j.Task('a2_cw7-7_ds0_p4_q1', 'std_join', 8, 2, 4, 160))
    with pytest.raises(ValueError):
        j.normalize_conditions('std_join,bogus')
    with pytest.raises(ValueError):
        j.normalize_conditions('std_nojoin')            # 재사용 칸은 run이 돌리지 않는다
    with pytest.raises(ValueError):
        j.normalize_anchor_conditions('std_join')
    with pytest.raises(ValueError):
        j.normalize_seeds('3-8')
    with pytest.raises(ValueError):
        j.normalize_cells('n4_vo4_msdu160')             # 전원 VO 셀
    assert j.normalize_seeds('4-6') == [4, 5, 6] and j.normalize_seeds('8,4') == [4, 8]


def test_csv_round_trip_of_a_real_row(short, tmp_path):
    row = j.run_task(j.Task(j.CANDIDATE, 'std_join', 8, 2, 4, 160))
    path = tmp_path / 'runs.csv'
    j.append_row(path, row)
    back = j.load_rows(path)
    assert back == [row]
    j.append_row(path, row)
    with pytest.raises(ValueError, match='둘 이상'):
        j.load_rows(path)


# ======================================================================
# 4. 합성 행
# ======================================================================
def base_row(label, cell, seed, p95=1000.0, p99=1200.0, episode_us=5_000_000):
    row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
    if label == di.OFF:
        row.update({c: None for c in di.OFF_UNDEFINED_COLUMNS}, is_default=False, grid='pedca_off',
                   cfg_num_pedca=0, pedca_on=False, ds_transmitted=0, pedca_txops=0)
    else:
        combo = og.Combo(**parse_combo_label(label))
        row.update(**combo.pedca_fields(), is_default=combo == og.DEFAULT_COMBO, grid='coarse',
                   cfg_sta_view=label, cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=cell['num_vo'], pedca_on=True,
                   ds_transmitted=10 + seed, pedca_txops=5 + seed, collision_rate=0.01 * seed)
    row.update(combo=label, num_sta=cell['num_sta'], num_vo=cell['num_vo'], seed=seed, episode_us=episode_us,
               vo_msdu_bytes=cell['vo_msdu_bytes'], bandwidth_mhz=80, cfg_ap_edca_cwmax_be=63,
               cfg_be_aifsn_sta=3, cfg_be_aifsn_ap=3, worst_vo_p95_us=float(p95), worst_vo_p99_us=float(p99),
               worst_vo_sta=1, fingerprint='a' * 64, wall_s=1.0, be_txops=100, be_txops_sta=80, be_txops_ap=20,
               ap_txop_share=.2, drops_retry=0, drops_lifetime=0, vo_drops_retry=0, vo_drops_lifetime=0)
    return {c: row[c] for c in di.RUN_COLUMNS}


def with_condition(row, condition):
    timing, join = j.CONDITIONS[condition]
    return {**row, 'condition': condition, 'timing': timing, 'ds_cts_join': join,
            'cfg_sifs_us': j.expected_timing(condition).sifs_time, 'cfg_ppdu_model': j.expected_ppdu_model(condition),
            'cfg_join_all': join}


#: 합성 값(us): 끔·M4 p95를 칸·seed마다 다르게(CI 폭이 0이 아니도록).
def off_value(timing, seed):
    return (2000.0 if timing == 'paper' else 1000.0) + 10 * seed


def m4_value(quadrant, seed, cell_index):
    return {'A': 1500.0 + 3 * seed, 'B': 1000.0 + 7 * seed, 'C': 990.0 + seed * seed,
            'D': 1700.0 - 2 * seed}[quadrant] + cell_index


def write_reference(root, timing):
    """옛(paper)·새(standard) 4-1 기록 모양의 합성 폴더 — 14셀 × 8후보 × seed 4–8."""
    quadrant = 'A' if timing == 'paper' else 'B'
    for index, cell in enumerate(j.cells()):
        rows = []
        for label in di.CANDIDATES:
            for seed in di.SEEDS:
                if label == di.OFF:
                    v = off_value(timing, seed)
                elif label == di.DEFAULT:
                    v = m4_value(quadrant, seed, index)
                else:
                    v = 900.0
                rows.append(base_row(label, cell, seed, p95=v, p99=v + 100))
        (root / cell['cell_id']).mkdir(parents=True)
        di.write_runs(root / cell['cell_id'] / 'runs.csv', rows)
    di.write_json(root / 'run_manifest.json', dict(python='synthetic'))
    return root


@pytest.fixture
def refs(tmp_path):
    return dict(old=write_reference(tmp_path / 'old', 'paper'), new=write_reference(tmp_path / 'new', 'standard'))


def write_new_runs(out, *, drop=None):
    for quadrant, condition in (('C', 'std_join'), ('D', 'paper_nojoin')):
        for index, cell in enumerate(j.cells()):
            for seed in di.SEEDS:
                if drop == (condition, cell['cell_id'], seed):
                    continue
                v = m4_value(quadrant, seed, index)
                j.append_row(out / condition / 'runs.csv',
                             with_condition(base_row(di.DEFAULT, cell, seed, p95=v, p99=v + 100), condition))


def write_lineage(out, refs, *, exact=True, dirty=False):
    out.mkdir(parents=True, exist_ok=True)
    references = {k: dict(path=str(v.resolve()), runs_csv_sha256=j.reference_hashes(v, j.cell_ids()))
                  for k, v in refs.items()}
    di.write_json(out / 'reproduction.json', dict(exact_match=exact, references=references, seed=4,
                                                  matched_rows=56, expected_rows=56))
    di.write_json(out / j.MANIFEST, dict(experiment=j.EXPERIMENT, invocations=[
        dict(action='anchor', source_sha256={'x': 'y'}, dirty=dirty, git_head='a' * 40)]))


# ======================================================================
# 5. 분석
# ======================================================================
def test_summarize_decomposition_matches_hand_arithmetic_and_identities(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out)
    records = j.summarize(out, old_ref=refs['old'], new_ref=refs['new'])
    assert len(records) == 14 * 2
    r = next(x for x in records if x['cell_id'] == j.cell_ids()[3] and x['metric'] == 'worst_vo_p95_us')
    d = {q: [off_value(j.CONDITIONS[c][0], s) - m4_value(q, s, 3) for s in di.SEEDS] for q, c in j.QUADRANTS.items()}
    expect = {
        'd_A': d['A'], 'd_B': d['B'], 'd_C': d['C'], 'd_D': d['D'],
        'join_at_std': [c - b for c, b in zip(d['C'], d['B'])],
        'join_at_paper': [a - x for a, x in zip(d['A'], d['D'])],
        'timing_at_join': [a - c for a, c in zip(d['A'], d['C'])],
        'timing_at_nojoin': [x - b for x, b in zip(d['D'], d['B'])],
        'interaction': [(a - x) - (c - b) for a, x, c, b in zip(d['A'], d['D'], d['C'], d['B'])],
        'total': [a - b for a, b in zip(d['A'], d['B'])],
    }
    for prefix, values in expect.items():
        stats = mean_ci95(values)
        assert r[f'{prefix}_mean_ms'] == pytest.approx(stats['mean'] / 1000)
        assert r[f'{prefix}_ci95_low_ms'] == pytest.approx(stats['ci95_low'] / 1000)
        assert r[f'{prefix}_ci_above0'] == (stats['ci95_low'] > 0)
        assert r[f'{prefix}_ci_below0'] == (stats['ci95_high'] < 0)
    # 항등식: 전체 = 합류@표준 + 타이밍@합류 = 타이밍@합류없음 + 합류@옛
    assert r['total_mean_ms'] == pytest.approx(r['join_at_std_mean_ms'] + r['timing_at_join_mean_ms'])
    assert r['total_mean_ms'] == pytest.approx(r['timing_at_nojoin_mean_ms'] + r['join_at_paper_mean_ms'])
    # CI 반폭은 t = 2.776(n = 5)
    stats = mean_ci95(d['A'])
    assert stats['ci95_half'] == pytest.approx(2.776 * stats['std'] / 5 ** 0.5, rel=1e-3)
    assert r['m4_C_pedca_txops_mean'] == pytest.approx(5 + 6)                  # seed 4–8 평균 6
    summary = (out / 'summary.md').read_text(encoding='utf-8')
    assert '해석은 저자' in summary and '판정' not in summary.split('\n', 1)[1]
    assert (out / 'decomposition.csv').is_file() and (out / 'summary_manifest.json').is_file()
    counts = j.aggregate(records)
    assert counts[('worst_vo_p95_us', 'd_A')]['above'] == 14                  # 합성 값: 끔 옛 ≫ A


def test_identity_check_has_teeth():
    j.check_identities({q: [1.0, 2.0, 3.0, 4.0, 5.0] for q in j.QUADRANTS})
    broken = list(j.EFFECTS)
    broken[0] = ('total', 'broken', lambda d: d['A'] - d['B'] + 1.0)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(j, 'EFFECTS', tuple(broken))
        with pytest.raises(AssertionError):
            j.check_identities({q: [1.0] * 5 for q in j.QUADRANTS})


def test_summarize_refuses_missing_keys(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out, drop=('paper_nojoin', j.cell_ids()[5], 7))
    with pytest.raises(ValueError, match='없다'):
        j.summarize(out, old_ref=refs['old'], new_ref=refs['new'])


@pytest.mark.parametrize('case', ['not_exact', 'dirty', 'ref_changed', 'no_reproduction'])
def test_summarize_refuses_unverified_lineage(tmp_path, refs, case):
    out = tmp_path / 'out'
    write_lineage(out, refs, exact=case != 'not_exact', dirty=case == 'dirty')
    write_new_runs(out)
    if case == 'ref_changed':
        path = refs['new'] / j.cell_ids()[0] / 'runs.csv'
        rows, _ = di.load_runs(path)
        rows[0]['wall_s'] = 2.0
        di.write_runs(path, rows)
    if case == 'no_reproduction':
        (out / 'reproduction.json').unlink()
    with pytest.raises(ValueError):
        j.summarize(out, old_ref=refs['old'], new_ref=refs['new'])


# ======================================================================
# 6. 실행 안전장치 — 합성 실행
# ======================================================================
def fake_runner(monkeypatch, calls, refs=None, tamper=None):
    """`run_task`를 합성 행으로 바꾼다. refs를 주면 앵커 행은 기준 행 그대로(+ 다른 wall_s)."""
    def fake(task):
        calls.append(task.key)
        cell = j.cell_by_id(task.cell_id)
        if refs is not None:
            ref = j.reference_rows(refs[j.REFERENCE_OF[task.condition]], cell)[(task.combo, task.seed)]
            row = {**ref, 'wall_s': 99.0}
        else:
            row = base_row(task.combo, cell, task.seed)
        if tamper and tamper[0] == task.key:
            row[tamper[1]] = tamper[2]
        return with_condition(row, task.condition)
    monkeypatch.setattr(j, 'run_task', fake)


@NEEDS_GIT
def test_run_writes_per_condition_resume_skips_existing_keys(tmp_path, monkeypatch):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    cell = j.cell_ids()[0]
    j.run_main(out, conditions='std_join,paper_nojoin', cells_arg=cell, seeds_arg='4-5', allow_dirty=True)
    assert len(calls) == 4
    assert [r['seed'] for r in j.load_rows(out / 'std_join' / 'runs.csv')] == [4, 5]
    with pytest.raises(ValueError, match='--resume'):
        j.run_main(out, conditions='std_join', cells_arg=cell, seeds_arg='4-6', allow_dirty=True)
    calls.clear()
    j.run_main(out, conditions='std_join,paper_nojoin', cells_arg=cell, seeds_arg='4-6', resume=True, allow_dirty=True)
    assert sorted(calls) == sorted([(cell, j.CANDIDATE, 'std_join', 6), (cell, j.CANDIDATE, 'paper_nojoin', 6)])
    manifest = json.loads((out / j.MANIFEST).read_text(encoding='utf-8'))
    assert [i['status'] for i in manifest['invocations']] == ['completed', 'completed']
    assert manifest['invocations'][1]['skipped_existing'] == 4
    assert not (out / '.lock').exists()


def test_run_refuses_unknown_or_reused_condition_and_dry_run_starts_nothing(tmp_path, monkeypatch, capsys):
    calls = []
    fake_runner(monkeypatch, calls)
    for bad in ('bogus', 'paper_join'):
        with pytest.raises(ValueError):
            j.run_main(tmp_path / 'o', conditions=bad, allow_dirty=True)
    j.run_main(tmp_path / 'o', dry_run=True)
    assert json.loads(capsys.readouterr().out)['task_count'] == 140 and not calls
    assert not (tmp_path / 'o').exists()


@NEEDS_GIT
def test_run_refuses_dirty_sources_and_mixed_lineage(tmp_path, monkeypatch):
    calls = []
    fake_runner(monkeypatch, calls)
    monkeypatch.setattr(j, 'dirty_sources', lambda: '?? experiments/ds_cts_join_decomp.py')
    with pytest.raises(ValueError, match='깨끗'):
        j.run_main(tmp_path / 'o', cells_arg=j.cell_ids()[0], seeds_arg='4')
    j.run_main(tmp_path / 'o', cells_arg=j.cell_ids()[0], seeds_arg='4', allow_dirty=True)
    monkeypatch.setattr(j, 'source_hashes', lambda: {'other': 'sha'})
    with pytest.raises(ValueError, match='소스 SHA'):
        j.run_main(tmp_path / 'o', cells_arg=j.cell_ids()[0], seeds_arg='4-5', resume=True, allow_dirty=True)


def test_out_dir_inside_a_reference_is_refused(tmp_path, refs):
    with pytest.raises(ValueError, match='겹친다'):
        j.run_main(refs['old'] / 'x', old_ref=refs['old'], new_ref=refs['new'], allow_dirty=True)
    with pytest.raises(ValueError, match='겹친다'):
        j.run_anchor(refs['new'], old_ref=refs['old'], new_ref=refs['new'], allow_dirty=True)


@NEEDS_GIT
def test_anchor_exact_match_ignores_wall_s_and_needs_all_56_rows(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls, refs=refs)
    out = tmp_path / 'out'
    report = j.run_anchor(out, old_ref=refs['old'], new_ref=refs['new'], conditions='paper_join', allow_dirty=True)
    assert len(calls) == 28 and report['all_compared_match'] and not report['exact_match']
    assert j.main(['anchor', '--out', str(out), '--old-ref', str(refs['old']), '--new-ref', str(refs['new']),
                   '--conditions', 'std_nojoin', '--resume', '--allow-dirty']) == 0
    report = json.loads((out / 'reproduction.json').read_text(encoding='utf-8'))
    assert report['exact_match'] and report['compared_rows'] == 56 and report['fingerprint_mismatched_rows'] == 0
    assert all(r['written_by'] is not None for r in report['rows'])
    assert report['reference_python'] == dict(old='synthetic', new='synthetic')


@NEEDS_GIT
def test_anchor_reports_each_mismatching_column(tmp_path, monkeypatch, refs):
    cell = j.cell_ids()[2]
    key = (cell, j.OFF, 'paper_join', 4)
    calls = []
    fake_runner(monkeypatch, calls, refs=refs, tamper=(key, 'jain_vo_mean_latency', 0.9999999999999999))
    out = tmp_path / 'out'
    report = j.run_anchor(out, old_ref=refs['old'], new_ref=refs['new'], allow_dirty=True)
    assert not report['exact_match'] and report['mismatched_rows'] == 1
    bad = [r for r in report['rows'] if not r['match']][0]
    assert (bad['cell_id'], bad['combo'], bad['condition']) == key[:3]
    assert bad['mismatch_columns'] == ['jain_vo_mean_latency'] and bad['fingerprint_match']
    assert bad['max_float_rel_diff'] < 1e-15


@NEEDS_GIT
def test_failed_run_releases_the_lock_and_records_failed(tmp_path, monkeypatch):
    def boom(task):
        raise RuntimeError('시뮬레이터 실패')
    monkeypatch.setattr(j, 'run_task', boom)
    out = tmp_path / 'out'
    with pytest.raises(RuntimeError):
        j.run_main(out, cells_arg=j.cell_ids()[0], seeds_arg='4', allow_dirty=True)
    manifest = json.loads((out / j.MANIFEST).read_text(encoding='utf-8'))
    assert manifest['invocations'][-1]['status'] == 'failed' and not (out / '.lock').exists()
