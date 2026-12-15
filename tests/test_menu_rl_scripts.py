"""메뉴 RL 스크립트 (작업 5) — `experiments/train_menu_rl.py`(라운드식 병렬 수집)와 `eval_menu_rl.py`(평가).

고정하는 성질:

  1. 라운드 계획 — (seed, r)만의 함수, S2 = round(N·frac)개(최소 1), S1 STA는 후보 안, seed 규칙
     (시뮬레이션 100,000 + 1,000·r + 워커 — 평가 seed와 안 겹침), 시나리오 = S1 18 s·S2 8 → 16 → 8.
  2. 작은 학습(2라운드 × 에피소드 3, 구간 0.1 s, 창 50 ms) — 결과 파일, 곡선 행, 전이 수 = 결정 수, 거부 0.
  3. 결정성 — 프로세스 1개와 2개, 한 번에 2라운드와 1라운드 + `--resume`이 같은 체크포인트·전이를 낸다.
  4. DQN 작은 학습, dry-run은 아무것도 쓰지 않는다, 덮어쓰기 보호·설정이 바뀐 resume 거부, 인자 거부.
  5. 평가 — P2 예약(그리드 밖 STA 수 규칙), 시나리오(S2·S4 넷) 구성, 정책(greedy·learn=False·pickle),
     작은 S2 평가의 표 (a)~(d)·거부 0·행동 분포 창 수·숫자 = 하네스 paired, dry-run·덮어쓰기 보호.

실행 길이는 배선 점검용으로 짧다(숫자는 의미 없음).
"""

from __future__ import annotations

import csv
import importlib.util
import pickle
import shutil
import sys
from pathlib import Path

import pytest

from pedca_sim.agent import MENU_K8, MenuQPolicy, policy_from_snapshot
from pedca_sim.agent.menu_dqn import MenuDQNPolicy
from pedca_sim.agent.menu_train import (
    SIM_SEED_BASE,
    EpisodeTask,
    collect_episode,
    rationale_mode,
    round_plan,
    scenario_for,
)
from pedca_sim.harness import DefaultPolicy, FixedParamsPolicy, ScheduledParamsPolicy, paired

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")
em = _load("eval_menu_rl")

TINY_ARGS = ["--rounds", "2", "--episodes", "3", "--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50",
             "--stas", "4,8"]


def _quiet(_msg: str) -> None:
    pass


def _config(*extra: str) -> dict:
    _, args = tm.parse_args(TINY_ARGS + list(extra))
    return tm.build_config(args)


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


_TIMING = ("episode_wall_max_s", "round_wall_s", "elapsed_s")


def _curve_without_timing(path: Path) -> list[dict]:
    return [{k: v for k, v in row.items() if k not in _TIMING} for row in _rows(path)]


# ======================================================================
# 1. 라운드 계획·시나리오
# ======================================================================
def test_round_plan_is_a_function_of_seed_and_round():
    plan = round_plan(0, 1, 8)
    assert plan == round_plan(0, 1, 8)
    assert [t.kind for t in plan] == ["S2", "S2"] + ["S1"] * 6  # round(8 × 0.25) = 2
    assert all(t.num_sta in (4, 8, 12, 16) for t in plan if t.kind == "S1")
    assert [t.sim_seed for t in plan] == [SIM_SEED_BASE + 1_000 + w for w in range(8)]
    assert len({t.explore_seed for t in plan}) == 8
    assert min(t.sim_seed for t in plan) > 5  # 평가 seed 1–5와 겹치지 않는다
    other = round_plan(0, 2, 8)
    assert [t.sim_seed for t in other] == [SIM_SEED_BASE + 2_000 + w for w in range(8)]
    assert {t.explore_seed for t in other}.isdisjoint({t.explore_seed for t in plan})
    assert round_plan(1, 1, 8) != plan  # seed가 바뀌면 탐색 seed도 바뀐다
    assert [t.kind for t in round_plan(0, 1, 8, s2_fraction=0.0)] == ["S1"] * 8
    assert [t.kind for t in round_plan(0, 1, 8, s2_fraction=1.0)] == ["S2"] * 8
    assert [t.kind for t in round_plan(0, 1, 8, s2_fraction=0.01)].count("S2") == 1  # frac > 0이면 최소 1
    assert {t.num_sta for r in range(1, 20) for t in round_plan(0, r, 8)} == {None, 4, 8, 12, 16}
    for bad in ({"episodes": 0}, {"s2_fraction": 1.5}, {"stas": ()}):
        kwargs = {"episodes": 8, **bad}
        with pytest.raises(ValueError):
            round_plan(0, 1, **kwargs)
    assert plan[0].scenario_key == "S2" and plan[2].scenario_key == f"S1-{plan[2].num_sta}"


def test_scenarios_are_s1_18s_and_s2_with_warmup():
    s1 = scenario_for(EpisodeTask(1, 0, "S1", 8, 1, 1), episode_us=18_000_000, phase_us=6_000_000,
                      window_us=1_000_000)
    s2 = scenario_for(EpisodeTask(1, 0, "S2", None, 1, 1), episode_us=18_000_000, phase_us=6_000_000,
                      window_us=1_000_000)
    assert s1.name == "S1-n8-160B-e18s-wu1" and s1.build(3).sim_time == 18_000_000
    assert s1.window_us == 1_000_000 and s1.phases[0].start_us == 1_000_000
    assert s2.name == "S2-n8-16-8-160B" and s2.build(3).sim_time == 18_000_000
    assert [p.label for p in s2.phases] == ["p1-n8", "p2-n16", "p3-n8"]
    assert rationale_mode("M3 greedy") == "greedy" and rationale_mode(None) == "" and rationale_mode("M3") == ""


def test_collect_episode_returns_one_transition_per_decision():
    task = EpisodeTask(1, 0, "S2", None, SIM_SEED_BASE + 1_000, 7)
    sc = scenario_for(task, episode_us=300_000, phase_us=100_000, window_us=50_000)
    res = collect_episode((task, sc, MenuQPolicy(seed=1).snapshot(), 0.3))
    assert res["decisions"] == 5 == len(res["transitions"]) == len(res["modes"])
    assert res["rejections"] == 0 and res["scenario"] == sc.name and res["task"] == task
    assert set(res["modes"]) <= {"explore", "greedy", "greedy-tie"}
    assert set(res["phase_worst_p95_us"]) == {"p1-n8", "p2-n16", "p3-n8"}


# ======================================================================
# 2·3. 작은 학습 — 결과 파일·결정성·resume
# ======================================================================
@pytest.fixture(scope="module")
def tiny_train(tmp_path_factory):
    out = tmp_path_factory.mktemp("menu_rl_train")
    result = tm.train(_config("--workers", "2"), out, log=_quiet)
    return out, result


def test_tiny_training_writes_the_curve_transitions_and_checkpoints(tiny_train):
    out, result = tiny_train
    for name in ("config.json", "curve.csv", "curve.md", "transitions.csv", "episodes.csv", "final.json"):
        assert (out / name).is_file(), name
    assert sorted(p.name for p in (out / "checkpoints").iterdir()) == ["round_001.json", "round_002.json"]
    assert (out / "final.json").read_bytes() == (out / "checkpoints" / "round_002.json").read_bytes()
    curve = _rows(out / "curve.csv")
    assert [int(r["round"]) for r in curve] == [1, 2]
    assert [float(r["epsilon"]) for r in curve] == pytest.approx([0.3, 0.27])
    episodes = _rows(out / "episodes.csv")
    transitions = _rows(out / "transitions.csv")
    assert len(episodes) == 6 and len(transitions) == sum(int(e["decisions"]) for e in episodes) == 30
    for row in curve:
        assert int(row["transitions"]) == 15 and int(row["rejections"]) == 0
        assert sum(int(row[f"act_{n}"]) for n in MENU_K8.names) == 15
        assert sum(int(row[f"greedy_{n}"]) for n in MENU_K8.names) == 15
    assert {t["action_name"] for t in transitions} <= set(MENU_K8.names)
    policy = MenuQPolicy.load(out / "final.json")
    assert policy.updates == 30 and policy.epsilon == pytest.approx(0.27)
    md = (out / "curve.md").read_text(encoding="utf-8")
    assert "| 라운드 | ε |" in md and md.count("\n| 1 |") == 1 and md.count("\n| 2 |") == 1
    cfg = (out / "config.json").read_text(encoding="utf-8")
    assert '"reward_weights"' in cfg and '"menu"' in cfg and result["final"] == out / "final.json"


def test_training_is_identical_across_worker_counts_and_resume(tiny_train, tmp_path):
    out, _ = tiny_train
    one = tmp_path / "one"
    tm.train(_config("--workers", "1"), one, log=_quiet)
    assert (one / "final.json").read_bytes() == (out / "final.json").read_bytes()
    assert (one / "transitions.csv").read_bytes() == (out / "transitions.csv").read_bytes()
    assert _curve_without_timing(one / "curve.csv") == _curve_without_timing(out / "curve.csv")
    resumed = tmp_path / "resumed"
    tm.train(_config("--workers", "2", "--rounds", "1"), resumed, log=_quiet)
    tm.train(_config("--workers", "3"), resumed, resume=True, log=_quiet)
    assert (resumed / "final.json").read_bytes() == (out / "final.json").read_bytes()
    assert (resumed / "transitions.csv").read_bytes() == (out / "transitions.csv").read_bytes()
    assert _curve_without_timing(resumed / "curve.csv") == _curve_without_timing(out / "curve.csv")


def test_resume_drops_half_written_rows_of_an_interrupted_round(tiny_train, tmp_path):
    """라운드 2가 끝나기 전에 끊긴 상태(곡선 행 없음, 전이 행은 일부)에서 이어 달려도 같다."""
    out, _ = tiny_train
    cut = tmp_path / "cut"
    shutil.copytree(out, cut)
    curve = _rows(cut / "curve.csv")
    with (cut / "curve.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(curve[0]))
        writer.writeheader()
        writer.writerow(curve[0])
    (cut / "final.json").unlink()
    tm.train(_config("--workers", "2"), cut, resume=True, log=_quiet)
    assert (cut / "transitions.csv").read_bytes() == (out / "transitions.csv").read_bytes()
    assert (cut / "final.json").read_bytes() == (out / "final.json").read_bytes()


# ======================================================================
# 4. DQN·dry-run·보호·인자
# ======================================================================
def test_tiny_dqn_training(tmp_path):
    result = tm.train(_config("--algo", "dqn", "--rounds", "1", "--episodes", "2", "--workers", "2",
                              "--dqn-steps", "5"), tmp_path / "dqn", log=_quiet)
    policy = MenuDQNPolicy.load(tmp_path / "dqn" / "final.npz")
    assert policy.train_steps_done == 5 and len(policy.buffer) == 10
    row = result["rows"][0]
    assert row["rejections"] == 0 and row["transitions"] == 10 and row["loss_mean"] == row["loss_mean"]  # 유한


def test_dry_run_prints_the_plan_and_writes_nothing(tmp_path, capsys):
    target = tmp_path / "nothing"
    assert tm.main(["--dry-run", "--rounds", "10", "--out", str(target)]) == 0
    text = capsys.readouterr().out
    assert "dry-run" in text and "예상 벽시계" in text and "라운드   1: ε=0.300" in text and "M8=a2_cw1-3_ds0_p1_q1" in text
    assert not target.exists()


def test_existing_results_need_overwrite_or_resume(tiny_train, tmp_path):
    out, _ = tiny_train
    with pytest.raises(FileExistsError):
        tm.train(_config("--workers", "2"), out, log=_quiet)
    with pytest.raises(SystemExit):
        tm.main(TINY_ARGS + ["--workers", "2", "--out", str(out)], log=_quiet)
    with pytest.raises(ValueError, match="--resume"):
        tm.train(_config("--workers", "2", "--seed", "5"), out, resume=True, log=_quiet)  # 설정이 바뀜
    with pytest.raises(SystemExit):
        tm.main(TINY_ARGS + ["--resume", "--out", str(tmp_path / "none")], log=_quiet)  # config.json 없음


@pytest.mark.parametrize(
    "argv",
    [
        ["--rounds", "0"],
        ["--workers", "0"],
        ["--episode-s", "0"],
        ["--resume", "--overwrite"],
        ["--eps-start", "2"],
        ["--stas", "4,4"],
        ["--algo", "ppo"],
        ["--window-ms", "70", "--phase-s", "0.1"],  # 구간이 창의 배수가 아님 — 실행 전에 막는다
    ],
)
def test_bad_training_arguments_are_refused(argv, tmp_path):
    with pytest.raises(SystemExit):
        tm.main(argv + ["--dry-run", "--out", str(tmp_path / "x")])


# ======================================================================
# 5. 평가
# ======================================================================
def test_p2_uses_the_s1_best_of_the_nearest_grid_sta_count():
    expected = {2: "M1", 4: "M1", 6: "M2", 8: "M2", 10: "M3", 12: "M3", 14: "M3", 16: "M3", 20: "M3"}
    assert {n: em.s1_best_item(n) for n in expected} == expected


def test_evaluation_scenarios_and_schedules():
    scs = em.build_scenarios()
    assert [s.key for s in scs] == ["S2", "S4-n6", "S4-n10", "S4-n14", "S4-rev"]
    s2, n6, n10, n14, rev = scs
    assert s2.spec.name == "S2-n8-16-8-160B" == _load("s2_oracle").build_scenario().name  # 실험 6과 같은 설정
    assert [p.label for p in s2.spec.phases] == ["p1-n8", "p2-n16", "p3-n8", "steady"]
    assert s2.p2_plan == ((0, "M2"), (6_000_000, "M3"), (12_000_000, "M2"))  # 실험 6의 P2
    assert (n6.spec.name, n10.spec.name, n14.spec.name) == (
        "S4-n6-160B-e18s-wu1", "S4-n10-160B-e18s-wu1", "S4-n14-160B-e18s-wu1")
    assert [s.p2_plan for s in (n6, n10, n14)] == [((0, "M2"),), ((0, "M3"),), ((0, "M3"),)]
    for sc in (n6, n10, n14):
        assert [(p.label, p.start_us, p.end_us) for p in sc.spec.phases] == [("steady", 1_000_000, 18_000_000)]
        assert sc.spec.build(1).sim_time == 18_000_000
    assert rev.spec.name == "S4-n16-8-16-160B" and rev.phase_stas == (16, 8, 16)
    assert [(p.label, p.kpi_sta_ids) for p in rev.spec.phases] == [
        ("p1-n16", (1, 2, 3, 4)), ("p2-n8", (1, 2)), ("p3-n16", (1, 2, 3, 4)), ("steady", None)]
    assert rev.p2_plan == ((0, "M3"), (6_000_000, "M2"), (12_000_000, "M3"))
    assert [s.key for s in em.build_scenarios(["s4"])] == ["S4-n6", "S4-n10", "S4-n14", "S4-rev"]
    with pytest.raises(ValueError):
        em.build_scenarios(["s3"])


def test_evaluation_policies_are_frozen_greedy_and_picklable(tmp_path):
    path = MenuQPolicy(seed=1).save(tmp_path / "q.json")
    learned = em.load_learned([str(path)])
    assert [lp.name for lp in learned] == ["P3-menuQ"]
    rev = em.build_scenarios(["s4"])[-1]
    specs = em.build_policies(rev, learned, MENU_K8)
    assert [s.name for s in specs] == ["P0", "P1-M3", "P2", "P3-menuQ"]
    p0, p1, p2, rl = (s.make() for s in specs)
    assert type(p0) is DefaultPolicy and type(p1) is FixedParamsPolicy and p1.action == MENU_K8["M3"]
    assert type(p2) is ScheduledParamsPolicy
    assert [(at, MENU_K8.index_of(a)) for at, a in p2.schedule] == [(0, 2), (6_000_000, 1), (12_000_000, 2)]
    assert rl.greedy and specs[3].learn is False and all(s.enforce_standard_actions for s in specs)
    assert specs[3].make() is not rl
    for spec in specs:
        assert pickle.loads(pickle.dumps(spec)).name == spec.name


def test_learned_policy_names(tmp_path):
    a = str(MenuQPolicy(seed=1).save(tmp_path / "a.json"))
    b = str(MenuQPolicy(seed=2).save(tmp_path / "b.json"))
    d = str(MenuDQNPolicy(seed=1).save(tmp_path / "d.npz"))
    assert [lp.name for lp in em.load_learned([a, b, d])] == ["P3-menuQ", "P3-menuQ-2", "P8-DQN"]
    assert [lp.name for lp in em.load_learned([a], ["mine"])] == ["mine"]
    with pytest.raises(ValueError):
        em.load_learned([a, b], ["only-one"])
    with pytest.raises(ValueError):
        em.load_learned([a], ["P0"])


@pytest.fixture(scope="module")
def tiny_eval(tiny_train, tmp_path_factory):
    out_train, _ = tiny_train
    out = tmp_path_factory.mktemp("menu_rl_eval")
    scs, results_by, text = em.run_evaluation(
        [str(out_train / "final.json")], (1, 2), groups=("s2",), phase_us=100_000, episode_us=300_000,
        window_us=50_000, workers=2, out_dir=out, log=_quiet,
    )
    return out, scs, results_by, text


def test_tiny_evaluation_writes_tables_a_to_d(tiny_eval):
    out, scs, results_by, text = tiny_eval
    assert (out / "summary.md").read_text(encoding="utf-8") == text
    sc = scs[0]
    assert (out / sc.spec.name / "episodes.csv").is_file()
    assert len(list((out / sc.spec.name / "decisions").glob("*.jsonl"))) == 8  # 정책 4 × seed 2
    for heading in ("### (a)", "### (b)", "### (c)", "## (d)", "## 부록"):
        assert heading in text
    results = results_by["S2"]
    assert len(results) == 8 and all(ep.kpi["rejections"] == 0 for ep in results)
    rl = [ep for ep in results if ep.policy == "P3-menuQ"]
    assert all(ep.kpi["actions_applied"] == ep.kpi["decisions"] == 5 for ep in rl)  # 창마다 메뉴 항목
    counts = em.action_counts(results, sc, "P3-menuQ", MENU_K8)
    assert {k: v["windows"] for k, v in counts.items()} == {"p1-n8": 2, "p2-n16": 4, "p3-n8": 4, "steady": 10}
    assert all(sum(v["counts"]) == v["windows"] for v in counts.values())


def test_tiny_evaluation_numbers_are_the_harness_numbers(tiny_eval):
    _, scs, results_by, text = tiny_eval
    results = results_by["S2"]
    row = next(r for r in paired(results, "worst_vo_p95_us", "P1-M3", phase="steady", scale=1e-3)
               if r["policy"] == "P3-menuQ")
    line = next(x for x in text.splitlines() if x.startswith("| P3-menuQ − P1-M3 |"))
    assert line.split(" | ")[-1].startswith(f"{row['mean_diff']:+.2f} [{row['ci95_low']:+.2f}, {row['ci95_high']:+.2f}]")


def test_evaluation_dry_run_and_overwrite_protection(tiny_train, tiny_eval, capsys, tmp_path):
    out_train, _ = tiny_train
    out_eval, *_ = tiny_eval
    ckpt = str(out_train / "final.json")
    assert em.main(["--checkpoint", ckpt, "--dry-run", "--out", str(tmp_path / "none")]) == 0
    text = capsys.readouterr().out
    assert "= 100 에피소드" in text and "S4-rev" in text  # 5 시나리오 × 4 정책 × seed 5
    assert not (tmp_path / "none").exists()
    with pytest.raises(FileExistsError):
        em.run_evaluation([ckpt], (1,), groups=("s2",), phase_us=100_000, window_us=50_000, workers=1,
                          out_dir=out_eval, log=_quiet)
    with pytest.raises(SystemExit):
        em.main(["--checkpoint", str(tmp_path / "missing.json"), "--dry-run"])
