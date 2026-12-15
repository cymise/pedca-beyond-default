"""하네스 KPI — 에피소드 전체와 구간(phase)별.

주 지표는 **최악 VO STA p95**다 (DECISIONS.md 결정 3, DESIGN-traffic §10.2 결정 9).
정의는 기존 함수와 **같은 정의**를 쓴다 — 새로 발명하지 않는다.

| KPI | 정의 | 출처(같은 정의) |
|---|---|---|
| `worst_vo_p95_us` / `worst_vo_p99_us` | VO STA별 분위수(선형 보간)의 최댓값. 표본 0개 STA가 있으면 NaN | `scenarios.worst_sta_p95` (p99는 같은 규칙을 q만 바꿔) |
| `worst_vo_sta` | 위 p95의 최악 STA id (NaN이면 표본 0개인 첫 STA) | `worst_sta_p95()["worst_sta_id"]` |
| `pooled_vo_p95_us` / `pooled_vo_p99_us` | VO STA 전원의 지연을 합친 분포의 분위수 | `scenarios.aggregate_vo_latency_percentile` |
| `vo_mean_us`, `vo_samples` | 합친 분포의 평균·표본 수 | `RunResult.mean_latency("VO")` |
| `jain_vo_mean_latency` | VO STA별 평균 지연의 역수에 Jain index (표본 있는 STA만) | `RunResult.fairness("VO")` = `metrics.latency_fairness` |
| `be_txops_ap` / `be_txops_sta` / `be_txops` | AP의 `edca_txops` / 비-VO STA `edca_txops` 합 / 둘의 합 | `experiments/main_1144.py::_row` |
| `ap_txop_share` | `be_txops_ap / be_txops` | 같음 |
| `be_success_ap` / `be_success_sta` | AP / 비-VO STA의 AC_BE 성공 MSDU 수 | 같음 |
| `drops_retry` / `drops_lifetime` | 전 STA·전 AC 재시도 한도 폐기 / lifetime 폐기 | `StaStats.dropped` / `.lifetime_dropped` |
| `vo_drops_retry` / `vo_drops_lifetime` | 위를 모집단 STA의 AC_VO로 한정 | 같음 |
| `ds_transmitted` | DS-CTS 송신 수 (전 STA) | `StaStats.ds_transmitted` |
| `pedca_txops` | P-EDCA TXOP 수 (전 STA) | `StaStats.pedca_txops` |
| `collision_rate` | 매체 충돌 / 전송 | `RunResult.collision_rate()` |
| `decisions` / `actions_applied` / `rejections` | 결정(select) 수 / 실제 적용 수 / 거부 수 | 하네스 |
| `decision_ms_mean` / `decision_ms_max` | select의 벽시계 지연 (ms) | 하네스 |

**뺀 것**: `be_throughput_bps` — 바이트 카운터가 시뮬레이터에 없다. AC_BE full buffer
프레임은 크기 없는 자리표시자이고 길이는 전송 시점에 "TXOP limit을 채우는 크기"로
발명된다(`sta.py::_build_data_frame`). 카운터 없이 만들면 추측이 되므로 대신
`be_success_*`(MSDU 수)를 싣는다.

## BE TXOP의 역할 가정

`StaStats.edca_txops`는 AC 무관 합계라, 그것이 곧 BE TXOP 수가 되려면 1144r1 프리셋의
역할 구분이 성립해야 한다 — AP는 다운링크 BE만, 비-VO STA는 업링크 BE만, VO STA는 BE
없음 (`main_1144.py::_row` 독스트링). 에피소드 전체 카운터로 그 가정을 점검하고
(`Roles.be_roles_ok`), 깨졌으면 `be_txops*`·`ap_txop_share`를 NaN으로 둔다 — 숫자를
내되 틀린 숫자를 내지는 않는다.

## 모집단

VO 지연 KPI의 모집단은 **AP가 아닌 VO STA 전원**이다 (`pooled_vo_latencies`와 같은
규칙). 구간이 `kpi_sta_ids`를 주면 그것으로 갈아끼운다(S2 대비). 다중 BSS의 measured
필터는 이 버전의 범위 밖이다 — 본실험 세트 v1은 1 BSS 전용이다.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Iterable, Mapping, Sequence

from ..config import AC_LIST
from ..metrics import RunResult, latency_fairness, percentile

__all__ = [
    "KPI_KEYS",
    "TIMING_KPI_KEYS",
    "Counters",
    "Roles",
    "compute_kpi",
    "pooled_percentile",
    "result_fingerprint",
    "vo_samples_from_result",
    "worst_sta_percentile",
]

_NAN = float("nan")

#: KPI 열 순서 (CSV·표). 이름에 단위(_us)를 붙였다.
KPI_KEYS: tuple[str, ...] = (
    "worst_vo_p95_us",
    "worst_vo_p99_us",
    "worst_vo_sta",
    "pooled_vo_p95_us",
    "pooled_vo_p99_us",
    "vo_mean_us",
    "vo_samples",
    "jain_vo_mean_latency",
    "be_txops",
    "be_txops_ap",
    "be_txops_sta",
    "ap_txop_share",
    "be_success_ap",
    "be_success_sta",
    "drops_retry",
    "drops_lifetime",
    "vo_drops_retry",
    "vo_drops_lifetime",
    "ds_transmitted",
    "pedca_txops",
    "collision_rate",
    "decisions",
    "actions_applied",
    "rejections",
    "decision_ms_mean",
    "decision_ms_max",
)

#: 벽시계에 의존하는 KPI — 같은 입력이어도 실행마다 다르다. 결정성 비교에서 뺄 것.
TIMING_KPI_KEYS: tuple[str, ...] = ("decision_ms_mean", "decision_ms_max")


# ======================================================================
# 분위수 — 기존 정의 그대로
# ======================================================================
def worst_sta_percentile(
    per_sta: Mapping[int, Sequence[float]], q: float
) -> tuple[float, int | None]:
    """STA별 q 분위수(선형 보간) 중 최악값과 그 STA id.

    `scenarios.worst_sta_p95`와 **같은 규칙**이다 (q=95에서 값이 같음을 테스트가 고정한다).
      - 분위수는 `metrics.percentile` (선형 보간, nearest-rank 아님).
      - 표본이 0개인 STA가 하나라도 있으면 최악값은 NaN이고 id는 그 첫 STA다 —
        0으로도 무한대로도 바꾸지 않는다 ("측정 자체가 없다"를 숨기지 않는다).
      - 동률이면 `per_sta`의 순서에서 먼저 나온 STA.

    모집단이 비어 있으면 (NaN, None).
    """
    ids = list(per_sta)
    if not ids:
        return _NAN, None
    values = {i: percentile(list(per_sta[i]), q) for i in ids}
    empty = [i for i in ids if math.isnan(values[i])]
    if empty:
        return _NAN, empty[0]
    worst = max(ids, key=lambda i: values[i])
    return values[worst], worst


def pooled_percentile(per_sta: Mapping[int, Sequence[float]], q: float) -> float:
    """모집단 STA의 지연을 **합친 뒤** 한 번 자른 q 분위수 (선형 보간).

    `scenarios.aggregate_vo_latency_percentile`과 같은 정의다 — STA별 분위수의 평균이
    아니다. 표본이 없으면 NaN.
    """
    pooled = [x for samples in per_sta.values() for x in samples]
    return percentile(pooled, q)


# ======================================================================
# 카운터 — 창 경계 스냅샷의 차분
# ======================================================================
@dataclass
class Counters:
    """단조 증가 카운터의 묶음. 창 하나의 **증분**이나 구간·에피소드의 **합**을 담는다.

    키가 `(sta_id, ac)`인 것은 STA×AC별, `sta_id`인 것은 STA별이다. 원천은 시뮬레이터의
    추가 전용(append-only) 리스트 길이와 정수 카운터다 — 창 경계에서 길이를 찍어 차분하면
    창별 값이 되고, 그 합이 `Simulator.collect()`의 값과 정확히 같다(테스트가 고정한다).
    """

    success: dict = field(default_factory=dict)          # (sta, ac) -> 성공 MSDU 수
    retry_drops: dict = field(default_factory=dict)      # (sta, ac) -> 재시도 한도 폐기
    lifetime_drops: dict = field(default_factory=dict)   # (sta, ac) -> lifetime 폐기
    ds_transmitted: dict = field(default_factory=dict)   # sta -> DS-CTS 송신
    pedca_txops: dict = field(default_factory=dict)      # sta -> P-EDCA TXOP
    edca_txops: dict = field(default_factory=dict)       # sta -> EDCA TXOP (AC 무관)
    transmissions: int = 0
    collisions: int = 0

    _KEYED = ("success", "retry_drops", "lifetime_drops", "ds_transmitted",
              "pedca_txops", "edca_txops")

    # ------------------------------------------------------------------
    @classmethod
    def snapshot(cls, sim) -> "Counters":
        """시뮬레이터의 **누적** 카운터를 지금 찍는다 (읽기 전용)."""
        out = cls()
        for sta in sim.stations:
            for ac in AC_LIST:
                edcaf = sta.edcafs[ac]
                out.success[(sta.id, ac)] = len(edcaf.tx_success)
                out.retry_drops[(sta.id, ac)] = len(edcaf.tx_dropped)
                out.lifetime_drops[(sta.id, ac)] = len(edcaf.tx_lifetime_dropped)
            out.ds_transmitted[sta.id] = sta.pedca.ds_transmitted
            out.pedca_txops[sta.id] = sta.pedca_txops
            out.edca_txops[sta.id] = sta.edca_txops
        out.transmissions = sim.channel.transmission_count
        out.collisions = sim.channel.collision_events
        return out

    @classmethod
    def zero_like(cls, other: "Counters") -> "Counters":
        """같은 키에 전부 0. 시뮬레이터가 막 만들어진 t=0의 누적값이다."""
        out = cls()
        for name in cls._KEYED:
            setattr(out, name, {key: 0 for key in getattr(other, name)})
        return out

    @classmethod
    def from_run_result(cls, result: RunResult) -> "Counters":
        """`RunResult`(= `Simulator.collect()`)에서 같은 카운터를 읽는다."""
        out = cls()
        for s in result.sta_stats:
            for ac in AC_LIST:
                out.success[(s.sta_id, ac)] = len(s.latencies.get(ac, []))
                out.retry_drops[(s.sta_id, ac)] = s.dropped.get(ac, 0)
                out.lifetime_drops[(s.sta_id, ac)] = s.lifetime_dropped.get(ac, 0)
            out.ds_transmitted[s.sta_id] = s.ds_transmitted
            out.pedca_txops[s.sta_id] = s.pedca_txops
            out.edca_txops[s.sta_id] = s.edca_txops
        out.transmissions = result.total_transmissions
        out.collisions = result.medium_collisions
        return out

    # ------------------------------------------------------------------
    def minus(self, earlier: "Counters") -> "Counters":
        """`self - earlier` (키별). 창의 증분을 만든다."""
        out = Counters()
        for name in self._KEYED:
            mine, theirs = getattr(self, name), getattr(earlier, name)
            setattr(out, name, {key: mine[key] - theirs.get(key, 0) for key in mine})
        out.transmissions = self.transmissions - earlier.transmissions
        out.collisions = self.collisions - earlier.collisions
        return out

    @classmethod
    def total(cls, parts: Iterable["Counters"]) -> "Counters":
        """증분들의 합. 빈 입력이면 빈 카운터(모든 합이 0)."""
        out = cls()
        for part in parts:
            for name in cls._KEYED:
                acc, add = getattr(out, name), getattr(part, name)
                for key, value in add.items():
                    acc[key] = acc.get(key, 0) + value
            out.transmissions += part.transmissions
            out.collisions += part.collisions
        return out

    def comparable(self) -> dict:
        """동등 비교용 dict (0인 항목은 뺀다 — 키 집합 차이를 무시하기 위해)."""
        out: dict = {}
        for name in self._KEYED:
            out[name] = {k: v for k, v in getattr(self, name).items() if v}
        out["transmissions"] = self.transmissions
        out["collisions"] = self.collisions
        return out


# ======================================================================
# 역할 — 누가 VO STA이고 누가 AP인가
# ======================================================================
@dataclass(frozen=True)
class Roles:
    """KPI 집계의 역할 구분. 실행 중에 바뀌지 않는 성질만 담는다.

    `vo_enabled`는 액션으로 바뀌지 않는다 (P-EDCA **멤버십**은 바뀔 수 있지만 VO 여부는
    아니다). 그래서 에피소드 시작 시점에 한 번 정한다.
    """

    vo_ids: tuple[int, ...]       # AP가 아닌 VO STA (정렬)
    ap_ids: tuple[int, ...]       # AP
    non_vo_ids: tuple[int, ...]   # AP도 VO도 아닌 STA (배경 BE)
    #: BE TXOP 역할 가정이 성립하는가 (모듈 독스트링). False면 be_txops* = NaN.
    be_roles_ok: bool = True

    @classmethod
    def from_stations(cls, stations) -> "Roles":
        return cls(
            vo_ids=tuple(sorted(s.id for s in stations if s.vo_enabled and not s.is_ap)),
            ap_ids=tuple(sorted(s.id for s in stations if s.is_ap)),
            non_vo_ids=tuple(
                sorted(s.id for s in stations if not s.vo_enabled and not s.is_ap)
            ),
        )

    def with_be_check(self, episode: Counters) -> "Roles":
        """에피소드 전체 카운터로 BE 역할 가정을 점검한 사본.

        활동 = 성공 또는 폐기가 1건이라도 있음. AP·비-VO STA는 AC_BE 밖에 활동이 없어야
        하고, VO STA는 AC_BE 활동이 없어야 한다 — 그래야 `edca_txops`(AC 무관)가 역할별로
        곧 BE TXOP 수가 된다.
        """

        def active(sta_id: int, ac: str) -> bool:
            key = (sta_id, ac)
            return bool(
                episode.success.get(key, 0)
                or episode.retry_drops.get(key, 0)
                or episode.lifetime_drops.get(key, 0)
            )

        ok = all(
            not active(i, ac)
            for i in (*self.ap_ids, *self.non_vo_ids)
            for ac in AC_LIST
            if ac != "BE"
        ) and not any(active(i, "BE") for i in self.vo_ids)
        return Roles(self.vo_ids, self.ap_ids, self.non_vo_ids, be_roles_ok=ok)


# ======================================================================
# KPI 계산 — 전체·구간·창이 같은 함수를 쓴다
# ======================================================================
def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else _NAN


def compute_kpi(
    vo_samples: Mapping[int, Sequence[int]],
    counters: Counters,
    roles: Roles,
    population: Sequence[int] | None = None,
    records: Iterable[Mapping] = (),
) -> dict:
    """KPI 한 벌. 전체(에피소드)·구간·창 모두 이 함수다 — 정의가 갈라지지 않는다.

    Args:
        vo_samples: `{sta_id: [AC_VO 지연 us, ...]}`. 없는 STA는 표본 0개로 본다.
        counters: 그 범위의 카운터 합 (`Counters`).
        roles: 역할 구분 (`Roles.with_be_check`를 거친 것).
        population: VO 지연 KPI의 모집단. None이면 `roles.vo_ids`.
        records: 그 범위의 결정 로그 레코드 (`decided`가 True인 것만 센다).

    Returns:
        `KPI_KEYS` 순서의 dict.
    """
    pop = tuple(roles.vo_ids if population is None else population)
    per_sta = {i: list(vo_samples.get(i, ())) for i in pop}
    pooled = [x for i in pop for x in per_sta[i]]

    worst95, worst_id = worst_sta_percentile(per_sta, 95)
    worst99, _ = worst_sta_percentile(per_sta, 99)

    if roles.be_roles_ok:
        be_ap = sum(counters.edca_txops.get(i, 0) for i in roles.ap_ids)
        be_sta = sum(counters.edca_txops.get(i, 0) for i in roles.non_vo_ids)
        be_total = be_ap + be_sta
        share = be_ap / be_total if be_total else _NAN
    else:
        be_ap = be_sta = be_total = share = _NAN

    decided = [r for r in records if r.get("decided")]
    latencies_ms = [r["decision_ms"] for r in decided if r.get("decision_ms") is not None]

    kpi = {
        "worst_vo_p95_us": worst95,
        "worst_vo_p99_us": worst99,
        "worst_vo_sta": worst_id,
        "pooled_vo_p95_us": percentile(pooled, 95),
        "pooled_vo_p99_us": percentile(pooled, 99),
        "vo_mean_us": _mean(pooled),
        "vo_samples": len(pooled),
        "jain_vo_mean_latency": latency_fairness(
            _mean(samples) for samples in per_sta.values() if samples
        ),
        "be_txops": be_total,
        "be_txops_ap": be_ap,
        "be_txops_sta": be_sta,
        "ap_txop_share": share,
        "be_success_ap": sum(counters.success.get((i, "BE"), 0) for i in roles.ap_ids),
        "be_success_sta": sum(
            counters.success.get((i, "BE"), 0) for i in roles.non_vo_ids
        ),
        "drops_retry": sum(counters.retry_drops.values()),
        "drops_lifetime": sum(counters.lifetime_drops.values()),
        "vo_drops_retry": sum(counters.retry_drops.get((i, "VO"), 0) for i in pop),
        "vo_drops_lifetime": sum(
            counters.lifetime_drops.get((i, "VO"), 0) for i in pop
        ),
        "ds_transmitted": sum(counters.ds_transmitted.values()),
        "pedca_txops": sum(counters.pedca_txops.values()),
        "collision_rate": (
            counters.collisions / counters.transmissions if counters.transmissions else 0.0
        ),
        "decisions": len(decided),
        "actions_applied": sum(1 for r in decided if r.get("applied")),
        "rejections": sum(1 for r in decided if r.get("rejection") is not None),
        "decision_ms_mean": _mean(latencies_ms),
        "decision_ms_max": max(latencies_ms) if latencies_ms else _NAN,
    }
    assert tuple(kpi) == KPI_KEYS  # 열 순서가 상수와 갈라지면 CSV가 조용히 어긋난다
    return kpi


# ======================================================================
# RunResult 헬퍼
# ======================================================================
def vo_samples_from_result(result: RunResult) -> dict[int, list[int]]:
    """`RunResult`에서 STA별 AC_VO 지연 (`StaStats.latencies["VO"]`)."""
    return {s.sta_id: list(s.latencies.get("VO", [])) for s in result.sta_stats}


def result_fingerprint(result: RunResult) -> str:
    """실행 결과의 지문 (sha256). per-STA 통계 전부 + 전송·충돌 수 + 시계.

    `config_summary`는 넣지 않는다 — 궤적이 아니라 설정의 기록이고, 정책 비교(같은 설정)
    에서는 어차피 같다. 두 실행이 같은 궤적을 밟았는지 한 줄로 비교하는 데 쓴다.
    """
    payload = {
        "sim_time": result.sim_time,
        "transmissions": result.total_transmissions,
        "collisions": result.medium_collisions,
        "sta": [asdict(s) for s in result.sta_stats],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()
