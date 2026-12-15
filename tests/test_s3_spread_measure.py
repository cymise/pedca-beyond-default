"""결정 32의 입력 경계, 계측 격리, 성공창 원자료를 고정한다."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from experiments import s3_spread_measure
from experiments.burst_spread import CANDIDATES
from experiments.burst_spread_inputs import BurstSpreadFlow, SPREAD_OFFSETS_US, TAIL_US, input_records
from experiments.s3_spread_measure import (
    _check_fifo, _check_phases, _input_data, _phase_layout, _policy, input_records_s3, make_scenario, run_one,
)
from pedca_sim.harness.kpi import worst_sta_percentile
from pedca_sim.harness.spec import S3A_DEFAULT_PHASES, s3_density_intel
from pedca_sim.rng import RngStreams
from pedca_sim.sta import STA


def test_builder_replaces_only_s3_vo_flow():
    base = s3_density_intel(S3A_DEFAULT_PHASES, vo_msdu_bytes=16_000, name="S3a")
    spread = make_scenario("S3a")
    original_config = base.build(14)
    spread_config = spread.build(14)
    assert spread.phases == base.phases
    assert spread.window_us == base.window_us
    assert spread_config.bss[0].vo_flows == (BurstSpreadFlow("spread"),)
    assert spread_config.bss[0].activity_of(5) == ((6_000_000, 12_000_000),)
    assert replace(spread_config.bss[0], vo_flows=original_config.bss[0].vo_flows) == original_config.bss[0]
    assert replace(spread_config, bss=original_config.bss) == original_config


def test_continuous_vo_exactly_matches_static_spread_across_boundaries():
    times = dict(episode_us=600_000, warmup_us=100_000)
    expected = input_records(14, 12, "spread", **times)
    s3b = input_records_s3(14, "S3b", **times, window_us=100_000)
    assert s3b == expected
    assert all(row["epoch_us"] < times["episode_us"] - TAIL_US for row in s3b)
    s3a = input_records_s3(14, "S3a", **times, window_us=100_000)
    assert tuple(row for row in s3a if row["sta_id"] <= 4) == tuple(
        row for row in expected if row["sta_id"] <= 4
    )
    for sta_id in range(5, 13):
        sta = [row for row in s3a if row["sta_id"] == sta_id]
        first = BurstSpreadFlow("spread", 600_000).next_arrivals(0, RngStreams(14).traffic(sta_id))[0][0]
        assert sta[0]["epoch_us"] == 200_000 + first
        assert all(200_000 <= row["enqueue_us"] < 400_000 for row in sta)
        assert set(row["group_id"] for row in sta) == set(range(sta[-1]["group_id"] + 1))


def test_active_end_excludes_exact_boundary_and_records_partial_group():
    seed = 14
    first = RngStreams(seed).traffic(5).randint(0, 21_999)
    phase_us = first + SPREAD_OFFSETS_US[8]
    layout = _phase_layout("S3a", 3 * phase_us, 0, 1)
    records, partial = _input_data(seed, layout, 3 * phase_us)
    sta = [row for row in records if row["sta_id"] == 5]
    assert [row["fragment_id"] for row in sta] == list(range(8))
    assert sta[-1]["enqueue_us"] == 2 * phase_us - 909
    assert next(row for row in partial if row["sta_id"] == 5) == dict(
        sta_id=5, group_id=0, epoch_us=phase_us + first, active_end_us=2 * phase_us,
        enqueued_fragments=8, unenqueued_fragments=3,
    )


def test_fixed_candidate_must_match_all_phases():
    first, second = CANDIDATES[:2]
    task = dict(stage="selection", policy=first, schedule=[first, second, first])
    with pytest.raises(ValueError, match="같은 후보"):
        _policy(task, 6_000_000)
    with pytest.raises(ValueError, match="정책과 후보"):
        _policy(dict(task, policy=second, schedule=[first] * 3), 6_000_000)


def test_fifo_uses_half_open_success_windows_and_rejects_loss():
    queue_frame = dict(enqueue_us=10, size_bytes=1_500)
    inputs = [dict(queue_frame, sta_id=5)]
    successes = {sta: [] for sta in range(1, 13)}
    successes[5] = [dict(queue_frame, success_us=100)]
    queues = {sta: [] for sta in successes}
    drops = {sta: dict(retry=0, lifetime=0) for sta in successes}
    windows = [{}, {5: [90]}]
    assert _check_fifo(inputs, successes, queues, drops, 200, 100, windows)[5] == inputs
    with pytest.raises(ValueError, match="창별"):
        _check_fifo(inputs, successes, queues, drops, 200, 100, list(reversed(windows)))
    drops[5]["lifetime"] = 1
    with pytest.raises(ValueError, match="폐기"):
        _check_fifo(inputs, successes, queues, drops, 200, 100, windows)
    drops[5]["lifetime"] = 0
    queues[5].append(queue_frame)
    with pytest.raises(ValueError, match="종료 큐"):
        _check_fifo(inputs, successes, queues, drops, 200, 100, windows)


def _short_eval(scenario, policy, schedule):
    return dict(task_id="test", stage="evaluation", scenario=scenario, policy=policy, seed=14,
                schedule=schedule, episode_us=600_000, warmup_us=100_000)


def test_short_spread_episode_instrumentation_preserves_fingerprint_and_raw_samples(monkeypatch):
    first, second = CANDIDATES[0], CANDIDATES[-1]
    task = _short_eval("S3a", "P2", [second, first, second])
    hooks = STA._emit, STA._complete_txop, STA._start_txop
    off = run_one(task, window_us=100_000, instrument=False)
    on = run_one(task, window_us=100_000)
    assert (STA._emit, STA._complete_txop, STA._start_txop) == hooks
    assert on["events"] and not off["events"]
    for key in ("fingerprint", "input_sha256", "window_vo_samples", "success_records", "queue_records", "group_diagnostics"):
        assert on[key] == off[key]
    assert [d["start_us"] for d in on["decisions"] if d["applied"]] == [100_000, 200_000, 400_000]
    assert set(on["drops"]) == {str(sta) for sta in range(1, 13)}
    assert all(counts == {"retry": 0, "lifetime": 0} for counts in on["drops"].values())
    assert len(on["input_records"]) == sum(map(len, on["success_records"].values())) + sum(
        map(len, on["queue_records"].values())
    )
    assert sum(map(len, on["success_records"].values())) == sum(
        len(delays) for window in on["window_vo_samples"] for delays in window.values()
    )
    for phase in on["phases"]:
        windows = on["window_vo_samples"][phase["start_us"] // 100_000:phase["end_us"] // 100_000]
        population = {sta: [delay for window in windows for delay in window.get(str(sta), ())]
                      for sta in phase["kpi_sta_ids"]}
        assert on["phase_kpi"][phase["label"]]["worst_vo_p95_us"] == worst_sta_percentile(population, 95)[0]
        assert phase["label"] in on["phase_events"]
    # 실제 계측 원자료를 독립 감사기에 넣어 두 모듈의 스키마·계수 의미도 대조한다.
    from experiments import s3_spread_audit as audit
    for key, value in dict(WINDOW=100_000, WARMUP=100_000, END=600_000,
                           BOUNDARIES=(0, 200_000, 400_000, 600_000)).items():
        monkeypatch.setattr(audit, key, value)
    checked = audit.verify_transition(on, task)
    assert checked["fingerprint"] == on["fingerprint"]
    diagnostics = on["group_diagnostics"]
    assert diagnostics["cohort_full_groups"] == diagnostics["completed_groups"] + diagnostics["unfinished_groups"]
    assert diagnostics["partial_unenqueued_fragments"] == sum(
        group["unenqueued_fragments"] for group in diagnostics["partial_group_records"]
    )


    fixed = run_one(_short_eval("S3a", "P1star", [first] * 3), window_us=100_000, instrument=False)
    assert fixed["input_sha256"] == on["input_sha256"]
    assert fixed["input_records"] == on["input_records"]


def test_s3b_reapplying_identical_setting_preserves_physical_results():
    schedule = [CANDIDATES[0]] * 3
    fixed = run_one(_short_eval("S3b", "P1star", schedule), window_us=100_000, instrument=False)
    scheduled = run_one(_short_eval("S3b", "P2", schedule), window_us=100_000, instrument=False)
    for key in ("input_sha256", "epoch_payload_sha256", "fingerprint", "window_vo_samples",
                "success_records", "queue_records", "final_pedca_params"):
        assert fixed[key] == scheduled[key]
    assert [d["start_us"] for d in fixed["decisions"] if d["applied"]] == [100_000]
    assert [d["start_us"] for d in scheduled["decisions"] if d["applied"]] == [100_000, 200_000, 400_000]


def test_inactive_vo_draining_samples_are_excluded_from_phase_population():
    scenario = make_scenario("S3a")
    phases = [phase.to_dict() for phase in scenario.phases]
    windows = [{} for _ in range(18)]
    for phase in phases:
        start = phase["start_us"] // 1_000_000
        windows[start] = {sta: [100] for sta in phase["kpi_sta_ids"]}
    # 12초 이후 성공하더라도 이미 비활성인 VO 5번은 셋째 구간의 모집단에 없다.
    windows[12][5] = [900_000]
    ep = SimpleNamespace(num_windows=18, episode_us=18_000_000, window_us=1_000_000,
                         phases=phases, window_vo_samples=windows,
                         phase_kpi={p["label"]: {"worst_vo_p95_us": 100} for p in phases})
    _check_phases(ep, scenario)
    ep.phase_kpi[phases[-1]["label"]]["worst_vo_p95_us"] = 900_000
    with pytest.raises(ValueError, match="구간 p95"):
        _check_phases(ep, scenario)


def test_run_one_restores_instrumentation_after_harness_error(monkeypatch):
    hooks = STA._emit, STA._complete_txop, STA._start_txop

    def fail(*args, **kwargs):
        assert all(old is not new for old, new in zip(hooks, (STA._emit, STA._complete_txop, STA._start_txop)))
        raise RuntimeError("하네스 실패")

    monkeypatch.setattr(s3_spread_measure, "run_episode", fail)
    with pytest.raises(RuntimeError, match="하네스 실패"):
        run_one(_short_eval("S3a", "P1star", [CANDIDATES[0]] * 3), window_us=100_000)
    assert (STA._emit, STA._complete_txop, STA._start_txop) == hooks
