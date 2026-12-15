"""BUG-15 — precise는 프리앰블이 자기 송신에 묻힌 PPDU를 잠그지 않는다.

`_track_sinr`의 no-restart 잠금은 "비어 있는 잠금을 가장 먼저 시작한 검출 가능
프레임이 차지한다"이고, 조건이 `f.start_time + aRxPHYStartDelay <= now` 하나였다.
그래서 **프리앰블이 자기 송신 중에 지나간** 프레임도 송신이 끝난 뒤 잠기고, 남은
구간의 SINR이 좋으면 그대로 복조됐다 — 남의 CTS/ACK를 복조해 **가짜 NAV**를 걸었다.
실제 PHY는 그럴 수 없다: PHY-RXSTART.indication이 없었던 PPDU에는 AGC·시간/주파수
동기·L-SIG가 없으므로 중간부터 복조할 방법이 없다 (802.11-2020 §17.3.10.1 —
aRxPHYStartDelay는 프리앰블 + SIGNAL 수신 완료 시점에 PHY-RXSTART.indication이
올라가기까지의 지연이다).

**규칙(본 세션 결정)**
  1. 판정은 **프리앰블 구간의 겹침**이다. `t0 = f.start_time + rx_phy_start_delay`로
     두고, 프리앰블 구간 `[f.start_time, t0)`이 자기 송신 구간 `[s, e)`와 겹치면
     (`s < t0 and f.start_time < e`) 그 프레임은 blind다 — **영원히** 잠기지 않는다.
     한 시점 `t0`만 보면 "자기 송신 중에 시작했지만 프리앰블은 송신이 끝난 뒤에
     끝난" 프레임을 놓친다 (검증 보고서가 센 20건이 바로 그것이다).
     경계: `f.start_time == tx_end`면 묻히지 않았다(잠금 가능), `tx_end - 1`이면 blind.
  2. ~~blind 프레임은 **무시되지 않고 등록된다**~~ — **BUG-16(2026-09-22)이 이 규칙을
     대체했다.** blind 프레임은 이제 세 모델 모두에서 `PendingRx`를 **만들지 않는다**:
     복조·rx_corrupted·ReceptionRecord·EIFS·NAV 어디에도 들어가지 않는다. 근거는
     규칙 1과 같다 — PHY-RXSTART가 없었던 PPDU에는 PHY-RXEND도 없으므로 EIFS의
     전제(§10.3.2.3.7)가 성립하지 않고, PHY가 보고하는 것은 CCA busy/idle뿐이다.
     BUG-15의 등록 동작은 호환 플래그 `legacy_blind_tail_eifs`에만 남았다.

BUG-16으로 `_track_overlap`(ideal/simple)도 같은 판정을 쓴다. 완전 매몰만 있는
구성에서는 결과가 예전과 같지만(`cca_time 4 + rx_phy_start_delay 24 = 28 µs < 최단
프레임 32 µs`라 pending이 자기 송신 안에서 태어났다), **부분 매몰**(자기 송신 종료
직전 24 µs에 시작한 프레임)에서는 simple이 복조하던 것이 이제 보이지 않는다.

BUG-14(`tests/test_self_tx_eifs.py`)의 형제다 — 그쪽은 "자기 송신 중에만 존재한
프레임을 EIFS 사유로 쓰지 않는다", 이쪽은 "그 프레임을 **잠그지도 세지도** 않는다".
"""

from __future__ import annotations

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    TopologyConfig,
    TraceConfig,
    TrafficConfig,
    apply_paper_timing,
    paper_compat_pedca,
)
from pedca_sim.frames import Frame, FrameKind, PpduFormat
from pedca_sim.phy import data_ppdu_model, ppdu_duration
from pedca_sim.placement import FixedStations, GridSites, SingleSite, UniformDisk
from pedca_sim.sta import STA
from pedca_sim.topology import MatrixPathLoss, Position, TGaxEnterprise

#: 장면의 남의 프레임(CTS·RTS — non-HT)의 수신 시작 지연. 받는 PPDU 형식의 값이라 non-HT는 20 µs다(REVmf Table 17-25,
#: `TimingConfig.non_ht_rx_phy_start_delay` — 결정 127 D1, 132; 2026-11-23 전에는 형식 무관 24 µs).
RX_DELAY = 20


def _rx_delay_of(fmt, cfg) -> int:
    """trace 프레임의 PHY-RXSTART 지연을 설정에서 다시 계산한다(production `STA._rx_start_delay`를 쓰지 않는다)."""
    fmt = PpduFormat(getattr(fmt, 'value', fmt))
    if fmt is PpduFormat.NON_HT:
        return cfg.timing.non_ht_rx_phy_start_delay
    if fmt is PpduFormat.UHR:
        return data_ppdu_model(cfg.phy).rx_phy_start_delay_us(cfg.phy, cfg.timing)
    return cfg.timing.rx_phy_start_delay
A_TX_END = 52  # 아래 시나리오에서 A가 내보내는 RTS의 끝 (rts_time = 52)


# ======================================================================
# 구동 도우미
# ======================================================================
def _zero_loss_sim(num_sta: int = 3, model: PhyModel = PhyModel.PRECISE,
                   trace: bool = False, **phy_kwargs) -> Simulator:
    """전 링크 손실 0 — 전원 상호 가청, SNR 99 dB.

    `tests/test_self_tx_eifs.py`의 패턴이다. SINR 판정이 개입하지 않으므로
    "잠갔나 / 안 잠갔나"만 남는다. `model`로 precise/simple을 갈아끼워
    같은 시나리오를 두 모델에 먹일 수 있다.
    """
    n = num_sta + 1  # AP 포함
    return Simulator(SimConfig(
        sim_time=1, seed=11, phy_model=model,
        phy=PhyConfig(**phy_kwargs),
        bss=[BssConfig(num_sta=num_sta, num_vo=num_sta, num_pedca=0,
                       edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
                       traffic=TrafficConfig())],
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
        trace=TraceConfig(frames=True, receptions=True) if trace else TraceConfig(),
    ))


def _drive(stations, channel, until: int, watch=None) -> dict[int, bool]:
    """수신 추적 -> 매체 갱신 -> 만료 정리를 매 틱 돌린다 (경쟁·송신은 안 돌린다).

    `watch` STA에 **한 번이라도 pending이 생긴** 프레임을 `{frame_id: blind}` 로
    돌려준다. pending은 태어난 틱에 종료될 수 없으므로(`start + 24 <= now < end`)
    틱 끝에서 보면 전부 걸린다.
    """
    seen: dict[int, bool] = {}
    for t in range(0, until):
        for sta in stations:
            sta._receive(t, channel)
            sta.medium.update(t, sta._medium_busy(t, channel))
        if watch is not None:
            for p in watch._pending_rx.values():
                seen[p.frame.frame_id] = p.blind
        channel.prune(t)
    return seen


def _rts(tx: int, rx: int) -> Frame:
    """A가 내보내는 자기 송신 — [0, 52)."""
    return Frame(kind=FrameKind.RTS, tx=tx, rx=rx,
                 start_time=0, end_time=A_TX_END, duration=200)


def _cts(tx: int, rx: int, start: int, length: int = 44) -> Frame:
    """남에게 보내는 CTS. duration이 있으므로 복조되면 NAV가 걸린다."""
    return Frame(kind=FrameKind.CTS, tx=tx, rx=rx,
                 start_time=start, end_time=start + length,
                 duration=200, ta_present=False)


# ======================================================================
# (a) 기본 — 프리앰블이 자기 송신에 묻힌 프레임은 잠기지 않는다
# ======================================================================
def test_precise_does_not_lock_a_frame_whose_preamble_passed_during_own_tx():
    """A는 [0,52)를 송신한다. C의 CTS 프리앰블 구간은 [20,44) — 전부 A의 송신 안이다.
    -> A의 수신기에 보이지 않는다: pending도, 복조도, NAV도 없다.

    BUG-15 수정 전에는 t=44에 잠기고 프레임이 끝날 때까지 잠금을 붙들었다.
    BUG-15에서는 `blind=True` 손상 pending이 남아 꼬리(52~120)로 rx_corrupted 1건이
    잡혔고, **BUG-16이 그 등록까지 없앴다**.
    """
    sim = _zero_loss_sim()
    ap, a, c, target = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    blind = ch.transmit(_cts(c.id, target.id, start=20, length=100))
    assert blind.start_time < A_TX_END, "이 프레임은 blind가 아니다"

    seen = _drive([a], ch, 200, watch=a)

    assert seen == {}, "블라인드 프레임에 pending이 생겼다"
    assert a.nav_until == 0, "남의 CTS를 복조해 가짜 NAV를 걸었다"
    assert a.rx_decoded == 0
    assert a.rx_corrupted == 0, "보이지 않는 프레임의 꼬리가 집계됐다 (BUG-16)"


# ======================================================================
# (b) 경계 — 프리앰블 구간 겹침
# ======================================================================
@pytest.mark.parametrize("start,expect_lock", [(52, True), (51, False), (28, False)])
def test_boundary_rxstart_at_own_tx_end_is_locked(start, expect_lock):
    """송신이 끝나는 그 순간 시작한 프레임(start == 52)은 프리앰블이 온전하다 -> 잠근다.
    51이면 프리앰블 첫 1 µs가 묻혔다 -> blind. 28이면 프리앰블이 전부 묻혔다 -> blind.

    반구간 규약은 BUG-14의 `receiver_open = now >= _tx_busy_until`과 같다.
    (start=28은 예전 규칙 — t0 한 시점만 보던 판정 — 에서는 `t0 == 52`라 잠겼다.
     프리앰블 [28,52)가 전부 자기 송신 안이므로 동기가 불가능한 프레임이고,
     개정된 규칙이 이것을 잡는다.)
    """
    sim = _zero_loss_sim()
    ap, a, c, target = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    f = ch.transmit(_cts(c.id, target.id, start=start))

    seen = _drive([a], ch, 200, watch=a)

    # BUG-16: blind면 pending 자체가 없다 (BUG-15에서는 `{f.frame_id: True}`였다).
    assert seen == ({f.frame_id: False} if expect_lock else {})
    assert a.rx_decoded == (1 if expect_lock else 0)
    assert a.rx_corrupted == 0
    assert a.nav_until == (f.end_time + f.duration if expect_lock else 0)


# ======================================================================
# (c) 잠금 점유 — blind 프레임이 뒤에 오는 정상 프레임을 막지 않는다
# ======================================================================
def _geometry_sim(legacy: bool = False) -> Simulator:
    """A(수신기) 기준으로 C는 멀고(30 m) D는 가깝다(2 m).

    A가 D의 ACK를 C의 긴 DATA 위에서 복조할 수 있어야 하므로 전력차가 필요하다
    (A에서 C -72.1 dBm, D -41.5 dBm -> SINR 30.6 dB >= 제어 프레임 요구 9 dB).
    C는 CCA-PD(-76.0 dBm)를 넘으므로 호환 플래그 경로에서는 잠금 후보가 된다.
    """
    return Simulator(SimConfig(
        sim_time=1, seed=1, phy_model=PhyModel.PRECISE,
        phy=PhyConfig(legacy_lock_without_preamble=legacy),
        bss=[BssConfig(
            num_sta=4, num_vo=4, num_pedca=0,
            edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
            traffic=TrafficConfig(),
            placement=FixedStations(
                ap=Position(0.0, 0.0, 3.0),
                stations=(
                    Position(0.0, 0.0, 1.0),      # A — 송신 후 수신기
                    Position(-30.0, 0.0, 1.0),    # C — 먼 곳의 긴 DATA (blind)
                    Position(2.0, 0.0, 1.0),      # D — 가까운 ACK
                    Position(0.0, 6.0, 1.0),      # target — D의 ACK 수신 대상
                ),
            ),
        )],
        topology=TopologyConfig(site_layout=SingleSite(), path_loss=TGaxEnterprise()),
    ))


@pytest.mark.parametrize("legacy", [False, True], ids=["fixed", "legacy"])
def test_a_blind_frame_does_not_block_a_later_lock(legacy):
    """수정의 두 번째 효과 — blind 프레임이 잠금을 **붙들지 않는다**.

    수정 전에는 blind 프레임이 t=44에 잠기고 손상 표시된 채 400까지 잠금을
    점유해서, 그 사이에 온 정상 프레임(D의 ACK)을 아예 못 받았다. 수정 후에는
    ACK만 pending이 된다 — BUG-15에서는 blind pending이 그 옆에 공존했고,
    BUG-16이 blind pending을 없앴으므로 이제 pending은 ACK 하나뿐이다.
    """
    sim = _geometry_sim(legacy)
    ap, a, c, d, target = sim.stations[0:5]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    long_blind = ch.transmit(Frame(kind=FrameKind.DATA, tx=c.id, rx=ap.id,
                                   start_time=20, end_time=400))
    ack = Frame(kind=FrameKind.ACK, tx=d.id, rx=target.id,
                start_time=60, end_time=92, duration=200, ta_present=False)
    ch.transmit(ack)
    assert long_blind.start_time < A_TX_END <= ack.start_time

    seen = _drive([a], ch, 450, watch=a)

    if legacy:
        assert seen == {long_blind.frame_id: False}, "예전 규칙: blind 프레임이 잠금"
        assert a.rx_decoded == 0
        assert a.nav_until == 0
        # 예전 규칙에서는 C의 긴 DATA가 잠겼고 꼬리를 들었으므로 손상 수신 1건이다.
        assert a.rx_corrupted == 1
    else:
        assert seen == {ack.frame_id: False}, "blind 프레임에 pending이 생겼다"
        assert a.rx_decoded == 1
        assert a.nav_until == ack.end_time + ack.duration
        assert a.rx_corrupted == 0, "보이지 않는 C의 꼬리가 집계됐다 (BUG-16)"


# ======================================================================
# (d) 호환 플래그 — 가짜 복조 + 가짜 NAV를 그대로 재현한다
# ======================================================================
@pytest.mark.parametrize("legacy", [False, True], ids=["fixed", "legacy"])
def test_legacy_flag_restores_midair_lock_decode(legacy):
    """버그의 본체: blind 프레임이 **정상 복조**되어 남의 NAV를 떠안는 경로.

    예전 규칙에서 이 경로가 나오려면 잠금이 t0 시점에 이미 차 있어야 했다 —
    그래야 손상 표시(`now < _tx_busy_until`)를 건너뛰고 자기 송신이 끝난 뒤에
    잠기기 때문이다.
      A  : [0,52) 송신
      B  : CTS [8,52)  — 프리앰블 [8,32)이 묻혔다. 52에 끝나며 잠금을 놓아준다
      C  : CTS [26,120) — 프리앰블 [26,50)이 묻혔다. t=53에 잠금이 비면 잠겼다
    플래그를 켜면 C가 t=53에 잠겨 수신기가 열린 상태로 복조되고(NAV 320),
    수정본(BUG-16)은 B도 C도 pending을 만들지 않는다 — 둘 다 프리앰블이 묻혔다.
    (BUG-15에서는 C가 `blind=True` 손상 pending으로 남아 rx_corrupted 1건이었다.)
    """
    sim = _zero_loss_sim(legacy_lock_without_preamble=legacy)
    ap, a, b, c = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    blocker = ch.transmit(_cts(b.id, ap.id, start=8))            # [8,52)
    blind = ch.transmit(_cts(c.id, ap.id, start=26, length=94))  # [26,120)
    assert blocker.end_time == A_TX_END
    for f in (blocker, blind):
        assert f.start_time < A_TX_END

    seen = _drive([a], ch, 200, watch=a)

    if legacy:
        assert seen == {blocker.frame_id: False, blind.frame_id: False}
        assert a.rx_decoded == 1, "공중 잠금 복조가 재현되지 않았다"
        assert a.rx_corrupted == 0, "B는 자기 송신 안에서 끝나 폐기된다 (BUG-14)"
        assert a.nav_until == blind.end_time + blind.duration == 320
    else:
        assert seen == {}, "묻힌 프레임에 pending이 생겼다"
        assert a.rx_decoded == 0
        assert a.rx_corrupted == 0
        assert a.nav_until == 0


# ======================================================================
# blind 프레임의 종료 판정 — 세 모델이 같아야 한다 (BUG-16)
# ======================================================================
def _tail_outcome(model: PhyModel, **phy_kwargs) -> tuple[int, bool, int, list]:
    """A [0,52) 송신 + 남의 긴 프레임 [20,300) (프리앰블 묻힘, EIFS 면제 아님)."""
    sim = _zero_loss_sim(model=model, trace=True, **phy_kwargs)
    ap, a, c, target = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    f = ch.transmit(Frame(kind=FrameKind.DATA, tx=c.id, rx=target.id,
                          start_time=20, end_time=300, duration=200))
    _drive([a], ch, 400)
    records = [r for r in sim.trace.receptions
               if r.receiver == a.id and r.frame_id == f.frame_id]
    return a.rx_corrupted, a.medium.use_eifs, a.nav_until, records


@pytest.mark.parametrize("model", [PhyModel.IDEAL, PhyModel.SIMPLE, PhyModel.PRECISE])
def test_blind_frame_tail_heard_after_own_tx_is_not_an_error_reception(model):
    """**BUG-16으로 반전됐다** — 자기 송신보다 길게 이어진 blind 프레임의 꼬리는
    오류 수신이 아니다. 세 모델 전부.

    BUG-14는 이 경우를 의도적으로 남겼고("송신 종료 후 꼬리를 듣게 되므로
    heard=True -> 기존대로 EIFS") BUG-15는 세 모델 동등성을 위해 precise를 그 선택에
    맞췄다. BUG-16이 전제를 끝까지 밀어 그 동작을 없앴다 — 프리앰블을 놓친 PPDU에는
    PHY-RXSTART가 없으므로 PHY-RXEND(RXERROR)도 없다 (§10.3.2.3.7). 남은 것은
    CCA busy뿐이고, 그것은 `_phy_busy`가 그대로 본다.

    호환 플래그 `legacy_blind_tail_eifs`로 이전 동작(rx_corrupted 1 + EIFS)을
    세 모델 모두에서 되살릴 수 있다 — precise에서는 SINR을 측정한 적이 없으므로
    기록의 `sinr_db`가 None이다.
    """
    cor, eifs, nav, rec = _tail_outcome(model)
    assert (cor, eifs, nav) == (0, False, 0)
    assert rec == [], "보이지 않는 프레임의 ReceptionRecord가 남았다"

    cor, eifs, nav, rec = _tail_outcome(model, legacy_blind_tail_eifs=True)
    assert (cor, eifs, nav) == (1, True, 0)
    assert [r.decoded for r in rec] == [False]
    if model is PhyModel.PRECISE:
        assert [r.sinr_db for r in rec] == [None], "측정하지 않은 SINR을 기록했다"


def test_blind_frame_ending_inside_own_tx_is_silently_discarded_in_precise():
    """자기 송신 안에서 끝난 blind 프레임은 집계·기록·EIFS 전부 제외다 (BUG-14)."""
    sim = _zero_loss_sim(trace=True)
    ap, a, c, target = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    f = ch.transmit(_cts(c.id, target.id, start=20, length=30))   # [20,50)
    assert f.end_time < A_TX_END

    seen = _drive([a], ch, 200, watch=a)

    assert seen == {}
    assert a.rx_corrupted == 0
    assert a.rx_decoded == 0
    assert a.medium.use_eifs is False
    assert [r for r in sim.trace.receptions if r.receiver == a.id] == []


# ======================================================================
# (e) ideal / simple 은 비트 동일해야 한다
# ======================================================================
def _fingerprint(res) -> list:
    return [
        [s.sta_id, s.latencies, s.dropped, s.ds_transmitted,
         s.pedca_txops, s.edca_txops, s.rx_decoded, s.rx_corrupted]
        for s in res.sta_stats
    ]


@pytest.mark.parametrize("model", [PhyModel.IDEAL, PhyModel.SIMPLE])
def test_ideal_and_simple_are_bit_identical_before_and_after(model):
    """플래그는 `_track_sinr`만 본다 — `_track_overlap`은 읽지도 않는다."""
    def run(legacy: bool):
        phy = PhyConfig(legacy_lock_without_preamble=legacy)
        if model is PhyModel.IDEAL:
            cfg = SimConfig(sim_time=300_000, seed=3, num_sta=10, num_vo=4,
                            num_pedca=2, phy=phy)
        else:
            cfg = SimConfig(
                sim_time=300_000, seed=3, phy_model=PhyModel.SIMPLE, phy=phy,
                bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1, measured=(i == 0),
                               edca=EdcaConfig(), pedca=PedcaConfig(),
                               traffic=TrafficConfig(),
                               placement=UniformDisk(cell_radius_m=5.0))
                     for i in range(4)],
                topology=TopologyConfig(
                    site_layout=GridSites(columns=2, spacing_m=40.0),
                    path_loss=TGaxEnterprise()),
            )
        return _fingerprint(Simulator(cfg).run())

    assert run(False) == run(True)


# ======================================================================
# (f) 실제 실행 — blind 복조와 그로 인한 가짜 NAV가 0이 된다
# ======================================================================
def _review_config(legacy: bool, sim_time: int = 200_000, seed: int = 1) -> SimConfig:
    """BUG-14 적대적 검증이 쓴 배치: 4 BSS × (AP + STA 4), 40 m 격자, VO 2 / P-EDCA 1."""
    return SimConfig(
        sim_time=sim_time, seed=seed, phy_model=PhyModel.PRECISE,
        phy=PhyConfig(legacy_lock_without_preamble=legacy),
        bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1, measured=(i == 0),
                       edca=EdcaConfig(), pedca=PedcaConfig(), traffic=TrafficConfig(),
                       placement=UniformDisk(cell_radius_m=10.0))
             for i in range(4)],
        topology=TopologyConfig(site_layout=GridSites(columns=2, spacing_m=40.0),
                                path_loss=TGaxEnterprise()),
        trace=TraceConfig(frames=True),
    )


def _blind_decodes(cfg: SimConfig) -> tuple[int, int]:
    """실행하며 (blind 복조 수, 그중 실제로 NAV를 전진시킨 수)를 센다.

    blind 판정은 `trace.frames`에서 복원한 자기 송신 구간으로 한다 — production의
    `_tx_intervals`를 쓰지 않는다(규칙을 규칙으로 검사하지 않기 위해). 모든 송신은
    `_emit` -> `channel.transmit`을 지나므로 복원에 빠짐이 없다.

    NAV는 `_on_rx_success`(복조 성공 경로) 전후로 `nav_until`이 **전진했는가**로
    센다. `FrameRecord`에는 Duration/ID 필드가 없어서(`FrameRecord.duration`은
    airtime이다) trace만으로는 NAV를 알 수 없다.
    """
    sim = Simulator(cfg)
    events: list[tuple[int, int, bool, int]] = []   # (수신자, 프레임 시작, NAV 전진, 수신 시작 지연)
    original = STA._on_rx_success

    def probe(self, now, frame, channel):
        before = self.nav_until
        original(self, now, frame, channel)
        events.append((self.id, frame.start_time, self.nav_until > before,
                       _rx_delay_of(frame.ppdu_format, cfg)))

    STA._on_rx_success = probe
    try:
        sim.run()
    finally:
        STA._on_rx_success = original

    own: dict[int, list[tuple[int, int]]] = {}
    for f in sim.trace.frames:
        own.setdefault(f.tx, []).append((f.start_time, f.end_time))
    blind = nav = 0
    for receiver, start, advanced, delay in events:
        t0 = start + delay
        if any(s < t0 and start < e for s, e in own.get(receiver, ())):
            blind += 1
            nav += advanced
    return blind, nav


@pytest.mark.parametrize("legacy,expect", [(False, (0, 0)), (True, (20, 10))],
                         ids=["fixed", "legacy"])
def test_precise_full_run_has_no_blind_decodes(legacy, expect):
    """200 ms 실행 전체에서 blind 복조 0건, 그로 인한 가짜 NAV 0건.

    플래그를 켜면 (20, 10) — **검증 보고서가 센 20건이 바로 그 20건**이다
    (보고서는 `f.start_time`이 자기 송신 구간 안인 것을 셌고, 이 배치에서는 그
    기준과 프리앰블 겹침 기준의 복조 수가 일치한다). 그중 10건이 실제로 NAV를
    전진시켰다. 예전 규칙은 t0 한 시점만 봤기 때문에 이 20건을 하나도 막지 못했다.

    보고서의 수치(20, 10)는 옛 타이밍 궤적의 것이라 **재현 프리셋**(`apply_paper_timing`)으로 돈다.
    표준 타이밍에서도 수정 경로가 0건인지는 `test_precise_full_run_has_no_blind_decodes_standard`.
    """
    assert _blind_decodes(apply_paper_timing(_review_config(legacy))) == expect


def test_precise_full_run_has_no_blind_decodes_standard():
    """표준 타이밍(2026-11-23 기본) 200 ms 실행에서도 blind 복조·가짜 NAV 0건.

    `_blind_decodes`의 판정 창은 [start, start + 24)(non-HT·HE의 aRxPHYStartDelay)다. UHR 데이터
    PPDU는 시뮬레이터가 더 긴 창 [start, start + 40)을 쓰므로(P802.11bn D2.1 Table 38-61) 이 검사는
    그 부분집합을 보는 셈이다 — 0건이면 충분조건이다.
    """
    assert _blind_decodes(_review_config(False)) == (0, 0)


# ======================================================================
# 적대적 검증 (2026-09-21) — 아래는 BUG-15 수정을 깨뜨리려 한 시도들이다.
# 전부 **현재 동작을 고정**하는 테스트이고, 판단(의도된 선택인가 / 문서 공백인가
# / 잔여 결함인가)은 각 독스트링에 적어 둔다.
# ======================================================================
def _outcome(model: PhyModel, own: tuple[tuple[int, int], ...],
             other: tuple[int, int], until: int = 600, num_sta: int = 4,
             **phy_kwargs) -> dict:
    """A(stations[1])가 `own` 구간들을, C가 `other` 프레임 하나를 보내는 장면.

    **자기 송신은 그 시각이 되었을 때 내보낸다.** `_emit`을 미리 몰아서 부르면
    `_tx_busy_until`이 곧바로 마지막 end_time까지 뛰어, 구간 사이의 틈이 사라진다
    (그러면 "송신이 SIFS 응답으로 연장되는 동안"을 재현할 수 없다). 틱 안의 순서는
    `STA.update`와 같다 — 수신 -> 송신 -> 매체 갱신.

    두 모델에 같은 장면을 먹여 비교하기 위한 것이다 — precise가 blind 규칙으로
    무엇을 바꾸는지는 **simple과 다른지**로만 말할 수 있다 (동등성 불변).
    """
    sim = _zero_loss_sim(num_sta=num_sta, model=model, trace=True, **phy_kwargs)
    ch = sim.channel
    ap, a, c, target = (sim.stations[0], sim.stations[1],
                        sim.stations[2], sim.stations[4])
    ch.transmit(Frame(kind=FrameKind.CTS, tx=c.id, rx=target.id,
                      start_time=other[0], end_time=other[1],
                      duration=200, ta_present=False))
    pending: dict[int, bool] = {}
    for t in range(0, until):
        a._receive(t, ch)
        for i, (start, end) in enumerate(own):
            if start == t:
                a._emit(Frame(kind=FrameKind.RTS if i == 0 else FrameKind.DATA,
                              tx=a.id, rx=ap.id, start_time=start, end_time=end,
                              duration=200), ch)
        a.medium.update(t, a._medium_busy(t, ch))
        for p in a._pending_rx.values():
            pending[p.frame.frame_id] = p.blind
        ch.prune(t)
    return dict(
        corrupted=a.rx_corrupted, decoded=a.rx_decoded, nav=a.nav_until,
        eifs=a.medium.use_eifs, pending=pending,
        records=[(r.decoded, r.sinr_db) for r in sim.trace.receptions
                 if r.receiver == a.id],
    )


def _tail_was_heard(own: tuple[tuple[int, int], ...], other: tuple[int, int],
                    until: int = 600) -> bool:
    """`other` 프레임이 **수신기가 열린 틱에** 한 번이라도 공중에 있었는가.

    `_receive`가 그 틱에 보는 `_tx_busy_until`은 **그 틱보다 먼저 시작한** 자기
    송신들의 max다 (같은 틱에 시작하는 송신은 `_receive` 뒤에 나간다). pending은
    t0 이후에만 존재하므로 t0도 함께 본다. 이것이 두 모델 공통의 `heard` 규칙이다.
    """
    t0 = other[0] + RX_DELAY
    for t in range(0, until):
        busy_until = max((e for s, e in own if s < t), default=0)
        if t >= busy_until and t0 <= t < other[1]:
            return True
    return False


def _macro(o: dict) -> tuple:
    """모델 간 비교 대상 — MAC이 실제로 보는 결과만 남긴다.

    `pending`(내부 상태)과 `sinr_db`(precise 전용)는 뺀다. 그 둘은 모델마다
    다른 것이 정상이고, 같아야 하는 것은 집계·EIFS·NAV·복조 판정이다.
    """
    return (o["corrupted"], o["decoded"], o["nav"], o["eifs"],
            [decoded for decoded, _ in o["records"]])


# ----------------------------------------------------------------------
# 2. 등록 시점 코너 — `_track_overlap`은 t0에 만들고, precise는 수신기가 열린 뒤에
#    만든다. 그 차이가 결과로 새는 지점이 있는가.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("end", [50, 51, 52, 53, 54, 60])
def test_registration_timing_around_own_tx_end_matches_simple(end):
    """자기 송신 [0,52) 안에서 시작한 blind 프레임의 **끝**을 경계 위에서 흔든다.

    `end == 52`는 '수신기가 열리는 그 틱에 프레임도 끝난다'다. `active_frames`는
    반구간(`start <= now < end`)이므로 그 틱에 프레임이 없고, precise는 pending을
    아예 만들지 않는다. simple은 t0=44에 만들어 두었지만 `heard`가 False로 남아
    BUG-14 경로로 폐기한다 — **결과가 같다**.
    `end == 53`은 열린 틱이 t=52 하나뿐인 경우다.

    **BUG-16으로 결과가 한 값으로 모였다.** 이제 blind 프레임은 어느 모델에서도
    pending을 만들지 않으므로 `end`가 경계 어디에 있든 결과가 같다 — 꼬리 길이가
    판정에서 사라졌다. 등록 시점 차이가 결과로 새지 않는다는 원래의 요지는 그대로다
    (더 강하게: 등록 자체가 없다).
    """
    p = _outcome(PhyModel.PRECISE, ((0, A_TX_END),), (20, end))
    s = _outcome(PhyModel.SIMPLE, ((0, A_TX_END),), (20, end))
    assert _macro(p) == _macro(s)
    assert _macro(p) == (0, 0, 0, False, [])      # 보이지 않는다 (BUG-16)
    assert p["pending"] == {} and s["pending"] == {}


@pytest.mark.parametrize("second", [(68, 300), (52, 300)], ids=["gap", "abutting"])
@pytest.mark.parametrize("span", [(20, 52), (20, 60), (20, 67),
                                  (20, 68), (20, 200), (20, 400)])
def test_own_tx_extended_by_a_sifs_response_matches_simple(second, span):
    """`_tx_busy_until`이 `max`로 **자라는** 동안 blind 프레임의 꼬리가 공중에 있다.

    SIFS 응답(또는 TXOP 내 다음 교환)은 CCA를 보지 않고 나가므로, 자기 송신 구간이
    [0,52) + [68,300)처럼 **틈을 두고** 두 개가 된다. 틈 [52,68)에서 수신기가
    열리므로 그때 공중에 있던 blind 프레임은 등록·heard 되고, 틈을 비껴간 것은
    폐기된다. 맞닿은 경우([0,52)+[52,300))에는 틈이 없다.

    precise는 이 판정을 `receiver_open`(= `now >= _tx_busy_until`) 하나로 하고
    simple은 t0 등록 + 매 틱 손상 표시로 하는데, **결과는 12가지 조합 전부 같다.**

    **BUG-16 이후**: 이 프레임(span[0] = 20)은 프리앰블 [20,44)이 첫 송신 [0,52)에
    묻혀 있으므로 언제나 블라인드다 -> 12가지 조합 전부 집계 0이다. 꼬리를 실제로
    들었는지(`_tail_was_heard`)는 이제 **호환 플래그를 켠 실행**의 집계와 일치한다 —
    그것이 BUG-16 이전 동작이고, 이 대조가 플래그의 복원 계약을 조합마다 못박는다.
    """
    own = ((0, A_TX_END), second)
    p = _outcome(PhyModel.PRECISE, own, span)
    s = _outcome(PhyModel.SIMPLE, own, span)
    assert _macro(p) == _macro(s)
    assert p["corrupted"] == 0, "보이지 않는 프레임의 꼬리가 집계됐다"
    assert p["nav"] == 0, "blind 프레임을 복조해 NAV를 걸었다"

    heard = 1 if _tail_was_heard(own, span) else 0
    for model in (PhyModel.PRECISE, PhyModel.SIMPLE):
        legacy = _outcome(model, own, span, legacy_blind_tail_eifs=True)
        assert legacy["corrupted"] == heard, f"{model.value}: 플래그가 복원하지 않았다"
        assert legacy["nav"] == 0


# ----------------------------------------------------------------------
# 1. 동등성의 **경계** — 규칙이 simple과 갈라지는 유일한 구조가 무엇인가.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("start", [A_TX_END - RX_DELAY, 40, 51])
def test_a_partially_buried_preamble_now_converges_with_simple(start):
    """**BUG-16으로 반전됐다** — 부분 매몰이 더는 precise와 simple을 갈라놓지 않는다.

    프리앰블 `[start, start+20)`(non-HT CTS)의 **일부만** 자기 송신에 묻히고 t0가 송신 종료
    뒤로 넘어가는 경우다 (`start` ∈ [33,51]; `start=32`는 t0가 정확히 종료 시각 — 2026-11-23 전 24 µs
    일괄일 때는 28이었다).
    - BUG-15까지: precise는 blind로 보아 손상 pending + EIFS, simple은 t0에 수신기가
      열려 있으므로 **정상 복조** -> NAV 전진. 이것이 GUIDE §9의 "부분 매몰 프리앰블 —
      simple의 잔여 구멍"이었다.
    - BUG-16: `_track_overlap`도 같은 판정을 쓰므로 양쪽 다 **보이지 않는다** —
      복조도 NAV도 집계도 EIFS도 없다. 물리적으로 옳은 쪽(프리앰블 일부가 없으면
      AGC·동기가 없다)으로 simple이 따라왔다.

    두 플래그로 각 이력을 되짚는다: `legacy_blind_tail_eifs`는 HEAD(2026-09-21)의
    갈라짐을, `legacy_lock_without_preamble`은 그 이전 precise의 복조를 복원한다.
    """
    own, span = ((0, A_TX_END),), (start, start + 100)
    p = _outcome(PhyModel.PRECISE, own, span)
    s = _outcome(PhyModel.SIMPLE, own, span)
    assert _macro(p) == (0, 0, 0, False, [])
    assert _macro(p) == _macro(s), "부분 매몰에서 두 모델이 아직 갈라진다"

    # BUG-16 이전(HEAD): precise는 손상 pending, simple은 정상 복조 -> 갈라짐.
    head_p = _outcome(PhyModel.PRECISE, own, span, legacy_blind_tail_eifs=True)
    head_s = _outcome(PhyModel.SIMPLE, own, span, legacy_blind_tail_eifs=True)
    assert _macro(head_p) == (1, 0, 0, True, [False])
    assert head_p["records"] == [(False, None)]
    assert _macro(head_s) == (0, 1, start + 100 + 200, False, [True])


def _burial_classes(cfg: SimConfig) -> tuple[int, int]:
    """(완전 매몰, **부분** 매몰) (프레임 x 수신자) 쌍 수.

    `trace.frames`만으로 자기 송신 구간을 복원해 센다 — production의
    `_tx_intervals`를 쓰지 않는다(규칙을 규칙으로 검사하지 않기 위해).
    경로손실 0 구성이므로 전원 상호 가청이고, 따라서 모든 쌍이 판정 대상이다.
    """
    sim = Simulator(cfg)
    sim.run()
    own: dict[int, list[tuple[int, int]]] = {}
    for f in sim.trace.frames:
        own.setdefault(f.tx, []).append((f.start_time, f.end_time))
    ids = [s.id for s in sim.stations]
    full = partial = 0
    for f in sim.trace.frames:
        t0 = f.start_time + _rx_delay_of(f.ppdu_format, cfg)   # 받는 형식의 지연(결정 127 D1, 132)
        for receiver in ids:
            if receiver == f.tx:
                continue
            intervals = own.get(receiver, ())
            if any(s < t0 and f.start_time < e for s, e in intervals):
                if any(s <= t0 < e for s, e in intervals):
                    full += 1
                else:
                    partial += 1
    return full, partial


def _zero_loss_run(**kw) -> SimConfig:
    n = 11
    base = dict(
        sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=1,
        phy_model=PhyModel.PRECISE, trace=TraceConfig(frames=True),
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
    )
    base.update(kw)
    return SimConfig(**base)


def _ba_edca() -> EdcaConfig:
    return EdcaConfig(block_ack_acs=frozenset({"VO"}),
                      msdu_lifetime_us={"VO": 20_000},
                      multi_exchange=True, ba_buffer_size=16)


@pytest.mark.parametrize("cfg_name", ["default", "paper", "overload-multi"])
def test_zero_path_loss_never_produces_a_partial_burial(cfg_name):
    """**동등성이 유지되는 이유**를 직접 못박는다 — 경로손실 0에서는 부분 매몰이 0이다.

    앞 테스트가 보인 유일한 갈라짐(부분 매몰)이 실제로 나타나지 않으므로,
    `test_precise_matches_simple_without_path_loss`와
    `test_all_three_models_agree_with_ba_on_at_the_paper_load`가 계속 성립한다.
    이유: 전원 상호 가청이면 남이 내 송신 중에 시작할 수 있는 창은
    `aCCATime`(4 µs)뿐이므로 t0 <= 내 시작 + 28 < 내 시작 + 32 <= 내 끝이다
    (최단 프레임 32 µs). 즉 **항상 완전 매몰**이다.

    같은 판정을 세 부하에서 확인한다 — 기본 / 논문 모델(DS-CTS가 잦다) /
    과부하 + A-MPDU 다중 교환(프레임이 10배 길어 매몰 자체가 훨씬 흔하다).
    """
    cfgs = {
        "default": _zero_loss_run(),
        "paper": _zero_loss_run(pedca=paper_compat_pedca()),
        "overload-multi": _zero_loss_run(
            num_sta=8, num_vo=8, seed=5, edca=_ba_edca(),
            traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400,
                                  full_buffer_acs=("BE",))),
    }
    full, partial = _burial_classes(cfgs[cfg_name])
    assert partial == 0, f"부분 매몰이 생겼다 — 동등성이 깨질 수 있다 ({partial}건)"
    assert full > 0, "완전 매몰조차 없으면 이 구성은 규칙을 검사하지 못한다"


# ----------------------------------------------------------------------
# 3. 잠금 선택 — blind pending이 옆에 있어도 규칙이 그대로인가
# ----------------------------------------------------------------------
def _contention_scene(legacy: bool) -> tuple[Simulator, dict[str, Frame], list]:
    """A [0,52) 송신 + blind 긴 DATA + 잠금 후보 3개.

      C : DATA [20,400)  프리앰블 [20,44)이 묻혔다 -> blind
      B : CTS  [52,96)   start == tx_end -> 온전하다. t0=76에 잠긴다
      T : CTS  [55,300)  t0=79. B가 잠금을 쥐고 있어 기다린다
      D : CTS  [60,200)  t0=84. T보다 **늦게 시작**했다

    B가 t=96에 끝나 잠금이 비면, 대기 중인 둘 중 **가장 먼저 시작한** T가 잠긴다.
    전 링크 손실 0이라 세기는 같으므로 시작 시각만이 결정한다.
    """
    sim = _zero_loss_sim(num_sta=5, model=PhyModel.PRECISE, trace=True,
                         legacy_lock_without_preamble=legacy)
    ch = sim.channel
    ap, a, b, c, t_sta, d = sim.stations[0:6]
    frames = {
        "C": ch.transmit(Frame(kind=FrameKind.DATA, tx=c.id, rx=ap.id,
                               start_time=20, end_time=400, duration=200)),
        "B": ch.transmit(_cts(b.id, ap.id, start=A_TX_END)),          # [52,96)
        "T": ch.transmit(_cts(t_sta.id, ap.id, start=55, length=245)),  # [55,300)
        "D": ch.transmit(_cts(d.id, ap.id, start=60, length=140)),    # [60,200)
    }
    a._emit(_rts(a.id, ap.id), ch)
    # 매 틱 (잠금 후보 = blind가 아닌 pending)의 수와 정체를 기록한다.
    log = []
    for now in range(0, 450):
        a._receive(now, ch)
        a.medium.update(now, a._medium_busy(now, ch))
        non_blind = [p.frame.frame_id for p in a._pending_rx.values() if not p.blind]
        blind = [p for p in a._pending_rx.values() if p.blind]
        log.append((now, tuple(non_blind), tuple(p.frame.frame_id for p in blind),
                    tuple(p.min_sinr_ratio for p in blind)))
        ch.prune(now)
    return sim, frames, log


def test_the_lock_is_the_earliest_non_blind_frame():
    """블라인드 프레임 옆에서도 (a) 잠금은 최대 1개, (b) 선택 규칙은 그대로,
    (c) 한 번 잡은 잠금은 프레임이 끝날 때까지 유지된다(재획득 없음).

    확인할 것이 셋이다 — pending은 여전히 어느 틱에도 최대 1개인가, 잠금이 비었을 때
    고르는 규칙("가장 먼저 시작한 것", 동시면 센 것)이 블라인드 프레임의 존재에
    영향받지 않는가, 그리고 잠금이 중간에 풀렸다가 다시 잡히지 않는가.

    **BUG-16으로 `blind` 열이 비었다.** BUG-15에서는 C가 `blind=True` pending으로
    옆에 앉아 있었고(그래서 `min_sinr_ratio`가 inf 그대로인지도 함께 봤다), 이제는
    pending 자체가 없다. C의 에너지는 잠금의 간섭으로만 들어간다.
    """
    sim, frames, log = _contention_scene(legacy=False)
    for now, non_blind, blind, ratios in log:
        assert len(non_blind) <= 1, f"t={now}: 잠금이 둘이다 {non_blind}"
        assert blind == (), f"t={now}: blind pending이 생겼다 {blind}"
    locked_order = []
    spans: dict[int, list[int]] = {}
    for now, non_blind, _, _ in log:
        if non_blind:
            if not locked_order or locked_order[-1] != non_blind[0]:
                locked_order.append(non_blind[0])
            spans.setdefault(non_blind[0], []).append(now)
    # B -> (t=96에 해제) -> T. D는 T보다 늦게 시작했으므로 지고, T가 끝나기 전에
    # 자기 프레임(200)이 끝나므로 결국 한 번도 잠기지 않는다.
    assert locked_order == [frames["B"].frame_id, frames["T"].frame_id]
    assert frames["C"].frame_id not in locked_order, "blind 프레임이 잠겼다"
    for fid, ticks in spans.items():
        assert ticks == list(range(ticks[0], ticks[-1] + 1)), (
            f"프레임 {fid}의 잠금이 중간에 풀렸다가 다시 잡혔다")


def test_the_legacy_flag_lets_the_blind_frame_hold_the_lock_alone():
    """같은 장면에서 호환 플래그를 켜면 blind 프레임이 t=44에 잠기고 400까지 쥔다.

    수정 전에는 그 사이에 온 B/T/D 셋 다 아예 수신되지 않았다 — BUG-15의 두 번째
    효과(잠금 점유)를 이 대조가 못박는다.
    """
    sim, frames, log = _contention_scene(legacy=True)
    locked = {fid for _, non_blind, _, _ in log for fid in non_blind}
    assert locked == {frames["C"].frame_id}
    assert all(not blind for _, _, blind, _ in log), "플래그를 켰는데 blind pending이 생겼다"


@pytest.mark.parametrize("legacy", [False, True], ids=["fixed", "legacy"])
def test_two_simultaneous_blind_ds_cts_leave_no_pending(legacy):
    """동시 전송된 DS-CTS 둘은 `identity`(kind, start, end)를 공유한다.

    **BUG-16**: 프리앰블 [20,44)이 자기 송신 [0,52)에 묻혔으므로 pending이 아예
    없다 — 같은 identity를 두 번 보는 경로 자체가 사라졌다. 호환 플래그를 켠
    대조군에서 원래의 요지(등록에 `f.identity not in pending_rx` 가드가 있어
    이중 등록이 없다)를 확인한다.
    (프리앰블 매몰 판정은 `start`와 `t0`만 보므로, 같은 identity면 둘 다 blind이거나
     둘 다 아니다 — 섞일 수 없다.)
    """
    sim = _zero_loss_sim(num_sta=4, trace=True, legacy_blind_tail_eifs=legacy)
    ap, a, c, d = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    for sender in (c, d):
        ch.transmit(Frame(kind=FrameKind.DS_CTS, tx=sender.id, rx=-1,
                          start_time=20, end_time=120, duration=200,
                          ta_present=False))
    counts = []
    for now in range(0, 200):
        a._receive(now, ch)
        a.medium.update(now, a._medium_busy(now, ch))
        counts.append(len(a._pending_rx))
        ch.prune(now)

    assert max(counts) == (1 if legacy else 0), (
        "같은 identity의 DS-CTS가 두 번 등록됐다")
    assert a.rx_corrupted == (1 if legacy else 0)
    assert a.rx_decoded == 0
    assert a.nav_until == 0, "복조하지 않았는데 DS-CTS의 NAV가 걸렸다"
    assert [(r.decoded, r.sinr_db) for r in sim.trace.receptions
            if r.receiver == a.id] == ([(False, None)] if legacy else [])


# ----------------------------------------------------------------------
# 5. 세 호환 플래그의 조합
#    (BUG-14의 legacy_self_eifs x BUG-15의 lock flag x BUG-16의 blind_tail flag)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("blind_tail", [False, True], ids=["b16", "b16-legacy"])
@pytest.mark.parametrize(
    "self_eifs,lock_legacy,corrupted",
    [(False, False, 0), (False, True, 0), (True, False, 0), (True, True, 1)],
)
def test_the_legacy_flags_restore_the_old_count_only_together(
        self_eifs, lock_legacy, blind_tail, corrupted):
    """**문서 공백(잔여 결함 아님).** `legacy_self_eifs`만으로는 precise의 예전
    집계가 복원되지 않는다 — BUG-15의 플래그도 함께 켜야 한다.

    장면은 '프리앰블이 묻히고 자기 송신 안에서 끝나는' 프레임([20,50) ⊂ [0,52))이다.
    `legacy_self_eifs`는 "`heard=False`인 pending도 집계한다"는 플래그인데, BUG-15
    수정본은 그 프레임의 **pending 자체를 만들지 않으므로** 켤 대상이 없다. 그래서
    (True, False)에서도 집계가 0이다.

    정당한 선택으로 볼 근거는 있다 — 받은 적이 없는 프레임에는 셀 것이 없다.
    그래도 플래그의 계약이 모델에 따라 달라지므로 어딘가에 적혀 있어야 한다.

    **BUG-16의 플래그는 이 장면에서 무효다** — 블라인드 등록은 수신기가 열린 뒤에만
    하고(그것이 BUG-14와의 정합 조건이었다), 이 프레임은 그 전에 끝난다. 그래서 세
    번째 축을 흔들어도 표가 그대로여야 한다. 즉 `legacy_blind_tail_eifs`는
    "꼬리를 들은 블라인드 프레임"에만 작용한다.
    """
    p = _outcome(PhyModel.PRECISE, ((0, A_TX_END),), (20, 50),
                 legacy_self_eifs=self_eifs,
                 legacy_lock_without_preamble=lock_legacy,
                 legacy_blind_tail_eifs=blind_tail)
    assert p["corrupted"] == corrupted
    assert p["eifs"] is bool(corrupted)
    if corrupted:
        # 예전 동작의 부수물: 측정된 적 없는 잠금의 SINR은 초기값 inf가 그대로
        # 기록된다 (BUG-15에서는 blind pending이 되어 None이었고, BUG-16에서는
        # 기록 자체가 없다 — 둘 다 개선이다).
        assert p["records"] == [(False, float("inf"))]
    else:
        assert p["records"] == []


@pytest.mark.parametrize("blind_tail", [False, True], ids=["b16", "b16-legacy"])
@pytest.mark.parametrize("self_eifs,corrupted", [(False, 0), (True, 1)])
def test_simple_needs_both_flags_to_count_the_frame_inside_own_tx(
        self_eifs, blind_tail, corrupted):
    """위 테스트의 대조군 — **BUG-16 이후 ideal/simple도 플래그가 둘 필요하다.**

    BUG-15까지는 `legacy_self_eifs` 하나로 복원됐다: `_track_overlap`이 t0에 pending을
    만들어 두었으므로 `heard=False`인 pending이 존재했다. BUG-16이 그 pending을
    없앴으므로 이제 `legacy_blind_tail_eifs`가 pending을 되살려야 켤 대상이 생긴다.
    즉 세 모델의 계약이 같아졌다 — "BUG-14 이전 = 두 플래그(precise는 셋)".
    """
    s = _outcome(PhyModel.SIMPLE, ((0, A_TX_END),), (20, 50),
                 legacy_self_eifs=self_eifs, legacy_blind_tail_eifs=blind_tail)
    expected = corrupted if blind_tail else 0
    assert s["corrupted"] == expected
    assert s["eifs"] is bool(expected)


# ----------------------------------------------------------------------
# 4. `_tx_intervals` 장부 — 20 ms 상수와 deque 성장
# ----------------------------------------------------------------------
def test_the_20ms_prune_window_has_margin_over_the_longest_possible_ppdu():
    """`_emit`의 `start_time - 20_000` 정리 기준이 안전한가 — 여유를 수치로 못박는다.

    정리된 구간이 필요해지는 조건은 "그 구간 안에서 시작해 정리 시점 뒤까지 이어지는
    프레임"이므로, **수신 프레임의 airtime이 20 ms를 넘어야** 상수 경계가 부족해진다
    (아래 테스트가 그 경계를 실제로 넘겨 보이고, 지금은 두 번째 경계가 받아 낸다).

    실제 상한:
      - 설정에서 나올 수 있는 최장 DATA PPDU = `txop_limit`의 최댓값 (BA가 있는 AC는
        TXOP 예산이 곧 A-MPDU 길이다, `sta.py::_txop_duration` ①). 기본값 4.096 ms.
      - 표준이 허용하는 최장 PPDU = 5.484 ms (L-SIG LENGTH 12비트 상한).
    둘 다 20 ms의 1/3 미만이다. **코드가 강제하지는 않는다** —
    `EdcaConfig.txop_limit`이나 `CbrFlow.msdu_bytes`에 상한 검사가 없다. 그래서
    2026-09-22 적대적 검증 뒤로 상수는 **유일한 방어선이 아니다**: `_emit`이
    `channel.earliest_active_start()`와의 min으로 정리하므로 20 ms를 넘는 PPDU가 와도
    매몰 판정이 살아 있다 (`test_a_frame_stays_blind_even_after_the_20ms_prune_window_passes`).
    이 여유는 "매체가 빌 때 쓰는 상수 경계가 충분히 크다"는 뜻으로 남는다.
    """
    assert max(EdcaConfig().txop_limit.values()) == 4096
    assert 4096 * 4 < 20_000              # 기본 설정 대비 4배 이상 여유
    assert 5_484 * 3 < 20_000             # 표준 최장 PPDU 대비 3배 이상 여유
    # 20 ms를 넘기려면 MPDU 하나가 1.79 MB를 넘어야 한다 (기본 PHY 720 Mb/s).
    # 기본 UHR MU 모델(프리앰블 58.4 µs, SERVICE 16 비트, LDPC — 결정 130): 1,795,848 B가 19,996 µs,
    # 1 B 더하면 심볼 하나(13.6 µs)가 붙어 20,010 µs. 재현용 옛 식은 1,797,075 B가 경계였다.
    phy = PhyConfig()
    assert ppdu_duration(1_795_848, phy) <= 20_000 < ppdu_duration(1_795_849, phy)
    legacy_phy = PhyConfig(ppdu_model="he_su_legacy_v2")
    assert ppdu_duration(1_797_075, legacy_phy) <= 20_000 < ppdu_duration(1_797_076, legacy_phy)


def test_tx_intervals_stay_a_constant_number_of_entries_in_a_saturated_run():
    """포화 실행에서도 deque는 상수 수준이다 (누수 없음).

    `_emit`이 매번 앞쪽을 정리하므로 길이는 "20 ms 안의 송신 횟수"로 묶인다.
    """
    n = 11
    cfg = SimConfig(
        sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=1,
        phy_model=PhyModel.PRECISE,
        traffic=TrafficConfig(full_buffer_acs=("BE",)),
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
    )
    sim = Simulator(cfg)
    peak, longest = 0, 0
    original = STA._emit

    def probe(self, frame, channel):
        nonlocal peak, longest
        result = original(self, frame, channel)
        peak = max(peak, len(self._tx_intervals))
        longest = max(longest, frame.end_time - frame.start_time)
        return result

    STA._emit = probe
    try:
        sim.run()
    finally:
        STA._emit = original

    assert 0 < peak <= 64, f"구간 장부가 길어졌다: {peak}"
    assert longest < 20_000, f"20 ms를 넘는 PPDU가 나왔다: {longest} us"


def test_a_frame_stays_blind_even_after_the_20ms_prune_window_passes():
    """정리 창(20 ms)을 넘겨도 블라인드 판정이 **풀리지 않는다**.

    **적대적 검증 2026-09-22가 이 테스트의 반대 방향을 결함으로 판정하고 고쳤다.**
    이전에는 `_emit`이 `start_time - 20_000`보다 먼저 끝난 자기 송신 구간을 버렸다.
    수신 중인 프레임이 20 ms보다 길면 프리앰블을 묻었던 구간이 그 프레임이 **아직
    공중에 있는 동안** 사라지고, 그러면 `_preamble_overlaps_own_tx`가 False를 돌려주어
    그 프레임이 다시 잠금 후보가 됐다 — `pruned` 장면에서는 정상 복조 + 가짜 NAV까지
    갔다(정확히 BUG-15의 증상). BUG-16으로 블라인드 pending 등록이 사라지면서
    "등록된 pending을 새 잠금이 못 덮는다"는 identity 가드도 걸릴 대상이 없어졌고,
    그래서 **정리가 일어나기만 하면** 구멍이 열렸다.

    수정: 정리 경계를 `min(start_time - 20_000, channel.earliest_active_start())`로
    바꿨다. 공중에 있는 어떤 프레임보다도 먼저 끝난 구간만 버리므로 — 매몰 판정이
    `s < t0 and start < e`를 요구하니 그런 구간은 쓰일 수 없다 — 프레임 길이에 대한
    가정이 사라진다. 20 ms 상수는 매체가 빌 때의 경계로 남고, min이 항상 기존 경계
    이하라서 **기존 지문은 비트 단위로 그대로다**(11개 설정군 재확인).

    세 장면 모두 결과가 (0, 0, 0)으로 모인다 — 정리 전(`safe`), 수신기가 열린 뒤에
    정리되는 경우(`pruned`), 자기 송신 중에 정리되는 경우(`never_open`).
    호환 플래그 경로에서는 블라인드 pending이 등록되므로 예전처럼 꼬리가 오류 수신
    1건이다 (정리와 무관하게 세 장면 동일).

    형제 테스트: `tests/test_blind_tail_eifs.py::
    test_a_received_ppdu_longer_than_the_prune_window_stays_blind` (세 모델),
    `::test_the_prune_boundary_still_drops_intervals_once_the_medium_empties`
    (정리가 죽지 않았다).
    """
    span = (10, 50_000)                     # 50 ms 수신 프레임 (설정으로는 불가능)
    safe = ((0, 1_000), (999, 5_000), (5_000, 5_100))
    # 세 번째 송신의 start_time - 20_000 = 26_000 > 25_000 -> 상수 경계만 보면
    # 첫 구간이 버려진다. `earliest_active_start()`(=10)가 그것을 막는다.
    pruned = ((0, 25_000), (24_999, 46_000), (46_000, 46_001))
    # 정리 시점까지 수신기가 열리지 않는 장면 (`_tx_busy_until`=40_000 동안 정리).
    never_open = ((0, 1_000), (999, 40_000), (30_000, 30_001))

    for name, own in (("safe", safe), ("pruned", pruned), ("never_open", never_open)):
        o = _outcome(PhyModel.PRECISE, own, span, until=50_200)
        assert (o["corrupted"], o["decoded"], o["nav"]) == (0, 0, 0), name
        assert o["records"] == [], f"{name}: 보이지 않는 프레임의 기록이 남았다"
        assert o["pending"] == {}, f"{name}: 정리 뒤에 프레임이 다시 보였다"

        legacy = _outcome(PhyModel.PRECISE, own, span, until=50_200,
                          legacy_blind_tail_eifs=True)
        assert (legacy["corrupted"], legacy["decoded"], legacy["nav"]) == (1, 0, 0), name
        assert legacy["records"] == [(False, None)], name


# ----------------------------------------------------------------------
# 7. 기록 불변 — dense precise 실행
# ----------------------------------------------------------------------
def _dense_trace_config(legacy: bool, sim_time: int = 100_000) -> SimConfig:
    cfg = _review_config(legacy, sim_time=sim_time)
    cfg.trace = TraceConfig(frames=True, receptions=True)
    return cfg


@pytest.mark.parametrize("legacy", [False, True], ids=["fixed", "legacy"])
def test_reception_records_match_the_station_counters_in_a_dense_precise_run(legacy):
    """`tests/test_trace.py::test_reception_counts_match_the_station_counters`의
    dense precise 판 — blind pending이 생겨도 기록 수와 카운터가 어긋나지 않는다.

    blind pending은 `_receive`의 공통 경로로 종료되므로 기록과 집계가 같은 분기에서
    일어난다. 두 플래그 값 모두에서 확인한다.
    """
    sim = Simulator(_dense_trace_config(legacy))
    sim.run()
    decoded = sum(1 for r in sim.trace.receptions if r.decoded)
    corrupted = sum(1 for r in sim.trace.receptions if not r.decoded)
    assert decoded == sum(s.rx_decoded for s in sim.stations)
    assert corrupted == sum(s.rx_corrupted for s in sim.stations)
    assert corrupted > 0, "이 구성에서 손상 수신이 없으면 검사가 무의미하다"


def test_only_blind_records_have_no_sinr_in_precise():
    """`ReceptionRecord.sinr_db is None` <-> 그 프레임의 프리앰블이 묻혔다.

    precise에서 SINR이 비는 기록은 blind pending뿐이어야 한다. 반대 방향도 같이
    확인한다 — blind인데 SINR이 실려 있으면 `_receive`의 `not pending.blind` 가드가
    새는 것이다 (호환 플래그를 켠 실행이 바로 그런 상태이고, 아래에서 대조한다).

    판정은 `trace.frames`로 복원한 자기 송신 구간으로만 한다 (production의
    `_tx_intervals`를 쓰지 않는다).
    """
    def mismatches(legacy: bool) -> int:
        cfg = _dense_trace_config(legacy)
        sim = Simulator(cfg)
        sim.run()
        own: dict[int, list[tuple[int, int]]] = {}
        for f in sim.trace.frames:
            own.setdefault(f.tx, []).append((f.start_time, f.end_time))
        start_of = {f.frame_id: f.start_time for f in sim.trace.frames}
        # 수신 시작 지연은 받는 PPDU 형식의 값(non-HT 20, UHR 40, HE 24 — 결정 127 D1, 132).
        delay_of = {f.frame_id: _rx_delay_of(f.ppdu_format, cfg) for f in sim.trace.frames}
        bad = 0
        for r in sim.trace.receptions:
            start = start_of[r.frame_id]
            t0 = start + delay_of[r.frame_id]
            blind = any(s < t0 and start < e for s, e in own.get(r.receiver, ()))
            if (r.sinr_db is None) != blind:
                bad += 1
        return bad

    assert mismatches(legacy=False) == 0
    assert mismatches(legacy=True) > 0, "대조군이 대조가 되지 않는다"


# ----------------------------------------------------------------------
# 6. ideal / simple 은 플래그를 읽지도 않는다 — 히든 노드·논문 모델까지
# ----------------------------------------------------------------------
@pytest.mark.parametrize("variant", ["ideal-hidden", "ideal-paper", "simple-grid"])
def test_the_flag_is_invisible_to_ideal_and_simple_with_hidden_nodes(variant):
    """(e)의 확장 — 히든 노드가 있는 배치와 논문 모델에서도 비트 동일하다.

    `num_hidden`은 ideal 전용이다(precise/simple은 배치에서 유도한다). 그래서
    simple 쪽은 격자 간격을 벌려 히든 노드가 **유도되는** 구성을 쓴다.
    """
    def run(legacy: bool):
        phy = PhyConfig(legacy_lock_without_preamble=legacy)
        if variant == "ideal-hidden":
            cfg = SimConfig(sim_time=200_000, seed=3, num_sta=10, num_vo=4,
                            num_pedca=2, num_hidden=4, phy=phy)
        elif variant == "ideal-paper":
            cfg = SimConfig(sim_time=200_000, seed=3, num_sta=10, num_vo=4,
                            num_pedca=2, phy=phy, pedca=paper_compat_pedca())
        else:
            cfg = SimConfig(
                sim_time=200_000, seed=3, phy_model=PhyModel.SIMPLE, phy=phy,
                bss=[BssConfig(num_sta=4, num_vo=2, num_pedca=1, measured=(i == 0),
                               edca=EdcaConfig(), pedca=PedcaConfig(),
                               traffic=TrafficConfig(),
                               placement=UniformDisk(cell_radius_m=10.0))
                     for i in range(4)],
                topology=TopologyConfig(
                    site_layout=GridSites(columns=2, spacing_m=80.0),
                    path_loss=TGaxEnterprise()))
        return _fingerprint(Simulator(cfg).run())

    assert run(False) == run(True)
