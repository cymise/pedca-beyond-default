"""experiments/paper_a_figures.py — 논문 A 그림 네 장의 자료 추출 층 시험(표준 라이브러리만).

1. 통계 도우미: t 구간(요약 파일과 같은 임계값), 짝 구간, 이득 %
2. 순위·빗금 규칙: 1위·2위, 동률은 항목 순서, 2위 − 1위 짝 구간이 0을 포함하면 빗금
3. 4-1 읽기(합성 runs.csv 18셀)와 그림 4(a) 추출
4. K13 후보: BE 없는 조건의 BE5 접기, 결정 74 BE 보호 거름, 접기 대상이 다르면 오류
5. 포착률 추출(합성 capture.csv·rule_capture.csv): ms 칸은 포착률 없음, 규칙 = P2 칸
6. 시나리오 시간표 = 코드 값(구간·활성 수·warm-up·결정 시각 34개)
7. 실제 std16 결과가 있으면: 5-3 대조 PASS, RESULTS 문서 값 몇 개, 그리기(matplotlib가 있을 때만)
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from experiments import paper_a_figures as pf

REAL_ROOT = pf.DEFAULT_ROOT


# ----------------------------------------------------------------------
# 1. 통계 도우미
# ----------------------------------------------------------------------
def test_t_interval_matches_summary_constants():
    ci = pf.t_interval([1.0, 2.0, 3.0, 4.0, 5.0])
    assert ci["mean"] == pytest.approx(3.0)
    # sd = sqrt(2.5), half = 2.776 * sd / sqrt(5)
    assert ci["half"] == pytest.approx(2.776 * (2.5 ** 0.5) / 5 ** 0.5)
    assert ci["df"] == 4
    with pytest.raises(ValueError):
        pf.t_interval([1.0, 2.0])  # df 1 지원 안 함


def test_paired_interval_requires_same_seeds():
    a = {1: 10.0, 2: 12.0, 3: 11.0}
    b = {1: 9.0, 2: 11.0, 3: 10.0}
    ci = pf.paired_interval(a, b)
    assert ci["mean"] == pytest.approx(1.0) and ci["half"] == pytest.approx(0.0)
    with pytest.raises(ValueError):
        pf.paired_interval(a, {1: 1.0, 2: 1.0, 4: 1.0})


def test_gain_pct_sign():
    assert pf.gain_pct(10.0, 8.0) == pytest.approx(20.0)
    assert pf.gain_pct(10.0, 11.0) == pytest.approx(-10.0)


# ----------------------------------------------------------------------
# 2. 순위·빗금
# ----------------------------------------------------------------------
def test_rank_candidates_distinguishable_and_tie_order():
    per = {"D": {1: 10.0, 2: 10.2, 3: 9.8}, "A": {1: 5.0, 2: 5.1, 3: 4.9}, "B": {1: 7.0, 2: 7.1, 3: 6.9}}
    r = pf.rank_candidates(per, "D", ["D", "A", "B"], (1, 2, 3))
    assert r["best"] == "A" and r["runner_up"] == "B"
    assert r["distinguishable"] is True  # 2위 − 1위 = 정확히 2, 구간 폭 0
    assert r["gain_vs_default_pct"] == pytest.approx(50.0)
    # 같은 평균이면 order의 앞선 것이 1위, 차이 0 → 가를 수 없음
    tie = {"D": {1: 3.0, 2: 3.0, 3: 3.0}, "A": {1: 3.0, 2: 3.0, 3: 3.0}}
    r2 = pf.rank_candidates(tie, "D", ["A", "D"])
    assert r2["best"] == "A" and r2["distinguishable"] is False


def test_rank_candidates_noisy_pair_is_hatched():
    per = {"D": {1: 10.0, 2: 10.0, 3: 10.0}, "A": {1: 5.0, 2: 6.0, 3: 4.0}, "B": {1: 6.0, 2: 4.5, 3: 5.0}}
    r = pf.rank_candidates(per, "D", ["D", "A", "B"])
    assert r["best"] == "A" and r["runner_up"] == "B" and r["distinguishable"] is False


def test_rank_candidates_rejects_bad_input():
    with pytest.raises(ValueError):
        pf.rank_candidates({"A": {1: 1.0}}, "D", ["A"])
    with pytest.raises(ValueError):
        pf.rank_candidates({"D": {1: 1.0, 2: 1.0, 3: 1.0}, "A": {1: 1.0, 2: 1.0, 4: 1.0}}, "D", ["D", "A"])
    with pytest.raises(ValueError):
        pf.rank_candidates({"D": {1: 1.0, 2: 1.0, 3: 1.0}, "A": {1: 0.5, 2: 0.5, 3: 0.5}}, "D", ["D", "A"],
                           t_seeds=(4, 5, 6))


# ----------------------------------------------------------------------
# 3. 4-1 합성 결과
# ----------------------------------------------------------------------
def _write_4_1(root: Path, best_combo="a2_cw1-3_ds0_p4_q1"):
    for cell in pf.CELLS_4_1:
        d = root / pf.DIR_4_1 / pf.cell_dir_name(*cell)
        d.mkdir(parents=True)
        with open(d / "runs.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["combo", "seed", "worst_vo_p95_us"])
            for i, combo in enumerate(pf.CANDIDATES_4_1):
                for seed in pf.SEEDS_4_1:
                    base = 8000.0 + 100 * i
                    if combo == best_combo:
                        base = 6000.0
                    w.writerow([combo, seed, base + seed])  # 후보 간 짝 차이가 seed마다 같다 → 구간 폭 0


def test_extract_fig4a_synthetic(tmp_path):
    _write_4_1(tmp_path)
    data = pf.extract_fig4a(tmp_path)
    assert len(data["cells"]) == 18 and len(data["sources"]) == 18
    c = data["cells"][0]
    assert c["best_label"] == "A3" and c["runner_up_label"] == "A0"
    assert c["hatched"] is False
    assert c["default_mean_ms"] == pytest.approx(8.006)
    assert c["gain_vs_default_pct"] == pytest.approx((8006 - 6006) / 8006 * 100)
    flags = {(x["num_sta"], x["num_vo"]): (x["vo_25pct"], x["all_vo"]) for x in data["cells"]}
    assert flags[(12, 3)] == (True, False) and flags[(16, 16)] == (False, True) and flags[(16, 8)] == (False, False)
    # VO 25 % 조건은 160 B의 네 조건뿐(결정 240): VO4-BE12의 1.6kB, 16kB 칸은 테두리 없음
    by_size = {(x["num_sta"], x["num_vo"], x["msdu_bytes"]): x["vo_25pct"] for x in data["cells"]}
    assert sum(by_size.values()) == 4
    assert by_size[(16, 4, 160)] is True and by_size[(16, 4, 1600)] is False and by_size[(16, 4, 16000)] is False


def test_load_4_1_rejects_unknown_combo(tmp_path):
    _write_4_1(tmp_path)
    path = tmp_path / pf.DIR_4_1 / pf.cell_dir_name(*pf.CELLS_4_1[0]) / "runs.csv"
    with open(path, "a", newline="") as fh:
        csv.writer(fh).writerow(["a9_cw0", 4, 1.0])
    with pytest.raises(ValueError):
        pf.load_4_1_runs(tmp_path)


# ----------------------------------------------------------------------
# 4. K13 후보
# ----------------------------------------------------------------------
def _k13_cond(has_be: bool, be5_shift=-1000.0, ratio=1.0, off=9000.0):
    items = {}
    for i, base in enumerate(pf.K13_BASE):
        v = {s: 8000.0 + 10 * i + s for s in pf.SEEDS_STATIC}
        items[base] = {"values": v, "be_ratio": None}
        items[base + "_be5"] = {"values": {s: x + (be5_shift if has_be else 0.0) for s, x in v.items()},
                                "be_ratio": ratio if has_be else None}
    items[pf.OFF_ITEM] = {"values": {s: off + s for s in pf.SEEDS_STATIC}, "be_ratio": None}
    return {"has_be": has_be, "items": items}


def test_k13_fold_be5_without_be():
    cands, folded, excluded = pf.k13_candidates(_k13_cond(False), "beguard")
    assert len(folded) == 6 and not excluded and len(cands) == 7
    sel = pf.select_k13(_k13_cond(False, off=100.0), "delay")
    assert sel["best_label"] == "OFF" and sel["runner_up_label"] == "A5"


def test_k13_fold_refuses_different_values():
    cond = _k13_cond(False)
    cond["items"]["a2_cw7-7_ds2_p4_q1_be5"]["values"][1] += 5.0
    with pytest.raises(ValueError):
        pf.k13_candidates(cond, "delay")


def test_k13_beguard_excludes_low_be_ratio():
    cond = _k13_cond(True, ratio=0.85)
    cands, folded, excluded = pf.k13_candidates(cond, "beguard")
    assert len(excluded) == 6 and not folded and pf.OFF_ITEM in cands
    assert pf.select_k13(cond, "beguard")["best_label"] == "A5"
    assert pf.select_k13(cond, "delay")["best_label"] == "A5+BE5"
    # 0.9 경계는 남는다(결정 74: 0.9배 미만만 뺀다)
    assert not pf.k13_candidates(_k13_cond(True, ratio=0.9), "beguard")[2]
    with pytest.raises(ValueError):
        pf.k13_candidates(cond, "other")


def test_parse_condition():
    m = pf.parse_condition("16000B-vo12_be0-spread")
    assert (m["msdu_bytes"], m["num_vo"], m["num_be"], m["arrival"]) == (16000, 12, 0, "spread")


# ----------------------------------------------------------------------
# 5. 포착률 추출(합성)
# ----------------------------------------------------------------------
CAP_COLS = ["variant", "scenario", "phase", "kind", "algo", "policy", "train_seed", "p1star_mean_us", "p2_mean_us",
            "denominator_mean_us", "gate_met", "rl_mean_us", "capture_pct", "capture_low", "capture_high",
            "diff_p1star_mean_us", "diff_p1star_low_us", "diff_p1star_high_us", "diff_p2_mean_us", "diff_p2_low_us",
            "diff_p2_high_us"]
RULE_COLS = ["variant", "scenario", "phase", "kind", "row", "algo", "policy", "train_seed", "p1star_mean_us",
             "p2_mean_us", "denominator_mean_us", "gate_met", "rule_mean_us", "rule_capture_pct", "rule_capture_low",
             "rule_capture_high", "rule_minus_p2_mean_us", "rule_minus_p2_low_us", "rule_minus_p2_high_us"]


def _write_capture(root: Path):
    d63 = root / pf.DIR_6_3 / "summary"
    d65 = root / pf.DIR_6_5 / "summary"
    d63.mkdir(parents=True)
    d65.mkdir(parents=True)
    with open(d63 / "capture.csv", "w", newline="") as fh, open(d65 / "rule_capture.csv", "w", newline="") as gh:
        w, g = csv.DictWriter(fh, CAP_COLS), csv.DictWriter(gh, RULE_COLS)
        w.writeheader()
        g.writeheader()
        for scen, phase in pf.SEGMENTS:
            ratio = scen == "S3a"
            p1, p2 = (6000.0, 5000.0) if ratio else (16000.0, 16000.0)
            for variant in ("beguard", "original"):
                for algo in ("dqn", "tabq"):
                    rl = 5500.0 if ratio else 16500.0
                    w.writerow(dict(variant=variant, scenario=scen, phase=phase, kind="ratio" if ratio else "ms",
                                    algo=algo, policy="ALL", p1star_mean_us=p1, p2_mean_us=p2,
                                    denominator_mean_us=p1 - p2, gate_met=str(ratio), rl_mean_us=rl,
                                    capture_pct=50.0 if ratio else 500.0, capture_low=20.0, capture_high=80.0,
                                    diff_p2_mean_us=rl - p2, diff_p2_low_us=rl - p2 - 100, diff_p2_high_us=rl - p2 + 100))
                rule_ms = {} if not ratio else dict(rule_minus_p2_mean_us=0.0, rule_minus_p2_low_us=0.0,
                                                    rule_minus_p2_high_us=0.0)
                g.writerow(dict(variant=variant, scenario=scen, phase=phase, kind="ratio" if ratio else "ms",
                                row="rule", p1star_mean_us=p1, p2_mean_us=p2, denominator_mean_us=p1 - p2,
                                gate_met=str(ratio), rule_mean_us=p2,
                                rule_capture_pct=100.0 if ratio else "", rule_capture_low=100.0 if ratio else "",
                                rule_capture_high=100.0 if ratio else "", **rule_ms))


def test_extract_capture_synthetic(tmp_path):
    _write_capture(tmp_path)
    data = pf.extract_capture(tmp_path)
    segs = data["segments"]
    assert len(segs) == 6
    assert segs[0]["series"]["DQN"]["capture_pct"]["mean"] == pytest.approx(50.0)
    assert segs[0]["denominator_ms"] == pytest.approx(1.0)
    # ms 칸: 포착률 없음(csv capture_pct 열의 500은 ms 차이라 쓰지 않는다)
    assert segs[3]["series"]["DQN"]["capture_pct"] is None
    assert segs[3]["series"]["TabularQ"]["minus_p2_ms"]["mean"] == pytest.approx(0.5)
    assert segs[3]["series"]["Rule"]["minus_p2_ms"]["note"].startswith("rule = P2")


def test_extract_capture_rule_gap_must_equal_p2(tmp_path):
    _write_capture(tmp_path)
    path = tmp_path / pf.DIR_6_5 / "summary" / "rule_capture.csv"
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        if r["scenario"] == "S3b" and r["phase"] == "p2-vo12-be0" and r["variant"] == "beguard":
            r["rule_mean_us"] = "17000"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, RULE_COLS)
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(ValueError):
        pf.extract_capture(tmp_path)


# ----------------------------------------------------------------------
# 6. 시나리오 시간표
# ----------------------------------------------------------------------
def test_extract_scenarios_from_code():
    data = pf.extract_scenarios()
    assert data["episode_s"] == 18.0 and data["warmup_s"] == 1.0 and data["decision_period_s"] == 0.5
    dt = data["decision_times_s"]
    assert len(dt) == 34 and dt[0] == 1.0 and dt[-1] == 17.5  # 6-5 요약: 시드당 34결정(구간 10·12·12)
    a = data["scenarios"]["S3a"]["segments"]
    b = data["scenarios"]["S3b"]["segments"]
    assert [(s["num_vo"], s["num_be"]) for s in a] == [(4, 12), (12, 12), (4, 12)]
    assert [(s["num_vo"], s["num_be"]) for s in b] == [(12, 12), (12, 0), (12, 12)]
    assert [(s["start_s"], s["end_s"]) for s in a] == [(0.0, 6.0), (6.0, 12.0), (12.0, 18.0)]
    assert a[0]["kpi_start_s"] == 1.0 and a[1]["kpi_start_s"] == 6.0
    per_segment = [sum(1 for t in dt if s["start_s"] <= t < s["end_s"]) for s in a]
    assert per_segment == [10, 12, 12]


# ----------------------------------------------------------------------
# 7. 실제 결과(있을 때만)
# ----------------------------------------------------------------------
needs_real = pytest.mark.skipif(not (REAL_ROOT / pf.DIR_6_3).is_dir(), reason="std16 결과 폴더 없음(git 밖)")


@needs_real
def test_real_fig4_matches_results_doc():
    data = pf.extract_fig4(REAL_ROOT)
    cells = {c["cell"]: c for c in data["a"]["cells"]}
    # RESULTS §1 4-1 표: 16/12/1600 기본값 8.11 ms, AIFSN 1 +19.2 %; 16/16/16000 끔 +5.0 %
    assert round(cells["16/12/1600"]["default_mean_ms"], 2) == 8.11
    assert cells["16/12/1600"]["best_label"] == "AIFSN1"
    assert round(cells["16/12/1600"]["gain_vs_default_pct"], 1) == 19.2
    assert cells["16/16/16000"]["best_label"] == "OFF" and round(cells["16/16/16000"]["gain_vs_default_pct"], 1) == 5.0
    cx = data["b"]["crosscheck_5_3"]
    assert cx["status"] == "PASS" and not cx["selection_mismatches"]
    rows = {r["condition"]: r for r in data["b"]["conditions"]}
    # 5-3 요약 §2: 16000 vo4_be12(펼쳐 넣기) 보호 판 M6 5.070, 원래 판 M6+BE5
    assert rows["16000B-vo4_be12-spread"]["beguard"]["best_label"] == "A2"
    assert round(rows["16000B-vo4_be12-spread"]["beguard"]["best_mean_ms"], 2) == 5.07
    assert rows["16000B-vo4_be12-spread"]["delay"]["best_label"] == "A2+BE5"


@needs_real
def test_real_capture_and_delay_be_match_results_doc():
    cap = pf.extract_capture(REAL_ROOT)
    s = cap["segments"]
    # RESULTS §5.2: 첫 VO4 DQN 147.0 [120.1, 173.8], VO12 TabQ −76.3 [−269.1, 116.5]; §5.4 규칙 VO12 −132.1
    d = s[0]["series"]["DQN"]["capture_pct"]
    assert (round(d["mean"], 1), round(d["low"], 1), round(d["high"], 1)) == (147.0, 120.1, 173.8)
    assert round(s[1]["series"]["TabularQ"]["capture_pct"]["low"], 1) == -269.1
    assert round(s[1]["series"]["Rule"]["capture_pct"]["mean"], 1) == -132.1
    assert round(s[3]["series"]["TabularQ"]["minus_p2_ms"]["mean"], 2) == 1.94
    dbe = pf.extract_delay_be(REAL_ROOT)
    whole = dbe["panels"][2]["points"]
    assert round(whole["DQN"]["x"], 1) == -24.0 and round(whole["TabularQ"]["x"], 1) == -12.8
    assert round(whole["Rule"]["x"], 1) == -21.5 and round(whole["Rule"]["y"], 2) == 32.74
    assert round(whole["P0"]["y"], 2) == 34.96
    first = dbe["panels"][0]["points"]
    assert round(first["P2|beguard"]["y"], 2) == 5.20 and round(first["AGILE-LOW"]["y"], 2) == 4.48


@needs_real
def test_draw_all_figures(tmp_path):
    pytest.importorskip("matplotlib")
    rc = pf.main(["--fig", "all", "--out", str(tmp_path)])
    assert rc == 0
    for name in pf.FIGURES:
        for ext in ("pdf", "png", "json"):
            assert (tmp_path / f"{name}.{ext}").stat().st_size > 0
        assert json.loads((tmp_path / f"{name}.json").read_text())["figure"] == name


@needs_real
def test_data_only_without_matplotlib(tmp_path):
    rc = pf.main(["--fig", "fig_scenarios", "--data-only", "--out", str(tmp_path)])
    assert rc == 0 and (tmp_path / "fig_scenarios.json").exists() and not (tmp_path / "fig_scenarios.png").exists()


# ----------------------------------------------------------------------
# 8. 부록 그림 — 경계 시각별 끔 비율
# ----------------------------------------------------------------------
def test_boot_fraction_ci_bounds_and_degenerate():
    per = [[0.0, 1.0]] * 5 + [[1.0, 1.0]] * 5
    ci = pf.boot_fraction_ci(per, reps=2000, seed=1)
    assert ci[1] == (1.0, 1.0)  # 모든 정책이 같으면 폭 0
    lo, hi = ci[0]
    assert 0.0 <= lo < 0.5 < hi <= 1.0
    assert pf.boot_fraction_ci(per, reps=2000, seed=1) == ci  # 같은 seed → 같은 구간


def _dec(times, off_at):
    return {"result": {"decisions": [
        {"start_us": int(t * 1e6), "item": "OFF" if off_at(t) else "M6",
         "label": pf.OFF_ITEM if off_at(t) else "a2_cw3-7_ds0_p4_q1", "off": bool(off_at(t))} for t in times]}}


def _write_boundary(root: Path, policy_off=None):
    times = [1.0 + 0.5 * i for i in range(34)]
    p2 = {"S3a": lambda t: 6.0 <= t < 12.0, "S3b": lambda t: True}
    d63, d64, d65 = (root / d / "tasks" for d in (pf.DIR_6_3, pf.DIR_6_4, pf.DIR_6_5))
    for d in (d63, d64, d65):
        d.mkdir(parents=True)
    for scen in ("S3a", "S3b"):
        for prefix in pf.RL_POLICY_PREFIX:
            for ts in pf.TRAIN_SEEDS:
                for es in pf.EVAL_SEEDS:
                    f = policy_off or (lambda t, ts=ts, scen=scen: p2[scen](t - 0.5 * (ts % 3)))
                    (d63 / f"eval-{prefix}-s{ts}-{scen}-s{es}.json").write_text(json.dumps(_dec(times, f)))
        for es in pf.EVAL_SEEDS:
            (d65 / f"rule-beguard-{scen}-s{es}.json").write_text(
                json.dumps(_dec(times, (lambda t: 6.5 <= t < 13.0) if scen == "S3a" else (lambda t: True))))
    (d64 / "gate-P2lag0-beguard-S3a-s19.json").write_text(json.dumps(_dec(times, p2["S3a"])))
    for tag, lag in (("d500ms", 0.5), ("d1000ms", 1.0)):
        for es in pf.EVAL_SEEDS:
            (d64 / f"lag-beguard-{tag}-S3a-s{es}.json").write_text(
                json.dumps(_dec(times, lambda t, lag=lag: 6.0 + lag <= t < 12.0 + lag)))


def test_extract_boundary_synthetic(tmp_path):
    _write_boundary(tmp_path)
    data = pf.extract_boundary(tmp_path, reps=500)
    a = data["scenarios"]["S3a"]
    assert len(a["decision_times_s"]) == 34
    dqn = a["algos"]["DQN"]
    assert dqn["n_per_time"] == 50
    j = a["decision_times_s"].index(6.0)
    # 학습 seed ts % 3 == 0인 정책(3, 6, 9 → 3개 × 평가 seed 5)만 6.0 s에 끔
    assert dqn["off_count"][j] == 15
    kt = data["key_times_S3a"]
    assert kt["P2"] == {"vo4_to_vo12_first_off_majority_s": 6.0, "vo12_to_vo4_first_on_majority_s": 12.0}
    assert kt["Rule"]["vo12_to_vo4_first_on_majority_s"] == 13.0
    assert kt["DQN"]["vo4_to_vo12_first_off_majority_s"] == 6.5  # 끔 정책 3 + 4 = 7개 > 5
    assert data["scenarios"]["S3b"]["references"]["P2"]["off"] == [True] * 34
    row = data["boundary_table_S3a"]["vo4_to_vo12"][1]
    assert row["time_s"] == 6.0 and row["DQN"]["off"] == "15/50" and row["references"]["P2 delayed 0.5 s"] == "M6"


def test_extract_boundary_rejects_inconsistent_off_flag(tmp_path):
    _write_boundary(tmp_path)
    path = tmp_path / pf.DIR_6_3 / "tasks" / "eval-DQN-s1-S3a-s19.json"
    d = json.loads(path.read_text())
    d["result"]["decisions"][0]["off"] = not d["result"]["decisions"][0]["off"]
    path.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        pf.extract_boundary(tmp_path, reps=100)


@needs_real
def test_real_boundary_matches_results_doc():
    data = pf.extract_boundary(REAL_ROOT, reps=200)
    a = data["scenarios"]["S3a"]
    tt = a["decision_times_s"]
    vo12 = [j for j, t in enumerate(tt) if 6.0 <= t < 12.0]
    # RESULTS §5.2: 끔 비율 S3a VO12 DQN 79.0 %, TabQ 66.3 %
    for label, want in (("DQN", 79.0), ("TabularQ", 66.3)):
        c = a["algos"][label]["off_count"]
        assert round(100 * sum(c[j] for j in vo12) / (50 * len(vo12)), 1) == want
    # 6-5 요약: 규칙은 6.5 s 결정부터 끔, 13.0 s 결정부터 켬
    assert data["key_times_S3a"]["Rule"] == {"vo4_to_vo12_first_off_majority_s": 6.5,
                                            "vo12_to_vo4_first_on_majority_s": 13.0}


# ----------------------------------------------------------------------
# 9. 3GPP AR 영상 PDB 그림(결정 223 B1)
# ----------------------------------------------------------------------
def _pdb_node(worst, frac, main=1.0):
    return {"pdb_aux_worst_sta_rate": worst, "pdb_aux_fraction_sta_meeting_target": frac,
            "pdb_worst_sta_rate": main}


def _write_pdb_summary(path: Path, frames, retrained_frames=None):
    data = {"frames": frames, "eval_traffic": {"name": "tr38838m1",
            "params": {"pdb_us": 30000, "pdb_aux_us": 10000, "pdb_target": 0.99}}}
    if retrained_frames is not None:
        data["retrained"] = {"frames": retrained_frames}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _pdb_frames(scale=1.0):
    frames = []
    for scen in ("S3a", "S3b"):
        node = _pdb_node(0.95 * scale, 0.5)
        frames.append({"scenario": scen, "phase": "whole", "variant": "beguard", "P0": node, "P1star": node,
                       "P2": node, "rules": {"tr38838": node, "spread16000": node},
                       "rl": {"tabq": node, "dqn": node}})
    return frames


def test_extract_3gpp_pdb_synthetic_and_mismatch(tmp_path):
    retr = [{"scenario": s, "phase": "whole", "retrained": {"tabq": _pdb_node(0.98, 0.8, 0.9990),
                                                            "dqn": _pdb_node(0.99, 0.9)}} for s in ("S3a", "S3b")]
    _write_pdb_summary(tmp_path / pf.DIR_7_2 / "summary" / "generalization.json", _pdb_frames())
    _write_pdb_summary(tmp_path / pf.DIR_7_6 / "summary" / "generalization.json", _pdb_frames(), retr)
    d = pf.extract_3gpp_pdb(tmp_path)
    assert [r["key"] for r in d["rows"]][:3] == ["P0", "P1*", "P2"]
    tq = next(r for r in d["rows"] if r["key"] == "TabularQ-3GPP")
    assert tq["values"]["S3a"]["pdb_aux_worst_sta_rate"] == pytest.approx(98.0)
    assert d["main_pdb_worst_sta_min_pct"] == pytest.approx(99.90)
    assert d["pdb_aux_ms"] == 10 and d["target_pct"] == pytest.approx(99.0)
    # 7-2와 7-6의 동결 평가가 다르면 거부
    _write_pdb_summary(tmp_path / pf.DIR_7_2 / "summary" / "generalization.json", _pdb_frames(0.9))
    with pytest.raises(ValueError):
        pf.extract_3gpp_pdb(tmp_path)


@needs_real
def test_real_3gpp_pdb_matches_thesis_material():
    # docs/thesis-material/paper-A-2cb2a41/07a_3gpp.tex의 PDB 10 ms 수(옛 7.1절 원고)
    d = pf.extract_3gpp_pdb(REAL_ROOT)
    v = {r["key"]: r["values"] for r in d["rows"]}
    worst = {k: round(x["S3a"]["pdb_aux_worst_sta_rate"], 2) for k, x in v.items()}
    assert worst == {"P0": 95.06, "P1*": 98.39, "P2": 99.44, "Rule-3GPP": 99.39, "Rule-16000": 94.78,
                     "TabularQ-3GPP": 98.72, "DQN-3GPP": 98.98, "TabularQ-16000": 96.56, "DQN-16000": 97.17}
    frac = [round(v[k]["S3a"]["pdb_aux_fraction_sta_meeting_target"], 2) for k in ("P0", "P1*", "P2")]
    assert frac == [3.33, 90.00, 98.33]
    assert [round(v[k]["S3b"]["pdb_aux_worst_sta_rate"], 2) for k in ("P0", "P1*", "P2")] == [97.41, 99.59, 99.63]
    assert round(d["main_pdb_worst_sta_min_pct"], 2) == 99.87


# ----------------------------------------------------------------------
# 10. 줄인 판(--compact, 결정 251·256–258) — 그릴 패널만 고르고 자료는 기본 판과 같다
# ----------------------------------------------------------------------
def test_compact_figures_are_known_and_exclude_scenarios():
    assert set(pf.COMPACT_FIGURES) <= set(pf.FIGURES)
    assert "fig_scenarios" not in pf.COMPACT_FIGURES


def _png_size(path: Path) -> tuple[int, int]:
    """PNG 머리(IHDR)의 가로·세로 픽셀 — 표준 라이브러리만으로."""
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


@needs_real
def test_compact_keeps_extracted_data_and_sets_widths(tmp_path):
    """--compact의 JSON이 기본 경로(--data-only)의 JSON과 같고, 한 단 폭 그림이 88 mm(300 dpi에서 1039 px)인지."""
    pytest.importorskip("matplotlib")
    full, compact = tmp_path / "full", tmp_path / "compact"
    assert pf.main(["--fig", "all", "--data-only", "--out", str(full)]) == 0
    assert pf.main(["--fig", "all", "--compact", "--out", str(compact)]) == 0
    for name in pf.FIGURES:
        assert json.loads((compact / f"{name}.json").read_text()) == json.loads((full / f"{name}.json").read_text())
    one_col = round(88 / 25.4 * 300)
    for name in ("fig4_best_map", "fig_capture", "fig_delay_be", "fig_3gpp_pdb", "fig_boundary_actions_1col"):
        w, h = _png_size(compact / f"{name}.png")
        assert abs(w - one_col) <= 1 and h <= 3.0 * 300, (name, w, h)
    assert (compact / "fig_boundary_actions_1col.pdf").stat().st_size > 0
    assert abs(_png_size(compact / "fig_boundary_actions.png")[0] - round(190 / 25.4 * 300)) <= 1
