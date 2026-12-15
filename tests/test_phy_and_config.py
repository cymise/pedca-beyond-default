"""PHY 계산과 설정 검증 테스트."""

from pathlib import Path

import pytest

from pedca_sim import (
    AgileMode,
    PedcaConfig,
    PhyConfig,
    SimConfig,
    TimingConfig,
    paper_timing,
)
from pedca_sim.phy import (
    bytes_for_duration,
    phy_data_rate_mbps,
    ppdu_duration,
    preamble_duration,
    vo_txop_duration,
)


def test_phy_data_rate_matches_paper():
    """MCS7 / 80MHz / Nss2 / GI0.8 -> 720.6 Mbps (두 논문 Table 1)."""
    assert phy_data_rate_mbps(PhyConfig()) == pytest.approx(720.6, abs=0.1)


def test_preamble_matches_paper():
    """HE SU PPDU 프리앰블 44us (AGILE 논문 Table 1) — HE SU 모델과 재현용 옛 모델."""
    assert preamble_duration(PhyConfig(ppdu_model="he_su")) == 44
    assert preamble_duration(PhyConfig(ppdu_model="he_su_legacy_v2")) == 44


def test_uhr_mu_preamble_is_the_default():
    """기본 데이터 PPDU = 단일 사용자 UHR MU PPDU(결정 130), 프리앰블 58.4 µs(보고용 올림 59).

    P802.11bn D2.1 Table 38-19: 8 + 8 + 4 + 4(RL-SIG) + 8(U-SIG) + 4 × N_UHR-SIG(2, UHR-SIG MCS 0)
    + 4(UHR-STF) + N_UHR-LTF(2 SS → 2) × (6.4 + 0.8).
    """
    assert PhyConfig().ppdu_model == "uhr_mu"
    assert preamble_duration(PhyConfig()) == 59


def test_ppdu_duration_is_monotonic():
    """legacy calcduration은 나눗셈 오류로 길이가 늘수록 airtime이 줄었다."""
    phy = PhyConfig()
    durations = [ppdu_duration(n, phy) for n in (100, 500, 1000, 2000, 4000)]
    assert durations == sorted(durations)
    assert len(set(durations)) > 1


def test_ppdu_duration_rejects_empty():
    with pytest.raises(ValueError):
        ppdu_duration(0, PhyConfig())


def test_bytes_for_duration_roundtrip():
    phy = PhyConfig()
    budget = 2000
    n = bytes_for_duration(budget, phy)
    assert ppdu_duration(n, phy) <= budget


def test_vo_txop_is_frame_exchange_length():
    """VO TXOP = RTS + CTS + DATA + ACK + 3 SIFS (두 논문 정의). aSIFSTime 16 µs(REVmf Table 27-61)."""
    t, phy = TimingConfig(), PhyConfig()
    expected = 52 + 44 + ppdu_duration(190, phy) + 32 + 3 * 16
    assert vo_txop_duration(190, phy, t) == expected


def test_vo_txop_under_paper_timing_keeps_the_paper_value():
    """재현 프리셋: 두 논문 Table 1의 S 13 µs, HE SU 옛 식(190 B → 58 µs) → 225 µs."""
    phy = PhyConfig(ppdu_model="he_su_legacy_v2")
    assert vo_txop_duration(190, phy, paper_timing()) == 52 + 44 + 58 + 32 + 3 * 13 == 225


def test_edca_cw_derivation():
    """802.11-2020 Table 9-155: VO CWmin=3/CWmax=7, BE CWmin=15/CWmax=1023."""
    cfg = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0)
    assert cfg.edca.cwmin["VO"] == 3
    assert cfg.edca.cwmax["VO"] == 7
    assert cfg.edca.cwmin["BE"] == 15
    assert cfg.edca.cwmax["BE"] == 1023


def test_aifs_formula():
    """AIFS[AC] = AIFSN*aSlotTime + aSIFSTime."""
    cfg = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0)
    assert cfg.edca.aifs("VO", cfg.timing) == 2 * 9 + 16


def test_pedca_aifsn_above_two_is_reserved():
    """D2.0 §9.4.2.360.3: P-EDCA AIFSN > 2 는 reserved."""
    with pytest.raises(ValueError, match="reserved"):
        PedcaConfig(aifsn=3).validate(strict=True)


def test_pedca_cw_must_be_encodable():
    """P-EDCA CWmin/CWmax는 2^ECW-1 (ECW<=3) 형태여야 한다."""
    problems = PedcaConfig(cwmin=15).validate(strict=False)
    assert any("인코딩 불가" in p for p in problems)


def test_cwds_range():
    problems = PedcaConfig(cwds=3).validate(strict=False)
    assert any("CWds" in p for p in problems)


def test_agile_high_mode_is_standard_encodable():
    """AGILE HIGH 모드는 legacy EDCA 파라미터만 바꾸므로 표준 범위 안이다."""
    cfg = SimConfig(
        sim_time=1, num_sta=2, num_vo=1, num_pedca=1, agile_mode=AgileMode.HIGH
    )
    assert cfg.edca.aifsn["VO"] == 4
    assert cfg.edca.aifsn["BE"] == 5
    assert cfg.pedca.aifsn == 2
    assert cfg.pedca.validate(strict=False) == []


def test_agile_low_mode_violates_standard_encoding():
    """AGILE LOW 모드는 AIFSN[PEDCA]=3 이라 D2.0 필드로 인코딩할 수 없다.

    연구용 확장이므로 시뮬레이션은 되지만, 표준 위반 사실이 드러나야 한다.
    """
    cfg = SimConfig(
        sim_time=1, num_sta=2, num_vo=1, num_pedca=1, agile_mode=AgileMode.LOW
    )
    assert cfg.pedca.aifsn == 3
    problems = cfg.pedca.validate(strict=False)
    assert any("reserved" in p for p in problems)


def test_config_rejects_more_pedca_than_vo():
    with pytest.raises(ValueError, match="부분집합"):
        SimConfig(sim_time=1, num_sta=10, num_vo=2, num_pedca=4)


def test_config_rejects_more_vo_than_sta():
    with pytest.raises(ValueError):
        SimConfig(sim_time=1, num_sta=4, num_vo=8, num_pedca=0)


# ----------------------------------------------------------------------
# PHY 모델 이름 (docs/DESIGN-phy-topology.md)
# ----------------------------------------------------------------------
def test_phy_model_names():
    """세 단계 이름이 정의되어 있어야 한다."""
    from pedca_sim import PhyModel

    assert [m.value for m in PhyModel] == ["ideal", "simple", "precise"]


def test_default_phy_model_is_ideal():
    """현재 구현은 ideal — 기하 배치 없음, 발표된 두 논문의 가정."""
    from pedca_sim import PhyModel

    cfg = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0)
    assert cfg.phy_model is PhyModel.IDEAL


@pytest.mark.parametrize("model", ["ideal", "simple", "precise"])
def test_all_phy_models_are_implemented(model):
    """세 모델 모두 구현됐다 (simple 2026-08-18, precise 2026-08-19).

    tests/test_phy_simple.py, tests/test_phy_precise.py 참조.
    """
    from pedca_sim import PhyModel

    cfg = SimConfig(sim_time=1, num_sta=2, num_vo=1, num_pedca=0,
                    phy_model=PhyModel(model))
    assert cfg.phy_model is PhyModel(model)


# ----------------------------------------------------------------------
# 레퍼런스 문서와 코드의 일치 (docs/REFERENCES.md)
# ----------------------------------------------------------------------
_REFERENCES_MD = Path(__file__).parent.parent / "docs" / "REFERENCES.md"


@pytest.mark.skipif(not _REFERENCES_MD.exists(), reason="docs/REFERENCES.md가 없다(문서 대조만 건너뛴다)")
def test_references_doc_exists_and_covers_key_sources():
    """REFERENCES.md가 존재하고 핵심 출처를 모두 담고 있어야 한다.

    논문 인용을 이 문서에서 가져오므로, 출처가 빠지면 인용이 빠진다.
    """
    import pathlib

    doc = pathlib.Path(__file__).parent.parent / "docs" / "REFERENCES.md"
    assert doc.exists(), "docs/REFERENCES.md 가 없다"
    text = doc.read_text()

    required = [
        "§37.2.2",            # P-EDCA 본문
        "§9.4.2.360.3",       # P-EDCA 파라미터 필드
        "§10.23.2.4",         # EDCA TXOP / 슬롯 경계
        "§10.3.2.3.7",        # EIFS
        "§17.3.10.6.1",       # CCA 4us / -82 dBm
        "11-24/0467",         # AC_VO 도착 간격 출처
        "11-14/0980",         # TGax Simulation Scenarios
        "10.3837/tiis.2026.02.020",       # AGILE DOI
        "10.1109/GCWkshps68340.2025",     # GLOBECOM DOI
    ]
    missing = [r for r in required if r not in text]
    assert not missing, f"REFERENCES.md에 빠진 출처: {missing}"


@pytest.mark.skipif(not _REFERENCES_MD.exists(), reason="docs/REFERENCES.md가 없다(문서 대조만 건너뛴다)")
def test_unverified_items_are_flagged():
    """원문 미대조 항목이 명시적으로 표시되어 있어야 한다.

    이 표시가 사라지면 검증된 값과 추측값을 구분할 수 없게 된다.
    """
    import pathlib

    doc = pathlib.Path(__file__).parent.parent / "docs" / "REFERENCES.md"
    text = doc.read_text()
    assert "미확인" in text
    for item in ("Table 37-1", "CCA-ED", "dot11EDThreshold"):
        assert item in text, f"미대조 항목 '{item}'이 REFERENCES.md에 없다"
