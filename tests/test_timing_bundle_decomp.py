"""결정 137 타이밍 묶음 분해 러너(4-1k) — 묶음 분할·조건 훅 되읽기·4-1/4-1j 경로 동등성·몫 산술·실행 안전장치.

실제 5 s 실행은 하지 않는다. 시뮬레이터를 쓰는 시험은 짧은 에피소드(`default_inefficiency.EPISODE_US`를 바꾼다)로 돌고,
나머지는 합성 행이다.
"""
import copy
import dataclasses
import json
import subprocess
from pathlib import Path

import pytest

from experiments import default_inefficiency as di
from experiments import ds_cts_join_decomp as j
from experiments import oracle_grid as og
from experiments import timing_bundle_decomp as k
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.config import PAPER_PPDU_MODEL, PedcaConfig, PhyConfig, TimingConfig, apply_paper_timing, paper_timing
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


def std_cfg(num_sta=8, num_vo=2, seed=4, msdu=160):
    return og.build_config(og.DEFAULT_COMBO, num_sta, seed, episode_us=di.EPISODE_US, vo_msdu_bytes=msdu,
                           bandwidth_mhz=di.BANDWIDTH_MHZ, num_vo=num_vo)


def built(condition, num_sta=8, num_vo=2, seed=4, msdu=160):
    return k.build_config(k.Task(k.CANDIDATE, condition, num_sta, num_vo, seed, msdu))


def differing(a, b, cls):
    return {f.name for f in dataclasses.fields(cls) if getattr(a, f.name) != getattr(b, f.name)}


# ======================================================================
# 1. 묶음 분할 — 새로 다른 필드가 생기면 깨진다
# ======================================================================
def test_bundles_are_disjoint_and_cover_exactly_the_paper_vs_standard_fields():
    timing_diff = differing(paper_timing(), TimingConfig(), TimingConfig)
    base = std_cfg()
    assert base.phy == PhyConfig()                     # 4-1 셀의 PHY = 기본 PHY(80 MHz)
    paper = apply_paper_timing(copy.deepcopy(base))
    assert paper.timing == paper_timing()
    phy_diff = differing(paper.phy, PhyConfig(), PhyConfig)
    by_part = {'timing': [], 'phy': []}
    for _symbol, part, fields in k.BUNDLES.values():
        by_part[part].extend(fields)
    for fields in by_part.values():
        assert len(fields) == len(set(fields))          # 묶음끼리 겹치지 않는다
    assert set(by_part['timing']) == timing_diff
    assert set(by_part['phy']) == phy_diff
    assert timing_diff == {'sifs_time', 'pifs_time', 'non_ht_rx_phy_start_delay', 'eifs_ack_tx_time',
                           'block_ack_tx_time', 'legacy_response_timeout'}
    assert phy_diff == {'ppdu_model'}
    # 결정 137의 값 그대로
    assert [k.BUNDLES[b][0] for b in k.BUNDLE_ORDER] == ['①', '②', '③']
    assert (paper_timing().sifs_time, TimingConfig().sifs_time, paper_timing().pifs_time, TimingConfig().pifs_time) == (13, 16, 22, 25)
    assert (paper_timing().non_ht_rx_phy_start_delay, paper_timing().eifs_ack_tx_time, paper_timing().block_ack_tx_time,
            paper_timing().legacy_response_timeout) == (24, 32, 32, True)
    assert (TimingConfig().non_ht_rx_phy_start_delay, TimingConfig().eifs_ack_tx_time, TimingConfig().block_ack_tx_time,
            TimingConfig().legacy_response_timeout) == (20, 44, 60, False)
    assert (PAPER_PPDU_MODEL, PhyConfig().ppdu_model) == ('he_su_legacy_v2', 'uhr_mu')
    assert paper.phy.packet_extension_us == PhyConfig().packet_extension_us == 0
    assert paper.phy.uhr_sig_mcs == PhyConfig().uhr_sig_mcs == 0


def test_apply_paper_timing_changes_nothing_but_timing_phy_and_join():
    """묶음 밖에 숨은 차이가 없다: 옛 프리셋이 바꾸는 SimConfig 최상위 필드는 timing·phy·pedca(합류)뿐."""
    base = std_cfg()
    paper = apply_paper_timing(copy.deepcopy(base))
    top = {f.name for f in dataclasses.fields(type(base)) if getattr(base, f.name) != getattr(paper, f.name)}
    assert top == {'timing', 'phy', 'pedca', 'bss'}
    assert differing(base.pedca, paper.pedca, PedcaConfig) == {'legacy_ds_cts_join'}
    for b0, b1 in zip(base.bss, paper.bss):
        assert {f.name for f in dataclasses.fields(type(b0)) if getattr(b0, f.name) != getattr(b1, f.name)} == {'pedca'}
        assert differing(b0.pedca, b1.pedca, PedcaConfig) == {'legacy_ds_cts_join'}


@pytest.mark.parametrize('cell', [(8, 2, 4, 160), (16, 12, 7, 16000), (4, 1, 8, 160)])
def test_all_three_bundles_on_the_base_equal_the_standard_config(cell):
    num_sta, num_vo, seed, msdu = cell
    cfg = built('paper_all_std', num_sta, num_vo, seed, msdu)
    assert cfg.timing == TimingConfig() and cfg.phy == PhyConfig()
    assert cfg.pedca.legacy_ds_cts_join is False and all(b.pedca.legacy_ds_cts_join is False for b in cfg.bss)
    assert cfg == std_cfg(num_sta, num_vo, seed, msdu)        # SimConfig 전체가 같다
    assert built('std_nojoin', num_sta, num_vo, seed, msdu) == cfg


def test_base_equals_4_1j_quadrant_d_config():
    task = k.Task(k.CANDIDATE, 'paper_nojoin', 16, 8, 4, 1600)
    assert k.build_config(task) == j._build(task)
    cfg = k.build_config(task)
    assert cfg.timing == paper_timing() and cfg.phy.ppdu_model == PAPER_PPDU_MODEL
    assert cfg.pedca.legacy_ds_cts_join is False and all(b.pedca.legacy_ds_cts_join is False for b in cfg.bss)


@pytest.mark.parametrize('bundle', list(k.BUNDLES))
def test_each_single_bundle_condition_changes_only_its_fields(bundle):
    condition = {'ifs': 'paper_ifs_std', 'resp': 'paper_resp_std', 'ppdu': 'paper_ppdu_std'}[bundle]
    assert k.CONDITIONS[condition] == (bundle,)
    base, cfg = built('paper_nojoin'), built(condition)
    _symbol, part, fields = k.BUNDLES[bundle]
    timing_diff = differing(base.timing, cfg.timing, TimingConfig)
    phy_diff = differing(base.phy, cfg.phy, PhyConfig)
    assert (timing_diff, phy_diff) == ((set(fields), set()) if part == 'timing' else (set(), set(fields)))
    for f in fields:          # 바뀐 값 = 표준 기본값
        assert getattr(getattr(cfg, part), f) == getattr(TimingConfig() if part == 'timing' else PhyConfig(), f)
    # timing·phy 밖은 출발점과 같다(합류 끔 포함)
    assert dataclasses.replace(cfg, timing=base.timing, phy=base.phy) == base


# ======================================================================
# 2. 조건 훅 되읽기
# ======================================================================
@pytest.mark.parametrize('condition', list(k.CONDITIONS))
def test_condition_reads_back_on_the_built_simulator(short, condition):
    sim = Simulator(built(condition))
    back = k.read_condition(sim, condition)
    want = k.expected_columns(condition)
    assert {c: back[c] for c in want} == want
    assert tuple(back) == k.CONDITION_COLUMNS
    assert back['cfg_data_rx_phy_start_delay_us'] == (40 if back['cfg_ppdu_model'] == 'uhr_mu' else 24)
    assert all(s.pedca_params.legacy_ds_cts_join is False for s in sim.stations)
    assert k.bundles_label(condition) == {'paper_nojoin': '없음', 'paper_ifs_std': '①', 'paper_resp_std': '②',
                                          'paper_ppdu_std': '③', 'paper_all_std': '①②③', 'std_nojoin': '①②③'}[condition]


def test_read_condition_refuses_mismatches(short):
    sim = Simulator(built('paper_ifs_std'))
    for other in ('paper_nojoin', 'paper_resp_std', 'paper_ppdu_std', 'paper_all_std'):
        with pytest.raises(RuntimeError):
            k.read_condition(sim, other)
    sim.stations[1].pedca_params = PedcaConfig(legacy_ds_cts_join=True)       # STA 하나만 합류 켬
    with pytest.raises(RuntimeError, match='합류'):
        k.read_condition(sim, 'paper_ifs_std')
    cfg = built('paper_resp_std')
    cfg.bss[0].pedca.legacy_ds_cts_join = True                                  # BSS 하나만 합류 켬
    with pytest.raises(RuntimeError):
        k.read_condition(Simulator(cfg), 'paper_resp_std')
    cfg = built('paper_ppdu_std')
    cfg.phy = dataclasses.replace(cfg.phy, uhr_sig_mcs=1)                       # PPDU 모델 몫이 다른 값
    with pytest.raises(RuntimeError, match='PHY'):
        k.read_condition(Simulator(cfg), 'paper_ppdu_std')
    with pytest.raises(ValueError):
        k.apply_condition(std_cfg(), 'bogus')
    with pytest.raises(RuntimeError):
        k.apply_condition(apply_paper_timing(std_cfg()), 'std_nojoin')         # 도착점은 기본 설정만 받는다


# ======================================================================
# 3. 4-1 / 4-1j 경로와의 동등성
# ======================================================================
def _repro(row):
    return {c: row[c] for c in k.REPRODUCTION_COLUMNS}


def test_partition_and_endpoint_rows_equal_the_4_1_rows(short):
    """세 묶음을 모두 바꾼 행 = 표준 행 = 4-1 경로의 행(M4·끔, 0.1 s)."""
    m4_all = k.run_task(k.Task(k.CANDIDATE, 'paper_all_std', 8, 2, 4, 160))
    m4_std = k.run_task(k.Task(k.CANDIDATE, 'std_nojoin', 8, 2, 4, 160))
    assert tuple(m4_all) == k.RUN_COLUMNS
    assert _repro(m4_all) == _repro(m4_std) == _repro(di.run_task(di.Task(di.DEFAULT, 8, 2, 4, 160)))
    off_all = k.run_task(k.Task(k.OFF, 'paper_all_std', 8, 2, 4, 160))
    assert _repro(off_all) == _repro(di.run_off_task(di.Task(di.OFF, 8, 2, 4, 160)))


def test_base_rows_equal_4_1j_quadrant_d_and_the_old_off_row(short):
    mine = k.run_task(k.Task(k.CANDIDATE, 'paper_nojoin', 8, 2, 4, 160))
    theirs = j.run_task(j.Task(j.CANDIDATE, 'paper_nojoin', 8, 2, 4, 160))
    assert _repro(mine) == _repro(theirs)
    assert (mine['cfg_sifs_us'], mine['cfg_ppdu_model'], mine['cfg_join_all']) == (
        theirs['cfg_sifs_us'], theirs['cfg_ppdu_model'], theirs['cfg_join_all'])
    # 끔은 합류 플래그를 읽지 않는다: 합류 끔(이 러너) = 합류 켬(옛 4-1·4-1j `paper_join`)
    off = k.run_task(k.Task(k.OFF, 'paper_nojoin', 8, 2, 4, 160))
    assert _repro(off) == _repro(j.run_task(j.Task(j.OFF, 'paper_join', 8, 2, 4, 160)))


def test_each_bundle_moves_the_m4_trajectory(short):
    """혼합 16/8/160 seed 4, 0.1 s: 세 묶음 모두 출발점과 다른 궤적을 낸다(바꾼 필드가 실제로 읽힌다)."""
    base = k.run_task(k.Task(k.CANDIDATE, 'paper_nojoin', 16, 8, 4, 160))['fingerprint']
    prints = {c: k.run_task(k.Task(k.CANDIDATE, c, 16, 8, 4, 160))['fingerprint'] for c in k.NEW_CONDITIONS}
    assert all(p != base for p in prints.values()) and len(set(prints.values())) == 3


def test_csv_round_trip_of_a_real_row(short, tmp_path):
    row = k.run_task(k.Task(k.OFF, 'paper_resp_std', 8, 2, 4, 160))
    path = tmp_path / 'runs.csv'
    k.append_row(path, row)
    assert k.load_rows(path) == [row]
    k.append_row(path, row)
    with pytest.raises(ValueError, match='둘 이상'):
        k.load_rows(path)


def test_unknowns_are_refused():
    with pytest.raises(ValueError):
        k.run_task(k.Task(k.CANDIDATE, 'bogus', 8, 2, 4, 160))
    with pytest.raises(ValueError):
        k.run_task(k.Task('a2_cw7-7_ds0_p4_q1', 'paper_ifs_std', 8, 2, 4, 160))
    for bad in ('paper_nojoin', 'std_nojoin', 'paper_all_std', 'bogus', 'paper_ifs_std,paper_ifs_std'):
        with pytest.raises(ValueError):
            k.normalize_conditions(bad)
    with pytest.raises(ValueError):
        k.normalize_groups('base_m4,bogus')
    assert k.normalize_groups('partition,base_off') == ['base_off', 'partition']


# ======================================================================
# 4. 작업 수(dry-run)
# ======================================================================
def test_dry_run_task_counts(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(k, 'run_task', lambda t: pytest.fail('dry-run이 실행했다'))
    k.run_main(tmp_path / 'o', dry_run=True)
    plan = json.loads(capsys.readouterr().out)
    assert plan['task_count'] == 420 == 3 * 2 * 14 * 5 and plan['conditions'] == list(k.NEW_CONDITIONS)
    k.run_anchor(tmp_path / 'o', dry_run=True)
    plan = json.loads(capsys.readouterr().out)
    assert plan['task_count'] == 84
    assert {g: v['task_count'] for g, v in plan['groups'].items()} == dict(base_off=14, base_m4=14, std=28, partition=28)
    assert {g: v['reference'] for g, v in plan['groups'].items()} == dict(base_off='old', base_m4='join', std='new',
                                                                          partition='new')
    k.run_anchor(tmp_path / 'o', dry_run=True, groups='partition')
    assert json.loads(capsys.readouterr().out)['task_count'] == 28
    assert not (tmp_path / 'o').exists()
    tasks = k.main_tasks(k.NEW_CONDITIONS, k.cell_ids(), k.SEEDS)
    assert len({t.key for t in tasks}) == 420
    assert {t.combo for t in tasks} == {k.CANDIDATE, k.OFF}


# ======================================================================
# 5. 합성 기록
# ======================================================================
def base_row(label, cell, seed, p95=1000.0, p99=1200.0):
    row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
    if label == di.OFF:
        row.update({c: None for c in di.OFF_UNDEFINED_COLUMNS}, is_default=False, grid='pedca_off',
                   cfg_num_pedca=0, pedca_on=False, ds_transmitted=0, pedca_txops=0, collision_rate=0.02 * seed)
    else:
        combo = og.Combo(**parse_combo_label(label))
        row.update(**combo.pedca_fields(), is_default=combo == og.DEFAULT_COMBO, grid='coarse',
                   cfg_sta_view=label, cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=cell['num_vo'], pedca_on=True,
                   ds_transmitted=10 + seed, pedca_txops=5 + seed, collision_rate=0.01 * seed)
    row.update(combo=label, num_sta=cell['num_sta'], num_vo=cell['num_vo'], seed=seed, episode_us=5_000_000,
               vo_msdu_bytes=cell['vo_msdu_bytes'], bandwidth_mhz=80, cfg_ap_edca_cwmax_be=63,
               cfg_be_aifsn_sta=3, cfg_be_aifsn_ap=3, worst_vo_p95_us=float(p95), worst_vo_p99_us=float(p99),
               worst_vo_sta=1, fingerprint='a' * 64, wall_s=1.0, be_txops=100, be_txops_sta=80, be_txops_ap=20,
               ap_txop_share=.2, drops_retry=0, drops_lifetime=0, vo_drops_retry=0, vo_drops_lifetime=0)
    return {c: row[c] for c in di.RUN_COLUMNS}


def with_cond(row, condition):
    cols = k.expected_columns(condition)
    cols['cfg_data_rx_phy_start_delay_us'] = k.DATA_RX_PHY_START_DELAY_US[cols['cfg_ppdu_model']]
    return {**{c: row[c] for c in di.RUN_COLUMNS}, **{c: cols[c] for c in k.CONDITION_COLUMNS}}


def with_4_1j(row):
    return {**{c: row[c] for c in di.RUN_COLUMNS}, 'condition': 'paper_nojoin', 'timing': 'paper', 'ds_cts_join': False,
            'cfg_sifs_us': 13, 'cfg_ppdu_model': PAPER_PPDU_MODEL, 'cfg_join_all': False}


#: 합성 값(us) — 조건·seed마다 다르게(CI 폭이 0이 아니도록), 셀 번호를 더한다.
def off_value(key, seed, index):
    return {'base': 2000.0 + 10 * seed, 'ifs': 1900.0 + seed * seed, 'resp': 1950.0 + 3 * seed,
            'ppdu': 1800.0 + 5 * seed, 'std': 1000.0 + 10 * seed}[key] + index


def m4_value(key, seed, index):
    return {'base': 1700.0 - 2 * seed, 'ifs': 1650.0 + seed, 'resp': 1690.0 - seed, 'ppdu': 1500.0 + 4 * seed,
            'std': 1000.0 + 7 * seed}[key] + 2 * index


def write_reference(root, key):
    """옛(base 끔)·새(std) 4-1 기록 모양의 합성 폴더 — 14셀 × 8후보 × seed 4–8."""
    python = '3.14.5 (main) [Clang]' if key == 'base' else '3.12.15 (x)\n[PyPy 8.0.1]'
    for index, cell in enumerate(j.cells()):
        rows = []
        for label in di.CANDIDATES:
            for seed in di.SEEDS:
                if label == di.OFF:
                    v = off_value(key, seed, index)
                elif label == di.DEFAULT:
                    v = m4_value(key, seed, index) if key == 'std' else 1500.0   # 옛 4-1 M4(합류 켬)는 쓰지 않는다
                else:
                    v = 900.0
                rows.append(base_row(label, cell, seed, p95=v, p99=v + 100 + seed))
        (root / cell['cell_id']).mkdir(parents=True)
        di.write_runs(root / cell['cell_id'] / 'runs.csv', rows)
    di.write_json(root / 'run_manifest.json', dict(python=python))
    return root


def write_join_ref(root, *, exact=True, tamper=None):
    """4-1j 출력 모양: paper_nojoin/runs.csv(M4 70행), reproduction.json, run_manifest.json."""
    keys = []
    for index, cell in enumerate(j.cells()):
        for seed in di.SEEDS:
            v = m4_value('base', seed, index)
            row = with_4_1j(base_row(di.DEFAULT, cell, seed, p95=v, p99=v + 50))
            if tamper and tamper[0] == (cell['cell_id'], seed):
                row.update(tamper[1])
            j.append_row(root / 'paper_nojoin' / 'runs.csv', row)
            keys.append(j.key_text(j.row_key(row)))
    di.write_json(root / 'reproduction.json', dict(exact_match=exact))
    di.write_json(root / j.MANIFEST, dict(experiment=j.EXPERIMENT, invocations=[
        dict(action='run', source_sha256={'x': 'y'}, dirty=False, implementation='PyPy', python='3.12.15 (x)',
             row_keys_written=keys)]))
    return root


@pytest.fixture
def refs(tmp_path):
    return dict(old=write_reference(tmp_path / 'old', 'base'), new=write_reference(tmp_path / 'new', 'std'),
                join=write_join_ref(tmp_path / 'join'))


def ref_kwargs(refs):
    return dict(old_ref=refs['old'], new_ref=refs['new'], join_ref=refs['join'])


def write_new_runs(out, *, drop=None):
    for key, condition in (('ifs', 'paper_ifs_std'), ('resp', 'paper_resp_std'), ('ppdu', 'paper_ppdu_std')):
        for index, cell in enumerate(j.cells()):
            for seed in di.SEEDS:
                for combo, fn in ((k.CANDIDATE, m4_value), (k.OFF, off_value)):
                    if drop == (condition, combo, cell['cell_id'], seed):
                        continue
                    v = fn(key, seed, index)
                    k.append_row(out / condition / 'runs.csv',
                                 with_cond(base_row(combo, cell, seed, p95=v, p99=v + 100 + seed), condition))


def write_lineage(out, refs, *, exact=True, partition=True, dirty=False):
    out.mkdir(parents=True, exist_ok=True)
    di.write_json(out / 'reproduction.json', dict(exact_match=exact, partition_exact_match=partition, seed=4,
                                                  references=k.reference_files(refs), matched_rows=84, expected_rows=84,
                                                  groups={}))
    di.write_json(out / k.MANIFEST, dict(experiment=k.EXPERIMENT, invocations=[
        dict(action='anchor', source_sha256={'x': 'y'}, dirty=dirty, git_head='a' * 40, implementation='PyPy',
             status='completed')]))


# ======================================================================
# 6. 분석 산술
# ======================================================================
def test_summarize_matches_hand_arithmetic(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out)
    records = k.summarize(out, **ref_kwargs(refs))
    assert len(records) == 14 * 2
    index = 3
    r = next(x for x in records if x['cell_id'] == j.cell_ids()[index] and x['metric'] == 'worst_vo_p95_us')
    S = di.SEEDS
    off = {key: [off_value(key, s, index) for s in S] for key in k.KEYS}
    m4 = {key: [m4_value(key, s, index) for s in S] for key in k.KEYS}
    gap = {key: [o - m for o, m in zip(off[key], m4[key])] for key in k.KEYS}
    for key in k.KEYS:
        stats = mean_ci95(gap[key])
        assert r[f'delta_{key}_mean_ms'] == pytest.approx(stats['mean'] / 1000)
        assert r[f'delta_{key}_ci95_low_ms'] == pytest.approx(stats['ci95_low'] / 1000)
        assert r[f'delta_{key}_ci95_high_ms'] == pytest.approx(stats['ci95_high'] / 1000)
        assert r[f'delta_{key}_ci_above0'] == (stats['ci95_low'] > 0)
        assert r[f'off_{key}_mean_ms'] == pytest.approx(sum(off[key]) / 5 / 1000)
    levels = dict(gap=gap, off=off, m4=m4)
    for q, lv in levels.items():
        eff = {b: [lv['base'][i] - lv[b][i] for i in range(5)] for b in ('ifs', 'resp', 'ppdu')}
        total = [lv['base'][i] - lv['std'][i] for i in range(5)]
        resid = [total[i] - eff['ifs'][i] - eff['resp'][i] - eff['ppdu'][i] for i in range(5)]
        for name, values in (*eff.items(), ('total', total), ('resid', resid)):
            stats = mean_ci95(values)
            assert r[f'{q}_eff_{name}_mean_ms'] == pytest.approx(stats['mean'] / 1000), (q, name)
            assert r[f'{q}_eff_{name}_ci95_low_ms'] == pytest.approx(stats['ci95_low'] / 1000), (q, name)
            assert r[f'{q}_eff_{name}_ci_above0'] == (stats['ci95_low'] > 0)
            assert r[f'{q}_eff_{name}_ci_below0'] == (stats['ci95_high'] < 0)
            assert json.loads(r[f'{q}_eff_{name}_per_seed_ms']) == pytest.approx([v / 1000 for v in values])
    # 부호: 표준으로 바꿔 차이가 줄면 양수(합성 값: ① 몫 = (300 + 12s) − (250 + s² − s) …)
    assert r['gap_eff_total_mean_ms'] > 0
    # 차이 몫 = 끔 몫 − M4 몫, 전체 = Σ 몫 + 잔차
    for name in ('ifs', 'resp', 'ppdu', 'total', 'resid'):
        assert r[f'gap_eff_{name}_mean_ms'] == pytest.approx(r[f'off_eff_{name}_mean_ms'] - r[f'm4_eff_{name}_mean_ms'])
    assert r['gap_eff_total_mean_ms'] == pytest.approx(sum(r[f'gap_eff_{b}_mean_ms'] for b in ('ifs', 'resp', 'ppdu', 'resid')))
    # 잔차가 0이 아닌 합성 값(상호작용이 있으면 잡힌다)
    assert abs(r['gap_eff_resid_mean_ms']) > 0
    assert r['m4_base_pedca_txops_mean'] == pytest.approx(5 + 6) and r['off_std_collision_rate_mean'] == pytest.approx(0.12)
    # 열 이름이 겹치지 않는다(조건별 Δ `delta_*`와 몫 `<수준>_eff_*` — 한때 `gap_ifs`가 둘을 덮어썼다)
    prefixes = k.aggregate_prefixes()
    assert len(prefixes) == len(set(prefixes)) == len(k.KEYS) + len(k.QUANTITIES) * len(k.EFFECTS)
    stat_cols = [f'{p}_{s}' for p in prefixes for s in ('mean_ms', 'ci95_low_ms', 'ci95_high_ms', 'ci_above0',
                                                        'ci_below0', 'per_seed_ms')]
    assert set(stat_cols) <= set(r) and len(stat_cols) == len(set(stat_cols))
    counts = k.aggregate(records)
    c = counts[('worst_vo_p95_us', 'gap_eff_resid')]
    means = [x['gap_eff_resid_mean_ms'] for x in records if x['metric'] == 'worst_vo_p95_us']
    assert c['cells'] == 14 and c['mean_of_cell_means_ms'] == pytest.approx(sum(means) / 14)
    assert (c['min_ms'], c['max_ms']) == (min(means), max(means))
    summary = (out / 'summary.md').read_text(encoding='utf-8')
    assert '해석은 저자' in summary and '판정' not in summary
    for f in ('decomposition.csv', 'aggregate.csv', 'summary_manifest.json'):
        assert (out / f).is_file()


def test_seed_pairing_uses_same_seed_rows(tmp_path, refs):
    """seed 순서가 섞인 파일이어도 몫은 같은 seed끼리 뺀다(행 순서에 기대지 않는다)."""
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out)
    path = out / 'paper_ifs_std' / 'runs.csv'
    lines = path.read_text(encoding='utf-8').splitlines()
    path.write_text('\n'.join([lines[0], *reversed(lines[1:])]) + '\n', encoding='utf-8')
    r = next(x for x in k.summarize(out, **ref_kwargs(refs))
             if x['cell_id'] == j.cell_ids()[0] and x['metric'] == 'worst_vo_p95_us')
    want = [(off_value('base', s, 0) - m4_value('base', s, 0)) - (off_value('ifs', s, 0) - m4_value('ifs', s, 0))
            for s in di.SEEDS]
    assert json.loads(r['gap_eff_ifs_per_seed_ms']) == pytest.approx([v / 1000 for v in want])


def test_identity_check_has_teeth():
    levels = {key: dict(off=[3.0, 4.0, 5.0, 6.0, 7.0], m4=[1.0, 1.0, 2.0, 2.0, 3.0]) for key in k.KEYS}
    for lv in levels.values():
        lv['gap'] = [o - m for o, m in zip(lv['off'], lv['m4'])]
    effects = k.effects_per_seed(levels)
    k.check_identities(levels, effects)
    effects['gap']['resid'][2] += 1.0
    with pytest.raises(AssertionError):
        k.check_identities(levels, effects)
    effects = k.effects_per_seed(levels)
    levels['ifs']['gap'][0] += 1.0
    with pytest.raises(AssertionError):
        k.check_identities(levels, effects)


def test_summarize_refuses_missing_rows(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out, drop=('paper_ppdu_std', k.OFF, j.cell_ids()[5], 7))
    with pytest.raises(ValueError, match='없다'):
        k.summarize(out, **ref_kwargs(refs))


@pytest.mark.parametrize('case', ['not_exact', 'partition_not_exact', 'dirty', 'ref_changed', 'join_changed',
                                  'no_reproduction', 'join_not_exact'])
def test_summarize_refuses_unverified_lineage(tmp_path, refs, case):
    out = tmp_path / 'out'
    if case == 'join_not_exact':
        di.write_json(refs['join'] / 'reproduction.json', dict(exact_match=False))
    write_lineage(out, refs, exact=case != 'not_exact', partition=case != 'partition_not_exact', dirty=case == 'dirty')
    write_new_runs(out)
    if case == 'ref_changed':
        path = refs['old'] / j.cell_ids()[0] / 'runs.csv'
        rows, _ = di.load_runs(path)
        rows[0]['wall_s'] = 2.0
        di.write_runs(path, rows)
    if case == 'join_changed':
        manifest = json.loads((refs['join'] / j.MANIFEST).read_text(encoding='utf-8'))
        manifest['note'] = 'changed'
        di.write_json(refs['join'] / j.MANIFEST, manifest)
    if case == 'no_reproduction':
        (out / 'reproduction.json').unlink()
    with pytest.raises(ValueError):
        k.summarize(out, **ref_kwargs(refs))


def test_join_base_refuses_rows_from_another_condition(tmp_path):
    """4-1j 폴더의 `paper_nojoin` 파일에 다른 칸(합류 켬·표준) 행이 있으면 출발점으로 받지 않는다."""
    cell = j.cells()[0]
    root = write_join_ref(tmp_path / 'join', tamper=((cell['cell_id'], 6), dict(
        condition='paper_join', ds_cts_join=True, cfg_join_all=True)))
    with pytest.raises(ValueError, match='출발점이 아닌'):
        k.load_join_base(root)
    ok = write_join_ref(tmp_path / 'join2')
    assert len(k.load_join_base(ok)) == 70


# ======================================================================
# 7. 실행 안전장치 — 합성 실행
# ======================================================================
def fake_runner(monkeypatch, calls, refs=None, tamper=None):
    """`run_task`를 합성 행으로 바꾼다. refs를 주면 앵커 행은 기준 행 그대로(+ 다른 wall_s)."""
    def fake(task):
        calls.append(task.key)
        cell = j.cell_by_id(task.cell_id)
        if refs is not None:
            group = k.anchor_group_of(task.combo, task.condition)
            which = k.ANCHOR_GROUPS[group][1]
            if which == 'join':
                ref = k.load_join_base(refs['join'])[(task.cell_id, task.seed)]
            else:
                ref = j.reference_rows(refs[which], cell)[(task.combo, task.seed)]
            row = {**ref, 'wall_s': 99.0}
        else:
            row = base_row(task.combo, cell, task.seed)
        if tamper and tamper[0] == task.key:
            row[tamper[1]] = tamper[2]
        return with_cond(row, task.condition)
    monkeypatch.setattr(k, 'run_task', fake)


@NEEDS_GIT
def test_run_writes_per_condition_and_resume_skips_finished_tasks(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    cell = j.cell_ids()[0]
    kw = dict(cells_arg=cell, allow_dirty=True, **ref_kwargs(refs))
    k.run_main(out, conditions='paper_ifs_std,paper_ppdu_std', seeds_arg='4-5', **kw)
    assert len(calls) == 2 * 2 * 2
    rows = k.load_rows(out / 'paper_ifs_std' / 'runs.csv')
    assert sorted((r['combo'], r['seed']) for r in rows) == sorted((c, s) for c in (k.CANDIDATE, k.OFF) for s in (4, 5))
    assert not (out / 'paper_resp_std').exists()
    with pytest.raises(ValueError, match='--resume'):
        k.run_main(out, conditions='paper_ifs_std', seeds_arg='4-6', **kw)
    calls.clear()
    k.run_main(out, seeds_arg='4-6', resume=True, **kw)
    assert sorted(calls) == sorted(
        [(cell, combo, 'paper_ifs_std', 6) for combo in (k.CANDIDATE, k.OFF)]
        + [(cell, combo, 'paper_ppdu_std', 6) for combo in (k.CANDIDATE, k.OFF)]
        + [(cell, combo, 'paper_resp_std', s) for combo in (k.CANDIDATE, k.OFF) for s in (4, 5, 6)])
    calls.clear()
    k.run_main(out, seeds_arg='4-6', resume=True, **kw)                     # 다 끝났으면 아무것도 돌지 않는다
    assert calls == []
    manifest = json.loads((out / k.MANIFEST).read_text(encoding='utf-8'))
    assert [i['status'] for i in manifest['invocations']] == ['completed'] * 3
    assert manifest['invocations'][1]['skipped_existing'] == 8 and manifest['invocations'][2]['skipped_existing'] == 18
    assert not (out / '.lock').exists()


@NEEDS_GIT
def test_resume_refuses_stray_or_misplaced_rows(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    kw = dict(cells_arg=j.cell_ids()[0], allow_dirty=True, **ref_kwargs(refs))
    k.run_main(out, conditions='paper_ifs_std', seeds_arg='4', **kw)
    stray = with_cond(base_row(k.CANDIDATE, j.cells()[0], 4), 'paper_resp_std')     # 다른 조건 행을 ① 파일에
    k.append_row(out / 'paper_ifs_std' / 'runs.csv', stray)
    with pytest.raises(ValueError, match='섞였다'):
        k.run_main(out, conditions='paper_ifs_std', seeds_arg='4-5', resume=True, **kw)
    (out / k.MANIFEST).unlink()
    with pytest.raises(ValueError, match='계보'):
        k.run_main(out, conditions='paper_resp_std', seeds_arg='4', resume=True, **kw)


@NEEDS_GIT
def test_truncated_row_is_refused_on_resume(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    kw = dict(cells_arg=j.cell_ids()[0], allow_dirty=True, **ref_kwargs(refs))
    k.run_main(out, conditions='paper_resp_std', seeds_arg='4', **kw)
    path = out / 'paper_resp_std' / 'runs.csv'
    text = path.read_text(encoding='utf-8')
    path.write_text(text[: len(text) - 40], encoding='utf-8')              # 중단된 마지막 줄
    with pytest.raises(ValueError, match='깨진 행'):
        k.run_main(out, conditions='paper_resp_std', seeds_arg='4-5', resume=True, **kw)


@NEEDS_GIT
def test_run_refuses_dirty_sources_and_mixed_lineage(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    kw = dict(cells_arg=j.cell_ids()[0], **ref_kwargs(refs))
    monkeypatch.setattr(k, 'dirty_sources', lambda: '?? experiments/timing_bundle_decomp.py')
    with pytest.raises(ValueError, match='깨끗'):
        k.run_main(tmp_path / 'o', seeds_arg='4', **kw)
    k.run_main(tmp_path / 'o', seeds_arg='4', allow_dirty=True, **kw)
    monkeypatch.setattr(k, 'source_hashes', lambda: {'other': 'sha'})
    with pytest.raises(ValueError, match='소스 SHA'):
        k.run_main(tmp_path / 'o', seeds_arg='4-5', resume=True, allow_dirty=True, **kw)


def test_out_dir_overlapping_any_reference_is_refused(tmp_path, refs):
    for name in ('old', 'new', 'join'):
        with pytest.raises(ValueError, match='겹친다'):
            k.run_main(refs[name] / 'x', allow_dirty=True, **ref_kwargs(refs))
    with pytest.raises(ValueError, match='겹친다'):
        k.run_anchor(refs['join'], allow_dirty=True, **ref_kwargs(refs))


@NEEDS_GIT
def test_anchor_groups_per_interpreter_then_exact_match(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls, refs=refs)
    out = tmp_path / 'out'
    report = k.run_anchor(out, groups='base_off', allow_dirty=True, **ref_kwargs(refs))
    assert len(calls) == 14 and report['all_compared_match'] and not report['exact_match']
    assert report['groups']['base_off']['exact_match'] and not report['partition_exact_match']
    assert all(r['reference_implementation'] == 'CPython' for r in report['rows'])
    assert k.main(['anchor', '--out', str(out), '--old-ref', str(refs['old']), '--new-ref', str(refs['new']),
                   '--join-ref', str(refs['join']), '--groups', 'base_m4,std,partition', '--resume',
                   '--allow-dirty']) == 0
    report = json.loads((out / 'reproduction.json').read_text(encoding='utf-8'))
    assert report['exact_match'] and report['partition_exact_match'] and report['compared_rows'] == 84
    assert {g: v['matched_rows'] for g, v in report['groups'].items()} == dict(base_off=14, base_m4=14, std=28,
                                                                               partition=28)
    impl = {r['group']: r['reference_implementation'] for r in report['rows']}
    assert impl == dict(base_off='CPython', base_m4='PyPy', std='PyPy', partition='PyPy')
    assert all(r['written_by'] is not None for r in report['rows'])
    # 시험은 CPython으로 돈다 → PyPy 기준 행은 인터프리터 불일치로 표시되지만 판정(exact_match)은 값으로만 한다
    assert report['interpreter_mismatched_rows'] == sum(1 for r in report['rows']
                                                        if r['reference_implementation'] != r['written_by']['implementation'])
    assert set(report['references']) == {'old', 'new', 'join'}


@NEEDS_GIT
def test_anchor_reports_mismatch_and_summarize_refuses(tmp_path, monkeypatch, refs):
    cell = j.cell_ids()[2]
    key = (cell, k.OFF, 'paper_all_std', 4)
    calls = []
    fake_runner(monkeypatch, calls, refs=refs, tamper=(key, 'jain_vo_mean_latency', 0.9999999999999999))
    out = tmp_path / 'out'
    report = k.run_anchor(out, allow_dirty=True, **ref_kwargs(refs))
    assert not report['exact_match'] and not report['partition_exact_match'] and report['mismatched_rows'] == 1
    assert report['groups']['std']['exact_match']
    bad = [r for r in report['rows'] if not r['match']][0]
    assert (bad['group'], bad['cell_id'], bad['combo'], bad['condition']) == ('partition', *key[:3])
    assert bad['mismatch_columns'] == ['jain_vo_mean_latency'] and bad['fingerprint_match']
    write_new_runs(out)
    with pytest.raises(ValueError, match='exact_match'):
        k.summarize(out, allow_dirty=True, **ref_kwargs(refs))


def test_anchor_against_4_1j_also_compares_readback_columns(monkeypatch, refs):
    """4-1j 행과는 44열에 더해 되읽기 열(SIFS·PPDU·합류)까지 맞댄다."""
    cell = j.cells()[1]
    keyed = k.load_join_base(refs['join'])
    ref = keyed[(cell['cell_id'], 4)]
    mine = with_cond(ref, 'paper_nojoin')
    assert [r['match'] for r in k.compare_anchor([mine], refs)] == [True]
    keyed = {**keyed, (cell['cell_id'], 4): {**ref, 'cfg_join_all': True}}
    monkeypatch.setattr(k, 'load_join_base', lambda _root: keyed)
    (got,) = k.compare_anchor([mine], refs)
    assert not got['match'] and got['mismatch_columns'] == ['cfg_join_all'] and got['fingerprint_match']


@NEEDS_GIT
def test_failed_run_releases_the_lock_and_records_failed(tmp_path, monkeypatch, refs):
    def boom(task):
        raise RuntimeError('시뮬레이터 실패')
    monkeypatch.setattr(k, 'run_task', boom)
    out = tmp_path / 'out'
    with pytest.raises(RuntimeError):
        k.run_main(out, cells_arg=j.cell_ids()[0], seeds_arg='4', allow_dirty=True, **ref_kwargs(refs))
    manifest = json.loads((out / k.MANIFEST).read_text(encoding='utf-8'))
    assert manifest['invocations'][-1]['status'] == 'failed' and not (out / '.lock').exists()
