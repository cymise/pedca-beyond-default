"""A-MPDU 집성 egress 검증 (BlockAck agreement 하).

IEEE P802.11REVmf D2.1 §9.7.3 (Table 9-769): data enabled immediate response
context의 A-MPDU는 **같은 TID·같은 BA agreement**에 속하는 QoS Data MPDU 여러 개로
구성되고 BlockAck 하나로 응답받는다. 한 A-MPDU의 모든 MPDU는 **같은 RA**여야 한다.

여기서 고정하는 성질 넷:

  1. **기본은 꺼져 있다** (`block_ack_acs` 빈 집합). 켜지 않으면 동작이 한 톨도
     바뀌지 않는다 — 발표된 두 논문의 재현 기준선이 걸려 있다.
  2. **크기 상한 셋**: 시간 예산(§10.23.2.8 ¶0), BA buffer size(§26.4.3),
     같은 RA 연속 prefix(§9.7.3).
  3. **BA 하에서는 retry-limit 폐기가 없다** (§10.23.2.12.1 ¶1). lifetime이 유일한
     폐기 경로다 (§10.25.6.7.1 ¶3). 그래서 설정이 lifetime을 강제한다.
  4. **QSRC/CW는 BA와 무관하다** (§10.23.2.2 ¶3). 따라서 11bn P-EDCA의
     QSRC[AC_VO] 게이트가 BA 모드에서도 그대로 동작한다.
"""

from __future__ import annotations

import hashlib
import json
import random

import pytest

from pedca_sim import CbrFlow, SimConfig, Simulator
from pedca_sim.config import (
    AC_LIST,
    AgileMode,
    BssConfig,
    EdcaConfig,
    PhyModel,
    TopologyConfig,
    TrafficConfig,
    apply_paper_timing,
)
from pedca_sim.edcaf import Edcaf
from pedca_sim.frames import Frame, FrameKind
from pedca_sim.phy import (
    AMPDU_DELIMITER_BYTES,
    MAX_AMPDU_LENGTH_BYTES,
    ampdu_bytes,
    ampdu_duration,
    ppdu_duration,
)
from pedca_sim.topology import MatrixPathLoss

LIFETIME = 20_000
#: 두 논문 Table 1의 AC_VO MPDU = 160 B payload + 30 B MAC header.
VO_MPDU = 190

#: **판별력 있는** MSDU 크기. 기본 PHY(MCS7/80MHz/Nss2)는 1심볼에 1225 B를 싣기
#: 때문에, 190 B MPDU는 k=6까지 A-MPDU 전체가 1심볼에 들어가 전송시간이 전부
#: 58 us로 같다 — 게다가 단일 190 B MPDU를 그냥 보낸 값과도 같다. 그 크기로
#: 길이를 검사하면 "A-MPDU 산술을 썼는가"도 "k가 몇이었는가"도 구분하지 못한다.
#: 1500 B payload(=1530 B MPDU)면 k=1,2,3이 각각 72/85/99 us로 전부 갈라진다.
BIG_MSDU = 1_500
BIG_MPDU = BIG_MSDU + 30  # + TrafficConfig.mac_header_bytes


# ======================================================================
# 도우미
# ======================================================================
def behaviour(res) -> str:
    """동작만 해싱한다 — 설정 요약이나 보고용 필드는 제외 (test_phy_simple.py와 동일)."""
    payload = [
        [s.sta_id, s.latencies, s.dropped, s.internal_collisions,
         s.external_failures, s.ds_transmitted]
        for s in res.sta_stats
    ]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def _edca(
    ba: bool = True,
    buffer_size: int = 256,
    txop_limit: int | None = None,
    lifetime: int | None = LIFETIME,
) -> EdcaConfig:
    kw: dict = {}
    if ba:
        kw["block_ack_acs"] = frozenset({"VO"})
        kw["ba_buffer_size"] = buffer_size
    if lifetime is not None:
        kw["msdu_lifetime_us"] = {"VO": lifetime}
    if txop_limit is not None:
        kw["txop_limit"] = dict(EdcaConfig().txop_limit, VO=txop_limit)
    return EdcaConfig(**kw)


def _sim(sim_time: int = 1, **kw) -> Simulator:
    kw.setdefault("num_sta", 4)
    kw.setdefault("num_vo", 2)
    kw.setdefault("num_pedca", 0)
    kw.setdefault("seed", 1)
    kw.setdefault("edca", _edca())
    return Simulator(SimConfig(sim_time=sim_time, **kw))


def _frame(
    rx: int = 0,
    payload: int | None = None,
    enqueue_time: int = 0,
    frame_id: int = 0,
    ac: str = "VO",
) -> Frame:
    return Frame(
        kind=FrameKind.DATA, tx=1, rx=rx, start_time=0, end_time=1, ac=ac,
        solicits=FrameKind.ACK, enqueue_time=enqueue_time, frame_id=frame_id,
        payload_bytes=payload,
    )


def _budget(cfg: SimConfig, ac: str = "VO") -> int:
    """A-MPDU에 허용된 시간 (us) = TXOP limit − RTS − CTS − BlockAck − 3·SIFS.

    BlockAck은 전용 길이 `block_ack_tx_time`(표준 60 µs = 56 B @ 12 Mb/s)이다 — 응답 예약과 같은 필드.
    """
    t = cfg.timing
    return (
        cfg.edca.txop_limit[ac]
        - t.rts_time - t.cts_time - t.block_ack_tx_time - 3 * t.sifs_time
    )


# ======================================================================
# 1. ampdu_duration 산술 (§9.7.1 ¶0)
# ======================================================================
def test_single_mpdu_still_carries_a_delimiter():
    """§9.7.1 ¶0: 서브프레임 = 4 B delimiter + MPDU. 1개짜리 A-MPDU도 예외가 아니다.

    즉 같은 MPDU라도 A-MPDU로 보내면 그냥 보낼 때보다 4 B 더 크다.
    """
    phy = SimConfig().phy
    assert ampdu_bytes([VO_MPDU]) == AMPDU_DELIMITER_BYTES + VO_MPDU == 194
    assert ampdu_duration([VO_MPDU], phy) == ppdu_duration(194, phy)


def test_non_final_subframes_are_padded_to_four_octets():
    """비최종 서브프레임만 4 B 경계로 패딩된다. 마지막은 패딩이 없다 (§9.7.1 ¶0).

    190 B MPDU -> 서브프레임 194 B -> 비최종이면 196 B로 패딩.
    3개면 196 + 196 + 194 = 586 B.
    """
    assert ampdu_bytes([VO_MPDU] * 3) == 196 + 196 + 194 == 586
    assert ampdu_bytes([VO_MPDU] * 2) == 196 + 194 == 390


@pytest.mark.parametrize(
    "mpdu,padded",
    [(188, 192), (189, 196), (190, 196), (191, 196), (192, 196), (193, 200)],
)
def test_padding_rounds_the_subframe_up_to_a_multiple_of_four(mpdu, padded):
    """패딩은 **서브프레임 전체**(delimiter 포함)를 4의 배수로 만든다."""
    assert ampdu_bytes([mpdu, 100]) - ampdu_bytes([100]) == padded


def test_ppdu_duration_is_computed_once_for_the_whole_ampdu():
    """A-MPDU는 PPDU 하나다 — 프리앰블도 하나뿐이다.

    MPDU마다 ppdu_duration을 부르면 프리앰블(44 us)이 k번 더해져 크게 틀린다.
    """
    phy = SimConfig().phy
    k = 256
    assert ampdu_duration([VO_MPDU] * k, phy) == ppdu_duration(
        ampdu_bytes([VO_MPDU] * k), phy
    )
    assert ampdu_duration([VO_MPDU] * k, phy) < k * ppdu_duration(VO_MPDU, phy)


def test_full_buffer_of_vo_mpdus_fits_in_the_vo_txop():
    """190 B x 256 = 50,174 B. 기본 VO TXOP limit(2080 us) 예산 안에 여유 있게 들어간다.

    -> 기본 설정에서 **개수 상한(BA buffer size)이 시간 예산보다 먼저 걸린다**는 뜻이다.
    """
    cfg = SimConfig(edca=_edca())
    assert ampdu_bytes([VO_MPDU] * 256) == 255 * 196 + 194 == 50_174
    assert ampdu_duration([VO_MPDU] * 256, cfg.phy) < _budget(cfg)


def test_byte_cap_is_documented_but_never_binding_here():
    """§26.6.1 NOTE 1 / Table 9-38의 6,500,631 B. 본 설정에서는 시간이 먼저 걸린다."""
    assert MAX_AMPDU_LENGTH_BYTES == 6_500_631
    assert ampdu_bytes([VO_MPDU] * 256) < MAX_AMPDU_LENGTH_BYTES // 100


@pytest.mark.parametrize("bad", [[], [0], [190, -1]])
def test_degenerate_mpdu_lists_are_rejected(bad):
    with pytest.raises(ValueError):
        ampdu_bytes(bad)


# ======================================================================
# 2. 팩 규칙 — 세 상한
# ======================================================================
def test_time_budget_decides_k_at_the_boundary():
    """예산 경계에서 k가 확정된다 — 하나 더 넣으면 예산을 넘는다.

    TXOP limit 300 us -> 예산 300 − 52 − 44 − 60 − 48 = 96 us. 기본 UHR MU PPDU(프리앰블 58.4 µs)에서
    190 B MPDU 12개가 86 us(2심볼), 13개가 100 us(3심볼)다.
    (옛 타이밍·옛 PPDU 식에서는 예산 133 us, 37개 126 us / 38개 140 us였다.)
    """
    sim = _sim(edca=_edca(txop_limit=300))
    cfg, sta = sim.cfg, sim.non_ap_stations[0]
    for i in range(60):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, frame_id=i))

    sizes = sta._ampdu_mpdu_sizes("VO")
    assert len(sizes) == 12
    # 경계의 tightness를 값이 아니라 성질로 못박는다
    budget = _budget(cfg)
    assert ampdu_duration(sizes, cfg.phy) <= budget
    assert ampdu_duration(sizes + [VO_MPDU], cfg.phy) > budget


def test_an_mpdu_that_fits_the_budget_exactly_is_included():
    """예산과 **정확히 같은** A-MPDU는 들어간다 (`>` 로 자르지 `>=` 로 자르지 않는다).

    위의 경계 테스트는 "예산 이하 / 하나 더하면 초과"만 보므로, 판정이 `>`인지
    `>=`인지는 구분하지 못한다 — 딱 맞는 경우가 표본에 없으면 두 규칙의 결과가
    같기 때문이다. 여기서는 등호가 성립하는 지점을 직접 만든다.

    TXOP limit 290 us -> 예산 = 290 - 52 - 44 - 60 - 48 = 86 us (BlockAck 60 µs, aSIFSTime 16 µs).
    190 B MPDU 12개 = 2,350 B → (8 × 2,350 + 16) / 9,800 → 2심볼 → 58.4 + 27.2 = **정확히 86 us**,
    13개면 2,546 B = 3심볼 = 100 us. (옛 타이밍: TXOP 239, 예산 72 us였다.)
    """
    sim = _sim(edca=_edca(txop_limit=290))
    cfg, sta = sim.cfg, sim.non_ap_stations[0]
    for i in range(30):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, frame_id=i))

    budget = _budget(cfg)
    sizes = sta._ampdu_mpdu_sizes("VO")
    assert ampdu_duration(sizes, cfg.phy) == budget, "딱 맞는 경계가 만들어지지 않았다"
    assert len(sizes) == 12
    assert ampdu_duration(sizes + [VO_MPDU], cfg.phy) > budget


def test_at_least_one_mpdu_goes_out_even_over_budget():
    """head 하나가 예산을 넘겨도 그 하나는 보낸다.

    BA가 없을 때의 기존 동작(VO는 TXOP limit을 보지 않고 항상 1프레임)과 같은 관용이다.
    그렇게 하지 않으면 큰 MSDU 하나가 큐를 영구히 막는다.
    """
    sim = _sim(edca=_edca(txop_limit=200))     # 예산 33 us < 190 B PPDU 58 us
    cfg, sta = sim.cfg, sim.non_ap_stations[0]
    for i in range(5):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, frame_id=i))

    sizes = sta._ampdu_mpdu_sizes("VO")
    assert len(sizes) == 1
    assert ampdu_duration(sizes, cfg.phy) > _budget(cfg)


def test_buffer_size_caps_k_before_the_time_budget():
    """협상된 BA buffer size가 개수 상한이다 (§26.4.3, Table 26-1: HE 최대 256).

    기본 VO TXOP에서는 190 B x 256이 예산 안에 들어가므로 이쪽이 먼저 걸린다.
    """
    sim = _sim(edca=_edca(buffer_size=256))
    sta = sim.non_ap_stations[0]
    for i in range(400):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, frame_id=i))
    assert len(sta._ampdu_mpdu_sizes("VO")) == 256


@pytest.mark.parametrize("buffer_size", [1, 3, 64])
def test_buffer_size_is_respected_exactly(buffer_size):
    sim = _sim(edca=_edca(buffer_size=buffer_size))
    sta = sim.non_ap_stations[0]
    for i in range(buffer_size + 10):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, frame_id=i))
    assert len(sta._ampdu_mpdu_sizes("VO")) == buffer_size


def test_only_the_same_ra_prefix_is_packed():
    """§9.7.3: 한 A-MPDU의 모든 MPDU는 같은 RA. **연속 prefix만** 담는다.

    중간에 다른 RA가 끼면 그 앞에서 멈춘다 — 건너뛰고 담지 않는다.
    (비연속 same-RA 팩은 Phase D2 과제. prefix 규칙이라야 성공 처리가
     popleft x k와 정확히 대응한다.)
    """
    sim = _sim()
    sta = sim.non_ap_stations[0]
    for i, rx in enumerate((sta.ap_id, sta.ap_id, 5, sta.ap_id)):
        sta.edcafs["VO"].enqueue(_frame(rx=rx, frame_id=i))
    assert len(sta._ampdu_mpdu_sizes("VO")) == 2


def test_mpdu_size_comes_from_the_queue_entry_when_it_has_one():
    """플로우 MSDU면 그 크기 + MAC 헤더. 없으면 legacy 규칙(190 B VO)."""
    sim = _sim()
    sta = sim.non_ap_stations[0]
    header = sta.bss.traffic.mac_header_bytes
    sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, payload=1000, frame_id=0))
    sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, payload=200, frame_id=1))
    assert sta._ampdu_mpdu_sizes("VO") == [1000 + header, 200 + header]


def test_a_non_vo_ba_ac_without_sized_traffic_is_refused_at_config_time():
    """크기 없는 자리표시자는 '1개일 때만' 정의된 규칙이라 집성할 수 없다.

    전에는 이 위반이 **전송 시점 RuntimeError**로 터졌다 — 설정이 틀렸다는 사실이
    시뮬레이션을 한참 돌린 뒤, 그것도 그 AC에 프레임이 실제로 쌓였을 때만 드러난다.
    설정 시점으로 끌어올렸다.
    """
    bad = dict(block_ack_acs={"BE"}, msdu_lifetime_us={"BE": LIFETIME})
    with pytest.raises(ValueError, match="트래픽 플로우"):
        BssConfig(edca=EdcaConfig(**bad))
    # 축약형(SimConfig -> resolve_bss) 경로도 같은 검사를 받는다
    with pytest.raises(ValueError, match="트래픽 플로우"):
        SimConfig(edca=EdcaConfig(**bad))
    # AC_VO는 190 B 템플릿(두 논문 Table 1)으로 메울 수 있으므로 예외다
    BssConfig(edca=_edca())
    # 크기를 들고 오는 플로우가 있으면 통과한다
    BssConfig(
        edca=EdcaConfig(**bad),
        flows=(CbrFlow(ac="BE", period_us=1_000, msdu_bytes=500),),
    )


def test_sizeless_entries_on_a_non_vo_ba_ac_are_refused_loudly():
    """설정 검사를 통과해도, 크기 없는 엔트리가 실제로 큐에 들어오면 전송 시점에 터진다.

    설정 검사는 "그 AC로 향하는 플로우가 있는가"만 본다. 다른 경로로 자리표시자가
    들어오는 경우까지 막지는 못하므로 egress 쪽 가드를 남겨 둔다 (이중 방어).
    조용히 아무 크기나 발명하면 A-MPDU 길이가 설정과 무관해진다.
    """
    bss = BssConfig(
        num_sta=4, num_vo=2, num_pedca=0,
        edca=EdcaConfig(block_ack_acs={"BE"}, msdu_lifetime_us={"BE": LIFETIME}),
        flows=(CbrFlow(ac="BE", period_us=1_000, msdu_bytes=500),),
    )
    sim = Simulator(SimConfig(sim_time=1, seed=1, bss=[bss]))
    sta = sim.non_ap_stations[0]
    sta.edcafs["BE"].enqueue(_frame(rx=sta.ap_id, ac="BE"))   # payload_bytes=None
    with pytest.raises(RuntimeError, match="payload_bytes=None"):
        sta._ampdu_mpdu_sizes("BE")


def test_ba_ac_requires_an_explicit_txop_limit():
    """BA 하에서는 TXOP limit이 A-MPDU 크기 예산 그 자체다 (§10.23.2.8 ¶0)."""
    sim = _sim()
    sta = sim.non_ap_stations[0]
    sta.bss.edca.txop_limit["VO"] = None            # 설정 후 훼손된 상황
    with pytest.raises(ValueError, match="txop_limit"):
        sta._txop_duration("VO")


def test_txop_duration_uses_the_limit_for_ba_acs_only():
    """BA가 있는 AC만 txop_limit을 읽는다. 없으면 기존 '1프레임 교환' 규칙 그대로."""
    from pedca_sim.phy import vo_txop_duration

    ba = _sim(edca=_edca()).non_ap_stations[0]
    plain = _sim(edca=EdcaConfig()).non_ap_stations[0]
    cfg = SimConfig()
    plain.edcafs["VO"].enqueue(_frame(rx=plain.ap_id))

    assert ba._txop_duration("VO") == EdcaConfig().txop_limit["VO"] == 2080
    assert plain._txop_duration("VO") == vo_txop_duration(
        VO_MPDU, cfg.phy, cfg.timing
    )


# ======================================================================
# 3. BA 실패 — retry-limit 폐기가 없다 (§10.23.2.12.1 ¶1)
# ======================================================================
def _ba_edcaf(limit: int = 7, lifetime: int | None = LIFETIME) -> Edcaf:
    return Edcaf(
        ac="VO", aifsn=2, cwmin=3, cwmax=63, short_retry_limit=limit,
        rng=random.Random(0), lifetime_us=lifetime, block_ack=True,
    )


def test_failure_under_ba_does_not_touch_the_frame_retry_count():
    """§10.23.2.12.1 ¶1: frame retry count는 BA agreement **밖**의 MSDU에만 증가한다."""
    e = _ba_edcaf(limit=2)
    for i in range(3):
        e.enqueue(_frame(frame_id=i))
    for now in range(1, 20):
        assert e.on_failure(now) is False        # 한 번도 폐기되지 않는다
    assert len(e.queue) == 3
    assert [f.retry_count for f in e.queue] == [0, 0, 0]
    assert e.tx_dropped == []


def test_failure_under_ba_still_moves_qsrc_and_cw():
    """§10.23.2.2 ¶3는 BA 여부를 조건으로 달지 않는다 — QSRC++ / CW 배증은 그대로."""
    e = _ba_edcaf()
    e.enqueue(_frame())
    e.on_failure(now=1)
    assert e.qsrc == 1
    assert e.cw == 2 * (3 + 1) - 1 == 7
    e.on_failure(now=2)
    assert (e.qsrc, e.cw) == (2, 15)


def test_lifetime_is_the_only_discard_path_under_ba():
    """§10.25.6.7.1 ¶3: lifetime을 넘긴 MPDU는 재전송하지 않는다 = 유일한 폐기 경로."""
    e = _ba_edcaf(limit=2)
    e.enqueue(_frame(enqueue_time=0, frame_id=0))
    e.enqueue(_frame(enqueue_time=LIFETIME, frame_id=1))
    for now in range(1, 10):
        e.on_failure(now)
    assert len(e.queue) == 2                       # retry로는 아무것도 안 나간다

    e.expire_lifetime(LIFETIME)
    assert [f.frame_id for f in e.queue] == [1]
    assert [f.frame_id for f in e.tx_lifetime_dropped] == [0]
    assert e.tx_dropped == []


def test_a_failed_ampdu_leaves_every_mpdu_in_the_queue():
    """전체 실패 근사: k개가 통째로 남는다 (STA 경로 전체를 태워서 확인)."""
    sim = _sim()
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    for i in range(5):
        vo.enqueue(_frame(rx=sta.ap_id, frame_id=i))

    sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    assert sta.txop is not None and sta.txop.mpdu_count == 5
    cw_before = vo.cw
    sta._complete_txop(now=500, success=False)

    assert [f.frame_id for f in vo.queue] == [0, 1, 2, 3, 4]
    assert all(f.retry_count == 0 for f in vo.queue)
    assert vo.qsrc == 1
    assert vo.cw > cw_before
    assert vo.tx_dropped == []


# ======================================================================
# 4. BA 성공 — k개 pop, 각자의 지연
# ======================================================================
def test_a_successful_ampdu_pops_exactly_k_frames():
    sim = _sim()
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    for i in range(8):
        vo.enqueue(_frame(rx=sta.ap_id, enqueue_time=100 * i, frame_id=i))

    sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    k = sta.txop.mpdu_count
    assert k == 8
    sta._complete_txop(now=1_000, success=True)

    assert not vo.queue
    assert [f.frame_id for f in vo.tx_success] == list(range(8))
    # 각 MSDU의 지연은 **자기** enqueue_time 기준이다 — 같은 A-MPDU라도 다르다
    assert [f.end_time - f.enqueue_time for f in vo.tx_success] == [
        1_000 - 100 * i for i in range(8)
    ]
    assert vo.qsrc == 0 and vo.cw == vo.cwmin


def test_on_success_count_defaults_to_one():
    """기존 호출부는 무인자다 — 기본값이 1이라 동작이 그대로여야 한다."""
    e = _ba_edcaf()
    e.enqueue(_frame(frame_id=0))
    e.enqueue(_frame(frame_id=1))
    e.on_success(now=5)
    assert [f.frame_id for f in e.tx_success] == [0]
    assert [f.frame_id for f in e.queue] == [1]


def test_on_success_stops_at_an_empty_queue():
    """k가 큐 길이보다 커도 예외 없이 있는 만큼만 pop한다."""
    e = _ba_edcaf()
    e.enqueue(_frame(frame_id=0))
    e.on_success(now=5, count=10)
    assert not e.queue and len(e.tx_success) == 1


def test_the_ampdu_solicits_a_block_ack():
    """§9.7.3: A-MPDU(data enabled immediate response)의 응답은 BlockAck이다.

    길이는 **판별력 있는 크기**로 확인한다. 190 B MPDU를 쓰면 1심볼(=1225 B)에
    k=6까지 전부 들어가서 `ampdu_duration([190]*k)`가 k와 무관하게 58 us이고,
    단일 MPDU를 그냥 보낸 `ppdu_duration(190)`과도 같다 — 길이가 정말 A-MPDU
    산술로 나왔는지 구분하지 못한다. 1530 B MPDU면 3개가 99 us이고 단일은 72 us다.
    """
    sim = _sim()
    sta = sim.non_ap_stations[0]
    for i in range(3):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, payload=BIG_MSDU, frame_id=i))
    sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    data = sta.txop.data_frame
    phy = sim.cfg.phy
    assert data.solicits is FrameKind.BLOCK_ACK
    assert data.mpdu_count == 3
    assert sta.txop.data_length == ampdu_duration([BIG_MPDU] * 3, phy)
    # 판별력 확인: 이 길이는 단일 MPDU 전송시간과 다르다
    assert sta.txop.data_length != ppdu_duration(BIG_MPDU, phy)


def test_the_ampdu_length_is_frozen_at_txop_start():
    """CTS 이후에 큐가 바뀌어도 나가는 PPDU 길이와 k는 변하지 않는다.

    다시 계산하면 RTS Duration이 보호한 구간과 실제 전송이 어긋난다.

    크기는 판별력 있는 것으로 쓴다 (`BIG_MSDU` 주석 참조). 190 B MPDU에서는
    2개짜리 A-MPDU(58 us)와 단일 MPDU(58 us)가 같은 값이라, `_service_txop`이
    길이를 `_build_data_frame`으로 다시 계산하도록 돌연변이시켜도 이 테스트가
    통과해 버린다. 1530 B MPDU면 85 us 대 72 us로 갈라진다.
    """
    sim = _sim()
    sta = sim.non_ap_stations[0]
    t, phy = sim.cfg.timing, sim.cfg.phy
    for i in range(2):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, payload=BIG_MSDU, frame_id=i))
    sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    frozen = sta.txop.data_length
    assert frozen == ampdu_duration([BIG_MPDU] * 2, phy)

    # TXOP 개시 후 프레임이 20개 더 도착한다
    for i in range(2, 22):
        sta.edcafs["VO"].enqueue(_frame(rx=sta.ap_id, payload=BIG_MSDU, frame_id=i))

    cts = Frame(kind=FrameKind.CTS, tx=sta.ap_id, rx=sta.id,
                start_time=t.rts_time, end_time=t.rts_time + t.cts_time)
    sta._on_response_received(cts.end_time, cts)
    sta._service_txop(sta.txop.next_tx_at, sim.channel)

    assert sta.txop.mpdu_count == 2
    assert sta.txop.data_frame.length == frozen
    assert sta.txop.awaiting is FrameKind.BLOCK_ACK
    # 판별력 확인: 다시 계산했다면 나왔을 두 값과 **모두** 다르다.
    #   - 큐를 다시 팩했으면 k=22       - 단일 MPDU 규칙(_build_data_frame)이면 1개
    assert frozen != ampdu_duration([BIG_MPDU] * 22, phy)
    assert frozen != ppdu_duration(BIG_MPDU, phy)


# ======================================================================
# 5. 설정 검증
# ======================================================================
def test_ba_without_lifetime_is_rejected():
    """BA 하에서는 lifetime이 유일한 폐기 경로다 — 없으면 큐가 무한히 자란다."""
    with pytest.raises(ValueError, match="lifetime"):
        EdcaConfig(block_ack_acs=frozenset({"VO"}))


def test_ba_requires_a_lifetime_for_every_ba_ac():
    with pytest.raises(ValueError, match="'VI'"):
        EdcaConfig(
            block_ack_acs=frozenset({"VO", "VI"}), msdu_lifetime_us={"VO": LIFETIME}
        )


def test_unknown_ac_in_block_ack_acs_is_rejected():
    with pytest.raises(ValueError, match="AC가 아니다"):
        EdcaConfig(
            block_ack_acs=frozenset({"PEDCA"}), msdu_lifetime_us={"VO": LIFETIME}
        )


@pytest.mark.parametrize("bad", [0, -1, 257, 1024])
def test_ba_buffer_size_range_is_enforced(bad):
    """§26.4.3 / Table 26-1: HE STA의 BA buffer size 상한은 256이다."""
    with pytest.raises(ValueError, match="ba_buffer_size"):
        EdcaConfig(
            block_ack_acs=frozenset({"VO"}), msdu_lifetime_us={"VO": LIFETIME},
            ba_buffer_size=bad,
        )


@pytest.mark.parametrize("good", [1, 64, 256])
def test_valid_buffer_sizes_are_accepted(good):
    EdcaConfig(
        block_ack_acs=frozenset({"VO"}), msdu_lifetime_us={"VO": LIFETIME},
        ba_buffer_size=good,
    )


def test_a_plain_set_is_normalised_to_a_frozenset():
    """`{"VO"}` 로 줘도 되게 한다 — 설정을 쓰다가 걸려 넘어질 이유가 없다."""
    edca = EdcaConfig(block_ack_acs={"VO"}, msdu_lifetime_us={"VO": LIFETIME})
    assert edca.block_ack_acs == frozenset({"VO"})
    assert isinstance(edca.block_ack_acs, frozenset)


def test_with_agile_mode_preserves_the_ba_settings():
    """에이전트가 런타임에 만드는 사본에서 집성이 조용히 꺼지면 안 된다."""
    cfg = SimConfig(edca=_edca(buffer_size=32))
    clone = cfg.with_agile_mode(AgileMode.HIGH)
    assert clone.edca.block_ack_acs == frozenset({"VO"})
    assert clone.edca.ba_buffer_size == 32


def test_config_summary_exposes_the_ba_settings():
    sim = _sim(edca=_edca(buffer_size=64))
    assert sim.config_summary()["block_ack_acs"] == [["VO"]]
    assert sim.config_summary()["ba_buffer_size"] == [64]


# ======================================================================
# 6. 기본 off 보존 — 하드 제약
# ======================================================================
def test_block_ack_is_off_by_default():
    assert EdcaConfig().block_ack_acs == frozenset()
    sim = _sim(edca=EdcaConfig())
    for sta in sim.stations:
        assert sta._ba_acs == frozenset()
        assert sta.ampdu_mpdus == []
        for ac in AC_LIST:
            assert sta.edcafs[ac].block_ack is False


def test_default_run_emits_only_single_mpdu_frames():
    """기본 설정에서는 모든 DATA PPDU가 MPDU 1개다 (집성 경로가 아예 안 돈다)."""
    from pedca_sim.config import TraceConfig

    sim = Simulator(SimConfig(
        sim_time=80_000, num_sta=6, num_vo=3, num_pedca=1, seed=1,
        trace=TraceConfig(frames=True),
    ))
    sim.run()
    data = [f for f in sim.trace.frames if f.kind == "data"]
    assert data
    assert {f.mpdu_count for f in data} == {1}
    assert all(s.ampdu_mpdus == [] for s in sim.stations)


# ======================================================================
# 7. 시뮬레이션 통합 — 집성이 실제로 발동한다
# ======================================================================
def _overload(ba: bool, lifetime: int | None = LIFETIME, seed: int = 5, **kw) -> SimConfig:
    """AC_VO 도착 간격을 300~400 us로 줄여 큐를 일부러 밀리게 한다.

    docs/DESIGN-traffic.md §4b(1)의 실측 설정이다 — 집성이 없으면 이 부하에서
    지연이 100 ms 규모로 발산한다.
    """
    return SimConfig(
        sim_time=300_000, num_sta=8, num_vo=8, num_pedca=2, seed=seed,
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
        edca=_edca(ba=ba, lifetime=lifetime),
        **kw,
    )


def test_aggregation_fires_under_overload():
    sim = Simulator(_overload(ba=True))
    sim.run()
    ks = [k for s in sim.non_ap_stations for k in s.ampdu_mpdus]
    assert ks, "BA를 켰는데 A-MPDU TXOP이 한 번도 없다"
    assert max(ks) > 1, "집성이 한 번도 2개 이상을 묶지 못했다"
    assert sum(ks) / len(ks) > 2.0


def test_aggregation_collapses_the_queueing_delay():
    """같은 부하에서 BA를 켜면 평균 지연이 급감한다 — 집성 부재가 지연의 원인이었다."""
    off = Simulator(_overload(ba=False)).run()
    on = Simulator(_overload(ba=True)).run()
    # 실측(seed 5): 평균 19,169 -> 4,380 us, 성공 587 -> 6,735 건.
    assert on.mean_latency("VO") < off.mean_latency("VO") / 4
    assert len(on.latencies("VO")) > 8 * len(off.latencies("VO"))
    # lifetime 폐기도 함께 무너진다 — 밀려서 늙어 죽던 프레임이 실제로 나간다.
    assert on.summary()["lifetime_dropped"] < off.summary()["lifetime_dropped"] / 10


def test_under_ba_no_frame_is_dropped_by_the_retry_limit():
    """폐기는 전부 lifetime 경로로만 잡혀야 한다 (§10.23.2.12.1 ¶1)."""
    on = Simulator(_overload(ba=True)).run()
    assert all(s.dropped["VO"] == 0 for s in on.sta_stats)


def test_lifetime_still_bounds_the_delay_under_ba():
    """성공 프레임의 지연 상한 = lifetime + TXOP 1회 길이.

    A-MPDU를 시작할 수 있는 것은 같은 틱에 만료 검사를 통과한 프레임뿐이므로
    시작 시점의 나이 < lifetime 이고, 거기에 TXOP 하나가 더해진 것이 최대다.
    """
    cfg = _overload(ba=True)
    res = Simulator(cfg).run()
    assert max(res.latencies("VO")) <= LIFETIME + cfg.edca.txop_limit["VO"]


# ======================================================================
# 8. P-EDCA 상호작용 — 게이트는 BA 모드에서도 동작한다
# ======================================================================
def test_the_qsrc_gate_still_fires_under_ba():
    """BA 실패도 on_failure를 타므로 QSRC[AC_VO]가 오르고 P-EDCA 게이트가 열린다.

    (§10.23.2.2 ¶3는 BA 여부와 무관하고, D2.0 §9.4.2.360.3의 게이트는 QSRC 기준이다.)
    손실을 만들기 위해 히든 노드를 둔다.
    """
    cfg = _overload(ba=True, seed=3, num_hidden=3)
    cfg.num_pedca = 4
    sim = Simulator(cfg)
    res = sim.run()
    assert sum(s.ds_transmitted for s in res.sta_stats) > 0
    assert sum(s.pedca_txops for s in res.sta_stats) > 0


def test_ba_does_not_strand_a_pedca_sta():
    """집성으로 큐가 한꺼번에 비어도 short contention에서 빠져나온다."""
    cfg = _overload(ba=True, seed=7, num_hidden=2)
    cfg.num_pedca = 4
    sim = Simulator(cfg)
    sim.run()
    for sta in sim.non_ap_stations:
        assert sta.edcafs["VO"].tx_success, f"STA{sta.id} 가 한 번도 성공하지 못했다"
        for ac in ("VI", "BE", "BK"):
            if sta.edcafs[ac].suspended:
                assert sta.pedca.contending, (
                    f"STA{sta.id} {ac} 가 contention 밖에서 suspended로 남았다"
                )


# ======================================================================
# 9. PHY 모델과의 직교성
# ======================================================================
#: AP + 10 STA. 손실 0 행렬 = 전원 상호 가청 = ideal (docs/DESIGN-phy-topology.md 4절).
_ZERO_LOSS = TopologyConfig(path_loss=MatrixPathLoss([[0.0] * 11 for _ in range(11)]))


def _three_models(seed: int, ba: bool, arrival: tuple[int, int],
                  paper: bool = False) -> dict[str, str]:
    """`paper=True`면 재현 프리셋(`apply_paper_timing`, 옛 타이밍)으로 돈다."""
    base = dict(
        sim_time=200_000, num_sta=10, num_vo=4, num_pedca=2, seed=seed,
        traffic=TrafficConfig(vo_arrival_min=arrival[0], vo_arrival_max=arrival[1]),
        edca=_edca(ba=ba),
    )
    timed = apply_paper_timing if paper else (lambda cfg: cfg)
    return {
        "ideal": behaviour(Simulator(timed(SimConfig(phy_model=PhyModel.IDEAL, **base))).run()),
        "simple": behaviour(Simulator(timed(
            SimConfig(phy_model=PhyModel.SIMPLE, topology=_ZERO_LOSS, **base))).run()),
        "precise": behaviour(Simulator(timed(
            SimConfig(phy_model=PhyModel.PRECISE, topology=_ZERO_LOSS, **base))).run()),
    }


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_all_three_models_agree_with_ba_on_at_the_paper_load(seed):
    """두 논문의 부하(AC_VO U[10,22] ms)에서는 세 모델이 완전히 일치한다.

    tests/test_phy_precise.py::test_precise_matches_simple_without_path_loss 의
    기준선에 BA on을 얹은 것이다. 집성을 켜도 그 기준선이 깨지지 않아야 한다.

    precise == ideal은 불변식이 아니라 seed 표본이다(GUIDE §9 잔여 ①, precise의 중간 잠금) —
    그 기준선을 세운 **옛 타이밍(재현 프리셋)** 으로 본다. 표준 타이밍(2026-11-23)에서는
    seed 1·2가 그 기전으로 갈라진다. simple == ideal은 두 타이밍 모두에서 성립해야 한다.
    """
    h = _three_models(seed, ba=True, arrival=(10_000, 22_000), paper=True)
    assert h["simple"] == h["ideal"]
    assert h["precise"] == h["ideal"]
    standard = _three_models(seed, ba=True, arrival=(10_000, 22_000))
    assert standard["simple"] == standard["ideal"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_zero_path_loss_still_reproduces_ideal_when_aggregation_fires(seed):
    """과부하 + 집성이 실제로 발동하는 구간에서도 `simple`은 `ideal`과 완전히 같다.

    이것이 하드 기준선이다 (docs/DESIGN-phy-topology.md 4절: "ideal이 simple의
    특수 경우로 흡수되지 않으면 어딘가 틀린 것이다"). A-MPDU로 DATA PPDU가
    10배 길어져도 센싱·수신 판정에 새로 관여하는 것이 없어야 한다.
    """
    h = _three_models(seed, ba=True, arrival=(300, 400))
    assert h["simple"] == h["ideal"]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ba_does_not_change_which_models_agree(seed):
    """집성은 PHY 모델과 **직교**한다 — 켜고 끄는 것이 모델 간 일치 여부를 바꾸지 않는다.

    `precise`는 부하가 오르면 `simple`과 갈라진다. **BA와 무관한 기존 성질**이다:
    no-restart 고정(설계안 2.2 b) 때문에, 먼저 잡은 프레임이 끝난 뒤 남은 구간만
    보고 두 번째 프레임을 복조 성공으로 판정할 수 있기 때문이다. 프레임이 길수록
    이 상황이 잦아지므로 A-MPDU가 갈라짐을 **증폭**하지만 원인은 아니다.
    실제로 같은 부하에서 BA를 꺼도 똑같이 갈라진다 — 그것을 여기서 못박는다.
    """
    overload = (300, 400)
    off, on = (
        _three_models(seed, ba=False, arrival=overload),
        _three_models(seed, ba=True, arrival=overload),
    )
    for pair in (("simple", "ideal"), ("precise", "ideal")):
        a, b = pair
        assert (off[a] == off[b]) is (on[a] == on[b]), (
            f"BA on/off가 {a} vs {b} 의 일치 여부를 바꿨다"
        )


# ======================================================================
# 10. 기록 (trace)
# ======================================================================
def test_trace_records_the_mpdu_count():
    from pedca_sim.config import TraceConfig

    cfg = _overload(ba=True)
    cfg.sim_time = 60_000
    cfg.trace = TraceConfig(frames=True)
    sim = Simulator(cfg)
    sim.run()
    data = [f for f in sim.trace.frames if f.kind == "data"]
    assert any(f.mpdu_count > 1 for f in data)
    # 데이터가 아닌 프레임은 전부 1이다
    assert all(f.mpdu_count == 1 for f in sim.trace.frames if f.kind != "data")
