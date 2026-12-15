"""PHY airtime 계산.

legacy/calcduration.py 대비 수정 사항:
  1. airtime = ceil(symbols / (GI+SYMBOLTIME)) -> symbols * (GI+SYMBOLTIME)
     나눗셈이라 심볼 수가 늘어날수록 airtime이 줄어드는 역전 현상이 있었다.
     (190B VO 프레임 기준 45us로 계산되던 것이 올바르게 58us가 된다.)
  2. 80MHz의 data tone 수를 996(RU 크기) -> 980(실제 data tone)으로 수정.
     이래야 논문에 기재된 720.6 Mbps (MCS7/80MHz/Nss2/GI0.8)가 정확히 나온다.
  3. coding rate를 0.83 근사값 대신 정확한 분수(5/6 등)로 사용.

2026-11-23 표준 타이밍 정렬(결정 126, 127): 데이터 PPDU 길이 식을 형식별 모델
(`DataPpduModel`, `PhyConfig.ppdu_model`)로 모았다. 기본 HE SU 모델은 SERVICE 16 비트와
LDPC 패딩·여분 심볼(REVmf D3.1 §27.3.12), PE(`packet_extension_us`, 기본 0)를 넣는다.
옛 식은 재현 전용 모델 `he_su_legacy_v2`로 남겼다.
"""

from __future__ import annotations

import math
from fractions import Fraction
from functools import lru_cache

from .config import PhyConfig, TimingConfig

# HE PPDU의 RU 크기별 data tone 수 (802.11ax Table 27-x)
_DATA_TONES = {20: 234, 40: 468, 80: 980, 160: 1960}

# MCS -> (bits per subcarrier per stream, coding rate)
_MCS_TABLE = {
    0: (1, Fraction(1, 2)),
    1: (2, Fraction(1, 2)),
    2: (2, Fraction(3, 4)),
    3: (4, Fraction(1, 2)),
    4: (4, Fraction(3, 4)),
    5: (6, Fraction(2, 3)),
    6: (6, Fraction(3, 4)),
    7: (6, Fraction(5, 6)),
    8: (8, Fraction(3, 4)),
    9: (8, Fraction(5, 6)),
    10: (10, Fraction(3, 4)),
    11: (10, Fraction(5, 6)),
}


def data_tones(bandwidth_mhz: int) -> int:
    if bandwidth_mhz not in _DATA_TONES:
        raise ValueError(f"지원하지 않는 채널 대역폭: {bandwidth_mhz} MHz")
    return _DATA_TONES[bandwidth_mhz]


def bits_per_symbol(phy: PhyConfig) -> float:
    """한 OFDM 심볼이 실어 나르는 데이터 비트 수."""
    if phy.mcs not in _MCS_TABLE:
        raise ValueError(f"지원하지 않는 MCS 인덱스: {phy.mcs}")
    bpscs, coding = _MCS_TABLE[phy.mcs]
    return float(data_tones(phy.bandwidth_mhz) * bpscs * coding * phy.spatial_streams)


def preamble_duration(phy: PhyConfig) -> int:
    """데이터 PPDU 프리앰블 길이 (us). 모델별 식은 `DataPpduModel.preamble_us`."""
    return data_ppdu_model(phy).preamble_us(phy)


def phy_data_rate_mbps(phy: PhyConfig) -> float:
    """참고용 PHY 데이터 레이트 (Mb/s)."""
    return bits_per_symbol(phy) / (phy.symbol_time + phy.guard_interval)


def ppdu_duration(num_bytes: int, phy: PhyConfig) -> int:
    """MPDU(또는 A-MPDU) 바이트 수 -> 데이터 PPDU 전송 시간 (us, 올림).

    길이 식은 `phy.ppdu_model`이 고르는 `DataPpduModel`에 있다 (형식별로 바꿔 끼운다).
    """
    if num_bytes <= 0:
        raise ValueError(f"프레임 길이는 양수여야 한다: {num_bytes}")
    return _ppdu_duration_cached(num_bytes, phy)


@lru_cache(maxsize=1 << 17)
def _ppdu_duration_cached(num_bytes: int, phy: PhyConfig) -> int:
    """`ppdu_duration`의 캐시 — 같은 (바이트 수, PHY 설정)은 같은 값이다(PhyConfig는 frozen).

    표준 모델의 분수 계산(LDPC 절차)이 A-MPDU 묶기 루프에서 후보마다 불리므로 둔다(값은 그대로).
    """
    return data_ppdu_model(phy).duration_us(num_bytes, phy)


def bytes_for_duration(duration_us: int, phy: PhyConfig) -> int:
    """주어진 airtime 안에 담을 수 있는 최대 MPDU 바이트 수 (`ppdu_duration`의 역).

    full-buffer AC가 TXOP limit을 꽉 채우는 데이터 프레임을 만들 때 사용한다.
    """
    return data_ppdu_model(phy).max_bytes(duration_us, phy)


# ======================================================================
# 데이터 PPDU 길이 모델 — 형식별로 바꿔 끼운다 (`PhyConfig.ppdu_model`)
# ======================================================================
class DataPpduModel:
    """데이터 PPDU 하나의 길이 규칙: 프리앰블, 데이터 심볼 수(SERVICE·FEC 패딩), PE.

    형식(HE SU, UHR MU …)마다 하위 클래스 하나를 두고 `PPDU_MODELS`에 이름으로 올린다.
    호출부(`ppdu_duration`·`bytes_for_duration`·`preamble_duration`)는 이 세 메서드만 쓴다.
    """

    name = ""
    #: 이 모델이 만드는 데이터 PPDU의 형식 (`frames.PpduFormat` 값) — 수신 쪽 aRxPHYStartDelay와
    #: EIFS 면제(TXOP_DURATION) 판정이 이 형식을 본다.
    ppdu_format = ""

    def preamble_us(self, phy: PhyConfig) -> int:
        """프리앰블 길이 (us, 정수로 올림 — 보고용). 길이 계산은 `duration_us`가 정확히 한다."""
        raise NotImplementedError

    def duration_us(self, num_bytes: int, phy: PhyConfig) -> int:
        raise NotImplementedError

    def max_bytes(self, duration_us: int, phy: PhyConfig) -> int:
        """`duration_us(L) <= duration_us`인 최대 L (없으면 0)."""
        raise NotImplementedError

    def rx_phy_start_delay_us(self, phy: PhyConfig, timing: TimingConfig) -> int:
        """이 형식의 PPDU를 **받을 때**의 aRxPHYStartDelay (us). 기본은 HE PHY 값(Table 27-61)."""
        return timing.rx_phy_start_delay


class LegacyV2HeSuPpdu(DataPpduModel):
    """2026-11-23 이전 V2의 HE SU 길이 식 — **재현 전용** (`apply_paper_timing`).

    ⌈8B / N_DBPS⌉ 심볼, SERVICE 16 비트·LDPC 여분 심볼·PE 없음. 심볼 길이를 부동소수
    (12.8 + 0.8 = 13.600000000000001)로 곱해 올리므로 심볼 수가 5의 배수일 때 1 µs가 더 붙는
    경우가 있다(예: 15심볼 → 205 µs, 정확히는 204). 옛 결과와 비트 동일해야 하므로 고치지 않는다.
    """

    name = "he_su_legacy_v2"
    ppdu_format = "he"

    def preamble_us(self, phy: PhyConfig) -> int:
        return phy.legacy_preamble + phy.he_preamble + phy.he_ltf * phy.spatial_streams

    def duration_us(self, num_bytes: int, phy: PhyConfig) -> int:
        symbols = math.ceil(num_bytes * 8 / bits_per_symbol(phy))
        payload_time = symbols * (phy.symbol_time + phy.guard_interval)
        return self.preamble_us(phy) + math.ceil(payload_time)

    def max_bytes(self, duration_us: int, phy: PhyConfig) -> int:
        payload_time = duration_us - self.preamble_us(phy)
        if payload_time <= 0:
            return 0
        symbols = int(payload_time // (phy.symbol_time + phy.guard_interval))
        return int(symbols * bits_per_symbol(phy) // 8)


#: SERVICE 필드 비트 수 N_service — REVmf D3.1 Table 27-13, §27.3.12.3 (Table 27-35: 16 비트).
HE_SERVICE_BITS = 16

#: N_SD,short (DCM 0) — REVmf D3.1 Table 27-34. 대역폭 → 전 대역 RU(242/484/996/2×996-tone).
_N_SD_SHORT = {20: 60, 40: 120, 80: 240, 160: 492}


def _exact(x: float) -> Fraction:
    """설정의 µs 실수(12.8, 0.8 …)를 십진 표기 그대로의 분수로 — 부동소수 올림 오차를 피한다."""
    return Fraction(str(x))


@lru_cache(maxsize=1 << 16)
def ldpc_nsym(
    apep_bytes: int, n_dbps: int, n_cbps: int, n_dbps_short: int, n_cbps_short: int,
    rate: Fraction, service_bits: int = HE_SERVICE_BITS,
) -> int:
    """LDPC 부호 SU PPDU(STBC 없음)의 데이터 심볼 수 N_SYM.

    REVmf D3.1 §27.3.12.2 식 (27-60)~(27-64)와 §27.3.12.5.3 식 (27-68)~(27-72),
    LDPC 부호화 단계 §19.3.11.7.5 Table 19-16·식 (19-37)~(19-38) 그대로다 (m_STBC = 1, N_tail = 0
    — LDPC에는 tail 비트가 없다, §27.3.12.1):

      N_SYM,init = ⌈(8·APEP + N_service) / N_DBPS⌉                                  (27-64)
      N_Excess  = (8·APEP + N_service) mod N_DBPS                                    (27-60)
      a_init    = 4 if N_Excess = 0 else min(⌈N_Excess / N_DBPS,short⌉, 4)           (27-61)
      N_pld     = (N_SYM,init − 1)·N_DBPS + N_DBPS,last,init                         (27-68)
      N_avbits  = (N_SYM,init − 1)·N_CBPS + N_CBPS,last,init                         (27-69)
      N_CW, L_LDPC ← Table 19-16;  N_shrt = max(0, N_CW·L·R − N_pld);
      N_punc = max(0, N_CW·L − N_avbits − N_shrt)
      여분 심볼 구간 조건: (N_punc > 0.1·N_CW·L·(1−R) AND N_shrt < 1.2·N_punc·R/(1−R))
                          OR N_punc > 0.3·N_CW·L·(1−R)
      조건이 참이고 a_init = 4이면 N_SYM = N_SYM,init + 1, 아니면 N_SYM,init      (27-71)/(27-72)

    여분 심볼 구간은 a_init < 4이면 마지막 심볼 안에서 패딩 경계만 옮기므로 심볼 수가 늘지
    않는다 — 심볼이 하나 느는 것은 마지막 심볼이 꽉 찬(a_init = 4) 경우뿐이다.
    """
    bits = 8 * apep_bytes + service_bits
    nsym_init = -(-bits // n_dbps)
    excess = bits % n_dbps
    a_init = 4 if excess == 0 else min(-(-excess // n_dbps_short), 4)
    dbps_last = a_init * n_dbps_short if a_init < 4 else n_dbps
    cbps_last = a_init * n_cbps_short if a_init < 4 else n_cbps
    n_pld = (nsym_init - 1) * n_dbps + dbps_last
    n_avbits = (nsym_init - 1) * n_cbps + cbps_last
    one_minus_r = 1 - rate
    # Table 19-16 (PPDU encoding parameters)
    if n_avbits <= 648:
        n_cw, length = 1, (1296 if n_avbits >= n_pld + 912 * one_minus_r else 648)
    elif n_avbits <= 1296:
        n_cw, length = 1, (1944 if n_avbits >= n_pld + 1464 * one_minus_r else 1296)
    elif n_avbits <= 1944:
        n_cw, length = 1, 1944
    elif n_avbits <= 2592:
        n_cw, length = 2, (1944 if n_avbits >= n_pld + 2916 * one_minus_r else 1296)
    else:
        n_cw, length = math.ceil(Fraction(n_pld) / (1944 * rate)), 1944
    n_shrt = max(Fraction(0), n_cw * length * rate - n_pld)
    n_punc = max(Fraction(0), n_cw * length - n_avbits - n_shrt)
    parity = n_cw * length * one_minus_r
    extra = (
        (n_punc > Fraction(1, 10) * parity
         and n_shrt < Fraction(6, 5) * n_punc * rate / one_minus_r)
        or n_punc > Fraction(3, 10) * parity
    )
    return nsym_init + 1 if (extra and a_init == 4) else nsym_init


class HeSuPpdu(DataPpduModel):
    """HE SU PPDU — REVmf D3.1 §27.4.3 TXTIME (STBC·midamble 없음, aSignalExtension 0):

        TXTIME = 20(L-STF 8 + L-LTF 8 + L-SIG 4) + T_RL-SIG 4 + T_HE-SIG-A 8 + T_HE-STF 4
                 + N_HE-LTF × T_HE-LTF-SYM + N_SYM × T_SYM + T_PE

    프리앰블은 기존 설정 필드(`legacy_preamble` 20, `he_preamble` 16, `he_ltf` 4 × N_SS = 1x HE-LTF
    + GI 0.8)로 44 µs(2 SS). N_SYM은 `ldpc_nsym`(SERVICE 16 비트 + LDPC 패딩·여분 심볼),
    T_SYM = `symbol_time + guard_interval`(Table 27-13 T_SYM1 = 13.6 µs), T_PE =
    `packet_extension_us`(기본 0).

    부호는 **LDPC로 가정한다**: 484/996/2×996-tone RU(40/80/160 MHz)에서는 LDPC만 쓸 수 있고
    (REVmf §27.3.12.5.1), 20 MHz(242-tone)에서는 BCC도 되지만 HE STA가 LDPC를 지원하면 LDPC를
    쓰는 것으로 둔다(구현 선택 — BCC면 tail 6 비트가 붙는다).
    """

    name = "he_su"
    ppdu_format = "he"

    def preamble_exact(self, phy: PhyConfig) -> Fraction:
        """프리앰블 길이 (us, 정확한 값). HE SU: 20 + 16 + N_HE-LTF × 4(1x HE-LTF + GI 0.8)."""
        return Fraction(phy.legacy_preamble + phy.he_preamble + phy.he_ltf * phy.spatial_streams)

    def preamble_us(self, phy: PhyConfig) -> int:
        return math.ceil(self.preamble_exact(phy))

    @staticmethod
    def coding(phy: PhyConfig) -> tuple[int, int, int, int, Fraction]:
        """(N_DBPS, N_CBPS, N_DBPS,short, N_CBPS,short, R).

        N_CBPS = N_SD × N_SS × N_BPSCS, N_DBPS = N_CBPS × R. N_SD는 `data_tones`(전 대역 RU의 데이터 톤),
        N_SD,short는 `_N_SD_SHORT`(HE Table 27-34 = EHT Table 36-47의 EHT-MCS 0–13 열 — UHR §38.3.16.3.5도
        이 표를 쓴다). N_CBPS × R가 정수가 아니면(996-tone 256-QAM 5/6: 7840 × 5/6 = 6533.3) **버림**으로
        정수를 만든다 — MCS 표(REVmf Table 27-xx, P802.11bn Table 38-70)가 6533으로 적는 것과 같은 처리다.
        2 SS(13066.7)의 표기는 원문 재확인 필요(0932 프리셋 MCS 9만 해당).
        """
        if phy.mcs not in _MCS_TABLE:
            raise ValueError(f"지원하지 않는 MCS 인덱스: {phy.mcs}")
        bpscs, rate = _MCS_TABLE[phy.mcs]
        if phy.bandwidth_mhz not in _N_SD_SHORT:
            raise ValueError(f"지원하지 않는 채널 대역폭: {phy.bandwidth_mhz} MHz")
        n_cbps = data_tones(phy.bandwidth_mhz) * phy.spatial_streams * bpscs
        n_cbps_short = _N_SD_SHORT[phy.bandwidth_mhz] * phy.spatial_streams * bpscs
        n_dbps = math.floor(n_cbps * rate)
        n_dbps_short = math.floor(n_cbps_short * rate)
        return n_dbps, n_cbps, n_dbps_short, n_cbps_short, rate

    def symbol_us(self, phy: PhyConfig) -> Fraction:
        """데이터 심볼 길이 T_SYM = 12.8 + GI (us, 정확한 값)."""
        return _exact(phy.symbol_time) + _exact(phy.guard_interval)

    def duration_us(self, num_bytes: int, phy: PhyConfig) -> int:
        nsym = ldpc_nsym(num_bytes, *self.coding(phy))
        # 프리앰블과 심볼 길이를 분수로 더해 한 번만 올린다 — 부동소수 오차로 1 µs가 붙지 않는다.
        return (math.ceil(self.preamble_exact(phy) + nsym * self.symbol_us(phy))
                + phy.packet_extension_us)

    def max_bytes(self, duration_us: int, phy: PhyConfig) -> int:
        budget = duration_us - self.preamble_exact(phy) - phy.packet_extension_us
        if budget <= 0:
            return 0
        nsym = math.floor(budget / self.symbol_us(phy))
        n_dbps = self.coding(phy)[0]
        num_bytes = max((nsym * n_dbps - HE_SERVICE_BITS) // 8, 0)
        # LDPC 여분 심볼이 붙어 넘칠 수 있다(마지막 심볼이 꽉 찬 경우) — 들어갈 때까지 줄인다.
        while num_bytes > 0 and self.duration_us(num_bytes, phy) > duration_us:
            num_bytes -= 1
        return num_bytes


#: UHR 프리앰블 필드 길이 (us) — P802.11bn D2.1 Table 38-19 (Timing-related constants):
#: T_L-STF 8, T_L-LTF 8, T_L-SIG 4, T_RL-SIG 4, T_U-SIG 8 (= 2 × 4), T_UHR-SIG 4(심볼당),
#: T_UHR-STF-NT 4 (UHR MU PPDU). UHR-LTF 심볼 = T_UHR-LTF-2X 6.4 + GI 0.8 = 7.2.
UHR_PRE_UHR_FIELDS_US = 8 + 8 + 4 + 4 + 8
UHR_SIG_SYMBOL_US = 4
UHR_STF_NT_US = 4
UHR_LTF_2X_SYMBOL_US = Fraction(64, 10) + Fraction(8, 10)

#: 단일 사용자 전송의 UHR-SIG 공통 부호화 블록 길이 (비트) — P802.11bn D2.1 Table 38-31:
#: Common field 19 + User field 23 + CRC 4 + Tail 6 = 52 (§38.3.15.9.5: non-OFDMA에서 Common field는
#: 첫 User field와 함께 한 블록으로 부호화된다).
UHR_SIG_SU_BLOCK_BITS = 19 + 23 + 4 + 6
#: UHR-SIG MCS → 20 MHz 콘텐츠 채널당 N_DBPS — Table 38-84 (N_SD 52: MCS 0 BPSK 1/2 = 26,
#: MCS 1 QPSK 1/2 = 52, MCS 3 16-QAM 1/2 = 104; 4 µs 심볼에서 6.5/13/26 Mb/s).
UHR_SIG_NDBPS = {0: 26, 1: 52, 3: 104}


def uhr_ltf_count(spatial_streams: int) -> int:
    """N_UHR-LTF — 공간 스트림 수에서 정한다(1→1, 2→2, 3·4→4, 5·6→6, 7·8→8).

    UHR-LTF 심볼 수 규칙은 EHT(REVmf D3.1 §36.3.12.10, Table 36-37 계열)를 따른다고 보았다 —
    **원문 재확인 필요**(bn D2.1의 해당 표는 이 작업에서 열지 않았다). 2 SS → 2(결정 130의 지시와 같음).
    """
    if not 1 <= spatial_streams <= 8:
        raise ValueError(f"지원하지 않는 공간 스트림 수: {spatial_streams}")
    return spatial_streams if spatial_streams <= 2 else 2 * math.ceil(spatial_streams / 2)


class UhrMuPpdu(HeSuPpdu):
    """단일 사용자(non-OFDMA) UHR MU PPDU — P802.11bn D2.1 §38.4.3 식 (38-77):

        TXTIME = 20 + T_UHR-PREAMBLE + N_SYM × T_SYM + T_PE + SignalExtension(0, 5/6 GHz)
        T_UHR-PREAMBLE = T_RL-SIG + T_U-SIG + N_UHR-SIG × T_UHR-SIG + T_UHR-STF-NT
                         + N_UHR-LTF × T_UHR-LTF-SYM                      (§38.3.29 RXTIME 식, UHR MU)

    - 프리앰블: 8 + 8 + 4 + 4 + 8 + 4 × N_UHR-SIG + 4 + N_UHR-LTF × 7.2(2x UHR-LTF, GI 0.8) µs.
      2 SS, UHR-SIG MCS 0(N_UHR-SIG 2)이면 58.4 µs.
    - N_UHR-SIG(`n_uhr_sig`): 단일 사용자 블록 52 비트(Table 38-31)를 UHR-SIG MCS의 N_DBPS로 나눈 올림 —
      §38.3.15.7.2 "In a UHR SU transmission, the Number Of UHR-SIG Symbols field shall be set to 0 if the
      UHR-SIG MCS field is set to 1 or 2, or 1 if … set to 0"(필드 값 = 심볼 수 − 1)과 같은 답이다.
    - 데이터: §38.3.16.3.5 → EHT §36.3.13.3.5(REVmf D3.1 식 (36-47)~(36-59)) — 단일 사용자에서 HE의
      식 (27-60)~(27-72)와 같은 절차다(`ldpc_nsym`). N_service 16(Table 36-19), N_SD,short Table 36-47
      (996-tone 240). LDPC 부호어는 2xLDPC(3888 비트, 선택 기능 §38.1.1)를 쓰지 않으므로 Table 38-16이
      Table 19-16과 같다. MCS 표(Table 38-70, 996-tone): UHR-MCS 7 = 64-QAM 5/6, N_SD 980, N_DBPS 4900/SS
      → 2 SS 9800 비트/심볼, 0.8 µs GI에서 720.6 Mb/s(HE와 같은 값). T_SYM = 12.8 + 0.8.
    - LDPC 가정: 996-tone 이상은 LDPC만 쓴다(EHT와 같음); 20 MHz도 LDPC로 둔다(구현 선택).
    - T_PE = `packet_extension_us`(기본 0, 결정 129).
    """

    name = "uhr_mu"
    ppdu_format = "uhr"

    @staticmethod
    def n_uhr_sig(phy: PhyConfig) -> int:
        """UHR-SIG 심볼 수 (단일 사용자) = ⌈52 / N_DBPS(UHR-SIG MCS)⌉ → MCS 0: 2, MCS 1·3: 1."""
        return -(-UHR_SIG_SU_BLOCK_BITS // UHR_SIG_NDBPS[phy.uhr_sig_mcs])

    def preamble_exact(self, phy: PhyConfig) -> Fraction:
        return (UHR_PRE_UHR_FIELDS_US + UHR_SIG_SYMBOL_US * self.n_uhr_sig(phy) + UHR_STF_NT_US
                + uhr_ltf_count(phy.spatial_streams) * UHR_LTF_2X_SYMBOL_US)

    def rx_phy_start_delay_us(self, phy: PhyConfig, timing: TimingConfig) -> int:
        """UHR MU PPDU의 aRxPHYStartDelay = 32 + 4 × N_UHR-SIG (P802.11bn D2.1 Table 38-61)."""
        return 32 + 4 * self.n_uhr_sig(phy)


#: 이름 → 모델. `config.PPDU_MODEL_NAMES`와 키가 같아야 한다(tests/test_standard_timing.py).
PPDU_MODELS: dict[str, DataPpduModel] = {
    m.name: m for m in (UhrMuPpdu(), HeSuPpdu(), LegacyV2HeSuPpdu())
}


def data_ppdu_model(phy: PhyConfig) -> DataPpduModel:
    """`phy.ppdu_model`이 가리키는 데이터 PPDU 길이 모델."""
    return PPDU_MODELS[phy.ppdu_model]


#: A-MPDU 서브프레임 앞에 붙는 MPDU delimiter 길이 (B).
#: IEEE P802.11REVmf D2.1 §9.7.1 ¶0: A-MPDU 서브프레임 = **4옥텟 MPDU delimiter**
#: + MPDU + (마지막이 아니면) 경계 패딩.
AMPDU_DELIMITER_BYTES = 4

#: A-MPDU 서브프레임 경계 정렬 단위 (B). 같은 조문: 마지막 서브프레임을 제외한
#: 각 서브프레임은 전체 길이가 4의 배수가 되도록 최대 3옥텟의 패딩을 덧붙인다.
AMPDU_SUBFRAME_ALIGNMENT = 4

#: A-MPDU 길이 상한 (B). §26.6.1 NOTE 1 / Table 9-38 (Maximum A-MPDU Length Exponent).
#:
#: **본 시뮬레이터는 이 상한을 강제하지 않는다.** 강제할 필요가 없기 때문이다 —
#: 기본 설정(MCS7/80MHz/Nss2 = 720 Mb/s)에서 6.5 MB를 보내려면 72 ms가 걸리는데,
#: TXOP limit은 가장 긴 AC조차 4.096 ms다. 시간 예산과 BA buffer size(<=256)가
#: 항상 훨씬 먼저 걸린다. 값을 문서로 남겨 두어, 나중에 TXOP limit이나 PHY 레이트가
#: 크게 바뀌면 여기를 확인하게 한다.
MAX_AMPDU_LENGTH_BYTES = 6_500_631


def ampdu_bytes(mpdu_bytes: list[int]) -> int:
    """A-MPDU 서브프레임들의 총 바이트 수 (delimiter·패딩 포함).

    IEEE P802.11REVmf D2.1 §9.7.1 ¶0:

        각 A-MPDU 서브프레임은 4옥텟 MPDU delimiter 뒤에 MPDU가 오고,
        **마지막 서브프레임이 아니면** 서브프레임 길이가 4옥텟의 배수가 되도록
        패딩 옥텟(최대 3)을 덧붙인다.

    즉 총합 = Σ_{i<k-1} align4(4 + m_i) + (4 + m_{k-1}) 이다.
    마지막 서브프레임에 패딩이 없는 것이 핵심 — 그것이 A-MPDU의 끝을 정의한다.
    """
    if not mpdu_bytes:
        raise ValueError("A-MPDU에는 MPDU가 최소 1개 있어야 한다 (§9.7.3)")
    total = 0
    last = len(mpdu_bytes) - 1
    for i, num_bytes in enumerate(mpdu_bytes):
        if num_bytes <= 0:
            raise ValueError(f"MPDU 길이는 양수여야 한다: {num_bytes}")
        subframe = AMPDU_DELIMITER_BYTES + num_bytes
        if i != last:
            subframe += -subframe % AMPDU_SUBFRAME_ALIGNMENT
        total += subframe
    return total


def ampdu_duration(mpdu_bytes: list[int], phy: PhyConfig) -> int:
    """A-MPDU 하나의 PPDU 전송 시간 (us, 올림).

    §9.7.3 (Table 9-769): data enabled immediate response context의 A-MPDU는
    같은 TID·같은 BA agreement에 속하는 QoS Data MPDU 여러 개를 담고 BlockAck
    하나로 응답받는다. 전송 시간은 **PPDU 하나**의 것이므로, 서브프레임 바이트를
    전부 더한 뒤 `ppdu_duration`을 **한 번만** 부른다 (프리앰블도 하나뿐이다).

    `mpdu_bytes`가 1개짜리여도 A-MPDU 형식이면 delimiter 4B가 붙는다 —
    단일 MPDU를 그냥 보낼 때(`ppdu_duration`)와는 다른 값이다.
    """
    return ppdu_duration(ampdu_bytes(mpdu_bytes), phy)


def single_frame_txop_duration(
    frame_bytes: int, phy: PhyConfig, timing: TimingConfig
) -> int:
    """데이터 프레임 **1개** 교환의 TXOP 길이.

    RTS + SIFS + CTS + SIFS + DATA + SIFS + ACK.

    BA agreement가 **없는** AC의 TXOP 길이다 — 집성이 없으므로 TXOP 하나에
    MSDU 하나다. BA가 있는 AC는 이 경로를 쓰지 않는다: `EdcaConfig.txop_limit[ac]`가
    통째로 예산이 되고, 그 안에 A-MPDU를 채운다 (`sta.py::_txop_duration`).
    """
    return (
        timing.rts_time
        + timing.cts_time
        + ppdu_duration(frame_bytes, phy)
        + timing.ack_tx_time
        + 3 * timing.sifs_time
    )


def vo_txop_duration(vo_frame_bytes: int, phy: PhyConfig, timing: TimingConfig) -> int:
    """AC_VO TXOP 길이 = RTS + SIFS + CTS + SIFS + DATA + SIFS + ACK.

    두 논문 모두 VO TXOP을 '실제 프레임 교환 시퀀스 길이'로 정의한다
    (802.11 기본값 2.080ms를 그대로 쓰지 않는다).

    계산은 `single_frame_txop_duration`과 같다 — AC_VO라는 **용도**를 이름으로
    남겨 둔 것이고, 그 이름이 근거(두 논문 Table 1)를 가리킨다.
    """
    return single_frame_txop_duration(vo_frame_bytes, phy, timing)
