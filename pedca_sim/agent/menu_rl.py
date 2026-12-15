"""메뉴 위의 RL — P3′ `MenuQPolicy`(TabularQ)와 두 정책(P3′·P8)의 공통부 (작업 5, DESIGN-agent-policy §7).

`TabularQPolicy`(AGILE-Q 재현, 3행동 enum)의 구조를 **행동 = 메뉴 인덱스**(`ActionMenu`, 결정 14의
K = 8)로 일반화한다. 정책 계약은 그대로 `select(obs) -> ParamAction`이라 하네스(`PolicySpec`)·env에
어댑터 없이 꽂힌다 — 하네스는 메뉴 항목(여섯 필드 전부 지정한 `ParamAction`)을 그대로 적용한다.

## 상태 — AGILE-Q 식 (12)

s = (L̄, q⁹⁵, c) = 직전 창의 VO 평균 지연·p95 지연·충돌률(`Observation`의 핵심 3개). 플래그
`use_active_sta`를 켜면 그 창에 활성 구간이 걸린 STA 수(`Observation.num_active_sta`)가 넷째 좌표로
붙는다 — 기본은 **끈다**(DESIGN-agent-policy §6.2의 쟁점: STA 수를 주면 S2 적응이 쉬워지지만 "환경
정보를 준 덕"이라는 반론이 선다).

TabularQ는 각 좌표를 경계값으로 4칸씩 나눈다(`bucket`: 값 ≥ 경계의 개수, NaN·inf는 맨 위 칸 —
`TabularQPolicy`와 같은 규칙). 경계는 `DEFAULT_EDGES` — **1 s 창의 1144r1 운용 범위**에 맞춘 고정 상수다.
`TabularQPolicy`의 균등 구간(평균 0–16 ms, p95 0–32 ms, 충돌 0–1을 4등분 = `AGILE_Q_EDGES`)을 1 s 창에
그대로 쓰면 관측이 거의 전부 한 칸에 몰린다(실측: 평균 2.3–3.7 ms → 전부 0칸, 충돌 0.055–0.10 → 전부
0칸, p95 5.0–9.7 ms → 0·1칸 둘) — 상태가 사실상 2개가 된다.

## 관측 특징 v2 — 결정 22 보강 6 (`feature_set="v2"`, 기본 "v1")

v1(기본)은 위의 네 특징(`ObsFeatures`)만 본다. 결정 22의 S3a(24 STA, 활성 VO 4 → 12 → 4, BE 고정)에서는
`num_pedca`(멤버 수)가 내내 12이고, 활성 STA 수로는 "VO가 늘었다"와 "BE가 늘었다"를 일반적으로 가를 수 없다 —
정책은 관측하지 못하는 것에 적응할 수 없다(DESIGN-agent-policy §6.8 보강 6). v2는 두 특징을 더한다
(`ObsFeaturesV2` — 앞 네 칸은 `ObsFeatures`와 같은 순서·의미):

- **활성 P-EDCA STA 수**(`Observation.num_active_pedca`) — 그 창에 활성 구간이 걸린 P-EDCA 멤버 수.
- **창의 DS-CTS 송신 수**(`Observation.ds_transmitted`) — 전 STA 합.

상태 좌표는 v1의 좌표(3개, `use_active_sta`면 4개) 뒤에 (활성 P-EDCA 칸, DS-CTS 칸)이 붙는다. 칸 경계는
`PEDCA_EDGES`·`DS_EDGES`(각 상수의 주석). AGILE-Q 상태 벡터(`Observation.to_vector`)·enum 정책은 그대로다.
특징 집합은 스냅샷·체크포인트에 기록되고(`feature_set`), 불러올 때 요청한 집합과 다르면 거부한다.
v1 체크포인트는 예전 형식 문자열(`menu-q/1`)을 그대로 써 옛 코드도 읽고, v2는 `menu-q/2`로 써서 옛 코드가
거부한다(옛 코드는 v2의 5·6차원 상태 키를 3차원 상태와 맞추지 못해 전부 미방문으로 볼 것이다).

## 관측 특징 v3 — 결정 34·35·54 (`feature_set="v3"`, DESIGN-agent-policy §7.13)

v3은 RL 재학습(결정 52)의 관측이다. 좌표 여섯(`ObsFeaturesV3`) — 평균 VO 지연, **최악 VO STA p95**(결정 54 — 합친 p95
대신), 충돌률, 활성 STA 수, 활성 P-EDCA STA 수, **DS-CTS 수신 이벤트 수**(결정 35 — 송신 수 대신). 활성 STA 수는 결정 34로
언제나 좌표다(`use_active_sta`는 v3에서 True로 고정 — False를 주면 거부). 관측 v3 필드는 env가 `obs_v3=True`일 때만
채우므로(`EnvOptions`), 그 필드가 없는 관측으로 v3 정책을 부르면 거부한다.

**칸 경계(TabularQ)와 표준화 상수(DQN)는 RL 재학습 작업 묶음 2에서 실제 분포로 잡았다**(`V3_EDGES`, `FEATURE_CENTER_V3`·
`FEATURE_SCALE_V3`, 결정 54 비고 — DESIGN-agent-policy §7.14). 규칙은 v1·v2와 같다(사분위·중앙값 ± 표준편차를 유효숫자 2자리로
반올림, 개수 좌표의 경계는 밀도 경계 5/9/13, DQN의 지연 두 좌표는 로그). **2026-11-24 표준 타이밍에서 같은 규칙으로 다시 뽑았다**
(결정 133 ①): 원천은 재실행 5-1(메뉴 v3 S3 상한, 항목 집합 `menu_v3_be`)의 선택 단계 16000 B 기록 180개(메뉴 v3 × BE AIFSN 12항목,
정적 3조성 + S3a·S3b, seed 1–3)의 1 s 미끄럼 창 6,300개다. 그 전(13 µs 시기)의 값 — 메뉴 v2 S3 상한 기록 210개·7,350창 — 은
`V3_EDGES_13US`·`FEATURE_*_V3_13US`·`V3_Q_INIT_13US`로 남는다(기록·재현용, 기본으로 읽는 경로 없음). 도출 스크립트
`experiments/menu_rl_constants.py derive --check`가 같은 값을 다시 낸다. 이 상수로 만드는 v3 정책은 거부하지 않는다.

작업 묶음 1의 **자리표시자** 값(`V3_PLACEHOLDER_EDGES`, `FEATURE_*_V3_PLACEHOLDER` — v1·v2 상수를 좌표 대응대로 빌린 배선 점검용)은 남겨
둔다: `allow_placeholder=True`(학습 스크립트 `--allow-placeholder-constants`)가 그것을 **고른다**. 자리표시자로 만든 정책은 스냅샷·체크포인트에
`placeholder_constants: true`가 남는다. 형식 문자열은 `menu-q/3`·`menu-dqn/3`(옛 코드가 거부). 체크포인트는 경계·상수를 싣고 그 값으로
되살아난다 — 코드의 상수가 바뀌어도 학습 때의 값으로 돈다(2026-11-24 표준 타이밍 재도출 전의 13 µs 체크포인트도 그 경계·상수로 돈다).

## 갱신 — AGILE-Q 식 (14)의 표 형태

    Q(s, a) ← Q(s, a) + α [r + γ · max_a' Q(s', a') − Q(s, a)]

`update(reward, obs)`(온라인 — 하네스 `learn=True`·`agent.policies.run_episode`)와 `learn_batch(전이들)`
(라운드식 학습 — `experiments/train_menu_rl.py`의 마스터)가 같은 식을 쓴다. 에피소드 끝(시간 한도)은
종료 상태가 아니라 잘림이라 마지막 전이도 부트스트랩한다(`TabularQPolicy`와 같다).

## Q 초기값 — `q_init` (TabularQPolicy와 다른 점 하나)

`TabularQPolicy`는 Q를 0으로 시작한다. 보상이 늘 음수(r ≈ −0.5 ~ −1.0, 1 s 창 실측)인 이 env에서 0 초기화는
**방문 횟수 편향**을 만든다: α = 0.1·γ = 0.9이면 Q는 방문할수록 할인 합 r/(1−γ) ≈ −7 쪽으로 다가가므로,
덜 시도된 행동이 단지 덜 갱신됐다는 이유로 더 좋아 보인다(행동마다 ≈ 12회 방문까지 순번 돌기가 된다 —
0.7·0.9ⁿ < 보상 차 0.2). 라운드 예산(10~30라운드 ≈ 1,400~4,100 전이)에서 이것이 학습 전부를 잡아먹으므로
기본값을 **−7.0**(= 운용 범위 보상의 중간 −0.7 / (1 − 0.9))으로 둔다: 시도한 행동은 보상이 −0.7보다 좋으면
미시도 행동보다 앞서고 나쁘면 뒤진다(중립 초기화). `q_init=0.0`이면 `TabularQPolicy`와 같은 초기화다. 보상 v3 ×
S3 16000 B(RL 재학습)의 값은 `V3_Q_INIT`(같은 규칙, 주석에 원천·근사의 이유 — 13 µs 시기 메뉴 v2-BE 원천 −37(`V3_Q_INIT_13US`),
2026-11-24 표준 타이밍 메뉴 v3 원천 재도출 −33)이다. 결정 81(2026-11-06)이 TabularQ의 S3 학습
값을 시범 1회에서 잰 **`V3_Q_INIT_TABQ`(−24)**로 바꿨고, 결정 86(같은 날)이 DQN 출력층 편향의 초기값도 같은 값으로 바꿨다 — 학습
스크립트의 S3 학습 시나리오가 TabularQ·DQN 공통 기본으로 쓴다(이름의 `_TABQ`는 결정 81 당시 그대로).

## 활성 P-EDCA 기준 — `active_pedca` (결정 83 ②, 기록만)

정책은 관측을 계산하지 않는다 — 활성 P-EDCA STA 수가 멤버 기준("member", 기본)인지 P-EDCA 지원 기준("capable", env
`active_pedca_capable`)인지는 env가 정한다. 정책은 그 기준을 **기록**만 한다(`active_pedca`): 지원 기준이면 체크포인트·스냅샷에
`"active_pedca": "capable"`이 남고(TabularQ 최상위, DQN `config`), 멤버 기준이면 키가 없다(작업 묶음 2까지의 모양 그대로).
`load_menu_policy(..., active_pedca=...)`와 학습 스크립트의 `--resume`이 다르면 거부한다 — 지원 기준으로 배운 Q표를 멤버 기준 관측으로
돌리면 끔 상태가 다른 칸으로 간다.

## 학습률 일정 — `alpha_schedule` (결정 87, 작업 묶음 4 — DESIGN-agent-policy §7.17)

식 (14)의 α를 (상태, 행동)마다 달리 쓸 수 있다. n = 그 (s, a)의 **이번 갱신을 포함한** 갱신 횟수(= 갱신 뒤의 `visits[s][a]`):

- `"const"`(기본): α_eff = `alpha` — 작업 5부터의 갱신 그대로(비트 동일).
- `"visit"`: α_eff = max(1/n, `alpha`). 첫 갱신(n = 1)은 α_eff = 1 — Q(s, a)가 그 TD 목표 자체가 된다. 1/n ≥ α인 동안은
  Q_n = Q_{n−1} + (목표_n − Q_{n−1}) / n, 곧 그 칸이 받은 TD 목표들의 **표본 평균**이고(γ = 0이면 보상의 표본 평균), 그 뒤는 `alpha` 고정
  (`"const"`와 같은 식). α 0.1이면 처음 10번이 표본 평균, 11번째부터 0.1이다. 새 숫자는 없다(1/n = 표본 평균, 하한 = 기존 α).

왜(결정 87): 시범 1(§7.15 관찰 3)의 굳기 원인 둘 중 **해 본 행동이 느리게 오름** — α 0.1로 6회 갱신하면 초기값에서 실제 값까지 거리의
1 − 0.9⁶ ≈ 47 %만 움직여, M1을 6회 시도한 상태에서 Q(M1)이 초기값 근처에 남았다. 다른 원인(안 해 본 행동이 낮게 시작)은 q_init −24(결정 81)가
맡는다. `"visit"`이면 첫 방문에서 그 칸의 q_init이 사라지므로 q_init은 미시도 행동의 학습 모드 순위와, 다음 상태의 미시도 행동이 부트스트랩
max_a' Q(s′, a′)에 들어갈 때만 작용한다.

구현: 1/n 구간은 `td / n`으로 나누고(1/n을 먼저 반올림해 곱하면 n = 3 같은 값에서 반올림이 한 번 더 든다), n = 1은 목표를 그대로 넣는다
(q_init의 반올림 잔여가 남지 않게). n은 `visits`와 같은 셈이라 체크포인트에서 이어진다. `--sweeps` > 1이면 같은 전이가 여러 번 세어진다(n =
갱신 수 — 표본 수가 아니다). 온라인 `update`와 라운드식 `learn_batch`가 같은 `td_update`를 쓴다. `"visit"`이면 체크포인트·스냅샷에
`"alpha_schedule": "visit"`이 남고, `"const"`면 키가 없다(지금까지의 모양 그대로 — 키가 없는 옛 체크포인트는 `"const"`로 읽힌다).

## 탐색과 평가 모드

- **학습 모드**(`greedy=False`): 확률 ε로 균등 무작위("explore"), 아니면 전 행동의 argmax — 동률은
  무작위("greedy-tie"; 첫 라운드는 Q가 전부 같아 전부 무작위다). `TabularQPolicy`와 같다.
- **평가 모드**(`greedy=True`): ε을 쓰지 않고 난수를 뽑지 않는다(결정적). **시도한 행동 중** argmax(동률은
  낮은 인덱스) — 미시도 행동의 Q는 초기값일 뿐 증거가 아니다. 한 번도 방문하지 않은 상태("unseen")는
  방문한 상태들의 평가 모드 선택을 방문 수로 가중한 최빈 행동(= 학습된 정책이 대개 고르는 것), 학습이
  전혀 없으면 메뉴의 기본 항목이다.

`last_rationale`(하네스 결정 로그의 `rationale`)은 `"{항목 이름} {모드}"`(예: `"M3 greedy"`,
`"M5 explore"`) — 학습 스크립트가 모드를 센다.

## ε 스케줄

온라인 `update`는 `TabularQPolicy`처럼 갱신마다 ε ← max(ε_min, ε·decay)다. 라운드식 학습은 워커가
갱신하지 않으므로(learn=False) 마스터가 라운드마다 `EpsilonSchedule`의 값을 스냅샷과 함께 내려 보낸다.

numpy를 쓰지 않는다(패키지 의존성 없음 원칙 — `metrics.percentile` 주석). DQN(P8)은 `menu_dqn.py`
(numpy, 지연 import).
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, NamedTuple, Sequence

from .menu import MENU_K8, ActionMenu
from .types import Observation, ParamAction

__all__ = [
    "AGILE_Q_EDGES",
    "FEATURE_CENTER_V3",
    "FEATURE_SCALE_V3",
    "INPUT_CLIP",
    "LATENCY_SATURATION_US",
    "LATENCY_TRANSFORMS",
    "V3_EDGES",
    "V3_EDGES_13US",
    "FEATURE_CENTER_V3_13US",
    "FEATURE_SCALE_V3_13US",
    "V3_LATENCY_TRANSFORM",
    "V3_PLACEHOLDER_EDGES",
    "V3_Q_INIT",
    "V3_Q_INIT_13US",
    "V3_Q_INIT_TABQ",
    "ACTIVE_PEDCA_MODES",
    "ALPHA_SCHEDULES",
    "check_active_pedca",
    "check_alpha_schedule",
    "feature_row",
    "ObsFeaturesV3",
    "DEFAULT_EDGES",
    "DEFAULT_FEATURE_SET",
    "DS_EDGES",
    "FEATURE_SETS",
    "PEDCA_EDGES",
    "STA_EDGES",
    "EpsilonSchedule",
    "MenuPolicyBase",
    "MenuQPolicy",
    "ObsFeatures",
    "ObsFeaturesV2",
    "Transition",
    "bucket",
    "check_feature_set",
    "features_from_log",
    "features_of",
    "load_menu_policy",
    "policy_from_snapshot",
    "snapshot_feature_set",
    "transitions_from_records",
]


# ======================================================================
# 관측 특징 — 식 (12) + 활성 STA 수 (v1), + 활성 P-EDCA STA 수·DS-CTS 수 (v2)
# ======================================================================
#: 특징 집합 이름 (모듈 독스트링 "관측 특징 v2"·"v3"). 기본은 v1 — 기존 정책·체크포인트와 비트 동일.
FEATURE_SETS: tuple[str, ...] = ("v1", "v2", "v3")
DEFAULT_FEATURE_SET = "v1"


def check_feature_set(value) -> str:
    """특징 집합 이름 검사 — "v1"·"v2"·"v3"만 받는다."""
    if not isinstance(value, str) or value not in FEATURE_SETS:
        raise ValueError(f"관측 특징 집합 {value!r} 는 {list(FEATURE_SETS)} 중 하나여야 한다")
    return value


class ObsFeatures(NamedTuple):
    """정책이 보는 관측 특징(v1). 전이에는 이 원값을 싣고, 상태(칸·벡터)는 정책이 만든다."""

    mean_latency_us: float
    tail_latency_us: float
    collision_rate: float
    num_active_sta: float


class ObsFeaturesV2(NamedTuple):
    """관측 특징 v2 — `ObsFeatures`의 네 칸(같은 순서·의미) + 활성 P-EDCA STA 수 + 창의 DS-CTS 송신 수.

    v1 코드가 이름으로 읽는 앞 네 칸은 그대로라, v1 경로에 넘겨도 같은 값을 읽는다. 길이가 6이라
    `ObsFeatures`와 섞어 쓰지 않는다(정책·재생 버퍼가 특징 집합으로 길이를 검사한다).
    """

    mean_latency_us: float
    tail_latency_us: float
    collision_rate: float
    num_active_sta: float
    num_active_pedca: float
    ds_transmitted: float


class ObsFeaturesV3(NamedTuple):
    """관측 특징 v3 (결정 34·35·54) — 모듈 독스트링 "관측 특징 v3". 둘째 칸이 **최악 VO STA p95**, 여섯째 칸이 **DS-CTS
    수신 이벤트 수**라 v1·v2와 이름이 다르다(같은 길이의 v2와 섞으면 이름으로 거부한다)."""

    mean_latency_us: float
    worst_vo_p95_us: float
    collision_rate: float
    num_active_sta: float
    num_active_pedca: float
    ds_cts_received_events: float


#: 특징 집합 → 특징 튜플 클래스 (길이·이름 검사용).
FEATURE_CLASSES: dict[str, type] = {"v1": ObsFeatures, "v2": ObsFeaturesV2, "v3": ObsFeaturesV3}


def _v3_missing(feature_set_fields) -> ValueError:
    return ValueError(
        f"관측 특징 집합 v3에 필요한 관측 필드({', '.join(feature_set_fields)})가 없다 — env를 obs_v3=True로 돌릴 것"
        "(하네스: ScenarioSpec(env_options=EnvOptions(obs_v3=True)), DESIGN-agent-policy §7.13)"
    )


def features_of(
    obs: Observation, feature_set: str = DEFAULT_FEATURE_SET
) -> ObsFeatures | ObsFeaturesV2 | ObsFeaturesV3:
    """`Observation` → 특징. v1 = (평균·p95 지연 us, 충돌률, 활성 STA 수), v2 = v1 + (활성 P-EDCA 수, DS-CTS 수),
    v3 = (평균 지연, 최악 VO STA p95, 충돌률, 활성 STA 수, 활성 P-EDCA 수, DS-CTS 수신 이벤트 수)."""
    feature_set = check_feature_set(feature_set)
    active = obs.num_active_sta if obs.num_active_sta is not None else obs.num_sta
    active_pedca = obs.num_active_pedca if obs.num_active_pedca is not None else obs.num_pedca
    if feature_set == "v3":
        missing = [k for k in ("worst_vo_p95_us", "ds_cts_received_events") if getattr(obs, k) is None]
        if missing:
            raise _v3_missing(missing)
        return ObsFeaturesV3(
            float(obs.mean_latency_us), float(obs.worst_vo_p95_us), float(obs.collision_rate), float(active),
            float(active_pedca), float(obs.ds_cts_received_events),
        )
    base = (
        float(obs.mean_latency_us),
        float(obs.tail_latency_us),
        float(obs.collision_rate),
        float(active),
    )
    if feature_set == "v1":
        return ObsFeatures(*base)
    return ObsFeaturesV2(*base, float(active_pedca), float(obs.ds_transmitted))


def _float_or_nan(value) -> float:
    return float("nan") if value is None else float(value)


def features_from_log(
    obs: Mapping | None, feature_set: str = DEFAULT_FEATURE_SET
) -> ObsFeatures | ObsFeaturesV2:
    """하네스 결정 로그의 `obs`(또는 `final_obs`) dict → 특징. JSON의 null은 NaN으로 되돌린다.

    `features_of(observation_from_log(obs), feature_set)`와 같은 값이다(테스트). 창 0의 obs는 null이라 TypeError.
    `num_active_sta`가 없는 옛 로그는 `num_sta`로, `num_active_pedca`가 없는 옛 로그는 `num_pedca`로 채운다
    (`Observation.__post_init__`과 같은 규칙).
    """
    feature_set = check_feature_set(feature_set)
    if not isinstance(obs, Mapping):
        raise TypeError(f"관측 dict가 아니다 (받은 값 {obs!r}) — 창 0의 obs는 null이다")
    active = obs.get("num_active_sta")
    if active is None:
        active = obs.get("num_sta")
    if feature_set == "v3":
        # 관측 v3 키는 env가 계산했을 때만 실린다(`Observation.to_dict`). 키가 있고 null이면 NaN(측정 없음).
        missing = [k for k in ("worst_vo_p95_us", "ds_cts_received_events") if k not in obs]
        if missing:
            raise _v3_missing(missing)
        active_pedca = obs.get("num_active_pedca")
        if active_pedca is None:
            active_pedca = obs.get("num_pedca")
        return ObsFeaturesV3(
            _float_or_nan(obs.get("mean_latency_us")), _float_or_nan(obs.get("worst_vo_p95_us")),
            _float_or_nan(obs.get("collision_rate")), _float_or_nan(active), _float_or_nan(active_pedca),
            _float_or_nan(obs.get("ds_cts_received_events")),
        )
    base = (
        _float_or_nan(obs.get("mean_latency_us")),
        _float_or_nan(obs.get("tail_latency_us")),
        _float_or_nan(obs.get("collision_rate")),
        _float_or_nan(active),
    )
    if feature_set == "v1":
        return ObsFeatures(*base)
    active_pedca = obs.get("num_active_pedca")
    if active_pedca is None:
        active_pedca = obs.get("num_pedca")
    return ObsFeaturesV2(*base, _float_or_nan(active_pedca), _float_or_nan(obs.get("ds_transmitted")))


# ======================================================================
# 이산화 — TabularQ 상태
# ======================================================================
#: **1 s 창 기본 경계** (평균 지연 us, p95 지연 us, 충돌률) — 각 3개 = 4칸. 1144r1 S1(8·16대)·S2의 관측
#: 388창(하네스 스모크 + 실험 6 결정 로그, P0·P1·P2)의 대략 사분위(평균 2.55/2.77/3.25 ms, p95 5.8/6.6/
#: 8.2 ms, 충돌 0.062/0.067/0.089)를 반올림한 값. 고정 상수다 — 학습 데이터로 다시 맞추지 않는다.
DEFAULT_EDGES: tuple[tuple[float, ...], ...] = (
    (2_500.0, 3_000.0, 3_500.0),
    (6_000.0, 7_500.0, 9_000.0),
    (0.06, 0.075, 0.09),
)

#: `TabularQPolicy._discretize`(AGILE-Q 재현, 100 ms 창)의 균등 4칸과 같은 경계 — 평균 0–16 ms, p95 0–32 ms,
#: 충돌 0–1을 4등분. 비교·재현용(테스트가 `TabularQPolicy`와 같은 칸을 확인한다).
AGILE_Q_EDGES: tuple[tuple[float, ...], ...] = (
    (4_000.0, 8_000.0, 12_000.0),
    (8_000.0, 16_000.0, 24_000.0),
    (0.25, 0.5, 0.75),
)

#: 활성 STA 수 경계 (`use_active_sta=True`일 때 넷째 좌표) — 4대 이하 / 5–8 / 9–12 / 13대 이상.
#: S1 4·8·12·16과 S2 8·16이 서로 다른 칸, S4의 6·10·14대는 각각 8·12·16대와 같은 칸이다.
STA_EDGES: tuple[float, ...] = (5, 9, 13)

#: **v2** 활성 P-EDCA STA 수 경계 — 4대 이하 / 5–8 / 9–12 / 13대 이상 (`STA_EDGES`와 같은 값).
#: 정수 그대로가 아니라 거친 4칸으로 둔 이유: (1) 최선 설정이 실제로 바뀐 것으로 측정된 P-EDCA 밀도 축
#: (DESIGN-agent-policy §6.6, 16 STA × VO 4·8·12·16)의 네 점이 서로 다른 칸에 들어간다 — 그 이상 잘게 나눌 측정
#: 근거가 없다. (2) S3a(결정 22)의 활성 VO 4와 12가 0칸·2칸으로 갈리고, 학습에 없던 밀도(보강 7의 VO 10)는
#: 12와 같은 칸이라 미방문 상태가 되지 않는다(정수 그대로면 매번 새 상태). (3) 표 크기가 4배로 묶인다(정수면
#: 24 STA 설정에서 최대 25배). 1144r1 S1·S2(P-EDCA 1–4대)는 전부 0칸이라 그 분포에서는 이 좌표가 상수다.
PEDCA_EDGES: tuple[float, ...] = (5, 9, 13)

#: **v2** 창(1 s)의 DS-CTS 송신 수 경계 — `DEFAULT_EDGES`와 **같은 388창**(하네스 스모크 + 실험 6 결정 로그,
#: P0·P1·P2 — 같은 창들에서 `DEFAULT_EDGES`의 사분위가 그대로 재현된다)의 사분위 28/52/80을 반올림한 값.
#: 분포는 둘로 갈린다 — 기본값(P0, PSRC 1·QSRC 2) 창은 3–49회, 공격적 항목(PSRC 4·QSRC 1) 창은 50–290회. 그래서
#: 이 좌표는 환경(밀도)과 함께 **직전 행동 자체**도 반영한다(PSRC 문턱이 DS-CTS 연속 횟수를 정한다, §37.2.2).
#: 1 s 창 기준 고정 상수다 — 창 길이가 다르면 다시 잡아야 한다. 결정 22의 S3(24 STA) 분포에서 다시 맞출지는
#: 열린 점(DESIGN-agent-policy §7.11).
DS_EDGES: tuple[float, ...] = (30, 50, 80)

#: **v3 칸 경계 — 자리표시자(PLACEHOLDER, 근거 없음)**, 작업 묶음 1의 배선 점검용. 좌표 순서 = `ObsFeaturesV3`(평균 지연, 최악 VO
#: STA p95, 충돌률, 활성 STA, 활성 P-EDCA, DS-CTS 수신 이벤트). v1·v2 상수를 좌표 대응대로 빌린 것이다 — 평균·충돌은 `DEFAULT_EDGES`,
#: 최악 STA p95 자리에 합친 p95의 경계, 수신 이벤트 자리에 송신 수의 `DS_EDGES`. 1144r1 16 STA·1 s 창 분포의 사분위라 S3(24 STA)·
#: 500 ms 결정·최악 STA p95·수신 이벤트 분포의 근거가 **아니다**. 학습에는 `V3_EDGES`를 쓴다. `allow_placeholder=True`가 이 값을 고른다.
V3_PLACEHOLDER_EDGES: tuple[tuple[float, ...], ...] = (
    DEFAULT_EDGES[0], DEFAULT_EDGES[1], DEFAULT_EDGES[2], STA_EDGES, PEDCA_EDGES, DS_EDGES,
)
#: v3 좌표 이름 (경계 검사 메시지용).
_V3_COORDS = ("평균 지연", "최악 VO STA p95", "충돌률", "활성 STA 수", "활성 P-EDCA STA 수", "DS-CTS 수신 이벤트 수")

#: **v3 칸 경계** (결정 54 비고, RL 재학습 작업 묶음 2 — DESIGN-agent-policy §7.14; **표준 타이밍 재도출 2026-11-24, 결정 133 ①**).
#: 좌표 순서 = `ObsFeaturesV3`.
#:
#: - 원천(표준 타이밍, 메뉴 v3 — 결정 126·127·135 ①): 재실행 5-1 `experiments/results/std16/5-1_s3_menu_v2_20261123`(git 밖, 본실행
#:   기계에서 커밋 2fb9ec8로 도출 — 출력 `std16/6-0_v3_constants_20261123/derivation.{json,md}`)의 `stage == "selection"`·
#:   `payload == 16000` 기록 180개(계획 항목 집합 `menu_v3_be` = 메뉴 v3 6항목 × BE AIFSN {3, 5} 12항목 × [정적 vo4_be12·vo12_be12·
#:   vo12_be0 108 + 전환 S3a·S3b 72] × seed 1–3, 16000 B 펼쳐 넣기, BE TXOP U[1500, 5000] µs). 평가 seed 19–23·검증 seed 24–28·
#:   160 B·메뉴 밖 항목은 쓰지 않았다.
#: - 창: 관측 시각 T = 1.0, 1.5, …, 18.0 s의 [T − 1 s, T) — 실행당 35개, 6,300개(결정 38: 500 ms 결정·1 s 미끄럼 창; 조성·시나리오별
#:   1,260개씩). 좌표는 `agent.rl_series`가 기록에서 env와 같은 규칙으로 다시 계산했다(결정 67 대체 켬 — 대체가 쓰인 창 0, 폴백 0).
#:   DS-CTS 수신 이벤트는 기록의 시작 시각 칸 귀속이다(env는 끝 시각 — 창마다 차이 ≤ 2, 결정 64 ③).
#: - 방법(v1 `DEFAULT_EDGES`·v2 `DS_EDGES`와 같다 — 13 µs 값과 같은 규칙): 연속 좌표 = 창 분포의 사분위를 유효숫자 2자리로 반올림 —
#:   평균 지연 2,214/6,428/12,862 us → 2,200/6,400/13,000, 최악 STA p95 6,426/33,393/112,232 us → 6,400/33,000/110,000,
#:   충돌률 0.1007/0.2580/0.2880 → 0.10/0.26/0.29, DS-CTS 수신 이벤트 703/1,071/1,535 → 700/1,100/1,500. 개수 좌표 = v2의 밀도 경계
#:   5/9/13 그대로(`PEDCA_EDGES` 주석 — 사분위는 활성 P-EDCA(값 4·12뿐)에서 겹친다). S3 조성은 (활성 STA 칸, 활성 P-EDCA 칸)이
#:   VO4·BE12 (3, 0)·VO12·BE12 (3, 2)·VO12·BE0 (2, 2)로 갈린다.
#: - 민감도: 정적 기록 108개만으로는 최악 STA p95 6,300/32,000/110,000·충돌률 0.099/0.26/0.29(나머지 같음) — 유효숫자 둘째 자리만 다르다.
#: - 재현: `python3 experiments/menu_rl_constants.py derive --check`(기본 원천 = 위 5-1). 13 µs 값은 `V3_EDGES_13US`(아래)와
#:   `derive --check --against 13us`.
V3_EDGES: tuple[tuple[float, ...], ...] = (
    (2_200.0, 6_400.0, 13_000.0),
    (6_400.0, 33_000.0, 110_000.0),
    (0.1, 0.26, 0.29),
    (5.0, 9.0, 13.0),
    (5.0, 9.0, 13.0),
    (700.0, 1_100.0, 1_500.0),
)

#: **v3 DQN 입력 표준화** — `V3_EDGES`와 같은 6,300창(표준 타이밍 재도출 2026-11-24). 연속 좌표 = 중앙값 ± 모표준편차, 개수 좌표 =
#: 평균 ± 모표준편차(v1·v2와 같은 방법), 유효숫자 2자리. 지연 두 좌표는 **로그**(결정 52 비고, `V3_LATENCY_TRANSFORM`): 입력 =
#: (ln x − ln c) / s, 중심 c = 지연 중앙값(us — 평균 지연 6,428 → 6,400, 최악 STA p95 33,393 → 33,000), 척도 s = ln 지연의
#: 모표준편차(0.9857 → 0.99, 1.3662 → 1.4). 충돌률 0.2580 ± 0.0926 → 0.26 ± 0.093, 활성 STA 18.24 ± 5.05 → 18 ± 5.1, 활성 P-EDCA
#: 9.39 ± 3.75 → 9.4 ± 3.7, DS-CTS 수신 이벤트 1,071 ± 487.2 → 1,100 ± 490. `menu_dqn`과 순수 Python 순전파(`menu_pyforward`)가
#: 같이 쓴다(numpy 없는 PyPy 워커).
FEATURE_CENTER_V3: tuple[float, ...] = (6_400.0, 33_000.0, 0.26, 18.0, 9.4, 1_100.0)
FEATURE_SCALE_V3: tuple[float, ...] = (0.99, 1.4, 0.093, 5.1, 3.7, 490.0)
#: 지연 좌표의 입력 변환 — "linear"(v1·v2, v3 자리표시자) 또는 "log"(v3 실제 상수 — 13 µs·표준 타이밍 모두).
LATENCY_TRANSFORMS: tuple[str, ...] = ("linear", "log")
V3_LATENCY_TRANSFORM = "log"
#: 측정 없는 창(NaN 지연)의 대체값 = `RewardWeights.latency_scale`(보상에서 정규화 1.0으로 보는 값)과 표준화 뒤 자르는 폭 —
#: `menu_dqn`이 다시 내보낸다(값은 작업 5 그대로). 16,000 µs는 VO 평균 도착 간격(트래픽 파라미터)이라 표준 타이밍 재도출에서도
#: 바꾸지 않았다(2026-11-24).
LATENCY_SATURATION_US = 16_000.0
INPUT_CLIP = 5.0

#: **보상 v3 × S3 16000 B의 Q 초기값** — "보상의 가운데 값 / (1 − γ)"(모듈 독스트링 "Q 초기값"), γ = 0.9(결정 64 ④). 표준 타이밍
#: 재도출(2026-11-24, 메뉴 v3 원천 6,300창): 보상 v2는 정확히 재구성되지만(중앙값 −2.7674) **b(결정 77)는 기록에 BE 성공이 없어 재구성할
#: 수 없다**(`rl_series` 독스트링). b의 확정 한계(확정 창 2,818 / 6,300)로 보상 v3 중앙값 ∈ [−3.5466, −3.0380]을 정확히 구했고, 그
#: 가운데를 유효숫자 2자리로 −3.3 → q_init = −33(보상 v2만 쓰면 −28). 근사다(DESIGN-agent-policy §7.14). 학습 스크립트의 s3train 기본은
#: 결정 81·86 뒤로 `V3_Q_INIT_TABQ`(−24)이고 이 값이 아니다 — 이 값은 도출 규칙의 기록·대조용(`menu_rl_constants derive --check`).
V3_Q_INIT = -33.0

#: **13 µs 시기(2026-11-23 표준 타이밍 정렬 전)의 v3 상수 — 기록·재현용**(결정 133 ①로 위 값이 바뀌기 전의 값). 원천은 메뉴 v2 S3 상한
#: `experiments/results/mini_copy_20261105/s3_menu_v2_20261105`(git 밖)의 선택 단계 16000 B 기록 210개(메뉴 v2 × BE AIFSN 14항목, 정적 126 +
#: 전환 84, seed 1–3)의 1 s 창 7,350개, 규칙은 위와 같다: 평균 지연 사분위 2,450/7,645/10,971 us → 2,500/7,600/11,000, 최악 STA p95
#: 7,472/37,930/68,820 → 7,500/38,000/69,000, 충돌률 0.1114/0.3346/0.3686 → 0.11/0.33/0.37, DS-CTS 수신 이벤트 163/813.5/1,473 →
#: 160/810/1,500; DQN 지연 ln 척도 0.8100 → 0.81·1.1130 → 1.1, 충돌률 0.3346 ± 0.1227 → 0.33 ± 0.12, DS-CTS 813.5 ± 567.4 → 810 ± 570;
#: 보상 v2 중앙값 −3.2272, 보상 v3 중앙값 ∈ [−3.8700, −3.4736] → −3.7 → q_init −37(시범 1의 기본 — 지금은 `--q-init -37`로 재현).
#: **어떤 실행 경로도 이 값을 기본으로 읽지 않는다** — 체크포인트(TabularQ `v3_edges`, DQN config `feature_center`·`feature_scale`·
#: `latency_transform`, 둘 다 `q_init`)가 학습 때의 상수를 싣고 `from_dict`·`load`·`menu_pyforward`가 그 값으로 되살리므로, 13 µs 시기의
#: 체크포인트는 위 새 상수로 다시 해석되지 않는다(`tests/test_v3_constants.py`). 이 값은 13 µs 원천의 `derive --check --against 13us`와
#: 13 µs 원천을 쓰는 오프라인 점검(`experiments/menu_rl_offline.py --fit`)이 읽는다.
V3_EDGES_13US: tuple[tuple[float, ...], ...] = (
    (2_500.0, 7_600.0, 11_000.0),
    (7_500.0, 38_000.0, 69_000.0),
    (0.11, 0.33, 0.37),
    (5.0, 9.0, 13.0),
    (5.0, 9.0, 13.0),
    (160.0, 810.0, 1_500.0),
)
FEATURE_CENTER_V3_13US: tuple[float, ...] = (7_600.0, 38_000.0, 0.33, 18.0, 9.4, 810.0)
FEATURE_SCALE_V3_13US: tuple[float, ...] = (0.81, 1.1, 0.12, 5.1, 3.7, 570.0)
V3_Q_INIT_13US = -37.0

#: **결정 81·86의 Q 초기값** (S3 학습 에피소드 · 보상 v3 · 메뉴 K = 15; TabularQ의 Q 초기값과 DQN 출력층 편향의 초기값) —
#: 시범 1회(DESIGN-agent-policy §7.15)의 후반 행동 보상 약 −2.4(라운드 묶음 평균 21–30 −2.37, 31–40 −2.43)를 같은 규칙
#: "보상 / (1 − γ)", γ = 0.9로 → −24(측정값). `V3_Q_INIT_13US`(−37, 13 µs 시기 선택 기록 보상 중앙값의 근사 — 그때의 `V3_Q_INIT`)보다 덜 비관적이라, 한 번 좋은 값을 얻은 행동에 일찍 굳는 것(§7.15 관찰 3 — Q(M1)이 초기값 근처에 머문 채 M1+BE5에
#: 굳음)을 줄인다. **TabularQ·DQN 공통(결정 81·86)** — 이름은 결정 81 당시 그대로다. DQN은 이 값을 출력층 편향의 초기값으로 쓴다(결정 86):
#: 출력층은 행동마다 편향·가중치가 따로 있고 가중치가 아주 작게(N(0, 0.01²/fan_in)) 시작해 고르지 않은 행동의 Q가 거의 q_init에 머문다 —
#: 시범 1의 굳기와 같은 구조. Adam(lr 1e-3)은 편향을 스텝당 약 lr만 움직여(라운드 200스텝 → 최대 약 0.2) −37과 실제 값의 차를 메우지 못한다.
V3_Q_INIT_TABQ = -24.0

#: 활성 P-EDCA STA 수의 기준(모듈 독스트링 "활성 P-EDCA 기준") — "member" = 지금 멤버(기본), "capable" = P-EDCA 지원(결정 83 ②).
ACTIVE_PEDCA_MODES: tuple[str, ...] = ("member", "capable")


def check_active_pedca(value) -> str:
    """활성 P-EDCA 기준 이름 검사 — "member"·"capable"만 받는다."""
    if value not in ACTIVE_PEDCA_MODES:
        raise ValueError(f"active_pedca={value!r} 는 {list(ACTIVE_PEDCA_MODES)} 중 하나여야 한다 (결정 83 ②)")
    return value


#: TabularQ 학습률 일정(모듈 독스트링 "학습률 일정") — "const" = α 고정(기본, 작업 5 그대로), "visit" = max(1/n, α)(결정 87).
ALPHA_SCHEDULES: tuple[str, ...] = ("const", "visit")


def check_alpha_schedule(value) -> str:
    """학습률 일정 이름 검사 — "const"·"visit"만 받는다."""
    if value not in ALPHA_SCHEDULES:
        raise ValueError(f"alpha_schedule={value!r} 는 {list(ALPHA_SCHEDULES)} 중 하나여야 한다 (결정 87)")
    return value


def placeholder_refusal(what: str) -> ValueError:
    """자리표시자 상수로 v3 정책을 만들려 할 때의 오류 (모듈 독스트링 "관측 특징 v3") — 자리표시자를 쓰려면 명시해야 한다."""
    return ValueError(
        f"관측 특징 집합 v3의 {what}는 자리표시자다(근거 없음 — 학습에는 V3_EDGES·FEATURE_*_V3를 쓴다, DESIGN-agent-policy §7.14). "
        "배선 점검이면 allow_placeholder=True(학습 스크립트 --allow-placeholder-constants)로 명시할 것"
    )


def check_latency_transform(value, feature_set: str) -> str:
    """지연 좌표의 입력 변환 이름 검사 — v1·v2는 "linear"만, v3은 "linear"·"log"."""
    if value not in LATENCY_TRANSFORMS:
        raise ValueError(f"latency_transform={value!r} 는 {list(LATENCY_TRANSFORMS)} 중 하나여야 한다")
    if value != "linear" and feature_set != "v3":
        raise ValueError(f"관측 특징 집합 {feature_set}의 DQN 입력은 선형 표준화만 쓴다 (받은 값 {value!r})")
    return value


def feature_row(
    features: Sequence[float],
    use_active_sta: bool,
    center: Sequence[float],
    scale: Sequence[float],
    *,
    feature_set: str,
    latency_transform: str = "linear",
) -> list[float]:
    """특징 하나 → DQN 입력 한 줄 (순수 Python — `menu_dqn.feature_vector`와 같은 규칙, numpy 없는 워커가 쓴다).

    지연 두 칸(0·1)의 NaN·inf는 `LATENCY_SATURATION_US`(16 ms), 나머지 칸의 NaN은 center(= 표준화 뒤 0). "log"면 지연 두 칸은
    (ln max(x, 1 us) − ln c) / s, 그 밖은 (x − c) / s. 그 뒤 ±`INPUT_CLIP`으로 자른다. v1은 (평균, p95, 충돌[, 활성 STA]),
    v2는 v1의 열 + (활성 P-EDCA, DS-CTS), v3은 여섯 열 전부.
    """
    feature_set = check_feature_set(feature_set)
    check_latency_transform(latency_transform, feature_set)
    width = len(FEATURE_CLASSES[feature_set]._fields)
    if len(features) != width or len(center) != width or len(scale) != width:
        raise ValueError(f"특징·center·scale은 {width}개여야 한다 (특징 집합 {feature_set})")
    out = []
    for col in range(width):
        x = float(features[col])
        c = float(center[col])
        s = float(scale[col])
        if col < 2:
            if not math.isfinite(x):
                x = LATENCY_SATURATION_US
            if latency_transform == "log":
                z = (math.log(max(x, 1.0)) - math.log(c)) / s
            else:
                z = (x - c) / s
        else:
            if not math.isfinite(x):
                x = c
            z = (x - c) / s
        out.append(min(max(z, -INPUT_CLIP), INPUT_CLIP))
    if feature_set == "v1":
        return out if use_active_sta else out[:3]
    if feature_set == "v3":
        return out
    return out if use_active_sta else [out[i] for i in (0, 1, 2, 4, 5)]


def resolve_use_active_sta(use_active_sta, feature_set: str) -> bool:
    """`use_active_sta` 인자(None = 특징 집합의 기본) → bool. v3은 활성 STA 수가 정의상 좌표(결정 34)라 True만."""
    if feature_set == "v3":
        if use_active_sta is False:
            raise ValueError(
                "관측 특징 집합 v3은 활성 STA 수를 언제나 좌표로 넣는다(결정 34) — use_active_sta=False와 함께 쓸 수 없다"
            )
        return True
    return bool(use_active_sta)


def bucket(value: float, edges: Sequence[float]) -> int:
    """칸 번호 = 경계 중 `value ≥ 경계`인 것의 개수. NaN·inf는 맨 위 칸(`len(edges)`).

    `TabularQPolicy`의 규칙과 같다: 음수는 0칸, 측정 없음(NaN — 창에 성공 프레임이 없음)은 최악 칸.
    """
    if not math.isfinite(value):
        return len(edges)
    return sum(1 for edge in edges if value >= edge)


def _check_edges(name: str, edges: Sequence[float]) -> tuple[float, ...]:
    edges = tuple(float(e) for e in edges)
    if not edges:
        raise ValueError(f"{name}: 경계가 하나도 없다")
    if any(not math.isfinite(e) for e in edges) or list(edges) != sorted(set(edges)):
        raise ValueError(f"{name}: 경계는 유한하고 엄격히 증가해야 한다 (받은 값 {edges})")
    return edges


# ======================================================================
# ε 스케줄 (라운드 단위)
# ======================================================================
@dataclass(frozen=True)
class EpsilonSchedule:
    """라운드 r(1부터)의 탐색률 ε_r = max(minimum, start · decay^(r−1)).

    `TabularQPolicy`의 곱셈 감쇠(갱신마다)를 라운드 단위로 옮긴 것이다 — 라운드식 학습에서는 한 라운드의
    워커가 같은 ε로 돈다. 총 라운드 수와 무관한 식이라 `--resume`으로 라운드를 늘려도 앞 라운드의 ε가
    바뀌지 않는다. 기본 0.3 → 0.9배씩 → 하한 0.05(라운드 19부터 — 라운드 18은 0.3·0.9¹⁷ = 0.05003으로 아직 하한 위다;
    소수 셋째 자리로 찍으면 0.050).
    """

    start: float = 0.3
    decay: float = 0.9
    minimum: float = 0.05

    def __post_init__(self) -> None:
        if not 0.0 <= self.minimum <= self.start <= 1.0:
            raise ValueError(
                f"EpsilonSchedule: 0 ≤ minimum ≤ start ≤ 1 이어야 한다 (받은 값 {self.minimum}, {self.start})"
            )
        if not 0.0 < self.decay <= 1.0:
            raise ValueError(f"EpsilonSchedule: 0 < decay ≤ 1 이어야 한다 (받은 값 {self.decay})")

    def __call__(self, round_number: int) -> float:
        if not isinstance(round_number, int) or isinstance(round_number, bool) or round_number < 1:
            raise ValueError(f"라운드 번호는 1 이상의 int다 (받은 값 {round_number!r})")
        return max(self.minimum, self.start * self.decay ** (round_number - 1))


# ======================================================================
# 전이
# ======================================================================
@dataclass(frozen=True)
class Transition:
    """(s, a, r, s') 하나 — s·s'는 원값 특징(`ObsFeatures`, v2면 `ObsFeaturesV2`), a는 메뉴 인덱스,
    r은 env 보상(`RewardWeights`)."""

    features: ObsFeatures | ObsFeaturesV2 | ObsFeaturesV3
    action: int
    reward: float
    next_features: ObsFeatures | ObsFeaturesV2 | ObsFeaturesV3


def transitions_from_records(
    records: Sequence[Mapping],
    final_obs: Mapping | None,
    menu: ActionMenu,
    *,
    skip_rejected: bool = False,
    feature_set: str = DEFAULT_FEATURE_SET,
) -> list[Transition]:
    """하네스 결정 로그(`EpisodeResult.decisions`) → 전이 목록 (창 순서).

    결정 k(창 k 앞의 결정)의 레코드에 **입력 관측 s = `obs`**, 행동(`action` — 메뉴 항목이라 `index_of`로
    인덱스), 그 창의 보상 r(`reward` — 창 k의 관측에서 계산)이 같은 줄에 있다(DESIGN-harness §10). s'는 창 k의
    관측 = 다음 레코드의 `obs`, 마지막 결정이면 `final_obs`다.

    거부된 창(`applied`가 거짓)은 기본적으로 **넣는다** — 하네스의 온라인 경로가 거부 창에도 `update`를
    부르는 것(결정 12(d))과 같은 규칙. 메뉴 항목은 strict 검증을 통과하도록 만들어져 거부는 0이어야
    한다(학습 스크립트가 센다). `skip_rejected=True`면 뺀다.

    `feature_set`은 s·s′의 특징 집합(기본 v1 = `ObsFeatures`, v2 = `ObsFeaturesV2`) — 학습할 정책의 것과 같아야
    한다(워커 `collect_episode`가 스냅샷에서 읽어 넘긴다).
    """
    feature_set = check_feature_set(feature_set)
    out: list[Transition] = []
    for k, record in enumerate(records):
        if not record.get("decided"):
            continue
        if skip_rejected and record.get("rejection"):
            continue
        action = record.get("action")
        if action is None:
            raise ValueError(
                f"창 {record.get('window')}: 행동이 없다(None) — 메뉴 정책은 창마다 메뉴 항목을 낸다"
            )
        nxt = records[k + 1]["obs"] if k + 1 < len(records) else final_obs
        reward = record.get("reward")
        out.append(
            Transition(
                features=features_from_log(record["obs"], feature_set),
                action=menu.index_of(action),
                reward=_float_or_nan(reward),
                next_features=features_from_log(nxt, feature_set),
            )
        )
    return out


# ======================================================================
# 공통 — 선택 규칙
# ======================================================================
def _check_unit(name: str, value: float, *, low_open: bool = False) -> float:
    value = float(value)
    ok = (0.0 < value <= 1.0) if low_open else (0.0 <= value <= 1.0)
    if not ok:
        raise ValueError(f"{name}={value} 는 {'(0, 1]' if low_open else '[0, 1]'} 안이어야 한다")
    return value


class MenuPolicyBase:
    """메뉴 정책의 공통부 — ε-greedy 선택, `last_rationale`, 온라인 `update`의 틀.

    하위 클래스가 채우는 것: `q_values(features)`, `_train_choice(features)`(학습 모드의 greedy 가지),
    `_eval_choice(features)`(평가 모드, 결정적), `_learn_one(transition)`, `learn_batch(...)`,
    `snapshot()`/`save()`/`load()`.

    `feature_set`(기본 "v1")은 `select`·`update`가 관측에서 뽑는 특징 집합이다(모듈 독스트링 "관측 특징 v2").
    """

    algo = ""

    def __init__(
        self,
        menu: ActionMenu,
        *,
        epsilon: float,
        epsilon_decay: float,
        epsilon_min: float,
        use_active_sta: bool,
        seed: int | None,
        greedy: bool,
        feature_set: str = DEFAULT_FEATURE_SET,
        active_pedca: str = "member",
    ) -> None:
        if not isinstance(menu, ActionMenu):
            raise TypeError(f"menu는 ActionMenu여야 한다 (받은 값 {menu!r})")
        self.menu = menu
        #: 이 정책을 배운 관측의 활성 P-EDCA 기준(모듈 독스트링 "활성 P-EDCA 기준") — 기록만, 계산에 쓰지 않는다.
        self.active_pedca = check_active_pedca(active_pedca)
        self.epsilon = _check_unit("epsilon", epsilon)
        self.epsilon_decay = _check_unit("epsilon_decay", epsilon_decay, low_open=True)
        self.epsilon_min = _check_unit("epsilon_min", epsilon_min)
        self.use_active_sta = bool(use_active_sta)
        self.feature_set = check_feature_set(feature_set)
        self.seed = seed
        self.rng = random.Random(seed)
        self.greedy = bool(greedy)
        #: 직전 결정 — 인덱스·모드(explore/greedy/greedy-tie/unseen)·근거 문자열(하네스가 읽는다).
        self.last_index: int | None = None
        self.last_mode: str | None = None
        self.last_rationale: str | None = None
        self._last: tuple[ObsFeatures | ObsFeaturesV2, int] | None = None

    # ------------------------------------------------------------------
    @property
    def actions(self) -> tuple[str, ...]:
        """메뉴 항목의 조합 표기 — 하네스가 `policy_meta["actions"]`로 결과 파일에 싣는다."""
        return self.menu.labels

    def select(self, obs: Observation) -> ParamAction:
        """관측 → 메뉴 항목(여섯 필드 전부 지정한 `ParamAction`, 부를 때마다 새 사본)."""
        features = features_of(obs, self.feature_set)
        index, mode = self.choose(features)
        self._last = (features, index)
        self.last_index, self.last_mode = index, mode
        self.last_rationale = f"{self.menu.name_of(index)} {mode}"
        return self.menu[index]

    def choose(self, features: ObsFeatures) -> tuple[int, str]:
        """(인덱스, 모드). 평가 모드는 난수를 뽑지 않는다."""
        if self.greedy:
            return self._eval_choice(features)
        if self.rng.random() < self.epsilon:
            return self.rng.randrange(len(self.menu)), "explore"
        return self._train_choice(features)

    def greedy_index(self, features: ObsFeatures) -> int:
        """평가 모드의 선택(결정적) — 학습 곡선의 "지금 greedy라면 무엇을 고르나" 요약용."""
        return self._eval_choice(features)[0]

    def update(self, reward: float, next_obs: Observation) -> None:
        """식 (14) 온라인 갱신 — 직전 `select`의 (s, a)에 (r, s')를 반영하고 ε를 감쇠한다.

        `select` 전이면 아무것도 하지 않는다(`TabularQPolicy`와 같다).
        """
        if self._last is None:
            return
        features, index = self._last
        self._learn_one(Transition(features, index, float(reward), features_of(next_obs, self.feature_set)))
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)

    # ---- 하위 클래스 몫 ----
    def q_values(self, features: ObsFeatures) -> list[float]:  # pragma: no cover - 추상
        raise NotImplementedError

    def _train_choice(self, features: ObsFeatures) -> tuple[int, str]:  # pragma: no cover
        raise NotImplementedError

    def _eval_choice(self, features: ObsFeatures) -> tuple[int, str]:  # pragma: no cover
        raise NotImplementedError

    def _learn_one(self, transition: Transition) -> None:  # pragma: no cover
        raise NotImplementedError

    def _check_features(self, features) -> None:
        """특징의 길이가 이 정책의 특징 집합과 맞는가 — v1 정책에 v2 특징(또는 그 반대)을 넣으면 거부.

        `MenuQPolicy`는 이름으로 칸을 읽으므로 v1 정책이 v2 특징을 받아도 계산은 되지만, 그것은 특징 집합을
        섞은 배선 오류다(학습 전이와 정책의 집합이 다름) — 조용히 지나가지 않게 막는다.
        """
        check_feature_tuple(features, self.feature_set)


def check_feature_tuple(features, feature_set: str) -> None:
    """특징이 그 특징 집합의 것인가 — 이름 있는 튜플이면 칸 이름으로(v2·v3은 길이가 같다), 아니면 길이로. 아니면 ValueError."""
    cls = FEATURE_CLASSES[feature_set]
    fields = getattr(features, "_fields", None)
    if fields is not None and tuple(fields) != cls._fields:
        raise ValueError(
            f"관측 특징 {type(features).__name__}{tuple(fields)} 는 이 정책의 특징 집합 {feature_set}"
            f"({cls.__name__})의 것이 아니다 — 전이와 정책의 특징 집합이 다르다"
        )
    if len(features) != len(cls._fields):
        raise ValueError(
            f"관측 특징 길이 {len(features)} ≠ 이 정책의 특징 집합 {feature_set}의 {len(cls._fields)} — "
            "전이와 정책의 특징 집합이 다르다"
        )


def _check_reward(reward: float) -> float:
    reward = float(reward)
    if not math.isfinite(reward):
        raise ValueError(f"보상 {reward} 가 유한하지 않다 — Q표가 NaN으로 오염된다")
    return reward


# ======================================================================
# P3′ — TabularQ on the menu
# ======================================================================
def _state_key(state: tuple[int, ...]) -> str:
    return ",".join(str(i) for i in state)


def _parse_state_key(key: str, dims: int | None = None) -> tuple[int, ...]:
    """`"i,j,k"` → 칸 튜플. `dims`를 주면 좌표 수가 정책의 좌표 수와 같은지 확인한다(특징 집합이 섞인 표 거부)."""
    state = tuple(int(part) for part in key.split(","))
    if dims is not None and len(state) != dims:
        raise ValueError(f"Q표 상태 {key!r}: 좌표 {len(state)}개 ≠ 정책의 {dims}개 — 특징 집합·use_active_sta가 다르다")
    return state


#: 특징 집합 → 형식 문자열의 판 번호 (`menu-q/{n}`·`menu-dqn/{n}`).
FORMAT_VERSION: dict[str, int] = {"v1": 1, "v2": 2, "v3": 3}


def _recorded_feature_set(data: Mapping, format_version: int, what: str) -> str:
    """체크포인트·스냅샷에 기록된 특징 집합. 키가 없으면 v1(작업 5의 체크포인트). 형식 문자열의 판과 어긋나면 거부."""
    recorded = data.get("feature_set", DEFAULT_FEATURE_SET)
    try:
        recorded = check_feature_set(recorded)
    except ValueError:
        raise ValueError(f"{what} 체크포인트의 feature_set {recorded!r} 를 알 수 없다 (가능: {list(FEATURE_SETS)})") from None
    if FORMAT_VERSION[recorded] != format_version:
        raise ValueError(
            f"{what} 체크포인트의 형식 문자열과 특징 집합이 어긋난다 (feature_set={recorded!r}) — "
            "v1은 '/1' 형식, v2는 '/2' 형식, v3은 '/3' 형식이어야 한다"
        )
    return recorded


def _match_feature_set(recorded: str, requested: str | None, what: str) -> None:
    """요청한 특징 집합(None이면 검사 안 함)이 기록된 것과 다르면 거부한다."""
    if requested is None:
        return
    requested = check_feature_set(requested)
    if requested != recorded:
        raise ValueError(
            f"{what} 체크포인트의 관측 특징 집합은 {recorded}인데 {requested}로 불러오려 했다 — "
            f"특징 집합이 다르면 상태가 달라 정책을 쓸 수 없다(--features {recorded}로 지정하거나 맞는 체크포인트를 쓸 것)"
        )


class MenuQPolicy(MenuPolicyBase):
    """**P3′** — 메뉴 인덱스를 행동으로 하는 표 Q-learning (`TabularQPolicy`의 일반화).

    Args:
        menu: 행동 메뉴 (기본 결정 14의 `MENU_K8`).
        alpha, gamma: 식 (14)의 학습률·할인율 (`TabularQPolicy`와 같은 기본 0.1·0.9).
        epsilon, epsilon_decay, epsilon_min: 탐색률과 온라인 감쇠(갱신마다) — `TabularQPolicy`와 같은 기본.
            라운드식 학습에서는 마스터가 라운드마다 ε를 정한다(`EpsilonSchedule`).
        edges: (평균, p95, 충돌률) 칸 경계 (기본 `DEFAULT_EDGES` — 1 s 창, 칸 4개씩).
        use_active_sta: True면 `num_active_sta`의 칸(`sta_edges`)이 상태의 넷째 좌표. None(기본)이면 특징 집합의
            기본 — v1·v2 False, v3 True(결정 34; v3에 False는 거부).
        sta_edges: 활성 STA 수 경계 (기본 `STA_EDGES`).
        q_init: 처음 보는 (s, a)의 Q값 (기본 −7.0 — 모듈 독스트링 "Q 초기값").
        seed: 탐색·동률 무작위의 난수 seed.
        greedy: 평가 모드 (모듈 독스트링).
        feature_set: 관측 특징 집합 (기본 "v1"). "v2"면 v1의 좌표 뒤에 활성 P-EDCA STA 수의 칸(`pedca_edges`)과
            창의 DS-CTS 수의 칸(`ds_edges`)이 붙는다 — 상태 (평균, p95, 충돌[, 활성 STA], 활성 P-EDCA, DS-CTS).
        pedca_edges, ds_edges: v2 칸 경계 (기본 `PEDCA_EDGES`·`DS_EDGES` — 각 상수의 주석). v1이면 쓰지 않는다.
        v3_edges: v3의 여섯 좌표 경계(`ObsFeaturesV3` 순서). None이면 `V3_EDGES`(실제 분포에서 잡은 값), `allow_placeholder=True`면
            자리표시자 `V3_PLACEHOLDER_EDGES`(모듈 독스트링 "관측 특징 v3"). v3이 아니면 쓰지 않는다(`edges`·`sta_edges`·
            `pedca_edges`·`ds_edges`는 v3에서 쓰지 않는다).
        allow_placeholder: v3 경계를 주지 않았을 때 자리표시자 경계를 고른다(배선 점검용 — 작업 묶음 1과 같은 정책).
        alpha_schedule: 학습률 일정 — "const"(기본, α 고정) 또는 "visit"(α_eff = max(1/n, `alpha`), `alpha`는 하한 — 결정 87, 모듈
            독스트링 "학습률 일정").
    """

    algo = "tabq"
    #: v1 체크포인트의 형식 문자열 (작업 5 그대로 — 옛 코드도 읽는다).
    FORMAT = "menu-q/1"
    #: v2의 형식 문자열 — 옛 코드(형식 `menu-q/1`만 앎)가 v2 체크포인트를 거부하게 한다.
    FORMAT_V2 = "menu-q/2"
    #: v3의 형식 문자열 — v2까지의 코드가 v3 체크포인트를 거부하게 한다.
    FORMAT_V3 = "menu-q/3"

    def __init__(
        self,
        menu: ActionMenu = MENU_K8,
        *,
        alpha: float = 0.1,
        gamma: float = 0.9,
        epsilon: float = 0.2,
        epsilon_decay: float = 0.995,
        epsilon_min: float = 0.01,
        edges: Sequence[Sequence[float]] = DEFAULT_EDGES,
        use_active_sta: bool | None = None,
        sta_edges: Sequence[float] = STA_EDGES,
        q_init: float = -7.0,
        seed: int | None = None,
        greedy: bool = False,
        feature_set: str = DEFAULT_FEATURE_SET,
        pedca_edges: Sequence[float] = PEDCA_EDGES,
        ds_edges: Sequence[float] = DS_EDGES,
        v3_edges: Sequence[Sequence[float]] | None = None,
        allow_placeholder: bool = False,
        active_pedca: str = "member",
        alpha_schedule: str = "const",
    ) -> None:
        feature_set = check_feature_set(feature_set)
        use_active_sta = resolve_use_active_sta(use_active_sta, feature_set)
        #: 학습률 일정(결정 87) — 기본 "const"면 갱신이 작업 5부터의 식 그대로다.
        self.alpha_schedule = check_alpha_schedule(alpha_schedule)
        #: v3 경계가 자리표시자인가 (스냅샷·체크포인트에 `placeholder_constants`로 남는다). 경계를 주지 않으면 실제 상수
        #: `V3_EDGES`, `allow_placeholder=True`면 자리표시자를 고른다(작업 묶음 2 — 실제 상수가 생겨 거부할 이유가 없어졌다).
        self.placeholder_constants = feature_set == "v3" and v3_edges is None and bool(allow_placeholder)
        super().__init__(
            menu,
            epsilon=epsilon,
            epsilon_decay=epsilon_decay,
            epsilon_min=epsilon_min,
            use_active_sta=use_active_sta,
            seed=seed,
            greedy=greedy,
            feature_set=feature_set,
            active_pedca=active_pedca,
        )
        if feature_set == "v3":
            if v3_edges is None:
                raw = V3_PLACEHOLDER_EDGES if self.placeholder_constants else V3_EDGES
            else:
                raw = tuple(v3_edges)
            if len(raw) != len(_V3_COORDS):
                raise ValueError(f"v3_edges는 좌표 {len(_V3_COORDS)}개의 경계 묶음이어야 한다 (받은 값 {raw!r})")
            self.v3_edges: tuple[tuple[float, ...], ...] | None = tuple(
                _check_edges(name, e) for name, e in zip(_V3_COORDS, raw)
            )
        else:
            self.v3_edges = None
        self.alpha = _check_unit("alpha", alpha, low_open=True)
        self.gamma = _check_unit("gamma", gamma)
        edges = tuple(edges)
        if len(edges) != 3:
            raise ValueError(f"edges는 (평균, p95, 충돌률) 세 묶음이어야 한다 (받은 값 {edges!r})")
        self.edges: tuple[tuple[float, ...], ...] = tuple(
            _check_edges(name, e) for name, e in zip(("평균 지연", "p95 지연", "충돌률"), edges)
        )
        self.sta_edges = _check_edges("활성 STA 수", sta_edges)
        self.pedca_edges = _check_edges("활성 P-EDCA STA 수", pedca_edges)
        self.ds_edges = _check_edges("DS-CTS 수", ds_edges)
        self.q_init = float(q_init)
        if not math.isfinite(self.q_init):
            raise ValueError(f"q_init={q_init} 는 유한해야 한다")
        #: Q표 {상태: [행동별 Q]}. 상태 = 칸 번호 튜플.
        self.q: dict[tuple[int, ...], list[float]] = {}
        #: 방문 수 {상태: [행동별 갱신 수]} — 평가 모드의 "시도한 행동"과 학습 곡선의 방문 상태 수.
        self.visits: dict[tuple[int, ...], list[int]] = {}
        self.updates = 0

    # ------------------------------------------------------------------
    @property
    def format_id(self) -> str:
        """이 정책의 스냅샷·체크포인트 형식 문자열 — v1 `FORMAT`, v2 `FORMAT_V2`, v3 `FORMAT_V3`."""
        return {"v1": self.FORMAT, "v2": self.FORMAT_V2, "v3": self.FORMAT_V3}[self.feature_set]

    @property
    def bins(self) -> tuple[int, ...]:
        """좌표별 칸 수 (기본 (4, 4, 4), `use_active_sta`면 (4, 4, 4, 4); v2면 뒤에 (4, 4); v3은 `v3_edges` 여섯)."""
        if self.feature_set == "v3":
            return tuple(len(e) + 1 for e in self.v3_edges)
        dims = [len(e) + 1 for e in self.edges]
        if self.use_active_sta:
            dims.append(len(self.sta_edges) + 1)
        if self.feature_set == "v2":
            dims += [len(self.pedca_edges) + 1, len(self.ds_edges) + 1]
        return tuple(dims)

    def state_of(self, features: ObsFeatures | ObsFeaturesV2 | ObsFeaturesV3) -> tuple[int, ...]:
        """특징 → 칸 번호 튜플 (식 12의 이산화; v2면 활성 P-EDCA·DS-CTS 칸이 뒤에 붙는다; v3은 여섯 좌표 전부)."""
        self._check_features(features)
        if self.feature_set == "v3":
            return tuple(bucket(float(value), edges) for value, edges in zip(features, self.v3_edges))
        state = (
            bucket(features.mean_latency_us, self.edges[0]),
            bucket(features.tail_latency_us, self.edges[1]),
            bucket(features.collision_rate, self.edges[2]),
        )
        if self.use_active_sta:
            state += (bucket(features.num_active_sta, self.sta_edges),)
        if self.feature_set == "v2":
            state += (
                bucket(features.num_active_pedca, self.pedca_edges),
                bucket(features.ds_transmitted, self.ds_edges),
            )
        return state

    def _row(self, state: tuple[int, ...]) -> list[float]:
        return self.q.setdefault(state, [self.q_init] * len(self.menu))

    def q_values(self, features: ObsFeatures) -> list[float]:
        """그 상태의 Q (사본). 처음 보는 상태면 전부 `q_init` — 표를 늘리지 않는다."""
        row = self.q.get(self.state_of(features))
        return list(row) if row is not None else [self.q_init] * len(self.menu)

    def states_visited(self) -> int:
        """한 번 이상 갱신된 상태 수."""
        return sum(1 for counts in self.visits.values() if any(counts))

    # ------------------------------------------------------------------
    def _train_choice(self, features: ObsFeatures) -> tuple[int, str]:
        row = self.q_values(features)
        best = max(row)
        ties = [i for i, value in enumerate(row) if value == best]
        if len(ties) == 1:
            return ties[0], "greedy"
        return self.rng.choice(ties), "greedy-tie"

    def _tried_best(self, state: tuple[int, ...]) -> int | None:
        """시도한 행동 중 Q 최대(동률은 낮은 인덱스). 시도한 것이 없으면 None."""
        counts = self.visits.get(state)
        if counts is None or not any(counts):
            return None
        row = self.q[state]
        tried = [i for i, n in enumerate(counts) if n > 0]
        return max(tried, key=lambda i: (row[i], -i))

    def _global_index(self) -> int:
        """방문한 상태들의 평가 모드 선택을 방문 수로 가중한 최빈 행동 (동률은 낮은 인덱스).

        학습이 전혀 없으면 메뉴의 기본 항목(없으면 0).
        """
        weight = [0] * len(self.menu)
        for state, counts in self.visits.items():
            best = self._tried_best(state)
            if best is not None:
                weight[best] += sum(counts)
        if not any(weight):
            default = self.menu.default_index
            return 0 if default is None else default
        top = max(weight)
        return weight.index(top)

    def _eval_choice(self, features: ObsFeatures) -> tuple[int, str]:
        best = self._tried_best(self.state_of(features))
        if best is None:
            return self._global_index(), "unseen"
        return best, "greedy"

    # ------------------------------------------------------------------
    def step_size(self, state: tuple[int, ...], action: int) -> float:
        """(s, a)의 **다음** 갱신에 쓸 α_eff (모듈 독스트링 "학습률 일정") — "const"면 `alpha`, "visit"이면 max(1/n, `alpha`),
        n = 지금까지의 갱신 수 + 1(이번 갱신 포함). 표를 늘리지 않는다(보고·시험용 — `td_update`는 같은 n으로 계산한다)."""
        if self.alpha_schedule == "const":
            return self.alpha
        counts = self.visits.get(state)
        n = (counts[action] if counts is not None else 0) + 1
        return max(1.0 / n, self.alpha)

    def td_update(
        self, state: tuple[int, ...], action: int, reward: float, next_state: tuple[int, ...]
    ) -> float:
        """식 (14) 한 번. TD 오차(갱신 전)를 돌려준다. α는 `alpha_schedule`대로(모듈 독스트링 "학습률 일정")."""
        if not isinstance(action, int) or isinstance(action, bool) or not 0 <= action < len(self.menu):
            raise ValueError(f"행동 인덱스 {action!r} 가 메뉴 범위(0..{len(self.menu) - 1}) 밖이다")
        reward = _check_reward(reward)
        target = reward + self.gamma * max(self._row(next_state))
        row = self._row(state)
        td = target - row[action]
        if self.alpha_schedule == "const":
            row[action] += self.alpha * td
        else:
            # 결정 87: α_eff = max(1/n, α), n = 이번 갱신을 포함한 이 (s, a)의 갱신 수 = 갱신 뒤의 visits[s][a].
            counts = self.visits.get(state)
            n = (counts[action] if counts is not None else 0) + 1
            if n == 1:
                row[action] = target              # α_eff = 1 — q_init의 반올림 잔여 없이 목표 그대로
            elif 1.0 / n >= self.alpha:
                row[action] += td / n             # 표본 평균 점화식 (1/n을 먼저 반올림하지 않는다)
            else:
                row[action] += self.alpha * td    # 하한 α — "const"와 같은 식
        self.visits.setdefault(state, [0] * len(self.menu))[action] += 1
        self.updates += 1
        return td

    def _learn_one(self, transition: Transition) -> None:
        self.td_update(
            self.state_of(transition.features),
            transition.action,
            transition.reward,
            self.state_of(transition.next_features),
        )

    def learn_batch(self, transitions: Iterable[Transition], *, sweeps: int = 1) -> dict:
        """전이들을 **준 순서대로** 식 (14)로 반영한다(`sweeps`번 반복). ε는 건드리지 않는다.

        라운드식 학습의 마스터 갱신이다 — 순서는 호출자가 결정적으로 정한다(워커 번호 → 창 순서).
        """
        if not isinstance(sweeps, int) or isinstance(sweeps, bool) or sweeps < 1:
            raise ValueError(f"sweeps={sweeps!r} 는 1 이상의 int여야 한다")
        transitions = list(transitions)
        tds: list[float] = []
        for _ in range(sweeps):
            for t in transitions:
                tds.append(
                    self.td_update(
                        self.state_of(t.features), t.action, t.reward, self.state_of(t.next_features)
                    )
                )
        return {
            "updates": len(tds),
            "td_abs_mean": (sum(abs(v) for v in tds) / len(tds)) if tds else float("nan"),
            "states_visited": self.states_visited(),
        }

    def greedy_table(self) -> dict[str, str]:
        """방문한 상태마다 평가 모드의 선택(항목 이름) — 사람이 읽는 덤프 (`TabularQPolicy.greedy_table` 대응)."""
        out = {}
        for state in sorted(self.visits):
            best = self._tried_best(state)
            if best is not None:
                out[_state_key(state)] = self.menu.name_of(best)
        return out

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        """JSON 표현 (체크포인트·워커 스냅샷). 상태 키는 `"i,j,k"` 문자열, 정렬된 순서.

        특징 집합은 `feature_set`에 기록한다. v2 경계(`pedca_edges`·`ds_edges`)는 v2일 때만 싣는다 — v1 체크포인트는
        작업 5의 것에 `feature_set: "v1"` 한 키만 더해진다.
        """
        data = {
            "format": self.format_id,
            "algo": self.algo,
            "feature_set": self.feature_set,
            "menu": self.menu.to_dict(),
            "alpha": self.alpha,
            "gamma": self.gamma,
            "epsilon": self.epsilon,
            "epsilon_decay": self.epsilon_decay,
            "epsilon_min": self.epsilon_min,
            "edges": [list(e) for e in self.edges],
            "use_active_sta": self.use_active_sta,
            "sta_edges": list(self.sta_edges),
            "q_init": self.q_init,
            "updates": self.updates,
            "q": {_state_key(s): list(self.q[s]) for s in sorted(self.q)},
            "visits": {_state_key(s): list(self.visits[s]) for s in sorted(self.visits)},
        }
        if self.feature_set == "v2":
            data["pedca_edges"] = list(self.pedca_edges)
            data["ds_edges"] = list(self.ds_edges)
        if self.feature_set == "v3":
            data["v3_edges"] = [list(e) for e in self.v3_edges]
            data["placeholder_constants"] = self.placeholder_constants
        if self.active_pedca != "member":
            # 결정 83 ②의 지원 기준만 싣는다 — 멤버 기준 체크포인트의 모양은 그대로(모듈 독스트링 "활성 P-EDCA 기준").
            data["active_pedca"] = self.active_pedca
        if self.alpha_schedule != "const":
            # 결정 87의 방문 횟수 기반 학습률만 싣는다 — "const" 체크포인트·스냅샷은 바이트 단위로 지금까지와 같다(모듈 독스트링 "학습률 일정").
            data["alpha_schedule"] = self.alpha_schedule
        return data

    snapshot = to_dict

    @classmethod
    def from_dict(
        cls,
        data: Mapping,
        *,
        seed: int | None = None,
        epsilon: float | None = None,
        greedy: bool = False,
        feature_set: str | None = None,
    ) -> "MenuQPolicy":
        """`to_dict`의 역. `epsilon`을 주면 저장된 값 대신 그것(라운드식 학습의 워커).

        `feature_set`을 주면 기록된 특징 집합과 같은지 확인하고 다르면 거부한다(None이면 기록된 것을 따른다).
        `feature_set` 키가 없는 작업 5의 체크포인트는 v1이다.
        """
        fmt = data.get("format")
        formats = (cls.FORMAT, cls.FORMAT_V2, cls.FORMAT_V3)
        if fmt not in formats:
            raise ValueError(f"MenuQPolicy 형식이 아니다: format={fmt!r} (기대 {' / '.join(formats)})")
        recorded = _recorded_feature_set(data, formats.index(fmt) + 1, "TabularQ")
        _match_feature_set(recorded, feature_set, "TabularQ")
        menu = ActionMenu.from_dict(data["menu"])
        policy = cls(
            menu,
            alpha=data["alpha"],
            gamma=data["gamma"],
            epsilon=data["epsilon"] if epsilon is None else epsilon,
            epsilon_decay=data["epsilon_decay"],
            epsilon_min=data["epsilon_min"],
            edges=data["edges"],
            use_active_sta=data["use_active_sta"],
            sta_edges=data["sta_edges"],
            q_init=data["q_init"],
            seed=seed,
            greedy=greedy,
            feature_set=recorded,
            active_pedca=data.get("active_pedca", "member"),
            # 키가 없으면(작업 묶음 3까지의 체크포인트, 또는 "const") α 고정 — 옛 체크포인트는 그대로 돈다(결정 87).
            alpha_schedule=data.get("alpha_schedule", "const"),
            **(
                {"pedca_edges": data["pedca_edges"], "ds_edges": data["ds_edges"]}
                if recorded == "v2" else {}
            ),
            # v3: 기록된 경계 그대로(코드의 자리표시자 값이 바뀌어도 체크포인트는 학습 때의 경계로 돈다).
            **({"v3_edges": data["v3_edges"]} if recorded == "v3" else {}),
        )
        if recorded == "v3":
            policy.placeholder_constants = bool(data.get("placeholder_constants", False))
        k = len(menu)
        dims = len(policy.bins)
        for key, row in data["q"].items():
            if len(row) != k:
                raise ValueError(f"Q표 상태 {key!r}: 행동 수 {len(row)} ≠ 메뉴 {k}")
            values = [float(v) for v in row]
            # td_update는 유한한 보상만 받으므로 저장된 Q는 언제나 유한하다 — NaN·inf는 손상된 파일이다
            # (NaN이 한 칸이라도 있으면 max·비교가 조용히 틀어진다).
            if not all(math.isfinite(v) for v in values):
                raise ValueError(f"Q표 상태 {key!r}: 유한하지 않은 Q값 {row} — 손상된 체크포인트")
            policy.q[_parse_state_key(key, dims)] = values
        for key, row in data["visits"].items():
            if len(row) != k:
                raise ValueError(f"방문 수 상태 {key!r}: 행동 수 {len(row)} ≠ 메뉴 {k}")
            counts = [int(v) for v in row]
            if any(n < 0 for n in counts):
                raise ValueError(f"방문 수 상태 {key!r}: 음수 방문 수 {row} — 손상된 체크포인트")
            state = _parse_state_key(key, dims)
            # td_update는 방문 수를 올리기 전에 Q 행을 만든다 — 방문한 상태에 Q 행이 없으면 평가 모드
            # (`_tried_best`)가 KeyError로 죽는다. 불러올 때 알아본다.
            if any(counts) and state not in policy.q:
                raise ValueError(f"방문 수 상태 {key!r} 가 Q표에 없다 — 손상된 체크포인트")
            policy.visits[state] = counts
        policy.updates = int(data.get("updates", 0))
        return policy

    def save(self, path: str | Path) -> Path:
        """Q표를 JSON으로 쓴다. 부동소수는 repr 왕복이라 `load` 뒤 비트 동일하다."""
        path = Path(path)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        seed: int | None = None,
        epsilon: float | None = None,
        greedy: bool = False,
        feature_set: str | None = None,
    ) -> "MenuQPolicy":
        """`save`의 역. `feature_set`을 주면 기록된 특징 집합과 다를 때 거부한다(`from_dict`)."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set)


# ======================================================================
# 스냅샷·체크포인트 분배
# ======================================================================
def snapshot_feature_set(snapshot: Mapping) -> str:
    """스냅샷의 특징 집합 — TabularQ는 최상위 `feature_set`, DQN은 `config.feature_set`. 키가 없으면 v1(작업 5).

    워커(`menu_train.collect_episode`)가 결정 로그를 전이로 바꿀 때 정책과 같은 특징 집합을 쓰려고 읽는다.
    """
    if not isinstance(snapshot, Mapping):
        raise TypeError(f"스냅샷은 dict여야 한다 (받은 값 {type(snapshot).__name__})")
    config = snapshot.get("config")
    if isinstance(config, Mapping) and "feature_set" in config:
        return check_feature_set(config["feature_set"])
    return check_feature_set(snapshot.get("feature_set", DEFAULT_FEATURE_SET))


def policy_from_snapshot(
    snapshot: Mapping,
    *,
    seed: int | None = None,
    epsilon: float | None = None,
    greedy: bool = False,
    feature_set: str | None = None,
    pure: bool | None = None,
) -> MenuPolicyBase:
    """스냅샷(`policy.snapshot()`) → 새 정책 인스턴스. 형식으로 P3′·P8을 고른다.

    모듈 수준 함수라 `functools.partial(policy_from_snapshot, snap, seed=..., epsilon=...)`이 pickle된다 —
    하네스 `PolicySpec.make`·프로세스 풀 워커에 그대로 쓴다. 부를 때마다 새 인스턴스다(하네스 D6 규칙).
    `feature_set`을 주면 스냅샷의 특징 집합과 다를 때 거부한다.

    `pure`(DQN만): True면 순수 Python 순전파(`menu_pyforward.MenuDQNForwardPolicy` — PyPy 워커, 결정 43 ④), False면 numpy
    `MenuDQNPolicy`, None(기본)이면 numpy가 있을 때 numpy, 없을 때 순수 Python. TabularQ는 원래 순수 Python이라 무관하다.
    """
    fmt = snapshot.get("format") if isinstance(snapshot, Mapping) else None
    if fmt in (MenuQPolicy.FORMAT, MenuQPolicy.FORMAT_V2, MenuQPolicy.FORMAT_V3):
        return MenuQPolicy.from_dict(snapshot, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set)
    if isinstance(fmt, str) and fmt.startswith("menu-dqn/"):
        if pure is None:
            try:
                import numpy  # noqa: F401
            except ImportError:
                pure = True
        if pure:
            from .menu_pyforward import MenuDQNForwardPolicy

            return MenuDQNForwardPolicy(snapshot, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set)
        from .menu_dqn import MenuDQNPolicy  # numpy — 쓸 때만 import

        return MenuDQNPolicy.from_snapshot(
            snapshot, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set
        )
    raise ValueError(f"알 수 없는 메뉴 정책 스냅샷 형식: {fmt!r}")


def load_menu_policy(
    path: str | Path,
    *,
    seed: int | None = None,
    epsilon: float | None = None,
    greedy: bool = False,
    feature_set: str | None = None,
    active_pedca: str | None = None,
) -> MenuPolicyBase:
    """체크포인트 파일 → 정책. `.json` = P3′(`MenuQPolicy`), `.npz` = P8(`MenuDQNPolicy`).

    `feature_set`("v1"/"v2")을 주면 체크포인트에 기록된 특징 집합과 다를 때 거부한다(None = 기록된 것을 따른다).
    `active_pedca`("member"/"capable", 결정 83 ②)를 주면 기록된 활성 P-EDCA 기준(키가 없으면 "member")과 다를 때 거부한다.
    """
    path = Path(path)
    if path.suffix == ".json":
        policy = MenuQPolicy.load(path, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set)
    elif path.suffix == ".npz":
        from .menu_dqn import MenuDQNPolicy

        policy = MenuDQNPolicy.load(path, seed=seed, epsilon=epsilon, greedy=greedy, feature_set=feature_set)
    else:
        raise ValueError(f"체크포인트 확장자는 .json(TabularQ) 또는 .npz(DQN)이어야 한다 (받은 값 {path})")
    if active_pedca is not None and policy.active_pedca != check_active_pedca(active_pedca):
        raise ValueError(
            f"{path}: 체크포인트의 활성 P-EDCA 기준 {policy.active_pedca!r} ≠ 요청 {active_pedca!r} (결정 83 ②) — 다른 기준의 관측으로 "
            "그 Q표·망을 돌리면 끔 상태가 다른 칸으로 간다"
        )
    return policy
