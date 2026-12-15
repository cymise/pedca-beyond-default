"""표준 타이밍 정렬(2026-11-23, 결정 126, 127, 129, 130)의 고정과 깨뜨리기 패스.

무엇을 고정하나 (docs/AUDIT-timing-2026-11-23.md 1–7번 + 결정 130):

  1. 기본값 = 표준: aSIFSTime 16, PIFS 25, EIFS의 AckTxTime 44(6 Mb/s), BlockAck 60(56 B @ 12 Mb/s),
     응답 타임아웃 = aSIFSTime + aSlotTime + aRxPHYStartDelay. 옛 값은 `paper_timing()`에만 있다.
  2. 제어 프레임 길이를 non-HT TXTIME 식(REVmf §17.4.3 식 (17-29))으로 다시 계산해 필드와 맞춘다.
  3. 데이터 PPDU 길이 모델(phy.py `DataPpduModel`): UHR MU(기본)·HE SU·옛 식의 프리앰블, SERVICE 16 비트,
     LDPC 여분 심볼, 역함수(`bytes_for_duration`) 정합, 단조성, UHR aRxPHYStartDelay.
  4. 깨뜨리기:
     - RTS 충돌 뒤 첫 송신 가능 시각 — 당사자 79 µs, 제3자 94 µs (VO AIFSN 2, S 16, CTSTimeout 45 µs —
       결정 132; 감사 §3.3 표준 열은 24 µs로 83 µs였다).
       옛 타이밍은 85 / 76 그대로(재현 프리셋).
     - 타임아웃 구간 안에 PHY-RXSTART가 있으면 PHY-RXEND까지 기다린다(§10.3.2.9 ¶4).
     - DS-CTS 81 µs NAV가 P-EDCA 최대 카운트다운을 덮는 부등식(bn D2.1 §37.2.2 NOTE 1).
     - TXOP 예산·RTS Duration·DATA Duration이 BlockAck 새 길이와 어긋나지 않는다(실행 전수 검사).
  5. config_summary의 타이밍 키, 0932 프리셋의 DS Duration 81, CLI `--paper-model`.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from pedca_sim import BssConfig, SimConfig, Simulator
from pedca_sim.config import (
    PPDU_MODEL_NAMES,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    TimingConfig,
    TrafficConfig,
    apply_paper_timing,
    non_ht_txtime_us,
    paper_timing,
)
from pedca_sim.frames import Frame, FrameKind
from pedca_sim.phy import (
    PPDU_MODELS,
    UhrMuPpdu,
    bytes_for_duration,
    data_ppdu_model,
    ldpc_nsym,
    phy_data_rate_mbps,
    ppdu_duration,
    preamble_duration,
)
from pedca_sim.scenarios import intel_1144_config, tgbn_0932_config

UHR = PhyConfig()
HE = PhyConfig(ppdu_model="he_su")
OLD = PhyConfig(ppdu_model="he_su_legacy_v2")


# ======================================================================
# 1. 기본값 = 표준, 옛 값은 재현 프리셋에만
# ======================================================================
def test_timing_defaults_are_the_standard_values():
    t = TimingConfig()
    assert (t.slot_time, t.sifs_time, t.pifs_time) == (9, 16, 25)
    assert t.pifs_time == t.sifs_time + t.slot_time            # REVmf 식 (10-5)
    assert (t.ack_tx_time, t.eifs_ack_tx_time, t.block_ack_tx_time) == (32, 44, 60)
    assert (t.rts_time, t.cts_time, t.rx_phy_start_delay) == (52, 44, 24)
    assert t.legacy_response_timeout is False
    assert t.eifs_minus_difs() == 16 + 44
    # non-HT 응답 대기의 aRxPHYStartDelay 20 µs(결정 132, REVmf §6.7.4.4 → OFDM Table 17-25)
    assert t.response_rx_phy_start_delay == 20
    assert t.response_timeout() == t.response_timeout("non_ht") == 16 + 9 + 20 == 45
    assert t.rx_phy_start_delay_for("he") == 24


def test_paper_timing_keeps_the_two_papers_table_1():
    p = paper_timing()
    assert (p.sifs_time, p.pifs_time, p.ack_tx_time) == (13, 22, 32)
    # V2의 옛 단순화: EIFS·BA가 Ack 길이를 재사용, 옛 응답 타임아웃
    assert (p.eifs_ack_tx_time, p.block_ack_tx_time, p.legacy_response_timeout) == (32, 32, True)


def test_apply_paper_timing_switches_timing_and_ppdu_formula_only():
    cfg = SimConfig(sim_time=1, phy=PhyConfig(mcs=9, bandwidth_mhz=40))
    assert apply_paper_timing(cfg) is cfg
    assert cfg.timing == paper_timing()
    assert cfg.phy.ppdu_model == "he_su_legacy_v2"
    assert (cfg.phy.mcs, cfg.phy.bandwidth_mhz) == (9, 40)   # 나머지 PHY 필드는 그대로


# ======================================================================
# 2. 제어 프레임 길이 — non-HT TXTIME 식으로 다시 계산
# ======================================================================
@pytest.mark.parametrize("nbytes,rate,expected", [
    (14, 6, 44), (14, 12, 32), (14, 24, 28),     # Ack/CTS — REVmf Table 10-8 44/32/28
    (20, 6, 52),                                  # RTS
    (32, 12, 44), (32, 24, 32),                   # Compressed BA 비트맵 8 B — Table 10-8 44/32
    (56, 12, 60), (56, 24, 40), (56, 6, 100),     # Compressed BA 비트맵 32 B (감사 §2.1 표)
])
def test_non_ht_txtime_matches_the_audit_table(nbytes, rate, expected):
    assert non_ht_txtime_us(nbytes, rate) == expected


def test_timing_fields_follow_one_rate_assumption():
    """BSSBasicRateSet {6, 12}: RTS·CTS 6 Mb/s, Ack·BA 12 Mb/s, EIFS의 Ack은 최저 필수 6 Mb/s."""
    t = TimingConfig()
    assert t.rts_time == non_ht_txtime_us(20, 6)
    assert t.cts_time == non_ht_txtime_us(14, 6)
    assert t.ack_tx_time == non_ht_txtime_us(14, 12)
    assert t.block_ack_tx_time == non_ht_txtime_us(56, 12)
    assert t.eifs_ack_tx_time == non_ht_txtime_us(14, 6)


# ======================================================================
# 3. 데이터 PPDU 길이 모델
# ======================================================================
def test_model_registry_and_config_names_agree():
    assert set(PPDU_MODELS) == set(PPDU_MODEL_NAMES)
    assert PhyConfig().ppdu_model == "uhr_mu"
    with pytest.raises(ValueError, match="ppdu_model"):
        PhyConfig(ppdu_model="eht_mu")


def test_uhr_preamble_and_uhr_sig_symbols():
    """bn D2.1 Table 38-19, 38-31, 38-84, §38.3.15.7.2: N_UHR-SIG = MCS 0 → 2, MCS 1·3 → 1."""
    m = data_ppdu_model(UHR)
    assert isinstance(m, UhrMuPpdu)
    assert [UhrMuPpdu.n_uhr_sig(PhyConfig(uhr_sig_mcs=k)) for k in (0, 1, 3)] == [2, 1, 1]
    assert m.preamble_exact(UHR) == Fraction(584, 10)        # 8+8+4+4+8+2×4+4+2×7.2
    assert m.preamble_exact(PhyConfig(uhr_sig_mcs=1)) == Fraction(544, 10)
    assert m.preamble_exact(PhyConfig(spatial_streams=1)) == Fraction(512, 10)
    assert preamble_duration(UHR) == 59                      # 보고용 올림
    assert preamble_duration(HE) == preamble_duration(OLD) == 44
    with pytest.raises(ValueError, match="uhr_sig_mcs"):
        PhyConfig(uhr_sig_mcs=2)


def test_uhr_rx_phy_start_delay_follows_table_38_61():
    t = TimingConfig()
    assert data_ppdu_model(UHR).rx_phy_start_delay_us(UHR, t) == 32 + 4 * 2 == 40
    assert data_ppdu_model(PhyConfig(uhr_sig_mcs=3)).rx_phy_start_delay_us(
        PhyConfig(uhr_sig_mcs=3), t) == 36
    assert data_ppdu_model(HE).rx_phy_start_delay_us(HE, t) == 24
    with pytest.raises(NotImplementedError):
        t.rx_phy_start_delay_for("uhr")


def test_data_rate_is_unchanged_by_the_format():
    """UHR-MCS 7, 996-tone RU, 2 SS, GI 0.8 = 720.6 Mb/s (bn Table 38-70) — HE와 같은 값."""
    for phy in (UHR, HE, OLD):
        assert phy_data_rate_mbps(phy) == pytest.approx(720.6, abs=0.1)


def test_service_bits_add_a_symbol_at_the_boundary():
    """1,225 B = 9,800 비트 = N_DBPS 정확히 1심볼. SERVICE 16 비트가 붙으면 2심볼이다."""
    assert ppdu_duration(1225, OLD) == 44 + 14     # 옛 식: 1심볼, 13.6을 부동소수 올림
    assert ppdu_duration(1225, HE) == 44 + 28      # ⌈27.2⌉ — 2심볼
    assert ppdu_duration(1223, HE) == 44 + 28      # 9,784 + 16 = 9,800 → a_init 4, LDPC 여분 심볼 → 2심볼
    assert ppdu_duration(800, HE) == 44 + 14       # 6,416 비트 → a_init 3, 여분 구간은 심볼 안에서만


def test_ldpc_extra_symbol_fires_only_when_the_last_symbol_is_full():
    """1,174 B A-MPDU: 9,408 비트 → a_init 4, LDPC 여분 조건 참 → 2심볼 (REVmf 식 (27-71))."""
    coding = data_ppdu_model(UHR).coding(UHR)
    assert coding[:4] == (9800, 11760, 2400, 2880)
    assert ldpc_nsym(1174, *coding) == 2
    assert ldpc_nsym(600, *coding) == 1          # 4,816 비트 — a_init 3, 심볼 안 는다
    assert ppdu_duration(1174, UHR) == 86        # 58.4 + 2 × 13.6


def test_the_legacy_formula_keeps_its_float_rounding():
    """옛 식은 13.600000000000001을 곱해 올린다 — 15심볼이 205 µs(정확히는 204). 재현용이라 고치지 않는다."""
    nbytes = 15 * 9800 // 8                     # 정확히 15심볼
    assert ppdu_duration(nbytes, OLD) == 44 + 205
    assert ppdu_duration(nbytes - 2, HE) == 44 + 204   # 표준 모델은 분수로 정확히 (SERVICE 몫 2 B 뺌)


@pytest.mark.parametrize("phy", [UHR, HE, OLD, PhyConfig(bandwidth_mhz=20),
                                 PhyConfig(mcs=9), PhyConfig(packet_extension_us=16)],
                         ids=["uhr", "he", "old", "uhr20", "uhr_mcs9", "uhr_pe16"])
def test_bytes_for_duration_is_the_exact_inverse(phy):
    """`bytes_for_duration(d)`는 d 안에 드는 **최대** 바이트 수다 — full buffer 프레임과 예산이 기대는 성질."""
    for budget in range(60, 6000, 37):
        n = bytes_for_duration(budget, phy)
        if n == 0:
            continue
        assert ppdu_duration(n, phy) <= budget
        assert ppdu_duration(n + 1, phy) > budget, (budget, n)


@pytest.mark.parametrize("phy", [UHR, HE], ids=["uhr", "he"])
def test_ppdu_duration_is_monotonic_across_extra_symbols(phy):
    prev = 0
    for nbytes in range(1, 30_000, 7):
        cur = ppdu_duration(nbytes, phy)
        assert cur >= prev, nbytes
        prev = cur


def test_packet_extension_is_a_plain_additive_field():
    assert ppdu_duration(1500, PhyConfig(packet_extension_us=8)) == ppdu_duration(1500, UHR) + 8
    with pytest.raises(ValueError, match="T_PE"):
        PhyConfig(ppdu_model="he_su", packet_extension_us=20)    # HE는 16까지
    with pytest.raises(ValueError, match="T_PE"):
        PhyConfig(ppdu_model="he_su_legacy_v2", packet_extension_us=4)


# ======================================================================
# 4a. RTS 충돌 뒤 첫 송신 가능 시각 — 감사 §3.3
# ======================================================================
def _collision_scene(timing: TimingConfig, party_backoff: int, third_backoff: int,
                     extra_frame: Frame | None = None) -> dict:
    """AP + A, B, C (전원 VO, P-EDCA 없음, ideal). A와 B가 t=0에 RTS [0,52)로 충돌한다.

    C는 VO 프레임을 백오프 `third_backoff`로 들고 있다(충돌 RTS를 FCS 오류로 받는 제3자).
    A의 실패가 선언되면 A의 백오프를 `party_backoff`로, B는 길게(50) 둔다. 처음 나가는 새 송신의
    시각과 송신자, A의 실패 선언 시각을 돌려준다. `extra_frame`이 있으면 그 시각에 채널에 넣는다.
    """
    sim = Simulator(SimConfig(
        sim_time=1, seed=1, timing=timing, phy=PhyConfig(),
        bss=[BssConfig(num_sta=3, num_vo=3, num_pedca=0, edca=EdcaConfig(),
                       pedca=PedcaConfig(enabled=False),
                       traffic=TrafficConfig(full_buffer_acs=()))],
    ))
    ap, a, b, c = sim.stations
    ch = sim.channel
    for s in (a, b, c):
        s.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=s.id, rx=ap.id, start_time=0,
                                     end_time=1, ac="VO", solicits=FrameKind.ACK,
                                     payload_bytes=160))
    c.edcafs["VO"].backoff = third_backoff
    a._start_txop(0, "VO", ch, via_pedca=False)
    b._start_txop(0, "VO", ch, via_pedca=False)
    a_fail = None
    failed: set[int] = set()
    seen = {s.id: [] for s in (a, b, c)}
    for now in range(0, 400):
        if extra_frame is not None and now == extra_frame.start_time:
            ch.transmit(extra_frame)
        for s in (ap, a, b, c):
            had = s.txop is not None
            s.update(now, ch)
            if had and s.txop is None and s.id not in failed and s in (a, b):
                failed.add(s.id)            # 첫 충돌의 실패 선언 — 이 틱에 끝났다
                if s is a:
                    a_fail = now
                    a.edcafs["VO"].backoff = party_backoff
                else:
                    s.edcafs["VO"].backoff = 50
        for f in ch.active_frames(now):
            if f.start_time == now and f.tx in seen and f.kind is FrameKind.RTS and now > 0:
                seen[f.tx].append(now)
        ch.prune(now)
    firsts = sorted((times[0], sid) for sid, times in seen.items() if times)
    return dict(a_fail=a_fail, first=firsts[0] if firsts else None,
                ids={"A": a.id, "B": b.id, "C": c.id}, c_eifs=c.medium.use_eifs)


def test_after_an_rts_collision_the_party_goes_first_at_79_us():
    """표준: 당사자 = CTSTimeout 끝(52 + 45 = 97) + AIFS 34 = 131 → 충돌 끝에서 **79 µs**.

    REVmf §10.3.2.9 ¶4(CTSTimeout = S + σ + aRxPHYStartDelay, non-HT 응답이라 20 µs — 결정 132),
    §10.23.2.4 c)1)(타임아웃 끝 + AIFS).
    """
    o = _collision_scene(TimingConfig(), party_backoff=0, third_backoff=0)
    assert o["a_fail"] == 52 + 45
    assert o["first"] == (52 + 79, o["ids"]["A"])


def test_after_an_rts_collision_the_third_party_waits_94_us():
    """표준: 제3자 = EIFS − DIFS + AIFS = 16 + 44 + 34 = 94 µs (§10.23.2.4 b), 식 (10-7))."""
    o = _collision_scene(TimingConfig(), party_backoff=50, third_backoff=0)
    assert o["first"] == (52 + 94, o["ids"]["C"])


def test_paper_timing_keeps_the_old_reversed_order():
    """재현 프리셋: 당사자 85 µs(실패 선언 134 → 자기 송신 끝 격자), 제3자 76 µs — 감사 §3.3 옛 열."""
    party = _collision_scene(paper_timing(), party_backoff=0, third_backoff=50)
    assert party["a_fail"] == 52 + 13 + 24 + 44 + 1
    assert party["first"] == (52 + 85, party["ids"]["A"])
    third = _collision_scene(paper_timing(), party_backoff=50, third_backoff=0)
    assert third["first"] == (52 + 76, third["ids"]["C"])


def test_the_party_and_third_party_grids_are_offset_by_six_us():
    """깨뜨리기 관찰: 당사자 격자(97 + 34 + 9k)와 제3자 EIFS 격자(52 + 94 + 9k)는 15 µs = 1슬롯 + 6 µs
    어긋난다. 6 µs는 aCCATime(4) 이상이라 시뮬레이터에선 뒤 격자 STA가 앞 송신을 보고 미루지만,
    표준의 판정 시점 모델(T − aRxTxTurnaroundTime에 판정, CCA 지연 4 → T − 8 이전 시작분만 봄)에서는
    못 보고 겹친다 — `SimConfig._check_cca_blind_window`의 '같은 격자' 전제가 깨지는 경우다
    (GUIDE §8 "판정 시점 모델과 어긋난 슬롯 격자"; 실측 빈도는 거의 0). 타임아웃 격자 자체는
    45 = 5σ라 AIFS 격자와 맞는다."""
    t = TimingConfig()
    party_grid = 52 + t.response_timeout() + 34
    third_grid = 52 + t.eifs_minus_difs() + 34
    offset = (third_grid - party_grid) % t.slot_time
    assert offset == 6
    assert t.cca_time <= offset <= t.cca_time + t.rx_tx_turnaround_time
    assert t.response_timeout() % t.slot_time == 0


def test_a_reception_that_starts_inside_the_timeout_is_awaited_to_its_end():
    """§10.3.2.9 ¶4: CTSTimeout 안에 PHY-RXSTART가 있으면 그 PHY-RXEND까지 기다려 판정한다.

    B가 t=60에 52 µs짜리 프레임(응답 아님, Duration 0)을 보낸다 — A의 PHY-RXSTART는 84 ≤ 97.
    A는 97이 아니라 그 프레임이 끝나는 112에 실패를 선언하고, 정상 FCS로 끝났으므로 AIFS로
    돌아온다(112 + 34 = 146, §10.23.2.4 a)·c)2)).
    """
    # 송신자는 실제 노드여야 들린다(ideal의 수신 전력 표). B(id 2)가 AP에게 — A에게는 남의 프레임이다.
    extra = Frame(kind=FrameKind.DATA, tx=2, rx=0, start_time=60, end_time=112, duration=0)
    o = _collision_scene(TimingConfig(), party_backoff=0, third_backoff=50, extra_frame=extra)
    assert o["a_fail"] == 112
    assert o["first"] == (146, o["ids"]["A"])


# ======================================================================
# 4b. DS-CTS NAV 부등식 — bn D2.1 §37.2.2 NOTE 1
# ======================================================================
@pytest.mark.parametrize("timing", [TimingConfig(), paper_timing()], ids=["standard", "paper"])
def test_ds_cts_nav_covers_the_longest_pedca_countdown(timing):
    """(Duration + 최소 AIFS) ≥ aSIFSTime + aSignalExtension(0) + (AIFSN + CWmax) × aSlotTime.

    NOTE 1은 최소 AIFS로 AP의 AIFSN 1(= PIFS 25 µs)을 써서 81 + 25 = 106 > 97을 보인다. non-AP의 VO
    AIFSN 2면 81 + 34 = 115. 옛 타이밍(S 13)에서도 성립한다.
    """
    p = PedcaConfig()
    countdown = timing.sifs_time + (p.aifsn + p.cwmax) * timing.slot_time
    min_ap_aifs = 1 * timing.slot_time + timing.sifs_time
    assert p.ds_duration == 81
    assert p.ds_duration + min_ap_aifs >= countdown
    if timing.sifs_time == 16:
        assert (countdown, p.ds_duration + min_ap_aifs) == (97, 106)


def test_0932_preset_uses_the_standard_81_us_duration():
    """0932r2의 "P-EDCA contention duration 97us" = NOTE 1의 최대 카운트다운(16 + 9 × 9)."""
    cfg = tgbn_0932_config("A", 1e7, True, seed=1, sim_time_us=1000)
    p = cfg.bss[0].pedca
    assert p.ds_duration == 81
    assert cfg.timing.sifs_time + (p.aifsn + p.cwmax) * cfg.timing.slot_time == 97


# ======================================================================
# 4c. TXOP 예산·Duration과 BlockAck 길이 — 실행 전수 검사
# ======================================================================
def _record_frames(sim) -> list[Frame]:
    frames: list[Frame] = []
    original = sim.channel.transmit

    def wrapped(frame):
        frames.append(frame)
        return original(frame)

    sim.channel.transmit = wrapped
    return frames


@pytest.mark.parametrize("multi", [False, True], ids=["single", "multi_exchange"])
def test_ba_length_budget_and_duration_agree_in_a_run(multi):
    """intel_1144 16대·1,500 B(BA on, TXOP 6 ms): 모든 BlockAck이 60 µs이고, 각 DATA의 Duration =
    SIFS + BA, BA는 그 DATA 끝 + SIFS에 시작하며, TXOP 안의 마지막 BA가 TXOP limit 안에서 끝난다.
    단일 교환이면 RTS의 Duration이 정확히 BA 끝까지를 덮는다."""
    cfg = intel_1144_config(16, 1500, pedca=True, seed=2, sim_time_us=150_000)
    for b in cfg.bss:
        b.edca.multi_exchange = multi
    sim = Simulator(cfg)
    frames = _record_frames(sim)
    sim.run()
    t = cfg.timing
    limit = cfg.bss[0].edca.txop_limit["VO"]
    by_start = {(f.tx, f.end_time + t.sifs_time): f for f in frames}
    bas = [f for f in frames if f.kind is FrameKind.BLOCK_ACK]
    assert len(bas) > 20
    checked = 0
    for ba in bas:
        assert ba.end_time - ba.start_time == t.block_ack_tx_time == 60
        data = by_start.get((ba.rx, ba.start_time))
        assert data is not None and data.kind is FrameKind.DATA
        assert data.duration == t.sifs_time + t.block_ack_tx_time
        rts = max((f for f in frames if f.kind is FrameKind.RTS and f.tx == ba.rx
                   and f.start_time < data.start_time), key=lambda f: f.start_time)
        assert ba.end_time - rts.start_time <= limit
        if not multi:
            assert rts.end_time + rts.duration == ba.end_time
        checked += 1
    assert checked == len(bas)


# ======================================================================
# 5. 결과 기록 · 프리셋 · CLI
# ======================================================================
def test_config_summary_tells_standard_from_paper_timing():
    std = Simulator(SimConfig(sim_time=1)).config_summary()
    old = Simulator(apply_paper_timing(SimConfig(sim_time=1))).config_summary()
    assert (std["timing_sifs_us"], std["timing_eifs_ack_us"], std["timing_block_ack_us"]) == (16, 44, 60)
    assert (std["timing_response_timeout"], std["ppdu_model"]) == ("standard", "uhr_mu")
    assert (std["ppdu_packet_extension_us"], std["ppdu_uhr_sig_mcs"]) == (0, 0)
    assert (old["timing_sifs_us"], old["timing_eifs_ack_us"], old["timing_block_ack_us"]) == (13, 32, 32)
    assert (old["timing_response_timeout"], old["ppdu_model"]) == ("legacy", "he_su_legacy_v2")
    timing_keys = [k for k in std if k.startswith(("timing_", "ppdu_"))]
    # 13 + 형식별 수신 시작 지연 2개(non-HT 20 µs, 데이터 PPDU 모델 40 µs — 결정 127 D1, 132) = 15
    assert len(timing_keys) == 15
    assert (std["timing_non_ht_rx_phy_start_delay_us"], std["ppdu_data_rx_phy_start_delay_us"]) == (20, 40)
    assert (old["timing_non_ht_rx_phy_start_delay_us"], old["ppdu_data_rx_phy_start_delay_us"]) == (24, 24)
    assert std["timing_response_rx_phy_start_delay_us"] == 20
    assert all(isinstance(std[k], (int, str)) for k in timing_keys)   # CSV 한 줄에 들어가는 스칼라


def test_cli_paper_model_applies_the_paper_timing():
    from pedca_sim.cli import build_config, main  # noqa: F401
    import argparse
    from pedca_sim.cli import add_common_args

    parser = argparse.ArgumentParser()
    add_common_args(parser)
    paper = build_config(parser.parse_args(["--paper-model", "--sim-time", "1"]))
    std = build_config(parser.parse_args(["--sim-time", "1"]))
    assert paper.timing == paper_timing() and paper.phy.ppdu_model == "he_su_legacy_v2"
    assert std.timing == TimingConfig() and std.phy.ppdu_model == "uhr_mu"
    two = build_config(parser.parse_args(["--paper-model", "--num-bss", "2", "--sim-time", "1"]))
    assert two.timing == paper_timing()


def test_gui_spec_round_trips_the_new_fields():
    from pedca_gui.scenario import build_config, spec_from_config

    cfg = apply_paper_timing(SimConfig(sim_time=1000))
    spec = spec_from_config(cfg)
    assert spec["timing"]["legacy_response_timeout"] is True
    assert spec["phy"]["ppdu_model"] == "he_su_legacy_v2"
    back = build_config(spec)
    assert back.timing == cfg.timing and back.phy.ppdu_model == cfg.phy.ppdu_model
    std = build_config(spec_from_config(SimConfig(sim_time=1000)))
    assert std.timing == TimingConfig() and std.phy == replace(std.phy, ppdu_model="uhr_mu")


def test_gui_paper_preset_carries_the_paper_timing():
    """GUI "논문 재현" 프리셋은 `apply_paper_timing`과 같은 타이밍·PPDU 식을 싣는다."""
    from pedca_gui.presets import PRESETS
    from pedca_gui.scenario import build_config

    spec = next(p for p in PRESETS if p["id"] == "paper_ideal")["spec"]
    cfg = build_config(spec)
    assert cfg.timing == paper_timing()
    assert cfg.phy.ppdu_model == "he_su_legacy_v2"
