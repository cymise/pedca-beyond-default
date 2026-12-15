"""표준 타이밍 정렬(결정 126, 127, 129, 130, 132)의 적대적 검증 — 통합 브랜치 integ/std16, 2026-11-23.

구현 쪽 시험(tests/test_standard_timing.py)과 겹치지 않는 것만 둔다:
  1. 데이터 PPDU 길이를 손으로 계산한 값과 맞댄다(LDPC 여분 심볼 경계 포함).
  2. 응답 타임아웃 경계 — PHY-RXSTART가 타임아웃 끝과 같은 틱이면 기다리고, 한 틱 늦으면 기다리지 않는다.
  3. 기대하는 non-HT 응답의 (시뮬레이터) PHY-RXSTART가 타임아웃 구간 안에 들어오는 전제.
  4. docs/GUIDE.md §4 `TimingConfig` 표 ↔ 코드 값.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

import pytest

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from pedca_sim.config import (  # noqa: E402
    PhyConfig,
    TimingConfig,
    non_ht_txtime_us,
    paper_timing,
)
from pedca_sim.frames import Frame, FrameKind  # noqa: E402
from pedca_sim.phy import bytes_for_duration, ppdu_duration, preamble_duration  # noqa: E402

from test_standard_timing import _collision_scene  # noqa: E402

REPO = TESTS.parent


# ======================================================================
# 1. 데이터 PPDU 길이 — 손 계산
# ======================================================================
@pytest.mark.parametrize("model, preamble", [("uhr_mu", 58.4), ("he_su", 44)])
@pytest.mark.parametrize("nbytes, nsym", [(190, 1), (898, 1), (899, 2), (1223, 2)])
def test_data_ppdu_length_matches_hand_ldpc_calculation(model, preamble, nbytes, nsym):
    """80 MHz, MCS 7(64-QAM 5/6), 2 SS, GI 0.8: N_DBPS 9800, N_CBPS 11760, N_DBPS,short 2400(240 × 2 × 6 × 5/6).

    손 계산(REVmf §27.3.12 식 (27-60)~(27-72), Table 19-16 — UHR도 같은 절차):
      - 190 B: 8·190 + 16 = 1536 비트 → N_SYM,init 1, a_init = ⌈1536/2400⌉ = 1 → 여분 심볼 없음 → 1 심볼.
      - 898 B: 7200 비트 → a_init 3 → 1 심볼.
      - 899 B: 7208 비트 → a_init 4. N_pld 9800, N_avbits 11760, N_CW = ⌈9800/1620⌉ = 7, N_shrt 1540,
        N_punc 13608 − 11760 − 1540 = 308 > 0.1 × 2268, 1540 < 1.2 × 308 × 5 → 여분 심볼 → 2 심볼.
      - 1223 B: 9800 비트(N_Excess 0 → a_init 4) → 같은 계산 → 2 심볼.
    길이 = ⌈프리앰블 + N_SYM × 13.6⌉ (PE 0): UHR 72·86 µs, HE 58·72 µs.
    """
    phy = PhyConfig(ppdu_model=model)
    expected = -(-int(round((preamble + nsym * 13.6) * 10)) // 10)
    assert ppdu_duration(nbytes, phy) == expected
    # 역함수: 그 길이에 담기는 최대 바이트는 nbytes 이상이고, 한 바이트 더하면 넘치거나 같은 길이다
    best = bytes_for_duration(expected, phy)
    assert best >= nbytes and ppdu_duration(best, phy) <= expected < ppdu_duration(best + 1, phy)


def test_uhr_preamble_and_rx_start_by_hand():
    """bn D2.1 Table 38-19: 8 + 8 + 4 + 4(RL-SIG) + 8(U-SIG) + 2 × 4(UHR-SIG, MCS 0) + 4(UHR-STF) + 2 × 7.2 = 58.4 µs
    → 보고용 정수 59. 수신 aRxPHYStartDelay(Table 38-61) = 32 + 4 × 2 = 40 — 앞의 32 µs는 L-STF~U-SIG 합이다."""
    from pedca_sim.phy import data_ppdu_model
    phy = PhyConfig()
    model = data_ppdu_model(phy)
    assert model.preamble_exact(phy) * 10 == 584
    assert preamble_duration(phy) == 59
    assert model.rx_phy_start_delay_us(phy, TimingConfig()) == 8 + 8 + 4 + 4 + 8 + 2 * 4 == 40
    # UHR-SIG MCS 1·3이면 1 심볼 → 54.4 µs, 36 µs
    for mcs in (1, 3):
        p = PhyConfig(uhr_sig_mcs=mcs)
        assert model.preamble_exact(p) * 10 == 544
        assert model.rx_phy_start_delay_us(p, TimingConfig()) == 36


def test_response_lengths_by_hand():
    """식 (17-29): 20 + 4 × ⌈(16 + 8B + 6) / (4 × 전송률)⌉."""
    t = TimingConfig()
    assert non_ht_txtime_us(14, 6) == 20 + 4 * 6 == t.eifs_ack_tx_time == t.cts_time == 44
    assert non_ht_txtime_us(14, 12) == 20 + 4 * 3 == t.ack_tx_time == 32
    assert non_ht_txtime_us(56, 12) == 20 + 4 * 10 == t.block_ack_tx_time == 60
    assert non_ht_txtime_us(20, 6) == 20 + 4 * 8 == t.rts_time == 52
    assert t.response_timeout() == 16 + 9 + 20 == 45 == 5 * t.slot_time


# ======================================================================
# 2. 응답 타임아웃 경계 (§10.3.2.9 ¶4 — "during the CTSTimeout interval")
# ======================================================================
def test_reception_starting_exactly_at_timeout_end_is_awaited():
    """RTS 끝 52, CTSTimeout 끝 97. non-HT 프레임(형식 기본값)이 t = 77에 시작하면 PHY-RXSTART = 77 + 20(non-HT,
    REVmf Table 17-25 — 결정 127 D1, 132) = 97(구간의 끝 틱) → 기다린다. 프레임 끝 129에 실패, 정상 FCS라 AIFS 34 → 163."""
    extra = Frame(kind=FrameKind.DATA, tx=2, rx=0, start_time=77, end_time=129, duration=0)
    o = _collision_scene(TimingConfig(), party_backoff=0, third_backoff=50, extra_frame=extra)
    assert o["a_fail"] == 129
    assert o["first"] == (129 + 34, o["ids"]["A"])


def test_reception_starting_one_tick_after_timeout_end_is_not_awaited():
    """t = 78에 시작하면 PHY-RXSTART 98 > 97 → 97에 실패한다. 그때 매체는 그 프레임 에너지로 busy(CCA 4 µs 뒤
    82부터)이므로 격자 기준점은 프레임 끝 130 → AIFS 뒤 164."""
    extra = Frame(kind=FrameKind.DATA, tx=2, rx=0, start_time=78, end_time=130, duration=0)
    o = _collision_scene(TimingConfig(), party_backoff=0, third_backoff=50, extra_frame=extra)
    assert o["a_fail"] == 97
    assert o["first"] == (130 + 34, o["ids"]["A"])


def test_he_reception_keeps_24_us_and_paper_preset_keeps_24_for_non_ht():
    """수신 시작 지연은 받는 PPDU 형식의 값이다: HE 프레임은 24 µs라 t = 74 시작이면 98 > 97로 기다리지 않는다
    (non-HT였다면 94 ≤ 97로 기다렸다). 재현 프리셋은 non-HT도 24 µs(옛 동작)다."""
    from pedca_sim.frames import PpduFormat
    extra = Frame(kind=FrameKind.DATA, tx=2, rx=0, start_time=74, end_time=126, duration=0,
                  ppdu_format=PpduFormat.HE)
    o = _collision_scene(TimingConfig(), party_backoff=0, third_backoff=50, extra_frame=extra)
    assert o["a_fail"] == 97
    assert (TimingConfig().non_ht_rx_phy_start_delay, paper_timing().non_ht_rx_phy_start_delay) == (20, 24)


@pytest.mark.parametrize("timing", [TimingConfig(), paper_timing()], ids=["standard", "paper"])
def test_expected_non_ht_response_starts_inside_the_timeout(timing):
    """non-HT 응답의 PHY-RXSTART = 시작 + `non_ht_rx_phy_start_delay`(표준 20 µs, REVmf Table 17-25 — 결정 127 D1,
    132). SIFS 뒤 시작한 응답의 PHY-RXSTART(16 + 20 = 36)가 타임아웃(45) 안이어야 정상 응답을 기다린다 — 여유 9 µs
    (2026-11-23 검증의 주의 1: 형식 무관 24 µs였을 때는 40으로 여유 5 µs였다). 옛 규칙은 응답 길이까지 더하므로
    늘 성립한다."""
    start = timing.sifs_time + timing.non_ht_rx_phy_start_delay
    if timing.legacy_response_timeout:
        bound = timing.sifs_time + timing.rx_phy_start_delay + min(timing.ack_tx_time, timing.cts_time)
    else:
        bound = timing.response_timeout()
    assert start <= bound
    if not timing.legacy_response_timeout:
        assert (start, bound, bound - start) == (36, 45, 9)


# ======================================================================
# 3. 문서 ↔ 코드 — GUIDE §4 TimingConfig 표
# ======================================================================
GUIDE_PATH = REPO / "docs" / "GUIDE.md"


def _guide_timing_rows() -> list[tuple[list[str], list[str], list[str]]]:
    text = GUIDE_PATH.read_text(encoding="utf-8")
    start = text.index("### `TimingConfig`")
    section = text[start:text.index("RTS 충돌", start)]
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("| 필드"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        names = re.findall(r"`([a-z_]+)`", cells[0])
        std = [v.strip("* ") for v in cells[1].split(" / ")]
        old = [v.strip("* ") for v in cells[2].split(" / ")]
        rows.append((names, std, old))
    return rows


@pytest.mark.skipif(not GUIDE_PATH.exists(), reason="docs/GUIDE.md가 없다(문서 대조만 건너뛴다)")
def test_guide_timing_table_matches_the_code():
    rows = _guide_timing_rows()
    std, old = TimingConfig(), paper_timing()
    seen = set()
    for names, std_vals, old_vals in rows:
        assert len(names) == len(std_vals), names
        for i, name in enumerate(names):
            seen.add(name)
            assert str(getattr(std, name)) == std_vals[i], (name, "기본")
            if old_vals[0] != "(읽지 않음)":
                assert str(getattr(old, name)) == old_vals[i], (name, "paper")
    fields = set(TimingConfig.__dataclass_fields__)
    assert seen == fields, f"표에 없는 필드: {fields - seen}, 코드에 없는 행: {seen - fields}"
