"""시뮬레이션 자식 프로세스.

**시뮬레이션은 CPU 바운드 단일 스레드다** (1 µs 타임스텝, 2 s 실행에 15~40 s).
UI 스레드에서 돌리면 브라우저가 멈추므로 별도 프로세스로 보낸다. GIL 때문에
스레드로는 안 되고 프로세스여야 한다.

## 프로토콜

부모 <-> 자식은 `multiprocessing.Pipe` 하나로 dict를 주고받는다.

    부모 -> 자식   {"cmd": "run"|"pause"|"step"|"query"|"stop", ...}
    자식 -> 부모   {"type": "progress"|"reply"|"error"|"stopped", ...}

명령은 **청크 사이에서만** 처리된다. 한 청크는 `CHUNK_US`만큼 진행하고
(`Simulator.run_until()` — 에이전트 인터페이스가 쓰는 것과 같은 방식),
그 사이에 파이프를 확인한다. 청크가 작을수록 반응이 빠르고 오버헤드가 는다.

## 왜 명세(dict)를 넘기는가

macOS/Windows의 spawn 방식에서는 자식이 부모의 객체를 물려받지 않고 메인 모듈을
재import 한다. 설정 객체를 pickle로 넘기는 대신 **명세를 넘겨 자식이 만들게** 하면
재현 기록(명세 JSON)과 실행 경로가 정확히 같아진다.
"""

from __future__ import annotations

import time
import traceback
from dataclasses import asdict

from pedca_sim import Simulator

from .results import occupancy_series, results_payload, sta_extras
from .scenario import build_config

__all__ = ["worker_main", "CHUNK_US", "PROGRESS_INTERVAL_S"]

#: 한 번에 진행하는 시뮬레이션 시간 (µs). 10 STA 기준 한 청크가 대략 50~150 ms다.
CHUNK_US = 5_000
#: 진행 상황 보고 간격 (초). 매 청크마다 보내면 파이프가 넘친다.
PROGRESS_INTERVAL_S = 0.2


def _state(sim: Simulator, running: bool, target: int | None) -> dict:
    """상태 dict. **"type"을 넣지 않는다** — 질의 응답에 병합될 때
    `{"type": "reply"}`를 덮어써서 부모가 진행 보고로 오인하기 때문이다."""
    return {
        "clock_us": sim.clock,
        "sim_time_us": sim.cfg.sim_time,
        "running": running,
        "target_us": target,
        "done": sim.clock >= sim.cfg.sim_time,
        "frames_recorded": len(sim.trace.frames) if sim.trace else 0,
        "trace_truncated": bool(sim.trace and sim.trace.truncated),
    }


def _timeline(sim: Simulator, start: int, end: int, limit: int) -> dict:
    """화면 구간의 프레임만. 전부 보내면 4만 건이 파이프를 막는다."""
    if sim.trace is None:
        return {"frames": [], "receptions": [], "trace_enabled": False,
                "receptions_enabled": False,
                "start_us": start, "end_us": end, "clipped": False}
    frames = sim.trace.frames_between(start, end)
    clipped = len(frames) > limit
    frames = frames[:limit]
    ids = {f.frame_id for f in frames}
    receptions = [asdict(r) for r in sim.trace.receptions if r.frame_id in ids]
    return {
        "frames": [asdict(f) for f in frames],
        "receptions": receptions,
        "trace_enabled": True,
        # **설정을 보고 답한다.** 구간에 수신 기록이 0건인 것과 기록이 꺼진 것은
        # 다르고, 타임라인은 그 둘을 다르게 그린다 (timeline_view 독스트링).
        "receptions_enabled": bool(sim.cfg.trace.receptions),
        "start_us": start, "end_us": end,
        "clipped": clipped,
        "truncated": sim.trace.truncated,
        "summary": sim.trace.summary(),
    }


def _query(sim: Simulator, msg: dict, spec: dict) -> dict:
    kind = msg.get("kind")
    if kind == "results":
        # `cfg`와 `scenario`를 함께 넘긴다 — 프리셋 실행이면 원문 대조표와 **같은
        # KPI**를 여기서 뽑는다 (`reference.py`). 부모는 RunResult를 못 보므로
        # (파이프에 태우기엔 크다) KPI 계산은 자식의 일이다.
        return {"results": results_payload(
            sim.collect(), ac=msg.get("ac", "VO"),
            extras=sta_extras(sim.stations), cfg=sim.cfg,
            scenario=spec.get("scenario"),
        )}
    if kind == "timeline":
        return _timeline(
            sim, int(msg.get("start_us", 0)),
            int(msg.get("end_us", sim.clock or 1)),
            int(msg.get("limit", 4000)),
        )
    if kind == "occupancy":
        if sim.trace is None:
            return {"occupancy": [], "trace_enabled": False, "clock_us": sim.clock}
        return {
            "occupancy": occupancy_series(
                sim.trace.frames, sim.clock or 1, int(msg.get("bins", 200))),
            "trace_enabled": True,
            "clock_us": sim.clock,
            "truncated": sim.trace.truncated,
        }
    if kind == "trace_summary":
        return {"summary": sim.trace.summary() if sim.trace else None}
    if kind == "state":
        return _state(sim, False, None)
    raise ValueError(f"모르는 query: {kind}")


def worker_main(spec: dict, conn) -> None:  # pragma: no cover - 자식 프로세스
    """자식 프로세스의 본체. 예외는 전부 부모로 보내고 조용히 죽지 않는다."""
    try:
        sim = Simulator(build_config(spec))
    except Exception as exc:
        conn.send({"type": "error", "where": "init", "message": str(exc),
                   "traceback": traceback.format_exc()})
        conn.close()
        return

    conn.send({"type": "ready", **_state(sim, False, None)})
    running = False
    target: int | None = None
    last_report = 0.0

    while True:
        # 돌고 있으면 명령을 훑고 지나가고, 멈춰 있으면 명령을 기다린다.
        while conn.poll(0.0 if running else 0.05):
            try:
                msg = conn.recv()
            except EOFError:
                return
            cmd = msg.get("cmd")
            if cmd == "stop":
                conn.send({"type": "stopped"})
                conn.close()
                return
            if cmd == "run":
                until = msg.get("until_us")
                target = sim.cfg.sim_time if until is None else min(int(until), sim.cfg.sim_time)
                running = sim.clock < target
                conn.send({"type": "progress", **_state(sim, running, target)})
            elif cmd == "pause":
                running = False
                target = None
                conn.send({"type": "progress", **_state(sim, False, None)})
            elif cmd == "step":
                # 지정한 만큼만 진행하고 멈춘다 (한 프레임 교환을 들여다볼 때).
                step = max(1, int(msg.get("step_us", CHUNK_US)))
                sim.run_until(min(sim.clock + step, sim.cfg.sim_time))
                running = False
                conn.send({"type": "progress", **_state(sim, False, None)})
            elif cmd == "query":
                req = msg.get("req")
                try:
                    payload = _query(sim, msg, spec)
                    conn.send({"type": "reply", "req": req, **payload})
                except Exception as exc:
                    conn.send({"type": "reply", "req": req, "error": str(exc),
                               "traceback": traceback.format_exc()})

        if not running:
            continue

        try:
            sim.run_until(min(sim.clock + CHUNK_US, target or sim.cfg.sim_time))
        except Exception as exc:
            running = False
            conn.send({"type": "error", "where": "run", "message": str(exc),
                       "traceback": traceback.format_exc()})
            continue

        if target is not None and sim.clock >= target:
            running = False
            target = None
            conn.send({"type": "progress", **_state(sim, False, None)})
            last_report = time.monotonic()
        elif time.monotonic() - last_report >= PROGRESS_INTERVAL_S:
            conn.send({"type": "progress", **_state(sim, True, target)})
            last_report = time.monotonic()
