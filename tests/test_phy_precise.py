"""phy_model='precise' 검증 — SINR 기반 수신 판정.

`simple`은 "복조 가능한 파형이 둘 이상 겹치면 실패"다. `precise`는 그 판정 하나를
**SINR ≥ 요구 SNR**로 바꾼다. 새 구조는 없다.

회귀 기준선(설계안 4절): **무간섭·고 SNR이면 `simple`과 일치해야 한다.**
"""

from __future__ import annotations

import hashlib
import json
import math

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.channel import Channel
from pedca_sim.config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    TopologyConfig,
    TrafficConfig,
    apply_paper_timing,
)
from pedca_sim.frames import Frame, FrameKind, PpduFormat
from pedca_sim.placement import FixedStations, SingleSite, UniformDisk
from pedca_sim.sinr import (
    CONTROL_FRAME_MODULATION,
    NF_ASSUMED_DB,
    IMPLEMENTATION_MARGIN_ASSUMED_DB,
    required_snr_db,
    required_snr_for_mcs,
)
from pedca_sim.topology import MatrixPathLoss, Position, TGaxEnterprise

SIM = 200_000


def behaviour(res) -> str:
    return hashlib.sha256(json.dumps([
        [s.sta_id, s.latencies, s.dropped, s.internal_collisions,
         s.external_failures, s.ds_transmitted] for s in res.sta_stats
    ], sort_keys=True, default=str).encode()).hexdigest()[:16]


# ======================================================================
# 요구 SNR 표 — 원문 유도
# ======================================================================
def test_required_snr_is_derived_from_table_36_69():
    """감도 − 열잡음 − NF(10) − 마진(5). 조문이 명시한 전제를 되돌린 값이다."""
    assert required_snr_db("BPSK", "1/2") == pytest.approx(4.0, abs=0.05)
    assert required_snr_for_mcs(7) == pytest.approx(22.0, abs=0.05)     # 64-QAM 5/6
    assert required_snr_for_mcs(11) == pytest.approx(34.0, abs=0.05)    # 1024-QAM 5/6


def test_ds_cts_needs_18db_less_than_data():
    """DS-CTS는 6 Mb/s BPSK 1/2 고정(§37.2.2 ¶2). 데이터(MCS7)와 18 dB 차이다.

    표준이 non-HT를 골라 TXOP_DURATION 안전망을 포기하는 대신 얻는 여유가 이것이다
    (설계안 1.6절).
    """
    gap = required_snr_for_mcs(7) - required_snr_db(*CONTROL_FRAME_MODULATION)
    assert gap == pytest.approx(18.0, abs=0.05)


@pytest.mark.parametrize("bw,sens", [(20, -64), (40, -61), (80, -58), (160, -55)])
def test_required_snr_is_bandwidth_independent(bw, sens):
    """감도와 열잡음이 둘 다 10log10(BW)로 스케일해 상쇄된다."""
    thermal = -174.0 + 10.0 * math.log10(bw * 1e6)
    derived = sens - thermal - NF_ASSUMED_DB - IMPLEMENTATION_MARGIN_ASSUMED_DB
    assert derived == pytest.approx(required_snr_for_mcs(7), abs=0.1)


def test_unknown_modulation_is_rejected():
    with pytest.raises(KeyError, match="36-69"):
        required_snr_db("8-PSK", "1/2")


# ======================================================================
# 회귀 기준선
# ======================================================================
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_precise_matches_simple_without_path_loss(seed):
    """모든 링크 손실 0 -> SNR이 99 dB라 SINR 판정이 아무것도 바꾸지 않는다.

    불변식이 아니라 seed 표본이다(GUIDE §9 잔여 ①: precise의 중간 잠금 — 같은 슬롯 DS-CTS가 끝난 뒤
    RTS 본체를 중간부터 잠가 복조). 이 기준선을 세운 **옛 타이밍(재현 프리셋)** 으로 본다 — 표준 타이밍
    (2026-11-23)에서는 궤적이 바뀌어 seed 1·2·3 중 일부가 그 기전으로 갈라진다(2026-11-23 확인).
    """
    n = 11
    topo = TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)]))
    base = dict(sim_time=SIM, num_sta=10, num_vo=4, num_pedca=2, seed=seed,
                topology=topo)
    simple = Simulator(apply_paper_timing(SimConfig(phy_model=PhyModel.SIMPLE, **base))).run()
    precise = Simulator(apply_paper_timing(SimConfig(phy_model=PhyModel.PRECISE, **base))).run()
    assert behaviour(precise) == behaviour(simple)


def test_no_restart_means_fewer_counted_corruptions():
    """겹친 프레임 중 하나만 고정하므로, 같은 물리 사건에 손상 집계가 줄어든다.

    MAC 결과는 같다 — 어차피 아무것도 전달되지 않는다. 지표 해석에만 영향이 있다.

    "정상 수신은 같다"는 위 동등성과 같은 seed 표본 성질이라(GUIDE §9 잔여 ①) 옛 타이밍(재현 프리셋)으로
    본다 — 표준 타이밍 seed 1에서는 중간 잠금으로 precise의 정상 수신이 2건 다르다(4,757 대 4,759).
    """
    n = 11
    topo = TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)]))
    base = dict(sim_time=SIM, num_sta=10, num_vo=4, num_pedca=2, seed=1, topology=topo)
    simple = Simulator(apply_paper_timing(SimConfig(phy_model=PhyModel.SIMPLE, **base))).run()
    precise = Simulator(apply_paper_timing(SimConfig(phy_model=PhyModel.PRECISE, **base))).run()

    def counts(r):
        return (sum(s.rx_decoded for s in r.sta_stats),
                sum(s.rx_corrupted for s in r.sta_stats))

    dec_s, cor_s = counts(simple)
    dec_p, cor_p = counts(precise)
    assert dec_p == dec_s          # 정상 수신은 같다
    assert cor_p < cor_s           # 손상 집계만 줄어든다


# ======================================================================
# Capture effect — precise의 존재 이유
# ======================================================================
def two_talker_sim(near_m: float, far_m: float, margin_db: float = 5.0):
    """AP 하나에 가까운 STA 1대와 먼 STA 1대. 좌표를 직접 지정한다."""
    cfg = SimConfig(
        sim_time=SIM, seed=1, phy_model=PhyModel.PRECISE,
        phy=PhyConfig(implementation_margin_db=margin_db),
        bss=[BssConfig(
            num_sta=2, num_vo=2, num_pedca=0,
            edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
            traffic=TrafficConfig(),
            placement=FixedStations(
                ap=Position(0.0, 0.0, 3.0),
                stations=(Position(near_m, 0.0, 1.0), Position(-far_m, 0.0, 1.0)),
            ),
        )],
        topology=TopologyConfig(site_layout=SingleSite(), path_loss=TGaxEnterprise()),
    )
    return Simulator(cfg)


def overlap_outcome(near_m: float, far_m: float, margin_db: float = 5.0):
    """가까운 STA와 먼 STA가 동시에 데이터를 보낼 때 AP가 무엇을 받는가."""
    sim = two_talker_sim(near_m, far_m, margin_db)
    ap = sim.stations[0]
    near, far = sim.stations[1], sim.stations[2]
    channel = Channel()
    for tx in (near, far):
        channel.transmit(Frame(
            kind=FrameKind.DATA, tx=tx.id, rx=ap.id,
            start_time=0, end_time=500,
            ppdu_format=PpduFormat.HE, txop_duration_present=True,
        ))
    for now in range(0, 501):
        ap._receive(now, channel)
    return ap.rx_decoded, ap.rx_corrupted, near.id, far.id


def test_strong_frame_survives_overlap():
    """전력차가 충분하면 겹쳐도 강한 쪽은 살아남는다. simple에서는 둘 다 죽는다."""
    decoded, corrupted, _, _ = overlap_outcome(near_m=2.0, far_m=40.0)
    assert decoded == 1
    assert corrupted == 0


def test_equal_power_overlap_kills_both():
    """전력이 비슷하면 capture가 일어나지 않는다 — SINR ~0 dB."""
    decoded, corrupted, _, _ = overlap_outcome(near_m=5.0, far_m=5.0)
    assert decoded == 0
    assert corrupted == 1     # no-restart라 고정된 1개만 집계된다


def test_capture_threshold_moves_with_implementation_margin():
    """마진을 키우면 같은 배치에서 capture가 실패한다 — 임계값이 그만큼 올라간다."""
    # near 4 m / far 40 m 이면 SINR 28.8 dB — 22는 넘고 47은 못 넘는다.
    d_lenient, _, _, _ = overlap_outcome(near_m=4.0, far_m=40.0, margin_db=0.0)
    d_strict, _, _, _ = overlap_outcome(near_m=4.0, far_m=40.0, margin_db=25.0)
    assert d_lenient == 1
    assert d_strict == 0


def test_capture_locks_onto_the_earlier_frame():
    """no-restart — 나중에 온 프레임이 더 세도 갈아타지 않는다."""
    sim = two_talker_sim(near_m=2.0, far_m=30.0)
    ap = sim.stations[0]
    far, near = sim.stations[2], sim.stations[1]
    channel = Channel()
    # 약한 쪽이 먼저 시작한다
    weak = channel.transmit(Frame(kind=FrameKind.DATA, tx=far.id, rx=ap.id,
                                  start_time=0, end_time=600))
    channel.transmit(Frame(kind=FrameKind.DATA, tx=near.id, rx=ap.id,
                           start_time=100, end_time=600))
    for now in range(0, 200):
        ap._receive(now, channel)
    assert len(ap._pending_rx) == 1
    assert next(iter(ap._pending_rx.values())).frame.frame_id == weak.frame_id


# ======================================================================
# 간섭 없는 저 SNR 실패 — 히든 노드가 확률적이 된다
# ======================================================================
def lone_frame_decodes(distance_m: float, kind: FrameKind) -> bool:
    sim = two_talker_sim(near_m=distance_m, far_m=distance_m)
    ap, sta = sim.stations[0], sim.stations[1]
    channel = Channel()
    channel.transmit(Frame(kind=kind, tx=sta.id, rx=ap.id,
                           start_time=0, end_time=400))
    for now in range(0, 401):
        ap._receive(now, channel)
    return ap.rx_decoded == 1


def test_lone_frame_fails_beyond_its_snr_range():
    """**간섭이 하나도 없어도** 멀면 FCS가 깨진다. simple에서는 불가능한 결과다.

    30 m는 CCA-PD(-76 dBm)를 넘어 검출은 되지만(RX -70.1 dBm) SNR이 17.8 dB라
    데이터 요구치(22+5=27 dB)에 못 미친다. 히든 노드가 이진에서 확률적으로
    바뀌는 구간이 이것이다.
    """
    assert lone_frame_decodes(5.0, FrameKind.DATA) is True     # SNR 40.6 dB
    assert lone_frame_decodes(30.0, FrameKind.DATA) is False   # SNR 17.8 dB, 검출은 됨


def test_control_frames_decode_where_data_cannot():
    """DS-CTS/CTS는 BPSK 1/2라 데이터보다 18 dB 낮은 SNR에서도 복조된다.

    30 m에서 데이터는 깨지고 DS-CTS는 통과한다. §37.2.2 ¶2가 DS-CTS를 6 Mb/s
    non-HT로 고정한 대가와 이득이 여기서 갈린다 (설계안 1.6절).
    """
    assert lone_frame_decodes(30.0, FrameKind.DATA) is False
    assert lone_frame_decodes(30.0, FrameKind.DS_CTS) is True


def test_cca_pd_gates_before_snr_for_control_frames():
    """CCA-PD(-76 @80 MHz)가 BPSK 1/2 감도와 같은 값이다.

    따라서 제어 프레임은 **검출 한계까지 복조된다** — "검출은 됐는데 복조가 안 되는"
    구간이 제어 프레임에는 없다. 그 구간은 데이터(MCS7)에만 있다.
    """
    assert lone_frame_decodes(44.0, FrameKind.DS_CTS) is True    # RX -75.9, 검출 O
    assert lone_frame_decodes(50.0, FrameKind.DS_CTS) is False   # RX -77.9, 검출 X


# ======================================================================
# sub-PD 간섭 플래그 — 두 모델의 차이를 분해하기 위한 손잡이
# ======================================================================
def test_sub_pd_interference_flag_changes_the_verdict():
    """PD 미만 신호를 간섭에 넣느냐가 판정을 가른다.

    experiments/README.md 실험 2가 이 항으로 `precise`와 `simple`의 차이를
    분해했다 (40 m에서 손상률 0.475 -> 0.309). 그때는 임시 패치였고 이제 플래그다.
    """
    from pedca_sim.frames import Frame, FrameKind

    def decodes(include_sub_pd: bool) -> bool:
        cfg = SimConfig(
            sim_time=SIM, seed=1, phy_model=PhyModel.PRECISE,
            phy=PhyConfig(implementation_margin_db=5.0,
                          sinr_include_sub_pd_interference=include_sub_pd),
            bss=[BssConfig(
                num_sta=3, num_vo=1, num_pedca=0,
                edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
                traffic=TrafficConfig(),
                placement=FixedStations(
                    ap=Position(0.0, 0.0, 3.0),
                    stations=(
                        Position(12.0, 0.0, 1.0),     # 신호원
                        Position(-55.0, 0.0, 1.0),    # PD 미만 간섭원
                        Position(0.0, -55.0, 1.0),    # PD 미만 간섭원
                    ),
                ),
            )],
            topology=TopologyConfig(site_layout=SingleSite(),
                                    path_loss=TGaxEnterprise()),
        )
        sim = Simulator(cfg)
        ap = sim.stations[0]
        channel = Channel()
        for tx in sim.stations[1:]:
            channel.transmit(Frame(kind=FrameKind.DATA, tx=tx.id, rx=ap.id,
                                   start_time=0, end_time=400))
        for now in range(0, 401):
            ap._receive(now, channel)
        return ap.rx_decoded == 1

    weak_ignored = decodes(False)
    weak_counted = decodes(True)
    assert weak_ignored != weak_counted, (
        "이 배치에서 두 규칙이 같은 결과를 내면 테스트가 아무것도 검증하지 못한다"
    )
    assert weak_ignored is True      # simple 과 같은 규칙: 약한 간섭 무시
    assert weak_counted is False     # 기본: 약한 간섭도 잡음 바닥을 올린다


# ======================================================================
# 링크 예산 — rate adaptation을 구현하지 않기 때문에 필요한 계측
# ======================================================================
def test_max_mcs_for_snr_is_monotone_and_bounded():
    from pedca_sim.sinr import max_mcs_for_snr, required_snr_for_mcs

    assert max_mcs_for_snr(0.0) is None                 # 어떤 MCS도 못 쓴다
    assert max_mcs_for_snr(4.0) == 0                    # BPSK 1/2 = 4 dB
    assert max_mcs_for_snr(22.0) == 7                   # 64-QAM 5/6 = 22 dB
    assert max_mcs_for_snr(21.9) == 6                   # 간발로 미달
    assert max_mcs_for_snr(1000.0) == max(
        m for m in range(14) if required_snr_for_mcs(m) < 1000.0
    )
    previous = -1
    for snr in range(0, 60, 2):
        best = max_mcs_for_snr(float(snr))
        current = -1 if best is None else best
        assert current >= previous                      # 단조 증가
        previous = current


def test_margin_lowers_the_usable_mcs():
    from pedca_sim.sinr import max_mcs_for_snr

    assert max_mcs_for_snr(22.0, margin_db=0.0) == 7
    assert max_mcs_for_snr(22.0, margin_db=5.0) < 7


def cell(radius_m: float):
    cfg = SimConfig(
        sim_time=1, seed=1, phy_model=PhyModel.SIMPLE,
        bss=[BssConfig(num_sta=12, num_vo=4, num_pedca=2,
                       edca=EdcaConfig(), pedca=PedcaConfig(),
                       traffic=TrafficConfig(),
                       placement=UniformDisk(cell_radius_m=radius_m))],
        topology=TopologyConfig(site_layout=SingleSite()),
    )
    return Simulator(cfg).config_summary()["link_budget"]


def test_link_budget_flags_a_cell_that_does_not_close():
    """실제 장비라면 MCS를 낮췄을 거리에서 시뮬레이터는 계속 실패한다.

    rate adaptation은 표준이 정의하지 않으므로 구현하지 않는다. 대신 가정이
    깨지는 것을 **결과에 실어** 조용히 넘어가지 않게 한다.
    """
    tight, wide = cell(5.0), cell(20.0)
    assert tight["all_links_support_mcs"] is True
    assert tight["links_below_configured_mcs"] == 0
    assert wide["all_links_support_mcs"] is False
    assert wide["links_below_configured_mcs"] > 0
    assert wide["weakest_supported_mcs"] < 7


def test_link_budget_degrades_monotonically_with_cell_radius():
    snrs = [cell(r)["worst_link_snr_db"] for r in (3.0, 8.0, 16.0, 30.0)]
    assert snrs == sorted(snrs, reverse=True)


def test_link_budget_is_absent_for_ideal_model():
    """기하 배치가 없으면 링크 예산도 정의되지 않는다."""
    summary = Simulator(
        SimConfig(sim_time=1, num_sta=4, num_vo=2, num_pedca=1, seed=1)
    ).config_summary()
    assert summary["link_budget"] is None
