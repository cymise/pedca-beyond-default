"""메뉴 RL 학습의 틱 가속 배선(`train_menu_rl.py --tick-accel`) — 결정 164의 세 플래그를 학습·검증 에피소드에 건다.

무엇을 하나
-----------
결정 164(2026-11-26)로 main에 들어온 틱 가속 플래그 셋 — `SimConfig.schedule_traffic`(트래픽 도착 예약)·`skip_stable_rx`(안정 수신 검사
생략)·`jump_mac_events`(다음 MAC 사건으로 이동) — 은 기본 끔이고, 학습 스크립트에서 켜는 배선은 그 결정에 들어 있지 않았다(결정 164 비고).
이 모듈이 그 배선이다. `experiments/benchmark_tick_cost.py`(`--mode events`)와 같은 방식으로, 시나리오 설명(dict)에서 만든 `ScenarioSpec`의
`build(seed)`를 감싸 만든 `SimConfig`에 세 플래그를 모두 켠다. 시뮬레이터(`pedca_sim/`)는 고치지 않는다.

- **시나리오 설명의 표시**: `{"tick_accel": true}`. 학습 마스터가 `--tick-accel`일 때만 싣는다(`train_menu_rl.scenario_params`). 키가 없으면
  `menu_rl_s3train_tr.scenario_from_params`를 그대로 부른 결과(같은 객체 경로)라, 끈 학습의 작업 JSON·시나리오는 이 모듈 전과 같다.
- **마스터와 워커가 같은 함수**: 학습 마스터(이 인터프리터의 실행기·프로세스 풀, 실행 전 점검)와 외부 워커(`menu_rl_worker.py` — PyPy)가 모두
  `scenario_from_params`를 쓴다. 그래서 PyPy 워커도 작업 JSON의 표시만으로 플래그를 건다.
- **pickle**: 감싼 `build`는 모듈 수준 함수의 `functools.partial`이라 프로세스 풀(spawn)로도 넘어간다.
- 플래그는 시뮬레이터가 단일 BSS·전원 가청 ideal 위상에서만 쓴다(`pedca_sim/simulator.py`의 `_fast_topology` — 그 밖이면 무시). s3train(S3T·S3V)이
  그 위상이다. 결과가 끈 것과 바이트 단위로 같은지는 결정 164의 대조 시험(`tests/test_tick_cost_crosscheck.py`)과 DQN 2라운드 학습 대조(결정 131
  절차 — experiments/README "메뉴 RL 학습 선택지")로 확인한다.

왜 새 파일인가
--------------
`menu_rl_s3train.py`·`menu_rl_s3train_tr.py`는 평가 러너 계획이 소스 SHA로 고정한다(`eval_menu_rl_s3.SOURCE_FILES`,
`eval_menu_rl_s3_trt.EXTRA_SOURCES`). 한 글자라도 고치면 끝난 계획으로 `run`을 다시 할 수 없으므로 읽고 부르기만 하고 여기서 감싼다.
"""

from __future__ import annotations

import functools
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import menu_rl_s3train_tr as s3tr  # noqa: E402  (읽기·호출만 — 소스 SHA 고정)

__all__ = ["TICK_ACCEL_FLAGS", "TICK_ACCEL_KEY", "scenario_from_params", "tick_accel_build", "with_tick_accel"]

#: 시나리오 설명(dict)의 틱 가속 표시 키 — 켰을 때만 싣고 값은 언제나 True.
TICK_ACCEL_KEY = "tick_accel"
#: 결정 164의 세 플래그(`pedca_sim.config.SimConfig`, 기본 끔). `benchmark_tick_cost.py --mode events`와 같은 조합 — 셋 모두 켠다.
TICK_ACCEL_FLAGS = ("schedule_traffic", "skip_stable_rx", "jump_mac_events")


def tick_accel_build(seed: int, *, build):
    """`build(seed)`로 만든 `SimConfig`에 결정 164의 세 플래그를 켜서 돌려준다(그 밖의 값은 그대로)."""
    config = build(seed)
    for name in TICK_ACCEL_FLAGS:
        setattr(config, name, True)
    return config


def with_tick_accel(spec):
    """`ScenarioSpec` → 같은 시나리오에서 `build`만 틱 가속으로 감싼 것(이름·창·구간·env 선택지는 그대로 — 결과 키가 같다)."""
    return replace(spec, build=functools.partial(tick_accel_build, build=spec.build))


def scenario_from_params(params: dict):
    """워커가 받는 시나리오 설명(dict) → `ScenarioSpec`. 학습 마스터와 외부 워커(`menu_rl_worker.py`)가 같은 함수를 쓴다.

    `tick_accel` 키가 없으면 `menu_rl_s3train_tr.scenario_from_params(params)` 그대로. 있으면 값이 True여야 하고(False를 싣는 일은 없다 —
    끈 학습은 키를 싣지 않는다), 키를 뺀 설명으로 같은 시나리오를 만든 뒤 `build`를 감싼다.
    """
    if TICK_ACCEL_KEY not in params:
        return s3tr.scenario_from_params(params)
    if params[TICK_ACCEL_KEY] is not True:
        raise ValueError(f"시나리오 설명의 {TICK_ACCEL_KEY}는 true만 싣는다(끄면 키 없음): {params[TICK_ACCEL_KEY]!r}")
    rest = {k: v for k, v in params.items() if k != TICK_ACCEL_KEY}
    return with_tick_accel(s3tr.scenario_from_params(rest))
