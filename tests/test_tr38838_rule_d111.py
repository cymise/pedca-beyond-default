"""결정 111(2026-11-10) — 3GPP 출처(`tr38838`) 규칙의 높은 수 항목·퇴화(고정 항목)·VO4 끔을 전 과정에서 고정한다.

결정 111: 3GPP 정적 선택에서 VO12·BE12와 VO12·BE0의 P2 항목이 다르면 **VO12·BE12 조성의 항목**을 높은 수(활성 P-EDCA ≥ 8) 항목으로 쓴다.
두 조성(VO4·BE12, VO12·BE12)의 항목이 같아 규칙이 고정 항목 하나가 되어도 거부하지 않고 돌리고 요약에 "규칙 = 고정 항목"으로 표시한다.
같은 결정 행 비고의 해석: VO4·BE12 조성의 P2가 끔이어도 결정 106 모양 그대로(낮은 수 → 끔, 높은 수 → VO12·BE12 항목). 16000 B
출처(`spread16000`) 규칙은 바꾸지 않는다.

합성 3GPP S3 상한(`test_s3_tr38838.build_world`)의 정적 값(`static_value`)만 바꿔 경우마다 P2 항목을 정하고, RL·규칙·요약·audit 전 과정
(`test_eval_tr38838.build_eval_world`)을 돌린다. 경우: VO12 두 조성 항목이 다름(높은 수 = 끔이 아닌 VO12·BE12 항목), 고정 항목, VO4 끔.
audit의 독립 재유도(`rule items tr38838 <판>` — 설계의 (VO, BE) 수로 조성을 가른다)가 경우마다 맞고, 틀린 선택(VO12·BE0 항목)·표시 변조를 잡는다.

시험 범위 결정 65 (가). `pedca_sim/`·기존 실험 파일은 읽기만 한다.
"""
from __future__ import annotations

import importlib
import shutil
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import tr38838_capture as tc

tev = importlib.import_module("test_eval_tr38838")
s3t = tev.s3t
st = tev.st
OFF, M4, M6, BE5 = tev.OFF, tev.M4, tev.M6, tev.BE5

#: 경우 → 조성별 정적 최선 항목(선택 seed 1–3 평균이 뚜렷이 가장 낮다 — 원래 판의 P2가 이 항목이 된다).
CASES = {
    "vo12_differ": dict(vo4_be12=M6 + BE5, vo12_be12=M4, vo12_be0=OFF),
    "fixed": dict(vo4_be12=M4, vo12_be12=M4, vo12_be0=M4),
    "vo4_off": dict(vo4_be12=OFF, vo12_be12=M4, vo12_be0=M4),
}


def _static_value(best):
    def value(task):
        i = task["item"]
        return (4000.0 if i == best[task["composition"]] else 7000.0 + s3t.ITEMS.index(i)) + task["seed"]

    return value


@pytest.fixture(scope="module", params=sorted(CASES))
def case_world(request, tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        tev.patch_all(mp)
        mp.setattr(s3t, "static_value", _static_value(CASES[request.param]))
        root = tmp_path_factory.mktemp(f"d111-{request.param}")
        s3 = s3t.build_world(root / "s3")
        yield dict(case=request.param, s3=s3, eval=tev.build_eval_world(root, s3))


@pytest.fixture
def small(monkeypatch):
    tev.patch_all(monkeypatch)


def _expected(p2):
    """조성별 P2 → 결정 111 규칙 항목(시험 쪽에서 문장 그대로 다시 씀)."""
    low, high, other = p2["vo4_be12"], p2["vo12_be12"], p2["vo12_be0"]
    return dict(on_label=low, off_label=high, high_is_off=high == OFF, low_is_off=low == OFF, fixed_item=low == high,
                high_composition="vo12_be12", vo12_items=dict(vo12_be12=high, vo12_be0=other), vo12_items_differ=high != other)


def test_rule_items_follow_decision_111(case_world, small):
    """계획의 3GPP 규칙 항목 = 결정 111(경우마다), 계획 문구·요약 표시·MD, audit PASS, 규칙 기록의 결정 행 = 규칙."""
    e, case = case_world["eval"], case_world["case"]
    assert e["audit_code"] == 0, e["audit"]["findings"][:5]
    sel = case_world["s3"]["eval_plan"]["selection"]
    assert sel["original"]["p2_by_composition"] == CASES[case]
    items = e["plan"]["rule_items"]["tr38838"]
    for v in ("beguard", "original"):
        assert items[v] == _expected(sel[v]["p2_by_composition"]), v
    orig = items["original"]
    if case == "vo12_differ":
        assert orig["off_label"] == M4 and orig["vo12_items_differ"] and not orig["high_is_off"]
    if case == "fixed":
        assert orig["fixed_item"] and orig["on_label"] == orig["off_label"] == M4
    if case == "vo4_off":
        assert orig["on_label"] == OFF and orig["low_is_off"] and orig["off_label"] == M4
    # 16000 B 출처는 그대로(결정 106 배치, 키 셋)
    for v, it in e["plan"]["rule_items"]["spread16000"].items():
        assert set(it) == {"on_label", "off_label", "high_is_off"} and it["off_label"] == OFF and it["high_is_off"]
    s = e["summary"]
    for v in ("beguard", "original"):
        it = items[v]
        assert s["eval"]["rule_item_flags"]["tr38838"][v] == dict(
            fixed_item=it["fixed_item"], decision106_shape=it["off_label"] == OFF and it["on_label"] != OFF,
            vo12_items_differ=it["vo12_items_differ"])
        assert s["eval"]["rule_item_flags"]["spread16000"][v]["decision106_shape"] is True
    md = (e["out"] / "summary" / tc.SUMMARY_MD).read_text()
    text = et.plan_text(e["plan"])
    assert ("규칙 = 고정 항목" in md) is (case == "fixed") and ("규칙 = 고정 항목(결정 111)" in text) is (case == "fixed")
    assert ("VO12 두 조성 항목이 달라" in md) is (case == "vo12_differ")
    # 규칙 기록: 결정마다 규칙대로, 고정 항목이면 한 항목만
    tasks = {t["task_id"]: t for t in e["plan"]["tasks"]}
    for tid in e["plan"]["subsets"]["rule"]:
        t = tasks[tid]
        rows = cs.read_json(e["out"] / "tasks" / f"{tid}.json")["result"]["decisions"]
        assert ev.rule_row_problems(rows, t["rule"]) == []
        if t["rule_item_source"] == "tr38838" and t["variant"] == "original" and case == "fixed":
            assert {r["label"] for r in rows} == {M4}
    # 규칙 작업의 정책: 결정 106 배치만 MenuRulePolicy, 나머지는 RuleItemsPolicy
    for src in ("tr38838", "spread16000"):
        t = next(t for t in e["plan"]["tasks"] if t.get("rule_item_source") == src and t["variant"] == "original")
        pol = et.policy_spec(t, e["plan"], e["out"]).make()
        assert type(pol).__name__ == ("MenuRulePolicy" if src == "spread16000" else "RuleItemsPolicy"), (src, case)


def _retarget(out: Path, plan_path: Path, variant: str, **labels) -> None:
    """계획의 3GPP 규칙 항목(판 하나)을 바꾸고, 그 계획으로 처음부터 돌린 것처럼 작업·결정 행·요약의 항목까지 맞춘다(작업 대조·결정 확인·
    요약 표시는 지나게) — audit의 독립 재유도만 걸리게."""
    plan = cs.read_json(plan_path)
    item = plan["rule_items"]["tr38838"][variant]
    item.update(labels, fixed_item=item["on_label"] == item["off_label"] if "fixed_item" not in labels else labels["fixed_item"])
    for t in plan["tasks"]:
        if t.get("rule_item_source") == "tr38838" and t["variant"] == variant:
            t["rule"].update(on_label=item["on_label"], off_label=item["off_label"])
    plan_path.unlink()
    plan_path.write_bytes(cs.canonical(plan))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    for tid in plan["subsets"]["rule"]:
        t = tasks[tid]
        if t["rule_item_source"] != "tr38838" or t["variant"] != variant:
            continue
        path = out / "tasks" / f"{tid}.json"
        rec = cs.read_json(path)
        rec["task"] = t
        path.write_bytes(cs.canonical(rec))

        def relabel(res, task=t):
            res["task"] = task
            r = task["rule"]
            for row in res["decisions"]:
                row["label"] = r["off_label"] if row["active_pedca"] >= r["threshold"] else r["on_label"]

        tev.resign(out, tid, relabel)
    flags = dict(fixed_item=item["on_label"] == item["off_label"],
                 decision106_shape=item["off_label"] == OFF != item["on_label"],
                 vo12_items_differ=item["vo12_items_differ"])

    def fix_summary(s):
        s["eval"]["plan_sha"] = cs.sha(cs.canonical(plan))
        s["eval"]["rule_items"]["tr38838"][variant] = item
        s["eval"]["rule_item_flags"]["tr38838"][variant] = flags

    tev.rewrite_summary(out, fix_summary)


def test_audit_catches_the_wrong_high_item_or_fixed_flag(case_world, small, tmp_path):
    """경우마다 결정 111과 다른 선택을 흉내 내면 audit의 독립 재유도가 FAIL — 다른 확인(작업·결정 행·요약 표시)은 지난다.

    - VO12 두 조성 항목이 다름: 높은 수 항목으로 VO12·BE0 항목을 쓴 계획(결정 111이 아닌 쪽).
    - 고정 항목: 고정 표시를 끈 계획(`fixed_item = False`).
    - VO4 끔: 낮은 수 항목을 끔이 아닌 항목으로 바꾼 계획(옛 거부 대신 다른 항목으로 메운 경우)."""
    e, case = case_world["eval"], case_world["case"]
    out = tmp_path / "eval"
    shutil.copytree(e["out"], out)
    item = e["plan"]["rule_items"]["tr38838"]["original"]
    if case == "vo12_differ":
        _retarget(out, out / ev.PLAN_JSON, "original", off_label=item["vo12_items"]["vo12_be0"])
    elif case == "fixed":
        _retarget(out, out / ev.PLAN_JSON, "original", fixed_item=False)
    else:
        _retarget(out, out / ev.PLAN_JSON, "original", on_label=M6 + BE5)
    code, value = tc.audit(case_world["s3"]["path"], case_world["s3"]["out"], out)
    checks = {f["check"] for f in value["findings"]}
    assert code == 1 and "rule items tr38838 original" in checks, sorted(checks)[:5]
    assert not any(c.startswith(("task ", "rule decisions ", "rule item rule-", "rule flags ", "rl plan sha")) for c in checks), \
        sorted(checks)[:5]


def test_spread16000_rule_items_unchanged(monkeypatch):
    """16000 B 출처 규칙 항목은 결정 111과 무관하게 그대로 — `eval_menu_rl_s3.rule_references`의 항목 + 끔, 키 셋도 그대로."""
    monkeypatch.setattr(ev, "rule_references", lambda k15, k14: dict(items={"beguard": M6 + BE5, "original": "x-on"}))
    assert et.spread_rule_items("k15", "k14") == {
        "beguard": dict(on_label=M6 + BE5, off_label=ev.RULE_OFF_LABEL, high_is_off=True),
        "original": dict(on_label="x-on", off_label=ev.RULE_OFF_LABEL, high_is_off=True)}
    it = et.spread_rule_items("k15", "k14")["beguard"]
    assert et.is_decision106_shape(it) and not et.rule_is_fixed(it)


def test_audit_rederivation_does_not_use_runner_composition_names():
    """audit의 재유도는 러너의 조성 이름 상수(`RULE_HIGH_COMPOSITION` 등)·`tr_rule_items`를 쓰지 않는다(설계의 수로 가른다)."""
    from experiments import s3_menu_v2_beguard as bg

    names = bg.global_names(tc.audit.__code__)
    assert not names & {"et", "tr_rule_items", "RULE_HIGH_COMPOSITION", "RULE_LOW_COMPOSITION", "rule_item_flags",
                        "is_decision106_shape", "rule_is_fixed"}
    def consts(code):
        for c in code.co_consts:
            if hasattr(c, "co_consts"):
                yield from consts(c)
            else:
                yield c

    strings = [c for c in consts(tc.audit.__code__) if isinstance(c, str)]
    assert strings and not any("vo12_be12" in c or "vo4_be12" in c or "vo12_be0" in c for c in strings)
