"""결정 99 — 늦게 따라가는 오라클 P2-지연(`eval_menu_rl_s3.py plan-lagged`)과 포착률 분해 요약(`rl_lag_capture.py`) 시험.

- 일정 함수: 경계(6·12 s), d = 0.5·1.0 s, t − d < 0이면 첫 구간, d = 0이면 관문 P2의 옛 식과 격자 전체에서 같음.
- 같은 코드 경로: d = 0 작업과 본 평가 관문 P2 작업이 같은 클래스·같은 인자(lag_us = 0)의 정책을 만들고 결정마다 같은 항목을 낸다.
- 계획: 관문 1 + S3a × 판 2 × d 2 × seed 5, S3b 해당 없음(K15 P2 일정이 바뀌지 않음), 일정 = K15 P2 기록, 본 평가 계획·기록 불변.
- 요약(합성 기록, 손 계산): 전환 지연 효과·지연 일정 대비 RL 차이·지연 일정 기준 포착률·기존 포착률, 분모 ≤ 0 → ms, 공통 열 부트스트랩(P2-지연 포함,
  본 평가 요약 함수와 비트 동일), 항등식·첫 구간 일치·d = 0 바이트 동일 점검, audit PASS·요약을 고치면 FAIL.
- 실제 시뮬레이션은 넣지 않는다(18 s 실행) — 로컬 실제 대조는 DESIGN-agent-policy §7.19에 기록.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import mean, stdev

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_lag_capture as lc

PHASE_US = 6_000_000
#: 합성 P2-지연 값: 구간별 K15 P2 값에 더하는 µs (첫 구간은 0 — 첫 구간 일치).
BUMP = {500_000: (0, 400, 250), 1_000_000: (0, 900, 600)}


# ======================================================================
# 일정 함수·정책
# ======================================================================
def test_schedule_index_boundaries_and_first_phase():
    f = ev.schedule_index
    assert [f(t, PHASE_US, 3, 500_000) for t in (5_500_000, 6_000_000, 6_500_000)] == [0, 0, 1]
    assert [f(t, PHASE_US, 3, 1_000_000) for t in (6_000_000, 6_500_000, 7_000_000)] == [0, 0, 1]
    assert [f(t, PHASE_US, 3, 500_000) for t in (12_000_000, 12_500_000)] == [1, 2]
    assert [f(t, PHASE_US, 3, 1_000_000) for t in (12_000_000, 12_500_000, 13_000_000)] == [1, 1, 2]
    # t − d < 0 → 첫 구간, 마지막 구간 뒤 → 마지막 항목
    assert f(200_000, PHASE_US, 3, 500_000) == 0 and f(1_000_000, PHASE_US, 3, 1_000_000) == 0
    assert f(25_000_000, PHASE_US, 3, 500_000) == 2
    # d = 0: 관문 P2의 옛 식과 격자 전체에서 같다
    for t in range(0, 20_000_001, 250_000):
        assert f(t, PHASE_US, 3, 0) == min(2, t // PHASE_US)
    with pytest.raises(ValueError):
        ev.MenuSchedulePolicy(("nopedca_be3",) * 3, PHASE_US, lag_us=-1)


class _Obs:
    def __init__(self, t):
        self.time_us = t


def test_lagged_policy_switch_times():
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    sched = ("a2_cw3-7_ds0_p4_q1_be5", "nopedca_be3", "a2_cw3-7_ds0_p4_q1_be5")
    ts = list(range(1_000_000, 18_000_000, 500_000))
    for lag, late in ((500_000, {6_000_000, 12_000_000}), (1_000_000, {6_000_000, 6_500_000, 12_000_000, 12_500_000})):
        pol = ev.MenuSchedulePolicy(sched, PHASE_US, lag_us=lag)
        ref = ev.MenuSchedulePolicy(sched, PHASE_US)
        diff = {t for t in ts if pol.select(_Obs(t)) != ref.select(_Obs(t))}
        assert diff == late
        assert pol.select(_Obs(6_000_000)) == menu["M6-be5"] and pol.select(_Obs(12_000_000)) == menu["OFF"]
    # S3b의 P2(전 구간 끔): 늦춰도 모든 결정이 같다 — '해당 없음'
    off = ("nopedca_be3",) * 3
    assert all(ev.MenuSchedulePolicy(off, PHASE_US, lag_us=1_000_000).select(_Obs(t))
               == ev.MenuSchedulePolicy(off, PHASE_US).select(_Obs(t)) for t in ts)


# ======================================================================
# 합성 세계 — 본 평가(작업 묶음 5 시험의 합성 기록) + P2-지연
# ======================================================================
@pytest.fixture()
def world(tmp_path):
    k15, k14 = bt.build_s3_dirs(tmp_path / "s3")
    out = tmp_path / "eval"
    plan = bt._make_plan(out, k15, k14)
    w = dict(k15=k15, k14=k14, out=out, plan=plan, plan_path=out / ev.PLAN_JSON)
    bt._full_run(w)
    rc.summarize(out, k15_dir=k15, k14_dir=k14, reps=200)
    w["lag"] = tmp_path / "lag"
    return w


def fake_lag_measure(task, plan, plan_dir, *, bump=BUMP, first_phase_shift=0.0, gate_kpi_shift=0):
    """시험용 측정 — d = 0 관문은 본 평가 시험과 같은 결과(기준 기록 그대로), P2-지연은 K15 P2 기록 + 구간별 BUMP."""
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    if task["group"] == "gate":
        result, samples, timing = bt.fake_measure(task, plan, plan_dir)
        if gate_kpi_shift:
            result = json.loads(json.dumps(result))
            result["kpi"]["decisions"] += gate_kpi_shift  # compat이 보지 않는 키 — d = 0 바이트 동일 점검만 잡는다
        return result, samples, timing
    ref = cs.read_json(ev.resolve(task["p2_record"]["path"]))["result"]
    phases = json.loads(json.dumps(ref["phases"]))
    for k, p in enumerate(phases):
        p["worst_vo_p95_us"] = float(p["worst_vo_p95_us"] + bump[task["lag_us"]][k] + (first_phase_shift if k == 0 else 0))
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    windows = [{}] + [{str(i): [int(p["worst_vo_p95_us"])] if i == 1 else [1] for i in p["kpi_sta_ids"]} for p in phases]
    rows = []
    for n, t in enumerate(range(1_000_000, 18_000_000, 500_000)):
        k = min(2, t // PHASE_US)
        label = task["schedule"][ev.schedule_index(t, PHASE_US, 3, task["lag_us"])]
        idx = menu.labels.index(label)
        it = menu.items[idx]
        rows.append(dict(window=n + 1, start_us=t, end_us=t + 500_000, phase=rc.phase_labels(task["scenario"])[k],
                         index=idx, item=it.name, label=label, mode="", off=bool(it.is_off), be_aifsn=it.be_aifsn,
                         b_after=0, imputed_after=[0, 0, None]))
    result = dict(task=task, fingerprint="e" * 64, phases=phases, phase_kpi=ref["phase_kpi"],
                  whole=dict(be_success_bytes=dict(total=sum(p["be_success_bytes"]["total"] for p in phases))),
                  decisions=rows, decision_summary=ev.decision_summary(rows, rc.phase_labels(task["scenario"]), menu.names),
                  checks=dict(rejections=0))
    return result, dict(bounds=bounds, windows=windows), {}


def _run_lag(w, measure=fake_lag_measure):
    lag = w["lag"]
    plan = ev.create_lagged_plan(lag, k15_dir=w["k15"], k14_dir=w["k14"], require_clean=False)
    pp = lag / ev.PLAN_JSON

    def runner(tid):
        ev.execute(pp, lag, tid, measure_fn=measure, renice=False)
        return True

    with pytest.raises(ValueError, match="관문 compat PASS"):
        ev.run(pp, lag, subset=ev.LAG_SUBSET, runner=runner)
    ev.run(pp, lag, subset="gate", runner=runner)
    assert ev.compat(pp, lag)[0] == 0
    ev.run(pp, lag, subset=ev.LAG_SUBSET, runner=runner)
    return json.loads(cs.canonical(plan))


def _tree(d: Path) -> dict:
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_lagged_plan_shape_and_s3b_not_applicable(world):
    plan = ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    assert plan["plan_kind"] == ev.PLAN_KIND_LAGGED and plan["design"]["decisions"] == ["99"]
    assert plan["subsets"]["gate"] == [ev.LAG_GATE_ID] and len(plan["subsets"][ev.LAG_SUBSET]) == 20
    assert plan["applicable"] == {"beguard|S3a": True, "beguard|S3b": False, "original|S3a": True, "original|S3b": False}
    assert {(x["variant"], x["scenario"]) for x in plan["not_applicable"]} == {("beguard", "S3b"), ("original", "S3b")}
    lag_tasks = [t for t in plan["tasks"] if t["group"] == ev.LAG_SUBSET]
    assert {t["scenario"] for t in lag_tasks} == {"S3a"}
    assert {(t["variant"], t["lag_us"]) for t in lag_tasks} == {(v, d) for v in ("beguard", "original") for d in ev.LAG_US}
    index = ev.baseline_index(world["k15"], world["k14"])
    for t in lag_tasks:
        rec = cs.read_json(index[(t["variant"], "P2", "S3a", t["seed"])]["path"])
        assert t["schedule"] == rec["result"]["schedule"] and t["p2_record"]["result_sha"] == rec["result_sha"]
        assert (t["kind"], t["window_us"], t["episode_us"]) == ("schedule", ev.DECISION_US, ev.EPISODE_US)
    gate = plan["tasks"][0]
    assert (gate["lag_us"], gate["variant"], gate["seed"], gate["policy"]) == (0, "beguard", 19, "P2-beguard")
    assert gate["reference"]["task_id"] == index[("beguard", "P2", "S3a", 19)]["task_id"]
    # 같은 계획은 통과, 본 평가 폴더에 만들면 거부(다른 계획 — 덮어쓰지 않는다)
    assert ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False) == plan
    with pytest.raises(ValueError, match="P2-지연이 아닌 계획"):
        ev.create_lagged_plan(world["out"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    # 본 평가 계획 생성은 그대로(작업에 lag 키 없음)
    assert all("lag_us" not in t for t in world["plan"]["tasks"])


def test_d0_task_uses_the_gate_p2_code_path(world):
    plan = ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    main_gate = next(t for t in world["plan"]["tasks"] if t["task_id"] == ev.EVAL_GATE_P2_ID)
    d0 = next(t for t in plan["tasks"] if t["task_id"] == ev.LAG_GATE_ID)
    a = ev.policy_spec(main_gate, world["plan"], world["out"])
    b = ev.policy_spec(d0, plan, world["lag"])
    assert (a.name, a.learn, a.enforce_standard_actions) == (b.name, b.learn, b.enforce_standard_actions)
    fa, fb = a.make, b.make
    assert fa.func is fb.func is ev.MenuSchedulePolicy and fa.args == fb.args and fa.keywords == fb.keywords == {"lag_us": 0, "menu_name": "v2-be-off"}
    pa, pb = fa(), fb()
    assert all(pa.select(_Obs(t)) == pb.select(_Obs(t)) for t in range(0, 18_000_000, 500_000))
    # 작업 자체도 task_id·lag_us·reference만 다르다(같은 시나리오·seed·일정·창)
    diff = {k for k in set(main_gate) | set(d0) if main_gate.get(k) != d0.get(k)}
    assert diff == {"task_id", "lag_us"}


def _hand(world, s):
    return {(c["variant"], c["lag_us"], c["phase"]): c for c in s["cells"]}


def test_summary_formulas_by_hand_and_audit(world):
    before = _tree(world["out"] / "tasks") | {"plan.json": (world["out"] / ev.PLAN_JSON).read_bytes()}
    _run_lag(world)
    s = lc.summarize(world["lag"], eval_out=world["out"], reps=200)
    # 본 평가 계획·기록 불변
    assert (_tree(world["out"] / "tasks") | {"plan.json": (world["out"] / ev.PLAN_JSON).read_bytes()}) == before
    c = s["checks"]
    assert (c["d0_identity"]["status"], c["first_phase"]["status"], c["identity"]["status"], c["eval_summary"]["status"]) \
        == ("PASS", "PASS", "PASS", "PASS")
    assert c["first_phase"]["runs_checked"] == 20 and c["eval_summary"]["bootstrap_compared"] is True
    cells = _hand(world, s)
    assert set(cells) == {(v, d, p) for v in ("beguard", "original") for d in ev.LAG_US for p in rc.phase_labels("S3a")}
    # 손 계산 — BE 보호 판 가운데 구간 d = 0.5 s, TabQ
    x = cells[("beguard", 500_000, "p2-vo12-be12")]
    p1, p2, pl = x["p1star_us"], x["p2_us"], x["p2lag_us"]
    assert pl == [a + 400 for a in p2]
    assert x["switch_delay_effect"]["mean"] == pytest.approx(400.0) and x["switch_delay_effect"]["half"] == pytest.approx(0.0, abs=1e-9)
    blk = x["algos"]["tabq"]
    rl = [bt._rl_value(dict(scenario="S3a", algo="tabq", train_seed=1, seed=e), 1) + bt.WOBBLE[e] for e in bt.SEEDS]
    pol = blk["policies"]["TabQ-s1"]
    assert pol["rl_us"] == rl
    assert pol["rl_minus_delayed"]["mean"] == pytest.approx(mean(a - b for a, b in zip(rl, pl)))
    assert pol["total"]["mean"] == pytest.approx(400.0 + pol["rl_minus_delayed"]["mean"])  # 항등식
    want = 100 * mean(a - b for a, b in zip(p1, rl)) / mean(a - b for a, b in zip(p1, pl))
    assert pol["capture_vs_delayed_pct"] == pytest.approx(want)
    assert pol["existing_pct"] == pytest.approx(100 * mean(a - b for a, b in zip(p1, rl)) / mean(a - b for a, b in zip(p1, p2)))
    r = want / 100
    den = mean(a - b for a, b in zip(p1, pl))
    z = [((a - y) - r * (a - b)) / den for a, y, b in zip(p1, rl, pl)]
    assert pol["capture_vs_delayed_eval_interval"]["high"] == pytest.approx(100 * (r + 2.776 * stdev(z) / math.sqrt(5)))
    caps = [blk["policies"][f"TabQ-s{j}"]["capture_vs_delayed_pct"] for j in (1, 2, 3)]
    assert blk["capture_vs_delayed"]["mean"] == pytest.approx(mean(caps))
    assert blk["capture_vs_delayed"]["half"] == pytest.approx(4.303 * stdev(caps) / math.sqrt(3))
    learns = [blk["policies"][f"TabQ-s{j}"]["rl_minus_delayed"]["mean"] for j in (1, 2, 3)]
    assert blk["rl_minus_delayed"]["half"] == pytest.approx(4.303 * stdev(learns) / math.sqrt(3))
    # 반응형 분모 ≤ 0 → ms만(원래 판 마지막 구간: P1* − P2 = +230 µs, P2-지연 +250 µs) — 기존 칸은 관문 미충족 ms
    y = cells[("original", 500_000, "p3-vo4-be12")]
    assert y["denominator_lag"]["mean_us"] < 0 and y["capture_vs_delayed_kind"] == "ms" and y["existing_kind"] == "ms"
    assert y["algos"]["dqn"]["capture_vs_delayed"] is None and "capture_vs_delayed_pct" not in y["algos"]["dqn"]["policies"]["DQN-s1"]
    assert y["algos"]["dqn"]["bootstrap"]["capture_vs_delayed"] is None
    # 두 d를 나란히(같은 판·구간), 음수 값도 그대로 — 첫 구간은 전환 지연 효과 0
    assert cells[("beguard", 1_000_000, "p1-vo4-be12")]["switch_delay_effect"]["mean"] == 0.0
    md = (world["lag"] / "summary" / "summary.md").read_text()
    assert "상한이 아니다" in md and "순수 학습 실패" in md and "끝점끼리는 더하지 않는다" in md
    assert md.index("BE 보호 판(주)") < md.index("원래 판(보조)") and "해당 없음: beguard S3b" in md
    # 덮어쓰기 금지
    with pytest.raises(ValueError, match="덮어쓰지"):
        lc.summarize(world["lag"], eval_out=world["out"], reps=200)
    code, rep = lc.audit(world["lag"], eval_out=world["out"])
    assert code == 0, rep["findings"]
    # 요약을 고치면 audit가 잡는다
    sj = world["lag"] / "summary" / "summary.json"
    s2 = cs.read_json(sj)
    k = next(i for i, c in enumerate(s2["cells"]) if c["variant"] == "beguard" and c["phase"] == "p2-vo12-be12")
    s2["cells"][k]["switch_delay_effect"]["mean"] += 1.0
    s2["cells"][k]["algos"]["dqn"]["policies"]["DQN-s2"]["capture_vs_delayed_pct"] += 0.5
    s2["not_applicable"] = []
    cs.atomic_json(sj, s2)
    code, rep = lc.audit(world["lag"], eval_out=world["out"])
    assert code == 1
    assert any("전환 지연 효과" in f for f in rep["findings"]) and any("capture_vs_delayed" in f for f in rep["findings"])
    assert any("해당 없음" in f for f in rep["findings"])


def test_bootstrap_common_columns_include_p2lag():
    p2 = [3.0, 9.0, 1.0, 7.0, 5.0]
    p1 = [x + 4.0 for x in p2]
    pl = [x + 1.5 for x in p2]
    rows = [list(pl), list(pl), list(pl)]
    b = lc.bootstrap_lag(rows, p1, p2, pl, reps=400, seed=5)
    # 공통 열이면 모든 반복에서 전환 지연 효과 = 1.5, 지연 일정 대비 RL 차이 = 0, 지연 일정 기준 포착률 = 100 %, 기존 포착률 = 100 × 2.5 / 4
    assert (b["switch_delay_effect"]["low"], b["switch_delay_effect"]["high"]) == (pytest.approx(1.5), pytest.approx(1.5))
    assert b["diffs"]["P2lag"]["low"] == pytest.approx(0.0, abs=1e-12) and b["diffs"]["P2lag"]["high"] == pytest.approx(0.0, abs=1e-12)
    assert b["capture_vs_delayed"]["low"] == pytest.approx(100.0) and b["capture_vs_delayed"]["high"] == pytest.approx(100.0)
    assert b["existing_capture"]["low"] == pytest.approx(62.5) and b["existing_capture"]["high"] == pytest.approx(62.5)
    assert b["denominator_lag"]["min"] == pytest.approx(2.5)
    # 본 평가 요약 함수와 같은 반복 — RL − P1*·RL − P2·기존 포착률이 비트까지 같다
    rows2 = [[x + d for x in p2] for d in (0.0, 1.0, 2.5)]
    mine = lc.bootstrap_lag(rows2, p1, p2, pl, reps=300, seed=11)
    theirs = rc.bootstrap_two_way(rows2, {"P1star": p1, "P2": p2}, reps=300, seed=11)
    assert mine["diffs"]["P1star"] == theirs["diffs"]["P1star"] and mine["diffs"]["P2"] == theirs["diffs"]["P2"]
    assert mine["existing_capture"] == theirs["capture"] and mine["denominator"] == theirs["denominator"]
    # 반응형 분모가 반복에 따라 부호가 바뀌면 비율 구간 없음
    bad = lc.bootstrap_lag(rows2, p1, p2, [9.0, 1.0, 9.0, 1.0, 9.0], reps=300, seed=3)
    assert bad["capture_vs_delayed"] is None and bad["denominator_lag"]["nonpositive_reps"] > 0


def test_identity_residuals():
    assert lc.identity_residuals([5.0, 7.5], [1.0, 2.0], [3.25, 2.5]) == [0.0, 0.0]


def test_first_phase_mismatch_is_refused(world):
    def measure(task, plan, plan_dir):
        return fake_lag_measure(task, plan, plan_dir, first_phase_shift=1.0 if task.get("seed") == 21 else 0.0)

    _run_lag(world, measure)
    with pytest.raises(ValueError, match="first_phase"):
        lc.summarize(world["lag"], eval_out=world["out"], reps=50)
    rep = cs.read_json(world["lag"] / "summary" / "failed_checks.json")
    bad = rep["checks"]["first_phase"]["mismatches"]
    assert len(bad) == 4 and all(m["seed"] == 21 and "worst_vo_p95_us" in m["fields"] for m in bad)
    assert not (world["lag"] / "summary" / "summary.json").exists()


def test_d0_not_byte_identical_is_refused(world):
    def measure(task, plan, plan_dir):
        return fake_lag_measure(task, plan, plan_dir, gate_kpi_shift=1)

    _run_lag(world, measure)  # compat은 결정 수 키를 보지 않아 PASS
    with pytest.raises(ValueError, match="d0_identity"):
        lc.summarize(world["lag"], eval_out=world["out"], reps=50)


def test_summary_refuses_main_plan_and_other_baselines(world, tmp_path):
    with pytest.raises(ValueError, match="P2-지연 계획"):
        lc.summarize(world["out"], eval_out=world["out"], reps=50)
    _run_lag(world)
    with pytest.raises(ValueError, match="본 평가 계획이 아니다"):
        lc.summarize(world["lag"], eval_out=world["lag"], reps=50)
    other = tmp_path / "copy-k15"
    import shutil

    shutil.copytree(world["k15"], other)
    with pytest.raises(ValueError, match="기준 폴더"):
        lc.summarize(world["lag"], eval_out=world["out"], k15_dir=other, reps=50)


# ======================================================================
# 적대적 검증(2026-11-09) — 평균 수준 항등식, audit의 기준 기록 지도 독립성
# ======================================================================
def test_mean_level_identity_every_cell(world):
    """seed별 항등식(대수적으로 자명)에 더해, 표에 실리는 평균에서도 총차 = 전환 지연 효과 + 지연 일정 대비 RL 차이(정책별·알고리즘별)."""
    _run_lag(world)
    s = lc.summarize(world["lag"], eval_out=world["out"], reps=50)
    n = 0
    for c in s["cells"]:
        sde = c["switch_delay_effect"]["mean"]
        for blk in c["algos"].values():
            for pol in blk["policies"].values():
                assert pol["total"]["mean"] == pytest.approx(sde + pol["rl_minus_delayed"]["mean"], abs=1e-6)
                n += 1
            assert blk["total"]["mean"] == pytest.approx(sde + blk["rl_minus_delayed"]["mean"], abs=1e-6)
    assert n == 12 * 6  # 칸 12(판 2 × d 2 × 구간 3) × 정책 6


def test_audit_catches_swapped_baseline_record_map(world, monkeypatch):
    """요약 코드의 기준 기록 지도가 판을 뒤바꿔도(요약 안에서는 일관되게) audit가 K15 items.csv와 맞대어 잡는다 — audit는 summary의 지도를
    그대로 믿지 않는다. (요약 쪽 `check_items`도 무력화해 '요약 코드가 틀린' 경우를 흉내 낸다.)"""
    _run_lag(world)
    real_index = ev.baseline_index

    def swapped(k15, k14):
        idx = dict(real_index(k15, k14))
        for e in ev.EVAL_SEEDS:
            a, b = ("beguard", "P1star", "S3a", e), ("original", "P1star", "S3a", e)
            idx[a], idx[b] = idx[b], idx[a]
        return idx

    monkeypatch.setattr(ev, "baseline_index", swapped)
    monkeypatch.setattr(rc, "check_items", lambda base: dict(status="PASS", cells_checked=0))
    monkeypatch.setattr(lc, "eval_summary_check", lambda *a, **k: dict(status="absent"))
    lc.summarize(world["lag"], eval_out=world["out"], reps=50)
    monkeypatch.undo()
    code, rep = lc.audit(world["lag"], eval_out=world["out"])
    assert code == 1 and any("K15 items.csv" in f for f in rep["findings"]), rep["findings"]


def test_lagged_plan_never_supersedes_the_main_evaluation(world):
    """`plan-lagged --out <본 평가 폴더> --overwrite`(오타)가 본 평가 계획·기록·요약을 superseded/로 옮기지 않는다."""
    before = _tree(world["out"])
    with pytest.raises(ValueError, match="P2-지연이 아닌 계획"):
        ev.create_lagged_plan(world["out"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False, overwrite=True)
    assert _tree(world["out"]) == before and not (world["out"] / "superseded").exists()
    # P2-지연 폴더끼리는 종전대로 --overwrite면 옛 내용을 옮긴다
    ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    plan = cs.read_json(world["lag"] / ev.PLAN_JSON)
    plan["git_commit"] = "0" * 40
    (world["lag"] / ev.PLAN_JSON).unlink()
    cs.immutable_json(world["lag"] / ev.PLAN_JSON, plan)
    with pytest.raises(ValueError, match="다른 계획"):
        ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False)
    ev.create_lagged_plan(world["lag"], k15_dir=world["k15"], k14_dir=world["k14"], require_clean=False, overwrite=True)
    assert len(list((world["lag"] / "superseded").iterdir())) == 1


def test_sources_dirty_keeps_the_first_file_name(monkeypatch):
    """`git status --porcelain`의 첫 줄이 공백으로 시작해도(수정만 된 파일) 파일명 첫 글자를 자르지 않는다(표시 버그)."""
    import types

    out = " M experiments/burst_spread.py\n M pedca_sim/agent/menu.py\n?? experiments/new.py\n"
    monkeypatch.setattr(ev.subprocess, "run",
                        lambda *a, **k: types.SimpleNamespace(stdout=out.encode(), returncode=0))
    assert ev.sources_dirty() == ["experiments/burst_spread.py", "pedca_sim/agent/menu.py", "experiments/new.py"]
