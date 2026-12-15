"""평가 하네스의 스펙 — 시나리오·구간(phase)·정책을 **값**으로 적는다.

실험 하나는 (시나리오 × 정책 × seed) 세 축의 한 점이다. 이 모듈은 앞의 두 축을
불변 값 객체로 고정한다. 실행은 `runner.py`, 지표는 `kpi.py`, 표는 `report.py`.

## pickle 제약 — `build`/`make`는 모듈 수준 함수나 `functools.partial`

`run_matrix`는 `sequential=False`인 정책을 `ProcessPoolExecutor`로 돌린다. macOS의
기본 시작 방식(spawn)은 작업을 **pickle해서** 자식 프로세스에 넘기므로,
`ScenarioSpec.build`와 `PolicySpec.make`가 pickle되어야 한다. 람다·지역 함수(클로저)는
pickle되지 않는다 — 모듈 최상위 함수, 클래스, 또는 그 둘의 `functools.partial`을 쓸 것.

    ScenarioSpec(..., build=functools.partial(my_builder, num_sta=8))   # 된다
    PolicySpec("P1", functools.partial(FixedParamsPolicy, action))       # 된다
    PolicySpec("P1", lambda: FixedParamsPolicy(action))                  # 병렬에서 안 된다

`run_matrix(workers=1)`과 `sequential=True` 정책은 같은 프로세스에서 돌므로 이 제약이
없다(노트북·테스트용 람다는 거기서만 쓸 것). 병렬 실행 전에 pickle 가능성을 먼저
검사하고, 안 되면 어느 스펙인지 적어 TypeError로 멈춘다.

## 이름 규칙

이름은 결과의 **키**이고 결정 로그 파일 이름(`{scenario}__{policy}__{seed}.jsonl`)의
일부다. 그래서 `[A-Za-z0-9._-]`만 쓰고(첫 글자는 영숫자), 구분자 `__`는 넣지 못한다.
설정을 바꾸면 이름도 바꿀 것 — 같은 이름의 서로 다른 설정은 표에서 섞인다.

- **대소문자만 다른 이름은 같은 이름이다.** macOS 기본 파일 시스템(APFS)은 대소문자를
  구분하지 않아 `P1-x`와 `p1-X`의 결정 로그가 같은 파일이 된다 — `run_matrix`가 축마다
  `casefold()`로 중복을 막는다.
- 이 규칙으로 파일 이름은 (시나리오, 정책, seed)마다 **유일**하다. 다만 이름이 `_`로
  끝나면 구분자 앞에 `_`가 하나 더 붙어(`a_` → `a___P0__1.jsonl`) `split("__")`로는
  키를 되돌릴 수 없다 — 키는 파일 이름이 아니라 레코드·`episodes.jsonl`에서 읽을 것.
"""

from __future__ import annotations

import copy
import functools
import re
from dataclasses import dataclass, fields, replace
from typing import Callable

from ..agent.env import EnvOptions
from ..config import AgileMode, SimConfig
from ..scenarios import intel_1144_config, intel_num_vo

__all__ = [
    "EnvOptions",
    "S2_DEFAULT_PHASES",
    "PhaseSpec",
    "PolicySpec",
    "S2Phase",
    "ScenarioSpec",
    "s1_intel",
    "s2_activity_windows",
    "s2_intel",
    "s2_phase_plan",
]

#: 이름 규칙 (모듈 독스트링). 파일 이름에 그대로 쓰이므로 경로 문자를 막는다.
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _check_name(kind: str, name) -> None:
    """이름이 결과 키·파일 이름으로 안전한가. 아니면 ValueError."""
    # fullmatch — `$`는 끝의 개행 앞에서도 맞아서 'a\n' 같은 이름이 통과한다.
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError(
            f"{kind} {name!r} 는 [A-Za-z0-9._-]만 쓸 수 있다 (첫 글자는 영숫자). "
            "결정 로그 파일 이름의 일부가 되기 때문이다."
        )
    if "__" in name:
        raise ValueError(
            f"{kind} {name!r} 에 '__'가 있다 — 결정 로그 파일 이름의 구분자"
            "({scenario}__{policy}__{seed})라 쓸 수 없다."
        )


def _is_int(value) -> bool:
    """bool은 int의 부분형이지만 시각·개수로는 오류다."""
    return isinstance(value, int) and not isinstance(value, bool)


# ======================================================================
# 구간 (phase)
# ======================================================================
@dataclass(frozen=True)
class PhaseSpec:
    """KPI를 따로 집계할 시간 구간 `[start_us, end_us)`.

    S1(정적)은 구간이 하나다. S2(STA 수 8 → 16 → 8, `s2_intel`)는 STA 수가 일정한
    기간마다 구간 하나씩이고, 구간 모집단 `kpi_sta_ids`가 그 기간의 활성 VO STA다
    (시뮬레이터 쪽은 트래픽 활성 구간 `BssConfig.activity_windows`).

    **구간 경계는 창(window) 경계에 맞아야 한다.** 표본의 시각을 창 번호로 대신하기
    때문이다 (`ScenarioSpec.check_phases`). 표본은 **전송이 끝난 창**에 속한다 —
    구간 1에 큐에 들어와 구간 2에 나간 프레임은 구간 2의 표본이다 (`PedcaEnv`의
    관측과 같은 귀속).

    Args:
        label: 구간 이름. 같은 시나리오 안에서 유일해야 한다. 이름 규칙은 시나리오·정책
            이름과 같다(`[A-Za-z0-9._-]`) — CSV 열 값으로 그대로 쓰인다.
        start_us, end_us: 구간 `[start_us, end_us)` (us).
        kpi_sta_ids: 이 구간 VO KPI의 **모집단**(VO STA id). None이면 시나리오의
            VO STA 전원이다. S2처럼 구간마다 활성 STA가 다를 때 쓴다 — 쉬는 STA를
            모집단에 넣으면 그 STA의 표본이 0개라 최악 STA KPI가 NaN이 된다
            (`scenarios.worst_sta_p95`의 "측정 없음" 규약). 모집단을 따르는 것은 VO
            지연 KPI와 **`vo_drops_retry`·`vo_drops_lifetime`**(모집단 STA의 AC_VO
            폐기)이고, 나머지 카운터 KPI(BE TXOP·BE 성공·전체 폐기·DS·P-EDCA TXOP·
            충돌률)는 이 값과 무관하게 BSS 전체다.
    """

    label: str
    start_us: int
    end_us: int
    kpi_sta_ids: tuple[int, ...] | None = None

    def __post_init__(self) -> None:
        _check_name("구간 label", self.label)
        if not (_is_int(self.start_us) and _is_int(self.end_us)):
            raise ValueError(
                f"구간 {self.label!r}: start_us/end_us는 int여야 한다 "
                f"(받은 값 {self.start_us!r}, {self.end_us!r})"
            )
        if not 0 <= self.start_us < self.end_us:
            raise ValueError(
                f"구간 {self.label!r}: 0 <= start_us < end_us 여야 한다 "
                f"(받은 값 [{self.start_us}, {self.end_us}))"
            )
        if self.kpi_sta_ids is not None:
            ids = tuple(self.kpi_sta_ids)
            if not ids:
                raise ValueError(
                    f"구간 {self.label!r}: kpi_sta_ids가 비어 있다 — 모집단이 없는 "
                    "구간은 KPI를 정의할 수 없다 (전원을 뜻하려면 None)"
                )
            if not all(_is_int(i) for i in ids) or len(set(ids)) != len(ids):
                raise ValueError(
                    f"구간 {self.label!r}: kpi_sta_ids는 중복 없는 int여야 한다 "
                    f"(받은 값 {self.kpi_sta_ids!r})"
                )
            object.__setattr__(self, "kpi_sta_ids", ids)

    def covers(self, start_us: int, end_us: int) -> bool:
        """창 `[start_us, end_us)`가 이 구간 안에 있는가."""
        return self.start_us <= start_us and end_us <= self.end_us

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "start_us": self.start_us,
            "end_us": self.end_us,
            "kpi_sta_ids": (
                None if self.kpi_sta_ids is None else list(self.kpi_sta_ids)
            ),
        }


# ======================================================================
# 시나리오
# ======================================================================
@dataclass(frozen=True)
class ScenarioSpec:
    """실험 축 하나 — "어떤 망을, 어떤 창 간격으로, 어떤 구간으로 나눠 재는가".

    Args:
        name: 결과 키 (모듈 독스트링의 이름 규칙).
        build: `build(seed) -> SimConfig`. 그 seed의 설정을 **새로** 만든다(에피소드마다
            호출된다). `sim_time`이 곧 에피소드 길이다. 병렬 실행에서는 pickle되어야 한다.
        window_us: 결정 간격 = `PedcaEnv(window_us=...)`. 본실험 기본 1 s
            (DECISIONS.md 결정 6), TabularQ 재현은 100 ms.
        phases: KPI 구간. 하나 이상, label 유일. 겹치거나 비어 있는 구간도 허용한다
            (구간마다 독립 집계).
        env_options: env 선택지(`agent.env.EnvOptions` — 결정 38 미끄럼 관측 창·관측 v3·보상 v2). None(기본)이면
            지금까지와 같은 env다. 시나리오에 두는 이유: 결정 시각·관측·기록되는 보상이 **그 시나리오의 모든 정책에
            같아야** 짝지은 비교가 성립한다. `obs_window_us`는 `window_us`의 배수여야 하고, 그러면 첫 결정이
            `obs_window_us`에 오므로 구간 경계는 0·에피소드 끝이거나 `obs_window_us` 이상의 창 경계여야 한다
            (`check_phases`).
    """

    name: str
    build: Callable[[int], SimConfig]
    window_us: int
    phases: tuple[PhaseSpec, ...]
    env_options: EnvOptions | None = None

    def __post_init__(self) -> None:
        _check_name("시나리오 이름", self.name)
        if not callable(self.build):
            raise TypeError(
                f"시나리오 {self.name!r}: build는 build(seed) -> SimConfig 인 호출 가능 "
                f"객체여야 한다 (받은 값 {self.build!r})"
            )
        if not _is_int(self.window_us) or self.window_us <= 0:
            raise ValueError(
                f"시나리오 {self.name!r}: window_us는 양의 int여야 한다 "
                f"(받은 값 {self.window_us!r})"
            )
        phases = tuple(self.phases)
        if not phases:
            raise ValueError(f"시나리오 {self.name!r}: 구간(phases)이 하나도 없다")
        for phase in phases:
            if not isinstance(phase, PhaseSpec):
                raise TypeError(
                    f"시나리오 {self.name!r}: phases의 원소는 PhaseSpec이어야 한다 "
                    f"(받은 값 {phase!r})"
                )
        labels = [p.label for p in phases]
        if len(set(labels)) != len(labels):
            raise ValueError(
                f"시나리오 {self.name!r}: 구간 label이 겹친다 ({labels})"
            )
        object.__setattr__(self, "phases", phases)
        if self.env_options is not None:
            if not isinstance(self.env_options, EnvOptions):
                raise TypeError(
                    f"시나리오 {self.name!r}: env_options는 EnvOptions여야 한다 (받은 값 {self.env_options!r})"
                )
            obs_us = self.env_options.obs_window_us
            if obs_us is not None and (obs_us < self.window_us or obs_us % self.window_us):
                raise ValueError(
                    f"시나리오 {self.name!r}: 관측 창 {obs_us} us는 결정 간격 {self.window_us} us의 배수(1배 이상)여야 한다"
                )

    @property
    def first_decision_us(self) -> int:
        """첫 결정 시각 = env가 기본값으로 돌리는 첫 창의 끝 — 관측 창(있으면) 또는 결정 간격."""
        obs_us = self.env_options.obs_window_us if self.env_options is not None else None
        return self.window_us if obs_us is None else obs_us

    def env_kwargs(self) -> dict:
        """`PedcaEnv(...)`에 더할 인자 — env_options가 없거나 기본값이면 빈 dict(지금까지와 같은 env)."""
        return {} if self.env_options is None else self.env_options.env_kwargs()

    def env_options_dict(self) -> dict | None:
        """결과 파일에 실을 env 선택지 — 없거나 기본값이면 None(결과 모양 불변)."""
        if self.env_options is None or self.env_options.is_default:
            return None
        return self.env_options.to_dict()

    def check_phases(self, episode_us: int) -> None:
        """구간 경계가 이 에피소드의 창 경계에 맞는가. 아니면 ValueError.

        창 경계는 `k · window_us`와 에피소드 끝(`sim_time`)이다 — `PedcaEnv.step`이
        마지막 창을 `sim_time`에서 자르므로 끝은 배수가 아니어도 경계다. 표본을 창
        번호로 귀속하므로(PhaseSpec 독스트링) 경계가 창 한가운데 있으면 그 창의 표본을
        어느 구간에 넣을지 정할 수 없다 — 추측하지 않고 멈춘다.
        """
        if not _is_int(episode_us) or episode_us <= 0:
            raise ValueError(f"에피소드 길이 {episode_us!r} 는 양의 int여야 한다")
        first = self.first_decision_us
        for phase in self.phases:
            if phase.end_us > episode_us:
                raise ValueError(
                    f"시나리오 {self.name!r} 구간 {phase.label!r}: end_us={phase.end_us} 가 "
                    f"에피소드 길이 {episode_us} us를 넘는다"
                )
            for boundary in (phase.start_us, phase.end_us):
                if boundary % self.window_us and boundary != episode_us:
                    raise ValueError(
                        f"시나리오 {self.name!r} 구간 {phase.label!r}: 경계 {boundary} us가 "
                        f"창 경계(k x {self.window_us} us 또는 에피소드 끝 {episode_us} us)에 "
                        "맞지 않는다 — 표본을 창 번호로 귀속하므로 창 한가운데에서 구간을 "
                        "자를 수 없다"
                    )
                # 관측 창이 결정 간격보다 길면 첫 창은 [0, 관측 창) 하나다(env_options) — 그 안의 경계는 창 경계가 아니다.
                if 0 < boundary < first and boundary != episode_us:
                    raise ValueError(
                        f"시나리오 {self.name!r} 구간 {phase.label!r}: 경계 {boundary} us가 첫 창 [0, {first}) us "
                        "한가운데다 — 첫 결정이 관측 창 끝에 오므로(결정 38) warm-up을 관측 창 이상으로 둘 것"
                    )

    def check_config(self, config: SimConfig, seed: int | None = None) -> None:
        """`build(seed)`가 만든 설정을 하네스가 **있는 그대로** 돌릴 수 있는가. 아니면 ValueError.

        0. `seed`를 주면 `config.seed == seed`인가 (작업 1b 메모, 작업 2에서 추가). `run_episode`는
           `env.reset(seed)`로 seed를 **덮어쓰므로**, `build(seed)`가 다른 seed(또는 None)의 설정을
           돌려주면 그 에피소드는 같은 설정의 `Simulator.run()`과 다른 실행이 된다 — P0 =
           `Simulator.run()`이 조용히 깨지고, 설정만 보고 결과를 재현할 수 없다. build는 받은
           seed를 설정에 그대로 실을 것(`intel_1144_config(..., seed=seed)`처럼).
        1. 구간 경계가 창 경계에 맞는가 (`check_phases(config.sim_time)`).
        2. `PedcaEnv.reset()`이 설정을 **다시 쓰지 않는가** (적대적 검증 D1). 하네스의 기준
           성질 "P0 에피소드 = 같은 설정의 `Simulator.run()`"은 env가 설정을 그대로
           시뮬레이터에 넘길 때만 참이다. 그런데 env.reset()은 두 곳에서 설정을 고친다
           (`_env_rewrites`):

           - `agile_mode`를 OFF로 놓고 `SimConfig.apply_agile_mode()`를 부른다. **축약형**
             (`bss=None`)은 BSS가 SimConfig의 edca/pedca를 공유하므로 AIFSN이 OFF 값으로
             돌아간다 — 정적 AGILE HIGH/LOW 기준선이 하네스에서 조용히 OFF로 돈다.
             그래서 축약형은 **agile OFF만** 받는다. 명시형의 `SimConfig.agile_mode`는
             시뮬레이터가 쓰지 않으므로 상관없다.
           - 명시형은 BSS마다 `dataclasses.replace`로 사본을 뜬다 — 그 `__post_init__`이
             `BssConfig.apply_agile_mode()`로 AIFSN[VO]·[BE]·P-EDCA AIFSN(`ap_edca` 포함)을
             그 BSS의 `agile_mode` 표 값으로 다시 민다. 설정을 **만든 뒤** 그 값을 고친
             명시형 설정은 `Simulator.run()`에서는 고친 값으로, 하네스에서는 표 값으로
             돈다 — 그래서 거부한다. AIFSN을 바꾸려면 정책의 `ParamAction`으로 줄 것.

        `run_episode`가 에피소드마다, `run_matrix`가 시작 전에 시나리오마다(첫 seed로) 부른다 —
        둘 다 `seed`를 준다.
        """
        if seed is not None and config.seed != seed:
            raise ValueError(
                f"시나리오 {self.name!r}: build({seed})가 seed={config.seed!r} 인 설정을 돌려줬다 — "
                "하네스는 env.reset(seed)로 seed를 덮어쓰므로 P0 에피소드가 이 설정의 "
                "Simulator.run()과 다른 실행이 된다. build는 받은 seed를 설정에 그대로 실을 것."
            )
        self.check_phases(config.sim_time)
        rewrites = _env_rewrites(config)
        if not rewrites:
            return
        if config.bss is None:
            raise ValueError(
                f"시나리오 {self.name!r}: 축약형 SimConfig(bss=None)의 "
                f"agile_mode={config.agile_mode.value!r} — 하네스는 명시형 bss 설정 또는 "
                "agile OFF만 받는다. PedcaEnv.reset()이 agile_mode를 OFF로 강제해 AIFSN이 "
                "OFF 값으로 돌아가므로 P0 에피소드가 같은 설정의 Simulator.run()과 달라진다. "
                "정적 AGILE 기준선은 명시형 설정(BssConfig(agile_mode=...))으로 만들거나, "
                "OFF 설정에 enum 정책(StaticPolicy(Action.HIGH) — 첫 창은 OFF로 돈다)으로 돌릴 것."
            )
        raise ValueError(
            f"시나리오 {self.name!r}: PedcaEnv.reset()이 이 명시형 설정을 다시 쓴다 ("
            + "; ".join(rewrites)
            + "). env는 BSS 사본을 뜨며 AIFSN을 그 BSS의 agile_mode 표 값으로 되돌리므로, "
            "설정을 만든 뒤 고친 값은 하네스에서 조용히 사라진다(P0 ≠ Simulator.run()). "
            "하네스는 명시형 bss 설정 또는 agile OFF만 받으며, 명시형도 만든 뒤 AGILE 표 "
            "값(AIFSN)을 고치지 않은 것이어야 한다 — AIFSN을 바꾸려면 정책의 ParamAction"
            "(edca={'aifsn': ...} 또는 pedca={'aifsn': ...})으로 줄 것(창 1부터, warm-up 1창)."
        )


def _config_diff(before, after) -> list[str]:
    """같은 dataclass 두 개에서 값이 다른 필드를 `이름 before -> after`로."""
    return [
        f"{f.name} {getattr(before, f.name)!r} -> {getattr(after, f.name)!r}"
        for f in fields(before)
        if getattr(before, f.name) != getattr(after, f.name)
    ]


def _env_rewrites(config: SimConfig) -> list[str]:
    """`PedcaEnv.reset()`이 이 설정에서 **바꿔 쓰는 값**의 설명. 없으면 빈 리스트 (D1).

    env.reset()이 하는 일을 사본 위에서 그대로 재현해 비교한다 — 표(AGILE 모드별 AIFSN)를
    여기에 다시 적지 않는다(갈라지면 검사가 조용히 틀린다). 원래 설정은 건드리지 않는다.

    - 축약형: env는 `agile_mode = OFF`로 놓는다. OFF가 아니면 그것이 곧 다시 쓰기다
      (축약형 OFF는 `Simulator`가 만들 때도 같은 표를 다시 밀므로 차이가 없다).
    - 명시형: env는 BSS마다 `replace(b, edca=사본, pedca=사본)`을 만든다 → `__post_init__` →
      `apply_agile_mode()`. 같은 일을 깊은 사본(`ap_edca` 포함 — env는 원본 `ap_edca`를
      제자리에서 고친다)에 해 보고 edca·pedca·ap_edca가 달라지는지 본다.
    """
    if config.bss is None:
        if config.agile_mode is AgileMode.OFF:
            return []
        return [f"agile_mode {config.agile_mode.value} -> off"]
    out = []
    for i, bss in enumerate(config.bss):
        redo = replace(
            bss,
            edca=copy.deepcopy(bss.edca),
            pedca=copy.deepcopy(bss.pedca),
            ap_edca=copy.deepcopy(bss.ap_edca),
        )
        for part in ("edca", "pedca", "ap_edca"):
            before, after = getattr(bss, part), getattr(redo, part)
            if before is None:
                continue
            out += [f"BSS {i} {part}.{d}" for d in _config_diff(before, after)]
    return out


# ======================================================================
# 정책
# ======================================================================
@dataclass(frozen=True)
class PolicySpec:
    """실험 축 하나 — "어떤 정책을, 어떤 규칙으로 꽂는가".

    Args:
        name: 결과 키 (모듈 독스트링의 이름 규칙).
        make: `make() -> 정책`. **에피소드마다 새 인스턴스**를 만든다 — 학습형 정책의
            Q표나 LLM 결정 기록이 에피소드를 넘으면 seed 간 독립이 깨진다. 정책은
            `select(obs) -> 행동 | None`만 있으면 된다(`agent.policies.Policy`).
            병렬 실행에서는 pickle되어야 한다.
        enforce_standard_actions: `PedcaEnv(enforce_standard_actions=...)`. True(기본)면
            enum은 EDCA/HIGH만, ParamAction은 strict 표준 검증. 걸린 행동은 **거부**로
            기록되고 그 창은 no-op으로 돈다 (`runner.run_episode`).
        sequential: True면 `run_matrix`가 프로세스 병렬을 쓰지 않고 메인 프로세스에서
            순차로 돌린다 — LLM처럼 네트워크·속도 제한·API 키가 걸린 정책용.
        learn: 학습형 정책(`update(reward, obs)`가 있는 정책)에 창마다 update를 부르는가.
            기존 `agent.policies.run_episode(learn=True)`와 같은 규칙이다.
    """

    name: str
    make: Callable[[], object]
    enforce_standard_actions: bool = True
    sequential: bool = False
    learn: bool = True

    def __post_init__(self) -> None:
        _check_name("정책 이름", self.name)
        if not callable(self.make):
            raise TypeError(
                f"정책 {self.name!r}: make는 make() -> 정책 인 호출 가능 객체여야 한다 "
                f"(받은 값 {self.make!r})"
            )
        for field_name in ("enforce_standard_actions", "sequential", "learn"):
            if not isinstance(getattr(self, field_name), bool):
                raise TypeError(
                    f"정책 {self.name!r}: {field_name}는 bool이어야 한다 "
                    f"(받은 값 {getattr(self, field_name)!r})"
                )


# ======================================================================
# 팩토리 — S1 (정적, 11-24/1144r1 본실험 설정)
# ======================================================================
#: s1_intel이 직접 정하는 인자. intel_kwargs로 넘기면 겹쳐서 조용히 하나가 이긴다.
_S1_MANAGED_KWARGS = ("seed", "sim_time_us", "pedca")


def _build_s1_intel(
    seed: int,
    *,
    num_sta: int,
    vo_msdu_bytes: int,
    episode_us: int,
    pedca: bool,
    intel_kwargs: dict,
) -> SimConfig:
    """`s1_intel`의 build. 모듈 수준이라 `functools.partial`로 감싸면 pickle된다."""
    return intel_1144_config(
        num_sta,
        vo_msdu_bytes,
        pedca=pedca,
        seed=seed,
        sim_time_us=episode_us,
        **intel_kwargs,
    )


def s1_intel(
    num_sta: int,
    vo_msdu_bytes: int = 160,
    *,
    episode_us: int = 5_000_000,
    window_us: int = 1_000_000,
    warmup_windows: int = 0,
    pedca: bool = True,
    name: str | None = None,
    **intel_kwargs,
) -> ScenarioSpec:
    """S1 — 정적 시나리오. `scenarios.intel_1144_config` 위에 얹는다.

    Args:
        num_sta: BSS의 non-AP STA 수 (`intel_1144_config`와 같은 규칙 — 표에 없는 수는
            `num_vo=`를 함께 줄 것).
        vo_msdu_bytes: ULL(VO) MSDU 크기. 기본 160 B.
        episode_us: 에피소드 길이 = `sim_time_us`. AC_VO lifetime도 같은 값이 된다
            (프리셋 규칙 — 사실상 무한 큐).
        window_us: 결정 간격. 기본 1 s (DECISIONS.md 결정 6).
        warmup_windows: KPI 구간에서 뺄 **처음 창 수**. 기본 0 = 구간이 에피소드 전체.
            env 구조상 첫 창 `[0, window_us)`은 어떤 정책이든 기본값으로 돈다(첫 결정은
            첫 관측 뒤에 온다) — 정적 오라클(P1)을 첫 창부터 비교하려면 1을 줄 것.
            "전체" KPI(`EpisodeResult.kpi`)는 이 값과 무관하게 언제나 에피소드 전체다.
        pedca: True(기본) = VO STA 전원이 P-EDCA (제어 대상 시스템). False = 전원 legacy
            EDCA 기준선.
        name: 결과 키. None이면 `S1-n{num_sta}-{vo_msdu_bytes}B`에 **기본과 다른 이 함수의
            인자만** 꼬리로 붙인다 — `-edca`(pedca=False), `-e{길이}s`(5 s가 아닐 때),
            `-w{창}ms`(1 s가 아닐 때 — 결정 간격 비교 축), `-wu{n}`(warmup). intel_kwargs로
            설정을 바꾸면 이름을 직접 줄 것 — 기본 이름은 그 차이를 싣지 않는다.
        **intel_kwargs: `intel_1144_config`의 나머지 인자 (`num_vo`, `bandwidth_mhz`,
            `qsrc_threshold`, `enforce_psrc_limit`). seed·sim_time_us·pedca는 여기서 정하므로
            받지 않는다.

    Returns:
        구간이 `steady` 하나인 `ScenarioSpec`.

    인자 오류는 **스펙을 만들 때** 드러난다 — seed 0으로 설정을 한 번 만들어 본다(시뮬레이션은
    돌리지 않는다). 수백 에피소드를 띄운 뒤 첫 작업에서 터지는 것보다 낫다.
    """
    clash = [k for k in _S1_MANAGED_KWARGS if k in intel_kwargs]
    if clash:
        raise TypeError(
            f"s1_intel: {clash} 는 하네스가 정하는 인자다 — seed는 run_matrix의 seed 축, "
            "sim_time_us는 episode_us, pedca는 pedca= 로 줄 것"
        )
    if not _is_int(window_us) or window_us <= 0:
        raise ValueError(f"s1_intel: window_us={window_us!r} 는 양의 int여야 한다")
    if not _is_int(episode_us) or episode_us <= 0:
        raise ValueError(f"s1_intel: episode_us={episode_us!r} 는 양의 int여야 한다")
    if not _is_int(warmup_windows) or warmup_windows < 0:
        raise ValueError(
            f"s1_intel: warmup_windows={warmup_windows!r} 는 0 이상의 int여야 한다"
        )
    start_us = warmup_windows * window_us
    if start_us >= episode_us:
        raise ValueError(
            f"s1_intel: warmup {warmup_windows}창({start_us} us)이 에피소드 "
            f"{episode_us} us를 다 덮는다 — KPI 구간이 남지 않는다"
        )

    build = functools.partial(
        _build_s1_intel,
        num_sta=num_sta,
        vo_msdu_bytes=vo_msdu_bytes,
        episode_us=episode_us,
        pedca=pedca,
        intel_kwargs=dict(intel_kwargs),
    )
    build(0)  # 인자 검증만 (위 독스트링). 설정 생성은 시뮬레이션이 아니라 즉시 끝난다.

    if name is None:
        name = f"S1-n{num_sta}-{vo_msdu_bytes}B"
        if not pedca:
            name += "-edca"
        if episode_us != 5_000_000:
            name += f"-e{episode_us / 1e6:g}s"
        if window_us != 1_000_000:
            name += f"-w{window_us / 1e3:g}ms"
        if warmup_windows:
            name += f"-wu{warmup_windows}"
    return ScenarioSpec(
        name=name,
        build=build,
        window_us=window_us,
        phases=(PhaseSpec("steady", start_us, episode_us),),
    )


# ======================================================================
# 팩토리 — S2 (비정상: STA 수 변화 8 → 16 → 8, DECISIONS.md 결정 2)
# ======================================================================
#: S2 기본 구간 — (활성 STA 수, 구간 길이 us). 구간당 6 s = 1 s 창으로 결정 6회
#: (DESIGN-agent-policy §6.1 "구간당 결정 ≥ 5회", 결정 6). 에피소드 18 s.
S2_DEFAULT_PHASES: tuple[tuple[int, int], ...] = (
    (8, 6_000_000),
    (16, 6_000_000),
    (8, 6_000_000),
)

#: s2_intel이 직접 정하는 인자. `num_vo`·`activity_windows`는 구간에서 유도한다.
_S2_MANAGED_KWARGS = ("seed", "sim_time_us", "pedca", "num_vo", "activity_windows")


@dataclass(frozen=True)
class S2Phase:
    """S2 구간 하나의 배치 — 시각과 활성 집합. id는 노드 id(1 BSS라 local index와 같다).

    활성 집합은 **같은 STA 수의 S1 설정과 같은 구성**이다: VO = `intel_num_vo(num_sta)`대,
    BE = 나머지. 역할이 local index로 정해지므로(VO = 최대 설정의 앞 `intel_num_vo(최대)`대)
    VO는 앞에서부터, BE는 최대 설정의 첫 BE(= VO 다음 index)부터 고른다.
    """

    label: str
    start_us: int
    end_us: int
    num_sta: int
    vo_ids: tuple[int, ...]
    be_ids: tuple[int, ...]

    @property
    def active_ids(self) -> tuple[int, ...]:
        return self.vo_ids + self.be_ids


def s2_phase_plan(phases=S2_DEFAULT_PHASES) -> tuple[S2Phase, ...]:
    """S2 구간 정의 `((활성 STA 수, 길이 us), ...)` → 구간별 시각·활성 집합.

    설정의 STA 수 = 구간 STA 수의 최댓값 N, 그 VO 수 V = `intel_num_vo(N)`. 구간 STA 수 n의
    활성 집합 = VO {1..v} ∪ BE {V+1..V+(n−v)} (v = `intel_num_vo(n)`). 기본 8 → 16 → 8이면
    8대 구간 = VO {1, 2} ∪ BE {5..10}(8대 S1의 VO 2·BE 6과 같은 구성), 16대 구간 = 전원.
    표(0467r1 슬라이드 5)에서 n이 커질 때 v도 BE 수도 줄지 않으므로 작은 구간의 집합은 큰
    구간 집합의 부분집합이다. 구간 label은 `p{순번}-n{STA 수}`.
    """
    phases = tuple(phases)
    if not phases:
        raise ValueError("s2: 구간(phases)이 하나도 없다 — ((STA 수, 길이 us), ...)")
    parsed = []
    for i, item in enumerate(phases):
        try:
            num_sta, duration_us = item
        except (TypeError, ValueError):
            raise ValueError(
                f"s2: phases[{i}]={item!r} 는 (활성 STA 수, 길이 us) 쌍이어야 한다"
            ) from None
        if not (_is_int(num_sta) and _is_int(duration_us)) or num_sta <= 0 or duration_us <= 0:
            raise ValueError(
                f"s2: phases[{i}]={item!r} — STA 수와 길이는 양의 int여야 한다"
            )
        parsed.append((num_sta, duration_us))
    n_max = max(n for n, _ in parsed)
    v_max = intel_num_vo(n_max)  # 표에 없는 STA 수는 여기서 ValueError
    plan = []
    t = 0
    for i, (n, duration_us) in enumerate(parsed):
        v = intel_num_vo(n)
        plan.append(
            S2Phase(
                label=f"p{i + 1}-n{n}",
                start_us=t,
                end_us=t + duration_us,
                num_sta=n,
                vo_ids=tuple(range(1, v + 1)),
                be_ids=tuple(range(v_max + 1, v_max + 1 + (n - v))),
            )
        )
        t += duration_us
    return tuple(plan)


def s2_activity_windows(plan: tuple[S2Phase, ...]) -> dict[int, list[tuple[int, int]]]:
    """구간 배치 → `BssConfig.activity_windows`. **모든 구간에서 활성인 STA는 싣지 않는다**
    (키가 없으면 항상 활성 — 그 STA는 기본 경로 그대로 돈다). 이어진 구간은 하나로 합친다."""
    n_max = max(p.num_sta for p in plan)
    windows: dict[int, list[tuple[int, int]]] = {}
    for local in range(1, n_max + 1):
        spans: list[tuple[int, int]] = []
        for phase in plan:
            if local not in phase.active_ids:
                continue
            if spans and spans[-1][1] == phase.start_us:
                spans[-1] = (spans[-1][0], phase.end_us)
            else:
                spans.append((phase.start_us, phase.end_us))
        if len(plan) and spans != [(plan[0].start_us, plan[-1].end_us)]:
            windows[local] = spans
    return windows


def _build_s2_intel(
    seed: int,
    *,
    num_sta: int,
    vo_msdu_bytes: int,
    episode_us: int,
    pedca: bool,
    activity_windows: dict,
    intel_kwargs: dict,
) -> SimConfig:
    """`s2_intel`의 build. 모듈 수준이라 `functools.partial`로 감싸면 pickle된다."""
    return intel_1144_config(
        num_sta,
        vo_msdu_bytes,
        pedca=pedca,
        seed=seed,
        sim_time_us=episode_us,
        activity_windows=activity_windows,
        **intel_kwargs,
    )


def s2_intel(
    phases=S2_DEFAULT_PHASES,
    vo_msdu_bytes: int = 160,
    *,
    window_us: int = 1_000_000,
    warmup_windows: int = 1,
    pedca: bool = True,
    name: str | None = None,
    **intel_kwargs,
) -> ScenarioSpec:
    """S2 — 비정상 시나리오 "STA 수 변화"(기본 8 → 16 → 8, 구간당 6 s). 결정 2·12.

    STA 연결·해제 기계장치 없이 **트래픽 활성 구간**으로 "없는 STA"를 흉내 낸다: 최대 STA
    수(16)로 `intel_1144_config`를 만들고, 구간마다 활성 집합 밖의 STA를 조용하게 한다
    (`BssConfig.activity_windows`, DESIGN-traffic §11 — 그 STA의 VO 플로우·BE full buffer·
    그 STA행 AP 다운링크가 멈추고 큐는 자연히 빠진다). 구간별 활성 집합은 `s2_phase_plan`:

    | 구간 (기본) | 시각 | 활성 VO | 활성 BE | = S1 구성 |
    |---|---|---|---|---|
    | `p1-n8` | [0, 6) s | {1, 2} | {5..10} | `s1_intel(8)`: VO 2 · BE 6 |
    | `p2-n16` | [6, 12) s | {1..4} | {5..16} | `s1_intel(16)`: VO 4 · BE 12 |
    | `p3-n8` | [12, 18) s | {1, 2} | {5..10} | `s1_intel(8)` |

    AP의 다운링크 BE도 활성 BE STA에게만 간다(8대 구간 6목적지 = S1 8대와 같다). P-EDCA
    멤버십은 VO STA 전원(16대 설정의 `num_pedca` 4 — 8대 구간에서는 활성 VO 2대가 P-EDCA).

    Args:
        phases: `((활성 STA 수, 구간 길이 us), ...)`. STA 수는 0467r1 표(`intel_num_vo`)에
            있어야 하고, 길이는 `window_us`의 배수여야 한다(구간 경계 = 창 경계).
        vo_msdu_bytes: ULL(VO) MSDU 크기. 기본 160 B.
        window_us: 결정 간격. 기본 1 s (결정 6).
        warmup_windows: 첫 구간에서 KPI를 빼는 **처음 창 수**. 기본 **1**(결정 12(a) — 창 0은
            어떤 정책이든 기본값으로 돈다). 첫 구간 안에 들어야 한다. 0이면 첫 구간이 0부터.
        pedca: True(기본) = VO STA 전원 P-EDCA. False = 전원 legacy EDCA(이름 꼬리 `-edca`).
        name: 결과 키. None이면 `S2-n{STA 수들}-{B}B` + 기본과 다른 인자 꼬리 — 길이가 구간당 `intel_kwargs`는 기본 이름에 실리지 않는다(`s1_intel`과 같다).
            6 s가 아니면 `-d{길이들}s`, `-edca`, `-w{창}ms`, `-wu{n}`(warm-up이 1이 아닐 때).
        **intel_kwargs: `intel_1144_config`의 나머지 인자(`bandwidth_mhz`, `qsrc_threshold`,
            `enforce_psrc_limit`). seed·sim_time_us·pedca·num_vo·activity_windows는 여기서
            정하므로 받지 않는다.

    Returns:
        구간이 `phases`마다 하나인 `ScenarioSpec`. 구간 `kpi_sta_ids` = 그 구간의 활성 VO —
        쉬는 VO STA(표본 0개)가 최악 STA KPI를 NaN으로 만들지 않는다. 에피소드 = 구간 길이 합.

    인자 오류는 스펙을 만들 때 드러난다(seed 0으로 설정을 한 번 만들고 `check_config`까지 본다).
    """
    clash = [k for k in _S2_MANAGED_KWARGS if k in intel_kwargs]
    if clash:
        raise TypeError(
            f"s2_intel: {clash} 는 하네스가 정하는 인자다 — seed는 run_matrix의 seed 축, "
            "sim_time_us는 구간 길이의 합, pedca는 pedca=, num_vo·activity_windows는 phases에서 "
            "유도된다(0467r1 표)"
        )
    if not _is_int(window_us) or window_us <= 0:
        raise ValueError(f"s2_intel: window_us={window_us!r} 는 양의 int여야 한다")
    if not _is_int(warmup_windows) or warmup_windows < 0:
        raise ValueError(
            f"s2_intel: warmup_windows={warmup_windows!r} 는 0 이상의 int여야 한다"
        )
    plan = s2_phase_plan(phases)
    for phase in plan:
        if (phase.end_us - phase.start_us) % window_us:
            raise ValueError(
                f"s2_intel: 구간 {phase.label!r}의 길이 {phase.end_us - phase.start_us} us가 "
                f"창 {window_us} us의 배수가 아니다 — 구간 경계는 창 경계여야 한다"
            )
    warmup_us = warmup_windows * window_us
    if warmup_us >= plan[0].end_us:
        raise ValueError(
            f"s2_intel: warm-up {warmup_windows}창({warmup_us} us)이 첫 구간 {plan[0].label!r} "
            f"({plan[0].end_us} us)을 다 덮는다 — 첫 구간의 KPI가 남지 않는다"
        )
    episode_us = plan[-1].end_us
    num_sta = max(p.num_sta for p in plan)

    build = functools.partial(
        _build_s2_intel,
        num_sta=num_sta,
        vo_msdu_bytes=vo_msdu_bytes,
        episode_us=episode_us,
        pedca=pedca,
        activity_windows=s2_activity_windows(plan),
        intel_kwargs=dict(intel_kwargs),
    )

    if name is None:
        name = "S2-n" + "-".join(str(p.num_sta) for p in plan) + f"-{vo_msdu_bytes}B"
        durations = [p.end_us - p.start_us for p in plan]
        if any(d != 6_000_000 for d in durations):
            name += "-d" + "-".join(f"{d / 1e6:g}" for d in durations) + "s"
        if not pedca:
            name += "-edca"
        if window_us != 1_000_000:
            name += f"-w{window_us / 1e3:g}ms"
        if warmup_windows != 1:
            name += f"-wu{warmup_windows}"
    spec = ScenarioSpec(
        name=name,
        build=build,
        window_us=window_us,
        phases=tuple(
            PhaseSpec(
                phase.label,
                warmup_us if i == 0 else phase.start_us,
                phase.end_us,
                kpi_sta_ids=phase.vo_ids,
            )
            for i, phase in enumerate(plan)
        ),
    )
    # 인자 검증 (s1_intel과 같은 이유). 설정 생성은 즉시 끝난다 — 시뮬레이션은 돌리지 않는다.
    spec.check_config(build(0), 0)
    return spec


# ======================================================================
# 팩토리 — S3 (VO·BE 활성 수 독립 전환, 결정 22 1단계)
# ======================================================================
#: 내부 작업 사양 §3.1: 최대 VO 12·BE 12, 구간당 6 s.
S3A_DEFAULT_PHASES: tuple[tuple[int, int, int], ...] = (
    (4, 12, 6_000_000), (12, 12, 6_000_000), (4, 12, 6_000_000),
)
S3B_DEFAULT_PHASES: tuple[tuple[int, int, int], ...] = (
    (12, 12, 6_000_000), (12, 0, 6_000_000), (12, 12, 6_000_000),
)
_S3_MANAGED_KWARGS = (
    "seed", "sim_time_us", "num_sta", "num_vo", "activity_windows",
)


@dataclass(frozen=True)
class S3Phase:
    """최대 VO 1–12·BE 13–24 안에서 독립적으로 고른 활성 집합과 반열린 시각 구간."""

    label: str
    start_us: int
    end_us: int
    num_active_vo: int
    num_active_be: int
    vo_ids: tuple[int, ...]
    be_ids: tuple[int, ...]

    @property
    def active_ids(self) -> tuple[int, ...]:
        """그 구간에 트래픽을 생성하는 non-AP STA id."""
        return self.vo_ids + self.be_ids


def s3_phase_plan(phases=S3A_DEFAULT_PHASES) -> tuple[S3Phase, ...]:
    """`((활성 VO 수, 활성 BE 수, 길이 us), ...)`를 S3 배치로 편다.

    최대 설정은 항상 24 STA(VO 1–12, BE 13–24)다. 각 역할에서 앞 id부터 켠다.
    VO는 KPI 모집단이 비지 않게 1–12, BE는 0–12, 길이는 양의 int여야 한다.
    창 정렬은 `s3_density_intel`이 검사한다. 0 VO 구간의 지표는 정의하지 않는다.
    """
    try:
        phases = tuple(phases)
    except TypeError:
        raise ValueError("s3: phases는 (활성 VO 수, 활성 BE 수, 길이 us) 목록이어야 한다") from None
    if not phases:
        raise ValueError("s3: 구간(phases)이 하나도 없다")
    plan = []
    start_us = 0
    for i, item in enumerate(phases):
        try:
            num_vo, num_be, duration_us = item
        except (TypeError, ValueError):
            raise ValueError(
                f"s3: phases[{i}]={item!r} 는 (활성 VO 수, 활성 BE 수, 길이 us) 셋이어야 한다"
            ) from None
        if not (_is_int(num_vo) and 1 <= num_vo <= 12):
            raise ValueError(f"s3: phases[{i}] 활성 VO 수 {num_vo!r} 는 1–12의 int여야 한다")
        if not (_is_int(num_be) and 0 <= num_be <= 12):
            raise ValueError(f"s3: phases[{i}] 활성 BE 수 {num_be!r} 는 0–12의 int여야 한다")
        if not _is_int(duration_us) or duration_us <= 0:
            raise ValueError(f"s3: phases[{i}] 길이 {duration_us!r} 는 양의 int여야 한다")
        plan.append(S3Phase(
            label=f"p{i + 1}-vo{num_vo}-be{num_be}",
            start_us=start_us,
            end_us=start_us + duration_us,
            num_active_vo=num_vo,
            num_active_be=num_be,
            vo_ids=tuple(range(1, num_vo + 1)),
            be_ids=tuple(range(13, 13 + num_be)),
        ))
        start_us += duration_us
    return tuple(plan)


def s3_activity_windows(plan: tuple[S3Phase, ...]) -> dict[int, list[tuple[int, int]]]:
    """S3 배치를 활성 구간으로 변환한다. 한 번도 켜지지 않는 STA는 빈 목록으로 끈다.

    모든 구간에서 켜진 STA는 키를 생략하고 이어진 구간은 합친다(S2와 같은 의미).
    최대 활성 수로 노드 수를 줄이지 않는다 — 조성별 정적 실행도 같은 24 STA를 쓴다.
    """
    if not plan:
        raise ValueError("s3: 구간 배치가 하나도 없다")
    windows = {}
    for local in range(1, 25):
        spans = []
        for phase in plan:
            if local in phase.active_ids:
                if spans and spans[-1][1] == phase.start_us:
                    spans[-1] = (spans[-1][0], phase.end_us)
                else:
                    spans.append((phase.start_us, phase.end_us))
        if spans != [(plan[0].start_us, plan[-1].end_us)]:
            windows[local] = spans
    return windows


def _build_s3_density_intel(
    seed: int,
    *,
    vo_msdu_bytes: int,
    episode_us: int,
    pedca: bool,
    activity_windows: dict,
    intel_kwargs: dict,
) -> SimConfig:
    """S3 빌더. 모듈 수준 partial이라 spawn 작업에 pickle할 수 있다."""
    return intel_1144_config(
        24, vo_msdu_bytes, pedca=pedca, seed=seed, sim_time_us=episode_us,
        num_vo=12, activity_windows=activity_windows, **intel_kwargs,
    )


def s3_density_intel(
    phases=S3A_DEFAULT_PHASES,
    vo_msdu_bytes: int = 160,
    *,
    window_us: int = 1_000_000,
    warmup_windows: int = 1,
    pedca: bool = True,
    name: str | None = None,
    **intel_kwargs,
) -> ScenarioSpec:
    """S3 — VO 참여자 수와 BE 부하를 독립적으로 바꾸는 선택적 새 시나리오.

    내부 작업 사양 §3.1의 S3a·S3b를 `phases`로 받는다. 최대 설정은
    `intel_1144_config(24, num_vo=12)`로 고정한다(VO STA에는 배경 BE 없음).
    AP 다운링크도 기존 ActivityGate로 활성 BE STA에게만 생성된다. 구간 끝은
    도착만 끄므로 큐와 진행 중 전송은 자연히 빠지며, STA 역할·멤버십은 유지된다.

    길이는 창의 배수, warm-up은 첫 구간에만 적용한다. KPI 모집단은 구간의 활성
    VO다. 설정을 바꾸는 `intel_kwargs`는 이름에 자동 반영되지 않으므로 name도 줄 것.
    기본 구간 6 s·창 1 s·warm-up 1창은 같은 문서 §3.1의 사양이다. 기존 S1·S2와
    기본 시뮬레이터 경로는 수정하지 않는다. 반환 시 설정·경계를 바로 검증한다.
    """
    clash = [k for k in _S3_MANAGED_KWARGS if k in intel_kwargs]
    if clash:
        raise TypeError(f"s3_density_intel: {clash} 는 하네스가 정하는 인자다")
    if not _is_int(window_us) or window_us <= 0:
        raise ValueError(f"s3_density_intel: window_us={window_us!r} 는 양의 int여야 한다")
    if not _is_int(warmup_windows) or warmup_windows < 0:
        raise ValueError(f"s3_density_intel: warmup_windows={warmup_windows!r} 는 0 이상의 int여야 한다")
    if not isinstance(pedca, bool):
        raise TypeError("s3_density_intel: pedca는 bool이어야 한다")
    plan = s3_phase_plan(phases)
    for phase in plan:
        if (phase.end_us - phase.start_us) % window_us:
            raise ValueError(f"s3_density_intel: 구간 {phase.label!r} 길이는 창의 배수여야 한다")
    warmup_us = warmup_windows * window_us
    if warmup_us >= plan[0].end_us:
        raise ValueError("s3_density_intel: warm-up이 첫 구간을 다 덮는다 — KPI가 남지 않는다")
    episode_us = plan[-1].end_us
    build = functools.partial(
        _build_s3_density_intel, vo_msdu_bytes=vo_msdu_bytes, episode_us=episode_us,
        pedca=pedca, activity_windows=s3_activity_windows(plan), intel_kwargs=dict(intel_kwargs),
    )
    if name is None:
        name = "S3-" + "-".join(f"vo{p.num_active_vo}be{p.num_active_be}" for p in plan)
        name += f"-{vo_msdu_bytes}B"
        durations = [p.end_us - p.start_us for p in plan]
        if any(d != 6_000_000 for d in durations):
            name += "-d" + "-".join(f"{d / 1e6:g}" for d in durations) + "s"
        if not pedca:
            name += "-edca"
        if window_us != 1_000_000:
            name += f"-w{window_us / 1e3:g}ms"
        if warmup_windows != 1:
            name += f"-wu{warmup_windows}"
    spec = ScenarioSpec(
        name=name, build=build, window_us=window_us,
        phases=tuple(PhaseSpec(
            p.label, warmup_us if i == 0 else p.start_us, p.end_us, kpi_sta_ids=p.vo_ids,
        ) for i, p in enumerate(plan)),
    )
    spec.check_config(build(0), 0)
    return spec


def s3_static_intel(
    num_active_vo: int,
    num_active_be: int,
    vo_msdu_bytes: int = 160,
    *,
    episode_us: int = 18_000_000,
    window_us: int = 1_000_000,
    warmup_windows: int = 1,
    pedca: bool = True,
    name: str | None = None,
    **intel_kwargs,
) -> ScenarioSpec:
    """S3 조성 하나를 고정한 선택 실행. 최대 24 STA·id·활성 게이트는 전환 실행과 같다.

    기본 18 s는 내부 작업 사양 §3.3의 정적 셀 사양이다. 같은 생성 경로를
    써서 lifetime·다운링크 목적지·숨은 비활성 STA도 전환 실행의 해당 조성과 같다.
    """
    return s3_density_intel(
        ((num_active_vo, num_active_be, episode_us),), vo_msdu_bytes,
        window_us=window_us, warmup_windows=warmup_windows, pedca=pedca, name=name,
        **intel_kwargs,
    )
