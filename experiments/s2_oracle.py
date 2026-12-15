"""S2 판정 1 재료 — 정적 오라클(P1) 대 구간 오라클(P2), STA 수 8 → 16 → 8 (작업 4a).

## 무엇을 묻는가

CHECKPOINT §0d 작업 4 "판정 1: 적응이 필요한가"의 **재료**다. 한 조합을 끝까지 쓰는 정적 오라클과
구간마다 그 STA 수의 S1 최선으로 바꾸는 구간 오라클을 같은 seed(paired — 같은 seed = 같은 트래픽
도착, CRN)로 S2에서 돌려, 구간별·전체 최악 VO STA p95(DECISIONS.md 결정 3)를 표로 낸다.
**이 스크립트는 판정하지 않는다** — 표만 만든다(판정은 별도로 한다).

## 구성 (조합은 DESIGN-agent-policy §6.3 0단 결과 — 거친 그리드, seed 1–3)

| 정책 | 클래스 | 행동 |
|---|---|---|
| `P0` | `DefaultPolicy` | 없음 — D2.0 기본값 `a2_cw7-7_ds0_p1_q2` |
| `P1-M3` | `FixedParamsPolicy(M3)` | 정적 오라클 — S1 12·16대 최선 `a2_cw1-3_ds0_p4_q1` |
| `P1-M2` | `FixedParamsPolicy(M2)` | S1 8대 최선 `a2_cw1-3_ds0_p3_q1`을 고정 |
| `P2` | `ScheduledParamsPolicy` | 구간 오라클 — `[(0, M2), (6 s, M3), (12 s, M2)]` (구간마다 S1 최선) |

조합 표기는 `experiments/oracle_grid.py`와 같다: `a{AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC}_q{QSRC}`.
M 번호는 §6.3 메뉴 후보 표의 ID다. 행동은 `ParamAction(pedca={...})`로 여섯 필드를 전부 준다
(`agent.types.PEDCA_PARAM_KEYS` — aifsn, cwmin, cwmax, cwds, psrc_threshold, qsrc_threshold).

시나리오: `s2_intel(((8, 6 s), (16, 6 s), (8, 6 s)), vo_msdu_bytes=160, window_us=1 s,
warmup_windows=1)` — 18 s, 구간 `p1-n8` [1, 6) s · `p2-n16` [6, 12) s · `p3-n8` [12, 18) s, 구간 모집단 =
그 구간의 활성 VO(DESIGN-harness §16). 이 스크립트가 구간 **`steady`** = [warm-up 끝, 에피소드 끝) =
[1, 18) s를 덧붙인다 — 모집단은 VO 전원(1–4)이고, VO 3·4는 p2 구간에만 활성이라 그 표본만 들어간다.
덧붙인 구간은 맨 뒤라 창 KPI의 모집단(그 창을 덮는 **첫** 구간, DESIGN-harness §10)은 바뀌지 않는다.

## 첫 행동의 시각 — warm-up 1창 (결정 12(a))

env는 창 0 `[0, 1 s)`를 기본값으로 돌린 뒤 첫 관측을 준다. 그래서 P1의 고정 행동과 P2의 `(0, M2)`는
**창 1(1 s)**부터, P2의 `(6 s, M3)`은 창 6, `(12 s, M2)`는 창 12부터 적용된다
(`ScheduledParamsPolicy`: 창 경계 시각 ≥ at_us가 되는 첫 결정). 요약의 표 (d)가 이것을 결정 로그에서
확인한다 — 적용된 창(`applied`)과 창마다 `info.bss_params`의 P-EDCA 값(그 창에 걸려 있던 값)이
예약(`policy_plans`)과 같은가.

## 실행

    python3 experiments/s2_oracle.py --dry-run                         # 구성·예상 시간만 (아무것도 쓰지 않는다)
    nohup python3 experiments/s2_oracle.py > experiments/results/s2_oracle/run.log 2>&1 &   # 20 에피소드
    python3 experiments/s2_oracle.py --phase-s 0.2 --window-ms 100 --seeds 1 --workers 1 --out /tmp/s2o  # 배선 점검

결과(`--out`, 기본 `experiments/results/s2_oracle/`): 하네스 `run_matrix`의 `episodes.csv`·`phases.csv`·
`episodes.jsonl`·`decisions/*.jsonl` + 이 스크립트의 `summary.md`(표 (a)~(d)와 부록). 이전 결과가 있으면
`--overwrite` 없이는 멈춘다. CSV·JSONL·결과 디렉터리는 git 밖(.gitignore) — seed 고정이라 재생성된다.
"""

from __future__ import annotations

import argparse
import functools
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim import PedcaConfig  # noqa: E402
from pedca_sim.agent import ParamAction  # noqa: E402
from pedca_sim.harness import (  # noqa: E402
    DefaultPolicy,
    EpisodeResult,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    ScheduledParamsPolicy,
    paired,
    run_matrix,
    s2_intel,
    s2_phase_plan,
    summarize,
    summary_table,
)

# ======================================================================
# 축 (작업 4a 스펙 — 바꾸지 말 것)
# ======================================================================
#: S2 구간별 활성 STA 수 (결정 2).
S2_STAS: tuple[int, ...] = (8, 16, 8)
#: 구간 길이 기본 (s) — 1 s 창으로 구간당 결정 6회 (DESIGN-agent-policy §6.1).
PHASE_S = 6.0
#: 결정 간격 기본 (결정 6).
WINDOW_US = 1_000_000
#: KPI에서 뺄 처음 창 수 (결정 12(a)).
WARMUP_WINDOWS = 1
VO_MSDU_BYTES = 160
SEEDS: tuple[int, ...] = (1, 2, 3, 4, 5)
#: 다른 실험(16 kB 그리드, 6 workers)과 14코어를 나눠 쓴다.
WORKERS = 8

#: 덧붙이는 구간 — warm-up 뒤 에피소드 전체, 모집단 VO 전원.
STEADY = "steady"
DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "s2_oracle"
SUMMARY_MD = "summary.md"

#: 지연 KPI를 ms로 (CSV는 us 그대로).
_US_TO_MS = 1e-3

#: P-EDCA 여섯 필드 (`agent.types.PEDCA_PARAM_KEYS`와 같은 이름·순서 — 테스트가 고정한다).
PEDCA_FIELDS: tuple[str, ...] = (
    "aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold",
)

#: 메뉴 조합 — DESIGN-agent-policy §6.3 메뉴 후보 표의 ID와 값.
MENU: dict[str, dict[str, int]] = {
    "M2": dict(aifsn=2, cwmin=1, cwmax=3, cwds=0, psrc_threshold=3, qsrc_threshold=1),
    "M3": dict(aifsn=2, cwmin=1, cwmax=3, cwds=0, psrc_threshold=4, qsrc_threshold=1),
}

#: S1 STA 수별 최선(§6.3, 거친 그리드 seed 1–3) → 구간 오라클이 그 구간에 거는 조합.
S1_BEST: dict[int, str] = {8: "M2", 16: "M3"}

#: 정책 이름 (표의 행 순서).
POLICY_NAMES: tuple[str, ...] = ("P0", "P1-M3", "P1-M2", "P2")

#: paired 비교 (정책, 기준) — 표 (b)의 행 순서.
COMPARISONS: tuple[tuple[str, str], ...] = (
    ("P1-M3", "P0"),
    ("P1-M2", "P0"),
    ("P2", "P0"),
    ("P2", "P1-M3"),
    ("P2", "P1-M2"),
)

#: 표 (c) 보조 지표 — (KPI, 배율, 열 이름, 소수 자리).
AUX_METRICS: tuple[tuple[str, float, str, int], ...] = (
    ("worst_vo_p99_us", _US_TO_MS, "최악 p99 ms", 2),
    ("pooled_vo_p95_us", _US_TO_MS, "합산 p95 ms", 2),
    ("pooled_vo_p99_us", _US_TO_MS, "합산 p99 ms", 2),
    ("ds_transmitted", 1.0, "DS-CTS", 0),
    ("pedca_txops", 1.0, "P-EDCA TXOP", 0),
    ("be_txops", 1.0, "BE TXOP", 0),
    ("ap_txop_share", 1.0, "AP 몫", 3),
    ("vo_samples", 1.0, "VO 표본", 0),
)

#: 예상 시간 모형 — 시뮬레이션 1 s당 벽시계(s) ≈ A + B × 활성 STA 수. `oracle_grid.py`의 모형
#: (12개 동시 실행, 하네스 스모크 실측)을 그대로 쓴다. 거친 예상이다 — 다른 작업이 CPU를 쓰면 길어진다
#: (S2 스모크 실측: 에피소드 691–698 s, 4 workers + 다른 그리드 12 프로세스).
_COST_A_S = 5.8
_COST_B_S = 1.375


# ======================================================================
# 조합 표기
# ======================================================================
def combo_label(fields: dict) -> str:
    """`a{AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC}_q{QSRC}` (`oracle_grid.Combo.label`과 같은 규칙)."""
    return (
        f"a{fields['aifsn']}_cw{fields['cwmin']}-{fields['cwmax']}_ds{fields['cwds']}"
        f"_p{fields['psrc_threshold']}_q{fields['qsrc_threshold']}"
    )


#: D2.0 Table 37-1 (AC_VO 행) = `PedcaConfig()`의 기본값에서 유도한다 — 두 곳에 적지 않는다.
DEFAULT_FIELDS: dict[str, int] = {name: getattr(PedcaConfig(), name) for name in PEDCA_FIELDS}
DEFAULT_LABEL = combo_label(DEFAULT_FIELDS)


def menu_action(menu_id: str) -> ParamAction:
    """메뉴 조합 하나를 행동으로 — 여섯 필드를 전부 준다(부분 갱신이 아니다)."""
    return ParamAction(pedca=dict(MENU[menu_id]))


# ======================================================================
# 시나리오·정책
# ======================================================================
def _check_lengths(phase_us: int, window_us: int) -> None:
    for name, value in (("phase_us", phase_us), ("window_us", window_us)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"{name}={value!r} 는 양의 int여야 한다")


def s2_phases(phase_us: int) -> tuple[tuple[int, int], ...]:
    """`s2_intel`의 phases 인자 — 구간마다 (활성 STA 수, 길이 us)."""
    return tuple((n, phase_us) for n in S2_STAS)


def build_scenario(phase_us: int = int(PHASE_S * 1e6), window_us: int = WINDOW_US) -> ScenarioSpec:
    """S2 기본(8 → 16 → 8) + 구간 `steady`.

    `s2_intel`이 인자를 검사한다(구간 길이 = 창의 배수, warm-up은 첫 구간 안). 이름은 `s2_intel`의 기본
    이름 그대로다 — 설정은 같고 구간 하나가 더 붙었을 뿐이다(궤적은 구간 정의와 무관하다,
    DESIGN-harness §11의 4).
    """
    _check_lengths(phase_us, window_us)
    base = s2_intel(
        s2_phases(phase_us), VO_MSDU_BYTES, window_us=window_us, warmup_windows=WARMUP_WINDOWS
    )
    steady = PhaseSpec(STEADY, base.phases[0].start_us, base.phases[-1].end_us)
    return ScenarioSpec(
        name=base.name,
        build=base.build,
        window_us=base.window_us,
        phases=base.phases + (steady,),
    )


def p2_plan(phase_us: int) -> tuple[tuple[int, str], ...]:
    """구간 오라클의 예약 `((at_us, 메뉴 ID), ...)` — 구간 시작마다 그 STA 수의 S1 최선."""
    return tuple(
        (phase.start_us, S1_BEST[phase.num_sta]) for phase in s2_phase_plan(s2_phases(phase_us))
    )


def policy_plans(phase_us: int) -> dict[str, tuple[tuple[int, str], ...]]:
    """정책마다 예약 `((at_us, 메뉴 ID), ...)`. P0은 빈 예약, P1은 0 s에 하나(= 첫 결정)."""
    return {
        "P0": (),
        "P1-M3": ((0, "M3"),),
        "P1-M2": ((0, "M2"),),
        "P2": p2_plan(phase_us),
    }


def build_policies(phase_us: int = int(PHASE_S * 1e6)) -> list[PolicySpec]:
    """P0·P1-M3·P1-M2·P2. `make`는 클래스의 `functools.partial`이라 프로세스 풀에서 pickle된다."""
    schedule = tuple((at_us, menu_action(mid)) for at_us, mid in p2_plan(phase_us))
    return [
        PolicySpec("P0", DefaultPolicy),
        PolicySpec("P1-M3", functools.partial(FixedParamsPolicy, menu_action("M3"))),
        PolicySpec("P1-M2", functools.partial(FixedParamsPolicy, menu_action("M2"))),
        PolicySpec("P2", functools.partial(ScheduledParamsPolicy, schedule)),
    ]


def expected_labels(
    plan: Sequence[tuple[int, str]], num_windows: int, window_us: int
) -> list[str]:
    """창마다 걸려 있어야 할 조합 — 창 0은 기본값, 창 k ≥ 1은 at_us ≤ k·window_us인 마지막 예약.

    `ScheduledParamsPolicy`의 규칙("창 경계 시각 ≥ at_us가 되는 첫 결정에 적용")을 정책 코드와 따로
    적은 것이다 — 결정 로그의 실제 적용 값과 맞대어 본다(`decision_check`).
    """
    out = [DEFAULT_LABEL]
    for k in range(1, num_windows):
        current = DEFAULT_LABEL
        for at_us, mid in sorted(plan, key=lambda entry: entry[0]):
            if at_us <= k * window_us:
                current = combo_label(MENU[mid])
        out.append(current)
    return out


def decision_check(
    ep: EpisodeResult, scenario: ScenarioSpec, plan: Sequence[tuple[int, str]]
) -> dict:
    """결정 로그 한 에피소드 — 적용된 창, 거부, 창마다 실제로 걸린 P-EDCA 값 = 예약인가.

    창 k ≥ 1의 실제 값 = 그 창 레코드의 `info["bss_params"][0]["pedca"]`(step 직후 = 그 창 동안 걸린 값).
    창 0은 결정이 없어 info가 없다 — 그 seed의 설정(`scenario.build(seed)`)의 BSS P-EDCA 값으로 둔다.
    """
    records = ep.decisions
    cfg = scenario.build(ep.seed)
    effective = [combo_label({f: getattr(cfg.bss[0].pedca, f) for f in PEDCA_FIELDS})]
    for record in records[1:]:
        effective.append(combo_label(record["info"]["bss_params"][0]["pedca"]))
    expected = expected_labels(plan, len(records), ep.window_us)
    return {
        "policy": ep.policy,
        "seed": ep.seed,
        "decisions": ep.kpi["decisions"],
        "applied_count": ep.kpi["actions_applied"],
        "rejections": ep.kpi["rejections"],
        "applied": [(r["window"], r["start_us"]) for r in records if r["applied"]],
        "effective": effective,
        "expected": expected,
        "matches": effective == expected,
    }


# ======================================================================
# 요약
# ======================================================================
def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value, digits: int) -> str:
    return f"{value:.{digits}f}" if _finite(value) else "nan"


def _signed(value, digits: int) -> str:
    return f"{value:+.{digits}f}" if _finite(value) else "nan"


def _mean_pm(row: dict, digits: int = 2) -> str:
    """`mean ± CI95 반폭` (n = 1이면 mean만)."""
    mean, half = row["mean"], row["ci95_half"]
    if not _finite(mean):
        return "nan"
    return _num(mean, digits) if not _finite(half) else f"{_num(mean, digits)} ± {_num(half, digits)}"


def _paired_cell(row: dict | None, digits: int = 2) -> str:
    """`Δ [low, high] (상대 %)`."""
    if row is None:
        return "—"
    return (
        f"{_signed(row['mean_diff'], digits)} [{_signed(row['ci95_low'], digits)}, "
        f"{_signed(row['ci95_high'], digits)}] ({_signed(row['rel_change_pct'], 1)} %)"
    )


def _by_policy(rows: Sequence[dict]) -> dict[str, dict]:
    return {row["policy"]: row for row in rows}


def phase_labels(scenario: ScenarioSpec) -> list[str]:
    return [phase.label for phase in scenario.phases]


def _phase_head(scenario: ScenarioSpec) -> str:
    cells = []
    for phase in scenario.phases:
        span = f"[{phase.start_us / 1e6:g}, {phase.end_us / 1e6:g}) s"
        cells.append(f"`{phase.label}` {span}")
    return " | ".join(cells)


def main_table(results: Sequence[EpisodeResult], scenario: ScenarioSpec) -> list[str]:
    """표 (a) — 구간별·steady 최악 VO STA p95 (ms), 정책별 mean ± CI95."""
    labels = phase_labels(scenario)
    per_phase = {
        label: _by_policy(
            summarize(results, "worst_vo_p95_us", by=("policy",), phase=label, scale=_US_TO_MS)
        )
        for label in labels
    }
    n = max((row["n"] for rows in per_phase.values() for row in rows.values()), default=0)
    lines = [
        f"| 정책 (seed {n}) | {_phase_head(scenario)} |",
        "|---|" + "---:|" * len(labels),
    ]
    for policy in _policies_in(results):
        cells = [_mean_pm(per_phase[label][policy]) for label in labels]
        lines.append(f"| {policy} | " + " | ".join(cells) + " |")
    return lines


def _policies_in(results: Sequence[EpisodeResult]) -> list[str]:
    """결과에 있는 정책 — `POLICY_NAMES` 순서, 그 밖은 처음 나온 순서로 뒤에."""
    seen: list[str] = []
    for ep in results:
        if ep.policy not in seen:
            seen.append(ep.policy)
    known = [p for p in POLICY_NAMES if p in seen]
    return known + [p for p in seen if p not in known]


def paired_rows(
    results: Sequence[EpisodeResult], metric: str, label: str, scale: float
) -> dict[tuple[str, str], dict]:
    """`{(정책, 기준): paired 행}` — `COMPARISONS` 중 결과에 양쪽이 다 있는 것."""
    present = set(_policies_in(results))
    out: dict[tuple[str, str], dict] = {}
    for reference in dict.fromkeys(ref for _, ref in COMPARISONS):
        if reference not in present:
            continue
        rows = _by_policy(paired(results, metric, reference, phase=label, scale=scale))
        for policy, ref in COMPARISONS:
            if ref == reference and policy in rows:
                out[(policy, ref)] = rows[policy]
    return out


def paired_table(results: Sequence[EpisodeResult], scenario: ScenarioSpec) -> list[str]:
    """표 (b) — paired 차이 (정책 − 기준), 구간별·steady, `Δ [CI95] (상대 %)`."""
    labels = phase_labels(scenario)
    per_phase = {
        label: paired_rows(results, "worst_vo_p95_us", label, _US_TO_MS) for label in labels
    }
    lines = [
        f"| 비교 | {_phase_head(scenario)} |",
        "|---|" + "---:|" * len(labels),
    ]
    for policy, ref in COMPARISONS:
        if not any((policy, ref) in per_phase[label] for label in labels):
            continue
        cells = [_paired_cell(per_phase[label].get((policy, ref))) for label in labels]
        lines.append(f"| {policy} − {ref} | " + " | ".join(cells) + " |")
    return lines


def aux_table(results: Sequence[EpisodeResult], scenario: ScenarioSpec) -> list[str]:
    """표 (c) — 보조 지표의 seed 평균 (구간 × 정책)."""
    labels = phase_labels(scenario)
    head = " | ".join(name for _, _, name, _ in AUX_METRICS)
    lines = [
        f"| 구간 | 정책 | {head} |",
        "|---|---|" + "---:|" * len(AUX_METRICS),
    ]
    stats = {
        (label, metric): _by_policy(
            summarize(results, metric, by=("policy",), phase=label, scale=scale)
        )
        for label in labels
        for metric, scale, _, _ in AUX_METRICS
    }
    for label in labels:
        for policy in _policies_in(results):
            cells = [
                _num(stats[(label, metric)][policy]["mean"], digits)
                for metric, _, _, digits in AUX_METRICS
            ]
            lines.append(f"| `{label}` | {policy} | " + " | ".join(cells) + " |")
    return lines


def _applied_text(applied: Sequence[tuple[int, int]]) -> str:
    if not applied:
        return "없음"
    return ", ".join(f"{window} ({start / 1e6:g} s)" for window, start in applied)


def decision_rows(
    results: Sequence[EpisodeResult], scenario: ScenarioSpec, phase_us: int
) -> list[dict]:
    """에피소드마다 `decision_check` (정책 → seed 순)."""
    plans = policy_plans(phase_us)
    order = {p: i for i, p in enumerate(_policies_in(results))}
    rows = [
        decision_check(ep, scenario, plans.get(ep.policy, ()))
        for ep in sorted(results, key=lambda e: (order[e.policy], e.seed))
    ]
    return rows


def decision_table(
    results: Sequence[EpisodeResult], scenario: ScenarioSpec, phase_us: int
) -> list[str]:
    """표 (d) — 결정 로그: 적용 창(시작 시각)·거부·창별 P-EDCA 값 = 예약."""
    rows = decision_rows(results, scenario, phase_us)
    plans = policy_plans(phase_us)
    lines = [
        "| 정책 | 예약 (at → 조합) | seed 수 | 결정 수 | 적용 수 | 적용 창 (창 시작) | 거부 | 창별 P-EDCA 값 = 예약 |",
        "|---|---|---:|---:|---:|---|---:|---:|",
    ]
    for policy in _policies_in(results):
        mine = [r for r in rows if r["policy"] == policy]
        plan = plans.get(policy, ())
        plan_text = "없음 (기본값)" if not plan else ", ".join(
            f"{at / 1e6:g} s → {mid} `{combo_label(MENU[mid])}`" for at, mid in plan
        )
        applied = {tuple(r["applied"]) for r in mine}
        applied_text = (
            _applied_text(mine[0]["applied"]) + (" — seed 전부 같음" if len(mine) > 1 else "")
            if len(applied) == 1
            else "seed마다 다름: " + "; ".join(
                f"seed {r['seed']}: {_applied_text(r['applied'])}" for r in mine
            )
        )
        decisions = {r["decisions"] for r in mine}
        applied_counts = {r["applied_count"] for r in mine}
        lines.append(
            f"| {policy} | {plan_text} | {len(mine)} | "
            f"{'/'.join(str(v) for v in sorted(decisions))} | "
            f"{'/'.join(str(v) for v in sorted(applied_counts))} | {applied_text} | "
            f"{sum(r['rejections'] for r in mine)} | {sum(r['matches'] for r in mine)} / {len(mine)} |"
        )
    return lines


def episode_table(results: Sequence[EpisodeResult], scenario: ScenarioSpec) -> list[str]:
    """부록 — 에피소드별 최악 VO STA p95 (ms) [구간 VO 표본 수]."""
    labels = phase_labels(scenario)
    order = {p: i for i, p in enumerate(_policies_in(results))}
    lines = [
        "| 정책 | seed | " + " | ".join(f"`{label}`" for label in labels) + " | 벽시계 s |",
        "|---|---:|" + "---:|" * len(labels) + "---:|",
    ]
    for ep in sorted(results, key=lambda e: (order[e.policy], e.seed)):
        cells = []
        for label in labels:
            kpi = ep.phase_kpi[label]
            p95 = kpi["worst_vo_p95_us"]
            p95_ms = _num(p95 * _US_TO_MS, 2) if _finite(p95) else "nan"
            cells.append(f"{p95_ms} [{kpi['vo_samples']}]")
        lines.append(f"| {ep.policy} | {ep.seed} | " + " | ".join(cells) + f" | {ep.wall_s:.0f} |")
    return lines


def render_summary(
    results: Sequence[EpisodeResult],
    scenario: ScenarioSpec,
    phase_us: int,
    *,
    elapsed_s: float | None = None,
    workers: int | None = None,
) -> str:
    """summary.md 본문 — 표 (a)~(d)와 부록. **판정 없음.**"""
    results = list(results)
    seeds = sorted({ep.seed for ep in results})
    episode_us = results[0].episode_us if results else 0
    walls = [ep.wall_s for ep in results]
    populations = []
    for phase in scenario.phases:
        who = "VO 전원" if phase.kpi_sta_ids is None else f"VO {list(phase.kpi_sta_ids)}"
        populations.append(f"`{phase.label}` [{phase.start_us / 1e6:g}, {phase.end_us / 1e6:g}) s {who}")
    run_line = f"- 실행: {len(results)} 에피소드 (정책 {len(_policies_in(results))} × seed {seeds})"
    if workers is not None:
        run_line += f", workers {workers}"
    if elapsed_s is not None:
        run_line += f", 벽시계 {elapsed_s / 60:.1f}분"
    if walls:
        run_line += f" · 에피소드 벽시계 평균 {sum(walls) / len(walls):.0f} s, 최대 {max(walls):.0f} s"
    lines = [
        "# S2 판정 1 재료 — 정적 오라클 대 구간 오라클 (표만, 판정 없음)",
        "",
        f"- 생성: {datetime.now():%Y-%m-%d %H:%M} · `experiments/s2_oracle.py` (작업 4a)",
        f"- 시나리오: `{scenario.name}` — {episode_us / 1e6:g} s, 창 {scenario.window_us / 1e3:g} ms, "
        f"warm-up {WARMUP_WINDOWS}창, 80 MHz · VO MSDU {VO_MSDU_BYTES} B (`s2_intel` + 구간 `{STEADY}`)",
        "- 구간·모집단: " + " · ".join(populations),
        run_line,
        f"- 기본값 = D2.0 Table 37-1 `{DEFAULT_LABEL}`; M2 = `{combo_label(MENU['M2'])}`, "
        f"M3 = `{combo_label(MENU['M3'])}` (DESIGN-agent-policy §6.3 메뉴 ID)",
        "- 주 지표: 최악 VO STA p95 (구간 모집단 STA별 p95 선형 보간의 최댓값). CI95 = seed 간 t "
        "(하네스 `report.mean_ci95`). paired Δ = 같은 seed의 (정책 − 기준), 음수 = 정책이 작다; "
        "상대 % = Δ̄ / 기준 평균 × 100 (점추정).",
        "- **판정 없음** — 표만 싣는다.",
        "",
        "## (a) 최악 VO STA p95 (ms) — mean ± CI95",
        "",
        *main_table(results, scenario),
        "",
        "## (b) paired 차이 — 최악 VO STA p95 (ms), Δ [CI95] (상대 %)",
        "",
        *paired_table(results, scenario),
        "",
        "## (c) 보조 지표 — seed 평균 (지연 ms; DS-CTS·TXOP는 구간 안의 수)",
        "",
        *aux_table(results, scenario),
        "",
        "## (d) 결정 로그 — 적용 시각·거부",
        "",
        "적용 창 = 결정 로그에서 `applied`가 참인 창(번호와 창 시작 시각). 창별 P-EDCA 값 = 예약: 창마다 "
        "`info.bss_params[0].pedca`(그 창 동안 걸린 값; 창 0은 설정값)가 예약에서 유도한 값과 같은 seed 수.",
        "",
        *decision_table(results, scenario, phase_us),
        "",
        "## 부록 A — 에피소드별 최악 VO STA p95 (ms) [구간 VO 표본 수]",
        "",
        *episode_table(results, scenario),
        "",
        "## 부록 B — 하네스 `summary_table` 원표 (최악 VO STA p95, ms)",
    ]
    for label in phase_labels(scenario):
        lines += [
            "",
            summary_table(
                summarize(results, "worst_vo_p95_us", phase=label, scale=_US_TO_MS),
                title=f"[{label}] summarize",
            ),
            "",
            summary_table(
                paired(results, "worst_vo_p95_us", "P0", phase=label, scale=_US_TO_MS),
                title=f"[{label}] paired vs P0",
            ),
        ]
    lines.append("")
    return "\n".join(lines)


# ======================================================================
# 예상 시간·dry-run
# ======================================================================
def episode_cost_s(phase_us: int) -> float:
    """에피소드 하나의 예상 벽시계 (s) — 구간마다 (A + B × 활성 STA 수) × 구간 길이."""
    return sum((_COST_A_S + _COST_B_S * n) * phase_us / 1e6 for n in S2_STAS)


def estimate_wall_s(num_episodes: int, workers: int, phase_us: int) -> float:
    """에피소드가 같은 길이라 물결(wave) 수 × 에피소드 하나."""
    if num_episodes <= 0:
        return 0.0
    waves = math.ceil(num_episodes / max(1, min(workers, num_episodes)))
    return waves * episode_cost_s(phase_us)


def dry_run_text(
    scenario: ScenarioSpec,
    policies: Sequence[PolicySpec],
    seeds: Sequence[int],
    *,
    phase_us: int,
    workers: int,
    out_dir: Path,
) -> str:
    episode_us = scenario.build(seeds[0]).sim_time
    total = len(policies) * len(seeds)
    plans = policy_plans(phase_us)
    lines = [
        f"dry-run — 시나리오 {scenario.name} ({episode_us / 1e6:g} s, 창 {scenario.window_us / 1e3:g} ms, "
        f"warm-up {WARMUP_WINDOWS}창), 정책 {len(policies)} × seed {list(seeds)} = {total} 에피소드, "
        f"workers {workers}",
        "  구간: " + " · ".join(
            f"{p.label} [{p.start_us / 1e6:g}, {p.end_us / 1e6:g}) s "
            + ("VO 전원" if p.kpi_sta_ids is None else f"VO {list(p.kpi_sta_ids)}")
            for p in scenario.phases
        ),
    ]
    for spec in policies:
        plan = plans.get(spec.name, ())
        what = "기본값 " + DEFAULT_LABEL if not plan else " → ".join(
            f"{at / 1e6:g} s: {mid} {combo_label(MENU[mid])}" for at, mid in plan
        )
        lines.append(f"  {spec.name:<6s} {what}")
    lines.append(
        f"  예상 벽시계 ≈ {estimate_wall_s(total, workers, phase_us) / 60:.0f}분 (에피소드 ≈ "
        f"{episode_cost_s(phase_us):.0f} s × 물결 {math.ceil(total / max(1, min(workers, total)))} — "
        "12개 동시 실행 기준 모형, 실측은 부하에 따라 다르다)"
    )
    lines.append(f"  결과 디렉터리: {out_dir} (dry-run은 아무것도 쓰지 않는다)")
    return "\n".join(lines)


# ======================================================================
# 실행
# ======================================================================
def run_experiment(
    seeds: Sequence[int],
    *,
    phase_us: int = int(PHASE_S * 1e6),
    window_us: int = WINDOW_US,
    workers: int = WORKERS,
    out_dir: str | Path = DEFAULT_OUT,
    overwrite: bool = False,
    log: Callable[[str], None] = print,
) -> tuple[ScenarioSpec, list[EpisodeResult], str]:
    """행렬(시나리오 1 × 정책 4 × seed) 실행 → `summary.md`. (시나리오, 결과, 요약 본문)을 돌려준다.

    `main`이 인자를 풀어 부른다. 결과 파일은 하네스 `run_matrix(out_dir=...)`가 쓴다 — 이전 결과가
    있으면 `overwrite=True` 없이는 에피소드를 돌리기 전에 FileExistsError.
    """
    scenario = build_scenario(phase_us, window_us)
    policies = build_policies(phase_us)
    out_dir = Path(out_dir)
    seeds = list(seeds)
    total = len(policies) * len(seeds)
    log(
        f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 시작 — {scenario.name} × {[p.name for p in policies]} "
        f"× seed {seeds} = {total} 에피소드, workers {workers}, 예상 "
        f"{estimate_wall_s(total, workers, phase_us) / 60:.0f}분"
    )
    started = time.time()
    results = run_matrix(
        [scenario], policies, seeds,
        workers=workers, out_dir=out_dir, overwrite=overwrite,
        on_result=lambda done, n, ep: log(
            f"  [{done:3d}/{n}] {(time.time() - started) / 60:6.1f}분  {ep.policy:<6s} "
            f"seed {ep.seed}  ({ep.wall_s:.0f} s)  steady 최악 p95 "
            f"{_num(ep.phase_kpi[STEADY]['worst_vo_p95_us'] * _US_TO_MS, 2)} ms"
        ),
    )
    elapsed = time.time() - started
    text = render_summary(results, scenario, phase_us, elapsed_s=elapsed, workers=workers)
    (out_dir / SUMMARY_MD).write_text(text, encoding="utf-8")
    log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 끝 — 벽시계 {elapsed / 60:.1f}분. 결과: {out_dir}")
    return scenario, results, text


# ======================================================================
# CLI
# ======================================================================
def _int_list(text: str) -> list[int]:
    try:
        values = [int(v) for v in text.split(",") if v.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 정수여야 한다: {text!r}") from None
    if not values or len(set(values)) != len(values):
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 중복 없는 정수여야 한다: {text!r}")
    return values


def main(argv: list[str] | None = None, *, log: Callable[[str], None] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seeds", type=_int_list, default=list(SEEDS), help="예: 1,2,3,4,5")
    parser.add_argument("--workers", type=int, default=WORKERS, help=f"프로세스 수 (기본 {WORKERS})")
    parser.add_argument("--out", default=None, help=f"결과 디렉터리 (기본 {DEFAULT_OUT})")
    parser.add_argument("--phase-s", type=float, default=PHASE_S, help="구간 길이 (s, 기본 6)")
    parser.add_argument("--window-ms", type=float, default=WINDOW_US / 1e3,
                        help="결정 간격 (ms, 기본 1000 — 결정 6). 짧은 배선 점검용")
    parser.add_argument("--dry-run", action="store_true", help="구성·예상 시간만 (아무것도 쓰지 않는다)")
    parser.add_argument("--overwrite", action="store_true", help="이전 결과가 있어도 새로 쓴다")
    args = parser.parse_args(argv)

    if args.workers < 1:
        parser.error("--workers는 1 이상")
    if args.phase_s <= 0 or args.window_ms <= 0:
        parser.error("--phase-s·--window-ms는 양수")
    phase_us = int(round(args.phase_s * 1e6))
    window_us = int(round(args.window_ms * 1e3))
    try:
        scenario = build_scenario(phase_us, window_us)  # 인자 오류는 여기서 (실행 전)
    except ValueError as exc:
        parser.error(str(exc))
    out_dir = Path(args.out) if args.out else DEFAULT_OUT

    if args.dry_run:
        print(dry_run_text(scenario, build_policies(phase_us), args.seeds, phase_us=phase_us,
                           workers=args.workers, out_dir=out_dir))
        return 0

    try:
        _, _, text = run_experiment(
            args.seeds, phase_us=phase_us, window_us=window_us, workers=args.workers,
            out_dir=out_dir, overwrite=args.overwrite,
            log=log or (lambda msg: print(msg, file=sys.stderr, flush=True)),
        )
    except FileExistsError as exc:
        parser.error(f"{exc} — 이 스크립트에서는 --overwrite")
    print(text)
    print("판정은 여기서 하지 않는다 — 표만 싣는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
