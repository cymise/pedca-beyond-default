"""실제 시뮬레이션 없이 분산 실행의 보존성과 짝지은 통계를 검증한다."""
from concurrent.futures import Future
import copy
import math

import pytest

from experiments import burst_spread as runner


def plan_value():
    return dict(format=1, git_commit="a" * 40, source_sha={"source.py": "b" * 64},
                tasks=runner.enumerate_tasks())


def record(task, plan, metric=1):
    result = {"task": task, "fingerprint": "d" * 64,
              "input_sha256": "e" * 64, "epoch_payload_sha256": "f" * 64,
              "measurement": {"p95_us": metric, "unfinished": 0}}
    return dict(format=1, status="complete", task=task,
                plan_sha=runner.sha(runner.canonical(plan)), result=result,
                result_sha=runner.sha(runner.canonical(result)))


def host(tmp_path, name, plan, tasks):
    path = tmp_path / name
    runner.immutable_json(path / "manifest.json", dict(format=1, host_id=name,
        plan_sha=runner.sha(runner.canonical(plan)), source_sha=plan["source_sha"],
        git_commit=plan["git_commit"], task_ids=[t["task_id"] for t in tasks]))
    for task in tasks:
        runner.immutable_json(path / "tasks" / f"{task['task_id']}.json", record(task, plan))
    return path


def test_design_counts_keys_and_pilots():
    tasks = runner.enumerate_tasks()
    assert len(tasks) == 153
    assert len({t["task_key"] for t in tasks}) == 153
    assert sum(t["legacy"] for t in tasks) == 3
    assert sum(t["composition"] == "vo12_be0" and not t["legacy"] for t in tasks) == 30
    assert all(t["be_mode"] == "random" for t in tasks if t["composition"] == "vo12_be0")
    assert len([t for t in tasks if not t["legacy"] and t["candidate"] == runner.DEFAULT
                and t["seed"] == 1 and t["be_mode"] == "random"]) == 6
    assert tasks == runner.enumerate_tasks()


def test_immutable_record_and_config_corruption(tmp_path):
    plan = plan_value()
    task = plan["tasks"][0]
    path = tmp_path / "record.json"
    saved = record(task, plan)
    runner.immutable_json(path, saved)
    runner.immutable_json(path, saved)
    altered = copy.deepcopy(saved)
    altered["result"]["measurement"]["p95_us"] = 3
    with pytest.raises(ValueError, match="지문"):
        runner.validate_completion(altered, task, saved["plan_sha"])
    with pytest.raises(ValueError, match="불일치"):
        runner.immutable_json(path, altered)
    altered = copy.deepcopy(saved)
    altered["task"]["seed"] = 2
    with pytest.raises(ValueError, match="지문"):
        runner.validate_completion(altered, task, saved["plan_sha"])
    assert runner.read_json(path) == saved


def test_source_changes_rejected(monkeypatch):
    plan = plan_value()
    monkeypatch.setattr(runner, "source_hashes", lambda: plan["source_sha"])
    monkeypatch.setattr(runner, "git", lambda *args: plan["git_commit"])
    runner.verify_plan_sources(plan)
    monkeypatch.setattr(runner, "source_hashes", lambda: {"source.py": "changed"})
    with pytest.raises(ValueError, match="소스 SHA"):
        runner.verify_plan_sources(plan)
    monkeypatch.setattr(runner, "source_hashes", lambda: plan["source_sha"])
    monkeypatch.setattr(runner, "git", lambda *args: "c" * 40)
    with pytest.raises(ValueError, match="git commit"):
        runner.verify_plan_sources(plan)


def test_merge_requires_disjoint_assignments_and_unmodified_results(tmp_path):
    plan = plan_value()
    first = host(tmp_path, "first", plan, plan["tasks"][:75])
    second = host(tmp_path, "second", plan, plan["tasks"][75:])
    records = runner.merge_results(plan, [first, second])
    assert len(records) == 153
    with pytest.raises(ValueError, match="완료 task 중복"):
        runner.merge_results(plan, [first, first])
    path = second / "tasks" / "task-075.json"
    bad = runner.read_json(path)
    bad["result"]["measurement"]["p95_us"] = 5
    path.write_bytes(runner.canonical(bad))
    with pytest.raises(ValueError, match="지문"):
        runner.merge_results(plan, [first, second])


def test_paired_statistics_keep_exact_inputs_and_seed_pairs():
    plan = plan_value()
    records = {}
    for task in plan["tasks"]:
        # seed 수준 공통항은 차분에서 소거되며, BE fixed 효과는 spread에만 7이다.
        metric = 100 + 10*task["seed"]
        metric += 2 if task["arrival"] == "spread" else 0
        metric += 7 if task["arrival"] == "spread" and task["be_mode"] == "fixed" else 0
        metric += 3 if task["candidate"] != runner.DEFAULT else 0
        records[task["task_id"]] = record(task, plan, metric)
    result = runner.summarize(plan, records)
    assert result["production_complete"] == 150
    assert result["compatibility_complete"] == 3
    tables = result["tables"]
    assert {k: len(v) for k, v in tables.items()} == {
        "arms": 50, "spread_minus_burst": 25, "candidate_minus_default": 40,
        "candidate_relative_percent": 40, "be_difference_in_differences": 10}
    for row in tables["be_difference_in_differences"]:
        metric = row["metrics"]["measurement.p95_us"]
        assert metric["seed_values"] == [7, 7, 7]
        assert metric["ci95"] == [7, 7]
        assert len(row["inputs"]) == 3
        assert all(len(ids) == 4 for ids in row["inputs"])
    arm = tables["arms"][0]["metrics"]["measurement.p95_us"]
    assert arm["mean"] == 120
    assert arm["ci95"] == pytest.approx([120-runner.T95_DF2*10/math.sqrt(3),
                                         120+runner.T95_DF2*10/math.sqrt(3)])
    for row in tables["candidate_minus_default"]:
        assert row["metrics"]["measurement.p95_us"]["seed_values"] == [3, 3, 3]
    del records[plan["tasks"][0]["task_id"]]
    with pytest.raises(ValueError, match="미완료"):
        runner.summarize(plan, records)


def test_null_metric_never_replaced_by_zero():
    assert runner.estimate([1, None, 3]) == dict(n=3, valid_n=2, mean=None,
                                                ci95=None, seed_values=[1, None, 3])


def test_real_metric_shape_and_input_pairing():
    plan = plan_value()
    records = {}
    for task in plan["tasks"]:
        saved = record(task, plan)
        saved["result"]["measurement"]["fragment_p95_by_sta_us"] = {
            str(sta): 1 for sta in range(4 if task["composition"] == "vo4_be12" else 12)}
        saved["result"]["event_summary"] = {
            "vo_data_mpdu_count_distribution": {str(task["seed"]): 2}}
        records[task["task_id"]] = saved
    summary = runner.summarize(plan, records)
    arm = summary["tables"]["arms"][0]
    assert arm["metrics"]["event_summary.vo_data_mpdu_count_distribution.1"]["seed_values"] == [2, 0, 0]
    assert not any("fragment_p95_by_sta" in k for k in arm["metrics"])
    records["task-000"]["result"]["epoch_payload_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="짝지은 입력 지문 불일치"):
        runner.summarize(plan, records)


def test_merge_allows_unfinished_assignment_overlap(tmp_path):
    plan = plan_value()
    first = host(tmp_path, "first", plan, plan["tasks"][:2])
    second = host(tmp_path, "second", plan, plan["tasks"][1:3])
    (first / "tasks" / "task-001.json").unlink()
    assert len(runner.merge_results(plan, [first, second])) == 3


def test_merge_validates_raw_sha_then_keeps_only_compact_audit_pointer(tmp_path):
    plan = plan_value()
    directory = host(tmp_path, "large", plan, plan["tasks"][:1])
    path = directory / "tasks" / "task-000.json"
    saved = runner.read_json(path)
    saved["result"]["input_records"] = [dict(epoch_us=n) for n in range(200)]
    saved["result"]["events"] = [dict(kind="data") for _ in range(200)]
    saved["result"]["success_records"] = {"1": [{"success_us": 2}]}
    saved["result"]["measurement"]["fragments"] = [{"enqueue_us": 1}]
    saved["result"]["measurement"]["groups"] = [{"epoch_us": 1}]
    saved["result_sha"] = runner.sha(runner.canonical(saved["result"]))
    path.write_bytes(runner.canonical(saved))
    merged = runner.merge_results(plan, [directory])["task-000"]
    assert merged["source_record"] == dict(path=str(path.resolve()),
                                           file_sha256=runner.sha(path.read_bytes()))
    assert merged["original_result_sha"] == saved["result_sha"]
    assert "input_records" not in merged["result"]
    assert "events" not in merged["result"]
    assert "success_records" not in merged["result"]
    assert "fragments" not in merged["result"]["measurement"]
    assert "groups" not in merged["result"]["measurement"]
    saved["result"]["events"][0]["kind"] = "corrupted"
    path.write_bytes(runner.canonical(saved))
    with pytest.raises(ValueError, match="지문"):
        runner.merge_results(plan, [directory])


class ImmediatePool:
    calls = []

    def __init__(self, max_workers):
        self.workers = max_workers

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def submit(self, function, task):
        self.calls.append(task["task_id"])
        future = Future()
        future.set_result(({"task": task, "fingerprint": "d" * 64,
                            "measurement": {"p95_us": task["seed"]}},
                           dict(started_utc="synthetic", finished_utc="synthetic", wall_s=0,
                                executor_hostname="synthetic")))
        return future


def test_resume_does_not_execute_completed_tasks_and_stop_file(tmp_path, monkeypatch):
    plan = plan_value()
    plan_path = tmp_path / "plan.json"
    runner.immutable_json(plan_path, plan)
    monkeypatch.setattr(runner, "verify_plan_sources", lambda _: None)
    monkeypatch.setattr(runner, "ProcessPoolExecutor", ImmediatePool)
    ImmediatePool.calls = []
    output = tmp_path / "host"
    ids = ",".join(t["task_id"] for t in plan["tasks"][:3])
    status = runner.run_tasks(plan_path, output, ids, workers=2, host_id="local")
    assert status["completed"] == 3
    assert len(ImmediatePool.calls) == 3
    runner.run_tasks(plan_path, output, ids, workers=2, host_id="local")
    assert len(ImmediatePool.calls) == 3
    with pytest.raises(ValueError, match="불일치"):
        runner.run_tasks(plan_path, output, "task-000", host_id="local")
    stop = tmp_path / "STOP"
    stop.touch()
    status = runner.run_tasks(plan_path, tmp_path / "stopped", "task-003", stop_file=stop)
    assert status == dict(completed=0, assigned=1, stopped=True)
    assert len(ImmediatePool.calls) == 3
    assert not (output / "run.lock").exists()


def test_failure_stops_new_scheduling_and_keeps_successful_inflight_result(tmp_path, monkeypatch):
    plan = plan_value()
    plan_path = tmp_path / "plan.json"
    runner.immutable_json(plan_path, plan)
    monkeypatch.setattr(runner, "verify_plan_sources", lambda _: None)

    class FailingPool(ImmediatePool):
        calls = []

        def submit(self, function, task):
            future = super().submit(function, task)
            if task["task_id"] == "task-000":
                future = Future()
                future.set_exception(RuntimeError("synthetic failure"))
            return future

    monkeypatch.setattr(runner, "ProcessPoolExecutor", FailingPool)
    output = tmp_path / "host"
    with pytest.raises(RuntimeError, match="신규 예약 중단"):
        runner.run_tasks(plan_path, output, "task-000,task-001,task-002", workers=2)
    assert FailingPool.calls == ["task-000", "task-001"]
    assert (output / "tasks" / "task-001.json").exists()
    assert not (output / "tasks" / "task-000.json").exists()
    assert not (output / "run.lock").exists()
