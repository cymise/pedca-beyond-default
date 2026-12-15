"""도달 반경 — 경로손실을 거꾸로 푼다.

배치 뷰의 "이 노드의 신호가 어디까지 가는가" 링이다. **AP와 STA가 다르다**:
TGax는 AP를 20 dBm/+0 dBi, STA를 15 dBm/−2 dBi로 규정하므로 같은 임계값이라도
반경이 크게 갈린다 (기본 설정에서 AP→STA 61 m, STA→STA 39 m).

경로손실 모델은 `pedca_sim.topology`의 것을 **그대로 가져다 쓴다.** GUI가 자기
식을 따로 들고 있으면 시뮬레이터와 그림이 어긋난다.

d는 3D 거리인데 그림은 평면이므로, 높이차를 뺀 **수평 반경**으로 환산해서 그린다
(AP 3 m, STA 1 m면 2 m 차이라 값은 거의 안 변하지만 개념은 맞춰 둔다).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pedca_sim.topology import LinkGeometry

__all__ = ["ReachRing", "reach_distance_m", "horizontal_radius_m", "reach_rings"]

#: 이분법 탐색 범위 (m). 위쪽은 실내 모델에서 의미가 없어질 만큼 크게 잡는다.
_D_MIN = 0.05
_D_MAX = 20_000.0


@dataclass(frozen=True)
class ReachRing:
    """도달 반경 하나."""

    #: "cca_pd" / "cca_ed" / "data"
    kind: str
    threshold_dbm: float
    #: 3D 거리 (m). 도달하지 않으면(임계값이 너무 높으면) 0.
    distance_m: float
    #: 그림에 그릴 수평 반경 (m)
    radius_m: float
    label: str


def reach_distance_m(
    path_loss,
    *,
    tx_power_dbm: float,
    tx_gain_dbi: float,
    rx_gain_dbi: float,
    threshold_dbm: float,
    freq_ghz: float = 5.0,
    num_walls: int = 0,
    num_floors: int = 0,
) -> float:
    """수신전력이 임계값과 같아지는 3D 거리 (m).

    수신전력은 거리에 대해 단조 감소하므로 이분법이면 충분하다 —
    경로손실 모델을 Protocol로만 알고 있어서 해석적 역산을 쓸 수 없다
    (`MatrixPathLoss`처럼 식이 아예 없는 모델도 있다).
    """
    eirp = tx_power_dbm + tx_gain_dbi + rx_gain_dbi

    def rx_at(d: float) -> float:
        link = LinkGeometry(
            distance_m=max(d, 1.0), num_walls=num_walls,
            num_floors=num_floors, freq_ghz=freq_ghz,
        )
        return eirp - path_loss.loss_db(link)

    if rx_at(_D_MIN) < threshold_dbm:
        return 0.0          # 코앞에서도 임계값을 못 넘는다
    if rx_at(_D_MAX) >= threshold_dbm:
        return _D_MAX       # 실질적으로 무한 (자유공간 + 높은 전력)
    lo, hi = _D_MIN, _D_MAX
    for _ in range(200):    # 200회면 배정밀도 한계까지 좁혀진다
        mid = (lo + hi) / 2.0
        if rx_at(mid) >= threshold_dbm:
            lo = mid
        else:
            hi = mid
    return lo


def horizontal_radius_m(distance_3d_m: float, height_delta_m: float) -> float:
    """3D 도달 거리를 평면 그림의 반경으로. 높이차보다 짧으면 0이다."""
    d2 = distance_3d_m ** 2 - height_delta_m ** 2
    return math.sqrt(d2) if d2 > 0 else 0.0


def reach_rings(
    path_loss,
    *,
    tx_power_dbm: float,
    tx_gain_dbi: float,
    rx_gain_dbi: float,
    cca_pd_dbm: float,
    cca_ed_dbm: float,
    data_threshold_dbm: float | None,
    freq_ghz: float = 5.0,
    num_walls: int = 0,
    height_delta_m: float = 0.0,
    mcs: int | None = None,
) -> list[ReachRing]:
    """CCA-PD / CCA-ED / 데이터(MCS) 세 반경.

    CCA-ED는 PD보다 14 dB 둔하므로 항상 더 **작다** — 실제로 ED만으로 busy가 되는
    일은 거의 없다는 사실(docs/GUIDE.md 2절)이 그림에서 바로 보인다.
    """
    specs = [
        ("cca_pd", cca_pd_dbm, "CCA-PD"),
        ("cca_ed", cca_ed_dbm, "CCA-ED"),
    ]
    if data_threshold_dbm is not None:
        specs.append(("data", data_threshold_dbm, f"MCS {mcs}" if mcs is not None else "data"))

    rings: list[ReachRing] = []
    for kind, threshold, label in specs:
        d = reach_distance_m(
            path_loss, tx_power_dbm=tx_power_dbm, tx_gain_dbi=tx_gain_dbi,
            rx_gain_dbi=rx_gain_dbi, threshold_dbm=threshold, freq_ghz=freq_ghz,
            num_walls=num_walls,
        )
        rings.append(
            ReachRing(
                kind=kind, threshold_dbm=threshold, distance_m=d,
                radius_m=horizontal_radius_m(d, height_delta_m), label=label,
            )
        )
    return rings
