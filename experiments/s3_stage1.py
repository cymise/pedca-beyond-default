"""결정 22 S3 1단계. 계획은 git 안, 측정과 결정 근거는 git 밖에 보존한다.

내부 작업 사양 §3의 권고안 구현이다. 실제 실행 전 저자의 세 결정과
결정 20 완료를 확인한다. 선택 150회와 평가 50회는 서로 독립된 seed를 쓴다.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import socket
from concurrent.futures import ProcessPoolExecutor, as_completed
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import re
from statistics import mean, stdev
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.agent.types import ParamAction
from pedca_sim.harness import DefaultPolicy, FixedParamsPolicy, PolicySpec, ScheduledParamsPolicy, run_episode
from pedca_sim.harness.kpi import worst_sta_percentile
from pedca_sim.harness.result import jsonable
from pedca_sim.harness.spec import S3A_DEFAULT_PHASES, S3B_DEFAULT_PHASES, s3_density_intel, s3_static_intel

REPO = Path(__file__).resolve().parents[1]
PLAN = REPO / "experiments/plans/s3_stage1/plan.json"
EVAL_PLAN = REPO / "experiments/plans/s3_stage1/eval_plan.json"
OUT = REPO / "experiments/results/s3_stage1"
PAYLOADS = (160, 1600, 16000)
SELECTION_SEEDS = (1, 2, 3)
EVAL_SEEDS = (9, 10, 11, 12, 13)
COMPOSITIONS = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}
PHASE_COMPOSITIONS = {
    "S3a": ("vo4_be12", "vo12_be12", "vo4_be12"),
    "S3b": ("vo12_be12", "vo12_be0", "vo12_be12"),
}
# 결정 14의 86b73ff 메뉴 스냅샷. 런타임 MENU_K8 변경의 영향을 받지 않는다.
CANDIDATES = {
    "M1": "a2_cw1-3_ds0_p2_q1", "M2": "a2_cw1-3_ds0_p3_q1",
    "M3": "a2_cw1-3_ds0_p4_q1", "M4": "a2_cw7-7_ds0_p1_q2",
    "M5": "a2_cw7-7_ds0_p1_q1", "M6": "a2_cw3-7_ds0_p4_q1",
    "M7": "a2_cw1-3_ds0_p4_q2", "M8": "a2_cw1-3_ds0_p1_q1",
    "a1_cw3-7_ds0_p4_q1": "a1_cw3-7_ds0_p4_q1",
    "a2_cw7-7_ds0_p4_q1": "a2_cw7-7_ds0_p4_q1",
}
POLICIES = ("P0", "P1star", "P2", "M3", "M6")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    return sha(Path(path).read_bytes())


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        tmp.write_bytes(canonical(value))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    data = Path(path).read_bytes()
    value = json.loads(data)
    if canonical(value) != data:
        raise ValueError(f"{path}: 비정규 JSON 또는 NaN")
    return value


def git(*args):
    return subprocess.run(("git", *args), cwd=REPO, check=True, capture_output=True).stdout


def committed(path):
    path = Path(path).resolve()
    name = path.relative_to(REPO).as_posix()
    if git("show", f"HEAD:{name}") != path.read_bytes():
        raise ValueError(f"{name}: 실행 전 커밋 필요")
    return file_sha(path)


def source_hashes():
    # 시뮬레이터의 직접·간접 import가 모두 결과를 바꿀 수 있다.
    files = sorted((REPO / "pedca_sim").rglob("*.py"))
    files += [REPO / "experiments/s3_stage1.py", REPO / "experiments/density_seed48.py"]
    return {p.relative_to(REPO).as_posix(): file_sha(p) for p in files}


def committed_sources(hashes):
    if source_hashes() != hashes:
        raise ValueError("소스 SHA 변경: 재개 불가")
    for name, digest in hashes.items():
        if sha(git("show", f"HEAD:{name}")) != digest:
            raise ValueError(f"{name}: 실행 소스 커밋 필요")


def plan_value():
    return dict(format=1, basis="internal work spec §3; menu 86b73ff",
        candidates=CANDIDATES, selection_seeds=list(SELECTION_SEEDS),
        evaluation_seeds=list(EVAL_SEEDS), compositions=jsonable(COMPOSITIONS),
        phase_compositions=jsonable(PHASE_COMPOSITIONS), episode_us=18_000_000,
        window_us=1_000_000, warmup_windows=1, vo_msdu_bytes=list(PAYLOADS),
        selection_runs=150, evaluation_runs=50, total_selection_runs=450, total_evaluation_runs=150,
        p2_selector="per-composition minimum of three-seed mean static worst VO STA p95",
        p1star_selector=("minimum over fixed candidates of mean across selection seeds "
                         "of maximum phase (fixed phase p95 / selected static composition mean p95 - 1)"),
        primary="per-seed maximum phase paired relative regret to actual P2",
        gate=("10% recommended draft; final relative threshold, payload scope and optional absolute ms threshold "
              "are fixed by approval and per-payload eval plan; six phase comparisons; no multiplicity correction"),
        transition="merge raw per-STA VO delays in first two post-transition windows; worst STA p95",
        approval="author's open decisions including gate scope and absolute threshold; A completion")


def create_plan(path=PLAN):
    path = Path(path)
    if path.exists():
        verify_plan(path)
    else:
        atomic_json(path, plan_value())
    return file_sha(path)


def verify_plan(path=PLAN, require_commit=False):
    if read_json(path) != plan_value():
        raise ValueError("선택 plan.json이 고정 설계와 다르다")
    return committed(path) if require_commit else file_sha(path)


def verify_task_a(path, digest):
    """결정 20의 실제 매니페스트: 15셀 각각 completed, 25행, CSV/행 SHA."""
    from experiments import density_seed48 as a
    path = Path(path).resolve()
    if not path.is_file() or file_sha(path) != digest:
        raise ValueError("작업 A manifest SHA 불일치")
    manifest = json.loads(path.read_text())
    if (manifest.get("format") != 2 or not manifest.get("completed_utc")
        or set(manifest.get("cells", {})) != {c["cell_id"] for c in a.cells()}):
        raise ValueError("작업 A 15셀 완료 기록이 없다")
    a.validate_manifest(manifest, a.DEFAULT_PLAN, manifest["source_sha256"], selected_cells=[c["cell_id"] for c in a.cells()])
    for cell in a.cells():
        file = path.parent / cell["cell_id"] / "runs.csv"
        record = manifest["cells"][cell["cell_id"]]
        a.validate_completed(record, file)
        rows = a.read_rows(file, cell, complete=True)
        a.validate_row_checkpoints(record, rows, file)


def verify_approval(path, plan_digest):
    approval = read_json(path)
    decisions = approval.get("decisions")
    if (approval.get("plan_sha256") != plan_digest or not isinstance(decisions, dict)
        or decisions.get("scenarios") != ["S3a", "S3b"]
        or decisions.get("primary_metric") != "maximum phase relative regret"
        or decisions.get("p1star_static_reference") != "selected composition three-seed mean p95"):
        raise ValueError("저자의 세 열린 결정과 P1* 정규화 세부 확인이 필요하다")
    scope = approval.get("gate_scope")
    absolute = approval.get("absolute_ms_threshold", "undecided")
    threshold = decisions.get("gate_threshold_pct")
    if (not isinstance(scope, list) or not scope
        or any(type(size) is not int or size not in PAYLOADS for size in scope)
        or len(set(scope)) != len(scope)
        or isinstance(threshold, bool) or not isinstance(threshold, (int, float))
        or not math.isfinite(threshold) or threshold <= 0
        or absolute == "undecided" or isinstance(absolute, bool)
        or (absolute is not None and (not isinstance(absolute, (int, float)) or not math.isfinite(absolute) or absolute <= 0))):
        raise ValueError("관문 적용 크기와 절대 ms 문턱(없음 포함)의 저자 결정 필요")
    evidence = approval.get("evidence", {})
    if (not evidence.get("path") or not evidence.get("sha256")
        or not Path(evidence["path"]).is_file()
        or file_sha(evidence["path"]) != evidence["sha256"]):
        raise ValueError("저자 결정의 파일 경로와 SHA 근거가 필요하다")
    verify_task_a(approval["task_a_manifest"], approval["task_a_manifest_sha256"])
    return approval


def phase_labels(scenario):
    return tuple(f"p{i}-vo{COMPOSITIONS[c][0]}-be{COMPOSITIONS[c][1]}"
                 for i, c in enumerate(PHASE_COMPOSITIONS[scenario], 1))


def axes(stage):
    if stage == "selection":
        return {(s, p, n) for s in (*COMPOSITIONS, *PHASE_COMPOSITIONS)
                for p in CANDIDATES for n in SELECTION_SEEDS}
    if stage == "evaluation":
        return {(s, p, n) for s in PHASE_COMPOSITIONS
                for p in POLICIES for n in EVAL_SEEDS}
    raise ValueError(stage)


def finite(value, positive=False, nonnegative=False):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
        or not math.isfinite(value) or positive and value <= 0
        or nonnegative and value < 0):
        raise ValueError(f"유한 숫자 범위 위반: {value!r}")


def validate_row(row, stage, selected=None, payload=160):
    key = (row.get("scenario"), row.get("policy"), row.get("seed"))
    if payload not in PAYLOADS or row.get("vo_msdu_bytes") != payload or row.get("vo_flow") != {"msdu_bytes":payload, "split_bytes":1500}:
        raise ValueError(f"{key}: 실제 VO 흐름 크기 불일치")
    if key not in axes(stage):
        raise ValueError(f"계획 밖 축: {key}")
    if (row.get("episode_us"), row.get("window_us"), row.get("num_windows")) != (18_000_000, 1_000_000, 18):
        raise ValueError(f"{key}: 시간 축 불일치")
    if not isinstance(row.get("fingerprint"), str) or not HEX64.fullmatch(row["fingerprint"]):
        raise ValueError(f"{key}: 지문 불일치")
    finite(row.get("wall_s"), nonnegative=True)
    try:
        start = datetime.fromisoformat(row["started_utc"])
        finish = datetime.fromisoformat(row["finished_utc"])
        if start.utcoffset() is None or finish.utcoffset() is None or finish < start or not row["hostname"]:
            raise ValueError("실행 시간/호스트 불일치")
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{key}: 실행 시간/호스트 누락") from None
    labels = (f"p1-vo{COMPOSITIONS[key[0]][0]}-be{COMPOSITIONS[key[0]][1]}",) if key[0] in COMPOSITIONS else phase_labels(key[0])
    phases = row.get("phases")
    if not isinstance(phases, list) or tuple(p.get("label") for p in phases) != labels:
        raise ValueError(f"{key}: 구간 축 불일치")
    for i, phase in enumerate(phases):
        start = 1_000_000 if i == 0 else i*6_000_000
        end = 18_000_000 if key[0] in COMPOSITIONS else (i+1)*6_000_000
        comp = key[0] if key[0] in COMPOSITIONS else PHASE_COMPOSITIONS[key[0]][i]
        if phase.get("kpi_sta_ids") != list(range(1, COMPOSITIONS[comp][0] + 1)):
            raise ValueError(f"{key}: 구간 VO 모집단 불일치")
        if (phase.get("start_us"), phase.get("end_us")) != (start, end):
            raise ValueError(f"{key}: 구간 경계 불일치")
    summary = row.get("config_summary", {})
    if (summary.get("num_sta_total"), summary.get("num_vo_total"), summary.get("seed"), summary.get("seed_was_given")) != (24, 12, key[2], True):
        raise ValueError(f"{key}: 설정 요약 불일치")
    episode_p95 = row.get("kpi", {}).get("worst_vo_p95_us")
    # 정적 VO 4명 구성은 나머지 VO STA가 에피소드 내내 비활성이므로 전체 12명 KPI가 미정의다.
    if key[0] == "vo4_be12":
        if episode_p95 is not None:
            raise ValueError(f"{key}: 비활성 VO를 포함한 전체 KPI는 미정의여야 한다")
    else:
        finite(episode_p95, positive=True)
    kpis = row.get("phase_kpi")
    if not isinstance(kpis, dict) or set(kpis) != set(labels):
        raise ValueError(f"{key}: 구간 KPI 불일치")
    for p in kpis.values():
        finite(p.get("worst_vo_p95_us"), positive=True)
        for field in ("be_txops", "be_txops_sta", "be_txops_ap", "vo_drops_retry", "vo_drops_lifetime"):
            finite(p.get(field), nonnegative=True)
        if not math.isclose(p["be_txops"], p["be_txops_sta"]+p["be_txops_ap"], abs_tol=1e-9):
            raise ValueError(f"{key}: BE TXOP 합계 불일치")
    samples, decisions = row.get("window_vo_samples"), row.get("decisions")
    if not isinstance(samples, list) or len(samples) != 18 or not isinstance(decisions, list) or len(decisions) != 18:
        raise ValueError(f"{key}: 창별 원자료 누락")
    for i, window in enumerate(samples):
        if not isinstance(window, dict):
            raise ValueError(f"{key}: 원표본 구조 불일치")
        for values in window.values():
            if not isinstance(values, list):
                raise ValueError(f"{key}: 원표본 구조 불일치")
            for value in values:
                finite(value, nonnegative=True)
        decision = decisions[i]
        if i > 0:
            obs = decision.get("obs")
            active = obs.get("num_active_pedca") if isinstance(obs, dict) else None
            if isinstance(active, bool) or not isinstance(active, int) or not 0 <= active <= 12:
                raise ValueError(f"{key}: 활성 P-EDCA 관측 누락")
        if decision.get("rejection") is not None:
            raise ValueError(f"{key}: 행동 거부")
        if (decision.get("window"), decision.get("start_us"), decision.get("end_us")) != (i, i*1_000_000, (i+1)*1_000_000):
            raise ValueError(f"{key}: 결정 로그 시간 축 불일치")
    for i, phase in enumerate(phases):
        start = phase["start_us"] // 1_000_000
        end = phase["end_us"] // 1_000_000
        population = phase["kpi_sta_ids"]
        merged = {sta: [v for window in samples[start:end] for v in window.get(str(sta), [])] for sta in population}
        actual, _ = worst_sta_percentile(merged, 95)
        if not math.isfinite(actual) or not math.isclose(actual, kpis[phase["label"]]["worst_vo_p95_us"], rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"{key}: 구간 VO 원표본과 KPI 불일치")
    if stage == "selection" or selected is not None:
        expected = {}
        if key[1] == "P2":
            expected = {i: selected["p2_by_composition"][c] for i, c in zip((1, 6, 12), PHASE_COMPOSITIONS[key[0]])}
        elif key[1] != "P0":
            chosen = selected["p1star_by_scenario"][key[0]] if key[1] == "P1star" else key[1]
            expected = {1: chosen}
        effective = parse_combo_label(CANDIDATES["M4"])
        for i, decision in enumerate(decisions):
            action = ({"kind": "param", **jsonable(ParamAction(pedca=parse_combo_label(CANDIDATES[expected[i]])).to_dict())} if i in expected else None)
            if decision.get("action") != action or decision.get("applied") != (action is not None):
                raise ValueError(f"{key}: 고정 정책 행동 불일치 창 {i}")
            if action is not None:
                effective = action["pedca"]
            if i and effective is not None:
                try:
                    actual = decision["info"]["bss_params"][0]["pedca"]
                except (KeyError, IndexError, TypeError):
                    raise ValueError(f"{key}: 적용 파라미터 누락") from None
                if any(actual.get(k) != v for k, v in effective.items()):
                    raise ValueError(f"{key}: 실제 적용 파라미터 불일치 창 {i}")
    if not isinstance(row.get("source_sha256"), dict) or not HEX64.fullmatch(str(row.get("plan_sha256"))):
        raise ValueError(f"{key}: 실행 계보 누락")
    return key


def row_file(key):
    return f"{key[0]}__{key[1]}__{key[2]}.json"


def validate_execution(manifest, plan_path=None):
    """기록된 실행 커밋에 소스와 계획이 실제로 있었는지 확인한다."""
    head = manifest.get("execution_git_sha")
    sources = manifest.get("source_sha256")
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("실행 커밋 SHA 누락")
    if not isinstance(sources, dict) or not sources or any(not isinstance(k, str) or not HEX64.fullmatch(str(v)) for k,v in sources.items()):
        raise ValueError("실행 소스 SHA 누락")
    for name, digest in sources.items():
        if sha(git("show", f"{head}:{name}")) != digest:
            raise ValueError(f"실행 커밋 소스 불일치: {name}")
    if plan_path is not None:
        name = Path(plan_path).resolve().relative_to(REPO).as_posix()
        if sha(git("show", f"{head}:{name}")) != manifest.get("plan_sha256"):
            raise ValueError("실행 커밋 계획 불일치")


def checkpoint(out, stage, complete=False, selected=None, plan_path=None, payload=160):
    out = Path(out)
    path, directory = out/f"{stage}_manifest.json", out/stage
    if not path.exists():
        if directory.exists() and list(directory.iterdir()):
            raise ValueError(f"{stage}: manifest 없는 행")
        return {}, None
    manifest = read_json(path)
    if manifest.get("stage") != stage or manifest.get("format") != 1 or not isinstance(manifest.get("rows"), dict):
        raise ValueError(f"{stage}: manifest 구조")
    if manifest.get("vo_msdu_bytes") != payload:
        raise ValueError(f"{stage}: 크기 혼입")
    validate_execution(manifest, plan_path)
    files = {p.name for p in directory.iterdir()} if directory.exists() else set()
    if files != set(manifest["rows"]):
        raise ValueError(f"{stage}: 고아 또는 누락 행")
    expected = {row_file(key) for key in axes(stage)}
    if not files <= expected or complete and files != expected:
        raise ValueError(f"{stage}: 결과 축 불일치")
    rows = {}
    for name, digest in manifest["rows"].items():
        file = directory/name
        if not HEX64.fullmatch(str(digest)) or file_sha(file) != digest:
            raise ValueError(f"{stage}: 행 SHA 불일치")
        row = read_json(file)
        key = validate_row(row, stage, selected, payload)
        if row_file(key) != name or key in rows:
            raise ValueError(f"{stage}: 행 키 불일치")
        if row["source_sha256"] != manifest.get("source_sha256") or row["plan_sha256"] != manifest.get("plan_sha256"):
            raise ValueError(f"{stage}: 행 계보 불일치")
        rows[key] = row
    return rows, manifest


def scenario(name, payload=160):
    if name in COMPOSITIONS:
        vo, be = COMPOSITIONS[name]
        return s3_static_intel(vo, be, vo_msdu_bytes=payload, name=name)
    phases = S3A_DEFAULT_PHASES if name == "S3a" else S3B_DEFAULT_PHASES
    return s3_density_intel(phases=phases, vo_msdu_bytes=payload, name=name)


def policy(name, scenario_name, selected=None):
    if name == "P0":
        return PolicySpec(name, DefaultPolicy)
    if name == "P2":
        schedule = [(t*1_000_000, ParamAction(pedca=parse_combo_label(CANDIDATES[selected["p2_by_composition"][comp]])))
                    for t, comp in zip((0, 6, 12), PHASE_COMPOSITIONS[scenario_name])]
        return PolicySpec(name, functools.partial(ScheduledParamsPolicy, schedule))
    chosen = selected["p1star_by_scenario"][scenario_name] if name == "P1star" else name
    return PolicySpec(name, functools.partial(FixedParamsPolicy, ParamAction(pedca=parse_combo_label(CANDIDATES[chosen]))))


def worker(task):
    name, pol, seed, selected, plan_digest, sources, payload = task
    started = datetime.now(timezone.utc).isoformat()
    observed = {}
    def inspect(env, _policy):
        bsses = env.sim.cfg.bss
        if len(bsses) != 1 or len(bsses[0].vo_flows) != 1:
            raise ValueError("VO 흐름 설정 불일치")
        flow = bsses[0].vo_flows[0]
        observed.update(msdu_bytes=flow.msdu_bytes, split_bytes=flow.split_bytes)
        if observed != {"msdu_bytes": payload, "split_bytes": 1500}:
            raise ValueError("실제 VO 흐름 크기 불일치")
    ep = run_episode(scenario(name, payload), policy(pol, name, selected), seed, inspect=inspect)
    if not observed:
        raise ValueError("VO 흐름 검증 누락")
    return jsonable(dict(scenario=ep.scenario, policy=ep.policy, seed=ep.seed,
        episode_us=ep.episode_us, window_us=ep.window_us, num_windows=ep.num_windows,
        wall_s=ep.wall_s, fingerprint=ep.fingerprint, kpi=ep.kpi, phase_kpi=ep.phase_kpi,
        phases=ep.phases, window_vo_samples=ep.window_vo_samples, decisions=ep.decisions,
        config_summary=ep.config_summary, source_sha256=sources, plan_sha256=plan_digest,
        started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(), hostname=socket.gethostname(),
        vo_msdu_bytes=payload, vo_flow=observed))


def run_stage(stage, out, plan_digest, sources, selected=None, workers=12, resume=False, plan_path=None, payload=160):
    out = Path(out)
    if workers < 1:
        raise ValueError("workers는 1 이상")
    out.mkdir(parents=True, exist_ok=True)
    lock = out/f".{stage}.lock"
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, f"{os.getpid()}\n".encode())
        os.close(fd)
        rows, manifest = checkpoint(out, stage, selected=selected, plan_path=plan_path, payload=payload)
        head = git("rev-parse", "HEAD").decode().strip()
        if manifest is not None:
            if (not resume or manifest.get("plan_sha256") != plan_digest
                or manifest.get("source_sha256") != sources
                or manifest.get("execution_git_sha") != head):
                raise ValueError(f"{stage}: 명시적 재개 또는 계획/소스/커밋 일치 필요")
        else:
            manifest = dict(format=1, stage=stage, rows={}, plan_sha256=plan_digest,
                            source_sha256=sources, execution_git_sha=head, vo_msdu_bytes=payload)
            atomic_json(out/f"{stage}_manifest.json", manifest)
        tasks = [(s,p,n,selected,plan_digest,sources,payload) for s,p,n in sorted(axes(stage)-set(rows))]
        if tasks:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(worker, task): task[:3] for task in tasks}
                for future in as_completed(futures):
                    committed_sources(sources)
                    if plan_path is not None and committed(plan_path) != plan_digest:
                        raise ValueError("실행 중 계획 변경")
                    row = future.result()
                    key = validate_row(row, stage, selected, payload)
                    if key != futures[future]:
                        raise ValueError(f"{stage}: 워커 결과 키 불일치")
                    file = out/stage/row_file(key)
                    if file.exists():
                        raise ValueError(f"{stage}: 중복 결과 파일")
                    atomic_json(file, row)
                    manifest["rows"][file.name] = file_sha(file)
                    atomic_json(out/f"{stage}_manifest.json", manifest)
        committed_sources(sources)
        if plan_path is not None and committed(plan_path) != plan_digest:
            raise ValueError("실행 중 계획 변경")
        return checkpoint(out, stage, complete=True, selected=selected, plan_path=plan_path, payload=payload)[0]
    finally:
        lock.unlink(missing_ok=True)


def select(rows, plan_digest, payload=160):
    if any(row.get("vo_msdu_bytes") != payload for row in rows.values()):
        raise ValueError("선택 크기 혼입")
    if set(rows) != axes("selection"):
        raise ValueError("선택 150행 미완료")
    selected, refs = {}, {}
    for comp, (vo, be) in COMPOSITIONS.items():
        phase = f"p1-vo{vo}-be{be}"
        scores = {name: mean(rows[comp,name,seed]["phase_kpi"][phase]["worst_vo_p95_us"]
                             for seed in SELECTION_SEEDS) for name in CANDIDATES}
        selected[comp] = min(CANDIDATES, key=lambda n: (scores[n], list(CANDIDATES).index(n)))
        refs[comp] = scores[selected[comp]]
    p1, scores = {}, {}
    for scen in PHASE_COMPOSITIONS:
        scores[scen] = {}
        for name in CANDIDATES:
            values = [max(rows[scen,name,seed]["phase_kpi"][phase]["worst_vo_p95_us"]/refs[comp]-1
                          for phase,comp in zip(phase_labels(scen), PHASE_COMPOSITIONS[scen]))
                      for seed in SELECTION_SEEDS]
            scores[scen][name] = mean(values)
        p1[scen] = min(CANDIDATES, key=lambda n: (scores[scen][n], list(CANDIDATES).index(n)))
    return dict(format=1, vo_msdu_bytes=payload, plan_sha256=plan_digest, p2_by_composition=selected,
                static_reference_mean_us=refs, p1star_by_scenario=p1, p1star_scores=scores)


def eval_value(selected, selection_manifest_sha, plan_digest, gate=None):
    return dict(format=1, vo_msdu_bytes=selected["vo_msdu_bytes"], plan_sha256=plan_digest, selection_manifest_sha256=selection_manifest_sha,
        selection=selected, gate=gate, policies=list(POLICIES), seeds=list(EVAL_SEEDS),
        comparisons=[dict(scenario=s, phase=p, candidate="P1star", reference="P2")
                     for s in PHASE_COMPOSITIONS for p in phase_labels(s)])


def freeze_eval(selected, selection_manifest_sha, plan_digest, path=EVAL_PLAN, gate=None):
    value = eval_value(selected, selection_manifest_sha, plan_digest, gate)
    if Path(path).exists():
        if read_json(path) != value:
            raise ValueError("기존 평가 계획이 선택 결과와 다르다")
    else:
        atomic_json(path, value)
    return file_sha(path)


def verify_eval_plan(path, selected, selection_manifest_sha, plan_digest, require_commit=False, gate=None):
    if read_json(path) != eval_value(selected, selection_manifest_sha, plan_digest, gate):
        raise ValueError("동결 평가 계획 불일치")
    return committed(path) if require_commit else file_sha(path)


def ci(values):
    values = list(values)
    if len(values) != 5:
        raise ValueError("평가 seed 5개 필요")
    m = mean(values)
    h = 2.776*stdev(values)/math.sqrt(5)
    return dict(n=5, mean=m, ci95_low=m-h, ci95_high=m+h)


def relative(values, refs):
    base = mean(refs)
    return None if base == 0 else 100*(mean(values)-base)/base


def transition_p95(row, boundary):
    active = COMPOSITIONS[PHASE_COMPOSITIONS[row["scenario"]][boundary//6]][0]
    windows = row["window_vo_samples"][boundary:boundary+2]
    per_sta = {i: [delay for w in windows for delay in w.get(str(i), w.get(i, []))]
               for i in range(1,active+1)}
    value, _ = worst_sta_percentile(per_sta, 95)
    return value if math.isfinite(value) else None


def parameter_changes(decisions):
    """첫 적용 이후 직전 적용값과 실제로 다른 횟수."""
    actions = [d["action"] for d in decisions if d.get("applied")]
    return sum(a != b for a, b in zip(actions, actions[1:]))


def summarize(rows, eval_digest, payload=160, gate=None):
    if any(row.get("vo_msdu_bytes") != payload for row in rows.values()):
        raise ValueError("평가 크기 혼입")
    if set(rows) != axes("evaluation"):
        raise ValueError("평가 50행 미완료")
    report = dict(format=1, vo_msdu_bytes=payload, eval_plan_sha256=eval_digest, gate=gate,
        gate_applicable=(payload in gate["gate_scope"] if gate is not None else None),
        method="paired seed Student-t CI95, n=5, t=2.776; six prespecified comparisons; no multiplicity adjustment",
        scenarios={})
    for scen in PHASE_COMPOSITIONS:
        phases = {}
        for phase in phase_labels(scen):
            ref = [rows[scen,"P2",seed]["phase_kpi"][phase]["worst_vo_p95_us"] for seed in EVAL_SEEDS]
            policies = {}
            for pol in POLICIES:
                ps = [rows[scen,pol,seed]["phase_kpi"][phase] for seed in EVAL_SEEDS]
                values = [p["worst_vo_p95_us"] for p in ps]
                be = {}
                for field in ("be_txops", "be_txops_sta", "be_txops_ap"):
                    x = [p[field] for p in ps]
                    y = [rows[scen,"P0",seed]["phase_kpi"][phase][field] for seed in EVAL_SEEDS]
                    be[field] = dict(value=ci(x), reference=ci(y),
                                     paired_delta=ci(a-b for a,b in zip(x,y)),
                                     relative_change_pct=relative(x,y), reference_policy="P0", loss_at_least_10pct=(None if relative(x,y) is None else relative(x,y) <= -10))
                policies[pol] = dict(p95_us=ci(values), reference_p95_us=ci(ref),
                    paired_delta_us=ci(a-b for a,b in zip(values,ref)),
                    relative_regret_pct=relative(values,ref), per_seed_relative_regret_pct=ci(100*(a/b-1) for a,b in zip(values,ref)), be=be,
                    vo_drops_total=sum(p["vo_drops_retry"]+p["vo_drops_lifetime"] for p in ps))
            p1 = policies["P1star"]
            pct = 10 if gate is None else gate["gate_threshold_pct"]
            absolute = None if gate is None else gate["absolute_ms_threshold"]
            passes = (p1["relative_regret_pct"] >= pct and p1["paired_delta_us"]["ci95_low"] > 0
                      and (absolute is None or p1["paired_delta_us"]["mean"] / 1000 >= absolute))
            phases[phase] = dict(policies=policies, gate_numeric_conditions_met=passes,
                                 gate_pass=None if gate is not None and payload not in gate["gate_scope"] else passes)
        regret, mean_regret, transitions, changes, episode_p95 = {}, {}, {}, {}, {}
        for pol in POLICIES:
            seed_regrets = [max(100*(rows[scen,pol,seed]["phase_kpi"][phase]["worst_vo_p95_us"]/
                                     rows[scen,"P2",seed]["phase_kpi"][phase]["worst_vo_p95_us"]-1)
                                for phase in phase_labels(scen)) for seed in EVAL_SEEDS]
            regret[pol] = ci(seed_regrets)
            mean_regret[pol] = ci(mean(100*(rows[scen,pol,seed]["phase_kpi"][phase]["worst_vo_p95_us"] /
                         rows[scen,"P2",seed]["phase_kpi"][phase]["worst_vo_p95_us"]-1)
                         for phase in phase_labels(scen)) for seed in EVAL_SEEDS)
            transitions[pol] = {}
            for boundary in (6,12):
                values = [transition_p95(rows[scen,pol,seed], boundary) for seed in EVAL_SEEDS]
                transitions[pol][str(boundary)] = None if any(v is None for v in values) else ci(values)
            episode_p95[pol] = ci(rows[scen,pol,seed]["kpi"]["worst_vo_p95_us"] for seed in EVAL_SEEDS)
            changes[pol] = [parameter_changes(rows[scen,pol,seed]["decisions"]) for seed in EVAL_SEEDS]
        report["scenarios"][scen] = dict(phases=phases, max_phase_regret_pct=regret, mean_phase_regret_pct=mean_regret,
            transition_worst_sta_p95_us=transitions, episode_worst_sta_p95_us=episode_p95, policy_changes=changes,
            observation_logs_retained=True,
            gate_draft=("NOT APPLICABLE" if gate is not None and payload not in gate["gate_scope"] else
                        "PASS" if any(p["gate_pass"] for p in phases.values()) else "NOT PASSED (not equivalence)"))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan","dry-run","select","freeze-eval","evaluate","summarize"))
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--eval-plan", type=Path)
    parser.add_argument("--vo-msdu-bytes", type=int, choices=PAYLOADS, default=160)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    payload = args.vo_msdu_bytes
    root = args.out
    args.out = root / f"msdu{payload}"
    if args.eval_plan is None:
        args.eval_plan = args.plan.parent / f"msdu{payload}" / "eval_plan.json"
    if args.stage == "plan":
        print(create_plan(args.plan)); return
    if args.stage == "dry-run":
        if args.workers < 1:
            raise ValueError("workers는 1 이상")
        print(json.dumps(dict(selection_runs=150,evaluation_runs=50,workers=args.workers,
            estimated_worker_hours=200*371/args.workers/3600,
            payloads=list(PAYLOADS), total_selection_runs=450, total_evaluation_runs=150,
            estimated_total_hours=600*371/args.workers/3600, estimate_note="371 s per episode simple estimate; not measured for these payloads",
            plan_exists=args.plan.exists(), approval_exists=(root/"approval.json").exists(),
            eval_plan_exists=args.eval_plan.exists()), ensure_ascii=False, indent=2)); return
    plan_digest = verify_plan(args.plan, require_commit=True)
    approval = verify_approval(root/"approval.json", plan_digest)
    gate = dict(gate_threshold_pct=approval["decisions"]["gate_threshold_pct"],
                gate_scope=approval["gate_scope"], absolute_ms_threshold=approval["absolute_ms_threshold"])
    sources = source_hashes()
    committed_sources(sources)
    if args.stage == "select":
        rows = run_stage("selection", args.out, plan_digest, sources, workers=args.workers, resume=args.resume, plan_path=args.plan, payload=payload)
        result = select(rows, plan_digest, payload)
        atomic_json(args.out/"selection.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2)); return
    rows, manifest = checkpoint(args.out, "selection", complete=True, plan_path=args.plan, payload=payload)
    if manifest["plan_sha256"] != plan_digest or manifest["source_sha256"] != sources:
        raise ValueError("선택 실행 계보 불일치")
    selected = select(rows, plan_digest, payload)
    if read_json(args.out/"selection.json") != selected:
        raise ValueError("선택 요약과 원자료 불일치")
    selection_sha = file_sha(args.out/"selection_manifest.json")
    if args.stage == "freeze-eval":
        print(freeze_eval(selected, selection_sha, plan_digest, args.eval_plan, gate)); return
    eval_digest = verify_eval_plan(args.eval_plan, selected, selection_sha, plan_digest, require_commit=True, gate=gate)
    if args.stage == "evaluate":
        print(len(run_stage("evaluation", args.out, eval_digest, sources, selected,
                            workers=args.workers, resume=args.resume, plan_path=args.eval_plan, payload=payload))); return
    evaluated, eval_manifest = checkpoint(args.out, "evaluation", complete=True, selected=selected, plan_path=args.eval_plan, payload=payload)
    if eval_manifest["plan_sha256"] != eval_digest or eval_manifest["source_sha256"] != sources:
        raise ValueError("평가 실행 계보 불일치")
    result = summarize(evaluated, eval_digest, payload, gate)
    atomic_json(args.out/"summary.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
