"""python -m pedca_gui — GUI 서버 실행."""

from __future__ import annotations

import argparse

from .server import serve


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m pedca_gui",
        description="P-EDCA-SIM V2 시뮬레이션 GUI (localhost 전용)",
    )
    p.add_argument("--host", default="127.0.0.1",
                   help="바인드 주소. 기본은 localhost — 이 서버에는 인증이 없다")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="브라우저를 함께 연다")
    p.add_argument("-v", "--verbose", action="store_true", help="요청 로그 출력")
    args = p.parse_args(argv)
    serve(host=args.host, port=args.port, verbose=args.verbose, open_browser=args.open)
    return 0


if __name__ == "__main__":       # run_many()와 같은 이유로 가드가 필요하다
    raise SystemExit(main())
