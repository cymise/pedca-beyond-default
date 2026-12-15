"""하네스 KPI (`pedca_sim.harness.kpi`) — 정의가 기존 함수와 같은가.

주 지표 최악 VO STA p95(DECISIONS.md 결정 3)를 비롯해 KPI는 **새로 발명하지 않는다.**
여기서 고정하는 것:

  1. 손으로 만든 표본에서 선형 보간 분위수·최악 STA·NaN 규약이 맞다.
  2. 실제 실행 결과에서 `scenarios.worst_sta_p95` / `aggregate_vo_latency_percentile` /
     `RunResult.fairness` / `experiments/main_1144.py::_row`와 **같은 값**이 나온다.
  3. BE TXOP 역할 가정이 깨지면 숫자를 내지 않는다 (NaN).
  4. 카운터 차분·합, 지문, 열 순서.
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

from pedca_sim import Simulator
from pedca_sim.harness import (
    KPI_KEYS,
    compute_kpi,
    pooled_percentile,
    result_fingerprint,
    worst_sta_percentile,
)
from pedca_sim.harness.kpi import Counters, Roles, vo_samples_from_result
from pedca_sim.metrics import RunResult, StaStats
from pedca_sim.scenarios import (
    aggregate_vo_latency_percentile,
    intel_1144_config,
    worst_sta_p95,
)

EXPERIMENT_PATH = (
    Path(__file__).resolve().parent.parent / "experiments" / "main_1144.py"
)

#: 8 STA = VO STA 2대라 최악과 합산이 갈린다. 300 ms면 VO 표본이 STA당 20개 안팎.
NUM_STA, SIM_TIME, SEED = 8, 300_000, 2


@pytest.fixture(scope="module")
def run():
    """실제 실행 하나 — (설정, 시뮬레이터, 결과)."""
    cfg = intel_1144_config(NUM_STA, 160, pedca=True, seed=SEED, sim_time_us=SIM_TIME)
    sim = Simulator(cfg)
    result = sim.run()
    return cfg, sim, result


def _kpi_of(result: RunResult, sim: Simulator) -> dict:
    counters = Counters.from_run_result(result)
    roles = Roles.from_stations(sim.stations).with_be_check(counters)
    return compute_kpi(vo_samples_from_result(result), counters, roles)


# ======================================================================
# 1. 손계산
# ======================================================================
def test_worst_percentile_is_linear_interpolation_hand_computed():
    # STA 1: 순위 0.95 x 4 = 3.8 -> 40 + 0.8 x (50 - 40) = 48
    # STA 2: 순위 0.95 x 1 = 0.95 -> 5 + 0.95 x (6 - 5) = 5.95
    per_sta = {1: [50, 10, 40, 20, 30], 2: [6, 5]}
    assert worst_sta_percentile(per_sta, 95) == (pytest.approx(48.0), 1)
    # p50: STA 1 = 30, STA 2 = 5.5 -> 최악 30
    assert worst_sta_percentile(per_sta, 50) == (pytest.approx(30.0), 1)
    # 표본 1개 STA의 분위수는 그 값 자체다
    assert worst_sta_percentile({7: [123]}, 95) == (123.0, 7)


def test_worst_percentile_is_nan_when_a_member_has_no_samples():
    """0도 무한대도 아니다 — 측정이 없는 STA를 '완벽한 STA'로 만들지 않는다."""
    value, sta = worst_sta_percentile({1: [10, 20], 2: [], 3: []}, 95)
    assert math.isnan(value) and sta == 2
    value, sta = worst_sta_percentile({}, 95)
    assert math.isnan(value) and sta is None


def test_pooled_percentile_pools_before_cutting():
    """STA별 분위수의 평균이 아니라 합친 분포에서 한 번 자른다."""
    per_sta = {1: [1, 2, 3, 4], 2: [100]}
    # 합친 [1, 2, 3, 4, 100]: 순위 0.95 x 4 = 3.8 -> 4 + 0.8 x 96 = 80.8
    assert pooled_percentile(per_sta, 95) == pytest.approx(80.8)
    assert math.isnan(pooled_percentile({1: [], 2: []}, 95))


def test_ties_pick_the_first_station_in_population_order():
    assert worst_sta_percentile({4: [10], 2: [10]}, 95) == (10.0, 4)


# ======================================================================
# 2. 기존 정의와의 일치 (실제 실행)
# ======================================================================
def test_worst_p95_matches_scenarios_worst_sta_p95(run):
    cfg, sim, result = run
    vo_ids = list(cfg.resolve_bss()[0].vo_station_ids())
    ref = worst_sta_p95(result, vo_ids)
    kpi = _kpi_of(result, sim)
    assert len(vo_ids) == 2
    assert kpi["worst_vo_p95_us"] == ref["worst_p95_us"]
    assert kpi["worst_vo_sta"] == ref["worst_sta_id"]
    # p99는 같은 규칙에서 q만 바꾼 것
    by_id = {s.sta_id: s for s in result.sta_stats}
    per_sta = {i: by_id[i].latencies["VO"] for i in vo_ids}
    assert kpi["worst_vo_p99_us"] == worst_sta_percentile(per_sta, 99)[0]


def test_pooled_kpis_match_aggregate_vo_latency_percentile(run):
    _, sim, result = run
    kpi = _kpi_of(result, sim)
    assert kpi["pooled_vo_p95_us"] == aggregate_vo_latency_percentile(result, 95)
    assert kpi["pooled_vo_p99_us"] == aggregate_vo_latency_percentile(result, 99)
    assert kpi["vo_mean_us"] == pytest.approx(result.mean_latency("VO"))
    assert kpi["vo_samples"] == len(result.latencies("VO")) > 0


def test_jain_matches_run_result_fairness(run):
    _, sim, result = run
    kpi = _kpi_of(result, sim)
    assert kpi["jain_vo_mean_latency"] == pytest.approx(result.fairness("VO"))
    assert 0.5 <= kpi["jain_vo_mean_latency"] <= 1.0  # VO STA 2대


def test_counter_kpis_match_the_main_1144_row(run):
    """BE TXOP·AP 몫·DS·폐기는 `experiments/main_1144.py::_row`가 이미 계산하는 방식이다."""
    _, sim, result = run
    spec = importlib.util.spec_from_file_location("main_1144", EXPERIMENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    item = {
        "mode_set": "main", "num_sta": NUM_STA, "vo_msdu_bytes": 160,
        "bandwidth_mhz": 80, "qsrc_threshold": 2, "enforce_psrc_limit": True,
        "mode": "pedca", "seed": SEED,
    }
    row = module._row(item, SIM_TIME, result)
    kpi = _kpi_of(result, sim)
    assert kpi["be_txops_ap"] == row["be_txops_ap"] > 0
    assert kpi["be_txops_sta"] == row["be_txops_sta"] > 0
    assert kpi["be_txops"] == row["be_txops_ap"] + row["be_txops_sta"]
    assert round(kpi["ap_txop_share"], 4) == row["ap_txop_share"]
    assert kpi["be_success_ap"] == row["be_success_ap"]
    assert kpi["be_success_sta"] == row["be_success_sta"]
    assert kpi["ds_transmitted"] == row["ds_transmitted"]
    assert kpi["pedca_txops"] == row["pedca_txops"]
    assert kpi["drops_retry"] == row["dropped"]
    assert kpi["drops_lifetime"] == row["lifetime_dropped"]
    assert round(kpi["collision_rate"], 4) == row["collision_rate"]
    assert kpi["worst_vo_p95_us"] == pytest.approx(row["worst_p95_us"], abs=0.05)


def test_the_main_set_satisfies_the_be_role_assumption(run):
    _, sim, result = run
    roles = Roles.from_stations(sim.stations).with_be_check(Counters.from_run_result(result))
    assert roles.be_roles_ok
    assert roles.ap_ids == (0,) and roles.vo_ids == (1, 2)
    assert roles.non_vo_ids == tuple(range(3, NUM_STA + 1))


# ======================================================================
# 3. 역할 가정이 깨지면 숫자를 내지 않는다
# ======================================================================
def _toy_result(**ap_latencies) -> RunResult:
    stats = [
        StaStats(sta_id=0, pedca_enabled=False, vo_enabled=False, is_ap=True,
                 latencies={"BE": [1, 2], **ap_latencies}, edca_txops=5),
        StaStats(sta_id=1, pedca_enabled=True, vo_enabled=True,
                 latencies={"VO": [10, 20, 30]}, edca_txops=3, pedca_txops=1,
                 ds_transmitted=2),
        StaStats(sta_id=2, pedca_enabled=False, vo_enabled=False,
                 latencies={"BE": [4]}, edca_txops=4),
    ]
    return RunResult(config_summary={}, sta_stats=stats, sim_time=1,
                     total_transmissions=10, medium_collisions=1)


def _roles(result: RunResult) -> Roles:
    stations = [type("S", (), {"id": s.sta_id, "is_ap": s.is_ap,
                               "vo_enabled": s.vo_enabled})() for s in result.sta_stats]
    return Roles.from_stations(stations).with_be_check(Counters.from_run_result(result))


def test_be_txops_follow_the_roles_when_the_assumption_holds():
    result = _toy_result()
    kpi = compute_kpi(vo_samples_from_result(result), Counters.from_run_result(result),
                      _roles(result))
    assert (kpi["be_txops_ap"], kpi["be_txops_sta"], kpi["be_txops"]) == (5, 4, 9)
    assert kpi["ap_txop_share"] == pytest.approx(5 / 9)
    assert (kpi["be_success_ap"], kpi["be_success_sta"]) == (2, 1)
    assert kpi["collision_rate"] == pytest.approx(0.1)


def test_be_txops_are_nan_when_the_ap_has_non_be_traffic():
    """AP가 VO도 보내면 `edca_txops`(AC 무관)는 더 이상 BE TXOP 수가 아니다."""
    result = _toy_result(VO=[7])
    roles = _roles(result)
    assert not roles.be_roles_ok
    kpi = compute_kpi(vo_samples_from_result(result), Counters.from_run_result(result), roles)
    for key in ("be_txops", "be_txops_ap", "be_txops_sta", "ap_txop_share"):
        assert math.isnan(kpi[key])
    assert kpi["be_success_ap"] == 2  # AC_BE 성공 수는 역할 가정과 무관하다


# ======================================================================
# 4. 카운터·지문·열 순서
# ======================================================================
def test_counters_difference_and_total_round_trip():
    early = Counters.from_run_result(_toy_result())
    late = Counters.from_run_result(_toy_result(BE=[1, 2, 3]))
    delta = late.minus(early)
    assert delta.success[(0, "BE")] == 1 and delta.success[(1, "VO")] == 0
    assert Counters.total([early, delta]).comparable() == late.comparable()
    assert Counters.zero_like(late).comparable() == Counters().comparable()


def test_fingerprint_sees_every_station_statistic():
    base = _toy_result()
    other = _toy_result()
    assert result_fingerprint(base) == result_fingerprint(other)
    other.sta_stats[1].latencies["VO"][-1] += 1
    assert result_fingerprint(base) != result_fingerprint(other)
    other = _toy_result()
    other.sta_stats[2].rx_corrupted = 1
    assert result_fingerprint(base) != result_fingerprint(other)


def test_kpi_keys_are_the_column_order():
    result = _toy_result()
    kpi = compute_kpi(vo_samples_from_result(result), Counters.from_run_result(result),
                      _roles(result))
    assert tuple(kpi) == KPI_KEYS


def test_decision_kpis_count_only_decided_windows():
    result = _toy_result()
    records = [
        {"decided": False, "decision_ms": None, "applied": False, "rejection": None},
        {"decided": True, "decision_ms": 2.0, "applied": True, "rejection": None},
        {"decided": True, "decision_ms": 4.0, "applied": False, "rejection": "ValueError: x"},
        {"decided": True, "decision_ms": 0.0, "applied": False, "rejection": None},
    ]
    kpi = compute_kpi(vo_samples_from_result(result), Counters.from_run_result(result),
                      _roles(result), records=records)
    assert (kpi["decisions"], kpi["actions_applied"], kpi["rejections"]) == (3, 1, 1)
    assert kpi["decision_ms_mean"] == pytest.approx(2.0)
    assert kpi["decision_ms_max"] == 4.0


def test_population_override_restricts_latency_kpis_only():
    """구간 모집단(S2 대비)은 VO 지연 KPI만 바꾸고 카운터 KPI는 BSS 전체로 둔다."""
    result = _toy_result()
    counters = Counters.from_run_result(result)
    roles = _roles(result)
    full = compute_kpi(vo_samples_from_result(result), counters, roles)
    none_active = compute_kpi(vo_samples_from_result(result), counters, roles,
                              population=())
    assert full["vo_samples"] == 3 and none_active["vo_samples"] == 0
    assert math.isnan(none_active["worst_vo_p95_us"])
    assert none_active["be_txops"] == full["be_txops"]
    assert none_active["ds_transmitted"] == full["ds_transmitted"] == 2
