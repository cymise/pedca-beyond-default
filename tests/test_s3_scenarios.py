"""결정 22 S3 시나리오: 독립 VO·BE 집합, 반열린 경계, 기존 경로 보존 검증."""

import pickle

import pytest

from pedca_sim import Simulator
from pedca_sim.agent import ParamAction, PedcaEnv
from pedca_sim.harness import result_fingerprint
from pedca_sim.harness.spec import (
    S3A_DEFAULT_PHASES, S3B_DEFAULT_PHASES,
    s1_intel, s2_intel, s3_activity_windows, s3_density_intel, s3_phase_plan, s3_static_intel,
)
from pedca_sim.scenarios import intel_1144_config


@pytest.mark.parametrize("phases,counts", [
    (S3A_DEFAULT_PHASES, [(4, 12), (12, 12), (4, 12)]),
    (S3B_DEFAULT_PHASES, [(12, 12), (12, 0), (12, 12)]),
])
def test_s3_default_plan_populations_and_config(phases, counts):
    plan = s3_phase_plan(phases)
    assert [(p.start_us, p.end_us) for p in plan] == [
        (0, 6_000_000), (6_000_000, 12_000_000), (12_000_000, 18_000_000)]
    assert [(p.num_active_vo, p.num_active_be) for p in plan] == counts
    for p, (v, b) in zip(plan, counts):
        assert p.vo_ids == tuple(range(1, v + 1))
        assert p.be_ids == tuple(range(13, 13 + b))
    spec = s3_density_intel(phases)
    config = spec.build(9)
    bss = config.bss[0]
    assert (config.seed, config.sim_time, bss.num_sta, bss.num_vo, bss.num_pedca) == (
        9, 18_000_000, 24, 12, 12)
    assert spec.window_us == 1_000_000
    assert [(p.start_us, p.end_us) for p in spec.phases] == [
        (1_000_000, 6_000_000), (6_000_000, 12_000_000), (12_000_000, 18_000_000)]
    assert [p.kpi_sta_ids for p in spec.phases] == [p.vo_ids for p in plan]
    spec.check_config(config, 9)
    sim = Simulator(config)
    assert all(not s._full_buffer_acs for s in sim.non_ap_stations if s.vo_enabled)


@pytest.mark.parametrize("phases", [S3A_DEFAULT_PHASES, S3B_DEFAULT_PHASES])
def test_s3_gate_and_ap_downlink_follow_half_open_populations(phases):
    plan = s3_phase_plan(phases)
    sim = Simulator(s3_density_intel(phases).build(1))
    ap = sim.stations[0]
    for p in plan:
        for now in (p.start_us, p.end_us - 1):
            targets, end = sim._activity.segment(now, sim.cfg.sim_time)
            assert {s.id for s in targets if not s.is_ap} == set(p.active_ids)
            assert ap in targets and end == p.end_us
            assert sim.traffic._dl_dests[ap.id] == ((), p.be_ids)


def test_s3_windows_merge_and_keep_never_active_nodes_silent():
    plan = s3_phase_plan(((4, 2, 2_000_000), (8, 2, 2_000_000), (4, 2, 2_000_000)))
    windows = s3_activity_windows(plan)
    assert all(k not in windows for k in (1, 2, 3, 4, 13, 14))
    assert all(windows[k] == [(2_000_000, 4_000_000)] for k in range(5, 9))
    assert all(windows[k] == [] for k in (*range(9, 13), *range(15, 25)))
    assert s3_activity_windows(s3_phase_plan(((12, 12, 18_000_000),))) == {}


@pytest.mark.parametrize("vo,be", [(4, 12), (12, 12), (12, 0)])
def test_s3_static_composition_has_same_maximum_topology_and_pickle(vo, be):
    spec = s3_static_intel(vo, be, 1600, bandwidth_mhz=20, qsrc_threshold=1)
    copy = pickle.loads(pickle.dumps(spec))
    config = copy.build(3)
    assert copy.phases == spec.phases
    assert config.phy.bandwidth_mhz == 20
    assert config.bss[0].pedca.qsrc_threshold == 1
    assert (config.sim_time, config.bss[0].num_sta, config.bss[0].num_vo) == (18_000_000, 24, 12)
    assert copy.phases[0].kpi_sta_ids == tuple(range(1, vo + 1))
    sim = Simulator(config)
    active = (sim._activity.segment(0, config.sim_time)[0]
              if sim._activity is not None else sim.stations)
    assert {s.id for s in active if not s.is_ap} == set(range(1, vo + 1)) | set(range(13, 13 + be))
    assert config.bss[0].activity_windows == s3_density_intel(
        ((vo, be, 18_000_000),), 1600, bandwidth_mhz=20, qsrc_threshold=1).build(3).bss[0].activity_windows


@pytest.mark.parametrize("phases", [
    (), None, ((4, 12),), ((4, 12, 1, 2),), (1,),
    ((True, 12, 6_000_000),), ((4.0, 12, 6_000_000),),
    ((0, 12, 6_000_000),), ((13, 12, 6_000_000),),
    ((4, True, 6_000_000),), ((4, -1, 6_000_000),), ((4, 13, 6_000_000),),
    ((4, 12.0, 6_000_000),), ((4, 12, True),), ((4, 12, 0),),
    ((4, 12, -1),), ((4, 12, 6_000_000.0),),
])
def test_s3_rejects_malformed_phase_types_and_ranges(phases):
    with pytest.raises(ValueError):
        s3_density_intel(phases)


@pytest.mark.parametrize("kwargs,error", [
    ({"window_us": True}, ValueError), ({"window_us": 0}, ValueError),
    ({"window_us": 1.0}, ValueError), ({"warmup_windows": True}, ValueError),
    ({"warmup_windows": -1}, ValueError), ({"warmup_windows": 6}, ValueError),
    ({"phases": ((4, 12, 1_500_000),)}, ValueError),
    ({"pedca": 1}, TypeError), ({"num_sta": 16}, TypeError),
    ({"num_vo": 4}, TypeError), ({"activity_windows": {}}, TypeError),
    ({"seed": 2}, TypeError), ({"sim_time_us": 18_000_000}, TypeError),
])
def test_s3_rejects_invalid_factory_arguments(kwargs, error):
    with pytest.raises(error):
        s3_density_intel(**kwargs)


def test_s3_nondefault_arguments_and_names_distinguish_configs():
    a = s3_density_intel()
    b = s3_density_intel(S3B_DEFAULT_PHASES)
    assert a.name != b.name
    custom = s3_density_intel(((4, 0, 2_000_000),), pedca=False,
                               window_us=500_000, warmup_windows=0)
    assert custom.name == "S3-vo4be0-160B-d2s-edca-w500ms-wu0"
    assert custom.phases[0].start_us == 0 and custom.build(1).bss[0].num_pedca == 0
    assert s3_density_intel(name="S3a").name == "S3a"


@pytest.mark.parametrize("phases,expected", [
    (((4, 12, 20_000), (12, 12, 20_000), (4, 12, 20_000)), [4, 4, 12, 12, 4, 4]),
    (((12, 12, 20_000), (12, 0, 20_000), (12, 12, 20_000)), [12] * 6),
])
def test_s3_observed_active_pedca_matches_each_window(phases, expected):
    spec = s3_density_intel(phases, window_us=10_000, warmup_windows=1)
    env = PedcaEnv(spec.build(1), window_us=spec.window_us)
    values = [env.reset(1).num_active_pedca]
    while env.sim.clock < env.sim.cfg.sim_time:
        values.append(env.step(ParamAction()).observation.num_active_pedca)
    assert values == expected


def _frames(sta, ac):
    edcaf = sta.edcafs[ac]
    return list(edcaf.queue) + edcaf.tx_success + edcaf.tx_dropped + edcaf.tx_lifetime_dropped


def test_s3_stopping_arrivals_keeps_queue_and_ongoing_transmission_to_drain():
    stop = 150_000
    spec = s3_density_intel(((12, 12, stop), (12, 0, 350_000)),
                            window_us=50_000, warmup_windows=1)
    sim = Simulator(spec.build(3))
    sim.run_until(stop)
    be_stations = [s for s in sim.non_ap_stations if not s.vo_enabled]
    pending = [(s, f) for s in be_stations for f in s.edcafs["BE"].queue]
    assert pending
    sim._activity.segment(stop, sim.cfg.sim_time)
    assert all(any(f is g for g in s.edcafs["BE"].queue) for s, f in pending)
    sim.run_until(sim.cfg.sim_time)
    assert all(f.enqueue_time < stop for s in be_stations for f in _frames(s, "BE"))
    assert all(not s.edcafs["BE"].queue for s in be_stations)
    assert any(any(f is g for g in s.edcafs["BE"].tx_success) for s, f in pending)
    assert all(f.enqueue_time < stop for f in _frames(sim.stations[0], "BE"))


def test_s3_full_population_matches_ungated_preset_fingerprint():
    spec = s3_static_intel(12, 12, episode_us=50_000, window_us=10_000)
    preset = intel_1144_config(24, 160, num_vo=12, pedca=True, seed=2, sim_time_us=50_000)
    assert result_fingerprint(Simulator(spec.build(2)).run()) == result_fingerprint(Simulator(preset).run())


def test_s1_s2_are_unchanged_when_s3_is_built_between_runs():
    configs = [s1_intel(4, episode_us=30_000, window_us=10_000),
               s2_intel(((4, 20_000), (8, 20_000)), window_us=10_000)]
    before = [result_fingerprint(Simulator(s.build(1)).run()) for s in configs]
    s3_density_intel().build(4)
    s3_static_intel(12, 0).build(5)
    assert [result_fingerprint(Simulator(s.build(1)).run()) for s in configs] == before
