"""배치 생성 검증 (pedca_sim/placement.py).

배치는 두 층위다 — BSS 안의 STA 분포(`BssPlacement`)와 BSS들의 위치(`SiteLayout`).
BSS별 독립 설정을 전제로 하므로, **한 BSS를 바꿔도 다른 BSS가 흔들리지 않는 것**이
가장 중요한 성질이다. 노드 id 블록 할당과 BSS별 난수 스트림이 그것을 보장한다.
"""

from __future__ import annotations

import math
import random

import pytest

from pedca_sim.placement import (
    DEFAULT_ID_STRIDE,
    BssSpec,
    Clustered,
    ExplicitSites,
    FixedStations,
    GridSites,
    LineSites,
    SingleSite,
    Site,
    TGaxEnterpriseFloor,
    TGaxEnterpriseOffice,
    UniformDisk,
    UniformSquare,
    build_nodes,
)
from pedca_sim.rng import RngStreams
from pedca_sim.topology import (
    Position,
    TGaxEnterprise,
    Topology,
    cca_ed_threshold_dbm,
    cca_pd_threshold_dbm,
)

PD80 = cca_pd_threshold_dbm(80)
ED = cca_ed_threshold_dbm()


def ids_of(nodes, bss_id):
    return [n.node_id for n in nodes if n.bss_id == bss_id]


def positions_of(nodes, bss_id):
    return [n.position for n in nodes if n.bss_id == bss_id]


# ======================================================================
# BSS 독립성 — 이 파일의 핵심
# ======================================================================
def test_node_ids_are_blocked_per_bss():
    """id = bss_id * stride + local. local 0이 AP다."""
    nodes = build_nodes([BssSpec(3), BssSpec(2)], GridSites(columns=2), seed=1)
    assert ids_of(nodes, 0) == [0, 1, 2, 3]
    assert ids_of(nodes, 1) == [100, 101, 102]
    aps = [n.node_id for n in nodes if n.is_ap]
    assert aps == [0, 100]


def test_single_bss_numbering_matches_the_current_model():
    """BSS 0은 AP=0, STA=1..N — 지금 단일 BSS 번호와 같아야 한다."""
    nodes = build_nodes([BssSpec(10)], SingleSite(), seed=1)
    assert [n.node_id for n in nodes] == list(range(11))
    assert nodes[0].is_ap


def test_changing_one_bss_does_not_move_another():
    """BSS 1의 STA 수를 바꿔도 BSS 0의 좌표와 id가 그대로여야 한다.

    BUG-12와 같은 결합이다 — 순차 id 할당이나 공유 난수 스트림을 쓰면
    한 BSS를 건드릴 때 다른 BSS의 실현이 통째로 밀린다.
    """
    a = build_nodes([BssSpec(5), BssSpec(3)], GridSites(columns=2), seed=1)
    b = build_nodes([BssSpec(5), BssSpec(30)], GridSites(columns=2), seed=1)
    assert ids_of(a, 0) == ids_of(b, 0)
    assert positions_of(a, 0) == positions_of(b, 0)


def test_changing_one_bss_placement_does_not_move_another():
    a = build_nodes([BssSpec(5, UniformDisk(3.0)), BssSpec(5)], GridSites(columns=2), seed=1)
    b = build_nodes(
        [BssSpec(5, UniformDisk(3.0)), BssSpec(5, Clustered(clusters=2))],
        GridSites(columns=2), seed=1,
    )
    assert positions_of(a, 0) == positions_of(b, 0)


def test_each_bss_can_be_configured_independently():
    specs = [
        BssSpec(10, UniformDisk(3.0)),
        BssSpec(4, UniformDisk(9.0)),
        BssSpec(6, Clustered(clusters=3)),
        BssSpec(4, UniformSquare(12.0)),
    ]
    nodes = build_nodes(specs, GridSites(columns=2, spacing_m=40.0), seed=1)
    assert [len(positions_of(nodes, b)) - 1 for b in range(4)] == [10, 4, 6, 4]

    def spread(bss_id):
        ap = next(n for n in nodes if n.bss_id == bss_id and n.is_ap)
        return max(
            n.position.distance_to(ap.position)
            for n in nodes if n.bss_id == bss_id and not n.is_ap
        )

    assert spread(0) < spread(1)          # 반경 3 m < 반경 9 m


def test_placement_is_reproducible_from_the_seed():
    a = build_nodes([BssSpec(8), BssSpec(8)], GridSites(columns=2), seed=7)
    b = build_nodes([BssSpec(8), BssSpec(8)], GridSites(columns=2), seed=7)
    assert [n.position for n in a] == [n.position for n in b]


def test_shared_streams_object_is_accepted():
    streams = RngStreams(5)
    a = build_nodes([BssSpec(6)], SingleSite(), streams=streams)
    b = build_nodes([BssSpec(6)], SingleSite(), seed=5)
    assert [n.position for n in a] == [n.position for n in b]


def test_id_stride_overflow_is_rejected():
    with pytest.raises(ValueError, match="id_stride"):
        build_nodes([BssSpec(DEFAULT_ID_STRIDE)], SingleSite(), seed=1)


# ======================================================================
# BSS 내부 배치
# ======================================================================
def test_uniform_disk_respects_both_radii():
    layout = UniformDisk(cell_radius_m=7.0, min_ap_distance_m=1.5).layout(
        200, random.Random(1)
    )
    for p in layout.stations:
        r = math.hypot(p.x, p.y)
        assert 1.5 - 1e-9 <= r <= 7.0 + 1e-9


def test_min_ap_distance_prevents_absurdly_strong_links():
    """균일 원판은 AP 0.1 m에 STA를 놓을 수 있다. TGax 옥외도 최소 거리를 둔다."""
    loose = UniformDisk(5.0, min_ap_distance_m=0.0).layout(500, random.Random(2))
    assert min(math.hypot(p.x, p.y) for p in loose.stations) < 1.0
    tight = UniformDisk(5.0, min_ap_distance_m=1.0).layout(500, random.Random(2))
    assert min(math.hypot(p.x, p.y) for p in tight.stations) >= 1.0


def test_uniform_square_stays_in_the_room():
    layout = UniformSquare(side_m=10.0).layout(200, random.Random(1))
    for p in layout.stations:
        assert abs(p.x) <= 5.0 and abs(p.y) <= 5.0


def test_clustered_is_tighter_than_uniform():
    """군집 배치는 STA끼리 더 가깝다 — 히든 노드 구조가 달라지는 이유."""
    def mean_pair_distance(layout):
        pts = layout.stations
        pairs = [
            a.distance_to(b)
            for i, a in enumerate(pts) for b in pts[i + 1:]
        ]
        return sum(pairs) / len(pairs)

    rng = random.Random(1)
    uniform = mean_pair_distance(UniformDisk(8.0).layout(24, rng))
    clustered = mean_pair_distance(
        Clustered(clusters=4, cluster_radius_m=1.0, area_radius_m=8.0).layout(24, rng)
    )
    assert clustered < uniform


def test_fixed_stations_are_used_verbatim():
    fixed = FixedStations(
        ap=Position(0.0, 0.0, 3.0),
        stations=(Position(-30.0, 0.0, 1.0), Position(30.0, 0.0, 1.0)),
    )
    nodes = build_nodes([BssSpec(99, fixed)], SingleSite(), seed=1)
    assert len(nodes) == 3
    assert nodes[1].position == Position(-30.0, 0.0, 1.0)


# ======================================================================
# 사이트 배치
# ======================================================================
def test_grid_sites_lay_out_row_major():
    sites = GridSites(columns=2, spacing_m=25.0).sites(4)
    assert [(s.origin.x, s.origin.y) for s in sites] == [
        (0.0, 0.0), (25.0, 0.0), (0.0, 25.0), (25.0, 25.0)
    ]


def test_grid_spacing_drives_obss_coupling():
    """AP 간격이 주 스윕 축 — 넓힐수록 안 들리는 링크가 늘어야 한다."""
    def unheard(spacing):
        nodes = build_nodes(
            [BssSpec(4), BssSpec(4)], GridSites(columns=2, spacing_m=spacing), seed=1
        )
        return Topology(nodes, TGaxEnterprise()).sensing_summary(
            PD80, ED)["unheard_fraction"]

    assert unheard(10.0) <= unheard(60.0) <= unheard(200.0)
    assert unheard(10.0) == 0.0
    assert unheard(200.0) > 0.0


def test_walls_are_off_by_default_and_opt_in():
    """기본은 개방 공간이다 — 스윕 축을 간격 하나로 유지하기 위해서."""
    plain = GridSites(columns=2, spacing_m=30.0).sites(4)
    assert {s.cell for s in plain} == {(0, 0, 0)}
    walled = GridSites(columns=2, spacing_m=30.0, walls_between_bss=True).sites(4)
    assert {s.cell for s in walled} == {(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)}


def test_walls_between_bss_reduce_range():
    def unheard(walls):
        nodes = build_nodes(
            [BssSpec(4), BssSpec(4)],
            GridSites(columns=2, spacing_m=40.0, walls_between_bss=walls), seed=1,
        )
        return Topology(nodes, TGaxEnterprise()).sensing_summary(
            PD80, ED)["unheard_fraction"]

    assert unheard(True) > unheard(False)


def test_line_sites():
    sites = LineSites(spacing_m=15.0).sites(3)
    assert [s.origin.x for s in sites] == [0.0, 15.0, 30.0]


def test_explicit_sites_must_match_bss_count():
    layout = ExplicitSites((Site(Position(0, 0, 0)), Site(Position(50, 0, 0))))
    assert len(layout.sites(2)) == 2
    with pytest.raises(ValueError):
        layout.sites(3)


def test_single_site_rejects_multiple_bss():
    with pytest.raises(ValueError):
        SingleSite().sites(2)


# ======================================================================
# TGax enterprise — 원문 기하
# ======================================================================
def test_tgax_office_places_four_aps_per_document():
    """원문: 사무실 20x20 m, AP 4대를 (5,5) (15,5) (5,15) (15,15)에."""
    sites = TGaxEnterpriseOffice().sites(4)
    assert {(s.origin.x, s.origin.y) for s in sites} == {
        (5.0, 5.0), (15.0, 5.0), (5.0, 15.0), (15.0, 15.0)
    }
    # 한 사무실 안이므로 셀이 같다 -> 벽 없음
    assert {s.cell for s in sites} == {(0, 0, 0)}


def test_cubicles_are_not_walls():
    """원문 W는 "number of **office** walls traversed"다. 큐비클은 STA 군집일 뿐이다."""
    nodes = build_nodes(
        [BssSpec(4, Clustered(clusters=4)) for _ in range(4)],
        TGaxEnterpriseOffice(), seed=1,
    )
    topo = Topology(nodes, TGaxEnterprise())
    for a in nodes:
        for b in nodes:
            if a.node_id != b.node_id:
                assert topo.link(a.node_id, b.node_id).num_walls == 0


def test_walls_appear_between_offices():
    nodes = build_nodes(
        [BssSpec(2) for _ in range(8)], TGaxEnterpriseFloor(offices=2, columns=2), seed=1
    )
    topo = Topology(nodes, TGaxEnterprise())
    same_office = topo.link(0, 100)       # BSS 0, 1 -> 같은 사무실
    other_office = topo.link(0, 400)      # BSS 4 -> 옆 사무실
    assert same_office.num_walls == 0
    assert other_office.num_walls == 1


def test_office_requires_exactly_four_bss():
    with pytest.raises(ValueError, match="4"):
        TGaxEnterpriseOffice().sites(3)
