"""검증 세트 프리셋 — IEEE 802.11-26/0932r2 시나리오 A/B (`pedca_sim.scenarios`).

여기서 고정하는 것은 **프리셋이 원문의 설정을 실제로 만들어 내는가**다.
곡선이 맞는지는 실험 스크립트(`experiments/validation_0932.py`)의 몫이고,
그 판정은 가정 표를 함께 봐야 하므로 테스트가 할 일이 아니다.

성질 여덟:

  1. 모든 (시나리오, rate, 모드)가 설정 검증을 통과한다.
  2. **멤버십**: P-EDCA 모드에서 BSS 0의 id 1..5만 P-EDCA STA이고, baseline은
     전원 False다. 시나리오 B의 BSS 1은 두 모드 모두 전원 False다.
  3. **타이밍**: AIFS[VO] = 34 us, P-EDCA 파라미터가 원문 값, ds_duration 97.
  4. **주기 산술**: 1500 B x 8 / rate. 100 Mbps -> 120 us.
  5. **배경 트래픽 없음**: VI/BE/BK는 한 프레임도 나가지 않는다.
  6. **집성이 실제로 발동한다**: 고부하에서 A-MPDU에 2개 이상이 실리고 256 이하다.
  7. `worst_sta_p95`가 합성 데이터에서 정의대로 동작한다.
  8. 양 모드가 실제로 돌고, P-EDCA 모드에서 DS-CTS가 나간다.

**기본 설정은 건드리지 않는다.** 프리셋은 새 조합일 뿐이므로, 이 모듈이 있든
없든 `SimConfig()`의 동작 지문은 같다 (다른 테스트 모듈들이 그것을 고정한다).
"""

from __future__ import annotations

import math

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import AC_LIST, BSS_ID_STRIDE
from pedca_sim.metrics import RunResult, StaStats
from pedca_sim.scenarios import (
    TGBN_0932_RATES,
    TGBN_0932_REFERENCE,
    cbr_period_us,
    pedca_sta_ids,
    reduction_pct,
    reference_row,
    tgbn_0932_config,
    worst_sta_p95,
)

#: 짧은 E2E 실행 길이 (us). 지연 통계용이 아니라 배선 점검용이다.
SHORT = 200_000

#: 원문의 P-EDCA STA id (BSS 0 local 1..5).
KPI_IDS = [1, 2, 3, 4, 5]

ALL_CASES = [
    (scenario, rate, pedca)
    for scenario, rates in TGBN_0932_RATES.items()
    for rate in rates
    for pedca in (True, False)
]


# ======================================================================
# 1. 설정 생성·검증
# ======================================================================
@pytest.mark.parametrize("scenario,rate,pedca", ALL_CASES)
def test_every_case_builds_and_validates(scenario, rate, pedca):
    """__post_init__의 검증(BSS 제약·P-EDCA strict 인코딩)을 전부 통과해야 한다."""
    cfg = tgbn_0932_config(scenario, rate, pedca, seed=1, sim_time_us=SHORT)
    assert isinstance(cfg, SimConfig)
    assert cfg.strict_standard is True
    # strict 검사가 실제로 돌았다는 것 — 값이 표준 범위 밖이면 여기서 예외가 났다.
    assert cfg.pedca.validate(strict=True) == []
    # Simulator까지 세워져야 설정이 완결된 것이다 (EDCAF 생성에서 키 누락이 드러난다).
    assert Simulator(cfg).non_ap_stations


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError, match="시나리오"):
        tgbn_0932_config("C", 1e7, True, seed=1)


def test_reference_curve_has_both_scenarios_and_five_points():
    assert set(TGBN_0932_REFERENCE) == {"A", "B"}
    for scenario, table in TGBN_0932_REFERENCE.items():
        assert len(table) == 5
        assert TGBN_0932_RATES[scenario] == tuple(sorted(table))
        for eht_s, pedca_s in table.values():
            # 어느 점에서도 P-EDCA가 EHT보다 느리지 않다 (원문 감소율이 전부 양수).
            assert 0 < pedca_s <= eht_s


def test_reference_row_reproduces_the_published_reductions():
    """원문이 함께 싣는 감소율과 우리가 P95 두 개에서 유도한 값이 같아야 한다."""
    published = {
        ("A", 1e6): 2.77, ("A", 5e6): 42.86, ("A", 1e7): 52.42,
        ("A", 5e7): 51.57, ("A", 1e8): 87.12,
        ("B", 1e6): 30.77, ("B", 5e6): 53.37, ("B", 1e7): 36.34,
        ("B", 1.5e7): 44.74, ("B", 2e7): 39.54,
    }
    for (scenario, rate), expected in published.items():
        assert reference_row(scenario, rate)["ref_reduction_pct"] == pytest.approx(
            expected, abs=0.01
        )


# ======================================================================
# 2. 멤버십 — 누가 P-EDCA STA인가
# ======================================================================
def _membership(scenario: str, pedca: bool) -> dict[int, bool]:
    sim = Simulator(tgbn_0932_config(scenario, 1e7, pedca, seed=1, sim_time_us=SHORT))
    return {s.id: s.pedca_enabled for s in sim.non_ap_stations}


@pytest.mark.parametrize("scenario", ["A", "B"])
def test_only_the_first_five_stations_of_bss0_are_pedca(scenario):
    on = _membership(scenario, pedca=True)
    assert [i for i, v in on.items() if v] == KPI_IDS


@pytest.mark.parametrize("scenario", ["A", "B"])
def test_baseline_has_no_pedca_station_at_all(scenario):
    off = _membership(scenario, pedca=False)
    assert not any(off.values())


def test_scenario_b_second_bss_is_never_pedca():
    for pedca in (True, False):
        m = _membership("B", pedca)
        second = {i: v for i, v in m.items() if i >= BSS_ID_STRIDE}
        assert len(second) == 10, "BSS 1의 STA가 10대여야 한다"
        assert not any(second.values())


def test_pedca_sta_ids_is_the_same_in_both_modes():
    """감소율은 **같은 STA 집합**의 두 모드 비교여야 한다."""
    for scenario in ("A", "B"):
        ids = [
            pedca_sta_ids(tgbn_0932_config(scenario, 1e7, p, seed=1, sim_time_us=SHORT))
            for p in (True, False)
        ]
        assert ids[0] == ids[1] == KPI_IDS


def test_scenario_shapes_match_the_document():
    a = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT).resolve_bss()
    b = tgbn_0932_config("B", 1e7, True, seed=1, sim_time_us=SHORT).resolve_bss()
    assert [(x.num_sta, x.num_vo, x.num_pedca) for x in a] == [(10, 10, 5)]
    assert [(x.num_sta, x.num_vo, x.num_pedca) for x in b] == [(10, 10, 5), (10, 10, 0)]
    assert all(x.measured for x in a + b)


# ======================================================================
# 3. 타이밍·파라미터
# ======================================================================
def test_aifs_for_ac_vo_is_34_microseconds():
    """원문의 AIFS 34 us = aSIFSTime 16 + AIFSN 2 x aSlotTime 9."""
    cfg = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT)
    assert cfg.timing.sifs_time == 16
    assert cfg.timing.slot_time == 9
    for bss in cfg.resolve_bss():
        assert bss.edca.aifsn["VO"] == 2
        assert bss.edca.aifs("VO", cfg.timing) == 34
    # EDCAF에도 같은 값이 실려야 한다 (설정과 런타임이 갈라지지 않는지).
    sim = Simulator(cfg)
    for sta in sim.non_ap_stations:
        assert sta.edcafs["VO"].aifs(cfg.timing) == 34


def test_edca_contention_window_for_ac_vo_matches_the_document():
    """원문 CWmin 7 / CWmax 15. 본 시뮬레이터 기본 유도값(3/7)과 다르다."""
    cfg = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT)
    assert SimConfig().edca.cwmin["VO"] == 3, "기본값이 바뀌었다면 이 대비가 무의미하다"
    for bss in cfg.resolve_bss():
        assert bss.edca.cwmin["VO"] == 7
        assert bss.edca.cwmax["VO"] == 15
        # 전 AC가 채워져 있어야 한다 — 부분 dict면 유도 규칙이 돌지 않아 키가 빈다.
        assert set(bss.edca.cwmin) == set(bss.edca.cwmax) == set(AC_LIST)


def test_pedca_parameters_match_the_document():
    cfg = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT)
    pedca = cfg.resolve_bss()[0].pedca
    assert (pedca.cwmin, pedca.cwmax, pedca.aifsn) == (7, 7, 2)
    assert (pedca.cwds, pedca.psrc_threshold, pedca.qsrc_threshold) == (0, 1, 2)
    # 표준 고정 81 µs(bn D2.1 §37.2.2 ¶2). 원문의 "contention duration 97us"는 NOTE 1의 최대 카운트다운
    # 16 + (2 + 7) × 9 = 97이다(2026-11-23 원문 재확인 — 모듈 독스트링 가정 표).
    assert pedca.ds_duration == 81
    assert 97 == cfg.timing.sifs_time + (pedca.aifsn + pedca.cwmax) * cfg.timing.slot_time
    assert pedca.enabled is True
    # 연구용 스위치는 표준 동작 그대로여야 한다 (paper_compat_pedca가 아니다).
    assert pedca.require_qsrc_gate is True
    assert pedca.randomize_ds_slot is True
    assert pedca.enforce_psrc_limit is True
    # strict 검증이 97 us를 거부하지 않는다 — ds_duration은 §9.4.2.360.3의
    # 인코딩 필드가 아니라 Duration 값이라 validate()의 검사 대상이 아니다.
    assert pedca.validate(strict=True) == []


def test_phy_and_aggregation_knobs_match_the_document():
    cfg = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT)
    assert (cfg.phy.bandwidth_mhz, cfg.phy.mcs, cfg.phy.spatial_streams) == (80, 9, 2)
    edca = cfg.resolve_bss()[0].edca
    assert edca.block_ack_acs == frozenset({"VO"})
    assert edca.ba_buffer_size == 256
    assert edca.multi_exchange is False
    assert edca.txop_limit["VO"] == 6000
    # lifetime = 실행 길이. 만료가 일어날 수 없으므로 사실상 무한 큐다.
    assert edca.msdu_lifetime_us["VO"] == SHORT
    assert cfg.rts_cts is True
    assert cfg.phy_model.value == "ideal"


def test_max_ppdu_cap_is_not_binding():
    """원문 Max PPDU 5.46 ms. 256 x 1530 B A-MPDU가 그 아래여야 가정이 성립한다."""
    from pedca_sim.phy import ampdu_duration

    cfg = tgbn_0932_config("A", 1e8, True, seed=1, sim_time_us=SHORT)
    full = ampdu_duration([1530] * 256, cfg.phy)
    assert full < 5_460, f"A-MPDU 256개가 {full} us — Max PPDU cap에 걸린다"
    # TXOP limit 예산(6000 - RTS - CTS - BA - 3 SIFS)에도 여유가 있어야 한다.
    t = cfg.timing
    budget = 6000 - t.rts_time - t.cts_time - t.block_ack_tx_time - 3 * t.sifs_time
    assert full < budget


# ======================================================================
# 4. CBR 주기 산술
# ======================================================================
@pytest.mark.parametrize(
    "rate,period",
    [(1e6, 12_000), (5e6, 2_400), (1e7, 1_200), (1.5e7, 800), (2e7, 600),
     (5e7, 240), (1e8, 120)],
)
def test_cbr_period_is_msdu_bits_over_rate(rate, period):
    assert cbr_period_us(rate) == period


def test_flows_carry_that_period_with_dither_on():
    for scenario in ("A", "B"):
        cfg = tgbn_0932_config(scenario, 1e8, True, seed=1, sim_time_us=SHORT)
        for bss in cfg.resolve_bss():
            assert len(bss.flows) == 1
            flow = bss.flows[0]
            assert (flow.ac, flow.period_us, flow.msdu_bytes) == ("VO", 120, 1500)
            assert flow.dither is True


def test_a_rate_without_an_integer_period_is_rejected():
    """반올림이 제공 부하를 조용히 바꾸면 '얼마를 걸었는가'를 말할 수 없다."""
    with pytest.raises(ValueError, match="정수 CBR 주기"):
        cbr_period_us(7e6)


# ======================================================================
# 5. 배경 트래픽 없음
# ======================================================================
@pytest.mark.parametrize("scenario", ["A", "B"])
def test_no_background_traffic_is_generated(scenario):
    """기본 `full_buffer_acs=("BE",)`를 끄지 않으면 AC_BE가 매체를 채운다."""
    cfg = tgbn_0932_config(scenario, 1e7, True, seed=1, sim_time_us=SHORT)
    for bss in cfg.resolve_bss():
        assert bss.traffic.full_buffer_acs == ()
    res = Simulator(cfg).run()
    for ac in ("VI", "BE", "BK"):
        assert sum(len(s.latencies.get(ac, [])) for s in res.sta_stats) == 0
        assert sum(s.dropped.get(ac, 0) for s in res.sta_stats) == 0
    # AC_VO는 실제로 나가야 한다 (위 0들이 '아무것도 안 돌았다'가 아니어야 한다).
    assert res.summary()["vo_success"] > 0


# ======================================================================
# 6. A-MPDU 집성이 실제로 발동한다
# ======================================================================
def test_aggregation_actually_packs_more_than_one_mpdu_under_load():
    """고부하(100 Mbps/STA)에서 A-MPDU에 2개 이상이 실리고, 상한 256을 넘지 않는다."""
    sim = Simulator(tgbn_0932_config("A", 1e8, True, seed=1, sim_time_us=SHORT))
    sim.run()
    packed = [k for s in sim.non_ap_stations for k in s.ampdu_mpdus]
    assert packed, "A-MPDU가 한 번도 만들어지지 않았다"
    assert max(packed) > 1, f"집성이 발동하지 않았다 (최대 {max(packed)}개)"
    assert max(packed) <= 256


def test_low_rate_does_not_need_aggregation():
    """대비 — 1 Mbps에서는 도착이 드물어 A-MPDU가 대부분 1개짜리다."""
    sim = Simulator(tgbn_0932_config("A", 1e6, True, seed=1, sim_time_us=SHORT))
    sim.run()
    packed = [k for s in sim.non_ap_stations for k in s.ampdu_mpdus]
    assert packed
    assert max(packed) <= 2


# ======================================================================
# 7. worst_sta_p95 단위 테스트 (합성 데이터)
# ======================================================================
def _result(latencies: dict[int, list[int]]) -> RunResult:
    stats = [
        StaStats(sta_id=i, pedca_enabled=True, vo_enabled=True, latencies={"VO": v})
        for i, v in latencies.items()
    ]
    return RunResult(config_summary={}, sta_stats=stats, sim_time=1)


def test_worst_sta_p95_takes_the_maximum_over_the_given_stations():
    res = _result({1: [10, 20, 30], 2: [100, 200, 300], 3: [1, 1, 1]})
    out = worst_sta_p95(res, [1, 2, 3])
    assert out["worst_sta_id"] == 2
    assert out["worst_p95_us"] == pytest.approx(290.0)
    assert out["per_sta_p95_us"][1] == pytest.approx(29.0)
    assert out["per_sta_success"] == {1: 3, 2: 3, 3: 3}


def test_worst_sta_p95_ignores_stations_outside_the_list():
    """KPI는 P-EDCA STA 5대의 것이다 — 나머지가 더 나빠도 섞이면 안 된다."""
    res = _result({1: [10], 2: [20], 9: [10_000]})
    assert worst_sta_p95(res, [1, 2])["worst_sta_id"] == 2


def test_worst_sta_p95_reports_nan_when_a_station_never_succeeded():
    """0도 무한대도 아니다 — '측정이 없다'와 '값이 크다'는 다른 사건이다."""
    res = _result({1: [10, 20], 2: []})
    out = worst_sta_p95(res, [1, 2])
    assert math.isnan(out["worst_p95_us"])
    assert out["worst_sta_id"] == 2
    assert out["per_sta_success"][2] == 0


def test_worst_sta_p95_rejects_unknown_station_ids():
    with pytest.raises(ValueError, match="결과에 없는 STA id"):
        worst_sta_p95(_result({1: [10]}), [1, 42])


def test_reduction_pct_definition():
    assert reduction_pct(100.0, 40.0) == pytest.approx(60.0)
    assert math.isnan(reduction_pct(0.0, 1.0))
    assert math.isnan(reduction_pct(float("nan"), 1.0))


# ======================================================================
# 8. 양 모드 E2E smoke
# ======================================================================
@pytest.mark.parametrize("pedca", [True, False])
def test_both_modes_run_end_to_end(pedca):
    cfg = tgbn_0932_config("A", 1e7, pedca, seed=1, sim_time_us=SHORT)
    res = Simulator(cfg).run()
    out = worst_sta_p95(res, pedca_sta_ids(cfg))
    assert all(n > 0 for n in out["per_sta_success"].values())
    assert out["worst_p95_us"] > 0
    # BA 하에서는 retry-limit 폐기가 없고(§10.23.2.12.1 ¶1), lifetime = 실행 길이라
    # 만료도 없다. 즉 이 프리셋에서 프레임이 나가는 경로는 성공뿐이다.
    assert sum(sum(s.dropped.values()) for s in res.sta_stats) == 0
    assert res.summary()["lifetime_dropped"] == 0


def test_ds_cts_is_transmitted_in_the_pedca_mode():
    """P-EDCA 모드가 실제로 P-EDCA 경로를 쓰는지 — 안 쓰면 두 모드가 같은 실행이다."""
    on = Simulator(tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=SHORT)).run()
    off = Simulator(tgbn_0932_config("A", 1e7, False, seed=1, sim_time_us=SHORT)).run()
    assert on.summary()["ds_transmitted"] > 0
    assert off.summary()["ds_transmitted"] == 0
    assert on.summary()["pedca_txops"] > 0
    assert off.summary()["pedca_txops"] == 0


def test_scenario_b_runs_with_two_mutually_audible_bss():
    """IDEAL + 다중 BSS: 두 BSS가 서로를 들어야 한다 (원문에 배치가 없다)."""
    sim = Simulator(tgbn_0932_config("B", 1e7, True, seed=1, sim_time_us=SHORT))
    first = next(s for s in sim.non_ap_stations if s.id < BSS_ID_STRIDE)
    other_bss = [s.id for s in sim.stations if s.id >= BSS_ID_STRIDE]
    assert other_bss
    assert all(i in first.rx_power for i in other_bss), "BSS 간 상호 가청이 아니다"
    res = sim.run()
    assert len(res.bss_ids()) == 2
    assert all(
        sum(len(s.latencies.get("VO", [])) for s in res.sta_stats if s.bss_id == b) > 0
        for b in res.bss_ids()
    )
