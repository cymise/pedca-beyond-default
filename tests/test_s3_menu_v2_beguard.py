"""experiments/s3_menu_v2_beguard.py — 결정 74 메뉴 v2 S3 상한 BE 보호 판의 회귀 검사.

1. 상수·설계·재바인딩(`s3_menu_v2` 실행기 코드 객체 그대로)
2. BE 보호 표(결정 74 — 0.9배 미만 BE5 제외, 정확한 경계, BE 없는 조성 해당 없음)
3. 보호 판 선택: 빠진 항목이 없으면 `s3_menu_v2.select_payload`와 같다, P1*의 '어느 조성에서라도' 규칙, BE 없는 조성·결정 66 이어받기
4. 일정 차이·까닭·관문 재실행 칸·작업 목록
5. 전 과정(합성 S3 기록 → 계획 → 관문 → compat → 새 실행 → 교차 확인 → summarize → audit)과 관문 강제·변조 검출·CPython 전용
6. 짧은 실제 실행(원래 경로와 정확히 같음, BE AIFSN 명시 일정, 작업자 프로세스), PyPy 실행 경로
"""
from __future__ import annotations

import copy
import functools
import importlib
import json
import platform
import random
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import s3_menu_v2 as m
from experiments import s3_menu_v2_beguard as bg

base = importlib.import_module("test_s3_menu_v2")  # 합성 기록·짧은 실행 도구(그 시험 파일의 것을 그대로 쓴다)

REPO = Path(__file__).resolve().parents[1]
ITEMS14 = list(m.ITEM_SETS["menu_v2_be"])
BE5 = m.BE5_SUFFIX


# ----------------------------------------------------------------------
# 1. 상수·설계·재바인딩
# ----------------------------------------------------------------------
def test_constants_and_design():
    assert bg.BE_GUARD_RATIO == Fraction(9, 10) and float(bg.BE_GUARD_RATIO) == cs.BE_KEEP_RATIO  # 결정 44
    assert bg.DECISIONS == ["74"] and bg.design()["decisions"] == ["74"]
    assert bg.GUARDED_POLICIES == ("P1star", "P2") and set(bg.GUARDED_POLICIES) < set(m.EVAL_POLICIES)
    assert bg.REPLAY_SEED == 19 and set(bg.CROSSCHECK_SEEDS.values()) <= set(m.EVAL_SEEDS)
    srcs = bg.source_hashes()
    assert set(srcs) == set(m.source_hashes()) | {bg.SOURCE_FILE}
    assert srcs["experiments/s3_menu_v2.py"] == cs.file_sha(REPO / "experiments" / "s3_menu_v2.py")


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.s3_menu_v2_beguard; "
            "print(any(k.startswith('pedca_sim') for k in sys.modules))") % str(REPO)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"


def test_runner_functions_are_s3_code_objects_with_rebound_names():
    """실행·재개·기록 검증·교차 확인은 `s3_menu_v2`의 코드 객체 그대로 — 바꾼 이름만 이 모듈 것."""
    for name, rebound in bg.REBOUND_RUNNER.items():
        fn, orig = getattr(bg, name), getattr(m, name)
        assert fn.__code__ is orig.__code__, name
        assert set(rebound) <= bg.global_names(orig.__code__)
        for key in rebound:
            want = bg._no_eval_plan if key == "load_eval_plan" else getattr(bg, key)
            assert fn.__globals__[key] is want, (name, key)
        assert all(fn.__globals__[k] is v for k, v in vars(m).items() if k not in rebound), name
    assert bg.run_tasks.__globals__["gate_passed"] is m.gate_passed  # 계획 모양에만 기대는 함수는 그대로
    with pytest.raises(ValueError, match="부르지 않는 이름"):
        bg._rebind(m.execute_task, "x", no_such_name=1)


# ----------------------------------------------------------------------
# 2. BE 보호 표
# ----------------------------------------------------------------------
def _bytes(value=1_000_000, items=ITEMS14):
    return {c: {i: [value] * 3 if m.COMPOSITIONS[c][1] else [0] * 3 for i in items} for c in m.COMPOSITIONS}


def test_guard_boundary_is_exact_and_keeps_equality():
    b = _bytes()
    b["vo12_be12"][m.M1] = [1000, 1000, 1000]
    b["vo12_be12"][m.M1 + BE5] = [900, 900, 900]          # 정확히 0.9배 → 남는다
    b["vo12_be12"][m.M2] = [1000, 1000, 1000]
    b["vo12_be12"][m.M2 + BE5] = [900, 900, 899]          # 평균 899.67 < 900 → 뺀다
    b["vo4_be12"][cs.M3] = [10, 20, 30]
    b["vo4_be12"][cs.M3 + BE5] = [0, 0, 54]               # 평균 18 = 0.9 × 20 → 남는다
    g = bg.be_guard(ITEMS14, b)
    assert g["vo12_be12"]["excluded"] == [m.M2 + BE5] and g["vo4_be12"]["excluded"] == []
    row = {r["item"]: r for r in g["vo12_be12"]["rows"]}
    assert row[m.M1 + BE5]["ratio"] == 0.9 and row[m.M1 + BE5]["excluded"] is False
    assert row[m.M2 + BE5]["base"] == m.M2 and row[m.M2 + BE5]["excluded"] is True
    assert [r["item"] for r in g["vo4_be12"]["rows"]] == ITEMS14[7:]  # BE 있는 조성: BE5 항목마다 한 줄, 항목 순서


def test_guard_not_applicable_without_be_and_zero_reference():
    b = _bytes()
    b["vo12_be0"] = {i: [0, 0, 0] if m.is_be5(i) else [5_000_000] * 3 for i in ITEMS14}  # 일부러 굶긴 모양이어도
    b["vo4_be12"][cs.M4] = [0, 0, 0]
    b["vo4_be12"][cs.M4 + BE5] = [0, 0, 0]
    g = bg.be_guard(ITEMS14, b)
    assert g["vo12_be0"] == dict(be_active=False, rows=[], excluded=[])
    zero = [r for r in g["vo4_be12"]["rows"] if r["item"] == cs.M4 + BE5][0]
    assert zero["ratio"] is None and zero["excluded"] is False  # 0 < 0.9 × 0 이 아니다
    assert bg.be_guard(list(m.ITEM_SETS["menu_v2"]), _bytes(items=m.ITEM_SETS["menu_v2"])) == {
        c: dict(be_active=m.COMPOSITIONS[c][1] > 0, rows=[], excluded=[]) for c in m.COMPOSITIONS}


def test_guard_rejects_bad_inputs():
    with pytest.raises(ValueError, match="BE 짝"):
        bg.be_guard([m.M1 + BE5], {c: {m.M1 + BE5: [1, 1, 1]} for c in m.COMPOSITIONS})
    for bad in ([1, 2], [1, -1, 1], [True, 1, 1]):
        b = _bytes()
        b["vo4_be12"][m.M1 + BE5] = bad
        with pytest.raises(ValueError):
            bg.be_guard(ITEMS14, b)


# ----------------------------------------------------------------------
# 3. 보호 판 선택
# ----------------------------------------------------------------------
SHARED_KEYS = ("static_mean_us", "p2_by_composition", "static_reference_mean_us", "p2_schedule_by_scenario",
               "p2_be_pair_tied_by_scenario", "p2_be_inherited_by_scenario", "p1star_scores", "p1star_by_scenario")
NO_GUARD = {c: dict(be_active=m.COMPOSITIONS[c][1] > 0, rows=[], excluded=[]) for c in m.COMPOSITIONS}


@pytest.mark.parametrize("seed", range(8))
def test_without_exclusions_equals_s3_selection(seed):
    """빠진 항목이 없으면 원래 선택과 같다(동률·결정 66 이어받기 포함) — 7·14항목."""
    for item_set in m.ITEM_SETS:
        items = list(m.ITEM_SETS[item_set])
        rng = random.Random(2000 + seed)
        static, transition = base._random_values(rng, items, ties=True)
        if item_set == "menu_v2_be" and seed % 2:
            static["vo12_be12"][items[7 + seed % 7]] = [100.0] * 3  # 첫 구간 BE5 → S3b 가운데 이어받기
        if seed % 3 == 0:
            for c in m.COMPOSITIONS:
                static[c][cs.M6] = list(static[c][cs.M4])  # 다른 항목끼리 정확한 동률
        old = m.select_payload(items, static, transition)
        new = bg.select_payload_guarded(items, static, transition, NO_GUARD)
        for key in SHARED_KEYS:
            assert new[key] == old[key], (item_set, key)
        assert new["p1star_with_original_reference_informational"] == old["p1star_by_scenario"]
        for s in m.SCENARIOS:
            allowed = {c: items for c in m.COMPOSITIONS}
            assert bg.p2_phase_schedule_guarded(items, new["static_mean_us"], new["p2_by_composition"], s, allowed) == \
                m.p2_phase_schedule(items, new["static_mean_us"], new["p2_by_composition"], s)


def _distinct_static():
    """항목 순서대로 커지는 정적 값(조성 최선 = M1). BE 없는 조성은 BE 짝을 비트 단위로 같게."""
    static = {c: {i: [20000.0 + 10 * k + j for j in range(3)] for k, i in enumerate(ITEMS14)} for c in m.COMPOSITIONS}
    for i in ITEMS14:
        if m.is_be5(i):
            static["vo12_be0"][i] = list(static["vo12_be0"][m.item_parts(i)[0]])
    return static


def _transition(items=ITEMS14, value=lambda s, i: [1.0, 1.0, 1.0]):
    return {s: {i: [value(s, i)] * 3 for i in items} for s in m.SCENARIOS}


def _guard_with(excluded):
    """excluded = {조성: [뺄 BE5 항목]}로 보호 표를 만든다(그 항목만 BE5 바이트를 BE3의 0.5배로)."""
    b = _bytes()
    for c, out in excluded.items():
        for i in out:
            b[c][i] = [500_000] * 3
    return bg.be_guard(ITEMS14, b)


def test_guard_replaces_be5_composition_best_and_moves_reference_and_inheritance():
    """vo12_be12 최선 M2+BE5가 빠지면 다음 후보(M1)로 — 정적 기준이 그 평균으로 바뀌고, S3b 가운데(BE 없는 구간)의 결정 66
    이어받기는 보호 판 첫 구간의 BE AIFSN(3)을 따른다."""
    static = _distinct_static()
    static["vo12_be12"][m.M2 + BE5] = [1000.0] * 3
    guard = _guard_with({"vo12_be12": [m.M2 + BE5]})
    old = m.select_payload(ITEMS14, static, _transition())
    new = bg.select_payload_guarded(ITEMS14, static, _transition(), guard)
    assert old["p2_by_composition"]["vo12_be12"] == m.M2 + BE5 and new["p2_by_composition"]["vo12_be12"] == m.M1
    assert new["static_reference_mean_us"]["vo12_be12"] == new["static_mean_us"]["vo12_be12"][m.M1]
    assert old["p2_schedule_by_scenario"]["S3b"] == [m.M2 + BE5, m.M1 + BE5, m.M2 + BE5]
    assert new["p2_schedule_by_scenario"]["S3b"] == [m.M1, m.M1, m.M1]
    assert new["p2_be_inherited_by_scenario"]["S3b"] == [False, True, False]
    assert new["p2_schedule_by_scenario"]["S3a"] == [m.M1, m.M1, m.M1]
    assert new["excluded_by_composition"] == {"vo4_be12": [], "vo12_be12": [m.M2 + BE5], "vo12_be0": []}


def test_p1star_excluded_if_failing_in_any_be_composition_of_the_scenario():
    """vo4_be12에서만 빠지는 BE5는 S3a(vo4_be12 포함) P1* 후보에서 빠지고 S3b(vo12_be12·vo12_be0) 후보에는 남는다."""
    static = _distinct_static()
    winner = cs.M3 + BE5
    transition = _transition(value=lambda s, i: [0.5, 0.5, 0.5] if i == winner else [1.0, 1.0, 1.0])
    guard = _guard_with({"vo4_be12": [winner]})
    old = m.select_payload(ITEMS14, static, transition)
    new = bg.select_payload_guarded(ITEMS14, static, transition, guard)
    assert old["p1star_by_scenario"] == {"S3a": winner, "S3b": winner}
    assert new["p1star_excluded_by_scenario"] == {"S3a": [winner], "S3b": []}
    assert new["p1star_by_scenario"]["S3b"] == winner and new["p1star_by_scenario"]["S3a"] != winner
    assert not m.is_be5(new["p1star_by_scenario"]["S3a"]) or new["p1star_by_scenario"]["S3a"] != winner
    # vo12_be12에서 빠지면 두 시나리오 모두에서 빠진다(그 조성이 둘 다에 있다)
    new2 = bg.select_payload_guarded(ITEMS14, static, transition, _guard_with({"vo12_be12": [winner]}))
    assert new2["p1star_excluded_by_scenario"] == {"S3a": [winner], "S3b": [winner]}
    assert winner not in new2["p1star_by_scenario"].values()
    # 구간 조성 순서로 모으고 같은 항목은 한 번(보호 표의 뺀 목록은 항목 순서)
    assert bg.p1star_excluded(_guard_with({"vo4_be12": [winner, m.M1 + BE5], "vo12_be12": [m.M2 + BE5, m.M1 + BE5]}),
                              "S3a") == [m.M1 + BE5, winner, m.M2 + BE5]


def _spec_selection(items, static, transition, be_bytes):
    """결정 74를 글자 그대로 따로 옮긴 선택(검증 패스) — 보호 표·조성 최선·결정 66·P1* '어느 조성' 규칙."""
    sfx = BE5
    excluded = {c: [i for i in items if i.endswith(sfx) and m.COMPOSITIONS[c][1] > 0
                    and Fraction(sum(be_bytes[c][i]), 3) < Fraction(9, 10) * Fraction(sum(be_bytes[c][i[:-len(sfx)]]), 3)]
                for c in m.COMPOSITIONS}
    means = {c: {i: sum(Fraction(x) for x in static[c][i]) / 3 for i in items} for c in m.COMPOSITIONS}
    allowed = {c: [i for i in items if i not in excluded[c]] for c in m.COMPOSITIONS}
    best = {c: min(allowed[c], key=lambda i: (means[c][i], items.index(i))) for c in m.COMPOSITIONS}
    p2 = {}
    for s in m.SCENARIOS:
        seq = []
        for k, comp in enumerate(m.PHASE_COMPOSITIONS[s]):
            pick = best[comp]
            plain = pick[:-len(sfx)] if pick.endswith(sfx) else pick
            if k and plain in allowed[comp] and plain + sfx in allowed[comp] and \
                    means[comp][plain] == means[comp][plain + sfx]:
                pick = plain + sfx if seq[-1].endswith(sfx) else plain
            seq.append(pick)
        p2[s] = seq
    out = {s: {i for c in m.PHASE_COMPOSITIONS[s] for i in excluded[c]} for s in m.SCENARIOS}
    return excluded, best, p2, {s: [i for i in items if i not in out[s]] for s in m.SCENARIOS}


@pytest.mark.parametrize("seed", range(4))
def test_guarded_selection_matches_independent_spec(seed):
    """무작위 입력(정적 값 동률 많음, BE 있는 조성의 BE 짝 동률, 정확히 0.9배 경계 포함)에서 보호 표·조성 최선·P2 일정이
    독립 구현과 같고, 보호 판 일정·P1*에 그 조성에서 빠진 항목이 없으며, 일정 차이 까닭에 '기타'가 없다."""
    items = ITEMS14
    for trial in range(60):
        rng = random.Random(9000 + 100 * seed + trial)
        pool = [float(x) for x in range(10000, 10000 + rng.choice([3, 6, 50]))]
        static = {c: {i: [rng.choice(pool) for _ in range(3)] for i in items} for c in m.COMPOSITIONS}
        for i in items:
            if m.is_be5(i):
                static["vo12_be0"][i] = list(static["vo12_be0"][m.item_parts(i)[0]])
                if rng.random() < 0.3:
                    c = rng.choice(["vo4_be12", "vo12_be12"])
                    static[c][i] = list(static[c][m.item_parts(i)[0]])
        transition = {s: {i: [[rng.choice(pool) * rng.choice([1.0, 1.1]) for _ in range(3)] for _ in range(3)]
                          for i in items} for s in m.SCENARIOS}
        b = _bytes(items=items)
        for c in ("vo4_be12", "vo12_be12"):
            for i in items[:7]:
                b[c][i] = [10 * rng.randint(100, 100_000) for _ in range(3)]
                r = rng.choice([Fraction(1, 20), Fraction(9, 10), Fraction(8999, 10000), Fraction(1)])
                b[c][i + BE5] = [int(x * r) for x in b[c][i]]
        guard = bg.be_guard(items, b)
        sel = bg.select_payload_guarded(items, static, transition, guard)
        excluded, best, p2, p1_cand = _spec_selection(items, static, transition, b)
        assert {c: guard[c]["excluded"] for c in m.COMPOSITIONS} == excluded
        assert sel["p2_by_composition"] == best and sel["p2_schedule_by_scenario"] == p2
        for s in m.SCENARIOS:
            assert sel["p1star_by_scenario"][s] in p1_cand[s]
            assert sel["p1star_by_scenario"][s] == min(p1_cand[s], key=lambda i: (sel["p1star_scores"][s][i],
                                                                                   items.index(i)))
            for k, comp in enumerate(m.PHASE_COMPOSITIONS[s]):
                assert p2[s][k] not in excluded[comp] and sel["p1star_by_scenario"][s] not in excluded[comp]
        original = {str(p): m.select_payload(items, static, transition) for p in m.PAYLOADS}
        diff = bg.schedule_diff(original, {str(p): sel for p in m.PAYLOADS}, {str(p): guard for p in m.PAYLOADS})
        assert bg.CAUSE_OTHER not in {c["cause"] for r in diff for c in r["changed_phases"]}
        assert {(r["payload"], r["scenario"], r["policy"]) for r in diff if r["changed"]} == {
            (p, s, pol) for p in m.PAYLOADS for s in m.SCENARIOS for pol, a, g in (
                ("P1star", original[str(p)]["p1star_by_scenario"][s], sel["p1star_by_scenario"][s]),
                ("P2", original[str(p)]["p2_schedule_by_scenario"][s], sel["p2_schedule_by_scenario"][s])) if a != g}


def test_be_free_composition_and_excluded_pair_never_inherit():
    """BE 없는 조성은 보호 표가 비고(결정 66 그대로), BE 있는 조성의 BE 짝이 정확히 동률이어도 빠진 짝은 이어받지 않는다."""
    static = _distinct_static()
    static["vo12_be12"][m.M2 + BE5] = [1000.0] * 3
    static["vo12_be12"][m.M2] = [1000.0] * 3             # vo12_be12에서 BE 짝 정확한 동률(최선 = M2, BE3 먼저)
    static["vo4_be12"][cs.M3 + BE5] = [500.0] * 3          # S3a 첫 구간 BE5
    sel = bg.select_payload_guarded(ITEMS14, static, _transition(), NO_GUARD)
    assert sel["p2_schedule_by_scenario"]["S3a"] == [cs.M3 + BE5, m.M2 + BE5, cs.M3 + BE5]  # 짝 동률 → BE5 이어받음
    guard = _guard_with({"vo12_be12": [m.M2 + BE5]})
    sel = bg.select_payload_guarded(ITEMS14, static, _transition(), guard)
    assert sel["p2_schedule_by_scenario"]["S3a"] == [cs.M3 + BE5, m.M2, cs.M3 + BE5]       # 빠진 짝은 이어받지 않음
    assert sel["p2_be_pair_tied_by_scenario"]["S3a"] == [False, False, False]
    assert guard["vo12_be0"]["excluded"] == [] and sel["p2_be_inherited_by_scenario"]["S3b"] == [False, True, False]


# ----------------------------------------------------------------------
# 4. 일정 차이·까닭·관문 재실행 칸·작업 목록
# ----------------------------------------------------------------------
def _pair_selection():
    """16000 B에서만 vo12_be12 최선 M2+BE5가 빠지는 두 크기 선택(160 B는 같다)."""
    static = _distinct_static()
    static["vo12_be12"][m.M2 + BE5] = [1000.0] * 3
    transition = _transition(value=lambda s, i: [1.0, 2.0, 1.0] if i == m.M2 + BE5 else [1.0, 1.1, 1.0])
    original = {str(p): m.select_payload(ITEMS14, static, transition) for p in m.PAYLOADS}
    guards = {"16000": _guard_with({"vo12_be12": [m.M2 + BE5]}), "160": NO_GUARD}
    guarded = {p: bg.select_payload_guarded(ITEMS14, static, transition, guards[p]) for p in original}
    return original, guarded, guards


def test_schedule_diff_causes_replay_and_tasks():
    original, guarded, guards = _pair_selection()
    diff = bg.schedule_diff(original, guarded, guards)
    assert [(r["payload"], r["scenario"], r["policy"]) for r in diff] == [
        (p, s, pol) for p in (16000, 160) for s in ("S3a", "S3b") for pol in ("P1star", "P2")]
    changed = {(r["payload"], r["scenario"], r["policy"]): r for r in diff if r["changed"]}
    assert set(changed) == {(16000, "S3a", "P2"), (16000, "S3b", "P2")}
    s3b = changed[(16000, "S3b", "P2")]
    assert [(c["phase"], c["cause"]) for c in s3b["changed_phases"]] == [
        ("p1-vo12-be12", bg.CAUSE_EXCLUDED), ("p2-vo12-be0", bg.CAUSE_INHERITED), ("p3-vo12-be12", bg.CAUSE_EXCLUDED)]
    assert [c["cause"] for c in changed[(16000, "S3a", "P2")]["changed_phases"]] == [bg.CAUSE_EXCLUDED]
    replay = bg.replay_choice(diff)
    assert replay == dict(payload=16000, scenario="S3a", policy="P1star", seed=19)  # 16000 S3a P2는 바뀜 → 다음 칸
    ev_sha = "e" * 64
    tasks = bg.build_tasks("menu_v2_be", diff, replay, ev_sha)
    assert len(tasks) == 1 + 2 * 5 and [t["task_id"] for t in tasks] == [f"bg-{i:03d}" for i in range(11)]
    gate, new = tasks[0], tasks[1:]
    s3 = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in m.enumerate_tasks("menu_v2_be") if t["stage"] == "evaluation"}
    assert gate["run_task"] == s3[(16000, "S3a", "P1star", 19)] and gate["schedule"] == gate["original_schedule"]
    assert gate["binding"] == dict(variant="replay", policy="P1star", schedule=gate["schedule"], s3_eval_plan_sha=ev_sha)
    for t in new:
        orig = s3[(t["payload"], t["scenario"], t["policy"], t["seed"])]
        rt = t["run_task"]
        assert rt["variant"] == "beguard" and rt["task_id"] == t["task_id"] and rt["stage"] == "evaluation"
        assert {k: v for k, v in rt.items() if k not in ("variant", "task_id", "task_key")} == \
            {k: v for k, v in orig.items() if k not in ("task_id", "task_key")}
        assert rt["task_key"] == cs.sha(cs.canonical({k: v for k, v in rt.items() if k not in ("task_id", "task_key")}))
        assert t["original_task_id"] == orig["task_id"] and t["schedule"] != t["original_schedule"]
    sub = bg.subsets(tasks)
    assert sub["gate"] == ["bg-000"] and len(sub["guarded"]) == 10
    assert [(tasks[int(x[3:])]["policy"], tasks[int(x[3:])]["seed"]) for x in sub["cpython-crosscheck"]] == [("P2", 21)]


def test_no_change_means_no_new_runs_and_p0_fallback():
    original, guarded, guards = _pair_selection()
    same = bg.schedule_diff(original, original, {p: NO_GUARD for p in original})
    assert not any(r["changed"] for r in same)
    structure = bg.derive_structure("menu_v2_be", original, original, {p: NO_GUARD for p in original}, "e" * 64)
    assert structure["counts"]["guarded"] == 0 and structure["subsets"]["cpython-crosscheck"] == ["bg-000"]
    assert structure["replay"] == dict(payload=16000, scenario="S3a", policy="P2", seed=19)
    every = [dict(r, changed=True) for r in same]
    assert bg.replay_choice(every) == dict(payload=16000, scenario="S3a", policy="P0", seed=19)
    tasks = bg.build_tasks("menu_v2_be", [dict(r, changed=False) for r in same],
                           dict(payload=16000, scenario="S3a", policy="P0", seed=19), "e" * 64)
    assert tasks[0]["schedule"] is None and tasks[0]["binding"]["schedule"] is None


# ----------------------------------------------------------------------
# 5. 전 과정(합성 기록)
# ----------------------------------------------------------------------
#: 합성 정적 BE 성공 바이트: 16000 B VO12·BE12에서 BE5가 BE를 굶긴다(0.05배, RESULTS-cwds-followup §2.2의 모양),
#: 다른 BE 있는 조건은 1.02배, BE 없는 조성은 0(X·X+BE5 같음 — S3 관문의 BE 동일성 점검이 그대로 통과).
STARVE = {(16000, "vo12_be12"): (5, 100)}


def static_be_bytes(task):
    comp = task["composition"]
    if not m.COMPOSITIONS[comp][1]:
        return 0, 0
    combo, be = m.item_parts(task["item"])
    h = int(cs.sha(f"be|{task['payload']}|{comp}|{combo}|{task['seed']}".encode())[:6], 16)
    sta = 3_000_000 + h % 1_000_000
    if be == m.BE_AIFSN_HANDLE:
        num, den = STARVE.get((task["payload"], comp), (102, 100))
        sta = sta * num // den
    return sta, sta // 4


def s3_fake_measure(task, schedule):
    result, rl, _ = base.fake_data(task, schedule)
    if task["kind"] == "static":
        sta, ap = static_be_bytes(task)
        result["be"] = dict(model_success_bytes=sta + ap)
        result["event_summary"] = dict(x=1, be=dict(sta=dict(model_success_bytes=sta), ap=dict(model_success_bytes=ap)))
    return result, rl, dict(episode_wall_s=0.0)


def bg_fake_measure(task, schedule):
    assert schedule == task["schedule"]
    return s3_fake_measure(task["run_task"], schedule)


@pytest.fixture(scope="module")
def s3(tmp_path_factory):
    """합성 S3 상한 전 과정(관문 → compat → 선택 → freeze → 평가 → 교차 확인 → summarize → audit)."""
    return _synthetic_s3(tmp_path_factory.mktemp("s3bg"))


def _synthetic_s3(root):
    plan = m.plan_value("0" * 40, m.source_hashes(), "menu_v2_be")
    plan_path = root / "plan.json"
    cs.immutable_json(plan_path, plan)
    out, cpy = root / "main", root / "cpython"
    run = functools.partial(m.run_tasks, plan_path, workers=0, measure_fn=s3_fake_measure)
    run(out, subset="gate")
    old = base.write_old_records(root / "old", plan, out)
    code, report = m.run_compat(plan_path, out, old["d32_static"], old["d32_selection"], old["s1_selection"])
    assert code == 0, report["errors"]
    run(out, subset="selection")
    eval_plan = m.freeze(plan_path, out)
    run(out, subset="evaluation")
    run(cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    assert m.crosscheck(plan_path, out, cpy, root / "crosscheck.json")[0] == 0
    m.summarize(plan_path, out, crosscheck_path=root / "crosscheck.json")
    code, audit = m.audit(plan_path, out, crosscheck_path=root / "crosscheck.json")
    assert code == 0, audit["findings"][:3]
    return dict(root=root, plan=plan, plan_path=plan_path, out=out, cross=root / "crosscheck.json", eval_plan=eval_plan)


def _bg_args(s3):
    return dict(s3_plan_path=s3["plan_path"], s3_output=s3["out"])


@pytest.fixture(scope="module")
def bgp(s3):
    """BE 보호 판 전 과정: 계획 → 관문 재실행 → compat → 새 실행 → CPython 교차 확인 → summarize → audit."""
    return _synthetic_bg(s3)


def _synthetic_bg(s3):
    root = s3["root"] / "bg"
    s3plan, s3ev, selection = bg.load_s3_selection(s3["plan_path"], s3["out"])
    plan = bg.plan_value("0" * 40, bg.source_hashes(), s3plan, s3ev, selection)
    plan_path = root / "plan.json"
    cs.immutable_json(plan_path, plan)
    assert bg.load_plan(plan_path, recompute=True) == plan
    out, cpy = root / "main", root / "cpython"
    run = functools.partial(bg.run_tasks, plan_path, workers=0, measure_fn=bg_fake_measure)
    events = {}
    guarded = bool(plan["subsets"]["guarded"])  # 빠진 항목이 일정을 바꾸지 않으면 새 실행이 없다(묶음이 빈다)
    if guarded:
        with pytest.raises(ValueError, match="관문 compat PASS 전"):
            run(out, subset="guarded")
    with pytest.raises(ValueError, match="--task-ids 또는 --subset"):
        run(out)
    assert run(out, subset="gate")["done"] == 1
    code, compat = bg.run_compat(plan_path, out, s3["plan_path"], s3["out"])
    events["compat"] = compat
    assert code == 0, (compat["errors"], [c["mismatches"][:2] for c in compat["comparisons"]])
    if guarded:
        assert run(out, subset="guarded")["done"] == plan["counts"]["guarded"]
        with pytest.raises(ValueError, match="관문"):
            run(cpy, subset="guarded")  # 관문 보고 없는 폴더
    run(cpy, subset="cpython-crosscheck", compat_path=out / "compat.json")
    code, cross = bg.crosscheck(plan_path, out, cpy, root / "crosscheck.json")
    assert code == 0, cross
    summary = bg.summarize(plan_path, out, crosscheck_path=root / "crosscheck.json", s3_crosscheck_path=s3["cross"],
                           **_bg_args(s3))
    code, audit = bg.audit(plan_path, out, crosscheck_path=root / "crosscheck.json", s3_crosscheck_path=s3["cross"],
                           **_bg_args(s3))
    assert code == 0, audit["findings"][:5]
    return dict(root=root, plan=plan, plan_path=plan_path, out=out, cpy=cpy, cross=root / "crosscheck.json",
                summary=summary, audit=audit, events=events, s3=s3)


@pytest.mark.parametrize("starve", ["none", "all"])
def test_pipeline_without_changes_and_with_every_cell_changed(starve, tmp_path, monkeypatch):
    """두 끝: 아무것도 빠지지 않으면 새 실행 0(교차 확인 = 관문 작업, 두 판 같음), 모든 BE 있는 조성에서 BE5가 굶기면
    바뀐 칸 8 × seed 5 = 40과 관문 재실행 P0(일정 없음) — 둘 다 compat·교차 확인·summarize·audit까지 PASS."""
    monkeypatch.setattr(sys.modules[__name__], "STARVE", {} if starve == "none" else {
        (p, c): (5, 100) for p in m.PAYLOADS for c in ("vo4_be12", "vo12_be12")})
    run = _synthetic_bg(_synthetic_s3(tmp_path))
    plan, summary = run["plan"], run["summary"]
    assert run["audit"]["status"] == "PASS"
    if starve == "none":
        assert plan["counts"]["guarded"] == 0 and plan["subsets"]["cpython-crosscheck"] == plan["subsets"]["gate"]
        assert summary["variants"]["original"] == summary["variants"]["beguard"]
    else:
        assert plan["counts"]["guarded"] == plan["counts"]["max_guarded"] == 40
        assert plan["replay"]["policy"] == "P0" and plan["tasks"][0]["schedule"] is None
        assert run["events"]["compat"]["comparisons"][0]["equal"] is True


def test_plan_guard_and_schedule_changes_on_synthetic_records(bgp):
    plan, s3 = bgp["plan"], bgp["s3"]
    g16, g160 = plan["guard"]["16000"], plan["guard"]["160"]
    assert g16["vo12_be12"]["excluded"] == ITEMS14[7:] and g16["vo4_be12"]["excluded"] == []
    assert all(g160[c]["excluded"] == [] for c in m.COMPOSITIONS) and g16["vo12_be0"]["rows"] == []
    assert all(0.04 < r["ratio"] < 0.06 for r in g16["vo12_be12"]["rows"])
    sel = s3["eval_plan"]["selection"]
    assert plan["original_selection"] == sel  # 원래 판 = S3 평가 계획 그대로
    assert sel["16000"]["p2_by_composition"]["vo12_be12"] == m.M2 + BE5  # 합성 자료: 원래 최선이 굶기는 BE5
    gsel = plan["guarded_selection"]
    assert not m.is_be5(gsel["16000"]["p2_by_composition"]["vo12_be12"])
    assert gsel["160"]["p2_by_composition"] == sel["160"]["p2_by_composition"]
    changed = {(c["payload"], c["scenario"], c["policy"]) for c in plan["changed_cells"]}
    assert {(16000, "S3a", "P2"), (16000, "S3b", "P2")} <= changed and all(p == 16000 for p, _, _ in changed)
    assert plan["counts"]["guarded"] == 5 * len(changed) <= plan["counts"]["max_guarded"] == 40
    s3b = next(r for r in plan["schedule_diff"] if (r["payload"], r["scenario"], r["policy"]) == (16000, "S3b", "P2"))
    assert s3b["original"] == [m.M2 + BE5, cs.M4 + BE5, m.M2 + BE5]
    assert [c["cause"] for c in s3b["changed_phases"]] == [bg.CAUSE_EXCLUDED, bg.CAUSE_INHERITED, bg.CAUSE_EXCLUDED]
    assert s3b["guarded"][1] == cs.M4  # BE 없는 구간은 보호 판 첫 구간의 BE AIFSN 3을 잇는다
    order = [(p, sc, pol) for p in m.PAYLOADS for sc in m.SCENARIOS for pol in ("P2", "P1star")]
    index = {(r["payload"], r["scenario"], r["policy"]): r for r in plan["schedule_diff"]}
    first = next(k for k in order if not index[k]["changed"])
    assert plan["replay"] == dict(payload=first[0], scenario=first[1], policy=first[2], seed=19)
    gate = plan["tasks"][0]
    assert gate["group"] == "gate" and gate["run_task"]["task_id"] == gate["original_task_id"]
    assert gate["schedule"] == index[first]["original"] == index[first]["guarded"]
    assert bgp["events"]["compat"]["comparisons"][0]["fingerprint_equal"] is True


def test_plan_requires_completed_s3_selection(s3, tmp_path):
    out = tmp_path / "main"
    shutil.copytree(s3["out"], out)
    (out / "eval_plan.json").unlink()
    with pytest.raises(ValueError, match="고정 평가 계획이 없다"):
        bg.load_s3_selection(s3["plan_path"], out)
    shutil.copy(s3["out"] / "eval_plan.json", out / "eval_plan.json")
    victim = s3["plan"]["subsets"]["selection"][-1]
    (out / "tasks" / f"{victim}.json").unlink()
    with pytest.raises(ValueError, match="완료 기록 없음"):
        bg.load_s3_selection(s3["plan_path"], out)
    (out / "compat.json").unlink()
    with pytest.raises(ValueError, match="관문 compat PASS"):
        bg.load_s3_selection(s3["plan_path"], out)


def test_pipeline_end_to_end_side_by_side(bgp):
    s, plan = bgp["summary"], bgp["plan"]
    assert bgp["audit"]["status"] == "PASS" and s["draft"] is True
    assert set(s["variants"]) == set(bg.VARIANTS)
    s3_summary = cs.read_json(bgp["s3"]["out"] / "summary" / "summary.json")
    for v in bg.VARIANTS:
        r = s["variants"][v]
        assert r["decision69"]["rl_training"] == bool(r["decision29"]["met_16000"])
        assert r["decision53"]["gain_at_160"] == bool(r["decision29"]["met_160"])
    orig = s["variants"]["original"]
    assert orig["decision29"] == s3_summary["decision29"]  # 원래 판 = S3 요약 그대로
    for p in ("160", "16000"):
        for sc in m.SCENARIOS:
            a, b = (s["variants"][v]["comparison"][p][sc] for v in bg.VARIANTS)
            assert a["schedules"]["P0"] is None and a["schedules"]["P2"] == s3_summary["evaluation"][p][sc]["schedules"]["P2"]
            for label in m.phase_labels(sc):
                assert a["phases"][label]["gate"] == s3_summary["evaluation"][p][sc]["phases"][label]["gate"]
                p0a, p0b = (dict(x["phases"][label]["policies"]["P0"]) for x in (a, b))
                assert p0a.pop("vs_p2") is not None and p0b.pop("vs_p2") is not None
                assert p0a == p0b  # P0는 두 판에서 같은 기록(P2 대비 차이만 그 판의 P2를 따른다)
            if p == "160":
                assert a == b  # 160 B는 일정이 같아 원래 기록을 그대로 쓴다
            else:
                assert a["schedules"]["P2"] != b["schedules"]["P2"]
                assert (a["group_completion_p95_us"]["P0"] is not None) and b["group_completion_p95_us"]["P2"] is not None
    md = (bgp["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "결정 69" in md and "BE 보호 표" in md and "✗ 뺌" in md and "저자가 정한다" in md
    assert "M2+BE5" in md and "결정 66 이어받기" in md and "묶음 완료" in md
    rows = s["rows"]
    assert len(rows) == 2 * 2 * 2 * (3 * 3 + 3) and {r["variant"] for r in rows} == set(bg.VARIANTS)
    assert any(r["changed_by_guard"] for r in rows if r["variant"] == "beguard")
    assert s["new_runs"]["count"] == plan["counts"]["guarded"]
    assert s["provenance"]["crosscheck"]["status"] == "PASS" and s["provenance"]["s3_crosscheck"]["status"] == "PASS"


def test_gate_replay_mismatch_blocks_guarded_runs(bgp, tmp_path):
    """관문 재실행이 원래 기록과 한 잎이라도 다르면 compat FAIL이고 `run`은 새 실행을 배정하지 않는다."""
    def perturbed(task, schedule):
        result, rl, timing = bg_fake_measure(task, schedule)
        result["phases"][1]["worst_vo_p95_us"] += 0.5
        return result, rl, timing

    out = tmp_path / "main"
    run = functools.partial(bg.run_tasks, bgp["plan_path"], workers=0)
    assert run(out, subset="gate", measure_fn=perturbed)["done"] == 1
    code, report = bg.run_compat(bgp["plan_path"], out, **_bg_args(bgp["s3"]))
    assert code == 1 and report["mismatched"] == bgp["plan"]["subsets"]["gate"]
    assert {x["field"] for x in report["comparisons"][0]["mismatches"]} == {"result.phases"}
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        run(out, subset="guarded", measure_fn=bg_fake_measure)
    empty = tmp_path / "empty"
    code, report = bg.run_compat(bgp["plan_path"], empty, **_bg_args(bgp["s3"]))
    assert (code, report["status"], report["missing"]) == (3, "INCOMPLETE", bgp["plan"]["subsets"]["gate"])
    # 다른 폴더의 PASS 보고로 이 폴더의 다른 관문 기록을 건너뛰지 못한다
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        run(out, subset="guarded", measure_fn=bg_fake_measure, compat_path=bgp["out"] / "compat.json")


def test_cli_commands_as_in_readme(bgp, tmp_path, capsys):
    """README의 명령 모양(`main`) — run(재개)·compat·crosscheck·summarize·audit가 같은 인자 이름으로 돈다."""
    s3 = bgp["s3"]
    out = _copy(bgp, tmp_path)
    S = ["--s3-plan", str(s3["plan_path"]), "--s3-output", str(s3["out"])]
    P = ["--plan", str(bgp["plan_path"])]
    assert bg.main(["run", *P, "--output", str(out), "--workers", "0", "--subset", "guarded"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["done"] == bgp["plan"]["counts"]["guarded"]
    assert bg.main(["compat", *P, "--output", str(out), *S]) == 0
    cross = tmp_path / "crosscheck.json"
    assert bg.main(["crosscheck", *P, "--a", str(out), "--b", str(bgp["cpy"]), "--report", str(cross)]) == 0
    common = [*P, "--output", str(out), *S, "--crosscheck", str(cross), "--s3-crosscheck", str(s3["cross"])]
    assert bg.main(["summarize", *common]) == 0
    assert bg.main(["audit", *common, "--report", str(tmp_path / "audit.json")]) == 0
    assert cs.read_json(tmp_path / "audit.json")["status"] == "PASS"
    with pytest.raises(SystemExit):
        bg.main(["run", *P, "--output", str(out)])  # 묶음·ID 없는 run은 없다


def test_compat_waits_for_original_record_and_run_refuses_s3_folder(bgp, tmp_path):
    """S3 평가가 아직 관문 칸(seed 19)에 닿지 않았으면 FAIL이 아니라 INCOMPLETE(3). S3 결과 폴더에 BE 보호 판을 돌리면
    실행 표지(manifest)가 달라 거부한다(원래 기록 폴더를 섞지 않는다)."""
    s3 = bgp["s3"]
    s3_out = tmp_path / "s3main"
    shutil.copytree(s3["out"], s3_out)
    gate = bgp["plan"]["tasks"][0]
    (s3_out / "tasks" / f"{gate['original_task_id']}.json").unlink()
    code, report = bg.run_compat(bgp["plan_path"], bgp["out"], s3["plan_path"], s3_out, report=tmp_path / "c.json")
    assert (code, report["status"], report["errors"]) == (3, "INCOMPLETE", [])
    assert report["waiting_for_original"] == [gate["task_id"]]
    with pytest.raises(ValueError, match="기존 기록과 불일치"):
        bg.run_tasks(bgp["plan_path"], s3_out, workers=0, subset="gate", measure_fn=bg_fake_measure)


def test_run_resume_and_binding_tamper(bgp, tmp_path):
    out = tmp_path / "main"
    shutil.copytree(bgp["out"], out)
    calls = []

    def counting(task, schedule):
        calls.append(task["task_id"])
        return bg_fake_measure(task, schedule)

    result = bg.run_tasks(bgp["plan_path"], out, workers=0, subset="guarded", measure_fn=counting)
    assert result["done"] == bgp["plan"]["counts"]["guarded"] and calls == []
    tid = bgp["plan"]["subsets"]["guarded"][0]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["binding"]["schedule"] = rec["task"]["original_schedule"]
    path.write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="고정"):
        bg.run_tasks(bgp["plan_path"], out, workers=0, subset="guarded", measure_fn=counting)
    status = cs.read_json(bgp["out"] / "status.json")
    assert status["final"] is True and not (bgp["out"] / "run.lock").exists()
    assert cs.read_json(bgp["out"] / "manifest.json")["experiment"] == bg.EXPERIMENT


def test_load_plan_checks_structure_and_recompute(bgp, tmp_path):
    plan = bgp["plan"]

    def write(mutate):
        bad = copy.deepcopy(plan)
        mutate(bad)
        path = tmp_path / f"p{len(list(tmp_path.iterdir()))}.json"
        path.write_bytes(cs.canonical(bad))
        return path

    # BE 바이트를 바꾸면 보호 표가 달라진다(구조 검사)
    path = write(lambda p: p["inputs"]["16000"]["be_success_bytes"]["vo12_be12"].__setitem__(
        m.M2 + BE5, p["inputs"]["16000"]["be_success_bytes"]["vo12_be12"][m.M2]))
    with pytest.raises(ValueError, match="BE 보호 표"):
        bg.load_plan(path)
    # 보호 판 조성 최선을 원래 판으로 되돌리면(일정·작업까지 맞춰도) 구조 검사가 잡는다
    def revert(p):
        p["guarded_selection"]["16000"]["p2_by_composition"]["vo12_be12"] = m.M2 + BE5
    with pytest.raises(ValueError, match="조성 최선"):
        bg.load_plan(write(revert))
    # 정적 입력만 바꾸면 구조 검사는 통과하고(부동소수 계산 없는 PyPy 경로) 다시 계산하면 잡는다
    path = write(lambda p: p["inputs"]["160"]["static_p95_us"]["vo4_be12"][cs.M3].__setitem__(0, 1.0))
    assert bg.load_plan(path)["experiment"] == bg.EXPERIMENT
    with pytest.raises(ValueError, match="다시 계산"):
        bg.load_plan(path, recompute=True)
    with pytest.raises(ValueError, match="작업 목록"):
        bg.load_plan(write(lambda p: p["tasks"][1]["run_task"].__setitem__("seed", 99)))
    with pytest.raises(ValueError, match="설계"):
        bg.load_plan(write(lambda p: p["design"].__setitem__("replay", "x")))


def test_plan_value_refuses_mismatched_s3_inputs(bgp):
    s3 = bgp["s3"]
    s3plan, s3ev, selection = bg.load_s3_selection(s3["plan_path"], s3["out"])
    partial = dict(list(selection.items())[:-1])
    with pytest.raises(ValueError, match="선택 단계가 끝난 뒤"):
        bg.plan_value("0" * 40, bg.source_hashes(), s3plan, s3ev, partial)
    bad = copy.deepcopy(s3ev)
    bad["selection"]["160"]["p1star_by_scenario"]["S3a"] = ITEMS14[-1]
    with pytest.raises(ValueError, match="원래 판 선택"):
        bg.plan_value("0" * 40, bg.source_hashes(), s3plan, bad, selection)


def _copy(bgp, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(bgp["out"], root / "main")
    return root / "main"


def _audit(bgp, out):
    return bg.audit(bgp["plan_path"], out, crosscheck_path=bgp["cross"], s3_crosscheck_path=bgp["s3"]["cross"],
                    report=out.parent / "audit.json", **_bg_args(bgp["s3"]))


def _rewrite_summary(out, mutate):
    """summary.json을 고치고 items.csv·summary.md·동반 SHA까지 일관되게 다시 쓴다(정교한 변조)."""
    path = out / "summary" / "summary.json"
    value = cs.read_json(path)
    value.pop("companion_sha256")
    mutate(value)
    bg.write_summary_set(out / "summary", value)


def _t_decision69(v):
    d = v["variants"]["beguard"]["decision69"]
    d["rl_training"] = not d["rl_training"]


def _t_gate(v):
    g = v["variants"]["beguard"]["comparison"]["16000"]["S3a"]["phases"]["p2-vo12-be12"]["gate"]
    g["gate_numeric_conditions_met"] = not g["gate_numeric_conditions_met"]


def _t_p2_mean(v):
    x = v["variants"]["beguard"]["comparison"]["16000"]["S3b"]["phases"]["p1-vo12-be12"]["policies"]["P2"]
    x["p95_us"]["mean"] += 100.0
    row = next(r for r in v["rows"] if (r["variant"], r["payload"], r["scenario"], r["phase"], r["policy"])
               == ("beguard", 16000, "S3b", "p1-vo12-be12", "P2"))
    row["p95"]["mean"] += 100.0


def _t_guard(v):
    v["guard"]["16000"]["vo12_be12"]["excluded"] = []


def _t_cause(v):
    row = next(r for r in v["schedule_changes"] if r["changed"])
    row["changed_phases"][0]["cause"] = bg.CAUSE_OTHER


def _t_new_runs(v):
    v["new_runs"]["count"] += 5


def _t_be_flag(v):
    x = v["variants"]["beguard"]["comparison"]["16000"]["S3a"]["whole"]["P2"]["be_success_bytes_vs_p0"]
    x["flag_decrease_10pct"] = not x["flag_decrease_10pct"]


def _t_group(v):
    v["variants"]["beguard"]["comparison"]["16000"]["S3b"]["group_completion_p95_us"]["P2"]["mean"] *= 0.9


def _t_text69(v):
    """결정 69 읽기 문장만 반대로(플래그는 그대로)."""
    d = v["variants"]["beguard"]["decision69"]
    d["text"] = ("16000 B에서 결정 28 관문을 넘은 구간이 없다 — 결정 69 읽기: RL 생략." if d["rl_training"] else
                 "16000 B에서 결정 28 관문을 넘은 구간이 있다 — 결정 69 읽기: RL 학습(결정 52·61).")


def _t_reduction(v):
    v["variants"]["original"]["comparison"]["160"]["S3b"]["phases"]["p2-vo12-be0"]["gate"]["p2_reduction_pct"] += 1.0


def _t_alt_p1star(v):
    alt = v["selection"]["beguard"]["16000"]["p1star_with_original_reference_informational"]
    alt["S3a"] = ITEMS14[-1] if alt["S3a"] != ITEMS14[-1] else ITEMS14[0]


def _t_swap_variants(v):
    """두 판의 평가 블록을 맞바꾼다(보호 판 결과를 원래 판인 것처럼)."""
    a, b = v["variants"]["original"], v["variants"]["beguard"]
    v["variants"]["original"], v["variants"]["beguard"] = b, a


def _t_text53(v):
    """결정 53 읽기 문장만 반대로(160 B 주판정 — summary.md 1절에 실린다, 깨뜨리기 패스에서 감사가 놓쳤다)."""
    d = v["variants"]["beguard"]["decision53"]
    d["text"] = ("160 B에서 관문 수치 조건을 충족한 구간이 없다 — 바꿈." if d["gain_at_160"] else
                 f"160 B에서 관문 수치 조건을 충족한 구간이 있다({d['category']}) — 바꿈.")


def _t_met16000(v):
    """결정 29의 16000 B 충족 목록(summary.md 1절)만 바꾼다(결정 69 구간 목록은 그대로)."""
    d = v["variants"]["original"]["decision29"]
    d["met_16000"] = [] if d["met_16000"] else [["S3a", "p2-vo12-be12"]]


def _t_new_runs_max(v):
    v["new_runs"]["max"] = 999


def _t_new_runs_cells(v):
    v["new_runs"]["cells"] = v["new_runs"]["cells"][1:]


def _t_csv_composition(v):
    row = next(r for r in v["rows"] if r["phase"] != "whole" and r["variant"] == "beguard")
    row["composition"], row["be_active"] = "vo12_be0", False


def _t_flag_pct(v):
    flags = next(v["variants"][x]["be_cost_flags"] for x in bg.VARIANTS if v["variants"][x]["be_cost_flags"])
    flags[0]["relative_change_pct"] = -10.5


def _t_flag_active(v):
    flags = next(v["variants"][x]["be_cost_flags"] for x in bg.VARIANTS if v["variants"][x]["be_cost_flags"])
    flags[0]["be_active"] = not flags[0]["be_active"]


@pytest.mark.parametrize("mutate", [_t_decision69, _t_gate, _t_p2_mean, _t_guard, _t_cause, _t_new_runs, _t_be_flag,
                                    _t_group, _t_swap_variants, _t_text69, _t_reduction, _t_alt_p1star, _t_text53,
                                    _t_met16000, _t_new_runs_max, _t_new_runs_cells, _t_csv_composition, _t_flag_pct,
                                    _t_flag_active])
def test_audit_catches_consistent_summary_rewrite(bgp, tmp_path, mutate):
    out = _copy(bgp, tmp_path)
    assert _audit(bgp, out)[0] == 0
    _rewrite_summary(out, mutate)
    code, report = _audit(bgp, out)
    assert code == 1 and not {f["kind"] for f in report["findings"]} & {"companion", "missing_value"}, report["findings"]


def test_audit_catches_record_and_companion_tampering(bgp, tmp_path):
    out = _copy(bgp, tmp_path)
    tid = bgp["plan"]["subsets"]["guarded"][3]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["phases"][0]["worst_vo_p95_us"] += 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    code, report = _audit(bgp, out)
    assert code == 1 and {"p95", "summary"} <= {f["kind"] for f in report["findings"]}
    out = _copy(bgp, tmp_path / "b")
    md = out / "summary" / "summary.md"
    md.write_text(md.read_text(encoding="utf-8").replace("RL 생략", "RL 학습").replace("RL 학습(결정", "RL 생략(결정"),
                  encoding="utf-8")
    code, report = _audit(bgp, out)
    assert code == 1 and "companion" in {f["kind"] for f in report["findings"]}


def test_summarize_refuses_bad_provenance(bgp, tmp_path):
    s3 = bgp["s3"]
    out = _copy(bgp, tmp_path)
    cross = cs.read_json(bgp["cross"])
    cross["status"] = "FAIL"
    bad_cross = tmp_path / "cross.json"
    bad_cross.write_bytes(cs.canonical(cross))
    kw = dict(s3_crosscheck_path=s3["cross"], summary_dir=tmp_path / "s", **_bg_args(s3))
    with pytest.raises(ValueError, match="crosscheck"):
        bg.summarize(bgp["plan_path"], out, crosscheck_path=bad_cross, **kw)
    # S3 요약의 평가 표가 다르면(원래 판이 S3 보고와 갈라지면) 거부
    s3_summary = cs.read_json(s3["out"] / "summary" / "summary.json")
    s3_summary["evaluation"]["160"]["S3a"]["phases"]["p1-vo4-be12"]["gate"]["relative_regret_pct"] += 1.0
    other = tmp_path / "s3summary.json"
    other.write_bytes(cs.canonical(s3_summary))
    with pytest.raises(ValueError, match="S3 요약"):
        bg.summarize(bgp["plan_path"], out, crosscheck_path=bgp["cross"], s3_summary_path=other, **kw)
    # 새 기록 하나가 없으면 거부
    (out / "tasks" / f"{bgp['plan']['subsets']['guarded'][-1]}.json").unlink()
    with pytest.raises(ValueError, match="완료 기록 없음"):
        bg.summarize(bgp["plan_path"], out, crosscheck_path=bgp["cross"], **kw)


def test_foreign_or_stale_gate_report_is_refused(bgp, tmp_path):
    """관문 보고: S3의 compat·옛 계획의 PASS·비교 없는 PASS로는 새 실행이 배정되지 않는다. 다른 S3 기록과 비교한 PASS
    (원래 기록 SHA가 이 S3 평가 기록과 다름)는 summarize가 거부하고 audit가 FAIL로 잡는다(깨뜨리기 패스에서 둘 다 통과했다)."""
    out = _copy(bgp, tmp_path)
    for path in (out / "tasks").glob("bg-*.json"):
        if path.stem not in bgp["plan"]["subsets"]["gate"]:
            path.unlink()

    def run(report):
        return bg.run_tasks(bgp["plan_path"], out, workers=0, subset="guarded", measure_fn=bg_fake_measure,
                            compat_path=report)

    good = cs.read_json(out / "compat.json")
    for name, mutate in (("stale", lambda c: c.__setitem__("plan_sha", "f" * 64)),
                         ("empty", lambda c: c.__setitem__("comparisons", []))):
        bad = copy.deepcopy(good)
        mutate(bad)
        (tmp_path / f"{name}.json").write_bytes(cs.canonical(bad))
        with pytest.raises(ValueError, match="관문 compat PASS 전"):
            run(tmp_path / f"{name}.json")
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        run(bgp["s3"]["out"] / "compat.json")
    # 다른 S3 기록과 비교한 PASS 보고
    out = _copy(bgp, tmp_path / "b")
    foreign = cs.read_json(out / "compat.json")
    foreign["comparisons"][0]["original_result_sha"] = "a" * 64
    (out / "compat.json").write_bytes(cs.canonical(foreign))
    with pytest.raises(ValueError, match="이 S3 평가 기록과 비교한 것이 아니다"):
        bg.summarize(bgp["plan_path"], out, crosscheck_path=bgp["cross"], s3_crosscheck_path=bgp["s3"]["cross"],
                     summary_dir=tmp_path / "s", **_bg_args(bgp["s3"]))
    code, report = _audit(bgp, out)
    assert code == 1 and [f["kind"] for f in report["findings"]] == ["compat"]


def test_crosscheck_requires_tasks_in_both_folders(bgp, tmp_path):
    cpy = tmp_path / "cpython"
    shutil.copytree(bgp["cpy"], cpy)
    first = bgp["plan"]["subsets"]["cpython-crosscheck"][0]
    (cpy / "tasks" / f"{first}.json").unlink()
    code, value = bg.crosscheck(bgp["plan_path"], bgp["out"], cpy, tmp_path / "x.json")
    assert code == 1 and value["missing"] == [first] and value["experiment"] == bg.EXPERIMENT
    with pytest.raises(ValueError, match="평가 계획 파일이 없다"):
        bg.crosscheck(bgp["plan_path"], bgp["s3"]["out"], bgp["cpy"], tmp_path / "y.json")  # S3 폴더를 잘못 준 경우


def test_cpython_only_commands_refuse_other_interpreters(bgp, monkeypatch, tmp_path):
    s3 = bgp["s3"]
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    calls = [
        lambda: bg.create_plan(tmp_path / "p.json", s3["plan_path"], s3["out"]),
        lambda: bg.run_compat(bgp["plan_path"], bgp["out"], **_bg_args(s3)),
        lambda: bg.summarize(bgp["plan_path"], bgp["out"], crosscheck_path=bgp["cross"], s3_crosscheck_path=s3["cross"],
                             summary_dir=tmp_path / "s", **_bg_args(s3)),
        lambda: bg.audit(bgp["plan_path"], bgp["out"], crosscheck_path=bgp["cross"], s3_crosscheck_path=s3["cross"],
                         report=tmp_path / "a.json", **_bg_args(s3)),
        lambda: bg.crosscheck(bgp["plan_path"], bgp["out"], bgp["cpy"], tmp_path / "c.json"),
    ]
    for call in calls:
        with pytest.raises(SystemExit, match="CPython"):
            call()
    out = tmp_path / "main"
    shutil.copytree(bgp["out"], out)
    result = bg.run_tasks(bgp["plan_path"], out, workers=0, subset="guarded", measure_fn=bg_fake_measure)
    assert result["done"] == bgp["plan"]["counts"]["guarded"]  # run은 PyPy에서도 돈다


@pytest.mark.skipif(shutil.which("pypy3") is None, reason="pypy3 없음")
def test_pypy_run_path_loads_plan_and_resumes(bgp, tmp_path):
    """실제 PyPy: CLI `run`이 계획을 읽고(구조 검사) 끝난 기록을 검증해 건너뛴다(새 측정 없음)."""
    out = tmp_path / "main"
    shutil.copytree(bgp["out"], out)
    proc = subprocess.run(["pypy3", str(REPO / "experiments" / "s3_menu_v2_beguard.py"), "run", "--plan",
                           str(bgp["plan_path"]), "--output", str(out), "--subset", "guarded", "--workers", "0"],
                          capture_output=True, text=True, cwd=REPO)
    assert proc.returncode == 0, proc.stderr[-2000:]
    last = json.loads(proc.stdout.strip().splitlines()[-1])
    assert last["done"] == bgp["plan"]["counts"]["guarded"] and last["failed_this_run"] == []
    assert cs.read_json(out / "status.json")["python_implementation"] == "PyPy"


# ----------------------------------------------------------------------
# 6. 짧은 실제 실행
# ----------------------------------------------------------------------
TRANS_G = base.TRANS_G


def _short_task(policy, payload, scenario, seed, schedule, variant):
    s3t = base.plan_task(stage="evaluation", payload=payload, scenario=scenario, policy=policy, seed=seed)
    tid = "bg-000" if variant == "replay" else "bg-001"
    run_task = dict(s3t, **TRANS_G) if variant == "replay" else dict(bg._new_run_task(s3t, tid), **TRANS_G)
    return dict(task_id=tid, group="gate" if variant == "replay" else "guarded", stage="beguard", kind="transition",
                variant=variant, payload=payload, scenario=scenario, policy=policy, seed=seed, name=f"{policy}/{variant}",
                schedule=schedule, original_task_id=s3t["task_id"], original_schedule=schedule, run_task=run_task,
                binding=dict(variant=variant, policy=policy, schedule=schedule, s3_eval_plan_sha="e" * 64))


def test_smoke_replay_path_equals_original_measure():
    """이 모듈의 경로(측정 작업 = 원래 평가 작업)는 원래 러너의 측정과 정확히 같은 결과·RL 부가 파일을 낸다."""
    schedule = [cs.M4 + BE5, m.M1, cs.M4 + BE5]
    task = _short_task("P2", 160, "S3a", 19, schedule, "replay")
    new = bg.measure(task, schedule)
    old = m.measure(task["run_task"], schedule)
    assert new[0] == old[0] and new[1] == old[1]
    with pytest.raises(ValueError, match="일정이 계획과 다르다"):
        bg.measure(task, [m.M1] * 3)


def test_smoke_guarded_schedule_sets_be_aifsn_explicitly():
    """16000 B S3a 보호 판 모양의 P2 일정(BE5 → BE3 → BE5): 경계마다 BSS·AP에 BE AIFSN을 명시하고 실효 값을 확인한다."""
    schedule = [cs.M4 + BE5, m.M1, cs.M4 + BE5]
    task = _short_task("P2", 16000, "S3a", 21, schedule, "beguard")
    result, rl, _ = bg.measure(task, schedule)
    assert result["task"] == task["run_task"] and result["task"]["variant"] == "beguard"
    assert result["checks"]["rejections"] == 0 and result["checks"]["trace_complete"] is True
    assert [a["action"]["bss"]["0"]["edca"]["aifsn"]["BE"] for a in result["applied_actions"]] == [5, 3, 5]
    assert [a["action"]["sta"]["0"]["edca"]["aifsn"]["BE"] for a in result["applied_actions"]] == [5, 3, 5]
    assert result["params_check"]["explicit_be"] is True and result["be_aifsn_schedule"] == [5, 3, 5]
    assert rl["task_id"] == "bg-001" and result["group_diagnostics"] is not None


def test_worker_process_path(tmp_path):
    """spawn 작업자: `_worker` → 재바인딩한 `execute_task` → 이 모듈의 `measure`(PyPy 본실행과 같은 경로)."""
    from concurrent.futures import ProcessPoolExecutor

    schedule = [m.M1] * 3
    task = _short_task("P1star", 160, "S3b", 23, schedule, "beguard")
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info, binding = pool.submit(
            bg._worker, (task, schedule, task["binding"], "p" * 64, bg.source_hashes(), str(tmp_path), None)).result()
    assert binding == task["binding"] and runtime["source_sha"] == bg.source_hashes()
    assert (tmp_path / rl_info["path"]).name == "bg-001.json.gz" and result["schedule"] == schedule
    record = dict(format=m.FORMAT, status="complete", task=task, plan_sha="p" * 64, binding=binding, result=result,
                  result_sha=cs.sha(cs.canonical(result)), runtime=runtime, rl_series=rl_info)
    bg.validate_completion(record, task, "p" * 64, bg.source_hashes(), task["binding"])
    with pytest.raises(ValueError):
        bg.validate_completion(dict(record, binding=dict(binding, schedule=[cs.M4] * 3)), task, "p" * 64,
                               bg.source_hashes(), dict(binding, schedule=[cs.M4] * 3))
