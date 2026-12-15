"""표준 타이밍 재실행의 새 체인 관문 도구(`experiments/rerun_chain.py`) 시험.

시험은 지금 main의 시뮬레이터(타이밍 키가 없을 수 있다)로 돈다 — 타이밍 값 자체에 기대지 않도록 기록·식별 정보를
임시 폴더에 직접 써서 관문 논리(같음·섞임·옛 기록·생략 기록·자체 점검)를 본다.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
import re
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import rerun_chain as rc  # noqa: E402
from experiments import s3_spread as ss  # noqa: E402

NEW = {"timing_sifs_us": 16, "timing_slot_us": 9, "ppdu_model": "uhr_mu"}
OTHER = {"timing_sifs_us": 13, "timing_slot_us": 9, "ppdu_model": "uhr_mu"}


def write_record(folder: Path, name: str, timing: dict | None, *, extra=None, nested=False):
    """러너 기록 모양(`result.config_summary`)의 합성 기록. timing=None이면 타이밍 키 없는 옛 기록."""
    summary = {"num_sta": [16], "seed": 1, **(timing or {})}
    result = {"fingerprint": "f" * 64, "kpi": {"x": 1.0}, "config_summary": summary, **(extra or {})}
    value = {"format": 1, "status": "complete", "result": result, "runtime": {"wall_s": 1.0, "host": "a"}}
    path = folder / ("deep/tasks" if nested else "tasks") / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rc.canonical(value))
    return path


# ----------------------------------------------------------------------
# 식별 정보·스캔
# ----------------------------------------------------------------------
def test_timing_identity_takes_only_timing_and_ppdu_keys():
    assert rc.timing_identity({"num_sta": [4], "timing_sifs_us": 16, "ppdu_model": "uhr_mu", "seed": 3}) == \
        {"ppdu_model": "uhr_mu", "timing_sifs_us": 16}
    assert rc.timing_identity({"num_sta": [4]}) == {} and rc.timing_identity(None) == {}
    assert rc.identity_label({}).startswith(rc.UNRECORDED)
    assert "SIFS 16 µs" in rc.identity_label(NEW) and "PPDU uhr_mu" in rc.identity_label(NEW)


def test_scan_finds_config_summaries_at_any_depth_and_jsonl(tmp_path):
    write_record(tmp_path, "task-000", NEW)
    write_record(tmp_path, "task-001", NEW, nested=True)
    (tmp_path / "episodes.jsonl").write_text(
        "\n".join(json.dumps({"config_summary": dict(NEW, seed=s)}) for s in (1, 2)) + "\n", encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({"tasks": []}), encoding="utf-8")
    info = rc.folder_identity(tmp_path)
    assert info["identity"] == NEW and info["source"] == "records" and info["files_with_summary"] == 3


def test_a_folder_with_mixed_timing_is_refused_by_name(tmp_path):
    write_record(tmp_path, "task-000", NEW)
    write_record(tmp_path, "task-001", None)
    with pytest.raises(ValueError, match="섞였다"):
        rc.folder_identity(tmp_path)


def test_simulator_timing_key_is_an_identity_too(tmp_path):
    # s3_spread 정적 참조(새 체인 계보)는 config_summary 대신 식별 정보를 옮겨 싣는다.
    (tmp_path / "plan.json").write_bytes(rc.canonical({"static_reference": {"simulator_timing": NEW, "records": []}}))
    assert rc.folder_identity(tmp_path / "plan.json")["identity"] == NEW


def test_a_folder_without_any_identity_is_not_passed_silently(tmp_path):
    (tmp_path / "runs.csv").write_text("combo,seed\nx,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="stamp"):
        rc.folder_identity(tmp_path)


# ----------------------------------------------------------------------
# check — 새 체인 기록 대 기준 기록
# ----------------------------------------------------------------------
def test_check_passes_only_when_reference_has_the_same_timing(tmp_path):
    new, ref, old = tmp_path / "new", tmp_path / "ref", tmp_path / "old"
    write_record(new, "task-000", NEW)
    write_record(ref, "task-000", NEW)
    write_record(old, "task-000", None)
    code, value = rc.check("4-5", new, [ref])
    assert (code, value["status"]) == (0, "PASS")
    assert json.loads((new / rc.CHECK_DIR / "4-5-check.json").read_bytes())["status"] == "PASS"
    # 옛 13 µs(타이밍 키 없는) 기록은 이름 붙여 거부
    code, value = rc.check("4-5", new, [ref, old])
    assert code == 1 and value["status"] == "FAIL" and "옛 13 µs" in " ".join(value["problems"])
    # 옛 기록 대조는 인자로만 다시 켠다
    code, value = rc.check("4-5", new, [old], allow_legacy=True)
    assert (code, value["status"]) == (0, "LEGACY_REFERENCE")
    # 다른 타이밍(키는 있으나 값이 다름)은 인자로도 열리지 않는다
    other = tmp_path / "other"
    write_record(other, "task-000", OTHER)
    code, value = rc.check("4-5", new, [other], allow_legacy=True)
    assert code == 1 and "섞지 않는다" in " ".join(value["problems"])


def test_check_refuses_new_records_without_timing_keys_unless_reproducing(tmp_path):
    new, ref = tmp_path / "new", tmp_path / "ref"
    write_record(new, "task-000", None)
    write_record(ref, "task-000", None)
    assert rc.check("4-5", new, [ref])[0] == 1
    code, value = rc.check("4-5", new, [ref], allow_legacy=True)  # 옛 결과 재현(옛 코드로 옛 기록 맞대기)
    assert (code, value["status"]) == (0, "LEGACY_REFERENCE")


def test_check_needs_a_reference_except_for_chain_heads(tmp_path):
    new = tmp_path / "new"
    write_record(new, "task-000", NEW)
    code, value = rc.check("4-5", new, [])
    assert code == 1 and "기준 폴더" in " ".join(value["problems"])
    assert rc.check("P-4", new, [])[0] == 0  # 체인 첫 러너
    with pytest.raises(ValueError, match="체인에 없는"):
        rc.check("9-9", new, [])


# ----------------------------------------------------------------------
# stamp — 결과·요약 폴더의 simulator_timing.json
# ----------------------------------------------------------------------
def test_stamp_from_records_writes_both_folders_and_is_stable(tmp_path):
    out, summary = tmp_path / "out", tmp_path / "out" / "summary"
    write_record(out, "task-000", NEW)
    value = rc.stamp(out, step="4-4", also=[summary])
    assert value["identity"] == NEW and value["source"] == "records"
    for folder in (out, summary):
        assert rc.read_sidecar(folder)["identity_sha"] == rc.identity_sha(NEW)
    rc.stamp(out, step="4-4", also=[summary])  # 같은 값이면 다시 불러도 통과
    with pytest.raises(ValueError, match="probe 대신"):
        rc.stamp(out, step="4-4", probe=True)


def test_stamp_probe_is_bound_to_the_run_manifest_sources(tmp_path, monkeypatch):
    out = tmp_path / "density_seed48"
    (out / "cell").mkdir(parents=True)
    (out / "cell" / "runs.csv").write_text("combo,seed,wall_s\nx,1,0.5\n", encoding="utf-8")
    monkeypatch.setattr(rc, "probe_identity", lambda: dict(NEW))
    with pytest.raises(ValueError, match="bind-manifest"):
        rc.stamp(out, step="P-3", probe=True)
    manifest = out / "run_manifest.json"
    sources = dict(rc.pedca_sim_sources(), **{"experiments/x.py": "0" * 64})
    manifest.write_text(json.dumps({"source_sha256": sources}), encoding="utf-8")
    value = rc.stamp(out, step="P-3", probe=True, manifest=manifest)
    assert value["source"] == "probe" and value["identity"] == NEW and value["binding"]["pedca_sim_files"] > 0
    # 이제 CSV 폴더도 기준으로 쓸 수 있다
    assert rc.folder_identity(out)["identity"] == NEW
    # 실행 때와 pedca_sim 소스가 다르면 probe를 묶지 않는다
    stale = tmp_path / "stale.json"
    key = next(k for k in sources if k.startswith("pedca_sim/"))
    stale.write_text(json.dumps({"source_sha256": dict(sources, **{key: "1" * 64})}), encoding="utf-8")
    with pytest.raises(ValueError, match="다르다"):
        rc.bind_manifest(stale)


# ----------------------------------------------------------------------
# skip · 교차 확인 생략 기록(결정 129 D4 (나))
# ----------------------------------------------------------------------
def test_skip_needs_a_sentence_and_is_write_once(tmp_path):
    with pytest.raises(ValueError, match="10자"):
        rc.skip("P-4", tmp_path, what="hostcheck", reason="귀찮음")
    value = rc.skip("P-4", tmp_path, what="hostcheck", reason="두 번째 기계가 비지 않아 같은 기계 재실행만 했다")
    assert value["status"] == "SKIPPED"
    assert (tmp_path / rc.CHECK_DIR / "P-4-skip-hostcheck.json").is_file()
    rc.skip("P-4", tmp_path, what="hostcheck", reason="두 번째 기계가 비지 않아 같은 기계 재실행만 했다")
    with pytest.raises(ValueError, match="덮어쓰지"):
        rc.skip("P-4", tmp_path, what="hostcheck", reason="다른 이유를 나중에 바꿔 적으려는 시도다")


def _plan_and_rep(tmp_path, plan=None):
    plan_path = tmp_path / "plan.json"
    plan_path.write_bytes(rc.canonical(plan or {"format": 1, "experiment": "x", "tasks": [1, 2]}))
    rep = tmp_path / "rep.json"
    rep.write_bytes(rc.canonical({"status": "PASS", "experiment": "cwds_screen", "plan_sha": "a" * 64}))
    return plan_path, rep


def test_crosscheck_skip_record_binds_the_plan_and_needs_a_passing_representative(tmp_path):
    plan_path, rep = _plan_and_rep(tmp_path)
    reason = "결정 129 D4 (나): 대표 실행으로 한 번만 확인했다"
    value = rc.make_crosscheck_skip(plan_path, reason=reason, representative=[rep])
    psha = rc.sha(rc.canonical(json.loads(plan_path.read_bytes())))
    assert value["plan_sha"] == psha and value["status"] == "SKIPPED"
    got = rc.crosscheck_skip(value, psha)
    assert got["status"] == "SKIPPED" and got["reason"] == reason and got["representative"][0]["sha256"]
    assert rc.summary_crosscheck_ok(got) and rc.is_crosscheck_skip(value, psha)
    assert rc.crosscheck_text(got, "PASS(x)").startswith("생략(이유: 결정 129")
    assert rc.crosscheck_text({"status": "PASS"}, "PASS(x)") == "PASS(x)"
    # 보통의 교차 확인 보고는 None(러너의 원래 검사로)
    assert rc.crosscheck_skip({"status": "PASS", "plan_sha": psha}, psha) is None
    # 다른 계획의 생략 기록은 조용히 넘기지 않는다
    with pytest.raises(ValueError, match="이 계획"):
        rc.crosscheck_skip(value, "0" * 64)
    assert not rc.is_crosscheck_skip(value, "0" * 64)
    # 대표 보고가 PASS가 아니면 만들지 않는다
    bad = tmp_path / "bad.json"
    bad.write_bytes(rc.canonical({"status": "FAIL"}))
    with pytest.raises(ValueError, match="PASS"):
        rc.make_crosscheck_skip(plan_path, reason=reason, representative=[bad])
    with pytest.raises(ValueError, match="하나 이상"):
        rc.make_crosscheck_skip(plan_path, reason=reason, representative=[])
    # 이유를 지운 기록은 거부
    with pytest.raises(ValueError):
        rc.crosscheck_skip(dict(value, reason=""), psha)
    assert not rc.summary_crosscheck_ok(dict(got, representative=[]))


def test_skip_crosscheck_cli_writes_a_record_runners_accept(tmp_path):
    plan_path, rep = _plan_and_rep(tmp_path)
    out = tmp_path / "skip.json"
    args = ["skip-crosscheck", "--plan", str(plan_path), "--representative", str(rep),
            "--reason", "결정 129 D4 (나) — 계열마다 하지 않는다", "--out", str(out)]
    assert rc.main(args) == 0 and rc.main(args) == 0  # 같은 내용이면 다시 써도 통과
    value = json.loads(out.read_bytes())
    assert value["kind"] == "crosscheck_skip" and value["decision"] == rc.DEFAULT_SKIP_DECISION


# ----------------------------------------------------------------------
# same — 체인 첫 러너의 자체 점검
# ----------------------------------------------------------------------
def test_same_ignores_wall_clock_and_host_but_not_results(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_record(a, "task-000", NEW)
    write_record(b, "task-000", NEW)
    rec = json.loads((b / "tasks" / "task-000.json").read_bytes())
    rec["runtime"] = {"wall_s": 99.0, "host": "b"}
    rec["result"]["wall_s"] = 3.0
    (b / "tasks" / "task-000.json").write_bytes(rc.canonical(rec))
    code, value = rc.same(a, b, step="P-4")
    assert (code, value["status"], value["compared"]) == (0, "PASS", ["tasks/task-000.json"])
    rec["result"]["kpi"]["x"] = 2.0
    (b / "tasks" / "task-000.json").write_bytes(rc.canonical(rec))
    code, value = rc.same(a, b, step="P-4")
    assert code == 1 and value["mismatched"] == ["tasks/task-000.json"]


def _csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=["combo", "num_sta", "seed", "fingerprint", "wall_s"])
        w.writeheader()
        w.writerows(rows)


def test_same_compares_common_csv_rows_by_key(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _csv(a / "cell" / "runs.csv", [dict(combo="x", num_sta=4, seed=1, fingerprint="f1", wall_s=1),
                                   dict(combo="y", num_sta=4, seed=1, fingerprint="f2", wall_s=1)])
    _csv(b / "cell" / "runs.csv", [dict(combo="y", num_sta=4, seed=1, fingerprint="f2", wall_s=7)])
    code, value = rc.same(a, b, step="P-3")
    assert code == 0 and value["compared"] == ["cell/runs.csv#y|4|1"]
    assert rc.same(a, b, step="P-3", min_items=2)[0] == 1  # 공통 결과가 모자라면 FAIL
    _csv(b / "cell" / "runs.csv", [dict(combo="y", num_sta=4, seed=1, fingerprint="zz", wall_s=7)])
    assert rc.same(a, b, step="P-3")[0] == 1
    # 폴더 안 요약 CSV는 비교하지 않는다(부분 재실행이면 당연히 다르다)
    _csv(a / "summary.csv", [dict(combo="s", num_sta=1, seed=1, fingerprint="a", wall_s=0)])
    _csv(b / "summary.csv", [dict(combo="s", num_sta=1, seed=1, fingerprint="b", wall_s=0)])
    assert all(not c.startswith("summary.csv") for c in rc.same(a, b, step="P-3")[1]["compared"])
    # 출력이 CSV 파일 하나인 러너(main_1144 등)는 두 파일을 직접 맞댄다
    code, value = rc.same(a / "summary.csv", a / "summary.csv", step="P-6")
    assert code == 0 and value["compared"] == ["summary.csv#s|1|1"]
    assert rc.same(a / "summary.csv", b / "summary.csv", step="P-6")[0] == 1


# ----------------------------------------------------------------------
# burst-spread-seal — s3_spread prepare-static이 읽는 봉인
# ----------------------------------------------------------------------
def test_burst_spread_seal_writes_what_s3_spread_requires(tmp_path, monkeypatch):
    from experiments import burst_spread as bs
    root = tmp_path / "burst"
    tasks = [dict(task_id=f"task-{i:03d}", legacy=i >= 150) for i in range(153)]
    plan = dict(format=1, experiment="burst_spread", git_commit="c" * 40, source_sha={}, tasks=tasks)
    root.mkdir()
    (root / "plan.json").write_bytes(bs.canonical(plan))
    for i in range(153):
        write_record(root / "mini-main", f"task-{i:03d}", NEW)
    summary = dict(format=1, plan_sha=rc.sha(bs.canonical(plan)), production_complete=150, compatibility_complete=3,
                   records=[])
    (root / "summary.json").write_bytes(bs.canonical(summary))
    monkeypatch.setattr(bs, "load_plan", lambda path, verify_sources=False: json.loads(Path(path).read_bytes()))
    monkeypatch.setattr(bs, "merge_results", lambda plan, dirs: {t["task_id"]: {} for t in plan["tasks"]})
    monkeypatch.setattr(bs, "summarize", lambda plan, merged: summary)
    value = rc.burst_spread_seal(root)
    assert value["tasks"] == 153
    audit = json.loads((root / "independent_audit.json").read_bytes())
    completed = json.loads((root / "COMPLETED.json").read_bytes())
    hashes = {k: rc.sha((root / n).read_bytes()) for k, n in
              (("plan", "plan.json"), ("summary", "summary.json"), ("audit", "independent_audit.json"))}
    # s3_spread.prepare_static·s3_spread_audit.static_references가 요구하는 조건 그대로
    assert all(completed[f"{k}_sha256"] == hashes[k] for k in ("plan", "summary", "audit"))
    assert completed["production"] == 150 and completed["compatibility"] == 3
    assert audit["status"] == "PASS" and audit["tasks_audited"] == 153 and not audit["errors"]
    assert audit["plan_sha256"] == hashes["plan"] == summary["plan_sha"] and audit["summary_sha256"] == hashes["summary"]
    assert audit["simulator_timing"] == NEW and "독립 감사 아님" in audit["independence"]
    rc.burst_spread_seal(root)  # 다시 해도 같은 봉인
    # 요약이 원기록 재계산과 다르면 봉인하지 않는다
    monkeypatch.setattr(bs, "summarize", lambda plan, merged: dict(summary, production_complete=149))
    with pytest.raises(ValueError, match="바이트"):
        rc.burst_spread_seal(root)


def test_burst_spread_seal_refuses_mixed_timing(tmp_path, monkeypatch):
    from experiments import burst_spread as bs
    root = tmp_path / "burst"
    tasks = [dict(task_id="task-000", legacy=False), dict(task_id="task-001", legacy=True)]
    plan = dict(format=1, tasks=tasks, git_commit="c" * 40)
    root.mkdir()
    (root / "plan.json").write_bytes(bs.canonical(plan))
    write_record(root / "mini-main", "task-000", NEW)
    write_record(root / "mini-main", "task-001", None)
    (root / "summary.json").write_bytes(bs.canonical({}))
    monkeypatch.setattr(bs, "load_plan", lambda path, verify_sources=False: json.loads(Path(path).read_bytes()))
    monkeypatch.setattr(bs, "merge_results", lambda plan, dirs: {t["task_id"]: {} for t in plan["tasks"]})
    monkeypatch.setattr(bs, "summarize", lambda plan, merged: {})
    with pytest.raises(ValueError, match="하나가 아니다"):
        rc.burst_spread_seal(root)
    assert not (root / "COMPLETED.json").exists()


# ----------------------------------------------------------------------
# s3_spread — 정적 참조의 새 체인 계보
# ----------------------------------------------------------------------
def test_s3_spread_static_lineage_old_constants_or_marked_chain():
    old = dict(prior_git_commit=ss.PRIOR_COMMIT, prior_plan_sha=ss.PRIOR_PLAN_SHA)
    assert ss.prior_pins_ok(old)
    assert not ss.prior_pins_ok(dict(old, prior_plan_sha="b" * 64))  # 표시 없는 새 계보는 거부
    chain = dict(prior_git_commit="c" * 40, prior_plan_sha="b" * 64, prior_lineage=ss.RERUN_CHAIN_LINEAGE,
                 simulator_timing=NEW)
    assert ss.prior_pins_ok(chain)
    assert not ss.prior_pins_ok(dict(chain, prior_lineage="other"))
    assert not ss.prior_pins_ok({k: v for k, v in chain.items() if k != "simulator_timing"})
    assert not ss.prior_pins_ok(dict(chain, prior_git_commit="short"))
    assert not ss.prior_pins_ok(dict(old, simulator_timing=NEW))  # 옛 상수에 타이밍을 붙인 혼합도 거부


def test_s3_spread_prepare_static_needs_both_chain_pins():
    with pytest.raises(ValueError, match="함께"):
        ss.prepare_static("/nonexistent", prior_plan_sha="b" * 64)
    with pytest.raises(ValueError, match="형식"):
        ss.prepare_static("/nonexistent", prior_plan_sha="b" * 64, prior_commit="xyz")


# ----------------------------------------------------------------------
# 체인 표 ↔ README
# ----------------------------------------------------------------------
def test_chain_steps_are_known_and_documented_in_the_readme():
    ids = [s["id"] for s in rc.CHAIN]
    assert len(ids) == len(set(ids))
    for step in rc.CHAIN:
        assert all(n in ids for n in step["needs"]), step["id"]
        assert step["head"] == (not step["needs"]), step["id"]
    readme = REPO / "experiments" / "README.md"
    if not readme.exists():
        pytest.skip("experiments/README.md가 없다(README 대조만 건너뛴다)")
    text = readme.read_text(encoding="utf-8")
    section = text[text.index("## 표준 타이밍 재실행"):]
    for step in rc.CHAIN:
        assert re.search(rf"\|\s*{re.escape(step['id'])}\s*\|", section), step["id"]


# ----------------------------------------------------------------------
# 통합 트리의 실제 config_summary로 — 합성 키가 아니라 시뮬레이터가 내는 키 이름 그대로(적대적 검증 2026-11-23)
# ----------------------------------------------------------------------
def _real_summary(cfg) -> dict:
    from pedca_sim.simulator import Simulator
    # JSON 왕복 — 러너 기록에 실리는 모양 그대로(튜플 → 리스트 등)
    return json.loads(json.dumps(Simulator(cfg).config_summary(), default=str))


def _write_real(folder: Path, name: str, summary: dict) -> None:
    value = {"format": 1, "status": "complete",
             "result": {"fingerprint": "f" * 64, "kpi": {"x": 1.0}, "config_summary": summary}}
    path = folder / "tasks" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rc.canonical(value))


def test_real_config_summary_identity_has_all_15_timing_keys():
    """두 브랜치(관문 도구·시뮬레이터)가 따로 만들어졌으므로 키 이름이 어긋나지 않는지 실제 출력으로 본다.

    `timing_identity`는 접두어(`timing_`·`ppdu_`)로 모으므로 시뮬레이터가 싣는 13개가 빠짐없이 들어가야 하고,
    결정 132의 `timing_response_rx_phy_start_delay_us`와 형식별 수신 시작 지연(`timing_non_ht_rx_phy_start_delay_us`,
    `ppdu_data_rx_phy_start_delay_us`)도 들어 있다. probe(CSV 러너용)도 같은 15개다."""
    from pedca_sim.config import SimConfig
    from pedca_sim.simulator import Simulator
    full = Simulator(SimConfig(sim_time=1)).config_summary()
    want = {k for k in full if k.startswith(("timing_", "ppdu_"))}
    assert len(want) == 15 and {"timing_response_rx_phy_start_delay_us", "timing_non_ht_rx_phy_start_delay_us",
                                "ppdu_data_rx_phy_start_delay_us"} <= want
    assert set(rc.timing_identity(full)) == want
    probe = rc.probe_identity()
    assert set(probe) == want
    assert (probe["timing_sifs_us"], probe["timing_response_rx_phy_start_delay_us"], probe["ppdu_model"]) == \
        (16, 20, "uhr_mu")
    assert (probe["timing_non_ht_rx_phy_start_delay_us"], probe["timing_rx_phy_start_delay_us"],
            probe["ppdu_data_rx_phy_start_delay_us"]) == (20, 24, 40)


def test_check_with_real_summaries_separates_standard_paper_and_one_field_changes(tmp_path):
    """실제 기록 모양으로: 표준끼리 PASS, 재현 프리셋(S 13) 기록은 '다른 타이밍'으로 FAIL(--allow-legacy-reference로도
    열리지 않음 — 키가 있는 옛 타이밍이다), 타이밍 키 없는 옛 기록은 '옛 13 µs'로 FAIL, 필드 하나만 다른 기록
    (응답 대기 aRxPHYStartDelay 24, BA 44, PPDU he_su)도 각각 FAIL. CLI 종료 코드도 본다."""
    from dataclasses import replace
    from pedca_sim.config import SimConfig, apply_paper_timing
    std = _real_summary(SimConfig(sim_time=1, seed=1))
    paper = _real_summary(apply_paper_timing(SimConfig(sim_time=1, seed=1)))
    legacy = {k: v for k, v in std.items() if not k.startswith(("timing_", "ppdu_"))}
    one_field = {
        "rx24": SimConfig(sim_time=1, timing=replace(SimConfig().timing, response_rx_phy_start_delay=24)),
        "nonht24": SimConfig(sim_time=1, timing=replace(SimConfig().timing, non_ht_rx_phy_start_delay=24)),
        "ba44": SimConfig(sim_time=1, timing=replace(SimConfig().timing, block_ack_tx_time=44)),
        "he_su": SimConfig(sim_time=1, phy=replace(SimConfig().phy, ppdu_model="he_su")),
    }
    new, ref = tmp_path / "new", tmp_path / "ref"
    _write_real(new, "task-000", std)
    _write_real(ref, "task-000", dict(std, seed=2))   # 타이밍 밖 키는 달라도 된다
    assert rc.main(["check", "--step", "4-5", "--new", str(new), "--reference", str(ref)]) == 0

    folders = {"paper": paper, "legacy": legacy}
    folders.update({k: _real_summary(c) for k, c in one_field.items()})
    for name, summary in folders.items():
        folder = tmp_path / name
        _write_real(folder, "task-000", summary)
        code, value = rc.check("4-5", new, [folder])
        assert (code, value["status"]) == (1, "FAIL"), name
        if name == "legacy":
            assert "옛 13 µs" in " ".join(value["problems"])
            assert rc.check("4-5", new, [folder], allow_legacy=True)[1]["status"] == "LEGACY_REFERENCE"
        else:
            assert rc.check("4-5", new, [folder], allow_legacy=True)[0] == 1, name
        assert rc.main(["check", "--step", "4-5", "--new", str(new), "--reference", str(folder)]) == 1

    # 한 폴더에 표준 기록과 재현 프리셋 기록이 섞이면 이름 붙여 거부
    mixed = tmp_path / "mixed"
    _write_real(mixed, "task-000", std)
    _write_real(mixed, "task-001", paper)
    with pytest.raises(ValueError, match="섞였다"):
        rc.folder_identity(mixed)
