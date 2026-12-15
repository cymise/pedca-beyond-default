"""DS-CTS **수신 이벤트**의 온라인 계수기 (결정 35, 관측 v3 — DESIGN-agent-policy §7.13).

## 무엇을 세나 — 결정 35의 정의 그대로

`experiments/cwds_screen.py::ds_cts_events`(오프라인, 채널 프레임 기록 전체를 사후에 훑는다)와 **같은 정의**를
시뮬레이션이 도는 동안 증분으로 계산한다.

- 시작·끝이 같은 DS-CTS 프레임 = 같은 파형(`Frame.signal_identity`) = **이벤트 하나**. 송신자 수를 센다.
  DS-CTS는 모든 STA에서 같은 파형이라(D2.0 §37.2.2 ¶2 — non-HT duplicate 6 Mb/s, 스크램블러 시드 고정, CTS에 TA
  없음) 수신자는 동시 송신을 구별할 수 없다.
- 이벤트 구간 [s, e)와 겹치는(`start < e and s < end`) **다른 파형**의 프레임이 하나라도 있으면 수신 안 됨.
  시작·끝이 다른 DS-CTS도 다른 파형이다. AP 송신도 포함한다. 겹침은 **모든 프레임에 대해 대칭**으로 본다 —
  채널의 `overlapped` 플래그(송신 시점에 이미 올라간 프레임만 본다)는 늦게 시작한 상대를 놓친다.
- AP가 그 DS-CTS의 송신자이면 수신 안 됨(AP는 자기 송신을 받지 못한다).
- 이상적 PHY(전원 상호 가청)를 전제한다 — 오프라인 계수기와 같다.

## 어떻게 — 증분 계산이 정확한 이유

`Channel.transmit`은 프레임을 **올리는 그 틱의 시각**을 시작으로 받는다(`STA._emit`의 모든 경로가
`start_time = now`). 그래서 프레임은 시작 시각이 줄지 않는 순서로 온다. 시각 `now`에 프레임 F가 오면:

- `now` 이후에 올 프레임은 시작이 `now` 이상이므로 끝 ≤ `now`인 이벤트와 겹칠 수 없다 → 그 이벤트는 **확정**.
- 아직 확정되지 않은 이벤트(끝 > `now`)는 시작 ≤ `now` < 끝이라 F와 반드시 겹친다(같은 파형 DS-CTS 빼고).
- F가 새 DS-CTS 이벤트를 열면, 아직 공중에 있는 프레임(끝 > `now`)은 전부 그 이벤트와 겹친다.

그래서 들고 있을 것은 공중의 프레임(몇 개)과 확정 전 이벤트(몇 개)뿐이다. 프레임 기록 전체를 저장하지 않는다.

## 창 귀속 — 수신이 끝난 창

관측 창 `[start, end)`의 수는 **이벤트 끝 시각 e ∈ [start, end)**인 이벤트다. 이유: (1) 관측 시각 `end`에 확정된
이벤트만 셀 수 있다 — 시작은 창 안이고 끝이 창 밖인 이벤트의 수신 여부는 `end` 뒤의 프레임에 달려 있다.
(2) VO 지연 표본도 수신이 끝난 창에 귀속된다(`PedcaEnv._observe`·하네스 `PhaseSpec` — 끝 시각이 `end`인 수신은
틱 `end`에 처리되어 다음 창). 오프라인 `summarize_ds_cts`·`rl_series`의 100 ms 칸은 **시작 시각**으로 센다 —
둘이 갈리는 것은 경계에 걸친 이벤트(DS-CTS 길이 수십 µs)뿐이다. 이벤트 하나하나의 (시작, 끝, 송신자 수, 수신 여부)는
오프라인과 같다(tests/test_ds_cts_online.py).

## 시뮬레이션을 바꾸지 않는다

채널의 프레임 기록 슬롯(`Channel.trace`)에 `add_frame`만 가진 기록기로 끼운다. 원래 기록기(`TraceConfig(frames=True)`)가
있으면 그대로 넘겨 준다(`inner`). 기록은 읽기·셈뿐이라 난수를 뽑지 않고 제어 흐름에 닿지 않는다 — 켜고 끈 두 실행의
지문이 같다(테스트).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable

__all__ = ["DS_CTS_KIND", "DsCtsEvent", "DsCtsReceptionCounter"]

#: `FrameKind.DS_CTS.value` — 채널 기록의 `kind` 문자열.
DS_CTS_KIND = "ds_cts"


@dataclass
class DsCtsEvent:
    """DS-CTS 이벤트 하나 — 오프라인 `ds_cts_events`의 키(`start_us`·`end_us`·`senders`·`received`·`ap_overlap`)와 같다."""

    start_us: int
    end_us: int
    senders: int = 0
    #: 다른 파형의 프레임이 겹쳤는가(AP 송신 포함).
    collided: bool = False
    #: AP가 그 DS-CTS의 송신자인가.
    sender_ap: bool = False
    #: 겹친 프레임에 AP 송신이 있었거나 AP가 송신자인가(진단용 — 오프라인 `ap_overlap`).
    ap_overlap: bool = False

    @property
    def received(self) -> bool:
        return not self.collided and not self.sender_ap

    def to_dict(self) -> dict:
        return dict(start_us=self.start_us, end_us=self.end_us, senders=self.senders,
                    received=self.received, ap_overlap=self.ap_overlap)


@dataclass
class _OnAir:
    end_us: int
    is_ap: bool
    key: tuple[int, int] | None  # DS-CTS면 (시작, 끝)


@dataclass
class DsCtsReceptionCounter:
    """채널 프레임 기록 슬롯에 끼우는 결정 35 계수기 (모듈 독스트링).

    Args:
        ap_ids: AP 노드 id들.
        inner: 원래 채널 기록기(`Trace`) — 있으면 모든 프레임을 그대로 넘긴다.
        keep_events: True면 확정된 이벤트 전부를 `events`에 남긴다(시험·감사용). 기본은 창 계산에 필요한 만큼만.
    """

    ap_ids: frozenset
    inner: object | None = None
    keep_events: bool = False
    #: 확정된 이벤트 전부 (`keep_events`일 때만, 끝 시각 순 — 같은 끝이면 시작 순).
    events: list = field(default_factory=list)
    _on_air: list = field(default_factory=list)
    _pending: dict = field(default_factory=dict)
    #: 확정된 이벤트 (끝 시각, 수신 여부) — 창 셈용. `discard_before`가 앞을 버린다.
    _done: deque = field(default_factory=deque)
    _last_start: int = -1
    #: 지금까지 확정된 이벤트 수·수신 이벤트 수·받은 프레임 수 (에피소드 누적).
    finalized_events: int = 0
    finalized_received: int = 0
    frames_seen: int = 0

    def __post_init__(self) -> None:
        self.ap_ids = frozenset(self.ap_ids)

    # ------------------------------------------------------------------
    # 채널 기록기 인터페이스 (`Trace.add_frame`과 같은 이름)
    # ------------------------------------------------------------------
    def add_frame(self, record) -> None:
        """`Channel.transmit`이 부른다. `record`는 `FrameRecord`(또는 같은 속성의 객체)."""
        if self.inner is not None:
            self.inner.add_frame(record)
        now = record.start_time
        if now < self._last_start:
            # 증분 계산의 전제(모듈 독스트링)가 깨졌다 — 조용히 틀린 수를 내지 않는다.
            raise RuntimeError(
                f"DS-CTS 계수기: 프레임 시작 시각이 줄었다 ({self._last_start} → {now}) — "
                "채널이 프레임을 시작 시각 순으로 올린다는 전제가 깨졌다"
            )
        self._last_start = now
        self.frames_seen += 1
        self.advance(now)
        is_ap = record.tx in self.ap_ids
        key = (record.start_time, record.end_time) if record.kind == DS_CTS_KIND else None
        # 확정 전 이벤트는 전부 이 프레임과 겹친다 — 같은 파형(같은 키의 DS-CTS)만 빼고.
        for ev_key, ev in self._pending.items():
            if ev_key == key:
                continue
            ev.collided = True
            if is_ap:
                ev.ap_overlap = True
        if key is not None:
            ev = self._pending.get(key)
            if ev is None:
                ev = DsCtsEvent(start_us=key[0], end_us=key[1])
                # 공중의 프레임(끝 > now)은 전부 새 이벤트와 겹친다. 같은 키의 DS-CTS는 이벤트가 이미 있었을
                # 것이므로 여기 없지만, 정의를 그대로 따르려고 키로 거른다.
                others = [f for f in self._on_air if f.key != key]
                if others:
                    ev.collided = True
                    if any(f.is_ap for f in others):
                        ev.ap_overlap = True
                self._pending[key] = ev
            ev.senders += 1
            if is_ap:
                ev.sender_ap = True
                ev.ap_overlap = True
        self._on_air.append(_OnAir(record.end_time, is_ap, key))

    # ------------------------------------------------------------------
    def advance(self, now: int) -> None:
        """시각 `now`까지 확정할 수 있는 것을 확정한다 — 끝 ≤ `now`인 이벤트, 끝 ≤ `now`인 공중 프레임 제거.

        `now` 뒤에 올 프레임의 시작은 `now` 이상이라 그것들과 겹칠 수 없다(모듈 독스트링). 관측 직전에
        `now` = 시뮬레이터 시계로 부른다.
        """
        if self._on_air and any(f.end_us <= now for f in self._on_air):
            self._on_air = [f for f in self._on_air if f.end_us > now]
        if not self._pending:
            return
        ready = [key for key in self._pending if key[1] <= now]
        for key in sorted(ready, key=lambda k: (k[1], k[0])):
            ev = self._pending.pop(key)
            self._done.append((ev.end_us, ev.received))
            self.finalized_events += 1
            self.finalized_received += int(ev.received)
            if self.keep_events:
                self.events.append(ev)

    def counts(self, start_us: int, end_us: int) -> tuple[int, int]:
        """끝 시각이 `[start_us, end_us)`인 확정 이벤트의 (이벤트 수, 수신 이벤트 수).

        `end_us`까지 `advance`가 불렸어야 정확하다(그 전의 이벤트가 다 확정되어 있어야 한다) — env가
        관측 직전에 시뮬레이터 시계로 부른다. `discard_before`로 버린 범위는 셀 수 없다.
        """
        events = received = 0
        for end, ok in self._done:
            if start_us <= end < end_us:
                events += 1
                received += int(ok)
        return events, received

    def discard_before(self, start_us: int) -> None:
        """끝 시각이 `start_us`보다 이른 확정 이벤트를 창 계산용 기록에서 버린다(메모리 — 창은 앞으로만 간다)."""
        done = self._done
        while done and done[0][0] < start_us:
            done.popleft()

    def finish(self) -> None:
        """실행이 끝났다 — 남은 이벤트를 전부 확정한다(더 올 프레임이 없다). 시험·감사용."""
        self.advance(max([key[1] for key in self._pending] + [f.end_us for f in self._on_air] + [0]))

    def event_dicts(self) -> list[dict]:
        """`keep_events`로 남긴 이벤트를 오프라인 `ds_cts_events`와 같은 순서(시작, 끝)·키로."""
        return [ev.to_dict() for ev in sorted(self.events, key=lambda e: (e.start_us, e.end_us))]

    @classmethod
    def install(cls, sim, *, keep_events: bool = False) -> "DsCtsReceptionCounter":
        """시뮬레이터 채널의 기록 슬롯에 끼운다(원래 기록기는 `inner`로 이어 준다). 반환값이 계수기다."""
        ap_ids: Iterable[int] = [s.id for s in sim.stations if s.is_ap]
        counter = cls(frozenset(ap_ids), inner=sim.channel.trace, keep_events=keep_events)
        sim.channel.trace = counter
        return counter
