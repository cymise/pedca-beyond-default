"""틱 가속 실험의 경계 대조. 시계·프레임 이력·미처리 큐·난수 상태까지 확인한다."""
from __future__ import annotations

import pytest

from pedca_sim import BssConfig, CbrFlow, SimConfig, Simulator
from pedca_sim.config import EdcaConfig, TraceConfig, TrafficConfig
from pedca_sim.frames import Frame, FrameKind
from pedca_sim.harness.kpi import result_fingerprint
from pedca_sim.sta import STA


def _timeline(schedule, skip, jump=False):
    flow = CbrFlow(ac="VO", msdu_bytes=400, period_us=800)
    bss = BssConfig(
        num_sta=4, num_vo=2, num_pedca=1,
        vo_flows=(flow,), downlink_vo_flows=(flow,),
        activity_windows={1: [(0, 2700), (3111, 7000)], 4: [(1200, 4100)]},
        traffic=TrafficConfig(full_buffer_acs=("BE",), downlink_full_buffer_acs=("BE",),
                              full_buffer_with_flows=True),
    )
    sim = Simulator(SimConfig(bss=[bss], sim_time=7000, seed=6, schedule_traffic=schedule,
                              skip_stable_rx=skip, jump_mac_events=jump,
                              trace=TraceConfig(frames=True, receptions=True)))
    for boundary in (1, 2700, 3112, 4100, 7000):
        sim.run_until(boundary)
    queues = [list(e.queue) for sta in sim.stations for e in sta.edcafs.values()]
    random_states = {k: rng.getstate() for k, rng in sim.streams._streams.items()}
    assert sim.trace.frames and sim.trace.receptions
    assert (sim.skipped_mac_ticks > 0) == jump
    return result_fingerprint(sim.collect()), sim.trace, queues, random_states, [s.id for s in sim._order]


@pytest.mark.parametrize(("schedule", "skip"), [(True, False), (False, True), (True, True)])
def test_chunked_activity_and_full_buffers_match_reference(schedule, skip):
    assert _timeline(schedule, skip) == _timeline(False, False)


@pytest.mark.parametrize("stable", [False, True])
def test_event_jump_preserves_chunked_trace_rng_and_order(stable):
    assert _timeline(False, stable, jump=True) == _timeline(False, False)


def test_transmission_after_receiver_turn_invalidates_stable_reception():
    """한 틱에서 이미 수신을 검사한 뒤 새 송신이 시작하면 다음 호출에 겹침을 본다."""
    sim = Simulator(SimConfig(num_sta=3, num_vo=1, num_pedca=0, seed=1, skip_stable_rx=True))
    receiver = sim.stations[0]
    channel = sim.channel
    frame = channel.transmit(Frame(kind=FrameKind.DATA, tx=1, rx=0, start_time=0, end_time=200))
    receiver._receive(0, channel)
    start = receiver._rx_start_delay(frame)
    receiver._receive(start - 1, channel)
    assert not receiver._pending_rx
    receiver._receive(start, channel)
    pending = receiver._pending_rx[frame.identity]
    assert pending.heard and not pending.corrupted
    receiver._receive(start + 1, channel)
    channel.transmit(Frame(kind=FrameKind.DATA, tx=2, rx=0, start_time=start + 1, end_time=150))
    receiver._receive(start + 2, channel)
    assert pending.corrupted


@pytest.mark.parametrize("jump", [False, True])
def test_saturated_queue_refills_on_the_tick_after_expiry(jump):
    # 첫 슬롯 전에 여러 번 만료시키는 합성 경계 시험이다.
    sim = Simulator(SimConfig(num_sta=1, num_vo=0, num_pedca=0, seed=1,
                              edca=EdcaConfig(msdu_lifetime_us={"BE": 2}), schedule_traffic=True,
                              jump_mac_events=jump))
    sim.run_until(7)
    edcaf = sim.stations[1].edcafs["BE"]
    assert [(f.enqueue_time, f.end_time) for f in edcaf.tx_lifetime_dropped] == [(0, 2), (3, 5)]
    assert edcaf.head().enqueue_time == 6


def test_hidden_topology_uses_reference_paths():
    sim = Simulator(SimConfig(num_hidden=1, schedule_traffic=True, skip_stable_rx=True, jump_mac_events=True, seed=3))
    assert not sim._jump_mac and sim._arrival_schedule is None
    assert all(type(sta) is STA for sta in sim.stations)


def _protocol_state(sim):
    """참조 엔진이 생략 후보 틱에서 실제로 바꾼 MAC/PHY·큐 상태를 잡는다."""
    return [(s.medium, s.nav_until, s._tx_busy_until, s.pedca, s.txop, s._pending_rx,
             s._scheduled_responses, s.rx_decoded, s.rx_corrupted,
             [(e.queue, e.backoff, e.qsrc, e.cw, e.suspended, e.tx_success,
               e.tx_dropped, e.tx_lifetime_dropped) for e in s.edcafs.values()])
            for s in sim.stations]


@pytest.mark.parametrize("legacy", [False, True])
def test_every_predicted_quiet_tick_against_independent_reference(monkeypatch, legacy):
    from pedca_sim import simulator
    from pedca_sim.config import TimingConfig, paper_timing
    from pedca_sim.event_clock import next_mac_tick

    def make(jump):
        return Simulator(SimConfig(sim_time=1600, num_sta=3, num_vo=2, num_pedca=1, seed=3,
                                   trace=TraceConfig(frames=True, receptions=True),
                                   timing=paper_timing() if legacy else TimingConfig(),
                                   jump_mac_events=jump))

    fast, reference = make(True), make(False)
    checked = 0

    def checked_wake(stations, channel, now, stop):
        nonlocal checked
        wake = next_mac_tick(stations, channel, now, stop)
        reference.run_until(now + 1)
        for tick in range(now + 1, wake):
            reference.run_until(tick + 1)
            assert _protocol_state(fast) == _protocol_state(reference), (now, tick, wake)
            assert fast.trace == reference.trace, (now, tick, wake)
            checked += 1
        return wake

    monkeypatch.setattr(simulator, "next_mac_tick", checked_wake)
    fast.run()
    reference.run()
    assert fast.skipped_mac_ticks == checked and checked > 0
    assert fast.trace.frames and fast.trace.receptions
    assert fast.trace == reference.trace
    assert fast.collect() == reference.collect()
    assert [s.id for s in fast._order] == [s.id for s in reference._order]


@pytest.mark.parametrize(("arrival", "failure"), [(77, 129), (78, 97)])
def test_rxstart_at_timeout_and_one_tick_later(arrival, failure):
    """97 µs 타임아웃과 예약 프레임 RXSTART의 선후를 실제 run_until로 확인한다."""
    for jump in (False, True):
        bss = BssConfig(num_sta=3, num_vo=0, num_pedca=0,
                        traffic=TrafficConfig(full_buffer_acs=()))
        sim = Simulator(SimConfig(sim_time=135, seed=1, bss=[bss], jump_mac_events=jump))
        for sta in sim.stations[1:3]:
            head = Frame(kind=FrameKind.DATA, tx=sta.id, rx=0, start_time=0, end_time=1, ac="VO")
            sta.edcafs["VO"].enqueue(head)
            sta._start_txop(0, "VO", sim.channel, via_pedca=False)
        sim.channel.transmit(Frame(kind=FrameKind.DATA, tx=3, rx=0,
                                   start_time=arrival, end_time=arrival + 52))
        sender = sim.stations[1]
        sim.run_until(failure)
        assert sender.edcafs["VO"].external_failures == 0
        sim.run_until(failure + 1)
        assert sender.edcafs["VO"].external_failures == 1
        assert bool(sim.skipped_mac_ticks) == jump
