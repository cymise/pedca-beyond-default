"""experiments/cwds_screen_menu45.py — 결정 45 메뉴 v2 집계(단계마다 다시 시험)의 회귀 검사.

1. 1단계 = 러너의 편입 판정(러너 시험 표 + 실제 항목 목록의 무작위 표)
2. F1(가려지는 후보는 빠진다)·F2(동률에서 진 표준 밖 값이 다시 들어오지 않는다)·F3(동률은 통과 후보 전부와)
3. BE 보호의 기준 = 처음 기준 최선으로 고정(결정 46 — 이득 기준만 지금 메뉴 최선), 기준 바이트가 없을 때는 문턱에
   닿을 때만 멈추고, 넣은 항목의 BE 바이트(0이어도)는 기준이 되지 않는다
4. 빈자리 3개 상한, 통과 후보가 없을 때 멈춤, 결정성
5. CLI는 CPython이 아니면 거부, 표 만들기 = 러너 summarize가 evaluate_rule에 넘기는 인자
6. summarize45 → audit45 전 과정(합성 기록, 러너 규칙과 갈리는 경우 포함)·러너 관문 유지
"""
from __future__ import annotations

import copy
import json
import platform
import random
import subprocess
import sys
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import cwds_screen_menu45 as m45
from test_cwds_screen import build_synthetic_screen

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"

B1, B2 = "a2_cw1-3_ds0_p4_q1", "a2_cw7-7_ds0_p1_q2"
E_STD, E_NON, E_STD2 = "a2_cw7-7_ds1_p1_q2", "a2_cw7-7_ds3_p1_q2", "a2_cw7-7_ds2_p1_q2"
N2 = "a2_cw7-7_ds-1to0_p1_q2"          # 표준 밖(dsr_min −1)
D_STD = "a2_cw3-7_ds2_p4_q1"           # 표준(CWds 2)


def entry(values, be=(100.0, 100.0, 100.0)):
    return dict(primary=list(values), be_bytes=None if be is None else list(be), be_txops=[1, 1, 1])


def both(table, has_be, baseline, eligible, nonagile=None, **kw):
    nonagile = nonagile if nonagile is not None else baseline + eligible
    return (m45.evaluate_rule45(table, has_be, baseline, eligible, nonagile, **kw),
            cs.evaluate_rule(table, has_be, baseline, eligible, nonagile, **kw))


def assert_step1_equal(r45, runner):
    assert r45["initial_verdicts"] == runner["verdicts"]
    assert r45["initial_passing"] == runner["passing"]
    assert (r45["means"], r45["known_best"], r45["baseline"]) == (runner["means"], runner["known_best"], runner["baseline"])


def test_module_import_is_stdlib_only_and_script_runs():
    code = ("import sys; sys.path.insert(0, %r); import experiments.cwds_screen_menu45; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
    # 스크립트로 부를 때(sys.path[0] = experiments/)도 러너를 찾는다.
    help_text = subprocess.run([sys.executable, str(REPO / "experiments" / "cwds_screen_menu45.py"), "--help"],
                               capture_output=True, text=True, check=True).stdout
    assert "summarize" in help_text and "audit" in help_text


# ----------------------------------------------------------------------
# 1. 1단계 = 러너의 편입 판정
# ----------------------------------------------------------------------
def test_step1_equals_runner_pass_test_on_runner_tables():
    table = {"cA": {B1: entry([100, 100, 100]), B2: entry([110, 110, 110]),
                    E_STD: entry([89, 90, 91], be=(95, 95, 95)), E_NON: entry([80, 80, 80], be=(85, 85, 85)),
                    E_STD2: entry([91, 91, 91])},
             "cB": {B1: entry([100, 100, 100], be=None), B2: entry([100, 101, 102], be=None),
                    E_STD: entry([100, 100, 100], be=None), E_NON: entry([95, 95, 95], be=None),
                    E_STD2: entry([85, 85, 85], be=None)}}
    r45, runner = both(table, {"cA": True, "cB": False}, [B1, B2], [E_STD, E_NON, E_STD2])
    assert_step1_equal(r45, runner)
    assert r45["initial_passing"] == [E_STD, E_STD2]
    # 1단계 기록의 기준 항목 = 기준 최선, 이득 식이 러너와 같은 비트
    step1 = r45["steps"][0]["candidates"][E_STD]["conditions"]["cA"]
    assert step1["reference_item"] == B1 and step1["gain_pct"] == runner["verdicts"][E_STD]["conditions"]["cA"]["gain_pct"]


def random_table(rng):
    """실제 조건 9개·기준 5·후보 13 모양의 무작위 표(이득이 문턱 근처에 자주 걸리게)."""
    baseline = [cs.M3, cs.M4, cs.M6, cs.M7, cs.BUNDLE]
    eligible = cs.eligible_items()
    table, has_be = {}, {}
    for cond in cs.conditions():
        c = cs.condition_key(cond)
        has_be[c] = cs.COMPOSITIONS[cond["composition"]][1] > 0
        level = rng.uniform(2000, 20000)
        table[c] = {}
        for item in baseline + eligible + list(cs.AGILE_ITEMS):
            factor = rng.choice([rng.uniform(0.95, 1.2), rng.uniform(0.75, 1.0)]) if item in eligible else rng.uniform(1.0, 1.15)
            values = [level * factor * rng.uniform(0.97, 1.03) for _ in cs.SEEDS]
            be = [1e6 * rng.uniform(0.8, 1.15) for _ in cs.SEEDS] if has_be[c] else [0, 0, 0]
            table[c][item] = entry(values, be=be)
    return table, has_be, baseline, eligible


def test_step1_equals_runner_pass_test_on_random_tables():
    diverged = 0
    for k in range(40):
        table, has_be, baseline, eligible = random_table(random.Random(k))
        r45, runner = both(table, has_be, baseline, eligible)
        assert_step1_equal(r45, runner)
        assert m45.compare_with_runner(r45, runner)["initial_verdicts_equal"]
        diverged += r45["added"] != runner["added"]
        # 넣은 항목은 넣은 단계에서 지금 메뉴에 대해 통과했다.
        for s in r45["steps"]:
            if s["chosen"]:
                assert s["candidates"][s["chosen"]]["passes"] and s["chosen"] in s["tie"]["group"]
    assert diverged > 0  # 무작위 표 일부에서는 두 규칙이 실제로 갈린다(시험이 비어 있지 않다)


def test_missing_reference_bytes_raises_in_both_only_when_threshold_reached():
    table = {"c": {B1: entry([100, 100, 100], be=None), B2: entry([120, 120, 120]), E_STD: entry([95, 95, 95])}}
    r45, runner = both(table, {"c": True}, [B1, B2], [E_STD])
    assert_step1_equal(r45, runner)
    assert r45["steps"][0]["candidates"][E_STD]["conditions"]["c"]["be_ok"] is None  # 이득 5 % — 판정 불필요
    assert r45["added"] == [] and r45["stop_reason"] == m45.STOP_NONE_PASS
    table["c"][E_STD] = entry([90, 90, 90])  # 이득이 정확히 10 % — 문턱에 닿는다
    for fn in (m45.evaluate_rule45, cs.evaluate_rule):
        with pytest.raises(ValueError, match="be-bytes-160"):
            fn(table, {"c": True}, [B1, B2], [E_STD], [B1, B2, E_STD])
    # 기준 바이트가 없는 조건에서는 문턱 미달, 다른 조건에서 통과 → 멈추지 않고 넣는다.
    table = {"c": {B1: entry([100] * 3, be=None), E_STD: entry([95] * 3)},
             "d": {B1: entry([100] * 3), E_STD: entry([70] * 3)}}
    r45 = m45.evaluate_rule45(table, {"c": True, "d": True}, [B1], [E_STD], [B1, E_STD])
    assert r45["added"] == [E_STD] and r45["steps"][0]["candidates"][E_STD]["passing_conditions"] == ["d"]


# ----------------------------------------------------------------------
# 2. F1 · F2 · F3
# ----------------------------------------------------------------------
def test_f1_dominated_candidate_is_not_added():
    # X·Y 둘 다 1단계 통과(cA). Y는 cA에서 X에 가려지고 cB에서 1 %만 낫다.
    X, Y = E_STD, E_STD2
    table = {"cA": {B1: entry([100] * 3), X: entry([70] * 3), Y: entry([80] * 3)},
             "cB": {B1: entry([100] * 3), X: entry([100] * 3), Y: entry([99] * 3)}}
    r45, runner = both(table, {"cA": False, "cB": False}, [B1], [X, Y])
    assert_step1_equal(r45, runner)
    assert r45["initial_passing"] == [X, Y]
    assert r45["added"] == [X] and r45["stop_reason"] == m45.STOP_NONE_PASS
    step2 = r45["steps"][1]
    assert step2["passing"] == [] and step2["candidates"][Y]["reduction"] > 0  # 손해율은 줄지만 10 % 시험에 걸린다
    assert step2["candidates"][Y]["conditions"]["cA"]["reference_item"] == X
    assert runner["added"] == [X, Y]  # 결정 41 ② 그대로면 들어간다(F1)
    cmp_ = m45.compare_with_runner(r45, runner)
    assert cmp_["first_divergent_step"] == 2 and cmp_["at_divergence"] == dict(decision45=None, runner=Y)


def test_f2_tie_loser_does_not_reenter_and_distinct_item_is_next():
    N, S, D = E_NON, E_STD, D_STD
    table = {"cA": {B1: entry([100] * 3), N: entry([79, 83, 83]), S: entry([80, 82, 84]), D: entry([100] * 3)},
             "cB": {B1: entry([100] * 3), N: entry([100] * 3), S: entry([100] * 3), D: entry([85] * 3)}}
    r45, runner = both(table, {"cA": True, "cB": False}, [B1], [N, S, D])
    assert_step1_equal(r45, runner)
    s1 = r45["steps"][0]
    assert [r["item"] for r in s1["ranked"]] == [N, S, D]   # 표준 밖 N이 1위
    assert s1["tie"]["group"] == [N, S] and s1["tie"]["standard_preferred"] and s1["chosen"] == S
    assert [x["tied"] for x in s1["tie"]["comparisons"]] == [True, False]
    s2 = r45["steps"][1]
    assert s2["passing"] == [D] and s2["chosen"] == D
    assert s2["candidates"][N]["conditions"]["cA"]["reference_item"] == S
    assert 0 < s2["candidates"][N]["conditions"]["cA"]["gain_pct"] < 10
    assert r45["added"] == [S, D] and r45["steps"][2]["passing"] == []
    assert r45["slot_assignment"] == {"M1": S, "M2": D}
    assert runner["added"] == [S, D, N]  # 러너는 N을 M5로 다시 넣는다(F2)
    assert m45.compare_with_runner(r45, runner)["first_divergent_step"] == 3


def test_f3_tie_checked_against_every_candidate_and_largest_standard_chosen():
    N1, S, S2 = E_NON, E_STD, E_STD2
    table = {"cA": {B1: entry([100] * 3), N1: entry([79, 83, 83]), N2: entry([80, 82, 84]),
                    S: entry([81, 82, 85]), S2: entry([82, 83, 85])}}
    r45, runner = both(table, {"cA": False}, [B1], [N1, N2, S, S2])
    assert_step1_equal(r45, runner)
    s1 = r45["steps"][0]
    assert [r["item"] for r in s1["ranked"]] == [N1, N2, S, S2]   # 1·2위 모두 표준 밖, 표준 S는 3위
    assert s1["tie"]["group"] == [N1, N2, S, S2]
    assert s1["chosen"] == S and s1["choice"] == m45.CHOICE_STANDARD   # 감소가 더 큰 표준 값(S > S2)
    assert r45["added"] == [S]
    assert runner["added"] == [N1]   # 러너는 1·2위만 비교 → 둘 다 표준 밖이라 N1(F3)
    assert runner["greedy"][0]["tie"]["second"] == N2 and not runner["greedy"][0]["tie"]["standard_preferred"]


def test_standard_top_is_kept_and_separable_nonstandard_is_kept():
    # 1위가 표준이면 동률이어도 1위. 같은 값 쌍둥이는 둘째 단계 10 % 시험에서 빠진다.
    twin = {"c": {B1: entry([100] * 3), E_STD: entry([80, 81, 82]), E_STD2: entry([80, 81, 82])}}
    r45 = m45.evaluate_rule45(twin, {"c": True}, [B1], [E_STD, E_STD2], [B1, E_STD, E_STD2])
    assert r45["added"] == [E_STD] and r45["steps"][0]["tie"]["group"] == [E_STD, E_STD2]
    assert r45["steps"][0]["choice"] == m45.CHOICE_TOP
    # CI가 0을 넘어 가를 수 있으면 표준 밖 1위가 그대로 들어간다.
    table = {"cA": {B1: entry([100] * 3), E_NON: entry([60, 61, 62]), E_STD: entry([80, 81, 82])}}
    r45 = m45.evaluate_rule45(table, {"cA": False}, [B1], [E_NON, E_STD], [B1, E_NON, E_STD])
    assert r45["added"] == [E_NON] and r45["steps"][0]["tie"]["group"] == [E_NON]


# ----------------------------------------------------------------------
# 3. BE 보호의 기준 = 처음 기준 최선 고정(결정 46), 이득 기준 = 지금 메뉴 최선
# ----------------------------------------------------------------------
def be_ratchet_table(x_bytes, y_bytes):
    """X는 BE 없는 cA에서 30 % 좋아 1단계에 들어가고, BE 있는 cB에서 메뉴 최선이 된다(75 < B1 100).
    Y는 cB에서 X보다 12 % 좋다(66 대 75). 바이트는 cB 기준 최선 B1(100) 대비 비율로 준다."""
    X, Y = E_STD, E_STD2
    table = {"cA": {B1: entry([100] * 3, be=None), X: entry([70] * 3, be=None), Y: entry([100] * 3, be=None)},
             "cB": {B1: entry([100] * 3), X: entry([75] * 3, be=(x_bytes,) * 3), Y: entry([66] * 3, be=(y_bytes,) * 3)}}
    return table, {"cA": False, "cB": True}, X, Y


def test_be_guard_reference_stays_baseline_best_after_added_item_becomes_menu_best():
    """(a) X(B1 바이트의 60 %)가 들어가 cB의 메뉴 최선이 된 뒤, Y(B1의 55 %, X보다 12 % 좋음)는 불통과다.
    BE 비는 처음 기준 최선 B1 대비 0.55다(예전 읽기 — 지금 메뉴 최선 X 대비 55/60 ≥ 0.9 — 라면 통과였다)."""
    table, has_be, X, Y = be_ratchet_table(60.0, 55.0)
    r45, runner = both(table, has_be, [B1], [X, Y])
    assert_step1_equal(r45, runner)
    assert r45["initial_passing"] == [X] and r45["steps"][0]["chosen"] == X
    x1 = r45["steps"][0]["candidates"][X]["conditions"]["cB"]
    assert (x1["reference_item"], x1["be_reference_item"], x1["be_bytes_ratio"]) == (B1, B1, 0.6)
    s2 = r45["steps"][1]
    assert s2["menu_best_before"]["cB"]["item"] == X
    y2 = s2["candidates"][Y]["conditions"]["cB"]
    assert y2["reference_item"] == X and y2["reference_mean"] == 75
    assert y2["be_reference_item"] == B1 == r45["baseline"]["cB"]["item"]
    assert y2["gain_pct"] == pytest.approx(12.0) and y2["be_bytes_ratio"] == 0.55
    assert y2["be_ok"] is False and not y2["passes"]
    assert s2["candidates"][Y]["conditions"]["cA"]["be_reference_item"] is None   # BE 없는 조건
    assert r45["added"] == [X] and r45["stop_reason"] == m45.STOP_NONE_PASS
    assert reference_rule45(table, has_be, [B1], [X, Y], [B1, X, Y])[:2] == ([X], m45.STOP_NONE_PASS)


def test_be_guard_does_not_tighten_when_added_item_has_more_bytes():
    """(b) X가 B1 바이트의 120 %여도 기준은 B1 그대로다 — Y(B1의 100 %)는 2단계에서 통과한다(X 대비 100/120 = 0.83으로
    조여지지 않는다). 기준 항목이 같은 평균이면 기준 순서가 앞선 항목이 BE 기준이다(러너의 동률 처리와 같다)."""
    table, has_be, X, Y = be_ratchet_table(120.0, 100.0)
    r45, runner = both(table, has_be, [B1], [X, Y])
    assert_step1_equal(r45, runner)
    assert r45["initial_passing"] == [X, Y] and r45["steps"][0]["chosen"] == X
    y2 = r45["steps"][1]["candidates"][Y]["conditions"]["cB"]
    assert (y2["reference_item"], y2["be_reference_item"], y2["be_bytes_ratio"]) == (X, B1, 1.0)
    assert y2["gain_pct"] >= 10 and y2["be_ok"] is True and y2["passes"]
    assert r45["added"] == [X, Y]
    assert reference_rule45(table, has_be, [B1], [X, Y], [B1, X, Y])[0] == [X, Y]
    # 평균이 같은 기준 B1·B2(바이트 50·200): BE 기준 = 기준 순서가 앞선 B1, X를 넣은 뒤에도 같다.
    Z = E_NON
    table = {"cA": {B1: entry([100] * 3, be=(50, 50, 50)), B2: entry([100] * 3, be=(200, 200, 200)),
                    X: entry([80] * 3, be=(60, 60, 60)), Z: entry([71] * 3, be=(50, 50, 50))},
             "cB": {B1: entry([100] * 3, be=None), B2: entry([100] * 3, be=None), X: entry([50] * 3, be=None),
                    Z: entry([100] * 3, be=None)}}
    r45 = m45.evaluate_rule45(table, {"cA": True, "cB": False}, [B1, B2], [X, Z], [B1, B2, X, Z])
    assert r45["baseline"]["cA"]["item"] == B1 and r45["steps"][0]["chosen"] == X
    z2 = r45["steps"][1]["candidates"][Z]["conditions"]["cA"]
    assert (z2["reference_item"], z2["be_reference_item"], z2["be_bytes_ratio"]) == (X, B1, 1.0)
    assert z2["passes"] and r45["added"] == [X, Z]


def test_added_item_with_zero_be_bytes_does_not_crash_next_step():
    """(c) 넣은 항목 X의 cB BE 바이트가 0이어도 다음 단계는 처음 기준 최선 B1 대비로 시험한다(예전 읽기에서는 0으로
    나눌 수 없어 ValueError로 멈췄다). 처음 기준 최선의 바이트가 0이면 여전히 멈춘다."""
    table, has_be, X, Y = be_ratchet_table(0.0, 95.0)
    r45, runner = both(table, has_be, [B1], [X, Y])
    assert_step1_equal(r45, runner)
    assert r45["steps"][0]["chosen"] == X
    y2 = r45["steps"][1]["candidates"][Y]["conditions"]["cB"]
    assert (y2["reference_item"], y2["be_reference_item"], y2["be_bytes_ratio"]) == (X, B1, 0.95)
    assert y2["passes"] and r45["added"] == [X, Y]
    assert reference_rule45(table, has_be, [B1], [X, Y], [B1, X, Y])[0] == [X, Y]
    table["cB"][B1] = entry([100] * 3, be=(0, 0, 0))
    with pytest.raises(ValueError, match="평균이 0"):
        m45.evaluate_rule45(table, has_be, [B1], [X, Y], [B1, X, Y])


# ----------------------------------------------------------------------
# 4. 상한 · 멈춤 · 결정성
# ----------------------------------------------------------------------
LABELS4 = [f"a2_cw7-7_ds{d}_p{p}_q2" for d in (1, 2) for p in (1, 2)]


def four_fixers():
    table = {f"c{i}": {B1: entry([100] * 3), **{lab: entry([100] * 3) for lab in LABELS4}} for i in range(4)}
    for i, lab in enumerate(LABELS4):
        table[f"c{i}"][lab] = entry([50 + i] * 3)
    return table, {c: False for c in table}


def test_three_slot_cap():
    table, has_be = four_fixers()
    r45, runner = both(table, has_be, [B1], LABELS4)
    assert r45["added"] == LABELS4[:3] == runner["added"]
    assert r45["stop_reason"] == m45.STOP_SLOTS_FULL and len(r45["steps"]) == 3
    assert r45["slot_assignment"] == dict(zip(("M1", "M2", "M5"), LABELS4[:3]))
    assert r45["after_cap"]["informational"] and r45["after_cap"]["passing"] == [LABELS4[3]]
    assert m45.compare_with_runner(r45, runner)["first_divergent_step"] is None
    r2 = m45.evaluate_rule45(table, has_be, [B1], LABELS4, [B1] + LABELS4, slots=("M1",))
    assert r2["added"] == [LABELS4[0]] and r2["slot_assignment"] == {"M1": LABELS4[0]}


def test_stop_when_nothing_passes():
    table = {"c": {B1: entry([100] * 3), E_STD: entry([91] * 3), E_NON: entry([95] * 3)}}
    r45, runner = both(table, {"c": False}, [B1], [E_STD, E_NON])
    assert r45["added"] == [] == runner["added"]
    assert r45["stop_reason"] == m45.STOP_NONE_PASS and len(r45["steps"]) == 1
    assert r45["steps"][0]["chosen"] is None and r45["slot_assignment"] == {}
    assert r45["final_menu"] == [B1] and r45["after_cap"] is None
    r0 = m45.evaluate_rule45(table, {"c": False}, [B1], [], [B1])
    assert r0["stop_reason"] == m45.STOP_NO_CANDIDATE and r0["initial_verdicts"] == {}


def test_determinism_and_candidate_order_independence():
    for k in (3, 11, 29):
        table, has_be, baseline, eligible = random_table(random.Random(k))
        a = m45.evaluate_rule45(table, has_be, baseline, eligible, baseline + eligible)
        b = m45.evaluate_rule45(copy.deepcopy(table), has_be, baseline, eligible, baseline + eligible)
        assert cs.canonical(a) == cs.canonical(b)
        shuffled = list(eligible)
        random.Random(k).shuffle(shuffled)
        c = m45.evaluate_rule45(table, has_be, baseline, shuffled, baseline + eligible)
        assert (c["added"], c["slot_assignment"], c["stop_reason"]) == (a["added"], a["slot_assignment"], a["stop_reason"])
        assert set(c["initial_passing"]) == set(a["initial_passing"])


# ----------------------------------------------------------------------
# 5. CLI · 표 만들기
# ----------------------------------------------------------------------
def test_cli_refuses_non_cpython(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    for command in ("summarize", "audit"):
        with pytest.raises(SystemExit, match="CPython"):
            m45.main([command, "--plan", str(tmp_path / "plan.json"), "--output", str(tmp_path),
                      "--ef-summary", str(tmp_path / "ef.json"), "--s3-selection", str(tmp_path)])
    assert not (tmp_path / m45.SUMMARY_DIR).exists()


@pytest.mark.skipif(not CPYTHON, reason="compat·summarize는 CPython 전용")
def test_load_inputs_matches_runner_summarize_arguments(tmp_path, monkeypatch):
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    captured = {}
    real = cs.evaluate_rule

    def spy(table, has_be, baseline, eligible, nonagile, **kw):
        captured.update(table=copy.deepcopy(table), has_be=dict(has_be), baseline=list(baseline),
                        eligible=list(eligible), nonagile=list(nonagile), kw=kw)
        return real(table, has_be, baseline, eligible, nonagile, **kw)

    monkeypatch.setattr(cs, "evaluate_rule", spy)
    cs.summarize(path, out, ef_path, s3, summary_dir=tmp_path / "runner_summary")
    inputs = m45.load_inputs(path, out, ef_path, s3)
    assert captured["kw"] == {}
    for key in ("table", "has_be", "baseline", "eligible", "nonagile"):
        assert inputs[key] == captured[key], key
    # 160 B 재사용 M3·M7의 BE 바이트가 보충 기록에서 채워졌다(재사용 S3 기록에는 없다).
    assert inputs["table"]["160B-vo12_be12-native"][cs.M3]["be_bytes"] is not None
    assert len(inputs["supplement"]) == 18


# ----------------------------------------------------------------------
# 6. summarize45 → audit45
# ----------------------------------------------------------------------
def rewrite_primary(out, plan, condition, item, base):
    """합성 기록의 주 지표를 base + seed로 바꾸고 result_sha를 다시 계산한다(compat 대상이 아닌 기록만)."""
    for task in plan["tasks"]:
        if task["condition"] == condition and task["item"] == item and task["kind"] == "production":
            path = out / "tasks" / f"{task['task_id']}.json"
            record = cs.read_json(path)
            record["result"]["primary"]["value_us"] = base + task["seed"]
            record["result_sha"] = cs.sha(cs.canonical(record["result"]))
            path.write_bytes(cs.canonical(record))


def diverging_screen(tmp_path):
    """합성 선별 + ds2(M4 바탕): 분산 vo12_be12에서 18 % 좋지만 ds1에 가려지고, vo4_be12 묶음에서 0.8 %만 낫다."""
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    ds2 = "a2_cw7-7_ds2_p1_q2"
    rewrite_primary(out, plan, "16000B-vo12_be12-spread", ds2, 4100.0)
    rewrite_primary(out, plan, "16000B-vo4_be12-burst", ds2, 4960.0)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    return plan, path, out, ef_path, s3, ds2


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_summarize45_audit45_end_to_end_with_runner_divergence(tmp_path, capsys):
    plan, path, out, ef_path, s3, ds2 = diverging_screen(tmp_path)
    ds1 = "a2_cw7-7_ds1_p1_q2"
    assert m45.main(["summarize", "--plan", str(path), "--output", str(out), "--ef-summary", str(ef_path),
                     "--s3-selection", str(s3)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["added"] == [ds1, cs.QSRC3] and printed["runner_added"] == [ds1, cs.QSRC3, ds2]
    summary_dir = out / m45.SUMMARY_DIR
    value = cs.read_json(summary_dir / "summary.json")   # 정규 JSON으로 썼다
    rule = value["rule45"]
    assert rule["initial_passing"] == [ds1, ds2, cs.QSRC3]
    assert rule["added"] == [ds1, cs.QSRC3] and rule["stop_reason"] == m45.STOP_NONE_PASS
    assert value["menu_v2"] == {"M1": ds1, "M2": cs.QSRC3, "M3": cs.M3, "M4": cs.M4, "M5": None,
                                "M6": cs.M6, "M7": cs.M7, "M8": cs.BUNDLE}
    rc = value["runner_comparison"]
    assert rc["initial_verdicts_equal"] and not rc["same_added"] and rc["first_divergent_step"] == 3
    assert rc["at_divergence"] == dict(decision45=None, runner=ds2)
    prov = value["provenance"]
    assert value["decisions"] == ["39", "41", "44", "45", "46"] and prov["decisions"] == ["39", "41", "44", "45", "46"]
    assert prov["runner_matches_plan"] and prov["plan_sha"] == cs.plan_sha(plan) == value["plan_sha"]
    assert prov["module_sha"] == cs.file_sha(REPO / "experiments" / "cwds_screen_menu45.py")
    assert prov["interpreter"]["python_implementation"] == "CPython"
    assert len(value["supplement_records"]) == 18 and value["compat"]["status"] == "PASS"
    csv_text = (summary_dir / "items.csv").read_text()
    assert csv_text.count("\n") == 9 * 20 + 1 and "step3_passes_condition" in csv_text.splitlines()[0]
    md = (summary_dir / "summary.md").read_text()
    assert "결정 45" in md and "3단계에서 갈린다" in md and "F7" in md
    assert not list(summary_dir.glob(".*.tmp"))   # 임시 파일이 남지 않았다
    # 러너 summary/는 건드리지 않는다.
    assert not (out / "summary").exists()

    code, report = m45.audit45(path, out, ef_path, s3)
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    assert report["recomputed"]["added"] == [ds1, cs.QSRC3]
    # 새 프로세스에서 CLI 두 명령을 돌려도 시뮬레이터(pedca_sim)를 import하지 않는다.
    args = ["--plan", str(path), "--output", str(out), "--ef-summary", str(ef_path), "--s3-selection", str(s3)]
    code = ("import sys; sys.path.insert(0, %r); from experiments import cwds_screen_menu45 as m; "
            "assert m.main(['summarize'] + %r) == 0; assert m.main(['audit'] + %r) == 0; "
            "print(sorted(x for x in sys.modules if x.startswith('pedca_sim')))" % (str(REPO), args, args))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip().splitlines()[-1] == "[]"
    assert cs.read_json(summary_dir / "summary.json") == value   # 다시 돌려도 같은 정본

    summary_path = summary_dir / "summary.json"
    original = summary_path.read_bytes()
    # (a) 결과를 손대면 잡는다.
    tampered = json.loads(original)
    tampered["rule45"]["added"] = [ds1, cs.QSRC3, ds2]
    tampered["menu_v2"]["M5"] = ds2
    summary_path.write_bytes(cs.canonical(tampered))
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 1 and {f["kind"] for f in report["findings"]} >= {"added", "menu_v2"}
    # (b) 표의 seed 값을 손대면(결과가 그대로여도) 원자료 대조가 잡는다.
    tampered = json.loads(original)
    tampered["table"]["16000B-vo12_be12-spread"][ds1]["primary"][0] += 1.0
    summary_path.write_bytes(cs.canonical(tampered))
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 1 and "table" in {f["kind"] for f in report["findings"]}
    # (c) 원자료가 요약 뒤에 바뀌면 잡는다.
    summary_path.write_bytes(original)
    rewrite_primary(out, plan, "16000B-vo12_be0-burst", "a2_cw7-7_ds1_p4_q1", 3000.0)
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 1 and "summary" in {f["kind"] for f in report["findings"]}


@pytest.mark.skipif(not CPYTHON, reason="summarize는 CPython 전용")
def test_summarize45_keeps_runner_gates(tmp_path):
    # compat가 PASS가 아니면 재사용 M3·M7을 쓰지 않는다.
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path / "compat")
    rows = json.loads(ef_path.read_text())
    target = next(r for r in rows["records"] if r["task"]["candidate"] == cs.M4)
    target["result"]["fingerprint"] = "9" * 64
    target["result_sha"] = cs.sha(cs.canonical(target["result"]))
    ef_path.write_text(json.dumps(rows))
    assert cs.run_compat(path, out, ef_path, s3)[0] == 1
    with pytest.raises(ValueError, match="compat"):
        m45.summarize45(path, out, ef_path, s3)
    # 보충 기록이 없고 BE 보호에 재사용 M3의 바이트가 필요하면 멈춘다.
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path / "missing")
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    for tid in plan["subsets"]["be-bytes-160"]:
        (out / "tasks" / f"{tid}.json").unlink()
    with pytest.raises(ValueError, match="be-bytes-160"):
        m45.summarize45(path, out, ef_path, s3)
    # 보충 기록의 지문이 재사용 기록과 다르면 쓰지 않는다.
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path / "fingerprint")
    supplement = plan["subsets"]["be-bytes-160"]
    record = cs.read_json(out / "tasks" / f"{supplement[0]}.json")
    record["result"]["fingerprint"] = "7" * 64
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (out / "tasks" / f"{supplement[0]}.json").write_bytes(cs.canonical(record))
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    with pytest.raises(ValueError, match="보충"):
        m45.summarize45(path, out, ef_path, s3)
    # 완료 기록 하나라도 손대면(SHA) 읽기 단계에서 거부한다.
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path / "sha")
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    tid = next(t["task_id"] for t in plan["tasks"] if t["group"] == "qsrc3")
    record = cs.read_json(out / "tasks" / f"{tid}.json")
    record["result"]["primary"]["value_us"] = 1.0
    (out / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="SHA"):
        m45.summarize45(path, out, ef_path, s3)
    assert not (out / m45.SUMMARY_DIR).exists()


# ----------------------------------------------------------------------
# 7. 깨뜨리기 검증(2026-11-04) — 독립 구현 대조·감사의 조건 순서·출력 세 파일·BE 기준 고정(결정 46)
# ----------------------------------------------------------------------
def reference_rule45(table, has_be, baseline, eligible, nonagile):
    """DECISIONS.md 행 45 ②·행 46 글만 보고 따로 쓴 구현(모듈 코드와 공유하는 것은 statistics와 t 값뿐).

    반환: (넣은 순서, 멈춘 이유, 단계별 (통과 후보 집합, 동률 묶음 집합, 고른 항목, 칸)).
    칸[(후보, 조건)] = (이득 기준 항목, BE 기준 항목, BE 바이트 비) — 그 단계에 남은 후보 전부.
    이득 기준 = 그 조건의 지금 메뉴 최선 항목, BE 기준 = 그 조건의 처음 기준 최선 항목(기준 5개 중 최선, 같으면
    기준 순서 — 단계마다 고정, 결정 46). BE 없는 조건은 BE 기준·비가 None.
    """
    from statistics import mean, stdev
    import math
    mu = {c: {i: mean(table[c][i]["primary"]) for i in table[c]} for c in table}
    kb = {c: min(mu[c][i] for i in nonagile) for c in table}
    first = {c: sorted(baseline, key=lambda i: (mu[c][i], baseline.index(i)))[0] for c in table}
    be_ref = {c: first[c] if has_be[c] else None for c in table}
    menu, left, steps = list(baseline), list(eligible), []

    def loss(m):
        return sum((min(mu[c][i] for i in m) - kb[c]) / kb[c] for c in table)

    while True:
        if len(menu) - len(baseline) == 3:
            return menu[len(baseline):], m45.STOP_SLOTS_FULL, steps
        if not left:
            return menu[len(baseline):], m45.STOP_NO_CANDIDATE, steps
        ref = {c: min(menu, key=lambda i: (mu[c][i], menu.index(i))) for c in table}
        cells = {(it, c): (ref[c], be_ref[c], mean(table[c][it]["be_bytes"]) / mean(table[c][be_ref[c]]["be_bytes"])
                           if has_be[c] else None) for it in left for c in table}
        passing = []
        for it in left:
            for c in table:
                r = mu[c][ref[c]]
                if (r - mu[c][it]) / r * 100 < 10:
                    continue
                if has_be[c] and not cells[(it, c)][2] >= 0.9:
                    continue
                passing.append(it)
                break
        if not passing:
            steps.append((set(), set(), None, cells))
            return menu[len(baseline):], m45.STOP_NONE_PASS, steps
        before = loss(menu)
        red = {it: before - loss(menu + [it]) for it in passing}
        order = sorted(passing, key=lambda it: (-red[it], not cs.is_standard_item(it), it))
        top, group = order[0], [order[0]]
        for j in order[1:]:
            drive = [c for c in table if mu[c][top] < mu[c][ref[c]] or mu[c][j] < mu[c][ref[c]]]
            inside = []
            for c in drive:
                d = [a - b for a, b in zip(table[c][top]["primary"], table[c][j]["primary"])]
                half = cs.T95_DF2 * stdev(d) / math.sqrt(3)
                inside.append(mean(d) - half <= 0 <= mean(d) + half)
            if drive and all(inside):
                group.append(j)
        chosen = top
        if not cs.is_standard_item(top):
            chosen = next((j for j in group if cs.is_standard_item(j)), top)
        steps.append((set(passing), set(group), chosen, cells))
        menu.append(chosen)
        left.remove(chosen)


#: 실제 선별 규모(µs·바이트)의 조건별 수준 — 실험 E·F 요약·S3 160 B 기록에서 읽은 대략값.
SCREEN_LEVEL = {"16000B-vo4_be12-burst": (7000, 1.21e9), "16000B-vo4_be12-spread": (6000, 7e8),
                "16000B-vo12_be12-burst": (9000, 8.2e8), "16000B-vo12_be12-spread": (55000, 8e6),
                "16000B-vo12_be0-burst": (1050, None), "16000B-vo12_be0-spread": (55000, None),
                "160B-vo4_be12-native": (6000, 1.2e9), "160B-vo12_be12-native": (9500, 8e8),
                "160B-vo12_be0-native": (480, None)}


def screen_shaped_table(rng, mode):
    """조건 9(BE 있음 6) × 기준 5 + 후보 13 + AGILE 2 × seed 3. mode: 실제 규모·근접 동률·전부 불통과·다수 통과·정수 경계."""
    baseline, eligible = [cs.M3, cs.M4, cs.M6, cs.M7, cs.BUNDLE], cs.eligible_items()
    table, has_be = {}, {}
    for cond in cs.conditions():
        c = cs.condition_key(cond)
        has_be[c] = cs.COMPOSITIONS[cond["composition"]][1] > 0
        level, be_level = SCREEN_LEVEL[c]
        table[c] = {}
        for item in baseline + eligible + list(cs.AGILE_ITEMS):
            cand = item in eligible
            if mode == "integer":
                f = rng.choice([1.0, 0.9, 0.8, 0.95, 1.1]) if cand else rng.choice([1.0, 1.1])
                p = [round(100 * f) + rng.choice([0, 0, 1, -1]) for _ in range(3)]
                b = [rng.choice([81, 89, 90, 99, 100, 110]) for _ in range(3)]
            else:
                f, noise = dict(
                    realistic=(rng.choice([rng.uniform(0.95, 1.25), rng.uniform(0.6, 1.0)]) if cand
                               else rng.uniform(1.0, 1.3), rng.choice([0.01, 0.03, 0.06])),
                    neartie=(rng.uniform(0.86, 0.91) if cand and rng.random() < 0.7 else rng.uniform(1.0, 1.1), 0.02),
                    allfail=(rng.uniform(0.92, 1.3) if cand else rng.uniform(1.0, 1.05), 0.03),
                    manypass=(rng.uniform(0.55, 0.85) if cand else rng.uniform(1.0, 1.1), 0.04))[mode]
                p = [level * f * rng.uniform(1 - noise, 1 + noise) for _ in range(3)]
                ratio = rng.choice([rng.uniform(0.7, 1.2), rng.uniform(0.88, 0.92), 1.0])
                b = [int((be_level or 0) * ratio * rng.uniform(0.97, 1.03)) for _ in range(3)]
            table[c][item] = entry(p, be=b if has_be[c] else (0, 0, 0))
    if mode in ("neartie", "integer") and rng.random() < 0.5:   # 쌍둥이 후보(정확히 같은 seed 값)
        a, twin = rng.sample(eligible, 2)
        for c in table:
            table[c][twin] = copy.deepcopy(table[c][a])
    return table, has_be, baseline, eligible


def test_independent_reference_agrees_with_rule45_on_screen_shaped_tables():
    """(d) 결정 46 읽기(BE 기준 = 처음 기준 최선 고정)로 따로 쓴 구현과 단계별 통과·묶음·선택, 그리고 후보 전부의
    조건별 이득 기준·BE 기준·BE 바이트 비가 같다."""
    counts = dict(standard_preferred=0, groups=0, stops=set(), split_decides=0)
    for mode in ("realistic", "neartie", "allfail", "manypass", "integer"):
        for k in range(40):
            table, has_be, baseline, eligible = screen_shaped_table(random.Random(f"{mode}-{k}"), mode)
            r45 = m45.evaluate_rule45(table, has_be, baseline, eligible, baseline + eligible)
            added, stop, steps = reference_rule45(table, has_be, baseline, eligible, baseline + eligible)
            assert (r45["added"], r45["stop_reason"]) == (added, stop), (mode, k)
            assert len(r45["steps"]) == len(steps)
            for s, (passing, group, chosen, cells) in zip(r45["steps"], steps):
                assert set(s["passing"]) == passing and s["chosen"] == chosen
                assert set(s["tie"]["group"] if s["tie"] else ()) == group
                assert {(i, c) for i in s["candidates"] for c in table} == set(cells)
                for (i, c), (gref, bref, ratio) in cells.items():
                    got = s["candidates"][i]["conditions"][c]
                    assert (got["reference_item"], got["be_reference_item"], got["be_bytes_ratio"]) == (gref, bref, ratio)
                    # 넣은 항목이 BE 조건의 메뉴 최선이라 두 기준이 갈리고, 이득이 문턱에 닿아 BE 판정이 쓰인 칸
                    counts["split_decides"] += bref is not None and gref != bref and got["gain_pct"] >= 10
                counts["standard_preferred"] += s["choice"] == m45.CHOICE_STANDARD
                counts["groups"] += bool(s["tie"]) and len(s["tie"]["group"]) > 1
            counts["stops"].add(stop)
    # 비교가 비어 있지 않다: 동률 묶음·표준 우선·두 가지 멈춤, 두 기준이 갈리고 BE 판정이 필요한 칸이 모두 나왔다.
    assert counts["standard_preferred"] > 0 and counts["groups"] > 0
    assert counts["stops"] == {m45.STOP_SLOTS_FULL, m45.STOP_NONE_PASS}
    assert counts["split_decides"] > 0


def test_be_ratio_exact_boundary_follows_runner_float_expression():
    """BE 바이트 비가 수학적으로 정확히 0.9(87 / (290/3))면 "90 % 이상"으로 통과여야 하지만, 러너 식 `평균 / 평균 ≥ 0.9`는
    0.8999999999999999로 불통과다. 1단계는 러너와 같아야 하므로(계획 고정) 모듈도 같은 식을 쓴다 — 감사의 곱셈 식
    (`후보 < 0.9 × 기준`)은 이 경계에서 통과로 보아 FAIL을 낸다(실제 바이트 규모에서는 사실상 생기지 않는다)."""
    table = {"c": {B1: entry([100] * 3, be=(110, 90, 90)), E_STD: entry([80] * 3, be=(90, 90, 81))}}
    r45, runner = both(table, {"c": True}, [B1], [E_STD])
    assert_step1_equal(r45, runner)
    v = r45["initial_verdicts"][E_STD]["conditions"]["c"]
    assert v["be_bytes_ratio"] < 0.9 and v["be_ok"] is False and r45["added"] == []
    assert not 87 < 0.9 * (290 / 3)   # 감사 식으로는 통과


def multi_condition_screen(tmp_path):
    """diverging_screen + ds1이 BE 없는 16000B-vo12_be0-spread에서도 20 % 좋다(통과 조건 2개)."""
    plan, path, out, ef_path, s3, ds2 = diverging_screen(tmp_path)
    ds1 = "a2_cw7-7_ds1_p1_q2"
    rewrite_primary(out, plan, "16000B-vo12_be0-spread", ds1, 4000.0)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    return plan, path, out, ef_path, s3, ds1


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_audit45_uses_plan_condition_order_for_multi_condition_passes(tmp_path):
    """JSON(sort_keys)으로 읽은 표는 조건이 사전순이라, 그 순서로 다시 계산하면 통과 조건 목록 순서가 summarize와 달라
    올바른 요약도 FAIL이 났다(통과 조건이 2개 이상인 후보가 하나라도 있으면). 감사는 계획 설계의 조건 순서로 계산한다."""
    plan, path, out, ef_path, s3, ds1 = multi_condition_screen(tmp_path)
    value = m45.summarize45(path, out, ef_path, s3)
    assert value["rule45"]["initial_verdicts"][ds1]["passing_conditions"] == [
        "16000B-vo12_be12-spread", "16000B-vo12_be0-spread"]
    code, report = m45.audit45(path, out, ef_path, s3)
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    # 동률 묶음·선택을 손대면 잡는다.
    summary_path = out / m45.SUMMARY_DIR / "summary.json"
    tampered = json.loads(summary_path.read_bytes())
    tampered["rule45"]["steps"][0]["tie"]["group"].append(cs.QSRC3)
    tampered["rule45"]["steps"][0]["chosen"] = cs.QSRC3
    summary_path.write_bytes(cs.canonical(tampered))
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 1 and any(f["kind"] == "step" and "선택" in f["detail"] for f in report["findings"])


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_audit45_checks_items_csv_summary_md_and_missing_records(tmp_path):
    plan, path, out, ef_path, s3, ds2 = diverging_screen(tmp_path)
    m45.summarize45(path, out, ef_path, s3)
    summary_dir = out / m45.SUMMARY_DIR
    assert m45.audit45(path, out, ef_path, s3)[0] == 0
    kinds = lambda: {f["kind"] for f in m45.audit45(path, out, ef_path, s3)[1]["findings"]}  # noqa: E731
    # items.csv의 빈자리 열을 손대면 잡는다.
    csv_path = summary_dir / "items.csv"
    original_csv = csv_path.read_bytes()
    csv_path.write_bytes(original_csv.replace(b",M2,eligible,", b",M5,eligible,", 1))
    assert "items_csv" in kinds()
    csv_path.write_bytes(original_csv)
    # summary.md의 결과 줄을 손대면 잡는다.
    md_path = summary_dir / "summary.md"
    original_md = md_path.read_bytes()
    md_path.write_bytes(original_md.replace("| M5 | (빈자리".encode(), f"| M5 | `{ds2}".encode(), 1))
    assert "summary_md" in kinds()
    md_path.write_bytes(original_md)
    # summary.json의 행(rows)·최종 메뉴 최선을 손대면 잡는다(세 파일을 함께 다시 만들어도).
    summary_path = summary_dir / "summary.json"
    original_json = summary_path.read_bytes()
    tampered = json.loads(original_json)
    for row in tampered["rows"]:
        if row["item"] == ds2:
            row["slot45"], row["in_final_menu45"] = "M5", True
    tampered["rule45"]["final_menu_best"]["16000B-vo12_be12-spread"]["item"] = ds2
    summary_path.write_bytes(cs.canonical(tampered))
    csv_path.write_text(m45.csv_text(tampered["rows"], 3), encoding="utf-8", newline="")
    assert {"rows", "final_menu_best"} <= kinds()
    summary_path.write_bytes(original_json)
    csv_path.write_bytes(original_csv)
    assert m45.audit45(path, out, ef_path, s3)[0] == 0
    # 본실험 기록이 없으면 FAIL, 요약이 쓴 보충 기록이 없어져도 FAIL.
    supplement = plan["subsets"]["be-bytes-160"][0]
    (out / "tasks" / f"{supplement}.json").unlink()
    assert "summary" in kinds()
    production = next(t["task_id"] for t in plan["tasks"] if t["group"] == "qsrc3")
    (out / "tasks" / f"{production}.json").unlink()
    assert "missing" in kinds()


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_audit45_catches_tampered_be_reference_and_ratio(tmp_path):
    """(e) 2단계에서 ds1이 BE 조건 16000B-vo12_be12-spread의 메뉴 최선이라 두 기준이 갈린다(이득 = ds1, BE = 처음 기준
    최선). 요약의 BE 기준 항목이나 BE 바이트 비를 손대면 — items.csv·summary.md를 손댄 요약에서 다시 만들어 세 파일이
    서로 맞아도 — 감사의 독립 재계산이 잡는다(단계 기록과 행 둘 다)."""
    plan, path, out, ef_path, s3, ds2 = diverging_screen(tmp_path)
    ds1, c = "a2_cw7-7_ds1_p1_q2", "16000B-vo12_be12-spread"
    value = m45.summarize45(path, out, ef_path, s3)
    rule = value["rule45"]
    cell = rule["steps"][1]["candidates"][ds2]["conditions"][c]
    assert (cell["reference_item"], cell["be_reference_item"]) == (ds1, rule["baseline"][c]["item"])
    assert rule["baseline"][c]["item"] != ds1 and cell["be_bytes_ratio"] is not None
    assert m45.audit45(path, out, ef_path, s3)[0] == 0
    summary_dir = out / m45.SUMMARY_DIR
    summary_path = summary_dir / "summary.json"
    originals = {name: (summary_dir / name).read_bytes() for name in ("summary.json", "items.csv", "summary.md")}

    def audit_tampered(edit):
        tampered = json.loads(originals["summary.json"])
        edit(tampered)
        summary_path.write_bytes(cs.canonical(tampered))
        ordered = m45._in_condition_order(json.loads(cs.canonical(tampered)), plan["design"]["conditions"])
        (summary_dir / "items.csv").write_bytes(m45.csv_text(ordered["rows"], 3).encode("utf-8"))
        (summary_dir / "summary.md").write_bytes(m45.markdown45(ordered).encode("utf-8"))
        code, report = m45.audit45(path, out, ef_path, s3)
        assert code == 1
        assert not {"items_csv", "summary_md"} & {f["kind"] for f in report["findings"]}
        return report["findings"]

    def step_cell(t):
        return t["rule45"]["steps"][1]["candidates"][ds2]["conditions"][c]

    def row_cell(t):
        return next(r for r in t["rows"] if (r["condition"], r["item"]) == (c, ds2))["steps"][1]

    found = audit_tampered(lambda t: step_cell(t).update(be_reference_item=ds1))   # 예전 읽기의 기준 항목
    assert any(f["kind"] == "step" and "BE 기준 항목" in f["detail"] and ds2 in f["detail"] for f in found)
    found = audit_tampered(lambda t: step_cell(t).update(be_bytes_ratio=cell["be_bytes_ratio"] * 1.25))
    assert any(f["kind"] == "step" and "BE 바이트 비" in f["detail"] and ds2 in f["detail"] for f in found)
    found = audit_tampered(lambda t: row_cell(t).update(be_reference_item=ds1))
    assert any(f["kind"] == "rows" and "2단계" in f["detail"] and ds2 in f["detail"] for f in found)
    found = audit_tampered(lambda t: row_cell(t).update(be_bytes_ratio=cell["be_bytes_ratio"] * 1.25))
    assert any(f["kind"] == "rows" and "2단계" in f["detail"] and ds2 in f["detail"] for f in found)
    for name, body in originals.items():
        (summary_dir / name).write_bytes(body)
    assert m45.audit45(path, out, ef_path, s3)[0] == 0


@pytest.mark.skipif(not CPYTHON, reason="summarize는 CPython 전용")
def test_summarize45_writes_no_partial_output_set(tmp_path, monkeypatch):
    """summary.md를 만들다 실패하면 summary.json·items.csv도 쓰지 않는다(세 파일이 서로 다른 실행의 것이 되지 않게)."""
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0

    def boom(value):
        raise RuntimeError("markdown 실패")

    monkeypatch.setattr(m45, "markdown45", boom)
    with pytest.raises(RuntimeError):
        m45.summarize45(path, out, ef_path, s3)
    assert not (out / m45.SUMMARY_DIR / "summary.json").exists()
    assert not (out / m45.SUMMARY_DIR / "items.csv").exists()


@pytest.mark.skipif(not CPYTHON, reason="summarize는 CPython 전용")
def test_runner_drift_is_refused_or_flagged(tmp_path, monkeypatch):
    """README "순서 주의": 러너 `design()`이 바뀌면 summarize45가 거부하고, 러너 SHA만 다르면 표시만 한다."""
    real = cs.source_hashes()
    monkeypatch.setattr(cs, "source_hashes", lambda repo=cs.REPO: {**real, m45.RUNNER_PATH: "f" * 64})
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    monkeypatch.setattr(cs, "source_hashes", lambda repo=cs.REPO: real)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    value = m45.summarize45(path, out, ef_path, s3)
    assert value["provenance"]["runner_matches_plan"] is False
    assert "**계획 고정값과 다름**" in (out / m45.SUMMARY_DIR / "summary.md").read_text().splitlines()[2]
    design = cs.design()
    monkeypatch.setattr(cs, "design", lambda: {**design, "gain_threshold_pct": 5.0})
    with pytest.raises(ValueError, match="고정 설계"):
        m45.summarize45(path, out, ef_path, s3)


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_partial_supplement_is_reported_accurately(tmp_path):
    """보충 기록이 일부만 있으면(그 항목의 BE 보호가 필요 없을 때) 집계는 돌고, summary.md는 쓴 기록 수와 바이트를 채운
    항목 수를 따로 적는다(예전 문구 "N개를 썼다"는 seed가 빠진 항목의 기록까지 센다)."""
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    gone = next(t for t in plan["tasks"] if t["kind"] == "supplement" and t["item"] == cs.M7
                and t["condition"] == "160B-vo4_be12-native" and t["seed"] == 2)
    (out / "tasks" / f"{gone['task_id']}.json").unlink()
    value = m45.summarize45(path, out, ef_path, s3)
    assert value["table"]["160B-vo4_be12-native"][cs.M7]["be_bytes"] is None
    md = (out / m45.SUMMARY_DIR / "summary.md").read_text()
    assert "기록 17/18개가 있고" in md and "채운 항목은 5/6개" in md
    assert m45.audit45(path, out, ef_path, s3)[0] == 0


@pytest.mark.skipif(not CPYTHON, reason="summarize·audit는 CPython 전용")
def test_audit45_report_names_its_summary_and_fails_without_one(tmp_path):
    """audit.json은 감사한 summary.json의 SHA를 적는다. 요약이 없으면 예외로 죽지 않고 FAIL을 써서 예전 PASS를 덮는다."""
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    m45.summarize45(path, out, ef_path, s3)
    summary_path = out / m45.SUMMARY_DIR / "summary.json"
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 0 and report["summary_sha256"] == cs.file_sha(summary_path)
    summary_path.unlink()
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 1 and report["summary_sha256"] is None
    assert cs.read_json(out / m45.SUMMARY_DIR / "audit.json")["status"] == "FAIL"



@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_summarize45_standard_only_plan_records_and_audits_the_filter(tmp_path):
    """결정 129: 표준 값 전용 계획이면 menu45도 거른 후보만 쓰고, 뺀 후보와 이유를 요약에 싣는다."""
    extra = {("16000B-vo12_be12-spread", "a2_cw7-7_ds-1to0_p1_q2"): 3000.0}
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path, standard_only=True, special_extra=extra)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    value = m45.summarize45(path, out, ef_path, s3)
    assert value["items"]["eligible"] == cs.eligible_items(standard_only=True)
    assert value["candidate_filter"] == plan["design"]["candidate_filter"]
    assert "a2_cw7-7_ds-1to0_p1_q2" not in value["menu_v2"].values()
    assert all(not cs.standard_violations(i) for i in value["menu_v2"].values() if i)
    roles = {(r["condition"], r["item"]): r["role"] for r in value["rows"]}
    assert roles[("16000B-vo12_be12-spread", "a2_cw7-7_ds-1to0_p1_q2")] == "excluded_nonstandard"
    assert "후보 거름(결정 129" in (out / m45.SUMMARY_DIR / "summary.md").read_text()
    code, report = m45.audit45(path, out, ef_path, s3)
    assert code == 0, report["findings"]
