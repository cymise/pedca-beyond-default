"""결정 32의 원자료·선택·평가를 표준 라이브러리만으로 검산한다."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[1]
WINDOW = WARMUP = 1_000_000
END = 18_000_000
BOUNDARIES = (0, 6_000_000, 12_000_000, END)
FRAGMENT_BYTES = (1500,) * 10 + (1000,)
OFFSETS = tuple(909 * index for index in range(len(FRAGMENT_BYTES)))
COMPOSITIONS = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}
PHASES = {
    "S3a": ("vo4_be12", "vo12_be12", "vo4_be12"),
    "S3b": ("vo12_be12", "vo12_be0", "vo12_be12"),
}
CANDIDATES = (
    "a2_cw7-7_ds0_p1_q2", "a2_cw1-3_ds0_p4_q1", "a2_cw3-7_ds0_p4_q1",
    "a2_cw7-7_ds0_p4_q1", "a1_cw3-7_ds0_p4_q1",
)
SELECTION_SEEDS = (1, 2, 3)
EVALUATION_SEEDS = (14, 15, 16, 17, 18)
POLICIES = ("P1star", "P2")
T_CRITICAL = 2.776
GATE_PCT = 10
GROUP_FIELDS = ("cohort_full_groups", "completed_groups", "unfinished_groups", "unfinished_fragments",
                "partial_groups", "partial_unenqueued_fragments", "worst_sta_group_completion_p95_us")
BE_EVENT_FIELDS = ("data_attempt_airtime_us", "model_success_bytes")
PRIOR_COMMIT = "dd7dc7d9a8f824c771bcba1c4d790f6e649ddb3b"
PRIOR_PLAN_SHA = "a4331d80f09dc36ac3292c53f3d57baa173774f518231492430b70e7862c7de7"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def matches(actual, expected, label):
    """수치 연산의 미세한 차이는 허용하고 키·순서·논릿값은 고정한다."""
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and actual.keys() == expected.keys(), f"{label}: 키 불일치")
        for key, value in expected.items():
            matches(actual[key], value, f"{label}/{key}")
    elif isinstance(expected, (list, tuple)):
        require(isinstance(actual, (list, tuple)) and len(actual) == len(expected), f"{label}: 길이 불일치")
        for index, (seen, wanted) in enumerate(zip(actual, expected)):
            matches(seen, wanted, f"{label}/{index}")
    elif isinstance(expected, float):
        require(type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-9),
                f"{label}: {actual!r} != {expected!r}")
    else:
        require(type(actual) is type(expected) and actual == expected, f"{label}: {actual!r} != {expected!r}")


def canonical(value, *, newline=True):
    packed = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (packed + ("\n" if newline else "")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path, *, strict=True):
    data = path.read_bytes()
    value = json.loads(data)
    if strict:
        require(canonical(value) == data, f"{path}: 비정규 JSON")
    return value, sha(data)


def p95(samples):
    """정렬된 표본의 선형 보간 95백분위수."""
    ordered = sorted(samples)
    require(bool(ordered), "p95 표본 누락")
    low, remainder = divmod(95 * (len(ordered) - 1), 100)
    if remainder == 0:
        return float(ordered[low])
    return ordered[low] + (ordered[low + 1] - ordered[low]) * remainder / 100


def mean(values):
    return math.fsum(values) / len(values)


def ci95(values):
    require(len(values) == len(EVALUATION_SEEDS), "평가 CI 표본 수")
    center = mean(values)
    n = len(values)
    half = T_CRITICAL * math.sqrt(math.fsum((x - center) ** 2 for x in values) / (n * (n - 1)))
    return dict(n=n, mean=center, ci95_low=center - half, ci95_high=center + half)


def worst_p95(delays, sta_ids):
    require(all(delays.get(str(sta)) for sta in sta_ids), "활성 VO STA 지연 표본 누락")
    return max(p95(delays[str(sta)]) for sta in sta_ids)


def phase_specs(scenario):
    result = []
    for index, comp in enumerate(PHASES[scenario]):
        vo, be = COMPOSITIONS[comp]
        low, high = max(WARMUP, BOUNDARIES[index]), BOUNDARIES[index + 1]
        result.append(dict(label=f"p{index + 1}-vo{vo}-be{be}", start_us=low, end_us=high,
                           kpi_sta_ids=list(range(1, vo + 1)), num_windows=(high - low) // WINDOW))
    return result


def read_record(path, task, plan_sha, eval_plan_sha=None, *, prior=False):
    """파일은 한 번에 하나씩 열어 정규화·배정·결과 SHA를 확인한다."""
    row, file_hash = load(path)
    require(row.get("format") == 1 and row.get("status") == "complete"
            and row.get("task") == task and row.get("plan_sha") == plan_sha,
            f"{path}: 계획/배정 불일치")
    if not prior:
        require("eval_plan_sha" in row and row["eval_plan_sha"] == eval_plan_sha,
                f"{path}: 평가 계획 SHA 불일치")
    result = row["result"]
    require(isinstance(result, dict) and row["result_sha"] == sha(canonical(result)),
            f"{path}: 결과 SHA 불일치")
    require(result.get("task") == task, f"{path}: 결과 내부 배정 불일치")
    require(re.fullmatch(r"[0-9a-f]{64}", result["fingerprint"]) is not None, f"{path}: 지문 누락")
    return result, file_hash, row["result_sha"]


def git(*args):
    return subprocess.run(("git", *args), cwd=REPO, capture_output=True, check=True).stdout


def verify_sources(commit, hashes, scripts, *, worktree=False):
    """기록된 git 객체에서 원본 전체를 확인한다."""
    require(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit), "git commit SHA 누락")
    require(git("cat-file", "-t", commit).strip() == b"commit", "git 객체가 커밋이 아님")
    paths = git("ls-tree", "-r", "-z", "--name-only", commit, "--", "pedca_sim").decode().split("\0")
    expected = {name for name in paths if name.endswith(".py")} | set(scripts)
    require(expected <= hashes.keys(), "계획에 실행 소스 경로 누락")
    for name, digest in hashes.items():
        path = Path(name)
        require(not path.is_absolute() and ".." not in path.parts, f"{name}: 소스 경로 오류")
        require(sha(git("show", f"{commit}:{name}")) == digest, f"{name}: 실행 커밋의 소스 SHA 불일치")
        if worktree:
            require(sha((REPO / path).read_bytes()) == digest, f"{name}: 현재 소스 SHA 불일치")


def verify_input(result, sta_ids):
    """입력 해시와 FIFO 성공·종료 큐가 같은 분할을 나타내는지 확인한다."""
    rows = result["input_records"]
    require(rows and result["input_sha256"] == sha(canonical(rows, newline=False)), "시간 입력 SHA 불일치")
    untimed = [{key: value for key, value in row.items() if key != "enqueue_us"} for row in rows]
    require(result["epoch_payload_sha256"] == sha(canonical(untimed, newline=False)), "도착 epoch SHA 불일치")
    ids = {str(sta) for sta in sta_ids}
    success, queues, drops = (result[key] for key in ("success_records", "queue_records", "drops"))
    require(success.keys() == queues.keys() == drops.keys() == ids, "VO STA 감사 모집단 불일치")
    require(all(count == {"retry": 0, "lifetime": 0} for count in drops.values()), "VO 폐기 발생")
    require(all(type(row["sta_id"]) is int for row in rows), "VO STA 입력 형식")
    by_sta = defaultdict(list)
    previous_sta = 0
    for row in rows:
        require(previous_sta <= row["sta_id"], "입력 STA 순서")
        previous_sta = row["sta_id"]
        by_sta[str(previous_sta)].append(row)
    require(by_sta.keys() == ids, "VO 입력 STA 모집단 불일치")
    for sta, inputs in by_sta.items():
        done, left = success[sta], queues[sta]
        require(len(done) + len(left) == len(inputs), f"STA {sta}: 입력 수 != 성공 + 잔여")
        for row, observed in zip(inputs, itertools.chain(done, left)):
            require((row["enqueue_us"], row["size_bytes"]) == (observed["enqueue_us"], observed["size_bytes"]),
                    f"STA {sta}: 성공/종료 큐와 입력 FIFO 불일치")
        previous = -1
        for observed in done:
            timestamp = observed["success_us"]
            require(type(timestamp) is int and previous <= timestamp
                    and observed["enqueue_us"] <= timestamp < END, f"STA {sta}: 성공 시각 오류")
            previous = timestamp
    return by_sta, success


def group_geometry(by_sta, scenario=None, seed=None):
    """각 그룹을 독립적으로 검증하고 예정된 조각 중 미투입분을 구한다."""
    partial, grouped = [], []
    for sta_key, rows in by_sta.items():
        sta, previous_epoch = int(sta_key), -1
        origin, active_end = (BOUNDARIES[1:3] if scenario == "S3a" and sta > 4 else (0, END))
        cutoff = min(END - OFFSETS[-1], active_end)
        if seed is not None:
            seed_bytes = hashlib.sha256(f"{seed}|traffic|{sta}".encode()).digest()
            rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))
            next_epoch = origin + rng.randrange(22_000)
        groups = itertools.groupby(rows, key=lambda row: row["group_id"])
        for group_id, (seen_id, records) in enumerate(groups):
            fragments = list(records)
            epoch = fragments[0]["epoch_us"]
            require(type(epoch) is int and seen_id == group_id and origin <= epoch < cutoff
                    and previous_epoch < epoch, f"STA {sta}: 그룹 번호/활성 도착 시각 불일치")
            if seed is not None:
                require(epoch == next_epoch, f"STA {sta}: seed 기준 {group_id}번째 epoch 불일치")
                next_epoch += rng.randrange(10_000, 22_001)
            expected = [(i, epoch + dt, size) for i, (dt, size) in enumerate(zip(OFFSETS, FRAGMENT_BYTES))
                        if epoch + dt < active_end]
            require(all(row["epoch_us"] == epoch for row in fragments)
                    and [(row["fragment_id"], row["enqueue_us"], row["size_bytes"]) for row in fragments] == expected,
                    f"STA {sta}: {group_id} 그룹의 분산 도착/바이트 불일치")
            if len(fragments) < len(FRAGMENT_BYTES):
                partial.append(dict(sta_id=sta, group_id=group_id, epoch_us=epoch, active_end_us=active_end,
                                    enqueued_fragments=len(fragments),
                                    unenqueued_fragments=len(FRAGMENT_BYTES) - len(fragments)))
            grouped.append((sta_key, epoch, len(fragments)))
            previous_epoch = epoch
        if seed is not None:
            require(next_epoch >= cutoff, f"STA {sta}: 다음 그룹 누락")
    return grouped, partial


def group_metrics(grouped, partial, success):
    positions, delays = Counter(), defaultdict(list)
    full = complete = unfinished_fragments = 0
    for sta, epoch, count in grouped:
        cursor = positions[sta]
        positions[sta] += count
        if count != len(FRAGMENT_BYTES) or epoch < WARMUP:
            continue
        full += 1
        done = success[sta][cursor:cursor + count]
        if len(done) == count:
            complete += 1
            delays[sta].append(done[-1]["success_us"] - epoch)
        else:
            unfinished_fragments += count - len(done)
    per_sta = {sta: (p95(delays[sta]) if delays[sta] else None) for sta in success}
    worst = None if None in per_sta.values() else max(per_sta.values(), default=None)
    return dict(partial_groups=len(partial),
                partial_unenqueued_fragments=sum(row["unenqueued_fragments"] for row in partial),
                partial_group_records=partial, cohort_full_groups=full, completed_groups=complete,
                unfinished_groups=full - complete, unfinished_fragments=unfinished_fragments,
                group_completion_p95_by_sta_us=per_sta,
                worst_sta_group_completion_p95_us=worst)


def delay_windows(success):
    windows = [{} for _ in range(END // WINDOW)]
    for sta, rows in success.items():
        for row in rows:
            stamp = row["success_us"]
            require(0 <= stamp < END, "창 밖 VO 성공")
            windows[stamp // WINDOW].setdefault(sta, []).append(stamp - row["enqueue_us"])
    return windows


def range_delays(windows, low, high, ids):
    return {str(sta): [value for win in windows[low // WINDOW:high // WINDOW]
                       for value in win.get(str(sta), [])] for sta in ids}


def paired_inputs(results, key, digest):
    require(results.setdefault(key, digest) == digest, f"{key}: 정책 간 외생 입력 SHA 불일치")


def event_metrics(events, low, high):
    """시작 시각 기준 카운트와 교차 구간으로 자른 DATA airtime을 분리한다."""
    kinds, histogram = Counter(), Counter()
    metrics = ("data_attempts", "data_attempt_airtime_us", "data_attempt_airtime_start_window_us",
               "model_transmitted_bytes", "model_success_bytes", "model_failed_bytes", "model_inflight_bytes")
    be = {role: dict.fromkeys(metrics, 0) for role in ("sta", "ap")}
    sources = {f"{ac}_{role}_pedca{path}": dict(rts_attempts=0, txop_failures=0, txop_successes=0)
               for ac, role, path in itertools.product(("VO", "BE"), ("sta", "ap"), (0, 1))}
    for event in events:
        kind, ac = event["kind"], event["ac"]
        role = "ap" if event["is_ap"] else "sta"
        start, end = event.get("start_us", event["end_us"]), event["end_us"]
        selected = low <= start < high
        if selected:
            kinds[kind] += 1
            if kind == "data" and ac == "VO":
                histogram[str(event["mpdu_count"])] += 1
            if ac in ("VO", "BE"):
                source = sources[f"{ac}_{role}_pedca{int(event['via_pedca'])}"]
                if kind == "rts":
                    source["rts_attempts"] += 1
                if kind == "txop_complete":
                    suffix = "successes" if event["success"] else "failures"
                    source[f"txop_{suffix}"] += 1
                    kinds[suffix] += 1
            elif kind == "txop_complete":
                suffix = "successes" if event["success"] else "failures"
                kinds[suffix] += 1
        if kind != "data" or ac != "BE":
            continue
        require(type(start) is int and type(end) is int and 0 <= start < end,
                "BE DATA 시각 오류")
        be[role]["data_attempt_airtime_us"] += max(0, min(end, high) - max(start, low))
        if selected:
            size = event["model_bytes"]
            require(type(size) is int and size > 0 and (event["success"] is None or type(event["success"]) is bool),
                    "BE DATA 결과 또는 모델 바이트 오류")
            suffix = {True: "success", False: "failed", None: "inflight"}[event["success"]]
            be[role]["data_attempts"] += 1
            be[role]["data_attempt_airtime_start_window_us"] += end - start
            be[role]["model_transmitted_bytes"] += size
            be[role][f"model_{suffix}_bytes"] += size
    return dict(vo_data_mpdu_count_distribution=dict(histogram), be=be, sources=sources,
                rts_attempts=kinds["rts"], ds_cts_transmissions=kinds["ds_cts"],
                txop_failures=kinds["failures"], txop_successes=kinds["successes"])


def combo_params(label):
    fields = ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold")
    match = re.fullmatch(r"a(\d+)_cw(\d+)-(\d+)_ds(\d+)_p(\d+)_q(\d+)", label)
    require(match is not None, f"후보 조합 형식 오류: {label}")
    return dict(zip(fields, map(int, match.groups())))


def verify_actions(result, task):
    decisions = result["decisions"]
    schedule = task["schedule"]
    changes = dict(zip((WARMUP, *BOUNDARIES[1:3]), schedule)) if task["policy"] == "P2" else {WARMUP: schedule[0]}
    require(len(decisions) == END // WINDOW, "결정 창 수")
    effective = combo_params(CANDIDATES[0])
    for index, row in enumerate(decisions):
        start = index * WINDOW
        expected = None
        if start in changes:
            effective = combo_params(changes[start])
            expected = dict(kind="param", pedca=effective)
        for key, value in dict(window=index, start_us=start, end_us=start + WINDOW,
                               decided=index > 0, rejection=None, action=expected,
                               applied=expected is not None).items():
            matches(row[key], value, f"결정 창 {index}/{key}")
        if index > 0:
            actual = row["info"]["bss_params"][0]["pedca"]
            matches({key: actual[key] for key in effective}, effective, f"창 {index}의 실제 P-EDCA 설정")
    expected = {str(sta): effective for sta in range(1, 13)}
    matches(result["final_pedca_params"], expected, "종료 STA P-EDCA 설정")


def check_random_config(result, task):
    cfg = result["config_summary"]
    matches([cfg["num_sta_total"], cfg["num_vo_total"], cfg["seed"], cfg["seed_was_given"]],
            [24, 12, task["seed"], True], "실행 설정")
    activity = None
    scenario = task.get("scenario")
    if scenario == "S3a":
        activity = {str(sta): [[BOUNDARIES[1], BOUNDARIES[2]]] for sta in range(5, 13)}
    elif scenario == "S3b":
        activity = {str(sta): [[0, BOUNDARIES[1]], [BOUNDARIES[2], END]] for sta in range(13, 25)}
    elif task.get("composition") == "vo4_be12":
        activity = {str(sta): [] for sta in range(5, 13)}
    elif task.get("composition") == "vo12_be0":
        activity = {str(sta): [] for sta in range(13, 25)}
    matches(cfg["activity_windows"], [activity], "실행 STA 활성 구간")
    for role, random_map in (("STA", cfg["txop_limit_random"][0]),
                             ("AP", cfg["ap_edca_params"][0]["txop_limit_random"])):
        matches(random_map["BE"], [1500, 5000], f"{role} BE TXOP 무작위 상한")


def verify_transition(result, task):
    for key in ("scenario", "policy", "seed", "episode_us"):
        matches(result[key], task[key], f"전환 실행 {key}")
    matches(result["window_us"], WINDOW, "창 길이")
    matches(result["num_windows"], END // WINDOW, "창 수")
    flow = dict(arrival="spread", episode_us=END, fragment_bytes=FRAGMENT_BYTES, offsets_us=OFFSETS, msdu_bytes=16000)
    matches(result["vo_flow"], flow, "VO 분산 입력 설정")
    check_random_config(result, task)
    by_sta, success = verify_input(result, range(1, 13))
    grouped, partial = group_geometry(by_sta, task["scenario"], task["seed"])
    matches(result["group_diagnostics"], group_metrics(grouped, partial, success), "그룹 완료/미투입")
    windows = delay_windows(success)
    matches(result["window_vo_samples"], windows, "창별 성공 지연 표본")
    phases = phase_specs(task["scenario"])
    matches(result["phases"], phases, "구간 시간과 활성 VO")
    verify_actions(result, task)
    events = result["events"]
    require(events, "이벤트 원자료 누락")
    matches(result["event_summary"], event_metrics(events, WARMUP, END), "전체 이벤트 집계")
    phase_p95, phase_event, transitions, phase_counts = {}, {}, {}, {}
    require(result["phase_kpi"].keys() == result["phase_events"].keys() == {p["label"] for p in phases},
            "구간 KPI/이벤트 키 불일치")
    for phase in phases:
        label, low, high, ids = (phase[key] for key in ("label", "start_us", "end_us", "kpi_sta_ids"))
        kpi = result["phase_kpi"][label]
        p95_value = worst_p95(range_delays(windows, low, high, ids), ids)
        require(p95_value > 0, "구간 p95 비양수")
        matches(kpi["worst_vo_p95_us"], p95_value, f"{label} 최악 VO STA p95")
        for key in ("vo_drops_retry", "vo_drops_lifetime"):
            require(kpi[key] == 0 and result["kpi"][key] == 0, "VO 폐기 발생")
        event_summary = event_metrics(events, low, high)
        matches(result["phase_events"][label], event_summary, f"{label} 이벤트 집계")
        phase_p95[label] = p95_value
        phase_event[label] = event_summary
        count_sta, count_ap = (event_summary["sources"][f"BE_{role}_pedca0"]["rts_attempts"]
                               for role in ("sta", "ap"))
        phase_counts[label] = dict(be_txops=count_sta + count_ap, be_txops_sta=count_sta, be_txops_ap=count_ap,
                                   vo_drops_retry=0, vo_drops_lifetime=0)
        for field, count in phase_counts[label].items():
            matches(kpi[field], count, f"{label} {field} 카운트")
        if low != WARMUP:
            delays = range_delays(windows, low, low + 2 * WINDOW, ids)
            transitions[str(low // WINDOW)] = worst_p95(delays, ids) if all(delays.values()) else None
    changes = sum(a != b for a, b in zip(task["schedule"], task["schedule"][1:]))
    return dict(phase_p95=phase_p95, phase_event=phase_event, transitions=transitions,
                groups=result["group_diagnostics"], phase_counts=phase_counts, policy_changes=changes,
                fingerprint=result["fingerprint"])


def verify_static_record(result, task):
    vo, _ = COMPOSITIONS[task["composition"]]
    check_random_config(result, task)
    by_sta, success = verify_input(result, range(1, vo + 1))
    group_geometry(by_sta, seed=task["seed"])
    windows = delay_windows(success)
    completion = worst_p95(range_delays(windows, WARMUP, END, range(1, vo + 1)), range(1, vo + 1))
    epoch_delays = {sta: [observed["success_us"] - row["enqueue_us"] for row, observed in zip(inputs, success[sta])
                         if WARMUP <= row["epoch_us"] < END - OFFSETS[-1]]
                    for sta, inputs in by_sta.items()}
    epoch = worst_p95(epoch_delays, range(1, vo + 1))
    matches(result["measurement"]["worst_sta_fragment_p95_us"], epoch, "기존 정적 epoch 코호트 p95")
    matches(result["measurement"]["fragment_p95_by_sta_us"],
            {sta: p95(values) for sta, values in epoch_delays.items()}, "기존 정적 STA별 epoch 코호트 p95")
    require(completion > 0 and epoch > 0, "정적 p95 비양수")
    return completion, epoch


def static_axes(task):
    return (task["composition"], task["candidate"], task["seed"])


def static_references(plan, static_root):
    ref = plan["static_reference"]
    require(sha(canonical(ref)) == plan["static_reference_sha"], "정적 참조 SHA")
    inputs = {}
    for role, filename in (("plan", "plan.json"), ("summary", "summary.json"),
                           ("audit", "independent_audit.json"), ("completed", "COMPLETED.json")):
        value, digest = load(static_root / filename, strict=role != "completed")
        matches(ref[f"prior_{role}_sha"], digest, f"이전 정적 {role} SHA")
        inputs[role] = value
    prior = inputs["plan"]
    completed, audit, summary = (inputs[key] for key in ("completed", "audit", "summary"))
    plan_sha = ref["prior_plan_sha"]
    require(all(plan["source_sha"][name] == digest for name, digest in prior["source_sha"].items()),
            "정적과 전환 실험의 공통 소스 SHA 불일치")
    # 표준 타이밍 재실행(결정 127 D4 (가)): 새 체인 표시가 있는 정적 참조는 s3_spread `prepare-static --prior-plan-sha
    # --prior-commit`으로 고정한 새 계보와 맞댄다(아래 계보·원기록 대조는 그대로). 표시가 없으면 옛 승인 상수.
    chain = ref.get("prior_lineage") == "rerun_chain"
    require("prior_lineage" not in ref or chain, "정적 참조의 계보 표시를 모른다")
    want_commit, want_plan = ((ref["prior_git_commit"], ref["prior_plan_sha"]) if chain
                              else (PRIOR_COMMIT, PRIOR_PLAN_SHA))
    require(prior["experiment"] == "burst_spread" and len(prior["tasks"]) == 153
            and prior["git_commit"] == want_commit and plan_sha == want_plan
            and completed["plan_sha256"] == audit["plan_sha256"] == summary["plan_sha"] == plan_sha
            and completed["summary_sha256"] == audit["summary_sha256"] == ref["prior_summary_sha"]
            and completed["audit_sha256"] == ref["prior_audit_sha"]
            and audit["status"] == "PASS" and audit["tasks_audited"] == 153 and not audit["errors"]
            and completed["production"] == summary["production_complete"] == 150
            and completed["compatibility"] == summary["compatibility_complete"] == 3,
            "이전 153회 완료/감사 증거 불일치")
    matches(prior["git_commit"], ref["prior_git_commit"], "이전 git commit")
    matches(prior["source_sha"], ref["prior_source_sha"], "이전 소스 SHA")
    verify_sources(prior["git_commit"], prior["source_sha"],
                   ("experiments/burst_spread.py", "experiments/burst_spread_inputs.py",
                    "experiments/burst_spread_measure.py"))
    static_tasks = {task["task_id"]: task for task in prior["tasks"]
                    if task["arrival"] == "spread" and task["be_mode"] == "random" and not task["legacy"]}
    axes = set(itertools.product(COMPOSITIONS, CANDIDATES, SELECTION_SEEDS))
    require(len(static_tasks) == len(axes) == 45 and {static_axes(task) for task in static_tasks.values()} == axes,
            "이전 정적 45개 배정 불일치")
    indexed = {row["task"]["task_id"]: row for row in summary["records"]}
    require(len(indexed) == len(summary["records"]) == 150, "이전 요약 태스크 중복 또는 누락")
    references = {item["task"]["task_id"]: item for item in ref["records"]}
    require(references.keys() == static_tasks.keys() and len(ref["records"]) == len(references),
            "정적 참조 원자료 중복 또는 누락")
    recomputed, paired = {}, {}
    for task_id, task in static_tasks.items():
        item, compact = references[task_id], indexed[task_id]
        require(item["task"] == compact["task"] == task and compact["plan_sha"] == plan_sha,
                f"{task_id}: 정적 태스크 배정 불일치")
        path = Path(item["path"])
        require(not path.is_absolute() and ".." not in path.parts and path.name == f"{task_id}.json",
                f"{task_id}: 정적 상대경로 오류")
        result, digest, result_sha = read_record(static_root / path, task, plan_sha, prior=True)
        require(digest == item["file_sha"] == compact["source_record"]["file_sha256"]
                and result_sha == item["result_sha"] == compact["original_result_sha"],
                f"{task_id}: 정적 원자료 계보 불일치")
        completion, epoch = verify_static_record(result, task)
        if chain:
            summary_cfg = result.get("config_summary") or {}
            timing = {k: summary_cfg[k] for k in sorted(summary_cfg) if k.startswith(("timing_", "ppdu_"))}
            matches(ref["simulator_timing"], timing, f"{task_id} 정적 기록의 시뮬레이터 타이밍")
        matches(item["completion_p95_us"], completion, f"{task_id} 정적 성공창 p95")
        matches(item["epoch_p95_us"], epoch, f"{task_id} 정적 epoch p95")
        matches(compact["result"]["measurement"]["worst_sta_fragment_p95_us"], epoch,
                f"{task_id} 이전 요약 epoch p95")
        paired_inputs(paired, (task["composition"], task["seed"]), result["input_sha256"])
        recomputed[static_axes(task)] = (completion, epoch)
        del result
    estimates = [{comp: {candidate: mean([recomputed[comp, candidate, seed][metric]
                                            for seed in SELECTION_SEEDS]) for candidate in CANDIDATES}
                  for comp in COMPOSITIONS} for metric in (0, 1)]
    completion_means, epoch_means = estimates
    winners, old_winners = ({comp: min(CANDIDATES, key=table[comp].__getitem__) for comp in COMPOSITIONS}
                            for table in estimates)
    baselines = {comp: completion_means[comp][winners[comp]] for comp in COMPOSITIONS}
    for field, value in dict(completion_mean_us=completion_means, epoch_mean_us=epoch_means,
                             p2_by_composition=winners, epoch_p2_by_composition=old_winners,
                             static_reference_mean_us=baselines).items():
        matches(ref[field], value, f"정적 참조 {field}")
    return winners, baselines


def stage_tasks(stage, selected=None):
    policies, seeds = (CANDIDATES, SELECTION_SEEDS) if stage == "selection" else (POLICIES, EVALUATION_SEEDS)
    tasks = []
    for scenario, policy, seed in itertools.product(PHASES, policies, seeds):
        if stage == "selection":
            schedule = [policy] * 3
        elif policy == "P1star":
            schedule = [selected["p1star_by_scenario"][scenario]] * 3
        else:
            schedule = [selected["p2_by_composition"][comp] for comp in PHASES[scenario]]
        tasks.append(dict(task_id=f"{stage}-{len(tasks):03d}", stage=stage, scenario=scenario,
                          policy=policy, seed=seed, schedule=schedule, episode_us=END, warmup_us=WARMUP))
    return tasks


def checked_plan(path):
    plan, digest = load(path)
    design = dict(payload_bytes=16000, spread_us=909, be_random_txop_us=[1500, 5000],
                  phase_boundaries_us=BOUNDARIES, window_us=WINDOW, warmup_us=WARMUP,
                  selection_seeds=SELECTION_SEEDS, evaluation_seeds=EVALUATION_SEEDS,
                  candidates=CANDIDATES, phase_compositions=PHASES, gate_threshold_pct=GATE_PCT,
                  gate_ci95_lower_gt_us=0, gate_absolute_threshold_ms=None, gate_primary_payload_bytes=160,
                  t_critical_95=T_CRITICAL)
    require(plan["format"] == 1 and plan["experiment"] == "s3_spread", "실행 계획 형식")
    matches(plan["design"], design, "결정 32 승인 설계")
    matches(plan["selection_tasks"], stage_tasks("selection"), "선택 30개 배정")
    verify_sources(plan["git_commit"], plan["source_sha"],
                   (f"experiments/{name}.py" for name in
                    ("s3_spread", "s3_spread_measure", "s3_spread_audit", "s3_stage1", "burst_spread",
                     "burst_spread_inputs", "burst_spread_measure")), worktree=True)
    return plan, digest


def stage_paths(folder, tasks):
    expected = {task["task_id"]: folder / "tasks" / f"{task['task_id']}.json" for task in tasks}
    actual = {path.stem for path in (folder / "tasks").glob("*.json")}
    missing, extras = set(expected) - actual, actual - set(expected)
    require(not missing and not extras, f"{folder}: 누락={sorted(missing)}, 범위 밖={sorted(extras)}")
    return expected


def read_stage(folder, stage, tasks, plan, plan_sha, eval_sha):
    require(not (folder / "run.lock").exists(), f"{folder}: 실행 잠금 존재")
    paths = stage_paths(folder, tasks)
    manifest, digest = load(folder / "manifest.json")
    require(isinstance(manifest["hostname"], str) and bool(manifest["hostname"]), f"{folder}: 호스트 누락")
    matches(manifest, dict(format=1, stage=stage, hostname=manifest["hostname"], git_commit=plan["git_commit"],
                           plan_sha=plan_sha, eval_plan_sha=eval_sha, source_sha=plan["source_sha"],
                           task_ids=list(paths)), f"{stage} manifest")
    rows, files, paired = {}, {}, {}
    for task in tasks:
        task_id = task["task_id"]
        try:
            result, files[task_id], _ = read_record(paths[task_id], task, plan_sha, eval_sha)
            metrics = verify_transition(result, task)
            pair = (task["scenario"], task["seed"])
            paired_inputs(paired, pair, (result["input_sha256"], result["epoch_payload_sha256"]))
        except (KeyError, TypeError, ValueError, OSError) as exc:
            raise ValueError(f"{task_id}: {exc}") from exc
        rows[task["scenario"], task["policy"], task["seed"]] = metrics
        del result
    require(not (folder / "run.lock").exists(), f"{folder}: 검산 중 실행 시작")
    return rows, files, digest


def independent_selection(rows, winners, refs):
    scores, fixed = {}, {}
    for scenario, comps in PHASES.items():
        labels = [p["label"] for p in phase_specs(scenario)]
        scores[scenario] = {}
        for candidate in CANDIDATES:
            per_seed = []
            for seed in SELECTION_SEEDS:
                metrics = rows[scenario, candidate, seed]["phase_p95"]
                per_seed.append(max(metrics[label] / refs[comp] - 1 for label, comp in zip(labels, comps)))
            scores[scenario][candidate] = mean(per_seed)
        fixed[scenario] = min(CANDIDATES, key=scores[scenario].__getitem__)
    return dict(p2_by_composition=winners, static_reference_mean_us=refs,
                p1star_by_scenario=fixed, p1star_scores=scores)


def checked_eval_plan(path, plan, plan_sha, manifest_sha, files, selected):
    evaluation, digest = load(path)
    receipt, _ = load(path.with_name(f"{path.name}.sha256.json"))
    matches(receipt, {"sha256": digest}, "동결 평가 계획 SHA 확인증")
    comparisons = [dict(scenario=s, phase=p["label"], candidate="P1star", reference="P2")
                   for s in PHASES for p in phase_specs(s)]
    matches(evaluation, dict(format=1, experiment="s3_spread_evaluation", git_commit=plan["git_commit"],
                             plan_sha=plan_sha, selection_manifest_sha=manifest_sha, selection_records=files,
                             selection=selected, evaluation_tasks=stage_tasks("evaluation", selected),
                             comparisons=comparisons), "동결 평가 계획")
    return evaluation, digest


def relative(first, second):
    baseline = mean(second)
    return None if baseline == 0 else 100 * (mean(first) - baseline) / baseline


def contrast(first, second):
    delta = [a - b for a, b in zip(first, second)]
    return ci95(first), ci95(second), ci95(delta), relative(first, second)


def cost_summary(first, second):
    fixed, oracle, delta, pct = contrast(first, second)
    return dict(P1star=fixed, P2=oracle, paired_delta=delta, relative_change_pct=pct)


def phase_contrast(p1, p2, label):
    first, second = ([row["phase_p95"][label] for row in rows] for rows in (p1, p2))
    fixed, oracle, paired, pct = contrast(first, second)
    be = {}
    drops = {}
    for field in ("be_txops", "be_txops_sta", "be_txops_ap"):
        a, b = ([row["phase_counts"][label][field] for row in rows] for rows in (p1, p2))
        be[field] = cost_summary(a, b)
    be_events = {}
    for role in ("sta", "ap"):
        be_events[role] = {}
        for field in BE_EVENT_FIELDS:
            a, b = ([row["phase_event"][label]["be"][role][field] for row in rows] for rows in (p1, p2))
            be_events[role][field] = cost_summary(a, b)
    for policy, rows in zip(POLICIES, (p1, p2)):
        drops[policy] = sum(row["phase_counts"][label]["vo_drops_retry"] +
                            row["phase_counts"][label]["vo_drops_lifetime"] for row in rows)
    return dict(p1star_p95_us=fixed, p2_p95_us=oracle, paired_delta_us=paired,
                relative_regret_pct=pct, gate_numeric_conditions_met=pct >= GATE_PCT and paired["ci95_low"] > 0,
                be=be, be_events=be_events, vo_drops=drops)


def group_summary(records):
    result = {}
    for field in GROUP_FIELDS:
        values = [row["groups"][field] for row in records]
        result[field] = dict(seed_values=values, estimate=None if None in values else ci95(values))
    return result


def independent_summary(rows, evaluation, plan_sha, eval_sha, manifest_sha, files):
    scenarios = {}
    for scenario in PHASES:
        labels = [p["label"] for p in phase_specs(scenario)]
        by_policy = {policy: [rows[scenario, policy, seed] for seed in EVALUATION_SEEDS] for policy in POLICIES}
        oracle = by_policy["P2"]
        phases = {label: phase_contrast(by_policy["P1star"], oracle, label) for label in labels}
        maximum, average, transitions, changes = {}, {}, {}, {}
        for policy, records in by_policy.items():
            per_seed = [[100 * (record["phase_p95"][label] / ref["phase_p95"][label] - 1)
                         for label in labels] for record, ref in zip(records, oracle)]
            maximum[policy] = ci95([max(regrets) for regrets in per_seed])
            average[policy] = ci95([mean(regrets) for regrets in per_seed])
            transitions[policy] = {}
            for boundary in ("6", "12"):
                values = [r["transitions"][boundary] for r in records]
                transitions[policy][boundary] = None if None in values else ci95(values)
            changes[policy] = []
            for row in records:
                changes[policy].append(row["policy_changes"])
        scenarios[scenario] = dict(phases=phases, max_phase_regret_pct=maximum, mean_phase_regret_pct=average,
                                   transition_worst_sta_p95_us=transitions, policy_changes=changes,
                                   group_diagnostics={p: group_summary(records) for p, records in by_policy.items()},
                                   gate_numeric_conditions_met=any(p["gate_numeric_conditions_met"] for p in phases.values()))
    for scenario in PHASES:
        selected = evaluation["selection"]
        p2_schedule = [selected["p2_by_composition"][comp] for comp in PHASES[scenario]]
        fixed = selected["p1star_by_scenario"][scenario]
        if p2_schedule == [fixed] * 3:
            for seed in EVALUATION_SEEDS:
                matches(rows[scenario, "P1star", seed]["fingerprint"], rows[scenario, "P2", seed]["fingerprint"],
                        f"{scenario}/{seed}: 동일 설정 정책의 시뮬레이터 지문")
    return dict(format=1, plan_sha=plan_sha, eval_plan_sha=eval_sha, evaluation_manifest_sha=manifest_sha,
                evaluation_records=files, scenarios=scenarios, gate_primary_payload_bytes=160, gate_applicable=False)


def verify_run(plan_path, static_root, eval_path, selection_dir, evaluation_dir=None, summary_path=None):
    plan, plan_sha = checked_plan(plan_path)
    winners, refs = static_references(plan, static_root)
    rows, files, selection_manifest_sha = read_stage(selection_dir, "selection", plan["selection_tasks"],
                                                     plan, plan_sha, None)
    selected = independent_selection(rows, winners, refs)
    evaluation, eval_sha = checked_eval_plan(eval_path, plan, plan_sha, selection_manifest_sha, files, selected)
    report = dict(format=1, status="PASS", scope="selection", plan_sha=plan_sha, eval_plan_sha=eval_sha,
                  static_reference_sha=plan["static_reference_sha"], static_records=45, selection_records=len(rows),
                  selection_manifest_sha=selection_manifest_sha)
    if evaluation_dir is not None:
        rows, files, manifest_sha = read_stage(evaluation_dir, "evaluation", evaluation["evaluation_tasks"],
                                              plan, plan_sha, eval_sha)
        reported, summary_sha = load(summary_path)
        expected = independent_summary(rows, evaluation, plan_sha, eval_sha, manifest_sha, files)
        matches(reported, expected, "평가 요약")
        diagnostics = [dict(task_id=task["task_id"], **{
            key: rows[task["scenario"], task["policy"], task["seed"]][key] for key in ("groups", "phase_event")
        }) for task in evaluation["evaluation_tasks"]]
        report.update(scope="selection_and_evaluation", evaluation_records=len(rows), phase_comparisons=6,
                      evaluation_manifest_sha=manifest_sha, summary_sha=summary_sha, diagnostics=diagnostics)
    return report


def write_report(path, report):
    """검산 성공 뒤에만 보고를 만들고 이미 있는 기록은 보존한다."""
    data = canonical(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            try:
                os.link(tmp, path)
            except FileExistsError:
                require(path.read_bytes() == data, f"{path}: 기존 감사 기록과 불일치")
        finally:
            tmp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "static-root", "eval-plan", "selection-dir", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("evaluation-dir", "summary"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args(argv)
    if (args.evaluation_dir is None) != (args.summary is None):
        parser.error("--evaluation-dir와 --summary는 같이 지정한다")
    if args.output.name == "COMPLETED.json":
        parser.error("독립 감사 결과는 COMPLETED.json에 기록할 수 없다")
    try:
        report = verify_run(args.plan, args.static_root, args.eval_plan, args.selection_dir,
                            args.evaluation_dir, args.summary)
        write_report(args.output, report)
    except (KeyError, IndexError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"독립 검산 실패 — {exc}\n")
    print(f"PASS — {report['scope']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
