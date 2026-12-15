"""BUG-14 — 자기 송신 중에만 존재했던 프레임에 대해 송신자가 EIFS를 떠안지 않는다.

IEEE P802.11REVmf/D2.1 §10.3.2.3.7 ¶0:

    A DCF shall use EIFS before transmission, when it determines that the medium
    is idle immediately following reception of a PPDU for which the
    PHY-RXEND.indication primitive contained an error or a frame for which the
    FCS value was not correct.

즉 EIFS의 전제는 **수신 오류 지시**다. 프레임이 공중에 있는 동안 내내 자기 PHY가
TX 상태였다면 PHY-RXSTART 자체가 없었고, 따라서 PHY-RXEND(RXERROR)도 없다 —
EIFS 조건에 해당하지 않는다. `sta.py::_track_overlap`/`_track_sinr`이 "송신 중에는
수신할 수 없다"로 `corrupted=True`를 찍는 것은 맞지만, 그 표시를 종료 시점에
수신 오류와 똑같이 취급한 것이 BUG-14였다.

`tests/test_pedca_standard.py::test_simultaneous_ds_cts_is_not_a_collision`의
쌍대다 — 그쪽은 순수 수신자(AP)를 보고, 이쪽은 **송신자 자신**을 본다.

**BUG-16(2026-09-22) 이후**: 프리앰블이 자기 송신에 묻힌 프레임은 세 모델 모두
`PendingRx`를 아예 만들지 않는다. 그래서 ideal/simple에서 `heard=False`인 pending은
**구조적으로 생길 수 없고**(pending이 태어나는 틱 t0에는 항상 수신기가 열려 있다 —
t0 전에 끝난 자기 송신은 프레임 시작보다도 먼저 끝났고, t0 이후에 시작하는 자기 송신은
그 틱의 `_receive`보다 나중에 나간다), `legacy_self_eifs` 하나만으로는 BUG-14 이전
동작이 복원되지 않는다. `legacy_blind_tail_eifs`와 **함께** 켜야 한다
(`tests/test_preamble_blind_lock.py`의 플래그 조합 테스트들과 같은 이야기다).
BUG-14가 남겼던 "꼬리를 들었으면 EIFS"는 BUG-16이 없앴고, `heard` 규칙 자체는
프리앰블이 온전한 프레임(예: 진행 중인 수신 위로 SIFS 응답을 쏘는 경우)에 그대로 산다.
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
    TimingConfig,
    TopologyConfig,
    TraceConfig,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.frames import BROADCAST, Frame, FrameKind, PpduFormat
from pedca_sim.sta import STA
from pedca_sim.topology import MatrixPathLoss


def _sim(sim_time=1, **kwargs):
    kwargs.setdefault("num_sta", 10)
    kwargs.setdefault("num_vo", 4)
    kwargs.setdefault("num_pedca", 2)
    kwargs.setdefault("seed", 11)
    return Simulator(SimConfig(sim_time=sim_time, **kwargs))


def _drive(stations, channel, until: int) -> None:
    """수신 추적 -> 매체 상태 갱신 -> 만료 프레임 정리를 매 틱 돌린다.

    Simulator.run_until()의 수신 부분만 떼어 낸 것이다 (경쟁·송신은 돌리지 않는다).
    """
    for t in range(0, until):
        for sta in stations:
            sta._receive(t, channel)
            sta.medium.update(t, sta._medium_busy(t, channel))
        channel.prune(t)


def _ds_cts(tx: int) -> Frame:
    """§37.2.2 ¶2의 DS-CTS. 같은 슬롯에서 나간 것끼리는 bit-identical PPDU다."""
    return Frame(kind=FrameKind.DS_CTS, tx=tx, rx=BROADCAST,
                 start_time=0, end_time=44, duration=81, ta_present=False)


# ======================================================================
# ideal / simple (_track_overlap)
# ======================================================================
def test_simultaneous_ds_cts_senders_do_not_self_inflict_eifs():
    """동시 DS-CTS 송신자끼리는 서로를 '수신 실패'로 처리하면 안 된다.

    두 P-EDCA STA가 같은 슬롯에서 DS-CTS를 쏘면 순수 수신자는 정상 복조하지만
    (BUG-10 수정), 수정 전에는 송신자들이 서로의 DS-CTS로 EIFS를 받아 short
    contention IFS가 AIFS -> EIFS로 늘어났다. 그러면 송신을 하지 않은 합류자가
    비용을 치른 송신자를 구조적으로 이긴다.
    """
    sim = _sim()
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    sta1._emit(_ds_cts(sta1.id), ch)
    sta2._emit(_ds_cts(sta2.id), ch)
    _drive([ap, sta1, sta2], ch, 200)

    for sender in (sta1, sta2):
        assert sender.medium.use_eifs is False, "송신자가 자기 송신에 EIFS를 떠안았다"
        assert sender.rx_corrupted == 0, "수신한 적 없는 프레임이 손상 수신으로 집계됐다"
    # 순수 수신자 쪽(BUG-10)은 그대로여야 한다.
    assert ap.nav_until == 44 + 81
    assert ap.medium.use_eifs is False
    assert ch.collision_events == 0


def test_equal_length_colliding_rts_senders_use_aifs_not_eifs():
    """DS-CTS만의 이야기가 아니다 — 같은 길이의 RTS끼리 충돌해도 송신자는 AIFS다.

    송신자의 PHY는 그 구간 내내 TX 상태였으므로 RXERROR가 없다. 반대로 **순수
    수신자**는 실제로 충돌을 수신했으므로 EIFS가 맞다 (이쪽은 바뀌면 안 된다).
    """
    sim = _sim()
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    for sender in (sta1, sta2):
        sender._emit(Frame(kind=FrameKind.RTS, tx=sender.id, rx=ap.id,
                           start_time=0, end_time=52, duration=200), ch)
    _drive([ap, sta1, sta2], ch, 200)

    for sender in (sta1, sta2):
        assert sender.medium.use_eifs is False, "충돌 송신자가 EIFS를 떠안았다"
        assert sender.rx_corrupted == 0
    assert ap.medium.use_eifs is True, "수신자가 받은 충돌은 여전히 EIFS여야 한다"
    assert ap.rx_corrupted == 2, "겹친 두 파형 모두 손상 수신으로 집계된다"
    assert ch.collision_events == 1


def test_frame_outlasting_own_transmission_no_longer_triggers_eifs():
    """**BUG-16으로 반전됐다.** 자기 송신보다 길게 이어지는 프레임도, 프리앰블이
    자기 송신에 묻혔으면 EIFS 사유가 아니다.

    BUG-14는 "송신 종료 후 중간부터 에너지를 보므로 RXERROR -> EIFS"로 이 경우를
    남겼다. BUG-16이 그 전제를 부정한다 — 프리앰블([0,24) ⊂ 자기 송신 [0,52))을
    놓친 PPDU에는 PHY-RXSTART가 없으므로 PHY-RXEND도 없고, 중간부터 보이는 것은
    PHY 입장에서 CCA busy일 뿐이다 (REVmf D2.1 §10.3.2.3.7).

    상대 프레임은 HE PPDU지만 TXOP_DURATION이 UNSPECIFIED라 §10.3.2.3.7의
    EIFS 면제 대상이 아니다 (`Frame.eifs_exempt()` 참조) — 즉 EIFS가 없는 이유는
    면제가 아니라 **수신 자체가 없었다는 것**이다.
    """
    sim = _sim()
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    sta1._emit(Frame(kind=FrameKind.RTS, tx=sta1.id, rx=ap.id,
                     start_time=0, end_time=52, duration=200), ch)
    sta2._emit(Frame(kind=FrameKind.DATA, tx=sta2.id, rx=ap.id,
                     start_time=0, end_time=300, ppdu_format=PpduFormat.HE,
                     txop_duration_present=False), ch)
    _drive([sta1], ch, 400)

    assert sta1.medium.use_eifs is False, "보이지 않는 프레임의 꼬리로 EIFS가 걸렸다"
    assert sta1.rx_corrupted == 0
    assert sta1._pending_rx == {}


def test_the_two_legacy_flags_restore_the_pre_bug14_ds_cts_behaviour():
    """수정 이전(V2 2026-09-18 이전) 동작을 복원하려면 이제 플래그가 **둘** 필요하다.

    `legacy_self_eifs`는 "`heard=False`인 pending도 집계한다"는 플래그인데, BUG-16
    이후 ideal/simple에서 블라인드 프레임은 **pending 자체가 없으므로** 켤 대상이 없다.
    `legacy_blind_tail_eifs`가 pending을 되살리고, 그 pending이 자기 송신 안에서
    끝나므로(`heard=False`) 집계까지 가려면 `legacy_self_eifs`도 필요하다.
    (BUG-16만 되돌리면 = `legacy_blind_tail_eifs` 하나면 HEAD(2026-09-21) 동작이다.)
    """
    def run(**flags):
        sim = _sim(phy=PhyConfig(**flags))
        ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
        ch = sim.channel
        sta1._emit(_ds_cts(sta1.id), ch)
        sta2._emit(_ds_cts(sta2.id), ch)
        _drive([ap, sta1, sta2], ch, 200)
        return [(s.rx_corrupted, s.medium.use_eifs) for s in (sta1, sta2)]

    assert run() == [(0, False)] * 2
    assert run(legacy_self_eifs=True) == [(0, False)] * 2, "혼자서는 셀 것이 없다"
    assert run(legacy_blind_tail_eifs=True) == [(0, False)] * 2, (
        "꼬리 없이 자기 송신 안에서 끝난 프레임은 BUG-14 경로가 폐기한다"
    )
    assert run(legacy_self_eifs=True, legacy_blind_tail_eifs=True) == [(1, True)] * 2


# ======================================================================
# precise (_track_sinr)
# ======================================================================
def test_precise_phy_ds_cts_senders_do_not_self_inflict_eifs():
    """precise의 no-restart 경로도 같다 — 고정된 프레임이 자기 송신 구간에만
    존재했다면 PHY-RXSTART가 없었던 것이다."""
    n = 3  # AP + STA 2대. 전 링크 손실 0 -> 전원 상호 가청.
    sim = Simulator(SimConfig(
        sim_time=1, seed=11, phy_model=PhyModel.PRECISE,
        bss=[BssConfig(num_sta=2, num_vo=2, num_pedca=2,
                       edca=EdcaConfig(), pedca=PedcaConfig(),
                       traffic=TrafficConfig())],
        topology=TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
    ))
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    sta1._emit(_ds_cts(sta1.id), ch)
    sta2._emit(_ds_cts(sta2.id), ch)
    _drive([ap, sta1, sta2], ch, 200)

    for sender in (sta1, sta2):
        assert sender.medium.use_eifs is False
        assert sender.rx_corrupted == 0
    assert ap.nav_until == 44 + 81


# ======================================================================
# 기록 (trace.py)
# ======================================================================
def test_never_heard_frame_leaves_no_reception_record():
    """수신한 적이 없으므로 ReceptionRecord도 남지 않는다.

    (`tests/test_trace.py::test_reception_counts_match_the_station_counters`가
    거는 불변 — 기록 수 == rx_decoded/rx_corrupted 합 — 도 함께 지켜진다.)
    """
    sim = _sim(trace=TraceConfig(frames=True, receptions=True))
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    f1 = sta1._emit(_ds_cts(sta1.id), ch)
    f2 = sta2._emit(_ds_cts(sta2.id), ch)
    _drive([ap, sta1, sta2], ch, 200)

    ds_ids = {f1.frame_id, f2.frame_id}
    records = [r for r in sim.trace.receptions if r.frame_id in ds_ids]
    assert [r.receiver for r in records] == [ap.id], "송신자 쪽 수신 기록이 남았다"
    assert records[0].decoded is True


# ======================================================================
# 실제 실행 — 수정이 통계에 실제로 반영되는가
# ======================================================================
def test_full_run_records_fewer_corrupted_receptions_than_legacy():
    """기본 설정 실행에서 '수신한 적 없는 프레임'이 손상 수신에서 빠진다.

    호환 플래그 실행과 대조해 차이가 실재함을 못박는다 (지문이 바뀌므로
    절대값은 고정하지 않는다).

    **BUG-16으로 대조군을 바꿨다.** ideal/simple에서는 `legacy_self_eifs` 하나가
    이제 **무효**다 — 블라인드 프레임에 pending이 없으므로 `heard=False`인 pending이
    구조적으로 생기지 않는다(모듈 독스트링의 증명). 따라서 과거 동작과의 차이는
    `legacy_blind_tail_eifs`가 만든다. 두 플래그를 함께 켠 것이 BUG-14 이전 동작이다.
    """
    def total_corrupted(**kw):
        res = Simulator(SimConfig(sim_time=150_000, seed=7, **kw)).run()
        return sum(s.rx_corrupted for s in res.sta_stats)

    fixed = total_corrupted()
    assert fixed == total_corrupted(phy=PhyConfig(legacy_self_eifs=True)), (
        "ideal에서 legacy_self_eifs 하나가 아직 무언가를 바꾼다"
    )
    head = total_corrupted(phy=PhyConfig(legacy_blind_tail_eifs=True))
    pre_bug14 = total_corrupted(phy=PhyConfig(legacy_self_eifs=True,
                                             legacy_blind_tail_eifs=True))
    assert fixed < head < pre_bug14


# ======================================================================
# 적대적 검증 — `heard`의 경계와 순서 (2026-09-21)
#
# 아래는 수정을 깨뜨리려 한 시도들이다. 전부 현재 동작을 **고정**하는 테스트이고,
# 판단(정당한 선택인가 / 잔여 결함인가)은 각 독스트링에 적어 둔다.
# ======================================================================
def _drive_with_responses(stations, channel, until: int) -> None:
    """`_drive`에 SIFS 예약 응답 전송(`_flush_scheduled_responses`)까지 더한 것.

    `STA.update`의 순서(수신 -> 응답 전송 -> 매체 갱신)를 그대로 재현한다.
    경쟁(`_channel_access`)만 돌리지 않는다.
    """
    for t in range(0, until):
        for sta in stations:
            sta._receive(t, channel)
            if sta._scheduled_responses:
                sta._flush_scheduled_responses(t, channel)
            sta.medium.update(t, sta._medium_busy(t, channel))
        channel.prune(t)


def test_a_pending_born_in_the_tick_the_tx_starts_counts_as_heard():
    """송신을 시작하는 **바로 그 틱**에 태어난 pending은 `heard=True`가 된다.

    `STA.update`는 `_receive` -> `_emit`(응답/경쟁) 순서이므로, 틱 t에 송신을
    시작하는 STA의 `_receive(t)`는 아직 **갱신 전** `_tx_busy_until`을 본다
    (`receiver_open = True`). 프레임 시작 + aRxPHYStartDelay(24 us)가 정확히 t면
    그 틱에 pending이 태어나 곧바로 heard로 찍히고, 이후 프레임이 자기 송신
    구간 안에서 끝나도 EIFS를 받는다.

    **판단: 낙관적이지만 무해하고, 스케줄러에서 도달 불가능하다.** 물리적으로도
    PHY-RXSTART.indication이 t에 나고 PHY-TXSTART가 t에 나는 동시 사건이라
    '수신을 시작했다'로 보는 쪽이 보수적이다. 도달 불가능성은
    `test_no_real_run_emits_while_a_heard_reception_is_in_progress`가 실측한다
    (그쪽 독스트링에 증명이 있다: pending은 non-HT 20 us(옛 24), 응답은 SIFS 16 us(옛 13) — 여전히 pending이 늦다).
    """
    sim = _sim()
    ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    # RTS는 non-HT — 수신 시작 지연은 받는 형식의 값(Table 17-25, 20 µs; 결정 127 D1, 132).
    rx_delay = sim.cfg.timing.non_ht_rx_phy_start_delay
    sta2._emit(Frame(kind=FrameKind.RTS, tx=sta2.id, rx=ap.id,
                     start_time=0, end_time=40, duration=200), ch)
    for t in range(0, rx_delay):
        sta1._receive(t, ch)
        sta1.medium.update(t, sta1._medium_busy(t, ch))
    assert not sta1._pending_rx, "aRxPHYStartDelay 전에는 pending이 없다"

    sta1._receive(rx_delay, ch)          # 여기서 pending이 태어난다
    assert [p.heard for p in sta1._pending_rx.values()] == [True]
    # 같은 틱에 송신을 시작한다 — 프레임은 이 송신 안에서 끝난다(40 < 100).
    sta1._emit(Frame(kind=FrameKind.RTS, tx=sta1.id, rx=ap.id,
                     start_time=rx_delay, end_time=100), ch)
    sta1.medium.update(rx_delay, sta1._medium_busy(rx_delay, ch))
    _drive([sta1], ch, 140)

    assert sta1.rx_corrupted == 1, "heard=True면 기존대로 손상 수신이다"
    assert sta1.medium.use_eifs is True


def test_the_boundary_is_now_the_start_of_the_frame_not_the_length_of_its_tail():
    """**BUG-16으로 경계의 의미가 바뀌었다** — 꼬리 길이가 아니라 pending 생성이다.

    BUG-14에서는 경계가 "꼬리가 1 us라도 자기 송신보다 길면 EIFS"였다. 그 경계는
    `aRxTxTurnaroundTime`(4 us)을 `_tx_busy_until`에 넣지 않는 V2 구현에서 PHY가
    아직 RX로 전환하지도 못한 구간을 '들었다'고 계산하는 문제(GUIDE §9)를 안고
    있었다. BUG-16 이후 꼬리 길이는 **아무 역할도 하지 않는다** — 프리앰블이
    묻혔으면 꼬리가 얼마든 보이지 않는다. 대신 남는 경계는 프레임의 **시작**이다:
    자기 송신이 끝나는 틱(=44)에 시작한 프레임은 프리앰블이 온전하므로 정상 수신이고,
    그 1 us 전에 시작했으면 블라인드다 (`_preamble_overlaps_own_tx`의 반구간 규약).

    아래 두 축을 한 시나리오에서 함께 흔든다 — 자기 송신 [0,44)에 대해
    (a) 같은 틱에 시작한 프레임의 꼬리 길이, (b) 상대 프레임의 시작 시각.
    """
    def run(start: int, end: int) -> tuple[int, int, bool]:
        sim = _sim()
        ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
        ch = sim.channel
        sta1._emit(_ds_cts(sta1.id), ch)                       # 자기 송신 [0, 44)
        sta2._emit(Frame(kind=FrameKind.RTS, tx=sta2.id, rx=ap.id,
                         start_time=start, end_time=end, duration=200), ch)
        _drive([sta1], ch, 400)
        return sta1.rx_decoded, sta1.rx_corrupted, sta1.medium.use_eifs

    # (a) 꼬리 길이는 무관하다 — 같은 틱에 시작했으면 전부 보이지 않는다.
    for tail in (0, 1, 8, 200):
        assert run(0, 44 + tail) == (0, 0, False), f"꼬리 {tail} us가 EIFS를 만들었다"

    # (b) 시작 시각이 경계다. 43에 시작하면 프리앰블 [43,67)의 1 us가 묻힌다.
    assert run(43, 143) == (0, 0, False), "프리앰블 1 us가 묻혔는데 수신했다"
    assert run(44, 144) == (1, 0, False), "송신 종료 틱에 시작한 프레임은 온전하다"


def test_no_real_run_emits_while_a_heard_reception_is_in_progress(monkeypatch):
    """ideal/simple에서는 'heard 수신 중 송신' 경로가 **존재하지 않는다**.

    증명: pending이 있으려면 프레임이 aRxPHYStartDelay(24 us) 이상 공중에 있어야
    하고, 그러면 `_phy_busy`(aCCATime 4 us 뒤부터 busy)가 반드시 참이라
    `_channel_access`는 전송하지 않는다. 남은 전송 경로는 응답(SIFS 13 us)과
    TXOP 후속 교환(SIFS)뿐이고, 13 < 24이므로 방금 복조한 프레임이 끝난 뒤
    13 us 안에 새 pending이 태어날 수 없다. 24 us 전에 시작한 프레임이 있었다면
    그 프레임이 복조 대상 프레임을 깨뜨려(overlap) 응답 자체가 없다.

    그래서 `heard=True` pending은 송신 순간에 존재할 수 없고, 수정의
    "송신 중 손상 표시 == 미수신"이라는 등식이 ideal/simple에서 정확히 성립한다.
    hidden node를 켜도 같다 — 안 들리는 STA는 pending을 만들지 못한다.

    (precise는 예외다 — `test_precise_can_lock_a_frame_mid_air_and_then_transmit_over_it`)
    """
    t = TimingConfig()
    assert t.rx_phy_start_delay > t.sifs_time, "증명의 전제"

    hits: list[tuple] = []
    emits = 0
    original = STA._emit

    def spy(self, frame, channel):
        nonlocal emits
        emits += 1
        now = frame.start_time
        for p in self._pending_rx.values():
            if p.heard and p.frame.start_time <= now < p.frame.end_time:
                hits.append((self.id, now, frame.kind.value, p.frame.kind.value))
        return original(self, frame, channel)

    monkeypatch.setattr(STA, "_emit", spy)
    for num_hidden in (0, 4):
        cfg = SimConfig(sim_time=100_000, seed=3, num_sta=10, num_vo=4,
                        num_pedca=2, num_hidden=num_hidden)
        cfg.pedca = paper_compat_pedca()     # DS-CTS가 자주 나가는 설정
        Simulator(cfg).run()
    assert emits > 100, "감시 훅이 붙지 않았다 (테스트가 공허하게 통과)"
    assert hits == [], f"heard 수신 중 송신이 일어났다: {hits[:3]}"


def test_precise_can_lock_a_frame_mid_air_and_then_transmit_over_it():
    """precise의 no-restart는 **프리앰블 없이 중간부터** 프레임을 고정할 수 있다.

    STA1이 AP의 RTS를 복조하는 동안 약한 간섭 프레임 G가 공중에 있다(capture로
    RTS는 살아남는다). RTS가 끝나 pending이 비면 precise는 다음 틱에 G를
    **이미 진행 중인 상태로** 고정하고, 수신기가 열려 있으므로 `heard=True`가
    된다. 그 뒤 STA1이 SIFS 후 CTS를 보내면 G는 자기 송신으로 손상 표시되고,
    G가 CTS보다 먼저 끝나므로 **heard=True인 채 EIFS**가 된다.

    **판단: 수정 전과 동일한 동작이므로 회귀가 아니다.** 다만 BUG-14 수정의
    근거("PHY-RXSTART가 없었으므로 EIFS가 아니다")와 precise의 중간 고정
    ("프리앰블을 못 들었어도 수신으로 센다")이 서로 어긋난다는 점은 남는다 —
    GUIDE §9의 no-restart 항목에 속하는 기존 모델 선택이다.
    """
    n = 3
    loss = [[0.0] * n for _ in range(n)]
    loss[0][2] = loss[2][0] = 40.0     # 간섭원(STA2)은 40 dB 약하다
    loss[1][2] = loss[2][1] = 40.0
    results = {}
    for legacy in (False, True):
        sim = Simulator(SimConfig(
            sim_time=1, seed=11, phy_model=PhyModel.PRECISE,
            phy=PhyConfig(legacy_self_eifs=legacy),
            bss=[BssConfig(num_sta=2, num_vo=2, num_pedca=0,
                           edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
                           traffic=TrafficConfig())],
            topology=TopologyConfig(path_loss=MatrixPathLoss(loss)),
        ))
        ap, sta1, sta2 = sim.stations[0], sim.stations[1], sim.stations[2]
        ch = sim.channel
        ap._emit(Frame(kind=FrameKind.RTS, tx=ap.id, rx=sta1.id, start_time=0,
                       end_time=52, duration=200, solicits=FrameKind.CTS), ch)
        sta2._emit(Frame(kind=FrameKind.DATA, tx=sta2.id, rx=ap.id,
                         start_time=30, end_time=100), ch)
        _drive_with_responses([sta1], ch, 200)
        results[legacy] = (sta1.rx_decoded, sta1.rx_corrupted, sta1.medium.use_eifs)

    assert results[False] == (1, 1, True), (
        "중간부터 고정한 프레임은 heard=True이므로 기존대로 EIFS다"
    )
    assert results[True] == results[False], "이 경로는 호환 플래그와 무관하다"


def test_precise_creates_no_pending_for_frames_buried_in_own_tx():
    """자기 송신에 프리앰블이 묻힌 프레임은 pending이 **하나도** 생기지 않는다.

    자기 송신 [0, 300) 안에서 두 프레임이 지나간다. F1은 송신 안에서 끝나고,
    F2는 송신보다 길게 이어진다. 프리앰블은 둘 다 묻혔다(F1 [10,34), F2 [70,94)
    ⊂ [0,300)).

    **BUG-15 -> BUG-16으로 두 번 고친 단언이다.** 원래(BUG-14 시절)는 "pending이
    중간에 풀렸다가 재획득되지 않는다"를 객체 동일성으로 확인하는 테스트였다
    (재획득되면 `heard`가 초기화되어 EIFS 판정이 흔들린다). BUG-15가 두 프레임을
    잠금에서 빼면서 F2만 `blind=True` pending으로 남았고, BUG-16이 그 등록까지
    없앴다 — 이제 확인할 것은 **`_pending_rx`가 끝까지 비어 있다**는 것이다.
    (`heard` 재획득 불변은 잠금이 실제로 생기는 장면인
     `tests/test_preamble_blind_lock.py::test_the_lock_is_the_earliest_non_blind_frame`
     쪽에서 계속 확인된다.)
    """
    n = 4
    sim = Simulator(SimConfig(
        sim_time=1, seed=11, phy_model=PhyModel.PRECISE,
        bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=0, edca=EdcaConfig(),
                       pedca=PedcaConfig(enabled=False), traffic=TrafficConfig())],
        topology=TopologyConfig(path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
    ))
    ap, me, c, d = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    me._emit(Frame(kind=FrameKind.DATA, tx=me.id, rx=ap.id,
                   start_time=0, end_time=300), ch)
    f1 = c._emit(Frame(kind=FrameKind.RTS, tx=c.id, rx=ap.id,
                       start_time=10, end_time=62, duration=200), ch)
    f2 = d._emit(Frame(kind=FrameKind.RTS, tx=d.id, rx=ap.id,
                       start_time=70, end_time=340, duration=200), ch)

    # id()를 키로 쓰되 객체 참조를 함께 들고 있는다 — 참조가 없으면 GC가 id를
    # 재사용해 서로 다른 pending이 하나로 보일 수 있다.
    seen: dict[int, tuple[object, list[int]]] = {}
    for t in range(0, 400):
        me._receive(t, ch)
        me.medium.update(t, me._medium_busy(t, ch))
        for p in me._pending_rx.values():
            seen.setdefault(id(p), (p, []))[1].append(t)
        ch.prune(t)

    assert seen == {}, f"블라인드 프레임에 pending이 생겼다: {len(seen)}개"
    assert me.rx_corrupted == 0, "보이지 않는 프레임이 손상 수신으로 집계됐다"
    assert me.rx_decoded == 0
    assert me.medium.use_eifs is False
    assert me.nav_until == 0
    assert f1.end_time < 300 < f2.end_time      # 전제 확인 (꼬리가 실재한다)


def test_multi_exchange_block_acks_survive_the_never_heard_discard():
    """다중 교환 TXOP의 BlockAck이 '못 들은 프레임'으로 폐기되지 않는다.

    SIFS 간격 동안 STA는 송신 중이 아니므로(`now >= _tx_busy_until`) 상대의 BA를
    정상 수신해야 한다. trace로 **BA의 수신자마다 기록이 있고 전부 복조됐는지**
    확인하고, 다중 교환이 실제로 일어났는지(2개 이상 교환한 TXOP)도 함께 본다.
    호환 플래그와 MAC 결과가 같아야 한다 — 이 경로는 수정과 무관하다.
    """
    lifetime = 20_000

    def run(legacy: bool):
        cfg = SimConfig(
            sim_time=60_000, num_sta=8, num_vo=8, num_pedca=2, seed=5,
            traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400,
                                  full_buffer_acs=("BE",)),
            edca=EdcaConfig(block_ack_acs=frozenset({"VO"}),
                            msdu_lifetime_us={"VO": lifetime},
                            multi_exchange=True),
            phy=PhyConfig(legacy_self_eifs=legacy),
            trace=TraceConfig(frames=True, receptions=True),
        )
        sim = Simulator(cfg)
        res = sim.run()
        recs = {(r.frame_id, r.receiver): r for r in sim.trace.receptions}
        # 실행 끝(60 ms)을 넘겨 끝나는 BA는 수신 판정 전에 실행이 멈춘다 — 빼고 본다
        # (표준 타이밍에서 마지막 BA가 [59,975, 60,035)에 걸린다).
        ba = [f for f in sim.trace.frames
              if f.kind == "blockack" and f.end_time <= cfg.sim_time]
        assert ba, "BlockAck이 아예 없다 — 설정이 잘못됐다"
        for f in ba:
            rec = recs.get((f.frame_id, f.rx))
            assert rec is not None, f"BA {f.frame_id}의 수신 기록이 없다"
            assert rec.decoded, f"BA {f.frame_id}가 복조 실패로 기록됐다"
        multi = sum(1 for s in sim.non_ap_stations for e in s.txop_exchanges if e > 1)
        assert multi > 0, "다중 교환이 일어나지 않았다"
        return res.mean_latency("VO"), multi, len(ba)

    assert run(False) == run(True), "BA 경로의 MAC 결과는 플래그와 무관해야 한다"


def test_ds_cts_senders_regain_the_slots_inside_their_own_protection_window():
    """수정의 실효: DS-CTS 송신자가 **자기가 예약한 구간 안에서** 경쟁할 수 있다.

    두 P-EDCA STA가 같은 슬롯에서 DS-CTS를 쏘고 short contention에 들어간다.
    DS-CTS의 Duration이 보호하는 구간(`ds_end + ds_duration`) 안에 슬롯 경계가
    몇 개 있는지를 센다.

    - 수정 후: use_eifs=False -> IFS = AIFSN(2)*9 + SIFS = 34 -> 경계 4개 (78, 87, 96, 105)
    - 수정 전: use_eifs=True  -> IFS = 34 + 60 = 94 -> 보호 구간 안에 **0개**
      (첫 경계가 44+94 = 138 > 107)
    (표준 타이밍 S 16, EIFS AckTxTime 44 — 2026-11-23. 옛 타이밍에서는 31 / 76이었다.)

    **BUG-16으로 대조군의 플래그가 둘이 됐다** — `legacy_self_eifs` 하나로는 이제
    pending이 없어 EIFS가 복원되지 않는다 (모듈 독스트링 참조).

    즉 버그는 P-EDCA의 보호 구간 설계를 통째로 무효화했다. `_enter_short_contention`
    이 `use_eifs=False`를 강제하는데도 버그가 물린 이유가 여기서 보인다 —
    그 강제는 DS-CTS **전송 시각**의 것이고, DS-CTS가 끝나는 순간의
    busy -> idle 전이에서 `MediumView.update`가 `use_eifs = last_rx_error`로
    다시 덮어쓴다 (edcaf.py). 수정은 그 `last_rx_error`를 세우지 않게 한다.

    받는 쪽(BUG-10 경로)도 함께 본다 — 이 장면은 `paper_compat_pedca()`라 DS-CTS 합류 호환 플래그
    (`legacy_ds_cts_join`, 결정 134 — 재현 전용)가 켜져 있어, 합류 조건을 만족하는 P-EDCA STA는 NAV 대신
    short contention에 합류한다. 표준 경로(기본: 받은 P-EDCA STA도 NAV)는 tests/test_ds_cts_join.py.
    그 밖의 STA와 AP는 DS-CTS를 복조해 NAV를 건다.
    """
    def run(legacy: bool):
        cfg = SimConfig(sim_time=1, seed=11, num_sta=10, num_vo=4, num_pedca=3,
                        phy=PhyConfig(legacy_self_eifs=legacy,
                                      legacy_blind_tail_eifs=legacy))
        cfg.pedca = paper_compat_pedca()
        sim = Simulator(cfg)
        ap, s1, s2, joiner = (sim.stations[0], sim.stations[1], sim.stations[2],
                              sim.stations[3])
        listener = sim.stations[5]           # P-EDCA가 아닌 STA
        ch = sim.channel
        for s in (s1, s2, joiner):
            s.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=s.id, rx=ap.id,
                                         start_time=0, end_time=0, ac="VO"))
        for s in (s1, s2):
            s._transmit_ds_cts(0, ch)
        _drive([ap, s1, s2, joiner, listener], ch, 200)

        t = sim.cfg.timing
        ds_end = s1.pedca_params.ds_cts_time
        window_end = ds_end + s1.pedca_params.ds_duration
        slots = []
        for s in (s1, s2):
            ifs = s.edcafs["VO"].ifs(t, s.medium.use_eifs)
            slots.append([x for x in range(ds_end, window_end + 1)
                          if s.medium.is_slot_boundary(x, ifs, t.slot_time)])
        return slots, joiner, listener, ap, window_end

    slots, joiner, listener, ap, window_end = run(legacy=False)
    assert slots == [[78, 87, 96, 105]] * 2, f"보호 구간 안의 슬롯: {slots}"
    # 받는 쪽은 그대로다.
    assert joiner.pedca.contending is True, "합류 조건을 만족한 P-EDCA STA가 합류하지 않았다"
    assert joiner.pedca_params.legacy_ds_cts_join is True  # 재현 경로라 합류한다(결정 134)
    assert joiner.nav_until == 0, "합류자는 NAV를 걸지 않는다 (옛 모델링 가정)"
    assert listener.nav_until == window_end and ap.nav_until == window_end
    assert listener.medium.use_eifs is False

    legacy_slots, *_ = run(legacy=True)
    assert legacy_slots == [[], []], (
        f"수정 전에는 보호 구간 안에 슬롯 경계가 없었다: {legacy_slots}"
    )


@pytest.mark.parametrize("legacy", [False, True])
def test_trace_reception_counts_hold_with_many_simultaneous_ds_cts(legacy):
    """`test_trace.py::test_reception_counts_match_the_station_counters`의 불변식이
    동시 DS-CTS가 쏟아지는 설정에서도 성립한다.

    P-EDCA STA를 6대로 늘려 동시 DS-CTS(= 자기 송신 중 겹침)를 최대로 만든다.
    폐기 경로가 `rx_corrupted`와 `ReceptionRecord`를 **함께** 건너뛰므로 불변식이
    유지되어야 한다 (한쪽만 건너뛰면 여기서 깨진다).
    """
    cfg = SimConfig(sim_time=150_000, seed=4, num_sta=10, num_vo=8, num_pedca=6,
                    phy=PhyConfig(legacy_self_eifs=legacy),
                    trace=TraceConfig(frames=True, receptions=True))
    cfg.pedca = paper_compat_pedca()
    sim = Simulator(cfg)
    sim.run()
    assert any(f.kind == "ds_cts" for f in sim.trace.frames), "DS-CTS가 없다"
    decoded = sum(1 for r in sim.trace.receptions if r.decoded)
    corrupted = sum(1 for r in sim.trace.receptions if not r.decoded)
    assert decoded == sum(s.rx_decoded for s in sim.stations)
    assert corrupted == sum(s.rx_corrupted for s in sim.stations)
