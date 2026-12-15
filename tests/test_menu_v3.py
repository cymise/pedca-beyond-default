"""메뉴 v3 — 표준 타이밍 재선별(재실행 4-4)이 낸 RL 행동 메뉴와 그것을 따르는 러너들(결정 135 ①②, 2026-11-23).

1. 메뉴 상수 — `MENU_V3`(K = 6, M1 = M8 + CWds 2, M2·M5 빈자리)·`MENU_V3_BE`(K = 12)·`MENU_V3_BE_OFF`(K = 13), `MENUS` 이름, 새 작업의
   기본(`NEW_WORK_MENU`), 메뉴 v2 셋은 그대로(13 µs 재현).
2. 러너 상수가 메뉴 상수와 같다 — S3 상한(`s3_menu_v2` 항목 집합 `menu_v3_be`, 끔 판 바탕), 3GPP 상한·2 BSS 정적(바탕 `menu_v3_be`),
   CWds 후속(결정 49 규칙을 4-4 `rule45`에 글자 그대로 적용한 비교쌍 셋 — 해석), BE AIFSN 5(메뉴 v3 6항목), 묶음 완료.
   새 계획의 기본은 메뉴 v3이고 메뉴 v2 계획(결정 135 전)은 그대로 읽힌다.
3. RL 평가 — K15 상한 계획의 바탕이 메뉴를 정하고, 체크포인트·학습 설정의 메뉴가 다르면 거부한다. 일정 정책이 메뉴 v3 표기를 낸다.
4. 규칙 기준선(결정 135 ②) — 모양은 지키고 항목을 기록에서 다시 읽는다: 결정 106 모양, VO12 두 조성이 다르면 VO12·BE12 항목(결정 111과
   같은 읽기), 고정 항목 하나도 돌리고 표시, 한 조성에 항목이 둘이면 거부(결정 135가 다루지 않는 경우). 계획 모양 점검이 그 읽기를 다시 한다.
5. 학습 스크립트의 `--scenario s3train` 기본 메뉴 = `v3-be-off`, 관측 상수 원천·증명 실행의 메뉴 선택.

재실행 4-4의 결과(`experiments/results/std16/4-4_cwds_screen_20261123/main/summary45/summary.json` — git 밖)는 아래 표로 옮겨 적었다.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import pytest

from experiments import cwds_be5 as cb
from experiments import cwds_followup as cf
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import group_completion as gc
from experiments import menu_rl_constants as mc
from experiments import obss_static as ob
from experiments import rl_rule_capture as rr
from experiments import s3_menu_v2 as m
from experiments import s3_menu_v2_off as off
from experiments import s3_tr38838 as st
from pedca_sim.agent.menu import (
    BE_AIFSN_AGILE,
    MENU_V2,
    MENU_V2_BE,
    MENU_V2_BE_OFF,
    MENU_V3,
    MENU_V3_BE,
    MENU_V3_BE_OFF,
    MENUS,
    NEW_WORK_MENU,
    ActionMenu,
    menu_by_name,
    menu_name_of,
)

REPO = Path(__file__).resolve().parents[1]

#: 재실행 4-4 `summary45.menu_v2`(선별 러너의 키 이름 — 내용은 표준 타이밍 재선별의 메뉴).
SCREEN_44_MENU = {"M1": "a2_cw7-7_ds2_p4_q1", "M2": None, "M3": "a2_cw1-3_ds0_p4_q1", "M4": "a2_cw7-7_ds0_p1_q2",
                  "M5": None, "M6": "a2_cw3-7_ds0_p4_q1", "M7": "a2_cw1-3_ds0_p4_q2", "M8": "a2_cw7-7_ds0_p4_q1"}
#: 재실행 4-4 `rule45`: M1이 최종 메뉴 최선인 조건 → 그 조건의 기준 최선(`baseline`).
RULE45_M1_BEST = {"16000B-vo12_be12-spread": "a2_cw7-7_ds0_p1_q2", "16000B-vo12_be0-spread": "a2_cw7-7_ds0_p1_q2",
                  "160B-vo12_be0-native": "a2_cw1-3_ds0_p4_q2"}
M1 = "a2_cw7-7_ds2_p4_q1"
M6_BE5 = "a2_cw3-7_ds0_p4_q1_be5"
M1_BE5 = "a2_cw7-7_ds2_p4_q1_be5"
M4 = "a2_cw7-7_ds0_p1_q2"
OFF = "nopedca_be3"


# ======================================================================
# 1. 메뉴 상수
# ======================================================================
def test_menu_v3_is_the_standard_timing_screen_result_with_slot_names():
    assert len(MENU_V3) == 6 and len(MENU_V3_BE) == 12 and len(MENU_V3_BE_OFF) == 13
    assert MENU_V3.names == ("M1", "M3", "M4", "M6", "M7", "M8")
    assert {n: lab for n, lab in zip(MENU_V3.names, MENU_V3.labels)} == {k: v for k, v in SCREEN_44_MENU.items() if v}
    assert "M2" not in MENU_V3.names and "M5" not in MENU_V3.names
    assert [MENU_V3.index_of(n) for n in ("M1", "M3", "M8")] == [0, 1, 5]   # 인덱스 ≠ 자리 번호 − 1
    assert MENU_V3.default_name == "M4" and MENU_V3.strict and not MENU_V3.sets_be_aifsn
    assert all(MENU_V3.item_action(i).validate(strict=True) == [] for i in range(len(MENU_V3)))
    # 같은 이름 M1이 메뉴 v2와 다른 조합 — 이름이 아니라 메뉴 dict로 구별한다.
    assert MENU_V3["M1"].pedca["cwds"] == 2 and MENU_V3.label_of(0) != MENU_V2.label_of(0)
    assert MENU_V3.labels[1:] == tuple(lab for lab in MENU_V2.labels if lab not in ("a2_cw7-7_ds2_p1_q2", "a2_cw3-7_ds2_p4_q1"))
    # BE 판 · 끔 판 — 메뉴 v2와 같은 규칙.
    assert MENU_V3_BE.labels == MENU_V3.labels + tuple(f"{x}_be{BE_AIFSN_AGILE}" for x in MENU_V3.labels)
    assert MENU_V3_BE.names[6:] == tuple(f"{n}-be5" for n in MENU_V3.names) and MENU_V3_BE.sets_be_aifsn
    assert MENU_V3_BE_OFF.labels == MENU_V3_BE.labels + (OFF,) and MENU_V3_BE_OFF.has_off
    assert MENU_V3_BE_OFF.off_indices == (12,) and MENU_V3_BE_OFF.default_name == "M4"
    assert MENU_V3_BE_OFF["OFF"] == MENU_V2_BE_OFF["OFF"]                      # 끔 행동은 두 메뉴에서 같다
    for label in MENU_V3_BE.labels:                                             # 겹치는 항목은 같은 행동
        if label in MENU_V2_BE.labels:
            assert MENU_V3_BE_OFF[MENU_V3_BE_OFF.index_of(label)] == MENU_V2_BE_OFF[MENU_V2_BE_OFF.index_of(label)]
    # 직렬화 왕복과 구별
    again = ActionMenu.from_dict(json.loads(json.dumps(MENU_V3_BE_OFF.to_dict())))
    assert again == MENU_V3_BE_OFF and again != MENU_V2_BE_OFF
    assert {k: menu_by_name(k) for k in ("v3", "v3-be", "v3-be-off")} == {
        "v3": MENU_V3, "v3-be": MENU_V3_BE, "v3-be-off": MENU_V3_BE_OFF}
    assert MENUS["v2-be-off"] is MENU_V2_BE_OFF and len(MENUS["v2-be-off"]) == 15   # 13 µs 재현은 그대로
    assert NEW_WORK_MENU == "v3-be-off"
    assert [menu_name_of(MENUS[k]) for k in MENUS] == list(MENUS)
    assert menu_name_of(ActionMenu([("A", M4)])) is None


# ======================================================================
# 2. 러너 상수 = 메뉴 상수, 새 계획의 기본 = 메뉴 v3
# ======================================================================
def test_runner_item_sets_match_the_agent_menu():
    assert list(m.MENU_V3.values()) == list(MENU_V3.labels) and m.M1_V3 == M1 == cf.M1_V3
    assert m.DEFAULT_ITEM_SET == "menu_v3_be" and list(m.ITEM_SETS["menu_v3_be"]) == list(MENU_V3_BE.labels)
    assert list(m.ITEM_SETS["menu_v3"]) == list(MENU_V3.labels)
    assert off.items15("menu_v3_be") == list(MENU_V3_BE_OFF.labels) and off.items15() == list(MENU_V2_BE_OFF.labels)
    assert list(st.items_of("menu_v3_be")) == list(MENU_V3_BE_OFF.labels) == list(ob.items_of("menu_v3_be"))
    assert cb.with_gaps(cb.MENU_V3) == SCREEN_44_MENU and cb.with_gaps(cb.MENU_V2) == cb.MENU_V2_WITH_GAP
    assert {m.item_name(x) for x in MENU_V3_BE.labels} == {n.replace("-be5", "+BE5") for n in MENU_V3_BE.names}
    assert m.item_name("a2_cw7-7_ds2_p1_q2") == "M1" and m.item_name("a2_cw3-7_ds2_p4_q1_be5") == "M2+BE5"  # 메뉴 v2 이름 그대로


def test_s3_upper_bound_plans_default_to_v3_and_legacy_plans_still_load(tmp_path):
    d3, d2 = m.design(), m.design("menu_v2_be")
    assert d3["item_set"] == "menu_v3_be" and d3["menu_v3"] == m.MENU_V3 and "menu_v2" not in d3 and "menu_source" in d3
    assert d2["menu_v2"] == m.MENU_V2 and "menu_v3" not in d2
    tasks = m.enumerate_tasks()
    assert len(tasks) == 12 * 3 * 2 * 3 + 12 * 2 * 2 * 3 + 100 == 460
    cross = [t for t in tasks if t["task_id"] in m.subsets(tasks, "menu_v3_be")["cpython-crosscheck"]]
    assert cross[0]["item"] == M1_BE5
    for item_set in ("menu_v3_be", "menu_v2_be"):
        path = tmp_path / f"{item_set}.json"
        cs.immutable_json(path, m.plan_value("0" * 40, {"x": "0" * 64}, item_set))
        assert m.load_plan(path)["design"]["item_set"] == item_set
    # 끔 판(K = 13): 바탕이 메뉴 v3이면 설계에 바탕이 실리고 요약 글의 K 표기가 12·13
    dk = off.design("decision72", "menu_v3_be")
    assert dk["base_item_set"] == "menu_v3_be" and dk["items"] == list(MENU_V3_BE_OFF.labels)
    assert "on the 13 items (12 + OFF last)" in dk["selection"] and "base_item_set" not in off.design("decision72")
    assert off._menu_k_text("K = 15 대 K = 14, K15·K14, 15항목, 메뉴 v2", dk) == "K = 13 대 K = 12, K13·K12, 13항목, 메뉴 v3"
    assert off._menu_k_text("K = 15", off.design("decision72")) == "K = 15"
    assert off.plan_base({"s3": {"item_set": "menu_v3_be"}}) == "menu_v3_be"
    with pytest.raises(ValueError):
        off.plan_base({"s3": {"item_set": "menu_v2"}})                     # BE 판이 아닌 바탕은 받지 않는다


def test_tr38838_and_two_bss_plans_follow_the_base_item_set():
    d = st.design(base="menu_v3_be")
    assert d["base_item_set"] == "menu_v3_be" and len(d["items"]) == 13 and "base_item_set" not in st.design()
    tasks = st.enumerate_tasks(None, base="menu_v3_be")
    sub = st.subsets(tasks, "menu_v3_be")
    assert len(sub["selection-static"]) == 13 * 3 * 3 and len(sub["selection-transition"]) == 13 * 2 * 3
    assert {t["item"] for t in tasks if t["task_id"] in sub["cpython-crosscheck"]} == {M1_BE5, OFF}
    assert st.plan_base({"design": d}) == "menu_v3_be" and st.plan_base({"design": st.design()}) == off.BASE_ITEM_SET
    od = ob.design(base="menu_v3_be")
    assert od["base_item_set"] == "menu_v3_be" and len(od["items"]) == 13
    otasks = ob.enumerate_tasks(base="menu_v3_be")
    osub = ob.subsets(otasks, "menu_v3_be")
    assert len(osub["main"]) == 4 * 13 * 3 and {t["item"] for t in otasks if t["task_id"] in osub["cpython-crosscheck"]} == {
        OFF, M1_BE5}
    assert ob.DEFAULT_BASE == "menu_v3_be"
    # 3GPP 상한은 자기 기본이 없다 — `--k15`(K15 상한 계획)의 바탕을 따른다.
    assert st.plan_value("a" * 40, {}, None)["design"] == st.design()


def test_followup_pairs_apply_decision49_rule_to_the_standard_timing_screen():
    """결정 49 규칙(해석): M1이 최종 메뉴 최선인 조건 셋 모두에서 M1 − 그 조건의 기준 최선. M2 쌍은 없다. QSRC 3은 그대로."""
    assert cf.DEFAULT_MENU == "v3"
    assert {p["condition"]: p["reference"] for p in cf.PAIRS_V3} == RULE45_M1_BEST
    assert all(p["item"] == M1 for p in cf.PAIRS_V3) and [p["pair"] for p in cf.PAIRS_V3] == ["C1", "C2", "C3"]
    assert cf.TRADEOFF_V3["items"] == [cs.M4, M1, cs.QSRC3] and cf.TRADEOFF_V3["condition"] == "16000B-vo12_be12-spread"
    assert all(s["item"] == M1 for s in cf.REPLAY_SPECS_V3) and cf.RECOMP_CONDITIONS == (
        "16000B-vo12_be12-burst", "160B-vo4_be12-native")
    tasks = cf.enumerate_tasks()
    sub = cf.subsets(tasks)
    assert len(sub["part-c"]) == 3 * 2 * 5 + 5 and len(sub["gate"]) == 8 and len(sub["part-b"]) == 54
    d = cf.design()
    assert d["menu"] == "v3" and d["pairs"] == list(cf.PAIRS_V3) and "pair_rule" in d and "menu" not in cf.design("v2")
    assert cf.plan_menu({"design": d}) == "v3" and cf.plan_menu({"design": cf.design("v2")}) == "v2"
    assert cf.name_of(M1) == "M1" == cf.name_of("a2_cw7-7_ds2_p1_q2")
    # 묶음 완료(결정 59)는 16000 B 쌍만 — 메뉴 v3은 C1·C2와 QSRC 3 쌍
    pairs, cond, items, tpairs = gc.pair_sets("v3")
    assert [p["pair"] for p in pairs] == ["C1", "C2"] and cond == "16000B-vo12_be12-spread" and len(tpairs) == 2
    assert gc.design("v3")["menu"] == "v3" and "menu" not in gc.design()


def test_be5_runner_uses_the_v3_menu_and_checks_the_screen_summary():
    assert cb.DEFAULT_MENU == "v3" and cb.items_of("v3") == list(MENU_V3.labels)
    tasks = cb.enumerate_tasks()
    assert len(tasks) == 2 + 6 * 9 * 3 and len(cb.labels14("v3")) == 12
    d = cb.design()
    assert d["menu_v3"] == cb.MENU_V3 and d["menu"] == "v3" and "menu_v2" not in d and d["items"] == list(MENU_V3.labels)
    s45 = {"menu_v2": dict(SCREEN_44_MENU), "rule45": {"final_menu": list(MENU_V3.labels), "final_menu_best": {
        c: {"item": M4} for c in cb.CONDITIONS}}}
    cb._check_menu_v2(s45, "v3")
    with pytest.raises(ValueError, match="메뉴 v2"):
        cb._check_menu_v2(s45, "v2")                                         # 13 µs 계획은 새 선별 요약과 섞이지 않는다
    assert cb.name_of(M1 + "_be5") == "M1+BE5"


# ======================================================================
# 3. RL 평가 — 메뉴는 K15 상한 계획이 정하고, 다르면 거부
# ======================================================================
def _k15_dir(tmp_path, base):
    d = tmp_path / f"k15-{base}"
    cs.immutable_json(d / "plan.json", {"s3": {"item_set": base}})
    return d


def test_eval_menu_comes_from_the_k15_plan(tmp_path):
    assert ev.k15_menu_name(_k15_dir(tmp_path, "menu_v3_be")) == "v3-be-off"
    assert ev.k15_menu_name(_k15_dir(tmp_path, "menu_v2_be")) == "v2-be-off"
    assert ev.menu_fields("v2-be-off") == {}                                  # 옛 계획과 같은 바이트
    fields = ev.menu_fields("v3-be-off")
    assert fields["menu_name"] == "v3-be-off" and ActionMenu.from_dict(fields["menu"]) == MENU_V3_BE_OFF
    assert ev.plan_menu_name({}) == "v2-be-off" and ev.plan_menu(fields) == MENU_V3_BE_OFF
    with pytest.raises(ValueError, match="메뉴 dict"):
        ev.plan_menu_name(dict(fields, menu=MENU_V2_BE_OFF.to_dict()))
    with pytest.raises(ValueError):
        ev.plan_menu_name({"menu_name": "v3-be"})                            # 끔 없는 메뉴는 평가 메뉴가 아니다


def test_policy_entry_records_v3_and_refuses_a_mismatched_menu(tmp_path):
    import test_eval_menu_rl_s3 as bt

    cp = bt._tabq_checkpoint(tmp_path / "v3", menu=MENU_V3_BE_OFF, menu_name="v3-be-off")
    entry, snap = ev.policy_entry(cp, menu_name="v3-be-off")
    assert entry["menu_name"] == "v3-be-off" and ActionMenu.from_dict(snap["menu"]) == MENU_V3_BE_OFF
    entry2, _ = ev.policy_entry(cp)                                         # 메뉴를 주지 않으면 학습 설정의 메뉴
    assert entry2 == entry
    with pytest.raises(ValueError, match="평가 메뉴"):
        ev.policy_entry(cp, menu_name="v2-be-off")                           # K13 체크포인트로 K15 상한 평가 거부
    legacy = bt._tabq_checkpoint(tmp_path / "v2")
    assert "menu_name" not in ev.policy_entry(legacy)[0]                     # 13 µs 항목은 옛 모양 그대로
    with pytest.raises(ValueError, match="평가 메뉴"):
        ev.policy_entry(legacy, menu_name="v3-be-off")
    wrong = bt._tabq_checkpoint(tmp_path / "wrong", menu=MENU_V2_BE_OFF, menu_name="v3-be-off")
    with pytest.raises(ValueError, match="K = 13"):
        ev.policy_entry(wrong)                                               # 설정 이름과 체크포인트 메뉴가 다르다
    with pytest.raises(ValueError, match="정책 메뉴"):
        ev.plan_value([dict(entry, name="TabQ-s1")], {}, k15_dir=_k15_dir(tmp_path, "menu_v2_be"), k14_dir=tmp_path,
                      git_commit=None, sources={})


def test_schedule_policy_issues_v3_items():
    class Obs:
        time_us = 0

    pol = ev.MenuSchedulePolicy((M1_BE5, OFF, M1_BE5), 6_000_000, menu_name="v3-be-off")
    assert pol.select(Obs()) == MENU_V3_BE_OFF["M1-be5"] and pol.last_rationale == "M1-be5 schedule"
    with pytest.raises(ValueError):
        ev.MenuSchedulePolicy((M1_BE5,), 6_000_000)                         # 13 µs 메뉴에는 없는 표기


# ======================================================================
# 4. 규칙 기준선(결정 135 ②)
# ======================================================================
def _schedules(by_variant):
    """{판: {시나리오: 일정 또는 [seed마다 일정]}} → lagged_references 모양."""
    records = {}
    for variant, by_sc in by_variant.items():
        for sc, sched in by_sc.items():
            for k, seed in enumerate(ev.EVAL_SEEDS):
                s = sched[k] if isinstance(sched[0], list) else sched
                records[f"{variant}|{sc}|{seed}"] = dict(path=f"k15/{variant}-{sc}-{seed}.json", task_id=f"off-{k}",
                                                        source=["off", f"off-{k}"], result_sha=f"{k:064d}",
                                                        schedule=list(s), window_us=1_000_000)
    return dict(records=records, applicable={})


SHAPE106 = {"S3a": [M6_BE5, OFF, M6_BE5], "S3b": [OFF, OFF, OFF]}
VO12_DIFFER = {"S3a": [M6_BE5, M1_BE5, M6_BE5], "S3b": [M1_BE5, OFF, M1_BE5]}
FIXED = {"S3a": [M1_BE5] * 3, "S3b": [M1_BE5] * 3}


@pytest.mark.parametrize("schedules,want", [
    (SHAPE106, (M6_BE5, OFF, False, False, "MenuRulePolicy")),
    (VO12_DIFFER, (M6_BE5, M1_BE5, False, True, "RuleItemsPolicy")),
    (FIXED, (M1_BE5, M1_BE5, True, False, "RuleItemsPolicy")),
], ids=["decision106-shape", "vo12-differ", "fixed-item"])
def test_rule_items_are_reread_from_the_k13_records(monkeypatch, tmp_path, schedules, want):
    monkeypatch.setattr(ev, "k15_menu_name", lambda k15_dir: "v3-be-off")
    monkeypatch.setattr(ev, "lagged_references", lambda k15, k14: _schedules({v: schedules for v in ev.RULE_VARIANTS}))
    refs = ev.rule_references(tmp_path, tmp_path)
    on, high, fixed, differ, cls = want
    for v in ev.RULE_VARIANTS:
        assert (refs["items"][v], refs["high_items"][v], refs["fixed_item"][v]) == (on, high, fixed)
        assert (refs["vo12_items"][v]["vo12_be12"] != refs["vo12_items"][v]["vo12_be0"]) == differ
    gate = dict(path="g", task_id="t", source=["s3", "t"], result_sha="0" * 64, schedule=list(schedules["S3a"]),
                window_us=1_000_000)
    plan = ev.rule_plan_value({"P0": dict(gate, schedule=None), "P2beguard": gate}, refs, k15_dir=tmp_path,
                              k14_dir=tmp_path, git_commit=None, sources={})
    assert plan["menu_name"] == "v3-be-off" and plan["rule_high_items"] == refs["high_items"]
    assert plan["rule_fixed_item"] == refs["fixed_item"] and "135" in plan["design"]["decisions"]
    rule_tasks = [t for t in plan["tasks"] if t["group"] == ev.RULE_SUBSET]
    assert len(rule_tasks) == 20 and all(t["rule"] == ev.rule_spec_of(plan, t["variant"]) for t in rule_tasks)
    assert all(t["rule"]["off_label"] == high for t in rule_tasks)
    spec = ev.policy_spec(rule_tasks[0], plan, tmp_path)
    pol = spec.make()
    assert type(pol).__name__ == cls and pol.menu == MENU_V3_BE_OFF
    assert ("규칙 = 고정 항목" in ev.rule_plan_text(plan)) == fixed
    # 요약의 계획 모양 점검이 같은 읽기를 기록에서 다시 한다
    base = dict(values={(v, "P2", sc): {seed: dict(schedule=plan["p2_records"][f"{v}|{sc}|{seed}"]["schedule"])
                                       for seed in ev.EVAL_SEEDS} for v in ev.RULE_VARIANTS for sc in ev.SCENARIOS},
                records={f"{v}|P2|{sc}|{seed}": dict(result_sha=plan["p2_records"][f"{v}|{sc}|{seed}"]["result_sha"])
                         for v in ev.RULE_VARIANTS for sc in ev.SCENARIOS for seed in ev.EVAL_SEEDS})
    assert rr.plan_shape_check(plan, base)["status"] == "PASS"
    bad = json.loads(json.dumps(plan))
    bad["rule_high_items"]["beguard"] = OFF if high != OFF else M4
    with pytest.raises(ValueError, match="결정 135"):
        rr.plan_shape_check(bad, base)


def test_rule_with_two_items_in_one_composition_is_refused(monkeypatch, tmp_path):
    """결정 135 ②가 다루지 않는 경우(한 조성의 P2 항목이 일정마다 다름) — 고르지 않고 거부한다(결정 대기)."""
    mixed = {"S3a": [[M6_BE5, OFF, M6_BE5]] + [[M4, OFF, M4]] * 4, "S3b": [OFF, OFF, OFF]}
    monkeypatch.setattr(ev, "k15_menu_name", lambda k15_dir: "v3-be-off")
    monkeypatch.setattr(ev, "lagged_references", lambda k15, k14: _schedules({v: mixed for v in ev.RULE_VARIANTS}))
    with pytest.raises(ValueError, match="결정 대기"):
        ev.rule_references(tmp_path, tmp_path)


def test_rule_items_policy_is_shared_with_the_3gpp_runner():
    assert et.RuleItemsPolicy is ev.RuleItemsPolicy
    pol = ev.RuleItemsPolicy(M6_BE5, M1_BE5, menu_name="v3-be-off")

    class Obs:
        def __init__(self, n):
            self.num_active_pedca = n

    assert pol.select(Obs(4)) == MENU_V3_BE_OFF["M6-be5"] and pol.select(Obs(12)) == MENU_V3_BE_OFF["M1-be5"]
    assert not pol.fixed_item and ev.RuleItemsPolicy(M1_BE5, M1_BE5, menu_name="v3-be-off").fixed_item
    assert et.is_decision106_shape(dict(on_label=M6_BE5, off_label=OFF), "v3-be-off")
    assert not et.is_decision106_shape(dict(on_label=M6_BE5, off_label=M1_BE5), "v3-be-off")


# ======================================================================
# 5. 학습 기본 메뉴·관측 상수 원천
# ======================================================================
def _train_module():
    name = "train_menu_rl"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "experiments" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_s3train_default_menu_is_v3_and_legacy_is_explicit():
    tm = _train_module()
    _, args = tm.parse_args(["--scenario", "s3train"])
    cfg = tm.build_config(args)
    assert cfg["menu_name"] == "v3-be-off" and ActionMenu.from_dict(cfg["menu"]) == MENU_V3_BE_OFF
    policy = tm.make_policy(cfg)
    assert len(policy.menu) == 13 and policy.active_pedca == "capable"
    _, legacy = tm.parse_args(["--scenario", "s3train", "--menu", "v2-be-off"])
    assert ActionMenu.from_dict(tm.build_config(legacy)["menu"]) == MENU_V2_BE_OFF
    _, k12 = tm.parse_args(["--scenario", "s3train", "--menu", "v3-be", "--active-pedca", "member"])
    assert len(tm.make_policy(tm.build_config(k12)).menu) == 12
    with pytest.raises(SystemExit):
        tm.parse_args(["--scenario", "s3train", "--menu", "v3-be-off", "--active-pedca", "member"])  # 결정 83 ②
    with pytest.raises(SystemExit):
        tm.parse_args(["--scenario", "s3train", "--menu", "v3"])


def test_observation_constant_source_accepts_the_plan_item_set():
    assert mc.source_menu({"design": {"item_set": "menu_v3_be"}}) == MENU_V3_BE
    assert mc.source_menu({"design": {"item_set": "menu_v2_be"}}) == MENU_V2_BE
    with pytest.raises(ValueError):
        mc.source_menu({"design": {"item_set": "menu_v3"}})
    # 증명 실행의 고정 항목 — 메뉴 v2는 옛 인덱스 그대로, 메뉴 v3은 M2 자리에 M1-be5
    assert [MENU_V2_BE.index_of(n) for _, n in mc.PROVE_CASES["v2-be"]] == [6, 13, 0, 8]
    assert [MENU_V3_BE.index_of(n) for _, n in mc.PROVE_CASES["v3-be"]] == [5, 11, 0, 6]
    assert mc.PROVE_DEFAULT_MENU == "v3-be"
