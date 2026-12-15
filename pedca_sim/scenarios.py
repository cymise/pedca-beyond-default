"""공인 평가 문서 재현용 시나리오 프리셋 — **검증 세트**와 **본실험 세트**.

여기 있는 것은 "우리 시뮬레이터가 제3자 문서의 곡선을 재현하는가"(검증 세트,
11-26/0932r2)와 "그 문서들의 설정 위에서 본실험을 돌린다"(본실험 세트,
11-24/1144r1)를 위한 설정 조합뿐이다. 기본값은 하나도 바꾸지 않는다 — 프리셋은
새 조합일 뿐이고, `SimConfig()`의 동작 지문은 이 모듈이 있든 없든 동일하다
(shadowing·trace·lifetime·BA와 같은 opt-in 규칙, docs/GUIDE.md 5c절).

## IEEE 802.11-26/0932r2 — TGbn P-EDCA 평가

시나리오 A·B의 "95%ile 지연 감소율 곡선"이 재현 대상이다.

  시나리오 A : 1 BSS, non-AP STA 10대. STA 0–4가 P-EDCA 지원, 5–9는 미지원.
               baseline(EHT)은 **전원 미지원**.
  시나리오 B : 2 BSS × 10대. BSS1의 STA 10–14만 P-EDCA, 나머지(BSS1 15–19,
               BSS2 20–29)는 미지원. baseline은 마찬가지로 전원 미지원.

본 시뮬레이터의 노드 id는 BSS 블록 할당(`BSS_ID_STRIDE`)이므로 원문 번호와
직접 대응하지 않는다. 대응은 이렇다 — 원문의 "P-EDCA STA들"은 **BSS 0의
local 1..5**, 즉 **id 1..5**다 (`pedca_sta_ids`). baseline 실행에서도 같은 id를
본다. `simulator.py::_build_stations`가 `pedca_enabled = local <= num_pedca`로
멤버십을 정하므로 `num_pedca=5`가 곧 local 1..5다.

KPI는 **그 5대 중 최악 STA의 95%ile AC_VO 지연**이다 (`worst_sta_p95`).

## 원문에 기재된 설정

  BW 80 MHz / MCS 9 / NSS 2, 업링크, MSDU 1500 B,
  STA당 rate ∈ {1, 5, 10, 50, 100} Mbps (A) · {1, 5, 10, 15, 20} Mbps (B),
  A-MPDU 256, Max PPDU 5.46 ms,
  EDCA AC_VO: CWmin 7, CWmax 15, AIFS 34 us,
  P-EDCA: CWmin 7, CWmax 7, AIFSN 2, contention duration 97 us,
          CWds 0, PSRC threshold 1, QSRC threshold 2.

## 원문 미기재 항목 — 우리가 세운 가정

| 항목 | 우리 값 | 근거 / 비고 |
|---|---|---|
| 도착 과정 | CBR + STA별 위상 디더 | 주기 = 1500 B × 8 / rate. 디더가 없으면 BSS 전원이 같은 틱에 도착해 매 주기 충돌이 확정된다 (`CbrFlow.dither` 독스트링) |
| aSIFSTime | **16 us** (기본 = 표준) | AIFS[VO] 34 = 16 + 2 × 9 를 만족한다. 2026-11-23부터 시뮬레이터 기본이 표준 16 µs다(결정 126, 127) — 이 프리셋도 기본 `TimingConfig()`를 쓴다 |
| DS-CTS Duration | **81 us** (표준 고정) | bn D2.1 §37.2.2 ¶2 "shall set the Duration field to 81 µs". 원문의 "P-EDCA contention duration 97us"는 Duration 필드가 아니라 같은 조문 NOTE 1의 **최대 P-EDCA 백오프 카운트다운** aSIFSTime + aSignalExtension + (AIFSN + CWmax) × aSlotTime = 16 + 0 + (2 + 7) × 9 = 97 µs로 판정했다(원문이 P-EDCA 파라미터 표에 AIFSN 2·CWmax 7과 나란히 적은 '경쟁 길이'이고, 수치가 NOTE 1 식과 정확히 같다 — 2026-11-23 원문 재확인). 2026-11-23 전에는 97을 Duration으로 넣었다 |
| 데이터 PPDU 형식 | 기본(UHR MU, 결정 130) | **원문 미기재** — 원문은 BW·MCS·NSS만 적고 PPDU 형식을 적지 않는다(비교 기준은 "EHT"). 저자 확인 대기 |
| AC_VO TXOP limit | 6000 us | BA 하에서 TXOP limit이 곧 A-MPDU 예산이다. 256 × 1530 B A-MPDU가 약 3.3 ms이므로 이 값은 비구속이고, 원문의 5.46 ms Max PPDU cap도 함께 비구속이다 |
| TXOP당 교환 수 | 1개 (`multi_exchange=False`) | 원문에 다중 교환 언급이 없다. 업링크 · buffer 256이면 첫 A-MPDU가 큐를 비우므로 차이도 거의 없다 (GUIDE 5c절 실측) |
| 큐 lifetime | = 실행 길이 (사실상 무한) | BA가 lifetime을 강제하는데(§10.23.2.12.1 ¶1), 100 Mbps EHT의 P95가 1.23 s라는 원문 값 자체가 **무한 큐**를 함의한다. 유한 lifetime을 넣으면 그 꼬리가 폐기로 잘려 곡선이 재현될 수 없다 |
| RTS/CTS | 항상 | `SimConfig.rts_cts` 기본값. §37.2.2 ¶4가 P-EDCA TXOP에 RTS를 요구하므로 두 모드의 오버헤드를 맞추려면 baseline도 켜야 한다 |
| 배경 트래픽 | **없음** (`full_buffer_acs=()`) | 원문은 AC_VO 업링크만 규정한다. 본 시뮬레이터 기본값 `("BE",)`를 반드시 꺼야 한다 |
| PHY/토폴로지 | `PhyModel.IDEAL` | 원문에 배치·경로손실이 없다. B의 2 BSS도 전원 상호 가청으로 둔다 (히든 노드 없음) |
| 실행 | 10 s × seed {1, 2, 3} | P95는 **전 구간**에서 잡는다 (warm-up 제거 없음) |
| MAC 헤더 | 30 B | MSDU 1500 + 30 = MPDU 1530 B (`TrafficConfig.mac_header_bytes`) |

strict 표준 검사는 **켠 채로 둔다**. 위 P-EDCA 값은 전부 D2.0 §9.4.2.360.3의
인코딩 범위 안이고(AIFSN 2 ≤ 2, CWmin/CWmax 7 ∈ {0,1,3,7}, CWds 0, PSRC 1 ∈ 1..4,
QSRC 2 ∈ 1..3), `ds_duration`은 애초에 `PedcaConfig.validate`의 검사 대상이 아니다.

## IEEE 802.11-24/1144r1 — 본실험 세트 (Intel HiP-EDCA 후속)

`intel_1144_config`. 재현 대상이 아니라 **우리 실험의 기반 설정**이다 — 원문의
트래픽·EDCA 구성을 그대로 쓰되 PHY는 우리 기본(80 MHz)을 유지한다
(docs/DESIGN-traffic.md §10.2 결정 1). 원문과 **숫자를 맞춰 보는 교정**은
`bandwidth_mhz=20, qsrc_threshold=1`로 돌려 11-24/0467r1 슬라이드 7의 표
(`INTEL_0467_REFERENCE`)와 대조한다.

역할이 둘이라 한 BSS에 트래픽이 세 갈래다.

  ULL(VO) STA  : 업링크 주기 트래픽만 (U[10, 22] ms, MSDU `vo_msdu_bytes`).
                 배경 BE를 **얹지 않는다** (`full_buffer_on_vo_stas=False`).
  비-VO STA    : 업링크 AC_BE full buffer.
  AP           : 비-VO STA 각각에게 다운링크 AC_BE full buffer.

### 원문에 기재된 설정 (1144r1 슬라이드 8·9, 0467r1 슬라이드 5–7)

  80×80 m enterprise, 1/2/4 BSS, BSS당 STA 4/8/12/16 중 ULL 1/2/3/4 (약 25 %),
  2×2 **20 MHz** MCS7, RTS/CTS on, 전력 STA 17 / AP 23 dBm,
  ULL 트래픽: **업링크만**, 주기 U[10, 22] ms, MSDU 160 / 1,600 / 16,000 / 32,000 B,
  배경: VO가 아닌 STA 전원 **양방향** full-buffer BE,
  BE TXOP limit: **U[1.5, 5] ms를 TXOP 획득마다 재추첨** (STA·AP 모두),
  EDCA: STA CW 15/1023, **AP CW 15/63**,
  DS 정책: EDCA TXOP 획득 후 실패 **1회**면 DS 자격.

`(STA 수 → ULL 수)` 표는 0467r1 슬라이드 5에서 왔다 (`_INTEL_NUM_VO`) —
4 STA만 우리가 채운 값이다 (1 = 25 % 규칙의 연장. 원문 표에 4 STA 행이 없다).

### 원문 미기재 항목 — 우리가 세운 가정

| 항목 | 우리 값 | 근거 / 비고 |
|---|---|---|
| 대역폭 | **80 MHz** (`bandwidth_mhz=80`) | §10.2 결정 1. 원문 20 MHz는 같은 인자로 선택 — 20에서는 같은 MSDU가 4배 부하라 **교정 때만** 쓴다 |
| BSS 수 | **1** (`num_bss != 1`은 NotImplementedError) | §10.2 결정 2. 2/4 BSS는 simple/precise 결정이 선행이라 v2 (§10.4) |
| 배치 / 경로손실 | `PhyModel.IDEAL` | §10.2 결정 2. 전력 17/23 dBm은 ideal에서 읽히지 않는다 — 배치를 켜는 v2에서 들어온다 |
| MCS / NSS | 7 / 2 | 원문 기재값이자 본 시뮬레이터 기본 |
| aSIFSTime | **16 us** (본 시뮬레이터 기본 = 표준) | 원문 미기재. 2026-11-23 전에는 옛 기본 13 µs였다(결정 126, 127 — 표준으로 교체) |
| 데이터 PPDU 형식 | 기본(UHR MU, 결정 130) | **원문 미기재**(1144r1·0467r1은 2x2 20 MHz MCS7만 적는다). 저자 확인 대기 |
| VO STA 수 | 0467r1 슬라이드 5 표. `num_vo` 인자가 우선 | 표에 없는 STA 수는 `num_vo`를 명시하지 않으면 거부한다 |
| 도착 위상 | STA별 디더 **on** (`UniformPeriodFlow.dither` 기본) | 원문의 도착 과정은 STA마다 독립이다. 끄면 전원이 같은 틱에 도착해 매 주기 충돌이 확정된다 (`CbrFlow.dither` 독스트링) |
| 큰 MSDU 표현 | 1,500 B 단위 같은 틱 버스트 (`split_bytes=1500`) | §10.2 결정 4. A-MSDU 미모델 — 도착 관점에서 동치이고 A-MPDU가 다시 묶는다 |
| AC_VO 집성 | BA on, buffer 256, TXOP limit 6,000 us | 0932 프리셋과 같은 값·같은 이유 (BA 하에서 TXOP limit이 곧 A-MPDU 예산) |
| AC_VO lifetime | = 실행 길이 (사실상 무한 큐) | 0932 프리셋과 같은 이유. 꼬리를 폐기로 자르면 지연 분포가 잘린다 |
| TXOP당 교환 수 | 1 (`multi_exchange=False`) | 원문에 다중 교환 언급이 없다 |
| AP 다운링크 모델 | 목적지 STA마다 legacy 프레임 1개 (TXOP은 큐 head의 RA 하나에게) | §10.2 결정 5. 실제 AP 스케줄러가 아니라 라운드로빈 단순화 |
| P-EDCA 파라미터 | **D2.0 Table 37-1 그대로**. 인자로 연 것은 `qsrc_threshold`·`enforce_psrc_limit` 둘 | §10.2 결정 6 / §10.5. 원문의 "실패 1회"는 `qsrc_threshold=1`, HiP-EDCA 원안의 PSRC 무제한은 `enforce_psrc_limit=False` |
| P-EDCA 멤버십 | `pedca=True`면 **VO STA 전원** (`num_pedca=num_vo`) | 원문의 `DS` 곡선이 "ULL 전원이 DS"다 (§10.5) |
| STA 수 변화 (S2 전용) | `activity_windows` — 최대 STA 수로 만들고 구간 밖 STA를 **조용하게**(연결 해제가 아님) | 결정 2. 원문은 정적 STA 수뿐이다. 구간 매핑은 `harness.s2_intel`, 의미는 DESIGN-traffic §11 |

**기본은 `enforce_psrc_limit=True`** (PSRC 1 = Table 37-1). §10.2 결정 6이 정한
기본이 표준 준수이기 때문이다. 다만 §10.5의 "교정 시 주의"는 원문이 HiP-EDCA
원안이라 **PSRC 상한이 없다**고 적고, §9.6의 0932 귀속에서 PSRC 1이 재시도를 막는
병목으로 지목됐다 — 그래서 교정은 두 변형을 **나란히** 돌린다
(`experiments/main_1144.py --mode calibrate [--psrc-unlimited]`).

끈 실행은 `config_summary()["pedca_enforce_psrc_limit"]`에 남는다 — 형제 스위치
둘(`pedca_qsrc_gate`·`pedca_randomize_ds`)과 같은 BSS별 리스트 형태다. 표준 밖
구성을 돌린 사실은 결과만 보고도 알 수 있어야 한다.

### 교정 대조표 (`INTEL_0467_REFERENCE`)

11-24/0467r1 슬라이드 7의 1 BSS · LL 160 B 표를 그대로 옮긴 것이다. **분위수는
BSS의 ULL 플로우 전체를 합친 분포**이지 최악 STA가 아니다 — 대조할 때는
`aggregate_vo_latency_percentile`(합산)을 쓰고, `worst_sta_p95`(최악 STA)는
본실험 KPI(§10.2 결정 9)로 따로 둔다.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from .config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    SimConfig,
    TimingConfig,
    TrafficConfig,
)
from .metrics import RunResult, percentile
from .traffic import CbrFlow, UniformPeriodFlow

__all__ = [
    "INTEL_0467_REFERENCE",
    "INTEL_0467_STATS",
    "INTEL_0467_STA_COUNTS",
    "INTEL_1144_MSDU_BYTES",
    "TGBN_0932_REFERENCE",
    "TGBN_0932_RATES",
    "aggregate_vo_latency_percentile",
    "cbr_period_us",
    "intel_0467_reference_row",
    "intel_1144_config",
    "intel_num_vo",
    "pedca_sta_ids",
    "pooled_vo_latencies",
    "reduction_pct",
    "reference_row",
    "tgbn_0932_config",
    "worst_sta_p95",
]


#: 11-26/0932r2의 기준 곡선. `{시나리오: {STA당 rate (bps): (EHT P95 s, P-EDCA P95 s)}}`.
#:
#: 감소율은 (EHT − P-EDCA) / EHT 다. 원문이 함께 싣는 값은 아래와 같다 —
#:   A: 2.77 / 42.86 / 52.42 / 51.57 / 87.12 %
#:   B: 30.77 / 53.37 / 36.34 / 44.74 / 39.54 %
#: 여기에는 P95 두 개만 둔다. 감소율은 유도량이므로 두 번 적지 않는다
#: (`reduction_pct`로 계산할 것).
TGBN_0932_REFERENCE: dict[str, dict[float, tuple[float, float]]] = {
    "A": {
        1e6: (0.0036, 0.0035),
        5e6: (0.0084, 0.0048),
        1e7: (0.0124, 0.0059),
        5e7: (0.0318, 0.0154),
        1e8: (1.2317, 0.1587),
    },
    "B": {
        1e6: (0.0078, 0.0054),
        5e6: (0.0356, 0.0166),
        1e7: (0.0443, 0.0282),
        1.5e7: (0.0637, 0.0352),
        2e7: (0.1181, 0.0714),
    },
}

#: 시나리오별 rate 축 (bps). 기준 곡선의 키에서 유도한다 — 둘이 어긋날 수 없다.
TGBN_0932_RATES: dict[str, tuple[float, ...]] = {
    scenario: tuple(sorted(table)) for scenario, table in TGBN_0932_REFERENCE.items()
}

#: 시나리오별 BSS 구성. `(BSS 수, BSS당 STA 수, P-EDCA를 두는 BSS 인덱스)`.
_TOPOLOGY = {"A": (1, 10), "B": (2, 10)}

#: 원문의 "P-EDCA STA들" 수. BSS 0의 local 1..5 = id 1..5.
_PEDCA_STA_COUNT = 5

#: MSDU 크기 (B). 원문 기재값.
_MSDU_BYTES = 1500

#: MAC 헤더 (B). 아래 TrafficConfig와 같은 값이어야 한다 — 주기 산술에는 쓰이지
#: 않지만(주기는 MSDU 기준), MPDU 크기가 1530 B라는 것을 여기서 읽을 수 있게 둔다.
#: `_VO_TXOP_LIMIT_US`와 같이 **두 프리셋이 공유한다** (둘 다 우리 규약 30 B).
_MAC_HEADER_BYTES = 30

#: aSIFSTime (us). AIFS[VO] = 2 × 9 + 16 = 34 를 만족한다 (모듈 독스트링의 가정 표).
#: 2026-11-23부터 시뮬레이터 기본(표준)과 같다 — 프리셋은 기본 `TimingConfig()`를 쓰고, 이 상수는
#: 그 값이 원문 "AIFS 34"와 맞는지 시험이 확인하는 데 남긴다.
_SIFS_US = 16

#: DS-CTS Duration (us) — 표준 고정값 81 (bn D2.1 §37.2.2 ¶2). 원문의 "contention duration 97 us"는
#: NOTE 1의 최대 P-EDCA 백오프 카운트다운(16 + (2 + 7) × 9)이다(모듈 독스트링 가정 표).
_DS_DURATION_US = 81

#: AC_VO TXOP limit (us). BA 하에서는 A-MPDU 시간 예산 그 자체다.
#: **두 프리셋이 같이 읽는다** (0932·1144 모두 6,000). 한쪽만 바꾸려면 상수를
#: 나눌 것 — 여기를 고치면 본실험 세트의 A-MPDU 예산도 함께 움직인다.
_VO_TXOP_LIMIT_US = 6000


def _edca_config(sim_time_us: int) -> EdcaConfig:
    """0932r2의 EDCA 설정. **전 AC를 명시한다.**

    `EdcaConfig.__post_init__`의 CWmin/CWmax 유도는 **dict가 비어 있을 때만** 돈다
    (`if not self.cwmin:`). AC_VO만 넣으면 나머지 AC의 키가 통째로 사라져서
    EDCAF 생성 시점에 KeyError가 난다. 그래서 부분 dict를 쓰지 않는다.

    AC_VO의 7/15는 원문 기재값이다 (본 시뮬레이터 기본 유도값은 aCWmin=15에서
    3/7이므로 다르다). 나머지 세 AC는 802.11 표준 기본값을 그대로 적되, 이
    프리셋에는 AC_VO 트래픽밖에 없어서 관측에 영향을 주지 않는다.
    """
    return EdcaConfig(
        aifsn={"VO": 2, "VI": 2, "BE": 3, "BK": 7},
        cwmin={"VO": 7, "VI": 7, "BE": 15, "BK": 15},
        cwmax={"VO": 15, "VI": 15, "BE": 1023, "BK": 1023},
        txop_limit={"VO": _VO_TXOP_LIMIT_US, "VI": 4096, "BE": 2528, "BK": 2528},
        block_ack_acs=frozenset({"VO"}),
        ba_buffer_size=256,
        # BA는 lifetime을 강제한다 (§10.23.2.12.1 ¶1 — retry 폐기가 없으므로).
        # 실행 길이와 같게 두면 만료가 일어날 수 없어 사실상 무한 큐다
        # (모듈 독스트링의 가정 표 참조).
        msdu_lifetime_us={"VO": sim_time_us},
        multi_exchange=False,
    )


def _pedca_config(enabled: bool) -> PedcaConfig:
    """0932r2의 P-EDCA 설정. 값은 전부 D2.0 Table 37-1의 AC_VO 행과 같다.

    `ds_duration`도 표준 81 us(bn D2.1 §37.2.2 ¶2)다 — 원문의 "contention duration 97 us"는
    NOTE 1의 최대 카운트다운 길이다(모듈 독스트링의 가정 표; 2026-11-23 전에는 97을 넣었다). 연구용 스위치(`require_qsrc_gate` 등)는 **건드리지 않는다**: 0932r2는
    D2.x 기준 문서이므로 표준 동작 그대로가 맞다 (`paper_compat_pedca`는 D1.x
    이전 기고문 기반의 두 논문 재현용이라 여기 해당하지 않는다).
    """
    return PedcaConfig(
        enabled=enabled,
        aifsn=2,
        cwmin=7,
        cwmax=7,
        cwds=0,
        psrc_threshold=1,
        qsrc_threshold=2,
        ds_duration=_DS_DURATION_US,
    )


def _traffic_config() -> TrafficConfig:
    """배경 트래픽 없음. 기본값 `full_buffer_acs=("BE",)`를 반드시 꺼야 한다.

    플로우 경로(`BssConfig.flows`)에서는 `TrafficGenerator.step`이 legacy 분기에
    도달하지 않으므로 이 값이 읽히지 않지만, 설정을 읽는 사람에게 "배경 트래픽이
    없다"가 보여야 한다. 조합이 바뀌어 legacy 경로로 떨어져도 안전하다.
    """
    return TrafficConfig(full_buffer_acs=(), mac_header_bytes=_MAC_HEADER_BYTES)


def cbr_period_us(rate_bps: float, msdu_bytes: int = _MSDU_BYTES) -> int:
    """STA당 제공 부하 `rate_bps`를 만드는 CBR 주기 (us).

    주기 = MSDU 비트 수 / rate. 0932r2의 rate 축은 전부 정수 주기를 준다
    (1e8 -> 120 us, 1e6 -> 12000 us). 나누어떨어지지 않는 값이 들어오면 반올림이
    제공 부하를 조용히 바꾸므로 거부한다 — 프리셋은 재현용이고, 여기서 뭉개면
    "우리가 실제로 건 부하가 얼마인가"를 말할 수 없게 된다.
    """
    exact = msdu_bytes * 8 * 1e6 / rate_bps
    period = round(exact)
    if period <= 0 or abs(exact - period) > 1e-9:
        raise ValueError(
            f"rate={rate_bps:g} bps 는 정수 CBR 주기를 주지 않는다 "
            f"({msdu_bytes} B x 8 / rate = {exact} us). 0932r2의 rate 축은 전부 "
            "정수 주기를 주므로, 여기 걸렸다면 축을 벗어난 값이다."
        )
    return period


def tgbn_0932_config(
    scenario: str,
    rate_bps: float,
    pedca: bool,
    seed: int,
    sim_time_us: int = 10_000_000,
) -> SimConfig:
    """11-26/0932r2 시나리오 A/B의 실행 하나를 만든다.

    Args:
        scenario: "A" 또는 "B".
        rate_bps: **STA당** 제공 부하 (bps). CBR 주기로 환산된다.
        pedca: True면 BSS 0의 local 1..5가 P-EDCA STA (원문의 STA 0–4).
            False면 **전원 미지원** = 원문의 baseline(EHT).
        seed: master seed. 난수 스트림이 용도별로 분리되어 있어 같은 seed의
            두 모드는 동일한 도착 시각을 받는다 (CRN, rng.py).
        sim_time_us: 실행 길이. AC_VO lifetime도 같은 값이 된다 (사실상 무한 큐).

    Returns:
        `SimConfig`. 전체 가정은 모듈 독스트링의 표 참조.
    """
    if scenario not in _TOPOLOGY:
        raise ValueError(
            f"scenario={scenario!r} 는 0932r2의 시나리오가 아니다 "
            f"(있는 것: {sorted(_TOPOLOGY)})"
        )
    if sim_time_us <= 0:
        raise ValueError(f"sim_time_us={sim_time_us} 는 양수여야 한다")
    num_bss, num_sta = _TOPOLOGY[scenario]

    flow = CbrFlow(
        ac="VO",
        period_us=cbr_period_us(rate_bps),
        msdu_bytes=_MSDU_BYTES,
        # STA별 위상 디더를 **켠다**. 끄면 BSS 전원이 같은 틱에 도착을 받아 매 주기
        # 충돌이 확정되고, 그 충돌이 QSRC를 올려 P-EDCA 게이트를 주기마다 연다
        # (`CbrFlow.dither` 독스트링). 그러면 재려던 P-EDCA의 효과가 도착 동기화의
        # 산물과 뒤섞인다. 원문은 도착 과정을 적지 않았으므로 이건 우리 가정이다.
        dither=True,
    )

    bss_list = [
        BssConfig(
            num_sta=num_sta,
            # 전원이 AC_VO 업링크다. `num_pedca <= num_vo` 제약도 이것으로 성립한다.
            num_vo=num_sta,
            # 원문의 "P-EDCA STA들"은 BSS 0의 앞 5대뿐이다. BSS 1은 항상 0.
            num_pedca=(_PEDCA_STA_COUNT if (pedca and index == 0) else 0),
            edca=_edca_config(sim_time_us),
            # P-EDCA 자체는 BSS 1에서도 켜 둘 이유가 없다 — 멤버십이 0이라 동작은
            # 같지만, 설정을 읽는 사람에게 "이 BSS에는 P-EDCA가 없다"가 보여야 한다.
            pedca=_pedca_config(enabled=pedca and index == 0),
            traffic=_traffic_config(),
            flows=(flow,),
            # 두 BSS 모두 통계 대상이다. 원문이 BSS2의 STA도 미지원 집단으로
            # 세므로 가장자리 BSS를 빼는 규칙(설계안 1.0.1절)이 여기엔 없다.
            measured=True,
        )
        for index in range(num_bss)
    ]

    return SimConfig(
        sim_time=sim_time_us,
        seed=seed,
        bss=bss_list,
        # 표준 타이밍 = 기본(결정 126, 127). aSIFSTime 16 = `_SIFS_US`.
        timing=TimingConfig(),
        phy=PhyConfig(bandwidth_mhz=80, mcs=9, spatial_streams=2),
        # SimConfig 수준의 edca/pedca는 `bss`를 직접 준 이상 BSS에 쓰이지 않지만,
        # `__post_init__`이 **이 객체로** strict 표준 검사를 돈다. 같은 값을 넣어
        # 검사가 실제 설정을 보게 한다.
        edca=_edca_config(sim_time_us),
        pedca=_pedca_config(enabled=pedca),
        traffic=_traffic_config(),
        # 원문에 배치·경로손실이 없다. B의 2 BSS도 전원 상호 가청이다.
        phy_model=PhyModel.IDEAL,
        strict_standard=True,
        rts_cts=True,
    )


def pedca_sta_ids(cfg: SimConfig) -> list[int]:
    """0932r2의 "P-EDCA STA들"에 해당하는 노드 id.

    **baseline 실행에서도 같은 id를 돌려준다.** 감소율은 같은 STA 집합의 두 모드
    비교여야 하므로, `num_pedca`(baseline에서 0)에서 유도하면 안 된다. 원문의
    정의가 "BSS1의 앞 5대"이므로 BSS 0의 local 1..5를 그대로 집는다
    (`simulator.py::_build_stations`의 `pedca_enabled = local <= num_pedca`와
    같은 규칙을 baseline에도 적용한 것).
    """
    stations = list(cfg.resolve_bss()[0].station_ids())
    if len(stations) < _PEDCA_STA_COUNT:
        raise ValueError(
            f"BSS 0에 STA가 {len(stations)}대뿐이라 0932r2의 P-EDCA STA "
            f"{_PEDCA_STA_COUNT}대를 집을 수 없다"
        )
    return stations[:_PEDCA_STA_COUNT]


def worst_sta_p95(
    result: RunResult, sta_ids: Sequence[int], ac: str = "VO"
) -> dict:
    """주어진 STA들의 95%ile 지연 중 **최악**. 0932r2의 KPI다.

    지연은 `StaStats.latencies[ac]` = 성공 프레임의 `end_time − enqueue_time` (us)
    이고, 백분위는 `metrics.percentile`(선형 보간)을 그대로 쓴다.

    Args:
        result: 실행 결과.
        sta_ids: 집계 대상 노드 id (`pedca_sta_ids`).
        ac: 기본 "VO".

    Returns:
        `{"worst_p95_us", "worst_sta_id", "per_sta_p95_us", "per_sta_success"}`.

    성공 프레임이 하나도 없는 STA가 있으면 그 STA의 P95는 NaN이고, **최악값도
    NaN**이 된다. 0으로도 무한대로도 바꾸지 않는다 — 전자는 완벽한 STA로,
    후자는 측정된 값으로 보이지만 실제로는 '측정 자체가 없다'이고, 그 구분이
    과부하 구간(전송이 아예 못 나가는 상태)의 판정에 걸린다.
    """
    wanted = list(sta_ids)
    by_id = {s.sta_id: s for s in result.sta_stats}
    missing = [i for i in wanted if i not in by_id]
    if missing:
        raise ValueError(
            f"결과에 없는 STA id: {missing} (있는 것: {sorted(by_id)})"
        )

    per_sta = {i: percentile(by_id[i].latencies.get(ac, []), 95) for i in wanted}
    per_success = {i: len(by_id[i].latencies.get(ac, [])) for i in wanted}

    empty = [i for i in wanted if math.isnan(per_sta[i])]
    if empty:
        worst_id, worst = empty[0], float("nan")
    else:
        worst_id = max(wanted, key=lambda i: per_sta[i])
        worst = per_sta[worst_id]

    return {
        "worst_p95_us": worst,
        "worst_sta_id": worst_id,
        "per_sta_p95_us": per_sta,
        "per_sta_success": per_success,
    }


def reduction_pct(eht: float, pedca: float) -> float:
    """95%ile 지연 감소율 (%) = (EHT − P-EDCA) / EHT × 100."""
    if not eht or math.isnan(eht) or math.isnan(pedca):
        return float("nan")
    return (eht - pedca) / eht * 100.0


def reference_row(scenario: str, rate_bps: float) -> Mapping[str, float]:
    """기준 곡선 한 점을 us 단위로 돌려준다 (우리 관측과 단위를 맞춘다)."""
    eht_s, pedca_s = TGBN_0932_REFERENCE[scenario][rate_bps]
    return {
        "ref_eht_p95_us": eht_s * 1e6,
        "ref_pedca_p95_us": pedca_s * 1e6,
        "ref_reduction_pct": reduction_pct(eht_s, pedca_s),
    }


# ======================================================================
# 본실험 세트 — 11-24/1144r1 (Intel HiP-EDCA 후속). 모듈 독스트링의 두 번째 절.
# ======================================================================

#: 11-24/0467r1 슬라이드 7 — 1 BSS · LL(ULL) MSDU 160 B 의 AC_VO 지연 분위수 **(ms)**.
#:
#: 키는 `(STA 수, ULL 수)`, 값은 `{통계: (VO, DS)}`이고
#:   `VO` = ULL 전원이 legacy EDCA,
#:   `DS` = ULL 전원이 DS(HiP-EDCA)
#: 다. **분위수는 BSS의 ULL 플로우 전체를 합친 분포**이지 최악 STA가 아니다
#: (docs/DESIGN-traffic.md §10.5) — 대조에는 `aggregate_vo_latency_percentile`을 쓸 것.
#:
#: 원문 설정과 우리 기본의 차이(20 MHz vs 80 MHz, DS 자격 실패 1회 vs QSRC 2)는
#: `intel_1144_config(bandwidth_mhz=20, qsrc_threshold=1)`로 맞춘다.
#:
#: **전사 그대로다.** 16 STA 행의 p95/p99가 13 STA 행보다 **낮다**(11.15 < 11.89,
#: 16.74 < 18.73) — 단조가 아니지만 원문 표가 그렇다. 여기서 고치지 않는다.
INTEL_0467_REFERENCE: dict[tuple[int, int], dict[str, tuple[float, float]]] = {
    #                    mean (VO, DS)   p90 (VO, DS)    p95 (VO, DS)    p99 (VO, DS)
    (5, 2):  {"mean": (2.23, 1.97), "p90": (4.21, 3.58), "p95": (5.15, 4.16), "p99": (8.47, 4.67)},
    (8, 2):  {"mean": (2.41, 2.02), "p90": (4.44, 3.71), "p95": (5.86, 4.22), "p99": (12.17, 4.85)},
    (9, 3):  {"mean": (2.90, 2.07), "p90": (6.37, 3.86), "p95": (9.08, 4.30), "p99": (14.37, 4.95)},
    (12, 3): {"mean": (3.17, 2.08), "p90": (7.32, 3.79), "p95": (10.10, 4.31), "p99": (16.56, 5.13)},
    (13, 4): {"mean": (3.53, 2.06), "p90": (8.14, 3.90), "p95": (11.89, 4.44), "p99": (18.73, 5.32)},
    (16, 4): {"mean": (3.53, 2.06), "p90": (8.76, 3.91), "p95": (11.15, 4.45), "p99": (16.74, 5.49)},
}

#: 교정 스윕의 STA 수 축. 대조표의 키에서 유도한다 — 둘이 어긋날 수 없다.
INTEL_0467_STA_COUNTS: tuple[int, ...] = tuple(
    sorted(num_sta for num_sta, _ in INTEL_0467_REFERENCE)
)

#: 대조표가 싣는 통계 이름 (표 열 순서).
INTEL_0467_STATS: tuple[str, ...] = ("mean", "p90", "p95", "p99")

#: 본실험의 VO MSDU 크기 축 (B). 1144r1 슬라이드 9 기재값.
#: 원문이 함께 적는 제공 부하는 약 96 kbps / 768 kbps / 7.6 Mbps / 15.3 Mbps다
#: (DESIGN-traffic.md §10.1). **여기서 유도하지 않는다** — 주기 평균 16 ms로
#: 나누면 80 kbps / 800 kbps / 8 / 16 Mbps가 되어 원문 값과 어긋나므로, 원문이
#: 어떤 헤더·주기 평균을 썼는지 확인되기 전에는 크기만 정본으로 둔다.
INTEL_1144_MSDU_BYTES: tuple[int, ...] = (160, 1600, 16000, 32000)

#: STA 수 -> ULL(VO) STA 수. 0467r1 슬라이드 5의 표 (약 25 %).
#: 4는 원문 표에 없다 — 25 % 규칙의 연장으로 우리가 채운 값이다 (모듈 독스트링).
_INTEL_NUM_VO: dict[int, int] = {
    4: 1,
    5: 2, 6: 2, 7: 2, 8: 2,
    9: 3, 10: 3, 11: 3, 12: 3,
    13: 4, 14: 4, 15: 4, 16: 4,
}

#: VO 도착 주기 U[min, max] (us). 1144r1 슬라이드 9 / 0467r1 §7.2.
_VO_PERIOD_MIN_US = 10_000
_VO_PERIOD_MAX_US = 22_000

#: BE TXOP limit 추첨 범위 (us). "New TXOP limit is selected each time when
#: STA/AP won contention" — 1144r1 슬라이드 8. STA와 AP **양쪽**에 건다.
_BE_TXOP_SPAN_US = (1_500, 5_000)

#: AP의 AC_BE CWmax. 원문 "AP CW 15/63" (CWmin은 STA와 같은 15 = 우리 기본 유도값).
_AP_BE_CWMAX = 63


def intel_num_vo(num_sta: int) -> int:
    """STA 수에 대응하는 ULL(VO) STA 수. 0467r1 슬라이드 5의 표.

    표에 없는 STA 수는 **거부한다** — 25 % 반올림 규칙을 여기서 발명하면 원문에
    없는 조합이 원문 값인 것처럼 섞인다. 그런 조합을 돌리려면 호출자가
    `intel_1144_config(..., num_vo=N)`으로 명시할 것 (그 사실이 인자에 남는다).
    """
    try:
        return _INTEL_NUM_VO[num_sta]
    except KeyError:
        raise ValueError(
            f"num_sta={num_sta} 는 11-24/0467r1 슬라이드 5의 표에 없다 "
            f"(있는 것: {sorted(_INTEL_NUM_VO)}). ULL 수를 직접 정하려면 "
            "intel_1144_config(..., num_vo=...) 로 명시할 것."
        ) from None


def intel_0467_reference_row(num_sta: int) -> dict[str, tuple[float, float]]:
    """0467r1 대조표의 한 행. 반환 단위는 **ms**다 (표 그대로).

    우리 관측은 us이므로 대조 시점에 1e3을 곱해 맞출 것 — 여기서 환산하지 않는
    이유는 이 표가 "원문이 적은 그대로"여야 재검증이 가능하기 때문이다.
    """
    for (sta, _vo), row in INTEL_0467_REFERENCE.items():
        if sta == num_sta:
            return row
    raise ValueError(
        f"num_sta={num_sta} 는 0467r1 슬라이드 7의 대조표에 없다 "
        f"(있는 것: {list(INTEL_0467_STA_COUNTS)})"
    )


def _intel_edca(sim_time_us: int) -> EdcaConfig:
    """non-AP STA의 EDCA. **CW는 우리 기본 유도값이 곧 원문 값이다.**

    원문의 "STA CW 15/1023"은 AC_BE 행이고, `EdcaConfig`의 유도식
    (aCWmin 15 / aCWmax 1023)이 그대로 BE 15/1023을 준다 — 그래서 cwmin/cwmax를
    비워 둔다. 비워 두는 것이 중요하다: 부분 dict는 `__post_init__`이 거부하고,
    전체를 손으로 적으면 기본값이 바뀔 때 조용히 갈라진다.

    AC_VO만 0932 프리셋과 같은 집성 설정을 받는다 (BA 256 / TXOP limit 6,000 us /
    lifetime = 실행 길이). `txop_limit`은 기본 dict 위에 VO만 얹는다.
    """
    return EdcaConfig(
        txop_limit=dict(EdcaConfig().txop_limit, VO=_VO_TXOP_LIMIT_US),
        txop_limit_random={"BE": _BE_TXOP_SPAN_US},
        block_ack_acs=frozenset({"VO"}),
        ba_buffer_size=256,
        # 0932 프리셋과 같은 이유 — BA는 lifetime을 강제하고(§10.23.2.12.1 ¶1),
        # 실행 길이와 같게 두면 만료가 일어날 수 없어 사실상 무한 큐가 된다.
        msdu_lifetime_us={"VO": sim_time_us},
        multi_exchange=False,
    )


def _intel_ap_edca() -> EdcaConfig:
    """AP의 EDCA. 원문 "AP CW 15/63" (§10.2 결정 8).

    `ap_edca`는 **EdcaConfig 통째 교체**이므로 STA 쪽의 `txop_limit_random`이
    AP에 넘어오지 않는다 — 원문은 AP에도 U[1.5, 5] ms를 규정하므로 여기 다시 건다
    (GUIDE 5c절의 경고 그대로).

    BA/lifetime은 넣지 않는다. AP의 다운링크는 **크기 없는 full buffer
    자리표시자**라 A-MPDU에 담을 수 없고(§10.2 결정 5, `sta.py::_mpdu_bytes`),
    `BssConfig._check_placeholders_are_not_aggregated`가 그 조합을 거부한다.
    """
    return EdcaConfig(
        cwmax=dict(EdcaConfig().cwmax, BE=_AP_BE_CWMAX),
        txop_limit_random={"BE": _BE_TXOP_SPAN_US},
    )


def _intel_pedca(
    enabled: bool, qsrc_threshold: int, enforce_psrc_limit: bool = True
) -> PedcaConfig:
    """D2.0 Table 37-1 기본값. 인자로 연 것은 **둘**이다 (§10.2 결정 6, §10.5).

    `qsrc_threshold` 1 = 1144r1의 "EDCA TXOP 획득 후 실패 1회면 DS 자격",
    2 = Table 37-1. `enforce_psrc_limit=False` = HiP-EDCA 원안의 PSRC 무제한
    (§10.5 "교정 시 주의"). `ds_duration`은 표준 81 us다(0932 프리셋도 2026-11-23부터 81). 나머지 연구용 스위치(`require_qsrc_gate`/
    `randomize_ds_slot`)는 건드리지 않는다.
    """
    return PedcaConfig(
        enabled=enabled,
        qsrc_threshold=qsrc_threshold,
        enforce_psrc_limit=enforce_psrc_limit,
    )


def _intel_traffic() -> TrafficConfig:
    """역할별 트래픽 스위치 네 개. 한 줄이라도 빠지면 설정이 조용히 달라진다.

      full_buffer_acs=("BE",)        : 배경은 AC_BE (기본값과 같지만 명시한다)
      full_buffer_on_vo_stas=False   : ULL STA에는 배경을 얹지 않는다 (결정 3)
      full_buffer_with_flows=True    : 플로우 경로에서도 배경을 얹는다 —
                                       **이게 빠지면 비-VO STA가 통째로 침묵**한다
                                       (`vo_flows`만 있는 STA는 플로우 0개)
      downlink_full_buffer_acs=("BE",) : AP가 비-VO STA에게 다운링크 BE (결정 5)
    """
    return TrafficConfig(
        full_buffer_acs=("BE",),
        full_buffer_on_vo_stas=False,
        full_buffer_with_flows=True,
        downlink_full_buffer_acs=("BE",),
        mac_header_bytes=_MAC_HEADER_BYTES,
    )


def intel_1144_config(
    num_sta: int,
    vo_msdu_bytes: int,
    *,
    pedca: bool,
    seed: int,
    sim_time_us: int = 5_000_000,
    num_vo: int | None = None,
    bandwidth_mhz: int = 80,
    qsrc_threshold: int = 2,
    enforce_psrc_limit: bool = True,
    num_bss: int = 1,
    activity_windows: Mapping[int, Sequence[tuple[int, int]]] | None = None,
) -> SimConfig:
    """11-24/1144r1 본실험 세트의 실행 하나를 만든다.

    Args:
        num_sta: BSS의 non-AP STA 수. 원문 축은 4/8/12/16이고, `num_vo`를 주지
            않으면 0467r1 슬라이드 5의 표(`intel_num_vo`)에 있는 값이어야 한다.
        vo_msdu_bytes: ULL 트래픽의 MSDU 크기 (B). 원문 축은
            `INTEL_1144_MSDU_BYTES` = 160 / 1,600 / 16,000 / 32,000.
            1,500 B를 넘으면 같은 틱 버스트로 분할된다 (§10.2 결정 4).
        pedca: True면 **VO STA 전원**이 P-EDCA (원문의 `DS` 곡선).
            False면 전원 미지원 (원문의 `VO` 곡선).
        seed: master seed. 트래픽 스트림이 분리되어 있어 같은 seed의 두 모드는
            동일한 도착 시각을 받는다 (CRN, rng.py).
        sim_time_us: 실행 길이. AC_VO lifetime도 같은 값이 된다 (무한 큐).
        num_vo: ULL STA 수를 직접 지정한다. None이면 위 표에서 가져온다.
        bandwidth_mhz: 80 = 우리 기본(§10.2 결정 1), 20 = 원문(교정용).
        qsrc_threshold: 2 = D2.0 Table 37-1, 1 = 원문의 "실패 1회" 정책.
        enforce_psrc_limit: True = Table 37-1의 PSRC 1 상한(기본·표준 준수),
            False = HiP-EDCA 원안의 **PSRC 무제한** (§10.5 "교정 시 주의").
            교정 대조에서만 끌 것 — 표준에 없는 구성이고, 그 사실은
            `config_summary()["pedca_enforce_psrc_limit"]`에 남는다.
        num_bss: 1만 구현되어 있다. 2/4는 §10.4의 v2 항목이다.
        activity_windows: STA별 트래픽 활성 구간 `{local index: [(start_us, end_us), ...]}`
            (`BssConfig.activity_windows`, DESIGN-traffic §11). None(기본) = 전원 항상
            활성 — 설정이 기존과 같다. 비정상 시나리오 S2(`harness.s2_intel`)가 쓴다:
            16대 설정을 만들고 구간 밖 STA를 조용하게 해 STA 수 변화를 흉내 낸다.
            역할은 local index로 정해진다(VO = 앞 `num_vo`대) — 구간이 역할을 바꾸지는 않는다.

    Returns:
        `SimConfig`. 전체 가정은 모듈 독스트링의 표 참조.

    Raises:
        NotImplementedError: `num_bss != 1`.
        ValueError: 표에 없는 `num_sta`를 `num_vo` 없이 준 경우 등.
    """
    if num_bss != 1:
        raise NotImplementedError(
            f"num_bss={num_bss}: 본실험 세트 v1은 **1 BSS 전용**이다 "
            "(docs/DESIGN-traffic.md §10.2 결정 2). 2/4 BSS 격자는 simple/precise "
            "판정이 선행이라 §10.4의 v2 항목으로 미뤄 두었다 — ideal 다중 BSS는 "
            "전원 상호 가청이라 원문의 80x80 m 배치와 다른 실험이 된다."
        )
    if sim_time_us <= 0:
        raise ValueError(f"sim_time_us={sim_time_us} 는 양수여야 한다")
    if num_sta <= 0:
        raise ValueError(f"num_sta={num_sta} 는 양수여야 한다")
    if bandwidth_mhz <= 0:
        raise ValueError(f"bandwidth_mhz={bandwidth_mhz} 는 양수여야 한다")
    vo_count = intel_num_vo(num_sta) if num_vo is None else num_vo

    vo_flow = UniformPeriodFlow(
        ac="VO",
        period_min_us=_VO_PERIOD_MIN_US,
        period_max_us=_VO_PERIOD_MAX_US,
        msdu_bytes=vo_msdu_bytes,
        # split_bytes=1500 (기본), dither=True (기본) — 둘 다 모듈 독스트링의 가정 표.
    )

    bss = BssConfig(
        num_sta=num_sta,
        num_vo=vo_count,
        # 원문의 DS 곡선은 "ULL 전원이 DS"다. baseline은 전원 미지원.
        num_pedca=(vo_count if pedca else 0),
        edca=_intel_edca(sim_time_us),
        ap_edca=_intel_ap_edca(),
        pedca=_intel_pedca(pedca, qsrc_threshold, enforce_psrc_limit),
        traffic=_intel_traffic(),
        # 업링크 주기 트래픽은 **VO STA에만**. `flows`(전원 대상)는 비워 둔다.
        vo_flows=(vo_flow,),
        measured=True,
        # None(기본)이면 BssConfig 기본값 그대로다 — 기존 설정과 같은 객체 구성.
        activity_windows=activity_windows,
    )

    # QSRC threshold가 §9.4.2.360.3의 인코딩 범위(1..3) 안이면 strict를 켠다.
    # 밖이면 끈다 — 감도 실험으로 범위 밖을 일부러 넣는 경로를 막지 않되,
    # 그 사실이 `strict_standard=False`로 결과에 남는다 (config_summary에는
    # 싣지 않으므로 설정 객체를 보는 쪽에서 확인할 것).
    strict = 1 <= qsrc_threshold <= 3

    return SimConfig(
        sim_time=sim_time_us,
        seed=seed,
        bss=[bss],
        # 원문 기재: 2x2 MCS7. 대역폭만 우리 기본(80)과 원문(20) 중에서 고른다.
        phy=PhyConfig(bandwidth_mhz=bandwidth_mhz, mcs=7, spatial_streams=2),
        # 타이밍은 본 시뮬레이터 기본 = 표준(결정 126, 127; aSIFSTime 16 µs) — 원문이 적지 않았다.
        timing=TimingConfig(),
        # `bss`를 직접 준 이상 아래 셋은 BSS에 쓰이지 않지만, `__post_init__`이
        # **이 객체로** strict 표준 검사를 돈다 (0932 프리셋과 같은 이유).
        edca=_intel_edca(sim_time_us),
        pedca=_intel_pedca(pedca, qsrc_threshold, enforce_psrc_limit),
        traffic=_intel_traffic(),
        # 원문의 80x80 m 배치는 v2 항목이다 (§10.4). v1은 전원 상호 가청.
        phy_model=PhyModel.IDEAL,
        strict_standard=strict,
        rts_cts=True,
    )


def pooled_vo_latencies(
    result: RunResult, *, pedca_only: bool = False
) -> list[int]:
    """**AP를 뺀** VO STA 전원의 AC_VO 지연을 한 리스트로 합친다 (us).

    0467r1의 분위수가 "BSS의 ULL 플로우 전체를 합친 분포"이므로 STA별 분위수의
    평균이 아니라 **지연값 자체를 모은 뒤** 한 번 자른다 (§10.5).

    `RunResult.latencies`를 쓰지 않는 이유는 두 가지다.
      - 그쪽은 `measured` 필터를 먼저 걸고(다중 BSS용), 여기서는 BSS 하나가
        전부라 필터가 의미를 더하지 않는다.
      - **AP 제외를 명시적으로** 하고 싶다. `vo_enabled`가 AP에서 False라 결과는
        같지만, 다운링크를 켠 실행에서 "AP 지연이 안 섞였다"가 코드에 보여야 한다
        (GUIDE 5c절의 경고).

    Args:
        pedca_only: True면 P-EDCA 멤버십이 있는 STA만. baseline 실행에서는
            아무도 해당하지 않아 빈 리스트가 된다 — 두 모드 비교에는 기본 False를
            쓸 것 (`pedca_sta_ids`처럼 '같은 집합'을 보장하지 않는다).
    """
    vals: list[int] = []
    for s in result.sta_stats:
        if s.is_ap or not s.vo_enabled:
            continue
        if pedca_only and not s.pedca_enabled:
            continue
        vals.extend(s.latencies.get("VO", []))
    return vals


def aggregate_vo_latency_percentile(
    result: RunResult, q: float, *, pedca_only: bool = False
) -> float:
    """합산 VO 지연의 `q` 분위수 (us). 0467r1 대조용 KPI (§10.5).

    분위수 방식은 `metrics.percentile` = **선형 보간**이다 (nearest-rank가 아니다).
    `worst_sta_p95`와 같은 함수를 쓰므로 두 KPI의 방식이 갈라지지 않는다.
    실험 스크립트(`experiments/main_1144.py`)도 이 함수를 그대로 쓴다.

    성공 프레임이 하나도 없으면 NaN이다 (0도 무한대도 아니다 — `worst_sta_p95`의
    독스트링에 적은 것과 같은 이유).
    """
    return percentile(pooled_vo_latencies(result, pedca_only=pedca_only), q)
