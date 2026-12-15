"""EDCAF (EDCA Function) 상태 머신과 슬롯 경계 판정.

legacy 버전의 핵심 문제와 수정:

  [문제 1] AC별로 `slot_timers[ac]`를 1us씩 감산하는 카운트다운 방식.
    매체가 busy인 동안 매 us마다 AIFS[ac]로 재설정하는데, 이 재설정이
    `if self.queues[ac]:` 안에 있어서 큐가 빈 AC는 타이머가 갱신되지 않았다.
    그 상태에서 프레임이 들어오면 낡은 타이머 값으로 백오프가 진행된다.
    또 `self.slot_timers = AIFS.copy()`로 dict 자체를 통째로 교체하는 코드가
    있어서 AC별 상태가 한꺼번에 날아갔다.

  [수정 1] 카운트다운을 없애고 '매체가 마지막으로 idle이 된 시각(idle_since)'
    하나만 유지한다. 슬롯 경계는 idle_since로부터 계산한다.
      slot boundary k  <=>  now == idle_since + IFS[ac] + k * aSlotTime
    STA 전체가 시각 하나만 공유하므로 AC별 타이머가 어긋날 수 없다.

  [문제 2] 백오프 카운터를 -1까지 감산하고 -1에서 전송 판정을 했는데,
    전송 후 카운터를 초기화하지 않는 경로가 있어서 -1에 머무른 채
    매 슬롯마다 전송 조건이 참이 되는 상태에 빠졌다.
    (원본 주석: "버그! 백오프 카운터를 reinvoke 안되게 만드는 문제점이 어딘가 존재함!")

  [수정 2] 백오프 카운터는 항상 0 이상. 슬롯 경계에서 0이면 전송, 아니면 1 감산.
    전송 경로가 끝나면 반드시 invoke_backoff()를 거치도록 STA 쪽에서 강제한다.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from .config import TimingConfig
from .frames import Frame


@dataclass
class MediumView:
    """한 STA가 보는 매체 상태.

    물리 CS와 가상 CS(NAV)를 합쳐 busy/idle을 판정하고,
    idle이 시작된 시각을 기록한다.
    """

    idle_since: int = 0
    busy: bool = False
    # 지금 idle 구간에 EIFS를 적용해야 하는가
    use_eifs: bool = False
    # 현재 busy 구간에서 마지막 수신이 오류(FCS 실패 또는 PHY 오류)였는가
    last_rx_error: bool = False

    def update(self, now: int, busy: bool) -> None:
        if not busy and self.busy:
            # busy -> idle 전이. 이 시점부터 IFS 카운트를 시작하고,
            # **이 busy 구간이 어떻게 끝났는지**로 다음 IFS를 정한다.
            #   802.11-2020 §10.23.2.4 a) FCS 정상 수신 -> AIFS
            #                        b) FCS 오류 또는 PHY-RXEND(RXERROR) -> EIFS-DIFS+AIFS
            # 이렇게 하면 §10.3.2.3.7의 재동기화("EIFS 도중 정상 프레임을 받으면
            # EIFS 종료")도 자동으로 성립한다 — 새 프레임이 busy를 만들고,
            # 그 busy가 정상 수신으로 끝나면 다음 IFS가 AIFS가 되기 때문이다.
            self.idle_since = now
            self.use_eifs = self.last_rx_error
            self.last_rx_error = False
        self.busy = busy

    def idle_elapsed(self, now: int) -> int:
        return -1 if self.busy else now - self.idle_since

    def is_slot_boundary(self, now: int, ifs: int, slot_time: int) -> bool:
        """지금이 IFS 경과 후 k번째 슬롯 경계인지."""
        if self.busy:
            return False
        elapsed = now - self.idle_since
        if elapsed < ifs:
            return False
        return (elapsed - ifs) % slot_time == 0


@dataclass
class Edcaf:
    """AC 하나에 대응하는 EDCA Function."""

    ac: str
    aifsn: int
    cwmin: int
    cwmax: int
    short_retry_limit: int
    # 이 EDCAF 전용 난수 스트림. (STA, AC) 단위로 분리되어 있어
    # 다른 STA/AC의 난수 소비가 이 EDCAF의 백오프 수열을 밀지 않는다.
    # pedca_sim/rng.py 참조.
    rng: random.Random
    #: dot11EDCATableMSDULifetime (us). None이면 미적용 —
    #: expire_lifetime()이 즉시 반환하므로 기존 동작이 그대로다.
    lifetime_us: int | None = None
    #: 이 AC에 BlockAck agreement가 있는가 (§9.7.3). True면 egress가 A-MPDU 집성이 되고,
    #: **frame retry count가 증가하지 않는다** (§10.23.2.12.1 ¶1) — on_failure 참조.
    #:
    #: 이 큐에서 프레임이 나가는 경로가 **딱 둘**로 줄어든다:
    #:   1. `on_success(now, count=k)` — A-MPDU 전체 성공 시 k개 popleft
    #:   2. `expire_lifetime(now)`     — MSDU lifetime 만료 (§10.25.6.7.1 ¶3)
    #: retry-limit 폐기(`tx_dropped`)는 발생하지 않는다. 그래서 `EdcaConfig`가
    #: BA를 켤 때 lifetime을 함께 요구한다 — 없으면 실패 프레임이 영원히 잔류한다.
    block_ack: bool = False

    #: **바꾸는 연산은 `append`(enqueue)와 `popleft`뿐이고 같은 프레임을 두 번 넣지 않는다** — 이 계약에
    #: `TrafficGenerator._downlink_step`의 보충 건너뛰기(`_dl_fb_seen`: 큐 길이·머리 객체가 같으면 큐도 같다)가
    #: 기댄다(미세 최적화, perf-micro). `appendleft`(재삽입)·`remove`·`del`·`clear`·`insert`·다른 deque로 바꿔
    #: 끼우기를 더하려면 그 건너뛰기를 먼저 고칠 것.
    queue: deque[Frame] = field(default_factory=deque)
    backoff: int | None = None
    cw: int = -1
    qsrc: int = 0
    # P-EDCA contention 중에는 AC_VO를 제외한 EDCAF가 정지한다.
    # (D2.0 §37.2.2 ¶2: backoff counter, CWmin, CWmax, QSRC 모두 보존)
    suspended: bool = False

    # 통계
    tx_success: list[Frame] = field(default_factory=list)
    tx_dropped: list[Frame] = field(default_factory=list)
    #: MSDU lifetime 초과로 폐기된 프레임. tx_dropped(재시도 한도 초과)와 **분리**한다 —
    #: 폐기 근거 조문이 다르고(§10.23.2.12.1 ¶2 lifetime vs. retry limit),
    #: 기존 drop 지표의 의미를 바꾸면 발표된 결과와의 비교가 끊긴다.
    tx_lifetime_dropped: list[Frame] = field(default_factory=list)
    internal_collisions: int = 0
    external_failures: int = 0

    # 포화 큐에만 인스턴스별로 설치한다. 큐에서 빠진 다음 트래픽 단계에 보충한다.
    on_dequeue: Callable[[], None] | None = field(default=None, init=False, repr=False, compare=False)

    def _pop_head(self) -> Frame:
        frame = self.queue.popleft()
        if self.on_dequeue is not None:
            self.on_dequeue()
        return frame

    def __post_init__(self) -> None:
        if self.cw < 0:
            self.cw = self.cwmin

    # ------------------------------------------------------------------
    # 큐
    # ------------------------------------------------------------------
    def has_frame(self) -> bool:
        return bool(self.queue)

    def head(self) -> Frame:
        return self.queue[0]

    def enqueue(self, frame: Frame) -> None:
        self.queue.append(frame)

    def expire_lifetime(self, now: int) -> int:
        """MSDU lifetime이 지난 프레임을 폐기한다. 폐기한 개수를 반환한다.

        IEEE P802.11REVmf D2.1 §10.23.2.12.1 ¶1–¶2:

            QoS STA는 MSDU가 MAC에 전달된 시점부터 **transmit MSDU timer**를
            유지하고, 그 값이 해당 AC의 dot11EDCATableMSDULifetime을 초과하면
            그 MSDU의 재시도를 중단하고 **폐기**한다.

        `lifetime_us`가 None이면 미적용이므로 아무것도 하지 않고 0을 반환한다.
        (기본 설정에서 이 함수의 비용은 이 검사 하나다.)

        **lazy 검사다.** 표준의 타이머는 만료 순간에 폐기하지만, 여기서는 채널
        접근 시점(`sta.py::_channel_access`)에만 검사한다. 만료 시각과 실제 폐기
        시각의 차이는 다음 접근 시도까지이고, 폐기된 프레임은 어차피 전송되지
        않으므로 관측 가능한 차이는 폐기 시각 기록(`end_time`)뿐이다. 매 µs마다
        전 STA·전 AC의 큐 헤드를 보는 비용을 피하기 위한 선택이다.

        **큐 앞에서부터 보는 prefix 검사로 완전하다.** 큐가 FIFO이고 enqueue_time이
        단조 증가하므로, 헤드가 아직 살아 있으면 그 뒤도 전부 살아 있다. 따라서
        조건이 처음 깨지는 지점에서 멈추면 되고, 큐 전체를 훑을 필요가 없다.

        **QSRC는 건드리지 않는다.** 폐기는 §10.23.2.12.1(MSDU 단위)이고 QSRC 갱신은
        §10.23.2.2 ¶3(AC 단위 실패 처리)이라 소관이 다르다. lifetime 만료는 전송
        실패가 아니므로 CW/QSRC를 움직일 근거가 없다 (on_failure의 주석 참조).
        백오프도 재개시하지 않는다 — 큐가 비면 EDCAF는 슬롯 경계 처리에서 빠지고,
        새 프레임이 들어올 때 `ensure_backoff`가 처리한다.
        """
        lifetime = self.lifetime_us
        if lifetime is None:
            return 0
        queue = self.queue
        dropped = 0
        while queue and now - queue[0].enqueue_time >= lifetime:
            frame = self._pop_head()
            frame.end_time = now
            self.tx_lifetime_dropped.append(frame)
            dropped += 1
        return dropped

    # ------------------------------------------------------------------
    # 백오프 절차 (802.11-2020 10.23.2.2)
    # ------------------------------------------------------------------
    def aifs(self, timing: TimingConfig) -> int:
        return self.aifsn * timing.slot_time + timing.sifs_time

    def eifs(self, timing: TimingConfig) -> int:
        """EIFS − DIFS + AIFS[AC] = aSIFSTime + AckTxTime + AIFS[AC] (§10.23.2.4 b), §10.3.7 식 (10-7)).

        AckTxTime은 **최저 필수 전송률의 Ack 길이**(`timing.eifs_ack_tx_time`, 표준 44 µs)다 —
        응답 길이 `ack_tx_time`과 다른 양이다(감사 §3.2). 재현 프리셋은 옛 값 32를 넣는다.
        """
        return timing.eifs_minus_difs() + self.aifs(timing)

    def ifs(self, timing: TimingConfig, use_eifs: bool) -> int:
        return self.eifs(timing) if use_eifs else self.aifs(timing)

    def invoke_backoff(self) -> None:
        """현재 CW로 랜덤 백오프를 뽑는다."""
        self.backoff = self.rng.randint(0, self.cw)

    def reset_cw(self) -> None:
        self.cw = self.cwmin
        self.qsrc = 0

    def double_cw(self) -> None:
        self.cw = min(2 * (self.cw + 1) - 1, self.cwmax)

    def pop_success(self, now: int, count: int = 1) -> None:
        """큐 앞에서 `count`개를 성공 기록으로 옮긴다. **경쟁 상태는 건드리지 않는다.**

        성공/지연은 반드시 '큐에 들어있던 프레임'을 기준으로 기록해야 한다.
        TXOP에서 실제로 나간 PPDU는 길이 계산을 위해 새로 만든 별개의 객체이므로,
        그쪽을 기록하면 큐가 영원히 비지 않는다.

        `count`는 A-MPDU에 실려 나간 MPDU 수다 (§9.7.3). BlockAck 하나가 그 전부를
        확인하므로 k개를 한꺼번에 pop한다 — **전체 성공/전체 실패 근사**이며, 담을 때
        큐의 **연속 prefix**만 담았기 때문에 popleft × k와 정확히 대응한다
        (`sta.py::_ampdu_mpdu_sizes` 참조).

        각 MSDU의 지연은 자기 `enqueue_time` 기준으로 따로 계산된다 —
        같은 A-MPDU에 실려도 큐에 들어온 시각이 다르므로 지연도 다르다.

        **CW/QSRC 초기화와 post-backoff를 여기서 하지 않는 이유**: §10.23.2.2 ¶3의
        reason b)는 "성공적인 TXOP의 **종료**"를 백오프 개시 사유로 든다. TXOP 하나가
        frame exchange sequence 여러 개를 담을 수 있으므로(§10.23.2.8, `multi_exchange`),
        '교환 하나가 성공했다'와 'TXOP이 끝났다'는 다른 사건이다. 교환마다 백오프를
        뽑으면 TXOP 한 번에 난수를 k번 소비하고 마지막 것만 남는다. 두 사건이 항상
        일치하는 단일 교환 경로는 `on_success`가 둘을 묶어 준다.
        """
        queue = self.queue
        for _ in range(count):
            if not queue:
                break
            frame = self._pop_head()
            frame.end_time = now
            self.tx_success.append(frame)

    def on_success(self, now: int, count: int = 1) -> None:
        """**교환 하나 = TXOP 하나**인 경로의 성공 처리.

        `pop_success` + QSRC/CW 초기화 + post-backoff(§10.23.2.2 ¶3 reason b)를 한 번에
        한다. TXOP당 교환이 하나뿐이면 두 사건이 같은 시점이므로 묶어도 된다.
        다중 교환 경로는 이 둘을 따로 부른다 (`pop_success` 독스트링 참조).
        """
        self.pop_success(now, count)
        self.reset_cw()
        self.invoke_backoff()

    def defer_without_penalty(self) -> None:
        """P-EDCA DS-CTS 전송 때문에 양보하는 EDCAF의 백오프 재개시.

        D2.0 §37.2.2 ¶2는 "shall invoke the backoff procedure"라고만 하고,
        10.23.2.4의 내부 충돌처럼 "as though an internal collision occurred"라고
        하지 않는다. 따라서 QSRC/CW는 건드리지 않는다.
        (증가시키면 자기 자신의 P-EDCAF에 계속 밀린 AC_VO 프레임이
         retry limit으로 폐기되는 비정상 동작이 생긴다.)
        """
        self.invoke_backoff()

    def on_failure(self, now: int, internal: bool = False) -> bool:
        """전송 실패(외부 충돌/응답 없음/내부 충돌) 처리.

        재시도 카운터는 **두 개**다. IEEE P802.11REVmf D2.1 §10.23.2.12.1 ¶0–¶1:
        QoS STA는 MSDU(또는 A-MSDU)별 **frame retry count**와 AC별 **QSRC[AC]**를
        별개로 유지한다. 둘은 역할이 다르다.

          - 폐기 (§10.23.2.12.1 ¶2): frame retry count가 dot11ShortRetryLimit에
            도달하면 그 MSDU를 버린다. (MSDU lifetime 초과도 폐기 사유이며 그쪽은
            `expire_lifetime`이 맡는다.) **QSRC는 폐기 조건이 아니다.**
          - CW 갱신 (§10.23.2.2 ¶3): 실패 시
                QSRC[AC] < dot11ShortRetryLimit -> QSRC += 1,
                                        CW = min(CWmax, 2^QSRC * (CWmin+1) - 1)
                그 외                            -> QSRC = 0, CW = CWmin
            즉 QSRC는 한도에서 **wrap**할 뿐, 프레임을 버리지 않는다.
            (성공적인 TXOP 종료 시에도 QSRC = 0, CW = CWmin — on_success 참조.)

        분리 이전 코드는 QSRC 하나로 폐기까지 판정했다. 지금의 egress는 head 하나가
        끝날 때까지 다음 프레임을 내보내지 않는 blocking 구조이고, 폐기든 성공이든
        head를 pop할 때 QSRC가 0으로 돌아가므로 head의 frame retry count와 QSRC[AC]가
        항상 같이 움직인다. 그래서 wrap 시점 = 폐기 시점이 되어 기본 설정의 관측
        동작은 분리 전후가 동일하다. 두 카운터가 실제로 갈라지는 것은 BA agreement
        하의 전송이다 — §10.23.2.12.1 ¶1에 따라 그때는 frame retry count가 증가하지
        않고 QSRC만 오른다. `block_ack`가 그 분기다.

        **BA agreement 하 (`block_ack=True`)**: §10.23.2.12.1 ¶1은 frame retry count를
        "BA agreement **밖**의 MSDU/A-MSDU"에 대해서만 유지·증가시킨다고 규정한다.
        따라서 카운터도 오르지 않고 retry-limit 폐기도 일어나지 않는다. 남는 폐기
        경로는 lifetime뿐이다 (§10.25.6.7.1 ¶3: "shall not retransmit an MPDU after
        that MPDU's appropriate lifetime limit"). 위에서 분리해 둔 두 카운터가 실제로
        갈라지는 지점이 여기다.

        **QSRC/CW/백오프는 BA 여부와 무관하다.** §10.23.2.2 ¶3은 BA를 조건으로 달지
        않는다 — 초기 PPDU가 응답을 못 받으면 QSRC가 오르고 CW가 배증한다. 그래서
        11bn P-EDCA의 QSRC[AC_VO] 게이트(D2.0 §9.4.2.360.3)도 BA 모드에서 그대로
        동작한다.

        Returns:
            프레임이 retry limit 도달로 폐기되었으면 True. BA 하에서는 항상 False다.
        """
        if internal:
            self.internal_collisions += 1
        else:
            self.external_failures += 1

        # QSRC[AC]는 BA 여부와 무관하게 오른다 (§10.23.2.2 ¶3).
        self.qsrc += 1

        dropped = False
        if not self.block_ack:
            # frame retry count는 이 실패로 폐기되는 경우까지 포함해 매 실패마다
            # 오른다 (§10.23.2.12.1 ¶2의 "reaches" 판정 기준).
            if self.queue:
                self.queue[0].retry_count += 1
            # 폐기는 frame retry count로만 판정한다 (§10.23.2.12.1 ¶2).
            if self.queue and self.queue[0].retry_count >= self.short_retry_limit:
                frame = self._pop_head()
                frame.end_time = now
                self.tx_dropped.append(frame)
                dropped = True

        # CW/QSRC 갱신은 QSRC로만 판정한다 (§10.23.2.2 ¶3). 한도에 닿으면 wrap.
        if self.qsrc >= self.short_retry_limit:
            self.reset_cw()  # QSRC = 0, CW = CWmin
        else:
            self.double_cw()
        self.invoke_backoff()
        return dropped

    # ------------------------------------------------------------------
    # 슬롯 경계 처리
    # ------------------------------------------------------------------
    def ready_to_transmit(self) -> bool:
        """슬롯 경계에서 백오프가 0이라 전송을 시도할 상태인지."""
        return not self.suspended and self.has_frame() and self.backoff == 0

    def decrement(self) -> None:
        """슬롯 경계에서 백오프를 1 감산한다. 절대 음수가 되지 않는다."""
        if self.backoff is not None and self.backoff > 0:
            self.backoff -= 1

    def ensure_backoff(self, medium_idle_long_enough: bool) -> None:
        """전송할 프레임이 생겼는데 백오프가 없으면 백오프를 건다.

        802.11-2020 10.23.2.4: 프레임 도착 시점에 매체가 AIFS[AC] 이상
        idle이었다면 백오프 없이 바로 전송할 수 있다.
        """
        if self.backoff is not None or not self.has_frame():
            return
        if medium_idle_long_enough:
            self.backoff = 0
        else:
            self.invoke_backoff()
