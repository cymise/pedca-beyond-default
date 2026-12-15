"""결정 59 — 메뉴 v2 비교쌍의 16000 B 묶음 완료 지연(기존 기록에서 계산, 새 시뮬레이션 없음).

무엇을 하나
-----------
CWds 선별(`cwds_screen.py`, seed 1–3)과 후속(`cwds_followup.py`, seed 4–8)의 완료 기록과 RL 부가 파일
(`rl_series/<task>.json.gz`의 VO 조각 성공 시각)만 읽어, 결정 59가 미리 정한 16000 B 비교쌍의 **묶음 완료 지연**을 계산한다.

- **묶음 완료 지연** = 묶음(16000 B 한 번의 발생 = 11조각)의 발생 시각(epoch)부터 11조각이 모두 성공할 때까지.
- **모집단**(결정 32 보고 §5와 같은 정의): epoch ≥ 워밍업 끝, 11조각을 모두 투입했고, 11조각이 모두 성공한 묶음.
  이 모집단을 **발생 시각 코호트**(epoch cohort — 묶음을 발생 시각으로 측정 구간에 넣는다)라 부른다. S3 구간 KPI의
  **성공 시각 창**(조각을 성공 시각으로 결정 창·구간에 넣는다, 결정 32 §1)과 다른 것이다. 분위수는 **성공 조건부**다 —
  종료 때 아직 성공하지 않은 조각이 있는 묶음(투입은 끝났으나 종료 미완료)과 일부 조각이 아직 투입되지 않은 묶음(부분 투입)은
  분위수에 넣지 않고, 기록마다 p95 옆에 개수·조각 수·종료 미완료의 최대 경과 시간을 따로 싣는다.
- **통계** = 최악 VO STA p95: STA별 선형 보간 p95(`pedca_sim.metrics.percentile`) 중 최댓값
  (`pedca_sim.harness.kpi.worst_sta_percentile`) — 선별 주 지표(조각 p95)와 같은 분위수 함수.
- **통계 단위는 seed**다: seed(기록) 하나가 최악 STA p95 값 하나를 내고, CI95는 그 seed 값들(짝 차이)로만 계산한다. 묶음·조각·
  창을 독립 표본으로 CI에 넣지 않는다.
- 정의는 **측정 모듈 코드를 import해서** 쓴다 — `s3_spread_measure._group_diagnostics`(결정 32 §5의 계산 본체)를 그대로 부르고,
  이 모듈은 그 함수가 받는 모양(STA별 입력 레코드, STA별 FIFO 성공 목록, 부분 투입 목록)만 만든다.
- **묶음 소속**은 측정 때 `cwds_screen.measure`가 부른 것과 같은 호출
  `burst_spread_inputs.input_records(seed, num_vo, arrival, episode_us=…, warmup_us=0)`로 다시 만든다.

비교쌍 — 결정 59가 미리 정한 것만(다른 쌍을 더하거나 고르지 않는다)
-----------------------------------------------------------------
- C1 M1 `a2_cw7-7_ds2_p1_q2` − M4 `a2_cw7-7_ds0_p1_q2`, 16000 B VO12·BE12 펼쳐 넣기
- C2 M1 − M4, 16000 B VO12·BE0 펼쳐 넣기
- C3 M2 `a2_cw3-7_ds2_p4_q1` − M6 `a2_cw3-7_ds0_p4_q1`, 16000 B VO4·BE12 펼쳐 넣기
- C4 M2 − M8 `a2_cw7-7_ds0_p4_q1`, 16000 B VO12·BE12 한꺼번에
  (= `cwds_followup.PAIRS` 중 16000 B 넷. C5는 160 B라 묶음이 없어 해당 없음 — 결정 59.)
- 결정 47 맞바꿈(분류 없음, 크기 보고): VO12·BE12 펼쳐 넣기의 QSRC 3 `a2_cw7-7_ds0_p1_q3` − M4, M1 − QSRC 3
  (방향은 `cwds_followup.TRADEOFF["pairs"]`와 같다 — 결정 47 행의 "M1 − QSRC 3" 표기).

seed 묶음마다(선택 seed 1–3 = 선별 기록, 독립 seed 4–8 = 후속 기록) 같은 seed 짝 차이(항목 − 기준)·CI95
(`cwds_followup.paired` — seed 3개는 `cwds_screen.paired_ci` 그대로 t df 2, 5개는 t df 4)·이득 %·seed별 값과 결정 51의 이름표
(`cwds_followup.classify` — 재현 / 방향만 / 불확정 / 반대)를 싣는다. **방향 기준**은 결정 59가 결과 전에 고정한 대로
**조각 p95의 선택 단계 방향**(선별 기록 seed 1–3, 항목 − 기준 평균의 부호)이다. 같은 쌍·같은 seed 묶음의 조각 p95 Δ와 그 이름표를
옆에 둔다.

**결정 62 판정**(결과 전 고정): 비교쌍(C1–C4)마다 **독립 seed 4–8**의 묶음 완료 이름표가 '재현'일 때만 "묶음 완료도 줄었다",
방향만·불확정·반대는 "묶음 완료 개선이 확인되지 않음"(`judge`). 선택 seed 1–3의 이름표는 표에 싣지만 판정에 쓰지 않는다.
요약에는 쌍마다 `judgments`(summary.json)·독립 seed 행의 `decision62_judgment`(summary.json 행·items.csv)·"결정 62 판정" 표
(summary.md)로 싣고, audit가 자기가 다시 붙인 이름표에서 따로 판정해 맞댄다.

기록마다 하는 자기 점검(하나라도 어긋나면 그 기록 이름과 함께 멈춘다 — 조용히 넘기지 않는다)
---------------------------------------------------------------------------------------------
1. 작업·RL 부가 파일의 식별(task_id·task_key·조건·항목·seed·시간 축)과 RL 파일 SHA가 완료 기록과 같다.
2. 다시 만든 입력의 다이제스트가 기록의 `input_sha256`·`epoch_payload_sha256`과 같다(측정 때와 같은 입력).
3. RL 조각 배열과 입력의 정렬: STA 집합이 같고, STA마다 조각 수가 정확히 같고, (성공 → 미완료 −1) 순서의 투입 시각이 입력의 FIFO
   순서와 하나하나 같고, 폐기(−2)가 없고, 성공 시각이 투입 ≤ 성공 ≤ 에피소드 끝이며 FIFO 순서로 줄지 않는다.
4. 같은 성공 목록을 측정 때의 경로(`burst_spread_measure.reconstruct`, 실험 E·F 코호트)에 넣어 다시 계산한 조각 최악 STA p95가
   기록의 주 지표와 **정확히** 같다.
5. 측정 모듈 정의(`_group_diagnostics`)의 묶음 완료 p95(최악·STA별)와 완료·종료 미완료 수가 E·F 경로가 기록에 남긴 값
   (`measurement`, `secondary.group_completion_p95_us`)과 **정확히** 같다 — 두 정의가 이 기록에서 같음을 기록마다 보인다.

출력과 감사
-----------
`summarize`(CPython 전용) → `--summary-dir`에 `summary.json`(정본)·`items.csv`·`summary.md`(한국어)를 한 벌로 쓴다(내용을 다
만든 뒤 CSV·MD를 쓰고, 두 파일의 SHA를 실은 JSON을 마지막에 쓴다 — JSON이 한 벌의 확정 표시).
`audit`(CPython 전용) → 시뮬레이터·이 모듈의 계산 코드·측정 모듈 코드를 쓰지 않고 계획·완료 기록·RL 부가 파일에서 다시 계산한다.
묶음 소속은 RL 배열의 11조각 블록 구조(펼쳐 넣기 909 µs 간격, 한꺼번에 같은 시각)에서 따로 세우고, 그 레코드의 다이제스트가
기록의 `input_sha256`과 같은지 본다. 결과는 `audit.json`(0 = PASS, 1 = FAIL).

명령은 experiments/README.md "묶음 완료 지연 (결정 59)". 이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`cwds_followup`
(둘 다 표준 라이브러리만)만 import한다. 시뮬레이터·측정 모듈은 `summarize` 안에서만 부른다.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_followup as cf  # noqa: E402  (후속 러너 — 정의·통계 함수 재사용, 파일은 바꾸지 않는다)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 기록 읽기·정규 JSON, 파일은 바꾸지 않는다)

FORMAT = 1
EXPERIMENT = "group_completion"
DECISION = "59"
#: 맥락·판정: 32(§5 정의) · 47(맞바꿈 표) · 49(독립 seed) · 51(이름표 넷) · 62(판정 규칙).
CONTEXT_DECISIONS = ["32", "47", "49", "51", "62"]
#: 결정 62(결과 전 고정): 비교쌍(C1–C4)마다 **독립 seed 4–8**의 묶음 완료 이름표가 '재현'일 때만 앞의 문구,
#: 방향만·불확정·반대는 뒤의 문구. 선택 seed 1–3의 이름표는 표에 싣지만 판정에 쓰지 않는다.
JUDGMENT_DECISION = "62"
JUDGMENT_SEED_SET = "independent"
JUDGMENT_REDUCED = "묶음 완료도 줄었다"
JUDGMENT_NOT_CONFIRMED = "묶음 완료 개선이 확인되지 않음"
JUDGMENTS = (JUDGMENT_REDUCED, JUDGMENT_NOT_CONFIRMED)
#: 선택 seed 1–3(선별 기록)·독립 seed 4–8(후속 기록). 순서가 곧 표의 순서다.
SEED_SETS = {"selection": list(cs.SEEDS), "independent": list(cf.SEEDS_C)}
SEED_SET_ORDER = ("selection", "independent")
SEED_SET_NAMES = {"selection": "선택 seed 1–3(선별)", "independent": "독립 seed 4–8(후속)"}
def pair_sets(menu: str = "v2") -> tuple:
    """후속 러너 메뉴 판(`cwds_followup.plan_menu`)의 (비교쌍, 맞바꿈 조건, 맞바꿈 항목, 맞바꿈 쌍). 결정 59: 결정 49 사전 등록 쌍 중
    16000 B만(160 B는 묶음이 없다), 결정 47 맞바꿈 표 중 QSRC 3이 들어간 쌍. 메뉴 v3(결정 135 ①)은 C1·C2(16000 B)와 같은 QSRC 3 쌍."""
    spec = cf.menu_specs(menu)
    pairs = tuple(dict(p) for p in spec["pairs"] if p["condition"].startswith("16000B-"))
    trade = spec["tradeoff"]
    return pairs, trade["condition"], list(trade["items"]), [list(p) for p in trade["pairs"] if cs.QSRC3 in p]


#: 결정 59의 비교쌍 = 결정 49 사전 등록 쌍 중 16000 B(C1–C4). 160 B(C5)는 묶음이 없다. 아래 넷은 메뉴 v2(13 µs) 판 — 계산 함수는
#: 후속 계획의 메뉴 판으로 `pair_sets`를 다시 부른다.
#: 결정 47 맞바꿈 표 중 QSRC 3이 들어간 쌍(방향은 후속 러너와 같게). M1 − M4는 C1로 이미 분류된다.
PAIRS, TRADEOFF_CONDITION, TRADEOFF_ITEMS, TRADEOFF_PAIRS = pair_sets("v2")
LABELS = cf.CLASSES
SUMMARY_JSON, ITEMS_CSV, SUMMARY_MD, AUDIT_JSON = "summary.json", "items.csv", "summary.md", "audit.json"
#: 이 모듈이 import해서 쓰는 측정 부품(출처 SHA를 요약에 싣는다).
MEASURE_SOURCES = ("experiments/s3_spread_measure.py", "experiments/burst_spread_inputs.py",
                 "experiments/burst_spread_measure.py")


def required_items(menu: str = "v2") -> list[tuple[str, str]]:
    """읽어야 하는 (조건, 항목) — 계산 순서 그대로, 겹치면 한 번만."""
    PAIRS, TRADEOFF_CONDITION, TRADEOFF_ITEMS, _ = pair_sets(menu)  # noqa: N806
    out = []
    for p in PAIRS:
        for item in (p["item"], p["reference"]):
            if (p["condition"], item) not in out:
                out.append((p["condition"], item))
    for item in TRADEOFF_ITEMS:
        if (TRADEOFF_CONDITION, item) not in out:
            out.append((TRADEOFF_CONDITION, item))
    return out


def design(menu: str = "v2") -> dict:
    """요약에 싣는 정의(결정 59, 결과 전 고정). audit가 이 값과 맞댄다. 메뉴 v2 판은 결정 135 전과 같은 값, 메뉴 v3 판은 `menu`가 더해진다."""
    PAIRS, TRADEOFF_CONDITION, TRADEOFF_ITEMS, TRADEOFF_PAIRS = pair_sets(menu)  # noqa: N806
    return dict(
        decision=DECISION, context_decisions=list(CONTEXT_DECISIONS), **({} if menu == "v2" else dict(menu=menu)),
        pairs=[dict(p) for p in PAIRS], tradeoff=dict(condition=TRADEOFF_CONDITION, items=list(TRADEOFF_ITEMS),
                                                      pairs=[list(p) for p in TRADEOFF_PAIRS]),
        seed_sets={k: list(v) for k, v in SEED_SETS.items()},
        group_completion=("success time of the last of the 11 fragments - group epoch (us); population = groups "
                          "with epoch >= warmup_us, all 11 fragments enqueued and all 11 succeeded (decision 32 "
                          "report section 5; experiments.s3_spread_measure._group_diagnostics, imported)"),
        population_name=("epoch cohort: groups placed in the measurement window by their epoch (static screen); "
                         "distinct from the S3 success-time windows (fragments placed by success time)"),
        conditional=("success-conditional quantile: unfinished groups (all 11 enqueued, not all succeeded at the "
                     "episode end) and partially enqueued groups are excluded and reported separately per record "
                     "(counts, fragments, max elapsed time of unfinished groups)"),
        statistical_unit=("seed: one worst-STA p95 per seed (record); CI95 over seed values (paired differences) "
                          "only - groups, fragments and windows are never treated as independent samples"),
        statistic=("worst VO STA p95: per-STA linear-interpolation p95 (pedca_sim.metrics.percentile), max over "
                   "the active VO STAs (pedca_sim.harness.kpi.worst_sta_percentile) - same percentile as the "
                   "screen primary"),
        membership=("experiments.burst_spread_inputs.input_records(seed, num_vo, arrival, episode_us, warmup_us=0) "
                    "- the call cwds_screen.measure made; its digest must equal the record input_sha256"),
        alignment=("rl_series fragments vs input records per STA: same STA set, exact count, enqueue times equal "
                   "in FIFO order (successes then -1 still queued), no -2 drops, enqueue <= success <= episode_us, "
                   "success times non-decreasing"),
        self_checks=("fragment worst-STA p95 recomputed through burst_spread_measure.reconstruct equals the record "
                     "primary exactly; _group_diagnostics worst/per-STA group p95 and completed/unfinished counts "
                     "equal the record measurement (E/F reconstruct) exactly"),
        direction_reference=("sign of the seed 1-3 mean paired fragment p95 difference (item - reference) from the "
                             "screen records (decision 59, fixed before results)"),
        labels=list(LABELS), label_rule="cwds_followup.classify (decisions 49, 51)",
        judgment=dict(
            decision=JUDGMENT_DECISION, seed_set=JUDGMENT_SEED_SET, outcomes=list(JUDGMENTS),
            rule=("per pre-registered pair (C1-C4): outcome 1 only when the group-completion label on the "
                  "independent seeds 4-8 is the first label (same direction as the fragment p95 selection-stage "
                  "direction and CI95 excluding 0); the other three labels -> outcome 2; the seeds 1-3 labels "
                  "are reported but not used (decision 62, fixed before results)")),
        delta=("paired same-seed difference item - reference (us); CI95 Student t df 2 for seeds 1-3 "
               "(cwds_screen.paired_ci) and df 4 for seeds 4-8 (cwds_followup.T95_DF4)"),
        t95={"3": cs.T95_DF2, "5": cf.T95_DF4},
        gain_pct="(reference_mean - item_mean) / reference_mean * 100 (positive = item lower)",
        tradeoff_note="decision 47 table: descriptive, no decision 51 label",
    )


# ======================================================================
# 기록 읽기 — 경로는 CLI 인자, 읽기만
# ======================================================================
class RecordSource:
    """선별(선택 seed) 또는 후속(독립 seed) 계획·결과 폴더. 기록은 (조건, 항목, seed)로 찾는다."""

    def __init__(self, seed_set, plan_path, output) -> None:
        if seed_set == "selection":
            self.plan = cs.load_plan(plan_path)
            self._index = {(t["condition"], t["item"], t["seed"]): t for t in self.plan["tasks"]
                           if t["kind"] == "production"}
        elif seed_set == "independent":
            self.plan = cf.load_plan(plan_path)
            self._index = {(t["condition"], t["item"], t["seed"]): t for t in self.plan["tasks"]
                           if t["kind"] == "production" and t["group"] == "indep"}
        else:
            raise ValueError(f"알 수 없는 seed 묶음 {seed_set!r}")
        self.seed_set = seed_set
        self.plan_sha = cs.plan_sha(self.plan)
        self.output = Path(output)

    def load(self, condition, item, seed) -> tuple[dict, dict, dict]:
        """(작업, 완료 기록, RL 부가 내용). 기록은 `cwds_screen.load_records`로 검증하고 RL 파일 SHA를 맞댄다."""
        task = self._index.get((condition, item, seed))
        if task is None:
            raise ValueError(f"{self.seed_set}: 계획에 기록이 없다 {condition} {item} seed {seed}")
        record = cs.load_records(self.plan, self.output, [task["task_id"]])[task["task_id"]]
        if not cs._rl_ok(self.output, record):
            raise ValueError(f"{self.seed_set} {task['task_id']}: RL 부가 파일 누락 또는 SHA 불일치")
        rl = cs.read_gzip_json(self.output / record["rl_series"]["path"])
        return task, record, rl


# ======================================================================
# 묶음 소속·FIFO 정렬 — 측정 모듈 `_group_diagnostics`가 받는 모양으로
# ======================================================================
def static_inputs(task) -> list[dict]:
    """16000 B 정적 작업의 정본 VO 입력 — `cwds_screen.measure`의 호출 그대로(STA → 묶음 → 조각 순, 워밍업 포함)."""
    from experiments.burst_spread_inputs import input_records

    if task["size"] != 16000:
        raise ValueError(f"{task.get('task_id')}: 16000 B 작업이 아니다")
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    return list(input_records(task["seed"], num_vo, task["arrival"], episode_us=task["episode_us"], warmup_us=0))


def split_fragments(fragments) -> dict:
    """RL 조각 배열 → STA별 {"success": [(투입, 성공)], "queued": [투입]}. FIFO 모양이 아니면 ValueError.

    RL 부가 파일은 STA 오름차순 블록마다 성공(성공 시각) → 폐기(−2) → 미완료(−1) 순으로 쓴다(`cwds_screen._vo_fragments`)."""
    try:
        sta_ids, enqueue, success = fragments["sta_id"], fragments["enqueue_us"], fragments["success_us"]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"RL 조각 배열 모양 오류: {exc!r}") from exc
    if not len(sta_ids) == len(enqueue) == len(success):
        raise ValueError(f"RL 조각 배열 길이 불일치 {len(sta_ids)}/{len(enqueue)}/{len(success)}")
    out, order = {}, []
    for sid, e, s in zip(sta_ids, enqueue, success):
        if any(type(v) is not int for v in (sid, e, s)):
            raise ValueError(f"RL 조각 배열에 정수가 아닌 값: STA {sid!r} 투입 {e!r} 성공 {s!r}")
        if sid not in out:
            if order and sid < order[-1]:
                raise ValueError(f"RL 조각 배열의 STA 블록이 오름차순이 아니다: {order[-1]} 뒤 {sid}")
            out[sid] = dict(success=[], queued=[])
            order.append(sid)
        elif sid != order[-1]:
            raise ValueError(f"RL 조각 배열의 STA {sid} 블록이 이어져 있지 않다")
        if s == -2:
            raise ValueError(f"STA {sid}: 폐기(−2) 조각 — FIFO 복원 불가")
        if s == -1:
            out[sid]["queued"].append(e)
        elif s >= 0:
            if out[sid]["queued"]:
                raise ValueError(f"STA {sid}: 미완료(−1) 뒤에 성공 — FIFO 순서가 아니다")
            out[sid]["success"].append((e, s))
        else:
            raise ValueError(f"STA {sid}: 알 수 없는 성공 시각 표지 {s}")
    return out


def align(records, fragments, episode_us) -> tuple[dict, dict]:
    """입력 레코드와 RL 조각 배열을 STA별로 맞댄다. 반환 (by_sta, successes) — `_group_diagnostics`의 앞 두 인자.

    맞지 않으면 무엇이 어디서 어긋났는지 적은 ValueError(조용히 고치지 않는다)."""
    by_sta = {}
    for row in records:
        by_sta.setdefault(row["sta_id"], []).append(row)
    split = split_fragments(fragments)
    if set(split) != set(by_sta):
        raise ValueError(f"STA 집합 불일치: 입력 {sorted(by_sta)} 대 RL {sorted(split)}")
    successes = {}
    for sid, rows in by_sta.items():
        done, queued = split[sid]["success"], split[sid]["queued"]
        if len(done) + len(queued) != len(rows):
            raise ValueError(f"STA {sid}: 조각 수 불일치 — 입력 {len(rows)} 대 RL {len(done) + len(queued)}"
                             f"(성공 {len(done)} + 미완료 {len(queued)})")
        observed = [e for e, _ in done] + queued
        for index, (row, e) in enumerate(zip(rows, observed)):
            if row["enqueue_us"] != e:
                raise ValueError(f"STA {sid}: FIFO {index}번째 조각의 투입 시각 불일치 — 입력 {row['enqueue_us']} "
                                 f"(묶음 {row['group_id']} 조각 {row['fragment_id']}) 대 RL {e}")
        last, out = -1, []
        for index, ((e, t), row) in enumerate(zip(done, rows)):
            if not e <= t <= episode_us:
                raise ValueError(f"STA {sid}: {index}번째 성공 시각 {t}가 [투입 {e}, 끝 {episode_us}] 밖")
            if t < last:
                raise ValueError(f"STA {sid}: {index}번째 성공 시각 {t}가 앞 성공 {last}보다 이르다 — FIFO 아님")
            last = t
            out.append(dict(enqueue_us=e, size_bytes=row["size_bytes"], success_us=t))
        successes[sid] = out
    return by_sta, successes


def partial_groups_of(records, fragments_per_group=11) -> list[dict]:
    """11조각 중 일부만 투입된 묶음(전체 실행 범위 — 측정 모듈 `_input_data`의 `partial_groups`와 같은 모양)."""
    groups = {}
    for row in records:
        key = (row["sta_id"], row["group_id"])
        if key not in groups:
            groups[key] = dict(sta_id=row["sta_id"], group_id=row["group_id"], epoch_us=row["epoch_us"],
                               enqueued_fragments=0)
        groups[key]["enqueued_fragments"] += 1
    return [dict(g, unenqueued_fragments=fragments_per_group - g["enqueued_fragments"])
            for g in groups.values() if g["enqueued_fragments"] < fragments_per_group]


def measure_group_completion(records, fragments, episode_us, warmup_us) -> tuple[dict, dict, dict]:
    """정렬 → 부분 투입 → 측정 모듈 `_group_diagnostics`(결정 32 §5 정의, import). 반환 (by_sta, successes, 진단)."""
    from experiments.burst_spread_inputs import FRAGMENT_BYTES
    from experiments.s3_spread_measure import _group_diagnostics

    by_sta, successes = align(records, fragments, episode_us)
    partial = partial_groups_of(records, len(FRAGMENT_BYTES))
    return by_sta, successes, _group_diagnostics(by_sta, successes, partial, warmup_us)


def _unfinished_max_age(by_sta, successes, warmup_us, episode_us, fragments_per_group=11):
    """종료 미완료 묶음(모집단 조건 중 '모두 성공'만 빠진 것)의 최대 경과 시간 = 끝 − epoch(µs). 없으면 None."""
    ages = []
    for sid, rows in by_sta.items():
        groups = {}
        for index, row in enumerate(rows):
            if row["epoch_us"] >= warmup_us:
                groups.setdefault(row["group_id"], []).append((index, row["epoch_us"]))
        for members in groups.values():
            if len(members) == fragments_per_group and members[-1][0] >= len(successes[sid]):
                ages.append(episode_us - members[-1][1])
    return max(ages) if ages else None


# ======================================================================
# 기록 하나
# ======================================================================
def analyze_record(seed_set, task, record, rl) -> dict:
    """완료 기록 하나의 묶음 완료 지연과 자기 점검 1–5(모듈 독스트링). 어긋나면 기록 이름과 함께 ValueError."""
    from experiments.burst_spread_measure import digest, reconstruct

    tid = task["task_id"]
    result = record["result"]
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    episode_us, warmup_us = task["episode_us"], task["warmup_us"]
    # 1. 식별
    want = dict(task_id=tid, task_key=task["task_key"], condition=task["condition"], item=task["item"],
                seed=task["seed"], size=16000, composition=task["composition"], arrival=task["arrival"],
                episode_us=episode_us, warmup_us=warmup_us, num_active_pedca=num_vo)
    got = {k: rl.get(k) for k in want}
    if got != want:
        raise ValueError(f"{seed_set} {tid}: RL 부가 파일 식별이 작업과 다르다 {got} 대 {want}")
    if result.get("task") != task or result["primary"].get("metric") != "worst_sta_fragment_p95_us":
        raise ValueError(f"{seed_set} {tid}: 결과의 작업 또는 주 지표 종류가 16000 B E·F 정의가 아니다")
    # 2. 입력
    records = static_inputs(task)
    if digest(records) != result.get("input_sha256"):
        raise ValueError(f"{seed_set} {tid}: 다시 만든 입력의 SHA가 기록의 input_sha256과 다르다 — 묶음 소속을 믿을 수 없다")
    epoch_payload = [{k: r[k] for k in ("sta_id", "group_id", "fragment_id", "size_bytes", "epoch_us")}
                     for r in records]
    if digest(epoch_payload) != result.get("epoch_payload_sha256"):
        raise ValueError(f"{seed_set} {tid}: 다시 만든 입력의 epoch SHA가 기록과 다르다")
    # 3. 정렬 + 측정 모듈 정의
    try:
        # `get` — 배열이 없어도 KeyError가 아니라 기록 이름이 붙은 ValueError로 멈춘다(split_fragments가 모양 오류로 바꾼다).
        by_sta, successes, diag = measure_group_completion(records, rl.get("fragments"), episode_us, warmup_us)
    except ValueError as exc:
        raise ValueError(f"{seed_set} {tid}: RL 조각 배열과 입력이 맞지 않는다 — {exc}") from exc
    worst = diag["worst_sta_group_completion_p95_us"]
    per_sta = diag["group_completion_p95_by_sta_us"]
    if not isinstance(worst, float) or not math.isfinite(worst) or worst <= 0:
        empty = [sid for sid, v in per_sta.items() if not math.isfinite(v)]
        raise ValueError(f"{seed_set} {tid}: 완료 묶음이 없는 STA {empty} — 최악 STA p95를 정의할 수 없다")
    # 4. 조각 p95 — 측정 때 경로 그대로
    measured = reconstruct(records, successes, episode_us, warmup_us)
    if measured["worst_sta_fragment_p95_us"] != result["primary"]["value_us"]:
        raise ValueError(f"{seed_set} {tid}: 다시 계산한 조각 p95 {measured['worst_sta_fragment_p95_us']} ≠ 기록 주 지표 "
                         f"{result['primary']['value_us']}")
    # 5. 측정 모듈 정의 = 기록의 E·F 묶음 완료
    m = result.get("measurement") or {}
    ef_keys = ("worst_sta_fragment_p95_us", "worst_sta_group_completion_p95_us", "fragment_p95_by_sta_us",
               "group_completion_p95_by_sta_us", "completed_fragments", "unfinished_fragments", "completed_groups",
               "unfinished_groups")
    if any(measured[k] != m.get(k) for k in ef_keys) or \
            result["secondary"].get("group_completion_p95_us") != m.get("worst_sta_group_completion_p95_us"):
        raise ValueError(f"{seed_set} {tid}: 다시 계산한 E·F 측정이 기록의 measurement와 다르다")
    measure_per_sta = {str(sid): v for sid, v in per_sta.items()}
    if (worst != m["worst_sta_group_completion_p95_us"] or measure_per_sta != m["group_completion_p95_by_sta_us"]
            or diag["completed_groups"] != m["completed_groups"] or diag["unfinished_groups"] != m["unfinished_groups"]
            or diag["unfinished_fragments"] != m["unfinished_fragments"]
            or diag["cohort_full_groups"] != len(measured["groups"])):
        raise ValueError(f"{seed_set} {tid}: 측정 모듈 정의(_group_diagnostics)와 기록의 E·F 묶음 완료가 다르다")
    worst_sta = next(sid for sid, v in per_sta.items() if v == worst)  # 동률이면 STA 순서상 먼저(worst_sta_percentile 규칙)
    return dict(
        seed_set=seed_set, condition=task["condition"], item=task["item"], seed=task["seed"], task_id=tid,
        result_sha=record["result_sha"], rl_sha256=record["rl_series"]["sha256"],
        input_sha256=result["input_sha256"], episode_us=episode_us, warmup_us=warmup_us,
        group_p95_us=worst, group_worst_sta=worst_sta, group_p95_by_sta_us=measure_per_sta,
        fragment_p95_us=measured["worst_sta_fragment_p95_us"], record_primary_us=result["primary"]["value_us"],
        record_group_p95_us=result["secondary"]["group_completion_p95_us"],
        cohort_full_groups=diag["cohort_full_groups"], complete_groups=diag["completed_groups"],
        unfinished_groups=diag["unfinished_groups"], unfinished_fragments=diag["unfinished_fragments"],
        unfinished_max_age_us=_unfinished_max_age(by_sta, successes, warmup_us, episode_us),
        partial_groups=diag["partial_groups"], partial_unenqueued_fragments=diag["partial_unenqueued_fragments"],
        cohort_fragments=len(measured["fragments"]), completed_fragments=measured["completed_fragments"],
        input_fragments=len(records),
        checks=dict(identity=True, input_sha=True, fifo_alignment=True, fragment_p95_equals_primary=True,
                    measure_equals_record_group=True),
    )


# ======================================================================
# 비교 행 — 통계는 후속 러너의 함수 그대로
# ======================================================================
def _gain(item_mean, reference_mean):
    return None if not reference_mean else (reference_mean - item_mean) / reference_mean * 100


def _side(estimate_item, estimate_ref, delta) -> dict:
    return dict(item=estimate_item, reference=estimate_ref, delta=delta,
                gain_pct=_gain(estimate_item["mean"], estimate_ref["mean"]))


COUNT_KEYS = ("cohort_full_groups", "complete_groups", "unfinished_groups", "unfinished_fragments", "partial_groups",
              "partial_unenqueued_fragments")


def _counts(recs) -> dict:
    """seed 합(개수)과 종료 미완료 최대 경과(seed 중 최대, 없으면 None)."""
    out = {k: sum(r[k] for r in recs) for k in COUNT_KEYS}
    ages = [r["unfinished_max_age_us"] for r in recs if r["unfinished_max_age_us"] is not None]
    out["unfinished_max_age_us"] = max(ages) if ages else None
    return out


def pair_row(part, pair, seed_set, condition, item, reference, recs_item, recs_ref, direction_mean=None) -> dict:
    """비교 한 줄. `direction_mean`(선택 단계 조각 p95 Δ 평균)을 주면 결정 51 이름표를 붙인다(사전 등록 쌍만)."""
    seeds = [r["seed"] for r in recs_item]
    if seeds != [r["seed"] for r in recs_ref] or seeds != SEED_SETS[seed_set]:
        raise ValueError(f"{pair or part} {seed_set}: seed가 짝지어지지 않는다")
    gi, gr = [r["group_p95_us"] for r in recs_item], [r["group_p95_us"] for r in recs_ref]
    fi, fr = [r["fragment_p95_us"] for r in recs_item], [r["fragment_p95_us"] for r in recs_ref]
    group = _side(cf.estimate(gi), cf.estimate(gr), cf.paired(gi, gr))
    fragment = _side(cf.estimate(fi), cf.estimate(fr), cf.paired(fi, fr))
    row = dict(part=part, pair=pair, seed_set=seed_set, seeds=seeds, condition=condition, item=item,
               reference=reference, item_name=cf.name_of(item), reference_name=cf.name_of(reference),
               group=group, fragment=fragment, counts=dict(item=_counts(recs_item), reference=_counts(recs_ref)),
               direction_reference=None, group_label=None, fragment_label=None, decision62_judgment=None)
    if direction_mean is not None:
        row["direction_reference"] = dict(
            source="fragment p95, seeds 1-3, screen records", delta_mean_us=direction_mean,
            direction="item_lower" if direction_mean < 0 else ("item_higher" if direction_mean > 0 else "zero"))
        row["group_label"] = cf.classify(direction_mean, group["delta"])
        row["fragment_label"] = cf.classify(direction_mean, fragment["delta"])
        if seed_set == JUDGMENT_SEED_SET:  # 결정 62 — 독립 seed 행에만(선택 seed 행은 판정에 쓰지 않는다)
            row["decision62_judgment"] = judge(row["group_label"])
    return row


def build_rows(per, menu: str = "v2") -> tuple[list, dict]:
    """per[(seed_set, 조건, 항목)] = seed 순 기록 요약 목록 → (행, 맞바꿈 항목 표)."""
    PAIRS, TRADEOFF_CONDITION, TRADEOFF_ITEMS, TRADEOFF_PAIRS = pair_sets(menu)  # noqa: N806
    rows = []
    for p in PAIRS:
        c = p["condition"]
        sel_i, sel_r = per[("selection", c, p["item"])], per[("selection", c, p["reference"])]
        direction = cf.paired([r["fragment_p95_us"] for r in sel_i], [r["fragment_p95_us"] for r in sel_r])["mean"]
        for s in SEED_SET_ORDER:
            rows.append(pair_row("pair", p["pair"], s, c, p["item"], p["reference"], per[(s, c, p["item"])],
                                 per[(s, c, p["reference"])], direction_mean=direction))
    for item, ref in TRADEOFF_PAIRS:
        for s in SEED_SET_ORDER:
            rows.append(pair_row("tradeoff", None, s, TRADEOFF_CONDITION, item, ref,
                                 per[(s, TRADEOFF_CONDITION, item)], per[(s, TRADEOFF_CONDITION, ref)]))
    items = []
    for item in TRADEOFF_ITEMS:
        for s in SEED_SET_ORDER:
            recs = per[(s, TRADEOFF_CONDITION, item)]
            items.append(dict(item=item, item_name=cf.name_of(item), seed_set=s, seeds=[r["seed"] for r in recs],
                              group=cf.estimate([r["group_p95_us"] for r in recs]),
                              fragment=cf.estimate([r["fragment_p95_us"] for r in recs]), counts=_counts(recs)))
    return rows, dict(condition=TRADEOFF_CONDITION, items=items)


def judge(independent_group_label) -> str:
    """결정 62: 독립 seed 4–8의 묶음 완료 이름표 → 두 판정 문구 중 하나. 결정 51의 네 이름표 밖이면 ValueError."""
    if independent_group_label not in LABELS:
        raise ValueError(f"결정 62 판정: 네 이름표(결정 51) 밖의 값 {independent_group_label!r}")
    return JUDGMENT_REDUCED if independent_group_label == cf.CLASS_REPRODUCED else JUDGMENT_NOT_CONFIRMED


def judgments_of(rows, menu: str = "v2") -> list[dict]:
    """비교쌍(C1–C4, PAIRS 순서)마다 결정 62 판정 — 독립 seed 행의 묶음 이름표만 본다(선택 seed 행은 쓰지 않는다)."""
    PAIRS = pair_sets(menu)[0]  # noqa: N806
    out = []
    for p in PAIRS:
        (row,) = [r for r in rows if r["part"] == "pair" and r["pair"] == p["pair"]
                  and r["seed_set"] == JUDGMENT_SEED_SET]
        out.append(dict(pair=p["pair"], condition=p["condition"], item=p["item"], reference=p["reference"],
                        independent_group_label=row["group_label"], judgment=judge(row["group_label"])))
    return out


def label_counts(rows) -> dict:
    out = {}
    for s in SEED_SET_ORDER:
        for side in ("group", "fragment"):
            got = [r[f"{side}_label"] for r in rows if r["part"] == "pair" and r["seed_set"] == s]
            out[f"{s}_{side}"] = {label: got.count(label) for label in LABELS}
    return out


def build_value(screen_plan, screen_output, followup_plan, followup_output) -> dict:
    """기록 전부를 읽고 검사해 요약 값을 만든다(쓰지 않는다)."""
    sources = {"selection": RecordSource("selection", screen_plan, screen_output),
               "independent": RecordSource("independent", followup_plan, followup_output)}
    menu = cf.plan_menu(sources["independent"].plan)  # 결정 135 ①: 후속 계획의 메뉴 판이 비교쌍을 정한다
    per, record_rows = {}, []
    for s in SEED_SET_ORDER:
        for condition, item in required_items(menu):
            recs = []
            for seed in SEED_SETS[s]:
                task, record, rl = sources[s].load(condition, item, seed)
                recs.append(analyze_record(s, task, record, rl))
            per[(s, condition, item)] = recs
            record_rows += recs
    rows, tradeoff = build_rows(per, menu)
    module_sources = {name: cs.file_sha(REPO / name) for name in MEASURE_SOURCES}
    pinned = {}
    for s, src in sources.items():
        # 계획에 고정값이 없는 부품(예: s3_spread_measure.py — 두 러너 모두 계획 소스에 넣지 않았다)은 None으로 남겨
        # "같음"으로 보이지 않게 한다(빠뜨리면 요약이 측정 모듈 정의 파일까지 고정된 것처럼 읽힌다).
        pinned[s] = {name: (src.plan["source_sha"][name] == digest_ if name in src.plan["source_sha"] else None)
                     for name, digest_ in module_sources.items()}
    return dict(
        format=FORMAT, experiment=EXPERIMENT, decision=DECISION, draft=True,
        note="저자 검토 전 초안. 결정 59의 사전 등록 비교쌍·정의·방향 기준 그대로 계산(새 시뮬레이션 없음).",
        interpreter=cs.interpreter(), design=design(menu),
        provenance=dict(screen_plan_sha=sources["selection"].plan_sha,
                        followup_plan_sha=sources["independent"].plan_sha,
                        screen_output=str(Path(screen_output).resolve()),
                        followup_output=str(Path(followup_output).resolve()),
                        module_sha=cs.file_sha(Path(__file__).resolve()), measure_source_sha=module_sources,
                        measure_source_matches_plan=pinned),
        records=record_rows, rows=rows, tradeoff=tradeoff, label_counts=label_counts(rows),
        judgments=judgments_of(rows, menu))


# ======================================================================
# 출력 — CSV·MD는 summary.json만으로 다시 만들 수 있다(audit가 바이트를 맞댄다)
# ======================================================================
CSV_COLUMNS = (
    "part", "pair", "seed_set", "seeds", "condition", "item", "item_name", "reference", "reference_name",
    "group_item_values_us", "group_reference_values_us", "group_item_mean_us", "group_item_ci95_low_us",
    "group_item_ci95_high_us", "group_reference_mean_us", "group_reference_ci95_low_us",
    "group_reference_ci95_high_us", "group_delta_values_us", "group_delta_mean_us", "group_delta_ci95_low_us",
    "group_delta_ci95_high_us", "group_gain_pct", "group_label",
    "fragment_item_values_us", "fragment_reference_values_us", "fragment_delta_mean_us",
    "fragment_delta_ci95_low_us", "fragment_delta_ci95_high_us", "fragment_gain_pct", "fragment_label",
    "decision62_judgment", "direction_reference_fragment_delta_mean_us", "direction_reference") + tuple(
    f"{who}_{k}" for who in ("item", "reference") for k in COUNT_KEYS + ("unfinished_max_age_us",))


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, list):
        return " ".join(repr(v) for v in x)
    if isinstance(x, float):
        return repr(x)
    return x


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        g, f = r["group"], r["fragment"]
        d = r["direction_reference"] or {}
        counts = {f"{who}_{k}": v for who in ("item", "reference") for k, v in r["counts"][who].items()}
        writer.writerow({k: _cell(v) for k, v in dict(
            part=r["part"], pair=r["pair"], seed_set=r["seed_set"], seeds=r["seeds"], condition=r["condition"],
            item=r["item"], item_name=r["item_name"], reference=r["reference"], reference_name=r["reference_name"],
            group_item_values_us=g["item"]["values"], group_reference_values_us=g["reference"]["values"],
            group_item_mean_us=g["item"]["mean"], group_item_ci95_low_us=g["item"]["ci95"][0],
            group_item_ci95_high_us=g["item"]["ci95"][1], group_reference_mean_us=g["reference"]["mean"],
            group_reference_ci95_low_us=g["reference"]["ci95"][0],
            group_reference_ci95_high_us=g["reference"]["ci95"][1], group_delta_values_us=g["delta"]["values"],
            group_delta_mean_us=g["delta"]["mean"], group_delta_ci95_low_us=g["delta"]["ci95"][0],
            group_delta_ci95_high_us=g["delta"]["ci95"][1], group_gain_pct=g["gain_pct"],
            group_label=r["group_label"], fragment_item_values_us=f["item"]["values"],
            fragment_reference_values_us=f["reference"]["values"], fragment_delta_mean_us=f["delta"]["mean"],
            fragment_delta_ci95_low_us=f["delta"]["ci95"][0], fragment_delta_ci95_high_us=f["delta"]["ci95"][1],
            fragment_gain_pct=f["gain_pct"], fragment_label=r["fragment_label"],
            decision62_judgment=r["decision62_judgment"],
            direction_reference_fragment_delta_mean_us=d.get("delta_mean_us"), direction_reference=d.get("direction"),
            **counts).items()})
    return buffer.getvalue()


def _ms(us, digits=3):
    return "—" if us is None else f"{us / 1000:.{digits}f}"


def _pct(x):
    return "—" if x is None else f"{x:+.1f}"


def _dci(est):
    """'Δ (낮음, 높음)' ms."""
    return f"{est['mean'] / 1000:+.3f} ({est['ci95'][0] / 1000:+.3f}, {est['ci95'][1] / 1000:+.3f})"


def _eci(est):
    return f"{est['mean'] / 1000:.3f} ({est['ci95'][0] / 1000:.3f}, {est['ci95'][1] / 1000:.3f})"


_COND_NAMES = {"vo12_be12": "VO12·BE12", "vo12_be0": "VO12·BE0", "vo4_be12": "VO4·BE12"}
_ARRIVAL_NAMES = {"spread": "펼쳐 넣기", "burst": "한꺼번에"}


def condition_name(condition) -> str:
    size, comp, arrival = condition.split("-")
    return f"{size} {_COND_NAMES.get(comp, comp)} {_ARRIVAL_NAMES.get(arrival, arrival)}"


def _count_cell(c) -> str:
    """'완전 투입 / 완료 / 종료 미완료 묶음·조각 / 최대 경과 ms / 부분 투입 묶음·미투입 조각'."""
    return (f"{c['cohort_full_groups']} / {c['complete_groups']} / {c['unfinished_groups']}·{c['unfinished_fragments']} / "
            f"{_ms(c['unfinished_max_age_us'])} / {c['partial_groups']}·{c['partial_unenqueued_fragments']}")


def markdown(value) -> str:
    """사람이 읽는 요약(한국어). `summary.json`만으로 다시 만든다 — 순서는 목록(rows·records·design)에서만 온다.

    결과를 해석하는 문장(예: 어떤 단위의 개선이라는 주장)은 쓰지 않는다 — 차이·CI·이름표·개수만 적는다."""
    prov = value["provenance"]
    interp = value["interpreter"]
    rows = value["rows"]
    count_head = "완전 투입 / 완료 / 종료 미완료 묶음·조각 / 최대 경과 ms / 부분 투입 묶음·미투입 조각"
    lines = [
        "# 묶음 완료 지연 — 결정 59 비교쌍 (16000 B) — 요약 초안 (저자 검토 전)", "",
        f"계산 {interp['python_implementation']} {interp['python_version']} · 선별 계획 SHA `{prov['screen_plan_sha']}` · "
        f"후속 계획 SHA `{prov['followup_plan_sha']}` · 기록 {len(value['records'])}개 · 새 시뮬레이션 없음", "",
        "**묶음 완료 지연** = 16000 B 한 번의 발생(11조각, 묶음)의 발생 시각부터 11조각이 모두 성공할 때까지(µs → 표는 ms). "
        "**모집단 = 발생 시각 코호트**: 발생 시각이 측정 구간(워밍업 뒤)에 있고 11조각을 모두 투입했으며 모두 성공한 묶음 — 결정 32 "
        "보고 §5와 같은 정의이고 측정 모듈 `_group_diagnostics`를 그대로 부른다. 이것은 S3 구간 KPI의 **성공 시각 창**(조각을 성공 시각으로 "
        "창·구간에 넣는 것)과 다른 모집단이다. **조각 p95** = 선별 주 지표(조각 큐 투입 → 성공, 같은 발생 시각 코호트 — 실험 E·F 정의).", "",
        "두 분위수 모두 **성공 조건부**다 — 종료 때 성공하지 않은 조각이 있는 묶음은 빠진다. 그래서 p95 옆에 늘 개수를 둔다: "
        f"**{count_head}**. 종료 미완료(11조각을 다 투입했으나 끝에 성공하지 않은 조각이 남음)와 부분 투입(아직 투입되지 않은 조각이 "
        "있음)은 따로 센다. 최대 경과 = 끝 − 그 묶음 발생 시각. 정적 입력은 끝 9090 µs 전에 발생한 묶음만 받으므로"
        "(`burst_spread_inputs`) 부분 투입은 구조적으로 0이다.", "",
        "통계: 최악 VO STA p95(STA별 선형 보간 p95의 최댓값, 선별 주 지표와 같은 분위수 함수). **통계 단위는 seed** — seed 하나가 값 "
        "하나를 내고, Δ = 항목 − 기준(같은 seed 짝)의 CI95는 seed 값으로만 낸다(Student t — seed 3개 df 2, 5개 df 4). 묶음·조각·창을 "
        "독립 표본으로 쓰지 않는다. 이득 % = (기준 − 항목) / 기준 × 100(양수 = 항목 값이 낮음).", "",
        "이름표(결정 51): **재현** = 방향 기준과 같은 방향·CI95가 0 밖, **방향만** = 같은 방향·0 포함, **불확정** = 반대 방향·0 포함 "
        "또는 평균 차이 정확히 0, **반대** = 반대 방향·0 밖. **방향 기준** = 조각 p95의 선택 단계 방향(선별 seed 1–3의 짝 차이 평균 "
        "부호, 결정 59가 결과 전에 고정) — 묶음 열과 조각 열 모두 이 기준으로 붙인다.", "",
        "## 1. 사전 등록 비교쌍 (결정 59 — C1–C4)", "",
        "| 쌍 | 조건 | 항목 − 기준 | seed | 방향 기준(조각 Δ ms, seed 1–3) | 묶음 완료 Δ ms (CI95) | 이득 % | 묶음 이름표 | "
        "조각 Δ ms (CI95) | 이득 % | 조각 이름표 |",
        "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["part"] != "pair":
            continue
        d = r["direction_reference"]
        lines.append(
            f"| {r['pair']} | {condition_name(r['condition'])} | {r['item_name']} − {r['reference_name']} | "
            f"{SEED_SET_NAMES[r['seed_set']]} | {d['delta_mean_us'] / 1000:+.3f} ({d['direction']}) | "
            f"{_dci(r['group']['delta'])} | {_pct(r['group']['gain_pct'])} | **{r['group_label']}** | "
            f"{_dci(r['fragment']['delta'])} | {_pct(r['fragment']['gain_pct'])} | {r['fragment_label']} |")
    counts = value["label_counts"]
    lines += ["", "이름표 수(C1–C4): " + " · ".join(
        f"{SEED_SET_NAMES[s]} {side} " + "/".join(f"{label} {counts[f'{s}_{key}'][label]}" for label in LABELS)
        for s in SEED_SET_ORDER for side, key in (("묶음", "group"), ("조각", "fragment"))) + ".", "",
        "### 결정 62 판정", "",
        f"규칙(결정 62, 결과 전 고정): 비교쌍마다 **{SEED_SET_NAMES[JUDGMENT_SEED_SET]}**의 묶음 완료 이름표가 "
        f"**{cf.CLASS_REPRODUCED}**일 때만 '{JUDGMENT_REDUCED}', "
        f"{'·'.join(label for label in LABELS if label != cf.CLASS_REPRODUCED)}이면 '{JUDGMENT_NOT_CONFIRMED}'. "
        f"{SEED_SET_NAMES['selection']}의 이름표는 위 표에 싣지만 판정에 쓰지 않는다.", "",
        "| 쌍 | 조건 | 항목 − 기준 | 독립 seed 4–8 묶음 이름표 | 결정 62 판정 |", "|---|---|---|---|---|"]
    for j in value["judgments"]:
        lines.append(f"| {j['pair']} | {condition_name(j['condition'])} | {cf.name_of(j['item'])} − "
                     f"{cf.name_of(j['reference'])} | {j['independent_group_label']} | **{j['judgment']}** |")
    lines += ["", f"묶음 수(seed 합, {count_head}):", "",
              "| 쌍 | seed | 항목 | 기준 |", "|---|---|---|---|"]
    for r in rows:
        if r["part"] == "pair":
            lines.append(f"| {r['pair']} | {SEED_SET_NAMES[r['seed_set']]} | {r['item_name']}: "
                         f"{_count_cell(r['counts']['item'])} | {r['reference_name']}: "
                         f"{_count_cell(r['counts']['reference'])} |")
    lines += ["", "## 2. seed별 값 (ms)", "",
              "| 쌍·맞바꿈 | 조건 | 항목 − 기준 | seed | 항목 묶음 p95 | 기준 묶음 p95 | 묶음 Δ | 항목 조각 p95 | 기준 조각 p95 | 조각 Δ |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        g, f = r["group"], r["fragment"]
        for k, seed in enumerate(r["seeds"]):
            lines.append(
                f"| {r['pair'] or '맞바꿈'} | {condition_name(r['condition'])} | {r['item_name']} − "
                f"{r['reference_name']} | {seed} | {_ms(g['item']['values'][k])} | {_ms(g['reference']['values'][k])} | "
                f"{g['delta']['values'][k] / 1000:+.3f} | {_ms(f['item']['values'][k])} | "
                f"{_ms(f['reference']['values'][k])} | {f['delta']['values'][k] / 1000:+.3f} |")
    lines += ["", "## 3. 기록별 p95와 묶음 수", "",
              "| seed 묶음 | 조건 | 항목 | seed | 묶음 p95 ms | 최악 STA | 조각 p95 ms | 완전 투입 묶음 | 완료 묶음 | "
              "종료 미완료 묶음 / 조각 | 최대 경과 ms | 부분 투입 묶음 / 미투입 조각 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for rec in value["records"]:
        lines.append(
            f"| {SEED_SET_NAMES[rec['seed_set']]} | {condition_name(rec['condition'])} | {cf.name_of(rec['item'])} | "
            f"{rec['seed']} | {_ms(rec['group_p95_us'])} | {rec['group_worst_sta']} | {_ms(rec['fragment_p95_us'])} | "
            f"{rec['cohort_full_groups']} | {rec['complete_groups']} | {rec['unfinished_groups']} / "
            f"{rec['unfinished_fragments']} | {_ms(rec['unfinished_max_age_us'])} | {rec['partial_groups']} / "
            f"{rec['partial_unenqueued_fragments']} |")
    lines += ["", f"## 4. 결정 47 맞바꿈 — QSRC 3 ({condition_name(value['tradeoff']['condition'])}, 이름표 없음)", "",
              f"| 항목 | seed | 묶음 완료 p95 ms (CI95) | 조각 p95 ms (CI95) | {count_head}(seed 합) |",
              "|---|---|---|---|---|"]
    for it in value["tradeoff"]["items"]:
        lines.append(f"| {it['item_name']} | {SEED_SET_NAMES[it['seed_set']]} | {_eci(it['group'])} | "
                     f"{_eci(it['fragment'])} | {_count_cell(it['counts'])} |")
    lines += ["", "| 항목 − 기준 | seed | 묶음 완료 Δ ms (CI95) | 이득 % | 조각 Δ ms (CI95) | 이득 % |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["part"] == "tradeoff":
            lines.append(f"| {r['item_name']} − {r['reference_name']} | {SEED_SET_NAMES[r['seed_set']]} | "
                         f"{_dci(r['group']['delta'])} | {_pct(r['group']['gain_pct'])} | "
                         f"{_dci(r['fragment']['delta'])} | {_pct(r['fragment']['gain_pct'])} |")
    lines += ["", "M1 − M4는 C1(§1)에 있다. 맞바꿈 행은 크기 보고라 결정 51 이름표를 붙이지 않는다(결정 47).", "",
              "## 5. 자기 점검 (기록마다, 하나라도 어긋나면 summarize가 멈춘다)", "",
              f"- 기록 {len(value['records'])}개 모두: 작업·RL 부가 파일 식별과 RL 파일 SHA 일치 / 다시 만든 입력"
              "(`input_records`)의 SHA = 기록 `input_sha256`·`epoch_payload_sha256` / RL 조각 배열과 입력의 STA 집합·STA별 조각 수·"
              "FIFO 투입 순서 일치, 폐기 없음, 성공 시각 범위·순서 정상.",
              "- 조각 p95를 측정 때 경로(`burst_spread_measure.reconstruct`)로 다시 계산한 값 = 기록 주 지표(정확히).",
              "- 측정 모듈 정의(`_group_diagnostics`)의 묶음 완료 p95(최악·STA별)와 완료·종료 미완료 수 = 기록이 E·F 경로로 남긴 값(정확히) — "
              "두 정의가 기록마다 같다.",
              "- 측정 부품 SHA가 계획 고정값과 같은가: " + " · ".join(
                  f"{SEED_SET_NAMES[s]} " + ", ".join(
                      f"{Path(n).name} {'계획에 없음' if ok is None else ('같음' if ok else '**다름**')}"
                      for n, ok in sorted(prov["measure_source_matches_plan"][s].items()))
                  for s in SEED_SET_ORDER) + " (다르거나 계획에 없으면 위 입력 SHA·주 지표·E·F 묶음 값의 정확 일치로 결과가 "
              "같음을 확인한다).", "",
              "## 6. 읽는 법·한계", "",
              "- 표는 차이·CI95·이름표·개수만 적는다. '결정 62 판정' 칸은 결정 62 규칙을 그대로 적용한 두 문구 중 하나이고, 이 요약은 "
              "결과를 그 두 문구 밖의 주장으로 옮기지 않는다. 그 밖의 해석은 저자 검토 몫이다.",
              "- 방향 기준은 묶음이 아니라 조각 p95의 선택 단계 방향이다(결정 59). 같은 쌍의 조각 열을 옆에 둔 것은 비교를 위해서다.",
              "- 성공 조건부 분위수다 — 종료 미완료 묶음은 개수·조각 수·최대 경과로만 드러난다(§1 아래 표, §3).",
              "- 통계 단위는 seed다(선택 3개·독립 5개). 1 BSS·이상적 PHY·정적 조성, 다중 비교 보정 없음. 인과를 말하지 않는다.",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료(계획·완료 기록·RL 부가 파일)에서 따로 다시 계산해 "
              "맞댄다.", ""]
    return "\n".join(lines)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다. 내용을 모두 만든 뒤 CSV·MD를 쓰고, 두 파일의 SHA를 실은 JSON을 **마지막에** 쓴다 —
    중간에 멈추면 옛 JSON의 동반 SHA가 새 CSV·MD와 맞지 않아 audit가 FAIL을 낸다(`cwds_followup.write_summary_set`과 같은 규칙)."""
    value = json.loads(cs.canonical(value))  # JSON 왕복과 같은 값에서 CSV·MD를 만든다(감사가 다시 만들 때와 같은 바이트)
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value["companion_sha256"] = {ITEMS_CSV: cs.sha(csv_body), SUMMARY_MD: cs.sha(md_body)}
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    out = Path(out)
    cf._write_bytes_atomic(out / ITEMS_CSV, csv_body)
    cf._write_bytes_atomic(out / SUMMARY_MD, md_body)
    cs.atomic_json(out / SUMMARY_JSON, value)
    return value


def summarize(screen_plan, screen_output, followup_plan, followup_output, summary_dir) -> dict:
    cs.require_cpython("summarize")
    value = build_value(screen_plan, screen_output, followup_plan, followup_output)
    return write_summary_set(Path(summary_dir), value)


# ======================================================================
# audit — 원자료에서 따로 다시 계산(시뮬레이터·위 계산 코드·측정 모듈 코드를 쓰지 않는다)
# ======================================================================
#: 11조각 크기와 펼쳐 넣기 간격 — DESIGN-traffic §10.1·§10.3, `burst_spread_inputs.FRAGMENT_BYTES`·`SPREAD_OFFSETS_US`
#: (같은 값임을 시험이 고정한다). 감사는 시뮬레이터 쪽 모듈을 import하지 않으므로 값을 따로 둔다.
_A_FRAGMENT_BYTES = (1500,) * 10 + (1000,)
_A_SPREAD_STEP_US = 909
#: Student t 0.975 분위: df 2 = `cwds_screen.T95_DF2`, df 4 = `cwds_followup.T95_DF4`(시험이 같음을 고정한다).
_A_T = {3: 4.302652729911275, 5: 2.7764451051977987}
#: 결정 62 판정을 따로 쓴 것(위 `judge`와 같은 규칙 — 시험이 문구가 같음을 고정한다): '재현'만 앞 문구, 나머지는 뒤 문구.
_A_JUDGMENT_REDUCED, _A_JUDGMENT_OTHER = "묶음 완료도 줄었다", "묶음 완료 개선이 확인되지 않음"
#: 요약 기록 행의 자기 점검 칸(analyze_record가 모두 True로 싣는다).
_A_CHECK_KEYS = ("identity", "input_sha", "fifo_alignment", "fragment_p95_equals_primary", "measure_equals_record_group")


def _a_judgment(label):
    return _A_JUDGMENT_REDUCED if label == "재현" else _A_JUDGMENT_OTHER


def _a_canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def _a_digest(value) -> str:
    """`burst_spread_measure.digest`와 같은 정의(정규 JSON, ensure_ascii 기본)를 따로 쓴 것."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _a_p95(values):
    """선형 보간 p95(`pedca_sim.metrics.percentile`과 같은 정의를 따로 쓴 것)."""
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    rank = 0.95 * (len(s) - 1)
    low, high = math.floor(rank), math.ceil(rank)
    if low == high:
        return float(s[low])
    return float(s[low] + (s[high] - s[low]) * (rank - low))


def _a_ci(xs):
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    h = _A_T[n] * math.sqrt(var) / math.sqrt(n)
    return m, m - h, m + h


def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _a_label(sel_mean, mid, lo, hi):
    """결정 51 네 칸 — `cwds_followup.classify`와 따로 쓴 것."""
    if sel_mean == 0 or mid == 0:
        return "불확정"
    same = (sel_mean < 0) == (mid < 0)
    outside = lo > 0 or hi < 0
    if same:
        return "재현" if outside else "방향만"
    return "반대" if outside else "불확정"


def _a_record(task, rec, rl, arrival):
    """기록 하나를 RL 배열만으로 다시 계산한다. 반환 (값 dict, 문제 목록)."""
    problems = []
    res = rec["result"]
    episode, warmup = task["episode_us"], task["warmup_us"]
    frags = rl["fragments"]
    sta_ids, enq, succ = frags["sta_id"], frags["enqueue_us"], frags["success_us"]
    blocks = {}
    for sid, e, s in zip(sta_ids, enq, succ):
        blocks.setdefault(sid, []).append((e, s))
    if list(blocks) != sorted(blocks) or len(sta_ids) != sum(len(v) for v in blocks.values()) or \
            [sid for sid in sta_ids] != [sid for sid in blocks for _ in blocks[sid]]:
        problems.append("STA 블록이 오름차순·연속이 아니다")
    n = len(_A_FRAGMENT_BYTES)
    rebuilt, frag_delays, group_delays = [], {}, {}
    complete = unfinished = unfinished_frags = partial = partial_frags = cohort_full = cohort_done = 0
    max_age = None
    for sid, rows in blocks.items():
        if len(rows) % n:
            problems.append(f"STA {sid}: 조각 수 {len(rows)}가 11의 배수가 아니다(부분 투입 또는 정렬 오류)")
            partial += 1
            partial_frags += n - len(rows) % n
        seen_queued, last = False, -1
        for e, s in rows:
            if s == -2 or s < -1:
                problems.append(f"STA {sid}: 폐기 또는 알 수 없는 표지 {s}")
            elif s == -1:
                seen_queued = True
            else:
                if seen_queued or s < last or not e <= s <= episode:
                    problems.append(f"STA {sid}: FIFO 성공 순서·범위 오류")
                last = s
        frag_delays[sid], group_delays[sid] = [], []
        for g in range(len(rows) // n):
            block = rows[g * n:(g + 1) * n]
            epoch = block[0][0]
            offsets = [e - epoch for e, _ in block]
            want = [_A_SPREAD_STEP_US * j for j in range(n)] if arrival == "spread" else [0] * n
            if offsets != want:
                problems.append(f"STA {sid} 묶음 {g}: 투입 간격 {offsets[:3]}… ≠ {arrival} 구조")
            for j, (e, s) in enumerate(block):
                rebuilt.append(dict(sta_id=sid, group_id=g, fragment_id=j, size_bytes=_A_FRAGMENT_BYTES[j],
                                    epoch_us=epoch, enqueue_us=e))
            if not warmup <= epoch < episode - _A_SPREAD_STEP_US * (n - 1):
                continue
            cohort_full += 1
            for e, s in block:
                if s >= 0:
                    frag_delays[sid].append(s - e)
                    cohort_done += 1
            if all(s >= 0 for _, s in block):
                complete += 1
                group_delays[sid].append(max(s for _, s in block) - epoch)
            else:
                unfinished += 1
                unfinished_frags += sum(s < 0 for _, s in block)
                age = episode - epoch
                max_age = age if max_age is None else max(max_age, age)
    if _a_digest(rebuilt) != res.get("input_sha256"):
        problems.append("RL 배열에서 세운 묶음 소속의 다이제스트 ≠ 기록 input_sha256")
    if any(not v for v in frag_delays.values()) or any(not v for v in group_delays.values()) or not blocks:
        problems.append("표본이 없는 STA")
        return None, problems
    frag_p95 = {sid: _a_p95(v) for sid, v in frag_delays.items()}
    group_p95 = {sid: _a_p95(v) for sid, v in group_delays.items()}
    gworst = max(group_p95.values())
    value = dict(fragment_p95_us=max(frag_p95.values()), group_p95_us=gworst,
                 group_worst_sta=next(sid for sid, v in group_p95.items() if v == gworst),
                 group_p95_by_sta_us={str(k): v for k, v in group_p95.items()}, complete_groups=complete,
                 unfinished_groups=unfinished, unfinished_fragments=unfinished_frags, partial_groups=partial,
                 partial_unenqueued_fragments=partial_frags, cohort_full_groups=cohort_full,
                 unfinished_max_age_us=max_age, input_fragments=len(rebuilt),
                 cohort_fragments=n * cohort_full, completed_fragments=cohort_done,
                 episode_us=episode, warmup_us=warmup)
    if not _a_close(value["fragment_p95_us"], res["primary"]["value_us"]):
        problems.append(f"조각 p95 {value['fragment_p95_us']} ≠ 기록 주 지표 {res['primary']['value_us']}")
    return value, problems


def audit(screen_plan, screen_output, followup_plan, followup_output, summary_dir, report=None) -> tuple[int, dict]:
    """`summary_dir`의 한 벌을 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL. 보고는 `audit.json`."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    summary_dir = Path(summary_dir)
    summary = json.loads((summary_dir / SUMMARY_JSON).read_bytes())
    sources = {}
    for s, plan_path, output in (("selection", screen_plan, screen_output),
                                 ("independent", followup_plan, followup_output)):
        plan = json.loads(Path(plan_path).read_bytes())
        if s == "selection":
            index = {(t["condition"], t["item"], t["seed"]): t for t in plan["tasks"] if t["kind"] == "production"}
        else:
            index = {(t["condition"], t["item"], t["seed"]): t for t in plan["tasks"]
                     if t["kind"] == "production" and t.get("group") == "indep"}
        sources[s] = dict(plan=plan, sha=hashlib.sha256(_a_canonical(plan)).hexdigest(), index=index,
                          output=Path(output))
    prov = summary.get("provenance", {})
    if prov.get("screen_plan_sha") != sources["selection"]["sha"] or \
            prov.get("followup_plan_sha") != sources["independent"]["sha"]:
        note("provenance", "요약의 계획 SHA가 지금 계획과 다르다")
    menu = (sources["independent"]["plan"].get("design") or {}).get("menu", "v2")  # 후속 계획의 메뉴 판(결정 135 ①)
    PAIRS, TRADEOFF_CONDITION, TRADEOFF_ITEMS, TRADEOFF_PAIRS = pair_sets(menu)  # noqa: N806
    if summary.get("design") != json.loads(_a_canonical(design(menu))):
        note("design", "요약의 정의가 이 모듈의 결정 59 정의와 다르다")
    for key, want in (("format", FORMAT), ("experiment", EXPERIMENT), ("decision", DECISION), ("draft", True)):
        if summary.get(key) != want:
            note("header", f"{key}: 요약 {summary.get(key)!r} 대 {want!r}")
    # 출처 — 부품 SHA와 '계획 고정값과 같음' 표시가 서로·계획과 맞는가(뒤집어 쓰면 MD의 같음/다름이 거짓이 된다)
    try:
        measure_sha = prov["measure_source_sha"]
        if set(measure_sha) != set(MEASURE_SOURCES) or not all(
                isinstance(v, str) and len(v) == 64 for v in [*measure_sha.values(), prov["module_sha"]]):
            note("provenance", "부품·모듈 SHA 모양")
        for s in SEED_SET_ORDER:
            pinned = sources[s]["plan"].get("source_sha", {})
            want = {n: (pinned[n] == measure_sha[n] if n in pinned else None) for n in MEASURE_SOURCES}
            if prov["measure_source_matches_plan"][s] != want:
                note("provenance", f"{s}: 계획 고정값 일치 표시가 부품 SHA·계획과 다르다")
    except (KeyError, TypeError, AttributeError) as exc:
        note("provenance", repr(exc))
    # 기록 — (seed 묶음, 조건, 항목, seed)
    needed = []
    for s in SEED_SET_ORDER:
        for c, item in required_items(menu):
            for seed in SEED_SETS[s]:
                needed.append((s, c, item, seed))
    mine = {}
    for s, c, item, seed in needed:
        where = f"{s} {c} {item} seed {seed}"
        try:
            src = sources[s]
            task = src["index"][(c, item, seed)]
            rec = json.loads((src["output"] / "tasks" / f"{task['task_id']}.json").read_bytes())
            if (hashlib.sha256(_a_canonical(rec["result"])).hexdigest() != rec["result_sha"]
                    or rec["plan_sha"] != src["sha"] or rec["task"] != task or rec["result"]["task"] != task
                    or rec.get("status") != "complete"
                    or rec.get("runtime", {}).get("source_sha") != src["plan"].get("source_sha")):
                note("record", f"{where}: 기록 SHA·계획·task·소스 불일치")
            data = (src["output"] / rec["rl_series"]["path"]).read_bytes()
            rl_sha = hashlib.sha256(data).hexdigest()
            if rl_sha != rec["rl_series"]["sha256"]:
                note("rl_series", f"{where}: RL 부가 파일 SHA가 기록과 다르다")
            rl = json.loads(gzip.decompress(data))
            if (rl.get("task_id"), rl.get("task_key"), rl.get("seed"), rl.get("item"), rl.get("condition")) != (
                    task["task_id"], task["task_key"], seed, item, c):
                note("rl_series", f"{where}: RL 부가 파일 식별 불일치")
            value, problems = _a_record(task, rec, rl, task["arrival"])
            for p in problems:
                note("recompute", f"{where}: {p}")
            if value is None:
                continue
            value.update(task_id=task["task_id"], result_sha=rec["result_sha"], rl_sha256=rl_sha,
                         input_sha256=rec["result"]["input_sha256"], record_primary_us=rec["result"]["primary"]["value_us"],
                         record_group_p95_us=rec["result"]["secondary"]["group_completion_p95_us"])
            mine[(s, c, item, seed)] = value
        except (KeyError, TypeError, ValueError, OSError, IndexError, AttributeError) as exc:
            note("missing_value", f"{where}: {exc!r}")
    # 기록 행 대조
    got_records = {(r.get("seed_set"), r.get("condition"), r.get("item"), r.get("seed")): r
                   for r in summary.get("records", [])}
    if len(got_records) != len(summary.get("records", [])) or set(got_records) != set(needed):
        note("records", f"요약의 기록 집합이 결정 59의 필요 기록과 다르다({len(summary.get('records', []))} 대 {len(needed)})")
    exact = ("task_id", "result_sha", "rl_sha256", "input_sha256", "group_worst_sta", "complete_groups",
             "unfinished_groups", "unfinished_fragments", "partial_groups", "partial_unenqueued_fragments",
             "cohort_full_groups", "cohort_fragments", "completed_fragments", "episode_us", "warmup_us",
             "unfinished_max_age_us", "input_fragments", "group_p95_by_sta_us")
    close = ("group_p95_us", "fragment_p95_us", "record_primary_us", "record_group_p95_us")
    for key, value in mine.items():
        r = got_records.get(key)
        if r is None:
            continue
        if r.get("checks") != {k: True for k in _A_CHECK_KEYS}:
            note("record_row", f"{key} checks: {r.get('checks')!r}")
        for k in exact:
            want = value[k]
            if k == "group_p95_by_sta_us":
                if set(r.get(k, {})) != set(want) or not all(_a_close(r[k][x], want[x]) for x in want):
                    note("record_row", f"{key} {k}")
            elif r.get(k) != want:
                note("record_row", f"{key} {k}: 요약 {r.get(k)!r} 대 감사 {want!r}")
        for k in close:
            if not _a_close(r.get(k), value[k]):
                note("record_row", f"{key} {k}: 요약 {r.get(k)!r} 대 감사 {value[k]!r}")
        if not _a_close(value["group_p95_us"], value["record_group_p95_us"]):
            note("record_row", f"{key}: 감사의 묶음 p95 ≠ 기록 secondary.group_completion_p95_us")
    # 비교 행 대조
    expect = {}

    def series(s, c, item, field):
        return [mine[(s, c, item, seed)][field] for seed in SEED_SETS[s]]

    def counts(s, c, item):
        recs = [mine[(s, c, item, seed)] for seed in SEED_SETS[s]]
        out = {k: sum(r[k] for r in recs) for k in ("cohort_full_groups", "complete_groups", "unfinished_groups",
                                                    "unfinished_fragments", "partial_groups",
                                                    "partial_unenqueued_fragments")}
        ages = [r["unfinished_max_age_us"] for r in recs if r["unfinished_max_age_us"] is not None]
        out["unfinished_max_age_us"] = max(ages) if ages else None
        return out

    def add(part, pair, s, c, item, ref, direction):
        e = dict(seeds=list(SEED_SETS[s]), item_name=cf.NAMES.get(item, item), reference_name=cf.NAMES.get(ref, ref))
        for side, field in (("group", "group_p95_us"), ("fragment", "fragment_p95_us")):
            xi, xr = series(s, c, item, field), series(s, c, ref, field)
            d = [a - b for a, b in zip(xi, xr)]
            ei, er, ed = _a_ci(xi), _a_ci(xr), _a_ci(d)
            e[side] = dict(xi=xi, xr=xr, d=d, ei=ei, er=er, ed=ed, gain=(er[0] - ei[0]) * 100.0 / er[0])
            e[f"{side}_label"] = None if direction is None else _a_label(direction, ed[0], ed[1], ed[2])
        e["direction"] = direction
        e["counts"] = {"item": counts(s, c, item), "reference": counts(s, c, ref)}
        expect[(part, pair, s, c, item, ref)] = e

    try:
        for p in PAIRS:
            c = p["condition"]
            si, sr = series("selection", c, p["item"], "fragment_p95_us"), \
                series("selection", c, p["reference"], "fragment_p95_us")
            direction = sum(a - b for a, b in zip(si, sr)) / len(si)
            for s in SEED_SET_ORDER:
                add("pair", p["pair"], s, c, p["item"], p["reference"], direction)
        for item, ref in TRADEOFF_PAIRS:
            for s in SEED_SET_ORDER:
                add("tradeoff", None, s, TRADEOFF_CONDITION, item, ref, None)
    except (KeyError, ZeroDivisionError) as exc:
        note("missing_value", f"행 재계산에 필요한 기록 없음 또는 0 나눗셈: {exc!r}")
    rows = summary.get("rows", [])
    got = {(r.get("part"), r.get("pair"), r.get("seed_set"), r.get("condition"), r.get("item"), r.get("reference")): r
           for r in rows}
    if len(got) != len(rows):
        note("rows", f"같은 열쇠의 행이 둘 이상: 행 {len(rows)} 대 열쇠 {len(got)}")
    if set(got) != set(expect):
        note("rows", f"행 집합 불일치: 요약에만 {sorted(set(got) - set(expect), key=repr)[:3]}, 감사에만 "
                     f"{sorted(set(expect) - set(got), key=repr)[:3]}")
    for key, e in expect.items():
        r = got.get(key)
        if r is None:
            continue
        try:
            for name in ("seeds", "item_name", "reference_name"):
                if r.get(name) != e[name]:
                    note("row", f"{key} {name}: 요약 {r.get(name)!r} 대 감사 {e[name]!r}")
            for side in ("group", "fragment"):
                g, m = r[side], e[side]
                checks = [("item_values", g["item"]["values"], m["xi"]), ("reference_values", g["reference"]["values"], m["xr"]),
                          ("delta_values", g["delta"]["values"], m["d"])]
                for name, a, b in checks:
                    if len(a) != len(b) or not all(_a_close(x, y) for x, y in zip(a, b)):
                        note("row", f"{key} {side} {name}")
                nums = [("item_mean", g["item"]["mean"], m["ei"][0]), ("item_low", g["item"]["ci95"][0], m["ei"][1]),
                        ("item_high", g["item"]["ci95"][1], m["ei"][2]),
                        ("reference_mean", g["reference"]["mean"], m["er"][0]),
                        ("reference_low", g["reference"]["ci95"][0], m["er"][1]),
                        ("reference_high", g["reference"]["ci95"][1], m["er"][2]),
                        ("delta_mean", g["delta"]["mean"], m["ed"][0]), ("delta_low", g["delta"]["ci95"][0], m["ed"][1]),
                        ("delta_high", g["delta"]["ci95"][1], m["ed"][2]), ("gain_pct", g["gain_pct"], m["gain"])]
                for name, a, b in nums:
                    if not _a_close(a, b):
                        note("row", f"{key} {side} {name}: 요약 {a} 대 감사 {b}")
                if [g[x]["n"] for x in ("item", "reference", "delta")] != [len(e["seeds"])] * 3:
                    note("row", f"{key} {side} n")
                if r.get(f"{side}_label") != e[f"{side}_label"]:
                    note("label", f"{key} {side}: 요약 {r.get(f'{side}_label')} 대 감사 {e[f'{side}_label']}")
                if key[0] == "pair" and r.get(f"{side}_label") not in LABELS:
                    note("label", f"{key} {side}: 네 칸(결정 51) 밖의 이름표 {r.get(f'{side}_label')!r}")
            d = r.get("direction_reference")
            if e["direction"] is None:
                if d is not None:
                    note("row", f"{key}: 맞바꿈 행에 방향 기준이 있다")
            elif d is None or not _a_close(d.get("delta_mean_us"), e["direction"]) or d.get("direction") != (
                    "item_lower" if e["direction"] < 0 else ("item_higher" if e["direction"] > 0 else "zero")) \
                    or d.get("source") != "fragment p95, seeds 1-3, screen records":
                note("row", f"{key}: 방향 기준")
            # 결정 62 — 독립 seed 사전 등록 쌍 행에만 판정, 나머지(선택 seed·맞바꿈) 행은 비어 있어야 한다
            want_j = _a_judgment(e["group_label"]) if key[0] == "pair" and key[2] == "independent" else None
            if r.get("decision62_judgment") != want_j:
                note("judgment", f"{key}: 요약 {r.get('decision62_judgment')!r} 대 감사 {want_j!r}")
            for who in ("item", "reference"):
                if r["counts"][who] != e["counts"][who]:
                    note("row", f"{key} counts {who}: 요약 {r['counts'][who]} 대 감사 {e['counts'][who]}")
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            note("row", f"{key}: {exc!r}")
    # 이름표 수
    try:
        for s in SEED_SET_ORDER:
            for side in ("group", "fragment"):
                labels = [e[f"{side}_label"] for k, e in expect.items() if k[0] == "pair" and k[2] == s]
                want = {label: labels.count(label) for label in LABELS}
                if summary["label_counts"][f"{s}_{side}"] != want:
                    note("label_counts", f"{s} {side}")
    except (KeyError, TypeError) as exc:
        note("label_counts", repr(exc))
    # 결정 62 판정 표(쌍마다 하나, PAIRS 순서) — 감사가 다시 붙인 독립 seed 묶음 이름표에서 따로 판정
    try:
        want_j = []
        for p in PAIRS:
            e = expect[("pair", p["pair"], "independent", p["condition"], p["item"], p["reference"])]
            want_j.append(dict(pair=p["pair"], condition=p["condition"], item=p["item"], reference=p["reference"],
                               independent_group_label=e["group_label"], judgment=_a_judgment(e["group_label"])))
        if summary.get("judgments") != want_j:
            note("judgment", f"판정 표: 요약 {summary.get('judgments')!r} 대 감사 {want_j!r}")
    except KeyError as exc:
        note("judgment", repr(exc))
    # 맞바꿈 항목 표
    try:
        items = {(it["item"], it["seed_set"]): it for it in summary["tradeoff"]["items"]}
        if set(items) != {(i, s) for i in TRADEOFF_ITEMS for s in SEED_SET_ORDER}:
            note("tradeoff", "항목 집합")
        for (item, s), it in items.items():
            for side, field in (("group", "group_p95_us"), ("fragment", "fragment_p95_us")):
                xs = series(s, TRADEOFF_CONDITION, item, field)
                est = _a_ci(xs)
                if not all(_a_close(a, b) for a, b in zip((it[side]["mean"], *it[side]["ci95"]), est)) or \
                        len(it[side]["values"]) != len(xs) or \
                        not all(_a_close(a, b) for a, b in zip(it[side]["values"], xs)):
                    note("tradeoff", f"{item} {s} {side}")
            if it["counts"] != counts(s, TRADEOFF_CONDITION, item) or it["seeds"] != SEED_SETS[s] or \
                    it["item_name"] != cf.NAMES.get(item, item):
                note("tradeoff", f"{item} {s} 개수·seed·이름")
    except (KeyError, TypeError) as exc:
        note("tradeoff", repr(exc))
    # 한 벌: 동반 파일 SHA와 다시 만든 바이트
    companions = summary.get("companion_sha256", {})
    try:
        body = dict(summary)
        body.pop("companion_sha256", None)
        regenerated = {ITEMS_CSV: csv_text(body["rows"]).encode("utf-8"), SUMMARY_MD: markdown(body).encode("utf-8")}
        for name, data in regenerated.items():
            on_disk = (summary_dir / name).read_bytes()
            if hashlib.sha256(on_disk).hexdigest() != companions.get(name):
                note("companion", f"{name}: SHA가 summary.json의 동반 SHA와 다르다(한 벌이 아님)")
            if on_disk != data:
                note("companion", f"{name}: summary.json에서 다시 만든 것과 바이트가 다르다")
    except (KeyError, TypeError, OSError, IndexError, AttributeError, ValueError) as exc:
        note("companion", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, decision=DECISION, status=status, audited_utc=cs.utc_now(),
                 interpreter=cs.interpreter(), screen_plan_sha=sources["selection"]["sha"],
                 followup_plan_sha=sources["independent"]["sha"], recomputed_records=len(mine),
                 recomputed_rows=len(expect), findings=findings)
    cs.atomic_json(report or summary_dir / AUDIT_JSON, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 59 — 16000 B 묶음 완료 지연(기존 기록, 새 시뮬레이션 없음)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
        s.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(tasks/·rl_series/, 읽기만)")
        s.add_argument("--followup-plan", required=True, type=Path, help="후속 plan.json (읽기만)")
        s.add_argument("--followup-output", required=True, type=Path, help="후속 결과 폴더(tasks/·rl_series/, 읽기만)")
        s.add_argument("--summary-dir", required=True, type=Path, help="summary.json·items.csv·summary.md 폴더")
        if name == "audit":
            s.add_argument("--report", type=Path, help="감사 보고(기본 <summary-dir>/audit.json)")
    args = parser.parse_args(argv)
    if args.command == "summarize":
        value = summarize(args.screen_plan, args.screen_output, args.followup_plan, args.followup_output,
                          args.summary_dir)
        print(json.dumps(dict(records=len(value["records"]), rows=len(value["rows"]), labels={
            f"{r['pair']}/{r['seed_set']}": r["group_label"] for r in value["rows"] if r["part"] == "pair"},
            decision62={j["pair"]: j["judgment"] for j in value["judgments"]}), ensure_ascii=False))
        return 0
    code, value = audit(args.screen_plan, args.screen_output, args.followup_plan, args.followup_output,
                        args.summary_dir, args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
