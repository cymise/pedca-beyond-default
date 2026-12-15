"""결정 71·102 — 3GPP TR 38.838 AR 상향 영상 Model 1 트래픽(AC VO)의 플로우·입력 기록·시나리오 빌더.

무엇을 하나
-----------
- **플로우** `Tr38838Model1Flow`: 60 fps 격자에 프레임 하나씩, 프레임 크기 = 절단 정규(평균 R × 10⁶ / 60 fps / 8 B), 프레임을
  1500 B 조각들로 **같은 틱에 한꺼번에** 넣는다(묶음 도착). 지터는 기본 끔(결정 102), 켬 경로는 플래그(`jitter=True`).
  전송률 R은 TR Table 5.5.2.1-1의 두 값만 받는다 — 10 Mbps(기본, 결정 102)와 20 Mbps(선택 값, 결정 118 (나) — `rate_mbps=20`).
  기본(10 Mbps) 경로의 입력 기록·`params()`는 R을 인자로 만들기 전과 바이트 단위로 같다(`tests/test_s3_tr38838_rate.py`가 고정).
- **입력 기록** `input_records`(정적)·`input_records_s3`(S3a·S3b): 시뮬레이터가 실제로 큐에 넣을 STA → 프레임 → 조각 정본 레코드를
  시뮬레이터 없이 다시 만든다(`burst_spread_inputs.input_records`·`s3_spread_measure.input_records_s3`와 같은 모양, 키 이름만
  `group_id` 대신 `frame_id`). 프레임 단위 정보(`frame_bytes`·조각 수)는 `input_data`가 따로 돌려준다.
- **시나리오 빌더** `make_static_scenario`·`make_s3_scenario`: `traffic="spread16000"`(기본)이면 기존 빌더
  (`burst_spread_inputs.make_scenario(..., "spread", "random")`·`s3_spread_measure.make_scenario`)를 **그대로 불러 그 결과를
  돌려준다**. `traffic="tr38838m1"`이면 같은 기반 설정(`s3_static_intel`·`s3_density_intel`, BE TXOP U[1500, 5000] µs 등 16000 B S3와
  같은 것)에서 VO 플로우만 이 플로우로 바꾼다.

왜 새 파일인가 (기존 빌더에 선택지를 더하지 않은 이유)
------------------------------------------------------
기존 빌더가 든 파일(`burst_spread_inputs.py`·`s3_spread_measure.py`)은 S3 상한·RL 평가·규칙 기준선 러너의 계획이 소스 SHA로
고정한다(`s3_menu_v2.SOURCE_FILES`·`eval_menu_rl_s3.SOURCE_FILES` 등). 한 글자라도 고치면 끝난 계획으로 `run`을 다시 할 수 없고
감사 대조가 갈린다. 그래서 기존 파일은 읽고 부르기만 하고, 선택지는 여기서 감싼다 — 기본 경로(`spread16000`)는 기존 함수를
그대로 부르므로 출력이 바이트 단위로 같다(`tests/test_tr38838_traffic.py`가 고정).

수치의 근거
-----------
TR 38.838 §5.5.2.1 Model 1 기본값(결정 71·102, DECISIONS.md)과 PDB 목표 99 %(결정 102 — TR §5.1.1.4). **원문 대조 완료**(2026-11-10,
3GPP TR 38.838 V17.0.0(2021-12), 3gpp.org `38838-h00.zip`): Table 5.5.2.1-1(AR UL Model 1 — 크기는 §5.1.1.1을 따름, F = 60 Hz, 지터는
선택이며 §5.1.1.2를 따름, R = 10 Mbps 기본, PDB 30 ms 기본), Table 5.1.1.1-1(평균 R×1e6/F/8 B, 표준편차 평균의 10.5 %, 최대 150 %·최소 50 %,
평균·표준편차는 절단 전 값), Table 5.1.1.2-1(지터 평균 0, 표준편차 2 ms, 절단 [−4, 4] ms), Table 5.1.1.4-1(성공률 X 기본 99 %) — 아래 상수와
모두 같다(REFERENCES.md §4b). 20 Mbps는 같은 Table 5.5.2.1-1의 선택 전송률이다(결정 118 (나) — 크기 규칙은 같고 평균만
R×1e6/F/8 = 41,666.67 B로 바뀐다). 보조 PDB 10 ms는 Table 5.5.2.1-1의 선택 값(10/15/60 ms) 중 하나다(결정 109). TR에서 온 수치는
아래 상수 블록 하나에 모았다. TR이 아닌 수치(조각 1500 B)는 기존 코드에서 온다.
묶음 도착(아래 해석)은 §5.1.1.1의 "한 패킷 = 같은 영상 프레임에 속한 IP 패킷들의 묶음" 모델링과, STA별 위상 디더는 §5.1.1.2의 UE별 임의
오프셋 허용과 맞는다.

해석(결정 102 "기본값"에 포함 — 보고에 적는다)
------------------------------------------------------
- **묶음 도착**: 프레임 하나의 조각 전부가 같은 틱에 큐에 든다. 결정 32 비고 "3GPP·1144r1은 프레임 일괄 도착을 가정"을 따른 것이다.
  분할 규칙은 `UniformPeriodFlow._burst`와 같다(1500 B씩, 마지막만 나머지 — DESIGN-traffic §10.2 결정 4).
- **STA별 위상 디더**: STA마다 격자 전체를 U[0, ⌈10⁶/60⌉ − 1] = U[0, 16666] µs 평행이동한다(기존 VO 플로우의 첫 도착 흩뿌림과 같은
  처방 — `UniformPeriodFlow.dither`·`CbrFlow.dither`의 동기 충돌 논증).
"""

from __future__ import annotations

import functools
import math
import random
from dataclasses import dataclass, replace

# ======================================================================
# 상수 블록 — TR 38.838 V17.0.0 원문 대조 완료(2026-11-10 — 위 "수치의 근거")
#   출처 표기: TR 38.838 §5.5.2.1 Model 1(결정 71·102), PDB 목표는 §5.1.1.4(결정 102). 원문과 다르면 이 블록만 고친다.
# ======================================================================
#: 전송률(bit/s) — Model 1 "10 Mbps"(결정 102: 10/20 Mbps 중 기본값 10).
RATE_BPS = 10_000_000
#: 전송률 선택지(Mbps) — Table 5.5.2.1-1 "R = 10 Mbps 기본, 20 Mbps 선택". 이 둘 밖의 값은 받지 않는다(`check_rate`).
#: 20 Mbps는 결정 118 (나)의 정적 셀(플래그 `rate_mbps=20`, 기본 꺼짐).
DEFAULT_RATE_MBPS = RATE_BPS // 1_000_000
OPTIONAL_RATE_MBPS = 20
RATES_MBPS = (DEFAULT_RATE_MBPS, OPTIONAL_RATE_MBPS)
#: 프레임률(frame/s) — Model 1 "60 fps".
FPS = 60
#: 프레임 크기 표준편차 / 평균 — Model 1 "STD 10.5 %".
SIZE_STD_FRACTION = 0.105
#: 프레임 크기 절단 범위 / 평균 — Model 1 "[50 %, 150 %]".
SIZE_MIN_FRACTION = 0.5
SIZE_MAX_FRACTION = 1.5
#: 지터(켬 경로만) — 절단 정규 평균 0, 표준편차 2 ms, 범위 [−4, +4] ms. 결정 102: 기본은 끔.
JITTER_STD_US = 2_000
JITTER_MAX_US = 4_000
#: 패킷 지연 예산(PDB) — Model 1 "30 ms"(결정 102: 30/10 ms 중 기본값 30). 보고용 상수(시뮬레이터 동작에 쓰지 않는다).
PDB_US = 30_000
#: PDB 만족 목표 — "99 %"(결정 102, TR §5.1.1.4). 보고용 상수. 보조 PDB에도 같은 목표를 쓴다(결정 109 "같은 정의").
PDB_TARGET = 0.99
#: 보조 PDB — Table 5.5.2.1-1의 선택 값(10/15/60 ms) 중 10 ms(결정 109: 주 PDB 30 ms와 같은 정의로 같은 실행에서 함께 계산·보고하는
#: 보조 열). 보고용 상수(시뮬레이터 동작에 쓰지 않는다).
PDB_AUX_US = 10_000
# ======================================================================

#: 평균 프레임 크기(B) = 10e6 / 60 / 8 ≈ 20,833.33. 실수 그대로 쓴다(반올림은 뽑은 표본에만). 기본 전송률(10 Mbps)의 값이다 —
#: 전송률별 값은 `frame_size_params`(같은 식).
MEAN_FRAME_BYTES = RATE_BPS / FPS / 8
#: 프레임 크기 표준편차(B) = 평균의 10.5 % ≈ 2,187.5.
SIZE_STD_BYTES = SIZE_STD_FRACTION * MEAN_FRAME_BYTES
#: 프레임 크기 절단 범위(B, 연속값 기준 양 끝 포함) ≈ [10,416.67, 31,250].
SIZE_MIN_BYTES = SIZE_MIN_FRACTION * MEAN_FRAME_BYTES
SIZE_MAX_BYTES = SIZE_MAX_FRACTION * MEAN_FRAME_BYTES
#: 조각 단위(B) — `UniformPeriodFlow.split_bytes` 기본값과 같다(DESIGN-traffic §10.2 결정 4, 16000 B = 10 × 1500 + 1000과 같은 규칙).
SPLIT_BYTES = 1_500
#: 프레임 주기의 정수 하한·올림(µs) — 16,666 / 16,667. 공칭 격자의 이웃 간격은 이 둘 중 하나다(`nominal_arrival_us`).
PERIOD_FLOOR_US = 1_000_000 // FPS
PERIOD_CEIL_US = -(-1_000_000 // FPS)
#: STA별 위상 디더의 상한(µs) = 주기(16,666.67 µs)의 올림 − 1 = 16,666. 기존 VO 플로우의 U[0, 주기 − 1]과 같은 처방이다
#: (`UniformPeriodFlow.sta_offset` — 최대 주기만큼 밀면 한 주기 뒤 격자와 구별되지 않는다).
PHASE_MAX_US = PERIOD_CEIL_US - 1
#: 기반 빌더(`s3_static_intel`·`s3_density_intel`)의 `vo_msdu_bytes` 인자 — 그 빌더가 만드는 `UniformPeriodFlow`는 곧바로 이 모듈의
#: 플로우로 **교체되어 쓰이지 않는다**(그 인자가 닿는 곳은 그 플로우뿐이다 — `scenarios.intel_1144_config`). 평균 프레임 크기의 반올림.
NOMINAL_FRAME_BYTES = round(MEAN_FRAME_BYTES)

#: VO 트래픽 선택지 이름(GLOSSARY §15). `spread16000` = 결정 32의 16000 B 펼쳐 넣기(기존 기본 경로), `tr38838m1` = 이 모듈.
TRAFFIC_SPREAD16000 = "spread16000"
TRAFFIC_TR38838M1 = "tr38838m1"
TRAFFICS = (TRAFFIC_SPREAD16000, TRAFFIC_TR38838M1)
#: S3 VO STA id(최대 설정 24 STA의 VO 1–12 — `s3_spread_measure.VO_IDS`와 같다).
VO_IDS = tuple(range(1, 13))
EPISODE_US = 18_000_000
WARMUP_US = 1_000_000
WINDOW_US = 1_000_000

# 격자 복원(`Tr38838Model1Flow.frame_index`)이 유일하려면 지터 폭이 주기의 절반보다 작아야 한다(이웃 격자점과의 거리 > 지터).
# 그리고 지터 켬 경로의 이웃 프레임이 순서를 바꾸지 않으려면 2 × 지터 < 최소 간격이어야 한다. 둘 다 상수 블록이 바뀌어도 지켜야 한다.
if not 2 * JITTER_MAX_US < PERIOD_FLOOR_US:
    raise ValueError("지터 범위가 프레임 주기의 절반 이상이라 격자 복원·순서 보존이 깨진다(상수 블록 확인)")
if not 0 < SIZE_MIN_FRACTION < 1 < SIZE_MAX_FRACTION:
    raise ValueError("프레임 크기 절단 범위가 평균을 포함하지 않는다(상수 블록 확인)")


def check_rate(rate_mbps) -> None:
    """전송률 검사 — TR Table 5.5.2.1-1의 두 값(10 Mbps 기본, 20 Mbps 선택)만, int만(bool·실수·문자열 거부)."""
    if type(rate_mbps) is not int or rate_mbps not in RATES_MBPS:
        raise ValueError(f"rate_mbps는 {RATES_MBPS} 중 하나(int)여야 한다(TR 38.838 Table 5.5.2.1-1): {rate_mbps!r}")


def frame_size_params(rate_mbps: int = DEFAULT_RATE_MBPS) -> tuple[float, float, float, float]:
    """전송률별 프레임 크기 규칙(B) = (평균, 표준편차, 절단 하한, 절단 상한) — Table 5.1.1.1-1: 평균 R×1e6/F/8, 표준편차 평균의 10.5 %,
    범위 [50 %, 150 %](평균·표준편차는 절단 전 값). 기본(10 Mbps)은 모듈 상수(`MEAN_FRAME_BYTES`·`SIZE_STD_BYTES`·`SIZE_MIN_BYTES`·
    `SIZE_MAX_BYTES`)와 같은 식·같은 부동소수 값이다(아래 확인). 20 Mbps ≈ (41,666.67, 4,375, 20,833.33, 62,500)."""
    check_rate(rate_mbps)
    mean = rate_mbps * 1_000_000 / FPS / 8
    return mean, SIZE_STD_FRACTION * mean, SIZE_MIN_FRACTION * mean, SIZE_MAX_FRACTION * mean


#: 전송률 → 크기 규칙(모듈 적재 때 한 번). 기본 전송률의 값이 모듈 상수와 같지 않으면 기본 경로가 바뀐 것이라 멈춘다.
_SIZE_PARAMS = {rate: frame_size_params(rate) for rate in RATES_MBPS}
if _SIZE_PARAMS[DEFAULT_RATE_MBPS] != (MEAN_FRAME_BYTES, SIZE_STD_BYTES, SIZE_MIN_BYTES, SIZE_MAX_BYTES):
    raise ValueError("기본 전송률의 프레임 크기 규칙이 모듈 상수와 다르다(기본 경로가 바뀐다)")


def nominal_frame_bytes(rate_mbps: int = DEFAULT_RATE_MBPS) -> int:
    """기반 빌더의 `vo_msdu_bytes` 인자(쓰이지 않는 자리 — `NOMINAL_FRAME_BYTES`) = 평균 프레임 크기의 반올림. 10 Mbps = 20,833, 20 Mbps = 41,667."""
    check_rate(rate_mbps)
    return round(_SIZE_PARAMS[rate_mbps][0])


def rate_tag(rate_mbps: int = DEFAULT_RATE_MBPS) -> str:
    """시나리오 이름의 전송률 꼬리표 — 기본 10 Mbps는 빈 문자열(이름이 그대로), 20 Mbps는 `-r20`."""
    check_rate(rate_mbps)
    return "" if rate_mbps == DEFAULT_RATE_MBPS else f"-r{rate_mbps}"


def nominal_arrival_us(k: int) -> int:
    """k번째 프레임의 공칭 도착(µs, 격자 시간) = round(k × 10⁶ / fps) — 정수 반올림, 누적 드리프트 없음."""
    return (k * 1_000_000 + FPS // 2) // FPS


def fragment_sizes(frame_bytes: int) -> list[int]:
    """프레임 → 조각 크기 목록. `UniformPeriodFlow._burst`(split 1500 B)와 같은 규칙 — 1500 B씩, 마지막만 나머지."""
    if frame_bytes <= SPLIT_BYTES:
        return [frame_bytes]
    full, remainder = divmod(frame_bytes, SPLIT_BYTES)
    sizes = [SPLIT_BYTES] * full
    if remainder:
        sizes.append(remainder)
    return sizes


def _round_half_up(x: float) -> int:
    """연속값 → 정수(0.5는 올림). 내장 `round`의 짝수 반올림을 쓰지 않는 이유는 규칙을 한 줄로 적기 위해서다(값의 분포에는 차이가 없다)."""
    return math.floor(x + 0.5)


def draw_frame_bytes(rng: random.Random, rate_mbps: int = DEFAULT_RATE_MBPS) -> int:
    """프레임 크기(B) — 절단 정규를 **기각 표본추출**로 뽑는다(범위 밖이면 다시 뽑음), 연속값으로 범위를 본 뒤 정수로 반올림.
    `rate_mbps`(결정 118 (나), 기본 10)는 평균·표준편차·범위만 바꾼다(`frame_size_params`) — 난수 소비 규칙은 같다.

    난수 함수는 `random.Random.normalvariate`다. `gauss`를 쓰지 않는 이유: `gauss`는 두 번째 값을 객체 안(`gauss_next`)에 숨겨 두었다가
    다음 호출에 돌려주므로 소비량이 호출 순서·이전 호출에 따라 달라지고, 입력 기록 재생성이 같은 스트림을 같은 순서로 읽어야 한다는
    조건을 흐린다. `normalvariate`(Kinderman–Monahan 비율법)는 숨은 상태가 없고 한 번에 `random()` 두 개씩 기각될 때까지 읽으며,
    CPython·PyPy 모두 표준 라이브러리 `random.py`의 같은 순수 Python 본문(`random()` + `math.log`)이다.
    """
    if type(rate_mbps) is not int or rate_mbps not in _SIZE_PARAMS:
        check_rate(rate_mbps)
    mean, std, low, high = _SIZE_PARAMS[rate_mbps]
    while True:
        x = rng.normalvariate(mean, std)
        if low <= x <= high:
            return _round_half_up(x)


def draw_jitter_us(rng: random.Random) -> int:
    """지터(µs, 켬 경로만) — 절단 정규 N(0, 2 ms²)을 [−4, +4] ms에서 기각 표본추출, 정수 반올림. 함수 선택 이유는 `draw_frame_bytes`."""
    while True:
        x = rng.normalvariate(0.0, JITTER_STD_US)
        if -JITTER_MAX_US <= x <= JITTER_MAX_US:
            return _round_half_up(x)


@dataclass(frozen=True)
class Tr38838Model1Flow:
    """TR 38.838 AR 상향 영상 Model 1의 VO 플로우(FlowSource, 상태 없음 — 공유 객체).

    ## 도착
    k번째 프레임의 격자 시각 = `grid_shift_us` + `nominal_arrival_us(k)` (+ 지터 켬이면 그 프레임의 지터). 그 시각에 프레임의 조각
    전부(`fragment_sizes`)를 **한꺼번에** 돌려준다(같은 틱 묶음 도착). 절대 시각 = 활성 구간 원점 + STA 위상 + 격자 시각이며 앞의 둘은
    `TrafficGenerator`가 더한다(`sta_offset` 훅).

    ## 상태 없이 직전 프레임 번호를 복원하는 방식 (FlowSource 계약)
    generator는 첫 호출에 격자 시간 `now = 원점 − (원점 + 위상) = −위상 ≤ 0`을, 그 뒤에는 `now = 직전 도착 + 1`을 준다(`_flow_one`·
    `_draw`). 그래서
      - `now ≤ 0` → 첫 프레임(k = 0).
      - 그 밖 → `t = now − 1`이 직전 프레임의 격자 시각이고, `t − grid_shift_us`에서 **가장 가까운 공칭 격자점**의 번호가 직전 k다.
        공칭 격자점은 실제 주기 10⁶/60 µs와 0.5 µs 이내이고 지터는 |j| ≤ 4,000 µs < 주기/2 ≈ 8,333 µs라 가장 가까운 격자점이 유일하다
        (지터 끔이면 거리가 정확히 0). 다음 프레임은 k + 1.
    위상을 첫 콜백 안에서 뽑는 방식(`BurstSpreadFlow`)을 쓰지 않은 이유: 갱신 과정은 직전 도착만 알면 되지만, 고정 격자는 프레임 번호가
    필요하고 위상과 번호를 상태 없이 가를 수 없다(이웃 간격이 16,666/16,667 µs로 번갈아 바뀐다). 위상을 `sta_offset` 훅으로 generator에
    맡기면 `now`가 위상 없는 격자 시간이 된다.

    ## 활성 구간 재시작
    `TrafficGenerator.restart`가 그 STA의 대기 도착과 평행이동량을 지우고 원점을 구간 시작으로 옮기므로, 다음 step에서 훅이 다시 불려
    **새 위상**을 뽑고 첫 호출(`now ≤ 0`)로 k = 0부터 다시 시작한다 — t = 0에서 시작할 때와 같은 순서(위상 → 첫 프레임 크기 → [지터]).
    난수는 그 STA의 스트림을 이어서 쓴다. 비활성 동안 뽑지 않은 프레임은 메우지 않는다(generator 규칙). 입력 기록(`input_data`)이 같은
    순서를 따라 하며 시험이 실제 enqueue와 맞댄다.

    ## 지터 켬 — 단조 증가·음수 시각 없음
    켬이면 격자 전체를 `grid_shift_us = JITTER_MAX_US`(4 ms)만큼 뒤로 민다. 그러면 k = 0 프레임의 격자 시각이 0 이상이고(음수 지터가
    구간 원점 + 위상보다 앞으로 가지 않는다 — 절대 시각 ≥ 원점 ≥ 0), 이웃 프레임 차이가 최소 간격 16,666 − 2 × 4,000 > 0이라 순서가
    바뀌지 않는다. 그래서 자르기(clamp)가 필요 없고 지터 분포가 그대로다. 끔이면 이동 0(위상 U[0, 16666] µs만). 이동은 STA 위상과 같은
    축의 상수라 위상 디더의 분포를 4 ms 옮기는 것과 같다.

    ## 난수 (CRN)
    인자로 받은 STA별 트래픽 스트림만 쓴다. 프레임마다 크기(`draw_frame_bytes`) → 지터(켬일 때만, `draw_jitter_us`) 순. **지터 끔이면
    지터용 난수를 소비하지 않는다.** 위상은 훅에서 `rng.randint(0, PHASE_MAX_US)` 한 번.

    ## 전송률 (결정 118 (나))
    `rate_mbps` = 10(기본, 결정 102) 또는 20(TR Table 5.5.2.1-1 선택 값). 프레임 크기 분포의 평균·표준편차·범위만 바뀐다(격자·위상·지터·
    조각 규칙·난수 소비 순서는 같다). 20 Mbps 프레임 평균 ≈ 41,667 B ≈ 조각 28개, 최대 62,500 B = 조각 42개(1500 B × 41 + 1000 B).
    `params()`의 키 집합은 두 전송률이 같고 값(`rate_bps`·`mean_frame_bytes`)만 다르다 — 기본 전송률의 `params()`는 이 인자 전과 같다.
    """

    #: 지터 켬(결정 102: 기본 끔).
    jitter: bool = False
    ac: str = "VO"
    #: 전송률(Mbps) — 10(기본, 결정 102) 또는 20(선택 값, 결정 118 (나)).
    rate_mbps: int = DEFAULT_RATE_MBPS

    def __post_init__(self) -> None:
        if type(self.jitter) is not bool:
            raise ValueError("jitter는 bool이어야 한다")
        if self.ac != "VO":
            raise ValueError("TR 38.838 Model 1 플로우는 AC VO 전용이다(결정 102 가정: AR 영상 → AC_VO)")
        check_rate(self.rate_mbps)

    @property
    def grid_shift_us(self) -> int:
        """격자 전체의 평행이동(µs) — 지터 켬이면 `JITTER_MAX_US`, 끔이면 0(클래스 독스트링 "지터 켬")."""
        return JITTER_MAX_US if self.jitter else 0

    def params(self) -> dict:
        """기록용 파라미터(계획·결과에 실어 트래픽이 섞이지 않게 대조하는 값)."""
        return dict(traffic=TRAFFIC_TR38838M1, rate_bps=self.rate_mbps * 1_000_000, fps=FPS,
                    mean_frame_bytes=_SIZE_PARAMS[self.rate_mbps][0],
                    size_std_fraction=SIZE_STD_FRACTION, size_min_fraction=SIZE_MIN_FRACTION,
                    size_max_fraction=SIZE_MAX_FRACTION, jitter=self.jitter, jitter_std_us=JITTER_STD_US,
                    jitter_max_us=JITTER_MAX_US, grid_shift_us=self.grid_shift_us, split_bytes=SPLIT_BYTES,
                    phase_max_us=PHASE_MAX_US, pdb_us=PDB_US, pdb_target=PDB_TARGET, pdb_aux_us=PDB_AUX_US,
                    arrival="burst", random_function="random.Random.normalvariate (rejection)")

    def sta_offset(self, rng: random.Random) -> int:
        """STA별 위상 ~ U[0, 16666] µs — 항상 켬(기존 VO 플로우의 첫 도착 흩뿌림과 같은 처방)."""
        return rng.randint(0, PHASE_MAX_US)

    def frame_index(self, t: int) -> int:
        """격자 시각 t(직전 프레임의 도착)에서 그 프레임 번호 k를 복원한다(클래스 독스트링). 맞는 격자점이 없으면 ValueError."""
        d = t - self.grid_shift_us
        k = (2 * d * FPS + 1_000_000) // 2_000_000  # floor(d × fps / 10⁶ + 1/2) — 가장 가까운 격자점
        tolerance = JITTER_MAX_US if self.jitter else 0
        if k < 0 or abs(d - nominal_arrival_us(k)) > tolerance:
            raise ValueError(f"격자 시각 {t}에서 직전 프레임을 복원할 수 없다(FlowSource 계약: now = 직전 도착 + 1)")
        return k

    def frame_arrivals(self, k: int, rng: random.Random) -> list[tuple[int, int]]:
        """k번째 프레임의 (격자 시각, 조각 바이트) 목록 — 크기 → [지터] 순으로 뽑는다."""
        size = draw_frame_bytes(rng, self.rate_mbps)
        at = self.grid_shift_us + nominal_arrival_us(k)
        if self.jitter:
            at += draw_jitter_us(rng)
        return [(at, piece) for piece in fragment_sizes(size)]

    def next_arrivals(self, now: int, rng: random.Random) -> list[tuple[int, int]]:
        """`now`(격자 시간) 이상인 다음 프레임의 조각 묶음. `now ≤ 0`이면 첫 프레임, 아니면 직전 프레임 + 1."""
        k = 0 if now <= 0 else self.frame_index(now - 1) + 1
        return self.frame_arrivals(k, rng)


# ======================================================================
# 입력 기록 — 시뮬레이터 없이 실제 enqueue를 다시 만든다
# ======================================================================
def _check_time(episode_us: int, warmup_us: int) -> None:
    if type(episode_us) is not int or episode_us <= 0:
        raise ValueError("episode_us는 양의 정수여야 한다")
    if type(warmup_us) is not int or not 0 <= warmup_us < episode_us:
        raise ValueError("warmup_us는 0 이상 episode_us 미만인 정수여야 한다")


def _spans_by_sta(layout) -> dict:
    """구간 배치 → VO STA별 활성 구간 [(원점, 끝)) — 하네스가 설정에 싣는 것과 같은 함수(`s3_activity_windows`)."""
    from pedca_sim.harness.spec import s3_activity_windows, s3_phase_plan

    plan = s3_phase_plan(layout)
    windows = s3_activity_windows(plan)
    whole = [(plan[0].start_us, plan[-1].end_us)]
    return {sta_id: list(windows.get(sta_id, whole)) for sta_id in VO_IDS}


def input_data(seed: int, layout, *, jitter: bool = False, rate_mbps: int = DEFAULT_RATE_MBPS,
               streams=None) -> tuple[list[dict], list[dict]]:
    """구간 배치(`((VO 수, BE 수, 길이 µs), ...)`)와 seed → (조각 레코드, 프레임 레코드).

    generator와 같은 순서로 같은 스트림을 읽는다: STA마다 활성 구간마다 위상(훅) → 첫 프레임(`now ≤ 0`) → 방출할 때마다 다음 프레임.
    프레임의 epoch가 구간 끝 이상이면 그 프레임은 큐에 들지 않지만 **그 난수는 이미 소비된 것**이다(generator가 직전 프레임을 방출할 때
    다음 프레임을 미리 뽑는다) — 그래서 뽑은 뒤 버린다. 묶음 도착이라 epoch < 끝인 프레임은 조각 전부가 같은 틱에 들어가며 부분 투입이
    없다(`_input_data`의 `partial_groups`에 해당하는 것이 언제나 비어 있다).

    조각 레코드 키: sta_id, frame_id(STA별 0부터, 구간이 바뀌어도 이어서), fragment_id, size_bytes, epoch_us, enqueue_us(= epoch_us).
    프레임 레코드 키: sta_id, frame_id, epoch_us, frame_bytes, n_fragments, grid_index(구간 원점 기준 k), span_start_us.
    `streams`(시험용)를 주면 그 `RngStreams`를 쓴다 — 끝난 뒤 스트림 상태를 시뮬레이터의 것과 맞댈 수 있다.
    `rate_mbps`(결정 118 (나), 기본 10)는 플로우의 전송률이다(`Tr38838Model1Flow.rate_mbps`).
    """
    from pedca_sim.rng import RngStreams

    flow = Tr38838Model1Flow(jitter, rate_mbps=rate_mbps)
    if streams is None:
        streams = RngStreams(seed)
    elif streams.master != seed:
        raise ValueError("streams의 seed가 seed와 다르다")
    records, frames = [], []
    for sta_id, spans in _spans_by_sta(layout).items():
        if not spans:
            continue
        rng = streams.traffic(sta_id)
        frame_id = 0
        for origin, stop in spans:
            offset = origin + flow.sta_offset(rng)     # generator: offsets[key] = 원점 + 훅
            grid_now = origin - offset                 # 첫 step의 격자 하한(= −위상 ≤ 0)
            while True:
                arrivals = flow.next_arrivals(grid_now, rng)
                epoch_us = offset + arrivals[0][0]
                if epoch_us >= stop:
                    break
                sizes = [size for _, size in arrivals]
                if any(at != arrivals[0][0] for at, _ in arrivals):
                    raise AssertionError("묶음 도착이 아니다")
                records.extend(dict(sta_id=sta_id, frame_id=frame_id, fragment_id=i, size_bytes=size,
                                    epoch_us=epoch_us, enqueue_us=epoch_us) for i, size in enumerate(sizes))
                frames.append(dict(sta_id=sta_id, frame_id=frame_id, epoch_us=epoch_us, frame_bytes=sum(sizes),
                                   n_fragments=len(sizes), grid_index=flow.frame_index(arrivals[0][0]),
                                   span_start_us=origin))
                frame_id += 1
                grid_now = arrivals[-1][0] + 1         # generator: 방출 뒤 floor = at + 1
    return records, frames


def static_layout(num_vo: int, num_be: int, episode_us: int) -> tuple:
    """정적 조성 하나의 구간 배치(`s3_static_intel`이 `s3_density_intel`에 넘기는 것과 같다)."""
    return ((num_vo, num_be, episode_us),)


def s3_layout(scenario: str, *, episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US,
              window_us: int = WINDOW_US) -> tuple:
    """S3a·S3b 구간 배치 — `s3_spread_measure._phase_layout`(같은 길이 세 구간, 창 정렬 검사)을 그대로 부른다."""
    from experiments.s3_spread_measure import _phase_layout

    return _phase_layout(scenario, episode_us, warmup_us, window_us)


def input_records(seed: int, num_vo: int, *, num_be: int = 12, episode_us: int = EPISODE_US,
                  warmup_us: int = WARMUP_US, jitter: bool = False,
                  rate_mbps: int = DEFAULT_RATE_MBPS) -> tuple[dict, ...]:
    """정적 조성의 모든 VO 도착 정본 레코드(warm-up 이전 포함 — 분석 모집단 `epoch_us >= warmup_us`는 호출자가 건다).

    `burst_spread_inputs.input_records`와 같은 모양(키 `group_id` → `frame_id`). BE 수는 VO 도착에 영향이 없다(배치 검사에만 쓴다).
    """
    _check_time(episode_us, warmup_us)
    if type(num_vo) is not int or not 1 <= num_vo <= 12:
        raise ValueError("num_vo는 1..12의 정수여야 한다")
    return tuple(input_data(seed, static_layout(num_vo, num_be, episode_us), jitter=jitter, rate_mbps=rate_mbps)[0])


def input_records_s3(seed: int, scenario: str, *, episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US,
                     window_us: int = WINDOW_US, jitter: bool = False,
                     rate_mbps: int = DEFAULT_RATE_MBPS) -> tuple[dict, ...]:
    """S3a·S3b의 모든 VO 도착 정본 레코드(활성 구간 재시작 포함) — `s3_spread_measure.input_records_s3`와 같은 모양."""
    return tuple(input_data(seed, s3_layout(scenario, episode_us=episode_us, warmup_us=warmup_us,
                                            window_us=window_us), jitter=jitter, rate_mbps=rate_mbps)[0])


# ======================================================================
# 시나리오 빌더
# ======================================================================
def check_traffic(traffic: str, jitter: bool, rate_mbps: int = DEFAULT_RATE_MBPS) -> None:
    """트래픽 선택지 검사. 지터와 기본이 아닌 전송률(결정 118 (나) 20 Mbps)은 3GPP 경로에만 있다(둘은 함께 켤 수 있다)."""
    if traffic not in TRAFFICS:
        raise ValueError(f"traffic은 {TRAFFICS} 중 하나여야 한다: {traffic!r}")
    if type(jitter) is not bool:
        raise ValueError("jitter는 bool이어야 한다")
    if jitter and traffic != TRAFFIC_TR38838M1:
        raise ValueError("지터는 tr38838m1 경로에만 있다")
    check_rate(rate_mbps)
    if rate_mbps != DEFAULT_RATE_MBPS and traffic != TRAFFIC_TR38838M1:
        raise ValueError("전송률 선택(rate_mbps)은 tr38838m1 경로에만 있다")


def _build_tr38838(seed, *, build, jitter, rate_mbps=DEFAULT_RATE_MBPS):
    """기반 빌더의 설정에서 VO 플로우만 이 모듈의 플로우로 바꾼다(`s3_spread_measure._build_spread`와 같은 방식)."""
    config = build(seed)
    config.bss[0].vo_flows = (Tr38838Model1Flow(jitter, rate_mbps=rate_mbps),)
    return config


def traffic_suffix(jitter: bool, rate_mbps: int = DEFAULT_RATE_MBPS) -> str:
    """시나리오 이름의 트래픽 꼬리표 — 기본 전송률이면 지금과 같다(`-tr38838m1`[`-jitter`]), 20 Mbps면 `-tr38838m1-r20`[`-jitter`]."""
    return "-" + TRAFFIC_TR38838M1 + rate_tag(rate_mbps) + ("-jitter" if jitter else "")


def make_static_scenario(num_vo: int, num_be: int, *, traffic: str = TRAFFIC_SPREAD16000,
                         episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US, jitter: bool = False,
                         rate_mbps: int = DEFAULT_RATE_MBPS):
    """정적 조성 셀(BE TXOP 무작위 U[1500, 5000] µs). `spread16000` = `burst_spread_inputs.make_scenario(..., "spread", "random")`
    그대로(같은 객체 구성·이름), `tr38838m1` = 같은 기반 설정(`s3_static_intel`, 창 = 1 s·episode·warmup의 최대공약수)에 VO 플로우만 교체.
    20 Mbps(결정 118 (나))면 이름이 `tr38838m1-r20-…`이다(기본 전송률의 이름은 그대로)."""
    from pedca_sim.harness.spec import s3_static_intel

    check_traffic(traffic, jitter, rate_mbps)
    if traffic == TRAFFIC_SPREAD16000:
        from experiments.burst_spread_inputs import make_scenario

        return make_scenario(num_vo, num_be, "spread", "random", episode_us=episode_us, warmup_us=warmup_us)
    _check_time(episode_us, warmup_us)
    window_us = math.gcd(1_000_000, episode_us, warmup_us)
    name = (f"tr38838m1{rate_tag(rate_mbps)}-vo{num_vo}be{num_be}-random-t{episode_us}-wu{warmup_us}"
            + ("-jitter" if jitter else ""))
    base = s3_static_intel(num_vo, num_be, nominal_frame_bytes(rate_mbps), episode_us=episode_us, window_us=window_us,
                           warmup_windows=warmup_us // window_us, name=name)
    spec = replace(base, build=functools.partial(_build_tr38838, build=base.build, jitter=jitter, rate_mbps=rate_mbps))
    spec.check_config(spec.build(0), 0)
    return spec


def make_s3_scenario(scenario: str, *, traffic: str = TRAFFIC_SPREAD16000, episode_us: int = EPISODE_US,
                     warmup_us: int = WARMUP_US, window_us: int = WINDOW_US, jitter: bool = False,
                     rate_mbps: int = DEFAULT_RATE_MBPS):
    """S3a·S3b(활성 구간·기본 설정은 원 S3 그대로). `spread16000` = `s3_spread_measure.make_scenario` 그대로,
    `tr38838m1` = 같은 기반(`s3_density_intel`)에 VO 플로우만 교체. 이름 = `S3a-tr38838m1`(20 Mbps면 `-r20`, 지터 켬이면 `-jitter`)."""
    from pedca_sim.harness.spec import s3_density_intel

    check_traffic(traffic, jitter, rate_mbps)
    if traffic == TRAFFIC_SPREAD16000:
        from experiments.s3_spread_measure import make_scenario

        return make_scenario(scenario, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    layout = s3_layout(scenario, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    base = s3_density_intel(layout, vo_msdu_bytes=nominal_frame_bytes(rate_mbps), window_us=window_us,
                            warmup_windows=warmup_us // window_us, name=scenario + traffic_suffix(jitter, rate_mbps))
    spec = replace(base, build=functools.partial(_build_tr38838, build=base.build, jitter=jitter, rate_mbps=rate_mbps))
    spec.check_config(spec.build(0), 0)
    return spec
