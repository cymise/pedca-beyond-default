"""Figure -> SVG.

화면 표시와 논문 그림 내보내기가 **같은 함수**를 쓴다. 브라우저에 붙일 때는
`inline=True`로 XML 선언을 빼고, 파일로 내보낼 때는 그대로 쓴다.

`Element.meta`는 `data-*` 속성이 되어 브라우저 쪽 클릭 처리(노드 선택)의 통로가
되고, `tooltip`은 `<title>` 자식이 되어 마우스를 올리면 뜬다.
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .canvas import Circle, Element, Figure, Line, Polyline, Rect, Text

__all__ = ["render_svg"]

FONT_FAMILY = "Helvetica, Arial, sans-serif"


def _n(v: float) -> str:
    """좌표를 짧게. 소수점 셋째 자리면 pt 단위로 충분하고 파일이 절반으로 준다."""
    if v == int(v):
        return str(int(v))
    return f"{v:.3f}".rstrip("0").rstrip(".")


def _paint(value: str | None) -> str:
    return "none" if value is None else value


def _common(el: Element) -> str:
    out = []
    if el.clip:
        out.append(' clip-path="url(#plotarea)"')
    for key, value in (el.meta or {}).items():
        out.append(f" data-{key}={quoteattr(str(value))}")
    return "".join(out)


def _stroke_attrs(stroke, width, dash, opacity, cap=None) -> str:
    out = f' stroke="{_paint(stroke)}"'
    if stroke is not None:
        out += f' stroke-width="{_n(width)}"'
        if dash:
            out += f' stroke-dasharray="{",".join(_n(d) for d in dash)}"'
        if cap and cap != "butt":
            out += f' stroke-linecap="{cap}"'
    if opacity != 1.0:
        out += f' opacity="{_n(opacity)}"'
    return out


def _wrap(body: str, el: Element) -> str:
    if el.tooltip:
        # 자기닫는 태그를 여는/닫는 태그로 바꿔 <title>을 넣는다.
        assert body.endswith("/>")
        return body[:-2] + ">" + f"<title>{escape(el.tooltip)}</title>" + _close_tag(body)
    return body


def _close_tag(body: str) -> str:
    name = body[1:].split(" ", 1)[0].split("/")[0]
    return f"</{name}>"


def _element_svg(el: Element) -> str:
    if isinstance(el, Line):
        body = (
            f'<line x1="{_n(el.x1)}" y1="{_n(el.y1)}" x2="{_n(el.x2)}" y2="{_n(el.y2)}"'
            + _stroke_attrs(el.stroke, el.width, el.dash, el.opacity, el.cap)
            + _common(el) + "/>"
        )
    elif isinstance(el, Polyline):
        pts = " ".join(f"{_n(x)},{_n(y)}" for x, y in el.points)
        tag = "polygon" if el.closed else "polyline"
        body = (
            f'<{tag} points="{pts}" fill="{_paint(el.fill)}"'
            + _stroke_attrs(el.stroke, el.width, el.dash, el.opacity)
            + _common(el) + "/>"
        )
    elif isinstance(el, Circle):
        body = (
            f'<circle cx="{_n(el.cx)}" cy="{_n(el.cy)}" r="{_n(el.r)}"'
            f' fill="{_paint(el.fill)}"'
            + _stroke_attrs(el.stroke, el.width, el.dash, el.opacity)
            + _common(el) + "/>"
        )
    elif isinstance(el, Rect):
        body = (
            f'<rect x="{_n(el.x)}" y="{_n(el.y)}" width="{_n(el.w)}"'
            f' height="{_n(el.h)}" fill="{_paint(el.fill)}"'
            + _stroke_attrs(el.stroke, el.width, el.dash, el.opacity)
            + _common(el) + "/>"
        )
    elif isinstance(el, Text):
        anchor = {"start": "start", "middle": "middle", "end": "end"}[el.anchor]
        body = (
            f'<text x="{_n(el.x)}" y="{_n(el.y)}" font-family="{FONT_FAMILY}"'
            f' font-size="{_n(el.size)}" fill="{el.fill}" text-anchor="{anchor}"'
            + (' font-weight="bold"' if el.bold else "")
            + (f' dominant-baseline="{el.baseline}"' if el.baseline != "alphabetic" else "")
            + _common(el) + f">{escape(el.text)}</text>"
        )
        if el.tooltip:
            return body[: body.rindex("</text>")] + f"<title>{escape(el.tooltip)}</title></text>"
        return body
    else:  # pragma: no cover - 요소를 늘리면 여기서 걸린다
        raise TypeError(f"SVG 백엔드가 모르는 요소: {type(el).__name__}")
    return _wrap(body, el)


def render_svg(fig: Figure, *, inline: bool = False) -> str:
    parts: list[str] = []
    if not inline:
        parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1"'
        f' width="{_n(fig.width)}" height="{_n(fig.height)}"'
        f' viewBox="0 0 {_n(fig.width)} {_n(fig.height)}">'
    )
    if fig.clip_rect is not None:
        cx, cy, cw, ch = fig.clip_rect
        parts.append(
            f'<defs><clipPath id="plotarea"><rect x="{_n(cx)}" y="{_n(cy)}"'
            f' width="{_n(cw)}" height="{_n(ch)}"/></clipPath></defs>'
        )
    if fig.background is not None:
        parts.append(
            f'<rect x="0" y="0" width="{_n(fig.width)}" height="{_n(fig.height)}"'
            f' fill="{fig.background}"/>'
        )
    parts.extend(_element_svg(el) for el in fig.elements)
    parts.append("</svg>")
    return "\n".join(parts)
