"""RL 재학습 작업 묶음 2 C — PyPy 워커(시뮬레이션·행동 선택) + CPython 학습자 (결정 43 ④·52, DESIGN-agent-policy §7.14 C).

1. 순수 Python DQN 순전파 = numpy 순전파: 무작위 상태·가중치에서 Q 차이 ≤ 1e-12, 같은 greedy 행동, 같은 ε-greedy 난수 소비.
2. 작업·결과 JSON 왕복과 워커 루프(`serve`) = 같은 프로세스의 `collect_episode(pure=True)`.
3. 외부 워커 풀 — 워커 수(1·3)와 인터프리터(CPython·PyPy)가 달라도 결과가 같다(PyPy가 없으면 그 부분은 건너뛴다).
4. 학습 스크립트 `--worker-python` — 워커 수와 무관하게 같은 체크포인트·전이, TabularQ는 프로세스 안 경로와도 같다.
5. `sum()` 차이: CPython 워커와 PyPy 워커의 전이(특징·행동·보상)·지문이 비트 단위로 같다.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import math
import shutil
import sys
from pathlib import Path

import pytest

from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_pyforward import MenuDQNForwardPolicy, forward, snapshot_to_json
from pedca_sim.agent.menu_rl import MenuQPolicy, ObsFeatures, ObsFeaturesV2, ObsFeaturesV3, policy_from_snapshot
from pedca_sim.agent.menu_train import EpisodeTask, collect_episode
from pedca_sim.agent.menu_worker import ExternalWorkerPool, WorkerError, job_json, result_from_json, run_job, serve
from experiments.menu_rl_s3train import scenario_from_params

np = pytest.importorskip("numpy")
from pedca_sim.agent.menu_dqn import MenuDQNPolicy  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
EXPERIMENTS = REPO / "experiments"
WORKER = str(EXPERIMENTS / "menu_rl_worker.py")
PYPY = shutil.which("pypy3")


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")


def _random_features(rng, feature_set):
    if feature_set == "v3":
        return ObsFeaturesV3(float(rng.uniform(1, 2e5)), float(rng.uniform(1, 3e5)), float(rng.uniform(0, 0.6)),
                             float(rng.integers(0, 25)), float(rng.integers(0, 13)), float(rng.uniform(0, 3000)))
    base = (float(rng.uniform(500, 20000)), float(rng.uniform(1000, 60000)), float(rng.uniform(0, 0.5)),
            float(rng.integers(1, 25)))
    if feature_set == "v1":
        return ObsFeatures(*base)
    return ObsFeaturesV2(*base, float(rng.integers(0, 13)), float(rng.uniform(0, 300)))


# ======================================================================
# 1. 순수 Python 순전파
# ======================================================================
@pytest.mark.parametrize("feature_set,kwargs", [("v1", {}), ("v1", {"use_active_sta": True}), ("v2", {}),
                                                ("v3", {}), ("v3", {"allow_placeholder": True})])
def test_pure_forward_matches_numpy_q_values_and_greedy_actions(feature_set, kwargs):
    """초기화 그대로(He + 출력 편향 q_init)·학습된 크기의 무작위 가중치(σ 0.3·1)에서 차이 ≤ 1e-12. 아주 큰 가중치(σ 3 — 은닉 활성이
    10³–10⁴)에서는 더하는 순서 차이가 중간값 크기에 비례해 커지므로 1e-10으로 본다(같은 greedy 행동은 그대로 요구)."""
    rng = np.random.default_rng(11)
    for trial, scale in enumerate((None, 0.3, 1.0, 3.0)):
        dqn = MenuDQNPolicy(MENU_V2_BE, feature_set=feature_set, seed=trial, hidden=(32, 16), **kwargs)
        if scale is not None:
            for p in dqn.online.params():
                p[...] = rng.normal(0.0, scale, size=p.shape)
        snap = json.loads(json.dumps(snapshot_to_json(dqn.snapshot())))
        pure = policy_from_snapshot(snap, pure=True, greedy=True)
        assert isinstance(pure, MenuDQNForwardPolicy) and pure.latency_transform == dqn.latency_transform
        for _ in range(300):
            f = _random_features(rng, feature_set)
            q_np, q_py = dqn.q_values(f), pure.q_values(f)
            for a, b in zip(q_np, q_py):
                assert abs(a - b) <= (1e-12 if scale != 3.0 else 1e-10)
            assert int(np.argmax(q_np)) == pure.greedy_index(f) == dqn.greedy_index(f)
    assert forward([([[1.0, -1.0]], [0.0, 0.5]), ([[2.0], [3.0]], [0.25])], [2.0]) == [2.0 * 2.0 + 0.0 * 3.0 + 0.25]
    from pedca_sim.agent.menu_pyforward import DQN_FORMATS

    assert DQN_FORMATS == (MenuDQNPolicy.FORMAT, MenuDQNPolicy.FORMAT_V2, MenuDQNPolicy.FORMAT_V3)


def test_pure_and_numpy_policies_consume_the_exploration_rng_identically():
    dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=5)
    rng = np.random.default_rng(3)
    feats = [_random_features(rng, "v3") for _ in range(200)]
    a = policy_from_snapshot(dqn.snapshot(), seed=99, epsilon=0.4, pure=False)
    b = policy_from_snapshot(snapshot_to_json(dqn.snapshot()), seed=99, epsilon=0.4, pure=True)
    assert [a.choose(f) for f in feats] == [b.choose(f) for f in feats]
    with pytest.raises(TypeError, match="순전파 전용"):
        b.learn_batch([])


# ======================================================================
# 2. JSON 왕복과 워커 루프
# ======================================================================
def _tiny_jobs(snapshot, n=3, eps=0.5):
    """S1 4대 160 B 0.3 s(창 50 ms) — 작업 5의 S1 경로를 워커 JSON으로."""
    cfg = _tiny_cfg()
    tasks = [EpisodeTask(round=1, worker=w, kind="S1", num_sta=4, sim_seed=100_000 + 1_000 + w, explore_seed=40 + w)
             for w in range(n)]
    snap = snapshot_to_json(snapshot)
    return tasks, [job_json(i, t, tm.scenario_params(t, cfg), snap, eps) for i, t in enumerate(tasks)]


def _tiny_cfg():
    _, args = tm.parse_args(["--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50", "--stas", "4"])
    return tm.build_config(args)


def _same_result(a, b):
    assert a["task"] == b["task"] and a["fingerprint"] == b["fingerprint"] and a["modes"] == b["modes"]
    assert len(a["transitions"]) == len(b["transitions"])
    for x, y in zip(a["transitions"], b["transitions"]):
        assert type(x.features) is type(y.features)
        assert repr(tuple(x.features)) == repr(tuple(y.features)) and x.action == y.action
        assert repr(x.reward) == repr(y.reward) and repr(tuple(x.next_features)) == repr(tuple(y.next_features))


def test_job_round_trip_and_serve_equal_the_in_process_pure_episode():
    policy = MenuQPolicy(seed=3)
    tasks, lines = _tiny_jobs(policy.snapshot())
    out = io.StringIO()
    serve(scenario_from_params, stdin=io.StringIO("\n".join(lines) + "\n\n"), stdout=out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r["index"] for r in replies] == [0, 1, 2]
    for task, line, reply in zip(tasks, lines, replies):
        job = json.loads(line)
        local = collect_episode((task, scenario_from_params(job["scenario"]), job["snapshot"], 0.5), pure=True)
        _same_result(result_from_json(reply), local)
        assert result_from_json(run_job(job, scenario_from_params))["fingerprint"] == local["fingerprint"]
    bad = io.StringIO()
    serve(scenario_from_params, stdin=io.StringIO(json.dumps(dict(json.loads(lines[0]), scenario={"kind": "S9"})) + "\n"),
          stdout=bad)
    with pytest.raises(WorkerError, match="종류"):
        result_from_json(json.loads(bad.getvalue()))


# ======================================================================
# 3. 외부 워커 풀 — 워커 수·인터프리터와 무관
# ======================================================================
def _pool_results(python, workers, lines):
    pool = ExternalWorkerPool(python, workers, WORKER, cwd=str(REPO))
    try:
        return [result_from_json(r) for r in pool.map(lines)]
    finally:
        pool.close()


def test_external_pool_results_do_not_depend_on_worker_count_or_interpreter():
    dqn = MenuDQNPolicy(seed=2)
    tasks, lines = _tiny_jobs(dqn.snapshot(), n=4)
    one = _pool_results(sys.executable, 1, lines)
    three = _pool_results(sys.executable, 3, lines)
    for a, b in zip(one, three):
        _same_result(a, b)
    if PYPY:
        for a, b in zip(one, _pool_results(PYPY, 2, lines)):
            _same_result(a, b)   # 결정 43 비고: CPython 워커 = PyPy 워커, 비트 단위(sum() 차이가 학습 값에 없다)
    bad = json.dumps(dict(json.loads(lines[0]), scenario={"kind": "S9"}))
    with pytest.raises(WorkerError, match="종류"):
        _pool_results(sys.executable, 2, [lines[1], bad])


# ======================================================================
# 4. 학습 스크립트 --worker-python
# ======================================================================
TINY_TRAIN = ["--rounds", "2", "--episodes", "3", "--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50",
              "--stas", "4,8", "--s2-fraction", "0"]


def _run(tmp_path, name, extra):
    out = tmp_path / name
    assert tm.main(TINY_TRAIN + extra + ["--out", str(out)], log=lambda m: None) == 0
    rows = lambda f: [{k: v for k, v in r.items() if "wall" not in k and k not in ("elapsed_s", "learn_s")}
                      for r in csv.DictReader((out / f).open(encoding="utf-8"))]
    return out, rows("transitions.csv"), rows("curve.csv"), rows("episodes.csv")


@pytest.mark.parametrize("algo", ["tabq", "dqn"])
def test_training_with_external_workers_is_independent_of_worker_count(tmp_path, capsys, algo):
    a = _run(tmp_path, "w1", ["--algo", algo, "--worker-python", sys.executable, "--workers", "1"])
    b = _run(tmp_path, "w3", ["--algo", algo, "--worker-python", sys.executable, "--workers", "3"])
    capsys.readouterr()
    assert a[1] == b[1] and a[2] == b[2] and a[3] == b[3]
    ext = ".json" if algo == "tabq" else ".npz"
    if algo == "tabq":
        assert (a[0] / "final.json").read_text() == (b[0] / "final.json").read_text()
        inproc = _run(tmp_path, "local", ["--algo", algo, "--workers", "1"])   # TabularQ는 원래 순수 Python — 같은 경로
        assert inproc[1] == a[1] and (inproc[0] / "final.json").read_text() == (a[0] / "final.json").read_text()
    else:
        x = MenuDQNPolicy.load(a[0] / f"final{ext}")
        y = MenuDQNPolicy.load(b[0] / f"final{ext}")
        assert all(np.array_equal(p, q) for p, q in zip(x.online.params(), y.online.params()))
    cfg = json.loads((a[0] / "config.json").read_text(encoding="utf-8"))
    assert cfg["worker_python"] == sys.executable and "worker_python" not in tm.RESUME_KEYS


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다")
def test_training_with_pypy_workers_equals_cpython_workers(tmp_path, capsys):
    a = _run(tmp_path, "cpy", ["--algo", "dqn", "--worker-python", sys.executable, "--workers", "2"])
    b = _run(tmp_path, "pypy", ["--algo", "dqn", "--worker-python", PYPY, "--workers", "2"])
    capsys.readouterr()
    assert a[1] == b[1] and a[3] == b[3]
