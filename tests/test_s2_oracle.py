"""S2 판정 1 재료 (`experiments/s2_oracle.py`) — 정적 오라클 대 구간 오라클, 작업 4a.

고정하는 성질 다섯 묶음:

  1. 정책 구성 — P0·P1-M3·P1-M2·P2의 클래스·행동(여섯 필드 전부)·이름, 조합 표기가 오라클 그리드
     (`oracle_grid.Combo.label`)·DESIGN-agent-policy §6.3과 같다, pickle된다.
  2. 스케줄 시각 — P2 예약 = [(0, M2), (6 s, M3), (12 s, M2)], 구간 길이를 따라간다, 창별 기대 조합의
     규칙(창 0 기본값, warm-up 때문에 첫 적용은 창 1).
  3. 시나리오 — 기본 S2(8 → 16 → 8)와 같은 설정 + 맨 뒤의 구간 `steady`(모집단 VO 전원).
  4. 실행(작은 S2: 구간 0.1 s, 창 50 ms, seed 1·2) — 하네스 결과 파일과 summary.md가 생기고, 결정 로그의
     적용 창·거부·창별 P-EDCA 값이 예약과 맞는다, `steady`·창 KPI의 모집단.
  5. 요약 형식·CLI — 표 (a)~(d)의 머리·행 수·열 수, 숫자가 하네스 `summarize`/`paired`와 같다,
     dry-run은 아무것도 쓰지 않는다, 덮어쓰기 보호, 인자 거부.

실행 길이는 배선 점검용으로 짧다(숫자는 의미 없음). 시뮬레이터·하네스는 호출만 한다.
"""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import io
import math
import pickle
import statistics
import sys
from pathlib import Path

import pytest

from pedca_sim.agent.types import PEDCA_PARAM_KEYS
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    ScheduledParamsPolicy,
    paired,
    s2_intel,
    summarize,
)
from pedca_sim.harness.report import T_CRIT_95

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"


def _load(name: str):
    """`experiments/`는 패키지가 아니다 — 파일에서 적재하고 이름으로 등록한다."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


so = _load("s2_oracle")
og = _load("oracle_grid")

#: 작은 S2 — 구간 0.1 s × 3, 창 50 ms(warm-up = 창 0), seed 1·2.
TINY_PHASE_S = 0.1
TINY_WINDOW_MS = 50
TINY_PHASE_US = 100_000
TINY_WINDOW_US = 50_000
TINY_SEEDS = (1, 2)
M2 = "a2_cw1-3_ds0_p3_q1"
M3 = "a2_cw1-3_ds0_p4_q1"
DEFAULT = "a2_cw7-7_ds0_p1_q2"


def _quiet(_msg: str) -> None:
    pass


def _tables(text: str, heading: str) -> list[str]:
    """`heading` 절의 첫 마크다운 표 줄들 (머리·구분선 포함)."""
    body = text.split(heading, 1)[1]
    lines, started = [], False
    for line in body.splitlines():
        if line.startswith("|"):
            lines.append(line)
            started = True
        elif started:
            break
    return lines


# ======================================================================
# 1. 정책 구성
# ======================================================================
def test_the_pedca_fields_are_the_param_action_keys():
    assert so.PEDCA_FIELDS == PEDCA_PARAM_KEYS
    assert set(so.MENU) == {"M2", "M3"}
    for fields in so.MENU.values():
        assert tuple(fields) == PEDCA_PARAM_KEYS  # 여섯 필드 전부 — 부분 갱신이 아니다


def test_menu_labels_match_the_oracle_grid_and_section_6_3():
    """M2·M3·기본값의 표기가 오라클 그리드의 이름과 같고, 거친 그리드 안에 있다 (§6.3 메뉴 표)."""
    assert so.combo_label(so.MENU["M2"]) == M2 == og.Combo(**so.MENU["M2"]).label
    assert so.combo_label(so.MENU["M3"]) == M3 == og.Combo(**so.MENU["M3"]).label
    assert so.DEFAULT_LABEL == DEFAULT == og.DEFAULT_COMBO.label
    coarse = {c.label for c in og.coarse_grid()}
    assert {M2, M3, DEFAULT} <= coarse
    assert so.S1_BEST == {8: "M2", 16: "M3"}


def test_the_four_policies_are_the_specified_ones():
    specs = so.build_policies()
    assert [s.name for s in specs] == ["P0", "P1-M3", "P1-M2", "P2"] == list(so.POLICY_NAMES)
    assert len({s.name.casefold() for s in specs}) == 4  # 하네스 이름 규칙(대소문자 무시 유일)
    p0, m3, m2, p2 = (s.make() for s in specs)
    assert type(p0) is DefaultPolicy
    assert type(m3) is FixedParamsPolicy and m3.action.pedca == so.MENU["M3"]
    assert type(m2) is FixedParamsPolicy and m2.action.pedca == so.MENU["M2"]
    assert m3.action.edca == {} and m3.action.pedca_enabled is None
    assert type(p2) is ScheduledParamsPolicy
    assert [(at, a.pedca) for at, a in p2.schedule] == [
        (0, so.MENU["M2"]), (6_000_000, so.MENU["M3"]), (12_000_000, so.MENU["M2"])]
    for spec in specs:  # 프로세스 풀(spawn)로 넘어간다
        assert pickle.loads(pickle.dumps(spec)).name == spec.name
        assert spec.enforce_standard_actions  # strict 표준 검증 — 거부는 결정 로그에


def test_each_make_returns_a_fresh_instance():
    for spec in so.build_policies():
        assert spec.make() is not spec.make()


# ======================================================================
# 2. 스케줄 시각
# ======================================================================
def test_the_p2_schedule_follows_the_phase_length():
    assert so.p2_plan(6_000_000) == ((0, "M2"), (6_000_000, "M3"), (12_000_000, "M2"))
    assert so.p2_plan(2_000_000) == ((0, "M2"), (2_000_000, "M3"), (4_000_000, "M2"))
    p2 = so.build_policies(2_000_000)[3].make()
    assert [at for at, _ in p2.schedule] == [0, 2_000_000, 4_000_000]
    plans = so.policy_plans(6_000_000)
    assert plans == {
        "P0": (), "P1-M3": ((0, "M3"),), "P1-M2": ((0, "M2"),),
        "P2": ((0, "M2"), (6_000_000, "M3"), (12_000_000, "M2")),
    }


def test_expected_labels_put_the_first_action_on_window_1():
    """창 0은 기본값(env가 첫 관측 전에 돌린다), 예약 at_us ≤ k·창인 마지막 조합이 창 k에 걸린다."""
    p2 = so.expected_labels(so.p2_plan(6_000_000), 18, 1_000_000)
    assert p2 == [DEFAULT] + [M2] * 5 + [M3] * 6 + [M2] * 6
    assert so.expected_labels((), 18, 1_000_000) == [DEFAULT] * 18
    assert so.expected_labels(((0, "M3"),), 3, 1_000_000) == [DEFAULT, M3, M3]
    # 경계가 창 한가운데면 그 뒤 첫 창 경계에서 (ScheduledParamsPolicy와 같은 규칙)
    assert so.expected_labels(((0, "M2"), (1_500_000, "M3")), 4, 1_000_000) == [
        DEFAULT, M2, M3, M3]


# ======================================================================
# 3. 시나리오
# ======================================================================
def test_the_scenario_is_the_default_s2_plus_a_steady_phase():
    sc = so.build_scenario()
    base = s2_intel()
    assert sc.name == base.name == "S2-n8-16-8-160B"
    assert sc.window_us == 1_000_000
    assert sc.phases[:3] == base.phases
    assert [p.label for p in sc.phases] == ["p1-n8", "p2-n16", "p3-n8", "steady"]
    steady = sc.phases[3]
    assert (steady.start_us, steady.end_us, steady.kpi_sta_ids) == (1_000_000, 18_000_000, None)
    assert sc.build(3) == base.build(3)  # 같은 설정 — 구간 하나가 더 붙었을 뿐
    sc.check_config(sc.build(3), 3)  # 구간 경계 = 창 경계, seed 일치


def test_the_scenario_follows_phase_and_window_arguments():
    sc = so.build_scenario(TINY_PHASE_US, TINY_WINDOW_US)
    assert [(p.label, p.start_us, p.end_us) for p in sc.phases] == [
        ("p1-n8", 50_000, 100_000), ("p2-n16", 100_000, 200_000),
        ("p3-n8", 200_000, 300_000), ("steady", 50_000, 300_000)]
    assert sc.build(1).sim_time == 300_000
    with pytest.raises(ValueError, match="배수"):
        so.build_scenario(1_500_000, 1_000_000)
    with pytest.raises(ValueError, match="warm-up"):
        so.build_scenario(1_000_000, 1_000_000)


# ======================================================================
# 4. 실행 — 작은 S2
# ======================================================================
@pytest.fixture(scope="module")
def tiny_run(tmp_path_factory):
    """`main`이 부르는 `run_experiment`를 한 번 — 4 정책 × seed 1·2 = 8 에피소드 (workers 2)."""
    out = tmp_path_factory.mktemp("s2_oracle")
    sc, results, text = so.run_experiment(
        TINY_SEEDS, phase_us=TINY_PHASE_US, window_us=TINY_WINDOW_US, workers=2,
        out_dir=out, log=_quiet,
    )
    return out, text, sc, results


@pytest.fixture(scope="module")
def tiny_results(tiny_run):
    _, _, sc, results = tiny_run
    return sc, results


def test_the_run_writes_the_harness_files_and_the_summary(tiny_run):
    out, text, sc, _ = tiny_run
    assert sc.name == "S2-n8-16-8-160B-d0.1-0.1-0.1s-w50ms"
    for name in ("episodes.csv", "phases.csv", "episodes.jsonl", so.SUMMARY_MD):
        assert (out / name).is_file(), name
    assert (out / so.SUMMARY_MD).read_text(encoding="utf-8") == text
    logs = sorted(p.name for p in (out / "decisions").glob("*.jsonl"))
    assert logs == sorted(f"{sc.name}__{p}__{s}.jsonl" for p in so.POLICY_NAMES for s in TINY_SEEDS)
    with (out / "episodes.csv").open(encoding="utf-8") as f:
        assert len(f.read().strip().splitlines()) == 1 + 8
    with (out / "phases.csv").open(encoding="utf-8") as f:
        assert len(f.read().strip().splitlines()) == 1 + 8 * 4  # 에피소드 × 구간 4


def test_the_decision_log_applies_the_schedule_at_window_boundaries(tiny_results):
    """P1은 창 1(warm-up 뒤 첫 결정)에, P2는 창 1·2·4(= 0.05·0.1·0.2 s)에 — 거부 0, 창별 값 = 예약."""
    sc, results = tiny_results
    rows = so.decision_rows(results, sc, TINY_PHASE_US)
    assert len(rows) == 8
    applied: dict[str, set] = {}
    for r in rows:
        applied.setdefault(r["policy"], set()).add(tuple(r["applied"]))
    assert applied["P0"] == {()}
    assert applied["P1-M3"] == applied["P1-M2"] == {((1, 50_000),)}
    assert applied["P2"] == {((1, 50_000), (2, 100_000), (4, 200_000))}
    assert all(r["rejections"] == 0 and r["matches"] for r in rows)
    p2 = next(r for r in rows if r["policy"] == "P2")
    assert p2["effective"] == [DEFAULT, M2, M3, M3, M2, M2]
    assert all(r["decisions"] == 5 for r in rows)  # 창 6개 = 결정 5회


def test_the_decision_check_catches_a_wrong_schedule(tiny_results):
    """기대 예약이 틀리면 `matches`가 거짓 — 검사가 공허하지 않다."""
    sc, results = tiny_results
    ep = next(e for e in results if e.policy == "P2")
    assert not so.decision_check(ep, sc, ((0, "M3"),))["matches"]
    assert so.decision_check(ep, sc, so.p2_plan(TINY_PHASE_US))["matches"]


def test_the_files_match_the_returned_results(tiny_run):
    """결과 파일(episodes.csv·결정 로그 JSONL) = 돌려준 결과 — 지문과 창별 적용 여부."""
    import csv
    import json

    out, _, sc, results = tiny_run
    with (out / "episodes.csv").open(newline="", encoding="utf-8") as f:
        on_disk = {(r["policy"], int(r["seed"])): r["fingerprint"] for r in csv.DictReader(f)}
    assert on_disk == {(ep.policy, ep.seed): ep.fingerprint for ep in results}
    for ep in results:
        path = out / "decisions" / f"{sc.name}__{ep.policy}__{ep.seed}.jsonl"
        logged = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        assert [r["applied"] for r in logged] == [r["applied"] for r in ep.decisions]
        assert [r["start_us"] for r in logged] == [r["start_us"] for r in ep.decisions]


def test_steady_population_is_every_vo_and_window_kpis_keep_the_phase_population(tiny_results):
    sc, results = tiny_results
    vo_all = (1, 2, 3, 4)
    for ep in results:
        windows = ep.window_vo_samples
        steady = sum(len(windows[k].get(s, ())) for k in range(1, len(windows)) for s in vo_all)
        assert ep.phase_kpi["steady"]["vo_samples"] == steady
        # 창 KPI의 모집단 = 그 창을 덮는 **첫** 구간(S2 구간) — 덧붙인 steady는 맨 뒤라 끼어들지 않는다
        for record in ep.decisions[1:]:
            k = record["window"]
            phase = next(p for p in sc.phases if p.covers(record["start_us"], record["end_us"]))
            assert phase.label != "steady"
            expected = sum(len(windows[k].get(s, ())) for s in phase.kpi_sta_ids)
            assert record["window_kpi"]["vo_samples"] == expected


# ======================================================================
# 5. 요약 형식·CLI
# ======================================================================
def test_the_summary_has_tables_a_to_d(tiny_run):
    _, text, _, _ = tiny_run
    for heading in ("## (a) 최악 VO STA p95", "## (b) paired 차이", "## (c) 보조 지표",
                    "## (d) 결정 로그", "## 부록 A", "## 부록 B", "**판정 없음**"):
        assert heading in text, heading
    expected_rows = {"## (a)": 4, "## (b)": 5, "## (c)": 4 * 4, "## (d)": 4, "## 부록 A": 8}
    for heading, rows in expected_rows.items():
        table = _tables(text, heading)
        assert len(table) == 2 + rows, heading
        assert len({line.count("|") for line in table}) == 1, heading  # 표가 깨지지 않는다
    comparisons = [line.split("|")[1].strip() for line in _tables(text, "## (b)")[2:]]
    assert comparisons == ["P1-M3 − P0", "P1-M2 − P0", "P2 − P0", "P2 − P1-M3", "P2 − P1-M2"]
    head = _tables(text, "## (a)")[0]
    for label in ("`p1-n8`", "`p2-n16`", "`p3-n8`", "`steady`"):
        assert label in head
    decisions = "\n".join(_tables(text, "## (d)"))
    assert "1 (0.05 s), 2 (0.1 s), 4 (0.2 s) — seed 전부 같음" in decisions
    assert "| 0 | 2 / 2 |" in decisions  # 거부 0, 창별 값 = 예약 2/2


def test_the_summary_numbers_are_the_harness_numbers(tiny_run, tiny_results):
    """표 (a)·(b)의 칸 = seed별 값에서 직접 계산한 평균·t 구간 (df 1: t = 12.706)."""
    _, text, _, _ = tiny_run
    _, results = tiny_results

    def values(policy, label):
        return [ep.phase_kpi[label]["worst_vo_p95_us"] * 1e-3
                for ep in sorted(results, key=lambda e: e.seed) if ep.policy == policy]

    vals = values("P0", "p2-n16")
    half = T_CRIT_95[1] * statistics.stdev(vals) / math.sqrt(2)
    row = next(line for line in _tables(text, "## (a)") if line.startswith("| P0 |"))
    assert f"{statistics.mean(vals):.2f} ± {half:.2f}" == row.split("|")[3].strip()

    diffs = [a - b for a, b in zip(values("P2", "steady"), values("P1-M3", "steady"))]
    ref = paired(results, "worst_vo_p95_us", "P1-M3", phase="steady", scale=1e-3)
    harness = next(r for r in ref if r["policy"] == "P2")
    assert harness["mean_diff"] == pytest.approx(statistics.mean(diffs))
    line = next(line for line in _tables(text, "## (b)") if line.startswith("| P2 − P1-M3 |"))
    assert line.split("|")[5].strip().startswith(f"{statistics.mean(diffs):+.2f} [")
    rows = summarize(results, "worst_vo_p95_us", by=("policy",), phase="steady", scale=1e-3)
    assert {r["policy"] for r in rows} == set(so.POLICY_NAMES)


def test_dry_run_prints_the_plan_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "never"
    assert so.main(["--dry-run", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "S2-n8-16-8-160B" in text and "20 에피소드" in text and "workers 8" in text
    assert f"0 s: M2 {M2} → 6 s: M3 {M3} → 12 s: M2 {M2}" in text
    assert f"P1-M3  0 s: M3 {M3}" in text and f"P0     기본값 {DEFAULT}" in text
    assert "steady [1, 18) s VO 전원" in text and "예상 벽시계" in text
    assert not out.exists()


def test_an_existing_result_needs_overwrite(tmp_path):
    """이전 결과가 있으면 에피소드를 돌리기 전에 멈춘다 (run_matrix의 FileExistsError)."""
    (tmp_path / "episodes.csv").write_text("old\n", encoding="utf-8")
    with contextlib.redirect_stderr(io.StringIO()), pytest.raises(SystemExit):
        so.main(["--phase-s", str(TINY_PHASE_S), "--window-ms", str(TINY_WINDOW_MS),
                 "--seeds", "1", "--workers", "1", "--out", str(tmp_path)], log=_quiet)
    assert (tmp_path / "episodes.csv").read_text(encoding="utf-8") == "old\n"
    assert not (tmp_path / so.SUMMARY_MD).exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["--phase-s", "1.5", "--dry-run"],                       # 1 s 창의 배수가 아니다
        ["--phase-s", "1", "--dry-run"],                         # warm-up 1창이 첫 구간을 다 덮는다
        ["--workers", "0", "--dry-run"],
        ["--seeds", "1,1", "--dry-run"],
        ["--seeds", "x", "--dry-run"],
        ["--window-ms", "0", "--dry-run"],
    ],
)
def test_bad_arguments_are_refused(argv):
    with contextlib.redirect_stderr(io.StringIO()), pytest.raises(SystemExit):
        so.main(argv)


def test_the_cost_model_counts_waves():
    one = so.episode_cost_s(6_000_000)
    assert one == pytest.approx(6 * (3 * so._COST_A_S + so._COST_B_S * (8 + 16 + 8)))
    assert so.estimate_wall_s(20, 8, 6_000_000) == pytest.approx(3 * one)  # 8 + 8 + 4
    assert so.estimate_wall_s(4, 8, 6_000_000) == pytest.approx(one)
    assert so.estimate_wall_s(0, 8, 6_000_000) == 0.0


def test_policies_are_partials_of_harness_classes():
    """make는 람다가 아니라 클래스(또는 그 partial) — spawn 풀이 이름으로 찾는다."""
    for spec in so.build_policies():
        target = spec.make.func if isinstance(spec.make, functools.partial) else spec.make
        assert target in (DefaultPolicy, FixedParamsPolicy, ScheduledParamsPolicy)
