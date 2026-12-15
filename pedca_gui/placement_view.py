"""배치 뷰 — BSS와 STA의 물리 배치를 2D로.

**이 그림이 논문에 들어간다** (docs/PROMPT-gui.md A절). 그래서 화면용과 논문용을
따로 만들지 않는다. 같은 `Figure`를 SVG로 내보내면 브라우저에 붙고 PDF로
내보내면 `\\includegraphics`에 들어간다.

## 무엇을 보여주는가

    - BSS별 색, AP(사각형)와 STA(원)
    - 셀 반경 원, 벽(격자 셀 경계)
    - 히든 쌍 / 비대칭 쌍  <- **이걸 즉시 식별하는 것이 완료 기준이다**
    - 도달 반경 링 (CCA-PD / CCA-ED / MCS). AP와 STA가 다르다
    - 링크 예산 미달 STA
    - 선택 노드 기준 "듣는 것 / 듣기는 쪽"

## 그림 규칙

축척은 등방(`Viewport`가 강제)이고 축 눈금은 m다. 색은 Okabe-Ito(색각 이상 대응)를
쓰되, **색만으로 구분되는 정보를 두지 않는다** — AP/STA는 모양이 다르고, 관계선은
실선/파선/화살표로도 갈린다. 흑백으로 인쇄해도 읽히게 하기 위한 것이다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import palette
from .canvas import Circle, Figure, Line, Rect, Text, Viewport, arrow, text_width
from .labels import label

__all__ = ["PlacementOptions", "render_placement", "empty_placement"]

#: 마커 크기 (pt)
_AP_HALF = 5.0
_STA_R = 4.0


@dataclass
class PlacementOptions:
    """무엇을 그릴지. 브라우저의 체크박스가 그대로 여기에 대응한다."""

    width: float = 760.0
    height: float = 620.0
    lang: str = "ko"
    title: str | None = None
    subtitle: str | None = None

    show_cell_radius: bool = True
    show_walls: bool = True
    show_hidden: bool = True
    show_asymmetric: bool = False
    show_below_mcs: bool = True
    show_labels: bool = True
    show_legend: bool = True
    show_grid: bool = True

    #: 도달 반경 링을 그릴 기준: "none" / "selected" / "aps"
    rings: str = "none"
    #: 선택 노드 (없으면 None). 이 노드 기준 센싱 관계를 강조한다.
    selected: int | None = None

    #: 여백 (pt) — 축 라벨과 범례 자리
    margin_left: float = 52.0
    margin_right: float = 16.0
    margin_top: float = 56.0
    margin_bottom: float = 46.0
    #: 범례 높이 (pt). show_legend일 때 아래쪽에 더 확보한다.
    legend_height: float = 54.0
    #: 데이터 영역 바깥 여유 (m). 마커와 링이 축에 붙지 않게 한다.
    pad_m: float = 2.0


@dataclass
class PlacementInput:
    """그리기에 필요한 것 전부. 서버가 채워서 넘긴다."""

    topo: object
    #: BSS별 셀 반경 (m). 배치 생성기에서 온다. 없으면 원을 안 그린다.
    cell_radii: dict[int, float] = field(default_factory=dict)
    cca_pd_dbm: float = -76.0
    cca_ed_dbm: float = -62.0
    #: 데이터 도달 임계값 (잡음 + 요구 SNR + 마진). None이면 링을 생략한다.
    data_threshold_dbm: float | None = None
    mcs: int | None = None
    freq_ghz: float = 5.0
    path_loss: object | None = None
    #: link_budget_per_sta() 결과
    sta_links: list = field(default_factory=list)


# ======================================================================
# 축
# ======================================================================
def _nice_step(span: float, target: int = 6) -> float:
    """눈금 간격을 1/2/5 x 10^n 중에서 고른다."""
    if span <= 0:
        return 1.0
    raw = span / max(target, 1)
    exp = math.floor(math.log10(raw))
    base = raw / (10 ** exp)
    for cut, nice in ((1.5, 1.0), (3.0, 2.0), (7.0, 5.0)):
        if base < cut:
            return nice * (10 ** exp)
    return 10.0 * (10 ** exp)


def _ticks(lo: float, hi: float) -> list[float]:
    step = _nice_step(hi - lo)
    start = math.ceil(lo / step) * step
    out, v = [], start
    while v <= hi + step * 1e-6:
        out.append(round(v, 9))
        v += step
    return out


def _draw_axes(fig: Figure, vp: Viewport, opt: PlacementOptions) -> None:
    x0, x1 = vp.plot_x0, vp.plot_x1
    y0, y1 = vp.plot_y0, vp.plot_y1
    xs = _ticks(vp.x_min, vp.x_max)
    ys = _ticks(vp.y_min, vp.y_max)

    if opt.show_grid:
        for x in xs:
            fig.add(Line(x1=vp.px(x), y1=y0, x2=vp.px(x), y2=y1,
                         stroke=palette.GRID, width=0.5))
        for y in ys:
            fig.add(Line(x1=x0, y1=vp.py(y), x2=x1, y2=vp.py(y),
                         stroke=palette.GRID, width=0.5))

    fig.add(Rect(x=x0, y=y0, w=x1 - x0, h=y1 - y0,
                 fill=None, stroke=palette.AXIS, width=0.8))

    for x in xs:
        px = vp.px(x)
        fig.add(Line(x1=px, y1=y1, x2=px, y2=y1 + 3.5, stroke=palette.AXIS, width=0.8))
        fig.add(Text(x=px, y=y1 + 14, text=_fmt_m(x), size=8.5, anchor="middle",
                     fill=palette.AXIS))
    for y in ys:
        py = vp.py(y)
        fig.add(Line(x1=x0 - 3.5, y1=py, x2=x0, y2=py, stroke=palette.AXIS, width=0.8))
        fig.add(Text(x=x0 - 6, y=py + 3, text=_fmt_m(y), size=8.5, anchor="end",
                     fill=palette.AXIS))

    fig.add(Text(x=(x0 + x1) / 2, y=y1 + 30, text=label("x_axis", opt.lang),
                 size=9.5, anchor="middle", fill=palette.AXIS))
    # y축 라벨은 회전 없이 축 상자 왼쪽 위에 둔다 — 회전 텍스트는 두 백엔드에서
    # 정렬이 어긋나기 쉽고, 짧은 라벨이라 위에 두어도 읽힌다.
    fig.add(Text(x=x0, y=y0 - 7, text=label("y_axis", opt.lang),
                 size=9.5, anchor="start", fill=palette.AXIS))


def _fmt_m(v: float) -> str:
    return f"{v:g}"


# ======================================================================
# 본체
# ======================================================================
def empty_placement(opt: PlacementOptions | None = None) -> Figure:
    """`phy_model=ideal`이라 기하 배치가 없을 때.

    빈 화면을 주면 "GUI가 고장났나"가 되므로, **왜 없는지**를 그림 안에 적는다.
    """
    opt = opt or PlacementOptions()
    fig = Figure(opt.width, opt.height)
    fig.add(Rect(x=8, y=8, w=opt.width - 16, h=opt.height - 16,
                 fill=palette.FAINT, stroke=palette.MUTED, width=0.8, dash=(5, 4)))
    fig.add(Text(x=opt.width / 2, y=opt.height / 2, text=label("no_topology", opt.lang),
                 size=11, anchor="middle", fill=palette.MUTED))
    fig.notes.append(label("no_topology", opt.lang))
    return fig


def _bounds(data: PlacementInput, opt: PlacementOptions) -> tuple[float, float, float, float]:
    xs = [n.position.x for n in data.topo.nodes]
    ys = [n.position.y for n in data.topo.nodes]
    pad = opt.pad_m
    if data.cell_radii:
        # 셀 반경 원이 잘리지 않게 AP 기준으로 넓힌다.
        for n in data.topo.nodes:
            if n.is_ap and n.bss_id in data.cell_radii:
                r = data.cell_radii[n.bss_id]
                xs += [n.position.x - r, n.position.x + r]
                ys += [n.position.y - r, n.position.y + r]
    return min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad


def _walls(fig: Figure, vp: Viewport, data: PlacementInput, opt: PlacementOptions) -> bool:
    """셀 격자 경계를 벽으로 그린다.

    경로손실의 W는 **격자 좌표의 맨해튼 거리**지 기하학적 광선 추적이 아니다
    (docs/GUIDE.md 5절). 그래서 여기 그리는 선은 "이 경계를 넘으면 벽 하나를
    센다"는 뜻이고, 실제 벽의 위치·길이가 아니다. 범례에 그대로 적는다.
    """
    groups_x: dict[int, list[float]] = {}
    groups_y: dict[int, list[float]] = {}
    for n in data.topo.nodes:
        groups_x.setdefault(n.cell[0], []).append(n.position.x)
        groups_y.setdefault(n.cell[1], []).append(n.position.y)
    drawn = False
    for groups, axis in ((groups_x, "x"), (groups_y, "y")):
        keys = sorted(groups)
        for a, b in zip(keys, keys[1:]):
            edge = (max(groups[a]) + min(groups[b])) / 2.0
            if axis == "x":
                fig.add(Line(x1=vp.px(edge), y1=vp.plot_y0, x2=vp.px(edge), y2=vp.plot_y1,
                             stroke=palette.MUTED, width=1.6, dash=(1.5, 2.5),
                             tooltip=label("wall", opt.lang)))
            else:
                fig.add(Line(x1=vp.plot_x0, y1=vp.py(edge), x2=vp.plot_x1, y2=vp.py(edge),
                             stroke=palette.MUTED, width=1.6, dash=(1.5, 2.5),
                             tooltip=label("wall", opt.lang)))
            drawn = True
    return drawn


def _rings(fig: Figure, vp: Viewport, data: PlacementInput, node, opt: PlacementOptions) -> list[str]:
    """도달 반경 링. **AP와 STA가 다르다** — 그게 이 링의 요점이다."""
    from .geometry import reach_rings

    if data.path_loss is None:
        return []
    # 수신자는 STA로 가정한다 (STA 안테나 −2 dBi). AP를 받는 쪽으로 잡으면
    # 2 dB 더 멀리 가는데, 그림에 링 두 벌을 겹치면 읽히지 않는다.
    rx_gain = -2.0
    for other in data.topo.nodes:
        if not other.is_ap:
            rx_gain = other.antenna_gain_dbi
            break
    # 높이차: AP(3 m)가 송신할 때 STA(1 m)까지 2 m 차이가 난다.
    heights = {n.position.z for n in data.topo.nodes if not n.is_ap}
    sta_z = min(heights) if heights else node.position.z
    rings = reach_rings(
        data.path_loss,
        tx_power_dbm=node.tx_power_dbm, tx_gain_dbi=node.antenna_gain_dbi,
        rx_gain_dbi=rx_gain, cca_pd_dbm=data.cca_pd_dbm, cca_ed_dbm=data.cca_ed_dbm,
        data_threshold_dbm=data.data_threshold_dbm, freq_ghz=data.freq_ghz,
        height_delta_m=abs(node.position.z - sta_z), mcs=data.mcs,
    )
    styles = {
        "cca_pd": (palette.AXIS, (6, 3)),
        "cca_ed": (palette.MUTED, (2, 3)),
        "data": (palette.BLUISH_GREEN, (9, 3, 2, 3)),
    }
    notes = []
    cx, cy = vp.px(node.position.x), vp.py(node.position.y)
    # 라벨을 전부 12시에 두면 링 셋이 겹친다. 각도를 흩어서 붙인다.
    angles = (-90.0, -50.0, -130.0)
    for i, ring in enumerate(rings):
        if ring.radius_m <= 0:
            continue
        colour, dash = styles[ring.kind]
        tip = f"{ring.label} {ring.radius_m:.1f} m ({ring.threshold_dbm:.1f} dBm)"
        fig.add(Circle(cx=cx, cy=cy, r=vp.pr(ring.radius_m), fill=None, stroke=colour,
                       width=1.0, dash=dash, opacity=0.85, tooltip=tip, clip=True))
        # 링 위에 반경을 적는다 — 그림만 보고 거리를 읽을 수 있어야 한다.
        theta = math.radians(angles[i % len(angles)])
        r = vp.pr(ring.radius_m)
        fig.add(Text(x=cx + r * math.cos(theta), y=cy + r * math.sin(theta) - 4,
                     text=f"{ring.label} {ring.radius_m:.0f} m", size=7.5,
                     anchor="middle", fill=colour, clip=True))
        notes.append(tip)
    return notes


def _marker(fig: Figure, vp: Viewport, node, colour: str, opt: PlacementOptions,
            *, selected: bool, below_mcs: bool, tooltip: str,
            labels: list) -> None:
    px, py = vp.px(node.position.x), vp.py(node.position.y)
    meta = {"node": node.node_id, "bss": node.bss_id, "ap": int(node.is_ap)}
    if node.is_ap:
        fig.add(Rect(x=px - _AP_HALF, y=py - _AP_HALF, w=_AP_HALF * 2, h=_AP_HALF * 2,
                     fill=colour, stroke="#ffffff", width=1.0, meta=meta, tooltip=tooltip))
    else:
        fig.add(Circle(cx=px, cy=py, r=_STA_R, fill=colour, stroke="#ffffff",
                       width=0.8, meta=meta, tooltip=tooltip))
    if below_mcs:
        # 색만으로 구분하지 않는다 — 링을 하나 더 두른다. 히든 쌍 선과 색이 같으므로
        # 파선으로 두어 모양으로도 갈리게 한다 (흑백 인쇄 대비).
        fig.add(Circle(cx=px, cy=py, r=_STA_R + 3.0, fill=None, stroke=palette.BELOW_MCS,
                       width=1.4, dash=(2.5, 2), tooltip=tooltip))
    if selected:
        fig.add(Circle(cx=px, cy=py, r=_STA_R + 6.0, fill=None, stroke=palette.AXIS,
                       width=1.2, dash=(2, 2)))
    if opt.show_labels:
        # 라벨은 나중에 한꺼번에 그린다 (마커에 가리지 않도록).
        labels.append(Text(x=px + _STA_R + 3, y=py - _STA_R - 1, text=str(node.node_id),
                           size=7.5, fill=palette.AXIS))


def _legend(fig: Figure, opt: PlacementOptions, entries: list[tuple[str, str, str]]) -> None:
    """범례. entries = [(모양, 색, 글자)]. 모양은 'square'/'circle'/'line'/'dash'/'arrow'.

    줄이 넘치면 **그림 높이를 늘린다.** 고정 높이로 두면 항목이 많을 때
    (BSS 여러 개 + 관계선 여러 종류) 범례가 잘려 나간다 — 그림만 보고 읽을 수
    없게 되므로 자르는 쪽이 더 나쁘다.
    """
    x = opt.margin_left
    y = opt.height - opt.legend_height + 14
    size = 8.5
    for shape, colour, text in entries:
        w = 14 + text_width(text, size) + 14
        if x + w > opt.width - opt.margin_right:
            x = opt.margin_left
            y += 15
        cy = y
        if shape == "square":
            fig.add(Rect(x=x, y=cy - 4, w=8, h=8, fill=colour))
        elif shape == "circle":
            fig.add(Circle(cx=x + 4, cy=cy, r=4, fill=colour))
        elif shape == "ring":
            fig.add(Circle(cx=x + 4, cy=cy, r=4.5, fill=None, stroke=colour, width=1.4))
        elif shape == "ring_dash":
            fig.add(Circle(cx=x + 4, cy=cy, r=4.5, fill=None, stroke=colour, width=1.4,
                           dash=(2.5, 2)))
        elif shape == "line":
            fig.add(Line(x1=x, y1=cy, x2=x + 10, y2=cy, stroke=colour, width=1.8))
        elif shape == "dash":
            fig.add(Line(x1=x, y1=cy, x2=x + 10, y2=cy, stroke=colour, width=1.4, dash=(3, 2)))
        elif shape == "arrow":
            fig.extend(arrow(x, cy, x + 12, cy, stroke=colour, width=1.2, head=4))
        fig.add(Text(x=x + 15, y=cy + 3, text=text, size=size, fill=palette.AXIS))
        x += w
    fig.height = max(fig.height, y + 14)


def render_placement(data: PlacementInput, opt: PlacementOptions | None = None) -> Figure:
    opt = opt or PlacementOptions()
    topo = data.topo
    if topo is None or not topo.nodes:
        return empty_placement(opt)

    legend_space = opt.legend_height if opt.show_legend else 0.0
    fig = Figure(opt.width, opt.height)
    x_min, x_max, y_min, y_max = _bounds(data, opt)
    vp = Viewport(
        x_min, x_max, y_min, y_max,
        left=opt.margin_left, top=opt.margin_top,
        width=opt.width - opt.margin_left - opt.margin_right,
        height=opt.height - opt.margin_top - opt.margin_bottom - legend_space,
    )

    fig.clip_rect = (vp.plot_x0, vp.plot_y0, vp.plot_x1 - vp.plot_x0,
                     vp.plot_y1 - vp.plot_y0)

    if opt.title:
        fig.add(Text(x=opt.margin_left, y=20, text=opt.title, size=12, bold=True))
    if opt.subtitle:
        fig.add(Text(x=opt.margin_left, y=34, text=opt.subtitle, size=8.5, fill=palette.MUTED))

    _draw_axes(fig, vp, opt)

    legend: list[tuple[str, str, str]] = []
    has_walls = False
    if opt.show_walls:
        has_walls = _walls(fig, vp, data, opt)

    # --- 셀 반경 ---
    if opt.show_cell_radius:
        for n in topo.nodes:
            if n.is_ap and n.bss_id in data.cell_radii:
                r = data.cell_radii[n.bss_id]
                fig.add(Circle(
                    cx=vp.px(n.position.x), cy=vp.py(n.position.y), r=vp.pr(r),
                    fill=palette.bss_color(n.bss_id), stroke=palette.bss_color(n.bss_id),
                    width=0.8, dash=(4, 3), opacity=0.07, clip=True,
                    tooltip=f"{label('bss', opt.lang)} {n.bss_id} "
                            f"{label('cell_radius', opt.lang)} {r:g} m",
                ))

    # --- 도달 반경 링 ---
    ring_nodes = []
    if opt.rings == "aps":
        ring_nodes = [n for n in topo.nodes if n.is_ap]
    elif opt.rings == "selected" and opt.selected is not None:
        ring_nodes = [n for n in topo.nodes if n.node_id == opt.selected]
    for n in ring_nodes:
        notes = _rings(fig, vp, data, n, opt)
        fig.notes.extend(f"node {n.node_id}: {t}" for t in notes)
    if ring_nodes and len({tuple(n.cell) for n in topo.nodes}) > 1:
        # 링은 등방 원인데 벽은 방향에 따라 걸린다 — 벽 너머로는 실제보다 멀리 그려진다.
        fig.notes.append(
            "도달 반경 링은 벽을 세지 않는다 (등방 원이다). Enterprise 벽 하나당 "
            "7 dB이므로 벽 너머 실제 도달은 0.63배다 — docs/GUIDE.md 5절"
            if opt.lang == "ko" else
            "Reach rings ignore walls (they are isotropic circles). One enterprise "
            "wall costs 7 dB, i.e. 0.63x the distance beyond it")
    if ring_nodes:
        legend += [
            ("dash", palette.AXIS, label("reach_pd", opt.lang)),
            ("dash", palette.MUTED, label("reach_ed", opt.lang)),
        ]
        if data.data_threshold_dbm is not None:
            legend.append(("dash", palette.BLUISH_GREEN, label("reach_data", opt.lang)))

    pos = {n.node_id: n.position for n in topo.nodes}

    # --- 센싱 관계 ---
    if opt.show_hidden:
        pairs = topo.hidden_pairs(data.cca_pd_dbm)
        for a, b in pairs:
            fig.add(Line(
                x1=vp.px(pos[a].x), y1=vp.py(pos[a].y),
                x2=vp.px(pos[b].x), y2=vp.py(pos[b].y),
                stroke=palette.HIDDEN, width=1.8, opacity=0.75, clip=True,
                tooltip=f"{label('hidden_pair', opt.lang)}: {a} - {b}",
            ))
        if pairs:
            legend.append(("line", palette.HIDDEN, label("hidden_pair", opt.lang)))

    if opt.show_asymmetric:
        from .observables import sensing_relations

        rel = sensing_relations(topo, data.cca_pd_dbm)
        for item in rel["asymmetric_pairs"]:
            t, l = item["talker"], item["listener"]
            fig.extend(arrow(
                vp.px(pos[t].x), vp.py(pos[t].y), vp.px(pos[l].x), vp.py(pos[l].y),
                stroke=palette.ASYMMETRIC, width=1.0, dash=(4, 2), opacity=0.7,
                head=5.0, shorten=6.0,
                tooltip=f"{label('asymmetric_pair', opt.lang)}: {l} <- {t}",
            ))
        if rel["asymmetric_pairs"]:
            legend.append(("arrow", palette.ASYMMETRIC, label("asymmetric_pair", opt.lang)))

    # --- 선택 노드 기준 ---
    # 양방향을 각각 화살표로 그리면 상호 가청 쌍마다 선이 두 개 겹쳐 아무것도
    # 안 보인다. **상호 가청은 선 하나, 한쪽만 들리는 것만 화살표**로 그린다 —
    # 그러면 그림에 남는 화살표가 곧 비대칭 관계다.
    if opt.selected is not None and opt.selected in pos:
        from .observables import neighbourhood

        nb = neighbourhood(topo, opt.selected, data.cca_pd_dbm)
        hears, heard_by = set(nb["hears"]), set(nb["heard_by"])
        sx, sy = vp.px(pos[opt.selected].x), vp.py(pos[opt.selected].y)
        for other in sorted(hears & heard_by):
            fig.add(Line(x1=sx, y1=sy, x2=vp.px(pos[other].x), y2=vp.py(pos[other].y),
                         stroke=palette.HEARS, width=0.9, opacity=0.55, clip=True,
                         tooltip=f"{opt.selected} <-> {other}"))
        for other in sorted(hears - heard_by):
            fig.extend(arrow(vp.px(pos[other].x), vp.py(pos[other].y), sx, sy,
                             stroke=palette.ASYMMETRIC, width=1.3, opacity=0.9,
                             head=5.5, shorten=7.0,
                             tooltip=f"{label('asymmetric_pair', opt.lang)}: "
                                     f"{opt.selected} <- {other}"))
        for other in sorted(heard_by - hears):
            fig.extend(arrow(sx, sy, vp.px(pos[other].x), vp.py(pos[other].y),
                             stroke=palette.ASYMMETRIC, width=1.3, dash=(5, 2),
                             opacity=0.9, head=5.5, shorten=7.0,
                             tooltip=f"{label('asymmetric_pair', opt.lang)}: "
                                     f"{opt.selected} -> {other}"))
        legend.append(("line", palette.HEARS, label("mutual", opt.lang)))
        if hears ^ heard_by:
            legend.append(("arrow", palette.ASYMMETRIC, label("one_way", opt.lang)))

    # --- 노드 ---
    node_labels: list = []
    below = {l.sta_id for l in data.sta_links if l.below_configured_mcs}
    snr = {l.sta_id: l.snr_db for l in data.sta_links}
    for n in topo.nodes:
        role = label("ap" if n.is_ap else "sta", opt.lang)
        tip = (f"{role} {n.node_id} | BSS {n.bss_id} | "
               f"({n.position.x:.1f}, {n.position.y:.1f}) m | "
               f"{n.tx_power_dbm:g} dBm {n.antenna_gain_dbi:+g} dBi")
        if n.node_id in snr:
            tip += f" | SNR {snr[n.node_id]:.1f} dB"
        _marker(fig, vp, n, palette.bss_color(n.bss_id), opt,
                selected=(n.node_id == opt.selected),
                below_mcs=(opt.show_below_mcs and n.node_id in below), tooltip=tip,
                labels=node_labels)
    fig.extend(node_labels)

    # --- 범례 ---
    if opt.show_legend:
        bss_ids = sorted({n.bss_id for n in topo.nodes})
        head: list[tuple[str, str, str]] = []
        for b in bss_ids[:6]:
            head.append(("square", palette.bss_color(b), f"{label('ap', opt.lang)} {b}"))
        head.append(("circle", palette.MUTED, label("sta", opt.lang)))
        if opt.show_cell_radius and data.cell_radii:
            head.append(("dash", palette.BLUE, label("cell_radius", opt.lang)))
        if has_walls:
            head.append(("dash", palette.MUTED, label("wall", opt.lang)))
        if opt.show_below_mcs and below:
            head.append(("ring_dash", palette.BELOW_MCS, label("below_mcs", opt.lang)))
        _legend(fig, opt, head + legend)

    return fig
