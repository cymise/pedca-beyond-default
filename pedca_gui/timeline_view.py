"""프레임 타임라인 (Gantt) — 누가 언제 무엇을 보냈고 누가 받았는가.

MAC 디버깅에 가장 쓸모 있는 뷰다. 재료는 `pedca_sim.trace`가 이미 다 기록한다
(기본 꺼짐, 켜도 동작 불변). GUI는 **소비자**다.

## 그림에서 반드시 구분해야 하는 것

- **`overlapped`는 "다른 파형과 겹쳤다"이지 충돌이 아니다.** 동시에 전송된
  DS-CTS들은 bit-identical PPDU라 합쳐진다 (`Frame.signal_identity()`).
  그것까지 빨갛게 칠하면 P-EDCA의 핵심 메커니즘을 고장으로 그리게 된다
- **그 플래그는 한쪽에만 붙는다** (docs/GUIDE.md 5b). `Channel.transmit()`이
  전송 시점에 "이미 매체에 있던 것"과 비교하므로 **나중에 올라간 프레임만**
  표시된다 — 먼저 올라간 쪽은 자기가 겹쳤다는 사실을 모른다. 그래서 그림은
  **쌍의 합집합**으로 표시한다 (`overlapped_ids`)
- **수신 실패**는 프레임이 아니라 (프레임, 수신자) 쌍의 성질이다. 여기서는
  **의도한 수신자**만 본다 — "AP가 이 RTS를 못 들었다"가 보고 싶은 것이고,
  무관한 STA의 overhearing 실패는 잡음이다 (docs/GUIDE.md 6절 함정 3)
- **수신 기록이 없는 것은 "못 받았다"가 아니다.** BUG-14/15/16 이후 프리앰블이
  자기 송신과 겹친 프레임(블라인드 프레임)은 그 STA의 수신기에 **존재하지 않고**,
  `ReceptionRecord`도 생기지 않는다. 즉 trace만으로는 "못 들었다"와 "안 왔다"를
  구분할 수 없으므로 툴팁에서 단정하지 않는다 (docs/PROMPT-gui.md 부록 3).
  `trace.receptions`가 꺼져 있으면 아예 표시하지 않는다 — 그때는 전 프레임이
  기록 없음이고, 그것을 그리면 화면이 의미 없는 표시로 덮인다
- **TXOP 묶음은 휴리스틱이다.** 시뮬레이터가 TXOP id를 기록하지 않으므로
  SIFS 간격과 참여 노드로 묶는다. 범례에 그렇게 적는다
- **A-MPDU는 막대에 `×k`로 적는다** (`FrameRecord.mpdu_count`). k가 1이면 적지
  않는다 — 단일 MPDU가 기본이고, 전부에 ×1을 붙이면 집성이 켜진 실행이 눈에 덜 띈다
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import palette
from .canvas import Figure, Line, Rect, Text, text_width
from .labels import label

__all__ = [
    "TimelineOptions", "render_timeline", "frame_status", "group_txops",
    "overlapped_ids",
]

#: 의도한 수신자가 없는 프레임 (DS-CTS는 브로드캐스트다)
BROADCAST = -1


@dataclass
class TimelineOptions:
    width: float = 960.0
    row_height: float = 18.0
    bar_height: float = 11.0
    lang: str = "ko"
    title: str | None = None
    margin_left: float = 74.0
    margin_right: float = 14.0
    margin_top: float = 40.0
    margin_bottom: float = 40.0
    #: 채널 점유 띠 높이 (pt). 0이면 안 그린다.
    occupancy_height: float = 26.0
    show_txop_bands: bool = True
    show_legend: bool = True
    #: 강조할 프레임 종류 (없으면 전부)
    kinds: tuple[str, ...] | None = None


def frame_status(frame: dict, receptions_by_frame: dict[int, list[dict]]) -> str:
    """의도한 수신자 기준의 결과.

    `"decoded"` / `"corrupted"` / `"no_record"` / `"broadcast"`.

    **`no_record`는 "못 받았다"가 아니다.** 예전 판은 이것을 `unheard`라고 부르고
    "수신 기록이 없으면 프리앰블도 못 잡은 것"이라고 적었는데, BUG-14/15/16 이후로는
    그렇게 읽을 수 없다 — 프리앰블이 자기 송신과 겹친 프레임은 그 STA의 수신기에
    아예 존재하지 않으므로 `ReceptionRecord`가 생기지 않고, 프레임이 도달하지
    않은 경우와 구분되지 않는다 (docs/PROMPT-gui.md 부록 3). 이름을 바꾼 것은
    그 구분을 코드에서 지우기 위해서다.
    """
    rx = frame.get("rx", BROADCAST)
    if rx is None or rx == BROADCAST:
        return "broadcast"
    for rec in receptions_by_frame.get(frame["frame_id"], ()):
        if rec["receiver"] == rx:
            return "decoded" if rec["decoded"] else "corrupted"
    return "no_record"


def overlapped_ids(frames: list[dict]) -> set[int]:
    """겹침 표시 대상 — **표시된 프레임과 시간이 겹치는 것까지 합집합**으로.

    `FrameRecord.overlapped`는 같은 틱 쌍 중 **한쪽에만** 붙는다 (docs/GUIDE.md 5b):
    `Channel.transmit()`이 전송 시점에 "이미 매체에 올라와 있던 것"과만 비교하므로,
    먼저 올라간 프레임은 자기가 나중 것과 겹쳤다는 사실을 모른다. 한쪽만 테두리를
    두르면 그림에서 충돌이 절반만 보인다.

    합집합이 과다 표시가 되지 않는 이유: 표시된 프레임 F와 시간이 겹치는 X는
    (a) F와 파형이 다르면 그 자체로 "다른 파형과 겹친" 프레임이고,
    (b) F와 동일 파형(동시 DS-CTS)이면 시작·끝이 같으므로 F를 겹치게 만든 제3의
    파형과도 똑같이 겹친다. 어느 쪽이든 X는 실제로 겹쳤다.
    """
    flagged = [f for f in frames if f.get("overlapped")]
    ids = {f["frame_id"] for f in flagged}
    for f in flagged:
        for g in frames:
            if g["frame_id"] in ids:
                continue
            if g["start_time"] < f["end_time"] and f["start_time"] < g["end_time"]:
                ids.add(g["frame_id"])
    return ids


def group_txops(frames: list[dict], sifs_us: int = 13, slack_us: int = 4) -> list[dict]:
    """SIFS 간격으로 이어진 프레임을 하나의 TXOP 묶음으로 본다.

    **휴리스틱이다.** 시뮬레이터가 TXOP 경계를 기록하지 않으므로 시간 간격과
    참여 노드로 추정한다. RTS->CTS->DATA->ACK가 전형이고, 간격이 SIFS를 넘거나
    참여 노드가 완전히 달라지면 끊는다.
    """
    ordered = sorted(frames, key=lambda f: (f["start_time"], f["frame_id"]))
    groups: list[dict] = []
    current: dict | None = None
    for f in ordered:
        parties = {f["tx"]} | ({f["rx"]} if f.get("rx", BROADCAST) != BROADCAST else set())
        if (
            current is not None
            and f["start_time"] - current["end"] <= sifs_us + slack_us
            and f["start_time"] >= current["end"]
            and (parties & current["parties"])
        ):
            current["end"] = max(current["end"], f["end_time"])
            current["parties"] |= parties
            current["frames"].append(f["frame_id"])
        else:
            current = {
                "start": f["start_time"], "end": f["end_time"],
                "parties": set(parties), "frames": [f["frame_id"]],
            }
            groups.append(current)
    # 프레임 하나짜리는 묶음이 아니다.
    return [g for g in groups if len(g["frames"]) > 1]


def _time_ticks(start: float, end: float, target: int = 8) -> list[float]:
    span = max(end - start, 1e-9)
    raw = span / target
    exp = math.floor(math.log10(raw))
    base = raw / (10 ** exp)
    step = next((n * 10 ** exp for cut, n in ((1.5, 1.0), (3.0, 2.0), (7.0, 5.0))
                 if base < cut), 10.0 * 10 ** exp)
    first = math.ceil(start / step) * step
    out, v = [], first
    while v <= end + step * 1e-6:
        out.append(v)
        v += step
    return out


def _row_label(node_id: int, ap_ids: set[int], lang: str) -> str:
    role = label("ap" if node_id in ap_ids else "sta", lang)
    return f"{role} {node_id}"


def render_timeline(
    frames: list[dict],
    receptions: list[dict],
    *,
    start_us: int,
    end_us: int,
    ap_ids: set[int] | None = None,
    opt: TimelineOptions | None = None,
    truncated: bool = False,
    receptions_recorded: bool | None = None,
) -> Figure:
    """프레임 Gantt.

    `receptions_recorded`가 False면 수신 결과(✗·기록 없음)를 **아예 그리지 않는다**.
    None이면 `receptions`가 비었는지로 추정한다 — 기록이 꺼진 실행에서는 전 프레임이
    "기록 없음"이 되고, 그걸 그리면 화면이 의미 없는 표시로 덮인다.
    """
    opt = opt or TimelineOptions()
    ap_ids = ap_ids or set()
    if receptions_recorded is None:
        receptions_recorded = bool(receptions)
    if opt.kinds:
        frames = [f for f in frames if f["kind"] in opt.kinds]

    rows = sorted({f["tx"] for f in frames})
    if not rows:
        fig = Figure(opt.width, 140)
        fig.add(Text(x=opt.width / 2, y=70, size=11, anchor="middle", fill=palette.MUTED,
                     text=("이 구간에 전송이 없다" if opt.lang == "ko"
                           else "no transmission in this window")))
        return fig

    plot_h = len(rows) * opt.row_height
    height = (opt.margin_top + plot_h + opt.occupancy_height + opt.margin_bottom
              + (18 if opt.show_legend else 0))
    fig = Figure(opt.width, height)
    x0 = opt.margin_left
    x1 = opt.width - opt.margin_right
    y0 = opt.margin_top
    span = max(end_us - start_us, 1)

    def px(t: float) -> float:
        return x0 + (t - start_us) / span * (x1 - x0)

    fig.clip_rect = (x0, y0 - 2, x1 - x0, plot_h + opt.occupancy_height + 6)

    if opt.title:
        fig.add(Text(x=x0, y=18, text=opt.title, size=11, bold=True))

    # --- 격자와 시간축 ---
    ticks = _time_ticks(start_us, end_us)
    for t in ticks:
        fig.add(Line(x1=px(t), y1=y0, x2=px(t), y2=y0 + plot_h + opt.occupancy_height,
                     stroke=palette.GRID, width=0.5))
        fig.add(Text(x=px(t), y=y0 + plot_h + opt.occupancy_height + 14,
                     text=f"{t / 1000.0:g}", size=8, anchor="middle", fill=palette.AXIS))
    fig.add(Text(x=(x0 + x1) / 2, y=y0 + plot_h + opt.occupancy_height + 28,
                 text=label("timeline_time", opt.lang), size=9, anchor="middle",
                 fill=palette.AXIS))

    # --- 행 ---
    row_y = {}
    for i, node in enumerate(rows):
        y = y0 + i * opt.row_height + opt.row_height / 2
        row_y[node] = y
        if i % 2 == 0:
            fig.add(Rect(x=x0, y=y - opt.row_height / 2, w=x1 - x0, h=opt.row_height,
                         fill=palette.FAINT, opacity=0.6))
        fig.add(Text(x=x0 - 6, y=y + 3, text=_row_label(node, ap_ids, opt.lang),
                     size=8, anchor="end", fill=palette.AXIS))

    # --- TXOP 묶음 (배경 띠) ---
    if opt.show_txop_bands:
        for g in group_txops(frames):
            ys = [row_y[n] for n in g["parties"] if n in row_y]
            if len(ys) < 1:
                continue
            top = min(ys) - opt.bar_height / 2 - 2
            bottom = max(ys) + opt.bar_height / 2 + 2
            fig.add(Rect(x=px(g["start"]), y=top, w=max(px(g["end"]) - px(g["start"]), 1),
                         h=bottom - top, fill=palette.AXIS, opacity=0.06, clip=True,
                         tooltip=f"{label('txop', opt.lang)}: {len(g['frames'])} frames"))

    # --- 프레임 막대 ---
    by_frame: dict[int, list[dict]] = {}
    for r in receptions:
        by_frame.setdefault(r["frame_id"], []).append(r)

    # 겹침은 **쌍의 합집합**으로 본다 (한쪽에만 붙는 플래그다 — `overlapped_ids`).
    overlaps = overlapped_ids(frames)

    for f in frames:
        y = row_y[f["tx"]]
        bx = px(f["start_time"])
        bw = max(px(f["end_time"]) - bx, 1.2)
        status = frame_status(f, by_frame)
        overlapped = f["frame_id"] in overlaps
        mpdus = int(f.get("mpdu_count") or 1)
        colour = palette.frame_color(f["kind"])
        tip = (f"#{f['frame_id']} {f['kind'].upper()} {f['tx']}"
               f"{'' if f.get('rx', BROADCAST) == BROADCAST else ' -> ' + str(f['rx'])} | "
               f"{f['start_time']}-{f['end_time']} us")
        if f.get("ac"):
            tip += f" | AC_{f['ac']}"
        if mpdus > 1:
            tip += f" | {label('ampdu', opt.lang)} x{mpdus}"
        if f.get("via_pedca"):
            tip += " | via P-EDCA"
        if receptions_recorded:
            # **"못 받았다"고 단정하지 않는다** (모듈 독스트링). 기록이 없는 것은
            # 블라인드 프레임일 수도, 도달하지 않은 것일 수도 있다.
            tip += (f" | {label('no_record', opt.lang)}" if status == "no_record"
                    else f" | {status}")
        if overlapped:
            tip += f" | {label('overlapped', opt.lang)}"
            if not f.get("overlapped"):
                # 플래그는 상대 쪽에 붙었다. 그림이 쌍을 다 표시한다는 것을 말해 준다.
                tip += " (쌍의 상대에 기록됨)" if opt.lang == "ko" else " (flagged on the peer)"
        # DS-CTS는 P-EDCA의 주인공이므로 막대를 키워 눈에 띄게 한다.
        bh = opt.bar_height * (1.5 if f["kind"] == "ds_cts" else 1.0)
        fig.add(Rect(x=bx, y=y - bh / 2, w=bw, h=bh,
                     fill=colour, stroke=None, clip=True,
                     meta={"frame": f["frame_id"], "kind": f["kind"],
                           "mpdu_count": mpdus}, tooltip=tip))
        if overlapped:
            # 겹침은 테두리로. 색을 바꾸면 프레임 종류가 안 보인다.
            fig.add(Rect(x=bx, y=y - opt.bar_height / 2, w=bw, h=opt.bar_height,
                         fill=None, stroke=palette.HIDDEN, width=1.2, clip=True,
                         tooltip=label("overlapped", opt.lang)))
        if mpdus > 1 and bw >= 14:
            # A-MPDU 크기. 막대가 좁으면 글자가 넘치므로 툴팁에만 남긴다.
            fig.add(Text(x=bx + bw / 2, y=y + 3, text=f"x{mpdus}", size=7,
                         anchor="middle", fill=palette.PAPER, clip=True,
                         tooltip=f"{label('ampdu', opt.lang)}: {mpdus}"))
        if not receptions_recorded:
            continue
        if status == "corrupted":
            # 의도한 수신자가 **기록된** 실패를 냈다. 막대 오른쪽에 X.
            mx, my = min(bx + bw + 4, x1 - 3), y
            fig.add(Line(x1=mx - 3, y1=my - 3, x2=mx + 3, y2=my + 3,
                         stroke=palette.HIDDEN, width=1.3, clip=True,
                         tooltip=f"{label('not_decoded', opt.lang)}: rx={f['rx']}"))
            fig.add(Line(x1=mx - 3, y1=my + 3, x2=mx + 3, y2=my - 3,
                         stroke=palette.HIDDEN, width=1.3, clip=True))
        elif status == "no_record":
            # 기록이 없다. **X를 쓰지 않는다** — X는 "실패"로 읽힌다.
            mx, my = min(bx + bw + 5, x1 - 3), y
            fig.add(Text(x=mx, y=my + 3, text="?", size=9, anchor="middle",
                         fill=palette.MUTED, clip=True,
                         tooltip=f"{label('no_record', opt.lang)}: rx={f['rx']}"))

    # --- 채널 점유 띠 ---
    if opt.occupancy_height > 0:
        oy = y0 + plot_h + 6
        oh = opt.occupancy_height - 10
        fig.add(Rect(x=x0, y=oy, w=x1 - x0, h=oh, fill=None, stroke=palette.GRID, width=0.6))
        for lo, hi, count in _occupancy_runs(frames, start_us, end_us):
            if count == 0:
                continue
            # 겹친 전송은 더 진하게. 1개면 옅은 회색, 2개 이상이면 주황 계열.
            colour = palette.MUTED if count == 1 else palette.HIDDEN
            fig.add(Rect(x=px(lo), y=oy, w=max(px(hi) - px(lo), 0.7), h=oh,
                         fill=colour, opacity=0.35 if count == 1 else 0.75, clip=True,
                         tooltip=f"{lo}-{hi} us: {count} tx"))
        fig.add(Text(x=x0 - 6, y=oy + oh / 2 + 3, text=label("occupancy", opt.lang),
                     size=8, anchor="end", fill=palette.AXIS,
                     tooltip=("겹친 전송은 진하게 — 이것은 매체 시간 중첩이지 "
                              "수신 실패가 아니다" if opt.lang == "ko" else
                              "darker = overlapping transmissions (medium overlap, "
                              "not reception failure)")))

    # --- 범례 ---
    if opt.show_legend:
        lx = x0
        ly = height - 12
        kinds = sorted({f["kind"] for f in frames})
        for kind in kinds:
            fig.add(Rect(x=lx, y=ly - 6, w=9, h=9, fill=palette.frame_color(kind)))
            fig.add(Text(x=lx + 12, y=ly + 1, text=kind.upper(), size=8, fill=palette.AXIS))
            lx += 12 + text_width(kind.upper(), 8) + 12
        fig.add(Rect(x=lx, y=ly - 6, w=9, h=9, fill=None, stroke=palette.HIDDEN, width=1.2))
        fig.add(Text(x=lx + 12, y=ly + 1, text=label("overlapped", opt.lang), size=8,
                     fill=palette.AXIS))
        lx += 12 + text_width(label("overlapped", opt.lang), 8) + 12
        if receptions_recorded:
            fig.add(Line(x1=lx, y1=ly - 5, x2=lx + 8, y2=ly + 3,
                         stroke=palette.HIDDEN, width=1.3))
            fig.add(Line(x1=lx, y1=ly + 3, x2=lx + 8, y2=ly - 5,
                         stroke=palette.HIDDEN, width=1.3))
            fig.add(Text(x=lx + 12, y=ly + 1, text=label("not_decoded", opt.lang),
                         size=8, fill=palette.AXIS))
            lx += 12 + text_width(label("not_decoded", opt.lang), 8) + 12
            fig.add(Text(x=lx + 4, y=ly + 1, text="?", size=9, anchor="middle",
                         fill=palette.MUTED))
            fig.add(Text(x=lx + 12, y=ly + 1, text=label("no_record", opt.lang),
                         size=8, fill=palette.AXIS))

    if truncated:
        fig.notes.append(label("truncated", opt.lang))
    if not receptions_recorded:
        fig.notes.append(label("receptions_off", opt.lang))
    # 겹침 표시가 왜 플래그 수보다 많은지 그림 안에서 설명한다 (한쪽에만 붙는 플래그다).
    flagged = sum(1 for f in frames if f.get("overlapped"))
    if overlaps and len(overlaps) > flagged:
        fig.notes.append(
            f"겹침 표시 {len(overlaps)}건 = 기록된 플래그 {flagged}건의 **쌍 합집합** "
            "— trace의 overlapped는 같은 틱 쌍 중 한쪽에만 붙는다 (GUIDE 5b)"
            if opt.lang == "ko" else
            f"{len(overlaps)} marked = union of the {flagged} recorded flags "
            "(trace flags only one side of a same-tick pair)"
        )
    return fig


def _occupancy_runs(frames: list[dict], start_us: int, end_us: int) -> list[tuple[int, int, int]]:
    """구간별 동시 전송 수. 스윕 라인으로 센다."""
    events: list[tuple[int, int]] = []
    for f in frames:
        events.append((max(f["start_time"], start_us), 1))
        events.append((min(f["end_time"], end_us), -1))
    events.sort()
    runs: list[tuple[int, int, int]] = []
    count = 0
    prev = start_us
    for t, delta in events:
        if t > prev and count >= 0:
            runs.append((prev, t, count))
        count += delta
        prev = t
    if prev < end_us:
        runs.append((prev, end_us, count))
    return runs
