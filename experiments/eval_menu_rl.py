"""메뉴 RL 평가 — 학습된 정책(greedy) 대 P0·P1·P2, S2와 S4 (작업 5, 판정 2 재료, experiments/README 실험 7).

## 무엇을 묻는가

학습된 메뉴 정책(P3′ `MenuQPolicy` 또는 P8 `MenuDQNPolicy`, **평가 모드 = greedy, 학습 안 함**)을 평가 하네스로
기준 정책과 같은 seed(paired — 같은 seed = 같은 트래픽 도착, CRN)로 돌려 구간별 최악 VO STA p95(결정 3)를 표로 낸다.
**이 스크립트는 판정하지 않는다** — 판정 2는 별도로 한다.

| 정책 | 클래스 | 행동 |
|---|---|---|
| `P0` | `DefaultPolicy` | 없음 — D2.0 기본값 (M4) |
| `P1-M3` | `FixedParamsPolicy(M3)` | 정적 오라클 — S1 12·16대 최선 `a2_cw1-3_ds0_p4_q1` (실험 6과 같다) |
| `P2` | `ScheduledParamsPolicy` | 구간 오라클 — 구간마다 그 활성 STA 수의 S1 최선(§6.3, seed 1–3) |
| `P3-menuQ` / `P8-DQN` | 체크포인트의 정책 | 메뉴 인덱스를 창마다 고른다(greedy) |

## 시나리오 (전부 창 1 s, warm-up 1창 — 결정 6·12(a), 80 MHz · VO 160 B)

- **S2** `s2_intel(((8, 6 s), (16, 6 s), (8, 6 s)))` + 구간 `steady` [1, 18) s(모집단 VO 전원) — 실험 6과 같은 설정.
  P2 = [(0, M2), (6 s, M3), (12 s, M2)](실험 6의 P2와 같다).
- **S4 일반화**(논문 방향 정제판 "S4": 조정에 쓰지 않은 STA 수와 다른 전이 순서 — 학습에 쓰지 않았다):
  - `S4-n6`·`S4-n10`·`S4-n14` = `s1_intel(N, episode 18 s)` (VO 2·3·4대 — 0467r1 표). 구간 `steady` [1, 18) s 하나.
    P2 = 그 STA 수의 S1 최선 — 그리드에 없는 STA 수라 **가장 가까운 그리드 STA 수(동률이면 큰 쪽)**의 최선을 쓴다:
    6 → 8대(M2), 10 → 12대(M3), 14 → 16대(M3). (열린 점 — 6·10대의 정답은 그리드에 없다.)
  - `S4-n16-8-16` = `s2_intel(((16, 6 s), (8, 6 s), (16, 6 s)))` + `steady`. P2 = [(0, M3), (6 s, M2), (12 s, M3)].

시나리오마다 하네스 `run_matrix`를 따로 부른다(P2의 예약이 시나리오마다 다르다) — 결과는 `--out/<시나리오 이름>/`.

## 표 (`summary.md`)

(a) 구간별 최악 VO STA p95 mean ± CI95 (b) RL − P1, RL − P2 paired 격차 [CI95] (상대 %) (c) RL의 행동 분포 — 구간별
메뉴 항목 선택 비율(%), 미방문 상태 결정 수 (d) 결정 수·적용·거부·결정 지연(select 벽시계 ms) (e) 부록: 에피소드별 값.

## 실행

    python3 experiments/eval_menu_rl.py --checkpoint experiments/results/menu_rl/tabq/final.json --dry-run
    nohup python3 experiments/eval_menu_rl.py --checkpoint experiments/results/menu_rl/tabq/final.json \\
        > experiments/results/menu_rl/eval.log 2>&1 &                               # S2·S4 × seed 1–5 = 100 에피소드
    python3 experiments/eval_menu_rl.py --checkpoint A.json --checkpoint B.npz ...   # 두 정책을 같은 기준선과 함께
    python3 experiments/eval_menu_rl.py --checkpoint F2.json --features v2 ...       # 관측 특징 v2 체크포인트
    python3 experiments/eval_menu_rl.py --checkpoint A.json --checkpoint F2.json --features v1,v2 ...  # 섞어서

`--features`(기본 v1)는 체크포인트에 기록된 관측 특징 집합(DESIGN-agent-policy §7.11)의 **확인**이다 — 다르면
불러오지 않는다. 하나를 주면 모든 체크포인트에, 쉼표 목록이면 `--checkpoint` 순서대로 하나씩 적용한다.

## RL 재학습 선택지 (작업 묶음 1, DESIGN-agent-policy §7.13 — 전부 기본 끔)

- 메뉴는 체크포인트에서 읽는다(`--menu` 없음). 메뉴 v2(`MENU_V2`)·메뉴 v2 × BE AIFSN(`MENU_V2_BE`, 결정 60) 체크포인트는
  이름 M1·M2·M8이 결정 14와 다른 조합이라, 기준 정책 P1-M3·P2는 **결정 14의 `MENU_K8`에서** 이름으로 꺼낸다
  (`baseline_menu` — 요약 머리에 밝힌다). 그 밖의 메뉴는 지금처럼 이름이 결정 14와 같은 조합이어야 한다.
- `--features v3` 체크포인트가 있으면 env 관측 v3을 자동으로 켠다(`EnvOptions(obs_v3=True)`; `--obs-v3`로 직접 켤 수도 있다).
- `--window-ms 500 --obs-window-ms 1000`: 결정 38의 500 ms 결정 + 1 s 미끄럼 관측 창. warm-up은 관측 창(1 s = 2창).
- `--reward v2`·`v3`: 결정 로그에 기록되는 보상만 바뀐다(평가 정책은 학습하지 않는다 — 로그의 일관성용). v3(결정 75)이면 관측에
  창 전체 BE 굶주림 지시자 b(결정 77)와 그 셈도 실린다.
- `--worst-p95-queue-age`: 결정 67 — 관측 v3·보상의 최악 VO STA p95에서 표본 0인 활성 VO STA를 창 끝 큐의 가장 오래된
  VO 프레임 대기 시간으로 대체한다. 학습 때 켰으면 평가에서도 켤 것(정책 입력이 같아야 한다 — 체크포인트에는 기록되지 않고
  학습 `config.json`에 있다). 켜면 `episodes.jsonl`의 `env_options`에 `worst_p95_queue_age: true`가 남는다.
- 하네스 KPI(구간 최악 VO STA p95, 결정 3)는 이 선택지들과 무관하다 — 표의 지표는 그대로다.
- 메뉴 K = 15(`MENU_V2_BE_OFF`, 결정 83 — 끔 항목) 체크포인트도 기준 정책을 `MENU_K8`에서 꺼낸다. 체크포인트에 활성 P-EDCA 지원
  기준(`active_pedca: "capable"`, 결정 83 ②)이 기록돼 있으면 env `active_pedca_capable`을 자동으로 켠다 — 학습 때와 같은 관측이어야
  한다. 기준이 서로 다른 체크포인트를 한 평가에 섞으면 거부한다(같은 env를 모든 정책에 준다).
- 메뉴 v3(`MENU_V3`·`MENU_V3_BE`·`MENU_V3_BE_OFF`, K = 6·12·13 — 결정 135 ①, M2 빈자리) 체크포인트도 같다 — 기준 정책을 `MENU_K8`에서 꺼낸다.
"""

from __future__ import annotations

import argparse
import functools
import math
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim.agent import FEATURE_SETS, MENU_K8, ActionMenu, load_menu_policy, policy_from_snapshot  # noqa: E402
from pedca_sim.agent.env import EnvOptions  # noqa: E402
from pedca_sim.agent.menu import MENU_V2, MENU_V2_BE, MENU_V2_BE_OFF, MENU_V3, MENU_V3_BE, MENU_V3_BE_OFF  # noqa: E402
from pedca_sim.agent.menu_train import rationale_mode, warmup_windows_for  # noqa: E402
from pedca_sim.agent.types import REWARD_VERSIONS  # noqa: E402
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
    s1_intel,
    s2_intel,
    summarize,
)

# ======================================================================
# 축
# ======================================================================
SEEDS: tuple[int, ...] = (1, 2, 3, 4, 5)
WORKERS = 8
PHASE_S = 6.0
EPISODE_S = 18.0
WINDOW_MS = 1000.0
WARMUP_WINDOWS = 1
VO_MSDU_BYTES = 160
SCENARIO_GROUPS = ("s2", "s4")
S2_STAS: tuple[int, ...] = (8, 16, 8)
S4_REVERSED_STAS: tuple[int, ...] = (16, 8, 16)
S4_STATIC_STAS: tuple[int, ...] = (6, 10, 14)

#: S1 STA 수별 최선 — DESIGN-agent-policy §6.3 (거친 그리드 seed 1–3), 결정 14 메뉴의 이름. 실험 6의 P2와 같은 출처.
S1_BEST: dict[int, str] = {4: "M1", 8: "M2", 12: "M3", 16: "M3"}
#: 정적 오라클 P1의 항목 (실험 6의 P1-M3).
P1_ITEM = "M3"
BASELINES: tuple[str, ...] = ("P0", "P1-M3", "P2")
ALGO_NAMES = {"tabq": "P3-menuQ", "dqn": "P8-DQN"}

STEADY = "steady"
DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "menu_rl" / "eval"
SUMMARY_MD = "summary.md"
_US_TO_MS = 1e-3

#: 예상 시간 모형 — `s2_oracle.py`와 같다(시뮬레이션 1 s당 A + B × 활성 STA 수, 12개 동시 실행 기준).
_COST_A_S = 5.8
_COST_B_S = 1.375


def check_baseline_menu(menu: ActionMenu) -> None:
    """기준 정책(P1-M3·P2)이 쓰는 항목 이름이 이 메뉴에서도 결정 14(`MENU_K8`)와 같은 조합인지 확인한다.

    `build_policies`는 P1·P2의 행동을 **체크포인트의 메뉴에서 이름으로** 꺼낸다. `S1_BEST`·`P1_ITEM`은
    §6.3의 조합(`MENU_K8`의 이름)으로 정한 것이라, 다른 메뉴로 학습한 체크포인트에서 "M3"이 다른 조합이면
    P1-M3·P2가 조용히 다른 기준선이 된다(표 머리의 이름은 그대로). 그런 메뉴는 거부한다.
    """
    for name in sorted({P1_ITEM, *S1_BEST.values()}):
        expected = MENU_K8.label_of(MENU_K8.index_of(name))
        try:
            got = menu.label_of(menu.index_of(name))
        except ValueError:
            got = None
        if got != expected:
            raise ValueError(
                f"체크포인트 메뉴의 {name!r} 가 {got!r} 다 — 기준 정책(P1-M3·P2)은 결정 14의 {name} = {expected} 로 "
                "정의되어 있다(DESIGN-agent-policy §6.3·§7.7). 메뉴가 다른 체크포인트로는 이 기준선과 비교할 수 없다"
            )


#: 기준 정책을 결정 14 메뉴에서 꺼내는 등록된 메뉴 (모듈 독스트링 "RL 재학습 선택지").
_K8_BASELINE_MENUS = (MENU_V2, MENU_V2_BE, MENU_V2_BE_OFF, MENU_V3, MENU_V3_BE, MENU_V3_BE_OFF)


def baseline_menu(menu: ActionMenu) -> ActionMenu:
    """기준 정책(P1-M3·P2)의 행동을 꺼낼 메뉴. 체크포인트 메뉴의 기준 이름이 결정 14와 같은 조합이면 그 메뉴(지금까지와
    같다), 등록된 메뉴 v2·v2-BE면 `MENU_K8`, 그 밖은 `check_baseline_menu`의 ValueError."""
    try:
        check_baseline_menu(menu)
        return menu
    except ValueError:
        if any(menu == registered for registered in _K8_BASELINE_MENUS):
            return MENU_K8
        raise


def s1_best_item(num_sta: int) -> str:
    """활성 STA 수 → S1 최선 항목. 그리드(4·8·12·16)에 없으면 가장 가까운 STA 수, 동률이면 큰 쪽."""
    nearest = min(S1_BEST, key=lambda n: (abs(n - num_sta), -n))
    return S1_BEST[nearest]


# ======================================================================
# 시나리오
# ======================================================================
@dataclass(frozen=True)
class EvalScenario:
    """평가 시나리오 하나 — 하네스 스펙, 구간별 활성 STA 수, 구간 오라클 예약."""

    key: str  # "S2" | "S4-n6" | ... | "S4-rev"
    spec: ScenarioSpec
    phase_stas: tuple[int, ...]  # 구간마다 활성 STA 수 (steady 제외)
    p2_plan: tuple[tuple[int, str], ...]  # ((at_us, 메뉴 이름), ...)


def _with_steady(base: ScenarioSpec, name: str, env_options: EnvOptions | None = None) -> ScenarioSpec:
    steady = PhaseSpec(STEADY, base.phases[0].start_us, base.phases[-1].end_us)
    return ScenarioSpec(name=name, build=base.build, window_us=base.window_us, phases=base.phases + (steady,),
                        env_options=env_options)


def _phased(key: str, stas: Sequence[int], prefix: str, phase_us: int, window_us: int,
            env_options: EnvOptions | None = None) -> EvalScenario:
    base = s2_intel(
        tuple((n, phase_us) for n in stas), VO_MSDU_BYTES, window_us=window_us,
        warmup_windows=warmup_windows_for(window_us, env_options),
    )
    name = prefix + base.name[2:]  # "S2-n…" → "S4-n…" (설정은 s2_intel 그대로)
    plan = tuple((i * phase_us, s1_best_item(n)) for i, n in enumerate(stas))
    return EvalScenario(key, _with_steady(base, name, env_options), tuple(stas), plan)


def _static(num_sta: int, episode_us: int, window_us: int, env_options: EnvOptions | None = None) -> EvalScenario:
    base = s1_intel(
        num_sta, VO_MSDU_BYTES, episode_us=episode_us, window_us=window_us,
        warmup_windows=warmup_windows_for(window_us, env_options),
    )
    spec = ScenarioSpec(name="S4" + base.name[2:], build=base.build, window_us=base.window_us, phases=base.phases,
                        env_options=env_options)
    return EvalScenario(f"S4-n{num_sta}", spec, (num_sta,), ((0, s1_best_item(num_sta)),))


def build_scenarios(
    groups: Sequence[str] = SCENARIO_GROUPS,
    *,
    phase_us: int = int(PHASE_S * 1e6),
    episode_us: int = int(EPISODE_S * 1e6),
    window_us: int = int(WINDOW_MS * 1e3),
    env_options: EnvOptions | None = None,
) -> list[EvalScenario]:
    """`groups` ⊂ {"s2", "s4"} → 평가 시나리오 목록 (S2, S4-n6, S4-n10, S4-n14, S4-rev 순).

    `env_options`(기본 None = 지금까지의 env)는 모든 시나리오에 같이 싣는다 — 관측 창이 있으면 warm-up도 관측 창이다.
    """
    bad = [g for g in groups if g not in SCENARIO_GROUPS]
    if bad:
        raise ValueError(f"시나리오 묶음 {bad} — 가능: {list(SCENARIO_GROUPS)}")
    if env_options is not None and env_options.is_default:
        env_options = None
    out = []
    if "s2" in groups:
        out.append(_phased("S2", S2_STAS, "S2", phase_us, window_us, env_options))
    if "s4" in groups:
        out += [_static(n, episode_us, window_us, env_options) for n in S4_STATIC_STAS]
        out.append(_phased("S4-rev", S4_REVERSED_STAS, "S4", phase_us, window_us, env_options))
    return out


def eval_env_options(
    learned: Sequence["LearnedPolicy"], *, obs_window_us: int | None = None, reward: str = "v1", obs_v3: bool = False,
    worst_p95_queue_age: bool = False,
) -> EnvOptions | None:
    """평가 env 선택지 — v3 체크포인트가 하나라도 있으면 관측 v3을 켠다. 전부 기본이면 None.

    `worst_p95_queue_age`(결정 67)는 최악 STA p95를 계산하는 설정(관측 v3 또는 보상 v2)에서만 받는다(`EnvOptions`가 거부).
    체크포인트의 활성 P-EDCA 기준(결정 83 ②)이 지원 기준이면 env `active_pedca_capable`을 켜고, 기준이 섞이면 거부한다."""
    modes = {getattr(lp, "active_pedca", "member") for lp in learned}
    if len(modes) > 1:
        raise ValueError(f"체크포인트의 활성 P-EDCA 기준이 섞였다 {sorted(modes)} — 한 평가의 env는 하나다(결정 83 ②)")
    options = EnvOptions(
        obs_window_us=obs_window_us,
        obs_v3=obs_v3 or any(lp.feature_set == "v3" for lp in learned),
        reward=reward,
        worst_p95_queue_age=worst_p95_queue_age,
        active_pedca_capable=modes == {"capable"},
    )
    return None if options.is_default else options


# ======================================================================
# 정책
# ======================================================================
@dataclass(frozen=True)
class LearnedPolicy:
    """평가할 학습 정책 — 이름, 알고리즘, 체크포인트 경로, 스냅샷(워커로 pickle)."""

    name: str
    algo: str
    path: str
    snapshot: dict
    menu: ActionMenu
    feature_set: str = "v1"
    #: 체크포인트에 기록된 활성 P-EDCA 기준(결정 83 ② — "member"/"capable").
    active_pedca: str = "member"


def resolve_feature_sets(feature_sets: Sequence[str] | None, n: int) -> list[str | None]:
    """`--features` → 체크포인트마다 확인할 특징 집합. None = 확인 안 함, 하나 = 전부에, n개 = 순서대로."""
    if feature_sets is None:
        return [None] * n
    feature_sets = list(feature_sets)
    bad = [f for f in feature_sets if f not in FEATURE_SETS]
    if bad:
        raise ValueError(f"--features {bad} — 가능: {list(FEATURE_SETS)}")
    if len(feature_sets) == 1:
        return feature_sets * n
    if len(feature_sets) != n:
        raise ValueError(f"--features {len(feature_sets)}개 ≠ --checkpoint {n}개 (하나 또는 체크포인트 수만큼)")
    return feature_sets


def load_learned(
    paths: Sequence[str],
    names: Sequence[str] | None = None,
    feature_sets: Sequence[str] | None = None,
) -> list[LearnedPolicy]:
    """체크포인트들 → `LearnedPolicy`. 이름 기본값은 알고리즘별(P3-menuQ·P8-DQN), 겹치면 `-2`, `-3`.

    `feature_sets`(`resolve_feature_sets`)를 주면 체크포인트에 기록된 관측 특징 집합과 다를 때 거부한다.
    """
    if names is not None and len(names) != len(paths):
        raise ValueError(f"--names {len(names)}개 ≠ --checkpoint {len(paths)}개")
    expected = resolve_feature_sets(feature_sets, len(paths))
    out: list[LearnedPolicy] = []
    used: set[str] = set()
    for i, path in enumerate(paths):
        policy = load_menu_policy(path, feature_set=expected[i])
        name = names[i] if names is not None else ALGO_NAMES[policy.algo]
        if names is None:
            base, k = name, 2
            while name.casefold() in used:
                name, k = f"{base}-{k}", k + 1
        if name.casefold() in used or name.casefold() in {b.casefold() for b in BASELINES}:
            raise ValueError(f"정책 이름 {name!r} 가 겹친다")
        used.add(name.casefold())
        out.append(LearnedPolicy(name, policy.algo, str(path), policy.snapshot(), policy.menu, policy.feature_set,
                                 policy.active_pedca))
    return out


def build_policies(scenario: EvalScenario, learned: Sequence[LearnedPolicy], menu: ActionMenu) -> list[PolicySpec]:
    """P0·P1-M3·P2(이 시나리오의 예약)·학습 정책들(greedy, learn=False). `make`는 전부 pickle된다.

    기준 정책의 행동은 `baseline_menu(menu)`에서 꺼낸다 — 메뉴 v2·v2-BE 체크포인트면 결정 14의 `MENU_K8`.
    """
    menu = baseline_menu(menu)
    schedule = tuple((at_us, menu[name]) for at_us, name in scenario.p2_plan)
    specs = [
        PolicySpec("P0", DefaultPolicy),
        PolicySpec("P1-M3", functools.partial(FixedParamsPolicy, menu[P1_ITEM])),
        PolicySpec("P2", functools.partial(ScheduledParamsPolicy, schedule)),
    ]
    for lp in learned:
        specs.append(
            PolicySpec(lp.name, functools.partial(policy_from_snapshot, lp.snapshot, greedy=True), learn=False)
        )
    return specs


# ======================================================================
# 표
# ======================================================================
def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _num(value, digits: int = 2) -> str:
    return f"{value:.{digits}f}" if _finite(value) else "nan"


def _signed(value, digits: int = 2) -> str:
    return f"{value:+.{digits}f}" if _finite(value) else "nan"


def _mean_pm(row: dict | None, digits: int = 2) -> str:
    if row is None or not _finite(row["mean"]):
        return "nan"
    half = row["ci95_half"]
    return _num(row["mean"], digits) if not _finite(half) else f"{_num(row['mean'], digits)} ± {_num(half, digits)}"


def _paired_cell(row: dict | None) -> str:
    if row is None:
        return "—"
    return (
        f"{_signed(row['mean_diff'])} [{_signed(row['ci95_low'])}, {_signed(row['ci95_high'])}] "
        f"({_signed(row['rel_change_pct'], 1)} %)"
    )


def _labels(scenario: EvalScenario) -> list[str]:
    return [p.label for p in scenario.spec.phases]


def _phase_head(scenario: EvalScenario) -> str:
    return " | ".join(
        f"`{p.label}` [{p.start_us / 1e6:g}, {p.end_us / 1e6:g}) s" for p in scenario.spec.phases
    )


def _policy_order(results: Sequence[EpisodeResult]) -> list[str]:
    seen: list[str] = []
    for ep in results:
        if ep.policy not in seen:
            seen.append(ep.policy)
    base = [p for p in BASELINES if p in seen]
    return base + [p for p in seen if p not in base]


def p95_table(scenario: EvalScenario, results: Sequence[EpisodeResult]) -> list[str]:
    """(a) 구간별 최악 VO STA p95 (ms) mean ± CI95."""
    labels = _labels(scenario)
    stats = {
        label: {
            row["policy"]: row
            for row in summarize(results, "worst_vo_p95_us", by=("policy",), phase=label, scale=_US_TO_MS)
        }
        for label in labels
    }
    n = max((row["n"] for per in stats.values() for row in per.values()), default=0)
    lines = [f"| 정책 (seed {n}) | {_phase_head(scenario)} |", "|---|" + "---:|" * len(labels)]
    for policy in _policy_order(results):
        lines.append(f"| {policy} | " + " | ".join(_mean_pm(stats[label].get(policy)) for label in labels) + " |")
    return lines


def gap_table(scenario: EvalScenario, results: Sequence[EpisodeResult], learned: Sequence[str]) -> list[str]:
    """(b) 학습 정책 − P1, − P2 (paired, ms) [CI95] (상대 %)."""
    labels = _labels(scenario)
    lines = [f"| 비교 | {_phase_head(scenario)} |", "|---|" + "---:|" * len(labels)]
    for reference in ("P1-M3", "P2", "P0"):
        per_label = {
            label: {
                row["policy"]: row
                for row in paired(results, "worst_vo_p95_us", reference, phase=label, scale=_US_TO_MS)
            }
            for label in labels
        }
        for name in learned:
            cells = [_paired_cell(per_label[label].get(name)) for label in labels]
            lines.append(f"| {name} − {reference} | " + " | ".join(cells) + " |")
    return lines


def action_counts(
    results: Sequence[EpisodeResult], scenario: EvalScenario, policy: str, menu: ActionMenu
) -> dict[str, dict]:
    """학습 정책의 구간별 행동 분포 — `{label: {"counts": [K], "windows": n, "unseen": n}}` (결정 로그에서)."""
    out: dict[str, dict] = {}
    for phase in scenario.spec.phases:
        counts = [0] * len(menu)
        windows = unseen = 0
        for ep in results:
            if ep.policy != policy:
                continue
            for record in ep.decisions:
                if not record.get("decided") or not phase.covers(record["start_us"], record["end_us"]):
                    continue
                windows += 1
                if record.get("action") is not None:
                    counts[menu.index_of(record["action"])] += 1
                if rationale_mode(record.get("rationale")) == "unseen":
                    unseen += 1
        out[phase.label] = {"counts": counts, "windows": windows, "unseen": unseen}
    return out


def action_table(
    scenario: EvalScenario, results: Sequence[EpisodeResult], learned: Sequence[str], menu: ActionMenu
) -> list[str]:
    """(c) 구간별 메뉴 항목 선택 비율 (%) — seed 전부를 합친 창 수 기준."""
    names = list(menu.names)
    lines = [
        "| 정책 | 구간 | 창 | " + " | ".join(names) + " | 미방문 상태 |",
        "|---|---|---:|" + "---:|" * len(names) + "---:|",
    ]
    for policy in learned:
        table = action_counts(results, scenario, policy, menu)
        for label in _labels(scenario):
            entry = table[label]
            n = entry["windows"] or 1
            cells = [f"{100 * c / n:.0f}" if c else "·" for c in entry["counts"]]
            lines.append(
                f"| {policy} | `{label}` | {entry['windows']} | " + " | ".join(cells) + f" | {entry['unseen']} |"
            )
    return lines


def latency_table(results_by: dict[str, list[EpisodeResult]]) -> list[str]:
    """(d) 정책별 결정 수·적용·거부·결정 지연(ms) — 시나리오 전부."""
    lines = [
        "| 시나리오 | 정책 | 에피소드 | 결정 | 적용 | 거부 | 결정 지연 평균 ms | 최대 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key, results in results_by.items():
        for policy in _policy_order(results):
            mine = [ep for ep in results if ep.policy == policy]
            dec = sum(ep.kpi["decisions"] for ep in mine)
            app = sum(ep.kpi["actions_applied"] for ep in mine)
            rej = sum(ep.kpi["rejections"] for ep in mine)
            means = [ep.kpi["decision_ms_mean"] for ep in mine if _finite(ep.kpi["decision_ms_mean"])]
            maxes = [ep.kpi["decision_ms_max"] for ep in mine if _finite(ep.kpi["decision_ms_max"])]
            lines.append(
                f"| {key} | {policy} | {len(mine)} | {dec} | {app} | {rej} | "
                f"{_num(sum(means) / len(means), 4) if means else 'nan'} | {_num(max(maxes), 4) if maxes else 'nan'} |"
            )
    return lines


def episode_table(scenario: EvalScenario, results: Sequence[EpisodeResult]) -> list[str]:
    """(e) 에피소드별 최악 VO STA p95 (ms) [구간 VO 표본 수]."""
    labels = _labels(scenario)
    order = {p: i for i, p in enumerate(_policy_order(results))}
    lines = [
        "| 정책 | seed | " + " | ".join(f"`{x}`" for x in labels) + " | 벽시계 s |",
        "|---|---:|" + "---:|" * len(labels) + "---:|",
    ]
    for ep in sorted(results, key=lambda e: (order[e.policy], e.seed)):
        cells = []
        for label in labels:
            kpi = ep.phase_kpi[label]
            p95 = kpi["worst_vo_p95_us"]
            cells.append(f"{_num(p95 * _US_TO_MS) if _finite(p95) else 'nan'} [{kpi['vo_samples']}]")
        lines.append(f"| {ep.policy} | {ep.seed} | " + " | ".join(cells) + f" | {ep.wall_s:.0f} |")
    return lines


def render_summary(
    scenarios: Sequence[EvalScenario],
    results_by: dict[str, list[EpisodeResult]],
    learned: Sequence[LearnedPolicy],
    menu: ActionMenu,
    *,
    elapsed_s: float | None = None,
    workers: int | None = None,
) -> str:
    names = [lp.name for lp in learned]
    base = baseline_menu(menu)
    total = sum(len(v) for v in results_by.values())
    seeds = sorted({ep.seed for v in results_by.values() for ep in v})
    run = f"- 실행: {total} 에피소드 (시나리오 {len(results_by)} × 정책 {len(BASELINES) + len(learned)} × seed {seeds})"
    if workers is not None:
        run += f", workers {workers}"
    if elapsed_s is not None:
        run += f", 벽시계 {elapsed_s / 60:.1f}분"
    lines = [
        "# 메뉴 RL 평가 — 학습 정책(greedy) 대 P0·P1·P2 (표만, 판정 없음)",
        "",
        f"- 생성: {datetime.now():%Y-%m-%d %H:%M} · `experiments/eval_menu_rl.py` (작업 5)",
        run,
        "- 학습 정책: " + "; ".join(
            f"`{lp.name}` = {lp.algo} `{lp.path}` (관측 특징 {lp.feature_set})" for lp in learned
        ),
        "- 메뉴: " + " ".join(f"{it.name}={it.label}" for it in menu.items),
        *(
            ["- **기준 정책 P1-M3·P2의 항목 이름은 결정 14 메뉴(`MENU_K8`)의 것이다** — 학습 메뉴의 같은 이름(M1·M2·M8)과 "
             "조합이 다를 수 있다: " + " ".join(f"{it.name}={it.label}" for it in base.items)]
            if base is not menu else []
        ),
        f"- P1-M3 = `{base.label_of(base.index_of(P1_ITEM))}` 고정. P2 = 구간마다 그 활성 STA 수의 S1 최선(§6.3 seed 1–3: "
        + ", ".join(f"{n}대 {it}" for n, it in S1_BEST.items())
        + "; 그리드에 없는 STA 수는 가장 가까운 STA 수, 동률이면 큰 쪽).",
        "- 주 지표: 최악 VO STA p95 (구간 모집단 STA별 p95 선형 보간의 최댓값). CI95 = seed 간 t (하네스 `report.mean_ci95`). "
        "paired Δ = 같은 seed의 (정책 − 기준), 음수 = 학습 정책이 작다; 상대 % = Δ̄ / 기준 평균 × 100(점추정).",
        "- **판정 없음** — 표만 싣는다.",
        "",
    ]
    for sc in scenarios:
        results = results_by.get(sc.key, [])
        if not results:
            continue
        plan = ", ".join(f"{at / 1e6:g} s → {name}" for at, name in sc.p2_plan)
        lines += [
            f"## {sc.key} — `{sc.spec.name}` (구간 활성 STA {'→'.join(str(n) for n in sc.phase_stas)}, P2: {plan})",
            "",
            "### (a) 최악 VO STA p95 (ms) — mean ± CI95",
            "",
            *p95_table(sc, results),
            "",
            "### (b) 격차 — 학습 정책 − 기준 (ms) [CI95] (상대 %)",
            "",
            *gap_table(sc, results, names),
            "",
            "### (c) 학습 정책의 행동 분포 — 구간별 선택 비율 (%) (· = 0)",
            "",
            *action_table(sc, results, names, menu),
            "",
        ]
    lines += [
        "## (d) 결정 수·적용·거부·결정 지연",
        "",
        "결정 지연 = 하네스가 잰 `select` 벽시계(ms, `decision_ms_mean`·`decision_ms_max`) — 실행마다 다르다.",
        "",
        *latency_table(results_by),
        "",
        "## 부록 — 에피소드별 최악 VO STA p95 (ms) [구간 VO 표본 수]",
    ]
    for sc in scenarios:
        results = results_by.get(sc.key, [])
        if results:
            lines += ["", f"### {sc.key}", "", *episode_table(sc, results)]
    lines.append("")
    return "\n".join(lines)


# ======================================================================
# 예상 시간·dry-run
# ======================================================================
def episode_cost_s(scenario: EvalScenario, phase_s: float, episode_s: float) -> float:
    if len(scenario.phase_stas) == 1:
        return (_COST_A_S + _COST_B_S * scenario.phase_stas[0]) * episode_s
    return sum((_COST_A_S + _COST_B_S * n) * phase_s for n in scenario.phase_stas)


def estimate_wall_s(scenarios, n_policies, n_seeds, workers, phase_s, episode_s) -> float:
    total = 0.0
    for sc in scenarios:
        episodes = n_policies * n_seeds
        waves = math.ceil(episodes / max(1, min(workers, episodes)))
        total += waves * episode_cost_s(sc, phase_s, episode_s)
    return total


def dry_run_text(scenarios, learned_desc: Sequence[str], seeds, workers, phase_s, episode_s, out: Path) -> str:
    n_pol = len(BASELINES) + len(learned_desc)
    lines = [
        f"dry-run — 시나리오 {len(scenarios)} × 정책 {n_pol} ({', '.join(list(BASELINES) + list(learned_desc))}) × "
        f"seed {list(seeds)} = {len(scenarios) * n_pol * len(seeds)} 에피소드, workers {workers}",
    ]
    for sc in scenarios:
        phases = " · ".join(
            f"{p.label} [{p.start_us / 1e6:g}, {p.end_us / 1e6:g}) s" for p in sc.spec.phases
        )
        plan = ", ".join(f"{at / 1e6:g} s → {name}" for at, name in sc.p2_plan)
        lines.append(f"  {sc.key:<7s} {sc.spec.name}: {phases} | P2 {plan}")
    est = estimate_wall_s(scenarios, n_pol, len(seeds), workers, phase_s, episode_s)
    lines.append(f"  예상 벽시계 ≈ {est / 60:.0f}분 (시나리오마다 run_matrix 한 번, 12개 동시 실행 기준 모형)")
    lines.append(f"  결과 디렉터리: {out} (dry-run은 아무것도 쓰지 않는다)")
    return "\n".join(lines)


# ======================================================================
# 실행
# ======================================================================
def run_evaluation(
    checkpoints: Sequence[str],
    seeds: Sequence[int] = SEEDS,
    *,
    groups: Sequence[str] = SCENARIO_GROUPS,
    names: Sequence[str] | None = None,
    phase_us: int = int(PHASE_S * 1e6),
    episode_us: int = int(EPISODE_S * 1e6),
    window_us: int = int(WINDOW_MS * 1e3),
    workers: int = WORKERS,
    out_dir: str | Path = DEFAULT_OUT,
    overwrite: bool = False,
    log: Callable[[str], None] = print,
    feature_sets: Sequence[str] | None = None,
    obs_window_us: int | None = None,
    reward: str = "v1",
    obs_v3: bool = False,
    worst_p95_queue_age: bool = False,
) -> tuple[list[EvalScenario], dict[str, list[EpisodeResult]], str]:
    """시나리오마다 `run_matrix` → `summary.md`. (시나리오, {키: 결과}, 요약 본문).

    `feature_sets`는 `load_learned`의 특징 집합 확인(None = 확인 안 함). `obs_window_us`·`reward`·`obs_v3`·
    `worst_p95_queue_age`는 env 선택지(`eval_env_options` — 모듈 독스트링 "RL 재학습 선택지", 기본은 지금까지의 env).
    """
    learned = load_learned(checkpoints, names, feature_sets)
    menu = learned[0].menu
    for lp in learned[1:]:
        if lp.menu != menu:
            raise ValueError(f"체크포인트 메뉴가 서로 다르다: {lp.path}")
    baseline_menu(menu)
    env_options = eval_env_options(learned, obs_window_us=obs_window_us, reward=reward, obs_v3=obs_v3,
                                   worst_p95_queue_age=worst_p95_queue_age)
    scenarios = build_scenarios(groups, phase_us=phase_us, episode_us=episode_us, window_us=window_us,
                                env_options=env_options)
    out_dir = Path(out_dir)
    if (out_dir / SUMMARY_MD).exists() and not overwrite:
        raise FileExistsError(f"{out_dir / SUMMARY_MD} 이 있다")
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    results_by: dict[str, list[EpisodeResult]] = {}
    log(
        f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 시작 — 시나리오 {[s.key for s in scenarios]} × 정책 "
        f"{list(BASELINES) + [lp.name for lp in learned]} × seed {list(seeds)}, workers {workers}"
    )
    for sc in scenarios:
        policies = build_policies(sc, learned, menu)
        t0 = time.time()
        results_by[sc.key] = run_matrix(
            [sc.spec], policies, list(seeds), workers=workers, out_dir=out_dir / sc.spec.name, overwrite=overwrite,
            on_result=lambda done, n, ep, key=sc.key: log(
                f"  [{key} {done:3d}/{n}] {(time.time() - started) / 60:6.1f}분  {ep.policy:<9s} seed {ep.seed}  "
                f"({ep.wall_s:.0f} s)"
            ),
        )
        log(f"  {sc.key} 끝 — {(time.time() - t0) / 60:.1f}분")
    elapsed = time.time() - started
    text = render_summary(scenarios, results_by, learned, menu, elapsed_s=elapsed, workers=workers)
    (out_dir / SUMMARY_MD).write_text(text, encoding="utf-8")
    log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 끝 — 벽시계 {elapsed / 60:.1f}분. 결과: {out_dir}")
    return scenarios, results_by, text


def _int_list(text: str) -> list[int]:
    try:
        values = [int(v) for v in text.split(",") if v.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 정수여야 한다: {text!r}") from None
    if not values or len(set(values)) != len(values):
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 중복 없는 정수여야 한다: {text!r}")
    return values


def _str_list(text: str) -> list[str]:
    values = [v.strip() for v in text.split(",") if v.strip()]
    if not values:
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 목록이어야 한다: {text!r}")
    return values


def main(argv: list[str] | None = None, *, log: Callable[[str], None] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--checkpoint", action="append", required=True,
                        help="학습 체크포인트 (.json = P3′, .npz = P8). 여러 번 줄 수 있다")
    parser.add_argument("--names", type=_str_list, default=None, help="정책 이름들 (기본 P3-menuQ·P8-DQN)")
    parser.add_argument("--features", type=_str_list, default=["v1"],
                        help="체크포인트의 관측 특징 집합 확인 — v1(기본)·v2, 하나면 전부에, 쉼표 목록이면 순서대로. "
                             "기록과 다르면 거부 (DESIGN-agent-policy §7.11)")
    parser.add_argument("--seeds", type=_int_list, default=list(SEEDS), help="예: 1,2,3,4,5")
    parser.add_argument("--scenarios", type=_str_list, default=list(SCENARIO_GROUPS), help="s2,s4 (기본 둘 다)")
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument("--out", default=None, help=f"결과 디렉터리 (기본 {DEFAULT_OUT})")
    parser.add_argument("--phase-s", type=float, default=PHASE_S, help="S2·S4-rev 구간 길이 s (기본 6)")
    parser.add_argument("--episode-s", type=float, default=EPISODE_S, help="S4 정적 에피소드 길이 s (기본 18)")
    parser.add_argument("--window-ms", type=float, default=WINDOW_MS, help="결정 간격 ms (기본 1000)")
    parser.add_argument("--obs-window-ms", type=float, default=None,
                        help="관측·보상 미끄럼 창 ms (기본 = --window-ms; 결정 38: --window-ms 500 --obs-window-ms 1000)")
    parser.add_argument("--reward", choices=tuple(REWARD_VERSIONS), default="v1",
                        help="결정 로그에 기록할 보상 — v1(기본, 식 15)·v2(결정 36)·v3(결정 75·77, + BE 굶주림 지시자). "
                             "평가 정책은 학습하지 않는다")
    parser.add_argument("--obs-v3", action="store_true",
                        help="env 관측 v3(최악 VO STA p95·DS-CTS 수신 이벤트)을 켠다 — v3 체크포인트가 있으면 자동")
    parser.add_argument("--worst-p95-queue-age", action="store_true",
                        help="결정 67: 관측 v3·보상의 최악 VO STA p95에서 표본 0인 활성 VO STA를 큐 대기 시간으로 대체 "
                             "(기본 끔; 관측 v3 또는 --reward v2와 함께 — 학습 때 켰으면 여기서도)")
    parser.add_argument("--dry-run", action="store_true", help="구성·예상 시간만 (아무것도 쓰지 않는다)")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers는 1 이상")
    if min(args.phase_s, args.episode_s, args.window_ms) <= 0:
        parser.error("--phase-s·--episode-s·--window-ms는 양수")
    phase_us, episode_us = int(round(args.phase_s * 1e6)), int(round(args.episode_s * 1e6))
    window_us = int(round(args.window_ms * 1e3))
    obs_window_us = None if args.obs_window_ms is None else int(round(args.obs_window_ms * 1e3))
    out_dir = Path(args.out) if args.out else DEFAULT_OUT
    try:
        learned = load_learned(args.checkpoint, args.names, args.features)
        env_options = eval_env_options(learned, obs_window_us=obs_window_us, reward=args.reward, obs_v3=args.obs_v3,
                                       worst_p95_queue_age=args.worst_p95_queue_age)
        scenarios = build_scenarios(args.scenarios, phase_us=phase_us, episode_us=episode_us, window_us=window_us,
                                    env_options=env_options)
        for lp in learned:
            baseline_menu(lp.menu)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    if args.dry_run:
        print(dry_run_text(scenarios, [f"{lp.name}({lp.algo}, 특징 {lp.feature_set})" for lp in learned], args.seeds,
                           args.workers, args.phase_s, args.episode_s, out_dir))
        return 0
    try:
        _, _, text = run_evaluation(
            args.checkpoint, args.seeds, groups=args.scenarios, names=args.names, phase_us=phase_us,
            episode_us=episode_us, window_us=window_us, workers=args.workers, out_dir=out_dir,
            overwrite=args.overwrite, log=log or (lambda m: print(m, file=sys.stderr, flush=True)),
            feature_sets=args.features, obs_window_us=obs_window_us, reward=args.reward, obs_v3=args.obs_v3,
            worst_p95_queue_age=args.worst_p95_queue_age,
        )
    except FileExistsError as exc:
        parser.error(f"{exc} — --overwrite")
    print(text)
    print("판정은 여기서 하지 않는다 — 표만 싣는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
