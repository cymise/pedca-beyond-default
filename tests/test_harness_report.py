"""하네스 보고 (`pedca_sim.harness.report`) — 평균·95 % CI·paired·CSV·표.

시뮬레이션 없이 가짜 `EpisodeResult`로 산술만 본다.

고정하는 성질:

  1. CI = mean ± t(0.975, n−1)·s/√n, t는 df 1~30 표(교과서 3자리), 그 밖은 1.96.
     n = 3이면 t = 4.303 — 손계산과 비교한다.
  2. NaN이 하나라도 있으면 묶음의 통계가 NaN이다 (main_1144 `_agg` 규약).
  3. paired는 같은 (시나리오, seed)끼리 짝짓고 `정책 − 기준`을 낸다. 짝 없는 seed는
     빼고 경고, 중복·기준 이름 오타는 오류.
  4. CSV 열은 `run_matrix`가 쓰는 것과 같고, 표는 마크다운이다.
"""

from __future__ import annotations

import csv
import math

import pytest

from pedca_sim.harness import (
    KPI_KEYS,
    T_CRIT_95,
    EpisodeResult,
    mean_ci95,
    paired,
    summarize,
    summary_table,
    t_critical_95,
    to_csv,
)
from pedca_sim.harness.result import EPISODE_COLUMNS, PHASE_COLUMNS


def _ep(policy: str, seed: int, value: float, scenario: str = "S", phase_value=None):
    kpi = {key: 0 for key in KPI_KEYS}
    kpi["worst_vo_p95_us"] = value
    return EpisodeResult(
        scenario=scenario, policy=policy, seed=seed, window_us=1_000_000,
        episode_us=5_000_000, num_windows=5, kpi=kpi,
        phase_kpi={"steady": {**kpi, "worst_vo_p95_us": (
            value if phase_value is None else phase_value)}},
        phases=[{"label": "steady", "start_us": 0, "end_us": 5_000_000,
                 "kpi_sta_ids": None, "num_windows": 5}],
        config_summary={"num_sta_total": 8, "num_vo_total": 2, "num_pedca": [2]},
        policy_meta={"enforce_standard_actions": True},
        fingerprint=f"{policy}-{seed}",
    )


# ======================================================================
# 1. t 표와 CI
# ======================================================================
def test_t_table_is_the_textbook_table():
    assert len(T_CRIT_95) == 30 and min(T_CRIT_95) == 1 and max(T_CRIT_95) == 30
    assert (T_CRIT_95[1], T_CRIT_95[2], T_CRIT_95[4], T_CRIT_95[30]) == (
        12.706, 4.303, 2.776, 2.042,
    )
    # 단조 감소하고 1.96보다 크다
    values = [T_CRIT_95[df] for df in range(1, 31)]
    assert values == sorted(values, reverse=True) and values[-1] > 1.96
    assert t_critical_95(31) == 1.96 and t_critical_95(1000) == 1.96
    assert math.isnan(t_critical_95(0))


def test_ci_for_three_seeds_matches_a_hand_calculation():
    # [1, 2, 3]: mean 2, s = 1, half = 4.303 x 1 / sqrt(3) = 2.48434...
    stats = mean_ci95([1.0, 2.0, 3.0])
    assert stats["n"] == 3 and stats["n_nan"] == 0
    assert stats["mean"] == pytest.approx(2.0)
    assert stats["std"] == pytest.approx(1.0)
    assert stats["ci95_half"] == pytest.approx(4.303 / math.sqrt(3))
    assert stats["ci95_half"] == pytest.approx(2.484339, abs=1e-6)
    assert (stats["ci95_low"], stats["ci95_high"]) == (
        pytest.approx(2.0 - 2.484339, abs=1e-6), pytest.approx(2.0 + 2.484339, abs=1e-6),
    )


def test_ci_uses_the_normal_value_beyond_thirty_degrees_of_freedom():
    values = [float(i % 2) for i in range(32)]  # 0,1 번갈아: mean 0.5
    stats = mean_ci95(values)
    s = stats["std"]
    assert stats["ci95_half"] == pytest.approx(1.96 * s / math.sqrt(32))
    values = values[:31]  # df 30 -> 표의 마지막 값
    stats = mean_ci95(values)
    assert stats["ci95_half"] == pytest.approx(2.042 * stats["std"] / math.sqrt(31))


def test_one_seed_has_a_mean_but_no_spread():
    stats = mean_ci95([5.0])
    assert stats["mean"] == 5.0
    assert all(math.isnan(stats[k]) for k in ("std", "ci95_half", "ci95_low", "ci95_high"))
    empty = mean_ci95([])
    assert empty["n"] == 0 and math.isnan(empty["mean"])


def test_a_single_nan_makes_the_group_nan():
    stats = mean_ci95([1.0, float("nan"), 3.0])
    assert stats["n"] == 3 and stats["n_nan"] == 1
    assert math.isnan(stats["mean"]) and math.isnan(stats["ci95_low"])


# ======================================================================
# 2. summarize
# ======================================================================
def test_summarize_groups_in_first_seen_order():
    results = [
        _ep("P1", 1, 10.0), _ep("P0", 1, 20.0), _ep("P1", 2, 12.0), _ep("P0", 2, 22.0),
        _ep("P1", 3, 14.0), _ep("P0", 3, 24.0),
    ]
    rows = summarize(results, "worst_vo_p95_us")
    assert [(r["scenario"], r["policy"]) for r in rows] == [("S", "P1"), ("S", "P0")]
    assert rows[0]["mean"] == pytest.approx(12.0) and rows[0]["std"] == pytest.approx(2.0)
    assert rows[0]["ci95_half"] == pytest.approx(4.303 * 2.0 / math.sqrt(3))
    by_policy = summarize(results, "worst_vo_p95_us", by=("policy",))
    assert [r["policy"] for r in by_policy] == ["P1", "P0"] and "scenario" not in by_policy[0]


def test_summarize_reads_phases_and_scales():
    results = [_ep("P0", s, 1000.0 * s, phase_value=2000.0 * s) for s in (1, 2, 3)]
    (whole,) = summarize(results, "worst_vo_p95_us", scale=1e-3)
    (phase,) = summarize(results, "worst_vo_p95_us", phase="steady", scale=1e-3)
    assert whole["mean"] == pytest.approx(2.0) and phase["mean"] == pytest.approx(4.0)
    assert phase["phase"] == "steady" and whole["phase"] is None


def test_summarize_reports_what_exists_when_asked_for_something_else():
    results = [_ep("P0", 1, 1.0)]
    with pytest.raises(KeyError, match="worst_vo_p95_us"):
        summarize(results, "worst_p95")
    with pytest.raises(KeyError, match="steady"):
        summarize(results, "worst_vo_p95_us", phase="rush")
    with pytest.raises(ValueError, match="묶음 키"):
        summarize(results, "worst_vo_p95_us", by=("colour",))


# ======================================================================
# 3. paired
# ======================================================================
def test_paired_difference_matches_a_hand_calculation():
    results = [_ep("P0", s, v) for s, v in ((1, 10.0), (2, 20.0), (3, 30.0))]
    results += [_ep("P1", s, v) for s, v in ((1, 8.0), (2, 18.0), (3, 31.0))]
    (row,) = paired(results, "worst_vo_p95_us", "P0")
    # 차이 [-2, -2, +1]: mean -1, s = sqrt(3), half = 4.303 x sqrt(3)/sqrt(3) = 4.303
    assert row["policy"] == "P1" and row["reference"] == "P0" and row["n"] == 3
    assert row["mean_diff"] == pytest.approx(-1.0)
    assert row["std_diff"] == pytest.approx(math.sqrt(3))
    assert row["ci95_half"] == pytest.approx(4.303)
    assert row["ref_mean"] == pytest.approx(20.0) and row["policy_mean"] == pytest.approx(19.0)
    assert row["rel_change_pct"] == pytest.approx(-5.0)
    assert row["seeds"] == [1, 2, 3]


def test_paired_pairs_within_each_scenario():
    results = [
        _ep("P0", 1, 10.0, "A"), _ep("P1", 1, 5.0, "A"),
        _ep("P0", 1, 100.0, "B"), _ep("P1", 1, 150.0, "B"),
    ]
    rows = paired(results, "worst_vo_p95_us", "P0")
    assert [(r["scenario"], r["mean_diff"]) for r in rows] == [("A", -5.0), ("B", 50.0)]
    assert rows[1]["rel_change_pct"] == pytest.approx(50.0)


def test_unpaired_seeds_are_dropped_with_a_warning():
    results = [_ep("P0", s, 10.0) for s in (1, 2, 3)] + [_ep("P1", s, 9.0) for s in (2, 3, 4)]
    with pytest.warns(UserWarning, match=r"기준에만 \[1\].*'P1'에만 \[4\]"):
        (row,) = paired(results, "worst_vo_p95_us", "P0")
    assert row["seeds"] == [2, 3] and row["n"] == 2 and row["mean_diff"] == pytest.approx(-1.0)


def test_paired_refuses_ambiguous_or_misnamed_input():
    with pytest.raises(ValueError, match="두 번"):
        paired([_ep("P0", 1, 1.0), _ep("P0", 1, 2.0), _ep("P1", 1, 3.0)],
               "worst_vo_p95_us", "P0")
    with pytest.raises(ValueError, match="결과에 없다"):
        paired([_ep("P0", 1, 1.0)], "worst_vo_p95_us", "PO")
    with pytest.raises(ValueError, match="policy"):
        paired([_ep("P0", 1, 1.0)], "worst_vo_p95_us", "P0", by=("policy",))


def test_a_group_without_the_reference_is_skipped_with_a_warning():
    results = [_ep("P0", 1, 1.0, "A"), _ep("P1", 1, 2.0, "A"), _ep("P1", 1, 2.0, "B")]
    with pytest.warns(UserWarning, match="건너뛴다"):
        rows = paired(results, "worst_vo_p95_us", "P0")
    assert [r["scenario"] for r in rows] == ["A"]


def test_paired_nan_propagates():
    results = [_ep("P0", 1, 10.0), _ep("P0", 2, float("nan")),
               _ep("P1", 1, 9.0), _ep("P1", 2, 9.0)]
    (row,) = paired(results, "worst_vo_p95_us", "P0")
    assert row["n_nan"] == 1 and math.isnan(row["mean_diff"])
    assert math.isnan(row["rel_change_pct"])


# ======================================================================
# 4. CSV·표
# ======================================================================
def test_to_csv_writes_the_matrix_columns(tmp_path):
    results = [_ep("P0", 1, 1.5), _ep("P1", 1, float("nan"))]
    path = to_csv(results, tmp_path / "e.csv")
    with path.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        assert tuple(reader.fieldnames) == EPISODE_COLUMNS
    assert [r["policy"] for r in rows] == ["P0", "P1"]
    assert rows[0]["worst_vo_p95_us"] == "1.5" and rows[1]["worst_vo_p95_us"] == "nan"
    assert rows[0]["num_sta"] == "8" and rows[0]["num_pedca"] == "2"
    path = to_csv(results, tmp_path / "p.csv", table="phases")
    with path.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        assert tuple(reader.fieldnames) == PHASE_COLUMNS
    assert [(r["policy"], r["phase"], r["num_windows"]) for r in rows] == [
        ("P0", "steady", "5"), ("P1", "steady", "5"),
    ]
    with pytest.raises(ValueError):
        to_csv(results, tmp_path / "x.csv", table="windows")


def test_summary_table_renders_markdown():
    results = [_ep("P0", s, float(s)) for s in (1, 2, 3)]
    text = summary_table(summarize(results, "worst_vo_p95_us"), title="최악 p95")
    lines = text.splitlines()
    assert lines[0] == "### 최악 p95"
    assert lines[2] == "| scenario | policy | n | mean | std | ci95 |"
    assert lines[4].startswith("| S | P0 | 3 | 2.00 | 1.00 | [")
    results += [_ep("P1", s, float(s) + 1) for s in (1, 2, 3)]
    text = summary_table(paired(results, "worst_vo_p95_us", "P0"), digits=1)
    assert "| S | P1 | 3 | 2.0 | 3.0 | 1.0 | [" in text
    assert summary_table([]) == "(행 없음)"
    nan_row = summary_table([{"scenario": "S", "policy": "P0", "n": 1, "mean": 1.0,
                              "std": float("nan"), "ci95_low": float("nan"),
                              "ci95_high": float("nan")}])
    assert "| S | P0 | 1 | 1.00 | nan | [nan, nan] |" in nan_row
