"""결정 112 — 메뉴 RL 학습 에피소드·검증 시나리오의 3GPP TR 38.838 Model 1 판(`train_menu_rl.py --traffic tr38838m1`).

무엇을 하나
-----------
결정 112(2026-11-10): 메뉴 RL을 3GPP TR 38.838 AR 상향 영상 Model 1 트래픽(`tr38838m1`, 지터 끔 — 결정 102)으로 학습한다. 학습 설정은 본 학습
(결정 94–96)과 같고 **VO 트래픽만** 바꾼다. 그래서 이 모듈은 16000 B 학습 모듈(`menu_rl_s3train.py`)의 배치·시각·선택지를 그대로 쓰고 VO 플로우만
`tr38838_inputs.Tr38838Model1Flow`로 바꾼다:

- **학습 에피소드**(결정 79): `menu_rl_s3train.s3train_layout`(warm-up 1 s + 조성 A 3.5 s + 조성 B 3.5 s, A·B 순서쌍)과 같은 기반 빌더
  `harness.spec.s3_density_intel`(24 STA, VO 1–12·BE 13–24, BE TXOP U[1500, 5000] µs, 활동 일정)에 VO 플로우만 교체
  (`tr38838_inputs._build_tr38838` — 3GPP S3 상한·평가 빌더 `tr38838_inputs.make_s3_scenario`와 같은 교체 함수). 결정 시각(500 ms 결정, 1 s
  관측 창 — 결정 38)·env 선택지(관측 v3·보상 v3·결정 67 대체·활성 P-EDCA 지원 기준)는 학습 스크립트가 준 것 그대로.
- **검증 시나리오**(결정 61·80, 보고 전용): S3a·S3b 18 s = **3GPP 평가와 같은 빌더** `tr38838_inputs.make_s3_scenario(traffic="tr38838m1")` +
  같은 결정 시각·env 선택지(평가 러너 `eval_menu_rl_s3_tr.build_scenario`와 같은 것에서 채널 기록 감쌈만 뺀 것 — 16000 B 검증
  `menu_rl_s3train.validation_scenario`가 평가 빌더 `s3_spread_measure.make_scenario`에 env 선택지만 얹는 것과 같은 관계). 검증 seed 24–28.
- **워커 시나리오 설명**: `scenario_from_params`가 `traffic` 키가 **없으면** `menu_rl_s3train.scenario_from_params`를 그대로 부른다 —
  16000 B 학습(기본)의 작업 JSON·시나리오는 이 모듈이 생기기 전과 같다. `traffic = "tr38838m1"`이면 이 모듈의 빌더.

왜 새 파일인가
--------------
`menu_rl_s3train.py`는 RL S3 평가 러너(`eval_menu_rl_s3.SOURCE_FILES`)와 3GPP 러너 계획이 소스 SHA로 고정한다(`tests/test_tr38838_traffic.py`
`FROZEN_SOURCES`). 한 글자라도 고치면 끝난 계획으로 `run`을 다시 할 수 없으므로 읽고 부르기만 하고 3GPP 선택지는 여기서 감싼다.
`tr38838_inputs.py`(3GPP 러너가 고정)도 부르기만 한다.

관측 처리 상수 (DECISIONS 열린 결정 "3GPP로 학습하는 RL의 관측 처리 상수" — 권고 (나) 전제)
------------------------------------------------------------------------------------------
TabularQ 칸 경계·DQN 표준화·지연 대체값 16,000 µs·보상 지연 척도는 `pedca_sim.agent.menu_rl`의 16000 B 상수 그대로다(동결 정책과 같은 입력 처리 —
바뀌는 것은 학습 트래픽 하나). 3GPP 분포로 다시 잡는 경로((가))는 만들지 않았다. `pedca_sim/`은 고치지 않는다.

학습 설정(`config.json`)의 표시
------------------------------
`s3train` 절에서 16000 B의 `vo_msdu_bytes`·`arrival = "spread"`를 빼고 `traffic = "tr38838m1"`·`arrival = "burst"`·`jitter = false`·
`traffic_params`(`Tr38838Model1Flow.params()` — TR 수치 전부)를 싣는다(`s3train_config_tr`). 검증 절에도 `traffic`. 16000 B 학습의 설정은 이
표시가 없다(키를 더하지 않는다 — 기본 경로 바이트 불변). `--resume`은 `s3train` 절을 비교하므로 트래픽이 다른 설정을 거부하고, 16000 B 평가 러너
(`eval_menu_rl_s3.check_training_config`)는 `s3train.vo_msdu_bytes`가 없어 3GPP 학습 체크포인트를 거부한다.

예상 시간
---------
3GPP 1회의 벽시계 = 16000 B 같은 길이 실행의 0.6–0.8배(`s3_tr38838.TR_RATIO` — DESIGN-agent-policy §7.21 스모크: 개발 기계 PyPy 3GPP 41.7 s 대 16000 B
54–72 s). 학습 드라이버의 16000 B 모형(`train_menu_rl.S3T_COST_S_PER_SIM_S`)에 이 비를 곱한다(`COST_RATIO`).
"""

from __future__ import annotations

import functools
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import menu_rl_s3train as s3t  # noqa: E402  (16000 B 학습 모듈 — 읽기·호출만, 소스 SHA 고정)
from experiments import tr38838_inputs as tri  # noqa: E402  (3GPP 플로우·빌더 — 읽기·호출만, 소스 SHA 고정)
from pedca_sim.agent.env import EnvOptions  # noqa: E402

#: 학습 트래픽 선택지 — `spread16000`(결정 32의 16000 B 펼쳐 넣기, 기본) / `tr38838m1`(결정 102 Model 1, 결정 112).
TRAFFIC_SPREAD16000 = tri.TRAFFIC_SPREAD16000
TRAFFIC_TR38838M1 = tri.TRAFFIC_TR38838M1
TRAINING_TRAFFICS = (TRAFFIC_SPREAD16000, TRAFFIC_TR38838M1)
#: 결정 102: 지터 끔(켬 경로는 3GPP 1단계의 플래그로만 있다 — 학습에는 쓰지 않는다).
JITTER = False
#: 3GPP 1회 / 16000 B 1회 벽시계 비(`s3_tr38838.TR_RATIO`와 같은 값 — 모듈 독스트링 "예상 시간"; 시험이 같은지 본다).
COST_RATIO = (0.6, 0.8)
#: 시나리오 이름 꼬리표(`tr38838_inputs.traffic_suffix` — 3GPP S3 시나리오 `S3a-tr38838m1`과 같은 꼬리표).
NAME_SUFFIX = tri.traffic_suffix(JITTER)


def traffic_params() -> dict:
    """3GPP 플로우의 기록용 파라미터(`Tr38838Model1Flow.params()` — 계획·설정이 트래픽 상수를 함께 고정한다)."""
    return tri.Tr38838Model1Flow(JITTER).params()


def s3train_scenario_tr(
    a: str,
    b: str,
    *,
    warmup_us: int = s3t.WARMUP_US,
    phase_us: int = s3t.PHASE_US,
    window_us: int = s3t.DECISION_US,
    env_options: EnvOptions | None = s3t.S3T_ENV,
):
    """결정 79의 학습 에피소드 — 16000 B판(`menu_rl_s3train.s3train_scenario`)과 같은 배치·기반 빌더·결정 시각, VO 플로우만 3GPP Model 1."""
    from pedca_sim.harness.spec import s3_density_intel

    if warmup_us % window_us or phase_us % window_us:
        raise ValueError(f"warm-up {warmup_us}·구간 {phase_us} us는 결정 간격 {window_us} us의 배수여야 한다")
    layout = s3t.s3train_layout(a, b, warmup_us=warmup_us, phase_us=phase_us)
    name = (f"S3T-{a}-{b}" + ("" if (warmup_us, phase_us) == (s3t.WARMUP_US, s3t.PHASE_US) else f"-wu{warmup_us}-p{phase_us}")
            + NAME_SUFFIX)
    base = s3_density_intel(layout, vo_msdu_bytes=tri.NOMINAL_FRAME_BYTES, window_us=window_us,
                            warmup_windows=warmup_us // window_us, name=name)
    spec = replace(base, build=functools.partial(tri._build_tr38838, build=base.build, jitter=JITTER), env_options=env_options)
    spec.check_config(spec.build(0), 0)
    return spec


def validation_scenario_tr(name: str, *, episode_us: int = s3t.VALIDATION_EPISODE_US, warmup_us: int = s3t.WARMUP_US,
                           window_us: int = s3t.DECISION_US, env_options: EnvOptions | None = s3t.S3T_ENV):
    """검증 시나리오 = S3a·S3b 3GPP(`tr38838_inputs.make_s3_scenario` — 3GPP 평가와 같은 빌더) + 결정 시각·env 선택지."""
    return replace(tri.make_s3_scenario(name, traffic=TRAFFIC_TR38838M1, episode_us=episode_us, warmup_us=warmup_us,
                                        window_us=window_us, jitter=JITTER),
                   env_options=env_options)


def scenario_from_params(params: dict):
    """워커가 받는 시나리오 설명(dict) → `ScenarioSpec`. 학습 마스터와 PyPy 워커(`menu_rl_worker.py`)가 같은 함수를 쓴다.

    `traffic` 키가 없으면 16000 B(기본) — `menu_rl_s3train.scenario_from_params` 그대로(S3T·S3V·S1·S2). `traffic = "tr38838m1"`이면
    `{"kind": "S3T"|"S3V", ...}`(키는 16000 B와 같다)를 이 모듈의 빌더로. 그 밖의 트래픽 값이나 3GPP의 S1·S2는 거부한다.
    """
    traffic = params.get("traffic")
    if traffic is None:
        return s3t.scenario_from_params(params)
    if traffic != TRAFFIC_TR38838M1:
        raise ValueError(f"시나리오 설명의 traffic은 {TRAFFIC_TR38838M1!r}만 싣는다(16000 B는 키 없음): {traffic!r}")
    env = params.get("env_options")
    env_options = None if env is None else EnvOptions(**env)
    kind = params["kind"]
    if kind == "S3T":
        return s3train_scenario_tr(params["a"], params["b"], warmup_us=params["warmup_us"], phase_us=params["phase_us"],
                                   window_us=params["window_us"], env_options=env_options)
    if kind == "S3V":
        return validation_scenario_tr(params["name"], episode_us=params["episode_us"], warmup_us=params["warmup_us"],
                                      window_us=params["window_us"], env_options=env_options)
    raise ValueError(f"3GPP 트래픽 학습은 S3T·S3V만 있다(받은 종류 {kind!r})")


def s3train_config_tr(base: dict) -> dict:
    """16000 B `s3train` 설정 절(`train_menu_rl.s3train_config`) → 3GPP 판: `vo_msdu_bytes`·`arrival`을 빼고 트래픽 표시를 더한다(모듈 독스트링)."""
    if base.get("arrival") != "spread" or base.get("vo_msdu_bytes") != s3t.VO_MSDU_BYTES:
        raise ValueError("s3train_config_tr: 16000 B s3train 설정 절이 아니다")
    out = {k: v for k, v in base.items() if k not in ("vo_msdu_bytes", "arrival")}
    out.update(traffic=TRAFFIC_TR38838M1, arrival="burst", jitter=JITTER, traffic_params=traffic_params())
    return out


def training_traffic_of_config(cfg: dict) -> str:
    """학습 설정 → 학습 트래픽 이름. `s3train` 절에 `traffic`이 없으면 16000 B(이 모듈 이전의 설정 포함)."""
    s3 = cfg.get("s3train") or {}
    return s3.get("traffic", TRAFFIC_SPREAD16000)


#: 3GPP 학습 config의 `s3train` 절에서 확인하는 값(본 학습과 같은 배치 + 3GPP 표시) — 평가 러너(`eval_menu_rl_s3_trt`)가 쓴다.
#: 16000 B의 `eval_menu_rl_s3.EXPECTED_S3TRAIN`(warm-up·16000 B·펼쳐 넣기·BE TXOP)에 대응하고, 결정 79 배치(조성 순서쌍 6개·구간 3.5 s)와
#: 시뮬레이션 seed 기준도 함께 본다(깨뜨리기 2026-11-10: 16000 B 확인은 `--s3-phase-s`로 줄인 배치를 거르지 않는다 — 3GPP 확인은 거른다).
def expected_s3train_tr() -> dict:
    from pedca_sim.agent.menu_train import S3T_SIM_SEED_BASE

    return dict(pairs=[list(p) for p in s3t.S3T_PAIRS], warmup_us=s3t.WARMUP_US, phase_us=s3t.PHASE_US,
                sim_seed_base=S3T_SIM_SEED_BASE, traffic=TRAFFIC_TR38838M1, arrival="burst", jitter=JITTER, be_txop_us=[1500, 5000],
                traffic_params=traffic_params())
