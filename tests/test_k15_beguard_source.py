"""K15 평가 계획의 `beguard` 기록 출처(표준 타이밍 5-3에서 처음) — `eval_menu_rl_s3.baseline_index`와 그 소비자 시험.

표준 타이밍 재실행의 K13 상한(5-3, `s3_menu_v2_off`)은 5-2 BE 보호 판에서 일정이 바뀐 칸이 있어 보호 판 P1\\* S3a 일부를 5-2 기록으로
재사용한다(평가 계획 `bindings`의 `source = ["beguard", "bg-NNN"]`). 13 µs 사슬에는 없던 출처라 `baseline_index`가 거부했다(규칙 항목
읽기 실패). 여기서 확인하는 것:

- 출처 해석: K15 폴더 옆(같은 부모)에서 `plan.json`이 `s3_menu_v2_beguard`이고 계획 SHA가 K15 계획의 `beguard.plan_sha`인 폴더를 하나 찾는다.
  없음·둘 이상·커밋 불일치·S3 계획 SHA 불일치·K15 계획에 출처 정보 없음 → 거부. 기록은 계획 SHA·작업 dict까지 맞아야 한다.
- 소비자: 관문·결정 99·결정 106 읽기, `rl_capture` 요약·감사가 보호 판 기록을 그대로 읽는다(합성 기록 끝에서 끝).
- 적대적 검토(메뉴 v3 커밋) N3·N4·N5: spread16000 규칙 항목이 VO12 두 조성 항목·고정 표시를 싣는다, 결정 135 ② 규칙 요약의 문구·키가
  "높은 수 항목"(13 µs는 그대로), K15 계획 없는 폴더는 메뉴를 기본값으로 넘기지 않고 거부, 메뉴에 없는 항목은 분명한 메시지로 거부.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import rl_capture as rc
from experiments import rl_rule_capture as rr
from experiments import tr38838_capture as tc

BG_COMMIT = "b" * 40
S3_PLAN_SHA = "c" * 64
M6_BE5 = "a2_cw3-7_ds0_p4_q1_be5"
M1_BE5 = "a2_cw1-3_ds0_p4_q1_be5"
OFF = "nopedca_be3"


def _rewrite(path: Path, value) -> None:
    path.unlink()
    cs.immutable_json(path, value)


def add_beguard_source(k15: Path, *, name: str = "bg", drop_k15_copy: bool = True) -> Path:
    """합성 K15의 보호 판 P1\\* S3a 칸을 BE 보호 판 폴더(`<부모>/<name>`)의 기록으로 옮긴다 — 5-3의 모양(`source = ["beguard", id]`)."""
    plan15, ev15 = cs.read_json(k15 / "plan.json"), cs.read_json(k15 / "main" / "eval_plan.json")
    tasks15 = {t["task_id"]: t for t in plan15["tasks"]}
    moved, bg_tasks = [], []
    for tid, b in sorted(ev15["bindings"].items()):
        t = tasks15[tid]
        if (b["variant"], b["policy"], t["scenario"]) != ("beguard", "P1star", "S3a"):
            continue
        bid = f"bg-{len(bg_tasks) + 1:03d}"
        bg_tasks.append(dict(task_id=bid, stage="beguard", group="guarded", kind="transition", variant="beguard",
                             policy=b["policy"], scenario=t["scenario"], seed=t["seed"], payload=t["payload"],
                             schedule=list(b["schedule"]), original_task_id=f"task-{tid}"))
        moved.append((tid, bid))
    bgplan = dict(format=1, experiment=ev.BEGUARD_EXPERIMENT, git_commit=BG_COMMIT, s3=dict(plan_sha=S3_PLAN_SHA),
                  tasks=bg_tasks)
    bg = k15.parent / name
    cs.immutable_json(bg / "plan.json", bgplan)
    psha = cs.plan_sha(json.loads(cs.canonical(bgplan)))
    bg_by_id = {t["task_id"]: t for t in bg_tasks}
    for tid, bid in moved:
        rec = cs.read_json(k15 / "main" / "tasks" / f"{tid}.json")
        cs.immutable_json(bg / "main" / "tasks" / f"{bid}.json",
                          dict(rec, task=bg_by_id[bid], plan_sha=psha))
        if drop_k15_copy:
            (k15 / "main" / "tasks" / f"{tid}.json").unlink()
        ev15["bindings"][tid]["source"] = ["beguard", bid]
    plan15 = dict(plan15, beguard=dict(experiment=ev.BEGUARD_EXPERIMENT, plan_sha=psha, git_commit=BG_COMMIT),
                  s3=dict(plan_sha=S3_PLAN_SHA))
    _rewrite(k15 / "plan.json", plan15)
    _rewrite(k15 / "main" / "eval_plan.json", ev15)
    return bg


@pytest.fixture()
def dirs(tmp_path):
    k15, k14 = bt.build_s3_dirs(tmp_path / "s3")
    bg = add_beguard_source(k15)
    return dict(k15=k15, k14=k14, bg=bg, root=tmp_path)


# ======================================================================
# 1. 출처 해석
# ======================================================================
def test_baseline_index_reads_beguard_records(dirs):
    index = ev.baseline_index(dirs["k15"], dirs["k14"])
    bg_keys = [k for k, e in index.items() if e["source"][0] == ev.BEGUARD_SOURCE]
    assert sorted(bg_keys) == sorted(("beguard", "P1star", "S3a", s) for s in bt.SEEDS)
    bgplan = cs.read_json(dirs["bg"] / "plan.json")
    for key in bg_keys:
        e = index[key]
        assert e["path"].parent == dirs["bg"] / "main" / "tasks" and e["record_plan_sha"] == cs.plan_sha(bgplan)
        assert e["record_task"]["task_id"] == e["source"][1] and e["record_task"]["seed"] == key[3]
        rec = ev.read_baseline_record(e, variant=key[0], policy=key[1], scenario=key[2], seed=key[3])
        assert rec["task"]["stage"] == "beguard"
    # 다른 출처의 칸은 13 µs와 같은 키만 싣는다(계보 키 없음)
    assert all(set(e) == {"path", "schedule", "task_id", "source"} for e in index.values() if e["source"][0] != "beguard")
    # 관문·결정 99·결정 106 읽기가 그대로 된다(관문 P2 = 보호 판 S3a P2 — off 출처)
    assert ev.gate_references(dirs["k15"], dirs["k14"])["P2beguard"]["source"][0] == "off"
    assert set(ev.lagged_references(dirs["k15"], dirs["k14"])["applicable"]) == {
        f"{v}|{sc}" for v in ev.LAG_VARIANTS for sc in ev.SCENARIOS}
    assert set(ev.rule_references(dirs["k15"], dirs["k14"])["items"]) == set(ev.RULE_VARIANTS)


def test_k13_folder_without_beguard_binding_never_looks_for_the_folder(tmp_path, monkeypatch):
    """13 µs 모양(보호 판 출처 없음)은 보호 판 폴더를 찾지 않는다 — 계획 SHA를 읽지 않고 옛 그대로."""
    k15, k14 = bt.build_s3_dirs(tmp_path / "s3")
    monkeypatch.setattr(ev, "beguard_source", lambda k15_dir: pytest.fail("beguard_source를 부르면 안 된다"))
    assert len(ev.baseline_index(k15, k14)) == 2 * 2 * 2 * 5 + 3 * 2 * 5


def test_missing_or_ambiguous_beguard_folder_is_refused(dirs):
    shutil.copytree(dirs["bg"], dirs["k15"].parent / "bg-copy")
    with pytest.raises(ValueError, match="하나로 정하지 못했다"):
        ev.baseline_index(dirs["k15"], dirs["k14"])
    shutil.rmtree(dirs["k15"].parent / "bg-copy")
    shutil.rmtree(dirs["bg"])
    with pytest.raises(ValueError, match="찾지 못했다"):
        ev.baseline_index(dirs["k15"], dirs["k14"])


def test_beguard_folder_elsewhere_is_not_found(dirs, tmp_path):
    """K15 폴더 옆이 아닌 곳의 보호 판 폴더는 찾지 않는다(경로 추측 없음 — 같은 부모 아래에 둔다)."""
    shutil.move(str(dirs["bg"]), str(tmp_path / "elsewhere"))
    with pytest.raises(ValueError, match="같은 부모"):
        ev.baseline_index(dirs["k15"], dirs["k14"])


def _edit_bg_plan(dirs, mutate):
    """보호 판 계획을 고치고 K15 계획의 SHA도 맞춘다(SHA 일치 뒤의 확인이 거부하는지 보려고)."""
    p = dirs["bg"] / "plan.json"
    plan = cs.read_json(p)
    mutate(plan)
    _rewrite(p, plan)
    plan15 = cs.read_json(dirs["k15"] / "plan.json")
    plan15["beguard"]["plan_sha"] = cs.plan_sha(json.loads(cs.canonical(plan)))
    _rewrite(dirs["k15"] / "plan.json", plan15)


@pytest.mark.parametrize("mutate,match", [
    (lambda p: p.update(git_commit="d" * 40), "커밋"),
    (lambda p: p.update(s3=dict(plan_sha="e" * 64)), "S3 계획 SHA"),
    (lambda p: p["tasks"][0].update(schedule=[OFF] * 3), "축·일정"),
    (lambda p: p["tasks"][0].update(seed=99), "축·일정"),
    (lambda p: p["tasks"].pop(0), "작업 bg-001가 없다"),
], ids=["commit", "s3-plan", "schedule", "seed", "missing-task"])
def test_beguard_plan_identity_is_checked(dirs, mutate, match):
    _edit_bg_plan(dirs, mutate)
    with pytest.raises(ValueError, match=match):
        ev.baseline_index(dirs["k15"], dirs["k14"])


def test_beguard_plan_sha_mismatch_is_not_found(dirs):
    plan15 = cs.read_json(dirs["k15"] / "plan.json")
    plan15["beguard"]["plan_sha"] = "f" * 64
    _rewrite(dirs["k15"] / "plan.json", plan15)
    with pytest.raises(ValueError, match="찾지 못했다"):
        ev.baseline_index(dirs["k15"], dirs["k14"])


def test_k15_plan_without_beguard_provenance_is_refused(dirs):
    plan15 = cs.read_json(dirs["k15"] / "plan.json")
    del plan15["beguard"]
    _rewrite(dirs["k15"] / "plan.json", plan15)
    with pytest.raises(ValueError, match="BE 보호 판 출처"):
        ev.baseline_index(dirs["k15"], dirs["k14"])


def _tamper_record(dirs, mutate):
    p = dirs["bg"] / "main" / "tasks" / "bg-001.json"
    rec = cs.read_json(p)
    mutate(rec)
    _rewrite(p, rec)


@pytest.mark.parametrize("mutate,match", [
    (lambda r: r.update(plan_sha="0" * 64), "계획 SHA"),
    (lambda r: r["task"].update(original_task_id="x"), "작업이 보호 판 계획의 작업과 다르다"),
    (lambda r: r.update(result_sha="0" * 64), "완료·SHA"),
], ids=["plan-sha", "task", "result-sha"])
def test_beguard_record_lineage_is_checked(dirs, mutate, match):
    _tamper_record(dirs, mutate)
    index = ev.baseline_index(dirs["k15"], dirs["k14"])
    key = next(k for k, e in index.items() if e["source"] == ["beguard", "bg-001"])
    with pytest.raises(ValueError, match=match):
        ev.read_baseline_record(index[key], variant=key[0], policy=key[1], scenario=key[2], seed=key[3])
    with pytest.raises(ValueError, match=match):
        rc.load_baselines(dirs["k15"], dirs["k14"])


def test_unknown_source_is_still_refused(dirs):
    ev15 = cs.read_json(dirs["k15"] / "main" / "eval_plan.json")
    tid = next(iter(ev15["bindings"]))
    ev15["bindings"][tid]["source"] = ["mystery", "x-001"]
    _rewrite(dirs["k15"] / "main" / "eval_plan.json", ev15)
    with pytest.raises(ValueError, match="알 수 없는 기록 출처"):
        ev.baseline_index(dirs["k15"], dirs["k14"])


# ======================================================================
# 2. 소비자 끝에서 끝 — RL 평가 계획·실행(합성)·rl_capture 요약·감사
# ======================================================================
def test_rl_capture_summary_and_audit_read_beguard_records(dirs, tmp_path):
    out = tmp_path / "eval"
    plan = bt._make_plan(out, dirs["k15"], dirs["k14"])
    w = dict(k15=dirs["k15"], k14=dirs["k14"], out=out, plan=plan, plan_path=out / ev.PLAN_JSON)
    bt._full_run(w)
    s = rc.summarize(out, k15_dir=dirs["k15"], k14_dir=dirs["k14"], reps=200)
    recs = s["baselines"]["records"]
    for seed in bt.SEEDS:
        path = Path(ev.resolve(recs[f"beguard|P1star|S3a|{seed}"]["path"]))
        assert path.parent == dirs["bg"] / "main" / "tasks"
    code, rep = rc.audit(out, k15_dir=dirs["k15"])
    assert code == 0, rep


# ======================================================================
# 3. 적대적 검토 N3 — spread16000 규칙 항목이 VO12 두 조성 항목·고정 표시를 싣는다(메뉴 v3)
# ======================================================================
def _v3_refs(high, vo12_be0, low=M6_BE5):
    return dict(items={v: low for v in ev.RULE_VARIANTS}, high_items={v: high for v in ev.RULE_VARIANTS},
                fixed_item={v: low == high for v in ev.RULE_VARIANTS},
                vo12_items={v: dict(vo12_be12=high, vo12_be0=vo12_be0) for v in ev.RULE_VARIANTS},
                menu_name="v3-be-off", records={})


@pytest.mark.parametrize("high,other,low,differ,fixed", [
    (OFF, OFF, M6_BE5, False, False),
    (M1_BE5, OFF, M6_BE5, True, False),
    (M1_BE5, M1_BE5, M1_BE5, False, True),
], ids=["decision106-shape", "vo12-differ", "fixed-item"])
def test_spread_rule_items_carry_vo12_items_for_menu_v3(monkeypatch, high, other, low, differ, fixed):
    monkeypatch.setattr(ev, "rule_references", lambda k15, k14: _v3_refs(high, other, low))
    items = et.spread_rule_items("k15", "k14")
    for v in ev.RULE_VARIANTS:
        it = items[v]
        assert (it["on_label"], it["off_label"], it["fixed_item"], it["vo12_items_differ"]) == (low, high, fixed, differ)
        assert it["vo12_items"] == dict(vo12_be12=high, vo12_be0=other) and it["high_is_off"] == (high == OFF)
        assert it["low_is_off"] is False and it["high_composition"] == "vo12_be12"
        # 3GPP 출처(규칙 (가))와 같은 키 셋
        assert set(it) == {"on_label", "off_label", "high_is_off", "low_is_off", "fixed_item", "high_composition",
                           "vo12_items", "vo12_items_differ"}
    flags = tc.rule_item_flags(dict(rule_items={"spread16000": items}))
    assert all(f["vo12_items_differ"] == differ and f["fixed_item"] == fixed for f in flags["spread16000"].values())


def test_spread_rule_items_keep_the_13us_shape(monkeypatch):
    monkeypatch.setattr(ev, "rule_references", lambda k15, k14: dict(items={"beguard": M6_BE5, "original": "x-on"}))
    items = et.spread_rule_items("k15", "k14")
    assert items == {"beguard": dict(on_label=M6_BE5, off_label=OFF, high_is_off=True),
                     "original": dict(on_label="x-on", off_label=OFF, high_is_off=True)}


# ======================================================================
# 4. 적대적 검토 N4 — 결정 135 ② 규칙의 높은 수 항목은 끔이 아닐 수 있다(문구·키), 13 µs는 그대로
# ======================================================================
def test_rule_design_v3_names_the_high_count_item():
    refs = _v3_refs(M1_BE5, OFF)
    d = ev.rule_design(refs)
    assert "off_label" not in d and "predicted_off_us" not in d
    assert d["menu_off_label"] == OFF and d["predicted_high_item_us"] == list(ev.RULE_PREDICTED_OFF_US)
    assert "high-count item" in d["predicted"]
    legacy = ev.rule_design(dict(items={v: M6_BE5 for v in ev.RULE_VARIANTS}))
    assert legacy["off_label"] == OFF and legacy["predicted_off_us"] == list(ev.RULE_PREDICTED_OFF_US)
    assert "menu_off_label" not in legacy and "predicted_high_item_us" not in legacy


def _rule_values(on, high):
    """규칙 작업·기록 모양(`load_rule`의 반환 중 이 점검이 쓰는 키) — S3a 보호 판 seed 19 하나, 활성 수 4/12."""
    rule = dict(count=ev.RULE_COUNT_KEY, threshold=ev.RULE_THRESHOLD, on_label=on, off_label=high)
    rows = []
    for k in range(ev.DECISIONS_PER_EPISODE):
        start = ev.OBS_WINDOW_US + k * ev.DECISION_US
        n = 12 if ev.RULE_PREDICTED_OFF_US[0] <= start < ev.RULE_PREDICTED_OFF_US[1] else 4
        rows.append(dict(window=k, start_us=start, active_pedca=n, label=high if n >= 8 else on))
    task = dict(variant="beguard", scenario="S3a", seed=19, rule=rule)
    return dict(tasks={"rule-beguard-S3a-s19": task},
                values={("beguard", "S3a"): {19: dict(decisions=rows, checks=dict(rule_actions_match=True))}})


def test_rule_checks_use_high_count_wording_only_for_decision135_plans():
    rule = _rule_values(M6_BE5, M1_BE5)
    v3 = rr.predicted_schedule_check(rule, high_item=True)
    assert v3["status"] == "as predicted" and "predicted_high_item_us" in v3 and "predicted_off_us" not in v3
    assert set(v3["rows"][0]) == {"task_id", "as_predicted", "differing_decisions_us", "first_high_us", "last_high_us"}
    assert (v3["rows"][0]["first_high_us"], v3["rows"][0]["last_high_us"]) == (6_500_000, 12_500_000)
    old = rr.predicted_schedule_check(_rule_values(M6_BE5, OFF))
    assert set(old) == {"status", "runs", "predicted_off_us", "rows"}
    assert set(old["rows"][0]) == {"task_id", "as_predicted", "differing_decisions_us", "first_off_us", "last_off_us"}
    plan_v3 = dict(rule_items={"beguard": M6_BE5}, rule_high_items={"beguard": M1_BE5}, menu_name="v3-be-off")
    plan_old = dict(rule_items={"beguard": M6_BE5})
    t_v3 = rr.rule_action_check(plan_v3, _rule_values(M6_BE5, M1_BE5))["rule"]
    t_old = rr.rule_action_check(plan_old, _rule_values(M6_BE5, OFF))["rule"]
    assert "high-count" in t_v3 and OFF not in t_v3
    assert t_old == f"label = {OFF} if active_pedca >= 8 else the variant's VO4 item"


# ======================================================================
# 5. 적대적 검토 N5 — K15 계획 없는 폴더·메뉴에 없는 항목
# ======================================================================
def test_k15_menu_name_refuses_folder_without_plan(tmp_path):
    with pytest.raises(ValueError, match="K15 상한 계획이 없다"):
        ev.k15_menu_name(tmp_path)
    cs.immutable_json(tmp_path / "plan.json", dict(tasks=[]))
    assert ev.k15_menu_name(tmp_path) == ev.LEGACY_MENU_NAME  # 바탕 항목 집합이 없는 옛 계획 = 13 µs 메뉴


def test_rule_items_from_schedules_names_unknown_item():
    from pedca_sim.agent.menu import menu_by_name

    scheds = {"S3a": [["not_an_item", OFF, "not_an_item"]], "S3b": [[OFF, OFF, OFF]]}
    with pytest.raises(ValueError, match="'not_an_item'가 K = 13 메뉴에 없다"):
        ev.rule_items_from_schedules(scheds, menu_by_name("v3-be-off"))
