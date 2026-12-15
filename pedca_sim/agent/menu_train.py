"""메뉴 RL의 라운드식 수집 — 계획·시나리오·워커 (작업 5, `experiments/train_menu_rl.py`가 쓴다).

이 모듈은 평가 하네스(`pedca_sim.harness`)를 import한다. 하네스가 `pedca_sim.agent`를 import하므로
**`pedca_sim.agent.__init__`은 이 모듈을 불러오지 않는다**(순환 방지) — 쓰는 쪽이 직접
`from pedca_sim.agent.menu_train import ...` 한다. 워커 함수 `collect_episode`가 패키지 안(모듈 최상위)에
있는 것은 프로세스 풀(spawn)이 함수를 **모듈 이름으로** pickle하기 때문이다 — `experiments/`는 패키지가
아니라서 거기 둔 함수는 자식 프로세스가 찾지 못한다.

## 라운드 계획 (`round_plan`)

라운드 r의 에피소드 N개 = S2 round(N·frac)개(frac > 0이면 최소 1, 앞 워커 번호) + S1(STA 수는 후보에서 균등
무작위). 시뮬레이션 seed = `SIM_SEED_BASE` + 1,000·r + 워커(평가 seed 1–5와 겹치지 않음), 탐색 seed =
`derive_seed(seed, "menu-rl-explore", r, 워커)`. (seed, r)만의 함수다 — 프로세스 수·완료 순서·이전 라운드와
무관하다.

## S3 학습 에피소드의 계획 (`round_plan_s3`, 결정 79 — `experiments/train_menu_rl.py --scenario s3train`)

라운드 r의 에피소드마다 S3 조성의 **서로 다른 순서쌍**(A, B)을 균등 무작위로 고른다(`derive_seed(seed, "menu-rl-s3train-plan", r)`의
발생기, 워커 번호 순). 시나리오(8 s = warm-up 1 s + A 3.5 s + B 3.5 s, 16000 B 펼쳐 넣기)는 `experiments/menu_rl_s3train.py`가 만든다 —
펼쳐 넣기 빌더가 experiments/에 있어 `pedca_sim`은 그것을 import하지 않는다. 시뮬레이션 seed = `S3T_SIM_SEED_BASE`(1,000,000) +
1,000·r + 워커 — 선택 seed 1–3·독립 seed 4–8·S3/평가/검증 seed 9–28·작업 5 학습 seed(`SIM_SEED_BASE` 100,000 + 1,000·r + 워커, 라운드
899까지 1,000,000 미만)와 겹치지 않는다. 탐색 seed는 S1·S2와 같은 `derive_seed(seed, "menu-rl-explore", r, 워커)`.

## 워커 (`collect_episode`)

스냅샷 정책(`policy_from_snapshot` — ε-greedy, **학습하지 않음**: `PolicySpec(learn=False)`)으로 하네스
`run_episode`를 하나 돌리고, 결정 로그를 전이로 바꿔(`transitions_from_records`) 돌려준다. 행동은 strict
표준 검증을 받는다(`enforce_standard_actions=True` — 메뉴 항목은 전부 합법이라 거부 0이어야 한다).
전이의 특징 집합(v1/v2/v3 — `menu_rl` 독스트링)은 스냅샷에 기록된 것을 따른다
(`snapshot_feature_set`) — 정책이 보는 특징과 전이에 싣는 특징이 언제나 같다.

워커는 결정마다 **고른 메뉴 항목이 그 창에 실제로 걸렸는지** 결정 로그의 `info`로 확인한다
(`ActionMenu.applied_problems` — P-EDCA 여섯 필드, BE 메뉴(결정 60)면 STA·AP의 EDCA BE AIFSN, 끔이 있는 메뉴(결정 83, K = 15)면
env ⑦이 info에 남긴 멤버십 — 끔 = 멤버 0, 그 밖 = 원래 멤버). 어긋나면 ValueError — 적용 경로의 결함이 학습 자료에 조용히 섞이지 않게.

## env 선택지 (결정 38·36·34·35·54 — `EnvOptions`)

`scenario_for(..., env_options=EnvOptions(...))`로 시나리오에 싣는다(기본 None = 지금까지의 env). 관측 창이 결정
간격보다 길면(결정 38: 500 ms 결정 + 1 s 미끄럼 창) 첫 결정이 관측 창 끝에 오므로 KPI warm-up 창 수는
`warmup_windows_for(window_us, env_options)` = 관측 창 / 결정 간격(= 1 s warm-up)이다.
"""

from __future__ import annotations

import functools
import random
from dataclasses import dataclass
from typing import Sequence

from dataclasses import replace

from ..harness import PolicySpec, ScenarioSpec, run_episode, s1_intel, s2_intel
from ..rng import derive_seed
from .env import EnvOptions
from .menu import ActionMenu
from .menu_rl import policy_from_snapshot, snapshot_feature_set, transitions_from_records

__all__ = [
    "S2_STAS",
    "S3T_SIM_SEED_BASE",
    "SEED_STRIDE",
    "SIM_SEED_BASE",
    "VO_MSDU_BYTES",
    "WARMUP_WINDOWS",
    "EpisodeTask",
    "collect_episode",
    "queue_age_imputation",
    "rationale_mode",
    "round_plan",
    "round_plan_s3",
    "scenario_for",
    "warmup_windows_for",
]

#: S2 구간별 활성 STA 수 (결정 2) — 8 → 16 → 8.
S2_STAS: tuple[int, ...] = (8, 16, 8)
#: KPI warm-up 창 수 (결정 12(a)). 학습에는 영향이 없다 — 전이는 결정 17회 전부를 쓴다.
WARMUP_WINDOWS = 1
VO_MSDU_BYTES = 160
#: 학습 에피소드의 시뮬레이션 seed = 이 값 + `SEED_STRIDE`·라운드 + 워커.
SIM_SEED_BASE = 100_000
#: 라운드마다 비워 둔 seed 칸 수 (= 라운드당 에피소드 상한). 워커 번호가 이 값 이상이면 다음 라운드의 seed와
#: 겹치므로(라운드 r 워커 1,000 = 라운드 r+1 워커 0 — 같은 트래픽) `round_plan`이 거부한다.
SEED_STRIDE = 1_000
#: S3 학습 에피소드(결정 79)의 시뮬레이션 seed = 이 값 + `SEED_STRIDE`·라운드 + 워커 (모듈 독스트링 "S3 학습 에피소드의 계획").
S3T_SIM_SEED_BASE = 1_000_000


@dataclass(frozen=True)
class EpisodeTask:
    """학습 에피소드 하나 — 라운드·워커 번호, 시나리오 종류, seed 둘."""

    round: int
    worker: int
    kind: str  # "S1" | "S2" | "S3T"
    num_sta: int | None  # S1의 STA 수 (S2·S3T는 None)
    sim_seed: int
    explore_seed: int
    #: S3T(결정 79)의 조성 순서쌍 (A, B). S1·S2는 None.
    compositions: tuple[str, str] | None = None

    @property
    def scenario_key(self) -> str:
        if self.kind == "S3T":
            return f"S3T-{self.compositions[0]}>{self.compositions[1]}"
        return f"S1-{self.num_sta}" if self.kind == "S1" else "S2"


def round_plan(
    seed: int,
    round_number: int,
    episodes: int,
    stas: Sequence[int] = (4, 8, 12, 16),
    s2_fraction: float = 0.25,
) -> list[EpisodeTask]:
    """라운드 r의 에피소드 목록 (모듈 독스트링).

    라운드 번호는 1 이상, 에피소드 수는 `SEED_STRIDE` 이하여야 한다 — 그래야 시뮬레이션 seed가 (라운드, 워커)마다
    서로 다르고 언제나 `SIM_SEED_BASE` + `SEED_STRIDE` 이상이다(평가 seed 1–5와 겹치지 않는다). 라운드 0·음수는
    seed가 그 아래로 내려가(라운드 −100이면 0–7) 평가 seed와 겹칠 수 있다.
    """
    if not isinstance(round_number, int) or isinstance(round_number, bool) or round_number < 1:
        raise ValueError(f"라운드 번호 {round_number!r} 는 1 이상의 int (seed가 평가 seed와 겹치지 않게)")
    if not isinstance(episodes, int) or isinstance(episodes, bool) or episodes < 1:
        raise ValueError(f"라운드당 에피소드 {episodes!r} 는 1 이상의 int")
    if episodes > SEED_STRIDE:
        raise ValueError(
            f"라운드당 에피소드 {episodes} > {SEED_STRIDE} — 시뮬레이션 seed가 다음 라운드와 겹친다"
        )
    if not 0.0 <= s2_fraction <= 1.0:
        raise ValueError(f"s2_fraction={s2_fraction} 는 [0, 1]")
    n_s2 = round(episodes * s2_fraction)
    if s2_fraction > 0:
        n_s2 = max(1, n_s2)
    n_s2 = min(n_s2, episodes)
    if n_s2 < episodes and not stas:
        raise ValueError("S1 STA 수 후보가 비어 있다")
    rng = random.Random(derive_seed(seed, "menu-rl-plan", round_number))
    tasks = []
    for worker in range(episodes):
        if worker < n_s2:
            kind, num = "S2", None
        else:
            kind, num = "S1", rng.choice(list(stas))
        tasks.append(
            EpisodeTask(
                round=round_number,
                worker=worker,
                kind=kind,
                num_sta=num,
                sim_seed=SIM_SEED_BASE + SEED_STRIDE * round_number + worker,
                explore_seed=derive_seed(seed, "menu-rl-explore", round_number, worker),
            )
        )
    return tasks


def round_plan_s3(
    seed: int, round_number: int, episodes: int, pairs: Sequence[tuple[str, str]]
) -> list[EpisodeTask]:
    """라운드 r의 S3 학습 에피소드 목록 (모듈 독스트링 "S3 학습 에피소드의 계획"). `pairs`는 고를 순서쌍(결정 79: 6개)."""
    if not isinstance(round_number, int) or isinstance(round_number, bool) or round_number < 1:
        raise ValueError(f"라운드 번호 {round_number!r} 는 1 이상의 int (seed가 평가 seed와 겹치지 않게)")
    if not isinstance(episodes, int) or isinstance(episodes, bool) or not 1 <= episodes <= SEED_STRIDE:
        raise ValueError(f"라운드당 에피소드 {episodes!r} 는 1..{SEED_STRIDE}의 int")
    pairs = [tuple(p) for p in pairs]
    if not pairs or any(len(p) != 2 or p[0] == p[1] for p in pairs):
        raise ValueError(f"조성 순서쌍 {pairs!r} — 서로 다른 둘의 쌍이 하나 이상(결정 79)")
    rng = random.Random(derive_seed(seed, "menu-rl-s3train-plan", round_number))
    return [
        EpisodeTask(
            round=round_number, worker=worker, kind="S3T", num_sta=None,
            sim_seed=S3T_SIM_SEED_BASE + SEED_STRIDE * round_number + worker,
            explore_seed=derive_seed(seed, "menu-rl-explore", round_number, worker),
            compositions=rng.choice(pairs),
        )
        for worker in range(episodes)
    ]


def warmup_windows_for(window_us: int, env_options: EnvOptions | None = None) -> int:
    """KPI warm-up 창 수 — 기본 `WARMUP_WINDOWS`(1), 관측 창이 결정 간격보다 길면 관측 창 / 결정 간격(모듈 독스트링).

    결정 38(500 ms 결정 + 1 s 미끄럼 창)이면 2 = 1 s — 첫 결정(1 s) 전의 창 [0, 1 s)이 기본값으로 돈다.
    """
    obs_us = env_options.obs_window_us if env_options is not None else None
    if obs_us is None:
        return WARMUP_WINDOWS
    if obs_us % window_us:
        raise ValueError(f"관측 창 {obs_us} us는 결정 간격 {window_us} us의 배수여야 한다")
    return max(WARMUP_WINDOWS, obs_us // window_us)


def scenario_for(
    task: EpisodeTask, *, episode_us: int, phase_us: int, window_us: int, env_options: EnvOptions | None = None
) -> ScenarioSpec:
    """과제 → 하네스 시나리오. S1 = `s1_intel(N, episode_us)`, S2 = `s2_intel(8 → 16 → 8 × phase_us)`.

    `env_options`(기본 None)를 주면 시나리오에 싣는다(모듈 독스트링 "env 선택지"). None이면 지금까지와 같은 스펙이다.
    """
    warmup = warmup_windows_for(window_us, env_options)
    if task.kind == "S1":
        spec = s1_intel(
            task.num_sta, VO_MSDU_BYTES, episode_us=episode_us, window_us=window_us,
            warmup_windows=warmup,
        )
    else:
        spec = s2_intel(
            tuple((n, phase_us) for n in S2_STAS), VO_MSDU_BYTES, window_us=window_us,
            warmup_windows=warmup,
        )
    if env_options is None:
        return spec
    return replace(spec, env_options=env_options)


def rationale_mode(rationale: str | None) -> str:
    """`last_rationale` "M3 greedy" → "greedy" (없으면 "")."""
    if not rationale:
        return ""
    parts = rationale.split()
    return parts[1] if len(parts) > 1 else ""


def queue_age_imputation(obs) -> list:
    """관측 하나의 결정 67 대체 요약 `[큐 대기 시간으로 대체한 STA 수, 폴백 STA 수, 대체 값의 최댓값 us 또는 None]`.

    결정 67(`worst_p95_queue_age`)이 켜진 env의 관측 진단 키 `worst_vo_p95_imputed`·`worst_vo_p95_fallback`({STA: 값})을 센다 — 꺼져
    있으면 키가 없어 `[0, 0, None]`. 보고 전용이다(학습 값은 이미 대체된 최악 STA p95). 작업 묶음 1 적대적 검증 2의 남긴 점 ②("첫 RL
    시범에서 대체가 쓰인 창의 빈도와 크기를 보고할 것", DESIGN-agent-policy §7.13)를 학습 결과 파일로 남기려고 둔다.
    """
    obs = obs or {}
    imputed = obs.get("worst_vo_p95_imputed") or {}
    fallback = obs.get("worst_vo_p95_fallback") or {}
    values = [float(v) for v in imputed.values()]
    return [len(imputed), len(fallback), max(values) if values else None]


def collect_episode(job: tuple, *, pure: bool | None = None, greedy: bool = False) -> dict:
    """워커 — `(EpisodeTask, ScenarioSpec, 스냅샷, ε)` → 전이·요약 dict (모듈 독스트링).

    결과의 `action_windows`는 결정마다 행동이 걸린 창 `[start_us, end_us)`(조성별 집계용), `be_starvation`은 전이마다 보상 창의 b,
    `queue_age_imputed`는 전이마다 보상 창의 결정 67 대체 요약(`queue_age_imputation`)이다.
    `pure`는 `policy_from_snapshot`에 그대로 — True면 DQN도 순수 Python 순전파(PyPy 워커, 결정 43 ④ — `menu_worker`).
    `greedy=True`면 평가 모드(검증 에피소드 — 난수 없음, ε 무시; 결정 80의 검증 곡선).
    """
    task, scenario, snapshot, epsilon = job
    make = functools.partial(
        policy_from_snapshot, snapshot, seed=task.explore_seed, epsilon=epsilon, greedy=greedy, pure=pure
    )
    spec = PolicySpec(f"train-{snapshot['algo']}", make, enforce_standard_actions=True, learn=False)
    ep = run_episode(scenario, spec, task.sim_seed)
    menu = ActionMenu.from_dict(snapshot["menu"])
    # 고른 항목이 그 창에 실제로 걸렸는가 (모듈 독스트링) — 거부된 창은 거부 수로 따로 센다.
    for record in ep.decisions:
        if record.get("decided") and record.get("applied"):
            problems = menu.applied_problems(menu.index_of(record["action"]), record["info"])
            if problems:
                raise ValueError(
                    f"{scenario.name} seed {task.sim_seed} 창 {record['window']}: 고른 메뉴 항목이 걸리지 않았다 — "
                    + "; ".join(problems)
                )
    decided = [r for r in ep.decisions if r.get("decided")]
    return {
        "task": task,
        "scenario": scenario.name,
        "transitions": transitions_from_records(
            ep.decisions, ep.final_obs, menu, feature_set=snapshot_feature_set(snapshot)
        ),
        "modes": [rationale_mode(r.get("rationale")) for r in ep.decisions if r.get("decided")],
        "action_windows": [[r["start_us"], r["end_us"]] for r in ep.decisions if r.get("decided")],
        # 전이마다 보상 창(= s′)의 b(결정 77, 보상 v3일 때만 — 아니면 None)
        "be_starvation": [r["obs"].get("be_starvation_indicator") for r in decided[1:]]
        + [ep.final_obs.get("be_starvation_indicator")],
        # 전이마다 보상 창(= s′)의 결정 67 대체 요약 — 보고 전용(학습 값에 들어가지 않는다, `queue_age_imputation`)
        "queue_age_imputed": [queue_age_imputation(r["obs"]) for r in decided[1:]]
        + [queue_age_imputation(ep.final_obs)],
        "wall_s": ep.wall_s,
        "decisions": ep.kpi["decisions"],
        "rejections": ep.kpi["rejections"],
        "fingerprint": ep.fingerprint,
        "phase_worst_p95_us": {label: kpi["worst_vo_p95_us"] for label, kpi in ep.phase_kpi.items()},
    }
