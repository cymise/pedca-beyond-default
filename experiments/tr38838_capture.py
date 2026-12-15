"""결정 71·102 2단계 — "응용 모델 일반화" 요약(3GPP S3 상한·RL·규칙, 16000 B 같은 칸 나란히)과 독립 재계산(audit).

**판정하지 않는다**(결정 71 "추가 검증") — 표만. 설계·통계는 DESIGN-agent-policy §7.21 "요약"·"감사", §7.22. 기호 GLOSSARY §15.

입력
----
- 3GPP S3 상한(`s3_tr38838.py` — 계획·결과 폴더, 관문 PASS, 고정 평가 계획, `summary/items.csv`와 seed 값이 같아야 한다).
- 3GPP RL·규칙 평가(`eval_menu_rl_s3_tr.py` 결과 폴더 — 계획이 위 S3 상한의 계획·평가 계획 SHA를 고정, 관문 PASS, CPython 교차 확인 PASS
  또는 `--skip-crosscheck "이유"`).
- 선택: 16000 B 같은 칸 값(읽기만) — K15 `items.csv`(`--k15`), RL 요약 `summary.json`(`--rl16`), 규칙 요약 `summary.json`(`--rule16`).

표 (판 × 시나리오 × 구간, 결정 97 칸 분류 — 식은 `rl_capture`·`rl_rule_capture`와 같은 함수를 import)
------------------------------------------------------------------------------------------------
L = 구간 최악 VO STA p95. 3GPP P0·P1\\*·P2(판별), 분모 평균(L_P1\\* − L_P2)과 결정 28 관문(3GPP에서 다시 계산 — `rl_capture.gate_met`),
칸 종류(비율 = 분모 > 0이고 관문 충족, 아니면 ms), RL(알고리즘별 — `rl_capture.comparison_block`: 포착률·정책별 델타 구간·t 자유도 n − 1
(학습 seed n개 — 결정 61의 3개, 결정 118 (라) 뒤 5개; 알고리즘마다 같은 n·같은 seed 집합, `rl_capture.train_seed_count`)·공통 열
이원 부트스트랩), 규칙(출처별 — 포착률·규칙 − P2·규칙 − P1\\*, `rl_rule_capture`와 같은 식), RL − 규칙(알고리즘별, `comparison_block`),
BE 비용(P0 대비 BE 성공 바이트 %, 평균끼리, ⚑ = 10 % 이상 감소 — 결정 44·47), 프레임 완료 p95(결정 73 필수 보조 — 3GPP 프레임, 전체·구간),
PDB 만족률(결정 109 — 최악 STA·목표 충족 STA 비율·합산, 전체·구간; **주 PDB 30 ms**(결정 102)와 **보조(PDB 10 ms, 결정 109)** 열),
같은 칸의 16000 B 값(P1\\*·P2·관문·RL 포착률·규칙 포착률). 규칙 항목(출처 × 판)마다 결정 111 표시(고정 항목·결정 106 배치 아님·VO12 두
조성 항목이 다름). 머리에 "학습 16000 B 펼쳐 넣기 → 평가 3GPP Model 1(재학습 없음)"을 적는다.

audit (`audit`, 0 = PASS) — 요약 코드·`tr38838_inputs`·`tr38838_metrics`·`s3_tr38838`·`rl_capture`를 쓰지 않는다
------------------------------------------------------------------------------------------------------------
기록 JSON을 직접 읽어(SHA 확인) — (1) 계획에 실린 트래픽 파라미터로 입력을 **다시 생성**(공칭 격자·STA별 위상·`normalvariate` 기각·
1500 B 분할·활성 구간 재시작, 스트림 seed = SHA-256 유도 규칙)해 기록의 `input_sha256`과 조각 원기록(투입 시각별 조각 수)과 맞대고,
(2) 프레임 완료 p95·PDB 만족률(주 30 ms·보조 10 ms 둘 다, PDB 값은 계획의 트래픽 파라미터에서 읽고 결정 102·109 값인지도 본다)을 조각
원기록 + 재생성 프레임에서 다시 계산하고, (3) 구간 p95를 원기록(S3 상한 = 조각, RL·규칙 = 창별 원표본)에서
다시 계산하고, (4) 칸 값(평균·관문·칸 종류·포착률·델타 구간·t 구간·부트스트랩·RL − 규칙·BE %·프레임 평균)을 다른 코드로 다시 내어
요약과 맞댄다, (5) 규칙 작업의 항목 = 계획 출처 항목·결정 수·결정마다 낸 항목 = 규칙(본 활성 수), 규칙 (가) 항목 = 3GPP S3 상한 평가 계획의
P2 일정에서 따로 읽은 것(결정 111: 낮은 수 = VO 수 8 미만 조성, 높은 수 = (VO, BE) = (12, 12) 조성 — 조성 이름이 아니라 설계의 수로 가른다),
요약의 결정 111 표시 = 계획 항목에서 다시 낸 것(적대적 검증 2026-11-10 — 16000 B 규칙 audit와 같은 확인). 허용 1e-9.

RL(3GPP 학습) — 결정 112, 선택 입력 `--eval-retrained <eval_menu_rl_s3_trt 결과 폴더>` (DESIGN-agent-policy §7.23)
-----------------------------------------------------------------------------------------------------------
주면 요약에 `retrained` 절이 붙고 md·CSV 끝에 표가 붙는다(주지 않으면 출력은 이 선택 전과 바이트 단위로 같다 — 시험). 읽기 전 확인: 그 계획이 고정한
3GPP S3 상한 = 지금 것, 평가 트래픽 같음, 학습 트래픽(동결 = 16000 B, 이것 = `tr38838m1`), 알고리즘이 같고 알고리즘별 3GPP 학습 seed 집합 ⊆ 동결
학습 seed 집합(짝 — 결정 118 (라): 동결은 학습 seed 1–5, 3GPP 학습은 1–3일 수 있다), 관문 PASS, 교차 확인 PASS(또는
`--skip-retrained-crosscheck "이유"`). 동결 열(칸의 동결 평균·BE·프레임·행동)은 동결 정책 **전부**를 쓰고, "3GPP 학습 − 동결" 짝만 두 쪽에 다 있는
학습 seed(= 3GPP 학습 seed)로 짓는다 — 동결에만 있는 seed가 있으면 `retrained.pairing`과 md 머리·statistics에 적는다(없으면 출력은 이 일반화
전과 같다). 절의 내용(결정 97 구조 그대로):
- 칸(판 × 시나리오 × 구간, 칸 종류는 동결 열과 같은 규칙): 알고리즘별 `rl_capture.comparison_block`(비율 칸 포착률, P1\\*·P2·P0 대비 차이 — 정책별
  자유도 4, 알고리즘 자유도 n − 1(3GPP 학습 seed 수), 공통 열 이원 부트스트랩, 칸 이름 머리 `71trt`)과 같은 칸의 동결 RL 평균(동결 정책 전부).
- 3GPP 학습 − 동결(같은 알고리즘, ms): 학습 seed 번호로 짝(같은 라운드 계획·탐색 seed·시뮬레이션 seed — 트래픽만 다름), 평가 seed 공통 열.
  짝별 t(자유도 4), 알고리즘 = 짝 평균 k개의 t(자유도 k − 1, k = 짝 수), 짝 차이의 이원 부트스트랩(칸 이름 머리 `71trt-frozen`). 판과 무관해
  시나리오 × 구간마다 한 번.
- BE 비용(P0 대비 %, ⚑)·프레임 완료 p95·PDB 30/10 ms·행동 분포(끔 비율·BE5·미방문·상위 항목 3) — 3GPP 학습과 동결을 나란히.
- 학습 기록(보고 전용, 결정 80): 학습 폴더의 `curve.csv` 10라운드 묶음 평균 보상·끔 비율, `validation.csv` 검증 라운드별 곡선과 마지막 검증 라운드의
  시나리오별 값(구간 p95·끔 비율·BE5·b·미방문·결정 67 대체) — RESULTS-rl-s3-2026-11-08 "학습 기록" 절의 표 방식. 파일 SHA를 싣는다.
audit(`--eval-retrained`)는 위 전부를 요약 코드·`rl_capture`·`eval_menu_rl_s3_trt`를 쓰지 않고 기록(입력 재생성·프레임·구간 p95)·결정 행·학습 CSV에서
다시 계산한다. 요약에 절이 있는데 폴더를 주지 않거나 그 반대면 FAIL.
"""
from __future__ import annotations

import argparse
import csv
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

FORMAT = 1
EXPERIMENT = "tr38838_capture"
DECISIONS = ["71", "102"]
CONTEXT_DECISIONS = ["28", "44", "47", "73", "97", "98", "106", "108", "109", "110", "111"]
SUMMARY_DIR = "summary"
SUMMARY_JSON = "generalization.json"
SUMMARY_MD = "generalization.md"
SUMMARY_CSV = "generalization.csv"
AUDIT_JSON = "generalization_audit.json"
#: 부트스트랩 난수 seed 칸 이름의 머리(결정 71) — 16000 B 요약의 `97|…`·`106|…`와 겹치지 않게.
BOOT_PREFIX = "71"
HEADER = "학습 16000 B 펼쳐 넣기 → 평가 3GPP Model 1(재학습 없음)"


def _jl(value):
    return json.loads(cs.canonical(value))


# ======================================================================
# 요약 — 자료 읽기
# ======================================================================
def et_sources(plan) -> list[str]:
    """RL·규칙 계획의 규칙 항목 출처(정해진 순서)."""
    from experiments import eval_menu_rl_s3_tr as et

    return et.rule_sources_of(plan["rule_items"])

def _phase_frame(result, label):
    """기록 하나의 (프레임 완료 p95, PDB 최악 STA, PDB 목표 충족 STA 비율, PDB 합산, 보조 PDB 최악 STA, 보조 목표 충족 STA 비율, 보조 합산)
    — label = 'whole' 또는 구간 이름. 주 PDB 30 ms = `pdb_*`, 보조 10 ms = `pdb_aux_*`(결정 109). 보조가 없는 기록(결정 109 이전)은 거부."""
    g = result["group_diagnostics"]
    if "pdb_aux_whole" not in g:
        raise ValueError("기록에 보조 PDB(pdb_aux_whole — 결정 109)가 없다: 결정 109 이전 기록(새 계획으로 다시 돈다)")
    if label == "whole":
        fc, pdb, aux = g.get("worst_sta_group_completion_p95_us"), g["pdb_whole"], g["pdb_aux_whole"]
    else:
        fc = ((g.get("frame_completion_by_phase") or {}).get(label) or {}).get("worst_sta_frame_completion_p95_us")
        pdb, aux = g["pdb_by_phase"][label], g["pdb_aux_by_phase"][label]
    return (fc, pdb["worst_sta_rate"], pdb["fraction_sta_meeting_target"], pdb["pooled_rate"],
            aux["worst_sta_rate"], aux["fraction_sta_meeting_target"], aux["pooled_rate"])


#: 프레임 값 이름 — `_phase_frame`의 순서. `pdb_*` = 주 PDB 30 ms(결정 102), `pdb_aux_*` = 보조 PDB 10 ms(결정 109).
FRAME_KEYS = ("frame_completion_p95_us", "pdb_worst_sta_rate", "pdb_fraction_sta_meeting_target", "pdb_pooled_rate",
              "pdb_aux_worst_sta_rate", "pdb_aux_fraction_sta_meeting_target", "pdb_aux_pooled_rate")


def check_s3_items(base_values, items_path) -> dict:
    """3GPP S3 상한 기록의 seed 값 = `s3_tr38838 summarize`의 `items.csv`(p95 seed 열·평균·관문 표시)인가. 다르면 ValueError."""
    from experiments import rl_capture as rc

    rows = list(csv.DictReader(Path(items_path).open(encoding="utf-8")))
    idx = {(r["variant"], r["policy"], r["scenario"], r["phase"]): r for r in rows}
    checked = 0
    for variant in rc.VARIANTS:
        for scenario in rc.ev.SCENARIOS:
            for policy in ("P0", "P1star", "P2"):
                src = base_values[(None if policy == "P0" else variant, policy, scenario)]
                for label in rc.phase_labels(scenario):
                    row = idx[(variant, policy, scenario, label)]
                    seeds = [rc._p95(src[s])[label] for s in rc.ev.EVAL_SEEDS]
                    if seeds != [float(row[f"p95_seed{s}_us"]) for s in rc.ev.EVAL_SEEDS] or \
                            mean(seeds) != float(row["p95_mean_us"]):
                        raise ValueError(f"S3 상한 items.csv와 기록이 다르다: {variant} {policy} {scenario} {label}")
                    checked += 1
    return dict(status="PASS", cells_checked=checked, items_sha256=cs.file_sha(items_path))


def side_16000(k15_dir=None, rl16=None, rule16=None) -> dict:
    """16000 B 같은 칸 값(읽기만) — {(판, 시나리오, 구간): dict(P0·P1*·P2 평균, 관문, 칸 종류, RL 포착률(알고리즘별), 규칙 포착률)}."""
    from experiments import eval_menu_rl_s3 as ev
    from experiments import rl_capture as rc

    out, sources = {}, {}
    if k15_dir is not None:
        path = ev.k15_paths(k15_dir)["items"]
        items = rc.load_items(path)
        sources["k15_items_sha256"] = cs.file_sha(path)
        for (variant, policy, scenario, phase), r in items.items():
            if phase == "whole" or policy not in ("P0", "P1star", "P2"):
                continue
            cell = out.setdefault((variant, scenario, phase), {})
            cell[f"{policy}_mean_us"] = float(r["p95_mean_us"])
            if policy == "P1star":
                cell["gate_met"] = r["gate_met"] == "true"
    if rl16 is not None:
        s = cs.read_json(rl16)
        sources["rl16_summary_sha256"] = cs.file_sha(rl16)
        for c in s["capture"]:
            cell = out.setdefault((c["variant"], c["scenario"], c["phase"]), {})
            cell["kind"] = c["kind"]
            cell["rl_capture_pct"] = {a: (b.get("capture") or {}).get("mean") for a, b in c["algos"].items()}
            cell["rl_mean_us"] = {a: mean(p["rl_mean_us"] for p in b["policies"].values()) for a, b in c["algos"].items()
                                  if b.get("policies")}
    if rule16 is not None:
        s = cs.read_json(rule16)
        sources["rule16_summary_sha256"] = cs.file_sha(rule16)
        for c in s["cells"]:
            cell = out.setdefault((c["variant"], c["scenario"], c["phase"]), {})
            r = c.get("rule") or {}
            cell["rule_capture_pct"] = r.get("capture_pct")
            cell["rule_mean_us"] = r.get("mean_us")
    return dict(values=out, sources=sources)


# ======================================================================
# 요약 — 표 계산(식은 rl_capture·rl_rule_capture의 함수)
# ======================================================================
def _rule_block(rc, p1, p2, ru, ratio) -> dict:
    blk = dict(mean_us=mean(ru), minus_p2=rc.t_interval([a - b for a, b in zip(ru, p2)], 4),
               minus_p1star=rc.t_interval([a - b for a, b in zip(ru, p1)], 4))
    if ratio:
        blk.update(capture_pct=rc.capture_pct(p1, p2, ru), capture_eval_interval=rc.capture_eval_interval(p1, p2, ru),
                   numerator_us=rc.t_interval([a - b for a, b in zip(p1, ru)], 4))
    return blk


def capture_cells(plan, base, rl, rule, side, schedules, *, reps) -> list[dict]:
    """판 × 시나리오 × 구간 칸."""
    from experiments import rl_capture as rc

    groups = rc.policy_groups(plan)
    cells = []
    for variant in rc.VARIANTS:
        for scenario in rc.ev.SCENARIOS:
            p0r, p1r, p2r = (base[(None, "P0", scenario)], base[(variant, "P1star", scenario)],
                             base[(variant, "P2", scenario)])
            for k, label in enumerate(rc.phase_labels(scenario)):
                p0, p1, p2 = (rc._col(r, rc._p95, label) for r in (p0r, p1r, p2r))
                met, rel_pct, delta = rc.gate_met(p1, p2)
                den = mean(a - b for a, b in zip(p1, p2))
                ratio = met and den > 0
                reason = None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met")
                rl_by_algo = {algo: {p["name"]: rc._col(rl[(p["name"], scenario)], rc._p95, label) for p in pols}
                              for algo, pols in groups.items()}
                algos = {}
                for algo, rl_by in rl_by_algo.items():
                    if not all(rc._complete(v) for v in rl_by.values()):
                        algos[algo] = dict(incomplete=True)
                        continue
                    b = rc.comparison_block(rl_by, {"P1star": p1, "P2": p2, "P0": p0},
                                            key=f"{BOOT_PREFIX}|{variant}|{scenario}|{label}|{algo}", reps=reps, ratio=ratio)
                    b["rl_mean_us"] = mean(v["rl_mean_us"] for v in b["policies"].values())
                    algos[algo] = b
                rules = {}
                for source in et_sources(plan):
                    ru = rc._col(rule[(source, variant, scenario)], rc._p95, label)
                    if not rc._complete(ru):
                        rules[source] = dict(incomplete=True)
                        continue
                    blk = _rule_block(rc, p1, p2, ru, ratio)
                    blk["rl_minus_rule"] = {}
                    for algo, rl_by in rl_by_algo.items():
                        if all(rc._complete(v) for v in rl_by.values()):
                            blk["rl_minus_rule"][algo] = rc.comparison_block(
                                rl_by, {"rule": ru}, key=f"{BOOT_PREFIX}rule|{source}|{variant}|{scenario}|{label}|{algo}",
                                reps=reps, ratio=False)
                    rules[source] = dict(blk, rule_us=ru)
                cells.append(dict(
                    variant=variant, scenario=scenario, phase=label, composition=rc.ev.PHASE_COMPOSITIONS[scenario][k],
                    p1star_item=schedules[variant][scenario]["P1star"][k], p2_item=schedules[variant][scenario]["P2"][k],
                    p0_us=p0, p1star_us=p1, p2_us=p2, p0_mean_us=mean(p0), p1star_mean_us=mean(p1), p2_mean_us=mean(p2),
                    denominator=dict(mean_us=den, paired=delta, relative_pct=rel_pct, gate_met=met),
                    kind="ratio" if ratio else "ms", ms_reason=reason, algos=algos, rules=rules,
                    spread16000=side.get((variant, scenario, label))))
    return cells


def be_cells(plan, base, rl, rule) -> list[dict]:
    """BE 비용(결정 44·47) — P0 대비 BE 성공 바이트 %(평균끼리), ⚑ = 10 % 이상 감소. RL은 정책별 %와 알고리즘 평균 %."""
    from experiments import rl_capture as rc

    groups = rc.policy_groups(plan)
    out = []
    for variant in rc.VARIANTS:
        for scenario in rc.ev.SCENARIOS:
            for label in rc.phase_labels(scenario) + ["whole"]:
                p0 = rc._col(base[(None, "P0", scenario)], rc._be, label)
                refs = {p: rc._pct_vs(rc._col(base[(variant, p, scenario)], rc._be, label), p0) for p in ("P1star", "P2")}
                algos = {}
                for algo, pols in groups.items():
                    per = {p["name"]: rc._pct_vs(rc._col(rl[(p["name"], scenario)], rc._be, label), p0) for p in pols}
                    m_ = None if None in per.values() else mean(per.values())
                    algos[algo] = dict(policies=per, mean_pct=m_, flag=m_ is not None and m_ <= rc.BE_FLAG_PCT)
                rules = {}
                for source in et_sources(plan):
                    pct = rc._pct_vs(rc._col(rule[(source, variant, scenario)], rc._be, label), p0)
                    rules[source] = dict(pct=pct, flag=pct is not None and pct <= rc.BE_FLAG_PCT)
                out.append(dict(variant=variant, scenario=scenario, phase=label, p0_mean_bytes=mean(p0),
                                reference_pct_vs_p0=refs,
                                reference_flag={p: v is not None and v <= rc.BE_FLAG_PCT for p, v in refs.items()},
                                algos=algos, rules=rules))
    return out


def _frame_stats(results_by_seed_list) -> dict:
    """여러 실행(정책 × seed)의 프레임 값 평균 — 하나라도 None이면 그 값은 None(없는 seed 수를 함께)."""
    cols = list(zip(*results_by_seed_list))
    out = {}
    for k, col in zip(FRAME_KEYS, cols):
        out[k] = None if any(x is None for x in col) else mean(col)
        out[k + "_missing"] = sum(x is None for x in col)
    return out


def frame_cells(plan, base, rl, rule) -> list[dict]:
    """프레임 완료 p95(결정 73)·PDB 만족률(결정 109, 주 30 ms·보조 10 ms) — 판 × 시나리오 × (전체 + 구간): P0·P1*·P2·RL(알고리즘별
    정책 n × seed 5)·규칙(출처별)."""
    from experiments import rl_capture as rc

    groups = rc.policy_groups(plan)
    seeds = rc.ev.EVAL_SEEDS
    out = []
    for variant in rc.VARIANTS:
        for scenario in rc.ev.SCENARIOS:
            for label in ["whole"] + rc.phase_labels(scenario):
                row = dict(variant=variant, scenario=scenario, phase=label)
                for p in ("P0", "P1star", "P2"):
                    src = base[(None if p == "P0" else variant, p, scenario)]
                    row[p] = _frame_stats([_phase_frame(src[s], label) for s in seeds])
                row["rl"] = {algo: _frame_stats([_phase_frame(rl[(p["name"], scenario)][s], label) for p in pols
                                                 for s in seeds]) for algo, pols in groups.items()}
                row["rules"] = {source: _frame_stats([_phase_frame(rule[(source, variant, scenario)][s], label)
                                                      for s in seeds]) for source in et_sources(plan)}
                out.append(row)
    return out


# ======================================================================
# summarize
# ======================================================================
def load_inputs(s3tr_plan, s3tr_output, eval_out, *, crosscheck_path=None, skip_crosscheck=None, s3tr_items=None):
    """세 묶음(3GPP S3 상한·RL·규칙)을 읽고 서로 같은 실험인지 맞댄다(트래픽·계획 SHA·관문·교차 확인)."""
    from experiments import eval_menu_rl_s3 as ev
    from experiments import eval_menu_rl_s3_tr as et
    from experiments import s3_tr38838 as st

    splan, eplan, _, evals = st.load_all(s3tr_plan, s3tr_output)
    base = st.variant_results(splan, eplan, evals)
    items_check = check_s3_items(base, s3tr_items or Path(s3tr_output) / st.SUMMARY_DIR / "items.csv")
    eval_out = Path(eval_out)
    plan = et.load_plan(eval_out / ev.PLAN_JSON)
    rc_train_seed_count(plan)  # 결정 61·118: 알고리즘마다 같은 학습 seed n개(섞이면 거부)
    b = plan["baselines"]["s3_tr38838"]
    if (b["plan_sha"], b["eval_plan_sha"]) != (st.plan_sha(splan), st.eval_plan_sha(eplan)):
        raise ValueError("RL·규칙 계획이 고정한 3GPP S3 상한(계획·평가 계획 SHA)이 지금 읽은 것과 다르다")
    if plan["eval_traffic"] != splan["traffic"]:
        raise ValueError("RL·규칙 평가 트래픽 ≠ 3GPP S3 상한 트래픽(섞임)")
    if not ev.gate_passed(eval_out / ev.COMPAT_JSON, plan, eval_out):
        raise ValueError("RL·규칙 관문 compat PASS가 아니다")
    if skip_crosscheck:
        cross = dict(status="SKIPPED", reason=skip_crosscheck)
    else:
        c = cs.read_json(crosscheck_path or eval_out / ev.CROSSCHECK_JSON)
        if c.get("status") != "PASS" or c.get("plan_sha") != et.plan_sha(plan) or \
                sorted(r["task_id"] for r in c["rows"]) != sorted(plan["subsets"]["cpython-crosscheck"]):
            raise ValueError("RL 교차 확인 보고가 이 계획의 PASS가 아니다")
        cross = dict(status="PASS", checked_utc=c.get("checked_utc"))
    recs = et.load_records(plan, eval_out, plan["subsets"]["evaluation"] + plan["subsets"]["rule"])
    rl, rule = {}, {}
    for rec in recs.values():
        t = rec["task"]
        if t["group"] == "evaluation":
            rl.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = rec["result"]
        else:
            rule.setdefault((t["rule_item_source"], t["variant"], t["scenario"]), {})[t["seed"]] = rec["result"]
    return dict(splan=splan, eplan=eplan, evals=evals, base=base, plan=plan, rl=rl, rule=rule, items_check=items_check,
                crosscheck=cross, records={tid: r["result_sha"] for tid, r in sorted(recs.items())},
                s3_records={tid: r["result_sha"] for tid, r in sorted(evals.items())})


def rc_train_seed_count(plan) -> int:
    from experiments import rl_capture as rc

    return rc.train_seed_count(plan)


def rule_item_flags(plan) -> dict:
    """규칙 항목(출처 × 판)의 결정 111 표시 — fixed_item(낮은 수 = 높은 수 → "규칙 = 고정 항목"), decision106_shape(낮은 수 켬·높은 수 끔),
    vo12_items_differ(VO12 두 조성 항목이 달라 VO12·BE12 항목을 씀 — 3GPP 출처, 메뉴 v3 계획은 spread16000 출처도 그 키를 싣는다;
    13 µs 계획의 spread16000 항목은 키가 없어 False)."""
    from experiments import eval_menu_rl_s3_tr as et

    return {src: {v: dict(fixed_item=et.rule_is_fixed(it), decision106_shape=et.is_decision106_shape(it),
                          vo12_items_differ=bool(it.get("vo12_items_differ", False)))
                  for v, it in plan["rule_items"][src].items()} for src in et_sources(plan)}


def pdb_spec(plan) -> dict:
    """요약에 싣는 PDB 기술 — 계획의 평가 트래픽 파라미터에서(주 30 ms·보조 10 ms·목표)."""
    params = plan["eval_traffic"]["params"]
    return dict(primary_us=params["pdb_us"], aux_us=params["pdb_aux_us"], target=params["pdb_target"],
                primary="TR 38.838 Table 5.5.2.1-1 default (decision 102)",
                aux="Table 5.5.2.1-1 optional value 10 ms, same definition, same runs (decision 109)",
                definition="decision 109")


def build_summary(x, side, *, reps) -> dict:
    from experiments import rl_capture as rc
    from experiments import s3_tr38838 as st

    plan = x["plan"]
    n = rc.train_seed_count(plan)
    schedules = st.schedules_by_variant(x["eplan"]["selection"])
    return _jl(dict(
        format=FORMAT, experiment=EXPERIMENT, decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS, header=HEADER,
        judgement="none — tables only (decision 71: additional validation; interpretation: author)",
        training_traffic=plan["training_traffic"], eval_traffic=plan["eval_traffic"],
        s3tr=dict(plan_sha=st.plan_sha(x["splan"]), eval_plan_sha=st.eval_plan_sha(x["eplan"]), records=x["s3_records"],
                  items_check=x["items_check"]),
        eval=dict(plan_sha=rc.ev.plan_sha(plan), records=x["records"], crosscheck=x["crosscheck"],
                  rule_item_sources=et_sources(plan), rule_items=plan["rule_items"], rule_item_flags=rule_item_flags(plan),
                  policies=[dict(name=p["name"], algo=p["algo"], train_seed=p["train_seed"],
                                 checkpoint_sha256=p["checkpoint_sha256"]) for p in plan["policies"]]),
        spread16000_sources=side["sources"], schedules=schedules,
        statistics=dict(capture="rl_capture.capture_pct (ratio of means over eval seeds 19-23)",
                        cells="decision 97: ratio iff denominator > 0 and decision-28 gate met (rl_capture.gate_met), else ms",
                        rl=f"rl_capture.comparison_block (per policy df 4, per algorithm df {n - 1}, two-way bootstrap with "
                           "common columns)",
                        rule="rl_rule_capture structure: capture + delta interval (ratio cells), rule - P2 / rule - P1* (df 4); "
                             "RL - rule = comparison_block(refs={'rule'})",
                        be="pct vs P0 of BE success bytes (ratio of means), flag <= -10 % (decisions 44, 47)",
                        frames="frame completion p95 (whole/phase) and PDB satisfaction (decision 109; pdb_* = primary "
                               "30 ms, pdb_aux_* = auxiliary 10 ms) means over runs; None if any run lacks the value (VO "
                               "drops -> frame completion None)",
                        pdb=pdb_spec(plan),
                        bootstrap_reps=reps, boot_prefix=BOOT_PREFIX),
        cells=capture_cells(plan, x["base"], x["rl"], x["rule"], side["values"], schedules, reps=reps),
        be_cost=be_cells(plan, x["base"], x["rl"], x["rule"]),
        frames=frame_cells(plan, x["base"], x["rl"], x["rule"])))


def _ms(us, d=2):
    return "—" if us is None else f"{us / 1000:.{d}f}"


def _pct(x, d=1):
    return "—" if x is None else f"{x:+.{d}f} %"


def _rate(x):
    return "—" if x is None else f"{100 * x:.2f} %"


def markdown(s) -> str:
    lines = [f"# 응용 모델 일반화 — {s['header']} (판정 없음)", "",
             f"평가 트래픽 `{s['eval_traffic']['name']}`(TR 수치 TR 38.838 V17.0.0 원문과 대조함), 규칙 항목 출처 {s['eval']['rule_item_sources'] or '없음'}"
             f"(결정 108), RL 관측 상수 = 체크포인트 값 그대로(결정 110). PDB 만족률은 결정 109 정의 — 주 PDB "
             f"{s['statistics']['pdb']['primary_us'] / 1000:g} ms(결정 102), 보조 {s['statistics']['pdb']['aux_us'] / 1000:g} ms"
             f"(결정 109), 목표 {100 * s['statistics']['pdb']['target']:g} %.", ""]
    lines += _rule_lines(s)
    for variant in ("beguard", "original"):
        lines += [f"## {'BE 보호 판(주)' if variant == 'beguard' else '원래 판(보조)'}", "",
                  "| 시나리오 | 구간 | P0 | P1\\* | P2 | 분모(관문) | 칸 | TabQ | DQN | " +
                  " | ".join(f"규칙 {x}" for x in s["eval"]["rule_item_sources"]) + " | 16000 B P1\\*/P2 · RL 포착 |",
                  "|---|---|---|---|---|---|---|---|---|" + "---|" * len(s["eval"]["rule_item_sources"]) + "---|"]
        for c in s["cells"]:
            if c["variant"] != variant:
                continue
            den = c["denominator"]

            def rlcell(algo):
                b = c["algos"].get(algo) or {}
                if b.get("incomplete") or not b:
                    return "—"
                if c["kind"] == "ratio" and b.get("capture"):
                    return f"{b['capture']['mean']:.0f} %"
                return f"{_ms(b['rl_mean_us'])} ms"

            def rulecell(src):
                r = c["rules"].get(src) or {}
                if r.get("incomplete") or not r:
                    return "—"
                return f"{r['capture_pct']:.0f} %" if c["kind"] == "ratio" and r.get("capture_pct") is not None \
                    else f"{_ms(r['mean_us'])} ms"

            side = c["spread16000"] or {}
            side_txt = "—" if not side else (f"{_ms(side.get('P1star_mean_us'))}/{_ms(side.get('P2_mean_us'))} · "
                                             + ", ".join(f"{a} {v:.0f} %" for a, v in (side.get("rl_capture_pct") or {}).items()
                                                         if v is not None))
            lines.append(f"| {c['scenario']} | {c['phase']} | {_ms(c['p0_mean_us'])} | {_ms(c['p1star_mean_us'])} | "
                         f"{_ms(c['p2_mean_us'])} | {_ms(den['mean_us'])} ({'충족' if den['gate_met'] else '미충족'}) | "
                         f"{c['kind']} | {rlcell('tabq')} | {rlcell('dqn')} | "
                         + "".join(f"{rulecell(x)} | " for x in s["eval"]["rule_item_sources"]) + f"{side_txt} |")
        lines += ["", "BE 비용(P0 대비, ⚑ = 10 % 이상 감소):", "",
                  "| 시나리오 | 구간 | P1\\* | P2 | TabQ | DQN | " + " | ".join(f"규칙 {x}" for x in s["eval"]["rule_item_sources"]) + " |",
                  "|---|---|---|---|---|---|" + "---|" * len(s["eval"]["rule_item_sources"])]
        for b in s["be_cost"]:
            if b["variant"] != variant:
                continue
            flag = lambda f: " ⚑" if f else ""  # noqa: E731
            lines.append(f"| {b['scenario']} | {b['phase']} | {_pct(b['reference_pct_vs_p0']['P1star'])}"
                         f"{flag(b['reference_flag']['P1star'])} | {_pct(b['reference_pct_vs_p0']['P2'])}"
                         f"{flag(b['reference_flag']['P2'])} | "
                         + " | ".join(f"{_pct(b['algos'][a]['mean_pct'])}{flag(b['algos'][a]['flag'])}" for a in ("tabq", "dqn")
                                      if a in b["algos"])
                         + " | " + "".join(f"{_pct(b['rules'][x]['pct'])}{flag(b['rules'][x]['flag'])} | "
                                           for x in s["eval"]["rule_item_sources"]))
        lines += ["", "프레임 완료 p95(ms)·PDB 최악 STA 만족률 — **주 PDB 30 ms**(결정 102), 전체 [1, 18) s:", "",
                  "| 시나리오 | P0 | P1\\* | P2 | TabQ | DQN | " + " | ".join(f"규칙 {x}" for x in s["eval"]["rule_item_sources"]) + " |",
                  "|---|---|---|---|---|---|" + "---|" * len(s["eval"]["rule_item_sources"])]
        for f in s["frames"]:
            if f["variant"] != variant or f["phase"] != "whole":
                continue

            def fc(v):
                return f"{_ms(v['frame_completion_p95_us'])} / {_rate(v['pdb_worst_sta_rate'])}"

            lines.append(f"| {f['scenario']} | {fc(f['P0'])} | {fc(f['P1star'])} | {fc(f['P2'])} | "
                         + " | ".join(fc(f["rl"][a]) for a in ("tabq", "dqn") if a in f["rl"]) + " | "
                         + "".join(f"{fc(f['rules'][x])} | " for x in s["eval"]["rule_item_sources"]))
        for prefix, title in (("pdb", "**주 PDB 30 ms**(결정 102)"), ("pdb_aux", "**보조(PDB 10 ms, 결정 109)**")):
            lines += ["", f"PDB 만족률 {title} — 최악 STA / 목표 충족 STA 비율 / 합산, 전체·구간:", "",
                      "| 시나리오 | 구간 | P0 | P1\\* | P2 | TabQ | DQN | "
                      + " | ".join(f"규칙 {x}" for x in s["eval"]["rule_item_sources"]) + " |",
                      "|---|---|---|---|---|---|---|" + "---|" * len(s["eval"]["rule_item_sources"])]
            for f in s["frames"]:
                if f["variant"] != variant:
                    continue

                def pc(v, prefix=prefix):
                    return (f"{_rate(v[prefix + '_worst_sta_rate'])} / {_rate(v[prefix + '_fraction_sta_meeting_target'])}"
                            f" / {_rate(v[prefix + '_pooled_rate'])}")

                lines.append(f"| {f['scenario']} | {f['phase']} | {pc(f['P0'])} | {pc(f['P1star'])} | {pc(f['P2'])} | "
                             + " | ".join(pc(f["rl"][a]) for a in ("tabq", "dqn") if a in f["rl"]) + " | "
                             + "".join(f"{pc(f['rules'][x])} | " for x in s["eval"]["rule_item_sources"]))
        lines.append("")
    return "\n".join(lines) + "\n"


def _rule_lines(s) -> list[str]:
    """규칙 항목(출처 × 판)과 결정 111 표시 — "규칙 = 고정 항목" 등."""
    lines = []
    for src in s["eval"]["rule_item_sources"]:
        for v, it in s["eval"]["rule_items"][src].items():
            fl = s["eval"]["rule_item_flags"][src][v]
            notes = []
            if fl["fixed_item"]:
                notes.append("**규칙 = 고정 항목**(결정 111)")
            elif not fl["decision106_shape"]:
                notes.append("결정 106의 끔/켬 배치가 아님(결정 111)")
            if fl["vo12_items_differ"]:
                notes.append("VO12 두 조성 항목이 달라 VO12·BE12 항목(결정 111)")
            lines.append(f"- 규칙 {src}/{v}: 활성 < 8 → `{it['on_label']}`, ≥ 8 → `{it['off_label']}`"
                         + (f" — {'; '.join(notes)}" if notes else ""))
    return lines + ([""] if lines else [])


CSV_COLUMNS = ("variant", "scenario", "phase", "kind", "p0_mean_us", "p1star_mean_us", "p2_mean_us", "denominator_mean_us",
               "gate_met", "row", "algo_or_source", "value_mean", "value_low", "value_high", "s16_p1star_mean_us",
               "s16_p2_mean_us", "s16_gate_met", "s16_value", "pdb_us", "rule_fixed_item")


def csv_rows(s) -> list[dict]:
    rows = []
    for c in s["cells"]:
        head = dict(variant=c["variant"], scenario=c["scenario"], phase=c["phase"], kind=c["kind"],
                    p0_mean_us=c["p0_mean_us"], p1star_mean_us=c["p1star_mean_us"], p2_mean_us=c["p2_mean_us"],
                    denominator_mean_us=c["denominator"]["mean_us"], gate_met=c["denominator"]["gate_met"])
        side = c["spread16000"] or {}
        head.update(s16_p1star_mean_us=side.get("P1star_mean_us"), s16_p2_mean_us=side.get("P2_mean_us"),
                    s16_gate_met=side.get("gate_met"))
        for algo, b in c["algos"].items():
            if b.get("incomplete"):
                continue
            if c["kind"] == "ratio" and b.get("capture"):
                iv = b["capture"]
                rows.append(dict(head, row="rl_capture_pct", algo_or_source=algo, value_mean=iv["mean"], value_low=iv["low"],
                                 value_high=iv["high"], s16_value=(side.get("rl_capture_pct") or {}).get(algo)))
            rows.append(dict(head, row="rl_mean_us", algo_or_source=algo, value_mean=b["rl_mean_us"],
                             s16_value=(side.get("rl_mean_us") or {}).get(algo)))
        for src, r in c["rules"].items():
            if r.get("incomplete"):
                continue
            if r.get("capture_pct") is not None:
                iv = r["capture_eval_interval"]
                rows.append(dict(head, row="rule_capture_pct", algo_or_source=src, value_mean=r["capture_pct"],
                                 value_low=iv["low"], value_high=iv["high"], s16_value=side.get("rule_capture_pct")))
            rows.append(dict(head, row="rule_mean_us", algo_or_source=src, value_mean=r["mean_us"],
                             s16_value=side.get("rule_mean_us")))
            for algo, b in r["rl_minus_rule"].items():
                iv = (b.get("diffs") or {}).get("rule")
                if iv:
                    rows.append(dict(head, row="rl_minus_rule_us", algo_or_source=f"{src}|{algo}", value_mean=iv["mean"],
                                     value_low=iv["low"], value_high=iv["high"]))
    # 프레임 행(결정 73·109): row = 값 이름(`FRAME_KEYS`), algo_or_source = P0·P1star·P2·tabq·dqn·rule|<출처>, pdb_us = 그 PDB 값
    # (프레임 완료는 빈칸). `pdb_aux_*` 행이 보조(PDB 10 ms, 결정 109), `pdb_*` 행이 주 PDB 30 ms.
    spec = s["statistics"]["pdb"]
    flags = s["eval"]["rule_item_flags"]
    for f in s["frames"]:
        head = dict(variant=f["variant"], scenario=f["scenario"], phase=f["phase"])
        whos = [(p, f[p], None) for p in ("P0", "P1star", "P2")] + [(a, v, None) for a, v in f["rl"].items()] + \
            [(f"rule|{x}", v, flags[x][f["variant"]]["fixed_item"]) for x, v in f["rules"].items()]
        for who, vals, fixed in whos:
            for k in FRAME_KEYS:
                pdb_us = spec["aux_us"] if k.startswith("pdb_aux_") else spec["primary_us"] if k.startswith("pdb_") else None
                rows.append(dict(head, row=k, algo_or_source=who, value_mean=vals[k], pdb_us=pdb_us, rule_fixed_item=fixed))
    return rows


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, bool):
        return "true" if x else "false"
    return repr(x) if isinstance(x, float) else str(x)


def csv_text(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in CSV_COLUMNS])
    return buf.getvalue()


# ======================================================================
# RL(3GPP 학습) — 결정 112, `--eval-retrained` (선택 입력: 주지 않으면 요약은 이 절이 생기기 전과 같다)
# ======================================================================
#: 머리(결정 112) — 동결 정책(학습 16000 B) 옆에 싣는 열.
RETRAINED_HEADER = "RL(3GPP 학습): 학습 3GPP Model 1 → 평가 3GPP Model 1(결정 112)"
#: 부트스트랩 칸 이름의 머리 — 동결 열(`71|…`)·규칙(`71rule|…`)과 겹치지 않게.
BOOT_PREFIX_RETRAINED = "71trt"
BOOT_PREFIX_MINUS_FROZEN = "71trt-frozen"
#: 학습 보상 묶음 길이(라운드) — RESULTS-rl-s3-2026-11-08 "학습 기록"의 10라운드 묶음과 같다(보고 전용, 결정 80).
TRAINING_BLOCK_ROUNDS = 10
#: 행동 분포 표의 상위 항목 수(보고 전용 — 표 폭).
TOP_ITEMS = 3


def load_retrained(x, eval_retrained, *, crosscheck_path=None, skip_crosscheck=None) -> dict:
    """3GPP 학습 RL 평가 폴더(`eval_menu_rl_s3_trt`)를 읽고 동결 평가·3GPP S3 상한과 같은 실험인지 맞댄다.

    맞대는 것: 계획이 고정한 3GPP S3 상한(계획·평가 계획 SHA) = 지금 읽은 것, 평가 트래픽 = S3 상한·동결 평가의 것, 학습 트래픽(동결 =
    16000 B, 이것 = 3GPP), 관문 compat PASS, CPython 교차 확인 PASS(또는 생략 이유), 알고리즘마다 학습 seed 집합이 동결과 같음(짝)."""
    from experiments import eval_menu_rl_s3 as ev
    from experiments import eval_menu_rl_s3_trt as trt
    from experiments import rl_capture as rc
    from experiments import s3_tr38838 as st

    out = Path(eval_retrained)
    plan = trt.load_plan(out / ev.PLAN_JSON)
    b = plan["baselines"]["s3_tr38838"]
    if (b["plan_sha"], b["eval_plan_sha"]) != (st.plan_sha(x["splan"]), st.eval_plan_sha(x["eplan"])):
        raise ValueError("3GPP 학습 RL 계획이 고정한 3GPP S3 상한(계획·평가 계획 SHA)이 지금 읽은 것과 다르다")
    if plan["eval_traffic"] != x["splan"]["traffic"] or plan["eval_traffic"] != x["plan"]["eval_traffic"]:
        raise ValueError("3GPP 학습 RL 평가 트래픽 ≠ 3GPP S3 상한·동결 평가 트래픽(섞임)")
    if x["plan"]["training_traffic"]["name"] != et_spread() or plan["training_traffic"]["name"] != trt.TRAINING_TRAFFIC:
        raise ValueError("학습 트래픽 표시가 다르다 — 동결 = 16000 B, --eval-retrained = 3GPP 학습이어야 한다(바꿔 넣지 않았나)")
    seeds_of = lambda pl: {a: [p["train_seed"] for p in v] for a, v in rc.policy_groups(pl).items()}  # noqa: E731
    fz, tt = seeds_of(x["plan"]), seeds_of(plan)
    if set(fz) != set(tt) or any(not set(tt[a]) <= set(fz[a]) for a in tt):
        raise ValueError(f"알고리즘별 3GPP 학습 seed가 동결 학습 seed의 부분집합이 아니다(짝을 지을 수 없다): 동결 {fz}, 3GPP 학습 {tt}")
    rc.train_seed_count(plan)  # 3GPP 학습 쪽도 알고리즘마다 같은 n(섞이면 거부)
    if not ev.gate_passed(out / ev.COMPAT_JSON, plan, out):
        raise ValueError("3GPP 학습 RL 관문 compat PASS가 아니다")
    if skip_crosscheck:
        cross = dict(status="SKIPPED", reason=skip_crosscheck)
    else:
        c = cs.read_json(crosscheck_path or out / ev.CROSSCHECK_JSON)
        if c.get("status") != "PASS" or c.get("plan_sha") != trt.plan_sha(plan) or \
                sorted(r["task_id"] for r in c["rows"]) != sorted(plan["subsets"]["cpython-crosscheck"]):
            raise ValueError("3GPP 학습 RL 교차 확인 보고가 이 계획의 PASS가 아니다")
        cross = dict(status="PASS", checked_utc=c.get("checked_utc"))
    recs = trt.load_records(plan, out, plan["subsets"]["evaluation"])
    rl = {}
    for rec in recs.values():
        t = rec["task"]
        rl.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = rec["result"]
    return dict(plan=plan, out=out, rl=rl, crosscheck=cross, records={tid: r["result_sha"] for tid, r in sorted(recs.items())},
                training=training_records(plan))


def et_spread() -> str:
    from experiments import eval_menu_rl_s3_tr as et

    return et.SPREAD


def _read_csv_rows(path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _num(text):
    return None if text in (None, "", "nan") else float(text)


def training_record(curve_rows, validation_rows) -> dict:
    """학습 기록 하나(보고 전용, 결정 80 — RESULTS-rl-s3 "학습 기록" 절의 표 방식): 학습 보상 10라운드 묶음 평균(라운드별 `mean_reward`의 평균),
    끔 비율 묶음 평균, 검증 곡선(라운드 × 시나리오: 결정당 평균 보상·구간 최악 p95 seed 평균 µs·끔 비율), 마지막 검증 라운드의 시나리오별 값
    (구간 p95 seed 평균, 끔 비율 전체·조성별, VO12·BE12 BE5 비율(그 창이 있는 seed만), b 평균, 미방문 결정 합, 결정 67 대체 창 합)."""
    rounds = [int(r["round"]) for r in curve_rows]
    blocks = []
    for start in range(1, (max(rounds) if rounds else 0) + 1, TRAINING_BLOCK_ROUNDS):
        sel = [r for r in curve_rows if start <= int(r["round"]) < start + TRAINING_BLOCK_ROUNDS]
        off = [_num(r.get("off_share")) for r in sel]
        blocks.append(dict(first=start, last=max(int(r["round"]) for r in sel), n=len(sel),
                           mean_reward=mean(float(r["mean_reward"]) for r in sel),
                           off_share=None if None in off or not off else mean(off)))
    phase_keys = ("phase1_worst_p95_us", "phase2_worst_p95_us", "phase3_worst_p95_us")

    def scen(rows):
        out = {}
        for name in sorted({r["scenario"] for r in rows}):
            sel = [r for r in rows if r["scenario"] == name]
            be5 = [float(r["be5_vo12_be12"]) for r in sel if int(r["n_vo12_be12"])]
            out[name] = dict(
                seeds=[int(r["seed"]) for r in sel], mean_reward=mean(float(r["mean_reward"]) for r in sel),
                phase_p95_us=[None if any(_num(r[k]) is None for r in sel) else mean(float(r[k]) for r in sel) for k in phase_keys],
                off_share=None if "off_share" not in sel[0] else mean(float(r["off_share"]) for r in sel),
                off_by_composition=None if "off_share" not in sel[0] else {
                    k[4:]: (None if any(_num(r[k]) is None for r in sel) else mean(float(r[k]) for r in sel))
                    for k in sel[0] if k.startswith("off_") and k != "off_share"},
                be5_vo12_be12=mean(be5) if be5 else None, b_mean=mean(float(r["b_mean"]) for r in sel),
                unseen=sum(int(r["unseen"]) for r in sel), imputed_windows=sum(int(r["imputed_windows"]) for r in sel))
        return out

    vrounds = sorted({int(r["round"]) for r in validation_rows})
    curve = [dict(round=v, scenarios={k: dict(mean_reward=w["mean_reward"], phase_p95_us=w["phase_p95_us"], off_share=w["off_share"])
                                      for k, w in scen([r for r in validation_rows if int(r["round"]) == v]).items()})
             for v in vrounds]
    last = vrounds[-1] if vrounds else None
    return dict(rounds=len(rounds), last_round=max(rounds) if rounds else None, reward_blocks=blocks,
                validation_rounds=vrounds, validation_curve=curve, validation_last_round=last,
                validation_last=scen([r for r in validation_rows if int(r["round"]) == last]) if last is not None else {})


def training_records(plan) -> dict:
    """정책마다 학습 폴더(체크포인트의 폴더)의 `curve.csv`·`validation.csv` → `training_record`. config.json SHA = 계획의 것, 파일 SHA를 싣는다."""
    from experiments import eval_menu_rl_s3 as ev

    out = {}
    for p in sorted(plan["policies"], key=lambda p: (p["algo"], p["train_seed"])):
        d = ev.resolve(p["checkpoint"]).parent
        if cs.file_sha(ev.resolve(p["config"])) != p["config_sha256"]:
            raise ValueError(f"{p['name']}: 학습 config.json이 계획의 SHA와 다르다")
        curve, val = d / "curve.csv", d / "validation.csv"
        out[p["name"]] = dict(algo=p["algo"], train_seed=p["train_seed"], dir=ev.rel(d), curve_sha256=cs.file_sha(curve),
                              validation_sha256=cs.file_sha(val),
                              **training_record(_read_csv_rows(curve), _read_csv_rows(val)))
    return out


def paired_minus_frozen(tt: dict, fz: dict, *, key: str, reps: int) -> dict:
    """같은 알고리즘의 3GPP 학습 − 동결(ms 차이, 결정 97 구조): 학습 seed 번호로 짝(같은 라운드 계획·탐색 seed·시뮬레이션 seed — 트래픽만 다름),
    평가 seed 19–23은 공통 열. 짝별 차이 D_j(e) = L_3GPP학습[j, e] − L_동결[j, e] → 짝별 t(자유도 4), 알고리즘 = 짝 평균 k개의 t(자유도 k − 1),
    이원 부트스트랩(행 = 짝, 열 = 평가 seed, 공통 열 — `rl_capture.bootstrap_two_way`에 0 열 기준을 주면 D의 재표집 평균)."""
    from experiments import rl_capture as rc

    seeds = sorted(tt)
    if seeds != sorted(fz):
        raise ValueError(f"짝 학습 seed가 다르다: {seeds} ≠ {sorted(fz)}")
    d = {s: [a - b for a, b in zip(tt[s], fz[s])] for s in seeds}
    pairs = {f"s{s}": rc.t_interval(d[s], 4) for s in seeds}
    boot = rc.bootstrap_two_way([d[s] for s in seeds], {"zero": [0.0] * len(d[seeds[0]])}, reps=reps, seed=rc.boot_seed(key),
                                ratio=None)
    return dict(train_seeds=seeds, retrained_mean_us=mean(mean(tt[s]) for s in seeds), frozen_mean_us=mean(mean(fz[s]) for s in seeds),
                pairs=pairs, diff=rc.t_interval([pairs[f"s{s}"]["mean"] for s in seeds], len(seeds) - 1) if len(seeds) >= 2 else None,
                bootstrap=dict(boot["diffs"]["zero"], reps=reps, key=key))


def _by_seed(groups, algo, rl, scenario, label, fn):
    from experiments import rl_capture as rc

    return {p["train_seed"]: rc._col(rl[(p["name"], scenario)], fn, label) for p in groups[algo]}


def retrained_cells(x, xr, *, reps) -> list[dict]:
    """판 × 시나리오 × 구간 칸(동결 열과 같은 칸 분류 — 결정 97): 3GPP 학습 RL의 알고리즘 블록(`rl_capture.comparison_block` — 포착률(비율 칸)·
    P1*·P2·P0 대비 차이, 정책별 자유도 4·알고리즘 자유도 n − 1·이원 부트스트랩)과 같은 칸의 동결 RL 평균(동결 정책 전부)."""
    from experiments import rl_capture as rc

    groups = rc.policy_groups(xr["plan"])
    frozen = rc.policy_groups(x["plan"])
    base = x["base"]
    cells = []
    for variant in rc.VARIANTS:
        for scenario in rc.ev.SCENARIOS:
            p0r, p1r, p2r = (base[(None, "P0", scenario)], base[(variant, "P1star", scenario)],
                             base[(variant, "P2", scenario)])
            for k, label in enumerate(rc.phase_labels(scenario)):
                p0, p1, p2 = (rc._col(r, rc._p95, label) for r in (p0r, p1r, p2r))
                met, _, _ = rc.gate_met(p1, p2)
                den = mean(a - b for a, b in zip(p1, p2))
                ratio = met and den > 0
                algos = {}
                for algo, pols in groups.items():
                    tt_by = {p["name"]: rc._col(xr["rl"][(p["name"], scenario)], rc._p95, label) for p in pols}
                    fz = [mean(rc._col(x["rl"][(p["name"], scenario)], rc._p95, label)) for p in frozen[algo]]
                    if not all(rc._complete(v) for v in tt_by.values()):
                        algos[algo] = dict(incomplete=True)
                        continue
                    blk = rc.comparison_block(tt_by, {"P1star": p1, "P2": p2, "P0": p0},
                                              key=f"{BOOT_PREFIX_RETRAINED}|{variant}|{scenario}|{label}|{algo}", reps=reps,
                                              ratio=ratio)
                    blk["rl_mean_us"] = mean(v["rl_mean_us"] for v in blk["policies"].values())
                    blk["frozen_mean_us"] = mean(fz)
                    algos[algo] = blk
                cells.append(dict(variant=variant, scenario=scenario, phase=label,
                                  composition=rc.ev.PHASE_COMPOSITIONS[scenario][k], kind="ratio" if ratio else "ms",
                                  p1star_mean_us=mean(p1), p2_mean_us=mean(p2), algos=algos))
    return cells


def minus_frozen_cells(x, xr, *, reps) -> list[dict]:
    """시나리오 × 구간: 같은 알고리즘의 3GPP 학습 − 동결(ms, `paired_minus_frozen`). 판과 무관(RL 기록만)이라 판마다 되풀이하지 않는다.
    짝 = 두 쪽에 다 있는 학습 seed(= 3GPP 학습 seed — `load_retrained`가 부분집합을 확인), 동결에만 있는 seed는 짝에서 뺀다(`pairing_info`)."""
    from experiments import rl_capture as rc

    groups, frozen = rc.policy_groups(xr["plan"]), rc.policy_groups(x["plan"])
    out = []
    for scenario in rc.ev.SCENARIOS:
        for label in rc.phase_labels(scenario):
            algos = {}
            for algo in groups:
                tt = _by_seed(groups, algo, xr["rl"], scenario, label, rc._p95)
                fz = {s: v for s, v in _by_seed(frozen, algo, x["rl"], scenario, label, rc._p95).items() if s in tt}
                if not all(rc._complete(v) for v in list(tt.values()) + list(fz.values())):
                    algos[algo] = dict(incomplete=True)
                    continue
                algos[algo] = paired_minus_frozen(tt, fz, key=f"{BOOT_PREFIX_MINUS_FROZEN}|{scenario}|{label}|{algo}", reps=reps)
            out.append(dict(scenario=scenario, phase=label, algos=algos))
    return out


def retrained_be(x, xr) -> list[dict]:
    """BE 비용(결정 44·47 — P0 대비 BE 성공 바이트 %, 평균끼리, ⚑ = 10 % 이상 감소): 시나리오 × (구간 + 전체), 알고리즘별 3GPP 학습과 동결."""
    from experiments import rl_capture as rc

    out = []
    for scenario in rc.ev.SCENARIOS:
        for label in rc.phase_labels(scenario) + ["whole"]:
            p0 = rc._col(x["base"][(None, "P0", scenario)], rc._be, label)
            row = dict(scenario=scenario, phase=label, p0_mean_bytes=mean(p0))
            for key, plan, rl in (("retrained", xr["plan"], xr["rl"]), ("frozen", x["plan"], x["rl"])):
                algos = {}
                for algo, pols in rc.policy_groups(plan).items():
                    per = {p["name"]: rc._pct_vs(rc._col(rl[(p["name"], scenario)], rc._be, label), p0) for p in pols}
                    m_ = None if None in per.values() else mean(per.values())
                    algos[algo] = dict(policies=per, mean_pct=m_, flag=m_ is not None and m_ <= rc.BE_FLAG_PCT)
                row[key] = algos
            out.append(row)
    return out


def retrained_frames(x, xr) -> list[dict]:
    """프레임 완료 p95(결정 73)·PDB 만족률(결정 109 — 주 30 ms·보조 10 ms): 시나리오 × (전체 + 구간), 알고리즘별 3GPP 학습과 동결(각자 정책 전부 × seed 5)."""
    from experiments import rl_capture as rc

    seeds = rc.ev.EVAL_SEEDS
    out = []
    for scenario in rc.ev.SCENARIOS:
        for label in ["whole"] + rc.phase_labels(scenario):
            row = dict(scenario=scenario, phase=label)
            for key, plan, rl in (("retrained", xr["plan"], xr["rl"]), ("frozen", x["plan"], x["rl"])):
                row[key] = {algo: _frame_stats([_phase_frame(rl[(p["name"], scenario)][s], label) for p in pols for s in seeds])
                            for algo, pols in rc.policy_groups(plan).items()}
            out.append(row)
    return out


def _actions(results) -> dict:
    """결정 요약(측정의 `decision_summary`, 같은 구간) 여러 개 → `rl_capture._action_agg` + 상위 항목."""
    from experiments import rl_capture as rc

    first = results[0][0]
    agg = rc._action_agg([res["decision_summary"][label] for res, label in results], first["item_names"], first["off_items"],
                         first["be5_items"])
    shares = agg["item_share"]
    top = sorted((k for k, v in shares.items() if v), key=lambda k: (-shares[k], first["item_names"].index(k)))[:TOP_ITEMS]
    return dict(decisions=agg["decisions"], chosen=agg["chosen"], off_share=agg["off_share"], be5_share=agg["be5_share"],
                unseen=agg["unseen"], item_counts=agg["item_counts"], top_items=[[k, shares[k]] for k in top])


def retrained_actions(x, xr) -> list[dict]:
    """행동 분포(결정 83 비고 — 끔 비율을 따로): 시나리오 × (구간 + 전체), 알고리즘별 3GPP 학습과 동결(각자 정책 전부 × seed 5의 결정 합)."""
    from experiments import rl_capture as rc

    seeds = rc.ev.EVAL_SEEDS
    out = []
    for scenario in rc.ev.SCENARIOS:
        for label in rc.phase_labels(scenario) + ["whole"]:
            row = dict(scenario=scenario, phase=label)
            for key, plan, rl in (("retrained", xr["plan"], xr["rl"]), ("frozen", x["plan"], x["rl"])):
                row[key] = {algo: _actions([(rl[(p["name"], scenario)][s], label) for p in pols for s in seeds])
                            for algo, pols in rc.policy_groups(plan).items()}
            out.append(row)
    return out


def pairing_info(frozen_plan, retrained_plan) -> dict | None:
    """3GPP 학습 − 동결 짝의 학습 seed(결정 118 (라)). 두 쪽 seed 집합이 같으면 None(출력은 이 일반화 전과 같다), 동결에만 있는 seed가 있으면
    {공유 seed, 동결에만 있는 seed, 두 쪽 seed, 문구} — 요약 JSON(`retrained.pairing`)·md 머리·statistics에 적는다."""
    from experiments import rl_capture as rc

    fz = {a: sorted(p["train_seed"] for p in v) for a, v in rc.policy_groups(frozen_plan).items()}
    tt = {a: sorted(p["train_seed"] for p in v) for a, v in rc.policy_groups(retrained_plan).items()}
    if fz == tt:
        return None
    return dict(shared_train_seeds={a: [s for s in tt[a] if s in fz[a]] for a in sorted(tt)},
                frozen_only_train_seeds={a: [s for s in fz[a] if s not in tt.get(a, [])] for a in sorted(fz)},
                frozen_train_seeds=fz, retrained_train_seeds=tt,
                note=("3GPP-trained minus frozen uses only the training seeds present in both (shared_train_seeds); the frozen "
                      "columns (cell frozen mean, BE, frames, actions) use every frozen policy"))


def _pairing_text_md(pairing) -> str:
    """md 머리의 짝 문구 — 짝 seed가 동결과 같으면 빈 문자열(이 일반화 전 문구 그대로)."""
    if not pairing:
        return ""
    shared = sorted({s for v in pairing["shared_train_seeds"].values() for s in v})
    only = sorted({s for v in pairing["frozen_only_train_seeds"].values() for s in v})
    return (f"**짝은 두 쪽에 다 있는 학습 seed {', '.join(map(str, shared))}만**(동결에만 있는 학습 seed "
            f"{', '.join(map(str, only))}은 짝에서 뺀다 — 동결 열은 동결 정책 전부). ")


def _seed_counts(r) -> tuple[int, int, int]:
    """(3GPP 학습 seed 수 nr, 짝 수 k, 동결 seed 수 nf) — 짝 정보가 없으면 셋이 같다."""
    from experiments import rl_capture as rc

    nr = rc.train_seed_count(r["policies"])
    pairing = r.get("pairing")
    if not pairing:
        return nr, nr, nr
    return (nr, len(next(iter(pairing["shared_train_seeds"].values()))),
            len(next(iter(pairing["frozen_train_seeds"].values()))))


def build_retrained(x, xr, *, reps) -> dict:
    p = xr["plan"]
    pairing = pairing_info(x["plan"], p)
    nr, k, _ = _seed_counts(dict(policies=p["policies"], pairing=pairing))
    minus_text = ("same algorithm, 3GPP-trained minus frozen (ms): paired by training seed number (same round plan, "
                  "exploration and simulation seeds; only the traffic differs), eval seeds common columns; per pair t df 4, "
                  f"per algorithm t df {k - 1} over the {k} pair means, two-way bootstrap of the paired differences (rows = pairs, "
                  "common columns), boot prefix " + BOOT_PREFIX_MINUS_FROZEN)
    if pairing is not None:
        minus_text += "; pairs = training seeds present in both (retrained.pairing), frozen-only seeds excluded"
    extra = {} if pairing is None else dict(pairing=pairing)
    return _jl(dict(
        header=RETRAINED_HEADER, decisions=["112"], plan_sha=_plan_sha(p), records=xr["records"], crosscheck=xr["crosscheck"],
        training_traffic=p["training_traffic"], eval_traffic=p["eval_traffic"],
        policies=[dict(name=q["name"], algo=q["algo"], train_seed=q["train_seed"], checkpoint_sha256=q["checkpoint_sha256"],
                       config_sha256=q["config_sha256"]) for q in p["policies"]],
        statistics=dict(
            cells="same cell kinds as the frozen columns (decision 97); rl_capture.comparison_block per algorithm (per policy df 4, "
                  f"per algorithm df {nr - 1}, two-way bootstrap with common columns), boot prefix " + BOOT_PREFIX_RETRAINED,
            minus_frozen=minus_text,
            be="pct vs P0 of BE success bytes (ratio of means), flag <= -10 % (decisions 44, 47)",
            frames="frame completion p95 and PDB satisfaction (decision 109: pdb_* = 30 ms, pdb_aux_* = 10 ms), means over runs",
            actions="decision_summary of the measure (items, off share, BE5 share, unseen) summed over policies x eval seeds",
            training=(f"report only (decision 80): curve.csv mean_reward in {TRAINING_BLOCK_ROUNDS}-round blocks, validation.csv "
                      "(seeds 24-28, 3GPP S3a/S3b) per validation round and the last validation round"),
            bootstrap_reps=reps),
        cells=retrained_cells(x, xr, reps=reps), minus_frozen=minus_frozen_cells(x, xr, reps=reps),
        be_cost=retrained_be(x, xr), frames=retrained_frames(x, xr), actions=retrained_actions(x, xr),
        training=xr["training"], **extra))


def _plan_sha(plan) -> str:
    from experiments import eval_menu_rl_s3 as ev

    return ev.plan_sha(plan)


def _iv(iv, scale=1000.0, d=2):
    return "—" if not iv else f"{iv['mean'] / scale:+.{d}f} [{iv['low'] / scale:+.{d}f}, {iv['high'] / scale:+.{d}f}]"


def markdown_retrained(r) -> str:
    """RL(3GPP 학습) 절의 표(판정 없음)."""
    nr, k, nf = _seed_counts(r)
    lines = [f"## {r['header']} (판정 없음)", "",
             "동결 RL(16000 B 학습) 열 옆에 같은 평가(3GPP S3a·S3b × seed 19–23)의 RL(3GPP 학습) 열. 칸 종류는 동결 열과 같다(결정 97 — 관문 미충족 칸은 ms). "
             f"괄호 = 알고리즘 t 구간(학습 seed {nr}, 자유도 {nr - 1}). 3GPP 학습 − 동결은 같은 알고리즘끼리 학습 seed 번호로 짝(평가 seed 공통 열). "
             + _pairing_text_md(r.get("pairing")) + f"교차 확인 {r['crosscheck']['status']}.", ""]
    for variant in ("beguard", "original"):
        lines += [f"### {'BE 보호 판(주)' if variant == 'beguard' else '원래 판(보조)'} — 구간 최악 VO STA p95", "",
                  "| 시나리오 | 구간 | 칸 | P1\\* | P2 | TabQ 동결 | TabQ 3GPP 학습 | TabQ 3GPP − P2 | DQN 동결 | DQN 3GPP 학습 | DQN 3GPP − P2 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for c in r["cells"]:
            if c["variant"] != variant:
                continue

            def cell(algo):
                b = c["algos"].get(algo) or {}
                if not b or b.get("incomplete"):
                    return "— | — | —"
                own = (f"{b['capture']['mean']:.0f} %" if c["kind"] == "ratio" and b.get("capture") else f"{_ms(b['rl_mean_us'])} ms")
                return f"{_ms(b['frozen_mean_us'])} ms | {own} | {_iv((b.get('diffs') or {}).get('P2'))}"

            lines.append(f"| {c['scenario']} | {c['phase']} | {c['kind']} | {_ms(c['p1star_mean_us'])} | {_ms(c['p2_mean_us'])} | "
                         f"{cell('tabq')} | {cell('dqn')} |")
        lines.append("")
    lines += [f"### 3GPP 학습 − 동결 (같은 알고리즘, ms — 짝 평균 [t 자유도 {k - 1}] · 부트스트랩 2.5–97.5 %)", "",
              "| 시나리오 | 구간 | TabQ | TabQ 부트스트랩 | DQN | DQN 부트스트랩 |", "|---|---|---|---|---|---|"]
    for m in r["minus_frozen"]:
        def mf(algo):
            b = m["algos"].get(algo) or {}
            if not b or b.get("incomplete"):
                return "— | —"
            bt = b["bootstrap"]
            return f"{_iv(b['diff'])} | [{bt['low'] / 1000:+.2f}, {bt['high'] / 1000:+.2f}]"
        lines.append(f"| {m['scenario']} | {m['phase']} | {mf('tabq')} | {mf('dqn')} |")
    pol_text = f"정책 {nr}" if nf == nr else f"정책 동결 {nf}·3GPP 학습 {nr}"
    lines += ["", f"### 행동 분포 ({pol_text} × seed 5의 결정 합 — 끔 비율 · 상위 항목)", "",
              "| 시나리오 | 구간 | TabQ 동결 | TabQ 3GPP 학습 | DQN 동결 | DQN 3GPP 학습 |", "|---|---|---|---|---|---|"]
    for a in r["actions"]:
        def act(v):
            if not v:
                return "—"
            top = ", ".join(f"{k} {100 * s_:.0f} %" for k, s_ in v["top_items"])
            off = "—" if v["off_share"] is None else f"{100 * v['off_share']:.0f} %"
            return f"끔 {off} · {top}"
        lines.append(f"| {a['scenario']} | {a['phase']} | {act(a['frozen'].get('tabq'))} | {act(a['retrained'].get('tabq'))} | "
                     f"{act(a['frozen'].get('dqn'))} | {act(a['retrained'].get('dqn'))} |")
    lines += ["", "### BE 비용 (P0 대비, ⚑ = 10 % 이상 감소)", "",
              "| 시나리오 | 구간 | TabQ 동결 | TabQ 3GPP 학습 | DQN 동결 | DQN 3GPP 학습 |", "|---|---|---|---|---|---|"]
    flag = lambda v: " ⚑" if v.get("flag") else ""  # noqa: E731
    for b in r["be_cost"]:
        lines.append(f"| {b['scenario']} | {b['phase']} | "
                     + " | ".join(f"{_pct(b[k][a]['mean_pct'])}{flag(b[k][a])}" for a in ("tabq", "dqn") for k in ("frozen", "retrained")
                                  if a in b[k]) + " |")
    lines += ["", "### 프레임 완료 p95 · PDB 최악 STA 만족률(주 30 ms / 보조 10 ms)", "",
              "| 시나리오 | 구간 | TabQ 동결 | TabQ 3GPP 학습 | DQN 동결 | DQN 3GPP 학습 |", "|---|---|---|---|---|---|"]
    for f in r["frames"]:
        def fr(v):
            return "—" if not v else (f"{_ms(v['frame_completion_p95_us'])} ms / {_rate(v['pdb_worst_sta_rate'])} / "
                                      f"{_rate(v['pdb_aux_worst_sta_rate'])}")
        lines.append(f"| {f['scenario']} | {f['phase']} | "
                     + " | ".join(fr(f[k].get(a)) for a in ("tabq", "dqn") for k in ("frozen", "retrained")) + " |")
    lines += ["", "### 학습 기록 (보고 전용 — 결정 80, 검증 seed 24–28 · 3GPP S3a·S3b)", "",
              f"학습 보상(결정당 평균, {TRAINING_BLOCK_ROUNDS}라운드 묶음):", ""]
    names = list(r["training"])
    nblocks = max((len(t["reward_blocks"]) for t in r["training"].values()), default=0)
    if names:
        first = r["training"][names[0]]["reward_blocks"]
        lines += ["| 실행 | " + " | ".join(f"{b['first']}–{b['last']}" for b in first) + " |",
                  "|---|" + "---|" * nblocks]
        for n in names:
            lines.append(f"| {n} | " + " | ".join(f"{b['mean_reward']:.2f}" for b in r["training"][n]["reward_blocks"]) + " |")
        lines += ["", "마지막 검증 라운드(seed 평균):", "",
                  "| 실행 | 라운드 | S3a 구간 p95 (ms) | S3a 끔 | S3b 구간 p95 (ms) | S3b 끔 | BE5 · b |", "|---|---|---|---|---|---|---|"]
        for n in names:
            t = r["training"][n]
            last = t["validation_last"]

            def vp(sc):
                v = last.get(sc)
                if not v:
                    return "— | —"
                p95 = " / ".join("—" if x_ is None else f"{x_ / 1000:.1f}" for x_ in v["phase_p95_us"])
                off = "—" if v["off_share"] is None else f"{v['off_share']:.2f}"
                return f"{p95} | {off}"
            be5 = [v["be5_vo12_be12"] for v in last.values() if v["be5_vo12_be12"] is not None]
            bm = [v["b_mean"] for v in last.values()]
            lines.append(f"| {n} | {t['validation_last_round']} | {vp('S3a')} | {vp('S3b')} | "
                         f"{(mean(be5) if be5 else float('nan')):.2f} · {(mean(bm) if bm else float('nan')):.2f} |")
    return "\n".join(lines) + "\n"


def retrained_csv_rows(s) -> list[dict]:
    """RL(3GPP 학습) 행(같은 열 — `CSV_COLUMNS`): row = rl3gpp_capture_pct·rl3gpp_mean_us·rl3gpp_minus_p2_us·rl3gpp_minus_frozen_us, 프레임은
    algo_or_source = rl3gpp|<알고리즘>. 동결 행은 그대로(이 행들은 뒤에 붙는다)."""
    r = s["retrained"]
    rows = []
    for c in r["cells"]:
        head = dict(variant=c["variant"], scenario=c["scenario"], phase=c["phase"], kind=c["kind"],
                    p1star_mean_us=c["p1star_mean_us"], p2_mean_us=c["p2_mean_us"])
        for algo, b in c["algos"].items():
            if b.get("incomplete"):
                continue
            if c["kind"] == "ratio" and b.get("capture"):
                iv = b["capture"]
                rows.append(dict(head, row="rl3gpp_capture_pct", algo_or_source=algo, value_mean=iv["mean"], value_low=iv["low"],
                                 value_high=iv["high"]))
            rows.append(dict(head, row="rl3gpp_mean_us", algo_or_source=algo, value_mean=b["rl_mean_us"]))
            iv = (b.get("diffs") or {}).get("P2")
            if iv:
                rows.append(dict(head, row="rl3gpp_minus_p2_us", algo_or_source=algo, value_mean=iv["mean"], value_low=iv["low"],
                                 value_high=iv["high"]))
    for m in r["minus_frozen"]:
        for algo, b in m["algos"].items():
            if b.get("incomplete") or not b.get("diff"):
                continue
            rows.append(dict(scenario=m["scenario"], phase=m["phase"], row="rl3gpp_minus_frozen_us", algo_or_source=algo,
                             value_mean=b["diff"]["mean"], value_low=b["diff"]["low"], value_high=b["diff"]["high"]))
    spec = s["statistics"]["pdb"]
    for f in r["frames"]:
        for algo, vals in f["retrained"].items():
            for k in FRAME_KEYS:
                pdb_us = spec["aux_us"] if k.startswith("pdb_aux_") else spec["primary_us"] if k.startswith("pdb_") else None
                rows.append(dict(scenario=f["scenario"], phase=f["phase"], row=k, algo_or_source=f"rl3gpp|{algo}",
                                 value_mean=vals[k], pdb_us=pdb_us))
    return rows


def summarize(s3tr_plan, s3tr_output, eval_out, *, k15_dir=None, rl16=None, rule16=None, crosscheck_path=None,
              skip_crosscheck=None, reps=None, s3tr_items=None, summary_dir=None, eval_retrained=None,
              retrained_crosscheck=None, skip_retrained_crosscheck=None) -> dict:
    """응용 모델 일반화 요약 → `<eval_out>/summary/generalization.{json,md,csv}`. 판정 없음.

    `eval_retrained`(결정 112, 선택)를 주면 3GPP 학습 RL 평가 폴더를 읽어 `retrained` 절(칸·3GPP 학습 − 동결·BE·프레임·행동·학습 기록)을 더하고
    표(md)·CSV 끝에 붙인다. 주지 않으면 출력은 이 선택이 생기기 전과 같다."""
    from experiments import rl_capture as rc

    cs.require_cpython("summarize")
    x = load_inputs(s3tr_plan, s3tr_output, eval_out, crosscheck_path=crosscheck_path, skip_crosscheck=skip_crosscheck,
                    s3tr_items=s3tr_items)
    side = side_16000(k15_dir, rl16, rule16)
    side = dict(values=side["values"], sources=side["sources"])
    reps = rc.BOOTSTRAP_REPS if reps is None else reps
    value = build_summary(x, side, reps=reps)
    if eval_retrained is not None:
        xr = load_retrained(x, eval_retrained, crosscheck_path=retrained_crosscheck, skip_crosscheck=skip_retrained_crosscheck)
        value["retrained"] = build_retrained(x, xr, reps=reps)
    out = Path(summary_dir) if summary_dir else Path(eval_out) / SUMMARY_DIR
    out.mkdir(parents=True, exist_ok=True)
    cs.atomic_json(out / SUMMARY_JSON, value)
    md = markdown(value) + ("\n" + markdown_retrained(value["retrained"]) if "retrained" in value else "")
    (out / SUMMARY_MD).write_text(md, encoding="utf-8")
    rows = csv_rows(value) + (retrained_csv_rows(value) if "retrained" in value else [])
    (out / SUMMARY_CSV).write_text(csv_text(rows), encoding="utf-8")
    return value


# ======================================================================
# audit — 요약 코드·3GPP 모듈·rl_capture를 쓰지 않는 다시 계산
# ======================================================================
#: 감사 전용 t_{0.975} 표(요약 코드와 따로 적은 교과서 값, 소수 3자리) — 자유도 1–9 = 학습 seed 2–10과 평가 seed 5.
_Q_T = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def _q_mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def _q_ci(xs):
    xs = [float(x) for x in xs]
    n = len(xs)
    m_ = sum(xs) / n
    sd = math.sqrt(sum((x - m_) ** 2 for x in xs) / (n - 1))
    h = _Q_T[n - 1] * sd / math.sqrt(n)
    return m_, m_ - h, m_ + h


def _q_pct(values, q):
    xs = sorted(values)
    if not xs:
        return None
    rank = q / 100.0 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return float(xs[lo]) if lo == hi else float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo))


def _q_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _q_worst(per_sta):
    vals = [_q_pct(v, 95) for v in per_sta.values()]
    return None if not vals or None in vals else max(vals)


def regenerate_inputs(params: dict, seed: int, spans: dict) -> tuple[list[dict], list[dict]]:
    """계획에 실린 트래픽 파라미터만으로 3GPP 입력을 다시 만든다(감사용 독립 구현 — `tr38838_inputs`를 쓰지 않는다).

    스트림 = `random.Random(int(SHA-256("<seed>|traffic|<sta>")[:8], big))`(시뮬레이터 `derive_seed` 규칙). STA마다 활성 구간마다:
    위상 = randint(0, phase_max), 프레임 k마다 크기 = normalvariate(평균, 표준편차)를 [최소, 최대]에서 기각, floor(x + 0.5), [지터],
    도착 = 원점 + 위상 + 격자 이동 + (k × 10⁶ + fps // 2) // fps(+ 지터) — 구간 끝 이상이면 (뽑은 뒤) 버리고 다음 구간."""
    fps = params["fps"]
    mu = params["mean_frame_bytes"]
    sd = params["size_std_fraction"] * mu
    lo, hi = params["size_min_fraction"] * mu, params["size_max_fraction"] * mu
    split, phase_max, shift = params["split_bytes"], params["phase_max_us"], params["grid_shift_us"]
    jitter, j_sd, j_max = params["jitter"], params["jitter_std_us"], params["jitter_max_us"]
    records, frames = [], []
    for sta in sorted(spans):
        rng = random.Random(int.from_bytes(hashlib.sha256(f"{seed}|traffic|{sta}".encode()).digest()[:8], "big"))
        fid = 0
        for origin, stop in spans[sta]:
            offset = origin + rng.randint(0, phase_max)
            k = 0
            while True:
                while True:
                    x = rng.normalvariate(mu, sd)
                    if lo <= x <= hi:
                        break
                size = math.floor(x + 0.5)
                at = offset + shift + (k * 1_000_000 + fps // 2) // fps
                if jitter:
                    while True:
                        j = rng.normalvariate(0.0, j_sd)
                        if -j_max <= j <= j_max:
                            break
                    at += math.floor(j + 0.5)
                if at >= stop:
                    break
                pieces = [split] * (size // split) + ([size % split] if size % split else []) if size > split else [size]
                for i, piece in enumerate(pieces):
                    records.append(dict(sta_id=sta, frame_id=fid, fragment_id=i, size_bytes=piece, epoch_us=at, enqueue_us=at))
                frames.append(dict(sta_id=sta, frame_id=fid, epoch_us=at, n=len(pieces), bytes=size))
                fid += 1
                k += 1
    return records, frames


def scenario_spans(design: dict, scenario: str, episode_us: int) -> dict:
    """S3 구간 조성(계획 설계 값)에서 VO STA별 활성 구간 — 이어진 구간은 합친다(앞 id부터 켠다)."""
    comps = design["phase_compositions"][scenario]
    phase_us = episode_us // len(comps)
    out = {}
    for sta in range(1, 13):
        spans = []
        for i, comp in enumerate(comps):
            if sta <= design["compositions"][comp][0]:
                a, b = i * phase_us, (i + 1) * phase_us
                if spans and spans[-1][1] == a:
                    spans[-1] = (spans[-1][0], b)
                else:
                    spans.append((a, b))
        if spans:
            out[sta] = spans
    return out


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def audit_frames(frames, fragments, *, warmup_us, episode_us, phases, pdb_us, target, aux_pdb_us=None) -> dict:
    """조각 원기록(sta_id·enqueue_us·success_us — −1 큐, −2 폐기) + 재생성 프레임 → 프레임 완료 p95·PDB(전체·구간), 조각 수 대조 문제 목록.

    `aux_pdb_us`가 있으면 같은 정의로 그 PDB도 다시 계산해 `aux_worst`·`aux_frac`·`aux_pooled`로 싣는다(결정 109 보조 10 ms)."""
    by = {}
    for sid, enq, done in zip(fragments["sta_id"], fragments["enqueue_us"], fragments["success_us"]):
        by.setdefault((sid, enq), []).append(done)
    problems = [f"STA {f['sta_id']} 프레임 {f['frame_id']}: 조각 {len(by.get((f['sta_id'], f['epoch_us']), []))} ≠ {f['n']}"
                for f in frames if len(by.get((f["sta_id"], f["epoch_us"]), [])) != f["n"]]
    if sum(f["n"] for f in frames) != len(fragments["sta_id"]):
        problems.append("조각 원기록 수 ≠ 재생성 조각 수")
    any_drop = any(d == -2 for d in fragments["success_us"])
    population = sorted({s for p in phases for s in p["sta_ids"]})

    def completion(start, end, stas):
        if any_drop:
            return None
        per = {s: [] for s in stas}
        for f in frames:
            if f["sta_id"] in per and start <= f["epoch_us"] < end:
                d = by.get((f["sta_id"], f["epoch_us"]), [])
                if d and min(d) >= 0:
                    per[f["sta_id"]].append(max(d) - f["epoch_us"])
        return _q_worst(per)

    def pdb(start, end, stas, budget=pdb_us, prefix=""):
        stop = min(end, episode_us - budget)
        per = {s: [0, 0] for s in stas}
        for f in frames:
            if f["sta_id"] in per and start <= f["epoch_us"] < stop:
                d = by.get((f["sta_id"], f["epoch_us"]), [])
                ok = bool(d) and min(d) >= 0 and max(d) - f["epoch_us"] <= budget
                per[f["sta_id"]][0] += 1
                per[f["sta_id"]][1] += ok
        rates = [b / a for a, b in per.values() if a]
        cohort = sum(a for a, _ in per.values())
        return {prefix + "worst": min(rates) if rates else None,
                prefix + "frac": (sum(r >= target for r in rates) / len(rates)) if rates else None,
                prefix + "pooled": sum(b for _, b in per.values()) / cohort if cohort else None}

    def both(start, end, stas):
        v = pdb(start, end, stas)
        if aux_pdb_us is not None:
            v.update(pdb(start, end, stas, aux_pdb_us, "aux_"))
        return v

    out = dict(whole=dict(fc=completion(warmup_us, episode_us, population), **both(warmup_us, episode_us, population)))
    for p in phases:
        out[p["label"]] = dict(fc=completion(p["start_us"], p["end_us"], p["sta_ids"]),
                               **both(p["start_us"], p["end_us"], p["sta_ids"]))
    return dict(values=out, problems=problems, any_drop=any_drop)


def _a_boot(rows, refs, *, reps, key, ratio):
    """이원 부트스트랩(감사용 — 같은 난수 규약, 다른 코드): seed = SHA-256(칸 이름) 앞 16 hex, 행 R번·열 C번 randrange."""
    rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))
    R, C = len(rows), len(rows[0])
    diffs = {n: [] for n in refs}
    caps, nonpos = [], 0
    for _ in range(reps):
        rr = [rng.randrange(R) for _ in range(R)]
        cc = [rng.randrange(C) for _ in range(C)]
        rl_bar = sum(rows[r][c] for r in rr for c in cc) / (R * C)
        bars = {n: sum(v[c] for c in cc) / C for n, v in refs.items()}
        for n in refs:
            diffs[n].append(rl_bar - bars[n])
        if ratio:
            den = bars["P1star"] - bars["P2"]
            if den > 0:
                caps.append(100.0 * (bars["P1star"] - rl_bar) / den)
            else:
                nonpos += 1
    out = {n: (_q_pct(v, 2.5), _q_pct(v, 97.5)) for n, v in diffs.items()}
    cap = None if (not ratio or nonpos) else (_q_pct(caps, 2.5), _q_pct(caps, 97.5))
    return out, cap


def _audit_training(rt, rplan, check) -> None:
    """audit의 학습 기록 확인(결정 80, 보고 전용) — 학습 폴더의 config.json·curve.csv·validation.csv SHA와, 요약의 묶음·검증 곡선·마지막
    검증 라운드 값을 CSV에서 다시 낸다(요약의 `training_record`를 쓰지 않는다). CSV 열 이름이 조성 이름을 품어 `audit` 본문 밖에 둔다
    (규칙 재유도가 조성 이름을 쓰지 않는다는 시험 — `test_tr38838_rule_d111`)."""
    check("training policies", set(rt["training"]) == {q["name"] for q in rplan["policies"]})
    for q in rplan["policies"]:
        t = rt["training"].get(q["name"])
        if t is None:
            continue
        cp = Path(q["checkpoint"])
        tdir = (cp if cp.is_absolute() else REPO / cp).parent
        cfgp = Path(q["config"])
        cfgp = cfgp if cfgp.is_absolute() else REPO / cfgp
        curve_p, val_p = tdir / "curve.csv", tdir / "validation.csv"
        check(f"training files {q['name']}", cs.file_sha(cfgp) == q["config_sha256"]
              and cs.file_sha(curve_p) == t["curve_sha256"] and cs.file_sha(val_p) == t["validation_sha256"])
        with curve_p.open(newline="", encoding="utf-8") as fh:
            crows = list(csv.DictReader(fh))
        with val_p.open(newline="", encoding="utf-8") as fh:
            vrows = list(csv.DictReader(fh))
        last = max(int(x_["round"]) for x_ in crows)
        blocks = []
        for start in range(1, last + 1, 10):
            sel = [x_ for x_ in crows if start <= int(x_["round"]) < start + 10]
            blocks.append((start, max(int(x_["round"]) for x_ in sel), _q_mean([float(x_["mean_reward"]) for x_ in sel])))
        check(f"training blocks {q['name']}", t["last_round"] == last and t["rounds"] == len(crows)
              and [(b_["first"], b_["last"]) for b_ in t["reward_blocks"]] == [(x_[0], x_[1]) for x_ in blocks]
              and all(_q_close(b_["mean_reward"], x_[2]) for b_, x_ in zip(t["reward_blocks"], blocks)))
        vr = sorted({int(x_["round"]) for x_ in vrows})
        check(f"training validation rounds {q['name']}", t["validation_rounds"] == vr
              and t["validation_last_round"] == (vr[-1] if vr else None))
        for entry in t["validation_curve"]:
            for sc, v in entry["scenarios"].items():
                sel = [x_ for x_ in vrows if int(x_["round"]) == entry["round"] and x_["scenario"] == sc]
                want_p = [None if any(x_[k] in ("", "nan") for x_ in sel) else _q_mean([float(x_[k]) for x_ in sel])
                          for k in ("phase1_worst_p95_us", "phase2_worst_p95_us", "phase3_worst_p95_us")]
                check(f"training validation {q['name']} r{entry['round']} {sc}", bool(sel)
                      and _q_close(v["mean_reward"], _q_mean([float(x_["mean_reward"]) for x_ in sel]))
                      and all(_q_close(a_, b_) for a_, b_ in zip(v["phase_p95_us"], want_p)))
        if vr:
            for sc, v in t["validation_last"].items():
                sel = [x_ for x_ in vrows if int(x_["round"]) == vr[-1] and x_["scenario"] == sc]
                be5s = [float(x_["be5_vo12_be12"]) for x_ in sel if int(x_["n_vo12_be12"])]
                check(f"training validation last {q['name']} {sc}", bool(sel)
                      and v["seeds"] == [int(x_["seed"]) for x_ in sel]
                      and _q_close(v["b_mean"], _q_mean([float(x_["b_mean"]) for x_ in sel]))
                      and _q_close(v["be5_vo12_be12"], _q_mean(be5s) if be5s else None)
                      and v["unseen"] == sum(int(x_["unseen"]) for x_ in sel)
                      and v["imputed_windows"] == sum(int(x_["imputed_windows"]) for x_ in sel)
                      and (v["off_share"] is None) == ("off_share" not in sel[0])
                      and (v["off_share"] is None or _q_close(v["off_share"], _q_mean([float(x_["off_share"]) for x_ in sel]))))


def audit(s3tr_plan, s3tr_output, eval_out, *, summary_path=None, report=None, eval_retrained=None) -> tuple[int, dict]:
    """요약(`generalization.json`)을 기록에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL.

    `eval_retrained`(결정 112): 요약에 `retrained` 절이 있으면 그 폴더(3GPP 학습 RL 평가)를 주어야 하고, 기록·칸·3GPP 학습 − 동결·BE·프레임·행동·
    학습 기록을 다른 코드로 다시 계산한다(절과 폴더 중 하나만 있으면 FAIL)."""
    cs.require_cpython("audit")
    s3_out, eval_out = Path(s3tr_output), Path(eval_out)
    splan = cs.read_json(s3tr_plan)
    eplan = cs.read_json(s3_out / "eval_plan.json")
    plan = cs.read_json(eval_out / "plan.json")
    s = cs.read_json(summary_path or eval_out / SUMMARY_DIR / SUMMARY_JSON)
    findings = []

    def check(name, ok, detail=None):
        if not ok:
            findings.append(dict(check=name, detail=detail))

    d = splan["design"]
    params = splan["traffic"]["params"]
    seeds = d["evaluation_seeds"]
    check("traffic", plan["eval_traffic"] == splan["traffic"] == s["eval_traffic"])
    check("s3 plan sha", s["s3tr"]["plan_sha"] == cs.sha(cs.canonical(splan)))
    check("eval plan sha", s["s3tr"]["eval_plan_sha"] == cs.sha(cs.canonical(eplan)))
    # RL·규칙 계획(plan.json) = 요약이 적은 계획, 그 계획이 고정한 3GPP S3 상한 = 지금 읽은 것(깨뜨리기 2026-11-10 — 요약과 계획을 SHA로 묶는다;
    # 규칙 항목·결정 111 표시 대조가 바뀐 계획을 읽지 않게).
    check("rl plan sha", s["eval"]["plan_sha"] == cs.sha(cs.canonical(plan))
          and plan["baselines"]["s3_tr38838"]["plan_sha"] == cs.sha(cs.canonical(splan))
          and plan["baselines"]["s3_tr38838"]["eval_plan_sha"] == cs.sha(cs.canonical(eplan)))
    check("training traffic", plan["training_traffic"]["name"] == "spread16000" == s["training_traffic"]["name"])
    # PDB 값: 주 30 ms(TR Table 5.5.2.1-1 기본, 결정 102)·보조 10 ms(같은 표의 선택 값, 결정 109)·목표 99 %(결정 102) — 계획 파라미터가 결정
    # 값인지, 요약이 같은 값을 적었는지.
    check("pdb budgets", (params.get("pdb_us"), params.get("pdb_aux_us"), params.get("pdb_target")) == (30_000, 10_000, 0.99)
          and (s["statistics"]["pdb"]["primary_us"], s["statistics"]["pdb"]["aux_us"], s["statistics"]["pdb"]["target"])
          == (params.get("pdb_us"), params.get("pdb_aux_us"), params.get("pdb_target")),
          dict(params={k: params.get(k) for k in ("pdb_us", "pdb_aux_us", "pdb_target")}, summary=s["statistics"].get("pdb")))

    def read(out, tid, sha):
        r = cs.read_json(out / "tasks" / f"{tid}.json")
        check(f"record sha {tid}", r["result_sha"] == sha == cs.sha(cs.canonical(r["result"])))
        return r

    # ---- S3 상한 기록 → 기준 값 ----
    stasks = {t["task_id"]: t for t in splan["tasks"]}
    base, base_frame = {}, {}
    regen = {}

    def inputs_for(seed, scenario, episode_us):
        key = (seed, scenario, episode_us)
        if key not in regen:
            regen[key] = regenerate_inputs(params, seed, scenario_spans(d, scenario, episode_us))
        return regen[key]

    def frame_check(tid, result, frags, task):
        records, frames = inputs_for(task["seed"], task["scenario"], task["episode_us"])
        check(f"input sha {tid}", _digest(records) == result["input_sha256"])
        phases = [dict(label=p["label"], start_us=p["start_us"], end_us=p["end_us"], sta_ids=p["kpi_sta_ids"])
                  for p in result["phases"]]
        fr = audit_frames(frames, frags, warmup_us=task["warmup_us"], episode_us=task["episode_us"], phases=phases,
                          pdb_us=params["pdb_us"], target=params["pdb_target"], aux_pdb_us=params["pdb_aux_us"])
        check(f"fragments {tid}", not fr["problems"], fr["problems"][:3])
        g = result["group_diagnostics"]
        none = dict(worst_sta_rate=None, fraction_sta_meeting_target=None, pooled_rate=None)
        check(f"pdb keys {tid}", (g.get("pdb_us"), g.get("pdb_aux_us")) == (params["pdb_us"], params["pdb_aux_us"])
              and "pdb_aux_whole" in g, dict(pdb_us=g.get("pdb_us"), pdb_aux_us=g.get("pdb_aux_us")))
        got = dict(whole=(g.get("worst_sta_group_completion_p95_us"), g["pdb_whole"], g.get("pdb_aux_whole") or none))
        for p in phases:
            got[p["label"]] = (((g.get("frame_completion_by_phase") or {}).get(p["label"]) or {})
                               .get("worst_sta_frame_completion_p95_us"), g["pdb_by_phase"][p["label"]],
                               (g.get("pdb_aux_by_phase") or {}).get(p["label"]) or none)
        for label, (fc, pdb, aux) in got.items():
            v = fr["values"][label]
            check(f"frame {tid} {label}", _q_close(v["fc"], fc) and _q_close(v["worst"], pdb["worst_sta_rate"])
                  and _q_close(v["frac"], pdb["fraction_sta_meeting_target"]) and _q_close(v["pooled"], pdb["pooled_rate"]),
                  dict(audit=v, record=dict(fc=fc, worst=pdb["worst_sta_rate"])))
            check(f"frame aux {tid} {label}", _q_close(v["aux_worst"], aux["worst_sta_rate"])
                  and _q_close(v["aux_frac"], aux["fraction_sta_meeting_target"])
                  and _q_close(v["aux_pooled"], aux["pooled_rate"]),
                  dict(audit={k: v[k] for k in ("aux_worst", "aux_frac", "aux_pooled")},
                       record={k: aux[k] for k in ("worst_sta_rate", "fraction_sta_meeting_target", "pooled_rate")}))
        return {label: (v["fc"], v["worst"], v["frac"], v["pooled"], v["aux_worst"], v["aux_frac"], v["aux_pooled"])
                for label, v in fr["values"].items()}

    for tid, sha in s["s3tr"]["records"].items():
        r = read(s3_out, tid, sha)
        rl = cs.read_gzip_json(s3_out / r["rl_series"]["path"])
        res = r["result"]
        for k, p in enumerate(rl["phases"]):
            per = {i: [] for i in p["kpi_sta_ids"]}
            for sid, enq, done in zip(rl["fragments"]["sta_id"], rl["fragments"]["enqueue_us"], rl["fragments"]["success_us"]):
                if sid in per and done >= 0 and p["start_us"] <= done < p["end_us"]:
                    per[sid].append(done - enq)
            check(f"s3 phase p95 {tid} {p['label']}", _q_close(_q_worst(per), res["phases"][k]["worst_vo_p95_us"]))
        regen_vals = frame_check(tid, res, rl["fragments"], r["task"])
        for t in splan["tasks"]:
            if t["stage"] == "evaluation" and eplan["bindings"][t["task_id"]]["source"] == tid:
                key = (t["variant"] if t["policy"] in ("P1star", "P2") else None, t["policy"], t["scenario"])
                base.setdefault(key, {})[t["seed"]] = res
                base_frame.setdefault(key, {})[t["seed"]] = regen_vals
    check("s3 records cover the evaluation", all(len(v) == len(seeds) for v in base.values()))

    # ---- RL·규칙 기록 ----
    ptasks = {t["task_id"]: t for t in plan["tasks"]}
    rl, rule, rl_frame, rule_frame = {}, {}, {}, {}
    for tid, sha in s["eval"]["records"].items():
        r = read(eval_out, tid, sha)
        t = ptasks[tid]
        check(f"task {tid}", r["task"] == t and t["traffic"] == splan["traffic"]["name"])
        samples = cs.read_gzip_json(eval_out / r["samples"]["path"])
        res = r["result"]
        for k, p in enumerate(res["phases"]):
            per = {i: [] for i in p["kpi_sta_ids"]}
            for (a, b), w in zip(samples["bounds"], samples["windows"]):
                if p["start_us"] <= a and b <= p["end_us"]:
                    for sta, xs in w.items():
                        if int(sta) in per:
                            per[int(sta)].extend(xs)
            check(f"eval phase p95 {tid} {p['label']}", _q_close(_q_worst(per), p["worst_vo_p95_us"]))
        check(f"fragments present {tid}", "fragments" in samples)
        fv = frame_check(tid, res, samples.get("fragments") or dict(sta_id=[], enqueue_us=[], success_us=[]), t)
        if t["group"] == "evaluation":
            rl.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = res
            rl_frame.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = fv
        else:
            rule.setdefault((t["rule_item_source"], t["variant"], t["scenario"]), {})[t["seed"]] = res
            rule_frame.setdefault((t["rule_item_source"], t["variant"], t["scenario"]), {})[t["seed"]] = fv
            # 규칙(결정 106 모양): 작업의 항목 = 계획의 출처 항목, 결정 수 = (끝 − 관측 창 1 s) / 결정 창, 결정마다 낸 항목 = 규칙(본 활성 수).
            # 16000 B 규칙 audit(`rl_rule_capture.audit`)와 같은 확인 — 적대적 검증(2026-11-10)이 더했다.
            ru, want_item = t["rule"], plan["rule_items"][t["rule_item_source"]][t["variant"]]
            check(f"rule item {tid}", ru.get("count") == "num_active_pedca" and ru.get("threshold") == 8
                  and (ru.get("on_label"), ru.get("off_label")) == (want_item["on_label"], want_item["off_label"]))
            rows = res.get("decisions") or []
            n_want = (t["episode_us"] - 1_000_000) // t["window_us"]
            bad_rows = [r for r in rows if not isinstance(r.get("active_pedca"), int) or isinstance(r.get("active_pedca"), bool)
                        or r.get("label") != (ru["off_label"] if r["active_pedca"] >= ru["threshold"] else ru["on_label"])]
            check(f"rule decisions {tid}", len(rows) == n_want and not bad_rows,
                  dict(decisions=len(rows), want=n_want, mismatched=bad_rows[:3]))
    # 규칙 (가) 항목 = 3GPP S3 상한 고정 평가 계획의 P2 일정에서 따로 읽은 것 — 결정 111: 낮은 수 = VO 수 8 미만 조성들의 항목(하나),
    # 높은 수 = (VO, BE) = (12, 12) 조성의 항목(VO12·BE0 항목과 달라도). 둘이 같으면 고정 항목(거부하지 않고 표시만 맞댄다).
    if "tr38838" in plan["rule_items"]:
        for variant in d["variants"]:
            by = {}
            for sc in d["scenarios"]:
                sched = eplan["selection"][variant]["p2_schedule_by_scenario"][sc]
                for comp, label in zip(d["phase_compositions"][sc], sched):
                    by.setdefault(tuple(d["compositions"][comp]), set()).add(label)
            low = set().union(*[v for k, v in by.items() if k[0] < 8])
            high = by.get((12, 12), set())
            other = set().union(*[v for k, v in by.items() if k[0] >= 8 and k != (12, 12)])
            got = plan["rule_items"]["tr38838"][variant]
            check(f"rule items tr38838 {variant}", len(low) == 1 and len(high) == 1 and len(other) == 1
                  and [got["on_label"]] == sorted(low) and [got["off_label"]] == sorted(high)
                  and got.get("fixed_item") == (low == high) and got.get("vo12_items_differ") == (high != other),
                  dict(low=sorted(low), high=sorted(high), other_vo12=sorted(other), plan=got))
    algos = {}
    for p in sorted(plan["policies"], key=lambda p: (p["algo"], p["train_seed"])):
        algos.setdefault(p["algo"], []).append(p["name"])
    sources = [x for x in ("tr38838", "spread16000") if x in plan["rule_items"]]
    check("rule item sources", sources == s["eval"]["rule_item_sources"] and set(sources) == set(plan["rule_items"]))
    # 요약의 결정 111 표시 = 계획 항목에서 다시 낸 것(고정 항목 = 두 표기가 같음, 결정 106 배치 = 높은 수만 끔 — 끔 표기는 K = 15 메뉴의
    # 유일한 끔 `nopedca_be3`, 결정 83).
    for src in sources:
        for variant, it in plan["rule_items"][src].items():
            want = dict(fixed_item=it["on_label"] == it["off_label"],
                        decision106_shape=it["off_label"] == "nopedca_be3" != it["on_label"],
                        vo12_items_differ=bool(it.get("vo12_items_differ", False)))
            got = ((s["eval"].get("rule_item_flags") or {}).get(src) or {}).get(variant)
            check(f"rule flags {src} {variant}", got == want
                  and ((s["eval"].get("rule_items") or {}).get(src) or {}).get(variant) == it, dict(summary=got, audit=want))
    reps = s["statistics"]["bootstrap_reps"]

    def p95(res, label):
        return next(p["worst_vo_p95_us"] for p in res["phases"] if p["label"] == label)

    def be(res, label):
        return res["whole"]["be_success_bytes"]["total"] if label == "whole" else \
            next(p["be_success_bytes"]["total"] for p in res["phases"] if p["label"] == label)

    # ---- 칸 ----
    cells = {(c["variant"], c["scenario"], c["phase"]): c for c in s["cells"]}
    check("cell count", len(cells) == len(s["cells"]) == 2 * sum(len(v) for v in d["phase_compositions"].values()))
    for (variant, scenario, label), c in cells.items():
        p0 = [p95(base[(None, "P0", scenario)][e], label) for e in seeds]
        p1 = [p95(base[(variant, "P1star", scenario)][e], label) for e in seeds]
        p2 = [p95(base[(variant, "P2", scenario)][e], label) for e in seeds]
        diff = [a - b for a, b in zip(p1, p2)]
        dm, dlo, _ = _q_ci(diff)
        rel_pct = 100 * (_q_mean(p1) - _q_mean(p2)) / _q_mean(p2)
        met = rel_pct >= 10.0 and dlo > 0
        ratio = met and dm > 0
        check(f"cell base {variant} {scenario} {label}",
              all(_q_close(a, b) for a, b in ((_q_mean(p0), c["p0_mean_us"]), (_q_mean(p1), c["p1star_mean_us"]),
                                              (_q_mean(p2), c["p2_mean_us"]), (dm, c["denominator"]["mean_us"])))
              and met == c["denominator"]["gate_met"] and c["kind"] == ("ratio" if ratio else "ms"))
        refs = {"P1star": p1, "P2": p2, "P0": p0}
        for algo, names in algos.items():
            rows = [[p95(rl[(n, scenario)][e], label) for e in seeds] for n in names]
            blk = c["algos"][algo]
            policy_caps = []
            for n, row in zip(names, rows):
                got = blk["policies"][n]
                check(f"rl mean {algo} {n} {scenario} {label}", _q_close(_q_mean(row), got["rl_mean_us"]))
                for ref, v in refs.items():
                    m_, lo_, hi_ = _q_ci([a - b for a, b in zip(row, v)])
                    g = got["diffs"][ref]
                    check(f"rl diff {n} {ref} {scenario} {label}", _q_close(m_, g["mean"]) and _q_close(lo_, g["low"])
                          and _q_close(hi_, g["high"]))
                if ratio:
                    cap = 100 * _q_mean([a - b for a, b in zip(p1, row)]) / _q_mean(diff)
                    policy_caps.append(cap)
                    check(f"rl capture {n} {variant} {scenario} {label}", _q_close(cap, got["capture_pct"]))
            if ratio and len(names) >= 2:
                m_, lo_, hi_ = _q_ci(policy_caps)
                check(f"rl capture algo {algo} {variant} {scenario} {label}",
                      _q_close(m_, blk["capture"]["mean"]) and _q_close(lo_, blk["capture"]["low"]))
            boot, bcap = _a_boot(rows, refs, reps=reps, key=f"{BOOT_PREFIX}|{variant}|{scenario}|{label}|{algo}", ratio=ratio)
            for ref, (lo_, hi_) in boot.items():
                g = blk["bootstrap"]["diffs"][ref]
                check(f"boot {algo} {ref} {variant} {scenario} {label}", _q_close(lo_, g["low"]) and _q_close(hi_, g["high"]))
            if ratio:
                g = blk["bootstrap"].get("capture")
                check(f"boot capture {algo} {variant} {scenario} {label}",
                      (bcap is None and g is None) or (g is not None and bcap is not None and _q_close(bcap[0], g["low"])
                                                       and _q_close(bcap[1], g["high"])))
            for src in sources:
                ru = [p95(rule[(src, variant, scenario)][e], label) for e in seeds]
                rb = c["rules"][src]
                check(f"rule mean {src} {variant} {scenario} {label}", _q_close(_q_mean(ru), rb["mean_us"]))
                m_, lo_, hi_ = _q_ci([a - b for a, b in zip(ru, p2)])
                check(f"rule - P2 {src} {variant} {scenario} {label}", _q_close(m_, rb["minus_p2"]["mean"])
                      and _q_close(lo_, rb["minus_p2"]["low"]))
                if ratio:
                    cap = 100 * _q_mean([a - b for a, b in zip(p1, ru)]) / _q_mean(diff)
                    check(f"rule capture {src} {variant} {scenario} {label}", _q_close(cap, rb["capture_pct"]))
                if len(names) >= 2:
                    m_, lo_, hi_ = _q_ci([_q_mean([a - b for a, b in zip(row, ru)]) for row in rows])
                    g = rb["rl_minus_rule"][algo]["diffs"]["rule"]
                    check(f"rl - rule {src} {algo} {variant} {scenario} {label}", _q_close(m_, g["mean"])
                          and _q_close(lo_, g["low"]) and _q_close(hi_, g["high"]))
                boot, _ = _a_boot(rows, {"rule": ru}, reps=reps, key=f"{BOOT_PREFIX}rule|{src}|{variant}|{scenario}|{label}|{algo}",
                                  ratio=False)
                g = rb["rl_minus_rule"][algo]["bootstrap"]["diffs"]["rule"]
                check(f"boot rl - rule {src} {algo} {variant} {scenario} {label}",
                      _q_close(boot["rule"][0], g["low"]) and _q_close(boot["rule"][1], g["high"]))
    # ---- BE ----
    for b in s["be_cost"]:
        variant, scenario, label = b["variant"], b["scenario"], b["phase"]
        p0 = sum(be(base[(None, "P0", scenario)][e], label) for e in seeds)

        def pct(total):
            return None if p0 == 0 else 100 * (total - p0) / p0

        for p in ("P1star", "P2"):
            v = pct(sum(be(base[(variant, p, scenario)][e], label) for e in seeds))
            check(f"be {p} {variant} {scenario} {label}", _q_close(v, b["reference_pct_vs_p0"][p])
                  and (v is not None and v <= -10.0) == b["reference_flag"][p])
        for algo, names in algos.items():
            vals = [pct(sum(be(rl[(n, scenario)][e], label) for e in seeds)) for n in names]
            m_ = _q_mean(vals)
            check(f"be {algo} {variant} {scenario} {label}", _q_close(m_, b["algos"][algo]["mean_pct"])
                  and (m_ <= -10.0) == b["algos"][algo]["flag"])
        for src in sources:
            v = pct(sum(be(rule[(src, variant, scenario)][e], label) for e in seeds))
            check(f"be rule {src} {variant} {scenario} {label}", _q_close(v, b["rules"][src]["pct"])
                  and (v is not None and v <= -10.0) == b["rules"][src]["flag"])
    # ---- 프레임(다시 계산한 값의 평균) — 주 PDB 30 ms·보조 10 ms(결정 109) ----
    names = ("frame_completion_p95_us", "pdb_worst_sta_rate", "pdb_fraction_sta_meeting_target", "pdb_pooled_rate",
             "pdb_aux_worst_sta_rate", "pdb_aux_fraction_sta_meeting_target", "pdb_aux_pooled_rate")

    def fmean(vals):
        out = {}
        for i, k in enumerate(names):
            col = [v[i] for v in vals]
            out[k] = None if any(x is None for x in col) else _q_mean(col)
        return out

    for f in s["frames"]:
        variant, scenario, label = f["variant"], f["scenario"], f["phase"]
        want = {p: fmean([base_frame[(None if p == "P0" else variant, p, scenario)][e][label] for e in seeds])
                for p in ("P0", "P1star", "P2")}
        for algo, nm in algos.items():
            want[algo] = fmean([rl_frame[(n, scenario)][e][label] for n in nm for e in seeds])
        for src in sources:
            want["rule|" + src] = fmean([rule_frame[(src, variant, scenario)][e][label] for e in seeds])
        got = dict({p: f[p] for p in ("P0", "P1star", "P2")}, **f["rl"], **{"rule|" + x: f["rules"][x] for x in sources})
        for key, w in want.items():
            check(f"frames {key} {variant} {scenario} {label}", all(_q_close(w[k], got[key][k]) for k in names),
                  dict(audit=w, summary={k: got[key][k] for k in names}))
    # ---- RL(3GPP 학습) — 결정 112(`--eval-retrained`): 요약 코드·`eval_menu_rl_s3_trt`·`rl_capture`를 쓰지 않고 다시 계산 ----
    frame_keys = names
    rt = s.get("retrained")
    if (rt is None) != (eval_retrained is None):
        check("retrained input", False, dict(summary_has_retrained=rt is not None, eval_retrained_given=eval_retrained is not None))
    elif rt is not None:
        rout = Path(eval_retrained)
        rplan = cs.read_json(rout / "plan.json")
        check("retrained plan sha", rt["plan_sha"] == cs.sha(cs.canonical(rplan)))
        check("retrained plan kind", rplan.get("experiment") == "eval_menu_rl_s3_trt" and rplan.get("plan_kind") == "tr38838-trained"
              and rplan["training_traffic"]["name"] == "tr38838m1" == rt["training_traffic"]["name"]
              and plan["training_traffic"]["name"] == "spread16000" and not rplan.get("rule_items"))
        check("retrained baselines", rplan["baselines"]["s3_tr38838"]["plan_sha"] == cs.sha(cs.canonical(splan))
              and rplan["baselines"]["s3_tr38838"]["eval_plan_sha"] == cs.sha(cs.canonical(eplan))
              and rplan["eval_traffic"] == splan["traffic"] == rt["eval_traffic"])
        ralgos, rseed, fseed = {}, {}, {}
        for q in sorted(rplan["policies"], key=lambda q: (q["algo"], q["train_seed"])):
            ralgos.setdefault(q["algo"], []).append(q["name"])
            rseed.setdefault(q["algo"], {})[q["train_seed"]] = q["name"]
        for q in plan["policies"]:
            fseed.setdefault(q["algo"], {})[q["train_seed"]] = q["name"]
        # 짝(결정 118 (라)): 알고리즘이 같고 3GPP 학습 seed ⊆ 동결 seed. 동결에만 있는 seed가 있으면 요약의 `pairing`이 그것을 정확히 적어야
        # 하고, 없으면 `pairing`이 없어야 한다(이 일반화 전 출력 그대로).
        rs = {a: sorted(v) for a, v in rseed.items()}
        fs = {a: sorted(v) for a, v in fseed.items()}
        check("retrained pairing", set(rs) == set(fs) and all(set(rs[a]) <= set(fs[a]) for a in rs), dict(retrained=rs, frozen=fs))
        want_pairing = None if rs == fs else dict(
            shared_train_seeds={a: rs[a] for a in sorted(rs)},
            frozen_only_train_seeds={a: [j for j in fs[a] if j not in rs.get(a, [])] for a in sorted(fs)},
            frozen_train_seeds=fs, retrained_train_seeds=rs)
        got_pairing = rt.get("pairing")
        check("retrained pairing note", (want_pairing is None and got_pairing is None) or (
            got_pairing is not None and want_pairing is not None
            and {k_: got_pairing.get(k_) for k_ in want_pairing} == want_pairing), dict(audit=want_pairing, summary=got_pairing))
        rtasks = {t["task_id"]: t for t in rplan["tasks"]}
        check("retrained records cover the evaluation", sorted(rt["records"]) == sorted(rplan["subsets"]["evaluation"]))
        rrl, rrl_frame = {}, {}
        for tid, sha in rt["records"].items():
            r = read(rout, tid, sha)
            t = rtasks.get(tid)
            check(f"retrained task {tid}", t is not None and r["task"] == t and t["traffic"] == splan["traffic"]["name"]
                  and t["group"] == "evaluation")
            if t is None:
                continue
            samples = cs.read_gzip_json(rout / r["samples"]["path"])
            res = r["result"]
            for k, p in enumerate(res["phases"]):
                per = {i: [] for i in p["kpi_sta_ids"]}
                for (a, b), w in zip(samples["bounds"], samples["windows"]):
                    if p["start_us"] <= a and b <= p["end_us"]:
                        for sta, xs in w.items():
                            if int(sta) in per:
                                per[int(sta)].extend(xs)
                check(f"retrained phase p95 {tid} {p['label']}", _q_close(_q_worst(per), p["worst_vo_p95_us"]))
            check(f"retrained fragments present {tid}", "fragments" in samples)
            fv = frame_check(tid, res, samples.get("fragments") or dict(sta_id=[], enqueue_us=[], success_us=[]), t)
            rrl.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = res
            rrl_frame.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = fv
        # 칸 — 칸 종류는 동결 칸과 같은 규칙으로 기준 기록에서 다시
        rcells = {(c["variant"], c["scenario"], c["phase"]): c for c in rt["cells"]}
        check("retrained cell count", set(rcells) == set(cells) and len(rcells) == len(rt["cells"]))
        for (variant, scenario, label), c in rcells.items():
            p0 = [p95(base[(None, "P0", scenario)][e], label) for e in seeds]
            p1 = [p95(base[(variant, "P1star", scenario)][e], label) for e in seeds]
            p2 = [p95(base[(variant, "P2", scenario)][e], label) for e in seeds]
            diff = [a - b for a, b in zip(p1, p2)]
            dm, dlo, _ = _q_ci(diff)
            met = 100 * (_q_mean(p1) - _q_mean(p2)) / _q_mean(p2) >= 10.0 and dlo > 0
            ratio = met and dm > 0
            check(f"retrained cell kind {variant} {scenario} {label}", c["kind"] == ("ratio" if ratio else "ms")
                  and _q_close(c["p1star_mean_us"], _q_mean(p1)) and _q_close(c["p2_mean_us"], _q_mean(p2)))
            refs = {"P1star": p1, "P2": p2, "P0": p0}
            for algo, nms in ralgos.items():
                blk = c["algos"][algo]
                rows = [[p95(rrl[(n, scenario)][e], label) for e in seeds] for n in nms]
                frozen_mean = _q_mean([_q_mean([p95(rl[(n, scenario)][e], label) for e in seeds]) for n in algos[algo]])
                check(f"retrained means {algo} {variant} {scenario} {label}",
                      _q_close(_q_mean([_q_mean(row) for row in rows]), blk["rl_mean_us"])
                      and _q_close(frozen_mean, blk["frozen_mean_us"]))
                caps = []
                for n, row in zip(nms, rows):
                    got = blk["policies"][n]
                    for ref, v in refs.items():
                        m_, lo_, hi_ = _q_ci([a - b for a, b in zip(row, v)])
                        g = got["diffs"][ref]
                        check(f"retrained diff {n} {ref} {variant} {scenario} {label}", _q_close(m_, g["mean"])
                              and _q_close(lo_, g["low"]) and _q_close(hi_, g["high"]))
                    if ratio:
                        caps.append(100 * _q_mean([a - b for a, b in zip(p1, row)]) / _q_mean(diff))
                        check(f"retrained capture {n} {variant} {scenario} {label}", _q_close(caps[-1], got["capture_pct"]))
                if len(nms) >= 2:
                    for ref, v in refs.items():
                        m_, lo_, hi_ = _q_ci([_q_mean([a - b for a, b in zip(row, v)]) for row in rows])
                        g = blk["diffs"][ref]
                        check(f"retrained algo diff {algo} {ref} {variant} {scenario} {label}", _q_close(m_, g["mean"])
                              and _q_close(lo_, g["low"]) and _q_close(hi_, g["high"]))
                    if ratio:
                        m_, lo_, hi_ = _q_ci(caps)
                        check(f"retrained capture algo {algo} {variant} {scenario} {label}", _q_close(m_, blk["capture"]["mean"])
                              and _q_close(lo_, blk["capture"]["low"]) and _q_close(hi_, blk["capture"]["high"]))
                boot, bcap = _a_boot(rows, refs, reps=reps, key=f"71trt|{variant}|{scenario}|{label}|{algo}", ratio=ratio)
                for ref, (lo_, hi_) in boot.items():
                    g = blk["bootstrap"]["diffs"][ref]
                    check(f"retrained boot {algo} {ref} {variant} {scenario} {label}", _q_close(lo_, g["low"])
                          and _q_close(hi_, g["high"]))
                if ratio:
                    g = blk["bootstrap"].get("capture")
                    check(f"retrained boot capture {algo} {variant} {scenario} {label}",
                          (bcap is None and g is None) or (g is not None and bcap is not None and _q_close(bcap[0], g["low"])
                                                           and _q_close(bcap[1], g["high"])))
        # 3GPP 학습 − 동결 — 학습 seed 번호로 짝, 평가 seed 공통 열
        n_phases = sum(len(v) for v in d["phase_compositions"].values())
        check("retrained minus frozen count", len(rt["minus_frozen"]) == n_phases
              and len({(m["scenario"], m["phase"]) for m in rt["minus_frozen"]}) == n_phases)
        for m in rt["minus_frozen"]:
            scenario, label = m["scenario"], m["phase"]
            for algo, by in rseed.items():
                js = sorted(by)
                dd = [[p95(rrl[(by[j], scenario)][e], label) - p95(rl[(fseed[algo][j], scenario)][e], label) for e in seeds]
                      for j in js]
                b = m["algos"][algo]
                for j, row in zip(js, dd):
                    m_, lo_, hi_ = _q_ci(row)
                    g = b["pairs"][f"s{j}"]
                    check(f"minus frozen pair {algo} s{j} {scenario} {label}", _q_close(m_, g["mean"]) and _q_close(lo_, g["low"])
                          and _q_close(hi_, g["high"]))
                if len(js) >= 2:
                    m_, lo_, hi_ = _q_ci([_q_mean(row) for row in dd])
                    check(f"minus frozen {algo} {scenario} {label}", _q_close(m_, b["diff"]["mean"])
                          and _q_close(lo_, b["diff"]["low"]) and _q_close(hi_, b["diff"]["high"]))
                boot, _ = _a_boot(dd, {"zero": [0.0] * len(seeds)}, reps=reps, key=f"71trt-frozen|{scenario}|{label}|{algo}",
                                  ratio=False)
                check(f"minus frozen boot {algo} {scenario} {label}", _q_close(boot["zero"][0], b["bootstrap"]["low"])
                      and _q_close(boot["zero"][1], b["bootstrap"]["high"]))
        # BE·프레임·행동 — 3GPP 학습과 같은 표의 동결 열
        sides = (("retrained", ralgos, rrl, rrl_frame), ("frozen", algos, rl, rl_frame))
        for b in rt["be_cost"]:
            scenario, label = b["scenario"], b["phase"]
            p0 = sum(be(base[(None, "P0", scenario)][e], label) for e in seeds)
            for key, groups, src, _ in sides:
                for algo, nms in groups.items():
                    vals = [None if p0 == 0 else 100 * (sum(be(src[(n, scenario)][e], label) for e in seeds) - p0) / p0
                            for n in nms]
                    m_ = None if None in vals else _q_mean(vals)
                    got = b[key][algo]
                    check(f"retrained be {key} {algo} {scenario} {label}", _q_close(m_, got["mean_pct"])
                          and (m_ is not None and m_ <= -10.0) == got["flag"])
        for f in rt["frames"]:
            scenario, label = f["scenario"], f["phase"]
            for key, groups, _, src in sides:
                for algo, nms in groups.items():
                    w = fmean([src[(n, scenario)][e][label] for n in nms for e in seeds])
                    check(f"retrained frames {key} {algo} {scenario} {label}",
                          all(_q_close(w[k], f[key][algo][k]) for k in frame_keys), dict(audit=w))

        def act_count(pairs):
            n = chosen = off = be5 = unseen = 0
            items = {}
            order = None
            for res, label in pairs:
                order = res.get("item_names") or order
                for row in res.get("decisions") or []:
                    ph = row.get("phase")
                    if not (ph == label or (label == "whole" and ph is not None)):
                        continue
                    n += 1
                    unseen += row.get("mode") == "unseen"
                    if row.get("index") is None:
                        continue
                    chosen += 1
                    off += bool(row.get("off"))
                    be5 += row.get("be_aifsn") == 5
                    items[row["item"]] = items.get(row["item"], 0) + 1
            top = sorted(items, key=lambda k: (-items[k], (order or []).index(k) if k in (order or []) else 99))[:3]
            return dict(decisions=n, chosen=chosen, off_share=off / chosen if chosen else None,
                        be5_share=be5 / chosen if chosen else None, unseen=unseen, items=items,
                        top=[[k, items[k] / chosen] for k in top])

        for a in rt["actions"]:
            scenario, label = a["scenario"], a["phase"]
            for key, groups, src, _ in sides:
                for algo, nms in groups.items():
                    w = act_count([(src[(n, scenario)][e], label) for n in nms for e in seeds])
                    got = a[key][algo]
                    check(f"retrained actions {key} {algo} {scenario} {label}",
                          (w["decisions"], w["chosen"], w["unseen"]) == (got["decisions"], got["chosen"], got["unseen"])
                          and _q_close(w["off_share"], got["off_share"]) and _q_close(w["be5_share"], got["be5_share"])
                          and w["items"] == {k: v for k, v in got["item_counts"].items() if v}
                          and [k for k, _ in w["top"]] == [k for k, _ in got["top_items"]]
                          and all(_q_close(x_, y_) for (_, x_), (_, y_) in zip(w["top"], got["top_items"])),
                          dict(audit=w, summary=got))
        # 학습 기록(보고 전용, 결정 80) — 학습 폴더의 CSV를 다른 코드로 다시 읽는다(`_audit_training`)
        _audit_training(rt, rplan, check)
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, status=status, findings=findings[:200], n_findings=len(findings),
                 regenerated_inputs=len(regen),
                 checked=("input regeneration (independent generator from plan traffic params) vs input_sha256 and fragment "
                          "records; frame completion and PDB from fragments; phase p95 from fragments / window samples; cell "
                          "means, gate, kind, captures, delta/t intervals, bootstrap (own code), RL - rule, BE pct, frame means; "
                          "rule tasks: item = plan source item, decision count and label = rule(active count), "
                          "tr38838 rule items re-read from the 3GPP S3 evaluation plan P2 schedules (decision 111: high = "
                          "VO12-BE12 item), rule flags (fixed item); PDB budgets 30/10 ms and the auxiliary 10 ms PDB "
                          "recomputed (decision 109)")
                 + ("; retrained (decision 112): records, phase p95, inputs and frames, cells (kind, means, diffs, captures, "
                    "algorithm t, bootstrap), 3GPP-trained minus frozen (pairs by training seed, t, bootstrap), BE pct, frame "
                    "means, action shares from decision rows, training curve and validation from the training CSVs"
                    if s.get("retrained") is not None else ""),
                 checked_utc=cs.utc_now(), interpreter=cs.interpreter())
    cs.atomic_json(report or eval_out / SUMMARY_DIR / AUDIT_JSON, value)
    return (0 if status == "PASS" else 1), value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("summarize", "audit"):
        p = sub.add_parser(name)
        p.add_argument("--s3tr-plan", required=True)
        p.add_argument("--s3tr-output", required=True)
        p.add_argument("--eval", required=True, help="eval_menu_rl_s3_tr 결과 폴더")
        p.add_argument("--eval-retrained", default=None,
                       help="결정 112: eval_menu_rl_s3_trt 결과 폴더(3GPP 학습 RL — 동결 열 옆에 'RL(3GPP 학습)' 절을 싣는다/다시 계산한다)")
        if name == "summarize":
            p.add_argument("--k15", default=None, help="16000 B K15 폴더(같은 칸 값, 읽기만)")
            p.add_argument("--rl16", default=None, help="16000 B RL 요약 summary.json(읽기만)")
            p.add_argument("--rule16", default=None, help="16000 B 규칙 요약 summary.json(읽기만)")
            p.add_argument("--crosscheck", default=None)
            p.add_argument("--skip-crosscheck", default=None, help="교차 확인을 생략한 이유(요약에 남는다)")
            p.add_argument("--bootstrap-reps", type=int, default=None)
            p.add_argument("--retrained-crosscheck", default=None, help="3GPP 학습 RL 교차 확인 보고(기본 <eval-retrained>/crosscheck.json)")
            p.add_argument("--skip-retrained-crosscheck", default=None, help="3GPP 학습 RL 교차 확인을 생략한 이유(요약에 남는다)")
            p.add_argument("--summary-dir", default=None,
                           help="요약을 쓸 폴더(기본 <eval>/summary — --eval-retrained면 동결 요약을 덮지 않게 새 폴더를 권한다)")
        else:
            p.add_argument("--summary", default=None)
            p.add_argument("--report", default=None, help="audit 보고 경로(기본 <eval>/summary/generalization_audit.json)")
    args = ap.parse_args(argv)
    if args.cmd == "summarize":
        s = summarize(args.s3tr_plan, args.s3tr_output, args.eval, k15_dir=args.k15, rl16=args.rl16, rule16=args.rule16,
                      crosscheck_path=args.crosscheck, skip_crosscheck=args.skip_crosscheck, reps=args.bootstrap_reps,
                      eval_retrained=args.eval_retrained, retrained_crosscheck=args.retrained_crosscheck,
                      skip_retrained_crosscheck=args.skip_retrained_crosscheck, summary_dir=args.summary_dir)
        print(json.dumps(dict(cells=len(s["cells"]), header=s["header"], **({"retrained": True} if "retrained" in s else {})),
                         ensure_ascii=False))
        return 0
    code, value = audit(args.s3tr_plan, args.s3tr_output, args.eval, summary_path=args.summary, report=args.report,
                        eval_retrained=args.eval_retrained)
    print(json.dumps(dict(status=value["status"], findings=value["n_findings"]), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
