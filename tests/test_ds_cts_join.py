"""DS-CTS 합류 가정 제거 (결정 134, 2026-11-23) — 장면 시험.

P802.11bn D2.1 §37.2.2 ¶1: "To start the P-EDCA contention, the P-EDCA STA shall transmit a DS-CTS frame at a P-EDCA
slot boundary." DS-CTS를 보내지 않은 STA는 받은 DS-CTS의 Duration(81 µs)으로 NAV를 건다. 옛 모델링 가정(받은 P-EDCA
STA가 NAV 없이 합류)은 호환 플래그 `PedcaConfig.legacy_ds_cts_join`에만 남고, 재현 경로(`paper_compat_pedca`,
`apply_paper_timing`)가 켠다.

장면: AP + P-EDCA STA A, B + 비 P-EDCA STA L. CWds 2. A가 DSr 0 슬롯(t = 34 = AIFSN 2 × 9 + 16)에 DS-CTS [34, 78)를
보낸다. B는 DSr 2(슬롯 경계 52)를 뽑아 두었으나 A의 DS-CTS가 먼저 매체를 잡는다(CCA 4 µs 뒤 38부터 busy).
"""
from __future__ import annotations

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    TrafficConfig,
    apply_paper_timing,
    paper_compat_pedca,
)
from pedca_sim.frames import Frame, FrameKind

DS_START, DS_LEN, DS_DURATION = 34, 44, 81
DS_END = DS_START + DS_LEN               # 78
NAV_END = DS_END + DS_DURATION           # 159


def _scene(join: bool, until: int = 400) -> dict:
    pedca = PedcaConfig(require_qsrc_gate=False, cwds=2, randomize_ds_slot=True, legacy_ds_cts_join=join)
    sim = Simulator(SimConfig(
        sim_time=1, seed=1, strict_standard=False, phy=PhyConfig(),
        bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=2, edca=EdcaConfig(), pedca=pedca,
                       traffic=TrafficConfig(full_buffer_acs=()))],
    ))
    ap, a, b, listener = sim.stations
    assert (a.pedca_enabled, b.pedca_enabled, listener.pedca_enabled) == (True, True, False)
    ch = sim.channel
    for s in (a, b, listener):
        s.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=s.id, rx=ap.id, start_time=0, end_time=1,
                                     ac="VO", solicits=FrameKind.ACK, payload_bytes=160))
        s.edcafs["VO"].backoff = 60          # EDCA 경로가 끼어들지 않게(AIFS 34 + 60 슬롯 > 장면 길이)
    b.pedca.ds_slot = 2                      # DSr 2 — 슬롯 경계 2 + 2 = AIFSN 4 → 52
    sent = []
    joined_at = None
    for now in range(until):
        if now == DS_START:
            a._transmit_ds_cts(now, ch)      # A는 DSr 0 슬롯에 보낸다(이후 A는 몰지 않는다)
        for s in (ap, b, listener):
            was = s.pedca.contending
            s.update(now, ch)
            if s is b and s.pedca.contending and not was and joined_at is None:
                joined_at = now
        for f in ch.active_frames(now):
            if f.start_time == now and f.tx == b.id:
                sent.append((now, f.kind))
        ch.prune(now)
    return dict(b=b, listener=listener, ap=ap, sent=sent, joined_at=joined_at)


def test_a_pedca_sta_that_did_not_send_a_ds_cts_sets_nav_and_stays_out():
    """표준(기본): B는 A의 DS-CTS를 받아 NAV(끝 78 + 81 = 159)를 걸고 그 경쟁에 끼지 않는다. NAV가 끝난 뒤 매체가
    idle이면 다음 P-EDCA 슬롯 경계(159 + (2 + 2) × 9 + 16 = 211)에서 **자기 DS-CTS**로 경쟁을 시작한다."""
    o = _scene(join=False)
    b = o["b"]
    assert o["sent"] and o["sent"][0] == (NAV_END + (2 + 2) * 9 + 16, FrameKind.DS_CTS)
    assert o["joined_at"] == NAV_END + (2 + 2) * 9 + 16          # 자기 DS-CTS를 내보내는 틱에 경쟁에 들어간다
    assert not any(t < NAV_END for t, _k in o["sent"])           # NAV 동안 아무것도 보내지 않는다
    assert b.pedca.psrc == 1 and b.pedca.ds_transmitted == 1
    # 비 P-EDCA STA와 AP는 예전과 같이 NAV를 건다.
    assert o["listener"].nav_until >= NAV_END and o["ap"].nav_until >= NAV_END


def test_nav_from_the_received_ds_cts_is_exactly_its_duration():
    """B의 NAV 끝 = 받은 DS-CTS 끝 + Duration 81 µs (그 뒤 B 자신의 DS-CTS가 NAV를 다시 늘리지는 않는다 — 자기 프레임)."""
    o = _scene(join=False, until=DS_END + 1)
    assert o["b"].nav_until == NAV_END
    assert o["b"].pedca.contending is False and o["joined_at"] is None


def test_the_legacy_join_flag_restores_the_old_assumption():
    """호환 플래그(재현 전용): B는 NAV 없이 A의 경쟁에 합류한다(DS-CTS 끝 78에 contending, DS-CTS를 보내지 않음)."""
    o = _scene(join=True, until=DS_END + 1)
    b = o["b"]
    assert o["joined_at"] == DS_END and b.pedca.contending is True
    assert b.nav_until == 0 and b.pedca.ds_transmitted == 0
    assert o["listener"].nav_until == NAV_END   # 비 P-EDCA STA는 그대로 NAV


def test_reproduction_paths_turn_the_legacy_join_on_and_the_default_is_standard():
    assert PedcaConfig().legacy_ds_cts_join is False
    assert paper_compat_pedca().legacy_ds_cts_join is True
    cfg = apply_paper_timing(SimConfig(sim_time=1))
    assert cfg.pedca.legacy_ds_cts_join is True
    sim = Simulator(cfg)
    assert all(s.pedca_params.legacy_ds_cts_join for s in sim.stations)
    assert Simulator(SimConfig(sim_time=1)).config_summary()["legacy_ds_cts_join"] == [False]
    assert sim.config_summary()["legacy_ds_cts_join"] == [True]


@pytest.mark.parametrize("join", [False, True], ids=["standard", "legacy"])
def test_same_slot_senders_still_contend_together(join):
    """같은 P-EDCA 슬롯 경계에서 함께 DS-CTS를 보낸 STA들은 각자 자기 송신으로 경쟁에 들어간다(두 경로 같음)."""
    pedca = PedcaConfig(require_qsrc_gate=False, legacy_ds_cts_join=join)
    sim = Simulator(SimConfig(
        sim_time=1, seed=1, strict_standard=False,
        bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=2, edca=EdcaConfig(), pedca=pedca,
                       traffic=TrafficConfig(full_buffer_acs=()))],
    ))
    ap, a, b, _l = sim.stations
    ch = sim.channel
    for s in (a, b):
        s.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=s.id, rx=ap.id, start_time=0, end_time=1,
                                     ac="VO", solicits=FrameKind.ACK, payload_bytes=160))
        s.edcafs["VO"].backoff = 60
    for now in range(DS_END + 1):
        for s in (ap, a, b):
            s.update(now, ch)
        ch.prune(now)
    assert a.pedca.ds_transmitted == b.pedca.ds_transmitted == 1
    assert a.pedca.contending and b.pedca.contending
    assert a.nav_until == b.nav_until == 0       # 같은 파형은 자기 송신에 묻혀 서로 NAV를 걸지 않는다
    assert ap.nav_until == DS_START + DS_LEN + DS_DURATION
