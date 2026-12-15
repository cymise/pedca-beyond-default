"""HTTP 서버 — 표준 라이브러리 `http.server`만 쓴다.

**localhost 전용이다.** 인증이 없으므로 기본 주소는 127.0.0.1이고, 다른 주소로
열려면 명시적으로 `--host`를 줘야 한다 (그때 경고를 띄운다).

## 엔드포인트

    GET  /                          UI
    GET  /static/*                  정적 파일
    POST /api/preview               명세 -> 배치 SVG + 표 (시뮬레이션 안 돌림)
    POST /api/figure?format=svg|pdf 그림 내보내기 (배치/타임라인/지연분포)
    GET  /api/defaults              기본 명세 · 프리셋 · 폼 메타(시뮬레이터 기본값)
    POST /api/scenario              시나리오 프리셋 -> 명세(역전개) + 원문 대조표
    POST /api/session               세션 생성 (자식 프로세스 시작)
    GET  /api/session               세션 목록
    POST /api/session/{id}/control  run / pause / step
    GET  /api/session/{id}/state    진행 상황
    GET  /api/session/{id}/results  지표
    GET  /api/session/{id}/timeline 구간 프레임 (+ Gantt SVG)
    DELETE /api/session/{id}        종료

명세(spec)는 어디서나 같은 dict다 (`scenario.py`). 저장해 두면 그 실행을 그대로
되살릴 수 있다.
"""

from __future__ import annotations

import json
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .chart_view import latency_chart, occupancy_chart
from .figures import build_preview, placement_figure, preview_payload
from .placement_view import PlacementOptions
from .presets import PRESETS
from .reference import SCENARIO_PRESETS, reference_table, scenario_spec
from .render_pdf import render_pdf
from .render_svg import render_svg
from .scenario import DEFAULT_SPEC, SpecError, form_meta
from .session import SessionError, SessionStore
from .timeline_view import TimelineOptions, render_timeline

__all__ = ["make_server", "serve"]

STATIC_DIR = Path(__file__).parent / "static"
#: 요청 본문 상한 (바이트). 명세는 몇 KB면 충분하다.
MAX_BODY = 1 << 20

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}


def _placement_options(opt: dict, spec_lang: str = "ko") -> PlacementOptions:
    o = PlacementOptions()
    for key, value in (opt or {}).items():
        if hasattr(o, key) and value is not None:
            current = getattr(o, key)
            if isinstance(current, bool):
                setattr(o, key, bool(value))
            elif isinstance(current, float):
                setattr(o, key, float(value))
            elif key == "selected":
                setattr(o, key, None if value in ("", None) else int(value))
            else:
                setattr(o, key, value)
    o.lang = (opt or {}).get("lang", spec_lang)
    return o


class Handler(BaseHTTPRequestHandler):
    server_version = "pedca-gui"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------
    @property
    def store(self) -> SessionStore:
        return self.server.store

    def log_message(self, fmt, *args):  # 요청 로그는 조용히 (필요하면 -v)
        if getattr(self.server, "verbose", False):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str,
              extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str, **extra) -> None:
        self._json({"error": message, **extra}, status=status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise SpecError("요청 본문이 너무 크다")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SpecError(f"JSON 파싱 실패: {exc}") from None
        if not isinstance(data, dict):
            raise SpecError("요청 본문은 객체여야 한다")
        return data

    # ------------------------------------------------------------------
    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        url = urlparse(self.path)
        path = url.path
        query = parse_qs(url.query)
        try:
            if method == "GET" and path in ("/", "/index.html"):
                return self._static("index.html")
            if method == "GET" and path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if method == "GET" and path == "/api/defaults":
                return self._json({
                    "spec": DEFAULT_SPEC,
                    "presets": PRESETS,
                    # 원문 재현 프리셋은 파라미터 폼이 딸린다 (reference.py).
                    "scenario_presets": SCENARIO_PRESETS,
                    # AC 목록·EdcaConfig 기본값 등을 브라우저가 자기 코드에 적어
                    # 두면 시뮬레이터가 바뀔 때 조용히 갈라진다.
                    "form": form_meta(),
                })
            if method == "POST" and path == "/api/scenario":
                return self._scenario()
            if method == "POST" and path == "/api/preview":
                return self._preview()
            if method == "POST" and path == "/api/figure":
                return self._figure(query)
            if path == "/api/session" and method == "POST":
                return self._session_create()
            if path == "/api/session" and method == "GET":
                return self._json({"sessions": self.store.list()})
            if path.startswith("/api/session/"):
                return self._session_route(method, path, query)
            self._error(404, f"없는 경로: {path}")
        except SpecError as exc:
            self._error(400, str(exc))
        except SessionError as exc:
            self._error(409, str(exc))
        except BrokenPipeError:
            pass
        except Exception as exc:  # pragma: no cover - 예상 못 한 것
            self._error(500, str(exc), traceback=traceback.format_exc())

    # ------------------------------------------------------------------
    def _static(self, name: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            return self._error(404, f"없는 파일: {name}")
        body = target.read_bytes()
        self._send(200, body, _CONTENT_TYPES.get(target.suffix, "application/octet-stream"))

    # ------------------------------------------------------------------
    def _preview(self) -> None:
        data = self._body()
        pv = build_preview(data.get("spec"))
        opt = _placement_options(data.get("options"))
        fig = placement_figure(pv, opt)
        payload = preview_payload(pv)
        payload["svg"] = render_svg(fig, inline=True)
        payload["figure_notes"] = fig.notes
        self._json(payload)

    def _scenario(self) -> None:
        """시나리오 프리셋 -> 폼에 채울 명세. 대조표를 함께 준다."""
        data = self._body()
        spec = scenario_spec(data.get("preset"), data.get("params"))
        # 명세가 실제로 서는지 여기서 확인한다 — 폼에 채운 뒤 첫 실행에서 터지면
        # 사용자는 자기가 고친 값 때문이라고 생각한다.
        build_preview(spec)
        self._json({
            "spec": spec,
            "scenario": spec["scenario"],
            "reference": reference_table(spec["scenario"]),
        })

    def _figure(self, query: dict) -> None:
        """그림 내보내기. **PDF는 영문 라벨로 고정한다** (표준 14폰트에 한글이 없다)."""
        data = self._body()
        fmt = (query.get("format", ["svg"])[0]).lower()
        kind = data.get("kind", "placement")
        options = dict(data.get("options") or {})
        if fmt == "pdf":
            options["lang"] = "en"

        if kind == "placement":
            pv = build_preview(data.get("spec"))
            fig = placement_figure(pv, _placement_options(options))
            stem = "placement"
        elif kind == "timeline":
            fig = render_timeline(
                data.get("frames") or [], data.get("receptions") or [],
                start_us=int(data.get("start_us", 0)),
                end_us=int(data.get("end_us", 1)),
                ap_ids=set(data.get("ap_ids") or []),
                opt=TimelineOptions(
                    lang=options.get("lang", "ko"),
                    title=options.get("title") or "Frame timeline",
                ),
                receptions_recorded=data.get("receptions_enabled"),
            )
            stem = "timeline"
        elif kind == "occupancy":
            fig = occupancy_chart(
                data.get("occupancy") or [], lang=options.get("lang", "ko"),
                title=options.get("title") or "Channel occupancy")
            stem = "occupancy"
        elif kind == "latency":
            fig = latency_chart(
                data.get("curves") or {}, mode=options.get("mode", "ccdf"),
                lang=options.get("lang", "ko"),
                title=options.get("title") or "AC_VO latency distribution",
            )
            stem = "latency"
        else:
            raise SpecError(f"모르는 그림 종류: {kind}")

        if fmt == "pdf":
            body = render_pdf(fig, title=stem)
            self._send(200, body, "application/pdf",
                       {"Content-Disposition": f'attachment; filename="{stem}.pdf"'})
        elif fmt == "svg":
            body = render_svg(fig).encode("utf-8")
            self._send(200, body, "image/svg+xml",
                       {"Content-Disposition": f'attachment; filename="{stem}.svg"'})
        else:
            raise SpecError(f"모르는 형식: {fmt} (svg 또는 pdf)")

    # ------------------------------------------------------------------
    def _session_create(self) -> None:
        data = self._body()
        spec = data.get("spec")
        # 명세가 틀렸으면 자식을 띄우기 전에 여기서 걸린다.
        pv = build_preview(spec)
        session = self.store.create(pv.spec)
        self._json({
            "session_id": session.id,
            "state": session.snapshot(),
            "warnings": pv.warnings,
            "sim_time_us": pv.cfg.sim_time,
            "seed": pv.sim.streams.master,
            "ap_ids": [n.node_id for n in (pv.topo.nodes if pv.topo else [])
                       if n.is_ap] or [b.ap_id for b in pv.cfg.bss],
        })

    def _session_route(self, method: str, path: str, query: dict) -> None:
        rest = path[len("/api/session/"):].split("/")
        session_id = rest[0]
        tail = rest[1] if len(rest) > 1 else ""
        if method == "DELETE" and not tail:
            self.store.close(session_id)
            return self._json({"closed": session_id})
        session = self.store.get(session_id)

        if method == "GET" and tail == "state":
            return self._json(session.snapshot())
        if method == "POST" and tail == "control":
            data = self._body()
            action = data.get("action")
            if action == "run":
                return self._json(session.run(data.get("until_us")))
            if action == "pause":
                return self._json(session.pause())
            if action == "step":
                return self._json(session.step(int(data.get("step_us", 5000))))
            raise SpecError(f"모르는 action: {action}")
        if method == "GET" and tail == "results":
            payload = session.query("results", ac=query.get("ac", ["VO"])[0])
            payload["state"] = session.snapshot()
            lang = query.get("lang", ["ko"])[0]
            if query.get("chart", ["0"])[0] == "1":
                fig = latency_chart(
                    payload["results"].get("curves") or {},
                    mode=query.get("mode", ["ccdf"])[0], lang=lang,
                    title="AC_VO 지연 분포" if lang == "ko"
                          else "AC_VO latency distribution",
                )
                payload["chart_svg"] = render_svg(fig, inline=True)
                # 시간에 따른 채널 점유 (trace가 켜져 있을 때만 나온다).
                occ = session.query("occupancy", bins=200)
                payload["occupancy"] = occ.get("occupancy") or []
                payload["occupancy_svg"] = render_svg(
                    occupancy_chart(
                        payload["occupancy"], lang=lang,
                        title="채널 점유" if lang == "ko" else "channel occupancy"),
                    inline=True)
            return self._json(payload)
        if method == "GET" and tail == "timeline":
            start = int(query.get("start_us", ["0"])[0])
            end = int(query.get("end_us", [str(start + 5000)])[0])
            payload = session.query(
                "timeline", start_us=start, end_us=end,
                limit=int(query.get("limit", ["4000"])[0]),
            )
            if query.get("svg", ["1"])[0] == "1":
                fig = render_timeline(
                    payload["frames"], payload["receptions"],
                    start_us=start, end_us=end,
                    ap_ids=set(int(v) for v in query.get("ap", [])),
                    opt=TimelineOptions(lang=query.get("lang", ["ko"])[0]),
                    truncated=bool(payload.get("truncated")),
                    receptions_recorded=payload.get("receptions_enabled"),
                )
                payload["svg"] = render_svg(fig, inline=True)
                payload["figure_notes"] = fig.notes
            payload["state"] = session.snapshot()
            return self._json(payload)
        self._error(404, f"없는 경로: {path}")


class GuiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, verbose: bool = False, max_sessions: int = 4) -> None:
        super().__init__(addr, Handler)
        self.store = SessionStore(max_sessions=max_sessions)
        self.verbose = verbose

    def server_close(self) -> None:
        self.store.close_all()
        super().server_close()


def make_server(host: str = "127.0.0.1", port: int = 8765, **kw) -> GuiServer:
    return GuiServer((host, port), **kw)


def serve(host: str = "127.0.0.1", port: int = 8765, verbose: bool = False,
          open_browser: bool = False) -> None:  # pragma: no cover - 대화형
    server = make_server(host, port, verbose=verbose)
    real_host, real_port = server.server_address[:2]
    url = f"http://{real_host}:{real_port}/"
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"경고: {host}로 열었다. 이 서버에는 인증이 없다 — "
            "신뢰할 수 없는 네트워크에 노출하지 말 것.", file=sys.stderr,
        )
    print(f"P-EDCA-SIM GUI: {url}  (Ctrl-C로 종료)")
    if open_browser:
        threading.Timer(0.4, lambda: __import__("webbrowser").open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료 중...")
    finally:
        server.server_close()
