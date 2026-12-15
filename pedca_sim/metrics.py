"""성능 지표 계산.

두 논문에서 쓰인 지표를 모두 제공한다.
  - 평균 지연 / 백분위 지연 (90, 95, 99, 99.9) : AGILE 논문 Table 3
  - Jain fairness index (지연의 역수를 utility로) : AGILE 논문 식 (4), (5)
  - drop rate : GLOBECOM 논문 Table III
  - collision rate : AGILE-Q 상태 벡터 s_t 의 c_t
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence


def percentile(values: Sequence[float], pct: float) -> float:
    """선형 보간 백분위수. numpy 의존성을 피하기 위해 직접 구현."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[int(rank)])
    return float(ordered[low] + (ordered[high] - ordered[low]) * (rank - low))


def jains_fairness(utilities: Iterable[float]) -> float:
    """Jain's fairness index J = (sum u)^2 / (n * sum u^2)."""
    vals = [u for u in utilities if u > 0 and math.isfinite(u)]
    if not vals:
        return float("nan")
    total = sum(vals)
    sq = sum(u * u for u in vals)
    return (total * total) / (len(vals) * sq)


def latency_fairness(mean_latencies: Iterable[float]) -> float:
    """AGILE 논문 식 (4): u_i = 1 / L_i, 그 위에 Jain index."""
    return jains_fairness(1.0 / lat for lat in mean_latencies if lat > 0)


@dataclass
class StaStats:
    sta_id: int
    pedca_enabled: bool
    vo_enabled: bool
    #: 소속 BSS. 다중 BSS에서 결과를 BSS별로 나눠 보기 위한 것.
    bss_id: int = 0
    is_ap: bool = False
    #: 통계 수집 대상인가. 격자 배치에서는 중앙 BSS만 True로 두는 것을 권한다 —
    #: 가장자리 BSS는 이웃 수가 적어 간섭 조건이 다르다 (설계안 1.0.1절).
    measured: bool = True
    latencies: dict[str, list[int]] = field(default_factory=dict)
    #: **재시도 한도 초과** 폐기 수 (§10.23.2.12.1 ¶2의 frame retry count 경로).
    #: 의미를 바꾸지 말 것 — 발표된 결과의 drop rate가 이 정의다.
    dropped: dict[str, int] = field(default_factory=dict)
    dropped_latencies: dict[str, list[int]] = field(default_factory=dict)
    #: **MSDU lifetime 초과** 폐기 수 (§10.23.2.12.1 ¶1–¶2의 timer 경로).
    #: 폐기 근거가 다르므로 `dropped`와 따로 센다. `drop_rate()`는 의도적으로
    #: 이 값을 포함하지 않는다 (lifetime 미적용이 기본이라 기존 정의가 유지된다).
    lifetime_dropped: dict[str, int] = field(default_factory=dict)
    internal_collisions: dict[str, int] = field(default_factory=dict)
    external_failures: dict[str, int] = field(default_factory=dict)
    ds_transmitted: int = 0
    pedca_txops: int = 0
    edca_txops: int = 0
    #: 수신자 기준 손상/정상 수신 수. 매체 전역의 시간 중첩(collision_events)과 달리
    #: **실제로 수신이 깨졌는지**를 센다. 공간 재사용이 있으면 둘이 크게 벌어진다.
    rx_corrupted: int = 0
    rx_decoded: int = 0

    def mean_latency(self, ac: str = "VO") -> float:
        vals = self.latencies.get(ac, [])
        return sum(vals) / len(vals) if vals else float("nan")

    def success_count(self, ac: str = "VO") -> int:
        return len(self.latencies.get(ac, []))

    def drop_rate(self, ac: str) -> float:
        ok = len(self.latencies.get(ac, []))
        bad = self.dropped.get(ac, 0)
        return bad / (ok + bad) if (ok + bad) else 0.0


@dataclass
class RunResult:
    """한 번의 시뮬레이션 실행 결과."""

    config_summary: dict
    sta_stats: list[StaStats]
    sim_time: int
    total_transmissions: int = 0
    medium_collisions: int = 0

    # ------------------------------------------------------------------
    def _select(
        self,
        pedca: bool | None,
        vo_only: bool = True,
        bss: int | None = None,
        measured_only: bool = True,
    ) -> list[StaStats]:
        """통계 대상 STA를 고른다.

        `measured_only`가 기본 True인 이유: 격자 배치에서 가장자리 BSS는 이웃 수가
        적어 간섭 조건이 다르다 (3x3 · 40 m에서 중앙 8개 vs 모서리 3개). 전체 평균은
        이질적인 것을 섞는 것이므로 `BssConfig.measured`로 대상을 제한한다.
        단일 BSS에서는 measured=True가 기본이라 아무 영향이 없다.
        `bss`를 명시하면 그쪽이 우선한다 — 특정 BSS를 직접 물었는데 measured 플래그
        때문에 빈 결과가 오면 놀랄 일이다.
        """
        if bss is not None:
            measured_only = False
        out = []
        for s in self.sta_stats:
            if vo_only and not s.vo_enabled:
                continue
            if pedca is not None and s.pedca_enabled != pedca:
                continue
            if bss is not None and s.bss_id != bss:
                continue
            if measured_only and not s.measured:
                continue
            out.append(s)
        return out

    def latencies(
        self, ac: str = "VO", pedca: bool | None = None, bss: int | None = None
    ) -> list[int]:
        vals: list[int] = []
        for s in self._select(pedca, bss=bss):
            vals.extend(s.latencies.get(ac, []))
        return vals

    def mean_latency(
        self, ac: str = "VO", pedca: bool | None = None, bss: int | None = None
    ) -> float:
        vals = self.latencies(ac, pedca, bss)
        return sum(vals) / len(vals) if vals else float("nan")

    def latency_percentiles(
        self, ac: str = "VO", pedca: bool | None = None,
        pcts=(90, 95, 99, 99.9), bss: int | None = None,
    ) -> dict[float, float]:
        vals = self.latencies(ac, pedca, bss)
        return {p: percentile(vals, p) for p in pcts}

    def fairness(self, ac: str = "VO", bss: int | None = None) -> float:
        means = [
            s.mean_latency(ac)
            for s in self._select(None, bss=bss)
            if s.success_count(ac) > 0
        ]
        return latency_fairness(means)

    def rx_corruption_rate(self) -> float:
        """수신자 기준 충돌률 — 시작된 수신 중 깨진 비율.

        `collision_rate`(매체 전역의 시간 중첩)와 구분할 것. 공간적으로 떨어진
        BSS들이 동시에 전송하면 collision_rate는 오르지만 이 값은 오르지 않는다.
        """
        bad = sum(s.rx_corrupted for s in self.sta_stats)
        good = sum(s.rx_decoded for s in self.sta_stats)
        total = bad + good
        return bad / total if total else 0.0

    def bss_ids(self) -> list[int]:
        return sorted({s.bss_id for s in self.sta_stats})

    def drop_rate(self, ac: str, pedca: bool | None = None) -> float:
        ok = bad = 0
        for s in self._select(pedca, vo_only=False):
            ok += len(s.latencies.get(ac, []))
            bad += s.dropped.get(ac, 0)
        return bad / (ok + bad) if (ok + bad) else 0.0

    def collision_rate(self) -> float:
        """전송 시도 대비 물리적 충돌 비율 (AGILE-Q 상태 벡터의 c_t)."""
        if self.total_transmissions == 0:
            return 0.0
        return self.medium_collisions / self.total_transmissions

    def summary(self) -> dict:
        out = {
            "sim_time_us": self.sim_time,
            "vo_mean_latency_us": self.mean_latency("VO"),
            "vo_mean_latency_pedca_us": self.mean_latency("VO", pedca=True),
            "vo_mean_latency_legacy_us": self.mean_latency("VO", pedca=False),
            "vo_percentiles_us": self.latency_percentiles("VO"),
            "vo_percentiles_pedca_us": self.latency_percentiles("VO", pedca=True),
            "vo_percentiles_legacy_us": self.latency_percentiles("VO", pedca=False),
            "vo_fairness": self.fairness("VO"),
            "vo_success": len(self.latencies("VO")),
            "vo_drop_rate": self.drop_rate("VO"),
            "be_drop_rate": self.drop_rate("BE"),
            "collision_rate": self.collision_rate(),
            "total_transmissions": self.total_transmissions,
            "rx_corruption_rate": self.rx_corruption_rate(),
            # MSDU lifetime 폐기 총계. 미적용(기본)이면 항상 0이다 — 0이 아니면
            # 위의 drop rate가 폐기 전부를 세고 있지 않다는 신호다.
            "lifetime_dropped": sum(
                sum(s.lifetime_dropped.values()) for s in self.sta_stats
            ),
            "ds_transmitted": sum(s.ds_transmitted for s in self.sta_stats),
            "pedca_txops": sum(s.pedca_txops for s in self.sta_stats),
            "edca_txops": sum(s.edca_txops for s in self.sta_stats),
        }
        out.update(self.config_summary)
        return out
