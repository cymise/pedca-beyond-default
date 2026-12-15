"""하네스 기준 정책 — P0 기본값, P1 정적 파라미터, P2 예약(구간) 파라미터.

계약은 기존 `agent.policies.Policy` 그대로 `select(obs) -> 행동`이고, 하나만 넓힌다:
**`None`은 "이번 창은 아무것도 바꾸지 않는다"**다. `PedcaEnv.step`은 None을 받지
않으므로(`Action.from_any(None)`이 ValueError) 하네스가 env에 넘기기 전에 no-op으로
번역한다 (`runner._noop()` = 빈 dict `{}`).

기존 정책(`StaticPolicy`, `ThresholdPolicy`, `TabularQPolicy`)은 어댑터
없이 그대로 꽂힌다 — None을 내지 않을 뿐 같은 계약이다.

## 근거 문자열 — `last_rationale` (느슨한 규약)

정책이 `last_rationale` 속성을 두면 하네스가 매 결정 직후 읽어 결정 로그에 싣는다.
**select마다 갱신할 것**(근거가 없으면 None) — 한 번 쓰고 두면 그 뒤 모든 창에 같은
문자열이 찍힌다. 이 속성 대신 `decisions[-1].reason`을 두는 정책이면,
하네스가 그쪽을 따로 읽는다 (`runner._policy_trace`). 같은 규약으로 `last_prompt`(이번
결정의 프롬프트 원문)를 두면 결정 로그의 `policy_trace["prompt"]`에 실린다.

## 첫 창의 한계

env는 `reset()`에서 첫 창 `[0, window_us)`를 **기본값으로** 돌린 뒤 첫 관측을 준다.
그래서 이 모듈의 어떤 정책도 첫 창에는 손댈 수 없다 — P1의 "고정"은 두 번째 창부터의
고정이다. 첫 창을 비교에서 빼려면 KPI 구간을 첫 창 뒤부터 잡을 것
(`spec.s1_intel(warmup_windows=1)`).
"""

from __future__ import annotations

from typing import Iterable

from ..agent.types import Observation, ParamAction

__all__ = [
    "DefaultPolicy",
    "FixedParamsPolicy",
    "ScheduledParamsPolicy",
    "merge_param_actions",
]


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _checked_param_action(action, where: str) -> ParamAction:
    """ParamAction인지, 구조가 맞는지(키·타입) 미리 본다.

    표준 범위 판정은 여기서 하지 않는다 — 그것은 env의 `enforce_standard_actions`가
    적용 시점에 한다. 정책 생성 시점에 막으면 "표준 밖 행동이 거부로 기록되는가"를
    실험할 수 없다.
    """
    if not isinstance(action, ParamAction):
        raise TypeError(f"{where}: ParamAction이어야 한다 (받은 값 {action!r})")
    # 키·타입 오류와, dsr_min·CWds를 한 행동에 함께 준 경우의 dsr_min 성립 조건(결정 33)만 ValueError
    action.validate(strict=False)
    return action


def merge_param_actions(actions: Iterable[ParamAction]) -> ParamAction:
    """여러 ParamAction을 순서대로 겹친다. 같은 필드는 **뒤의 것**이 이긴다.

    `pedca`는 필드 단위, `edca`는 (필드, AC) 단위로 덮는다. `pedca_enabled`는 None이
    아닌 마지막 값이다. 빈 입력은 빈 ParamAction이다.
    """
    pedca: dict = {}
    edca: dict = {}
    enabled = None
    for action in actions:
        pedca.update(action.pedca)
        for name, table in action.edca.items():
            edca.setdefault(name, {}).update(table)
        if action.pedca_enabled is not None:
            enabled = action.pedca_enabled
    return ParamAction(pedca=pedca, edca=edca, pedca_enabled=enabled)


class DefaultPolicy:
    """**P0** — 아무것도 바꾸지 않는다. 시나리오의 기본 설정이 끝까지 간다.

    하네스의 지문 보존 기준선이다: P0 에피소드는 같은 `SimConfig`의 `Simulator.run()`과
    per-STA 통계·RNG 스트림 상태까지 비트 동일하다 (tests/test_harness_runner.py).
    """

    def __init__(self) -> None:
        self.last_rationale: str | None = None

    def select(self, obs: Observation) -> None:
        return None


class FixedParamsPolicy:
    """**P1** — 정적 파라미터. 첫 결정에 한 번 적용하고 그 뒤로는 None.

    정적 오라클 그리드(DESIGN-agent-policy §6 0단)의 한 칸이다. 첫 결정은 첫 창이 끝난
    뒤라 **두 번째 창부터** 적용된다 (모듈 독스트링 "첫 창의 한계").

    적용이 거부되면(표준 밖 값 + `enforce_standard_actions=True`) 다시 시도하지 않는다 —
    같은 행동은 다음 창에도 거부된다. 거부는 결정 로그와 `rejections` KPI에 남는다.
    """

    def __init__(self, action: ParamAction) -> None:
        self.action = _checked_param_action(action, "FixedParamsPolicy")
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs: Observation) -> ParamAction | None:
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        self.last_rationale = "고정 파라미터 — 첫 결정에 한 번 적용"
        return self.action


class ScheduledParamsPolicy:
    """**P2** — 예약된 시각에 파라미터를 바꾼다 (구간 오라클용).

    `schedule = [(at_us, ParamAction), ...]`. 각 항목은 **창 경계 시각이 at_us 이상이
    되는 첫 창**에 적용된다. 창 경계 시각은 관측의 `time_us`다 — 결정 직전 창이 끝난
    시각이 곧 이번 행동이 다스리는 창의 시작이다.

    - 같은 창 경계에서 여러 항목이 한꺼번에 도래하면 **예약 순서대로 겹쳐 하나로**
      적용한다 (`merge_param_actions` — 뒤의 것이 이긴다).
    - 항목은 at_us 기준으로 안정 정렬한다(같은 시각이면 준 순서).
    - at_us = 0 이어도 첫 창에는 못 들어간다 — 첫 결정(= 첫 창 경계)에 적용된다.
    """

    def __init__(self, schedule: Iterable[tuple[int, ParamAction]]) -> None:
        entries: list[tuple[int, ParamAction]] = []
        for i, item in enumerate(schedule):
            try:
                at_us, action = item
            except (TypeError, ValueError):
                raise TypeError(
                    f"ScheduledParamsPolicy: 항목 {i}는 (at_us, ParamAction) 쌍이어야 한다 "
                    f"(받은 값 {item!r})"
                ) from None
            if not _is_int(at_us) or at_us < 0:
                raise ValueError(
                    f"ScheduledParamsPolicy: 항목 {i}의 at_us={at_us!r} 는 0 이상의 int여야 한다"
                )
            entries.append(
                (at_us, _checked_param_action(action, f"ScheduledParamsPolicy 항목 {i}"))
            )
        if not entries:
            raise ValueError("ScheduledParamsPolicy: 예약이 하나도 없다 (P0을 쓸 것)")
        # sorted는 안정 정렬이다 — 같은 시각의 항목은 준 순서를 지킨다.
        self.schedule: tuple[tuple[int, ParamAction], ...] = tuple(
            sorted(entries, key=lambda entry: entry[0])
        )
        self._next = 0
        self.last_rationale: str | None = None

    def select(self, obs: Observation) -> ParamAction | None:
        boundary = obs.time_us
        due: list[tuple[int, ParamAction]] = []
        while self._next < len(self.schedule) and self.schedule[self._next][0] <= boundary:
            due.append(self.schedule[self._next])
            self._next += 1
        if not due:
            self.last_rationale = None
            return None
        at_list = ", ".join(str(at) for at, _ in due)
        self.last_rationale = f"예약 적용 at_us=[{at_list}] (창 경계 {boundary} us)"
        if len(due) == 1:
            return due[0][1]
        return merge_param_actions(action for _, action in due)
