"""RL 학습용 S3 에피소드(결정 79)와 검증 시나리오 — 메뉴 RL 학습(`train_menu_rl.py --scenario s3train`)이 쓴다.

## 학습 에피소드 (결정 79, 결정 43 ③ 세부)

8 s = **warm-up 1 s + 조성 A 3.5 s + 조성 B 3.5 s**. A·B는 S3 조성 셋 {VO4·BE12, VO12·BE12, VO12·BE0} 중 **서로 다른 둘을 순서까지
무작위로**(순서쌍 6개 중 균등) 고른다. warm-up 동안도 A가 활성이다(S3 빌더 `s3_density_intel`은 warm-up을 첫 구간 안에 둔다 — S3a·S3b와
같다). 트래픽은 S3 시나리오가 만드는 그대로다: 24 STA(VO 1–12, BE 13–24, AP 0, `intel_1144_config`), VO는 16000 B **펼쳐 넣기**
(11조각을 909 µs 간격, `burst_spread_inputs.BurstSpreadFlow("spread", 8 s)`), BE TXOP U[1500, 5000] µs(1144r1 설정의 무작위 TXOP),
활동 일정(게이트)으로 조성을 바꾼다. 빌더는 결정 32의 S3 펼쳐 넣기와 같은 것을 다시 쓴다 — `harness.spec.s3_density_intel(구간 배치)` +
`s3_spread_measure._build_spread`(VO 플로우만 펼쳐 넣기로). 구간 길이만 (A 4.5 s(warm-up 포함), B 3.5 s)다.

결정 시각은 결정 38: 500 ms 결정, 관측·보상은 최근 1 s 미끄럼 창(첫 결정 1 s = warm-up 끝). 결정 14번(T = 1.0 … 7.5 s) = 전이 14개,
A 구간 7결정(첫 결정 T = 1.0 s = warm-up 끝)·B 구간 7결정(결정 79 비고 "구간당 7결정"). env 선택지: 관측 v3·보상 v3·결정 67 대체 켬(학습 스크립트가
고정한다).

## 검증 시나리오 (결정 61·80 — 학습 곡선 보고 전용)

S3a·S3b 18 s(평가와 같은 시나리오 — `s3_spread_measure.make_scenario`, 결정 32) × 검증 seed 24–28, 같은 결정 시각·env 선택지. 학습에
쓰지 않고(조기 종료·체크포인트 선택 없음, 결정 80) 곡선만 적는다.

이 모듈은 실험 쪽(experiments/)에 둔다 — 펼쳐 넣기 플로우와 S3 펼쳐 넣기 빌더가 experiments/에 있고, `pedca_sim`은 experiments를
import하지 않는다. 학습 마스터와 PyPy 워커(`menu_rl_worker.py`)가 같은 함수로 시나리오를 만든다.
"""

from __future__ import annotations

import functools
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from pedca_sim.agent.env import EnvOptions  # noqa: E402
from pedca_sim.agent.rl_series import S3_COMPOSITIONS  # noqa: E402

#: 결정 79의 조성 셋 (S3 조성 — `cwds_screen.COMPOSITIONS`·`rl_series.S3_COMPOSITIONS`와 같다).
S3T_COMPOSITIONS: tuple[str, ...] = ("vo4_be12", "vo12_be12", "vo12_be0")
#: 서로 다른 조성의 순서쌍 6개 (결정 79 "순서 포함").
S3T_PAIRS: tuple[tuple[str, str], ...] = tuple((a, b) for a in S3T_COMPOSITIONS for b in S3T_COMPOSITIONS if a != b)
#: 결정 79: warm-up 1 s + A 3.5 s + B 3.5 s.
WARMUP_US = 1_000_000
PHASE_US = 3_500_000
#: 결정 38: 500 ms 결정, 1 s 미끄럼 관측·보상 창.
DECISION_US = 500_000
OBS_WINDOW_US = 1_000_000
#: 16000 B = 11조각(10 × 1500 + 1000, `burst_spread_inputs.FRAGMENT_BYTES`).
VO_MSDU_BYTES = 16_000
#: 학습 env 선택지 — 관측 v3(결정 34·35·54)·보상 v3(결정 75·77)·결정 67 대체·결정 38 창.
S3T_ENV = EnvOptions(obs_window_us=OBS_WINDOW_US, obs_v3=True, reward="v3", worst_p95_queue_age=True)
#: 검증 seed (결정 61 비고: 학습량 조정이 필요하면 24–28을 따로). 평가 seed 19–23(결정 55)과 겹치지 않는다.
VALIDATION_SEEDS: tuple[int, ...] = (24, 25, 26, 27, 28)
VALIDATION_SCENARIOS: tuple[str, ...] = ("S3a", "S3b")
VALIDATION_EPISODE_US = 18_000_000


def s3train_layout(a: str, b: str, *, warmup_us: int = WARMUP_US, phase_us: int = PHASE_US) -> tuple:
    """(A, B) → S3 구간 배치 `((VO_A, BE_A, warm-up + A), (VO_B, BE_B, B))`."""
    if a not in S3_COMPOSITIONS or b not in S3_COMPOSITIONS:
        raise ValueError(f"S3 조성이 아니다: {a!r}, {b!r}")
    if a == b:
        raise ValueError(f"결정 79: A·B는 서로 다른 조성이어야 한다 (받은 값 {a})")
    return ((*S3_COMPOSITIONS[a], warmup_us + phase_us), (*S3_COMPOSITIONS[b], phase_us))


def s3train_scenario(
    a: str,
    b: str,
    *,
    warmup_us: int = WARMUP_US,
    phase_us: int = PHASE_US,
    window_us: int = DECISION_US,
    env_options: EnvOptions | None = S3T_ENV,
):
    """결정 79의 학습 에피소드 시나리오 (모듈 독스트링). `env_options`는 학습 스크립트가 고정한 env 선택지."""
    from experiments import s3_spread_measure as sm
    from pedca_sim.harness.spec import s3_density_intel

    if warmup_us % window_us or phase_us % window_us:
        raise ValueError(f"warm-up {warmup_us}·구간 {phase_us} us는 결정 간격 {window_us} us의 배수여야 한다")
    layout = s3train_layout(a, b, warmup_us=warmup_us, phase_us=phase_us)
    episode_us = warmup_us + 2 * phase_us
    name = f"S3T-{a}-{b}" + ("" if (warmup_us, phase_us) == (WARMUP_US, PHASE_US) else f"-wu{warmup_us}-p{phase_us}")
    base = s3_density_intel(layout, vo_msdu_bytes=VO_MSDU_BYTES, window_us=window_us,
                            warmup_windows=warmup_us // window_us, name=name)
    spec = replace(base, build=functools.partial(sm._build_spread, build=base.build, episode_us=episode_us),
                   env_options=env_options)
    spec.check_config(spec.build(0), 0)
    return spec


def composition_at(a: str, b: str, t_us: int, *, warmup_us: int = WARMUP_US, phase_us: int = PHASE_US) -> str:
    """학습 에피소드에서 시각 t에 활성인 조성 (A: [0, warm-up + A), B: 그 뒤)."""
    return a if t_us < warmup_us + phase_us else b


def validation_scenario(name: str, *, episode_us: int = VALIDATION_EPISODE_US, warmup_us: int = WARMUP_US,
                        window_us: int = DECISION_US, env_options: EnvOptions | None = S3T_ENV):
    """검증 시나리오 = S3a·S3b 16000 B 펼쳐 넣기(`s3_spread_measure.make_scenario`, 결정 32) + 결정 시각·env 선택지."""
    from experiments import s3_spread_measure as sm

    return replace(sm.make_scenario(name, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us),
                   env_options=env_options)


def validation_composition_at(name: str, t_us: int, *, episode_us: int = VALIDATION_EPISODE_US) -> str:
    """검증 시나리오(S3a·S3b, 같은 길이 세 구간)에서 시각 t의 조성."""
    from pedca_sim.agent.rl_series import S3_SCENARIO_COMPOSITIONS

    phase_us = episode_us // 3
    return S3_SCENARIO_COMPOSITIONS[name][min(2, t_us // phase_us)]


def scenario_from_params(params: dict):
    """워커가 받는 시나리오 설명(dict) → `ScenarioSpec`. 학습 마스터와 PyPy 워커가 같은 함수를 쓴다.

    - `{"kind": "S3T", "a", "b", "warmup_us", "phase_us", "window_us", "env_options"}` — 결정 79 학습 에피소드
    - `{"kind": "S3V", "name", "episode_us", "warmup_us", "window_us", "env_options"}` — 검증(S3a·S3b)
    - `{"kind": "S1"|"S2", "task": EpisodeTask dict, "episode_us", "phase_us", "window_us", "env_options"}` — 작업 5의 S1·S2
    """
    env = params.get("env_options")
    env_options = None if env is None else EnvOptions(**env)
    kind = params["kind"]
    if kind == "S3T":
        return s3train_scenario(params["a"], params["b"], warmup_us=params["warmup_us"], phase_us=params["phase_us"],
                                window_us=params["window_us"], env_options=env_options)
    if kind == "S3V":
        return validation_scenario(params["name"], episode_us=params["episode_us"], warmup_us=params["warmup_us"],
                                   window_us=params["window_us"], env_options=env_options)
    if kind in ("S1", "S2"):
        from pedca_sim.agent.menu_train import EpisodeTask, scenario_for

        return scenario_for(EpisodeTask(**params["task"]), episode_us=params["episode_us"], phase_us=params["phase_us"],
                            window_us=params["window_us"], env_options=env_options)
    raise ValueError(f"알 수 없는 시나리오 종류 {kind!r}")


def env_options_dict(options: EnvOptions | None) -> dict | None:
    """`EnvOptions` → JSON dict (워커로 보낸다). 결정 67 플래그까지 다 싣는다(`EnvOptions.to_dict`는 끈 플래그를 뺀다).
    결정 83 ②의 `active_pedca_capable`은 켰을 때만 싣는다 — 끈 설정의 작업 JSON은 이 선택지가 생기기 전과 같다."""
    if options is None:
        return None
    out = dict(obs_window_us=options.obs_window_us, obs_v3=options.obs_v3, reward=options.reward,
               worst_p95_queue_age=options.worst_p95_queue_age)
    if options.active_pedca_capable:
        out["active_pedca_capable"] = True
    return out
