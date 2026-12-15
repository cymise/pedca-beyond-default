"""결정 74 — 메뉴 v2 S3 상한의 BE 보호 판(BE-guarded variant) 동반 모듈.

무엇을 하나
-----------
`s3_menu_v2.py`(결정 53·55·60·66)는 P1\\*·P2를 지연만으로 고른다 — 결과 전에 고정한 **원래 판**이고 그대로 보고한다. 이 모듈은
**같은 선택 단계 기록**(seed 1–3)에서 **BE 보호 판** P1\\*·P2를 하나 더 고르고, 일정이 원래 판과 달라진 (크기·시나리오·정책)만
평가 seed 19–23에서 새로 돌려 두 판을 나란히 보고한다. 일정이 같은 칸은 원래 평가 기록을 그대로 쓴다(최대 2정책 × 2시나리오 ×
2크기 × 5 seed = 40회). 러너 `s3_menu_v2.py`는 본실행 기계에서 실행 중이라 고치지 않는다 — 가져다 부르기만 하고, 계획이 그 SHA와
S3 계획 SHA를 함께 고정한다.

BE 보호 규칙(결정 74)
--------------------
- 조성 최선을 고를 때 **BE가 있는 조성**(vo4_be12·vo12_be12)에서는, BE AIFSN 5 항목 X+BE5 가운데 그 조성·크기의 정적 기준 실행
  (선택 seed 1–3)에서 **BE 성공 바이트 seed 평균이 같은 P-EDCA 조합의 BE AIFSN 3 항목 X의 0.9배 미만**인 것을 후보에서 뺀다.
  0.9 = 결정 44(`cwds_screen.BE_KEEP_RATIO`). BE 성공 바이트 = 정적 기록의 `be.model_success_bytes`(STA·AP, [1 s, 18 s)).
  비교는 정확한 유리수(`Fraction`)로 한다 — 정확히 0.9배는 남는다(선별의 `비 ≥ 0.9`와 같은 경계, 부동소수 반올림 없이).
- **BE 없는 조성**(vo12_be0)은 해당 없음 — 결정 66 이어받기 그대로.
- **P1\\***(시나리오 전체 고정 항목): 그 시나리오 구간들의 BE 있는 조성 **어느 하나에서라도** 빠지는 X+BE5는 후보에서 뺀다
  (조성 규칙을 고정 항목에 적용한 해석 — DECISIONS 74 행에 기록, 정정 가능).
- 나머지는 `s3_menu_v2`의 선택과 같다: 동률 = 항목 순서(BE AIFSN 3 먼저), 결정 66 BE 짝 이어받기(BE 보호로 빠진 항목은 짝으로
  치지 않는다), P1\\* 점수 = seed마다 max 구간(구간 p95 / 정적 기준 − 1)의 평균. 정적 기준(분모)은 `s3_menu_v2`와 같은 정의
  — 그 판의 조성 최선의 정적 평균 — 이라 BE 보호 판에서는 보호 판 조성 최선의 평균이다. 원래 판 분모로 낸 P1\\*는 참고로만 싣는다.
- 빠진 항목이 없으면(예: 7항목 집합) 두 판의 일정이 같고 새 실행은 없다.

실행(결정 42 방식 — `s3_menu_v2`의 실행기를 그대로)
-------------------------------------------------
- `plan`(CPython): S3 관문 compat PASS + 고정 평가 계획(`eval_plan.json` — 선택 단계 전부가 끝나야 생긴다) + 선택 기록 전부(검증
  통과)가 있어야 만든다. 선택 입력(정적 p95·BE 성공 바이트·전환 구간 p95, seed 값)을 기록에서 뽑아 계획에 싣고, 그 입력에서 다시
  낸 원래 판 선택이 S3 평가 계획의 선택과 같아야 한다. 계획에는 BE 보호 표·두 판의 선택·일정 차이·작업 목록이 실린다(입력에서
  다시 계산해 맞댄다). 소스(시뮬레이터 + `s3_menu_v2`가 고정한 실험 파일 + 이 모듈)가 HEAD에 커밋돼 있어야 한다.
- `run`(PyPy 가능): `s3_menu_v2.run_tasks`·`execute_task`의 **코드 객체를 그대로** 쓰고 계획·검증·측정 이름만 이 모듈 것으로
  묶는다 — 재개, 실패 기록(`failures/`), `STOP`, `status.json`, 잠금, RL 부가 파일, 관문 강제가 갈라질 수 없다. 측정은
  `s3_menu_v2.measure`(같은 시나리오 빌드, 일정 적용 — BE AIFSN 5가 섞인 P2는 경계마다 BSS·AP에 BE AIFSN 명시 — 측정, 실효
  파라미터 확인) 그대로다.
- **관문 `gate`**: 새 실행 전에 원래 평가 작업 하나(일정이 바뀌지 않은 것, seed 19)를 이 모듈의 경로로 다시 돌려(`run --subset
  gate`) 원래 기록과 결과·RL 부가 파일이 정확히 같아야 한다(`compat`, 합 유래 실수만 상대 1e-12). **`run`은 그 PASS 보고 없이
  `guarded` 작업을 배정하지 않는다.** 고르는 순서: 크기 16000 → 160, S3a → S3b, P2 → P1\\*의 첫 '바뀌지 않은' 칸(없으면 P0).
- CPython 교차 확인 1–2(`cpython-crosscheck`): 새 P2 seed 21·새 P1\\* seed 23 중 있는 것(새 실행이 없으면 관문 작업).
- `summarize`(CPython): 두 판을 크기·시나리오마다 나란히 — 일정, 구간별 p95와 P1\\* − P2 짝 차이 CI, 결정 28 관문, BE 성공 바이트와
  P0 대비 10 % 표시(결정 47), 16000 B 묶음 완료 p95(결정 73 필수 보조), 보호 때문에 일정이 바뀐 구간과 까닭, 그리고 결정 69 읽기를
  **판마다 따로**(어느 판을 쓸지는 저자가 정한다 — 이 모듈은 고르지 않는다). 평가 표는 `s3_menu_v2.evaluation_tables`(S3 요약과
  같은 코드)로 내고, 원래 판은 S3 요약의 평가 표와 같아야 한다.
- `audit`(CPython): 시뮬레이터·선택·요약 계산 코드를 쓰지 않고 기록 JSON과 RL 부가 파일에서 BE 보호 표(정수 교차곱)·두 판의
  선택·일정 차이·작업 목록·구간 p95·관문·BE 표시·묶음 완료 집계·결정 29/53/69 읽기를 다시 계산해 계획·요약·CSV·MD와 맞댄다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`s3_menu_v2`(둘 다 표준 라이브러리만)만 import한다.
"""
from __future__ import annotations

import argparse
import csv
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path
from statistics import mean
import subprocess
import sys
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import s3_menu_v2 as m  # noqa: E402  (S3 상한 러너 — 읽기·호출만, 실행 중이라 고치지 않는다)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

FORMAT = m.FORMAT
EXPERIMENT = "s3_menu_v2_beguard"
#: 이 모듈이 구현하는 저자 결정. 74 = S3 상한의 BE 보호 판. 맥락: 28·29(관문·보고 이름), 44(BE 성공 바이트·0.9),
#: 47(BE 10 % 표시), 53·55·60·66(원래 판), 69(RL 갈림길), 73(16000 B 묶음 완료 보조).
DECISIONS = ["74"]
CONTEXT_DECISIONS = ["28", "29", "42", "44", "47", "53", "55", "60", "66", "69", "73"]
#: 결정 74의 0.9 = 결정 44(`cwds_screen.BE_KEEP_RATIO`, 시험이 같은 값임을 고정). 정확한 유리수로 비교한다.
BE_GUARD_RATIO = Fraction(9, 10)
GUARDED_POLICIES = ("P1star", "P2")
#: 보고에 싣는 정책(관문·BE 표시의 기준 P0 포함). AGILE은 두 판에서 같은 기록이라 원래 S3 요약을 본다.
REPORT_POLICIES = ("P0", "P1star", "P2")
VARIANTS = ("original", "beguard")
VARIANT_NAMES = {"original": "원래 판(지연만)", "beguard": "BE 보호 판(결정 74)"}
REPLAY_SEED = 19
CROSSCHECK_SEEDS = {"P2": 21, "P1star": 23}
SOURCE_FILE = "experiments/s3_menu_v2_beguard.py"
TASK_PREFIX = "bg-"
SUMMARY_DIR = "summary"
CAUSE_EXCLUDED = "guard_excluded_original_item"
CAUSE_INHERITED = "decision66_inheritance"
CAUSE_REFERENCE = "static_reference_change"
CAUSE_OTHER = "other"
CAUSE_TEXT = {CAUSE_EXCLUDED: "원래 항목이 BE 보호로 빠짐", CAUSE_INHERITED: "앞 구간이 바뀌어 결정 66 이어받기가 따라 바뀜",
              CAUSE_REFERENCE: "정적 기준(P1* 점수 분모)이 보호 판 조성 최선으로 바뀜", CAUSE_OTHER: "기타"}


def _jl(value):
    """정규 JSON으로 왕복한 값(계획·기록 파일에서 읽은 값과 같은 모양)."""
    return json.loads(cs.canonical(value))


def be_active(composition) -> bool:
    return m.COMPOSITIONS[composition][1] > 0


# ======================================================================
# 선택 입력 — S3 선택 기록에서
# ======================================================================
def selection_inputs(s3plan, records) -> dict:
    """S3 선택 기록 → 크기별 {static_p95_us, be_success_bytes, transition_phase_p95_us}(seed 1–3 값).

    정적 p95·전환 구간 p95는 `s3_menu_v2.selection_inputs` 그대로, BE 성공 바이트는 정적 기록의 `be.model_success_bytes`
    (결정 44 — STA·AP, [1 s, 18 s))."""
    static, transition = m.selection_inputs(s3plan, records)
    items = m.plan_items(s3plan)
    by = {}
    for record in records.values():
        t = record["task"]
        if t["stage"] == "selection" and t["kind"] == "static":
            by[(t["payload"], t["composition"], t["item"], t["seed"])] = record["result"]["be"]["model_success_bytes"]
    out = {}
    for p in m.PAYLOADS:
        be = {c: {i: [by[(p, c, i, s)] for s in m.SELECTION_SEEDS] for i in items} for c in m.COMPOSITIONS}
        out[str(p)] = dict(static_p95_us=static[str(p)], be_success_bytes=be, transition_phase_p95_us=transition[str(p)])
    return out


# ======================================================================
# BE 보호 표(결정 74) — 순수 함수
# ======================================================================
def _exact_mean(values) -> Fraction:
    values = list(values)
    if not values or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in values):
        raise ValueError(f"BE 성공 바이트가 음이 아닌 수의 목록이 아니다: {values!r}")
    return sum((Fraction(v) for v in values), Fraction(0)) / len(values)


def be_guard(items, be_bytes) -> dict:
    """조성마다 BE 보호로 빼는 BE AIFSN 5 항목. be_bytes[comp][item] = seed 1–3 BE 성공 바이트.

    BE 있는 조성: X+BE5의 seed 평균 < 0.9 × X(같은 조합, BE AIFSN 3)의 seed 평균이면 뺀다(정확한 유리수). BE 없는 조성: 해당 없음.
    반환 {comp: dict(be_active, rows=[X+BE5마다 한 줄], excluded=[뺀 항목, 항목 순서])}."""
    items = list(items)
    out = {}
    for c in m.COMPOSITIONS:
        rows = []
        if be_active(c):
            for item in items:
                if not m.is_be5(item):
                    continue
                base = m.item_label(m.item_parts(item)[0], m.DEFAULT_EDCA_AIFSN["BE"])
                if base not in items:
                    raise ValueError(f"BE 짝(BE AIFSN 3)이 항목 집합에 없다: {item}")
                b5, b3 = list(be_bytes[c][item]), list(be_bytes[c][base])
                if len(b5) != len(m.SELECTION_SEEDS) or len(b3) != len(m.SELECTION_SEEDS):
                    raise ValueError(f"{c} {item}: 선택 seed 값이 {len(m.SELECTION_SEEDS)}개가 아니다")
                m5, m3 = _exact_mean(b5), _exact_mean(b3)
                rows.append(dict(item=item, base=base, be5_bytes=b5, be3_bytes=b3, be5_mean_bytes=mean(b5),
                                 be3_mean_bytes=mean(b3), ratio=None if m3 == 0 else float(m5 / m3),
                                 excluded=m5 < BE_GUARD_RATIO * m3))
        out[c] = dict(be_active=be_active(c), rows=rows, excluded=[r["item"] for r in rows if r["excluded"]])
    return out


def p1star_excluded(guard, scenario) -> list[str]:
    """P1\\*(전체 고정): 시나리오 구간들의 BE 있는 조성 어느 하나에서라도 빠지는 BE AIFSN 5 항목(항목 순서 = 첫 등장 순서)."""
    out = []
    for c in m.PHASE_COMPOSITIONS[scenario]:
        for item in guard[c]["excluded"]:
            if item not in out:
                out.append(item)
    return out


# ======================================================================
# BE 보호 판 선택 — `s3_menu_v2.select_payload`와 같은 식, 후보만 줄인다
# ======================================================================
def p2_phase_schedule_guarded(items, static_mean, p2_by_composition, scenario, allowed) -> dict:
    """`s3_menu_v2.p2_phase_schedule`(결정 66)와 같은 규칙. 다른 점 하나: BE 짝 동률은 두 항목이 모두 그 조성의 후보(`allowed`)일
    때만 친다(BE 보호로 빠진 항목을 이어받지 않게). 빠진 항목이 없으면 원래 함수와 같다(시험이 고정)."""
    schedule, tied, inherited = [], [], []
    for k, comp in enumerate(m.PHASE_COMPOSITIONS[scenario]):
        best = p2_by_composition[comp]
        combo, _ = m.item_parts(best)
        pair = [m.item_label(combo, be) for be in (m.DEFAULT_EDCA_AIFSN["BE"], m.BE_AIFSN_HANDLE)]
        tie = all(x in items and x in allowed[comp] for x in pair) and \
            static_mean[comp][pair[0]] == static_mean[comp][pair[1]]
        pick = m.item_label(combo, m.item_parts(schedule[-1])[1]) if tie and k > 0 else best
        schedule.append(pick)
        tied.append(tie)
        inherited.append(tie and k > 0)
    return dict(schedule=schedule, be_pair_tied=tied, be_aifsn_inherited=inherited)


def select_payload_guarded(items, static, transition, guard) -> dict:
    """한 크기의 BE 보호 판 선택. static·transition은 `s3_menu_v2.select_payload`와 같은 입력, guard = `be_guard`.

    조성 최선 = 그 조성 후보(BE 보호로 뺀 항목 제외) 중 정적 seed 평균 최소(동률 = 항목 순서), 정적 기준 = 그 평균,
    P2 일정 = `p2_phase_schedule_guarded`, P1\\* = 후보(`p1star_excluded` 제외) 중 점수 최소 — 점수 식·연산 순서는 원래 함수와 같다."""
    items = list(items)
    means = {c: {i: mean(static[c][i]) for i in items} for c in m.COMPOSITIONS}
    allowed = {c: [i for i in items if i not in guard[c]["excluded"]] for c in m.COMPOSITIONS}
    p2 = {c: min(allowed[c], key=lambda i: (means[c][i], items.index(i))) for c in m.COMPOSITIONS}
    refs = {c: means[c][p2[c]] for c in m.COMPOSITIONS}
    p2_phases = {s: p2_phase_schedule_guarded(items, means, p2, s, allowed) for s in m.SCENARIOS}

    def score(s, i, ref):
        return mean(max(v / ref[c] - 1 for v, c in zip(seed_phases, m.PHASE_COMPOSITIONS[s]))
                    for seed_phases in transition[s][i])

    scores = {s: {i: score(s, i, refs) for i in items} for s in m.SCENARIOS}
    p1_out = {s: p1star_excluded(guard, s) for s in m.SCENARIOS}
    p1_allowed = {s: [i for i in items if i not in p1_out[s]] for s in m.SCENARIOS}
    p1 = {s: min(p1_allowed[s], key=lambda i: (scores[s][i], items.index(i))) for s in m.SCENARIOS}
    # 참고(해석 확인용 — 분모는 보호 판 조성 최선으로 정함, DECISIONS 74): 원래 판 정적 기준(분모)으로 매긴 점수에서 같은 후보의 최소.
    orig_p2 = {c: min(items, key=lambda i: (means[c][i], items.index(i))) for c in m.COMPOSITIONS}
    orig_refs = {c: means[c][orig_p2[c]] for c in m.COMPOSITIONS}
    alt = {s: min(p1_allowed[s], key=lambda i: (score(s, i, orig_refs), items.index(i))) for s in m.SCENARIOS}
    return dict(static_mean_us=means, excluded_by_composition={c: guard[c]["excluded"] for c in m.COMPOSITIONS},
                p2_by_composition=p2, static_reference_mean_us=refs,
                p2_schedule_by_scenario={s: v["schedule"] for s, v in p2_phases.items()},
                p2_be_pair_tied_by_scenario={s: v["be_pair_tied"] for s, v in p2_phases.items()},
                p2_be_inherited_by_scenario={s: v["be_aifsn_inherited"] for s, v in p2_phases.items()},
                p1star_excluded_by_scenario=p1_out, p1star_scores=scores, p1star_by_scenario=p1,
                p1star_with_original_reference_informational=alt)


def schedules_of(selection_payload) -> dict:
    """{시나리오: {P1star: [항목 × 3], P2: [항목 × 3]}} — `s3_menu_v2.bindings_from_selection`과 같은 일정."""
    return {s: {"P1star": [selection_payload["p1star_by_scenario"][s]] * 3,
                "P2": list(selection_payload["p2_schedule_by_scenario"][s])} for s in m.SCENARIOS}


def schedule_diff(original, guarded, guards) -> list[dict]:
    """(크기, 시나리오, 정책)마다 원래 판·보호 판 일정과 바뀐 구간·까닭. 순서 = 크기(16000, 160) × 시나리오 × (P1*, P2)."""
    rows = []
    for p in m.PAYLOADS:
        key = str(p)
        so, sg = schedules_of(original[key]), schedules_of(guarded[key])
        for s in m.SCENARIOS:
            labels = m.phase_labels(s)
            for pol in GUARDED_POLICIES:
                a, b = so[s][pol], sg[s][pol]
                changed = []
                for k, comp in enumerate(m.PHASE_COMPOSITIONS[s]):
                    if a[k] == b[k]:
                        continue
                    if pol == "P1star":
                        cause = CAUSE_EXCLUDED if a[k] in guarded[key]["p1star_excluded_by_scenario"][s] else CAUSE_REFERENCE
                    elif a[k] in guards[key][comp]["excluded"]:
                        cause = CAUSE_EXCLUDED
                    elif guarded[key]["p2_be_inherited_by_scenario"][s][k]:
                        cause = CAUSE_INHERITED
                    else:
                        cause = CAUSE_OTHER
                    changed.append(dict(phase=labels[k], composition=comp, original_item=a[k], guarded_item=b[k],
                                        cause=cause))
                rows.append(dict(payload=p, scenario=s, policy=pol, original=a, guarded=b, changed=a != b,
                                 changed_phases=changed))
    return rows


def replay_choice(diff) -> dict:
    """관문 재실행 작업: 크기 16000 → 160, S3a → S3b, P2 → P1*의 첫 '바뀌지 않은' 칸(seed 19). 다 바뀌었으면 16000 B S3a P0."""
    index = {(r["payload"], r["scenario"], r["policy"]): r for r in diff}
    for p in m.PAYLOADS:
        for s in m.SCENARIOS:
            for pol in ("P2", "P1star"):
                if not index[(p, s, pol)]["changed"]:
                    return dict(payload=p, scenario=s, policy=pol, seed=REPLAY_SEED)
    return dict(payload=m.PAYLOADS[0], scenario=m.SCENARIOS[0], policy="P0", seed=REPLAY_SEED)


def _new_run_task(s3_task, task_id) -> dict:
    """새 보호 판 실행의 측정 작업 = 원래 평가 작업 + `variant`. task_key는 `s3_menu_v2.enumerate_tasks`와 같은 방식."""
    t = {k: v for k, v in s3_task.items() if k not in ("task_id", "task_key")}
    t["variant"] = "beguard"
    t["task_key"] = cs.sha(cs.canonical(t))
    t["task_id"] = task_id
    return t


def build_tasks(item_set, diff, replay, s3_eval_plan_sha) -> list[dict]:
    """관문 재실행 1 + 일정이 바뀐 (크기·시나리오·정책) × 평가 seed 19–23. 측정 작업(`run_task`)과 일정·고정(`binding`)을 싣는다."""
    s3 = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in m.enumerate_tasks(item_set)
          if t["stage"] == "evaluation"}
    index = {(r["payload"], r["scenario"], r["policy"]): r for r in diff}
    tasks = []

    def add(group, variant, payload, scenario, policy, seed, schedule, original_schedule):
        tid = f"{TASK_PREFIX}{len(tasks):03d}"
        s3_task = s3[(payload, scenario, policy, seed)]
        run_task = dict(s3_task) if variant == "replay" else _new_run_task(s3_task, tid)
        tasks.append(dict(task_id=tid, group=group, stage="beguard", kind="transition", variant=variant,
                          payload=payload, scenario=scenario, policy=policy, seed=seed, name=f"{policy}/{variant}",
                          schedule=schedule, original_task_id=s3_task["task_id"], original_schedule=original_schedule,
                          run_task=run_task, binding=dict(variant=variant, policy=policy, schedule=schedule,
                                                          s3_eval_plan_sha=s3_eval_plan_sha)))

    if replay["policy"] == "P0":
        sched = None
    else:
        sched = index[(replay["payload"], replay["scenario"], replay["policy"])]["original"]
    add("gate", "replay", replay["payload"], replay["scenario"], replay["policy"], replay["seed"], sched, sched)
    for row in diff:
        if row["changed"]:
            for seed in m.EVAL_SEEDS:
                add("guarded", "beguard", row["payload"], row["scenario"], row["policy"], seed, list(row["guarded"]),
                    list(row["original"]))
    return tasks


def subsets(tasks) -> dict:
    """`gate` = 관문 재실행 1, `guarded` = 새 보호 판 실행, `cpython-crosscheck` = 새 P2 seed 21·새 P1* seed 23 중 있는 것
    (없으면 관문 작업). 인자 없는 `run`은 없다."""
    guarded = [t for t in tasks if t["group"] == "guarded"]
    cross = []
    for pol, seed in CROSSCHECK_SEEDS.items():
        match = [t["task_id"] for t in guarded if (t["policy"], t["seed"]) == (pol, seed)]
        cross += match[:1]
    order = {t["task_id"]: i for i, t in enumerate(tasks)}
    return {"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
            "guarded": [t["task_id"] for t in guarded],
            "cpython-crosscheck": sorted(cross, key=order.__getitem__) or [t["task_id"] for t in tasks
                                                                           if t["group"] == "gate"]}


def derive_structure(item_set, original, guarded, guards, s3_eval_plan_sha) -> dict:
    """두 판의 선택에서 일정 차이·관문 재실행·작업 목록·묶음·수(부동소수 계산 없음 — PyPy 실행 경로에서도 다시 낸다)."""
    diff = schedule_diff(original, guarded, guards)
    replay = replay_choice(diff)
    tasks = build_tasks(item_set, diff, replay, s3_eval_plan_sha)
    subs = subsets(tasks)
    changed = [dict(payload=r["payload"], scenario=r["scenario"], policy=r["policy"]) for r in diff if r["changed"]]
    counts = dict(total=len(tasks), gate=len(subs["gate"]), guarded=len(subs["guarded"]),
                  crosscheck=len(subs["cpython-crosscheck"]), changed_cells=len(changed),
                  max_guarded=len(GUARDED_POLICIES) * len(m.SCENARIOS) * len(m.PAYLOADS) * len(m.EVAL_SEEDS))
    return dict(schedule_diff=diff, changed_cells=changed, replay=replay, tasks=tasks, subsets=subs, counts=counts)


def derive(item_set, inputs, s3_eval_plan_sha) -> dict:
    """선택 입력 → BE 보호 표, 원래 판 선택(`s3_menu_v2.select_payload`), 보호 판 선택, 일정 차이·작업 목록."""
    items = list(m.ITEM_SETS[item_set])
    guard, original, guarded = {}, {}, {}
    for p in m.PAYLOADS:
        x = inputs[str(p)]
        guard[str(p)] = be_guard(items, x["be_success_bytes"])
        original[str(p)] = m.select_payload(items, x["static_p95_us"], x["transition_phase_p95_us"])
        guarded[str(p)] = select_payload_guarded(items, x["static_p95_us"], x["transition_phase_p95_us"], guard[str(p)])
    return dict(guard=guard, original_selection=original, guarded_selection=guarded,
                **derive_structure(item_set, original, guarded, guard, s3_eval_plan_sha))


DERIVED_KEYS = ("guard", "original_selection", "guarded_selection", "schedule_diff", "changed_cells", "replay", "tasks",
                "subsets", "counts")


def check_guarded_choices(items, guarded, guard) -> None:
    """실린 보호 판 선택의 내부 일관성(비교만, 부동소수 계산 없음): 조성 최선 = 후보의 실린 정적 평균 최소, 정적 기준 = 그 값,
    P2 일정·표시 = `p2_phase_schedule_guarded`, P1* = 후보의 실린 점수 최소, 뺀 목록 = 보호 표."""
    items = list(items)
    for p in m.PAYLOADS:
        sel, g = guarded[str(p)], guard[str(p)]
        allowed = {c: [i for i in items if i not in g[c]["excluded"]] for c in m.COMPOSITIONS}
        for c in m.COMPOSITIONS:
            ms = sel["static_mean_us"][c]
            if (sel["excluded_by_composition"][c] != g[c]["excluded"]
                    or sel["p2_by_composition"][c] != min(allowed[c], key=lambda i: (ms[i], items.index(i)))
                    or sel["static_reference_mean_us"][c] != ms[sel["p2_by_composition"][c]]):
                raise ValueError(f"계획의 보호 판 조성 최선이 실린 값과 맞지 않다: {p} {c}")
        for s in m.SCENARIOS:
            want = p2_phase_schedule_guarded(items, sel["static_mean_us"], sel["p2_by_composition"], s, allowed)
            if (sel["p2_schedule_by_scenario"][s], sel["p2_be_pair_tied_by_scenario"][s],
                    sel["p2_be_inherited_by_scenario"][s]) != (want["schedule"], want["be_pair_tied"],
                                                               want["be_aifsn_inherited"]):
                raise ValueError(f"계획의 보호 판 P2 일정이 실린 값과 맞지 않다: {p} {s}")
            out = p1star_excluded(g, s)
            sc = sel["p1star_scores"][s]
            cand = [i for i in items if i not in out]
            if sel["p1star_excluded_by_scenario"][s] != out or \
                    sel["p1star_by_scenario"][s] != min(cand, key=lambda i: (sc[i], items.index(i))):
                raise ValueError(f"계획의 보호 판 P1*가 실린 점수와 맞지 않다: {p} {s}")


# ======================================================================
# 계획
# ======================================================================
def design() -> dict:
    """계획에 고정하는 규칙(결과 전 등록 — 결정 74 행). summarize·audit가 이 값과 대조한다."""
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS),
        guard=dict(ratio="9/10", ratio_float=float(BE_GUARD_RATIO), source="decision 44 (cwds_screen.BE_KEEP_RATIO)",
                   metric="static selection record be.model_success_bytes (STA+AP BE success model bytes over "
                          "[warm-up, episode), decision 44), seeds 1-3, per (payload, composition)",
                   rule=("composition with BE STAs: exclude X+BE5 when mean_seeds(bytes X+BE5) < 9/10 * mean_seeds(bytes X) "
                         "(X = same P-EDCA combo, BE AIFSN 3), exact rational comparison (equality kept); BE-free "
                         "composition: not applicable (decision 66 inheritance unchanged)"),
                   p1star=("fixed item: exclude X+BE5 if excluded in ANY BE-carrying composition of the scenario's "
                           "phases (interpretation, reported as pending decision)")),
        selection=("as s3_menu_v2.select_payload with the candidate set reduced: composition best = min over the "
                   "composition's candidates (ties -> item order), static reference = its static mean (the P1* score "
                   "denominator, same definition as the original), P2 = decision 66 with BE pair ties counted only when "
                   "both pair items are candidates, P1* = min score over the scenario's candidates; P1* chosen with "
                   "the original static reference is reported as informational only"),
        evaluation=("cells (payload, scenario, policy in P1*, P2) whose guarded schedule differs from the original: "
                    "run seeds 19-23 with s3_menu_v2.measure (same scenario build, schedule application with explicit "
                    "BE AIFSN on BSS and AP at every boundary when a BE5 item is present, measurement and effective-"
                    "parameter checks); identical schedule: reuse the original evaluation record; P0 and AGILE: reuse"),
        replay=("gate: re-run one original evaluation task with an unchanged schedule (order: payload 16000 -> 160, "
                "S3a -> S3b, P2 -> P1*; else P0), seed 19, through this module; result and RL side file must equal "
                "the original record exactly (sum-derived floats rel 1e-12); run refuses guarded tasks without PASS"),
        crosscheck="CPython re-run of new P2 seed 21 and new P1* seed 23 (those that exist; else the gate task)",
        report=("per payload and scenario, both variants side by side: schedules, per-phase p95 and paired CI of "
                "P1*-P2, decision 28 gate (s3_menu_v2.gate_numbers), BE success bytes and the decision 47 10 % flag "
                "vs P0, 16000 B group-completion p95 (decision 73, required secondary), phases changed by the "
                "guard with cause; decision 69 reading (16000 B: any phase passing the gate -> RL training, none -> "
                "skip RL; 160 B: decision 53) printed per variant without choosing between variants"),
        evaluation_tables="s3_menu_v2.evaluation_tables (the S3 summary code); original variant must equal the S3 summary",
    )


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스 = `s3_menu_v2`가 고정한 것 전부(시뮬레이터·러너·측정 부품) + 이 모듈."""
    out = m.source_hashes(repo)
    out[SOURCE_FILE] = cs.file_sha(repo / SOURCE_FILE)
    return out


def plan_value(git_commit: str, sources: dict, s3plan, s3_eval_plan, selection_records) -> dict:
    """S3 계획·평가 계획·선택 기록 전부 → BE 보호 판 계획. 입력에서 다시 낸 원래 판 선택이 S3 평가 계획과 같아야 한다."""
    if set(selection_records) != set(s3plan["subsets"]["selection"]):
        raise ValueError("S3 선택 기록이 다 있지 않다(선택 단계가 끝난 뒤에 계획을 만든다)")
    shas = {tid: selection_records[tid]["result_sha"] for tid in sorted(selection_records)}
    if s3_eval_plan.get("selection_records") != shas:
        raise ValueError("S3 평가 계획이 고정한 선택 기록과 지금 기록이 다르다")
    item_set = s3plan["design"]["item_set"]
    inputs = _jl(selection_inputs(s3plan, selection_records))
    ev_sha = m.eval_plan_sha(s3_eval_plan)
    derived = derive(item_set, inputs, ev_sha)
    if _jl(derived["original_selection"]) != s3_eval_plan["selection"]:
        raise ValueError("선택 입력에서 다시 낸 원래 판 선택이 S3 평가 계획의 선택과 다르다")
    original_bindings = m.bindings_from_selection(s3plan, s3_eval_plan["selection"])
    if original_bindings != s3_eval_plan["bindings"]:
        raise ValueError("S3 평가 계획의 일정이 그 선택에서 유도한 것과 다르다")
    return _jl(dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                    s3=dict(experiment=m.EXPERIMENT, plan_sha=m.plan_sha(s3plan), eval_plan_sha=ev_sha,
                            item_set=item_set, git_commit=s3plan["git_commit"], selection_records=shas),
                    design=design(), inputs=inputs, **derived))


def _s3_paths(s3_output, s3_compat_path=None, s3_eval_plan_path=None):
    s3_output = Path(s3_output)
    return (s3_output, Path(s3_compat_path) if s3_compat_path else s3_output / "compat.json",
            Path(s3_eval_plan_path) if s3_eval_plan_path else s3_output / "eval_plan.json")


def load_s3_selection(s3_plan_path, s3_output, *, s3_compat_path=None, s3_eval_plan_path=None):
    """S3 계획 + 관문 PASS + 고정 평가 계획 + 선택 기록 전부(검증 통과) — 선택 단계가 끝났다는 증거."""
    s3plan = m.load_plan(s3_plan_path)
    m.verify_sources(s3plan)
    s3_output, compat, ev_path = _s3_paths(s3_output, s3_compat_path, s3_eval_plan_path)
    if not m.gate_passed(compat, s3plan, s3_output):
        raise ValueError(f"S3 관문 compat PASS가 아니다: {compat}")
    if not ev_path.is_file():
        raise ValueError(f"S3 고정 평가 계획이 없다 — S3 선택 단계 → freeze가 끝난 뒤에 만든다: {ev_path}")
    s3ev = m.load_eval_plan(ev_path, s3plan)
    records = m.load_records(s3plan, s3_output, s3plan["subsets"]["selection"])
    return s3plan, s3ev, records


def create_plan(path, s3_plan_path, s3_output, *, s3_compat_path=None, s3_eval_plan_path=None) -> dict:
    """S3 선택 단계가 끝난 뒤(관문 PASS·평가 계획·선택 기록 전부)에만, 소스가 HEAD에 커밋돼 있을 때만 만든다."""
    cs.require_cpython("plan")
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        shown = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO, capture_output=True)
        if shown.returncode != 0 or cs.sha(shown.stdout) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    s3plan, s3ev, records = load_s3_selection(s3_plan_path, s3_output, s3_compat_path=s3_compat_path,
                                              s3_eval_plan_path=s3_eval_plan_path)
    value = plan_value(commit, sources, s3plan, s3ev, records)
    cs.immutable_json(path, value)
    return value


def load_plan(path, *, recompute=False) -> dict:
    """계획을 읽고 맞댄다. 언제나: 설계·BE 보호 표(정확한 유리수)·보호 판 선택의 내부 일관성·일정 차이·작업 목록·묶음(부동소수
    계산 없음 — PyPy `run`). `recompute=True`(CPython 명령): 실린 선택 입력에서 두 판의 선택을 처음부터 다시 내어 같아야 한다."""
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("s3_menu_v2_beguard 계획이 아니다")
    s3 = plan.get("s3") or {}
    item_set = s3.get("item_set")
    if item_set not in m.ITEM_SETS or s3.get("experiment") != m.EXPERIMENT:
        raise ValueError(f"계획의 S3 항목 집합을 모른다: {item_set!r}")
    if not all(cs.HEX64.fullmatch(str(s3.get(k, ""))) for k in ("plan_sha", "eval_plan_sha")):
        raise ValueError("계획에 S3 계획·평가 계획 SHA 누락")
    if plan.get("design") != design():
        raise ValueError("계획의 설계가 이 모듈의 고정 설계와 다르다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40 or not plan.get("source_sha"):
        raise ValueError("계획에 git commit·source SHA 누락")
    items = list(m.ITEM_SETS[item_set])
    inputs = plan["inputs"]
    guard = _jl({str(p): be_guard(items, inputs[str(p)]["be_success_bytes"]) for p in m.PAYLOADS})
    if guard != plan["guard"]:
        raise ValueError("계획의 BE 보호 표가 실린 BE 성공 바이트에서 다시 낸 것과 다르다")
    check_guarded_choices(items, plan["guarded_selection"], guard)
    structure = _jl(derive_structure(item_set, plan["original_selection"], plan["guarded_selection"], guard,
                                     s3["eval_plan_sha"]))
    if any(plan.get(k) != v for k, v in structure.items()):
        raise ValueError("계획의 일정 차이·작업 목록·묶음이 실린 선택에서 유도한 것과 다르다")
    if recompute:
        full = _jl(derive(item_set, inputs, s3["eval_plan_sha"]))
        bad = [k for k in DERIVED_KEYS if plan.get(k) != full[k]]
        if bad:
            raise ValueError(f"계획의 유도 값이 실린 선택 입력에서 다시 계산한 것과 다르다: {bad}")
    return plan


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


def check_s3_plan(plan, s3plan) -> None:
    if m.plan_sha(s3plan) != plan["s3"]["plan_sha"]:
        raise ValueError("S3 계획이 이 BE 보호 판 계획이 고정한 것과 다르다")
    if {k: v for k, v in plan["source_sha"].items() if k != SOURCE_FILE} != s3plan["source_sha"]:
        raise ValueError("BE 보호 판 계획의 소스가 S3 계획의 소스와 다르다")


# ======================================================================
# 실행 — `s3_menu_v2`의 실행기 코드 객체에 이 모듈의 이름만 묶는다
# ======================================================================
def measure(task: dict, schedule, *, trace: bool = True):
    """작업 하나 = `s3_menu_v2.measure(run_task, schedule)` — 원래 평가와 같은 경로(시나리오·일정 적용·측정·실효 값 확인)."""
    want = task["schedule"]
    if (schedule is None) != (want is None) or (schedule is not None and list(schedule) != list(want)):
        raise ValueError(f"{task['task_id']}: 일정이 계획과 다르다")
    return m.measure(task["run_task"], schedule, trace=trace)


def expected_binding(task, eval_plan=None, eval_sha=None):
    """기록에 실을 고정(변형·정책·일정·S3 평가 계획 SHA) — 계획의 작업에 들어 있다(따로 평가 계획 파일이 없다)."""
    return task["binding"]


def task_schedule(task, bindings=None):
    return None if task["schedule"] is None else list(task["schedule"])


def validate_completion(record, task, plan_sha_value, plan_sources, binding) -> None:
    """완료 기록 검증: 이 모듈의 작업·고정 + 측정 결과는 `s3_menu_v2.validate_completion` 그대로(측정 작업 = `run_task`)."""
    tid = task["task_id"]
    if record.get("task") != task or binding != task["binding"] or binding.get("schedule") != task["schedule"]:
        raise ValueError(f"완료 기록의 작업·고정이 계획과 다르다: {tid}")
    m.validate_completion(dict(record, task=task["run_task"]), task["run_task"], plan_sha_value, plan_sources, binding)


def _no_eval_plan(path, plan):
    raise ValueError(f"BE 보호 판에는 따로 평가 계획 파일이 없다(일정은 계획에 있다) — 다른 실험 폴더가 아닌가: {path}")


def _worker(args):
    task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def global_names(code) -> set:
    """코드 객체(안쪽 함수 포함)가 이름으로 찾는 것 전부."""
    names = set(code.co_names)
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            names |= global_names(const)
    return names


def _rebind(fn, name, **names):
    """`fn`의 코드 객체를 그대로 쓰고 전역 이름 몇 개만 바꿔 묶은 새 함수(코드 복제 없음). 바꿀 이름은 그 코드가 실제로
    부르는 이름이어야 한다(오타로 아무것도 안 바뀌는 일을 막는다)."""
    missing = set(names) - global_names(fn.__code__)
    if missing:
        raise ValueError(f"{fn.__qualname__}가 부르지 않는 이름: {sorted(missing)}")
    namespace = dict(fn.__globals__)
    namespace.update(names)
    new = types.FunctionType(fn.__code__, namespace, name, fn.__defaults__, fn.__closure__)
    new.__kwdefaults__ = dict(fn.__kwdefaults__ or {})
    new.__doc__ = fn.__doc__
    new.__qualname__ = name
    new.__module__ = __name__
    return new


execute_task = _rebind(m.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
load_records = _rebind(m.load_records, "load_records", validate_completion=validate_completion,
                       expected_binding=expected_binding)
run_tasks = _rebind(m.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources,
                    load_eval_plan=_no_eval_plan, expected_binding=expected_binding,
                    validate_completion=validate_completion, task_schedule=task_schedule, execute_task=execute_task,
                    _worker=_worker, EXPERIMENT=EXPERIMENT)
crosscheck = _rebind(m.crosscheck, "crosscheck", load_plan=load_plan, load_eval_plan=_no_eval_plan,
                     load_records=load_records, EXPERIMENT=EXPERIMENT)
#: `s3_menu_v2`에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다). `gate_passed`·`parse_task_ids`·
#: `_check_crosscheck_report`는 계획 모양에만 기대므로 그대로 부른다.
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "load_records": ("validate_completion", "expected_binding"),
    "run_tasks": ("load_plan", "verify_sources", "load_eval_plan", "expected_binding", "validate_completion",
                  "task_schedule", "execute_task", "_worker", "EXPERIMENT"),
    "crosscheck": ("load_plan", "load_eval_plan", "load_records", "EXPERIMENT"),
}


# ======================================================================
# compat — 관문 재실행 대 원래 평가 기록
# ======================================================================
def compare_replay(task, record, rl, old_record, old_rl) -> list[dict]:
    """결과 전체·RL 부가 파일 전체를 잎마다 정확히(합 유래 실수만 1e-12), 고정(정책·일정·평가 계획 SHA)."""
    rows = cs.compare_fields("result", record["result"], old_record["result"])
    rows += cs.compare_fields("rl_series", rl, old_rl)
    nb, ob = record["binding"], old_record["binding"]
    rows += cs.compare_fields("binding", dict(policy=nb["policy"], schedule={"list": nb["schedule"]},
                                              eval_plan_sha=nb["s3_eval_plan_sha"]),
                              dict(policy=ob["policy"], schedule={"list": ob["schedule"]},
                                   eval_plan_sha=ob["eval_plan_sha"]))
    rows += cs.compare_fields("task", task["run_task"], old_record["task"])
    return rows


def run_compat(plan_path, output, s3_plan_path, s3_output, *, s3_eval_plan_path=None, report=None) -> tuple[int, dict]:
    """관문 비교. 0 = PASS, 1 = 불일치·오류, 3 = 재실행 기록 또는 S3 원래 기록이 아직 없음(`waiting_for_original`)."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path, recompute=True)
    s3plan = m.load_plan(s3_plan_path)
    check_s3_plan(plan, s3plan)
    s3_output, _, ev_path = _s3_paths(s3_output, None, s3_eval_plan_path)
    s3ev = m.load_eval_plan(ev_path, s3plan)
    if m.eval_plan_sha(s3ev) != plan["s3"]["eval_plan_sha"]:
        raise ValueError("S3 평가 계획이 이 계획이 고정한 것과 다르다")
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    gate = list(plan["subsets"]["gate"])
    records = load_records(plan, output, gate, require_all=False)
    errors, comparisons, waiting = [], [], []
    for tid in gate:
        if tid not in records:
            continue
        task = tasks[tid]
        # S3 평가가 아직 그 칸에 닿지 않았으면 오류(FAIL)가 아니라 대기(INCOMPLETE).
        if not (s3_output / "tasks" / f"{task['original_task_id']}.json").exists():
            waiting.append(tid)
            continue
        try:
            old = m.load_records(s3plan, s3_output, [task["original_task_id"]], eval_plan=s3ev)[task["original_task_id"]]
            rl = cs.read_gzip_json(Path(output) / records[tid]["rl_series"]["path"])
            old_rl = cs.read_gzip_json(s3_output / old["rl_series"]["path"])
            rows = compare_replay(task, records[tid], rl, old, old_rl)
            mismatches = [r for r in rows if not r["equal"]]
            modes = {}
            for r in rows:
                modes[r["mode"]] = modes.get(r["mode"], 0) + 1
            comparisons.append(dict(
                task_id=tid, original_task_id=task["original_task_id"], payload=task["payload"],
                scenario=task["scenario"], policy=task["policy"], seed=task["seed"], schedule=task["schedule"],
                new_result_sha=records[tid]["result_sha"], original_result_sha=old["result_sha"],
                fingerprint_equal=records[tid]["result"]["fingerprint"] == old["result"]["fingerprint"],
                compared_fields_by_mode=modes, equal=bool(rows) and not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=records[tid]["runtime"].get("python_implementation"),
                original_interpreter=old["runtime"].get("python_implementation")))
        except Exception as exc:
            errors.append(dict(task_id=tid, error=repr(exc)))
    missing = [tid for tid in gate if tid not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing or waiting else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), targets=len(gate), compared=len(comparisons), missing=missing,
                 waiting_for_original=waiting, mismatched=mismatched, errors=errors,
                 s3=dict(plan_sha=plan["s3"]["plan_sha"], eval_plan_sha=plan["s3"]["eval_plan_sha"],
                         output=str(s3_output.resolve())),
                 rule=plan["design"]["replay"], comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# summarize — 두 판 나란히(CPython)
# ======================================================================
def load_s3_all(plan, s3_plan_path, s3_output, *, s3_compat_path=None, s3_eval_plan_path=None):
    """S3 계획·평가 계획·선택+평가 기록 전부(검증 통과). 평가 계획 = 지금 선택 기록에서 다시 계산한 것(S3 summarize와 같은 확인),
    선택 기록 SHA = 이 계획이 고정한 것."""
    s3plan = m.load_plan(s3_plan_path)
    check_s3_plan(plan, s3plan)
    s3_output, compat, ev_path = _s3_paths(s3_output, s3_compat_path, s3_eval_plan_path)
    if not m.gate_passed(compat, s3plan, s3_output):
        raise ValueError(f"S3 관문 compat PASS가 아니다: {compat}")
    s3ev = m.load_eval_plan(ev_path, s3plan)
    if m.eval_plan_sha(s3ev) != plan["s3"]["eval_plan_sha"]:
        raise ValueError("S3 평가 계획이 이 계획이 고정한 것과 다르다")
    ids = s3plan["subsets"]["selection"] + s3plan["subsets"]["evaluation"]
    records = m.load_records(s3plan, s3_output, ids, eval_plan=s3ev)
    shas = {tid: records[tid]["result_sha"] for tid in sorted(s3plan["subsets"]["selection"])}
    if shas != plan["s3"]["selection_records"]:
        raise ValueError("S3 선택 기록이 이 계획이 고정한 것과 다르다")
    if m.eval_plan_value(s3plan, m.select(s3plan, records), shas) != s3ev:
        raise ValueError("S3 평가 계획이 지금 선택 기록에서 다시 계산한 선택과 다르다")
    return s3plan, s3ev, records, s3_output


def guarded_record_set(plan, s3_records, bg_records) -> dict:
    """보호 판의 평가 기록 묶음: 일정이 바뀐 칸은 새 기록(측정 작업 = `run_task`), 나머지는 원래 S3 평가 기록 그대로."""
    new = {(t["payload"], t["scenario"], t["policy"], t["seed"]): bg_records[t["task_id"]]
           for t in plan["tasks"] if t["group"] == "guarded"}
    out = {}
    for tid, record in s3_records.items():
        t = record["task"]
        if t["stage"] != "evaluation":
            continue
        key = (t["payload"], t["scenario"], t["policy"], t["seed"])
        out[tid] = dict(task=new[key]["result"]["task"], result=new[key]["result"]) if key in new else record
    if len(out) != len(m.PAYLOADS) * len(m.SCENARIOS) * len(m.EVAL_POLICIES) * len(m.EVAL_SEEDS):
        raise ValueError("평가 기록 수가 계획과 다르다")
    return out


def comparison_block(evaluation, payload, scenario) -> dict:
    """`s3_menu_v2.evaluation_tables` 한 칸에서 보고할 값(P0·P1*·P2)."""
    block = evaluation[str(payload)][scenario]
    phases = {}
    for label in m.phase_labels(scenario):
        ph = block["phases"][label]
        phases[label] = dict(
            composition=ph["composition"], be_active=ph["be_active"], gate=ph["gate"],
            policies={pol: dict(item=v["item"], item_name=v["item_name"], p95_us=v["p95_us"],
                                p95_seed_values=v["p95_seed_values"], vs_p2=v["vs_p2"],
                                be_success_bytes=v["be_success_bytes"]["total"],
                                be_success_bytes_vs_p0=v["be_success_bytes_vs_p0"])
                      for pol, v in ph["policies"].items() if pol in REPORT_POLICIES})
    return dict(schedules={pol: block["schedules"][pol] for pol in REPORT_POLICIES}, phases=phases,
                whole={pol: dict(be_success_bytes=block["whole"][pol]["be_success_bytes"],
                                 be_success_bytes_vs_p0=block["whole"][pol]["be_success_bytes_vs_p0"])
                       for pol in REPORT_POLICIES},
                group_completion_p95_us={pol: block["group_completion_p95_us"][pol] for pol in REPORT_POLICIES},
                gate_numeric_conditions_met=block["gate_numeric_conditions_met"])


def readings(comparison) -> dict:
    """결정 29·53·69 읽기(판 하나). 결정 69: 16000 B에서 관문을 넘은 구간이 있으면 RL 학습, 없으면 RL 생략. 160 B는 결정 53."""
    met = {str(p): {(s, label): ph["gate"]["gate_numeric_conditions_met"]
                    for s, block in comparison[str(p)].items() for label, ph in block["phases"].items()}
           for p in m.PAYLOADS}
    be_on = {(s, label): ph["be_active"] for s, block in comparison["160"].items() for label, ph in block["phases"].items()}
    d29 = m.decision29_category(met, be_on)
    gain160 = bool(d29["met_160"])
    d53 = dict(gain_at_160=gain160, category=d29["category"],
               text=("160 B에서 관문 수치 조건을 충족한 구간이 있다(" + d29["category"] + ") — 결정 53대로 수치와 함께 "
                     "160 B 학습 여부를 저자에게 다시 묻는다." + (" 결정 29 ①: 약한 통과는 RL 재학습 전 저자가 다시 확인한다."
                                                              if d29["category"] == m.CATEGORY_WEAK else ""))
               if gain160 else "160 B에서 관문 수치 조건을 충족한 구간이 없다 — 결정 53의 '이득이 있으면 학습 고려' 조건이 "
                               "서지 않는다(동등성 입증은 아니다).")
    hits = d29["met_16000"]
    d69 = dict(payload=16000, gate_phases=hits, rl_training=bool(hits),
               text=(f"16000 B에서 결정 28 관문을 넘은 구간이 있다({len(hits)}곳) — 결정 69 읽기: RL 학습(결정 52·61)."
                     if hits else "16000 B에서 결정 28 관문을 넘은 구간이 없다 — 결정 69 읽기: RL 생략, '메뉴 v2(× BE AIFSN)로도 "
                                  "적응 여지 없음'으로 보고."))
    return dict(decision29=d29, decision53=d53, decision69=d69)


def be_cost_flags(comparison) -> list[dict]:
    flags = []
    for p, scens in comparison.items():
        for s, block in scens.items():
            for label, ph in block["phases"].items():
                for pol, v in ph["policies"].items():
                    if v["be_success_bytes_vs_p0"]["flag_decrease_10pct"]:
                        flags.append(dict(payload=int(p), scenario=s, phase=label, policy=pol, be_active=ph["be_active"],
                                          relative_change_pct=v["be_success_bytes_vs_p0"]["relative_change_pct"]))
            for pol, v in block["whole"].items():
                if v["be_success_bytes_vs_p0"]["flag_decrease_10pct"]:
                    flags.append(dict(payload=int(p), scenario=s, phase="whole", policy=pol, be_active=None,
                                      relative_change_pct=v["be_success_bytes_vs_p0"]["relative_change_pct"]))
    return flags


def summary_rows(variants, diff) -> list[dict]:
    changed = {(r["payload"], r["scenario"], r["policy"], c["phase"]) for r in diff for c in r["changed_phases"]}
    rows = []
    for v in VARIANTS:
        comp = variants[v]["comparison"]
        for payload in m.PAYLOADS:
            for scen in m.SCENARIOS:
                block = comp[str(payload)][scen]
                for label, ph in block["phases"].items():
                    for pol in REPORT_POLICIES:
                        x = ph["policies"][pol]
                        rows.append(dict(
                            variant=v, payload=payload, scenario=scen, phase=label, composition=ph["composition"],
                            be_active=ph["be_active"], policy=pol, item=x["item_name"],
                            be_aifsn=None if x["item"] is None else m.item_parts(x["item"])[1],
                            changed_by_guard=(payload, scen, pol, label) in changed, p95=x["p95_us"],
                            p95_values=x["p95_seed_values"], delta_vs_p2=x["vs_p2"]["paired_delta_us"],
                            relative_regret_vs_p2_pct=x["vs_p2"]["relative_regret_pct"],
                            gate_met=ph["gate"]["gate_numeric_conditions_met"] if pol == "P1star" else None,
                            be_bytes=x["be_success_bytes"], be_bytes_vs_p0=x["be_success_bytes_vs_p0"], group=None))
                for pol in REPORT_POLICIES:
                    w = block["whole"][pol]
                    rows.append(dict(
                        variant=v, payload=payload, scenario=scen, phase="whole", composition=None, be_active=None,
                        policy=pol, item=None, be_aifsn=None,
                        changed_by_guard=any((payload, scen, pol, lab) in changed for lab in m.phase_labels(scen)),
                        p95=None, p95_values=None, delta_vs_p2=None, relative_regret_vs_p2_pct=None, gate_met=None,
                        be_bytes=w["be_success_bytes"], be_bytes_vs_p0=w["be_success_bytes_vs_p0"],
                        group=block["group_completion_p95_us"][pol]))
    return rows


CSV_COLUMNS = ("variant", "payload", "scenario", "phase", "composition", "be_active", "policy", "item", "be_aifsn",
               "changed_by_guard", "p95_mean_us", "p95_ci95_low_us", "p95_ci95_high_us", "p95_seed19_us",
               "p95_seed20_us", "p95_seed21_us", "p95_seed22_us", "p95_seed23_us", "delta_vs_p2_mean_us",
               "delta_vs_p2_ci95_low_us", "delta_vs_p2_ci95_high_us", "relative_regret_vs_p2_pct", "gate_met",
               "be_success_bytes_mean", "be_bytes_vs_p0_pct", "be_bytes_flag_decrease_10pct",
               "group_completion_p95_mean_us", "group_completion_p95_ci95_low_us", "group_completion_p95_ci95_high_us")


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    cell = m._cell
    for r in rows:
        p, d, g = r["p95"], r["delta_vs_p2"], r["group"]
        seeds = r["p95_values"] or [None] * len(m.EVAL_SEEDS)
        writer.writerow([cell(x) for x in (
            r["variant"], r["payload"], r["scenario"], r["phase"], r["composition"], r["be_active"], r["policy"],
            r["item"], r["be_aifsn"], r["changed_by_guard"], p and p["mean"], p and p["ci95_low"], p and p["ci95_high"],
            *seeds, d and d["mean"], d and d["ci95_low"], d and d["ci95_high"], r["relative_regret_vs_p2_pct"],
            r["gate_met"], r["be_bytes"]["mean"], r["be_bytes_vs_p0"]["relative_change_pct"],
            r["be_bytes_vs_p0"]["flag_decrease_10pct"], g and g["mean"], g and g["ci95_low"], g and g["ci95_high"])])
    return buffer.getvalue()


def _names(value):
    return value["item_names"]


def _sched_text(names, schedule, inherited=None):
    if schedule is None:
        return "—"
    flags = inherited or [False] * len(schedule)
    return " → ".join(names[x] + (" ↩" if f else "") for x, f in zip(schedule, flags))


def markdown(value) -> str:
    """사람이 읽는 한국어 요약 초안. 수치 정본은 summary.json. 두 판 중 무엇을 쓸지는 고르지 않는다."""
    names = _names(value)
    ms, ci_ms, pct, mb = m._ms, m._ci_ms, m._pct, m._mb
    lines = ["# 메뉴 v2 S3 상한 — BE 보호 판 요약 초안 (결정 74, 저자 검토 전)", "",
             f"BE 보호 판 계획 SHA `{value['plan_sha']}` · S3 계획 SHA `{value['s3_plan_sha']}` · S3 평가 계획 SHA "
             f"`{value['s3_eval_plan_sha']}` · 관문 재실행 {value['provenance']['compat']['status']} · 교차 확인 "
             f"{value['provenance']['crosscheck']['status']} · S3 교차 확인 {value['provenance']['s3_crosscheck']['status']} · "
             f"계산 {value['interpreter']['python_implementation']} {value['interpreter']['python_version']}", "",
             "**원래 판** = 결과 전에 고정한 `s3_menu_v2` 선택(지연만으로 P1\\*·P2). **BE 보호 판** = 같은 선택 기록(seed 1–3)에서, "
             "BE 있는 조성의 조성 최선 후보에서 정적 기준의 BE 성공 바이트가 같은 P-EDCA 조합 BE AIFSN 3 항목의 0.9배 미만인 "
             "BE AIFSN 5 항목을 뺀 선택(결정 74, 0.9 = 결정 44). P1\\*는 그 시나리오의 BE 있는 조성 어느 하나에서라도 빠진 항목을 "
             "뺀다. 나머지 규칙(동률·결정 66·점수 식)은 원래 판과 같고, P1\\* 점수의 분모(정적 기준)는 그 판의 조성 최선 정적 "
             "평균이다(보호 판은 빠진 항목이 없었던 것처럼 정의한다). 일정이 같은 칸은 원래 평가 기록을 쓰고, 바뀐 칸만 seed "
             "19–23을 새로 돌렸다. 지연 = 구간 최악 VO STA p95(ms), CI95 t = 2.776(n = 5). `+BE5` = 일반 EDCA BE AIFSN 5.", "",
             "**두 판 중 어느 판을 쓸지는 저자가 정한다 — 이 요약은 고르지 않는다.**", ""]
    lines += ["## 1. 결정 69 읽기 — 판마다 따로", ""]
    for v in VARIANTS:
        r = value["variants"][v]
        lines += [f"### {VARIANT_NAMES[v]}", "",
                  f"- **16000 B(결정 69)**: {r['decision69']['text']}"
                  + (f" 넘은 구간: {r['decision69']['gate_phases']}." if r["decision69"]["gate_phases"] else ""),
                  f"- **160 B(결정 53)**: {r['decision53']['text']}",
                  f"- 결정 29 보고 이름: **{r['decision29']['category']}** — 160 B 충족 {r['decision29']['met_160'] or '없음'}, "
                  f"16000 B 충족 {r['decision29']['met_16000'] or '없음'}.", ""]
    same = value["variants"]["original"]["decision69"]["rl_training"] == value["variants"]["beguard"]["decision69"]["rl_training"]
    lines += [f"- 두 판의 결정 69 읽기는 {'같다' if same else '**다르다**'}.", ""]
    lines += ["## 2. BE 보호 표 (정적 기준, seed 1–3)", "",
              "BE 성공 바이트 = 정적 실행의 BE 성공 모델 바이트(STA·AP, [1 s, 18 s), 결정 44). 비 = BE5 평균 / BE3 평균. "
              "**✗ = 0.9배 미만이라 BE 보호 판 후보에서 뺌.** BE 없는 조성(VO 12·BE 0)은 해당 없음.", "",
              "| 크기 | 조성 | 항목 | BE5 MB | BE3 MB | 비 | 보호 |", "|---|---|---|---|---|---|---|"]
    for payload in m.REPORT_PAYLOADS:
        for c, g in value["guard"][payload].items():
            for row in g["rows"]:
                ratio = "—" if row["ratio"] is None else f"{row['ratio']:.3f}"
                lines.append(f"| {payload} B | {c} | {names[row['item']]} | {row['be5_mean_bytes'] / 1e6:.3f} | "
                             f"{row['be3_mean_bytes'] / 1e6:.3f} | {ratio} | {'✗ 뺌' if row['excluded'] else '남음'} |")
    lines.append("")
    lines += ["## 3. 선택 — 두 판", ""]
    for payload in m.REPORT_PAYLOADS:
        so, sg = value["selection"]["original"][payload], value["selection"]["beguard"][payload]
        lines += [f"### {payload} B", "", "| 조성 | 원래 판 조성 최선 (정적 기준 ms) | BE 보호 판 조성 최선 (정적 기준 ms) |",
                  "|---|---|---|"]
        for c in m.COMPOSITIONS:
            lines.append(f"| {c} | {names[so['p2_by_composition'][c]]} ({ms(so['static_reference_mean_us'][c])}) | "
                         f"{names[sg['p2_by_composition'][c]]} ({ms(sg['static_reference_mean_us'][c])}) |")
        lines += ["", "| 시나리오 | 원래 P1\\* (점수 %) | 보호 판 P1\\* (점수 %) | 원래 P2 | 보호 판 P2 |", "|---|---|---|---|---|"]
        for s in m.SCENARIOS:
            p1o, p1g = so["p1star_by_scenario"][s], sg["p1star_by_scenario"][s]
            lines.append(f"| {s} | {names[p1o]} ({100 * so['p1star_scores'][s][p1o]:.3f}) | {names[p1g]} "
                         f"({100 * sg['p1star_scores'][s][p1g]:.3f}) | "
                         f"{_sched_text(names, so['p2_schedule_by_scenario'][s], so['p2_be_inherited_by_scenario'][s])} | "
                         f"{_sched_text(names, sg['p2_schedule_by_scenario'][s], sg['p2_be_inherited_by_scenario'][s])} |")
        alt = sg["p1star_with_original_reference_informational"]
        lines += ["", "참고(해석 확인용 — 분모는 보호 판 조성 최선, DECISIONS 74): 보호 판 P1\\*를 원래 판 정적 기준(분모)으로 매기면 — "
                  + "; ".join(f"{s} {names[alt[s]]}{'(같음)' if alt[s] == sg['p1star_by_scenario'][s] else '(**다름**)'}"
                              for s in m.SCENARIOS) + ".", ""]
    lines += ["## 4. BE 보호 때문에 바뀐 일정과 새 실행", ""]
    changed = [r for r in value["schedule_changes"] if r["changed"]]
    if not changed:
        lines.append("일정이 바뀐 칸이 없다 — 새 실행 없음, 두 판의 평가 값이 같다.")
    for r in changed:
        lines.append(f"- {r['payload']} B {r['scenario']} {r['policy']}: {_sched_text(names, r['original'])} ⇒ "
                     f"{_sched_text(names, r['guarded'])} — "
                     + "; ".join(f"{c['phase']} {names[c['original_item']]} → {names[c['guarded_item']]} "
                                 f"({CAUSE_TEXT[c['cause']]})" for c in r["changed_phases"]))
    lines += ["", f"새 실행 {value['new_runs']['count']}회(최대 {value['new_runs']['max']}) = 바뀐 칸 {len(changed)} × seed 19–23. "
              f"관문 재실행: {value['replay']['payload']} B {value['replay']['scenario']} {value['replay']['policy']} seed "
              f"{value['replay']['seed']} — 원래 기록과 {value['provenance']['compat']['status']}.", ""]
    lines += ["## 5. 관문(결정 28) — 두 판 나란히, 평가 seed 19–23", ""]
    for payload in m.REPORT_PAYLOADS:
        role = "주판정" if payload == "160" else "결정 69 갈림길"
        lines += [f"### {payload} B ({role})", "",
                  "| 시나리오 | 구간 | 판 | P1\\* 항목 | P2 항목 | P1\\* ms | P2 ms | 짝차 P1\\*−P2 ms | 고정 손해율 % | 수치 조건 |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for s in m.SCENARIOS:
            for label in m.phase_labels(s):
                for v in VARIANTS:
                    ph = value["variants"][v]["comparison"][payload][s]["phases"][label]
                    g = ph["gate"]
                    lines.append(f"| {s} | {label} | {VARIANT_NAMES[v]} | {ph['policies']['P1star']['item_name']} | "
                                 f"{ph['policies']['P2']['item_name']} | {ci_ms(g['p1star_p95_us'])} | {ci_ms(g['p2_p95_us'])} | "
                                 f"{ci_ms(g['paired_delta_us'])} | {pct(g['relative_regret_pct'])} | "
                                 f"{'충족' if g['gate_numeric_conditions_met'] else '미충족'} |")
        lines.append("")
    lines += ["## 6. BE 비용(결정 44·47) — 두 판 나란히", "",
              "BE MB = BE 성공 모델 바이트(STA·AP). 변화 % = 같은 구간 P0 대비, **⚑ = 10 % 이상 감소**(결정 47). P0는 두 판에서 같은 기록. "
              "S3b 가운데 구간은 BE 신규 입력이 꺼진 구간이라 BE 값은 잔여 배출이다.", ""]
    for payload in m.REPORT_PAYLOADS:
        lines += [f"### {payload} B", "", "| 시나리오 | 구간 | 판 | P0 MB | P1\\* MB (변화 %) | P2 MB (변화 %) |",
                  "|---|---|---|---|---|---|"]
        for s in m.SCENARIOS:
            for label in list(m.phase_labels(s)) + ["whole"]:
                for v in VARIANTS:
                    block = value["variants"][v]["comparison"][payload][s]
                    cells = block["whole"] if label == "whole" else block["phases"][label]["policies"]

                    def show(pol):
                        f = cells[pol]["be_success_bytes_vs_p0"]
                        return (f"{mb(cells[pol]['be_success_bytes'])} ({pct(f['relative_change_pct'])}"
                                f"{' ⚑' if f['flag_decrease_10pct'] else ''})")
                    lines.append(f"| {s} | {'[1 s, 끝)' if label == 'whole' else label} | {VARIANT_NAMES[v]} | "
                                 f"{mb(cells['P0']['be_success_bytes'])} | {show('P1star')} | {show('P2')} |")
        lines.append("")
    lines += ["## 7. 16000 B 묶음 완료 지연 p95(결정 73 필수 보조, 실행 전체 최악 STA, ms)", "",
              "| 시나리오 | 판 | P0 | P1\\* | P2 |", "|---|---|---|---|---|"]
    for s in m.SCENARIOS:
        for v in VARIANTS:
            gc = value["variants"][v]["comparison"]["16000"][s]["group_completion_p95_us"]
            lines.append(f"| {s} | {VARIANT_NAMES[v]} | {ci_ms(gc['P0'])} | {ci_ms(gc['P1star'])} | {ci_ms(gc['P2'])} |")
    lines += ["", "'프레임 단위로도 줄었다'는 결정 62 기준(독립 seed 재현)을 통과한 곳에서만 쓴다(결정 73).", "",
              "## 8. 점검", "",
              f"- 관문 재실행(원래 평가 작업 하나, 이 모듈 경로): {value['provenance']['compat']['status']}. "
              f"CPython 교차 확인: {value['provenance']['crosscheck']['status']}.",
              "- 원래 판의 평가 표는 S3 요약(`s3_menu_v2` summary.json)의 평가 표와 같음을 확인했다.",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료에서 다시 계산해 맞댄다.", ""]
    return "\n".join(lines)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다 — CSV·MD 먼저, 두 파일의 SHA를 실은 JSON을 **마지막에**."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)
    m._write_bytes_atomic(out / "items.csv", csv_body)
    m._write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


def summarize(plan_path, output, s3_plan_path, s3_output, *, crosscheck_path, s3_crosscheck_path, compat_path=None,
              s3_compat_path=None, s3_eval_plan_path=None, s3_summary_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path, recompute=True)
    psha = plan_sha(plan)
    output = Path(output)
    s3plan, s3ev, s3_records, s3_output = load_s3_all(plan, s3_plan_path, s3_output, s3_compat_path=s3_compat_path,
                                                      s3_eval_plan_path=s3_eval_plan_path)
    if _jl(selection_inputs(s3plan, s3_records)) != plan["inputs"]:
        raise ValueError("계획의 선택 입력이 지금 S3 선택 기록에서 뽑은 것과 다르다")
    s3_cross = m._check_crosscheck_report(cs.read_json(s3_crosscheck_path), s3plan, s3_records)
    compat_file = Path(compat_path) if compat_path else output / "compat.json"
    if not m.gate_passed(compat_file, plan, output):
        raise ValueError(f"관문 재실행 compat PASS가 아니다: {compat_file}")
    compat = cs.read_json(compat_file)
    ids = [t["task_id"] for t in plan["tasks"]]
    records = load_records(plan, output, ids)
    for c in compat["comparisons"]:
        if records[c["task_id"]]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {c['task_id']}")
        # 관문 재실행이 맞댄 원래 기록 = 이 요약이 쓰는 S3 평가 기록(다른 S3 폴더와 비교한 보고를 받지 않는다).
        original = s3_records.get(c.get("original_task_id"))
        if original is None or original["result_sha"] != c.get("original_result_sha"):
            raise ValueError(f"관문 재실행 보고가 이 S3 평가 기록과 비교한 것이 아니다: {c['task_id']}")
    cross = m._check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    s3_summary_file = Path(s3_summary_path) if s3_summary_path else s3_output / m.SUMMARY_DIR / "summary.json"
    s3_summary = cs.read_json(s3_summary_file)
    original_eval = m.evaluation_tables(s3plan, s3_records, s3ev["selection"])
    if (s3_summary.get("plan_sha") != plan["s3"]["plan_sha"] or s3_summary.get("eval_plan_sha") != plan["s3"]["eval_plan_sha"]
            or s3_summary.get("evaluation") != _jl(original_eval)):
        raise ValueError(f"원래 판 평가 표가 S3 요약과 다르다: {s3_summary_file}")
    guarded_eval = m.evaluation_tables(s3plan, guarded_record_set(plan, s3_records, records), None)
    variants = {}
    for v, ev, sel in (("original", original_eval, plan["original_selection"]),
                       ("beguard", guarded_eval, plan["guarded_selection"])):
        comp = {str(p): {s: comparison_block(ev, p, s) for s in m.SCENARIOS} for p in m.PAYLOADS}
        for p in m.PAYLOADS:
            want = schedules_of(sel[str(p)])
            for s in m.SCENARIOS:
                got = comp[str(p)][s]["schedules"]
                if got["P1star"] != want[s]["P1star"] or got["P2"] != want[s]["P2"] or got["P0"] is not None:
                    raise ValueError(f"{v} {p} {s}: 평가 기록의 일정이 그 판의 선택과 다르다")
        variants[v] = dict(comparison=comp, be_cost_flags=be_cost_flags(comp), **readings(comp))
    eval_ids = [tid for tid in s3plan["subsets"]["evaluation"]]
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, s3_plan_sha=plan["s3"]["plan_sha"],
        s3_eval_plan_sha=plan["s3"]["eval_plan_sha"], draft=True,
        note="저자 검토 전 초안. 원래 판(결과 전 고정)과 BE 보호 판(결정 74)을 나란히 싣고 어느 판도 고르지 않는다.",
        decisions=list(DECISIONS), interpreter=cs.interpreter(), design=plan["design"],
        item_names=s3plan["design"]["item_names"],
        provenance=dict(
            compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]), crosscheck=cross,
            s3_crosscheck=s3_cross, s3_summary=dict(path=str(s3_summary_file.resolve()), sha256=cs.file_sha(s3_summary_file)),
            module_sha=cs.file_sha(Path(__file__).resolve()),
            module_matches_plan=cs.file_sha(Path(__file__).resolve()) == plan["source_sha"].get(SOURCE_FILE),
            s3_runner_matches_plan=cs.file_sha(REPO / "experiments" / "s3_menu_v2.py")
            == plan["source_sha"].get("experiments/s3_menu_v2.py")),
        records=[dict(task_id=tid, result_sha=records[tid]["result_sha"]) for tid in ids],
        s3_evaluation_records=[dict(task_id=tid, result_sha=s3_records[tid]["result_sha"]) for tid in eval_ids],
        guard=plan["guard"], selection=dict(original=plan["original_selection"], beguard=plan["guarded_selection"]),
        schedule_changes=plan["schedule_diff"], replay=plan["replay"],
        new_runs=dict(count=plan["counts"]["guarded"], max=plan["counts"]["max_guarded"], cells=plan["changed_cells"]),
        variants=variants, rows=summary_rows(variants, plan["schedule_diff"]))
    out = Path(summary_dir or output / SUMMARY_DIR)
    return write_summary_set(out, _jl(value))


# ======================================================================
# audit — 원자료(JSON·RL 부가 파일)에서 다시 계산(시뮬레이터·선택·요약 계산 코드를 쓰지 않는다)
# ======================================================================
def audit(plan_path, output, s3_plan_path, s3_output, *, crosscheck_path, s3_crosscheck_path, compat_path=None,
          s3_eval_plan_path=None, s3_audit_path=None, summary_path=None, report=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md와 계획의 유도 값을 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    a_sha, a_close, a_ci5 = m._a_sha, m._a_close, m._a_ci5
    output, s3_output = Path(output), Path(s3_output)
    plan = json.loads(Path(plan_path).read_bytes())
    psha = a_sha(plan)
    s3plan = json.loads(Path(s3_plan_path).read_bytes())
    s3sha = a_sha(s3plan)
    if plan["s3"]["plan_sha"] != s3sha:
        note("s3_plan", "S3 계획 SHA가 계획에 고정한 것과 다르다")
    if {k: v for k, v in plan["source_sha"].items() if k != SOURCE_FILE} != s3plan["source_sha"]:
        note("s3_plan", "계획의 소스 SHA가 S3 계획의 소스와 다르다")
    if plan.get("design") != design():
        note("plan", "계획의 설계가 이 모듈의 고정 설계와 다르다")
    sd = s3plan["design"]
    items, sfx = sd["items"], sd["be5_label_suffix"]
    be3, be5 = sd["default_edca_aifsn"]["BE"], sd["be_aifsn_handle"]
    comps, phase_comps = sd["compositions"], sd["phase_compositions"]
    payloads, scenarios, eval_seeds = sd["payloads"], sd["scenarios"], sd["evaluation_seeds"]
    ep_us, wu_us, win_us = sd["episode_us"], sd["warmup_us"], sd["window_us"]
    phase_us = ep_us // 3
    ev_path = Path(s3_eval_plan_path) if s3_eval_plan_path else s3_output / "eval_plan.json"
    ev = json.loads(ev_path.read_bytes())
    evsha = a_sha(ev)
    if plan["s3"]["eval_plan_sha"] != evsha or ev.get("plan_sha") != s3sha:
        note("s3_eval_plan", "S3 평가 계획 SHA가 계획에 고정한 것과 다르다")
    summary_file = Path(summary_path or output / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    if (summary.get("plan_sha"), summary.get("s3_plan_sha"), summary.get("s3_eval_plan_sha")) != (psha, s3sha, evsha):
        note("summary", "요약의 계획·S3 계획·S3 평가 계획 SHA가 다르다")
    if summary.get("design") != plan.get("design") or summary.get("item_names") != s3plan["design"]["item_names"]:
        note("summary", "요약의 설계·항목 이름이 계획과 다르다")

    def phase_label(k, comp):
        return f"p{k + 1}-vo{comps[comp][0]}-be{comps[comp][1]}"

    def be_of(label):
        return be5 if label.endswith(sfx) else be3

    def plain(label):
        return label[:-len(sfx)] if label.endswith(sfx) else label

    def read_record(folder, tid, want_plan_sha, want_sources, want_task, parse_rl=True):
        """기록 하나: SHA·계획·task·실행 소스, RL 부가 파일 SHA. `parse_rl=False`면 RL 파일은 SHA만 본다(선택 기록 —
        그 원기록 대조는 S3 감사가 했고 이 감사는 S3 감사 PASS를 요구한다)."""
        path = Path(folder) / "tasks" / f"{tid}.json"
        if not path.is_file():
            note("missing", f"{folder.name}/{tid}")
            return None, None
        rec = json.loads(path.read_bytes())
        r = rec["result"]
        if a_sha(r) != rec.get("result_sha") or rec.get("plan_sha") != want_plan_sha or rec.get("task") != want_task:
            note("record", f"{tid}: SHA·계획·task 불일치")
        if (rec.get("runtime") or {}).get("source_sha") != want_sources:
            note("record", f"{tid}: 실행 소스 SHA가 계획과 다르다")
        rl = None
        info = rec.get("rl_series") or {}
        rl_path = Path(folder) / str(info.get("path", ""))
        data = rl_path.read_bytes() if info and rl_path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != info.get("sha256"):
            note("rl_series", f"{tid}: RL 부가 파일 SHA 불일치")
        elif parse_rl:
            rl = json.loads(gzip.decompress(data))
        return rec, rl

    def phase_values(rec, rl, scen, tid):
        """구간 p95(VO 조각 원기록에서 다시 계산해 기록 값과 맞댄다)."""
        r = rec["result"]
        out = []
        for k, comp in enumerate(phase_comps[scen]):
            vo = comps[comp][0]
            start = wu_us if k == 0 else k * phase_us
            ph = r["phases"][k]
            if rl is not None:
                got = m._a_phase_p95(rl, range(1, vo + 1), start, (k + 1) * phase_us)
                if not a_close(got, ph["worst_vo_p95_us"]) or ph["label"] != phase_label(k, comp):
                    note("p95", f"{tid}: 구간 {k} p95 {ph['worst_vo_p95_us']} 대 원기록 {got}")
            ev_be = r["phase_events"][ph["label"]]["be"]
            if ph["be_success_bytes"]["total"] != ev_be["sta"]["model_success_bytes"] + ev_be["ap"]["model_success_bytes"]:
                note("phase", f"{tid}: 구간 {k} BE 바이트 ≠ 원 계측")
            out.append(ph["worst_vo_p95_us"])
        if r["whole"]["be_success_bytes"]["total"] != sum(p["be_success_bytes"]["total"] for p in r["phases"]):
            note("phase", f"{tid}: 구간 BE 합 ≠ 전체")
        return out

    mine = {}
    s3_eval_shas = {}
    try:
        # 1) S3 선택 기록 → 선택 입력(정적 p95·BE 바이트·전환 구간 p95)
        s3_tasks = {t["task_id"]: t for t in s3plan["tasks"]}
        static, be_bytes, trans, sel_shas = {}, {}, {}, {}
        for t in s3plan["tasks"]:
            if t["stage"] != "selection":
                continue
            rec, _ = read_record(s3_output, t["task_id"], s3sha, s3plan["source_sha"], t, parse_rl=False)
            if rec is None:
                continue
            r = rec["result"]
            sel_shas[t["task_id"]] = rec["result_sha"]
            if t["kind"] == "static":
                key = (t["payload"], t["composition"], t["item"], t["seed"])
                static[key] = r["secondary"]["harness_worst_vo_p95_us"]
                b = r["be"]["model_success_bytes"]
                evb = r["event_summary"]["be"]
                if b != evb["sta"]["model_success_bytes"] + evb["ap"]["model_success_bytes"] or \
                        isinstance(b, bool) or not isinstance(b, int) or b < 0:
                    note("be_bytes", f"{t['task_id']}: BE 성공 바이트 {b}가 계측 합과 다르거나 음 아닌 정수가 아니다")
                be_bytes[key] = b
            else:
                trans[(t["payload"], t["scenario"], t["item"], t["seed"])] = [p["worst_vo_p95_us"] for p in r["phases"]]
        if sel_shas != plan["s3"]["selection_records"] or sel_shas != ev.get("selection_records"):
            note("s3_records", "S3 선택 기록 SHA가 계획·평가 계획이 고정한 것과 다르다")
        seeds = (1, 2, 3)
        mine_inputs = {str(p): dict(
            static_p95_us={c: {i: [static[(p, c, i, s)] for s in seeds] for i in items} for c in comps},
            be_success_bytes={c: {i: [be_bytes[(p, c, i, s)] for s in seeds] for i in items} for c in comps},
            transition_phase_p95_us={sc: {i: [trans[(p, sc, i, s)] for s in seeds] for i in items} for sc in scenarios})
            for p in payloads}
        if mine_inputs != plan["inputs"]:
            note("inputs", "계획의 선택 입력이 S3 기록에서 다시 뽑은 것과 다르다")
        # 2) BE 보호 표(정수 교차곱) · 두 판 선택(다른 코드)
        mine_sel = {}
        for p in payloads:
            x = mine_inputs[str(p)]
            excluded, guard_rows = {}, {}
            for c, (_, nbe) in comps.items():
                excluded[c], guard_rows[c] = [], []
                if nbe == 0:
                    continue
                for i in items:
                    if not i.endswith(sfx):
                        continue
                    s5, s3_ = sum(x["be_success_bytes"][c][i]), sum(x["be_success_bytes"][c][plain(i)])
                    n5, n3 = len(x["be_success_bytes"][c][i]), len(x["be_success_bytes"][c][plain(i)])
                    out = 10 * s5 * n3 < 9 * s3_ * n5
                    guard_rows[c].append((i, out))
                    if out:
                        excluded[c].append(i)
            ms = {c: {i: sum(x["static_p95_us"][c][i]) / 3 for i in items} for c in comps}

            def best_of(cands, val):
                best = cands[0]
                for i in cands[1:]:
                    if val[i] < val[best]:
                        best = i
                return best

            def p2_sched(best, allowed):
                out = {}
                for sc in scenarios:
                    seq = []
                    for k, comp in enumerate(phase_comps[sc]):
                        chosen = best[comp]
                        a3, a5 = plain(chosen), plain(chosen) + sfx
                        tie = a3 in allowed[comp] and a5 in allowed[comp] and ms[comp][a3] == ms[comp][a5]
                        if tie and k:
                            chosen = a5 if seq[-1][0].endswith(sfx) else a3
                        seq.append((chosen, tie, bool(tie and k)))
                    out[sc] = seq
                return out

            def scores_with(refs):
                return {sc: {i: sum(max(v / refs[c] - 1 for v, c in zip(ph, phase_comps[sc]))
                                    for ph in x["transition_phase_p95_us"][sc][i]) / 3 for i in items}
                        for sc in scenarios}

            sel = {}
            for variant in VARIANTS:
                allowed = {c: [i for i in items if variant == "original" or i not in excluded[c]] for c in comps}
                best = {c: best_of(allowed[c], ms[c]) for c in comps}
                refs = {c: ms[c][best[c]] for c in comps}
                scores = scores_with(refs)
                p1_out = {sc: [] for sc in scenarios}
                if variant == "beguard":
                    for sc in scenarios:
                        for c in phase_comps[sc]:
                            p1_out[sc] += [i for i in excluded[c] if i not in p1_out[sc]]
                p1 = {sc: best_of([i for i in items if i not in p1_out[sc]], scores[sc]) for sc in scenarios}
                sched = p2_sched(best, allowed)
                sel[variant] = dict(best=best, refs=refs, scores=scores, p1=p1, p1_out=p1_out,
                                    p2=sched, p2_items={sc: [y[0] for y in v] for sc, v in sched.items()})
            mine_sel[str(p)] = dict(excluded=excluded, guard_rows=guard_rows, **sel)
            # 계획·요약과 맞댄다
            g = plan["guard"][str(p)]
            for c in comps:
                if g[c]["excluded"] != excluded[c] or [(r["item"], r["excluded"]) for r in g[c]["rows"]] != guard_rows[c]:
                    note("guard", f"{p} {c}: 계획의 BE 보호 표 {g[c]['excluded']} 대 감사 {excluded[c]}")
                for r in g[c]["rows"]:
                    if r["be5_bytes"] != x["be_success_bytes"][c][r["item"]] or r["be3_bytes"] != \
                            x["be_success_bytes"][c][r["base"]] or r["base"] != plain(r["item"]):
                        note("guard", f"{p} {c} {r['item']}: 보호 표의 seed 바이트가 기록과 다르다")
            if summary.get("guard", {}).get(str(p)) != g:
                note("guard", f"{p}: 요약의 BE 보호 표가 계획과 다르다")
            for variant, key in (("original", "original_selection"), ("beguard", "guarded_selection")):
                ps, mv = plan[key][str(p)], sel[variant]
                if summary.get("selection", {}).get(variant, {}).get(str(p)) != ps:
                    note("selection", f"{variant} {p}: 요약의 선택이 계획과 다르다")
                if ps["p2_by_composition"] != mv["best"] or ps["p1star_by_scenario"] != mv["p1"] or \
                        ps["p2_schedule_by_scenario"] != mv["p2_items"] or \
                        ps["p2_be_inherited_by_scenario"] != {sc: [y[2] for y in v] for sc, v in mv["p2"].items()} or \
                        ps["p2_be_pair_tied_by_scenario"] != {sc: [y[1] for y in v] for sc, v in mv["p2"].items()}:
                    note("selection", f"{variant} {p}: 계획 선택 {ps['p2_by_composition']} {ps['p1star_by_scenario']} "
                                      f"{ps['p2_schedule_by_scenario']} 대 감사 {mv['best']} {mv['p1']} {mv['p2_items']}")
                if any(not a_close(ps["static_reference_mean_us"][c], mv["refs"][c]) for c in comps) or any(
                        not a_close(ps["p1star_scores"][sc][i], mv["scores"][sc][i]) for sc in scenarios for i in items):
                    note("selection", f"{variant} {p}: 정적 기준·P1* 점수 불일치")
                if variant == "beguard" and (ps["p1star_excluded_by_scenario"] != mv["p1_out"]
                                             or ps["excluded_by_composition"] != excluded):
                    note("selection", f"{p}: 보호 판 뺀 목록 불일치")
                if variant == "beguard":
                    orig_scores = sel["original"]["scores"]
                    alt = {sc: best_of([i for i in items if i not in mv["p1_out"][sc]], orig_scores[sc])
                           for sc in scenarios}
                    if ps["p1star_with_original_reference_informational"] != alt:
                        note("selection", f"{p}: 참고 P1*(원래 판 분모) {ps['p1star_with_original_reference_informational']}"
                                          f" 대 감사 {alt}")
            if ev["selection"][str(p)]["p2_schedule_by_scenario"] != sel["original"]["p2_items"] or \
                    ev["selection"][str(p)]["p1star_by_scenario"] != sel["original"]["p1"]:
                note("selection", f"{p}: 원래 판 선택이 S3 평가 계획과 다르다")
        # 3) 일정 차이·관문 재실행·작업 목록
        mine_diff = []
        for p in payloads:
            ms_ = mine_sel[str(p)]
            for sc in scenarios:
                for pol in GUARDED_POLICIES:
                    a = [ms_["original"]["p1"][sc]] * 3 if pol == "P1star" else ms_["original"]["p2_items"][sc]
                    b = [ms_["beguard"]["p1"][sc]] * 3 if pol == "P1star" else ms_["beguard"]["p2_items"][sc]
                    phases_changed = []
                    for k, comp in enumerate(phase_comps[sc]):
                        if a[k] == b[k]:
                            continue
                        if pol == "P1star":
                            cause = CAUSE_EXCLUDED if a[k] in ms_["beguard"]["p1_out"][sc] else CAUSE_REFERENCE
                        elif a[k] in ms_["excluded"][comp]:
                            cause = CAUSE_EXCLUDED
                        elif ms_["beguard"]["p2"][sc][k][2]:
                            cause = CAUSE_INHERITED
                        else:
                            cause = CAUSE_OTHER
                        phases_changed.append(dict(phase=phase_label(k, comp), composition=comp, original_item=a[k],
                                                   guarded_item=b[k], cause=cause))
                    mine_diff.append(dict(payload=p, scenario=sc, policy=pol, original=a, guarded=b, changed=a != b,
                                          changed_phases=phases_changed))
        if plan.get("schedule_diff") != mine_diff or summary.get("schedule_changes") != mine_diff:
            note("schedule_diff", "계획·요약의 일정 차이가 감사와 다르다")
        idx = {(r["payload"], r["scenario"], r["policy"]): r for r in mine_diff}
        replay = None
        for p in payloads:
            for sc in scenarios:
                for pol in ("P2", "P1star"):
                    if replay is None and not idx[(p, sc, pol)]["changed"]:
                        replay = dict(payload=p, scenario=sc, policy=pol, seed=REPLAY_SEED)
        replay = replay or dict(payload=payloads[0], scenario=scenarios[0], policy="P0", seed=REPLAY_SEED)
        if plan.get("replay") != replay or summary.get("replay") != replay:
            note("replay", f"관문 재실행 칸 {plan.get('replay')} 대 감사 {replay}")
        want_cells = [(r["payload"], r["scenario"], r["policy"], s) for r in mine_diff if r["changed"] for s in eval_seeds]
        tasks = plan["tasks"]
        got_cells = [(t["payload"], t["scenario"], t["policy"], t["seed"]) for t in tasks if t["group"] == "guarded"]
        gate_tasks = [t for t in tasks if t["group"] == "gate"]
        if got_cells != want_cells or len(gate_tasks) != 1 or len(tasks) != len(want_cells) + 1 or \
                (gate_tasks and (gate_tasks[0]["payload"], gate_tasks[0]["scenario"], gate_tasks[0]["policy"],
                                 gate_tasks[0]["seed"]) != tuple(replay[k] for k in ("payload", "scenario", "policy", "seed"))):
            note("tasks", f"작업 목록 {got_cells} 대 감사 {want_cells}")
        want_new_runs = dict(count=len(want_cells),
                             max=len(GUARDED_POLICIES) * len(scenarios) * len(payloads) * len(eval_seeds),
                             cells=[dict(payload=r["payload"], scenario=r["scenario"], policy=r["policy"])
                                    for r in mine_diff if r["changed"]])
        if summary.get("new_runs") != want_new_runs:
            note("tasks", f"요약의 새 실행 {summary.get('new_runs')} 대 감사 {want_new_runs}")
        s3_eval = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in s3plan["tasks"]
                   if t["stage"] == "evaluation"}
        for t in tasks:
            key = (t["payload"], t["scenario"], t["policy"], t["seed"])
            orig = s3_eval.get(key)
            row = idx.get((t["payload"], t["scenario"], t["policy"]))
            want_sched = (None if t["policy"] == "P0" else row["guarded"]) if row or t["policy"] == "P0" else "?"
            rt = t["run_task"]
            base = None if orig is None else {k: v for k, v in orig.items() if k not in ("task_id", "task_key")}
            run_ok = orig is not None and (rt == orig if t["variant"] == "replay" else (
                {k: v for k, v in rt.items() if k not in ("task_id", "task_key", "variant")} == base
                and rt.get("variant") == "beguard" and rt.get("task_id") == t["task_id"]
                and rt.get("task_key") == a_sha(dict(base, variant="beguard"))))
            if (not run_ok or t["schedule"] != want_sched or t["original_task_id"] != (orig or {}).get("task_id")
                    or t["binding"] != dict(variant=t["variant"], policy=t["policy"], schedule=t["schedule"],
                                            s3_eval_plan_sha=evsha)
                    or (orig is not None and t["policy"] != "P0"
                        and t["original_schedule"] != ev["bindings"][orig["task_id"]]["schedule"])):
                note("tasks", f"{t['task_id']}: 측정 작업·일정·고정이 감사와 다르다")
        # 4) 평가 기록 — S3 원래 기록(P0·P1*·P2)과 새 기록, 구간 p95는 원기록에서 다시
        bg_rows, shas = {}, {}
        for t in tasks:
            rec, rl = read_record(output, t["task_id"], psha, plan["source_sha"], t)
            if rec is None:
                continue
            shas[t["task_id"]] = rec["result_sha"]
            r = rec["result"]
            if rec.get("binding") != t["binding"] or r.get("schedule") != t["schedule"] or r.get("task") != t["run_task"]:
                note("binding", f"{t['task_id']}: 기록의 고정·일정·측정 작업이 계획과 다르다")
            if t["group"] == "guarded":
                bg_rows[(t["payload"], t["scenario"], t["policy"], t["seed"])] = (
                    phase_values(rec, rl, t["scenario"], t["task_id"]), r)
        if {x["task_id"]: x["result_sha"] for x in summary.get("records", [])} != shas:
            note("summary", "요약이 가리키는 BE 보호 판 기록 SHA가 지금 기록과 다르다")
        orig_rows = {}
        for key, t in s3_eval.items():
            if key[2] not in REPORT_POLICIES:
                continue
            rec, rl = read_record(s3_output, t["task_id"], s3sha, s3plan["source_sha"], t)
            if rec is None:
                continue
            s3_eval_shas[t["task_id"]] = rec["result_sha"]
            b = ev["bindings"][t["task_id"]]
            if rec.get("binding") != dict(eval_plan_sha=evsha, policy=b["policy"], schedule=b["schedule"]) or \
                    rec["result"].get("schedule") != b["schedule"]:
                note("binding", f"{t['task_id']}: S3 평가 고정 불일치")
            orig_rows[key] = (phase_values(rec, rl, key[1], t["task_id"]), rec["result"])
        summary_s3 = {x["task_id"]: x["result_sha"] for x in summary.get("s3_evaluation_records", [])}
        if any(summary_s3.get(tid) != sha for tid, sha in s3_eval_shas.items()):
            note("summary", "요약이 가리키는 S3 평가 기록 SHA가 지금 기록과 다르다")
        # 5) 두 판의 관문·BE 표시·묶음 완료·결정 읽기 — 다른 코드
        csv_expect = {}

        def same_ci(est, values):
            m_, lo_, hi_ = a_ci5(values)
            return est is not None and all(a_close(est[k_], x_) for k_, x_ in
                                           (("mean", m_), ("ci95_low", lo_), ("ci95_high", hi_)))

        changed_phase = {(r["payload"], r["scenario"], r["policy"], c["phase"]) for r in mine_diff
                         for c in r["changed_phases"]}
        for variant in VARIANTS:
            hits = {"160": [], "16000": []}
            flags = {}
            vblock = summary["variants"][variant]
            for p in payloads:
                for sc in scenarios:
                    block = vblock["comparison"][str(p)][sc]

                    def rows_of(pol):
                        key = lambda s: (p, sc, pol, s)  # noqa: E731
                        if variant == "beguard" and key(eval_seeds[0]) in bg_rows:
                            return [bg_rows[key(s)] for s in eval_seeds]
                        return [orig_rows[key(s)] for s in eval_seeds]

                    data = {pol: rows_of(pol) for pol in REPORT_POLICIES}
                    sel = mine_sel[str(p)][variant]
                    want_sched = {"P0": None, "P1star": [sel["p1"][sc]] * 3, "P2": sel["p2_items"][sc]}
                    for pol in REPORT_POLICIES:
                        if block["schedules"][pol] != want_sched[pol] or \
                                any(r["schedule"] != want_sched[pol] for _, r in data[pol]):
                            note("schedule", f"{variant} {p} {sc} {pol}: 일정 {block['schedules'][pol]} 대 감사 "
                                             f"{want_sched[pol]}")
                    for k, comp in enumerate(phase_comps[sc]):
                        label = phase_label(k, comp)
                        ph = block["phases"][label]
                        v = {pol: [vals[k] for vals, _ in data[pol]] for pol in REPORT_POLICIES}
                        b = {pol: [r["phases"][k]["be_success_bytes"]["total"] for _, r in data[pol]]
                             for pol in REPORT_POLICIES}
                        d = [x - y for x, y in zip(v["P1star"], v["P2"])]
                        mean_d, lo, hi = a_ci5(d)
                        base = sum(v["P2"]) / 5
                        rel = None if base == 0 else 100 * (sum(v["P1star"]) / 5 - base) / base
                        met = rel is not None and rel >= 10 and lo > 0
                        g = ph["gate"]
                        p1m = sum(v["P1star"]) / 5
                        red = None if p1m == 0 else 100 * (p1m - base) / p1m
                        if (g["gate_numeric_conditions_met"] != met or not a_close(g["relative_regret_pct"], rel)
                                or not a_close(g["p2_reduction_pct"], red)
                                or not same_ci(g["paired_delta_us"], d) or not same_ci(g["p1star_p95_us"], v["P1star"])
                                or not same_ci(g["p2_p95_us"], v["P2"])):
                            note("gate", f"{variant} {p} {sc} {label}: 요약 {g['gate_numeric_conditions_met']} 대 감사 {met}")
                        if met:
                            hits[str(p)].append((sc, label, comps[comp][1] > 0))
                        if ph["be_active"] != (comps[comp][1] > 0) or ph["composition"] != comp:
                            note("eval", f"{variant} {p} {sc} {label}: 조성 표시")
                        p0b = sum(b["P0"]) / 5
                        for pol in REPORT_POLICIES:
                            sv = ph["policies"][pol]
                            lab = None if want_sched[pol] is None else want_sched[pol][k]
                            name = None if lab is None else sd["item_names"][lab]
                            dd = [x - y for x, y in zip(v[pol], v["P2"])]
                            if (not same_ci(sv["p95_us"], v[pol]) or sv["p95_seed_values"] != v[pol]
                                    or not same_ci(sv["vs_p2"]["paired_delta_us"], dd)
                                    or not same_ci(sv["be_success_bytes"], b[pol])
                                    or sv["item"] != lab or sv["item_name"] != name):
                                note("eval", f"{variant} {p} {sc} {label} {pol}: p95·짝 차이·BE·항목")
                            brel = None if p0b == 0 else 100 * (sum(b[pol]) / 5 - p0b) / p0b
                            flag = brel is not None and brel <= -10
                            if sv["be_success_bytes_vs_p0"]["flag_decrease_10pct"] != flag or \
                                    not a_close(sv["be_success_bytes_vs_p0"]["relative_change_pct"], brel):
                                note("be", f"{variant} {p} {sc} {label} {pol}: BE 표시")
                            if flag:
                                flags[(p, sc, label, pol)] = (comps[comp][1] > 0, brel)
                            pc, dm = a_ci5(v[pol]), a_ci5(dd)
                            vbase = sum(v["P2"]) / 5
                            vrel = None if vbase == 0 else 100 * (sum(v[pol]) / 5 - vbase) / vbase
                            csv_expect[(variant, str(p), sc, label, pol)] = dict(
                                p95=pc, seeds=v[pol], delta=dm, rel=vrel, gate=met if pol == "P1star" else None,
                                be=sum(b[pol]) / 5, brel=brel, flag=flag, item=name,
                                be_aifsn=None if lab is None else be_of(lab), group=None,
                                changed=(p, sc, pol, label) in changed_phase, composition=comp,
                                be_active=comps[comp][1] > 0)
                    wb = {pol: [r["whole"]["be_success_bytes"]["total"] for _, r in data[pol]] for pol in REPORT_POLICIES}
                    p0w = sum(wb["P0"]) / 5
                    for pol in REPORT_POLICIES:
                        w = block["whole"][pol]
                        brel = None if p0w == 0 else 100 * (sum(wb[pol]) / 5 - p0w) / p0w
                        flag = brel is not None and brel <= -10
                        if (not same_ci(w["be_success_bytes"], wb[pol]) or w["be_success_bytes_vs_p0"]["flag_decrease_10pct"]
                                != flag or not a_close(w["be_success_bytes_vs_p0"]["relative_change_pct"], brel)):
                            note("be", f"{variant} {p} {sc} whole {pol}: BE 전체")
                        if flag:
                            flags[(p, sc, "whole", pol)] = (None, brel)
                        gvals = [None if r["group_diagnostics"] is None else
                                 r["group_diagnostics"]["worst_sta_group_completion_p95_us"] for _, r in data[pol]]
                        gc = block["group_completion_p95_us"][pol]
                        if p == 16000:
                            if any(x is None for x in gvals) or not same_ci(gc, gvals):
                                note("group", f"{variant} {p} {sc} {pol}: 묶음 완료 p95")
                            gtrip = a_ci5(gvals) if all(x is not None for x in gvals) else None
                        else:
                            if gc is not None:
                                note("group", f"{variant} {p} {sc} {pol}: 160 B에 묶음 완료 값")
                            gtrip = None
                        csv_expect[(variant, str(p), sc, "whole", pol)] = dict(
                            p95=None, seeds=[None] * 5, delta=None, rel=None, gate=None, be=sum(wb[pol]) / 5, brel=brel,
                            flag=flag, item=None, be_aifsn=None, group=gtrip,
                            changed=any((p, sc, pol, phase_label(k, c)) in changed_phase
                                        for k, c in enumerate(phase_comps[sc])), composition=None, be_active=None)
            sflags = {(f["payload"], f["scenario"], f["phase"], f["policy"]): f for f in vblock["be_cost_flags"]}
            if set(sflags) != set(flags) or len(sflags) != len(vblock["be_cost_flags"]):
                note("be", f"{variant}: BE 표시 모음 요약만 {sorted(set(sflags) - set(flags))} 감사만 "
                           f"{sorted(set(flags) - set(sflags))}")
            for key_, (active_, brel_) in flags.items():
                f_ = sflags.get(key_)
                if f_ is not None and (f_.get("be_active") != active_ or not a_close(f_.get("relative_change_pct"), brel_)):
                    note("be", f"{variant} {key_}: BE 표시 모음의 조성 표시·변화 %가 감사와 다르다")
            if hits["160"]:
                cat = "통과" if any(x for _, _, x in hits["160"]) else "약한 통과"
            elif hits["16000"]:
                cat = "주판정 불통과, 큰 크기 통과"
            else:
                cat = "불통과"
            h16 = [[s_, l_] for s_, l_, _ in hits["16000"]]
            text69 = vblock["decision69"]["text"]
            if (vblock["decision29"]["category"] != cat or vblock["decision53"]["gain_at_160"] != bool(hits["160"])
                    or vblock["decision69"]["rl_training"] != bool(h16) or vblock["decision69"]["gate_phases"] != h16
                    or ("RL 학습(결정 52·61)" in text69) != bool(h16) or ("RL 생략" in text69) == bool(h16)
                    or vblock["decision69"]["payload"] != 16000 or vblock["decision29"]["met_160"] !=
                    [[s_, l_] for s_, l_, _ in hits["160"]]):
                note("decision69", f"{variant}: 요약 {vblock['decision29']['category']}·RL {vblock['decision69']['rl_training']}"
                                   f" 대 감사 {cat}·RL {bool(h16)}")
            # 결정 29의 16000 B 충족 목록과 결정 53 읽기 문장(160 B 주판정) — summary.md 1절에 그대로 실린다.
            d53 = vblock["decision53"]
            text53, gain = str(d53.get("text", "")), bool(hits["160"])
            if (vblock["decision29"]["met_16000"] != h16 or d53.get("category") != cat
                    or (f"충족한 구간이 있다({cat})" in text53) != gain or ("충족한 구간이 없다" in text53) == gain
                    or ("약한 통과는" in text53) != (cat == "약한 통과")):
                note("decision53", f"{variant}: 결정 53 읽기·16000 B 충족 목록이 감사({cat}, 160 B 충족 {gain})와 다르다")
            mine[variant] = dict(decision29=cat, rl_training=bool(h16), gate_phases_16000=h16)
        # 6) 동반 파일: SHA, 다시 만든 바이트, CSV 수치 칸
        comp_sha = summary.get("companion_sha256", {})
        texts = {}
        for name in ("items.csv", "summary.md"):
            fp = summary_file.parent / name
            data = fp.read_bytes() if fp.is_file() else b""
            texts[name] = data
            if hashlib.sha256(data).hexdigest() != comp_sha.get(name):
                note("companion", f"{name}: SHA가 summary.json의 기록과 다르다")
        body = dict(summary)
        body.pop("companion_sha256", None)
        if texts["summary.md"] != markdown(body).encode("utf-8") or texts["items.csv"] != csv_text(body["rows"]).encode("utf-8"):
            note("companion", "items.csv·summary.md가 summary.json에서 다시 만든 것과 다르다")
        seen = set()
        for row in csv.DictReader(io.StringIO(texts["items.csv"].decode("utf-8"))):
            key = (row["variant"], row["payload"], row["scenario"], row["phase"], row["policy"])
            if key in seen:
                note("csv", f"같은 행이 둘: {key}")
            seen.add(key)
            exp = csv_expect.get(key)
            if exp is None:
                note("csv", f"감사가 모르는 행: {key}")
                continue

            def num(x):
                return None if x == "" else float(x)

            trip = exp["p95"] or (None, None, None)
            dtrip = exp["delta"] or (None, None, None)
            gtrip = exp["group"] or (None, None, None)
            numeric = [("p95_mean_us", trip[0]), ("p95_ci95_low_us", trip[1]), ("p95_ci95_high_us", trip[2]),
                       ("delta_vs_p2_mean_us", dtrip[0]), ("delta_vs_p2_ci95_low_us", dtrip[1]),
                       ("delta_vs_p2_ci95_high_us", dtrip[2]), ("relative_regret_vs_p2_pct", exp["rel"]),
                       ("be_success_bytes_mean", exp["be"]), ("be_bytes_vs_p0_pct", exp["brel"]),
                       ("group_completion_p95_mean_us", gtrip[0]), ("group_completion_p95_ci95_low_us", gtrip[1]),
                       ("group_completion_p95_ci95_high_us", gtrip[2])]
            numeric += [(f"p95_seed{s}_us", x) for s, x in zip(eval_seeds, exp["seeds"])]
            if any(not a_close(num(row[col]), want) for col, want in numeric) \
                    or row["be_bytes_flag_decrease_10pct"] != ("true" if exp["flag"] else "false") \
                    or row["gate_met"] != ("" if exp["gate"] is None else "true" if exp["gate"] else "false") \
                    or row["composition"] != ("" if exp["composition"] is None else exp["composition"]) \
                    or row["be_active"] != ("" if exp["be_active"] is None else "true" if exp["be_active"] else "false") \
                    or row["changed_by_guard"] != ("true" if exp["changed"] else "false") \
                    or row["item"] != ("" if exp["item"] is None else exp["item"]) \
                    or row["be_aifsn"] != ("" if exp["be_aifsn"] is None else str(exp["be_aifsn"])):
                note("csv", f"{key}: CSV 칸이 감사 값과 다르다")
        if seen != set(csv_expect):
            note("csv", f"CSV 행 집합 불일치(빠짐 {len(set(csv_expect) - seen)}, 남음 {len(seen - set(csv_expect))})")
    except (KeyError, TypeError, IndexError, ZeroDivisionError) as exc:
        note("missing_value", repr(exc))
    # 7) 관문·교차 확인 보고, S3 교차 확인·감사
    compat = json.loads((Path(compat_path) if compat_path else output / "compat.json").read_bytes())
    gate_ids = sorted(plan["subsets"]["gate"])
    if compat.get("status") != "PASS" or compat.get("plan_sha") != psha or \
            sorted(c["task_id"] for c in compat.get("comparisons", []) if c.get("equal")) != gate_ids:
        note("compat", "관문 재실행 보고가 이 계획의 PASS가 아니다")
    else:
        plan_tasks = {t["task_id"]: t for t in plan["tasks"]}
        for c in compat["comparisons"]:
            rec_path = output / "tasks" / f"{c['task_id']}.json"
            if not rec_path.is_file() or json.loads(rec_path.read_bytes()).get("result_sha") != c["new_result_sha"]:
                note("compat", f"{c['task_id']}: 관문 뒤 기록이 바뀜")
            # 관문 재실행이 맞댄 원래 기록 = 이 감사가 읽은 S3 평가 기록(다른 S3 폴더와 비교한 보고가 아니다)
            orig_id = plan_tasks.get(c["task_id"], {}).get("original_task_id")
            if c.get("original_task_id") != orig_id or s3_eval_shas.get(orig_id) != c.get("original_result_sha"):
                note("compat", f"{c['task_id']}: 관문 재실행 보고의 원래 기록이 이 S3 평가 기록과 다르다")
    for name, path, want_plan, want_ids in (
            ("crosscheck", crosscheck_path, psha, plan["subsets"]["cpython-crosscheck"]),
            ("s3_crosscheck", s3_crosscheck_path, s3sha, s3plan["subsets"]["cpython-crosscheck"])):
        cross = json.loads(Path(path).read_bytes())
        if (cross.get("status") != "PASS" or cross.get("plan_sha") != want_plan or cross.get("shared") != want_ids) \
                and not rc.is_crosscheck_skip(cross, want_plan):
            note(name, "교차 확인 보고가 그 계획의 PASS(또는 그 계획의 생략 기록)가 아니다")
    s3_audit_file = Path(s3_audit_path) if s3_audit_path else s3_output / m.SUMMARY_DIR / "audit.json"
    s3_audit = json.loads(s3_audit_file.read_bytes()) if s3_audit_file.is_file() else {}
    if s3_audit.get("status") != "PASS" or s3_audit.get("plan_sha") != s3sha or s3_audit.get("eval_plan_sha") != evsha:
        note("s3_audit", f"S3 감사가 이 S3 계획·평가 계획의 PASS가 아니다: {s3_audit_file}")
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, s3_plan_sha=s3sha, s3_eval_plan_sha=evsha,
                 status=status, audited_utc=cs.utc_now(), interpreter=cs.interpreter(), findings=findings,
                 recomputed=mine)
    cs.atomic_json(report or summary_file.parent / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def _s3_args(parser, *, compat=True, eval_plan=True):
    parser.add_argument("--s3-plan", required=True, type=Path, help="S3 상한 plan.json (읽기만)")
    parser.add_argument("--s3-output", required=True, type=Path, help="S3 상한 결과 폴더(tasks/·eval_plan.json, 읽기만)")
    if compat:
        parser.add_argument("--s3-compat", type=Path, help="S3 관문 보고(기본 <s3-output>/compat.json)")
    if eval_plan:
        parser.add_argument("--s3-eval-plan", type=Path, help="S3 고정 평가 계획(기본 <s3-output>/eval_plan.json)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 74 메뉴 v2 S3 상한 BE 보호 판")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(CPython, S3 선택 단계·freeze 뒤, 소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    _s3_args(p)
    r = sub.add_parser("run", help="작업 실행·재개(PyPy 가능)")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group(required=True)
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID")
    picked.add_argument("--subset", help="계획의 묶음(gate, guarded, cpython-crosscheck)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    c = sub.add_parser("compat", help="관문: 재실행 1 대 원래 평가 기록(CPython)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    _s3_args(c, compat=False)
    c.add_argument("--report", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path, help="본실행(PyPy) 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        _s3_args(s, compat=name == "summarize")
        s.add_argument("--crosscheck", required=True, type=Path, help="이 모듈의 crosscheck 보고(PASS여야 함)")
        s.add_argument("--s3-crosscheck", required=True, type=Path, help="S3 crosscheck 보고(PASS여야 함)")
        s.add_argument("--compat", type=Path)
        if name == "summarize":
            s.add_argument("--s3-summary", type=Path, help="S3 summary.json(기본 <s3-output>/summary/summary.json)")
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--s3-audit", type=Path, help="S3 audit.json(기본 <s3-output>/summary/audit.json)")
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, args.s3_plan, args.s3_output, s3_compat_path=args.s3_compat,
                            s3_eval_plan_path=args.s3_eval_plan)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"], changed_cells=value["changed_cells"],
                              replay=value["replay"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.s3_plan, args.s3_output,
                                 s3_eval_plan_path=args.s3_eval_plan, report=args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=value["missing"],
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.s3_plan, args.s3_output, crosscheck_path=args.crosscheck,
                          s3_crosscheck_path=args.s3_crosscheck, compat_path=args.compat, s3_compat_path=args.s3_compat,
                          s3_eval_plan_path=args.s3_eval_plan, s3_summary_path=args.s3_summary,
                          summary_dir=args.summary_dir)
        print(json.dumps({v: dict(decision69=value["variants"][v]["decision69"]["rl_training"],
                                  decision29=value["variants"][v]["decision29"]["category"]) for v in VARIANTS},
                         ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.s3_plan, args.s3_output, crosscheck_path=args.crosscheck,
                        s3_crosscheck_path=args.s3_crosscheck, compat_path=args.compat,
                        s3_eval_plan_path=args.s3_eval_plan, s3_audit_path=args.s3_audit, summary_path=args.summary,
                        report=args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
