"""결과를 UI가 쓸 모양으로.

**지표 이름이 무엇을 재는지 드러내야 한다** (docs/PROMPT-gui.md C절,
docs/GUIDE.md 6절). 그냥 "충돌률"이라고 띄우면 오해를 만든다:

  - `collision_rate`는 **매체 전역의 시간 중첩**이다. 공간적으로 떨어진 BSS가
    동시에 전송하기만 해도 오른다 (AP 간격 80 m에서 0.999인데 실제 수신 손상은 0.111)
  - `rx_corruption_rate()`는 **overhearing에 지배**된다. 자기에게 오지 않은 프레임을
    엿듣다 깨진 것이 대부분이라 모델 간 비교에 쓸 수 없다
  - **드롭은 무작위 결측이 아니라 꼬리의 검열**이다. 드롭이 있는 상태의 p99는
    오른쪽 꼬리를 잘라내고 잰 값이다

그래서 각 지표에 `label`(무엇을 재는가)과 `caveat`(무엇을 못 재는가)를 붙여
그대로 UI 툴팁으로 내보낸다.
"""

from __future__ import annotations

from pedca_sim.metrics import RunResult, percentile

from .reference import reference_table, scenario_kpi

__all__ = [
    "METRIC_NOTES", "results_payload", "latency_curve", "occupancy_series",
    "sta_extras",
]

PCTS = (50, 90, 95, 99, 99.9)

METRIC_NOTES: dict[str, dict[str, str]] = {
    "mean_latency": {
        "label": "AC_VO 평균 지연",
        "unit": "us",
        "caveat": "큐 진입 -> 전송 완료. **성공한 프레임만** 센다. 드롭이 있으면 함께 볼 것",
    },
    "percentiles": {
        "label": "AC_VO 지연 백분위",
        "unit": "us",
        "caveat": "P-EDCA의 주장은 꼬리에 있다 (D2.0 §37.2.2 ¶0). "
                  "드롭이 0이 아니면 꼬리가 검열된 값이다",
    },
    "drop_rate": {
        "label": "폐기율 (retry limit 초과)",
        "unit": "",
        "caveat": "가장 오래 걸린 프레임부터 버려진다 — 지연 백분위와 **반드시 함께** 볼 것",
    },
    "fairness": {
        "label": "Jain fairness (지연의 역수)",
        "unit": "",
        "caveat": "AGILE 논문 식 (4)(5). 성공 프레임이 있는 STA만 들어간다",
    },
    "medium_overlap_rate": {
        "label": "매체 시간 중첩률",
        "unit": "",
        "caveat": "코드의 collision_rate다. **매체 전역의 시간 중첩**이라 공간 재사용을 "
                  "구분하지 못한다 — 멀리 떨어진 BSS가 동시에 보내기만 해도 오른다. "
                  "'충돌률'로 읽지 말 것",
    },
    "rx_corruption_rate": {
        "label": "수신 손상률 (수신자 기준)",
        "unit": "",
        "caveat": "대부분 자기에게 오지 않은 프레임의 overhearing 실패다. "
                  "precise는 no-restart라 등록 자체가 적다 — **모델 간 비교 불가**",
    },
    "ds_transmitted": {
        "label": "DS-CTS 전송 횟수",
        "unit": "",
        "caveat": "동시에 전송된 DS-CTS는 동일 파형이라 충돌이 아니다 (합쳐진다)",
    },
    "txops": {
        "label": "TXOP 획득 (P-EDCA / EDCA)",
        "unit": "",
        "caveat": "P-EDCA로 잡은 TXOP과 일반 EDCA로 잡은 TXOP의 수",
    },
    "lifetime_dropped": {
        "label": "폐기 (MSDU lifetime 만료)",
        "unit": "",
        "caveat": "retry 한도 폐기(`drop_rate`)와 **별개**다 — 폐기 근거가 다르므로 "
                  "따로 센다 (§10.23.2.12.1). `msdu_lifetime_us`가 비어 있으면 "
                  "항상 0이다. 0이 아니면 폐기율이 폐기 전부를 세고 있지 않다",
    },
    "ampdu_mpdus": {
        "label": "A-MPDU 크기 k (MPDU/PPDU)",
        "unit": "",
        "caveat": "기록 단위는 **교환 시도**다 (실패한 A-MPDU도 센다). "
                  "BA(`block_ack_acs`)를 켜지 않으면 비어 있다",
    },
    "txop_exchanges": {
        "label": "TXOP당 완료 교환 수",
        "unit": "",
        "caveat": "다중 교환을 켠 AC의 **TXOP 시도**마다 한 항목이고, RTS에서 실패한 "
                  "TXOP은 0으로 남는다. `multi_exchange`를 켜지 않으면 비어 있다",
    },
}


def sta_extras(stations) -> dict[int, dict]:
    """`STA` 객체에만 있는 관측치를 모은다 (`RunResult`에 없는 것들).

    `ampdu_mpdus`와 `txop_exchanges`는 STA의 속성이고 `collect()`가 싣지 않는다
    (동작 해시에 넣는 값이 아니다 — `sta.py`의 필드 주석). GUI는 A-MPDU 크기와
    TXOP 구조를 보여주고 싶으므로 자식 프로세스에서 직접 읽는다.

    **리스트를 그대로 파이프에 태우지 않는다** — 2 s 실행에 STA당 수천 건이다.
    요약(개수·평균·최대)만 만들어 넘긴다.
    """
    return {
        s.id: {"ampdu_mpdus": list(s.ampdu_mpdus),
               "txop_exchanges": list(s.txop_exchanges)}
        for s in stations
    }


def _summarise(values: list[int]) -> dict:
    if not values:
        return {"n": 0, "mean": None, "max": None}
    return {"n": len(values), "mean": sum(values) / len(values), "max": max(values)}


def _group(res: RunResult, ac: str, *, pedca=None, bss=None) -> dict:
    values = res.latencies(ac, pedca=pedca, bss=bss)
    return {
        "n": len(values),
        "mean_us": (sum(values) / len(values)) if values else None,
        "percentiles_us": {str(p): (percentile(values, p) if values else None) for p in PCTS},
        "min_us": min(values) if values else None,
        "max_us": max(values) if values else None,
    }


def latency_curve(values: list[int], points: int = 101) -> list[list[float]]:
    """CDF 곡선 [[지연 us, 누적확률], ...].

    표본을 통째로 보내면 수천 개가 되므로 분위수 격자로 줄인다. 꼬리를 봐야 하므로
    **격자를 위쪽에 촘촘하게** 둔다 — 균등 격자면 p99 근처가 점 하나가 된다.
    """
    if not values:
        return []
    ordered = sorted(values)
    grid = []
    for i in range(points):
        f = i / (points - 1)
        # f를 위로 몰아준다 (f^0.5): 0.9~1.0 구간에 점이 더 많이 간다.
        grid.append(1.0 - (1.0 - f) ** 2 if f > 0.5 else f)
    grid = sorted(set(round(g, 6) for g in grid + [0.9, 0.95, 0.99, 0.999, 1.0]))
    # **표본 수보다 잘게 쪼개지 않는다.** N개 표본으로 1-CDF를 1/N보다 아래까지
    # 그리면 없는 정밀도를 그리는 것이고, CCDF 그림에서 꼬리가 절벽처럼 떨어지는
    # 가짜 모양이 된다.
    floor = 1.0 - 0.5 / len(ordered)
    grid = [g for g in grid if g <= floor] or [floor]
    return [[percentile(ordered, g * 100.0), g] for g in grid]


def results_payload(
    res: RunResult, *, ac: str = "VO", curves: bool = True,
    extras: dict[int, dict] | None = None, cfg=None, scenario: dict | None = None,
) -> dict:
    """RunResult -> JSON. 지표 이름과 함정 설명을 함께 싣는다.

    `extras`는 `sta_extras()`가 모은 STA 속성(A-MPDU·TXOP 교환), `scenario`는
    명세가 들고 다니는 프리셋 표시다 — 있으면 원문 대조표와 같은 KPI를 함께 싣는다
    (`reference.py`).
    """
    extras = extras or {}
    bss_ids = res.bss_ids()
    groups = [
        {"key": "all", "label": "전체 (measured BSS)", **_group(res, ac)},
        {"key": "pedca", "label": "P-EDCA STA", **_group(res, ac, pedca=True)},
        {"key": "legacy", "label": "legacy STA", **_group(res, ac, pedca=False)},
    ]
    for b in bss_ids:
        groups.append({"key": f"bss{b}", "label": f"BSS {b}", **_group(res, ac, bss=b)})

    drop = res.drop_rate(ac)
    payload = {
        "ac": ac,
        "sim_time_us": res.sim_time,
        "groups": groups,
        "fairness": res.fairness(ac),
        "drop_rate": drop,
        "drop_rate_pedca": res.drop_rate(ac, pedca=True),
        "drop_rate_legacy": res.drop_rate(ac, pedca=False),
        "be_drop_rate": res.drop_rate("BE"),
        "medium_overlap_rate": res.collision_rate(),
        "rx_corruption_rate": res.rx_corruption_rate(),
        "total_transmissions": res.total_transmissions,
        "medium_overlap_events": res.medium_collisions,
        "ds_transmitted": sum(s.ds_transmitted for s in res.sta_stats),
        "pedca_txops": sum(s.pedca_txops for s in res.sta_stats),
        "edca_txops": sum(s.edca_txops for s in res.sta_stats),
        # lifetime 폐기는 retry 폐기와 **별개 경로**다 (§10.23.2.12.1). 기본 설정
        # (lifetime 미적용)에서는 항상 0이므로 0이 아니면 그 자체가 정보다.
        "lifetime_dropped": sum(
            sum(s.lifetime_dropped.values()) for s in res.sta_stats
        ),
        "lifetime_dropped_ac": sum(
            s.lifetime_dropped.get(ac, 0) for s in res.sta_stats
        ),
        "config_summary": res.config_summary,
        "metric_notes": METRIC_NOTES,
        "per_sta": [
            {
                "sta_id": s.sta_id, "bss_id": s.bss_id, "is_ap": s.is_ap,
                "measured": s.measured, "pedca": s.pedca_enabled, "vo": s.vo_enabled,
                "success": s.success_count(ac), "dropped": s.dropped.get(ac, 0),
                "lifetime_dropped": s.lifetime_dropped.get(ac, 0),
                "mean_us": (s.mean_latency(ac) if s.success_count(ac) else None),
                "internal_collisions": s.internal_collisions.get(ac, 0),
                "external_failures": s.external_failures.get(ac, 0),
                "ds_transmitted": s.ds_transmitted,
                "pedca_txops": s.pedca_txops, "edca_txops": s.edca_txops,
                "ampdu": _summarise(
                    extras.get(s.sta_id, {}).get("ampdu_mpdus", [])),
                "txop_exchanges": _summarise(
                    extras.get(s.sta_id, {}).get("txop_exchanges", [])),
            }
            for s in res.sta_stats
        ],
        "warnings": [],
    }
    payload["ampdu"] = _summarise(
        [k for e in extras.values() for k in e.get("ampdu_mpdus", ())])
    payload["txop_exchanges"] = _summarise(
        [n for e in extras.values() for n in e.get("txop_exchanges", ())])
    payload["scenario"] = scenario or None
    payload["reference"] = reference_table(scenario)
    payload["kpi"] = scenario_kpi(res, cfg, scenario) if cfg is not None else None

    if drop > 0:
        payload["warnings"].append(
            f"AC_{ac} 폐기율이 {drop:.1%}다. **폐기되는 것은 가장 오래 걸린 프레임**이므로 "
            "지연 백분위가 꼬리를 잘라내고 잰 값이 된다 (docs/GUIDE.md 6절 함정 1). "
            "백분위를 비교하기 전에 폐기율을 맞추거나 검열을 보정할 것"
        )
    if payload["lifetime_dropped"]:
        payload["warnings"].append(
            f"MSDU lifetime 만료 폐기가 {payload['lifetime_dropped']}건이다 "
            f"(AC_{ac}에서 {payload['lifetime_dropped_ac']}건). **폐기율에 들어가지 "
            "않는 별도 경로**이므로(§10.23.2.12.1, `drop_rate`는 retry 폐기만 센다) "
            "지연 백분위는 여기서도 꼬리가 잘린 값이다 — BA를 켠 AC에서는 lifetime이 "
            "유일한 폐기 경로다 (docs/GUIDE.md 5c절)"
        )
    lb = (res.config_summary or {}).get("link_budget")
    if lb and lb.get("all_links_support_mcs") is False:
        payload["warnings"].append(
            f"링크 예산 미달 STA {lb['links_below_configured_mcs']}/{lb['links']}대. "
            "simple에서는 결과에 영향이 없지만(정보), **precise에서는 그 STA들이 "
            "데이터를 한 프레임도 못 보내면서 매체를 점유한다** — rate adaptation "
            "부재라는 모델 한계지 물리 현상이 아니다 (docs/GUIDE.md 8절)"
        )
    if curves:
        payload["curves"] = {
            "all": latency_curve(res.latencies(ac)),
            "pedca": latency_curve(res.latencies(ac, pedca=True)),
            "legacy": latency_curve(res.latencies(ac, pedca=False)),
        }
    return payload


def occupancy_series(frames, sim_time_us: int, bins: int = 200) -> list[list[float]]:
    """구간별 채널 점유 — [[구간 시작 us, 점유율, 중첩률], ...].

    - **점유율**: 매체에 무엇이든 실려 있던 시간의 비율 (겹친 전송을 합산하지 않는다.
      더하면 1을 넘고, 그러면 '이용률'이라고 부를 수 없다)
    - **중첩률**: 둘 이상이 동시에 실려 있던 시간의 비율. `collision_rate`와 같은
      성질의 값이므로 **충돌률이 아니다** — 공간적으로 떨어진 BSS가 동시에 보내기만
      해도 오른다 (docs/GUIDE.md 6절 함정 2)

    `frames`는 dict 또는 FrameRecord 어느 쪽이든 받는다.
    """
    if sim_time_us <= 0 or bins <= 0:
        return []
    width = sim_time_us / bins
    busy = [0.0] * bins
    over = [0.0] * bins

    events: list[tuple[int, int]] = []
    for f in frames:
        start = f["start_time"] if isinstance(f, dict) else f.start_time
        end = f["end_time"] if isinstance(f, dict) else f.end_time
        events.append((max(0, start), 1))
        events.append((min(sim_time_us, end), -1))
    events.sort()

    def deposit(lo: float, hi: float, count: int) -> None:
        """[lo, hi) 구간의 시간을 겹치는 bin들에 나눠 넣는다."""
        if hi <= lo or count <= 0:
            return
        first, last = int(lo / width), min(int((hi - 1e-9) / width), bins - 1)
        for b in range(max(first, 0), last + 1):
            seg = min(hi, (b + 1) * width) - max(lo, b * width)
            if seg <= 0:
                continue
            busy[b] += seg
            if count >= 2:
                over[b] += seg

    count = 0
    prev = 0.0
    for t, delta in events:
        deposit(prev, float(t), count)
        count += delta
        prev = float(t)
    deposit(prev, float(sim_time_us), count)

    return [
        [i * width, min(busy[i] / width, 1.0), min(over[i] / width, 1.0)]
        for i in range(bins)
    ]
