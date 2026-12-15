"""평가 하네스 러너 — 에피소드 하나(`run_episode`)와 행렬(`run_matrix`).

## 루프

    config = scenario.build(seed)
    scenario.check_config(config, seed)   # seed + 구간 경계 + env가 설정을 다시 쓰지 않는가 (D1)
    env = PedcaEnv(config, window_us=scenario.window_us,
                   enforce_standard_actions=policy_spec.enforce_standard_actions,
                   **scenario.env_kwargs())   # env 선택지(결정 38·36·34·35·54) — 없으면 빈 dict
    obs = env.reset(seed)                 # 첫 창 [0, window_us)은 기본값으로 돈다 (관측 창이 있으면 [0, 관측 창))
    while 시계 < 에피소드 끝:
        action = policy.select(obs)       # 벽시계로 잰다 (decision_ms)
        env.step(no-op if action is None else action)   # 거부되면 no-op으로 그 창을 돈다
        (learn이면) policy.update(reward, obs')
        창 경계 스냅샷 -> 그 창의 VO 표본·카운터 증분

**시뮬레이터는 건드리지 않는다.** 표본·카운터는 `PedcaEnv._observe`가 읽는 것과 같은
원천(STA의 추가 전용 리스트 `edcafs[ac].tx_success` 등)을 창 경계에서 **길이 차분**으로
자른 것이다. 읽기만 하므로 P0 에피소드는 같은 `SimConfig`의 `Simulator.run()`과 비트
동일하다 (tests/test_harness_runner.py). 전제는 env가 설정을 다시 쓰지 않는 것이다 —
`PedcaEnv.reset()`은 `agile_mode`를 OFF로 강제하고 BSS 사본의 AIFSN을 AGILE 표 값으로
되돌리므로, 그런 설정(축약형 AGILE HIGH/LOW, 만든 뒤 AIFSN을 고친 명시형)은
`ScenarioSpec.check_config`가 거부한다.

## None = no-op의 번역

`PedcaEnv.step(None)`은 ValueError다(`Action.from_any(None)`). 그래서 None은 env에
**빈 dict `{}`**로 넘긴다 — env 독스트링상 "③ BSS별 형태의 빈 dict = 아무것도 적용하지
않음"이고, 코드 경로가 시뮬레이터에 한 번도 닿지 않는다(`_apply_action`의 루프가 비어
있다). 빈 `ParamAction()`도 결과는 같지만(테스트가 확인한다) 그쪽은 `apply_params` →
전 STA `reload_edca_params()`를 거친다 — 닿지 않는 쪽을 골랐다.

## 거부

env가 행동을 적용하다 `ValueError`(및 `TypeError`·`KeyError`·`IndexError`)를 던지면
**그 창이 돌기 전에** 던진 것이므로(검사가 적용보다 먼저다 — env의 all-or-nothing),
사유를 기록하고 같은 창을 no-op으로 돈다. 정책 버그를 숨기지 않도록 거부 수가
KPI(`rejections`)다. 시계가 이미 움직였는데 예외가 났다면 거부가 아니라 실행 오류이므로
그대로 다시 던진다. 정책의 `select` 자체가 던진 예외도 그대로 올라간다.

## 결정 로그 스키마 (창마다 레코드 하나)

| 키 | 뜻 |
|---|---|
| `window`, `start_us`, `end_us` | 창 번호(0부터)와 구간 `[start_us, end_us)` |
| `decided` | 이 창 앞에 정책 결정이 있었나. 창 0은 False(기본값으로 돈다) |
| `obs` | 결정의 **입력** = 직전 창의 `Observation.to_dict()` (창 0은 null) |
| `action` | 정책이 낸 행동 (`describe_action`, None이면 null) |
| `applied` | 시뮬레이터에 실제로 적용됐나 |
| `rejection` | 거부 사유 `"ValueError: ..."` 또는 null |
| `decision_ms` | `select`의 벽시계 (ms) |
| `rationale` | 정책이 준 근거 (`last_rationale` 또는 LLM `decisions[-1].reason`) |
| `policy_trace` | LLM 결정 기록(raw·fallback·error·prompt_version), 프롬프트 원문(`prompts` 리스트 또는 `last_prompt`) |
| `prompt_version` | 정책의 `prompt_version` 속성 (없으면 null) |
| `reward` | 이 창의 env 보상 (`RewardWeights` — 평가 지표가 아니다) |
| `info` | `StepResult.info` 그대로 — 적용된 `bss_params`·`sta_params`·경계 |
| `window_kpi` | 이 창 하나의 KPI (`compute_kpi`). VO 모집단 = 그 창을 덮는 **첫 구간**(선언 순서)의 `kpi_sta_ids`, 덮는 구간이 없거나(warm-up) 그 값이 None이면 VO STA 전원 — S2처럼 구간마다 활성 VO가 다르면 쉬는 STA 때문에 창마다 NaN이 되지 않게(작업 2) |

입력 관측과 행동을 **같은 줄**에 둔 것은 (관측 → 행동) 쌍을 줄 단위로 뽑을 때
한 칸 밀리는 실수를 막기 위해서다 — 결과(그 행동이 다스린 창)는 `reward`·`window_kpi`.
"""

from __future__ import annotations

import copy
import csv
import json
import pickle
import time
import weakref
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from ..agent.env import PedcaEnv
from ..agent.types import Action, ActionBounds, ParamAction
from ..config import SimConfig
from ..runner import default_jobs
from .kpi import Counters, Roles, compute_kpi, result_fingerprint, vo_samples_from_result
from .result import (
    EPISODE_COLUMNS,
    PHASE_COLUMNS,
    EpisodeResult,
    decision_log_name,
    episode_record,
    episode_row,
    jsonable,
    phase_rows,
    write_decision_log,
)
from .spec import PhaseSpec, PolicySpec, ScenarioSpec

__all__ = [
    "EpisodeResult",
    "describe_action",
    "run_episode",
    "run_matrix",
]

#: 거부로 기록할 예외. env 검사가 던지는 것은 ValueError이고, 형식이 틀린 행동이
#: 검사 전에 터지는 경로(`Action.from_any`의 정수 인덱스 등)를 위해 셋을 더 받는다.
#: **시계가 움직이지 않았을 때만** 거부로 본다 (모듈 독스트링).
_REJECTABLE = (ValueError, TypeError, KeyError, IndexError)

#: 결정 로그 `policy_trace`로 옮길 LLM 결정 기록의 필드 (`decisions` 리스트를 두는 정책의 결정 항목).
_LLM_TRACE_FIELDS = ("reason", "raw", "fallback_used", "error", "prompt_version")

#: 정책이 들고 있으면 `policy_meta`에 싣는 호출 설정 (프롬프트 기반 정책의 속성 이름).
#: 프롬프트 원문 재구성의 재료다 — 사용자 프롬프트는 결정 로그의 `obs`와
#: `allowed_actions`로 다시 만들 수 있고, 시스템 프롬프트는 여기.
_POLICY_META_FIELDS = (
    "model", "effort", "max_tokens", "system_prompt", "allowed_actions", "actions",
)


def _noop() -> dict:
    """env의 no-op 행동 — 빈 dict (모듈 독스트링 "None = no-op의 번역")."""
    return {}


#: 프로세스 풀 워커가 이번 행렬에서 `make()`로 받은 정책 객체의 등록부 (`_register_policy`).
#: 워커 프로세스는 `run_matrix` 한 번의 풀과 함께 생기고 사라지므로 이 dict의 수명이 곧
#: 행렬 하나다. **메인 프로세스는 이것을 쓰지 않는다**(행렬마다 지역 등록부를 만든다) —
#: fork로 뜬 워커도 빈 상태로 출발하게.
_WORKER_POLICIES: dict = {}


def _seen_before(seen: dict, policy) -> bool:
    """등록부에 **이 객체**가 이미 있는가. 없으면 올리고 False.

    키는 `id()`지만 값은 **약한 참조**다. 죽은 정책의 id를 새 정책이 물려받는 것
    (CPython에서 흔하다)을 같은 객체로 잘못 보지 않기 위해서다 — 죽은 참조는 `None`을
    돌려주므로 같은 객체일 수 없다. 등록부가 정책을 살려 두지도 않는다(무거운 정책의
    메모리). 약한 참조를 못 거는 객체(`__slots__` 등)는 강한 참조로 붙든다 — 그러면 id가
    재사용되지 않는다.
    """
    key = id(policy)
    held = seen.get(key)
    if held is not None:
        prior = held() if isinstance(held, weakref.ref) else held
        if prior is policy:
            return True
    try:
        seen[key] = weakref.ref(policy)
    except TypeError:
        seen[key] = policy
    return False


def _register_policy(seen: dict, policy, spec_name: str) -> None:
    """`make()`가 돌려준 정책 객체를 등록부에 올린다. 이미 있는 객체면 ValueError (D6).

    같은 객체가 두 에피소드에 쓰이면 학습 상태·발행 여부(P1의 `_issued`)가 에피소드를
    넘는다 — workers=1에서는 두 번째 에피소드부터 P1이 적용되지 않고, 프로세스 풀에서는
    pickle 사본이라 적용되어 **결과가 workers 수에 따라 달라진다.**
    """
    if _seen_before(seen, policy):
        raise ValueError(
            f"정책 {spec_name!r}: make()가 이 행렬에서 이미 쓴 정책 객체를 다시 "
            "돌려줬다 — 에피소드마다 새 인스턴스여야 한다(학습 상태·발행 여부가 "
            "에피소드를 넘으면 seed 간 독립이 깨지고, 결과가 workers 수에 따라 "
            "달라진다). make에는 클래스나 functools.partial(클래스, ...)을 줄 것."
        )


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# ======================================================================
# 행동 기술 — 로그용, 절대 예외를 던지지 않는다
# ======================================================================
def _param_dict(value) -> dict:
    if isinstance(value, ParamAction):
        return jsonable(value.to_dict())
    return {"repr": repr(value)}


def describe_action(action) -> dict | None:
    """정책이 낸 행동을 로그용 dict로. None은 None(= 변경 없음).

    `kind`: `enum`(AGILE 3값) / `param`(ParamAction, 전 BSS) / `per_bss`({bss_id: ...}) /
    `scoped`({"bss"/"sta"/"bounds"}) / `raw`(그 밖 — env가 받을지는 env가 정한다).
    """
    try:
        if action is None:
            return None
        if isinstance(action, Action):
            return {"kind": "enum", "value": action.value}
        if isinstance(action, ParamAction):
            return {"kind": "param", **jsonable(action.to_dict())}
        if isinstance(action, dict):
            if action and all(key in ("bss", "sta", "bounds", "all", "ap", "pedca_members") for key in action):
                out: dict = {"kind": "scoped"}
                for scope in ("bss", "sta"):
                    if scope in action:
                        table = action[scope] or {}
                        out[scope] = (
                            {str(k): _param_dict(v) for k, v in table.items()}
                            if hasattr(table, "items")
                            else {"repr": repr(table)}
                        )
                # env ⑥(결정 60): "all" = 전 BSS, "ap" = 모든 AP — 행동 하나씩이라 그대로 싣는다.
                for scope in ("all", "ap"):
                    if scope in action:
                        value = action[scope]
                        out[scope] = None if value is None else _param_dict(value)
                # env ⑦(결정 83): BSS의 P-EDCA 끔·복원 — 값은 문자열("off"·"original")이라 그대로 싣는다(키가 있을 때만).
                if "pedca_members" in action:
                    value = action["pedca_members"]
                    out["pedca_members"] = value if isinstance(value, str) else {"repr": repr(value)}
                if "bounds" in action:
                    bounds = action["bounds"]
                    out["bounds"] = (
                        bounds.to_dict() if isinstance(bounds, ActionBounds)
                        else None if bounds is None
                        else {"repr": repr(bounds)}
                    )
                return jsonable(out)
            return {
                "kind": "per_bss",
                "bss": {str(k): _param_dict(v) for k, v in action.items()},
            }
        return {"kind": "raw", "repr": repr(action)}
    except Exception:  # 로그가 실행을 멈추게 하지 않는다
        return {"kind": "raw", "repr": repr(action)}


# ======================================================================
# 정책 근거 — 느슨한 규약 (harness/policies.py 독스트링)
# ======================================================================
def _trace_marks(policy) -> dict:
    """select 직전, 정책이 들고 있는 기록 리스트의 길이."""
    marks = {}
    for name in ("decisions", "prompts"):
        value = getattr(policy, name, None)
        marks[name] = len(value) if isinstance(value, list) else None
    return marks


def _policy_trace(policy, marks: dict) -> tuple[str | None, dict | None]:
    """select 직후 근거 문자열과 LLM 기록을 읽는다.

    - `last_rationale` 속성이 있으면 그것.
    - `decisions` 리스트(프롬프트 기반 정책)가 이번 select에서 늘었으면 그 마지막 항목의 필드를
      `policy_trace`로, `reason`을 근거로(위가 없을 때).
    - 프롬프트 원문: `prompts` 리스트가 늘었으면 그 마지막 항목, 아니면
      `last_prompt` 문자열 속성(느슨한 규약 — select마다 갱신할 것)을 `policy_trace["prompt"]`로.
    """
    rationale = getattr(policy, "last_rationale", None)
    trace: dict | None = None

    decisions = getattr(policy, "decisions", None)
    if (
        isinstance(decisions, list)
        and marks.get("decisions") is not None
        and len(decisions) > marks["decisions"]
    ):
        last = decisions[-1]
        trace = {name: jsonable(getattr(last, name, None)) for name in _LLM_TRACE_FIELDS}
        trace["action"] = jsonable(getattr(last, "action", None))
        if rationale is None:
            rationale = getattr(last, "reason", None)

    prompts = getattr(policy, "prompts", None)
    last_prompt = getattr(policy, "last_prompt", None)
    if (
        isinstance(prompts, list)
        and marks.get("prompts") is not None
        and len(prompts) > marks["prompts"]
    ):
        trace = dict(trace or {})
        trace["prompt"] = jsonable(prompts[-1])
    elif isinstance(last_prompt, str):
        trace = dict(trace or {})
        trace["prompt"] = last_prompt

    if rationale is not None and not isinstance(rationale, str):
        rationale = str(rationale)
    return rationale, trace


# ======================================================================
# 창 경계 포착
# ======================================================================
@dataclass
class _Window:
    """창 하나의 포착 결과."""

    index: int
    start_us: int
    end_us: int
    vo_samples: dict  # {sta_id: [AC_VO 지연 us]} — 표본 없는 STA는 없다
    counters: Counters  # 이 창의 증분


class _WindowRecorder:
    """창 경계에서 누적 카운터를 찍고 직전 경계와의 차분을 창 하나로 만든다.

    출발점은 **t=0의 누적값 = 전부 0**이다. `env.reset()`이 시뮬레이터를 만들자마자 첫
    창을 돌리므로 그 전에 찍을 수는 없지만, 막 만들어진 시뮬레이터의 리스트·카운터는
    정의상 비어 있다 (합이 `collect()`와 같다는 테스트가 이것을 함께 고정한다).
    """

    def __init__(self, sim) -> None:
        self._sim = sim
        self._last = Counters.zero_like(Counters.snapshot(sim))
        self._last_clock = 0
        self.windows: list[_Window] = []

    def close(self) -> _Window:
        sim = self._sim
        now = Counters.snapshot(sim)
        samples: dict[int, list[int]] = {}
        for sta in sim.stations:
            start = self._last.success.get((sta.id, "VO"), 0)
            new_frames = sta.edcafs["VO"].tx_success[start:]
            if new_frames:
                # `PedcaEnv._observe`·`Simulator.collect`와 같은 정의: end - enqueue.
                samples[sta.id] = [f.end_time - f.enqueue_time for f in new_frames]
        window = _Window(
            index=len(self.windows),
            start_us=self._last_clock,
            end_us=sim.clock,
            vo_samples=samples,
            counters=now.minus(self._last),
        )
        self.windows.append(window)
        self._last = now
        self._last_clock = sim.clock
        return window


def _phase_windows(phase: PhaseSpec, windows: list[_Window]) -> list[_Window]:
    return [w for w in windows if phase.covers(w.start_us, w.end_us)]


def _window_population(scenario: ScenarioSpec, window: _Window) -> tuple[int, ...] | None:
    """창 KPI(`window_kpi`)의 VO 모집단 — 그 창을 덮는 **첫 구간**(선언 순서)의 `kpi_sta_ids`.

    덮는 구간이 없으면(warm-up 창) None = VO STA 전원. S1처럼 구간 모집단이 None이면 언제나
    VO 전원이라 작업 2 전과 같다. S2(구간마다 활성 VO가 다름)에서 VO 전원을 모집단으로 두면
    쉬는 STA의 표본이 0개라 8대 구간의 창 KPI가 전부 NaN이 된다(`worst_sta_percentile`의
    "측정 없음" 규약) — 그래서 그 구간이 선언한 모집단을 따른다.
    """
    for phase in scenario.phases:
        if phase.covers(window.start_us, window.end_us):
            return phase.kpi_sta_ids
    return None


def _merge_samples(windows: Iterable[_Window]) -> dict[int, list[int]]:
    """창들의 표본을 STA별로 이어 붙인다 (창 순서 = 시간 순서)."""
    merged: dict[int, list[int]] = {}
    for window in windows:
        for sta_id, samples in window.vo_samples.items():
            merged.setdefault(sta_id, []).extend(samples)
    return merged


def _check_populations(scenario: ScenarioSpec, roles: Roles) -> None:
    """구간 모집단(`kpi_sta_ids`)이 이 망의 VO STA인가. 아니면 ValueError."""
    known = set(roles.vo_ids)
    for phase in scenario.phases:
        if phase.kpi_sta_ids is None:
            continue
        unknown = [i for i in phase.kpi_sta_ids if i not in known]
        if unknown:
            raise ValueError(
                f"시나리오 {scenario.name!r} 구간 {phase.label!r}: kpi_sta_ids {unknown} 는 "
                f"이 망의 VO STA가 아니다 (VO STA: {list(roles.vo_ids)})"
            )


# ======================================================================
# 에피소드 하나
# ======================================================================
def run_episode(
    scenario: ScenarioSpec,
    policy_spec: PolicySpec,
    seed: int,
    *,
    keep_run_result: bool = False,
    inspect: Callable[[PedcaEnv, object], None] | None = None,
    seen_policies: dict | None = None,
) -> EpisodeResult:
    """(시나리오, 정책, seed) 한 점을 돌린다.

    Args:
        scenario: `ScenarioSpec`. `build(seed)`로 설정을 새로 만든다.
        policy_spec: `PolicySpec`. `make()`로 정책을 새로 만든다 (에피소드 격리).
        seed: master seed. `build(seed)`와 `env.reset(seed)` 둘 다에 쓴다.
        keep_run_result: True면 최종 `RunResult`를 결과에 싣는다 (무겁다).
        inspect: 디버그 훅. 에피소드가 끝난 뒤 `inspect(env, policy)`로 부른다 —
            시뮬레이터 내부 상태(RNG 스트림 등)를 들여다보는 테스트용. 결과에는 영향이 없다.
        seen_policies: 정책 객체 등록부(`run_matrix`가 행렬마다 준다). 주면 `make()`가
            이미 등록된 객체를 돌려줄 때 ValueError다 — 에피소드 사이의 인스턴스 공유(D6).
            None이면 검사하지 않는다(에피소드 하나는 자기 자신과 공유할 수 없다).

    Returns:
        `EpisodeResult`.

    Raises:
        ValueError: 구간 경계가 창 경계에 맞지 않을 때, env가 설정을 다시 쓸 때(축약형
            AGILE HIGH/LOW 등 — `ScenarioSpec.check_config`), 정책 객체가 공유될 때.
        TypeError: 스펙·정책·설정의 형이 틀렸을 때.
    """
    if not isinstance(scenario, ScenarioSpec):
        raise TypeError(f"scenario는 ScenarioSpec이어야 한다 (받은 값 {scenario!r})")
    if not isinstance(policy_spec, PolicySpec):
        raise TypeError(f"policy_spec은 PolicySpec이어야 한다 (받은 값 {policy_spec!r})")
    if not _is_int(seed):
        raise TypeError(f"seed는 int여야 한다 (받은 값 {seed!r})")

    started = time.perf_counter()
    config = scenario.build(seed)
    if not isinstance(config, SimConfig):
        raise TypeError(
            f"시나리오 {scenario.name!r}: build(seed)가 SimConfig가 아닌 {config!r} 를 돌려줬다"
        )
    episode_us = config.sim_time
    # seed + 구간 경계 + env가 설정을 다시 쓰지 않는가 (D1 — P0 = Simulator.run()의 전제).
    scenario.check_config(config, seed)

    env = PedcaEnv(
        config,
        window_us=scenario.window_us,
        enforce_standard_actions=policy_spec.enforce_standard_actions,
        # 시나리오의 env 선택지(결정 38 미끄럼 창·관측 v3·보상 v2). 없거나 기본값이면 빈 dict — 지금까지와 같은 env.
        **scenario.env_kwargs(),
    )
    policy = policy_spec.make()
    if not callable(getattr(policy, "select", None)):
        raise TypeError(
            f"정책 {policy_spec.name!r}: make()가 select(obs)가 없는 {policy!r} 를 돌려줬다"
        )
    if seen_policies is not None:
        _register_policy(seen_policies, policy, policy_spec.name)
    learn = policy_spec.learn and callable(getattr(policy, "update", None))
    prompt_version = getattr(policy, "prompt_version", None)

    obs = env.reset(seed)
    sim = env.sim
    # 첫 창이 끝났지만 아직 어떤 행동도 적용되지 않은 시점 = 시나리오의 설정 그대로.
    summary = copy.deepcopy(sim.config_summary())
    roles = Roles.from_stations(sim.stations)
    _check_populations(scenario, roles)

    recorder = _WindowRecorder(sim)
    first = recorder.close()
    records: list[dict] = [
        {
            "window": first.index,
            "start_us": first.start_us,
            "end_us": first.end_us,
            "decided": False,
            "obs": None,
            "action": None,
            "applied": False,
            "rejection": None,
            "decision_ms": None,
            "rationale": None,
            "policy_trace": None,
            "prompt_version": jsonable(prompt_version),
            "reward": None,
            "info": None,
        }
    ]

    while sim.clock < episode_us:
        decision_clock = sim.clock
        marks = _trace_marks(policy)
        t0 = time.perf_counter()
        action = policy.select(obs)
        decision_ms = (time.perf_counter() - t0) * 1e3
        rationale, trace = _policy_trace(policy, marks)

        rejection = None
        try:
            result = env.step(_noop() if action is None else action)
        except _REJECTABLE as exc:
            if sim.clock != decision_clock:
                raise  # 창이 이미 돌았다 = 거부가 아니라 실행 오류
            rejection = f"{type(exc).__name__}: {exc}"
            result = env.step(_noop())

        if learn:
            policy.update(result.reward, result.observation)

        window = recorder.close()
        records.append(
            {
                "window": window.index,
                "start_us": window.start_us,
                "end_us": window.end_us,
                "decided": True,
                "obs": jsonable(obs.to_dict()),
                "action": describe_action(action),
                "applied": action is not None and rejection is None,
                "rejection": rejection,
                "decision_ms": decision_ms,
                "rationale": rationale,
                "policy_trace": trace,
                "prompt_version": jsonable(prompt_version),
                "reward": jsonable(result.reward),
                "info": jsonable(result.info),
            }
        )
        obs = result.observation

    # ---- KPI ----
    run_result = sim.collect()
    episode_counters = Counters.from_run_result(run_result)
    roles = roles.with_be_check(episode_counters)
    windows = recorder.windows

    for record, window in zip(records, windows):
        record["window_kpi"] = jsonable(
            compute_kpi(
                window.vo_samples, window.counters, roles,
                _window_population(scenario, window), [record],
            )
        )

    kpi = compute_kpi(
        vo_samples_from_result(run_result), episode_counters, roles, None, records
    )
    phase_kpi = {}
    phases = []
    for phase in scenario.phases:
        covered = _phase_windows(phase, windows)
        phase_kpi[phase.label] = compute_kpi(
            _merge_samples(covered),
            Counters.total(w.counters for w in covered),
            roles,
            phase.kpi_sta_ids,
            [records[w.index] for w in covered],
        )
        phases.append({**phase.to_dict(), "num_windows": len(covered)})

    wall_s = time.perf_counter() - started
    if inspect is not None:
        inspect(env, policy)

    return EpisodeResult(
        scenario=scenario.name,
        policy=policy_spec.name,
        seed=seed,
        window_us=scenario.window_us,
        episode_us=episode_us,
        kpi=kpi,
        phase_kpi=phase_kpi,
        decisions=records,
        config_summary=summary,
        wall_s=wall_s,
        num_windows=len(windows),
        fingerprint=result_fingerprint(run_result),
        phases=phases,
        policy_meta=_policy_meta(policy, policy_spec, prompt_version),
        window_vo_samples=[w.vo_samples for w in windows],
        final_obs=jsonable(obs.to_dict()),
        run_result=run_result if keep_run_result else None,
        env_options=scenario.env_options_dict(),
    )


def _policy_meta(policy, policy_spec: PolicySpec, prompt_version) -> dict:
    """정책 스펙의 스위치 + 정책이 들고 있는 호출 설정(`_POLICY_META_FIELDS`)."""
    meta = {
        "policy_class": type(policy).__qualname__,
        "enforce_standard_actions": policy_spec.enforce_standard_actions,
        "sequential": policy_spec.sequential,
        "learn": policy_spec.learn,
        "prompt_version": jsonable(prompt_version),
    }
    for name in _POLICY_META_FIELDS:
        value = getattr(policy, name, None)
        if isinstance(value, (str, int, float, tuple, list)) and not isinstance(value, bool):
            meta[name] = jsonable(value)
    return meta


def _episode_task(args: tuple) -> EpisodeResult:
    """프로세스 풀 워커. spawn에서 pickle되려면 모듈 최상위에 있어야 한다.

    정책 등록부는 이 워커 프로세스의 `_WORKER_POLICIES`다 — 한 워커가 여러 에피소드를
    돌 때 그 사이의 인스턴스 공유를 잡는다(D6).
    """
    scenario, policy_spec, seed, keep_run_result = args
    return run_episode(
        scenario, policy_spec, seed,
        keep_run_result=keep_run_result, seen_policies=_WORKER_POLICIES,
    )


# ======================================================================
# 결과 파일
# ======================================================================
def _write_jsonl(path: Path, records: Iterable[dict], mode: str) -> None:
    with path.open(mode, encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, allow_nan=False))
            f.write("\n")


def _write_csv(path: Path, columns: tuple[str, ...], rows: Iterable[dict], mode: str) -> None:
    with path.open(mode, newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        if mode == "w":
            writer.writeheader()
        writer.writerows(rows)


class _ResultWriter:
    """`out_dir`의 `episodes.csv`·`phases.csv`·`episodes.jsonl`·`decisions/*.jsonl`.

    에피소드가 끝날 때마다 **바로 한 행씩 덧붙인다** — 몇 시간짜리 행렬이 중간에 죽어도
    끝난 에피소드는 남는다. 다 끝나면 에피소드 파일 셋(CSV 둘·JSONL 하나)을 **결정적
    순서**(입력 축 순서)로 다시 쓴다 — 병렬 실행의 완료 순서가 파일에 섞이지 않게.

    `overwrite=True`면 에피소드 파일 셋을 새로 쓰고 `decisions/`의 옛 `*.jsonl`을 **지운다**
    (D2) — 남겨 두면 `decisions/*.jsonl`을 모을 때(SLM 증류 데이터셋) 지난 실행의
    에피소드가 섞인다. 이 디렉터리의 결과는 언제나 한 번의 실행 것이다.
    """

    EPISODES = "episodes.csv"
    PHASES = "phases.csv"
    RECORDS = "episodes.jsonl"
    DECISIONS = "decisions"

    def __init__(self, out_dir: Path, overwrite: bool) -> None:
        self.episodes = out_dir / self.EPISODES
        self.phases = out_dir / self.PHASES
        self.records = out_dir / self.RECORDS
        self.decisions = out_dir / self.DECISIONS
        existing = [p for p in (self.episodes, self.phases, self.records) if p.exists()]
        if self.decisions.is_dir() and any(self.decisions.glob("*.jsonl")):
            existing.append(self.decisions)
        if existing and not overwrite:
            raise FileExistsError(
                f"{out_dir}에 이전 결과가 있다 ({[p.name for p in existing]}). "
                "새 디렉터리를 쓰거나 overwrite=True를 줄 것 — 섞이면 어느 행이 어느 "
                "실행인지 말할 수 없다."
            )
        self.decisions.mkdir(parents=True, exist_ok=True)
        if overwrite:
            for old in self.decisions.glob("*.jsonl"):
                if old.is_file() or old.is_symlink():
                    old.unlink()
        _write_csv(self.episodes, EPISODE_COLUMNS, [], "w")
        _write_csv(self.phases, PHASE_COLUMNS, [], "w")
        _write_jsonl(self.records, [], "w")

    def add(self, ep: EpisodeResult) -> None:
        _write_csv(self.episodes, EPISODE_COLUMNS, [episode_row(ep)], "a")
        _write_csv(self.phases, PHASE_COLUMNS, phase_rows(ep), "a")
        _write_jsonl(self.records, [episode_record(ep)], "a")
        write_decision_log(ep, self.decisions / decision_log_name(ep))

    def finalize(self, ordered: list[EpisodeResult]) -> None:
        _write_csv(self.episodes, EPISODE_COLUMNS, [episode_row(ep) for ep in ordered], "w")
        _write_csv(
            self.phases, PHASE_COLUMNS, [row for ep in ordered for row in phase_rows(ep)], "w"
        )
        _write_jsonl(self.records, [episode_record(ep) for ep in ordered], "w")


# ======================================================================
# 행렬
# ======================================================================
def _unique_names(kind: str, specs: list) -> None:
    """축 안에서 이름이 유일한가 — **대소문자를 무시하고** 본다 (D3).

    이름은 결과의 키이자 결정 로그 파일 이름의 일부다. macOS 기본 파일 시스템(APFS)은
    대소문자를 구분하지 않아 'P1-x'와 'p1-X'의 로그가 같은 파일이 되고 하나가 조용히
    덮어써진다. 축마다 막으면 (시나리오, 정책) 쌍의 파일 이름도 대소문자 무시로 유일하다.
    """
    groups: dict[str, list[str]] = {}
    for spec in specs:
        groups.setdefault(spec.name.casefold(), []).append(spec.name)
    dupes = [names for names in groups.values() if len(names) > 1]
    if dupes:
        raise ValueError(
            f"{kind} 이름이 겹친다(대소문자 무시): {dupes} — 이름이 결과의 키이고 결정 로그 "
            "파일 이름이다(대소문자를 구분하지 않는 파일 시스템에서는 같은 파일)"
        )


def _check_scenario_configs(scenarios: Iterable[ScenarioSpec], seed: int) -> None:
    """시작 전에 시나리오마다 설정을 한 번 만들어 `check_config`를 본다 (D1).

    `run_episode`도 에피소드마다 같은 검사를 하지만, 거기서 걸리면 프로세스 풀에서는 그
    시나리오의 첫 작업이 돌 때(몇 시간 뒤일 수 있다) 멈춘다. 설정 생성은 시뮬레이션이
    아니라 즉시 끝나므로 결과 파일을 만들기 전에 한 번 본다(첫 seed로).
    """
    for scenario in scenarios:
        config = scenario.build(seed)
        if not isinstance(config, SimConfig):
            raise TypeError(
                f"시나리오 {scenario.name!r}: build(seed)가 SimConfig가 아닌 {config!r} 를 돌려줬다"
            )
        scenario.check_config(config, seed)


def _check_fresh_policies(policies: Iterable[PolicySpec]) -> None:
    """`make()`를 두 번 불러 **같은 객체**가 나오면 ValueError (D6).

    `make()`가 전역·클로저의 인스턴스 하나를 돌려주는 실수는 workers=1이면 두 번째
    에피소드에서(`_register_policy`), 프로세스 풀이면 한 워커가 그 정책의 에피소드를 둘
    이상 맡을 때만 드러난다 — 드러나는지 자체가 스케줄에 달린다. 시작 전에 메인 프로세스에서
    두 번 불러 보면 workers 수와 무관하게 같은 결과(거부)가 나온다. 정책 생성은 가볍다
    (LLM 정책도 클라이언트를 만들 뿐 호출하지 않는다). 첫 인스턴스는 약한 참조로만 보므로
    (`_seen_before`) 공유가 아니면 두 번째를 만들기 전에 사라진다 — 무거운 정책(모델 가중치)을
    두 벌 동시에 들지 않는다.
    """
    for spec in policies:
        probe: dict = {}
        _seen_before(probe, spec.make())
        if _seen_before(probe, spec.make()):
            raise ValueError(
                f"정책 {spec.name!r}: make()가 부를 때마다 같은 객체를 돌려준다 — 에피소드마다 "
                "새 인스턴스여야 한다(학습 상태·발행 여부가 에피소드를 넘으면 seed 간 독립이 "
                "깨지고, 결과가 workers 수에 따라 달라진다). make에는 클래스나 "
                "functools.partial(클래스, ...)을 줄 것."
            )


def _salvage(futures: dict, done: dict, deliver: Callable) -> None:
    """첫 오류 뒤 처리 (D7): 아직 시작하지 않은 작업은 취소하고, 이미 돌고 있던 작업은
    끝까지 기다려 **성공한 것을 기록한다.**

    `Future.cancel()`은 시작 전 작업만 취소한다 — 돌고 있는 워커는 멈출 수 없고 풀은
    닫힐 때 그것을 기다린다. 기다리는 김에 그 결과를 버리지 않는다(예전에는 버렸다).
    두 번째 이후의 오류(같은 원인으로 줄줄이 실패하는 작업, 기록 실패)는 버린다 —
    호출자에게 올라가는 것은 첫 오류다.
    """
    for future in futures:
        future.cancel()
    alive = [f for f in futures if not f.cancelled() and futures[f] not in done]
    for future in as_completed(alive):
        try:
            ep = future.result()
        except BaseException:  # 워커에서 난 예외(저장된 결과) — 첫 오류가 아니다
            continue
        try:
            deliver(futures[future], ep)
        except Exception:
            continue


def _require_picklable(scenarios: Iterable[ScenarioSpec], policies: Iterable[PolicySpec]) -> None:
    """병렬 실행 전에 스펙이 pickle되는지 본다 (spec 모듈 독스트링의 제약)."""
    for kind, spec in [("시나리오", s) for s in scenarios] + [("정책", p) for p in policies]:
        try:
            pickle.dumps(spec)
        except Exception as exc:
            raise TypeError(
                f"{kind} {spec.name!r}를 pickle할 수 없어 프로세스 병렬로 돌릴 수 없다 ({exc}). "
                "build/make는 모듈 수준 함수·클래스나 그것의 functools.partial이어야 한다 "
                "(람다·지역 함수 불가). workers=1이나 PolicySpec(sequential=True)이면 "
                "이 제약이 없다."
            ) from exc


def run_matrix(
    scenarios: Iterable[ScenarioSpec],
    policies: Iterable[PolicySpec],
    seeds: Iterable[int],
    *,
    workers: int | None = None,
    out_dir: str | Path | None = None,
    overwrite: bool = False,
    keep_run_result: bool = False,
    on_result: Callable[[int, int, EpisodeResult], None] | None = None,
) -> list[EpisodeResult]:
    """(시나리오 × 정책 × seed) 전부를 돌린다.

    Args:
        scenarios, policies, seeds: 세 축. 이름·seed는 각 축 안에서 유일해야 한다 —
            이름은 **대소문자를 무시하고** 본다(결정 로그 파일 이름, D3).
        workers: 프로세스 수. None이면 CPU 코어 수, 1이면 현재 프로세스에서 순차.
            `sequential=True` 정책은 이 값과 무관하게 메인 프로세스에서 순차로, 병렬 묶음이
            끝난 뒤에 돈다.
        out_dir: 주면 `episodes.csv`(에피소드당 한 행), `phases.csv`(에피소드 × 구간),
            `episodes.jsonl`(에피소드당 한 줄 — KPI·구간·정책 메타·config_summary 전부),
            `decisions/{scenario}__{policy}__{seed}.jsonl`(결정 로그)을 쓴다.
        overwrite: out_dir에 이전 결과가 있을 때 덮어쓰는가. False면 FileExistsError.
            True면 에피소드 파일 셋을 새로 쓰고 **`decisions/`의 옛 `*.jsonl`을 지운다**
            (D2 — 디렉터리의 결과는 언제나 이번 실행 하나의 것).
        keep_run_result: 결과마다 최종 `RunResult`를 싣는가 (무겁다).
        on_result: 에피소드가 끝날 때마다 `(완료 수, 전체, 결과)` — **완료 순서**로 불린다.

    Returns:
        결과 리스트. **입력 축 순서**(시나리오 → 정책 → seed의 중첩 순서)로 정렬되어 있어
        완료 순서·workers 수와 무관하게 결정적이다.

    Raises:
        ValueError: 축 오류(빈 축·이름 중복·seed 중복), 시나리오 설정을 env가 다시 쓸 때
            (`ScenarioSpec.check_config` — 첫 seed로 시작 전에 본다), `make()`가 같은 정책
            객체를 돌려줄 때(시작 전에 두 번 불러 본다). 이 검사들은 결과 파일을 만들기 전이다.
        TypeError: 프로세스 병렬인데 스펙이 pickle되지 않을 때 (역시 파일을 만들기 전).
        그 밖: 에피소드에서 난 **첫 오류**를 그대로 올린다(아래).

    **실패 처리 (D7)**: 에피소드 하나가 실패하면 아직 시작하지 않은 작업은 취소하고, 이미
    돌고 있던 작업은 끝까지 기다려 **성공한 것을 기록한 뒤**(`out_dir` 파일·`on_result`) 첫
    오류를 올린다. 남은 순차 정책(`sequential=True`)은 돌지 않는다. 이때 에피소드 파일은
    **완료 순서**다(결정적 순서로 다시 쓰는 것은 끝까지 갔을 때만).

    .. warning::
       스크립트에서 병렬로 부를 때는 `if __name__ == "__main__":` 가드가 필요하다
       (`pedca_sim.run_many`와 같은 이유 — spawn이 메인 모듈을 다시 import한다).
    """
    scenarios = list(scenarios)
    policies = list(policies)
    seeds = list(seeds)
    if not scenarios or not policies or not seeds:
        raise ValueError("scenarios·policies·seeds는 각각 하나 이상이어야 한다")
    for s in scenarios:
        if not isinstance(s, ScenarioSpec):
            raise TypeError(f"scenarios의 원소는 ScenarioSpec이어야 한다 (받은 값 {s!r})")
    for p in policies:
        if not isinstance(p, PolicySpec):
            raise TypeError(f"policies의 원소는 PolicySpec이어야 한다 (받은 값 {p!r})")
    for seed in seeds:
        if not _is_int(seed):
            raise TypeError(f"seed는 int여야 한다 (받은 값 {seed!r})")
    _unique_names("시나리오", scenarios)
    _unique_names("정책", policies)
    if len(set(seeds)) != len(seeds):
        raise ValueError(f"seed가 겹친다: {seeds}")
    if workers is not None and (not _is_int(workers) or workers < 1):
        raise ValueError(f"workers={workers!r} 는 1 이상의 int이거나 None이어야 한다")
    # 결과 파일을 만들기 전에, 몇 시간짜리 행렬이 중간에 멈출 이유를 먼저 본다.
    _check_scenario_configs(scenarios, seeds[0])  # D1
    _check_fresh_policies(policies)  # D6

    tasks = [
        (si, pi, ki)
        for si in range(len(scenarios))
        for pi in range(len(policies))
        for ki in range(len(seeds))
    ]
    parallel = [t for t in tasks if not policies[t[1]].sequential]
    serial = [t for t in tasks if policies[t[1]].sequential]
    n_workers = default_jobs() if workers is None else workers
    n_workers = max(1, min(n_workers, len(parallel)))
    use_pool = bool(parallel) and n_workers > 1
    if use_pool:
        # 결과 파일을 만들기 **전에** 본다 — 헤더만 있는 빈 파일이 다음 실행을 막지 않게.
        _require_picklable(
            {id(scenarios[t[0]]): scenarios[t[0]] for t in parallel}.values(),
            {id(policies[t[1]]): policies[t[1]] for t in parallel}.values(),
        )

    writer = _ResultWriter(Path(out_dir), overwrite) if out_dir is not None else None
    results: dict[tuple, EpisodeResult] = {}
    total = len(tasks)

    def deliver(task: tuple, ep: EpisodeResult) -> None:
        results[task] = ep
        if writer is not None:
            writer.add(ep)
        if on_result is not None:
            on_result(len(results), total, ep)

    def args_of(task: tuple) -> tuple:
        si, pi, ki = task
        return scenarios[si], policies[pi], seeds[ki], keep_run_result

    # 메인 프로세스에서 도는 에피소드(workers=1·sequential)의 정책 등록부 — 이 행렬 하나의 것.
    seen_policies: dict = {}

    def run_here(task: tuple) -> EpisodeResult:
        scenario, policy_spec, seed, keep = args_of(task)
        return run_episode(
            scenario, policy_spec, seed, keep_run_result=keep, seen_policies=seen_policies
        )

    if use_pool:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            futures = {pool.submit(_episode_task, args_of(t)): t for t in parallel}
            try:
                for future in as_completed(futures):
                    deliver(futures[future], future.result())
            except BaseException:
                _salvage(futures, results, deliver)  # 돌던 작업의 성공분을 기록 (D7)
                raise
    else:
        for task in parallel:
            deliver(task, run_here(task))
    for task in serial:
        deliver(task, run_here(task))

    ordered = [results[t] for t in tasks]
    if writer is not None:
        writer.finalize(ordered)
    return ordered
