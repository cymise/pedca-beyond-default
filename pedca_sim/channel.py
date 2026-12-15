"""공유 매체(채널) 모델.

수신/충돌 판정 모델 (capture effect 없음):
  STA가 프레임 F를 정상 수신하는 조건은 다음을 모두 만족할 때다.
    1. F의 송신자가 hidden node가 아니고 자기 자신도 아님
    2. [F.start, F.end) 구간 동안 자신이 송신 중이 아님
    3. [F.start, F.end) 구간에 겹치는 다른 가시 프레임이 없음

legacy 버전은 매 us마다 framelog의 모든 프레임 쌍을 O(n^2)로 비교하면서
isoverride/iserror 플래그를 갱신했는데, 판정 순서에 따라 결과가 달라지고
프레임이 framelog에 남아 누적되는 문제가 있었다. 여기서는 STA별로
'수신 중인 프레임' 집합만 유지하고 종료 시점에 한 번 판정한다.
"""

from __future__ import annotations

from typing import Iterator

from .frames import Frame
from .trace import FrameRecord, Trace


class Channel:
    """전송 중인 프레임들을 보관하는 매체."""

    def __init__(self, trace: "Trace | None" = None) -> None:
        #: 프레임 타임라인 기록기. None이면 기록하지 않는다 (trace.py 참조).
        #: 기록은 리스트 추가뿐이라 시뮬레이션 동작을 바꾸지 않는다.
        self.trace = trace
        self._active: list[Frame] = []
        self._counter = 0
        # 통계: 매체에서 실제로 겹친 전송(= 물리적 충돌) 횟수
        self.collision_events = 0
        self.transmission_count = 0
        # 누적 점유 시간(us). 겹친 전송은 각각 더해지므로 충돌이 많으면
        # 윈도우 길이를 넘을 수 있다 -> 이용률로 쓸 때는 1로 clamp한다.
        self.busy_airtime = 0
        # 같은 틱 안에서 STA마다 반복 호출되므로 1틱 캐시를 둔다.
        self._cache_time = -1
        self._cache: list[Frame] = []

    def transmit(self, frame: Frame) -> Frame:
        """프레임을 매체에 올린다. frame_id를 부여하고 그대로 반환한다."""
        if frame.end_time <= frame.start_time:
            raise ValueError(f"프레임 길이가 0 이하: {frame}")
        frame.frame_id = self._counter
        self._counter += 1
        self.transmission_count += 1
        self.busy_airtime += frame.end_time - frame.start_time
        # 동일 파형(동시 전송된 DS-CTS)끼리 겹치는 것은 충돌이 아니다.
        # Frame.signal_identity() 참조.
        identity = frame.signal_identity()
        # 이 시점에 start/end가 확정되므로 여기서 한 번만 계산해 보관한다.
        frame.identity = identity
        overlapped = any(
            frame.overlaps(other) and other.identity != identity
            for other in self._active
        )
        if overlapped:
            self.collision_events += 1
        if self.trace is not None:
            self.trace.add_frame(
                FrameRecord(
                    frame_id=frame.frame_id,
                    kind=frame.kind.value,
                    tx=frame.tx,
                    rx=frame.rx,
                    start_time=frame.start_time,
                    end_time=frame.end_time,
                    ac=frame.ac,
                    ppdu_format=frame.ppdu_format.value,
                    via_pedca=frame.via_pedca,
                    overlapped=overlapped,
                    mpdu_count=frame.mpdu_count,
                )
            )
        self._active.append(frame)
        self._cache_time = -1  # 캐시 무효화
        return frame

    def active_frames(self, now: int) -> list[Frame]:
        """지금 이 순간 매체를 점유 중인 프레임들."""
        if self._cache_time != now:
            # 프레임이 하나면 리스트 컴프리헨션(안쪽 루프) 없이 같은 내용의 새 리스트를 만든다 — 미세
            # 최적화, 지문 유지(아래 `prune` 주석과 같은 이유).
            active = self._active
            if len(active) == 1:
                f = active[0]
                self._cache = [f] if f.start_time <= now < f.end_time else []
            else:
                self._cache = [f for f in active if f.start_time <= now < f.end_time]
            self._cache_time = now
        return self._cache

    def earliest_active_start(self) -> int | None:
        """매체에 남아 있는 프레임 중 **가장 이른** start_time. 비었으면 None.

        `STA._emit`이 `_tx_intervals` 정리 경계로 쓴다 (BUG-16 검증). 아직 공중에 있는
        어떤 프레임의 프리앰블 구간 `[start, start + aRxPHYStartDelay)`도 이 시각보다
        먼저 시작할 수 없으므로, **이 시각 전에 끝난** 자기 송신 구간은 어떤 매몰
        판정에도 쓰일 수 없다 (`_preamble_overlaps_own_tx`는 `start < e`를 요구한다).
        길이 상한이 없는 프레임에도 성립하는 경계다 — 20 ms 상수와 달리.

        `_active`는 몇 개 수준이고 `_emit`은 핫패스가 아니므로 매번 훑는다
        (`prune`도 같은 리스트를 매 틱 훑는다).
        """
        if not self._active:
            return None
        return min(f.start_time for f in self._active)

    def prune(self, now: int) -> None:
        """전송이 끝난 프레임 제거.

        수신 측이 end_time 시점에 판정할 수 있도록, end_time을 지난 것만 제거한다.
        """
        # 프레임이 하나(흔한 경우)면 루프 없이 판정하고, 여럿이면 제너레이터(`any`) 대신 첫 종료 프레임에서
        # 멈추는 단순 루프를 쓴다 — PyPy JIT에서 짧은 안쪽 루프·제너레이터 비용을 틱마다 피하는 미세
        # 최적화(지문 유지). 판정(end_time <= now인 것이 하나라도 있으면 end_time > now인 것만 남긴 **새
        # 리스트**로 바꾸고 캐시를 무효화)은 그대로다.
        active = self._active
        if len(active) == 1:
            if active[0].end_time <= now:
                self._active = []
                self._cache_time = -1
            return
        for f in active:
            if f.end_time <= now:
                self._active = [f for f in active if f.end_time > now]
                self._cache_time = -1
                return

    def __iter__(self) -> Iterator[Frame]:
        return iter(self._active)

    def __len__(self) -> int:
        return len(self._active)
