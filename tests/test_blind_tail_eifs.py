"""BUG-16 — 프리앰블이 자기 송신에 묻힌 프레임은 이 STA의 수신기에 **보이지 않는다**.

IEEE P802.11REVmf/D2.1 §10.3.2.3.7 ¶0:

    A DCF shall use EIFS before transmission, when it determines that the medium
    is idle immediately following reception of a PPDU for which the
    PHY-RXEND.indication primitive contained an error or a frame for which the
    FCS value was not correct.

EIFS의 전제는 **PHY-RXEND(RXERROR) 또는 FCS 오류**, 즉 수신이다. 프리앰블
(L-STF/L-LTF/L-SIG) 구간이 자기 송신과 겹친 PPDU에는 PHY-RXSTART.indication이
없었으므로 PHY-RXEND도 없다 — 꼬리가 송신 종료 후까지 공중에 남아도 PHY가 올리는
것은 CCA busy/idle뿐이다. 따라서 그 프레임에는 `PendingRx`를 만들지 않는다:
`rx_corrupted`·`ReceptionRecord`·`last_rx_error`(EIFS)·복조·NAV **전부 없다**.
에너지는 그대로 센다 — CCA(`_phy_busy`)와, precise에서는 잠금의 간섭으로.

**세 모델 공통 규칙이다.** 판정은 BUG-15가 도입한 `_preamble_overlaps_own_tx` 하나이고
경계도 같다 — 자기 송신이 끝나는 틱에 시작한 프레임은 묻히지 않았다.

BUG-14와 BUG-15의 완결이다:
  - BUG-14는 "자기 송신 안에서만 존재한 프레임"을 조용히 버렸지만 **꼬리를 들은
    경우는 오류 수신으로 남겼다**(`PendingRx.heard`). BUG-16이 그 예외를 없앤다.
  - BUG-15는 precise가 그런 프레임을 잠그지 않게 했지만, 세 모델 동등성을 위해
    `blind=True` 손상 pending으로 **등록**했다. BUG-16이 그 등록을 없앤다.
  - `heard` 규칙 자체는 남는다 — 프리앰블이 온전해서 수신이 **실제로 시작된** 뒤에
    자기 송신이 그 위를 덮은 경우(진행 중 수신 위로 나가는 SIFS 응답)는 여전히
    오류 수신 + EIFS다. 수신기가 먼저 열렸기 때문이다.

호환 플래그 `PhyConfig.legacy_blind_tail_eifs=True`가 수정 이전(V2 2026-09-22 이전)
동작을 세 모델 모두에서 복원한다. V2 이력 비교 전용이고 표준 근거는 없다.

형제 파일: `tests/test_self_tx_eifs.py`(BUG-14), `tests/test_preamble_blind_lock.py`(BUG-15).
"""

from __future__ import annotations

import functools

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
    TimingConfig,
    TrafficConfig,
    apply_paper_timing,
    paper_timing,
)
from pedca_sim.frames import BROADCAST, Frame, FrameKind, PpduFormat
from pedca_sim.placement import FixedStations, SingleSite
from pedca_sim.topology import MatrixPathLoss, Position, TGaxEnterprise

MODELS = [PhyModel.IDEAL, PhyModel.SIMPLE, PhyModel.PRECISE]
IDS = ["ideal", "simple", "precise"]

A_TX_END = 52          # A가 내보내는 RTS의 끝 (rts_time = 52)
#: 장면의 남의 프레임(`_tail_frame`)은 non-HT다(Frame 기본 형식). 수신 시작 지연은 받는 PPDU 형식의 값이라
#: non-HT는 20 µs(REVmf Table 17-25, `TimingConfig.non_ht_rx_phy_start_delay` — 결정 127 D1, 132; 2026-11-23 전에는
#: 형식 무관 24 µs였다). HE 24·UHR 40 µs 경계는 `test_the_boundary_follows_the_received_ppdu_format`.
RX_DELAY = 20


# ======================================================================
# 구동 도우미 — tests/test_self_tx_eifs.py · test_preamble_blind_lock.py 패턴
# ======================================================================
def _sim(model: PhyModel, num_sta: int = 3, trace: bool = True,
         **phy_kwargs) -> Simulator:
    """전 링크 손실 0 — 전원 상호 가청, SNR 99 dB.

    precise에서 SINR 판정이 개입하지 않으므로 "보이나 / 안 보이나"만 남는다.
    같은 장면을 세 모델에 그대로 먹일 수 있다.
    """
    n = num_sta + 1  # AP 포함
    return Simulator(SimConfig(
        sim_time=1, seed=11, phy_model=model, phy=PhyConfig(**phy_kwargs),
        bss=[BssConfig(num_sta=num_sta, num_vo=num_sta, num_pedca=0,
                       edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
                       traffic=TrafficConfig())],
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
        trace=TraceConfig(frames=True, receptions=True) if trace else TraceConfig(),
    ))


def _precise_geometry_sim(**phy_kwargs) -> Simulator:
    """`tests/test_preamble_blind_lock.py::_geometry_sim`의 배치.

    A(수신기) 기준으로 C는 멀고(30 m) D는 가깝다(2 m) — precise가 전력차로 capture를
    할 수 있는 유일한 구성이다. 여기서는 "블라인드 프레임이 잠금을 막지 않는다"를
    BUG-16 규칙에서 다시 확인하는 데 쓴다.
    """
    return Simulator(SimConfig(
        sim_time=1, seed=1, phy_model=PhyModel.PRECISE, phy=PhyConfig(**phy_kwargs),
        bss=[BssConfig(
            num_sta=4, num_vo=4, num_pedca=0,
            edca=EdcaConfig(), pedca=PedcaConfig(enabled=False),
            traffic=TrafficConfig(),
            placement=FixedStations(
                ap=Position(0.0, 0.0, 3.0),
                stations=(
                    Position(0.0, 0.0, 1.0),      # A — 송신 후 수신기
                    Position(-30.0, 0.0, 1.0),    # C — 먼 곳의 긴 DATA (블라인드)
                    Position(2.0, 0.0, 1.0),      # D — 가까운 ACK
                    Position(0.0, 6.0, 1.0),      # target — D의 ACK 수신 대상
                ),
            ),
        )],
        topology=TopologyConfig(site_layout=SingleSite(), path_loss=TGaxEnterprise()),
    ))


def _drive(stations, channel, until: int, watch=None) -> set[tuple]:
    """수신 추적 -> 매체 갱신 -> 만료 정리를 매 틱 돌린다 (경쟁·송신은 안 돌린다).

    `watch` STA의 `_pending_rx`에 **한 번이라도** 들어온 identity를 모아 돌려준다 —
    "pending이 생겼다가 사라졌다"를 놓치지 않기 위한 것이다 (pending은 태어난 틱에
    종료될 수 없으므로 틱 끝에서 보면 전부 걸린다).
    """
    seen: set[tuple] = set()
    for t in range(0, until):
        for sta in stations:
            sta._receive(t, channel)
            sta.medium.update(t, sta._medium_busy(t, channel))
        if watch is not None:
            seen.update(watch._pending_rx)
        channel.prune(t)
    return seen


def _rts(tx: int, rx: int, start: int = 0, end: int = A_TX_END) -> Frame:
    return Frame(kind=FrameKind.RTS, tx=tx, rx=rx,
                 start_time=start, end_time=end, duration=200)


def _tail_frame(tx: int, rx: int, start: int = 20, end: int = 300,
                ppdu_format: PpduFormat = PpduFormat.NON_HT) -> Frame:
    """자기 송신보다 길게 이어지는 남의 DATA. `duration`이 있으므로 복조되면 NAV다."""
    return Frame(kind=FrameKind.DATA, tx=tx, rx=rx,
                 start_time=start, end_time=end, duration=200, ppdu_format=ppdu_format)


# ======================================================================
# (a) 블라인드 프레임의 꼬리는 아무 흔적도 남기지 않는다
# ======================================================================
@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_blind_frame_tail_leaves_no_trace(model):
    """A의 송신 [0,52) 뒤로 이어지는 C의 프레임 [20,300)이 통계·기록·EIFS·NAV에서
    전부 빠진다. 세 모델 전부.

    C의 프리앰블 구간은 [20,44)로 A의 송신 안에 완전히 묻혔다. 꼬리 [52,300)은
    248 µs나 공중에 있고 `duration`도 실려 있으므로, 복조되거나 "오류 수신"으로
    세어졌다면 여기서 반드시 드러난다.
    """
    sim = _sim(model)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    f = ch.transmit(_tail_frame(c.id, ap.id))
    assert not f.eifs_exempt(), "EIFS 면제 프레임이면 이 테스트가 공허하다"
    assert f.start_time < A_TX_END < f.end_time, "전제: 프리앰블 묻힘 + 꼬리 존재"

    seen = _drive([a], ch, 400, watch=a)

    assert seen == set(), "블라인드 프레임의 pending이 생겼다"
    assert a.rx_corrupted == 0, "보이지 않는 프레임이 손상 수신으로 집계됐다"
    assert a.rx_decoded == 0
    assert a.medium.use_eifs is False, "PHY-RXEND가 없었는데 EIFS가 걸렸다"
    assert a.medium.last_rx_error is False
    assert a.nav_until == 0, "복조하지 않은 프레임의 Duration으로 NAV가 걸렸다"
    assert [r for r in sim.trace.receptions if r.receiver == a.id] == []


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_the_blind_energy_still_makes_the_medium_busy(model):
    """보이지 않는다는 것은 **수신 실패**가 아니라 **동기 실패**다 — CCA는 그대로다.

    BUG-16이 `_phy_busy`를 건드리지 않았음을 못박는다. 프레임이 공중에 있는 동안
    매체는 busy이고, 끝난 뒤에야 idle이 된다 (그래서 이 STA는 그 구간에 경쟁하지
    않는다). EIFS가 아니라 AIFS로 돌아오는 것이 BUG-16의 전부다.
    """
    sim = _sim(model, trace=False)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    ch.transmit(_tail_frame(c.id, ap.id))

    busy = []
    for t in range(0, 400):
        a._receive(t, ch)
        state = a._medium_busy(t, ch)
        a.medium.update(t, state)
        busy.append(state)
        ch.prune(t)

    cca = sim.cfg.timing.cca_time
    assert all(busy[:300]), "블라인드 프레임 구간이 idle로 보였다"
    assert not any(busy[300 + cca:]), "프레임이 끝났는데 busy가 남았다"
    assert a.medium.use_eifs is False


# ======================================================================
# (b) 호환 플래그 — 수정 이전의 오류 수신을 복원한다
# ======================================================================
@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_legacy_flag_restores_the_error_reception(model):
    """`legacy_blind_tail_eifs=True`면 (a)의 장면이 다시 오류 수신 1건 + EIFS다.

    precise에서는 SINR을 측정한 적이 없으므로 기록의 `sinr_db`가 None이다
    (BUG-15가 남긴 `PendingRx.blind`의 용도가 이제 이것뿐이다). NAV는 어느 모델에서도
    걸리지 않는다 — 복조는 예전에도 하지 않았다.
    """
    sim = _sim(model, legacy_blind_tail_eifs=True)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    ch.transmit(_tail_frame(c.id, ap.id))

    _drive([a], ch, 400)

    assert a.rx_corrupted == 1
    assert a.rx_decoded == 0
    assert a.medium.use_eifs is True
    assert a.nav_until == 0
    records = [r for r in sim.trace.receptions if r.receiver == a.id]
    assert [r.decoded for r in records] == [False]
    if model is PhyModel.PRECISE:
        assert [r.sinr_db for r in records] == [None]


# ======================================================================
# (c) 부분 매몰 — simple이 복조하던 마지막 구멍이 닫힌다
# ======================================================================
@pytest.mark.parametrize("model", [PhyModel.SIMPLE, PhyModel.PRECISE],
                         ids=["simple", "precise"])
@pytest.mark.parametrize("start,visible", [(40, False), (52, True)])
def test_partial_burial_is_invisible_in_simple_and_precise(model, start, visible):
    """자기 송신 종료 **직전** 24 µs에 시작한 프레임은 프리앰블이 일부만 묻힌다.

    start=40이면 프리앰블 [40,64) 중 [40,52)만 묻히고 t0=64는 송신 종료 뒤다.
    BUG-15까지 simple은 t0에 수신기가 열려 있다는 이유로 이것을 **정상 복조**해
    NAV까지 걸었다 (GUIDE §9 "부분 매몰 프리앰블 — simple의 잔여 구멍"). 물리적으로는
    프리앰블 일부가 없으면 AGC·시간/주파수 동기가 불가능하므로 복조할 수 없다.
    BUG-16이 `_track_overlap`에 같은 판정을 넣어 이 구멍을 닫았다.

    경계는 그대로다 — start=52(송신이 끝나는 그 틱)면 프리앰블이 온전하므로 복조다.
    `ideal`은 같은 `_track_overlap`을 쓰므로 판정이 동일하고, 실제 실행에서는 이
    부류가 구조적으로 나타나지 않는다(전원 상호 가청이면 자기 송신 중에 시작할 수
    있는 창은 aCCATime 4 µs뿐이다).
    """
    sim = _sim(model)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    f = ch.transmit(_tail_frame(c.id, ap.id, start=start, end=start + 100))
    assert (f.start_time < A_TX_END) is (not visible), "전제 확인"
    assert f.start_time + RX_DELAY > A_TX_END, "부분 매몰이 아니라 완전 매몰이다"

    _drive([a], ch, 400)

    assert a.rx_decoded == (1 if visible else 0)
    assert a.rx_corrupted == 0
    assert a.nav_until == (f.end_time + f.duration if visible else 0)
    assert a.medium.use_eifs is False


def test_precise_still_locks_a_later_frame_beside_a_blind_one():
    """블라인드 프레임이 잠금을 막지 않는다는 BUG-15의 성질은 그대로다.

    이제는 블라인드 pending조차 없으므로 더 단순하다 — C의 긴 DATA(블라인드)는
    `_pending_rx`에 흔적이 없고, D의 ACK만 잠겨 복조된다. C의 에너지는 SINR 루프의
    간섭으로 들어가지만 이 배치에서는 30 dB 차이라 ACK가 살아남는다.
    """
    sim = _precise_geometry_sim()
    ap, a, c, d, target = sim.stations[0:5]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    long_blind = ch.transmit(Frame(kind=FrameKind.DATA, tx=c.id, rx=ap.id,
                                   start_time=20, end_time=400))
    ack = Frame(kind=FrameKind.ACK, tx=d.id, rx=target.id, start_time=60,
                end_time=92, duration=200, ta_present=False)
    ch.transmit(ack)
    assert long_blind.start_time < A_TX_END <= ack.start_time

    seen = _drive([a], ch, 450, watch=a)

    assert seen == {ack.identity}, "블라인드 프레임의 pending이 생겼다"
    assert (a.rx_decoded, a.rx_corrupted) == (1, 0)
    assert a.nav_until == ack.end_time + ack.duration
    assert a.medium.use_eifs is False


# ======================================================================
# (d) DS-CTS 송신자 — 같은 슬롯 RTS의 꼬리로 EIFS를 받지 않는다
# ======================================================================
def test_ds_cts_sender_uses_aifs_after_a_same_slot_rts_tail():
    """BUG-16의 실효 경로. DS-CTS(44) vs 같은 슬롯 RTS(52) = 8 µs 꼬리.

    GUIDE §9가 기록한 실측 그대로다 — 검증 세트에서 DS-CTS의 55 %가 같은 틱 RTS와
    겹치고, 그 8 µs 꼬리가 BUG-14 이후에도 송신자에게 EIFS(+45 µs)를 물렸다.
    DS-CTS 송신자는 방금 자기가 예약한 보호 창 안에서 경쟁해야 하는데 EIFS는 그
    창의 앞 5슬롯을 지운다(BUG-14 항목의 구조 분석). BUG-16 이후 그 꼬리는 보이지
    않으므로 IFS가 AIFS로 남는다.

    (§37.2.2 ¶6의 "busy면 short contention 중단"은 별개 메커니즘이므로 여기서
     단언하지 않는다 — 이 테스트는 `use_eifs` 스냅샷만 본다.)
    """
    for legacy in (False, True):
        sim = _sim(PhyModel.IDEAL, legacy_blind_tail_eifs=legacy,
                   legacy_self_eifs=legacy)
        ap, s, r = sim.stations[0], sim.stations[1], sim.stations[2]
        ch = sim.channel
        s._emit(Frame(kind=FrameKind.DS_CTS, tx=s.id, rx=BROADCAST, start_time=0,
                      end_time=44, duration=81, ta_present=False), ch)
        ch.transmit(_rts(r.id, ap.id))          # [0, 52) — 같은 슬롯
        _drive([s], ch, 200)

        if legacy:
            assert s.medium.use_eifs is True, "대조군이 대조가 되지 않는다"
            assert s.rx_corrupted == 1
        else:
            assert s.medium.use_eifs is False, "8 µs 꼬리로 EIFS를 떠안았다"
            assert s.rx_corrupted == 0


# ======================================================================
# (e) 수신기가 먼저 열렸으면 여전히 EIFS다 — BUG-14의 `heard`는 산다
# ======================================================================
@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_receiver_opened_first_still_gets_eifs(model):
    """진행 중인 수신 위로 자기 송신을 내보내면 그 수신은 **오류 수신**이다.

    C의 프레임 [0,300)은 프리앰블 [0,24)이 온전하므로 t=24에 pending이 생기고
    곧바로 `heard=True`가 된다. A가 t=60에 CTS [60,104)를 쏘면 그 구간 동안 수신이
    깨지고(`corrupted=True`), 프레임이 끝날 때 `corrupted and heard` -> rx_corrupted +
    EIFS다. 수신기가 **먼저 열렸기** 때문이다 — PHY-RXSTART가 있었으므로
    PHY-RXEND(RXERROR)도 있다.

    BUG-16이 지운 것은 "PHY-RXSTART가 없었던 PPDU"뿐이고, `PendingRx.heard`
    규칙(BUG-14)은 이 경로에 그대로 남는다. 두 규칙의 경계가 여기다.
    """
    sim = _sim(model)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    f = ch.transmit(_tail_frame(c.id, ap.id, start=0, end=300))
    cts = Frame(kind=FrameKind.CTS, tx=a.id, rx=c.id, start_time=60,
                end_time=104, duration=0, ta_present=False)

    heard_before_tx = None
    for t in range(0, 400):
        a._receive(t, ch)
        if t == cts.start_time:
            heard_before_tx = [p.heard for p in a._pending_rx.values()]
            a._emit(cts, ch)
        a.medium.update(t, a._medium_busy(t, ch))
        ch.prune(t)

    assert heard_before_tx == [True], "자기 송신 전에 수신이 시작되지 않았다"
    assert a.rx_corrupted == 1, "먼저 열린 수신이 조용히 버려졌다"
    assert a.rx_decoded == 0
    assert a.medium.use_eifs is True
    assert a.nav_until == 0
    records = [r for r in sim.trace.receptions
               if r.receiver == a.id and r.frame_id == f.frame_id]
    assert [r.decoded for r in records] == [False]


# ======================================================================
# (f) / (g) 실제 실행 — 무엇이 바뀌고 무엇이 안 바뀌는가
# ======================================================================
def _fingerprint(res) -> list:
    return [
        [s.sta_id, s.latencies, s.dropped, s.pedca_txops, s.edca_txops,
         s.rx_decoded, s.rx_corrupted]
        for s in res.sta_stats
    ]


def _run(legacy: bool, paper: bool = False, **kw) -> list:
    cfg = SimConfig(sim_time=300_000, seed=3,
                    phy=PhyConfig(legacy_blind_tail_eifs=legacy), **kw)
    if paper:
        apply_paper_timing(cfg)
    return _fingerprint(Simulator(cfg).run())


def test_non_pedca_default_run_is_bit_identical():
    """P-EDCA를 끈 실행은 **per-STA 지문이 비트 동일**하다 — `rx_corrupted`까지.

    이유: 블라인드 프레임에 꼬리가 남으려면 자기 송신보다 **긴** 프레임이 같은 틱
    근처에 시작해야 한다. legacy EDCA 경로의 동시 전송은 같은 슬롯 경계에서 나간
    **같은 길이의 RTS**끼리이므로 꼬리가 0 µs이고, 그 프레임들은 BUG-14 경로가
    이미 조용히 버리고 있었다. 즉 BUG-16이 지울 대상이 없다.

    (BUG-14 때는 이 실행에서 `rx_corrupted`가 줄었다 — 그 수정이 지운 것이 바로
     "자기 송신 안에서 끝난 같은 길이 RTS"였다. BUG-16은 그 다음 층이다.)

    **옛 타이밍(재현 프리셋)에서의 성질이다.** 표준 타이밍(2026-11-23, 결정 126, 127, 132)에서는 EIFS
    격자(EIFS − DIFS = 60 = 6σ + 6)와 다른 격자(AIFS·CTSTimeout 끝 + AIFS)가 어긋나, CCA 지연(4 µs)보다
    작은 차이(실측 3 µs)로 시작한 RTS끼리 겹치는 일이 생긴다 — 52 µs RTS가 몇 µs 늦게 시작하면 그만큼
    꼬리가 남는다. 그래서 표준 타이밍에서는 이 비트 동일성이 성립하지 않는다
    (`test_standard_timing_misaligned_rts_leave_short_tails`).
    """
    off = PedcaConfig(enabled=False)
    assert _run(False, paper=True, pedca=off) == _run(True, paper=True, pedca=off)


def test_standard_timing_misaligned_rts_leave_short_tails():
    """표준 타이밍의 non-P-EDCA 실행: 플래그가 지문을 바꾼다 — 어긋난 격자의 RTS 꼬리가 실재한다.

    차이는 작다(오류 수신 몇 건). 방향만 고정하고 절대값은 고정하지 않는다.
    """
    off = PedcaConfig(enabled=False)
    fixed, legacy = _run(False, pedca=off), _run(True, pedca=off)
    assert fixed != legacy
    assert sum(r[-1] for r in legacy) - sum(r[-1] for r in fixed) > 0


def test_pedca_default_run_changes():
    """P-EDCA를 켠 실행은 지문이 **바뀐다** — DS-CTS 송신자의 EIFS가 사라진다.

    DS-CTS(44 µs)는 같은 슬롯 RTS(52 µs)보다 짧으므로 8 µs 꼬리가 남고, 그것이
    BUG-16이 지우는 유일한 실효 경로다((d) 참조). 지문이 바뀌므로 절대값은
    고정하지 않는다 — 방향과 재기준선은 docs/BUGS-FIXED.md가 기록한다.
    """
    assert _run(False) != _run(True)


# ======================================================================
# (h) 세 모델 동등성 — 규칙이 무손실 기준선을 깨지 않는다
# ======================================================================
@functools.lru_cache(maxsize=None)
def _zero_loss_fingerprints(legacy: bool) -> dict[str, tuple]:
    """경로손실 0 · 10 STA · 200 ms 실행을 세 모델로 돌린 per-STA 지문.

    `test_phy_precise.py::test_precise_matches_simple_without_path_loss`와 같은
    구성이다 (거기는 seed 1~3, 여기는 P-EDCA 기본 설정의 seed 3 하나).
    6번 실행하므로 캐시해서 두 테스트가 나눠 쓴다.

    **재현 프리셋(옛 타이밍)으로 돈다.** 이 동등성은 불변식이 아니라 seed 표본이다(GUIDE §9 잔여 ①:
    precise의 중간 잠금). 표준 타이밍(2026-11-23)에서는 궤적이 바뀌어 seed 3에서 precise가 갈라진다
    — 같은 슬롯의 DS-CTS가 끝난 뒤 RTS 본체를 중간부터 잠가 복조하는 그 기전이다(2026-11-23 확인).
    BUG-16 규칙의 세 모델 동시 적용을 확인하는 이 시험의 목적은 옛 타이밍 궤적으로 충분하다.
    """
    n = 11
    base = dict(
        sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=3,
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
        phy=PhyConfig(legacy_blind_tail_eifs=legacy),
    )
    return {
        name: tuple(tuple(map(str, row)) for row in _fingerprint(
            Simulator(apply_paper_timing(SimConfig(phy_model=model, **base))).run()))
        for name, model in zip(IDS, MODELS)
    }


def _mac_only(prints: tuple) -> tuple:
    """모델 간 비교 대상 — `rx_corrupted`(마지막 열)를 뺀다.

    `precise`는 no-restart 고정 때문에 같은 물리 사건에 손상 집계가 **원래부터**
    적다 (`test_phy_precise.py::test_no_restart_means_fewer_counted_corruptions`:
    겹친 프레임 중 하나만 잠그므로 나머지는 세어지지 않는다). 기존 동등성 테스트의
    `behaviour()`도 같은 이유로 수신 집계를 지문에서 뺀다. 동등해야 하는 것은 MAC이
    실제로 보는 결과다 — 지연·폐기·TXOP 수·복조 수.
    """
    return tuple(row[:-1] for row in prints)


@pytest.mark.parametrize("legacy", [False, True], ids=["b16", "b16-legacy"])
def test_three_models_still_agree_without_path_loss(legacy):
    """경로손실 0에서 ideal == simple == precise. 플래그 양쪽에서.

    `tests/test_phy_precise.py::test_precise_matches_simple_without_path_loss`와
    `tests/test_ampdu.py::test_all_three_models_agree_with_ba_on_at_the_paper_load`가
    거는 기준선을 BUG-16 규칙에서 다시 확인한다. 규칙을 세 모델에 **동시에** 넣었기
    때문에 성립한다 — `_track_overlap`만 고치면 precise가, `_track_sinr`만 고치면
    ideal/simple이 갈라진다.

    이 구성에서 규칙이 실제로 발동하는지는 `test_the_rule_fires_in_the_zero_loss_baseline`
    이 따로 확인한다 (블라인드 프레임이 0건이면 이 동등성 테스트가 공허하다).
    """
    prints = _zero_loss_fingerprints(legacy)
    assert prints["simple"] == prints["ideal"], "simple은 rx_corrupted까지 같아야 한다"
    assert _mac_only(prints["precise"]) == _mac_only(prints["ideal"])


def test_the_rule_fires_in_the_zero_loss_baseline():
    """위 동등성 테스트가 공허하지 않음을 못박는다 — 플래그가 지문을 바꾼다.

    바뀐다는 것은 그 구성에 "꼬리를 들었던 블라인드 프레임"이 실재했다는 뜻이다.
    (무손실 + P-EDCA 2대 -> DS-CTS 44 µs vs 같은 슬롯 RTS 52 µs의 8 µs 꼬리.)
    """
    fixed, legacy = _zero_loss_fingerprints(False), _zero_loss_fingerprints(True)
    for model in IDS:
        assert fixed[model] != legacy[model], f"{model}: 규칙이 발동하지 않았다"


# ======================================================================
# 적대적 검증 (2026-09-22) — 아래는 BUG-16 수정을 깨뜨리려 한 시도들이다.
# 전부 **현재 동작을 고정**하는 테스트이고, 판단(의도된 경계인가 / 실제 결함인가)은
# 각 독스트링에 적어 둔다.
# ======================================================================
FRAME_START, FRAME_END = 100, 400   # 남의 300 µs 프레임
OWN_LEN = 52                        # 자기 RTS 길이

#: 자기 송신 시작 시각을 프레임 시작 기준 오프셋으로 준 것. 규칙("프리앰블 구간
#: `[start, start+RX_DELAY)`와 겹치면 보이지 않는다")의 경계가 정확히 +RX_DELAY(non-HT 20)에 있는지 본다.
#: 자기 송신 구간은 `[start+off, start+off+52)`이므로 off <= -33이면 프리앰블이
#: **일부만** 묻히고(부분 매몰), -32..19이면 t0가 송신 안에 들어간다(완전 매몰).
#: (2026-11-23 전 24 µs 일괄일 때는 -30/23/24였다 — 형식별 지연, 결정 127 D1, 132.)
PARTIAL_OFFSET = -33
BLIND_OFFSETS = [PARTIAL_OFFSET, -1, 0, 1, 10, RX_DELAY - 1]
VISIBLE_OFFSETS = [RX_DELAY, RX_DELAY + 1, 40]


def _offset_outcome(model: PhyModel, offset: int, ppdu_format: PpduFormat = PpduFormat.NON_HT,
                    **phy_kwargs) -> tuple:
    """A가 `FRAME_START + offset`에 52 µs를 송신하는 동안 C의 300 µs 프레임이 온다.

    틱 안의 순서는 `STA.update`와 같다 — 수신 -> 송신 -> 매체 갱신. 그래서 자기
    송신이 시작하는 **그 틱**에는 아직 `_tx_intervals`에 그 구간이 없다(같은 틱의
    `_receive`가 먼저 돈다). 경계 +24가 "보인다"로 갈리는 이유가 이것이다.
    """
    sim = _sim(model, **phy_kwargs)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    ch.transmit(_tail_frame(c.id, ap.id, start=FRAME_START, end=FRAME_END, ppdu_format=ppdu_format))
    own = FRAME_START + offset
    seen: set[tuple] = set()
    for t in range(0, 600):
        a._receive(t, ch)
        if t == own:
            a._emit(_rts(a.id, ap.id, start=own, end=own + OWN_LEN), ch)
        a.medium.update(t, a._medium_busy(t, ch))
        seen.update(a._pending_rx)
        ch.prune(t)
    return (len(seen), a.rx_corrupted, a.rx_decoded, a.nav_until,
            a.medium.use_eifs,
            [r.decoded for r in sim.trace.receptions if r.receiver == a.id])


@pytest.mark.parametrize("offset", BLIND_OFFSETS + VISIBLE_OFFSETS)
def test_the_boundary_is_exactly_the_preamble_window(offset):
    """경계는 정확히 "자기 송신이 `[start, start+20)`(non-HT)과 겹치는가"다. **세 모델 일치.**

    자기 송신 시작이 프레임 시작 +19까지면 프리앰블 구간과 겹치므로 보이지 않고,
    +20(= t0, PHY-RXSTART 시각)부터는 프리앰블이 온전하므로 수신이 시작된 뒤에
    자기 송신이 그 위를 덮는 것이다 -> BUG-14의 `heard` 경로로 **오류 수신 + EIFS**.
    반구간 규약이다: `s < t0 and start < e`.

    `offset=-33`은 자기 송신 [67,119)이 t0(120) **전에** 끝나는 부분 매몰이다 — 규칙은 여기도
    "보이지 않는다"로 답한다(프리앰블 일부가 없으면 AGC·동기가 없다). BUG-16 이전에는
    이 오프셋에서 ideal/simple이 정상 복조하고 precise는 오류 수신이라 **세 모델이
    갈라졌다** (아래 legacy 테스트가 그 갈라짐을 고정한다).

    NAV는 어느 오프셋에서도 걸리지 않는다 — 보이지 않거나, 보였더라도 자기 송신이
    덮어 복조에 실패했으므로.
    """
    blind = offset in BLIND_OFFSETS
    expect = ((0, 0, 0, 0, False, []) if blind
              else (1, 1, 0, 0, True, [False]))
    got = [_offset_outcome(m, offset) for m in MODELS]
    assert got[0] == got[1] == got[2], f"off={offset}: 세 모델이 갈라졌다 {got}"
    assert got[0] == expect, f"off={offset}"


@pytest.mark.parametrize("fmt, delay", [(PpduFormat.NON_HT, 20), (PpduFormat.HE, 24), (PpduFormat.UHR, 40)],
                         ids=["non_ht", "he", "uhr"])
def test_the_boundary_follows_the_received_ppdu_format(fmt, delay):
    """수신 시작 지연은 **받는 PPDU 형식의 값**이다(결정 127 D1, 132 — REVmf §6.7.4.4): non-HT 20 µs(Table 17-25),
    HE 24 µs(Table 27-61), UHR MU 40 µs(bn Table 38-61, N_UHR-SIG 2). 자기 송신이 +delay−1에 시작하면 보이지 않고
    +delay에 시작하면 오류 수신 + EIFS다 — 세 모델 일치."""
    blind = [_offset_outcome(m, delay - 1, fmt) for m in MODELS]
    seen = [_offset_outcome(m, delay, fmt) for m in MODELS]
    assert blind[0] == blind[1] == blind[2] == (0, 0, 0, 0, False, [])
    assert seen[0] == seen[1] == seen[2] == (1, 1, 0, 0, True, [False])


@pytest.mark.parametrize("offset", BLIND_OFFSETS + VISIBLE_OFFSETS)
def test_the_legacy_flag_reproduces_the_pre_fix_split_at_every_offset(offset):
    """호환 플래그를 켜면 오프셋마다 BUG-16 **이전** 동작이 그대로 나온다.

    완전 매몰(-32..19)에서는 세 모델이 똑같이 오류 수신 + EIFS였고, **부분 매몰**
    (`offset=-33`)에서만 갈라졌다 — ideal/simple은 복조 + NAV, precise는 오류 수신.
    그 갈라짐이 GUIDE §9의 "부분 매몰 프리앰블 — simple의 잔여 구멍"이고, BUG-16이
    양쪽을 "보이지 않는다"로 모아 닫은 것이다.
    """
    got = [_offset_outcome(m, offset, legacy_blind_tail_eifs=True) for m in MODELS]
    if offset == PARTIAL_OFFSET:
        # 부분 매몰: t0(120)가 자기 송신 [67,119) 뒤에 있다.
        assert got[0] == got[1] == (1, 0, 1, FRAME_END + 200, False, [True]), (
            "ideal/simple이 복조하던 잔여 구멍이 재현되지 않았다")
        assert got[2] == (1, 1, 0, 0, True, [False]), "precise는 오류 수신이었다"
        assert got[0] != got[2], "이 오프셋은 BUG-16 이전에 모델이 갈라진 지점이다"
    else:
        assert got[0] == got[1] == got[2] == (1, 1, 0, 0, True, [False]), (
            f"off={offset}: 플래그가 이전 동작을 복원하지 않았다 {got}")


# ----------------------------------------------------------------------
# 진행 중 수신 위로 나가는 응답 — 먼저 열린 수신은 오류 수신, 그 아래에서 시작한
# 프레임은 보이지 않는다. 두 규칙이 **한 장면**에서 동시에 성립해야 한다.
# ----------------------------------------------------------------------
def _response_over_reception(model: PhyModel, **phy_kwargs) -> dict:
    """C의 긴 프레임 [0,400)을 듣는 중에 A가 응답 [60,104)을 내보내고,
    그 응답 **아래에서** D의 프레임 [70,300)이 시작한다."""
    sim = _sim(model, num_sta=4, **phy_kwargs)
    ap, a, c, d = sim.stations[0], sim.stations[1], sim.stations[2], sim.stations[3]
    ch = sim.channel
    long_c = ch.transmit(_tail_frame(c.id, ap.id, start=0, end=400))
    under = Frame(kind=FrameKind.DATA, tx=d.id, rx=ap.id, start_time=70,
                  end_time=300, duration=500)
    cts = Frame(kind=FrameKind.CTS, tx=a.id, rx=c.id, start_time=60, end_time=104,
                duration=0, ta_present=False)
    heard_at_60 = None
    seen: set[int] = set()
    for t in range(0, 600):
        a._receive(t, ch)
        if t == cts.start_time:
            heard_at_60 = sorted((p.frame.frame_id, p.heard)
                                 for p in a._pending_rx.values())
            a._emit(cts, ch)
        if t == under.start_time:
            ch.transmit(under)
        a.medium.update(t, a._medium_busy(t, ch))
        seen.update(p.frame.frame_id for p in a._pending_rx.values())
        ch.prune(t)
    return dict(
        heard_at_60=heard_at_60, pending=sorted(seen), corrupted=a.rx_corrupted,
        decoded=a.rx_decoded, nav=a.nav_until, eifs=a.medium.use_eifs,
        records=sorted((r.frame_id, r.decoded) for r in sim.trace.receptions
                       if r.receiver == a.id),
        ids=(long_c.frame_id, under.frame_id),
    )


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_response_errors_the_open_reception_and_buries_the_next_frame(model):
    """두 규칙의 경계가 한 장면에 같이 있다. 세 모델 전부 같은 답을 낸다.

    - C의 프레임: 프리앰블 [0,24)가 온전해 t=24에 수신이 시작됐고 곧 `heard=True`다.
      A의 응답이 그 위를 덮으므로 **오류 수신 + EIFS** (BUG-14의 `heard` 규칙 유지).
    - D의 프레임: 프리앰블 [70,94)가 A의 응답 [60,104) 안에 있다 -> **보이지 않는다**.
      `duration=500`을 실었으므로 복조됐다면 NAV로 드러난다.

    즉 EIFS가 남는 근거는 "꼬리를 들었다"가 아니라 "**수신기가 먼저 열렸다**"다.
    """
    o = _response_over_reception(model)
    long_id, under_id = o["ids"]
    assert o["heard_at_60"] == [(long_id, True)], "응답 전에 수신이 시작되지 않았다"
    assert o["pending"] == [long_id], "응답 아래에서 시작한 프레임의 pending이 생겼다"
    assert (o["corrupted"], o["decoded"]) == (1, 0)
    assert o["eifs"] is True, "먼저 열린 수신의 EIFS가 사라졌다"
    assert o["nav"] == 0, "복조하지 않은 프레임의 Duration으로 NAV가 걸렸다"
    assert o["records"] == [(long_id, False)]


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_the_legacy_flag_counts_the_frame_under_the_response_too(model):
    """대조군 — 플래그를 켜면 응답 아래에서 시작한 프레임도 오류 수신으로 세어진다.

    먼저 열린 수신 쪽(C)은 플래그와 무관하게 오류 수신이다. 즉 이 장면에서 플래그가
    바꾸는 것은 **D 하나**이고, 그것이 BUG-16의 범위가 정확히 어디까지인지를 보여준다.
    """
    o = _response_over_reception(model, legacy_blind_tail_eifs=True)
    long_id, under_id = o["ids"]
    assert o["pending"] == sorted([long_id, under_id])
    assert (o["corrupted"], o["decoded"]) == (2, 0)
    assert o["eifs"] is True
    assert o["nav"] == 0
    assert o["records"] == sorted([(long_id, False), (under_id, False)])


def test_a_real_sifs_response_buries_what_starts_under_it():
    """예약 응답 경로(`_schedule_response` -> `_flush_scheduled_responses`)로 같은 장면.

    D의 RTS [0,52)를 A가 복조해 CTS를 SIFS(16 µs) 뒤 [68,112)에 예약하고, 그 응답이 C의 긴
    프레임(A가 t=54에 잠근 것) 위로 나간다. precise 전용 구성이다 — **구조적으로**
    그렇다: 응답은 `trigger_end + SIFS(16)`에 나가므로, 그때까지 프리앰블을 다 들은
    프레임은 `start <= trigger_end - 8`, 즉 트리거와 겹친 프레임뿐이다. ideal/simple은
    겹침을 전부 손상으로 처리하므로 트리거 자체가 복조되지 않는다. precise의 capture
    (D는 2 m, C는 30 m)만 이 장면을 만들 수 있다.

    응답 아래에서 시작한 E의 프레임(`duration=500`)은 보이지 않는다.
    """
    def run(**phy):
        sim = _precise_geometry_sim(**phy)
        ap, a, c, d, e = sim.stations[0:5]
        ch = sim.channel
        trigger = ch.transmit(Frame(kind=FrameKind.RTS, tx=d.id, rx=a.id,
                                    start_time=0, end_time=52, duration=300,
                                    solicits=FrameKind.CTS))
        long_c = ch.transmit(_tail_frame(c.id, ap.id, start=30, end=400))
        under = Frame(kind=FrameKind.DATA, tx=e.id, rx=ap.id, start_time=70,
                      end_time=300, duration=500)
        sim.trace = None  # 이 구성은 trace를 켜지 않는다 (지문 비교가 아니다)
        responses = []
        seen: set[int] = set()
        for t in range(0, 600):
            a._receive(t, ch)
            if a._scheduled_responses:
                responses += [(f.kind, f.start_time, f.end_time)
                              for f in a._scheduled_responses if f.start_time == t]
                a._flush_scheduled_responses(t, ch)
            if t == under.start_time:
                ch.transmit(under)
            a.medium.update(t, a._medium_busy(t, ch))
            seen.update(p.frame.frame_id for p in a._pending_rx.values())
            ch.prune(t)
        return dict(responses=responses, pending=sorted(seen),
                    corrupted=a.rx_corrupted, decoded=a.rx_decoded,
                    nav=a.nav_until, eifs=a.medium.use_eifs,
                    ids=(trigger.frame_id, long_c.frame_id, under.frame_id))

    o = run()
    trig, long_id, under_id = o["ids"]
    assert o["responses"] == [(FrameKind.CTS, 68, 112)], "SIFS 응답이 안 나갔다"
    assert o["pending"] == sorted([trig, long_id]), "응답 아래 프레임의 pending이 생겼다"
    assert (o["corrupted"], o["decoded"]) == (1, 1), "트리거 복조 + 긴 프레임 오류 수신"
    assert o["eifs"] is True, "먼저 열린 수신의 EIFS가 사라졌다"
    assert o["nav"] == 0, "보이지 않는 프레임의 Duration으로 NAV가 걸렸다"

    legacy = run(legacy_blind_tail_eifs=True)
    assert legacy["pending"] == sorted([trig, long_id, under_id])
    assert (legacy["corrupted"], legacy["decoded"]) == (2, 1)


# ----------------------------------------------------------------------
# DS-CTS 송신자 — §37.2.2 ¶6의 busy 중단을 통과한 **뒤** 무슨 IFS로 돌아오는가.
# (d)의 `use_eifs` 스냅샷만 보던 것을 실제 재접근까지 끌고 간다.
# ----------------------------------------------------------------------
def _ds_cts_abort_scene(model: PhyModel, timing=None, **phy_kwargs) -> dict:
    """S가 DS-CTS [0,44)를 쏘고 같은 슬롯에 R의 RTS [0,52)가 있다.

    `STA.update`를 그대로 돌려 §37.2.2 ¶6("DS-CTS 뒤 매체가 busy면 P-EDCA contention
    종료")을 통과시킨다. AC_VO에 프레임을 넣어 두므로 중단 사유는 **매체 busy**다
    (큐가 비어서 끝나는 lifetime 경로가 아니다 — 그쪽은 `s.medium.busy`가 False다).
    """
    n = 4
    sim = Simulator(SimConfig(
        sim_time=1, seed=11, phy_model=model, phy=PhyConfig(**phy_kwargs),
        timing=timing if timing is not None else TimingConfig(),
        bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=1, edca=EdcaConfig(),
                       pedca=PedcaConfig(), traffic=TrafficConfig())],
        topology=TopologyConfig(
            path_loss=MatrixPathLoss([[0.0] * n for _ in range(n)])),
    ))
    ap, s, r = sim.stations[0], sim.stations[1], sim.stations[2]
    t, ch, vo = sim.cfg.timing, sim.channel, sim.stations[1].edcafs["VO"]
    vo.enqueue(Frame(kind=FrameKind.DATA, tx=s.id, rx=ap.id, start_time=0,
                     end_time=1, ac="VO", solicits=FrameKind.ACK, enqueue_time=0,
                     payload_bytes=200))
    ds = Frame(kind=FrameKind.DS_CTS, tx=s.id, rx=BROADCAST, start_time=0,
               end_time=44, duration=97, ta_present=False)
    s._emit(ds, ch)
    s._enter_short_contention(0, ds.end_time)
    ch.transmit(_rts(r.id, ap.id))          # [0,52) — 같은 슬롯, 8 µs 더 길다

    abort = None
    first_tx = None
    ifs_after_abort = None
    for now in range(0, 250):
        contending = s.pedca.contending
        s.update(now, ch)
        if contending and not s.pedca.contending and abort is None:
            abort = (now, s.medium.busy, vo.has_frame())
        if abort is not None and ifs_after_abort is None and not s.medium.busy:
            ifs_after_abort = vo.ifs(t, s.medium.use_eifs)
        if first_tx is None:
            own = [f for f in ch.active_frames(now)
                   if f.tx == s.id and f.start_time == now
                   and f.kind is not FrameKind.DS_CTS]
            if own:
                first_tx = own[0].start_time
        ch.prune(now)
    return dict(abort=abort, corrupted=s.rx_corrupted, first_tx=first_tx,
                ifs=ifs_after_abort, aifs=vo.aifs(t), eifs=vo.eifs(t),
                ds_window_end=ds.end_time + ds.duration)


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_the_ds_cts_sender_returns_with_aifs_after_the_busy_abort(model):
    """BUG-16의 실효 경로를 재접근까지 확인한다. **AIFS다, EIFS가 아니다.**

    타임라인: DS-CTS [0,44) / R의 RTS [0,52) / ¶6 중단 t=45 (매체 busy, AC_VO에 프레임
    있음) / RTS 종료 52 -> busy->idle 전이에서 `use_eifs = last_rx_error`.
    BUG-16 이후 그 8 µs 꼬리는 보이지 않으므로 `last_rx_error`가 False로 남고,
    IFS = AIFS다. S는 52 + AIFS + 2슬롯(이 seed의 백오프 2)에 RTS를 내보낸다 — **자기가
    예약한 보호 창(44 + Duration 97 = 141) 안**이다.

    호환 플래그를 켜면 IFS = EIFS가 되어 첫 전송이 창 **밖**이다. EIFS − AIFS = aSIFSTime +
    AckTxTime(최저 필수 전송률)이고, 표준 타이밍(2026-11-23, 결정 126, 127)에서 16 + 44 = 60 µs
    (6슬롯 + 6 µs), 옛 타이밍에서 13 + 32 = 45 µs(5슬롯)였다(BUG-14 항목의 구조 분석).
    """
    fixed = _ds_cts_abort_scene(model)
    assert fixed["abort"] is not None, "short contention이 중단되지 않았다"
    now, busy, had_frame = fixed["abort"]
    assert (busy, had_frame) == (True, True), "¶6의 busy 중단 경로가 아니다"
    assert fixed["corrupted"] == 0, "8 µs 꼬리가 오류 수신으로 세어졌다"
    # AIFS[VO] = 2 × 9 + 16 = 34 (REVmf Table 27-61의 aSIFSTime)
    assert fixed["ifs"] == fixed["aifs"] == 34
    assert fixed["first_tx"] == 52 + 34 + 2 * 9 == 104 < fixed["ds_window_end"] == 141

    legacy = _ds_cts_abort_scene(model, legacy_blind_tail_eifs=True)
    assert legacy["corrupted"] == 1, "대조군이 대조가 되지 않는다"
    # EIFS − DIFS + AIFS = 16 + 44 + 34 = 94 (§10.3.7 식 (10-7), §10.23.2.4 b))
    assert legacy["ifs"] == legacy["eifs"] == 94
    assert legacy["first_tx"] == 52 + 94 + 2 * 9 == 164 > legacy["ds_window_end"] == 141
    assert legacy["first_tx"] - fixed["first_tx"] == 60, "EIFS - AIFS = S + AckTxTime(6 Mb/s)"


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_the_ds_cts_abort_scene_under_paper_timing_keeps_the_old_numbers(model):
    """같은 장면을 재현 프리셋(`paper_timing`, aSIFSTime 13 · EIFS AckTxTime 32)으로 — 옛 수치 그대로."""
    fixed = _ds_cts_abort_scene(model, timing=paper_timing())
    assert fixed["ifs"] == fixed["aifs"] == 31
    assert fixed["first_tx"] == 101 < fixed["ds_window_end"] == 141
    legacy = _ds_cts_abort_scene(model, timing=paper_timing(), legacy_blind_tail_eifs=True)
    assert legacy["ifs"] == legacy["eifs"] == 76
    assert legacy["first_tx"] == 146 > legacy["ds_window_end"] == 141
    assert legacy["first_tx"] - fixed["first_tx"] == 45, "EIFS - AIFS = 5 슬롯"


# ----------------------------------------------------------------------
# `_tx_intervals` 정리 창 — 20 ms보다 긴 PPDU에서도 매몰 판정이 살아 있어야 한다.
# ----------------------------------------------------------------------
LONG_RX_END = 50_020     # 50 ms 짜리 수신 PPDU (정리 상수 20 ms의 2.5배)
PRUNE_EMIT_AT = 30_000   # 이 송신의 cutoff(= start - 20 ms)가 [0,52)를 지운다


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_received_ppdu_longer_than_the_prune_window_stays_blind(model):
    """정리 상수(20 ms)보다 **긴** 수신 PPDU도 끝까지 보이지 않는다.

    **적대적 검증 2026-09-22가 찾은 결함이고, 같은 세션에서 고쳤다.** 이전에는
    `_emit`이 `start - 20 ms`보다 먼저 끝난 자기 송신 구간을 버렸다. 50 ms짜리
    프레임을 받는 중에 t=30,000에 한 번 송신하면 매몰 구간 [0,52)가 사라지고,
    그 다음 틱부터 그 프레임이 **다시 보이기 시작한다** — 세 모델 모두에서 pending이
    생기고 오류 수신 1건 + EIFS까지 갔다 (`_pending_rx`에 남은 것이 없으므로
    BUG-15가 넣은 identity 가드도 막지 못한다).

    수정: `_emit`의 정리 경계를 `min(start - 20 ms, channel.earliest_active_start())`로
    바꿨다. 공중에 있는 어떤 프레임보다 먼저 끝난 구간만 버리므로 프레임 길이에
    가정을 두지 않는다. 20 ms 상수는 매체가 빌 때의 경계로 남는다 — min이 항상 기존
    경계 이하여서 기존 지문이 바뀌지 않는다.

    (이 결함은 오늘의 설정에서는 도달 불가다 — L-SIG 길이 상한 5.484 ms, 기본
     txop_limit 4.096 ms. 강제되는 상한은 아니므로 규칙 쪽에서 닫았다.)
    """
    sim = _sim(model, trace=False)
    ap, a, c = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)                       # 매몰 구간 [0,52)
    long_rx = ch.transmit(_tail_frame(c.id, ap.id, start=20, end=LONG_RX_END))
    assert long_rx.length > 20_000, "전제: 정리 상수보다 긴 PPDU"

    seen: set[tuple] = set()
    for t in range(0, LONG_RX_END + 100):
        a._receive(t, ch)
        if t == PRUNE_EMIT_AT:
            a._emit(_rts(a.id, ap.id, start=t, end=t + A_TX_END), ch)
        a.medium.update(t, a._medium_busy(t, ch))
        seen.update(a._pending_rx)
        ch.prune(t)

    assert (0, A_TX_END) in a._tx_intervals, "매몰 구간이 정리에 버려졌다"
    assert seen == set(), "50 ms 프레임이 다시 보였다 (pending이 생겼다)"
    assert (a.rx_corrupted, a.rx_decoded) == (0, 0)
    assert a.nav_until == 0
    assert a.medium.use_eifs is False


def test_the_prune_boundary_still_drops_intervals_once_the_medium_empties():
    """정리가 **죽지는** 않았다 — 매체가 비면 20 ms 상수가 그대로 경계다.

    `_tx_intervals`가 무한히 자라면 `_preamble_overlaps_own_tx`의 순회가 실행 길이에
    비례하게 된다. 공중에 프레임이 없는 순간의 송신은 상수 경계로 잘라야 한다.
    """
    sim = _sim(PhyModel.IDEAL, trace=False)
    ap, a = sim.stations[0], sim.stations[1]
    ch = sim.channel
    for start in (0, 10_000, 25_000, 60_000):
        a._emit(_rts(a.id, ap.id, start=start, end=start + A_TX_END), ch)
        ch.prune(start + A_TX_END)          # 매체를 비운다
    # cutoff = 60_000 - 20_000 = 40_000 -> 그 전에 끝난 세 구간이 버려진다.
    assert list(a._tx_intervals) == [(60_000, 60_000 + A_TX_END)]


# ----------------------------------------------------------------------
# 비-P-EDCA 실행이 **항상** 비트 동일한 것은 아니다 — 범위를 못박는다.
# ----------------------------------------------------------------------
def _equal_length_rts_pair(model: PhyModel, offset: int, legacy: bool) -> tuple:
    """A와 B가 **같은 길이**(52 µs) RTS를 `offset` µs 차이로 내보낸다. A의 시점."""
    sim = _sim(model, trace=False, legacy_blind_tail_eifs=legacy)
    ap, a, b = sim.stations[0], sim.stations[1], sim.stations[2]
    ch = sim.channel
    a._emit(_rts(a.id, ap.id), ch)
    ch.transmit(_rts(b.id, ap.id, start=offset, end=offset + A_TX_END))
    _drive([a], ch, 200)
    return a.rx_corrupted, a.rx_decoded, a.medium.use_eifs


@pytest.mark.parametrize("offset,tail", [(0, False), (3, True)])
def test_equal_length_rts_only_has_no_tail_when_it_starts_on_the_same_tick(
        offset, tail):
    """`test_non_pedca_default_run_is_bit_identical`의 **범위**를 못박는다.

    "비-P-EDCA 실행은 같은 길이 RTS끼리 부딪히므로 꼬리가 0 µs다"는 두 송신이 **같은
    틱**에 시작할 때만 맞다. `cca_time`(4 µs) 안에서 어긋나게 시작하면 — 둘 다 상대를
    아직 못 본 채로 전송을 시작하므로 가능하다 — 늦게 시작한 쪽이 `offset` µs만큼
    꼬리를 남기고, BUG-16 이전에는 그 꼬리가 먼저 시작한 쪽에 EIFS를 물렸다.

    `SimConfig.__post_init__._check_cca_blind_window`는 `slot_time >
    rx_tx_turnaround + cca_time`만 보장하므로 **같은 슬롯 격자**를 공유하는 두 STA는
    어긋날 수 없다. 격자가 갈리면(마지막 busy 종료 시각이 다르면) 어긋난다.

    **실측 (적대적 검증 2026-09-22)**: `scenarios.tgbn_0932_config("A", rate, False,
    3, 300_000)` — P-EDCA를 **완전히 끈** EHT 기준선 — 에서 BUG-16 이전 동작은 이런
    꼬리를 5 Mbps 33건 / 50 Mbps 17건 세었고, **전부 정확히 3 µs, 전부 RTS, 전부
    같은 BSS 송신자**였다. 그래서 그 설정의 EHT 기준선은 BUG-16 전후로 비트 동일이
    아니다(9개 rate×seed 조합 전부 지문 상이). 기본 토폴로지 seed 0–5에서는 0건이라
    비트 동일이 성립한다 — 위 테스트가 보는 것이 그 경우다.

    즉 "비-P-EDCA는 영향 없음"은 **설정 의존**이다. 0932 검증 세트로 논문 비교를 할
    때는 EHT 기준선도 재기준선 대상이다.
    """
    got = [_equal_length_rts_pair(m, offset, legacy=False) for m in MODELS]
    assert got[0] == got[1] == got[2] == (0, 0, False), f"off={offset}: {got}"

    legacy = [_equal_length_rts_pair(m, offset, legacy=True) for m in MODELS]
    assert legacy[0] == legacy[1] == legacy[2], f"off={offset}: 모델이 갈라졌다 {legacy}"
    assert legacy[0] == ((1, 0, True) if tail else (0, 0, False)), (
        f"off={offset}: 꼬리 유무 판정이 바뀌었다 {legacy[0]}")
