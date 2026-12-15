"""Figure -> PDF (벡터).

**왜 직접 쓰는가.** 논문에 넣는 그림은 대개 PDF로 `\\includegraphics` 한다.
SVG만 내보내면 변환기(rsvg/Inkscape/cairosvg)가 있어야 하고, 그 변환기가 글꼴을
어떻게 처리하느냐에 따라 그림이 조금씩 달라진다. 배치 그림이 쓰는 도형은
선·원·사각형·글자 넷뿐이라 PDF 연산자로 직접 내보내는 편이 짧고 확실하다.
의존성도 늘지 않는다.

## 한계 두 개 (명시적으로 둔다)

1. **글꼴은 표준 14폰트의 Helvetica 하나다.** 파일에 폰트를 심지 않으므로
   어떤 뷰어에서도 열리지만, 인코딩이 WinAnsi라 **한글을 쓸 수 없다.**
   그래서 PDF 내보내기는 영문 라벨로 고정한다 (`labels.py`, `figures.py`).
2. 글자 정렬(가운데/오른쪽)은 AFM 폭 표로 계산한다 (`canvas.text_width`).
   브라우저의 실제 측정과 1 pt 안팎 다를 수 있다.

참고: PDF 1.4 (ISO 32000-1의 전신) 문서 구조 — catalog / pages / page /
content stream / xref.
"""

from __future__ import annotations

import zlib

from .canvas import Circle, Figure, Line, Polyline, Rect, Text, text_width

__all__ = ["render_pdf"]

#: 원을 베지어 4개로 근사할 때의 제어점 계수. 최대 오차가 반경의 0.02 %다.
_KAPPA = 0.5522847498


def _n(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def _rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        raise ValueError(f"#rrggbb 형태가 아닌 색: {color}")
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _esc(text: str) -> bytes:
    """PDF 문자열 리터럴. 표준 14폰트라 latin-1 밖의 글자는 표현할 수 없다."""
    raw = text.encode("latin-1", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


class _Content:
    """콘텐츠 스트림 작성기. PDF 원점은 좌하단이므로 y를 뒤집어 넣는다."""

    def __init__(self, height: float) -> None:
        self.height = height
        self.ops: list[str] = []
        #: 투명도는 ExtGState로만 준다. 쓰인 값만 리소스에 싣는다.
        self.alphas: dict[float, str] = {}

    def y(self, v: float) -> float:
        return self.height - v

    # ------------------------------------------------------------------
    def _alpha(self, opacity: float) -> None:
        if opacity >= 1.0:
            name = self.alphas.setdefault(1.0, f"GS{len(self.alphas)}")
        else:
            name = self.alphas.setdefault(opacity, f"GS{len(self.alphas)}")
        self.ops.append(f"/{name} gs")

    def _stroke_setup(self, color: str, width: float, dash) -> None:
        r, g, b = _rgb(color)
        self.ops.append(f"{_n(r)} {_n(g)} {_n(b)} RG {_n(width)} w")
        if dash:
            self.ops.append(f"[{' '.join(_n(d) for d in dash)}] 0 d")
        else:
            self.ops.append("[] 0 d")

    def _fill_setup(self, color: str) -> None:
        r, g, b = _rgb(color)
        self.ops.append(f"{_n(r)} {_n(g)} {_n(b)} rg")

    def _paint(self, fill: str | None, stroke: str | None) -> None:
        if fill is not None and stroke is not None:
            self.ops.append("B")
        elif fill is not None:
            self.ops.append("f")
        elif stroke is not None:
            self.ops.append("S")
        else:
            self.ops.append("n")

    # ------------------------------------------------------------------
    def line(self, el: Line) -> None:
        self.ops.append("q")
        self._alpha(el.opacity)
        self._stroke_setup(el.stroke, el.width, el.dash)
        if el.cap == "round":
            self.ops.append("1 J")
        self.ops.append(
            f"{_n(el.x1)} {_n(self.y(el.y1))} m {_n(el.x2)} {_n(self.y(el.y2))} l S"
        )
        self.ops.append("Q")

    def polyline(self, el: Polyline) -> None:
        if not el.points:
            return
        self.ops.append("q")
        self._alpha(el.opacity)
        if el.stroke is not None:
            self._stroke_setup(el.stroke, el.width, el.dash)
        if el.fill is not None:
            self._fill_setup(el.fill)
        (x0, y0), rest = el.points[0], el.points[1:]
        self.ops.append(f"{_n(x0)} {_n(self.y(y0))} m")
        for x, y in rest:
            self.ops.append(f"{_n(x)} {_n(self.y(y))} l")
        if el.closed:
            self.ops.append("h")
        self._paint(el.fill, el.stroke)
        self.ops.append("Q")

    def circle(self, el: Circle) -> None:
        self.ops.append("q")
        self._alpha(el.opacity)
        if el.stroke is not None:
            self._stroke_setup(el.stroke, el.width, el.dash)
        if el.fill is not None:
            self._fill_setup(el.fill)
        cx, cy, r = el.cx, self.y(el.cy), el.r
        k = _KAPPA * r
        self.ops.append(f"{_n(cx + r)} {_n(cy)} m")
        self.ops.append(
            f"{_n(cx + r)} {_n(cy + k)} {_n(cx + k)} {_n(cy + r)} {_n(cx)} {_n(cy + r)} c"
        )
        self.ops.append(
            f"{_n(cx - k)} {_n(cy + r)} {_n(cx - r)} {_n(cy + k)} {_n(cx - r)} {_n(cy)} c"
        )
        self.ops.append(
            f"{_n(cx - r)} {_n(cy - k)} {_n(cx - k)} {_n(cy - r)} {_n(cx)} {_n(cy - r)} c"
        )
        self.ops.append(
            f"{_n(cx + k)} {_n(cy - r)} {_n(cx + r)} {_n(cy - k)} {_n(cx + r)} {_n(cy)} c"
        )
        self.ops.append("h")
        self._paint(el.fill, el.stroke)
        self.ops.append("Q")

    def rect(self, el: Rect) -> None:
        self.ops.append("q")
        self._alpha(el.opacity)
        if el.stroke is not None:
            self._stroke_setup(el.stroke, el.width, el.dash)
        if el.fill is not None:
            self._fill_setup(el.fill)
        self.ops.append(
            f"{_n(el.x)} {_n(self.y(el.y + el.h))} {_n(el.w)} {_n(el.h)} re"
        )
        self._paint(el.fill, el.stroke)
        self.ops.append("Q")

    def text(self, el: Text) -> None:
        if not el.text:
            return
        width = text_width(el.text, el.size, el.bold)
        x = el.x
        if el.anchor == "middle":
            x -= width / 2.0
        elif el.anchor == "end":
            x -= width
        y = self.y(el.y)
        # SVG의 dominant-baseline을 흉내 낸다. Helvetica의 cap height는 0.717 em이다.
        if el.baseline in ("middle", "central"):
            y -= el.size * 0.717 / 2.0
        elif el.baseline == "hanging":
            y -= el.size * 0.717
        self.ops.append("q")
        self._alpha(1.0)
        self._fill_setup(el.fill)
        font = "/F2" if el.bold else "/F1"
        self.ops.append(f"BT {font} {_n(el.size)} Tf {_n(x)} {_n(y)} Td")
        self.ops.append("(" + _esc(el.text).decode("latin-1") + ") Tj")
        self.ops.append("ET")
        self.ops.append("Q")


def _content_stream(fig: Figure) -> _Content:
    c = _Content(fig.height)
    if fig.background is not None:
        c.rect(Rect(x=0, y=0, w=fig.width, h=fig.height, fill=fig.background))
    for el in fig.elements:
        # clip=True인 요소만 축 안쪽으로 자른다. PDF의 클립은 그래픽 상태에
        # 걸리므로 q/Q로 감싸 요소 하나에만 적용되게 한다.
        clipped = el.clip and fig.clip_rect is not None
        if clipped:
            x, y, w, h = fig.clip_rect
            c.ops.append("q")
            c.ops.append(f"{_n(x)} {_n(c.y(y + h))} {_n(w)} {_n(h)} re W n")
        if isinstance(el, Line):
            c.line(el)
        elif isinstance(el, Polyline):
            c.polyline(el)
        elif isinstance(el, Circle):
            c.circle(el)
        elif isinstance(el, Rect):
            c.rect(el)
        elif isinstance(el, Text):
            c.text(el)
        else:  # pragma: no cover
            raise TypeError(f"PDF 백엔드가 모르는 요소: {type(el).__name__}")
        if clipped:
            c.ops.append("Q")
    return c


def render_pdf(fig: Figure, *, title: str = "", compress: bool = True) -> bytes:
    """Figure를 PDF 1페이지로. 반환값은 파일 내용 그대로다."""
    content = _content_stream(fig)
    stream = "\n".join(content.ops).encode("latin-1", errors="replace")
    if compress:
        stream = zlib.compress(stream)

    gs_entries = " ".join(
        f"/{name} <</Type/ExtGState/ca {_n(alpha)}/CA {_n(alpha)}>>"
        for alpha, name in content.alphas.items()
    )
    objects: list[bytes] = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        (
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {_n(fig.width)} {_n(fig.height)}]"
            f"/Resources<</Font<</F1 5 0 R/F2 6 0 R>>/ExtGState<<{gs_entries}>>>>"
            f"/Contents 4 0 R>>"
        ).encode("latin-1"),
        (
            b"<</Length " + str(len(stream)).encode()
            + (b"/Filter/FlateDecode" if compress else b"")
            + b">>\nstream\n" + stream + b"\nendstream"
        ),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>",
        (
            b"<</Title (" + _esc(title) + b")/Producer (pedca_gui)"
            b"/Creator (pedca_gui)>>"
        ),
    ]

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<</Size {len(objects) + 1}/Root 1 0 R/Info {len(objects)} 0 R>>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)
