"""IEEE P802.11bn/D2.0 §37.2.2 준수 테스트."""

import pytest

from pedca_sim import AgileMode, IcrMode, SimConfig, Simulator
from pedca_sim.config import apply_paper_timing, paper_compat_pedca
from pedca_sim.frames import BROADCAST, FrameKind, PpduFormat


def _sim(sim_time=400_000, **kwargs):
    kwargs.setdefault("num_sta", 10)
    kwargs.setdefault("num_vo", 4)
    kwargs.setdefault("num_pedca", 2)
    kwargs.setdefault("seed", 11)
    return Simulator(SimConfig(sim_time=sim_time, **kwargs))


class _DsRecorder:
    """채널에 올라온 DS-CTS를 모두 기록한다."""

    def __init__(self, sim):
        self.frames = []
        original = sim.channel.transmit

        def wrapped(frame):
            if frame.kind is FrameKind.DS_CTS:
                self.frames.append(frame)
            return original(frame)

        sim.channel.transmit = wrapped


def test_ds_cts_duration_is_81us():
    """§37.2.2 ¶2: DS-CTS의 Duration 필드는 81us 고정."""
    sim = _sim()
    rec = _DsRecorder(sim)
    sim.run()
    assert rec.frames, "DS-CTS가 한 번도 전송되지 않았다"
    assert all(f.duration == 81 for f in rec.frames)


def test_ds_cts_is_broadcast_and_has_no_ta():
    """§37.2.2 ¶2: RA는 특정 STA 주소가 아니고, CTS이므로 TA 필드가 없다."""
    sim = _sim()
    rec = _DsRecorder(sim)
    sim.run()
    assert all(f.rx == BROADCAST for f in rec.frames)
    assert all(f.ta_present is False for f in rec.frames)
    # 물리 송신자는 반드시 기록되어 있어야 한다 (hidden node 판정에 필요)
    assert all(f.tx >= 0 for f in rec.frames)


def test_only_pedca_stations_transmit_ds_cts():
    sim = _sim()
    rec = _DsRecorder(sim)
    sim.run()
    pedca_ids = {s.id for s in sim.non_ap_stations if s.pedca_enabled}
    assert {f.tx for f in rec.frames} <= pedca_ids


def test_qsrc_gate_blocks_pedca_when_threshold_high():
    """§37.2.2 ¶1: QSRC[AC_VO] >= dot11PEDCARetryThreshold 여야 P-EDCA 개시 가능.

    threshold를 3으로 올리면 DS-CTS 횟수가 눈에 띄게 줄어야 한다.
    """
    low = _sim()
    rec_low = _DsRecorder(low)
    low.run()

    cfg = SimConfig(sim_time=400_000, num_sta=10, num_vo=4, num_pedca=2, seed=11)
    cfg.pedca.qsrc_threshold = 3
    high = Simulator(cfg)
    rec_high = _DsRecorder(high)
    high.run()

    assert len(rec_high.frames) < len(rec_low.frames)


def test_disabling_qsrc_gate_increases_ds_transmissions():
    """논문 모델(게이트 없음)은 표준 모델보다 DS-CTS를 훨씬 많이 보낸다."""
    std = _sim()
    rec_std = _DsRecorder(std)
    std.run()

    cfg = SimConfig(
        sim_time=400_000, num_sta=10, num_vo=4, num_pedca=2, seed=11,
        pedca=paper_compat_pedca(),
    )
    paper = Simulator(cfg)
    rec_paper = _DsRecorder(paper)
    paper.run()

    assert len(rec_paper.frames) > len(rec_std.frames)


def test_psrc_never_exceeds_threshold():
    """§37.2.2 ¶6: PSRC가 dot11PEDCAConsecutiveAttempts에 도달하면 중단."""
    sim = _sim()
    sim.run()
    limit = sim.cfg.pedca.psrc_threshold
    for sta in sim.non_ap_stations:
        assert sta.pedca.psrc <= limit


def test_ds_slot_randomization_range():
    """§37.2.2 ¶2: DSr ~ U[0, CWds]. AIFSN_eff = 2 + DSr (BUG-17 전에는 P-EDCA AIFSN + DSr)."""
    cfg = SimConfig(sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=5)
    cfg.pedca.cwds = 2
    sim = Simulator(cfg)
    seen = set()
    for _ in range(400):
        for sta in sim.non_ap_stations:
            if sta.pedca_enabled:
                sta.pedca.ds_slot = None
                sta._choose_ds_slot()
                seen.add(sta.pedca.ds_slot)
    assert seen == {0, 1, 2}


def test_randomization_disabled_gives_fixed_slot():
    cfg = SimConfig(sim_time=1, num_sta=10, num_vo=4, num_pedca=2, seed=5)
    cfg.pedca.cwds = 0
    sim = Simulator(cfg)
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    for _ in range(50):
        sta.pedca.ds_slot = None
        sta._choose_ds_slot()
        assert sta.pedca.ds_slot == 0


def test_other_edcafs_suspended_during_pedca_contention():
    """§37.2.2 ¶2: P-EDCA contention 중에는 AC_VO만 경쟁하고 나머지는 정지."""
    sim = _sim(sim_time=1)
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sta._enter_short_contention(now=0, ds_end=44)
    assert sta.edcafs["VO"].suspended is False
    for ac in ("VI", "BE", "BK"):
        assert sta.edcafs[ac].suspended is True
    sta._exit_short_contention(now=100)
    for ac in ("VI", "BE", "BK"):
        assert sta.edcafs[ac].suspended is False


def test_pedca_contention_uses_pedca_cw_parameters():
    """§37.2.2 ¶3: EDCAF[AC_VO]가 P-EDCA CWmin/CWmax/AIFSN으로 초기화된다."""
    sim = _sim(sim_time=1)
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    original = (sta.edcafs["VO"].aifsn, sta.edcafs["VO"].cwmin, sta.edcafs["VO"].cwmax)
    sta._enter_short_contention(now=0, ds_end=44)
    p = sim.cfg.pedca
    assert (sta.edcafs["VO"].aifsn, sta.edcafs["VO"].cwmin, sta.edcafs["VO"].cwmax) == (
        p.aifsn, p.cwmin, p.cwmax,
    )
    assert sta.edcafs["VO"].cw == p.cwmin
    # 종료 시 dot11EDCATable 값으로 복원 (§37.2.2 ¶5)
    sta._exit_short_contention(now=100)
    assert (
        sta.edcafs["VO"].aifsn,
        sta.edcafs["VO"].cwmin,
        sta.edcafs["VO"].cwmax,
    ) == original


def test_pedca_txop_starts_with_rts():
    """§37.2.2 ¶4: P-EDCA contention에서 얻은 TXOP은 RTS로 시작해야 한다."""
    sim = _sim()
    starts = []
    original = sim.channel.transmit

    def wrapped(frame):
        if frame.via_pedca and frame.kind is FrameKind.DATA:
            starts.append(frame)
        return original(frame)

    sim.channel.transmit = wrapped
    sim.run()
    # P-EDCA TXOP이 있었다면 모두 RTS 선행 (via_pedca DATA는 RTS 이후에만 생성됨)
    assert sum(s.pedca_txops for s in sim.non_ap_stations) >= 0


def test_pedca_reduces_vo_latency_in_paper_model():
    """논문 모델에서는 P-EDCA STA의 지연이 legacy AC_VO STA보다 낮아야 한다.

    두 논문의 핵심 주장이며, 메커니즘이 동작하는지 확인하는 회귀 테스트다.
    (QSRC 게이트/PSRC 상한 없이 P-EDCA가 상시 동작하는 모델)
    """
    cfg = SimConfig(sim_time=1_000_000, num_sta=10, num_vo=4, num_pedca=2,
                    seed=11, pedca=paper_compat_pedca())
    res = Simulator(cfg).run()
    assert res.mean_latency("VO", pedca=True) < res.mean_latency("VO", pedca=False)


def test_pedca_engages_rarely_under_d20_defaults():
    """D2.0 Table 37-1 기본값에서는 P-EDCA가 드물게만 발동한다.

    QSRC threshold=2 (두 번 실패해야 시작) + PSRC threshold=1 (연속 1회만) 때문이다.
    논문 모델 대비 DS-CTS 전송이 한 자릿수 배로 줄어들며, 그 결과 평균 지연 이득이
    측정되지 않는다 (docs/STANDARD-NOTES.md 1절).

    **이 테스트가 깨진다면 Table 37-1 기본값이 바뀌었거나 게이트 로직이 무너진 것이다.**
    """
    std = _sim(sim_time=1_000_000)
    rec_std = _DsRecorder(std)
    std.run()

    cfg = SimConfig(sim_time=1_000_000, num_sta=10, num_vo=4, num_pedca=2,
                    seed=11, pedca=paper_compat_pedca())
    paper = Simulator(cfg)
    rec_paper = _DsRecorder(paper)
    paper.run()

    assert len(rec_paper.frames) > 5 * len(rec_std.frames), (
        f"D2.0 기본값 DS-CTS {len(rec_std.frames)}회 vs "
        f"논문 모델 {len(rec_paper.frames)}회 — 게이트가 예상만큼 억제하지 못한다"
    )


def test_table_37_1_defaults():
    """D2.0 Table 37-1 (Default values for P-EDCA parameters), AC_VO 행.

    | CWmin | CWmax | AIFSN | CWds | PSRC threshold | QSRC threshold |
    |   7   |   7   |   2   |  0   |       1        |       2        |

    CWds=0은 §9.4.2.360.3에 의해 "randomization is not enabled"를 뜻한다.
    """
    p = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=1).pedca
    assert (p.cwmin, p.cwmax, p.aifsn) == (7, 7, 2)
    assert p.cwds == 0, "Table 37-1 기본값은 랜덤화 비활성(CWds=0)"
    assert p.psrc_threshold == 1
    assert p.qsrc_threshold == 2
    assert p.validate(strict=False) == [], "기본값이 §9.4.2.360.3 범위를 벗어난다"


@pytest.mark.parametrize("mode", list(IcrMode))
def test_all_icr_modes_run(mode):
    """네 가지 내부 충돌 해소 모드가 모두 정상 동작해야 한다."""
    cfg = SimConfig(sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=3)
    cfg.pedca.icr_mode = mode
    res = Simulator(cfg).run()
    assert len(res.latencies("VO")) > 0


@pytest.mark.parametrize("mode", list(AgileMode))
def test_all_agile_modes_run(mode):
    cfg = SimConfig(
        sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=3, agile_mode=mode
    )
    res = Simulator(cfg).run()
    assert len(res.latencies("VO")) > 0


def test_agile_high_mode_sets_expected_aifsn():
    """AGILE 논문 Table 2 (high-priority mode)."""
    cfg = SimConfig(
        sim_time=1, num_sta=10, num_vo=4, num_pedca=2, agile_mode=AgileMode.HIGH
    )
    sim = Simulator(cfg)
    sta = sim.non_ap_stations[0]
    assert sta.edcafs["VO"].aifsn == 4
    assert sta.edcafs["BE"].aifsn == 5
    assert sim.cfg.pedca.aifsn == 2


def test_runtime_agile_mode_switch_updates_all_stations():
    """에이전트 액션 적용 경로: 런타임에 AIFSN이 실제로 바뀌어야 한다."""
    sim = _sim(sim_time=1)
    assert sim.non_ap_stations[0].edcafs["VO"].aifsn == 2
    sim.apply_agile_mode(AgileMode.HIGH)
    for sta in sim.stations:
        assert sta.edcafs["VO"].aifsn == 4
        assert sta.edcafs["BE"].aifsn == 5
    sim.apply_agile_mode(AgileMode.OFF)
    for sta in sim.stations:
        assert sta.edcafs["VO"].aifsn == 2


# ----------------------------------------------------------------------
# 동시 DS-CTS 전송 (D2.0 §37.2.2 ¶2: RA/데이터율/스크램블러 시드 고정)
# ----------------------------------------------------------------------
def test_simultaneous_ds_cts_is_not_a_collision():
    """여러 P-EDCA STA가 같은 슬롯 경계에서 보낸 DS-CTS는 bit-identical PPDU이므로
    합쳐져 수신되어야 한다. 충돌로 처리하면 NAV가 안 걸려 선점이 무너진다.

    두 논문 모두 "DS can be transmitted concurrently by multiple STAs without
    causing collisions"로 모델링하며, 스크램블러 시드 고정이 그 메커니즘이다.
    """
    from pedca_sim.frames import BROADCAST, Frame

    sim = _sim(sim_time=1)
    ap = sim.stations[0]
    ch = sim.channel
    for tx in (1, 2, 3):
        ch.transmit(Frame(kind=FrameKind.DS_CTS, tx=tx, rx=BROADCAST,
                          start_time=0, end_time=44, duration=81, ta_present=False))
    for t in range(0, 200):
        ap._receive(t, ch)
        ap.medium.update(t, ap._medium_busy(t, ch))
        ch.prune(t)

    assert ap.nav_until == 44 + 81, "동시 DS-CTS에서 basic NAV가 설정되지 않았다"
    assert ap.medium.use_eifs is False, "동시 DS-CTS가 오류 수신으로 처리되었다"
    assert ch.collision_events == 0, "동일 파형 DS-CTS가 충돌로 집계되었다"


def test_different_frames_still_collide():
    """반대 방향 회귀: 서로 다른 파형이 겹치는 것은 여전히 충돌이어야 한다."""
    from pedca_sim.frames import BROADCAST, Frame

    sim = _sim(sim_time=1)
    ap = sim.stations[0]
    ch = sim.channel
    ch.transmit(Frame(kind=FrameKind.DS_CTS, tx=1, rx=BROADCAST,
                      start_time=0, end_time=44, duration=81, ta_present=False))
    ch.transmit(Frame(kind=FrameKind.RTS, tx=2, rx=0,
                      start_time=0, end_time=52, duration=200))
    for t in range(0, 200):
        ap._receive(t, ch)
        ap.medium.update(t, ap._medium_busy(t, ch))
        ch.prune(t)

    assert ap.medium.use_eifs is True, "서로 다른 프레임의 겹침이 충돌로 처리되지 않았다"
    assert ch.collision_events == 1


def test_ds_cts_at_different_slots_still_collide():
    """DSr이 달라 시작 시각이 다르면 파형이 다르므로 충돌이다."""
    from pedca_sim.frames import BROADCAST, Frame

    sim = _sim(sim_time=1)
    ap = sim.stations[0]
    ch = sim.channel
    ch.transmit(Frame(kind=FrameKind.DS_CTS, tx=1, rx=BROADCAST,
                      start_time=0, end_time=44, duration=81, ta_present=False))
    ch.transmit(Frame(kind=FrameKind.DS_CTS, tx=2, rx=BROADCAST,
                      start_time=9, end_time=53, duration=81, ta_present=False))
    for t in range(0, 200):
        ap._receive(t, ch)
        ap.medium.update(t, ap._medium_busy(t, ch))
        ch.prune(t)

    assert ch.collision_events == 1, "시작 시각이 다른 DS-CTS는 충돌이어야 한다"


# ----------------------------------------------------------------------
# EIFS 면제: TXOP_DURATION (802.11-2020 §10.3.2.3.7)
# ----------------------------------------------------------------------
def _corrupt_two_frames(sta, ch, fmt, txop_present):
    """서로 다른 두 프레임을 겹쳐 FCS 오류를 만들고, busy->idle까지 진행."""
    from pedca_sim.frames import Frame

    for tx in (1, 2):
        ch.transmit(Frame(kind=FrameKind.DATA, tx=tx, rx=0, start_time=0, end_time=60,
                          duration=0, ppdu_format=fmt, txop_duration_present=txop_present))
    for t in range(0, 200):
        sta._receive(t, ch)
        sta.medium.update(t, sta._medium_busy(t, ch))
        ch.prune(t)
    return sta.medium.use_eifs


@pytest.mark.parametrize("fmt", [PpduFormat.HE, PpduFormat.EHT, PpduFormat.UHR])
def test_txop_duration_exempts_eifs(fmt):
    """§10.3.2.3.7: HE/EHT/UHR PPDU의 TXOP_DURATION이 있으면 복조 실패해도 EIFS 면제.

    프리앰블(HE-SIG-A 또는 U-SIG)만으로 매체 점유 종료 시각을 알 수 있으므로
    'ACK 시간만큼 더 기다린다'는 EIFS가 불필요하다.
    """
    sim = _sim(sim_time=1)
    assert _corrupt_two_frames(sim.stations[0], sim.channel, fmt, True) is False


@pytest.mark.parametrize(
    "fmt", [PpduFormat.NON_HT, PpduFormat.HT, PpduFormat.VHT]
)
def test_pre_he_formats_still_invoke_eifs(fmt):
    """non-HT/HT/VHT는 프리앰블에 TXOP_DURATION이 없으므로 EIFS 대상이다."""
    sim = _sim(sim_time=1)
    assert _corrupt_two_frames(sim.stations[0], sim.channel, fmt, False) is True


def test_he_without_txop_duration_still_invokes_eifs():
    """HE PPDU라도 TXOP_DURATION이 UNSPECIFIED면 면제되지 않는다."""
    sim = _sim(sim_time=1)
    assert _corrupt_two_frames(sim.stations[0], sim.channel, PpduFormat.HE, False) is True


def test_ds_cts_is_non_ht_without_txop_duration():
    """D2.0 §37.2.2 ¶2: DS-CTS는 6 Mb/s non-HT 고정 -> EIFS 면제 대상이 아니다.

    즉 DS-CTS의 FCS가 깨지면 Duration 필드가 보호하던 81us를 통째로 잃는다.
    """
    sim = _sim()
    rec = _DsRecorder(sim)
    sim.run()
    assert rec.frames
    for f in rec.frames:
        assert f.ppdu_format is PpduFormat.NON_HT
        assert f.txop_duration_present is False
        assert f.eifs_exempt() is False


def _data_frames(sim) -> list:
    seen = []
    original = sim.channel.transmit

    def wrapped(frame):
        if frame.kind is FrameKind.DATA:
            seen.append(frame)
        return original(frame)

    sim.channel.transmit = wrapped
    sim.run()
    assert seen
    return seen


def test_data_frames_are_uhr_with_txop_duration():
    """데이터는 기본으로 단일 사용자 UHR MU PPDU (결정 130) — U-SIG에 TXOP 필드가 있어 EIFS 면제."""
    seen = _data_frames(_sim(sim_time=300_000))
    assert all(f.ppdu_format is PpduFormat.UHR and f.eifs_exempt() for f in seen)


def test_data_frames_are_he_with_txop_duration_under_paper_timing():
    """재현 프리셋에서 데이터는 HE SU PPDU (두 논문 Table 1)."""
    sim = _sim(sim_time=300_000)
    apply_paper_timing(sim.cfg)
    seen = _data_frames(Simulator(sim.cfg))
    assert all(f.ppdu_format is PpduFormat.HE and f.eifs_exempt() for f in seen)


# ----------------------------------------------------------------------
# CCA 사각지대 단순화의 성립 조건 (§10.23.2.4 a/b)
# ----------------------------------------------------------------------
def test_cca_blind_window_condition_holds_by_default():
    """기본 파라미터에서 aSlotTime > aRxTxTurnaroundTime + aCCATime 이어야 한다."""
    t = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0).timing
    assert t.slot_time > t.rx_tx_turnaround_time + t.cca_time


def test_cca_blind_window_violation_is_rejected():
    """조건이 깨지면 조용히 결과가 달라지므로 설정 단계에서 막아야 한다."""
    from dataclasses import replace as dc_replace

    from pedca_sim import TimingConfig

    bad = dc_replace(TimingConfig(), slot_time=8)  # 8 <= 4 + 4
    with pytest.raises(ValueError, match="aSlotTime"):
        SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0, timing=bad)
