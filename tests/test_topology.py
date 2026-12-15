"""물리 배치 · 경로손실 검증 (설계안 docs/DESIGN-phy-topology.md 4절).

물리 모델이 틀리면 추상 모델보다 나쁘다. 아래는 그 4절의 검증 계획을 옮긴 것이다.
경로손실 식과 RF 파라미터의 출처는 IEEE 802.11-14/0980r14 원문이다.
"""

from __future__ import annotations

import math
import random

import pytest

from pedca_sim.placement import BssSpec, GridSites, build_nodes
from pedca_sim.topology import (
    TGAX_AP_ANTENNA_GAIN_DBI,
    TGAX_AP_TX_POWER_DBM,
    TGAX_STA_ANTENNA_GAIN_DBI,
    TGAX_STA_TX_POWER_DBM,
    FreeSpacePathLoss,
    LinkGeometry,
    LogDistance,
    MatrixPathLoss,
    Node,
    Position,
    TGaxEnterprise,
    TGaxIndoorSmallBss,
    TGaxResidential,
    Topology,
    cca_ed_threshold_dbm,
    cca_pd_threshold_dbm,
    noise_floor_dbm,
)

PD80 = cca_pd_threshold_dbm(80)
ED = cca_ed_threshold_dbm()


# ======================================================================
# 임계값 — 표준 원문과 대조
# ======================================================================
@pytest.mark.parametrize(
    "bandwidth, expected",
    [(20, -82.0), (40, -79.0), (80, -76.0), (160, -73.0)],  # Table 36-69, BPSK 1/2
)
def test_cca_pd_matches_table_36_69(bandwidth, expected):
    """PD는 대역폭에 따라 완화된다. 표 값이 정확히 10*log10(BW/20)이다."""
    assert cca_pd_threshold_dbm(bandwidth) == pytest.approx(expected, abs=0.05)


def test_cca_ed_does_not_scale_with_bandwidth():
    """ED는 20 MHz 서브채널당 -62 dBm 고정 (§27.3.22.6.5, §36.3.23.6.4)."""
    assert cca_ed_threshold_dbm() == -62.0


def test_ed_is_exactly_20_db_above_20mhz_pd():
    """§19.3.19.6.4가 명시한 관계: -82 + 20 = -62."""
    assert cca_ed_threshold_dbm() == pytest.approx(cca_pd_threshold_dbm(20) + 20.0)


def test_noise_floor_at_80mhz():
    assert noise_floor_dbm(80, 7.0) == pytest.approx(-88.0, abs=0.05)


# ======================================================================
# 경로손실 — 해석적으로 정확해야 하는 것들
# ======================================================================
def test_fspl_is_analytically_exact():
    """FSPL = 20log10(d) + 20log10(f) - 147.55. 1 m / 5 GHz에서 46.43 dB."""
    model = FreeSpacePathLoss()
    assert model.loss_db(LinkGeometry(1.0, freq_ghz=5.0)) == pytest.approx(46.43, abs=0.02)
    # 거리 2배 -> 정확히 +6.02 dB
    a = model.loss_db(LinkGeometry(10.0, freq_ghz=5.0))
    b = model.loss_db(LinkGeometry(20.0, freq_ghz=5.0))
    assert b - a == pytest.approx(6.0206, abs=1e-3)


def test_tgax_enterprise_matches_document_formula():
    """PL(10) = 40.05 + 20log10(5/2.4) + 20log10(10) = 66.43 dB (벽 0개)."""
    model = TGaxEnterprise()
    assert model.loss_db(LinkGeometry(10.0, freq_ghz=5.0)) == pytest.approx(66.43, abs=0.02)


def test_tgax_enterprise_wall_loss_is_7db_each():
    model = TGaxEnterprise()
    base = model.loss_db(LinkGeometry(10.0, freq_ghz=5.0))
    for walls in (1, 2, 3):
        got = model.loss_db(LinkGeometry(10.0, num_walls=walls, freq_ghz=5.0))
        assert got - base == pytest.approx(7.0 * walls)


def test_tgax_residential_breakpoint_and_wall_loss():
    """Residential은 d_BP = 5 m, 벽 5 dB."""
    model = TGaxResidential()
    assert model.loss_db(LinkGeometry(5.0, freq_ghz=5.0)) == pytest.approx(60.40, abs=0.02)
    with_wall = model.loss_db(LinkGeometry(5.0, num_walls=1, freq_ghz=5.0))
    assert with_wall - 60.40 == pytest.approx(5.0, abs=0.02)


def test_tgax_residential_floor_term():
    """18.3 * F^((F+2)/(F+1) - 0.46). F=1이면 지수가 1.04라 거의 18.3 그대로다."""
    model = TGaxResidential()
    base = model.loss_db(LinkGeometry(5.0, freq_ghz=5.0))
    one = model.loss_db(LinkGeometry(5.0, num_floors=1, freq_ghz=5.0)) - base
    two = model.loss_db(LinkGeometry(5.0, num_floors=2, freq_ghz=5.0)) - base
    assert one == pytest.approx(18.3, abs=0.05)
    assert two == pytest.approx(18.3 * 2 ** (4 / 3 - 0.46), abs=0.05)
    # 층수에 대해 체감한다 — 2개 층이 1개 층의 2배보다 작다.
    assert two < 2 * one


def test_tgax_indoor_small_bss_has_no_obstacle_term():
    model = TGaxIndoorSmallBss()
    link = LinkGeometry(30.0, num_walls=5, num_floors=3, freq_ghz=5.0)
    plain = LinkGeometry(30.0, freq_ghz=5.0)
    assert model.loss_db(link) == model.loss_db(plain)


def test_breakpoint_slope_change():
    """d_BP 이전 20 dB/decade, 이후 35 dB/decade."""
    model = TGaxEnterprise()
    near = model.loss_db(LinkGeometry(10.0, freq_ghz=5.0))
    far = model.loss_db(LinkGeometry(100.0, freq_ghz=5.0))
    assert far - near == pytest.approx(35.0, abs=0.02)


def test_minimum_distance_is_one_meter():
    """원문: d = max(3D distance [m], 1)."""
    model = TGaxEnterprise()
    assert model.loss_db(LinkGeometry(0.1, freq_ghz=5.0)) == model.loss_db(
        LinkGeometry(1.0, freq_ghz=5.0)
    )


def test_log_distance_exponent_is_the_knob():
    a = LogDistance(exponent=2.0).loss_db(LinkGeometry(100.0))
    b = LogDistance(exponent=4.0).loss_db(LinkGeometry(100.0))
    assert b - a == pytest.approx(2 * 10 * 2 * math.log10(100.0) / 2, abs=1e-6)


# ======================================================================
# 수신전력 행렬
# ======================================================================
def three_node_line(separation_m: float) -> Topology:
    """교과서 배치: A --- AP --- B. A와 B는 AP 반대편에 있다."""
    nodes = [
        Node.ap(0, Position(0.0, 0.0, 3.0), bss_id=0),
        Node(1, Position(-separation_m / 2, 0.0, 1.0), bss_id=0),
        Node(2, Position(separation_m / 2, 0.0, 1.0), bss_id=0),
    ]
    return Topology(nodes, TGaxEnterprise())


def test_rx_power_is_symmetric_for_identical_radios():
    """전력·이득이 같으면 수신전력 행렬은 대칭이어야 한다."""
    topo = three_node_line(20.0)
    assert topo.rx_power_dbm(1, 2) == pytest.approx(topo.rx_power_dbm(2, 1))


def test_ap_to_sta_is_stronger_than_sta_to_ap():
    """방향에 따라 전력이 다르다 — 비대칭 센싱의 근원.

    안테나 이득은 양방향 링크에서 상쇄된다 (송신측 이득과 수신측 이득이 자리를
    맞바꿀 뿐이다). 따라서 차이는 **송신 전력 차이 그대로** 5 dB다.
    """
    topo = three_node_line(20.0)
    delta = topo.rx_power_dbm(0, 1) - topo.rx_power_dbm(1, 0)
    assert delta == pytest.approx(TGAX_AP_TX_POWER_DBM - TGAX_STA_TX_POWER_DBM)
    assert delta == pytest.approx(5.0)


def test_hidden_nodes_are_derived_from_geometry():
    """멀리 떼면 히든 노드가 **계산 결과로** 나온다. 지정하지 않는다."""
    close = three_node_line(10.0)
    far = three_node_line(60.0)
    assert close.hidden_pairs(PD80) == []
    assert far.hidden_pairs(PD80) == [(1, 2)]
    # 그래도 AP는 양쪽을 듣는다 — 그게 '히든'과 '권외'를 가르는 조건이다.
    for sta in (1, 2):
        assert far.hears(0, sta, PD80)


def test_out_of_range_is_not_hidden():
    """더 멀리 떼면 AP 커버리지를 벗어나 히든 노드가 **아니게** 된다.

    STA끼리는 여전히 서로 못 듣지만, AP도 못 들으므로 '숨어서 간섭하는' 관계가
    성립하지 않는다. 90 m 배치에서 STA->AP 수신전력이 -76.3 dBm으로 PD(-76.0)를
    간발로 밑돈다.
    """
    far = three_node_line(90.0)
    assert not far.hears(1, 2, PD80)      # STA끼리는 못 듣는다
    assert not far.hears(0, 1, PD80)      # 그런데 AP도 못 듣는다
    assert far.hidden_pairs(PD80) == []


def test_sensing_is_monotone_in_distance():
    """거리를 늘리면 가청 -> 불가청으로 **한 번만** 뒤집힌다.

    hidden_pairs로 재면 안 된다 — 그건 거리에 대해 단조가 아니다
    (가청 -> 히든 -> 권외로 두 번 뒤집힌다). 단조인 것은 센싱 자체다.
    """
    flips = 0
    previous = None
    for sep in range(10, 300, 5):
        heard = three_node_line(float(sep)).hears(1, 2, PD80)
        if previous is not None and heard != previous:
            flips += 1
        previous = heard
    assert flips == 1


def test_asymmetric_sensing_is_representable():
    """한쪽만 들리는 관계. 현재의 대칭 hidden_nodes 집합으로는 표현 불가능했다."""
    # AP(20 dBm)와 STA(15 dBm, -2 dBi)를 5 dB 차이가 임계값을 가르는 거리에 둔다.
    nodes = [
        Node.ap(0, Position(0.0, 0.0, 3.0), bss_id=0),
        Node(1, Position(56.0, 0.0, 1.0), bss_id=0),
    ]
    topo = Topology(nodes, TGaxEnterprise())
    assert topo.hears(1, 0, PD80)        # STA는 AP를 듣는다
    assert not topo.hears(0, 1, PD80)    # AP는 STA를 못 듣는다
    assert topo.asymmetric_pairs(PD80) == [(0, 1)]


def test_matrix_path_loss_reproduces_ideal_model():
    """모든 손실을 0으로 두면 전원 상호 가청 = 현재 ideal 모델."""
    nodes = [Node(i, Position(float(i) * 1000, 0.0, 1.0)) for i in range(4)]
    topo = Topology(nodes, MatrixPathLoss([[0.0] * 4 for _ in range(4)]))
    for i in range(4):
        for j in range(4):
            if i != j:
                assert topo.hears(j, i, PD80)
    assert topo.hidden_pairs(PD80) == []


def test_path_loss_db_round_trips():
    topo = three_node_line(30.0)
    direct = TGaxEnterprise().loss_db(topo.link(1, 2))
    assert topo.path_loss_db(1, 2) == pytest.approx(direct)


# ======================================================================
# 실현된 토폴로지 지표
# ======================================================================
def test_sensing_summary_reports_the_realised_topology():
    nodes = build_nodes(
        [BssSpec(4) for _ in range(4)], GridSites(columns=2, spacing_m=30.0), seed=1
    )
    s = Topology(nodes, TGaxEnterprise()).sensing_summary(PD80, ED)
    assert s["nodes"] == 20 and s["bss_count"] == 4
    assert s["links"] == 20 * 19
    total = s["ed_fraction"] + s["pd_only_fraction"] + s["unheard_fraction"]
    assert total == pytest.approx(1.0)
    assert s["rx_power_min_dbm"] <= s["rx_power_median_dbm"] <= s["rx_power_max_dbm"]


def test_duplicate_node_ids_are_rejected():
    nodes = [Node(1, Position(0, 0)), Node(1, Position(5, 0))]
    with pytest.raises(ValueError, match="중복"):
        Topology(nodes, TGaxEnterprise())


# ======================================================================
# Shadowing (11-14/0980r14: log-normal, sigma 5 dB, iid across all links)
# ======================================================================
def shadow_topology(sigma: float, seed: int = 1) -> Topology:
    import random as _random

    from pedca_sim.placement import SingleSite

    nodes = build_nodes([BssSpec(8)], SingleSite(), seed=3)
    return Topology(nodes, TGaxEnterprise(), shadowing_sigma_db=sigma,
                    shadowing_rng=_random.Random(seed))


def test_shadowing_is_off_by_default():
    """켜면 '같은 배치 -> 같은 센싱 행렬'이 깨진다. 통제 변수를 지키려고 기본은 0이다."""
    from pedca_sim.config import TopologyConfig

    assert TopologyConfig().shadowing_sigma_db == 0.0
    plain, zero = shadow_topology(0.0), shadow_topology(0.0, seed=99)
    assert plain.rx_power_dbm(1, 2) == zero.rx_power_dbm(1, 2)


def test_shadowing_shifts_receive_power():
    plain, shadowed = shadow_topology(0.0), shadow_topology(5.0)
    diffs = [
        shadowed.rx_power_dbm(a.node_id, b.node_id)
        - plain.rx_power_dbm(a.node_id, b.node_id)
        for a in plain.nodes for b in plain.nodes if a.node_id != b.node_id
    ]
    assert any(abs(d) > 1e-9 for d in diffs)
    assert max(abs(d) for d in diffs) < 5.0 * 6      # 6 sigma 안


def test_shadowing_is_reciprocal():
    """전파는 상호적이다 — A->B와 B->A의 차폐가 독립일 수 없다.

    원문의 "iid across all links"에서 link를 **노드 쌍**으로 읽은 것이고,
    이 해석은 논문에 명시해야 한다.
    """
    plain, shadowed = shadow_topology(0.0), shadow_topology(5.0)
    for a in (1, 2, 3):
        for b in (4, 5, 6):
            fwd = shadowed.rx_power_dbm(a, b) - plain.rx_power_dbm(a, b)
            rev = shadowed.rx_power_dbm(b, a) - plain.rx_power_dbm(b, a)
            assert fwd == pytest.approx(rev, abs=1e-9)


def test_shadowing_is_reproducible_and_seed_dependent():
    assert shadow_topology(5.0, seed=1).rx_power_dbm(1, 2) == (
        shadow_topology(5.0, seed=1).rx_power_dbm(1, 2)
    )
    assert shadow_topology(5.0, seed=1).rx_power_dbm(1, 2) != (
        shadow_topology(5.0, seed=2).rx_power_dbm(1, 2)
    )


def test_shadowing_rejects_matrix_path_loss():
    """MatrixPathLoss는 손실을 직접 지정하는 모델이다. 잡음을 얹으면 의도와 모순된다."""
    from pedca_sim.placement import SingleSite

    nodes = build_nodes([BssSpec(3)], SingleSite(), seed=1)
    n = len(nodes)
    with pytest.raises(ValueError, match="MatrixPathLoss"):
        Topology(nodes, MatrixPathLoss([[0.0] * n for _ in range(n)]),
                 shadowing_sigma_db=5.0)


def test_shadowing_stream_is_separate_from_placement():
    """섀도잉을 켜고 끄는 것이 STA 좌표를 움직이면 두 효과를 분리할 수 없다."""
    from pedca_sim import SimConfig, Simulator
    from pedca_sim.config import PhyModel, TopologyConfig

    def positions(sigma):
        cfg = SimConfig(sim_time=1, num_sta=6, num_vo=2, num_pedca=1, seed=1,
                        phy_model=PhyModel.SIMPLE,
                        topology=TopologyConfig(shadowing_sigma_db=sigma))
        return [n.position for n in Simulator(cfg).topology.nodes]

    assert positions(0.0) == positions(5.0)
