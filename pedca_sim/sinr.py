"""SINR 기반 수신 판정 (`phy_model='precise'`).

`simple`은 "복조 가능한 프레임이 둘 이상 겹치면 실패"로 판정한다. `precise`는
그 판정 하나를 **SINR ≥ 요구 SNR**로 바꾼다. 새 구조는 없다.

## 요구 SNR을 어떻게 얻는가

Table 36-69(Receiver minimum input level sensitivity)는 **감도**를 주지 요구 SNR을
주지 않는다. 그런데 감도 값에는 수신기 가정이 들어 있고, 표준이 그것을 명시한다.

    §17.3.10.2 — "The minimum input levels are measured at the antenna connector
                  (**noise factor of 10 dB and 5 dB implementation margins**
                  are assumed)."
    §18.4.8.2  — "A noise figure of 10 dB and an implementation loss of 5 dB
                  are assumed."

따라서 순수 요구 SNR은 그 두 항을 빼면 나온다:

    요구 SNR = 감도 − 열잡음(BW) − 10 dB(NF) − 5 dB(구현 마진)

**이 값은 대역폭과 무관하다.** 감도와 열잡음이 둘 다 10·log10(BW)로 스케일하므로
차가 상쇄된다 (Table 36-69의 20/40/80/160/320 MHz 열로 확인: 64-QAM 5/6이 전부 22 dB).
그래서 표를 (변조, 부호율) 하나로 색인한다.

> **출처 등급 주의.** 감도 표는 clause 36(EHT/UHR) 원문 ✅, NF 10 / 마진 5 전제는
> clause 17·18에 명시되어 있고 clause 36에는 재기술되어 있지 않다. 두 표의 값이
> 일치하므로(BPSK 1/2 = −82, 64-QAM 3/4 = −65 @20 MHz) 같은 관례로 보는 것이
> 합리적이지만, **clause 36에 대해서는 추론**이다. docs/REFERENCES.md 참조.

## 구현 마진

`PhyConfig.implementation_margin_db`의 기본값은 **5 dB**로, 표준이 감도 값에
가정한 것과 같다. 즉 기본 설정은 "규격을 겨우 만족하는 수신기"를 모사한다.
0으로 두면 이상적 수신기가 된다.
"""

from __future__ import annotations

import math
from typing import Dict, Tuple

__all__ = [
    "SENSITIVITY_20MHZ_DBM",
    "max_mcs_for_snr",
    "MCS_MODULATION",
    "NF_ASSUMED_DB",
    "IMPLEMENTATION_MARGIN_ASSUMED_DB",
    "required_snr_db",
    "required_snr_for_mcs",
    "CONTROL_FRAME_MODULATION",
]

#: Table 36-69 (IEEE P802.11REVmf/D2.1 §36.3.23), 20 MHz PPDU 열. ✅ 원문 확인.
SENSITIVITY_20MHZ_DBM: Dict[Tuple[str, str], float] = {
    ("BPSK", "1/2"): -82.0,
    ("QPSK", "1/2"): -79.0,
    ("QPSK", "3/4"): -77.0,
    ("16-QAM", "1/2"): -74.0,
    ("16-QAM", "3/4"): -70.0,
    ("64-QAM", "2/3"): -66.0,
    ("64-QAM", "3/4"): -65.0,
    ("64-QAM", "5/6"): -64.0,
    ("256-QAM", "3/4"): -59.0,
    ("256-QAM", "5/6"): -57.0,
    ("1024-QAM", "3/4"): -54.0,
    ("1024-QAM", "5/6"): -52.0,
    ("4096-QAM", "3/4"): -49.0,
    ("4096-QAM", "5/6"): -46.0,
}

#: HE/EHT/UHR MCS -> (변조, 부호율).
MCS_MODULATION: Dict[int, Tuple[str, str]] = {
    0: ("BPSK", "1/2"),
    1: ("QPSK", "1/2"),
    2: ("QPSK", "3/4"),
    3: ("16-QAM", "1/2"),
    4: ("16-QAM", "3/4"),
    5: ("64-QAM", "2/3"),
    6: ("64-QAM", "3/4"),
    7: ("64-QAM", "5/6"),
    8: ("256-QAM", "3/4"),
    9: ("256-QAM", "5/6"),
    10: ("1024-QAM", "3/4"),
    11: ("1024-QAM", "5/6"),
    12: ("4096-QAM", "3/4"),
    13: ("4096-QAM", "5/6"),
}

#: non-HT 제어 프레임(RTS/CTS/ACK/DS-CTS)은 6 Mb/s = BPSK 1/2로 나간다.
#: DS-CTS는 D2.0 §37.2.2 ¶2가 6 Mb/s non-HT로 고정한다.
CONTROL_FRAME_MODULATION: Tuple[str, str] = ("BPSK", "1/2")

#: 감도 표가 가정한 수신기 잡음 지수 (§17.3.10.2, §18.4.8.2).
NF_ASSUMED_DB = 10.0
#: 감도 표가 가정한 구현 마진 (같은 조문).
IMPLEMENTATION_MARGIN_ASSUMED_DB = 5.0

_THERMAL_20MHZ_DBM = -174.0 + 10.0 * math.log10(20e6)


def required_snr_db(modulation: str, rate: str) -> float:
    """순수 요구 SNR (dB). 대역폭과 무관하다 — 모듈 독스트링 참조."""
    try:
        sensitivity = SENSITIVITY_20MHZ_DBM[(modulation, rate)]
    except KeyError:
        raise KeyError(
            f"Table 36-69에 없는 조합: {modulation} {rate}. "
            f"사용 가능: {sorted(SENSITIVITY_20MHZ_DBM)}"
        ) from None
    return (
        sensitivity - _THERMAL_20MHZ_DBM - NF_ASSUMED_DB
        - IMPLEMENTATION_MARGIN_ASSUMED_DB
    )


def required_snr_for_mcs(mcs: int) -> float:
    try:
        modulation, rate = MCS_MODULATION[mcs]
    except KeyError:
        raise KeyError(
            f"MCS {mcs}는 매핑에 없다. 사용 가능: {sorted(MCS_MODULATION)}"
        ) from None
    return required_snr_db(modulation, rate)


def max_mcs_for_snr(snr_db: float, margin_db: float = 0.0) -> int | None:
    """이 SNR에서 쓸 수 있는 **가장 높은 MCS**. 없으면 None.

    **rate adaptation 알고리즘이 아니다.** 802.11은 MCS 집합과 rate 시그널링만
    정의하고 선택 알고리즘은 구현에 맡긴다 (Minstrel/SampleRate/RRAA는 전부 벤더
    선택이다). 그래서 본 시뮬레이터는 rate adaptation을 구현하지 않는다 —
    근거 없는 알고리즘을 고르면 결과 귀속이 불가능해지고, 부하 축이 트래픽 모델과
    겹친다 (docs/GUIDE.md 8절).

    이 함수의 용도는 둘뿐이다.

    1. **시나리오의 MCS를 링크 예산에서 고르고 논문에 밝히기 위해.**
       "셀 반경 R에서 가장자리가 닫히는 최고 MCS를 골랐다"는 알고리즘이 아니라
       링크 예산 서술이므로 근거 없는 선택이 아니다.
    2. `Topology.link_budget()`이 고정 MCS 가정이 깨진 링크를 세기 위해.
    """
    best = None
    for mcs in sorted(MCS_MODULATION):
        if required_snr_for_mcs(mcs) + margin_db <= snr_db:
            best = mcs
    return best
