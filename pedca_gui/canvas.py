"""백엔드 중립 벡터 그림 원시요소.

**화면에 보이는 것과 논문에 넣는 것이 같아야 한다.** 그래서 그림을 SVG 문자열로
직접 만들지 않고 요소 목록으로 한 번 만든 뒤, SVG와 PDF 두 백엔드가 같은 목록을
읽게 한다 (`render_svg.py`, `render_pdf.py`). 배치 뷰를 두 벌 구현하면
"화면에서는 맞는데 내보낸 그림은 다르다"가 생긴다.

좌표계는 **pt 단위, y가 아래로 증가**하는 SVG 관례를 쓴다. PDF 백엔드가 뒤집는다.
데이터 좌표(m)에서 pt로 옮기는 것은 `Viewport`가 한다.

글꼴은 Helvetica/Arial 하나만 쓴다 — PDF 표준 14폰트에 있어야 파일에 폰트를
심지 않고도 벡터로 나간다. **한글은 PDF로 나갈 수 없다**(표준 14폰트는
WinAnsiEncoding이다). 그래서 그림 안의 글자는 언어 선택을 받고, PDF 내보내기는
영문 라벨로 고정한다 (`labels.py`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = [
    "Element", "Line", "Polyline", "Circle", "Rect", "Text",
    "Figure", "Viewport", "text_width", "arrow",
]


# ======================================================================
# 요소
# ======================================================================
@dataclass
class Element:
    """공통 속성.

    `meta`는 SVG에서 data-* 속성이 되고 PDF에서는 무시된다 — 브라우저가 노드를
    클릭으로 고를 수 있게 하는 통로다.

    `clip=True`면 `Figure.clip_rect`(보통 축 안쪽)로 잘린다. 도달 반경 링은
    화면 밖까지 뻗으므로 이게 없으면 그림 전체가 링에 맞춰 축소돼 배치가
    보이지 않게 된다.
    """

    meta: dict | None = None
    tooltip: str | None = None
    clip: bool = False


@dataclass
class Line(Element):
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    stroke: str = "#000000"
    width: float = 1.0
    dash: tuple[float, ...] | None = None
    opacity: float = 1.0
    cap: str = "butt"


@dataclass
class Polyline(Element):
    points: tuple[tuple[float, float], ...] = ()
    stroke: str | None = "#000000"
    fill: str | None = None
    width: float = 1.0
    dash: tuple[float, ...] | None = None
    opacity: float = 1.0
    closed: bool = False


@dataclass
class Circle(Element):
    cx: float = 0.0
    cy: float = 0.0
    r: float = 1.0
    fill: str | None = None
    stroke: str | None = None
    width: float = 1.0
    dash: tuple[float, ...] | None = None
    opacity: float = 1.0


@dataclass
class Rect(Element):
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    fill: str | None = None
    stroke: str | None = None
    width: float = 1.0
    dash: tuple[float, ...] | None = None
    opacity: float = 1.0


@dataclass
class Text(Element):
    x: float = 0.0
    y: float = 0.0
    text: str = ""
    size: float = 9.0
    #: start / middle / end
    anchor: str = "start"
    fill: str = "#000000"
    bold: bool = False
    #: 위쪽 y를 기준으로 한 줄 높이만큼 내려 그릴지. 축 라벨에 편하다.
    baseline: str = "alphabetic"


@dataclass
class Figure:
    """그림 하나. 크기는 pt (1 pt = 1/72 inch)."""

    width: float
    height: float
    elements: list[Element] = field(default_factory=list)
    background: str | None = "#ffffff"
    #: 그림에 붙는 메모. 내보낸 파일에는 안 들어가고 UI가 보여준다.
    notes: list[str] = field(default_factory=list)
    #: clip=True인 요소를 자를 사각형 (x, y, w, h). None이면 자르지 않는다.
    clip_rect: tuple[float, float, float, float] | None = None

    def add(self, element: Element) -> Element:
        self.elements.append(element)
        return element

    def extend(self, elements) -> None:
        self.elements.extend(elements)


# ======================================================================
# 좌표 변환
# ======================================================================
@dataclass
class Viewport:
    """데이터 좌표(m, y가 위로) -> 그림 좌표(pt, y가 아래로).

    **가로세로 비를 반드시 보존한다.** 배치 그림에서 축척이 다르면 거리 감각이
    무너지고, 도달 반경 원이 타원이 되어 그림이 거짓말을 한다.
    """

    x_min: float
    x_max: float
    y_min: float
    y_max: float
    left: float
    top: float
    width: float
    height: float

    def __post_init__(self) -> None:
        dx = max(self.x_max - self.x_min, 1e-9)
        dy = max(self.y_max - self.y_min, 1e-9)
        self.scale = min(self.width / dx, self.height / dy)
        # 남는 공간은 양쪽에 반씩 — 그림이 화판 가운데에 온다.
        self._pad_x = (self.width - dx * self.scale) / 2.0
        self._pad_y = (self.height - dy * self.scale) / 2.0

    def px(self, x: float) -> float:
        return self.left + self._pad_x + (x - self.x_min) * self.scale

    def py(self, y: float) -> float:
        # y축을 뒤집는다 (데이터는 위로 증가, 그림은 아래로 증가).
        return self.top + self.height - self._pad_y - (y - self.y_min) * self.scale

    def pr(self, r: float) -> float:
        """반경/길이 (m -> pt)."""
        return r * self.scale

    def inv_x(self, px: float) -> float:
        return self.x_min + (px - self.left - self._pad_x) / self.scale

    def inv_y(self, py: float) -> float:
        return self.y_min + (self.top + self.height - self._pad_y - py) / self.scale

    @property
    def plot_x0(self) -> float:
        return self.left + self._pad_x

    @property
    def plot_x1(self) -> float:
        return self.left + self.width - self._pad_x

    @property
    def plot_y0(self) -> float:
        return self.top + self._pad_y

    @property
    def plot_y1(self) -> float:
        return self.top + self.height - self._pad_y


# ======================================================================
# 글자 폭 추정
# ======================================================================
# Helvetica AFM 폭 (1/1000 em), ASCII 32..126. 범례 상자 크기와 PDF의
# 가운데/오른쪽 정렬에 쓴다. 브라우저는 실제 폰트로 재는데 여기 값은 추정이므로
# 둘이 1~2 pt 어긋날 수 있다 — 상자 여백을 넉넉히 두는 것으로 흡수한다.
_HELVETICA_W = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
#: 볼드는 폭이 조금씩 넓다. 표를 두 벌 들고 있을 만큼 정밀도가 필요하지 않아
#: 계수 하나로 근사한다.
_BOLD_FACTOR = 1.05
#: 한글 등 표에 없는 글자는 전각으로 본다.
_WIDE_W = 1000


def text_width(text: str, size: float, bold: bool = False) -> float:
    """글자열 폭 추정 (pt)."""
    total = 0
    for ch in text:
        code = ord(ch)
        if 32 <= code <= 126:
            total += _HELVETICA_W[code - 32]
        elif code < 32:
            continue
        else:
            total += _WIDE_W
    w = total * size / 1000.0
    return w * _BOLD_FACTOR if bold else w


# ======================================================================
# 조합 도형
# ======================================================================
def arrow(
    x1: float, y1: float, x2: float, y2: float, *,
    stroke: str = "#000000", width: float = 1.0,
    dash: tuple[float, ...] | None = None, opacity: float = 1.0,
    head: float = 5.0, shorten: float = 0.0, tooltip: str | None = None,
) -> list[Element]:
    """화살표 = 선분 + 삼각형 머리. 방향이 있는 관계(비대칭 센싱)에 쓴다."""
    import math

    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = dx / length, dy / length
    if shorten:
        x1, y1 = x1 + ux * shorten, y1 + uy * shorten
        x2, y2 = x2 - ux * shorten, y2 - uy * shorten
        length = max(length - 2 * shorten, 1e-9)
    # 선은 머리 바로 앞에서 끊는다 — 반투명 머리와 겹쳐 진해지는 것을 막는다.
    bx, by = x2 - ux * head, y2 - uy * head
    nx, ny = -uy, ux
    return [
        Line(x1=x1, y1=y1, x2=bx, y2=by, stroke=stroke, width=width, dash=dash,
             opacity=opacity, tooltip=tooltip),
        Polyline(
            points=(
                (x2, y2),
                (bx + nx * head * 0.38, by + ny * head * 0.38),
                (bx - nx * head * 0.38, by - ny * head * 0.38),
            ),
            fill=stroke, stroke=None, closed=True, opacity=opacity, tooltip=tooltip,
        ),
    ]
