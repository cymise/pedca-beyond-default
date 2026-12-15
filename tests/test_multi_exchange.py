"""TXOP 내 다중 frame exchange (§10.23.2.8) + 제한적 TXOP sharing (§10.23.2.7).

IEEE P802.11REVmf D2.1 §10.23.2.8 ¶0: TXOP holder는 같은 primary AC의 추가 frame
exchange sequence를, 그 길이가 **남은 TXNAV** 안에 들어오면 직전 교환이 끝난
**SIFS 후**에 개시할 수 있다.

§10.23.2.7 ¶1 (SU 예외): "frames from a higher priority AC may be included when at
least one frame from the primary AC has been transmitted and all frames from the
primary AC have been transmitted". TXOP limit은 **primary AC 기준**을 유지한다.

여기서 고정하는 성질 다섯:

  1. **기본은 꺼져 있다** (`multi_exchange=False`). 켜지 않으면 동작이 한 톨도
     바뀌지 않는다 — 기존 테스트 전체(지문 해시 포함)가 그 증인이고, 도입 시점에
     기본·BA-on 단일 교환 14개 설정을 **RNG 스트림의 다음 난수 값까지** 대조했다.
  2. **TXNAV를 넘지 않는다.** 경계는 등호 포함(딱 맞으면 보낸다).
  3. **교환마다 그 시점 head의 RA로 새 A-MPDU** (§9.7.3) — AP의 다중 STA 목적지
     큐가 이것으로 서비스된다.
  4. **백오프는 TXOP당 한 번** (§10.23.2.2 ¶3 reason b는 "성공적인 TXOP의 종료"다).
     교환 수와 무관해야 한다.
  5. **공유 교환은 primary의 것으로 취급된다** (§10.23.2.7 ¶1) — CW/QSRC/백오프는
     primary EDCAF만 움직이고, 실려 나간 AC는 큐만 줄어든다.
"""

from __future__ import annotations

import random

import pytest

from pedca_sim import CbrFlow, SimConfig, Simulator
from pedca_sim.config import (
    AgileMode,
    BssConfig,
    EdcaConfig,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.frames import Frame, FrameKind

LIFETIME = 20_000


# ======================================================================
# 도우미
# ======================================================================
def _edca(**kw) -> EdcaConfig:
    """BA + 다중 교환이 켜진 EdcaConfig. 기본은 AC_VO 하나만 BA다."""
    acs = kw.pop("acs", ("VO",))
    limits = kw.pop("limits", {})
    return EdcaConfig(
        block_ack_acs=frozenset(acs),
        msdu_lifetime_us={ac: LIFETIME for ac in acs},
        txop_limit=dict(EdcaConfig().txop_limit, **limits),
        multi_exchange=kw.pop("multi_exchange", True),
        **kw,
    )


def _sim(edca: EdcaConfig | None = None, flows: tuple = (), **kw) -> Simulator:
    """STA 4대짜리 정지 시뮬레이터. `run()`을 부르지 않으므로 도착이 없다 —
    큐는 테스트가 직접 채운다."""
    bss = BssConfig(
        num_sta=kw.pop("num_sta", 4), num_vo=kw.pop("num_vo", 2),
        num_pedca=kw.pop("num_pedca", 0),
        edca=edca if edca is not None else _edca(),
        flows=flows,
    )
    return Simulator(SimConfig(sim_time=1, seed=1, bss=[bss], **kw))


def _frame(rx: int, ac: str = "VO", payload: int | None = None,
           enqueue_time: int = 0, frame_id: int = 0) -> Frame:
    return Frame(
        kind=FrameKind.DATA, tx=1, rx=rx, start_time=0, end_time=1, ac=ac,
        solicits=FrameKind.ACK, enqueue_time=enqueue_time, frame_id=frame_id,
        payload_bytes=payload,
    )


def _fill(sta, ac: str, count: int, rx: int | None = None, **kw) -> None:
    for i in range(count):
        sta.edcafs[ac].enqueue(
            _frame(rx=sta.ap_id if rx is None else rx, ac=ac, frame_id=i, **kw)
        )


def _drive_txop(sta, channel, ac: str, start: int = 0, fail_at: int | None = None,
                via_pedca: bool = False) -> list[dict]:
    """RTS -> CTS -> (A-MPDU -> BlockAck)* 를 손으로 태우고 교환 기록을 돌려준다.

    응답 프레임을 시뮬레이터에 실제로 태우는 대신 직접 `_on_response_received`에
    넣는다 — 목적이 '경쟁·수신 판정'이 아니라 **TXOP 시퀀서의 상태 전이**이기
    때문이다. 시각은 표준 시퀀스 그대로 계산한다 (SIFS 간격).

    `fail_at=n` 이면 n번째 교환(1-based)의 BlockAck을 주지 않고 타임아웃시킨다.
    """
    t = sta.cfg.timing
    sta._start_txop(start, ac, channel, via_pedca=via_pedca)
    rts_end = start + t.rts_time
    cts_start = rts_end + t.sifs_time
    cts = Frame(kind=FrameKind.CTS, tx=sta.txop.data_frame.rx, rx=sta.id,
                start_time=cts_start, end_time=cts_start + t.cts_time)
    sta._on_response_received(cts.end_time, cts)

    log: list[dict] = []
    while sta.txop is not None and sta.txop.next_tx_at is not None:
        at = sta.txop.next_tx_at
        frame = sta.txop.next_frame
        entry = {"ac": sta.txop.current_ac, "k": sta.txop.mpdu_count, "rx": frame.rx}
        sta._service_txop(at, channel)
        entry["start"], entry["end"] = frame.start_time, frame.end_time
        log.append(entry)
        if fail_at is not None and len(log) == fail_at:
            entry["failed"] = True
            sta._service_txop(sta.txop.timeout_at + 1, channel)
            break
        ba_start = frame.end_time + t.sifs_time
        ba = Frame(kind=FrameKind.BLOCK_ACK, tx=frame.rx, rx=sta.id,
                   start_time=ba_start, end_time=ba_start + t.block_ack_tx_time)
        entry["ba_end"] = ba.end_time
        sta._on_response_received(ba.end_time, ba)
    return log


# ======================================================================
# 1. 설정 — 기본 off, 의존 관계
# ======================================================================
def test_multi_exchange_is_off_by_default():
    assert EdcaConfig().multi_exchange is False
    assert EdcaConfig().txop_sharing is False
    sim = _sim(edca=EdcaConfig())
    for sta in sim.stations:
        assert sta._multi_exchange is False and sta._txop_sharing is False
        assert sta.txop_exchanges == []


def test_multi_exchange_requires_a_block_ack_ac():
    """비-BA AC의 TXOP 길이는 '1프레임 교환 시간'이라 두 번째 교환이 들어갈 예산이 없다."""
    with pytest.raises(ValueError, match="block_ack_acs"):
        EdcaConfig(multi_exchange=True)


def test_txop_sharing_requires_multi_exchange():
    """sharing은 '다음 교환을 어느 AC로 여는가'의 규칙이므로 다중 교환 위에서만 산다."""
    with pytest.raises(ValueError, match="multi_exchange"):
        EdcaConfig(
            block_ack_acs={"VO"}, msdu_lifetime_us={"VO": LIFETIME}, txop_sharing=True
        )


def test_with_agile_mode_preserves_the_multi_exchange_settings():
    """에이전트가 런타임에 만드는 사본에서 TXOP 구조가 조용히 바뀌면 안 된다."""
    cfg = SimConfig(edca=_edca(txop_sharing=True))
    clone = cfg.with_agile_mode(AgileMode.HIGH)
    assert clone.edca.multi_exchange is True
    assert clone.edca.txop_sharing is True


def test_config_summary_exposes_the_multi_exchange_settings():
    sim = _sim(edca=_edca(txop_sharing=True))
    assert sim.config_summary()["multi_exchange"] == [True]
    assert sim.config_summary()["txop_sharing"] == [True]
    assert Simulator(SimConfig()).config_summary()["multi_exchange"] == [False]


# ======================================================================
# 2. TXNAV 경계 (§10.23.2.8 ¶0)
# ======================================================================
#: 아래 경계 테스트의 산술 (표준 타이밍, 2026-11-23). 190 B MPDU 6개 = A-MPDU 1,174 B
#: (8 × 1,174 + SERVICE 16 = 9,408 비트 ≤ N_DBPS 9,800 → N_SYM,init 1, a_init 4)이고, LDPC 여분 심볼
#: 조건(N_CW 7, N_shrt 1,540, N_punc 308 > 0.1 × 2,268, 1,540 < 1.2 × 308 × 5)이 참이라 2심볼이다
#: (REVmf §27.3.12.5.3 / §36.3.13.3.5). 기본 UHR MU PPDU(프리앰블 58.4 µs)라 A-MPDU 하나가
#: 58.4 + 27.2 = 86 us (`ba_buffer_size=6`으로 k를 6에 묶는다). aSIFSTime 16, CTS 44, BlockAck 60:
#:
#:   RTS   0..52      CTS  68..112     DATA1 128..214    BA1 230..290
#:   DATA2 306..392   BA2  408..468    DATA3 484..570    BA3 586..646
#:
#: 즉 두 번째 교환은 **정확히 468 us**에 끝난다. (옛 타이밍에서는 A-MPDU 58 us, 341 us였다.)
_EXCHANGE_2_ENDS_AT = 468
#: 교환 하나를 더 붙이는 데 드는 시간 = SIFS + A-MPDU + SIFS + BlockAck.
_ONE_MORE_EXCHANGE = 16 + 86 + 16 + 60


def _boundary_sim(txop_limit: int) -> Simulator:
    return _sim(edca=_edca(ba_buffer_size=6, limits={"VO": txop_limit}))


def test_an_exchange_that_ends_exactly_at_the_txop_end_is_allowed():
    """딱 맞으면 보낸다 — 경계는 등호 포함이다.

    TXOP limit을 두 번째 교환의 BlockAck 종료 시각(468 us)에 **정확히** 맞춘다.
    """
    sim = _boundary_sim(_EXCHANGE_2_ENDS_AT)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 18)

    log = _drive_txop(sta, sim.channel, "VO")
    assert [e["k"] for e in log] == [6, 6]
    assert log[-1]["ba_end"] == _EXCHANGE_2_ENDS_AT, "경계 산술이 어긋났다"
    assert len(sta.edcafs["VO"].queue) == 6, "세 번째 교환이 예산 없이 나갔다"
    assert len(sta.edcafs["VO"].tx_success) == 12


def test_an_exchange_that_would_overrun_the_txop_end_by_one_is_refused():
    """1 us만 모자라도 그 교환은 열리지 않는다 (`<=` 이지 `<` 가 아님을 함께 고정).

    위 테스트와 TXOP limit 1 us 차이다. 이 한 쌍이 아니면 경계가 어느 쪽인지
    구분되지 않는다.

    표준 타이밍·UHR PPDU(2026-11-23)에서는 A-MPDU 길이가 k에 따라 72 µs(k ≤ 4, 1심볼)와 86 µs(k = 5·6,
    LDPC 여분 심볼로 2심볼)로 갈린다. 그래서 1 µs 모자라면 6개짜리 교환 대신 **4개짜리**가 들어간다
    (k를 줄여 예산에 맞추는 것도 같은 `<=` 판정이다). 가장 짧은 두 번째 교환(72 µs)이 정확히 끝나는
    454 µs에서 1 µs 모자라면 두 번째 교환이 아예 열리지 않는다.
    """
    sim = _boundary_sim(_EXCHANGE_2_ENDS_AT - 1)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 18)
    log = _drive_txop(sta, sim.channel, "VO")
    assert [e["k"] for e in log] == [6, 4]
    assert log[-1]["ba_end"] == 306 + 72 + 16 + 60 == 454

    shortest_second_ends_at = 454
    sim = _boundary_sim(shortest_second_ends_at)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 18)
    assert [e["k"] for e in _drive_txop(sta, sim.channel, "VO")] == [6, 4]

    sim = _boundary_sim(shortest_second_ends_at - 1)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 18)
    log = _drive_txop(sta, sim.channel, "VO")
    assert [e["k"] for e in log] == [6]
    assert len(sta.edcafs["VO"].queue) == 12


def test_no_exchange_ever_runs_past_the_txop_end():
    """예산이 넉넉해도 마지막 BlockAck은 반드시 TXNAV 안에서 끝난다."""
    txop_end = 2_080                    # 기본 VO TXOP limit, start=0
    sim = _boundary_sim(txop_end)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 300)               # 예산이 아니라 큐가 먼저 마르지 않게

    log = _drive_txop(sta, sim.channel, "VO")
    assert len(log) > 3, "다중 교환이 충분히 돌지 않아 검증이 무의미하다"
    assert all(e["ba_end"] <= txop_end for e in log)
    assert sta.edcafs["VO"].queue, "큐가 말라서 종료한 것이라면 예산 검증이 아니다"
    # 조기 종료가 아니다 — 한 번 더 넣으면 (SIFS + A-MPDU + SIFS + BA) 만큼 넘친다
    assert log[-1]["ba_end"] + _ONE_MORE_EXCHANGE > txop_end


def test_the_txop_end_is_fixed_at_the_txop_start():
    sim = _boundary_sim(1_000)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 10)
    sta._start_txop(500, "VO", sim.channel, via_pedca=False)
    assert sta.txop.txop_end == 500 + 1_000
    assert sta.txop.multi is True


def test_a_single_exchange_txop_still_reports_zero_extra_exchanges():
    """큐에 딱 한 팩만 있으면 교환 하나로 끝난다 — 다중 교환은 기회일 뿐 강제가 아니다."""
    sim = _boundary_sim(2_080)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 3)
    log = _drive_txop(sta, sim.channel, "VO")
    assert [e["k"] for e in log] == [3]
    assert sta.txop_exchanges == [1]
    assert not sta.edcafs["VO"].queue


# ======================================================================
# 3. 교환마다 새 RA (§9.7.3) — AP의 다중 STA 목적지 큐
# ======================================================================
def test_the_ap_serves_each_ra_batch_in_fifo_order():
    """§9.7.3: 한 A-MPDU의 MPDU는 전부 같은 RA. 교환마다 **그 시점 head의 RA**를 쓴다.

    AP의 AC_VO 큐에 STA1 x3, STA2 x2, STA1 x1 을 넣으면 FIFO 순서 그대로
    3개 / 2개 / 1개의 세 교환으로 나간다 — 뒤쪽 STA1 프레임을 앞의 배치로
    당겨오지 않는다 (연속 prefix 규칙).

    **다중 교환이 없으면 이 큐는 TXOP당 3개씩밖에 나가지 못한다.** AP 다운링크가
    이 기능을 필요로 하는 이유가 그것이다.
    """
    sim = _sim()
    ap = sim.stations[0]
    assert ap.is_ap
    for i, rx in enumerate((1, 1, 1, 2, 2, 1)):
        ap.edcafs["VO"].enqueue(_frame(rx=rx, frame_id=i))

    log = _drive_txop(ap, sim.channel, "VO")
    assert [e["k"] for e in log] == [3, 2, 1]
    assert [e["rx"] for e in log] == [1, 2, 1]
    assert not ap.edcafs["VO"].queue
    assert [f.frame_id for f in ap.edcafs["VO"].tx_success] == [0, 1, 2, 3, 4, 5]
    assert ap.txop_exchanges == [3]


def test_a_single_exchange_txop_leaves_the_other_ras_queued():
    """대조군 — 다중 교환을 끄면 같은 큐에서 첫 배치 3개만 나간다."""
    sim = _sim(edca=_edca(multi_exchange=False))
    ap = sim.stations[0]
    for i, rx in enumerate((1, 1, 1, 2, 2, 1)):
        ap.edcafs["VO"].enqueue(_frame(rx=rx, frame_id=i))

    log = _drive_txop(ap, sim.channel, "VO")
    assert [e["k"] for e in log] == [3]
    assert [f.frame_id for f in ap.edcafs["VO"].queue] == [3, 4, 5]
    assert ap.txop_exchanges == []


# ======================================================================
# 4. 비초기 교환의 실패 (§10.23.2.2 NOTE 1 + reason j)
# ======================================================================
def test_a_failed_non_initial_exchange_keeps_the_earlier_successes():
    """직전 교환의 pop은 유지되고, 남은 프레임은 잔류하며, primary가 reason j를 받는다.

    §10.23.2.2 NOTE 1은 비초기 PPDU 실패의 처리를 구현 재량으로 남긴다.
    본 구현은 **TXOP 종료 + reason j** (QSRC++/CW 배증, TXNAV 연장 없음)를 택했다.
    PIFS recovery는 미구현이다.
    """
    sim = _boundary_sim(2_080)
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    _fill(sta, "VO", 18)
    cw_before, qsrc_before = vo.cw, vo.qsrc

    log = _drive_txop(sta, sim.channel, "VO", fail_at=2)

    assert len(log) == 2 and log[1].get("failed")
    assert sta.txop is None, "실패한 교환 뒤에도 TXOP이 살아 있다"
    # 1번 교환의 성공은 되돌아가지 않는다
    assert [f.frame_id for f in vo.tx_success] == [0, 1, 2, 3, 4, 5]
    # 2번 교환의 6개는 큐에 그대로 남는다 (BA 하에서는 retry-limit 폐기도 없다)
    assert [f.frame_id for f in vo.queue] == list(range(6, 18))
    assert all(f.retry_count == 0 for f in vo.queue)
    assert vo.tx_dropped == []
    # reason j: QSRC++ / CW 배증
    assert vo.qsrc == qsrc_before + 1
    assert vo.cw > cw_before
    assert sta.txop_exchanges == [1], "완료된 교환 수가 1이어야 한다"


def test_a_failed_initial_exchange_is_unchanged():
    """초기 교환 실패는 다중 교환을 켜기 전과 같은 처리다 (전체 실패 근사)."""
    sim = _boundary_sim(2_080)
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    _fill(sta, "VO", 6)

    log = _drive_txop(sta, sim.channel, "VO", fail_at=1)
    assert len(log) == 1
    assert vo.tx_success == []
    assert len(vo.queue) == 6
    assert vo.qsrc == 1
    assert sta.txop_exchanges == [0]


# ======================================================================
# 5. 백오프 소비 — TXOP당 한 번 (§10.23.2.2 ¶3 reason b)
# ======================================================================
def _one_backoff_draw_state(edcaf, state) -> tuple:
    """`state`에서 시작해 `randint(0, cwmin)` **한 번**을 뽑은 RNG 상태."""
    probe = random.Random()
    probe.setstate(state)
    probe.randint(0, edcaf.cwmin)
    return probe.getstate()


@pytest.mark.parametrize("frames,expected_exchanges", [(6, 1), (18, 3), (60, 10)])
def test_a_multi_exchange_txop_draws_exactly_one_backoff(frames, expected_exchanges):
    """교환이 몇 번이든 TXOP 하나에 백오프 난수는 **정확히 한 번** 소비된다.

    §10.23.2.2 ¶3 reason b)의 사유는 "성공적인 TXOP의 **종료**"이지 교환의 성공이
    아니다. 교환마다 뽑으면 TXOP 한 번에 난수를 k번 당겨써서, 같은 seed의 다른
    조건과 백오프 수열이 어긋난다 (rng.py의 스트림 분리 취지가 무너진다).

    RNG **상태**로 검증한다 — 호출 횟수를 세는 대신, 한 번 뽑은 상태와 같은지 본다.
    """
    sim = _boundary_sim(2_080)
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    _fill(sta, "VO", frames)

    before = vo.rng.getstate()
    log = _drive_txop(sta, sim.channel, "VO")
    assert len(log) == expected_exchanges, "교환 수 전제가 어긋났다"
    assert vo.rng.getstate() == _one_backoff_draw_state(vo, before)
    assert vo.cw == vo.cwmin and vo.qsrc == 0     # reason b: CW 초기화도 한 번


def test_the_single_exchange_path_draws_the_same_one_backoff():
    """대조군 — 단일 교환 경로의 소비량과 같다. 다중 교환이 난수를 밀지 않는다."""
    sim = _sim(edca=_edca(multi_exchange=False, ba_buffer_size=6, limits={"VO": 2_080}))
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    _fill(sta, "VO", 18)

    before = vo.rng.getstate()
    _drive_txop(sta, sim.channel, "VO")
    assert vo.rng.getstate() == _one_backoff_draw_state(vo, before)


def test_a_failed_exchange_draws_one_backoff_too():
    """실패 경로(reason j)도 백오프 한 번이다 — 다만 CW는 배증한다."""
    sim = _boundary_sim(2_080)
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    _fill(sta, "VO", 18)

    _drive_txop(sta, sim.channel, "VO")     # CW를 cwmin으로 만들어 둔다
    before, cw_before = vo.rng.getstate(), vo.cw
    _fill(sta, "VO", 18)
    _drive_txop(sta, sim.channel, "VO", start=10_000, fail_at=2)
    probe = random.Random()
    probe.setstate(before)
    probe.randint(0, min(2 * (cw_before + 1) - 1, vo.cwmax))
    assert vo.rng.getstate() == probe.getstate()


# ======================================================================
# 6. 제한적 TXOP sharing (§10.23.2.7 ¶1)
# ======================================================================
#: primary = AC_VI, 더 높은 AC = AC_VO, 더 낮은 AC = AC_BE. 셋 다 BA를 켠다.
#: (비-VO BA AC는 크기를 들고 오는 플로우가 필요하다 — BssConfig가 강제한다.)
_SHARING_ACS = ("VO", "VI", "BE")
_SHARING_FLOWS = (
    CbrFlow(ac="VI", period_us=10_000, msdu_bytes=160),
    CbrFlow(ac="BE", period_us=10_000, msdu_bytes=160),
)
#: primary(VI)의 TXOP limit. 기본값(4096)과 다른 값으로 두어 '누구 기준인가'를 본다.
_VI_LIMIT = 1_000


def _sharing_sim(sharing: bool = True) -> Simulator:
    return _sim(
        edca=_edca(
            acs=_SHARING_ACS, ba_buffer_size=2, limits={"VI": _VI_LIMIT},
            txop_sharing=sharing,
        ),
        flows=_SHARING_FLOWS,
    )


def _sharing_sta(sim):
    sta = sim.non_ap_stations[0]
    _fill(sta, "VI", 4, payload=160)
    _fill(sta, "VO", 2, payload=160)
    _fill(sta, "BE", 4, payload=160)
    return sta


def test_sharing_waits_until_every_primary_frame_has_been_transmitted():
    """§10.23.2.7 ¶1의 두 조건을 그대로 — primary 큐가 빌 때까지 higher AC는 안 열린다.

    VI 4개(교환당 2개) -> 교환 1·2는 VI, 그 다음에야 VO가 실린다.
    """
    sim = _sharing_sim()
    sta = _sharing_sta(sim)

    log = _drive_txop(sta, sim.channel, "VI")
    assert [e["ac"] for e in log] == ["VI", "VI", "VO"]
    assert [e["k"] for e in log] == [2, 2, 2]
    assert not sta.edcafs["VI"].queue and not sta.edcafs["VO"].queue


def test_sharing_never_opens_a_lower_priority_ac():
    """더 낮은 우선순위 AC는 절대 실리지 않는다 — VO까지 비면 TXOP이 끝난다."""
    sim = _sharing_sim()
    sta = _sharing_sta(sim)

    log = _drive_txop(sta, sim.channel, "VI")
    # sharing이 실제로 발동했는가 (발동하지 않았다면 아래는 공허하다)
    assert "VO" in [e["ac"] for e in log]
    assert "BE" not in [e["ac"] for e in log]
    assert len(sta.edcafs["BE"].queue) == 4, "AC_BE 프레임이 TXOP에 실렸다"
    assert sta.edcafs["BE"].tx_success == []


def test_sharing_off_ends_the_txop_when_the_primary_queue_drains():
    """대조군 — 스위치를 끄면 primary 큐가 빈 시점에 TXOP이 끝난다."""
    sim = _sharing_sim(sharing=False)
    sta = _sharing_sta(sim)

    log = _drive_txop(sta, sim.channel, "VI")
    assert [e["ac"] for e in log] == ["VI", "VI"]
    assert len(sta.edcafs["VO"].queue) == 2


def test_a_shared_exchange_does_not_touch_the_lending_acs_counters():
    """§10.23.2.7 ¶1: 공유 교환으로 나간 프레임도 **primary AC의 것으로 취급**한다.

    따라서 AC_VO의 CW/QSRC/백오프는 그대로다 — 이 TXOP은 AC_VO의 EDCAF가 딴 것이
    아니고, reason b)의 "성공적인 TXOP의 종료"도 primary(AC_VI)의 사건이다.
    """
    sim = _sharing_sim()
    sta = _sharing_sta(sim)
    vo, vi = sta.edcafs["VO"], sta.edcafs["VI"]
    vo_before = (vo.cw, vo.qsrc, vo.backoff, vo.rng.getstate())
    vi_backoff_state = vi.rng.getstate()

    log = _drive_txop(sta, sim.channel, "VI")

    assert log[-1]["ac"] == "VO", "공유 교환이 일어나지 않아 검증이 무의미하다"
    # 큐만 줄어든다 — 경쟁 상태는 한 톨도 안 움직인다
    assert len(vo.tx_success) == 2
    assert (vo.cw, vo.qsrc, vo.backoff, vo.rng.getstate()) == vo_before
    # primary는 정확히 한 번 reason b) 처리를 받는다
    assert (vi.cw, vi.qsrc) == (vi.cwmin, 0)
    assert vi.rng.getstate() == _one_backoff_draw_state(vi, vi_backoff_state)


def test_a_failed_shared_exchange_charges_the_primary_edcaf():
    """공유 교환이 실패하면 reason j)는 **primary**에 청구된다 (같은 ¶1의 귀결)."""
    sim = _sharing_sim()
    sta = _sharing_sta(sim)
    vo, vi = sta.edcafs["VO"], sta.edcafs["VI"]
    vo_before = (vo.cw, vo.qsrc, vo.backoff)

    log = _drive_txop(sta, sim.channel, "VI", fail_at=3)

    assert log[-1]["ac"] == "VO" and log[-1].get("failed")
    assert vi.qsrc == 1 and vi.cw > vi.cwmin
    assert (vo.cw, vo.qsrc, vo.backoff) == vo_before, "빌려준 AC가 벌을 받았다"
    assert len(vo.queue) == 2, "실패한 공유 교환의 프레임이 사라졌다"
    assert vo.tx_success == []


def test_the_txop_end_stays_on_the_primary_acs_limit():
    """§10.23.2.7 ¶1: TXOP limit은 primary AC 기준을 유지한다.

    AC_VO의 TXOP limit(2080)이 아니라 primary인 AC_VI의 것(1000)이 쓰인다 —
    더 높은 AC의 예산을 빌려 TXOP을 늘리는 기능이 아니다.
    """
    sim = _sharing_sim()
    sta = _sharing_sta(sim)
    sta._start_txop(0, "VI", sim.channel, via_pedca=False)
    assert sta.txop.txop_end == _VI_LIMIT
    assert sta.bss.edca.txop_limit["VO"] == 2_080 != _VI_LIMIT


def test_a_shared_exchange_uses_the_lending_acs_own_head_ra():
    """공유 교환도 §9.7.3 그대로 — 그 AC의 head RA로 연속 prefix를 묶는다."""
    sim = _sharing_sim()
    sta = sim.non_ap_stations[0]
    _fill(sta, "VI", 2, payload=160)
    sta.edcafs["VO"].enqueue(_frame(rx=3, ac="VO", payload=160, frame_id=0))
    sta.edcafs["VO"].enqueue(_frame(rx=3, ac="VO", payload=160, frame_id=1))

    log = _drive_txop(sta, sim.channel, "VI")
    assert [e["ac"] for e in log] == ["VI", "VO"]
    assert [e["rx"] for e in log] == [sta.ap_id, 3]


# ======================================================================
# 7. P-EDCA 상호작용 (D2.0 §37.2.2)
# ======================================================================
def test_a_pedca_txop_also_runs_multiple_exchanges():
    """P-EDCA contention에서 얻은 TXOP도 다중 교환을 돌리고, 끝나면 정리된다.

    §37.2.2 ¶5: TXOP이 끝나면 EDCAF[AC_VO] 파라미터를 되돌리고 나머지 EDCAF를
    재개한다. 그 종료 처리가 '교환이 여러 번'이라고 달라지면 안 된다.
    """
    sim = _sim(edca=_edca(ba_buffer_size=6, limits={"VO": 2_080}),
               num_sta=4, num_vo=2, num_pedca=2)
    sta = sim.non_ap_stations[0]
    _fill(sta, "VO", 18)
    # short contention에 들어간 상태를 만든다 (DS-CTS 전송 직후와 같다)
    sta._enter_short_contention(0, ds_end=0)
    assert sta.pedca.contending
    assert all(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))

    log = _drive_txop(sta, sim.channel, "VO", via_pedca=True)

    assert len(log) == 3
    assert sta.pedca_txops == 1, "TXOP은 하나로 세어야 한다 (교환 수와 무관)"
    assert not sta.pedca.contending, "TXOP이 끝났는데 short contention이 남아 있다"
    assert not any(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))
    assert len(sta.edcafs["VO"].tx_success) == 18


def test_multi_exchange_runs_end_to_end_with_pedca():
    """실제 실행에서도 P-EDCA와 다중 교환이 함께 돈다 (수동 구동이 아닌 경로)."""
    cfg = SimConfig(
        sim_time=120_000, num_sta=8, num_vo=8, num_pedca=4, seed=5,
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
        pedca=paper_compat_pedca(),
        edca=_edca(ba_buffer_size=8),
    )
    sim = Simulator(cfg)
    res = sim.run()

    exchanges = [e for s in sim.non_ap_stations for e in s.txop_exchanges]
    assert exchanges, "다중 교환 TXOP이 한 번도 기록되지 않았다"
    assert max(exchanges) > 1, "TXOP 하나에서 교환이 두 번 이상 일어난 적이 없다"
    assert sum(s.pedca_txops for s in res.sta_stats) > 0, "P-EDCA TXOP이 없다"
    # 종료 처리가 새지 않았는가 — contention 밖에서 정지한 EDCAF가 없어야 한다
    for sta in sim.non_ap_stations:
        for ac in ("VI", "BE", "BK"):
            if sta.edcafs[ac].suspended:
                assert sta.pedca.contending, f"STA{sta.id} {ac} 가 정지한 채 남았다"


# ======================================================================
# 8. 통합 — 부하 아래에서 실제로 이득이 있는가
# ======================================================================
def _overload(multi: bool, buffer_size: int, full_buffer=("BE",), **kw) -> SimConfig:
    """AC_VO 도착 300~400 us. `ba_buffer_size`가 작으면 한 A-MPDU로는 큐를 못 비워
    다중 교환이 **강제**된다."""
    return SimConfig(
        sim_time=200_000, num_sta=8, num_vo=8, num_pedca=2, seed=5,
        traffic=TrafficConfig(
            vo_arrival_min=300, vo_arrival_max=400, full_buffer_acs=full_buffer
        ),
        edca=_edca(multi_exchange=multi, ba_buffer_size=buffer_size),
        **kw,
    )


def test_multi_exchange_cuts_the_delay_when_the_buffer_size_binds():
    """buffer size 상한이 걸리는 구성에서 다중 교환이 지연을 줄인다.

    `ba_buffer_size=16`이면 A-MPDU 하나에 16개까지다. 과부하에서 큐는 그보다
    길어지므로, 다중 교환이 없으면 남은 프레임이 다음 TXOP 경쟁을 기다린다.
    """
    off = Simulator(_overload(multi=False, buffer_size=16)).run()
    on = Simulator(_overload(multi=True, buffer_size=16)).run()
    assert on.mean_latency("VO") < off.mean_latency("VO")
    # lifetime 폐기 수 비교(on ≤ off)는 두지 않는다 — 이 과부하에서 폐기 수는 seed에
    # 따라 18~219로 흔들리는 노이즈 수준이라 BUG-14 수정 전에도 seed 6에서 위반이었고,
    # 수정 후에는 off 쪽 지연이 줄어 seed 5에서도 뒤집혔다(81 vs 51). 이 테스트의
    # 주장은 지연 개선이지 폐기 수의 단조성이 아니다.


def test_multi_exchange_records_one_entry_per_txop_attempt():
    """기록 단위는 **다중 교환 AC의 TXOP 시도**다 (`ampdu_mpdus`와 같은 관례).

    실패한 TXOP도 0으로 기록되므로 그 AC의 TXOP 수와 길이가 맞는다. 여기서는
    full-buffer AC_BE를 꺼서 TXOP이 전부 AC_VO의 것이 되게 하고 정확히 대조한다
    (켜 두면 AC_BE TXOP이 `edca_txops`에만 잡혀 두 수가 갈라진다 — 그것이 정상이다).
    """
    sim = Simulator(_overload(multi=True, buffer_size=16, full_buffer=()))
    res = sim.run()
    for sta, stats in zip(sim.stations, res.sta_stats):
        if sta.is_ap:
            continue
        # 실행이 끝나는 순간 진행 중이던 TXOP은 아직 기록되지 않았다
        in_flight = 1 if sta.txop is not None else 0
        assert len(sta.txop_exchanges) + in_flight == (
            stats.edca_txops + stats.pedca_txops
        )
    assert sum(s.edca_txops for s in res.sta_stats) > 100, "표본이 너무 적다"
