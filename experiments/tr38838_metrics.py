"""결정 71·73·102 — 조각 수가 프레임마다 다른 트래픽의 프레임 지표(프레임 완료 지연·PDB 만족률).

프레임 완료 지연 (결정 73의 필수 보조 지표를 프레임 단위로 일반화)
------------------------------------------------------------------
정의는 결정 32 보고 §5 / `s3_spread_measure._group_diagnostics` 그대로다:
- 프레임 완료 지연 = epoch(프레임 발생 시각)부터 그 프레임의 **모든 조각이 성공**할 때까지.
- 모집단 = epoch ≥ 워밍업 끝, 조각 전부 투입, 조각 전부 성공(성공 조건부). 종료 때 아직 성공하지 않은 조각이 있는 프레임(종료 미완료)과
  일부 조각이 투입되지 않은 프레임(부분 투입)은 분위수에 넣지 않고 개수·조각 수·최대 경과(끝 − epoch)를 따로 싣는다.
- 통계 = 최악 VO STA p95: STA별 선형 보간 p95(`pedca_sim.metrics.percentile`) 중 최댓값(`harness.kpi.worst_sta_percentile`).

`frame_diagnostics`는 `_group_diagnostics`의 본문을 **줄 단위로 같게** 옮기고 두 곳만 일반화했다: (1) 프레임마다 기대 조각 수
(`expected_fragments` — 정수면 모든 프레임 같은 수, 사전이면 (STA, 프레임 id)별) (2) 선택적 epoch 상한(`epoch_end_us`, 구간별 집계용 —
None이면 원래와 같다). 기존 함수를 고치지 않고 옮긴 이유: `s3_spread_measure.py`는 S3 상한·RL 평가·규칙 기준선 계획의 소스 SHA에 들어
있어 고치면 끝난 계획을 다시 돌릴 수 없다(`tr38838_inputs` 모듈 독스트링). 11조각 16000 B 데이터에서 `_group_diagnostics`와 **정확히
같은 값**을 내는 것을 `tests/test_tr38838_traffic.py`가 합성 자료와 실제 짧은 에피소드로 고정한다.

FIFO 색인(`by_sta`의 레코드 순서 = 성공 목록 순서)으로 짝짓는 정의라 VO 폐기가 있으면 쓸 수 없다 — 기존 파이프라인과 같이 그때는
None과 이유를 남긴다(`frame_metrics`).

PDB 만족률 (결정 102 보조 지표 — 정의는 **결정 109**(2026-11-10, 정의안 그대로 확정))
-----------------------------------------------------------------------------------
- 코호트 = epoch ∈ [워밍업 끝, 에피소드 끝 − PDB)인 프레임 — 결과(만족 여부)를 실행 안에서 끝까지 알 수 있는 프레임만. 구간별
  집계는 epoch가 속한 구간 [구간 시작, min(구간 끝, 에피소드 끝 − PDB))(첫 구간의 시작은 워밍업 끝 — 하네스 구간과 같다).
- 만족 = 그 프레임의 **모든 조각이 epoch + PDB 이하**에 성공. 폐기된 조각이나 끝까지 전달되지 않은 조각이 있으면 불만족.
- 보고: STA별 만족률, 최악 STA 만족률, 만족률 ≥ 목표(99 %)인 STA 비율, 합산 만족률(만족 프레임 합 / 코호트 합). 측정 구간 전체와
  구간별 둘 다. 불만족은 원인(늦음·폐기·미전달)별로 센다.
- 조각 → 프레임 짝짓기는 FIFO 색인이 아니라 (STA, 큐 투입 시각, 바이트)의 다중집합 대조다(`frame_outcomes`) — 폐기가 있어도 정의된다.
  묶음 도착이면 한 프레임의 조각이 같은 투입 시각을 갖고, 서로 다른 프레임은 투입 시각이 다르다(같은 STA에서 프레임은 한 틱에 하나).
  같은 프레임 안의 같은 바이트 조각은 서로 바뀌어도 프레임 단위 결과가 같다.
- 부분 투입 프레임(묶음 도착에서는 생기지 않는다)은 코호트에서 빼고 개수만 싣는다.
- 주 PDB는 30 ms(TR Table 5.5.2.1-1 기본, 결정 102). 결정 109로 같은 정의의 **보조 PDB 10 ms**(같은 표의 선택 값 10/15/60 ms 중 10)를
  같은 실행에서 함께 계산한다(`frame_metrics(aux_pdb_us=…)` → `pdb_aux_whole`·`pdb_aux_by_phase`). 두 PDB는 코호트 상한(끝 − PDB)과
  만족 문턱(epoch + PDB)만 각자의 값을 쓰고 나머지(코호트 시작·구간·짝짓기·불만족 원인)는 같다.

이 모듈은 시뮬레이터를 부르지 않는다(입력은 기록·포착 값). 표준 라이브러리와 `pedca_sim.metrics`·`harness.kpi`만 쓴다.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from pedca_sim.harness.kpi import worst_sta_percentile
from pedca_sim.metrics import percentile


# ======================================================================
# 프레임 완료 지연 — `_group_diagnostics`의 일반화
# ======================================================================
def _expected(expected_fragments, sta_id, frame_id) -> int:
    if isinstance(expected_fragments, int):
        return expected_fragments
    return expected_fragments[(sta_id, frame_id)]


def frame_diagnostics(by_sta, successes, partial_groups, warmup_us, *, expected_fragments=11, id_key="group_id",
                      epoch_end_us=None):
    """`s3_spread_measure._group_diagnostics`와 같은 정의·같은 키의 결과(모듈 독스트링). 기본 인자면 그 함수와 같은 값이다.

    Args:
        by_sta: STA → 그 STA의 입력 레코드(FIFO 순서, 워밍업 이전 포함).
        successes: STA → FIFO 순서의 성공 목록(`success_us` 키).
        partial_groups: 부분 투입 프레임 기록(`unenqueued_fragments` 키) — 개수·합만 싣는다.
        expected_fragments: 프레임의 기대 조각 수 — 정수(16000 B는 11) 또는 {(sta_id, frame_id): 수}.
        id_key: 레코드의 프레임 id 키(16000 B 기록은 `group_id`, TR 38.838 기록은 `frame_id`).
        epoch_end_us: None이면 상한 없음(원래 정의). 정수면 epoch < 그 값인 프레임만(구간별 집계).
    """
    complete, unfinished, unfinished_fragments = 0, 0, 0
    per_sta = {}
    for sta_id, records in by_sta.items():
        groups = defaultdict(list)
        for index, row in enumerate(records):
            if row["epoch_us"] >= warmup_us and (epoch_end_us is None or row["epoch_us"] < epoch_end_us):
                groups[row[id_key]].append((index, row["epoch_us"]))
        per_sta[sta_id] = delays = []
        for frame_id, group in groups.items():
            need = _expected(expected_fragments, sta_id, frame_id)
            if len(group) != need:
                continue
            end_index, epoch = group[-1]
            missing = min(need, end_index + 1 - len(successes[sta_id]))
            if missing > 0:
                unfinished += 1
                unfinished_fragments += missing
            else:
                complete += 1
                delays.append(successes[sta_id][end_index]["success_us"] - epoch)
    worst, _ = worst_sta_percentile(per_sta, 95)
    return dict(
        partial_groups=len(partial_groups),
        partial_unenqueued_fragments=sum(r["unenqueued_fragments"] for r in partial_groups),
        partial_group_records=partial_groups, cohort_full_groups=complete + unfinished,
        completed_groups=complete, unfinished_groups=unfinished, unfinished_fragments=unfinished_fragments,
        group_completion_p95_by_sta_us={sta: percentile(delays, 95) for sta, delays in per_sta.items()},
        worst_sta_group_completion_p95_us=worst,
    )


def unfinished_max_age(by_sta, successes, warmup_us, episode_us, *, expected_fragments=11, id_key="group_id",
                       epoch_end_us=None):
    """종료 미완료 프레임(모집단 조건 중 '모두 성공'만 빠진 것)의 최대 경과 = 끝 − epoch(µs). 없으면 None.

    `group_completion._unfinished_max_age`와 같은 정의(같은 FIFO 색인 판정), 기대 조각 수와 epoch 상한만 일반화했다.
    """
    ages = []
    for sta_id, rows in by_sta.items():
        groups = {}
        for index, row in enumerate(rows):
            if row["epoch_us"] >= warmup_us and (epoch_end_us is None or row["epoch_us"] < epoch_end_us):
                groups.setdefault(row[id_key], []).append((index, row["epoch_us"]))
        for frame_id, members in groups.items():
            if (len(members) == _expected(expected_fragments, sta_id, frame_id)
                    and members[-1][0] >= len(successes[sta_id])):
                ages.append(episode_us - members[-1][1])
    return max(ages) if ages else None


def expected_fragments_of(frames) -> dict:
    """프레임 레코드(`tr38838_inputs.input_data`의 둘째 값) → {(sta_id, frame_id): 조각 수}."""
    return {(f["sta_id"], f["frame_id"]): f["n_fragments"] for f in frames}


# ======================================================================
# 조각 결과 → 프레임 (FIFO 색인 없이)
# ======================================================================
def _pair(row) -> tuple[int, int]:
    """(투입 시각, 바이트) — dict(`enqueue_us`·`size_bytes`) 또는 (투입, 바이트[, …]) 튜플."""
    if isinstance(row, dict):
        return row["enqueue_us"], row["size_bytes"]
    return row[0], row[1]


def frame_outcomes(records, successes, dropped, queued, *, id_key="frame_id") -> dict:
    """프레임별 조각 결과 {(sta_id, frame_id): dict(n, success_us=[...], dropped, queued)}.

    짝짓기 = (STA, 투입 시각) → 프레임(입력 레코드에서), 그리고 STA마다 (투입, 바이트) 다중집합이 입력 = 성공 + 폐기 + 큐여야 한다(아니면
    ValueError — 기록과 시뮬레이터가 다르다는 뜻). 같은 (STA, 투입 시각)에 두 프레임이 있으면 짝이 모호하므로 ValueError.

    Args:
        successes: STA → [dict(enqueue_us, size_bytes, success_us)] (순서 무관).
        dropped: STA → [(투입, 바이트)] 또는 dict 목록 — 재시도 한도·수명 폐기 모두.
        queued: STA → [(투입, 바이트)] 또는 dict 목록 — 에피소드 끝에 큐에 남은 것(전송 중 포함).
    """
    frame_of, out = {}, {}
    expected = defaultdict(Counter)
    for row in records:
        sta, enqueue = row["sta_id"], row["enqueue_us"]
        key = (sta, row[id_key])
        if frame_of.setdefault((sta, enqueue), key) != key:
            raise ValueError(f"STA {sta}: 투입 시각 {enqueue}에 두 프레임 — 짝짓기 모호")
        item = out.setdefault(key, dict(n=0, success_us=[], dropped=0, queued=0))
        item["n"] += 1
        expected[sta][(enqueue, row["size_bytes"])] += 1
    observed = defaultdict(Counter)
    for name, table in (("success", successes), ("dropped", dropped), ("queued", queued)):
        for sta, rows in table.items():
            for row in rows:
                pair = _pair(row)
                observed[sta][pair] += 1
                key = frame_of.get((sta, pair[0]))
                if key is None:
                    raise ValueError(f"STA {sta}: 입력에 없는 투입 시각 {pair[0]}({name})")
                if name == "success":
                    out[key]["success_us"].append(row["success_us"])
                else:
                    out[key][name] += 1
    for sta in set(expected) | set(observed):
        if expected[sta] != observed[sta]:
            raise ValueError(f"STA {sta}: 입력 조각과 성공·폐기·큐의 다중집합이 다르다")
    return out


# ======================================================================
# PDB 만족률 (결정 109)
# ======================================================================
def pdb_satisfaction(frames, outcomes, ranges, *, episode_us, pdb_us, target, partial=frozenset()) -> dict:
    """구간(`ranges`)마다 PDB 만족률(모듈 독스트링의 정의 — 결정 109). 반환 {구간 이름: 결과}.

    Args:
        frames: 프레임 레코드(sta_id, frame_id, epoch_us).
        outcomes: `frame_outcomes`의 결과.
        ranges: [dict(label, start_us, end_us, sta_ids)] — epoch로 프레임을 배정하는 반열린 구간과 그 구간의 VO 모집단.
        partial: 부분 투입 프레임 키 {(sta_id, frame_id)} — 코호트에서 뺀다.
    """
    result = {}
    horizon = episode_us - pdb_us
    for rng in ranges:
        start, stop = rng["start_us"], min(rng["end_us"], horizon)
        population = tuple(rng["sta_ids"])
        per = {sta: dict(cohort=0, satisfied=0, late=0, dropped=0, undelivered=0) for sta in population}
        excluded_partial = 0
        for f in frames:
            if not start <= f["epoch_us"] < stop:
                continue
            key = (f["sta_id"], f["frame_id"])
            if key in partial:
                excluded_partial += 1
                continue
            if f["sta_id"] not in per:
                raise ValueError(f"{rng['label']}: 모집단 밖 STA {f['sta_id']}의 프레임")
            o, row = outcomes[key], per[f["sta_id"]]
            row["cohort"] += 1
            if o["dropped"]:
                row["dropped"] += 1
            elif o["queued"] or len(o["success_us"]) != o["n"]:
                row["undelivered"] += 1
            elif max(o["success_us"]) - f["epoch_us"] > pdb_us:
                row["late"] += 1
            else:
                row["satisfied"] += 1
        rates = {sta: (r["satisfied"] / r["cohort"] if r["cohort"] else None) for sta, r in per.items()}
        measured = [sta for sta in population if rates[sta] is not None]
        worst_sta = min(measured, key=lambda s: rates[s]) if measured else None
        cohort = sum(r["cohort"] for r in per.values())
        satisfied = sum(r["satisfied"] for r in per.values())
        result[rng["label"]] = dict(
            start_us=start, end_us=stop, sta_ids=list(population), pdb_us=pdb_us, target=target,
            per_sta={sta: dict(per[sta], rate=rates[sta]) for sta in population},
            worst_sta_rate=None if worst_sta is None else rates[worst_sta], worst_sta=worst_sta,
            fraction_sta_meeting_target=(sum(rates[s] >= target for s in measured) / len(measured)) if measured else None,
            sta_without_cohort=[sta for sta in population if rates[sta] is None],
            pooled_rate=satisfied / cohort if cohort else None,
            cohort_frames=cohort, satisfied_frames=satisfied,
            unsatisfied=dict(late=sum(r["late"] for r in per.values()),
                             dropped=sum(r["dropped"] for r in per.values()),
                             undelivered=sum(r["undelivered"] for r in per.values())),
            excluded_partial_frames=excluded_partial,
        )
    return result


# ======================================================================
# 묶음 — 한 실행의 프레임 지표
# ======================================================================
def frame_metrics(records, frames, successes, queued, dropped, *, phases, warmup_us, episode_us, pdb_us, target,
                  id_key="frame_id", partial_groups=(), aux_pdb_us=None) -> dict:
    """한 실행의 프레임 지표 묶음 — 측정 구간 전체와 구간별.

    Args:
        records·frames: `tr38838_inputs.input_data`의 두 값(워밍업 이전 포함).
        successes: STA → FIFO 순서의 성공 목록(dict: enqueue_us, size_bytes, success_us). `cwds_screen._capture`의 `vo`에서 만든다.
        queued·dropped: STA → (투입, 바이트) 목록.
        phases: [dict(label, start_us, end_us, sta_ids)] — 하네스 구간(첫 구간 시작 = 워밍업 끝).
        aux_pdb_us: None이면 보조 PDB 없음(결과 키도 없음). 정수면 같은 정의·같은 목표로 그 PDB도 계산해 `pdb_aux_whole`·
            `pdb_aux_by_phase`에 싣는다(결정 109 — 보조 10 ms). 주 PDB 키(`pdb_whole`·`pdb_by_phase`)는 그대로다.
    반환: frame_completion(전체, 폐기가 있으면 None + note), frame_completion_by_phase, pdb(전체·구간별), [보조 pdb], counts.
    """
    # 모집단 = 구간 VO STA의 합집합. 그 밖 STA(정적 VO4의 5–12 등)는 입력·결과가 비어 있어야 한다 — 빈 STA를 넣으면 최악 STA p95가
    # NaN이 되므로(`worst_sta_percentile`) 빼되, 비어 있지 않으면 거부한다.
    population = sorted({sta for p in phases for sta in p["sta_ids"]})
    by_sta = {sta: [] for sta in population}
    for row in records:
        if row["sta_id"] not in by_sta:
            raise ValueError(f"구간 모집단 밖 STA {row['sta_id']}의 입력")
        by_sta[row["sta_id"]].append(row)
    for table in (successes, queued, dropped):
        for sta, rows in table.items():
            if sta not in by_sta and rows:
                raise ValueError(f"구간 모집단 밖 STA {sta}의 결과")
    expected = expected_fragments_of(frames)
    outcomes = frame_outcomes(records, successes, dropped, queued, id_key=id_key)
    partial = frozenset((g["sta_id"], g.get(id_key, g.get("group_id"))) for g in partial_groups)
    any_drop = any(dropped.get(sta) for sta in dropped)
    completion = by_phase = None
    note = None
    if any_drop:
        note = "VO drops present: FIFO reconstruction (frame completion) not possible"
    else:
        # FIFO 색인 정의의 전제: 성공 목록이 입력 순서의 앞부분이다(`_check_fifo`와 같은 조건, 여기서 다시 본다).
        for sta, rows in by_sta.items():
            done = successes.get(sta, [])
            if [_pair(r) for r in done] != [_pair(r) for r in rows[:len(done)]]:
                raise ValueError(f"STA {sta}: 성공 목록이 입력 FIFO 순서의 앞부분이 아니다")
        succ = {sta: successes.get(sta, []) for sta in by_sta}
        completion = frame_diagnostics(by_sta, succ, list(partial_groups), warmup_us, expected_fragments=expected,
                                       id_key=id_key)
        completion["unfinished_max_age_us"] = unfinished_max_age(by_sta, succ, warmup_us, episode_us,
                                                                 expected_fragments=expected, id_key=id_key)
        by_phase = {}
        for p in phases:
            sub = {sta: by_sta[sta] for sta in p["sta_ids"]}
            d = frame_diagnostics(sub, succ, [], p["start_us"], expected_fragments=expected, id_key=id_key,
                                  epoch_end_us=p["end_us"])
            by_phase[p["label"]] = dict(
                worst_sta_frame_completion_p95_us=d["worst_sta_group_completion_p95_us"],
                frame_completion_p95_by_sta_us=d["group_completion_p95_by_sta_us"],
                completed_frames=d["completed_groups"], unfinished_frames=d["unfinished_groups"],
                unfinished_fragments=d["unfinished_fragments"],
                unfinished_max_age_us=unfinished_max_age(sub, succ, p["start_us"], episode_us,
                                                         expected_fragments=expected, id_key=id_key,
                                                         epoch_end_us=p["end_us"]))
    whole = dict(label="whole", start_us=warmup_us, end_us=episode_us, sta_ids=population)
    pdb = pdb_satisfaction(frames, outcomes, [whole, *phases], episode_us=episode_us, pdb_us=pdb_us,
                           target=target, partial=partial)
    aux = {}
    if aux_pdb_us is not None:
        if isinstance(aux_pdb_us, bool) or not isinstance(aux_pdb_us, int) or aux_pdb_us <= 0:
            raise ValueError(f"보조 PDB는 양의 정수(µs)여야 한다: {aux_pdb_us!r}")
        a = pdb_satisfaction(frames, outcomes, [whole, *phases], episode_us=episode_us, pdb_us=aux_pdb_us,
                             target=target, partial=partial)
        aux = dict(pdb_aux_whole=a.pop("whole"), pdb_aux_by_phase=a)
    return dict(
        frame_completion=completion, frame_completion_by_phase=by_phase, frame_completion_note=note,
        pdb_whole=pdb.pop("whole"), pdb_by_phase=pdb, **aux,
        counts=dict(frames=len(frames), fragments=len(records),
                    frames_after_warmup=sum(f["epoch_us"] >= warmup_us for f in frames),
                    dropped_fragments=sum(len(v) for v in dropped.values()),
                    queued_fragments=sum(len(v) for v in queued.values())),
        definitions=dict(
            frame_completion="epoch -> all fragments succeeded; cohort epoch >= warm-up, fully enqueued, success-"
                             "conditional; worst-VO-STA linear p95 (s3_spread_measure._group_diagnostics, generalized "
                             "to per-frame fragment counts)",
            pdb_satisfaction="decision 109 definition: cohort epoch in [start, min(end, episode - PDB)); "
                             "satisfied = every fragment succeeded at or before epoch + PDB; drop or undelivered = "
                             "unsatisfied; per-STA rate, worst STA, fraction of STAs >= target, pooled; primary PDB "
                             "30 ms (decision 102), auxiliary PDB (pdb_aux_*) same definition (decision 109)"),
    )
