"""지연 분포 그림 — CDF / CCDF.

**P-EDCA의 주장은 꼬리에 있다** (D2.0 §37.2.2 ¶0). 평균 막대 하나로는 그 주장을
확인할 수 없으므로 분포를 그린다. CCDF(1−CDF)를 로그 축에 그리면 p99/p99.9가
그림의 한가운데로 온다 — 꼬리를 보려면 이쪽이 맞다.

배치 뷰와 같은 `Figure`라 PDF로도 나간다.
"""

from __future__ import annotations

import math

from . import palette
from .canvas import Circle, Figure, Line, Polyline, Rect, Text, text_width

__all__ = ["latency_chart", "occupancy_chart"]

_SERIES_COLOURS = {
    "all": palette.AXIS,
    "pedca": palette.BLUE,
    "legacy": palette.ORANGE,
}


def _nice_ticks(lo: float, hi: float, target: int = 6) -> list[float]:
    span = max(hi - lo, 1e-9)
    raw = span / target
    exp = math.floor(math.log10(raw))
    base = raw / (10 ** exp)
    step = next((n * 10 ** exp for cut, n in ((1.5, 1.0), (3.0, 2.0), (7.0, 5.0))
                 if base < cut), 10.0 * 10 ** exp)
    first = math.ceil(lo / step) * step
    out, v = [], first
    while v <= hi + step * 1e-6:
        out.append(round(v, 9))
        v += step
    return out


def latency_chart(
    curves: dict[str, list[list[float]]],
    *,
    mode: str = "ccdf",
    width: float = 620.0,
    height: float = 400.0,
    lang: str = "ko",
    title: str | None = None,
) -> Figure:
    """`results.latency_curve()` 결과를 그린다.

    mode="cdf"  : y = P(지연 <= x), 선형 축
    mode="ccdf" : y = P(지연 >  x), 로그 축 — **꼬리를 보는 쪽**
    """
    fig = Figure(width, height)
    series = {k: v for k, v in curves.items() if v}
    if not series:
        fig.add(Text(x=width / 2, y=height / 2, size=11, anchor="middle",
                     fill=palette.MUTED,
                     text="표본이 없다" if lang == "ko" else "no samples"))
        return fig

    left, right, top, bottom = 58.0, 16.0, 34.0, 52.0
    x_max = max(p[0] for c in series.values() for p in c) / 1000.0  # ms
    x_max = max(x_max, 0.001)

    if mode == "ccdf":
        # 표본 수에서 가장 작은 유의미한 확률을 정한다. 표본 200개면 1/200보다
        # 아래는 그릴 수 없다 — 없는 정밀도를 그리면 거짓말이 된다.
        y_lo = min(
            (1.0 - p[1]) for c in series.values() for p in c if p[1] < 1.0
        ) if any(p[1] < 1.0 for c in series.values() for p in c) else 1e-3
        y_lo = max(min(y_lo, 0.1), 1e-6)
        lo_exp, hi_exp = math.floor(math.log10(y_lo)), 0
    # y축이 로그일 수 있어 Viewport(등방 축척)를 쓰지 않는다 — 여기서는 두 축의
    # 단위가 다르므로 축척을 맞추는 것이 오히려 틀리다.
    py0, py1 = top, height - bottom

    def px(x_ms: float) -> float:
        return left + x_ms / x_max * (width - left - right)

    def py(p: float) -> float:
        if mode == "cdf":
            return py1 - p * (py1 - py0)
        v = max(p, 10 ** lo_exp)
        frac = (math.log10(v) - lo_exp) / max(hi_exp - lo_exp, 1e-9)
        return py1 - frac * (py1 - py0)

    fig.clip_rect = (left, py0, width - left - right, py1 - py0)
    if title:
        fig.add(Text(x=left, y=18, text=title, size=11, bold=True))

    # --- 축 ---
    fig.add(Rect(x=left, y=py0, w=width - left - right, h=py1 - py0,
                 fill=None, stroke=palette.AXIS, width=0.8))
    for t in _nice_ticks(0.0, x_max):
        fig.add(Line(x1=px(t), y1=py0, x2=px(t), y2=py1, stroke=palette.GRID, width=0.5))
        fig.add(Text(x=px(t), y=py1 + 13, text=f"{t:g}", size=8, anchor="middle",
                     fill=palette.AXIS))
    fig.add(Text(x=(left + width - right) / 2, y=py1 + 28,
                 text="지연 (ms)" if lang == "ko" else "latency (ms)",
                 size=9, anchor="middle", fill=palette.AXIS))

    if mode == "cdf":
        y_ticks = [(v, f"{v:g}") for v in (0, 0.25, 0.5, 0.75, 0.9, 1.0)]
        y_label = "P(지연 <= x)" if lang == "ko" else "P(latency <= x)"
    else:
        y_ticks = [(10 ** e, f"1e{e}" if e < -1 else f"{10 ** e:g}")
                   for e in range(lo_exp, hi_exp + 1)]
        y_label = "P(지연 > x)" if lang == "ko" else "P(latency > x)"
    for value, text in y_ticks:
        fig.add(Line(x1=left, y1=py(value), x2=width - right, y2=py(value),
                     stroke=palette.GRID, width=0.5))
        fig.add(Text(x=left - 6, y=py(value) + 3, text=text, size=8, anchor="end",
                     fill=palette.AXIS))
    fig.add(Text(x=left, y=py0 - 7, text=y_label, size=9, fill=palette.AXIS))

    # --- 곡선 ---
    legend = []
    for key, curve in series.items():
        colour = _SERIES_COLOURS.get(key, palette.MUTED)
        pts = []
        for x_us, p in curve:
            y = p if mode == "cdf" else 1.0 - p
            if mode == "ccdf" and y <= 0:
                continue
            pts.append((px(x_us / 1000.0), py(y)))
        if len(pts) < 2:
            continue
        fig.add(Polyline(points=tuple(pts), stroke=colour, fill=None, width=1.6,
                         clip=True, tooltip=key))
        legend.append((colour, key))

        # p90/p99 지점을 점으로 찍는다 — 표에 있는 숫자와 그림을 잇는다.
        for target in (0.9, 0.99):
            hit = next((c for c in curve if c[1] >= target), None)
            if hit is None:
                continue
            y = target if mode == "cdf" else 1.0 - target
            if mode == "ccdf" and y <= 0:
                continue
            fig.add(Circle(cx=px(hit[0] / 1000.0), cy=py(y), r=2.6, fill=colour,
                           clip=True,
                           tooltip=f"{key} p{target * 100:g} = {hit[0]:.0f} us"))

    x = left
    for colour, key in legend:
        fig.add(Line(x1=x, y1=height - 12, x2=x + 12, y2=height - 12, stroke=colour, width=2))
        fig.add(Text(x=x + 15, y=height - 9, text=key, size=8.5, fill=palette.AXIS))
        x += 15 + text_width(key, 8.5) + 14
    return fig


def occupancy_chart(
    series: list[list[float]],
    *,
    width: float = 620.0,
    height: float = 190.0,
    lang: str = "ko",
    title: str | None = None,
) -> Figure:
    """시간에 따른 채널 점유. 아래 칠은 점유율, 위에 겹쳐 그린 선이 중첩률이다.

    **중첩률을 '충돌률'로 읽으면 안 된다** — 공간적으로 떨어진 BSS가 동시에
    보내기만 해도 오른다 (docs/GUIDE.md 6절 함정 2).
    """
    fig = Figure(width, height)
    if not series:
        fig.add(Text(x=width / 2, y=height / 2, size=10, anchor="middle",
                     fill=palette.MUTED,
                     text=("기록이 없다 (trace.frames를 켤 것)" if lang == "ko"
                           else "no trace (enable trace.frames)")))
        return fig

    left, right, top, bottom = 46.0, 14.0, 26.0, 40.0
    x_max = (series[-1][0] + (series[1][0] - series[0][0] if len(series) > 1 else 1)) / 1000.0
    py0, py1 = top, height - bottom
    fig.clip_rect = (left, py0, width - left - right, py1 - py0)

    def px(ms: float) -> float:
        return left + ms / max(x_max, 1e-9) * (width - left - right)

    def py(v: float) -> float:
        return py1 - v * (py1 - py0)

    if title:
        fig.add(Text(x=left, y=15, text=title, size=10, bold=True))
    fig.add(Rect(x=left, y=py0, w=width - left - right, h=py1 - py0,
                 fill=None, stroke=palette.AXIS, width=0.8))
    for v in (0.0, 0.25, 0.5, 0.75, 1.0):
        fig.add(Line(x1=left, y1=py(v), x2=width - right, y2=py(v),
                     stroke=palette.GRID, width=0.5))
        fig.add(Text(x=left - 5, y=py(v) + 3, text=f"{v:g}", size=7.5, anchor="end",
                     fill=palette.AXIS))
    for t in _nice_ticks(0.0, x_max):
        fig.add(Text(x=px(t), y=py1 + 12, text=f"{t:g}", size=7.5, anchor="middle",
                     fill=palette.AXIS))
    fig.add(Text(x=(left + width - right) / 2, y=py1 + 26, size=8.5, anchor="middle",
                 fill=palette.AXIS,
                 text="시각 (ms)" if lang == "ko" else "time (ms)"))

    step = (series[1][0] - series[0][0]) if len(series) > 1 else 1000.0
    for t_us, busy, over in series:
        x = px(t_us / 1000.0)
        w = max(px((t_us + step) / 1000.0) - x, 0.6)
        fig.add(Rect(x=x, y=py(busy), w=w, h=py(0) - py(busy), fill=palette.MUTED,
                     opacity=0.45, clip=True,
                     tooltip=f"{t_us / 1000:.1f} ms: 점유 {busy:.2f} / 중첩 {over:.2f}"))
        if over > 0:
            fig.add(Rect(x=x, y=py(over), w=w, h=py(0) - py(over), fill=palette.HIDDEN,
                         opacity=0.7, clip=True))

    lx = left
    for colour, text in (
        (palette.MUTED, "점유율" if lang == "ko" else "busy fraction"),
        (palette.HIDDEN, "시간 중첩률 (충돌률 아님)" if lang == "ko"
         else "time-overlap fraction (not a collision rate)"),
    ):
        fig.add(Rect(x=lx, y=height - 14, w=9, h=9, fill=colour, opacity=0.6))
        fig.add(Text(x=lx + 12, y=height - 6, text=text, size=8, fill=palette.AXIS))
        lx += 12 + text_width(text, 8) + 14
    return fig
