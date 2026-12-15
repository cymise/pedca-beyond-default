"""정적 burst/spread 진단: 입력 동일성·콜백 계약·경계의 짧은 검증."""

from dataclasses import FrozenInstanceError
import pickle
import random

import pytest

from experiments.burst_spread_inputs import (
    BurstSpreadFlow, FRAGMENT_BYTES, SPREAD_OFFSETS_US, TAIL_US,
    input_records, make_scenario,
)
from pedca_sim import Simulator
from pedca_sim.harness.spec import s3_static_intel
from pedca_sim.rng import RngStreams


def _actual_arrivals(config):
    """MAC 실행 없이 실제 TrafficGenerator와 ActivityGate로 도착만 얻는다."""
    sim = Simulator(config)
    for now in (0, config.sim_time - 1):
        targets = (sim._activity.segment(now, config.sim_time)[0]
                   if sim._activity is not None else sim.stations)
        for sta in targets:
            sim.traffic.step(sta, now)
    return {
        sta.id: [(f.enqueue_time, f.payload_bytes) for f in sta.edcafs["VO"].queue]
        for sta in sim.non_ap_stations if sta.vo_enabled
    }, sim


@pytest.mark.parametrize("seed", (1, 2, 3))
@pytest.mark.parametrize("num_vo,num_be", ((4, 12), (12, 12), (12, 0)))
@pytest.mark.parametrize("arrival", ("burst", "spread"))
def test_records_equal_actual_traffic_generator(seed, num_vo, num_be, arrival):
    episode = 120_000
    expected = input_records(seed, num_vo, arrival, episode_us=episode, warmup_us=20_000)
    actual, sim = _actual_arrivals(make_scenario(
        num_vo, num_be, arrival, "random", episode_us=episode, warmup_us=20_000,
    ).build(seed))
    for sta_id in range(1, num_vo + 1):
        own = [r for r in expected if r["sta_id"] == sta_id]
        assert actual[sta_id] == [(r["enqueue_us"], r["size_bytes"]) for r in own]
        assert all(r["epoch_us"] < episode - TAIL_US for r in own)
        assert all(r["enqueue_us"] < episode for r in own)
    assert all(not actual[sid] for sid in range(num_vo + 1, 13))
    assert (sim.cfg.bss[0].num_sta, sim.cfg.bss[0].num_vo) == (24, 12)


@pytest.mark.parametrize("seed", (1, 2, 3))
def test_same_epoch_rng_sequence_without_spread_drift(seed):
    options = dict(episode_us=300_000, warmup_us=100_000)
    burst = input_records(seed, 4, "burst", **options)
    spread = input_records(seed, 4, "spread", **options)
    assert len(burst) == len(spread)
    for b, s in zip(burst, spread):
        assert {k: v for k, v in b.items() if k != "enqueue_us"} == {
            k: v for k, v in s.items() if k != "enqueue_us"}
        assert b["enqueue_us"] == b["epoch_us"]
        assert s["enqueue_us"] == s["epoch_us"] + SPREAD_OFFSETS_US[s["fragment_id"]]
    streams = RngStreams(seed)
    for sta_id in range(1, 5):
        rng = streams.traffic(sta_id)
        epoch = rng.randint(0, 21_999)
        groups = [r for r in spread if r["sta_id"] == sta_id and r["fragment_id"] == 0]
        for group_id, r in enumerate(groups):
            assert (r["group_id"], r["epoch_us"]) == (group_id, epoch)
            epoch += rng.randint(10_000, 22_000)
        assert epoch >= options["episode_us"] - TAIL_US
    assert any(r["epoch_us"] < options["warmup_us"] for r in spread)


@pytest.mark.parametrize("seed", (1, 2, 3))
def test_legacy_matches_original_uniform_flow_in_actual_generator(seed):
    episode = 150_000
    original, old_sim = _actual_arrivals(s3_static_intel(
        12, 12, 16_000, episode_us=episode, window_us=10_000, warmup_windows=0,
    ).build(seed))
    legacy, new_sim = _actual_arrivals(make_scenario(
        12, 12, "burst", "random", episode_us=episode, warmup_us=0, legacy=True,
    ).build(seed))
    assert legacy == original
    records = input_records(seed, 12, "burst", episode_us=episode, warmup_us=0, legacy=True)
    for sta_id in range(1, 13):
        assert legacy[sta_id] == [(r["enqueue_us"], r["size_bytes"])
                                  for r in records if r["sta_id"] == sta_id]
        # 다음 미도착 묶음의 선독까지 포함해 원래 구현과 난수 상태가 같다.
        assert old_sim.streams.traffic(sta_id).getstate() == new_sim.streams.traffic(sta_id).getstate()


class _ScriptedRng:
    """경계를 정확히 지정하는 randint 대역."""

    def __init__(self, values):
        self.values = iter(values)

    def randint(self, lo, hi):
        value = next(self.values)
        assert lo <= value <= hi
        return value


@pytest.mark.parametrize("arrival", ("burst", "spread"))
def test_symmetric_strict_epoch_cutoff_and_zero_dither(arrival):
    cutoff = 20_000
    flow = BurstSpreadFlow(arrival, cutoff + TAIL_US)
    rng = _ScriptedRng([0, 19_999, 10_000])
    first = flow.next_arrivals(0, rng)
    assert first[0] == (0, 1500)
    second = flow.next_arrivals(first[-1][0] + 1, rng)
    assert second[0][0] == cutoff - 1
    assert flow.next_arrivals(second[-1][0] + 1, rng) == []
    assert BurstSpreadFlow(arrival, cutoff + TAIL_US).next_arrivals(
        0, _ScriptedRng([cutoff])) == []
    assert sum(size for _, size in second) == 16_000
    assert tuple(size for _, size in second) == FRAGMENT_BYTES


def test_last_fragment_boundary_and_original_legacy_tail():
    episode = 30_000
    flow = BurstSpreadFlow("spread", episode)
    accepted = flow.next_arrivals(0, _ScriptedRng([episode - TAIL_US - 1]))
    assert accepted[-1][0] == episode - 1
    legacy = BurstSpreadFlow("burst", episode, legacy=True)
    assert legacy.next_arrivals(0, _ScriptedRng([21_999]))
    assert BurstSpreadFlow("burst", episode).next_arrivals(0, _ScriptedRng([21_999])) == []
    assert BurstSpreadFlow("spread", TAIL_US).next_arrivals(0, _ScriptedRng([0])) == []


@pytest.mark.parametrize("num_vo,num_be", ((4, 12), (12, 12), (12, 0)))
@pytest.mark.parametrize("be_mode", ("random", "fixed", "fixed3250"))
def test_factory_roles_activity_gate_be_axes_and_pickle(num_vo, num_be, be_mode):
    spec = make_scenario(num_vo, num_be, "spread", be_mode, episode_us=100_000, warmup_us=10_000)
    copy = pickle.loads(pickle.dumps(spec))
    cfg = copy.build(3)
    copy.check_config(cfg, 3)
    assert copy.phases[0].start_us == 10_000
    assert copy.phases[0].kpi_sta_ids == tuple(range(1, num_vo + 1))
    sim = Simulator(cfg)
    active = (sim._activity.segment(0, cfg.sim_time)[0] if sim._activity is not None else sim.stations)
    assert {s.id for s in active if not s.is_ap} == set(range(1, num_vo + 1)) | set(range(13, 13 + num_be))
    for edca in (cfg.edca, cfg.bss[0].edca, cfg.bss[0].ap_edca):
        if be_mode == "random":
            assert edca.txop_limit_random["BE"] == (1500, 5000)
        else:
            assert "BE" not in edca.txop_limit_random
            assert edca.txop_limit["BE"] == 3250
    assert all(not s._full_buffer_acs for s in sim.non_ap_stations if s.vo_enabled)
    assert cfg.bss[0].traffic.downlink_full_buffer_acs == ("BE",)
    assert make_scenario(num_vo, num_be, "burst", be_mode).window_us == 1_000_000


def test_flow_frozen_and_shared_rng_has_no_cross_sta_state():
    flow = BurstSpreadFlow("spread", 100_000)
    with pytest.raises(FrozenInstanceError):
        flow.arrival = "burst"
    first_rng, second_rng = random.Random(1), random.Random(2)
    first = flow.next_arrivals(0, first_rng)
    second = flow.next_arrivals(0, second_rng)
    assert first == flow.next_arrivals(0, random.Random(1))
    assert second == flow.next_arrivals(0, random.Random(2))


@pytest.mark.parametrize("kwargs", (
    {"arrival": "other"}, {"legacy": True}, {"be_mode": "other"},
    {"episode_us": 0}, {"episode_us": True}, {"warmup_us": -1},
    {"warmup_us": 100_000}, {"warmup_us": 1.5},
))
def test_factory_rejects_invalid_inputs(kwargs):
    options = dict(num_vo=4, num_be=12, arrival="spread", be_mode="random",
                   episode_us=100_000, warmup_us=10_000)
    options.update(kwargs)
    with pytest.raises((ValueError, TypeError)):
        make_scenario(**options)
