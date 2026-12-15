"""RL 작업 묶음 5 — S3 평가 러너(`experiments/eval_menu_rl_s3.py`)와 포착률 요약(`experiments/rl_capture.py`) 시험 (결정 97·98).

- 통계: 포착률 = 평균끼리의 비(seed별 비의 평균이 아님), 분모 0·관문 미충족 칸의 ms 전환, t 구간(자유도 2·4), 선형화 구간,
  이원 부트스트랩의 공통 열(결정적 seed).
- 러너: 정책 로딩·env·학습 설정 불일치 거부, 재시작 건너뛰기, 덮어쓰기 금지, 관문 compat 실패면 본 평가 거부, 관문 대조.
- 끝에서 끝: 합성 S3 기록(K15·K14 폴더 모양) + 합성 RL 기록으로 summarize → audit PASS, 요약을 고치면 audit FAIL.
- 실제 시뮬레이션: 짧은 시간 축(시험 전용 축소)으로 RL 경로 하나를 돌려 기록 모양·결정 요약을 확인한다. 실제 관문 대조(18 s)는
  experiments/README 명령으로 돌린다(이 시험에 넣지 않는다 — 18 s 실행).
"""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
import random
from statistics import mean, stdev

import pytest

from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc


# ======================================================================
# 통계 — 손 계산
# ======================================================================
P1 = [10.0, 12.0, 14.0, 16.0, 18.0]
P2 = [5.0, 6.0, 7.0, 8.0, 9.0]
RL = [7.0, 9.0, 8.0, 10.0, 11.0]


def test_capture_is_ratio_of_means_not_mean_of_ratios():
    # 분자 평균 = mean(3, 3, 6, 6, 7) = 5, 분모 평균 = mean(5, 6, 7, 8, 9) = 7
    assert rc.capture_pct(P1, P2, RL) == pytest.approx(100 * 5 / 7)
    per_seed = mean((a - c) / (a - b) for a, b, c in zip(P1, P2, RL)) * 100
    assert abs(rc.capture_pct(P1, P2, RL) - per_seed) > 1.0
    # 0 % 미만·100 % 초과도 그대로
    assert rc.capture_pct(P1, P2, [x + 20 for x in P1]) == pytest.approx(-100 * 20 / 7)
    assert rc.capture_pct(P1, P2, [x - 1 for x in P2]) == pytest.approx(100 * 8 / 7)
    # 분모 ≤ 0 → None
    assert rc.capture_pct(P2, P2, RL) is None
    assert rc.capture_pct(P2, P1, RL) is None


def test_t_intervals_df2_df4():
    a = rc.t_interval([1.0, 2.0, 3.0], 2)
    assert (a["mean"], a["sd"]) == (2.0, 1.0)
    assert a["half"] == pytest.approx(4.303 / math.sqrt(3))
    b = rc.t_interval([1.0, 2.0, 3.0, 4.0, 5.0], 4)
    assert b["half"] == pytest.approx(2.776 * stdev([1, 2, 3, 4, 5]) / math.sqrt(5))
    assert b["low"] == pytest.approx(3 - b["half"])
    with pytest.raises(ValueError):
        rc.t_interval([1.0, 2.0, 3.0], 4)


def test_capture_eval_interval_linearized():
    ci = rc.capture_eval_interval(P1, P2, RL)
    r = 5 / 7
    z = [((p - x) - r * (p - q)) / 7 for p, q, x in zip(P1, P2, RL)]
    half = 2.776 * stdev(z) / math.sqrt(5)
    assert ci["pct"] == pytest.approx(100 * r)
    assert (ci["low"], ci["high"]) == (pytest.approx(100 * (r - half)), pytest.approx(100 * (r + half)))
    assert rc.capture_eval_interval(P2, P2, RL) is None


def test_bootstrap_common_columns_and_determinism():
    # P1* = P2 + 4 (열마다 같은 차이): 공통 열이면 모든 반복의 분모가 정확히 4. RL = P2(열마다)면 포착률은 모든 반복에서 100 %.
    p2 = [3.0, 9.0, 1.0, 7.0, 5.0]
    p1 = [x + 4.0 for x in p2]
    rows = [list(p2), list(p2), list(p2)]
    b = rc.bootstrap_two_way(rows, {"P1star": p1, "P2": p2}, reps=500, seed=7)
    den = b["denominator"]
    assert den["min"] == pytest.approx(4.0, abs=1e-12) and den["high"] == pytest.approx(4.0, abs=1e-12)
    assert den["nonpositive_reps"] == 0
    assert b["capture"]["low"] == pytest.approx(100.0) and b["capture"]["high"] == pytest.approx(100.0)
    assert b["diffs"]["P2"]["low"] == pytest.approx(0.0) and b["diffs"]["P2"]["high"] == pytest.approx(0.0)
    # 결정적: 같은 seed → 같은 값, 다른 seed → (일반적으로) 다른 값
    rows2 = [[x + d for x in p2] for d in (0.0, 1.0, 2.5)]
    b1 = rc.bootstrap_two_way(rows2, {"P1star": p1, "P2": p2}, reps=300, seed=11)
    b2 = rc.bootstrap_two_way(rows2, {"P1star": p1, "P2": p2}, reps=300, seed=11)
    assert b1 == b2
    # 손으로 재연: 반복마다 행 3번 다음 열 5번 randrange
    rng = random.Random(11)
    caps = []
    for _ in range(300):
        ri = [rng.randrange(3) for _ in range(3)]
        ci = [rng.randrange(5) for _ in range(5)]
        rb = sum(rows2[r][c] for r in ri for c in ci) / 15
        p1b, p2b = sum(p1[c] for c in ci) / 5, sum(p2[c] for c in ci) / 5
        caps.append(100 * (p1b - rb) / (p1b - p2b))
    assert b1["capture"]["low"] == pytest.approx(rc.quantile(caps, 2.5))
    assert b1["capture"]["high"] == pytest.approx(rc.quantile(caps, 97.5))


def test_bootstrap_refuses_ratio_interval_when_denominator_flips():
    p2 = [5.0, 5.0, 5.0, 5.0, 5.0]
    p1 = [9.0, 1.0, 9.0, 1.0, 9.0]  # 열에 따라 분모 부호가 바뀐다
    b = rc.bootstrap_two_way([[5.0] * 5] * 3, {"P1star": p1, "P2": p2}, reps=400, seed=3)
    assert b["capture"] is None and b["denominator"]["nonpositive_reps"] > 0


def test_gate_met_matches_rule():
    met, rel, delta = rc.gate_met(P1, P2)
    assert met and rel == pytest.approx(100 * (14 - 7) / 7)
    p1 = [x * 1.05 for x in P2]  # +5 % — 관문 미충족
    assert not rc.gate_met(p1, P2)[0]


# ======================================================================
# 합성 S3 기록·RL 기록 (끝에서 끝)
# ======================================================================
SEEDS = ev.EVAL_SEEDS
#: 칸별 설계 — (판, 시나리오) → P1*·P2 구간 값(µs, seed 19의 값; seed마다 +17·e µs). S3b는 P1* = P2(분모 0), 원래 판 S3a 마지막은 +5 %.
DESIGN = {
    ("beguard", "S3a"): ([7600, 30300, 7700], [4660, 20500, 4730]),
    ("original", "S3a"): ([5140, 22760, 4890], [4610, 20180, 4660]),
    ("beguard", "S3b"): ([20200, 18800, 19700], [20200, 18800, 19700]),
    ("original", "S3b"): ([20200, 18800, 19700], [20200, 18800, 19700]),
}
REF = {"P0": [7610, 30340, 7750], "AGILE-LOW": [5220, 20300, 5210], "AGILE-HIGH": [6930, 27530, 6890]}
S3B_REF = {"P0": [29840, 28710, 31720], "AGILE-LOW": [21500, 20510, 22000], "AGILE-HIGH": [26660, 28300, 27530]}
WOBBLE = {19: 0, 20: 37, 21: -23, 22: 51, 23: -9}


def _labels(scenario):
    return rc.phase_labels(scenario)


def _phase_rows(scenario, values, seed, be_scale=1.0):
    out = []
    for k, (label, comp) in enumerate(zip(_labels(scenario), ev.PHASE_COMPOSITIONS[scenario])):
        start, end = 1_000_000 if k == 0 else k * 6_000_000, (k + 1) * 6_000_000
        nvo = ev.COMPOSITIONS[comp][0]
        be = int(1_000_000 * (k + 1) * be_scale) + 1000 * seed
        out.append(dict(label=label, composition=comp, start_us=start, end_us=end, kpi_sta_ids=list(range(1, nvo + 1)),
                        worst_vo_p95_us=float(values[k] + WOBBLE[seed]),
                        be_success_bytes=dict(sta=be - 100, ap=100, total=be)))
    return out


def _baseline_result(scenario, values, seed, schedule=None, be_scale=1.0, group=30000.0):
    phases = _phase_rows(scenario, values, seed, be_scale)
    return dict(payload=16000, scenario=scenario, seed=seed, schedule=schedule, window_us=1_000_000, phases=phases,
                whole=dict(be_success_bytes=dict(total=sum(p["be_success_bytes"]["total"] for p in phases))),
                group_diagnostics=dict(worst_sta_group_completion_p95_us=group + WOBBLE[seed]),
                fingerprint=f"{seed:064d}", window_vo_samples_sha256="w" * 64,
                phase_kpi={p["label"]: dict(worst_vo_p95_us=p["worst_vo_p95_us"], decisions=5) for p in phases},
                kpi=dict(vo_samples=100 + seed, decisions=17),
                trace=dict(frames=10, by_kind={}, flag_overlapped_frames=0, digest_sha256="d" * 64))


def _write_record(path: Path, task, result):
    result = json.loads(cs.canonical(result))
    cs.immutable_json(path, dict(status="complete", task=task, result=result, result_sha=cs.sha(cs.canonical(result))))


def _item_name(label: str) -> str:
    """일정 원소(조합 표기) → K15 items.csv의 항목 이름(M6+BE5, M4, OFF)."""
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    return menu.names[menu.labels.index(label)].replace("-be5", "+BE5")


def build_s3_dirs(root: Path) -> tuple[Path, Path]:
    """K15·K14 S3 기록 폴더의 모양을 합성한다(읽는 쪽이 쓰는 키만)."""
    k15, k14 = root / "k15", root / "k14"
    tasks15, bindings, items = [], {}, []
    n = 0
    sched = {("beguard", "S3a", "P1star"): ["a2_cw7-7_ds0_p1_q2"] * 3,
             ("beguard", "S3a", "P2"): ["a2_cw3-7_ds0_p4_q1_be5", "nopedca_be3", "a2_cw3-7_ds0_p4_q1_be5"],
             ("original", "S3a", "P1star"): ["a2_cw7-7_ds2_p1_q2_be5"] * 3,
             ("original", "S3a", "P2"): ["a2_cw3-7_ds2_p4_q1_be5", "nopedca_be3", "a2_cw3-7_ds2_p4_q1_be5"]}
    for (variant, scenario), (v1, v2) in DESIGN.items():
        for policy, values in (("P1star", v1), ("P2", v2)):
            schedule = sched.get((variant, scenario, policy), ["nopedca_be3"] * 3)
            for seed in SEEDS:
                tid = f"off-{n:03d}"
                n += 1
                task = dict(task_id=tid, payload=16000, scenario=scenario, seed=seed, policy=policy, stage="evaluation")
                tasks15.append(task)
                bindings[tid] = dict(variant=variant, policy=policy, schedule=schedule, source=["off", tid])
                _write_record(k15 / "main" / "tasks" / f"{tid}.json", task,
                              _baseline_result(scenario, values, seed, schedule, be_scale=1.0 if policy == "P1star" else 0.8))
    cs.immutable_json(k15 / "plan.json", dict(tasks=tasks15))
    cs.immutable_json(k15 / "main" / "eval_plan.json", dict(bindings=bindings))
    tasks14 = []
    for scenario, refs in (("S3a", REF), ("S3b", S3B_REF)):
        for policy, values in refs.items():
            for seed in SEEDS:
                tid = f"task-{n:03d}"
                n += 1
                task = dict(task_id=tid, payload=16000, scenario=scenario, seed=seed, policy=policy, stage="evaluation")
                tasks14.append(task)
                _write_record(k14 / "main" / "tasks" / f"{tid}.json", task,
                              _baseline_result(scenario, values, seed, be_scale=1.2 if policy == "P0" else 1.0))
    cs.immutable_json(k14 / "plan.json", dict(tasks=tasks14))
    # items.csv (K15 요약 모양) — 기록과 같은 값
    index = ev.baseline_index(k15, k14)
    head = ["variant", "menu", "payload", "scenario", "phase", "policy", "item", "gate_met", "p95_mean_us",
            *[f"p95_seed{s}_us" for s in SEEDS], "be_success_bytes_mean", "group_completion_p95_mean_us"]
    for variant in ("original", "beguard"):
        for scenario in ("S3a", "S3b"):
            for policy in ("P0", "P1star", "P2"):
                recs = [cs.read_json(index[(None if policy == "P0" else variant, policy, scenario, s)]["path"])["result"]
                        for s in SEEDS]
                for k, label in enumerate(_labels(scenario)):
                    vals = [r["phases"][k]["worst_vo_p95_us"] for r in recs]
                    gate = ""
                    if policy == "P1star":
                        p2 = [cs.read_json(index[(variant, "P2", scenario, s)]["path"])["result"]["phases"][k]["worst_vo_p95_us"]
                              for s in SEEDS]
                        gate = "true" if rc.gate_met(vals, p2)[0] else "false"
                    items.append(dict(variant=variant, menu="k15", payload="16000", scenario=scenario, phase=label,
                                      policy=policy, item="" if policy == "P0" else _item_name(
                                          index[(variant, policy, scenario, SEEDS[0])]["schedule"][k]), gate_met=gate,
                                      p95_mean_us=repr(mean(vals)), **{f"p95_seed{s}_us": repr(v) for s, v in zip(SEEDS, vals)},
                                      be_success_bytes_mean=repr(mean(r["phases"][k]["be_success_bytes"]["total"] for r in recs)),
                                      group_completion_p95_mean_us=""))
                items.append(dict(variant=variant, menu="k15", payload="16000", scenario=scenario, phase="whole",
                                  policy=policy, item="", gate_met="", p95_mean_us="",
                                  **{f"p95_seed{s}_us": "" for s in SEEDS},
                                  be_success_bytes_mean=repr(mean(r["whole"]["be_success_bytes"]["total"] for r in recs)),
                                  group_completion_p95_mean_us=repr(mean(r["group_diagnostics"]["worst_sta_group_completion_p95_us"]
                                                                         for r in recs))))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=head, lineterminator="\n")
    w.writeheader()
    w.writerows(items)
    (k15 / "main" / "summary").mkdir(parents=True, exist_ok=True)
    (k15 / "main" / "summary" / "items.csv").write_text(buf.getvalue(), encoding="utf-8")
    return k15, k14


POLICIES = [dict(name=f"{ev.ALGO_LABEL[a]}-s{s}", algo=a, train_seed=s, checkpoint_sha256="0" * 64,
                 snapshot_file=f"policies/{ev.ALGO_LABEL[a]}-s{s}.json", snapshot_sha256="0" * 64)
            for a in ("tabq", "dqn") for s in (1, 2, 3)]


def _make_plan(out: Path, k15, k14) -> dict:
    refs = ev.gate_references(k15, k14)
    plan = ev.plan_value(POLICIES, refs, k15_dir=k15, k14_dir=k14, git_commit=None, sources=ev.source_hashes())
    cs.immutable_json(out / ev.PLAN_JSON, plan)
    return json.loads(cs.canonical(plan))


def _rl_value(task, k):
    """합성 RL 값: TabQ는 P2에 가깝게, DQN은 P1*·P2 사이. 학습 seed·평가 seed마다 흔들림."""
    sc = task["scenario"]
    p1, p2 = DESIGN[("beguard", sc)]
    frac = 0.8 if task["algo"] == "tabq" else 0.4
    base = p1[k] - frac * (p1[k] - p2[k]) if p1[k] != p2[k] else p2[k] + 300
    return float(round(base + 11 * task["train_seed"] + WOBBLE[task["seed"]]))


def fake_measure(task, plan, plan_dir):
    """시험용 측정 — 관문은 기준 기록을 그대로, RL은 합성 값. 원표본은 구간 p95와 맞게(STA 1에 p95 값 하나)."""
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    if task["group"] == "gate":
        ref = cs.read_json(ev.resolve(task["reference"]["path"]))["result"]
        result = dict(ref, task=task, window_vo_samples_1s_sha256=ref.get("window_vo_samples_sha256"),
                      checks=dict(rejections=0))
        phases = ref["phases"]
    else:
        phases = _phase_rows(task["scenario"], [_rl_value(task, k) for k in range(3)], task["seed"],
                             be_scale=0.9 if task["algo"] == "tabq" else 0.5)
        result = None
    bounds = [[0, 1_000_000]] + [[p["start_us"], p["end_us"]] for p in phases]
    windows = [{}] + [{str(i): [int(p["worst_vo_p95_us"])] if i == 1 else [1] for i in p["kpi_sta_ids"]} for p in phases]
    if result is not None:
        return result, dict(bounds=bounds, windows=windows), {}
    rows = []
    t = 1_000_000
    seq = [menu.index_of("M6-be5"), menu.index_of("OFF"), menu.index_of("M6-be5")]
    while t < 18_000_000:
        k = min(2, t // 6_000_000)
        idx = seq[k] if task["algo"] == "tabq" or task["seed"] % 2 else menu.index_of("M4")
        it = menu.items[idx]
        rows.append(dict(window=len(rows) + 1, start_us=t, end_us=t + 500_000, phase=_labels(task["scenario"])[k],
                         index=idx, item=it.name, label=it.label, mode="unseen" if t == 1_000_000 else "greedy",
                         off=bool(it.is_off), be_aifsn=it.be_aifsn, b_after=1 if k == 1 and task["seed"] == 20 else 0,
                         imputed_after=[0, 0, None]))
        t += 500_000
    result = dict(task=task, fingerprint="f" * 64, phases=phases,
                  whole=dict(be_success_bytes=dict(total=sum(p["be_success_bytes"]["total"] for p in phases))),
                  group_diagnostics=dict(worst_sta_group_completion_p95_us=25000.0 + WOBBLE[task["seed"]]),
                  decisions=rows, decision_summary=ev.decision_summary(rows, _labels(task["scenario"]), menu.names),
                  item_names=list(menu.names), off_items=["OFF"], be5_items=[i.name for i in menu.items if i.be_aifsn == 5],
                  checks=dict(rejections=0))
    return result, dict(bounds=bounds, windows=windows), {}


def _runner(plan_path, out):
    def go(tid):
        ev.execute(plan_path, out, tid, measure_fn=fake_measure, renice=False)
        return True
    return go


@pytest.fixture()
def world(tmp_path):
    k15, k14 = build_s3_dirs(tmp_path / "s3")
    out = tmp_path / "eval"
    plan = _make_plan(out, k15, k14)
    return dict(k15=k15, k14=k14, out=out, plan=plan, plan_path=out / ev.PLAN_JSON)


def test_gate_required_before_evaluation_and_compat(world):
    out, pp = world["out"], world["plan_path"]
    with pytest.raises(ValueError, match="관문 compat PASS"):
        ev.run(pp, out, subset="evaluation", runner=_runner(pp, out))
    ev.run(pp, out, subset="gate", runner=_runner(pp, out))
    code, report = ev.compat(pp, out)
    assert code == 0 and report["status"] == "PASS"
    assert ev.gate_passed(out / ev.COMPAT_JSON, world["plan"], out)


def test_compat_fail_blocks_evaluation(world, tmp_path):
    out, pp = world["out"], world["plan_path"]

    def bad_measure(task, plan, plan_dir):
        result, samples, timing = fake_measure(task, plan, plan_dir)
        if task["kind"] == "P0":
            result = json.loads(json.dumps(result))
            result["phases"][1]["worst_vo_p95_us"] += 1.0
        return result, samples, timing

    for tid in world["plan"]["subsets"]["gate"]:
        ev.execute(pp, out, tid, measure_fn=bad_measure, renice=False)
    code, report = ev.compat(pp, out)
    assert code == 1 and report["status"] == "FAIL"
    diff = [c for c in report["comparisons"] if not c["equal"]]
    assert len(diff) == 1 and any("worst_vo_p95_us" in d["field"] for d in diff[0]["differences"])
    with pytest.raises(ValueError, match="관문 compat PASS"):
        ev.run(pp, out, subset="evaluation", runner=_runner(pp, out))


def test_gate_compare_ignores_only_decision_count_keys():
    ref = dict(window_us=1_000_000, window_vo_samples_sha256="a", fingerprint="x", phases=[dict(label="p1")],
               phase_kpi={"p1": dict(decisions=5, actions_applied=1, worst_vo_p95_us=1.0)},
               kpi=dict(decisions=17, rejections=0, vo_samples=3), trace=dict(frames=1))
    new = json.loads(json.dumps(ref))
    new.update(window_vo_samples_1s_sha256="a", window_us=500_000)
    new["phase_kpi"]["p1"].update(decisions=10, actions_applied=10)
    new["kpi"]["decisions"] = 34
    assert ev.gate_compare(new, ref) == []
    new["kpi"]["vo_samples"] = 4
    assert [d["field"] for d in ev.gate_compare(new, ref)] == ["kpi"]


def test_restart_skips_finished_and_overwrite_is_refused(world):
    out, pp = world["out"], world["plan_path"]
    calls = []

    def runner(tid):
        calls.append(tid)
        return _runner(pp, out)(tid)

    ev.run(pp, out, subset="gate", runner=runner)
    assert len(calls) == 2
    again = ev.run(pp, out, subset="gate", runner=runner)
    assert len(calls) == 2 and again["done_before"] == 2 and again["pending"] == []
    # 기록을 손대면 재개가 거부한다(덮어쓰지 않는다)
    p = out / "tasks" / "gate-P0-S3a-s19.json"
    rec = json.loads(p.read_text())
    rec["result"]["fingerprint"] = "0" * 64
    p.write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="SHA"):
        ev.run(pp, out, subset="gate", runner=runner)
    # 같은 계획은 통과, 다른 계획은 --overwrite 없이 거부, 있으면 옛 결과를 superseded/로 옮긴다
    other = json.loads(cs.canonical(world["plan"]))
    other["policies"] = other["policies"][:3]
    with pytest.raises(ValueError, match="다른 계획"):
        _create_with(world, other, overwrite=False)
    assert cs.read_json(out / ev.PLAN_JSON) == world["plan"]
    _create_with(world, other, overwrite=True)
    assert any((out / "superseded").iterdir()) and cs.read_json(out / ev.PLAN_JSON) == other
    assert not (out / "tasks").exists()  # 옛 기록은 지우지 않고 옮겼다
    assert any(p.name == "tasks" for d in (out / "superseded").iterdir() for p in d.iterdir())


def _create_with(world, plan, overwrite):
    """create_plan의 기존 계획 처리만 시험한다(체크포인트 없이) — 정책 항목·계획 값을 바꿔 끼운다."""
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(ev, "policy_entry", lambda cp, **kw: (dict(name=cp, algo="tabq", train_seed=int(cp[-1])), {"x": 1}))
        mp.setattr(ev, "plan_value", lambda *a, **kw: plan)
        ev.create_plan(world["out"], ["p1", "p2", "p3"], k15_dir=world["k15"], k14_dir=world["k14"], overwrite=overwrite,
                       require_clean=False)
    finally:
        mp.undo()


def _full_run(world):
    out, pp = world["out"], world["plan_path"]
    ev.run(pp, out, subset="gate", runner=_runner(pp, out))
    assert ev.compat(pp, out)[0] == 0
    ev.run(pp, out, subset="evaluation", runner=_runner(pp, out))
    cpy = out.parent / "eval-cpython"
    ev.run(pp, cpy, subset="cpython-crosscheck", compat_path=out / ev.COMPAT_JSON, runner=_runner(pp, cpy))
    code, rep = ev.crosscheck(pp, out, cpy)
    assert code == 0, rep
    return out


def test_summarize_and_audit_end_to_end(world):
    out = _full_run(world)
    s = rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=200)
    cells = {(c["variant"], c["scenario"], c["phase"]): c for c in s["capture"]}
    # 칸 종류: BE 보호 판 S3a 셋 = 비율, S3b 전부 = ms(분모 0), 원래 판 S3a 마지막 = ms(관문 미충족)
    assert [cells[("beguard", "S3a", p)]["kind"] for p in rc.phase_labels("S3a")] == ["ratio"] * 3
    assert all(cells[(v, "S3b", p)]["kind"] == "ms" and cells[(v, "S3b", p)]["ms_reason"] == "denominator <= 0"
               for v in rc.VARIANTS for p in rc.phase_labels("S3b"))
    last = cells[("original", "S3a", "p3-vo4-be12")]
    assert last["kind"] == "ms" and last["ms_reason"] == "decision 28 gate not met"
    assert "capture" not in last["algos"]["tabq"] and last["algos"]["tabq"]["diffs"]["P2"]["df"] == 2
    # 손 계산: BE 보호 판 S3a 가운데 구간, TabQ 학습 seed 1 — 평균끼리의 비
    c = cells[("beguard", "S3a", "p2-vo12-be12")]
    p1, p2 = c["p1star_us"], c["p2_us"]
    task = dict(scenario="S3a", algo="tabq", train_seed=1)
    rl = [_rl_value(dict(task, seed=e), 1) + WOBBLE[e] for e in SEEDS]  # `_phase_rows`가 seed 흔들림을 한 번 더 더한다
    want = 100 * mean(a - b for a, b in zip(p1, rl)) / mean(a - b for a, b in zip(p1, p2))
    assert c["algos"]["tabq"]["policies"]["TabQ-s1"]["capture_pct"] == pytest.approx(want)
    caps = [c["algos"]["tabq"]["policies"][f"TabQ-s{j}"]["capture_pct"] for j in (1, 2, 3)]
    assert c["algos"]["tabq"]["capture"]["mean"] == pytest.approx(mean(caps))
    assert c["algos"]["tabq"]["capture"]["half"] == pytest.approx(4.303 * stdev(caps) / math.sqrt(3))
    # 주 기준이 BE 보호 판(결정 98) — 표 순서·이름
    md = (out / "summary" / "summary.md").read_text()
    assert md.index("BE 보호 판(주)") < md.index("원래 판(보조)")
    # 행동 분포: TabQ는 VO12 구간에서 끔 100 %
    act = {(r["scenario"], r["phase"]): r for r in s["actions"]}
    assert act[("S3a", "p2-vo12-be12")]["algos"]["tabq"]["all"]["off_share"] == 1.0
    assert act[("S3a", "p1-vo4-be12")]["algos"]["tabq"]["all"]["unseen"] == 15
    # BE 비용 ⚑(DQN be_scale 0.5 / P0 1.2)
    be = {(r["scenario"], r["phase"]): r for r in s["be_cost"]}
    assert be[("S3a", "whole")]["algos"]["dqn"]["flag"] is True
    # 덮어쓰기 금지
    with pytest.raises(ValueError, match="덮어쓰지"):
        rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=200)
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 0, rep["findings"]
    # 요약을 고치면 audit가 잡는다
    sj = out / "summary" / "summary.json"
    s2 = cs.read_json(sj)
    s2["capture"][1]["algos"]["dqn"]["policies"]["DQN-s2"]["capture_pct"] += 0.5
    cs.atomic_json(sj, s2)
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 1 and any("포착률" in f for f in rep["findings"])


def test_summarize_requires_crosscheck_or_reason(world):
    out, pp = world["out"], world["plan_path"]
    ev.run(pp, out, subset="gate", runner=_runner(pp, out))
    ev.compat(pp, out)
    ev.run(pp, out, subset="evaluation", runner=_runner(pp, out))
    with pytest.raises(ValueError, match="교차 확인"):
        rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=50)
    s = rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=50, skip_crosscheck="시험")
    assert s["checks"]["crosscheck"] == "skipped: 시험"


def test_items_mismatch_is_refused(world):
    items = world["k15"] / "main" / "summary" / "items.csv"
    text = items.read_text()
    rows = list(csv.DictReader(io.StringIO(text)))
    rows[0]["p95_seed20_us"] = repr(float(rows[0]["p95_seed20_us"]) + 1)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    items.write_text(buf.getvalue())
    with pytest.raises(ValueError, match="items.csv"):
        rc.check_items(rc.load_baselines(world["k15"], world["k14"]))


def test_audit_checks_baseline_identity_independently(world, monkeypatch):
    """적대적 검증(작업 묶음 5): 요약과 audit가 같이 쓰는 기준 기록 대응(`baseline_index`·`read_baseline_record`)이 틀려도
    audit가 기록 자체(정책 이름·일정 ↔ items.csv 항목)로 잡는다 — AGILE-LOW ↔ HIGH가 바뀐 경우."""
    real_index, real_read = ev.baseline_index, ev.read_baseline_record

    def swapped(k15, k14):
        idx = real_index(k15, k14)
        for sc in ev.SCENARIOS:
            for e in SEEDS:
                lo, hi = (None, "AGILE-LOW", sc, e), (None, "AGILE-HIGH", sc, e)
                idx[lo], idx[hi] = idx[hi], idx[lo]
        return idx

    def lenient(entry, *, variant, policy, scenario, seed):
        return real_read(entry, variant=variant, policy="P1star" if policy.startswith("AGILE") else policy,
                         scenario=scenario, seed=seed)

    monkeypatch.setattr(ev, "baseline_index", swapped)
    monkeypatch.setattr(ev, "read_baseline_record", lenient)
    out = _full_run(world)
    rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=50)
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 1 and any("기록의 정책" in f and "AGILE" in f for f in rep["findings"]), rep["findings"]


def test_missing_phase_p95_is_marked_and_audited(world):
    """적대적 검증(작업 묶음 5): RL 실행 하나의 구간에서 VO STA 하나가 성공 표본이 없으면(구간 p95 = None) 요약은 그 알고리즘 칸을
    '값 누락'으로 두고, audit는 멈추지 않고 PASS(원표본에서도 None)."""
    out, pp = world["out"], world["plan_path"]
    target = next(t for t in world["plan"]["subsets"]["evaluation"] if t.startswith("eval-DQN-s2-S3a"))

    def measure(task, plan, plan_dir):
        result, samples, timing = fake_measure(task, plan, plan_dir)
        if task["task_id"] == target:
            result["phases"][1]["worst_vo_p95_us"] = None
            samples["windows"][2].pop("2")
        return result, samples, timing

    def runner(tid):
        ev.execute(pp, out, tid, measure_fn=measure, renice=False)
        return True

    ev.run(pp, out, subset="gate", runner=runner)
    assert ev.compat(pp, out)[0] == 0
    ev.run(pp, out, subset="evaluation", runner=runner)
    s = rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=50, skip_crosscheck="시험")
    cell = next(c for c in s["capture"] if (c["variant"], c["scenario"], c["phase"]) == ("beguard", "S3a", "p2-vo12-be12"))
    assert cell["algos"]["dqn"] == dict(incomplete=True) and "capture" in cell["algos"]["tabq"]
    assert "값 누락" in (out / "summary" / "summary.md").read_text()
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 0, rep["findings"]


def test_audit_checks_record_lineage(world):
    """적대적 검증(작업 묶음 5): 평가 기록의 소스 SHA가 계획과 다르면 audit가 잡는다(요약 쪽 검증은 존재만 본다)."""
    out = _full_run(world)
    rc.summarize(out, k15_dir=world["k15"], k14_dir=world["k14"], reps=50)
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 0, rep["findings"]
    tid = world["plan"]["subsets"]["evaluation"][3]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["runtime"]["source_sha"] = dict(rec["runtime"]["source_sha"], **{"pedca_sim/__init__.py": "0" * 64})
    path.chmod(0o644)
    path.write_bytes(cs.canonical(rec))
    code, rep = rc.audit(out, k15_dir=world["k15"])
    assert code == 1 and any(tid in f and "소스 SHA" in f for f in rep["findings"]), rep["findings"]


# ======================================================================
# 정책 로딩·학습 설정 확인
# ======================================================================
def _train_config(algo="tabq", seed=1, **over):
    from pedca_sim.agent.menu import MENU_V2_BE_OFF

    cfg = dict(algo=algo, seed=seed, rounds_requested=80, scenario="s3train", window_ms=500.0, obs_window_ms=1000.0,
               warmup_windows=2, obs_v3=True, feature_set="v3", reward="v3", worst_p95_queue_age=True,
               active_pedca_capable=True, menu_name="v2-be-off", use_active_sta=True, menu=MENU_V2_BE_OFF.to_dict(),
               s3train=dict(warmup_us=1_000_000, vo_msdu_bytes=16000, arrival="spread", be_txop_us=[1500, 5000]),
               validation=dict(episode_us=18_000_000, seeds=[24, 25, 26, 27, 28]), git_head="abc")
    cfg.update(over)
    return cfg


def _tabq_checkpoint(d: Path, *, menu=None, active="capable", feature="v3", **cfg_over):
    from pedca_sim.agent import MenuQPolicy
    from pedca_sim.agent.menu import MENU_V2_BE_OFF

    d.mkdir(parents=True, exist_ok=True)
    pol = MenuQPolicy(menu or MENU_V2_BE_OFF, feature_set=feature, active_pedca=active, use_active_sta=True, q_init=-24.0,
                      seed=1)
    pol.save(d / "final.json")
    cfg = _train_config(**cfg_over)
    if menu is not None:
        cfg["menu"] = menu.to_dict()
    (d / "config.json").write_text(json.dumps(cfg))
    return d / "final.json"


def test_policy_entry_accepts_matching_and_snapshot_roundtrips(tmp_path):
    from pedca_sim.agent import policy_from_snapshot

    cp = _tabq_checkpoint(tmp_path / "ok")
    entry, snap = ev.policy_entry(cp)
    assert entry["name"] == "TabQ-s1" and entry["algo"] == "tabq" and entry["active_pedca"] == "capable"
    pol = policy_from_snapshot(snap, greedy=True, pure=True)
    assert pol.menu.has_off and pol.feature_set == "v3"


@pytest.mark.parametrize("over,match", [
    (dict(window_ms=1000.0), "window_ms"),
    (dict(obs_window_ms=2000.0), "obs_window_ms"),
    (dict(reward="v2"), "reward"),
    (dict(worst_p95_queue_age=False), "worst_p95_queue_age"),
    (dict(active_pedca_capable=False), "active_pedca_capable"),
    (dict(menu_name="v2-be"), "menu_name"),
    (dict(rounds_requested=60), "rounds_requested"),
    (dict(validation=dict(episode_us=18_000_000, seeds=[19, 24])), "겹친다"),
])
def test_training_config_mismatch_is_refused(tmp_path, over, match):
    cp = _tabq_checkpoint(tmp_path / "bad", **over)
    with pytest.raises(ValueError, match=match):
        ev.policy_entry(cp)


def test_checkpoint_mismatch_is_refused(tmp_path):
    from pedca_sim.agent.menu import MENU_V2_BE

    with pytest.raises(ValueError):  # 활성 P-EDCA 기준 member(결정 83 ②)
        ev.policy_entry(_tabq_checkpoint(tmp_path / "member", active="member"))
    with pytest.raises(ValueError):  # 특징 v2
        ev.policy_entry(_tabq_checkpoint(tmp_path / "v2", feature="v2"))
    with pytest.raises(ValueError, match="K = 15"):  # 메뉴 K = 14
        ev.policy_entry(_tabq_checkpoint(tmp_path / "k14", menu=MENU_V2_BE))
    with pytest.raises(ValueError, match="알고리즘"):  # config는 dqn, 체크포인트는 tabq
        ev.policy_entry(_tabq_checkpoint(tmp_path / "algo", algo="dqn"))


def test_dqn_checkpoint_entry(tmp_path):
    pytest.importorskip("numpy")
    from pedca_sim.agent.menu import MENU_V2_BE_OFF
    from pedca_sim.agent.menu_dqn import MenuDQNPolicy

    d = tmp_path / "dqn"
    d.mkdir()
    MenuDQNPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=-24.0,
                  seed=2).save(d / "final.npz")
    (d / "config.json").write_text(json.dumps(_train_config(algo="dqn", seed=2)))
    entry, snap = ev.policy_entry(d / "final.npz")
    assert entry["name"] == "DQN-s2" and isinstance(snap["weights"][0], list)
    json.loads(cs.canonical(snap))  # JSON(정규형) 가능 — PyPy 워커가 numpy 없이 읽는다


# ======================================================================
# 작은 실제 실행 — RL 경로(시험 전용 축소 시간 축)
# ======================================================================
def test_merge_windows_to_reference():
    bounds = [(0, 1_000_000), (1_000_000, 1_500_000), (1_500_000, 2_000_000)]
    ws = [{1: [5]}, {1: [6], 2: [1]}, {1: [7]}]
    assert ev.merge_windows(ws, bounds, 1_000_000) == [{"1": [5]}, {"1": [6, 7], "2": [1]}]
    with pytest.raises(ValueError):
        ev.merge_windows(ws, [(0, 1_200_000), (1_200_000, 1_500_000), (1_500_000, 2_000_000)], 1_000_000)


def test_schedule_policy_reissues_every_decision():
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    pol = ev.MenuSchedulePolicy(("a2_cw3-7_ds0_p4_q1_be5", "nopedca_be3", "a2_cw3-7_ds0_p4_q1_be5"), 6_000_000)

    class O:
        def __init__(self, t):
            self.time_us = t

    got = [pol.select(O(t)) for t in (1_000_000, 5_500_000, 6_000_000, 11_500_000, 12_000_000, 17_500_000)]
    assert got[0] == menu["M6-be5"] and got[1] == menu["M6-be5"] and got[2] == menu["OFF"]
    assert got[4] == menu["M6-be5"] and got[5] == menu["M6-be5"]


def test_real_short_rl_episode(tmp_path):
    """실제 시뮬레이션(시험 전용 축소: 6 s, 구간 2 s) — RL 경로의 기록 모양·결정 요약·창 경계·메뉴 행동 실효 확인."""
    cp = _tabq_checkpoint(tmp_path / "pol")
    entry, snap = ev.policy_entry(cp)
    cs.immutable_json(tmp_path / "plan" / entry["snapshot_file"], snap)
    plan = dict(policies=[entry])
    task = dict(task_id="t", group="evaluation", kind="rl", policy=entry["name"], scenario="S3a", seed=19, payload=16000,
                episode_us=6_000_000, warmup_us=1_000_000, window_us=500_000, algo="tabq", train_seed=1)
    result, samples, timing = ev.measure(task, plan, tmp_path / "plan")
    assert [p["label"] for p in result["phases"]] == rc.phase_labels("S3a")
    assert result["num_windows"] == 1 + (6_000_000 - 1_000_000) // 500_000
    assert samples["bounds"][0] == [0, 1_000_000] and samples["bounds"][1] == [1_000_000, 1_500_000]
    rows = result["decisions"]
    assert len(rows) == 10 and all(r["index"] is not None and r["mode"] for r in rows)
    whole = result["decision_summary"]["whole"]
    assert whole["decisions"] == 10 and sum(whole["items"].values()) == 10
    assert result["whole"]["be_success_bytes"]["total"] == sum(p["be_success_bytes"]["total"] for p in result["phases"])
    # 원표본에서 다시 잰 구간 p95 = 하네스 구간 KPI
    for p in result["phases"]:
        per = {i: [] for i in p["kpi_sta_ids"]}
        for (a, b), w in zip(samples["bounds"], samples["windows"]):
            if p["start_us"] <= a and b <= p["end_us"]:
                for k, xs in w.items():
                    if int(k) in per:
                        per[int(k)].extend(xs)
        assert max(rc.quantile(v, 95.0) for v in per.values()) == pytest.approx(p["worst_vo_p95_us"], rel=1e-12)


def test_crosscheck_compares_sample_content_not_gzip_bytes(world):
    """CPython과 PyPy의 zlib은 같은 내용을 다른 바이트로 압축할 수 있다 — 교차 확인은 풀어 낸 내용을 맞댄다."""
    import gzip

    out = _full_run(world)
    cpy = out.parent / "eval-cpython"
    tid = world["plan"]["subsets"]["cpython-crosscheck"][0]
    sp = cpy / "samples" / f"{tid}.json.gz"
    data = gzip.compress(gzip.decompress(sp.read_bytes()), compresslevel=1, mtime=0)
    assert data != sp.read_bytes()
    sp.write_bytes(data)
    rp = cpy / "tasks" / f"{tid}.json"
    rec = cs.read_json(rp)
    rec["samples"]["sha256"] = cs.file_sha(sp)
    rp.write_bytes(cs.canonical(rec))
    code, rep = ev.crosscheck(world["plan_path"], out, cpy)
    assert code == 0 and all(r["samples_equal"] for r in rep["rows"])
    rec["samples"]["sha256"] = cs.file_sha(sp)
    sp.write_bytes(gzip.compress(cs.canonical({"bounds": [], "windows": []}), mtime=0))  # 내용이 다르면 FAIL
    rec["samples"]["sha256"] = cs.file_sha(sp)
    rp.write_bytes(cs.canonical(rec))
    code, rep = ev.crosscheck(world["plan_path"], out, cpy)
    assert code == 1
