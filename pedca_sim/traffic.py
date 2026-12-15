"""트래픽 생성기.

## 두 경로가 있다

**legacy 경로 (`BssConfig.flows`가 비어 있을 때 — 기본).** 두 논문의 설정을 그대로
따른다.

  AC_VO : 190B (160B payload + 30B MAC header), inter-arrival U[10ms, 22ms] -> 80kbps CBR
  full buffer : 큐가 비면 즉시 채운다. **기본은 AC_BE 하나**
                (`TrafficConfig.full_buffer_acs`). AC_VI를 넣으려면 명시할 것.

**플로우 경로 (`BssConfig.flows`가 비어 있지 않을 때).** 도착 과정을 `FlowSource`
객체가 정한다. 큐 엔트리가 **실제 MSDU 바이트를 들고** 들어가므로
(`Frame.payload_bytes`), egress가 크기를 발명하지 않는다. 플로우 객체는 BSS 전체가
공유하므로 난수 없는 플로우는 STA 전원에게 같은 도착 격자를 준다 — 이 동기화를
푸는 opt-in이 STA별 위상 디더다 (`CbrFlow.dither`, 기본 off).

기본이 legacy인 이유는 재현성이다 — 폐기·도착 경로가 바뀌면 발표된 두 논문의
동작 지문이 깨진다. shadowing·trace와 같은 opt-in 규칙이다
(docs/DESIGN-traffic.md §4c "재현성 하드 제약").

**AP는 기본적으로 데이터를 전송하지 않는다** (아래 `step`의 AP 분기). 이건 TGax가
*calibration* 설정으로 규정한 형태이고 performance 설정이 아니다.
`BssConfig.downlink_vo_flows` / `TrafficConfig.downlink_full_buffer_acs`를 주면
AP가 다운링크 트래픽을 들고 다른 STA와 똑같이 경쟁한다 (`_downlink_step`,
docs/DESIGN-traffic.md §10.3 T3). **켜는 순간 경쟁자가 하나 늘어 업링크만의
측정과는 비교할 수 없다** — 두 조건을 나란히 보고할 때만 켤 것.

**역할별 플로우.** `BssConfig.flows`는 그 BSS의 non-AP STA **전원**에게,
`BssConfig.vo_flows`는 **VO STA에만** 적용된다. 1144r1은 ULL(VO) STA에만 주기
트래픽을 주고 나머지에는 full buffer BE를 주므로 이 구분이 필요하다 (§10.2 결정 3).

**활성 구간 (`BssConfig.activity_windows`, docs/DESIGN-traffic.md §11).** STA별 구간
밖에서는 그 STA의 도착이 전부 멈춘다 — 플로우·legacy AC_VO·full buffer 재충전, 그리고
그 STA를 목적지로 하는 AP 다운링크. 구현은 **틱마다 검사하지 않는다**: `ActivityGate`가
시뮬레이터 시각 축을 구간 경계에서 끊어(segment) 각 segment 동안의 트래픽 대상 목록을
정하고, 비활성 STA는 그 목록에서 빠져 `step`이 아예 불리지 않는다(그래서 난수도 뽑지
않는다). 구간이 시작될 때 `TrafficGenerator.restart`가 그 STA의 도착 상태를 지우고 시각
원점을 그 시각으로 옮긴다 — 도착 과정이 t=0에서 시작할 때와 같은 순서로 다시 시작한다.
활성 구간이 없는 설정(기본)에는 게이트가 없고 경로가 기존과 같다.

## 이 모듈이 아직 하지 않는 것

트래픽 **모델 카탈로그**(TGax의 BV3/BV6/FTP/HTTP/GMG/VOIP)는 여기 없다.
11-14/0980r14는 이름만 주고 파라미터 정의는 다른 문서를 참조하므로, 출처가 확인된
값이 손에 들어오기 전에 채우면 BUG-13(근거 없는 `cwmin=0`)이 반복된다
(DESIGN-traffic.md 머리말 4번). 지금 있는 것은 **API 골격**과 검증용 `CbrFlow`
하나다.

집성(A-MPDU)은 이제 있다 — `EdcaConfig.block_ack_acs`로 켜는 opt-in이고
egress 쪽(`sta.py`)에 산다 (§4b(1), §4c). **큐 상한은 아직 없다** (§4b(3)):
`Edcaf.queue`는 여전히 무한 deque이고, 과부하에서 프레임이 나가는 경로는
전송 성공·retry limit·MSDU lifetime뿐이다.
"""

from __future__ import annotations

import bisect
import random
from collections import deque
from dataclasses import dataclass
from functools import partial
from typing import Protocol, runtime_checkable

from .config import AC_LIST, spans_active_at
from .frames import Frame, FrameKind
from .rng import RngStreams
from .sta import STA

__all__ = [
    "ActivityGate",
    "CbrFlow",
    "FlowSource",
    "TrafficGenerator",
    "UniformPeriodFlow",
]


@runtime_checkable
class FlowSource(Protocol):
    """트래픽 플로우 하나의 **도착 과정**.

    구현체는 `ac`(이 플로우가 쓰는 AC)와 `next_arrivals()`를 제공한다.

    **상태를 담지 말 것.** 플로우 객체는 `BssConfig.flows`에 있고 그 BSS의 모든
    STA가 같은 객체를 공유한다. 도착 진행 상태는 `TrafficGenerator`가
    (sta_id, flow_idx) 키로 따로 들고 있다. 난수가 필요하면 인자로 받은 `rng`만
    쓸 것 — 이것이 STA별 트래픽 스트림이라 CRN(common random numbers)이 성립한다
    (rng.py 참조).

    ## 선택적 훅 — `sta_offset(rng) -> int`

    구현하면 `TrafficGenerator`가 **(STA, 플로우)당 한 번** 불러, 그 STA의 도착
    격자 전체를 돌아온 값(us)만큼 **뒤로 평행이동**한다. 없으면 0으로 본다
    (`getattr`로 처리하므로 기존 구현을 고칠 필요가 없다). 오프셋 자체를 여기
    저장하면 안 되는 것도 위와 같은 이유이고, 그래서 추첨 결과는 generator의
    `_flow_offsets`에 산다.

    쓰는 이유는 **도착 동기화 제거**다 — 난수를 안 쓰는 플로우(CbrFlow)는 BSS의
    모든 STA에게 같은 도착 격자를 주고, 그것이 경부하에서 매 주기 충돌로 굳는다
    (`CbrFlow.dither` 독스트링에 근거를 적어 두었다).

    두 가지를 지킬 것.

      - **평행이동은 generator가 한다.** 훅은 오프셋 값만 돌려주고,
        `next_arrivals()`는 오프셋을 모르는 **격자 시간**으로 계속 물어본다.
      - 따라서 `next_arrivals()`의 `now`는 **음수일 수 있다** (첫 호출의
        `floor - offset`). 자기 격자의 첫 도착을 돌려주면 된다.
        오프셋을 쓰지 않는 플로우는 이 경우를 만날 일이 없다.
    """

    ac: str

    def next_arrivals(
        self, now: int, rng: random.Random
    ) -> list[tuple[int, int]]:
        """`now` 이후(포함)의 **다음 도착 묶음**을 돌려준다.

        Returns:
            [(도착 시각 us, MSDU 바이트), ...] — 시각 오름차순이고 전부 `now` 이상.
            빈 리스트는 "이 플로우에는 더 이상 도착이 없다"는 뜻이다.

        **왜 스칼라가 아니라 리스트인가.** 비디오 프레임 하나는 MSDU 여러 개이고
        FTP 청크는 큰 바이트 뭉치다. "지금 30개를 큐에 넣는다"를
        `next_arrival() -> int`로는 표현할 수 없다. 나중에 시그니처를 고치려면 모든
        구현을 건드려야 하므로 **처음부터 버스트를 표현할 수 있는 형태로 잡는다**
        (docs/DESIGN-traffic.md §4b(2)). 같은 시각을 여러 번 넣으면 그 틱에 그만큼
        enqueue된다.

        크기를 함께 돌려주는 것도 같은 이유다 — 프레임 크기 분포가 플로우마다
        다르므로(§4b "프레임 크기 분포") 도착과 크기를 한 자리에서 정한다.
        """
        ...


@dataclass(frozen=True)
class CbrFlow:
    """고정 주기 도착. k번째 도착 = `start_offset_us` + k * `period_us` (k >= 0).

    **난수를 쓰지 않는다.** 검증용 최소 구현이자, 도착 시각이 설정만의 함수인
    기준선이다. 실제 트래픽 모델(VoIP, BV3, ...)은 조사 완료 후에 올린다
    (모듈 독스트링 참조).

    frozen인 이유: BSS의 모든 STA가 같은 객체를 공유하므로 상태를 담으면 안 된다.

    ## `dither` — STA별 위상 디더 (기본 off)

    플로우 객체는 BSS의 모든 non-AP STA가 **공유**하고 CBR은 난수를 쓰지 않으므로,
    기본 상태에서 **같은 BSS의 STA 전원이 같은 틱에** 도착을 받는다. 경부하에서는
    이것이 곧바로 충돌로 굳는다.

      1. 도착 시점에 매체가 AIFS[AC] 이상 idle이면 백오프 없이 즉시 접근한다
         (백오프 0, 802.11-2020 §10.23.2.4 / `Edcaf.ensure_backoff`).
      2. 같은 BSS STA들은 매체를 같이 보므로 idle_since가 같고, 따라서 **다음 슬롯
         경계도 같은 틱**이다.
      3. → 매 주기 전원이 같은 슬롯에 전송해 **충돌이 확정된다.**
      4. 도착 격자가 결정론적 공통이므로 이것은 시작 구간의 과도현상이 아니라
         **매 주기 영구 반복**된다 (충돌 후 백오프가 갈라져도 다음 주기 도착이
         다시 정렬시킨다).

    이게 P-EDCA 연구에 직접 걸린다. 충돌 → QSRC 상승 → P-EDCA 게이트
    (`PedcaConfig.qsrc_threshold=2`, `sta.py::_pedca_conditions_met`)가 주기마다
    발동하므로, 재고 싶었던 **경부하 지연·게이트 통계가 도착 동기화의 산물**이
    된다. legacy AC_VO 경로가 첫 도착을 STA별로 흩뿌리는 것과 같은 이유의
    처방이다 (`TrafficGenerator._vo_arrivals` 주석).

    True면 STA·플로우당 **한 번** U[0, period_us - 1]을 뽑아 그 STA의 도착 격자
    전체를 평행이동한다. 주기는 그대로 보존되고 위상만 흩어진다. 추첨은
    `streams.traffic(sta_id)` — 오프셋이 (master seed, sta_id)만의 함수라
    P-EDCA on/off 비교에서 CRN이 유지된다 (rng.py).

    **기본이 off인 이유는 재현성이다.** 기존 flows 설정(dither 미지정)은 도착
    시각도 난수 소비도 바이트 단위로 그대로여야 한다 — shadowing·trace와 같은
    opt-in 규칙이다 (모듈 독스트링, DESIGN-traffic.md §4c).
    """

    ac: str
    period_us: int
    msdu_bytes: int
    start_offset_us: int = 0
    #: STA별 위상 디더 (위 참조). off면 `sta_offset`이 **난수를 소비하지 않는다.**
    dither: bool = False

    def __post_init__(self) -> None:
        if self.ac not in AC_LIST:
            raise ValueError(f"CbrFlow.ac={self.ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})")
        if self.period_us <= 0:
            raise ValueError(f"CbrFlow.period_us={self.period_us} 는 양수여야 한다")
        if self.msdu_bytes <= 0:
            raise ValueError(f"CbrFlow.msdu_bytes={self.msdu_bytes} 는 양수여야 한다")
        if self.start_offset_us < 0:
            raise ValueError(
                f"CbrFlow.start_offset_us={self.start_offset_us} 는 음수일 수 없다"
            )

    def sta_offset(self, rng: random.Random) -> int:
        """STA별 위상 오프셋 ~ U[0, period_us - 1]. dither가 꺼져 있으면 0.

        **off일 때 rng를 건드리지 않는 것이 계약이다** — 그래야 기존 실행의 난수
        소비가 바이트 단위로 보존된다 (클래스 독스트링 "기본이 off인 이유").
        `randint`의 상한이 period_us - 1인 것은 period_us가 격자 자기 자신이라
        오프셋 0과 구별되지 않기 때문이다.
        """
        if not self.dither:
            return 0
        return rng.randint(0, self.period_us - 1)

    def next_arrivals(
        self, now: int, rng: random.Random
    ) -> list[tuple[int, int]]:
        """`now` 이상인 첫 도착 하나. 주기적이므로 미리 뭉쳐 줄 이유가 없다.

        디더가 켜져 있으면 `now`는 **격자 시간**(절대 시각 - 오프셋)이고 음수로
        들어올 수 있다 — 아래 첫 분기가 그것을 첫 도착으로 처리한다
        (FlowSource 독스트링 "선택적 훅").
        """
        if now <= self.start_offset_us:
            at = self.start_offset_us
        else:
            # ceil((now - offset) / period) — 정수 나눗셈으로 계산한다.
            k = -(-(now - self.start_offset_us) // self.period_us)
            at = self.start_offset_us + k * self.period_us
        return [(at, self.msdu_bytes)]


@dataclass(frozen=True)
class UniformPeriodFlow:
    """도착 간격이 U[period_min_us, period_max_us]인 **갱신 과정**(renewal process).

    본실험 세트(11-24/1144r1 슬라이드 9, Intel HiP-EDCA 후속)의 ULL 트래픽이다.
    원문은 "periodic traffic, period U[10, 22] ms, MSDU 160 / 1,600 / 16,000 /
    32,000 B, uplink only"를 규정한다 (같은 계보의 수치 표는 11-24/0467r1 §7.2).
    legacy AC_VO 경로(`TrafficGenerator._vo_arrivals`)와 **같은 도착 과정**이지만,
    큐 엔트리가 실제 MSDU 바이트를 들고 들어가므로 egress가 크기를 발명하지 않는다
    (docs/DESIGN-traffic.md §10.1, §10.3 T1).

    frozen인 이유는 `CbrFlow`와 같다 — 플로우 객체는 BSS의 모든 STA가 공유하므로
    상태를 담으면 안 되고, 도착 진행 상태는 `TrafficGenerator`가 (sta_id, flow_idx)
    키로 들고 있다.

    ## `split_bytes` — 같은 틱 MSDU 버스트 (기본 1,500 B)

    원문의 16,000 / 32,000 B는 max MSDU 크기(2,304 B)를 넘는다. 표준 표현은
    A-MSDU나 fragmentation이지만 **도착 관점에서는 같은 틱에 MSDU 여러 개가
    들어오는 것과 동치**이고, A-MPDU(BA on VO)가 그것을 다시 하나의 PPDU로 묶는다
    (§10.2 결정 4). 그래서 `msdu_bytes > split_bytes`면 `ceil(msdu/split)`개로
    쪼개 같은 시각에 넣는다 — 마지막 조각만 나머지 바이트다.
    (16,000 B / 1,500 B = 10개 × 1,500 B + 1개 × 1,000 B.)

    `None`이면 쪼개지 않는다. A-MSDU를 모델링하지 않으므로(GUIDE §8 이탈점) 그때는
    MSDU 하나가 그대로 MPDU 하나가 되며, 크기가 max MSDU를 넘는 것은 설정자 책임이다.

    ## `dither` — STA별 위상 디더 (기본 **on**)

    `CbrFlow`와 달리 기본이 켜져 있다. 이 플로우는 신규이므로 보존해야 할 지문이
    없고(§10.2 결정 10의 "전부 opt-in"은 **기존 설정**의 지문에 대한 제약이다),
    원문의 도착 과정 자체가 STA마다 독립이기 때문이다. 첫 도착을
    U[0, period_max_us - 1]에 흩뿌리는 것은 legacy AC_VO 경로가 첫 도착을
    `U[0, vo_arrival_max]`로 흩뿌리는 것과 같은 처방이다
    (`_vo_arrivals` 주석, `CbrFlow.dither` 독스트링의 동기 충돌 논증).
    """

    ac: str
    period_min_us: int
    period_max_us: int
    msdu_bytes: int
    #: 같은 틱 버스트로 쪼갤 단위 (B). None이면 쪼개지 않는다 (위 참조).
    split_bytes: int | None = 1500
    #: STA별 위상 디더. off면 `sta_offset`이 **난수를 소비하지 않는다.**
    dither: bool = True

    def __post_init__(self) -> None:
        if self.ac not in AC_LIST:
            raise ValueError(
                f"UniformPeriodFlow.ac={self.ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})"
            )
        if self.period_min_us <= 0:
            raise ValueError(
                f"UniformPeriodFlow.period_min_us={self.period_min_us} 는 양수여야 한다"
            )
        if self.period_max_us < self.period_min_us:
            raise ValueError(
                f"UniformPeriodFlow: period_max_us={self.period_max_us} < "
                f"period_min_us={self.period_min_us}"
            )
        if self.msdu_bytes <= 0:
            raise ValueError(
                f"UniformPeriodFlow.msdu_bytes={self.msdu_bytes} 는 양수여야 한다"
            )
        if self.split_bytes is not None and self.split_bytes <= 0:
            raise ValueError(
                f"UniformPeriodFlow.split_bytes={self.split_bytes} 는 양수이거나 "
                "None(분할 없음)이어야 한다"
            )

    def sta_offset(self, rng: random.Random) -> int:
        """STA별 위상 오프셋 ~ U[0, period_max_us - 1]. dither가 꺼져 있으면 0.

        **off일 때 rng를 건드리지 않는 것이 계약이다** (`CbrFlow.sta_offset`과 동일).
        상한이 `period_max_us - 1`인 것도 같은 이유다 — 최대 주기만큼 밀면 한 주기
        뒤의 격자와 구별되지 않는다.
        """
        if not self.dither:
            return 0
        return rng.randint(0, self.period_max_us - 1)

    def _burst(self, at: int) -> list[tuple[int, int]]:
        """`at` 시각의 MSDU 버스트. 위 `split_bytes` 참조."""
        split = self.split_bytes
        total = self.msdu_bytes
        if split is None or total <= split:
            return [(at, total)]
        full, remainder = divmod(total, split)
        sizes = [split] * full
        if remainder:
            sizes.append(remainder)
        return [(at, size) for size in sizes]

    def next_arrivals(
        self, now: int, rng: random.Random
    ) -> list[tuple[int, int]]:
        """`now` 이상인 다음 도착 묶음. 간격을 `rng`에서 한 번 뽑는다.

        ## `TrafficGenerator._draw`와의 계약

        generator는 도착을 하나 방출할 때마다 `floor = 직전 도착 + 1`로 다시 묻고
        (`_flow_step`), 디더가 있으면 **격자 시간** `floor - offset`으로 묻는다
        (`_draw`). 따라서 `now`는

          - 첫 호출에서 **0 이하일 수 있다** (격자 하한이 음수) → 첫 도착은 격자
            시각 0 (절대 시각 = 오프셋),
          - 그 뒤에는 항상 `직전 도착 + 1` → `now - 1`이 **직전 도착 시각을
            복원한다.** 갱신 과정의 다음 도착은 거기에 간격을 더한 값이다.

        상태를 들 수 없으므로(클래스 독스트링) 직전 도착을 이렇게 되짚는다.
        간격이 1 µs 이상이므로 돌아온 시각은 항상 `now` 이상이고, `_draw`의
        오름차순·하한 검사를 통과한다.
        """
        if now <= 0:
            at = 0
        else:
            at = (now - 1) + rng.randint(self.period_min_us, self.period_max_us)
        return self._burst(at)


class TrafficGenerator:
    #: 상태가 아니라 **파생 캐시**인 속성(미세 최적화, perf-micro) — 내용이 실행 경로(활성 구간 게이트·청킹)와
    #: 객체 id(`_dl_fb_seen`의 키가 `id(EDCAF)`)에 따라 달라지지만 궤적에는 영향이 없다(`_uplink_rng`는
    #: `streams`의 같은 객체를 가리킬 뿐이고, `_dl_fb_seen`은 이미 한 보충을 다시 하지 않게 할 뿐이다).
    #: 시뮬레이터 상태 전체를 맞대는 시험(`_sim_state`)은 이 이름들을 뺀다.
    CACHE_ATTRS: tuple[str, ...] = ("_uplink_rng", "_dl_fb_seen")

    def __init__(self, streams: RngStreams) -> None:
        # STA별 독립 스트림. 도착 시각이 (master seed, STA id)만의 함수가 되어
        # P-EDCA 활성 여부 · STA 수 · AGILE 모드와 무관하게 동일해진다.
        # 조건 비교에서 트래픽을 통제변수로 고정하기 위한 것 (rng.py 참조).
        self.streams = streams
        # 플로우별 **아직 방출되지 않은 도착** 버퍼. 키가 (sta_id, flow_idx)인 이유는
        # 플로우 객체가 BSS 전체에 공유되기 때문이다 (FlowSource 독스트링 참조).
        self._flow_pending: dict[tuple[int, int], deque[tuple[int, int]]] = {}
        # 도착 격자의 평행이동량 (us) = 시각 원점(`_origins`, 기본 0) + STA별 위상 오프셋.
        # 같은 키를 쓰는 이유도 같다 — 플로우가 상태를 담을 수 없으므로 추첨 결과가
        # 여기 산다 (CbrFlow.dither 참조). 훅이 없거나 디더가 꺼진 플로우는 위상 0이다.
        self._flow_offsets: dict[tuple[int, int], int] = {}
        # 다운링크(AP -> STA) 플로우용 **별도** 맵. 키가 (목적지 STA id, flow_idx)다.
        # 업링크 맵과 섞으면 키가 충돌한다 — AP가 STA k에게 보내는 플로우 0과
        # STA k 자신의 플로우 0이 같은 (k, 0)이 되기 때문이다 (§10.3 T3).
        self._dl_pending: dict[tuple[int, int], deque[tuple[int, int]]] = {}
        self._dl_offsets: dict[tuple[int, int], int] = {}
        # STA별 **시각 원점** (us) — 활성 구간이 시작된 시각 (`restart`). 키는 STA id이고
        # 그 STA의 업링크 플로우·legacy AC_VO 도착과, 그 STA를 목적지로 하는 다운링크
        # 플로우가 같은 원점을 쓴다. 활성 구간이 없으면(기본) **비어 있고** 원점은 0이다 —
        # 읽는 곳은 도착 과정의 첫 추첨 분기뿐이라(STA·플로우당 한 번) 틱마다의 비용이 없다.
        self._origins: dict[int, int] = {}
        # AP id -> (VO 플로우 목적지, full buffer 목적지) 튜플 (`_downlink_step`). 처음 물을 때
        # BSS 역할 규칙(`downlink_destinations`)으로 굳히고, 활성 구간이 있으면 `ActivityGate`가
        # 구간 경계마다 활성 목적지만 남긴 튜플로 바꿔 끼운다. **STA 객체가 아니라 여기 둔다** —
        # STA에 속성을 더하면 틱마다 읽히는 기존 속성들의 접근이 느려진다(속성 배치, 실측 +4 %).
        self._dl_dests: dict[int, tuple[tuple[int, ...], tuple[int, ...]]] = {}
        # STA id -> 업링크 트래픽 스트림 (`streams.traffic(sta_id)`)의 **같은 객체**. `_flow_step`이
        # 틱마다 STA마다 부르는 `streams.traffic()`은 (라벨, 인자) 튜플 키를 새로 만들어 dict를 찾는다 —
        # 그 조회를 정수 키 하나로 줄인다(미세 최적화, 지문 유지). 같은 이유로 `_dl_dests`처럼 STA가
        # 아니라 여기 둔다. **처음 묻는 순간은 그대로** `streams.traffic()`을 불러 스트림을 만든다 —
        # 플로우가 빈 STA도 첫 `_flow_step`에서 스트림이 생겨야 `streams_used`가 그대로다.
        # `RngStreams.stream`은 같은 이름에 항상 같은 객체를 돌려주므로(rng.py) 캐시는 같은 난수열이다.
        self._uplink_rng: dict[int, random.Random] = {}
        # `id(EDCAF)` -> 그 EDCAF의 다운링크 full buffer 보충이 끝난 직후의 (목적지 튜플, 큐 길이, 큐 머리)
        # (`_downlink_step`). 큐가 그대로면 다음 틱의 보충을 건너뛰는 데 쓴다 — 미세 최적화, 지문 유지.
        # EDCAF 객체는 시뮬레이터 수명 동안 바뀌지 않는다(`reload_edca_params`도 값만 고친다).
        self._dl_fb_seen: dict[int, tuple | None] = {}

    def _make_frame(
        self,
        sta: STA,
        ac: str,
        now: int,
        payload_bytes: int | None = None,
        rx: int | None = None,
    ) -> Frame:
        return Frame(
            kind=FrameKind.DATA,
            tx=sta.id,
            # 기본은 **자기 BSS의 AP**다. 전역 AP_ID 상수를 쓰면 다중 BSS에서
            # 모든 STA가 BSS 0의 AP에게 보내게 된다.
            # `rx`를 명시하는 것은 AP의 다운링크 프레임뿐이다 (목적지 STA id).
            rx=sta.ap_id if rx is None else rx,
            start_time=0,
            end_time=1,
            ac=ac,
            solicits=FrameKind.ACK,
            enqueue_time=now,
            # legacy 경로는 None — 크기는 전송 시점에 정해진다 (frames.py 주석).
            payload_bytes=payload_bytes,
        )

    def step(self, sta: STA, now: int) -> None:
        """매 틱 STA마다 호출된다 — (시뮬레이션 길이 x STA 수)만큼.

        **역할 판정은 여기서 하지 않는다.** 어느 경로인가(legacy/플로우), 이 STA가
        돌릴 플로우 튜플이 무엇인가, full buffer를 어느 AC에 얹는가는 전부
        `STA.__init__`이 굳혀 둔 값이다 (`sta.py`의 `_traffic_flow_path`/
        `_traffic_flows`/`_full_buffer_acs`/`_downlink_traffic`). 같은 판정을 틱마다
        다시 하면 `bss.vo_flows`·`bss.traffic.*` 속성 조회가 1e7회 단위로 쌓인다.
        캐시가 정당한 근거는 그 값들이 **런타임에 바뀌지 않는다**는 것이다 —
        `ParamAction`/`apply_agile_mode`가 건드리는 것은 EDCA·P-EDCA 파라미터뿐이고
        `TrafficConfig`/`flows`는 액션 공간에 없다 (agent/types.py `EDCA_FIELDS`).

        **활성 구간은 여기서 보지 않는다** — `ActivityGate`가 구간 밖 STA를 대상 목록에서 빼므로
        그 STA에는 이 함수가 아예 불리지 않는다(AP의 다운링크 목적지도 게이트가 거른다).
        """
        if sta.is_ap:
            # 다운링크 (§10.3 T3). **기본은 설정이 비어 있어 즉시 반환한다** —
            # 그것이 "AP는 데이터를 전송하지 않는다"는 기존 동작이다 (모듈 독스트링).
            # 켜는 순간 경쟁자가 하나 늘어 업링크만의 측정과 비교할 수 없게 되므로
            # (DESIGN-traffic.md §4), 켠 실행은 그 사실이 config_summary에 실린다.
            # sta.py에는 AP 분기가 없으므로(§1.1) 큐에 넣기만 하면 경쟁한다.
            if sta._downlink_traffic:
                self._downlink_step(sta, now, sta.bss)
            return
        if sta._traffic_flow_path:
            # 플로우 경로. `_traffic_flows`는 이미 역할이 반영된 튜플이다 —
            # vo_flows만 설정된 BSS의 비-VO STA는 **빈 튜플**이고, 그래도 이 호출을
            # 건너뛰지 않는다: legacy 경로로 떨어지면 AC_VO CBR 도착이 되살아나고
            # (§10.3 T2), `_flow_step`이 만드는 traffic 스트림이 사라져 지문의
            # `streams_used`가 바뀐다.
            self._flow_step(sta, now, sta._traffic_flows)
        elif sta.vo_enabled and (
            sta.next_vo_arrival is None or now >= sta.next_vo_arrival
        ):
            # ---- legacy 경로 (flows 미설정). 아래는 동작이 바뀌면 안 된다. ----
            self._vo_arrivals(sta, now)
        # full buffer. 경로별 스위치(`full_buffer_with_flows`)와 역할별 제외
        # (`full_buffer_on_vo_stas`, 1144r1 "Other STA has bidirectional full buffer
        # BE")는 이미 `_full_buffer_acs`에 반영되어 있다 — 해당 없으면 빈 튜플이라
        # 이 루프가 한 번도 돌지 않는다.
        #
        # **원소 하나면 루프 없이 처리한다** (미세 최적화, 지문 유지). PyPy JIT에서 원소 1–2개짜리
        # 안쪽 `for`는 들어가고 나오는 데만 십수 ns가 들고(측정: 1원소 튜플 빈 루프 ≈ 16 ns/회), 이 함수는
        # 틱마다 STA마다 불린다. 1원소 분기는 루프 본문을 한 번 돈 것과 같은 일을 같은 순서로 한다.
        fb = sta._full_buffer_acs
        if len(fb) == 1:
            ac = fb[0]
            edcaf = sta.edcafs[ac]
            if not edcaf.queue:
                edcaf.enqueue(self._make_frame(sta, ac, now))
        elif fb:
            edcafs = sta.edcafs
            for ac in fb:
                edcaf = edcafs[ac]
                if not edcaf.queue:
                    edcaf.enqueue(self._make_frame(sta, ac, now))

    # ------------------------------------------------------------------
    # 활성 구간 (BssConfig.activity_windows)
    # ------------------------------------------------------------------
    def restart(self, sta: STA, now: int) -> None:
        """STA의 활성 구간이 `now`에 시작된다 — 그 STA의 도착 과정을 **새로 시작**한다.

        `ActivityGate`가 비활성 → 활성 전이(합친 구간의 `start`)마다 한 번 부른다. 지우는 것:

          - 업링크 플로우의 대기 도착·평행이동량 (`(sta.id, idx)` 키) — 비활성 동안 뽑지
            않은 도착을 메울 수 없으므로(난수를 뽑지 않는다는 규칙) 이어 붙이지 않고 끊는다.
          - 그 STA를 목적지로 하는 다운링크 플로우의 같은 상태 (`(dest, idx)` 키).
          - legacy AC_VO 도착의 다음 시각 (`next_vo_arrival`).

        그리고 시각 원점을 `now`로 둔다(`_origins`). 다음 `step`에서 각 도착 과정은 t=0에서
        시작할 때와 **같은 순서로** 다시 뽑는다 — 위상 오프셋(디더)을 새로 뽑고, 첫 도착은
        `now + 오프셋`(UniformPeriodFlow·legacy AC_VO) 또는 `now + start_offset + 오프셋`
        (CbrFlow)이다. 난수는 그 STA의 스트림을 **이어서** 쓴다(스트림은 되감지 않는다).
        full buffer는 상태가 없어 지울 것이 없다 — 다음 `step`에서 큐가 비어 있으면 채운다.

        큐에 든 프레임은 건드리지 않는다(비활성 동안 자연히 빠진 나머지 포함).
        """
        sid = sta.id
        self._origins[sid] = now
        for pending_map, offsets in (
            (self._flow_pending, self._flow_offsets),
            (self._dl_pending, self._dl_offsets),
        ):
            for key in [k for k in pending_map if k[0] == sid]:
                del pending_map[key]
                offsets.pop(key, None)
        sta.next_vo_arrival = None

    # ------------------------------------------------------------------
    # 플로우 경로
    # ------------------------------------------------------------------
    def _flow_step(
        self,
        sta: STA,
        now: int,
        flows: tuple,
        key_base: int | None = None,
        pending_map: dict | None = None,
        offsets: dict | None = None,
        rng: random.Random | None = None,
        rx: int | None = None,
    ) -> None:
        """플로우별로 만기된 도착을 전부 enqueue한다.

        `now`까지 도착한 것을 **한 틱에 모두** 넣는다. 버스트(같은 시각의 도착 여러
        개)와 주기가 1us보다 짧은 플로우가 그대로 표현된다.

        STA별 위상 오프셋은 이 (sta, flow) 쌍을 **처음 볼 때 한 번** 추첨하고
        (`_sta_offset`), 이후 모든 도착에 같은 값이 적용된다 (`_draw`).

        뒤쪽 인자 다섯은 **다운링크(AP -> STA) 플로우가 같은 본문을 쓰기 위한
        것**이다 (§10.3 T3). 업링크는 전부 생략하고 부르며, 그때의 값이 곧 이
        함수가 원래 쓰던 값들이다 (`key_base=sta.id`, 업링크 pending/offset 맵,
        `streams.traffic(sta.id)`, `rx=None` → 자기 AP). 다운링크는 목적지 STA로
        키와 스트림을 잡고 `rx`에 목적지를 넣는다 — 본문을 복제하면 두 경로가
        갈라지므로 인자로 받는다.
        """
        if key_base is None:
            key_base = sta.id
        if pending_map is None:
            pending_map = self._flow_pending
        if offsets is None:
            offsets = self._flow_offsets
        if rng is None:
            rng = self._uplink_rng.get(sta.id)
            if rng is None:
                rng = self._uplink_rng[sta.id] = self.streams.traffic(sta.id)
        if not flows:
            # 플로우가 빈 STA(vo_flows만 설정된 BSS의 비-VO STA). 스트림은 위에서 이미 만들었다.
            return
        edcafs = sta.edcafs
        # 플로우가 하나면(1144r1 VO STA의 거의 전부) 루프 없이 부른다 — PyPy JIT에서 1원소 안쪽 루프의
        # 진입·이탈 비용(≈ 16 ns/회)을 STA-틱마다 피하는 미세 최적화(지문 유지). 같은 본문(`_flow_one`)을
        # idx 0으로 한 번 부르므로 enumerate 루프를 한 번 돈 것과 같다.
        if len(flows) == 1:
            self._flow_one(sta, now, 0, flows[0], key_base, pending_map, offsets, rng, rx, edcafs)
        else:
            for idx, flow in enumerate(flows):
                self._flow_one(sta, now, idx, flow, key_base, pending_map, offsets, rng, rx, edcafs)

    def _flow_one(
        self, sta: STA, now: int, idx: int, flow, key_base: int, pending_map: dict,
        offsets: dict, rng: random.Random, rx: int | None, edcafs: dict,
    ) -> None:
        """`_flow_step`의 플로우 하나 몫 — 예전 루프 본문 그대로다(인자는 그 루프의 지역 변수)."""
        key = (key_base, idx)
        pending = pending_map.get(key)
        if pending is None:
            # 추첨 순서 = flows 튜플 순서. STA별 스트림이라 이 순서만 고정되면
            # 오프셋은 (master seed, sta_id)만의 함수다 (CRN, rng.py).
            # 시각 원점: 활성 구간이 시작된 시각(`restart`), 없으면 0 — 0이면 기존과
            # 같은 값이다. 원점만큼 격자 전체가 뒤로 밀려, 구간 시작이 곧 그 플로우의
            # t=0이 된다(첫 도착 = 원점 + 위상 오프셋).
            offset = offsets[key] = self._origins.get(key_base, 0) + self._sta_offset(
                flow, sta, idx, rng
            )
            pending = pending_map[key] = deque(
                self._draw(flow, sta, idx, now, rng, offset)
            )
        edcaf = edcafs[flow.ac]
        while pending and pending[0][0] <= now:
            at, msdu_bytes = pending.popleft()
            edcaf.enqueue(self._make_frame(sta, flow.ac, at, msdu_bytes, rx))
            if not pending:
                # 다음 묶음은 **at보다 뒤**여야 한다. _draw가 그것을 (평행이동
                # 후 값 기준으로) 강제하므로 이 루프는 반드시 끝난다.
                # offsets 조회를 여기서 하는 이유: 재충전은 드물고, 매 틱 도는
                # 위쪽 경로에 dict 조회를 하나 더 얹지 않기 위해서다.
                pending.extend(
                    self._draw(flow, sta, idx, at + 1, rng, offsets[key])
                )

    # ------------------------------------------------------------------
    # 다운링크 (AP -> STA)
    # ------------------------------------------------------------------
    def _downlink_step(self, ap: STA, now: int, bss) -> None:
        """AP의 다운링크 도착. 목적지 STA는 `BssConfig`에서 결정론적으로 나온다.

        ## 플로우 (`BssConfig.downlink_vo_flows`)

        **VO STA 하나당 플로우 집합 하나**를 돌린다 (1144r1의 ULL 트래픽을 양방향으로
        쓸 때의 형태). 난수는 `streams.traffic_dl(목적지)` — 목적지로 키를 잡으므로
        STA 수를 바꿔도 남은 목적지의 도착 시각이 밀리지 않고, P-EDCA on/off
        비교에서 목적지별 CRN이 성립한다 (rng.py, §10.2 결정 7과 같은 이유).

        ## full buffer (`TrafficConfig.downlink_full_buffer_acs`)

        §10.2 결정 5: **목적지마다 legacy 프레임 1개**를 유지한다(큐에 그 RA가
        없으면 즉시 보충). 상향 full buffer의 "프레임 1개 = TXOP을 채운다" 관례를
        RA별로 확장한 것이다 — 크기는 전송 시점에 `_build_data_frame`이 TXOP limit
        으로 발명한다.

        **TXOP은 큐 head의 RA 하나에게만 간다.** A-MPDU 집성은 head와 같은 RA의
        **연속 prefix**만 묶으므로(§9.7.3, `sta.py::_ampdu_mpdu_sizes`), RA가 번갈아
        섞인 이 큐에서는 BA를 켜도 k=1이 된다. 즉 이 모델은 'AP가 매 TXOP마다 STA
        하나를 라운드로빈으로 서비스한다'는 단순화이며 (성공 시 그 프레임이 pop되고
        다음 틱에 큐 **뒤에** 보충되므로 순환한다), 실제 AP 스케줄러가 아니다.
        `full_buffer_on_vo_stas=False`면 VO STA는 목적지에서 빠진다
        (1144r1 "Other STA has bidirectional full buffer BE").

        ## 목적지 목록은 굳힌 튜플 (`_dl_dests`)

        위 규칙(`downlink_destinations`)으로 처음 물을 때 굳힌 튜플이다 — 예전에는 틱마다
        `range`를 새로 만들었다(원소·순서가 같아 동작은 같다). 활성 구간
        (`BssConfig.activity_windows`)이 있으면 `ActivityGate`가 구간 경계마다 **지금 활성인
        목적지만** 남긴 튜플로 갈아끼운다 — 비활성 STA를 목적지로 하는 플로우는 도착도
        추첨도 없고, full buffer는 그 RA를 보충하지 않는다. 큐에 이미 있는 그 RA의 프레임은
        그대로 나간다(비우지 않는다).
        """
        dests = self._dl_dests.get(ap.id)
        if dests is None:
            dests = self._dl_dests[ap.id] = self.downlink_destinations(bss)
        vo_dests, fb_dests = dests
        flows = bss.downlink_vo_flows
        if flows:
            streams = self.streams
            pending_map = self._dl_pending
            offsets = self._dl_offsets
            for dest in vo_dests:
                self._flow_step(
                    ap, now, flows, dest, pending_map, offsets,
                    streams.traffic_dl(dest), dest,
                )
        traffic = bss.traffic
        acs = traffic.downlink_full_buffer_acs
        if not acs:
            return
        dests = fb_dests
        edcafs = ap.edcafs
        seen_map = self._dl_fb_seen
        for ac in acs:
            edcaf = edcafs[ac]
            queue = edcaf.queue
            # **지난 보충 뒤 큐가 그대로면 건너뛴다** (미세 최적화, 지문 유지). 지난 보충이 끝났을 때
            # 목적지 튜플의 모든 RA가 큐에 있었고, 큐와 목적지가 그대로면 아래 보충은 아무것도 넣지
            # 않는다(`_make_frame`도 부르지 않는다). '그대로'의 판정은 (같은 목적지 튜플 객체, 같은 길이,
            # 같은 머리 객체)다 — EDCAF 큐를 바꾸는 연산은 `append`(enqueue)와 `popleft`(성공·재시도 폐기·
            # lifetime 폐기)뿐이고(edcaf.py), 큐에 드는 프레임은 매번 새로 만든 객체라 한 번만 들어간다.
            # 그러면 길이가 같다 = popleft 수 p와 append 수가 같고, p > 0이면 새 머리는 옛 큐의 p번째
            # 원소이거나 새로 넣은 프레임이라 옛 머리와 같은 객체일 수 없다 — 따라서 p = 0, 큐는 그대로다.
            # 틱마다 큐 전체로 집합을 만드는 비용(PyPy ≈ 0.2 µs/틱)을 피한다.
            seen = seen_map.get(id(edcaf))
            if (
                seen is not None and seen[0] is dests and seen[1] == len(queue)
                and seen[2] is queue[0]
            ):
                continue
            # 큐에 있는 RA 집합을 만들어 **없는 목적지만** 보충한다. 전송 중인
            # 프레임도 성공/폐기 전까지 큐에 남아 있으므로(`Edcaf.on_success`가
            # pop한다) 여기서 자동으로 '진행 중'으로 취급된다.
            present = {f.rx for f in queue}
            for dest in dests:
                if dest not in present:
                    edcaf.enqueue(self._make_frame(ap, ac, now, None, dest))
            seen_map[id(edcaf)] = (dests, len(queue), queue[0]) if queue else None

    @staticmethod
    def downlink_destinations(bss) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """BSS의 AP 다운링크 **전체** 목적지 — (VO 플로우 목적지, full buffer 목적지).

        `_downlink_step` 독스트링의 규칙 그대로다: 플로우는 VO STA마다(`vo_station_ids`),
        full buffer는 `full_buffer_on_vo_stas`에 따라 전원 또는 비-VO STA. 해당 트래픽이 없으면
        빈 튜플. 트래픽 설정은 런타임에 바뀌지 않으므로 한 번 굳혀도 된다(sta.py 역할 캐시와
        같은 계약).
        """
        traffic = bss.traffic
        vo = tuple(bss.vo_station_ids()) if bss.downlink_vo_flows else ()
        fb = (
            tuple(
                bss.station_ids() if traffic.full_buffer_on_vo_stas
                else bss.non_vo_station_ids()
            )
            if traffic.downlink_full_buffer_acs
            else ()
        )
        return vo, fb

    def set_downlink_destinations(
        self, ap: STA, vo_dests: tuple[int, ...], fb_dests: tuple[int, ...]
    ) -> None:
        """AP의 다운링크 목적지를 갈아끼운다 — `ActivityGate`가 구간 경계에서만 부른다."""
        self._dl_dests[ap.id] = (tuple(vo_dests), tuple(fb_dests))

    @staticmethod
    def _sta_offset(flow, sta: STA, idx: int, rng: random.Random) -> int:
        """선택적 훅 `flow.sta_offset(rng)`으로 STA별 위상 오프셋을 뽑는다.

        훅이 없으면 0이고 **rng를 건드리지 않는다** — 훅을 구현하는 플로우도
        디더가 꺼져 있으면 그래야 한다 (CbrFlow.sta_offset). 이것이 "dither 미지정
        설정은 난수 소비까지 불변"의 조건이다.
        """
        hook = getattr(flow, "sta_offset", None)
        if hook is None:
            return 0
        offset = int(hook(rng))
        if offset < 0:
            raise ValueError(
                f"STA{sta.id} flows[{idx}] ({type(flow).__name__}): "
                f"sta_offset()={offset} 는 음수일 수 없다. 오프셋은 도착 격자를 "
                "**뒤로** 미는 값이다 (FlowSource 독스트링 '선택적 훅' 참조)."
            )
        return offset

    @staticmethod
    def _draw(
        flow, sta: STA, idx: int, floor: int, rng: random.Random, offset: int = 0
    ) -> list[tuple[int, int]]:
        """`flow.next_arrivals()`를 부르고 프로토콜 계약을 검사한다.

        계약 위반을 조용히 넘기지 않는 이유: 하한보다 이른 도착을 허용하면
        `_flow_step`의 방출 루프가 진행하지 못하고 무한 루프가 된다.

        `offset`(STA별 위상 디더)이 있으면 **격자 시간**으로 물어보고(`floor -
        offset`) 돌아온 시각에 offset을 더해 절대 시간으로 옮긴다. 첫 호출의
        격자 하한은 음수일 수 있다 — CbrFlow는 `now <= start_offset_us` 분기로
        이를 첫 도착으로 처리한다 (`CbrFlow.next_arrivals`).

        **검사는 평행이동 후(절대 시간) 값으로 한다.** 상수 덧셈은 순서를
        보존하므로 오름차순·하한 계약은 이동 전후가 동치이지만, 에러 메시지의
        숫자가 시뮬레이션 시각과 같은 축에 있어야 읽을 수 있다. 하한도 절대
        시각 `floor`로 비교하므로 방출 루프의 종료 근거(도착 시각이 매 회
        증가)가 디더 아래에서도 그대로 성립한다.
        """
        arrivals = flow.next_arrivals(floor - offset, rng)
        if offset:
            arrivals = [(at + offset, msdu_bytes) for at, msdu_bytes in arrivals]
        previous = floor
        for at, msdu_bytes in arrivals:
            if at < previous:
                # floor 위반이면 방출 루프가 진행하지 못하고, 묶음 내부의 역순이면
                # 뒤쪽 도착이 조용히 한 틱 늦게 나간다. 둘 다 같은 검사로 잡는다.
                raise ValueError(
                    f"STA{sta.id} flows[{idx}] ({type(flow).__name__}): "
                    f"도착 시각 {at} < {previous}. next_arrivals()는 요청 하한"
                    f"({floor}) 이상의 시각을 **오름차순**으로 돌려줘야 한다 "
                    "(FlowSource 독스트링 참조)."
                )
            if msdu_bytes <= 0:
                raise ValueError(
                    f"STA{sta.id} flows[{idx}] ({type(flow).__name__}): "
                    f"MSDU 바이트 {msdu_bytes} 는 양수여야 한다."
                )
            previous = at
        return arrivals

    # ------------------------------------------------------------------
    # legacy 경로
    # ------------------------------------------------------------------
    def _vo_arrivals(self, sta: STA, now: int) -> None:
        if not sta.vo_enabled:
            return
        if sta.next_vo_arrival is None:
            # 첫 도착 시점을 [0, max) 에 흩뿌려 STA들이 동기화되지 않게 한다.
            # (legacy는 모든 VO STA가 t=0에서 동일 분포로 시작해 초기 구간에
            #  인위적인 동기 충돌이 생겼다.)
            # 활성 구간이 다시 시작되면(`restart`) 같은 흩뿌림을 그 시각 기준으로 한다 —
            # 원점이 없으면(기본) 0을 더하는 것이라 값도 난수 소비도 기존과 같다.
            sta.next_vo_arrival = self._origins.get(sta.id, 0) + self.streams.traffic(
                sta.id
            ).randint(0, sta.bss.traffic.vo_arrival_max)
            return
        if now < sta.next_vo_arrival:
            return
        sta.edcafs["VO"].enqueue(self._make_frame(sta, "VO", now))
        traffic = sta.bss.traffic
        sta.next_vo_arrival = now + self.streams.traffic(sta.id).randint(
            traffic.vo_arrival_min, traffic.vo_arrival_max
        )


class ArrivalSchedule:
    """활성 구간의 다음 트래픽 처리 시각을 예약하고, 그 구간의 끝을 상한으로 둔다."""

    def __init__(self, traffic: TrafficGenerator, stations: list[STA]) -> None:
        self.traffic = traffic
        self.refill: set[int] = set()
        for sta in stations:
            acs = sta.bss.traffic.downlink_full_buffer_acs if sta.is_ap else sta._full_buffer_acs
            for ac in acs:
                sta.edcafs[ac].on_dequeue = partial(self.refill.add, sta.id)

    def begin(self, targets: list[STA], now: int, stop: int) -> None:
        # 구간이 열리는 틱에는 기존 순서로 모두 호출한다. 활성화·목적지 변경과
        # 외부 run_until 경계에서 큐에 생긴 변화까지 그 틱의 트래픽 단계가 본다.
        self.targets = targets
        self.due = [now] * len(targets)
        self.next_time = now
        self.stop = stop
        self.refill.clear()

    def _next_arrival(self, sta: STA, now: int) -> int:
        traffic = self.traffic
        earliest = self.stop
        if sta.is_ap:
            for dest in traffic._dl_dests[sta.id][0]:
                for i in range(len(sta.bss.downlink_vo_flows)):
                    pending = traffic._dl_pending[dest, i]
                    if pending:
                        earliest = min(earliest, pending[0][0])
        elif sta._traffic_flow_path:
            for i in range(len(sta._traffic_flows)):
                pending = traffic._flow_pending[sta.id, i]
                if pending:
                    earliest = min(earliest, pending[0][0])
        elif sta.vo_enabled:
            # legacy 첫 추첨이 현재 시각이어도 그 호출은 enqueue 전에 반환한다.
            earliest = max(now + 1, sta.next_vo_arrival)
        return earliest

    def step(self, now: int) -> None:
        earliest = self.stop
        for i, sta in enumerate(self.targets):
            due = self.due[i]
            if due <= now or sta.id in self.refill:
                self.traffic.step(sta, now)
                due = self.due[i] = self._next_arrival(sta, now)
            earliest = min(earliest, due)
        self.refill.clear()
        self.next_time = earliest


class ActivityGate:
    """활성 구간(`BssConfig.activity_windows`)을 시뮬레이터 시각 축의 **segment**로 편다.

    `Simulator.run_until`이 segment마다 `segment(now, deadline)`을 불러 (트래픽 대상 목록,
    그 목록이 유효한 끝 시각)을 받는다. 끝 시각 = 다음 구간 경계(어느 STA든 start 또는
    end) 또는 deadline 중 이른 것 — 그래서 segment 안에서는 활성 집합이 바뀌지 않고, **틱
    루프에는 검사가 하나도 없다.** 활성 구간이 없는 설정(기본)에는 게이트가 만들어지지
    않는다(`for_stations`가 None) — 그때 `run_until`은 기존과 같은 대상 목록 하나로 돈다.

    `segment(now)`가 하는 일:

      1. 구간이 있는 non-AP STA마다 `now`에 활성인가(`spans_active_at`). 비활성이면 트래픽
         대상에서 뺀다 → `TrafficGenerator.step`이 불리지 않는다(플로우 도착·legacy AC_VO
         도착·full buffer 재충전 없음, **난수 소비 없음**).
      2. `now`가 그 STA 구간의 시작이면 `TrafficGenerator.restart`(도착 과정 재시작).
      3. 다운링크 AP의 목적지(`TrafficGenerator._dl_dests`)를 지금 활성인 목적지만 남긴
         튜플로 갈아끼운다(순서는 원래 목록 그대로).

    **각 시각에서 많아야 한 번** 불린다: segment는 적어도 한 틱을 돌고(끝 > now),
    `run_until`의 다음 호출은 직전 호출이 멈춘 시각에서 시작하므로 같은 now가 두 번 오지
    않는다. 그리고 구간 시작은 언제나 segment 경계이므로 시계가 그 시각을 지날 때 반드시 한
    번 불린다 — 재시작 시각이 `run_until`을 어디서 끊어 부르는가와 무관하다(청킹 불변).
    """

    def __init__(self, stations, traffic: TrafficGenerator) -> None:
        self._traffic = traffic
        #: 시뮬레이터의 STA 목록(순서 그대로) — 트래픽 대상 목록의 순서가 기본 경로와 같다.
        self._stations = list(stations)
        #: (STA, 정규화된 구간, 구간 시작 시각 집합) — 구간이 있는 non-AP STA만.
        self._gated: list[tuple[STA, tuple, frozenset]] = []
        for sta in self._stations:
            if sta.is_ap:
                continue
            spans = sta.bss.activity_of(sta.id)
            if spans is not None:
                self._gated.append((sta, spans, frozenset(s for s, _ in spans)))
        #: 모든 구간 경계(시작·끝)의 오름차순 — segment의 끝 후보.
        self._edges: list[int] = sorted(
            {t for _, spans, _ in self._gated for span in spans for t in span}
        )
        #: 다운링크 AP와 **전체 목적지** (`TrafficGenerator.downlink_destinations`).
        self._aps = [
            (ap, *TrafficGenerator.downlink_destinations(ap.bss))
            for ap in self._stations
            if ap.is_ap and ap._downlink_traffic
        ]

    @classmethod
    def for_stations(cls, stations, traffic: TrafficGenerator) -> "ActivityGate | None":
        """구간이 있는 STA가 하나라도 있으면 게이트, 없으면 None(= 기본 경로)."""
        gate = cls(stations, traffic)
        return gate if gate._gated else None

    def segment(self, now: int, deadline: int) -> tuple[list, int]:
        """시각 `now`부터의 (트래픽 대상 목록, segment 끝 시각). 끝 > now (deadline > now일 때)."""
        i = bisect.bisect_right(self._edges, now)
        stop = deadline if i == len(self._edges) else min(deadline, self._edges[i])
        inactive: set[int] = set()
        for sta, spans, starts in self._gated:
            if not spans_active_at(spans, now):
                inactive.add(sta.id)
            elif now in starts:
                self._traffic.restart(sta, now)
        targets = [
            s for s in self._stations
            if (s._downlink_traffic if s.is_ap else s.id not in inactive)
        ]
        traffic = self._traffic
        for ap, vo_all, fb_all in self._aps:
            traffic.set_downlink_destinations(
                ap,
                tuple(d for d in vo_all if d not in inactive),
                tuple(d for d in fb_all if d not in inactive),
            )
        return targets, stop

    def active_ids(self, now: int) -> set[int]:
        """`now`에 활성인 구간 STA의 id (진단·테스트용 — 구간 없는 STA는 싣지 않는다)."""
        return {sta.id for sta, spans, _ in self._gated if spans_active_at(spans, now)}
