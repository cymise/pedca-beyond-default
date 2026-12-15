"""본실험 세트 프리셋 — IEEE 802.11-24/1144r1 (`pedca_sim.scenarios`).

여기서 고정하는 것은 **프리셋이 원문의 설정을 실제로 만들어 내는가**다.
숫자가 원문과 맞는지(교정)는 실험 스크립트(`experiments/main_1144.py`)의 몫이고,
그 판정은 가정 표를 함께 봐야 하므로 테스트가 할 일이 아니다.

T1~T5의 기구 자체(플로우 계약·AP 다운링크·TXOP 무작위화·ap_edca·기본 지문 불변)는
`tests/test_main_set.py`가 고정한다. 이 모듈은 **그 손잡이들이 1144r1 설정으로
올바르게 묶였는가**만 본다.

성질 여덟:

  1. 손잡이 전수: 트래픽 세 갈래·EDCA·AP EDCA·P-EDCA·PHY가 스펙대로 서 있다.
  2. ULL 수 표 (0467r1 슬라이드 5)와 그 밖의 STA 수 거부.
  3. 1 BSS 전용 — `num_bss != 1`은 NotImplementedError (§10.4는 v2).
  4. `pedca` on/off는 **멤버십만** 다르다 (`config_summary()` 대조).
  5. 빌더는 결정적이다 (같은 인자 -> 같은 설정 -> 같은 실행).
  6. CRN — P-EDCA on/off가 VO 도착 시각을 건드리지 않는다.
  7. 역할이 실제로 돈다 — AP가 BE를 보내고, VO STA는 BE를 한 프레임도 안 받는다.
  8. 대조표(`INTEL_0467_REFERENCE`) 전사 검사와 합산 분위수 헬퍼의 산술.

마지막으로 실험 스크립트가 import되고 `--smoke`가 CSV를 쓴다 (배선 점검).

**기본 설정은 건드리지 않는다.** 프리셋은 새 조합일 뿐이므로, 이 모듈이 있든
없든 `SimConfig()`의 동작 지문은 같다 (`tests/test_main_set.py`가 그것을 고정한다).
"""

from __future__ import annotations

import csv
import importlib.util
import math
from pathlib import Path

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import AC_LIST, EdcaConfig
from pedca_sim.metrics import RunResult, StaStats, percentile
from pedca_sim.scenarios import (
    INTEL_0467_REFERENCE,
    INTEL_0467_STA_COUNTS,
    INTEL_0467_STATS,
    INTEL_1144_MSDU_BYTES,
    aggregate_vo_latency_percentile,
    intel_0467_reference_row,
    intel_1144_config,
    intel_num_vo,
    pooled_vo_latencies,
)

#: 짧은 E2E 실행 길이 (us). 지연 통계용이 아니라 배선 점검용이다.
SHORT = 300_000

#: 실험 스크립트의 경로. `experiments/`는 패키지가 아니라 파일에서 직접 적재한다.
EXPERIMENT_PATH = (
    Path(__file__).resolve().parent.parent / "experiments" / "main_1144.py"
)


def _all_frames(sta, ac: str) -> list:
    """큐에 남은 것 + 나간 것 전부. `tests/test_main_set.py`와 같은 관례."""
    e = sta.edcafs[ac]
    return list(e.queue) + e.tx_success + e.tx_dropped + e.tx_lifetime_dropped


def _cfg(num_sta=8, msdu=1600, *, pedca=True, seed=1, **kw) -> SimConfig:
    return intel_1144_config(
        num_sta, msdu, pedca=pedca, seed=seed, sim_time_us=SHORT, **kw
    )


# ======================================================================
# 1. 손잡이 전수 — 스펙의 모든 칸이 실제로 서는가
# ======================================================================
def test_topology_and_phy_match_the_spec():
    cfg = _cfg()
    assert (cfg.phy.bandwidth_mhz, cfg.phy.mcs, cfg.phy.spatial_streams) == (80, 7, 2)
    assert cfg.phy_model.value == "ideal"
    assert cfg.rts_cts is True
    assert cfg.strict_standard is True
    # 타이밍은 본 시뮬레이터 기본 = 표준이다(결정 126, 127 — 원문 미기재): aSIFSTime 16 µs
    # (REVmf Table 27-61), 데이터 PPDU는 기본 UHR MU(결정 130).
    assert cfg.timing.sifs_time == 16
    assert cfg.timing.legacy_response_timeout is False
    assert cfg.phy.ppdu_model == "uhr_mu"
    assert len(cfg.resolve_bss()) == 1
    bss = cfg.resolve_bss()[0]
    assert (bss.num_sta, bss.num_vo, bss.num_pedca) == (8, 2, 2)
    assert bss.measured is True


def test_calibration_preset_switches_bandwidth_and_qsrc():
    """교정용 인자 둘 — 원문은 20 MHz · DS 자격 실패 1회 (§10.5)."""
    cfg = _cfg(bandwidth_mhz=20, qsrc_threshold=1)
    assert cfg.phy.bandwidth_mhz == 20
    assert cfg.resolve_bss()[0].pedca.qsrc_threshold == 1
    # 1도 §9.4.2.360.3의 1..3 안이므로 strict는 계속 켜져 있어야 한다.
    assert cfg.strict_standard is True
    assert cfg.pedca.validate(strict=True) == []


def test_vo_flow_is_the_documented_arrival_process():
    for msdu in INTEL_1144_MSDU_BYTES:
        bss = _cfg(msdu=msdu).resolve_bss()[0]
        assert len(bss.vo_flows) == 1
        flow = bss.vo_flows[0]
        assert flow.ac == "VO"
        assert (flow.period_min_us, flow.period_max_us) == (10_000, 22_000)
        assert flow.msdu_bytes == msdu
        # 16,000/32,000 B는 같은 틱 버스트로 쪼개진다 (§10.2 결정 4).
        assert flow.split_bytes == 1500
        # STA마다 독립 도착 — 끄면 매 주기 동기 충돌이 된다.
        assert flow.dither is True
        # 전원 대상 플로우와 다운링크 플로우는 비어 있다 (ULL은 **업링크만**).
        assert bss.flows == ()
        assert bss.downlink_vo_flows == ()


def test_traffic_roles_are_wired_all_four_switches():
    traffic = _cfg().resolve_bss()[0].traffic
    assert traffic.full_buffer_acs == ("BE",)
    # ULL STA에는 배경을 얹지 않는다 (§10.2 결정 3).
    assert traffic.full_buffer_on_vo_stas is False
    # 이게 빠지면 비-VO STA가 통째로 침묵한다 (플로우 0개).
    assert traffic.full_buffer_with_flows is True
    # AP 다운링크 (§10.2 결정 5).
    assert traffic.downlink_full_buffer_acs == ("BE",)
    assert traffic.mac_header_bytes == 30


def test_sta_edca_uses_the_derived_defaults_which_are_the_document_values():
    """원문 "STA CW 15/1023"은 AC_BE 행이고, 그것이 곧 우리 유도 기본값이다."""
    assert EdcaConfig().cwmin["BE"] == 15, "기본값이 바뀌었다면 이 대비가 무의미하다"
    assert EdcaConfig().cwmax["BE"] == 1023
    edca = _cfg().resolve_bss()[0].edca
    assert edca.cwmin["BE"] == 15
    assert edca.cwmax["BE"] == 1023
    assert edca.aifsn == {"VO": 2, "VI": 2, "BE": 3, "BK": 7}
    assert set(edca.cwmin) == set(edca.cwmax) == set(AC_LIST)


def test_sta_edca_txop_and_aggregation_knobs():
    edca = _cfg().resolve_bss()[0].edca
    # BE TXOP limit U[1.5, 5] ms를 TXOP마다 재추첨 (1144r1 슬라이드 8).
    assert edca.txop_limit_random == {"BE": (1500, 5000)}
    # AC_VO 집성은 0932 프리셋과 같은 값이다.
    assert edca.block_ack_acs == frozenset({"VO"})
    assert edca.ba_buffer_size == 256
    assert edca.txop_limit["VO"] == 6000
    assert edca.multi_exchange is False
    # lifetime = 실행 길이 (사실상 무한 큐).
    assert edca.msdu_lifetime_us == {"VO": SHORT}


def test_ap_edca_is_the_document_override():
    bss = _cfg().resolve_bss()[0]
    assert bss.ap_edca is not None
    # 원문 "AP CW 15/63".
    assert bss.ap_edca.cwmin["BE"] == 15
    assert bss.ap_edca.cwmax["BE"] == 63
    # `ap_edca`는 통째 교체라 STA 쪽 무작위화가 넘어오지 않는다 — 다시 걸어야 한다.
    assert bss.ap_edca.txop_limit_random == {"BE": (1500, 5000)}
    # AP의 다운링크는 크기 없는 자리표시자라 BA에 담을 수 없다.
    assert bss.ap_edca.block_ack_acs == frozenset()
    # STA의 BE CWmax와 실제로 다르다 (같으면 오버라이드가 무의미하다).
    assert bss.edca.cwmax["BE"] == 1023


@pytest.mark.parametrize("qsrc", [1, 2])
def test_pedca_parameters_are_table_37_1_except_qsrc(qsrc):
    pedca = _cfg(qsrc_threshold=qsrc).resolve_bss()[0].pedca
    assert (pedca.aifsn, pedca.cwmin, pedca.cwmax, pedca.cwds) == (2, 7, 7, 0)
    assert pedca.psrc_threshold == 1
    assert pedca.qsrc_threshold == qsrc
    # 0932 프리셋의 97은 그 문서가 적은 값이다 — 여기는 표준 81.
    assert pedca.ds_duration == 81
    # 연구용 스위치는 표준 동작 그대로다 (모듈 독스트링의 PSRC 주석 참조).
    assert pedca.require_qsrc_gate is True
    assert pedca.randomize_ds_slot is True
    assert pedca.enforce_psrc_limit is True
    assert pedca.validate(strict=True) == []


def test_psrc_limit_defaults_to_the_standard_cap_and_reaches_the_runtime():
    """§10.5의 교정 변형 — HiP-EDCA 원안은 PSRC 상한이 없다.

    **기본은 True**(Table 37-1의 PSRC 1 = 표준 준수, §10.2 결정 6)여야 하고,
    끈 값은 두 곳에 도달해야 한다.

      - STA가 실제로 읽는 `pedca_params` — 거기서 끊기면 표는 "PSRC 무제한"이라고
        말하는데 실행은 상한을 걸고 있게 된다
        (`sta.py::_pedca_conditions_met`가 이 필드를 본다).
      - `config_summary()`의 `pedca_enforce_psrc_limit` — 표준 밖 구성을 돌린
        사실이 결과에 남아야 한다 (형제 스위치 `pedca_qsrc_gate`/
        `pedca_randomize_ds`와 같은 BSS별 리스트 형태).
    """
    default = _cfg().resolve_bss()[0].pedca
    assert default.enforce_psrc_limit is True
    assert default.psrc_threshold == 1
    assert Simulator(_cfg()).config_summary()["pedca_enforce_psrc_limit"] == [True]

    for flag in (True, False):
        cfg = _cfg(num_sta=12, enforce_psrc_limit=flag, qsrc_threshold=1)
        assert cfg.resolve_bss()[0].pedca.enforce_psrc_limit is flag
        # SimConfig 수준 사본에도 같은 값이 가야 한다 (strict 검사가 보는 객체).
        assert cfg.pedca.enforce_psrc_limit is flag
        sim = Simulator(cfg)
        members = [s for s in sim.non_ap_stations if s.pedca_enabled]
        assert members
        assert all(s.pedca_params.enforce_psrc_limit is flag for s in members)
        summary = sim.config_summary()
        assert summary["pedca_enforce_psrc_limit"] == [flag]
        # 형제 스위치와 같은 형태여야 한다 (BSS별 리스트).
        assert summary["pedca_qsrc_gate"] == [True]
        assert summary["pedca_randomize_ds"] == [True]
        # 두 변형의 요약이 **이 키에서만** 갈린다 — 다른 게 같이 움직이면
        # on/off 비교가 PSRC의 효과가 아니게 된다.
        other = Simulator(
            _cfg(num_sta=12, enforce_psrc_limit=not flag, qsrc_threshold=1)
        ).config_summary()
        assert {k for k in summary if summary[k] != other[k]} == {
            "pedca_enforce_psrc_limit"
        }


@pytest.mark.parametrize("num_sta", sorted({4, *INTEL_0467_STA_COUNTS}))
@pytest.mark.parametrize("pedca", [True, False])
def test_every_case_builds_and_validates(num_sta, pedca):
    """__post_init__의 검증(BSS 제약·P-EDCA strict·TXOP 무작위화 sink)을 통과한다."""
    cfg = _cfg(num_sta=num_sta, pedca=pedca)
    assert isinstance(cfg, SimConfig)
    # Simulator까지 세워져야 설정이 완결된 것이다 (EDCAF 생성에서 키 누락이 드러난다).
    assert len(Simulator(cfg).non_ap_stations) == num_sta


# ======================================================================
# 2. ULL 수 표 (0467r1 슬라이드 5)
# ======================================================================
@pytest.mark.parametrize(
    "num_sta,num_vo",
    [(4, 1), (5, 2), (6, 2), (7, 2), (8, 2), (9, 3), (10, 3), (11, 3), (12, 3),
     (13, 4), (14, 4), (15, 4), (16, 4)],
)
def test_num_vo_table(num_sta, num_vo):
    assert intel_num_vo(num_sta) == num_vo
    assert _cfg(num_sta=num_sta).resolve_bss()[0].num_vo == num_vo


def test_the_table_agrees_with_the_reference_rows():
    """대조표의 키 `(STA, ULL)`와 표가 어긋나면 교정이 다른 설정을 대조한다."""
    for num_sta, num_vo in INTEL_0467_REFERENCE:
        assert intel_num_vo(num_sta) == num_vo


def test_an_unknown_sta_count_is_rejected_without_an_explicit_num_vo():
    """25 % 반올림을 여기서 발명하면 원문에 없는 조합이 원문 값처럼 섞인다."""
    with pytest.raises(ValueError, match="슬라이드 5"):
        _cfg(num_sta=20)


def test_an_explicit_num_vo_overrides_the_table():
    bss = _cfg(num_sta=20, num_vo=5).resolve_bss()[0]
    assert (bss.num_sta, bss.num_vo, bss.num_pedca) == (20, 5, 5)


# ======================================================================
# 3. 1 BSS 전용
# ======================================================================
@pytest.mark.parametrize("num_bss", [2, 4])
def test_multi_bss_is_not_implemented_yet(num_bss):
    with pytest.raises(NotImplementedError, match="§10.4"):
        _cfg(num_bss=num_bss)


def test_bad_run_length_is_rejected():
    with pytest.raises(ValueError, match="sim_time_us"):
        intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=0)


# ======================================================================
# 4. 두 모드는 멤버십만 다르다
# ======================================================================
def test_pedca_on_off_differ_only_in_membership():
    """차이가 그 둘뿐이어야 on/off 비교가 P-EDCA의 효과가 된다."""
    on = Simulator(_cfg(pedca=True)).config_summary()
    off = Simulator(_cfg(pedca=False)).config_summary()
    differing = {k for k in on if on[k] != off[k]}
    assert differing == {"num_pedca", "pedca_enabled"}
    assert (on["num_pedca"], off["num_pedca"]) == ([2], [0])
    assert (on["pedca_enabled"], off["pedca_enabled"]) == ([True], [False])


def test_pedca_membership_is_every_vo_station():
    """원문의 DS 곡선은 "ULL 전원이 DS"다 (§10.5)."""
    sim = Simulator(_cfg(num_sta=16, pedca=True))
    bss = sim.cfg.resolve_bss()[0]
    on = [s.id for s in sim.non_ap_stations if s.pedca_enabled]
    assert on == list(bss.vo_station_ids())
    assert len(on) == 4
    off = Simulator(_cfg(num_sta=16, pedca=False))
    assert not any(s.pedca_enabled for s in off.non_ap_stations)


# ======================================================================
# 5. 결정성
# ======================================================================
def test_the_builder_is_deterministic():
    a, b = _cfg(num_sta=12, msdu=16000), _cfg(num_sta=12, msdu=16000)
    assert a is not b
    assert Simulator(a).config_summary() == Simulator(b).config_summary()
    ra, rb = Simulator(a).run(), Simulator(b).run()
    assert [s.latencies for s in ra.sta_stats] == [s.latencies for s in rb.sta_stats]


# ======================================================================
# 6. CRN — 도착 시각은 P-EDCA와 무관하다
# ======================================================================
def test_vo_arrivals_are_identical_across_pedca():
    """이것이 성립해야 두 조건의 차이를 P-EDCA의 효과로 읽을 수 있다 (rng.py)."""
    def arrivals(pedca: bool) -> dict:
        sim = Simulator(_cfg(num_sta=12, msdu=1600, pedca=pedca, seed=7))
        sim.run()
        return {
            sta.id: sorted(f.enqueue_time for f in _all_frames(sta, "VO"))
            for sta in sim.non_ap_stations
            if sta.vo_enabled
        }

    on = arrivals(True)
    assert on == arrivals(False)
    assert all(times for times in on.values()), "도착이 아예 없으면 비교가 공허하다"


# ======================================================================
# 7. 역할이 실제로 돈다
# ======================================================================
def test_the_ap_actually_transmits_downlink_be():
    """AP가 굶으면 "양방향 full buffer"가 이름만 남는다 (GUIDE 5c절)."""
    res = Simulator(_cfg(num_sta=12)).run()
    ap = next(s for s in res.sta_stats if s.is_ap)
    assert ap.edca_txops > 0
    assert ap.success_count("BE") > 0


def test_vo_stations_carry_no_background_traffic():
    """§10.2 결정 3 — ULL STA는 VO만. BE가 섞이면 원문과 다른 설정이다."""
    sim = Simulator(_cfg(num_sta=12))
    res = sim.run()
    by_id = {s.sta_id: s for s in res.sta_stats}
    # 큐에 남은 것까지 세는 이유: 12 STA 포화 BE의 300 ms 창에서는 한 번도 TXOP을
    # 못 잡는 STA가 나온다. "트래픽이 얹혔는가"는 성공 수가 아니라 enqueue로 본다.
    for sta in sim.non_ap_stations:
        if sta.vo_enabled:
            assert _all_frames(sta, "VO"), f"STA{sta.id}에 ULL 도착이 없다"
            for ac in ("VI", "BE", "BK"):
                assert not _all_frames(sta, ac), f"STA{sta.id}에 AC_{ac}가 섞였다"
            assert by_id[sta.id].success_count("VO") > 0
        else:
            assert _all_frames(sta, "BE"), f"STA{sta.id}에 배경 BE가 없다"
            assert not _all_frames(sta, "VO")
            assert by_id[sta.id].success_count("VO") == 0
    non_vo_ids = list(sim.cfg.resolve_bss()[0].non_vo_station_ids())
    assert sum(by_id[i].success_count("BE") for i in non_vo_ids) > 0


def test_large_msdus_are_split_into_a_same_tick_burst():
    """32,000 B = 21 x 1,500 + 1 x 500 이 **같은 틱에** 들어온다 (§10.2 결정 4)."""
    sim = Simulator(_cfg(num_sta=8, msdu=32000))
    sim.run()
    sta = next(s for s in sim.non_ap_stations if s.vo_enabled)
    frames = _all_frames(sta, "VO")
    assert frames
    sizes = {f.payload_bytes for f in frames}
    assert sizes <= {1500, 500}, sizes
    by_time: dict[int, int] = {}
    for f in frames:
        by_time[f.enqueue_time] = by_time.get(f.enqueue_time, 0) + 1
    assert max(by_time.values()) == 22


# ======================================================================
# 8. 대조표와 합산 분위수 헬퍼
# ======================================================================
def test_reference_table_shape():
    assert len(INTEL_0467_REFERENCE) == 6
    assert INTEL_0467_STA_COUNTS == (5, 8, 9, 12, 13, 16)
    for row in INTEL_0467_REFERENCE.values():
        assert tuple(row) == INTEL_0467_STATS
        for vo, ds in row.values():
            # 원문의 서사 그대로 — 어느 통계에서도 DS가 VO보다 낫다.
            assert 0 < ds <= vo


def test_reference_vo_tail_grows_with_the_station_count():
    """VO p99는 STA 수에 따라 오른다 — 8.47 -> 18.73 ms.

    **단 16 STA 행은 예외다**(16.74 < 18.73). 0467r1 슬라이드 7의 값이 그렇고
    (p95도 11.15 < 11.89) 전사는 그대로 둔다 — 여기서 고치면 대조표가 원문이
    아니게 된다. 그래서 단조 검사는 5..13 구간에만 건다.
    """
    p99 = [INTEL_0467_REFERENCE[k]["p99"][0] for k in sorted(INTEL_0467_REFERENCE)]
    rising = p99[:-1]
    assert rising == sorted(rising), rising
    assert p99[0] == 8.47 and rising[-1] == 18.73
    assert p99[-1] == 16.74, "16 STA 행의 비단조는 원문 값이다 (독스트링 참조)"


def test_reference_ds_tail_is_flat_across_station_counts():
    """DS는 STA 수와 무관하게 p95 4.1~4.5 ms — "꼬리 절단" 서사의 원본 (§10.5)."""
    for (num_sta, _), row in INTEL_0467_REFERENCE.items():
        assert 4.1 <= row["p95"][1] <= 4.5, (num_sta, row["p95"])
        assert 4.6 <= row["p99"][1] <= 5.5, (num_sta, row["p99"])


def test_reference_row_lookup():
    assert intel_0467_reference_row(12)["p95"] == (10.10, 4.31)
    with pytest.raises(ValueError, match="대조표에 없다"):
        intel_0467_reference_row(7)


def _result(latencies: dict[int, list[int]], **flags) -> RunResult:
    """합성 결과. 키는 sta_id, 값은 AC_VO 지연 리스트."""
    stats = [
        StaStats(
            sta_id=i,
            pedca_enabled=flags.get("pedca", {}).get(i, True),
            vo_enabled=flags.get("vo", {}).get(i, True),
            is_ap=flags.get("ap", {}).get(i, False),
            latencies={"VO": v},
        )
        for i, v in latencies.items()
    ]
    return RunResult(config_summary={}, sta_stats=stats, sim_time=1)


def test_aggregate_percentile_pools_the_values_instead_of_averaging_stations():
    """합산이다 — STA별 분위수의 평균이 아니다 (§10.5)."""
    res = _result({1: [10, 20, 30], 2: [40, 50, 60]})
    assert pooled_vo_latencies(res) == [10, 20, 30, 40, 50, 60]
    # 선형 보간: rank = 0.95 x 5 = 4.75 -> 50 + 0.75 x 10 = 57.5
    assert aggregate_vo_latency_percentile(res, 95) == pytest.approx(57.5)
    assert aggregate_vo_latency_percentile(res, 95) == pytest.approx(
        percentile([10, 20, 30, 40, 50, 60], 95)
    )
    # STA별 분위수의 평균(29 + 59)/2 = 44 와 다르다 — 그 차이가 이 헬퍼의 이유다.
    assert aggregate_vo_latency_percentile(res, 95) != pytest.approx(44.0)


def test_aggregate_percentile_excludes_the_ap_and_non_vo_stations():
    """다운링크 지연은 AP의 통계에 잡힌다 — 합산에 섞이면 안 된다 (GUIDE 5c절)."""
    res = _result(
        {0: [9_999], 1: [10, 20], 2: [30, 40], 3: [5_000]},
        ap={0: True},
        vo={0: False, 3: False},
    )
    assert pooled_vo_latencies(res) == [10, 20, 30, 40]


def test_aggregate_percentile_can_restrict_to_pedca_members():
    res = _result({1: [10, 20], 2: [100, 200]}, pedca={1: True, 2: False})
    assert pooled_vo_latencies(res, pedca_only=True) == [10, 20]
    assert aggregate_vo_latency_percentile(res, 50, pedca_only=True) == pytest.approx(15.0)


def test_aggregate_percentile_is_nan_without_any_success():
    """0도 무한대도 아니다 — '측정이 없다'와 '값이 크다'는 다른 사건이다."""
    assert math.isnan(aggregate_vo_latency_percentile(_result({1: []}), 95))


# ======================================================================
# 9. 실험 스크립트 배선
# ======================================================================
def _experiment_module():
    spec = importlib.util.spec_from_file_location("main_1144", EXPERIMENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_experiment_module_imports():
    module = _experiment_module()
    assert module.MAIN_STA_COUNTS == (4, 8, 12, 16)
    assert module.CALIBRATE_BANDWIDTH_MHZ == 20
    assert module.MAIN_BANDWIDTH_MHZ == 80
    # 교정 축은 대조표에서 유도되어야 한다 (둘이 어긋날 수 없게).
    plan = module._plan("calibrate", [1], smoke=False)
    assert sorted({p["num_sta"] for p in plan}) == list(INTEL_0467_STA_COUNTS)
    assert len(plan) == len(INTEL_0467_STA_COUNTS) * 2


#: CSV가 반드시 담아야 하는 열 — 시나리오·KPI·설정 지문 세 묶음.
EXPECTED_COLUMNS = {
    "mode_set", "num_sta", "num_vo", "num_pedca", "vo_msdu_bytes",
    "bandwidth_mhz", "qsrc_threshold", "mode", "seed", "sim_time_us",
    "vo_pooled_mean_us", "vo_pooled_p90_us", "vo_pooled_p95_us",
    "vo_pooled_p99_us", "vo_success_total", "worst_p95_us", "worst_sta_id",
    "ds_transmitted", "pedca_txops", "edca_txops", "be_txops_ap",
    "be_txops_sta", "ap_txop_share", "collision_rate",
    "cfg_txop_limit_random", "cfg_ap_edca", "cfg_ap_edca_cwmax_be",
    "cfg_ap_txop_limit_random", "cfg_full_buffer_acs",
    "cfg_full_buffer_with_flows", "cfg_full_buffer_on_vo_stas",
    "cfg_downlink_full_buffer_acs",
    # PSRC 변형 (§10.5 교정). 되읽기 열은 `config_summary()`가 같은 값을 싣게 되어
    # 중복이라 뺐다 — 요약 쪽은 위 test_psrc_limit_...이 고정한다.
    "enforce_psrc_limit", "cfg_psrc_threshold",
}


@pytest.mark.parametrize("mode", ["calibrate", "main"])
def test_smoke_run_writes_a_csv_with_the_expected_columns(mode, tmp_path):
    """`--smoke`는 배선 점검이다 — 숫자는 의미 없고 열과 행 수만 본다."""
    out = tmp_path / f"{mode}.csv"
    module = _experiment_module()
    module.main(
        ["--mode", mode, "--smoke", "--jobs", "1", "--out", str(out)]
    )
    with out.open() as f:
        rows = list(csv.DictReader(f))
    assert rows
    assert EXPECTED_COLUMNS <= set(rows[0])
    assert {r["mode_set"] for r in rows} == {mode}
    assert len(rows) == len(module._plan(mode, [1], smoke=True))
    # 설정 지문 열이 실제 값을 싣는지 (빈 문자열이면 요약 키가 바뀐 것이다).
    assert all(r["cfg_ap_edca_cwmax_be"] == "63" for r in rows)
    assert all(r["cfg_full_buffer_on_vo_stas"] == "False" for r in rows)
    # 기본 실행은 표준 준수 PSRC 1이다.
    assert all(r["enforce_psrc_limit"] == "True" for r in rows)


def test_the_psrc_unlimited_variant_runs_and_is_recorded(tmp_path):
    """교정 변형이 CSV에 **끈 값으로** 남아야 한다."""
    out = tmp_path / "psrc.csv"
    module = _experiment_module()
    module.main(
        ["--mode", "calibrate", "--psrc-unlimited", "--smoke",
         "--jobs", "1", "--out", str(out)]
    )
    with out.open() as f:
        rows = list(csv.DictReader(f))
    assert rows
    assert all(r["enforce_psrc_limit"] == "False" for r in rows)
    assert all(r["cfg_psrc_threshold"] == "1" for r in rows)
    assert "cfg_enforce_psrc_limit" not in rows[0], (
        "되읽기 열은 config_summary()의 pedca_enforce_psrc_limit과 중복이라 뺐다"
    )


def test_the_psrc_variant_is_refused_on_the_main_grid():
    """본실험 격자는 §10.2 결정 6의 표준 준수 기본이다 — 조용히 벗어나면 안 된다."""
    module = _experiment_module()
    with pytest.raises(SystemExit):
        module.main(["--mode", "main", "--psrc-unlimited", "--smoke", "--jobs", "1"])
    # 계획 함수 수준에서도 본실험은 항상 상한을 건다.
    assert all(
        item["enforce_psrc_limit"] is True
        for item in module._plan("main", [1], smoke=True, psrc_unlimited=True)
    )
