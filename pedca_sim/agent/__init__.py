"""후속 연구용 에이전트 인터페이스.

핵심 아이디어는 하나다: **채널 상태를 보고 행동을 고른다.**

    obs = env.reset()
    while not done:
        action = policy.select(obs)          # <- 여기만 바꾸면 된다
        obs, reward, done, info = env.step(action)

`policy`가 DQN이든, 규칙 기반이든, LLM이든,
`select(Observation) -> Action` 하나만 만족하면 그대로 꽂힌다.

AGILE 논문 6장(AGILE-Q)의 정의를 그대로 따른다.
  상태 s_t = (평균 지연, τ-percentile 지연, 충돌률)   ... 식 (12)
  행동 A   = {a_EDCA, a_Hi, a_Low}                   ... 식 (13)
  보상 r_t = -(w1·L̄ + w2·q^(τ) + w3·c)               ... 식 (15)

행동 공간 확장(AS-1)으로 `ParamAction`이 더 있다. 세 모드 대신 EDCA/P-EDCA
파라미터를 직접 지정하고, 전 BSS에도 BSS별로도 적용할 수 있다. `Action` enum
경로는 AGILE-Q 재현용으로 그대로 남아 있다.

AS-2는 **적용 주체**를 축으로 얹는다: 중앙(AP가 BSS에 고지) / 개별 STA /
하이브리드(AP가 범위를 고지하고 STA가 그 안에서 자율). 각각
`apply_params(bss_id=...)` / `apply_params(sta_id=...)` / `ActionBounds`이고,
STA별 상태는 `StaObservation`으로 본다.

작업 5(결정 11·14)는 **행동 메뉴** 위의 RL을 얹는다: `ActionMenu`(이름 붙은 `ParamAction` K개,
결정 14의 `MENU_K8`), P3′ `MenuQPolicy`(TabularQ — 행동 = 메뉴 인덱스), P8 `MenuDQNPolicy`(numpy
MLP DQN — numpy가 필요해 **처음 쓰일 때 지연 import**된다). 설계는 docs/DESIGN-agent-policy.md §7.

RL 재학습 작업 묶음 1(DESIGN-agent-policy §7.13)이 더한 것 — 전부 선택이고 기본 경로는 그대로다: 메뉴 v2 `MENU_V2`(K = 7,
결정 45·46·56)와 메뉴 v2 × EDCA BE AIFSN `MENU_V2_BE`(K = 14, 결정 60), env 선택지 `EnvOptions`(결정 38의 미끄럼 관측 창,
관측 v3 — 최악 VO STA p95·DS-CTS 수신 이벤트, 결정 34·35·54; 결측 = 큐 대기 시간, 결정 67), 보상 v2 `RewardWeightsV2`(결정 36),
보상 v3 `RewardWeightsV3`(결정 75·77 — v2 + 창 전체 BE 굶주림 지시자), 특징 v3 `ObsFeaturesV3`.

표준 타이밍 재선별(결정 129·135 ①, 2026-11-23)이 더한 것: 메뉴 v3 `MENU_V3`(K = 6, M1 = M8 + CWds 2, M2·M5 빈자리)와 그 BE 판
`MENU_V3_BE`(K = 12)·끔 판 `MENU_V3_BE_OFF`(K = 13). 메뉴 v2 상수는 13 µs 결과 재현용으로 그대로 남는다.
"""

from .env import STANDARD_SAFE_ACTIONS, EnvOptions, PedcaEnv
from .menu import (
    MENU_K8,
    MENU_V2,
    MENU_V2_BE,
    MENU_V2_BE_OFF,
    MENU_V3,
    MENU_V3_BE,
    MENU_V3_BE_OFF,
    ActionMenu,
    MenuItem,
    combo_label,
    parse_combo_label,
    pin_dsr_min,
)
from .menu_rl import (
    FEATURE_SETS,
    EpsilonSchedule,
    MenuQPolicy,
    ObsFeatures,
    ObsFeaturesV2,
    ObsFeaturesV3,
    Transition,
    load_menu_policy,
    policy_from_snapshot,
)
from .policies import (
    Policy,
    RandomPolicy,
    StaticPolicy,
    TabularQPolicy,
    ThresholdPolicy,
    run_episode,
)
from .types import (
    ACTIONS,
    EDCA_PARAM_KEYS,
    PEDCA_ACTION_KEYS,
    PEDCA_EXTENSION_KEYS,
    PEDCA_PARAM_KEYS,
    STANDARD_BOUNDS,
    Action,
    ActionBounds,
    Observation,
    ParamAction,
    RewardWeights,
    RewardWeightsV2,
    RewardWeightsV3,
    StaObservation,
    StepResult,
)

__all__ = [
    "ACTIONS",
    "MENU_K8",
    "MENU_V2",
    "MENU_V2_BE",
    "MENU_V2_BE_OFF",
    "MENU_V3",
    "MENU_V3_BE",
    "MENU_V3_BE_OFF",
    "EDCA_PARAM_KEYS",
    "FEATURE_SETS",
    "PEDCA_ACTION_KEYS",
    "PEDCA_EXTENSION_KEYS",
    "PEDCA_PARAM_KEYS",
    "STANDARD_BOUNDS",
    "STANDARD_SAFE_ACTIONS",
    "Action",
    "ActionBounds",
    "ActionMenu",
    "EnvOptions",
    "EpsilonSchedule",
    "MenuDQNPolicy",
    "MenuItem",
    "MenuQPolicy",
    "ObsFeatures",
    "ObsFeaturesV2",
    "ObsFeaturesV3",
    "Observation",
    "ParamAction",
    "PedcaEnv",
    "Policy",
    "RandomPolicy",
    "RewardWeights",
    "RewardWeightsV2",
    "RewardWeightsV3",
    "StaObservation",
    "StaticPolicy",
    "StepResult",
    "TabularQPolicy",
    "ThresholdPolicy",
    "Transition",
    "combo_label",
    "load_menu_policy",
    "parse_combo_label",
    "pin_dsr_min",
    "policy_from_snapshot",
    "run_episode",
]


def __getattr__(name: str):
    """`MenuDQNPolicy`만 지연 import — numpy는 패키지의 선언된 의존성이 아니다(`menu_dqn` 독스트링)."""
    if name == "MenuDQNPolicy":
        from .menu_dqn import MenuDQNPolicy

        return MenuDQNPolicy
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
