"""experiments/group_completion.py — 결정 59 묶음 완료 지연(기존 기록에서 계산) 계산·감사의 회귀 검사.

1. 사전 등록 정의: 비교쌍 = 결정 59(C1–C4), 맞바꿈 쌍, seed 묶음, 감사 상수 = 측정 부품·통계 상수, 표준 라이브러리 import
2. 실제 짧은 실행(선별 `measure` 경로, 펼쳐 넣기·한꺼번에) — 자기 점검 통과, 묶음 p95 = 기록 E·F 값, 조각 p95 = 주 지표
3. 측정 모듈 `_group_diagnostics`와 같음 — 실제 S3 짧은 실행(부분 투입·종료 미완료 포함)과 합성 S3 입력, 따로 센 값과도
4. 정렬 검사 — 일부러 어긋난 배열(수·투입·순서·폐기·성공 순서·범위·STA 집합·다른 seed·STA id 밀림·워밍업 전 잘림·
   옛 꼬리 자르기 없음)을 분명한 오류로 거부, 한꺼번에의 같은 투입 시각은 모호함이 없음
5. 조각 p95 자기 점검 — 주 지표·입력 SHA·measurement·RL 식별·측정 모듈 값이 다르면 거부, 배열이 없어도 기록 이름과 함께 멈춤
6. CI(seed 3개 t df 2, 5개 t df 4)·이득 %·결정 51 이름표 넷·맞바꿈 무분류, 결정 62 판정(이름표 넷 각각, 독립 seed만)
7. summarize → audit 전 과정(짧은 시간 축 합성 기록 + 실제 기록 하나): 이름표 넷, 결정 62 판정, 한 벌, PASS, 변조 검출
   (한 벌을 동반 SHA까지 맞춰 다시 쓴 변조 포함), CPython 전용 거부

2026-11-05 깨뜨리기 패스에서 더한 시험: 일관되게 다시 쓴 요약 변조, 출처 '계획에 없음', 정렬 경로 셋,
한꺼번에 모호함, 배열 없음, 이득 % 부호, 결정 62.
"""
from __future__ import annotations

import contextlib
import copy
import gzip
import json
import math
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experiments import cwds_followup as cf
from experiments import cwds_screen as cs
from experiments import group_completion as gc
from experiments.burst_spread_inputs import FRAGMENT_BYTES, SPREAD_OFFSETS_US, TAIL_US, input_records
from experiments.burst_spread_measure import digest, reconstruct

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"


# ----------------------------------------------------------------------
# 1. 정의
# ----------------------------------------------------------------------
def test_pairs_are_exactly_decision59():
    """결정 59: M1 − M4(VO12·BE12·VO12·BE0 펼쳐 넣기), M2 − M6(VO4·BE12 펼쳐 넣기), M2 − M8(VO12·BE12 한꺼번에)."""
    want = [("C1", "16000B-vo12_be12-spread", "a2_cw7-7_ds2_p1_q2", "a2_cw7-7_ds0_p1_q2"),
            ("C2", "16000B-vo12_be0-spread", "a2_cw7-7_ds2_p1_q2", "a2_cw7-7_ds0_p1_q2"),
            ("C3", "16000B-vo4_be12-spread", "a2_cw3-7_ds2_p4_q1", "a2_cw3-7_ds0_p4_q1"),
            ("C4", "16000B-vo12_be12-burst", "a2_cw3-7_ds2_p4_q1", "a2_cw7-7_ds0_p4_q1")]
    assert [(p["pair"], p["condition"], p["item"], p["reference"]) for p in gc.PAIRS] == want
    assert gc.TRADEOFF_CONDITION == "16000B-vo12_be12-spread"
    assert gc.TRADEOFF_PAIRS == [["a2_cw7-7_ds0_p1_q3", cs.M4], [cf.M1, "a2_cw7-7_ds0_p1_q3"]]
    assert gc.SEED_SETS == {"selection": [1, 2, 3], "independent": [4, 5, 6, 7, 8]}
    assert len(gc.required_items()) == 9 and len(set(gc.required_items())) == 9
    # 필요한 기록이 두 계획에 모두 있다(선별 본실험, 후속 C)
    screen = {(t["condition"], t["item"]) for t in cs.enumerate_tasks() if t["kind"] == "production"}
    follow = {(t["condition"], t["item"], t["seed"]) for t in cf.enumerate_tasks("v2") if t["group"] == "indep"}
    assert set(gc.required_items()) <= screen
    assert {(c, i, s) for c, i in gc.required_items() for s in gc.SEED_SETS["independent"]} <= follow
    assert gc.LABELS == ("재현", "방향만", "불확정", "반대")


def test_audit_constants_match_measurement_and_statistics_sources():
    assert gc._A_FRAGMENT_BYTES == FRAGMENT_BYTES
    assert tuple(gc._A_SPREAD_STEP_US * j for j in range(11)) == SPREAD_OFFSETS_US
    assert gc._A_SPREAD_STEP_US * 10 == TAIL_US
    assert gc._A_T == {3: cs.T95_DF2, 5: cf.T95_DF4}
    rows = list(input_records(3, 2, "spread", episode_us=200_000, warmup_us=0))
    assert gc._a_digest(rows) == digest(rows)
    from pedca_sim.metrics import percentile
    for values in ([5], [1, 2], [3, 1, 2, 9, 7], list(range(37)), [10 * i * i for i in range(101)]):
        assert gc._a_p95(values) == percentile(values, 95)
    d = gc.design()
    assert "epoch cohort" in d["population_name"] and "success-time windows" in d["population_name"]
    assert "seed" in d["statistical_unit"] and "never" in d["statistical_unit"]
    assert "success-conditional" in d["conditional"]


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.group_completion; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy', 'experiments.s3', "
            "'experiments.burst'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


# ----------------------------------------------------------------------
# 2. 실제 짧은 실행(선별 measure 경로)
# ----------------------------------------------------------------------
def shrink(task, episode_us=200_000, warmup_us=100_000):
    return dict(task, episode_us=episode_us, warmup_us=warmup_us)


def screen_task(condition, item, seed=1):
    return next(t for t in cs.enumerate_tasks() if t["kind"] == "production" and
                (t["condition"], t["item"], t["seed"]) == (condition, item, seed))


REAL = {"spread-vo4": ("16000B-vo4_be12-spread", cs.M6), "burst-vo12": ("16000B-vo12_be12-burst", cs.BUNDLE)}
_CACHE = {}


def real(name):
    """(작업, 완료 기록 모양, RL 부가 내용) — `cwds_screen.measure` 그대로, 200 ms(워밍업 100 ms)."""
    if name not in _CACHE:
        task = shrink(screen_task(*REAL[name]))
        result, rl, _ = cs.measure(task)
        record = dict(result=result, result_sha=cs.sha(cs.canonical(result)),
                      rl_series=dict(sha256=cs.sha(cs.gzip_json_bytes(rl))))
        _CACHE[name] = (task, record, rl)
    task, record, rl = _CACHE[name]
    return copy.deepcopy(task), copy.deepcopy(record), copy.deepcopy(rl)


@pytest.mark.parametrize("name", sorted(REAL))
def test_real_run_group_completion_equals_record_and_measure(name):
    task, record, rl = real(name)
    out = gc.analyze_record("selection", task, record, rl)
    m = record["result"]["measurement"]
    assert out["fragment_p95_us"] == out["record_primary_us"] == record["result"]["primary"]["value_us"]
    assert out["group_p95_us"] == record["result"]["secondary"]["group_completion_p95_us"] == \
        m["worst_sta_group_completion_p95_us"]
    assert out["group_p95_by_sta_us"] == m["group_completion_p95_by_sta_us"]
    assert (out["complete_groups"], out["unfinished_groups"], out["unfinished_fragments"]) == (
        m["completed_groups"], m["unfinished_groups"], m["unfinished_fragments"])
    assert out["cohort_full_groups"] == out["complete_groups"] + out["unfinished_groups"]
    assert out["partial_groups"] == out["partial_unenqueued_fragments"] == 0  # 정적 입력은 구조적으로 0
    assert out["input_fragments"] == len(rl["fragments"]["sta_id"])
    assert all(out["checks"].values())
    assert out["group_p95_by_sta_us"][str(out["group_worst_sta"])] == out["group_p95_us"]
    # 감사의 따로 쓴 계산(블록 구조에서 소속을 세움)도 같은 값
    value, problems = gc._a_record(task, record, rl, task["arrival"])
    assert problems == []
    for k in ("fragment_p95_us", "group_p95_us", "group_worst_sta", "complete_groups", "unfinished_groups",
              "unfinished_fragments", "cohort_full_groups", "unfinished_max_age_us", "partial_groups",
              "partial_unenqueued_fragments", "input_fragments", "group_p95_by_sta_us"):
        assert value[k] == out[k], k
    if name == "spread-vo4":  # 이 짧은 실행에는 종료 미완료 묶음이 있다 — 최대 경과가 실린다
        assert out["unfinished_groups"] > 0 and out["unfinished_max_age_us"] > 0


# ----------------------------------------------------------------------
# 3. 측정 모듈 `_group_diagnostics`와 같음
# ----------------------------------------------------------------------
def arrays_from(successes, queues):
    """STA별 성공·큐 목록(S3 측정 기록 모양) → RL 조각 배열(`cwds_screen._vo_fragments`와 같은 순서)."""
    sta, enq, suc = [], [], []
    for sid in sorted(successes, key=int):
        for row in successes[sid]:
            sta.append(int(sid)), enq.append(row["enqueue_us"]), suc.append(row["success_us"])
        for row in queues.get(sid, []):
            sta.append(int(sid)), enq.append(row["enqueue_us"]), suc.append(-1)
    return dict(sta_id=sta, enqueue_us=enq, success_us=suc)


def brute_force(records, successes, warmup_us):
    """정의를 문자 그대로 따로 센 것: epoch ≥ 워밍업, 11조각 투입, 모두 성공 → 마지막 성공 − epoch."""
    from pedca_sim.metrics import percentile
    done = {}
    for sid, rows in successes.items():
        for row in rows:
            done.setdefault(sid, []).append(row["success_us"])
    by = {}
    for r in records:
        by.setdefault(r["sta_id"], []).append(r)
    per, counts = {}, dict(complete=0, unfinished=0, partial=0)
    for sid, rows in by.items():
        groups = {}
        for i, r in enumerate(rows):
            groups.setdefault(r["group_id"], []).append((i, r))
        per[sid] = []
        for members in groups.values():
            if len(members) < 11:
                counts["partial"] += 1
                continue
            epoch = members[0][1]["epoch_us"]
            if epoch < warmup_us:
                continue
            ends = [done[sid][i] if i < len(done.get(sid, [])) else None for i, _ in members]
            if None in ends:
                counts["unfinished"] += 1
            else:
                counts["complete"] += 1
                per[sid].append(max(ends) - epoch)
    return {sid: percentile(v, 95) for sid, v in per.items()}, counts


@pytest.mark.skipif(not CPYTHON, reason="시간 절약 — 실제 S3 실행은 CPython 스위트에서 한 번")
def test_definition_equals_measure_on_real_s3_run():
    """측정 모듈 자신의 S3 짧은 실행(600 ms, 워밍업 100 ms, 12초 경계 대신 400 ms에 끝나는 VO 8대 → 부분 투입)의 원자료를
    RL 배열 모양으로 바꿔 넣으면, 이 모듈의 정렬·부분 투입·측정 모듈 호출이 측정 기록의 `group_diagnostics`와 정확히 같다."""
    from experiments.burst_spread import CANDIDATES
    from experiments.s3_spread_measure import run_one
    # seed 7: 2026-11-23 표준 타이밍(결정 126, 127, 130)에서 옛 seed 14는 미완료 묶음이 0이라(부분 4, 미완료 0) 아래 전제
    # "두 경우가 실제로 들어 있다"가 깨진다. seed 1–8을 실측해(적대적 검증 2026-11-23) 둘 다 가장 많은 7(부분 5, 미완료 2)로 바꿨다.
    task = dict(task_id="test", stage="selection", scenario="S3a", policy=CANDIDATES[0], seed=7,
                schedule=[CANDIDATES[0]] * 3, episode_us=600_000, warmup_us=100_000)
    out = run_one(task, window_us=100_000, instrument=False)
    want = out["group_diagnostics"]
    assert want["partial_groups"] > 0 and want["unfinished_groups"] > 0  # 두 경우가 실제로 들어 있다
    records = out["input_records"]
    by_sta, successes, diag = gc.measure_group_completion(
        records, arrays_from(out["success_records"], out["queue_records"]), 600_000, 100_000)
    for k in ("partial_groups", "partial_unenqueued_fragments", "cohort_full_groups", "completed_groups",
              "unfinished_groups", "unfinished_fragments", "worst_sta_group_completion_p95_us"):
        assert diag[k] == want[k], k
    assert {str(k): v for k, v in diag["group_completion_p95_by_sta_us"].items()} == \
        want["group_completion_p95_by_sta_us"]
    assert [{k: v for k, v in g.items() if k != "active_end_us"} for g in want["partial_group_records"]] == \
        gc.partial_groups_of(records)
    per, counts = brute_force(records, successes, 100_000)
    assert per == diag["group_completion_p95_by_sta_us"]
    assert (counts["complete"], counts["unfinished"], counts["partial"]) == (
        diag["completed_groups"], diag["unfinished_groups"], diag["partial_groups"])


def synthetic_successes(records, delay, episode_us, extra_last=0):
    """입력마다 성공 = 투입 + delay(마지막 조각은 + extra_last), STA마다 FIFO로 줄지 않게, 끝을 넘으면 그 뒤 전부 미완료."""
    out, last, cut = {}, {}, set()
    for r in records:
        sid = r["sta_id"]
        out.setdefault(sid, [])
        t = max(r["enqueue_us"] + delay + (extra_last if r["fragment_id"] == 10 else 0), last.get(sid, -1))
        if sid in cut or t > episode_us:
            cut.add(sid)
            continue
        last[sid] = t
        out[sid].append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=t))
    return out


def fragments_of(records, successes):
    sta, enq, suc = [], [], []
    by = {}
    for r in records:
        by.setdefault(r["sta_id"], []).append(r)
    for sid in sorted(by):
        done = successes.get(sid, [])
        for i, r in enumerate(by[sid]):
            sta.append(sid), enq.append(r["enqueue_us"]), suc.append(done[i]["success_us"] if i < len(done) else -1)
    return dict(sta_id=sta, enqueue_us=enq, success_us=suc)


@pytest.mark.parametrize("scenario, delay", [("S3a", 12_000), ("S3a", 25_000), ("S3b", 18_000)])
def test_definition_equals_measure_on_synthetic_s3_inputs(scenario, delay):
    """측정 모듈 `_input_data`(활성 구간 끝의 부분 투입 포함) + 합성 성공 — 측정 모듈이 직접 만드는 인자로 부른 값과 같다."""
    from experiments.s3_spread_measure import VO_IDS, _group_diagnostics, _input_data, _phase_layout
    layout = _phase_layout(scenario, 600_000, 100_000, 100_000)
    records, partial = _input_data(15, layout, 600_000)
    successes = synthetic_successes(records, delay, 600_000)
    measure_by_sta = {sid: [r for r in records if r["sta_id"] == sid] for sid in VO_IDS}
    measured = _group_diagnostics(measure_by_sta, {sid: successes.get(sid, []) for sid in VO_IDS}, partial, 100_000)
    _, _, mine = gc.measure_group_completion(records, fragments_of(records, successes), 600_000, 100_000)
    for k in ("partial_groups", "partial_unenqueued_fragments", "cohort_full_groups", "completed_groups",
              "unfinished_groups", "unfinished_fragments"):
        assert mine[k] == measured[k], k
    assert mine["worst_sta_group_completion_p95_us"] == measured["worst_sta_group_completion_p95_us"]
    assert mine["group_completion_p95_by_sta_us"] == measured["group_completion_p95_by_sta_us"]
    assert mine["partial_group_records"] == [{k: v for k, v in g.items() if k != "active_end_us"} for g in partial]
    if scenario == "S3a":
        assert mine["partial_groups"] > 0


# ----------------------------------------------------------------------
# 4. 정렬 검사 — 일부러 어긋난 배열
# ----------------------------------------------------------------------
EP = 300_000


def base_static(seed=1, num_vo=3, arrival="spread"):
    records = list(input_records(seed, num_vo, arrival, episode_us=EP, warmup_us=0))
    successes = synthetic_successes(records, 20_000, EP)
    return records, fragments_of(records, successes)


def mutate(frags, fn):
    f = copy.deepcopy(frags)
    fn(f)
    return f


def first_index(frags, sta, kind="success"):
    for i, (s, t) in enumerate(zip(frags["sta_id"], frags["success_us"])):
        if s == sta and ((t >= 0) if kind == "success" else (t == -1)):
            return i
    raise KeyError(sta)


def test_alignment_accepts_the_true_arrays_for_spread_and_burst():
    for arrival in ("spread", "burst"):
        records, frags = base_static(arrival=arrival)
        by_sta, successes = gc.align(records, frags, EP)
        assert sorted(by_sta) == [1, 2, 3]
        assert sum(map(len, successes.values())) == sum(t >= 0 for t in frags["success_us"])
        assert -1 in frags["success_us"]  # 종료 미완료가 있는 경우도 정렬된다


def _drop_last_of_sta2(f):
    i = max(i for i, s in enumerate(f["sta_id"]) if s == 2)
    for k in f:
        del f[k][i]


def _extra_sta(f):
    for k, v in (("sta_id", 4), ("enqueue_us", 5), ("success_us", 6)):
        f[k].append(v)


def _shift_enqueue(f):
    f["enqueue_us"][first_index(f, 2) + 3] += 1


def _swap_fifo(f):
    i = first_index(f, 1) + 12  # 서로 다른 묶음의 두 조각 순서를 바꾼다
    for k in ("enqueue_us", "success_us"):
        f[k][i], f[k][i + 11] = f[k][i + 11], f[k][i]


def _drop_mark(f):
    f["success_us"][first_index(f, 1) + 5] = -2


def _success_after_queued(f):
    f["success_us"][first_index(f, 1) + 3] = -1  # 성공 사이에 미완료 표지 — 그 뒤 성공이 FIFO가 아니다


def _decreasing_success(f):
    i = first_index(f, 1) + 4
    f["success_us"][i + 1] = f["success_us"][i] - 1


def _success_before_enqueue(f):
    i = first_index(f, 2) + 11  # 두 번째 묶음 — 투입 시각이 0이 아니어서 −1 표지와 겹치지 않는다
    f["success_us"][i] = f["enqueue_us"][i] - 1


def _success_after_end(f):
    i = max(i for i, (s, t) in enumerate(zip(f["sta_id"], f["success_us"])) if s == 1 and t >= 0)
    f["success_us"][i] = EP + 1


def _interleaved_sta(f):
    i = first_index(f, 2)
    f["sta_id"][i] = 1
    f["sta_id"][i - 1] = 2


def _float_value(f):
    f["success_us"][first_index(f, 1)] += 0.5


def _short_array(f):
    f["success_us"].pop()


@pytest.mark.parametrize("fn, message", [
    (_drop_last_of_sta2, "조각 수 불일치"), (_extra_sta, "STA 집합 불일치"), (_shift_enqueue, "투입 시각 불일치"),
    (_swap_fifo, "투입 시각 불일치"), (_drop_mark, "폐기"), (_success_after_queued, "미완료\\(−1\\) 뒤에 성공"),
    (_decreasing_success, "FIFO 아님"), (_success_before_enqueue, "밖"), (_success_after_end, "밖"),
    (_interleaved_sta, "이어져 있지 않다|오름차순"), (_float_value, "정수가 아닌"), (_short_array, "길이 불일치"),
])
def test_alignment_rejects_deliberately_misaligned_arrays(fn, message):
    records, frags = base_static()
    with pytest.raises(ValueError, match=message):
        gc.align(records, mutate(frags, fn), EP)


def test_alignment_rejects_arrays_of_another_seed_or_arrival():
    records, _ = base_static(seed=1)
    _, other_seed = base_static(seed=2)
    with pytest.raises(ValueError, match="조각 수 불일치|투입 시각 불일치"):
        gc.align(records, other_seed, EP)
    _, burst = base_static(seed=1, arrival="burst")
    with pytest.raises(ValueError, match="조각 수 불일치|투입 시각 불일치"):
        gc.align(records, burst, EP)


def test_alignment_rejects_sta_id_offset_pre_warmup_truncation_and_legacy_tail():
    """깨뜨리기 — 소속 재구성과 RL 배열이 조용히 어긋날 만한 세 경로가 모두 분명한 오류로 멈춘다."""
    records, frags = base_static()
    # (a) STA id를 0부터 센 배열(한 칸 밀림)
    with pytest.raises(ValueError, match="STA 집합 불일치"):
        gc.align(records, mutate(frags, lambda f: f.update(sta_id=[s - 1 for s in f["sta_id"]])), EP)
    # (b) 워밍업 전 투입을 뺀 배열(측정 구간만 남긴 형식) — 소속은 워밍업 포함 FIFO로만 맞는다
    def cut(f, warm=100_000):
        keep = [i for i, e in enumerate(f["enqueue_us"]) if e >= warm]
        for k in f:
            f[k] = [f[k][i] for i in keep]
    with pytest.raises(ValueError, match="조각 수 불일치"):
        gc.align(records, mutate(frags, cut), EP)
    # (c) 끝 9090 µs 자르기를 하지 않은 옛 한꺼번에 입력(legacy) — 꼬리 묶음이 더 있다
    burst = list(input_records(1, 3, "burst", episode_us=EP, warmup_us=0))
    legacy = list(input_records(1, 3, "burst", episode_us=EP, warmup_us=0, legacy=True))
    assert len(legacy) > len(burst)
    with pytest.raises(ValueError, match="조각 수 불일치"):
        gc.align(burst, fragments_of(legacy, synthetic_successes(legacy, 20_000, EP)), EP)


def test_burst_identical_enqueue_times_leave_no_ambiguity():
    """한꺼번에: 한 묶음의 11조각은 투입 시각이 같아 FIFO 안의 자리를 RL 배열로 가릴 수 없다. 그러나 성공 시각이 FIFO 순서로
    줄지 않아야 하므로 받아들여지는 배열은 묶음마다 하나뿐이고, 묶음 완료(최댓값 = FIFO 마지막)·조각 지연 다중집합은 자리와
    무관하다 — 자리를 바꾼 배열은 거부되거나 같은 값을 낸다."""
    records = list(input_records(2, 3, "burst", episode_us=EP, warmup_us=0))
    successes = synthetic_successes(records, 20_000, EP)
    frags = fragments_of(records, successes)
    i = first_index(frags, 1) + 11  # 두 번째 묶음(투입 시각 같은 11개)
    assert len(set(frags["enqueue_us"][i:i + 11])) == 1
    spread_out = mutate(frags, lambda f: f["success_us"].__setitem__(slice(i, i + 11),
                                                                      [f["success_us"][i] + 7 * j for j in range(11)]))
    swapped = mutate(spread_out, lambda f: f["success_us"].__setitem__(
        slice(i + 2, i + 4), [f["success_us"][i + 3], f["success_us"][i + 2]]))
    with pytest.raises(ValueError, match="FIFO 아님"):
        gc.align(records, swapped, EP)
    _, _, diag = gc.measure_group_completion(records, spread_out, EP, 0)
    by_sta, succ = gc.align(records, spread_out, EP)
    m = reconstruct(records, succ, EP, 0)
    assert diag["worst_sta_group_completion_p95_us"] == m["worst_sta_group_completion_p95_us"]
    assert {str(k): v for k, v in diag["group_completion_p95_by_sta_us"].items()} == m["group_completion_p95_by_sta_us"]


def test_analyze_record_names_the_record_when_fragments_are_missing():
    task, record, rl = real("burst-vo12")
    rl.pop("fragments")
    with pytest.raises(ValueError, match=f"selection {task['task_id']}: RL 조각 배열과 입력이 맞지 않는다 — .*모양 오류"):
        gc.analyze_record("selection", task, record, rl)


def test_analyze_record_names_the_record_when_rl_is_misaligned():
    task, record, rl = real("spread-vo4")
    _, other = base_static(seed=9, num_vo=4)
    rl["fragments"] = other
    with pytest.raises(ValueError, match=f"selection {task['task_id']}: RL 조각 배열과 입력이 맞지 않는다"):
        gc.analyze_record("selection", task, record, rl)


# ----------------------------------------------------------------------
# 5. 자기 점검 — 어긋나면 거부
# ----------------------------------------------------------------------
def _bump_primary(task, record, rl):
    record["result"]["primary"]["value_us"] += 1.0


def _bump_input_sha(task, record, rl):
    record["result"]["input_sha256"] = "0" * 64


def _bump_measurement_group(task, record, rl):
    record["result"]["measurement"]["worst_sta_group_completion_p95_us"] += 1.0


def _bump_secondary(task, record, rl):
    record["result"]["secondary"]["group_completion_p95_us"] += 1.0


def _bump_rl_identity(task, record, rl):
    rl["seed"] = 2


def _bump_success(task, record, rl):
    """성공 시각 하나를 1 µs 늦춘다(FIFO는 유지) — 조각 지연이 기록과 달라진다."""
    f = rl["fragments"]
    sid = f["sta_id"][0]
    idx = [i for i, (s, t) in enumerate(zip(f["sta_id"], f["success_us"]))
           if s == sid and 0 <= t < task["episode_us"]]
    for i in idx:
        f["success_us"][i] += 1


@pytest.mark.parametrize("fn, message", [
    (_bump_primary, "기록 주 지표"), (_bump_input_sha, "input_sha256"), (_bump_measurement_group, "measurement"),
    (_bump_secondary, "measurement"), (_bump_rl_identity, "식별"), (_bump_success, "주 지표|measurement"),
])
def test_self_checks_refuse_inconsistent_records(fn, message):
    task, record, rl = real("spread-vo4")
    fn(task, record, rl)
    with pytest.raises(ValueError, match=message):
        gc.analyze_record("selection", task, record, rl)


def test_self_check_catches_a_measure_definition_that_differs(monkeypatch):
    """측정 모듈 함수가 다른 값을 내면(정의가 갈라지면) 멈춘다 — 점검이 실제로 살아 있다."""
    from experiments import s3_spread_measure as sm
    original = sm._group_diagnostics

    def drifted(*args, **kwargs):
        out = original(*args, **kwargs)
        out["worst_sta_group_completion_p95_us"] += 0.5
        return out

    monkeypatch.setattr(sm, "_group_diagnostics", drifted)
    task, record, rl = real("burst-vo12")
    with pytest.raises(ValueError, match="측정 모듈 정의"):
        gc.analyze_record("selection", task, record, rl)


# ----------------------------------------------------------------------
# 6. CI·이득·이름표
# ----------------------------------------------------------------------
def fake_recs(values, seeds, fragment=None, **counts):
    fragment = fragment or values
    base = dict(cohort_full_groups=10, complete_groups=9, unfinished_groups=1, unfinished_fragments=3,
                partial_groups=0, partial_unenqueued_fragments=0, unfinished_max_age_us=None)
    base.update(counts)
    return [dict(base, seed=s, group_p95_us=v, fragment_p95_us=f) for s, v, f in zip(seeds, values, fragment)]


def test_ci_uses_t_for_three_and_five_seeds():
    row3 = gc.pair_row("pair", "C1", "selection", "c", "i", "r", fake_recs([10.0, 12.0, 17.0], [1, 2, 3]),
                       fake_recs([1.0, 1.0, 1.0], [1, 2, 3]), direction_mean=-1.0)
    d = [9.0, 11.0, 16.0]
    half3 = cs.T95_DF2 * math.sqrt(sum((x - 12.0) ** 2 for x in d) / 2) / math.sqrt(3)
    assert row3["group"]["delta"]["n"] == 3 and row3["group"]["delta"]["values"] == d
    assert row3["group"]["delta"]["ci95"] == pytest.approx([12.0 - half3, 12.0 + half3], rel=1e-14)
    assert row3["group"]["delta"] == cs.paired_ci([10.0, 12.0, 17.0], [1.0, 1.0, 1.0])
    seeds5 = [4, 5, 6, 7, 8]
    row5 = gc.pair_row("pair", "C1", "independent", "c", "i", "r", fake_recs([1.0, 2.0, 3.0, 4.0, 5.0], seeds5),
                       fake_recs([0.0] * 5, seeds5, unfinished_max_age_us=700), direction_mean=-1.0)
    half5 = cf.T95_DF4 * math.sqrt(2.5) / math.sqrt(5)
    assert row5["group"]["delta"]["n"] == 5
    assert row5["group"]["delta"]["ci95"] == pytest.approx([3.0 - half5, 3.0 + half5], rel=1e-14)
    assert row5["counts"]["item"]["unfinished_groups"] == 5 and row5["counts"]["item"]["cohort_full_groups"] == 50
    assert row5["counts"]["item"]["unfinished_max_age_us"] is None
    assert row5["counts"]["reference"]["unfinished_max_age_us"] == 700
    assert row5["group"]["gain_pct"] is None  # 기준 평균 0 — 정의되지 않는다
    with pytest.raises(ValueError, match="짝지어지지"):
        gc.pair_row("pair", "C1", "independent", "c", "i", "r", fake_recs([1.0] * 3, [1, 2, 3]),
                    fake_recs([1.0] * 3, [1, 2, 3]))


@pytest.mark.parametrize("direction, deltas, label", [
    (-1000.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "재현"),
    (-1000.0, [-900.0, 400.0, -1100.0, 300.0, -50.0], "방향만"),
    (-1000.0, [900.0, -400.0, 1100.0, -300.0, 50.0], "불확정"),
    (-1000.0, [500.0, -300.0, 600.0, -400.0, -400.0], "불확정"),   # 평균 차이 정확히 0
    (0.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "불확정"),  # 방향 기준 없음
    (-1000.0, [900.0, 1000.0, 1100.0, 950.0, 1050.0], "반대"),
    (1000.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "반대"),
])
def test_four_labels_on_group_side_against_fragment_direction(direction, deltas, label):
    seeds = [4, 5, 6, 7, 8]
    ref = [30_000.0 + 10 * s for s in seeds]
    item = [r + d for r, d in zip(ref, deltas)]
    row = gc.pair_row("pair", "C1", "independent", "c", "i", "r", fake_recs(item, seeds, fragment=ref),
                      fake_recs(ref, seeds), direction_mean=direction)
    assert row["group_label"] == label
    assert row["fragment_label"] == "불확정"  # 조각 Δ가 정확히 0 — 묶음과 따로 붙는다
    e = row["group"]["delta"]
    assert gc._a_label(direction, e["mean"], *e["ci95"]) == label
    assert row["direction_reference"]["direction"] == ("item_lower" if direction < 0 else
                                                       "item_higher" if direction > 0 else "zero")


def test_tradeoff_rows_carry_no_label():
    seeds = [1, 2, 3]
    row = gc.pair_row("tradeoff", None, "selection", "c", "i", "r", fake_recs([1.0, 2.0, 3.0], seeds),
                      fake_recs([2.0, 2.0, 2.0], seeds))
    assert row["group_label"] is row["fragment_label"] is row["direction_reference"] is None
    assert row["decision62_judgment"] is None
    assert row["group"]["gain_pct"] == pytest.approx(0.0)


def test_gain_pct_is_reference_minus_item_over_reference():
    """이득 % = (기준 평균 − 항목 평균) / 기준 평균 × 100 — 양수 = 항목이 낮다(짝 차이 평균과 부호가 반대)."""
    seeds = [4, 5, 6, 7, 8]
    row = gc.pair_row("pair", "C1", "independent", "c", "i", "r", fake_recs([90.0, 80.0, 95.0, 85.0, 100.0], seeds),
                      fake_recs([100.0] * 5, seeds), direction_mean=-1.0)
    assert row["group"]["gain_pct"] == pytest.approx((100.0 - 90.0) / 100.0 * 100)
    assert row["group"]["delta"]["mean"] == pytest.approx(-10.0)


# ----------------------------------------------------------------------
# 6b. 결정 62 판정 — 독립 seed 4–8 묶음 이름표 '재현'만 "묶음 완료도 줄었다"
# ----------------------------------------------------------------------
@pytest.mark.parametrize("label, judgment", [
    ("재현", "묶음 완료도 줄었다"), ("방향만", "묶음 완료 개선이 확인되지 않음"),
    ("불확정", "묶음 완료 개선이 확인되지 않음"), ("반대", "묶음 완료 개선이 확인되지 않음"),
])
def test_decision62_maps_each_label(label, judgment):
    assert gc.judge(label) == judgment
    assert gc._a_judgment(label) == judgment  # 감사가 따로 쓴 규칙도 같다
    assert gc.JUDGMENTS == (gc._A_JUDGMENT_REDUCED, gc._A_JUDGMENT_OTHER)


@pytest.mark.parametrize("bad", [None, "", "재현 ", "reproduced"])
def test_decision62_refuses_labels_outside_the_four(bad):
    with pytest.raises(ValueError, match="네 이름표"):
        gc.judge(bad)


def test_decision62_uses_only_the_independent_group_label():
    """선택 seed 행의 이름표·조각 이름표는 판정에 닿지 않는다 — 독립 seed 묶음 이름표만."""
    def rows_with(sel_group, ind_group, ind_fragment):
        rows = []
        for p in gc.PAIRS:
            rows.append(dict(part="pair", pair=p["pair"], seed_set="selection", group_label=sel_group,
                             fragment_label="재현"))
            rows.append(dict(part="pair", pair=p["pair"], seed_set="independent", group_label=ind_group,
                             fragment_label=ind_fragment))
        rows.append(dict(part="tradeoff", pair=None, seed_set="independent", group_label=None, fragment_label=None))
        return rows

    got = gc.judgments_of(rows_with("반대", "재현", "반대"))
    assert [j["judgment"] for j in got] == [gc.JUDGMENT_REDUCED] * 4
    assert [j["pair"] for j in got] == ["C1", "C2", "C3", "C4"]
    got = gc.judgments_of(rows_with("재현", "방향만", "재현"))
    assert [j["judgment"] for j in got] == [gc.JUDGMENT_NOT_CONFIRMED] * 4
    # 행 단위: 독립 seed 사전 등록 쌍 행에만 판정 칸이 찬다
    seeds5, seeds3 = [4, 5, 6, 7, 8], [1, 2, 3]
    ind = gc.pair_row("pair", "C1", "independent", "c", "i", "r", fake_recs([1.0, 2.0, 1.5, 2.5, 1.2], seeds5),
                      fake_recs([9.0] * 5, seeds5), direction_mean=-1.0)
    sel = gc.pair_row("pair", "C1", "selection", "c", "i", "r", fake_recs([1.0, 2.0, 1.5], seeds3),
                      fake_recs([9.0] * 3, seeds3), direction_mean=-1.0)
    assert ind["group_label"] == "재현" and ind["decision62_judgment"] == gc.JUDGMENT_REDUCED
    assert sel["group_label"] == "재현" and sel["decision62_judgment"] is None


# ----------------------------------------------------------------------
# 7. summarize → audit 전 과정
# ----------------------------------------------------------------------
WORLD_EP, WORLD_WU = 200_000, 100_000
REF_DELAY = 20_000
#: 독립 seed 4–8의 (조각 Δ, 항목 마지막 조각 추가 지연 x) — 펼쳐 넣기 묶음 Δ = 조각 Δ + x, 한꺼번에 묶음 Δ = 조각 Δ.
INDEPENDENT = {
    "C1": ([200, -100, 150, -50, 100], [-900] * 5),        # 조각 불확정(반대 방향·0 포함), 묶음 재현
    "C2": ([300, -500, 400, -600, 100], [0] * 5),          # 둘 다 방향만
    "C3": ([970, 960, 980, 965, 975], [0] * 5),            # 둘 다 반대
    "C4": ([500, -300, 600, -400, 100], [-900] * 5),       # 한꺼번에: x가 효과 없음 → 둘 다 불확정
}
EXPECTED_LABELS = {("C1", "independent"): ("재현", "불확정"), ("C2", "independent"): ("방향만", "방향만"),
                   ("C3", "independent"): ("반대", "반대"), ("C4", "independent"): ("불확정", "불확정")}
PAIR_BY_COND = {p["condition"]: p for p in gc.PAIRS}
#: 실제 `measure` 기록으로 채우는 칸 — 맞바꿈에만 쓰이는 칸(이름표에 닿지 않는다).
REAL_SLOT = ("selection", "16000B-vo12_be12-spread", cs.QSRC3, 1)


@contextlib.contextmanager
def short_times():
    """두 러너의 고정 시간 축을 짧게(계획·작업·설계가 함께 바뀐다). summarize·audit도 이 안에서 부른다."""
    with pytest.MonkeyPatch.context() as mp:
        for module in (cs, cf):
            mp.setattr(module, "EPISODE_US", WORLD_EP)
            mp.setattr(module, "WARMUP_US", WORLD_WU)
        mp.setattr(cf, "MEASURE_US", WORLD_EP - WORLD_WU)
        yield


def delays(seed_set, condition, item, seed):
    """(조각 지연 d, 마지막 조각 추가 x) µs."""
    ref = REF_DELAY + 100 * seed
    if item == cs.QSRC3:
        return REF_DELAY + 1_000 + 50 * seed, 0
    pair = PAIR_BY_COND[condition]
    if item == pair["reference"]:
        return ref, 0
    if seed_set == "selection":
        return ref - 1_000 - 10 * seed, 0
    fd, xs = INDEPENDENT[pair["pair"]]
    return ref + fd[seed - 4], xs[seed - 4]


def synth_result(task, d, x):
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    records = list(input_records(task["seed"], num_vo, task["arrival"], episode_us=task["episode_us"], warmup_us=0))
    successes = synthetic_successes(records, d, task["episode_us"], extra_last=x)
    measured = reconstruct(records, successes, task["episode_us"], task["warmup_us"])
    measurement = {k: v for k, v in measured.items() if not isinstance(v, list)}
    result = dict(
        format=1, task=task, condition=task["condition"], item=task["item"], mode=task["mode"],
        fingerprint=cs.sha(cs.canonical(dict(k=task["task_key"]))),
        primary=dict(metric="worst_sta_fragment_p95_us", value_us=measured["worst_sta_fragment_p95_us"]),
        secondary=dict(group_completion_p95_us=measured["worst_sta_group_completion_p95_us"]),
        measurement=measurement, input_sha256=digest(records),
        epoch_payload_sha256=digest([{k: r[k] for k in ("sta_id", "group_id", "fragment_id", "size_bytes", "epoch_us")}
                                     for r in records]),
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                    trace_complete=True))
    rl = dict(format=1, task_id=task["task_id"], task_key=task["task_key"], condition=task["condition"],
              item=task["item"], mode=task["mode"], size=16000, composition=task["composition"],
              arrival=task["arrival"], seed=task["seed"], num_active_sta=num_vo + num_be, num_active_pedca=num_vo,
              episode_us=task["episode_us"], warmup_us=task["warmup_us"], bin_us=cs.BIN_US,
              n_bins=task["episode_us"] // cs.BIN_US, fragments=fragments_of(records, successes), bins={})
    return result, rl


def write_record(out, task, plan, result, rl):
    data = cs.gzip_json_bytes(rl)
    rl_path = Path(out) / "rl_series" / f"{task['task_id']}.json.gz"
    rl_path.parent.mkdir(parents=True, exist_ok=True)
    rl_path.write_bytes(data)
    record = dict(format=1, status="complete", task=task, plan_sha=cs.plan_sha(plan), result=result,
                  result_sha=cs.sha(cs.canonical(result)),
                  runtime=dict(host="h", pid=1, python_implementation="PyPy", python_version="3.12",
                               source_sha=plan["source_sha"], wall_s=1.0),
                  rl_series=dict(path=f"rl_series/{rl_path.name}", sha256=cs.sha(data), bytes=len(data)))
    path = Path(out) / "tasks" / f"{task['task_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cs.canonical(record))


def build_world(root: Path) -> dict:
    """짧은 시간 축의 선별·후속 계획과 결정 59에 필요한 기록 72개(합성 71 + 실제 `measure` 1)."""
    with short_times():
        splan = cs.plan_value("1" * 40, cs.source_hashes())
        fplan = cf.plan_value("2" * 40, cf.source_hashes(), "v2")
        paths = dict(screen_plan=root / "screen" / "plan.json", screen_out=root / "screen" / "main",
                     followup_plan=root / "followup" / "plan.json", followup_out=root / "followup" / "main",
                     summary=root / "summary")
        cs.immutable_json(paths["screen_plan"], splan)
        cs.immutable_json(paths["followup_plan"], fplan)
        for seed_set, plan, out, pred in (
                ("selection", splan, paths["screen_out"], lambda t: t["kind"] == "production"),
                ("independent", fplan, paths["followup_out"],
                 lambda t: t["kind"] == "production" and t["group"] == "indep")):
            index = {(t["condition"], t["item"], t["seed"]): t for t in plan["tasks"] if pred(t)}
            for condition, item in gc.required_items():
                for seed in gc.SEED_SETS[seed_set]:
                    task = index[(condition, item, seed)]
                    if (seed_set, condition, item, seed) == REAL_SLOT:
                        result, rl, _ = cs.measure(task)
                    else:
                        result, rl = synth_result(task, *delays(seed_set, condition, item, seed))
                    write_record(out, task, plan, result, rl)
    return paths


def run_summarize(p):
    with short_times():
        return gc.summarize(p["screen_plan"], p["screen_out"], p["followup_plan"], p["followup_out"], p["summary"])


def run_audit(p):
    with short_times():
        return gc.audit(p["screen_plan"], p["screen_out"], p["followup_plan"], p["followup_out"], p["summary"])


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    if not CPYTHON:
        pytest.skip("summarize·audit는 CPython 전용")
    root = tmp_path_factory.mktemp("gc_world")
    paths = build_world(root)
    value = run_summarize(paths)
    return paths, value


def clone(world, tmp_path):
    paths, _ = world
    root = tmp_path / "w"
    shutil.copytree(paths["screen_plan"].parents[1], root)
    return {k: root / v.relative_to(paths["screen_plan"].parents[1]) for k, v in paths.items()}


def test_end_to_end_labels_counts_and_audit_pass(world):
    paths, value = world
    assert len(value["records"]) == 72 and len(value["rows"]) == 4 * 2 + 2 * 2
    labels = {(r["pair"], r["seed_set"]): (r["group_label"], r["fragment_label"])
              for r in value["rows"] if r["part"] == "pair"}
    for key, want in EXPECTED_LABELS.items():
        assert labels[key] == want, key
    for p in gc.PAIRS:
        assert labels[(p["pair"], "selection")] == ("재현", "재현")
    assert value["label_counts"]["independent_group"] == {"재현": 1, "방향만": 1, "불확정": 1, "반대": 1}
    # 결정 62: 독립 seed 묶음 이름표 C1 재현 → 줄었다, C2 방향만·C3 반대·C4 불확정 → 확인되지 않음(선택 seed는 넷 다 재현)
    want62 = {"C1": gc.JUDGMENT_REDUCED, "C2": gc.JUDGMENT_NOT_CONFIRMED, "C3": gc.JUDGMENT_NOT_CONFIRMED,
              "C4": gc.JUDGMENT_NOT_CONFIRMED}
    assert {j["pair"]: j["judgment"] for j in value["judgments"]} == want62
    assert [j["independent_group_label"] for j in value["judgments"]] == ["재현", "방향만", "반대", "불확정"]
    for r in value["rows"]:
        want = want62[r["pair"]] if (r["part"], r["seed_set"]) == ("pair", "independent") else None
        assert r["decision62_judgment"] == want, (r["pair"], r["seed_set"])
    assert "62" in value["design"]["context_decisions"] and value["design"]["judgment"]["decision"] == "62"
    # 출처: 측정 모듈 정의 파일은 두 계획 어디에도 고정되어 있지 않다 — '같음'이 아니라 None(MD '계획에 없음')
    for s in gc.SEED_SET_ORDER:
        assert value["provenance"]["measure_source_matches_plan"][s]["experiments/s3_spread_measure.py"] is None
        assert value["provenance"]["measure_source_matches_plan"][s]["experiments/burst_spread_inputs.py"] is True
    c1 = next(r for r in value["rows"] if (r["pair"], r["seed_set"]) == ("C1", "independent"))
    assert c1["group"]["delta"]["values"] == [-700.0, -1000.0, -750.0, -950.0, -800.0]
    assert c1["fragment"]["delta"]["values"] == [200.0, -100.0, 150.0, -50.0, 100.0]
    assert c1["direction_reference"]["delta_mean_us"] == pytest.approx(-1020.0)
    assert c1["group"]["delta"]["n"] == 5 and c1["direction_reference"]["direction"] == "item_lower"
    sel = next(r for r in value["rows"] if (r["pair"], r["seed_set"]) == ("C3", "selection"))
    assert sel["group"]["delta"]["n"] == 3 and sel["group"]["delta"]["ci95"] == cs.paired_ci(
        sel["group"]["item"]["values"], sel["group"]["reference"]["values"])["ci95"]
    trade = [r for r in value["rows"] if r["part"] == "tradeoff"]
    assert [(r["item"], r["reference"], r["seed_set"]) for r in trade] == [
        (cs.QSRC3, cs.M4, "selection"), (cs.QSRC3, cs.M4, "independent"),
        (cf.M1, cs.QSRC3, "selection"), (cf.M1, cs.QSRC3, "independent")]
    assert all(r["group_label"] is None for r in trade)
    assert any(rec["unfinished_groups"] > 0 and rec["unfinished_max_age_us"] for rec in value["records"])
    assert all(rec["partial_groups"] == 0 for rec in value["records"])
    real_rec = next(rec for rec in value["records"] if (rec["seed_set"], rec["condition"], rec["item"], rec["seed"])
                    == REAL_SLOT)
    assert real_rec["fragment_p95_us"] == real_rec["record_primary_us"]
    # 한 벌
    s = paths["summary"]
    on_disk = json.loads((s / "summary.json").read_bytes())
    for name in ("items.csv", "summary.md"):
        assert cs.sha((s / name).read_bytes()) == on_disk["companion_sha256"][name]
    assert (s / "items.csv").read_text().count("\n") == len(value["rows"]) + 1
    import csv as _csv
    with (s / "items.csv").open(newline="") as handle:
        csv_rows = list(_csv.DictReader(handle))
    assert {(c["pair"], c["seed_set"]): c["decision62_judgment"] for c in csv_rows if c["part"] == "pair"} == {
        **{(p, "independent"): j for p, j in want62.items()}, **{(p, "selection"): "" for p in want62}}
    md = (s / "summary.md").read_text()
    assert "s3_spread_measure.py 계획에 없음" in md
    for j in value["judgments"]:
        assert (f"| {j['pair']} | {gc.condition_name(j['condition'])} | {cf.name_of(j['item'])} − "
                f"{cf.name_of(j['reference'])} | {j['independent_group_label']} | **{want62[j['pair']]}** |") in md
    for word in ("발생 시각 코호트", "성공 시각 창", "성공 조건부", "통계 단위는 seed", "재현", "방향만", "불확정", "반대",
                 "종료 미완료", "부분 투입", "최대 경과", "결정 62 판정"):
        assert word in md, word
    # 결과 전 주장 문구 없음 — 결정 62의 두 판정 문구만 허용한다
    neutral = md.replace(gc.JUDGMENT_REDUCED, "").replace(gc.JUDGMENT_NOT_CONFIRMED, "")
    for word in ("프레임 단위", "개선", "줄었다", "확인되었다", "효과"):
        assert word not in neutral, word
    code, report = run_audit(paths)
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    assert report["recomputed_records"] == 72 and report["recomputed_rows"] == 12


def _tamper_json(path, fn):
    value = json.loads(path.read_bytes())
    fn(value)
    path.write_bytes(cs.canonical(value))


@pytest.mark.parametrize("what, kind", [
    ("row_delta", "row"), ("row_label", "label"), ("record_value", "record_row"), ("record_missing", "records"),
    ("counts", "row"), ("csv", "companion"), ("md", "companion"), ("design", "design"),
])
def test_audit_catches_summary_tampering(world, tmp_path, what, kind):
    p = clone(world, tmp_path)
    s = p["summary"]
    if what == "row_delta":
        _tamper_json(s / "summary.json", lambda v: v["rows"][0]["group"]["delta"].update(mean=1.0))
    elif what == "row_label":
        _tamper_json(s / "summary.json", lambda v: v["rows"][1].update(group_label="재현"
                                                                        if v["rows"][1]["group_label"] != "재현"
                                                                        else "반대"))
    elif what == "record_value":
        _tamper_json(s / "summary.json", lambda v: v["records"][5].update(group_p95_us=v["records"][5]["group_p95_us"] + 1))
    elif what == "record_missing":
        _tamper_json(s / "summary.json", lambda v: v["records"].pop())
    elif what == "counts":
        _tamper_json(s / "summary.json", lambda v: v["rows"][2]["counts"]["item"].update(unfinished_groups=999))
    elif what == "csv":
        (s / "items.csv").write_text((s / "items.csv").read_text().replace("재현", "반대", 1))
    elif what == "md":
        (s / "summary.md").write_text((s / "summary.md").read_text() + "\n덧붙임\n")
    elif what == "design":
        _tamper_json(s / "summary.json", lambda v: v["design"].update(statistic="other"))
    code, report = run_audit(p)
    assert code == 1 and report["status"] == "FAIL"
    assert kind in {f["kind"] for f in report["findings"]}, report["findings"]


def _flip_pinned(v):
    for per in v["provenance"]["measure_source_matches_plan"].values():
        for name in per:
            per[name] = True  # '계획에 없음'(None)·'다름'을 '같음'으로 바꿔 쓴다


def _flip_judgment(v, where):
    other = {gc.JUDGMENT_REDUCED: gc.JUDGMENT_NOT_CONFIRMED, gc.JUDGMENT_NOT_CONFIRMED: gc.JUDGMENT_REDUCED}
    if where in ("row", "both"):
        row = next(r for r in v["rows"] if (r["part"], r["pair"], r["seed_set"]) == ("pair", "C2", "independent"))
        row["decision62_judgment"] = other[row["decision62_judgment"]]
    if where in ("list", "both"):
        j = next(j for j in v["judgments"] if j["pair"] == "C2")
        j["judgment"] = other[j["judgment"]]
    if where == "selection_row":
        row = next(r for r in v["rows"] if (r["part"], r["pair"], r["seed_set"]) == ("pair", "C1", "selection"))
        row["decision62_judgment"] = gc.JUDGMENT_REDUCED
    if where == "label_and_judgment":  # 이름표와 판정을 함께 바꿔도 감사의 이름표 재계산이 잡는다
        for r in v["rows"]:
            if (r["part"], r["pair"], r["seed_set"]) == ("pair", "C2", "independent"):
                r.update(group_label="재현", decision62_judgment=gc.JUDGMENT_REDUCED)
        j = next(j for j in v["judgments"] if j["pair"] == "C2")
        j.update(independent_group_label="재현", judgment=gc.JUDGMENT_REDUCED)
        v["label_counts"]["independent_group"] = {"재현": 2, "방향만": 0, "불확정": 1, "반대": 1}


@pytest.mark.parametrize("what, kind", [
    ("judgment_row", "judgment"), ("judgment_list", "judgment"), ("judgment_both", "judgment"),
    ("judgment_selection_row", "judgment"), ("judgment_with_label", "label"),
    ("cohort_fragments", "record_row"), ("completed_fragments", "record_row"), ("episode_us", "record_row"),
    ("checks", "record_row"), ("decision", "header"), ("pinned", "provenance"), ("measure_sha", "provenance"),
    ("delta_n", "row"), ("direction_source", "row"),
])
def test_audit_catches_consistently_rewritten_summary_set(world, tmp_path, what, kind):
    """summary.json을 바꾸고 CSV·MD·동반 SHA까지 한 벌로 다시 써도(바이트 대조로는 못 잡는다) 감사의 재계산이 잡는다."""
    p = clone(world, tmp_path)
    v = json.loads((p["summary"] / "summary.json").read_bytes())
    v.pop("companion_sha256")
    rec = v["records"][4]
    edits = {
        "judgment_row": lambda: _flip_judgment(v, "row"), "judgment_list": lambda: _flip_judgment(v, "list"),
        "judgment_both": lambda: _flip_judgment(v, "both"),
        "judgment_selection_row": lambda: _flip_judgment(v, "selection_row"),
        "judgment_with_label": lambda: _flip_judgment(v, "label_and_judgment"),
        "cohort_fragments": lambda: rec.update(cohort_fragments=rec["cohort_fragments"] + 11),
        "completed_fragments": lambda: rec.update(completed_fragments=rec["completed_fragments"] - 1),
        "episode_us": lambda: rec.update(episode_us=18_000_000),
        "checks": lambda: rec["checks"].update(input_sha=False),
        "decision": lambda: v.update(decision="60"),
        "pinned": lambda: _flip_pinned(v),
        "measure_sha": lambda: v["provenance"]["measure_source_sha"].update(
            {"experiments/burst_spread_inputs.py": "0" * 64}),
        "delta_n": lambda: v["rows"][0]["group"]["delta"].update(n=4),
        "direction_source": lambda: v["rows"][0]["direction_reference"].update(source="group p95"),
    }
    edits[what]()
    gc.write_summary_set(p["summary"], v)
    code, report = run_audit(p)
    kinds = {f["kind"] for f in report["findings"]}
    assert code == 1 and kind in kinds, report["findings"]
    assert "companion" not in kinds  # 한 벌은 맞다 — 재계산만이 잡았다


def _rl_path(p, seed_set="independent", condition="16000B-vo12_be12-spread", item=cf.M1, seed=5):
    out = p["followup_out"] if seed_set == "independent" else p["screen_out"]
    with short_times():
        plan = (cf if seed_set == "independent" else cs).load_plan(
            p["followup_plan"] if seed_set == "independent" else p["screen_plan"])
    task = next(t for t in plan["tasks"] if t["kind"] == "production" and
                (t["condition"], t["item"], t["seed"]) == (condition, item, seed))
    return out / "rl_series" / f"{task['task_id']}.json.gz", out / "tasks" / f"{task['task_id']}.json"


def _shift_rl(rl_path):
    rl = json.loads(gzip.decompress(rl_path.read_bytes()))
    f = rl["fragments"]
    for i, (s, t) in enumerate(zip(f["sta_id"], f["success_us"])):
        if 0 <= t < WORLD_EP:
            f["success_us"][i] = t + 1  # 1 µs 늦춘다 — 끝을 넘지 않고 FIFO 순서도 유지된다
    data = cs.gzip_json_bytes(rl)
    rl_path.write_bytes(data)
    return data


def test_audit_and_summarize_catch_raw_rl_tampering(world, tmp_path):
    p = clone(world, tmp_path)
    rl_path, record_path = _rl_path(p)
    data = _shift_rl(rl_path)
    code, report = run_audit(p)  # 기록이 가리키는 RL SHA와 다르다
    assert code == 1 and "rl_series" in {f["kind"] for f in report["findings"]}
    with pytest.raises(ValueError, match="RL 부가 파일"):
        run_summarize(p)
    # 기록의 RL SHA까지 맞춰도(결과 SHA는 그대로) 원자료에서 다시 계산하면 요약·기록 주 지표와 다르다
    record = json.loads(record_path.read_bytes())
    record["rl_series"]["sha256"] = cs.sha(data)
    record_path.write_bytes(cs.canonical(record))
    code, report = run_audit(p)
    kinds = {f["kind"] for f in report["findings"]}
    assert code == 1 and {"recompute", "record_row"} <= kinds, report["findings"]
    with pytest.raises(ValueError, match="주 지표|measurement"):
        run_summarize(p)


def test_audit_catches_record_tampering_and_summarize_writes_nothing_on_error(world, tmp_path):
    p = clone(world, tmp_path)
    _, record_path = _rl_path(p, "selection", "16000B-vo4_be12-spread", cs.M6, 2)
    _tamper_json(record_path, lambda r: r["result"]["primary"].update(value_us=r["result"]["primary"]["value_us"] + 1))
    code, report = run_audit(p)
    assert code == 1 and "record" in {f["kind"] for f in report["findings"]}
    fresh = dict(p, summary=tmp_path / "fresh_summary")
    with pytest.raises(ValueError):
        run_summarize(fresh)
    assert not fresh["summary"].exists()  # 한 벌을 다 만들기 전에는 아무것도 쓰지 않는다


def test_summarize_and_audit_refuse_non_cpython(monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    args = [tmp_path / "x"] * 4
    with pytest.raises(SystemExit, match="CPython"):
        gc.summarize(*args, tmp_path / "s")
    with pytest.raises(SystemExit, match="CPython"):
        gc.audit(*args, tmp_path / "s")
    with pytest.raises(SystemExit, match="CPython"):
        gc.main(["summarize", "--screen-plan", "a", "--screen-output", "b", "--followup-plan", "c",
                 "--followup-output", "d", "--summary-dir", str(tmp_path / "s")])
    assert not (tmp_path / "s").exists()


def test_cli_round_trip(world, tmp_path, capsys):
    p = clone(world, tmp_path)
    shutil.rmtree(p["summary"])
    argv = ["--screen-plan", str(p["screen_plan"]), "--screen-output", str(p["screen_out"]),
            "--followup-plan", str(p["followup_plan"]), "--followup-output", str(p["followup_out"]),
            "--summary-dir", str(p["summary"])]
    with short_times():
        assert gc.main(["summarize", *argv]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["records"] == 72 and out["labels"]["C3/independent"] == "반대"
        assert gc.main(["audit", *argv]) == 0
    assert json.loads((p["summary"] / "audit.json").read_bytes())["status"] == "PASS"
