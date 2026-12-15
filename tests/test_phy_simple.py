"""phy_model='simple' 검증 — 좌표에서 센싱을 유도한다.

회귀 기준선은 하나다: **MatrixPathLoss(0) = 전원 상호 가청 = ideal**.
`ideal`이 `simple`의 특수 경우로 흡수되지 않으면 어딘가 틀린 것이다
(docs/DESIGN-phy-topology.md 4절).
"""

from __future__ import annotations

import hashlib
import json

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    TopologyConfig,
    TrafficConfig,
)
from pedca_sim.placement import GridSites, UniformDisk
from pedca_sim.topology import MatrixPathLoss, TGaxEnterprise

SIM = 200_000


def behaviour(res) -> str:
    """동작만 해싱한다 — 설정 요약이나 보고용 필드는 제외."""
    payload = [
        [s.sta_id, s.latencies, s.dropped, s.internal_collisions,
         s.external_failures, s.ds_transmitted]
        for s in res.sta_stats
    ]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def grid(spacing_m: float, num_bss: int = 4, seed: int = 1, **kw) -> SimConfig:
    return SimConfig(
        sim_time=SIM, seed=seed, phy_model=PhyModel.SIMPLE,
        bss=[
            BssConfig(num_sta=4, num_vo=2, num_pedca=1, measured=(i == 0),
                      edca=EdcaConfig(), pedca=PedcaConfig(), traffic=TrafficConfig(),
                      placement=UniformDisk(cell_radius_m=5.0))
            for i in range(num_bss)
        ],
        topology=TopologyConfig(
            site_layout=GridSites(columns=2, spacing_m=spacing_m),
            path_loss=TGaxEnterprise(),
        ),
        **kw,
    )


# ======================================================================
# 회귀 기준선
# ======================================================================
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_zero_path_loss_reproduces_ideal(seed):
    """모든 링크 손실 0 -> 전원 상호 가청 -> ideal과 **완전히** 같아야 한다."""
    n = 11  # AP + 10 STA
    ideal = Simulator(
        SimConfig(sim_time=SIM, num_sta=10, num_vo=4, num_pedca=2, seed=seed)
    ).run()
    simple = Simulator(
        SimConfig(
            sim_time=SIM, num_sta=10, num_vo=4, num_pedca=2, seed=seed,
            phy_model=PhyModel.SIMPLE,
            topology=TopologyConfig(
                path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])
            ),
        )
    ).run()
    assert behaviour(simple) == behaviour(ideal)


def test_manual_hidden_nodes_are_rejected_in_simple():
    """simple에서는 히든 노드가 배치에서 유도되므로 수동 지정이 모순이다."""
    with pytest.raises(ValueError, match="num_hidden"):
        Simulator(
            SimConfig(sim_time=SIM, num_sta=6, num_vo=2, num_pedca=1,
                      num_hidden=2, phy_model=PhyModel.SIMPLE, seed=1)
        )


def test_capture_restart_is_rejected():
    """설계안 2.2(b)가 no-restart를 기본으로 정했다. 켜면 조용히 무시하지 않고 막는다."""
    from pedca_sim.config import PhyConfig

    with pytest.raises(NotImplementedError, match="restart"):
        SimConfig(phy=PhyConfig(capture_restart_db=10.0))


# ======================================================================
# 센싱이 거리에서 나온다
# ======================================================================
def test_topology_node_ids_match_station_ids():
    sim = Simulator(grid(30.0))
    assert {n.node_id for n in sim.topology.nodes} == {s.id for s in sim.stations}


def test_far_bss_are_not_heard():
    close = Simulator(grid(15.0))
    far = Simulator(grid(120.0))

    def unheard(sim):
        return sim.topology.sensing_summary(
            sim.cfg.phy.cca_pd(), sim.cfg.phy.cca_ed_dbm
        )["unheard_fraction"]

    assert unheard(close) == 0.0
    assert unheard(far) > 0.5


def test_rx_power_table_is_populated_from_topology():
    sim = Simulator(grid(30.0))
    sta = sim.stations[1]
    assert sta.rx_power
    ap = sim.stations[0]
    # 같은 BSS의 AP는 확실히 들린다
    assert sta.rx_power[ap.id] >= sta.pd_dbm
    # 표의 값이 토폴로지와 일치한다
    assert sta.rx_power[ap.id] == sim.topology.rx_power_dbm(ap.id, sta.id)


def test_separation_reduces_shared_contention():
    """멀리 떼면 BSS끼리 경쟁하지 않으므로 DS-CTS 발동이 줄어든다."""
    def ds_count(spacing):
        res = Simulator(grid(spacing)).run()
        return sum(s.ds_transmitted for s in res.sta_stats)

    assert ds_count(120.0) < ds_count(20.0)


# ======================================================================
# CCA-PD / CCA-ED 판정
# ======================================================================
def test_frames_below_pd_are_not_received():
    """PD 아래 프레임은 매체를 busy로 만들 수는 있어도 수신되지는 않는다."""
    sim = Simulator(grid(30.0))
    sta = sim.stations[1]
    sta.rx_power = dict.fromkeys(sta.rx_power, sta.pd_dbm - 10.0)
    sim.run_until(80_000)
    assert sta.rx_decoded == 0


def test_weak_signals_sum_to_trigger_energy_detect():
    """개별로는 PD 미달이어도 합이 CCA-ED를 넘으면 매체는 busy다.

    ED(-62)는 PD(-76)보다 **덜** 민감하므로, 단일 신호로는 PD가 먼저 걸린다.
    ED만으로 busy가 되려면 PD 미달 신호가 여럿 겹쳐야 한다 — 이 경로는 실제
    시나리오에서는 거의 발동하지 않지만, 구현이 맞는지는 확인해 둔다.
    """
    from pedca_sim.channel import Channel
    from pedca_sim.frames import Frame, FrameKind

    sim = Simulator(grid(30.0))
    sta, channel = sim.stations[1], Channel()
    # PD보다 1 dB 낮은 신호 40개 -> 합은 약 +16 dB -> ED(-62)를 넘는다
    weak = sta.pd_dbm - 1.0
    senders = list(range(500, 540))
    sta.rx_power = {tx: weak for tx in senders}
    for tx in senders:
        channel.transmit(Frame(kind=FrameKind.DATA, tx=tx, rx=999,
                               start_time=0, end_time=1000))
    assert sta._phy_busy(100, channel) is True

    # 같은 신호가 하나뿐이면 PD도 ED도 못 넘는다
    sta.rx_power = {senders[0]: weak}
    single = Channel()
    single.transmit(Frame(kind=FrameKind.DATA, tx=senders[0], rx=999,
                          start_time=0, end_time=1000))
    assert sta._phy_busy(100, single) is False


def test_cca_thresholds_come_from_phy_config():
    cfg = SimConfig(sim_time=SIM, num_sta=4, num_vo=2, num_pedca=1, seed=1,
                    phy=PhyConfig(bandwidth_mhz=20))
    sta = Simulator(cfg).stations[1]
    assert sta.pd_dbm == pytest.approx(-82.0, abs=0.05)


# ======================================================================
# 지표
# ======================================================================
def test_receiver_side_corruption_differs_from_medium_overlap():
    """공간적으로 떨어지면 매체 중첩은 늘지만 수신 손상은 그렇지 않다.

    Channel.collision_events는 전역 시간 중첩이라 공간 재사용을 구분하지 못한다.
    """
    far = Simulator(grid(120.0)).run()
    assert far.summary()["collision_rate"] > 0.9
    assert far.rx_corruption_rate() < 0.5


def test_corruption_rate_is_zero_without_contention():
    cfg = SimConfig(sim_time=SIM, seed=1, phy_model=PhyModel.SIMPLE,
                    bss=[BssConfig(num_sta=1, num_vo=1, num_pedca=0,
                                   edca=EdcaConfig(), pedca=PedcaConfig(),
                                   traffic=TrafficConfig())])
    res = Simulator(cfg).run()
    assert res.rx_corruption_rate() == 0.0
