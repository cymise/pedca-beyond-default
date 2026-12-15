"""결정 32 실행 계획의 선택·경계·재개를 계산 없이 검증한다."""

from concurrent.futures import Future

import pytest

from experiments import s3_spread as spread


def _phase_kpi(p95):
    return dict(worst_vo_p95_us=p95, be_txops=0, be_txops_sta=0, be_txops_ap=0,
                vo_drops_retry=0, vo_drops_lifetime=0)


def _result(task):
    labels = spread.phase_labels(task["scenario"])
    events = {label: {"be": {role: dict.fromkeys(spread.BE_EVENT_FIELDS, 0) for role in ("sta", "ap")}}
              for label in labels}
    return dict(task=task, scenario=task["scenario"], policy=task["policy"], seed=task["seed"],
                episode_us=spread.EPISODE_US, window_us=spread.WINDOW_US, fingerprint="1" * 64,
                input_sha256="2" * 64, epoch_payload_sha256="3" * 64,
                phase_kpi={label: _phase_kpi(11) for label in labels},
                phase_events=events,
                group_diagnostics={field: 0 for field in spread.GROUP_FIELDS},
                window_vo_samples=[{str(i): [10] for i in range(1, 13)} for _ in range(18)], decisions=[])


class _InlinePool:
    """프로세스 실행 대신 작업자 결과를 즉시 전달한다."""

    def __init__(self, max_workers):
        self.max_workers = max_workers

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def submit(self, function, task):
        future = Future()
        future.set_result(function(task))
        return future


def _plan():
    return dict(
        selection_tasks=spread.stage_tasks("selection"), git_commit="b" * 40, source_sha={},
        static_reference=dict(p2_by_composition={c: spread.CANDIDATES[0] for c in spread.COMPOSITIONS},
                              static_reference_mean_us={c: 10 for c in spread.COMPOSITIONS}),
    )


def test_static_p95_uses_ack_window_and_includes_queued_before_warmup():
    task = dict(composition="vo4_be12", task_id="static")
    rows = [{"enqueue_us": 0, "success_us": 999_999},
            {"enqueue_us": 999_900, "success_us": 1_000_000}]
    result = {"success_records": {str(i): rows for i in range(1, 5)}}
    assert spread.completion_static_p95(task, result) == 100
    del result["success_records"]["4"]
    with pytest.raises(ValueError, match="모집단"):
        spread.completion_static_p95(task, result)


def test_selection_uses_seed_max_before_mean_and_stable_candidate_order():
    plan = _plan()
    rows = {}
    for task in plan["selection_tasks"]:
        result = _result(task)
        values = (12, 12, 12)
        if task["policy"] == spread.CANDIDATES[0]:
            values = (13, 10, 10) if task["seed"] == 1 else (10, 13, 10)
        for label, value in zip(spread.phase_labels(task["scenario"]), values):
            result["phase_kpi"][label] = _phase_kpi(value)
        rows[task["scenario"], task["policy"], task["seed"]] = result
    chosen = spread.choose_p1star(rows, plan["static_reference"])
    assert set(chosen["p1star_by_scenario"].values()) == {spread.CANDIDATES[1]}
    assert chosen["p1star_scores"]["S3a"][spread.CANDIDATES[0]] == pytest.approx(0.3)


def test_identical_s3b_parameters_keep_ten_distinct_policy_tasks():
    static = _plan()["static_reference"]
    selection = {**static, "p1star_by_scenario": {s: spread.CANDIDATES[0]
                                                for s in spread.PHASE_COMPOSITIONS}}
    tasks = spread.stage_tasks("evaluation", selection)
    assert len(tasks) == 20
    for seed in range(14, 19):
        p1, p2 = [task for task in tasks if task["scenario"] == "S3b" and task["seed"] == seed]
        assert p1["task_id"] != p2["task_id"]
        assert (p1["policy"], p2["policy"]) == ("P1star", "P2")
        assert p1["schedule"] == p2["schedule"]


def test_runner_resume_honors_stop_and_rejects_tampered_result(tmp_path, monkeypatch):
    plan = _plan()
    calls = []
    stop = tmp_path / "stop"

    def worker(task):
        calls.append(task["task_id"])
        stop.touch()
        return _result(task), {}

    monkeypatch.setattr(spread, "ProcessPoolExecutor", _InlinePool)
    monkeypatch.setattr(spread, "verify_sources", lambda _: None)
    monkeypatch.setattr(spread, "worker", worker)
    with pytest.raises(ValueError, match="1–8"):
        spread.run_tasks(plan, tmp_path, "selection", 9)
    assert spread.run_tasks(plan, tmp_path, "selection", 2, stop_file=stop) == 1
    with pytest.raises(ValueError, match="누락"):
        spread.freeze_evaluation(plan, tmp_path)
    stop.unlink()
    assert spread.run_tasks(plan, tmp_path, "selection", 2) == 30
    assert len(calls) == len(set(calls)) == 30
    assert spread.run_tasks(plan, tmp_path, "selection", 1) == 30
    evaluation = spread.freeze_evaluation(plan, tmp_path)
    assert len(evaluation["selection_records"]) == 30
    path = spread.task_path(tmp_path, calls[0])
    record = spread.read_json(path)
    record["result"]["fingerprint"] = "4" * 64
    path.write_bytes(spread.canonical(record))
    with pytest.raises(ValueError, match="지문"):
        spread.run_tasks(plan, tmp_path, "selection", 1)


def test_policy_pairing_and_gate_boundaries():
    first = _result(spread.stage_tasks("selection")[0])
    second = _result(spread.stage_tasks("selection")[3])
    seen = {}
    spread.check_pair(seen, first)
    second["input_sha256"] = "4" * 64
    with pytest.raises(ValueError, match="동일 입력"):
        spread.check_pair(seen, second)
    assert spread.phase_summary([_phase_kpi(11)] * 5, [_phase_kpi(10)] * 5)[
        "gate_numeric_conditions_met"]
    assert not spread.phase_summary([_phase_kpi(n) for n in (1, 1, 11, 21, 21)],
                                    [_phase_kpi(10)] * 5)["gate_numeric_conditions_met"]
    assert spread.phase_summary([_phase_kpi(11)] * 5, [_phase_kpi(10)] * 5)[
        "be"]["be_txops"]["relative_change_pct"] is None


def test_frozen_evaluation_summary_and_sidecar(tmp_path, monkeypatch):
    plan = _plan()
    selection_dir = tmp_path / "selection"
    evaluation_dir = tmp_path / "evaluation"
    evaluation_path = tmp_path / "evaluation_plan.json"

    def worker(task):
        row = _result(task)
        if task["policy"] == "P2":
            for label in row["phase_kpi"]:
                row["phase_kpi"][label] = _phase_kpi(10)
        if task["policy"] == "P1star":
            for phase in row["phase_events"].values():
                phase["be"]["ap"]["data_attempt_airtime_us"] = 5
        return row, {}

    monkeypatch.setattr(spread, "ProcessPoolExecutor", _InlinePool)
    monkeypatch.setattr(spread, "verify_sources", lambda _: None)
    monkeypatch.setattr(spread, "worker", worker)
    assert spread.run_tasks(plan, selection_dir, "selection", 2) == 30
    evaluation = spread.freeze_evaluation(plan, selection_dir)
    spread.immutable_json(evaluation_path, evaluation)
    receipt = spread.evaluation_receipt(evaluation_path)
    spread.immutable_json(receipt, {"sha256": spread.digest(evaluation)})
    assert spread.load_evaluation(evaluation_path, plan) == evaluation

    assert spread.run_tasks(plan, evaluation_dir, "evaluation", 2, evaluation) == 20
    summary = spread.summarize_evaluation(plan, evaluation, evaluation_dir)
    assert len(summary["evaluation_records"]) == 20
    assert not summary["gate_applicable"]
    for result in summary["scenarios"].values():
        assert result["gate_numeric_conditions_met"]
        assert result["max_phase_regret_pct"]["P1star"]["mean"] == pytest.approx(10)
        assert result["max_phase_regret_pct"]["P2"]["mean"] == 0
        assert result["transition_worst_sta_p95_us"]["P2"]["6"]["mean"] == 10
        assert result["group_diagnostics"]["P2"]["unfinished_fragments"]["seed_values"] == [0] * 5
        for phase in result["phases"].values():
            airtime = phase["be_events"]["ap"]["data_attempt_airtime_us"]
            assert airtime["paired_delta"]["mean"] == 5
            assert airtime["relative_change_pct"] is None

    receipt.write_bytes(spread.canonical({"sha256": "0" * 64}))
    with pytest.raises(ValueError, match="SHA"):
        spread.load_evaluation(evaluation_path, plan)
