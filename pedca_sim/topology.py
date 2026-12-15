"""물리 배치 · 경로손실 · 수신전력.

현재 MAC 코드는 "A는 B를 못 듣는다"를 `STA.hidden_nodes` 집합으로 **사람이 지정**한다.
이 모듈은 그것을 **좌표에서 유도**하는 쪽으로 바꾸기 위한 토대다.

    좌표  ->  거리  ->  경로손실  ->  수신전력 행렬  ->  CCA 판정

배치는 정적이므로 행렬을 초기화 때 한 번 계산하고 이후 조회만 한다.
40 노드면 1600칸이라 런타임 비용은 사실상 0이다.

## 출처

경로손실 식과 RF 파라미터는 **IEEE 802.11-14/0980r14, "TGax Simulation Scenarios"**
원문에서 옮겼다 (docs/REFERENCES.md 6절). 세 시나리오의 식이 문서에 이렇게 적혀 있다.

    Residential   PL(d) = 40.05 + 20*log10(fc/2.4) + 20*log10(min(d,5))
                          + (d>5) * 35*log10(d/5)
                          + 18.3*F^((F+2)/(F+1)-0.46) + 5*W
    Enterprise    PL(d) = 40.05 + 20*log10(fc/2.4) + 20*log10(min(d,10))
                          + (d>10) * 35*log10(d/10) + 7*W
    Indoor BSS    PL(d) = 40.05 + 20*log10(fc/2.4) + 20*log10(min(d,10))
                          + (d>10) * 35*log10(d/10)

    d = max(3D distance [m], 1)
    fc = frequency [GHz]          # 5 GHz 대역이면 5.0, 2.4 GHz 대역이면 2.4
    F = number of floors traversed
    W = number of walls traversed in x-direction plus ... in y-direction

**이 모듈은 shadowing을 넣지 않는다.** 원문은 "Log-normal with 5 dB standard
deviation, iid across all links"를 규정하지만, 그러면 배치가 결정론적이지 않게 되어
"같은 배치 → 같은 센싱 행렬"이 깨진다. 통제 가능한 독립변수로 쓰려는 설계 의도
(docs/DESIGN-phy-topology.md 1.0.3절)와 충돌하므로 별도 옵션으로 남긴다.
논문에 쓸 때 **명시해야 하는 이탈점**이다.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Iterable, Protocol, Sequence

__all__ = [
    "Position", "LinkGeometry", "PathLossModel",
    "FreeSpacePathLoss", "LogDistance", "MatrixPathLoss",
    "TGaxResidential", "TGaxEnterprise", "TGaxIndoorSmallBss",
    "Node", "Topology",
    "TGAX_STA_TX_POWER_DBM", "TGAX_AP_TX_POWER_DBM",
    "TGAX_STA_ANTENNA_GAIN_DBI", "TGAX_AP_ANTENNA_GAIN_DBI",
    "TGAX_NOISE_FIGURE_DB", "TGAX_SHADOWING_SIGMA_DB",
    "cca_pd_threshold_dbm", "cca_ed_threshold_dbm", "noise_floor_dbm",
]

# --- 11-14/0980r14 공통 RF 파라미터 (Scenario 1 표) ---
TGAX_STA_TX_POWER_DBM = 15.0      # "STA TX Power: 15 dBm per antenna"
TGAX_AP_TX_POWER_DBM = 20.0       # "AP TX Power: 20 dBm per antenna"
TGAX_STA_ANTENNA_GAIN_DBI = -2.0  # "STA antenna gain: -2dBi"
TGAX_AP_ANTENNA_GAIN_DBI = 0.0    # "AP antenna gain: +0dBi"
TGAX_NOISE_FIGURE_DB = 7.0        # "Noise Figure: 7dB"
TGAX_SHADOWING_SIGMA_DB = 5.0     # 미적용 — 위 docstring 참조


# ======================================================================
# 임계값 / 잡음
# ======================================================================
def cca_pd_threshold_dbm(bandwidth_mhz: int = 20) -> float:
    """CCA-PD (프리앰블 검출) 임계값. **대역폭에 따라 완화된다.**

    802.11-2020 §17.3.10.6.1이 20 MHz에서 −82 dBm으로 규정하고,
    Table 36-69(EHT/UHR 최소 감도)의 BPSK 1/2 행이 대역폭별 값을 준다:
    −82(20M) / −79(40M) / −76(80M) / −73(160M). 정확히 10·log10(BW/20)이다.
    잡음 전력이 대역폭에 비례하므로 감도가 그만큼 떨어진다.
    """
    return -82.0 + 10.0 * math.log10(bandwidth_mhz / 20.0)


def cca_ed_threshold_dbm() -> float:
    """CCA-ED (에너지 검출) 임계값. **대역폭과 무관하게 20 MHz 서브채널당 −62 dBm.**

    §19.3.19.6.4가 관계를 명시한다: "any signal 20 dB or more above the minimum
    modulation and coding rate sensitivity (−82 + 20 = −62 dBm)". 즉 'PD + 20 dB'는
    통념이 아니라 조문에 있는 값이고, 그 20 dB가 프리앰블 상관 처리이득에 해당한다.
    §27.3.22.6.5(HE)와 §36.3.23.6.4(EHT/UHR)는 "on the 20 MHz subchannel"로 규정하므로
    **운용 대역폭에 따라 스케일링되지 않는다** — PD와 다른 점이다.
    """
    return -62.0


def noise_floor_dbm(bandwidth_mhz: int = 80,
                    noise_figure_db: float = TGAX_NOISE_FIGURE_DB) -> float:
    """열잡음 전력. -174 dBm/Hz + 10log10(BW) + NF."""
    return -174.0 + 10.0 * math.log10(bandwidth_mhz * 1e6) + noise_figure_db


# ======================================================================
# 기하
# ======================================================================
@dataclass(frozen=True)
class Position:
    """3D 좌표 (m). z는 바닥 기준 높이."""

    x: float
    y: float
    z: float = 0.0

    def distance_to(self, other: "Position") -> float:
        return math.dist((self.x, self.y, self.z), (other.x, other.y, other.z))


@dataclass(frozen=True)
class LinkGeometry:
    """경로손실 모델의 입력. 노드 쌍 하나에 대응한다."""

    distance_m: float
    num_walls: int = 0
    num_floors: int = 0
    freq_ghz: float = 5.0


class PathLossModel(Protocol):
    def loss_db(self, link: LinkGeometry) -> float: ...


# ======================================================================
# 경로손실 모델
# ======================================================================
@dataclass(frozen=True)
class FreeSpacePathLoss:
    """FSPL. 해석적으로 정확하므로 **검증 기준선**으로 쓴다.

    PL = 20·log10(d) + 20·log10(f) + 32.44   (d in km 아니라 m, f in MHz 기준 변환식)
    """

    def loss_db(self, link: LinkGeometry) -> float:
        d = max(link.distance_m, 1e-9)
        return (
            20.0 * math.log10(d)
            + 20.0 * math.log10(link.freq_ghz * 1e9)
            - 147.55  # 20*log10(4*pi/c)
        )


@dataclass(frozen=True)
class LogDistance:
    """범용 log-distance. 지수를 손으로 지정해 쓴다."""

    exponent: float = 3.0
    d0_m: float = 1.0
    pl_d0_db: float = 47.0

    def loss_db(self, link: LinkGeometry) -> float:
        d = max(link.distance_m, self.d0_m)
        return self.pl_d0_db + 10.0 * self.exponent * math.log10(d / self.d0_m)


def _tgax_distance_term(d: float, freq_ghz: float, breakpoint_m: float) -> float:
    """세 TGax 시나리오가 공유하는 거리 항. d = max(3D distance, 1)."""
    d = max(d, 1.0)
    loss = (
        40.05
        + 20.0 * math.log10(freq_ghz / 2.4)
        + 20.0 * math.log10(min(d, breakpoint_m))
    )
    if d > breakpoint_m:
        loss += 35.0 * math.log10(d / breakpoint_m)
    return loss


@dataclass(frozen=True)
class TGaxResidential:
    """11-14/0980r14 Scenario 1 (Residential). d_BP = 5 m, 벽 5 dB, 층 항 있음."""

    wall_loss_db: float = 5.0
    breakpoint_m: float = 5.0

    def loss_db(self, link: LinkGeometry) -> float:
        loss = _tgax_distance_term(link.distance_m, link.freq_ghz, self.breakpoint_m)
        f = link.num_floors
        if f > 0:
            # 18.3 * F^((F+2)/(F+1) - 0.46) — 층수에 대해 체감(sublinear)한다.
            loss += 18.3 * f ** ((f + 2) / (f + 1) - 0.46)
        return loss + self.wall_loss_db * link.num_walls


@dataclass(frozen=True)
class TGaxEnterprise:
    """11-14/0980r14 Scenario 2 (Enterprise). d_BP = 10 m, 사무실 벽 7 dB, 층 항 없음."""

    wall_loss_db: float = 7.0
    breakpoint_m: float = 10.0

    def loss_db(self, link: LinkGeometry) -> float:
        loss = _tgax_distance_term(link.distance_m, link.freq_ghz, self.breakpoint_m)
        return loss + self.wall_loss_db * link.num_walls


@dataclass(frozen=True)
class TGaxIndoorSmallBss:
    """11-14/0980r14 Scenario 3 (Indoor small BSS). 장애물 항이 없다."""

    breakpoint_m: float = 10.0

    def loss_db(self, link: LinkGeometry) -> float:
        return _tgax_distance_term(link.distance_m, link.freq_ghz, self.breakpoint_m)


@dataclass
class MatrixPathLoss:
    """dB 행렬을 직접 넣는다. 논문 재현이나 특정 토폴로지 강제에 쓴다.

    `Topology`가 노드 인덱스로 조회하므로 `loss_db()`가 아니라 `loss_for()`를 쓴다.
    모든 칸을 0으로 두면 전원 상호 가청 = 현재의 `ideal` 모델과 같아진다.
    """

    matrix_db: Sequence[Sequence[float]]

    def loss_for(self, i: int, j: int) -> float:
        return float(self.matrix_db[i][j])

    def loss_db(self, link: LinkGeometry) -> float:  # pragma: no cover
        raise TypeError("MatrixPathLoss는 인덱스로 조회한다 (Topology가 처리)")


# ======================================================================
# 노드 / 토폴로지
# ======================================================================
@dataclass
class Node:
    """배치된 노드 하나.

    `cell`은 방/아파트/큐비클의 격자 좌표다. 벽·층 수를 여기서 센다 —
    원문이 "walls traversed in x-direction plus ... in y-direction"으로
    맨해튼 방식을 규정하므로 격자 좌표 차의 절댓값 합이 곧 벽 수다.
    같은 셀에 있으면 0이 되므로, 개방 공간 배치는 전부 같은 셀을 주면 된다.
    """

    node_id: int
    position: Position
    bss_id: int = 0
    is_ap: bool = False
    tx_power_dbm: float = TGAX_STA_TX_POWER_DBM
    antenna_gain_dbi: float = TGAX_STA_ANTENNA_GAIN_DBI
    cell: tuple[int, int, int] = (0, 0, 0)

    @classmethod
    def ap(cls, node_id: int, position: Position, bss_id: int = 0, **kw) -> "Node":
        kw.setdefault("tx_power_dbm", TGAX_AP_TX_POWER_DBM)
        kw.setdefault("antenna_gain_dbi", TGAX_AP_ANTENNA_GAIN_DBI)
        return cls(node_id, position, bss_id=bss_id, is_ap=True, **kw)


class Topology:
    """노드 배치와 수신전력 행렬.

    수신전력은 단순 합이다:
        P_rx[i][j] = P_tx[i] + G_tx[i] + G_rx[j] - PL(link)
    """

    def __init__(
        self,
        nodes: Iterable[Node],
        path_loss: PathLossModel | MatrixPathLoss,
        freq_ghz: float = 5.0,
        shadowing_sigma_db: float = 0.0,
        shadowing_rng: "random.Random | None" = None,
    ) -> None:
        self.nodes: list[Node] = sorted(nodes, key=lambda n: n.node_id)
        self.path_loss = path_loss
        self.freq_ghz = freq_ghz
        self.shadowing_sigma_db = shadowing_sigma_db
        if shadowing_sigma_db and isinstance(path_loss, MatrixPathLoss):
            raise ValueError(
                "MatrixPathLoss는 손실을 직접 지정하는 모델이므로 shadowing과 "
                "함께 쓸 수 없다. 행렬에 원하는 값을 미리 넣을 것."
            )
        self._shadow_rng = shadowing_rng
        self._index = {n.node_id: i for i, n in enumerate(self.nodes)}
        if len(self._index) != len(self.nodes):
            raise ValueError("node_id가 중복되었다")
        self._shadow_cache: dict[tuple[int, int], float] = {}
        self._rx_power = self._build_matrix()

    # ------------------------------------------------------------------
    def link(self, tx_id: int, rx_id: int) -> LinkGeometry:
        a, b = self.node(tx_id), self.node(rx_id)
        cx, cy, cz = a.cell
        dx, dy, dz = b.cell
        return LinkGeometry(
            distance_m=a.position.distance_to(b.position),
            num_walls=abs(cx - dx) + abs(cy - dy),
            num_floors=abs(cz - dz),
            freq_ghz=self.freq_ghz,
        )

    def _shadowing_db(self, i: int, j: int) -> float:
        """링크(무순서 쌍)당 log-normal shadowing 오프셋.

        11-14/0980r14: "Log-normal with 5 dB standard deviation, iid across all links".

        **쌍 단위로 한 번만 뽑아 양방향에 같은 값을 쓴다.** 전파는 상호적이므로
        A->B와 B->A의 차폐가 독립일 수 없다. 원문의 "iid across all links"에서
        link를 노드 쌍으로 읽은 것이고, 이 해석은 논문에 명시할 것.
        """
        if not self.shadowing_sigma_db:
            return 0.0
        key = (min(i, j), max(i, j))
        value = self._shadow_cache.get(key)
        if value is None:
            rng = self._shadow_rng or random.Random(0)
            value = rng.gauss(0.0, self.shadowing_sigma_db)
            self._shadow_cache[key] = value
        return value

    def _build_matrix(self) -> list[list[float]]:
        n = len(self.nodes)
        matrix = [[0.0] * n for _ in range(n)]
        use_index = isinstance(self.path_loss, MatrixPathLoss)
        self._shadow_cache: dict[tuple[int, int], float] = {}
        for i, tx in enumerate(self.nodes):
            for j, rx in enumerate(self.nodes):
                if i == j:
                    matrix[i][j] = float("inf")  # 자기 자신은 의미 없음
                    continue
                if use_index:
                    loss = self.path_loss.loss_for(i, j)
                else:
                    loss = self.path_loss.loss_db(self.link(tx.node_id, rx.node_id))
                    loss += self._shadowing_db(i, j)
                matrix[i][j] = (
                    tx.tx_power_dbm + tx.antenna_gain_dbi + rx.antenna_gain_dbi - loss
                )
        return matrix

    # ------------------------------------------------------------------
    def node(self, node_id: int) -> Node:
        return self.nodes[self._index[node_id]]

    def rx_power_dbm(self, tx_id: int, rx_id: int) -> float:
        """tx가 송신할 때 rx에 도달하는 전력 (dBm)."""
        return self._rx_power[self._index[tx_id]][self._index[rx_id]]

    def path_loss_db(self, tx_id: int, rx_id: int) -> float:
        tx = self.node(tx_id)
        rx = self.node(rx_id)
        return tx.tx_power_dbm + tx.antenna_gain_dbi + rx.antenna_gain_dbi - (
            self.rx_power_dbm(tx_id, rx_id)
        )

    # ------------------------------------------------------------------
    # 배치를 가정이 아니라 관측량으로 (설계안 1.0.4절)
    # ------------------------------------------------------------------
    def hears(self, listener_id: int, talker_id: int, pd_dbm: float) -> bool:
        return self.rx_power_dbm(talker_id, listener_id) >= pd_dbm

    def hidden_pairs(self, pd_dbm: float) -> list[tuple[int, int]]:
        """같은 AP에 도달하면서 서로를 못 듣는 STA 쌍.

        비대칭을 살리기 위해 **양쪽 모두 못 듣는 경우만** 히든으로 본다.
        한쪽만 못 듣는 경우는 `asymmetric_pairs()`로 따로 센다.
        """
        out = []
        stations = [n for n in self.nodes if not n.is_ap]
        for i, a in enumerate(stations):
            for b in stations[i + 1:]:
                if a.bss_id != b.bss_id:
                    continue
                ap = self._ap_of(a.bss_id)
                if ap is None:
                    continue
                if not (self.hears(ap.node_id, a.node_id, pd_dbm)
                        and self.hears(ap.node_id, b.node_id, pd_dbm)):
                    continue
                if not self.hears(a.node_id, b.node_id, pd_dbm) and not self.hears(
                    b.node_id, a.node_id, pd_dbm
                ):
                    out.append((a.node_id, b.node_id))
        return out

    def asymmetric_pairs(self, pd_dbm: float) -> list[tuple[int, int]]:
        """A는 B를 듣는데 B는 A를 못 듣는 쌍. 현재 대칭 그래프로는 표현 불가능했던 관계."""
        out = []
        for a in self.nodes:
            for b in self.nodes:
                if a.node_id >= b.node_id:
                    continue
                ab = self.hears(a.node_id, b.node_id, pd_dbm)
                ba = self.hears(b.node_id, a.node_id, pd_dbm)
                if ab != ba:
                    out.append((a.node_id, b.node_id))
        return out

    def sensing_summary(self, pd_dbm: float, ed_dbm: float) -> dict:
        """실현된 토폴로지의 특성. 매 실행 결과에 실어 배치를 관측량으로 만든다."""
        buckets = {"ed": 0, "pd_only": 0, "unheard": 0}
        powers = []
        for a in self.nodes:
            for b in self.nodes:
                if a.node_id == b.node_id:
                    continue
                p = self.rx_power_dbm(a.node_id, b.node_id)
                powers.append(p)
                if p >= ed_dbm:
                    buckets["ed"] += 1
                elif p >= pd_dbm:
                    buckets["pd_only"] += 1
                else:
                    buckets["unheard"] += 1
        total = len(powers) or 1
        powers.sort()
        return {
            "nodes": len(self.nodes),
            "bss_count": len({n.bss_id for n in self.nodes}),
            "links": total,
            "ed_fraction": buckets["ed"] / total,
            "pd_only_fraction": buckets["pd_only"] / total,
            "unheard_fraction": buckets["unheard"] / total,
            "rx_power_median_dbm": powers[total // 2],
            "rx_power_min_dbm": powers[0],
            "rx_power_max_dbm": powers[-1],
            "hidden_pairs": len(self.hidden_pairs(pd_dbm)),
            "asymmetric_pairs": len(self.asymmetric_pairs(pd_dbm)),
        }

    def link_budget(
        self,
        mcs: int,
        noise_dbm: float,
        margin_db: float = 0.0,
    ) -> dict:
        """설정된 고정 MCS가 모든 STA<->AP 링크에서 성립하는가.

        **rate adaptation을 구현하지 않기 때문에 필요한 계측이다.** 실제 장비라면
        MCS를 낮췄을 거리에서 시뮬레이터는 계속 그 MCS로 전송하고 실패한다.

        `all_links_support_mcs=False`가 뜻하는 것 (오해하기 쉬우니 명확히):

        - **"BSS 통신 불가"가 아니다.** 가까운 STA는 정상 동작한다. 문제가 되는 것은
          `links_below_configured_mcs`가 세는 **그 STA들뿐**이다
        - **`simple`에서는 결과에 영향이 없다.** SINR 판정을 하지 않으므로 CCA-PD만
          넘으면 데이터가 통과한다. 순수 정보다
        - **`precise`에서는 그 STA들이 데이터를 한 프레임도 못 보낸다.** 제어
          프레임(BPSK 1/2, 4 dB)은 여전히 통과하므로 RTS/CTS로 TXOP은 잡고, 데이터가
          SINR에서 깨지고, retry limit까지 재시도한 뒤 폐기된다. 즉 **매체를
          점유하면서 아무것도 전달하지 못한다** — 셀 전체의 처리량이 함께 떨어진다

        측정 (셀 반경 25 m, STA 8대, MCS7, 1 s):

            simple  : 총 전송 3996, VO 성공 489   (미달 STA도 정상 동작)
            precise : 총 전송 5153, VO 성공 309   (미달 STA 3대는 성공 0, 드롭 60+)

        즉 이 플래그는 **`precise` 결과를 해석하기 전에 반드시 확인해야 하는 값**이다.
        False인데 그대로 해석하면, rate adaptation 부재라는 모델 한계를 물리 현상으로
        착각하게 된다. 셀 반경을 줄이거나 MCS를 낮춰 다시 돌릴 것.
        """
        from .sinr import max_mcs_for_snr, required_snr_for_mcs

        need = required_snr_for_mcs(mcs) + margin_db
        snrs: list[float] = []
        supported: list[int] = []
        for sta in self.nodes:
            if sta.is_ap:
                continue
            ap = self._ap_of(sta.bss_id)
            if ap is None:
                continue
            # 양방향 중 나쁜 쪽 (STA->AP가 전력이 낮아 보통 이쪽이다)
            snr = min(
                self.rx_power_dbm(sta.node_id, ap.node_id),
                self.rx_power_dbm(ap.node_id, sta.node_id),
            ) - noise_dbm
            snrs.append(snr)
            best = max_mcs_for_snr(snr, margin_db)
            supported.append(-1 if best is None else best)
        if not snrs:
            return {"links": 0}
        worst = min(supported)
        return {
            "links": len(snrs),
            "mcs_configured": mcs,
            "required_snr_db": round(need, 1),
            "worst_link_snr_db": round(min(snrs), 1),
            "median_link_snr_db": round(sorted(snrs)[len(snrs) // 2], 1),
            "weakest_supported_mcs": None if worst < 0 else worst,
            "links_below_configured_mcs": sum(1 for m in supported if m < mcs),
            # 이름 그대로 "모든 링크가 설정된 MCS를 감당하는가"다.
            # RF 용어 'link budget closes'를 그대로 쓰면 무엇이 닫히는지가
            # 이름에 안 드러나서 풀어 썼다.
            "all_links_support_mcs": all(m >= mcs for m in supported),
        }

    def _ap_of(self, bss_id: int) -> Node | None:
        for n in self.nodes:
            if n.is_ap and n.bss_id == bss_id:
                return n
        return None
