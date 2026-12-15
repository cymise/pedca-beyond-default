"""메인 시뮬레이터.

legacy 대비:
  - 전역 변수 대신 SimConfig를 주입한다.
  - seed를 받아 재현 가능한 난수를 쓴다 (legacy는 random 모듈 전역 상태 사용).
  - 난수를 용도별 독립 스트림으로 분리한다 (rng.py). 단일 스트림이면
    P-EDCA를 켜고 끄는 것만으로 트래픽 도착 시각이 갈라져서, '같은 seed'로
    비교한 두 조건이 실제로는 서로 다른 트래픽을 받게 된다.
  - run_until()로 부분 실행이 가능해서, 강화학습/LLM 에이전트가
    관측 윈도우 단위로 시뮬레이터를 진행시킬 수 있다.
"""

from __future__ import annotations

import math
import random
from dataclasses import fields as dataclass_fields, replace
from typing import TYPE_CHECKING

from .channel import Channel
from .config import AC_LIST, BSS_ID_STRIDE, AgileMode, PhyModel, SimConfig
from .event_clock import next_mac_tick
from .metrics import RunResult, StaStats
from .phy import data_ppdu_model
from .rng import RngStreams
from .trace import Trace
from .sta import STA, StableReceiveSTA
from .config import normalize_activity_windows
from .traffic import ActivityGate, ArrivalSchedule, TrafficGenerator

if TYPE_CHECKING:  # 순환 import 방지 — agent 패키지는 simulator를 import 한다.
    from .agent.types import ParamAction


#: IDEAL 모델에서 '들린다'를 나타내는 수신 전력. CCA-PD(-76 dBm)보다 충분히 크다.
_IDEAL_RX_DBM = 0.0


def _detached_copy(config):
    """설정 dataclass의 **깊은** 사본. 안에 든 dict까지 새로 뜬다.

    `dataclasses.replace()`만 쓰면 dict 필드가 **같은 객체 그대로** 넘어간다.
    EdcaConfig의 aifsn/cwmin/cwmax/txop_limit/msdu_lifetime_us가 전부 dict이므로,
    그대로 두면 사본을 만든 뒤 `bss.edca.aifsn["VO"] = 4` 를 해도 원본이 함께
    바뀐다 — copy-on-write를 했다고 믿는 순간 오염이 조용히 일어난다.
    """
    tables = {
        f.name: dict(getattr(config, f.name))
        for f in dataclass_fields(config)
        if isinstance(getattr(config, f.name), dict)
    }
    return replace(config, **tables)


def _touches_ds_slot_extension(action: "ParamAction") -> bool:
    """이 행동이 연구 확장 `dsr_min`의 쌍 조건(dsr_min ≤ CWds 등)에 관여하는 필드를 건드리는가.

    `apply_params`가 적용 전에 결과 설정을 판정할지 정한다. 키·타입은 이미 검사된 뒤다.
    """
    return "dsr_min" in action.pedca or "cwds" in action.pedca


class Simulator:
    def __init__(self, config: SimConfig) -> None:
        self.cfg = config
        # 용도별 독립 난수 스트림 (rng.py). 단일 스트림이었을 때는
        # P-EDCA를 켜고 끄는 것만으로 트래픽 도착 시각이 갈라졌다.
        self.streams = RngStreams(config.seed)
        # 축약형 설정은 여기서 확정한다 (config.resolve_bss 주석 참조).
        self.bss = config.resolve_bss()
        # 프레임 타임라인 기록 (trace.py). 기본은 꺼져 있고, 켜도 동작은 안 바뀐다.
        tcfg = config.trace
        self.trace = (
            Trace(max_frames=tcfg.max_frames) if tcfg.enabled() else None
        )
        self.channel = Channel(trace=self.trace if tcfg.frames else None)
        self.clock = 0
        self.traffic = TrafficGenerator(self.streams)
        # 매 틱 조회되므로 미리 잡아둔다.
        self._order_rng = self.streams.order

        # 활성 구간을 **여기서도** 정규형으로 만든다 (적대적 검증 A1·A2). 생성 뒤에

        # `bss.activity_windows = ...`로 대입한 값은 BssConfig.__post_init__을 거치지 않아

        # 검사·병합이 빠진 날 값이고, PedcaEnv.reset()은 replace()로 다시 정규화하므로

        # 그대로 두면 하네스 P0 ≠ Simulator.run()이 조용히 갈라진다. 정규형에 멱등이고

        # None 경로에는 비용이 없다. STA가 구간을 읽기 전(_build_stations 전)에 한다.

        for b in self.bss:

            b.activity_windows = normalize_activity_windows(

                b.activity_windows, b.num_sta, b.bss_id

            )

        self.stations: list[STA] = []

        self._fast_topology = (
            len(self.bss) == 1 and config.phy_model is PhyModel.IDEAL and config.num_hidden == 0
        )
        self._jump_mac = config.jump_mac_events and self._fast_topology
        self.skipped_mac_ticks = 0
        self._build_stations()
        self._arrival_schedule = (
            ArrivalSchedule(self.traffic, self.stations)
            if (config.schedule_traffic or self._jump_mac) and self._fast_topology else None
        )
        # STA 처리 순서 리스트. **인스턴스 상태**여야 한다 (run_until의 지역변수가
        # 아니라). 지역변수면 run_until을 부를 때마다 리스트가 원래 순서로 되돌아가고,
        # 셔플은 '지금 순서'에 적용되는 치환이므로 같은 난수열이라도 결과 순서가
        # 갈라진다 — 그러면 `run_until(300k)` 한 번과 `run_until(150k)`+
        # `run_until(300k)` 두 번이 다른 실행이 된다. 관측 윈도우 단위로 끊어 도는
        # 에이전트 경로(agent/env.py)가 곧 청킹이므로, 그 비불변은 "윈도우를 몇 개로
        # 쪼갰는가"가 결과에 섞여 들어간다는 뜻이었다.
        self._order = list(self.stations)
        # 트래픽 활성 구간 (`BssConfig.activity_windows`, traffic.py `ActivityGate`).
        # **구간이 하나도 없으면 None**이고 `run_until`은 기존과 같은 대상 목록 하나로 돈다.
        # 게이트는 STA 목록(구간·역할·다운링크 AP)을 보므로 STA를 다 만든 뒤에 만든다.
        self._activity = ActivityGate.for_stations(self.stations, self.traffic)
        if config.trace.receptions:
            for sta in self.stations:
                sta.trace = self.trace
        self.topology = self._build_topology()
        if self.topology is None:
            self._configure_hidden_nodes(config.num_hidden)
        self._apply_sensing()

    # ------------------------------------------------------------------
    def _build_stations(self) -> None:
        """BSS마다 AP 1대 + STA N대. 노드 id는 BSS 단위로 블록 할당한다.

        `node_id = bss_id * BSS_ID_STRIDE + local` (local 0 = AP). 순차 할당을 쓰면
        한 BSS의 STA 수를 바꿀 때 다른 BSS의 id가 전부 밀리고, RngStreams가 STA id로
        키를 잡으므로 다른 BSS의 난수열이 통째로 바뀐다 (BUG-12와 같은 결합).

        BSS가 1개이고 기본 stride면 AP=0, STA=1..N으로 기존 번호와 동일하다.
        """
        cfg = self.cfg
        station_type = StableReceiveSTA if self._fast_topology and cfg.skip_stable_rx else STA
        for bss in self.bss:
            self.stations.append(
                # `ap_edca`가 있으면 AP의 EDCA 파라미터 뷰가 **그 객체**다
                # (1144r1의 AP CW 15/63, §10.2 결정 8). None이면 종전대로 bss.edca다.
                station_type(
                    bss.ap_id, cfg, self.streams, bss, is_ap=True,
                    edca_view=bss.ap_edca,
                )
            )
            # VO 멤버십은 `BssConfig.vo_station_ids()`가 정의한다 — 다운링크 목적지를
            # 유도하는 쪽과 같은 함수를 봐야 둘이 갈라지지 않는다 (config.py 참조).
            vo_ids = frozenset(bss.vo_station_ids())
            for local, sta_id in enumerate(bss.station_ids(), start=1):
                self.stations.append(
                    station_type(
                        sta_id, cfg, self.streams, bss,
                        pedca_enabled=local <= bss.num_pedca,
                        vo_enabled=sta_id in vo_ids,
                    )
                )

    # ------------------------------------------------------------------
    # 센싱
    # ------------------------------------------------------------------
    def _build_topology(self):
        """phy_model이 IDEAL이면 None. 그 외에는 좌표에서 수신전력 행렬을 만든다."""
        cfg = self.cfg
        if cfg.phy_model is PhyModel.IDEAL:
            return None
        if cfg.num_hidden:
            raise ValueError(
                f"phy_model={cfg.phy_model.value} 에서는 히든 노드가 배치에서 "
                "**유도**되므로 num_hidden으로 수동 지정할 수 없다. "
                "히든 노드를 만들려면 AP 간격이나 셀 반경을 키울 것 "
                "(docs/DESIGN-phy-topology.md 1.0.3절)."
            )

        from .placement import BssSpec, GridSites, SingleSite, UniformDisk, build_nodes
        from .topology import (
            TGAX_AP_TX_POWER_DBM,
            TGAX_STA_TX_POWER_DBM,
            TGaxEnterprise,
            Topology,
        )

        tcfg = cfg.topology
        specs = [
            BssSpec(
                num_sta=b.num_sta,
                placement=b.placement or UniformDisk(),
                ap_tx_power_dbm=(
                    TGAX_AP_TX_POWER_DBM if b.ap_tx_power_dbm is None
                    else b.ap_tx_power_dbm
                ),
                sta_tx_power_dbm=(
                    TGAX_STA_TX_POWER_DBM if b.sta_tx_power_dbm is None
                    else b.sta_tx_power_dbm
                ),
            )
            for b in self.bss
        ]
        layout = tcfg.site_layout
        if layout is None:
            # 하나면 단일 사이트, 여러 개면 가능한 한 정사각에 가까운 격자.
            layout = SingleSite() if len(specs) == 1 else GridSites(
                columns=math.ceil(math.sqrt(len(specs)))
            )
        nodes = build_nodes(
            specs, layout, streams=self.streams, id_stride=BSS_ID_STRIDE
        )
        topo = Topology(
            nodes, tcfg.path_loss or TGaxEnterprise(), freq_ghz=tcfg.freq_ghz,
            shadowing_sigma_db=tcfg.shadowing_sigma_db,
            shadowing_rng=self.streams.shadowing,
        )
        expected = {s.id for s in self.stations}
        if {n.node_id for n in nodes} != expected:
            raise AssertionError("배치 노드 id가 STA id와 일치하지 않는다")
        return topo

    def _apply_sensing(self) -> None:
        """각 STA에 '송신자 -> 수신 전력' 표를 채운다.

        IDEAL과 SIMPLE의 차이는 **이 표를 무엇으로 채우느냐**뿐이고,
        STA 쪽 판정 코드(`_phy_busy`, `_receive`)는 하나다.
        표에 없는 송신자는 '전혀 들리지 않음'으로 취급된다.
        """
        if self.topology is None:
            # IDEAL: 전원 상호 가청. hidden_nodes만 표에서 빠진다.
            for sta in self.stations:
                sta.rx_power = {
                    o.id: _IDEAL_RX_DBM
                    for o in self.stations
                    if o.id != sta.id and o.id not in sta.hidden_nodes
                }
        else:
            for sta in self.stations:
                sta.rx_power = {
                    o.id: self.topology.rx_power_dbm(o.id, sta.id)
                    for o in self.stations
                    if o.id != sta.id
                }

    def _configure_hidden_nodes(self, num_hidden: int) -> None:
        """AP를 제외한 STA들이 각각 num_hidden개의 히든 노드를 갖도록 대칭 설정."""
        peers = [s for s in self.stations if not s.is_ap]
        degree = min(num_hidden, len(peers) - 1) if len(peers) > 1 else 0
        if degree <= 0:
            return
        guard = 0
        while any(len(s.hidden_nodes) < degree for s in peers):
            guard += 1
            if guard > 10_000:  # legacy는 여기서 무한 루프가 가능했다
                break
            available = [s for s in peers if len(s.hidden_nodes) < degree]
            if len(available) < 2:
                break
            a, b = self.streams.topology.sample(available, 2)
            if b.id in a.hidden_nodes:
                continue
            a.hidden_nodes.add(b.id)
            b.hidden_nodes.add(a.id)

    # ------------------------------------------------------------------
    @property
    def non_ap_stations(self) -> list[STA]:
        return [s for s in self.stations if not s.is_ap]

    def run_until(self, deadline: int) -> None:
        """clock이 deadline에 도달할 때까지 진행한다.

        **어디서 끊어 불러도 같은 실행이다.** `run_until(b)` 한 번과
        `run_until(a)` + `run_until(b)` (a < b) 두 번의 궤적이 완전히 같다.
        그 조건이 `self._order`가 인스턴스 상태라는 것이다 (`__init__` 주석 참조).
        """
        deadline = min(deadline, self.cfg.sim_time)
        # 순서 셔플의 **펼친 형태** (미세 최적화, 지문 유지). 표준 라이브러리의
        # `random.Random.shuffle`은 `for i in reversed(range(1, n)): j = self._randbelow(i + 1);
        # x[i], x[j] = x[j], x[i]`이고, `random.Random`의 `_randbelow`는 `_randbelow_with_getrandbits`
        # (`k = n.bit_length(); r = getrandbits(k); r >= n이면 다시 뽑기`)다 — CPython 3.10(`shuffle(x, random=None)`의
        # `random=None` 분기)·3.11–3.14·PyPy 3.12에서 동작이 같다(3.14는 `self.getrandbits`를 매번 찾지만 같은 호출 열;
        # 독립 검토가 3.9·3.11·3.13·3.14·PyPy 3.12에서 길이 0–79 × seed 40 차분 시험으로 확인). 아래는 그 두 함수를 펼치고 (i, i + 1, 비트 수)를
        # 미리 계산해 둔 것이라 같은 getrandbits 호출을 같은 순서·같은 인자로 하고 같은 치환을 만든다.
        # 스트림이 정확히 `random.Random`이 아니면(하위 클래스는 `_randbelow`를 바꿀 수 있다) 표준
        # `shuffle`을 부른다. STA 목록은 실행 중에 바뀌지 않으므로(`_build_stations`는 __init__에서만)
        # 계획은 호출마다 한 번 만든다.
        order_rng = self._order_rng
        shuffle_plan = None
        if type(order_rng) is random.Random:
            shuffle_plan = tuple(
                (i, i + 1, (i + 1).bit_length()) for i in reversed(range(1, len(self._order)))
            )
            getrandbits = order_rng.getrandbits

        order = self._order

        def shuffle_order() -> None:
            if shuffle_plan is None:
                order_rng.shuffle(order)
            else:
                for i, n, k in shuffle_plan:
                    j = getrandbits(k)
                    while j >= n:
                        j = getrandbits(k)
                    order[i], order[j] = order[j], order[i]

        # 사용자 정의 셔플은 부작용이 있을 수 있어 원래 틱 순서로 실행한다.
        jump = self._jump_mac and shuffle_plan is not None
        while self.clock < deadline:
            # 트래픽 도착 대상 = non-AP 전원 + **다운링크가 설정된 BSS의 AP**.
            # 다운링크가 없으면(기본) 목록이 `non_ap_stations`와 원소·순서까지 같다.
            # 매 틱이 아니라 segment당 한 번 만든다 — 실행 중에 STA 목록이 바뀌는 일은
            # 없고(`_build_stations`는 __init__에서만 돈다), 틱마다 리스트를 새로 만들 이유도
            # 없다. 순서는 결과에 영향이 없다: `traffic.step`은 그 STA의 큐와 그 STA(또는
            # 목적지) 전용 난수 스트림만 건드린다.
            #
            # **segment**: 활성 구간이 없으면(기본) segment는 deadline까지 하나이고 대상
            # 목록도 위 그대로다 — 안쪽 루프가 곧 기존 루프다. 활성 구간이 있으면
            # `ActivityGate`가 다음 구간 경계에서 끊고 그 사이의 대상(비활성 STA 제외)을
            # 정한다(traffic.py 모듈 독스트링 "활성 구간"). 틱 루프에는 검사가 없다.
            if self._activity is None:
                targets = [
                    s for s in self.stations
                    if not s.is_ap or s.bss.has_downlink_traffic()
                ]
                stop = deadline
            else:
                targets, stop = self._activity.segment(self.clock, deadline)
            schedule = self._arrival_schedule
            if schedule is not None:
                schedule.begin(targets, self.clock, stop)
            while self.clock < stop:
                now = self.clock
                if schedule is None:
                    for sta in targets:
                        self.traffic.step(sta, now)
                elif now >= schedule.next_time or schedule.refill:
                    schedule.step(now)
                # STA 처리 순서에 따른 편향을 없애기 위해 매 틱 섞는다.
                # 전용 스트림을 쓴다 — 이 셔플이 백오프/트래픽 난수를 밀면 안 된다.
                shuffle_order()
                if jump:
                    tx_before = self.channel.transmission_count
                for sta in order:
                    sta.update(now, self.channel)
                self.channel.prune(now)
                wake = now + 1
                if jump and not schedule.refill and self.channel.transmission_count == tx_before:
                    # 같은 틱에 새 송신을 못 본 단말은 다음 틱에 반드시 처리한다.
                    wake = next_mac_tick(self.stations, self.channel, now, schedule.next_time)
                    for _ in range(now + 1, wake):
                        shuffle_order()
                    self.skipped_mac_ticks += wake - now - 1
                self.clock = wake

    def run(self) -> RunResult:
        self.run_until(self.cfg.sim_time)
        return self.collect()

    # ------------------------------------------------------------------
    def apply_agile_mode(self, mode: AgileMode) -> None:
        """런타임에 AGILE 모드를 바꾼다 (에이전트 액션 적용 지점).

        AIFSN만 바꾸며, 진행 중인 백오프 카운터는 건드리지 않는다.
        (표준상 AIFSN 변경은 다음 슬롯 경계 계산부터 적용된다.)
        P-EDCA AIFSN에 딸린 DS-CTS 슬롯 호환 플래그(`legacy_ds_slot_aifsn`, BUG-17)도
        두 `apply_agile_mode()`가 함께 정한다 — LOW에서 켜지고 OFF/HIGH로 돌아오면 꺼진다.
        P-EDCA 파라미터는 STA가 `pedca_params`로 매번 읽으므로 따로 밀어 넣을 것이 없다
        (P-EDCA 사본을 가진 STA에는 AIFSN처럼 닿지 않는다 — 아래 우선순위 규칙).

        **`apply_params`의 푸시 헬퍼(`STA.reload_edca_params`)를 여기서 재사용하지
        않는다.** 그쪽은 cwmin/cwmax/lifetime까지 밀어 넣고 short contention 중인
        AC_VO를 특별 취급하는데, 이 함수는 AIFSN만 밀고 contention 중인 AC_VO도
        그대로 덮는다. 두 동작이 실제로 다르므로(§37.2.2 ¶2로 AC_VO의 CWmin/CWmax가
        P-EDCA 값으로 바뀌어 있는 동안 무엇을 덮느냐가 갈린다), 재사용하면 AGILE-Q
        재현 경로의 지문이 바뀐다. 이 함수는 발표된 결과의 기준선이므로 그대로 둔다.

        AIFSN을 읽는 곳이 `sta.bss.edca`가 아니라 `sta.edca_params`인 것은 AS-2의
        우선순위 규칙("STA 사본이 있으면 STA가 이긴다") 때문이다. 사본을 가진 STA가
        없으면 두 표현은 **같은 객체**라 AGILE-Q 재현 경로의 지문은 그대로다.

        LOW는 연구 확장 `dsr_min ≠ 0`(결정 33)인 BSS가 있으면 **아무것도 바꾸기 전에** 거부한다 —
        LOW가 켜는 호환 플래그와 그 확장은 DS-CTS 슬롯 base가 모호해 함께 쓸 수 없다
        (`PedcaConfig.dsr_min_errors`). 검사만 하고 상태를 건드리지 않으므로 기존 경로는 그대로다.

        같은 이유로, LOW로 바꾼 뒤 호환 플래그가 켜진 STA가 **음수 DSr를 뽑아 둔 채** 기다리고 있으면 그
        추첨을 지운다(`ds_slot = None` → 다음 슬롯 경계에서 LOW 규칙으로 다시 뽑는다). `dsr_min`을 0으로
        되돌려도 이미 뽑힌 DSr −1은 남으므로(다음 추첨부터 반영 규칙), 지우지 않으면 base 3 + (−1) = 2라는
        어느 모델에도 없는 슬롯이 한 번 나간다. 거부하지 않고 지우는 이유: 뽑아 둔 DSr는 설정이 아니라 창
        경계의 우연한 상태라(정책이 관측할 수 없다), 거부하면 같은 LOW 행동이 타이밍에 따라 드물게 거부된다.
        음수 DSr는 `dsr_min < 0`인 실행에서만 생기므로 기본·AGILE 실행에서는 아무것도 지우지 않는다(지문 불변).
        """
        if mode is AgileMode.LOW:
            extended = [b.bss_id for b in self.bss if b.pedca.dsr_min != 0]
            if extended:
                raise ValueError(
                    f"AGILE LOW는 dsr_min≠0(연구 확장, 결정 33)인 BSS {extended}와 함께 쓸 수 없다 — "
                    "LOW가 켜는 legacy_ds_slot_aifsn이 DS-CTS 슬롯 base를 P-EDCA AIFSN으로 바꿔 "
                    "dsr_min의 기준이 모호해진다. 먼저 ParamAction(pedca={'dsr_min': 0})으로 되돌릴 것"
                )
        self.cfg.agile_mode = mode
        self.cfg.apply_agile_mode()
        for bss in self.bss:
            bss.agile_mode = mode
            bss.apply_agile_mode()
        for sta in self.stations:
            for ac in AC_LIST:
                sta.edcafs[ac].aifsn = sta.edca_params.aifsn[ac]
            # 위 독스트링: 호환 플래그 base 위의 음수 DSr(연구 확장의 잔여 추첨)는 지운다. 기본 경로에서는
            # ds_slot이 음수일 수 없어 이 조건이 참이 되지 않는다.
            slot = sta.pedca.ds_slot
            if slot is not None and slot < 0 and sta.pedca_params.legacy_ds_slot_aifsn:
                sta.pedca.ds_slot = None

    # ------------------------------------------------------------------
    def apply_params(
        self,
        action: "ParamAction",
        bss_id: int | None = None,
        sta_id: int | None = None,
    ) -> None:
        """런타임에 EDCA/P-EDCA 파라미터를 직접 바꾼다 (파라미터화된 액션 적용 지점).

        `apply_agile_mode`가 '세 모드 중 하나'였다면 이쪽은 파라미터 자체가 행동이다.

        Args:
            action: 적용할 `ParamAction`. 빈 항목은 '그대로 둔다'는 뜻이다.
            bss_id: None이면 **전 BSS**, 값을 주면 그 BSS에만 적용한다.
            sta_id: 주면 **그 STA 하나에만** 적용한다 (행동 공간 확장 AS-2).
                `bss_id`를 함께 주면 무시하지 않고 **정합 검사**를 한다 — 두 스코프가
                어긋난 호출은 거의 항상 호출자의 착각이고, 조용히 한쪽을 버리면
                에이전트가 적용됐다고 믿는 스코프와 실제가 갈라진다.
                AP(local 0)도 지정할 수 있다 (다운링크 실험 대비).

        ## 스코프 세 가지와 그 표준 근거

        - **전 BSS / 특정 BSS** (`sta_id=None`): P-EDCA Operation Parameters
          element(D2.0 §9.4.2.360.3)가 AP가 BSS 전체에 고지하는 구조이므로 이쪽이
          표준 기본이다.
        - **특정 STA** (`sta_id=...`): 표준에는 AP가 STA별로 이 파라미터를 배포하는
          수단이 **없다.** 개별화의 상한을 재는 what-if 실험용 배선이다.
        - **하이브리드**(AP가 범위를 고지하고 STA가 그 안에서 고름)는 적용 지점이
          아니라 경계층의 문제라 여기 없다 — `agent.types.ActionBounds` 참조.

        ## 우선순위 규칙: STA 사본이 있으면 STA가 이긴다

        STA 스코프 적용은 그 STA의 파라미터 뷰를 **사본으로 갈아끼운다**. 그 뒤에
        오는 BSS 스코프 적용은 `bss.edca`/`bss.pedca` 객체를 바꾸므로, 사본을 가진
        STA에는 **반영되지 않는다.** 덮어쓰기가 아니라 분리(detach)이기 때문이다.

        이것이 의도된 규칙이다. 하이브리드 모델에서 STA의 자율 선택은 AP의 다음
        고지 하나로 조용히 지워지면 안 되고, 지워야 한다면 그것은 명시적인 행동
        (그 STA에 새 STA 스코프 액션을 주는 것)이어야 한다.

        **표준 인코딩 검사는 여기서 하지 않는다** (구조·타입 검사만 한다).
        표준 범위를 강제할지는 호출자의 정책이고, 그 스위치는 이미
        `PedcaEnv(enforce_standard_actions=...)`와 `SimConfig.strict_standard`에 있다.
        연구용으로 표준 밖 값을 일부러 넣는 경로(AGILE LOW 모드)가 이미 있으므로
        적용 지점에서 막으면 그 경로가 막힌다.

        적용 규칙 세 가지:

        1. **copy-on-write.** 대상 BSS의 설정 객체가 스코프 밖(다른 BSS나 SimConfig)과
           공유 중이면 먼저 사본으로 갈아끼운다. 축약형 설정에서는 모든 BssConfig가
           SimConfig의 edca/pedca 객체를 **공유**하므로(config.py `resolve_bss` 주석),
           이게 없으면 "BSS 1만 바꾼다"가 전 BSS 변경이 된다. SimConfig에서도 떼어
           내는 이유는 `PedcaEnv.reset()`이 `replace(base_config)`로 얕은 사본을
           만들기 때문이다 — 떼어내지 않으면 이번 에피소드의 액션이 다음 에피소드의
           출발점을 오염시킨다.
        2. **캐시 재주입.** EDCA의 aifsn/cwmin/cwmax와 msdu_lifetime_us는 Edcaf가
           들고 있는 사본이라 다시 밀어 넣어야 한다. 반면 P-EDCA 파라미터와
           txop_limit은 STA가 `self.bss`를 통해 매번 live로 읽으므로 푸시가 없다.
        3. **진행 중인 경쟁 상태는 건드리지 않는다.** 백오프 카운터도, 현재 CW도
           그대로다 (`apply_agile_mode`와 같은 원칙: 다음 추첨부터 반영). 새 CWmax가
           지금 CW보다 작아도 clamp하지 않는다 — 다음 `double_cw`/`reset_cw`에서
           자연히 새 범위로 수렴한다. 여기서 CW를 강제로 줄이면 표준에 없는
           '파라미터 변경에 의한 백오프 재추첨'이 생긴다.
        """
        # 구조·타입 검사는 항상 돈다 (오타 난 키가 조용히 무시되면 안 된다).
        action.validate(strict=False)

        if sta_id is not None:
            self._apply_params_to_sta(action, sta_id, bss_id)
            return

        targets = self._target_bss(bss_id)

        # 연구 확장 `dsr_min`(결정 33)의 쌍 조건은 **적용 결과**로 판정한다 — 대상 BSS마다 보고,
        # 하나라도 걸리면 아무것도 바꾸지 않은 채 ValueError(`ParamAction._check_ds_slot_extension`).
        # dsr_min·cwds를 건드리지 않는 행동은 검사하지 않고, 결과 dsr_min이 0이면 통과한다.
        if _touches_ds_slot_extension(action):
            for bss in targets:
                action.validate(strict=False, base_pedca=bss.pedca)

        for bss in targets:
            if action.pedca:
                self._copy_on_write(bss, "pedca", targets)
                for key, value in action.pedca.items():
                    setattr(bss.pedca, key, value)
            if any(action.edca.values()):
                self._copy_on_write(bss, "edca", targets)
                for name, table in action.edca.items():
                    getattr(bss.edca, name).update(table)

        for sta in self.stations:
            if any(sta.bss is bss for bss in targets):
                sta.reload_edca_params()

        # 멤버십은 파라미터가 아니라 '누가 P-EDCA STA인가'다 (아래 헬퍼 참조).
        # BSS 스코프에서는 **non-AP STA에만** 적용한다 — §37.2.2는 P-EDCA를 non-AP
        # STA의 기능으로 규정한다.
        if action.pedca_enabled is not None:
            for sta in self.stations:
                if not sta.is_ap and any(sta.bss is bss for bss in targets):
                    self._set_pedca_membership(sta, action.pedca_enabled)

    # ------------------------------------------------------------------
    def _apply_params_to_sta(
        self, action: "ParamAction", sta_id: int, bss_id: int | None
    ) -> None:
        """STA 하나에만 적용한다 (AS-2). 공유 뷰는 먼저 사본으로 갈아끼운다."""
        sta = next((s for s in self.stations if s.id == sta_id), None)
        if sta is None:
            raise ValueError(
                f"sta_id={sta_id} 인 STA가 없다 (있는 것: {[s.id for s in self.stations]})"
            )
        if bss_id is not None and sta.bss_id != bss_id:
            raise ValueError(
                f"sta_id={sta_id} 는 BSS {sta.bss_id} 소속인데 bss_id={bss_id} 가 함께 왔다. "
                "두 스코프가 어긋난 호출은 거부한다 — 한쪽을 조용히 버리면 "
                "에이전트가 믿는 스코프와 실제가 갈라진다."
            )
        # BSS 스코프와 같은 규칙: dsr_min 쌍 조건을 그 STA 뷰에 얹은 결과로 먼저 본다.
        if _touches_ds_slot_extension(action):
            action.validate(strict=False, base_pedca=sta.pedca_params)

        if action.pedca:
            self._detach_sta_view(sta, "pedca_params", "pedca")
            for key, value in action.pedca.items():
                setattr(sta.pedca_params, key, value)
        if any(action.edca.values()):
            self._detach_sta_view(sta, "edca_params", "edca")
            for name, table in action.edca.items():
                getattr(sta.edca_params, name).update(table)

        # BSS 스코프와 같은 처리를 **그 STA에만** 한다. 진행 중인 short contention의
        # 백업(`pedca.saved_edca`) 갱신도 여기 들어 있다 (reload_edca_params 참조).
        # pedca만 바꾼 경우에도 부르지만, 그때는 자기 뷰의 값을 그대로 다시 밀어
        # 넣는 것이라 무연산이다.
        sta.reload_edca_params()

        if action.pedca_enabled is not None:
            self._set_pedca_membership(sta, action.pedca_enabled)

    def _set_pedca_membership(self, sta: STA, enabled: bool) -> None:
        """이 STA가 P-EDCA STA인가를 런타임에 바꾼다 (AS-2의 멤버십 액션).

        **끄는 쪽이 정리 작업이다.** P-EDCA를 끄는 순간 그 STA가 short contention
        중이었다면 §37.2.2 ¶2의 상태가 그대로 남는다 — AC_VO EDCAF는 P-EDCA
        파라미터로 바뀌어 있고 나머지 EDCAF는 suspended다. 그 상태에서 P-EDCA 경로만
        꺼 버리면 `_channel_access`의 P-EDCA 블록이 `pedca_enabled` 검사에 막혀
        다시 돌지 않으므로 **아무도 그 STA를 되돌려 주지 않는다.** VI/BE/BK가 영원히
        정지한 STA가 만들어진다. 그래서 `_exit_short_contention`으로 정식 종료시킨다.
        DS 슬롯을 뽑아 놓고 전송 전인 상태(`ds_slot`)도 이번 시도의 잔여물이므로 지운다.

        **`psrc`와 `suppressed_until`은 건드리지 않는다.** 둘은 이 STA가 P-EDCA를
        얼마나 썼는지에 대한 페널티 상태다(§37.2.2 ¶1의 PSRC, ICR timer 모드의 DS
        억제). 멤버십을 껐다 켜는 것으로 초기화되면 에이전트가 토글 하나로 PSRC
        상한과 DS 억제 타이머를 우회할 수 있다 — 그것은 배선이 아니라 새 규칙이다.

        켜는 쪽은 배선이 필요 없다. 조건 게이트(`_pedca_conditions_met`)가 다음
        슬롯 경계 판정부터 자연히 참이 된다.

        `pedca_params.enabled`(BSS에서 P-EDCA 자체를 껐는가)는 여전히 상위 게이트다.
        `STA.__init__`의 `pedca_enabled and pedca.enabled`와 같은 규칙이다.
        """
        want = bool(enabled) and sta.pedca_params.enabled
        if want == sta.pedca_enabled:
            return
        if not want:
            # 켜져 있던 것을 끈다 — 진행 중인 P-EDCA 상태를 정리한다.
            # TXOP이 진행 중이면 손대지 않는다: `_complete_txop`이 `via_pedca or
            # contending`이면 스스로 `_exit_short_contention`을 부르고, 그 조건은
            # TXOP이 끝날 때까지 유지된다(TXOP 중에는 `_channel_access`가 즉시
            # 반환한다). 여기서 미리 끝내면 백오프를 두 번 뽑게 된다.
            if sta.txop is None and (
                sta.pedca.contending or sta.pedca.saved_edca is not None
            ):
                sta._exit_short_contention(self.clock)
            sta.pedca.ds_slot = None
        sta.pedca_enabled = want

    def _target_bss(self, bss_id: int | None) -> list:
        if bss_id is None:
            return list(self.bss)
        targets = [b for b in self.bss if b.bss_id == bss_id]
        if not targets:
            raise ValueError(
                f"bss_id={bss_id} 인 BSS가 없다 (있는 것: {[b.bss_id for b in self.bss]})"
            )
        return targets

    def _copy_on_write(self, bss, attr: str, targets: list) -> None:
        """대상 BSS의 설정 객체가 스코프 밖과 공유 중이면 사본으로 갈아끼운다.

        BssConfig는 dataclass라 `==`가 필드 비교다. 설정이 같은 두 BSS가 '같다'로
        판정되면 스코프 판정이 통째로 어긋나므로 **identity로만** 비교한다.

        **갈아끼웠으면 그 BSS의 STA 뷰도 새 객체로 옮겨야 한다** (AS-2). STA가
        `self.bss.edca`를 매번 live로 읽던 시절에는 이 교체가 저절로 보였지만,
        지금은 `sta.edca_params`가 옛 객체를 붙잡고 있으므로 여기서 옮기지 않으면
        BSS 스코프 액션이 그 BSS의 **모든** STA에서 조용히 사라진다.
        옛 객체를 보고 있던 STA만 옮긴다 — 자기 사본을 가진 STA는 그대로 둔다
        (우선순위 규칙: STA 사본이 있으면 STA가 이긴다).
        """
        obj = getattr(bss, attr)
        shared_outside = any(
            getattr(other, attr) is obj
            for other in self.bss
            if not any(other is t for t in targets)
        )
        shares_cfg = getattr(self.cfg, attr, None) is obj
        if not (shared_outside or shares_cfg):
            return
        setattr(bss, attr, _detached_copy(obj))
        view = f"{attr}_params"
        for sta in self.stations:
            if sta.bss is bss and getattr(sta, view) is obj:
                setattr(sta, view, getattr(bss, attr))

    def _detach_sta_view(self, sta: STA, view: str, attr: str) -> None:
        """STA의 파라미터 뷰가 남과 공유 중이면 사본으로 갈아끼운다.

        `_copy_on_write`의 STA판이다. 공유 범위가 하나 더 넓다 — BSS 설정 객체와
        SimConfig뿐 아니라 **다른 STA의 뷰**와도 공유될 수 있다(기본이 그렇다).
        `_detached_copy`를 쓰는 이유도 같다: `dataclasses.replace`만으로는 dict
        필드가 같은 객체로 넘어가서, 사본을 만들고도 `edca.aifsn["VO"] = ...` 가
        원본(=BSS 전체의 설정)을 바꾼다.
        """
        obj = getattr(sta, view)
        shared = (
            any(getattr(b, attr) is obj for b in self.bss)
            # `BssConfig.ap_edca`도 설정 객체다. 같은 객체를 여러 BSS의 ap_edca로
            # 주는 것이 가능하므로(그게 "AP 전원 CW 15/63"의 자연스러운 표현이다),
            # 떼어내지 않으면 AP 하나에 준 STA 스코프 액션이 다른 BSS의 AP까지
            # 바꾼다. 여기 없으면 그 오염이 조용히 일어난다.
            or any(getattr(b, "ap_edca", None) is obj for b in self.bss)
            or getattr(self.cfg, attr, None) is obj
            or any(getattr(o, view) is obj for o in self.stations if o is not sta)
        )
        if shared:
            setattr(sta, view, _detached_copy(obj))

    # ------------------------------------------------------------------
    def collect(self) -> RunResult:
        stats: list[StaStats] = []
        for sta in self.stations:
            s = StaStats(
                sta_id=sta.id,
                bss_id=sta.bss_id,
                is_ap=sta.is_ap,
                measured=sta.bss.measured,
                pedca_enabled=sta.pedca_enabled,
                vo_enabled=sta.vo_enabled,
                ds_transmitted=sta.pedca.ds_transmitted,
                pedca_txops=sta.pedca_txops,
                edca_txops=sta.edca_txops,
                rx_corrupted=sta.rx_corrupted,
                rx_decoded=sta.rx_decoded,
            )
            for ac in AC_LIST:
                edcaf = sta.edcafs[ac]
                s.latencies[ac] = [
                    f.end_time - f.enqueue_time for f in edcaf.tx_success
                ]
                s.dropped[ac] = len(edcaf.tx_dropped)
                s.dropped_latencies[ac] = [
                    f.end_time - f.enqueue_time for f in edcaf.tx_dropped
                ]
                # MSDU lifetime 폐기는 별도 집계 (§10.23.2.12.1). 기본은 항상 0이다.
                s.lifetime_dropped[ac] = len(edcaf.tx_lifetime_dropped)
                s.internal_collisions[ac] = edcaf.internal_collisions
                s.external_failures[ac] = edcaf.external_failures
            stats.append(s)

        return RunResult(
            config_summary=self.config_summary(),
            sta_stats=stats,
            sim_time=self.clock,
            total_transmissions=self.channel.transmission_count,
            medium_collisions=self.channel.collision_events,
        )

    def config_summary(self) -> dict:
        cfg = self.cfg
        summary = {
            "num_bss": len(self.bss),
            # BSS별 값은 리스트로 준다 — 단일 BSS에서도 형태를 통일한다.
            # 합계가 필요한 경우를 위해 *_total 도 함께 싣는다.
            "num_sta": [b.num_sta for b in self.bss],
            "num_sta_total": sum(b.num_sta for b in self.bss),
            "num_vo_total": sum(b.num_vo for b in self.bss),
            "measured_bss": [b.bss_id for b in self.bss if b.measured],
            "num_vo": [b.num_vo for b in self.bss],
            "num_pedca": [b.num_pedca for b in self.bss],
            "num_hidden": cfg.num_hidden,
            "phy_model": cfg.phy_model.value,
            # 표준 근거가 없는 호환 플래그다 (BUG-14 수정 이전 동작). 켜면 EIFS
            # 분포와 지문이 달라지므로, 결과만 보고도 알 수 있게 싣는다.
            "legacy_self_eifs": cfg.phy.legacy_self_eifs,
            # 같은 성격의 호환 플래그 (BUG-15 수정 이전 동작, precise 전용).
            # 켜면 precise의 잠금 대상이 달라져 지문이 바뀐다.
            "legacy_lock_without_preamble": cfg.phy.legacy_lock_without_preamble,
            # 같은 성격의 호환 플래그 (BUG-16 수정 이전 동작, 세 모델 공통).
            # 켜면 블라인드 프레임의 꼬리가 다시 오류 수신으로 세어져 지문이 바뀐다.
            "legacy_blind_tail_eifs": cfg.phy.legacy_blind_tail_eifs,
            # 타이밍과 데이터 PPDU 길이 모델 (결정 126, 127, 129, 130 — 2026-11-23). 결과 파일만 보고도
            # 표준 타이밍(S 16 등) 결과와 옛 타이밍(재현 프리셋 `paper_timing`, S 13) 결과를 가를 수
            # 있게 싣는다. CSV 한 줄(`RunResult.to_row`)에 들어가도록 평평한 스칼라로 둔다.
            "timing_slot_us": cfg.timing.slot_time,
            "timing_sifs_us": cfg.timing.sifs_time,
            "timing_ack_us": cfg.timing.ack_tx_time,
            "timing_eifs_ack_us": cfg.timing.eifs_ack_tx_time,
            "timing_block_ack_us": cfg.timing.block_ack_tx_time,
            "timing_rts_us": cfg.timing.rts_time,
            "timing_cts_us": cfg.timing.cts_time,
            # 수신 시작(PHY-RXSTART) 지연은 받는 PPDU 형식의 값이다(결정 127 D1, 132): HE(24), non-HT(20),
            # 데이터 PPDU 모델의 값(UHR MU 40 — `ppdu_data_rx_phy_start_delay_us`).
            "timing_rx_phy_start_delay_us": cfg.timing.rx_phy_start_delay,
            "timing_non_ht_rx_phy_start_delay_us": cfg.timing.non_ht_rx_phy_start_delay,
            "timing_response_rx_phy_start_delay_us": cfg.timing.response_rx_phy_start_delay,
            "timing_response_timeout": (
                "legacy" if cfg.timing.legacy_response_timeout else "standard"
            ),
            "ppdu_model": cfg.phy.ppdu_model,
            "ppdu_packet_extension_us": cfg.phy.packet_extension_us,
            "ppdu_uhr_sig_mcs": cfg.phy.uhr_sig_mcs,
            "ppdu_data_rx_phy_start_delay_us": data_ppdu_model(cfg.phy).rx_phy_start_delay_us(
                cfg.phy, cfg.timing
            ),
            # rate adaptation을 구현하지 않으므로, 고정 MCS 가정이 깨지는지
            # 결과에 싣는다 (topology.link_budget 참조).
            "link_budget": (
                None if self.topology is None
                else self.topology.link_budget(
                    cfg.phy.mcs, cfg.phy.noise_floor_dbm(),
                    cfg.phy.implementation_margin_db,
                )
            ),
            # seed=None으로 돌려도 실제 쓰인 master seed가 기록되어 재현 가능하다.
            "seed": self.streams.master,
            "seed_was_given": self.streams.seed_was_given,
            "agile_mode": cfg.agile_mode.value,
            "icr_mode": [int(b.pedca.icr_mode) for b in self.bss],
            "pedca_enabled": [b.pedca.enabled for b in self.bss],
            "aifsn": [dict(b.edca.aifsn) for b in self.bss],
            "pedca_aifsn": [b.pedca.aifsn for b in self.bss],
            "pedca_qsrc_gate": [b.pedca.require_qsrc_gate for b in self.bss],
            "pedca_randomize_ds": [b.pedca.randomize_ds_slot for b in self.bss],
            # 세 번째 연구용 스위치. 끄면 PSRC 상한이 사라져 DS 재시도가 무제한이 되는데
            # (§37.2.2의 dot11PEDCAConsecutiveAttempts를 무시한다) 그건 **표준 밖 구성**
            # 이므로 결과만 보고도 알 수 있어야 한다 — 형제 둘과 같은 이유다.
            # 11-24/0467r1 교정이 이 변형을 쓴다 (docs/DESIGN-traffic.md §10.5).
            "pedca_enforce_psrc_limit": [
                b.pedca.enforce_psrc_limit for b in self.bss
            ],
            # DS-CTS 슬롯 AIFSN 호환 플래그 (BUG-17 이전 동작 — base = P-EDCA AIFSN). BSS마다.
            # AGILE LOW가 켜고(논문 모델 재현) 그 밖에는 꺼져 있다 — 켜진 실행은 DS-CTS 슬롯이
            # 표준(§37.2.2 ¶2의 2+DSr)과 다를 수 있으므로 PhyConfig 호환 플래그처럼 싣는다.
            "legacy_ds_slot_aifsn": [b.pedca.legacy_ds_slot_aifsn for b in self.bss],
            # DS-CTS 합류 호환 플래그(결정 134 — 기본 False = 표준, 재현 프리셋만 True).
            "legacy_ds_cts_join": [b.pedca.legacy_ds_cts_join for b in self.bss],
            # 기본은 빈 dict = 미적용 (§10.23.2.12.1). 켰다면 결과 해석이 달라지므로
            # 요약에 싣는다 — shadowing/trace 설정을 싣는 것과 같은 이유다.
            "msdu_lifetime_us": [dict(b.edca.msdu_lifetime_us) for b in self.bss],
            # BA agreement가 있는 AC (§9.7.3). 기본은 빈 리스트 = 집성 없음.
            # 켜면 TXOP당 MSDU 수가 달라져 결과 해석이 완전히 달라지므로 요약에 싣는다.
            "block_ack_acs": [sorted(b.edca.block_ack_acs) for b in self.bss],
            "ba_buffer_size": [b.edca.ba_buffer_size for b in self.bss],
            # TXOP 내 다중 교환 (§10.23.2.8) / 제한적 TXOP sharing (§10.23.2.7).
            # 기본은 둘 다 False = TXOP당 교환 하나. 켜면 TXOP 구조가 달라지므로
            # block_ack_acs와 같은 이유로 요약에 싣는다.
            "multi_exchange": [b.edca.multi_exchange for b in self.bss],
            "txop_sharing": [b.edca.txop_sharing for b in self.bss],
            # TXOP limit 무작위화 (1144r1 슬라이드 8). 기본은 빈 dict = 고정 limit.
            # 켜면 TXOP 길이 분포가 통째로 달라지므로 block_ack_acs와 같은 이유로 싣는다.
            "txop_limit_random": [dict(b.edca.txop_limit_random) for b in self.bss],
            # AP만 다른 EDCA를 쓰는가 (§10.2 결정 8). 전체를 싣지 않고 원문이 규정한
            # 값(CW)과, **AP에는 따로 설정해야 하는** TXOP 무작위화만 싣는다 —
            # ap_edca는 EdcaConfig 통째로 갈아끼우는 것이라 위의 txop_limit_random
            # (= b.edca의 값)이 AP에는 적용되지 않는다.
            "ap_edca": [b.ap_edca is not None for b in self.bss],
            "ap_edca_params": [
                None if b.ap_edca is None
                else {
                    # aifsn은 AGILE 모드가 덮어쓴다(`BssConfig.apply_agile_mode`).
                    # 싣지 않으면 AGILE 실행에서 AP의 AIFSN이 기록에 남지 않는다.
                    "aifsn": dict(b.ap_edca.aifsn),
                    "cwmin": dict(b.ap_edca.cwmin),
                    "cwmax": dict(b.ap_edca.cwmax),
                    "txop_limit_random": dict(b.ap_edca.txop_limit_random),
                }
                for b in self.bss
            ],
            # 트래픽 플로우 수 (traffic.py). 0이면 legacy 도착 과정을 쓴 것이다.
            "num_flows": [len(b.flows) for b in self.bss],
            # 역할별/다운링크 플로우 수와 full buffer 스위치 (§10.3 T2·T3).
            # 다운링크를 켠 실행은 경쟁자가 하나 늘어난 실행이므로 반드시 드러나야 한다.
            "num_vo_flows": [len(b.vo_flows) for b in self.bss],
            "num_downlink_vo_flows": [len(b.downlink_vo_flows) for b in self.bss],
            "downlink_full_buffer_acs": [
                list(b.traffic.downlink_full_buffer_acs) for b in self.bss
            ],
            "full_buffer_acs": [list(b.traffic.full_buffer_acs) for b in self.bss],
            "full_buffer_with_flows": [
                b.traffic.full_buffer_with_flows for b in self.bss
            ],
            "full_buffer_on_vo_stas": [
                b.traffic.full_buffer_on_vo_stas for b in self.bss
            ],
            # 트래픽 활성 구간 (§11). 기본 None = 전원 항상 활성. 켠 실행은 BSS마다
            # {local index: [[start_us, end_us], ...]} — 구간 밖 STA는 트래픽이 없으므로
            # 결과를 읽는 쪽이 반드시 알아야 한다(다운링크를 싣는 것과 같은 이유).
            "activity_windows": [
                None if b.activity_windows is None
                else {
                    local: [list(span) for span in spans]
                    for local, spans in b.activity_windows.items()
                }
                for b in self.bss
            ],
        }
        # 연구 확장 DSr 하한(결정 33, 표준 밖). 표준 밖 구성은 결과만 보고도 알 수 있어야 하므로
        # 싣되, **0이 아닌 BSS가 있을 때만** 싣는다 — 표준 실행의 요약(결과 파일·감사 비교)
        # 모양을 그대로 두기 위해서다. 키가 없으면 전 BSS가 0(표준)이다.
        if any(b.pedca.dsr_min != 0 for b in self.bss):
            summary["pedca_dsr_min"] = [b.pedca.dsr_min for b in self.bss]
        return summary
