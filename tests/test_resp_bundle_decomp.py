"""4-1l 응답·타임아웃 묶음 네 값 분해 러너 — 4-1k ②와의 대응, 조건 훅, 필드 결합(퇴화 조건), 4-1k 경로 동등성, 작업 수,
몫·짝 상호작용 산술, 요약 거부, 재개.

실제 5 s 실행은 하지 않는다. 시뮬레이터를 쓰는 시험은 짧은 에피소드(`default_inefficiency.EPISODE_US`를 바꾼다)로 돌고,
나머지는 합성 행이다.
"""
import dataclasses
import json
import math
import subprocess
from pathlib import Path

import pytest

from experiments import default_inefficiency as di
from experiments import ds_cts_join_decomp as j
from experiments import oracle_grid as og
from experiments import resp_bundle_decomp as r
from experiments import timing_bundle_decomp as k
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.config import PAPER_PPDU_MODEL, PedcaConfig, TimingConfig, paper_timing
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
SINGLE = {'rxdelay': 'paper_rxdelay_std', 'eifsack': 'paper_eifsack_std', 'ba': 'paper_ba_std',
          'timeout': 'paper_timeout_std'}


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(di, 'EPISODE_US', SHORT_US)


def built(condition, num_sta=8, num_vo=2, seed=4, msdu=160, combo=None):
    return r.build_config(r.Task(combo or r.CANDIDATE, condition, num_sta, num_vo, seed, msdu))


def differing(a, b, cls):
    return {f.name for f in dataclasses.fields(cls) if getattr(a, f.name) != getattr(b, f.name)}


# ======================================================================
# 1. 네 값 = 4-1k ② 묶음
# ======================================================================
def test_four_fields_are_exactly_the_4_1k_resp_bundle():
    symbol, part, fields = k.BUNDLES['resp']
    assert (symbol, part) == ('②', 'timing')
    assert tuple(r.FIELDS.values()) == tuple(fields)              # 같은 필드, 같은 순서(4-1k가 바뀌면 깨진다)
    assert r.FIELD_ORDER == ('rxdelay', 'eifsack', 'ba', 'timeout')
    old, std = paper_timing(), TimingConfig()
    assert [getattr(old, f) for f in fields] == [24, 32, 32, True]
    assert [getattr(std, f) for f in fields] == [20, 44, 60, False]
    # 결정 150: 기본 실행 = 값 하나씩 셋 + ba+timeout + 짝. BA 단독은 기본 집합에 없다(고르면 퇴화로 거부)
    assert r.NEW_CONDITIONS == ('paper_rxdelay_std', 'paper_eifsack_std', 'paper_timeout_std', 'paper_ba_timeout_std',
                                'paper_eifsack_timeout_std')
    assert 'paper_ba_std' not in r.NEW_CONDITIONS and r.OPTIONAL_CONDITIONS == ('paper_ba_std',)
    assert r.CONDITIONS['paper_ba_timeout_std'] == ('ba', 'timeout') and r.PAIR_FIELDS == ('eifsack', 'timeout')
    assert r.FIELD_EFFECT == {'rxdelay': ('base', 'rxdelay'), 'eifsack': ('base', 'eifsack'),
                              'timeout': ('base', 'timeout'), 'ba': ('timeout', 'batimeout')}
    assert r.DECISION.startswith('DECISIONS.md 결정 149·150')


def test_import_guard_fires_when_the_4_1k_bundle_changes(monkeypatch):
    monkeypatch.setitem(k.BUNDLES, 'resp', ('②', 'timing', ('non_ht_rx_phy_start_delay', 'eifs_ack_tx_time')))
    with pytest.raises(RuntimeError, match='다르다'):
        r._check_fields()


def test_neighbour_fields_are_equal_in_both_presets_and_never_switched():
    """두 타임아웃 경로가 읽는 이웃 필드는 두 프리셋이 같고 어느 조건도 바꾸지 않는다(결합 경로 확인)."""
    old, std = paper_timing(), TimingConfig()
    neighbours = ('response_rx_phy_start_delay', 'rx_phy_start_delay', 'ack_tx_time', 'cts_time', 'slot_time')
    assert [getattr(old, f) for f in neighbours] == [getattr(std, f) for f in neighbours] == [20, 24, 32, 44, 9]
    assert not set(neighbours) & set(r.FIELDS.values())
    for condition in r.CONDITIONS:
        t = r.expected_timing(condition)
        assert [getattr(t, f) for f in neighbours] == [20, 24, 32, 44, 9]
        assert (t.sifs_time, t.pifs_time) == (13, 22)               # ① 묶음은 바꾸지 않는다


# ======================================================================
# 2. 설정 — 넷 모두 = 4-1k ②, 하나씩은 그 값만
# ======================================================================
@pytest.mark.parametrize('cell', [(8, 2, 4, 160), (16, 12, 7, 16000), (4, 1, 8, 160)])
@pytest.mark.parametrize('combo', [k.CANDIDATE, k.OFF])
def test_all_four_switched_equals_the_4_1k_resp_config(cell, combo):
    num_sta, num_vo, seed, msdu = cell
    mine = built('paper_allfields_std', num_sta, num_vo, seed, msdu, combo)
    theirs = k.build_config(k.Task(combo, 'paper_resp_std', num_sta, num_vo, seed, msdu))
    assert mine == theirs                                              # SimConfig 전체가 같다
    assert built('paper_nojoin', num_sta, num_vo, seed, msdu, combo) == k.build_config(
        k.Task(combo, 'paper_nojoin', num_sta, num_vo, seed, msdu))
    assert r.expected_timing('paper_allfields_std') == k.expected_timing('paper_resp_std')
    assert r.expected_phy() == k.expected_phy('paper_resp_std') == k.expected_phy('paper_nojoin')


@pytest.mark.parametrize('field', list(r.FIELD_ORDER))
def test_each_single_field_condition_changes_only_its_field(field):
    condition = SINGLE[field]
    assert r.CONDITIONS[condition] == (field,) and r.fields_label(condition) == field
    base, cfg = built('paper_nojoin'), built(condition)
    name = r.FIELDS[field]
    assert differing(base.timing, cfg.timing, TimingConfig) == {name}
    assert getattr(cfg.timing, name) == getattr(TimingConfig(), name)
    assert cfg.phy == base.phy and cfg.phy.ppdu_model == PAPER_PPDU_MODEL
    assert dataclasses.replace(cfg, timing=base.timing) == base        # timing 밖은 출발점과 같다(합류 끔 포함)


def test_ba_timeout_condition_changes_exactly_ba_and_timeout():
    base, cfg = built('paper_nojoin'), built('paper_ba_timeout_std')
    assert differing(base.timing, cfg.timing, TimingConfig) == {'block_ack_tx_time', 'legacy_response_timeout'}
    assert (cfg.timing.block_ack_tx_time, cfg.timing.legacy_response_timeout) == (60, False)
    assert dataclasses.replace(cfg, timing=base.timing) == base
    # timeout 조건과는 BA 길이 하나만 다르다(조건부 몫의 두 끝)
    assert differing(built('paper_timeout_std').timing, cfg.timing, TimingConfig) == {'block_ack_tx_time'}
    assert r.fields_label('paper_ba_timeout_std') == 'ba+timeout' and r.ALIASES['ba+timeout'] == 'paper_ba_timeout_std'
    assert r.degenerate_reason(r.expected_timing('paper_ba_timeout_std')) is None


def test_pair_condition_changes_exactly_eifsack_and_timeout():
    base, cfg = built('paper_nojoin'), built('paper_eifsack_timeout_std')
    assert differing(base.timing, cfg.timing, TimingConfig) == {'eifs_ack_tx_time', 'legacy_response_timeout'}
    assert r.fields_label('paper_eifsack_timeout_std') == 'eifsack+timeout'
    assert dataclasses.replace(cfg, timing=base.timing) == base


# ======================================================================
# 3. 필드 결합 — 퇴화 조건(적대적 검증에서 찾음)
# ======================================================================
def test_only_ba_alone_is_degenerate():
    bad = r.degenerate_conditions(r.CONDITIONS)
    assert list(bad) == ['paper_ba_std']
    assert '60' in bad['paper_ba_std'] and '56' in bad['paper_ba_std']
    assert r.degenerate_reason(paper_timing()) is None and r.degenerate_reason(TimingConfig()) is None
    # ba는 표준 타임아웃과 함께면 퇴화하지 않는다(옛 규칙의 응답 길이가 원인)
    assert r.degenerate_reason(dataclasses.replace(paper_timing(), block_ack_tx_time=60,
                                                   legacy_response_timeout=False)) is None
    # 표준 타임아웃에서 응답 수신 시작이 타임아웃 뒤로 밀리면 퇴화(경계 확인: 13 + 29 = 42는 아직 든다)
    t = dataclasses.replace(paper_timing(), legacy_response_timeout=False)
    assert r.degenerate_reason(dataclasses.replace(t, non_ht_rx_phy_start_delay=29)) is None
    assert r.degenerate_reason(dataclasses.replace(t, non_ht_rx_phy_start_delay=30)) is not None
    assert r.degenerate_reason(dataclasses.replace(paper_timing(), block_ack_tx_time=56)) is None


def test_ba_alone_under_the_legacy_timeout_delivers_no_vo(short):
    """`ba` 단독: 옛 타임아웃이 BA여도 Ack 길이 32를 써서 60 µs BlockAck이 끝나기 전에 실패 → VO 전달 0(p95 NaN).
    같은 BA 길이라도 표준 타임아웃이면 전달된다."""
    def kpi(cfg, off=False):
        sim = Simulator(cfg)
        if off:
            di.apply_off(sim)
        return og.oracle_kpi(sim.run())
    for off in (False, True):
        combo = k.OFF if off else k.CANDIDATE
        assert math.isfinite(kpi(built('paper_nojoin', 16, 8, 4, 1600, combo), off)['worst_vo_p95_us'])
        assert math.isnan(kpi(built('paper_ba_std', 16, 8, 4, 1600, combo), off)['worst_vo_p95_us'])
    cfg = built('paper_timeout_std', 16, 8, 4, 1600)
    cfg.timing = dataclasses.replace(cfg.timing, block_ack_tx_time=60)
    assert math.isfinite(kpi(cfg)['worst_vo_p95_us'])
    with pytest.raises(ValueError, match='퇴화'):
        r.run_task(r.Task(r.CANDIDATE, 'paper_ba_std', 8, 2, 4, 160))


def test_rxdelay_alone_keeps_the_trajectory(short):
    """관찰 고정: 옛 타임아웃 아래 non-HT 수신 시작 지연 24 → 20은 궤적을 바꾸지 않는다(16/8/1600 seed 4, M4·끔).
    (옛 타임아웃은 `rx_phy_start_delay`를 읽는다.) 시뮬레이터가 바뀌어 이 시험이 깨지면 요약의 '지문 같음' 표를 다시 볼 것."""
    for combo in (r.CANDIDATE, r.OFF):
        base = r.run_task(r.Task(combo, 'paper_nojoin', 16, 8, 4, 1600))['fingerprint']
        assert r.run_task(r.Task(combo, 'paper_rxdelay_std', 16, 8, 4, 1600))['fingerprint'] == base
    prints = {c: r.run_task(r.Task(r.CANDIDATE, c, 16, 8, 4, 1600))['fingerprint']
              for c in ('paper_nojoin', 'paper_eifsack_std', 'paper_timeout_std')}
    assert len(set(prints.values())) == 3                              # eifsack·timeout은 궤적을 바꾼다


# ======================================================================
# 4. 되읽기와 4-1k 경로 동등성
# ======================================================================
@pytest.mark.parametrize('condition', list(r.CONDITIONS))
def test_condition_reads_back_on_the_built_simulator(short, condition):
    sim = Simulator(built(condition))
    back = r.read_condition(sim, condition)
    want = r.expected_columns(condition)
    assert {c: back[c] for c in want} == want and tuple(back) == r.CONDITION_COLUMNS
    assert back['cfg_data_rx_phy_start_delay_us'] == 24 and back['cfg_ppdu_model'] == PAPER_PPDU_MODEL
    assert all(s.pedca_params.legacy_ds_cts_join is False for s in sim.stations)


def test_read_condition_refuses_mismatches(short):
    sim = Simulator(built('paper_eifsack_std'))
    for other in set(r.CONDITIONS) - {'paper_eifsack_std'}:
        with pytest.raises(RuntimeError):
            r.read_condition(sim, other)
    sim.stations[1].pedca_params = PedcaConfig(legacy_ds_cts_join=True)
    with pytest.raises(RuntimeError, match='합류'):
        r.read_condition(sim, 'paper_eifsack_std')
    cfg = built('paper_timeout_std')
    cfg.phy = dataclasses.replace(cfg.phy, ppdu_model='uhr_mu')
    with pytest.raises(RuntimeError, match='PHY'):
        r.read_condition(Simulator(cfg), 'paper_timeout_std')
    with pytest.raises(ValueError):
        r.apply_condition(built('paper_nojoin'), 'bogus')


def _repro(row):
    return {c: row[c] for c in r.REPRODUCTION_COLUMNS}


def test_partition_and_base_rows_equal_the_4_1k_rows(short):
    for combo in (r.CANDIDATE, r.OFF):
        mine = r.run_task(r.Task(combo, 'paper_allfields_std', 8, 2, 4, 160))
        theirs = k.run_task(k.Task(combo, 'paper_resp_std', 8, 2, 4, 160))
        assert tuple(mine) == r.RUN_COLUMNS
        assert _repro(mine) == _repro(theirs)
        assert {c: mine[c] for c in r.READBACK_COLUMNS} == {c: theirs[c] for c in r.READBACK_COLUMNS}
        base = r.run_task(r.Task(combo, 'paper_nojoin', 8, 2, 4, 160))
        assert _repro(base) == _repro(k.run_task(k.Task(combo, 'paper_nojoin', 8, 2, 4, 160)))


def test_csv_round_trip_of_a_real_row(short, tmp_path):
    row = r.run_task(r.Task(r.OFF, 'paper_eifsack_timeout_std', 8, 2, 4, 160))
    path = tmp_path / 'runs.csv'
    r.append_row(path, row)
    assert r.load_rows(path) == [row]
    r.append_row(path, row)
    with pytest.raises(ValueError, match='둘 이상'):
        r.load_rows(path)


def test_unknowns_and_aliases():
    assert r.normalize_conditions() == list(r.NEW_CONDITIONS)
    assert r.normalize_conditions('eifsack+timeout,rxdelay') == ['paper_rxdelay_std', 'paper_eifsack_timeout_std']
    assert r.normalize_conditions('paper_timeout_std,eifsack') == ['paper_eifsack_std', 'paper_timeout_std']
    for bad in ('paper_nojoin', 'paper_allfields_std', 'bogus', 'eifsack,paper_eifsack_std', 'paper_resp_std', ''):
        with pytest.raises(ValueError):
            r.normalize_conditions(bad)
    with pytest.raises(ValueError):
        r.normalize_groups('partition,std')
    assert r.normalize_groups('partition,base_off') == ['base_off', 'partition']
    assert r.normalize_fields('timeout,rxdelay') == ['rxdelay', 'timeout']
    for bad in ('', 'pair', 'ba,ba'):
        with pytest.raises(ValueError):
            r.normalize_fields(bad)
    with pytest.raises(ValueError):
        r.run_task(r.Task('a2_cw7-7_ds0_p4_q1', 'paper_eifsack_std', 8, 2, 4, 160))


# ======================================================================
# 5. 작업 수(dry-run)
# ======================================================================
def test_dry_run_task_counts(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(r, 'run_task', lambda t: pytest.fail('dry-run이 실행했다'))
    r.run_main(tmp_path / 'o', dry_run=True)
    plan = json.loads(capsys.readouterr().out)
    assert plan['task_count'] == 700 == 5 * 2 * 14 * 5 and plan['conditions'] == list(r.NEW_CONDITIONS)
    assert set(plan['task_count_by_condition'].values()) == {140} and 'paper_ba_std' not in plan['conditions']
    assert plan['degenerate_conditions'] == {}
    assert plan['fields_std']['paper_ba_timeout_std'] == 'ba+timeout'
    r.run_main(tmp_path / 'o', dry_run=True, conditions='ba')
    plan = json.loads(capsys.readouterr().out)
    assert plan['task_count'] == 140 and list(plan['degenerate_conditions']) == ['paper_ba_std']
    r.run_anchor(tmp_path / 'o', dry_run=True)
    plan = json.loads(capsys.readouterr().out)
    assert plan['task_count'] == 56
    assert {g: v['task_count'] for g, v in plan['groups'].items()} == dict(base_off=14, base_m4=14, partition=28)
    assert {g: v['reference'] for g, v in plan['groups'].items()} == dict(base_off='old', base_m4='join', partition='bundle')
    assert plan['groups']['partition']['sets'] == [[r.CANDIDATE, 'paper_allfields_std'], [r.OFF, 'paper_allfields_std']]
    r.run_anchor(tmp_path / 'o', dry_run=True, groups='base_m4,partition')
    assert json.loads(capsys.readouterr().out)['task_count'] == 42
    assert not (tmp_path / 'o').exists()
    tasks = r.main_tasks(r.RUN_CONDITIONS, r.cell_ids(), r.SEEDS)
    assert len({t.key for t in tasks}) == 840 and {t.combo for t in tasks} == {r.CANDIDATE, r.OFF}
    assert len(r.main_tasks(r.NEW_CONDITIONS, r.cell_ids(), r.SEEDS)) == 700


# ======================================================================
# 6. 합성 기록
# ======================================================================
def base_row(label, cell, seed, p95=1000.0, p99=1200.0, fp='a'):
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
               worst_vo_sta=1, fingerprint=fp * 64, wall_s=1.0, be_txops=100, be_txops_sta=80, be_txops_ap=20,
               ap_txop_share=.2, drops_retry=0, drops_lifetime=0, vo_drops_retry=0, vo_drops_lifetime=0)
    return {c: row[c] for c in di.RUN_COLUMNS}


def mine(row, condition):
    cols = r.expected_columns(condition)
    cols['cfg_data_rx_phy_start_delay_us'] = r.DATA_RX_PHY_START_DELAY_US[cols['cfg_ppdu_model']]
    return {**{c: row[c] for c in di.RUN_COLUMNS}, **{c: cols[c] for c in r.CONDITION_COLUMNS}}


def theirs_4_1k(row, condition='paper_resp_std'):
    cols = k.expected_columns(condition)
    cols['cfg_data_rx_phy_start_delay_us'] = k.DATA_RX_PHY_START_DELAY_US[cols['cfg_ppdu_model']]
    return {**{c: row[c] for c in di.RUN_COLUMNS}, **{c: cols[c] for c in k.CONDITION_COLUMNS}}


#: 합성 값(us) — 조건·seed마다 다르게(CI 폭이 0이 아니고 잔차·짝 상호작용이 0이 아니게), 셀 번호를 더한다.
def off_value(key, seed, index):
    return {'base': 2000.0 + 10 * seed, 'rxdelay': 2000.0 + 10 * seed, 'eifsack': 1900.0 + seed * seed,
            'batimeout': 1750.0 + 3 * seed, 'timeout': 1800.0 + 5 * seed, 'resp': 1000.0 + 10 * seed,
            'pair': 1500.0 + 2 * seed * seed}[key] + index


def m4_value(key, seed, index):
    return {'base': 1700.0 - 2 * seed, 'rxdelay': 1700.0 - 2 * seed, 'eifsack': 1650.0 + seed, 'batimeout': 1450.0 - seed,
            'timeout': 1500.0 + 4 * seed, 'resp': 1000.0 + 7 * seed, 'pair': 1300.0 + 3 * seed}[key] + 2 * index


def write_reference(root, key):
    """옛(base 끔)·새 4-1 기록 모양 — 14셀 × 8후보 × seed 4–8."""
    python = '3.14.5 (main) [Clang]' if key == 'base' else '3.12.15 (x)\n[PyPy 8.0.1]'
    for index, cell in enumerate(j.cells()):
        rows = []
        for label in di.CANDIDATES:
            for seed in di.SEEDS:
                v = off_value('base', seed, index) if (label == di.OFF and key == 'base') else 900.0 + seed
                rows.append(base_row(label, cell, seed, p95=v, p99=v + 100 + seed, fp='b' if key == 'base' else 'c'))
        (root / cell['cell_id']).mkdir(parents=True)
        di.write_runs(root / cell['cell_id'] / 'runs.csv', rows)
    di.write_json(root / 'run_manifest.json', dict(python=python))
    return root


def write_join_ref(root):
    keys = []
    for index, cell in enumerate(j.cells()):
        for seed in di.SEEDS:
            v = m4_value('base', seed, index)
            row = {**base_row(di.DEFAULT, cell, seed, p95=v, p99=v + 50), 'condition': 'paper_nojoin', 'timing': 'paper',
                   'ds_cts_join': False, 'cfg_sifs_us': 13, 'cfg_ppdu_model': PAPER_PPDU_MODEL, 'cfg_join_all': False}
            j.append_row(root / 'paper_nojoin' / 'runs.csv', row)
            keys.append(j.key_text(j.row_key(row)))
    di.write_json(root / 'reproduction.json', dict(exact_match=True))
    di.write_json(root / j.MANIFEST, dict(experiment=j.EXPERIMENT, invocations=[
        dict(action='run', source_sha256={'x': 'y'}, dirty=False, implementation='PyPy', python='3.12.15 (x)',
             row_keys_written=keys)]))
    return root


def write_bundle_ref(root, refs, *, exact=True, partition=True, tamper=None):
    """4-1k 출력 모양: paper_resp_std/runs.csv(M4 + 끔 140행), reproduction.json(기준 SHA 포함), run_manifest.json."""
    keys = []
    for index, cell in enumerate(j.cells()):
        for seed in di.SEEDS:
            for combo, fn in ((k.CANDIDATE, m4_value), (k.OFF, off_value)):
                v = fn('resp', seed, index)
                row = theirs_4_1k(base_row(combo, cell, seed, p95=v, p99=v + 100 + seed, fp='d'))
                if tamper and tamper[0] == (cell['cell_id'], combo, seed):
                    row.update(tamper[1])
                k.append_row(root / 'paper_resp_std' / 'runs.csv', row)
                keys.append(k.key_text(k.row_key(row)))
    di.write_json(root / 'reproduction.json', dict(exact_match=exact, partition_exact_match=partition,
                                                   references=k.reference_files(refs)))
    di.write_json(root / k.MANIFEST, dict(experiment=k.EXPERIMENT, invocations=[
        dict(action='run', source_sha256={'x': 'y'}, dirty=False, implementation='PyPy', python='3.12.15 (x)',
             row_keys_written=keys)]))
    return root


@pytest.fixture
def refs(tmp_path):
    out = dict(old=write_reference(tmp_path / 'old', 'base'), new=write_reference(tmp_path / 'new', 'std'),
               join=write_join_ref(tmp_path / 'join'))
    out['bundle'] = write_bundle_ref(tmp_path / 'bundle', out)
    return out


def ref_kwargs(refs):
    return dict(old_ref=refs['old'], new_ref=refs['new'], join_ref=refs['join'], bundle_ref=refs['bundle'])


def write_new_runs(out, *, keys=('rxdelay', 'eifsack', 'timeout', 'batimeout', 'pair'), drop=None, same_fp=()):
    for key in keys:
        condition = r.KEYS[key]
        for index, cell in enumerate(j.cells()):
            for seed in di.SEEDS:
                for combo, fn in ((r.CANDIDATE, m4_value), (r.OFF, off_value)):
                    if drop == (condition, combo, cell['cell_id'], seed):
                        continue
                    v = fn(key, seed, index)
                    # 지문: same_fp에 든 조건은 base 행과 같은 지문(합성 — base M4 'a', base 끔 'b')
                    fp = ('a' if combo == r.CANDIDATE else 'b') if key in same_fp else 'e'
                    r.append_row(out / condition / 'runs.csv',
                                 mine(base_row(combo, cell, seed, p95=v, p99=v + 100 + seed, fp=fp), condition))


def write_lineage(out, refs, *, exact=True, partition=True, dirty=False):
    out.mkdir(parents=True, exist_ok=True)
    di.write_json(out / 'reproduction.json', dict(exact_match=exact, partition_exact_match=partition, seed=4,
                                                  references=r.reference_files(refs), matched_rows=56, expected_rows=56,
                                                  groups={}))
    di.write_json(out / r.MANIFEST, dict(experiment=r.EXPERIMENT, invocations=[
        dict(action='anchor', source_sha256={'x': 'y'}, dirty=dirty, git_head='a' * 40, implementation='PyPy',
             status='completed')]))


# ======================================================================
# 7. 분석 산술 — 몫·전체·잔차·짝 상호작용, 4-1k와 같은 부호
# ======================================================================
def hand(index, keys):
    S = di.SEEDS
    off = {key: [off_value(key, s, index) for s in S] for key in keys}
    m4 = {key: [m4_value(key, s, index) for s in S] for key in keys}
    gap = {key: [o - m for o, m in zip(off[key], m4[key])] for key in keys}
    return dict(gap=gap, off=off, m4=m4)


def test_summarize_matches_hand_arithmetic_with_the_pair(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out, same_fp=('rxdelay',))
    records = r.summarize(out, **ref_kwargs(refs))
    assert len(records) == 14 * 2
    index = 5
    rec = next(x for x in records if x['cell_id'] == j.cell_ids()[index] and x['metric'] == 'worst_vo_p95_us')
    keys = ('base', 'rxdelay', 'eifsack', 'timeout', 'batimeout', 'pair', 'resp')
    levels = hand(index, keys)
    for key in keys:
        stats = mean_ci95(levels['gap'][key])
        assert rec[f'delta_{key}_mean_ms'] == pytest.approx(stats['mean'] / 1000)
        assert rec[f'delta_{key}_ci95_low_ms'] == pytest.approx(stats['ci95_low'] / 1000)
        assert rec[f'delta_{key}_ci_above0'] == (stats['ci95_low'] > 0)
        assert rec[f'off_{key}_mean_ms'] == pytest.approx(sum(levels['off'][key]) / 5 / 1000)
    for q, lv in levels.items():
        eff = {f: [lv['base'][i] - lv[f][i] for i in range(5)] for f in ('rxdelay', 'eifsack', 'timeout')}
        # BA 몫 = 표준 타임아웃 아래 조건부 = timeout − ba+timeout (결정 150)
        eff['ba'] = [lv['timeout'][i] - lv['batimeout'][i] for i in range(5)]
        total = [lv['base'][i] - lv['resp'][i] for i in range(5)]
        resid = [total[i] - (eff['rxdelay'][i] + eff['eifsack'][i] + eff['timeout'][i] + eff['ba'][i]) for i in range(5)]
        # 망원 합: timeout + BA|timeout = base − ba+timeout → 잔차 = (ba+timeout − resp) − rxdelay − eifsack
        assert resid == pytest.approx([(lv['batimeout'][i] - lv['resp'][i]) - eff['rxdelay'][i] - eff['eifsack'][i]
                                       for i in range(5)])
        pair = [lv['base'][i] - lv['pair'][i] for i in range(5)]
        # 짝 상호작용 = Δ_base − Δ_짝 − (eff_eifsack + eff_timeout) (스펙의 식 그대로)
        pairint = [lv['base'][i] - lv['pair'][i] - (eff['eifsack'][i] + eff['timeout'][i]) for i in range(5)]
        for name, values in (*eff.items(), ('total', total), ('resid', resid), ('pair', pair), ('pairint', pairint)):
            stats = mean_ci95(values)
            assert rec[f'{q}_eff_{name}_mean_ms'] == pytest.approx(stats['mean'] / 1000), (q, name)
            assert rec[f'{q}_eff_{name}_ci95_high_ms'] == pytest.approx(stats['ci95_high'] / 1000), (q, name)
            assert rec[f'{q}_eff_{name}_ci_below0'] == (stats['ci95_high'] < 0)
            assert json.loads(rec[f'{q}_eff_{name}_per_seed_ms']) == pytest.approx([v / 1000 for v in values])
    for name in (*r.FIELD_ORDER, 'total', 'resid', 'pair', 'pairint'):
        assert rec[f'gap_eff_{name}_mean_ms'] == pytest.approx(rec[f'off_eff_{name}_mean_ms'] - rec[f'm4_eff_{name}_mean_ms'])
    assert abs(rec['gap_eff_resid_mean_ms']) > 0 and abs(rec['gap_eff_pairint_mean_ms']) > 0
    assert rec['gap_eff_rxdelay_mean_ms'] == 0                       # 합성: rxdelay = base
    # 지문 같음 셈: rxdelay는 base와 같은 지문(합성), 나머지는 다르다
    assert (rec['same_fp_rxdelay_m4'], rec['same_fp_rxdelay_off'], rec['same_fp_eifsack_m4']) == (5, 5, 0)
    assert rec['m4_resp_pedca_txops_mean'] == pytest.approx(5 + 6) and rec['off_pair_collision_rate_mean'] == pytest.approx(0.12)
    # 열 이름이 겹치지 않는다
    prefixes = r.aggregate_prefixes(list(keys), list(r.FIELD_ORDER), True)
    assert len(prefixes) == len(set(prefixes)) == 7 + 3 * 8
    assert 'delta_ba_mean_ms' not in rec and 'delta_batimeout_mean_ms' in rec
    counts = k.aggregate(records, prefixes=prefixes)
    c = counts[('worst_vo_p99_us', 'gap_eff_pairint')]
    means = [x['gap_eff_pairint_mean_ms'] for x in records if x['metric'] == 'worst_vo_p99_us']
    assert c['cells'] == 14 and c['mean_of_cell_means_ms'] == pytest.approx(sum(means) / 14)
    summary = (out / 'summary.md').read_text(encoding='utf-8')
    assert '해석은 저자' in summary and '판정' not in summary and '짝 상호작용' in summary
    assert '표준 타임아웃 아래의 조건부 몫' in summary and 'BA 몫(표준 타임아웃 아래 조건부)' in summary
    assert '전체 − (rxdelay + eifsack + timeout + BA|timeout)' in summary
    assert '| 합계(70 중) | 70 / 70 |' in summary
    manifest = json.loads((out / 'summary_manifest.json').read_text(encoding='utf-8'))
    assert manifest['pair_included'] and manifest['omitted_fields'] == []
    assert set(manifest['runs_csv_sha256']) == set(r.NEW_CONDITIONS)


def test_sign_convention_is_the_4_1k_one(tmp_path, refs):
    """전체(base − resp)는 4-1k의 ② 몫과 같은 식·같은 부호다 — 4-1k `effects_per_seed`에 같은 수준을 넣어 맞댄다."""
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out)
    records = r.summarize(out, **ref_kwargs(refs))
    for index in (0, 13):
        lv = hand(index, ('base', 'resp'))
        base, resp = ({q: lv[q][key] for q in lv} for key in ('base', 'resp'))
        their = k.effects_per_seed(dict(base=base, ifs=base, resp=resp, ppdu=base, std=resp))
        rec = next(x for x in records if x['cell_id'] == j.cell_ids()[index] and x['metric'] == 'worst_vo_p95_us')
        for q in r.QUANTITIES:
            assert json.loads(rec[f'{q}_eff_total_per_seed_ms']) == pytest.approx([v / 1000 for v in their[q]['resp']])
        assert rec['gap_eff_total_mean_ms'] > 0           # 합성: 표준으로 바꾸니 차이가 줄었다 → 양수


def test_fields_subset_puts_the_missing_field_in_the_residual(tmp_path, refs):
    out = tmp_path / 'out'
    write_lineage(out, refs)
    write_new_runs(out, keys=('rxdelay', 'eifsack', 'timeout', 'pair'))          # ba+timeout 기록 없음
    with pytest.raises(ValueError, match='paper_ba_timeout_std 기록이 없다'):
        r.summarize(out, **ref_kwargs(refs))                                       # 기본은 넷 모두(BA는 ba+timeout) 요구
    records = r.summarize(out, fields='rxdelay,eifsack,timeout', **ref_kwargs(refs))
    rec = next(x for x in records if x['cell_id'] == j.cell_ids()[2] and x['metric'] == 'worst_vo_p95_us')
    lv = hand(2, ('base', 'rxdelay', 'eifsack', 'timeout', 'resp'))['gap']
    resid = [(lv['base'][i] - lv['resp'][i]) - sum(lv['base'][i] - lv[f][i] for f in ('rxdelay', 'eifsack', 'timeout'))
             for i in range(5)]
    assert json.loads(rec['gap_eff_resid_per_seed_ms']) == pytest.approx([v / 1000 for v in resid])
    assert 'gap_eff_ba_mean_ms' not in rec and 'gap_eff_pairint_mean_ms' in rec
    assert '빠진 값 ba' in (out / 'summary.md').read_text(encoding='utf-8')
    records = r.summarize(out, fields='rxdelay,eifsack', **ref_kwargs(refs))
    assert 'gap_eff_pairint_mean_ms' not in records[0] and 'gap_eff_pair_mean_ms' in records[0]
    # 짝은 늘 요구한다(결정 150 쌍 (ㄱ))
    out2 = tmp_path / 'out2'
    write_lineage(out2, refs)
    write_new_runs(out2, keys=('rxdelay', 'eifsack', 'timeout', 'batimeout'))
    with pytest.raises(ValueError, match='paper_eifsack_timeout_std 기록이 없다'):
        r.summarize(out2, **ref_kwargs(refs))
    # BA만 넣어도 조건부 몫의 두 끝(timeout·ba+timeout)을 읽는다
    assert r.needed_keys(['ba']) == ['timeout', 'batimeout', 'pair']


def test_identity_check_has_teeth():
    keys = ('base', 'rxdelay', 'eifsack', 'timeout', 'batimeout', 'pair', 'resp')
    levels = {key: dict(off=[3.0 + i, 4.0, 5.0 + i, 6.0, 7.0], m4=[1.0, 1.0 + i, 2.0, 2.0, 3.0]) for i, key in enumerate(keys)}
    for lv in levels.values():
        lv['gap'] = [o - m for o, m in zip(lv['off'], lv['m4'])]
    fields = list(r.FIELD_ORDER)
    effects = r.effects_per_seed(levels, fields)
    r.check_identities(levels, effects, fields)
    assert list(effects['gap']) == [n for n, _l in r.effect_names(fields, True)]
    effects['off']['pairint'][1] += 1.0
    with pytest.raises(AssertionError):
        r.check_identities(levels, effects, fields)
    effects = r.effects_per_seed(levels, fields)
    effects['m4']['resid'][3] += 1.0
    with pytest.raises(AssertionError):
        r.check_identities(levels, effects, fields)
    effects = r.effects_per_seed(levels, fields)          # BA 몫을 base 기준으로 잘못 낸 경우(차이·잔차는 맞춰 둔다)
    for q in r.QUANTITIES:
        wrong = [levels['base'][q][i] - levels['batimeout'][q][i] for i in range(5)]
        delta = [w - b for w, b in zip(wrong, effects[q]['ba'])]
        effects[q]['ba'] = wrong
        effects[q]['resid'] = [x - d for x, d in zip(effects[q]['resid'], delta)]
    with pytest.raises(AssertionError, match='ba 몫'):
        r.check_identities(levels, effects, fields)


# ======================================================================
# 8. 요약 거부
# ======================================================================
@pytest.mark.parametrize('case', ['not_exact', 'partition_not_exact', 'dirty', 'ref_changed', 'bundle_changed',
                                  'no_reproduction', 'bundle_not_exact', 'bundle_partition_not_exact',
                                  'bundle_lineage', 'bundle_wrong_row', 'missing_row', 'other_experiment'])
def test_summarize_refuses_unverified_inputs(tmp_path, refs, case):
    out = tmp_path / 'out'
    if case in ('bundle_not_exact', 'bundle_partition_not_exact'):
        write_bundle_ref(tmp_path / 'b2', refs, exact=case != 'bundle_not_exact',
                         partition=case != 'bundle_partition_not_exact')
        refs = {**refs, 'bundle': tmp_path / 'b2'}
    if case == 'bundle_wrong_row':
        cell = j.cell_ids()[3]
        write_bundle_ref(tmp_path / 'b2', refs, tamper=((cell, k.OFF, 6), theirs_4_1k(
            base_row(k.OFF, j.cell_by_id(cell), 6), 'paper_ifs_std')))
        refs = {**refs, 'bundle': tmp_path / 'b2'}
    if case == 'bundle_lineage':   # 4-1k가 다른 옛 4-1 기록 위에 섰다
        rep = json.loads((refs['bundle'] / 'reproduction.json').read_text(encoding='utf-8'))
        rep['references']['old']['runs_csv_sha256'][j.cell_ids()[0]] = '0' * 64
        di.write_json(refs['bundle'] / 'reproduction.json', rep)
    write_lineage(out, refs, exact=case != 'not_exact', partition=case != 'partition_not_exact', dirty=case == 'dirty')
    write_new_runs(out, drop=('paper_timeout_std', r.OFF, j.cell_ids()[5], 7) if case == 'missing_row' else None)
    if case == 'ref_changed':
        path = refs['old'] / j.cell_ids()[0] / 'runs.csv'
        rows, _ = di.load_runs(path)
        rows[0]['wall_s'] = 2.0
        di.write_runs(path, rows)
    if case == 'bundle_changed':
        manifest = json.loads((refs['bundle'] / k.MANIFEST).read_text(encoding='utf-8'))
        manifest['note'] = 'changed'
        di.write_json(refs['bundle'] / k.MANIFEST, manifest)
    if case == 'no_reproduction':
        (out / 'reproduction.json').unlink()
    if case == 'other_experiment':
        manifest = json.loads((out / r.MANIFEST).read_text(encoding='utf-8'))
        manifest['experiment'] = k.EXPERIMENT                       # 4-1k 출력 폴더를 --out으로 잘못 줌
        di.write_json(out / r.MANIFEST, manifest)
    with pytest.raises(ValueError):
        r.summarize(out, **ref_kwargs(refs))


def test_summarize_rejects_overlapping_out_dir(refs):
    for name in ('old', 'new', 'join', 'bundle'):
        with pytest.raises(ValueError, match='겹친다'):
            r.summarize(refs[name] / 'x', **ref_kwargs(refs))


# ======================================================================
# 9. 앵커 — 합성 실행
# ======================================================================
def fake_runner(monkeypatch, calls, refs=None, tamper=None):
    """`run_task`를 합성 행으로 바꾼다. refs를 주면 앵커 행은 기준 행 그대로(+ 다른 wall_s)."""
    def fake(task):
        calls.append(task.key)
        cell = j.cell_by_id(task.cell_id)
        if refs is not None:
            which = r.ANCHOR_GROUPS[r.anchor_group_of(task.combo, task.condition)][1]
            if which == 'join':
                ref = k.load_join_base(refs['join'])[(task.cell_id, task.seed)]
            elif which == 'bundle':
                ref = r.load_bundle_endpoint(refs['bundle'])['m4' if task.combo == r.CANDIDATE else 'off'][
                    (task.cell_id, task.seed)]
            else:
                ref = j.reference_rows(refs[which], cell)[(task.combo, task.seed)]
            row = {**ref, 'wall_s': 99.0}
        else:
            row = base_row(task.combo, cell, task.seed)
        row = mine(row, task.condition)
        if tamper and tamper[0] == task.key:
            row[tamper[1]] = tamper[2]
        return row
    monkeypatch.setattr(r, 'run_task', fake)


@NEEDS_GIT
def test_anchor_groups_per_interpreter_then_exact_match(tmp_path, monkeypatch, refs):
    # 끝의 '실제 manifest(dirty 호출)는 거부'가 작업 트리 상태에 기대지 않게 dirty를 고정한다 — 고정하지 않으면
    # 소스에 미커밋 변경이 없는 체크아웃(깨끗한 worktree·CI)에서는 manifest가 깨끗해 ValueError가 나지 않는다.
    monkeypatch.setattr(r, 'dirty_sources', lambda: '?? experiments/resp_bundle_decomp.py')
    calls = []
    fake_runner(monkeypatch, calls, refs=refs)
    out = tmp_path / 'out'
    report = r.run_anchor(out, groups='base_off', allow_dirty=True, **ref_kwargs(refs))
    assert len(calls) == 14 and report['all_compared_match'] and not report['exact_match']
    assert report['groups']['base_off']['exact_match'] and not report['partition_exact_match']
    assert r.main(['anchor', '--out', str(out), '--old-ref', str(refs['old']), '--new-ref', str(refs['new']),
                   '--join-ref', str(refs['join']), '--bundle-ref', str(refs['bundle']), '--groups', 'base_m4,partition',
                   '--resume', '--allow-dirty']) == 0
    report = json.loads((out / 'reproduction.json').read_text(encoding='utf-8'))
    assert report['exact_match'] and report['partition_exact_match'] and report['compared_rows'] == 56
    assert {g: v['matched_rows'] for g, v in report['groups'].items()} == dict(base_off=14, base_m4=14, partition=28)
    impl = {x['group']: x['reference_implementation'] for x in report['rows']}
    assert impl == dict(base_off='CPython', base_m4='PyPy', partition='PyPy')
    assert set(report['references']) == {'old', 'new', 'join', 'bundle'}
    assert report['bundle_extra_columns'] == list(r.READBACK_COLUMNS)
    # 요약까지 — 실제 manifest(dirty 호출)는 거부, --allow-dirty면 통과
    write_new_runs(out)
    with pytest.raises(ValueError, match='깨끗'):
        r.summarize(out, **ref_kwargs(refs))
    assert len(r.summarize(out, allow_dirty=True, **ref_kwargs(refs))) == 28


@NEEDS_GIT
def test_anchor_mismatch_blocks_summarize(tmp_path, monkeypatch, refs):
    cell = j.cell_ids()[4]
    key = (cell, r.OFF, 'paper_allfields_std', 4)
    calls = []
    fake_runner(monkeypatch, calls, refs=refs, tamper=(key, 'jain_vo_mean_latency', 0.9999999999999999))
    out = tmp_path / 'out'
    report = r.run_anchor(out, allow_dirty=True, **ref_kwargs(refs))
    assert not report['exact_match'] and not report['partition_exact_match'] and report['mismatched_rows'] == 1
    assert report['groups']['base_off']['exact_match'] and report['groups']['base_m4']['exact_match']
    bad = [x for x in report['rows'] if not x['match']][0]
    assert (bad['group'], bad['cell_id'], bad['mismatch_columns'], bad['fingerprint_match']) == (
        'partition', cell, ['jain_vo_mean_latency'], True)
    write_new_runs(out)
    with pytest.raises(ValueError, match='exact_match'):
        r.summarize(out, allow_dirty=True, **ref_kwargs(refs))


def test_partition_anchor_also_compares_readback_columns(monkeypatch, refs):
    """분할 확인은 44열에 더해 되읽기 열(합류·cfg_*)까지 4-1k 행과 맞댄다. 두 쪽 행 검사가 이미 막는 차이라 방어용이다 —
    4-1k 쪽 행만 바꿔(검사를 건너뛰고) 비교가 잡는지 본다."""
    cell = j.cells()[1]
    data = r.load_bundle_endpoint(refs['bundle'])
    ref = data['m4'][(cell['cell_id'], 4)]
    row = mine(ref, 'paper_allfields_std')
    assert [x['match'] for x in r.compare_anchor([row], refs)] == [True]
    tampered = {**data, 'm4': {**data['m4'], (cell['cell_id'], 4): {**ref, 'cfg_block_ack_tx_us': 32}}}
    monkeypatch.setattr(r, 'load_bundle_endpoint', lambda _root: tampered)
    (got,) = r.compare_anchor([row], refs)
    assert not got['match'] and got['mismatch_columns'] == ['cfg_block_ack_tx_us'] and got['fingerprint_match']


def test_anchor_refuses_a_bundle_ref_on_different_references(tmp_path, monkeypatch, refs):
    rep = json.loads((refs['bundle'] / 'reproduction.json').read_text(encoding='utf-8'))
    rep['references']['join']['sha256']['reproduction.json'] = '0' * 64
    di.write_json(refs['bundle'] / 'reproduction.json', rep)
    calls = []
    fake_runner(monkeypatch, calls, refs=refs)
    with pytest.raises(ValueError, match='SHA'):
        r.run_anchor(tmp_path / 'out', allow_dirty=True, **ref_kwargs(refs))
    assert calls == [] and not (tmp_path / 'out' / r.MANIFEST).exists()


# ======================================================================
# 10. 실행 안전장치·재개 — 합성 실행
# ======================================================================
@NEEDS_GIT
def test_run_writes_per_condition_and_resume_corner_cases(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    cell = j.cell_ids()[0]
    kw = dict(cells_arg=cell, allow_dirty=True, **ref_kwargs(refs))
    r.run_main(out, conditions='rxdelay,timeout', seeds_arg='4-5', **kw)
    assert len(calls) == 2 * 2 * 2
    rows = r.load_rows(out / 'paper_rxdelay_std' / 'runs.csv')
    assert sorted((x['combo'], x['seed']) for x in rows) == sorted((c, s) for c in (r.CANDIDATE, r.OFF) for s in (4, 5))
    assert {x['fields_std'] for x in rows} == {'rxdelay'}
    with pytest.raises(ValueError, match='--resume'):
        r.run_main(out, conditions='rxdelay', seeds_arg='4-6', **kw)
    # BA 단독은 골라도 퇴화로 거부 — 아무것도 돌지 않고 manifest에도 남지 않는다
    calls.clear()
    with pytest.raises(ValueError, match='퇴화'):
        r.run_main(out, conditions='ba,rxdelay', seeds_arg='4-6', resume=True, **kw)
    assert calls == [] and len(json.loads((out / r.MANIFEST).read_text(encoding='utf-8'))['invocations']) == 1
    # 이어 돌리기(기본 집합 다섯 조건): 남은 seed만, 새 조건(eifsack·ba+timeout·짝)은 처음부터
    r.run_main(out, seeds_arg='4-6', resume=True, **kw)
    assert sorted(calls) == sorted(
        [(cell, combo, c, 6) for combo in (r.CANDIDATE, r.OFF) for c in ('paper_rxdelay_std', 'paper_timeout_std')]
        + [(cell, combo, c, s) for combo in (r.CANDIDATE, r.OFF) for s in (4, 5, 6)
           for c in ('paper_eifsack_std', 'paper_ba_timeout_std', 'paper_eifsack_timeout_std')])
    assert not (out / 'paper_ba_std').exists()
    calls.clear()
    r.run_main(out, seeds_arg='4-6', resume=True, **kw)
    assert calls == []                                                    # 다 끝났으면 아무것도 돌지 않는다
    manifest = json.loads((out / r.MANIFEST).read_text(encoding='utf-8'))
    assert manifest['experiment'] == r.EXPERIMENT and manifest['decision'] == r.DECISION
    assert [i['status'] for i in manifest['invocations']] == ['completed'] * 3
    assert manifest['invocations'][1]['skipped_existing'] == 8 and manifest['invocations'][2]['skipped_existing'] == 30
    assert not (out / '.lock').exists()


@NEEDS_GIT
def test_resume_refuses_stray_misplaced_truncated_or_orphan_rows(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    out = tmp_path / 'out'
    cell = j.cells()[0]
    kw = dict(cells_arg=cell['cell_id'], allow_dirty=True, **ref_kwargs(refs))
    r.run_main(out, conditions='eifsack', seeds_arg='4', **kw)
    path = out / 'paper_eifsack_std' / 'runs.csv'
    r.append_row(path, mine(base_row(r.CANDIDATE, cell, 4), 'paper_eifsack_timeout_std'))   # 짝 행을 eifsack 파일에
    with pytest.raises(ValueError, match='섞였다'):
        r.run_main(out, conditions='eifsack', seeds_arg='4-5', resume=True, **kw)
    text = path.read_text(encoding='utf-8').splitlines()
    path.write_text('\n'.join(text[:-1]) + '\n', encoding='utf-8')
    raw = path.read_text(encoding='utf-8')
    path.write_text(raw[: len(raw) - 30], encoding='utf-8')                                   # 중단된 마지막 줄
    with pytest.raises(ValueError, match='깨진 행'):
        r.run_main(out, conditions='eifsack', seeds_arg='4-5', resume=True, **kw)
    (out / r.MANIFEST).unlink()
    with pytest.raises(ValueError, match='계보'):                                             # 다른 조건이라도
        r.run_main(out, conditions='timeout', seeds_arg='4', resume=True, **kw)


@NEEDS_GIT
def test_run_refuses_dirty_sources_mixed_lineage_and_a_4_1k_out_dir(tmp_path, monkeypatch, refs):
    calls = []
    fake_runner(monkeypatch, calls)
    kw = dict(cells_arg=j.cell_ids()[0], conditions='timeout', **ref_kwargs(refs))
    monkeypatch.setattr(r, 'dirty_sources', lambda: '?? experiments/resp_bundle_decomp.py')
    with pytest.raises(ValueError, match='깨끗'):
        r.run_main(tmp_path / 'o', seeds_arg='4', **kw)
    r.run_main(tmp_path / 'o', seeds_arg='4', allow_dirty=True, **kw)
    monkeypatch.setattr(r, 'source_hashes', lambda: {'other': 'sha'})
    with pytest.raises(ValueError, match='소스 SHA'):
        r.run_main(tmp_path / 'o', seeds_arg='4-5', resume=True, allow_dirty=True, **kw)
    # 4-1k의 Invocation은 이 모듈의 훅에 영향받지 않는다(하위 클래스만 바뀐다)
    assert k.Invocation.experiment == k.EXPERIMENT and r.Invocation.experiment == r.EXPERIMENT
    # 4-1k manifest가 있는 폴더에는 쓰지 않는다
    other = tmp_path / 'k_out'
    other.mkdir()
    di.write_json(other / k.MANIFEST, dict(experiment=k.EXPERIMENT, invocations=[]))
    with pytest.raises(ValueError, match='다른 실험'):
        r.run_main(other, seeds_arg='4', allow_dirty=True, **kw)
    assert not (other / '.lock').exists()


@NEEDS_GIT
def test_failed_run_releases_the_lock_and_records_failed(tmp_path, monkeypatch, refs):
    def boom(task):
        raise RuntimeError('시뮬레이터 실패')
    monkeypatch.setattr(r, 'run_task', boom)
    out = tmp_path / 'out'
    with pytest.raises(RuntimeError):
        r.run_main(out, conditions='timeout', cells_arg=j.cell_ids()[0], seeds_arg='4', allow_dirty=True,
                   **ref_kwargs(refs))
    manifest = json.loads((out / r.MANIFEST).read_text(encoding='utf-8'))
    assert manifest['invocations'][-1]['status'] == 'failed' and not (out / '.lock').exists()


def test_execute_hands_this_module_run_task_to_the_4_1k_pool(monkeypatch):
    """4-1k `execute`에 이 모듈의 `run_task`를 넘긴다(부를 때 찾으므로 monkeypatch가 닿고, 최상위 함수라 프로세스 풀에 pickle된다)."""
    import pickle
    seen = []
    monkeypatch.setattr(k, 'execute', lambda tasks, workers, on_row, run=None: seen.append((workers, run)))
    r.execute(['t'], 3, None)
    assert seen == [(3, r.run_task)]
    assert pickle.loads(pickle.dumps(r.run_task)) is r.run_task
    sentinel = lambda task: None  # noqa: E731
    monkeypatch.setattr(r, 'run_task', sentinel)
    r.execute(['t'], 1, None)
    assert seen[-1] == (1, sentinel)
