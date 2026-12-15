"""결정 106 — 규칙 기준선 P-rule(`eval_menu_rl_s3.py plan-rule`)과 요약(`rl_rule_capture.py`) 시험.

- 규칙: 활성 P-EDCA 지원 수 경계(4·7 → 켬, 8·12 → 끔), 판별 항목(BE 보호 판 M6+BE5, 원래 판 M2+BE5), 정수가 아니면 거부, 정책 클래스.
- 계획: 관문 2(본 평가 관문과 같은 작업 dict) + 판 2 × S3a·S3b × seed 5 = 20, 항목 = K15 P2 기록의 일정에서 읽고 결정 106 문구와 확인,
  VO12 조성이 끔이 아니거나 항목이 문구와 다르면 거부, 커밋되지 않은 소스 거부, 본 평가·P2-지연 폴더에 만들면 거부.
- 측정 때 확인(합성 결정 행): 낸 항목 ≠ 규칙(활성 수)·활성 수 없음·결정 수 다름 → 거부. 활성 수 키는 규칙 작업 행에만.
- 요약(합성 기록, 손 계산): 규칙 포착률(평균끼리의 비)·칸 분류·델타 구간·규칙 − P2/P1\\*·RL − 규칙 t 구간(자유도 2·4)·부트스트랩 모양,
  거부 점검 ①(첫 구간)·②(행동 = 규칙), 보고만 점검(S3b ↔ P2·예상 일정·본 활성 수·관문 동일), audit PASS·요약을 고치면 FAIL.
- 실제 시뮬레이션은 넣지 않는다(18 s 실행) — 로컬 스모크 실행은 DESIGN-agent-policy §7.20에 기록.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import mean, stdev
import types

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_rule_capture as rr

PHASE_US = 6_000_000
#: 합성 규칙 값: S3a 구간별 K15 P2 값에 더하는 µs(첫 구간은 0 — 첫 구간 일치). S3b는 P2 그대로.
BUMP = (0, 700, 300)
M6 = "a2_cw3-7_ds0_p4_q1_be5"
M2 = "a2_cw3-7_ds2_p4_q1_be5"
OFF = "nopedca_be3"


# ======================================================================
# 규칙·정책
# ======================================================================
def test_rule_choice_boundaries():
    f = ev.rule_choice
    assert [f(c, M6) for c in (4, 7, 8, 12)] == [M6, M6, OFF, OFF]
    assert f(0, M2) == M2 and f(100, M2) == OFF
    assert ev.RULE_THRESHOLD == 8 and ev.RULE_OFF_LABEL == OFF
    for bad in (None, 8.0, "8", True):
        with pytest.raises(ValueError):
            f(bad, M6)


class _Obs:
    def __init__(self, n):
        self.num_active_pedca = n
        self.time_us = 0


def test_rule_policy_items_per_variant():
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    assert menu.names[menu.labels.index(M6)] == ev.RULE_EXPECTED_ON_ITEM["beguard"] == "M6-be5"
    assert menu.names[menu.labels.index(M2)] == ev.RULE_EXPECTED_ON_ITEM["original"] == "M2-be5"
    for on, name in ((M6, "M6-be5"), (M2, "M2-be5")):
        pol = ev.MenuRulePolicy(on)
        assert [pol.select(_Obs(c)) for c in (4, 7, 8, 12)] == [menu[name], menu[name], menu["OFF"], menu["OFF"]]
        assert pol.last_rationale == "OFF rule"
        with pytest.raises(ValueError):
            pol.select(_Obs(None))
    with pytest.raises(ValueError):
        ev.MenuRulePolicy(OFF)  # 켬 항목이 끔
    with pytest.raises(ValueError):
        ev.MenuRulePolicy(M6, off_label=M2)  # 끔 항목이 끔이 아님


# ======================================================================
# 합성 세계 — 본 평가(작업 묶음 5 시험의 합성 기록) + 규칙
# ======================================================================
@pytest.fixture()
def world(tmp_path):
    k15, k14 = bt.build_s3_dirs(tmp_path / "s3")
    out = tmp_path / "eval"
    plan = bt._make_plan(out, k15, k14)
    w = dict(k15=k15, k14=k14, out=out, plan=plan, plan_path=out / ev.PLAN_JSON)
    bt._full_run(w)
    rc.summarize(out, k15_dir=k15, k14_dir=k14, reps=200)
    w["rule"] = tmp_path / "rule"
    return w


def _count(scenario, t, count_fn=None):
    """합성 활성 수: S3b는 늘 12, S3a는 직전 1 s 창이 VO12 구간 [6, 12 s)에 걸리면 12(6 < t < 13 s), 아니면 4."""
    if count_fn is not None:
        return count_fn(scenario, t)
    return 12 if scenario == "S3b" or 6_000_000 < t < 13_000_000 else 4


def fake_rule_measure(task, plan, plan_dir, *, first_phase_shift=0.0, wrong_at=None, count_fn=None, s3b_shift=0.0):
    """시험용 측정 — 관문은 본 평가 시험과 같은 결과, 규칙은 K15 P2 기록 + 구간별 BUMP(S3a), S3b는 P2 기록 그대로."""
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    if task["group"] == "gate":
        return bt.fake_measure(task, plan, plan_dir)
    ref = cs.read_json(ev.resolve(task["p2_record"]["path"]))["result"]
    result = json.loads(json.dumps(ref))
    for k, p in enumerate(result["phases"]):
        shift = (BUMP[k] if task["scenario"] == "S3a" else (s3b_shift if k == 1 else 0)) \
            + (first_phase_shift if k == 0 else 0)
        p["worst_vo_p95_us"] = float(p["worst_vo_p95_us"] + shift)
    phases = result["phases"]
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    windows = [{}] + [{str(i): [int(p["worst_vo_p95_us"])] if i == 1 else [1] for i in p["kpi_sta_ids"]} for p in phases]
    rows = []
    for n, t in enumerate(range(1_000_000, 18_000_000, 500_000)):
        k = min(2, t // PHASE_US)
        c = _count(task["scenario"], t, count_fn)
        label = ev.rule_choice(c, task["rule"]["on_label"])
        if wrong_at is not None and t == wrong_at:
            label = task["rule"]["on_label"] if label == OFF else OFF
        idx = menu.labels.index(label)
        it = menu.items[idx]
        rows.append(dict(window=n + 1, start_us=t, end_us=t + 500_000, phase=rc.phase_labels(task["scenario"])[k],
                         index=idx, item=it.name, label=label, mode="rule", off=bool(it.is_off), be_aifsn=it.be_aifsn,
                         b_after=0, imputed_after=[0, 0, None], active_pedca=c))
    result.update(task=task, window_vo_samples_1s_sha256=ref.get("window_vo_samples_sha256"), decisions=rows,
                  decision_summary=ev.decision_summary(rows, rc.phase_labels(task["scenario"]), menu.names),
                  item_names=list(menu.names), off_items=["OFF"], be5_items=[i.name for i in menu.items if i.be_aifsn == 5],
                  checks=dict(rejections=0, rule_actions_match=True))
    return result, dict(bounds=bounds, windows=windows), {}


def _run_rule(w, measure=fake_rule_measure):
    out = w["rule"]
    plan = ev.create_rule_plan(out, k15_dir=w["k15"], k14_dir=w["k14"], require_clean=False)
    pp = out / ev.PLAN_JSON

    def runner(tid):
        ev.execute(pp, out, tid, measure_fn=measure, renice=False)
        return True

    with pytest.raises(ValueError, match="관문 compat PASS"):
        ev.run(pp, out, subset=ev.RULE_SUBSET, runner=runner)
    ev.run(pp, out, subset="gate", runner=runner)
    assert ev.compat(pp, out)[0] == 0
    ev.run(pp, out, subset=ev.RULE_SUBSET, runner=runner)
    return json.loads(cs.canonical(plan))


def _tree(d: Path) -> dict:
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


# ======================================================================
# 계획
# ======================================================================
def test_rule_plan_shape(world, tmp_path):
    plan = ev.create_rule_plan(world["rule"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    assert plan["plan_kind"] == ev.PLAN_KIND_RULE and plan["design"]["decisions"] == ["106"]
    assert plan["rule_items"] == {"beguard": M6, "original": M2}
    assert plan["subsets"]["gate"] == list(rr.GATE_IDS) and len(plan["subsets"][ev.RULE_SUBSET]) == 20
    assert plan["subsets"]["cpython-crosscheck"] == []
    # 관문 작업 dict = 본 평가 관문과 같다(같은 기준 기록)
    main_gate = {t["task_id"]: t for t in world["plan"]["tasks"] if t["group"] == "gate"}
    assert {t["task_id"]: t for t in plan["tasks"] if t["group"] == "gate"} == main_gate
    rule_tasks = [t for t in plan["tasks"] if t["group"] == ev.RULE_SUBSET]
    assert {(t["variant"], t["scenario"], t["seed"]) for t in rule_tasks} == \
        {(v, sc, e) for v in ev.RULE_VARIANTS for sc in ev.SCENARIOS for e in ev.EVAL_SEEDS}
    index = ev.baseline_index(world["k15"], world["k14"])
    for t in rule_tasks:
        assert t["rule"] == dict(count="num_active_pedca", threshold=8, on_label=plan["rule_items"][t["variant"]],
                                 off_label=OFF)
        assert (t["kind"], t["window_us"], t["policy"]) == ("rule", ev.DECISION_US, f"P-rule-{t['variant']}")
        rec = cs.read_json(index[(t["variant"], "P2", t["scenario"], t["seed"])]["path"])
        assert t["p2_record"]["result_sha"] == rec["result_sha"] and t["p2_record"]["schedule"] == rec["result"]["schedule"]
    # 정책 경로: 같은 PolicySpec 기본값(표준 행동 검증)·학습 없음·MenuRulePolicy
    spec = ev.policy_spec(rule_tasks[0], plan, world["rule"])
    assert spec.make.func is ev.MenuRulePolicy and spec.enforce_standard_actions is True and spec.learn is False
    # 같은 계획은 통과, 본 평가·P2-지연 폴더에는 --overwrite여도 만들지 않는다
    assert ev.create_rule_plan(world["rule"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False) == plan
    before = _tree(world["out"])
    with pytest.raises(ValueError, match="규칙 기준선이 아닌 계획"):
        ev.create_rule_plan(world["out"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False, overwrite=True)
    assert _tree(world["out"]) == before
    lag = tmp_path / "lag"
    ev.create_lagged_plan(lag, k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    with pytest.raises(ValueError, match="규칙 기준선이 아닌 계획"):
        ev.create_rule_plan(lag, k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False, overwrite=True)


def test_rule_plan_refuses_dirty_sources(world, monkeypatch):
    monkeypatch.setattr(ev, "sources_dirty", lambda: ["experiments/eval_menu_rl_s3.py"])
    with pytest.raises(ValueError, match="커밋되지 않은 변경"):
        ev.create_rule_plan(world["rule"], k15_dir=world["k15"], k14_dir=world["k14"])
    assert not (world["rule"] / ev.PLAN_JSON).exists()
    # dry-run은 쓰지 않고 계획만 보인다
    plan = ev.create_rule_plan(world["rule"], k15_dir=world["k15"], k14_dir=world["k14"], dry_run=True)
    assert len(plan["tasks"]) == 22 and not (world["rule"] / ev.PLAN_JSON).exists()


@pytest.mark.parametrize("tamper,match", [
    ("vo12_not_off", "VO12 조성"),
    ("swap_items", "결정 106 문구"),
    ("vo4_two_items", "하나가 아니다"),
])
def test_rule_references_refuse_unexpected_k15_schedules(world, monkeypatch, tamper, match):
    real = ev.lagged_references

    def fake(k15, k14):
        refs = json.loads(json.dumps(real(k15, k14)))
        for key, r in refs["records"].items():
            v, sc, e = key.split("|")
            if tamper == "vo12_not_off" and v == "beguard" and sc == "S3b" and e == "21":
                r["schedule"] = [OFF, M6, OFF]
            if tamper == "swap_items" and sc == "S3a":
                other = M2 if v == "beguard" else M6
                r["schedule"] = [other, OFF, other]
            if tamper == "vo4_two_items" and v == "original" and sc == "S3a" and e == "23":
                r["schedule"] = [M2, OFF, M6]
        return refs

    monkeypatch.setattr(ev, "lagged_references", fake)
    with pytest.raises(ValueError, match=match):
        ev.rule_references(world["k15"], world["k14"])


# ======================================================================
# 측정 때 확인 (합성 결정 행)
# ======================================================================
def _rows(scenario="S3a", on=M6, count_fn=None):
    out = []
    for n, t in enumerate(range(1_000_000, 18_000_000, 500_000)):
        c = _count(scenario, t, count_fn)
        out.append(dict(window=n + 1, start_us=t, index=0, label=ev.rule_choice(c, on), active_pedca=c))
    return out


def _rule_task(scenario="S3a", on=M6):
    return dict(kind="rule", episode_us=ev.EPISODE_US, window_us=ev.DECISION_US,
                rule=dict(count="num_active_pedca", threshold=8, on_label=on, off_label=OFF), scenario=scenario)


def test_measure_check_rejects_wrong_action_missing_count_and_count_of_decisions():
    task = _rule_task()
    rows = _rows()
    assert len(rows) == ev.DECISIONS_PER_EPISODE == 34
    ev.check_decision_rows(task, rows)  # 통과
    assert [r["label"] for r in rows if r["label"] == OFF] and rows[11]["start_us"] == 6_500_000 and rows[11]["label"] == OFF
    bad = json.loads(json.dumps(rows))
    bad[11]["label"] = M6  # 활성 12인데 켬 — 규칙 위반
    with pytest.raises(ValueError, match="규칙과 다르다"):
        ev.check_decision_rows(task, bad)
    assert ev.rule_row_problems(bad, task["rule"]) and "활성 수 12" in ev.rule_row_problems(bad, task["rule"])[0]
    bad = json.loads(json.dumps(rows))
    bad[0].pop("active_pedca")
    with pytest.raises(ValueError, match="정수가 아니다"):
        ev.check_decision_rows(task, bad)
    with pytest.raises(ValueError, match="결정 수 33"):
        ev.check_decision_rows(task, rows[:-1])
    bad = json.loads(json.dumps(rows))
    bad[0]["index"] = None
    with pytest.raises(ValueError, match="행동을 내지 않은"):
        ev.check_decision_rows(task, bad)
    # 기존 종류는 그대로(일정 정책 확인)
    sched = dict(kind="schedule", episode_us=ev.EPISODE_US, schedule=[M6, OFF, M6])
    srows = [dict(start_us=t, index=0, label=[M6, OFF, M6][min(2, t // PHASE_US)]) for t in range(1_000_000, 18_000_000, 500_000)]
    ev.check_decision_rows(sched, srows)
    srows[12]["label"] = M6
    with pytest.raises(ValueError, match="일정"):
        ev.check_decision_rows(sched, srows)


def test_decision_rows_adds_count_only_for_rule():
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    class Phase:
        label = "p1"

        def covers(self, a, b):
            return True

    decisions = [dict(window=0, start_us=0, end_us=1_000_000, decided=False, obs=None, action=None, rejection=None)]
    decisions += [dict(window=i, start_us=1_000_000 + (i - 1) * 500_000, end_us=1_500_000 + (i - 1) * 500_000, decided=True,
                       obs=dict(num_active_pedca=4 + i), action=None, rejection=None, info=None, rationale=None)
                  for i in (1, 2)]
    ep = types.SimpleNamespace(decisions=decisions, final_obs={})
    scenario = types.SimpleNamespace(phases=[Phase()])
    plain = ev.decision_rows(ep, scenario, menu)
    with_count = ev.decision_rows(ep, scenario, menu, active_pedca=True)
    assert all("active_pedca" not in r for r in plain)
    assert [r["active_pedca"] for r in with_count] == [5, 6]
    assert [{k: v for k, v in r.items() if k != "active_pedca"} for r in with_count] == plain


# ======================================================================
# 요약·audit
# ======================================================================
def _cells(s):
    return {(c["variant"], c["scenario"], c["phase"]): c for c in s["cells"]}


def test_summary_by_hand_and_audit(world):
    eval_before = _tree(world["out"] / "tasks") | {"plan.json": (world["out"] / ev.PLAN_JSON).read_bytes()}
    _run_rule(world)
    s = rr.summarize(world["rule"], eval_out=world["out"], reps=200)
    assert (_tree(world["out"] / "tasks") | {"plan.json": (world["out"] / ev.PLAN_JSON).read_bytes()}) == eval_before
    c = s["checks"]
    assert (c["first_phase"]["status"], c["first_phase"]["runs_checked"]) == ("PASS", 10)
    assert (c["rule_actions"]["status"], c["rule_actions"]["decisions_checked"]) == ("PASS", 20 * 34)
    assert (c["s3b_vs_p2"]["status"], c["s3b_vs_p2"]["runs"]) == ("identical", 10)
    assert c["predicted_schedule"]["status"] == "as predicted"
    assert {(r["first_off_us"], r["last_off_us"]) for r in c["predicted_schedule"]["rows"]} == {(6_500_000, 12_500_000)}
    assert c["observed_counts"] == dict(status="as expected", observed=[4, 12], expected=[4, 12])
    assert c["gate_identity"]["status"] == "identical"
    cells = _cells(s)
    # 칸 분류(결정 97): 보호 판 S3a 비율, S3b 전부 ms(분모 0), 원래 판 S3a 마지막 ms(관문 미충족)
    assert [cells[("beguard", "S3a", p)]["kind"] for p in rc.phase_labels("S3a")] == ["ratio"] * 3
    assert all(cells[(v, "S3b", p)]["kind"] == "ms" for v in rc.VARIANTS for p in rc.phase_labels("S3b"))
    last = cells[("original", "S3a", "p3-vo4-be12")]
    assert last["kind"] == "ms" and "capture_pct" not in last["rule"] and last["algos"]["tabq"].get("rl_capture") is None
    # 손 계산 — 보호 판 S3a 가운데 구간
    x = cells[("beguard", "S3a", "p2-vo12-be12")]
    p1, p2, ru = x["p1star_us"], x["p2_us"], x["rule_us"]
    assert ru == [a + 700 for a in p2]
    den = mean(a - b for a, b in zip(p1, p2))
    r = mean(a - b for a, b in zip(p1, ru)) / den
    assert x["rule"]["capture_pct"] == pytest.approx(100 * r)  # 평균끼리의 비
    z =[((a - c_) - r * (a - b)) / den for a, b, c_ in zip(p1, p2, ru)]
    half = 2.776 * stdev(z) / math.sqrt(5)
    ci = x["rule"]["capture_eval_interval"]
    assert (ci["low"], ci["high"], ci["df"]) == (pytest.approx(100 * (r - half)), pytest.approx(100 * (r + half)), 4)
    assert x["rule"]["minus_p2"]["mean"] == pytest.approx(700.0) and x["rule"]["minus_p2"]["half"] == pytest.approx(0.0, abs=1e-9)
    assert x["rule"]["minus_p2"]["df"] == 4
    assert x["rule"]["minus_p1star"]["mean"] == pytest.approx(mean(a - b for a, b in zip(ru, p1)))
    blk = x["algos"]["tabq"]
    rl = [bt._rl_value(dict(scenario="S3a", algo="tabq", train_seed=1, seed=e), 1) + bt.WOBBLE[e] for e in bt.SEEDS]
    pol = blk["policies"]["TabQ-s1"]
    assert pol["rl_us"] == rl
    d = [a - b for a, b in zip(rl, ru)]
    assert pol["diffs"]["rule"]["mean"] == pytest.approx(mean(d))
    assert pol["diffs"]["rule"]["half"] == pytest.approx(2.776 * stdev(d) / math.sqrt(5))
    ms = [blk["policies"][f"TabQ-s{j}"]["diffs"]["rule"]["mean"] for j in (1, 2, 3)]
    assert blk["diffs"]["rule"]["mean"] == pytest.approx(mean(ms)) and blk["diffs"]["rule"]["df"] == 2
    assert blk["diffs"]["rule"]["half"] == pytest.approx(4.303 * stdev(ms) / math.sqrt(3))
    caps = [rc.capture_pct(p1, p2, blk["policies"][f"TabQ-s{j}"]["rl_us"]) for j in (1, 2, 3)]
    assert blk["rl_capture"]["mean"] == pytest.approx(mean(caps))
    # 부트스트랩 모양: RL − 규칙 백분위 구간, 비율 없음, 칸 이름 seed
    b = blk["bootstrap"]
    assert b["reps"] == 200 and set(b["diffs"]) == {"rule"} and "capture" not in b
    assert b["seed"] == rc.boot_seed("106|beguard|S3a|p2-vo12-be12|tabq") and b["diffs"]["rule"]["low"] <= b["diffs"]["rule"]["high"]
    # S3b: 규칙 = P2 → 규칙 − P2 = 0, 비율 없음
    y = cells[("beguard", "S3b", "p2-vo12-be0")]
    assert y["rule"]["minus_p2"]["mean"] == 0.0 and "capture_pct" not in y["rule"]
    # 행동·활성 수: S3a VO12 구간은 6.0 s 결정만 켬(직전 창 활성 4) — 끔 11/12, S3b는 전부 끔, 첫 구간 활성 4만
    act = {(r["variant"], r["scenario"], r["phase"]): r["all"] for r in s["actions"]}
    assert act[("beguard", "S3a", "p2-vo12-be12")]["off_share"] == pytest.approx(11 / 12)
    assert act[("beguard", "S3b", "whole")]["off_share"] == 1.0
    cnt = {(r["variant"], r["scenario"], r["phase"]): r for r in s["counts"]}
    assert cnt[("beguard", "S3a", "p1-vo4-be12")]["counts"] == {"4": 50}
    assert cnt[("beguard", "S3a", "p3-vo4-be12")]["counts"] == {"4": 50, "12": 10}
    assert cnt[("original", "S3a", "whole")]["off_by_count"] == {"4": 0, "12": 65}
    # BE 비용(P2 be_scale 0.8 / P0 1.2 → ⚑), 묶음 완료
    be = {(r["variant"], r["scenario"], r["phase"]): r for r in s["be_cost"]}
    assert be[("beguard", "S3a", "whole")]["flag"] is True
    assert be[("beguard", "S3a", "whole")]["pct_vs_p0"] == pytest.approx(be[("beguard", "S3a", "whole")]["reference_pct_vs_p0"]["P2"])
    g = {(r["variant"], r["scenario"]): r for r in s["group_completion"]}
    assert g[("beguard", "S3b")]["diffs"]["P2"]["mean"] == 0.0
    md = (world["rule"] / "summary" / "summary.md").read_text()
    assert "판정 없음" in md and md.index("BE 보호 판(주)") < md.index("원래 판(보조)") and "미리 안다" in md
    assert (world["rule"] / "summary" / rr.CSV_RULE).is_file()
    with pytest.raises(ValueError, match="덮어쓰지"):
        rr.summarize(world["rule"], eval_out=world["out"], reps=200)
    code, rep = rr.audit(world["rule"], eval_out=world["out"])
    assert code == 0, rep["findings"]
    # 요약을 고치면 audit가 잡는다
    sj = world["rule"] / "summary" / "summary.json"
    s2 = cs.read_json(sj)
    k = next(i for i, c_ in enumerate(s2["cells"]) if (c_["variant"], c_["scenario"], c_["phase"]) == ("beguard", "S3a", "p2-vo12-be12"))
    s2["cells"][k]["rule"]["capture_pct"] += 0.5
    s2["cells"][k]["algos"]["dqn"]["diffs"]["rule"]["mean"] += 1.0
    s2["checks"]["observed_counts"]["observed"] = [4, 8, 12]
    cs.atomic_json(sj, s2)
    code, rep = rr.audit(world["rule"], eval_out=world["out"])
    assert code == 1
    assert any("규칙 포착률" in f for f in rep["findings"]) and any("RL − 규칙 t 구간" in f for f in rep["findings"])
    assert any("본 활성 수" in f for f in rep["findings"])


def test_first_phase_mismatch_is_refused(world):
    def measure(task, plan, plan_dir):
        return fake_rule_measure(task, plan, plan_dir, first_phase_shift=1.0 if task.get("seed") == 21 else 0.0)

    _run_rule(world, measure)
    with pytest.raises(ValueError, match="first_phase"):
        rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    rep = cs.read_json(world["rule"] / "summary" / "failed_checks.json")
    bad = rep["checks"]["first_phase"]["mismatches"]
    # S3a만(판 2 × seed 21) — S3b의 첫 구간 차이는 점검 ①이 아니라 보고만 점검 ③이 본다
    assert len(bad) == 2 and all(m["seed"] == 21 and m["scenario"] == "S3a" and "worst_vo_p95_us" in m["fields"] for m in bad)
    assert rep["checks"]["s3b_vs_p2"]["status"] == "differs"
    assert not (world["rule"] / "summary" / "summary.json").exists()


def test_wrong_action_in_records_is_refused(world):
    """측정 확인을 지나쳤다고 가정한 기록(낸 항목 ≠ 규칙) — 요약 점검 ②가 기록에서 다시 보고 거부한다."""
    target = ev.rule_task_id("original", "S3a", 22)

    def measure(task, plan, plan_dir):
        return fake_rule_measure(task, plan, plan_dir, wrong_at=9_000_000 if task["task_id"] == target else None)

    _run_rule(world, measure)
    with pytest.raises(ValueError, match="rule_actions"):
        rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    rep = cs.read_json(world["rule"] / "summary" / "failed_checks.json")
    (m,) = rep["checks"]["rule_actions"]["mismatches"]
    assert m["task_id"] == target and "활성 수 12" in m["problems"][0]


def test_report_only_checks_do_not_refuse(world):
    """활성 수가 예상(4·12)과 다르거나 S3b가 P2와 달라도 요약은 쓴다(보고만) — 규칙 자체는 지켜진 기록."""
    def counts(scenario, t):
        if scenario == "S3a" and t == 6_500_000:
            return 7  # 예상 끔 시각에 문턱 아래 — 규칙은 켬을 낸다
        return _count(scenario, t)

    def measure(task, plan, plan_dir):
        return fake_rule_measure(task, plan, plan_dir, count_fn=counts, s3b_shift=5.0)

    _run_rule(world, measure)
    s = rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    c = s["checks"]
    assert (c["first_phase"]["status"], c["rule_actions"]["status"]) == ("PASS", "PASS")
    assert c["observed_counts"] == dict(status="differs", observed=[4, 7, 12], expected=[4, 12])
    assert c["predicted_schedule"]["status"] == "differs"
    assert all(r["differing_decisions_us"] == [6_500_000] and r["first_off_us"] == 7_000_000 for r in c["predicted_schedule"]["rows"])
    assert c["s3b_vs_p2"]["status"] == "differs"
    code, rep = rr.audit(world["rule"], eval_out=world["out"])
    assert code == 0, rep["findings"]


def test_summary_refuses_wrong_plans_and_missing_gate(world, tmp_path):
    with pytest.raises(ValueError, match="규칙 기준선 계획"):
        rr.summarize(world["out"], eval_out=world["out"], reps=50)
    # 관문 compat 전에는 요약하지 않는다
    ev.create_rule_plan(world["rule"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    other = tmp_path / "rule2"
    w2 = dict(world, rule=other)
    _run_rule(w2)
    with pytest.raises(ValueError, match="본 평가 계획이 아니다"):
        rr.summarize(other, eval_out=other, reps=50)
    import shutil

    copy = tmp_path / "copy-k15"
    shutil.copytree(world["k15"], copy)
    with pytest.raises(ValueError, match="기준 폴더"):
        rr.summarize(other, eval_out=world["out"], k15_dir=copy, reps=50)


def test_audit_catches_tampered_record_count(world):
    """기록의 활성 수를 고쳐(규칙과 어긋나게) SHA까지 다시 맞춰도 audit가 결정 행에서 규칙을 다시 보고 잡는다."""
    _run_rule(world)
    rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    tid = ev.rule_task_id("beguard", "S3a", 20)
    path = world["rule"] / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["decisions"][12]["active_pedca"] = 4  # t = 7.0 s: 끔을 냈는데 활성 4
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.chmod(0o644)
    path.write_bytes(cs.canonical(rec))
    code, rep = rr.audit(world["rule"], eval_out=world["out"])
    assert code == 1 and any(tid in f and "규칙과 다르다" in f for f in rep["findings"]), rep["findings"]


# ======================================================================
# 적대적 검증(결정 106) — 요약이 계획 파일을 그대로 믿지 않는다
# ======================================================================
def _run_tampered(w, mutate):
    """계획을 만든 뒤 손으로 고치고(같은 폴더), 고친 계획으로 관문·규칙을 끝까지 돌린다 — 기록은 고친 계획과 자기 일관적이다."""
    out = w["rule"]
    plan = json.loads(cs.canonical(ev.create_rule_plan(out, k15_dir=w["k15"], k14_dir=w["k14"], require_clean=False)))
    mutate(plan)
    pp = out / ev.PLAN_JSON
    pp.chmod(0o644)
    pp.write_bytes(cs.canonical(plan))

    def runner(tid):
        ev.execute(pp, out, tid, measure_fn=fake_rule_measure, renice=False)
        return True

    ev.run(pp, out, subset="gate", runner=runner)
    assert ev.compat(pp, out)[0] == 0
    ev.run(pp, out, subset=ev.RULE_SUBSET, runner=runner)


def _swap_beguard_item(plan):
    plan["rule_items"]["beguard"] = M2
    for t in plan["tasks"]:
        if t["group"] == ev.RULE_SUBSET and t["variant"] == "beguard":
            t["rule"]["on_label"] = M2


def _drop_seed23(plan):
    drop = {t["task_id"] for t in plan["tasks"] if t["group"] == ev.RULE_SUBSET and t["seed"] == 23
            and (t["variant"], t["scenario"]) == ("original", "S3b")}
    plan["tasks"] = [t for t in plan["tasks"] if t["task_id"] not in drop]
    plan["subsets"][ev.RULE_SUBSET] = [i for i in plan["subsets"][ev.RULE_SUBSET] if i not in drop]


def _extra_seed18(plan):
    t = json.loads(json.dumps(next(t for t in plan["tasks"] if t["task_id"] == ev.rule_task_id("beguard", "S3a", 19))))
    t.update(task_id=ev.rule_task_id("beguard", "S3a", 18), seed=18)
    plan["tasks"].append(t)
    plan["subsets"][ev.RULE_SUBSET].append(t["task_id"])


@pytest.mark.parametrize("mutate,match", [
    (_swap_beguard_item, "켬 항목"),
    (_drop_seed23, "규칙 작업 집합"),
    (_extra_seed18, "규칙 작업 집합"),
])
def test_summary_refuses_hand_edited_rule_plan(world, mutate, match):
    """손으로 고친 계획(판 항목 뒤바꿈·seed 빠짐·seed 더함)에 자기 일관적인 기록 — 고치기 전 요약은 항목 뒤바꿈을 표로 썼고(행동 = 계획의 규칙이라
    점검 ② 통과) seed가 다르면 KeyError로 멈추거나 남는 seed를 버렸다. 이제 계획 모양 점검이 ValueError로 거부하고 표를 쓰지 않는다."""
    _run_tampered(world, mutate)
    with pytest.raises(ValueError, match=match):
        rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    assert not (world["rule"] / "summary" / "summary.json").exists()


def test_summary_records_plan_shape_check(world):
    _run_rule(world)
    s = rr.summarize(world["rule"], eval_out=world["out"], reps=50)
    assert s["checks"]["plan_shape"] == dict(status="PASS", rule_tasks=20)
