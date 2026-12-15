"""밀도 후보 교차검증 계획·paired 통계를 합성 자료로 고정한다."""
import json
from copy import deepcopy
import hashlib
import math

import pytest

from experiments import density_crosscheck as dc
from experiments import density_judgment as dj
from experiments import oracle_grid as og


def full_density_rows(density):
    rows = []
    for combo in og.coarse_grid():
        for seed in dc.SEEDS:
            score = 1000 + combo.psrc_threshold * 10 + combo.qsrc_threshold + combo.cwmin + combo.aifsn
            if combo == og.DEFAULT_COMBO:
                score = 1200
            if combo.label == dj.FIXED[0]:
                score = 900 + seed
            if combo.label == dj.FIXED[1]:
                score = 930 + seed
            row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
            row.update(combo=combo.label, num_sta=16, num_vo=density, seed=seed,
                       **combo.pedca_fields(), is_default=combo == og.DEFAULT_COMBO,
                       grid="coarse", episode_us=5_000_000, vo_msdu_bytes=160,
                       bandwidth_mhz=80, cfg_sta_view=combo.label,
                       cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=density,
                       cfg_ap_edca_cwmax_be=63, worst_vo_p95_us=score,
                       worst_vo_p99_us=score + 100, worst_vo_sta=1,
                       fingerprint=f"{density}-{combo.label}-{seed}", wall_s=1.0,
                       be_txops=100, be_txops_sta=80, be_txops_ap=20, ap_txop_share=.2,
                       drops_retry=0, drops_lifetime=0, vo_drops_retry=0,
                       vo_drops_lifetime=0, ds_transmitted=100, pedca_txops=50)
            rows.append(row)
    return rows


def write_sources(root):
    for density in dj.DENSITIES:
        directory = root / f"oracle_grid_density_vo{density}"
        directory.mkdir(parents=True)
        og.write_runs(directory / "runs.csv", full_density_rows(density))


def test_plan_has_deduplicated_candidates_and_expected_cells(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    dc.load_plan(plan_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert len(plan["candidate_labels"]) <= 11
    assert len(plan["candidate_labels"]) == len(set(plan["candidate_labels"]))
    assert {og.DEFAULT_COMBO.label, *dj.FIXED} <= set(plan["candidate_labels"])
    assert len(plan["new_cells"]) == 11
    assert len(plan["reuse_cells"]) == 4
    assert plan["new_run_count_max"] == 11 * len(plan["candidate_labels"]) * 3
    assert plan["candidate_is_coarse_subset"] is True
    assert len(plan["coarse_grid_labels"]) == 72
    assert plan["new_cells"][0]["num_sta"] == 4


def test_plan_is_immutable_except_for_creation_timestamp(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    first = dc.create_or_check_plan(root, out)
    assert dc.create_or_check_plan(root, out) == first
    original = json.loads(first.read_text(encoding="utf-8"))
    original["candidate_labels"] = original["candidate_labels"][:-1]
    first.write_text(json.dumps(original), encoding="utf-8")
    with pytest.raises(ValueError, match="기존 plan.json"):
        dc.create_or_check_plan(root, out)


def test_plan_rejects_incomplete_or_mismatched_source_csv(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    source = root / "oracle_grid_density_vo4" / "runs.csv"
    rows, _ = og.load_runs(source)
    og.write_runs(source, rows[:-1])
    with pytest.raises((ValueError, KeyError)):
        dc.make_plan(root, out)


@pytest.mark.parametrize("mutation", ["duplicate_candidate", "wrong_seed", "wrong_command", "wrong_out", "wrong_cell"])
def test_load_plan_rejects_design_mutations(tmp_path, mutation):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if mutation == "duplicate_candidate":
        plan["candidate_labels"].append(plan["candidate_labels"][0])
    elif mutation == "wrong_seed":
        plan["seeds"] = [1, 2, 4]
    elif mutation == "wrong_command":
        plan["new_cells"][0]["command"][plan["new_cells"][0]["command"].index("--workers") + 1] = "1"
    elif mutation == "wrong_out":
        plan["new_cells"][0]["out"] = str(tmp_path / "elsewhere")
    else:
        plan["new_cells"][0]["num_vo"] = 3
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="plan"):
        dc.load_plan(plan_path)


def test_plan_records_verified_density_run_lineage_only_when_provided(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    sources = []
    runs = []
    for density in dj.DENSITIES:
        directory = (root / f"oracle_grid_density_vo{density}").resolve()
        csv_path = directory / "runs.csv"
        digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        sources.append(dict(num_vo=density, path=str(csv_path), sha256=digest, rows=216))
        runs.append(dict(commit="source-run-commit", num_vo=density, out=str(directory),
                         returncode=0, runs_sha256=digest, started_kst="2026-10-28T14:00:00+09:00",
                         finished_kst="2026-10-28T14:10:00+09:00", wall_s=600.0))
    current = dc.source_hashes()
    source_map = {"experiments/oracle_grid.py": current["experiments/oracle_grid.py"],
                  "pedca_sim/config.py": current["pedca_sim/config.py"]}
    run_manifest = tmp_path / "density-run-manifest.json"
    run_manifest.write_text(json.dumps(dict(commit="source-run-commit", source_sha256=source_map,
        runs=runs, preflight=[dict(num_vo=v, config_summary=dict(num_bss=1, num_sta=[16],
            num_vo=[v], num_pedca=[v], legacy_ds_slot_aifsn=[False], phy_model="ideal"))
            for v in dj.DENSITIES])), encoding="utf-8")
    plan = dc.make_plan(root, out, run_manifest)
    assert plan["density_run_lineage"]["status"] == "verified"
    assert plan["density_run_lineage"]["snapshot"]["commit"] == "source-run-commit"
    source_map["pedca_sim/config.py"] = "0" * 64
    run_manifest.write_text(json.dumps(dict(commit="source-run-commit", source_sha256=source_map,
        runs=runs, preflight=[dict(num_vo=v, config_summary=dict(num_bss=1, num_sta=[16],
            num_vo=[v], num_pedca=[v], legacy_ds_slot_aifsn=[False], phy_model="ideal"))
            for v in dj.DENSITIES])), encoding="utf-8")
    with pytest.raises(ValueError, match="소스 SHA"):
        dc.make_plan(root, out, run_manifest)


def test_reuse_cell_filters_candidates_from_original_full_grid(tmp_path):
    rows = full_density_rows(4)
    labels = [og.DEFAULT_COMBO.label, *dj.FIXED]
    path = tmp_path / "runs.csv"
    og.write_runs(path, rows)
    cell = dict(cell_id="n16_vo4_msdu160", kind="reuse", num_sta=16, num_vo=4,
                vo_msdu_bytes=160)
    filtered = dc.csv_metadata_matches(path, cell, labels, list(dc.SEEDS), reuse=True)
    assert len(filtered) == len(labels) * len(dc.SEEDS)
    assert {row["combo"] for row in filtered} == set(labels)


def test_new_cell_readback_rejects_wrong_density_or_ap_config(tmp_path):
    cell = dict(cell_id="n16_vo4_msdu160", kind="new", num_sta=16, num_vo=4,
                vo_msdu_bytes=160)
    rows = [dict(row) for row in full_density_rows(4)
            if row["combo"] in (og.DEFAULT_COMBO.label, dj.FIXED[0])]
    for row in rows:
        row["cfg_num_pedca"] = 3
    path = tmp_path / "runs.csv"
    og.write_runs(path, rows)
    with pytest.raises(ValueError, match="설정/되읽기 불일치"):
        dc.csv_metadata_matches(path, cell, [og.DEFAULT_COMBO.label, dj.FIXED[0]], list(dc.SEEDS))


def test_paired_summary_uses_seed_matched_baseline_and_candidate_set_best():
    cell = dict(cell_id="n4_vo4_msdu160", kind="new", num_sta=4, num_vo=4,
                vo_msdu_bytes=160)
    labels = [og.DEFAULT_COMBO.label, *dj.FIXED]
    rows = []
    values = {
        og.DEFAULT_COMBO.label: {1: 100, 2: 200, 3: 300},
        dj.FIXED[0]: {1: 80, 2: 190, 3: 270},
        dj.FIXED[1]: {1: 90, 2: 195, 3: 280},
    }
    for label in labels:
        combo = next(c for c in og.coarse_grid() if c.label == label)
        for seed in dc.SEEDS:
            row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
            row.update(combo=label, num_sta=4, num_vo=4, seed=seed, **combo.pedca_fields(),
                       is_default=combo == og.DEFAULT_COMBO, grid="coarse", episode_us=5_000_000,
                       vo_msdu_bytes=160, bandwidth_mhz=80, cfg_sta_view=label,
                       cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=4,
                       cfg_ap_edca_cwmax_be=63, worst_vo_p95_us=values[label][seed],
                       worst_vo_p99_us=values[label][seed]+20, fingerprint=f"{label}-{seed}",
                       wall_s=1, be_txops=100 if label == og.DEFAULT_COMBO.label else 90,
                       be_txops_sta=80 if label == og.DEFAULT_COMBO.label else 70,
                       be_txops_ap=20 if label == og.DEFAULT_COMBO.label else 20,
                       ap_txop_share=.2, vo_drops_retry=0, vo_drops_lifetime=0)
            rows.append(row)
    result = dc.analyze_cell(rows, cell, labels, list(dc.SEEDS))
    fixed = next(r for r in result if r["combo"] == dj.FIXED[0])
    assert set(fixed) == set(dc.OUT_COLUMNS)
    assert fixed["p95_mean_us"] == pytest.approx(180)
    assert fixed["gain_pct"] == pytest.approx(10)
    assert fixed["delta_set_best_mean_us"] == pytest.approx(0)
    assert fixed["be_txops_delta_mean"] == pytest.approx(-10)
    assert fixed["be_txops_change_pct"] == pytest.approx(-10)


def test_candidate_ties_follow_oracle_order_and_zero_denominators_are_rejected():
    cell = dict(cell_id="n4_vo4_msdu160", kind="new", num_sta=4, num_vo=4,
                vo_msdu_bytes=160)
    labels = [og.DEFAULT_COMBO.label, *dj.FIXED]
    rows = []
    for label in labels:
        combo = next(c for c in og.coarse_grid() if c.label == label)
        for seed in dc.SEEDS:
            row = {key: 1.0 for key in og.ORACLE_KPI_KEYS}
            row.update(combo=label, num_sta=4, num_vo=4, seed=seed, **combo.pedca_fields(),
                       is_default=combo == og.DEFAULT_COMBO, grid="coarse", episode_us=5_000_000,
                       vo_msdu_bytes=160, bandwidth_mhz=80, cfg_sta_view=label,
                       cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=4,
                       cfg_ap_edca_cwmax_be=63, worst_vo_p95_us=100,
                       worst_vo_p99_us=120, fingerprint=f"{label}-{seed}", wall_s=1,
                       be_txops=10, be_txops_sta=8, be_txops_ap=2, ap_txop_share=.2,
                       vo_drops_retry=0, vo_drops_lifetime=0)
            rows.append(row)
    # 호출자 라벨 순서가 달라도 oracle의 기본값 우선 동률 규칙을 적용한다.
    output = dc.analyze_cell(rows, cell, list(reversed(labels)), list(dc.SEEDS))
    assert next(r for r in output if r["combo"] == og.DEFAULT_COMBO.label)["candidate_set_best"]
    for row in rows:
        if row["combo"] == og.DEFAULT_COMBO.label:
            row["worst_vo_p95_us"] = 0
    with pytest.raises(ValueError, match="기본값 평균 p95가 0 이하"):
        dc.analyze_cell(rows, cell, labels, list(dc.SEEDS))


def test_vo16_zero_be_allows_ap_share_nan_but_keeps_latency_and_k1_valid():
    cell = dict(cell_id="n16_vo16_msdu1600", kind="new", num_sta=16, num_vo=16,
                vo_msdu_bytes=1600)
    labels = [og.DEFAULT_COMBO.label, *dj.FIXED]
    rows = [dict(row) for row in full_density_rows(16) if row["combo"] in labels]
    for row in rows:
        row.update(vo_msdu_bytes=1600,be_txops=0,be_txops_sta=0,be_txops_ap=0,
                   ap_txop_share=math.nan)
    records = dc.analyze_cell(rows, cell, labels, list(dc.SEEDS))
    for row in records:
        assert math.isnan(row["be_txops_change_pct"])
        assert math.isnan(row["be_txops_sta_change_pct"])
        assert math.isnan(row["be_txops_ap_change_pct"])
        assert math.isnan(row["ap_txop_share_delta_mean"])
        assert math.isnan(row["ap_txop_share_delta_ci95_low"])
        assert not row["k1_be_total_drop_ge_10pct"]
        assert not row["k1_be_sta_drop_ge_10pct"]
        assert not row["k1_be_ap_drop_ge_10pct"]
        assert isinstance(row["k2_candidate_latency_condition"], bool)
        assert math.isfinite(row["delta_set_best_mean_us"])
        assert dc.dj.fmt(row["be_txops_change_pct"]) == "—"
        assert dc.dj.fmt(row["ap_txop_share_delta_mean"]) == "—"


@pytest.mark.parametrize("damage", ["nonzero_share_nan", "zero_share_inf", "other_kpi_nan"])
def test_crosscheck_rejects_invalid_ap_share_nan_boundary(damage):
    cell = dict(cell_id="n16_vo16_msdu1600", kind="new", num_sta=16, num_vo=16,
                vo_msdu_bytes=1600)
    labels = [og.DEFAULT_COMBO.label, *dj.FIXED]
    rows = [dict(row) for row in full_density_rows(16) if row["combo"] in labels]
    for row in rows:
        row.update(vo_msdu_bytes=1600,be_txops=0,be_txops_sta=0,be_txops_ap=0,
                   ap_txop_share=math.nan)
    if damage=="nonzero_share_nan":
        rows[0]["be_txops_ap"] = rows[0]["be_txops"] = 1
    elif damage=="zero_share_inf":
        rows[0]["ap_txop_share"] = math.inf
    else:
        rows[0]["drops_retry"] = math.nan
    with pytest.raises(ValueError):
        dc.validate_cell_rows(rows, cell, labels, list(dc.SEEDS))


def test_plan_command_is_portable_and_runtime_command_uses_relative_script(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    plan = dc.load_plan(plan_path)
    cell = plan["new_cells"][0]
    assert cell["command"][0:2] == ["python3", "experiments/oracle_grid.py"]
    assert dc.build_oracle_command({**cell, "out_root": str(out)}, plan["candidate_labels"],
                                   plan["seeds"], 12)[0:2] == [dc.sys.executable, "experiments/oracle_grid.py"]


def make_run_manifest(path, plan_path, selected, *, source_sha=None, attempt_cells=None):
    plan = dc.load_plan(plan_path)
    attempts = [{"cell_id": cell_id, "returncode": None} for cell_id in
                (selected if attempt_cells is None else attempt_cells)]
    path.write_text(json.dumps({"plan_sha256": dc.sha256(plan_path),
                               "source_sha256": plan["simulator_and_runner_source_sha256"] if source_sha is None else source_sha,
                               "selected_cells": selected, "runtime": {"hostname": path.stem},
                               "attempts": attempts}), encoding="utf-8")


def test_two_host_manifests_merge_disjoint_cells(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    plan = dc.load_plan(plan_path)
    ids = [cell["cell_id"] for cell in plan["new_cells"]]
    left, right = tmp_path / "local.json", tmp_path / "remote.json"
    make_run_manifest(left, plan_path, ids[:3])
    make_run_manifest(right, plan_path, ids[3:])
    assigned, snapshots = dc.load_run_manifests(plan, plan_path, [left, right])
    assert set(assigned) == set(ids)
    assert [item["host"]["hostname"] for item in snapshots] == ["local", "remote"]


def test_multi_host_manifest_merge_rejects_duplicate_cell_allocation(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    plan = dc.load_plan(plan_path)
    ids = [cell["cell_id"] for cell in plan["new_cells"]]
    left, right = tmp_path / "local.json", tmp_path / "remote.json"
    make_run_manifest(left, plan_path, [*ids[:3]])
    make_run_manifest(right, plan_path, [ids[2], *ids[3:]])
    with pytest.raises(ValueError, match="중복 cell 할당"):
        dc.load_run_manifests(plan, plan_path, [left, right])


def test_multi_host_manifest_merge_rejects_source_hash_mismatch(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan_path = dc.create_or_check_plan(root, out)
    plan = dc.load_plan(plan_path)
    ids = [cell["cell_id"] for cell in plan["new_cells"]]
    left, right = tmp_path / "local.json", tmp_path / "remote.json"
    make_run_manifest(left, plan_path, ids[:3])
    altered = dict(plan["simulator_and_runner_source_sha256"])
    altered["experiments/oracle_grid.py"] = "0" * 64
    make_run_manifest(right, plan_path, ids[3:], source_sha=altered)
    with pytest.raises(ValueError, match="source SHA"):
        dc.load_run_manifests(plan, plan_path, [left, right])


@pytest.mark.parametrize("requested", [
    ["not-a-cell"], ["n4_vo4_msdu160", "n4_vo4_msdu160"],
])
def test_cell_selection_rejects_unknown_or_duplicate_ids(tmp_path, requested):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan = dc.make_plan(root, out)
    with pytest.raises(ValueError, match="cell_id"):
        dc.select_cells(plan, requested)


def test_parse_cell_ids_rejects_empty_components():
    with pytest.raises(ValueError, match="비어 있지 않은"):
        dc.parse_cell_ids("n4_vo4_msdu160,")


def test_run_manifest_path_defaults_and_rejects_outside_or_non_json(tmp_path):
    out = tmp_path / "cross"
    out.mkdir()
    assert dc.resolve_run_manifest_path(out, None) == (out / "run_manifest.json").resolve()
    assert dc.resolve_run_manifest_path(out, out / "run_manifest_handoff.json") == (out / "run_manifest_handoff.json").resolve()
    with pytest.raises(ValueError, match="바로 아래의 .json"):
        dc.resolve_run_manifest_path(out, tmp_path / "outside.json")
    with pytest.raises(ValueError, match="바로 아래의 .json"):
        dc.resolve_run_manifest_path(out, out / "manifest.txt")


def test_analysis_rejects_duplicate_rows_and_latest_failed_attempt_masks_old_success(tmp_path):
    cell = dict(cell_id="n4_vo4_msdu160", kind="new", num_sta=4, num_vo=4,
                vo_msdu_bytes=160)
    label = og.DEFAULT_COMBO.label
    row = next(dict(candidate) for candidate in full_density_rows(4)
               if candidate["combo"] == label and candidate["seed"] == 1)
    row.update(combo=label, **og.DEFAULT_COMBO.pedca_fields(), cfg_sta_view=label,
               num_sta=4, num_vo=4, cfg_num_pedca=4,
                   is_default=True,
               cfg_pedca_aifsn=og.DEFAULT_COMBO.aifsn, worst_vo_p95_us=100,
               worst_vo_p99_us=120, seed=1)
    with pytest.raises(ValueError, match="중복 행"):
        dc.analyze_cell([row, deepcopy(row)], cell, [label], [1])
    path = tmp_path / "runs.csv"
    path.write_text("content", encoding="utf-8")
    digest = dc.sha256(path)
    old = dict(cell_id=cell["cell_id"], returncode=0, started_kst="2026-10-28T14:00:00+09:00",
               finished_kst="2026-10-28T14:01:00+09:00", wall_s=60, runs_sha256=digest)
    latest = dict(old, returncode=1, finished_kst="2026-10-28T14:02:00+09:00")
    assert dc.valid_success_attempt(old, path)
    assert not dc.valid_success_attempt(dc.last_attempt([old, latest], cell["cell_id"]), path)


def test_plan_candidate_selection_must_recompute_from_hashed_sources(tmp_path):
    root, out = tmp_path / "source", tmp_path / "cross"
    write_sources(root)
    plan = dc.make_plan(root, out)
    alternative = next(combo.label for combo in og.coarse_grid()
                       if combo.label not in plan["candidate_labels"])
    plan["candidate_labels"].append(alternative)
    plan["candidate_reasons"][alternative] = ["변조 후보"]
    with pytest.raises(ValueError, match="선택이 해시 고정"):
        dc.check_plan_sources(plan)


def test_source_hash_change_blocks_execution(monkeypatch):
    plan = {"simulator_and_runner_source_sha256": {"a.py": "a"}, "source_csvs": []}
    monkeypatch.setattr(dc, "source_hashes", lambda: {"a.py": "b"})
    with pytest.raises(ValueError, match="소스가 plan.json"):
        dc.check_plan_sources(plan)
