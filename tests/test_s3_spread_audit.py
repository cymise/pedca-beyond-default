"""전환 실험 독립 검산기의 경계·통계·변조 검출을 고정한다."""
import copy
import math

import pytest

from experiments import s3_spread_audit as audit


def test_p95_and_student_ci():
    assert audit.p95([20, 0, 10]) == 19.0
    assert audit.p95([7]) == 7.0
    with pytest.raises(ValueError, match="p95 표본 누락"):
        audit.p95([])
    estimate = audit.ci95([0, 1, 2, 3, 4])
    assert estimate["mean"] == 2
    assert estimate["ci95_low"] == pytest.approx(2 - 2.776 / math.sqrt(2))
    assert estimate["ci95_high"] == pytest.approx(2 + 2.776 / math.sqrt(2))


def test_half_open_success_window_and_active_population():
    rows = {
        "1": [{"success_us": 999_999, "enqueue_us": 998_999},
              {"success_us": 1_000_000, "enqueue_us": 999_995},
              {"success_us": 6_000_000, "enqueue_us": 5_999_970},
              {"success_us": 12_000_000, "enqueue_us": 11_999_960}],
        "5": [{"success_us": 6_000_100, "enqueue_us": 6_000_000},
              {"success_us": 12_000_001, "enqueue_us": 11_999_000}],
    }
    windows = audit.delay_windows(rows)
    assert windows[0] == {"1": [1000]}
    assert windows[1] == {"1": [5]}
    assert windows[6] == {"1": [30], "5": [100]}
    assert windows[12] == {"1": [40], "5": [1001]}
    delays = audit.range_delays(windows, 12_000_000, 18_000_000, [1])
    assert audit.worst_p95(delays, [1]) == 40
    rows["1"].append({"success_us": 18_000_000, "enqueue_us": 17_999_999})
    with pytest.raises(ValueError, match="창 밖"):
        audit.delay_windows(rows)


def fragments(sta, group, epoch, count):
    return [dict(sta_id=sta, group_id=group, fragment_id=i, epoch_us=epoch,
                 enqueue_us=epoch + i * 909, size_bytes=1500 if i < 10 else 1000)
            for i in range(count)]


def test_partial_group_at_12_seconds_is_not_unfinished():
    first = fragments(5, 0, 6_000_000, 11)
    partial = fragments(5, 1, 12_000_000 - 909, 1)
    grouped, excluded = audit.group_geometry({"5": first + partial}, "S3a")
    assert excluded == [dict(sta_id=5, group_id=1, epoch_us=11_999_091, active_end_us=12_000_000,
                             enqueued_fragments=1, unenqueued_fragments=10)]
    success = {"5": [dict(success_us=row["enqueue_us"] + 100) for row in first]}
    measured = audit.group_metrics(grouped, excluded, success)
    assert measured["partial_unenqueued_fragments"] == 10
    assert measured["completed_groups"] == 1
    assert measured["unfinished_groups"] == measured["unfinished_fragments"] == 0
    assert measured["worst_sta_group_completion_p95_us"] == 9190
    invalid = fragments(5, 1, 12_000_000 - 909, 2)
    with pytest.raises(ValueError, match="분산 도착"):
        audit.group_geometry({"5": first + invalid}, "S3a")


def test_fifo_with_hashed_input_rejects_wrong_remaining_bytes():
    rows = fragments(1, 0, 1_000_000, 11)
    queue = [{key: row[key] for key in ("enqueue_us", "size_bytes")} for row in rows]
    untimed = [{k: v for k, v in row.items() if k != "enqueue_us"} for row in rows]
    first = queue.pop(0)
    result = dict(input_records=rows, input_sha256=audit.sha(audit.canonical(rows, newline=False)),
                  epoch_payload_sha256=audit.sha(audit.canonical(untimed, newline=False)),
                  success_records={"1": [dict(first, success_us=1_000_020)]},
                  queue_records={"1": queue}, drops={"1": {"retry": 0, "lifetime": 0}})
    audit.verify_input(result, [1])
    result["queue_records"]["1"][-1]["size_bytes"] = 1500
    with pytest.raises(ValueError, match="FIFO 불일치"):
        audit.verify_input(result, [1])


def test_be_airtime_clipping_and_model_bytes_use_different_boundaries():
    def data(start, end, status, model_bytes):
        return dict(kind="data", ac="BE", is_ap=True, via_pedca=False, start_us=start, end_us=end,
                    success=status, model_bytes=model_bytes)
    events = [data(90, 120, True, 1000), data(110, 130, False, 2000),
              data(195, 210, None, 3000), data(200, 205, True, 4000)]
    summary = audit.event_metrics(events, 100, 200)
    assert summary["be"]["ap"] == dict(
        data_attempts=2, data_attempt_airtime_us=45, data_attempt_airtime_start_window_us=35,
        model_transmitted_bytes=5000, model_success_bytes=0, model_failed_bytes=2000, model_inflight_bytes=3000,
    )
    assert summary["be"]["sta"]["data_attempt_airtime_us"] == 0


def test_record_assignment_and_result_sha_guard(tmp_path):
    task = audit.stage_tasks("selection")[0]
    result = dict(task=task, fingerprint="b" * 64, other=3)
    record = dict(format=1, status="complete", plan_sha="a" * 64, eval_plan_sha=None, task=task,
                  result=result, result_sha=audit.sha(audit.canonical(result)))
    path = tmp_path / "record.json"
    path.write_bytes(audit.canonical(record))
    assert audit.read_record(path, task, "a" * 64)[0] == result
    tampered = copy.deepcopy(record)
    tampered["result"]["other"] = 2
    path.write_bytes(audit.canonical(tampered))
    with pytest.raises(ValueError, match="결과 SHA"):
        audit.read_record(path, task, "a" * 64)
    path.write_bytes(audit.canonical(record))
    with pytest.raises(ValueError, match="계획/배정"):
        audit.read_record(path, dict(task, seed=2), "a" * 64)
    with pytest.raises(ValueError, match="평가 계획 SHA"):
        audit.read_record(path, task, "a" * 64, "c" * 64)


def test_missing_task_and_paired_input_rejected(tmp_path):
    tasks = audit.stage_tasks("selection")[:2]
    folder = tmp_path / "tasks"
    folder.mkdir()
    (folder / f"{tasks[0]['task_id']}.json").touch()
    with pytest.raises(ValueError, match=tasks[1]["task_id"]):
        audit.stage_paths(tmp_path, tasks)
    paired = {}
    audit.paired_inputs(paired, ("S3a", 1), ("a", "b"))
    audit.paired_inputs(paired, ("S3a", 1), ("a", "b"))
    with pytest.raises(ValueError, match="외생 입력 SHA"):
        audit.paired_inputs(paired, ("S3a", 1), ("a", "c"))


def test_paired_gate_and_per_seed_maximum_use_different_aggregations():
    rows = {}
    oracle_winners = {comp: audit.CANDIDATES[0] for comp in audit.COMPOSITIONS}
    fixed_winners = {scenario: audit.CANDIDATES[1] for scenario in audit.PHASES}
    for scenario in audit.PHASES:
        labels = [p["label"] for p in audit.phase_specs(scenario)]
        counts = dict(be_txops=0, be_txops_sta=0, be_txops_ap=0, vo_drops_retry=0, vo_drops_lifetime=0)
        event_metrics = audit.event_metrics([], 0, 1)
        group_metrics = dict.fromkeys(audit.GROUP_FIELDS, 0)
        for offset, seed in enumerate(audit.EVALUATION_SEEDS):
            for policy in audit.POLICIES:
                fixed = policy == "P1star"
                phase_values = [100, 100, 100]
                if fixed:
                    phase_values = [115, 140 if offset % 2 == 0 else 100, 140 if offset % 2 else 100]
                rows[scenario, policy, seed] = dict(phase_p95=dict(zip(labels, phase_values)),
                                                    phase_counts=dict.fromkeys(labels, counts),
                                                    phase_event=dict.fromkeys(labels, event_metrics), groups=group_metrics,
                                                    transitions={"6": 100, "12": 100}, policy_changes=0)
    evaluation = {"selection": dict(p1star_by_scenario=fixed_winners, p2_by_composition=oracle_winners)}
    summary = audit.independent_summary(rows, evaluation, "p", "e", "m", {})
    scenario = summary["scenarios"]["S3a"]
    first = scenario["phases"]["p1-vo4-be12"]
    assert first["relative_regret_pct"] == 15
    assert first["gate_numeric_conditions_met"] is True
    assert first["paired_delta_us"]["ci95_low"] == 15
    assert scenario["max_phase_regret_pct"]["P1star"]["mean"] == pytest.approx(40)
    assert scenario["mean_phase_regret_pct"]["P1star"]["mean"] == pytest.approx(55 / 3)
    assert summary["gate_applicable"] is False
