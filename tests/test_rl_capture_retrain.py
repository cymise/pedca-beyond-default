"""결정 168 (마) 1단계 재학습 평가 — `experiments/rl_capture_followup.py`의 `plan-retrain`·`summarize-retrain` 시험
(PREREG-rl-capture-followup-2026-11-26 §3 "1단계").

- 학습 폴더 확인: 80라운드 완료(곡선·`final.npz` = `round_080.npz`·검증 행), config 차이는 `huber_delta`(1e9)·`tick_accel`(true)와 실행 기록 키
  (`git_head`·`worker_python`·`workers`)만 — 그 밖의 차이·값이 틀린 바뀐 키·불리언과 수의 혼동은 거부.
- 계획: 정책 = 재학습 `final.npz` 10개 + 관문용 6-2 DQN s1(6-3과 같은 스냅샷), 작업 = 관문 2 + (ⅰ) 100 + (ⅱ) 100, seed·시나리오.
- 요약: 주 가설(seed 40–49 S3a VO12 포착률, 정책 t)·짝 차이(재학습 − 6-2, 40–49는 (나) (c), 19–23은 6-3)·6.0 s 항목 무리·저밀도 OFF 비율·
  검증 곡선 출렁임을 손 계산과 맞댄다. 관문이 다르면 본 실행이 배정되지 않는다.
- (라)·(나) 계획 바이트는 이 확장 전(4018d62)과 같다(모듈 SHA `followup_source_sha`만 다르다).
- 시뮬레이션은 넣지 않는다(합성 기록). git 밖 결과 자료는 쓰지 않는다.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from statistics import mean, median

import pytest

import test_eval_menu_rl_s3 as bt
from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import rl_capture as rc
from experiments import rl_capture_followup as fu
from test_rl_capture_followup import (  # noqa: F401 — world는 pytest 고정물
    _executor, _gate_copy, _run_mech, _sel_plan, _weights, _wobble, mech_measure, mech_value, rl_value, sel_measure, world)

LABELS = rc.phase_labels("S3a")


# ======================================================================
# 학습 폴더 확인 — config 차이·80라운드 완료 (체크포인트를 읽지 않는다)
# ======================================================================
def _ref_cfg(seed=7, **over):
    return bt._train_config(algo="dqn", seed=seed, worker_python="/home/x/pypy3", workers=10,
                            validation=dict(episode_us=18_000_000, seeds=list(fu.VALIDATION_SEEDS),
                                            scenarios=list(fu.VALIDATION_SCENARIOS)), **over)


def _new_cfg(ref, **over):
    cfg = json.loads(json.dumps(ref))
    cfg.update(huber_delta=1e9, tick_accel=True, git_head="9e28130", worker_python="/opt/homebrew/bin/pypy3")
    cfg.update(over)
    return cfg


def test_config_check_allows_only_the_prereg_change_and_runtime_keys():
    ref = _ref_cfg()
    got = fu.check_retrain_config(_new_cfg(ref, workers=6), ref)
    assert [d["key"] for d in got["changed"]] == ["huber_delta", "tick_accel"]
    assert [d["key"] for d in got["runtime"]] == ["git_head", "worker_python", "workers"]
    assert got["changed"][0]["ref_present"] is False and got["changed"][0]["new"] == 1e9
    # 6-2 쪽에 기본값을 손으로 적어도(κ 1.0, 틱 끔) 같은 뜻
    fu.check_retrain_config(_new_cfg(ref), dict(ref, huber_delta=1.0, tick_accel=False))
    # JSON 정수 1000000000도 1e9와 같다
    fu.check_retrain_config(_new_cfg(ref, huber_delta=1_000_000_000), ref)


@pytest.mark.parametrize("new_over,ref_over,match", [
    (dict(huber_delta=None), {}, "huber_delta: 재학습 config"),
    (dict(huber_delta=1.0), {}, "huber_delta"),
    (dict(huber_delta=2e9), {}, "huber_delta: 재학습 값"),
    (dict(tick_accel=1), {}, "tick_accel: 재학습 값"),        # 불리언 자리의 정수는 받지 않는다
    (dict(tick_accel=False), {}, "tick_accel"),
    ({}, dict(huber_delta=2.0), "huber_delta: 6-2 값"),
    ({}, dict(huber_delta=True), "huber_delta: 6-2 값"),       # True == 1.0 혼동 방지
    ({}, dict(tick_accel=True), "tick_accel"),
    (dict(policy=dict(gamma=0.9, q_init=-24.0, hidden=[32, 32], lr=0.002)), dict(policy=dict(gamma=0.9, q_init=-24.0, hidden=[32, 32], lr=0.001)), "policy.lr"),
    (dict(seed_extra=1), {}, "seed_extra"),                     # 한쪽에만 있는 키
    (dict(menu_name="v3-be-off"), {}, "menu_name"),
])
def test_config_check_refuses_other_differences(new_over, ref_over, match):
    ref = _ref_cfg(**ref_over)
    new = _new_cfg(_ref_cfg(), **new_over)
    if new_over.get("huber_delta", 0) is None:
        new.pop("huber_delta")
    with pytest.raises(ValueError, match=match):
        fu.check_retrain_config(new, ref)


def _validation_csv(path: Path, fn=lambda rnd, sc, seed, k: 16000.0 + 100 * k + seed, drop=()):
    buf = io.StringIO()
    cols = ["round", "scenario", "seed", "decisions", "mean_reward", "phase1_worst_p95_us", "phase2_worst_p95_us",
            "phase3_worst_p95_us"]
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for rnd in range(5, 81, 5):
        for sc in fu.VALIDATION_SCENARIOS:
            for seed in fu.VALIDATION_SEEDS:
                if (rnd, sc, seed) in drop:
                    continue
                w.writerow(dict(round=rnd, scenario=sc, seed=seed, decisions=34, mean_reward=-2.0,
                                **{f"phase{k}_worst_p95_us": repr(float(fn(rnd, sc, seed, k))) for k in (1, 2, 3)}))
    path.write_text(buf.getvalue(), encoding="utf-8")


def _fake_run(d: Path, ref_cfg_path: Path, *, last_round=80, weights=b"final", r80=None, val_drop=(), **cfg_over):
    d.mkdir(parents=True, exist_ok=True)
    (d / "checkpoints").mkdir(exist_ok=True)
    ref = json.loads(ref_cfg_path.read_text())
    (d / "config.json").write_text(json.dumps(_new_cfg(ref, **cfg_over)))
    (d / "curve.csv").write_text("round\n" + "".join(f"{r}\n" for r in range(1, last_round + 1)))
    (d / "final.npz").write_bytes(weights)
    (d / "checkpoints" / "round_080.npz").write_bytes(weights if r80 is None else r80)
    _validation_csv(d / "validation.csv", drop=val_drop)
    return d


@pytest.fixture()
def ref_cfg_path(tmp_path):
    p = tmp_path / "6-2" / "main_dqn_s7" / "config.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(_ref_cfg()))
    return p


def test_check_retrain_run_accepts_complete_run(tmp_path, ref_cfg_path):
    d = _fake_run(tmp_path / "r" / "main_dqn_s7", ref_cfg_path)
    info = fu.check_retrain_run(d, ref_cfg_path, 7)
    assert info["curve_last_round"] == 80 and info["final_sha256"] == info["round_checkpoint_sha256"]
    assert info["validation_sha256"] == cs.file_sha(d / "validation.csv")
    assert info["config_sha256"] == cs.file_sha(d / "config.json")
    assert [x["key"] for x in info["config_diff"]["changed"]] == ["huber_delta", "tick_accel"]


@pytest.mark.parametrize("kw,match", [
    (dict(last_round=79), "끝나지 않았다"),
    (dict(r80=b"other"), "final.npz ≠ round_080"),
    (dict(val_drop={(55, "S3b", 26)}), "라운드 55"),
    (dict(rounds_requested=60), "rounds_requested"),
    (dict(seed=8), "seed"),
    (dict(huber_delta=1.0), "huber_delta"),
])
def test_check_retrain_run_refuses_incomplete_or_other(tmp_path, ref_cfg_path, kw, match):
    d = _fake_run(tmp_path / "r" / "main_dqn_s7", ref_cfg_path, **kw)
    with pytest.raises(ValueError, match=match):
        fu.check_retrain_run(d, ref_cfg_path, 7)


def test_check_retrain_run_refuses_missing_files(tmp_path, ref_cfg_path):
    with pytest.raises(ValueError, match="config.json"):
        fu.check_retrain_run(tmp_path / "nothing", ref_cfg_path, 7)
    d = _fake_run(tmp_path / "r" / "main_dqn_s7", ref_cfg_path)
    (d / "final.npz").unlink()  # 학습 중(마지막 정책을 아직 쓰지 않음)
    with pytest.raises(ValueError, match="final.npz"):
        fu.check_retrain_run(d, ref_cfg_path, 7)


# ======================================================================
# 계획 — 실제 DQN 체크포인트(작은 것) 10 + 10
# ======================================================================
def _dqn_save(path: Path, seed: int, q_init: float):
    from pedca_sim.agent.menu import MENU_V2_BE_OFF
    from pedca_sim.agent.menu_dqn import MenuDQNPolicy

    path.parent.mkdir(parents=True, exist_ok=True)
    MenuDQNPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", use_active_sta=True, q_init=q_init,
                  seed=seed).save(path)


@pytest.fixture()
def dqn_world(tmp_path, monkeypatch):
    """6-2 DQN 10회(마지막 정책) + 그 6-3 계획(정책 목록·관문 기준 작업 id만) + 재학습 10회(다른 가중치, config는 규칙대로)."""
    pytest.importorskip("numpy")
    root62, root69 = tmp_path / "6-2", tmp_path / "6-9"
    policies = []
    for j in fu.RETRAIN_SEEDS:
        d = root62 / f"main_dqn_s{j}"
        _dqn_save(d / "final.npz", j, -24.0)
        (d / "config.json").write_text(json.dumps(_ref_cfg(seed=j)))
        (d / "curve.csv").write_text("round\n80\n")
        _validation_csv(d / "validation.csv", fn=lambda rnd, sc, seed, k: 17000.0 + 50 * k + rnd)
        entry, _ = ev.policy_entry(d / "final.npz")
        policies.append(entry)
        r = root69 / f"main_dqn_s{j}"
        _dqn_save(r / "final.npz", j, -20.0)
        (r / "checkpoints").mkdir()
        shutil.copyfile(r / "final.npz", r / "checkpoints" / "round_080.npz")
        (r / "config.json").write_text(json.dumps(_new_cfg(_ref_cfg(seed=j))))
        (r / "curve.csv").write_text("round\n79\n80\n")
        _validation_csv(r / "validation.csv")
    tasks = [ev._task(f"eval-DQN-s1-{sc}-s19", "evaluation", "rl", "DQN-s1", sc, 19, algo="dqn", train_seed=1)
             for sc in ev.SCENARIOS]
    eplan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, policies=policies, tasks=tasks,
                 baselines=dict(k15=str(tmp_path / "k15"), k14=str(tmp_path / "k14")))
    eval_dir = tmp_path / "6-3"
    cs.immutable_json(eval_dir / ev.PLAN_JSON, eplan)
    monkeypatch.setattr(fu, "_rl500_ref", lambda plan, out, tid: dict(mode="rl500", task_id=tid, path=f"{out}/{tid}"))
    monkeypatch.setattr(fu, "tick_flags_check", lambda tasks: dict(flags=list(fu.TICK_FLAGS), all_off=True, checked={}))
    return dict(root62=root62, root69=root69, eplan=eplan, eval_dir=eval_dir, tmp=tmp_path)


def test_retrain_plan_policies_and_tasks(dqn_world):
    w = dqn_world
    plan = fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True)
    roles = [(p["name"], p["role"]) for p in plan["policies"]]
    assert roles[:2] == [("DQN-nohuber-s1", "retrained"), ("DQN-s1", "gate-6-2")]
    assert sorted(n for n, r in roles if r == "retrained") == sorted(f"DQN-nohuber-s{j}" for j in range(1, 11))
    by = {p["name"]: p for p in plan["policies"]}
    six = {p["name"]: p for p in w["eplan"]["policies"]}
    assert by["DQN-s1"]["snapshot_sha256"] == six["DQN-s1"]["snapshot_sha256"]  # 관문 = 6-3과 같은 정책
    assert by["DQN-nohuber-s4"]["pair"] == "DQN-s4" and by["DQN-nohuber-s4"]["checkpoint"].endswith("6-9/main_dqn_s4/final.npz")
    assert by["DQN-nohuber-s4"]["pair_snapshot_sha256"] == six["DQN-s4"]["snapshot_sha256"] != by["DQN-nohuber-s4"]["snapshot_sha256"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    assert len(tasks) == len(plan["tasks"]) == 202
    sub = plan["subsets"]
    assert sub["gate"] == ["gate-DQN-s1-S3a-s19", "gate-DQN-s1-S3b-s19"]
    assert len(sub["retrain-link"]) == 100 and len(sub["retrain-new"]) == 100 and sub["main"] == sub["retrain-link"] + sub["retrain-new"]
    link = [tasks[t] for t in sub["retrain-link"]]
    new = [tasks[t] for t in sub["retrain-new"]]
    assert {(t["scenario"], t["seed"]) for t in link} == {(sc, s) for sc in ("S3a", "S3b") for s in range(19, 24)}
    assert {(t["scenario"], t["seed"]) for t in new} == {("S3a", s) for s in range(40, 50)}
    assert {t["policy"] for t in link + new} == {f"DQN-nohuber-s{j}" for j in range(1, 11)}
    assert all(t["round"] == 80 and t["algo"] == "dqn" for t in link + new)
    assert tasks["gate-DQN-s1-S3b-s19"]["gate_references"][0]["task_id"] == "eval-DQN-s1-S3b-s19"
    assert [r["seed"] for r in plan["runs"]] == list(range(1, 11))
    assert {d["key"] for r in plan["runs"] for d in r["config_diff"]["runtime"]} == {"git_head", "worker_python"}
    assert plan["design"]["decisions"] == ["166", "168"] and plan["plan_kind"] == fu.PLAN_KIND_RETRAIN
    on = fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True,
                                tick_accel=True)
    assert all(t[fu.TICK_ACCEL_KEY] is True for t in on["tasks"]) and not any(fu.TICK_ACCEL_KEY in t for t in plan["tasks"])
    txt = fu.plan_text(plan)
    assert "작업 202개 (관문 2, 본 200)" in txt and "DQN-nohuber-s1 ↔ DQN-s1: 80라운드 완료" in txt and "huber_delta None→1000000000.0" in txt


def test_retrain_plan_refuses_unfinished_run(dqn_world):
    w = dqn_world
    (w["root69"] / "main_dqn_s10" / "curve.csv").write_text("round\n41\n")  # 학습 중
    with pytest.raises(ValueError, match="끝나지 않았다"):
        fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True)
    shutil.rmtree(w["root69"] / "main_dqn_s10")
    with pytest.raises(ValueError, match="config.json"):
        fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True)


def test_retrain_plan_refuses_6_2_as_train_root_and_overlapping_out(dqn_world):
    """6-2 폴더를 재학습 폴더로 잘못 주면(같은 config) 거부, 출력 폴더가 읽기만 하는 폴더 안이면 거부."""
    w = dqn_world
    for j in fu.RETRAIN_SEEDS:  # 6-2에 round_080 = final을 만들어 config 확인까지 가게 한다
        d = w["root62"] / f"main_dqn_s{j}"
        (d / "checkpoints").mkdir(exist_ok=True)
        shutil.copyfile(d / "final.npz", d / "checkpoints" / "round_080.npz")
    with pytest.raises(ValueError):
        fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root62"], dry_run=True)
    with pytest.raises(ValueError, match="겹친다"):
        fu.create_retrain_plan(w["root69"] / "eval", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True)


def test_retrain_plan_refuses_config_beyond_prereg_and_wrong_seed_set(dqn_world):
    w = dqn_world
    p = w["root69"] / "main_dqn_s3" / "config.json"
    cfg = json.loads(p.read_text())
    p.write_text(json.dumps(dict(cfg, dqn_steps=400)))
    with pytest.raises(ValueError, match="dqn_steps"):
        fu.create_retrain_plan(w["tmp"] / "out", eval_dir=w["eval_dir"], train_root=w["root69"], dry_run=True)
    p.write_text(json.dumps(cfg))
    eplan = dict(w["eplan"], policies=[x for x in w["eplan"]["policies"] if x["train_seed"] != 10])
    with pytest.raises(ValueError, match="학습 seed"):
        fu.retrain_policies(eplan, w["root69"])


# ======================================================================
# 작은 순수 함수
# ======================================================================
def test_item_families():
    assert [fu.item_family(n) for n in ("M6", "M6-be5", "M3", "M3-be5")] == ["weak"] * 4
    assert [fu.item_family(n) for n in ("M1", "M1-be5", "M4", "M4-be5", "OFF")] == ["robust"] * 5
    assert [fu.item_family(n) for n in ("M7", "M7-be5", "M8", "M8-be5")] == ["other"] * 4
    assert fu.item_family("M2") == "unclassified"


def test_fluctuation_matches_section_5_1_rules():
    vals = [19.0, 21.0, 18.0, 30.0, 25.0, 17.0, 20.0, 22.0, 19.5, 18.5, 23.0, 24.0, 20.5]
    f = fu.fluctuation(vals)
    assert f["median_us"] == median(vals) and f["min_us"] == 17.0 and f["max_us"] == 30.0
    assert f["max_abs_delta_us"] == 12.0 and f["last_us"] == 20.5
    assert f["last_rank"] == 1 + sum(1 for v in vals if v < 20.5) == 7


def test_primary_verdict_rule():
    def cell(kind, low, n=10):
        cap = None if kind != "ratio" else dict(mean=low + 30, low=low, high=low + 60, n=n, df=n - 1)
        return [dict(phase=fu.VO12_PHASE, kind=kind, ms_reason=None if kind == "ratio" else "decision 28 gate not met",
                     blocks=dict(retrained=dict(capture=cap)))]
    assert fu.primary_verdict(cell("ratio", 0.5))["holds"] is True
    v = fu.primary_verdict(cell("ratio", 0.0))
    assert v["holds"] is False and "확인하지 못했다" in v["text"]
    assert fu.primary_verdict(cell("ratio", -3.0))["holds"] is False
    assert fu.primary_verdict(cell("ms", 5.0))["holds"] is None
    assert fu.primary_verdict(cell("ratio", 1.0, n=3))["n_matches_prereg"] is False


# ======================================================================
# 끝에서 끝 — 합성 6-3·(라)·(나)·(마)
# ======================================================================
ENTRY = {1: "M6-be5", 2: "M7", 3: "M1-be5"}


def retr_value(train_seed: int, k: int, seed: int) -> float:
    """합성 재학습 값 — 6-3 합성 DQN(P1*·P2 사이 0.4) 근처, VO12는 P2 쪽으로 학습 seed마다 다르게."""
    p1, p2 = bt.DESIGN[("beguard", "S3a")]
    base = (p1[k] + p2[k]) / 2 + 7 * train_seed + _wobble(f"r{train_seed}", seed)
    if k == 1:
        base -= 2500 + 300 * train_seed
    return float(base)


def retrain_measure(task, plan, plan_dir, *, gate_shift=0.0):
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    if task["group"] == "gate":
        return _gate_copy(task, shift=gate_shift)
    fake = dict(task, seed=19 + task["seed"] % 5, algo="dqn")
    result, samples, timing = bt.fake_measure(fake, plan, plan_dir)
    result = json.loads(json.dumps(result))
    for k, p in enumerate(result["phases"]):
        if task["scenario"] == "S3a":
            p["worst_vo_p95_us"] = retr_value(task["train_seed"], k, task["seed"])
        else:
            p["worst_vo_p95_us"] += 100.0 * task["train_seed"]
        p["be_success_bytes"]["total"] += 1000 * task["train_seed"]
    rows = result["decisions"]
    for r in rows:
        if r["start_us"] == fu.ENTRY_DECISION_US:
            it = menu.items[menu.index_of(ENTRY[task["train_seed"]])]
            r.update(index=menu.index_of(it.name), item=it.name, label=it.label, off=bool(it.is_off), be_aifsn=it.be_aifsn)
    result["decision_summary"] = ev.decision_summary(rows, rc.phase_labels(task["scenario"]), menu.names)
    result["task"] = task
    return result, samples, timing


def _retrain_plan(w, tmp: Path):
    eplan = w["plan"]
    six = {p["train_seed"]: p for p in eplan["policies"] if p["algo"] == "dqn"}
    entries, runs = [], []
    for j in (1, 2, 3):
        p = six[j]
        name = fu.RETRAIN_NAME.format(seed=j)
        entries.append(dict(p, name=name, role="retrained", round=80, pair=p["name"], pair_snapshot_sha256=p["snapshot_sha256"],
                            snapshot_file=f"policies/{name}.json"))
        vr, v62 = tmp / f"r{j}" / "validation.csv", tmp / f"s{j}" / "validation.csv"
        vr.parent.mkdir(parents=True)
        v62.parent.mkdir(parents=True)
        _validation_csv(vr, fn=lambda rnd, sc, seed, k, j=j: 16000.0 + 100 * k + (rnd % 15) * 10 * j + seed)
        _validation_csv(v62, fn=lambda rnd, sc, seed, k, j=j: 17000.0 + 100 * k + (rnd % 20) * 50 * j + seed)
        runs.append(dict(seed=j, policy=name, pair=p["name"], validation_csv=str(vr), validation_sha256=cs.file_sha(vr),
                         ref_config=str(v62.parent / "config.json"), config_diff=dict(changed=[], runtime=[])))
        if j == 1:
            entries.append(dict(p, role="gate-6-2", round=80))
    tasks = fu.enumerate_retrain_tasks(entries, eplan, w["out"])
    groups = {g: [t["task_id"] for t in tasks if t["group"] == g] for g in fu.RETRAIN_SUBSETS}
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=fu.PLAN_KIND_RETRAIN, followup=fu.FOLLOWUP,
                git_commit=None, source_sha=ev.source_hashes(), design={}, baselines=dict(eplan["baselines"]),
                linked=dict(eval_dir=ev.rel(w["out"]), eval_plan_sha=ev.plan_sha(eplan), train_root=str(tmp)),
                tick_acceleration=dict(all_off=True), runs=runs, policies=entries, tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         "main": [x for g in fu.RETRAIN_SUBSETS for x in groups[g]], **groups, "cpython-crosscheck": []})
    w["ret"] = tmp / "ret"
    fu.write_plan(w["ret"], json.loads(cs.canonical(plan)))
    return plan


def _all_parts(w, tmp_path, *, gate_shift=0.0):
    code, _, mp = _run_mech(w)
    assert code == 0
    fu.run(mp, w["mech"], subset="main", runner=_executor(mp, w["mech"], mech_measure))
    _sel_plan(w, _weights(tmp_path / "w"))
    sp = w["sel"] / ev.PLAN_JSON
    fu.run(sp, w["sel"], subset="gate", runner=_executor(sp, w["sel"], sel_measure))
    assert fu.compat(sp, w["sel"])[0] == 0
    fu.run(sp, w["sel"], subset="main", runner=_executor(sp, w["sel"], sel_measure))
    _retrain_plan(w, tmp_path / "rt")
    rp = w["ret"] / ev.PLAN_JSON

    def measure(task, plan, plan_dir):
        return retrain_measure(task, plan, plan_dir, gate_shift=gate_shift)

    fu.run(rp, w["ret"], subset="gate", runner=_executor(rp, w["ret"], measure))
    code, rep = fu.compat(rp, w["ret"])
    return code, rep, rp, measure


def test_retrain_gate_mismatch_blocks_main(world, tmp_path):
    code, rep, rp, measure = _all_parts(world, tmp_path, gate_shift=1.0)
    assert code == 1 and rep["status"] == "FAIL" and rep["weights_check"] is None
    assert {c["task_id"] for c in rep["comparisons"]} == {"gate-DQN-s1-S3a-s19", "gate-DQN-s1-S3b-s19"}
    with pytest.raises(ValueError, match="관문"):
        fu.run(rp, world["ret"], subset="main", runner=_executor(rp, world["ret"], measure))


def test_retrain_summary_by_hand(world, tmp_path):
    code, rep, rp, measure = _all_parts(world, tmp_path)
    assert code == 0, rep
    assert all(r["identical_except_task_policy"] for c in rep["comparisons"] for r in c["references"])
    fu.run(rp, world["ret"], subset="main", runner=_executor(rp, world["ret"], measure))
    assert fu.main(["summarize-retrain", "--out", str(world["ret"]), "--mechanism", str(world["mech"]), "--selected",
                    str(world["sel"]), "--bootstrap-reps", "40"]) == 0
    s = cs.read_json(world["ret"] / "summary" / "summary.json")
    md = (world["ret"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "결정 168" in s["header"] and "바뀌지 않는다" in s["header"] and s["header"] in md
    assert "주 가설 판정:" in md
    # 주 가설: seed 40–49 S3a VO12 포착률(평균끼리의 비) — 정책별 → 정책 t(자유도 n − 1 = 2)
    p1 = [mech_value("P1star", 1, e) for e in fu.NEW_SEEDS]
    p2 = [mech_value("M6-d0", 1, e) for e in fu.NEW_SEEDS]
    den = mean(a - b for a, b in zip(p1, p2))
    caps = [100 * mean(a - retr_value(j, 1, e) for a, e in zip(p1, fu.NEW_SEEDS)) / den for j in (1, 2, 3)]
    pv = s["primary"]
    assert pv["capture"]["mean"] == pytest.approx(mean(caps)) and pv["capture"]["df"] == 2
    assert pv["capture"]["low"] == pytest.approx(rc.t_interval(caps, 2)["low"])
    assert pv["holds"] is (rc.t_interval(caps, 2)["low"] > 0) and pv["n_matches_prereg"] is False
    # 6-2 마지막 블록 = (나) (c) 기록의 같은 계산(같은 부트스트랩 열쇠)
    vo12 = {c["phase"]: c for c in s["new"]["capture"]}[fu.VO12_PHASE]
    capl = [100 * mean(a - rl_value(f"DQN-s{j}", "dqn", j, 1, e) for a, e in zip(p1, fu.NEW_SEEDS)) / den for j in (1, 2, 3)]
    assert vo12["blocks"]["last"]["capture"]["mean"] == pytest.approx(mean(capl))
    assert vo12["blocks"]["last"]["bootstrap_key"] == "166|last|S3a|p2-vo12-be12|dqn"
    # 짝 차이(재학습 − 6-2), 학습 seed별
    d = vo12["retrained_minus_last"]
    want = [mean(retr_value(j, 1, e) - rl_value(f"DQN-s{j}", "dqn", j, 1, e) for e in fu.NEW_SEEDS) for j in (1, 2, 3)]
    assert [d["L_us"]["by_seed"][str(j)] for j in (1, 2, 3)] == pytest.approx(want)
    assert d["L_us"]["mean"]["mean"] == pytest.approx(mean(want))
    assert d["capture_pct"]["mean"]["mean"] == pytest.approx(mean(c - e for c, e in zip(caps, capl)))
    # 저밀도 구간도 같은 꼴(포착률·L)
    low = {c["phase"]: c for c in s["new"]["capture"]}[LABELS[0]]
    assert low["retrained_minus_last"]["L_us"]["by_seed"]["2"] == pytest.approx(
        mean(retr_value(2, 0, e) - rl_value("DQN-s2", "dqn", 2, 0, e) for e in fu.NEW_SEEDS))
    # BE P0 대비 % — 재학습은 학습 seed마다 +1000 j 바이트(합성), 짝 차이 = 백분율 차이
    be = {c["phase"]: c for c in s["new"]["be_cost"]}["whole"]
    assert set(be["retrained_minus_last_pct"]["by_seed"]) == {"1", "2", "3"}
    # seed 19–23: 6-3 DQN과 짝(6-3 합성 값 = bt._rl_value)
    pc = {(c["scenario"], c["phase"]): c for c in s["link"]["retrained_minus_last"]["capture"]}

    def six3(j, k, e):  # 6-3 합성 DQN 값(`_phase_rows`가 seed 흔들림을 한 번 더 더한다)
        return bt._rl_value(dict(scenario="S3a", algo="dqn", train_seed=j, seed=e), k) + bt.WOBBLE[e]

    lw = [mean(retr_value(j, 1, e) - six3(j, 1, e) for e in fu.LINK_SEEDS) for j in (1, 2, 3)]
    assert [pc[("S3a", fu.VO12_PHASE)]["L_us"]["by_seed"][str(j)] for j in (1, 2, 3)] == pytest.approx(lw)
    s3b = pc[("S3b", rc.phase_labels("S3b")[0])]
    assert s3b["L_us"]["mean"]["mean"] == pytest.approx(mean(100.0 * j for j in (1, 2, 3)))
    assert s3b["rl_minus_p2"]["retrained"]["mean"] - s3b["rl_minus_p2"]["last"]["mean"] == pytest.approx(200.0)
    # (ⅰ) 6-3 쪽 표 = rl_capture 요약 함수 그대로(6-3 DQN 정책만)
    six = [c for c in s["link"]["six_three"]["capture"] if c["variant"] == "beguard" and c["scenario"] == "S3a"]
    assert six[1]["algos"]["dqn"]["policies"]["DQN-s2"]["rl_us"] == [six3(2, 1, e) for e in fu.LINK_SEEDS]
    assert set(six[1]["algos"]) == {"dqn"}
    # 행동: 6.0 s 항목 — 재학습 s1 M6-be5(약함), s2 M7(그 밖), s3 M1-be5(덜 다침); 6-2 합성은 OFF·M4(덜 다침)
    a = s["actions"]["new"]["retrained"]["all"]
    assert a["entry_families"] == dict(weak=10, robust=10, other=10, unclassified=0)
    assert a["entry_items"] == {"M1-be5": 10, "M6-be5": 10, "M7": 10}
    assert s["actions"]["new"]["last"]["all"]["entry_families"]["robust"] == 30
    assert s["actions"]["link"]["retrained"]["runs"] == 15
    # 저밀도 OFF 비율 = 기록의 결정 행에서 직접 센 것
    off = chosen = 0
    for j in (1, 2, 3):
        for e in fu.NEW_SEEDS:
            res = cs.read_json(world["ret"] / "tasks" / f"new-DQN-nohuber-s{j}-S3a-s{e}.json")["result"]
            rows = [r for r in res["decisions"] if r["phase"] in (LABELS[0], LABELS[2])]
            off += sum(1 for r in rows if r["off"])
            chosen += len(rows)
    assert a["low_off_share"] == pytest.approx(off / chosen) and a["low_chosen"] == chosen
    # 검증 곡선: 재학습 s2 S3a VO12 = 16200 + (r % 15)·20 + 평균 seed(26)
    vals = [16200.0 + (r % 15) * 20 + 26 for r in range(20, 81, 5)]
    row2 = s["validation"]["rows"][1]
    assert row2["retrained"]["s3a_vo12"]["max_abs_delta_us"] == pytest.approx(max(abs(b - a) for a, b in zip(vals, vals[1:])))
    assert row2["retrained"]["s3a_vo12"]["median_us"] == pytest.approx(median(vals))
    assert row2["six_two"] is not None and s["validation"]["summary"]["six_two"]["n"] == 3
    # 다시 돌려도 같은 요약(결정적), 다른 (라) 계획이면 거부
    assert fu.summarize_retrain(world["ret"], mechanism=world["mech"], selected=world["sel"], reps=40) == s
    meta, values = fu.load_retrain(world["ret"])
    mm, mv = fu.load_mechanism(world["mech"])
    sm, sv = fu.load_selected_last(world["sel"])
    em, evv = fu.load_eval_dqn(world["out"])
    bad = dict(mm, plan=dict(mm["plan"], linked=dict(mm["plan"]["linked"], eval_plan_sha="0" * 64)))
    with pytest.raises(ValueError, match="다른 6-3"):
        fu.build_retrain_summary(meta, values, bad, mv, sm, sv, em, evv, reps=10)
    # 6-2 짝 스냅샷이 (나)와 다르면 거부
    sm2 = dict(sm, plan=dict(sm["plan"], policies=[dict(p, snapshot_sha256="1" * 64) if p["role"] == "last" else p
                                                   for p in sm["plan"]["policies"]]))
    with pytest.raises(ValueError, match="짝 정책"):
        fu.build_retrain_summary(meta, values, mm, mv, sm2, sv, em, evv, reps=10)


def test_entry_item_requires_one_window_at_6s():
    res = dict(phases=[dict(start_us=1_000_000), dict(start_us=6_000_000)],
               decisions=[dict(start_us=5_500_000, item="M1"), dict(start_us=6_000_000, item="M6-be5")])
    assert fu.entry_item(res) == "M6-be5"
    with pytest.raises(ValueError, match="창이 0개"):
        fu.entry_item(dict(res, decisions=res["decisions"][:1]))
    with pytest.raises(ValueError, match="둘째 구간"):
        fu.entry_item(dict(res, phases=[dict(start_us=0), dict(start_us=5_000_000)]))


# ======================================================================
# 기본 경로 그대로 — (라)·(나) 계획과 명령 표시가 이 확장 전과 같다
# ======================================================================
OLD_COMMIT = "4018d62"


def _old_module(tmp_path):
    proc = subprocess.run(["git", "show", f"{OLD_COMMIT}:experiments/rl_capture_followup.py"], cwd=str(fu.REPO),
                          capture_output=True, text=True)
    if proc.returncode != 0:
        pytest.skip(f"git 객체 {OLD_COMMIT}가 없다")
    path = tmp_path / "rl_capture_followup_old.py"
    path.write_text(proc.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("rl_capture_followup_old", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rl_capture_followup_old"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_existing_plans_and_commands_unchanged(world, tmp_path, monkeypatch):
    old = _old_module(tmp_path)
    monkeypatch.setattr(old, "tick_flags_check", fu.tick_flags_check)  # world 고정물이 새 모듈에 건 것과 같게
    for tick in (False, True):
        a = fu.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                     dry_run=True, tick_accel=tick)
        b = old.create_mechanism_plan(world["mech"], eval_dir=world["out"], lag_dir=world["lag"], require_clean=False,
                                      dry_run=True, tick_accel=tick)
        strip = lambda p: {k: v for k, v in p.items() if k != "followup_source_sha"}  # noqa: E731
        assert cs.canonical(strip(a)) == cs.canonical(strip(b))
    for kind, kw in ((fu.PLAN_KIND_MECH, dict(lag_dir="L")), (fu.PLAN_KIND_SEL, dict(checkpoint_root="C", mechanism="M"))):
        for tick in (False, True):
            assert fu.commands_text(kind, "O", eval_dir="E", tick_accel=tick, **kw) == old.commands_text(
                kind, "O", eval_dir="E", tick_accel=tick, **kw)
    assert (fu.DECISIONS, fu.CONTEXT_DECISIONS, fu.PLAN_KIND_MECH, fu.PLAN_KIND_SEL) == (
        old.DECISIONS, old.CONTEXT_DECISIONS, old.PLAN_KIND_MECH, old.PLAN_KIND_SEL)
    rows = [dict(round=str(r), scenario=sc, seed=str(e), decisions="34", mean_reward=repr(-1.0 - (r % 7) / 10))
            for r in range(5, 81, 5) for sc in fu.VALIDATION_SCENARIOS for e in fu.VALIDATION_SEEDS]
    assert fu.select_round(rows) == old.select_round(rows)
    assert fu.mechanism_design(dict(a=1)) == old.mechanism_design(dict(a=1))


def test_retrain_commands_text_flow():
    txt = fu.retrain_commands_text("O", eval_dir="E", train_root="T", mechanism="M", selected="S", tick_accel=True)
    lines = txt.splitlines()
    assert lines[0].endswith("plan-retrain --out O --eval E --train-root T --tick-accel")
    assert "--subset gate" in lines[1] and "compat --out O" in lines[2] and "--subset main" in lines[3]
    assert lines[4].endswith("summarize-retrain --out O --mechanism M --selected S")
