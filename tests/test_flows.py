"""트래픽 플로우 API 검증 (pedca_sim/traffic.py).

도착 과정을 `FlowSource` 객체가 정하고, 큐 엔트리가 **실제 MSDU 바이트를 들고**
들어간다 (`Frame.payload_bytes`). 지금 있는 것은 API 골격과 검증용 `CbrFlow`
하나다 — 트래픽 모델 카탈로그(BV3/FTP/HTTP/GMG/VoIP)는 파라미터 출처가 확인된
뒤에 올린다 (docs/DESIGN-traffic.md 머리말 4번, §5).

**가장 중요한 성질: `flows`가 비어 있으면(기본) 도착 과정도 egress도 그대로다.**
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import pytest

from pedca_sim import BssConfig, CbrFlow, SimConfig, Simulator
from pedca_sim.config import (
    AC_LIST,
    EdcaConfig,
    PedcaConfig,
    PhyModel,
    TopologyConfig,
    TraceConfig,
    TrafficConfig,
)
from pedca_sim.phy import ppdu_duration, single_frame_txop_duration, vo_txop_duration
from pedca_sim.placement import GridSites, UniformDisk
from pedca_sim.rng import RngStreams

MAC_HEADER = TrafficConfig().mac_header_bytes
RNG = random.Random(0)


def _sim(flows=(), sim_time=100_000, seed=3, num_sta=4, **kw) -> Simulator:
    return Simulator(
        SimConfig(
            sim_time=sim_time, seed=seed,
            bss=[BssConfig(num_sta=num_sta, num_vo=2, num_pedca=1, flows=flows)],
            **kw,
        )
    )


def _all_frames(sta, ac: str) -> list:
    """이 AC가 이번 실행에서 다룬 프레임 전부 (큐 + 성공 + 폐기)."""
    e = sta.edcafs[ac]
    return list(e.queue) + e.tx_success + e.tx_dropped + e.tx_lifetime_dropped


# ======================================================================
# 기본은 legacy 경로 — 하드 제약
# ======================================================================
def test_default_bss_has_no_flows():
    assert BssConfig().flows == ()


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_empty_flows_keeps_the_legacy_arrival_process(seed):
    """`flows=()`는 분기 하나만 지나칠 뿐 도착 과정을 건드리지 않는다."""
    shorthand = Simulator(
        SimConfig(sim_time=150_000, num_sta=6, num_vo=3, num_pedca=1, seed=seed)
    ).run()
    explicit = Simulator(
        SimConfig(sim_time=150_000, seed=seed,
                  bss=[BssConfig(num_sta=6, num_vo=3, num_pedca=1, flows=())])
    ).run()
    for a, b in zip(shorthand.sta_stats, explicit.sta_stats):
        assert a.latencies == b.latencies
        assert a.dropped == b.dropped
        assert a.ds_transmitted == b.ds_transmitted


def test_legacy_frames_have_no_payload_bytes():
    """legacy 큐 엔트리는 크기 없는 자리표시자다 (DESIGN-traffic.md §4c)."""
    sim = _sim(sim_time=60_000)
    sim.run()
    for sta in sim.non_ap_stations:
        for ac in AC_LIST:
            assert all(f.payload_bytes is None for f in _all_frames(sta, ac))


# ======================================================================
# CbrFlow — 도착 시각·크기 결정론
# ======================================================================
@pytest.mark.parametrize(
    "now,expected",
    [(0, 0), (1, 1000), (999, 1000), (1000, 1000), (1001, 2000), (2500, 3000)],
)
def test_cbr_arrival_times_are_deterministic(now, expected):
    flow = CbrFlow(ac="VO", period_us=1000, msdu_bytes=200)
    assert flow.next_arrivals(now, RNG) == [(expected, 200)]


@pytest.mark.parametrize("now,expected", [(0, 300), (300, 300), (301, 1300)])
def test_cbr_start_offset_shifts_the_grid(now, expected):
    flow = CbrFlow(ac="VO", period_us=1000, msdu_bytes=64, start_offset_us=300)
    assert flow.next_arrivals(now, RNG) == [(expected, 64)]


def test_cbr_consumes_no_randomness():
    """CBR은 난수를 쓰지 않는다 — 도착이 설정만의 함수인 기준선이다."""
    flow = CbrFlow(ac="VO", period_us=1000, msdu_bytes=200)
    rng = random.Random(1)
    before = rng.getstate()
    for now in range(0, 5000, 137):
        flow.next_arrivals(now, rng)
    assert rng.getstate() == before


@pytest.mark.parametrize(
    "kw,pattern",
    [
        (dict(ac="PEDCA"), "AC가 아니다"),
        (dict(period_us=0), "period_us"),
        (dict(msdu_bytes=0), "msdu_bytes"),
        (dict(start_offset_us=-1), "start_offset_us"),
    ],
)
def test_cbr_rejects_invalid_parameters(kw, pattern):
    base = dict(ac="VO", period_us=1000, msdu_bytes=200)
    base.update(kw)
    with pytest.raises(ValueError, match=pattern):
        CbrFlow(**base)


def test_bss_rejects_a_flow_with_an_unknown_ac():
    @dataclass(frozen=True)
    class _Bad:
        ac: str = "PEDCA"

        def next_arrivals(self, now, rng):
            return []

    with pytest.raises(ValueError, match="AC가 아니다"):
        BssConfig(flows=(_Bad(),))


# ======================================================================
# 플로우 -> 큐 -> egress
# ======================================================================
def test_flow_arrivals_match_the_configured_period():
    period, sim_time = 5_000, 100_000
    sim = _sim(flows=(CbrFlow(ac="VO", period_us=period, msdu_bytes=200),),
               sim_time=sim_time)
    sim.run()
    for sta in sim.non_ap_stations:
        # k = 0, period, 2*period, ... < sim_time
        assert len(_all_frames(sta, "VO")) == sim_time // period


def test_flow_frames_carry_payload_bytes_and_arrival_time():
    period, msdu = 5_000, 200
    sim = _sim(flows=(CbrFlow(ac="VO", period_us=period, msdu_bytes=msdu),))
    sim.run()
    for sta in sim.non_ap_stations:
        frames = _all_frames(sta, "VO")
        assert frames
        assert all(f.payload_bytes == msdu for f in frames)
        # enqueue_time은 **도착 시각**이다 (틱 시각이 아니라)
        assert sorted(f.enqueue_time for f in frames) == [
            k * period for k in range(len(frames))
        ]


def test_flows_replace_both_legacy_paths():
    """플로우를 켜면 legacy AC_VO CBR도 full-buffer도 돌지 않는다.

    두 도착 과정을 섞으면 제공 부하가 무엇인지 말할 수 없게 된다.
    """
    sim = _sim(flows=(CbrFlow(ac="VI", period_us=5_000, msdu_bytes=200),))
    sim.run()
    for sta in sim.non_ap_stations:
        assert _all_frames(sta, "VI"), "플로우 AC에 프레임이 없다"
        assert not _all_frames(sta, "VO"), "legacy VO 도착이 함께 돌았다"
        assert not _all_frames(sta, "BE"), "full-buffer BE가 함께 돌았다"
        assert sta.next_vo_arrival is None


@pytest.mark.parametrize("msdu", [200, 1500])
def test_airtime_is_derived_from_the_msdu_size(msdu):
    """DATA 프레임 길이 = ppdu_duration(MSDU + MAC 헤더). AC와 무관하다."""
    cfg = SimConfig(
        sim_time=80_000, seed=3, trace=TraceConfig(frames=True),
        bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1,
                       flows=(CbrFlow(ac="VO", period_us=5_000, msdu_bytes=msdu),))],
    )
    sim = Simulator(cfg)
    sim.run()
    data = [f for f in sim.trace.frames if f.kind == "data"]
    assert data
    assert {f.duration for f in data} == {ppdu_duration(msdu + MAC_HEADER, cfg.phy)}


def test_txop_duration_follows_the_queue_head():
    """head가 크기를 들고 있으면 그 크기의 1프레임 교환 길이를 쓴다."""
    from pedca_sim.frames import Frame, FrameKind

    cfg = SimConfig(sim_time=1, num_sta=4, num_vo=2, num_pedca=0, seed=1)
    sim = Simulator(cfg)
    sta = sim.non_ap_stations[0]
    t, phy = cfg.timing, cfg.phy

    # 크기 없는 legacy 엔트리 -> 190B VO 프레임 가정
    sta.edcafs["VO"].enqueue(
        Frame(kind=FrameKind.DATA, tx=sta.id, rx=0, start_time=0, end_time=1, ac="VO")
    )
    assert sta._txop_duration("VO") == vo_txop_duration(190, phy, t)

    # 플로우 MSDU -> 실제 크기
    sta.edcafs["VI"].enqueue(
        Frame(kind=FrameKind.DATA, tx=sta.id, rx=0, start_time=0, end_time=1,
              ac="VI", payload_bytes=1200)
    )
    assert sta._txop_duration("VI") == single_frame_txop_duration(
        1200 + MAC_HEADER, phy, t
    )


def test_ap_has_no_flow_traffic():
    """AP 다운링크는 이번 범위 밖이다 (traffic.py::step의 TODO)."""
    sim = _sim(flows=(CbrFlow(ac="VO", period_us=5_000, msdu_bytes=200),))
    sim.run()
    ap = next(s for s in sim.stations if s.is_ap)
    for ac in AC_LIST:
        assert not _all_frames(ap, ac)


# ======================================================================
# 버스트 — 시그니처가 존재하는 이유 (DESIGN-traffic.md §4b(2))
# ======================================================================
@dataclass(frozen=True)
class _BurstFlow:
    """한 시각에 MSDU 여러 개. 비디오 프레임 하나 = MSDU 여러 개의 축소판."""

    ac: str = "VO"
    at: int = 500
    count: int = 3
    msdu_bytes: int = 100

    def next_arrivals(self, now, rng):
        if now <= self.at:
            return [(self.at, self.msdu_bytes)] * self.count
        return []  # 한 번 터지고 끝


def test_a_burst_enqueues_every_arrival_in_one_tick():
    flow = _BurstFlow()
    sim = _sim(flows=(flow,), sim_time=2_000)
    sta = sim.non_ap_stations[0]

    sim.run_until(flow.at)          # 틱 0 .. at-1
    assert not sta.edcafs["VO"].queue
    sim.run_until(flow.at + 1)      # 틱 at
    assert len(sta.edcafs["VO"].queue) == flow.count

    sim.run()                       # 소진된 플로우는 더 만들지 않는다
    assert len(_all_frames(sta, "VO")) == flow.count


def test_arrivals_before_the_requested_floor_are_rejected():
    """계약 위반을 조용히 넘기면 방출 루프가 진행하지 못한다 (무한 루프)."""

    class _Backward:
        ac = "VO"

        def next_arrivals(self, now, rng):
            return [(0, 100)]  # 항상 0 -> 두 번째 호출에서 하한을 어긴다

    sim = _sim(flows=(_Backward(),), sim_time=10)
    with pytest.raises(ValueError, match="오름차순"):
        sim.run()


def test_out_of_order_arrivals_within_a_burst_are_rejected():
    """묶음 내부가 역순이면 뒤쪽 도착이 조용히 한 틱 늦게 나간다."""

    class _Unsorted:
        ac = "VO"

        def next_arrivals(self, now, rng):
            return [(now + 10, 100), (now + 5, 100)]

    sim = _sim(flows=(_Unsorted(),), sim_time=10)
    with pytest.raises(ValueError, match="오름차순"):
        sim.run()


# ======================================================================
# 격리 — 다른 BSS/STA를 밀지 않는다
# ======================================================================
def _two_bss(flows) -> SimConfig:
    """1 km 떨어진 BSS 두 개. 서로 전혀 들리지 않으므로 매체를 공유하지 않는다.

    (수신 전력이 -118 dBm으로 CCA-PD(-76)·CCA-ED(-62)에 한참 못 미친다.)
    따라서 BSS 1의 트래픽이 BSS 0의 통계를 바꿨다면 그것은 **난수 스트림이 밀린
    것**이다 — 이 테스트가 잡으려는 것이 그것이다 (rng.py 참조).
    """
    return SimConfig(
        sim_time=120_000, seed=4, phy_model=PhyModel.SIMPLE,
        bss=[
            BssConfig(num_sta=4, num_vo=2, num_pedca=1, measured=(i == 0),
                      edca=EdcaConfig(), pedca=PedcaConfig(), traffic=TrafficConfig(),
                      placement=UniformDisk(cell_radius_m=5.0),
                      flows=(flows if i == 1 else ()))
            for i in range(2)
        ],
        topology=TopologyConfig(site_layout=GridSites(columns=2, spacing_m=1000.0)),
    )


def _bss_behaviour(res, bss_id: int) -> list:
    return [
        [s.sta_id, s.latencies, s.dropped, s.internal_collisions,
         s.external_failures, s.ds_transmitted, s.rx_decoded, s.rx_corrupted]
        for s in res.sta_stats if s.bss_id == bss_id
    ]


def test_flows_in_one_bss_do_not_disturb_an_isolated_bss():
    without = Simulator(_two_bss(())).run()
    with_flows = Simulator(
        _two_bss((CbrFlow(ac="VO", period_us=2_000, msdu_bytes=1500),))
    ).run()
    assert _bss_behaviour(without, 0) == _bss_behaviour(with_flows, 0)
    assert _bss_behaviour(without, 1) != _bss_behaviour(with_flows, 1)


def test_flow_state_is_kept_per_sta():
    """플로우 객체는 BSS 전체가 공유하므로 상태는 generator 쪽에 있어야 한다."""
    period = 5_000
    sim = _sim(flows=(CbrFlow(ac="VO", period_us=period, msdu_bytes=200),),
               sim_time=40_000)
    sim.run()
    keys = set(sim.traffic._flow_pending)
    assert keys == {(sta.id, 0) for sta in sim.non_ap_stations}
    # STA마다 같은 수의 도착을 받았다 (한 STA가 다른 STA의 진행을 소비하지 않는다)
    counts = {len(_all_frames(sta, "VO")) for sta in sim.non_ap_stations}
    assert counts == {40_000 // period}


def test_config_summary_reports_the_flow_count():
    sim = Simulator(_two_bss((CbrFlow(ac="VO", period_us=2_000, msdu_bytes=200),)))
    assert sim.config_summary()["num_flows"] == [0, 1]


# ======================================================================
# STA별 위상 디더 (CbrFlow.dither) — 도착 동기화가 만드는 주기적 충돌 제거
#
# 플로우 객체는 BSS 전체가 공유하고 CBR은 난수를 안 쓰므로, 디더가 없으면 같은
# BSS의 STA 전원이 같은 틱에 도착을 받는다. 경부하에서는 도착 시점에 매체가 AIFS
# 이상 idle이라 전원이 백오프 0으로 같은 슬롯에 전송한다 (§10.23.2.4) — 매 주기
# 반복되는 충돌이고, 그 충돌이 QSRC를 올려 P-EDCA 게이트를 주기적으로 열어 버린다.
# ======================================================================
DITHER_PERIOD = 5_000
DITHER_TIME = 100_000


def _dither_sim(dither: bool, *, seed=3, num_pedca=0, period=DITHER_PERIOD,
                sim_time=DITHER_TIME, num_sta=4) -> Simulator:
    """경부하 CBR 하나짜리 단일 BSS. num_pedca 기본 0 = 순수 EDCA."""
    return Simulator(
        SimConfig(
            sim_time=sim_time, seed=seed,
            bss=[BssConfig(
                num_sta=num_sta, num_vo=num_sta, num_pedca=num_pedca,
                flows=(CbrFlow(ac="VO", period_us=period, msdu_bytes=200,
                               dither=dither),),
            )],
        )
    )


def _arrivals(sta, ac: str = "VO") -> list[int]:
    """이 STA가 받은 도착 시각 전부 (오름차순). enqueue_time = 도착 시각."""
    return sorted(f.enqueue_time for f in _all_frames(sta, ac))


def _offsets(sim: Simulator) -> dict:
    return dict(sim.traffic._flow_offsets)


def _external_failures(res) -> int:
    return sum(sum(s.external_failures.values()) for s in res.sta_stats)


def test_dither_scatters_the_arrival_grid_across_stas():
    """오프셋이 STA마다 다르고, 도착 격자가 서로 정렬되지 않는다."""
    sim = _dither_sim(True)
    sim.run()
    offsets = _offsets(sim)
    assert set(offsets) == {(sta.id, 0) for sta in sim.non_ap_stations}
    assert all(0 <= v < DITHER_PERIOD for v in offsets.values())
    # 4 STA 전원이 같은 오프셋을 받지 않는다 (여기서는 전부 다르다).
    assert len(set(offsets.values())) == len(offsets)

    grids = [set(_arrivals(sta)) for sta in sim.non_ap_stations]
    for i, a in enumerate(grids):
        for b in grids[i + 1:]:
            assert not (a & b), "두 STA가 같은 틱에 도착을 받는다 (디더 무효)"


def test_dither_offsets_are_reproducible_and_seed_dependent():
    a, b = _dither_sim(True, seed=3), _dither_sim(True, seed=3)
    a.run()
    b.run()
    assert _offsets(a) == _offsets(b)

    other = _dither_sim(True, seed=11)
    other.run()
    assert _offsets(other) != _offsets(a)


def test_dither_draws_exactly_one_number_per_sta_from_the_traffic_stream():
    """오프셋은 `streams.traffic(sta_id)`의 첫 draw 하나다 (CRN의 근거)."""
    sim = _dither_sim(True)
    sim.run()
    fresh = RngStreams(sim.streams.master)
    for sta in sim.non_ap_stations:
        rng = fresh.traffic(sta.id)
        assert rng.randint(0, DITHER_PERIOD - 1) == _offsets(sim)[(sta.id, 0)]
        # 그 한 번 말고는 소비가 없다 (CBR은 난수를 쓰지 않는다).
        assert rng.getstate() == sim.streams.traffic(sta.id).getstate()


def test_dither_offsets_and_arrivals_survive_a_pedca_change():
    """CRN: 트래픽은 (master seed, STA id)만의 함수다 (rng.py).

    P-EDCA를 켜면 MAC 동작은 달라지지만 도착은 통제 변수로 고정되어야 한다.
    """
    off = _dither_sim(True, num_pedca=0)
    on = _dither_sim(True, num_pedca=2)
    off.run()
    on.run()
    assert _offsets(off) == _offsets(on)
    assert {s.id: _arrivals(s) for s in off.non_ap_stations} == {
        s.id: _arrivals(s) for s in on.non_ap_stations
    }


def test_dither_shifts_the_grid_without_changing_the_period():
    """위상만 옮긴다 — 간격은 정확히 period_us이고 도착 수도 그대로다."""
    sim = _dither_sim(True)
    sim.run()
    plain = _dither_sim(False)
    plain.run()
    for sta in sim.non_ap_stations:
        arrivals = _arrivals(sta)
        offset = _offsets(sim)[(sta.id, 0)]
        assert arrivals[0] == offset, "첫 도착 = 오프셋 (격자 0의 평행이동)"
        diffs = {b - a for a, b in zip(arrivals, arrivals[1:])}
        assert diffs == {DITHER_PERIOD}
        assert len(arrivals) == DITHER_TIME // DITHER_PERIOD
    assert {len(_arrivals(s)) for s in plain.non_ap_stations} == {
        DITHER_TIME // DITHER_PERIOD
    }


def test_dither_defaults_to_off_and_keeps_the_old_arrival_grid():
    """기본값은 off — 도착 시각열이 예전 그대로(STA 전원 동일)여야 한다."""
    assert CbrFlow(ac="VO", period_us=1_000, msdu_bytes=200).dither is False

    sim = _dither_sim(False)
    sim.run()
    grid = [k * DITHER_PERIOD for k in range(DITHER_TIME // DITHER_PERIOD)]
    for sta in sim.non_ap_stations:
        assert _arrivals(sta) == grid
    assert set(_offsets(sim).values()) == {0}


def test_dither_off_consumes_no_randomness():
    """dither 미지정 설정은 난수 소비까지 불변이다 — 스트림이 손도 안 탄 상태다."""
    sim = _dither_sim(False)
    sim.run()
    fresh = RngStreams(sim.streams.master)
    for sta in sim.non_ap_stations:
        assert (
            sim.streams.traffic(sta.id).getstate()
            == fresh.traffic(sta.id).getstate()
        )


def test_each_flow_gets_its_own_offset_in_tuple_order():
    """플로우별로 따로 추첨하고, 추첨 순서는 flows 튜플 순서다.

    순서가 고정이므로 **뒤쪽 플로우를 건드려도 앞쪽 플로우의 오프셋은 그대로다** —
    이게 깨지면 "플로우 하나만 바꾼" 비교가 다른 플로우의 도착까지 밀어 버린다.
    """
    def run(second_dither: bool) -> Simulator:
        sim = Simulator(SimConfig(
            sim_time=30_000, seed=3,
            bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=0, flows=(
                CbrFlow(ac="VO", period_us=5_000, msdu_bytes=200, dither=True),
                CbrFlow(ac="BE", period_us=3_000, msdu_bytes=300,
                        dither=second_dither),
            ))],
        ))
        sim.run()
        return sim

    both = run(True)
    offsets = _offsets(both)
    for sta in both.non_ap_stations:
        vo, be = offsets[(sta.id, 0)], offsets[(sta.id, 1)]
        assert vo != be, "두 플로우가 같은 draw를 나눠 쓰고 있다"
        assert _arrivals(sta, "VO")[0] == vo
        assert _arrivals(sta, "BE")[0] == be

    first_only = _offsets(run(False))
    assert {k: v for k, v in offsets.items() if k[1] == 0} == {
        k: v for k, v in first_only.items() if k[1] == 0
    }
    assert all(v == 0 for k, v in first_only.items() if k[1] == 1)


def test_a_negative_sta_offset_is_rejected():
    """오프셋은 격자를 **뒤로** 미는 값이다."""

    class _Backwards:
        ac = "VO"

        def sta_offset(self, rng):
            return -1

        def next_arrivals(self, now, rng):
            return [(max(now, 0), 100)]

    sim = _sim(flows=(_Backwards(),), sim_time=10)
    with pytest.raises(ValueError, match="sta_offset"):
        sim.run()


def test_the_arrival_contract_is_checked_after_the_offset_is_applied():
    """계약 검사(오름차순·하한)는 평행이동 후 **절대 시각** 기준이다."""

    class _Stuck:
        """격자 시간 0만 돌려준다 -> 절대 시각은 항상 offset."""

        ac = "VO"

        def sta_offset(self, rng):
            return 100

        def next_arrivals(self, now, rng):
            return [(0, 100)]

    sim = _sim(flows=(_Stuck(),), sim_time=1_000)
    with pytest.raises(ValueError, match="오름차순") as excinfo:
        sim.run()
    # 메시지의 숫자가 시뮬레이션 시각 축에 있다 (격자 0이 아니라 절대 100).
    assert "도착 시각 100 < 101" in str(excinfo.value)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_dither_removes_the_periodic_collision_at_low_load(seed):
    """통합: 경부하에서 도착 동기화가 만들던 주기적 외부 충돌이 사라진다.

    디더 없이는 매 주기(5 ms)마다 STA 4대가 같은 슬롯에 전송한다 — sim_time
    100 ms = 20 주기에서 외부 실패가 수십 회 쌓인다. 디더를 켜면 도착이 주기
    안에 흩어져 거의 남지 않는다 (남는 것은 오프셋이 우연히 가까운 쌍).
    """
    plain = _dither_sim(False, seed=seed).run()
    dithered = _dither_sim(True, seed=seed).run()
    baseline = _external_failures(plain)
    assert baseline >= 20, "기준선에 동기화 충돌이 없다 — 설정을 다시 볼 것"
    assert _external_failures(dithered) <= baseline // 10
