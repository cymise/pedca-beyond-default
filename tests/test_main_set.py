"""본실험 세트(11-24/1144r1 계보)의 트래픽·TXOP 기구 — T1~T5.

고정하는 것 다섯.

  T1 `UniformPeriodFlow` : 도착 간격 U[min,max] 갱신 과정, 같은 틱 MSDU 버스트
     분할, `TrafficGenerator._draw`와의 계약(하한·오름차순), STA별 위상 디더.
  T2 역할별 플로우 : `BssConfig.vo_flows`는 **VO STA에만**, `flows`는 전원에게.
     `TrafficConfig.full_buffer_with_flows` / `full_buffer_on_vo_stas`.
  T3 AP 다운링크 : `downlink_vo_flows`(목적지별 CRN) + `downlink_full_buffer_acs`
     (§10.2 결정 5의 RA당 1프레임 보충), `Frame.rx` = 목적지.
  T4 TXOP limit 무작위화 : TXOP마다 재추첨, 범위, NAV 정합, **미설정 시 불변**.
  T5 `BssConfig.ap_edca` : AP만 다른 EDCA, 스코프 우선순위 규칙.

**가장 중요한 성질은 마지막 절이다**: 위 전부가 opt-in이고, 기본값에서는 결과도
난수 소비도 한 톨도 바뀌지 않는다 (docs/DESIGN-traffic.md §10.2 결정 10).
"""

from __future__ import annotations

import random

import pytest

from pedca_sim import (
    BssConfig,
    CbrFlow,
    SimConfig,
    Simulator,
    UniformPeriodFlow,
    paper_compat_pedca,
)
from pedca_sim.config import (
    AC_LIST,
    EdcaConfig,
    MSDU_LIFETIME_DEFAULT_US,
    TrafficConfig,
)
from pedca_sim.frames import FrameKind
from pedca_sim.phy import bytes_for_duration, ppdu_duration
from pedca_sim.rng import RngStreams
from pedca_sim.traffic import TrafficGenerator

RNG = random.Random(0)

VO_FLOW = UniformPeriodFlow(ac="VO", period_min_us=10_000, period_max_us=22_000,
                            msdu_bytes=1600)


def _all_frames(sta, ac: str) -> list:
    e = sta.edcafs[ac]
    return list(e.queue) + e.tx_success + e.tx_dropped + e.tx_lifetime_dropped


# ======================================================================
# T1 — UniformPeriodFlow
# ======================================================================
def test_first_arrival_is_the_grid_origin():
    """첫 호출의 하한은 0 이하다(디더가 있으면 음수) — 그것이 첫 도착이다."""
    flow = UniformPeriodFlow("VO", 1000, 2000, 100)
    assert flow.next_arrivals(0, RNG) == [(0, 100)]
    assert flow.next_arrivals(-5000, RNG) == [(0, 100)]


def test_first_arrival_consumes_no_randomness():
    """격자 원점은 추첨이 아니다 — 첫 도착에서 난수를 쓰면 CRN 정렬이 흔들린다."""
    flow = UniformPeriodFlow("VO", 1000, 2000, 100)
    rng = random.Random(1)
    before = rng.getstate()
    flow.next_arrivals(0, rng)
    flow.next_arrivals(-1, rng)
    assert rng.getstate() == before


@pytest.mark.parametrize("lo,hi", [(10_000, 22_000), (300, 400), (7, 7)])
def test_interval_stays_in_the_configured_range(lo, hi):
    """간격 = 다음 도착 - 직전 도착 ~ U[lo, hi]. 양끝 포함."""
    flow = UniformPeriodFlow("VO", lo, hi, 100)
    rng = random.Random(7)
    previous = 0
    seen = set()
    for _ in range(500):
        at = flow.next_arrivals(previous + 1, rng)[0][0]
        seen.add(at - previous)
        previous = at
    assert min(seen) >= lo and max(seen) <= hi
    if hi > lo:
        # 500 표본이면 양끝 근처까지 나온다 — 상수로 굳어 있지 않다는 증거.
        assert len(seen) > 1


@pytest.mark.parametrize(
    "msdu,split,expected",
    [
        (16_000, 1500, [1500] * 10 + [1000]),   # 1144r1 슬라이드 9
        (32_000, 1500, [1500] * 21 + [500]),
        (1600, 1500, [1500, 100]),
        (160, 1500, [160]),
        (3000, 1500, [1500, 1500]),             # 나머지 0이면 조각도 없다
        (16_000, None, [16_000]),               # 분할 끄기
    ],
)
def test_burst_split_arithmetic(msdu, split, expected):
    """`msdu_bytes > split_bytes`면 같은 시각에 조각들을 넣는다 (§10.2 결정 4)."""
    flow = UniformPeriodFlow("VO", 1000, 2000, msdu, split_bytes=split)
    arrivals = flow.next_arrivals(0, RNG)
    assert [size for _, size in arrivals] == expected
    assert {at for at, _ in arrivals} == {0}, "버스트는 같은 틱이다"
    assert sum(size for _, size in arrivals) == msdu, "바이트 총량이 보존된다"


def test_dither_off_consumes_no_randomness():
    """디더가 꺼져 있으면 `sta_offset`이 rng를 건드리지 않는다 (CbrFlow와 같은 계약)."""
    rng = random.Random(3)
    before = rng.getstate()
    assert UniformPeriodFlow("VO", 10, 20, 50, dither=False).sta_offset(rng) == 0
    assert rng.getstate() == before


def test_dither_draws_within_one_max_period():
    flow = UniformPeriodFlow("VO", 10_000, 22_000, 160)
    rng = random.Random(5)
    offsets = {flow.sta_offset(rng) for _ in range(300)}
    assert min(offsets) >= 0
    assert max(offsets) <= 22_000 - 1


@pytest.mark.parametrize(
    "kw,pattern",
    [
        (dict(ac="PEDCA"), "AC가 아니다"),
        (dict(period_min_us=0), "period_min_us"),
        (dict(period_min_us=2000, period_max_us=1000), "period_max_us"),
        (dict(msdu_bytes=0), "msdu_bytes"),
        (dict(split_bytes=0), "split_bytes"),
    ],
)
def test_invalid_flow_is_rejected_at_construction(kw, pattern):
    base = dict(ac="VO", period_min_us=1000, period_max_us=2000, msdu_bytes=100)
    base.update(kw)
    with pytest.raises(ValueError, match=pattern):
        UniformPeriodFlow(**base)


def test_draw_contract_holds_over_a_long_run():
    """`_draw`의 계약(하한 이상·오름차순)을 generator 경로 그대로 검사한다.

    계약이 깨지면 `_flow_step`의 방출 루프가 진행하지 못하고 무한 루프가 된다.
    """
    gen = TrafficGenerator(RngStreams(11))
    sim = Simulator(SimConfig(sim_time=1, seed=11, num_sta=2, num_vo=1,
                              num_pedca=1))
    sta = sim.non_ap_stations[0]
    flow = UniformPeriodFlow("VO", 10_000, 22_000, 16_000)
    rng = random.Random(0)
    floor = 0
    for _ in range(200):
        arrivals = gen._draw(flow, sta, 0, floor, rng, 4321)
        assert arrivals[0][0] >= floor
        assert [a for a, _ in arrivals] == sorted(a for a, _ in arrivals)
        floor = arrivals[-1][0] + 1


def test_arrivals_are_common_random_numbers_across_pedca():
    """P-EDCA on/off가 도착 시각을 건드리지 않는다 (rng.py의 CRN 성질).

    이것이 성립해야 두 조건의 차이를 P-EDCA의 효과로 읽을 수 있다.
    """
    def arrivals(pedca: bool) -> dict:
        cfg = SimConfig(
            sim_time=200_000, seed=4,
            bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=2 if pedca else 0,
                           vo_flows=(VO_FLOW,))],
        )
        sim = Simulator(cfg)
        sim.run()
        return {
            sta.id: sorted(f.enqueue_time for f in _all_frames(sta, "VO"))
            for sta in sim.non_ap_stations
        }

    assert arrivals(True) == arrivals(False)


# ======================================================================
# T2 — 역할별 플로우와 full buffer
# ======================================================================
def _role_sim(sim_time=200_000, seed=2, **traffic_kw) -> Simulator:
    return Simulator(
        SimConfig(
            sim_time=sim_time, seed=seed,
            bss=[BssConfig(
                num_sta=4, num_vo=2, num_pedca=1,
                vo_flows=(VO_FLOW,),
                traffic=TrafficConfig(**traffic_kw),
            )],
        )
    )


def test_vo_flows_reach_only_vo_stas():
    sim = _role_sim()
    sim.run()
    for sta in sim.non_ap_stations:
        frames = _all_frames(sta, "VO")
        if sta.vo_enabled:
            assert frames, f"STA{sta.id}: VO 플로우가 닿지 않았다"
            # 1,600 B는 1,500 + 100으로 쪼개져 들어온다 (split_bytes).
            assert {f.payload_bytes for f in frames} <= {1500, 100}
        else:
            assert not frames, f"STA{sta.id}: 비-VO STA에 VO 프레임이 있다"


def test_vo_flows_only_does_not_fall_back_to_the_legacy_vo_process():
    """vo_flows만 준 BSS의 **비-VO STA**는 legacy 경로로 떨어지면 안 된다.

    떨어지면 AC_VO CBR 도착(190 B 자리표시자)이 되살아나 설정과 어긋난다.
    """
    sim = _role_sim()
    sim.run()
    for sta in sim.non_ap_stations:
        if not sta.vo_enabled:
            assert sta.next_vo_arrival is None
            assert not _all_frames(sta, "VO")


def test_flows_reach_everyone_while_vo_flows_do_not():
    """`flows`(전원)와 `vo_flows`(VO만)가 한 BSS에 공존한다."""
    sim = Simulator(SimConfig(
        sim_time=120_000, seed=6,
        bss=[BssConfig(
            num_sta=4, num_vo=2, num_pedca=1,
            flows=(CbrFlow(ac="BE", period_us=5_000, msdu_bytes=300),),
            vo_flows=(VO_FLOW,),
            traffic=TrafficConfig(full_buffer_acs=()),
        )],
    ))
    sim.run()
    for sta in sim.non_ap_stations:
        assert _all_frames(sta, "BE"), "flows는 전원에게 간다"
        assert bool(_all_frames(sta, "VO")) is sta.vo_enabled


def test_flow_path_ignores_full_buffer_by_default():
    """기본(False)이면 플로우 경로에 full buffer가 얹히지 않는다 — 기존 동작."""
    sim = _role_sim(full_buffer_acs=("BE",))
    sim.run()
    for sta in sim.non_ap_stations:
        assert not _all_frames(sta, "BE")


def test_full_buffer_with_flows_adds_the_background_load():
    sim = _role_sim(full_buffer_acs=("BE",), full_buffer_with_flows=True)
    sim.run()
    for sta in sim.non_ap_stations:
        assert _all_frames(sta, "BE"), f"STA{sta.id}: 배경 BE가 없다"


@pytest.mark.parametrize("with_flows", [False, True])
def test_full_buffer_can_skip_vo_stas(with_flows):
    """1144r1 "Other STA has bidirectional full buffer BE" — legacy·플로우 양쪽."""
    if with_flows:
        sim = _role_sim(full_buffer_acs=("BE",), full_buffer_with_flows=True,
                        full_buffer_on_vo_stas=False)
    else:
        sim = Simulator(SimConfig(
            sim_time=200_000, seed=2, num_sta=4, num_vo=2, num_pedca=1,
            traffic=TrafficConfig(full_buffer_on_vo_stas=False),
        ))
    sim.run()
    for sta in sim.non_ap_stations:
        has_be = bool(_all_frames(sta, "BE"))
        assert has_be is not sta.vo_enabled, f"STA{sta.id} vo={sta.vo_enabled}"
        if sta.vo_enabled:
            assert _all_frames(sta, "VO"), "VO 트래픽까지 사라지면 안 된다"


# ======================================================================
# T3 — AP 다운링크
# ======================================================================
def _dl_sim(sim_time=200_000, seed=1, num_sta=4, num_vo=2, **kw) -> Simulator:
    traffic_kw = {k: kw.pop(k) for k in list(kw) if k in TrafficConfig.__dataclass_fields__}
    return Simulator(SimConfig(
        sim_time=sim_time, seed=seed,
        bss=[BssConfig(num_sta=num_sta, num_vo=num_vo, num_pedca=1,
                       traffic=TrafficConfig(**traffic_kw), **kw)],
    ))


def test_ap_is_silent_without_downlink_config():
    """기본은 "AP는 데이터를 전송하지 않는다" 그대로다."""
    sim = Simulator(SimConfig(sim_time=100_000, seed=1, num_sta=4, num_vo=2))
    res = sim.run()
    ap = res.sta_stats[0]
    assert ap.is_ap
    assert ap.edca_txops == 0 and ap.pedca_txops == 0
    assert all(not sim.stations[0].edcafs[ac].queue for ac in AC_LIST)


def test_downlink_full_buffer_keeps_one_frame_per_destination():
    """§10.2 결정 5: 목적지마다 1개. 전송 중인 것도 큐에 남아 '있는' 것으로 센다."""
    sim = _dl_sim(sim_time=3, downlink_full_buffer_acs=("BE",))
    sim.run_until(1)
    ap = sim.stations[0]
    queue = ap.edcafs["BE"].queue
    dests = [f.rx for f in queue]
    assert sorted(dests) == list(sim.bss[0].station_ids())
    assert len(dests) == len(set(dests)), "목적지당 1개"
    assert all(f.tx == ap.id and f.payload_bytes is None for f in queue)
    sim.run_until(3)
    assert len(ap.edcafs["BE"].queue) == len(dests), "보충이 중복되지 않는다"


def test_downlink_full_buffer_skips_vo_stas_when_configured():
    sim = _dl_sim(sim_time=2, downlink_full_buffer_acs=("BE",),
                  full_buffer_on_vo_stas=False)
    sim.run_until(1)
    dests = sorted(f.rx for f in sim.stations[0].edcafs["BE"].queue)
    assert dests == list(sim.bss[0].non_vo_station_ids())


def test_downlink_refills_after_a_success():
    """성공해 pop된 목적지는 **다음 틱에** 다시 채워진다 (큐 뒤로 → 라운드로빈)."""
    sim = _dl_sim(sim_time=400_000, downlink_full_buffer_acs=("BE",))
    res = sim.run()
    ap_stats = res.sta_stats[0]
    assert ap_stats.edca_txops > 0
    successes = sim.stations[0].edcafs["BE"].tx_success
    assert len({f.rx for f in successes}) == sim.bss[0].num_sta, (
        "한 목적지만 서비스되면 라운드로빈이 아니다"
    )
    # 큐는 언제나 목적지 수만큼 채워져 있다.
    assert len(sim.stations[0].edcafs["BE"].queue) == sim.bss[0].num_sta


def test_downlink_frames_are_received_by_the_addressed_sta():
    sim = _dl_sim(sim_time=400_000, downlink_full_buffer_acs=("BE",))
    res = sim.run()
    assert res.sta_stats[0].edca_txops > 0
    for sta, stats in zip(sim.stations, res.sta_stats):
        if not sta.is_ap:
            assert stats.rx_decoded > 0, f"STA{sta.id}가 아무것도 못 받았다"


def test_downlink_flows_arrive_per_destination():
    """`downlink_vo_flows`는 VO STA **하나당 한 벌**이고 rx가 그 STA다."""
    sim = _dl_sim(sim_time=200_000, downlink_vo_flows=(VO_FLOW,))
    sim.run()
    frames = _all_frames(sim.stations[0], "VO")
    assert frames
    assert {f.rx for f in frames} == set(sim.bss[0].vo_station_ids())
    assert all(f.tx == sim.bss[0].ap_id for f in frames)
    assert all(f.payload_bytes == 1500 or f.payload_bytes == 100 for f in frames)


def test_downlink_flow_arrivals_use_the_destination_stream():
    """난수는 `streams.traffic_dl(목적지)` — 목적지별 CRN이 성립한다.

    STA 수를 늘려도(목적지가 추가돼도) 기존 목적지의 도착 시각이 밀리지 않는다.
    """
    def dl_arrivals(num_sta: int, num_vo: int) -> dict:
        sim = _dl_sim(sim_time=150_000, num_sta=num_sta, num_vo=num_vo,
                      downlink_vo_flows=(VO_FLOW,))
        sim.run()
        out: dict[int, list[int]] = {}
        for f in _all_frames(sim.stations[0], "VO"):
            out.setdefault(f.rx, []).append(f.enqueue_time)
        return {k: sorted(v) for k, v in out.items()}

    small = dl_arrivals(4, 2)
    large = dl_arrivals(8, 3)
    assert small, "다운링크 도착이 없다"
    for dest, times in small.items():
        assert large[dest] == times


def test_uplink_and_downlink_streams_do_not_collide():
    """같은 STA의 업링크 플로우와 그 STA로 가는 다운링크 플로우는 서로 독립이다."""
    up = UniformPeriodFlow("VO", 10_000, 22_000, 160)

    def run(with_downlink: bool) -> dict:
        sim = Simulator(SimConfig(
            sim_time=150_000, seed=9,
            bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=0, vo_flows=(up,),
                           downlink_vo_flows=(VO_FLOW,) if with_downlink else ())],
        ))
        sim.run()
        return {
            sta.id: sorted(f.enqueue_time for f in _all_frames(sta, "VO"))
            for sta in sim.non_ap_stations
        }

    # 업링크 도착 자체는 다운링크를 켜도 그대로다 (스트림이 다르므로).
    assert run(False) == run(True)


def test_downlink_pending_keys_do_not_collide_with_uplink():
    """업링크와 다운링크가 **같은 (id, idx) 키를 다른 맵에** 든다.

    맵 하나를 공유하면 'AP -> STA k의 플로우 0'과 'STA k 자신의 플로우 0'이 같은
    키가 되어 한쪽의 미방출 도착을 다른 쪽이 먹는다 (§10.3 T3).
    """
    sim = _dl_sim(sim_time=50_000, downlink_vo_flows=(VO_FLOW,),
                  vo_flows=(VO_FLOW,))
    sim.run()
    gen = sim.traffic
    dest = min(sim.bss[0].vo_station_ids())
    assert (dest, 0) in gen._flow_pending, "업링크 상태가 없다"
    assert (dest, 0) in gen._dl_pending, "다운링크 상태가 없다"
    # 같은 키인데 **값(다음 도착)이 서로 다르다** = 두 상태가 독립이다.
    assert gen._flow_offsets[(dest, 0)] != gen._dl_offsets[(dest, 0)]
    up = sorted(
        f.enqueue_time for f in _all_frames(sim.stations[dest], "VO")
    )
    down = sorted(
        f.enqueue_time
        for f in _all_frames(sim.stations[0], "VO")
        if f.rx == dest
    )
    assert up and down and up != down


def test_ap_downlink_config_is_in_the_summary():
    sim = _dl_sim(sim_time=2, downlink_full_buffer_acs=("BE",),
                  downlink_vo_flows=(VO_FLOW,))
    summary = sim.config_summary()
    assert summary["downlink_full_buffer_acs"] == [["BE"]]
    assert summary["num_downlink_vo_flows"] == [1]
    assert Simulator(SimConfig()).config_summary()["downlink_full_buffer_acs"] == [[]]


def test_vo_station_ids_match_the_simulator():
    """목적지 유도(`BssConfig`)와 STA 생성(`Simulator`)이 갈라지면 안 된다."""
    sim = Simulator(SimConfig(sim_time=1, seed=1, bss=[
        BssConfig(num_sta=7, num_vo=3, num_pedca=1),
        BssConfig(num_sta=5, num_vo=1, num_pedca=0),
    ]))
    for bss in sim.bss:
        vo = {s.id for s in sim.stations if s.bss is bss and s.vo_enabled}
        assert vo == set(bss.vo_station_ids())
        non_vo = {
            s.id for s in sim.stations
            if s.bss is bss and not s.vo_enabled and not s.is_ap
        }
        assert non_vo == set(bss.non_vo_station_ids())


# ======================================================================
# T4 — BE TXOP limit 무작위화
# ======================================================================
def _txop_sim(span=(1500, 5000), seed=1, sim_time=200_000, **edca_kw) -> Simulator:
    return Simulator(SimConfig(
        sim_time=sim_time, seed=seed,
        bss=[BssConfig(
            num_sta=4, num_vo=2, num_pedca=1,
            edca=EdcaConfig(txop_limit_random={"BE": span} if span else {}, **edca_kw),
        )],
    ))


def _spy_draws(sta) -> list:
    """`_start_txop`의 추첨 결과를 모은다."""
    seen: list = []
    original = sta._draw_txop_limit

    def spy(ac):
        drawn = original(ac)
        seen.append(drawn)
        return drawn

    sta._draw_txop_limit = spy
    return seen


def test_drawn_limit_stays_in_range_and_is_redrawn_each_txop():
    sim = _txop_sim(sim_time=400_000)
    sta = sim.non_ap_stations[-1]  # 비-VO STA = AC_BE만 쓴다
    draws = _spy_draws(sta)
    res = sim.run()
    values = [d[1] for d in draws if d is not None]
    assert len(values) >= 20, "표본이 너무 적다"
    assert all(1500 <= v <= 5000 for v in values)
    assert len(set(values)) > 5, "TXOP마다 재추첨이 아니다"
    # TXOP 시도 수와 추첨 수가 맞는다 (AC_BE만 무작위화 대상이다).
    stats = next(s for s in res.sta_stats if s.sta_id == sta.id)
    assert len(draws) == stats.edca_txops + stats.pedca_txops


def test_the_drawn_limit_sizes_the_frame_and_the_rts_duration():
    """추첨값이 **길이와 NAV에 동시에** 쓰인다 — 둘이 갈라지면 TXOP이 초과된다."""
    sim = _txop_sim(sim_time=1)
    sta = sim.non_ap_stations[-1]
    sta.edcafs["BE"].enqueue(
        sim.traffic._make_frame(sta, "BE", 0)  # legacy 자리표시자
    )
    sta._start_txop(0, "BE", sim.channel, via_pedca=False)
    limit = sta._txop_limit_drawn
    assert limit is not None and limit[0] == "BE" and 1500 <= limit[1] <= 5000
    t, phy = sim.cfg.timing, sim.cfg.phy
    budget = limit[1] - t.rts_time - t.cts_time - t.ack_tx_time - 3 * t.sifs_time
    expected = ppdu_duration(max(bytes_for_duration(budget, phy), 1), phy)
    assert sta.txop.data_length == expected
    rts = next(
        f for f in sim.channel.active_frames(0)
        if f.tx == sta.id and f.kind is FrameKind.RTS
    )
    assert rts.duration == (
        t.cts_time + expected + t.ack_tx_time + 3 * t.sifs_time
    )
    # TXOP이 끝나면 추첨값도 끝난다 — 밖에서는 설정값이 보여야 한다.
    sta._complete_txop(10, success=False)
    assert sta._txop_limit_drawn is None
    assert sta._txop_limit_for("BE") == EdcaConfig().txop_limit["BE"]


def test_unconfigured_acs_keep_the_static_limit():
    sim = _txop_sim(span=(1500, 5000))
    sta = sim.non_ap_stations[0]
    assert sta._txop_limit_for("VI") == EdcaConfig().txop_limit["VI"]
    assert sta._txop_limit_for("BE") == EdcaConfig().txop_limit["BE"]  # TXOP 밖


def test_a_degenerate_range_reproduces_the_static_limit_exactly():
    """폭 0인 범위(lo=hi=설정값)는 **추첨을 하면서도** 실행이 완전히 같다.

    이것이 "추첨이 다른 스트림을 밀지 않는다"의 강한 형태다 (§10.2 결정 7) —
    같은 값을 뽑는데도 결과가 갈리면 난수가 어딘가에서 새고 있다는 뜻이다.
    배선(추첨값이 실제로 limit 자리에 들어간다)도 함께 확인된다.
    """
    static_be = EdcaConfig().txop_limit["BE"]
    off = _fingerprint(SimConfig(sim_time=200_000, seed=3, num_sta=6, num_vo=2,
                                 num_pedca=1))
    on = _fingerprint(SimConfig(
        sim_time=200_000, seed=3, num_sta=6, num_vo=2, num_pedca=1,
        edca=EdcaConfig(txop_limit_random={"BE": (static_be, static_be)}),
    ))
    # 결과(지연·폐기·TXOP 수)는 같고, 난수 스트림은 txop 하나만 더 쓰였다.
    assert on[0] == off[0]
    assert on[2:] == off[2:]
    off_streams = {key for key, _ in off[1]}
    on_streams = {key for key, _ in on[1]}
    assert on_streams - off_streams
    assert all("txop" in key for key in on_streams - off_streams)
    assert dict(off[1]) == {k: v for k, v in on[1] if k in off_streams}, (
        "백오프/트래픽 스트림의 소비가 달라졌다"
    )


def test_randomization_creates_no_stream_when_unconfigured():
    off = _txop_sim(span=None, sim_time=60_000)
    on = _txop_sim(span=(2000, 4000), sim_time=60_000)
    off.run()
    on.run()
    assert not any(k[0] == "txop" for k in off.streams._streams)
    assert any(k[0] == "txop" for k in on.streams._streams)


def test_randomization_runs_with_ba_and_multi_exchange():
    """BA + 다중 교환에서도 예산(A-MPDU 크기·TXNAV)이 추첨값을 본다."""
    cfg = SimConfig(
        sim_time=150_000, num_sta=6, num_vo=6, num_pedca=2, seed=5,
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400,
                              full_buffer_acs=()),
        edca=EdcaConfig(
            block_ack_acs=frozenset({"VO"}),
            msdu_lifetime_us={"VO": 20_000},
            multi_exchange=True,
            ba_buffer_size=64,
            txop_limit_random={"VO": (2000, 6000)},
        ),
    )
    sim = Simulator(cfg)
    sta = sim.non_ap_stations[0]
    draws = _spy_draws(sta)
    res = sim.run()
    assert sum(s.edca_txops + s.pedca_txops for s in res.sta_stats) > 50
    values = [d[1] for d in draws if d is not None]
    assert values and all(2000 <= v <= 6000 for v in values)
    # 추첨 폭이 A-MPDU 크기에 실제로 반영됐다 (고정 limit이면 k 분포가 좁다).
    assert len(set(sta.ampdu_mpdus)) > 1


@pytest.mark.parametrize(
    "bad,pattern",
    [
        ({"PEDCA": (1, 2)}, "AC가 아니다"),
        ({"BE": (0, 100)}, "양수여야"),
        ({"BE": (500, 100)}, "상한이 하한보다"),
        ({"BE": (100,)}, "2-튜플"),
    ],
)
def test_invalid_randomization_range_is_rejected(bad, pattern):
    with pytest.raises(ValueError, match=pattern):
        EdcaConfig(txop_limit_random=bad)


def test_randomization_is_in_the_summary():
    assert _txop_sim(sim_time=2).config_summary()["txop_limit_random"] == [
        {"BE": (1500, 5000)}
    ]
    assert Simulator(SimConfig()).config_summary()["txop_limit_random"] == [{}]


# ======================================================================
# T5 — AP EDCA 오버라이드
# ======================================================================
def _ap_edca_sim(ap_edca, sim_time=2, seed=1) -> Simulator:
    return Simulator(SimConfig(
        sim_time=sim_time, seed=seed,
        bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1, ap_edca=ap_edca)],
    ))


def test_ap_edca_applies_to_the_ap_only():
    """1144r1: STA CW 15/1023, AP CW 15/63."""
    ap_edca = EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63))
    sim = _ap_edca_sim(ap_edca)
    ap = sim.stations[0]
    assert ap.edca_params is ap_edca
    assert ap.edcafs["BE"].cwmax == 63
    # 초기 CW도 이 객체에서 나온다 (생성 시점에 뷰가 갈렸다는 증거).
    assert ap.edcafs["BE"].cw == ap_edca.cwmin["BE"]
    for sta in sim.non_ap_stations:
        assert sta.edca_params is sim.bss[0].edca
        assert sta.edcafs["BE"].cwmax == 1023


def test_ap_edca_default_is_the_shared_object():
    sim = Simulator(SimConfig(sim_time=2, seed=1, num_sta=3, num_vo=1,
                              num_pedca=1))
    for sta in sim.stations:
        assert sta.edca_params is sim.bss[0].edca


def test_bss_scope_action_does_not_reach_the_overridden_ap():
    """스코프 우선순위 규칙 (GUIDE §5d): STA 사본이 있으면 STA가 이긴다."""
    from pedca_sim.agent.types import ParamAction

    ap_edca = EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63))
    sim = _ap_edca_sim(ap_edca)
    sim.apply_params(ParamAction(edca={"aifsn": {"BE": 9}}))
    assert sim.stations[0].edcafs["BE"].aifsn == 3, "BSS 방송이 AP에 닿았다"
    assert all(s.edcafs["BE"].aifsn == 9 for s in sim.non_ap_stations)
    # AP를 바꾸려면 STA 스코프로 준다.
    sim.apply_params(ParamAction(edca={"aifsn": {"BE": 5}}), sta_id=sim.bss[0].ap_id)
    assert sim.stations[0].edcafs["BE"].aifsn == 5
    assert all(s.edcafs["BE"].aifsn == 9 for s in sim.non_ap_stations)


def test_sta_scope_action_on_one_ap_does_not_leak_to_another():
    """같은 EdcaConfig를 두 BSS의 ap_edca로 줘도 STA 액션은 하나에만 간다."""
    from pedca_sim.agent.types import ParamAction

    shared = EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63))
    sim = Simulator(SimConfig(sim_time=2, seed=1, bss=[
        BssConfig(num_sta=3, num_vo=1, num_pedca=0, ap_edca=shared),
        BssConfig(num_sta=3, num_vo=1, num_pedca=0, ap_edca=shared),
    ]))
    aps = [s for s in sim.stations if s.is_ap]
    sim.apply_params(ParamAction(edca={"aifsn": {"BE": 6}}), sta_id=aps[1].id)
    assert aps[1].edcafs["BE"].aifsn == 6
    assert aps[0].edcafs["BE"].aifsn == 3
    assert shared.aifsn["BE"] == 3, "공유 객체가 오염됐다"


def test_ap_edca_is_in_the_summary():
    ap_edca = EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63))
    summary = _ap_edca_sim(ap_edca).config_summary()
    assert summary["ap_edca"] == [True]
    assert summary["ap_edca_params"][0]["cwmax"]["BE"] == 63
    assert Simulator(SimConfig()).config_summary()["ap_edca"] == [False]
    assert Simulator(SimConfig()).config_summary()["ap_edca_params"] == [None]


# ======================================================================
# 설정 검증 — 자리표시자와 A-MPDU는 양립하지 않는다
# ======================================================================
def test_full_buffer_placeholders_are_rejected_in_a_ba_ac():
    with pytest.raises(ValueError, match="겹친다"):
        BssConfig(
            num_sta=2, num_vo=1, num_pedca=0,
            flows=(CbrFlow(ac="BE", period_us=1000, msdu_bytes=300),),
            edca=EdcaConfig(block_ack_acs=frozenset({"BE"}),
                            msdu_lifetime_us={"BE": MSDU_LIFETIME_DEFAULT_US}),
            traffic=TrafficConfig(full_buffer_acs=("BE",),
                                  full_buffer_with_flows=True),
        )


def test_downlink_placeholders_are_rejected_in_a_ba_ac():
    with pytest.raises(ValueError, match="겹친다"):
        BssConfig(
            num_sta=2, num_vo=1, num_pedca=0,
            flows=(CbrFlow(ac="BE", period_us=1000, msdu_bytes=300),),
            edca=EdcaConfig(block_ack_acs=frozenset({"BE"}),
                            msdu_lifetime_us={"BE": MSDU_LIFETIME_DEFAULT_US}),
            traffic=TrafficConfig(downlink_full_buffer_acs=("BE",)),
        )


def test_bad_downlink_ac_is_rejected():
    with pytest.raises(ValueError, match="AC가 아니다"):
        BssConfig(traffic=TrafficConfig(downlink_full_buffer_acs=("PEDCA",)))


@pytest.mark.parametrize("name", ["vo_flows", "downlink_vo_flows"])
def test_new_flow_tuples_are_validated_like_flows(name):
    with pytest.raises(ValueError, match="AC가 아니다"):
        BssConfig(**{name: (CbrFlow.__new__(CbrFlow),)})


# ======================================================================
# 하드 제약 — 기본 설정 지문 불변 (§10.2 결정 10)
# ======================================================================
def _fingerprint(cfg: SimConfig) -> tuple:
    sim = Simulator(cfg)
    res = sim.run()
    per_sta = tuple(
        (
            s.sta_id,
            tuple(sorted((ac, tuple(v)) for ac, v in s.latencies.items())),
            tuple(sorted(s.dropped.items())),
            s.ds_transmitted, s.pedca_txops, s.edca_txops,
            s.rx_decoded, s.rx_corrupted,
        )
        for s in res.sta_stats
    )
    # 난수 **소비량**까지 비교한다 — 결과가 같아도 소비가 다르면 후속 실행이 갈린다.
    streams = tuple(
        (str(key), rng.getstate()) for key, rng in sorted(
            sim.streams._streams.items(), key=lambda kv: str(kv[0])
        )
    )
    return per_sta, streams, res.total_transmissions, res.medium_collisions


def _default(**kw) -> SimConfig:
    return SimConfig(sim_time=300_000, seed=3, **kw)


def test_explicit_defaults_change_nothing():
    """새 손잡이를 **기본값 그대로 명시**해도 실행이 완전히 같다."""
    plain = _fingerprint(_default())
    explicit = _fingerprint(_default(
        traffic=TrafficConfig(
            full_buffer_on_vo_stas=True,
            full_buffer_with_flows=False,
            downlink_full_buffer_acs=(),
        ),
        edca=EdcaConfig(txop_limit_random={}),
    ))
    assert plain == explicit


def test_explicit_defaults_change_nothing_on_the_bss_path():
    plain = _fingerprint(SimConfig(sim_time=300_000, seed=3, bss=[
        BssConfig(num_sta=10, num_vo=4, num_pedca=2),
    ]))
    explicit = _fingerprint(SimConfig(sim_time=300_000, seed=3, bss=[
        BssConfig(num_sta=10, num_vo=4, num_pedca=2,
                  vo_flows=(), downlink_vo_flows=(), ap_edca=None),
    ]))
    assert plain == explicit


def test_paper_compat_fingerprint_is_unaffected_by_the_new_knobs():
    plain = _fingerprint(_default(pedca=paper_compat_pedca()))
    explicit = _fingerprint(SimConfig(
        sim_time=300_000, seed=3, pedca=paper_compat_pedca(),
        traffic=TrafficConfig(full_buffer_on_vo_stas=True),
        edca=EdcaConfig(txop_limit_random={}),
    ))
    assert plain == explicit


def test_the_ap_consumes_no_randomness_without_downlink():
    """다운링크를 켜지 않으면 AP는 트래픽 스트림을 **만들지도** 않는다."""
    sim = Simulator(_default())
    sim.run()
    ap_id = sim.bss[0].ap_id
    assert ("traffic", (ap_id,)) not in sim.streams._streams
    assert not any(k[0] == "traffic_dl" for k in sim.streams._streams)


def test_existing_flow_config_is_untouched_by_full_buffer_defaults():
    """기존 flows 설정(0932 계열)의 지문이 그대로다 — full_buffer_with_flows=False."""
    def cfg() -> SimConfig:
        return SimConfig(sim_time=200_000, seed=2, bss=[BssConfig(
            num_sta=6, num_vo=3, num_pedca=2,
            flows=(CbrFlow(ac="VO", period_us=2_000, msdu_bytes=400, dither=True),),
            traffic=TrafficConfig(full_buffer_acs=()),
        )])

    a = _fingerprint(cfg())
    b = _fingerprint(cfg())
    assert a == b
    # full_buffer_acs가 비어 있으므로 스위치를 켜도 달라질 것이 없다.
    on = SimConfig(sim_time=200_000, seed=2, bss=[BssConfig(
        num_sta=6, num_vo=3, num_pedca=2,
        flows=(CbrFlow(ac="VO", period_us=2_000, msdu_bytes=400, dither=True),),
        traffic=TrafficConfig(full_buffer_acs=(), full_buffer_with_flows=True),
    )])
    assert _fingerprint(on) == a


# ======================================================================
# 적대적 검토 (2026-09-21) — 경로 전수, 경계값, 조용히 무효가 되는 설정
#
# 위 절들이 "의도한 것이 된다"를 고정한다면, 이 절은 **의도하지 않은 조합에서
# 무엇이 일어나는가**를 고정한다. 셋으로 나뉜다.
#
#   (1) 전수: T2의 (flows? x vo_flows? x full_buffer_with_flows) x 역할 8x2 표.
#   (2) 경계: 프레임 하나도 안 들어가는 추첨 범위, 정수가 아닌 경계, 잘못된 타입.
#   (3) **조용한 무효**: 설정은 받아들여지는데 효과가 0인 조합. 이게 가장 위험하다 —
#       실험을 돌리고 결과를 해석한 뒤에야 드러난다.
# ======================================================================
_BE_CBR = CbrFlow(ac="BE", period_us=5_000, msdu_bytes=1000, dither=True)


def _enqueue_census(sim) -> dict[int, dict[str, int]]:
    """실행 동안 STA별·AC별 enqueue 횟수. 큐에서 빠져나간 것까지 센다."""
    counts: dict[int, dict[str, int]] = {}

    def wrap(sta, ac, edcaf):
        original = edcaf.enqueue

        def hooked(frame):
            counts.setdefault(sta.id, {})[ac] = (
                counts.setdefault(sta.id, {}).get(ac, 0) + 1
            )
            return original(frame)

        edcaf.enqueue = hooked

    for sta in sim.stations:
        for ac, edcaf in sta.edcafs.items():
            wrap(sta, ac, edcaf)
    sim.run()
    return counts


def _matrix_sim(has_flows, has_vo_flows, with_flows, on_vo=True, sim_time=50_000):
    return Simulator(SimConfig(
        sim_time=sim_time, seed=11,
        bss=[BssConfig(
            num_sta=4, num_vo=2, num_pedca=0,
            pedca=__import__("pedca_sim").config.PedcaConfig(enabled=False),
            flows=(_BE_CBR,) if has_flows else (),
            vo_flows=(VO_FLOW,) if has_vo_flows else (),
            traffic=TrafficConfig(full_buffer_acs=("BE",),
                                  full_buffer_with_flows=with_flows,
                                  full_buffer_on_vo_stas=on_vo),
        )],
    ))


# ---- (1) T2 경로 전수 ---------------------------------------------------
@pytest.mark.parametrize(
    "has_flows,has_vo_flows,with_flows,vo_acs,non_vo_acs",
    [
        # flows 없음 + vo_flows 없음 = legacy 경로. VO STA는 CBR AC_VO를 받고,
        # full buffer는 `full_buffer_with_flows`와 **무관하다**(플로우가 없으니까).
        (False, False, False, {"VO", "BE"}, {"BE"}),
        (False, False, True,  {"VO", "BE"}, {"BE"}),
        # vo_flows만 = 플로우 경로. 비-VO STA는 "플로우 0개"라서 **아무것도 없다** —
        # legacy AC_VO로 되돌아가지 않는 것이 요점이고(BssConfig.vo_flows 독스트링),
        # 배경 BE를 원하면 full_buffer_with_flows를 켜야 한다.
        (False, True,  False, {"VO"},       set()),
        (False, True,  True,  {"VO", "BE"}, {"BE"}),
        # flows만 = 전원 BE 플로우. VO STA도 AC_VO를 **받지 않는다**(vo_flows가 없다).
        (True,  False, False, {"BE"},       {"BE"}),
        (True,  False, True,  {"BE"},       {"BE"}),
        # 둘 다 = 1144r1의 형태.
        (True,  True,  False, {"VO", "BE"}, {"BE"}),
        (True,  True,  True,  {"VO", "BE"}, {"BE"}),
    ],
)
def test_role_path_matrix_is_pinned(
    has_flows, has_vo_flows, with_flows, vo_acs, non_vo_acs
):
    """(flows? x vo_flows? x full_buffer_with_flows) x 역할의 8x2 표를 고정한다.

    이 표가 T2의 계약 전부다. 한 칸이라도 바뀌면 여기서 걸린다.
    """
    sim = _matrix_sim(has_flows, has_vo_flows, with_flows)
    counts = _enqueue_census(sim)
    for sta in sim.non_ap_stations:
        got = {ac for ac, n in counts.get(sta.id, {}).items() if n}
        want = vo_acs if sta.vo_enabled else non_vo_acs
        assert got == want, (
            f"STA{sta.id} vo={sta.vo_enabled}: {got} != {want} "
            f"(flows={has_flows} vo_flows={has_vo_flows} with_flows={with_flows})"
        )


def test_a_non_vo_sta_is_silent_when_only_vo_flows_are_set():
    """**함정 고정**: `vo_flows`만 준 BSS의 비-VO STA는 트래픽이 0이다.

    설정은 통과하고 실행도 되지만 그 STA는 한 프레임도 보내지 않는다 —
    1144r1 설정을 옮길 때 `full_buffer_with_flows=True`를 빠뜨리면 배경 부하가
    통째로 사라지고, 그 실행은 "16 STA"가 아니라 사실상 "4 STA"다.
    `config_summary`의 `full_buffer_with_flows`가 그 사실을 싣는 유일한 흔적이다.
    """
    sim = _matrix_sim(False, True, False)
    res = sim.run()
    silent = [s for s in res.sta_stats if not s.is_ap and not s.vo_enabled]
    assert silent
    for s in silent:
        assert all(s.success_count(ac) == 0 for ac in AC_LIST)
        assert sum(s.dropped.values()) == 0
        assert s.edca_txops == 0 and s.pedca_txops == 0
    assert sim.config_summary()["full_buffer_with_flows"] == [False]


# ---- (2) T3 다운링크: 측정이 어디로 가는가, 집성이 성립하는가 -----------
def _dl_flow_sim(num_vo, msdu, ba, period=(10_000, 22_000), sim_time=300_000,
                 seed=5, num_sta=4):
    from pedca_sim.config import PedcaConfig

    kw = {}
    if ba:
        kw = dict(block_ack_acs={"VO"},
                  msdu_lifetime_us={"VO": MSDU_LIFETIME_DEFAULT_US})
    return Simulator(SimConfig(
        sim_time=sim_time, seed=seed,
        bss=[BssConfig(
            num_sta=num_sta, num_vo=num_vo, num_pedca=0,
            pedca=PedcaConfig(enabled=False),
            ap_edca=EdcaConfig(**kw),
            downlink_vo_flows=(UniformPeriodFlow(
                ac="VO", period_min_us=period[0], period_max_us=period[1],
                msdu_bytes=msdu),),
            traffic=TrafficConfig(full_buffer_acs=()),
        )],
    ))


def test_downlink_latency_lands_on_the_ap_and_run_result_does_not_see_it():
    """**KPI 경계 고정**: 다운링크 지연은 AP의 `StaStats`에만 있다.

    `RunResult._select`는 `vo_only=True`로 `s.vo_enabled`를 걸고, AP는 언제나
    `vo_enabled=False`다 (`Simulator._build_stations`는 AP에 그 인자를 주지 않는다).
    따라서 `latencies()`/`mean_latency()`/`latency_percentiles()`/`fairness()`는
    **업링크만** 센다. §10.2 결정 9의 KPI(VO 최악 STA p95)가 업링크이므로 그 자체는
    맞지만, 다운링크를 켠 실행에서 `mean_latency("VO")`를 그대로 읽으면 AP 몫이
    **조용히 빠진 채** 숫자가 나온다 — 다운링크 KPI는 `sta_stats`를 직접 봐야 한다.
    """
    sim = _dl_flow_sim(num_vo=2, msdu=160, ba=False)
    res = sim.run()
    ap = next(s for s in res.sta_stats if s.is_ap)
    assert ap.vo_enabled is False
    assert ap.success_count("VO") > 0, "AP가 다운링크를 하나도 못 보냈다"
    # 집계 헬퍼는 AP를 빼고 센다.
    assert len(res.latencies("VO")) == sum(
        s.success_count("VO") for s in res.sta_stats if not s.is_ap
    )
    assert ap.latencies["VO"] and not (
        set(ap.latencies["VO"]) & set(res.latencies("VO"))
        and len(res.latencies("VO")) == 0
    )


def test_downlink_flow_bursts_aggregate_despite_alternating_destinations():
    """다운링크 **플로우**는 같은 틱 버스트라 same-RA prefix가 통째로 묶인다.

    `_downlink_step` 독스트링의 "RA가 번갈아 섞이면 k=1"은 **full buffer 쪽**
    이야기다. 플로우 쪽은 16,000 B = 1,500x10 + 1,000 이 한 틱에 같은 RA로
    들어오므로 k가 버스트 크기(11)의 배수가 되고, 목적지가 둘이어도 1로
    떨어지지 않는다. 두 절반이 정반대로 동작하므로 둘 다 고정한다.
    """
    sim = _dl_flow_sim(num_vo=2, msdu=16_000, ba=True)
    sim.run()
    ap = sim.stations[0]
    assert ap.is_ap
    assert ap.ampdu_mpdus, "A-MPDU 교환이 없다"
    assert 1 not in ap.ampdu_mpdus
    assert all(k % 11 == 0 for k in ap.ampdu_mpdus), sorted(set(ap.ampdu_mpdus))


def test_downlink_full_buffer_with_ba_on_vo_aggregates_nothing():
    """다운링크 **full buffer** + BA on VO = 전부 k=1. 집성 이득이 0이다.

    자리표시자는 목적지마다 1개뿐이라 큐가 RA 교차이고, §9.7.3의 same-RA prefix
    규칙에서 prefix 길이가 항상 1이다 (`_downlink_step` 독스트링). BA를 켠 값이
    없다는 뜻이므로, 다운링크 부하를 집성까지 보려면 플로우를 써야 한다.
    (비-VO AC는 `_check_placeholders_are_not_aggregated`가 설정 시점에 막고,
    AC_VO만 190 B 템플릿으로 통과하므로 이 조합이 유일하게 도달 가능하다.)
    """
    from pedca_sim.config import PedcaConfig

    sim = Simulator(SimConfig(
        sim_time=200_000, seed=5,
        bss=[BssConfig(
            num_sta=4, num_vo=4, num_pedca=0, pedca=PedcaConfig(enabled=False),
            ap_edca=EdcaConfig(block_ack_acs={"VO"},
                               msdu_lifetime_us={"VO": MSDU_LIFETIME_DEFAULT_US}),
            traffic=TrafficConfig(full_buffer_acs=(),
                                  downlink_full_buffer_acs=("VO",)),
        )],
    ))
    sim.run()
    ap = sim.stations[0]
    assert ap.ampdu_mpdus
    assert set(ap.ampdu_mpdus) == {1}


def test_downlink_arrivals_do_not_shift_when_the_bss_changes():
    """목적지별 CRN: STA 수·VO 수·업링크 플로우 유무가 도착을 밀지 않는다.

    `streams.traffic_dl(목적지)`가 목적지로 키를 잡는다는 §10.3 T3의 요점.
    AP 하나로 키를 잡았다면 아래 셋 모두에서 갈라진다.
    """
    from pedca_sim.config import PedcaConfig

    dl = UniformPeriodFlow(ac="VO", period_min_us=5_000, period_max_us=8_000,
                           msdu_bytes=300)
    ul = UniformPeriodFlow(ac="VO", period_min_us=9_000, period_max_us=11_000,
                           msdu_bytes=200)

    def arrivals(num_sta, num_vo, with_uplink):
        sim = Simulator(SimConfig(
            sim_time=150_000, seed=9,
            bss=[BssConfig(
                num_sta=num_sta, num_vo=num_vo, num_pedca=0,
                pedca=PedcaConfig(enabled=False),
                downlink_vo_flows=(dl,), vo_flows=(ul,) if with_uplink else (),
                traffic=TrafficConfig(full_buffer_acs=()),
            )],
        ))
        ap = sim.stations[0]
        seen: dict[int, list] = {}
        original = ap.edcafs["VO"].enqueue

        def hooked(frame):
            seen.setdefault(frame.rx, []).append(
                (frame.enqueue_time, frame.payload_bytes)
            )
            return original(frame)

        ap.edcafs["VO"].enqueue = hooked
        sim.run()
        return seen

    base = arrivals(4, 2, False)
    assert sorted(base) == [1, 2] and all(base[d] for d in base)
    for other in (arrivals(12, 2, False), arrivals(8, 4, False),
                  arrivals(4, 2, True)):
        for dest in base:
            assert other[dest] == base[dest], f"목적지 {dest}의 도착이 밀렸다"


def test_downlink_destinations_stay_inside_their_own_bss():
    """다중 BSS에서 각 AP는 **자기 BSS의** STA에게만 보낸다 (id는 100 간격)."""
    from pedca_sim.config import BSS_ID_STRIDE, PedcaConfig

    dl = UniformPeriodFlow(ac="VO", period_min_us=5_000, period_max_us=8_000,
                           msdu_bytes=300)
    sim = Simulator(SimConfig(
        sim_time=120_000, seed=4,
        bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=0,
                       pedca=PedcaConfig(enabled=False), downlink_vo_flows=(dl,),
                       traffic=TrafficConfig(full_buffer_acs=(),
                                             downlink_full_buffer_acs=("BE",))),
             BssConfig(num_sta=3, num_vo=1, num_pedca=0,
                       pedca=PedcaConfig(enabled=False), downlink_vo_flows=(dl,),
                       traffic=TrafficConfig(full_buffer_acs=(),
                                             downlink_full_buffer_acs=("BE",)))],
    ))
    seen: dict[tuple[int, str], set] = {}
    for sta in (s for s in sim.stations if s.is_ap):
        for ac, edcaf in sta.edcafs.items():
            original = edcaf.enqueue

            def hooked(frame, _o=original, _k=(sta.id, ac)):
                seen.setdefault(_k, set()).add(frame.rx)
                return _o(frame)

            edcaf.enqueue = hooked
    sim.run()
    assert seen[(0, "VO")] == {1, 2}
    assert seen[(0, "BE")] == {1, 2, 3, 4}
    b1 = BSS_ID_STRIDE
    assert seen[(b1, "VO")] == {b1 + 1}
    assert seen[(b1, "BE")] == {b1 + 1, b1 + 2, b1 + 3}


def test_ap_edca_cw_restores_the_downlink_share_under_load():
    """T3+T5 배선 통합: AP CW 15/63이 없으면 다운링크가 굶는다.

    16 STA 포화 BE에서 AP를 STA와 같은 CWmax 1023으로 두면, 실패 뒤 CW가
    1023까지 벌어지고 그 사이 매체가 2.5 ms TXOP으로 계속 차 있어 AP의 몫이
    전체 BE 성공의 ~1 %로 내려간다. 1144r1이 AP에 CW 15/63을 규정한 이유가
    이것이고(§10.2 결정 8), `ap_edca`를 주면 몫이 ~17 %로 돌아온다.
    **두 기능은 같이 켜야 한다** — 따로 켜면 "양방향 full buffer"가 이름만 남는다.

    **위 수치(~1 % → ~17 %)는 옛 타이밍의 것이라 재현 프리셋(`apply_paper_timing`)으로 고정한다.**
    표준 타이밍(2026-11-23, 결정 126, 127, 132)에서는 굶주림이 사라진다 — 같은 seed 6에서 AP 몫이
    ap_edca 없이 11.8 %, 있으면 9.8 %(seed 7: 12.8 % → 9.6 %; CW 15/63이 오히려 몫을 줄인다). RTS 충돌
    뒤 당사자가 제3자보다 먼저 재경쟁하는 표준 순서(CTSTimeout 끝 + AIFS = 79 µs < EIFS 94 µs)가
    CW 1023의 AP에도 회복 기회를 주는 것으로 보인다. DESIGN-traffic §10.2 결정 8의 근거 수치는 표준 타이밍으로 다시 잴 항목이다.
    """
    from pedca_sim.config import PedcaConfig, apply_paper_timing

    def share(ap_edca):
        res = Simulator(apply_paper_timing(SimConfig(
            sim_time=300_000, seed=6,
            bss=[BssConfig(
                num_sta=16, num_vo=4, num_pedca=0,
                pedca=PedcaConfig(enabled=False), ap_edca=ap_edca,
                vo_flows=(VO_FLOW,),
                traffic=TrafficConfig(full_buffer_acs=("BE",),
                                      full_buffer_with_flows=True,
                                      full_buffer_on_vo_stas=False,
                                      downlink_full_buffer_acs=("BE",)),
            )],
        ))).run()
        ap = next(s for s in res.sta_stats if s.is_ap)
        total = sum(s.success_count("BE") for s in res.sta_stats)
        return ap.success_count("BE") / total

    starved = share(None)
    fair = share(EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63)))
    assert starved < 0.05, starved
    assert fair > 0.10, fair
    assert fair > starved * 5


# ---- (3) T4 경계와 조용한 무효 ------------------------------------------
def test_every_txop_stays_inside_its_drawn_limit():
    """추첨값이 **NAV의 상한**으로 지켜진다 — RTS airtime + Duration <= 추첨값.

    `_txop_limit_for`가 세 읽기 지점에 같은 값을 주는지를 실행 전체에서 본다
    (단일 TXOP을 보는 위 테스트의 긴 판본). 길이 계산이 심볼 단위로 내림되므로
    여유는 0 이상 SIFS 미만이어야 한다 — 음수면 NAV가 TXOP을 넘겼다는 뜻이다.
    """
    from pedca_sim.config import PedcaConfig

    span = (1500, 5000)
    cfg = SimConfig(
        sim_time=300_000, seed=3,
        bss=[BssConfig(num_sta=3, num_vo=0, num_pedca=0,
                       pedca=PedcaConfig(enabled=False),
                       edca=EdcaConfig(txop_limit_random={"BE": span}),
                       traffic=TrafficConfig(full_buffer_acs=("BE",)))],
    )
    sim = Simulator(cfg)
    t = cfg.timing
    slack: list[int] = []
    for sta in sim.non_ap_stations:
        state: dict = {}
        draw, emit = sta._draw_txop_limit, sta._emit

        def hooked_draw(ac, _d=draw, _s=state):
            _s["limit"] = (_d(ac) or (None, None))[1]
            return (ac, _s["limit"]) if _s["limit"] is not None else None

        def hooked_emit(frame, channel, _e=emit, _s=state):
            if frame.kind is FrameKind.RTS and _s.get("limit") is not None:
                slack.append(_s["limit"] - (t.rts_time + frame.duration))
            return _e(frame, channel)

        sta._draw_txop_limit = hooked_draw
        sta._emit = hooked_emit
    sim.run()
    assert len(slack) >= 30, f"표본이 너무 적다 ({len(slack)})"
    assert min(slack) >= 0, f"NAV가 추첨 limit을 넘겼다 (최악 {min(slack)} us)"
    assert max(slack) < t.sifs_time + 1, max(slack)


def test_draws_come_from_the_dedicated_txop_stream_verbatim():
    """§10.2 결정 7의 직접 증명: 추첨열 = `streams.txop(sta_id)`의 randint 열.

    스트림 이름이나 키가 바뀌면(예: `mac`으로 뽑거나 AC를 키에 넣으면) 여기서
    걸린다. 지문 비교로는 "달라졌다"만 알 수 있고 **어디서** 뽑았는지는 못 본다.
    """
    from pedca_sim.config import PedcaConfig
    from pedca_sim.rng import derive_seed

    span = (1500, 5000)
    cfg = SimConfig(
        sim_time=200_000, seed=3,
        bss=[BssConfig(num_sta=4, num_vo=0, num_pedca=0,
                       pedca=PedcaConfig(enabled=False),
                       edca=EdcaConfig(txop_limit_random={"BE": span}),
                       traffic=TrafficConfig(full_buffer_acs=("BE",)))],
    )
    sim = Simulator(cfg)
    sta = sim.non_ap_stations[0]
    drawn = _spy_draws(sta)
    sim.run()
    values = [d[1] for d in drawn]
    assert len(values) >= 10
    reference = random.Random(derive_seed(sim.streams.master, "txop", sta.id))
    assert values == [reference.randint(*span) for _ in values]


def test_a_range_too_small_for_one_frame_falls_back_to_the_minimum_ppdu():
    """프레임 하나도 안 들어가는 추첨값의 경계 동작.

    검증은 `lo > 0`만 본다. 그런데 RTS+CTS+ACK+3xSIFS+프리앰블 = 약 185 us라,
    그보다 작은 limit은 예산이 음수가 되고 `bytes_for_duration`이 0을 준다.
    `_build_data_frame`의 `max(payload, 1)`이 1 B 최소 PPDU로 받는다 —
    **죽지 않고, 음수 길이도 안 나오지만, 그 TXOP은 추첨값을 넘긴다.**
    이건 고정 `txop_limit`에 같은 값을 준 것과 **완전히 같은 동작**이므로
    새로 생긴 구멍이 아니다. 그 동치성까지 고정한다.
    """
    from pedca_sim.config import PedcaConfig

    def nav_totals(edca_kw):
        cfg = SimConfig(
            sim_time=50_000, seed=3,
            bss=[BssConfig(num_sta=3, num_vo=0, num_pedca=0,
                           pedca=PedcaConfig(enabled=False),
                           edca=EdcaConfig(**edca_kw),
                           traffic=TrafficConfig(full_buffer_acs=("BE",)))],
        )
        sim = Simulator(cfg)
        out: list[int] = []
        sta = sim.non_ap_stations[0]
        emit = sta._emit

        def hooked(frame, channel, _e=emit):
            if frame.kind is FrameKind.RTS:
                out.append(cfg.timing.rts_time + frame.duration)
            return _e(frame, channel)

        sta._emit = hooked
        sim.run()
        return out

    randomized = nav_totals({"txop_limit_random": {"BE": (100, 100)}})
    static = nav_totals({"txop_limit": dict(EdcaConfig().txop_limit, BE=100)})
    assert randomized and randomized == static
    # 1 B PPDU 하나가 들어간 TXOP이므로 100 us를 넘는다 — 그것이 기존 동작이다.
    assert min(randomized) > 100


@pytest.mark.parametrize(
    "bad,pattern",
    [
        ({"BE": (1500.5, 5000)}, "정수"),
        ({"BE": (1500, 5000.0)}, "정수"),
        ({"BE": ("1500", "5000")}, "정수"),
        ({"BE": (True, 5000)}, "정수"),
    ],
)
def test_non_integer_randomization_bounds_are_rejected_at_config_time(bad, pattern):
    """float/str 경계는 **설정 시점에** 거부한다.

    안 그러면 `random.randint`이 첫 TXOP에서 `TypeError: 'float' object cannot be
    interpreted as an integer`로 죽는다 — AC도 BSS도 말하지 않는 예외가 긴 실행의
    중간에 터진다. str은 `lo <= 0` 비교에서 역시 맨 TypeError였다.
    """
    with pytest.raises(ValueError, match=pattern):
        EdcaConfig(txop_limit_random=bad)


def test_an_agent_cannot_change_a_randomized_acs_txop_limit():
    """무작위화된 AC에서는 `ParamAction(txop_limit=...)`이 **영구히 무효**다.

    TXOP 중에는 추첨값이 이기고(`_txop_limit_for`), TXOP이 끝나면 설정값이 보이지만
    다음 TXOP이 다시 추첨하므로 에이전트의 값은 한 번도 쓰이지 않는다. 오류도
    경고도 없다 — RL 배선에서 이 AC의 `txop_limit` 액션은 no-op이라는 뜻이고,
    `agent/env.py`의 관측은 `txop_limit`만 싣고 추첨 범위는 싣지 않는다.
    """
    from pedca_sim.agent.types import ParamAction
    from pedca_sim.config import PedcaConfig

    sim = Simulator(SimConfig(
        sim_time=1, seed=3,
        bss=[BssConfig(num_sta=3, num_vo=0, num_pedca=0,
                       pedca=PedcaConfig(enabled=False),
                       edca=EdcaConfig(txop_limit_random={"BE": (1500, 5000)}),
                       traffic=TrafficConfig(full_buffer_acs=("BE",)))],
    ))
    sta = sim.non_ap_stations[-1]
    sta.edcafs["BE"].enqueue(sim.traffic._make_frame(sta, "BE", 0))
    sta._start_txop(0, "BE", sim.channel, via_pedca=False)
    drawn = sta._txop_limit_drawn
    assert drawn is not None
    length_before = sta.txop.data_length

    sim.apply_params(ParamAction(edca={"txop_limit": {"BE": 992}}), sta_id=sta.id)
    assert sta.edca_params.txop_limit["BE"] == 992
    assert sta._txop_limit_for("BE") == drawn[1], "TXOP 중에 액션이 이겼다"
    assert sta.txop.data_length == length_before

    sta._complete_txop(10, success=False)
    assert sta._txop_limit_for("BE") == 992          # TXOP 밖에서는 보인다
    # 그러나 다음 TXOP은 다시 추첨한다 — 992는 영원히 쓰이지 않는다.
    sta.edcafs["BE"].enqueue(sim.traffic._make_frame(sta, "BE", 11))
    sta._start_txop(11, "BE", sim.channel, via_pedca=False)
    assert sta._txop_limit_drawn is not None
    assert 1500 <= sta._txop_limit_drawn[1] <= 5000
    assert sta._txop_limit_for("BE") != 992


def _flow_only_bss(**edca_kw) -> SimConfig:
    """크기 있는 BE 플로우만 있는 BSS (full buffer 없음, BA 없음)."""
    from pedca_sim.config import PedcaConfig

    return SimConfig(
        sim_time=250_000, seed=3,
        bss=[BssConfig(
            num_sta=4, num_vo=2, num_pedca=1, pedca=PedcaConfig(),
            flows=(CbrFlow(ac="BE", period_us=2000, msdu_bytes=1200, dither=True),),
            edca=EdcaConfig(**edca_kw),
            traffic=TrafficConfig(full_buffer_acs=()),
        )],
    )


@pytest.mark.parametrize(
    "kw",
    [
        # (a) 크기 있는 플로우 + BA 없음 — 갈래 ②라 limit을 안 본다.
        dict(flows=True, full_buffer_acs=(), with_flows=False, ba=()),
        # (b) 플로우 경로인데 full_buffer_with_flows가 꺼져 있다 — full buffer가
        #     아무에게도 안 얹히므로 갈래 ④도 성립하지 않는다.
        dict(flows=True, full_buffer_acs=("BE",), with_flows=False, ba=()),
        # (c) legacy 경로인데 그 AC가 full_buffer_acs에 없다.
        dict(flows=False, full_buffer_acs=("BK",), with_flows=False, ba=()),
    ],
)
def test_randomization_without_an_effective_sink_is_rejected(kw):
    """TXOP limit을 **읽지 않는** AC에 무작위화를 걸면 설정 시점에 거부한다.

    조용히 무효가 되는 설정이 가장 위험하다 — 실험을 다 돌리고 KPI를 해석한 뒤에야
    "burstiness가 없었다"가 드러난다. `_check_txop_randomization_has_a_sink` 참조.
    """
    from pedca_sim.config import PedcaConfig

    with pytest.raises(ValueError, match="TXOP limit을 .*읽지 않는다"):
        BssConfig(
            num_sta=4, num_vo=2, num_pedca=0, pedca=PedcaConfig(enabled=False),
            flows=(CbrFlow(ac="BE", period_us=2000, msdu_bytes=1200),)
            if kw["flows"] else (),
            edca=EdcaConfig(txop_limit_random={"BE": (1500, 5000)},
                            block_ack_acs=kw["ba"]),
            traffic=TrafficConfig(full_buffer_acs=kw["full_buffer_acs"],
                                  full_buffer_with_flows=kw["with_flows"]),
        )


def test_randomization_on_the_ap_needs_a_downlink_sink():
    """`ap_edca`의 무작위화는 **AP의** 싱크로 판정한다 (다운링크 full buffer / BA)."""
    from pedca_sim.config import PedcaConfig

    common = dict(num_sta=4, num_vo=2, num_pedca=0,
                  pedca=PedcaConfig(enabled=False))
    randomized = EdcaConfig(txop_limit_random={"BE": (1500, 5000)})
    # 업링크 full buffer는 AP의 싱크가 아니다 — AP는 업링크를 하지 않는다.
    with pytest.raises(ValueError, match="ap_edca.txop_limit_random"):
        BssConfig(**common, ap_edca=randomized,
                  traffic=TrafficConfig(full_buffer_acs=("BE",)))
    # 다운링크 full buffer를 주면 통과한다.
    BssConfig(**common, ap_edca=EdcaConfig(txop_limit_random={"BE": (1500, 5000)}),
              traffic=TrafficConfig(full_buffer_acs=("BE",),
                                    downlink_full_buffer_acs=("BE",)))


def test_randomization_would_be_inert_for_sized_flow_traffic_without_ba():
    """거부 규칙이 무엇을 막는지 **측정으로** 남긴다.

    위 `test_randomization_without_an_effective_sink_is_rejected`가 막는 조합을
    검증만 우회해서(생성 뒤에 dict를 채운다 — `BssConfig.__post_init__`은 이미
    지났다) 실제로 돌려 보면, `txop_limit_random`은 `txop` 스트림을 만들고 난수를
    소비할 뿐 per-STA 결과와 총 전송 수를 **한 톨도** 바꾸지 않는다.
    `_txop_duration` 갈래 ②(플로우 MSDU가 head)와 `_build_data_frame`의
    `payload_bytes is not None` 분기가 둘 다 TXOP limit을 보지 않기 때문이다.
    이 측정이 사라지면 거부 규칙의 근거도 사라진다.
    """
    def run(randomize: bool):
        cfg = _flow_only_bss()
        if randomize:
            # 검증 우회는 **여기서만** 한다 (위 테스트가 정상 경로를 고정한다).
            for bss in cfg.bss:
                bss.edca.txop_limit_random = {"BE": (1500, 5000)}
        sim = Simulator(cfg)
        res = sim.run()
        per = tuple(
            (s.sta_id, tuple(sorted((a, tuple(v)) for a, v in s.latencies.items())),
             s.edca_txops, s.pedca_txops)
            for s in res.sta_stats
        )
        return per, res.total_transmissions, {str(k) for k in sim.streams._streams}

    off = run(False)
    on = run(True)
    assert on[0] == off[0] and on[1] == off[1]
    # 유일한 차이는 txop 스트림이 생겼다는 것뿐이다.
    assert on[2] - off[2], "추첨이 아예 일어나지 않았다 — 우회가 안 먹혔다"
    assert all("txop" in key for key in on[2] - off[2])
    assert not off[2] - on[2]


@pytest.mark.parametrize("name", ["aifsn", "cwmin", "cwmax"])
def test_a_partial_ac_table_is_rejected_at_config_time(name):
    """AC별 테이블을 일부만 주면 설정 시점에 거부한다.

    `STA.__init__`이 `e.aifsn[ac]`로 네 AC를 모두 읽으므로, 부분 dict는
    `Simulator.__init__` 안에서 `KeyError: 'VO'`가 된다 — 어느 설정의 어느 필드인지
    말하지 않는다. `ap_edca=EdcaConfig(cwmax={"BE": 63})`처럼 한 AC만 바꾸려다
    나머지를 지우는 실수가 자연스럽기 때문에(GUIDE 5c절의 경고) 여기서 잡는다.
    """
    with pytest.raises(ValueError, match="전부 담아야"):
        EdcaConfig(**{name: {"BE": 3}})
    # 권장 형태는 통과한다.
    EdcaConfig(**{name: dict(getattr(EdcaConfig(), name), BE=3)})
    # txop_limit은 예외다 — `.get(ac)`로 읽히고 AC_VO는 아예 안 읽는다.
    EdcaConfig(txop_limit={"BE": 2528})


# ---- (4) T5 경계 --------------------------------------------------------
@pytest.mark.parametrize("mode", ["high", "low"])
def test_ap_edca_receives_the_agile_aifsn_like_before_t5(mode):
    """AGILE의 AIFSN 인플레이션은 `ap_edca`를 줘도 AP에 닿는다.

    T5 이전에는 AP가 `bss.edca`를 그대로 봤으므로 AGILE 값을 함께 받았다. CW만
    바꾸려고 `ap_edca`를 주는 것이(§10.2 결정 8) AP의 AIFSN을 OFF 값에 묶어 버리면
    그건 오버라이드의 부작용이지 설정자의 의도가 아니다 — `BssConfig.apply_agile_mode`
    가 `ap_edca.aifsn`에도 같은 갱신을 민다. 런타임 경로
    (`Simulator.apply_agile_mode`)는 `sta.edca_params.aifsn`을 읽으므로 자동으로 따라온다.

    `config_summary()["ap_edca_params"]["aifsn"]`이 그 결과를 실행 기록에 남긴다.
    """
    from pedca_sim.config import AgileMode, PedcaConfig

    def aifsn(ap_edca):
        sim = Simulator(SimConfig(
            sim_time=2, seed=1, strict_standard=False,
            bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1,
                           agile_mode=AgileMode(mode), pedca=PedcaConfig(),
                           ap_edca=ap_edca)],
        ))
        ap, sta = sim.stations[0], sim.stations[1]
        return ({ac: ap.edcafs[ac].aifsn for ac in ("VO", "BE")},
                {ac: sta.edcafs[ac].aifsn for ac in ("VO", "BE")},
                sim.config_summary()["ap_edca_params"][0])

    shared_ap, shared_sta, _ = aifsn(None)
    assert shared_ap == shared_sta, "ap_edca 없으면 AP도 AGILE 값을 받는다"
    expected = {"VO": 4, "BE": 5} if mode == "high" else {"VO": 2, "BE": 5}
    assert shared_sta == expected

    own_ap, own_sta, params = aifsn(EdcaConfig())
    assert own_sta == expected
    assert own_ap == expected, "ap_edca를 줬더니 AP가 AGILE 값을 못 받았다"
    # CW는 여전히 ap_edca의 것이고, 요약이 aifsn까지 싣는다.
    assert params["aifsn"] == dict(EdcaConfig().aifsn, **expected)
    assert params["cwmax"] == EdcaConfig().cwmax


def test_ap_edca_runtime_agile_switch_also_reaches_the_ap():
    """런타임 `Simulator.apply_agile_mode`도 `ap_edca`를 함께 민다."""
    from pedca_sim.config import AgileMode, PedcaConfig

    sim = Simulator(SimConfig(
        sim_time=2, seed=1, strict_standard=False,
        bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1, pedca=PedcaConfig(),
                       ap_edca=EdcaConfig(cwmax=dict(EdcaConfig().cwmax, BE=63)))],
    ))
    ap = sim.stations[0]
    assert ap.edcafs["BE"].aifsn == 3
    sim.apply_agile_mode(AgileMode.HIGH)
    assert ap.edcafs["BE"].aifsn == 5 and ap.edcafs["VO"].aifsn == 4
    assert ap.edcafs["BE"].cwmax == 63, "CW 오버라이드가 날아갔다"
    assert sim.config_summary()["ap_edca_params"][0]["aifsn"]["BE"] == 5


def test_a_non_edca_ap_edca_is_rejected_at_config_time():
    """`ap_edca`에 dict를 주는 실수는 설정 시점에 잡는다.

    안 잡으면 `_check_placeholders_are_not_aggregated`(`ap_edca.block_ack_acs`)나
    `Simulator._build_stations`(`aifsn[ac]`)에서 **ap_edca를 한 번도 언급하지 않는**
    AttributeError가 난다 — 어느 BSS의 어느 필드인지 알 수 없다.
    """
    with pytest.raises(ValueError, match="ap_edca"):
        BssConfig(num_sta=2, num_vo=1, num_pedca=0,
                  ap_edca={"cwmin": {"BE": 15}})
    with pytest.raises(ValueError, match="ap_edca"):
        BssConfig(num_sta=2, num_vo=1, num_pedca=0, ap_edca="EdcaConfig()")


# ---- (5) 지문 불변 — 검증 세트와 precise 격자까지 ------------------------
def test_the_0932_validation_config_is_untouched_by_the_new_knobs():
    """0932 검증 설정(`flows=` + `full_buffer_acs=()`)의 지문이 그대로다.

    이 설정이 `full_buffer_with_flows`의 기본값 False가 지키는 대상이다
    (§10.3 T2). True가 기본이었다면 검증 실행에 BE 부하가 얹혀 지문이 깨진다.
    """
    from pedca_sim import scenarios

    def cfg():
        return scenarios.tgbn_0932_config("A", 5e6, True, 1, 200_000)

    assert _fingerprint(cfg()) == _fingerprint(cfg())
    # full_buffer_acs가 비어 있으므로 스위치를 켜도 달라질 것이 없다 —
    # 그 사실 자체가 "플로우 경로가 full buffer를 얹지 않는다"의 증거다.
    base = cfg()
    switched = cfg()
    for bss in switched.bss or []:
        bss.traffic.full_buffer_with_flows = True
    assert _fingerprint(switched) == _fingerprint(base)


def test_a_precise_multi_bss_fingerprint_is_untouched_by_the_new_knobs():
    """precise 4-BSS 격자에서도 새 손잡이의 기본값 명시가 실행을 바꾸지 않는다.

    ideal만 보면 놓치는 것: 새 필드가 배치(topology) 난수 소비 순서에 끼어들면
    STA 좌표가 움직여 링크 예산이 통째로 달라진다.
    """
    from pedca_sim.config import PhyModel, TopologyConfig
    from pedca_sim.placement import GridSites, UniformDisk

    def cfg(explicit: bool):
        extra = dict(vo_flows=(), downlink_vo_flows=(), ap_edca=None) if explicit else {}
        traffic = (
            TrafficConfig(full_buffer_on_vo_stas=True, full_buffer_with_flows=False,
                          downlink_full_buffer_acs=())
            if explicit else TrafficConfig()
        )
        return SimConfig(
            sim_time=60_000, seed=4, phy_model=PhyModel.PRECISE,
            strict_standard=False,
            bss=[BssConfig(num_sta=5, num_vo=2, num_pedca=2,
                           placement=UniformDisk(cell_radius_m=10.0),
                           edca=EdcaConfig(txop_limit_random={}) if explicit
                           else EdcaConfig(),
                           traffic=traffic, **extra)
                 for _ in range(4)],
            topology=TopologyConfig(site_layout=GridSites(columns=2, spacing_m=40.0)),
        )

    assert _fingerprint(cfg(True)) == _fingerprint(cfg(False))
