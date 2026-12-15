"""배치에서 읽어내는 값들 — 그림과 UI 표가 같은 데이터를 본다.

`pedca_sim.topology.Topology`가 이미 대부분을 준다 (`hidden_pairs`,
`asymmetric_pairs`, `sensing_summary`, `link_budget`). 여기서 하는 일은 두 가지다.

1. **JSON으로 나갈 모양으로 정리** — 브라우저가 표로 그린다
2. **STA 단위로 쪼개기** — `link_budget()`은 개수만 주는데, 그림에는 *어느* STA가
   미달인지 표시해야 한다. 계산은 `link_budget()`과 같은 식(양방향 중 나쁜 쪽)을
   쓴다. 같은 값이 나오는지는 `tests/test_gui_observables.py`가 대조한다
"""

from __future__ import annotations

from dataclasses import dataclass

from pedca_sim.sinr import max_mcs_for_snr

__all__ = [
    "StaLink", "link_budget_per_sta", "node_table",
    "sensing_relations", "neighbourhood",
]


@dataclass(frozen=True)
class StaLink:
    """STA 하나와 자기 AP 사이의 링크 예산."""

    sta_id: int
    bss_id: int
    ap_id: int
    distance_m: float
    #: STA->AP / AP->STA 수신전력
    up_rx_dbm: float
    down_rx_dbm: float
    #: 양방향 중 나쁜 쪽의 SNR. link_budget()과 같은 정의다.
    snr_db: float
    supported_mcs: int | None
    below_configured_mcs: bool

    def as_dict(self) -> dict:
        return {
            "sta_id": self.sta_id, "bss_id": self.bss_id, "ap_id": self.ap_id,
            "distance_m": round(self.distance_m, 2),
            "up_rx_dbm": round(self.up_rx_dbm, 1),
            "down_rx_dbm": round(self.down_rx_dbm, 1),
            "snr_db": round(self.snr_db, 1),
            "supported_mcs": self.supported_mcs,
            "below_configured_mcs": self.below_configured_mcs,
        }


def _ap_of(topo, bss_id: int):
    for n in topo.nodes:
        if n.is_ap and n.bss_id == bss_id:
            return n
    return None


def link_budget_per_sta(topo, *, mcs: int, noise_dbm: float, margin_db: float) -> list[StaLink]:
    """STA별 링크 예산. `Topology.link_budget()`의 STA 단위 분해다."""
    out: list[StaLink] = []
    for sta in topo.nodes:
        if sta.is_ap:
            continue
        ap = _ap_of(topo, sta.bss_id)
        if ap is None:
            continue
        up = topo.rx_power_dbm(sta.node_id, ap.node_id)
        down = topo.rx_power_dbm(ap.node_id, sta.node_id)
        snr = min(up, down) - noise_dbm
        best = max_mcs_for_snr(snr, margin_db)
        out.append(
            StaLink(
                sta_id=sta.node_id, bss_id=sta.bss_id, ap_id=ap.node_id,
                distance_m=sta.position.distance_to(ap.position),
                up_rx_dbm=up, down_rx_dbm=down, snr_db=snr,
                supported_mcs=best,
                below_configured_mcs=(best is None or best < mcs),
            )
        )
    return out


def node_table(topo) -> list[dict]:
    """노드 목록. 브라우저의 노드 표와 그림의 라벨이 같은 값을 쓴다."""
    return [
        {
            "node_id": n.node_id,
            "bss_id": n.bss_id,
            "is_ap": n.is_ap,
            "x": round(n.position.x, 2),
            "y": round(n.position.y, 2),
            "z": round(n.position.z, 2),
            "tx_power_dbm": n.tx_power_dbm,
            "antenna_gain_dbi": n.antenna_gain_dbi,
            "cell": list(n.cell),
        }
        for n in topo.nodes
    ]


def sensing_relations(topo, pd_dbm: float) -> dict:
    """히든 쌍과 비대칭 쌍.

    비대칭 쌍은 방향까지 준다 — `Topology.asymmetric_pairs()`는 쌍만 주고
    어느 쪽이 듣는지는 안 알려주는데, 화살표를 그리려면 방향이 필요하다.
    """
    hidden = [list(p) for p in topo.hidden_pairs(pd_dbm)]
    asym = []
    for a, b in topo.asymmetric_pairs(pd_dbm):
        # (listener, talker): listener가 talker를 듣는다. 반대 방향은 안 들린다.
        if topo.hears(a, b, pd_dbm):
            asym.append({"listener": a, "talker": b})
        else:
            asym.append({"listener": b, "talker": a})
    return {"hidden_pairs": hidden, "asymmetric_pairs": asym}


def neighbourhood(topo, node_id: int, pd_dbm: float) -> dict:
    """이 노드가 듣는 것 / 이 노드를 듣는 것.

    배치 뷰에서 노드를 고르면 강조하는 두 집합이다. 둘이 다를 수 있다는 것
    자체가 비대칭 센싱이고, 그게 이 그림으로 보고 싶은 것이다.
    """
    hears, heard_by = [], []
    for other in topo.nodes:
        if other.node_id == node_id:
            continue
        if topo.hears(node_id, other.node_id, pd_dbm):
            hears.append(other.node_id)
        if topo.hears(other.node_id, node_id, pd_dbm):
            heard_by.append(other.node_id)
    return {
        "node_id": node_id,
        "hears": sorted(hears),
        "heard_by": sorted(heard_by),
        # 한쪽으로만 들리는 상대. 이 집합이 비어 있지 않으면 비대칭 센싱이 있다.
        "asymmetric_with": sorted(set(heard_by) ^ set(hears)),
    }
