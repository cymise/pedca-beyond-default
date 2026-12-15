"""배치 생성 — 좌표를 만든다.

경로손실(`topology.py`)과 **직교하는 관심사**다. 같은 배치에 다른 경로손실 모델을
끼울 수 있고 반대도 된다.

## 두 층위로 나눈다

BSS별 독립 설정을 전제로 하면 "격자 배치" 같은 단일 생성기로는 부족하다.
BSS마다 STA 수도, 셀 반경도, 분포 형태도 다를 수 있어야 하기 때문이다.
그래서 관심사를 둘로 쪼갠다.

    BssPlacement   한 BSS 안에서 STA를 어떻게 뿌리는가   (국소 좌표, AP가 원점)
    SiteLayout     BSS들을 어디에 놓는가                  (전역 좌표 + 벽 격자 좌표)

    build_nodes(specs, site_layout) -> list[Node]

`specs`가 BSS별 리스트이므로 **BSS마다 다른 배치를 줄 수 있다.** 예를 들어
"BSS 0은 반경 3 m에 STA 10대, BSS 1~8은 반경 8 m에 STA 4대"가 자연스럽게 표현된다.

## 노드 id는 BSS 단위로 블록 할당한다

    node_id = bss_id * id_stride + local_index      (local 0 = AP)

순차 할당을 쓰면 BSS 0에 STA를 하나 추가했을 때 BSS 1 이후의 id가 전부 밀리고,
`RngStreams.mac(sta_id, ac)`가 STA id로 키를 잡으므로 **다른 BSS의 백오프 난수열이
통째로 바뀐다** (BUG-12에서 고친 문제가 그대로 재발한다). 블록 할당이면 그 결합이 없다.

기본 stride 100에서 BSS 0은 AP=0, STA=1..N이라 **현재 단일 BSS 번호와 동일**하다.
읽기도 편하다 — 2003은 "BSS 20의 3번 STA"가 아니라 stride 100 기준 "BSS 20, STA 3"이다.

## 용어

AP 사이 거리는 `spacing_m`으로 부른다. 셀룰러의 ISD(inter-site distance)를 Wi-Fi
논문에서도 빌려 쓰지만 802.11에는 'site' 개념이 없어 정확히는 비유다. TGax 문서도
격자 간격을 파라미터로 두지 않고 건물 구조로 기하를 고정한다.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Protocol, Sequence

from .rng import RngStreams
from .topology import (
    TGAX_AP_ANTENNA_GAIN_DBI,
    TGAX_AP_TX_POWER_DBM,
    TGAX_STA_ANTENNA_GAIN_DBI,
    TGAX_STA_TX_POWER_DBM,
    Node,
    Position,
)

__all__ = [
    "BssLayout", "BssPlacement",
    "UniformDisk", "UniformSquare", "Clustered", "FixedStations",
    "Site", "SiteLayout",
    "SingleSite", "GridSites", "LineSites", "ExplicitSites",
    "TGaxEnterpriseOffice", "TGaxEnterpriseFloor",
    "BssSpec", "build_nodes", "DEFAULT_ID_STRIDE",
]

DEFAULT_ID_STRIDE = 100


# ======================================================================
# BSS 내부 배치 — 국소 좌표, AP가 (0, 0, height)
# ======================================================================
@dataclass(frozen=True)
class BssLayout:
    ap: Position
    stations: tuple[Position, ...]


class BssPlacement(Protocol):
    def layout(self, num_sta: int, rng: random.Random) -> BssLayout: ...


def _disk(rng: random.Random, radius: float, min_radius: float = 0.0) -> tuple[float, float]:
    """원판 위 균일 분포. 면적 균일이 되려면 sqrt를 취해야 한다.

    `min_radius`가 있으면 그 안쪽을 비운다 — 균일 원판은 AP 0.1 m에 STA를 놓을 수
    있고, 그러면 비현실적으로 강한 링크가 생긴다. TGax 옥외 시나리오도
    "minimum X-Y distance of 10 m from every AP"로 같은 제약을 둔다.
    """
    lo, hi = min_radius ** 2, radius ** 2
    r = math.sqrt(lo + (hi - lo) * rng.random())
    theta = rng.random() * 2 * math.pi
    return r * math.cos(theta), r * math.sin(theta)


@dataclass(frozen=True)
class UniformDisk:
    """AP 중심 원판에 균일 분포. 기본 배치.

    `cell_radius_m`이 주 손잡이다. 설계안 1.0.3절 계산에 따르면 셀 반경이
    carrier sense 과보호/부족의 부호를 가른다 (교차점 3.3 m).
    """

    cell_radius_m: float = 5.0
    min_ap_distance_m: float = 1.0
    ap_height_m: float = 3.0
    sta_height_m: float = 1.0

    def layout(self, num_sta: int, rng: random.Random) -> BssLayout:
        stations = []
        for _ in range(num_sta):
            x, y = _disk(rng, self.cell_radius_m, self.min_ap_distance_m)
            stations.append(Position(x, y, self.sta_height_m))
        return BssLayout(Position(0.0, 0.0, self.ap_height_m), tuple(stations))


@dataclass(frozen=True)
class UniformSquare:
    """정사각형 방에 균일 분포. 방 하나가 곧 BSS인 실내 배치에 맞다."""

    side_m: float = 10.0
    ap_height_m: float = 3.0
    sta_height_m: float = 1.0

    def layout(self, num_sta: int, rng: random.Random) -> BssLayout:
        h = self.side_m / 2
        stations = tuple(
            Position(rng.uniform(-h, h), rng.uniform(-h, h), self.sta_height_m)
            for _ in range(num_sta)
        )
        return BssLayout(Position(0.0, 0.0, self.ap_height_m), stations)


@dataclass(frozen=True)
class Clustered:
    """STA가 군집을 이룬다. TGax enterprise의 큐비클(큐비클당 STA 4대)이 이 형태다.

    균일 분포와 **히든 노드 구조가 다르다** — 같은 군집 STA끼리는 아주 잘 들리고
    먼 군집과는 덜 들린다. 균일 배치로 먼저 보고 두 번째 시나리오로 쓰는 것을 권한다.
    """

    clusters: int = 4
    cluster_radius_m: float = 1.25
    area_radius_m: float = 8.0
    min_ap_distance_m: float = 1.0
    ap_height_m: float = 3.0
    sta_height_m: float = 1.0

    def layout(self, num_sta: int, rng: random.Random) -> BssLayout:
        centres = [
            _disk(rng, self.area_radius_m, self.min_ap_distance_m)
            for _ in range(max(1, self.clusters))
        ]
        stations = []
        for i in range(num_sta):
            cx, cy = centres[i % len(centres)]  # 군집에 라운드로빈 배정
            dx, dy = _disk(rng, self.cluster_radius_m)
            stations.append(Position(cx + dx, cy + dy, self.sta_height_m))
        return BssLayout(Position(0.0, 0.0, self.ap_height_m), tuple(stations))


@dataclass(frozen=True)
class FixedStations:
    """좌표를 직접 준다. 교과서 배치, 논문 재현, 단위 테스트용.

    `num_sta`는 무시하고 주어진 좌표를 그대로 쓴다.
    """

    ap: Position = Position(0.0, 0.0, 3.0)
    stations: tuple[Position, ...] = ()

    def layout(self, num_sta: int, rng: random.Random) -> BssLayout:
        return BssLayout(self.ap, self.stations)


# ======================================================================
# BSS들의 위치 — 전역 좌표 + 벽 격자 좌표
# ======================================================================
@dataclass(frozen=True)
class Site:
    """BSS 하나가 놓일 자리."""

    origin: Position
    #: 벽/층 수를 세는 격자 좌표. 같은 값이면 사이 벽이 없다.
    cell: tuple[int, int, int] = (0, 0, 0)


class SiteLayout(Protocol):
    def sites(self, count: int) -> list[Site]: ...


@dataclass(frozen=True)
class SingleSite:
    """BSS 하나. 현재 단일 BSS 모델의 자리."""

    def sites(self, count: int) -> list[Site]:
        if count != 1:
            raise ValueError(f"SingleSite는 BSS 1개만 배치한다 (요청 {count}개)")
        return [Site(Position(0.0, 0.0, 0.0))]


@dataclass(frozen=True)
class GridSites:
    """BSS를 직사각 격자로. **`spacing_m`이 주 스윕 축이다.**

    간격을 키우면 OBSS 결합이 ED 구간 -> PD-only 구간 -> 미감지(히든)로 단조롭게
    옮겨간다. 20~80 m가 완전 결합에서 완전 분리까지 덮는다 (설계안 1.0.3절).

    육각 격자를 쓰지 않는 이유: 육각은 셀룰러 관습이고, TGax도 **옥외** 시나리오에서만
    19-cell hex를 쓴다. 실내는 건물이 직사각형이라 실내 시나리오도 직사각형이다.

    `walls_between_bss=True`면 BSS마다 다른 셀 좌표를 줘서 경로손실의 벽 관통 항이
    걸린다 (사무실/아파트 경계). 기본은 개방 공간(벽 0)이다 — 스윕 축을 간격 하나로
    유지하려면 벽은 두 번째 시나리오로 두는 편이 낫다.
    """

    columns: int
    spacing_m: float = 20.0
    walls_between_bss: bool = False

    def sites(self, count: int) -> list[Site]:
        out = []
        for i in range(count):
            r, c = divmod(i, max(1, self.columns))
            cell = (c, r, 0) if self.walls_between_bss else (0, 0, 0)
            out.append(Site(Position(c * self.spacing_m, r * self.spacing_m, 0.0), cell))
        return out


@dataclass(frozen=True)
class LineSites:
    """BSS를 일렬로. 간격 스윕을 1차원으로 단순화할 때 쓴다."""

    spacing_m: float = 20.0
    walls_between_bss: bool = False

    def sites(self, count: int) -> list[Site]:
        return [
            Site(
                Position(i * self.spacing_m, 0.0, 0.0),
                (i, 0, 0) if self.walls_between_bss else (0, 0, 0),
            )
            for i in range(count)
        ]


@dataclass(frozen=True)
class ExplicitSites:
    sites_: tuple[Site, ...] = ()

    def sites(self, count: int) -> list[Site]:
        if count != len(self.sites_):
            raise ValueError(
                f"ExplicitSites에 {len(self.sites_)}개가 있는데 BSS는 {count}개다"
            )
        return list(self.sites_)


@dataclass(frozen=True)
class TGaxEnterpriseOffice:
    """11-14/0980r14 Scenario 2의 사무실 하나 — **AP 4대 = BSS 4개**.

    원문 기하: 사무실 20 x 20 m, AP 4대를 천장(z=3)의 (5,5) (15,5) (5,15) (15,15)에.

    **큐비클은 벽이 아니다.** 원문 W는 "number of **office** walls traversed"이고,
    큐비클은 STA를 묶는 단위("STAs clusters")일 뿐이다. 따라서 사무실 하나 안의
    BSS 4개는 셀 좌표를 공유하고 W = 0이다. 큐비클 구조를 보고 싶으면 BSS 배치를
    `Clustered`로 주면 된다.
    """

    office_side_m: float = 20.0
    cell: tuple[int, int, int] = (0, 0, 0)
    origin: tuple[float, float] = (0.0, 0.0)

    def sites(self, count: int) -> list[Site]:
        if count != 4:
            raise ValueError(f"사무실 하나는 BSS 4개다 (요청 {count}개)")
        q = self.office_side_m / 4.0
        ox, oy = self.origin
        return [
            Site(Position(ox + x, oy + y, 0.0), self.cell)
            for x, y in ((q, q), (3 * q, q), (q, 3 * q), (3 * q, 3 * q))
        ]


@dataclass(frozen=True)
class TGaxEnterpriseFloor:
    """사무실 여러 개를 나란히. 사무실 경계마다 벽이 하나씩 걸린다.

    원문은 **사무실 8개, 사무실당 STA 256대**로 본 시뮬레이터 규모보다 훨씬 크다.
    축소해서 쓰되 축소 사실을 결과에 명시할 것.
    """

    offices: int = 2
    columns: int = 2
    office_side_m: float = 20.0

    def sites(self, count: int) -> list[Site]:
        if count != 4 * self.offices:
            raise ValueError(
                f"사무실 {self.offices}개면 BSS {4 * self.offices}개다 (요청 {count}개)"
            )
        out: list[Site] = []
        for o in range(self.offices):
            r, c = divmod(o, max(1, self.columns))
            office = TGaxEnterpriseOffice(
                office_side_m=self.office_side_m,
                cell=(c, r, 0),
                origin=(c * self.office_side_m, r * self.office_side_m),
            )
            out.extend(office.sites(4))
        return out


# ======================================================================
# 조립
# ======================================================================
@dataclass
class BssSpec:
    """BSS 하나의 배치·무선 설정. BSS마다 독립이다."""

    num_sta: int
    placement: BssPlacement = field(default_factory=UniformDisk)
    ap_tx_power_dbm: float = TGAX_AP_TX_POWER_DBM
    sta_tx_power_dbm: float = TGAX_STA_TX_POWER_DBM
    ap_antenna_gain_dbi: float = TGAX_AP_ANTENNA_GAIN_DBI
    sta_antenna_gain_dbi: float = TGAX_STA_ANTENNA_GAIN_DBI


def build_nodes(
    specs: Sequence[BssSpec],
    site_layout: SiteLayout | None = None,
    streams: RngStreams | None = None,
    seed: int | None = None,
    id_stride: int = DEFAULT_ID_STRIDE,
) -> list[Node]:
    """BSS 설정과 사이트 배치를 합쳐 노드 목록을 만든다.

    난수는 **BSS별 스트림**에서 뽑는다 (`RngStreams.placement(bss_id)`). BSS 1의
    STA 수를 바꿨을 때 BSS 0의 좌표가 따라 움직이면 배치를 통제 변수로 쓸 수 없다.
    """
    if not specs:
        return []
    if site_layout is None:
        site_layout = SingleSite() if len(specs) == 1 else GridSites(columns=len(specs))
    if streams is None:
        streams = RngStreams(seed)

    sites = site_layout.sites(len(specs))
    nodes: list[Node] = []
    for bss_id, (spec, site) in enumerate(zip(specs, sites)):
        if spec.num_sta >= id_stride:
            raise ValueError(
                f"BSS {bss_id}의 STA {spec.num_sta}대가 id_stride({id_stride}) 이상이다 "
                "-> id 블록이 겹친다. id_stride를 키울 것"
            )
        layout = spec.placement.layout(spec.num_sta, streams.placement(bss_id))
        base = bss_id * id_stride
        ox, oy, oz = site.origin.x, site.origin.y, site.origin.z

        nodes.append(
            Node(
                node_id=base,
                position=Position(ox + layout.ap.x, oy + layout.ap.y, oz + layout.ap.z),
                bss_id=bss_id,
                is_ap=True,
                tx_power_dbm=spec.ap_tx_power_dbm,
                antenna_gain_dbi=spec.ap_antenna_gain_dbi,
                cell=site.cell,
            )
        )
        for local, p in enumerate(layout.stations, start=1):
            nodes.append(
                Node(
                    node_id=base + local,
                    position=Position(ox + p.x, oy + p.y, oz + p.z),
                    bss_id=bss_id,
                    is_ap=False,
                    tx_power_dbm=spec.sta_tx_power_dbm,
                    antenna_gain_dbi=spec.sta_antenna_gain_dbi,
                    cell=site.cell,
                )
            )
    return nodes
