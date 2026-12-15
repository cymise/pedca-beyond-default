"""RL 부가 파일(`rl_series/*.json.gz`)에서 env 관측 좌표를 다시 계산한다 (RL 재학습 작업 묶음 2, DESIGN-agent-policy §7.14).

CWds 선별·후속·BE5·메뉴 v2 S3 상한 러너(`experiments/cwds_screen.py`, `s3_menu_v2.py` 등)는 실행마다 오프라인 RL용 부가 파일을
남겼다. 내용은 (1) **VO 조각 기록** `fragments` — VO STA 1–12의 MSDU/조각마다 `sta_id`·`enqueue_us`(큐 투입 시각)·`success_us`
(ACK/BlockAck로 성공 처리된 시각, −1 = 끝까지 큐에 남음, −2 = 폐기), STA 순 → 그 STA의 성공(처리 순) → 폐기 → 미완료 순, (2) **100 ms
칸 계수기** `bins` — 채널 전송(시작 시각)·겹침 플래그 충돌(시작 시각)·DS-CTS 수신 이벤트(이벤트 시작 시각)·BE TXOP 시도(RTS 시작) 등.

이 모듈은 그 기록으로 **1 s 미끄럼 창**(결정 38 — 500 ms마다, 창 = [T − 1 s, T))의 관측 v3 좌표를 env(`PedcaEnv._observe`)와 같은
규칙으로 다시 계산한다. 시뮬레이터를 돌리지 않는다. 표준 라이브러리만 쓴다(PyPy에서 돈다).

## 좌표별 재구성 — 무엇이 정확한가 (tests/test_rl_series.py가 실제 실행으로 좌표마다 맞댄다)

| 좌표 | 오프라인 계산 | env와 |
|---|---|---|
| 평균 VO 지연 | 창 안에 성공한 조각(`success_us` ∈ [a, T))의 `success_us − enqueue_us`, STA 순 → 처리 순으로 모아 합/개수 | **정확** — 같은 표본·같은 순서, 정수 합 |
| 최악 VO STA p95 | 모집단 = 게이트(활동 일정)가 창에 걸린 VO STA, STA마다 같은 표본의 `metrics.percentile` 95 → `env.worst_vo_p95_window` | **정확** |
| 결정 67 대체(표본 0 STA) | 창 끝 T에 큐에 남은 조각 = `enqueue_us < T` 이고 성공 시각 ≥ T(또는 −1) — FIFO라 처리 순 k번째(k = T 전 성공 수) | **정확** (폐기 −2가 없을 때 — 폐기 시각이 기록에 없다) |
| 충돌률 | `channel_collision_events` 칸 합 / `channel_transmissions` 칸 합 (분모 0이면 0.0) | **정확** — 두 계수기는 `Channel.transmit`(= 프레임 시작 시각)에서 오른다 |
| 활성 STA 수·활성 P-EDCA STA 수 | 조성·S3 구간 배치 → `harness.spec.s3_activity_windows`(실행이 쓴 것과 같은 함수) → `spans_overlap` | **정확** — 일정표 기준(결정 64 ①) |
| DS-CTS 수신 이벤트 | `ds_cts_received_events` 칸 합 — **이벤트 시작 시각** 귀속 | env는 **끝 시각** 귀속(`agent.ds_cts` "창 귀속"). 창 경계에 걸친 이벤트만 다르다(결정 64 ③) — 창마다 차이 ≤ 2 |
| 보상 v2 | 위 셋으로 `RewardWeightsV2.compute` | **정확** |
| 보상 v3의 b | **재구성할 수 없다** — 기록에 BE **성공**이 없고 BE TXOP **시도**(RTS 시작)만 있다 | 한쪽 한계만: 아래 |

**b(결정 77)의 한계.** b = 1 ⇔ 활성 BE STA가 있고 그 STA들의 BE 성공 합계가 0. 기록으로 확정되는 경우는 둘뿐이다: (1) 활성 BE STA가
없으면 b = 0, (2) 활성 BE STA가 있고 창 [a, T)와 그 앞 칸 [a − 100 ms, a)에 non-AP BE RTS가 하나도 없으면 b = 1(성공은 TXOP 안에서만
나고 TXOP는 RTS로 시작하며 BE TXOP 한도는 5 ms다 — 앞 칸 100 ms가 창 시작 전에 시작한 TXOP를 덮는다). 그 밖의 창은 시도가 있어도
성공 여부를 모른다 — `b_lower`·`b_upper`로 싣고 값은 만들지 않는다.

## 기록의 활동 일정 (`record_layout`)

- 정적(선별 형식, `composition` 키): 조성 하나가 에피소드 전체 — `s3_static_intel`과 같은 배치.
- 전환(`kind == "transition"`, `scenario` S3a·S3b): `phases`의 끝 시각과 S3 조성 순서(`S3_SCENARIO_COMPOSITIONS`). 첫 구간은 0부터
  (warm-up은 KPI 구간만 줄인다). 기록의 `phases[].kpi_sta_ids`(활성 VO)와 맞는지 확인한다.

STA 번호는 S3 배치 그대로다 — AP 0, VO 1–12(P-EDCA 멤버), BE 13–24(`harness.spec.s3_phase_plan`).

## 오프라인 전이 (결정 43 ①② — `offline_transitions`, DESIGN-agent-policy §7.14 D)

한 기록 안의 연속한 결정 시각 쌍만으로 (s, a, r, s′)를 만든다(실행끼리 잇지 않는다). 행동 = 그 시각에 걸린 메뉴 항목(`record_schedule` —
정적·고정 항목은 상수, 구간 오라클 P2는 구간 경계에서 바뀜), 보상 = **보상 v2**(정확). 보상 v3은 b를 만들 수 없어 거부한다 — 전이마다
s′ 창의 b 확정 한계만 싣는다.
"""

from __future__ import annotations

import bisect
import gzip
import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Iterable, Mapping, Sequence

from ..config import spans_overlap
from ..metrics import percentile
from .env import worst_vo_p95_window
from .types import RewardWeightsV2

__all__ = [
    "OFFLINE_REWARDS",
    "RL_BIN_US",
    "S3_COMPOSITIONS",
    "S3_SCENARIO_COMPOSITIONS",
    "SeriesIndex",
    "decision_times",
    "label_at",
    "load_rl_series",
    "offline_transitions",
    "record_layout",
    "record_schedule",
    "reward_v2_of",
    "window_features",
]

#: 부가 파일의 칸 길이 (`cwds_screen.BIN_US`).
RL_BIN_US = 100_000
#: S3 조성 (활성 VO, 활성 BE) — `cwds_screen.COMPOSITIONS`와 같은 값.
S3_COMPOSITIONS: dict[str, tuple[int, int]] = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}
#: S3a·S3b의 구간 조성 순서 — `s3_menu_v2.PHASE_COMPOSITIONS`·`s3_stage1.PHASE_COMPOSITIONS`와 같다.
S3_SCENARIO_COMPOSITIONS: dict[str, tuple[str, str, str]] = {
    "S3a": ("vo4_be12", "vo12_be12", "vo4_be12"),
    "S3b": ("vo12_be12", "vo12_be0", "vo12_be12"),
}
#: S3 배치의 STA 번호 (`harness.spec.s3_phase_plan`): VO 1–12, BE 13–24, AP 0.
VO_STA_IDS: tuple[int, ...] = tuple(range(1, 13))
BE_STA_IDS: tuple[int, ...] = tuple(range(13, 25))
NON_AP_STA_IDS: tuple[int, ...] = VO_STA_IDS + BE_STA_IDS
#: b의 아래 한계를 볼 때 창 앞에 더 보는 칸 수 — TXOP(BE 한도 ≤ 5 ms)가 창 시작 전에 시작했을 수 있다.
B_LOOKBACK_BINS = 1


def load_rl_series(path: str | Path) -> dict:
    """`rl_series/*.json.gz` 하나를 읽는다."""
    with gzip.open(Path(path), "rt", encoding="utf-8") as f:
        return json.load(f)


def record_layout(rl: Mapping) -> tuple[tuple[int, int, int], ...]:
    """기록의 S3 구간 배치 `((활성 VO, 활성 BE, 길이 us), ...)` (모듈 독스트링 "기록의 활동 일정")."""
    episode_us = int(rl["episode_us"])
    if rl.get("kind") == "transition":
        scenario = rl["scenario"]
        comps = S3_SCENARIO_COMPOSITIONS[scenario]
        phases = rl["phases"]
        if len(phases) != len(comps):
            raise ValueError(f"{scenario}: 구간 수 {len(phases)} ≠ {len(comps)}")
        layout = []
        start = 0
        for comp, phase in zip(comps, phases):
            num_vo, num_be = S3_COMPOSITIONS[comp]
            if list(phase["kpi_sta_ids"]) != list(range(1, num_vo + 1)):
                raise ValueError(f"{scenario} {phase['label']}: 기록의 활성 VO {phase['kpi_sta_ids']} ≠ 조성 {comp}")
            end = int(phase["end_us"])
            layout.append((num_vo, num_be, end - start))
            start = end
        if start != episode_us:
            raise ValueError(f"{scenario}: 구간 끝 {start} ≠ 에피소드 {episode_us}")
        return tuple(layout)
    comp = rl.get("composition")
    if comp not in S3_COMPOSITIONS:
        raise ValueError(f"S3 조성이 아닌 기록이다 (composition={comp!r}, kind={rl.get('kind')!r})")
    num_vo, num_be = S3_COMPOSITIONS[comp]
    return ((num_vo, num_be, episode_us),)


def activity_spans(layout) -> dict[int, list[tuple[int, int]] | None]:
    """구간 배치 → non-AP STA마다 활성 구간(None = 늘 활성). 실행이 쓴 `harness.spec.s3_activity_windows` 그대로."""
    from ..harness.spec import s3_activity_windows, s3_phase_plan  # 하네스는 agent를 import한다 — 쓸 때만

    windows = s3_activity_windows(s3_phase_plan(layout))
    return {sid: (list(windows[sid]) if sid in windows else None) for sid in NON_AP_STA_IDS}


def decision_times(episode_us: int, decision_us: int = 500_000, obs_window_us: int = 1_000_000) -> list[int]:
    """관측 시각 T 목록 — 첫 관측 = 관측 창 끝, 그 뒤 결정 간격마다, 마지막 = 에피소드 끝(= 마지막 결정의 s′).

    env(`PedcaEnv(window_us=decision_us, obs_window_us=…)`)의 `reset` 관측과 `step` 관측 시각과 같다. 에피소드 길이가 결정 간격의 배수가
    아니면 거부한다(마지막 창이 잘리는 경우 — 정렬된 실행에서는 생기지 않는다).
    """
    if obs_window_us % decision_us or episode_us % decision_us or episode_us < obs_window_us:
        raise ValueError(f"창 정렬이 맞지 않는다 (에피소드 {episode_us}, 결정 {decision_us}, 관측 창 {obs_window_us})")
    return list(range(obs_window_us, episode_us + 1, decision_us))


def reward_v2_of(window: Mapping) -> float:
    """창 좌표 → 보상 v2(결정 36). `RewardWeightsV2.compute`를 그대로 부른다(같은 산술·같은 NaN 규칙)."""
    return RewardWeightsV2().compute(SimpleNamespace(
        mean_latency_us=window["mean_latency_us"], worst_vo_p95_us=window["worst_vo_p95_us"],
        collision_rate=window["collision_rate"],
    ))


def _prefix(values: Sequence[int]) -> list[int]:
    out = [0]
    for v in values:
        out.append(out[-1] + int(v))
    return out


class SeriesIndex:
    """기록 하나의 색인 — 창 계산을 빠르게(STA별 성공 시각 이분 탐색, 칸 누적합).

    만들 때 기록의 전제를 확인한다: 조각 순서(STA마다 성공 → 폐기 → 미완료), 성공 시각이 처리 순으로 줄지 않음, 큐 투입 시각이 FIFO
    순으로 줄지 않음. 폐기(−2)가 있는 STA는 `has_drops`에 오르고 그 STA의 결정 67 대체·큐 길이는 계산을 거부한다(폐기 시각이 없다).
    """

    def __init__(self, rl: Mapping, *, layout=None) -> None:
        self.rl = rl
        self.episode_us = int(rl["episode_us"])
        self.bin_us = int(rl.get("bin_us", RL_BIN_US))
        if self.episode_us % self.bin_us:
            raise ValueError("에피소드 길이가 칸의 배수가 아니다")
        self.layout = tuple(layout) if layout is not None else record_layout(rl)
        self.spans = activity_spans(self.layout)
        frag = rl["fragments"]
        sta_ids, enqueue, success = frag["sta_id"], frag["enqueue_us"], frag["success_us"]
        if not len(sta_ids) == len(enqueue) == len(success):
            raise ValueError("조각 배열 길이가 다르다")
        self.success_times: dict[int, list[int]] = {}
        self.success_lat: dict[int, list[int]] = {}
        self.success_enqueue: dict[int, list[int]] = {}
        self.queued_enqueue: dict[int, list[int]] = {}
        self.dropped: dict[int, int] = {}
        last_sta = None
        stage: dict[int, int] = {}  # 0 성공, 1 폐기, 2 미완료 — 줄면 순서 위반
        for sid, e, s in zip(sta_ids, enqueue, success):
            if last_sta is not None and sid < last_sta:
                raise ValueError("조각이 STA 순이 아니다")
            last_sta = sid
            kind = 0 if s >= 0 else (1 if s == -2 else 2)
            if s < 0 and s not in (-1, -2):
                raise ValueError(f"알 수 없는 성공 시각 {s}")
            if kind < stage.get(sid, 0):
                raise ValueError(f"STA {sid}: 조각 순서가 성공 → 폐기 → 미완료가 아니다")
            stage[sid] = kind
            if kind == 0:
                if s < e:
                    raise ValueError(f"STA {sid}: 성공 시각 {s} < 큐 투입 {e}")
                self.success_times.setdefault(sid, []).append(s)
                self.success_lat.setdefault(sid, []).append(s - e)
                self.success_enqueue.setdefault(sid, []).append(e)
            elif kind == 1:
                self.dropped[sid] = self.dropped.get(sid, 0) + 1
            else:
                self.queued_enqueue.setdefault(sid, []).append(e)
        for sid, times in self.success_times.items():
            if any(b < a for a, b in zip(times, times[1:])):
                raise ValueError(f"STA {sid}: 성공 시각이 처리 순으로 줄어든다")
        self.fifo: dict[int, list[int]] = {}
        for sid in set(self.success_enqueue) | set(self.queued_enqueue):
            order = self.success_enqueue.get(sid, []) + self.queued_enqueue.get(sid, [])
            if any(b < a for a, b in zip(order, order[1:])):
                raise ValueError(f"STA {sid}: 큐 투입 시각이 FIFO 순으로 줄어든다")
            self.fifo[sid] = order
        self.has_drops = sorted(self.dropped)
        bins = rl["bins"]
        n = self.episode_us // self.bin_us
        self._prefix = {}
        for key in ("channel_transmissions", "channel_collision_events", "ds_cts_received_events", "ds_cts_events",
                    "be_txops_sta", "be_txops_ap"):
            values = bins[key]
            if len(values) != n:
                raise ValueError(f"칸 {key} 길이 {len(values)} ≠ {n}")
            self._prefix[key] = _prefix(values)

    # ------------------------------------------------------------------
    def bin_sum(self, key: str, start_us: int, end_us: int) -> int:
        """칸 계수 `key`의 [start_us, end_us) 합 — 경계는 칸에 맞아야 한다."""
        if start_us % self.bin_us or end_us % self.bin_us or not 0 <= start_us <= end_us <= self.episode_us:
            raise ValueError(f"창 [{start_us}, {end_us})가 칸 경계에 맞지 않는다")
        p = self._prefix[key]
        return p[end_us // self.bin_us] - p[start_us // self.bin_us]

    def active(self, sta_id: int, start_us: int, end_us: int) -> bool:
        """게이트(활동 일정)가 창 [start, end)에 한 틱이라도 걸리는가 — `PedcaEnv._observe`와 같은 규칙(길이 > 0 창)."""
        spans = self.spans[sta_id]
        return spans is None or spans_overlap(spans, start_us, end_us)

    def samples(self, sta_id: int, start_us: int, end_us: int) -> list[int]:
        """그 STA가 창 [start, end)에 성공한 조각의 지연(처리 순)."""
        times = self.success_times.get(sta_id)
        if not times:
            return []
        lo = bisect.bisect_left(times, start_us)
        hi = bisect.bisect_left(times, end_us)
        return self.success_lat[sta_id][lo:hi]

    def queue_at(self, sta_id: int, t_us: int) -> tuple[int, int | None]:
        """시각 t(그 틱 전)에 그 STA AC_VO 큐에 남은 조각 수와 가장 오래된 것의 큐 투입 시각(없으면 None).

        FIFO: 처리 순 k번째(k = t 전에 성공한 수)부터가 남은 것이고 그중 `enqueue < t`인 것만 이미 큐에 있다(`traffic` 투입 = 그 틱).
        폐기가 있는 STA는 폐기 시각이 기록에 없어 거부한다.
        """
        if sta_id in self.dropped:
            raise ValueError(f"STA {sta_id}: 폐기(−2)가 있어 창 끝 큐를 재구성할 수 없다")
        order = self.fifo.get(sta_id, [])
        times = self.success_times.get(sta_id, [])
        k = bisect.bisect_left(times, t_us)
        n_in = bisect.bisect_left(order, t_us)  # FIFO 순 = 큐 투입 순이라 t 전에 들어온 수
        count = max(0, n_in - k)
        return count, (order[k] if count else None)

    # ------------------------------------------------------------------
    def window(self, start_us: int, end_us: int, *, queue_age: bool = True) -> dict:
        """창 [start, end)의 관측 v3 좌표와 진단 (모듈 독스트링의 표). `queue_age` = 결정 67 대체를 켠 env와 같게."""
        if not 0 <= start_us < end_us <= self.episode_us:
            raise ValueError(f"창 [{start_us}, {end_us}) 범위 오류")
        all_lat: list[int] = []
        per_sta: dict[int, list[int]] = {}
        for sid in VO_STA_IDS:  # env는 sim.stations 순(AP 0, 1, 2, …) — AP·BE STA에는 VO 성공이 없다(기록 범위)
            lat = self.samples(sid, start_us, end_us)
            if lat:
                per_sta[sid] = lat
                all_lat.extend(lat)
        population = [sid for sid in VO_STA_IDS if self.active(sid, start_us, end_us)]
        queued = {}
        ages = None
        if queue_age:
            ages = {}
        for sid in population:
            if queue_age or sid not in self.dropped:
                count, oldest = self.queue_at(sid, end_us)
                queued[sid] = count
                if ages is not None:
                    ages[sid] = None if oldest is None else end_us - oldest
        worst = worst_vo_p95_window(population, per_sta, queued, ages)
        tx = self.bin_sum("channel_transmissions", start_us, end_us)
        col = self.bin_sum("channel_collision_events", start_us, end_us)
        active_ids = [sid for sid in NON_AP_STA_IDS if self.active(sid, start_us, end_us)]
        active_be = [sid for sid in BE_STA_IDS if sid in active_ids]
        be_rts = self.bin_sum("be_txops_sta", max(0, start_us - B_LOOKBACK_BINS * self.bin_us), end_us)
        return {
            "start_us": start_us,
            "end_us": end_us,
            "mean_latency_us": (sum(all_lat) / len(all_lat)) if all_lat else float("nan"),
            "vo_success": len(all_lat),
            "collision_rate": (col / tx) if tx else 0.0,
            "num_active_sta": len(active_ids),
            "num_active_pedca": sum(1 for sid in active_ids if sid in VO_STA_IDS),
            "ds_cts_received_events": self.bin_sum("ds_cts_received_events", start_us, end_us),
            "ds_cts_events": self.bin_sum("ds_cts_events", start_us, end_us),
            "num_active_be_sta": len(active_be),
            "be_txops_sta_lookback": be_rts,
            # b(결정 77)의 확정 가능한 한계 — 모듈 독스트링. 값은 만들지 않는다.
            "b_lower": 1 if active_be and be_rts == 0 else 0,
            "b_upper": 1 if active_be else 0,
            **worst,
        }

    def windows(
        self, decision_us: int = 500_000, obs_window_us: int = 1_000_000, *, queue_age: bool = True
    ) -> list[dict]:
        """관측 시각마다(`decision_times`)의 창 [T − 관측 창, T)."""
        return [self.window(t - obs_window_us, t, queue_age=queue_age)
                for t in decision_times(self.episode_us, decision_us, obs_window_us)]


def iter_records(paths: Iterable[str | Path]) -> Iterable[tuple[Path, dict]]:
    """경로들 → (경로, 기록) — 큰 파일을 하나씩 읽는다."""
    for path in paths:
        yield Path(path), load_rl_series(path)


def finite(values: Iterable[float]) -> list[float]:
    """유한한 값만 (상수 도출에서 NaN을 따로 세려고)."""
    return [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v)]


def quartiles(values: Sequence[float]) -> tuple[float, float, float]:
    """사분위 (25·50·75 %) — `metrics.percentile`(선형 보간, 하네스·env와 같은 함수)."""
    return tuple(percentile(list(values), q) for q in (25.0, 50.0, 75.0))


# ======================================================================
# 오프라인 전이 (결정 43 ①② — RL 재학습 작업 묶음 2 D, DESIGN-agent-policy §7.14 D)
# ======================================================================
#: 오프라인 전이에서 정확히 재구성되는 보상 — 보상 v2(결정 36)뿐이다. 보상 v3의 b(결정 77)는 기록에 BE 성공이 없어 만들 수 없다.
OFFLINE_REWARDS: tuple[str, ...] = ("v2",)


def record_schedule(task: Mapping, rl: Mapping) -> list[tuple[int, str]]:
    """원천 작업(계획의 task)과 기록 → 메뉴 항목 적용 일정 `[(적용 시각 us, 메뉴 표기)]`.

    - 정적(선별 형식): 첫 결정에 항목 하나. 첫 결정 = 그 실행의 결정 간격 = gcd(1 s, 에피소드, warm-up)(`cwds_screen.build_scenario`·
      `burst_spread_inputs.make_scenario`와 같은 식) — 18 s·1 s면 1 s.
    - 전환(`s3_menu_v2`): 고정 항목(`fixed`·`P1star`)은 첫 결정에 `schedule[0]` 하나, 구간 오라클 `P2`는 첫 결정과 두 구간 시작에 셋
      (`s3_menu_v2.applications`와 같은 규칙). P0·AGILE은 메뉴 행동이 아니라 거부한다.
    """
    episode_us = int(rl["episode_us"])
    if task["kind"] == "static":
        window = math.gcd(1_000_000, episode_us, int(rl["warmup_us"]))
        return [(window, task["item"])]
    if task["kind"] != "transition":
        raise ValueError(f"알 수 없는 작업 종류 {task['kind']!r}")
    policy = task["policy"]
    schedule = list(rl["schedule"] or [])
    window = int(task["window_us"])
    if policy in ("fixed", "P1star"):
        return [(window, schedule[0])]
    if policy == "P2":
        phase = episode_us // 3
        return [(window, schedule[0]), (phase, schedule[1]), (2 * phase, schedule[2])]
    raise ValueError(f"정책 {policy!r}의 행동은 메뉴 항목이 아니다 (P0·AGILE) — 오프라인 전이에 쓰지 않는다")


def label_at(schedule: Sequence[tuple[int, str]], t_us: int) -> str:
    """시각 t에 걸려 있는(= [t, t + 결정 간격)에 쓰이는) 항목 — 적용 시각 ≤ t인 마지막 것."""
    current = None
    for at, label in sorted(schedule):
        if at <= t_us:
            current = label
    if current is None:
        raise ValueError(f"시각 {t_us} us에는 아직 메뉴 항목이 적용되지 않았다 (첫 적용 {min(schedule)[0]} us)")
    return current


def window_features(window: Mapping):
    """창 좌표 → 특징 v3 (`menu_rl.ObsFeaturesV3`, DS-CTS 수신 이벤트는 기록의 시작 시각 귀속 — 결정 64 ③)."""
    from .menu_rl import ObsFeaturesV3

    return ObsFeaturesV3(float(window["mean_latency_us"]), float(window["worst_vo_p95_us"]), float(window["collision_rate"]),
                         float(window["num_active_sta"]), float(window["num_active_pedca"]),
                         float(window["ds_cts_received_events"]))


def offline_transitions(
    index: SeriesIndex,
    schedule: Sequence[tuple[int, str]],
    menu,
    *,
    decision_us: int = 500_000,
    obs_window_us: int = 1_000_000,
    reward: str = "v2",
) -> list[dict]:
    """기록 **하나** 안의 연속한 결정 시각 쌍만으로 만든 실제 전이(검토 항목 3 — 실행끼리 잇지 않는다).

    결정 시각 T(첫 = 관측 창 끝, 그 뒤 결정 간격마다, 마지막 결정 = 에피소드 끝 − 결정 간격): s = 창 [T − 관측 창, T), a = T에 걸린 항목
    (`label_at` — 정적·고정은 상수, P2는 구간 경계에서 바뀐다), s′ = 창 [T + 결정 간격 − 관측 창, T + 결정 간격), r = s′ 창의 보상(env와 같다 —
    보상 창 = 다음 관측 창). 기록은 결정 간격 1 s로 돌았지만 같은 항목의 재적용은 비트 동일한 no-op이고 `run_until`은 어디서 끊어도 같은
    실행이라(§7.13), 500 ms마다 같은 항목을 고르는 env의 궤적과 같다.

    `reward`는 "v2"만 받는다 — 보상 v3의 b는 재구성할 수 없다(모듈 독스트링). 각 전이에 s′ 창의 b 확정 한계(`b_lower`·`b_upper`)를 싣는다.
    반환: `{"t_us", "features", "action", "label", "reward", "next_features", "b_lower", "b_upper"}` 목록(시각 순).
    """
    if reward not in OFFLINE_REWARDS:
        raise ValueError(
            f"오프라인 보상 {reward!r}는 재구성할 수 없다 — 보상 v3의 b(결정 77)는 rl_series에 BE 성공이 없어 만들 수 없다"
            "(BE TXOP 시도만 있다). 정확한 것은 보상 v2뿐이다 — 결정 대기(DESIGN-agent-policy §7.14 D)"
        )
    times = decision_times(index.episode_us, decision_us, obs_window_us)
    windows = {t: index.window(t - obs_window_us, t, queue_age=True) for t in times}
    out = []
    for t, t2 in zip(times, times[1:]):
        label = label_at(schedule, t)
        nxt = windows[t2]
        out.append(dict(
            t_us=t, features=window_features(windows[t]), action=list(menu.labels).index(label), label=label,
            reward=reward_v2_of(nxt), next_features=window_features(nxt),
            b_lower=nxt["b_lower"], b_upper=nxt["b_upper"],
        ))
    return out
