"""RL 재학습 작업 묶음 2의 적대적 검증("깨뜨리기", AGENTS.md §2-9) — DESIGN-agent-policy §7.14 "적대적 검증 (작업 묶음 2)".

1. 결정 79 에피소드의 결정 수 — 8 s = 결정 **14**번(T = 1.0 … 7.5 s, A·B 각 7결정). 문서의 "15번(+ warm-up 끝 1결정)"은 T = 1.0 s
   결정(warm-up 끝이자 A의 첫 결정)을 두 번 센 것이었다 — 고쳤다.
2. 순서쌍 6개의 활동 일정 — S3a·S3b에 없는 조합(VO 5–12 끄기 + BE 켜기 동시, 그 반대)도 같은 S3 빌더 규칙으로 정확히 4.5 s에 바뀐다.
3. 검증 곡선의 격리(결정 80 — 보고 전용) — 검증과 곡선 집계가 마스터 정책·ε·학습을 바꾸지 않는다. 검증은 그 라운드의 갱신 뒤
   정책을 greedy·ε 0으로 검증 seed 24–28에서만 돌리고, 학습 seed는 평가·검증 seed와 겹치지 않는다(가짜 실행기 — 시뮬레이터 없이 빠르게).
4. `--resume` — 끊었다 이은 s3train 학습 = 한 번에 달린 학습(체크포인트·전이·곡선·검증 행, TabularQ·DQN).
5. 워커 프로세스 — 지속 워커가 사이에 greedy(검증) 에피소드를 돌려도 다음 학습 에피소드가 같다; 워커 프로세스가 죽으면 WorkerError.
6. 로그 지연 입력의 경계값 — 0·음수·NaN·±inf·아주 작은/큰 값에서 numpy와 순수 Python 입력이 비트 단위로 같고 유한하며 ±5 안.
7. 결정 67 대체 기록 — `queue_age_imputed`가 전이와 줄이 맞고 JSON 왕복·`transitions.csv`·`validation.csv`에 남는다(작업 묶음 1
   적대적 검증 2의 남긴 점 ②를 학습 결과 파일로 — 이 검증에서 더했다).
8. 병합 때 고친 시험(`test_queue_age_be_adversarial.py`)의 보강 — 보상 v3·결정 67을 줘도 v3 상수가 실제 값(TabularQ 경계·DQN 중심·척도·
   로그)이고, 자리표시자는 고를 때만, s3train도 같다.

실제 시뮬레이션으로 한 대조(축소 s3train, PyPy 워커 — 검증 유무·프로세스 안 경로·이어 달리기·CPython 워커)는 시간이 걸려 시험에 넣지
않고 §7.14 "적대적 검증 (작업 묶음 2)"에 결과를 적었다.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import math
import random
import sys
from pathlib import Path

import pytest

from experiments import menu_rl_s3train as s3t
from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_rl import (
    FEATURE_CENTER_V3,
    FEATURE_SCALE_V3,
    INPUT_CLIP,
    V3_EDGES,
    V3_PLACEHOLDER_EDGES,
    V3_Q_INIT,
    MenuQPolicy,
    ObsFeaturesV3,
    Transition,
    feature_row,
    policy_from_snapshot,
)
from pedca_sim.agent.menu_train import (
    S3T_SIM_SEED_BASE,
    EpisodeTask,
    collect_episode,
    queue_age_imputation,
)
from pedca_sim.agent.menu_worker import ExternalWorkerPool, WorkerError, _result_to_json, job_json, result_from_json
from pedca_sim.agent.rl_series import decision_times

np = pytest.importorskip("numpy")
from pedca_sim.agent.menu_dqn import MenuDQNPolicy, feature_vector  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
EXPERIMENTS = REPO / "experiments"
WORKER = str(EXPERIMENTS / "menu_rl_worker.py")


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")

EVAL_SEEDS = set(range(19, 24))
VALIDATION_SEEDS = set(range(24, 29))


# ======================================================================
# 1. 결정 수 — 8 s 에피소드 = 결정 14번
# ======================================================================
def test_a_decision_79_episode_has_14_decisions_seven_per_composition():
    spec = s3t.s3train_scenario("vo12_be0", "vo4_be12")
    assert spec.window_us == s3t.DECISION_US and spec.build(1).sim_time == 8_000_000
    times = decision_times(8_000_000, s3t.DECISION_US, s3t.OBS_WINDOW_US)   # 관측 시각 = env의 reset·step 관측 시각
    decisions = times[:-1]                                                  # 마지막 관측은 마지막 결정의 s′
    assert decisions[0] == 1_000_000 and decisions[-1] == 7_500_000 and len(decisions) == 14
    comps = [s3t.composition_at("vo12_be0", "vo4_be12", t) for t in decisions]
    assert comps.count("vo12_be0") == 7 and comps.count("vo4_be12") == 7
    assert comps.index("vo4_be12") == 7 and decisions[7] == 4_500_000    # 전환은 결정 경계(500 ms의 배수)
    # 검증 18 s = 결정 34번(= (18 − 1) / 0.5), 축소 4.5 s = 7번 — 같은 식
    assert len(decision_times(18_000_000)) - 1 == 34 and len(decision_times(4_500_000)) - 1 == 7


# ======================================================================
# 2. 순서쌍 6개의 활동 일정
# ======================================================================
@pytest.mark.parametrize("a,b", s3t.S3T_PAIRS)
def test_every_ordered_pair_switches_vo_and_be_gates_exactly_at_the_phase_boundary(a, b):
    spec = s3t.s3train_scenario(a, b)
    config = spec.build(3)
    (bss,) = config.bss
    acts = bss.activity_windows
    switch, end = 4_500_000, 8_000_000
    (vo_a, be_a), (vo_b, be_b) = s3t.S3_COMPOSITIONS[a], s3t.S3_COMPOSITIONS[b]

    def spans(sta_id):
        return [tuple(s) for s in acts[sta_id]] if sta_id in acts else [(0, end)]

    for sta in range(1, 13):                       # VO 1–12
        on_a, on_b = sta <= vo_a, sta <= vo_b
        expect = [(0, switch)] * (on_a and not on_b) + [(switch, end)] * (on_b and not on_a) + [(0, end)] * (on_a and on_b)
        assert spans(sta) == expect, (a, b, sta)
    for sta in range(13, 25):                      # BE 13–24
        on_a, on_b = be_a > 0, be_b > 0
        expect = [(0, switch)] * (on_a and not on_b) + [(switch, end)] * (on_b and not on_a) + [(0, end)] * (on_a and on_b)
        assert spans(sta) == expect, (a, b, sta)
    assert [(p.start_us, p.end_us) for p in spec.phases] == [(1_000_000, switch), (switch, end)]
    assert [list(p.kpi_sta_ids) for p in spec.phases] == [list(range(1, vo_a + 1)), list(range(1, vo_b + 1))]


# ======================================================================
# 3·4. 가짜 실행기 — 검증의 격리와 --resume (시뮬레이터 없이 마스터 경로 전부)
# ======================================================================
class FakeRunner:
    """`train_menu_rl.EpisodeRunner` 대역 — 스냅샷 정책으로 행동을 고르는 결정적 가짜 에피소드(시뮬레이션 없음).

    행동이 스냅샷에 달려 있어(정책의 `choose` — ε-greedy 난수 포함) 마스터가 잘못된 정책을 넘기면 결과가 달라진다.
    """

    def __init__(self, calls: list):
        self.calls = calls

    def run(self, tasks, cfg, snapshot, epsilon, *, greedy=False):
        self.calls.append(dict(kinds=[t.kind for t in tasks], seeds=[t.sim_seed for t in tasks], epsilon=epsilon,
                               greedy=greedy, round=tasks[0].round, snapshot=_snap_copy(snapshot)))
        return [self._episode(t, cfg, snapshot, epsilon, greedy) for t in tasks]

    def _episode(self, task, cfg, snapshot, epsilon, greedy):
        pol = policy_from_snapshot(snapshot, seed=task.explore_seed, epsilon=epsilon, greedy=greedy)
        rng = random.Random(task.sim_seed * 7 + 3)
        if task.kind == "S3T":
            episode_us = cfg["s3train"]["warmup_us"] + 2 * cfg["s3train"]["phase_us"]
        else:
            episode_us = cfg["validation"]["episode_us"]
        times = decision_times(episode_us)

        def feat():
            return ObsFeaturesV3(rng.choice((2_000.0, 8_000.0, 12_000.0)), rng.choice((5_000.0, 40_000.0, 90_000.0)),
                                 rng.choice((0.05, 0.34, 0.5)), float(rng.choice((12, 16, 24))),
                                 float(rng.choice((4, 12))), rng.choice((100.0, 800.0, 2_000.0)))

        states = [feat() for _ in times]
        transitions, modes = [], []
        for k in range(len(times) - 1):
            a, mode = pol.choose(states[k])
            modes.append(mode)
            r = -(states[k + 1].mean_latency_us / 16_000 + 0.01 * a)
            transitions.append(Transition(states[k], a, r, states[k + 1]))
        return dict(
            task=task, scenario=f"fake-{task.kind}", transitions=transitions, modes=modes,
            action_windows=[[t, t + s3t.DECISION_US] for t in times[:-1]],
            be_starvation=[rng.choice((0, 1)) for _ in transitions],
            queue_age_imputed=[[0, 0, None] for _ in transitions],
            wall_s=0.0, decisions=len(transitions), rejections=0, fingerprint=f"fake{task.sim_seed}",
            phase_worst_p95_us={"p1": 1.0, "p2": 2.0, "p3": 3.0} if task.kind == "S3V" else {"p1": 1.0, "p2": 2.0},
        )

    def close(self):
        pass


def _snap_copy(snapshot):
    out = dict(snapshot)
    if "weights" in out:
        out["weights"] = [np.array(w, copy=True) for w in out["weights"]]
    return json.loads(json.dumps(out, default=lambda x: x.tolist()))


def _train(monkeypatch, tmp_path, name, argv, *, resume=False):
    calls: list = []
    monkeypatch.setattr(tm, "EpisodeRunner", lambda workers, worker_python=None: FakeRunner(calls))
    _, args = tm.parse_args(argv)
    cfg = tm.build_config(args)
    out = tmp_path / name
    tm.train(cfg, out, resume=resume, log=lambda m: None)
    return out, calls


WALL = {"wall_s", "round_wall_s", "episode_wall_max_s", "elapsed_s", "learn_s", "validation_wall_s"}


def _rows(path):
    if not path.exists():
        return None
    return [{k: v for k, v in r.items() if k not in WALL} for r in csv.DictReader(path.open(encoding="utf-8"))]


def _checkpoints(out):
    data = {}
    for p in sorted((out / "checkpoints").iterdir()):
        if p.suffix == ".json":
            data[p.name] = json.loads(p.read_text(encoding="utf-8"))
        else:
            with np.load(p, allow_pickle=False) as z:
                data[p.name] = {k: z[k].tolist() for k in z.files}
    return data


def _base(algo):
    argv = ["--scenario", "s3train", "--algo", algo, "--seed", "5", "--episodes", "3"]
    return argv + (["--dqn-steps", "5", "--dqn-batch", "8"] if algo == "dqn" else [])


@pytest.mark.parametrize("algo", ["tabq", "dqn"])
def test_validation_is_report_only_and_never_touches_learning_or_evaluation_seeds(monkeypatch, tmp_path, algo):
    plain, plain_calls = _train(monkeypatch, tmp_path, "plain", _base(algo) + ["--rounds", "4"])
    val, val_calls = _train(monkeypatch, tmp_path, "val", _base(algo) + ["--rounds", "4", "--validate-every", "3"])
    for name in ("transitions.csv", "episodes.csv"):
        assert _rows(plain / name) == _rows(val / name)
    assert _rows(plain / "curve.csv") == _rows(val / "curve.csv")
    assert _checkpoints(plain) == _checkpoints(val)
    # 학습 호출은 같고(같은 스냅샷·ε), 검증 호출은 3·4라운드(4 = 마지막)에 갱신 뒤 정책을 greedy·ε 0으로
    train_calls = [c for c in val_calls if not c["greedy"]]
    assert [(c["round"], c["epsilon"], c["seeds"], c["snapshot"]) for c in train_calls] == [
        (c["round"], c["epsilon"], c["seeds"], c["snapshot"]) for c in plain_calls]
    checkpoints = _checkpoints(val)
    v_calls = [c for c in val_calls if c["greedy"]]
    assert [c["round"] for c in v_calls] == [3, 4]
    for c in v_calls:
        assert c["epsilon"] == 0.0 and set(c["kinds"]) == {"S3V"} and sorted(c["seeds"]) == sorted(list(range(24, 29)) * 2)
        saved = checkpoints[f"round_{c['round']:03d}{'.json' if algo == 'tabq' else '.npz'}"]
        if algo == "tabq":   # 검증 스냅샷 = 그 라운드에 저장한 체크포인트(갱신 뒤, ε만 다를 수 있다)
            assert {k: v for k, v in c["snapshot"].items() if k != "epsilon"} == {
                k: v for k, v in saved.items() if k != "epsilon"}
        else:
            weights = [saved[k] for k in sorted((k for k in saved if k.startswith("online_")), key=lambda s: int(s[7:]))]
            assert c["snapshot"]["weights"] == weights
    # 학습 seed는 결정 79의 범위 — 평가 19–23·검증 24–28과 겹치지 않는다
    for c in train_calls:
        assert all(s >= S3T_SIM_SEED_BASE + 1_000 for s in c["seeds"]) and not set(c["seeds"]) & (EVAL_SEEDS | VALIDATION_SEEDS)
    rows = _rows(val / "validation.csv")
    assert [(r["round"], r["scenario"], r["seed"]) for r in rows] == [
        (str(r), n, str(s)) for r in (3, 4) for n in ("S3a", "S3b") for s in range(24, 29)]
    assert all(r["decisions"] == "34" and r["imputed_windows"] == "0" and r["imputed_max_us"] == "" for r in rows)


@pytest.mark.parametrize("algo", ["tabq", "dqn"])
def test_resumed_s3train_training_equals_the_uninterrupted_one(monkeypatch, tmp_path, algo):
    full, _ = _train(monkeypatch, tmp_path, "full", _base(algo) + ["--rounds", "4", "--validate-every", "2"])
    part, _ = _train(monkeypatch, tmp_path, "part", _base(algo) + ["--rounds", "2", "--validate-every", "2"])
    # 끊긴 라운드 흉내: 3라운드의 전이·에피소드·검증 행을 반쯤 써 두었다 — 이어 달리기가 지우고 다시 쓴다
    with (part / "transitions.csv").open("a", encoding="utf-8") as f:
        f.write("3" + "," * (len(tm.transition_columns("v3", "s3train")) - 1) + "\n")
    _, calls = _train(monkeypatch, tmp_path, "part", _base(algo) + ["--rounds", "4", "--validate-every", "2"], resume=True)
    assert [c["round"] for c in calls] == [3, 4, 4]
    for name in ("transitions.csv", "episodes.csv", "curve.csv", "validation.csv"):
        assert _rows(full / name) == _rows(part / name), name
    assert _checkpoints(full) == _checkpoints(part)
    if algo == "tabq":
        assert (full / "final.json").read_bytes() == (part / "final.json").read_bytes()
    else:   # npz는 zip 시각이 들어가 바이트로는 비교하지 않는다 — 배열 전부
        with np.load(full / "final.npz") as a, np.load(part / "final.npz") as b:
            assert sorted(a.files) == sorted(b.files) and all(np.array_equal(a[k], b[k]) for k in a.files)


# ======================================================================
# 5. 워커 프로세스
# ======================================================================
def _tiny_s1_jobs(snapshot, eps, greedy_index=None):
    _, args = tm.parse_args(["--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50", "--stas", "4"])
    cfg = tm.build_config(args)
    tasks = [EpisodeTask(round=1, worker=w, kind="S1", num_sta=4, sim_seed=100_000 + 1_000 + w, explore_seed=60 + w)
             for w in range(3)]
    return [job_json(i, t, tm.scenario_params(t, cfg), snapshot, 0.0 if i == greedy_index else eps,
                     greedy=i == greedy_index) for i, t in enumerate(tasks)]


def test_a_persistent_worker_gives_the_same_episode_after_a_greedy_episode():
    snap = MenuQPolicy(seed=4).snapshot()
    lines = _tiny_s1_jobs(snap, 0.5, greedy_index=1)
    fresh = ExternalWorkerPool(sys.executable, 1, WORKER, cwd=str(REPO))
    used = ExternalWorkerPool(sys.executable, 1, WORKER, cwd=str(REPO))
    try:
        alone = fresh.map([lines[2]])[0]
        used.map([lines[0]])
        used.map([lines[1]])            # 검증처럼 greedy 에피소드
        after = used.map([lines[2]])[0]
    finally:
        fresh.close()
        used.close()
    drop = lambda r: {k: v for k, v in r.items() if k != "wall_s"}
    assert drop(alone) == drop(after) and alone["transitions"]


def test_a_worker_process_that_dies_is_reported_not_waited_for(tmp_path):
    script = tmp_path / "dies.py"
    script.write_text("import sys\nsys.stdin.readline()\nsys.exit(3)\n", encoding="utf-8")
    pool = ExternalWorkerPool(sys.executable, 2, str(script))
    try:
        with pytest.raises(WorkerError, match="응답 없이"):
            pool.map(["{}", "{}", "{}"])
    finally:
        pool.close()
    garbage = tmp_path / "garbage.py"
    garbage.write_text("import sys\nsys.stdin.readline()\nprint('not json', flush=True)\n", encoding="utf-8")
    pool = ExternalWorkerPool(sys.executable, 1, str(garbage))
    try:
        with pytest.raises(WorkerError):
            pool.map(["{}"])
    finally:
        pool.close()


# ======================================================================
# 6. 로그 지연 입력의 경계값
# ======================================================================
@pytest.mark.parametrize("latency", [0.0, -5.0, 1e-300, 0.5, 1.0, float("nan"), float("inf"), float("-inf"), 1e12, 7_600.0])
def test_log_latency_inputs_are_finite_clipped_and_identical_in_numpy_and_pure_python(latency):
    feats = ObsFeaturesV3(latency, latency, 0.3, 16.0, 4.0, 800.0)
    pure = feature_row(tuple(feats), True, FEATURE_CENTER_V3, FEATURE_SCALE_V3, feature_set="v3", latency_transform="log")
    numpy_row = feature_vector([feats], True, feature_set="v3")[0].tolist()   # 기본 = 실제 상수 + 로그
    assert [repr(x) for x in pure] == [repr(x) for x in numpy_row]
    assert all(math.isfinite(x) and -INPUT_CLIP <= x <= INPUT_CLIP for x in pure)
    if not math.isfinite(latency):                                    # NaN·±inf = 측정 없음 → 16 ms
        expect = feature_row((16_000.0,) * 2 + tuple(feats)[2:], True, FEATURE_CENTER_V3, FEATURE_SCALE_V3,
                             feature_set="v3", latency_transform="log")
        assert pure == expect
    elif latency <= 1.0:                                              # 0·음수·1 us 미만 = ln 1 → 아래로 잘림
        assert pure[0] == pure[1] == -INPUT_CLIP
    dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=1)
    assert dqn.latency_transform == "log" and all(math.isfinite(q) for q in dqn.q_values(feats))


# ======================================================================
# 7. 결정 67 대체 기록
# ======================================================================
def test_queue_age_imputation_summary_counts_imputed_and_fallback_stas():
    assert queue_age_imputation(None) == [0, 0, None]
    assert queue_age_imputation({"worst_vo_p95_us": 5.0}) == [0, 0, None]          # 결정 67을 끈 env
    assert queue_age_imputation({"worst_vo_p95_imputed": {}, "worst_vo_p95_fallback": {}}) == [0, 0, None]
    obs = {"worst_vo_p95_imputed": {"5": 120_000.0, 7: 30_000.0}, "worst_vo_p95_fallback": {"9": 21_000.0}}
    assert queue_age_imputation(obs) == [2, 1, 120_000.0]


def test_imputation_is_aligned_with_transitions_and_reaches_the_result_files(monkeypatch):
    import pedca_sim.agent.menu_train as mt
    from pedca_sim.agent.env import EnvOptions

    captured = {}
    real = mt.run_episode

    def spy(*args, **kwargs):
        captured["ep"] = ep = real(*args, **kwargs)
        return ep

    monkeypatch.setattr(mt, "run_episode", spy)
    _, args = tm.parse_args(["--episode-s", "0.6", "--phase-s", "0.4", "--window-ms", "100", "--obs-window-ms", "200",
                             "--stas", "4", "--menu", "v2-be", "--features", "v3", "--reward", "v3", "--worst-p95-queue-age"])
    cfg = tm.build_config(args)
    task = EpisodeTask(round=1, worker=0, kind="S1", num_sta=4, sim_seed=101_000, explore_seed=9)
    scenario = s3t.scenario_from_params(tm.scenario_params(task, cfg))
    assert scenario.env_options == EnvOptions(obs_window_us=200_000, obs_v3=True, reward="v3", worst_p95_queue_age=True)
    snap = MenuQPolicy(MENU_V2_BE, feature_set="v3", seed=2).snapshot()
    res = collect_episode((task, scenario, snap, 0.5))
    ep = captured["ep"]
    decided = [r for r in ep.decisions if r.get("decided")]
    assert len(res["queue_age_imputed"]) == len(res["transitions"]) == len(res["be_starvation"]) == len(decided) > 0
    expect = [queue_age_imputation(r["obs"]) for r in decided[1:]] + [queue_age_imputation(ep.final_obs)]
    assert res["queue_age_imputed"] == expect
    # JSON 왕복(외부 워커 경로)
    back = result_from_json(json.loads(json.dumps(_result_to_json(0, res, "v3"))))
    assert back["queue_age_imputed"] == res["queue_age_imputed"]
    # transitions.csv(s3train)·validation.csv에 실린다 — 대체가 있는 합성 결과로
    fake = dict(res, task=EpisodeTask(round=1, worker=0, kind="S3T", num_sta=None, sim_seed=S3T_SIM_SEED_BASE + 1_000,
                                      explore_seed=9, compositions=("vo4_be12", "vo12_be12")),
                action_windows=[[1_000_000 + 500_000 * k, 1_500_000 + 500_000 * k] for k in range(len(res["transitions"]))],
                queue_age_imputed=[[1, 0, 77_000.0]] + [[0, 1, None]] + [[0, 0, None]] * (len(res["transitions"]) - 2))
    _, s3args = tm.parse_args(["--scenario", "s3train", "--validate-every", "1"])
    s3cfg = tm.build_config(s3args)
    rows = tm.transition_rows(fake, MENU_V2_BE, s3cfg)
    assert set(tm.TRANSITION_COLUMNS_S3T_IMPUTED) <= set(rows[0]) <= set(tm.transition_columns("v3", "s3train"))
    assert (rows[0]["imputed_sta"], rows[0]["fallback_sta"], rows[0]["imputed_max_us"]) == (1, 0, 77_000.0)
    assert (rows[1]["imputed_sta"], rows[1]["fallback_sta"], rows[1]["imputed_max_us"]) == (0, 1, None)
    assert tm.imputation_summary([fake]) == {"imputed_windows": 2, "imputed_max_us": 77_000.0}
    assert {"imputed_windows", "imputed_max_us"} <= set(tm.VALIDATION_COLUMNS)


# ======================================================================
# 8. 병합 때 고친 시험의 보강 — 새 선택지와 v3 상수 고르기
# ======================================================================
@pytest.mark.parametrize("algo", ["tabq", "dqn"])
def test_reward_v3_and_queue_age_leave_the_real_v3_constants_in_place(algo):
    flags = ["--algo", algo, "--features", "v3", "--reward", "v3", "--worst-p95-queue-age"]
    for argv, placeholder in ((flags, False), (flags + ["--allow-placeholder-constants"], True), (["--algo", algo, "--scenario", "s3train"], False)):
        _, args = tm.parse_args(argv)
        policy = tm.make_policy(tm.build_config(args))
        assert policy.placeholder_constants is placeholder
        if algo == "tabq":
            assert policy.v3_edges == (V3_PLACEHOLDER_EDGES if placeholder else V3_EDGES)
        else:
            assert policy.latency_transform == ("linear" if placeholder else "log")
            if not placeholder:
                assert policy.feature_center == FEATURE_CENTER_V3 and policy.feature_scale == FEATURE_SCALE_V3
        if "s3train" in argv:
            # 결정 81·86(2026-11-06): s3train 기본 q_init — TabularQ −24(결정 81), DQN 출력 편향도 −24(결정 86).
            # V3_Q_INIT은 도출 규칙의 값(2026-11-24 표준 타이밍 재도출 −33, 13 µs 시기 −37)이고 s3train 기본이 아니다.
            assert policy.q_init == -24.0 and V3_Q_INIT == -33.0


def test_resuming_a_run_written_before_the_imputation_columns_keeps_its_rows(tmp_path):
    """`bae7a01`로 시작한 시범(대체 열이 없는 `transitions.csv`·`validation.csv`)을 이 코드로 이어 달려도 앞 행이 남고 머리줄이 새 열이 된다
    (`_truncate_csv`가 새 열로 다시 쓰고 빈 칸을 채운다). `curve.csv`의 열은 바꾸지 않았다(이어 달리기가 다시 쓰지 않는 파일이다)."""
    old_cols = [c for c in tm.transition_columns("v3", "s3train") if c not in tm.TRANSITION_COLUMNS_S3T_IMPUTED]
    path = tmp_path / "transitions.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=old_cols)
        w.writeheader()
        w.writerows([{c: (r if c == "round" else "x") for c in old_cols} for r in (1, 2, 3)])
    tm._truncate_csv(path, tm.transition_columns("v3", "s3train"), 2)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert list(rows[0]) == tm.transition_columns("v3", "s3train") and [r["round"] for r in rows] == ["1", "2"]
    assert all(r[c] == "" for r in rows for c in tm.TRANSITION_COLUMNS_S3T_IMPUTED)
    assert all(r[c] == "x" for r in rows for c in old_cols if c != "round")
    assert "imputed" not in " ".join(tm.curve_columns(MENU_V2_BE, "s3train"))
