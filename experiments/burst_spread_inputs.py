"""승인된 정적 burst/spread 진단의 입력만 정의한다.

16,000 B의 11조각(10×1,500+1,000 B), U[10,22] ms 독립 갱신과 초기
디더는 기존 ``UniformPeriodFlow``와 같다(DESIGN-traffic §10.1·§10.3).
승인된 spread 시각은 epoch + (0,909,...,9090) us다. 두 조건 모두
``epoch < episode_us - 9090``인 그룹만 받는다. 여기의 cutoff는 도착 허용
규칙이며 분석 모집단 ``epoch >= warmup_us``와 구별한다.
"""

from __future__ import annotations

import functools
import math
import random
from dataclasses import dataclass

from pedca_sim.config import SimConfig
from pedca_sim.harness.spec import ScenarioSpec, s3_static_intel
from pedca_sim.rng import RngStreams

FRAGMENT_BYTES = (1500,) * 10 + (1000,)
SPREAD_OFFSETS_US = tuple(909 * i for i in range(11))
TAIL_US = SPREAD_OFFSETS_US[-1]
ARRIVALS = ("burst", "spread")
BE_MODES = ("random", "fixed")


def _check_time(episode_us: int, warmup_us: int) -> None:
    """명시된 분석 구간이 비어 있거나 모호한 형식이면 거절한다."""
    if type(episode_us) is not int or episode_us <= 0:
        raise ValueError("episode_us는 양의 정수여야 한다")
    if type(warmup_us) is not int or not 0 <= warmup_us < episode_us:
        raise ValueError("warmup_us는 0 이상 episode_us 미만인 정수여야 한다")


@dataclass(frozen=True)
class BurstSpreadFlow:
    """기존 도착 epoch를 보존하는 불변 VO 플로우(정적 시나리오 전용).

    TrafficGenerator는 묶음의 마지막 도착을 방출한 뒤 ``last+1``로 묻는다.
    따라서 spread의 다음 epoch는 ``now-1-9090+간격``이다. 9090을 빼지 않으면
    그룹마다 같은 양의 누적 드리프트가 생긴다. 초기 디더를 첫 콜백 안에서
    뽑는 이유는 generator의 오프셋을 몰라도 절대 epoch cutoff를 판정하기
    위해서다. 기존 훅과 같은 난수를 같은 순서로 한 번씩 소비한다.
    """

    arrival: str
    episode_us: int = 18_000_000
    legacy: bool = False
    ac: str = "VO"

    def __post_init__(self) -> None:
        if self.arrival not in ARRIVALS:
            raise ValueError(f"arrival은 {ARRIVALS} 중 하나여야 한다")
        _check_time(self.episode_us, 0)
        if type(self.legacy) is not bool:
            raise ValueError("legacy는 bool이어야 한다")
        if self.legacy and self.arrival != "burst":
            raise ValueError("legacy=True는 원래 burst 호환 실행에만 쓴다")
        if self.ac != "VO":
            raise ValueError("이 진단의 플로우는 VO 전용이다")

    @property
    def offsets_us(self) -> tuple[int, ...]:
        """묶음 안의 상대 도착 시각(us)."""
        return (0,) * len(FRAGMENT_BYTES) if self.arrival == "burst" else SPREAD_OFFSETS_US

    def next_arrivals(self, now: int, rng: random.Random) -> list[tuple[int, int]]:
        """첫 디더 또는 직전 epoch 이후의 독립 간격 하나를 뽑는다."""
        if now <= 0:
            epoch = rng.randint(0, 22_000 - 1)
        else:
            epoch = now - 1 - self.offsets_us[-1] + rng.randint(10_000, 22_000)
        cutoff = self.episode_us if self.legacy else self.episode_us - TAIL_US
        if epoch >= cutoff:
            return []
        return [(epoch + dt, size) for dt, size in zip(self.offsets_us, FRAGMENT_BYTES)]


def input_records(
    seed: int,
    num_vo: int,
    arrival: str,
    *,
    episode_us: int = 18_000_000,
    warmup_us: int = 1_000_000,
    legacy: bool = False,
) -> tuple[dict, ...]:
    """STA→그룹→조각 순으로 모든 허용 도착의 정본 레코드를 반환한다.

    키는 sta_id, group_id(STA별 0부터), fragment_id(0..10), size_bytes,
    epoch_us, enqueue_us다. warmup 이전도 포함해 FIFO 복원이 가능하다.
    분석할 때 호출자가 ``epoch_us >= warmup_us``를 적용한다. 전역 epoch나
    MAC 서비스 시각을 이용하지 않으며 원래 STA id별 트래픽 스트림을 쓴다.
    """
    _check_time(episode_us, warmup_us)
    if type(num_vo) is not int or not 1 <= num_vo <= 12:
        raise ValueError("num_vo는 1..12의 정수여야 한다")
    flow = BurstSpreadFlow(arrival, episode_us, legacy)
    streams = RngStreams(seed)
    records = []
    for sta_id in range(1, num_vo + 1):
        rng = streams.traffic(sta_id)
        now = 0
        group_id = 0
        while arrivals := flow.next_arrivals(now, rng):
            epoch = arrivals[0][0]
            for fragment_id, (enqueue_us, size_bytes) in enumerate(arrivals):
                records.append(dict(
                    sta_id=sta_id, group_id=group_id, fragment_id=fragment_id,
                    size_bytes=size_bytes, epoch_us=epoch, enqueue_us=enqueue_us,
                ))
            now = arrivals[-1][0] + 1
            group_id += 1
    return tuple(records)


def _build_scenario(
    seed: int, *, base: ScenarioSpec, arrival: str, be_mode: str,
    episode_us: int, legacy: bool,
) -> SimConfig:
    """기존 S3 정적 설정의 VO 입력과 승인된 BE TXOP 축만 교체한다."""
    config = base.build(seed)
    bss = config.bss[0]
    bss.vo_flows = (BurstSpreadFlow(arrival, episode_us, legacy),)
    if be_mode == "fixed":
        # 3250 us는 승인된 U[1500,5000] us의 평균 고정 대조다. STA·AP 모두 적용한다.
        for edca in (config.edca, bss.edca, bss.ap_edca):
            edca.txop_limit_random = {ac: span for ac, span in edca.txop_limit_random.items() if ac != "BE"}
            edca.txop_limit = dict(edca.txop_limit, BE=3250)
    return config


def make_scenario(
    num_vo: int,
    num_be: int,
    arrival: str,
    be_mode: str,
    *,
    episode_us: int = 18_000_000,
    warmup_us: int = 1_000_000,
    legacy: bool = False,
) -> ScenarioSpec:
    """최대 24 STA·역할·비활성 id·ActivityGate를 보존한 정적 진단 셀.

    be_mode는 random 또는 fixed이며 fixed3250도 fixed의 별칭으로 받는다.
    짧은 검증에서도 같은 빌더를 쓸 수 있도록 창을 1 s·episode·warmup의
    최대공약수로 정한다. 승인된 본실험 18 s/1 s에서는 원래 1 s 창이다.
    """
    _check_time(episode_us, warmup_us)
    BurstSpreadFlow(arrival, episode_us, legacy)
    if be_mode == "fixed3250":
        be_mode = "fixed"
    if be_mode not in BE_MODES:
        raise ValueError(f"be_mode는 {BE_MODES} 중 하나여야 한다")
    window_us = math.gcd(1_000_000, episode_us, warmup_us)
    name = f"burstspread-vo{num_vo}be{num_be}-{arrival}-{be_mode}"
    name += f"-t{episode_us}-wu{warmup_us}" + ("-legacy" if legacy else "")
    base = s3_static_intel(
        num_vo, num_be, 16_000, episode_us=episode_us, window_us=window_us,
        warmup_windows=warmup_us // window_us, name=name,
    )
    spec = ScenarioSpec(
        name=name, window_us=window_us, phases=base.phases,
        build=functools.partial(
            _build_scenario, base=base, arrival=arrival, be_mode=be_mode,
            episode_us=episode_us, legacy=legacy,
        ),
    )
    spec.check_config(spec.build(0), 0)
    return spec
