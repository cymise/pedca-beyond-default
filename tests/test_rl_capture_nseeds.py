"""결정 118 (라) — 학습 seed n개(3 또는 5) 요약 일반화 시험: `rl_capture`·`rl_rule_capture`·`rl_lag_capture`, 10정책 계획, 폴더 대조 도구.

- n = 3: 기존 합성 기록(`test_eval_menu_rl_s3`의 세계)으로 낸 RL 요약 네 파일이 이 일반화 **전 코드**의 출력과 바이트 단위로 같다(임시 경로·
  계획 SHA만 표시로 바꾼 SHA-256 고정 — 값은 일반화 전 코드로 낸 출력에서 잰 것). 규칙·P2-지연 요약의 n = 3 문구(자유도 2·"[t df2]")도 그대로.
- n = 5: 같은 합성 세계에 학습 seed 4·5를 더한 10정책 평가 — 알고리즘 t 구간 자유도 4(t = 2.776, 손 계산), 머리·statistics에 "df4"·"자유도 4",
  "df2"·"자유도 2" 없음, 학습 seed 1–3 정책별 값은 n = 3 요약과 같음, audit PASS(세 요약 모두).
- 섞인 n·중복 seed·다른 seed 집합·범위 밖 n은 거부(`rl_capture.train_seed_count`).
- 10정책 계획(`eval_menu_rl_s3.py`·`eval_menu_rl_s3_tr.py`): 6정책 계획의 작업이 같은 키·같은 내용으로 다 들어 있다(합성 체크포인트 dry-run 포함).
- `compare_eval_records`: 옛 6정책 폴더 ↔ 새 10정책 폴더 공통 작업 PASS, 결과·원표본·작업 정의가 다르거나 기록이 없으면 FAIL.
"""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import math
from pathlib import Path
import re
import shutil
from statistics import mean, stdev

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import compare_eval_records as cer
from experiments import cwds_followup as cf
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_lag_capture as lc
from experiments import rl_rule_capture as rr
from experiments import tr38838_capture as tc

rule_t = importlib.import_module("test_rl_rule_baseline")
lag_t = importlib.import_module("test_rl_lag_oracle")

SEEDS = list(ev.EVAL_SEEDS)
#: n = 3 RL 요약(합성 세계)의 SHA-256 — 임시 경로를 `<ROOT>`, 계획 SHA를 `<PLAN>`(앞 12자는 `<PLAN12>`)으로 바꾼 뒤. 이 일반화 **전** 코드
#: (커밋 4b048cd)의 `rl_capture.summarize(reps=200)` 출력에서 잰 값이다 — 바뀌면 n = 3 출력이 바뀐 것.
N3_RL_SHA = {
    # summary.json의 judgement 문자열 "interpretation: …" 표기만 바꾼 뒤의 값(2026-12-15 공개용 정리, 계산 경로 그대로)
    "summary.json": "cc16473cce02632d08216dfe8f06379dccd5ec475414a19c48ad3da8650fae70",
    "summary.md": "3fce72123df9847dc471ce61bdcf99b6dd645949c943a0cebe6c531071ba1907",
    "capture.csv": "ea1ed84e1a59e9b0c18a77f7f595837b553ab4862e138e4d11e1a47d73849368",
    "rl_items.csv": "6e656470c6d5caf20599df291d6ff50155d2312f399f3f478d83f0a60261c605",
}


def policies(n: int) -> list[dict]:
    """합성 정책 항목(알고리즘 × 학습 seed 1..n) — `test_eval_menu_rl_s3.POLICIES`와 같은 모양(n = 3이면 같은 목록)."""
    return [dict(name=f"{ev.ALGO_LABEL[a]}-s{s}", algo=a, train_seed=s, checkpoint_sha256="0" * 64,
                 snapshot_file=f"policies/{ev.ALGO_LABEL[a]}-s{s}.json", snapshot_sha256="0" * 64)
            for a in ("tabq", "dqn") for s in range(1, n + 1)]


def _eval_world(root: Path, k15, k14, pols) -> dict:
    out = root / "eval"
    refs = ev.gate_references(k15, k14)
    plan = ev.plan_value(pols, refs, k15_dir=k15, k14_dir=k14, git_commit=None, sources=ev.source_hashes())
    cs.immutable_json(out / ev.PLAN_JSON, plan)
    w = dict(k15=k15, k14=k14, out=out, plan=json.loads(cs.canonical(plan)), plan_path=out / ev.PLAN_JSON)
    bt._full_run(w)
    return w


@pytest.fixture(scope="module")
def worlds(tmp_path_factory):
    """합성 S3 기록 하나 위에 6정책(n = 3)·10정책(n = 5) 평가 + 각각의 RL·규칙·P2-지연 요약."""
    root = tmp_path_factory.mktemp("nseeds")
    k15, k14 = bt.build_s3_dirs(root / "s3")
    out = {}
    for n in (3, 5):
        w = _eval_world(root / f"n{n}", k15, k14, policies(n))
        s = rc.summarize(w["out"], k15_dir=k15, k14_dir=k14, reps=200)
        w["rule"], w["lag"] = root / f"n{n}" / "rule", root / f"n{n}" / "lag"
        rule_t._run_rule(w)
        lag_t._run_lag(w)
        out[n] = dict(w=w, rl=s, rule=rr.summarize(w["rule"], eval_out=w["out"], reps=200),
                      lag=lc.summarize(w["lag"], eval_out=w["out"], reps=200))
    out["root"], out["k15"], out["k14"] = root, k15, k14
    return out


def _normalized_sha(path: Path, roots, plan_sha: str) -> str:
    """임시 경로(뿌리들 — 긴 것부터)를 `<ROOT>`로, 계획 SHA를 `<PLAN>`·`<PLAN12>`로 바꾼 뒤의 SHA-256."""
    text = path.read_text(encoding="utf-8")
    for r in sorted({s for root in roots for s in (str(root), str(Path(root).resolve()))}, key=len, reverse=True):
        text = text.replace(r, "<ROOT>")
    text = text.replace(plan_sha, "<PLAN>").replace(plan_sha[:12], "<PLAN12>")
    return hashlib.sha256(text.encode()).hexdigest()


def _texts(d: Path) -> str:
    """요약 폴더의 json·md·csv 글(감사 보고 제외) — 16진 SHA(12자 이상)는 지운다("df2"가 SHA 안에 우연히 있을 수 있다)."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(d.iterdir()) if p.suffix in (".json", ".md", ".csv")
                     and "audit" not in p.name)
    return re.sub(r"[0-9a-f]{12,}", "", text)


# ======================================================================
# t 값·n 확인
# ======================================================================
def test_t_values_and_table():
    from pedca_sim.harness.report import T_CRIT_95

    assert rc.t975(2) == 4.303 == round(cs.T95_DF2, 3) and rc.t975(4) == 2.776 == round(cf.T95_DF4, 3)
    assert all(rc.t975(k) == T_CRIT_95[k] for k in range(1, 31))
    with pytest.raises(ValueError, match="표 밖"):
        rc.t975(31)
    assert rc.t_table(2) == {"2": 4.303, "4": 2.776} and rc.t_table(4) == {"4": 2.776}
    want = {k: T_CRIT_95[k] for k in range(1, 10)}
    assert rc._A_T == rr._Q_T == lc._Q_T == tc._Q_T == want            # 감사의 독립 표 = 같은 교과서 값
    assert rc.TRAIN_SEEDS_MAX - 1 == max(want)


def test_train_seed_count_accepts_equal_n_and_refuses_the_rest():
    assert rc.train_seed_count(policies(3)) == 3 and rc.train_seed_count(dict(policies=policies(5))) == 5
    mixed = [p for p in policies(5) if not (p["algo"] == "dqn" and p["train_seed"] > 3)]
    with pytest.raises(ValueError, match="섞인 n"):
        rc.train_seed_count(mixed)
    dup = policies(3) + [dict(policies(3)[0], name="TabQ-s1b")]
    with pytest.raises(ValueError, match="같은 학습 seed"):
        rc.train_seed_count(dup)
    other = [dict(p, train_seed=p["train_seed"] + (3 if p["algo"] == "dqn" else 0)) for p in policies(3)]
    with pytest.raises(ValueError, match="집합"):
        rc.train_seed_count(other)
    with pytest.raises(ValueError, match="2–10"):
        rc.train_seed_count(policies(1))
    with pytest.raises(ValueError, match="2–10"):
        rc.train_seed_count(policies(11))
    with pytest.raises(ValueError, match="정책이 없다"):
        rc.train_seed_count([])


def test_comparison_block_n5_by_hand():
    rows = {f"s{j}": [1000.0 * j + 37 * e + (j * e) % 7 for e in range(5)] for j in range(1, 6)}
    p1 = [9000.0, 9100, 8900, 9050, 9200]
    p2 = [2000.0, 2100, 1900, 2050, 2200]
    b = rc.comparison_block(rows, {"P1star": p1, "P2": p2}, key="k", reps=50, ratio=True)
    caps = [100 * mean(a - c for a, c in zip(p1, v)) / mean(a - c for a, c in zip(p1, p2)) for v in rows.values()]
    assert b["capture"]["df"] == 4 and b["capture"]["mean"] == pytest.approx(mean(caps))
    assert b["capture"]["half"] == pytest.approx(2.776 * stdev(caps) / math.sqrt(5))
    d2 = [mean(a - c for a, c in zip(v, p2)) for v in rows.values()]
    assert b["diffs"]["P2"]["df"] == 4 and b["diffs"]["P2"]["half"] == pytest.approx(2.776 * stdev(d2) / math.sqrt(5))
    one = rc.comparison_block({"s1": rows["s1"]}, {"P1star": p1, "P2": p2}, key="k", reps=10, ratio=True)
    assert one["diffs"] is None and one["capture"] is None                      # 정책 하나 — 알고리즘 구간 없음(전과 같음)


# ======================================================================
# n = 3 — 이 일반화 전 출력 그대로
# ======================================================================
def test_n3_rl_summary_bytes_equal_the_code_before(worlds):
    w = worlds[3]["w"]
    d = w["out"] / rc.SUMMARY_DIR
    psha = ev.plan_sha(w["plan"])
    # 고정값을 잰 세계는 `<ROOT>/s3`·`<ROOT>/eval` — 여기는 `<root>/s3`·`<root>/n3/eval`이라 뿌리 둘을 같은 표시로 바꾼다
    got = {name: _normalized_sha(d / name, (worlds["root"] / "n3", worlds["root"]), psha) for name in N3_RL_SHA}
    assert got == N3_RL_SHA


def test_n3_statistics_and_headers_keep_the_old_strings(worlds):
    s = worlds[3]["rl"]
    assert s["statistics"]["main"] == ("per algorithm: one value per training seed (mean over 5 eval seeds), mean of 3 with "
                                       "t interval df 2")
    assert s["statistics"]["t"] == {"2": 4.303, "4": 2.776}
    md = (worlds[3]["w"]["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "학습 seed 3개 평균 [t 구간 자유도 2, t = 4.303]" in md and "포착률 % [t df2]" in md and "df4" not in md.replace("[df4]", "")
    r = worlds[3]["rule"]["statistics"]
    assert r["rl_minus_rule"].startswith("per algorithm: mean of 3 training-seed means, t df 2 (conditional")
    assert r["rl_capture"] == "decision 97 capture of the RL policies in ratio cells (same formula), t df 2"
    assert r["t"] == {"2": 4.303, "4": 2.776}
    rmd = (worlds[3]["w"]["rule"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "RL 포착률 % [t df2] | RL − 규칙 ms [t df2]" in rmd and "학습 seed 3개 t(자유도 2, 평가 seed" in rmd
    g = worlds[3]["lag"]["statistics"]
    assert g["rl_minus_delayed"] == "mean_e(L_RL - L_P2lag): per policy paired t df 4; per algorithm mean of 3 policy means, t df 2"
    lmd = (worlds[3]["w"]["lag"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "총차 RL − P2 ms [t df2]" in lmd and "범위: S3a·16000 B·학습 seed 3·d 2개." in lmd


# ======================================================================
# n = 5 — 자유도 4
# ======================================================================
def test_n5_rl_summary_uses_df4_by_hand(worlds):
    s = worlds[5]["rl"]
    assert s["statistics"]["main"].endswith("mean of 5 with t interval df 4") and s["statistics"]["t"] == {"4": 2.776}
    cells = {(c["variant"], c["scenario"], c["phase"]): c for c in s["capture"]}
    c = cells[("beguard", "S3a", "p2-vo12-be12")]
    assert c["kind"] == "ratio"
    p1, p2 = c["p1star_us"], c["p2_us"]
    caps = []
    for j in range(1, 6):
        rl = [bt._rl_value(dict(scenario="S3a", algo="tabq", train_seed=j, seed=e), 1) + bt.WOBBLE[e] for e in SEEDS]
        caps.append(100 * mean(a - b for a, b in zip(p1, rl)) / mean(a - b for a, b in zip(p1, p2)))
        assert c["algos"]["tabq"]["policies"][f"TabQ-s{j}"]["capture_pct"] == pytest.approx(caps[-1])
    blk = c["algos"]["tabq"]
    assert blk["capture"]["df"] == 4 and blk["capture"]["mean"] == pytest.approx(mean(caps))
    assert blk["capture"]["half"] == pytest.approx(2.776 * stdev(caps) / math.sqrt(5))
    assert all(b["diffs"][r]["df"] == 4 for x in s["capture"] for b in x["algos"].values() for r in ("P1star", "P2"))
    assert all(b["diffs"][r]["df"] == 4 for x in s["references"] for b in x["algos"].values() for r in rc.REFERENCE_POLICIES)
    assert all(b["pct_vs_p0"]["df"] == 4 for x in s["be_cost"] for b in x["algos"].values())
    assert all(b["mean_us"]["df"] == 4 for x in s["group_completion"] for b in x["algos"].values())
    # 이원 부트스트랩: 행 = 학습 seed 5개(같은 칸 이름 → 같은 난수 seed, 행 수만 다르다)
    rows = [c["algos"]["tabq"]["policies"][f"TabQ-s{j}"]["rl_us"] for j in range(1, 6)]
    want = rc.bootstrap_two_way(rows, {"P1star": p1, "P2": p2}, reps=200, seed=rc.boot_seed(blk["bootstrap_key"]))
    assert blk["bootstrap"] == json.loads(cs.canonical(want))
    # 행동 분포: 알고리즘 합 = 정책 5개 × 평가 seed 5개
    a = next(r for r in s["actions"] if r["phase"] == "whole")["algos"]["tabq"]["all"]
    assert a["decisions"] == 5 * 5 * 34


def test_n5_per_policy_values_of_seeds_1_to_3_equal_the_n3_summary(worlds):
    s3, s5 = worlds[3]["rl"], worlds[5]["rl"]
    for c3, c5 in zip(s3["capture"], s5["capture"]):
        assert (c3["variant"], c3["scenario"], c3["phase"], c3["kind"]) == (c5["variant"], c5["scenario"], c5["phase"], c5["kind"])
        for algo in c3["algos"]:
            for name, v in c3["algos"][algo]["policies"].items():
                assert c5["algos"][algo]["policies"][name] == v
    assert {k: v for k, v in s5["rl_p95_us"].items() if k.split("|")[0][-1] in "123"} == s3["rl_p95_us"]


def test_n5_labels_say_df4_everywhere(worlds):
    w = worlds[5]["w"]
    for d, s in ((w["out"] / "summary", worlds[5]["rl"]), (w["rule"] / "summary", worlds[5]["rule"]),
                 (w["lag"] / "summary", worlds[5]["lag"])):
        text = _texts(d)
        for bad in ("df2", "df 2", "자유도 2", "seed 3개", "mean of 3", "학습 seed 3", "정책 3개"):
            assert bad not in text, (d, bad)
        assert "[t df4]" in text or "t df 4" in text
        assert s["statistics"]["t"] == {"4": 2.776}
    md = (w["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "학습 seed 5개 평균 [t 구간 자유도 4, t = 2.776]" in md and "정책 5개 × 평가 seed 5개 합" in md
    assert "포착률 % [t df4] | 부트스트랩 | RL − P1\\* ms [t df4] | RL − P2 ms [t df4]" in md
    assert "RL 포착률 % [t df4] | RL − 규칙 ms [t df4]" in (w["rule"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "지연 일정 기준 포착률 % [t df4]" in (w["lag"] / "summary" / "summary.md").read_text(encoding="utf-8")


def test_n5_rule_and_lag_use_all_five_seeds_by_hand(worlds):
    r = worlds[5]["rule"]
    x = next(c for c in r["cells"] if (c["variant"], c["scenario"], c["phase"]) == ("beguard", "S3a", "p2-vo12-be12"))
    blk = x["algos"]["dqn"]
    means = [blk["policies"][f"DQN-s{j}"]["diffs"]["rule"]["mean"] for j in range(1, 6)]
    assert blk["diffs"]["rule"]["df"] == 4 and blk["diffs"]["rule"]["mean"] == pytest.approx(mean(means))
    assert blk["diffs"]["rule"]["half"] == pytest.approx(2.776 * stdev(means) / math.sqrt(5))
    assert blk["rl_capture"]["df"] == 4
    lag = worlds[5]["lag"]
    y = next(c for c in lag["cells"] if not c.get("incomplete"))
    lb = y["algos"]["tabq"]
    vals = [lb["policies"][f"TabQ-s{j}"]["rl_minus_delayed"]["mean"] for j in range(1, 6)]
    assert lb["rl_minus_delayed"]["df"] == 4 and lb["rl_minus_delayed"]["mean"] == pytest.approx(mean(vals))
    assert lb["rl_minus_delayed"]["half"] == pytest.approx(2.776 * stdev(vals) / math.sqrt(5))
    assert lag["checks"]["eval_summary"]["status"] == "PASS"     # 기존 포착률 = n = 5 본 평가 요약


def test_n5_audits_pass_and_catch_a_changed_df4_interval(worlds, tmp_path):
    w = worlds[5]["w"]
    assert rc.audit(w["out"], k15_dir=worlds["k15"])[0] == 0
    assert rr.audit(w["rule"], eval_out=w["out"])[0] == 0
    assert lc.audit(w["lag"], eval_out=w["out"])[0] == 0
    out = tmp_path / "eval"
    shutil.copytree(w["out"], out)
    sj = out / "summary" / "summary.json"
    s = cs.read_json(sj)
    cell = next(c for c in s["capture"] if c["kind"] == "ratio")
    cell["algos"]["dqn"]["capture"]["low"] -= 1.0          # 자유도 2의 반폭이었다면 — audit가 자유도 4로 다시 잰다
    cs.atomic_json(sj, s)
    code, rep = rc.audit(out, k15_dir=worlds["k15"])
    assert code == 1 and any("알고리즘 포착률" in f for f in rep["findings"])


def test_mixed_n_is_refused_by_the_summaries(worlds, monkeypatch, tmp_path):
    w = worlds[5]["w"]
    out = tmp_path / "eval"
    shutil.copytree(w["out"], out)
    plan = cs.read_json(out / ev.PLAN_JSON)
    plan["policies"] = [p for p in plan["policies"] if not (p["algo"] == "dqn" and p["train_seed"] > 3)]
    (out / ev.PLAN_JSON).unlink()
    (out / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    monkeypatch.setattr(rc, "_check_reports", lambda *a, **k: ("PASS", "PASS"))
    with pytest.raises(ValueError, match="섞인 n"):
        rc.summarize(out, k15_dir=worlds["k15"], k14_dir=worlds["k14"], reps=10, overwrite=True)
    with pytest.raises(ValueError, match="섞인 n"):
        rc.markdown(dict(worlds[5]["rl"], policies=plan["policies"]))
    with pytest.raises(ValueError, match="섞인 n"):
        rr.summarize(w["rule"], eval_out=out, reps=10, overwrite=True)
    with pytest.raises(ValueError, match="섞인 n"):
        lc.summarize(w["lag"], eval_out=out, reps=10, overwrite=True)


# ======================================================================
# 10정책 계획 — 6정책 작업이 그대로 들어 있다
# ======================================================================
def test_ten_policy_plan_contains_the_six_policy_tasks_unchanged(worlds):
    refs = ev.gate_references(worlds["k15"], worlds["k14"])
    p6 = ev.plan_value(policies(3), refs, k15_dir=worlds["k15"], k14_dir=worlds["k14"], git_commit=None, sources={})
    p10 = ev.plan_value(policies(5), refs, k15_dir=worlds["k15"], k14_dir=worlds["k14"], git_commit=None, sources={})
    t6, t10 = {t["task_id"]: t for t in p6["tasks"]}, {t["task_id"]: t for t in p10["tasks"]}
    assert set(t6) < set(t10) and all(t10[k] == v for k, v in t6.items())
    assert len(p10["subsets"]["evaluation"]) == 100 and len(set(t10) - set(t6)) == 40
    assert all(t10[k]["train_seed"] in (4, 5) for k in set(t10) - set(t6))
    assert p10["subsets"]["gate"] == p6["subsets"]["gate"]
    assert p10["subsets"]["cpython-crosscheck"] == p6["subsets"]["cpython-crosscheck"]
    assert [x for x in p10["subsets"]["evaluation"] if x in t6] == p6["subsets"]["evaluation"]   # 순서도 같다


def _checkpoints(root: Path, n: int) -> list[Path]:
    pytest.importorskip("numpy")
    from pedca_sim.agent.menu import MENU_V2_BE_OFF
    from pedca_sim.agent.menu_dqn import MenuDQNPolicy

    cps = [bt._tabq_checkpoint(root / f"tabq_s{s}", seed=s) for s in range(1, n + 1)]
    for s in range(1, n + 1):
        d = root / f"dqn_s{s}"
        d.mkdir(parents=True, exist_ok=True)
        MenuDQNPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=-24.0,
                      seed=s).save(d / "final.npz")
        (d / "config.json").write_text(json.dumps(bt._train_config(algo="dqn", seed=s)))
        cps.append(d / "final.npz")
    return cps


def test_create_plan_dry_run_with_ten_synthetic_checkpoints(worlds, tmp_path):
    cps = _checkpoints(tmp_path / "cp", 5)
    six = [c for c in cps if int(c.parent.name[-1]) <= 3]
    p10 = ev.create_plan(tmp_path / "o10", cps, k15_dir=worlds["k15"], k14_dir=worlds["k14"], dry_run=True)
    p6 = ev.create_plan(tmp_path / "o6", six, k15_dir=worlds["k15"], k14_dir=worlds["k14"], dry_run=True)
    assert sorted(p["name"] for p in p10["policies"]) == sorted(f"{a}-s{s}" for a in ("TabQ", "DQN") for s in range(1, 6))
    t6, t10 = {t["task_id"]: t for t in p6["tasks"]}, {t["task_id"]: t for t in p10["tasks"]}
    assert all(t10[k] == v for k, v in t6.items()) and len(t10) - len(t6) == 40
    e6 = {p["name"]: p for p in p6["policies"]}
    assert all(p == e6[p["name"]] for p in p10["policies"] if p["name"] in e6)          # 같은 체크포인트 → 같은 정책 항목
    assert rc.train_seed_count(p10) == 5 and not (tmp_path / "o10").exists()


def test_tr_ten_policy_plan_contains_the_six_policy_tasks_unchanged(tmp_path):
    tet = importlib.import_module("test_eval_tr38838")
    from experiments import eval_menu_rl_s3_tr as et

    pols = {n: tet.fake_policies(n) for n in (3, 5)}
    plans = {n: tet.fake_plan(policies=pols[n]) for n in (3, 5)}
    t6, t10 = ({t["task_id"]: t for t in plans[n]["tasks"]} for n in (3, 5))
    assert set(t6) < set(t10) and all(t10[k] == v for k, v in t6.items()) and len(t10) - len(t6) == 40
    assert plans[5]["subsets"]["gate"] == plans[3]["subsets"]["gate"] and plans[5]["subsets"]["rule"] == plans[3]["subsets"]["rule"]
    assert plans[5]["subsets"]["cpython-crosscheck"] == plans[3]["subsets"]["cpython-crosscheck"]
    (tmp_path / "plan.json").write_bytes(cs.canonical(plans[5]))
    assert et.load_plan(tmp_path / "plan.json") == plans[5]                                 # 러너의 계획 읽기가 10정책을 받는다


# ======================================================================
# compare_eval_records — 옛 폴더 ↔ 새 폴더 공통 작업
# ======================================================================
def test_canonical_is_the_runner_rule():
    v = dict(b=[1.5, None, "가"], a={"z": 1, "y": 2.0})
    assert cer.canonical(v) == cs.canonical(v)


def test_compare_old_six_with_new_ten(worlds, tmp_path):
    old, new = worlds[3]["w"]["out"], worlds[5]["w"]["out"]
    rep = cer.compare(old, new)
    assert rep["status"] == "PASS", rep["findings"]
    assert rep["compared"] == 62 and rep["counts"] == {"identical": 62} and rep["new_only_tasks"] == 40
    assert cer.compare(old, new, subset="evaluation")["compared"] == 60
    assert cer.main(["--old", str(old), "--new", str(new), "--report", str(tmp_path / "r.json")]) == 0
    assert cs.read_json(tmp_path / "r.json")["status"] == "PASS"
    with pytest.raises(ValueError, match="묶음"):
        cer.compare(old, new, subset="nope")


def _copy(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)
    return dst


def test_compare_detects_differences(worlds, tmp_path):
    old = worlds[3]["w"]["out"]
    tid = "eval-TabQ-s2-S3a-s21"
    # ① 결과가 다르다(SHA는 다시 맞춘다)
    new = _copy(worlds[5]["w"]["out"], tmp_path / "a")
    p = new / "tasks" / f"{tid}.json"
    rec = cs.read_json(p)
    rec["result"]["phases"][1]["worst_vo_p95_us"] += 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    p.unlink()
    p.write_bytes(cs.canonical(rec))
    rep = cer.compare(old, new)
    assert rep["status"] == "FAIL" and rep["counts"]["differs"] == 1 and any("결과가 다르다" in f for f in rep["findings"])
    assert cer.main(["--old", str(old), "--new", str(new)]) == 1
    # ② 기록의 result_sha가 결과와 맞지 않는다
    new = _copy(worlds[5]["w"]["out"], tmp_path / "b")
    p = new / "tasks" / f"{tid}.json"
    rec = cs.read_json(p)
    rec["result"]["fingerprint"] = "0" * 64
    p.unlink()
    p.write_bytes(cs.canonical(rec))
    assert any("result_sha" in f for f in cer.compare(old, new)["findings"])
    # ③ 기록이 없다
    new = _copy(worlds[5]["w"]["out"], tmp_path / "c")
    (new / "tasks" / f"{tid}.json").unlink()
    assert any("기록 없음" in f for f in cer.compare(old, new)["findings"])
    # ④ 원표본 내용이 다르다(파일 SHA는 기록에 맞춘다)
    new = _copy(worlds[5]["w"]["out"], tmp_path / "d")
    p = new / "tasks" / f"{tid}.json"
    rec = cs.read_json(p)
    sp = new / rec["samples"]["path"]
    samples = cs.read_gzip_json(sp)
    samples["windows"][1]["1"] = [x + 1 for x in samples["windows"][1]["1"]]
    sp.unlink()
    sp.write_bytes(cs.gzip_json_bytes(samples))
    rec["samples"]["sha256"] = cs.file_sha(sp)
    p.unlink()
    p.write_bytes(cs.canonical(rec))
    assert any("원표본 내용" in f for f in cer.compare(old, new)["findings"])
    # ⑤ 새 계획에 옛 작업이 없다 / 작업 정의가 다르다
    new = _copy(worlds[5]["w"]["out"], tmp_path / "e")
    plan = cs.read_json(new / ev.PLAN_JSON)
    plan["tasks"] = [t for t in plan["tasks"] if t["task_id"] != tid]
    t2 = next(t for t in plan["tasks"] if t["task_id"] == "eval-DQN-s1-S3b-s19")
    t2["seed"] = 18
    (new / ev.PLAN_JSON).unlink()
    (new / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    rep = cer.compare(old, new)
    assert rep["counts"].get("missing-in-new-plan") == 1 and rep["counts"].get("task-differs") == 1
    # ⑥ 옛 폴더와 새 폴더가 바뀌어도 공통 작업은 같고, 새 폴더의 seed 4·5 작업은 옛 계획에 없어 FAIL
    rep = cer.compare(worlds[5]["w"]["out"], old)
    assert rep["status"] == "FAIL" and rep["counts"]["missing-in-new-plan"] == 40 and rep["counts"]["identical"] == 62


def test_records_of_seed_4_and_5_are_new_tasks_only(worlds):
    rep = cer.compare(worlds[3]["w"]["out"], worlds[5]["w"]["out"])
    assert all(("-s4-" in t or "-s5-" in t) for t in rep["new_only_task_ids"])
    plan5 = copy.deepcopy(worlds[5]["w"]["plan"])
    assert sorted({t["train_seed"] for t in plan5["tasks"] if t["task_id"] in rep["new_only_task_ids"]}) == [4, 5]
