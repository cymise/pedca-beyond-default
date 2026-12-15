"""승인된 burst/spread 대조 실험의 불변 계획·분산 실행·짝지은 통계.

원시 측정은 burst_spread_measure.run_one에 맡긴다. 호스트별 디렉터리는 서로
독립적이며 summarize가 계획·할당·완료 지문을 검증하여 합친다.
"""
from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
from statistics import mean, stdev
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
COMPOSITIONS = ("vo4_be12", "vo12_be12", "vo12_be0")
CANDIDATES = ("a2_cw7-7_ds0_p1_q2", "a2_cw1-3_ds0_p4_q1",
              "a2_cw3-7_ds0_p4_q1", "a2_cw7-7_ds0_p4_q1", "a1_cw3-7_ds0_p4_q1")
DEFAULT = CANDIDATES[0]
SEEDS = (1, 2, 3)
# Student t(df=2), 양측 95% 구간. 세 독립 seed의 평균과 짝지은 차이에 적용한다.
T95_DF2 = 4.302652729911275


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def read_json(path):
    data = Path(path).read_bytes()
    value = json.loads(data)
    if canonical(value) != data:
        raise ValueError(f"비정규 JSON: {path}")
    return value


def immutable_json(path, value):
    """완전히 쓴 임시 파일을 배타적으로 연결하여 기존 기록을 덮어쓰지 않는다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if read_json(path) != value:
            raise ValueError(f"기존 기록 불일치: {path}")
        return
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(canonical(value))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            if read_json(path) != value:
                raise ValueError(f"동시 기록 불일치: {path}")
    finally:
        tmp.unlink(missing_ok=True)


def enumerate_tasks():
    tasks = []
    for composition in COMPOSITIONS:
        for arrival in ("burst", "spread"):
            for be_mode in (("random",) if composition == "vo12_be0" else ("random", "fixed")):
                for candidate in CANDIDATES:
                    for seed in SEEDS:
                        tasks.append(dict(composition=composition, arrival=arrival,
                                          be_mode=be_mode, candidate=candidate, seed=seed, legacy=False))
    for composition in COMPOSITIONS:
        tasks.append(dict(composition=composition, arrival="burst", be_mode="random",
                          candidate=DEFAULT, seed=1, legacy=True))
    for index, task in enumerate(tasks):
        task["episode_us"] = 18_000_000
        task["warmup_us"] = 1_000_000
        task["task_key"] = sha(canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def source_hashes(repo=REPO):
    # 결과 디렉터리의 감사 스크립트는 실행 소스가 아니다.
    files = sorted((repo / "pedca_sim").rglob("*.py"))
    files += [repo / "experiments" / name for name in
              ("burst_spread.py", "burst_spread_inputs.py", "burst_spread_measure.py")]
    return {p.relative_to(repo).as_posix(): sha(p.read_bytes()) for p in files}


def git(*args):
    return subprocess.run(("git", *args), cwd=REPO, check=True,
                          capture_output=True).stdout.decode().strip()


def create_plan(path):
    sources = source_hashes()
    commit = git("rev-parse", "HEAD")
    for name, digest in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        if sha(data) != digest:
            raise ValueError(f"실행 전 소스 커밋 필요: {name}")
    tasks = enumerate_tasks()
    value = dict(format=1, experiment="burst_spread", git_commit=commit,
                 source_sha=sources, tasks=tasks,
                 pilot_task_ids=[t["task_id"] for t in tasks if not t["legacy"]
                                 and t["candidate"] == DEFAULT and t["seed"] == 1
                                 and t["be_mode"] == "random"],
                 design=dict(production_tasks=150, compatibility_tasks=3,
                             be_random_txop_us=[1500, 5000], be_fixed_txop_us=3250,
                             ci="Student t df=2, two-sided 95%, n=3 seeds",
                             difference="spread minus burst",
                             difference_in_differences="(spread-burst) fixed minus (spread-burst) random"))
    immutable_json(path, value)
    return value


def load_plan(path, verify_sources=False):
    value = read_json(path)
    if value.get("format") != 1 or value.get("tasks") != enumerate_tasks():
        raise ValueError("승인된 153개 계획과 일치하지 않음")
    if not isinstance(value.get("git_commit"), str) or len(value["git_commit"]) != 40:
        raise ValueError("계획에 git commit 누락")
    if not value.get("source_sha"):
        raise ValueError("계획에 source SHA 누락")
    if verify_sources:
        verify_plan_sources(value)
    return value


def verify_plan_sources(plan):
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA 변경: 실행/재개 중단")
    if git("rev-parse", "HEAD") != plan["git_commit"]:
        raise ValueError("계획 git commit 변경: 실행/재개 중단")


def parse_ids(value, plan):
    known = {t["task_id"] for t in plan["tasks"]}
    ids = value.split(",")
    if len(set(ids)) != len(ids) or not ids or not set(ids) <= known:
        raise ValueError("task IDs 중복 또는 알 수 없는 ID")
    return sorted(ids)


def _worker(task):
    # 부모가 이미 nice 10 이상이면 유지하고 작업자만 낮은 우선순위로 실행한다.
    if hasattr(os, "nice"):
        current = os.nice(0)
        if current < 10:
            os.nice(10 - current)
    from experiments.burst_spread_measure import run_one
    started = datetime.now(timezone.utc).isoformat()
    began = time.monotonic()
    result = run_one(task)
    return result, dict(started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(),
                        wall_s=time.monotonic()-began, executor_hostname=socket.gethostname())


def validate_completion(record, task, plan_sha):
    if (record.get("format") != 1 or record.get("task") != task
            or record.get("plan_sha") != plan_sha or record.get("status") != "complete"
            or not isinstance(record.get("result"), dict)
            or record.get("result_sha") != sha(canonical(record["result"]))):
        raise ValueError(f"완료 기록 지문/설정 불일치: {task['task_id']}")
    result = record["result"]
    if (result.get("task") != task
            or not re.fullmatch(r"[0-9a-f]{64}", result.get("fingerprint", ""))):
        raise ValueError(f"측정 결과 task/fingerprint 불일치: {task['task_id']}")


def run_tasks(plan_path, output, task_ids, workers=1, host_id=None, stop_file=None):
    if workers < 1:
        raise ValueError("workers는 1 이상")
    plan = load_plan(plan_path, verify_sources=True)
    plan_sha = sha(canonical(plan))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ids = parse_ids(task_ids, plan)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest = dict(format=1, host_id=host_id or socket.gethostname(),
                    plan_sha=plan_sha, task_ids=ids, source_sha=plan["source_sha"],
                    git_commit=plan["git_commit"])
    immutable_json(output / "manifest.json", manifest)
    # 같은 디렉터리의 동시 재개를 막는다. 강제 종료 뒤에는 운영자가 PID를 확인하고 제거한다.
    lock = output / "run.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise ValueError(f"실행 잠금 존재(PID 확인 필요): {lock}") from exc
    os.write(fd, f"{os.getpid()}\n".encode())
    os.close(fd)
    try:
        pending = []
        for task_id in ids:
            path = output / "tasks" / f"{task_id}.json"
            if path.exists():
                validate_completion(read_json(path), tasks[task_id], plan_sha)
            else:
                pending.append(tasks[task_id])
        completed = len(ids) - len(pending)
        failed = []
        stopped = False
        iterator = iter(pending)
        with ProcessPoolExecutor(max_workers=workers) as pool:
            active = {}
            exhausted = False
            while active or not exhausted:
                while len(active) < workers and not exhausted and not failed:
                    if stop_file and Path(stop_file).exists():
                        stopped, exhausted = True, True
                        break
                    verify_plan_sources(plan)
                    task = next(iterator, None)
                    if task is None:
                        exhausted = True
                        break
                    active[pool.submit(_worker, task)] = task
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    task = active.pop(future)
                    try:
                        result, runtime = future.result()
                        verify_plan_sources(plan)
                        if not isinstance(result, dict):
                            raise ValueError("run_one 결과가 dict가 아님")
                        record = dict(format=1, status="complete", task=task,
                                      plan_sha=plan_sha, result=result, result_sha=sha(canonical(result)),
                                      runtime=runtime)
                        validate_completion(record, task, plan_sha)
                        immutable_json(output / "tasks" / f"{task['task_id']}.json", record)
                        completed += 1
                        print(json.dumps(dict(completed=completed, assigned=len(ids),
                                              task_id=task["task_id"])), flush=True)
                    except Exception as exc:
                        failed.append(dict(task_id=task["task_id"], error=repr(exc)))
                        exhausted = True
            if failed:
                raise RuntimeError(f"오류 발생, 신규 예약 중단: {failed}")
        return dict(completed=completed, assigned=len(ids), stopped=stopped)
    finally:
        lock.unlink(missing_ok=True)


def merge_results(plan, inputs):
    plan_sha = sha(canonical(plan))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    results = {}
    for directory in inputs:
        directory = Path(directory)
        manifest = read_json(directory / "manifest.json")
        ids = manifest.get("task_ids", [])
        if (manifest.get("format") != 1 or manifest.get("plan_sha") != plan_sha
                or manifest.get("source_sha") != plan["source_sha"]
                or manifest.get("git_commit") != plan["git_commit"]
                or len(ids) != len(set(ids)) or not set(ids) <= tasks.keys()):
            raise ValueError(f"호스트 manifest 불일치: {directory}")
        for path in sorted((directory / "tasks").glob("*.json")):
            task_id = path.stem
            if task_id not in ids:
                raise ValueError(f"미할당 완료 파일: {path}")
            if task_id in results:
                raise ValueError("호스트 사이 완료 task 중복")
            record = read_json(path)
            validate_completion(record, tasks[task_id], plan_sha)
            results[task_id] = compact_record(record, dict(path=str(path.resolve()),
                                                          file_sha256=sha(path.read_bytes())))
    return results


def compact_record(record, source_record=None):
    """검증한 대용량 원자료는 파일에 두고 통계·감사 포인터만 메모리에 유지한다."""
    result = record["result"]
    compact = {key: result[key] for key in
               ("task", "fingerprint", "kpi", "input_sha256", "epoch_payload_sha256",
                "event_summary", "definitions", "drops", "config_summary",
                "final_pedca_params", "wall_s") if key in result}
    compact["measurement"] = {key: value for key, value in result.get("measurement", {}).items()
                               if not isinstance(value, list)}
    saved = {key: record[key] for key in ("format", "status", "task", "plan_sha", "runtime")
             if key in record}
    saved.update(result=compact, result_sha=sha(canonical(compact)), compact=True,
                 original_result_sha=record.get("original_result_sha", record["result_sha"]))
    pointer = source_record or record.get("source_record")
    if pointer:
        saved["source_record"] = pointer
    return saved


def numeric_metrics(value, prefix=""):
    """측정 지표의 수치 잎을 보존한다. null은 유한 관측치로 바꾸지 않는다."""
    output = {}
    for key, item in sorted(value.items()):
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(item, dict):
            output.update(numeric_metrics(item, name))
        elif item is None or (isinstance(item, (int, float)) and not isinstance(item, bool)):
            if isinstance(item, (int, float)) and not math.isfinite(item):
                raise ValueError(f"비유한 측정값: {name}")
            output[name] = item
    return output


def scientific_metrics(result):
    """설정·시각·STA별 원자료와 분리하여 비교 가능한 측정치만 집계한다."""
    measurement = {k: v for k, v in result.get("measurement", {}).items()
                   if not isinstance(v, (dict, list))}
    events = {k: v for k, v in result.get("event_summary", {}).items()
              if k != "vo_data_mpdu_count_distribution"}
    # 원래 kpi는 워밍업을 포함한 에피소드 전체 값이므로 raw_records에만 보관한다.
    return numeric_metrics(dict(measurement=measurement, event_summary=events))


def estimate(values):
    if len(values) != 3:
        raise ValueError("세 seed가 모두 필요")
    if any(v is None for v in values):
        return dict(n=3, valid_n=sum(v is not None for v in values), mean=None,
                    ci95=None, seed_values=values)
    average = mean(values)
    half = T95_DF2 * stdev(values) / math.sqrt(3)
    return dict(n=3, valid_n=3, mean=average, ci95=[average-half, average+half], seed_values=values)


def summarize(plan, records):
    production = [t for t in plan["tasks"] if not t["legacy"]]
    missing = [t["task_id"] for t in production if t["task_id"] not in records]
    if missing:
        raise ValueError(f"150개 본실험 미완료: {missing}")
    # 도착 모드를 바꿔도 같은 VO epoch·payload가 짝지어졌는지 원자료 지문으로 검사한다.
    exogenous, timed_inputs = {}, {}
    for task in production:
        result = records[task["task_id"]]["result"]
        for groups, key, field in (
            (exogenous, (task["composition"], task["seed"]), "epoch_payload_sha256"),
            (timed_inputs, (task["composition"], task["arrival"], task["seed"]), "input_sha256"),
        ):
            digest = result.get(field)
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"짝지은 입력 지문 누락: {task['task_id']}/{field}")
            if key in groups and groups[key] != digest:
                raise ValueError(f"짝지은 입력 지문 불일치: {task['task_id']}/{field}")
            groups[key] = digest
    lookup = {(t["composition"], t["arrival"], t["be_mode"], t["candidate"], t["seed"]): t
              for t in production}
    metrics = {t["task_id"]: scientific_metrics(records[t["task_id"]]["result"]) for t in production}
    # 히스토그램에 없는 구간의 관측 횟수만 0으로 둔다. STA별 p95 결측에는 적용하지 않는다.
    histograms = {t["task_id"]: records[t["task_id"]]["result"].get("event_summary", {}).get(
        "vo_data_mpdu_count_distribution", {}) for t in production}
    bins = set().union(*(h.keys() for h in histograms.values()))
    for task_id, histogram in histograms.items():
        for bin_name in sorted(bins):
            metrics[task_id][f"event_summary.vo_data_mpdu_count_distribution.{bin_name}"] = histogram.get(bin_name, 0)
    metric_names = set(metrics[production[0]["task_id"]])
    if any(set(value) != metric_names for value in metrics.values()):
        raise ValueError("작업별 수치 지표 목록 불일치")
    tables = dict(arms=[], spread_minus_burst=[], candidate_minus_default=[],
                  candidate_relative_percent=[], be_difference_in_differences=[])

    def append(table, group, keys, coefficients, relative=False):
        task_inputs = [[lookup[(*key, seed)] for key in keys] for seed in SEEDS]
        row = dict(**group, seeds=list(SEEDS),
                   inputs=[[t["task_id"] for t in ts] for ts in task_inputs],
                   coefficients=coefficients, metrics={})
        for metric in sorted(metric_names):
            values, raw = [], []
            for ts in task_inputs:
                observed = [metrics[t["task_id"]][metric] for t in ts]
                raw.append(observed)
                if any(v is None for v in observed) or (relative and observed[1] == 0):
                    values.append(None)
                else:
                    delta = sum(c*v for c, v in zip(coefficients, observed))
                    values.append(100*delta/observed[1] if relative else delta)
            row["metrics"][metric] = dict(**estimate(values), paired_inputs=raw)
        tables[table].append(row)

    for composition in COMPOSITIONS:
        modes = ("random",) if composition == "vo12_be0" else ("random", "fixed")
        for mode in modes:
            for candidate in CANDIDATES:
                group = dict(composition=composition, be_mode=mode, candidate=candidate)
                for arrival in ("burst", "spread"):
                    key = (composition, arrival, mode, candidate)
                    append("arms", dict(**group, arrival=arrival), [key], [1])
                    if candidate != DEFAULT:
                        keys = [key, (composition, arrival, mode, DEFAULT)]
                        append("candidate_minus_default", dict(**group, arrival=arrival), keys, [1, -1])
                        append("candidate_relative_percent", dict(**group, arrival=arrival), keys,
                               [1, -1], relative=True)
                append("spread_minus_burst", group,
                       [(composition, arrival, mode, candidate) for arrival in ("spread", "burst")], [1, -1])
        if len(modes) == 2:
            for candidate in CANDIDATES:
                append("be_difference_in_differences", dict(composition=composition, candidate=candidate),
                       [(composition, arrival, mode, candidate) for mode, arrival in
                        (("fixed", "spread"), ("fixed", "burst"), ("random", "spread"), ("random", "burst"))],
                       [1, -1, -1, 1])
    return dict(format=1, plan_sha=sha(canonical(plan)), production_complete=150,
                compatibility_complete=sum(t["task_id"] in records for t in plan["tasks"] if t["legacy"]),
                statistical_note="n=3 independent seeds; paired within seed; Student t df=2; no RL gate",
                records=[compact_record(records[t["task_id"]]) for t in production], tables=tables)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--plan", required=True, type=Path)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--plan", required=True, type=Path)
    run_parser.add_argument("--output", required=True, type=Path)
    run_parser.add_argument("--task-ids", required=True)
    run_parser.add_argument("--workers", type=int, default=1)
    run_parser.add_argument("--host-id")
    run_parser.add_argument("--stop-file", type=Path)
    summary_parser = sub.add_parser("summarize")
    summary_parser.add_argument("--plan", required=True, type=Path)
    summary_parser.add_argument("--inputs", nargs="+", required=True, type=Path)
    summary_parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan)
        print(json.dumps(dict(plan_sha=sha(canonical(value)), tasks=len(value["tasks"]),
                              pilot_task_ids=value["pilot_task_ids"])))
    elif args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, args.task_ids, args.workers,
                                   args.host_id, args.stop_file)))
    else:
        plan = load_plan(args.plan)
        result = summarize(plan, merge_results(plan, args.inputs))
        immutable_json(args.output, result)
        print(json.dumps(dict(production_complete=result["production_complete"], output=str(args.output))))


if __name__ == "__main__":
    main()
