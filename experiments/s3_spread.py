"""16,000 B 분산 S3의 원자료 재집계, 후보 선택, 독립 평가."""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import socket
from statistics import mean
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from experiments import burst_spread as prior
from experiments import rerun_chain as rc
from experiments.burst_spread import canonical, immutable_json, read_json, sha
from experiments.s3_stage1 import (
    COMPOSITIONS, PHASE_COMPOSITIONS, ci, parameter_changes, phase_labels,
    relative, transition_p95,
)
from pedca_sim.harness.kpi import worst_sta_percentile

FORMAT = 1
CANDIDATES = prior.CANDIDATES
SELECTION_SEEDS = prior.SEEDS
EVAL_SEEDS = tuple(range(14, 19))
POLICIES = ("P1star", "P2")
EPISODE_US = 18_000_000
WINDOW_US = 1_000_000
WARMUP_US = WINDOW_US
GATE_THRESHOLD_PCT = 10
PRIOR_COMMIT = "dd7dc7d9a8f824c771bcba1c4d790f6e649ddb3b"
PRIOR_PLAN_SHA = "a4331d80f09dc36ac3292c53f3d57baa173774f518231492430b70e7862c7de7"
#: 표준 타이밍 재실행(결정 127 D4 (가)) — 정적 참조를 새 체인의 burst_spread 실행에서 만든 표시. 이 표시가 있으면
#: 위 두 옛 계보 상수 대신 `prepare-static --prior-plan-sha/--prior-commit`으로 고정한 새 계보를 쓴다.
RERUN_CHAIN_LINEAGE = "rerun_chain"
SOURCE_EXTRAS = ("s3_stage1.py", "s3_spread.py", "s3_spread_measure.py", "s3_spread_audit.py")
BE_FIELDS = ("be_txops", "be_txops_sta", "be_txops_ap")
BE_EVENT_FIELDS = ("data_attempt_airtime_us", "model_success_bytes")
GROUP_FIELDS = ("cohort_full_groups", "completed_groups", "unfinished_groups", "unfinished_fragments",
                "partial_groups", "partial_unenqueued_fragments", "worst_sta_group_completion_p95_us")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return sha(canonical(value))


def hex_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def committed_sources(commit, sources):
    for name, expected in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        require(sha(data) == expected, f"커밋 소스 SHA 불일치: {name}")


def source_hashes():
    sources = prior.source_hashes(REPO)
    for filename in SOURCE_EXTRAS:
        name = f"experiments/{filename}"
        sources[name] = sha((REPO / name).read_bytes())
    return sources


def verify_sources(plan):
    require(prior.git("rev-parse", "HEAD") == plan["git_commit"], "고정 커밋이 변경됨")
    require(source_hashes() == plan["source_sha"], "고정 실행 소스가 변경됨")


def static_tasks():
    return [t for t in prior.enumerate_tasks() if not t["legacy"]
            and t["arrival"] == "spread" and t["be_mode"] == "random"]


def static_estimates(records):
    means, epochs, chosen = {}, {}, {}
    for composition in COMPOSITIONS:
        means[composition] = {}
        epochs[composition] = {}
        for candidate in CANDIDATES:
            rows = [r for r in records if (r["task"]["composition"], r["task"]["candidate"])
                    == (composition, candidate)]
            require(sorted(r["task"]["seed"] for r in rows) == list(SELECTION_SEEDS),
                    f"정적 선택 행 누락/중복: {composition}/{candidate}")
            means[composition][candidate] = mean(r["completion_p95_us"] for r in rows)
            epochs[composition][candidate] = mean(r["epoch_p95_us"] for r in rows)
        chosen[composition] = min(CANDIDATES, key=means[composition].get)
    return dict(
        p2_by_composition=chosen,
        static_reference_mean_us={c: means[c][v] for c, v in chosen.items()},
        completion_mean_us=means, epoch_mean_us=epochs,
        epoch_p2_by_composition={c: min(CANDIDATES, key=epochs[c].get) for c in COMPOSITIONS},
    )


def completion_static_p95(task, result):
    count = COMPOSITIONS[task["composition"]][0]
    successes = result["success_records"]
    require(set(successes) == {str(i) for i in range(1, count + 1)},
            f"정적 성공 모집단 불일치: {task['task_id']}")
    values = {}
    for sta, rows in successes.items():
        samples = []
        for row in rows:
            enqueued, ended = row["enqueue_us"], row["success_us"]
            require(type(enqueued) is int and type(ended) is int and 0 <= enqueued <= ended < EPISODE_US,
                    f"정적 성공 시각 불일치: {task['task_id']}")
            if WARMUP_US <= ended:
                samples.append(ended - enqueued)
        values[int(sta)] = samples
    value, _ = worst_sta_percentile(values, 95)
    require(positive(value), f"정적 성공 표본 부족: {task['task_id']}")
    return value


def prepare_static(root, *, prior_plan_sha=None, prior_commit=None):
    """완료된 정적 배치의 필요한 45개 원파일을 하나씩 재집계한다.

    `prior_plan_sha`·`prior_commit`을 주면 표준 타이밍 재실행의 새 체인 계보다(둘 다 주어야 한다) — 옛 승인 상수
    (`PRIOR_PLAN_SHA`·`PRIOR_COMMIT`) 대신 운영자가 새 burst_spread 실행에서 옮겨 적은 값과 맞대고, 결과에
    `prior_lineage`·`simulator_timing`(45개 기록의 타이밍 식별 정보, 하나여야 한다)을 싣는다. 안 주면 옛 동작 그대로."""
    require((prior_plan_sha is None) == (prior_commit is None), "--prior-plan-sha와 --prior-commit은 함께 준다")
    chain = prior_plan_sha is not None
    want_plan, want_commit = (prior_plan_sha, prior_commit) if chain else (PRIOR_PLAN_SHA, PRIOR_COMMIT)
    if chain:
        require(hex_sha(want_plan) and re.fullmatch(r"[0-9a-f]{40}", want_commit or "") is not None,
                "새 체인 계보의 계획 SHA(64자)·커밋(40자) 형식 오류")
    root = Path(root).resolve()
    paths = {key: root / name for key, name in (
        ("plan", "plan.json"), ("summary", "summary.json"),
        ("audit", "independent_audit.json"), ("completed", "COMPLETED.json"))}
    # 완료 표식과 독립 감사의 포맷에는 공백이 있으므로 원문 바이트 SHA를 쓴다.
    data = {key: path.read_bytes() for key, path in paths.items()}
    hashes = {key: sha(value) for key, value in data.items()}
    old_plan = prior.load_plan(paths["plan"])
    summary, audit, completed = (json.loads(data[key]) for key in ("summary", "audit", "completed"))
    require(hashes["plan"] == want_plan and old_plan["git_commit"] == want_commit,
            "승인된 정적 실행 계획/커밋과 불일치")
    require(all(completed[f"{key}_sha256"] == hashes[key] for key in ("plan", "summary", "audit")),
            "정적 완료 표식 SHA 불일치")
    require(completed["production"] == 150 and completed["compatibility"] == 3
            and summary["plan_sha"] == hashes["plan"] and summary["production_complete"] == 150
            and summary["compatibility_complete"] == 3 and audit["status"] == "PASS"
            and audit["tasks_audited"] == 153 and audit["plan_sha256"] == hashes["plan"]
            and audit["summary_sha256"] == hashes["summary"], "정적 완료/감사 범위 불일치")
    committed_sources(want_commit, old_plan["source_sha"])
    require(prior.source_hashes(REPO) == old_plan["source_sha"], "정적 실행 소스와 현재 공통 소스 불일치")
    compact = {row["task"]["task_id"]: row for row in summary["records"]}
    require(len(summary["records"]) == len(compact) == 150, "정적 요약 task 누락/중복")
    directories = ("mini-main", "mini-compat", "incoming/laptop-pilot", "incoming/laptop-aux")
    records, identities = [], set()
    for task in static_tasks():
        task_id = task["task_id"]
        row = compact[task_id]
        matches = [root / d / "tasks" / f"{task_id}.json" for d in directories
                   if (root / d / "tasks" / f"{task_id}.json").exists()]
        require(len(matches) == 1, f"정적 원자료 누락/중복: {task_id}")
        path, = matches
        raw = path.read_bytes()
        file_sha = sha(raw)
        pointer = row["source_record"]
        require(file_sha == pointer["file_sha256"], f"정적 원파일 SHA 불일치: {task_id}")
        record = json.loads(raw)
        require(canonical(record) == raw, f"정적 원파일 비정규 JSON: {task_id}")
        del raw
        prior.validate_completion(record, task, hashes["plan"])
        result = record["result"]
        require(prior.compact_record(record, pointer) == row,
                f"정적 요약/원기록 불일치: {task_id}")
        epoch = result["measurement"]["worst_sta_fragment_p95_us"]
        require(positive(epoch), f"정적 epoch 표본 부족: {task_id}")
        identity = rc.timing_identity(result.get("config_summary"))
        identities.add(digest(identity))
        records.append(dict(task=task, path=path.relative_to(root).as_posix(), file_sha=file_sha,
                            result_sha=record["result_sha"], epoch_p95_us=epoch,
                            completion_p95_us=completion_static_p95(task, result)))
        del record, result
    lineage = {}
    if chain:
        require(len(identities) == 1, "정적 45개 기록의 시뮬레이터 타이밍이 섞였다")
        lineage = dict(prior_lineage=RERUN_CHAIN_LINEAGE, simulator_timing=identity)
    return dict(format=FORMAT, prior_git_commit=want_commit,
                prior_source_sha=old_plan["source_sha"], records=records,
                **{f"prior_{key}_sha": value for key, value in hashes.items()},
                **static_estimates(records), **lineage)


def prior_pins_ok(value):
    """정적 참조의 이전 계보: 옛 승인 상수이거나, 새 체인 표시(`prior_lineage`)와 타이밍 식별 정보가 있는 새 계보."""
    if "prior_lineage" not in value:
        return (value["prior_git_commit"] == PRIOR_COMMIT and value["prior_plan_sha"] == PRIOR_PLAN_SHA
                and "simulator_timing" not in value)
    return (value["prior_lineage"] == RERUN_CHAIN_LINEAGE and isinstance(value.get("simulator_timing"), dict)
            and re.fullmatch(r"[0-9a-f]{40}", str(value["prior_git_commit"])) is not None
            and hex_sha(value["prior_plan_sha"]))


def validate_static(value):
    records = value["records"]
    require(value["format"] == FORMAT and prior_pins_ok(value)
            and all(hex_sha(value[f"prior_{key}_sha"]) for key in ("summary", "audit", "completed"))
            and value["prior_source_sha"] == prior.source_hashes(REPO)
            and [r["task"] for r in records] == static_tasks(),
            "정적 참조 계보 또는 45행이 불일치")
    for row in records:
        require(hex_sha(row["file_sha"]) and hex_sha(row["result_sha"])
                and positive(row["completion_p95_us"]) and positive(row["epoch_p95_us"]),
                f"정적 참조 행 오류: {row['task']['task_id']}")
    require(all(value[k] == v for k, v in static_estimates(records).items()),
            "정적 참조 선택 재계산 불일치")


def design():
    return dict(payload_bytes=16_000, spread_us=909, be_random_txop_us=[1500, 5000],
                phase_boundaries_us=[0, 6_000_000, 12_000_000, EPISODE_US],
                window_us=WINDOW_US, warmup_us=WARMUP_US, selection_seeds=list(SELECTION_SEEDS),
                evaluation_seeds=list(EVAL_SEEDS), candidates=list(CANDIDATES),
                phase_compositions={s: list(c) for s, c in PHASE_COMPOSITIONS.items()},
                gate_threshold_pct=GATE_THRESHOLD_PCT, gate_ci95_lower_gt_us=0,
                gate_absolute_threshold_ms=None, gate_primary_payload_bytes=160, t_critical_95=2.776)


def stage_tasks(stage, selection=None):
    require(stage in ("selection", "evaluation"), "지원하지 않는 실험 단계")
    tasks = []
    policies, seeds = (CANDIDATES, SELECTION_SEEDS) if stage == "selection" else (POLICIES, EVAL_SEEDS)
    for scenario, compositions in PHASE_COMPOSITIONS.items():
        for policy in policies:
            if stage == "selection":
                schedule = [policy] * 3
            elif policy == "P1star":
                schedule = [selection["p1star_by_scenario"][scenario]] * 3
            else:
                schedule = [selection["p2_by_composition"][c] for c in compositions]
            for seed in seeds:
                tasks.append(dict(task_id=f"{stage}-{len(tasks):03d}", stage=stage,
                                  scenario=scenario, seed=seed, policy=policy, schedule=schedule,
                                  episode_us=EPISODE_US, warmup_us=WARMUP_US))
    return tasks


def create_plan(static_reference):
    validate_static(static_reference)
    sources = source_hashes()
    commit = prior.git("rev-parse", "HEAD")
    committed_sources(commit, sources)
    return dict(format=FORMAT, experiment="s3_spread", git_commit=commit, source_sha=sources,
                static_reference_sha=digest(static_reference), static_reference=static_reference,
                design=design(), selection_tasks=stage_tasks("selection"))


def load_plan(path):
    value = read_json(path)
    require(value["format"] == FORMAT and value["experiment"] == "s3_spread"
            and value["design"] == design() and value["selection_tasks"] == stage_tasks("selection")
            and value["static_reference_sha"] == digest(value["static_reference"]), "실행 계획 불일치")
    verify_sources(value)
    validate_static(value["static_reference"])
    return value


def task_path(output, task_id):
    return Path(output) / "tasks" / f"{task_id}.json"


def manifest_value(plan, stage, tasks, eval_plan, hostname):
    return dict(format=FORMAT, stage=stage, hostname=hostname, git_commit=plan["git_commit"],
                plan_sha=digest(plan), eval_plan_sha=digest(eval_plan) if eval_plan is not None else None,
                source_sha=plan["source_sha"], task_ids=[t["task_id"] for t in tasks])


def validate_record(record, task, manifest):
    result = record["result"]
    key = task["task_id"]
    require(record["format"] == FORMAT and record["status"] == "complete"
            and record["task"] == task and record["plan_sha"] == manifest["plan_sha"]
            and record["eval_plan_sha"] == manifest["eval_plan_sha"]
            and record["result_sha"] == digest(result) and result["task"] == task
            and hex_sha(result["fingerprint"]) and hex_sha(result["input_sha256"])
            and hex_sha(result["epoch_payload_sha256"])
            and (result["scenario"], result["policy"], result["seed"], result["episode_us"], result["window_us"])
            == (task["scenario"], task["policy"], task["seed"], EPISODE_US, WINDOW_US),
            f"완료 기록 지문/설정 불일치: {key}")
    labels = phase_labels(task["scenario"])
    require(set(result["phase_kpi"]) == set(labels)
            and len(result["window_vo_samples"]) == EPISODE_US // WINDOW_US
            and all(positive(result["phase_kpi"][label]["worst_vo_p95_us"]) for label in labels),
            f"구간 측정 불일치: {key}")
    return result


def read_stage(output, manifest, tasks, complete):
    paths = {p.stem for p in (Path(output) / "tasks").glob("*.json")}
    expected = set(manifest["task_ids"])
    require(paths <= expected and (not complete or paths == expected), "실행 기록 누락/범위 밖 task")
    results, files, paired = {}, {}, {}
    for task in tasks:
        key = task["task_id"]
        if key in paths:
            path = task_path(output, key)
            raw = path.read_bytes()
            record = json.loads(raw)
            require(canonical(record) == raw, f"완료 기록 비정규 JSON: {key}")
            result = validate_record(record, task, manifest)
            check_pair(paired, result)
            files[key] = sha(raw)
            del raw
            # 원파일은 한 개씩 검증하고 선택·요약에 필요한 필드만 유지한다.
            fields = ("scenario", "phase_kpi", "window_vo_samples", "decisions", "fingerprint",
                      "phase_events", "group_diagnostics")
            results[task["scenario"], task["policy"], task["seed"]] = {k: result[k] for k in fields}
    return results, files, paired


def check_pair(paired, result):
    task = result["task"]
    key = (task["scenario"], task["seed"])
    signature = result["input_sha256"], result["epoch_payload_sha256"]
    require(paired.setdefault(key, signature) == signature, f"정책 간 동일 입력 불일치: {key}")


@contextmanager
def stage_lock(output):
    lock = Path(output) / "run.lock"
    try:
        with lock.open("x") as handle:
            handle.write(f"{os.getpid()}\n")
    except FileExistsError as exc:
        raise ValueError(f"동시 실행 또는 이전 실행 잠금(PID 확인 필요): {lock}") from exc
    try:
        yield
    finally:
        lock.unlink()


def worker(task):
    current = os.nice(0)
    if current < 10:
        os.nice(10 - current)
    from experiments.s3_spread_measure import run_one
    started = datetime.now(timezone.utc).isoformat()
    began = time.monotonic()
    result = run_one(task)
    return result, dict(started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(),
                        wall_s=time.monotonic() - began, executor_hostname=socket.gethostname())


def run_tasks(plan, output, stage, workers, eval_plan=None, stop_file=None):
    require(type(workers) is int and 1 <= workers <= 8, "workers는 1–8만 허용")
    tasks = plan["selection_tasks"] if stage == "selection" else eval_plan["evaluation_tasks"]
    verify_sources(plan)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest = manifest_value(plan, stage, tasks, eval_plan, socket.gethostname())
    with stage_lock(output):
        immutable_json(output / "manifest.json", manifest)
        _, files, paired = read_stage(output, manifest, tasks, complete=False)
        pending = [t for t in tasks if t["task_id"] not in files]
        completed = len(files)
        if not pending:
            return completed
        iterator = iter(pending)
        exhausted, active, errors = False, {}, []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            while active or not exhausted:
                while len(active) < workers and not exhausted:
                    task = None if stop_file and Path(stop_file).exists() else next(iterator, None)
                    if task is None:
                        exhausted = True
                        break
                    verify_sources(plan)
                    active[pool.submit(worker, task)] = task
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    task = active.pop(future)
                    try:
                        result, runtime = future.result()
                        verify_sources(plan)
                        record = dict(format=FORMAT, status="complete", task=task,
                                      plan_sha=manifest["plan_sha"], eval_plan_sha=manifest["eval_plan_sha"],
                                      result=result, result_sha=digest(result), runtime=runtime)
                        validate_record(record, task, manifest)
                        check_pair(paired, result)
                        immutable_json(task_path(output, task["task_id"]), record)
                        completed += 1
                        print(f"{completed}/{len(tasks)} {task['task_id']}", flush=True)
                    except Exception as exc:
                        errors.append(f"{task['task_id']}: {exc!r}")
                        exhausted = True
            if errors:
                raise RuntimeError(f"작업 실패, 추가 배정 중단: {errors}")
        return completed


def p95(result, label):
    return result["phase_kpi"][label]["worst_vo_p95_us"]


def choose_p1star(rows, static_reference):
    refs = static_reference["static_reference_mean_us"]
    scores, selected = {}, {}
    for scenario, compositions in PHASE_COMPOSITIONS.items():
        labels = phase_labels(scenario)
        scores[scenario] = {
            candidate: mean(
                max(p95(rows[scenario, candidate, seed], label) / refs[comp] - 1
                    for label, comp in zip(labels, compositions))
                for seed in SELECTION_SEEDS
            ) for candidate in CANDIDATES
        }
        selected[scenario] = min(CANDIDATES, key=scores[scenario].get)
    return dict(p2_by_composition=static_reference["p2_by_composition"],
                static_reference_mean_us=refs, p1star_by_scenario=selected, p1star_scores=scores)


def read_manifest(output, plan, stage, tasks, eval_plan=None):
    require(not (Path(output) / "run.lock").exists(), "완료 검증 중 실행 잠금 존재")
    manifest = read_json(Path(output) / "manifest.json")
    require(manifest == manifest_value(plan, stage, tasks, eval_plan, manifest["hostname"]),
            "실행 manifest 계보 불일치")
    return manifest


def evaluation_plan_value(plan, selection, manifest_sha, files):
    return dict(format=FORMAT, experiment="s3_spread_evaluation", git_commit=plan["git_commit"],
                plan_sha=digest(plan), selection_manifest_sha=manifest_sha, selection_records=files,
                selection=selection, evaluation_tasks=stage_tasks("evaluation", selection),
                comparisons=[dict(scenario=s, phase=p, candidate="P1star", reference="P2")
                             for s in PHASE_COMPOSITIONS for p in phase_labels(s)])


def freeze_evaluation(plan, output):
    tasks = plan["selection_tasks"]
    manifest = read_manifest(output, plan, "selection", tasks)
    rows, files, _ = read_stage(output, manifest, tasks, complete=True)
    selection = choose_p1star(rows, plan["static_reference"])
    return evaluation_plan_value(plan, selection, digest(manifest), files)


def evaluation_receipt(path):
    return path.with_name(f"{path.name}.sha256.json")


def load_evaluation(path, plan):
    value = read_json(path)
    require(read_json(evaluation_receipt(path)) == {"sha256": digest(value)}, "고정 평가 계획 SHA 불일치")
    selection = value["selection"]
    static = plan["static_reference"]
    files = value["selection_records"]
    require(set(files) == {t["task_id"] for t in plan["selection_tasks"]}
            and all(hex_sha(v) for v in files.values()) and hex_sha(value["selection_manifest_sha"])
            and selection["p2_by_composition"] == static["p2_by_composition"]
            and selection["static_reference_mean_us"] == static["static_reference_mean_us"],
            "평가 계획 선택 계보 불일치")
    scores = selection["p1star_scores"]
    require(set(scores) == set(PHASE_COMPOSITIONS)
            and all(set(v) == set(CANDIDATES) and all(type(x) in (int, float) and math.isfinite(x)
                    for x in v.values()) for v in scores.values())
            and selection["p1star_by_scenario"] == {s: min(CANDIDATES, key=v.get) for s, v in scores.items()}
            and value == evaluation_plan_value(plan, selection, value["selection_manifest_sha"], files),
            "고정 평가 계획 불일치")
    return value


def paired_cost(first, second):
    return dict(P1star=ci(first), P2=ci(second),
                paired_delta=ci(a - b for a, b in zip(first, second)),
                relative_change_pct=relative(first, second))


def phase_summary(p1, p2):
    values = [[row["worst_vo_p95_us"] for row in policy] for policy in (p1, p2)]
    first, second = values
    delta = ci(a - b for a, b in zip(first, second))
    percent = relative(first, second)
    be = {}
    for field in BE_FIELDS:
        a, b = ([row[field] for row in policy] for policy in (p1, p2))
        be[field] = paired_cost(a, b)
    drops = {name: sum(k["vo_drops_retry"] + k["vo_drops_lifetime"] for k in rows)
             for name, rows in zip(POLICIES, (p1, p2))}
    return dict(p1star_p95_us=ci(first), p2_p95_us=ci(second), paired_delta_us=delta,
                relative_regret_pct=percent,
                gate_numeric_conditions_met=percent >= GATE_THRESHOLD_PCT and delta["ci95_low"] > 0,
                be=be, vo_drops=drops)


def phase_be_events(policies, label):
    result = {}
    for role in ("sta", "ap"):
        result[role] = {}
        for field in BE_EVENT_FIELDS:
            p1, p2 = ([row["phase_events"][label]["be"][role][field] for row in policies[policy]]
                      for policy in POLICIES)
            result[role][field] = paired_cost(p1, p2)
    return result


def group_summary(records):
    values = {field: [row["group_diagnostics"][field] for row in records] for field in GROUP_FIELDS}
    return {field: dict(seed_values=samples, estimate=None if None in samples else ci(samples))
            for field, samples in values.items()}


def summarize_evaluation(plan, eval_plan, output):
    tasks = eval_plan["evaluation_tasks"]
    manifest = read_manifest(output, plan, "evaluation", tasks, eval_plan)
    rows, files, _ = read_stage(output, manifest, tasks, complete=True)
    scenarios = {}
    for scenario in PHASE_COMPOSITIONS:
        labels = phase_labels(scenario)
        policies = {p: [rows[scenario, p, seed] for seed in EVAL_SEEDS] for p in POLICIES}
        refs = policies["P2"]
        phases = {label: phase_summary(
            [r["phase_kpi"][label] for r in policies["P1star"]],
            [r["phase_kpi"][label] for r in refs]) for label in labels}
        for label, phase in phases.items():
            phase["be_events"] = phase_be_events(policies, label)
        maximum, average, transitions, changes = {}, {}, {}, {}
        for policy, records in policies.items():
            regret = [[100 * (p95(row, label) / p95(ref, label) - 1) for label in labels]
                      for row, ref in zip(records, refs)]
            maximum[policy] = ci(max(values) for values in regret)
            average[policy] = ci(mean(values) for values in regret)
            transitions[policy] = {}
            for boundary in (6, 12):
                values = [transition_p95(row, boundary) for row in records]
                transitions[policy][str(boundary)] = None if None in values else ci(values)
            changes[policy] = [parameter_changes(row["decisions"]) for row in records]
        scenarios[scenario] = dict(
            phases=phases, max_phase_regret_pct=maximum, mean_phase_regret_pct=average,
            transition_worst_sta_p95_us=transitions, policy_changes=changes,
            group_diagnostics={policy: group_summary(records) for policy, records in policies.items()},
            gate_numeric_conditions_met=any(p["gate_numeric_conditions_met"] for p in phases.values()),
        )
    return dict(format=FORMAT, plan_sha=digest(plan), eval_plan_sha=digest(eval_plan),
                evaluation_manifest_sha=digest(manifest), evaluation_records=files, scenarios=scenarios,
                gate_primary_payload_bytes=160, gate_applicable=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    static = commands.add_parser("prepare-static")
    static.add_argument("--prior-root", type=Path, required=True)
    static.add_argument("--prior-plan-sha", help="새 체인 burst_spread plan.json SHA(표준 타이밍 재실행, --prior-commit과 함께)")
    static.add_argument("--prior-commit", help="새 체인 burst_spread 계획의 git_commit(40자)")
    plan = commands.add_parser("plan")
    plan.add_argument("--static-reference", type=Path, required=True)
    run = commands.add_parser("run")
    run.add_argument("--stage", choices=("selection", "evaluation"), required=True)
    run.add_argument("--workers", type=int, default=6)
    run.add_argument("--stop-file", type=Path)
    run.add_argument("--eval-plan", type=Path)
    freeze = commands.add_parser("freeze-eval")
    freeze.add_argument("--selection-dir", type=Path, required=True)
    summary = commands.add_parser("summarize")
    summary.add_argument("--eval-plan", type=Path, required=True)
    summary.add_argument("--evaluation-dir", type=Path, required=True)
    for command in (run, freeze, summary):
        command.add_argument("--plan", type=Path, required=True)
    for command in (static, plan, run, freeze, summary):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare-static":
            result = prepare_static(args.prior_root, prior_plan_sha=args.prior_plan_sha,
                                    prior_commit=args.prior_commit)
        elif args.command == "plan":
            result = create_plan(read_json(args.static_reference))
        else:
            plan_value = load_plan(args.plan)
            if args.command == "freeze-eval":
                result = freeze_evaluation(plan_value, args.selection_dir)
            elif args.command == "run":
                require((args.stage == "evaluation") == (args.eval_plan is not None),
                        "평가 실행에만 --eval-plan 필수")
                evaluation = load_evaluation(args.eval_plan, plan_value) if args.eval_plan else None
                completed = run_tasks(plan_value, args.output, args.stage, args.workers, evaluation, args.stop_file)
                print(f"완료 기록: {completed}", flush=True)
                return 0
            else:
                evaluation = load_evaluation(args.eval_plan, plan_value)
                result = summarize_evaluation(plan_value, evaluation, args.evaluation_dir)
        immutable_json(args.output, result)
        if args.command == "freeze-eval":
            immutable_json(evaluation_receipt(args.output), {"sha256": digest(result)})
        print(digest(result))
    except (KeyError, ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
