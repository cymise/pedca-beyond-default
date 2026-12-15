"""결정 106 — 규칙 기준선(P-rule)의 S3 요약(규칙 포착률·RL − 규칙·BE 비용·묶음 완료·행동·활성 수 분포)과 독립 재계산(audit).

**판정하지 않는다** — 표와 점검만. 해석·판정은 저자. 설계·통계는 DESIGN-agent-policy §7.20, 기호 GLOSSARY §4(P-rule)·§14.

입력
----
- 규칙 기록: `eval_menu_rl_s3.py plan-rule`의 결과 폴더(`plan.json` — plan_kind rule-baseline, `tasks/`·`samples/`, 관문 `compat.json` PASS).
- RL 평가 기록: 본 평가 폴더(`rl_eval_s3_…` — 계획·60 기록·관문 compat PASS·CPython 교차 확인 PASS, 결정 97).
- 분모·기준선: K15·K14 S3 기록(본 평가 요약과 같은 읽기 — `rl_capture.load_baselines`·`check_items`). 두 계획의 K15·K14 폴더가 같아야 한다.

규칙 (결정 106 — 결과 전에 고정)
--------------------------------
결정마다(500 ms) RL과 같은 관측(직전 1 s 창)의 활성 P-EDCA 지원 STA 수가 8 이상이면 끔(`nopedca_be3`), 아니면 VO4·BE12 조성의 K = 15
P2 항목(BE 보호 판 M6+BE5, 원래 판 M2+BE5). 러너가 결정마다 쓴 수를 결정 행 `active_pedca`에 남기고 낸 항목 = 규칙(수)을 측정 때 확인한다.

**메뉴 v3(K = 13, 결정 135 ②)**: 규칙의 모양은 같고 항목은 K13 P2 기록에서 다시 읽는다 — 낮은 수 = VO4·BE12 조성의 P2 항목, 높은 수 = VO12
두 조성의 P2 항목(다르면 VO12·BE12의 것, 결정 111과 같은 읽기). 계획이 `rule_high_items`·`rule_fixed_item`을 싣고(`eval_menu_rl_s3.rule_spec_of`),
이 모듈의 점검·감사는 기대 이름(`RULE_EXPECTED_ON_ITEM`) 대신 그 읽기를 기록에서 다시 해 맞댄다. 두 항목이 같으면 "규칙 = 고정 항목"으로 표시한다.

통계 (결정 106 → 결정 97 구조 그대로, L = 구간 최악 VO STA p95, 평가 seed 19–23 짝)
------------------------------------------------------------------------------
- **규칙 포착률** = 100 × 평균(L_P1\\* − L_규칙) / 평균(L_P1\\* − L_P2) — 평균끼리의 비. 칸 분류(비율 칸·ms 칸)는 결정 97 그대로(분모 > 0이고
  결정 28 관문 충족일 때만 비율). 구간 = 평가 seed 5개의 델타(선형화) 근사, 자유도 4(t = 2.776) — `rl_capture.capture_eval_interval`.
- **규칙 − P2·규칙 − P1\\***(ms) — 평가 seed 짝 차이 t 구간(자유도 4). ms 칸에서는 이것이 칸의 값이다.
- **RL − 규칙**(ms, 알고리즘별 — TabularQ·DQN): 학습 seed n개(각각 평가 seed 5개 평균 — 결정 61의 3개, 결정 118 (라) 뒤 5개)의 t 구간
  (자유도 n − 1, 평가 seed 고정 조건 — `rl_capture.train_seed_count`가 알고리즘마다 같은 n인지 확인), 정책별 짝 t
  (자유도 4), 공통 열 이원 부트스트랩 — `rl_capture.comparison_block`(본 평가의 RL − P0·AGILE과 같은 함수). 난수 seed = 칸 이름
  `106|판|시나리오|구간|알고리즘`의 SHA-256.
- 나란히: RL 포착률(결정 97 — 같은 식, 비율 칸만, 알고리즘별 t 자유도 n − 1).
- 보조: BE 비용(결정 44·47 — P0 대비 BE 성공 바이트 %, 평균끼리, 10 % 이상 감소 ⚑, `rl_capture`의 BE 표와 같은 함수), 16000 B 묶음 완료 p95
  (결정 73), 구간별 행동 분포(`rl_capture._action_agg`), 결정마다 본 활성 수의 분포.

점검
----
요약이 **거부**하는 것(결정 106 지시의 사전 명시): ① **첫 구간 일치** — S3a 첫 구간 [1, 6 s)에는 활성 수가 바뀌지 않으므로 규칙 10회의 첫 구간
값(구간 p95·BE 바이트·BE TXOP·DS-CTS·VO 폐기·모집단·경계·구간 이벤트·결정 수/시간 키를 뺀 구간 KPI — 결정 99 첫 구간 점검과 같은 키)이 같은 판·seed의
K15 P2 기록과 정확히 같다 ② **행동 = 규칙(활성 수)** — 모든 결정(실행마다 34개). 그 밖의 전제: 관문 compat PASS, 본 평가 compat·교차 확인 PASS,
K15 `items.csv` 일치, 계획 모양(`plan_shape_check` — 규칙 20회 = 판 × 시나리오 × 평가 seed, 관문 2, 판의 켬 항목 = K15 P2 VO4 항목 = 결정 106 문구,
작업의 K15 P2 기록 = 요약이 읽은 기록; 적대적 검증에서 더함). **보고만**(거부하지 않음): ③ S3b 규칙 10회 ↔ K15 P2 기록(P2가 전 구간 끔 — 같을 것으로 예상, 본 평가 관문 대조 규칙)
④ S3a 행동 순서 ↔ 예상 일정(6.5 s 결정부터 끔, 13.0 s 결정부터 VO4 항목 — 결정 135 ② 계획은 "끔" 대신 높은 수 항목, 키 `first_high_us`·
`predicted_high_item_us`; 그 항목이 끔이 아닐 수 있다) ⑤ 본 활성 수의 집합(예상 {4, 12}) ⑥ 관문 기록 ↔ 본 평가 관문 기록 바이트 동일.

출력(`<규칙 폴더>/summary/`): `summary.json`(정본)·`summary.md`·`rule_capture.csv`. `audit`는 이 모듈의 요약 함수를 쓰지 않고 기록에서 다시
계산한다 → `audit.json`.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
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
EXPERIMENT = "rl_rule_capture"
DECISIONS = ["106"]
CONTEXT_DECISIONS = ["97", "98", "28", "44", "47", "73", "83", "99"]
SUMMARY_DIR = "summary"
CSV_RULE = "rule_capture.csv"
#: 첫 구간 일치 점검의 구간 키(관문 대조·결정 99 첫 구간 점검과 같은 키).
FIRST_PHASE_KEYS = ev.GATE_PHASE_KEYS
#: 결정 106 비고: S3에서 활성 P-EDCA 지원 수는 4 또는 12뿐(보고용 대조).
EXPECTED_COUNTS = (4, 12)
#: 부트스트랩 난수 seed의 칸 이름 머리(결정 106 칸 — 결정 97 칸과 다른 이름).
BOOT_PREFIX = "106"
GATE_IDS = ("gate-P0-S3a-s19", "gate-P2beguard-S3a-s19")


# ======================================================================
# 자료 읽기
# ======================================================================
def load_rule_plan(out) -> dict:
    plan = ev.load_plan(Path(out) / ev.PLAN_JSON)
    if plan.get("plan_kind") != ev.PLAN_KIND_RULE:
        raise ValueError(f"{out}: 결정 106 규칙 기준선 계획(plan_kind {ev.PLAN_KIND_RULE})이 아니다")
    return plan


def load_rule(plan, out) -> dict:
    """규칙 기록 → {"values": {(판, 시나리오): {seed: 결과}}, "shas": {id: sha}, "tasks": {id: 작업}} (검증 통과 기록만, 없으면 거부)."""
    records = ev.load_records(plan, out, plan["subsets"][ev.RULE_SUBSET])
    values, shas = {}, {}
    for tid, rec in records.items():
        t = rec["task"]
        values.setdefault((t["variant"], t["scenario"]), {})[t["seed"]] = rec["result"]
        shas[tid] = rec["result_sha"]
    return dict(values=values, shas=shas, tasks={t["task_id"]: t for t in plan["tasks"] if t["group"] == ev.RULE_SUBSET})


# ======================================================================
# 점검
# ======================================================================
def plan_shape_check(plan, base) -> dict:
    """계획 모양(거부 — 결정 99 `schedule_check`와 같은 몫): 규칙 작업 = 판 2 × S3a·S3b × 평가 seed 19–23(20회, 겹침 없음), 관문 = P0·BE 보호 판 P2,
    판의 켬 항목 = K15 P2 기록 일정의 VO4·BE12 항목 = 결정 106 문구, 작업의 `p2_record` = 요약이 읽은 K15 P2 기록(SHA·일정).

    계획은 만들 때 이것을 확인하지만 요약은 계획 파일을 그대로 읽으므로 다시 본다(적대적 검증 — 손으로 고친 계획의 seed 집합이 다르면
    표가 KeyError로 멈추거나 남는 seed를 조용히 버렸다). 메뉴 v3 계획(결정 135 ②)은 기대 이름 대신 K13 P2 기록에서 다시 읽은 낮은 수·높은 수
    항목(`eval_menu_rl_s3.rule_items_from_schedules`)이 계획의 것과 같아야 한다."""
    menu = ev.plan_menu(plan)
    rule_ids = list(plan["subsets"].get(ev.RULE_SUBSET, []))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    keys = [(tasks[i]["variant"], tasks[i]["scenario"], tasks[i]["seed"]) for i in rule_ids if i in tasks]
    want = {(v, sc, e) for v in ev.RULE_VARIANTS for sc in ev.SCENARIOS for e in ev.EVAL_SEEDS}
    if len(keys) != len(rule_ids) or len(set(keys)) != len(keys) or set(keys) != want:
        raise ValueError(f"규칙 작업 집합 ≠ 판 2 × {list(ev.SCENARIOS)} × seed {list(ev.EVAL_SEEDS)} (계획 {sorted(keys)})")
    if any(tasks[i]["group"] != ev.RULE_SUBSET or tasks[i]["kind"] != "rule" for i in rule_ids):
        raise ValueError("규칙 묶음에 규칙이 아닌 작업이 있다")
    if sorted(plan["subsets"]["gate"]) != sorted(GATE_IDS):
        raise ValueError(f"관문 작업 {plan['subsets']['gate']} ≠ {list(GATE_IDS)}")
    for variant in ev.RULE_VARIANTS:
        vo4 = {base["values"][(variant, "P2", sc)][e]["schedule"][k] for sc in ev.SCENARIOS for e in ev.EVAL_SEEDS
               for k, comp in enumerate(ev.PHASE_COMPOSITIONS[sc]) if comp == "vo4_be12"}
        label = plan["rule_items"].get(variant)
        if "rule_high_items" in plan:
            scheds = {sc: [base["values"][(variant, "P2", sc)][e]["schedule"] for e in ev.EVAL_SEEDS] for sc in ev.SCENARIOS}
            again = ev.rule_items_from_schedules(scheds, menu)
            got = (label, plan["rule_high_items"].get(variant), (plan.get("rule_fixed_item") or {}).get(variant))
            if got != (again["on_label"], again["off_label"], again["fixed_item"]) or vo4 != {label}:
                raise ValueError(f"{variant}: 계획의 규칙 항목 {got} ≠ K13 P2 기록에서 다시 읽은 것 "
                                 f"{(again['on_label'], again['off_label'], again['fixed_item'])}(결정 135 ②)")
            continue
        if vo4 != {label} or label not in menu.labels or menu.names[menu.labels.index(label)] != ev.RULE_EXPECTED_ON_ITEM[variant]:
            raise ValueError(f"{variant}: 계획의 켬 항목 {label} ≠ K15 P2 VO4 항목 {sorted(vo4)}·결정 106 문구 "
                             f"{ev.RULE_EXPECTED_ON_ITEM[variant]}")
    for i in rule_ids:
        t = tasks[i]
        rec = base["records"][f"{t['variant']}|P2|{t['scenario']}|{t['seed']}"]
        if (t["p2_record"]["result_sha"] != rec["result_sha"]
                or t["p2_record"]["schedule"] != base["values"][(t["variant"], "P2", t["scenario"])][t["seed"]]["schedule"]):
            raise ValueError(f"{i}: 작업의 K15 P2 기록이 요약이 읽은 기록과 다르다")
    return dict(status="PASS", rule_tasks=len(rule_ids))


def first_phase_check(rule, base) -> dict:
    """① 첫 구간 일치: S3a 규칙 실행의 첫 구간 값 = 같은 판·seed의 K15 P2 기록(첫 구간에는 활성 수가 바뀌지 않는다)."""
    bad, n = [], 0
    for (variant, scenario), by_seed in sorted(rule["values"].items()):
        if scenario != "S3a":
            continue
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
                bad.append(dict(variant=variant, scenario=scenario, seed=seed, fields=fields))
            n += 1
    return dict(status="PASS" if not bad and n else "FAIL", runs_checked=n, mismatches=bad,
                keys=list(FIRST_PHASE_KEYS) + ["phase_events", "phase_kpi (without decision-count/timing keys)"])


def rule_action_check(plan, rule) -> dict:
    """② 모든 결정의 항목 = 규칙(그 결정이 본 활성 수), 결정 수 = 에피소드당 결정 수, 작업의 규칙 = 계획의 규칙(문턱·끔·판 항목)."""
    bad, n = [], 0
    for tid, t in sorted(rule["tasks"].items()):
        res = rule["values"][(t["variant"], t["scenario"])][t["seed"]]
        rows = res["decisions"]
        problems = ev.rule_row_problems(rows, t["rule"])
        want_rule = ev.rule_spec_of(plan, t["variant"])
        if t["rule"] != want_rule:
            problems.insert(0, f"작업의 규칙 {t['rule']} ≠ 계획 {want_rule}")
        if len(rows) != ev.DECISIONS_PER_EPISODE:
            problems.insert(0, f"결정 수 {len(rows)} ≠ {ev.DECISIONS_PER_EPISODE}")
        if (res.get("checks") or {}).get("rule_actions_match") is not True:
            problems.append("기록의 측정 확인 표시(rule_actions_match) 없음")
        n += len(rows)
        if problems:
            bad.append(dict(task_id=tid, problems=problems[:5]))
    # 결정 135 ② 계획(`rule_high_items`)의 높은 수 항목은 끔이 아닐 수 있다 — 문구를 높은 수 항목으로(적대적 검토 N4). 13 µs 계획은 옛 문구 그대로.
    text = (f"label = the variant's high-count (VO12) item if active_pedca >= {ev.RULE_THRESHOLD} else the variant's low-count "
            "(VO4) item" if "rule_high_items" in plan else
            f"label = {ev.RULE_OFF_LABEL} if active_pedca >= {ev.RULE_THRESHOLD} else the variant's VO4 item")
    return dict(status="PASS" if not bad else "FAIL", decisions_checked=n, mismatches=bad, rule=text)


def s3b_check(rule, base) -> dict:
    """③(보고만) S3b 규칙 실행 ↔ K15 P2 기록 — 본 평가 관문 대조 규칙(`gate_compare`). P2가 전 구간 끔이라 같을 것으로 예상."""
    rows = []
    for (variant, scenario), by_seed in sorted(rule["values"].items()):
        if scenario != "S3b":
            continue
        ref = base["values"][(variant, "P2", scenario)]
        for seed, res in sorted(by_seed.items()):
            diffs = ev.gate_compare(res, ref[seed])
            rows.append(dict(variant=variant, seed=seed, equal=not diffs, fields=[d["field"] for d in diffs][:20]))
    return dict(status="identical" if rows and all(r["equal"] for r in rows) else "differs", runs=len(rows), rows=rows,
                rule="report only — gate_compare against the K15 P2 record (exact except decision-count KPI keys)")


def predicted_schedule_check(rule, *, high_item: bool = False) -> dict:
    """④(보고만) S3a 행동 순서 ↔ 예상 일정: [6.5 s, 13.0 s) 결정은 끔(높은 수 항목), 그 밖은 VO4 항목(결정 106 비고 — 활성 수 시각).

    `high_item=True`(결정 135 ② 계획 — 높은 수 항목이 끔이 아닐 수 있다): 같은 대조를 하되 키를 높은 수 항목 이름으로 쓴다
    (`predicted_high_item_us`·`first_high_us`·`last_high_us`). 13 µs 계획(`False`)은 옛 키 그대로(바이트 동일)."""
    lo, hi = ev.RULE_PREDICTED_OFF_US
    rows = []
    for tid, t in sorted(rule["tasks"].items()):
        if t["scenario"] != "S3a":
            continue
        res = rule["values"][(t["variant"], "S3a")][t["seed"]]
        r_ = t["rule"]
        diff = [r["start_us"] for r in res["decisions"]
                if r["label"] != (r_["off_label"] if lo <= r["start_us"] < hi else r_["on_label"])]
        off_times = [r["start_us"] for r in res["decisions"] if r["label"] == r_["off_label"]]
        first, last = (min(off_times), max(off_times)) if off_times else (None, None)
        rows.append(dict(task_id=tid, as_predicted=not diff, differing_decisions_us=diff,
                         **(dict(first_high_us=first, last_high_us=last) if high_item else
                            dict(first_off_us=first, last_off_us=last))))
    status = "as predicted" if rows and all(r["as_predicted"] for r in rows) else "differs"
    if high_item:
        return dict(status=status, runs=len(rows), predicted_high_item_us=list(ev.RULE_PREDICTED_OFF_US), rows=rows)
    return dict(status=status, runs=len(rows), predicted_off_us=list(ev.RULE_PREDICTED_OFF_US), rows=rows)


def observed_counts(rule) -> dict:
    """⑤(보고만) 결정마다 본 활성 수의 집합(예상 {4, 12})."""
    seen = sorted({r.get("active_pedca") for by in rule["values"].values() for res in by.values() for r in res["decisions"]},
                  key=lambda x: (x is None, x))
    return dict(status="as expected" if seen == list(EXPECTED_COUNTS) else "differs", observed=seen,
                expected=list(EXPECTED_COUNTS))


def gate_identity(out, plan, eval_out, eval_plan) -> dict:
    """⑥(보고만) 규칙 계획의 관문 기록 ↔ 본 평가 관문 기록 — 같은 작업 dict이므로 결과·창별 원표본(풀어 낸 내용)이 같을 것으로 예상."""
    rows = []
    for tid in plan["subsets"]["gate"]:
        if tid not in eval_plan["subsets"]["gate"] or not (Path(eval_out) / "tasks" / f"{tid}.json").is_file():
            rows.append(dict(task_id=tid, status="absent"))
            continue
        a = ev.load_records(plan, out, [tid])[tid]
        b = ev.load_records(eval_plan, eval_out, [tid])[tid]
        same = (cs.canonical(a["result"]) == cs.canonical(b["result"])
                and cs.read_gzip_json(Path(out) / a["samples"]["path"]) == cs.read_gzip_json(Path(eval_out) / b["samples"]["path"]))
        rows.append(dict(task_id=tid, status="identical" if same else "differs"))
    st = {r["status"] for r in rows}
    return dict(status="identical" if st == {"identical"} else ("differs" if "differs" in st else "absent"), rows=rows)


# ======================================================================
# 표 계산
# ======================================================================
def rule_cells(eval_plan, rl, rule, base, *, reps: int) -> list[dict]:
    """판 × 시나리오 × 구간 칸 — 분모·칸 종류(결정 97), 규칙(포착률·델타 구간 또는 ms), 알고리즘별 RL − 규칙과 RL 포착률."""
    groups = rc.policy_groups(eval_plan)
    items = base["items"]
    cells = []
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            p1r = base["values"][(variant, "P1star", scenario)]
            p2r = base["values"][(variant, "P2", scenario)]
            for k, label in enumerate(rc.phase_labels(scenario)):
                p1, p2 = rc._col(p1r, rc._p95, label), rc._col(p2r, rc._p95, label)
                met, rel_pct, delta = rc.gate_met(p1, p2)
                if met != (items[(variant, "P1star", scenario, label)]["gate_met"] == "true"):
                    raise ValueError(f"결정 28 관문 재계산이 S3 요약과 다르다: {variant} {scenario} {label}")
                den = mean(a - b for a, b in zip(p1, p2))
                ratio = met and den > 0
                reason = None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met")
                ru = rc._col(rule["values"][(variant, scenario)], rc._p95, label)
                head = dict(variant=variant, scenario=scenario, phase=label, composition=ev.PHASE_COMPOSITIONS[scenario][k],
                            p1star_item=items[(variant, "P1star", scenario, label)]["item"],
                            p2_item=items[(variant, "P2", scenario, label)]["item"], p1star_us=p1, p2_us=p2, rule_us=ru,
                            kind="ratio" if ratio else "ms", ms_reason=reason,
                            denominator=dict(mean_us=den, paired=delta, relative_pct=rel_pct, gate_met=met))
                if not rc._complete(ru):
                    cells.append(dict(head, incomplete=True))
                    continue
                blk = dict(mean_us=mean(ru), minus_p2=rc.t_interval([a - b for a, b in zip(ru, p2)], 4),
                           minus_p1star=rc.t_interval([a - b for a, b in zip(ru, p1)], 4))
                if ratio:
                    blk.update(capture_pct=rc.capture_pct(p1, p2, ru), capture_eval_interval=rc.capture_eval_interval(p1, p2, ru),
                               numerator_us=rc.t_interval([a - b for a, b in zip(p1, ru)], 4))
                algos = {}
                for algo, pols in groups.items():
                    rl_by = {p["name"]: rc._col(rl["values"][(p["name"], scenario)], rc._p95, label) for p in pols}
                    if not all(rc._complete(v) for v in rl_by.values()):
                        algos[algo] = dict(incomplete=True)
                        continue
                    b = rc.comparison_block(rl_by, {"rule": ru}, key=f"{BOOT_PREFIX}|{variant}|{scenario}|{label}|{algo}",
                                            reps=reps, ratio=False)
                    b["rl_mean_us"] = mean(v["rl_mean_us"] for v in b["policies"].values())
                    if ratio:
                        caps = [rc.capture_pct(p1, p2, v) for v in rl_by.values()]
                        b["rl_capture"] = rc.t_interval(caps, len(caps) - 1) if len(caps) >= 2 else None
                    algos[algo] = b
                cells.append(dict(head, p1star_mean_us=mean(p1), p2_mean_us=mean(p2), rule=blk, algos=algos))
    return cells


def be_tables(rule, base) -> list[dict]:
    """BE 비용(결정 44·47): 규칙의 P0 대비 BE 성공 바이트 %(평균끼리), 짝 차이(자유도 4), ⚑ — `rl_capture` BE 표와 같은 함수."""
    out = []
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            for label in rc.phase_labels(scenario) + ["whole"]:
                p0 = rc._col(base["values"][(None, "P0", scenario)], rc._be, label)
                ru = rc._col(rule["values"][(variant, scenario)], rc._be, label)
                pct = rc._pct_vs(ru, p0)
                out.append(dict(variant=variant, scenario=scenario, phase=label, p0_mean_bytes=mean(p0),
                                rule_mean_bytes=mean(ru), pct_vs_p0=pct,
                                paired_bytes=rc.t_interval([a - b for a, b in zip(ru, p0)], 4),
                                flag=pct is not None and pct <= rc.BE_FLAG_PCT,
                                reference_pct_vs_p0={p: rc._pct_vs(rc._col(base["values"][(variant, p, scenario)], rc._be, label), p0)
                                                     for p in ("P1star", "P2")}))
    return out


def group_tables(rule, base) -> list[dict]:
    """16000 B 묶음 완료 p95(결정 73, 측정 구간 전체) — 규칙 [평가 seed t 자유도 4], 규칙 − P0·P1\\*·P2(같은 판) 짝 차이."""
    out = []
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            refs = {"P0": rc._col(base["values"][(None, "P0", scenario)], rc._group)}
            for p in ("P1star", "P2"):
                refs[p] = rc._col(base["values"][(variant, p, scenario)], rc._group)
            ru = rc._col(rule["values"][(variant, scenario)], rc._group)
            row = dict(variant=variant, scenario=scenario, rule_us=ru,
                       reference_mean_us={r: mean(v) if rc._complete(v) else None for r, v in refs.items()})
            if not rc._complete(ru):
                row.update(incomplete=True, missing=[e for e, x in zip(ev.EVAL_SEEDS, ru) if not rc._complete([x])])
            else:
                row.update(mean_us=rc.t_interval(ru, 4),
                           diffs={r: rc.t_interval([a - b for a, b in zip(ru, v)], 4) if rc._complete(v) else None
                                  for r, v in refs.items()})
            out.append(row)
    return out


def action_tables(rule) -> list[dict]:
    """구간별 행동 분포(평가 seed 5개 합) — `rl_capture._action_agg`와 같은 집계."""
    any_result = next(iter(next(iter(rule["values"].values())).values()))
    names, off_items, be5_items = any_result["item_names"], any_result["off_items"], any_result["be5_items"]
    out = []
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            for label in rc.phase_labels(scenario) + ["whole"]:
                agg = rc._action_agg([rule["values"][(variant, scenario)][e]["decision_summary"][label] for e in ev.EVAL_SEEDS],
                                     names, off_items, be5_items)
                out.append(dict(variant=variant, scenario=scenario, phase=label, all=agg))
    return out


def count_tables(rule) -> list[dict]:
    """결정마다 본 활성 수(`active_pedca`)의 분포(평가 seed 5개 합) — 구간별·측정 구간 전체, 수마다 끔 결정 수도."""
    out = []
    for variant in rc.VARIANTS:
        for scenario in ev.SCENARIOS:
            rows = [r for e in ev.EVAL_SEEDS for r in rule["values"][(variant, scenario)][e]["decisions"]]
            for label in rc.phase_labels(scenario) + ["whole"]:
                sel = [r for r in rows if (r["phase"] is not None if label == "whole" else r["phase"] == label)]
                keys = sorted({r.get("active_pedca") for r in sel}, key=lambda x: (x is None, x))
                out.append(dict(variant=variant, scenario=scenario, phase=label, decisions=len(sel),
                                counts={str(c): sum(1 for r in sel if r.get("active_pedca") == c) for c in keys},
                                off_by_count={str(c): sum(1 for r in sel if r.get("active_pedca") == c and r["off"]) for c in keys}))
    return out


def build_summary(rule_plan, out, eval_plan, eval_out, rl, rule, base, *, checks, reps) -> dict:
    n = rc.train_seed_count(eval_plan)
    return dict(
        format=FORMAT, experiment=EXPERIMENT, decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
        judgement="none — tables and checks only (interpretation: author)",
        rule_plan_sha=ev.plan_sha(rule_plan), eval_plan_sha=ev.plan_sha(eval_plan), rule_dir=ev.rel(out),
        eval_dir=ev.rel(eval_out), rule_source_git_commit=rule_plan["git_commit"], eval_source_git_commit=eval_plan["git_commit"],
        # 결정 135 ② 요약: 높은 수 항목은 `high_items`, 메뉴의 끔 표기는 `menu_off_label`(높은 수 항목이 끔이라는 뜻이 아니다 — N4).
        rule=dict(count=ev.RULE_COUNT_KEY, threshold=ev.RULE_THRESHOLD,
                  **({"off_label": ev.RULE_OFF_LABEL} if "rule_high_items" not in rule_plan else
                     {"menu_off_label": ev.RULE_OFF_LABEL}),
                  items=rule_plan["rule_items"], text=rule_plan["design"]["rule"],
                  **({} if "rule_high_items" not in rule_plan else dict(
                      high_items=rule_plan["rule_high_items"], fixed_item=rule_plan.get("rule_fixed_item") or {},
                      menu_name=ev.plan_menu_name(rule_plan)))),
        baselines=dict(rule_plan["baselines"], items_sha256=base["items_sha256"], eval_plan_sha256=base["eval_plan_sha256"],
                       records=base["records"]),
        records=dict(rule=rule["shas"], eval=rl["shas"]), checks=checks,
        statistics=dict(
            rule_capture="100 * mean_e(L_P1* - L_rule) / mean_e(L_P1* - L_P2), ratio of means over eval seeds 19-23; "
                         "ratio only in decision-97 ratio cells (denominator > 0 and decision-28 gate met)",
            rule_interval="delta (linearized) interval over 5 eval seeds, df 4 (rl_capture.capture_eval_interval)",
            rule_ms="L_rule - L_P2 and L_rule - L_P1*: paired t interval df 4 over eval seeds",
            rl_minus_rule=f"per algorithm: mean of {n} training-seed means, t df {n - 1} (conditional on eval seeds); per policy "
                          "paired t df 4; two-way bootstrap with common columns (rl_capture.comparison_block), RNG seed = "
                          "SHA-256 of '106|variant|scenario|phase|algo'",
            rl_capture=f"decision 97 capture of the RL policies in ratio cells (same formula), t df {n - 1}",
            be_cost="decision 44/47: BE success bytes vs P0, ratio of means, flag at -10 %",
            group_completion="decision 73: worst-STA 16000 B group completion p95 over [1, 18) s",
            t=rc.t_table(n - 1), bootstrap_reps=reps, primary_variant=rc.PRIMARY_VARIANT),
        policies=[dict(name=p["name"], algo=p["algo"], train_seed=p["train_seed"]) for p in eval_plan["policies"]],
        cells=rule_cells(eval_plan, rl, rule, base, reps=reps),
        be_cost=be_tables(rule, base), group_completion=group_tables(rule, base),
        actions=action_tables(rule), counts=count_tables(rule),
        rule_p95_us={f"{v}|{sc}|{label}": rc._col(by, rc._p95, label)
                     for (v, sc), by in sorted(rule["values"].items()) for label in rc.phase_labels(sc)},
    )


# ======================================================================
# 표 쓰기
# ======================================================================
def _ms(us, d=2) -> str:
    return "—" if us is None else f"{us / 1e3:.{d}f}"


def _ivms(iv, d=2) -> str:
    return "—" if iv is None else f"{iv['mean'] / 1e3:+.{d}f} [{iv['low'] / 1e3:+.{d}f}, {iv['high'] / 1e3:+.{d}f}]"


def _pct(iv) -> str:
    if iv is None:
        return "—"
    m = iv.get("mean", iv.get("pct"))
    return f"{m:.1f} [{iv['low']:.1f}, {iv['high']:.1f}]"


def markdown(s) -> str:
    c = s["checks"]
    n = rc.train_seed_count(s["policies"])
    df = n - 1
    items = ", ".join(f"{v} {lab}" for v, lab in s["rule"]["items"].items())
    if "high_items" in s["rule"]:
        highs = ", ".join(f"{v} {lab}" + (" — **규칙 = 고정 항목**" if s["rule"]["fixed_item"].get(v) else "")
                          for v, lab in s["rule"]["high_items"].items())
        rule_line = (f"- 규칙(결정 135 ②, 메뉴 `{s['rule']['menu_name']}`): 결정마다 직전 1 s 창의 `{s['rule']['count']}`(활성 P-EDCA 지원 "
                     f"STA 수) ≥ {s['rule']['threshold']} → 판의 VO12 조성 K13 P2 항목({highs}), 아니면 판의 VO4·BE12 조성 K13 P2 항목"
                     f"({items}). 항목은 K13 상한 기록에서 다시 읽었다(기대 이름 없음).")
    else:
        rule_line = (f"- 규칙: 결정마다 직전 1 s 창의 `{s['rule']['count']}`(활성 P-EDCA 지원 STA 수) ≥ {s['rule']['threshold']} → 끔 "
                     f"(`{s['rule']['off_label']}`), 아니면 판의 VO4·BE12 조성 K = 15 P2 항목({items}).")
    # 결정 135 ② 요약은 높은 수 항목이 끔이 아닐 수 있다 — "끔" 대신 "높은 수 항목"(적대적 검토 N4). 13 µs 요약은 옛 문구 그대로.
    reread = "high_items" in s["rule"]
    hi_word = "높은 수(VO12) 항목" if reread else "끔"
    L = ["# 결정 106 — 규칙 기준선(P-rule) S3 평가 (표와 점검만 — 판정 없음)", "",
         rule_line,
         f"- 규칙 계획 SHA `{s['rule_plan_sha'][:12]}…`(기록 {len(s['records']['rule'])}개), 본 평가 계획 SHA `{s['eval_plan_sha'][:12]}…`"
         f"(기록 {len(s['records']['eval'])}개).",
         f"- 거부 점검: 계획 모양 **{c['plan_shape']['status']}**({c['plan_shape']['rule_tasks']}회) · "
         f"첫 구간 일치 **{c['first_phase']['status']}**({c['first_phase']['runs_checked']}회) · 행동 = 규칙(활성 수) "
         f"**{c['rule_actions']['status']}**({c['rule_actions']['decisions_checked']}결정) · 관문 compat **{c['rule_compat']}** · "
         f"본 평가 compat **{c['eval_compat']}** · CPython 교차 확인 **{c['eval_crosscheck']}** · items.csv **{c['items_consistency']['status']}**.",
         f"- 보고만: S3b ↔ K15 P2 **{c['s3b_vs_p2']['status']}**({c['s3b_vs_p2']['runs']}회) · S3a 행동 ↔ 예상 일정(6.5 s 결정부터 {hi_word}, 13.0 s 결정부터 "
         f"VO4 항목) **{c['predicted_schedule']['status']}** · 본 활성 수 {c['observed_counts']['observed']}(예상 {c['observed_counts']['expected']}) · "
         f"관문 기록 ↔ 본 평가 관문 **{c['gate_identity']['status']}**.",
         "- L = 구간 최악 VO STA p95(ms). 규칙 포착률 = 100 × 평균(L_P1\\* − L_규칙) / 평균(L_P1\\* − L_P2)(평균끼리, 결정 97 비율 칸만), "
         "구간 = 평가 seed 5개 델타 근사(자유도 4). 규칙 − P2·P1\\* = 평가 seed 짝 t(자유도 4). "
         f"RL − 규칙 = 알고리즘별 학습 seed {n}개 t(자유도 {df}, 평가 seed "
         f"19–23 고정 조건)·정책별 짝 t(자유도 4)·공통 열 이원 부트스트랩 {s['statistics']['bootstrap_reps']}회 2.5–97.5 %(탐색적). "
         "RL 포착률 = 결정 97(같은 식).",
         "- 규칙은 정적 측정으로 고른 P2 항목을 미리 안다(결정 106) — RL은 그 지식 없이 학습했다.", ""]
    for variant in rc.VARIANTS:
        L += [f"## {rc.VARIANT_TEXT[variant]}", "",
              "| 시나리오 | 구간 | P1\\* / P2 / 규칙 (ms) | 분모 P1\\* − P2 (ms) · 관문 | 규칙 포착률 % [df4 델타] | 규칙 − P2 ms [df4] | "
              f"규칙 − P1\\* ms [df4] | 알고리즘 | RL 포착률 % [t df{df}] | RL − 규칙 ms [t df{df}] | 부트 RL − 규칙 | 정책별 RL − 규칙 ms [df4] |",
              "|---|---|---|---|---:|---:|---:|---|---:|---:|---|---|"]
        for x in (x for x in s["cells"] if x["variant"] == variant):
            den = x["denominator"]
            gate = "충족" if den["gate_met"] else "미충족"
            if x.get("incomplete"):
                L.append(f"| {x['scenario']} | {x['phase']} | 규칙 값 누락 | | | | | | | | | |")
                continue
            r = x["rule"]
            cap = _pct(r["capture_eval_interval"]) if x["kind"] == "ratio" else \
                f"— ({'분모 ≤ 0' if x['ms_reason'] == 'denominator <= 0' else '관문 미충족'})"
            head = (f"| {x['scenario']} | {x['phase']} | {x['p1star_item']} {_ms(x['p1star_mean_us'])} / {x['p2_item']} "
                    f"{_ms(x['p2_mean_us'])} / {_ms(r['mean_us'])} | {_ivms(den['paired'])} · {gate} | {cap} | "
                    f"{_ivms(r['minus_p2'])} | {_ivms(r['minus_p1star'])} |")
            for algo, blk in x["algos"].items():
                if blk.get("incomplete"):
                    L.append(head + f" {ev.ALGO_LABEL[algo]} | 값 누락 | | | |")
                    head = "| | | | | | | |"
                    continue
                b = blk["bootstrap"]["diffs"]["rule"]
                per = ", ".join(f"{n} {_ivms(v['diffs']['rule'])}" for n, v in blk["policies"].items())
                rlcap = _pct(blk.get("rl_capture")) if x["kind"] == "ratio" else "—"
                L.append(head + f" {ev.ALGO_LABEL[algo]} | {rlcap} | {_ivms(blk['diffs']['rule'])} | "
                         f"[{b['low'] / 1e3:+.2f}, {b['high'] / 1e3:+.2f}] | {per} |")
                head = "| | | | | | | |"
        L.append("")
    L += ["## BE 비용 (결정 44·47 — P0 대비 BE 성공 바이트 %, 평균끼리; ⚑ = 10 % 이상 감소)", "",
          "| 판 | 시나리오 | 구간 | P0 (MB) | 규칙 % · 짝 차이 MB [df4] | 같은 판 P1\\* / P2 % |", "|---|---|---|---:|---|---|"]

    def f(x):
        return "—" if x is None else f"{x:+.1f}"
    for r in s["be_cost"]:
        pb = r["paired_bytes"]
        L.append(f"| {r['variant']} | {r['scenario']} | {r['phase']} | {r['p0_mean_bytes'] / 1e6:.2f} | {f(r['pct_vs_p0'])}"
                 f"{' ⚑' if r['flag'] else ''} · {pb['mean'] / 1e6:+.3f} [{pb['low'] / 1e6:+.3f}, {pb['high'] / 1e6:+.3f}] | "
                 f"{f(r['reference_pct_vs_p0']['P1star'])} / {f(r['reference_pct_vs_p0']['P2'])} |")
    L += ["", "## 16000 B 묶음 완료 p95 (결정 73, 측정 구간 전체, ms)", "",
          "| 판 | 시나리오 | P0 · P1\\* / P2 | 규칙 [df4] | 규칙 − P2 [df4] | 규칙 − P0 [df4] |", "|---|---|---|---:|---:|---:|"]
    for r in s["group_completion"]:
        m = r["reference_mean_us"]
        head = f"| {r['variant']} | {r['scenario']} | {_ms(m['P0'])} · {_ms(m['P1star'])} / {_ms(m['P2'])} |"
        if r.get("incomplete"):
            L.append(head + f" 값 누락(seed {r['missing']}) | | |")
        else:
            mu = r["mean_us"]
            L.append(head + f" {_ms(mu['mean'])} [{_ms(mu['low'])}, {_ms(mu['high'])}] | {_ivms(r['diffs']['P2'])} | "
                     f"{_ivms(r['diffs']['P0'])} |")
    L += ["", "## 행동 분포와 본 활성 수 (평가 seed 5개 합)", "",
          "| 판 | 시나리오 | 구간 | 결정 | 끔 % | 항목 | 바꿈 | 본 활성 수(결정 수) | 수별 끔 |", "|---|---|---|---:|---:|---|---:|---|---|"]
    counts = {(r["variant"], r["scenario"], r["phase"]): r for r in s["counts"]}
    for r in s["actions"]:
        a = r["all"]
        top = ", ".join(f"{k} {v}" for k, v in a["item_counts"].items() if v)
        cn = counts[(r["variant"], r["scenario"], r["phase"])]
        off = "—" if a["off_share"] is None else f"{100 * a['off_share']:.1f}"
        L.append(f"| {r['variant']} | {r['scenario']} | {r['phase']} | {a['decisions']} | {off} | {top} | {a['switches']} | "
                 f"{', '.join(f'{k}: {v}' for k, v in cn['counts'].items())} | "
                 f"{', '.join(f'{k}: {v}' for k, v in cn['off_by_count'].items())} |")
    ps = c["predicted_schedule"]
    first_key, last_key = ("first_high_us", "last_high_us") if reread else ("first_off_us", "last_off_us")
    L += ["", "## S3a 행동 순서 ↔ 예상 일정 (보고만)", "", f"| 실행 | 예상과 같음 | 첫 {hi_word} (s) | 마지막 {hi_word} (s) | 다른 결정 (s) |",
          "|---|---|---:|---:|---|"]
    for r in ps["rows"]:
        L.append(f"| {r['task_id']} | {'예' if r['as_predicted'] else '아니오'} | "
                 f"{'—' if r[first_key] is None else f'{r[first_key] / 1e6:g}'} | "
                 f"{'—' if r[last_key] is None else f'{r[last_key] / 1e6:g}'} | "
                 f"{', '.join(f'{t / 1e6:g}' for t in r['differing_decisions_us']) or '—'} |")
    L += ["", "## 부록 — 규칙 구간 p95 seed별 (ms, 평가 seed 19–23)", "", "| 판 | 시나리오 | 구간 | 19 | 20 | 21 | 22 | 23 |",
          "|---|---|---|---:|---:|---:|---:|---:|"]
    for key, vals in s["rule_p95_us"].items():
        v, sc, ph = key.split("|")
        L.append(f"| {v} | {sc} | {ph} | " + " | ".join(_ms(x) for x in vals) + " |")
    return "\n".join(L) + "\n"


CSV_COLUMNS = ("variant", "scenario", "phase", "kind", "row", "algo", "policy", "train_seed", "p1star_mean_us", "p2_mean_us",
               "denominator_mean_us", "gate_met", "rule_mean_us", "rule_capture_pct", "rule_capture_low", "rule_capture_high",
               "rule_minus_p2_mean_us", "rule_minus_p2_low_us", "rule_minus_p2_high_us", "rule_minus_p1star_mean_us",
               "rule_minus_p1star_low_us", "rule_minus_p1star_high_us", "rl_mean_us", "rl_capture_pct", "rl_capture_low",
               "rl_capture_high", "rl_minus_rule_mean_us", "rl_minus_rule_low_us", "rl_minus_rule_high_us",
               "boot_rl_minus_rule_low_us", "boot_rl_minus_rule_high_us")


def csv_rows(s) -> list[dict]:
    rows = []
    seeds = {p["name"]: p["train_seed"] for p in s["policies"]}
    for c in s["cells"]:
        if c.get("incomplete"):
            continue
        base = dict(variant=c["variant"], scenario=c["scenario"], phase=c["phase"], kind=c["kind"],
                    p1star_mean_us=c["p1star_mean_us"], p2_mean_us=c["p2_mean_us"],
                    denominator_mean_us=c["denominator"]["mean_us"], gate_met=c["denominator"]["gate_met"],
                    rule_mean_us=c["rule"]["mean_us"])
        r = c["rule"]
        ci = r.get("capture_eval_interval")
        rows.append(dict(base, row="rule", rule_capture_pct=r.get("capture_pct"),
                         rule_capture_low=None if ci is None else ci["low"], rule_capture_high=None if ci is None else ci["high"],
                         rule_minus_p2_mean_us=r["minus_p2"]["mean"], rule_minus_p2_low_us=r["minus_p2"]["low"],
                         rule_minus_p2_high_us=r["minus_p2"]["high"], rule_minus_p1star_mean_us=r["minus_p1star"]["mean"],
                         rule_minus_p1star_low_us=r["minus_p1star"]["low"], rule_minus_p1star_high_us=r["minus_p1star"]["high"]))
        for algo, blk in c["algos"].items():
            if blk.get("incomplete"):
                continue
            rc_ = blk.get("rl_capture")
            b = blk["bootstrap"]["diffs"]["rule"]
            d = blk["diffs"]["rule"]
            rows.append(dict(base, row="rl_minus_rule", algo=algo, policy="ALL", train_seed="", rl_mean_us=blk["rl_mean_us"],
                             rl_capture_pct=None if rc_ is None else rc_["mean"], rl_capture_low=None if rc_ is None else rc_["low"],
                             rl_capture_high=None if rc_ is None else rc_["high"], rl_minus_rule_mean_us=d["mean"],
                             rl_minus_rule_low_us=d["low"], rl_minus_rule_high_us=d["high"],
                             boot_rl_minus_rule_low_us=b["low"], boot_rl_minus_rule_high_us=b["high"]))
            for name, v in blk["policies"].items():
                dv = v["diffs"]["rule"]
                rows.append(dict(base, row="rl_minus_rule", algo=algo, policy=name, train_seed=seeds[name],
                                 rl_mean_us=v["rl_mean_us"], rl_minus_rule_mean_us=dv["mean"], rl_minus_rule_low_us=dv["low"],
                                 rl_minus_rule_high_us=dv["high"]))
    return rows


# ======================================================================
# summarize
# ======================================================================
def summarize(out, *, eval_out, k15_dir=None, k14_dir=None, crosscheck_path=None, skip_crosscheck=None,
              reps=rc.BOOTSTRAP_REPS, overwrite=False) -> dict:
    """결정 106 요약(CPython). 거부 점검(①②·전제) 중 하나라도 실패하면 거부. 이미 있으면 `overwrite` 없이는 거부."""
    cs.require_cpython("summarize")
    out, eval_out = Path(out), Path(eval_out)
    rule_plan = load_rule_plan(out)
    eval_plan = ev.load_plan(eval_out / ev.PLAN_JSON)
    if eval_plan.get("plan_kind") is not None:
        raise ValueError(f"{eval_out}: 본 평가 계획이 아니다(plan_kind {eval_plan.get('plan_kind')})")
    if not ev.gate_passed(out / ev.COMPAT_JSON, rule_plan, out):
        raise ValueError("규칙 계획의 관문 compat PASS가 없다 — 요약하지 않는다")
    eval_compat, eval_cross = rc._check_reports(eval_plan, eval_out, crosscheck_path=crosscheck_path,
                                                skip_crosscheck=skip_crosscheck)
    k15_dir = k15_dir or rule_plan["baselines"]["k15"]
    k14_dir = k14_dir or rule_plan["baselines"]["k14"]
    for name, mine in (("k15", k15_dir), ("k14", k14_dir)):
        if ev.resolve(mine).resolve() != ev.resolve(eval_plan["baselines"][name]).resolve():
            raise ValueError(f"{name}: 규칙 요약의 기준 폴더({mine})가 본 평가 계획의 것({eval_plan['baselines'][name]})과 다르다")
    rc.train_seed_count(eval_plan)  # 결정 61·118: 알고리즘마다 같은 학습 seed n개(섞이면 거부)
    rl = rc.load_rl(eval_plan, eval_out)
    base = rc.load_baselines(k15_dir, k14_dir)
    plan_shape = plan_shape_check(rule_plan, base)
    rule = load_rule(rule_plan, out)
    checks = dict(rule_compat="PASS", eval_compat=eval_compat, eval_crosscheck=eval_cross, plan_shape=plan_shape,
                  items_consistency=rc.check_items(base), first_phase=first_phase_check(rule, base),
                  rule_actions=rule_action_check(rule_plan, rule), s3b_vs_p2=s3b_check(rule, base),
                  predicted_schedule=predicted_schedule_check(rule, high_item="rule_high_items" in rule_plan),
                  observed_counts=observed_counts(rule),
                  gate_identity=gate_identity(out, rule_plan, eval_out, eval_plan))
    d = out / SUMMARY_DIR
    if (d / "summary.json").exists() and not overwrite:
        raise ValueError(f"{d}/summary.json이 이미 있다 — 덮어쓰지 않는다(--overwrite)")
    failed = [k for k in ("first_phase", "rule_actions") if checks[k]["status"] == "FAIL"]
    if failed:
        # 실패도 기록은 남긴다(무엇이 어긋났는지) — 표는 쓰지 않는다.
        d.mkdir(parents=True, exist_ok=True)
        cs.atomic_json(d / "failed_checks.json", json.loads(cs.canonical(dict(failed=failed, checks=checks))))
        raise ValueError(f"결정 106 요약 점검 실패: {failed} — {d / 'failed_checks.json'}")
    s = build_summary(rule_plan, out, eval_plan, eval_out, rl, rule, base, checks=checks, reps=reps)
    s = json.loads(cs.canonical(s))
    d.mkdir(parents=True, exist_ok=True)
    cs.atomic_json(d / "summary.json", s)
    (d / "summary.md").write_text(markdown(s), encoding="utf-8")
    (d / CSV_RULE).write_text(rc.csv_text(CSV_COLUMNS, csv_rows(s)), encoding="utf-8")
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


def _q_iv(got, m, lo, hi) -> bool:
    return got is not None and _q_close(m, got["mean"]) and _q_close(lo, got["low"]) and _q_close(hi, got["high"])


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


def audit(out, *, eval_out=None, reps=None) -> tuple[int, dict]:
    """summary.json을 기록에서 다시 계산해 맞댄다(요약 함수 미사용). 0 = PASS."""
    from pedca_sim.agent.menu import menu_by_name

    cs.require_cpython("audit")
    out = Path(out)
    rule_plan = json.loads((out / ev.PLAN_JSON).read_bytes())
    # 메뉴 = 계획의 이름(없으면 13 µs 메뉴). 결정 135 ② 계획이면 높은 수 항목도 items.csv에서 다시 읽는다.
    menu = menu_by_name(rule_plan.get("menu_name", "v2-be-off"))
    reread = "rule_high_items" in rule_plan
    s = json.loads((out / SUMMARY_DIR / "summary.json").read_bytes())
    eval_out = Path(eval_out) if eval_out else ev.resolve(s["eval_dir"])
    eval_plan = json.loads((eval_out / ev.PLAN_JSON).read_bytes())
    reps = reps or s["statistics"]["bootstrap_reps"]
    findings = []
    bad = findings.append
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    rule_digest, eval_digest = sha(cs.canonical(rule_plan)), sha(cs.canonical(eval_plan))
    if s["rule_plan_sha"] != rule_digest or s["eval_plan_sha"] != eval_digest:
        bad("summary의 계획 SHA ≠ 계획 파일")
    seeds = [19, 20, 21, 22, 23]
    variants, scenarios = ("beguard", "original"), ("S3a", "S3b")
    comps = {"S3a": ("vo4_be12", "vo12_be12", "vo4_be12"), "S3b": ("vo12_be12", "vo12_be0", "vo12_be12")}
    labels = {sc: [f"p{i + 1}-{c.replace('_', '-')}" for i, c in enumerate(cs_)] for sc, cs_ in comps.items()}
    off_label, threshold = "nopedca_be3", 8

    # ---- K15 items.csv(계획에 적힌 K15 폴더, 직접 읽기) — 규칙 항목·기준 seed 값·관문 표시의 독립 출처 ----
    items_csv = ev.resolve(rule_plan["baselines"]["k15"]) / "main" / "summary" / "items.csv"
    items = {}
    with items_csv.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["payload"] == "16000" and r["menu"] == "k15":
                items[(r["variant"], r["policy"], r["scenario"], r["phase"])] = r

    def to_label(name):  # items.csv 표기(M6+BE5, OFF) → 메뉴 조합 표기
        return menu.labels[menu.names.index("OFF" if name == "OFF" else name.replace("+BE5", "-be5"))]

    # ---- 계획 모양: 규칙 = 판 2 × 시나리오 2 × seed 5, 관문 = 본 평가와 같은 2개, 규칙 항목 = items.csv P2 항목 ----
    tasks = {t["task_id"]: t for t in rule_plan["tasks"]}
    want = {(v, sc, e) for v in variants for sc in scenarios for e in seeds}
    got = {(t["variant"], t["scenario"], t["seed"]) for t in tasks.values() if t["group"] == "rule"}
    if got != want or len(rule_plan["subsets"]["rule"]) != len(want):
        bad("규칙 작업 집합 ≠ 판 2 × S3a·S3b × seed 19–23")
    if sorted(rule_plan["subsets"]["gate"]) != sorted(GATE_IDS):
        bad("관문 작업 ≠ P0·BE 보호 판 P2 (seed 19)")
    eval_tasks = {t["task_id"]: t for t in eval_plan["tasks"]}
    for gid in GATE_IDS:
        if gid in tasks and gid in eval_tasks and tasks[gid] != eval_tasks[gid]:
            bad(f"{gid}: 관문 작업 dict가 본 평가 관문과 다르다")
    on, high = {}, {}
    for v in variants:
        try:
            vo4 = {to_label(items[(v, "P2", sc, ph)]["item"]) for sc in scenarios
                   for ph, c in zip(labels[sc], comps[sc]) if c == "vo4_be12"}
            vo12 = {to_label(items[(v, "P2", sc, ph)]["item"]) for sc in scenarios
                    for ph, c in zip(labels[sc], comps[sc]) if c.startswith("vo12")}
            by12 = {c12: {to_label(items[(v, "P2", sc, ph)]["item"]) for sc in scenarios
                          for ph, c in zip(labels[sc], comps[sc]) if c == c12} for c12 in ("vo12_be12", "vo12_be0")}
        except (KeyError, ValueError):
            bad(f"{v}: K15 items.csv의 P2 항목을 읽지 못했다")
            continue
        if reread:
            # 결정 135 ②: 낮은 수 = VO4·BE12 항목(끔이어도), 높은 수 = VO12·BE12 항목(VO12·BE0과 다르면 VO12·BE12의 것).
            if len(vo4) != 1 or any(len(x) != 1 for x in by12.values()):
                shown12 = {k: sorted(x) for k, x in by12.items()}
                bad(f"{v}: items.csv P2 항목 — VO4 {sorted(vo4)}, VO12 {shown12}")
                continue
            on[v], (high[v],) = vo4.pop(), by12["vo12_be12"]
            if (rule_plan["rule_high_items"].get(v) != high[v] or s["rule"].get("high_items", {}).get(v) != high[v]
                    or (rule_plan.get("rule_fixed_item") or {}).get(v) != (on[v] == high[v])):
                bad(f"{v}: 규칙 높은 수 항목·고정 표시 ≠ K13 items.csv P2 VO12·BE12 항목 {high[v]}")
        else:
            if len(vo4) != 1 or vo12 != {off_label} or off_label in vo4:
                bad(f"{v}: items.csv P2 항목 — VO4 {sorted(vo4)}, VO12 {sorted(vo12)}")
                continue
            on[v], high[v] = vo4.pop(), off_label
        if rule_plan["rule_items"].get(v) != on[v] or s["rule"]["items"].get(v) != on[v]:
            bad(f"{v}: 규칙 켬 항목 ≠ K15 items.csv P2 VO4 항목 {on[v]}")
    for t in tasks.values():
        if t["group"] == "rule" and t["rule"] != dict(count="num_active_pedca", threshold=threshold,
                                                      on_label=on.get(t["variant"]), off_label=high.get(t["variant"])):
            bad(f"{t['task_id']}: 작업의 규칙이 결정 106 규칙과 다르다")

    # ---- 규칙 기록: SHA·계보·원표본 p95·결정 행 = 규칙(활성 수)·첫 구간 ----
    rulev, rule_be, rule_group, rule_dec = {}, {}, {}, {}
    first_ok, actions_ok = True, True
    for tid in rule_plan["subsets"]["rule"]:
        t = tasks[tid]
        rec, raw = _q_record(out, tid)
        res = rec["result"]
        if sha(cs.canonical(res)) != rec["result_sha"] or s["records"]["rule"].get(tid) != rec["result_sha"]:
            bad(f"{tid}: result_sha")
        if (rec.get("task") != t or res.get("task") != t or rec.get("plan_sha") != rule_digest
                or (rec.get("runtime") or {}).get("source_sha") != rule_plan["source_sha"]):
            bad(f"{tid}: 기록의 task·plan_sha·소스 SHA가 계획과 다르다")
        if sha(raw) != rec["samples"]["sha256"]:
            bad(f"{tid}: samples sha")
        rows = res["decisions"]
        if len(rows) != 34:
            actions_ok = False
            bad(f"{tid}: 결정 수 {len(rows)} ≠ 34")
        for r in rows:
            c = r.get("active_pedca")
            if not isinstance(c, int) or isinstance(c, bool):
                actions_ok = False
                bad(f"{tid}: 창 {r.get('window')} 활성 수 없음")
                continue
            if r["label"] != (high.get(t["variant"]) if c >= threshold else on.get(t["variant"])):
                actions_ok = False
                bad(f"{tid}: 창 {r['window']} 활성 수 {c} → 낸 항목 {r['label']}이 규칙과 다르다")
        rule_dec[(t["variant"], t["scenario"], t["seed"])] = rows
        samples = json.loads(gzip.decompress(raw))
        for p in res["phases"]:
            val = _q_phase_p95(samples, p["start_us"], p["end_us"], p["kpi_sta_ids"])
            if not _q_close(val, p["worst_vo_p95_us"]):
                bad(f"{tid} {p['label']}: 원표본 p95 {val} ≠ 기록 {p['worst_vo_p95_us']}")
            rulev[(t["variant"], t["scenario"], p["label"], t["seed"])] = val
            rule_be[(t["variant"], t["scenario"], p["label"], t["seed"])] = (p["be_success_bytes"]["sta"]
                                                                              + p["be_success_bytes"]["ap"])
        rule_be[(t["variant"], t["scenario"], "whole", t["seed"])] = sum(p["be_success_bytes"]["total"] for p in res["phases"])
        g = res.get("group_diagnostics")
        rule_group[(t["variant"], t["scenario"], t["seed"])] = None if not g else g["worst_sta_group_completion_p95_us"]
        if t["scenario"] == "S3a":
            ref = json.loads(ev.resolve(t["p2_record"]["path"]).read_bytes())
            if sha(cs.canonical(ref["result"])) != t["p2_record"]["result_sha"]:
                bad(f"{tid}: K15 P2 기록 result_sha")
            a, b = res["phases"][0], ref["result"]["phases"][0]
            same = all(a.get(k) == b.get(k) for k in ("worst_vo_p95_us", "be_success_bytes", "be_txop_attempts", "ds_cts",
                                                      "vo_drops", "start_us", "end_us", "kpi_sta_ids"))
            same = same and ((res.get("phase_events") or {}).get(b["label"])
                             == (ref["result"].get("phase_events") or {}).get(b["label"]))
            if not same:
                first_ok = False
                bad(f"{tid}: 첫 구간 값이 K15 P2 기록과 다르다")
    if (s["checks"]["first_phase"]["status"] == "PASS") != first_ok:
        bad("summary의 첫 구간 일치 상태 ≠ 다시 본 결과")
    if (s["checks"]["rule_actions"]["status"] == "PASS") != actions_ok:
        bad("summary의 행동 = 규칙 상태 ≠ 다시 본 결과")
    seen = sorted({r.get("active_pedca") for rows in rule_dec.values() for r in rows}, key=lambda x: (x is None, x))
    if s["checks"]["observed_counts"]["observed"] != seen:
        bad(f"summary의 본 활성 수 {s['checks']['observed_counts']['observed']} ≠ {seen}")
    pred_ok = all(r["label"] == (high.get(v) if 6_500_000 <= r["start_us"] < 13_000_000 else on.get(v))
                  for (v, sc, _e), rows in rule_dec.items() if sc == "S3a" for r in rows)
    if (s["checks"]["predicted_schedule"]["status"] == "as predicted") != pred_ok:
        bad("summary의 예상 일정 대조 상태 ≠ 다시 본 결과")

    # ---- RL 기록(본 평가) ----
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
            val = _q_phase_p95(samples, p["start_us"], p["end_us"], p["kpi_sta_ids"])
            if not _q_close(val, p["worst_vo_p95_us"]):
                bad(f"{tid} {p['label']}: 원표본 p95")
            rlv[(t["policy"], t["scenario"], p["label"], t["seed"])] = val

    # ---- 기준 기록(SHA 확인) + items.csv의 seed 값과 맞대기 ----
    base, base_be, base_group = {}, {}, {}
    for key, info in s["baselines"]["records"].items():
        v, p, sc, e = key.split("|")
        rec = json.loads(ev.resolve(info["path"]).read_bytes())
        if sha(cs.canonical(rec["result"])) != info["result_sha"]:
            bad(f"기준 기록 {key}: result_sha")
        for ph in rec["result"]["phases"]:
            base[(v, p, sc, ph["label"], int(e))] = ph["worst_vo_p95_us"]
            base_be[(v, p, sc, ph["label"], int(e))] = ph["be_success_bytes"]["total"]
        base_be[(v, p, sc, "whole", int(e))] = rec["result"]["whole"]["be_success_bytes"]["total"]
        g = rec["result"].get("group_diagnostics")
        base_group[(v, p, sc, int(e))] = None if not g else g["worst_sta_group_completion_p95_us"]
    for v in variants:
        for sc in scenarios:
            for ph in labels[sc]:
                for pol in ("P0", "P1star", "P2"):
                    row = items.get((v, pol, sc, ph))
                    bv = "-" if pol == "P0" else v
                    if row is None or [base.get((bv, pol, sc, ph, e)) for e in seeds] != [float(row[f"p95_seed{e}_us"])
                                                                                         for e in seeds]:
                        bad(f"{v} {pol} {sc} {ph}: 기준 기록 seed 값 ≠ K15 items.csv")

    # ---- 칸 다시 계산 ----
    pols = {}
    for p in eval_plan["policies"]:
        pols.setdefault(p["algo"], []).append(p)
    for a in pols:
        pols[a].sort(key=lambda p: p["train_seed"])
    if {(c["variant"], c["scenario"], c["phase"]) for c in s["cells"]} != {(v, sc, ph) for v in variants for sc in scenarios
                                                                          for ph in labels[sc]}:
        bad("summary 칸 집합 ≠ 판 × 시나리오 × 구간")
    for c in s["cells"]:
        v, sc, ph = c["variant"], c["scenario"], c["phase"]
        p1 = [base[(v, "P1star", sc, ph, e)] for e in seeds]
        p2 = [base[(v, "P2", sc, ph, e)] for e in seeds]
        ru = [rulev[(v, sc, ph, e)] for e in seeds]
        dm, dlo, _, _ = _q_ci([a - b for a, b in zip(p1, p2)])
        ratio = 100 * (_q_mean(p1) - _q_mean(p2)) / _q_mean(p2) >= 10.0 and dlo > 0 and dm > 0
        if ratio != (c["kind"] == "ratio"):
            bad(f"{v} {sc} {ph}: 칸 종류")
        if (items[(v, "P1star", sc, ph)]["gate_met"] == "true") != c["denominator"]["gate_met"]:
            bad(f"{v} {sc} {ph}: 결정 28 관문 표시 ≠ K15 items.csv")
        if not _q_close(dm, c["denominator"]["mean_us"]):
            bad(f"{v} {sc} {ph}: 분모")
        if any(x is None for x in ru):
            if not c.get("incomplete"):
                bad(f"{v} {sc} {ph}: 규칙 값 누락이 표시되지 않았다")
            continue
        r_ = c["rule"]
        if not _q_close(_q_mean(ru), r_["mean_us"]):
            bad(f"{v} {sc} {ph}: 규칙 평균")
        for name, ref in (("minus_p2", p2), ("minus_p1star", p1)):
            m, lo, hi, _ = _q_ci([a - b for a, b in zip(ru, ref)])
            if not _q_iv(r_[name], m, lo, hi):
                bad(f"{v} {sc} {ph}: 규칙 {name}")
        if ratio:
            num = _q_mean(a - x for a, x in zip(p1, ru))
            rr = num / dm
            z = [((a - x) - rr * (a - b)) / dm for a, x, b in zip(p1, ru, p2)]
            h = 100 * _q_ci(z)[3] * _Q_T[4] / math.sqrt(5)
            ci = r_.get("capture_eval_interval")
            if not (_q_close(100 * rr, r_.get("capture_pct")) and ci is not None and _q_close(100 * rr - h, ci["low"])
                    and _q_close(100 * rr + h, ci["high"])):
                bad(f"{v} {sc} {ph}: 규칙 포착률·델타 구간")
        elif r_.get("capture_pct") is not None:
            bad(f"{v} {sc} {ph}: 규칙 포착률이 ms 칸에 있다")
        for algo, ps in pols.items():
            blk = c["algos"][algo]
            rows = [[rlv[(p["name"], sc, ph, e)] for e in seeds] for p in ps]
            if any(x is None for row in rows for x in row):
                if not blk.get("incomplete"):
                    bad(f"{v} {sc} {ph} {algo}: RL 값 누락이 표시되지 않았다")
                continue
            means, caps = [], []
            for p, rl in zip(ps, rows):
                m, lo, hi, _ = _q_ci([x - y for x, y in zip(rl, ru)])
                means.append(m)
                if not _q_iv(blk["policies"][p["name"]]["diffs"]["rule"], m, lo, hi):
                    bad(f"{v} {sc} {ph} {p['name']}: RL − 규칙(정책별)")
                if ratio:
                    caps.append(100 * _q_mean(a - x for a, x in zip(p1, rl)) / dm)
            m, lo, hi, _ = _q_ci(means)
            if not _q_iv(blk["diffs"]["rule"], m, lo, hi):
                bad(f"{v} {sc} {ph} {algo}: RL − 규칙 t 구간(자유도 {len(means) - 1})")
            if ratio:
                m, lo, hi, _ = _q_ci(caps)
                if not _q_iv(blk.get("rl_capture"), m, lo, hi):
                    bad(f"{v} {sc} {ph} {algo}: RL 포착률")
            elif blk.get("rl_capture") is not None:
                bad(f"{v} {sc} {ph} {algo}: RL 포착률이 ms 칸에 있다")
            rng = random.Random(int(hashlib.sha256(f"106|{v}|{sc}|{ph}|{algo}".encode()).hexdigest()[:16], 16))
            R, C = len(rows), len(rows[0])
            diffs = []
            for _ in range(reps):
                ri = [rng.randrange(R) for _ in range(R)]
                ci_ = [rng.randrange(C) for _ in range(C)]
                diffs.append(_q_mean(rows[r][k] for r in ri for k in ci_) - _q_mean(ru[k] for k in ci_))
            bd = blk["bootstrap"]["diffs"]["rule"]
            if not (_q_close(_q_pct(diffs, 2.5), bd["low"]) and _q_close(_q_pct(diffs, 97.5), bd["high"])):
                bad(f"{v} {sc} {ph} {algo}: 부트스트랩 RL − 규칙")

    # ---- BE 비용·묶음 완료·행동·활성 수 ----
    for r in s["be_cost"]:
        v, sc, ph = r["variant"], r["scenario"], r["phase"]
        p0 = _q_mean(base_be[("-", "P0", sc, ph, e)] for e in seeds)
        m = _q_mean(rule_be[(v, sc, ph, e)] for e in seeds)
        if not _q_close(None if p0 == 0 else 100 * (m - p0) / p0, r["pct_vs_p0"]):
            bad(f"BE {v} {sc} {ph}")
        if r["flag"] != (p0 != 0 and 100 * (m - p0) / p0 <= -10.0):
            bad(f"BE {v} {sc} {ph}: ⚑")
    for r in s["group_completion"]:
        v, sc = r["variant"], r["scenario"]
        vals = [rule_group[(v, sc, e)] for e in seeds]
        if any(x is None for x in vals):
            if not r.get("incomplete"):
                bad(f"묶음 완료 {v} {sc}: 누락이 표시되지 않았다")
            continue
        m, lo, hi, _ = _q_ci(vals)
        if not _q_iv(r["mean_us"], m, lo, hi):
            bad(f"묶음 완료 {v} {sc}")
        p2 = [base_group[(v, "P2", sc, e)] for e in seeds]
        if None not in p2:
            m, lo, hi, _ = _q_ci([a - b for a, b in zip(vals, p2)])
            if not _q_iv(r["diffs"]["P2"], m, lo, hi):
                bad(f"묶음 완료 {v} {sc}: 규칙 − P2")
    acts = {(r["variant"], r["scenario"], r["phase"]): r["all"] for r in s["actions"]}
    cnts = {(r["variant"], r["scenario"], r["phase"]): r for r in s["counts"]}
    for v in variants:
        for sc in scenarios:
            rows = [x for e in seeds for x in rule_dec[(v, sc, e)]]
            for ph in labels[sc] + ["whole"]:
                sel = [x for x in rows if (x["phase"] is not None if ph == "whole" else x["phase"] == ph)]
                a = acts.get((v, sc, ph))
                n_off = sum(1 for x in sel if x["label"] == off_label)
                if a is None or a["decisions"] != len(sel) or (sel and not _q_close(n_off / len(sel), a["off_share"])):
                    bad(f"행동 {v} {sc} {ph}: 결정 수·끔 비율")
                cn = cnts.get((v, sc, ph))
                want_counts = {}
                for x in sel:
                    want_counts[str(x.get("active_pedca"))] = want_counts.get(str(x.get("active_pedca")), 0) + 1
                if cn is None or cn["counts"] != want_counts:
                    bad(f"활성 수 분포 {v} {sc} {ph}")

    status = "PASS" if not findings else "FAIL"
    report = dict(format=FORMAT, experiment=EXPERIMENT, status=status, rule_plan_sha=rule_digest, eval_plan_sha=eval_digest,
                  summary_sha256=cs.file_sha(out / SUMMARY_DIR / "summary.json"), findings=findings[:200],
                  n_findings=len(findings), checked_utc=cs.utc_now(),
                  rule="independent recomputation from records (phase p95 from raw window samples, rule(count) from decision "
                       "rows, rule items and baseline seed values from K15 items.csv, first-phase equality with K15 P2 "
                       "records), own statistics code with the same RNG convention; tolerance rel/abs 1e-9")
    cs.atomic_json(out / SUMMARY_DIR / "audit.json", report)
    return (0 if status == "PASS" else 1), report


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("summarize")
    p.add_argument("--out", required=True, help="규칙 기준선 결과 폴더 (plan-rule)")
    p.add_argument("--eval", required=True, help="RL 본 평가 결과 폴더 (rl_eval_s3_…)")
    p.add_argument("--k15", default=None, help="기본: 규칙 계획에 적힌 경로")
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
        print(f"summary: {len(s['cells'])}칸, 규칙 기록 {len(s['records']['rule'])}개 → {Path(args.out) / SUMMARY_DIR}")
        return 0
    if args.cmd == "audit":
        code, rep = audit(args.out, eval_out=args.eval)
        print(json.dumps(dict(status=rep["status"], n_findings=rep["n_findings"], findings=rep["findings"][:20]),
                         ensure_ascii=False, indent=1))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
