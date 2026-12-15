"""선택된 P-EDCA 후보의 교차 구성 실행 계획·실행·paired 요약."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import density_judgment as dj
from experiments import oracle_grid as og
from pedca_sim.harness.report import mean_ci95

SEEDS = (1, 2, 3)
FIXED = dj.FIXED
DEFAULT = og.DEFAULT_COMBO.label
NEW_CELLS = tuple((n, v, m) for n, v, m in (
    (4, 4, 160), (8, 4, 160), (12, 4, 160),
    *((16, v, m) for v in (4, 8, 12, 16) for m in (1600, 16000)),
))
REUSE_CELLS = tuple((16, v, 160) for v in dj.DENSITIES)
SOURCE_FILES = ("experiments/oracle_grid.py", "experiments/density_judgment.py",
                "experiments/density_crosscheck.py")
MAIN_METRIC = "worst_vo_p95_us"
OUT_COLUMNS = (
    "cell_id", "kind", "num_sta", "num_vo", "vo_msdu_bytes", "combo", "role", "candidate_set_best",
    "seed_n", "p95_mean_us", "p95_ci95_low_us", "p95_ci95_high_us", "gain_pct",
    "delta_set_best_mean_us", "delta_set_best_ci95_low_us", "delta_set_best_ci95_high_us",
    "relative_set_best_pct", "p99_mean_us", "p99_ci95_low_us", "p99_ci95_high_us",
    "be_txops_delta_mean", "be_txops_delta_ci95_low", "be_txops_delta_ci95_high", "be_txops_change_pct",
    "be_txops_sta_delta_mean", "be_txops_sta_delta_ci95_low", "be_txops_sta_delta_ci95_high", "be_txops_sta_change_pct",
    "be_txops_ap_delta_mean", "be_txops_ap_delta_ci95_low", "be_txops_ap_delta_ci95_high", "be_txops_ap_change_pct",
    "ap_txop_share_delta_mean", "ap_txop_share_delta_ci95_low", "ap_txop_share_delta_ci95_high",
    "vo_drops_total", "k1_i_candidate_gap", "k1_i_relative_gap_ge_10pct",
    "k1_ii_candidate_not_better_default", "k1_ii_default_paired_ci_excludes_zero",
    "k1_be_total_drop_ge_10pct", "k1_be_sta_drop_ge_10pct", "k1_be_ap_drop_ge_10pct",
    "k1_vo_drop", "k2_candidate_latency_condition", "k3_wide_ci",
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def source_hashes() -> dict[str, str]:
    """현재 트리의 시뮬레이터 소스와 실행·판정 스크립트를 직접 해시한다."""
    root = repo_root()
    files = sorted((root / "pedca_sim").rglob("*.py"))
    files.extend(root / name for name in SOURCE_FILES)
    return {p.relative_to(root).as_posix(): sha256(p) for p in sorted(set(files))}


def kst_now() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def load_density_rows(root: Path):
    rows_by_density = {}
    sources = []
    combos = og.coarse_grid()
    for density in dj.DENSITIES:
        path = (root / f"oracle_grid_density_vo{density}" / "runs.csv").resolve()
        if not path.is_file():
            raise ValueError(f"밀도 {density} 원본 CSV가 없다: {path}")
        rows, bad = og.load_runs(path)
        if bad:
            raise ValueError(f"{path}: 손상 행 {bad}개")
        dj.validate_rows(rows, density, combos, SEEDS)
        rows_by_density[density] = rows
        sources.append({"num_vo": density, "path": str(path), "sha256": sha256(path), "rows": len(rows)})
    return rows_by_density, sources


def choose_candidates(rows_by_density):
    reasons: dict[str, list[str]] = {DEFAULT: ["기본값"]}
    for label in FIXED:
        reasons.setdefault(label, []).append("고정 권고")
    grid = og.coarse_grid()
    for density in dj.DENSITIES:
        stats = og.combo_stats(rows_by_density[density], grid, [16], SEEDS)[16]
        best = og.ranked(stats)[0]
        best_a2 = og.best_of(stats, lambda combo: combo.aifsn == 2)
        reasons.setdefault(best.combo.label, []).append(f"VO {density} 전체 최선")
        reasons.setdefault(best_a2.combo.label, []).append(f"VO {density} AIFSN 2 최선")
    labels = [c.label for c in grid if c.label in reasons]
    if len(labels) > 11 or not set((DEFAULT, *FIXED)) <= set(labels):
        raise ValueError("후보 집합이 기대한 기본값·고정 권고·밀도별 최선 구성을 벗어났다")
    return labels, {label: reasons[label] for label in labels}


def make_plan(root: Path, out: Path, density_run_manifest: Path | None = None) -> dict:
    root, out = root.resolve(), out.resolve()
    if root == out or out in root.parents:
        raise ValueError("추가 결과 out이 원 결과 root 자체이거나 상위 경로일 수 없다")
    rows_by_density, sources = load_density_rows(root)
    labels, reasons = choose_candidates(rows_by_density)
    current_sources = source_hashes()
    density_lineage = {"status": "unverified", "snapshot": None}
    if density_run_manifest is not None:
        snapshot = dj.validate_run_manifest(density_run_manifest.resolve(), sources)
        expected = {name: digest for name, digest in current_sources.items()
                    if name.startswith("pedca_sim/") or name == "experiments/oracle_grid.py"}
        recorded = {name: digest for name, digest in snapshot["source_sha256"].items()
                    if name.startswith("pedca_sim/") or name == "experiments/oracle_grid.py"}
        if ("experiments/oracle_grid.py" not in recorded or
            not any(name.startswith("pedca_sim/") for name in recorded)):
            raise ValueError("밀도 실행 manifest에 oracle_grid와 simulator 소스 SHA가 모두 필요하다")
        if any(name not in expected or expected[name] != digest for name, digest in recorded.items()):
            raise ValueError("밀도 실행 manifest의 simulator/oracle 소스 SHA가 현재 코드와 다르다")
        density_lineage = {"status": "verified", "snapshot": snapshot}
    cells = []
    for n, v, msdu in NEW_CELLS:
        cell_out = (out / f"n{n}_vo{v}_msdu{msdu}").resolve()
        cell = dict(cell_id=f"n{n}_vo{v}_msdu{msdu}", kind="new", num_sta=n,
                    num_vo=v, vo_msdu_bytes=msdu, out=str(cell_out))
        cell["command"] = build_oracle_template({**cell, "out_root": str(out)}, labels, list(SEEDS), 12)
        cells.append(cell)
    for n, v, msdu in REUSE_CELLS:
        src = next(item for item in sources if item["num_vo"] == v)
        cells.append(dict(cell_id=f"n{n}_vo{v}_msdu{msdu}", kind="reuse", num_sta=n,
                          num_vo=v, vo_msdu_bytes=msdu, source_csv=src["path"],
                          source_sha256=src["sha256"]))
    return {
        "format": 1,
        "selection": "기본값 + 고정 권고 2개 + 각 원밀도의 전체 최선/AIFSN 2 최선 합집합",
        "candidate_labels": labels,
        "candidate_reasons": reasons,
        "candidate_scope": "72개 coarse 원그리드 전체 재탐색이 아닌 선택 후보 교차검증",
        "coarse_grid_labels": [c.label for c in og.coarse_grid()],
        "candidate_is_coarse_subset": True,
        "source_csvs": sources,
        "simulator_and_runner_source_sha256": source_hashes(),
        "density_run_lineage": density_lineage,
        "seeds": list(SEEDS), "episode_us": 5_000_000, "bandwidth_mhz": 80,
        "workers_default": 12,
        "new_cells": cells[:len(NEW_CELLS)],
        "reuse_cells": cells[len(NEW_CELLS):],
        "new_run_count_max": len(NEW_CELLS) * len(labels) * len(SEEDS),
        "reuse_run_count": len(REUSE_CELLS) * len(labels) * len(SEEDS),
        "output_root": str(out),
        "created_kst": kst_now(),
    }


def create_or_check_plan(root: Path, out: Path,
                         density_run_manifest: Path | None = None) -> Path:
    plan = make_plan(root, out, density_run_manifest)
    path = out.resolve() / "plan.json"
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        # 생성시각만 다르게 해도 동일한 계획으로 취급한다.
        old.pop("created_kst", None)
        proposed = dict(plan)
        proposed.pop("created_kst", None)
        if old != proposed:
            raise ValueError(f"기존 plan.json이 새 계획과 다르므로 덮지 않는다: {path}")
        return path
    write_json(path, plan)
    return path


def check_plan_sources(plan: dict) -> None:
    if source_hashes() != plan["simulator_and_runner_source_sha256"]:
        raise ValueError("시뮬레이터/oracle/판정 소스가 plan.json 이후 바뀌었다")
    for item in plan["source_csvs"]:
        path = Path(item["path"])
        if not path.is_file() or sha256(path) != item["sha256"]:
            raise ValueError(f"원본 density CSV가 plan.json 이후 바뀌었거나 없다: {path}")
    source_root = Path(plan["source_csvs"][0]["path"]).parent.parent
    current_rows, current_sources = load_density_rows(source_root)
    labels, reasons = choose_candidates(current_rows)
    if labels != plan["candidate_labels"] or reasons != plan["candidate_reasons"] or current_sources != plan["source_csvs"]:
        raise ValueError("plan의 후보 선택이 해시 고정된 원밀도 CSV에서 재현되지 않는다")


def build_oracle_template(cell: dict, labels: list[str], seeds: list[int], workers: int) -> list[str]:
    """계획에 저장할 호스트 독립형 실행 명령 템플릿을 만든다."""
    return ["python3", "experiments/oracle_grid.py",
            "--coarse", "--combos", ",".join(labels), "--stas", str(cell["num_sta"]),
            "--num-vo", str(cell["num_vo"]), "--msdu", str(cell["vo_msdu_bytes"]),
            "--seeds", ",".join(map(str, seeds)), "--workers", str(workers),
            "--out", str((Path(cell["out_root"]) / cell["cell_id"]).resolve())]


def build_oracle_command(cell: dict, labels: list[str], seeds: list[int], workers: int) -> list[str]:
    """저장 템플릿과 같은 인자를 현재 Python 및 저장소 cwd로 실행한다."""
    template = build_oracle_template(cell, labels, seeds, workers)
    return [sys.executable, "experiments/oracle_grid.py", *template[2:]]


def validate_plan(plan: dict) -> None:
    """plan.json의 immutable한 실험 설계와 경로를 현재 코드의 상수에 대조한다."""
    grid = og.coarse_grid()
    grid_labels = [combo.label for combo in grid]
    labels = plan.get("candidate_labels")
    if (plan.get("format") != 1 or not isinstance(labels, list) or not labels or
        len(labels) != len(set(labels)) or not set(labels) <= set(grid_labels) or
        plan.get("coarse_grid_labels") != grid_labels or plan.get("candidate_is_coarse_subset") is not True or
        not {DEFAULT, *FIXED} <= set(labels) or len(labels) > 11):
        raise ValueError("plan 후보가 중복/범위 밖이거나 coarse/default/fixed 조건을 만족하지 않는다")
    if not isinstance(plan.get("candidate_reasons"), dict) or set(plan["candidate_reasons"]) != set(labels):
        raise ValueError("plan 후보 선택 근거가 candidate_labels와 다르다")
    if not isinstance(plan.get("simulator_and_runner_source_sha256"), dict) or not plan["simulator_and_runner_source_sha256"]:
        raise ValueError("plan의 simulator/oracle 소스 SHA가 없다")
    for name, digest in plan["simulator_and_runner_source_sha256"].items():
        if not isinstance(name, str) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("plan의 소스 SHA 형식이 잘못됐다")
    lineage = plan.get("density_run_lineage")
    if not isinstance(lineage, dict) or lineage.get("status") not in ("verified", "unverified"):
        raise ValueError("plan density-run lineage 상태가 잘못됐다")
    if (lineage["status"] == "verified") != isinstance(lineage.get("snapshot"), dict):
        raise ValueError("plan density-run lineage snapshot이 상태와 맞지 않는다")
    if (plan.get("seeds") != list(SEEDS) or plan.get("episode_us") != 5_000_000 or
        plan.get("bandwidth_mhz") != 80 or plan.get("workers_default") != 12):
        raise ValueError("plan의 seed/episode/bandwidth/workers 기본값이 고정 설계와 다르다")
    if plan.get("new_cells") is None or plan.get("reuse_cells") is None:
        raise ValueError("plan의 새/재사용 셀 목록이 없다")
    if len(plan["new_cells"]) != 11 or len(plan["reuse_cells"]) != 4:
        raise ValueError("plan은 정확히 새 셀 11개와 재사용 셀 4개여야 한다")
    output_root = Path(plan.get("output_root", "")).resolve()
    if not output_root.is_absolute() or not isinstance(plan.get("source_csvs"), list) or len(plan["source_csvs"]) != 4:
        raise ValueError("plan의 output_root 또는 원 CSV 네 개가 올바르지 않다")
    for density, source in zip(dj.DENSITIES, plan["source_csvs"]):
        expected_name = f"oracle_grid_density_vo{density}"
        if (source.get("num_vo") != density or Path(source.get("path", "")).name != "runs.csv" or
            Path(source["path"]).parent.name != expected_name or not Path(source["path"]).is_absolute() or
            not re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256", ""))) or source.get("rows") != 216):
            raise ValueError("plan 원 density CSV 경로/hash/행 수가 예상과 다르다")
    expected_new = [dict(zip(("num_sta", "num_vo", "vo_msdu_bytes"), triple)) for triple in NEW_CELLS]
    expected_reuse = [dict(zip(("num_sta", "num_vo", "vo_msdu_bytes"), triple)) for triple in REUSE_CELLS]
    for cells, expected, kind in ((plan["new_cells"], expected_new, "new"),
                                  (plan["reuse_cells"], expected_reuse, "reuse")):
        for cell, values in zip(cells, expected):
            cell_id = f"n{values['num_sta']}_vo{values['num_vo']}_msdu{values['vo_msdu_bytes']}"
            if any(cell.get(k) != v for k, v in values.items()) or cell.get("cell_id") != cell_id or cell.get("kind") != kind:
                raise ValueError("plan 셀 구성/ID가 정해진 교차검증 설계와 다르다")
            if kind == "new":
                expected_out = (output_root / cell_id).resolve()
                if Path(cell.get("out", "")).resolve() != expected_out:
                    raise ValueError(f"plan cell out 경로가 고정 경로와 다르다: {cell_id}")
                if cell.get("command") != build_oracle_template(
                    {**cell, "out_root": str(output_root)}, labels, plan["seeds"], 12
                ):
                    raise ValueError(f"plan CLI command가 설계된 실행 명령과 다르다: {cell_id}")
            elif (cell.get("source_csv") is None or cell.get("source_sha256") is None or
                  not Path(cell["source_csv"]).is_absolute() or
                  not re.fullmatch(r"[0-9a-f]{64}", str(cell["source_sha256"]))):
                raise ValueError(f"plan 재사용 셀의 원본 경로/hash가 없다: {cell_id}")
            elif cell["source_csv"] != next(
                source["path"] for source in plan.get("source_csvs", [])
                if source.get("num_vo") == values["num_vo"]
            ):
                raise ValueError(f"plan 재사용 셀의 원본 CSV 경로가 밀도 원본과 다르다: {cell_id}")
            elif cell["source_sha256"] != next(
                source["sha256"] for source in plan.get("source_csvs", [])
                if source.get("num_vo") == values["num_vo"]
            ):
                raise ValueError(f"plan 재사용 셀의 원본 CSV hash가 밀도 원본과 다르다: {cell_id}")
    expected_count = len(NEW_CELLS) * len(labels) * len(SEEDS)
    expected_reuse_count = len(REUSE_CELLS) * len(labels) * len(SEEDS)
    if (plan.get("new_run_count_max") != expected_count or
        plan.get("reuse_run_count") != expected_reuse_count):
        raise ValueError("plan 새/재사용 실행 횟수가 셀·후보·seed 곱과 다르다")


def menu_processes() -> list[str]:
    result = subprocess.run(["ps", "-axo", "pid=,command="], check=True,
                            capture_output=True, text=True)
    needles = ("train_menu_rl.py", "eval_menu_rl.py", "menu_train.py", "menu_dqn.py")
    own = str(Path(__file__).resolve())
    return [line.strip() for line in result.stdout.splitlines()
            if any(name in line for name in needles) and own not in line]


def validate_cell_rows(rows, cell: dict, labels: list[str], seeds: list[int], *, source="CSV"):
    if (len(labels) != len(set(labels)) or len(seeds) != len(set(seeds)) or
        DEFAULT not in labels or not set(labels) <= {c.label for c in og.coarse_grid()}):
        raise ValueError(f"{source}: 후보 목록이 유일한 coarse 집합/default가 아니다")
    seen = set()
    allowed = set(labels)
    for row in rows:
        key = (row["combo"], row["seed"])
        if key in seen:
            raise ValueError(f"{source}: 중복 행 {key}")
        seen.add(key)
        if row["combo"] not in allowed:
            raise ValueError(f"{source}: 계획 밖 후보 조합 {row['combo']}")
        expected = (cell["num_sta"], cell["num_vo"], cell["num_vo"], 5_000_000,
                    cell["vo_msdu_bytes"], 80)
        actual = (row["num_sta"], row["num_vo"], row["cfg_num_pedca"], row["episode_us"],
                  row["vo_msdu_bytes"], row["bandwidth_mhz"])
        if actual != expected:
            raise ValueError(f"{source}: 설정/되읽기 불일치 {key}: {actual} != {expected}")
        combo = og.Combo(**{name: row[name] for name in og.PARAM_COLUMNS})
        if (combo.label != row["combo"] or row["cfg_sta_view"] != combo.label or
            row["cfg_pedca_aifsn"] != combo.aifsn or row["cfg_ap_edca_cwmax_be"] != 63 or
            row["grid"] != "coarse" or row["is_default"] != (combo == og.DEFAULT_COMBO)):
            raise ValueError(f"{source}: 표준 파라미터 되읽기/AP CW/default 표식 불일치 {key}")
        dj.validate_kpi_values(row, f"{source}: {key}")
        if row[MAIN_METRIC] < 0:
            raise ValueError(f"{source}: {key}의 {MAIN_METRIC}이 음수다")
    expected_keys = {(label, seed) for label in labels for seed in seeds}
    if seen != expected_keys:
        raise ValueError(f"{source}: 후보×seed 불완전 (누락 {len(expected_keys-seen)}, 초과 {len(seen-expected_keys)})")
    return rows


def csv_metadata_matches(path: Path, cell: dict, labels: list[str], seeds: list[int], *, reuse=False):
    rows, bad = og.load_runs(path)
    if bad:
        raise ValueError(f"{path}: 깨진 runs.csv 행 {bad}개")
    if reuse:
        rows = [row for row in rows if row["combo"] in set(labels)]
    return validate_cell_rows(rows, cell, labels, seeds, source=str(path))


def load_plan(path: Path) -> dict:
    plan = json.loads(path.read_text(encoding="utf-8"))
    try:
        validate_plan(plan)
    except (ValueError, KeyError, TypeError, StopIteration) as exc:
        raise ValueError(f"유효하지 않은 plan.json {path}: {exc}") from exc
    if Path(plan["output_root"]).resolve() != path.resolve().parent:
        raise ValueError("plan.json 경로의 부모와 output_root가 다르다")
    return plan


def valid_success_attempt(attempt: dict, csv_path: Path) -> bool:
    """마지막 시도만 성공 lineage로 인정한다."""
    if (attempt.get("returncode") != 0 or not isinstance(attempt.get("started_kst"), str) or
        not isinstance(attempt.get("finished_kst"), str) or
        not isinstance(attempt.get("wall_s"), (int, float)) or not math.isfinite(attempt["wall_s"]) or
        attempt["wall_s"] < 0 or not isinstance(attempt.get("runs_sha256"), str) or
        not re.fullmatch(r"[0-9a-f]{64}", attempt["runs_sha256"])):
        return False
    try:
        started = datetime.fromisoformat(attempt["started_kst"])
        finished = datetime.fromisoformat(attempt["finished_kst"])
    except ValueError:
        return False
    kst = timedelta(hours=9)
    if (started.utcoffset() != kst or finished.utcoffset() != kst or
        finished < started):
        return False
    return csv_path.is_file() and sha256(csv_path) == attempt["runs_sha256"]


def last_attempt(attempts: list[dict], cell_id: str) -> dict | None:
    matching = [attempt for attempt in attempts if attempt.get("cell_id") == cell_id]
    return matching[-1] if matching else None


def runtime_snapshot() -> dict:
    """실행 환경 식별 정보를 manifest에 남긴다."""
    return {"hostname": socket.gethostname(), "platform": platform.platform(),
            "python_version": sys.version}


def select_cells(plan: dict, requested: list[str] | None) -> list[str]:
    """계획된 새 셀 중 중복 없이 요청된 셀만 고른다."""
    planned = [cell["cell_id"] for cell in plan["new_cells"]]
    if requested is None:
        return planned
    if len(requested) != len(set(requested)):
        raise ValueError("--cells에 중복 cell_id가 있다")
    unknown = set(requested) - set(planned)
    if unknown:
        raise ValueError(f"--cells에 계획되지 않은 cell_id가 있다: {sorted(unknown)}")
    return [cell_id for cell_id in planned if cell_id in set(requested)]


def parse_cell_ids(value: str | None) -> list[str] | None:
    if value is None:
        return None
    cells = value.split(",")
    if any(not item for item in cells):
        raise ValueError("--cells는 쉼표로 구분한 비어 있지 않은 cell_id여야 한다")
    return cells


def resolve_run_manifest_path(out_root: Path, requested: Path | None) -> Path:
    """호스트별 실행 manifest를 계획 결과 폴더 바로 아래 JSON으로 제한한다."""
    out_root = out_root.resolve()
    path = (requested if requested is not None else out_root / "run_manifest.json").resolve()
    if path.parent != out_root or path.suffix.lower() != ".json":
        raise ValueError("--run-manifest는 output_root 바로 아래의 .json 파일이어야 한다")
    return path


def run_plan(plan_path: Path, workers: int, requested_cells: list[str] | None = None,
             requested_manifest: Path | None = None) -> int:
    plan_path = plan_path.resolve()
    plan = load_plan(plan_path)
    check_plan_sources(plan)
    out_root = Path(plan["output_root"])
    manifest_path = resolve_run_manifest_path(out_root, requested_manifest)
    selected_cells = select_cells(plan, requested_cells)
    runtime = runtime_snapshot()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {
        "plan_sha256": sha256(plan_path), "source_sha256": plan["simulator_and_runner_source_sha256"],
        "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root(), check=True,
                                      capture_output=True, text=True).stdout.strip(),
        "attempts": [], "selected_cells": selected_cells, "runtime": runtime,
    }
    if manifest["plan_sha256"] != sha256(plan_path) or manifest["source_sha256"] != source_hashes():
        raise ValueError("기존 run_manifest.json의 계획/소스가 현재와 다르다")
    if manifest.get("selected_cells", selected_cells) != selected_cells:
        raise ValueError("기존 run_manifest.json의 selected_cells가 이번 실행 선택과 다르다")
    manifest.setdefault("selected_cells", selected_cells)
    manifest.setdefault("runtime", runtime)
    log_path = out_root / "run.log"
    out_root.mkdir(parents=True, exist_ok=True)
    for cell in plan["new_cells"]:
        if cell["cell_id"] not in selected_cells:
            continue
        cell_out = Path(cell["out"])
        csv_path = cell_out / "runs.csv"
        # 이미 완전한 성공 셀은 다시 계산하지 않는다.
        latest_attempt = last_attempt(manifest["attempts"], cell["cell_id"])
        if csv_path.exists():
            try:
                csv_metadata_matches(csv_path, cell, plan["candidate_labels"], plan["seeds"])
                if latest_attempt and valid_success_attempt(latest_attempt, csv_path):
                    continue
            except (ValueError, OSError):
                pass
        cell_out.mkdir(parents=True, exist_ok=True)
        busy = menu_processes()
        if busy:
            raise RuntimeError("메뉴 학습/평가 프로세스가 실행 중이므로 셀을 시작하지 않는다: " + "; ".join(busy))
        command = build_oracle_command({**cell, "out_root": str(out_root)},
                                       plan["candidate_labels"], plan["seeds"], workers)
        if csv_path.exists():
            command.append("--resume")
        attempt = dict(cell_id=cell["cell_id"], command=command, runtime=runtime_snapshot(), started_kst=kst_now(),
                       finished_kst=None, wall_s=None, returncode=None, runs_sha256=None)
        manifest["attempts"].append(attempt)
        write_json(manifest_path, manifest)
        started = time.perf_counter()
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n[{attempt['started_kst']}] START {cell['cell_id']}\n")
            log.write("COMMAND " + json.dumps(command, ensure_ascii=False) + "\n")
            log.flush()
            try:
                proc = subprocess.run(command, cwd=repo_root(), stdout=log, stderr=subprocess.STDOUT, check=False)
                attempt["returncode"] = proc.returncode
            except KeyboardInterrupt:
                attempt["returncode"] = 130
                raise
            finally:
                attempt["finished_kst"] = kst_now()
                attempt["wall_s"] = time.perf_counter() - started
                attempt["runs_sha256"] = sha256(csv_path) if csv_path.is_file() else None
                write_json(manifest_path, manifest)
            log.write(f"[{attempt['finished_kst']}] END rc={attempt['returncode']} wall_s={attempt['wall_s']:.3f}\n")
        if attempt["returncode"] != 0:
            raise RuntimeError(f"oracle_grid 실패: {cell['cell_id']} returncode={attempt['returncode']}; 로그 {log_path}")
        csv_metadata_matches(csv_path, cell, plan["candidate_labels"], plan["seeds"])
    return 0


def ci(values):
    return mean_ci95(values)


def pct_change(values, refs):
    mean_ref = sum(refs) / len(refs)
    return (sum(values) / len(values) - mean_ref) / mean_ref * 100 if mean_ref else math.nan


def analyze_cell(rows, cell, labels, seeds):
    rows = validate_cell_rows(rows, cell, labels, seeds, source=cell["cell_id"])
    ordered_combos = [combo for combo in og.coarse_grid() if combo.label in set(labels)]
    stats = og.combo_stats(rows, ordered_combos, [cell["num_sta"]], seeds)[cell["num_sta"]]
    order = og.ranked(stats)
    best_stat = og.best_of(stats)
    if best_stat is None or len(order) != len(labels):
        raise ValueError(f"{cell['cell_id']}: 완전한 후보 통계를 만들 수 없다")
    best_label = best_stat.combo.label
    by_combo = {label: {r["seed"]: r for r in rows if r["combo"] == label} for label in labels}
    baseline = by_combo[DEFAULT]
    best = by_combo[best_label]
    baseline_mean = sum(baseline[s][MAIN_METRIC] for s in seeds) / len(seeds)
    best_mean = sum(best[s][MAIN_METRIC] for s in seeds) / len(seeds)
    if baseline_mean <= 0:
        raise ValueError(f"{cell['cell_id']}: 기본값 평균 p95가 0 이하라 이득 %를 계산할 수 없다")
    if best_mean <= 0:
        raise ValueError(f"{cell['cell_id']}: 후보집합 최선 평균 p95가 0 이하라 상대 gap을 계산할 수 없다")
    records = []
    for label in labels:
        candidate = by_combo[label]
        p95 = [candidate[s][MAIN_METRIC] for s in seeds]
        p99 = [candidate[s]["worst_vo_p99_us"] for s in seeds]
        delta_best = [candidate[s][MAIN_METRIC] - best[s][MAIN_METRIC] for s in seeds]
        delta_default = {m: [candidate[s][m] - baseline[s][m] for s in seeds]
                         for m in ("be_txops", "be_txops_sta", "be_txops_ap", "ap_txop_share")}
        values = {"p95": ci(p95), "p99": ci(p99), "best": ci(delta_best)}
        changes = {m: pct_change([candidate[s][m] for s in seeds], [baseline[s][m] for s in seeds])
                   for m in ("be_txops", "be_txops_sta", "be_txops_ap")}
        vo_drops = sum(candidate[s]["vo_drops_retry"] + candidate[s]["vo_drops_lifetime"] for s in seeds)
        gain = (baseline_mean - sum(p95) / len(p95)) / baseline_mean * 100 if baseline_mean else math.nan
        rel_gap = (sum(delta_best) / len(delta_best)) / best_mean * 100
        best_ci = values["best"]
        k1_i_gap = best_ci["ci95_low"] > 0
        k1_i_rel = rel_gap >= 10
        k1_ii_default_better = gain <= 0
        default_delta_ci = ci([candidate[s][MAIN_METRIC] - baseline[s][MAIN_METRIC] for s in seeds])
        k1_ii_ci = default_delta_ci["ci95_low"] > 0
        k1_be = {m: changes[m] <= -10 for m in changes}
        k2 = best_ci["ci95_low"] <= 0 <= best_ci["ci95_high"] or rel_gap < 10
        k3 = (best_ci["ci95_high"] - best_ci["ci95_low"]) > abs(best_ci["mean"])
        records.append({
            "cell_id": cell["cell_id"], "kind": cell["kind"], "num_sta": cell["num_sta"],
            "num_vo": cell["num_vo"], "vo_msdu_bytes": cell["vo_msdu_bytes"],
            "combo": label, "role": "기본값" if label == DEFAULT else ("후보집합 최선" if label == best_label else "선택 후보"),
            "candidate_set_best": label == best_label,
            "seed_n": len(seeds), "p95_mean_us": values["p95"]["mean"],
            "p95_ci95_low_us": values["p95"]["ci95_low"], "p95_ci95_high_us": values["p95"]["ci95_high"],
            "gain_pct": gain, "delta_set_best_mean_us": best_ci["mean"],
            "delta_set_best_ci95_low_us": best_ci["ci95_low"], "delta_set_best_ci95_high_us": best_ci["ci95_high"],
            "relative_set_best_pct": rel_gap, "p99_mean_us": values["p99"]["mean"],
            "p99_ci95_low_us": values["p99"]["ci95_low"], "p99_ci95_high_us": values["p99"]["ci95_high"],
            **{f"{m}_delta_mean": ci(delta_default[m])["mean"] for m in delta_default},
            **{f"{m}_delta_ci95_low": ci(delta_default[m])["ci95_low"] for m in delta_default},
            **{f"{m}_delta_ci95_high": ci(delta_default[m])["ci95_high"] for m in delta_default},
            **{f"{m}_change_pct": changes[m] for m in changes},
            "vo_drops_total": vo_drops,
            "k1_i_candidate_gap": k1_i_gap, "k1_i_relative_gap_ge_10pct": k1_i_rel,
            "k1_ii_candidate_not_better_default": k1_ii_default_better,
            "k1_ii_default_paired_ci_excludes_zero": k1_ii_ci,
            "k1_be_total_drop_ge_10pct": k1_be["be_txops"],
            "k1_be_sta_drop_ge_10pct": k1_be["be_txops_sta"],
            "k1_be_ap_drop_ge_10pct": k1_be["be_txops_ap"], "k1_vo_drop": vo_drops > 0,
            "k2_candidate_latency_condition": k2, "k3_wide_ci": k3,
        })
    return records


def load_run_manifests(plan: dict, plan_path: Path, paths: list[Path] | None):
    """여러 호스트 manifest의 lineage와 새 셀 할당을 합친다."""
    if paths is None:
        paths = [Path(plan["output_root"]) / "run_manifest.json"]
    if not paths:
        raise ValueError("run manifest 경로가 하나 이상 필요하다")
    expected_plan = sha256(plan_path)
    expected_sources = plan["simulator_and_runner_source_sha256"]
    if source_hashes() != expected_sources:
        raise ValueError("현재 소스 SHA가 계획과 다르다")
    all_planned = {cell["cell_id"] for cell in plan["new_cells"]}
    assigned: dict[str, dict] = {}
    snapshots = []
    for raw_path in paths:
        path = Path(raw_path).resolve()
        if not path.is_file():
            raise ValueError(f"run_manifest.json이 없다: {path}")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("plan_sha256") != expected_plan:
            raise ValueError(f"run_manifest.json의 plan SHA가 다르다: {path}")
        if manifest.get("source_sha256") != expected_sources or manifest.get("source_sha256") != source_hashes():
            raise ValueError(f"run_manifest.json의 source SHA가 plan/live와 다르다: {path}")
        attempts = manifest.get("attempts")
        if not isinstance(attempts, list):
            raise ValueError(f"run_manifest.json attempts 형식이 잘못됐다: {path}")
        selected = manifest.get("selected_cells")
        if selected is None:
            selected = list(dict.fromkeys(a.get("cell_id") for a in attempts if isinstance(a, dict)))
        if (not isinstance(selected, list) or len(selected) != len(set(selected)) or
            not set(selected) <= all_planned):
            raise ValueError(f"run_manifest.json selected_cells가 계획과 맞지 않는다: {path}")
        if any(not isinstance(a, dict) or a.get("cell_id") not in set(selected) for a in attempts):
            raise ValueError(f"run_manifest.json attempt가 selected_cells 밖이다: {path}")
        for cell_id in selected:
            if cell_id in assigned:
                raise ValueError(f"여러 run manifest에 중복 cell 할당이 있다: {cell_id}")
            assigned[cell_id] = {"manifest": manifest, "path": path,
                                 "attempt": last_attempt(attempts, cell_id)}
        snapshots.append({"path": str(path), "sha256": sha256(path),
                          "host": manifest.get("runtime"),
                          "selected_cells": selected})
    missing = all_planned - set(assigned)
    if missing:
        raise ValueError(f"run manifest에 할당/시도가 없는 새 셀이 있다: {sorted(missing)}")
    return assigned, snapshots


def summarize(plan_path: Path, run_manifest_paths: list[Path] | None = None) -> None:
    plan_path = plan_path.resolve()
    plan = load_plan(plan_path)
    check_plan_sources(plan)
    out_root = Path(plan["output_root"])
    assigned, manifest_snapshots = load_run_manifests(plan, plan_path, run_manifest_paths)
    labels, seeds = plan["candidate_labels"], plan["seeds"]
    all_rows, lineage = [], []
    for cell in [*plan["new_cells"], *plan["reuse_cells"]]:
        if cell["kind"] == "new":
            path = Path(cell["out"]) / "runs.csv"
            latest = assigned[cell["cell_id"]]["attempt"]
            if latest is None or not valid_success_attempt(latest, path):
                raise ValueError(f"성공 실행/CSV 해시 기록이 맞지 않는다: {cell['cell_id']}")
            rows = csv_metadata_matches(path, cell, labels, seeds)
        else:
            path = Path(cell["source_csv"])
            if sha256(path) != cell["source_sha256"]:
                raise ValueError(f"재사용 CSV 해시가 계획과 다르다: {path}")
            rows = csv_metadata_matches(path, cell, labels, seeds, reuse=True)
        all_rows.extend(rows)
        lineage.append(dict(cell_id=cell["cell_id"], kind=cell["kind"], csv=str(path.resolve()),
                            csv_sha256=sha256(path), rows=len(rows)))
    records = []
    for cell in [*plan["new_cells"], *plan["reuse_cells"]]:
        subset = [r for r in all_rows if (r["num_sta"], r["num_vo"], r["vo_msdu_bytes"]) ==
                  (cell["num_sta"], cell["num_vo"], cell["vo_msdu_bytes"])]
        records.extend(analyze_cell(subset, cell, labels, seeds))
    out_root.mkdir(parents=True, exist_ok=True)
    csv_path = out_root / "crosscheck.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUT_COLUMNS)
        writer.writeheader()
        writer.writerows(records)
    md = ["# P-EDCA 선택 후보 교차검증", "",
          "이 보고서는 72조합 전체 최선의 재판정이 아니라, 원밀도별 최선·AIFSN 2 최선·기본값·고정 권고의 선택 후보 비교다.",
          "16 STA/160 B의 네 재사용 셀은 후보를 선택한 동일 seed 1–3 원CSV에서 필터했으므로 독립 검증이 아니다. 다른 셀도 동일 seed 번호이며 새 독립 seed 검증이 아니다.",
          "CI95는 seed 3개의 t 구간이다. K1/K2 열은 후보집합 대비 진단이며 이 보고서가 전역 K2 유지를 판정하지 않는다.",
          "BE 비용은 기본값 대비 paired 변화와 별도 mean 비율을 함께 제시한다. BE 합계 −10% 조건은 후보집합 내 판정용 세부 플래그이고 STA/AP 변화는 별도 경고다. 넓은 CI 플래그는 판정과 별도 한계다. VO 폐기 열은 세 seed 합계이며 주 지연 분석은 seed별 값을 사용한다.",
          "입력 선택 과정과 실행의 소스 SHA-256 및 CSV SHA-256은 crosscheck_manifest.json을 참조한다.", ""]
    def num(value, digits=2):
        return dj.fmt(value, digits)

    def interval(mean, low, high, digits=2):
        return f"{num(mean,digits)} [{num(low,digits)}, {num(high,digits)}]"

    md += ["## 후보별 지연·선택집합 최선 대비", "",
           "| 구성 (STA/VO/MSDU) | 후보 | 집합 최선 | 최악 p95 us [CI95] | 기본값 대비 이득 % | 후보−선택집합 최선 us [CI95] | 상대 차이 % | p99 us [CI95] |",
           "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in records:
        md.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | `{r['combo']}` | {r['candidate_set_best']} | "
                  f"{interval(r['p95_mean_us'],r['p95_ci95_low_us'],r['p95_ci95_high_us'])} | {num(r['gain_pct'])} | "
                  f"{interval(r['delta_set_best_mean_us'],r['delta_set_best_ci95_low_us'],r['delta_set_best_ci95_high_us'])} | "
                  f"{num(r['relative_set_best_pct'])} | {interval(r['p99_mean_us'],r['p99_ci95_low_us'],r['p99_ci95_high_us'])} |")
    md += ["", "## BE 비용·K1 세부 조건", "",
           "| 구성 | 후보 | BE 합계 paired Δ [CI95] / 변화 % | BE STA paired Δ [CI95] / 변화 % | BE AP paired Δ [CI95] / 변화 % | AP 몫 Δ [CI95] | VO 폐기 | K1 i gap/10% | K1 ii 기본값 | K1 BE 합계/STA/AP −10% | K2 지연조건 | K3 넓은 CI |",
           "|---|---|---:|---:|---:|---:|---:|---|---|---|---|---|"]
    for r in records:
        def fci(metric):
            return f"{interval(r[metric+'_delta_mean'],r[metric+'_delta_ci95_low'],r[metric+'_delta_ci95_high'])} / {num(r[metric+'_change_pct'],1)}%"
        md.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | `{r['combo']}` | {fci('be_txops')} | "
                  f"{fci('be_txops_sta')} | {fci('be_txops_ap')} | {interval(r['ap_txop_share_delta_mean'],r['ap_txop_share_delta_ci95_low'],r['ap_txop_share_delta_ci95_high'],4)} | "
                  f"{r['vo_drops_total']} | {r['k1_i_candidate_gap']}/{r['k1_i_relative_gap_ge_10pct']} | "
                  f"{r['k1_ii_candidate_not_better_default']}/{r['k1_ii_default_paired_ci_excludes_zero']} | "
                  f"{r['k1_be_total_drop_ge_10pct']}/{r['k1_be_sta_drop_ge_10pct']}/{r['k1_be_ap_drop_ge_10pct']} | "
                  f"{r['k2_candidate_latency_condition']} | {r['k3_wide_ci']} |")
    (out_root / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_json(out_root / "crosscheck_manifest.json", {
        "plan_sha256": sha256(plan_path), "plan_path": str(plan_path),
        "source_sha256": plan["simulator_and_runner_source_sha256"],
        "original_source_csvs": plan["source_csvs"], "cell_csvs": lineage,
        "run_manifests": manifest_snapshots, "candidate_labels": labels,
        "candidate_scope": plan["candidate_scope"], "summary_csv_sha256": sha256(csv_path),
    })


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_plan = sub.add_parser("plan", help="원 density CSV를 검증하고 불변 계획을 만든다")
    p_plan.add_argument("--root", type=Path, required=True)
    p_plan.add_argument("--out", type=Path, required=True)
    p_plan.add_argument("--density-run-manifest", type=Path,
                         help="원 밀도 실험 실행 lineage JSON (생략하면 unverified로 기록)")
    p_run = sub.add_parser("run", help="계획의 새 교차구성만 순차 실행한다")
    p_run.add_argument("--plan", type=Path, required=True)
    p_run.add_argument("--workers", type=int, default=12)
    p_run.add_argument("--cells", type=str,
                       help="실행할 새 cell_id를 쉼표로 지정 (생략하면 11개 전체)")
    p_run.add_argument("--run-manifest", type=Path,
                       help="기록할 manifest 경로 (기본값 output_root/run_manifest.json)")
    p_sum = sub.add_parser("summarize", help="완료 CSV를 검증하고 paired 표를 쓴다")
    p_sum.add_argument("--plan", type=Path, required=True)
    p_sum.add_argument("--run-manifests", type=Path, nargs="+",
                       help="하나 이상의 호스트 run_manifest.json (생략하면 output_root/run_manifest.json)")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(create_or_check_plan(args.root, args.out, args.density_run_manifest))
        elif args.command == "run":
            if args.workers < 1:
                raise ValueError("workers는 양수여야 한다")
            run_plan(args.plan, args.workers, parse_cell_ids(args.cells), args.run_manifest)
        else:
            summarize(args.plan, args.run_manifests)
    except (ValueError, OSError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
