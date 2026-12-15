"""시뮬레이터 설정 파라미터.

모든 파라미터는 dataclass로 관리되며, 전역 변수를 쓰지 않는다.
(legacy 버전은 모듈 전역 변수를 썼기 때문에 import 시점 의존성과
 STA 간 상태 공유 버그가 있었다.)

표준 근거:
  - IEEE Std 802.11-2020 (base) : EDCA 파라미터, IFS, 백오프 절차
  - IEEE P802.11bn/D2.0 §37.2.2 : P-EDCA
  - IEEE P802.11bn/D2.0 §9.4.2.360.3 : P-EDCA Operation Parameters field
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Dict

# AC 이름. P-EDCAF는 AC가 아니므로 이 목록에 포함하지 않는다.
AC_LIST = ("VO", "VI", "BE", "BK")

# EDCAF 내부 충돌 시 우선순위 (낮음 -> 높음). 802.11-2020 10.23.2.4 참조.
AC_PRIORITY = {"BK": 0, "BE": 1, "VI": 2, "VO": 3}


class AgileMode(str, Enum):
    """AGILE Differentiated AIFS Length Adjustment 모드.

    KSII 2026 AGILE 논문 Table 2 기준.
      OFF  : 표준 그대로 (AIFSN[VO]=2, BE=3, PEDCA=2)
      HIGH : P-EDCA 우선 (AIFSN[VO]=4, BE=5, PEDCA=2)
      LOW  : legacy EDCA 우선 (AIFSN[VO]=2, BE=5, PEDCA=3)

    주의: LOW 모드의 AIFSN[PEDCA]=3 은 D2.0 §9.4.2.360.3 에서
    'P-EDCA AIFSN 필드가 2보다 크면 reserved' 이므로 표준 인코딩이 불가능하다.
    연구 목적의 확장으로만 사용하고, strict 모드에서는 거부된다.

    LOW는 **DS-CTS 슬롯에도** PEDCA AIFSN 3을 쓴다(3+DSr) — 논문 모델 그대로다.
    `apply_agile_mode()`가 LOW에서 호환 플래그 `PedcaConfig.legacy_ds_slot_aifsn`을 켜고
    OFF/HIGH에서 끈다. OFF/HIGH의 DS-CTS 슬롯은 표준대로 2+DSr(§37.2.2 ¶2)이다
    (docs/BUGS-FIXED.md BUG-17).
    """

    OFF = "off"
    HIGH = "high"
    LOW = "low"


class IcrMode(int, Enum):
    """P-EDCAF vs EDCAF 내부 충돌 해소 모드.

    GLOBECOM 2025 Workshop 논문 Algorithm 1 기준.
      PEDCA_FIRST         : DS-CTS 우선 (= D2.0 §37.2.2 ¶2 의 표준 동작)
      EDCAF_FIRST         : EDCAF 우선, P-EDCAF는 retry 카운터 증가 없이 양보
      PEDCA_FIRST_TIMER   : PEDCA_FIRST + DS 억제 타이머
      EDCAF_FIRST_TIMER   : EDCAF_FIRST + DS 억제 타이머
    """

    PEDCA_FIRST = 0
    EDCAF_FIRST = 1
    PEDCA_FIRST_TIMER = 2
    EDCAF_FIRST_TIMER = 3


class PhyModel(str, Enum):
    """PHY/토폴로지 모델링 충실도.

    docs/DESIGN-phy-topology.md 참조. 세 단계가 바꾸는 것이 서로 다르다.

      IDEAL   : 기하 배치 없음. 전원 상호 가청(히든 노드는 num_hidden으로 수동 지정).
                수신은 "겹치면 충돌". 발표된 두 논문의 가정과 동일하며,
                AGILE 논문 5.3절이 "without hidden node problem, channel fading,
                propagation delay"로 명시한 그 모델이다.

      SIMPLE  : 좌표 + path loss로 RX power를 계산하고, CCA-PD/CCA-ED 임계값으로
                센싱 관계를 **유도**한다. 다중 BSS, 비대칭 센싱, exposed node가
                자연히 생긴다. 수신 판정은 여전히 "겹치면 충돌".

      PRECISE : 위에 더해 FCS 판정을 **SINR >= 임계값**으로 바꾼다.
                capture effect, 저 SNR PER, OBSS PD(spatial reuse)가 가능해진다.

    SIMPLE/PRECISE는 아직 미구현이다.
    """

    IDEAL = "ideal"
    SIMPLE = "simple"
    PRECISE = "precise"


def non_ht_txtime_us(num_bytes: int, rate_mbps: int) -> int:
    """non-HT(Clause 17 OFDM) PPDU 전송 시간 (us).

    IEEE P802.11REVmf D3.1 §17.4.3 식 (17-29), 20 MHz, aSignalExtension 0(5/6 GHz):
        TXTIME = T_PREAMBLE(16) + T_SIGNAL(4) + T_SYM(4) × N_SYM,
        N_SYM = ⌈(16 + 8 × LENGTH + 6) / N_DBPS⌉   (SERVICE 16 비트 + tail 6 비트)
    N_DBPS = 4 × 전송률(Mb/s) — 6/12/24/54 Mb/s에서 24/48/96/216 (Table 17-4).
    감사 §2.1의 역산표(RTS 52, CTS·Ack 44/32, BA 60 …)와 REVmf Table 10-8이 이 식의 값이다.
    """
    n_dbps = 4 * rate_mbps
    return 20 + 4 * -(-(16 + 8 * num_bytes + 6) // n_dbps)


#: 제어 응답 프레임 길이 (B). 프레임 형식에서 센 값이다.
#:   Ack/CTS: FC 2 + Duration 2 + RA 6 + FCS 4 = 14 (REVmf §9.3.1.3, §9.3.1.4)
#:   RTS: 위 + TA 6 = 20 (§9.3.1.2)
#:   Compressed BlockAck, 비트맵 32 B: FC 2 + Duration 2 + RA 6 + TA 6 + BA Control 2
#:     + BA Information(Starting Sequence Control 2 + Block Ack Bitmap 32) + FCS 4 = 56
#:     (§9.3.1.8.2 — HE STA는 비트맵 하나로 MSDU 256개까지 확인한다, 협정 버퍼 256 → 32 B)
ACK_FRAME_BYTES = 14
RTS_FRAME_BYTES = 20
COMPRESSED_BA_256_FRAME_BYTES = 56

#: 응답 전송률 가정 (Mb/s). 기본 전송률 집합 BSSBasicRateSet = {6, 12} Mb/s(감사 §2 Ack 행).
#: 응답(Ack/BA)은 "이전 프레임의 non-HT 기준 전송률 이하인 기본 전송률 중 최고"로 나간다
#: (REVmf §10.6.6.5.2 ¶0) — HE-MCS 7 데이터의 기준 전송률은 54 Mb/s(Table 10-10)이므로 12 Mb/s.
#: RTS는 6 Mb/s로 보내고(구현 선택, §10.6.6), 그 응답 CTS도 6 Mb/s다.
RESPONSE_RATE_MBPS = 12
#: 최저 필수 전송률 — 정적 EIFS의 AckTxTime이 이 전송률의 Ack 길이다 (REVmf §10.3.7 식 (10-7)).
LOWEST_MANDATORY_RATE_MBPS = 6


@dataclass(frozen=True)
class TimingConfig:
    """IFS·슬롯·응답 타이밍 (us). **기본값 = 표준**(결정 126, 127 — 2026-11-23).

    PHY는 5/6 GHz 대역 HE STA다. 값마다 근거를 붙인다(감사 docs/AUDIT-timing-2026-11-23.md).
    앞선 두 논문(AGILE, GLOBECOM)과 2026-11-23 이전 V2 결과의 타이밍(aSIFSTime 13 µs 등)은
    `paper_timing()`에 모아 두었고, 재현 경로가 그것을 **명시적으로** 쓴다(`apply_paper_timing`).
    """

    #: aSlotTime — REVmf D3.1 Table 27-61 (HE PHY, 5/6 GHz).
    slot_time: int = 9
    #: aSIFSTime — REVmf D3.1 Table 27-61 "16 µs if operating in the 5 GHz or 6 GHz band".
    #: (옛 기본 13 µs는 두 논문 legacy 코드의 값이었다 — 결정 126.)
    sifs_time: int = 16
    #: PIFS = aSIFSTime + aSlotTime — REVmf §10.3.7 식 (10-5). **어디서도 읽지 않는** 정리용 값이다
    #: (DS-CTS 슬롯 AIFSN 1 = PIFS 간격은 AIFS 식에서 바로 나온다).
    pifs_time: int = 25
    #: aRxPHYStartDelay — REVmf D3.1 Table 27-61 (HE PHY) 24 µs. **HE PPDU**(재현 프리셋의 HE SU 데이터 등)의
    #: **수신 시작**(PHY-RXSTART — pending 생성·블라인드 창·잠금 후보)에 쓴다. 수신 시작 지연은 **받는 PPDU 형식의
    #: 값**이다(결정 127 D1, 132 — REVmf §6.7.4.4): non-HT PPDU는 `non_ht_rx_phy_start_delay`(20 µs), UHR MU 데이터
    #: PPDU는 PPDU 모델(bn D2.1 Table 38-61, 40 µs). 재현 프리셋의 옛 응답 타임아웃 규칙도 이 값을 읽는다.
    rx_phy_start_delay: int = 24
    #: **non-HT PPDU(RTS·CTS·DS-CTS·Ack·BlockAck)의 수신 시작 지연** = REVmf D3.1 Table 17-25(OFDM, 20 MHz)
    #: aRxPHYStartDelay 20 µs (2026-11-23, 결정 127 D1·132 — 받는 PPDU 형식의 값, §6.7.4.4). 정상 응답의
    #: PHY-RXSTART는 송신 끝 + 16 + 20 = 36 µs로 응답 타임아웃 45 µs 안에 9 µs 여유로 든다. 재현 프리셋은
    #: 옛 동작(형식과 무관하게 24 µs)을 위해 24를 넣는다.
    non_ht_rx_phy_start_delay: int = 20
    #: aRxTxTurnaroundTime — 구현 의존(REVmf Table 19-25). 사각지대 검증에만 쓰인다.
    rx_tx_turnaround_time: int = 4
    # CCA가 매체 busy를 지시하기까지의 지연.
    # 802.11-2020 §17.3.10.6.1: OFDM 20MHz에서 "shall cause CS/CCA to detect a
    # channel busy condition with a probability > 90% within 4 us".
    # aRxTxTurnaroundTime과 값이 같지만 물리적으로 다른 양이므로 따로 둔다.
    cca_time: int = 4
    #: Ack 응답 PPDU 길이 = non-HT 14 B @ 12 Mb/s (`RESPONSE_RATE_MBPS`) = 32 µs (§17.4.3, Table 10-8).
    ack_tx_time: int = 32
    #: RTS PPDU 길이 = non-HT 20 B @ 6 Mb/s = 52 µs (§17.4.3).
    rts_time: int = 52
    #: CTS PPDU 길이 = non-HT 14 B @ 6 Mb/s = 44 µs (RTS 전송률과 같은 기본 전송률, §10.6.6.5.2).
    cts_time: int = 44
    #: **non-HT 응답(CTS·Ack·BlockAck)을 기다리는 CTSTimeout/AckTimeout의 aRxPHYStartDelay** = 20 µs
    #: (결정 132, 2026-11-23). REVmf D3.1 §6.7.4.4: MAC은 지원 PHY 조항마다의 aRxPHYStartDelay 중 지금
    #: 맥락에서 허용되지 않는 값을 빼고 남은 최댓값을 쓴다 → 기대하는 응답이 non-HT PPDU면 OFDM(Clause 17)
    #: 값 20 µs(Table 17-25)가 남는다. P802.11bn D2.1 §37.25(DSO)·§37.17.2.3.3(DPS)도 non-HT 응답 맥락에서
    #: "aSIFSTime + aSlotTime + 20 µs"를 쓴다. 타임아웃 = 16 + 9 + 20 = 45 µs. 재현 프리셋의 옛 규칙
    #: (`legacy_response_timeout`)은 이 값을 읽지 않는다.
    response_rx_phy_start_delay: int = 20
    #: **정적 EIFS 식의 AckTxTime** — REVmf §10.3.7 식 (10-7)의 정의문: "the time required to transmit an
    #: Ack frame ... at the lowest PHY mandatory rate" → 14 B @ 6 Mb/s = 44 µs(Table 10-8도 44).
    #: 응답 길이 `ack_tx_time`(12 Mb/s 32 µs)과 **다른 양**이라 필드를 나눴다(감사 §3.2).
    #: EIFS − DIFS + AIFS[AC] = aSIFSTime + 이 값 + AIFS[AC] (§10.23.2.4 b)).
    eifs_ack_tx_time: int = 44
    #: **BlockAck 응답 PPDU 길이** — Compressed BA 56 B(협정 버퍼 256 → 비트맵 32 B, §9.3.1.8.2)를
    #: Ack과 같은 응답 전송률 12 Mb/s(`RESPONSE_RATE_MBPS`)로: 20 + 4 × ⌈(16 + 448 + 6)/48⌉ = 60 µs
    #: (§17.4.3 식 (17-29)). 응답 예약·A-MPDU 예산·Duration·다중 교환 예산이 **모두 이 필드**를 읽는다
    #: (`sta.py` `_schedule_response`·`_ampdu_mpdu_sizes`·`_build_ampdu_exchange`·`_start_txop`·
    #: `_next_exchange`). 협정 버퍼가 64 이하(비트맵 8 B, 32 B 프레임)면 44 µs가 맞다 —
    #: 그런 설정은 이 값을 명시할 것(`non_ht_txtime_us(32, 12)`).
    block_ack_tx_time: int = 60
    #: 옛 응답 타임아웃 규칙(2026-11-23 이전 V2) — 실패 선언 = 응답 끝 + aRxPHYStartDelay 다음 틱,
    #: 재경쟁 슬롯은 자기 송신 끝 기준 격자. False(표준)면 CTSTimeout/AckTimeout =
    #: aSIFSTime + aSlotTime + aRxPHYStartDelay(REVmf §10.3.2.9 ¶4, §10.23.2.2 ¶0)이고, 그 안에
    #: PHY-RXSTART가 있으면 PHY-RXEND까지 기다려 판정하며, 수신 시작이 없으면 슬롯 격자를
    #: "타임아웃 끝 + AIFS"(§10.23.2.4 c)1))로 다시 잡는다 (`sta.py` `_service_txop`).
    #: 재현 프리셋(`paper_timing`)만 True — 표준 근거 없음.
    legacy_response_timeout: bool = False

    def eifs_minus_difs(self) -> int:
        """EIFS − DIFS = aSIFSTime + AckTxTime(최저 필수 전송률) — REVmf §10.3.7 식 (10-7).

        EDCA는 EIFS 대신 EIFS − DIFS + AIFS[AC]를 쓴다(§10.23.2.4 b)). 그 앞 두 항이 이 값이다.
        (옛 `eifs()` 메서드는 같은 양을 'EIFS'라 부르며 응답 길이 `ack_tx_time`을 더했고, 아무도
        부르지 않았다 — 이름과 값을 함께 바로잡았다.)
        """
        return self.sifs_time + self.eifs_ack_tx_time

    def rx_phy_start_delay_for(self, response_format: str = "non_ht") -> int:
        """응답으로 기대하는 PPDU 형식의 aRxPHYStartDelay (us) — non-HT·HE 응답용.

        응답 타임아웃(`response_timeout`)이 쓴다. 지금 응답은 전부 non-HT(CTS·Ack·BlockAck)이고,
        그 값은 `response_rx_phy_start_delay`(20 µs, 결정 132)다. 근거:
          - REVmf D3.1 §6.7.4.4: MAC은 "지원하는 PHY 조항마다의 aRxPHYStartDelay 중 지금 맥락에서
            허용되지 않는 값을 빼고 남은 값의 최댓값"을 쓴다.
          - UHR STA(P802.11bn D2.1 §38.4.4)의 Table 38-61은 UHR MU/TB/ELR PPDU 값만 준다 — non-HT 응답을
            기다릴 때 그 값들과 HE·VHT·HT 값(24 µs)은 맥락상 허용되지 않고 OFDM(non-HT) 20 µs(Table 17-25)가
            남는다. bn D2.1 §37.17.2.3.3(DPS)·§37.25(DSO)도 "aRxPHYStartDelay is equal to 20 µs"·
            "aSIFSTime + aSlotTime + 20 µs"를 쓴다.
        HE 응답을 기다린다면 HE 값(`rx_phy_start_delay`, 24 µs)이다(지금 경로에는 없다).

        UHR 데이터 PPDU를 받을 때의 값(UHR MU 32 + 4 × N_UHR-SIG, TB 32, ELR 40 µs — Table 38-61)은
        N_UHR-SIG가 PHY 설정에 달려 있어 PPDU 모델이 준다(phy.py `DataPpduModel.rx_phy_start_delay_us`).
        `response_format`은 `frames.PpduFormat`(str enum) 또는 그 값 문자열이다.
        """
        fmt = getattr(response_format, "value", response_format)
        if fmt == "non_ht":
            return self.response_rx_phy_start_delay
        if fmt == "he":
            return self.rx_phy_start_delay
        raise NotImplementedError(
            f"응답 PPDU 형식 {fmt!r}의 aRxPHYStartDelay는 TimingConfig가 주지 않는다 — UHR 형식은 "
            "phy.data_ppdu_model(phy).rx_phy_start_delay_us(phy, timing)를 쓸 것 "
            "(P802.11bn D2.1 Table 38-61)."
        )

    def response_timeout(self, response_format: str = "non_ht") -> int:
        """CTSTimeout/AckTimeout 길이 = aSIFSTime + aSlotTime + aRxPHYStartDelay (us).

        REVmf D3.1 §10.3.2.9 ¶4(CTS), §10.3.2.11, §10.23.2.2 ¶0(즉시 응답을 요구한 MPDU 전부).
        PHY-TXEND.confirm(자기 송신 끝)부터 센다. non-HT 응답이면 16 + 9 + 20 = 45 µs(결정 132).
        """
        return self.sifs_time + self.slot_time + self.rx_phy_start_delay_for(response_format)


def paper_timing() -> TimingConfig:
    """앞선 두 논문(AGILE, GLOBECOM)과 2026-11-23 이전 V2 결과의 타이밍 — **재현 전용 프리셋**.

    두 논문 Table 1(docs/REFERENCES.md §4): aSIFSTime 13, PIFS 22, AckTxTime 32, RTS 52, CTS 44 µs.
    V2가 그 위에 얹었던 단순화도 그대로다: EIFS 식의 AckTxTime = 응답 길이 32, BlockAck 길이 =
    Ack 길이 32, 옛 응답 타임아웃(`legacy_response_timeout`), non-HT 프레임 수신 시작 24 µs(HE 값 일괄). 표준과 다른 값이다(결정 126, 127).
    PPDU 길이 식까지 옛 것으로 돌리려면 `apply_paper_timing(cfg)`을 쓸 것(PHY도 바꾼다).
    """
    return TimingConfig(
        sifs_time=13,
        pifs_time=22,
        eifs_ack_tx_time=32,
        block_ack_tx_time=32,
        legacy_response_timeout=True,
        # 옛 V2는 non-HT 프레임도 HE 값 24 µs로 수신을 시작했다(형식 구분 없음).
        non_ht_rx_phy_start_delay=24,
    )


#: `PhyConfig.ppdu_model`이 받는 이름 — phy.py `PPDU_MODELS`의 키와 같아야 한다(테스트가 대조).
PPDU_MODEL_NAMES = ("uhr_mu", "he_su", "he_su_legacy_v2")
#: T_PE 후보 (us). HE: REVmf D3.1 Table 27-13 (0, 4, 8, 12, 16 µs).
#: UHR: P802.11bn D2.1 Table 38-19 (0, 4, 8, 12, 16, 20 µs).
PE_DURATIONS_US = {"uhr_mu": (0, 4, 8, 12, 16, 20), "he_su": (0, 4, 8, 12, 16),
                   "he_su_legacy_v2": (0,)}
#: UHR-SIG MCS 필드가 고를 수 있는 UHR-MCS — P802.11bn D2.1 §38.3.12, Table 38-84 (0, 1, 3).
UHR_SIG_MCS_CHOICES = (0, 1, 3)


@dataclass(frozen=True)
class PhyConfig:
    """PHY 파라미터. HE SU PPDU 기준 airtime 계산 + CCA 임계값."""

    mcs: int = 7
    bandwidth_mhz: int = 80
    spatial_streams: int = 2
    guard_interval: float = 0.8
    symbol_time: float = 12.8
    legacy_preamble: int = 20
    he_preamble: int = 16  # HE-LTF 제외
    he_ltf: int = 4  # 공간 스트림당

    # --- 데이터 PPDU 길이 모델 (phy.py `DataPpduModel`) ---
    #: 데이터 PPDU 길이를 계산하는 모델 이름 (`PPDU_MODEL_NAMES`). 형식마다 프리앰블·데이터 심볼·
    #: SERVICE/LDPC 패딩·PE 규칙이 다르므로 한 클래스(phy.py `DataPpduModel`)에 모아 바꿔 끼운다.
    #:   "uhr_mu"          — 단일 사용자(non-OFDMA) UHR MU PPDU, P802.11bn D2.1 §38.4.3 식 (38-77).
    #:                       **기본**(결정 130). UHR 특유 기능(ELR·DRU·UEQM·IM·2xLDPC)은 쓰지 않는다.
    #:   "he_su"           — HE SU PPDU, REVmf D3.1 §27.4.3 + §27.3.12(SERVICE 16 비트, LDPC 여분 심볼).
    #:   "he_su_legacy_v2" — 2026-11-23 이전 V2 식(⌈8B/N_DBPS⌉ 심볼, SERVICE·LDPC 없음, 부동소수
    #:                       올림 그대로). 앞선 논문·옛 결과 재현 전용(`apply_paper_timing`).
    ppdu_model: str = "uhr_mu"
    #: PE(packet extension) 길이 T_PE (us) — 모델별 후보는 `PE_DURATIONS_US`. 수신기 능력
    #: (Nominal Packet Padding)에 달린 값이라 설정으로 둔다. **기본 0**(결정 129).
    packet_extension_us: int = 0
    #: UHR-SIG 필드의 UHR-MCS (0, 1, 3) — U-SIG의 UHR-SIG MCS 필드(P802.11bn D2.1 Table 38-24 B9–B10).
    #: 송신자가 고르는 값이다. 단일 사용자 전송에서 UHR-SIG 심볼 수 N_UHR-SIG = MCS 0이면 2, 1·3이면 1
    #: (§38.3.15.7.2 "In a UHR SU transmission …", phy.py `UhrMuPpdu.n_uhr_sig`). **기본 0**(결정 132로
    #: 확정 — N_UHR-SIG 2, 프리앰블 58.4 µs). `ppdu_model="uhr_mu"`일 때만 읽힌다.
    uhr_sig_mcs: int = 0

    # --- CCA (phy_model이 IDEAL이 아닐 때 사용) ---
    #: CCA-PD. None이면 대역폭에서 유도한다 (-82 + 10log10(BW/20)).
    #: 802.11-2020 §17.3.10.6.1이 20 MHz에서 -82 dBm, Table 36-69가 대역폭별 값을 준다.
    cca_pd_dbm: float | None = None
    #: CCA-ED. **대역폭과 무관하게 20 MHz 서브채널당 -62 dBm** (§19.3.19.6.4).
    #: PD와 달리 스케일링되지 않는다.
    cca_ed_dbm: float = -62.0
    #: 수신기 잡음 지수. 11-14/0980r14 "Noise Figure: 7dB".
    noise_figure_db: float = 7.0

    # --- precise 전용 ---
    #: 구현 마진 (dB). 기본 5는 감도 표가 가정한 값과 같다 (§17.3.10.2).
    #: 즉 "규격을 겨우 만족하는 수신기"가 기본이고, 0이면 이상적 수신기다.
    implementation_margin_db: float = 5.0
    #: SINR 계산에 **CCA-PD 미만 신호를 포함**할지. 기본 True(물리적으로 옳다).
    #: False로 두면 simple과 같은 "복조 가능한 것만 간섭" 규칙이 되어, 두 모델의
    #: 차이를 분해할 수 있다 (experiments/README.md 실험 2가 이 플래그로 원인을 분리했다).
    sinr_include_sub_pd_interference: bool = True
    #: capture restart 임계값. 설계안 2.2(b)는 **no-restart**를 기본으로 정했다 —
    #: 먼저 프리앰블을 잡은 프레임에 고정하고 이후는 전부 간섭으로 본다.
    #: 값을 넣으면 아직 구현되지 않았다는 예외가 난다 (조용히 무시하지 않는다).
    capture_restart_db: float | None = None

    # --- 호환 플래그 (precise/simple/ideal 공통) ---
    #: BUG-14 수정 이전(V2 2026-09-18 이전)의 동작을 복원하는 호환 플래그 —
    #: 자기 송신 중에만 존재한 프레임에도 EIFS·rx_corrupted를 적용한다
    #: (`_receive`의 `corrupted and not heard` 폐기를 끈다).
    #: V2 이력 비교 전용; 표준 근거는 없다 (§10.3.2.3.7은 EIFS의 전제로
    #: PHY-RXEND(RXERROR) 또는 FCS 오류, 즉 **수신**을 요구한다).
    #:
    #: **BUG-16 이후 ideal/simple에서는 이 플래그 혼자서 아무것도 바꾸지 않는다.**
    #: 블라인드 프레임에 pending이 아예 생기지 않으므로 `heard=False`인 pending이
    #: 구조적으로 나올 수 없기 때문이다 — pending은 `t0`에만 태어나고 그 틱에는
    #: 수신기가 반드시 열려 있다(증명은 `tests/test_self_tx_eifs.py` 모듈 독스트링,
    #: 실측은 paper·밀집 실행에서 종료 pending 8k~11k건 중 0건).
    #: 따라서 BUG-14 **이전** 동작 복원은 `legacy_blind_tail_eifs`와 **함께**:
    #:   ideal/simple — 이 둘
    #:   precise      — 거기에 `legacy_lock_without_preamble`까지 셋
    #: (precise에서는 중간 잠금 경로가 남아 이 플래그 혼자도 실행당 몇 건은 움직인다.)
    legacy_self_eifs: bool = False
    #: BUG-15 이전 동작 복원 — 자기 송신 중에 프리앰블이 지나간 프레임도 잠근다
    #: (잠긴 뒤 손상 표시). V2 이력 비교 전용, 표준 근거 없음.
    #: **`_track_sinr`(precise)만 이 플래그를 읽는다.**
    #:
    #: **BUG-16 이후 이 플래그 하나만 켜면 세 모델 동등성이 깨진다** — precise는
    #: 블라인드를 모르는 상태로 돌아가는데 ideal/simple(`_track_overlap`)은 BUG-16의
    #: 매몰 판정을 그대로 쓰기 때문이다 (실측: 무손실 200 ms seed 3에서 ideal==simple,
    #: precise만 갈라짐). BUG-15 **이전** 지문을 재현하려면 `legacy_blind_tail_eifs`와
    #: **함께** 켤 것 — 그러면 세 모델이 다시 일치하고 수정 이전 해시가 나온다.
    legacy_lock_without_preamble: bool = False
    #: BUG-16 이전 동작 — 블라인드 프레임의 꼬리를 오류 수신으로 세고 EIFS를 걸던
    #: V2 2026-09-22 이전 동작. V2 이력 비교 전용.
    #: 세 모델 공통이다 — ideal/simple(`_track_overlap`)은 켜면 블라인드 프레임에도
    #: 예전처럼 pending을 만들고, precise(`_track_sinr`)는 BUG-15가 하던
    #: `PendingRx(corrupted=True, blind=True)` 등록을 되살린다.
    legacy_blind_tail_eifs: bool = False

    def __post_init__(self) -> None:
        if self.ppdu_model not in PPDU_MODEL_NAMES:
            raise ValueError(
                f"PhyConfig.ppdu_model={self.ppdu_model!r}: 알려진 모델은 {PPDU_MODEL_NAMES}"
            )
        allowed_pe = PE_DURATIONS_US[self.ppdu_model]
        if self.packet_extension_us not in allowed_pe:
            raise ValueError(
                f"PhyConfig.packet_extension_us={self.packet_extension_us}: {self.ppdu_model}의 "
                f"T_PE는 {allowed_pe} µs 중 하나다 (HE REVmf Table 27-13, UHR P802.11bn Table 38-19; "
                "옛 식 he_su_legacy_v2에는 PE가 없다)"
            )
        if self.uhr_sig_mcs not in UHR_SIG_MCS_CHOICES:
            raise ValueError(
                f"PhyConfig.uhr_sig_mcs={self.uhr_sig_mcs}: UHR-SIG MCS는 {UHR_SIG_MCS_CHOICES} 중 "
                "하나다 (P802.11bn D2.1 §38.3.12)"
            )

    def cca_pd(self) -> float:
        from .topology import cca_pd_threshold_dbm

        if self.cca_pd_dbm is not None:
            return self.cca_pd_dbm
        return cca_pd_threshold_dbm(self.bandwidth_mhz)

    def noise_floor_dbm(self) -> float:
        from .topology import noise_floor_dbm

        return noise_floor_dbm(self.bandwidth_mhz, self.noise_figure_db)


#: dot11EDCATableMSDULifetime 의 기본값 (us).
#:
#: IEEE P802.11REVmf D2.1 Annex C.3, dot11EDCAEntry 6 (dot11EDCATableMSDULifetime):
#: SYNTAX Unsigned32 (0..500), **UNITS "TUs"**, DEFVAL { 500 }.
#: 1 TU = 1024 us 이므로 500 TU = 512,000 us 다.
#: (본 시뮬레이터의 시간 단위는 us 이므로 TU가 아니라 us로 환산해 둔다.)
MSDU_LIFETIME_DEFAULT_US = 500 * 1024


@dataclass
class EdcaConfig:
    """AC별 EDCA 파라미터.

    CWmin/CWmax 유도식의 직접 근거는 **AGILE 논문 식 (2), (3)** 이다.
    802.11-2020 Table 9-155가 원전이지만 원문을 대조하지 않았다.
    docs/REFERENCES.md 4절 참조.
    """

    a_cwmin: int = 15
    a_cwmax: int = 1023
    aifsn: Dict[str, int] = field(
        default_factory=lambda: {"VO": 2, "VI": 2, "BE": 3, "BK": 7}
    )
    cwmin: Dict[str, int] = field(default_factory=dict)
    cwmax: Dict[str, int] = field(default_factory=dict)
    #: AC별 TXOP limit (us). 802.11-2020 Table 9-155의 기본값.
    #:
    #: **누가 이 값을 읽는지 주의할 것** (`sta.py::_txop_duration`):
    #:   - BA agreement가 있는 AC (`block_ack_acs`) : 이 값이 A-MPDU 크기 예산이다.
    #:     BA 하에서는 TXOP에 MSDU가 몇 개 들어갈지가 이 값으로만 정해지므로
    #:     **반드시 명시된 값이어야 한다** (None이면 ValueError).
    #:   - 그 외 AC : **읽지 않는다.** TXOP 길이는 '실제 프레임 1개 교환 시간'
    #:     (RTS+SIFS+CTS+SIFS+DATA+SIFS+ACK)으로 계산한다 — 두 논문이 AC_VO TXOP을
    #:     그렇게 정의했기 때문이다(Table 1). full-buffer AC만 `_build_data_frame`이
    #:     이 값으로 페이로드 크기를 역산한다.
    #: (이전 주석은 "VO는 None이면 실제 프레임 교환 시간으로 계산"이라고 했지만,
    #:  VO 경로는 None 여부와 무관하게 이 값을 아예 보지 않았다 — 코드와 정합화함.)
    txop_limit: Dict[str, int] = field(
        default_factory=lambda: {"VO": 2080, "VI": 4096, "BE": 2528, "BK": 2528}
    )
    #: AC별 TXOP limit **무작위화** 범위 `{ac: (lo, hi)}` (us, 양끝 포함).
    #:
    #: 11-24/1144r1 슬라이드 8: "New TXOP limit is selected each time when STA/AP won
    #: contention", BE에 U[1.5, 5] ms. burstiness를 도입하려는 명시적 의도다
    #: (DESIGN-traffic.md §10.1, §10.3 T4).
    #:
    #: **TXOP 획득마다 한 번** `streams.txop(sta_id)`로 뽑아 그 TXOP의 limit로 쓴다
    #: (초기 RTS의 Duration/NAV·A-MPDU 예산·다중 교환 예산이 전부 같은 값을 본다 —
    #: `sta.py::_txop_limit_for`). 전용 스트림인 이유는 §10.2 결정 7.
    #:
    #: **빈 dict = 무작위화 없음**이 기본이다. 비어 있으면 추첨도 난수 소비도 없고
    #: 동작이 한 톨도 바뀌지 않는다 (shadowing·lifetime·BA와 같은 opt-in 규칙).
    #: 여기 있는 AC는 `txop_limit[ac]`을 쓰지 않는다 — `ParamAction`으로 그 AC의
    #: `txop_limit`을 바꿔도 TXOP 중에는 추첨값이 이긴다.
    #:
    #: NOTE(표준 인코딩): EDCA Parameter Set element의 AC Parameter Record에서
    #: TXOP Limit 서브필드는 **2옥텟·단위 32 us**이므로 인코딩 상한은
    #: 65,535 x 32 us 다 (REVmf D2.1 §9.4.2.27 ¶3 / Figure 9-424,
    #: `agent/types.py::_TXOP_MAX_US`, docs/REFERENCES.md §1).
    #: **여기서는 강제하지 않는다** — 32 us 배수/상한 검사는 표준 인코딩을 다루는
    #: `ParamAction.validate` 소관이고, 여기는 연구용 설정 필드다.
    txop_limit_random: Dict[str, tuple] = field(default_factory=dict)
    short_retry_limit: int = 7  # dot11ShortRetryLimit
    #: AC별 MSDU lifetime (us) = dot11EDCATableMSDULifetime.
    #:
    #: IEEE P802.11REVmf D2.1 §10.23.2.12.1 ¶1–¶2: QoS STA는 MSDU가 MAC에 전달된
    #: 시점부터 transmit MSDU timer를 유지하고, AC별 dot11EDCATableMSDULifetime을
    #: 초과하면 그 MSDU의 재시도를 중단하고 **폐기**한다.
    #:
    #: **빈 dict = 미적용**이 기본이다. 폐기 경로가 하나 늘면 발표된 두 논문의
    #: 재현 기준선(동작 지문)이 바뀌므로, shadowing·trace 전례대로 opt-in으로 둔다.
    #: 켜려면 AC별로 명시할 것: ``msdu_lifetime_us={"VO": MSDU_LIFETIME_DEFAULT_US}``.
    #:
    #: NOTE: BA agreement 하에서는 frame retry count가 증가하지 않으므로
    #: (§10.23.2.12.1 ¶1, §10.25.6.7.1 ¶3) lifetime이 **유일한** 폐기 경로가 된다.
    #: A-MPDU/BA 모드(Phase D)를 켤 때는 이 값을 반드시 함께 설정해야 한다.
    msdu_lifetime_us: Dict[str, int] = field(default_factory=dict)

    #: BlockAck agreement가 설정된 AC 집합. 이 AC의 egress가 A-MPDU 집성이 된다.
    #:
    #: IEEE P802.11REVmf D2.1 §9.7.3 (Table 9-769): data enabled immediate response
    #: context의 A-MPDU는 **같은 TID·같은 BA agreement**에 속하는 QoS Data MPDU
    #: 여러 개로 구성되고 BlockAck 하나로 응답받는다. 한 A-MPDU의 모든 MPDU는
    #: **같은 RA**여야 한다.
    #:
    #: **빈 집합 = BA 없음**이 기본이다. 집성이 켜지면 TXOP당 MSDU 수가 달라져
    #: 발표된 두 논문의 재현 기준선(동작 지문)이 통째로 바뀌므로,
    #: shadowing·trace·lifetime 전례대로 opt-in으로 둔다.
    #: 켜려면: ``block_ack_acs=frozenset({"VO"})``.
    block_ack_acs: frozenset = frozenset()

    #: A-MPDU 하나에 담을 수 있는 최대 MPDU 수 = **협상된 BA buffer size**.
    #:
    #: §26.4.3 / Table 26-1: HE STA의 BA buffer size 상한은 256이다
    #: (HT의 64에서 확장된 값). 실제로는 ADDBA 교환으로 협상되지만 본 시뮬레이터는
    #: 협상을 모델링하지 않으므로 설정값을 협상 결과로 본다.
    #:
    #: A-MPDU에는 바이트 상한(6,500,631 B, §26.6.1 NOTE 1 / Table 9-38)도 있지만
    #: 본 설정(MCS7/80MHz/Nss2, TXOP limit 수 ms)에서는 시간 예산이 훨씬 먼저 걸린다.
    #: (`phy.MAX_AMPDU_LENGTH_BYTES` 주석 참조.)
    ba_buffer_size: int = 256

    #: TXOP 하나 안에서 frame exchange sequence를 **여러 번** 수행하는가 (§10.23.2.8).
    #:
    #: IEEE P802.11REVmf D2.1 §10.23.2.8 ¶0: TXOP holder는 같은 primary AC의 추가
    #: frame exchange sequence를, 그 길이가 남은 TXNAV 안에 들어오면 직전 교환이
    #: 끝난 **SIFS 후**에 개시할 수 있다.
    #:
    #: **BA agreement가 있는 AC에만 적용된다.** 비-BA AC는 TXOP당 1프레임 교환이라는
    #: 기존 규칙을 그대로 유지한다 (단순화 — `sta.py::_txop_duration` ②③④가 TXOP
    #: 길이를 '1프레임 교환 시간'으로 정의하므로 애초에 다중 교환이 들어갈 예산이
    #: 없다). 그래서 켜려면 `block_ack_acs`가 비어 있지 않아야 한다.
    #:
    #: **기본은 꺼져 있다.** 켜면 TXOP당 MSDU 수가 또 달라져 발표된 두 논문의
    #: 재현 기준선(동작 지문)이 바뀌므로, block_ack_acs·lifetime과 같은 opt-in이다.
    multi_exchange: bool = False

    #: 제한적 TXOP sharing (§10.23.2.7 ¶1의 SU 예외)을 허용하는가.
    #:
    #: §10.23.2.7 ¶1: "frames from a higher priority AC may be included when at least
    #: one frame from the primary AC has been transmitted and all frames from the
    #: primary AC have been transmitted". TXOP limit은 **primary AC 기준**으로 유지된다.
    #:
    #: 다중 교환의 '다음 교환 선택'에 얹히는 규칙이므로 `multi_exchange`가 필수다.
    txop_sharing: bool = False

    def __post_init__(self) -> None:
        # ---- AC별 테이블은 **전부 채워져 있어야 한다** ----
        # `STA.__init__`과 `reload_edca_params`가 `e.aifsn[ac]`처럼 네 AC를 모두
        # 첨자로 읽으므로, 일부만 준 dict는 `KeyError: 'VO'`가 된다 — 그것도
        # `Simulator.__init__` 안에서, 어느 설정의 어느 필드인지 말하지 않고.
        # `ap_edca=EdcaConfig(cwmax={"BE": 63})`처럼 **한 AC만 바꾸려다** 나머지를
        # 지우는 실수가 자연스럽기 때문에(GUIDE 5c절의 경고) 여기서 잡는다.
        # `txop_limit`은 제외한다 — `.get(ac)`로 읽히고 AC_VO는 아예 안 읽으므로
        # (`sta.py::_txop_limit_for`) 부분 dict가 정상 동작이다.
        for name in ("aifsn", "cwmin", "cwmax"):
            table = getattr(self, name)
            if not table:
                continue  # 빈 dict는 '기본값 미사용'이라 여기서 판단하지 않는다
            missing = [ac for ac in AC_LIST if ac not in table]
            if missing:
                raise ValueError(
                    f"EdcaConfig.{name}={table!r} 에 {missing} 가 없다 — AC별 테이블은 "
                    f"네 AC({', '.join(AC_LIST)})를 전부 담아야 한다.\n"
                    f"한 AC만 바꾸려면 기본값 위에 얹을 것: "
                    f"{name}=dict(EdcaConfig().{name}, BE=...)"
                )
        for ac, lifetime in self.msdu_lifetime_us.items():
            if ac not in AC_LIST:
                raise ValueError(
                    f"msdu_lifetime_us 의 키 {ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})"
                )
            if lifetime <= 0:
                raise ValueError(
                    f"msdu_lifetime_us[{ac!r}]={lifetime} — MSDU lifetime은 양수여야 한다. "
                    "미적용을 원하면 키를 넣지 말 것 (빈 dict = 미적용)."
                )
        # ---- TXOP limit 무작위화 (1144r1 슬라이드 8) ----
        for ac, span in self.txop_limit_random.items():
            if ac not in AC_LIST:
                raise ValueError(
                    f"txop_limit_random 의 키 {ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})"
                )
            if len(span) != 2:
                raise ValueError(
                    f"txop_limit_random[{ac!r}]={span!r} 는 (lo, hi) 2-튜플이어야 한다"
                )
            lo, hi = span
            # 정수 검사가 **여기** 있어야 하는 이유: 추첨은 `random.randint`이라
            # float/str 경계는 첫 TXOP에서 `TypeError: 'float' object cannot be
            # interpreted as an integer`로 죽는다 (sta.py::_draw_txop_limit).
            # 그 예외는 AC도 BSS도 말해 주지 않고, 긴 실행의 중간에 터진다.
            # 아래 `lo <= 0` 비교도 str 경계에서는 맨 TypeError가 된다.
            if not (isinstance(lo, int) and isinstance(hi, int)) or isinstance(
                lo, bool
            ) or isinstance(hi, bool):
                raise ValueError(
                    f"txop_limit_random[{ac!r}]={span!r} 의 경계는 정수(us)여야 한다 "
                    "— 추첨이 random.randint이므로 float/str이면 첫 TXOP에서 "
                    "TypeError로 죽는다"
                )
            if lo <= 0:
                raise ValueError(
                    f"txop_limit_random[{ac!r}] 의 하한 {lo} 은 양수여야 한다 "
                    "(0이면 TXOP에 프레임 하나도 들어가지 않는다)"
                )
            if hi < lo:
                raise ValueError(
                    f"txop_limit_random[{ac!r}]=({lo}, {hi}) — 상한이 하한보다 작다"
                )
        # ---- BA agreement (§9.7.3) ----
        # 집합 리터럴 `{"VO"}` 로 줘도 되도록 여기서 frozenset으로 굳힌다.
        self.block_ack_acs = frozenset(self.block_ack_acs)
        for ac in sorted(self.block_ack_acs):
            if ac not in AC_LIST:
                raise ValueError(
                    f"block_ack_acs 의 원소 {ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})"
                )
        if not 1 <= self.ba_buffer_size <= 256:
            raise ValueError(
                f"ba_buffer_size={self.ba_buffer_size} 는 1..256 범위여야 한다 "
                "(§26.4.3, Table 26-1: HE STA의 BA buffer size 상한 256)"
            )
        for ac in sorted(self.block_ack_acs):
            if ac not in self.msdu_lifetime_us:
                raise ValueError(
                    f"block_ack_acs 에 {ac!r} 가 있는데 msdu_lifetime_us[{ac!r}] 가 없다.\n"
                    "BA 하에서는 retry-limit 폐기가 없어(§10.23.2.12.1 ¶1: frame retry "
                    "count는 BA agreement **밖**의 MSDU에만 증가한다) lifetime 없이는 "
                    "실패 프레임이 큐에 무한히 잔류한다. §10.25.6.7.1 ¶3이 남기는 유일한 "
                    "폐기 경로가 lifetime이다.\n"
                    f'  edca=EdcaConfig(block_ack_acs={{{ac!r}}}, '
                    f'msdu_lifetime_us={{{ac!r}: MSDU_LIFETIME_DEFAULT_US}})'
                )
        # ---- TXOP 내 다중 교환 / TXOP sharing (§10.23.2.8, §10.23.2.7) ----
        if self.multi_exchange and not self.block_ack_acs:
            raise ValueError(
                "multi_exchange=True 인데 block_ack_acs 가 비어 있다.\n"
                "TXOP 내 다중 교환(§10.23.2.8)은 BA agreement가 있는 AC에만 적용한다 "
                "— 비-BA AC의 TXOP 길이는 '1프레임 교환 시간'으로 정의되어 "
                "(sta.py::_txop_duration) 두 번째 교환이 들어갈 예산이 없다.\n"
                '  edca=EdcaConfig(multi_exchange=True, block_ack_acs={"VO"}, '
                'msdu_lifetime_us={"VO": MSDU_LIFETIME_DEFAULT_US})'
            )
        if self.txop_sharing and not self.multi_exchange:
            raise ValueError(
                "txop_sharing=True 인데 multi_exchange=False 다.\n"
                "TXOP sharing(§10.23.2.7 ¶1)은 '다음 교환을 어느 AC로 여는가'의 "
                "규칙이므로 다중 교환 위에서만 성립한다."
            )
        # CWmin/CWmax 유도식 — AGILE 논문 식 (2), (3)
        if not self.cwmin:
            self.cwmin = {
                "VO": (self.a_cwmin + 1) // 4 - 1,
                "VI": (self.a_cwmin + 1) // 2 - 1,
                "BE": self.a_cwmin,
                "BK": self.a_cwmin,
            }
        if not self.cwmax:
            self.cwmax = {
                "VO": (self.a_cwmin + 1) // 2 - 1,
                "VI": self.a_cwmin,
                "BE": self.a_cwmax,
                "BK": self.a_cwmax,
            }

    def aifs(self, ac: str, timing: TimingConfig) -> int:
        """AIFS[AC] = AIFSN[AC] * aSlotTime + aSIFSTime (802.11-2020 10.23.2.3)."""
        return self.aifsn[ac] * timing.slot_time + timing.sifs_time


#: P-EDCA 슬롯 경계(= DS-CTS 전송 슬롯)의 AIFSN base. D2.0/D2.1 §37.2.2 ¶2가
#: "AIFSN[AC_VO] = 2+DSr"로 **고정**한 값이라 설정 필드가 아니다 — P-EDCA Operation
#: Parameters의 AIFSN(`PedcaConfig.aifsn`)은 ¶3의 short contention에만 쓰인다.
#: 예외는 호환 플래그 `PedcaConfig.legacy_ds_slot_aifsn` (BUG-17).
PEDCA_DS_SLOT_AIFSN = 2


@dataclass
class PedcaConfig:
    """P-EDCA 파라미터. IEEE P802.11bn/D2.0 §37.2.2 및 §9.4.2.360.3.

    필드 유효 범위 (§9.4.2.360.3):
      P-EDCA CWmin/CWmax = 2^ECW - 1, ECW <= 3  ->  {0, 1, 3, 7}
      P-EDCA AIFSN       <= 2 (3 이상 reserved)
      CWds               1 또는 2 (0 = 랜덤화 비활성, 3 reserved)
      PSRC threshold     1..4
      QSRC threshold     1..3 (0 reserved)

    기본값 (Table 37-1, AC_VO 행):
      CWmin=7, CWmax=7, AIFSN=2, CWds=0, PSRC threshold=1, QSRC threshold=2

    P-EDCA AIFSN은 DS-CTS **이후** short contention의 AIFSN이다(§37.2.2 ¶3,
    §9.4.2.360.3 "used ... during P-EDCA contention"). DS-CTS 전송 슬롯은 2+DSr 고정이다
    (¶2) — `PEDCA_DS_SLOT_AIFSN`, 호환 플래그 `legacy_ds_slot_aifsn`, 연구 확장 `dsr_min`.
    """

    # 기본값은 D2.0 Table 37-1 (Default values for P-EDCA parameters), AC_VO 행.
    enabled: bool = True
    # DS-CTS 이후 short contention 용 (§37.2.2 ¶3). DS-CTS 전송 슬롯의 AIFSN은 이 값이
    # 아니라 2+DSr 고정이다 (¶2, `PEDCA_DS_SLOT_AIFSN`; 예외는 `legacy_ds_slot_aifsn`).
    aifsn: int = 2
    cwmin: int = 7  # 2^3 - 1
    cwmax: int = 7  # 2^3 - 1
    # DS-CTS 전송 슬롯 랜덤화 범위 (DSr ~ U[0, cwds]).
    # Table 37-1 기본값은 0 = **랜덤화 비활성** (§9.4.2.360.3).
    # 즉 기본 설정에서 DS-CTS는 AIFSN=2 고정이고, AGILE 논문이 지적한
    # legacy AC_VO(AIFSN=2)와의 충돌 시나리오가 그대로 성립한다.
    cwds: int = 0
    psrc_threshold: int = 1  # dot11PEDCAConsecutiveAttempts
    qsrc_threshold: int = 2  # dot11PEDCARetryThreshold
    ds_duration: int = 81  # DS-CTS Duration 필드 (us), §37.2.2 ¶2 고정값
    ds_cts_time: int = 44  # DS-CTS PPDU airtime (non-HT 6Mb/s CTS)

    # --- 연구용 스위치 (표준 동작을 끄고 논문 모델을 재현할 때 사용) ---
    # False로 두면 QSRC 게이트 없이 항상 P-EDCA contention 시도 (AGILE/GLOBECOM 논문 모델)
    require_qsrc_gate: bool = True
    # False로 두면 DSr 랜덤화를 끄고 AIFSN=2 고정 (AGILE 논문이 지적한 충돌 시나리오 재현)
    randomize_ds_slot: bool = True
    # False로 두면 PSRC 상한을 무시
    enforce_psrc_limit: bool = True

    icr_mode: IcrMode = IcrMode.PEDCA_FIRST
    ds_suppression_timer: int = 5000  # us, IcrMode 2/3에서 사용

    # --- 호환 플래그 (BUG-17 이전 동작) ---
    #: DS-CTS 전송 슬롯(P-EDCA 슬롯 경계)의 AIFSN base를 무엇으로 두는가.
    #:
    #: **False(기본) = 표준.** D2.0/D2.1 §37.2.2 ¶2는 P-EDCA 슬롯 경계의 AIFSN[AC_VO]를
    #: **2+DSr**로 고정하고, 위 `aifsn`(P-EDCA Operation Parameters의 AIFSN, §9.4.2.360.3)은
    #: ¶3의 short contention — DS-CTS 이후 EDCAF[AC_VO] — 에만 쓴다.
    #: **True = V2 2026-10-28 이전 동작**("AGILE 확장"): base = `aifsn`, 즉 DS-CTS 슬롯도
    #: `aifsn + DSr`. 두 논문(AGILE/GLOBECOM)의 모델이 이것이다 — legacy 원본은 PEDCA AIFS
    #: 하나를 DS 슬롯 타이머와 short contention에 함께 썼다(`legacy/PEDCA_sim.py`
    #: `AIFS['PEDCA']`). True 쪽은 표준 근거가 없고, 이력·논문 재현 비교 전용이다.
    #:
    #: **`aifsn`과 마찬가지로 AGILE 모드가 정한다.** `apply_agile_mode()`(BssConfig·SimConfig —
    #: 생성자의 `__post_init__`과 런타임 `Simulator.apply_agile_mode`가 부른다)가 OFF/HIGH에서
    #: False, LOW에서 True로 둔다. LOW(`aifsn=3`, 이미 표준 인코딩 밖)를 AGILE 논문 그대로
    #: (DS-CTS 3+DSr) 재현해 지문을 지키기 위해서이고, LOW에서 OFF/HIGH로 되돌리면 False로
    #: 돌아가 LOW의 흔적이 뒤따르는 `ParamAction(pedca={"aifsn": ...})`에 새지 않는다.
    #: 그래서 생성자 인자로 준 값은 `aifsn`처럼 덮어써진다 — 켜려면 설정을 만든 **뒤** 명시형
    #: BSS의 `pedca`를 고칠 것(`experiments/oracle_grid.py::inject_pedca`와 같은 경로).
    #: 그렇게 고친 설정은 env가 BSS 사본을 뜨며 되돌리므로 하네스가 거부한다
    #: (`ScenarioSpec.check_config`).
    #:
    #: `aifsn == 2`이면 두 값의 동작이 같다 — 기본·AGILE OFF·HIGH·`paper_compat_pedca()`의
    #: 지문이 그대로인 이유다. 동작이 바뀌는 것은 `aifsn ≠ 2`를 명시적으로 준 설정의 DS-CTS
    #: 슬롯뿐이다(생성 뒤 주입, `ParamAction`). docs/BUGS-FIXED.md BUG-17.
    legacy_ds_slot_aifsn: bool = False

    #: **DS-CTS 합류 호환 플래그 (결정 134, 2026-11-23) — 기본 False = 표준.** P802.11bn D2.1 §37.2.2 ¶1:
    #: "To start the P-EDCA contention, the P-EDCA STA shall transmit a DS-CTS frame at a P-EDCA slot boundary."
    #: 표준에서는 DS-CTS를 **보낸** STA만 그 P-EDCA 경쟁에 들어가고, 남의 DS-CTS를 받은 STA는 P-EDCA STA라도
    #: 그 Duration(81 µs)으로 NAV를 건다(`STA._on_ds_cts`). NAV가 끝난 뒤 조건이 여전히 맞으면 다음 P-EDCA 슬롯
    #: 경계에서 자기 DS-CTS로 경쟁을 시작한다. True면 옛 모델링 가정 — "개시 조건을 만족한 P-EDCA STA는 받은 DS-CTS에
    #: NAV를 걸지 않고 경쟁에 합류한다"(두 논문 Fig. 3, docs/STANDARD-NOTES.md §7의 옛 가정). **표준 근거 없음**,
    #: 앞선 두 논문과 2026-11-23 이전 V2 결과 재현 전용이다: `paper_compat_pedca()`와 `apply_paper_timing(cfg)`가 켠다.
    legacy_ds_cts_join: bool = False

    # --- 연구용 표준 밖 확장 (결정 33, 2026-11-04) ---
    #: DS-CTS 슬롯 랜덤화의 **하한**: DSr ~ U[dsr_min, cwds]. **표준은 0**(D2.0 §37.2.2 ¶2:
    #: DSr ∈ [0, CWds]) — 0이면 아래 경로가 하나도 돌지 않아 동작·난수 소비가 이 필드가 없던
    #: 때와 비트 동일하다(`STA._choose_ds_slot`).
    #:
    #: 쓰임: 저자의 "[−1, 0]" 선별 — `dsr_min=-1, cwds=0`이면 DSr ∈ {−1, 0} 반반, 즉 DS-CTS
    #: 슬롯 AIFSN이 1 또는 2(AIFS = 1·2 × aSlotTime + aSIFSTime). AGILE이 DS-CTS 슬롯 길이(DS AIFS)
    #: 를 조정하던 방안과의 연결 비교용이다(DECISIONS.md 결정 33). AIFSN 1은 §10.23.2.4의
    #: non-AP STA AIFSN ≥ 2를 어기므로 표준 밖이다.
    #:
    #: 0이 아니면 `validate`가 "표준 밖" 문제로 보고하고(strict면 거부), 다음 모순은 strict와
    #: 무관하게 거부한다(`dsr_min_errors`): DS-CTS 슬롯 AIFSN 2 + dsr_min < 1(AIFSN 0 = SIFS),
    #: dsr_min > cwds(빈 범위), `legacy_ds_slot_aifsn=True`와 동시(base가 P-EDCA AIFSN으로 바뀌어
    #: 기준이 모호 — AGILE LOW가 켠다), `randomize_ds_slot=False`와 동시(DSr 0 고정과 모순).
    #: `ParamAction(pedca={"dsr_min": ...})`로 실행 중에도 바꿀 수 있고, 다음 DSr 추첨부터 반영된다.
    dsr_min: int = 0

    def aifs(self, timing: TimingConfig) -> int:
        """DS-CTS 이후 short contention 의 AIFS (§37.2.2 ¶3). DS-CTS 슬롯의 AIFS가 아니다."""
        return self.aifsn * timing.slot_time + timing.sifs_time

    def validate(self, strict: bool = True) -> list[str]:
        """표준 인코딩 가능성 검사. 위반 목록을 반환한다.

        **필드별 판정이고, 그것이 표준 그대로다.** D2.0 §9.4.2.360.3은 P-EDCA
        필드마다 reserved 값을 규정할 뿐 필드 간 조건을 두지 않는다 — EDCA
        Parameter Set(§9.4.2.28)과 달리 ECWmin ≤ ECWmax 같은 쌍 제약이 없어서
        CWmin > CWmax 조합도 인코딩 자체는 가능하다. 그래서 여기에 쌍 검사가
        없는 것은 누락이 아니며, EDCA 쪽(`agent.types.ParamAction`이 CWmin/CWmax를
        교차 검사한다)과의 비대칭은 두 element의 규정 차이를 그대로 옮긴 것이다.

        **예외는 연구 확장 `dsr_min` 하나다**(결정 33). 그 필드의 모순(`dsr_min_errors` —
        빈 DSr 범위, AIFSN 0, 호환 플래그·`randomize_ds_slot=False`와의 충돌)은 표준 판정이
        아니라 **설정 자체가 성립하지 않는** 경우라 strict와 무관하게 ValueError다.
        `dsr_min`이 0이면 그 검사는 아무것도 하지 않는다.
        """
        errors = self.dsr_min_errors()
        if errors:
            raise ValueError(
                "P-EDCA DS-CTS 슬롯 연구 확장(dsr_min)이 성립하지 않음:\n  - "
                + "\n  - ".join(errors)
            )
        problems = self.standard_problems()
        if strict and problems:
            raise ValueError("P-EDCA 파라미터가 표준 범위를 벗어남:\n  - " + "\n  - ".join(problems))
        return problems

    def dsr_min_errors(self) -> list[str]:
        """연구 확장 `dsr_min`이 **성립하지 않는** 조합. strict와 무관한 하드 오류 목록.

        `dsr_min == 0`(표준)이면 빈 목록이다 — 다른 필드를 보지 않는다. 그래서 기본 설정과
        `dsr_min`을 쓰지 않는 모든 설정의 검증 결과는 이 필드가 없던 때와 같다.
        `validate`, `agent.types.ParamAction.validate`(기준 설정 위에 얹은 결과),
        `STA._choose_ds_slot`(추첨 직전의 마지막 방어)이 같은 판정을 쓴다.
        """
        value = self.dsr_min
        if not isinstance(value, bool) and value == 0:
            return []
        if not isinstance(value, int) or isinstance(value, bool):
            return [f"dsr_min={value!r} 는 int여야 한다"]
        errors: list[str] = []
        slot_aifsn = PEDCA_DS_SLOT_AIFSN + value
        if slot_aifsn < 1:
            errors.append(
                f"dsr_min={value} -> DS-CTS 슬롯 AIFSN 최솟값 {PEDCA_DS_SLOT_AIFSN}+({value})="
                f"{slot_aifsn} < 1 — AIFSN 0이면 AIFS = aSIFSTime(SIFS)이라 응답 프레임과 같은 "
                "간격이고 음수 AIFS는 정의되지 않는다(§10.23.2.4 AIFS = AIFSN×aSlotTime+aSIFSTime)"
            )
        if value > self.cwds:
            errors.append(
                f"dsr_min={value} > CWds={self.cwds} — DSr ~ U[dsr_min, CWds]의 범위가 비었다"
            )
        if self.legacy_ds_slot_aifsn:
            errors.append(
                "dsr_min≠0 과 legacy_ds_slot_aifsn=True(AGILE LOW가 켠다)는 함께 쓸 수 없다 — "
                "호환 플래그는 DS-CTS 슬롯 base를 P-EDCA AIFSN으로 바꾸므로 dsr_min이 무엇에 "
                "더해지는지 모호해진다(dsr_min은 표준 base 2 기준의 확장이다)"
            )
        if not self.randomize_ds_slot:
            errors.append(
                "dsr_min≠0 과 randomize_ds_slot=False(DSr 0 고정)는 모순이다 — DSr 범위를 "
                "넓히려면 랜덤화가 켜져 있어야 한다"
            )
        return errors

    def standard_problems(self) -> list[str]:
        """표준 범위 판정(필드별, §9.4.2.360.3 + 연구 확장 `dsr_min`). 예외를 던지지 않는다.

        `validate`의 표준 판정 부분이다. `agent.types.ParamAction`은 Table 37-1 기본값 위에
        행동의 필드만 얹은 사본으로 이것을 부른다 — 사본의 다른 필드는 기본값이라
        `dsr_min_errors`(쌍 판정)는 거기서 부르지 않는다.
        """
        problems: list[str] = []
        if self.aifsn > 2:
            problems.append(
                f"P-EDCA AIFSN={self.aifsn} > 2 는 D2.0 §9.4.2.360.3에서 reserved"
            )
        if self.aifsn < 0:
            problems.append(f"P-EDCA AIFSN={self.aifsn} < 0")
        for name, value in (("CWmin", self.cwmin), ("CWmax", self.cwmax)):
            if value not in (0, 1, 3, 7):
                problems.append(
                    f"P-EDCA {name}={value} 는 2^ECW-1 (ECW<=3) 형태가 아님 -> 인코딩 불가"
                )
        if self.cwds not in (0, 1, 2):
            problems.append(f"CWds={self.cwds} 는 0/1/2 만 유효 (3 reserved)")
        if not 1 <= self.psrc_threshold <= 4:
            problems.append(f"P-EDCA PSRC threshold={self.psrc_threshold} 는 1..4 만 유효")
        if not 1 <= self.qsrc_threshold <= 3:
            problems.append(f"P-EDCA QSRC threshold={self.qsrc_threshold} 는 1..3 만 유효")
        if self.dsr_min != 0:
            # int가 아닌 값은 `dsr_min_errors`가 따로 말한다 — 여기서는 산술로 터지지 않게만 한다.
            is_int = isinstance(self.dsr_min, int) and not isinstance(self.dsr_min, bool)
            note = (
                f"; DS-CTS 슬롯 AIFSN이 {PEDCA_DS_SLOT_AIFSN + self.dsr_min}까지 내려가 "
                "§10.23.2.4의 non-AP STA AIFSN ≥ 2를 어긴다"
                if is_int and PEDCA_DS_SLOT_AIFSN + self.dsr_min < 2 else ""
            )
            problems.append(
                f"DSr 하한 dsr_min={self.dsr_min} 은 표준 밖 연구 확장 — D2.0 §37.2.2 ¶2는 "
                f"DSr ∈ [0, CWds]{note}"
            )
        return problems


@dataclass
class TrafficConfig:
    """트래픽 생성 파라미터. 두 논문의 시뮬레이션 설정과 동일한 기본값.

    AC_VO 도착 간격 U[10, 22] ms는 두 논문 Table 1을 거쳐
    **IEEE 802.11-24/0467r1** (D. Akhmetov et al., "hip-edca-follow-up-legacy-impact",
    TGbn, Mar 2024)에서 온 값이다. docs/REFERENCES.md 4~5절 참조.
    """

    vo_arrival_min: int = 10_000  # us
    vo_arrival_max: int = 22_000  # us
    vo_payload_bytes: int = 160
    vo_mac_header_bytes: int = 30
    full_buffer_acs: tuple[str, ...] = ("BE",)
    #: full buffer를 **VO STA에도** 얹는가.
    #:
    #: 11-24/1144r1 슬라이드 8: "Other STA has bidirectional full buffer BE" —
    #: 원문은 ULL(VO) STA에 배경 트래픽을 주지 않는다 (DESIGN-traffic.md §10.2 결정 3).
    #: **기본 True = 기존 동작**(VO STA도 full buffer AC를 받는다). legacy 경로와
    #: 플로우 경로 양쪽에 적용된다.
    full_buffer_on_vo_stas: bool = True
    #: 플로우 경로(`BssConfig.flows`/`vo_flows`)에서도 full buffer를 얹는가.
    #:
    #: 지금까지 `step()`은 플로우 경로를 타면 그 자리에서 반환해 full buffer를
    #: **적용하지 않았다.** 1144r1 설정은 "VO STA에 주기 트래픽 + 나머지에 full
    #: buffer BE"이므로 둘이 한 실행에 공존해야 한다 (§10.3 T2).
    #: **기본 False = 기존 flows 설정의 지문 불변** (예: `scenarios.tgbn_0932_config`).
    full_buffer_with_flows: bool = False
    #: AP가 다운링크로 full buffer를 유지하는 AC 목록. **기본 빈 튜플 = 다운링크 없음**
    #: (= 기존 동작 "AP는 데이터를 전송하지 않는다", traffic.py 모듈 독스트링).
    #:
    #: §10.2 결정 5: 목적지 STA **하나당 legacy 프레임 1개**를 큐에 유지한다
    #: (그 RA가 큐에서 사라지면 즉시 보충). TXOP은 큐 head의 RA 하나에게 가므로
    #: 실질적으로 목적지 라운드로빈이다 — A-MPDU same-RA prefix 규칙과의 상호작용은
    #: `traffic.py::_downlink_step` 독스트링 참조.
    #: 목적지는 `full_buffer_on_vo_stas`가 False면 **비-VO STA만**이다.
    downlink_full_buffer_acs: tuple[str, ...] = ()
    #: 트래픽 플로우(traffic.py)가 만든 MSDU에 붙는 MAC 헤더 크기 (B).
    #: 출처는 `vo_mac_header_bytes`와 같다 (두 논문 Table 1의 190B = 160B + 30B).
    #: AC별 스칼라였던 것을 플로우 경로에서 AC 무관 값으로 쓴다 — 플로우는
    #: 페이로드 크기를 스스로 들고 오므로 AC별로 나눌 이유가 없다.
    mac_header_bytes: int = 30



# BSS 노드 id 블록 크기. node_id = bss_id * BSS_ID_STRIDE + local (local 0 = AP).
# 순차 할당을 쓰면 한 BSS의 STA 수를 바꿀 때 다른 BSS의 id가 전부 밀리고,
# RngStreams가 STA id로 키를 잡으므로 **다른 BSS의 난수열이 통째로 바뀐다**
# (BUG-12와 같은 결합). pedca_sim/placement.py 참조.
BSS_ID_STRIDE = 100


# ----------------------------------------------------------------------
# 트래픽 활성 구간 (`BssConfig.activity_windows`, docs/DESIGN-traffic.md §11)
# ----------------------------------------------------------------------
#: 정규화된 활성 구간 한 STA분 — 시각 오름차순, 서로 떨어진 `[start_us, end_us)`들.
ActivitySpans = tuple[tuple[int, int], ...]


def _is_plain_int(value) -> bool:
    """bool은 int의 부분형이지만 시각·index로는 오류다."""
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_activity_windows(
    raw, num_sta: int, bss_id: int = 0
) -> "dict[int, ActivitySpans] | None":
    """`BssConfig.activity_windows`를 검사하고 **정규형**으로 만든다.

    정규형 = `{local: ((start_us, end_us), ...)}` — 키 오름차순, 구간은 시각 오름차순이고
    서로 떨어져 있다. 의미는 **구간들의 합집합 = 그 STA의 활성 시각 집합**이므로 겹치거나
    맞닿은 구간은 하나로 합친다 — 맞닿은 `[a, b)`·`[b, c)`는 `[a, c)` 하나이고, b에서
    도착 과정을 **다시 시작하지 않는다**(재시작은 비활성 → 활성 전이에만 있다, traffic.py
    `TrafficGenerator.restart`). 그래서 "구간 시작" = 합친 뒤 각 구간의 `start`다.

    - 키는 **local index** 1..`num_sta`(노드 id = `bss_id * BSS_ID_STRIDE + local`).
      0(AP)은 받지 않는다 — AP는 BSS의 기반 시설이고, AP의 다운링크는 **목적지 STA의
      구간**을 따른다.
    - 키가 없는 STA는 **항상 활성**이다. 빈 시퀀스는 "실행 내내 비활성"(STA는 있지만 트래픽이
      없다)이다.
    - None 또는 빈 dict → None(= 전원 항상 활성, 기본 경로).
    - 구간 끝이 `sim_time`을 넘는 것은 받는다(BSS는 실행 길이를 모른다 — 넘는 부분은 돌지
      않을 뿐이다).
    """
    if raw is None:
        return None
    if not hasattr(raw, "items"):
        raise ValueError(
            f"BSS {bss_id}: activity_windows={raw!r} 는 {{local index: [(start_us, end_us), ...]}} "
            "dict여야 한다 (None = 전원 항상 활성)"
        )
    out: dict[int, ActivitySpans] = {}
    for local, windows in raw.items():
        if not _is_plain_int(local) or not 1 <= local <= num_sta:
            raise ValueError(
                f"BSS {bss_id}: activity_windows의 키 {local!r} 는 1..{num_sta}의 local index여야 "
                "한다 — 0(AP)은 대상이 아니다(AP의 다운링크는 목적지 STA의 구간을 따른다)"
            )
        if isinstance(windows, (str, bytes)) or not hasattr(windows, "__iter__"):
            raise ValueError(
                f"BSS {bss_id}: activity_windows[{local}]={windows!r} 는 "
                "[(start_us, end_us), ...] 시퀀스여야 한다"
            )
        spans = []
        for item in windows:
            try:
                start, end = item
            except (TypeError, ValueError):
                raise ValueError(
                    f"BSS {bss_id}: activity_windows[{local}]의 항목 {item!r} 는 "
                    "(start_us, end_us) 쌍이어야 한다"
                ) from None
            if not (_is_plain_int(start) and _is_plain_int(end)):
                raise ValueError(
                    f"BSS {bss_id}: activity_windows[{local}]의 구간 {item!r} — 시각은 int(us)여야 한다"
                )
            if not 0 <= start < end:
                raise ValueError(
                    f"BSS {bss_id}: activity_windows[{local}]의 구간 [{start}, {end}) — "
                    "0 <= start_us < end_us 여야 한다"
                )
            spans.append((start, end))
        spans.sort()
        merged: list[tuple[int, int]] = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        out[local] = tuple(merged)
    if not out:
        return None
    return dict(sorted(out.items()))


def spans_active_at(spans: ActivitySpans, t_us: int) -> bool:
    """시각 `t_us`가 활성 구간 안인가 (`[start, end)` 반열린 구간)."""
    return any(start <= t_us < end for start, end in spans)


def spans_overlap(spans: ActivitySpans, start_us: int, end_us: int) -> bool:
    """활성 구간이 `[start_us, end_us)`와 한 틱이라도 겹치는가 (`Observation.num_active_sta`)."""
    return any(start < end_us and start_us < end for start, end in spans)


@dataclass
class TraceConfig:
    """프레임 타임라인 기록 (pedca_sim/trace.py). **기본은 전부 꺼짐.**

    켜도 시뮬레이션 동작은 바뀌지 않는다 — 리스트에 추가하는 것뿐이다.
    끄는 이유는 메모리다 (2 s · 10 STA에 프레임 약 4만 건).
    """

    #: 매체에 올라간 프레임을 기록한다. 타임라인 뷰의 기본 재료.
    frames: bool = False
    #: 수신자별 결과까지 기록한다. 프레임당 수신자 수만큼 늘어난다.
    #: "AP가 이 RTS를 못 들었다"를 보려면 필요하다. `frames`가 켜져 있어야 한다.
    receptions: bool = False
    #: 기록 상한. None이면 무제한. 걸리면 Trace.truncated 가 True가 된다.
    max_frames: int | None = None

    def enabled(self) -> bool:
        return self.frames or self.receptions


@dataclass
class TopologyConfig:
    """물리 배치 설정. `phy_model`이 IDEAL이면 무시된다.

    배치(`site_layout`, `BssConfig.placement`)와 전파(`path_loss`)는 직교한다 —
    같은 배치에 다른 경로손실 모델을 끼울 수 있고 반대도 된다.
    """

    #: pedca_sim.placement.SiteLayout. None이면 BSS 수에 따라 자동 선택
    #: (1개면 SingleSite, 여러 개면 GridSites).
    site_layout: object | None = None
    #: pedca_sim.topology.PathLossModel. None이면 TGaxEnterprise.
    path_loss: object | None = None
    #: 반송 주파수 (GHz). 11-14/0980r14는 5 GHz 대역에서 5.0을 쓰라고 규정한다.
    freq_ghz: float = 5.0
    #: log-normal shadowing 표준편차 (dB). **기본 0 = 비활성.**
    #: 원문은 5 dB를 규정하지만(11-14/0980r14), 켜면 "같은 배치 -> 같은 센싱 행렬"이
    #: 깨져서 배치를 통제 변수로 쓸 수 없다. 켤 때는 **배치 seed를 여러 개 평균**낼 것.
    #: MatrixPathLoss와는 함께 쓸 수 없다 (손실을 직접 지정하는 모델이므로).
    shadowing_sigma_db: float = 0.0


@dataclass
class BssConfig:
    """BSS 하나의 설정. **BSS마다 완전히 독립이다.**

    전역 카운트(`num_sta`/`num_vo`/`num_pedca`)로는 "BSS 0만 P-EDCA를 켜고 나머지는
    legacy" 같은 구성이 불가능했다. 다중 BSS 실험의 대부분이 그런 형태이므로
    설정 단위를 BSS로 내린다.

    `edca`/`pedca`/`traffic`을 BSS마다 따로 들고 있으므로, 같은 실행 안에서
    BSS별로 다른 EDCA 파라미터나 AGILE 모드를 쓸 수 있다.
    """

    num_sta: int = 10
    num_vo: int = 4
    num_pedca: int = 2

    edca: EdcaConfig = field(default_factory=EdcaConfig)
    pedca: PedcaConfig = field(default_factory=PedcaConfig)
    traffic: TrafficConfig = field(default_factory=TrafficConfig)
    agile_mode: AgileMode = AgileMode.OFF

    #: 이 BSS의 트래픽 플로우 (pedca_sim.traffic.FlowSource 구현체들).
    #: **빈 튜플 = legacy 도착 과정**(AC_VO CBR + full-buffer)을 그대로 쓴다.
    #: 하나라도 넣으면 이 BSS의 non-AP STA는 전부 플로우 경로로 바뀐다 —
    #: 두 도착 과정을 섞으면 제공 부하가 무엇인지 말할 수 없게 된다.
    #: 플로우 객체는 BSS의 모든 STA가 **공유**하므로 상태를 담으면 안 된다
    #: (도착 상태는 TrafficGenerator가 (sta_id, flow_idx)로 따로 들고 있다).
    flows: tuple = ()

    #: **VO STA에만** 적용되는 플로우 (`flows`에 더해서). 업링크다.
    #:
    #: 11-24/1144r1은 ULL(VO) STA에만 주기 트래픽을 주고 나머지 STA에는 full buffer
    #: BE를 준다 — 전원 대상인 `flows`로는 표현할 수 없는 구분이다
    #: (DESIGN-traffic.md §10.2 결정 3, §10.3 T2).
    #:
    #: **이것만 설정해도 그 BSS는 플로우 경로다.** 비-VO STA는 "플로우 0개"가 되고
    #: legacy AC_VO CBR 도착으로 되돌아가지 **않는다** (traffic.py `step` 주석).
    #: 배경 트래픽은 `TrafficConfig.full_buffer_with_flows`로 얹는다.
    vo_flows: tuple = ()

    #: AP가 **각 VO STA에게** 돌리는 다운링크 플로우 (AP 1대가 목적지마다 한 벌).
    #: 난수는 `streams.traffic_dl(목적지)` — 목적지별 CRN (§10.3 T3).
    #: 빈 튜플이면 AP는 플로우 도착을 받지 않는다.
    downlink_vo_flows: tuple = ()

    #: **STA별 트래픽 활성 구간** `{local index: [(start_us, end_us), ...]}`
    #: (docs/DESIGN-traffic.md §11). **None(기본) = 전원 항상 활성** — 기존 코드 경로 그대로다.
    #:
    #: 구간 밖의 STA는 **조용하다**: 그 STA의 플로우 도착(`flows`/`vo_flows`, legacy AC_VO
    #: 도착 포함)·full buffer 재충전·**그 STA를 목적지로 하는** AP 다운링크(`downlink_vo_flows`,
    #: `downlink_full_buffer_acs`)가 모두 멈춘다. 이미 큐에 든 프레임은 비우지 않는다 — 정상
    #: 전송(성공·폐기)으로 자연히 빠진다. STA 자체는 그대로 있다(센싱·NAV·CTS/ACK 응답,
    #: `num_sta`에 포함) — 연결 해제가 아니라 "트래픽이 없는 STA"다. 비활성 동안에는
    #: 난수를 뽑지 않고, 구간이 시작될 때마다 도착 과정이 **그 시각을 0으로 삼아 새로
    #: 시작**한다(위상 디더 포함 — `TrafficGenerator.restart`). 비정상 시나리오 S2
    #: (STA 수 8 → 16 → 8)를 연결·해제 기계장치 없이 표현하는 수단이다(결정 2).
    #:
    #: 키는 1..`num_sta`(AP 0은 대상이 아니다), 키가 없는 STA는 항상 활성. 구간의 합집합이
    #: 활성 시각 집합이라 겹치거나 맞닿은 구간은 합친다(`normalize_activity_windows`).
    #: **런타임에 바뀌지 않는다** — 다른 트래픽 설정과 같은 계약(sta.py 역할 캐시).
    activity_windows: "dict[int, ActivitySpans] | None" = None

    #: **AP만** 다른 EDCA 파라미터를 쓴다. None이면 AP도 `edca`와 같다(현 동작).
    #:
    #: 1144r1 슬라이드 8: STA CW 15/1023, **AP CW 15/63** (§10.2 결정 8).
    #:
    #: 구현은 STA별 파라미터 뷰(AS-2) 그대로다 — AP의 `edca_params`가 이 객체를
    #: 가리킨다. 따라서 **스코프 우선순위 규칙이 그대로 적용된다** (GUIDE §5d
    #: "STA 사본이 있으면 STA가 이긴다"): BSS 스코프 `ParamAction`은 이 AP에
    #: **닿지 않는다.** AP를 바꾸려면 `apply_params(action, sta_id=bss.ap_id)`로
    #: STA 스코프 액션을 줄 것.
    #:
    #: **EdcaConfig 통째로 갈아끼우는 것이다.** `edca`에 준 `txop_limit_random`·
    #: `block_ack_acs`·`msdu_lifetime_us`는 AP에 **적용되지 않는다** — 1144r1처럼
    #: AP도 TXOP limit을 무작위화하려면 여기에도 같은 값을 넣어야 한다.
    #: (`config_summary()["ap_edca_params"]`가 그 실태를 싣는다.)
    ap_edca: "EdcaConfig | None" = None

    #: BSS 안에서 STA를 어떻게 뿌리는가. pedca_sim.placement.BssPlacement.
    #: None이면 UniformDisk(). `phy_model`이 IDEAL이면 무시된다.
    placement: object | None = None
    #: 이 BSS의 송신 전력·안테나 이득. None이면 TGax 기본값
    #: (AP 20 dBm/+0 dBi, STA 15 dBm/-2 dBi).
    ap_tx_power_dbm: float | None = None
    sta_tx_power_dbm: float | None = None

    #: 통계 수집 대상인가. 격자 배치에서는 **중앙 BSS만 True**로 두는 것을 권한다 —
    #: 가장자리 BSS는 이웃 수가 적어 간섭 조건이 다르다 (설계안 1.0.1절).
    measured: bool = True

    #: SimConfig가 채운다. 직접 설정하지 말 것.
    bss_id: int = 0

    def __post_init__(self) -> None:
        if self.num_vo > self.num_sta:
            raise ValueError(
                f"BSS {self.bss_id}: num_vo({self.num_vo}) > num_sta({self.num_sta})"
            )
        if self.num_pedca > self.num_vo:
            raise ValueError(
                f"BSS {self.bss_id}: num_pedca({self.num_pedca}) > num_vo({self.num_vo}): "
                "P-EDCA STA는 AC_VO STA의 부분집합이어야 한다"
            )
        if self.num_sta >= BSS_ID_STRIDE:
            raise ValueError(
                f"BSS {self.bss_id}: num_sta({self.num_sta}) >= BSS_ID_STRIDE"
                f"({BSS_ID_STRIDE}) 이면 노드 id 블록이 겹친다"
            )
        # 세 플로우 목록을 **같은 검사로** 본다 (역할만 다르고 계약은 같다).
        for name in ("flows", "vo_flows", "downlink_vo_flows"):
            for i, flow in enumerate(getattr(self, name)):
                ac = getattr(flow, "ac", None)
                if ac not in AC_LIST:
                    raise ValueError(
                        f"BSS {self.bss_id} {name}[{i}]: ac={ac!r} 는 AC가 아니다 "
                        f"(AC_LIST={AC_LIST}). FlowSource는 ac 속성을 가져야 한다."
                    )
                if not hasattr(flow, "next_arrivals"):
                    raise ValueError(
                        f"BSS {self.bss_id} {name}[{i}]: next_arrivals()가 없다 "
                        "(pedca_sim.traffic.FlowSource 프로토콜 참조)"
                    )
        for i, ac in enumerate(self.traffic.downlink_full_buffer_acs):
            if ac not in AC_LIST:
                raise ValueError(
                    f"BSS {self.bss_id}: downlink_full_buffer_acs[{i}]={ac!r} 는 "
                    f"AC가 아니다 (AC_LIST={AC_LIST})"
                )
        # `ap_edca`는 **EdcaConfig 통째로** 갈아끼우는 것이다 (§10.2 결정 8). 타입을
        # 여기서 보는 이유: 아래 `_check_placeholders_are_not_aggregated`가
        # `ap_edca.block_ack_acs`를, `Simulator._build_stations`가 `aifsn[ac]`를
        # 읽으므로, 틀린 타입이면 ap_edca를 한 번도 언급하지 않는 AttributeError가
        # 엉뚱한 곳에서 터진다 (dict를 주는 실수가 자연스럽다).
        if self.ap_edca is not None and not isinstance(self.ap_edca, EdcaConfig):
            raise ValueError(
                f"BSS {self.bss_id}: ap_edca={self.ap_edca!r} 는 EdcaConfig여야 한다 "
                f"(받은 타입 {type(self.ap_edca).__name__}). AP만 다른 파라미터를 "
                "쓰려면 EdcaConfig를 통째로 준다 — dict 부분 갱신이 아니다."
            )
        # 활성 구간을 정규형으로 (키·구간 검사, 겹침·맞닿음 병합, 빈 dict → None).
        # SimConfig가 bss_id를 정한 뒤 다시 부르므로 정규형에 대해 멱등이어야 한다.
        self.activity_windows = normalize_activity_windows(
            self.activity_windows, self.num_sta, self.bss_id
        )
        self._check_block_ack_has_sized_traffic()
        self._check_placeholders_are_not_aggregated()
        self._check_txop_randomization_has_a_sink()
        self.apply_agile_mode()

    def _check_block_ack_has_sized_traffic(self) -> None:
        """BA agreement가 있는 비-VO AC에는 **크기를 들고 오는** 플로우가 있어야 한다.

        §9.7.3의 A-MPDU를 만들려면 담을 MPDU 하나하나의 바이트 수를 알아야 한다.
        legacy 도착 과정이 만드는 큐 엔트리는 크기 없는 자리표시자이고
        (`Frame.payload_bytes is None`), 그 크기는 전송 시점에 발명된다 —
        "TXOP limit을 채우는 크기"라는 규칙은 프레임이 **하나일 때만** 정의되므로
        집성과 양립하지 않는다 (`sta.py::_mpdu_bytes` 참조).

        **AC_VO만 예외다.** 두 논문 Table 1의 190 B(=160 B payload + 30 B MAC header)
        템플릿이 있어 자리표시자를 메울 수 있다.

        이 검사가 없으면 위반이 **전송 시점의 RuntimeError**로 터진다 — 즉 설정이
        틀렸다는 사실이 시뮬레이션을 한참 돌린 뒤에야, 그것도 해당 AC에 프레임이
        실제로 쌓였을 때만 드러난다. 설정 시점으로 끌어올린다.
        """
        block_ack_acs = self.edca.block_ack_acs
        if not block_ack_acs:
            return  # 기본 경로: 검사 하나로 끝난다
        flow_acs = {
            getattr(flow, "ac", None)
            for flow in (*self.flows, *self.vo_flows)
        }
        for ac in sorted(block_ack_acs):
            if ac == "VO" or ac in flow_acs:
                continue
            raise ValueError(
                f"BSS {self.bss_id}: block_ack_acs 에 {ac!r} 가 있는데 "
                f"AC_{ac} 로 향하는 트래픽 플로우가 flows/vo_flows 에 없다.\n"
                "A-MPDU 집성(§9.7.3)은 담을 MPDU의 바이트 수를 알아야 성립하는데, "
                "legacy 도착 과정의 큐 엔트리는 크기 없는 자리표시자이고 그 크기는 "
                "'TXOP limit을 채우는 크기'라는 **프레임이 하나일 때만 정의되는** "
                "규칙으로 전송 시점에 정해진다. AC_VO만 190 B 템플릿으로 메울 수 있다.\n"
                f"  BssConfig(..., flows=(CbrFlow(ac={ac!r}, period_us=..., "
                "msdu_bytes=...),))"
            )

    def _check_placeholders_are_not_aggregated(self) -> None:
        """full buffer 자리표시자가 **BA AC**로 들어가는 조합을 설정 시점에 막는다.

        `_check_block_ack_has_sized_traffic`의 나머지 반쪽이다. 그쪽은 "BA AC에
        크기를 들고 오는 플로우가 있는가"를 보지만, 플로우가 **있으면서** 같은 AC에
        full buffer 자리표시자가 함께 들어오는 조합은 통과시킨다. 그 조합은
        `sta.py::_mpdu_bytes`의 RuntimeError로 전송 시점에 터진다.

        새 조합에서만 가능해진 상황이므로 새 검사로 둔다 (기본값에서는 두 조건
        모두 거짓이라 검사 비용이 없다):

          - `full_buffer_with_flows=True` + 플로우 + `full_buffer_acs`가 BA AC
          - `downlink_full_buffer_acs`가 **AP의** BA AC (AP는 `ap_edca`를 쓸 수 있다)

        AC_VO는 예외다 — 190 B 템플릿으로 자리표시자를 메울 수 있다.
        """
        traffic = self.traffic
        checks = []
        if traffic.full_buffer_with_flows and (self.flows or self.vo_flows):
            checks.append(("full_buffer_acs", traffic.full_buffer_acs, self.edca))
        if traffic.downlink_full_buffer_acs:
            checks.append(
                (
                    "downlink_full_buffer_acs",
                    traffic.downlink_full_buffer_acs,
                    self.ap_edca or self.edca,
                )
            )
        for name, acs, edca in checks:
            bad = sorted((set(acs) & set(edca.block_ack_acs)) - {"VO"})
            if bad:
                raise ValueError(
                    f"BSS {self.bss_id}: {name}={tuple(acs)} 와 "
                    f"block_ack_acs={sorted(edca.block_ack_acs)} 가 {bad} 에서 겹친다.\n"
                    "full buffer 큐 엔트리는 **크기 없는 자리표시자**이고 그 크기는 "
                    "'TXOP limit을 채우는 크기'라는 프레임 하나짜리 규칙으로 전송 "
                    "시점에 정해지므로 A-MPDU 집성과 양립하지 않는다 "
                    "(sta.py::_mpdu_bytes). 그 AC는 BA를 끄거나, full buffer 대신 "
                    "크기를 들고 오는 플로우를 쓸 것."
                )

    def _check_txop_randomization_has_a_sink(self) -> None:
        """`txop_limit_random`의 AC가 **실제로 TXOP limit을 읽는** AC인지 본다.

        TXOP limit이 길이에 영향을 주는 경로는 둘뿐이다 (`sta.py::_txop_duration`):

          ① **BA agreement가 있는 AC** — limit이 곧 A-MPDU 시간 예산이다.
          ④ **full buffer AC** — `_build_data_frame`이 limit을 채우는 크기를 발명한다.

        갈래 ②(플로우 MSDU가 head)는 크기를 큐 엔트리가 들고 있어 **1프레임 교환**이
        되고 limit을 보지 않는다. 그래서 "크기 있는 플로우 + BA 없음"인 AC에
        무작위화를 걸면 난수만 소비하고 결과는 한 톨도 안 바뀐다 — 오류도 경고도
        없이 1144r1의 burstiness가 통째로 사라진다. 조용히 무효가 되는 설정은
        실험을 다 돌린 뒤에야 드러나므로 여기서 막는다.

        역할별로 본다: `edca`는 non-AP STA의 것이므로 업링크 `full_buffer_acs`
        (플로우 경로면 `full_buffer_with_flows`가 켜져 있어야 얹힌다), `ap_edca`는
        AP의 것이므로 `downlink_full_buffer_acs`. `ap_edca=None`이면 AP도 `edca`를
        쓰지만 그때는 STA 쪽 판정이 곧 그 dict의 판정이라 따로 보지 않는다.

        보지 않는 구석 하나: `full_buffer_on_vo_stas=False`인데 전원이 VO STA면
        (`num_vo == num_sta`) 업링크 full buffer가 아무에게도 안 얹힌다. 그건
        `full_buffer_acs` 자체가 통째로 무효인 별개의 설정 실수라 여기서 다루지 않는다.
        """
        flow_path = bool(self.flows or self.vo_flows)
        traffic = self.traffic
        uplink_full_buffer = (
            traffic.full_buffer_acs
            if (not flow_path or traffic.full_buffer_with_flows)
            else ()
        )
        roles = [("edca", self.edca, uplink_full_buffer, "non-AP STA", "full_buffer_acs")]
        if self.ap_edca is not None:
            roles.append(
                ("ap_edca", self.ap_edca, traffic.downlink_full_buffer_acs,
                 "AP", "downlink_full_buffer_acs")
            )
        for name, edca, full_buffer, who, source in roles:
            for ac in sorted(edca.txop_limit_random):
                if ac in edca.block_ack_acs or ac in full_buffer:
                    continue
                raise ValueError(
                    f"BSS {self.bss_id}: {name}.txop_limit_random 에 {ac!r} 가 있는데 "
                    f"{who}의 AC_{ac} 는 TXOP limit을 **읽지 않는다**.\n"
                    f"{name}.block_ack_acs={sorted(edca.block_ack_acs)} 에도 없고 "
                    f"{source}={tuple(full_buffer)} 에도 없다.\n"
                    "크기를 들고 오는 플로우의 MSDU는 1프레임 교환이라 TXOP limit과 "
                    "무관하게 길이가 정해지므로 (sta.py::_txop_duration 갈래 ②), "
                    "이 설정은 난수만 소비하고 결과를 한 톨도 바꾸지 않는다.\n"
                    f"그 AC를 {source} 에 넣거나(full buffer), "
                    f"{name}.block_ack_acs 에 넣거나(A-MPDU 예산), "
                    "무작위화에서 뺄 것."
                )

    @property
    def ap_id(self) -> int:
        return self.bss_id * BSS_ID_STRIDE

    def station_ids(self) -> range:
        base = self.ap_id
        return range(base + 1, base + 1 + self.num_sta)

    def vo_station_ids(self) -> range:
        """AC_VO가 켜진 STA의 id. `Simulator._build_stations`와 **같은 규칙**이다.

        id 배정은 `local = 1..num_sta` 순이고 VO는 `local <= num_vo`이므로
        (simulator.py `_build_stations`) 앞쪽 `num_vo`개다. 다운링크 목적지를
        여기서 유도하는 쪽과 STA를 만드는 쪽이 같은 함수를 보도록 둔다 — 두 곳에
        같은 산술을 적으면 한쪽만 바뀌는 순간 목적지가 조용히 어긋난다.
        """
        ids = self.station_ids()
        return range(ids.start, ids.start + self.num_vo)

    def non_vo_station_ids(self) -> range:
        """AC_VO가 꺼진 STA의 id (`vo_station_ids`의 여집합)."""
        ids = self.station_ids()
        return range(ids.start + self.num_vo, ids.stop)

    def has_downlink_traffic(self) -> bool:
        """이 BSS의 AP가 다운링크 트래픽을 들고 경쟁하는가 (`traffic.py::step`)."""
        return bool(
            self.downlink_vo_flows or self.traffic.downlink_full_buffer_acs
        )

    def activity_of(self, sta_id: int) -> "ActivitySpans | None":
        """노드 `sta_id`(이 BSS 소속)의 정규화된 활성 구간. None = 항상 활성.

        키는 local index지만 묻는 쪽(`traffic.ActivityGate`, `PedcaEnv._observe`)은 노드
        id를 들고 있으므로 여기서 `local = sta_id - ap_id`로 옮긴다. AP는 늘 None이다.
        """
        windows = self.activity_windows
        if windows is None:
            return None
        return windows.get(sta_id - self.ap_id)

    def resolve_bss(self) -> list[BssConfig]:
        """BSS 목록을 확정한다. 축약형이면 **호출 시점의 값으로** 만든다.

        축약형을 __post_init__에서 미리 굳히면 안 된다. 기존 코드가

            cfg = SimConfig(...)
            cfg.pedca = paper_compat_pedca()     # 생성 후 통째로 교체

        처럼 쓰기 때문에, 생성 시점의 객체를 붙잡아 두면 이 교체가 조용히 무시된다.
        Simulator가 초기화 때 한 번 호출해 결과를 보관하므로, 실행 중에 목록이
        바뀌는 일은 없다.
        """
        if self.bss is not None:
            return self.bss
        return [
            BssConfig(
                num_sta=self.num_sta, num_vo=self.num_vo, num_pedca=self.num_pedca,
                edca=self.edca, pedca=self.pedca, traffic=self.traffic,
                agile_mode=self.agile_mode,
            )
        ]

    def apply_agile_mode(self) -> None:
        """AGILE 모드에 따라 AIFSN을 설정한다 (AGILE 논문 Table 2).

        축약형으로 만든 BSS는 edca/pedca 객체를 공유하므로 함께 반영된다.
        BSS를 직접 준 경우에는 각 BssConfig.apply_agile_mode()를 쓸 것.

        **`ap_edca`에도 같은 AIFSN을 민다.** T5 이전에는 AP가 `bss.edca`를 그대로
        봤으므로 AGILE 값을 함께 받았다 — `ap_edca`를 주는 것만으로 AP의 AIFSN이
        OFF 값에 멈추면 그건 CW 오버라이드의 부작용이지 설정자의 의도가 아니다
        (§10.2 결정 8은 CW만 바꾼다). AIFSN 외의 필드는 여전히 안 넘어간다 —
        `ap_edca`는 EdcaConfig 통째 교체이고, 그 사실은 필드 독스트링에 있다.

        **DS-CTS 슬롯 호환 플래그도 함께 정한다** (BUG-17): LOW만
        `pedca.legacy_ds_slot_aifsn = True`(DS-CTS도 P-EDCA AIFSN 3 + DSr — AGILE 논문
        모델, 지문 보존), OFF/HIGH는 False(표준 2+DSr). OFF/HIGH의 P-EDCA AIFSN은 2라
        플래그가 동작을 바꾸지 않지만, LOW에서 되돌아올 때 끄지 않으면 뒤따르는
        `ParamAction(pedca={"aifsn": ...})`가 LOW의 흔적을 물려받는다.
        """
        if self.agile_mode is AgileMode.OFF:
            aifsn = {"VO": 2, "BE": 3}
            self.pedca.aifsn = 2
            self.pedca.legacy_ds_slot_aifsn = False
        elif self.agile_mode is AgileMode.HIGH:
            aifsn = {"VO": 4, "BE": 5}
            self.pedca.aifsn = 2
            self.pedca.legacy_ds_slot_aifsn = False
        elif self.agile_mode is AgileMode.LOW:
            aifsn = {"VO": 2, "BE": 5}
            self.pedca.aifsn = 3
            self.pedca.legacy_ds_slot_aifsn = True
        else:
            return
        self.edca.aifsn.update(aifsn)
        if self.ap_edca is not None and self.ap_edca is not self.edca:
            self.ap_edca.aifsn.update(aifsn)


@dataclass
class SimConfig:
    """시뮬레이션 전체 설정."""

    sim_time: int = 5_000_000  # us

    # --- 단일 BSS 축약형 -------------------------------------------------
    # bss를 직접 주면 아래 네 개와 edca/pedca/traffic/agile_mode는 무시된다.
    # 축약형으로 만들어진 BSS는 이 객체들을 **공유**하므로,
    # `cfg.pedca.enabled = False` 같은 기존 사용법이 그대로 동작한다.
    num_sta: int = 10
    num_vo: int = 4
    num_pedca: int = 2
    num_hidden: int = 0
    seed: int | None = None

    #: BSS별 설정. None이면 위 축약형으로 BSS 1개를 만든다.
    bss: list[BssConfig] | None = None

    timing: TimingConfig = field(default_factory=TimingConfig)
    phy: PhyConfig = field(default_factory=PhyConfig)
    edca: EdcaConfig = field(default_factory=EdcaConfig)
    pedca: PedcaConfig = field(default_factory=PedcaConfig)
    traffic: TrafficConfig = field(default_factory=TrafficConfig)
    topology: TopologyConfig = field(default_factory=TopologyConfig)
    trace: TraceConfig = field(default_factory=TraceConfig)

    agile_mode: AgileMode = AgileMode.OFF
    phy_model: PhyModel = PhyModel.IDEAL
    strict_standard: bool = True
    rts_cts: bool = True
    # 속도 비교 실험용. 단일 BSS·전원 가청 ideal에서만 사용한다.
    schedule_traffic: bool = False
    skip_stable_rx: bool = False
    # 다음 MAC 사건으로 이동한다. 도착 예약을 함께 켜고 원래 셔플 난수열을 유지한다.
    jump_mac_events: bool = False

    def __post_init__(self) -> None:
        if self.bss is not None:
            for i, b in enumerate(self.bss):
                b.bss_id = i
                b.__post_init__()   # bss_id가 정해진 뒤 다시 검증한다
        else:
            self.resolve_bss()      # 축약형 값 검증
        self.apply_agile_mode()
        # AGILE LOW 모드는 표준 인코딩 범위를 벗어나므로 strict 검사를 완화한다.
        self.pedca.validate(strict=self.strict_standard and self.agile_mode is not AgileMode.LOW)
        # 명시형 BSS의 `pedca`는 위 검사가 보지 않는다(축약형 전용 — 명시형의 `self.pedca`는
        # 쓰이지 않는 기본값이다). 연구 확장 `dsr_min`(결정 33)을 쓴 BSS만 같은 규칙으로 본다 —
        # 0이 아닐 때만 돌므로 기존 명시형 설정의 검증 결과는 그대로다.
        for b in self.bss or ():
            if b.pedca.dsr_min != 0:
                b.pedca.validate(
                    strict=self.strict_standard and b.agile_mode is not AgileMode.LOW
                )
        self._check_cca_blind_window()
        if self.trace.receptions and not self.trace.frames:
            raise ValueError(
                "trace.receptions는 trace.frames를 켜야 의미가 있다 "
                "(수신 기록이 frame_id로 프레임을 가리킨다)"
            )
        if self.phy.capture_restart_db is not None:
            raise NotImplementedError(
                "capture restart는 미구현이다. 설계안 2.2(b)가 no-restart를 기본으로 "
                "정했고, restart를 켜면 파라미터가 하나 늘고 재현성이 떨어진다. "
                "capture_restart_db=None으로 둘 것."
            )

    def _check_cca_blind_window(self) -> None:
        """CCA 사각지대 단순화가 성립하는 조건을 검증한다.

        표준(§10.23.2.4 a/b): STA는 T - aRxTxTurnaroundTime 에 판정하고 T에 전송한다.
        그 시점 CCA는 aCCATime 지연이 있으므로, 판정에 반영되는 것은
        T - aRxTxTurnaroundTime - aCCATime 이전에 **시작된** 전송뿐이다.
          -> 표준의 사각지대 = (T - turnaround - cca, T]

        본 시뮬레이터: 전송 시각 T에 평가하고 T - aCCATime 이전 시작분만 본다.
          -> 본 모델의 사각지대 = (T - cca, T]

        두 사각지대의 차이 구간은 (T - turnaround - cca, T - cca] 이며 폭은 turnaround다.
        전송은 슬롯 경계(간격 aSlotTime)에만 시작되므로, 직전 전송 기회는 T - aSlotTime이다.
        따라서 aSlotTime > turnaround + cca 이면 그 차이 구간 안에 전송 시작점이 존재할 수
        없고, 두 모델은 **관측적으로 동일**하다.

        기본값에서 9 > 4 + 4 = 8 이므로 1us 여유로 성립한다. 파라미터를 바꿔 이 조건이
        깨지면 조용히 결과가 달라지므로 여기서 막는다.

        **전제의 한계 (2026-11-23, 표준 타이밍):** 위 논증은 모든 STA가 **같은 슬롯 격자**에 있다고
        본다. 표준 타이밍에서는 EIFS 격자(EIFS − DIFS = 16 + 44 = 60 = 6σ + 6)가 AIFS 격자와 응답
        타임아웃 격자(S + σ + 20 = 45 = 5σ, 결정 132 — AIFS 격자와 맞음)에서 6 µs 어긋나, 다른 STA가
        4–8 µs 앞서 시작한 송신을 이 모델은 보고(미룸) 표준 모델은 못 보는(충돌) 경우가 생길 수 있다.
        실측은 기본 500 ms·intel 16대 400 ms 모두 0건이다(docs/GUIDE.md §8 "판정 시점 모델과 어긋난
        슬롯 격자").
        옛 타이밍(EIFS − DIFS = 45 = 5σ)에서는 격자가 늘 맞았다.
        """
        t = self.timing
        blind = t.rx_tx_turnaround_time + t.cca_time
        if t.slot_time <= blind:
            raise ValueError(
                f"aSlotTime({t.slot_time}us) <= aRxTxTurnaroundTime({t.rx_tx_turnaround_time}) "
                f"+ aCCATime({t.cca_time}) = {blind}us.\n"
                "이 조건에서는 '전송 시각에 평가한다'는 단순화가 표준의 판정 시점 모델과 "
                "달라진다 (사각지대 차이 구간에 전송 시작점이 들어올 수 있음).\n"
                "aRxTxTurnaroundTime을 명시적으로 모델링하도록 수정하거나 슬롯 시간을 늘려야 한다."
            )

    def resolve_bss(self) -> list[BssConfig]:
        """BSS 목록을 확정한다. 축약형이면 **호출 시점의 값으로** 만든다.

        축약형을 __post_init__에서 미리 굳히면 안 된다. 기존 코드가

            cfg = SimConfig(...)
            cfg.pedca = paper_compat_pedca()     # 생성 후 통째로 교체

        처럼 쓰기 때문에, 생성 시점의 객체를 붙잡아 두면 이 교체가 조용히 무시된다.
        Simulator가 초기화 때 한 번 호출해 결과를 보관하므로, 실행 중에 목록이
        바뀌는 일은 없다.
        """
        if self.bss is not None:
            return self.bss
        return [
            BssConfig(
                num_sta=self.num_sta, num_vo=self.num_vo, num_pedca=self.num_pedca,
                edca=self.edca, pedca=self.pedca, traffic=self.traffic,
                agile_mode=self.agile_mode,
            )
        ]

    def apply_agile_mode(self) -> None:
        """AGILE 모드에 따라 AIFSN을 설정한다 (AGILE 논문 Table 2).

        축약형으로 만든 BSS는 edca/pedca 객체를 공유하므로 함께 반영된다.
        BSS를 직접 준 경우에는 각 BssConfig.apply_agile_mode()를 쓸 것.

        DS-CTS 슬롯 호환 플래그 `pedca.legacy_ds_slot_aifsn`도 `BssConfig.apply_agile_mode`와
        같은 규칙으로 정한다 — LOW만 True, OFF/HIGH는 False (BUG-17).
        """
        if self.agile_mode is AgileMode.OFF:
            self.edca.aifsn.update({"VO": 2, "BE": 3})
            self.pedca.aifsn = 2
            self.pedca.legacy_ds_slot_aifsn = False
        elif self.agile_mode is AgileMode.HIGH:
            self.edca.aifsn.update({"VO": 4, "BE": 5})
            self.pedca.aifsn = 2
            self.pedca.legacy_ds_slot_aifsn = False
        elif self.agile_mode is AgileMode.LOW:
            self.edca.aifsn.update({"VO": 2, "BE": 5})
            self.pedca.aifsn = 3
            self.pedca.legacy_ds_slot_aifsn = True

    def with_agile_mode(self, mode: AgileMode) -> "SimConfig":
        """AGILE 모드만 바꾼 사본을 반환한다 (에이전트가 런타임에 사용)."""
        clone = replace(
            self,
            agile_mode=mode,
            edca=EdcaConfig(
                a_cwmin=self.edca.a_cwmin,
                a_cwmax=self.edca.a_cwmax,
                aifsn=dict(self.edca.aifsn),
                cwmin=dict(self.edca.cwmin),
                cwmax=dict(self.edca.cwmax),
                txop_limit=dict(self.edca.txop_limit),
                # 같은 이유로 TXOP limit 무작위화도 사본에 실어야 한다 — 빠지면
                # 에이전트가 AGILE 모드를 바꾸는 순간 burstiness가 사라진다.
                txop_limit_random=dict(self.edca.txop_limit_random),
                short_retry_limit=self.edca.short_retry_limit,
                msdu_lifetime_us=dict(self.edca.msdu_lifetime_us),
                # BA 설정이 사본에서 조용히 사라지면 에이전트가 AGILE 모드를 바꾸는
                # 순간 집성이 꺼진다. frozenset은 불변이라 그대로 넘겨도 된다.
                block_ack_acs=self.edca.block_ack_acs,
                ba_buffer_size=self.edca.ba_buffer_size,
                # 같은 이유로 다중 교환/TXOP sharing도 사본에 실어야 한다 —
                # 빠지면 에이전트가 AGILE 모드를 바꾸는 순간 TXOP 구조가 달라진다.
                multi_exchange=self.edca.multi_exchange,
                txop_sharing=self.edca.txop_sharing,
            ),
        )
        return clone


def paper_compat_pedca(**overrides) -> PedcaConfig:
    """AGILE / GLOBECOM 논문의 P-EDCA 모델을 재현하는 설정.

    두 논문은 D1.x 이전 기고문 기반이라 QSRC 게이트, DSr 랜덤화, PSRC 상한이 없다.
    발표된 결과를 재현할 때 이 설정을 쓴다. **타이밍은 여기서 바꾸지 않는다** — 2026-11-23부터
    기본 타이밍이 표준(aSIFSTime 16 µs 등, 결정 126, 127)이므로, 발표된 수치를 다시 내려면
    `apply_paper_timing(cfg)`로 두 논문 Table 1의 타이밍과 옛 PPDU 식도 함께 줄 것
    (`--paper-model`은 둘 다 한다).

    P-EDCA AIFSN은 여기서 정하지 않는다(기본 2 — AGILE 모드가 덮어쓴다). 그래서 DS-CTS
    슬롯 호환 플래그(`legacy_ds_slot_aifsn`, BUG-17)도 따로 켤 필요가 없다: AIFSN 2에서는
    논문 모델(PEDCA AIFS + DSr)과 표준(2+DSr)이 같은 슬롯이고, AIFSN 3인 AGILE LOW는
    `apply_agile_mode()`가 플래그를 켠다.
    """
    base = dict(
        require_qsrc_gate=False,
        randomize_ds_slot=False,
        enforce_psrc_limit=False,
        # short contention 백오프는 U[0, 7]. legacy 원본이 근거다:
        #   legacy/EDCA_basic_r11_icrex.py:549
        #   self.backoff_counter_PEDCA = random.randint(0, 7)
        # 즉 CWmin=CWmax=7이고, 우연히 D2.0 Table 37-1과 같은 값이다.
        # (V2 초기 구현은 여기에 cwmin=0을 넣어 첫 시도 백오프가 항상 0이 됐고,
        #  P-EDCA STA 두 대가 매번 같은 슬롯에 전송해 AC_VO의 17%가 폐기됐다.
        #  근거 없는 값이었으므로 제거함.)
        cwmin=7,
        cwmax=7,
        cwds=0,
        # legacy: defersignal['duration'] = 7*aSlotTime  (PEDCA_sim.py:768)
        ds_duration=7 * TimingConfig().slot_time,
        # 두 논문 Fig. 3: DS-CTS를 받은 P-EDCA STA도 short contention에 합류한다(결정 134 전 V2의 가정 — 표준은
        # DS-CTS를 보낸 STA만 경쟁한다, D2.1 §37.2.2 ¶1).
        legacy_ds_cts_join=True,
    )
    base.update(overrides)
    return PedcaConfig(**base)


#: 재현 프리셋이 쓰는 PPDU 길이 모델 (`PhyConfig.ppdu_model`) — 2026-11-23 이전 V2 식.
PAPER_PPDU_MODEL = "he_su_legacy_v2"


def apply_paper_timing(cfg: "SimConfig") -> "SimConfig":
    """`cfg`의 타이밍과 PPDU 길이 식을 앞선 두 논문·옛 V2 결과의 것으로 바꾼다 (제자리, 같은 객체 반환).

    `timing = paper_timing()`, `phy.ppdu_model = "he_su_legacy_v2"`(나머지 PHY 필드는 그대로), 그리고 모든
    P-EDCA 설정의 DS-CTS 합류 호환 플래그 `legacy_ds_cts_join = True`(결정 134 전 동작).
    `paper_compat_pedca()`·`--paper-model`·AGILE 논문 재현처럼 **발표된 결과를 다시 내는 경로**가
    부른다 — 이 둘을 함께 바꾸면 2026-11-23 이전 코드와 같은 지문이 나온다(tests/test_activity.py
    `test_paper_timing_reproduces_the_pre_standard_fingerprint`). 표준 타이밍(결정 126, 127)과 섞어
    쓰지 않는다.
    """
    cfg.timing = paper_timing()
    cfg.phy = replace(cfg.phy, ppdu_model=PAPER_PPDU_MODEL, packet_extension_us=0)
    # 옛 V2는 DS-CTS를 받은 P-EDCA STA도 경쟁에 합류시켰다(결정 134 전 모델링 가정). 제자리에서 켠다 —
    # BSS 설정이 같은 PedcaConfig를 나눠 가져도 모두 켜는 것이 맞다.
    # `bss`가 None이면(단일 BSS 단축형) 시뮬레이터가 `cfg.pedca`로 BSS를 만든다.
    cfg.pedca.legacy_ds_cts_join = True
    for bss in cfg.bss or ():
        bss.pedca.legacy_ds_cts_join = True
    return cfg
