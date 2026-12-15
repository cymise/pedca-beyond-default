"""프레임 타임라인 기록 — MAC 동작을 눈으로 보기 위한 것.

`Channel.prune()`이 끝난 프레임을 지우므로 시뮬레이션이 끝나면 **매체에서 무슨 일이
있었는지가 남지 않는다.** 이 모듈이 그것을 기록한다. GUI의 Gantt 타임라인,
디버깅, 특정 구간의 사후 분석에 쓴다.

## 동작을 바꾸지 않는다

기록은 **리스트에 추가하는 것뿐**이다. 난수를 소비하지 않고 제어 흐름에 개입하지
않는다. `docs/PROMPT-gui.md`의 지문 대조 절차로 증명되어 있고
`tests/test_trace.py`가 회귀를 막는다.

## 기본은 꺼져 있다

메모리 때문이다. 2 s · 10 STA 실행에서 프레임이 약 4만 건이고, 수신 기록까지 켜면
수신자 수만큼 곱해진다(11배). GUI처럼 짧게 돌리는 용도에는 문제없지만 긴 스윕에서
켜두면 곤란하다. `TraceConfig.max_frames`로 상한을 둘 수 있다.

## 기록하지 않는 것

**STA의 시각별 상태**(백오프 잔량, NAV, busy)는 기록하지 않는다. µs마다 STA 수만큼
쌓이면 감당이 안 된다. 그건 `Simulator.run_until()`로 원하는 간격만큼 진행시키며
**호출자가 직접 샘플링**하는 편이 낫다 — 에이전트 인터페이스(`agent/env.py`)가
쓰는 방식이 그것이다.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

__all__ = ["FrameRecord", "ReceptionRecord", "Trace"]


@dataclass(frozen=True)
class FrameRecord:
    """매체에 올라간 프레임 하나. `Channel.transmit()`에서 기록한다."""

    frame_id: int
    kind: str
    tx: int
    rx: int
    start_time: int
    end_time: int
    ac: str | None
    ppdu_format: str
    via_pedca: bool
    #: 전송 시점에 **다른 파형**과 겹쳤는가. 동일 파형(동시 DS-CTS)은 겹침이 아니다.
    overlapped: bool
    #: 이 PPDU에 담긴 MPDU 수 (§9.7.3). 1이면 단일 MPDU, 2 이상이면 A-MPDU다.
    #: 기본값이 있으므로 기존 기록·골든 비교는 영향받지 않는다.
    mpdu_count: int = 1

    @property
    def duration(self) -> int:
        return self.end_time - self.start_time


@dataclass(frozen=True)
class ReceptionRecord:
    """수신자 한 명이 프레임 하나를 어떻게 받았는가.

    "AP가 이 RTS를 못 들었다" 같은 질문에 답하는 기록이다. 프레임당 수신자 수만큼
    생기므로 별도 플래그로 켠다.
    """

    frame_id: int
    receiver: int
    decoded: bool
    #: precise 에서만 채워진다 (worst-segment SINR). 그 외에는 None.
    sinr_db: float | None = None


@dataclass
class Trace:
    frames: list[FrameRecord] = field(default_factory=list)
    receptions: list[ReceptionRecord] = field(default_factory=list)
    #: 상한에 걸려 버려진 기록 수. 0이 아니면 타임라인이 **잘려 있다**.
    dropped_frames: int = 0
    dropped_receptions: int = 0
    max_frames: int | None = None

    # ------------------------------------------------------------------
    def add_frame(self, record: FrameRecord) -> None:
        if self.max_frames is not None and len(self.frames) >= self.max_frames:
            self.dropped_frames += 1
            return
        self.frames.append(record)

    def add_reception(self, record: ReceptionRecord) -> None:
        if self.max_frames is not None and len(self.receptions) >= self.max_frames:
            self.dropped_receptions += 1
            return
        self.receptions.append(record)

    # ------------------------------------------------------------------
    @property
    def truncated(self) -> bool:
        return bool(self.dropped_frames or self.dropped_receptions)

    def frames_between(self, start: int, end: int) -> list[FrameRecord]:
        """[start, end) 구간과 겹치는 프레임. GUI가 화면 구간만 그릴 때 쓴다."""
        return [f for f in self.frames if f.start_time < end and start < f.end_time]

    def receptions_of(self, frame_id: int) -> list[ReceptionRecord]:
        return [r for r in self.receptions if r.frame_id == frame_id]

    def transmitters(self) -> list[int]:
        """타임라인의 행(row)이 될 송신자 목록."""
        return sorted({f.tx for f in self.frames})

    def summary(self) -> dict:
        by_kind: dict[str, int] = {}
        for f in self.frames:
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        return {
            "frames": len(self.frames),
            "receptions": len(self.receptions),
            "overlapped": sum(1 for f in self.frames if f.overlapped),
            "by_kind": by_kind,
            "truncated": self.truncated,
            "dropped_frames": self.dropped_frames,
            "dropped_receptions": self.dropped_receptions,
        }

    def to_dict(self) -> dict:
        return {
            "frames": [asdict(f) for f in self.frames],
            "receptions": [asdict(r) for r in self.receptions],
            "summary": self.summary(),
        }

    def to_json(self, **kwargs) -> str:
        kwargs.setdefault("ensure_ascii", False)
        return json.dumps(self.to_dict(), **kwargs)
