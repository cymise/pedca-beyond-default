"""결정 45 — CWds 정적 선별의 메뉴 v2 집계(단계마다 다시 시험하는 차례로 메꾸기).

왜 별도 모듈인가
----------------
러너 `experiments/cwds_screen.py`(0c91ed6)는 계획 파일이 러너·측정 부품·`pedca_sim/`의 소스 SHA와 판정
설계(`design()`)를 고정한 채 돌고 있다. 결정 45(2026-11-04, 선별 결과를 보기 전)는 러너의 차례로
메꾸기(결정 41 ②)를 대체하지만, 러너를 고치면 남은 실행이 막힌다. 그래서 규칙을 이 모듈에 따로
구현한다. 러너 `summarize`는 계획에 고정된 무결성 점검(결정 41 문자 그대로)으로 남고, **공식 메뉴 v2는
이 모듈의 결과**다(결정 45). 이 모듈은 러너를 import해서 쓰기만 하고 러너 파일은 바꾸지 않는다.

규칙 (결정 45 ②·③, BE 기준은 결정 46)
---------------------------------------
메뉴는 기준 5개(M3·M4·M6·M7·재시도 묶음 = M8)에서 시작한다. 빈자리 M1·M2·M5가 남아 있는 동안 되풀이한다.

1. 남은 후보 전부를 **지금 메뉴**(이미 넣은 항목 포함)에 대해 다시 시험한다. 다음 둘을 모두 만족하는
   조건 c가 하나라도 있으면 통과다.
   (가) 이득 = (지금 메뉴 최선 − 후보) / 지금 메뉴 최선 × 100 ≥ 10 %. 지금 메뉴 최선 = 지금 메뉴 항목의
        주 지표(최악 VO STA 조각 p95) seed 평균 중 최소. 같으면 메뉴 순서(기준 5개 → 넣은 차례)가 앞선 항목.
   (나) c에 BE가 있으면 후보의 BE 성공 바이트 평균 ≥ 0.9 × c의 **처음 기준 최선 항목**의 평균(결정 44·46).
        처음 기준 최선 = 기준 5개 중 주 지표 seed 평균 최소(같으면 기준 순서) = 러너의 `base[c]["item"]` = 1단계의
        메뉴 최선이고, 넣은 항목이 메뉴 최선이 되어도 **단계마다 같다**. 이득 기준(가)만 지금 메뉴 최선을 따라간다.
   그 BE 기준 항목의 바이트가 없는데(재사용 160 B S3 기록) 이득이 문턱에 닿으면 ValueError로
   보충 묶음 `be-bytes-160`을 돌리라고 알린다(러너와 같다 — 규칙을 바꾸지 않는다). 그 바이트 평균이 0이면
   비율을 정의할 수 없어 ValueError(처음 기준 최선에만 해당 — 넣은 항목의 바이트는 기준이 되지 않는다).
2. 통과 후보를 조건 9개 손해율 합의 감소로 줄 세운다. 손해율(c) = (메뉴 최선 − 알려진 최선) / 알려진 최선,
   알려진 최선 = AGILE 아닌 측정 항목 18개(기준 5 + 후보 13) 중 조건별 최선(결정 45 ③).
3. 동률 묶음: 1위와 **나머지 통과 후보 전부**를 비교한다. 둘 중 하나가 지금 메뉴 최선을 (엄격히) 낮추는
   조건이 하나 이상 있고, 그 조건 전부에서 같은 seed 짝 차이의 CI95가 0을 포함하면 가를 수 없다.
   1위가 표준 밖인데 묶음(1위 + 가를 수 없는 후보)에 표준 값(CWds ≤ 2·dsr_min 0)이 있으면, 그중 감소가
   가장 큰 것(같으면 줄 세운 순서 = 표기 사전순)을 넣는다. 아니면 1위를 넣는다.
4. 통과 후보가 없으면 멈춘다. 3개를 넣으면 멈춘다(M1·M2·M5 차례로 배정).

1단계의 시험은 러너의 원래 편입 판정과 같다(메뉴 = 기준 5개, 이득 기준과 BE 기준이 같은 항목) — summarize가
러너 `evaluate_rule`의 `verdicts`와 정확히 같음을 확인하고, 다르면 멈춘다.

입력
----
러너 `summarize`가 `evaluate_rule`에 넘기는 것과 **같은 표·같은 항목 목록**을 만든다(`load_inputs`).
계획 검증, 완료 기록 검증, compat PASS 확인(재사용 M3·M7), 보충 기록의 지문·주 지표 일치(`build_table`)는
러너 함수를 그대로 부른다. 러너 summarize 본문 안에 직접 쓰인 순서·`has_be`·항목 목록만 복사했고,
tests/test_cwds_screen_menu45.py가 러너가 실제로 넘기는 인자와 같음을 고정한다.

명령 (CPython 전용 — 러너처럼 아니면 거부한다)
------------------------------------------------
python3 experiments/cwds_screen_menu45.py summarize --plan P --output R --ef-summary EF --s3-selection S3
python3 experiments/cwds_screen_menu45.py audit     --plan P --output R --ef-summary EF --s3-selection S3

출력은 `<output>/summary45/`의 `summary.json`·`items.csv`·`summary.md`(임시 파일 + 교체로 원자적),
`audit`는 `<output>/summary45/audit.json`. 이 파일은 모듈 수준에서 표준 라이브러리와 러너만 import한다
(러너도 모듈 수준에서는 표준 라이브러리만 — 시뮬레이터를 부르지 않는다).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
from statistics import mean, stdev
import sys
import time

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (계획에 고정된 러너 — 읽기·호출만)

FORMAT45 = 1
EXPERIMENT45 = "cwds_screen_menu45"
#: 이 집계가 따르는 저자 결정(DECISIONS.md): 39 선별 설계·편입 기준, 41 기준 최선의 범위·AGILE 비교만,
#: 44 BE 보호 = 성공 바이트, 45 단계마다 다시 시험, 46 BE 보호 기준 = 처음 기준 최선으로 고정.
DECISIONS45 = ["39", "41", "44", "45", "46"]
RUNNER_PATH = "experiments/cwds_screen.py"
MODULE_PATH = "experiments/cwds_screen_menu45.py"
SUMMARY_DIR = "summary45"

STOP_NONE_PASS = "no candidate passes against the current menu"
STOP_SLOTS_FULL = "all free slots filled"
STOP_NO_CANDIDATE = "no eligible candidate left"
CHOICE_TOP = "top"
CHOICE_STANDARD = "standard preferred within tie group"


def design45() -> dict:
    """결정 45 규칙의 글 — summary.json에 싣는다(검토자가 무엇을 계산했는지 바로 읽게)."""
    return dict(
        decisions=list(DECISIONS45),
        replaces="decision 41 ② greedy fill (runner summarize keeps it as the plan-locked integrity check)",
        start_menu="baseline items M3, M4, M6, M7, M8(retry bundle)",
        retest=("every step re-tests every remaining candidate against the CURRENT menu (baseline + items "
                "already added); pass iff some condition c has gain = (current_menu_best_mean_c - item_mean_c) / "
                "current_menu_best_mean_c * 100 >= gain_threshold_pct AND (no BE in c OR mean BE success "
                "bytes(item) >= be_keep_ratio * mean BE success bytes(baseline-best item in c)); current menu "
                "best = argmin seed mean over the current menu, ties by menu order (baseline order, then order "
                "added)"),
        be_reference=("decision 46: the BE guard reference is FIXED to the baseline-best item of c (argmin seed "
                      "mean over the 5 baseline items, ties by baseline order = rule45.baseline[c].item = the "
                      "step-1 menu best) at every step; only the gain reference follows the current menu best; "
                      "per condition the steps record reference_item (gain) and be_reference_item (BE, null "
                      "when c has no BE)"),
        missing_reference_bytes=("ValueError naming subset be-bytes-160 when the baseline-best item has no BE "
                                 "bytes and the gain reaches the threshold (same as the runner); ValueError "
                                 "when its mean BE bytes is 0 (ratio undefined)"),
        ranking=("passing candidates by reduction of sum_c regret(c), regret(c) = (menu_best_c - known_best_c) "
                 "/ known_best_c; known_best over the 18 measured non-AGILE items (decision 45 ③); exact "
                 "reduction ties ordered standard first, then label (same key as the runner)"),
        tie=("top vs EVERY other passing candidate j: tied iff the conditions where top or j strictly lowers "
             "the current menu best are non-empty and the paired seed CI95 of top - j includes 0 in all of "
             "them; if top is non-standard and the tie group (top + tied j) holds a standard item "
             "(cwds <= 2, dsr_min 0), add the standard item with the largest reduction (ranked order breaks "
             "exact ties), else add top"),
        stop="no candidate passes, or len(free_slots) items added; slots assigned in order",
        gain_threshold_pct=cs.GAIN_THRESHOLD_PCT, be_keep_ratio=cs.BE_KEEP_RATIO,
        free_slots=list(cs.FREE_SLOTS), t95_df2=cs.T95_DF2,
    )


# ======================================================================
# 규칙 본체 — 순수 함수(합성 표로 시험한다)
# ======================================================================
def evaluate_rule45(table, has_be, baseline, eligible, nonagile, *, standard=cs.is_standard_item,
                    threshold=cs.GAIN_THRESHOLD_PCT, be_ratio=cs.BE_KEEP_RATIO, slots=cs.FREE_SLOTS) -> dict:
    """결정 45 ② 차례로 메꾸기. 입력 모양은 러너 `evaluate_rule`과 같다.

    table[c][item] = dict(primary=[seed 값 3], be_bytes=[seed 값 3] 또는 None, ...); has_be[c] = BE가 있는 조건.
    baseline·eligible·nonagile = 항목 표기 목록(nonagile = 알려진 최선의 모집단).
    반환: 단계마다 후보 전부의 조건별 이득·BE 비·통과·손해율 감소, 동률 묶음과 CI, 고른 항목, 멈춘 이유,
    최종 메뉴·손해율, 빈자리 배정, 그리고 러너 `verdicts`와 같은 모양의 1단계 판정(`initial_verdicts`).

    조건별 기록의 기준은 둘이다(결정 46). `reference_item`·`reference_mean` = 이득(가)의 기준 = 지금 메뉴 최선,
    `be_reference_item` = BE 보호(나)의 기준 = 처음 기준 최선(반환의 `baseline[c]["item"]`, 단계마다 같다 — c에 BE가
    없으면 None). `be_bytes_ratio`는 후보 바이트 평균 / 처음 기준 최선 바이트 평균이다.
    """
    conds = list(table)
    slots = list(slots)
    means = {c: {i: mean(table[c][i]["primary"]) for i in table[c]} for c in conds}

    def bytes_mean(c, item):
        values = table[c][item].get("be_bytes")
        return None if values is None else mean(values)

    def menu_best(menu):
        """조건별 지금 메뉴 최선(러너의 기준 최선과 같은 구조·같은 동률 처리 — 메뉴 순서)."""
        out = {}
        for c in conds:
            best = min(menu, key=lambda i: (means[c][i], menu.index(i)))
            out[c] = dict(item=best, mean=means[c][best],
                          be_bytes_mean=bytes_mean(c, best) if has_be[c] else None)
        return out

    known_best = {c: min(means[c][i] for i in nonagile) for c in conds}
    # BE 보호의 기준 = 처음 기준 최선(결정 46) — 기준 5개만으로 한 번 정하고 단계마다 그대로 쓴다.
    be_reference = menu_best(list(baseline))

    def regret(menu):
        return {c: (min(means[c][i] for i in menu) - known_best[c]) / known_best[c] for c in conds}

    def test_condition(c, item, ref, be_ref):
        """조건 하나의 (가)·(나). 러너 `evaluate_rule`의 판정 식과 같은 계산 순서.

        ref = 이득 기준(지금 메뉴 최선), be_ref = BE 기준(처음 기준 최선, 결정 46). 1단계에서는 같은 항목이다.
        """
        gain = (ref["mean"] - means[c][item]) / ref["mean"] * 100
        ratio = None
        if has_be[c] and be_ref["be_bytes_mean"] is not None:
            item_bytes = bytes_mean(c, item)
            if item_bytes is None:
                if gain >= threshold:
                    raise ValueError(f"{c}: 후보 {item}의 이득 {gain:.2f} %가 문턱을 넘었는데 후보의 BE 성공 바이트가 없다")
            elif be_ref["be_bytes_mean"] == 0:
                raise ValueError(f"{c}: BE 기준 항목(처음 기준 최선) {be_ref['item']}의 BE 성공 바이트 평균이 0 — "
                                 "비율을 정의할 수 없다")
            else:
                ratio = item_bytes / be_ref["be_bytes_mean"]
        if not has_be[c]:
            be_ok = True
        elif ratio is not None:
            be_ok = ratio >= be_ratio
        elif gain >= threshold:
            raise ValueError(
                f"{c}: 후보 {item}의 이득 {gain:.2f} %가 문턱을 넘었는데 BE 기준 항목(처음 기준 최선) {be_ref['item']}의 "
                "BE 성공 바이트가 없다(재사용 160 B S3 기록) — `run --subset be-bytes-160`을 돌린 뒤 다시 summarize")
        else:
            be_ok = None  # 이득 문턱 미달이라 판정에 필요 없다
        return dict(reference_item=ref["item"], reference_mean=ref["mean"],
                    be_reference_item=be_ref["item"] if has_be[c] else None, gain_pct=gain,
                    be_bytes_ratio=ratio, be_ok=be_ok, passes=gain >= threshold and be_ok is True,
                    delta_vs_menu_best=cs.paired_ci(table[c][item]["primary"], table[c][ref["item"]]["primary"]))

    def assess(menu, remaining):
        ref = menu_best(menu)
        current = regret(menu)
        total = sum(current.values())
        candidates = {}
        for item in remaining:
            per = {c: test_condition(c, item, ref[c], be_reference[c]) for c in conds}
            after = regret(menu + [item])
            candidates[item] = dict(
                standard=standard(item), conditions=per, passes=any(v["passes"] for v in per.values()),
                passing_conditions=[c for c in conds if per[c]["passes"]],
                reduction=total - sum(after.values()),
                lowers_menu_best_in=[c for c in conds if means[c][item] < ref[c]["mean"]])
        return dict(menu_best=ref, regret=current, regret_sum=total, candidates=candidates)

    menu, remaining, added, steps = list(baseline), list(eligible), [], []
    initial = assess(menu, remaining)
    assessment, stop = initial, None
    while True:
        if len(added) >= len(slots):
            stop = STOP_SLOTS_FULL
            break
        if not remaining:
            stop = STOP_NO_CANDIDATE
            break
        if assessment is None:
            assessment = assess(menu, remaining)
        cands = assessment["candidates"]
        passing = [i for i in remaining if cands[i]["passes"]]
        step = dict(step=len(steps) + 1, menu_before=list(menu), menu_best_before=assessment["menu_best"],
                    regret_before=assessment["regret"], regret_sum_before=assessment["regret_sum"],
                    candidates=cands, passing=passing)
        if not passing:
            step.update(ranked=[], tie=None, chosen=None, slot=None, choice=None)
            steps.append(step)
            stop = STOP_NONE_PASS
            break
        if threshold > 0:
            for i in passing:  # 이득 > 0인 조건에서 메뉴 최선이 엄격히 내려가므로 감소는 항상 양수다
                if not cands[i]["reduction"] > 0:
                    raise ValueError(f"통과 후보 {i}의 손해율 감소가 양수가 아니다 — 알려진 최선 모집단 확인")
        ranked = sorted(passing, key=lambda i: (-cands[i]["reduction"], not cands[i]["standard"], i))
        top = ranked[0]
        comparisons = []
        for j in ranked[1:]:
            drive = [c for c in conds
                     if c in set(cands[top]["lowers_menu_best_in"]) | set(cands[j]["lowers_menu_best_in"])]
            cis = {c: cs.paired_ci(table[c][top]["primary"], table[c][j]["primary"]) for c in drive}
            tied = bool(drive) and all(cs.ci_includes_zero(v) for v in cis.values())
            comparisons.append(dict(item=j, standard=cands[j]["standard"], reduction=cands[j]["reduction"],
                                    conditions=drive, paired_ci=cis, tied=tied))
        group = [top] + [x["item"] for x in comparisons if x["tied"]]  # 줄 세운 순서 그대로
        chosen, choice = top, CHOICE_TOP
        if not cands[top]["standard"]:
            standard_in_group = [i for i in group if cands[i]["standard"]]
            if standard_in_group:
                chosen, choice = standard_in_group[0], CHOICE_STANDARD
        menu.append(chosen)
        remaining.remove(chosen)
        added.append(chosen)
        after = regret(menu)
        step.update(ranked=[dict(item=i, reduction=cands[i]["reduction"], standard=cands[i]["standard"])
                            for i in ranked],
                    tie=dict(top=top, comparisons=comparisons, group=group,
                             standard_preferred=choice == CHOICE_STANDARD),
                    chosen=chosen, slot=slots[len(added) - 1], choice=choice,
                    regret_after=after, regret_sum_after=sum(after.values()))
        steps.append(step)
        assessment = None

    after_cap = None
    if stop == STOP_SLOTS_FULL and remaining:
        # 정보용: 상한이 실제로 무엇을 막았나(규칙 결과에는 영향 없음).
        try:
            late = assess(menu, remaining)
            after_cap = dict(informational=True,
                             passing=[i for i in remaining if late["candidates"][i]["passes"]],
                             passing_conditions={i: late["candidates"][i]["passing_conditions"]
                                                 for i in remaining if late["candidates"][i]["passes"]})
        except ValueError as exc:
            after_cap = dict(informational=True, error=str(exc))

    initial_verdicts = {}
    for item in eligible:
        v = initial["candidates"][item]
        initial_verdicts[item] = dict(
            conditions={c: dict(gain_pct=p["gain_pct"], be_bytes_ratio=p["be_bytes_ratio"], be_ok=p["be_ok"],
                                passes=p["passes"], delta_vs_baseline_best=p["delta_vs_menu_best"])
                        for c, p in v["conditions"].items()},
            passes=v["passes"], passing_conditions=v["passing_conditions"], standard=v["standard"])
    final_regret = regret(menu)
    return dict(rule="decision 45 ②", means=means, known_best=known_best, baseline=initial["menu_best"],
                initial_verdicts=initial_verdicts,
                initial_passing=[i for i in eligible if initial_verdicts[i]["passes"]],
                steps=steps, added=added, slot_assignment=dict(zip(slots, added)), stop_reason=stop,
                final_menu=list(menu), final_menu_best=menu_best(menu), final_regret=final_regret,
                final_regret_sum=sum(final_regret.values()), after_cap=after_cap)


def first_divergent_step(a, b):
    """두 추가 순서가 처음 갈리는 단계(1부터). 같으면 None. 한쪽이 짧으면 그다음 단계."""
    for k in range(max(len(a), len(b))):
        x = a[k] if k < len(a) else None
        y = b[k] if k < len(b) else None
        if x != y:
            return k + 1
    return None


def compare_with_runner(rule45, runner) -> dict:
    """러너 `evaluate_rule`(결정 41 ② 문자 그대로)과 결정 45의 차이. 1단계 판정이 다르면 ValueError."""
    for key in ("means", "known_best", "baseline"):
        if rule45[key] != runner[key]:
            raise ValueError(f"러너와 {key}가 다르다 — 같은 표에서 같은 값이어야 한다")
    if rule45["initial_verdicts"] != runner["verdicts"] or rule45["initial_passing"] != runner["passing"]:
        raise ValueError("결정 45 1단계 판정이 러너의 편입 판정과 다르다(메뉴 = 기준 5개라 같아야 한다)")
    step = first_divergent_step(rule45["added"], runner["added"])
    return dict(rule="decision 41 ② literal (runner evaluate_rule, plan-locked)",
                initial_verdicts_equal=True, added=runner["added"], slot_assignment=runner["slot_assignment"],
                stop_reason=runner["stop_reason"], passing=runner["passing"],
                same_added=rule45["added"] == runner["added"],
                same_slot_assignment=rule45["slot_assignment"] == runner["slot_assignment"],
                first_divergent_step=step,
                at_divergence=None if step is None else dict(
                    decision45=rule45["added"][step - 1] if step <= len(rule45["added"]) else None,
                    runner=runner["added"][step - 1] if step <= len(runner["added"]) else None),
                runner_steps=[dict(step=s["step"], slot=s["slot"], chosen=s["chosen"],
                                   ranked=[dict(item=r["item"], reduction=r["reduction"]) for r in s["ranked"]],
                                   tie=s["tie"]) for s in runner["greedy"]])


# ======================================================================
# 입력 — 러너 summarize가 evaluate_rule에 넘기는 것과 같다
# ======================================================================
def load_inputs(plan_path, output, ef_summary, s3_dir, compat_path=None) -> dict:
    """러너 `summarize`(cwds_screen.py)의 앞부분 복사본 — 같은 함수를 같은 순서로 부른다.

    계획 검증(`load_plan`: 작업·묶음·판정 설계가 러너 고정값과 같은가) → 본실험 기록 전부 검증(`load_records`)
    → E·F 요약 → compat PASS·같은 기록·같은 예전 출처(`check_compat_report`) → 보충 기록(있는 것만) →
    표(`build_table`: 보충 기록은 지문·주 지표가 재사용 S3 기록과 같아야 쓰인다). 그 뒤 `has_be`·기준·후보·
    알려진 최선 모집단 목록은 러너 summarize 본문과 같은 식이다.
    """
    plan = cs.load_plan(plan_path)
    records = cs.load_records(plan, output, plan["subsets"]["default"])
    ef_records, ef_meta = cs.load_ef_summary(ef_summary)
    compat = cs.read_json(compat_path or Path(output) / "compat.json")
    cs.check_compat_report(compat, plan, records, ef_meta, ef_records, s3_dir)
    supplement = cs.load_records(plan, output, plan["subsets"]["be-bytes-160"], require_all=False)
    table, provenance, _mechanism = cs.build_table(plan, records, ef_records, s3_dir, supplement)
    has_be = {cs.condition_key(c): cs.COMPOSITIONS[c["composition"]][1] > 0 for c in cs.conditions()}
    baseline = [cs.M3, cs.M4, cs.M6, cs.M7, cs.BUNDLE]
    eligible = list(plan["design"]["eligible_items"])  # 표준 값 전용 계획이면 거른 후보(결정 129)
    return dict(plan=plan, records=records, supplement=supplement, compat=compat, ef_meta=ef_meta,
                table=table, provenance=provenance, has_be=has_be, baseline=baseline, eligible=eligible,
                nonagile=baseline + eligible)


# ======================================================================
# 출력
# ======================================================================
def atomic_text(path, text: str) -> None:
    """임시 파일을 다 쓰고 fsync한 뒤 교체한다(러너 `atomic_json`과 같은 방식, 텍스트용)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(text.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def slot_name_of(rule45, item):
    for slot, label in rule45["slot_assignment"].items():
        if label == item:
            return slot
    return None


def build_rows(table, has_be, baseline, eligible, provenance, rule45, excluded=None) -> list[dict]:
    """조건 × 항목 행(20항목 × 9조건). 단계별 이득 기준·이득·BE 기준·BE 비·통과는 그 단계에 후보로 남아 있던 항목만."""
    rows = []
    excluded = set(excluded or ())
    added_step = {s["chosen"]: s["step"] for s in rule45["steps"] if s["chosen"]}
    for c in table:
        base = rule45["baseline"][c]
        final = rule45["final_menu_best"][c]
        for item in table[c]:
            est = cs.seed_estimate(table[c][item]["primary"])
            bytes_values = table[c][item]["be_bytes"]
            per_step = []
            for s in rule45["steps"]:
                v = s["candidates"].get(item)
                per_step.append(None if v is None else dict(
                    reference_item=v["conditions"][c]["reference_item"],
                    be_reference_item=v["conditions"][c]["be_reference_item"], gain_pct=v["conditions"][c]["gain_pct"],
                    be_bytes_ratio=v["conditions"][c]["be_bytes_ratio"], passes=v["conditions"][c]["passes"]))
            rows.append(dict(
                condition=c, item=item,
                menu_name=cs.menu_name(item) or slot_name_of(rule45, item),
                role=("baseline" if item in baseline else "eligible" if item in eligible
                      else "excluded_nonstandard" if item in excluded else "agile_comparison"),
                standard=cs.is_standard_item(item), source=provenance[c][item][0]["kind"],
                primary=est, be_success_bytes=None if bytes_values is None else cs.seed_estimate(bytes_values),
                be_txop_attempts=cs.seed_estimate(table[c][item]["be_txops"]),
                gain_pct_vs_baseline_best=(base["mean"] - est["mean"]) / base["mean"] * 100,
                gain_pct_vs_final_menu_best=(final["mean"] - est["mean"]) / final["mean"] * 100,
                is_final_menu_best=final["item"] == item,
                is_known_best=(item in baseline or item in eligible)
                and rule45["means"][c][item] == rule45["known_best"][c],
                steps=per_step, added_step=added_step.get(item), slot45=slot_name_of(rule45, item),
                in_final_menu45=item in rule45["final_menu"], has_be=has_be[c]))
    return rows


def _cell(x):
    return "" if x is None else x


def csv_text(rows, n_slots) -> str:
    columns = ["condition", "item", "menu_name", "role", "standard", "source", "mean_us", "ci95_low_us",
               "ci95_high_us", "seed1_us", "seed2_us", "seed3_us", "be_success_bytes_mean",
               "be_txop_attempts_mean", "gain_pct_vs_baseline_best", "gain_pct_vs_final_menu_best",
               "is_final_menu_best", "is_known_best", "added_step", "slot45", "in_final_menu45"]
    for k in range(1, n_slots + 1):
        columns += [f"step{k}_reference_item", f"step{k}_gain_pct", f"step{k}_be_reference_item",
                    f"step{k}_be_bytes_ratio", f"step{k}_passes_condition"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    for r in rows:
        p = r["primary"]
        row = dict(condition=r["condition"], item=r["item"], menu_name=_cell(r["menu_name"]), role=r["role"],
                   standard=r["standard"], source=r["source"], mean_us=p["mean"], ci95_low_us=p["ci95"][0],
                   ci95_high_us=p["ci95"][1], seed1_us=p["values"][0], seed2_us=p["values"][1],
                   seed3_us=p["values"][2], be_success_bytes_mean=_cell((r["be_success_bytes"] or {}).get("mean")),
                   be_txop_attempts_mean=r["be_txop_attempts"]["mean"],
                   gain_pct_vs_baseline_best=r["gain_pct_vs_baseline_best"],
                   gain_pct_vs_final_menu_best=r["gain_pct_vs_final_menu_best"],
                   is_final_menu_best=r["is_final_menu_best"], is_known_best=r["is_known_best"],
                   added_step=_cell(r["added_step"]), slot45=_cell(r["slot45"]),
                   in_final_menu45=r["in_final_menu45"])
        for k in range(1, n_slots + 1):
            s = r["steps"][k - 1] if k <= len(r["steps"]) else None
            row[f"step{k}_reference_item"] = "" if s is None else s["reference_item"]
            row[f"step{k}_gain_pct"] = "" if s is None else s["gain_pct"]
            row[f"step{k}_be_reference_item"] = "" if s is None else _cell(s["be_reference_item"])
            row[f"step{k}_be_bytes_ratio"] = "" if s is None else _cell(s["be_bytes_ratio"])
            row[f"step{k}_passes_condition"] = "" if s is None else s["passes"]
        writer.writerow(row)
    return buffer.getvalue()


def _ms(us):
    return "—" if us is None else f"{us / 1000:.3f}"


def _pct(x):
    return "—" if x is None else f"{x:+.1f}"


def _num(x, digits=3):
    return "—" if x is None else f"{x:.{digits}f}"


def _std(flag):
    return "예" if flag else "아니오"


def _be_cell(cell):
    """단계 표의 BE 칸: 바이트 비와 그 분모인 BE 기준 항목(처음 기준 최선, 결정 46). BE 없는 조건은 —."""
    if cell["be_reference_item"] is None:
        return _num(cell["be_bytes_ratio"])
    return f"{_num(cell['be_bytes_ratio'])} (`{cell['be_reference_item']}`)"


STOP_KO = {STOP_NONE_PASS: "지금 메뉴에 대해 통과하는 후보가 없다", STOP_SLOTS_FULL: "빈자리 3개를 다 채웠다",
           STOP_NO_CANDIDATE: "남은 후보가 없다"}


def _stop_ko(reason):
    return f"{STOP_KO.get(reason, reason)} (`{reason}`)"


def _menu_ko(menu, slot_assignment):
    names = {v: k for k, v in slot_assignment.items()}
    return ", ".join(f"{cs.menu_name(i) or names.get(i, '?')} `{i}`" for i in menu)


def markdown45(value) -> str:
    """사람이 읽는 한국어 요약(결정 45 단계별 기록·메뉴 v2·러너 규칙과의 비교)."""
    rule, prov, cmp_ = value["rule45"], value["provenance"], value["runner_comparison"]
    lines = [
        "# CWds 정적 선별 — 메뉴 v2 집계 (결정 45, 저자 검토 전 초안)", "",
        f"계획 SHA `{value['plan_sha']}` · compat {value['compat']['status']} · 계산 "
        f"{prov['interpreter']['python_implementation']} {prov['interpreter']['python_version']} · "
        f"러너 SHA `{prov['runner_sha'][:12]}…`({'계획 고정값과 같음' if prov['runner_matches_plan'] else '**계획 고정값과 다름**'}) · "
        f"이 모듈 SHA `{prov['module_sha'][:12]}…`", "",
        *cs.candidate_filter_lines({"eligible_items": value["items"]["eligible"],
                                    "candidate_filter": value.get("candidate_filter")}),
        "근거 결정(DECISIONS.md): 39 선별 설계·편입 기준 · 41 기준 최선의 범위·AGILE은 비교만 · "
        "44 BE 보호 = 성공 바이트 · 45 단계마다 다시 시험(이 집계) · 46 BE 보호 기준 = 처음 기준 최선 고정.", "",
        "## 규칙 (결정 45 ②·③, BE 기준은 결정 46)", "",
        "- 메뉴는 기준 5개(M3·M4·M6·M7·M8 = 재시도 묶음)에서 시작한다. 빈자리 = M1·M2·M5(차례로 배정).",
        "- 단계마다 남은 후보 전부를 **지금 메뉴**(넣은 항목 포함)에 대해 다시 시험한다. 통과 = 어느 조건 c에서 "
        "(가) 이득 = (지금 메뉴 최선 − 후보) / 지금 메뉴 최선 × 100 ≥ 10 % 이고 (나) c에 BE가 있으면 후보의 BE 성공 "
        "바이트 ≥ 0.9 × c의 **처음 기준 최선 항목**(기준 5개 중 주 지표 seed 평균 최선, 같으면 기준 순서 — 넣은 항목이 "
        "메뉴 최선이 되어도 단계마다 같다, 결정 46). 이득 기준(가)만 지금 메뉴 최선을 따라간다.",
        "- 통과 후보는 조건 9개의 손해율 합 감소로 줄 세운다. 손해율(c) = (메뉴 최선 − 알려진 최선) / 알려진 최선, "
        "알려진 최선 = AGILE 아닌 18항목(기준 5 + 후보 13) 중 조건별 최선.",
        "- 동률 묶음: 1위와 나머지 통과 후보 **전부**를 비교한다. 둘 중 하나가 메뉴 최선을 낮추는 모든 조건에서 "
        "같은 seed 짝 차이의 CI95가 0을 포함하면 가를 수 없다. 1위가 표준 밖이고 묶음에 표준 값이 있으면 그중 "
        "감소가 가장 큰 표준 값을 넣는다.",
        "- 통과 후보가 없거나 3개를 넣으면 멈춘다.", "",
        "용어: 주 지표 = 최악 VO STA 조각 p95(ms, seed 1–3 평균). CI95 = 같은 seed 짝 차이 평균의 95 % 신뢰구간"
        "(t 분포, 자유도 2). 표준 값 = CWds ≤ 2·dsr_min 0(§9.4.2.360.3 인코딩 안). 표준 밖 = CWds 3(reserved)·"
        "dsr_min −1(`ds-1to0`)·AGILE LOW. BE 바이트 비 = BE 성공 모델 바이트(STA·AP) 평균 / 그 조건 처음 기준 최선 "
        "항목(BE 기준 항목) 평균. 이득 기준 항목 = 그 단계의 지금 메뉴 최선.", "",
        "## 결과 — 메뉴 v2 (결정 45)", "",
        "| 자리 | 항목 | 표준 | 들어간 단계 |", "|---|---|---|---|"]
    added_step = {s["chosen"]: s["step"] for s in rule["steps"] if s["chosen"]}
    for slot, item in value["menu_v2"].items():
        if item is None:
            lines.append(f"| {slot} | (빈자리 — 통과 후보 없음) | | |")
        else:
            lines.append(f"| {slot} | `{item}` | {_std(cs.is_standard_item(item))} | "
                         f"{added_step.get(item, '기준')} |")
    lines += ["", f"멈춤: {_stop_ko(rule['stop_reason'])}.", ""]
    if rule["after_cap"]:
        ac = rule["after_cap"]
        lines += [("상한 뒤 점검(정보용, 결과에 영향 없음): 3개를 넣은 뒤에도 지금 메뉴에 대해 통과하는 후보 = "
                   + (", ".join(f"`{i}`" for i in ac.get("passing", [])) or "없음")
                   + (f" (오류: {ac['error']})" if ac.get("error") else "") + "."), ""]
    lines += ["## 조건별 메뉴 최선", "",
              "기준 최선 = 1단계의 메뉴 최선이자 BE 있는 조건의 BE 보호 기준 항목(단계마다 같다, 결정 46).", "",
              "| 조건 | BE | 기준 최선 (ms) | 최종 메뉴 최선 (ms) | 알려진 최선 (ms) | 손해율 시작 → 끝 |",
              "|---|---|---|---|---|---|"]
    start_regret = rule["steps"][0]["regret_before"] if rule["steps"] else rule["final_regret"]
    for c in rule["known_best"]:
        b, f = rule["baseline"][c], rule["final_menu_best"][c]
        lines.append(f"| {c} | {'있음' if value['has_be'][c] else '없음'} | `{b['item']}` {_ms(b['mean'])} | "
                     f"`{f['item']}` {_ms(f['mean'])} | {_ms(rule['known_best'][c])} | "
                     f"{_num(start_regret[c], 4)} → {_num(rule['final_regret'][c], 4)} |")
    lines += ["", "## 단계별 기록", ""]
    for s in rule["steps"]:
        lines += [f"### {s['step']}단계 — 지금 메뉴: " + _menu_ko(s["menu_before"], rule["slot_assignment"]), "",
                  f"손해율 합 {s['regret_sum_before']:.4f}. 통과 후보 {len(s['passing'])}개.", "",
                  "| 후보 | 표준 | 통과 | 통과 조건 | 최대 이득 % (조건, 이득 기준 항목) | 그 조건 BE 바이트 비 (BE 기준 항목) | "
                  "손해율 합 감소 |",
                  "|---|---|---|---|---|---|---|"]
        rank = {r["item"]: n for n, r in enumerate(s["ranked"])}
        order = sorted(s["candidates"], key=lambda i: (i not in rank, rank.get(i, 0),
                                                        -max(v["gain_pct"] for v in s["candidates"][i]["conditions"].values()), i))
        for item in order:
            v = s["candidates"][item]
            best_c = max(v["conditions"], key=lambda c: v["conditions"][c]["gain_pct"])
            bc = v["conditions"][best_c]
            lines.append(f"| `{item}` | {_std(v['standard'])} | {'통과' if v['passes'] else '—'} | "
                         f"{', '.join(v['passing_conditions']) or '—'} | {_pct(bc['gain_pct'])} ({best_c}, "
                         f"`{bc['reference_item']}`) | {_be_cell(bc)} | {v['reduction']:.4f} |")
        if s["tie"] and not s["tie"]["comparisons"]:
            lines += ["", f"통과 후보가 1위 `{s['tie']['top']}` 하나뿐이라 동률 비교가 없다."]
        elif s["tie"]:
            tie = s["tie"]
            lines += ["", f"동률 비교 — 1위 `{tie['top']}`(표준: {_std(s['candidates'][tie['top']]['standard'])}) 대 "
                      "나머지 통과 후보 전부. Δ = 1위 − 후보(같은 seed 짝), 비교 조건 = 둘 중 하나가 지금 메뉴 최선을 "
                      "낮추는 조건:", "",
                      "| 후보 | 표준 | 감소 | 비교 조건: Δ ms (CI95) | 가를 수 없음 |", "|---|---|---|---|---|"]
            for x in tie["comparisons"]:
                cells = "; ".join(f"{c}: {_ms(ci['mean'])} ({_ms(ci['ci95'][0])}, {_ms(ci['ci95'][1])})"
                                  for c, ci in x["paired_ci"].items())
                lines.append(f"| `{x['item']}` | {_std(x['standard'])} | {x['reduction']:.4f} | {cells} | "
                             f"{'예' if x['tied'] else '아니오'} |")
            lines += ["", "동률 묶음(1위 + 가를 수 없는 후보): " + ", ".join(f"`{i}`" for i in tie["group"]) + "."]
        if s["chosen"]:
            lines += ["", f"**선택: {s['slot']} ← `{s['chosen']}`** "
                      f"({'1위' if s['choice'] == CHOICE_TOP else '동률 묶음 안 표준 값 우선'}) — 손해율 합 "
                      f"{s['regret_sum_before']:.4f} → {s['regret_sum_after']:.4f}.", ""]
        else:
            lines += ["", "**선택 없음 — 지금 메뉴에 대해 통과하는 후보가 없다.**", ""]
    lines += ["## 결정 41 ② 문자 그대로(러너 summarize, 계획 고정 무결성 점검)와 비교", "",
              "1단계 판정(메뉴 = 기준 5개)은 러너의 편입 판정과 정확히 같다"
              f"(`initial_verdicts_equal` = {cmp_['initial_verdicts_equal']}).", "",
              "| | 추가 순서 | 빈자리 배정 | 멈춤 |", "|---|---|---|---|",
              f"| 결정 45 (공식) | {', '.join(f'`{i}`' for i in rule['added']) or '없음'} | "
              f"{', '.join(f'{k}=`{v}`' for k, v in rule['slot_assignment'].items()) or '—'} | "
              f"{_stop_ko(rule['stop_reason'])} |",
              f"| 결정 41 ② (러너) | {', '.join(f'`{i}`' for i in cmp_['added']) or '없음'} | "
              f"{', '.join(f'{k}=`{v}`' for k, v in cmp_['slot_assignment'].items()) or '—'} | "
              f"`{cmp_['stop_reason']}` |",
              ""]
    if cmp_["first_divergent_step"] is None:
        lines += ["두 규칙의 결과가 같다.", ""]
    else:
        d = cmp_["at_divergence"]
        lines += [f"**{cmp_['first_divergent_step']}단계에서 갈린다**: 결정 45 = "
                  f"{'`' + d['decision45'] + '`' if d['decision45'] else '멈춤'}, 러너 = "
                  f"{'`' + d['runner'] + '`' if d['runner'] else '멈춤'}. 공식 메뉴 v2는 결정 45의 결과다.", ""]
    supp = value["supplement_records"]
    reused160 = [(c, i) for c in value["table"] if c.startswith("160B-") for i in (cs.M3, cs.M7)]
    filled = sum(value["table"][c][i]["be_bytes"] is not None for c, i in reused160)
    lines += ["## 참고", "",
              "- AGILE HIGH·LOW는 비교 기준선만이고 후보가 아니다(결정 41 ③). AGILE은 설정 단계에서 켜서 워밍업부터 "
              "AGILE로 돌고, 다른 항목은 1 s에 바뀐다(F7). 측정 구간은 같고 메뉴 판정에는 쓰지 않는다.",
              "- BE 보호는 BE 성공 바이트로 본다(결정 44). BE TXOP 시도 수(`be_txops`, RTS로 시작, CTS 실패 포함)는 "
              "`items.csv`에 보고용으로만 싣는다.",
              f"- 160 B 재사용 M3·M7의 BE 바이트: 보충 `be-bytes-160` 기록 {len(supp)}/{len(reused160) * len(cs.SEEDS)}개가 "
              f"있고, seed 3개가 다 있어 바이트를 채운 항목은 {filled}/{len(reused160)}개다(지문·주 지표가 재사용 S3 기록과 "
              "같을 때만 쓰인다. 바이트가 없는 항목은 그 조건 BE 보호가 필요할 때만 summarize를 멈춘다).",
              "- 손해율 감소는 주 지표만으로 계산한다(결정 41 ②의 정의 그대로 — BE 보호는 통과 판정에만 쓰인다).",
              "- 전 항목 표·기전 지표(DS-CTS 수신 이벤트 등)는 러너 `summary/summary.md`에 있다. 이 파일의 수치는 "
              "`summary45/summary.json`(정본)·`items.csv`.", ""]
    return "\n".join(lines)


def provenance45(plan) -> dict:
    runner_sha = cs.file_sha(REPO / RUNNER_PATH)
    in_plan = plan["source_sha"].get(RUNNER_PATH)
    return dict(plan_sha=cs.plan_sha(plan), plan_git_commit=plan["git_commit"], runner_path=RUNNER_PATH,
                runner_sha=runner_sha, runner_sha_in_plan=in_plan, runner_matches_plan=runner_sha == in_plan,
                module_path=MODULE_PATH, module_sha=cs.file_sha(Path(__file__).resolve()),
                interpreter=cs.interpreter(), decisions=list(DECISIONS45))


def summarize45(plan_path, output, ef_summary, s3_dir, compat_path=None, summary_dir=None) -> dict:
    """결정 45 공식 메뉴 v2. 러너와 같은 입력·같은 관문, 러너 규칙(결정 41 ②)과의 차이를 함께 싣는다."""
    cs.require_cpython("cwds_screen_menu45 summarize")
    inputs = load_inputs(plan_path, output, ef_summary, s3_dir, compat_path)
    plan, table, has_be = inputs["plan"], inputs["table"], inputs["has_be"]
    baseline, eligible, nonagile = inputs["baseline"], inputs["eligible"], inputs["nonagile"]
    rule = evaluate_rule45(table, has_be, baseline, eligible, nonagile)
    runner = cs.evaluate_rule(table, has_be, baseline, eligible, nonagile)
    comparison = compare_with_runner(rule, runner)
    cfilter = plan["design"].get("candidate_filter")
    rows = build_rows(table, has_be, baseline, eligible, inputs["provenance"], rule,
                      excluded=[e["item"] for e in cfilter["excluded"]] if cfilter else None)
    menu_v2 = {"M1": None, "M2": None, "M3": cs.M3, "M4": cs.M4, "M5": None, "M6": cs.M6, "M7": cs.M7,
               "M8": cs.BUNDLE}
    menu_v2.update(rule["slot_assignment"])
    compat = inputs["compat"]
    value = dict(
        format=FORMAT45, experiment=EXPERIMENT45, plan_sha=cs.plan_sha(plan), draft=True,
        note="저자 검토 전 초안. 공식 메뉴 v2 = 결정 45 ② 규칙의 결과(이 파일). 러너 summarize는 결정 41 문자 그대로의 무결성 점검.",
        decisions=list(DECISIONS45), provenance=provenance45(plan),
        compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]),
        rule_design=design45(), has_be=has_be,
        items=dict(baseline=baseline, eligible=eligible, nonagile=nonagile, agile=list(cs.AGILE_ITEMS)),
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(inputs["records"].items())],
        supplement_records=[dict(task_id=tid, result_sha=r["result_sha"])
                            for tid, r in sorted(inputs["supplement"].items())],
        table=table, item_sources=inputs["provenance"], rule45=rule, menu_v2=menu_v2,
        runner_comparison=comparison, rows=rows,
        **({"candidate_filter": cfilter} if cfilter else {}))  # 표준 값 전용 계획만(옛 요약 바이트 그대로)
    # CSV·MD 내용을 먼저 다 만든 뒤에 쓴다 — 만들다 실패하면 아무것도 바꾸지 않는다(서로 다른 실행의 세 파일이
    # 섞여 남지 않게. audit45가 세 파일이 서로 같은지 본다). JSON은 atomic_json이 정규화에 실패하면 쓰지 않는다.
    csv_body, md_body = csv_text(rows, len(cs.FREE_SLOTS)), markdown45(value)
    out = Path(summary_dir or Path(output) / SUMMARY_DIR)
    cs.atomic_json(out / "summary.json", value)
    atomic_text(out / "items.csv", csv_body)
    atomic_text(out / "summary.md", md_body)
    return value


# ======================================================================
# audit — 원자료 → summary45 표, 표 → 결정 45 결과를 다른 코드로 다시 계산(시뮬레이터 import 없음)
# ======================================================================
def _close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _in_condition_order(value, cond_names):
    """JSON(sort_keys)으로 읽은 값의 조건 키 dict를 계획 설계의 조건 순서(= summarize가 만든 순서)로 되돌린다.

    정규 JSON은 키를 사전순으로 쓰므로 `160B-…`·`16000B-vo12_…`의 순서가 설계와 다르다. 그 순서로 다시 계산하면
    통과 조건 목록의 순서와 손해율 합의 덧셈 순서가 summarize와 달라진다(2026-11-04 깨뜨리기 검증에서 발견).
    """
    order = {c: n for n, c in enumerate(cond_names)}

    def walk(x):
        if isinstance(x, dict):
            if x and all(k in order for k in x):
                return {k: walk(x[k]) for k in sorted(x, key=order.__getitem__)}
            return {k: walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(value)


_AUDIT_DS = re.compile(r"_ds(?:(-?\d+)to)?(\d+)_")


def _audit_standard(label) -> bool:
    m = _AUDIT_DS.search(label)
    return m is not None and int(m.group(1) or 0) == 0 and int(m.group(2)) <= 2


def _audit_recompute(table, has_be, base_items, cand, pool, slots, thr, keep, t95, note) -> dict:
    """결정 45 ②를 summarize와 다른 코드로 다시 계산한다(평균은 같은 정확 산술 `statistics.mean`).

    BE 보호의 분모는 기준 5개만으로 처음에 한 번 정한 최선 항목(결정 46)이고, 이득의 분모는 단계마다 지금 메뉴 최선이다.
    단계마다 남은 후보 전부의 조건별 (이득 기준, BE 기준, 이득 %, BE 바이트 비)를 `cells`에 남겨 요약과 맞댄다.
    """
    conds = list(table)

    def m(c, i):
        return mean(table[c][i]["primary"])

    def mb(c, i):
        xs = table[c][i]["be_bytes"]
        return None if xs is None else mean(xs)

    def argmin_in_order(c, items):
        return items[sorted(range(len(items)), key=lambda n: (m(c, items[n]), n))[0]]

    kb = {c: min(m(c, i) for i in pool) for c in conds}
    be_ref = {c: argmin_in_order(c, list(base_items)) if has_be[c] else None for c in conds}
    menu, left, seq, log = list(base_items), list(cand), [], []
    stop = None
    while True:
        if len(seq) == len(slots):
            stop = STOP_SLOTS_FULL
            break
        if not left:
            stop = STOP_NO_CANDIDATE
            break
        ref = {c: argmin_in_order(c, menu) for c in conds}
        regret_now = sum((m(c, ref[c]) - kb[c]) / kb[c] for c in conds)
        ok, cells = {}, {}
        for i in left:
            good, cells[i] = [], {}
            for c in conds:
                r = m(c, ref[c])
                gain = (r - m(c, i)) / r * 100
                rb = None if be_ref[c] is None else mb(c, be_ref[c])
                ib = mb(c, i) if has_be[c] else None
                cells[i][c] = (ref[c], be_ref[c], gain, ib / rb if rb and ib is not None else None)
                if gain < thr:
                    continue
                if has_be[c]:
                    if rb is None or ib is None:
                        note("be_guard", f"{c} {i}: BE 기준 {be_ref[c]} 또는 후보의 BE 바이트 없음")
                        continue
                    if ib < keep * rb:
                        continue
                good.append(c)
            if good:
                ok[i] = good
        if not ok:
            log.append(dict(passing=[], chosen=None, group=[], ranked=[], reductions={}, cells=cells))
            stop = STOP_NONE_PASS
            break
        red = {i: regret_now - sum((min(m(c, ref[c]), m(c, i)) - kb[c]) / kb[c] for c in conds) for i in ok}
        ranked = sorted(ok, key=lambda i: (-red[i], not _audit_standard(i), i))
        top = ranked[0]
        group = [top]
        for j in ranked[1:]:
            drive = [c for c in conds if m(c, top) < m(c, ref[c]) or m(c, j) < m(c, ref[c])]
            inside = []
            for c in drive:
                d = [a - b for a, b in zip(table[c][top]["primary"], table[c][j]["primary"])]
                half = t95 * stdev(d) / math.sqrt(len(d))
                inside.append(mean(d) - half <= 0 <= mean(d) + half)
            if drive and all(inside):
                group.append(j)
        pick = top
        if not _audit_standard(top):
            std_group = [i for i in group if _audit_standard(i)]
            if std_group:
                pick = std_group[0]
        log.append(dict(passing=list(ok), chosen=pick, group=group, ranked=ranked, reductions=red,
                        passing_conditions=ok, cells=cells))
        seq.append(pick)
        menu.append(pick)
        left.remove(pick)
    return dict(known_best=kb, be_reference=be_ref, added=seq, steps=log, stop=stop, slots=dict(zip(slots, seq)))


def audit45(plan_path, output, ef_summary, s3_dir, summary_path=None, report=None) -> tuple[int, dict]:
    """summary45를 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("cwds_screen_menu45 audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    plan = json.loads(Path(plan_path).read_bytes())
    psha = hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode() + b"\n").hexdigest()
    summary_file = Path(summary_path or Path(output) / SUMMARY_DIR / "summary.json")
    # 조건 키 dict를 계획 설계 순서로 되돌린다 — 정규 JSON의 사전순으로 다시 계산하면 올바른 요약도 FAIL이 난다.
    try:
        summary = _in_condition_order(json.loads(summary_file.read_bytes()), plan["design"]["conditions"])
    except (FileNotFoundError, ValueError) as exc:  # 없거나 깨진 요약 — 예전 audit.json(PASS)이 남지 않게 FAIL을 쓴다
        summary = {}
        note("summary", f"summary.json을 읽을 수 없다: {exc!r}")
    if summary.get("plan_sha") != psha:
        note("summary", "요약의 계획 SHA가 다르다")
    if summary.get("decisions") != DECISIONS45:
        note("summary", f"결정 목록이 {DECISIONS45}가 아니다: {summary.get('decisions')}")
    if summary.get("provenance", {}).get("runner_sha_in_plan") != plan["source_sha"].get(RUNNER_PATH):
        note("provenance", "요약이 적은 계획 고정 러너 SHA가 계획과 다르다")
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    design = plan["design"]
    if summary.get("candidate_filter") != design.get("candidate_filter"):
        note("candidate_filter", "요약의 후보 거름(결정 129 표준 값 전용)이 계획과 다르다")
    cond_names = design["conditions"]
    base_items = list(design["baseline_items"].values())
    cand = list(design["eligible_items"])
    agile = list(design["agile_items"])
    recomputed = None
    try:
        # 1) 원자료: 완료 기록(SHA·계획·task) → 값
        raw, disk, disk_supp, fresh160 = {}, {}, {}, {}
        for tid in list(plan["subsets"]["default"]) + list(plan["subsets"]["be-bytes-160"]):
            t = tasks[tid]
            path = Path(output) / "tasks" / f"{tid}.json"
            if not path.exists():
                if t["kind"] != "supplement":
                    note("missing", tid)
                continue
            rec = json.loads(path.read_bytes())
            body = json.dumps(rec["result"], ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                              allow_nan=False).encode() + b"\n"
            if hashlib.sha256(body).hexdigest() != rec["result_sha"] or rec["plan_sha"] != psha or rec["task"] != t:
                note("record", f"{tid}: SHA·계획·task 불일치")
            res = rec["result"]
            if t["kind"] == "supplement":
                disk_supp[tid] = rec["result_sha"]
                fresh160[(t["condition"], t["item"], t["seed"])] = res
                continue
            disk[tid] = rec["result_sha"]
            if t["kind"] == "production":
                raw[(t["condition"], t["item"], t["seed"])] = (res["primary"]["value_us"],
                                                              res["be"]["model_success_bytes"])
        if {r["task_id"]: r["result_sha"] for r in summary["records"]} != disk:
            note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
        if {r["task_id"]: r["result_sha"] for r in summary["supplement_records"]} != disk_supp:
            note("summary", "요약이 가리키는 보충 기록이 지금 보충 기록과 다르다")
        # 2) 재사용 예전 기록: 16000 B M3(E·F 요약), 160 B M3·M7(S3 선택 기록 + 보충 바이트)
        m3, m7 = design["baseline_items"]["M3"], design["baseline_items"]["M7"]
        ef = json.loads(Path(ef_summary).read_bytes())
        for rec in ef["records"]:
            task = rec["task"]
            if task.get("legacy") or task.get("be_mode") != "random" or task["candidate"] != m3:
                continue
            res = rec["result"]
            raw[(f"16000B-{task['composition']}-{task['arrival']}", m3, task["seed"])] = (
                res["measurement"]["worst_sta_fragment_p95_us"],
                sum(res["event_summary"]["be"][role]["model_success_bytes"] for role in ("sta", "ap")))
        for comp, (vo, be) in cs.COMPOSITIONS.items():
            for name, label in (("M3", m3), ("M7", m7)):
                for seed in design["seeds"]:
                    row = json.loads((Path(s3_dir) / f"{comp}__{name}__{seed}.json").read_bytes())
                    p = row["phase_kpi"][f"p1-vo{vo}-be{be}"]["worst_vo_p95_us"]
                    key = (f"160B-{comp}-native", label, seed)
                    fresh = fresh160.get(key)
                    if fresh is not None and (fresh["fingerprint"] != row["fingerprint"]
                                              or fresh["primary"]["value_us"] != p):
                        note("supplement", f"{key}: 보충 기록이 재사용 S3 기록과 다름")
                    raw[key] = (p, None if fresh is None else fresh["be"]["model_success_bytes"])
        # 3) summary45 표 = 원자료
        table = summary["table"]
        if list(table) != list(cond_names):
            note("table", f"표의 조건이 계획 설계와 다르다: {list(table)}")
        for c in cond_names:
            for item in base_items + cand + agile:
                entry = table.get(c, {}).get(item)
                if entry is None:
                    note("table", f"{c} {item}: 표에 없음")
                    continue
                vals = [raw[(c, item, s)] for s in design["seeds"]]
                if entry["primary"] != [v[0] for v in vals]:
                    note("table", f"{c} {item}: 주 지표 seed 값이 원자료와 다르다")
                want = None if any(v[1] is None for v in vals) else [v[1] for v in vals]
                if entry["be_bytes"] != want:
                    note("table", f"{c} {item}: BE 성공 바이트 seed 값이 원자료와 다르다")
        # 4) 표 → 결정 45 결과(다른 코드)
        has_be = {c: cs.COMPOSITIONS[c.split("-")[1]][1] > 0 for c in cond_names}
        if summary["has_be"] != has_be:
            note("has_be", f"요약 {summary['has_be']}")
        items = summary["items"]
        if (items["baseline"], items["eligible"], items["nonagile"]) != (base_items, cand, base_items + cand):
            note("items", "기준·후보·알려진 최선 모집단 목록이 계획 설계와 다르다")
        rd = summary["rule_design"]
        recomputed = _audit_recompute(table, has_be, base_items, cand, base_items + cand, design["free_slots"],
                                      design["gain_threshold_pct"], design["be_keep_ratio"], design["t95_df2"], note)
        if (rd["gain_threshold_pct"], rd["be_keep_ratio"], rd["free_slots"], rd["t95_df2"]) != (
                design["gain_threshold_pct"], design["be_keep_ratio"], design["free_slots"], design["t95_df2"]):
            note("rule_design", "요약의 문턱·비율·빈자리·t 값이 계획 설계와 다르다")
        rule = summary["rule45"]
        for c in cond_names:
            if not _close(rule["known_best"][c], recomputed["known_best"][c]):
                note("known_best", c)
        if rule["initial_passing"] != (recomputed["steps"][0]["passing"] if recomputed["steps"] else []):
            note("initial_passing", f"요약 {rule['initial_passing']}")
        if len(rule["steps"]) != len(recomputed["steps"]):
            note("steps", f"단계 수: 요약 {len(rule['steps'])} 대 감사 {len(recomputed['steps'])}")
        for k, (mine, theirs) in enumerate(zip(recomputed["steps"], rule["steps"]), start=1):
            # 후보 전부의 조건별 기준 두 개(이득 = 지금 메뉴 최선, BE = 처음 기준 최선 — 결정 46)·이득·BE 바이트 비
            if set(theirs["candidates"]) != set(mine["cells"]):
                note("step", f"{k}단계 후보 집합: 요약 {sorted(theirs['candidates'])} 대 감사 {sorted(mine['cells'])}")
            for i, per in mine["cells"].items():
                for c, (gref, bref, gain, ratio) in per.items():
                    got = theirs["candidates"].get(i, {}).get("conditions", {}).get(c, {})
                    if got.get("reference_item") != gref:
                        note("step", f"{k}단계 {i} {c}: 이득 기준 항목 요약 {got.get('reference_item')} 대 감사 {gref}")
                    if got.get("be_reference_item") != bref:
                        note("step", f"{k}단계 {i} {c}: BE 기준 항목 요약 {got.get('be_reference_item')} 대 감사 {bref}")
                    if not _close(got.get("gain_pct"), gain):
                        note("step", f"{k}단계 {i} {c}: 이득 % 요약 {got.get('gain_pct')} 대 감사 {gain}")
                    if not _close(got.get("be_bytes_ratio"), ratio):
                        note("step", f"{k}단계 {i} {c}: BE 바이트 비 요약 {got.get('be_bytes_ratio')} 대 감사 {ratio}")
            if theirs["passing"] != mine["passing"]:
                note("step", f"{k}단계 통과: 요약 {theirs['passing']} 대 감사 {mine['passing']}")
                continue
            for i in mine["passing"]:
                if theirs["candidates"][i]["passing_conditions"] != mine["passing_conditions"][i]:
                    note("step", f"{k}단계 {i} 통과 조건")
                if not _close(theirs["candidates"][i]["reduction"], mine["reductions"][i]):
                    note("step", f"{k}단계 {i} 손해율 감소")
            if [r["item"] for r in theirs["ranked"]] != mine["ranked"]:
                note("step", f"{k}단계 순위")
            if theirs["chosen"] != mine["chosen"]:
                note("step", f"{k}단계 선택: 요약 {theirs['chosen']} 대 감사 {mine['chosen']}")
            if (theirs["tie"] or {}).get("group", []) != mine["group"]:
                note("step", f"{k}단계 동률 묶음: 요약 {(theirs['tie'] or {}).get('group')} 대 감사 {mine['group']}")
        if rule["added"] != recomputed["added"]:
            note("added", f"요약 {rule['added']} 대 감사 {recomputed['added']}")
        if rule["slot_assignment"] != recomputed["slots"] or rule["stop_reason"] != recomputed["stop"]:
            note("slots", "빈자리 배정 또는 멈춘 이유 불일치")
        menu_slots = {k: v for k, v in summary["menu_v2"].items() if k in design["free_slots"] and v}
        if menu_slots != recomputed["slots"]:
            note("menu_v2", "메뉴 v2의 빈자리 배정 불일치")
        # 5) 러너 규칙(결정 41 ②)과의 비교 기록 — 러너 evaluate_rule을 같은 표로 다시 불러 맞댄다
        runner = cs.evaluate_rule(table, has_be, base_items, cand, base_items + cand)
        rc = summary["runner_comparison"]
        if rc["added"] != runner["added"] or rc["slot_assignment"] != runner["slot_assignment"]:
            note("runner_comparison", "요약의 러너 결과가 러너 evaluate_rule 재계산과 다르다")
        if rc["first_divergent_step"] != first_divergent_step(recomputed["added"], runner["added"]):
            note("runner_comparison", "갈린 단계 불일치")
        if not rc["initial_verdicts_equal"] or rule["initial_verdicts"] != json.loads(
                json.dumps(runner["verdicts"])):
            note("runner_comparison", "1단계 판정이 러너 판정과 같지 않다")
        # 6) 기준 최선·최종 메뉴 최선(summary.md 조건 표) = 재계산
        final_menu = base_items + recomputed["added"]
        for c in cond_names:
            for key, menu_items in (("baseline", base_items), ("final_menu_best", final_menu)):
                want = min(menu_items, key=lambda i: (mean(table[c][i]["primary"]), menu_items.index(i)))
                if rule[key][c]["item"] != want or not _close(rule[key][c]["mean"], mean(table[c][want]["primary"])):
                    note(key, f"{c}: 요약 {rule[key][c]['item']} 대 감사 {want}")
        # 7) 행(rows)의 결과 열 = 재계산, items.csv·summary.md = summary.json에서 다시 만든 것(바이트 그대로)
        slot_of = {v: k for k, v in recomputed["slots"].items()}
        step_of = {item: n for n, item in enumerate(recomputed["added"], start=1)}
        rows = summary["rows"]
        excluded = [e["item"] for e in design.get("candidate_filter", {}).get("excluded", [])]  # 결정 129 표준 값 전용
        if sorted((r["condition"], r["item"]) for r in rows) != sorted(
                (c, i) for c in cond_names for i in base_items + cand + excluded + agile):
            note("rows", "행이 조건 × 항목 전부를 한 번씩 덮지 않는다")
        for r in rows:
            item = r["item"]
            if (r["slot45"], r["added_step"], r["in_final_menu45"]) != (
                    slot_of.get(item), step_of.get(item), item in final_menu) or not _close(
                    r["primary"]["mean"], mean(table[r["condition"]][item]["primary"])):
                note("rows", f"{r['condition']} {item}: 평균·빈자리·들어간 단계·최종 메뉴 열이 재계산과 다르다")
            # 단계별 열(items.csv의 step{k}_…) = 재계산 — 후보가 아니었던 단계는 None
            if len(r["steps"]) != len(recomputed["steps"]):
                note("rows", f"{r['condition']} {item}: 단계 열 수가 재계산과 다르다")
            for k, (mine, got) in enumerate(zip(recomputed["steps"], r["steps"]), start=1):
                cell = mine["cells"].get(item, {}).get(r["condition"])
                if cell is None or got is None:
                    if (cell is None) != (got is None):
                        note("rows", f"{r['condition']} {item}: {k}단계 후보 여부가 재계산과 다르다")
                    continue
                gref, bref, gain, ratio = cell
                passes = r["condition"] in mine.get("passing_conditions", {}).get(item, [])
                if (got["reference_item"], got["be_reference_item"], got["passes"]) != (gref, bref, passes) or not (
                        _close(got["gain_pct"], gain) and _close(got["be_bytes_ratio"], ratio)):
                    note("rows", f"{r['condition']} {item}: {k}단계 기준 항목·이득·BE 바이트 비·통과 열이 재계산과 다르다")
        if (summary_file.parent / "items.csv").read_bytes() != csv_text(rows, len(design["free_slots"])).encode("utf-8"):
            note("items_csv", "items.csv가 summary.json의 행에서 다시 만든 것과 다르다")
        if (summary_file.parent / "summary.md").read_bytes() != markdown45(summary).encode("utf-8"):
            note("summary_md", "summary.md가 summary.json에서 다시 만든 것과 다르다")
    except (KeyError, TypeError, ValueError, FileNotFoundError) as exc:
        note("exception", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT45, experiment=EXPERIMENT45, plan_sha=psha, status=status,
                 audited_utc=cs.utc_now(), interpreter=cs.interpreter(), findings=findings,
                 summary_path=str(summary_file.resolve()),
                 summary_sha256=cs.file_sha(summary_file) if summary_file.is_file() else None,
                 runner_sha_now=cs.file_sha(REPO / RUNNER_PATH), module_sha_now=cs.file_sha(Path(__file__).resolve()),
                 recomputed=None if recomputed is None else dict(added=recomputed["added"],
                                                                 slot_assignment=recomputed["slots"],
                                                                 stop_reason=recomputed["stop"]))
    cs.atomic_json(report or Path(output) / SUMMARY_DIR / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 45 CWds 선별 메뉴 v2 집계(러너와 같은 입력)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--ef-summary", required=True, type=Path, help="실험 E·F summary.json (읽기만)")
        s.add_argument("--s3-selection", required=True, type=Path, help="S3 160 B selection 디렉터리 (읽기만)")
        if name == "summarize":
            s.add_argument("--compat", type=Path, help="기본: <output>/compat.json")
            s.add_argument("--summary-dir", type=Path, help=f"기본: <output>/{SUMMARY_DIR}")
        else:
            s.add_argument("--summary", type=Path, help=f"기본: <output>/{SUMMARY_DIR}/summary.json")
            s.add_argument("--report", type=Path, help=f"기본: <output>/{SUMMARY_DIR}/audit.json")
    args = parser.parse_args(argv)
    if args.command == "summarize":
        value = summarize45(args.plan, args.output, args.ef_summary, args.s3_selection, args.compat,
                            args.summary_dir)
        rc = value["runner_comparison"]
        print(json.dumps(dict(added=value["rule45"]["added"], slots=value["rule45"]["slot_assignment"],
                              stop=value["rule45"]["stop_reason"], runner_added=rc["added"],
                              first_divergent_step=rc["first_divergent_step"]), ensure_ascii=False))
        return 0
    code, value = audit45(args.plan, args.output, args.ef_summary, args.s3_selection, args.summary, args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
