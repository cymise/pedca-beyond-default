"""프레임 타임라인 기록 검증 (pedca_sim/trace.py).

`Channel.prune()`이 끝난 프레임을 지우므로 시뮬레이션 후에는 매체에서 무슨 일이
있었는지가 남지 않는다. 이 기록이 그것을 남긴다 (GUI 타임라인, 사후 분석).

**가장 중요한 성질: 켜도 시뮬레이션 동작이 바뀌지 않는다.**
"""

from __future__ import annotations

import hashlib
import json

import pytest

from pedca_sim import SimConfig, Simulator, paper_compat_pedca
from pedca_sim.config import PhyModel, TopologyConfig, TraceConfig
from pedca_sim.topology import MatrixPathLoss
from pedca_sim.trace import FrameRecord, ReceptionRecord, Trace

SIM = 120_000


def behaviour(res) -> str:
    return hashlib.sha256(json.dumps([
        [s.sta_id, s.latencies, s.dropped, s.internal_collisions,
         s.external_failures, s.ds_transmitted, s.rx_decoded, s.rx_corrupted]
        for s in res.sta_stats], sort_keys=True, default=str).encode()).hexdigest()[:16]


def run(trace: TraceConfig | None = None, seed: int = 1, **kw) -> Simulator:
    cfg = SimConfig(sim_time=SIM, num_sta=6, num_vo=3, num_pedca=1, seed=seed,
                    trace=trace or TraceConfig(), **kw)
    sim = Simulator(cfg)
    sim.run()
    return sim


# ======================================================================
# 동작 불변 — 하드 제약
# ======================================================================
@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("trace", [
    TraceConfig(frames=True),
    TraceConfig(frames=True, receptions=True),
    TraceConfig(frames=True, receptions=True, max_frames=20),
])
def test_tracing_does_not_change_behaviour(trace, seed):
    """기록은 리스트 추가뿐이다. 난수를 소비하지 않고 제어 흐름에 개입하지 않는다."""
    base = Simulator(SimConfig(sim_time=SIM, num_sta=6, num_vo=3, num_pedca=1,
                               seed=seed)).run()
    traced = Simulator(SimConfig(sim_time=SIM, num_sta=6, num_vo=3, num_pedca=1,
                                 seed=seed, trace=trace)).run()
    assert behaviour(traced) == behaviour(base)


@pytest.mark.parametrize("model", [PhyModel.SIMPLE, PhyModel.PRECISE])
def test_tracing_does_not_change_behaviour_in_geometry_models(model):
    n = 7  # AP + 6 STA
    topo = TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)]))
    base = dict(sim_time=SIM, num_sta=6, num_vo=3, num_pedca=1, seed=1,
                phy_model=model, topology=topo)
    plain = Simulator(SimConfig(**base)).run()
    traced = Simulator(SimConfig(trace=TraceConfig(frames=True, receptions=True),
                                 **base)).run()
    assert behaviour(traced) == behaviour(plain)


def test_tracing_is_off_by_default():
    assert TraceConfig().enabled() is False
    assert run().trace is None


def test_receptions_require_frames():
    """수신 기록이 frame_id로 프레임을 가리키므로 frames 없이는 의미가 없다."""
    with pytest.raises(ValueError, match="trace.frames"):
        SimConfig(trace=TraceConfig(receptions=True))


# ======================================================================
# 기록 내용
# ======================================================================
def test_frames_are_recorded_with_medium_facts():
    sim = run(TraceConfig(frames=True))
    trace = sim.trace
    assert trace.frames
    assert len(trace.frames) == sim.channel.transmission_count
    for f in trace.frames:
        assert isinstance(f, FrameRecord)
        assert f.end_time > f.start_time
        assert f.duration == f.end_time - f.start_time
        assert f.kind in {"rts", "cts", "data", "ack", "ds_cts", "blockack"}
    ids = [f.frame_id for f in trace.frames]
    assert ids == sorted(ids)          # frame_id는 전송 순서대로 부여된다


def test_overlap_flag_matches_channel_collision_count():
    sim = run(TraceConfig(frames=True), num_hidden=2)
    overlapped = sum(1 for f in sim.trace.frames if f.overlapped)
    assert overlapped == sim.channel.collision_events


def test_receptions_are_recorded_per_receiver():
    sim = run(TraceConfig(frames=True, receptions=True))
    trace = sim.trace
    assert trace.receptions
    frame_ids = {f.frame_id for f in trace.frames}
    for r in trace.receptions:
        assert isinstance(r, ReceptionRecord)
        assert r.frame_id in frame_ids
        assert r.receiver != next(
            f.tx for f in trace.frames if f.frame_id == r.frame_id
        )   # 자기 전송은 수신하지 않는다


def test_reception_counts_match_the_station_counters():
    sim = run(TraceConfig(frames=True, receptions=True))
    decoded = sum(1 for r in sim.trace.receptions if r.decoded)
    corrupted = sum(1 for r in sim.trace.receptions if not r.decoded)
    assert decoded == sum(s.rx_decoded for s in sim.stations)
    assert corrupted == sum(s.rx_corrupted for s in sim.stations)


def test_sinr_is_recorded_only_in_precise():
    n = 7
    topo = TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)]))
    trace = TraceConfig(frames=True, receptions=True)
    simple = run(trace, phy_model=PhyModel.SIMPLE, topology=topo)
    precise = run(trace, phy_model=PhyModel.PRECISE, topology=topo)
    assert all(r.sinr_db is None for r in simple.trace.receptions)
    assert any(r.sinr_db is not None for r in precise.trace.receptions)


def test_ds_cts_frames_appear_when_pedca_fires():
    cfg = SimConfig(sim_time=400_000, num_sta=10, num_vo=6, num_pedca=3, seed=1,
                    trace=TraceConfig(frames=True))
    cfg.pedca = paper_compat_pedca()      # 논문 모델은 DS-CTS를 자주 쏜다
    sim = Simulator(cfg)
    sim.run()
    ds = [f for f in sim.trace.frames if f.kind == "ds_cts"]
    assert ds
    assert all(f.rx == -1 or f.ac is None for f in ds)   # BROADCAST, AC 없음


# ======================================================================
# 상한과 조회 도우미 (GUI가 쓰는 것들)
# ======================================================================
def test_max_frames_truncates_and_says_so():
    sim = run(TraceConfig(frames=True, receptions=True, max_frames=5))
    trace = sim.trace
    assert len(trace.frames) == 5
    assert len(trace.receptions) == 5
    assert trace.truncated is True
    assert trace.dropped_frames > 0
    assert trace.summary()["truncated"] is True


def test_frames_between_selects_the_window():
    sim = run(TraceConfig(frames=True))
    trace = sim.trace
    mid = trace.frames[len(trace.frames) // 2]
    window = trace.frames_between(mid.start_time, mid.end_time)
    assert mid in window
    for f in window:
        assert f.start_time < mid.end_time and mid.start_time < f.end_time


def test_receptions_of_and_transmitters():
    sim = run(TraceConfig(frames=True, receptions=True))
    trace = sim.trace
    first = trace.frames[0]
    assert all(r.frame_id == first.frame_id
               for r in trace.receptions_of(first.frame_id))
    rows = trace.transmitters()
    assert rows == sorted(set(rows))
    assert set(rows) <= {s.id for s in sim.stations}


def test_summary_and_json_round_trip():
    sim = run(TraceConfig(frames=True, receptions=True))
    summary = sim.trace.summary()
    assert summary["frames"] == len(sim.trace.frames)
    assert sum(summary["by_kind"].values()) == summary["frames"]
    restored = json.loads(sim.trace.to_json())
    assert len(restored["frames"]) == summary["frames"]
    assert restored["summary"]["frames"] == summary["frames"]


def test_empty_trace_helpers():
    trace = Trace()
    assert trace.summary()["frames"] == 0
    assert trace.frames_between(0, 100) == []
    assert trace.transmitters() == []
    assert trace.truncated is False
