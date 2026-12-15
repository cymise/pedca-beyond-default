"""experiments/s3_menu_v2.py — 결정 53·55·60·66 메뉴 v2 S3 상한 러너의 회귀 검사.

1. 항목 집합(7·14, 결정 60)·작업 수·묶음·계획 고정
2. 조성 최선·정적 기준·P1* = 기존 파이프라인 함수(`s3_stage1.select`, `s3_spread.static_estimates`+`choose_p1star`)와 같은
   입력에서 같은 값. P2 일정은 결정 66(BE 짝 정확한 동률 → 앞 구간 BE AIFSN 이어받기) — 7항목에서는 기존 일정과 같고
   14항목에서는 일부러 갈라진다(§7)
3. 관문(결정 28) = `s3_spread.phase_summary`, 결정 29 보고 이름, BE 10 % 표시(결정 47), 전환 2창 p95 = `s3_stage1.transition_p95`
4. 짧은 실제 실행 — 작업 종류마다 하나, 실효 파라미터 확인(STA·AP EDCA BE AIFSN), 결정 32 `run_one`·1단계식 하네스 실행과 정확히 대조,
   BE 없는 조성의 X 대 X+BE5 동일성
5. 실행기(관문·평가 고정 강제·재개), compat → freeze → crosscheck → summarize → audit 전 과정(합성 기록)과 변조 검출
"""
from __future__ import annotations

import copy
import functools
import gzip
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experiments import cwds_followup as cf
from experiments import cwds_screen as cs
from experiments import s3_menu_v2 as m

REPO = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------------
# 1. 항목·작업·계획
# ----------------------------------------------------------------------
def test_item_sets_labels_and_constants():
    from experiments import s3_stage1
    from pedca_sim.agent.menu import parse_combo_label

    assert m.MENU_V2 == {"M1": cf.M1, "M2": cf.M2, "M3": cs.M3, "M4": cs.M4, "M6": cs.M6, "M7": cs.M7, "M8": cf.M8}
    assert list(m.MENU_V2.values()) == ["a2_cw7-7_ds2_p1_q2", "a2_cw3-7_ds2_p4_q1", "a2_cw1-3_ds0_p4_q1",
                                        "a2_cw7-7_ds0_p1_q2", "a2_cw3-7_ds0_p4_q1", "a2_cw1-3_ds0_p4_q2",
                                        "a2_cw7-7_ds0_p4_q1"]
    # 결정 135 ①(2026-11-23): 새 계획의 기본은 메뉴 v3 × BE AIFSN 12항목. 13 µs 14항목은 `menu_v2_be`로 재현한다.
    assert m.DEFAULT_ITEM_SET == "menu_v3_be"
    assert len(m.ITEM_SETS["menu_v2"]) == 7 and len(m.ITEM_SETS["menu_v2_be"]) == 14
    assert m.ITEM_SETS["menu_v2_be"][:7] == m.ITEM_SETS["menu_v2"]  # BE AIFSN 3 항목이 먼저(동률 순서)
    assert all(x.endswith("_be5") for x in m.ITEM_SETS["menu_v2_be"][7:])
    assert m.item_parts(cs.M4 + "_be5") == (cs.M4, 5) and m.item_parts(cs.M4) == (cs.M4, 3)
    assert m.item_name(m.M2 + "_be5") == "M2+BE5" and m.item_name(cs.M3) == "M3"
    assert all(m.standard_item(x) for x in m.ITEM_SETS["menu_v2_be"])
    assert m.M4_PEDCA == parse_combo_label(cs.M4) and m.DEFAULT_EDCA_AIFSN == cf.EDCA_OFF_AIFSN
    assert m.PHASE_COMPOSITIONS == s3_stage1.PHASE_COMPOSITIONS and m.COMPOSITIONS == s3_stage1.COMPOSITIONS
    assert all(m.phase_labels(s) == s3_stage1.phase_labels(s) for s in m.SCENARIOS)
    assert m.BE_AIFSN_HANDLE == cf.B_ITEMS["B-BE5"]["edca_aifsn"]["BE"]
    assert "60" in m.DECISIONS and m.design()["decisions"] == ["53", "55", "60", "66"]


@pytest.mark.parametrize("item_set,n_items", [("menu_v2", 7), ("menu_v2_be", 14), ("menu_v3", 6), ("menu_v3_be", 12)])
def test_task_counts_subsets_and_order(item_set, n_items):
    tasks = m.enumerate_tasks(item_set)
    sub = m.subsets(tasks, item_set)
    static = [t for t in tasks if t["kind"] == "static"]
    sel = [t for t in tasks if t["stage"] == "selection" and t["kind"] == "transition"]
    ev = [t for t in tasks if t["stage"] == "evaluation"]
    assert len(static) == n_items * 3 * 2 * 3 and len(sel) == n_items * 2 * 2 * 3  # 결정 60: 14 → 168
    assert len(ev) == 5 * 2 * 2 * 5 == 100
    assert len(tasks) == len(static) + len(sel) + len(ev)
    assert len({t["task_key"] for t in tasks}) == len(tasks)
    assert [t["task_id"] for t in tasks] == [f"task-{i:03d}" for i in range(len(tasks))]
    gate = sub["gate"]
    assert gate == [t["task_id"] for t in tasks[:len(gate)]]  # 관문이 계획 순서 맨 앞
    assert len(gate) == (12 if item_set.endswith("_be") else 10)
    assert set(gate) <= set(sub["selection"]) and len(sub["selection"]) == len(static) + len(sel)
    assert sub["evaluation"] == [t["task_id"] for t in ev] and len(sub["cpython-crosscheck"]) == 3
    gate_tasks = [t for t in tasks if t["task_id"] in gate]
    assert {(t["kind"], t["payload"], t.get("composition") or t["scenario"], t["name"]) for t in gate_tasks} >= {
        ("static", 16000, "vo4_be12", "M4"), ("static", 160, "vo4_be12", "M6"),
        ("transition", 16000, "S3a", "M4"), ("transition", 160, "S3a", "M6")}
    assert all(t["seed"] == 1 for t in gate_tasks)
    assert {t["seed"] for t in ev} == set(m.EVAL_SEEDS) == {19, 20, 21, 22, 23}
    assert {t["seed"] for t in tasks if t["stage"] == "selection"} == {1, 2, 3}
    assert all((t["episode_us"], t["warmup_us"]) == (18_000_000, 1_000_000) for t in tasks)
    cross = [t for t in tasks if t["task_id"] in sub["cpython-crosscheck"]]
    assert {(t["stage"], t["policy"], t["payload"]) for t in cross} == {
        ("selection", "fixed", 16000), ("evaluation", "P2", 160), ("evaluation", "AGILE-LOW", 16000)}
    assert cross[0]["item"] == {"menu_v2_be": m.M2 + "_be5", "menu_v2": m.M1, "menu_v3_be": m.M1_V3 + "_be5",
                                "menu_v3": m.M1_V3}[item_set]
    assert {t["arrival"] for t in tasks if t["payload"] == 16000} == {"spread"}


def test_plan_locks_item_set_and_design(tmp_path):
    for item_set in m.ITEM_SETS:
        plan = m.plan_value("0" * 40, {"x": "0" * 64}, item_set)
        path = tmp_path / f"{item_set}.json"
        cs.immutable_json(path, plan)
        loaded = m.load_plan(path)
        assert loaded["design"]["item_set"] == item_set and m.plan_items(loaded) == list(m.ITEM_SETS[item_set])
    bad = copy.deepcopy(m.plan_value("0" * 40, {"x": "0" * 64}, "menu_v2"))
    bad["design"]["item_set"] = "menu_v2_be"  # 작업 목록은 7항목인데 설계만 14항목
    path = tmp_path / "bad.json"
    cs.immutable_json(path, bad)
    with pytest.raises(ValueError, match="고정 설계"):
        m.load_plan(path)
    with pytest.raises(ValueError, match="항목 집합"):
        m.design("menu_v9")


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.s3_menu_v2; "
            "print(any(k.startswith('pedca_sim') for k in sys.modules))") % str(REPO)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"


def test_static_measure_reuses_screen_measure_code():
    assert m._MEASURE_STATIC.__code__ is cs.measure.__code__
    assert set(m.REBOUND_NAMES) <= set(cs.measure.__code__.co_names)
    g = m._MEASURE_STATIC.__globals__
    assert g["_policy_spec"] is m.static_policy_spec and g["_check_params"] is m.static_check_params
    assert g["build_scenario"] is cs.build_scenario


# ----------------------------------------------------------------------
# 2. 선택 = 기존 파이프라인
# ----------------------------------------------------------------------
def _random_values(rng, items, ties=False):
    static = {c: {i: [rng.uniform(4000, 30000) for _ in range(3)] for i in items} for c in m.COMPOSITIONS}
    transition = {s: {i: [[rng.uniform(4000, 40000) for _ in range(3)] for _ in range(3)] for i in items}
                  for s in m.SCENARIOS}
    if ties:  # BE 없는 조성: BE AIFSN 3·5가 정확히 같다(같은 궤적)
        for i in items:
            if m.is_be5(i):
                static["vo12_be0"][i] = list(static["vo12_be0"][m.item_parts(i)[0]])
    return static, transition


@pytest.mark.parametrize("seed", range(6))
def test_selection_equals_stage1_select(monkeypatch, seed):
    from experiments import s3_stage1

    items = list(m.ITEM_SETS["menu_v2_be"])
    names = {f"I{k}": label for k, label in enumerate(items)}
    monkeypatch.setattr(s3_stage1, "CANDIDATES", names)
    rng = random.Random(seed)
    static, transition = _random_values(rng, items, ties=seed % 2 == 0)
    rows = {}
    for name, label in names.items():
        for s in m.SELECTION_SEEDS:
            for c, (vo, be) in m.COMPOSITIONS.items():
                rows[c, name, s] = dict(phase_kpi={f"p1-vo{vo}-be{be}": dict(worst_vo_p95_us=static[c][label][s - 1])})
            for sc in m.SCENARIOS:
                rows[sc, name, s] = dict(phase_kpi={lab: dict(worst_vo_p95_us=v) for lab, v in
                                                    zip(m.phase_labels(sc), transition[sc][label][s - 1])})
    for row in rows.values():
        row["vo_msdu_bytes"] = 160
    old = s3_stage1.select(rows, "b" * 64)
    new = m.select_payload(items, static, transition)
    assert {c: names[v] for c, v in old["p2_by_composition"].items()} == new["p2_by_composition"]
    assert old["static_reference_mean_us"] == new["static_reference_mean_us"]
    assert {s: names[v] for s, v in old["p1star_by_scenario"].items()} == new["p1star_by_scenario"]
    assert {s: {names[k]: v for k, v in d.items()} for s, d in old["p1star_scores"].items()} == new["p1star_scores"]
    if seed % 2 == 0:
        assert not m.is_be5(new["p2_by_composition"]["vo12_be0"])  # 동률이면 BE AIFSN 3 항목


@pytest.mark.parametrize("seed", range(4))
def test_selection_equals_s3_spread_functions(monkeypatch, seed):
    from experiments import s3_spread

    items = list(m.ITEM_SETS["menu_v2_be"])
    monkeypatch.setattr(s3_spread, "CANDIDATES", tuple(items))
    rng = random.Random(100 + seed)
    static, transition = _random_values(rng, items, ties=True)
    records = [dict(task=dict(composition=c, candidate=i, seed=s), completion_p95_us=static[c][i][s - 1],
                    epoch_p95_us=1.0) for c in m.COMPOSITIONS for i in items for s in m.SELECTION_SEEDS]
    reference = s3_spread.static_estimates(records)
    rows = {(sc, i, s): dict(phase_kpi={lab: dict(worst_vo_p95_us=v) for lab, v in
                                        zip(m.phase_labels(sc), transition[sc][i][s - 1])})
            for sc in m.SCENARIOS for i in items for s in m.SELECTION_SEEDS}
    old = s3_spread.choose_p1star(rows, reference)
    new = m.select_payload(items, static, transition)
    for key in ("p2_by_composition", "static_reference_mean_us", "p1star_by_scenario", "p1star_scores"):
        assert old[key] == new[key], key


def test_bindings_and_eval_plan_consistency(tmp_path):
    plan = m.plan_value("0" * 40, {"x": "0" * 64})
    items = m.plan_items(plan)
    rng = random.Random(7)
    sel = {str(p): m.select_payload(items, *_random_values(rng, items)) for p in m.PAYLOADS}
    sel["160"]["p1star_by_scenario"]["S3a"] = sel["160"]["p1star_by_scenario"]["S3a"]
    b = m.bindings_from_selection(plan, sel)
    assert len(b) == 100
    for t in plan["tasks"]:
        if t["stage"] != "evaluation":
            continue
        s = sel[str(t["payload"])]
        want = {"P1star": [s["p1star_by_scenario"][t["scenario"]]] * 3,
                "P2": s["p2_schedule_by_scenario"][t["scenario"]]}.get(t["policy"])
        assert b[t["task_id"]] == dict(policy=t["policy"], schedule=want)
    records = {tid: "a" * 64 for tid in plan["subsets"]["selection"]}
    value = m.eval_plan_value(plan, sel, records)
    path = tmp_path / "ev.json"
    cs.immutable_json(path, value)
    assert m.load_eval_plan(path, plan) == value
    bad = copy.deepcopy(value)
    key = next(k for k, v in bad["bindings"].items() if v["policy"] == "P2")
    bad["bindings"][key]["schedule"] = [items[-1]] * 3
    cs.atomic_json(path, bad)
    with pytest.raises(ValueError, match="일정"):
        m.load_eval_plan(path, plan)
    bad = copy.deepcopy(value)
    bad["selection"]["160"]["p2_by_composition"]["vo4_be12"] = items[-1]
    cs.atomic_json(path, bad)
    with pytest.raises(ValueError, match="P2"):
        m.load_eval_plan(path, plan)
    # 결정 66: 일정·표시를 바꾸고 일정에서 유도한 bindings까지 맞춰 써도 실린 정적 평균에서 다시 낸 일정과 달라 거부
    for key, change in (("p2_schedule_by_scenario", lambda v: v[:1] + [items[-1]] + v[2:]),
                        ("p2_be_inherited_by_scenario", lambda v: [not x for x in v]),
                        ("p2_be_pair_tied_by_scenario", lambda v: [not x for x in v])):
        bad = copy.deepcopy(value)
        bad["selection"]["160"][key]["S3b"] = change(bad["selection"]["160"][key]["S3b"])
        bad["bindings"] = m.bindings_from_selection(plan, bad["selection"])
        cs.atomic_json(path, bad)
        with pytest.raises(ValueError, match="결정 66"):
            m.load_eval_plan(path, plan)


# ----------------------------------------------------------------------
# 3. 관문·보고 이름·BE 표시·전환 p95
# ----------------------------------------------------------------------
def _phase_kpi(p95):
    return dict(worst_vo_p95_us=p95, be_txops=0, be_txops_sta=0, be_txops_ap=0, vo_drops_retry=0, vo_drops_lifetime=0)


@pytest.mark.parametrize("seed", range(40))
def test_gate_equals_s3_spread_phase_summary(seed):
    from experiments import s3_spread

    rng = random.Random(seed)
    p2 = [rng.uniform(5000, 30000) for _ in range(5)]
    p1 = [x * rng.uniform(0.95, 1.25) + rng.uniform(-500, 500) for x in p2]
    old = s3_spread.phase_summary([_phase_kpi(v) for v in p1], [_phase_kpi(v) for v in p2])
    new = m.gate_numbers(p1, p2)
    assert new["gate_numeric_conditions_met"] == old["gate_numeric_conditions_met"]
    assert new["relative_regret_pct"] == old["relative_regret_pct"]
    assert new["paired_delta_us"] == old["paired_delta_us"]


def test_gate_boundaries():
    assert m.gate_numbers([11.0] * 5, [10.0] * 5)["gate_numeric_conditions_met"]  # 정확히 10 %, CI 폭 0
    assert not m.gate_numbers([10.99] * 5, [10.0] * 5)["gate_numeric_conditions_met"]
    assert not m.gate_numbers([1, 1, 11, 21, 21], [10.0] * 5)["gate_numeric_conditions_met"]  # CI가 0 포함
    same = m.gate_numbers([10.0, 11, 12, 13, 14], [10.0, 11, 12, 13, 14])
    assert same["relative_regret_pct"] == 0 and not same["gate_numeric_conditions_met"]


def test_decision29_categories():
    labels = [(s, lab) for s in m.SCENARIOS for lab in m.phase_labels(s)]
    be_active = {(s, lab): not lab.endswith("be0") for s, lab in labels}

    def met(hits160=(), hits_large=()):
        return {"160": {k: k in hits160 for k in labels}, "16000": {k: k in hits_large for k in labels}}

    s3b_mid = ("S3b", "p2-vo12-be0")
    assert m.decision29_category(met([("S3a", "p1-vo4-be12")]), be_active)["category"] == m.CATEGORY_PASS
    assert m.decision29_category(met([s3b_mid, ("S3b", "p1-vo12-be12")]), be_active)["category"] == m.CATEGORY_PASS
    assert m.decision29_category(met([s3b_mid]), be_active)["category"] == m.CATEGORY_WEAK
    assert m.decision29_category(met((), [s3b_mid]), be_active)["category"] == m.CATEGORY_LARGE_ONLY
    assert m.decision29_category(met(), be_active)["category"] == m.CATEGORY_FAIL


def test_be_flag_boundary():
    assert m.be_flag([90.0] * 5, [100.0] * 5)["flag_decrease_10pct"]  # 정확히 −10 %
    assert not m.be_flag([90.01] * 5, [100.0] * 5)["flag_decrease_10pct"]
    zero = m.be_flag([0.0] * 5, [0.0] * 5)
    assert zero["relative_change_pct"] is None and zero["ratio"] is None and not zero["flag_decrease_10pct"]


def test_transition_p95_equals_stage1():
    from experiments import s3_stage1

    rng = random.Random(3)
    windows = [{str(i): [rng.randint(100, 50000) for _ in range(rng.randint(1, 6))] for i in range(1, 13)}
               for _ in range(18)]
    for scen in m.SCENARIOS:
        row = dict(scenario=scen, window_vo_samples=windows)
        for boundary in (6, 12):
            vo = m.COMPOSITIONS[m.PHASE_COMPOSITIONS[scen][boundary // 6]][0]
            assert m.transition_worst_p95(windows, range(1, vo + 1), boundary) == s3_stage1.transition_p95(row, boundary)
    windows[7].pop("3")
    windows[6].pop("3")
    assert m.transition_worst_p95(windows, range(1, 13), 6) is None


def test_schedule_actions_and_policies():
    from pedca_sim.agent.types import ParamAction

    assert isinstance(m.item_action(cs.M4), ParamAction)
    scoped = m.item_action(m.M1 + "_be5")
    assert set(scoped) == {"bss", "sta"} and scoped["bss"][0].edca == {"aifsn": {"BE": 5}}
    assert scoped["sta"][m.AP_ID].edca == {"aifsn": {"BE": 5}} and scoped["sta"][m.AP_ID].pedca == {}
    mixed = m.schedule_actions([cs.M4 + "_be5", m.M1, cs.M4 + "_be5"])
    assert [a["bss"][0].edca["aifsn"]["BE"] for a in mixed] == [5, 3, 5]  # 3도 명시해 되돌린다
    assert all(isinstance(a, ParamAction) for a in m.schedule_actions([cs.M4, m.M1, cs.M4]))
    with pytest.raises(ValueError):
        m.check_schedule(dict(kind="transition", policy="P1star"), [cs.M4, m.M1, cs.M4])
    with pytest.raises(ValueError):
        m.check_schedule(dict(kind="transition", policy="P0"), [cs.M4] * 3)


# ----------------------------------------------------------------------
# 4. 짧은 실제 실행
# ----------------------------------------------------------------------
#: 짧은 실제 실행은 13 µs 14항목 집합(재현 경로)의 작업으로 — 메뉴 v3 집합은 같은 측정 함수에 다른 항목만 준다.
TASKS = m.enumerate_tasks("menu_v2_be")
STATIC_G = dict(episode_us=200_000, warmup_us=100_000)
TRANS_G = dict(episode_us=300_000, warmup_us=50_000, window_us=50_000)


def plan_task(**kw):
    found = [t for t in TASKS if all(t.get(k) == v for k, v in kw.items())]
    assert len(found) == 1, kw
    return found[0]


SMOKE = {
    "static-16k-m4": (dict(plan_task(kind="static", payload=16000, composition="vo4_be12", item=cs.M4, seed=1),
                           **STATIC_G), None),
    "static-160-m4-be0": (dict(plan_task(kind="static", payload=160, composition="vo12_be0", item=cs.M4, seed=1),
                               **STATIC_G), None),
    "static-160-m4be5-be0": (dict(plan_task(kind="static", payload=160, composition="vo12_be0", item=cs.M4 + "_be5",
                                            seed=1), **STATIC_G), None),
    "trans-16k-m2be5": (dict(plan_task(stage="selection", kind="transition", payload=16000, scenario="S3a",
                                       item=m.M2 + "_be5", seed=2), **TRANS_G), [m.M2 + "_be5"] * 3),
    "trans-160-p2-mixed": (dict(plan_task(stage="evaluation", payload=160, scenario="S3a", policy="P2", seed=19),
                                **TRANS_G), [cs.M4 + "_be5", m.M1, cs.M4 + "_be5"]),
    "trans-160-p0": (dict(plan_task(stage="evaluation", payload=160, scenario="S3b", policy="P0", seed=20), **TRANS_G),
                     None),
    # 결정 66 이어받기 일정(S3b: BE5 → BE 없는 구간 동률 → BE5) — BE AIFSN이 안 바뀌어도 경계마다 명시
    "trans-160-p2-inherited": (dict(plan_task(stage="evaluation", payload=160, scenario="S3b", policy="P2", seed=22),
                                    **TRANS_G), [m.M2 + "_be5", cs.M4 + "_be5", m.M2 + "_be5"]),
    "trans-16k-agile-low": (dict(plan_task(stage="evaluation", payload=16000, scenario="S3a", policy="AGILE-LOW",
                                           seed=23), **TRANS_G), None),
}
_CACHE = {}


def smoke(name):
    if name not in _CACHE:
        task, schedule = SMOKE[name]
        _CACHE[name] = m.measure(task, schedule)
    return _CACHE[name]


@pytest.mark.parametrize("name", sorted(SMOKE))
def test_smoke_one_task_of_each_kind(name):
    task, schedule = SMOKE[name]
    result, rl, timing = smoke(name)
    assert result["checks"]["rejections"] == 0 and result["checks"]["trace_complete"] is True
    assert timing["episode_wall_s"] > 0 and rl["n_bins"] == task["episode_us"] // cs.BIN_US
    check = result["params_check"]
    if task["kind"] == "static":
        be = m.item_parts(task["item"])[1]
        assert result["primary"]["value_us"] > 0 and result["secondary"]["harness_worst_vo_p95_us"] > 0
        assert check["windows_checked"] == 1 and check["final_edca_aifsn"] == check["ap_edca_aifsn"] == {"VO": 2, "BE": be}
        kind = "scoped" if be == 5 else "param"
        assert [a["action"]["kind"] for a in result["applied_actions"]] == [kind]
        return
    assert result["schedule"] == schedule and len(result["phases"]) == 3
    assert all(p["worst_vo_p95_us"] > 0 and p["ds_cts"]["events"] >= p["ds_cts"]["received_events"]
               for p in result["phases"])
    assert result["whole"]["be_success_bytes"]["total"] == sum(p["be_success_bytes"]["total"] for p in result["phases"])
    assert set(result["transition_worst_vo_p95_us"]) == {"100000", "200000"}
    assert len(rl["fragments"]["sta_id"]) == len(rl["fragments"]["success_us"]) > 0
    assert check["windows_checked"] == 5  # 300 ms / 50 ms 창 — 워밍업 뒤 모든 창
    if task["policy"] == "AGILE-LOW":
        assert result["applied_actions"] == [] and result["standard"] is False
        assert result["config_summary"]["legacy_ds_slot_aifsn"] == [True]
    elif task["policy"] == "P0":
        assert result["applied_actions"] == [] and check["final_edca_aifsn"] == {"VO": 2, "BE": 3}
        assert check["expected"] == m.M4_PEDCA
    elif task["policy"] == "P2":
        # 구간 경계마다 BE AIFSN을 BSS·AP에 명시한다 — 이어받기로 값이 그대로여도(5 → 5 → 5) 세 번 다 건다
        want_be = [m.item_parts(x)[1] for x in schedule]
        assert [a["start_us"] for a in result["applied_actions"]] == [50_000, 100_000, 200_000]
        assert [a["action"]["bss"]["0"]["edca"]["aifsn"]["BE"] for a in result["applied_actions"]] == want_be
        assert [a["action"]["sta"]["0"]["edca"]["aifsn"]["BE"] for a in result["applied_actions"]] == want_be
        assert result["parameter_changes"] == 2 and check["explicit_be"] is True
        assert result["be_aifsn_schedule"] == want_be
        assert check["final_edca_aifsn"] == check["ap_edca_aifsn"] == {"VO": 2, "BE": want_be[-1]}
    else:
        assert len(result["applied_actions"]) == 1 and check["final_edca_aifsn"] == {"VO": 2, "BE": 5}
        assert result["applied_actions"][0]["action"]["sta"] == {"0": {"edca": {"aifsn": {"BE": 5}}}}


def _jl(x):
    return json.loads(cs.canonical(x))


def test_transition_16000_matches_decision32_run_one_exactly():
    from experiments.s3_spread_measure import run_one

    task = dict(plan_task(stage="selection", kind="transition", payload=16000, scenario="S3a", item=cs.M4, seed=1),
                **TRANS_G)
    new, _, _ = m.measure(task, [cs.M4] * 3)
    old = run_one(dict(stage="selection", scenario="S3a", seed=1, policy=cs.M4, schedule=[cs.M4] * 3,
                       episode_us=TRANS_G["episode_us"], warmup_us=TRANS_G["warmup_us"], task_id="x"),
                  window_us=TRANS_G["window_us"])
    rows = m.compare_transition_d32(task, dict(result=_jl(new)), _jl(old))
    assert len(rows) > 100 and all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    tampered = _jl(old)
    tampered["phase_events"]["p2-vo12-be12"]["be"]["ap"]["model_success_bytes"] += 1
    bad = [r["field"] for r in m.compare_transition_d32(task, dict(result=_jl(new)), tampered) if not r["equal"]]
    assert bad == ["phase_events.p2-vo12-be12.be.ap.model_success_bytes"]


def test_transition_160_matches_plain_stage1_style_run():
    """기록·계측을 켠 이 러너의 실행 = 계측 없는 1단계식 하네스 실행(같은 시나리오·정책)."""
    from pedca_sim.harness import FixedParamsPolicy, PolicySpec, run_episode
    from pedca_sim.harness.result import jsonable
    from pedca_sim.harness.spec import S3A_DEFAULT_PHASES, s3_density_intel

    task = dict(plan_task(stage="selection", kind="transition", payload=160, scenario="S3a", item=cs.M6, seed=1),
                **TRANS_G)
    new, _, _ = m.measure(task, [cs.M6] * 3)
    layout = tuple((vo, be, 100_000) for vo, be, _ in S3A_DEFAULT_PHASES)
    scenario = s3_density_intel(layout, vo_msdu_bytes=160, window_us=50_000, warmup_windows=1, name="S3a")
    ep = run_episode(scenario, PolicySpec("M6", functools.partial(FixedParamsPolicy, m.item_action(cs.M6))), 1)
    old = _jl(jsonable(dict(fingerprint=ep.fingerprint, kpi=ep.kpi, phase_kpi=ep.phase_kpi, decisions=ep.decisions,
                            window_vo_samples=ep.window_vo_samples)))
    rows = m.compare_transition_stage1(task, dict(result=_jl(new)), old)
    assert all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    assert {r["field"].split(".")[0] for r in rows} >= {"fingerprint", "phase_kpi", "kpi", "applied_actions",
                                                        "window_vo_samples_sha256", "transition_worst_vo_p95_us"}


def test_full_geometry_160_scenario_is_stage1_scenario():
    from experiments import s3_stage1

    task = plan_task(stage="evaluation", payload=160, scenario="S3b", policy="P0", seed=19)
    spec, _ = m.build_transition_scenario(task, trace=False)
    old = s3_stage1.scenario("S3b", 160)
    assert (spec.name, spec.window_us, spec.phases) == (old.name, old.window_us, old.phases)
    assert spec.build(19) == old.build(19)


def test_static_16000_gate_quantities_match_decision32_definitions(monkeypatch):
    """정적 관문 비교의 두 값: 성공 시각 p95 = `s3_spread.completion_static_p95`, 주 지표 = E·F 코호트 p95."""
    from experiments import burst_spread_measure, s3_spread

    task, _ = SMOKE["static-16k-m4"]
    new, _, _ = smoke("static-16k-m4")
    old = burst_spread_measure.run_one(dict(composition="vo4_be12", seed=1, arrival="spread", candidate=cs.M4,
                                            be_mode="random", episode_us=STATIC_G["episode_us"],
                                            warmup_us=STATIC_G["warmup_us"]))
    monkeypatch.setattr(s3_spread, "WARMUP_US", STATIC_G["warmup_us"])
    monkeypatch.setattr(s3_spread, "EPISODE_US", STATIC_G["episode_us"])
    completion = s3_spread.completion_static_p95(dict(composition="vo4_be12", task_id="x"), old)
    d32 = {("vo4_be12", cs.M4, 1): dict(completion_p95_us=completion,
                                        epoch_p95_us=old["measurement"]["worst_sta_fragment_p95_us"])}
    rows = m.compare_static_16000(task, dict(result=new), d32)
    assert len(rows) == 2 and all(r["equal"] for r in rows), rows
    assert new["fingerprint"] == old["fingerprint"]


def test_be5_scoped_action_keeps_trajectory_without_be_traffic():
    a, rla, _ = smoke("static-160-m4-be0")
    b, rlb, _ = smoke("static-160-m4be5-be0")
    rows = m.compare_be_identity(dict(result=_jl(b)), _jl(rlb), dict(result=_jl(a)), _jl(rla))
    assert len(rows) > 50 and all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    assert a["applied_actions"] != b["applied_actions"]


def _transition_episode(task, schedule):
    from pedca_sim.harness import run_episode

    scenario, _ = m.build_transition_scenario(task, trace=False)
    phase_us = task["episode_us"] // 3
    captured = {}
    ep = run_episode(scenario, m.transition_policy_spec(task, schedule, phase_us), task["seed"],
                     inspect=lambda env, _p: captured.update(cs._capture(env, 12)))
    return ep, captured, m.applications(task, schedule, phase_us, scenario.window_us)


def test_check_effective_rejects_wrong_be_aifsn_and_actions():
    task, schedule = SMOKE["trans-160-p2-mixed"]
    ep, captured, apps = _transition_episode(task, schedule)
    ok = m.check_effective(ep, captured, apps)
    assert ok["windows_checked"] == 5 and ok["final_edca_aifsn"] == {"VO": 2, "BE": 5}

    def broken(mutate, match):
        e, c = copy.deepcopy(ep), copy.deepcopy(captured)
        mutate(e, c)
        with pytest.raises(ValueError, match=match):
            m.check_effective(e, c, apps)

    def window(e, k):
        return [d for d in e.decisions if d["decided"]][k]

    broken(lambda e, c: window(e, 2)["info"]["aifsn"].update(BE=5), "BSS EDCA AIFSN")
    broken(lambda e, c: window(e, 3)["info"]["sta_params"][0]["edca"]["aifsn"].update(BE=3), "AP EDCA AIFSN")
    broken(lambda e, c: window(e, 1)["info"]["sta_params"].append(dict(sta_id=5, edca={})), "자기 뷰")
    broken(lambda e, c: window(e, 0)["info"]["bss_params"][0]["pedca"].update(cwds=2), "BSS P-EDCA")
    broken(lambda e, c: [s for s in c["stations"] if s["is_ap"]][0]["edca_aifsn"].update(BE=3), "최종 EDCA")
    broken(lambda e, c: c["stations"][3]["pedca"].update(cwmin=1), "최종 P-EDCA|최종 EDCA")
    broken(lambda e, c: e.config_summary["ap_edca_params"][0]["aifsn"].update(BE=5), "워밍업")
    with pytest.raises(ValueError, match="적용 시각"):
        m.check_effective(ep, captured, apps[:2])
    with pytest.raises(ValueError, match="적용 행동"):
        m.check_effective(ep, captured, [apps[0], (apps[1][0], cs.M3), apps[2]])


# ----------------------------------------------------------------------
# 5. 실행기·전 과정(합성 기록)
# ----------------------------------------------------------------------
TIMING = dict(decision_ms_mean=0.1, decision_ms_max=0.2)


def _factor(label, comp):
    """항목·조성의 합성 지연 배율. BE 없는 조성에서는 BE AIFSN을 무시한다(실제와 같이 같은 궤적).
    vo12_be12에서는 M2+BE5를 확실한 최선으로 둔다 — S3b P2가 BE5 → (BE 없는 구간 동률) → BE5로 결정 66 이어받기를 실제로
    지나고, 기존 동률 순서 일정(가운데 BE AIFSN 3)과 갈라지게."""
    if (label, comp) == (m.M2 + "_be5", "vo12_be12"):
        return 0.5
    key = m.item_parts(label)[0] if m.COMPOSITIONS[comp][1] == 0 and label not in m.AGILE_POLICIES else label
    return 0.7 + (int(cs.sha(f"{key}|{comp}".encode())[:6], 16) % 600) / 1000


def _fragments(rng, sta_ids, episode_us, factor_of_window):
    frag = dict(sta_id=[], enqueue_us=[], success_us=[])
    for sid in sta_ids:
        for w in range(episode_us // 1_000_000):
            for _ in range(3):
                done = w * 1_000_000 + rng.randrange(1_000_000)
                delay = int(rng.randint(1000, 30000) * factor_of_window(w))
                frag["sta_id"].append(sid)
                frag["enqueue_us"].append(max(done - delay, 0))
                frag["success_us"].append(done)
    return frag


def _windows(frag, n):
    windows = [{} for _ in range(n)]
    for sid, enq, done in zip(frag["sta_id"], frag["enqueue_us"], frag["success_us"]):
        windows[done // 1_000_000].setdefault(str(sid), []).append(done - enq)
    return windows


def _p95(frag, sta_ids, start, end):
    from pedca_sim.harness.kpi import worst_sta_percentile

    per = {i: [] for i in sta_ids}
    for sid, enq, done in zip(frag["sta_id"], frag["enqueue_us"], frag["success_us"]):
        if sid in per and start <= done < end:
            per[sid].append(done - enq)
    return worst_sta_percentile(per, 95)[0]


def fake_data(task, schedule):
    """합성 결과·RL 부가 파일·창 표본(러너가 싣는 모양 — compat·summarize·audit가 쓰는 필드)."""
    ep_us, wu = task["episode_us"], task["warmup_us"]
    if task["kind"] == "static":
        comp = task["composition"]
        key = m.item_parts(task["item"])[0] if m.COMPOSITIONS[comp][1] == 0 else task["item"]
        rng = random.Random(f"{task['payload']}|{comp}|{key}|{task['seed']}")
        vo = m.COMPOSITIONS[comp][0]
        frag = _fragments(rng, range(1, vo + 1), ep_us, lambda w: _factor(task["item"], comp))
        p95 = _p95(frag, range(1, vo + 1), wu, ep_us)
        fp = cs.sha(f"fp|{task['payload']}|{comp}|{key}|{task['seed']}".encode())
        phase = dict(worst_vo_p95_us=p95, be_txops=10, be_txops_sta=8, be_txops_ap=2, ds_transmitted=4)
        kpi = dict(rejections=0, actions_applied=1, vo_mean_us=1.0 + p95 / 1e9)
        action = {"kind": "param"}
        result = dict(format=1, task=task, condition=task["condition"], item=task["item"], mode="param", standard=True,
                      scenario=comp, policy=task["name"], seed=task["seed"], episode_us=ep_us, window_us=1_000_000,
                      num_windows=18, phase_label="p1", fingerprint=fp, primary=dict(metric="x", value_us=p95 if task["payload"] == 160 else p95 * 1.01),
                      secondary=dict(harness_worst_vo_p95_us=p95), be=dict(model_success_bytes=5),
                      mechanism=dict(ds_cts=dict(events=1)), measurement=None, event_summary=dict(x=1),
                      input_sha256=None, epoch_payload_sha256=None, phase_kpi=phase, kpi=kpi, active=dict(n=vo),
                      final_pedca_params={"1": {"aifsn": 2}}, config_summary=dict(x=1),
                      params_check=dict(item=task["item"]), applied_actions=[dict(window=1, action=action)],
                      trace=dict(digest_sha256=fp),
                      checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                                  ds_cts_counts_consistent=True, trace_complete=True))
        rl = dict(format=1, task_id=task["task_id"], task_key=task["task_key"], item=task["item"], mode="param",
                  fragments=frag)
        return result, rl, None
    scen, pol = task["scenario"], task["policy"]
    comps = m.PHASE_COMPOSITIONS[scen]
    phase_us = ep_us // 3
    if pol in m.AGILE_POLICIES:
        labels = [pol] * 3
    else:
        labels = schedule or [m.P0_ITEM] * 3
    rng = random.Random(f"{task['task_key']}")
    frag = _fragments(rng, range(1, 13), ep_us, lambda w: _factor(labels[min(w // 6, 2)], comps[min(w // 6, 2)]))
    windows = _windows(frag, ep_us // 1_000_000)
    phases, phase_kpi, phase_events = [], {}, {}
    for k, comp in enumerate(comps):
        vo, be = m.COMPOSITIONS[comp]
        label = m.phase_labels(scen)[k]
        start, end = (wu if k == 0 else k * phase_us), (k + 1) * phase_us
        p95 = _p95(frag, range(1, vo + 1), start, end)
        sta_b = rng.randint(1_000_000, 9_000_000) if be else rng.randint(0, 1000)
        if labels[k] == "AGILE-LOW" or (labels[k] not in m.AGILE_POLICIES and m.is_be5(labels[k])):
            sta_b //= 3  # 합성: BE를 줄이는 경우(결정 47 표시 경로를 지나게)
        ap_b = sta_b // 4
        att = rng.randint(100, 400)
        ds = dict(events=rng.randint(50, 90), received_events=40, collided_events=10, ds_cts_frames=100)
        phases.append(dict(label=label, composition=comp, vo=vo, be=be, be_active=be > 0, start_us=start, end_us=end,
                           kpi_sta_ids=list(range(1, vo + 1)), worst_vo_p95_us=p95,
                           be_success_bytes=dict(sta=sta_b, ap=ap_b, total=sta_b + ap_b),
                           be_txop_attempts=dict(total=att, sta=att - 20, ap=20), ds_cts=ds,
                           vo_drops=dict(retry=0, lifetime=0)))
        phase_kpi[label] = dict(worst_vo_p95_us=p95, be_txops=att, be_txops_sta=att - 20, be_txops_ap=20,
                                vo_mean_us=1.0 + p95 / 1e9, actions_applied=0)
        phase_events[label] = dict(be=dict(sta=dict(model_success_bytes=sta_b), ap=dict(model_success_bytes=ap_b)))
    whole = dict(be_success_bytes={k: sum(p["be_success_bytes"][k] for p in phases) for k in ("sta", "ap", "total")},
                 be_txop_attempts={k: sum(p["be_txop_attempts"][k] for p in phases) for k in ("sta", "ap", "total")},
                 ds_cts=dict(events=sum(p["ds_cts"]["events"] for p in phases), received_events=120))
    transition = {}
    for k in (1, 2):
        vo = m.COMPOSITIONS[comps[k]][0]
        transition[str(k * phase_us)] = m.transition_worst_p95(windows, range(1, vo + 1), k * 6)
    apps = [] if pol in ("P0",) + m.AGILE_POLICIES else (
        [(1_000_000, schedule[0]), (phase_us, schedule[1]), (2 * phase_us, schedule[2])] if pol == "P2"
        else [(1_000_000, schedule[0])])
    applied = [dict(window=at // 1_000_000, start_us=at, action={"kind": "param", "item": lab}) for at, lab in apps]
    fp = cs.sha(f"fp|{task['payload']}|{scen}|{task['seed']}|{json.dumps(labels)}".encode())
    group = None if task["payload"] == 160 else dict(worst_sta_group_completion_p95_us=50000.0 + task["seed"])
    result = dict(format=1, task=task, kind="transition", payload=task["payload"], scenario=scen, policy=task["name"],
                  seed=task["seed"], episode_us=ep_us, window_us=task["window_us"], num_windows=18, schedule=schedule,
                  fingerprint=fp, phases=phases, whole=whole, phase_kpi=phase_kpi,
                  kpi=dict(rejections=0, actions_applied=len(applied), jain_vo_mean_latency=0.9),
                  event_summary=dict(n=1),
                  phase_events=phase_events, transition_worst_vo_p95_us=transition, applied_actions=applied,
                  parameter_changes=sum(a["action"] != b["action"] for a, b in zip(applied, applied[1:])),
                  final_pedca_params={"1": {"aifsn": 2}}, params_check=dict(labels=labels),
                  input_sha256=None if task["payload"] == 160 else cs.sha(b"in"),
                  epoch_payload_sha256=None if task["payload"] == 160 else cs.sha(b"ep"),
                  group_diagnostics=group, window_vo_samples_sha256=cs.sha(cs.canonical(windows)),
                  trace=dict(digest_sha256=fp),
                  checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                              ds_cts_counts_consistent=True, trace_complete=True, windows_match_successes=True,
                              phases_recomputed=True))
    rl = dict(format=1, task_id=task["task_id"], task_key=task["task_key"], kind="transition", fragments=frag)
    return result, rl, windows


def fake_measure(task, schedule):
    result, rl, _ = fake_data(task, schedule)
    return result, rl, dict(episode_wall_s=0.0)


def _with_timing(kpi):
    return dict(kpi, **TIMING)


def write_old_records(root, plan, out):
    """관문 작업의 새 합성 기록에서 예전(결정 32·1단계) 형식의 기록을 만든다 — 같은 궤적이면 같은 값."""
    from experiments.burst_spread import canonical as bs_canonical, sha as bs_sha

    root = Path(root)
    (root / "s1").mkdir(parents=True, exist_ok=True)
    static_rows = []
    gate = {t["task_id"]: t for t in plan["tasks"] if t["task_id"] in plan["subsets"]["gate"]}
    for tid, t in gate.items():
        rec = cs.read_json(Path(out) / "tasks" / f"{tid}.json")
        r = rec["result"]
        if t["kind"] == "static" and m.is_be5(t["item"]):
            continue
        if t["kind"] == "static" and t["payload"] == 16000:
            static_rows.append(dict(task=dict(composition=t["composition"], candidate=t["item"], seed=t["seed"],
                                              arrival="spread", be_mode="random", legacy=False),
                                    completion_p95_us=r["secondary"]["harness_worst_vo_p95_us"],
                                    epoch_p95_us=r["primary"]["value_us"]))
            continue
        if t["kind"] == "static":
            vo, be = m.COMPOSITIONS[t["composition"]]
            label = f"p1-vo{vo}-be{be}"
            row = dict(scenario=t["composition"], policy=m.stage1_name(t["item"]), seed=t["seed"], vo_msdu_bytes=160,
                       episode_us=18_000_000, window_us=1_000_000, fingerprint=r["fingerprint"],
                       phase_kpi={label: _with_timing(r["phase_kpi"])}, kpi=_with_timing(r["kpi"]),
                       decisions=[dict(window=0, applied=False, action=None)]
                       + [dict(window=a["window"], applied=True, action=a["action"]) for a in r["applied_actions"]])
            (root / "s1" / f"{t['composition']}__{m.stage1_name(t['item'])}__{t['seed']}.json").write_bytes(
                cs.canonical(row))
            continue
        _, _, windows = fake_data(t, [t["item"]] * 3)
        decisions = [dict(window=0, start_us=0, applied=False, action=None)] + [
            dict(window=a["window"], start_us=a["start_us"], applied=True, action=a["action"])
            for a in r["applied_actions"]]
        common = dict(fingerprint=r["fingerprint"], phase_kpi={k: _with_timing(v) for k, v in r["phase_kpi"].items()},
                      kpi=_with_timing(r["kpi"]), decisions=decisions, window_vo_samples=windows)
        if t["payload"] == 160:
            row = dict(common, scenario=t["scenario"], policy=m.stage1_name(t["item"]), seed=t["seed"],
                       vo_msdu_bytes=160, episode_us=18_000_000, window_us=1_000_000)
            (root / "s1" / f"{t['scenario']}__{m.stage1_name(t['item'])}__{t['seed']}.json").write_bytes(
                cs.canonical(row))
        else:
            d32_task = m.d32_selection_task(t["scenario"], t["item"], t["seed"])
            result = dict(common, task=d32_task, **{k: r[k] for k in (
                "input_sha256", "epoch_payload_sha256", "event_summary", "phase_events", "group_diagnostics",
                "final_pedca_params")})
            path = root / "d32" / "tasks" / f"{d32_task['task_id']}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bs_canonical(dict(task=d32_task, result=result, result_sha=bs_sha(bs_canonical(result)))))
    (root / "d32_static.json").write_bytes(cs.canonical(dict(records=static_rows)))
    return dict(d32_static=root / "d32_static.json", d32_selection=root / "d32", s1_selection=root / "s1")


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    """합성 기록으로 관문 → compat → 선택 → freeze → 평가 → 교차 확인 → summarize → audit 전 과정."""
    root = tmp_path_factory.mktemp("s3v2")
    plan = m.plan_value("0" * 40, m.source_hashes(), "menu_v2_be")
    plan_path = root / "plan.json"
    cs.immutable_json(plan_path, plan)
    out, cpy = root / "main", root / "cpython"
    run = functools.partial(m.run_tasks, plan_path, workers=0, measure_fn=fake_measure)
    events = {}
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        run(out, subset="selection")
    assert run(out, subset="gate")["done"] == len(plan["subsets"]["gate"])
    old = write_old_records(root / "old", plan, out)
    code, report = m.run_compat(plan_path, out, old["d32_static"], old["d32_selection"], old["s1_selection"])
    events["compat"] = (code, report)
    assert code == 0, report["errors"] or [c["mismatches"][:2] for c in report["comparisons"] if not c["equal"]]
    with pytest.raises(ValueError, match="고정 평가 계획"):
        run(out, subset="evaluation")
    assert run(out, subset="selection")["done"] == len(plan["subsets"]["selection"])
    value = m.freeze(plan_path, out)
    assert m.freeze(plan_path, out) == value  # 같은 값이면 다시 불러도 그대로
    assert run(out, subset="evaluation")["done"] == 100
    with pytest.raises(ValueError, match="관문"):
        run(cpy, subset="cpython-crosscheck")  # 관문 기록 없는 폴더 + 보고 없음
    run(cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    code, cross = m.crosscheck(plan_path, out, cpy, root / "crosscheck.json")
    assert code == 0, cross
    summary = m.summarize(plan_path, out, crosscheck_path=root / "crosscheck.json")
    code, audit = m.audit(plan_path, out, crosscheck_path=root / "crosscheck.json")
    assert code == 0, audit["findings"][:5]
    return dict(root=root, plan=plan, plan_path=plan_path, out=out, cpy=cpy, old=old, summary=summary, audit=audit,
                events=events, eval_plan=value)


def test_pipeline_end_to_end(pipeline):
    s, plan = pipeline["summary"], pipeline["plan"]
    assert pipeline["audit"]["status"] == "PASS"
    assert s["design"]["item_set"] == "menu_v2_be" and len(s["records"]) == 520
    assert s["decision29"]["category"] in (m.CATEGORY_PASS, m.CATEGORY_WEAK, m.CATEGORY_LARGE_ONLY, m.CATEGORY_FAIL)
    assert s["decision53"]["gain_at_160"] == bool(s["decision29"]["met_160"])
    assert s["be_free_identity"] == dict(checked=7 * 2 * 3, all_equal=True, mismatches=[])
    for payload in ("160", "16000"):
        for scen in m.SCENARIOS:
            block = s["evaluation"][payload][scen]
            assert set(block["phases"]) == set(m.phase_labels(scen))
            p2 = block["phases"][m.phase_labels(scen)[0]]["policies"]["P2"]
            assert p2["vs_p2"]["paired_delta_us"]["mean"] == 0 and block["max_phase_regret_pct"]["P2"]["mean"] == 0
            assert [i["a"] + i["b"] for i in block["identity"]] == ["P0P1star", "P0P2", "P1starP2"]
            assert (block["group_completion_p95_us"]["P0"] is None) == (payload == "160")
    rows = s["rows"]
    assert len(rows) == 2 * 2 * (3 + 1) * 5
    md = (pipeline["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "결정 29" in md and "결정 53" in md and "⚑" in md  # 합성 BE5가 BE를 줄여 표시 경로를 지난다
    assert any(f["policy"] != "P0" for f in s["be_cost_flags"])
    assert s["provenance"]["crosscheck"]["status"] == "PASS"
    ev = pipeline["eval_plan"]
    for t in plan["tasks"]:
        if t["stage"] == "evaluation" and t["policy"] == "P2":
            assert ev["bindings"][t["task_id"]]["schedule"] == \
                ev["selection"][str(t["payload"])]["p2_schedule_by_scenario"][t["scenario"]]
    # 결정 66이 전 과정에서 실제로 걸린다: S3b P2 = M2+BE5 → M4+BE5(이어받기) → M2+BE5, 기존 동률 순서라면 가운데가 M4
    be5 = m.M2 + "_be5", cs.M4 + "_be5"
    for payload in ("160", "16000"):
        sel = ev["selection"][payload]
        assert sel["p2_by_composition"] == {"vo4_be12": sel["p2_by_composition"]["vo4_be12"], "vo12_be12": be5[0],
                                            "vo12_be0": cs.M4}
        assert sel["p2_schedule_by_scenario"]["S3b"] == [be5[0], be5[1], be5[0]]
        assert sel["p2_be_inherited_by_scenario"] == {"S3a": [False] * 3, "S3b": [False, True, False]}
        assert sel["p2_be_pair_tied_by_scenario"]["S3b"] == [False, True, False]
        assert sel["p2_schedule_by_scenario"]["S3a"] == [sel["p2_by_composition"][c] for c in m.PHASE_COMPOSITIONS["S3a"]]
        assert s["evaluation"][payload]["S3b"]["schedules"]["P2"] == [be5[0], be5[1], be5[0]]
        p2_mid = s["evaluation"][payload]["S3b"]["phases"]["p2-vo12-be0"]["policies"]["P2"]
        assert p2_mid["item"] == be5[1] and _row(s, int(payload), "S3b", "p2-vo12-be0", "P2")["be_aifsn"] == 5
    assert s["p2_be_inheritance"] == [dict(payload=p, scenario="S3b", phase="p2-vo12-be0", composition="vo12_be0",
                                           item=be5[1], be_aifsn=5, previous_item=be5[0], composition_best=cs.M4,
                                           changed=True) for p in m.PAYLOADS]
    assert "M2+BE5 → M4+BE5 ↩ → M2+BE5" in md and "조성 최선 M4 — 바뀜" in md


def _copy(pipeline, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(pipeline["out"], root / "main")
    shutil.copy(pipeline["root"] / "crosscheck.json", root / "crosscheck.json")
    return root / "main", root / "crosscheck.json"


def _audit(pipeline, out, cross):
    return m.audit(pipeline["plan_path"], out, crosscheck_path=cross, report=out.parent / "audit.json")


def test_audit_catches_record_tampering(pipeline, tmp_path):
    out, cross = _copy(pipeline, tmp_path)
    tid = pipeline["plan"]["subsets"]["evaluation"][7]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["phases"][1]["worst_vo_p95_us"] += 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    code, value = _audit(pipeline, out, cross)
    kinds = {f["kind"] for f in value["findings"]}
    assert code == 1 and {"p95", "summary"} <= kinds


def test_audit_catches_rl_series_and_summary_and_csv_tampering(pipeline, tmp_path):
    out, cross = _copy(pipeline, tmp_path)
    rl = out / "rl_series" / f"{pipeline['plan']['subsets']['selection'][-1]}.json.gz"
    value = json.loads(gzip.decompress(rl.read_bytes()))
    value["fragments"]["success_us"][0] += 1
    rl.write_bytes(gzip.compress(cs.canonical(value), mtime=0))
    code, report = _audit(pipeline, out, cross)
    assert code == 1 and any(f["kind"] == "rl_series" for f in report["findings"])

    out, cross = _copy(pipeline, tmp_path / "b")
    summary = cs.read_json(out / "summary" / "summary.json")
    block = summary["evaluation"]["160"]["S3a"]["phases"]["p1-vo4-be12"]
    block["gate"]["gate_numeric_conditions_met"] = not block["gate"]["gate_numeric_conditions_met"]
    (out / "summary" / "summary.json").write_bytes(cs.canonical(summary))
    code, report = _audit(pipeline, out, cross)
    assert code == 1 and any(f["kind"] == "gate" for f in report["findings"])

    out, cross = _copy(pipeline, tmp_path / "c")
    csv_path = out / "summary" / "items.csv"
    import csv as _csv
    import io as _io
    rows = list(_csv.reader(_io.StringIO(csv_path.read_text(encoding="utf-8"))))
    col = rows[0].index("p95_mean_us")
    rows[1][col] = repr(float(rows[1][col]) + 1.0)
    buffer = _io.StringIO()
    _csv.writer(buffer, lineterminator="\n").writerows(rows)
    csv_path.write_text(buffer.getvalue(), encoding="utf-8")
    code, report = _audit(pipeline, out, cross)
    assert code == 1 and {"companion", "csv"} <= {f["kind"] for f in report["findings"]}


def test_summarize_refuses_tampered_selection_and_missing_crosscheck(pipeline, tmp_path):
    out, cross = _copy(pipeline, tmp_path)
    tid = pipeline["plan"]["subsets"]["selection-static"][-1]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["secondary"]["harness_worst_vo_p95_us"] *= 0.5
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="평가 계획이 지금 선택 기록"):
        m.summarize(pipeline["plan_path"], out, crosscheck_path=cross, summary_dir=tmp_path / "s")
    with pytest.raises(ValueError, match="고정한 기록과 다르다"):
        m.run_tasks(pipeline["plan_path"], out, workers=0, subset="evaluation", measure_fn=fake_measure)

    out, cross = _copy(pipeline, tmp_path / "b")
    bad = cs.read_json(cross)
    bad["missing"], bad["shared"] = bad["expected"][:1], bad["expected"][1:]
    cross.write_bytes(cs.canonical(bad))
    with pytest.raises(ValueError, match="crosscheck"):
        m.summarize(pipeline["plan_path"], out, crosscheck_path=cross, summary_dir=tmp_path / "s2")


def test_crosscheck_requires_every_task_and_equal_results(pipeline, tmp_path):
    cpy = tmp_path / "cpython"
    shutil.copytree(pipeline["cpy"], cpy)
    first = pipeline["plan"]["subsets"]["cpython-crosscheck"][0]
    (cpy / "tasks" / f"{first}.json").unlink()
    code, value = m.crosscheck(pipeline["plan_path"], pipeline["out"], cpy, tmp_path / "x.json")
    assert code == 1 and value["missing"] == [first]
    shutil.rmtree(cpy)
    shutil.copytree(pipeline["cpy"], cpy)
    tid = pipeline["plan"]["subsets"]["cpython-crosscheck"][1]
    path = cpy / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["phases"][0]["be_success_bytes"]["ap"] += 1
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    code, value = m.crosscheck(pipeline["plan_path"], pipeline["out"], cpy, tmp_path / "y.json")
    assert code == 1 and value["mismatched"] == [tid]


def test_compat_detects_old_record_mismatch_and_gate_blocks(pipeline, tmp_path):
    root = tmp_path / "old"
    shutil.copytree(pipeline["old"]["d32_selection"].parent, root)
    s1 = root / "s1"
    target = sorted(s1.glob("S3a__M4__1.json"))[0]
    row = json.loads(target.read_bytes())
    row["phase_kpi"]["p2-vo12-be12"]["worst_vo_p95_us"] += 0.5
    target.write_bytes(cs.canonical(row))
    out = tmp_path / "main"
    shutil.copytree(pipeline["out"], out)
    code, report = m.run_compat(pipeline["plan_path"], out, root / "d32_static.json", root / "d32", s1,
                                report=out / "compat.json")
    assert code == 1 and len(report["mismatched"]) == 1
    bad = next(c for c in report["comparisons"] if not c["equal"])
    assert {x["field"] for x in bad["mismatches"]} >= {"phase_p95.p2-vo12-be12"}
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        m.run_tasks(pipeline["plan_path"], out, workers=0, subset="selection", measure_fn=fake_measure)
    # BE 동일성 관문: M4+BE5 기록의 궤적 값이 M4와 다르면 FAIL
    out2 = tmp_path / "main2"
    shutil.copytree(pipeline["out"], out2)
    be5 = next(t for t in pipeline["plan"]["tasks"] if t["task_id"] in pipeline["plan"]["subsets"]["gate"]
               and t["kind"] == "static" and m.is_be5(t["item"]))
    path = out2 / "tasks" / f"{be5['task_id']}.json"
    rec = cs.read_json(path)
    rec["result"]["fingerprint"] = "f" * 64
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    old = pipeline["old"]
    code, report = m.run_compat(pipeline["plan_path"], out2, old["d32_static"], old["d32_selection"],
                                old["s1_selection"], report=out2 / "compat.json")
    assert code == 1 and report["mismatched"] == [be5["task_id"]]


def test_run_resume_skips_done_and_rejects_tampered_record(pipeline, tmp_path):
    out = tmp_path / "main"
    shutil.copytree(pipeline["out"], out)
    calls = []

    def counting(task, schedule):
        calls.append(task["task_id"])
        return fake_measure(task, schedule)

    result = m.run_tasks(pipeline["plan_path"], out, workers=0, subset="evaluation", measure_fn=counting)
    assert result["done"] == 100 and calls == []
    tid = pipeline["plan"]["subsets"]["evaluation"][0]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["binding"]["schedule"] = None if rec["binding"]["schedule"] else [cs.M4] * 3
    path.write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="binding"):
        m.run_tasks(pipeline["plan_path"], out, workers=0, subset="evaluation", measure_fn=counting)
    with pytest.raises(ValueError, match="--task-ids 또는 --subset"):
        m.parse_task_ids(None, pipeline["plan"], None)


def test_cpython_folder_resume_tolerates_sum_derived_float_difference(pipeline, tmp_path):
    """CPython 교차 확인 폴더의 선택 기록은 PyPy 본실행과 합 유래 실수 마지막 자리가 다를 수 있다 — 재개가 막히면 안 되고
    crosscheck는 그 차이를 상대 1e-12로 허용한다. 본실행 폴더에서는 같은 차이도 평가 계획 고정 위반이다."""
    cpy = tmp_path / "cpython"
    shutil.copytree(pipeline["cpy"], cpy)
    tid = pipeline["plan"]["subsets"]["cpython-crosscheck"][0]
    assert pipeline["plan"]["tasks"][int(tid[5:])]["stage"] == "selection"
    path = cpy / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["kpi"]["jain_vo_mean_latency"] = 0.9 * (1 + 1e-15)
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    out = pipeline["out"]
    result = m.run_tasks(pipeline["plan_path"], cpy, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure,
                         compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    assert result["done"] == 3
    code, value = m.crosscheck(pipeline["plan_path"], out, cpy, tmp_path / "x.json")
    assert code == 0 and value["comparisons"][0]["sum_derived_differences"] == ["result.kpi.jain_vo_mean_latency"]


def test_worker_process_path_runs_measure(tmp_path):
    """spawn 작업자 프로세스에서 `_worker` → `execute_task` → `measure`(정적 BE AIFSN 5 범위 지정 행동)."""
    from concurrent.futures import ProcessPoolExecutor

    task = dict(plan_task(kind="static", payload=160, composition="vo4_be12", item=m.M2 + "_be5", seed=2), **STATIC_G)
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info, binding = pool.submit(
            m._worker, (task, None, None, "p" * 64, m.source_hashes(), str(tmp_path), None)).result()
    assert binding is None and runtime["source_sha"] == m.source_hashes()
    assert result["params_check"]["final_edca_aifsn"] == {"VO": 2, "BE": 5}
    assert (tmp_path / rl_info["path"]).is_file()
    same, _, _ = m.measure(task)
    assert same == result


# ----------------------------------------------------------------------
# 6. 적대적 검증(2026-11-05) — 찾은 것을 고정한다
# ----------------------------------------------------------------------
def test_static_rebinding_does_not_leak_into_screen_or_followup():
    """정적 측정의 재바인딩은 사본 namespace에만 걸린다 — 같은 프로세스에서 cwds_followup을 함께 불러도 선별의
    `measure`·전역 이름은 그대로이고, 이 러너의 namespace는 바꾼 세 이름 말고는 선별 모듈과 같은 객체다."""
    g = m._MEASURE_STATIC.__globals__
    assert cs.measure.__globals__ is vars(cs) and g is not vars(cs)
    assert g is not cf._MEASURE_B.__globals__
    for name in m.REBOUND_NAMES:
        assert getattr(cs, name).__module__ == cs.__name__  # 선별 모듈의 원래 함수
        assert g[name].__module__ == m.__name__
    assert cf._MEASURE_B.__globals__["_policy_spec"] is cf.policy_spec_b
    assert all(g[k] is v for k, v in vars(cs).items() if k not in m.REBOUND_NAMES)


def _live_edca(env):
    out = {}
    for s in env.sim.stations:
        e = s.edca_params
        out[s.id] = dict(
            view={k: (dict(getattr(e, k)) if isinstance(getattr(e, k), dict) else getattr(e, k))
                  for k in ("aifsn", "cwmin", "cwmax", "txop_limit", "txop_limit_random", "msdu_lifetime_us")},
            edcaf={ac: (s.edcafs[ac].aifsn, s.edcafs[ac].cwmin, s.edcafs[ac].cwmax) for ac in s.edcafs},
            txop_random=dict(s._txop_limit_random))
    return out


def _without_be_aifsn(value):
    value = copy.deepcopy(value)
    if "aifsn" in value:
        value["aifsn"].pop("BE")
    return value


def test_be5_scoped_action_changes_only_be_aifsn():
    """BE AIFSN 5 범위 지정 행동은 VO·VI·BK AIFSN, CW, TXOP limit·무작위 범위, MSDU 수명으로 새지 않는다 — 측정 구간의
    모든 창(BSS 뷰·AP 뷰)과 끝 시점 모든 노드의 실제 뷰·EDCAF 사본을 X 대 X+BE5로 맞대 BE AIFSN만 다름을 본다."""
    from pedca_sim.harness import run_episode

    runs = {}
    for label in (cs.M4, cs.M4 + "_be5"):
        task = dict(plan_task(stage="selection", kind="transition", payload=160, scenario="S3b", item=label, seed=2),
                    **TRANS_G)
        scenario, _ = m.build_transition_scenario(task, trace=False)
        live = {}
        ep = run_episode(scenario, m.transition_policy_spec(task, [label] * 3, task["episode_us"] // 3), task["seed"],
                         inspect=lambda env, _p: live.update(_live_edca(env)))
        runs[label] = ([d["info"] for d in ep.decisions if d["decided"]], live)
    (w3, live3), (w5, live5) = runs[cs.M4], runs[cs.M4 + "_be5"]
    assert len(w3) == len(w5) == 5
    for a, b in zip(w3, w5):
        bss3, bss5 = a["bss_params"][0], b["bss_params"][0]
        assert bss5["aifsn"]["BE"] == 5 and bss3["aifsn"]["BE"] == 3
        assert _without_be_aifsn(bss3) == _without_be_aifsn(bss5)
        ap3, ap5 = ([e for e in w["sta_params"] if e["sta_id"] == m.AP_ID][0]["edca"] for w in (a, b))
        assert ap5["aifsn"]["BE"] == 5 and _without_be_aifsn(ap3) == _without_be_aifsn(ap5)
    assert set(live3) == set(live5)
    for sid in live3:
        x, y = copy.deepcopy(live3[sid]), copy.deepcopy(live5[sid])
        assert y["view"]["aifsn"]["BE"] == 5 and y["edcaf"]["BE"][0] == 5
        x["view"]["aifsn"].pop("BE"), y["view"]["aifsn"].pop("BE"), x["edcaf"].pop("BE"), y["edcaf"].pop("BE")
        assert x == y, sid
        assert y["txop_random"] == {"BE": (1500, 5000)}  # BE TXOP 무작위 범위(STA·AP)가 사본에서도 남는다


def _be5_transition_task():
    return dict(plan_task(stage="selection", kind="transition", payload=160, scenario="S3a", item=cs.M4 + "_be5",
                          seed=1), **TRANS_G)


def test_effective_check_catches_missing_ap_part(monkeypatch):
    """행동 표기 대조는 같은 `item_action`에서 기대값을 만든다 — 그래서 AP 몫이 빠진 행동은 실효 값(AP 뷰)에서 잡아야
    한다. AP 몫을 뺀 행동을 실제로 돌려 측정이 거부되는지 본다(BSS 몫만 빠진 경우도)."""
    real = m.item_action

    def no_ap(label, *, explicit_be=False):
        action = real(label, explicit_be=explicit_be)
        return {"bss": action["bss"]} if isinstance(action, dict) else action

    monkeypatch.setattr(m, "item_action", no_ap)
    task = _be5_transition_task()
    with pytest.raises(ValueError, match="AP EDCA AIFSN"):
        m.measure(task, [task["item"]] * 3)

    def no_bss_edca(label, *, explicit_be=False):
        action = real(label, explicit_be=explicit_be)
        if not isinstance(action, dict):
            return action
        from pedca_sim.agent.types import ParamAction
        return {"bss": {0: ParamAction(pedca=action["bss"][0].pedca)}, "sta": action["sta"]}

    monkeypatch.setattr(m, "item_action", no_bss_edca)
    with pytest.raises(ValueError, match="BSS EDCA AIFSN"):
        m.measure(task, [task["item"]] * 3)


def test_effective_check_catches_missing_be_reset_in_p2(monkeypatch):
    """P2 일정에 BE AIFSN 5가 섞였는데 BE AIFSN 3 구간의 행동이 BE를 명시하지 않으면(되돌림 누락) BSS·AP에 5가 남는다
    — 그 구간의 첫 창에서 측정이 거부돼야 한다."""
    real = m.item_action
    monkeypatch.setattr(m, "item_action", lambda label, *, explicit_be=False: real(label))
    task, schedule = SMOKE["trans-160-p2-mixed"]
    with pytest.raises(ValueError, match="BSS EDCA AIFSN"):
        m.measure(task, schedule)


def test_stage1_name_refuses_same_name_different_combo():
    """메뉴 v2와 1단계는 M4·M6만 같은 조합이다 — 이름만 같은 예전 기록(1단계 M1·M2·M8)을 대조하지 않는다."""
    assert m.stage1_name(cs.M4) == "M4" and m.stage1_name(cs.M6) == "M6"
    for item in (m.M1, m.M2, m.M8):
        with pytest.raises(ValueError, match="다른 조합"):
            m.stage1_name(item)


def test_compat_waits_for_be_identity_pair(pipeline, tmp_path):
    """BE 동일성 점검(M4+BE5)의 짝(M4) 기록이 아직 없으면 오류(FAIL)가 아니라 대기(INCOMPLETE, 종료 코드 3)."""
    out = tmp_path / "main"
    shutil.copytree(pipeline["out"], out)
    plan = pipeline["plan"]
    gate = [t for t in plan["tasks"] if t["task_id"] in plan["subsets"]["gate"]]
    be5 = next(t for t in gate if t["kind"] == "static" and m.is_be5(t["item"]) and t["payload"] == 160)
    base = m.be_identity_base_id(be5, plan)
    assert plan["tasks"][int(base[5:])]["item"] == cs.M4 and base in plan["subsets"]["gate"]
    (out / "tasks" / f"{base}.json").unlink()
    old = pipeline["old"]
    code, report = m.run_compat(pipeline["plan_path"], out, old["d32_static"], old["d32_selection"],
                                old["s1_selection"], report=out / "compat.json")
    assert (code, report["status"], report["errors"]) == (3, "INCOMPLETE", [])
    assert report["missing"] == [base] and report["waiting_for_pair"] == [be5["task_id"]]
    assert m.be_identity_base_id(plan["tasks"][0], plan) is None


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("item_set", ["menu_v2", "menu_v2_be"])
def test_selection_exact_ties_match_existing_pipelines(monkeypatch, item_set, seed):
    """정확한 동률(다른 항목끼리, BE AIFSN 3·5 짝끼리)에서 세 구현(이 러너, 1단계 `select`, 결정 32 `static_estimates`
    + `choose_p1star`)이 같은 항목을 고른다 — 항목 순서가 앞인 것(BE AIFSN 3 먼저). 7·14항목 둘 다."""
    from experiments import s3_spread, s3_stage1

    items = list(m.ITEM_SETS[item_set])
    rng = random.Random(500 + seed)
    static, transition = _random_values(rng, items, ties=True)
    # 다른 항목끼리의 동률: 모든 조성에서 M6·M4가 같은 최솟값, 두 시나리오에서 M8·M2가 같은 구간 값
    for c in m.COMPOSITIONS:
        static[c][cs.M6] = [1000.0, 1000.0, 1000.0]
        static[c][cs.M4] = [1000.0, 1000.0, 1000.0]
    for s in m.SCENARIOS:
        transition[s][m.M8] = [[1.0, 1.0, 1.0]] * 3
        transition[s][m.M2] = [[1.0, 1.0, 1.0]] * 3
    if item_set == "menu_v2_be":  # BE 없는 조성의 짝 동률: M4+BE5 = M4 = 최솟값
        static["vo12_be0"][cs.M4 + "_be5"] = list(static["vo12_be0"][cs.M4])
    new = m.select_payload(items, static, transition)
    assert new["p2_by_composition"] == {c: cs.M4 for c in m.COMPOSITIONS}  # M4가 M6보다 앞(메뉴 순서)
    assert new["p1star_by_scenario"] == {s: m.M2 for s in m.SCENARIOS}     # M2가 M8보다 앞
    names = {f"I{k}": label for k, label in enumerate(items)}
    monkeypatch.setattr(s3_stage1, "CANDIDATES", names)
    rows = {}
    for name, label in names.items():
        for s in m.SELECTION_SEEDS:
            for c, (vo, be) in m.COMPOSITIONS.items():
                rows[c, name, s] = dict(vo_msdu_bytes=160, phase_kpi={f"p1-vo{vo}-be{be}": dict(
                    worst_vo_p95_us=static[c][label][s - 1])})
            for sc in m.SCENARIOS:
                rows[sc, name, s] = dict(vo_msdu_bytes=160, phase_kpi={lab: dict(worst_vo_p95_us=v) for lab, v in
                                                                        zip(m.phase_labels(sc), transition[sc][label][s - 1])})
    old = s3_stage1.select(rows, "b" * 64)
    assert {c: names[v] for c, v in old["p2_by_composition"].items()} == new["p2_by_composition"]
    assert {s: names[v] for s, v in old["p1star_by_scenario"].items()} == new["p1star_by_scenario"]
    monkeypatch.setattr(s3_spread, "CANDIDATES", tuple(items))
    records = [dict(task=dict(composition=c, candidate=i, seed=s), completion_p95_us=static[c][i][s - 1],
                    epoch_p95_us=1.0) for c in m.COMPOSITIONS for i in items for s in m.SELECTION_SEEDS]
    reference = s3_spread.static_estimates(records)
    rows = {(sc, i, s): dict(phase_kpi={lab: dict(worst_vo_p95_us=v) for lab, v in
                                        zip(m.phase_labels(sc), transition[sc][i][s - 1])})
            for sc in m.SCENARIOS for i in items for s in m.SELECTION_SEEDS}
    spread = s3_spread.choose_p1star(rows, reference)
    for key in ("p2_by_composition", "p1star_by_scenario", "p1star_scores", "static_reference_mean_us"):
        assert spread[key] == new[key], key
    # P2 일정: 여기서는 vo12_be12 최선이 M4(BE AIFSN 3)라 이어받아도 BE AIFSN 3 — 일정은 기존과 같다. 14항목은 S3b 가운데
    # 구간에 동률·이어받기 표시가 서고, 7항목은 BE 짝이 없어 표시도 없다.
    legacy = {sc: [spread["p2_by_composition"][c] for c in m.PHASE_COMPOSITIONS[sc]] for sc in m.SCENARIOS}
    assert new["p2_schedule_by_scenario"] == legacy
    mid = item_set == "menu_v2_be"
    assert new["p2_be_inherited_by_scenario"] == {"S3a": [False] * 3, "S3b": [False, mid, False]}


def _rewrite_summary(out, mutate):
    """summary.json을 고치고 items.csv·summary.md·동반 SHA까지 일관되게 다시 쓴다(정교한 변조)."""
    path = out / "summary" / "summary.json"
    value = cs.read_json(path)
    value.pop("companion_sha256")
    mutate(value)
    m.write_summary_set(out / "summary", value)


def _row(value, payload, scen, phase, policy):
    return next(r for r in value["rows"] if (r["payload"], r["scenario"], r["phase"], r["policy"])
                == (payload, scen, phase, policy))


def _tamper_regret(v):
    v["evaluation"]["160"]["S3a"]["max_phase_regret_pct"]["P1star"]["mean"] += 5.0


def _tamper_ci(v):
    v["evaluation"]["160"]["S3a"]["phases"]["p1-vo4-be12"]["policies"]["P1star"]["p95_us"]["ci95_low"] -= 100.0
    _row(v, 160, "S3a", "p1-vo4-be12", "P1star")["p95"]["ci95_low"] -= 100.0


def _tamper_seed(v):
    v["evaluation"]["16000"]["S3b"]["phases"]["p2-vo12-be0"]["policies"]["P0"]["p95_seed_values"][2] += 1.0
    _row(v, 16000, "S3b", "p2-vo12-be0", "P0")["p95_values"][2] += 1.0


def _tamper_schedule(v):
    sched = v["evaluation"]["160"]["S3b"]["schedules"]
    sched["P2"] = [m.M8] * 3 if sched["P2"] != [m.M8] * 3 else [cs.M3] * 3


def _tamper_item(v):
    v["evaluation"]["16000"]["S3a"]["phases"]["p3-vo4-be12"]["policies"]["P1star"]["item_name"] = "M7"
    _row(v, 16000, "S3a", "p3-vo4-be12", "P1star")["item"] = "M7"


def _tamper_gate_means(v):
    v["evaluation"]["160"]["S3b"]["phases"]["p1-vo12-be12"]["gate"]["p2_p95_us"]["mean"] *= 0.9


def _tamper_transition(v):
    tr = v["evaluation"]["16000"]["S3a"]["transition_worst_vo_p95_us"]["P2"]
    tr[sorted(tr)[0]]["mean"] += 10.0


def _tamper_p2_inherited_flag(v):
    """결정 66 표시를 지운다(이어받은 구간을 이어받지 않은 것처럼)."""
    v["selection"]["160"]["p2_be_inherited_by_scenario"]["S3b"][1] = False


def _tamper_p2_legacy_schedule(v):
    """S3b P2 일정을 기존 동률 순서 일정(가운데 = 조성 최선 BE AIFSN 3)으로 되돌린다 — 선택 일정만."""
    sel = v["selection"]["16000"]
    sel["p2_schedule_by_scenario"]["S3b"][1] = sel["p2_by_composition"]["vo12_be0"]


def _tamper_p2_inheritance_rows(v):
    v["p2_be_inheritance"] = [r for r in v["p2_be_inheritance"] if r["payload"] != 160]


@pytest.mark.parametrize("mutate", [_tamper_regret, _tamper_ci, _tamper_seed, _tamper_schedule, _tamper_item,
                                    _tamper_gate_means, _tamper_transition, _tamper_p2_inherited_flag,
                                    _tamper_p2_legacy_schedule, _tamper_p2_inheritance_rows])
def test_audit_catches_consistent_summary_rewrite(pipeline, tmp_path, mutate):
    """summary.json의 보고 값(종합 지표 = 구간 최대 손해율, CI, seed 값, 일정·항목, 관문 평균, 전환 2창 집계)을 고치고
    CSV·MD·동반 SHA를 일관되게 다시 써도 audit가 원자료에서 다시 계산한 값과 달라 FAIL이어야 한다."""
    out, cross = _copy(pipeline, tmp_path)
    assert _audit(pipeline, out, cross)[0] == 0
    _rewrite_summary(out, mutate)
    code, report = _audit(pipeline, out, cross)
    assert code == 1 and not {f["kind"] for f in report["findings"]} & {"companion", "missing_value"}, report["findings"]


def test_pipeline_end_to_end_seven_item_set(tmp_path):
    """`plan --item-set menu_v2`(7항목)도 관문 10 → compat → 선택 210 → freeze → 평가 100 → 교차 확인 → summarize → audit가
    끝까지 돈다(BE 동일성 점검 0쌍, 교차 확인 첫 작업 = M1)."""
    plan = m.plan_value("0" * 40, m.source_hashes(), "menu_v2")
    plan_path = tmp_path / "plan.json"
    cs.immutable_json(plan_path, plan)
    assert plan["counts"]["total"] == 310 and plan["counts"]["gate"] == 10 and plan["counts"]["selection"] == 210
    out, cpy = tmp_path / "main", tmp_path / "cpython"
    run = functools.partial(m.run_tasks, plan_path, workers=0, measure_fn=fake_measure)
    assert run(out, subset="gate")["done"] == 10
    old = write_old_records(tmp_path / "old", plan, out)
    code, report = m.run_compat(plan_path, out, old["d32_static"], old["d32_selection"], old["s1_selection"])
    assert code == 0 and report["compared"] == 10, report["errors"]
    assert run(out, subset="selection")["done"] == 210
    ev = m.freeze(plan_path, out)
    assert set(ev["selection"]["160"]["p2_by_composition"].values()) <= set(m.ITEM_SETS["menu_v2"])
    assert run(out, subset="evaluation")["done"] == 100
    run(cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    assert plan["tasks"][int(plan["subsets"]["cpython-crosscheck"][0][5:])]["item"] == m.M1
    assert m.crosscheck(plan_path, out, cpy, tmp_path / "crosscheck.json")[0] == 0
    summary = m.summarize(plan_path, out, crosscheck_path=tmp_path / "crosscheck.json")
    assert summary["be_free_identity"] == dict(checked=0, all_equal=True, mismatches=[]) and len(summary["records"]) == 310
    code, audit = m.audit(plan_path, out, crosscheck_path=tmp_path / "crosscheck.json")
    assert code == 0, audit["findings"][:5]


# ----------------------------------------------------------------------
# 7. 결정 66 — P2의 BE 짝 정확한 동률 → 앞 구간 BE AIFSN 이어받기
# ----------------------------------------------------------------------
ITEMS14 = list(m.ITEM_SETS["menu_v2_be"])
BE5 = m.BE5_SUFFIX


def _distinct_static(items=ITEMS14):
    """모든 항목·조성의 정적 seed 값이 서로 다르다(항목 순서대로 커짐 → 조성 최선 = M1). BE 없는 조성(vo12_be0)은 실제와
    같이 BE AIFSN 3·5 짝을 비트 단위로 같게 둔다."""
    static = {c: {i: [20000.0 + 10 * k + j for j in range(3)] for k, i in enumerate(items)} for c in m.COMPOSITIONS}
    for i in items:
        if m.is_be5(i):
            static["vo12_be0"][i] = list(static["vo12_be0"][m.item_parts(i)[0]])
    return static


def _select(static, items=ITEMS14):
    transition = {s: {i: [[1.0, 1.0, 1.0]] * 3 for i in items} for s in m.SCENARIOS}
    return m.select_payload(items, static, transition)


def _legacy(sel, scen):
    """기존 파이프라인의 P2 일정 식(`s3_spread` 평가 일정·1단계 `ScheduledParamsPolicy` 일정) — 조성 최선을 구간마다."""
    return [sel["p2_by_composition"][c] for c in m.PHASE_COMPOSITIONS[scen]]


@pytest.mark.parametrize("be", [5, 3])
def test_p2_keeps_previous_be_aifsn_on_exact_be_pair_tie(be):
    """S3b: 첫 구간(vo12_be12) 최선 = M2(BE AIFSN be) → BE 없는 가운데 구간(짝 동률, 조성 최선 M1)은 P-EDCA 조합 M1에
    앞 구간 BE AIFSN을 잇는다(BE5 → M1+BE5, BE3 → M1). 기존 동률 순서와는 BE5에서만 갈라진다. 정적 기준은 그대로."""
    static = _distinct_static()
    first = m.item_label(m.M2, be)
    static["vo12_be12"][first] = [1000.0, 1000.0, 1000.0]
    sel = _select(static)
    assert sel["p2_by_composition"] == {"vo4_be12": m.M1, "vo12_be12": first, "vo12_be0": m.M1}
    assert sel["p2_schedule_by_scenario"]["S3b"] == [first, m.item_label(m.M1, be), first]
    assert sel["p2_be_pair_tied_by_scenario"]["S3b"] == [False, True, False]
    assert sel["p2_be_inherited_by_scenario"]["S3b"] == [False, True, False]
    assert _legacy(sel, "S3b") == [first, m.M1, first]
    assert (sel["p2_schedule_by_scenario"]["S3b"] != _legacy(sel, "S3b")) == (be == 5)
    mid = sel["p2_schedule_by_scenario"]["S3b"][1]
    assert sel["static_mean_us"]["vo12_be0"][mid] == sel["static_reference_mean_us"]["vo12_be0"]  # 동률이라 분모 그대로


def test_p2_no_inheritance_without_exact_tie():
    """BE 짝이 정확히 같지 않으면 더 나은 쪽이 지금처럼 이긴다 — 앞 구간 BE AIFSN과 무관."""
    # (가) 앞 구간 BE5, 가운데 구간에서 M1+BE5가 조금(seed 하나 +0.5 µs) 나쁘다 → M1(BE AIFSN 3)
    static = _distinct_static()
    static["vo12_be12"][m.M2 + BE5] = [1000.0] * 3
    v = static["vo12_be0"][m.M1]
    static["vo12_be0"][m.M1 + BE5] = v[:2] + [v[2] + 0.5]
    sel = _select(static)
    assert sel["p2_schedule_by_scenario"]["S3b"] == [m.M2 + BE5, m.M1, m.M2 + BE5] == _legacy(sel, "S3b")
    assert sel["p2_be_pair_tied_by_scenario"]["S3b"] == [False] * 3
    assert sel["p2_be_inherited_by_scenario"]["S3b"] == [False] * 3
    # (나) 앞 구간 BE3, 가운데 구간에서 M1+BE5가 더 낫다 → M1+BE5
    static = _distinct_static()
    static["vo12_be12"][m.M2] = [1000.0] * 3
    static["vo12_be0"][m.M1 + BE5] = [x - 1.0 for x in static["vo12_be0"][m.M1]]
    sel = _select(static)
    assert sel["p2_schedule_by_scenario"]["S3b"] == [m.M2, m.M1 + BE5, m.M2] == _legacy(sel, "S3b")
    assert sel["p2_be_inherited_by_scenario"]["S3b"] == [False] * 3


def test_p2_first_phase_uses_current_rule_and_inheritance_chains():
    """첫 구간에는 앞 구간이 없어 지금 규칙(동률 = 항목 순서, BE AIFSN 3 먼저) — 동률 표시만 서고 이어받기는 아니다.
    이어받기는 이어받은 값에서 다시 이어진다."""
    static = _distinct_static()
    static["vo12_be12"][m.M2] = [1000.0] * 3
    static["vo12_be12"][m.M2 + BE5] = [1000.0] * 3  # S3b 첫·끝 구간도 짝 동률
    sel = _select(static)
    assert sel["p2_by_composition"]["vo12_be12"] == m.M2
    assert sel["p2_schedule_by_scenario"]["S3b"] == [m.M2, m.M1, m.M2]
    assert sel["p2_be_pair_tied_by_scenario"]["S3b"] == [True, True, True]
    assert sel["p2_be_inherited_by_scenario"]["S3b"] == [False, True, True]
    # S3a: 첫 구간 vo4_be12 최선 = M3+BE5(짝 동률 아님) → vo12_be12 짝 동률이면 BE5를 잇는다 → 끝 구간은 다시 조성 최선
    static["vo4_be12"][cs.M3 + BE5] = [500.0] * 3
    sel = _select(static)
    assert sel["p2_schedule_by_scenario"]["S3a"] == [cs.M3 + BE5, m.M2 + BE5, cs.M3 + BE5]
    assert sel["p2_be_inherited_by_scenario"]["S3a"] == [False, True, False]
    assert _legacy(sel, "S3a") == [cs.M3 + BE5, m.M2, cs.M3 + BE5]


@pytest.mark.parametrize("seed", range(6))
def test_p2_s3a_unchanged_and_s3b_middle_inherits_on_realistic_ties(seed):
    """실제 모양(BE 짝 동률은 BE 없는 조성에만): S3a(BE 없는 구간 없음)는 일정·표시가 기존과 같다. S3b는 첫·끝 구간이
    기존과 같고 가운데 구간만 조성 최선의 P-EDCA 조합 + 첫 구간의 BE AIFSN — 첫 구간이 BE5일 때만 기존과 갈라진다."""
    rng = random.Random(900 + seed)
    static, transition = _random_values(rng, ITEMS14, ties=True)
    if seed % 2:  # 첫 구간(vo12_be12) 최선을 BE AIFSN 5 항목으로
        static["vo12_be12"][ITEMS14[7 + seed]] = [100.0] * 3
    sel = m.select_payload(ITEMS14, static, transition)
    assert sel["p2_schedule_by_scenario"]["S3a"] == _legacy(sel, "S3a")
    assert sel["p2_be_inherited_by_scenario"]["S3a"] == sel["p2_be_pair_tied_by_scenario"]["S3a"] == [False] * 3
    s3b, legacy = sel["p2_schedule_by_scenario"]["S3b"], _legacy(sel, "S3b")
    assert (s3b[0], s3b[2]) == (legacy[0], legacy[2]) and not m.is_be5(legacy[1])
    assert m.item_parts(s3b[1]) == (m.item_parts(legacy[1])[0], m.item_parts(s3b[0])[1])
    assert sel["p2_be_inherited_by_scenario"]["S3b"] == [False, True, False]
    assert (s3b != legacy) == m.is_be5(s3b[0])
    if seed % 2:
        assert m.is_be5(s3b[0]) and s3b != legacy


def _legacy_p2(monkeypatch, items, static, transition):
    """같은 입력에서 1단계 `select`·결정 32 `static_estimates`가 고른 조성 최선(항목 표기)."""
    from experiments import s3_spread, s3_stage1

    names = {f"I{k}": label for k, label in enumerate(items)}
    monkeypatch.setattr(s3_stage1, "CANDIDATES", names)
    rows = {}
    for name, label in names.items():
        for s in m.SELECTION_SEEDS:
            for c, (vo, be) in m.COMPOSITIONS.items():
                rows[c, name, s] = dict(vo_msdu_bytes=160, phase_kpi={f"p1-vo{vo}-be{be}": dict(
                    worst_vo_p95_us=static[c][label][s - 1])})
            for sc in m.SCENARIOS:
                rows[sc, name, s] = dict(vo_msdu_bytes=160, phase_kpi={lab: dict(worst_vo_p95_us=v) for lab, v in
                                                                        zip(m.phase_labels(sc), transition[sc][label][s - 1])})
    stage1 = {c: names[v] for c, v in s3_stage1.select(rows, "b" * 64)["p2_by_composition"].items()}
    monkeypatch.setattr(s3_spread, "CANDIDATES", tuple(items))
    records = [dict(task=dict(composition=c, candidate=i, seed=s), completion_p95_us=static[c][i][s - 1],
                    epoch_p95_us=1.0) for c in m.COMPOSITIONS for i in items for s in m.SELECTION_SEEDS]
    spread = s3_spread.static_estimates(records)["p2_by_composition"]
    return stage1, spread


@pytest.mark.parametrize("seed", range(4))
def test_seven_item_p2_schedule_equals_legacy_pipelines(monkeypatch, seed):
    """7항목 집합에는 BE 짝이 없어 결정 66이 걸리지 않는다 — P2 일정 = 1단계·결정 32가 고른 조성 최선을 구간마다 놓은 기존
    일정(다른 항목끼리 정확한 동률을 섞어도). 14항목 집합은 같은 기존 함수와 조성 최선은 같고 일정만 일부러 갈라진다."""
    items = list(m.ITEM_SETS["menu_v2"])
    rng = random.Random(1300 + seed)
    static, transition = _random_values(rng, items)
    for c in m.COMPOSITIONS:
        static[c][cs.M6] = list(static[c][cs.M4])
    new = m.select_payload(items, static, transition)
    stage1, spread = _legacy_p2(monkeypatch, items, static, transition)
    legacy = {sc: [stage1[c] for c in m.PHASE_COMPOSITIONS[sc]] for sc in m.SCENARIOS}
    assert stage1 == spread == new["p2_by_composition"]
    assert new["p2_schedule_by_scenario"] == legacy
    assert new["p2_be_pair_tied_by_scenario"] == new["p2_be_inherited_by_scenario"] == {s: [False] * 3 for s in m.SCENARIOS}
    # 14항목: 첫 구간을 BE5로 두면 조성 최선은 기존 함수와 같고 S3b 일정만 가운데에서 갈라진다
    static14, transition14 = _random_values(random.Random(1400 + seed), ITEMS14, ties=True)
    static14["vo12_be12"][ITEMS14[7 + seed]] = [100.0] * 3
    new14 = m.select_payload(ITEMS14, static14, transition14)
    stage1, spread = _legacy_p2(monkeypatch, ITEMS14, static14, transition14)
    assert stage1 == spread == new14["p2_by_composition"]
    legacy14 = [stage1[c] for c in m.PHASE_COMPOSITIONS["S3b"]]
    assert new14["p2_schedule_by_scenario"]["S3b"] == [legacy14[0], legacy14[1] + BE5, legacy14[2]]


@pytest.mark.parametrize("seed", range(6))
def test_audit_p2_recomputation_matches_selection(seed):
    """감사가 따로 쓴 결정 66 재계산(`_a_p2_phases`, 감사의 sum/3 평균)이 선택 함수와 같은 일정·표시를 낸다 —
    BE5 → 동률 → BE5, 첫 구간 짝 동률, 7항목(짝 없음) 포함."""
    for item_set in m.ITEM_SETS:
        items = list(m.ITEM_SETS[item_set])
        static, transition = _random_values(random.Random(1700 + seed), items, ties=True)
        half = len(items) // 2
        if item_set.endswith("_be"):
            static["vo12_be12"][items[half + seed]] = [100.0] * 3   # 첫 구간 BE5
            if seed % 2:
                static["vo12_be12"][items[seed]] = [100.0] * 3      # 같은 조합의 BE3도 → 첫 구간 짝 동률
        sel = m.select_payload(items, static, transition)
        means = {c: {i: sum(static[c][i]) / 3 for i in items} for c in m.COMPOSITIONS}
        got = m._a_p2_phases(m.design(item_set), means, sel["p2_by_composition"])
        for sc in m.SCENARIOS:
            assert [x[0] for x in got[sc]] == sel["p2_schedule_by_scenario"][sc]
            assert [x[1] for x in got[sc]] == sel["p2_be_pair_tied_by_scenario"][sc]
            assert [x[2] for x in got[sc]] == sel["p2_be_inherited_by_scenario"][sc]
        if item_set.endswith("_be"):
            assert sel["p2_be_inherited_by_scenario"]["S3b"][1]
            assert m.is_be5(sel["p2_schedule_by_scenario"]["S3b"][1]) == (seed % 2 == 0)


def test_inherited_p2_schedule_sets_be_aifsn_explicitly_at_every_boundary():
    """이어받기로 BE AIFSN이 구간 사이에 안 바뀌어도(5 → 5 → 5) 세 적용 모두 BSS·AP에 BE AIFSN을 명시한 범위 지정 행동이다
    (짧은 실제 실행은 SMOKE `trans-160-p2-inherited`)."""
    acts = m.schedule_actions([m.M2 + BE5, cs.M4 + BE5, m.M2 + BE5])
    assert [a["bss"][0].edca for a in acts] == [{"aifsn": {"BE": 5}}] * 3
    assert [a["sta"][m.AP_ID].edca for a in acts] == [{"aifsn": {"BE": 5}}] * 3
    assert [a["bss"][0].pedca for a in acts] == [m.item_action(x).get("bss")[0].pedca
                                                 for x in (m.M2 + BE5, cs.M4 + BE5, m.M2 + BE5)]
    spec = m.transition_policy_spec(dict(policy="P2", name="P2"), [m.M2 + BE5, cs.M4 + BE5, m.M2 + BE5], 100_000)
    assert spec.make.func is m.ScheduledActionPolicy


def test_audit_and_eval_plan_check_catch_legacy_tie_order_schedule(pipeline, tmp_path):
    """평가 계획을 기존 동률 순서 일정(S3b 가운데 = M4, BE AIFSN 3)으로 일관되게 다시 써도(선택 일정·표시·bindings 모두)
    `load_eval_plan`(→ run·summarize)이 거부하고 audit는 선택·일정 불일치로 FAIL이다."""
    out, cross = _copy(pipeline, tmp_path)
    path = out / "eval_plan.json"
    ev = cs.read_json(path)
    for sel in ev["selection"].values():
        sel["p2_schedule_by_scenario"] = {sc: _legacy(sel, sc) for sc in m.SCENARIOS}
        sel["p2_be_inherited_by_scenario"] = {sc: [False] * 3 for sc in m.SCENARIOS}
    ev["bindings"] = m.bindings_from_selection(pipeline["plan"], ev["selection"])
    assert ev["bindings"] != pipeline["eval_plan"]["bindings"]  # 합성 자료에서 실제로 갈라진다
    cs.atomic_json(path, ev)
    with pytest.raises(ValueError, match="결정 66"):
        m.load_eval_plan(path, pipeline["plan"])
    code, report = _audit(pipeline, out, cross)
    kinds = {f["kind"] for f in report["findings"]}
    assert code == 1 and {"selection", "binding"} <= kinds, report["findings"][:5]


# ----------------------------------------------------------------------
# 표준 타이밍 재실행 — 교차 확인 생략 기록(결정 129 D4 (나), `rerun_chain.py skip-crosscheck`)
# ----------------------------------------------------------------------
REASON_SKIP = "결정 129 D4 (나) — 바뀐 경로의 CPython 대조는 대표 실행으로 한 번만 했다"


def _skip_record(tmp_path, plan_path, representative, name="skip.json"):
    from experiments import rerun_chain as rc
    path = tmp_path / name
    cs.atomic_json(path, rc.make_crosscheck_skip(plan_path, reason=REASON_SKIP, representative=[representative]))
    return path


def _other_plan(tmp_path, plan_path):
    """같은 모양의 다른 계획(git_commit만 다름) — 그 계획의 생략 기록은 이 계획에서 거부돼야 한다."""
    other = tmp_path / "other_plan.json"
    other.write_bytes(cs.canonical(dict(cs.read_json(plan_path), git_commit="1" * 40)))
    return other


def test_crosscheck_skip_record_is_summarized_and_audited(pipeline, tmp_path):
    out, cross = _copy(pipeline, tmp_path)
    skip = _skip_record(tmp_path, pipeline["plan_path"], cross)
    s = m.summarize(pipeline["plan_path"], out, crosscheck_path=skip)
    assert s["provenance"]["crosscheck"]["status"] == "SKIPPED" and s["provenance"]["crosscheck"]["reason"] == REASON_SKIP
    code, audit = _audit(pipeline, out, skip)
    assert code == 0, audit["findings"][:5]
    bad = _skip_record(tmp_path, _other_plan(tmp_path, pipeline["plan_path"]), cross, "bad.json")
    with pytest.raises(ValueError, match="이 계획"):
        m.summarize(pipeline["plan_path"], out, crosscheck_path=bad)
    code, audit = _audit(pipeline, out, bad)
    assert code == 1 and any(f["kind"] == "crosscheck" for f in audit["findings"])
