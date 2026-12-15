"""결정 97·98 — RL S3 평가의 포착률·절대 차이·BE 비용·행동 분포 요약과 독립 재계산(audit) (DESIGN-agent-policy §7.18).

**판정하지 않는다** — 표만 만든다. 해석·판정은 저자.

입력
----
- RL 평가 기록: `eval_menu_rl_s3.py`의 결과 폴더(`plan.json`, `tasks/*.json`, `samples/*.json.gz`, `compat.json` PASS,
  CPython 교차 확인 보고 `crosscheck.json` PASS — 결정 78, 생략하려면 `--skip-crosscheck "이유"`가 요약에 남는다).
- 분모·기준선: K = 15 S3 상한 기록(`s3_menu_v2_off_…` — `plan.json`·`main/eval_plan.json`·`main/summary/items.csv`·`main/tasks`)과
  K = 14 S3 기록(`s3_menu_v2_…` — P0·AGILE 평가 기록). seed별 값은 평가 기록에서 읽고, `items.csv`의 seed 열·평균·관문 표시와 정확히 같은지
  확인한다(다르면 거부).

통계 정의 (결정 97 그대로 — 기호 풀이는 GLOSSARY §8)
------------------------------------------------
L = 구간 최악 VO STA p95(하네스 구간 KPI, µs로 저장·ms로 표시). 평가 seed e = 19–23(짝 — 같은 seed = 같은 트래픽).

- **포착률**(구간별·판별) = 100 × 평균_e(L_P1\\* − L_RL) / 평균_e(L_P1\\* − L_P2) — **평균끼리의 비**(seed별 비율을 먼저 평균하지 않는다).
  0 % 미만·100 % 초과도 그대로 싣는다.
- **비율을 쓰지 않는 칸**: 분모 평균이 0 이하이거나 결정 28 관문 미충족(상대 +10 % 미만 또는 짝 차이 CI95 하한 ≤ 0 — S3 요약의
  `gate_met`과 같은지 다시 계산해 확인)인 칸은 비율 대신 **절대 차이 ms**(L_RL − L_P1\\*, L_RL − L_P2)와 구간.
- **주표**(알고리즘별): 학습 seed j(n개 — 결정 61의 3개, 결정 118 (라) 뒤 5개)마다 평가 seed 5개 평균으로 값 하나 → n개의 평균과
  **t 구간(자유도 n − 1: n = 3이면 t = 4.303, n = 5이면 2.776 — `t975`)**. 포착률은 분모가 정책 사이에 공통(같은 평가 seed)이라
  "정책별 비의 평균" = "분자 평균의 비"로 같다. 알고리즘마다 n과 학습 seed 집합이 같아야 한다(`train_seed_count` — 섞이면 거부).
- **정책별 구간**(자유도 4, t = 2.776 — 결정 28 계산과 같은 값): 절대 차이는 짝 차이의 t 구간. 포착률은 평균끼리의 비의 **선형화(델타)
  구간** — z_e = ((L_P1\\* − L_RL)_e − r · (L_P1\\* − L_P2)_e) / 평균(L_P1\\* − L_P2), r ± t · sd(z)/√5 (분모의 seed 변동을 함께 넣는다;
  분자만의 짝 차이 구간도 함께 싣는다).
- **보조: 이원 부트스트랩**(탐색적 민감도): 매 반복마다 학습 seed n개(행)와 평가 seed 5개(열)를 각각 복원추출하고, **뽑은 열을 모든
  정책·기준선·분자·분모에 공통으로** 쓴다(정책마다 열을 따로 뽑는 중첩 재표집 금지). 2.5·97.5 백분위(선형 보간). 반복 B = 10,000
  (몬테카를로 정밀도용 계산 설정 — 연구 파라미터가 아니다, `--bootstrap-reps`), 난수 seed는 칸 이름의 SHA-256에서. 반복 중 하나라도
  분모 ≤ 0이면 비율 구간을 만들지 않고 그 수를 적는다.
- **주 기준 = BE 보호 판, 보조 = 원래 판**(결정 98). 둘 다 표로.
- 그 밖: RL − P0, RL − AGILE-LOW·HIGH 절대 차이(같은 주표·정책별·부트스트랩 구간), BE 비용(결정 44·47 — P0 대비 BE 성공 바이트 %,
  평균끼리의 비, 10 % 이상 감소 ⚑), 구간별 행동 분포·끔 비율(결정 83 비고 — 켬·끔 선택을 파라미터 조정과 따로)·BE5 비율·b·결정 67 대체·
  미방문 상태, 16000 B 묶음 완료 p95(결정 73 필수 보조 — S3 요약과 같은 `worst_sta_group_completion_p95_us`).

출력(`<평가 폴더>/summary/`): `summary.json`(정본)·`summary.md`(표)·`capture.csv`·`rl_items.csv`. `audit`는 이 모듈의 요약 함수를 쓰지 않고
기록(결과 JSON·창별 원표본)과 S3 기록에서 다시 계산해 맞댄다 → `audit.json`.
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
from statistics import mean, stdev
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import eval_menu_rl_s3 as ev  # noqa: E402

FORMAT = 1
EXPERIMENT = "rl_capture"
DECISIONS = ["97", "98"]
#: t_{0.975}: 자유도 4 = 2.776(`s3_stage1.ci` — 결정 28 계산과 같은 값), 자유도 2 = 4.303.
T975 = {2: 4.303, 4: 2.776}
#: 학습 seed 수의 범위(결정 118 (라) — 알고리즘 t 구간 자유도 n − 1). 자유도 2·4 밖의 t 값은 `pedca_sim.harness.report.T_CRIT_95`(교과서 표,
#: 소수 3자리 — 그 표의 자유도 2·4 = 4.303·2.776으로 `T975`와 같다, 시험이 고정). 상한 10은 audit의 독립 t 표(자유도 1–9)에 맞춘 것.
TRAIN_SEEDS_MIN, TRAIN_SEEDS_MAX = 2, 10
#: 결정 98: BE 보호 판이 주 기준, 원래 판은 보조.
VARIANTS = ("beguard", "original")
PRIMARY_VARIANT = "beguard"
VARIANT_TEXT = {"beguard": "BE 보호 판(주)", "original": "원래 판(보조)"}
#: 결정 28 관문 문턱(S3 상한 러너와 같은 값).
GATE_THRESHOLD_PCT = 10.0
#: 결정 47: P0 대비 BE 성공 바이트 10 % 이상 감소 표시.
BE_FLAG_PCT = -10.0
BOOTSTRAP_REPS = 10_000
BOOT_Q = (2.5, 97.5)
#: 기준 정책 — P1*·P2는 판마다, P0·AGILE은 판과 무관(K14 S3 평가 기록).
REFERENCE_POLICIES = ("P0", "AGILE-LOW", "AGILE-HIGH")
SUMMARY_DIR = "summary"
CSV_CAPTURE = "capture.csv"
CSV_ITEMS = "rl_items.csv"


# ======================================================================
# 통계 — 순수 함수 (시험이 손 계산과 맞댄다)
# ======================================================================
def t975(df: int) -> float:
    """t_{0.975}(자유도 df) — 자유도 2·4는 `T975`(처음부터 쓴 값 그대로), 그 밖은 `pedca_sim.harness.report.T_CRIT_95`(df 1–30)."""
    if df in T975:
        return T975[df]
    from pedca_sim.harness.report import T_CRIT_95

    if df not in T_CRIT_95:
        raise ValueError(f"t 분위 표 밖의 자유도 {df} (표 {sorted(T_CRIT_95)})")
    return T_CRIT_95[df]


def t_table(train_df: int) -> dict:
    """요약에 싣는 t 값 — 쓴 자유도만: 평가 seed 5개(자유도 4)와 알고리즘 t 구간(자유도 n − 1). n = 3이면 {2, 4}(이 일반화 전과 같은 값)."""
    return {str(k): t975(k) for k in sorted({4, train_df})}


def train_seed_count(plan_or_policies) -> int:
    """알고리즘마다 같은 학습 seed 수 n(결정 118 (라) — 3 또는 5, 일반적으로 2–10)을 돌려준다.

    거부(ValueError): 정책이 없음, 한 알고리즘 안의 학습 seed 중복, 알고리즘마다 n이 다름(섞인 n — 알고리즘 t 구간의 자유도가 갈린다),
    알고리즘마다 학습 seed 집합이 다름, n이 `TRAIN_SEEDS_MIN`–`TRAIN_SEEDS_MAX` 밖."""
    policies = plan_or_policies["policies"] if isinstance(plan_or_policies, dict) else plan_or_policies
    seeds = {}
    for p in policies:
        seeds.setdefault(p["algo"], []).append(p["train_seed"])
    if not seeds:
        raise ValueError("정책이 없다")
    for algo, ss in seeds.items():
        if len(set(ss)) != len(ss):
            raise ValueError(f"{algo}: 같은 학습 seed의 정책이 둘 이상이다 {sorted(ss)}")
    sizes = {a: len(ss) for a, ss in sorted(seeds.items())}
    if len(set(sizes.values())) != 1:
        raise ValueError(f"알고리즘마다 학습 seed 수가 다르다 {sizes} — 섞인 n은 받지 않는다(알고리즘 t 구간의 자유도가 갈린다, 결정 118)")
    sets = {a: sorted(ss) for a, ss in sorted(seeds.items())}
    if len({tuple(v) for v in sets.values()}) != 1:
        raise ValueError(f"알고리즘마다 학습 seed 집합이 다르다 {sets}")
    n = next(iter(sizes.values()))
    if not TRAIN_SEEDS_MIN <= n <= TRAIN_SEEDS_MAX:
        raise ValueError(f"알고리즘마다 학습 seed {TRAIN_SEEDS_MIN}–{TRAIN_SEEDS_MAX}개의 정책이어야 한다 (계획 {sizes})")
    return n


def t_interval(values, df: int) -> dict:
    """평균과 Student t 구간(95 %). 표본 수 = df + 1이어야 한다."""
    xs = [float(x) for x in values]
    if len(xs) != df + 1:
        raise ValueError(f"자유도 {df}의 t 구간에는 표본 {df + 1}개가 필요하다 (받은 {len(xs)})")
    m = mean(xs)
    sd = stdev(xs)
    half = t975(df) * sd / math.sqrt(len(xs))
    return dict(n=len(xs), df=df, mean=m, sd=sd, half=half, low=m - half, high=m + half)


def capture_pct(p1, p2, rl) -> float | None:
    """포착률(%) = 100 × 평균(P1* − RL) / 평균(P1* − P2) — 평균끼리의 비. 분모 ≤ 0이면 None."""
    den = mean(a - b for a, b in zip(p1, p2))
    if not den > 0:
        return None
    return 100.0 * mean(a - c for a, c in zip(p1, rl)) / den


def capture_eval_interval(p1, p2, rl) -> dict | None:
    """정책 하나의 포착률 평가 seed 구간(자유도 4) — 평균끼리 비의 선형화(델타) 구간(모듈 독스트링)."""
    a = [x - y for x, y in zip(p1, rl)]
    b = [x - y for x, y in zip(p1, p2)]
    den = mean(b)
    if not den > 0:
        return None
    r = mean(a) / den
    z = [(ai - r * bi) / den for ai, bi in zip(a, b)]
    half = t975(len(z) - 1) * stdev(z) / math.sqrt(len(z))
    return dict(pct=100 * r, low=100 * (r - half), high=100 * (r + half), half=100 * half, df=len(z) - 1)


def quantile(values, q: float) -> float:
    """선형 보간 백분위(`pedca_sim.metrics.percentile`와 같은 규칙)."""
    xs = sorted(values)
    rank = q / 100.0 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo)) if lo != hi else float(xs[lo])


def boot_seed(key: str) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest()[:16], 16)


def bootstrap_two_way(rl_rows, refs: dict, *, reps: int, seed: int, ratio=("P1star", "P2")) -> dict:
    """이원 부트스트랩(모듈 독스트링). `rl_rows` = 학습 seed(행) × 평가 seed(열) 행렬, `refs` = {기준 이름: 열 값}.

    매 반복: 행 R개·열 C개를 각각 복원추출(`random.Random(seed)`의 `randrange` — 행 R번 다음 열 C번), **같은 열**을 RL과 모든 기준에 쓴다.
    반환: 기준마다 RL − 기준 평균 차이의 백분위 구간, `ratio`의 두 기준이 있으면 포착률 구간(분모 ≤ 0인 반복이 있으면 None과 그 수).
    """
    R, C = len(rl_rows), len(rl_rows[0])
    rng = random.Random(seed)
    diffs = {name: [] for name in refs}
    caps, dens, nonpos = [], [], 0
    for _ in range(reps):
        rows = [rng.randrange(R) for _ in range(R)]
        cols = [rng.randrange(C) for _ in range(C)]
        rl_bar = sum(rl_rows[r][c] for r in rows for c in cols) / (R * C)
        bars = {name: sum(v[c] for c in cols) / C for name, v in refs.items()}
        for name in refs:
            diffs[name].append(rl_bar - bars[name])
        if ratio and ratio[0] in bars and ratio[1] in bars:
            den = bars[ratio[0]] - bars[ratio[1]]
            dens.append(den)
            if den > 0:
                caps.append(100.0 * (bars[ratio[0]] - rl_bar) / den)
            else:
                nonpos += 1
    out = dict(reps=reps, seed=seed, diffs={name: dict(low=quantile(v, BOOT_Q[0]), high=quantile(v, BOOT_Q[1]))
                                            for name, v in diffs.items()})
    if dens:
        out["denominator"] = dict(low=quantile(dens, BOOT_Q[0]), median=quantile(dens, 50.0),
                                  high=quantile(dens, BOOT_Q[1]), min=min(dens), nonpositive_reps=nonpos)
        out["capture"] = (None if nonpos else dict(low=quantile(caps, BOOT_Q[0]), high=quantile(caps, BOOT_Q[1])))
    return out


def gate_met(p1, p2) -> tuple[bool, float | None, dict]:
    """결정 28 관문 수치 조건(S3 상한 러너와 같은 규칙): 상대 +10 % 이상이고 짝 차이 CI95 하한 > 0."""
    delta = t_interval([a - b for a, b in zip(p1, p2)], 4)
    base = mean(p2)
    rel = None if base == 0 else 100 * (mean(p1) - base) / base
    return (rel is not None and rel >= GATE_THRESHOLD_PCT and delta["low"] > 0), rel, delta


# ======================================================================
# 자료 읽기
# ======================================================================
def phase_labels(scenario: str) -> list[str]:
    return [f"p{i + 1}-{c.replace('_', '-')}" for i, c in enumerate(ev.PHASE_COMPOSITIONS[scenario])]


def _p95(result) -> dict:
    return {p["label"]: p["worst_vo_p95_us"] for p in result["phases"]}


def _be(result) -> dict:
    out = {p["label"]: p["be_success_bytes"]["total"] for p in result["phases"]}
    out["whole"] = result["whole"]["be_success_bytes"]["total"]
    return out


def _group(result):
    g = result.get("group_diagnostics")
    return None if not g else g.get("worst_sta_group_completion_p95_us")


def load_items(path) -> dict:
    """K15 `items.csv`의 16000 B 메뉴 K15 행 → {(판, 정책, 시나리오, 구간): 행}."""
    rows = list(csv.DictReader(Path(path).open(encoding="utf-8")))
    out = {}
    for r in rows:
        if r["payload"] == str(ev.PAYLOAD) and r["menu"] == "k15":
            out[(r["variant"], r["policy"], r["scenario"], r["phase"])] = r
    return out


def load_baselines(k15_dir, k14_dir) -> dict:
    """S3 기록 → {"values": {(판|None, 정책, 시나리오): {seed: 결과}}, "records": {...: (경로, task, sha)}, "items": …}."""
    index = ev.baseline_index(k15_dir, k14_dir)
    values, recs = {}, {}
    for (variant, policy, scenario, seed), entry in sorted(index.items(), key=lambda kv: str(kv[0])):
        if variant is not None and variant not in VARIANTS:
            continue
        if policy not in ("P1star", "P2") + REFERENCE_POLICIES:
            continue
        record = ev.read_baseline_record(entry, variant=variant, policy=policy, scenario=scenario, seed=seed)
        values.setdefault((variant, policy, scenario), {})[seed] = record["result"]
        recs[f"{variant or '-'}|{policy}|{scenario}|{seed}"] = dict(path=ev.rel(entry["path"]), task_id=entry["task_id"],
                                                                    result_sha=record["result_sha"])
    items_path = ev.k15_paths(k15_dir)["items"]
    return dict(values=values, records=recs, items=load_items(items_path), items_sha256=cs.file_sha(items_path),
                eval_plan_sha256=cs.file_sha(ev.k15_paths(k15_dir)["eval_plan"]))


def check_items(base) -> dict:
    """평가 기록에서 읽은 seed 값이 K15 `items.csv`(seed 열·평균·관문 표시·BE 평균)와 정확히 같은가. 다르면 ValueError."""
    items, values = base["items"], base["values"]
    checked = 0
    for variant in VARIANTS:
        for scenario in ev.SCENARIOS:
            for policy in ("P0", "P1star", "P2"):
                src = values[(None if policy == "P0" else variant, policy, scenario)]
                for label in phase_labels(scenario):
                    row = items[(variant, policy, scenario, label)]
                    seeds = [_p95(src[s])[label] for s in ev.EVAL_SEEDS]
                    want = [float(row[f"p95_seed{s}_us"]) for s in ev.EVAL_SEEDS]
                    if seeds != want or mean(seeds) != float(row["p95_mean_us"]):
                        raise ValueError(f"items.csv와 기록의 p95 불일치: {variant} {policy} {scenario} {label}")
                    if float(row["be_success_bytes_mean"]) != mean(_be(src[s])[label] for s in ev.EVAL_SEEDS):
                        raise ValueError(f"items.csv와 기록의 BE 바이트 불일치: {variant} {policy} {scenario} {label}")
                    checked += 1
                whole = items[(variant, policy, scenario, "whole")]
                if float(whole["be_success_bytes_mean"]) != mean(_be(src[s])["whole"] for s in ev.EVAL_SEEDS):
                    raise ValueError(f"items.csv와 기록의 BE 바이트(전체) 불일치: {variant} {policy} {scenario}")
                groups = [_group(src[s]) for s in ev.EVAL_SEEDS]
                if whole["group_completion_p95_mean_us"] and float(whole["group_completion_p95_mean_us"]) != mean(groups):
                    raise ValueError(f"items.csv와 기록의 묶음 완료 p95 불일치: {variant} {policy} {scenario}")
    return dict(status="PASS", cells_checked=checked)


def load_rl(plan, out) -> dict:
    """평가 기록 → {(정책, 시나리오): {seed: 결과}} (검증 통과 기록만, 하나라도 없으면 거부)."""
    records = ev.load_records(plan, out, plan["subsets"]["evaluation"])
    data, shas = {}, {}
    for tid, rec in records.items():
        t = rec["task"]
        data.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = rec["result"]
        shas[tid] = rec["result_sha"]
    return dict(values=data, shas=shas)


# ======================================================================
# 표 계산
# ======================================================================
def _col(results: dict, fn, label=None) -> list:
    return [fn(results[s]) if label is None else fn(results[s])[label] for s in ev.EVAL_SEEDS]


def _complete(xs) -> bool:
    return all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in xs)


def policy_groups(plan) -> dict:
    """{알고리즘: [정책 항목(학습 seed 순)]}."""
    out = {}
    for p in sorted(plan["policies"], key=lambda p: (p["algo"], p["train_seed"])):
        out.setdefault(p["algo"], []).append(p)
    return out


def comparison_block(rl_by_policy: dict, refs: dict, *, key: str, reps: int, ratio: bool) -> dict:
    """한 칸·한 알고리즘의 블록 — 정책별(자유도 4)·알고리즘(자유도 n − 1, 학습 seed n ≥ 2개 — n = 3이면 2)·이원 부트스트랩.
    `refs` = {이름: 열 값 5개}. 정책이 1개뿐이면 알고리즘 t 구간은 None."""
    names = list(rl_by_policy)
    per = {}
    for name in names:
        rl = rl_by_policy[name]
        row = dict(rl_mean_us=mean(rl), rl_us=rl,
                   diffs={ref: t_interval([a - b for a, b in zip(rl, v)], 4) for ref, v in refs.items()})
        if ratio:
            row["capture_pct"] = capture_pct(refs["P1star"], refs["P2"], rl)
            row["capture_eval_interval"] = capture_eval_interval(refs["P1star"], refs["P2"], rl)
            row["numerator_us"] = t_interval([a - b for a, b in zip(refs["P1star"], rl)], 4)
        per[name] = row
    block = dict(policies=per,
                 diffs={ref: t_interval([per[n]["diffs"][ref]["mean"] for n in names], len(names) - 1)
                        for ref in refs} if len(names) >= 2 else None)
    if ratio:
        caps = [per[n]["capture_pct"] for n in names]
        block["capture"] = (t_interval(caps, len(names) - 1) if len(names) >= 2 and None not in caps else None)
    block["bootstrap"] = (bootstrap_two_way([rl_by_policy[n] for n in names], refs, reps=reps, seed=boot_seed(key),
                                            ratio=("P1star", "P2") if ratio else None)
                          if len(names) >= 1 else None)
    block["bootstrap_key"] = key
    return block


def capture_tables(plan, rl, base, *, reps: int) -> list[dict]:
    """판 × 시나리오 × 구간 칸 — 분모(P1* − P2), 칸 종류(ratio/ms), 알고리즘 블록."""
    groups = policy_groups(plan)
    items = base["items"]
    cells = []
    for variant in VARIANTS:
        for scenario in ev.SCENARIOS:
            p1r = base["values"][(variant, "P1star", scenario)]
            p2r = base["values"][(variant, "P2", scenario)]
            for k, label in enumerate(phase_labels(scenario)):
                p1, p2 = _col(p1r, _p95, label), _col(p2r, _p95, label)
                met, rel_pct, delta = gate_met(p1, p2)
                items_met = items[(variant, "P1star", scenario, label)]["gate_met"] == "true"
                if met != items_met:
                    raise ValueError(f"결정 28 관문 재계산이 S3 요약과 다르다: {variant} {scenario} {label}")
                den = mean(a - b for a, b in zip(p1, p2))
                ratio = met and den > 0
                reason = None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met")
                refs = {"P1star": p1, "P2": p2}
                algos = {}
                for algo, pols in groups.items():
                    rl_by = {p["name"]: _col(rl["values"][(p["name"], scenario)], _p95, label) for p in pols}
                    if not all(_complete(v) for v in rl_by.values()):
                        algos[algo] = dict(incomplete=True)
                        continue
                    algos[algo] = comparison_block(rl_by, refs, key=f"97|{variant}|{scenario}|{label}|{algo}", reps=reps,
                                                   ratio=ratio)
                cells.append(dict(
                    variant=variant, scenario=scenario, phase=label, composition=ev.PHASE_COMPOSITIONS[scenario][k],
                    p1star_item=items[(variant, "P1star", scenario, label)]["item"],
                    p2_item=items[(variant, "P2", scenario, label)]["item"],
                    p1star_us=p1, p2_us=p2, p1star_mean_us=mean(p1), p2_mean_us=mean(p2),
                    denominator=dict(mean_us=den, paired=delta, relative_pct=rel_pct, gate_met=met),
                    kind="ratio" if ratio else "ms", ms_reason=reason, algos=algos))
    return cells


def reference_tables(plan, rl, base, *, reps: int) -> list[dict]:
    """RL − P0·AGILE-LOW·AGILE-HIGH 절대 차이(판과 무관)."""
    groups = policy_groups(plan)
    out = []
    for scenario in ev.SCENARIOS:
        for label in phase_labels(scenario):
            refs = {p: _col(base["values"][(None, p, scenario)], _p95, label) for p in REFERENCE_POLICIES}
            algos = {}
            for algo, pols in groups.items():
                rl_by = {p["name"]: _col(rl["values"][(p["name"], scenario)], _p95, label) for p in pols}
                if not all(_complete(v) for v in rl_by.values()):
                    algos[algo] = dict(incomplete=True)
                    continue
                algos[algo] = comparison_block(rl_by, refs, key=f"97ref|{scenario}|{label}|{algo}", reps=reps, ratio=False)
            out.append(dict(scenario=scenario, phase=label, reference_us=refs,
                            reference_mean_us={p: mean(v) for p, v in refs.items()}, algos=algos))
    return out


def _pct_vs(values, ref) -> float | None:
    base = mean(ref)
    return None if base == 0 else 100.0 * (mean(values) - base) / base


def be_tables(plan, rl, base) -> list[dict]:
    """BE 비용(결정 44·47): P0 대비 BE 성공 바이트 %(평균끼리), 정책별 짝 차이(자유도 4), 알고리즘 평균 %(자유도 n − 1), ⚑."""
    groups = policy_groups(plan)
    out = []
    for scenario in ev.SCENARIOS:
        for label in phase_labels(scenario) + ["whole"]:
            p0 = _col(base["values"][(None, "P0", scenario)], _be, label)
            refs = {f"{v}|{p}": _pct_vs(_col(base["values"][(v, p, scenario)], _be, label), p0)
                    for v in VARIANTS for p in ("P1star", "P2")}
            refs.update({p: _pct_vs(_col(base["values"][(None, p, scenario)], _be, label), p0) for p in REFERENCE_POLICIES[1:]})
            algos = {}
            for algo, pols in groups.items():
                per = {}
                for p in pols:
                    v = _col(rl["values"][(p["name"], scenario)], _be, label)
                    pct = _pct_vs(v, p0)
                    per[p["name"]] = dict(mean_bytes=mean(v), pct_vs_p0=pct,
                                          paired_bytes=t_interval([a - b for a, b in zip(v, p0)], 4),
                                          flag=pct is not None and pct <= BE_FLAG_PCT)
                pcts = [per[p["name"]]["pct_vs_p0"] for p in pols]
                agg = t_interval(pcts, len(pcts) - 1) if len(pcts) >= 2 and None not in pcts else None
                algos[algo] = dict(policies=per, pct_vs_p0=agg,
                                   flag=agg is not None and agg["mean"] <= BE_FLAG_PCT)
            out.append(dict(scenario=scenario, phase=label, p0_mean_bytes=mean(p0), reference_pct_vs_p0=refs,
                            algos=algos))
    return out


def group_tables(plan, rl, base) -> list[dict]:
    """16000 B 묶음 완료 p95(결정 73, 측정 구간 전체 [1, 18) s) — RL 대 P0·P1*·P2(판별)."""
    groups = policy_groups(plan)
    out = []
    for scenario in ev.SCENARIOS:
        refs = {"P0": _col(base["values"][(None, "P0", scenario)], _group)}
        for v in VARIANTS:
            for p in ("P1star", "P2"):
                refs[f"{v}|{p}"] = _col(base["values"][(v, p, scenario)], _group)
        algos = {}
        for algo, pols in groups.items():
            rl_by = {p["name"]: _col(rl["values"][(p["name"], scenario)], _group) for p in pols}
            if not all(_complete(v) for v in rl_by.values()) or not all(_complete(v) for v in refs.values()):
                algos[algo] = dict(incomplete=True,
                                   missing=[n for n, v in rl_by.items() if not _complete(v)])
                continue
            per = {n: dict(mean_us=mean(v), interval=t_interval(v, 4),
                           diffs={r: t_interval([a - b for a, b in zip(v, rv)], 4) for r, rv in refs.items()})
                   for n, v in rl_by.items()}
            algos[algo] = dict(policies=per, mean_us=t_interval([per[n]["mean_us"] for n in rl_by], len(rl_by) - 1)
                               if len(rl_by) >= 2 else None,
                               diffs={r: t_interval([per[n]["diffs"][r]["mean"] for n in rl_by], len(rl_by) - 1)
                                      for r in refs} if len(rl_by) >= 2 else None)
        out.append(dict(scenario=scenario, reference_mean_us={r: mean(v) if _complete(v) else None
                                                              for r, v in refs.items()}, algos=algos))
    return out


def _action_agg(summaries: list[dict], item_names, off_items, be5_items) -> dict:
    """결정 요약 여러 개(같은 구간)를 더한다 — 비율은 결정 수 기준."""
    n = sum(s["decisions"] for s in summaries)
    chosen = sum(s["chosen"] for s in summaries)
    counts = {name: sum(s["items"][name] for s in summaries) for name in item_names}
    off = sum(s["off"] for s in summaries)
    be5 = sum(s["be5"] for s in summaries)
    on = chosen - off
    b_n = sum(s["b_n"] for s in summaries)
    imputed_max = [s["imputed_max_us"] for s in summaries if s["imputed_max_us"] is not None]
    return dict(decisions=n, chosen=chosen, item_share={k: (v / chosen if chosen else None) for k, v in counts.items()},
                item_counts=counts, off_share=off / chosen if chosen else None,
                be5_share=be5 / chosen if chosen else None, be5_share_of_on=be5 / on if on else None,
                unseen=sum(s["unseen"] for s in summaries), tie=sum(s["tie"] for s in summaries),
                switches=sum(s["switches"] for s in summaries),
                b_mean=sum(s["b_sum"] for s in summaries) / b_n if b_n else None,
                imputed_windows=sum(s["imputed_windows"] for s in summaries),
                imputed_max_us=max(imputed_max) if imputed_max else None)


def action_tables(plan, rl) -> list[dict]:
    """구간별 행동 분포(결정 83 비고 — 끔 비율을 따로), 정책별(평가 seed 5개 합)·알고리즘별(정책 n개 합)."""
    groups = policy_groups(plan)
    out = []
    any_result = next(iter(next(iter(rl["values"].values())).values()))
    names, off_items, be5_items = any_result["item_names"], any_result["off_items"], any_result["be5_items"]
    for scenario in ev.SCENARIOS:
        for label in phase_labels(scenario) + ["whole"]:
            algos = {}
            for algo, pols in groups.items():
                per = {p["name"]: _action_agg([rl["values"][(p["name"], scenario)][s]["decision_summary"][label]
                                               for s in ev.EVAL_SEEDS], names, off_items, be5_items) for p in pols}
                allsum = _action_agg([rl["values"][(p["name"], scenario)][s]["decision_summary"][label]
                                      for p in pols for s in ev.EVAL_SEEDS], names, off_items, be5_items)
                algos[algo] = dict(policies=per, all=allsum)
            out.append(dict(scenario=scenario, phase=label, algos=algos))
    return out


def rl_value_table(plan, rl) -> dict:
    out = {}
    for p in plan["policies"]:
        for scenario in ev.SCENARIOS:
            res = rl["values"][(p["name"], scenario)]
            for label in phase_labels(scenario):
                out[f"{p['name']}|{scenario}|{label}"] = _col(res, _p95, label)
    return out


def build_summary(plan, out, rl, base, *, compat, crosscheck, items_check, reps) -> dict:
    n = train_seed_count(plan)
    return dict(
        format=FORMAT, experiment=EXPERIMENT, decisions=DECISIONS, judgement="none — tables only (interpretation: author)",
        plan_sha=ev.plan_sha(plan), eval_dir=ev.rel(out), source_git_commit=plan["git_commit"],
        baselines=dict(plan["baselines"], items_sha256=base["items_sha256"], eval_plan_sha256=base["eval_plan_sha256"],
                       records=base["records"]),
        records=rl["shas"], checks=dict(compat=compat, crosscheck=crosscheck, items_consistency=items_check),
        statistics=dict(
            capture="100 * mean_e(L_P1* - L_RL) / mean_e(L_P1* - L_P2), means over the paired eval seeds 19-23 "
                    "(no per-seed ratios); L = phase worst VO STA p95",
            ms_cells="denominator <= 0 or decision-28 gate not met -> absolute differences L_RL - L_P1*, L_RL - L_P2",
            main=f"per algorithm: one value per training seed (mean over 5 eval seeds), mean of {n} with t interval df {n - 1}",
            per_policy="t interval df 4 over eval seeds (paired differences); capture: linearized (delta) interval of "
                       "the ratio of means, z_e = ((P1*-RL)_e - r (P1*-P2)_e) / mean(P1*-P2)",
            bootstrap="two-way: resample training seeds (rows) and eval seeds (columns) with replacement; the same "
                      "columns are applied to every policy, baseline, numerator and denominator; percentile 2.5/97.5; "
                      "no ratio interval if any replicate denominator <= 0; exploratory sensitivity",
            t=t_table(n - 1), bootstrap_reps=reps, primary_variant=PRIMARY_VARIANT,
            be_flag_pct=BE_FLAG_PCT, gate_threshold_pct=GATE_THRESHOLD_PCT),
        policies=[dict(name=p["name"], algo=p["algo"], train_seed=p["train_seed"], checkpoint_sha256=p["checkpoint_sha256"])
                  for p in plan["policies"]],
        rl_p95_us=rl_value_table(plan, rl),
        capture=capture_tables(plan, rl, base, reps=reps),
        references=reference_tables(plan, rl, base, reps=reps),
        be_cost=be_tables(plan, rl, base),
        group_completion=group_tables(plan, rl, base),
        actions=action_tables(plan, rl),
    )


# ======================================================================
# 표 쓰기
# ======================================================================
def _ms(us, d=2) -> str:
    return "—" if us is None else f"{us / 1e3:.{d}f}"


def _iv_ms(iv, d=2, signed=True) -> str:
    if iv is None:
        return "—"
    f = (lambda x: f"{x / 1e3:+.{d}f}") if signed else (lambda x: f"{x / 1e3:.{d}f}")
    return f"{f(iv['mean'])} [{f(iv['low'])}, {f(iv['high'])}]"


def _iv_pct(iv, d=1) -> str:
    if iv is None:
        return "—"
    m = iv.get("mean", iv.get("pct"))
    return f"{m:.{d}f} [{iv['low']:.{d}f}, {iv['high']:.{d}f}]"


def _boot(b, key=None, ms=True) -> str:
    if b is None:
        return "—"
    if key is None:
        c = b.get("capture")
        if c is None:
            den = b.get("denominator") or {}
            return f"없음(분모 ≤ 0 반복 {den.get('nonpositive_reps')})"
        return f"[{c['low']:.1f}, {c['high']:.1f}]"
    d = b["diffs"][key]
    return f"[{d['low'] / 1e3:+.2f}, {d['high'] / 1e3:+.2f}]" if ms else f"[{d['low']:.1f}, {d['high']:.1f}]"


def markdown(s) -> str:
    n = train_seed_count(s["policies"])
    df = n - 1
    L = [f"# RL S3 평가 — 포착률·절대 차이 (결정 97·98, 표만 — 판정 없음)", "",
         f"- 계획 SHA `{s['plan_sha'][:12]}…`, 평가 기록 {len(s['records'])}개, 소스 커밋 `{(s['source_git_commit'] or '')[:9]}`.",
         f"- 점검: 관문 compat **{s['checks']['compat']}** · CPython 교차 확인 **{s['checks']['crosscheck']}** · "
         f"S3 기록 ↔ items.csv **{s['checks']['items_consistency']['status']}**({s['checks']['items_consistency']['cells_checked']}칸).",
         "- L = 구간 최악 VO STA p95(ms). 포착률 = 100 × 평균(L_P1\\* − L_RL) / 평균(L_P1\\* − L_P2), 평가 seed 19–23 짝의 평균끼리. "
         f"주 = 알고리즘별 학습 seed {n}개 평균 [t 구간 자유도 {df}, t = {t975(df)}], 정책별 [자유도 4, t = {T975[4]}], 부트스트랩 = 이원"
         f"(학습 seed·평가 seed, 공통 열) {s['statistics']['bootstrap_reps']}회 2.5–97.5 % — 탐색적.",
         "- 비율을 쓰지 않는 칸(분모 ≤ 0 또는 결정 28 관문 미충족)은 RL − P1\\*, RL − P2 절대 차이(ms).",
         f"- 주표 t 구간(자유도 {df}) = 평가 seed 19–23 고정 조건에서 학습 seed {n}개 변동만, 정책별(자유도 4) = 평가 seed 5개 델타 근사, "
         f"이원 부트스트랩 = 공통 열 재표집 탐색적 민감도. 범위: 두 시나리오·16000 B·학습 seed {n}.", ""]
    for variant in VARIANTS:
        L += [f"## {VARIANT_TEXT[variant]} — 포착률·절대 차이", "",
              "| 시나리오 | 구간 | P1\\* / P2 (ms) | 분모 P1\\* − P2 (ms) [CI] · 관문 | 알고리즘 | "
              f"포착률 % [t df{df}] | 부트스트랩 | RL − P1\\* ms [t df{df}] | RL − P2 ms [t df{df}] | "
              "정책별 포착률 % [df4] 또는 RL − P2 ms |", "|---|---|---|---|---|---:|---|---:|---:|---|"]
        for c in (c for c in s["capture"] if c["variant"] == variant):
            den = c["denominator"]
            rel_text = "" if den["relative_pct"] is None else f" ({den['relative_pct']:+.1f} %)"
            gate_text = "충족" if den["gate_met"] else "미충족"
            head = (f"| {c['scenario']} | {c['phase']} | {c['p1star_item']} {_ms(c['p1star_mean_us'])} / {c['p2_item']} "
                    f"{_ms(c['p2_mean_us'])} | {_iv_ms(den['paired'])} · {gate_text}{rel_text} |")
            for algo, blk in c["algos"].items():
                if blk.get("incomplete"):
                    L.append(head + f" {ev.ALGO_LABEL[algo]} | 값 누락 | | | | |")
                    continue
                if c["kind"] == "ratio":
                    cap = _iv_pct(blk["capture"])
                    boot = _boot(blk["bootstrap"])
                    per = ", ".join(f"{n} {_iv_pct(v['capture_eval_interval'])}" for n, v in blk["policies"].items())
                else:
                    cap, boot, per = f"— ({'분모 ≤ 0' if c['ms_reason'] == 'denominator <= 0' else '관문 미충족'})", \
                        f"P1\\* {_boot(blk['bootstrap'], 'P1star')} · P2 {_boot(blk['bootstrap'], 'P2')}", \
                        ", ".join(f"{n} {_iv_ms(v['diffs']['P2'])}" for n, v in blk["policies"].items()) + " (RL − P2)"
                L.append(head + f" {ev.ALGO_LABEL[algo]} | {cap} | {boot} | {_iv_ms(blk['diffs']['P1star'])} | "
                         f"{_iv_ms(blk['diffs']['P2'])} | {per} |")
                head = "| | | | |"
        L.append("")
    L += [f"## RL − P0·AGILE (ms, 판과 무관 — 알고리즘별 [t df{df}], 부트스트랩)", "",
          "| 시나리오 | 구간 | P0 / AGILE-LOW / AGILE-HIGH (ms) | 알고리즘 | RL − P0 | RL − AGILE-LOW | RL − AGILE-HIGH | 부트스트랩 (P0 · LOW) |",
          "|---|---|---|---|---:|---:|---:|---|"]
    for r in s["references"]:
        m = r["reference_mean_us"]
        head = f"| {r['scenario']} | {r['phase']} | {_ms(m['P0'])} / {_ms(m['AGILE-LOW'])} / {_ms(m['AGILE-HIGH'])} |"
        for algo, blk in r["algos"].items():
            if blk.get("incomplete"):
                L.append(head + f" {ev.ALGO_LABEL[algo]} | 값 누락 | | | |")
            else:
                L.append(head + f" {ev.ALGO_LABEL[algo]} | {_iv_ms(blk['diffs']['P0'])} | {_iv_ms(blk['diffs']['AGILE-LOW'])} | "
                         f"{_iv_ms(blk['diffs']['AGILE-HIGH'])} | {_boot(blk['bootstrap'], 'P0')} · "
                         f"{_boot(blk['bootstrap'], 'AGILE-LOW')} |")
            head = "| | | |"
    L += ["", "## BE 비용 (결정 44·47 — P0 대비 BE 성공 바이트 %, 평균끼리; ⚑ = 10 % 이상 감소)", "",
          f"| 시나리오 | 구간 | P0 (MB) | 기준 % (보호 P1\\*/P2 · 원래 P1\\*/P2 · LOW/HIGH) | 알고리즘 | RL % [t df{df}] | 정책별 % |",
          "|---|---|---:|---|---|---:|---|"]
    for r in s["be_cost"]:
        ref = r["reference_pct_vs_p0"]

        def f(x):
            return "—" if x is None else f"{x:+.1f}"
        head = (f"| {r['scenario']} | {r['phase']} | {r['p0_mean_bytes'] / 1e6:.2f} | {f(ref['beguard|P1star'])}/"
                f"{f(ref['beguard|P2'])} · {f(ref['original|P1star'])}/{f(ref['original|P2'])} · "
                f"{f(ref['AGILE-LOW'])}/{f(ref['AGILE-HIGH'])} |")
        for algo, blk in r["algos"].items():
            agg = blk["pct_vs_p0"]
            per = ", ".join(f"{n} {f(v['pct_vs_p0'])}{' ⚑' if v['flag'] else ''}" for n, v in blk["policies"].items())
            L.append(head + f" {ev.ALGO_LABEL[algo]} | {_iv_pct(agg)}{' ⚑' if blk['flag'] else ''} | {per} |")
            head = "| | | | |"
    L += ["", "## 16000 B 묶음 완료 p95 (결정 73 필수 보조, 측정 구간 전체, ms)", "",
          f"| 시나리오 | P0 · 보호 P1\\*/P2 · 원래 P1\\*/P2 | 알고리즘 | RL [t df{df}] | RL − 보호 P2 | RL − 원래 P2 | RL − P0 |",
          "|---|---|---|---:|---:|---:|---:|"]
    for r in s["group_completion"]:
        m = r["reference_mean_us"]
        head = (f"| {r['scenario']} | {_ms(m['P0'])} · {_ms(m['beguard|P1star'])}/{_ms(m['beguard|P2'])} · "
                f"{_ms(m['original|P1star'])}/{_ms(m['original|P2'])} |")
        for algo, blk in r["algos"].items():
            if blk.get("incomplete"):
                L.append(head + f" {ev.ALGO_LABEL[algo]} | 값 누락 {blk.get('missing')} | | | |")
            else:
                L.append(head + f" {ev.ALGO_LABEL[algo]} | {_iv_ms(blk['mean_us'], signed=False)} | "
                         f"{_iv_ms(blk['diffs']['beguard|P2'])} | {_iv_ms(blk['diffs']['original|P2'])} | "
                         f"{_iv_ms(blk['diffs']['P0'])} |")
            head = "| | |"
    L += ["", "'프레임 단위로도 줄었다'는 결정 62 기준(독립 seed 재현)을 통과한 곳에서만 쓴다(결정 73) — 이 표는 평가 seed 19–23뿐이다.", "",
          f"## 행동 분포 (결정 83 비고 — 끔 비율을 파라미터 조정과 따로; 알고리즘별 정책 {n}개 × 평가 seed 5개 합)", "",
          "| 시나리오 | 구간 | 알고리즘 | 결정 | 끔 % | BE5 % (켬 중) | 상위 항목 | 바꿈 | 미방문 | 동률 | b 평균 | 결정 67 대체 창 |",
          "|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|"]
    for r in s["actions"]:
        for algo, blk in r["algos"].items():
            a = blk["all"]
            top = sorted(((v, k) for k, v in a["item_counts"].items() if v), reverse=True)[:3]
            topt = ", ".join(f"{k} {100 * v / a['chosen']:.0f} %" for v, k in top) if a["chosen"] else "—"
            pct = (lambda x: "—" if x is None else f"{100 * x:.1f}")
            b_text = "—" if a["b_mean"] is None else f"{a['b_mean']:.2f}"
            L.append(f"| {r['scenario']} | {r['phase']} | {ev.ALGO_LABEL[algo]} | {a['decisions']} | {pct(a['off_share'])} | "
                     f"{pct(a['be5_share_of_on'])} | {topt} | {a['switches']} | {a['unseen']} | {a['tie']} | {b_text} | "
                     f"{a['imputed_windows']} |")
    L += ["", "## 부록 — 구간 p95 seed별 (ms, 평가 seed 19–23)", "", "| 정책 | 시나리오 | 구간 | 19 | 20 | 21 | 22 | 23 |",
          "|---|---|---|---:|---:|---:|---:|---:|"]
    for key, vals in s["rl_p95_us"].items():
        n, sc, ph = key.split("|")
        L.append(f"| {n} | {sc} | {ph} | " + " | ".join(_ms(v) for v in vals) + " |")
    return "\n".join(L) + "\n"


CAPTURE_COLUMNS = ("variant", "scenario", "phase", "kind", "algo", "policy", "train_seed", "p1star_mean_us", "p2_mean_us",
                   "denominator_mean_us", "gate_met", "rl_mean_us", "capture_pct", "capture_low", "capture_high",
                   "diff_p1star_mean_us", "diff_p1star_low_us", "diff_p1star_high_us", "diff_p2_mean_us", "diff_p2_low_us",
                   "diff_p2_high_us", "boot_capture_low", "boot_capture_high", "boot_diff_p2_low_us", "boot_diff_p2_high_us")


def capture_rows(s) -> list[dict]:
    rows = []
    seeds = {p["name"]: p["train_seed"] for p in s["policies"]}
    for c in s["capture"]:
        base = dict(variant=c["variant"], scenario=c["scenario"], phase=c["phase"], kind=c["kind"],
                    p1star_mean_us=c["p1star_mean_us"], p2_mean_us=c["p2_mean_us"],
                    denominator_mean_us=c["denominator"]["mean_us"], gate_met=c["denominator"]["gate_met"])
        for algo, blk in c["algos"].items():
            if blk.get("incomplete"):
                continue
            cap = blk.get("capture")
            boot = blk["bootstrap"]
            rows.append(dict(base, algo=algo, policy="ALL", train_seed="",
                             rl_mean_us=mean(v["rl_mean_us"] for v in blk["policies"].values()),
                             capture_pct=None if cap is None else cap["mean"], capture_low=None if cap is None else cap["low"],
                             capture_high=None if cap is None else cap["high"],
                             diff_p1star_mean_us=blk["diffs"]["P1star"]["mean"], diff_p1star_low_us=blk["diffs"]["P1star"]["low"],
                             diff_p1star_high_us=blk["diffs"]["P1star"]["high"], diff_p2_mean_us=blk["diffs"]["P2"]["mean"],
                             diff_p2_low_us=blk["diffs"]["P2"]["low"], diff_p2_high_us=blk["diffs"]["P2"]["high"],
                             boot_capture_low=(boot.get("capture") or {}).get("low"),
                             boot_capture_high=(boot.get("capture") or {}).get("high"),
                             boot_diff_p2_low_us=boot["diffs"]["P2"]["low"], boot_diff_p2_high_us=boot["diffs"]["P2"]["high"]))
            for name, v in blk["policies"].items():
                ci = v.get("capture_eval_interval")
                rows.append(dict(base, algo=algo, policy=name, train_seed=seeds[name], rl_mean_us=v["rl_mean_us"],
                                 capture_pct=v.get("capture_pct"), capture_low=None if ci is None else ci["low"],
                                 capture_high=None if ci is None else ci["high"],
                                 diff_p1star_mean_us=v["diffs"]["P1star"]["mean"], diff_p1star_low_us=v["diffs"]["P1star"]["low"],
                                 diff_p1star_high_us=v["diffs"]["P1star"]["high"], diff_p2_mean_us=v["diffs"]["P2"]["mean"],
                                 diff_p2_low_us=v["diffs"]["P2"]["low"], diff_p2_high_us=v["diffs"]["P2"]["high"]))
    return rows


ITEM_COLUMNS = ("policy", "algo", "train_seed", "scenario", "seed", "phase", "worst_vo_p95_us", "be_success_bytes",
                "decisions", "off", "be5", "unseen", "imputed_windows", "group_completion_p95_us", "fingerprint")


def item_rows(plan, rl) -> list[dict]:
    rows = []
    for p in plan["policies"]:
        for scenario in ev.SCENARIOS:
            for seed in ev.EVAL_SEEDS:
                res = rl["values"][(p["name"], scenario)][seed]
                be = _be(res)
                for label in phase_labels(scenario) + ["whole"]:
                    d = res["decision_summary"][label]
                    rows.append(dict(policy=p["name"], algo=p["algo"], train_seed=p["train_seed"], scenario=scenario,
                                     seed=seed, phase=label,
                                     worst_vo_p95_us=None if label == "whole" else _p95(res)[label],
                                     be_success_bytes=be[label], decisions=d["decisions"], off=d["off"], be5=d["be5"],
                                     unseen=d["unseen"], imputed_windows=d["imputed_windows"],
                                     group_completion_p95_us=_group(res) if label == "whole" else None,
                                     fingerprint=res["fingerprint"]))
    return rows


def csv_text(columns, rows) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(columns), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else (repr(r[k]) if isinstance(r[k], float) else r[k])) for k in columns})
    return buf.getvalue()


def _check_reports(plan, out, *, crosscheck_path=None, skip_crosscheck=None) -> tuple[str, str]:
    if not ev.gate_passed(Path(out) / ev.COMPAT_JSON, plan, out):
        raise ValueError("관문 compat PASS가 없다 — 요약하지 않는다")
    if skip_crosscheck:
        return "PASS", f"skipped: {skip_crosscheck}"
    path = Path(crosscheck_path) if crosscheck_path else Path(out) / ev.CROSSCHECK_JSON
    if not path.is_file():
        raise ValueError(f"CPython 교차 확인 보고가 없다({path}) — 결정 78: 새 경로. 생략하려면 --skip-crosscheck '이유'")
    rep = cs.read_json(path)
    if rep.get("status") != "PASS" or rep.get("plan_sha") != ev.plan_sha(plan):
        raise ValueError(f"CPython 교차 확인이 PASS가 아니거나 다른 계획이다: {path}")
    return "PASS", "PASS"


def summarize(out, *, k15_dir=None, k14_dir=None, crosscheck_path=None, skip_crosscheck=None, reps=BOOTSTRAP_REPS,
              overwrite=False) -> dict:
    """요약을 만든다(CPython). 이미 있으면 `overwrite` 없이는 거부."""
    cs.require_cpython("summarize")
    out = Path(out)
    plan = ev.load_plan(out / ev.PLAN_JSON)
    k15_dir = k15_dir or plan["baselines"]["k15"]
    k14_dir = k14_dir or plan["baselines"]["k14"]
    compat_status, cross_status = _check_reports(plan, out, crosscheck_path=crosscheck_path,
                                                 skip_crosscheck=skip_crosscheck)
    train_seed_count(plan)  # 결정 61·118: 알고리즘마다 같은 학습 seed n개(섞이면 거부)
    rl = load_rl(plan, out)
    base = load_baselines(k15_dir, k14_dir)
    items_check = check_items(base)
    s = build_summary(plan, out, rl, base, compat=compat_status, crosscheck=cross_status, items_check=items_check,
                      reps=reps)
    s = json.loads(cs.canonical(s))
    d = out / SUMMARY_DIR
    if (d / "summary.json").exists() and not overwrite:
        raise ValueError(f"{d}/summary.json이 이미 있다 — 덮어쓰지 않는다(--overwrite)")
    d.mkdir(parents=True, exist_ok=True)
    cs.atomic_json(d / "summary.json", s)
    (d / "summary.md").write_text(markdown(s), encoding="utf-8")
    (d / CSV_CAPTURE).write_text(csv_text(CAPTURE_COLUMNS, capture_rows(s)), encoding="utf-8")
    (d / CSV_ITEMS).write_text(csv_text(ITEM_COLUMNS, item_rows(plan, rl)), encoding="utf-8")
    return s


# ======================================================================
# audit — 요약 코드를 쓰지 않는 독립 재계산
# ======================================================================
#: 감사 전용 t_{0.975} 표(요약의 `t975`와 따로 적은 교과서 값, 소수 3자리) — 자유도 1–9 = 학습 seed 2–10(`TRAIN_SEEDS_MAX`)과 평가 seed 5.
_A_T = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def _a_mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def _a_sd(xs):
    xs = list(xs)
    m = _a_mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _a_ci(xs):
    xs = list(xs)
    m = _a_mean(xs)
    h = _A_T[len(xs) - 1] * _a_sd(xs) / math.sqrt(len(xs))
    return m, m - h, m + h


def _a_pct(values, q=95.0):
    xs = sorted(values)
    if not xs:
        return None
    r = q / 100.0 * (len(xs) - 1)
    lo, hi = int(math.floor(r)), int(math.ceil(r))
    return float(xs[lo]) if lo == hi else float(xs[lo] + (xs[hi] - xs[lo]) * (r - lo))


def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _a_phase_p95(samples, start, end, stas):
    """원표본 부가 파일(창 경계 + 창별 STA 지연)에서 구간 [start, end) 안의 창을 모아 STA별 p95의 최댓값."""
    per = {i: [] for i in stas}
    for (ws, we), w in zip(samples["bounds"], samples["windows"]):
        if not (start <= ws and we <= end):
            continue
        for k, xs in w.items():
            if int(k) in per:
                per[int(k)].extend(xs)
    vals = [_a_pct(v) for v in per.values()]
    return None if any(v is None for v in vals) else max(vals)


def audit(out, *, k15_dir=None, k14_dir=None, reps=None) -> tuple[int, dict]:
    """summary.json을 기록에서 다시 계산해 맞댄다(요약 함수 미사용). 0 = PASS."""
    cs.require_cpython("audit")
    out = Path(out)
    plan = cs.read_json(out / ev.PLAN_JSON)
    s = cs.read_json(out / SUMMARY_DIR / "summary.json")
    reps = reps or s["statistics"]["bootstrap_reps"]
    findings = []

    def bad(msg):
        findings.append(msg)

    # ---- RL 기록: SHA, 원표본에서 구간 p95 다시 ----
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    rlv, rl_be, rl_group, rl_dec = {}, {}, {}, {}
    plan_digest = hashlib.sha256(cs.canonical(plan)).hexdigest()
    if s.get("plan_sha") != plan_digest:
        bad("summary plan_sha ≠ 계획")
    if sorted(s["records"]) != sorted(plan["subsets"]["evaluation"]):
        bad("summary records ≠ 계획의 평가 작업 목록")
    for tid in plan["subsets"]["evaluation"]:
        rec = cs.read_json(out / "tasks" / f"{tid}.json")
        res = rec["result"]
        if hashlib.sha256(cs.canonical(res)).hexdigest() != rec["result_sha"] or s["records"].get(tid) != rec["result_sha"]:
            bad(f"{tid}: result_sha")
        # 계보(적대적 검증 작업 묶음 5): 기록이 이 계획·이 소스로 돈 것인가 — 요약의 `validate_record`와 따로 본다.
        if (rec.get("task") != tasks[tid] or res.get("task") != tasks[tid] or rec.get("plan_sha") != plan_digest
                or (rec.get("runtime") or {}).get("source_sha") != plan["source_sha"]):
            bad(f"{tid}: 기록의 task·plan_sha·소스 SHA가 계획과 다르다")
        raw = gzip.decompress((out / rec["samples"]["path"]).read_bytes())
        if hashlib.sha256((out / rec["samples"]["path"]).read_bytes()).hexdigest() != rec["samples"]["sha256"]:
            bad(f"{tid}: samples sha")
        samples = json.loads(raw)
        t = tasks[tid]
        for p in res["phases"]:
            v = _a_phase_p95(samples, p["start_us"], p["end_us"], p["kpi_sta_ids"])
            if not _a_close(v, p["worst_vo_p95_us"]):
                bad(f"{tid} {p['label']}: 원표본 p95 {v} ≠ 기록 {p['worst_vo_p95_us']}")
            rlv[(t["policy"], t["scenario"], p["label"], t["seed"])] = v
            rl_be[(t["policy"], t["scenario"], p["label"], t["seed"])] = p["be_success_bytes"]["sta"] + p["be_success_bytes"]["ap"]
        rl_be[(t["policy"], t["scenario"], "whole", t["seed"])] = sum(p["be_success_bytes"]["total"] for p in res["phases"])
        g = res.get("group_diagnostics")
        rl_group[(t["policy"], t["scenario"], t["seed"])] = None if not g else g["worst_sta_group_completion_p95_us"]
        rl_dec[(t["policy"], t["scenario"], t["seed"])] = res["decisions"]

    # ---- S3 기록(분모·기준): 기록 경로 목록을 요약에서 받되 내용은 다시 읽고 SHA 확인 ----
    base_p95, base_be, base_group = {}, {}, {}
    for key, info in s["baselines"]["records"].items():
        rec = cs.read_json(ev.resolve(info["path"]))
        if hashlib.sha256(cs.canonical(rec["result"])).hexdigest() != info["result_sha"]:
            bad(f"S3 기록 {key}: result_sha")
        variant, policy, scenario, seed = key.split("|")
        seed = int(seed)
        res = rec["result"]
        if (res["payload"], rec["task"]["scenario"], res["seed"]) != (16000, scenario, seed):
            bad(f"S3 기록 {key}: 축")
        for p in res["phases"]:
            base_p95[(variant, policy, scenario, p["label"], seed)] = p["worst_vo_p95_us"]
            base_be[(variant, policy, scenario, p["label"], seed)] = p["be_success_bytes"]["total"]
        base_be[(variant, policy, scenario, "whole", seed)] = res["whole"]["be_success_bytes"]["total"]
        g = res.get("group_diagnostics")
        base_group[(variant, policy, scenario, seed)] = None if not g else g["worst_sta_group_completion_p95_us"]
    # items.csv와 다시 맞대기(독립 읽기)
    items_path = ev.k15_paths(k15_dir or plan["baselines"]["k15"])["items"]
    if hashlib.sha256(items_path.read_bytes()).hexdigest() != s["baselines"]["items_sha256"]:
        bad("items.csv sha")
    item_names = {}
    for r in csv.DictReader(items_path.open(encoding="utf-8")):
        if r["menu"] != "k15" or r["payload"] != "16000" or r["phase"] == "whole" or r["policy"] not in ("P0", "P1star", "P2"):
            continue
        v = "-" if r["policy"] == "P0" else r["variant"]
        if r["policy"] != "P0":
            item_names[(v, r["policy"], r["scenario"], r["phase"])] = r["item"]
        for seed in ev.EVAL_SEEDS:
            if base_p95.get((v, r["policy"], r["scenario"], r["phase"], seed)) != float(r[f"p95_seed{seed}_us"]):
                bad(f"items.csv {r['variant']} {r['policy']} {r['scenario']} {r['phase']} seed {seed}")
    # 기준 기록의 정체(적대적 검증 작업 묶음 5): 요약이 준 '키 → 경로' 대응을 믿지 않고 기록 자체에서 확인한다.
    # 칸 집합 = 판 2 × (P1*, P2) × 시나리오 2 × seed 5 + (P0, AGILE-LOW, AGILE-HIGH) × 시나리오 2 × seed 5 = 70.
    want_keys = {f"{v}|{p}|{sc}|{e}" for v in VARIANTS for p in ("P1star", "P2") for sc in ev.SCENARIOS
                 for e in ev.EVAL_SEEDS}
    want_keys |= {f"-|{p}|{sc}|{e}" for p in REFERENCE_POLICIES for sc in ev.SCENARIOS for e in ev.EVAL_SEEDS}
    if set(s["baselines"]["records"]) != want_keys:
        bad("기준 기록 칸 집합이 판 × P1*/P2 × 시나리오 × seed + P0/AGILE × 시나리오 × seed와 다르다")
    from pedca_sim.agent.menu import menu_by_name

    # 계획의 RL 메뉴(키가 없으면 13 µs 메뉴 K = 15, 결정 135 ① 뒤 계획은 메뉴 v3 K = 13) — 항목 이름은 메뉴마다 다른 조합일 수 있다(M1).
    plan_menu = menu_by_name(plan.get("menu_name", "v2-be-off"))

    def _item_label(name):
        # items.csv 표기(M2+BE5, M4, OFF) → 메뉴 항목 조합 표기(일정의 원소)
        menu_name = "OFF" if name == "OFF" else name.replace("+BE5", "-be5")
        return plan_menu.labels[plan_menu.names.index(menu_name)]

    for key, info in s["baselines"]["records"].items():
        variant, policy, scenario, seed = key.split("|")
        rec = cs.read_json(ev.resolve(info["path"]))
        if policy in REFERENCE_POLICIES:
            if rec["task"].get("policy") != policy:
                bad(f"S3 기록 {key}: 기록의 정책 {rec['task'].get('policy')} ≠ {policy}")
            continue
        try:
            want = [_item_label(item_names[(variant, policy, scenario, lab)]) for lab in phase_labels(scenario)]
        except (KeyError, ValueError):
            bad(f"S3 기록 {key}: items.csv 항목 이름을 메뉴 표기로 바꾸지 못했다")
            continue
        if rec["result"].get("schedule") != want:
            bad(f"S3 기록 {key}: 일정 {rec['result'].get('schedule')} ≠ items.csv 항목 {want}")

    seeds = list(ev.EVAL_SEEDS)
    pols = {}
    for p in plan["policies"]:
        pols.setdefault(p["algo"], []).append(p)
    for a in pols:
        pols[a].sort(key=lambda p: p["train_seed"])

    def a_boot(rows, refs, key, ratio):
        rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))
        R, C = len(rows), len(rows[0])
        d = {k: [] for k in refs}
        caps, nonpos = [], 0
        for _ in range(reps):
            ri = [rng.randrange(R) for _ in range(R)]
            ci = [rng.randrange(C) for _ in range(C)]
            rb = _a_mean(rows[r][c] for r in ri for c in ci)
            rf = {k: _a_mean(v[c] for c in ci) for k, v in refs.items()}
            for k in refs:
                d[k].append(rb - rf[k])
            if ratio:
                den = rf["P1star"] - rf["P2"]
                if den > 0:
                    caps.append(100 * (rf["P1star"] - rb) / den)
                else:
                    nonpos += 1
        outd = {k: (_a_pct(v, 2.5), _a_pct(v, 97.5)) for k, v in d.items()}
        cap = None if (not ratio or nonpos) else (_a_pct(caps, 2.5), _a_pct(caps, 97.5))
        return outd, cap, nonpos

    # ---- 포착률·절대 차이 ----
    for c in s["capture"]:
        v, sc, ph = c["variant"], c["scenario"], c["phase"]
        p1 = [base_p95[(v, "P1star", sc, ph, e)] for e in seeds]
        p2 = [base_p95[(v, "P2", sc, ph, e)] for e in seeds]
        dm, dlo, _ = _a_ci([a - b for a, b in zip(p1, p2)])
        rel = 100 * (_a_mean(p1) - _a_mean(p2)) / _a_mean(p2)
        ratio = rel >= 10.0 and dlo > 0 and dm > 0
        if ratio != (c["kind"] == "ratio"):
            bad(f"{v} {sc} {ph}: 칸 종류 {c['kind']} (감사 {'ratio' if ratio else 'ms'})")
        if not _a_close(dm, c["denominator"]["mean_us"]):
            bad(f"{v} {sc} {ph}: 분모")
        for algo, ps in pols.items():
            blk = c["algos"][algo]
            rows = [[rlv[(p["name"], sc, ph, e)] for e in seeds] for p in ps]
            if any(x is None for row in rows for x in row):  # STA 표본이 없는 구간(값 누락) — 요약은 '값 누락'으로 둬야 한다
                if not blk.get("incomplete"):
                    bad(f"{v} {sc} {ph} {algo}: 값 누락이 표시되지 않았다")
                continue
            caps, d1, d2 = [], [], []
            for p, rl in zip(ps, rows):
                pb = blk["policies"][p["name"]]
                m1 = _a_mean(x - y for x, y in zip(rl, p1))
                m2 = _a_mean(x - y for x, y in zip(rl, p2))
                d1.append(m1)
                d2.append(m2)
                if not (_a_close(m1, pb["diffs"]["P1star"]["mean"]) and _a_close(m2, pb["diffs"]["P2"]["mean"])):
                    bad(f"{v} {sc} {ph} {p['name']}: 정책별 차이")
                ci2 = _a_ci([x - y for x, y in zip(rl, p2)])
                if not (_a_close(ci2[1], pb["diffs"]["P2"]["low"]) and _a_close(ci2[2], pb["diffs"]["P2"]["high"])):
                    bad(f"{v} {sc} {ph} {p['name']}: 정책별 RL − P2 구간")
                if ratio:
                    cap = 100 * _a_mean(x - y for x, y in zip(p1, rl)) / dm
                    caps.append(cap)
                    if not _a_close(cap, pb["capture_pct"]):
                        bad(f"{v} {sc} {ph} {p['name']}: 포착률 {cap} ≠ {pb['capture_pct']}")
                    r = cap / 100
                    z = [((x - y) - r * (x - w)) / dm for x, y, w in zip(p1, rl, p2)]
                    h = 100 * _A_T[4] * _a_sd(z) / math.sqrt(5)
                    ci = pb["capture_eval_interval"]
                    if not (_a_close(cap - h, ci["low"]) and _a_close(cap + h, ci["high"])):
                        bad(f"{v} {sc} {ph} {p['name']}: 포착률 정책별 구간")
            if ratio:
                m, lo, hi = _a_ci(caps)
                if not (_a_close(m, blk["capture"]["mean"]) and _a_close(lo, blk["capture"]["low"])
                        and _a_close(hi, blk["capture"]["high"])):
                    bad(f"{v} {sc} {ph} {algo}: 알고리즘 포착률 t 구간")
            for name, ds in (("P1star", d1), ("P2", d2)):
                m, lo, hi = _a_ci(ds)
                if not (_a_close(m, blk["diffs"][name]["mean"]) and _a_close(lo, blk["diffs"][name]["low"])):
                    bad(f"{v} {sc} {ph} {algo}: 알고리즘 RL − {name}")
            bd, bc, nonpos = a_boot(rows, {"P1star": p1, "P2": p2}, blk["bootstrap_key"], ratio)
            b = blk["bootstrap"]
            for k, (lo, hi) in bd.items():
                if not (_a_close(lo, b["diffs"][k]["low"]) and _a_close(hi, b["diffs"][k]["high"])):
                    bad(f"{v} {sc} {ph} {algo}: 부트스트랩 RL − {k}")
            if ratio:
                got = b.get("capture")
                if (bc is None) != (got is None) or (bc is not None and not (_a_close(bc[0], got["low"])
                                                                              and _a_close(bc[1], got["high"]))):
                    bad(f"{v} {sc} {ph} {algo}: 부트스트랩 포착률")

    # ---- P0·AGILE 차이 ----
    for r in s["references"]:
        sc, ph = r["scenario"], r["phase"]
        refs = {k: [base_p95[("-", k, sc, ph, e)] for e in seeds] for k in REFERENCE_POLICIES}
        for algo, ps in pols.items():
            blk = r["algos"][algo]
            if any(rlv[(p["name"], sc, ph, e)] is None for p in ps for e in seeds):
                if not blk.get("incomplete"):
                    bad(f"참조 {sc} {ph} {algo}: 값 누락이 표시되지 않았다")
                continue
            for k, rv in refs.items():
                ds = [_a_mean(rlv[(p["name"], sc, ph, e)] - rv[i] for i, e in enumerate(seeds)) for p in ps]
                m, lo, hi = _a_ci(ds)
                if not (_a_close(m, blk["diffs"][k]["mean"]) and _a_close(hi, blk["diffs"][k]["high"])):
                    bad(f"참조 {sc} {ph} {algo}: RL − {k}")

    # ---- BE 비용 ----
    for r in s["be_cost"]:
        sc, ph = r["scenario"], r["phase"]
        p0 = _a_mean(base_be[("-", "P0", sc, ph, e)] for e in seeds)
        for algo, ps in pols.items():
            pcts = []
            for p in ps:
                m = _a_mean(rl_be[(p["name"], sc, ph, e)] for e in seeds)
                pct = None if p0 == 0 else 100 * (m - p0) / p0
                pcts.append(pct)
                if not _a_close(pct, r["algos"][algo]["policies"][p["name"]]["pct_vs_p0"]):
                    bad(f"BE {sc} {ph} {p['name']}")
            agg = r["algos"][algo]["pct_vs_p0"]
            if None not in pcts and not _a_close(_a_mean(pcts), agg["mean"]):
                bad(f"BE {sc} {ph} {algo} 평균")

    # ---- 묶음 완료 ----
    for r in s["group_completion"]:
        sc = r["scenario"]
        for algo, ps in pols.items():
            blk = r["algos"][algo]
            vals = [[rl_group[(p["name"], sc, e)] for e in seeds] for p in ps]
            if any(x is None for row in vals for x in row):
                if not blk.get("incomplete"):
                    bad(f"묶음 완료 {sc} {algo}: 누락이 표시되지 않았다")
                continue
            m = _a_ci([_a_mean(row) for row in vals])
            if not _a_close(m[0], blk["mean_us"]["mean"]):
                bad(f"묶음 완료 {sc} {algo}")

    # ---- 행동 분포 — 결정 행에서 다시 셈 ----
    for r in s["actions"]:
        sc, ph = r["scenario"], r["phase"]
        for algo, ps in pols.items():
            rows = [x for p in ps for e in seeds for x in rl_dec[(p["name"], sc, e)]
                    if (x["phase"] is not None if ph == "whole" else x["phase"] == ph)]
            chosen = [x for x in rows if x["index"] is not None]
            off = sum(1 for x in chosen if x["off"])
            a = r["algos"][algo]["all"]
            if a["decisions"] != len(rows) or a["chosen"] != len(chosen):
                bad(f"행동 {sc} {ph} {algo}: 결정 수")
            if chosen and not _a_close(off / len(chosen), a["off_share"]):
                bad(f"행동 {sc} {ph} {algo}: 끔 비율")
            if a["unseen"] != sum(1 for x in rows if x["mode"] == "unseen"):
                bad(f"행동 {sc} {ph} {algo}: 미방문")
            bs = [x["b_after"] for x in rows if x["b_after"] is not None]
            if bs and not _a_close(_a_mean(bs), a["b_mean"]):
                bad(f"행동 {sc} {ph} {algo}: b 평균")

    status = "PASS" if not findings else "FAIL"
    report = dict(format=FORMAT, experiment=EXPERIMENT, status=status, plan_sha=hashlib.sha256(cs.canonical(plan)).hexdigest(),
                  summary_sha256=cs.file_sha(out / SUMMARY_DIR / "summary.json"), findings=findings[:200],
                  n_findings=len(findings), checked_utc=cs.utc_now(),
                  rule="independent recomputation from records (phase p95 from raw window samples), S3 records and "
                       "items.csv; same statistics definitions, own code; tolerance rel/abs 1e-9")
    cs.atomic_json(out / SUMMARY_DIR / "audit.json", report)
    return (0 if status == "PASS" else 1), report


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("summarize")
    p.add_argument("--out", required=True, help="eval_menu_rl_s3 결과 폴더")
    p.add_argument("--k15", default=None, help="기본: 계획에 적힌 경로")
    p.add_argument("--k14", default=None)
    p.add_argument("--crosscheck", default=None, help="기본 <out>/crosscheck.json")
    p.add_argument("--skip-crosscheck", default=None, metavar="REASON")
    p.add_argument("--bootstrap-reps", type=int, default=BOOTSTRAP_REPS)
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("audit")
    p.add_argument("--out", required=True)
    p.add_argument("--k15", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "summarize":
        s = summarize(args.out, k15_dir=args.k15, k14_dir=args.k14, crosscheck_path=args.crosscheck,
                      skip_crosscheck=args.skip_crosscheck, reps=args.bootstrap_reps, overwrite=args.overwrite)
        print(f"summary: {len(s['capture'])}칸, 기록 {len(s['records'])}개 → {Path(args.out) / SUMMARY_DIR}")
        return 0
    if args.cmd == "audit":
        code, rep = audit(args.out, k15_dir=args.k15)
        print(json.dumps(dict(status=rep["status"], n_findings=rep["n_findings"], findings=rep["findings"][:20]),
                         ensure_ascii=False, indent=1))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
