"""결정 99 — 늦게 따라가는 오라클(P2-지연)로 포착률을 "전환 지연 효과"와 "지연 일정 대비 RL 차이"로 나눈 요약과 독립 재계산(audit).

**판정하지 않는다** — 표만 만든다. 해석·판정은 저자. 설계·통계는 DESIGN-agent-policy §7.19, 기호 GLOSSARY §14.

입력
----
- P2-지연 기록: `eval_menu_rl_s3.py plan-lagged`의 결과 폴더(`plan.json` — plan_kind lagged-oracle, `tasks/`·`samples/`, d = 0 관문
  `compat.json` PASS).
- RL 평가 기록: 본 평가 폴더(`rl_eval_s3_…` — 계획·60 기록·관문 compat PASS·CPython 교차 확인 PASS, 결정 97). 본 평가 요약
  (`summary/summary.json`)이 있으면 기존 포착률을 그것과 맞댄다.
- 분모·기준선: K15·K14 S3 기록(본 평가 요약과 같은 읽기 — `rl_capture.load_baselines`·`check_items`). 두 계획의 K15·K14 경로가 같아야 한다.

식 (결정 99 — 결과 전에 고정, 구간별·판별·d별, 평가 seed 19–23 짝의 평균)
--------------------------------------------------------------------
L = 구간 최악 VO STA p95. P2지연 = 결정 99 일정(같은 항목, 바꾸는 시각만 d 늦춤).

- **전환 지연 효과** = 평균_e(L_P2지연 − L_P2) — P2지연은 학습 seed가 없으므로 평가 seed 5개의 짝 차이 t 구간(자유도 4).
- **지연 일정 대비 RL 차이** = 평균_e(L_RL − L_P2지연) — 결정 97 구조: 알고리즘별 학습 seed n개 평균 [t 자유도 n − 1 — n = 3이면 2,
  결정 118 (라) 뒤 n = 5이면 4], 정책별 [자유도 4],
  공통 열 이원 부트스트랩.
- **총차** RL − P2 = 전환 지연 효과 + 지연 일정 대비 RL 차이 — seed별로 항등식을 확인한다(부동소수 허용오차). **구간 끝점끼리는 더하지 않는다**
  (각 항의 구간을 따로 싣는다).
- **지연 일정 기준 포착률** = 100 × 평균(L_P1\\* − L_RL) / 평균(L_P1\\* − L_P2지연) — 분모 ≤ 0이면 비율 없이 ms만. 결정 99는 결정 28 관문
  조건을 이 분모에 걸지 않았다(문구 그대로 — 기존 포착률 칸의 관문 표시는 옆에 함께 싣는다).
- **기존 포착률**(결정 97) — 본 평가 요약과 같은 식·같은 칸 규칙으로 다시 계산해 나란히 싣는다.
- **이원 부트스트랩**: 난수 seed = 결정 97 칸 이름(`97|판|시나리오|구간|알고리즘`)의 SHA-256 — 본 평가 요약과 **같은 반복의 같은 행·열**을
  쓴다(같은 d 둘도 같은 반복). 한 반복에서 뽑은 평가 seed 열을 RL·P1\\*·P2·P2지연 전부에 공통으로 쓴다. 전환 지연 효과의 부트스트랩도
  그 칸·알고리즘 블록의 같은 열에서 잰다(그래서 한 반복 안에서 총차 = 두 항의 합이 성립한다).

한계 (검토 회신 2026-11-09 — 표기 요건, 식은 그대로)
---------------------------------------------------
P2지연은 "같은 일정의 전환 시각을 강제로 늦춘 효과"를 잰다 — **모든 반응형 정책의 이론상 상한은 아니다**(0.5 s 시점에는 새 구간 표본이
절반이고, 이월·p95의 비선형 때문에 부호와 0.5·1.0 s의 순서가 보장되지 않는다 — 음수·순서 역전도 그대로 싣는다). 지연 일정 대비 RL 차이에는 관측·전략·
이월 차이가 함께 남아 "순수 학습 실패"로 식별되지 않는다. 열 이름은 결정 100의 중립 이름(전환 지연 효과·지연 일정 대비 RL 차이·지연 일정 기준
포착률)을 쓰고 이 주의를 열 머리와 summary.md 머리말에 붙인다.

점검(요약이 거부하는 것)
-----------------------
① d = 0 관문 compat PASS, ② d = 0 실행이 본 평가 관문 P2 기록과 task 밖 결과·창별 원표본까지 **바이트 동일**, ③ **첫 구간 일치** — S3a 첫 구간
[1, 6 s)에는 바뀌는 경계가 없으므로 P2지연 20회의 첫 구간 값(구간 p95·BE 바이트·BE TXOP·DS-CTS·VO 폐기·구간 이벤트·결정 수 키를 뺀 구간 KPI)이
같은 판·seed의 K15 P2 기록과 정확히 같아야 한다, ④ P2지연 기록의 일정 = K15 P2 기록의 일정, ⑤ 항등식(seed별), ⑥ 본 평가 요약이 있으면 기존
포착률·부트스트랩이 그것과 같다.

출력(`<P2-지연 폴더>/summary/`): `summary.json`(정본)·`summary.md`·`lag_capture.csv`. `audit`는 이 모듈의 요약 함수를 쓰지 않고 기록에서 다시
계산한다 → `audit.json`.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import random
from statistics import mean
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import eval_menu_rl_s3 as ev  # noqa: E402
from experiments import rl_capture as rc  # noqa: E402

FORMAT = 1
EXPERIMENT = "rl_lag_capture"
DECISIONS = ["99"]
CONTEXT_DECISIONS = ["97", "98", "28"]
SUMMARY_DIR = "summary"
CSV_LAG = "lag_capture.csv"
#: 항등식 확인의 허용오차(µs) — 부동소수 덧셈 순서 차이만.
IDENTITY_TOL_US = 1e-6
#: 첫 구간 일치 점검에서 맞대는 구간 키(관문 대조와 같은 키).
FIRST_PHASE_KEYS = ev.GATE_PHASE_KEYS
CAVEAT = ("P2-지연은 같은 일정의 전환 시각을 강제로 늦춘 효과를 잰다 — 모든 반응형 정책의 이론상 상한이 아니다(0.5 s 시점에는 새 구간 표본이 "
          "절반, 이월·p95 비선형 때문에 부호와 0.5·1.0 s 순서가 보장되지 않는다; 음수·순서 역전도 그대로 싣는다). 지연 일정 대비 RL 차이에는 관측·전략·"
          "이월 차이가 함께 남아 '순수 학습 실패'로 식별되지 않는다.")


def lag_text(lag_us: int) -> str:
    return f"{lag_us / 1e6:g} s"


# ======================================================================
# 통계 — 순수 함수
# ======================================================================
def bootstrap_lag(rl_rows, p1, p2, p2lag, *, reps: int, seed: int) -> dict:
    """공통 열 이원 부트스트랩(결정 97 규약) — RL 행렬(학습 seed × 평가 seed)과 P1\\*·P2·P2지연 열.

    `rl_capture.bootstrap_two_way`와 **같은 난수 순서·같은 산술식**(행 R번 다음 열 C번 `randrange`, 평균 = 합 / 개수)이라 같은 seed면
    RL − P1\\*·RL − P2·기존 포착률이 그 함수(= 본 평가 요약)와 비트까지 같다(시험). 여기에 같은 반복에서 RL − P2지연(지연 일정 대비 RL 차이),
    P2지연 − P2(전환 지연 효과), 지연 일정 기준 포착률을 더 잰다."""
    R, C = len(rl_rows), len(rl_rows[0])
    rng = random.Random(seed)
    refs = {"P1star": p1, "P2": p2, "P2lag": p2lag}
    diffs = {name: [] for name in refs}
    switch_delay_effect, dens, dens_lag, exist, react = [], [], [], [], []
    nonpos = nonpos_lag = 0
    for _ in range(reps):
        rows = [rng.randrange(R) for _ in range(R)]
        cols = [rng.randrange(C) for _ in range(C)]
        rl_bar = sum(rl_rows[r][c] for r in rows for c in cols) / (R * C)
        bars = {name: sum(v[c] for c in cols) / C for name, v in refs.items()}
        for name in refs:
            diffs[name].append(rl_bar - bars[name])
        switch_delay_effect.append(bars["P2lag"] - bars["P2"])
        den = bars["P1star"] - bars["P2"]
        dens.append(den)
        if den > 0:
            exist.append(100.0 * (bars["P1star"] - rl_bar) / den)
        else:
            nonpos += 1
        den_lag = bars["P1star"] - bars["P2lag"]
        dens_lag.append(den_lag)
        if den_lag > 0:
            react.append(100.0 * (bars["P1star"] - rl_bar) / den_lag)
        else:
            nonpos_lag += 1
    q = rc.quantile
    lo, hi = rc.BOOT_Q

    def den_stats(xs, n):
        return dict(low=q(xs, lo), median=q(xs, 50.0), high=q(xs, hi), min=min(xs), nonpositive_reps=n)

    return dict(reps=reps, seed=seed,
                diffs={name: dict(low=q(v, lo), high=q(v, hi)) for name, v in diffs.items()},
                switch_delay_effect=dict(low=q(switch_delay_effect, lo), high=q(switch_delay_effect, hi)),
                denominator=den_stats(dens, nonpos), denominator_lag=den_stats(dens_lag, nonpos_lag),
                existing_capture=None if nonpos else dict(low=q(exist, lo), high=q(exist, hi)),
                capture_vs_delayed=None if nonpos_lag else dict(low=q(react, lo), high=q(react, hi)))


def identity_residuals(rl, p2, p2lag) -> list[float]:
    """seed별 (RL − P2) − [(P2지연 − P2) + (RL − P2지연)] — 0이어야 한다(부동소수 오차만)."""
    return [(r - a) - ((b - a) + (r - b)) for r, a, b in zip(rl, p2, p2lag)]


# ======================================================================
# 자료 읽기·점검
# ======================================================================
def strip_task(result: dict) -> dict:
    return {k: v for k, v in result.items() if k != "task"}


def load_lagged_plan(out) -> dict:
    plan = ev.load_plan(Path(out) / ev.PLAN_JSON)
    if plan.get("plan_kind") != ev.PLAN_KIND_LAGGED:
        raise ValueError(f"{out}: 결정 99 P2-지연 계획(plan_kind {ev.PLAN_KIND_LAGGED})이 아니다")
    return plan


def load_lag(plan, out) -> dict:
    """P2-지연 기록 → {"values": {(판, d, 시나리오): {seed: 결과}}, "shas": {id: sha}} (검증 통과 기록만, 하나라도 없으면 거부)."""
    records = ev.load_records(plan, out, plan["subsets"][ev.LAG_SUBSET])
    values, shas = {}, {}
    for tid, rec in records.items():
        t = rec["task"]
        values.setdefault((t["variant"], t["lag_us"], t["scenario"]), {})[t["seed"]] = rec["result"]
        shas[tid] = rec["result_sha"]
    return dict(values=values, shas=shas)


def d0_identity(lag_out, lag_plan, eval_out, eval_plan) -> dict:
    """d = 0 관문 실행 ↔ 본 평가 관문 P2 기록: task 밖 결과와 창별 원표본(풀어 낸 내용)이 같은가."""
    a = ev.load_records(lag_plan, lag_out, [ev.LAG_GATE_ID])[ev.LAG_GATE_ID]
    if ev.EVAL_GATE_P2_ID not in eval_plan["subsets"]["gate"]:
        raise ValueError(f"본 평가 계획에 관문 P2 작업 {ev.EVAL_GATE_P2_ID}가 없다")
    b = ev.load_records(eval_plan, eval_out, [ev.EVAL_GATE_P2_ID])[ev.EVAL_GATE_P2_ID]
    same_result = cs.canonical(strip_task(a["result"])) == cs.canonical(strip_task(b["result"]))
    same_samples = (cs.read_gzip_json(Path(lag_out) / a["samples"]["path"])
                    == cs.read_gzip_json(Path(eval_out) / b["samples"]["path"]))
    return dict(status="PASS" if same_result and same_samples else "FAIL", result_minus_task_equal=same_result,
                samples_equal=same_samples, lag_record=ev.LAG_GATE_ID, eval_record=ev.EVAL_GATE_P2_ID,
                lag_result_sha=a["result_sha"], eval_result_sha=b["result_sha"],
                fingerprint=a["result"]["fingerprint"])


def first_phase_check(lag, base) -> dict:
    """첫 구간 일치: P2지연의 첫 구간 값 = 같은 판·seed의 K15 P2 기록(첫 구간에는 바뀌는 경계가 없다)."""
    bad, n = [], 0
    for (variant, lag_us, scenario), by_seed in sorted(lag["values"].items()):
        ref = base["values"][(variant, "P2", scenario)]
        for seed, res in sorted(by_seed.items()):
            a, b = res["phases"][0], ref[seed]["phases"][0]
            fields = [k for k in FIRST_PHASE_KEYS if a.get(k) != b.get(k)]
            label = b["label"]
            if (res.get("phase_events") or {}).get(label) != (ref[seed].get("phase_events") or {}).get(label):
                fields.append("phase_events")
            if ev._strip_keys(res["phase_kpi"].get(label, {})) != ev._strip_keys(ref[seed]["phase_kpi"].get(label, {})):
                fields.append("phase_kpi")
            if fields:
                bad.append(dict(variant=variant, lag_us=lag_us, scenario=scenario, seed=seed, fields=fields))
            n += 1
    return dict(status="PASS" if not bad else "FAIL", runs_checked=n, mismatches=bad,
                keys=list(FIRST_PHASE_KEYS) + ["phase_events", "phase_kpi (without decision-count/timing keys)"])


def schedule_check(plan, base) -> dict:
    """P2지연 작업의 일정 = 같은 판·시나리오·seed의 K15 P2 기록의 일정, S3b 등 '해당 없음' = 일정이 바뀌지 않음."""
    for t in plan["tasks"]:
        if t["group"] != ev.LAG_SUBSET:
            continue
        rec = base["values"][(t["variant"], "P2", t["scenario"])][t["seed"]]
        if rec.get("schedule") != t["schedule"]:
            raise ValueError(f"{t['task_id']}: 일정이 K15 P2 기록과 다르다")
    for key, ok in plan["applicable"].items():
        variant, scenario = key.split("|")
        changes = {len(set(base["values"][(variant, "P2", scenario)][e]["schedule"])) > 1 for e in ev.EVAL_SEEDS}
        if changes != {ok}:
            raise ValueError(f"{key}: 적용 여부가 K15 P2 일정과 다르다")
    return dict(status="PASS")


# ======================================================================
# 표 계산
# ======================================================================
def lag_block(rl_by_policy: dict, p1, p2, p2lag, *, key: str, reps: int, existing_ratio: bool,
              delayed_ratio: bool) -> dict:
    """한 칸(판·d·구간)·한 알고리즘 — 정책별(자유도 4)·알고리즘(자유도 n − 1)·공통 열 이원 부트스트랩."""
    per = {}
    for name, rl in rl_by_policy.items():
        row = dict(rl_mean_us=mean(rl), rl_us=rl,
                   rl_minus_delayed=rc.t_interval([a - b for a, b in zip(rl, p2lag)], 4),
                   total=rc.t_interval([a - b for a, b in zip(rl, p2)], 4),
                   rl_minus_p1star=rc.t_interval([a - b for a, b in zip(rl, p1)], 4))
        if delayed_ratio:
            row["capture_vs_delayed_pct"] = rc.capture_pct(p1, p2lag, rl)
            row["capture_vs_delayed_eval_interval"] = rc.capture_eval_interval(p1, p2lag, rl)
        if existing_ratio:
            row["existing_pct"] = rc.capture_pct(p1, p2, rl)
            row["existing_eval_interval"] = rc.capture_eval_interval(p1, p2, rl)
        per[name] = row
    names = list(per)
    df = len(names) - 1

    def agg(field):
        return rc.t_interval([per[n][field]["mean"] for n in names], df)

    def agg_pct(field):
        vals = [per[n].get(field) for n in names]
        return None if None in vals else rc.t_interval(vals, df)

    return dict(policies=per, rl_minus_delayed=agg("rl_minus_delayed"), total=agg("total"), rl_minus_p1star=agg("rl_minus_p1star"),
                capture_vs_delayed=agg_pct("capture_vs_delayed_pct") if delayed_ratio else None,
                existing=agg_pct("existing_pct") if existing_ratio else None,
                bootstrap=bootstrap_lag([rl_by_policy[n] for n in names], p1, p2, p2lag, reps=reps, seed=rc.boot_seed(key)),
                bootstrap_key=key)


def lag_cells(lag_plan, eval_plan, rl, lag, base, *, reps: int) -> tuple[list[dict], dict]:
    """판 × 구간 × d 칸(적용되는 시나리오만) + 항등식 점검."""
    groups = rc.policy_groups(eval_plan)
    items = base["items"]
    cells, worst_resid, n_resid = [], 0.0, 0
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            if not lag_plan["applicable"][f"{variant}|{scenario}"]:
                continue
            p1r = base["values"][(variant, "P1star", scenario)]
            p2r = base["values"][(variant, "P2", scenario)]
            for k, label in enumerate(rc.phase_labels(scenario)):
                p1, p2 = rc._col(p1r, rc._p95, label), rc._col(p2r, rc._p95, label)
                met, rel_pct, delta = rc.gate_met(p1, p2)
                den = mean(a - b for a, b in zip(p1, p2))
                existing_ratio = met and den > 0
                for lag_us in ev.LAG_US:
                    p2lag = rc._col(lag["values"][(variant, lag_us, scenario)], rc._p95, label)
                    head = dict(variant=variant, lag_us=lag_us, scenario=scenario, phase=label,
                                composition=ev.PHASE_COMPOSITIONS[scenario][k],
                                p1star_item=items[(variant, "P1star", scenario, label)]["item"],
                                p2_item=items[(variant, "P2", scenario, label)]["item"],
                                p1star_us=p1, p2_us=p2, p2lag_us=p2lag)
                    if not rc._complete(p2lag):
                        cells.append(dict(head, incomplete=True))
                        continue
                    den_lag = mean(a - b for a, b in zip(p1, p2lag))
                    delayed_ratio = den_lag > 0
                    algos = {}
                    for algo, pols in groups.items():
                        rl_by = {p["name"]: rc._col(rl["values"][(p["name"], scenario)], rc._p95, label) for p in pols}
                        if not all(rc._complete(v) for v in rl_by.values()):
                            algos[algo] = dict(incomplete=True)
                            continue
                        for v in rl_by.values():
                            res = identity_residuals(v, p2, p2lag)
                            n_resid += len(res)
                            worst_resid = max([worst_resid] + [abs(x) for x in res])
                        algos[algo] = lag_block(rl_by, p1, p2, p2lag, key=f"97|{variant}|{scenario}|{label}|{algo}",
                                                reps=reps, existing_ratio=existing_ratio, delayed_ratio=delayed_ratio)
                    cells.append(dict(
                        head, p1star_mean_us=mean(p1), p2_mean_us=mean(p2), p2lag_mean_us=mean(p2lag),
                        denominator=dict(mean_us=den, paired=delta, relative_pct=rel_pct, gate_met=met),
                        denominator_lag=dict(mean_us=den_lag, paired=rc.t_interval([a - b for a, b in zip(p1, p2lag)], 4)),
                        switch_delay_effect=rc.t_interval([b - a for a, b in zip(p2, p2lag)], 4),
                        existing_kind="ratio" if existing_ratio else "ms",
                        capture_vs_delayed_kind="ratio" if delayed_ratio else "ms",
                        algos=algos))
    ident = dict(status="PASS" if worst_resid <= IDENTITY_TOL_US else "FAIL", values_checked=n_resid,
                 max_abs_residual_us=worst_resid, tolerance_us=IDENTITY_TOL_US,
                 rule="per eval seed and phase: (RL - P2) = (P2lag - P2) + (RL - P2lag); interval endpoints are not added")
    return cells, ident


def eval_summary_check(eval_out, cells, reps) -> dict:
    """본 평가 요약(있으면)과 기존 포착률·RL − P2·부트스트랩을 맞댄다(같은 식·같은 난수 칸)."""
    path = Path(eval_out) / rc.SUMMARY_DIR / "summary.json"
    if not path.is_file():
        return dict(status="absent", path=ev.rel(path))
    s = cs.read_json(path)
    same_reps = s["statistics"]["bootstrap_reps"] == reps
    main = {(c["variant"], c["scenario"], c["phase"]): c for c in s["capture"]}
    bad, n = [], 0
    for c in cells:
        if c.get("incomplete"):
            continue
        m = main[(c["variant"], c["scenario"], c["phase"])]
        if (m["kind"] == "ratio") != (c["existing_kind"] == "ratio") or m["p2_us"] != c["p2_us"] or m["p1star_us"] != c["p1star_us"]:
            bad.append(f"{c['variant']} {c['phase']}: 칸 종류·기준값")
        for algo, blk in c["algos"].items():
            mb = m["algos"].get(algo, {})
            if blk.get("incomplete") or mb.get("incomplete"):
                if bool(blk.get("incomplete")) != bool(mb.get("incomplete")):
                    bad.append(f"{c['variant']} {c['phase']} {algo}: 값 누락 표시")
                continue
            n += 1
            if not math.isclose(blk["total"]["mean"], mb["diffs"]["P2"]["mean"], rel_tol=1e-12, abs_tol=1e-9):
                bad.append(f"{c['variant']} {c['phase']} {algo}: RL − P2")
            if c["existing_kind"] == "ratio":
                if not math.isclose(blk["existing"]["mean"], mb["capture"]["mean"], rel_tol=1e-12, abs_tol=1e-9):
                    bad.append(f"{c['variant']} {c['phase']} {algo}: 기존 포착률")
                if same_reps and blk["bootstrap"]["existing_capture"] != mb["bootstrap"].get("capture"):
                    bad.append(f"{c['variant']} {c['phase']} {algo}: 기존 포착률 부트스트랩")
            if same_reps and blk["bootstrap"]["diffs"]["P2"] != mb["bootstrap"]["diffs"]["P2"]:
                bad.append(f"{c['variant']} {c['phase']} {algo}: RL − P2 부트스트랩")
    return dict(status="PASS" if not bad else "FAIL", path=ev.rel(path), compared=n, bootstrap_compared=same_reps,
                mismatches=bad)


def action_rows(lag) -> list[dict]:
    """P2지연 실행의 구간별 끔 결정 수(평가 seed 5개 합) — 늦춘 결정이 실제로 걸렸는지 보이는 부록."""
    out = []
    for (variant, lag_us, scenario), by_seed in sorted(lag["values"].items()):
        for label in rc.phase_labels(scenario):
            ds = [by_seed[e]["decision_summary"][label] for e in ev.EVAL_SEEDS]
            out.append(dict(variant=variant, lag_us=lag_us, scenario=scenario, phase=label,
                            decisions=sum(d["decisions"] for d in ds), off=sum(d["off"] for d in ds),
                            switches=sum(d["switches"] for d in ds)))
    return out


def build_summary(lag_plan, lag_out, eval_plan, eval_out, rl, lag, base, *, checks, reps) -> dict:
    n = rc.train_seed_count(eval_plan)
    cells, ident = lag_cells(lag_plan, eval_plan, rl, lag, base, reps=reps)
    checks = dict(checks, identity=ident, eval_summary=eval_summary_check(eval_out, cells, reps))
    return dict(
        format=FORMAT, experiment=EXPERIMENT, decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
        judgement="none — tables only (interpretation: author)", caveat=CAVEAT,
        lag_plan_sha=ev.plan_sha(lag_plan), eval_plan_sha=ev.plan_sha(eval_plan), lag_dir=ev.rel(lag_out),
        eval_dir=ev.rel(eval_out), lag_source_git_commit=lag_plan["git_commit"],
        eval_source_git_commit=eval_plan["git_commit"],
        baselines=dict(lag_plan["baselines"], items_sha256=base["items_sha256"], eval_plan_sha256=base["eval_plan_sha256"],
                       records=base["records"]),
        records=dict(lag=lag["shas"], eval=rl["shas"]), checks=checks,
        not_applicable=lag_plan["not_applicable"], lags_us=list(ev.LAG_US),
        statistics=dict(
            switch_delay_effect="mean_e(L_P2lag - L_P2): paired t interval df 4 over eval seeds (no training seeds)",
            rl_minus_delayed=f"mean_e(L_RL - L_P2lag): per policy paired t df 4; per algorithm mean of {n} policy means, t df {n - 1}",
            total="RL - P2 = switch_delay_effect + rl_minus_delayed per seed (identity checked); intervals are reported per term, "
                  "endpoints are not added",
            capture_vs_delayed="100 * mean(L_P1* - L_RL) / mean(L_P1* - L_P2lag); denominator <= 0 -> ms only (decision 99 text; "
                     "decision-28 gate not applied to this denominator)",
            existing="decision 97 capture (same rules as the RL evaluation summary)",
            bootstrap="two-way, common columns for RL, P1*, P2, P2lag; RNG seed = SHA-256 of the decision-97 cell key "
                      "'97|variant|scenario|phase|algo' (same replicates as the RL evaluation summary, same for both d)",
            t=rc.t_table(n - 1), bootstrap_reps=reps, primary_variant=rc.PRIMARY_VARIANT),
        policies=[dict(name=p["name"], algo=p["algo"], train_seed=p["train_seed"]) for p in eval_plan["policies"]],
        cells=cells, lag_actions=action_rows(lag),
        lag_p95_us={f"{v}|{lag_text(d)}|{sc}|{label}": rc._col(by_seed, rc._p95, label)
                    for (v, d, sc), by_seed in sorted(lag["values"].items()) for label in rc.phase_labels(sc)},
    )


# ======================================================================
# 표 쓰기
# ======================================================================
def _ms(us, d=2) -> str:
    return "—" if us is None else f"{us / 1e3:.{d}f}"


def _ivms(iv, d=2) -> str:
    return "—" if iv is None else f"{iv['mean'] / 1e3:+.{d}f} [{iv['low'] / 1e3:+.{d}f}, {iv['high'] / 1e3:+.{d}f}]"


def _bms(b) -> str:
    return "—" if b is None else f"[{b['low'] / 1e3:+.2f}, {b['high'] / 1e3:+.2f}]"


def _pct(iv) -> str:
    if iv is None:
        return "—"
    m = iv.get("mean", iv.get("pct"))
    return f"{m:.1f} [{iv['low']:.1f}, {iv['high']:.1f}]"


def _bpct(b, den) -> str:
    return f"[{b['low']:.1f}, {b['high']:.1f}]" if b is not None else f"없음(분모 ≤ 0 반복 {den['nonpositive_reps']})"


def markdown(s) -> str:
    c = s["checks"]
    n = rc.train_seed_count(s["policies"])
    df = n - 1
    L = ["# 결정 99 — 늦게 따라가는 오라클(P2-지연)과 포착률 분해 (표만 — 판정 없음)", "",
         f"> **한계**: {s['caveat']}", "",
         f"- P2-지연 계획 SHA `{s['lag_plan_sha'][:12]}…`(기록 {len(s['records']['lag'])}개), 본 평가 계획 SHA `{s['eval_plan_sha'][:12]}…`"
         f"(기록 {len(s['records']['eval'])}개).",
         f"- 점검: d = 0 관문 compat **{c['lag_compat']}** · d = 0 ↔ 본 평가 관문 P2 바이트 동일 **{c['d0_identity']['status']}** · "
         f"첫 구간 일치 **{c['first_phase']['status']}**({c['first_phase']['runs_checked']}회) · 일정 = K15 P2 **{c['schedule']['status']}** · "
         f"항등식 **{c['identity']['status']}**(최대 잔차 {c['identity']['max_abs_residual_us']:.2e} µs) · 본 평가 요약과 기존 포착률 "
         f"**{c['eval_summary']['status']}** · 본 평가 compat **{c['eval_compat']}** · CPython 교차 확인 **{c['eval_crosscheck']}** · "
         f"items.csv **{c['items_consistency']['status']}**.",
         "- 해당 없음: " + "; ".join(f"{x['variant']} {x['scenario']} (P2 전 구간 같은 항목 — 늦춰도 같다)" for x in s["not_applicable"]) + ".",
         "- L = 구간 최악 VO STA p95(ms). 전환 지연 효과 = 평균(L_P2지연 − L_P2) [평가 seed 짝 t 자유도 4]. 지연 일정 대비 RL 차이 = 평균(L_RL − L_P2지연) "
         f"[알고리즘별 학습 seed {n}개 t 자유도 {df}, 정책별 자유도 4]. 지연 일정 기준 포착률 = 100 × 평균(L_P1\\* − L_RL) / 평균(L_P1\\* − L_P2지연)(분모 ≤ 0이면 —). "
         "기존 포착률 = 결정 97. 부트 = 공통 열 이원 부트스트랩 "
         f"{s['statistics']['bootstrap_reps']}회 2.5–97.5 %(본 평가 요약과 같은 반복). **구간 끝점끼리는 더하지 않는다** — 총차 RL − P2는 두 항의 합(seed별 항등식), "
         "구간은 항마다 따로.",
         f"- 주표 t 구간(자유도 {df}) = 평가 seed 19–23 고정 조건에서 학습 seed {n}개 변동만, 정책별(자유도 4) = 평가 seed 5개 델타 근사(전환 지연 효과는 "
         f"평가 seed 짝 차이 t), 이원 부트스트랩 = 공통 열 재표집 탐색적 민감도. 범위: S3a·16000 B·학습 seed {n}·d 2개.", ""]
    for variant in rc.VARIANTS:
        vc = [x for x in s["cells"] if x["variant"] == variant]
        if not vc:
            continue
        L += [f"## {rc.VARIANT_TEXT[variant]}", "",
              "| 구간 | d | P1\\* / P2 / P2-지연 (ms) | 분모 P1\\* − P2 · P1\\* − P2-지연 (ms) [df4] | 전환 지연 효과 ms [df4] · 부트 "
              f"(전환 시각 강제 지연 효과 — 상한 아님) | 알고리즘 | 지연 일정 대비 RL 차이 ms [t df{df}] · 부트 (관측·전략·이월 차이 포함 — 순수 학습 실패 아님) | "
              f"총차 RL − P2 ms [t df{df}] | 지연 일정 기준 포착률 % [t df{df}] · 부트 | 기존 포착률 % [t df{df}] · 부트 | 정책별 지연 일정 대비 RL 차이 ms [df4] / 지연 일정 기준 포착률 % [df4] |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for x in vc:
            if x.get("incomplete"):
                L.append(f"| {x['phase']} | {lag_text(x['lag_us'])} | P2-지연 값 누락 | | | | | | | | |")
                continue
            den, dl = x["denominator"], x["denominator_lag"]
            gate = "" if den["gate_met"] else " (관문 미충족)"
            head = (f"| {x['phase']} | {lag_text(x['lag_us'])} | {x['p1star_item']} {_ms(x['p1star_mean_us'])} / {x['p2_item']} "
                    f"{_ms(x['p2_mean_us'])} / {_ms(x['p2lag_mean_us'])} | {_ivms(den['paired'])}{gate} · {_ivms(dl['paired'])} |")
            for algo, blk in x["algos"].items():
                if blk.get("incomplete"):
                    L.append(head + f" {_ivms(x['switch_delay_effect'])} | {ev.ALGO_LABEL[algo]} | 값 누락 | | | | |")
                    head = "| | | | |"
                    continue
                b = blk["bootstrap"]
                struct = f"{_ivms(x['switch_delay_effect'])} · {_bms(b['switch_delay_effect'])}"
                react = (f"{_pct(blk['capture_vs_delayed'])} · {_bpct(b['capture_vs_delayed'], b['denominator_lag'])}"
                         if x["capture_vs_delayed_kind"] == "ratio" else "— (분모 ≤ 0, ms만)")
                exist = (f"{_pct(blk['existing'])} · {_bpct(b['existing_capture'], b['denominator'])}"
                         if x["existing_kind"] == "ratio" else "— (ms 칸)")
                per = ", ".join(f"{n} {_ivms(v['rl_minus_delayed'])}"
                                + (f" / {_pct(v['capture_vs_delayed_eval_interval'])}" if x["capture_vs_delayed_kind"] == "ratio" else "")
                                for n, v in blk["policies"].items())
                L.append(head + f" {struct} | {ev.ALGO_LABEL[algo]} | {_ivms(blk['rl_minus_delayed'])} · {_bms(b['diffs']['P2lag'])} | "
                         f"{_ivms(blk['total'])} | {react} | {exist} | {per} |")
                head = "| | | | |"
        L.append("")
    L += ["## 부록 A — P2-지연 구간 p95 seed별 (ms, 평가 seed 19–23)", "", "| 판 | d | 시나리오 | 구간 | 19 | 20 | 21 | 22 | 23 |",
          "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for key, vals in s["lag_p95_us"].items():
        v, d, sc, ph = key.split("|")
        L.append(f"| {v} | {d} | {sc} | {ph} | " + " | ".join(_ms(x) for x in vals) + " |")
    L += ["", "## 부록 B — P2-지연 실행의 구간별 결정 (평가 seed 5개 합)", "", "| 판 | d | 시나리오 | 구간 | 결정 | 끔 | 바꿈 |",
          "|---|---|---|---|---:|---:|---:|"]
    for r in s["lag_actions"]:
        L.append(f"| {r['variant']} | {lag_text(r['lag_us'])} | {r['scenario']} | {r['phase']} | {r['decisions']} | {r['off']} | "
                 f"{r['switches']} |")
    return "\n".join(L) + "\n"


CSV_COLUMNS = ("variant", "lag_us", "scenario", "phase", "algo", "policy", "train_seed", "p1star_mean_us", "p2_mean_us",
               "p2lag_mean_us", "denominator_mean_us", "denominator_lag_mean_us", "gate_met", "switch_delay_effect_mean_us",
               "switch_delay_effect_low_us", "switch_delay_effect_high_us", "rl_minus_delayed_mean_us", "rl_minus_delayed_low_us", "rl_minus_delayed_high_us",
               "total_mean_us", "capture_vs_delayed_pct", "capture_vs_delayed_low", "capture_vs_delayed_high", "existing_pct", "existing_low",
               "existing_high", "boot_switch_delay_effect_low_us", "boot_switch_delay_effect_high_us", "boot_rl_minus_delayed_low_us",
               "boot_rl_minus_delayed_high_us", "boot_capture_vs_delayed_low", "boot_capture_vs_delayed_high")


def csv_rows(s) -> list[dict]:
    rows = []
    seeds = {p["name"]: p["train_seed"] for p in s["policies"]}
    for c in s["cells"]:
        if c.get("incomplete"):
            continue
        base = dict(variant=c["variant"], lag_us=c["lag_us"], scenario=c["scenario"], phase=c["phase"],
                    p1star_mean_us=c["p1star_mean_us"], p2_mean_us=c["p2_mean_us"], p2lag_mean_us=c["p2lag_mean_us"],
                    denominator_mean_us=c["denominator"]["mean_us"], denominator_lag_mean_us=c["denominator_lag"]["mean_us"],
                    gate_met=c["denominator"]["gate_met"], switch_delay_effect_mean_us=c["switch_delay_effect"]["mean"],
                    switch_delay_effect_low_us=c["switch_delay_effect"]["low"], switch_delay_effect_high_us=c["switch_delay_effect"]["high"])
        for algo, blk in c["algos"].items():
            if blk.get("incomplete"):
                continue
            b = blk["bootstrap"]
            rx, ex = blk.get("capture_vs_delayed"), blk.get("existing")
            rows.append(dict(base, algo=algo, policy="ALL", train_seed="", rl_minus_delayed_mean_us=blk["rl_minus_delayed"]["mean"],
                             rl_minus_delayed_low_us=blk["rl_minus_delayed"]["low"], rl_minus_delayed_high_us=blk["rl_minus_delayed"]["high"],
                             total_mean_us=blk["total"]["mean"],
                             capture_vs_delayed_pct=None if rx is None else rx["mean"], capture_vs_delayed_low=None if rx is None else rx["low"],
                             capture_vs_delayed_high=None if rx is None else rx["high"],
                             existing_pct=None if ex is None else ex["mean"], existing_low=None if ex is None else ex["low"],
                             existing_high=None if ex is None else ex["high"],
                             boot_switch_delay_effect_low_us=b["switch_delay_effect"]["low"], boot_switch_delay_effect_high_us=b["switch_delay_effect"]["high"],
                             boot_rl_minus_delayed_low_us=b["diffs"]["P2lag"]["low"], boot_rl_minus_delayed_high_us=b["diffs"]["P2lag"]["high"],
                             boot_capture_vs_delayed_low=(b["capture_vs_delayed"] or {}).get("low"),
                             boot_capture_vs_delayed_high=(b["capture_vs_delayed"] or {}).get("high")))
            for name, v in blk["policies"].items():
                ri, ei = v.get("capture_vs_delayed_eval_interval"), v.get("existing_eval_interval")
                rows.append(dict(base, algo=algo, policy=name, train_seed=seeds[name], rl_minus_delayed_mean_us=v["rl_minus_delayed"]["mean"],
                                 rl_minus_delayed_low_us=v["rl_minus_delayed"]["low"], rl_minus_delayed_high_us=v["rl_minus_delayed"]["high"],
                                 total_mean_us=v["total"]["mean"], capture_vs_delayed_pct=v.get("capture_vs_delayed_pct"),
                                 capture_vs_delayed_low=None if ri is None else ri["low"], capture_vs_delayed_high=None if ri is None else ri["high"],
                                 existing_pct=v.get("existing_pct"), existing_low=None if ei is None else ei["low"],
                                 existing_high=None if ei is None else ei["high"]))
    return rows


# ======================================================================
# summarize
# ======================================================================
def summarize(out, *, eval_out, k15_dir=None, k14_dir=None, crosscheck_path=None, skip_crosscheck=None,
              reps=rc.BOOTSTRAP_REPS, overwrite=False) -> dict:
    """결정 99 요약(CPython). 점검(모듈 독스트링 ①–⑥) 중 하나라도 실패하면 거부. 이미 있으면 `overwrite` 없이는 거부."""
    cs.require_cpython("summarize")
    out, eval_out = Path(out), Path(eval_out)
    lag_plan = load_lagged_plan(out)
    eval_plan = ev.load_plan(eval_out / ev.PLAN_JSON)
    if eval_plan.get("plan_kind") is not None:
        raise ValueError(f"{eval_out}: 본 평가 계획이 아니다(plan_kind {eval_plan.get('plan_kind')})")
    if not ev.gate_passed(out / ev.COMPAT_JSON, lag_plan, out):
        raise ValueError("P2-지연 계획의 d = 0 관문 compat PASS가 없다 — 요약하지 않는다")
    eval_compat, eval_cross = rc._check_reports(eval_plan, eval_out, crosscheck_path=crosscheck_path,
                                                skip_crosscheck=skip_crosscheck)
    k15_dir = k15_dir or lag_plan["baselines"]["k15"]
    k14_dir = k14_dir or lag_plan["baselines"]["k14"]
    for name, mine in (("k15", k15_dir), ("k14", k14_dir)):
        if ev.resolve(mine).resolve() != ev.resolve(eval_plan["baselines"][name]).resolve():
            raise ValueError(f"{name}: P2-지연 요약의 기준 폴더({mine})가 본 평가 계획의 것({eval_plan['baselines'][name]})과 다르다")
    rc.train_seed_count(eval_plan)  # 결정 61·118: 알고리즘마다 같은 학습 seed n개(섞이면 거부)
    rl = rc.load_rl(eval_plan, eval_out)
    lag = load_lag(lag_plan, out)
    base = rc.load_baselines(k15_dir, k14_dir)
    checks = dict(lag_compat="PASS", eval_compat=eval_compat, eval_crosscheck=eval_cross,
                  items_consistency=rc.check_items(base), schedule=schedule_check(lag_plan, base),
                  d0_identity=d0_identity(out, lag_plan, eval_out, eval_plan), first_phase=first_phase_check(lag, base))
    s = build_summary(lag_plan, out, eval_plan, eval_out, rl, lag, base, checks=checks, reps=reps)
    s = json.loads(cs.canonical(s))
    failed = [k for k in ("d0_identity", "first_phase", "identity", "eval_summary")
              if s["checks"][k]["status"] == "FAIL"]
    d = out / SUMMARY_DIR
    if (d / "summary.json").exists() and not overwrite:
        raise ValueError(f"{d}/summary.json이 이미 있다 — 덮어쓰지 않는다(--overwrite)")
    d.mkdir(parents=True, exist_ok=True)
    if failed:
        # 실패도 기록은 남긴다(무엇이 어긋났는지) — 표는 쓰지 않는다.
        cs.atomic_json(d / "failed_checks.json", dict(failed=failed, checks=s["checks"]))
        raise ValueError(f"결정 99 요약 점검 실패: {failed} — {d / 'failed_checks.json'}")
    cs.atomic_json(d / "summary.json", s)
    (d / "summary.md").write_text(markdown(s), encoding="utf-8")
    (d / CSV_LAG).write_text(rc.csv_text(CSV_COLUMNS, csv_rows(s)), encoding="utf-8")
    return s


# ======================================================================
# audit — 요약 코드를 쓰지 않는 독립 재계산
# ======================================================================
#: 감사 전용 t_{0.975} 표(요약 코드와 따로 적은 교과서 값, 소수 3자리) — 자유도 1–9 = 학습 seed 2–10과 평가 seed 5.
_Q_T = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def _q_mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def _q_ci(xs):
    xs = list(xs)
    m = _q_mean(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    h = _Q_T[len(xs) - 1] * sd / math.sqrt(len(xs))
    return m, m - h, m + h, sd


def _q_pct(values, q):
    xs = sorted(values)
    if not xs:
        return None
    r = q / 100.0 * (len(xs) - 1)
    lo, hi = int(math.floor(r)), int(math.ceil(r))
    return float(xs[lo]) if lo == hi else float(xs[lo] + (xs[hi] - xs[lo]) * (r - lo))


def _q_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _q_phase_p95(samples, start, end, stas):
    per = {i: [] for i in stas}
    for (ws, we), w in zip(samples["bounds"], samples["windows"]):
        if start <= ws and we <= end:
            for k, xs in w.items():
                if int(k) in per:
                    per[int(k)].extend(xs)
    vals = [_q_pct(v, 95.0) for v in per.values()]
    return None if any(v is None for v in vals) else max(vals)


def _q_record(out: Path, tid: str):
    rec = json.loads((out / "tasks" / f"{tid}.json").read_bytes())
    raw = (out / rec["samples"]["path"]).read_bytes()
    return rec, raw


def audit(out, *, eval_out=None, k15_dir=None, reps=None) -> tuple[int, dict]:
    """summary.json을 기록에서 다시 계산해 맞댄다(요약 함수 미사용). 0 = PASS."""
    cs.require_cpython("audit")
    out = Path(out)
    lag_plan = json.loads((out / ev.PLAN_JSON).read_bytes())
    s = json.loads((out / SUMMARY_DIR / "summary.json").read_bytes())
    eval_out = Path(eval_out) if eval_out else ev.resolve(s["eval_dir"])
    eval_plan = json.loads((eval_out / ev.PLAN_JSON).read_bytes())
    reps = reps or s["statistics"]["bootstrap_reps"]
    findings = []
    bad = findings.append
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    lag_digest, eval_digest = sha(cs.canonical(lag_plan)), sha(cs.canonical(eval_plan))
    if s["lag_plan_sha"] != lag_digest or s["eval_plan_sha"] != eval_digest:
        bad("summary의 계획 SHA ≠ 계획 파일")
    phase_us = ev.EPISODE_US // 3
    seeds = list(ev.EVAL_SEEDS)

    # ---- P2-지연 계획의 모양: 적용 시나리오 × 판 2 × d 2 × seed 5, 일정 = K15 P2 기록 ----
    tasks = {t["task_id"]: t for t in lag_plan["tasks"]}
    p2rec = {}
    for key, info in s["baselines"]["records"].items():
        v, p, sc, e = key.split("|")
        if p == "P2":
            p2rec[(v, sc, int(e))] = info
    applicable = {}
    for v in ("beguard", "original"):
        for sc in ev.SCENARIOS:
            scheds = [json.loads(ev.resolve(p2rec[(v, sc, e)]["path"]).read_bytes())["result"]["schedule"] for e in seeds]
            applicable[(v, sc)] = any(len(set(x)) > 1 for x in scheds)
    want = {(v, d, sc, e) for (v, sc), ok in applicable.items() if ok for d in (500_000, 1_000_000) for e in seeds}
    got = {(t["variant"], t["lag_us"], t["scenario"], t["seed"]) for t in tasks.values() if t["group"] == "lagged"}
    if got != want or len(lag_plan["subsets"]["lagged"]) != len(want):
        bad("P2-지연 작업 집합 ≠ 적용 판·시나리오 × d {0.5, 1.0} s × seed 19–23")
    na = {(x["variant"], x["scenario"]) for x in s["not_applicable"]}
    if na != {k for k, ok in applicable.items() if not ok}:
        bad("summary의 '해당 없음' ≠ K15 P2 일정이 바뀌지 않는 판·시나리오")

    # ---- P2-지연 기록: SHA·계보·원표본 p95·결정 행의 일정 ----
    lagv, lag_first = {}, {}
    for tid in lag_plan["subsets"]["lagged"]:
        t = tasks[tid]
        rec, raw = _q_record(out, tid)
        res = rec["result"]
        if sha(cs.canonical(res)) != rec["result_sha"] or s["records"]["lag"].get(tid) != rec["result_sha"]:
            bad(f"{tid}: result_sha")
        if (rec.get("task") != t or res.get("task") != t or rec.get("plan_sha") != lag_digest
                or (rec.get("runtime") or {}).get("source_sha") != lag_plan["source_sha"]):
            bad(f"{tid}: 기록의 task·plan_sha·소스 SHA가 계획과 다르다")
        if sha(raw) != rec["samples"]["sha256"]:
            bad(f"{tid}: samples sha")
        ref = json.loads(ev.resolve(p2rec[(t["variant"], t["scenario"], t["seed"])]["path"]).read_bytes())
        if ref["result"]["schedule"] != t["schedule"]:
            bad(f"{tid}: 일정 ≠ K15 P2 기록")
        sched = t["schedule"]
        lagged_n = 0
        for r in res["decisions"]:
            idx = min(len(sched) - 1, max(0, r["start_us"] - t["lag_us"]) // phase_us)
            if r["label"] != sched[idx]:
                bad(f"{tid}: 창 {r['window']} 항목 {r['label']} ≠ 늦춘 일정 {sched[idx]}")
            lagged_n += r["label"] != sched[min(len(sched) - 1, r["start_us"] // phase_us)]
        # 바뀌는 경계 2개 × (d / 500 ms) 결정이 늦춘 항목이어야 한다(경계에서 항목이 실제로 바뀌는 경우)
        boundaries = sum(1 for a, b in zip(sched, sched[1:]) if a != b)
        if lagged_n != boundaries * (t["lag_us"] // ev.DECISION_US):
            bad(f"{tid}: 늦춘 결정 수 {lagged_n} ≠ {boundaries} × {t['lag_us'] // ev.DECISION_US}")
        samples = json.loads(gzip.decompress(raw))
        for p in res["phases"]:
            v = _q_phase_p95(samples, p["start_us"], p["end_us"], p["kpi_sta_ids"])
            if not _q_close(v, p["worst_vo_p95_us"]):
                bad(f"{tid} {p['label']}: 원표본 p95 {v} ≠ 기록 {p['worst_vo_p95_us']}")
            lagv[(t["variant"], t["lag_us"], t["scenario"], p["label"], t["seed"])] = v
        # 첫 구간 일치 — K15 P2 기록과 정확히
        a, b = res["phases"][0], ref["result"]["phases"][0]
        same = all(a.get(k) == b.get(k) for k in ("worst_vo_p95_us", "be_success_bytes", "be_txop_attempts", "ds_cts",
                                                  "vo_drops", "start_us", "end_us", "kpi_sta_ids"))
        same = same and ((res.get("phase_events") or {}).get(b["label"])
                         == (ref["result"].get("phase_events") or {}).get(b["label"]))
        lag_first[tid] = same
        if not same:
            bad(f"{tid}: 첫 구간 값이 K15 P2 기록과 다르다")
    if (s["checks"]["first_phase"]["status"] == "PASS") != all(lag_first.values()):
        bad("summary의 첫 구간 일치 상태 ≠ 다시 본 결과")

    # ---- d = 0: 관문 compat과 본 평가 관문 P2와의 바이트 동일 ----
    comp = json.loads((out / ev.COMPAT_JSON).read_bytes())
    if comp.get("status") != "PASS" or comp.get("plan_sha") != lag_digest:
        bad("d = 0 관문 compat이 PASS가 아니거나 다른 계획")
    g_rec, g_raw = _q_record(out, ev.LAG_GATE_ID)
    e_rec, e_raw = _q_record(eval_out, ev.EVAL_GATE_P2_ID)
    if tasks[ev.LAG_GATE_ID].get("lag_us") != 0:
        bad("d = 0 관문 작업의 lag_us ≠ 0")
    ga = {k: v for k, v in g_rec["result"].items() if k != "task"}
    ea = {k: v for k, v in e_rec["result"].items() if k != "task"}
    if cs.canonical(ga) != cs.canonical(ea) or json.loads(gzip.decompress(g_raw)) != json.loads(gzip.decompress(e_raw)):
        bad("d = 0 실행이 본 평가 관문 P2 기록과 바이트 동일하지 않다")

    # ---- RL 기록 ----
    eval_tasks = {t["task_id"]: t for t in eval_plan["tasks"]}
    rlv = {}
    for tid in eval_plan["subsets"]["evaluation"]:
        rec, raw = _q_record(eval_out, tid)
        res = rec["result"]
        if sha(cs.canonical(res)) != rec["result_sha"] or s["records"]["eval"].get(tid) != rec["result_sha"]:
            bad(f"{tid}: result_sha")
        if rec.get("task") != eval_tasks[tid] or rec.get("plan_sha") != eval_digest:
            bad(f"{tid}: 본 평가 기록의 계보")
        samples = json.loads(gzip.decompress(raw))
        t = eval_tasks[tid]
        for p in res["phases"]:
            v = _q_phase_p95(samples, p["start_us"], p["end_us"], p["kpi_sta_ids"])
            if not _q_close(v, p["worst_vo_p95_us"]):
                bad(f"{tid} {p['label']}: 원표본 p95")
            rlv[(t["policy"], t["scenario"], p["label"], t["seed"])] = v

    # ---- 기준 기록 ----
    base = {}
    for key, info in s["baselines"]["records"].items():
        v, p, sc, e = key.split("|")
        rec = json.loads(ev.resolve(info["path"]).read_bytes())
        if sha(cs.canonical(rec["result"])) != info["result_sha"]:
            bad(f"기준 기록 {key}: result_sha")
        for ph in rec["result"]["phases"]:
            base[(v, p, sc, ph["label"], int(e))] = ph["worst_vo_p95_us"]
    # 기준 기록 지도(summary의 경로)를 그대로 믿지 않는다 — P1*·P2 seed 값·항목·관문 표시를 K15 `items.csv`(계획에 적힌 K15 폴더, csv 직접
    # 읽기)와 맞댄다. 지도가 판·정책·seed를 뒤바꿔 가리키면 여기서 걸린다(적대적 검증 2026-11-09).
    items_csv = ev.resolve(lag_plan["baselines"]["k15"]) / "main" / "summary" / "items.csv"
    items = {}
    with items_csv.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["payload"] == str(ev.PAYLOAD) and r["menu"] == "k15":
                items[(r["variant"], r["policy"], r["scenario"], r["phase"])] = r
    for c in s["cells"]:
        for pol, item_key in (("P1star", "p1star_item"), ("P2", "p2_item")):
            row = items.get((c["variant"], pol, c["scenario"], c["phase"]))
            if row is None:
                bad(f"{c['variant']} {pol} {c['phase']}: K15 items.csv 행 없음")
                continue
            from_items = [float(row[f"p95_seed{e}_us"]) for e in seeds]
            if ([base.get((c["variant"], pol, c["scenario"], c["phase"], e)) for e in seeds] != from_items
                    or row["item"] != c[item_key]):
                bad(f"{c['variant']} {pol} {c['phase']}: 기준 기록 값·항목 ≠ K15 items.csv")
        prow = items.get((c["variant"], "P1star", c["scenario"], c["phase"]))
        if prow is not None and not c.get("incomplete") and (prow["gate_met"] == "true") != c["denominator"]["gate_met"]:
            bad(f"{c['variant']} {c['phase']}: 결정 28 관문 표시 ≠ K15 items.csv")

    # ---- 칸 다시 계산 ----
    pols = {}
    for p in eval_plan["policies"]:
        pols.setdefault(p["algo"], []).append(p)
    for a in pols:
        pols[a].sort(key=lambda p: p["train_seed"])
    want_cells = {(v, d, sc, f"p{i + 1}-{c.replace('_', '-')}") for (v, d, sc, _e) in want
                  for i, c in enumerate(ev.PHASE_COMPOSITIONS[sc])}
    if {(c["variant"], c["lag_us"], c["scenario"], c["phase"]) for c in s["cells"]} != want_cells:
        bad("summary 칸 집합 ≠ 적용 판·시나리오 × d × 구간")
    worst = 0.0
    for c in s["cells"]:
        v, d, sc, ph = c["variant"], c["lag_us"], c["scenario"], c["phase"]
        p1 = [base[(v, "P1star", sc, ph, e)] for e in seeds]
        p2 = [base[(v, "P2", sc, ph, e)] for e in seeds]
        pl = [lagv[(v, d, sc, ph, e)] for e in seeds]
        if any(x is None for x in pl):
            if not c.get("incomplete"):
                bad(f"{v} {d} {ph}: P2-지연 값 누락이 표시되지 않았다")
            continue
        dm, dlo, _, _ = _q_ci([a - b for a, b in zip(p1, p2)])
        exist_ratio = 100 * (_q_mean(p1) - _q_mean(p2)) / _q_mean(p2) >= 10.0 and dlo > 0 and dm > 0
        dl = _q_mean(a - b for a, b in zip(p1, pl))
        react_ratio = dl > 0
        if exist_ratio != (c["existing_kind"] == "ratio") or react_ratio != (c["capture_vs_delayed_kind"] == "ratio"):
            bad(f"{v} {d} {ph}: 칸 종류")
        if not (_q_close(dm, c["denominator"]["mean_us"]) and _q_close(dl, c["denominator_lag"]["mean_us"])):
            bad(f"{v} {d} {ph}: 분모")
        sm, slo, shi, _ = _q_ci([b - a for a, b in zip(p2, pl)])
        if not (_q_close(sm, c["switch_delay_effect"]["mean"]) and _q_close(slo, c["switch_delay_effect"]["low"])
                and _q_close(shi, c["switch_delay_effect"]["high"])):
            bad(f"{v} {d} {ph}: 전환 지연 효과")
        for algo, ps in pols.items():
            blk = c["algos"][algo]
            rows = [[rlv[(p["name"], sc, ph, e)] for e in seeds] for p in ps]
            if any(x is None for row in rows for x in row):
                if not blk.get("incomplete"):
                    bad(f"{v} {d} {ph} {algo}: 값 누락이 표시되지 않았다")
                continue
            learn, tot, rx, ex = [], [], [], []
            for p, rl in zip(ps, rows):
                pb = blk["policies"][p["name"]]
                for x, a, b in zip(rl, p2, pl):
                    worst = max(worst, abs((x - a) - ((b - a) + (x - b))))
                lm, llo, lhi, _ = _q_ci([x - y for x, y in zip(rl, pl)])
                learn.append(lm)
                tot.append(_q_mean(x - y for x, y in zip(rl, p2)))
                if not (_q_close(lm, pb["rl_minus_delayed"]["mean"]) and _q_close(llo, pb["rl_minus_delayed"]["low"])
                        and _q_close(lhi, pb["rl_minus_delayed"]["high"])):
                    bad(f"{v} {d} {ph} {p['name']}: 지연 일정 대비 RL 차이")
                for flag, den_vals, name, acc in ((react_ratio, pl, "capture_vs_delayed", rx), (exist_ratio, p2, "existing", ex)):
                    if not flag:
                        if pb.get(f"{name}_pct") is not None:
                            bad(f"{v} {d} {ph} {p['name']}: {name} 비율이 ms 칸에 있다")
                        continue
                    dd = _q_mean(a - b for a, b in zip(p1, den_vals))
                    r = _q_mean(a - x for a, x in zip(p1, rl)) / dd
                    acc.append(100 * r)
                    z = [((a - x) - r * (a - b)) / dd for a, x, b in zip(p1, rl, den_vals)]
                    h = 100 * _q_ci(z)[3] * _Q_T[4] / math.sqrt(5)
                    ci = pb[f"{name}_eval_interval"]
                    if not (_q_close(100 * r, pb[f"{name}_pct"]) and _q_close(100 * r - h, ci["low"])
                            and _q_close(100 * r + h, ci["high"])):
                        bad(f"{v} {d} {ph} {p['name']}: {name} 포착률·정책별 구간")
            for name, vals, flag in (("rl_minus_delayed", learn, True), ("total", tot, True), ("capture_vs_delayed", rx, react_ratio),
                                     ("existing", ex, exist_ratio)):
                if not flag:
                    if blk.get(name) is not None:
                        bad(f"{v} {d} {ph} {algo}: {name}이 ms 칸에 있다")
                    continue
                m, lo, hi, _ = _q_ci(vals)
                if not (_q_close(m, blk[name]["mean"]) and _q_close(lo, blk[name]["low"]) and _q_close(hi, blk[name]["high"])):
                    bad(f"{v} {d} {ph} {algo}: {name} t 구간(자유도 {len(vals) - 1})")
            # 부트스트랩 — 같은 난수 규약(행 R번 다음 열 C번), 다른 코드
            rng = random.Random(int(hashlib.sha256(f"97|{v}|{sc}|{ph}|{algo}".encode()).hexdigest()[:16], 16))
            R, C = len(rows), len(rows[0])
            st, lq, rc_, ec_ = [], [], [], []
            nl = ne = 0
            for _ in range(reps):
                ri = [rng.randrange(R) for _ in range(R)]
                ci = [rng.randrange(C) for _ in range(C)]
                rb = _q_mean(rows[r][k] for r in ri for k in ci)
                b1, b2, bl = (_q_mean(x[k] for k in ci) for x in (p1, p2, pl))
                st.append(bl - b2)
                lq.append(rb - bl)
                if b1 - bl > 0:
                    rc_.append(100 * (b1 - rb) / (b1 - bl))
                else:
                    nl += 1
                if b1 - b2 > 0:
                    ec_.append(100 * (b1 - rb) / (b1 - b2))
                else:
                    ne += 1
            bs = blk["bootstrap"]
            for got_iv, xs, label in ((bs["switch_delay_effect"], st, "전환 지연 효과"), (bs["diffs"]["P2lag"], lq, "지연 일정 대비 RL 차이")):
                if not (_q_close(_q_pct(xs, 2.5), got_iv["low"]) and _q_close(_q_pct(xs, 97.5), got_iv["high"])):
                    bad(f"{v} {d} {ph} {algo}: 부트스트랩 {label}")
            for got_iv, xs, n_bad, label in ((bs["capture_vs_delayed"], rc_, nl, "지연 일정 기준"),
                                             (bs["existing_capture"], ec_, ne, "기존")):
                if n_bad:
                    if got_iv is not None:
                        bad(f"{v} {d} {ph} {algo}: 부트스트랩 {label} — 분모 ≤ 0 반복이 있는데 구간이 있다")
                elif got_iv is None or not (_q_close(_q_pct(xs, 2.5), got_iv["low"])
                                            and _q_close(_q_pct(xs, 97.5), got_iv["high"])):
                    bad(f"{v} {d} {ph} {algo}: 부트스트랩 {label} 포착률")
    if worst > IDENTITY_TOL_US:
        bad(f"항등식 잔차 {worst} µs > {IDENTITY_TOL_US}")

    status = "PASS" if not findings else "FAIL"
    report = dict(format=FORMAT, experiment=EXPERIMENT, status=status, lag_plan_sha=lag_digest, eval_plan_sha=eval_digest,
                  summary_sha256=cs.file_sha(out / SUMMARY_DIR / "summary.json"), findings=findings[:200],
                  n_findings=len(findings), identity_max_abs_residual_us=worst, checked_utc=cs.utc_now(),
                  rule="independent recomputation from records (phase p95 from raw window samples, lagged schedule from "
                       "decision rows, first-phase equality with K15 P2 records, d = 0 byte identity, S3b not applicable "
                       "from K15 schedules), own statistics code with the same RNG convention; tolerance rel/abs 1e-9")
    cs.atomic_json(out / SUMMARY_DIR / "audit.json", report)
    return (0 if status == "PASS" else 1), report


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("summarize")
    p.add_argument("--out", required=True, help="P2-지연 결과 폴더 (plan-lagged)")
    p.add_argument("--eval", required=True, help="RL 본 평가 결과 폴더 (rl_eval_s3_…)")
    p.add_argument("--k15", default=None, help="기본: P2-지연 계획에 적힌 경로")
    p.add_argument("--k14", default=None)
    p.add_argument("--crosscheck", default=None, help="본 평가 CPython 교차 확인 보고 (기본 <eval>/crosscheck.json)")
    p.add_argument("--skip-crosscheck", default=None, metavar="REASON")
    p.add_argument("--bootstrap-reps", type=int, default=rc.BOOTSTRAP_REPS)
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("audit")
    p.add_argument("--out", required=True)
    p.add_argument("--eval", default=None, help="기본: summary에 적힌 경로")
    args = ap.parse_args(argv)
    if args.cmd == "summarize":
        s = summarize(args.out, eval_out=args.eval, k15_dir=args.k15, k14_dir=args.k14, crosscheck_path=args.crosscheck,
                      skip_crosscheck=args.skip_crosscheck, reps=args.bootstrap_reps, overwrite=args.overwrite)
        print(f"summary: {len(s['cells'])}칸, P2-지연 기록 {len(s['records']['lag'])}개 → {Path(args.out) / SUMMARY_DIR}")
        return 0
    if args.cmd == "audit":
        code, rep = audit(args.out, eval_out=args.eval)
        print(json.dumps(dict(status=rep["status"], n_findings=rep["n_findings"], findings=rep["findings"][:20]),
                         ensure_ascii=False, indent=1))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
