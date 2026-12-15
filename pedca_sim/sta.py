"""STA 모델: EDCAF들 + P-EDCAF + TXOP 시퀀서 + 수신기.

legacy 대비 구조 변경:
  - txindex/response_received/txqueue 로 흩어져 있던 TXOP 상태를 TxopState 하나로 통합.
    (legacy는 실패 경로에서 txac/txframe/txindex 중 일부만 초기화해서
     상태가 어긋난 채 남는 경로가 있었다.)
  - NAV를 '남은 시간 카운트다운'에서 '절대 만료 시각'으로 변경.
    legacy의 `self.nav = max(frame_duration, self.nav)` 는 duration(길이)과
    nav(잔여시간)를 직접 비교해서, 짧은 프레임이 긴 NAV를 덮어쓰지 못하는 대신
    이미 줄어든 잔여시간과 새 duration을 잘못 비교하는 문제가 있었다.
  - P-EDCA를 IEEE P802.11bn/D2.0 §37.2.2 에 맞게 재작성.

## A-MPDU 집성 — 전체 성공/전체 실패 근사 (opt-in, `EdcaConfig.block_ack_acs`)

BA agreement가 있는 AC는 큐 head부터 k개 MSDU를 한 A-MPDU에 담아 보내고
(IEEE P802.11REVmf D2.1 §9.7.3), BlockAck 하나로 **k개 전부 성공 / k개 전부 실패**로
처리한다. per-MPDU selective retry(BA 스코어보드, BAR)는 구현하지 않는다.

**왜 근사인가 — 시뮬레이터의 수신 모델이 그 이상의 정보를 갖고 있지 않다.** 본
시뮬레이터의 수신 판정은 PPDU 하나당 `PendingRx.corrupted` 플래그 **하나**다
(겹침 판정이든 SINR 판정이든 결과는 PPDU 단위 불리언이다). per-MPDU BA bitmap을
만들려면 A-MPDU 안의 MPDU마다 독립적인 오류 사건이 있어야 하는데, 그런 모델이
없으므로 bitmap이 실어 나를 정보가 없다 — 전부 성공이거나 전부 실패다.
즉 이 근사는 기존 추상화 수준과 **정확히 일치**하는 선택이지, 그보다 거친 선택이
아니다. per-MPDU를 원하면 먼저 수신 모델에 MPDU 단위 오류를 넣어야 한다.

docs/DESIGN-traffic.md §4c의 권고와 같은 형태다. **기본은 꺼져 있다** —
`block_ack_acs`가 빈 집합이면 이 경로는 `_start_txop`의 조건 하나로 끝난다.

## TXOP 내 다중 frame exchange (opt-in, `EdcaConfig.multi_exchange`)

§10.23.2.8 ¶0: TXOP holder는 같은 primary AC의 추가 frame exchange sequence를,
그 길이가 남은 TXNAV 안에 들어오면 직전 교환 완료 **SIFS 후**에 개시할 수 있다.
켜면 TXOP 하나가 `RTS-CTS-A-MPDU-BA-(SIFS-A-MPDU-BA)*` 가 된다. RTS/CTS는 첫
교환에만 붙고, 교환마다 **그 시점 head의 RA**로 새 A-MPDU를 묶으므로(§9.7.3)
목적지가 섞인 큐(AP 다운링크)가 RA별로 하나씩 서비스된다.

카운터가 여기서 갈라진다. `Edcaf.on_success`는 pop과 CW 초기화·post-backoff를
한 번에 하는데, 다중 교환에서는 전자가 **교환마다**, 후자가 **TXOP 종료 시 한 번**
일어나야 한다 (§10.23.2.2 ¶3 reason b는 "성공적인 TXOP의 종료"다). 그래서 pop만
하는 `Edcaf.pop_success`를 두고 다중 교환 경로가 둘을 따로 부른다.

비초기 PPDU가 응답을 못 받으면 §10.23.2.2 NOTE 1이 처리를 구현 재량으로 남긴다.
본 구현은 **TXOP 종료 + reason j** (QSRC++/CW 배증, TXNAV 연장 없음)를 택했다.
PIFS recovery는 미구현이다.

## 제한적 TXOP sharing (opt-in, `EdcaConfig.txop_sharing`)

§10.23.2.7 ¶1의 SU 예외: primary AC 프레임이 하나 이상 전송되었고 primary AC
프레임이 **전부** 전송된 뒤에는, 더 높은 우선순위 AC의 프레임을 그 TXOP에 실을 수
있다. TXOP limit은 primary AC 기준을 유지하고, 실려 나간 프레임도 카운터상으로는
primary AC의 것으로 취급한다 (`_next_exchange_ac`, `_complete_txop` 참조).

셋 다 **기본 off**이고, 켜지 않으면 `_start_txop`/`_on_response_received`의
플래그 검사 하나씩으로 끝난다.

## STA별 파라미터 뷰 (행동 공간 확장 AS-2)

EDCA/P-EDCA 설정을 읽는 지점은 전부 `self.edca_params` / `self.pedca_params`를
거친다. 이 둘의 **기본값은 `bss.edca` / `bss.pedca` 객체 그 자체**이므로
(사본이 아니다) 기본 경로에서는 `self.bss.edca`를 직접 읽던 것과 완전히 같다.

`Simulator.apply_params(..., sta_id=...)`가 이 뷰를 사본으로 갈아끼우는 순간
그 STA만 다른 파라미터로 동작한다. 후속 연구의 비교 축이 (a) AP가 BSS 전체에
고지, (b) STA 개별 지정, (c) AP가 범위를 고지하고 STA가 그 안에서 자율 —
셋 중 무엇으로 파라미터를 적용하는가이고, 이 뷰가 (b)(c)의 배선이다.
(b)는 표준에 배포 수단이 없는 what-if임을 유의할 것.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .channel import Channel
from .config import (
    AC_LIST,
    AC_PRIORITY,
    PEDCA_DS_SLOT_AIFSN,
    BssConfig,
    EdcaConfig,
    IcrMode,
    PedcaConfig,
    PhyModel,
    SimConfig,
)
from .edcaf import Edcaf, MediumView
from .frames import BROADCAST, Frame, FrameKind, PendingRx, PpduFormat
from .phy import (
    AMPDU_DELIMITER_BYTES,
    AMPDU_SUBFRAME_ALIGNMENT,
    ampdu_duration,
    bytes_for_duration,
    data_ppdu_model,
    ppdu_duration,
    single_frame_txop_duration,
    vo_txop_duration,
)
from .rng import RngStreams
from .trace import ReceptionRecord, Trace
from .sinr import (
    CONTROL_FRAME_MODULATION,
    required_snr_db,
    required_snr_for_mcs,
)

#: '전혀 들리지 않음'을 나타내는 수신 전력. 에너지 합산에서도 제외된다.
_UNHEARD_DBM = float("-inf")

#: 응답(CTS·Ack·BlockAck)의 PPDU 형식 — 전부 non-HT(감사 §2.1, 6/12 Mb/s). 응답 타임아웃의
#: aRxPHYStartDelay를 이 형식으로 고른다(`TimingConfig.rx_phy_start_delay_for`). 형식이 바뀌면
#: 여기와 `_schedule_response`의 응답 프레임을 함께 고칠 것.
_RESPONSE_PPDU_FORMAT = PpduFormat.NON_HT
_UHR = PpduFormat.UHR
_NON_HT = PpduFormat.NON_HT


@dataclass
class TxopState:
    """진행 중인 TXOP 하나의 상태."""

    #: 이 TXOP을 **획득한** AC = primary AC (§10.23.2.7 ¶1). TXOP sharing으로 다른
    #: AC의 프레임이 실려 나가도 이 값은 바뀌지 않는다 — TXOP limit도, 실패 시
    #: 카운터를 청구할 EDCAF도 전부 primary 기준이다.
    ac: str
    data_frame: Frame
    via_pedca: bool
    stage: str = "rts"  # rts -> data -> done
    awaiting: FrameKind | None = None
    timeout_at: int = 0
    #: 표준 응답 타임아웃에서, 타임아웃 구간 안에 PHY-RXSTART가 있었던 수신의 PHY-RXEND 시각.
    #: None이면 아직 그런 수신을 기다리고 있지 않다 (`STA._check_response_timeout`).
    rx_wait_until: int | None = None
    next_tx_at: int | None = None
    next_frame: Frame | None = None
    #: 지금 진행 중인 **교환**의 AC. 기본은 primary와 같고, TXOP sharing이 켜졌을
    #: 때만 더 높은 우선순위 AC로 갈린다 (`_next_exchange_ac`).
    current_ac: str = ""
    #: 이 TXOP에서 나갈 DATA PPDU의 길이 (us). **각 교환 개시 시점에 확정한다.**
    #: CTS를 받은 뒤 다시 계산하면 안 된다 — 그 사이 큐가 바뀌면(도착·lifetime 만료)
    #: A-MPDU에 담을 MPDU 수 k가 달라져서, RTS의 Duration이 보호한 구간과
    #: 실제 전송 길이가 어긋난다.
    data_length: int = 0
    #: 지금 나가는 A-MPDU에 담긴 MPDU 수 (§9.7.3). BA 미사용이면 1.
    #: 성공 시 큐에서 pop할 개수다 (`Edcaf.pop_success(count=...)`).
    mpdu_count: int = 1
    #: 이 TXOP 안에서 다중 교환(§10.23.2.8)을 수행하는가.
    #: `EdcaConfig.multi_exchange` 이고 primary AC에 BA agreement가 있을 때만 True다.
    #: False면 카운터 처리·종료 판정이 전부 기존 단일 교환 경로 그대로다.
    multi: bool = False
    #: TXOP이 매체를 놓아야 하는 **절대 시각** = TXOP 개시 시각 + TXOP limit[primary AC].
    #: 후속 교환은 자기 A-MPDU와 예상 BlockAck이 이 시각 안에 끝날 때만 개시된다
    #: (§10.23.2.8 ¶0의 "within the remaining TXNAV"). multi=False면 쓰이지 않는다.
    txop_end: int = 0
    #: 이 TXOP에서 **BlockAck으로 확인된** 교환 수. 0이면 아직 하나도 성공하지 않았다
    #: (= 실패가 나면 초기 PPDU 실패다). TXOP sharing의 개시 조건이기도 하다.
    exchanges: int = 0

    def __post_init__(self) -> None:
        if not self.current_ac:
            self.current_ac = self.ac


@dataclass
class PedcaState:
    """P-EDCA Function 상태 (D2.0 §37.2.2)."""

    psrc: int = 0  # P-EDCA STA retry counter
    ds_slot: int | None = None  # 이번 시도의 DSr
    contending: bool = False  # DS-CTS 이후 short contention 진행 중
    contention_active_since: int = 0
    saved_edca: tuple[int, int, int] | None = None  # (aifsn, cwmin, cwmax) 백업
    suppressed_until: int = 0  # ICR timer 모드용 DS 억제 만료 시각
    ds_transmitted: int = 0  # 통계


class STA:
    def __init__(
        self,
        sta_id: int,
        config: SimConfig,
        streams: RngStreams,
        bss: BssConfig,
        is_ap: bool = False,
        pedca_enabled: bool = False,
        vo_enabled: bool = False,
        edca_view: "EdcaConfig | None" = None,
    ) -> None:
        self.id = sta_id
        self.cfg = config
        # EDCA/P-EDCA/트래픽 파라미터는 **BSS별**이다. timing/phy만 전역이다.
        self.bss = bss
        self.bss_id = bss.bss_id
        self.ap_id = bss.ap_id
        # ---- STA별 파라미터 뷰 (행동 공간 확장 AS-2) ----
        # 기본값은 BSS 설정 객체 **그 자체**다 (사본이 아니다). 이 identity가
        # 기본 경로 불변의 조건이다 — 뷰를 거친 읽기가 `self.bss.pedca`를 직접
        # 읽던 것과 완전히 같은 객체를 보므로, STA별 액션을 쓰지 않는 한
        # 동작도 지문도 바뀔 수 없다.
        #
        # `Simulator.apply_params(..., sta_id=...)`가 이 뷰를 사본으로 갈아끼우면
        # 그 STA만 다른 파라미터로 동작한다. 표준에는 AP가 STA별로 P-EDCA
        # 파라미터를 배포하는 수단이 없으므로(§9.4.2.360.3의 P-EDCA Operation
        # Parameters element는 BSS 단위 고지다) 이것은 **what-if 실험용 배선**이다.
        # 표준 안에서 개별화가 가능한 형태는 'AP가 범위를 고지하고 STA가 그 안에서
        # 고른다'는 하이브리드이며(MU-EDCA·OBSS PD 전례), 그쪽 경계는
        # `agent.types.ActionBounds`가 맡는다.
        #
        # `edca_view`를 주면 이 STA의 EDCA 뷰가 **그 객체**로 시작한다
        # (`BssConfig.ap_edca` → AP 전용 파라미터, §10.2 결정 8). 생성 시점에
        # 갈아끼우는 것이 요점이다 — 나중에 뷰만 바꾸면 Edcaf가 이미 옛 cwmin으로
        # `cw`를 초기화한 상태가 되고(`Edcaf.__post_init__`), `reload_edca_params`는
        # 진행 중인 경쟁 상태를 일부러 건드리지 않으므로 그 값이 남는다.
        # 공유 여부의 판정(스코프 우선순위)은 `Simulator._detach_sta_view`가 한다.
        self.pedca_params: PedcaConfig = bss.pedca
        self.edca_params: EdcaConfig = bss.edca if edca_view is None else edca_view
        self.streams = streams
        # STA 단위 난수(현재는 P-EDCA DSr 슬롯 랜덤화 전용).
        # AC별 백오프는 각 Edcaf가 자기 스트림을 들고 있다.
        self.rng = streams.pedca(sta_id)
        self.is_ap = is_ap
        self.pedca_enabled = pedca_enabled and self.pedca_params.enabled
        self.vo_enabled = vo_enabled
        # 데이터 PPDU 형식과, 그 형식을 받을 때의 aRxPHYStartDelay (phy.py `DataPpduModel`).
        # UHR MU면 32 + 4 × N_UHR-SIG(P802.11bn D2.1 Table 38-61), 아니면 `rx_phy_start_delay`.
        ppdu_model = data_ppdu_model(config.phy)
        self._data_ppdu_format = PpduFormat(ppdu_model.ppdu_format)
        self._uhr_rx_delay = ppdu_model.rx_phy_start_delay_us(config.phy, config.timing)
        # 수신 시작(PHY-RXSTART) 지연은 **받는 PPDU 형식의 값**이다(결정 127 D1, 132 — REVmf §6.7.4.4):
        # non-HT(RTS·CTS·DS-CTS·Ack·BA) = `non_ht_rx_phy_start_delay`(Table 17-25, 20 µs), UHR = 위 값,
        # 그 밖(HE) = `rx_phy_start_delay`(Table 27-61, 24 µs). 수신 경로(`_open_rx`·`_track_sinr`·
        # `_check_response_timeout`)가 프레임마다 고른다(`_rx_start_delay`).
        self._non_ht_rx_delay = config.timing.non_ht_rx_phy_start_delay
        #: 형식별 지연의 최댓값 — 호환 플래그 경로의 blind 등록 창 상한(`_track_sinr`).
        self._max_rx_delay = max(
            self._non_ht_rx_delay, self._uhr_rx_delay, config.timing.rx_phy_start_delay
        )

        t, e = config.timing, self.edca_params
        self.edcafs: dict[str, Edcaf] = {
            ac: Edcaf(
                ac=ac,
                aifsn=e.aifsn[ac],
                cwmin=e.cwmin[ac],
                cwmax=e.cwmax[ac],
                short_retry_limit=e.short_retry_limit,
                rng=streams.mac(sta_id, ac),
                # dot11EDCATableMSDULifetime (§10.23.2.12.1). 설정 없으면 None = 미적용.
                lifetime_us=e.msdu_lifetime_us.get(ac),
                # BlockAck agreement (§9.7.3). 기본은 빈 집합이라 전부 False다.
                block_ack=ac in e.block_ack_acs,
            )
            for ac in AC_LIST
        }
        # MSDU lifetime이 설정된 AC 목록을 여기서 굳힌다. 기본(빈 튜플)이면
        # _channel_access의 검사 하나로 끝나고 그 외 비용이 전혀 없다 —
        # _channel_access는 (시뮬레이션 길이 x STA 수)만큼 호출된다.
        self._lifetime_acs: tuple[str, ...] = tuple(
            ac for ac in AC_LIST if self.edcafs[ac].lifetime_us is not None
        )
        #: BA agreement가 있는 AC 집합 (§9.7.3). 기본은 빈 frozenset이라
        #: `_start_txop`의 검사 하나로 끝나고 그 외 비용이 전혀 없다.
        #: `_lifetime_acs`와 같은 '초기화 때 굳혀 두는 플래그' 패턴이다.
        self._ba_acs: frozenset = self.edca_params.block_ack_acs
        #: TXOP 내 다중 교환 (§10.23.2.8) / 제한적 TXOP sharing (§10.23.2.7).
        #: 둘 다 기본 False이고, False면 `_start_txop`의 검사 하나로 끝난다.
        self._multi_exchange: bool = self.edca_params.multi_exchange
        self._txop_sharing: bool = self.edca_params.txop_sharing
        #: AC별 TXOP limit 무작위화 범위 (`EdcaConfig.txop_limit_random`).
        #: **빈 dict가 기본**이고, 비어 있으면 `_start_txop`의 검사 하나로 끝난다.
        self._txop_limit_random: dict = self.edca_params.txop_limit_random
        #: 그 추첨 전용 스트림. **설정이 비어 있으면 만들지 않는다** — 스트림을
        #: 만드는 것만으로 `RngStreams._streams`에 항목이 늘어나므로
        #: (`summary()["streams_used"]`), 기능을 끈 실행의 지문에 흔적을 남기지 않는다.
        self._txop_rng: "random.Random | None" = (
            streams.txop(sta_id) if self._txop_limit_random else None
        )
        #: 지금 진행 중인 TXOP의 추첨 결과 `(ac, limit)`. None이면 설정값을 쓴다
        #: (`_txop_limit_for`). TXOP마다 `_start_txop`이 새로 정하고
        #: `_complete_txop`이 지운다 — 1144r1 "TXOP을 얻을 때마다 재추첨".
        self._txop_limit_drawn: tuple[str, int] | None = None

        # --- 트래픽 역할 캐시 (traffic.py::TrafficGenerator.step) -------------
        #
        # `step`은 (시뮬레이션 길이 x STA 수)만큼 호출된다. 경로 판정과 역할 판정을
        # 거기서 하면 `bss.flows`/`bss.vo_flows`/`bss.traffic.*` 조회가 1e7회 단위로
        # 쌓이므로, `_ba_acs`/`_lifetime_acs`와 같은 패턴으로 **생성 시점에 굳힌다.**
        #
        # **계약: 트래픽 설정은 런타임에 바뀌지 않는다.** 에이전트 액션 공간은 EDCA와
        # P-EDCA 파라미터뿐이고(agent/types.py `EDCA_FIELDS`), `apply_params`/
        # `apply_agile_mode`/copy-on-write 어느 쪽도 `BssConfig.flows`·`vo_flows`·
        # `TrafficConfig`를 건드리지 않는다. 설정을 바꾸려면 **Simulator를 새로
        # 만들 것** — 만든 뒤에 `bss.traffic.*`를 고쳐도 여기 반영되지 않는다.
        traffic = bss.traffic
        #: 이 BSS가 플로우 경로인가. **BSS 속성이다** — vo_flows만 설정된 BSS의
        #: 비-VO STA도 "플로우 0개인 플로우 경로"이지 legacy 경로가 아니다
        #: (legacy로 떨어지면 AC_VO CBR 도착이 되살아난다, §10.3 T2).
        self._traffic_flow_path: bool = bool(bss.flows or bss.vo_flows)
        #: 이 STA가 실제로 돌릴 플로우 튜플. 역할이 이미 반영되어 있다 —
        #: `vo_flows`는 VO STA에만 붙고, 인덱스는 `flows` 다음에 이어지므로
        #: (`len(flows) + j`) pending/offset 키가 겹치지 않는다.
        self._traffic_flows: tuple = (
            bss.flows + bss.vo_flows
            if (bss.vo_flows and vo_enabled)
            else bss.flows
        )
        #: 이 STA에 full buffer를 얹을 AC들. 경로 스위치(`full_buffer_with_flows`)와
        #: 역할 제외(`full_buffer_on_vo_stas`, 1144r1 "Other STA has bidirectional
        #: full buffer BE")를 여기서 미리 적용한다 — 해당 없으면 빈 튜플이다.
        if is_ap or (vo_enabled and not traffic.full_buffer_on_vo_stas):
            self._full_buffer_acs: tuple[str, ...] = ()
        elif self._traffic_flow_path and not traffic.full_buffer_with_flows:
            self._full_buffer_acs = ()
        else:
            self._full_buffer_acs = tuple(traffic.full_buffer_acs)
        #: AP가 다운링크 트래픽을 들고 경쟁하는가 (`BssConfig.has_downlink_traffic`).
        #: non-AP에서는 항상 False다 — `step`의 AP 분기 안에서만 읽힌다.
        self._downlink_traffic: bool = is_ap and bss.has_downlink_traffic()

        self.medium = MediumView(idle_since=0, busy=False)
        self.nav_until = 0
        # --- 센싱 ---
        # 이 STA가 보는 송신자별 수신 전력 (dBm). Simulator가 채운다.
        # phy_model=IDEAL이면 hidden_nodes에서, SIMPLE이면 Topology에서 나온다.
        # 어느 쪽이든 아래 판정 코드는 하나다.
        self.hidden_nodes: set[int] = set()
        self.rx_power: dict[int, float] = {}
        self.pd_dbm: float = config.phy.cca_pd()
        self.ed_mw: float = 10.0 ** (config.phy.cca_ed_dbm / 10.0)

        # --- precise 전용 ---
        # SINR 판정을 쓰는가. simple/ideal은 "겹치면 실패"를 그대로 쓴다.
        self.sinr_mode: bool = config.phy_model is PhyModel.PRECISE
        self.noise_mw: float = 10.0 ** (config.phy.noise_floor_dbm() / 10.0)
        margin = config.phy.implementation_margin_db
        # 데이터는 설정된 MCS, 제어 프레임(RTS/CTS/ACK/DS-CTS)은 6 Mb/s BPSK 1/2.
        self._snr_data_db: float = required_snr_for_mcs(config.phy.mcs) + margin
        self._snr_control_db: float = (
            required_snr_db(*CONTROL_FRAME_MODULATION) + margin
        )
        self._sinr_all_interference: bool = (
            config.phy.sinr_include_sub_pd_interference
        )
        # --- 호환 플래그 ---
        # 켜면 BUG-14 수정 이전처럼, 자기 송신 중에만 존재한 프레임도 수신 오류로
        # 취급한다 (EIFS·rx_corrupted·기록). V2 이력 비교 전용이다.
        self._legacy_self_eifs: bool = config.phy.legacy_self_eifs
        # 켜면 BUG-15 수정 이전처럼, 자기 송신 중에 프리앰블이 지나간 프레임도
        # 잠근다(잠긴 뒤 손상 표시). precise 전용이다. V2 이력 비교 전용이다.
        self._legacy_lock_without_preamble: bool = (
            config.phy.legacy_lock_without_preamble
        )
        # 켜면 BUG-16 수정 이전처럼, 프리앰블이 자기 송신에 묻힌(블라인드) 프레임의
        # 꼬리를 오류 수신으로 세고 EIFS를 건다. 세 모델 공통. V2 이력 비교 전용이다.
        self._legacy_blind_tail_eifs: bool = config.phy.legacy_blind_tail_eifs
        #: 수신 결과 기록기. Simulator가 채운다 (trace.py 참조). None이면 기록 안 함.
        self.trace: "Trace | None" = None

        self.txop: TxopState | None = None
        self.pedca = PedcaState()

        self._pending_rx: dict[tuple, PendingRx] = {}
        self._scheduled_responses: list[Frame] = []
        self._tx_busy_until = 0  # 자신이 송신 중인 시각(응답 프레임 포함)
        #: 자기 송신 구간 `(start_time, end_time)` 목록 (`_emit`이 채운다).
        #: `_tx_busy_until`은 max 하나뿐이라 "그 시각에 송신 중이었나"에 답할 수
        #: 없다 — 과거 시각을 물어야 하는 BUG-15 판정 때문에 구간을 남긴다.
        #: `_emit`에서 오래된 항목을 버리므로 길이는 상수 수준으로 유지된다.
        self._tx_intervals: deque[tuple[int, int]] = deque()

        self.next_vo_arrival: int | None = None

        # 통계
        # 수신자 기준 손상/정상 수신 수. Channel.collision_events는 매체 전역의
        # **시간 중첩**을 세므로, 공간적으로 떨어진 BSS들이 동시에 전송하기만 해도
        # 올라간다 (SIMPLE 모델에서 AP 간격 60 m면 0.99에 달한다). 충돌이 실제로
        # 수신을 깨뜨렸는지는 여기서 센다.
        self.rx_corrupted = 0
        self.rx_decoded = 0
        self.pedca_txops = 0
        self.edca_txops = 0
        #: 나간 A-MPDU마다 거기 담긴 MPDU 수 k. 검증·실험용 관측치이고
        #: **동작 해시에 넣는 필드가 아니다** (집성이 실제로 몇 개를 묶었는지 보려는 것).
        #: BA를 쓰지 않으면 영원히 빈 리스트다.
        #: 기록 단위는 **교환 시도**다 (`pedca_txops` 관례와 동일) — 다중 교환이면
        #: TXOP 하나가 여러 항목을 남긴다.
        self.ampdu_mpdus: list[int] = []
        #: 다중 교환 TXOP마다 그 TXOP에서 **완료된**(BlockAck으로 확인된) 교환 수.
        #: RTS/초기 교환에서 실패한 TXOP은 0으로 기록된다 — 기록 단위가 'TXOP 시도'다
        #: (`ampdu_mpdus`·`pedca_txops`와 같은 관례). 따라서 이 리스트의 길이는
        #: **다중 교환을 켠 AC의 TXOP 수**이지 `edca_txops`(전 AC 합계)가 아니다.
        #: `multi_exchange`를 쓰지 않으면 영원히 빈 리스트다.
        self.txop_exchanges: list[int] = []

    # ==================================================================
    # 런타임 파라미터 변경
    # ==================================================================
    def reload_edca_params(self) -> None:
        """이 STA의 EDCA 파라미터 뷰를 EDCAF 캐시에 다시 주입한다.

        `Simulator.apply_params`의 푸시 지점이다. Edcaf는 aifsn/cwmin/cwmax와
        lifetime_us를 **생성 시점에 복사**해 들고 있으므로(위 __init__ 참조),
        설정 객체만 바꾸면 이 STA는 옛 값으로 계속 경쟁한다.

        세 가지를 지킨다.

        1. **진행 중인 경쟁 상태는 건드리지 않는다.** backoff도 cw도 그대로다.
           표준상 파라미터 변경은 다음 백오프 추첨부터 반영되고, 여기서 cw를
           새 CWmax로 clamp하면 표준에 없는 재추첨이 생긴다.
        2. **short contention 중인 AC_VO는 예외다.** §37.2.2 ¶2에 따라 그 EDCAF의
           aifsn/cwmin/cwmax는 지금 **P-EDCA 값**으로 바뀌어 있고 원래 값은
           `pedca.saved_edca`에 백업되어 있다. 여기에 새 EDCA 값을 덮으면 진행 중인
           short contention이 도중에 파라미터를 갈아탄다. 대신 **백업 쪽을** 새 값으로
           갱신한다 — 그러지 않으면 `_exit_short_contention`이 액션 이전의 옛 값을
           되살려서, 변경이 조용히 사라진다.
        3. **__init__에서 굳혀 둔 캐시를 다시 계산한다.** `_lifetime_acs`는
           `_channel_access`가 보는 유일한 창구이므로, 갱신하지 않으면 새로 켠
           MSDU lifetime이 영원히 적용되지 않는다. `_ba_acs`/`_multi_exchange`/
           `_txop_sharing`은 `ParamAction`이 건드릴 수 있는 필드가 아니라 지금은
           항상 같은 값이 다시 들어오지만(=무연산), **뷰 교체 뒤에도 캐시가 뷰와
           같은 객체에서 나왔음을 보장하려면** 여기서 함께 계산해야 한다.

        P-EDCA 파라미터와 txop_limit은 여기 없다 — 그쪽은 `self.pedca_params`/
        `self.edca_params`를 통해 매번 live로 읽으므로 설정 객체가 바뀌는 순간
        이미 반영되어 있다.
        """
        e = self.edca_params
        contending = self.pedca.saved_edca is not None
        for ac in AC_LIST:
            edcaf = self.edcafs[ac]
            edcaf.lifetime_us = e.msdu_lifetime_us.get(ac)
            if ac == "VO" and contending:
                self.pedca.saved_edca = (e.aifsn[ac], e.cwmin[ac], e.cwmax[ac])
                continue
            edcaf.aifsn = e.aifsn[ac]
            edcaf.cwmin = e.cwmin[ac]
            edcaf.cwmax = e.cwmax[ac]
        self._lifetime_acs = tuple(
            ac for ac in AC_LIST if self.edcafs[ac].lifetime_us is not None
        )
        self._ba_acs = e.block_ack_acs
        self._multi_exchange = e.multi_exchange
        self._txop_sharing = e.txop_sharing
        # TXOP limit 무작위화도 같은 이유로 여기서 다시 잡는다 (뷰가 갈렸을 수 있다).
        # 스트림은 **필요해진 순간에만** 만든다 (__init__ 주석 참조).
        self._txop_limit_random = e.txop_limit_random
        if self._txop_limit_random and self._txop_rng is None:
            self._txop_rng = self.streams.txop(self.id)

    # ==================================================================
    # 매체 상태
    # ==================================================================
    def _phy_busy(self, now: int, channel: Channel) -> bool:
        """물리 CS. CCA 검출 지연(aCCATime)을 반영해 방금 시작된 프레임은 아직 못 본다.

        표준(§10.23.2.4 a/b)은 슬롯 경계를 **MAC의 판정 시점**으로 정의하고,
        실제 전송은 그로부터 aRxTxTurnaroundTime 뒤다. 본 시뮬레이터는 반대로
        **전송 시각 T**를 직접 모델링하고, 그 시점에 T - aCCATime 까지의 정보만 쓴다.

        공중 타이밍은 양쪽이 동일하다 (둘 다 last_busy_end + AIFS[AC]에 전송).
        정보 격차는 SimConfig.__post_init__ 의 주석 참조 — 슬롯 정렬 전송 아래에서는
        관측 불가능하며, 그 조건을 거기서 검증한다.
        """
        delay = self.cfg.timing.cca_time
        rx, pd = self.rx_power, self.pd_dbm
        energy_mw = 0.0
        for f in channel.active_frames(now):
            if f.tx == self.id:
                continue
            if f.start_time > now - delay:
                continue
            power = rx.get(f.tx, _UNHEARD_DBM)
            if power >= pd:
                # CCA-PD: 프리앰블 상관 검출. 여기서 끝난다.
                return True
            if power > _UNHEARD_DBM:
                # 복조는 못 하지만 에너지는 있다. 약한 신호 여럿이 합쳐져
                # CCA-ED를 넘는 경우를 잡기 위해 mW로 더한다.
                energy_mw += 10.0 ** (power / 10.0)
        return energy_mw >= self.ed_mw

    def _self_transmitting(self, now: int) -> bool:
        return now < self._tx_busy_until

    def _preamble_overlaps_own_tx(self, f: Frame, t0: int) -> bool:
        """이 프레임의 프리앰블이 자기 송신에 묻혔는가 (BUG-15, BUG-16).

        BUG-16으로 **세 모델 공통** 판정이 되었다 — 여기서 True인 프레임은 이 STA의
        수신기에 보이지 않으므로 `PendingRx`가 아예 만들어지지 않는다
        (`_track_overlap`·`_track_sinr` 양쪽). 에너지는 그대로 CCA(`_phy_busy`)와,
        precise에서는 잠금의 간섭으로 계산된다.

        프리앰블(L-STF/L-LTF/L-SIG) 구간은 `[f.start_time, t0)`이고
        `t0 = f.start_time + aRxPHYStartDelay`가 PHY-RXSTART.indication 시각이다
        (802.11-2020 §17.3.10.1: 프리앰블 + SIGNAL 수신 완료 시점). **어느 부분이라도**
        자기 송신에 묻히면 AGC·시간/주파수 동기·L-SIG를 얻을 수 없으므로 동기화가
        불가능하다 — PHY-RXSTART가 없다. 따라서 한 시점(t0)이 아니라 구간 **겹침**으로
        판정한다.

        `_self_transmitting`은 "지금"만 답한다(`_tx_busy_until` 하나). 과거 구간을
        물어야 하므로 `_tx_intervals`를 본다. 반구간 규약은 BUG-14와 같다 —
        `f.start_time == tx_end`(송신이 끝나는 그 순간 시작한 프레임)는 묻히지 않았다.
        """
        start = f.start_time
        if start >= self._tx_busy_until:
            # 지름길(핫패스). `_tx_busy_until`은 지금까지 내보낸 모든 프레임
            # end_time의 max이므로, 프레임이 그 뒤에 시작했으면 어떤 구간과도
            # 겹칠 수 없다. 대부분의 프레임이 여기서 걸러져 아래 순회를 피한다.
            return False
        for s, e in self._tx_intervals:
            if s < t0 and start < e:
                return True
        return False

    def _medium_busy(self, now: int, channel: Channel) -> bool:
        # 매 틱 STA마다 호출되므로 _self_transmitting() 호출을 인라인했다.
        if now < self._tx_busy_until or now < self.nav_until:
            return True
        return self._phy_busy(now, channel)

    # ==================================================================
    # 수신
    # ==================================================================
    def _receive(self, now: int, channel: Channel) -> None:
        """수신 진행 상태를 갱신하고, 종료된 프레임에 대해 이벤트를 처리한다."""
        active = channel.active_frames(now)
        pending_rx = self._pending_rx
        if not active and not pending_rx:
            return  # 흔한 경우: 매체가 완전히 비어 있고 진행 중인 수신도 없다

        if self.sinr_mode:
            self._track_sinr(now, active)
        else:
            self._track_overlap(now, active)

        # 종료된 프레임 판정. 대부분의 틱에는 종료가 없으므로 리스트를 만들지 않는다.
        # 아직 진행 중인 것은 이 틱에 수신기가 열려 있었는지를 함께 기록한다
        # (BUG-14). 진행 중 = 공중에 있다는 뜻이므로(pending은 active 프레임에서만
        # 생긴다) 자기 송신 여부만 보면 된다. 매 us마다 STA마다 도는 경로라
        # 순회를 새로 만들지 않고 이 순회에 얹는다.
        finished = None
        receiver_open = now >= self._tx_busy_until
        if len(pending_rx) == 1:
            # 진행 중 수신이 하나(흔한 경우)면 루프 없이 꺼낸다 — PyPy JIT에서 1원소 안쪽 루프의
            # 진입·이탈 비용을 STA-틱마다 피하는 미세 최적화(지문 유지). 아래 루프를 한 번 돈 것과
            # 같은 판정·같은 기록이다.
            (key, p), = pending_rx.items()
            if now >= p.frame.end_time:
                finished = [key]
            elif receiver_open:
                p.heard = True
        else:
            for key, p in pending_rx.items():
                if now >= p.frame.end_time:
                    if finished is None:
                        finished = []
                    finished.append(key)
                elif receiver_open:
                    p.heard = True
        if finished is None:
            return
        for key in finished:
            pending = self._pending_rx.pop(key)
            if pending.corrupted and not pending.heard and not self._legacy_self_eifs:
                # 프레임이 공중에 있는 동안 내내 자기 PHY가 TX 상태였다 —
                # PHY-RXSTART가 없었으므로 PHY-RXEND(RXERROR)도 없다.
                # REVmf/D2.1 §10.3.2.3.7 ¶0은 EIFS의 전제로 "reception of a PPDU
                # for which the PHY-RXEND.indication primitive contained an error
                # or a frame for which the FCS value was not correct"를 요구하므로
                # 이 프레임은 EIFS 사유가 아니고, 수신 통계·기록 대상도 아니다.
                #
                # BUG-16으로 이 경로에 남는 것은 **프리앰블을 들은** 프레임뿐이다 —
                # 수신이 실제로 시작된 뒤에 자기 송신이 그 위를 덮은 경우(진행 중
                # 수신 위로 나가는 SIFS 응답 등)는 송신 종료 후 꼬리를 들으면
                # heard=True가 되어 기존대로 EIFS다. 프리앰블이 묻힌 프레임은
                # 여기까지 오지 않는다(pending 자체가 없다). 그래서 ideal/simple에서는
                # 이 `continue`가 도달 불가이고 `legacy_self_eifs`도 무연산이다 —
                # pending은 t0에만 태어나고 그 틱엔 수신기가 반드시 열려 있다.
                # precise는 중간 잠금 경로(GUIDE §9 ①)로 여전히 도달한다.  -- BUG-14
                continue
            sinr_db = None
            if self.sinr_mode and not pending.blind:
                # blind pending은 SINR을 측정한 적이 없다 (잠기지 않았으므로
                # 신호 축적 루프를 한 번도 타지 않았다) — 기록도 None으로 둔다.
                # 이미 corrupted=True이므로 판정에 쓸 것도 없다. -- BUG-15
                ratio = pending.min_sinr_ratio
                sinr_db = (
                    10.0 * math.log10(ratio) if ratio > 0.0 else float("-inf")
                )
                if not pending.corrupted and sinr_db < pending.required_snr_db:
                    pending.corrupted = True
            if self.trace is not None:
                self.trace.add_reception(
                    ReceptionRecord(
                        frame_id=pending.frame.frame_id,
                        receiver=self.id,
                        decoded=not pending.corrupted,
                        sinr_db=(
                            None if sinr_db is None or sinr_db == float("-inf")
                            else round(sinr_db, 2)
                        ),
                    )
                )
            if pending.corrupted:
                self.rx_corrupted += 1
                # FCS 오류 / PHY 오류. 이 busy 구간이 끝날 때 EIFS로 반영된다.
                # (802.11-2020 §10.3.2.3.7, §10.23.2.4 b))
                #
                # 단, HE/EHT/UHR PPDU로 TXOP_DURATION이 실려 왔으면 면제된다.
                # 프리앰블만으로 매체 점유 종료 시각을 알 수 있으므로 EIFS가 불필요하고,
                # 표준은 이를 EIFS **종료**(재동기화) 사유로도 규정한다.
                # -> 정상 수신과 동일하게 last_rx_error를 내린다.
                self.medium.last_rx_error = not pending.frame.eifs_exempt()
                self._on_rx_failure(now)
            else:
                self.rx_decoded += 1
                self.medium.last_rx_error = False
                self._on_rx_success(now, pending.frame, channel)

    def _track_overlap(self, now: int, active) -> None:
        """ideal / simple 의 수신 추적 — "복조 가능한 파형이 둘 이상 겹치면 실패".

        **블라인드 프레임은 pending을 만들지 않는다** (BUG-16). 프리앰블 구간이 자기
        송신과 겹친 PPDU에는 PHY-RXSTART가 없으므로 수신기에 보이지 않는다 —
        꼬리가 송신 종료 후까지 이어져도 복조·집계·EIFS·NAV 대상이 아니다
        (§10.3.2.3.7). 겹침 판정(`overlapping`)과 CCA에는 그대로 들어간다:
        보이지 않는다는 것은 "내 수신기가 동기화하지 못했다"는 뜻이고, 그 에너지가
        다른 수신을 깨뜨리는 것과는 별개다.
        """
        pending_rx = self._pending_rx
        rx_delay = self.cfg.timing.rx_phy_start_delay
        my_id, rx, pd = self.id, self.rx_power, self.pd_dbm

        # 한 번만 훑는다. 이전에는 visible_frames() 리스트 + started 리스트 +
        # signal_identity 집합을 매 틱 STA마다 새로 만들어서, 200 ms 실행에
        # 수백만 번의 할당이 발생했다. 판정 내용은 동일하다.
        first_identity = None
        overlapping = False
        if len(active) == 1:
            # 공중의 프레임이 하나(흔한 경우)면 루프 없이 처리한다 — PyPy JIT에서 1원소 안쪽 루프의
            # 진입·이탈 비용을 STA-틱마다 피하는 미세 최적화(지문 유지). 아래 루프를 한 번 돈 것과
            # 같다: 프레임이 하나면 '첫 identity와 다른 것'이 있을 수 없어 overlapping은 False로 남고,
            # first_identity는 그 뒤에 읽히지 않는다. 걸러내는 조건은 아래 `continue` 조건의 부정 그대로다
            # (`not (... < pd)` — `>=`로 바꾸지 않는다).
            f = active[0]
            if not (f.tx == my_id or rx.get(f.tx, _UNHEARD_DBM) < pd):
                self._open_rx(f, f.identity, now, rx_delay, pending_rx)
        else:
            for f in active:
                # 수신 대상은 **CCA-PD를 넘는 프레임뿐**이다. 그 아래는 에너지로만
                # 잡히므로(_phy_busy) 매체를 busy로 만들지만 수신되지는 않는다.
                if f.tx == my_id or rx.get(f.tx, _UNHEARD_DBM) < pd:
                    continue
                identity = f.identity
                # 서로 다른 파형이 둘 이상이면 진행 중인 수신이 모두 깨진다.
                # 동일 파형(동시 전송된 DS-CTS)은 합쳐지므로 충돌이 아니다.
                # -> "구별되는 identity가 2개 이상"과 "첫 identity와 다른 것이 있다"는 같다.
                if first_identity is None:
                    first_identity = identity
                elif identity != first_identity:
                    overlapping = True
                self._open_rx(f, identity, now, rx_delay, pending_rx)

        # 자기 송신 중에는 수신할 수 없다. 단, 그렇게 찍힌 손상 표시가 EIFS
        # 사유인지는 수신기가 한 번이라도 열려 있었는지(PendingRx.heard)로
        # 갈린다 — 그 표시는 `_receive`가 한다 (BUG-14).
        if overlapping or now < self._tx_busy_until:
            for pending in pending_rx.values():
                if pending.frame.start_time <= now < pending.frame.end_time:
                    pending.corrupted = True

    def _rx_start_delay(self, f: Frame) -> int:
        """이 프레임의 PHY-RXSTART 지연 = 받는 PPDU 형식의 aRxPHYStartDelay (결정 127 D1, 132).

        non-HT → `non_ht_rx_phy_start_delay`(REVmf Table 17-25, 20 µs), UHR → PPDU 모델(bn Table 38-61,
        32 + 4 × N_UHR-SIG), 그 밖(HE) → `rx_phy_start_delay`(Table 27-61, 24 µs). 핫패스(`_open_rx`·
        `_track_sinr`)는 같은 식을 인라인으로 쓴다 — 셋이 어긋나지 않게 고칠 때 함께 고칠 것.
        """
        fmt = f.ppdu_format
        if fmt is _NON_HT:
            return self._non_ht_rx_delay
        if fmt is _UHR:
            return self._uhr_rx_delay
        return self.cfg.timing.rx_phy_start_delay

    def _open_rx(self, f: Frame, identity, now: int, rx_delay: int, pending_rx: dict) -> None:
        """`_track_overlap`의 수신 시작(pending 생성) 판정 — 예전 루프 본문의 끝부분 그대로다.

        수신 시작 조건: 프레임 시작 후 aRxPHYStartDelay 경과.
        블라인드 판정은 **pending이 태어나려는 순간에만** 한다 — 앞의 두 조건이
        거의 항상 거짓이라 핫패스에서는 평가조차 되지 않는다 (자기 송신이
        없었으면 `_tx_intervals`가 비어 호출도 건너뛴다).
        """
        # 수신 시작 지연은 받는 PPDU 형식의 값이다(`_rx_start_delay` — non-HT 20, UHR 40, HE `rx_delay` 24).
        fmt = f.ppdu_format
        t0 = f.start_time + (
            self._non_ht_rx_delay if fmt is _NON_HT
            else self._uhr_rx_delay if fmt is _UHR else rx_delay
        )
        if t0 <= now and identity not in pending_rx and not (
            self._tx_intervals and not self._legacy_blind_tail_eifs
            and self._preamble_overlaps_own_tx(f, t0)
        ):
            pending_rx[identity] = PendingRx(frame=f)

    def _track_sinr(self, now: int, active) -> None:
        """precise 의 수신 추적 — no-restart 고정 + worst-segment SINR.

        **no-restart** (설계안 2.2 b): 먼저 프리앰블을 잡은 프레임에 고정하고,
        그 뒤에 오는 것은 아무리 세도 전부 간섭으로 본다. 대부분의 실제 칩셋
        기본 동작에 가깝고 결정론적이다. 따라서 진행 중인 수신은 항상 최대 1개다.

        **worst-segment** (설계안 2.2 a): 간섭은 프레임 구간 안에서 변하므로 SINR도
        구간별 상수다. 어느 한 구간이라도 임계값 미만이면 실패로 본다. 매 틱
        신호/간섭 비를 계산해 최솟값만 남기면 세그먼트 목록 없이 같은 값이 나온다.
        보수적 근사다 — 짧고 강한 간섭이 프레임 전체를 죽인다.

        **블라인드 프레임** (BUG-15 -> BUG-16): 프리앰블이 자기 송신에 묻힌 프레임
        (`_preamble_overlaps_own_tx`)은 잠금 대상이 아니고, BUG-16부터는 **등록조차
        되지 않는다** — `PendingRx`가 없으므로 복조·집계·EIFS·NAV 전부 없다
        (`_track_overlap`과 같은 규칙이다). 에너지는 아래 SINR 루프의 간섭으로
        그대로 들어간다. BUG-15는 세 모델 동등성을 위해 이 프레임을 `corrupted=True`인
        `PendingRx(blind=True)`로 등록했고, 그 동작은 호환 플래그
        `legacy_blind_tail_eifs`에만 남아 있다. 따라서 기본 설정에서 `_pending_rx`는
        잠금 하나뿐이다.
        """
        pending_rx = self._pending_rx
        rx, pd, my_id = self.rx_power, self.pd_dbm, self.id
        rx_delay = self.cfg.timing.rx_phy_start_delay
        legacy = self._legacy_lock_without_preamble
        register_blind = self._legacy_blind_tail_eifs

        # 잠금은 blind가 **아닌** pending이다.
        locked = None
        for p in pending_rx.values():
            if not p.blind:
                locked = p
                break

        receiver_open = now >= self._tx_busy_until
        # 순회가 필요한 경우: 잠금이 비어 있어 후보를 골라야 할 때다. BUG-16 이후로는
        # 블라인드 프레임을 등록하지 않으므로 그것이 전부다 (아래 두 번째 항은
        # 호환 플래그 경로에서만 산다).
        #
        # 두 번째 항은 blind 등록 창을 닫는다. blind 등록은 항상
        # `max(t0, _tx_busy_until)` 틱에 일어나고, blind일 수 있는 프레임은
        # `_tx_busy_until` **전에** 시작하므로 그 `t0 < _tx_busy_until + (그 형식의 지연)`이다 — 형식마다
        # 지연이 다르므로(non-HT 20, HE 24, UHR 40) 창은 그 최댓값 `_max_rx_delay`로 닫는다.
        # 따라서 그 뒤로는 새 blind pending이 생길 수 없다 — 이미 등록된 것은
        # `f.identity not in pending_rx`가 막고, 그 전에 끝난 프레임은 등록되지
        # 않는 것이 맞는 판정이다(BUG-14의 조용한 폐기). 잠금이 비어 있을 때는
        # 여전히 매 틱 순회한다.
        if locked is None or (
            register_blind and receiver_open and not legacy and self._tx_intervals
            and now < self._tx_busy_until + self._max_rx_delay
        ):
            # 검출 가능한 것 중 **가장 먼저 시작한** 프레임에 고정한다.
            # 동시에 시작했으면 더 센 쪽 — 프리앰블 단계의 capture다.
            best_key = None
            best_frame = None
            for f in active:
                if f.tx == my_id:
                    continue
                # PHY-RXSTART.indication 시각 (프리앰블 + SIGNAL 수신 완료 시점).
                # 받는 PPDU 형식의 값 (`_rx_start_delay`).
                fmt = f.ppdu_format
                t0 = f.start_time + (
                    self._non_ht_rx_delay if fmt is _NON_HT
                    else self._uhr_rx_delay if fmt is _UHR else rx_delay
                )
                if t0 > now:
                    continue
                power = rx.get(f.tx, _UNHEARD_DBM)
                if power < pd:
                    continue
                if not legacy and self._preamble_overlaps_own_tx(f, t0):
                    # 프리앰블이 자기 송신에 묻혔다 — PHY-RXSTART.indication이 없었던
                    # PPDU다. 잠그지 않고, **아무것도 만들지 않는다**: 이 STA의 수신기에
                    # 보이지 않는 프레임이므로 복조·rx_corrupted·ReceptionRecord·EIFS·
                    # NAV 어디에도 들어가지 않는다 (BUG-16, §10.3.2.3.7).
                    # 에너지는 CCA busy(`_phy_busy`)와 잠금의 간섭으로는 그대로 센다.
                    # 호환 플래그를 켜면 BUG-15가 하던 손상 pending 등록이 되살아난다 —
                    # 등록은 수신기가 열린 뒤에 한다(자기 송신 중에 등록해도 그 구간에는
                    # heard가 될 수 없으므로 결과가 같다).
                    if (register_blind and receiver_open
                            and f.identity not in pending_rx):
                        pending_rx[f.identity] = PendingRx(
                            frame=f, corrupted=True, blind=True
                        )
                    continue
                if locked is None and f.identity not in pending_rx:
                    # blind 등록과 **같은** 가드다. `locked is None`은 blind pending이
                    # 없으면 "pending_rx가 비었다"와 같지만, 호환 플래그로 blind
                    # pending이 생기는 경로에서는 아니다 — 가드가 없으면 살아 있는
                    # blind pending을 새 잠금이 덮어써서 `heard`까지 초기화된다.
                    key = (f.start_time, -power, f.frame_id)
                    if best_key is None or key < best_key:
                        best_key, best_frame = key, f
            if locked is None and best_frame is not None:
                locked = PendingRx(
                    frame=best_frame,
                    required_snr_db=(
                        self._snr_data_db if best_frame.kind is FrameKind.DATA
                        else self._snr_control_db
                    ),
                )
                pending_rx[best_frame.identity] = locked

        if locked is None or now >= locked.frame.end_time:
            return  # 잠긴 것이 없거나, 이번 틱에 종료된다 — 종료 처리에 맡긴다

        if not receiver_open:
            # 자기 전송 중에는 수신할 수 없다. 이 손상 표시가 EIFS 사유인지는
            # `_receive`가 PendingRx.heard로 가른다 (BUG-14).
            locked.corrupted = True
            return

        target = locked.frame.identity
        signal_mw = 0.0
        interference_mw = 0.0
        for f in active:
            if f.tx == my_id:
                continue
            power = rx.get(f.tx, _UNHEARD_DBM)
            if power == _UNHEARD_DBM:
                continue
            mw = 10.0 ** (power / 10.0)
            if f.identity == target:
                # 동일 파형(동시 전송된 DS-CTS)은 합쳐진다 — BUG-10 참조.
                signal_mw += mw
            elif self._sinr_all_interference or power >= pd:
                # 기본은 PD 미만 신호도 더한다 — 약한 간섭도 잡음 바닥을 올린다.
                # 플래그를 끄면 simple과 같은 "복조 가능한 것만" 규칙이 된다.
                interference_mw += mw

        ratio = signal_mw / (self.noise_mw + interference_mw)
        if ratio < locked.min_sinr_ratio:
            locked.min_sinr_ratio = ratio

    def _on_rx_failure(self, now: int) -> None:
        """오류 수신. 진행 중인 TXOP의 응답 대기에는 영향을 주지 않는다
        (응답 타임아웃으로 별도 처리)."""
        return

    def _on_rx_success(self, now: int, frame: Frame, channel: Channel) -> None:
        # 1) DS-CTS 처리
        if frame.kind is FrameKind.DS_CTS:
            self._on_ds_cts(now, frame)
            return

        # 2) 자신에게 온 프레임
        if frame.rx == self.id:
            if frame.solicits is not None:
                self._schedule_response(now, frame)
            elif frame.kind in (FrameKind.ACK, FrameKind.BLOCK_ACK, FrameKind.CTS):
                self._on_response_received(now, frame)
            return

        # 3) 남의 프레임 -> NAV 설정 (가상 CS)
        if frame.duration > 0:
            self.nav_until = max(self.nav_until, frame.end_time + frame.duration)

    def _on_ds_cts(self, now: int, frame: Frame) -> None:
        """DS-CTS 수신 처리 — **받은 STA는 NAV를 건다** (결정 134, 2026-11-23).

        P802.11bn D2.1 §37.2.2 ¶1: "To start the P-EDCA contention, the P-EDCA STA shall transmit a DS-CTS
        frame at a P-EDCA slot boundary." P-EDCA 경쟁은 DS-CTS를 **보낸** STA만 시작한다(`_transmit_ds_cts`가
        `_enter_short_contention`을 부른다). 같은 슬롯 경계에서 함께 보낸 STA들은 각자 자기 송신으로 들어가므로
        그대로 함께 경쟁한다(같은 파형이라 서로의 DS-CTS는 자기 송신에 묻혀 여기 오지 않는다). 남의 DS-CTS를
        받은 STA는 P-EDCA STA라도 Duration(81 µs)으로 NAV를 걸고, NAV가 끝난 뒤 조건이 여전히 맞으면 다음 P-EDCA
        슬롯 경계에서 자기 DS-CTS로 경쟁을 시작한다(뽑아 둔 DSr 그대로, PSRC 규칙 그대로).

        호환 플래그 `PedcaConfig.legacy_ds_cts_join`(재현 프리셋 전용, 표준 근거 없음)을 켜면 옛 모델링 가정이
        돌아온다 — 두 논문(AGILE Fig. 3, GLOBECOM Fig. 3)처럼 개시 조건을 만족한 P-EDCA STA가 NAV를 걸지 않고
        그 경쟁에 합류한다(docs/STANDARD-NOTES.md §7).
        """
        if (self.pedca_params.legacy_ds_cts_join and self.pedca_enabled
                and self._pedca_conditions_met(now) and not self.pedca.contending):
            self._enter_short_contention(now, frame.end_time)
            return
        if frame.duration > 0:
            self.nav_until = max(self.nav_until, frame.end_time + frame.duration)

    def _schedule_response(self, now: int, frame: Frame) -> None:
        """SIFS 후 즉시 응답 프레임을 예약한다."""
        t = self.cfg.timing
        start = frame.end_time + t.sifs_time
        if frame.solicits is FrameKind.CTS:
            length, kind = t.cts_time, FrameKind.CTS
        elif frame.solicits is FrameKind.ACK:
            length, kind = t.ack_tx_time, FrameKind.ACK
        else:
            # BlockAck 전용 길이(`TimingConfig.block_ack_tx_time`, 표준 60 µs). A-MPDU 예산·Duration·
            # 다중 교환 예산이 같은 필드를 읽는다 — 어긋나면 TXOP이 넘친다.
            length, kind = t.block_ack_tx_time, FrameKind.BLOCK_ACK

        remaining = max(frame.duration - length - t.sifs_time, 0)
        self._scheduled_responses.append(
            Frame(
                kind=kind,
                tx=self.id,
                rx=frame.tx,
                start_time=start,
                end_time=start + length,
                duration=remaining,
                # CTS/ACK는 TA 필드가 없지만 물리 송신자는 항상 self.id 로 유지한다.
                ta_present=False,
            )
        )

    def _on_response_received(self, now: int, frame: Frame) -> None:
        if self.txop is None or self.txop.awaiting is None:
            return
        if frame.kind is not self.txop.awaiting:
            return
        t = self.cfg.timing
        if self.txop.stage == "rts" and frame.kind is FrameKind.CTS:
            # CTS 수신 -> SIFS 후 DATA 전송
            self.txop.stage = "data"
            self.txop.awaiting = None
            self.txop.next_tx_at = frame.end_time + t.sifs_time
            self.txop.next_frame = self.txop.data_frame
        elif self.txop.stage == "data" and frame.kind in (
            FrameKind.ACK,
            FrameKind.BLOCK_ACK,
        ):
            if self.txop.multi:
                self._on_exchange_success(now, frame)
            else:
                self._complete_txop(now, success=True)

    # ==================================================================
    # 송신
    # ==================================================================
    def _emit(self, frame: Frame, channel: Channel) -> Frame:
        channel.transmit(frame)
        self._tx_busy_until = max(self._tx_busy_until, frame.end_time)
        # 송신 구간을 남긴다 (`_preamble_overlaps_own_tx`, BUG-15/16). `_tx_busy_until`은
        # max라서 구간들이 겹치거나 맞닿을 수 있지만, "그 시각에 TX였나"라는
        # 판정에는 영향이 없다. (`_emit`은 핫패스가 아니므로 여기서 정리한다.)
        #
        # 정리 경계는 **둘 중 이른 쪽**이다.
        #  - `start - 20_000`: 어떤 프레임도 20 ms보다 짧다는 가정(L-SIG 상한 5.484 ms,
        #    기본 txop_limit 4.096 ms)에서 온 상수. 강제되지는 않는다.
        #  - `channel.earliest_active_start()`: 아직 공중에 있는 가장 이른 프레임의 시작.
        #    매몰 판정은 `s < t0 and start < e`이므로, 공중에 있는 어떤 프레임보다도
        #    먼저 끝난 구간은 쓰일 수 없다. 길이 가정이 필요 없는 경계다.
        # 20 ms보다 긴 PPDU가 오면 상수만으로는 매몰 구간이 먼저 버려져서, 프리앰블을
        # 못 들은 프레임이 **다시 보이게 된다** — 적대적 검증 2026-09-22가 50 ms
        # 프레임으로 재현했다: 오류 수신 + EIFS(세 모델), 정리가 수신기가 열린 뒤에
        # 일어나면 **정상 복조 + 가짜 NAV**까지. 두 경계의 min이 그 창을 닫는다.
        # 상수를 남겨 둔 이유는 매체가 빈 순간에도 경계가 필요하고(그때는 공중에
        # 프레임이 없으니 어떤 구간도 필요 없지만, 보수적으로 상수를 쓴다), min이
        # 항상 기존 경계 **이하**라 기존 지문이 바뀌지 않기 때문이다.
        cutoff = frame.start_time - 20_000
        earliest = channel.earliest_active_start()
        if earliest is not None and earliest < cutoff:
            cutoff = earliest
        intervals = self._tx_intervals
        while intervals and intervals[0][1] < cutoff:
            intervals.popleft()
        intervals.append((frame.start_time, frame.end_time))
        return frame

    def _flush_scheduled_responses(self, now: int, channel: Channel) -> None:
        due = [f for f in self._scheduled_responses if f.start_time == now]
        for f in due:
            self._scheduled_responses.remove(f)
            self._emit(f, channel)

    # ------------------------------------------------------------------
    # TXOP
    # ------------------------------------------------------------------
    def _txop_limit_for(self, ac: str) -> int | None:
        """이 AC의 **지금** TXOP limit (us). 없으면 None.

        `EdcaConfig.txop_limit[ac]`을 읽는 **유일한 창구**다. `txop_limit_random`에
        있는 AC는 TXOP을 얻을 때마다 추첨한 값이 있고(`_start_txop`), 그 TXOP이
        끝날 때까지 이 함수가 그 값을 돌려준다 — 초기 RTS의 Duration/NAV,
        A-MPDU 시간 예산, 다중 교환의 TXNAV가 **같은 하나의 값**을 봐야 한다
        (1144r1 슬라이드 8, DESIGN-traffic.md §10.3 T4). 읽는 지점이 세 군데
        (`_txop_duration` ①④, `_build_data_frame`)이므로 한 곳으로 모은다.

        TXOP 밖에서는 추첨값이 없으므로(`_complete_txop`이 지운다) 설정값이다.
        """
        drawn = self._txop_limit_drawn
        if drawn is not None and drawn[0] == ac:
            return drawn[1]
        return self.edca_params.txop_limit.get(ac)

    def _draw_txop_limit(self, ac: str) -> tuple[str, int] | None:
        """이번 TXOP의 limit을 추첨한다. 그 AC에 설정이 없으면 None.

        §10.2 결정 7: 추첨은 **전용 스트림** `streams.txop(sta_id)`에서 한다.
        백오프 스트림을 쓰면 무작위화를 켜는 순간 그 STA의 백오프 난수열이 밀려서
        P-EDCA on/off 비교의 CRN이 깨진다.
        """
        span = self._txop_limit_random.get(ac)
        if span is None:
            return None
        assert self._txop_rng is not None  # 설정이 비어 있지 않으면 항상 있다
        return (ac, self._txop_rng.randint(span[0], span[1]))

    def _txop_duration(self, ac: str) -> int:
        """이 AC의 TXOP이 매체를 잡는 시간 (us). 네 갈래이고 순서가 의미를 가진다.

        ① **BA agreement가 있는 AC** (§9.7.3): TXOP limit(`_txop_limit_for`)을 그대로
           쓴다. 집성이 있으면 "프레임 몇 개가 나가는가"가 곧 "예산이 얼마인가"이므로,
           TXOP limit이 A-MPDU 크기를 정하는 **유일한 손잡이**가 된다. 그래서 여기서만
           이 값을 실제로 읽는다. None이면 예산을 알 수 없으므로 거부한다 —
           조용히 다른 규칙으로 넘어가면 집성 크기가 설정과 무관해진다.
        ② **플로우 MSDU가 head인 경우**: 크기를 큐 엔트리가 들고 있으므로 AC와
           무관하게 그 값으로 1프레임 교환 길이를 계산한다.
        ③ **AC_VO** (①②에 해당하지 않을 때): 190 B 1프레임 교환. 두 논문 Table 1이
           VO TXOP을 그렇게 정의한다 (802.11 기본값 2.080 ms를 쓰지 않는다).
        ④ 그 외(full-buffer AC): TXOP limit.
        """
        cfg, bss = self.cfg, self.bss
        if ac in self._ba_acs:
            limit = self._txop_limit_for(ac)
            if limit is None:
                raise ValueError(
                    f"AC_{ac} 에 BA agreement가 있는데 txop_limit[{ac!r}] 가 없다. "
                    "BA 하에서는 TXOP limit이 A-MPDU 크기 예산 그 자체이므로 "
                    "(§10.23.2.8 ¶0) 명시적인 값이 반드시 필요하다."
                )
            return limit
        edcaf = self.edcafs[ac]
        head = edcaf.queue[0] if edcaf.queue else None
        if head is not None and head.payload_bytes is not None:
            # 플로우 MSDU: 크기를 큐 엔트리가 들고 있으므로 AC와 무관하게 그 값을 쓴다.
            # BA가 없으니 여전히 1프레임 교환이다 (docs/DESIGN-traffic.md §4c).
            return single_frame_txop_duration(
                head.payload_bytes + bss.traffic.mac_header_bytes, cfg.phy, cfg.timing
            )
        if ac == "VO":
            frame_bytes = bss.traffic.vo_payload_bytes + bss.traffic.vo_mac_header_bytes
            return vo_txop_duration(frame_bytes, cfg.phy, cfg.timing)
        limit = self._txop_limit_for(ac)
        if limit is None:
            # 설정에 그 AC가 없는 경우. 예전 `edca.txop_limit[ac]`와 **같은 실패**를
            # 낸다 — 조용히 None을 흘리면 길이 계산이 엉뚱한 곳에서 터진다.
            raise KeyError(ac)
        return limit

    # ------------------------------------------------------------------
    # A-MPDU 집성 (BA agreement가 있는 AC 전용)
    # ------------------------------------------------------------------
    def _mpdu_bytes(self, ac: str, frame: Frame) -> int:
        """A-MPDU에 담을 MPDU 하나의 바이트 수 (MAC 헤더 포함, delimiter 제외)."""
        traffic = self.bss.traffic
        if frame.payload_bytes is not None:
            return frame.payload_bytes + traffic.mac_header_bytes
        if ac == "VO":
            # legacy 도착 과정의 AC_VO 엔트리는 크기가 없는 자리표시자다.
            # 두 논문 Table 1의 190 B = 160 B payload + 30 B MAC header를 쓴다.
            return traffic.vo_payload_bytes + traffic.vo_mac_header_bytes
        raise RuntimeError(
            f"AC_{ac} 에 BA agreement가 있는데 큐 엔트리에 크기가 없다 "
            "(payload_bytes=None).\n"
            "크기 없는 자리표시자는 full-buffer 규칙(TXOP limit을 채우는 크기를 전송 "
            "시점에 발명)으로만 길이가 정해지는데, 그 규칙은 프레임이 하나일 때만 "
            "정의된다 — k개를 각각 'TXOP limit을 채우는 크기'로 만들 수는 없다.\n"
            f"AC_{ac} 로 BA를 쓰려면 크기를 들고 오는 트래픽 플로우를 쓸 것 "
            "(BssConfig.flows, pedca_sim.traffic.FlowSource)."
        )

    def _ampdu_mpdu_sizes(self, ac: str, budget: int | None = None) -> list[int]:
        """이번 **교환**의 A-MPDU에 담을 MPDU 바이트 목록을 확정한다.

        ## 무엇을 담는가 — 큐 head부터의 **연속 prefix**

        §9.7.3 (Table 9-769)은 한 A-MPDU의 MPDU들이 같은 TID·같은 BA agreement에
        속하고 **RA가 전부 같아야** 한다고 규정한다. 큐를 앞에서부터 훑되 head와
        `rx`가 다른 프레임을 만나면 **거기서 멈춘다.**

        같은 RA인데 앞에 다른 RA가 끼어 있는 프레임을 건너뛰고 담는 것(비연속 팩)은
        표준상 가능하지만 하지 않는다. prefix 규칙이라야 성공 처리가
        `popleft` × k와 정확히 대응하기 때문이다 — 건너뛰기를 허용하면 큐 중간에서
        골라낸 프레임을 추적해야 하고, 그것은 A-MPDU 전체 성공/전체 실패 근사보다
        큰 구조 변경이다 (per-MPDU 추적과 같은 비용). **비연속 same-RA 팩은 Phase D2
        과제로 남긴다.** 현재 트래픽은 non-AP STA가 전부 자기 AP에게만 보내므로
        (traffic.py: `rx=sta.ap_id`) 이 제약이 실제로 걸리는 구성이 없다.

        ## 몇 개를 담는가 — 세 상한의 최솟값

        1. **시간 예산** (§10.23.2.8 ¶0): A-MPDU 전송시간과 예상 BlockAck 응답이
           남은 TXNAV 안에 들어와야 한다. 예산 = TXOP limit − RTS − CTS − BlockAck
           − 3·SIFS 이고, 여기에 A-MPDU 전송시간이 들어가야 한다.
        2. **개수 상한**: 협상된 BA buffer size (`ba_buffer_size`, §26.4.3 상한 256).
        3. **바이트 상한**: 6,500,631 B (§26.6.1 NOTE 1). 본 설정에서는 1이 압도적으로
           먼저 걸리므로 검사하지 않는다 (`phy.MAX_AMPDU_LENGTH_BYTES` 주석 참조).

        **k >= 1을 보장한다** — 단, **TXOP을 여는 첫 교환에 한해서다.** head 하나만으로
        시간 예산을 넘겨도 그 하나는 보낸다. BA가 없을 때의 기존 동작(VO는 TXOP limit을
        보지 않고 항상 1프레임을 보낸다)과 같은 관용이며, 그렇게 하지 않으면 큰 MSDU
        하나가 큐를 영구히 막는다.

        `budget`을 명시하면(다중 교환의 후속 교환, §10.23.2.8) 그 관용이 사라진다 —
        빈 목록을 돌려주고, 호출부는 그것을 "이 TXOP에서 더 보낼 것이 없다"로 읽는다.
        후속 교환은 **이미 잡아 둔 TXOP 안에서** 벌어지는 일이라, 예산을 넘겨서까지
        보내면 TXNAV를 초과해 다른 STA의 NAV 보호를 깨뜨린다. 큐를 막을 걱정도 없다 —
        그 프레임은 다음 TXOP의 첫 교환에서 k>=1 관용을 받는다.

        ## BlockAck 길이 — `TimingConfig.block_ack_tx_time`

        BlockAck 응답 길이는 전용 필드(표준 60 µs = Compressed BA 56 B @ 12 Mb/s, 그 필드의 주석)다.
        `_schedule_response`(응답 예약), 이 예산, `_build_ampdu_exchange`(DATA Duration),
        `_start_txop`(RTS Duration), `_next_exchange`(다중 교환 예산)가 **모두 같은 필드**를
        읽는다 — 둘이 어긋나면 TXOP이 초과된다. (2026-11-23 이전에는 Ack 길이 `ack_tx_time`
        32 µs를 재사용했다 — 재현 프리셋 `paper_timing()`이 `block_ack_tx_time=32`로 그 값을 준다.)
        """
        cfg = self.cfg
        phy, t = cfg.phy, cfg.timing
        queue = self.edcafs[ac].queue
        # 같은 A-MPDU의 모든 MPDU는 같은 RA여야 한다 (§9.7.3).
        ra = queue[0].rx
        buffer_size = self.edca_params.ba_buffer_size
        # head 하나가 예산을 넘겨도 보낼 것인가 — TXOP을 여는 첫 교환만 그렇다.
        allow_oversized_head = budget is None
        if budget is None:
            # §10.23.2.8 ¶0: A-MPDU + 예상 BlockAck 응답이 남은 TXNAV 안에 들어와야 한다.
            budget = (
                self._txop_duration(ac)
                - t.rts_time
                - t.cts_time
                - t.block_ack_tx_time   # BlockAck 응답 (위 독스트링)
                - 3 * t.sifs_time
            )

        sizes: list[int] = []
        # 이미 담은 서브프레임들의 **패딩 포함** 합. 마지막 서브프레임만 패딩이 없으므로
        # (§9.7.1 ¶0), 후보 하나를 마지막으로 놓은 A-MPDU의 총 바이트는
        # `padded_prefix + (4 + mpdu)` 다. 매번 전체를 다시 더하면 k^2이 되므로 누적한다.
        padded_prefix = 0
        for frame in queue:
            if frame.rx != ra or len(sizes) >= buffer_size:
                break
            mpdu = self._mpdu_bytes(ac, frame)
            subframe = AMPDU_DELIMITER_BYTES + mpdu
            if (sizes or not allow_oversized_head) and (
                ppdu_duration(padded_prefix + subframe, phy) > budget
            ):
                break
            sizes.append(mpdu)
            padded_prefix += subframe + -subframe % AMPDU_SUBFRAME_ALIGNMENT
        return sizes

    def _build_data_frame(self, ac: str, template: Frame, now: int) -> Frame:
        """**BA가 없는** AC의 DATA 프레임 길이를 확정한다 (MPDU 1개).

        `template.payload_bytes`가 있으면(트래픽 플로우가 만든 MSDU) **AC와 무관하게**
        그 바이트 수로 길이를 정한다. None이면 크기를 여기서 발명하는 legacy 경로다
        (docs/DESIGN-traffic.md §4c: "큐 엔트리는 크기가 없는 자리표시자이고,
        크기는 전송 순간 `_build_data_frame`이 발명한다").

        BA agreement가 있는 AC는 이 경로를 쓰지 않는다 — `_ampdu_mpdu_sizes`가
        k개를 묶고 `phy.ampdu_duration`이 길이를 준다.

        `_start_txop`에서 **TXOP당 한 번만** 호출된다. 결과 길이는 `TxopState`에
        보관되고 CTS 이후의 실제 전송은 그 값을 쓴다.
        """
        cfg, bss = self.cfg, self.bss
        t = cfg.timing
        payload_bytes = template.payload_bytes
        if payload_bytes is not None:
            length = ppdu_duration(
                payload_bytes + bss.traffic.mac_header_bytes, cfg.phy
            )
        elif ac == "VO":
            frame_bytes = bss.traffic.vo_payload_bytes + bss.traffic.vo_mac_header_bytes
            length = ppdu_duration(frame_bytes, cfg.phy)
        else:
            # full-buffer AC는 TXOP limit을 채운다. 무작위화가 켜져 있으면 **이번
            # TXOP의 추첨값**이고, 그래서 프레임 길이 자체가 TXOP마다 달라진다
            # (1144r1이 말하는 burstiness의 실체다).
            limit = self._txop_limit_for(ac)
            if limit is None:
                raise KeyError(ac)  # 기존 `txop_limit[ac]`와 같은 실패
            budget = (
                limit
                - t.rts_time
                - t.cts_time
                - t.ack_tx_time
                - 3 * t.sifs_time
            )
            payload = bytes_for_duration(budget, cfg.phy)
            length = ppdu_duration(max(payload, 1), cfg.phy)
        template.end_time = template.start_time + length
        return template

    def _new_data_frame(self, ac: str, head: Frame, via_pedca: bool) -> Frame:
        """이번 교환에 나갈 DATA 프레임의 껍데기. 길이는 호출부가 정한다.

        `start_time`/`end_time`은 자리표시자다 — 실제 값은 전송 시점에
        `_service_txop`이(또는 `_start_txop`이 직접) 채운다.
        """
        return Frame(
            kind=FrameKind.DATA,
            tx=self.id,
            rx=head.rx,
            start_time=0,
            end_time=1,
            ac=ac,
            solicits=FrameKind.ACK,
            enqueue_time=head.enqueue_time,
            # 큐 엔트리가 실제 MSDU 크기를 들고 있으면 그것을 그대로 물려준다.
            # (None이면 _build_data_frame이 legacy 규칙으로 크기를 정한다.)
            payload_bytes=head.payload_bytes,
            retry_count=head.retry_count,
            via_pedca=via_pedca,
            # 데이터 PPDU 형식은 PPDU 길이 모델이 정한다(`PhyConfig.ppdu_model`): 기본 UHR MU
            # (결정 130), 재현 프리셋은 HE SU(두 논문 Table 1). 둘 다 프리앰블에 TXOP_DURATION이
            # 있으므로 복조 실패해도 EIFS 면제 대상이다 (§10.3.2.3.7).
            ppdu_format=self._data_ppdu_format,
            txop_duration_present=True,
        )

    def _build_ampdu_exchange(
        self, ac: str, mpdu_sizes: list[int], via_pedca: bool
    ) -> tuple[Frame, int]:
        """A-MPDU 교환 하나를 준비한다. (DATA 프레임, PPDU 길이)를 돌려준다.

        §9.7.3 (Table 9-769): 응답은 ACK이 아니라 BlockAck 하나다. RA는 **그 시점
        head의 RA**다 — 교환마다 새로 정해지므로, AP의 큐처럼 목적지가 섞여 있어도
        교환이 하나씩 RA별로 서비스된다.
        """
        data = self._new_data_frame(ac, self.edcafs[ac].head(), via_pedca)
        data.mpdu_count = len(mpdu_sizes)
        data.solicits = FrameKind.BLOCK_ACK
        data_len = ampdu_duration(mpdu_sizes, self.cfg.phy)
        data.end_time = data.start_time + data_len
        # 각 교환의 Duration은 **그 교환의 잔여**(SIFS + BlockAck)만 보호한다.
        # 이탈점: 실제 구현은 보통 남은 TXNAV 전체를 싣는다 (§10.23.2.8 ¶0의
        # "remaining TXNAV"). 여기서 그렇게 하지 않아도 후속 교환은 보호된다 —
        # SIFS 연속이라 매체가 어떤 AIFS[AC]만큼도 idle이 되지 않기 때문이다.
        # 차이가 드러나는 것은 교환 하나가 실패해 TXOP이 조기 종료될 때인데,
        # 그때는 오히려 이쪽이 이웃의 NAV를 덜 붙잡는다.
        data.duration = self.cfg.timing.block_ack_tx_time + self.cfg.timing.sifs_time
        self.ampdu_mpdus.append(data.mpdu_count)
        return data, data_len

    def _start_txop(self, now: int, ac: str, channel: Channel, via_pedca: bool) -> None:
        """RTS로 TXOP을 개시한다.

        D2.0 §37.2.2 ¶4: P-EDCA contention 중에 얻은 TXOP은 반드시 RTS로 시작한다.
        RTS/CTS는 **TXOP을 여는 첫 교환에만** 붙는다 — 후속 교환(§10.23.2.8)은 이미
        얻은 TXOP 안에서 SIFS로 이어지므로 다시 매체를 예약할 이유가 없고,
        위 ¶4가 요구하는 것도 'TXOP의 시작'이다.

        **DATA의 길이와 MPDU 수는 여기서 확정한다.** CTS를 받은 뒤 다시 큐를 읽으면
        그 사이의 도착·lifetime 만료로 k가 달라져 RTS Duration이 보호한 구간과
        어긋난다 (`TxopState.data_length` 주석 참조).

        **TXOP limit 무작위화의 추첨도 여기서 한 번만 한다** (1144r1 슬라이드 8:
        "New TXOP limit is selected each time when STA/AP won contention").
        아래의 길이 계산·예산 계산이 전부 그 값을 보도록, 무엇보다 **먼저** 뽑는다.
        """
        t = self.cfg.timing
        # 설정이 비어 있으면(기본) 검사 하나로 끝나고 난수도 소비하지 않는다.
        # 지난 TXOP의 추첨값을 지우는 것도 이 줄이다 — `_txop_limit_for`가 TXOP
        # 밖에서 옛 값을 돌려주면 안 된다.
        self._txop_limit_drawn = (
            self._draw_txop_limit(ac) if self._txop_limit_random else None
        )
        edcaf = self.edcafs[ac]
        head = edcaf.head()

        if ac in self._ba_acs:
            # BA agreement가 있는 AC: 큐 head부터 연속 prefix를 A-MPDU로 묶는다.
            data, data_len = self._build_ampdu_exchange(
                ac, self._ampdu_mpdu_sizes(ac), via_pedca
            )
            response_len = t.block_ack_tx_time
        else:
            data = self._new_data_frame(ac, head, via_pedca)
            data_len = self._build_data_frame(ac, data, now).length
            data.duration = t.ack_tx_time + t.sifs_time
            response_len = t.ack_tx_time

        # RTS의 Duration은 TXOP 잔여 구간(CTS+DATA+응답+3*SIFS)을 보호한다.
        # 응답 길이는 응답 예약(`_schedule_response`)과 같은 필드다 — BA면 `block_ack_tx_time`.
        rts_duration = t.cts_time + data_len + response_len + 3 * t.sifs_time
        rts = Frame(
            kind=FrameKind.RTS,
            tx=self.id,
            rx=head.rx,
            start_time=now,
            end_time=now + t.rts_time,
            duration=rts_duration,
            ac=ac,
            solicits=FrameKind.CTS,
        )

        self._emit(rts, channel)
        # 다중 교환은 BA agreement가 있는 AC에만 적용한다 (EdcaConfig.multi_exchange).
        # 꺼져 있으면 TXNAV를 계산조차 하지 않는다 — 기본 경로에 연산을 얹지 않는다.
        multi = self._multi_exchange and ac in self._ba_acs
        # CTSTimeout (`_response_timeout_at` — 표준: RTS 끝 + aSIFSTime + aSlotTime + aRxPHYStartDelay).
        self.txop = TxopState(
            ac=ac,
            data_frame=data,
            via_pedca=via_pedca,
            stage="rts",
            awaiting=FrameKind.CTS,
            timeout_at=self._response_timeout_at(rts.end_time, t.cts_time),
            data_length=data_len,
            mpdu_count=data.mpdu_count,
            multi=multi,
            # §10.23.2.8 ¶0의 TXNAV = TXOP 개시 시각 + TXOP limit[primary AC].
            txop_end=(now + self._txop_duration(ac)) if multi else 0,
        )
        if via_pedca:
            self.pedca_txops += 1
        else:
            self.edca_txops += 1

    def _service_txop(self, now: int, channel: Channel) -> None:
        if self.txop is None:
            return
        t = self.cfg.timing

        # 예약된 다음 프레임 전송
        if self.txop.next_tx_at is not None and now == self.txop.next_tx_at:
            frame = self.txop.next_frame
            assert frame is not None
            frame.start_time = now
            # 길이는 **이 교환을 예약한 시점**에 확정했다 (`_start_txop` 또는
            # `_on_exchange_success`). 여기서 `_build_data_frame`을 다시 부르면 BA
            # 모드에서 큐를 다시 읽게 되고, 그 사이 도착·lifetime 만료로 k가 달라질
            # 수 있다 (`TxopState.data_length` 주석).
            # BA가 아닌 경로에서는 `_build_data_frame`이 결정적이라 값이 동일하다.
            frame.end_time = now + self.txop.data_length
            self._emit(frame, channel)
            self.txop.next_tx_at = None
            self.txop.next_frame = None
            # 기대하는 응답은 프레임이 요구하는 것 그대로다 — 단일 MPDU면 ACK,
            # A-MPDU면 BlockAck (§9.7.3).
            self.txop.awaiting = frame.solicits
            # AckTimeout. 옛 규칙은 응답 길이로 `ack_tx_time`을 썼다(BA여도) — 재현 그대로 둔다.
            self.txop.timeout_at = self._response_timeout_at(frame.end_time, t.ack_tx_time)
            self.txop.rx_wait_until = None
            return

        # 응답 타임아웃
        if self.txop.awaiting is None:
            return
        if t.legacy_response_timeout:
            # 2026-11-23 이전 규칙(재현 프리셋): 응답 끝 + aRxPHYStartDelay를 **넘긴** 틱에 실패.
            if now > self.txop.timeout_at:
                self._complete_txop(now, success=False)
            return
        self._check_response_timeout(now)

    def _response_timeout_at(self, tx_end: int, response_len: int) -> int:
        """응답 타임아웃이 끝나는 절대 시각.

        표준(기본): PHY-TXEND.confirm(= 자기 송신 끝) + aSIFSTime + aSlotTime + aRxPHYStartDelay
        — CTSTimeout(REVmf D3.1 §10.3.2.9 ¶4)과 AckTimeout·BlockAck 응답(§10.23.2.2 ¶0)이 같은 식이다.
        aRxPHYStartDelay는 **기대하는 응답 PPDU 형식**의 값이다(`TimingConfig.rx_phy_start_delay_for`;
        지금 응답은 전부 non-HT — `_RESPONSE_PPDU_FORMAT`).

        재현 프리셋(`legacy_response_timeout`): tx_end + aSIFSTime + aRxPHYStartDelay + 응답 길이.
        """
        t = self.cfg.timing
        if t.legacy_response_timeout:
            return tx_end + t.sifs_time + t.rx_phy_start_delay + response_len
        return tx_end + t.response_timeout(_RESPONSE_PPDU_FORMAT)

    def _check_response_timeout(self, now: int) -> None:
        """표준 응답 타임아웃 판정 (REVmf D3.1 §10.3.2.9 ¶4, §10.23.2.2 ¶0, §10.23.2.4 c)).

        1. 타임아웃 구간 [송신 끝, `timeout_at`] 안에 **PHY-RXSTART가 있었으면**(이 STA의 수신기가
           잡은 수신 = 진행 중인 `PendingRx`) 그 수신의 PHY-RXEND까지 기다려 판정한다. 기다리던
           응답이 그 틱에 정상 복조되면 `_on_response_received`가 먼저 처리하므로 여기 오지 않는다.
           그 밖의 것(손상된 응답, 다른 프레임)이면 PHY-RXEND 시각에 실패다 — 그 뒤 슬롯 격자는
           매체 상태 그대로(정상 FCS면 AIFS, 오류면 EIFS: §10.23.2.4 a)·b)·c)2)).
        2. 수신 시작이 **없었으면** 타임아웃 끝에 실패하고, 매체가 idle이면 슬롯 격자의 기준점을
           타임아웃 끝으로 다시 잡는다 — "the end of the AckTimeout interval ..., followed by
           AIFSN[AC] × aSlotTime + aSIFSTime − aRxTxTurnaroundTime of idle medium"(§10.23.2.4 c)1)).
           본 모델은 전송 시각을 직접 다루므로 turnaround 보정은 없다(`_phy_busy` 독스트링).
           매체가 busy면(NAV·남의 에너지) 기준점은 그 busy가 끝날 때 `MediumView.update`가 잡는다.

        "어느 PHY-RXEND를 기다리나": PHY는 프리앰블을 먼저 잡은 수신 하나에 묶이므로 PHY-RXSTART가
        가장 이른 수신(같으면 늦게 끝나는 쪽)의 끝을 쓴다. 이상화 모델(ideal/simple)에서 겹친 수신이
        여럿이면 어차피 전부 손상이다.
        """
        txop = self.txop
        assert txop is not None
        if txop.rx_wait_until is not None:
            if now >= txop.rx_wait_until:
                self._complete_txop(now, success=False)
            return
        if now < txop.timeout_at:
            return
        best = None
        for p in self._pending_rx.values():
            if p.blind:
                continue  # 프리앰블을 못 들은 프레임 — PHY-RXSTART가 없었다 (BUG-15 호환 경로)
            key = (p.frame.start_time + self._rx_start_delay(p.frame), -p.frame.end_time)
            if best is None or key < best[0]:
                best = (key, p.frame.end_time)
        if best is not None:
            txop.rx_wait_until = best[1]
            return
        self._complete_txop(now, success=False)
        medium = self.medium
        if not medium.busy:
            medium.idle_since = now
            medium.use_eifs = False

    # ------------------------------------------------------------------
    # TXOP 내 다중 frame exchange (§10.23.2.8) + 제한적 TXOP sharing (§10.23.2.7)
    # ------------------------------------------------------------------
    def _on_exchange_success(self, now: int, response: Frame) -> None:
        """다중 교환 모드에서 BlockAck을 받았다 — 다음 교환을 이어 붙이거나 TXOP을 닫는다.

        IEEE P802.11REVmf D2.1 §10.23.2.8 ¶0:

            TXOP holder는 같은 primary AC의 추가 frame exchange sequence를, 그 길이가
            남은 TXNAV 안에 들어오면 직전 교환이 끝난 **SIFS 후**에 개시할 수 있다.

        **순서가 중요하다.** 성공한 k개를 먼저 큐에서 빼고 나서 다음 A-MPDU를 팩해야
        한다 — 반대로 하면 방금 보낸 프레임을 다시 담는다.

        카운터는 여기서 **pop만** 한다. CW 초기화와 post-backoff(§10.23.2.2 ¶3
        reason b)는 'TXOP의 종료' 사유이므로 `_complete_txop`이 맡는다
        (`Edcaf.pop_success` 독스트링 참조).
        """
        txop = self.txop
        assert txop is not None
        self.edcafs[txop.current_ac].pop_success(now, count=txop.mpdu_count)
        txop.exchanges += 1

        nxt = self._next_exchange(txop, response.end_time)
        if nxt is None:
            self._complete_txop(now, success=True)
            return

        ac, mpdu_sizes = nxt
        data, data_len = self._build_ampdu_exchange(ac, mpdu_sizes, txop.via_pedca)
        txop.current_ac = ac
        txop.data_frame = data
        txop.data_length = data_len
        txop.mpdu_count = data.mpdu_count
        txop.awaiting = None
        # §10.23.2.8 ¶0: 직전 교환 완료 SIFS 후.
        txop.next_tx_at = response.end_time + self.cfg.timing.sifs_time
        txop.next_frame = data

    def _next_exchange(
        self, txop: TxopState, response_end: int
    ) -> tuple[str, list[int]] | None:
        """다음 교환의 (AC, MPDU 바이트 목록). 더 보낼 것이 없으면 None.

        남은 예산은 §10.23.2.8 ¶0의 "within the remaining TXNAV"를 그대로 옮긴 것이다.
        다음 A-MPDU가 SIFS 뒤에 시작하고 그 뒤로 SIFS + BlockAck이 붙으므로

            A-MPDU 길이 <= txop_end − (직전 응답 종료 + SIFS) − SIFS − BlockAck

        이면 교환 전체가 TXNAV 안에서 끝난다. 등호(예산에 정확히 맞음)는 포함이다.
        """
        t = self.cfg.timing
        start = response_end + t.sifs_time
        budget = txop.txop_end - start - t.sifs_time - t.block_ack_tx_time
        if budget <= 0:
            return None
        ac = self._next_exchange_ac(txop)
        if ac is None:
            return None
        mpdu_sizes = self._ampdu_mpdu_sizes(ac, budget=budget)
        if not mpdu_sizes:
            # head 하나도 남은 예산에 들어가지 않는다. 여기서 TXOP을 닫는다 —
            # 후속 교환에는 k>=1 관용이 없다 (`_ampdu_mpdu_sizes` 독스트링).
            return None
        return ac, mpdu_sizes

    def _next_exchange_ac(self, txop: TxopState) -> str | None:
        """다음 교환을 어느 AC로 여는가.

        기본은 **primary AC뿐**이다 (§10.23.2.8 ¶0: "additional frame exchange
        sequences of the same primary AC"). 큐가 비면 TXOP이 끝난다.

        ## 제한적 TXOP sharing (`EdcaConfig.txop_sharing`, §10.23.2.7 ¶1)

        SU 전송의 예외로, 더 높은 우선순위 AC의 프레임을 실을 수 있다:

            frames from a higher priority AC may be included when **at least one frame
            from the primary AC has been transmitted and all frames from the primary AC
            have been transmitted**

        두 조건을 그대로 옮긴다 — `txop.exchanges >= 1`(하나 이상 전송됨)과
        primary 큐가 빔(전부 전송됨). **더 낮은 우선순위 AC는 절대 개시하지 않는다.**
        TXOP limit과 `txop_end`는 §10.23.2.7 ¶1대로 **primary AC 기준**으로 유지된다.

        BA agreement가 있는 AC로 한정한다 — 공유 교환도 A-MPDU + BlockAck이라
        (다중 교환 자체가 BA 위에서만 도는 기능이다) 그 밖의 AC는 담을 방법이 없다.

        `suspended`인 EDCAF는 제외한다. P-EDCA short contention 중에는 AC_VO 이외
        EDCAF가 정지하므로(D2.0 §37.2.2 ¶2) 그 프레임을 TXOP에 실으면 정지를 우회하는
        셈이 된다. (현실적으로는 도달하지 않는다 — 그 상황에서 TXOP을 얻는 primary는
        AC_VO뿐이고, AC_VO보다 높은 AC는 없어 sharing 자체가 성립하지 않는다.)
        """
        primary = txop.ac
        if self.edcafs[primary].queue:
            return primary
        if not self._txop_sharing or txop.exchanges < 1:
            return None
        priority = AC_PRIORITY[primary]
        # `_ba_acs`(frozenset)를 직접 순회하지 않는다 — 문자열 해시가 프로세스마다
        # 달라져(PYTHONHASHSEED) 순회 순서가 흔들린다. AC_LIST는 튜플이라 고정이다.
        # 최고 우선순위 선택은 `_resolve_internal_collision`과 같은 관용구를 쓴다.
        candidates = [
            ac
            for ac in AC_LIST
            if ac in self._ba_acs
            and AC_PRIORITY[ac] > priority
            and not self.edcafs[ac].suspended
            and self.edcafs[ac].queue
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda ac: AC_PRIORITY[ac])

    def _complete_txop(self, now: int, success: bool) -> None:
        assert self.txop is not None
        ac = self.txop.ac
        via_pedca = self.txop.via_pedca
        mpdu_count = self.txop.mpdu_count
        # 카운터는 언제나 **primary EDCAF**의 것이다 (§10.23.2.7 ¶1: TXOP sharing으로
        # 실려 나간 프레임도 primary AC의 것으로 취급한다). 공유 교환의 성공 pop만
        # 그 AC에서 일어나고, CW/QSRC/백오프는 primary만 움직인다.
        edcaf = self.edcafs[ac]

        if self.txop.multi:
            # 다중 교환: 각 교환의 pop은 `_on_exchange_success`가 이미 했다.
            self.txop_exchanges.append(self.txop.exchanges)
            if success:
                # §10.23.2.2 ¶3 reason b) — **성공적인 TXOP의 종료**. 교환 수와
                # 무관하게 TXOP당 정확히 한 번 CW를 되돌리고 백오프를 개시한다.
                edcaf.reset_cw()
                edcaf.invoke_backoff()
            else:
                # 비초기 PPDU가 응답을 못 받았다. §10.23.2.2 NOTE 1이 이 경우의
                # 처리를 구현 재량으로 남기므로(PIFS recovery 등), 본 구현은
                # **TXOP 종료 + reason j)** 를 택한다 — QSRC++/CW 배증, TXNAV 연장
                # 없음. PIFS recovery는 미구현이다 (이탈점).
                # 초기 교환 실패도 같은 처리라 분기가 하나다.
                edcaf.on_failure(now, internal=False)
        elif success:
            # A-MPDU 전체 성공 근사: BlockAck 하나가 k개 MPDU를 전부 확인한다.
            # (BA 미사용이면 k=1이라 기존 동작 그대로다.)
            edcaf.on_success(now, count=mpdu_count)
        else:
            # A-MPDU 전체 실패 근사: k개가 전부 큐에 남고 CW가 배증한다
            # (§10.23.2.2 ¶3는 BA 여부를 조건으로 달지 않는다). BA 하에서는
            # frame retry count가 오르지 않으므로 폐기도 없다 (§10.23.2.12.1 ¶1).
            edcaf.on_failure(now, internal=False)

        self.txop = None
        # 이번 TXOP의 추첨 limit은 여기서 수명이 끝난다 (다음 TXOP에서 재추첨).
        self._txop_limit_drawn = None

        if via_pedca or self.pedca.contending:
            # D2.0 §37.2.2 ¶5: P-EDCA contention에서 얻은 TXOP이 끝나면
            # EDCAF[AC_VO] 파라미터를 dot11EDCATable 값으로 되돌리고
            # 나머지 EDCAF의 동작을 재개한다.
            self._exit_short_contention(now, restore_backoff=not success)
        if success and edcaf.qsrc == 0:
            # QSRC[AC_VO]가 0이 되면 PSRC도 0 (§37.2.2 ¶1)
            if ac == "VO":
                self.pedca.psrc = 0

    # ==================================================================
    # P-EDCA (IEEE P802.11bn/D2.0 §37.2.2)
    # ==================================================================
    def _pedca_conditions_met(self, now: int) -> bool:
        """P-EDCA contention 개시 조건 (§37.2.2 ¶1)."""
        cfg = self.pedca_params
        if not self.pedca_enabled:
            return False
        vo = self.edcafs["VO"]
        if not vo.has_frame():
            return False
        if self.txop is not None:  # TXOP holder가 아니어야 한다
            return False
        if self.edcafs["VO"].aifsn == 0:
            return False
        if cfg.require_qsrc_gate and vo.qsrc < cfg.qsrc_threshold:
            return False
        if cfg.enforce_psrc_limit and self.pedca.psrc >= cfg.psrc_threshold:
            return False
        if now < self.pedca.suppressed_until:
            return False
        return True

    def _pedca_aifsn_effective(self) -> int:
        """DS-CTS 전송 슬롯(P-EDCA 슬롯 경계)의 AIFSN = 2 + DSr (D2.0/D2.1 §37.2.2 ¶2).

        ¶2는 P-EDCA 슬롯 경계의 AIFSN[AC_VO]를 **2+DSr로 고정**한다. P-EDCA Operation
        Parameters의 AIFSN(`pedca_params.aifsn`)은 여기 쓰지 않는다 — ¶3대로 DS-CTS **이후**
        short contention의 EDCAF[AC_VO]에만 들어간다(`_enter_short_contention`).

        호환 플래그 `legacy_ds_slot_aifsn=True`면 BUG-17 이전 동작("AGILE 확장", 두 논문의
        모델)대로 base 2 대신 `pedca_params.aifsn`을 쓴다. AGILE LOW에서 `apply_agile_mode`가
        켠다 — P-EDCA AIFSN 3을 DS-CTS 슬롯에도 쓰는 AGILE 논문 재현이 비트 그대로 남는다.
        P-EDCA AIFSN이 2이면 두 갈래가 같은 값이다(기본 설정의 지문이 그대로인 이유).

        연구 확장 `dsr_min < 0`(결정 33)이면 `ds_slot`이 음수일 수 있다 — `dsr_min=-1`이면
        2 + (−1) = 1, 즉 AIFS = aSlotTime + aSIFSTime(PIFS 간격)이다. 이 값을 그대로 슬롯 경계
        판정(`MediumView.is_slot_boundary`)에 넣으며, 1 미만은 `PedcaConfig.dsr_min_errors`가 막는다.
        """
        p = self.pedca_params
        base = p.aifsn if p.legacy_ds_slot_aifsn else PEDCA_DS_SLOT_AIFSN
        if self.pedca.ds_slot is None:
            return base
        return base + self.pedca.ds_slot

    def _choose_ds_slot(self) -> None:
        """이번 P-EDCA 시도의 DSr를 뽑는다 (§37.2.2 ¶2: DSr ~ U[0, CWds]).

        표준 경로(`dsr_min == 0`)는 이 확장이 생기기 전 코드 그대로다 — CWds 0 또는 랜덤화
        off면 난수를 뽑지 않는다. 연구 확장 `dsr_min ≠ 0`(결정 33)이면 U[dsr_min, CWds]에서
        뽑는다(`dsr_min=-1, cwds=0` → {−1, 0}). 그 갈래는 기본 설정에서 도달하지 않는다.
        """
        cfg = self.pedca_params
        if cfg.dsr_min != 0:
            self._choose_extended_ds_slot(cfg)
            return
        if not cfg.randomize_ds_slot or cfg.cwds == 0:
            self.pedca.ds_slot = 0
        else:
            self.pedca.ds_slot = self.rng.randint(0, cfg.cwds)

    def _choose_extended_ds_slot(self, cfg) -> None:
        """연구 확장 DSr ~ U[dsr_min, CWds] (표준 밖, `PedcaConfig.dsr_min`).

        모순 검사(`dsr_min_errors`)를 **추첨마다** 다시 한다. 설정 생성(`SimConfig.validate` 경로),
        `Simulator.apply_params`·`apply_agile_mode(LOW)`는 적용 전에 막지만, 생성 뒤 필드를 직접
        대입하는 경로(`experiments/oracle_grid.py::inject_pedca` 같은 주입)는 아무도 보지 않기
        때문이다. 그때 조용히 엉뚱한 슬롯에 보내지 않고 멈춘다. 이 갈래에서만 돈다.
        """
        errors = cfg.dsr_min_errors()
        if errors:
            raise ValueError(
                f"STA {self.id}: DS-CTS 슬롯 연구 확장(dsr_min)이 성립하지 않음:\n  - "
                + "\n  - ".join(errors)
            )
        self.pedca.ds_slot = self.rng.randint(cfg.dsr_min, cfg.cwds)

    def _transmit_ds_cts(self, now: int, channel: Channel) -> Frame:
        cfg = self.pedca_params
        ds = Frame(
            kind=FrameKind.DS_CTS,
            tx=self.id,
            rx=BROADCAST,
            start_time=now,
            end_time=now + cfg.ds_cts_time,
            duration=cfg.ds_duration,
            ta_present=False,
            # D2.0 §37.2.2 ¶2: 6 Mb/s non-HT / non-HT duplicate 고정.
            # 따라서 TXOP_DURATION이 없고, FCS가 깨지면 EIFS 대상이며
            # Duration 필드가 보호하던 81us를 통째로 잃는다.
            ppdu_format=PpduFormat.NON_HT,
            txop_duration_present=False,
        )
        self._emit(ds, channel)
        self.pedca.psrc += 1
        self.pedca.ds_transmitted += 1
        if cfg.icr_mode in (IcrMode.PEDCA_FIRST_TIMER, IcrMode.EDCAF_FIRST_TIMER):
            self.pedca.suppressed_until = now + cfg.ds_suppression_timer
        self._enter_short_contention(now, ds.end_time)
        return ds

    def _enter_short_contention(self, now: int, ds_end: int) -> None:
        """DS-CTS 종료 직후 short contention 진입 (§37.2.2 ¶2, ¶3)."""
        vo = self.edcafs["VO"]
        if self.pedca.saved_edca is None:
            self.pedca.saved_edca = (vo.aifsn, vo.cwmin, vo.cwmax)

        p = self.pedca_params
        # ¶3: P-EDCA AIFSN/CWmin/CWmax로 EDCAF[AC_VO]를 초기화한다. P-EDCA AIFSN이 쓰이는
        # 곳은 (호환 플래그를 빼면) 여기뿐이다 — DS-CTS 슬롯은 2+DSr 고정(`_pedca_aifsn_effective`).
        vo.aifsn, vo.cwmin, vo.cwmax = p.aifsn, p.cwmin, p.cwmax
        vo.cw = vo.cwmin
        vo.invoke_backoff()

        # AC_VO 이외 EDCAF는 정지 (백오프/CW/QSRC 보존)
        for ac in ("VI", "BE", "BK"):
            self.edcafs[ac].suspended = True

        self.pedca.contending = True
        self.pedca.contention_active_since = ds_end
        # short contention의 IFS 기준점은 DS-CTS 종료 시점.
        # DS-CTS는 정상 송수신되었으므로 EIFS 대상이 아니다.
        self.medium.idle_since = ds_end
        self.medium.use_eifs = False
        self.medium.last_rx_error = False

    def _exit_short_contention(self, now: int, restore_backoff: bool = True) -> None:
        """short contention 종료 및 EDCAF 복원 (§37.2.2 ¶5, ¶6)."""
        if not self.pedca.contending and self.pedca.saved_edca is None:
            return
        vo = self.edcafs["VO"]
        if self.pedca.saved_edca is not None:
            vo.aifsn, vo.cwmin, vo.cwmax = self.pedca.saved_edca
            self.pedca.saved_edca = None

        psrc_exhausted = self.pedca.psrc >= self.pedca_params.psrc_threshold
        if psrc_exhausted:
            # §37.2.2 ¶6: CW를 2^QSRC * (CWmin+1) - 1 로 두고 백오프
            vo.cw = min(vo.cwmax, 2 ** vo.qsrc * (vo.cwmin + 1) - 1)
        else:
            vo.cw = max(vo.cwmin, min(vo.cw, vo.cwmax))
        if restore_backoff or vo.backoff is None:
            vo.invoke_backoff()

        for ac in ("VI", "BE", "BK"):
            self.edcafs[ac].suspended = False

        self.pedca.contending = False
        self.pedca.ds_slot = None

    # ==================================================================
    # 채널 접근 (슬롯 경계 처리)
    # ==================================================================
    def _channel_access(self, now: int, channel: Channel) -> None:
        if self.txop is not None:
            return
        if self._self_transmitting(now):
            return

        # ---- MSDU lifetime 만료 폐기 (§10.23.2.12.1 ¶2) ----
        # 기본 설정에서 _lifetime_acs는 빈 튜플이므로 여기서 끝난다 (난수 소비 없음).
        #
        # **이 블록은 TXOP 진행 중에 돌면 안 된다.** 전송 중인 head를 pop하면 그
        # TXOP이 끝날 때 `_complete_txop -> on_failure`가 큐에 남은 **다음** 프레임의
        # retry count를 대신 올린다 (on_failure는 head가 그 TXOP의 프레임이라는
        # 전제로 두 카운터를 동기시킨다). 그 보호는 **이 함수 첫 줄의
        # `if self.txop is not None: return`이 전담한다** — 여기에 같은 조건을 한 번
        # 더 걸어 두었었지만 도달 자체가 불가능해서 검증할 수 없는 죽은 가드였다.
        # 즉 이 블록을 그 이른 반환보다 위로 옮기면 조용히 깨진다.
        # (tests/test_lifetime.py::test_expiry_is_deferred_until_the_txop_ends)
        #
        # 매체 busy 여부와 무관하게 검사한다 — 타이머는 매체 상태와 관계없이 간다.
        #
        # NOTE: lifetime을 켜면 표준이 상정하지 않은 상태가 하나 생긴다 — P-EDCA
        # short contention 중에 AC_VO 큐가 **비는** 것이다. 그 처리는 바로 아래
        # 'short contention 종료 판정'에 있다.
        #
        # 원소 하나(1144r1 VO STA의 ('VO',))면 루프 없이 부른다 — PyPy JIT에서 1원소 안쪽 루프의
        # 진입·이탈 비용을 피하는 미세 최적화(traffic.py `step`의 full buffer 분기와 같은 이유).
        # 같은 함수를 같은 인자로 한 번 부르므로 동작은 같다.
        lifetime_acs = self._lifetime_acs
        if len(lifetime_acs) == 1:
            self.edcafs[lifetime_acs[0]].expire_lifetime(now)
        elif lifetime_acs:
            for ac in lifetime_acs:
                self.edcafs[ac].expire_lifetime(now)

        t = self.cfg.timing
        medium_busy = self.medium.busy

        # short contention 종료 판정 (§37.2.2 ¶6):
        # DS-CTS 이후 매체가 busy가 되면 P-EDCA contention은 끝난다.
        if self.pedca.contending and medium_busy and now > self.pedca.contention_active_since:
            self._exit_short_contention(now)
            return

        # short contention 중에 AC_VO 큐가 **빈** 경우. ¶5/¶6이 규정하는 종료 사유는
        # "TXOP 획득 후 종료"와 위의 "매체 busy" 둘뿐이다 — 표준 아래에서 AC_VO 큐가
        # 비는 경로가 성공적 TXOP뿐이라 그것으로 충분했기 때문이다. MSDU lifetime
        # 폐기(§10.23.2.12.1 ¶2)가 세 번째 경로를 만든다.
        #
        # **여기서 끝내지 않으면 STA가 영구히 멈춘다.** contending 동안 AC_VO 이외
        # EDCAF는 suspended이고(¶2), 아래 P-EDCA 슬롯 경계 처리는 `not contending`
        # 조건 아래에 있어 다시 돌지 않으며, AC_VO 큐가 비었으니 후보도 없다. 즉 이
        # STA는 아무것도 전송하지 않고, 그래서 매체가 busy가 되지 않아 위 ¶6 조건도
        # 영원히 성립하지 않는다. AC_VO에 새 도착이 있으면 풀리지만, 도착이 끊긴
        # 플로우에서는 풀리지 않는다
        # (tests/test_lifetime.py::test_lifetime_does_not_freeze_a_pedca_sta_on_an_idle_medium).
        #
        # 기본 설정에서는 도달할 수 없는 상태다 — 큐를 비우는 경로가 전송 성공과
        # 재시도 한도 폐기뿐이고, 둘 다 `_complete_txop`을 거쳐 거기서 이미
        # `_exit_short_contention`을 부르기 때문이다. 따라서 지문은 그대로다.
        if self.pedca.contending and not self.edcafs["VO"].has_frame():
            self._exit_short_contention(now)
            return

        if medium_busy:
            return

        # ---- 각 EDCAF의 슬롯 경계 처리 ----
        candidates: list[str] = []
        for ac in AC_LIST:
            edcaf = self.edcafs[ac]
            if edcaf.suspended or not edcaf.queue:
                continue
            ifs = edcaf.ifs(t, self.medium.use_eifs)
            idle = self.medium.idle_elapsed(now)
            edcaf.ensure_backoff(medium_idle_long_enough=idle >= ifs)
            if not self.medium.is_slot_boundary(now, ifs, t.slot_time):
                continue
            if edcaf.backoff is None:
                continue
            if edcaf.backoff == 0:
                candidates.append(ac)
            else:
                edcaf.decrement()

        # ---- P-EDCA 슬롯 경계 처리 ----
        pedca_ready = False
        if self.pedca_enabled and not self.pedca.contending:
            if self._pedca_conditions_met(now):
                if self.pedca.ds_slot is None:
                    self._choose_ds_slot()
                aifsn_eff = self._pedca_aifsn_effective()
                pedca_ifs = aifsn_eff * t.slot_time + t.sifs_time
                if self.medium.use_eifs:
                    # EIFS − DIFS = aSIFSTime + AckTxTime(최저 필수 전송률, §10.3.7 식 (10-7))
                    pedca_ifs += t.eifs_minus_difs()
                if self.medium.is_slot_boundary(now, pedca_ifs, t.slot_time):
                    pedca_ready = True
            else:
                self.pedca.ds_slot = None

        if not candidates and not pedca_ready:
            return

        winner = self._resolve_internal_collision(now, candidates, pedca_ready)
        if winner == "PEDCA":
            self._transmit_ds_cts(now, channel)
        elif winner is not None:
            self._start_txop(now, winner, channel, via_pedca=self.pedca.contending)

    def _resolve_internal_collision(
        self, now: int, candidates: list[str], pedca_ready: bool
    ) -> str | None:
        """내부 충돌 해소.

        표준 동작 (D2.0 §37.2.2 ¶2): DS-CTS를 보내기로 한 P-EDCA STA에서
        백오프 0인 EDCAF가 있으면, 그 EDCAF는 전송하지 않고 백오프를 재개시한다.
        -> P-EDCA 우선 (= IcrMode.PEDCA_FIRST).

        IcrMode 1/3 (GLOBECOM 논문 fairness 모드)에서는 EDCAF가 우선하고,
        P-EDCAF는 retry 카운터 증가 없이 양보한다.
        """
        mode = self.pedca_params.icr_mode
        losers: list[str] = []

        if pedca_ready and candidates:
            if mode in (IcrMode.PEDCA_FIRST, IcrMode.PEDCA_FIRST_TIMER):
                # P-EDCAF가 이긴 경우, 양보한 EDCAF는 QSRC 증가 없이 백오프만 재개시.
                for ac in candidates:
                    self.edcafs[ac].defer_without_penalty()
                return "PEDCA"
            else:
                # EDCAF 우선: 그중 최고 우선순위 AC가 이긴다.
                winner = max(candidates, key=lambda ac: AC_PRIORITY[ac])
                losers = [ac for ac in candidates if ac != winner]
                # P-EDCAF는 PSRC/QSRC 증가 없이 이번 시도를 포기한다.
                self.pedca.ds_slot = None
        elif pedca_ready:
            winner = "PEDCA"
        elif len(candidates) == 1:
            winner = candidates[0]
        else:
            winner = max(candidates, key=lambda ac: AC_PRIORITY[ac])
            losers = [ac for ac in candidates if ac != winner]

        # 내부 충돌에서 진 EDCAF는 전송 실패로 취급 (802.11-2020 10.23.2.4)
        for ac in losers:
            self.edcafs[ac].on_failure(now, internal=True)
        return winner

    # ==================================================================
    # 메인 업데이트
    # ==================================================================
    def update(self, now: int, channel: Channel) -> None:
        # NAV는 절대 시각이므로 별도 감산이 필요 없다.
        #
        # 이 함수는 (시뮬레이션 길이 × STA 수) 만큼 호출된다 — 200 ms · 10 STA에
        # 2,200만 번이다. 그래서 빈 호출로 끝나는 하위 함수의 가드를 여기로 올렸다.
        # 동작은 동일하다.
        self._receive(now, channel)
        if self._scheduled_responses:
            self._flush_scheduled_responses(now, channel)
        busy = (
            now < self._tx_busy_until
            or now < self.nav_until
            or self._phy_busy(now, channel)
        )
        self.medium.update(now, busy)
        if self.txop is not None:
            # _service_txop이 TXOP을 끝낼 수 있으므로 _channel_access는
            # else가 아니라 순차로 두어야 한다 (자체 가드가 있다).
            self._service_txop(now, channel)
        self._channel_access(now, channel)


class StableReceiveSTA(STA):
    """전원 가청 ideal에서 단일 프레임의 수신 상태가 같은 연속 틱을 생략한다."""

    _rx_until: int = 0
    _rx_channel: Channel | None = None
    _rx_transmissions: int = -1

    def _receive(self, now: int, channel: Channel) -> None:
        if (now < self._rx_until and self._rx_channel is channel
                and self._rx_transmissions == channel.transmission_count):
            return

        super()._receive(now, channel)
        self._rx_until = now
        # 아직 시작되지 않은 예약 프레임이 매체에 있어도 안전하도록, 등록된
        # 프레임 자체가 하나일 때만 쓴다. 다른 송신(자기 송신 포함)은 즉시 무효화한다.
        if len(channel) != 1:
            return
        active = channel.active_frames(now)
        if not active:
            return
        frame = active[0]
        pending = self._pending_rx
        if not pending:
            until = frame.start_time + self._rx_start_delay(frame)
            if until <= now:
                return
            until = min(until, frame.end_time)
        elif len(pending) == 1 and now >= self._tx_busy_until:
            reception = pending.get(frame.identity)
            if reception is None or reception.frame is not frame or not reception.heard:
                return
            until = frame.end_time
        else:
            return
        self._rx_until = until
        self._rx_channel = channel
        self._rx_transmissions = channel.transmission_count
