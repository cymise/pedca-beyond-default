"""벡터 백엔드 검증 (pedca_gui/canvas.py, render_svg.py, render_pdf.py).

**화면과 논문 그림이 같아야 한다**는 것이 이 층의 존재 이유다. 그래서 두 백엔드가
같은 `Figure`를 받고, 어느 쪽도 요소를 조용히 빠뜨리지 않는지 본다.
"""

from __future__ import annotations

import zlib

import pytest

from pedca_gui.canvas import (
    Circle, Figure, Line, Polyline, Rect, Text, Viewport, arrow, text_width,
)
from pedca_gui.render_pdf import render_pdf
from pedca_gui.render_svg import render_svg


def sample() -> Figure:
    fig = Figure(200, 120)
    fig.clip_rect = (10, 10, 180, 100)
    fig.add(Line(x1=0, y1=0, x2=200, y2=120, stroke="#D55E00", dash=(4, 2), clip=True))
    fig.add(Circle(cx=50, cy=50, r=20, fill="#0072B2", stroke="#000000", opacity=0.5))
    fig.add(Rect(x=5, y=5, w=30, h=10, fill="#009E73"))
    fig.add(Polyline(points=((0, 0), (10, 10), (20, 0)), stroke="#000000", closed=True))
    fig.add(Text(x=100, y=60, text="AP 0 <hidden>", anchor="middle", bold=True))
    return fig


# ======================================================================
# Viewport
# ======================================================================
def test_viewport_preserves_aspect_ratio():
    """축척이 다르면 거리 감각이 무너지고 도달 반경 원이 타원이 된다."""
    vp = Viewport(0, 10, 0, 5, left=0, top=0, width=400, height=100)
    x_scale = (vp.px(10) - vp.px(0)) / 10
    y_scale = (vp.py(0) - vp.py(5)) / 5
    assert x_scale == pytest.approx(y_scale)


def test_viewport_y_axis_points_up():
    vp = Viewport(0, 10, 0, 10, left=0, top=0, width=100, height=100)
    assert vp.py(10) < vp.py(0)


def test_viewport_round_trip():
    vp = Viewport(-5, 25, 0, 30, left=40, top=20, width=300, height=300)
    assert vp.inv_x(vp.px(12.5)) == pytest.approx(12.5)
    assert vp.inv_y(vp.py(7.25)) == pytest.approx(7.25)


def test_text_width_monotonic():
    assert text_width("i", 10) < text_width("W", 10)
    assert text_width("ab", 10) == pytest.approx(2 * text_width("a", 10) - text_width("a", 10)
                                                 + text_width("b", 10))


# ======================================================================
# SVG
# ======================================================================
def test_svg_contains_every_element():
    svg = render_svg(sample())
    for tag in ("<line", "<circle", "<rect", "<polygon", "<text"):
        assert tag in svg
    assert svg.startswith("<?xml")


def test_svg_escapes_text():
    fig = Figure(10, 10)
    fig.add(Text(x=0, y=0, text='<script>&"'))
    svg = render_svg(fig)
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_svg_emits_meta_as_data_attributes():
    """브라우저의 노드 선택이 이 통로를 쓴다."""
    fig = Figure(10, 10)
    fig.add(Circle(cx=1, cy=1, r=1, fill="#000000", meta={"node": 103, "bss": 1}))
    svg = render_svg(fig)
    assert 'data-node="103"' in svg and 'data-bss="1"' in svg


def test_svg_tooltip_becomes_title_child():
    fig = Figure(10, 10)
    fig.add(Circle(cx=1, cy=1, r=1, fill="#000000", tooltip="STA 3"))
    assert "<title>STA 3</title></circle>" in render_svg(fig)


def test_svg_clip_path_only_when_requested():
    svg = render_svg(sample())
    assert 'clipPath id="plotarea"' in svg
    assert svg.count('clip-path="url(#plotarea)"') == 1


# ======================================================================
# PDF
# ======================================================================
def test_pdf_structure():
    data = render_pdf(sample(), title="t")
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"/Type/Catalog" in data and b"/Type/Page" in data
    assert b"startxref" in data


def test_pdf_xref_offsets_point_at_objects():
    """xref가 틀리면 뷰어에 따라 열리지 않는다 — 조용히 깨지는 종류의 버그다."""
    data = render_pdf(sample())
    # "startxref"에도 xref가 들어 있으므로 개행까지 붙여 찾는다.
    tail = data[data.index(b"\nxref\n"):]
    lines = tail.split(b"\n")
    offsets = [int(l.split()[0]) for l in lines[2:] if l.endswith(b" n ")]
    assert offsets
    for i, off in enumerate(offsets, start=1):
        assert data[off:off + len(f"{i} 0 obj")] == f"{i} 0 obj".encode()


def test_pdf_content_stream_has_all_operators():
    data = render_pdf(sample(), compress=False)
    for op in (b" m ", b" l ", b" c\n", b" re", b"BT ", b" Tj", b"/GS"):
        assert op in data, op


def test_pdf_compression_round_trips():
    fig = sample()
    plain = render_pdf(fig, compress=False)
    packed = render_pdf(fig, compress=True)
    assert len(packed) < len(plain)
    start = packed.index(b"stream\n") + len(b"stream\n")
    end = packed.index(b"\nendstream", start)
    assert zlib.decompress(packed[start:end])


def test_pdf_replaces_non_latin1_text():
    """표준 14폰트는 WinAnsi다 — 한글은 담을 수 없다. 깨지되 죽지는 않아야 한다."""
    fig = Figure(50, 20)
    fig.add(Text(x=0, y=10, text="히든 노드"))
    data = render_pdf(fig, compress=False)
    assert b"%PDF" in data


def test_both_backends_accept_the_same_figure():
    fig = sample()
    assert render_svg(fig) and render_pdf(fig)


def test_unknown_element_is_rejected_not_ignored():
    """요소를 늘렸는데 한쪽 백엔드만 고치면 그림이 조용히 달라진다."""
    class Weird:
        meta = None
        tooltip = None
        clip = False

    fig = Figure(10, 10)
    fig.elements.append(Weird())
    with pytest.raises(TypeError):
        render_svg(fig)
    with pytest.raises(TypeError):
        render_pdf(fig)


def test_arrow_has_line_and_head():
    parts = arrow(0, 0, 30, 0, head=6)
    assert len(parts) == 2
    assert isinstance(parts[0], Line) and isinstance(parts[1], Polyline)
    assert parts[1].closed
