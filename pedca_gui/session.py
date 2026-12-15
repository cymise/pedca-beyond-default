"""세션 — 자식 프로세스 하나의 생명주기.

부모 쪽에서 자식 프로세스를 잡고, 파이프를 읽는 스레드 하나를 둔다. HTTP 핸들러가
여러 개 동시에 들어와도 파이프를 읽는 것은 그 스레드뿐이라 경합이 없다.

  진행 보고(progress) -> 최신 상태만 덮어쓴다 (밀린 것은 버려도 된다)
  질의 응답(reply)   -> req 번호로 짝을 맞춰 기다리던 요청에 넘긴다

**배치 미리보기는 세션 없이 부모에서 만든다.** 같은 명세는 같은 배치를 주므로
(seed의 함수) 부모가 그린 배치와 자식이 돌리는 배치가 같다.
"""

from __future__ import annotations

import itertools
import multiprocessing as mp
import threading
import time
import uuid

from .worker import worker_main

__all__ = ["Session", "SessionStore", "SessionError"]

#: 질의 기본 제한 시간 (초). 자식이 청크 중이면 그만큼 늦게 답한다.
DEFAULT_TIMEOUT = 30.0


class SessionError(RuntimeError):
    pass


class Session:
    def __init__(self, spec: dict, *, session_id: str | None = None,
                 ready_timeout: float = 60.0) -> None:
        self.id = session_id or uuid.uuid4().hex[:12]
        self.spec = spec
        self.created_at = time.time()
        self.state: dict = {"clock_us": 0, "running": False, "done": False}
        self.error: dict | None = None

        self._counter = itertools.count(1)
        #: 상태가 갱신될 때마다 오른다. 제어 명령이 반영됐는지 기다리는 데 쓴다 —
        #: 명령을 보내자마자 옛 상태를 돌려주면 UI가 "정지"를 표시하고
        #: 폴링이 시작되지 않는다.
        self._state_seq = 0
        self._lock = threading.Lock()
        self._replies: dict[int, dict] = {}
        self._reply_event = threading.Condition(self._lock)
        #: 자식이 시뮬레이터를 만들고 준비됐다고 알릴 때까지 기다린다.
        #: 이걸 안 기다리면 첫 제어 명령이 **자기 응답이 아니라 준비 통지**를
        #: 보고 돌아와서, 호출자가 "아직 0 µs"를 보게 된다.
        self._ready = threading.Event()
        self._closed = False

        # spawn을 명시한다 — fork는 부모의 스레드/락 상태를 물려받아
        # 교착이 생길 수 있고, macOS 기본도 spawn이다.
        ctx = mp.get_context("spawn")
        self._parent_conn, child_conn = ctx.Pipe(duplex=True)
        self.process = ctx.Process(
            target=worker_main, args=(spec, child_conn), daemon=True,
            name=f"pedca-sim-{self.id}",
        )
        self.process.start()
        child_conn.close()   # 부모 쪽 사본은 닫아야 EOF가 제대로 전달된다

        self._reader = threading.Thread(
            target=self._read_loop, name=f"pedca-reader-{self.id}", daemon=True
        )
        self._reader.start()
        # 배치가 큰 경우 수신전력 행렬을 만드는 데 잠깐 걸린다. 명세 오류도
        # 여기서 error로 올라오므로 함께 기다린다.
        self._ready.wait(ready_timeout)

    # ------------------------------------------------------------------
    def _read_loop(self) -> None:
        while True:
            try:
                if not self._parent_conn.poll(0.2):
                    if self._closed or not self.process.is_alive():
                        break
                    continue
                msg = self._parent_conn.recv()
            except (EOFError, OSError):
                break
            kind = msg.get("type")
            with self._lock:
                if kind in ("progress", "ready"):
                    self.state = {k: v for k, v in msg.items() if k != "type"}
                    self._state_seq += 1
                    self._reply_event.notify_all()
                    self._ready.set()
                elif kind == "reply":
                    self._replies[msg["req"]] = msg
                    self._reply_event.notify_all()
                elif kind == "error":
                    self.error = msg
                    self._ready.set()
                    self.state["running"] = False
                    self._reply_event.notify_all()
                elif kind == "stopped":
                    self._closed = True
                    self._ready.set()
                    self._reply_event.notify_all()
                    break
        with self._lock:
            self.state["running"] = False
            self._reply_event.notify_all()
        self._ready.set()

    # ------------------------------------------------------------------
    def _send(self, msg: dict) -> None:
        if self._closed or not self.process.is_alive():
            raise SessionError("세션이 이미 끝났다")
        try:
            self._parent_conn.send(msg)
        except (BrokenPipeError, OSError) as exc:
            raise SessionError(f"자식 프로세스와 연결이 끊겼다: {exc}") from None

    def _control(self, msg: dict, timeout: float) -> dict:
        """명령을 보내고 **자식이 반영한 상태**를 돌려준다.

        보내자마자 옛 상태를 돌려주면 호출자가 "아직 정지 중"으로 읽는다.
        자식이 청크 중이면 그 청크가 끝나야 답하므로 기다림이 생길 수 있다.
        """
        with self._lock:
            seq = self._state_seq
        self._send(msg)
        deadline = time.monotonic() + timeout
        with self._lock:
            while self._state_seq == seq and self.error is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._closed or not self.process.is_alive():
                    break
                self._reply_event.wait(min(remaining, 0.25))
        return self.snapshot()

    def run(self, until_us: int | None = None, timeout: float = 10.0) -> dict:
        return self._control({"cmd": "run", "until_us": until_us}, timeout)

    def pause(self, timeout: float = 10.0) -> dict:
        return self._control({"cmd": "pause"}, timeout)

    def step(self, step_us: int, timeout: float = 60.0) -> dict:
        return self._control({"cmd": "step", "step_us": step_us}, timeout)

    def query(self, kind: str, timeout: float = DEFAULT_TIMEOUT, **kwargs) -> dict:
        req = next(self._counter)
        self._send({"cmd": "query", "kind": kind, "req": req, **kwargs})
        deadline = time.monotonic() + timeout
        with self._lock:
            while req not in self._replies:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SessionError(f"질의 시간 초과: {kind}")
                if self._closed or not self.process.is_alive():
                    raise SessionError("자식 프로세스가 죽었다")
                self._reply_event.wait(min(remaining, 0.25))
            reply = self._replies.pop(req)
        if "error" in reply:
            raise SessionError(reply["error"])
        return {k: v for k, v in reply.items() if k not in ("type", "req")}

    def snapshot(self) -> dict:
        with self._lock:
            out = dict(self.state)
        out["session_id"] = self.id
        out["alive"] = self.process.is_alive()
        if self.error:
            out["error"] = self.error.get("message")
        return out

    def close(self) -> None:
        self._closed = True
        try:
            if self.process.is_alive():
                self._parent_conn.send({"cmd": "stop"})
                self.process.join(timeout=2.0)
        except Exception:
            pass
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=2.0)
        try:
            self._parent_conn.close()
        except Exception:
            pass


class SessionStore:
    """세션 목록. 프로세스를 들고 있으므로 상한을 둔다."""

    def __init__(self, max_sessions: int = 4) -> None:
        self.max_sessions = max_sessions
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def create(self, spec: dict) -> Session:
        session = Session(spec)
        with self._lock:
            # 오래된 것부터 정리한다 — 프로세스가 쌓이면 코어를 다 먹는다.
            while len(self._sessions) >= self.max_sessions:
                oldest = min(self._sessions.values(), key=lambda s: s.created_at)
                self._sessions.pop(oldest.id, None)
                oldest.close()
            self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise SessionError(f"모르는 세션: {session_id}")
        return session

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is not None:
            session.close()

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for s in sessions:
            s.close()

    def list(self) -> list[dict]:
        with self._lock:
            return [s.snapshot() for s in self._sessions.values()]
