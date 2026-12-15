"""결정 166 후속 실험 (라)·(나) — `experiments/rl_capture_followup.py` 시험 (PREREG-rl-capture-followup-2026-11-26 §1·§2).

- (라) 일정: 항목 표기를 6-3 계획의 S3 상한 기록에서 읽음(사전 등록 이름과 다르면 표시), 8 일정 × seed 15 = 120, 관문 25(= seed 19–23의
  M6-d0·M6-d500·M6-d1000·P1star·P0), 결정 시각별 항목 = 결정 99 정의(t − d < 첫 결정이면 첫 구간), 관문 기준 기록(S3 상한·6-3·6-4).
- (나) 선택 규칙: 라운드 20–80만, 10행 평균, 동률이면 늦은 라운드, 빠지거나 겹친 행 거부. 체크포인트: 마지막 = 6-3 스냅샷, round_080 = final.
- 관문: 같으면 PASS, 하나라도 다르면 FAIL이고 본 실행 배정 거부, 일부 대조(compat_partial)는 배정을 열지 않음, round_080 ≠ final이면 FAIL.
- 요약: H1·H2·H3 판정 규칙을 손 계산과 맞대고, (나) 새 seed 포착률·선택 − 마지막을 손 계산과 맞댄다. 6-3·6-4 폴더는 바뀌지 않는다.
- 시뮬레이션은 넣지 않는다(합성 기록). 실제 관문 대조는 개발 기계에서 한 번 돌렸다(보고).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
from pathlib import Path
from statistics import mean, stdev

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_capture_followup as fu

PHASE_US = 6_000_000
LABELS = rc.phase_labels("S3a")
#: 합성 (라) 값(µs) — 일정마다 구간 [첫 VO4, VO12, 마지막 VO4]. seed마다 흔들림을 더한다.
MECH_BASE = {"M6-d0": (5000, 20000, 5000), "M6-d500": (5000, 26000, 5200), "M6-d1000": (5000, 30000, 5400),
             "M1-d0": (5900, 21000, 5900), "M1-d500": (5900, 22000, 6000), "M1-d1000": (5900, 23500, 6100),
             "P1star": (5900, 31000, 5900), "P0": (7600, 30300, 7700)}


def _wobble(name: str, seed: int) -> float:
    """일정·seed별 결정적 흔들림(µs) — 짝 차이의 분산이 0이 되지 않게."""
    h = hashlib.sha256(f"{name}|{seed}".encode()).digest()
    return float(h[0] % 97 - 48 + 3 * (seed % 7))


def mech_value(name: str, k: int, seed: int) -> float:
    return MECH_BASE[name][k] + _wobble(name, seed) + 11.0 * k


def mech_be(name: str, k: int, seed: int) -> int:
    scale = {"P0": 1.2, "P1star": 1.0}.get(name, 0.9)
    return int(1_000_000 * (k + 1) * scale) + 1000 * seed


# ======================================================================
# 합성 세계 — 6-3(작업 묶음 5 시험의 합성 기록) + 6-4(P2-지연) + (라)·(나)
# ======================================================================
def _lag_measure(task, plan, plan_dir):
    """6-4 합성 측정 — d = 0 관문은 본 평가 시험과 같은 결과, P2-지연은 K15 P2 기록 사본 + 구간 값만 바꿈(모든 결과 키를 갖는다)."""
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    if task["group"] == "gate":
        return bt.fake_measure(task, plan, plan_dir)
    ref = cs.read_json(ev.resolve(task["p2_record"]["path"]))["result"]
    result = json.loads(json.dumps(ref))
    for k, p in enumerate(result["phases"]):
        p["worst_vo_p95_us"] = float(p["worst_vo_p95_us"] + (0, 700, 300)[k] * task["lag_us"] / 500_000)
    rows = []
    for n, t in enumerate(range(1_000_000, 18_000_000, 500_000)):
        label = task["schedule"][ev.schedule_index(t, PHASE_US, 3, task["lag_us"])]
        it = menu.items[menu.labels.index(label)]
        rows.append(dict(window=n + 1, start_us=t, end_us=t + 500_000, phase=LABELS[min(2, t // PHASE_US)],
                         index=menu.labels.index(label), item=it.name, label=label, mode="", off=bool(it.is_off),
                         be_aifsn=it.be_aifsn, b_after=0, imputed_after=[0, 0, None]))
    result.update(task=task, window_us=500_000, window_vo_samples_1s_sha256=ref["window_vo_samples_sha256"],
                  window_vo_samples_sha256="5" * 64, decisions=rows, checks=dict(rejections=0),
                  decision_summary=ev.decision_summary(rows, LABELS, menu.names))
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in result["phases"]]
    windows = [{}] + [{"1": [1]} for _ in result["phases"]]
    return result, dict(bounds=bounds, windows=windows), {}


def _executor(plan_path, out, measure):
    def go(tid):
        ev.execute(plan_path, out, tid, measure_fn=measure, renice=False)
        return True
    return go


def _gate_copy(task, *, shift=0.0):
    """관문 작업 — 마지막 기준 기록(500 ms가 있으면 그것)의 결과를 그대로(+ `shift`를 첫 구간 p95에)."""
    ref = cs.read_json(ev.resolve(task["gate_references"][-1]["path"]))["result"]
    result = json.loads(json.dumps(ref))
    result.update(task=task, checks=dict(rejections=0))
    result.setdefault("window_vo_samples_1s_sha256", ref.get("window_vo_samples_sha256"))
    if shift:
        result["phases"][0]["worst_vo_p95_us"] += shift
    phases = result["phases"]
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    return result, dict(bounds=bounds, windows=[{}] + [{"1": [1]} for _ in phases]), {}


def mech_measure(task, plan, plan_dir, *, gate_shift=0.0):
    if task["group"] == "gate":
        return _gate_copy(task, shift=gate_shift)
    name, seed = task["schedule_name"], task["seed"]
    phases = bt._phase_rows("S3a", [0, 0, 0], 19)
    for k, p in enumerate(phases):
        p["worst_vo_p95_us"] = mech_value(name, k, seed)
        b = mech_be(name, k, seed)
        p["be_success_bytes"] = dict(sta=b - 100, ap=100, total=b)
    result = dict(task=task, phases=phases, checks=dict(rejections=0),
                  whole=dict(be_success_bytes=dict(total=sum(p["be_success_bytes"]["total"] for p in phases))))
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    return result, dict(bounds=bounds, windows=[{}] + [{"1": [1]} for _ in phases]), {}


_BT_FAKE = bt.fake_measure


def _full_rl_measure(task, plan, plan_dir):
    """6-3 합성 RL 기록에 관문 대조가 보는 절(KPI·구간 KPI·채널 기록·창 길이)을 더한다 — 실제 기록처럼."""
    result, samples, timing = _BT_FAKE(task, plan, plan_dir)
    if task["group"] != "gate":
        result = dict(result, window_us=500_000, kpi=dict(vo_samples=7, decisions=34),
                      phase_kpi={p["label"]: dict(worst_vo_p95_us=p["worst_vo_p95_us"]) for p in result["phases"]},
                      trace=dict(frames=1, by_kind={}, flag_overlapped_frames=0, digest_sha256="t" * 64),
                      window_vo_samples_sha256="r" * 64, window_vo_samples_1s_sha256="s" * 64)
    return result, samples, timing


def _tree(d: Path) -> dict:
    return {p.relative_to(d).as_posix(): cs.file_sha(p) for p in sorted(Path(d).rglob("*")) if p.is_file()}


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(fu, "tick_flags_check", lambda tasks: dict(flags=list(fu.TICK_FLAGS), all_off=True, checked={}))
    monkeypatch.setattr(bt, "fake_measure", _full_rl_measure)
    k15, k14 = bt.build_s3_dirs(tmp_path / "s3")
    out = tmp_path / "eval"
    plan = bt._make_plan(out, k15, k14)
    w = dict(k15=k15, k14=k14, out=out, plan=plan, plan_path=out / ev.PLAN_JSON)
    bt._full_run(w)
    lag = tmp_path / "lag"
    ev.create_lagged_plan(lag, k15_dir=k15, k14_dir=k14, require_clean=False)
    lp = lag / ev.PLAN_JSON
    ev.run(lp, lag, subset="gate", runner=_executor(lp, lag, _lag_measure))
    assert ev.compat(lp, lag)[0] == 0
    ev.run(lp, lag, subset=ev.LAG_SUBSET, runner=_executor(lp, lag, _lag_measure))
    w.update(lag=lag, mech=tmp_path / "mech", sel=tmp_path / "sel")
    return w


def _mech_plan(w):
    return fu.create_mechanism_plan(w["mech"], eval_dir=w["out"], lag_dir=w["lag"], require_clean=False)


def _run_mech(w, measure=mech_measure):
    _mech_plan(w)
    pp = w["mech"] / ev.PLAN_JSON
    fu.run(pp, w["mech"], subset="gate", runner=_executor(pp, w["mech"], measure))
    code, rep = fu.compat(pp, w["mech"])
    return code, rep, pp


# ======================================================================
# (라) 계획
# ======================================================================
def test_mechanism_plan_shape_items_and_gate_references(world):
    plan = _mech_plan(world)
    it = plan["items"]
    # 합성 K15: BE 보호 판 S3a P2 = [M6-be5, OFF, M6-be5], P1* = M4 → 사전 등록 이름(M6·M1)과 다르다 — 계획의 이름을 따르고 표시
    assert it["labels"] == dict(p2_on="a2_cw3-7_ds0_p4_q1_be5", p2_off="nopedca_be3", p1star="a2_cw7-7_ds0_p1_q2")
    assert it["names"] == dict(p2_on="M6-be5", p2_off="OFF", p1star="M4") and it["names_match_prereg"] is False
    tasks = plan["tasks"]
    assert len(tasks) == 120 and len({t["task_id"] for t in tasks}) == 120
    assert sorted({t["seed"] for t in tasks}) == list(range(19, 24)) + list(range(40, 50))
    gate = plan["subsets"]["gate"]
    assert len(gate) == 25 and len(plan["subsets"]["main"]) == 95
    assert {(t["schedule_name"], t["seed"]) for t in tasks if t["task_id"] in gate} == {
        (n, s) for n in fu.MECH_GATE_NAMES for s in fu.LINK_SEEDS}
    assert not set(gate) & set(plan["subsets"]["main"])
    assert len(plan["subsets"]["confirm"]) == 80 and len(plan["subsets"]["link"]) == 40
    by = {(t["schedule_name"], t["seed"]): t for t in tasks}
    m6, off, m1 = it["labels"]["p2_on"], it["labels"]["p2_off"], it["labels"]["p1star"]
    assert by[("M6-d500", 40)]["schedule"] == [m6, off, m6] and by[("M6-d500", 40)]["lag_us"] == 500_000
    assert by[("M1-d1000", 40)]["schedule"] == [m1, off, m1] and by[("M1-d1000", 40)]["lag_us"] == 1_000_000
    assert by[("P1star", 41)]["schedule"] == [m1] * 3 and by[("P0", 41)]["kind"] == "P0" and "schedule" not in by[("P0", 41)]
    assert all(t["scenario"] == "S3a" and t["window_us"] == ev.DECISION_US for t in tasks)
    # 관문 기준: M6-d0·P0 seed 19는 S3 상한 + 6-3(+6-4), d500·d1000은 6-4, P1star는 S3 상한
    refs = {t["task_id"]: [(r["mode"], r["task_id"]) for r in t["gate_references"]] for t in tasks if "gate_references" in t}
    assert [m for m, _ in refs["mech-M6-d0-S3a-s19"]] == ["s3", "rl500", "rl500"]
    assert refs["mech-M6-d0-S3a-s19"][1:] == [("rl500", ev.EVAL_GATE_P2_ID), ("rl500", ev.LAG_GATE_ID)]
    assert refs["mech-P0-S3a-s19"][1] == ("rl500", "gate-P0-S3a-s19") and len(refs["mech-P0-S3a-s20"]) == 1
    assert refs["mech-M6-d1000-S3a-s22"] == [("rl500", "lag-beguard-d1000ms-S3a-s22")]
    assert [m for m, _ in refs["mech-P1star-S3a-s21"]] == ["s3"]
    assert plan["experiment"] == ev.EXPERIMENT and plan["plan_kind"] == fu.PLAN_KIND_MECH
    assert plan["linked"]["eval_plan_sha"] == ev.plan_sha(world["plan"])


def _obs(t):
    class O:
        time_us = t
    return O()


def test_schedule_tasks_drive_the_decision99_lag_rule(world):
    """작업 dict → `policy_spec`(본 평가와 같은 경로)이 만든 정책이 결정 시각마다 내는 항목. t − d < 첫 결정(1 s)이면 첫 구간."""
    plan = _mech_plan(world)
    menu = ev.plan_menu(plan)
    by = {(t["schedule_name"], t["seed"]): t for t in plan["tasks"]}
    m1, off = plan["items"]["labels"]["p1star"], plan["items"]["labels"]["p2_off"]
    ts = list(range(1_000_000, 18_000_000, 500_000))

    def labels(name):
        pol = ev.policy_spec(by[(name, 40)], plan, world["mech"]).make()
        return {t: menu.labels[menu.index_of(pol.select(_obs(t)))] for t in ts}

    got = labels("M1-d1000")
    assert got[1_000_000] == m1  # t − d = 0 < 첫 결정 → 첫 구간
    assert [got[t] for t in (6_000_000, 6_500_000, 7_000_000)] == [m1, m1, off]
    assert [got[t] for t in (12_000_000, 12_500_000, 13_000_000)] == [off, off, m1]
    got = labels("M1-d500")
    assert [got[t] for t in (6_000_000, 6_500_000, 12_000_000, 12_500_000)] == [m1, off, off, m1]
    got = labels("M1-d0")
    assert [got[t] for t in (5_500_000, 6_000_000, 11_500_000, 12_000_000)] == [m1, off, off, m1]
    assert set(labels("P1star").values()) == {m1}
    # 항목 순서가 같은 M6 일정과 바뀌는 시각이 같다
    m6 = labels("M6-d1000")
    assert {t for t in ts if (m6[t] == off) != (labels("M1-d1000")[t] == off)} == set()
    with pytest.raises(ValueError):
        fu.mechanism_schedule("M2-d0", plan["items"])


def test_mechanism_plan_refuses_existing_result_folders_and_other_plans(world):
    for bad in (world["out"], world["lag"], world["out"] / "sub", world["k15"]):
        with pytest.raises(ValueError, match="겹친다"):
            fu.create_mechanism_plan(bad, eval_dir=world["out"], lag_dir=world["lag"], require_clean=False)
    # 6-3 계획이 있는 폴더 모양(다른 plan_kind) — --overwrite로도 옮기지 않는다
    other = world["mech"]
    cs.immutable_json(other / ev.PLAN_JSON, dict(world["plan"]))
    with pytest.raises(ValueError, match="다른 종류"):
        fu.create_mechanism_plan(other, eval_dir=world["out"], lag_dir=world["lag"], require_clean=False, overwrite=True)
    # 6-4 폴더를 6-3 자리에 주면 거부(plan_kind)
    with pytest.raises(ValueError, match="본 평가 계획이 아니다"):
        fu.create_mechanism_plan(world["sel"], eval_dir=world["lag"], lag_dir=world["lag"], require_clean=False)


def test_tick_flags_check_reads_the_real_config(monkeypatch):
    t = ev._task("x", "gate", "P0", "P0", "S3a", 40)
    got = fu.tick_flags_check([t, dict(t, scenario="S3b")])
    assert got["all_off"] and set(got["checked"]) == {"S3a", "S3b"}
    assert all(v is False for d in got["checked"].values() for v in d.values())
    real = ev.build_scenario

    def flagged(task, trace=True):
        spec, layout = real(task, trace=trace)
        from dataclasses import replace
        return replace(spec, build=lambda seed: replace(spec.build(seed), skip_stable_rx=True)), layout

    monkeypatch.setattr(ev, "build_scenario", flagged)
    with pytest.raises(ValueError, match="틱 가속"):
        fu.tick_flags_check([t])


# ======================================================================
# 관문
# ======================================================================
def test_gate_pass_unlocks_main_and_old_folders_are_untouched(world):
    before = {k: _tree(world[k]) for k in ("out", "lag", "k15", "k14")}
    _mech_plan(world)
    pp = world["mech"] / ev.PLAN_JSON
    runner = _executor(pp, world["mech"], mech_measure)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.run(pp, world["mech"], subset="main", runner=runner)
    fu.run(pp, world["mech"], subset="gate", runner=runner)
    # 일부 대조는 PARTIAL — 본 실행을 열지 않는다
    code, rep = fu.compat(pp, world["mech"], task_ids=["mech-M6-d0-S3a-s19"])
    assert code == 0 and rep["status"] == "PARTIAL-PASS" and (world["mech"] / fu.COMPAT_PARTIAL_JSON).exists()
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.run(pp, world["mech"], subset="main", runner=runner)
    code, rep = fu.compat(pp, world["mech"])
    assert code == 0 and rep["status"] == "PASS", rep
    c = {x["task_id"]: x for x in rep["comparisons"]}["mech-M6-d0-S3a-s19"]
    assert [r["mode"] for r in c["references"]] == ["s3", "rl500", "rl500"] and all(r["equal"] for r in c["references"])
    assert c["references"][1]["identical_except_task_policy"] is True
    fu.run(pp, world["mech"], subset="main", runner=runner)
    assert {k: _tree(world[k]) for k in ("out", "lag", "k15", "k14")} == before


def test_gate_mismatch_fails_and_blocks_main(world):
    def shifted(task, plan, plan_dir):
        if task["task_id"] == "mech-M6-d500-S3a-s21":
            return mech_measure(task, plan, plan_dir, gate_shift=1.0)
        return mech_measure(task, plan, plan_dir)

    code, rep, pp = _run_mech(world, shifted)
    assert code == 1 and rep["status"] == "FAIL"
    bad = [c for c in rep["comparisons"] if not c["equal"]]
    assert [c["task_id"] for c in bad] == ["mech-M6-d500-S3a-s21"]
    assert any("worst_vo_p95_us" in d["field"] for d in bad[0]["references"][0]["differences"])
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.run(pp, world["mech"], subset="main", runner=_executor(pp, world["mech"], mech_measure))
    with pytest.raises(ValueError, match="관문 compat PASS"):
        fu.summarize_mechanism(world["mech"])


def test_same_window_compare_sees_decisions_and_500ms_samples():
    base = bt._baseline_result("S3a", [5000, 20000, 5000], 19)
    ref = dict(base, window_us=500_000, window_vo_samples_1s_sha256="w" * 64, window_vo_samples_sha256="5" * 64,
               decisions=[dict(window=1, label="a")], window_bounds=[[0, 1]], group_diagnostics=None)
    for key in ("input_sha256", "epoch_payload_sha256", "event_summary", "phase_events", "config_summary", "vo_flow"):
        ref[key] = key
    assert fu.compare_same_window(dict(ref), ref) == []
    assert fu.compare_same_window(dict(ref, decisions=[dict(window=1, label="b")]), ref)
    assert fu.compare_same_window(dict(ref, window_vo_samples_sha256="6" * 64), ref)
    assert fu.compare_same_window(dict(ref, kpi=dict(ref["kpi"], decisions=18)), ref)  # 결정 수 키도(500 ms끼리)
    assert ev.gate_compare(dict(ref, kpi=dict(ref["kpi"], decisions=18)),
                           dict(ref, window_us=1_000_000, window_vo_samples_sha256="w" * 64)) == []


# ======================================================================
# (라) 요약 — 판정 규칙
# ======================================================================
def _iv(xs):
    m, sd = mean(xs), stdev(xs)
    half = 2.262 * sd / len(xs) ** 0.5
    return m, m - half, m + half


def test_t_df9_value():
    assert rc.t975(9) == 2.262


def test_h1_h2_rules():
    assert fu.h1_verdict(dict(mean=-5.0, high=-1.0))["holds"] is True
    assert fu.h1_verdict(dict(mean=-5.0, high=0.0))["holds"] is False
    assert fu.h1_verdict(dict(mean=1.0, high=3.0))["holds"] is False
    h = 1000.0
    assert fu.h2_verdict(dict(mean=250.0, high=500.0), h)["holds"] is True   # 경계 포함(≤)
    assert fu.h2_verdict(dict(mean=251.0, high=400.0), h)["holds"] is False
    assert fu.h2_verdict(dict(mean=100.0, high=501.0), h)["holds"] is False
    assert fu.h2_verdict(dict(mean=-100.0, high=100.0), h)["holds"] is True
    for bad_h in (0.0, -10.0):
        v = fu.h2_verdict(dict(mean=-100.0, high=-50.0), bad_h)
        assert v["holds"] is None and "판정 불가" in v["text"]


def test_mechanism_summary_by_hand(world):
    code, rep, pp = _run_mech(world)
    assert code == 0, rep
    fu.run(pp, world["mech"], subset="main", runner=_executor(pp, world["mech"], mech_measure))
    s = fu.summarize_mechanism(world["mech"])
    c = s["confirm"]
    assert c["seeds"] == list(range(40, 50)) and c["df"] == 9 and c["t"] == 2.262

    def col(name, k, seeds=fu.NEW_SEEDS):
        return [mech_value(name, k, e) for e in seeds]

    def d(a, b, k, seeds=fu.NEW_SEEDS):
        return [x - y for x, y in zip(col(a, k, seeds), col(b, k, seeds))]

    h = _iv(d("P1star", "M6-d0", 1))
    h1 = _iv(d("M1-d500", "M6-d500", 1))
    h2 = _iv(d("M1-d500", "M6-d0", 1))
    for got, want in ((c["h"], h), (c["H1"], h1), (c["H2"], h2)):
        assert got["mean"] == pytest.approx(want[0], abs=1e-9)
        assert (got["low"], got["high"]) == (pytest.approx(want[1], abs=1e-9), pytest.approx(want[2], abs=1e-9))
    assert c["H3"][fu.FIRST_VO4]["mean"] == pytest.approx(mean(d("M1-d0", "M6-d0", 0)))
    assert c["H3"][fu.LAST_VO4]["mean"] == pytest.approx(mean(d("M1-d0", "M6-d0", 2)))
    v = s["verdicts"]
    assert v["H1"]["holds"] is (h1[0] < 0 and h1[2] < 0)
    assert v["H2"]["holds"] is (h2[0] <= 0.25 * h[0] and h2[2] <= 0.5 * h[0])
    assert v["H1"]["holds"] is True and v["H2"]["holds"] is True  # 합성 값의 설계(M1이 늦는 동안 M6보다 덜 다친다)
    # BE: P0 대비 % = 평균끼리의 비
    p0 = [mech_be("P0", 1, e) for e in fu.NEW_SEEDS]
    m1 = [mech_be("M1-d500", 1, e) for e in fu.NEW_SEEDS]
    assert c["be_pct_vs_p0"][fu.VO12_PHASE]["M1-d500"] == pytest.approx(100 * (mean(m1) - mean(p0)) / mean(p0))
    # 연결(19–23)은 자유도 4, 판정 없음
    ln = s["link"]
    lv = ln["L_us"]
    assert ln["df"] == 4 and ln["seeds"] == list(fu.LINK_SEEDS)
    assert ln["H1"]["mean"] == pytest.approx(mean(a - b for a, b in zip(lv["M1-d500"][fu.VO12_PHASE], lv["M6-d500"][fu.VO12_PHASE])))
    # 연결 seed의 관문 일정 값 = 기준 기록(6-4 P2-지연 기록의 VO12 값)
    lag_rec = cs.read_json(world["lag"] / "tasks" / "lag-beguard-d500ms-S3a-s20.json")["result"]
    assert lv["M6-d500"][fu.VO12_PHASE][1] == lag_rec["phases"][1]["worst_vo_p95_us"]
    assert "verdicts" not in ln
    assert (world["mech"] / "summary" / "summary.md").read_text(encoding="utf-8").count("H1") >= 1


# ======================================================================
# (나) 선택 규칙
# ======================================================================
def _val_rows(values: dict, *, extra=(), drop=()):
    """values = {라운드: 평균 보상}. 10행 모두 같은 값 + 시나리오별 ±0.1(평균은 그대로)."""
    rows = []
    for rnd in range(5, 81, 5):
        for sc in fu.VALIDATION_SCENARIOS:
            for seed in fu.VALIDATION_SEEDS:
                if (rnd, sc, seed) in drop:
                    continue
                v = values.get(rnd, -3.0) + (0.1 if sc == "S3a" else -0.1)
                rows.append(dict(round=str(rnd), scenario=sc, seed=str(seed), decisions="34", mean_reward=repr(v)))
    rows += [dict(r) for r in extra]
    return rows


def test_selection_rule_ties_late_and_window():
    rows = _val_rows({10: 5.0, 35: -1.0, 60: -1.0, 80: -2.0})
    sel = fu.select_round(rows)
    assert sel["round"] == 60 and sel["ties"] == [35, 60] and sel["mean_reward"] == pytest.approx(-1.0)
    assert sel["last_mean_reward"] == pytest.approx(-2.0) and sel["decisions_per_episode"] == [34]
    assert sorted(map(int, sel["means"])) == list(range(20, 81, 5))  # 라운드 5–15는 보지 않는다(10이 가장 커도)
    assert fu.select_round(_val_rows({80: -1.0, 20: -1.0}))["round"] == 80
    assert fu.select_round(_val_rows({20: -0.5}))["round"] == 20


@pytest.mark.parametrize("kw,match", [
    (dict(drop={(45, "S3b", 27)}), "라운드 45"),
    (dict(extra=[dict(round="50", scenario="S3a", seed="24", decisions="34", mean_reward="-1")]), "겹친다"),
    (dict(extra=[dict(round="50", scenario="S3a", seed="19", decisions="34", mean_reward="-1")]), "칸 밖"),
    (dict(extra=[dict(round="85", scenario="S3a", seed="19", decisions="34", mean_reward="-1")]), None),
])
def test_selection_rule_refuses_broken_tables(kw, match):
    rows = _val_rows({}, **kw)
    if match is None:
        assert fu.select_round(rows)["round"] == 80  # 범위 밖 라운드의 행은 보지 않는다
        return
    with pytest.raises(ValueError, match=match):
        fu.select_round(rows)


def test_selection_rule_refuses_nan_and_missing_column():
    rows = _val_rows({})
    next(r for r in rows if r["round"] == "20")["mean_reward"] = "nan"
    with pytest.raises(ValueError, match="유한"):
        fu.select_round(rows)
    with pytest.raises(ValueError, match="보상 열"):
        fu.select_round([{k: v for k, v in r.items() if k != "mean_reward"} for r in _val_rows({})])


# ======================================================================
# (나) 체크포인트 — 실제 TabularQ 체크포인트(작은 것)
# ======================================================================
def _tabq_run(d: Path, seed: int, sel_round: int):
    from pedca_sim.agent import MenuQPolicy
    from pedca_sim.agent.menu import MENU_V2_BE_OFF

    (d / "checkpoints").mkdir(parents=True, exist_ok=True)
    pol = MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=-24.0,
                      seed=seed)
    pol.save(d / "checkpoints" / "round_080.json")
    shutil.copyfile(d / "checkpoints" / "round_080.json", d / "final.json")
    other = MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=-20.0,
                        seed=seed)
    if sel_round != 80:  # 80 선택이면 선택 체크포인트 = round_080 = final
        other.save(d / "checkpoints" / f"round_{sel_round:03d}.json")
    cfg = bt._train_config(seed=seed, validation=dict(episode_us=18_000_000, seeds=list(fu.VALIDATION_SEEDS),
                                                      scenarios=list(fu.VALIDATION_SCENARIOS)))
    (d / "config.json").write_text(json.dumps(cfg))
    (d / "curve.csv").write_text("round\n80\n")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["round", "scenario", "seed", "decisions", "mean_reward"], lineterminator="\n")
    w.writeheader()
    w.writerows(_val_rows({sel_round: -1.0}))
    (d / "validation.csv").write_text(buf.getvalue())


def _mini_eval_plan(root: Path, seeds_rounds):
    policies = []
    for seed, rnd in seeds_rounds:
        d = root / f"main_tabq_s{seed}"
        _tabq_run(d, seed, rnd)
        entry, _ = ev.policy_entry(d / "final.json")
        policies.append(entry)
    return dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, policies=policies, baselines={})


def test_selection_table_and_checkpoint_entries(tmp_path):
    root = tmp_path / "6-2"
    eplan = _mini_eval_plan(root, [(1, 45), (2, 80)])
    table = fu.selection_table(eplan)
    assert [(r["policy"], r["round"]) for r in table] == [("TabQ-s1", 45), ("TabQ-s2", 80)]
    assert table[0]["validation_sha256"] == cs.file_sha(root / "main_tabq_s1" / "validation.csv")
    entries, snaps, weights = fu.selected_policies(eplan, table)
    roles = {(e["name"], e["role"], e["round"]) for e in entries}
    assert roles == {("TabQ-s1", "last", 80), ("TabQ-s1-sel", "selected", 45), ("TabQ-s1-r080", "gate-round080", 80),
                     ("TabQ-s2", "last", 80), ("TabQ-s2-sel", "selected", 80)}
    by = {e["name"]: e for e in entries}
    assert by["TabQ-s1"]["snapshot_sha256"] == eplan["policies"][0]["snapshot_sha256"]
    assert by["TabQ-s1-sel"]["snapshot_sha256"] != by["TabQ-s1"]["snapshot_sha256"]  # 다른 라운드 = 다른 가중치
    assert by["TabQ-s2-sel"]["snapshot_sha256"] == by["TabQ-s2"]["snapshot_sha256"]  # 80 선택 = 마지막 정책
    assert by["TabQ-s1-sel"]["checkpoint"].endswith("checkpoints/round_045.json")
    assert all(w["equal"] for w in weights) and len(weights) == 2 and set(snaps) == set(by)
    # 체크포인트 폴더 다른 곳(--checkpoint-root) — 같은 결과
    moved = tmp_path / "elsewhere"
    shutil.copytree(root, moved)
    assert [r["round"] for r in fu.selection_table(eplan, moved)] == [45, 80]
    # 6-3 계획과 config가 다르면 거부
    (root / "main_tabq_s1" / "config.json").write_text(json.dumps(bt._train_config(seed=1, git_head="zzz",
                                                                                    validation=dict(
                                                                                        episode_us=18_000_000,
                                                                                        seeds=list(fu.VALIDATION_SEEDS),
                                                                                        scenarios=["S3a", "S3b"]))))
    with pytest.raises(ValueError, match="config SHA"):
        fu.selected_policies(eplan, table)


def test_round80_not_final_is_marked(tmp_path):
    root = tmp_path / "6-2"
    eplan = _mini_eval_plan(root, [(1, 45)])
    from pedca_sim.agent import MenuQPolicy
    from pedca_sim.agent.menu import MENU_V2_BE_OFF

    MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=-30.0,
                seed=1).save(root / "main_tabq_s1" / "checkpoints" / "round_080.json")
    _, _, weights = fu.selected_policies(eplan, fu.selection_table(eplan))
    assert weights[0]["equal"] is False


def test_selection_refuses_other_validation_seeds(tmp_path):
    root = tmp_path / "6-2"
    eplan = _mini_eval_plan(root, [(1, 45)])
    (root / "main_tabq_s1" / "config.json").write_text(json.dumps(bt._train_config(
        seed=1, validation=dict(episode_us=18_000_000, seeds=[24, 25, 26], scenarios=["S3a", "S3b"]))))
    with pytest.raises(ValueError, match="검증 seed"):
        fu.selection_table(eplan)


# ======================================================================
# (나) 끝에서 끝 — 합성 정책 항목(체크포인트 없이)
# ======================================================================
SEL_ROUND = {("tabq", 1): 45, ("tabq", 2): 80, ("tabq", 3): 60, ("dqn", 1): 80, ("dqn", 2): 25, ("dqn", 3): 70}


def _sel_entries():
    out = []
    for p in bt.POLICIES:
        key = (p["algo"], p["train_seed"])
        out.append(dict(p, role="last", round=80))
        out.append(dict(p, name=p["name"] + "-sel", role="selected", round=SEL_ROUND[key],
                        snapshot_file=f"policies/{p['name']}-sel.json"))
        if p["train_seed"] == 1:
            out.append(dict(p, name=p["name"] + "-r080", role="gate-round080", round=80,
                            snapshot_file=f"policies/{p['name']}-r080.json"))
    return out


def rl_value(policy: str, algo: str, train_seed: int, k: int, seed: int) -> float:
    """합성 RL 값 — 선택 정책은 마지막보다 VO12에서 조금 낮다(학습 seed마다 다름)."""
    p1, p2 = bt.DESIGN[("beguard", "S3a")]
    base = (p1[k] + p2[k]) / 2 + 13 * train_seed + _wobble(f"{algo}{seed}", seed)
    if policy.endswith("-sel") and k == 1:
        base -= 400 + 90 * train_seed
    return float(base)


def sel_measure(task, plan, plan_dir, *, gate_shift=0.0):
    if task["group"] == "gate":
        return _gate_copy(task, shift=gate_shift)
    fake = dict(task, seed=19 + task["seed"] % 5, algo="tabq")
    result, samples, timing = bt.fake_measure(fake, plan, plan_dir)
    result = json.loads(json.dumps(result))
    for k, p in enumerate(result["phases"]):
        p["worst_vo_p95_us"] = rl_value(task["policy"], task["algo"], task["train_seed"], k, task["seed"])
    result["task"] = task
    return result, samples, timing


def _sel_plan(w, weights):
    eplan = w["plan"]
    entries = _sel_entries()
    tasks = fu.enumerate_selected_tasks(entries, eplan, w["out"])
    groups = {g: [t["task_id"] for t in tasks if t["group"] == g] for g in fu.SEL_SUBSETS}
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=fu.PLAN_KIND_SEL, followup=fu.FOLLOWUP,
                git_commit=None, source_sha=ev.source_hashes(), design={}, baselines=dict(eplan["baselines"]),
                linked=dict(eval_dir=ev.rel(w["out"]), eval_plan_sha=ev.plan_sha(eplan)),
                tick_acceleration=dict(all_off=True), selection=[], weights_check=weights, policies=entries, tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         "main": [x for g in fu.SEL_SUBSETS for x in groups[g]], **groups, "cpython-crosscheck": []})
    fu.write_plan(w["sel"], json.loads(cs.canonical(plan)))
    return plan


def _weights(tmp: Path, same=True):
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "r.bin").write_bytes(b"w")
    (tmp / "f.bin").write_bytes(b"w" if same else b"x")
    sha_r, sha_f = cs.file_sha(tmp / "r.bin"), cs.file_sha(tmp / "f.bin")
    return [dict(policy="DQN-s1", round_checkpoint=str(tmp / "r.bin"), round_sha256=sha_r, final_checkpoint=str(tmp / "f.bin"),
                 final_sha256=sha_f, round_snapshot_sha256="a", final_snapshot_sha256="a", equal=sha_r == sha_f)]


def test_selected_tasks_counts_and_gate_references(world, tmp_path):
    plan = _sel_plan(world, _weights(tmp_path / "w"))
    n = len(bt.POLICIES)
    assert len(plan["subsets"]["gate"]) == 2
    assert len(plan["subsets"]["selected-link"]) == n * 2 * 5
    assert len(plan["subsets"]["selected-new"]) == n * 10 and len(plan["subsets"]["last-new"]) == n * 10
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    assert len(tasks) == len(plan["tasks"])
    g = tasks["gate-DQN-s1-r080-S3a-s19"]
    assert g["policy"] == "DQN-s1-r080" and g["gate_references"][0]["task_id"] == "eval-DQN-s1-S3a-s19"
    assert g["gate_references"][0]["mode"] == "rl500"
    assert {t["seed"] for t in tasks.values() if t["group"] == "selected-new"} == set(fu.NEW_SEEDS)
    assert {t["scenario"] for t in tasks.values() if t["group"] != "selected-link"} == {"S3a"}
    assert tasks["last-TabQ-s2-S3a-s44"]["policy"] == "TabQ-s2" and tasks["sel-TabQ-s2-sel-S3a-s44"]["round"] == 80


def test_selected_gate_weights_mismatch_fails(world, tmp_path):
    _sel_plan(world, _weights(tmp_path / "w", same=False))
    pp = world["sel"] / ev.PLAN_JSON
    fu.run(pp, world["sel"], subset="gate", runner=_executor(pp, world["sel"], sel_measure))
    code, rep = fu.compat(pp, world["sel"])
    assert code == 1 and rep["weights_check"]["status"] == "FAIL" and all(c["equal"] for c in rep["comparisons"])


def test_selected_summary_by_hand(world, tmp_path):
    code, rep, mp = _run_mech(world)
    assert code == 0
    fu.run(mp, world["mech"], subset="main", runner=_executor(mp, world["mech"], mech_measure))
    _sel_plan(world, _weights(tmp_path / "w"))
    pp = world["sel"] / ev.PLAN_JSON
    fu.run(pp, world["sel"], subset="gate", runner=_executor(pp, world["sel"], sel_measure))
    code, rep = fu.compat(pp, world["sel"])
    assert code == 0, rep
    fu.run(pp, world["sel"], subset="main", runner=_executor(pp, world["sel"], sel_measure))
    s = fu.summarize_selected(world["sel"], mechanism=world["mech"], reps=50)
    assert "사후" in s["posthoc"] and s["statistics"]["t"] == 4.303  # 학습 seed 3개 → 자유도 2
    cell = {c["phase"]: c for c in s["new"]["capture"]}[fu.VO12_PHASE]
    p1 = [mech_value("P1star", 1, e) for e in fu.NEW_SEEDS]
    p2 = [mech_value("M6-d0", 1, e) for e in fu.NEW_SEEDS]
    assert cell["reference_mean_us"]["P1star"] == pytest.approx(mean(p1))
    assert cell["kind"] == "ratio"
    a = cell["algos"]["dqn"]

    def rl(name, train_seed):
        return [rl_value(name, "dqn", train_seed, 1, e) for e in fu.NEW_SEEDS]

    caps = [100 * mean(x - y for x, y in zip(p1, rl("DQN-s%d-sel" % j, j))) / mean(x - y for x, y in zip(p1, p2))
            for j in (1, 2, 3)]
    assert a["selected"]["capture"]["mean"] == pytest.approx(mean(caps))
    assert a["selected"]["policies"]["DQN-s2-sel"]["capture_pct"] == pytest.approx(caps[1])
    assert a["selected"]["policies"]["DQN-s2-sel"]["diffs"]["P2"]["df"] == 9
    diffs = [mean(x - y for x, y in zip(rl("DQN-s%d-sel" % j, j), rl("DQN-s%d" % j, j))) for j in (1, 2, 3)]
    assert a["selected_minus_last"]["mean"]["mean"] == pytest.approx(mean(diffs))
    assert a["selected_minus_last"]["mean"]["mean"] == pytest.approx(-(400 + 90 * 2))
    # 짝 차이 포착률(선택 − 마지막) = 분자 차이 / 공통 분모
    capl = [100 * mean(x - y for x, y in zip(p1, rl("DQN-s%d" % j, j))) / mean(x - y for x, y in zip(p1, p2))
            for j in (1, 2, 3)]
    assert a["selected_minus_last"]["capture_pct"]["mean"] == pytest.approx(mean(c - d for c, d in zip(caps, capl)))
    # seed 19–23: 6-3 요약 함수 그대로 — 선택 정책 이름으로 rl_capture.capture_tables와 같은 값
    link = {(c["variant"], c["phase"]): c for c in s["link"]["capture"] if c["scenario"] == "S3a"}
    got = link[("beguard", fu.VO12_PHASE)]["algos"]["tabq"]["policies"]["TabQ-s1-sel"]["rl_us"]
    assert got == [rl_value("TabQ-s1-sel", "tabq", 1, 1, e) for e in fu.LINK_SEEDS]
    assert s["link"]["items_consistency"]["status"] == "PASS"
    # 같은 계획·기록이면 요약이 결정적(다시 써도 같다)
    assert fu.summarize_selected(world["sel"], mechanism=world["mech"], reps=50) == s


def test_selected_summary_refuses_other_mechanism_plan(world, tmp_path):
    code, rep, mp = _run_mech(world)
    fu.run(mp, world["mech"], subset="main", runner=_executor(mp, world["mech"], mech_measure))
    _sel_plan(world, _weights(tmp_path / "w"))
    pp = world["sel"] / ev.PLAN_JSON
    fu.run(pp, world["sel"], subset="gate", runner=_executor(pp, world["sel"], sel_measure))
    assert fu.compat(pp, world["sel"])[0] == 0
    fu.run(pp, world["sel"], subset="main", runner=_executor(pp, world["sel"], sel_measure))
    meta, values = fu.load_selected(world["sel"])
    mmeta, mvalues = fu.load_mechanism(world["mech"])
    mmeta = dict(mmeta, plan=dict(mmeta["plan"], linked=dict(mmeta["plan"]["linked"], eval_plan_sha="0" * 64)))
    with pytest.raises(ValueError, match="다른 6-3"):
        fu.build_selected_summary(meta, values, mmeta, mvalues, reps=10)


def test_commands_text_lists_the_runner_flow():
    txt = fu.commands_text(fu.PLAN_KIND_MECH, "M", eval_dir="E", lag_dir="L")
    lines = txt.splitlines()
    assert lines[0].endswith("plan-mechanism --out M --eval E --lag L")
    assert "--subset gate --workers 10 --python pypy3" in lines[1] and "compat --out M" in lines[2]
    assert "--subset main" in lines[3] and "summarize-mechanism" in lines[4]
    txt = fu.commands_text(fu.PLAN_KIND_SEL, "S", eval_dir="E", checkpoint_root="C", mechanism="M")
    assert "--checkpoint-root C" in txt and "summarize-selected --out S --mechanism M" in txt


# ======================================================================
# 틱 가속 선택(--tick-accel) — 기본 끔은 그대로, 켬은 작업 키 하나와 설정 플래그만
# ======================================================================
def _flags(cfg):
    return {f: getattr(cfg, f) for f in fu.TICK_FLAGS}


def test_build_scenario_default_path_unchanged_and_tick_accel_sets_only_the_flags():
    """`rl_capture_followup.build_scenario`: 키가 없는(또는 거짓인) 작업은 `eval_menu_rl_s3.build_scenario`의 결과를 그대로(같은 감쌈,
    같은 설정). `tick_accel`이 참이면 세 플래그만 True이고 나머지 설정은 같다. 동결 러너 파일은 고치지 않는다."""
    from dataclasses import replace

    for scenario in ("S3a", "S3b"):
        t = ev._task("x", "gate", "P0", "P0", scenario, 40)
        ref_spec, ref_layout = ev.build_scenario(t)
        spec, layout = fu.build_scenario(t)
        assert repr(spec.build) == repr(ref_spec.build) and layout == ref_layout
        assert spec.build.func is cs._screen_build  # 감쌈이 더해지지 않았다
        cfg = spec.build(40)
        assert cfg == ref_spec.build(40) and set(_flags(cfg).values()) == {False}
        on, _ = fu.build_scenario(dict(t, **{fu.TICK_ACCEL_KEY: True}))
        assert on.build.func is fu._tick_accel_build
        cfg_on = on.build(40)
        assert set(_flags(cfg_on).values()) == {True}
        assert replace(cfg_on, **{f: False for f in fu.TICK_FLAGS}) == cfg
        off_explicit, _ = fu.build_scenario(dict(t, **{fu.TICK_ACCEL_KEY: False}))
        assert off_explicit.build.func is cs._screen_build and off_explicit.build(40) == cfg


def test_frozen_runner_untouched_and_worker_patch(monkeypatch, tmp_path):
    """`eval_menu_rl_s3.py`는 동결(SHA 고정) — 이 파일이 그 파일을 고치지 않는다. 켬 워커(`task_main`)는 계획의 이 파일 SHA를 확인하고
    `ev.build_scenario`를 바꿔 끼운 뒤 그 러너의 `task_main`을 부른다. 끔 계획이면 거부한다."""
    import importlib

    frozen = importlib.import_module("test_tr38838_traffic").FROZEN_SOURCES
    assert cs.file_sha(Path(ev.__file__)) == frozen["eval_menu_rl_s3.py"]
    seen = {}

    def fake_task_main(plan_path, out, tid):
        spec, _ = ev.build_scenario(dict(ev._task("x", "gate", "P0", "P0", "S3a", 40), **{fu.TICK_ACCEL_KEY: True}))
        seen["flags"] = _flags(spec.build(40))
        return 0

    monkeypatch.setattr(ev, "task_main", fake_task_main)
    monkeypatch.setattr(ev, "build_scenario", ev.build_scenario)  # 시험 뒤 되돌림
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=fu.PLAN_KIND_MECH,
                followup_source_sha=fu.followup_source_sha(), tick_acceleration=dict(all_on=True))
    cs.immutable_json(tmp_path / "on" / ev.PLAN_JSON, plan)
    assert fu.task_main(tmp_path / "on" / ev.PLAN_JSON, tmp_path / "on", "t1") == 0
    assert set(seen["flags"].values()) == {True}
    cs.immutable_json(tmp_path / "off" / ev.PLAN_JSON, dict(plan, tick_acceleration=dict(all_off=True)))
    assert fu.task_main(tmp_path / "off" / ev.PLAN_JSON, tmp_path / "off", "t1") == 1
    assert "켬 계획 전용" in cs.read_json(tmp_path / "off" / "failures" / "t1.json")["error"]
    cs.immutable_json(tmp_path / "sha" / ev.PLAN_JSON, dict(plan, followup_source_sha={"x": "0"}))
    assert fu.task_main(tmp_path / "sha" / ev.PLAN_JSON, tmp_path / "sha", "t1") == 1


def test_run_uses_own_worker_only_for_tick_on_plans(monkeypatch, tmp_path):
    got = {}
    monkeypatch.setattr(ev, "run", lambda plan_path, out, **kw: got.setdefault(str(out), kw))
    base = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=fu.PLAN_KIND_MECH)
    cs.immutable_json(tmp_path / "off" / ev.PLAN_JSON, dict(base, tick_acceleration=dict(all_off=True)))
    cs.immutable_json(tmp_path / "on" / ev.PLAN_JSON, dict(base, tick_acceleration=dict(all_off=False, all_on=True)))
    fu.run(tmp_path / "off" / ev.PLAN_JSON, tmp_path / "off", subset="gate")
    fu.run(tmp_path / "on" / ev.PLAN_JSON, tmp_path / "on", subset="gate", python="pypy3")
    assert "runner" not in got[str(tmp_path / "off")]
    assert callable(got[str(tmp_path / "on")]["runner"])


def test_tick_flags_check_on_and_mixed_refused():
    t = ev._task("x", "gate", "P0", "P0", "S3a", 40)
    on = fu.with_tick_accel([t, dict(t, scenario="S3b")])
    got = fu.tick_flags_check(on)
    assert got["all_on"] is True and got["all_off"] is False and got["task_key"] == fu.TICK_ACCEL_KEY
    assert all(d == dict(schedule_traffic=True, skip_stable_rx=True, jump_mac_events=True, fast_topology=True)
               for d in got["checked"].values())
    with pytest.raises(ValueError, match="섞였다"):
        fu.tick_flags_check([t, on[0]])


def test_plans_off_unchanged_on_adds_only_the_task_key(world):
    off = fu.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                   dry_run=True)
    default = fu.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                       dry_run=True, tick_accel=False)
    assert cs.canonical(off) == cs.canonical(default)
    assert not any(fu.TICK_ACCEL_KEY in t for t in off["tasks"])
    on = fu.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                  dry_run=True, tick_accel=True)
    assert all(t[fu.TICK_ACCEL_KEY] is True for t in on["tasks"])
    assert [{k: v for k, v in t.items() if k != fu.TICK_ACCEL_KEY} for t in on["tasks"]] == off["tasks"]
    assert {k for k in on if on[k] != off[k]} <= {"tasks", "tick_acceleration"}
    # 켬 계획과 끔 계획은 다른 계획 — 같은 폴더에 덮어쓰지 않는다
    fu.write_plan(world["mech"], json.loads(cs.canonical(off)))
    with pytest.raises(ValueError, match="다른 계획"):
        fu.write_plan(world["mech"], json.loads(cs.canonical(on)))
    assert "--tick-accel" in fu.commands_text(fu.PLAN_KIND_MECH, "M", eval_dir="E", lag_dir="L", tick_accel=True)
    assert "--tick-accel" not in fu.commands_text(fu.PLAN_KIND_MECH, "M", eval_dir="E", lag_dir="L")
