"""결정 170 진입에 강한 규칙 실험 — `experiments/rl_capture_followup.py`의 `plan-rule`·`summarize-rule` 시험
(PREREG-rl-capture-followup-2026-11-26 §4).

- 계획: 6 일정(`rule-M1`·`rule-M6`·`P1star`·`M6-d0`·`P0`·`M1-d500`) × seed 50–59 = 60 + 연결 `rule-M1` × 19–23 = 5 + 관문 `rule-M6` × S3a
  seed 19 = 1 → 66. 규칙 항목: `rule-M6` = 6-5 계획의 BE 보호 판 규칙 그대로, `rule-M1` = 낮은 수 항목만 6-3 계획의 P1\\* 항목. 고정 일정 넷은 (라)
  계획의 작업 필드와 같다. 정책은 본 평가 경로(`policy_spec` → `MenuRulePolicy`)가 활성 수로 고른다.
- 거부: 6-5가 아닌 폴더, 6-5 관문 compat 없음, 6-5 규칙 모양이 사전 등록 §4 밖(높은 수 ≠ OFF, 낮은 수 ≠ 6-3 P2 첫 원소, 고정 항목),
  6-5 관문 작업의 규칙이 다름, 출력 폴더가 읽기만 하는 폴더와 겹침.
- 관문: 6-5 기록과 같으면 PASS(task·정책 이름 밖 바이트 동일), 다르면 FAIL이고 본 실행·요약 거부.
- 요약(합성 기록, 손 계산): 주 가설(VO12 포착률 델타 구간 자유도 9, 하한 > 0), 판정 불가(비율 칸 아님), H2 기준 보고, 짝 차이 t 자유도 9, BE P0
  대비, 결정 시각표, seed 19–23 연결(자유도 4, 6-3 S3 상한 P1\\*·P2와 6-5 rule-M6).
- 기존 (라)·(나)·(마) 계획·명령 출력은 이 확장 전(7178b3f)과 같다(모듈 SHA `followup_source_sha`만 다르다).
- 시뮬레이션은 넣지 않는다(합성 기록). 실제 스모크·관문 대조는 개발 기계에서 한 번 돌렸다(보고).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from statistics import mean, stdev

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_capture_followup as fu
from test_rl_capture_followup import _executor, _gate_copy, _tree, world  # noqa: F401 — world는 pytest 고정물
from test_rl_capture_retrain import dqn_world  # noqa: F401 — pytest 고정물
from test_rl_rule_baseline import fake_rule_measure

LABELS = rc.phase_labels("S3a")
OFF = "nopedca_be3"
#: 합성 값(µs) — 일정마다 구간 [첫 VO4, VO12, 마지막 VO4]. P1* − P2(VO12) = 11 ms > 0이라 비율 칸.
RULE_BASE = {"P1star": (5900, 31000, 5900), "M6-d0": (5000, 20000, 5000), "P0": (7600, 30300, 7700),
             "M1-d500": (5900, 22000, 6000), "rule-M1": (5900, 22600, 6050), "rule-M6": (5000, 26000, 5300)}


def _wobble(name: str, seed: int) -> float:
    h = hashlib.sha256(f"r|{name}|{seed}".encode()).digest()
    return float(h[0] % 89 - 44 + 5 * (seed % 3))


def rv(name: str, k: int, seed: int) -> float:
    return RULE_BASE[name][k] + _wobble(name, seed) + 7.0 * k


def rbe(name: str, k: int, seed: int) -> int:
    scale = {"P0": 1.2, "P1star": 1.0, "rule-M1": 1.05}.get(name, 0.9)
    return int(1_000_000 * (k + 1) * scale) + 1000 * seed


def _off_window(name: str, seed: int):
    """합성 결정 시각: 규칙은 6.5 s 결정부터 끔, 13.0 s(seed 55의 rule-M1만 13.5 s)부터 켬. M1-d500은 6.5 s·12.5 s, M6-d0은 6.0 s·12.0 s."""
    if name in ("rule-M1", "rule-M6"):
        return 6_500_000, (13_500_000 if (name, seed) == ("rule-M1", 55) else 13_000_000)
    if name == "M1-d500":
        return 6_500_000, 12_500_000
    if name == "M6-d0":
        return 6_000_000, 12_000_000
    return None


def _rows(name: str, seed: int):
    win = _off_window(name, seed)
    rows = []
    for n, t in enumerate(range(1_000_000, 18_000_000, 500_000)):
        off = None if name == "P0" else bool(win and win[0] <= t < win[1])
        row = dict(window=n + 1, start_us=t, end_us=t + 500_000, phase=LABELS[min(2, t // 6_000_000)], off=off)
        if name.startswith("rule-"):
            row["active_pedca"] = 12 if off else 4
        rows.append(row)
    return rows


def rule_measure(task, plan, plan_dir, *, gate_shift=0.0):
    if task["group"] == "gate":
        result, samples, timing = _gate_copy(task, shift=gate_shift)
        ref = cs.read_json(ev.resolve(task["gate_references"][-1]["path"]))["result"]
        result["checks"] = ref["checks"]  # 실제 측정처럼 규칙 작업의 점검 표시(rule_actions_match)까지 같게
        return result, samples, timing
    name, seed = task["schedule_name"], task["seed"]
    phases = bt._phase_rows("S3a", [0, 0, 0], 19)
    for k, p in enumerate(phases):
        p["worst_vo_p95_us"] = rv(name, k, seed)
        b = rbe(name, k, seed)
        p["be_success_bytes"] = dict(sta=b - 100, ap=100, total=b)
    result = dict(task=task, phases=phases, checks=dict(rejections=0), decisions=_rows(name, seed),
                  whole=dict(be_success_bytes=dict(total=sum(p["be_success_bytes"]["total"] for p in phases))))
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    return result, dict(bounds=bounds, windows=[{}] + [{"1": [1]} for _ in phases]), {}


def _rule_ref(w):
    """합성 6-5: 결정 106 규칙 기준선 계획 → 관문 → compat → 규칙 20회(`test_rl_rule_baseline`과 같은 합성 측정)."""
    out = w["rule65"] = w["out"].parent / "rule65"
    ev.create_rule_plan(out, k15_dir=w["k15"], k14_dir=w["k14"], require_clean=False)
    pp = out / ev.PLAN_JSON

    def runner(tid):
        ev.execute(pp, out, tid, measure_fn=fake_rule_measure, renice=False)
        return True

    ev.run(pp, out, subset="gate", runner=runner)
    assert ev.compat(pp, out)[0] == 0
    ev.run(pp, out, subset=ev.RULE_SUBSET, runner=runner)
    return out


@pytest.fixture()
def rworld(world):
    _rule_ref(world)
    world["rexp"] = world["out"].parent / "rexp"
    return world


def _plan(w, **kw):
    return fu.create_rule_plan(w["rexp"], eval_dir=w["out"], rule_dir=w["rule65"], lag_dir=w["lag"], require_clean=False, **kw)


def _run_gate(w, measure=rule_measure):
    _plan(w)
    pp = w["rexp"] / ev.PLAN_JSON
    fu.run(pp, w["rexp"], subset="gate", runner=_executor(pp, w["rexp"], measure))
    code, rep = fu.compat(pp, w["rexp"])
    return code, rep, pp


# ======================================================================
# 계획
# ======================================================================
def test_rule_plan_shape_labels_and_gate(rworld):
    w = rworld
    plan = _plan(w)
    it = plan["items"]
    # 합성 K15: 6-3 P2 첫 원소 M6-be5, P1* = M4 → 사전 등록 문구 표기와 다르다(계획 표기를 따르고 표시)
    m1, m6 = "a2_cw7-7_ds0_p1_q2", "a2_cw3-7_ds0_p4_q1_be5"
    assert it["labels"] == dict(m1=m1, m6=m6, off=OFF) and it["labels_match_prereg"] is False
    assert it["prereg_labels"] == dict(m1="a2_cw7-7_ds2_p4_q1", m6="a2_cw3-7_ds0_p4_q1", off=OFF)
    rplan = ev.load_plan(w["rule65"] / ev.PLAN_JSON)
    assert it["rules"]["rule-M6"] == ev.rule_spec_of(rplan, "beguard")
    assert it["rules"]["rule-M1"] == dict(ev.rule_spec_of(rplan, "beguard"), on_label=m1)
    assert it["rules"]["rule-M1"] == dict(count="num_active_pedca", threshold=8, on_label=m1, off_label=OFF)
    tasks = plan["tasks"]
    assert len(tasks) == 66 and len({t["task_id"] for t in tasks}) == 66
    sub = plan["subsets"]
    assert len(sub["gate"]) == 1 and len(sub["main"]) == 65 and len(sub["confirm"]) == 60 and len(sub["link"]) == 5
    assert not set(sub["gate"]) & set(sub["main"]) and set(sub["confirm"]) | set(sub["link"]) == set(sub["main"])
    by = {(t["schedule_name"], t["seed"]): t for t in tasks}
    assert {k for k in by if k[1] in fu.RULE_SEEDS} == {(n, s) for n in fu.RULE_NAMES for s in range(50, 60)}
    assert {k for k in by if k[1] not in fu.RULE_SEEDS} == {("rule-M6", 19)} | {("rule-M1", s) for s in range(19, 24)}
    assert all(t["scenario"] == "S3a" and t["window_us"] == ev.DECISION_US for t in tasks)
    g = by[("rule-M6", 19)]
    assert g["group"] == "gate" and g["kind"] == "rule" and g["rule"] == it["rules"]["rule-M6"]
    assert [(r["mode"], r["task_id"]) for r in g["gate_references"]] == [("rl500", "rule-beguard-S3a-s19")]
    assert by[("rule-M1", 21)]["group"] == "main" and by[("rule-M1", 52)]["rule"]["on_label"] == m1
    assert by[("rule-M6", 52)]["rule"]["on_label"] == m6 and by[("rule-M6", 52)]["variant"] == "beguard"
    # 고정 일정 넷 = (라) 계획의 같은 이름 작업과 같은 필드(작업 id·묶음·seed·관문 기준 밖)
    mech = fu.create_mechanism_plan(w["mech"], eval_dir=w["out"], lag_dir=w["lag"], require_clean=False, dry_run=True)
    mby = {(t["schedule_name"], t["seed"]): t for t in mech["tasks"]}
    strip = lambda t: {k: v for k, v in t.items() if k not in ("task_id", "group", "seed", "gate_references")}  # noqa: E731
    for name in fu.RULE_FIXED_NAMES:
        assert strip(by[(name, 50)]) == strip(mby[(name, 40)])
    assert by[("M1-d500", 50)]["schedule"] == [m1, OFF, m1] and by[("M1-d500", 50)]["lag_us"] == 500_000
    assert by[("P0", 50)]["kind"] == "P0" and "schedule" not in by[("P0", 50)]
    assert plan["plan_kind"] == fu.PLAN_KIND_RULE and plan["design"]["decisions"] == ["170"]
    assert plan["linked"]["rule_plan_sha"] == ev.plan_sha(rplan)
    # 틱 가속 켬은 작업 키 하나만 더한다
    on = _plan(w, dry_run=True, tick_accel=True)
    assert all(t[fu.TICK_ACCEL_KEY] is True for t in on["tasks"])
    assert [{k: v for k, v in t.items() if k != fu.TICK_ACCEL_KEY} for t in on["tasks"]] == plan["tasks"]
    txt = fu.plan_text(plan)
    assert "작업 66개 (관문 1, 본 65)" in txt and "사전 등록 문구의 표기와 다르다" in txt
    assert fu.load_followup_plan(w["rexp"] / ev.PLAN_JSON, fu.PLAN_KIND_RULE)["plan_kind"] == fu.PLAN_KIND_RULE


class _Obs:
    def __init__(self, n, t=7_000_000):
        self.num_active_pedca = n
        self.time_us = t


def test_rule_tasks_drive_menu_rule_policy_by_count(rworld):
    """작업 dict → `policy_spec`(본 평가·6-5와 같은 경로) → `MenuRulePolicy`: 활성 수 8 이상이면 OFF, 아니면 규칙의 낮은 수 항목."""
    plan = _plan(rworld, dry_run=True)
    menu = ev.plan_menu(plan)
    by = {(t["schedule_name"], t["seed"]): t for t in plan["tasks"]}
    for name, low in (("rule-M1", plan["items"]["labels"]["m1"]), ("rule-M6", plan["items"]["labels"]["m6"])):
        spec = ev.policy_spec(by[(name, 50)], plan, rworld["rexp"])
        pol = spec.make()
        assert isinstance(pol, ev.MenuRulePolicy) and spec.learn is False
        got = [menu.labels[menu.index_of(pol.select(_Obs(c)))] for c in (0, 4, 7, 8, 12)]
        assert got == [low, low, low, OFF, OFF]


def test_rule_plan_refusals(rworld, monkeypatch):
    w = rworld
    for bad in (w["out"], w["rule65"], w["rule65"] / "sub", w["lag"], w["k15"]):
        with pytest.raises(ValueError, match="겹친다"):
            fu.create_rule_plan(bad, eval_dir=w["out"], rule_dir=w["rule65"], lag_dir=w["lag"], require_clean=False)
    with pytest.raises(ValueError, match="규칙 기준선 계획이 아니다"):
        fu.create_rule_plan(w["rexp"], eval_dir=w["out"], rule_dir=w["lag"], lag_dir=w["lag"], require_clean=False)
    # 6-5 관문 compat가 없으면 거부
    (w["rule65"] / ev.COMPAT_JSON).rename(w["rule65"] / "compat.bak")
    with pytest.raises(ValueError, match="6-5 관문 compat PASS"):
        _plan(w, dry_run=True)
    (w["rule65"] / "compat.bak").rename(w["rule65"] / ev.COMPAT_JSON)
    eplan = fu.load_eval_plan(w["out"])
    rplan = ev.load_plan(w["rule65"] / ev.PLAN_JSON)
    # 사전 등록 §4 모양 밖: 높은 수 항목이 OFF가 아님 / 낮은 수 항목이 6-3 P2 첫 원소가 아님 / 고정 항목
    with pytest.raises(ValueError, match="OFF"):
        fu.rule_items(eplan, dict(rplan, rule_high_items=dict(beguard="a2_cw7-7_ds0_p1_q2")))
    with pytest.raises(ValueError, match="P2 첫 원소"):
        fu.rule_items(eplan, dict(rplan, rule_items=dict(rplan["rule_items"], beguard="a2_cw7-7_ds0_p1_q2")))
    with pytest.raises(ValueError, match="고정 항목"):
        fu.rule_items(eplan, dict(rplan, rule_fixed_item=dict(beguard=True)))
    # 6-5 관문 작업(rule-beguard-S3a-s19)의 규칙이 rule-M6과 다르면 거부
    items = fu.rule_items(eplan, rplan)
    tampered = json.loads(json.dumps(rplan))
    for t in tampered["tasks"]:
        if t["task_id"] == "rule-beguard-S3a-s19":
            t["rule"]["threshold"] = 7
    with pytest.raises(ValueError, match="rule-M6과 다르다"):
        fu.rule_gate_reference(tampered, w["rule65"], items)
    with pytest.raises(ValueError, match="알 수 없는 일정"):
        fu.rule_task_fields("M1-d0", items)


# ======================================================================
# 관문
# ======================================================================
def test_rule_gate_pass_unlocks_main_and_reference_folders_untouched(rworld):
    w = rworld
    before = {k: _tree(w[k]) for k in ("out", "lag", "rule65", "k15", "k14")}
    _plan(w)
    pp = w["rexp"] / ev.PLAN_JSON
    runner = _executor(pp, w["rexp"], rule_measure)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.run(pp, w["rexp"], subset="main", runner=runner)
    fu.run(pp, w["rexp"], subset="gate", runner=runner)
    code, rep = fu.compat(pp, w["rexp"])
    assert code == 0 and rep["status"] == "PASS", rep
    (c,) = rep["comparisons"]
    assert c["task_id"] == "entry-rule-M6-S3a-s19" and c["references"][0]["mode"] == "rl500"
    assert c["references"][0]["identical_except_task_policy"] is True
    fu.run(pp, w["rexp"], subset="main", runner=runner)
    assert {k: _tree(w[k]) for k in ("out", "lag", "rule65", "k15", "k14")} == before


def test_rule_gate_mismatch_fails_and_blocks_main_and_summary(rworld):
    def shifted(task, plan, plan_dir):
        return rule_measure(task, plan, plan_dir, gate_shift=1.0)

    code, rep, pp = _run_gate(rworld, shifted)
    assert code == 1 and rep["status"] == "FAIL"
    assert any("worst_vo_p95_us" in d["field"] for d in rep["comparisons"][0]["references"][0]["differences"])
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.run(pp, rworld["rexp"], subset="main", runner=_executor(pp, rworld["rexp"], rule_measure))
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.summarize_rule(rworld["rexp"])


# ======================================================================
# 요약 — 순수 함수
# ======================================================================
def _delta(p1, p2, r, t=2.262):
    a = [x - y for x, y in zip(p1, r)]
    b = [x - y for x, y in zip(p1, p2)]
    ratio = mean(a) / mean(b)
    z = [(ai - ratio * bi) / mean(b) for ai, bi in zip(a, b)]
    half = t * stdev(z) / math.sqrt(len(z))
    return 100 * ratio, 100 * (ratio - half), 100 * (ratio + half)


def _tiv(xs, t=2.262):
    m, sd = mean(xs), stdev(xs)
    return m, m - t * sd / math.sqrt(len(xs)), m + t * sd / math.sqrt(len(xs))


def test_primary_verdict_rule():
    def cell(kind, low, df=9, phase=fu.VO12_PHASE):
        cap = None if kind != "ratio" else dict(pct=low + 30, low=low, high=low + 60, half=30, df=df)
        return dict(phase=phase, kind=kind, ms_reason=None if kind == "ratio" else "decision 28 gate not met",
                    policies={"rule-M1": dict(capture_eval_interval=cap)})
    v = fu.rule_primary_verdict(cell("ratio", 0.5))
    assert v["holds"] is True and v["n_matches_prereg"] is True and v["df"] == 9
    v = fu.rule_primary_verdict(cell("ratio", 0.0))  # 경계: 하한 = 0은 불성립
    assert v["holds"] is False and "진입에 강한 항목을 관측 기반 규칙으로 쥐어도 포착을 확인하지 못했다" in v["text"]
    assert fu.rule_primary_verdict(cell("ratio", -12.0))["holds"] is False
    v = fu.rule_primary_verdict(cell("ms", 5.0))
    assert v["holds"] is None and "판정 불가" in v["text"]
    assert fu.rule_primary_verdict(cell("ratio", 1.0, df=4))["n_matches_prereg"] is False
    with pytest.raises(ValueError, match="주 가설 칸"):
        fu.rule_primary_verdict(cell("ratio", 1.0, phase=fu.FIRST_VO4))


def test_capture_cell_by_hand_and_gate_classification():
    seeds = range(50, 60)
    p1 = [rv("P1star", 1, s) for s in seeds]
    p2 = [rv("M6-d0", 1, s) for s in seeds]
    r = [rv("rule-M1", 1, s) for s in seeds]
    c = fu.rule_capture_cell(fu.VO12_PHASE, p1, p2, {"rule-M1": r})
    assert c["kind"] == "ratio" and c["n"] == 10 and c["denominator"]["met"] is True
    got = c["policies"]["rule-M1"]
    want = _delta(p1, p2, r)
    assert got["capture_pct"] == pytest.approx(want[0])
    assert (got["capture_eval_interval"]["low"], got["capture_eval_interval"]["high"]) == (
        pytest.approx(want[1]), pytest.approx(want[2]))
    assert got["capture_eval_interval"]["df"] == 9 and got["minus_p2"]["df"] == 9
    # 분모 ≤ 0 → ms 칸, 포착률 없음
    c = fu.rule_capture_cell(fu.VO12_PHASE, p2, p1, {"rule-M1": r})
    assert c["kind"] == "ms" and c["ms_reason"] == "denominator <= 0" and "capture_pct" not in c["policies"]["rule-M1"]
    # 분모 > 0이지만 상대 +10 % 미만 → 결정 28 관문 미충족(ms 칸)
    c = fu.rule_capture_cell(fu.VO12_PHASE, [x + 100 for x in p2], p2, {"rule-M1": r})
    assert c["kind"] == "ms" and c["ms_reason"] == "decision 28 gate not met"


def test_h2_reference():
    h = 1000.0
    got = fu.h2_reference(dict(mean=250.0, high=500.0), h)
    assert got["point_within"] is True and got["upper_within"] is True and got["both"] is True  # 경계 포함(≤)
    got = fu.h2_reference(dict(mean=251.0, high=400.0), h)
    assert got["point_within"] is False and got["both"] is False
    assert fu.h2_reference(dict(mean=0.0, high=501.0), h)["upper_within"] is False
    assert fu.h2_reference(dict(mean=0.0, high=1.0), -5.0)["both"] is None
    assert "verdict" not in fu.h2_reference(dict(mean=0.0, high=1.0), h)


# ======================================================================
# 요약 — 끝에서 끝(합성)
# ======================================================================
def test_rule_summary_by_hand(rworld):
    w = rworld
    code, rep, pp = _run_gate(w)
    assert code == 0, rep
    fu.run(pp, w["rexp"], subset="main", runner=_executor(pp, w["rexp"], rule_measure))
    s = fu.summarize_rule(w["rexp"])
    c = s["confirm"]
    seeds = list(range(50, 60))
    assert c["seeds"] == seeds and c["df"] == 9 and c["t"] == 2.262

    def col(name, k, ss=seeds):
        return [rv(name, k, e) for e in ss]

    def d(a, b, k):
        return [x - y for x, y in zip(col(a, k), col(b, k))]

    # 주 가설: VO12 rule-M1 포착률(델타, 자유도 9)
    want = _delta(col("P1star", 1), col("M6-d0", 1), col("rule-M1", 1))
    pv = s["primary"]
    assert pv["capture"]["pct"] == pytest.approx(want[0]) and pv["capture"]["low"] == pytest.approx(want[1])
    assert pv["capture"]["df"] == 9 and pv["holds"] is (want[1] > 0) and pv["holds"] is True
    # 보고만: 짝 차이 t 자유도 9, H2 기준
    rep_ = c["report"]
    for got, (a, b) in ((rep_["rule_m1_minus_p2_vo12"]["paired"], ("rule-M1", "M6-d0")),
                        (rep_["rule_m1_minus_rule_m6_vo12"], ("rule-M1", "rule-M6")),
                        (rep_["rule_m1_minus_m1_d500_vo12"], ("rule-M1", "M1-d500")), (c["h"], ("P1star", "M6-d0"))):
        m, lo, hi = _tiv(d(a, b, 1))
        assert (got["mean"], got["low"], got["high"], got["df"]) == (pytest.approx(m), pytest.approx(lo), pytest.approx(hi), 9)
    h = mean(d("P1star", "M6-d0", 1))
    h2 = rep_["rule_m1_minus_p2_vo12"]["h2_reference"]
    m, _, hi = _tiv(d("rule-M1", "M6-d0", 1))
    assert h2["point_limit"] == pytest.approx(0.25 * h) and h2["upper_limit"] == pytest.approx(0.5 * h)
    assert h2["point_within"] is (m <= 0.25 * h) and h2["upper_within"] is (hi <= 0.5 * h)
    # 저밀도 두 구간: L과 포착률(비율 칸이면)
    for k, lab in ((0, fu.FIRST_VO4), (2, fu.LAST_VO4)):
        low = rep_["low_density"][lab]
        for n in ("rule-M1", "rule-M6"):
            assert low["policies"][n]["mean_us"] == pytest.approx(mean(col(n, k)))
        if low["kind"] == "ratio":
            assert low["policies"]["rule-M1"]["capture_pct"] == pytest.approx(_delta(col("P1star", k), col("M6-d0", k),
                                                                                      col("rule-M1", k))[0])
    # BE: P0 대비 % = 평균끼리의 비, 구간별·전체
    be = {r["phase"]: r for r in c["be"]}
    p0 = [rbe("P0", 1, e) for e in seeds]
    m1 = [rbe("rule-M1", 1, e) for e in seeds]
    assert be[fu.VO12_PHASE]["policies"]["rule-M1"]["pct_vs_p0"] == pytest.approx(100 * (mean(m1) - mean(p0)) / mean(p0))
    whole = lambda n: [sum(rbe(n, k, e) for k in range(3)) for e in seeds]  # noqa: E731
    assert be["whole"]["policies"]["rule-M6"]["pct_vs_p0"] == pytest.approx(
        100 * (mean(whole("rule-M6")) - mean(whole("P0"))) / mean(whole("P0")))
    assert all(p["flag"] is (p["pct_vs_p0"] <= -10.0) for r in c["be"] for p in r["policies"].values())
    assert be["whole"]["policies"]["rule-M6"]["flag"] is True  # 0.9 / 1.2 → −25 %
    # 결정 시각표: 6 s 뒤 첫 OFF, 12 s 뒤 첫 켬(seed 55의 rule-M1만 13.5 s)
    sw = c["switch"]
    assert sw["by_seed"]["rule-M1"]["50"] == dict(first_off_us=6_500_000, first_on_us=13_000_000, off_count=12, on_count=4)
    assert sw["by_seed"]["rule-M1"]["55"]["first_on_us"] == 13_500_000
    assert sw["by_seed"]["M1-d500"]["51"]["first_on_us"] == 12_500_000 and sw["by_seed"]["M6-d0"]["51"]["first_off_us"] == 6_000_000
    assert sw["by_seed"]["M1-d500"]["51"]["off_count"] is None
    assert sw["distribution"]["rule-M1"]["first_on_us"] == {"13000000": 9, "13500000": 1}
    assert [s_ for s_, v in sw["rule_m1_same_as_rule_m6"].items() if not v] == ["55"]
    # 연결(19–23): 6-3 S3 상한 P1*·P2와 6-5 rule-M6 옆, 자유도 4, 판정 없음
    ln = s["link"]
    assert ln["df"] == 4 and ln["seeds"] == [19, 20, 21, 22, 23] and "verdict" not in ln
    base = rc.load_baselines(w["k15"], w["k14"])["values"]
    p1 = [rc._p95(base[("beguard", "P1star", "S3a")][e])[fu.VO12_PHASE] for e in fu.LINK_SEEDS]
    p2 = [rc._p95(base[("beguard", "P2", "S3a")][e])[fu.VO12_PHASE] for e in fu.LINK_SEEDS]
    r65 = [cs.read_json(w["rule65"] / "tasks" / f"rule-beguard-S3a-s{e}.json")["result"]["phases"][1]["worst_vo_p95_us"]
           for e in fu.LINK_SEEDS]
    lc = {x["phase"]: x for x in ln["cells"]}[fu.VO12_PHASE]
    assert lc["p1star_mean_us"] == pytest.approx(mean(p1)) and lc["p2_mean_us"] == pytest.approx(mean(p2))
    assert lc["policies"]["rule-M6 (6-5)"]["values_us"] == r65
    lm1 = col("rule-M1", 1, fu.LINK_SEEDS)
    assert lc["policies"]["rule-M1"]["values_us"] == lm1
    m, lo, hi = _tiv([a - b for a, b in zip(lm1, r65)], t=2.776)
    got = ln["rule_m1_minus_rule_m6"][fu.VO12_PHASE]
    assert (got["mean"], got["low"], got["df"]) == (pytest.approx(m), pytest.approx(lo), 4)
    if lc["kind"] == "ratio":
        assert lc["policies"]["rule-M1"]["capture_eval_interval"]["df"] == 4
    md = (w["rexp"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "주 가설 판정: 성립" in md and "사전 등록 문구의 표기와 다르다" in md
    assert fu.summarize_rule(w["rexp"]) == s  # 결정적


def test_rule_summary_failure_wording(rworld):
    """rule-M1이 VO12에서 P1*만큼 나쁘면 하한 ≤ 0 → 불성립과 사전 등록 문구."""
    def worse(task, plan, plan_dir):
        result, samples, timing = rule_measure(task, plan, plan_dir)
        if task.get("schedule_name") == "rule-M1" and task["group"] != "gate":
            result["phases"][1]["worst_vo_p95_us"] = rv("P1star", 1, task["seed"]) + _wobble("x", task["seed"])
        return result, samples, timing

    code, rep, pp = _run_gate(rworld, worse)
    assert code == 0
    fu.run(pp, rworld["rexp"], subset="main", runner=_executor(pp, rworld["rexp"], worse))
    s = fu.summarize_rule(rworld["rexp"])
    assert s["primary"]["holds"] is False and s["primary"]["capture"]["low"] <= 0
    md = (rworld["rexp"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "주 가설 판정: 불성립" in md and "포착을 확인하지 못했다" in md


def test_rule_summary_refuses_changed_rule_reference_plan(rworld):
    code, rep, pp = _run_gate(rworld)
    fu.run(pp, rworld["rexp"], subset="main", runner=_executor(pp, rworld["rexp"], rule_measure))
    meta, _ = fu.load_rule(rworld["rexp"])
    with pytest.raises(ValueError, match="6-5 계획 SHA"):
        fu.load_rule_link_refs(dict(meta["plan"], linked=dict(meta["plan"]["linked"], rule_plan_sha="0" * 64)))


@pytest.mark.parametrize("mutate,match", [
    (lambda p: p["tasks"].pop(), "66과 다르다"),
    (lambda p: p["tasks"][5].update(seed=61), "66과 다르다"),
    (lambda p: p["items"]["rules"]["rule-M1"].update(threshold=7), "낮은 수 항목만"),
    (lambda p: next(t for t in p["tasks"] if t["schedule_name"] == "rule-M1")["rule"].update(on_label=OFF), "다시 만든 것과"),
    (lambda p: next(t for t in p["tasks"] if t["schedule_name"] == "M1-d500").update(lag_us=1_000_000), "다시 만든 것과"),
])
def test_rule_plan_shape_check_refuses_hand_edits(rworld, mutate, match):
    plan = json.loads(cs.canonical(_plan(rworld, dry_run=True)))
    fu.rule_plan_shape_check(plan)
    mutate(plan)
    with pytest.raises(ValueError, match=match):
        fu.rule_plan_shape_check(plan)


def test_rule_commands_text_flow():
    lines = fu.rule_commands_text("O", eval_dir="E", rule_dir="R", lag_dir="L", tick_accel=True).splitlines()
    assert lines[0].endswith("plan-rule --out O --eval E --rule-ref R --lag L --tick-accel")
    assert "--subset gate" in lines[1] and "compat --out O" in lines[2] and "--subset main" in lines[3]
    assert lines[4].endswith("summarize-rule --out O")
    assert "--tick-accel" not in fu.rule_commands_text("O", eval_dir="E", rule_dir="R", lag_dir="L")


# ======================================================================
# 기존 (라)·(나)·(마) 출력 불변 — 이 확장 전 모듈(7178b3f)과 맞댄다
# ======================================================================
OLD_COMMIT = "7178b3f"


def _old_module(tmp_path):
    proc = subprocess.run(["git", "show", f"{OLD_COMMIT}:experiments/rl_capture_followup.py"], cwd=str(fu.REPO),
                          capture_output=True, text=True)
    if proc.returncode != 0:
        pytest.skip(f"git 객체 {OLD_COMMIT}가 없다")
    path = tmp_path / "rl_capture_followup_pre_rule.py"
    path.write_text(proc.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("rl_capture_followup_pre_rule", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rl_capture_followup_pre_rule"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_existing_plans_and_outputs_unchanged(world, tmp_path, monkeypatch):
    old = _old_module(tmp_path)
    monkeypatch.setattr(old, "tick_flags_check", fu.tick_flags_check)  # world 고정물이 새 모듈에 건 것과 같게
    strip = lambda p: {k: v for k, v in p.items() if k != "followup_source_sha"}  # noqa: E731
    for tick in (False, True):
        a = fu.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                     dry_run=True, tick_accel=tick)
        b = old.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                      dry_run=True, tick_accel=tick)
        assert cs.canonical(strip(a)) == cs.canonical(strip(b))
        assert fu.plan_text(a) == old.plan_text(b)
    for kind, kw in ((fu.PLAN_KIND_MECH, dict(lag_dir="L")), (fu.PLAN_KIND_SEL, dict(checkpoint_root="C", mechanism="M"))):
        for tick in (False, True):
            assert fu.commands_text(kind, "O", eval_dir="E", tick_accel=tick, **kw) == old.commands_text(
                kind, "O", eval_dir="E", tick_accel=tick, **kw)
    for tick in (False, True):
        kw = dict(eval_dir="E", train_root="T", mechanism="M", selected="S", six_two_root="C", tick_accel=tick)
        assert fu.retrain_commands_text("O", **kw) == old.retrain_commands_text("O", **kw)
    assert (fu.DECISIONS, fu.CONTEXT_DECISIONS, fu.RETRAIN_DECISIONS, fu.RETRAIN_CONTEXT_DECISIONS, fu.PLAN_KIND_MECH,
            fu.PLAN_KIND_SEL, fu.PLAN_KIND_RETRAIN, fu.NEW_SEEDS, fu.LINK_SEEDS) == (
        old.DECISIONS, old.CONTEXT_DECISIONS, old.RETRAIN_DECISIONS, old.RETRAIN_CONTEXT_DECISIONS, old.PLAN_KIND_MECH,
        old.PLAN_KIND_SEL, old.PLAN_KIND_RETRAIN, old.NEW_SEEDS, old.LINK_SEEDS)
    assert fu.mechanism_design(dict(a=1)) == old.mechanism_design(dict(a=1))
    assert fu.retrain_design() == old.retrain_design()
    entries = [dict(p, role="last", round=80) for p in bt.POLICIES]
    assert fu.enumerate_selected_tasks(entries, world["plan"], world["out"]) == old.enumerate_selected_tasks(
        entries, world["plan"], world["out"])
    rows = [dict(round=str(r), scenario=sc, seed=str(e), decisions="34", mean_reward=repr(-1.0 - (r % 7) / 10))
            for r in range(5, 81, 5) for sc in fu.VALIDATION_SCENARIOS for e in fu.VALIDATION_SEEDS]
    assert fu.select_round(rows) == old.select_round(rows)
    # 새 계획 종류는 옛 모듈의 계획 종류와 겹치지 않는다
    assert fu.PLAN_KIND_RULE not in old.PLAN_KINDS and set(old.PLAN_KINDS) < set(fu.PLAN_KINDS)


def test_existing_mechanism_summary_unchanged(world, tmp_path):
    """(라) 요약(값·마크다운)이 이 확장 전 모듈과 같다 — 합성 (라) 120회."""
    from test_rl_capture_followup import _run_mech, mech_measure

    old = _old_module(tmp_path)
    code, rep, pp = _run_mech(world)
    assert code == 0
    fu.run(pp, world["mech"], subset="main", runner=_executor(pp, world["mech"], mech_measure))
    meta, values = fu.load_mechanism(world["mech"])
    ometa, ovalues = old.load_mechanism(world["mech"])
    a = json.loads(cs.canonical(fu.build_mechanism_summary(meta, values)))
    b = json.loads(cs.canonical(old.build_mechanism_summary(ometa, ovalues)))
    assert a == b and fu.mechanism_markdown(a) == old.mechanism_markdown(b)


def test_existing_retrain_plan_unchanged(tmp_path, monkeypatch, request):
    """(마) 계획(dry-run)과 계획 표시가 이 확장 전 모듈과 같다(`followup_source_sha` 밖) — `test_rl_capture_retrain`의 합성 6-2·6-9."""
    pytest.importorskip("numpy")
    w = request.getfixturevalue("dqn_world")
    old = _old_module(tmp_path)
    monkeypatch.setattr(old, "_rl500_ref", fu._rl500_ref)  # dqn_world가 새 모듈에 건 것과 같게
    monkeypatch.setattr(old, "tick_flags_check", fu.tick_flags_check)
    strip = lambda p: {k: v for k, v in p.items() if k != "followup_source_sha"}  # noqa: E731
    for tick in (False, True):
        a = fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True,
                                   tick_accel=tick)
        b = old.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True,
                                    tick_accel=tick)
        assert cs.canonical(strip(a)) == cs.canonical(strip(b))
        assert fu.plan_text(a) == old.plan_text(b)
