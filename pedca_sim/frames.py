"""프레임 표현.

legacy 버전은 dict 템플릿을 .copy() 로 복사해서 썼는데,
PEDCA_sim.py 의 `rtsframe = Template_RTS` 처럼 copy를 빠뜨린 곳이 있어
전역 템플릿이 통째로 오염되는 버그가 있었다. dataclass로 바꿔 원천 차단한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# DS-CTS의 RA 필드 값 (P802.11bn/D2.0 §37.2.2 ¶2). 어떤 STA의 주소도 아니다.
DS_CTS_RA = "00:0F:AC:47:43:00"

BROADCAST = -1


class PpduFormat(str, Enum):
    """PPDU 포맷. EIFS 면제 판정에 필요하다."""

    NON_HT = "non_ht"
    HT = "ht"
    VHT = "vht"
    HE = "he"
    EHT = "eht"
    UHR = "uhr"


# 프리앰블에 TXOP_DURATION을 실어 나르는 포맷들.
#   HE  : HE-SIG-A (802.11-2020 §26.11.5)
#   EHT : U-SIG TXOP 서브필드 (§35.11.1.5, §36.2.2)
#   UHR : 동일 (P802.11bn/D2.0 §10.3.2.3.7 NOTE가 UHR ELR PPDU를 언급)
TXOP_DURATION_FORMATS = frozenset({PpduFormat.HE, PpduFormat.EHT, PpduFormat.UHR})


class FrameKind(str, Enum):
    RTS = "rts"
    CTS = "cts"
    DS_CTS = "ds_cts"  # Defer Signal CTS
    DATA = "data"
    ACK = "ack"
    BLOCK_ACK = "blockack"


@dataclass
class Frame:
    kind: FrameKind
    tx: int  # 실제 물리적 송신 STA id (hidden node 판정 및 self 필터링에 필수)
    rx: int  # 수신 대상 STA id. DS-CTS는 BROADCAST.
    start_time: int
    end_time: int
    duration: int = 0  # Duration/ID 필드 -> 수신 STA의 NAV 설정에 사용
    ac: str | None = None
    solicits: FrameKind | None = None  # 이 프레임이 요구하는 즉시 응답 프레임
    enqueue_time: int = 0  # 지연 측정 기준 시각 (DATA 프레임만 의미 있음)
    #: 이 MSDU의 실제 페이로드 바이트 수 (**MAC 헤더 제외**).
    #: None이면 legacy 경로 — 큐 엔트리는 크기 없는 자리표시자이고, 크기는 전송
    #: 시점에 `sta.py::_build_data_frame`이 발명한다 (VO는 190B 고정, full-buffer AC는
    #: TXOP limit을 채우는 크기). 트래픽 플로우(traffic.py)가 만든 프레임만 값을
    #: 갖는다. docs/DESIGN-traffic.md §4c 참조.
    payload_bytes: int | None = None
    #: 이 PPDU가 실어 나르는 MPDU 수. **DATA 프레임만 의미 있다.**
    #: 1이면 단일 MPDU, 2 이상이면 A-MPDU다 (§9.7.3). BA agreement가 있는 AC에서만
    #: 1보다 커진다 (`EdcaConfig.block_ack_acs`). 성공 시 큐에서 몇 개를 pop할지가
    #: 이 값으로 정해진다 (`sta.py::_complete_txop` -> `Edcaf.on_success(count=...)`).
    mpdu_count: int = 1
    retry_count: int = 0
    frame_id: int = -1
    # DS-CTS는 MAC 주소상 TA 필드가 없지만, 시뮬레이터는 물리 송신자를 알아야 하므로
    # tx는 항상 채워두고 이 플래그로 MAC 수준의 TA 유무를 구분한다.
    ta_present: bool = True
    # PPDU 포맷과 TXOP_DURATION 존재 여부. 기본값은 보수적으로 non-HT/없음.
    # (DS-CTS와 RTS/CTS/ACK는 non-HT, 데이터 프레임은 HE SU PPDU)
    ppdu_format: PpduFormat = PpduFormat.NON_HT
    txop_duration_present: bool = False
    # 전송이 P-EDCA contention 중에 획득한 TXOP인지 표시 (통계용)
    via_pedca: bool = False
    # signal_identity()의 캐시. Channel.transmit()이 채운다 — 그 시점에
    # start_time/end_time이 확정되기 때문이다. 매 틱 STA마다 튜플을 새로
    # 만들면 수백만 번 할당이 생겨서 캐시한다.
    identity: tuple | None = None

    @property
    def length(self) -> int:
        return self.end_time - self.start_time

    def overlaps(self, other: "Frame") -> bool:
        return self.start_time < other.end_time and other.start_time < self.end_time

    def eifs_exempt(self) -> bool:
        """복조에 실패해도 EIFS를 적용하지 않는 프레임인가.

        802.11-2020 §10.3.2.3.7 (P802.11bn/D2.0에서 문구 보강):

            EIFS shall not be invoked if the RXVECTOR parameter TXOP_DURATION of a
            received HE PPDU is present in the RXVECTOR and is not set to UNSPECIFIED.

        HE/EHT/UHR PPDU는 프리앰블(HE-SIG-A 또는 U-SIG)에 TXOP_DURATION을 실어
        나르므로, MAC 복조가 깨져도 수신기가 언제까지 매체가 점유되는지 알 수 있다.
        따라서 "혹시 모르니 ACK 시간만큼 더 기다린다"는 EIFS가 필요 없다.
        같은 조문이 이 경우를 EIFS **종료**(재동기화) 사유로도 규정한다.

        non-HT는 L-SIG의 LENGTH로 PPDU 길이만 알 뿐 TXOP 정보가 없으므로 면제 대상이
        아니다. **DS-CTS가 여기 해당한다** (D2.0 §37.2.2 ¶2: 6 Mb/s non-HT 고정).

        NOTE: A-MPDU 부분 수신 면제("one or more of its frames are received
        correctly")는 미구현이다. A-MPDU 자체는 모델링하지만(§9.7.3), 수신 판정이
        **PPDU 단위 corrupted 플래그 하나**라 "일부만 정상 수신"이라는 상태가
        존재하지 않는다 (`sta.py::_ampdu_mpdu_sizes`의 전체 성공/전체 실패 근사).
        어차피 데이터는 HE PPDU라 위의 TXOP_DURATION 면제로 먼저 걸린다.
        """
        return self.ppdu_format in TXOP_DURATION_FORMATS and self.txop_duration_present

    def signal_identity(self) -> tuple:
        """수신기 입장에서 '같은 파형'인지 판별하는 키.

        D2.0 §37.2.2 ¶2는 DS-CTS의 RA(00:0F:AC:47:43:00), 데이터율(6 Mb/s non-HT),
        스크램블러 시드(32)를 모두 고정한다. 세 가지가 고정이면 같은 슬롯 경계에서
        전송된 DS-CTS들은 **bit-identical PPDU**다. 여러 STA가 동시에 보내도
        수신기에는 다중경로처럼 합쳐져 들어오지, 충돌이 아니다.

        두 논문 모두 "DS can be transmitted concurrently by multiple STAs without
        causing collisions"로 모델링하며, 스크램블러 시드 고정이 그 메커니즘이다.

        그 외 프레임은 각각 고유한 파형이므로 frame_id로 구분한다.
        """
        if self.kind is FrameKind.DS_CTS:
            return (FrameKind.DS_CTS, self.start_time, self.end_time)
        return (self.kind, self.frame_id)


@dataclass
class RxEvent:
    """프레임 수신 완료 이벤트."""

    frame: Frame
    success: bool  # False면 충돌/오류 수신


@dataclass
class PendingRx:
    """수신 진행 중인 프레임의 상태."""

    frame: Frame
    corrupted: bool = False
    #: 이 STA의 수신기가 이 프레임이 공중에 있는 동안 한 틱이라도 열려 있었는가
    #: (= 자기 송신 중이 아니었는가). False면 PHY-RXSTART 자체가 없었던
    #: 프레임이다 — 종료 시 EIFS/rx_corrupted/trace 대상이 아니다 (BUG-14).
    heard: bool = False
    #: **호환 플래그 전용 필드다 — 기본 설정에서는 언제나 False다** (BUG-16).
    #: 현재 규칙은 "프리앰블 구간이 자기 송신과 겹친 프레임(블라인드)에는 `PendingRx`를
    #: **아예 만들지 않는다**"이므로(세 모델 공통, `_preamble_overlaps_own_tx`),
    #: 블라인드를 표시할 pending 자체가 없다 — 복조·rx_corrupted·ReceptionRecord·
    #: EIFS·NAV 어디에도 들어가지 않는다.
    #:
    #: `PhyConfig.legacy_blind_tail_eifs=True`를 켜면 BUG-15의 동작이 되살아나 이
    #: 필드가 쓰인다: 블라인드 프레임이 `corrupted=True`인 pending으로 **등록**되고,
    #: 잠금(`_track_sinr`의 no-restart lock) 자리를 차지하지 않으며, heard/EIFS/집계
    #: 판정은 `_receive`의 공통 경로가 일반 pending과 똑같이 한다 — 꼬리를 들었으면
    #: EIFS, 한 번도 못 들었으면 폐기(BUG-14). `_receive`가 이 필드를 보는 곳은
    #: 하나뿐이다: SINR을 측정한 적이 없으므로 기록의 `sinr_db`를 None으로 둔다.
    blind: bool = False
    #: precise 전용 — 프레임 구간 전체에서 관측된 **최저 SINR**(선형비).
    #: worst-segment 합성이다. 신호도 간섭도 구간별 상수이므로, 매 틱 비를 갱신하며
    #: 최솟값만 남기면 세그먼트 목록 없이 정확히 같은 값이 나온다.
    min_sinr_ratio: float = float("inf")
    #: precise 전용 — 이 프레임의 복조에 필요한 SNR (dB). 프레임 종류로 정해진다.
    required_snr_db: float = 0.0
