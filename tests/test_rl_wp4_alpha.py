"""RL 작업 묶음 4 — TabularQ 방문 횟수 기반 학습률(결정 87)과 학습 스크립트 배선 (DESIGN-agent-policy §7.17).

1. α_eff 수열: "visit"이면 (s, a)마다 n = 이번 갱신을 포함한 갱신 수로 1, 1/2, …, 1/10, 0.1, 0.1, …(α 0.1) — 상태·행동마다 따로 센다.
2. γ = 0이고 보상만 있을 때 처음 10번 갱신 뒤 Q = 그 보상들의 표본 평균(정수 평균이 되게 고른 보상에서는 비트 단위로 정확, 일반 실수에서는
   반올림 1e-12 안), 11번째부터 α 고정 식. 첫 갱신은 q_init과 무관하게 목표 그대로.
3. "const"(기본)는 작업 묶음 3까지의 식 Q ← Q + α·δ와 비트 동일(Q표·visits·to_dict — "const"면 `alpha_schedule` 키가 없다).
4. 온라인 `update()`와 라운드식 `learn_batch()`가 같은 규칙.
5. 체크포인트 왕복(n이 visits로 이어진다 — 저장·불러오기 뒤 이어 배운 것 = 한 번에 배운 것), 키 없는 옛 체크포인트 = "const", 모르는 값 거부.
6. 학습 스크립트: s3train TabularQ 기본 = visit, s1s2·DQN = const, 명시값 존중, DQN + visit 거부, config.json·`--resume` 비교(시범 1 설정은
   `--alpha-schedule const`로 이어진다), 체크포인트 일정이 설정과 다르면 `--resume` 거부.
7. 워커 스냅샷: 새 키가 든 스냅샷으로 워커 루프(`serve`)·외부 워커(CPython·PyPy)가 깨지지 않고, 학습하지 않는 워커의 결과는 일정과 무관하다.
8. 축소판 학습(s1s2, 0.3 s 에피소드): visit이 config.json·체크포인트에 남고, `--resume`으로 이어 달린 것 = 한 번에 달린 것.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import math
import random
import shutil
import sys
from pathlib import Path

import pytest

from experiments.menu_rl_s3train import scenario_from_params
from pedca_sim.agent.menu import MENU_K8, MENU_V2_BE, MENU_V2_BE_OFF
from pedca_sim.agent.menu_rl import (
    ALPHA_SCHEDULES,
    MenuQPolicy,
    ObsFeatures,
    ObsFeaturesV3,
    Transition,
    load_menu_policy,
    policy_from_snapshot,
)
from pedca_sim.agent.menu_train import EpisodeTask
from pedca_sim.agent.menu_worker import ExternalWorkerPool, job_json, result_from_json, serve
from pedca_sim.agent.types import Action, Observation

REPO = Path(__file__).resolve().parents[1]
WORKER = str(REPO / "experiments" / "menu_rl_worker.py")
PYPY = shutil.which("pypy3")


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "experiments" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")


def _cfg(argv):
    _, args = tm.parse_args(argv)
    return tm.build_config(args)


def _random_transitions(n, seed=7, menu_len=15):
    rng = random.Random(seed)

    def feat():
        return ObsFeaturesV3(rng.uniform(1, 2e5), rng.uniform(1, 3e5), rng.uniform(0, 0.6), float(rng.randint(0, 24)),
                             float(rng.randint(0, 12)), rng.uniform(0, 3000))

    return [Transition(feat(), rng.randrange(menu_len), rng.uniform(-8.0, 0.0), feat()) for _ in range(n)]


def _v3(**kw):
    return MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", q_init=-24.0, active_pedca="capable", seed=3, **kw)


# ======================================================================
# 1. α_eff 수열과 독립
# ======================================================================
def test_visit_step_sizes_follow_max_one_over_n_alpha_per_state_action():
    assert ALPHA_SCHEDULES == ("const", "visit")
    q = MenuQPolicy(alpha=0.1, gamma=0.9, q_init=0.0, alpha_schedule="visit")
    s1, s2 = (0, 0, 0), (1, 2, 3)
    expected = [1.0 / n for n in range(1, 11)] + [0.1] * 5
    assert expected[:3] == [1.0, 0.5, 1.0 / 3] and expected[9] == 0.1
    seen = {key: [] for key in ((s1, 2), (s1, 5), (s2, 2))}
    rng = random.Random(1)
    # 세 (s, a)를 섞어 갱신해도 각자의 n으로 센다 — 다른 칸·다른 행동의 갱신이 서로의 α를 바꾸지 않는다
    order = [key for key in seen for _ in range(15)]
    rng.shuffle(order)
    for state, action in order:
        alpha_eff = q.step_size(state, action)
        seen[(state, action)].append(alpha_eff)
        before = q.q.get(state, [0.0] * 8)[action]
        td = q.td_update(state, action, rng.uniform(-3, 0), (2, 2, 2))
        # 실제 적용된 걸음 = α_eff · δ (n = 1은 목표 그대로, 1/n 구간은 δ / n — 반올림 차이만)
        assert q.q[state][action] - before == pytest.approx(alpha_eff * td, rel=1e-12, abs=1e-12)
    for key, alphas in seen.items():
        assert alphas == expected, key
    assert q.visits[s1][2] == q.visits[s1][5] == q.visits[s2][2] == 15 and q.updates == 45
    # 방문하지 않은 (s, a)는 다음 갱신이 첫 갱신 — 표를 늘리지 않는다
    assert q.step_size((3, 3, 3), 0) == 1.0 and (3, 3, 3) not in q.q and (3, 3, 3) not in q.visits
    # "const"는 언제나 α
    c = MenuQPolicy(alpha=0.1)
    assert c.step_size(s1, 2) == 0.1 and c.alpha_schedule == "const"
    # 하한 α가 1/n보다 크면 그 뒤는 α (α 0.3: 1, 1/2, 1/3, 0.3, 0.3)
    big = MenuQPolicy(alpha=0.3, gamma=0.0, alpha_schedule="visit")
    got = []
    for _ in range(5):
        got.append(big.step_size(s1, 0))
        big.td_update(s1, 0, -1.0, s1)
    assert got == [1.0, 0.5, 1.0 / 3, 0.3, 0.3]


# ======================================================================
# 2. γ = 0 — 처음 10번은 표본 평균
# ======================================================================
def test_first_ten_updates_are_the_sample_mean_and_then_alpha():
    s = (1, 1, 1)
    # 누적 평균이 정수가 되게 고른 보상(평균 −2, −3, −4, −3, −5, −4, −2, −3, −6, −5) — 모든 연산이 정확해 비트 단위로 같다
    rewards = [-2.0, -4.0, -6.0, 0.0, -13.0, 1.0, 10.0, -10.0, -30.0, 4.0]
    q = MenuQPolicy(alpha=0.1, gamma=0.0, q_init=-24.0, alpha_schedule="visit")
    for n, r in enumerate(rewards, start=1):
        q.td_update(s, 4, r, s)
        assert q.q[s][4] == sum(rewards[:n]) / n            # 정확히
    assert q.q[s][4] == -5.0 and q.visits[s][4] == 10
    # 11번째부터 α 0.1 — "const"와 같은 식
    q.td_update(s, 4, -1.0, s)
    assert q.q[s][4] == -5.0 + 0.1 * (-1.0 - -5.0)
    # 일반 실수 보상: 표본 평균과 반올림 1e-12 안(점화식 Q_n = Q_{n−1} + (r_n − Q_{n−1}) / n)
    rng = random.Random(3)
    for trial in range(20):
        rs = [rng.uniform(-9.0, 0.0) for _ in range(10)]
        p = MenuQPolicy(alpha=0.1, gamma=0.0, q_init=rng.uniform(-40, 0), alpha_schedule="visit")
        for n, r in enumerate(rs, start=1):
            p.td_update(s, 0, r, s)
            assert math.isclose(p.q[s][0], sum(rs[:n]) / n, rel_tol=1e-12, abs_tol=1e-12)
    # 첫 갱신은 q_init과 무관하게 목표 그대로 — q_init −24와 −37이 같은 값을 낸다(γ = 0)
    a = MenuQPolicy(gamma=0.0, q_init=-24.0, alpha_schedule="visit")
    b = MenuQPolicy(gamma=0.0, q_init=-37.0, alpha_schedule="visit")
    for p in (a, b):
        p.td_update(s, 3, -2.37, s)
    assert a.q[s][3] == b.q[s][3] == -2.37
    # γ > 0이어도 첫 갱신 = TD 목표 그대로(다음 상태의 max에는 q_init이 들어간다 — 부트스트랩)
    g = MenuQPolicy(gamma=0.9, q_init=-24.0, alpha_schedule="visit")
    td = g.td_update(s, 3, -2.0, (2, 2, 2))
    assert g.q[s][3] == -2.0 + 0.9 * -24.0 and td == (-2.0 + 0.9 * -24.0) - -24.0


# ======================================================================
# 3. "const"는 작업 묶음 3까지와 비트 동일
# ======================================================================
def _reference_const(transitions, policy_like):
    """작업 묶음 3(`7beac2a`)의 `td_update` 식을 그대로 옮긴 참조 — Q ← Q + α·δ, 그 뒤 visits += 1."""
    q, visits = {}, {}
    k = len(policy_like.menu)

    def row(state):
        return q.setdefault(state, [policy_like.q_init] * k)

    for t in transitions:
        state, nxt = policy_like.state_of(t.features), policy_like.state_of(t.next_features)
        target = t.reward + policy_like.gamma * max(row(nxt))
        r = row(state)
        td = target - r[t.action]
        r[t.action] += policy_like.alpha * td
        visits.setdefault(state, [0] * k)[t.action] += 1
    return q, visits


def test_const_schedule_is_bit_identical_to_the_previous_update():
    ts = _random_transitions(4000)
    default, explicit = _v3(), _v3(alpha_schedule="const")
    default.learn_batch(ts)
    explicit.learn_batch(ts)
    ref_q, ref_visits = _reference_const(ts, _v3())
    assert default.visits == ref_visits == explicit.visits
    assert set(default.q) == set(ref_q)
    for state, row in ref_q.items():
        assert [repr(v) for v in default.q[state]] == [repr(v) for v in row] == [repr(v) for v in explicit.q[state]]
    # 직렬화: "const"면 키가 없다 — 기본·명시가 바이트 단위로 같고, 작업 묶음 3의 체크포인트 모양 그대로
    assert "alpha_schedule" not in default.to_dict()
    assert json.dumps(default.to_dict()) == json.dumps(explicit.to_dict())
    visit = _v3(alpha_schedule="visit")
    visit.learn_batch(ts)
    assert visit.to_dict()["alpha_schedule"] == "visit" and visit.visits == default.visits and visit.q != default.q


# ======================================================================
# 4. 온라인 update = learn_batch
# ======================================================================
def _obs(mean, tail, coll, active=8) -> Observation:
    return Observation(
        mean_latency_us=mean, tail_latency_us=tail, collision_rate=coll, window_index=1,
        time_us=1_000_000, tail_percentile=95.0, vo_success=100, vo_drop_rate=0.0,
        pedca_mean_latency_us=mean, legacy_mean_latency_us=float("nan"), fairness=1.0,
        ds_transmitted=10, airtime_utilization=0.5, queue_depth_vo=0.1, current_action=Action.EDCA,
        num_sta=16, num_pedca=4, num_active_sta=active,
    )


def test_online_update_and_learn_batch_use_the_same_rule():
    rng = random.Random(5)
    online = MenuQPolicy(MENU_K8, alpha=0.1, gamma=0.9, q_init=-7.0, epsilon=0.5, seed=2, alpha_schedule="visit")
    batch = MenuQPolicy(MENU_K8, alpha=0.1, gamma=0.9, q_init=-7.0, alpha_schedule="visit")
    obs = [_obs(rng.uniform(1_000, 9_000), rng.uniform(3_000, 30_000), rng.uniform(0, 0.3)) for _ in range(400)]
    transitions = []
    for o, nxt in zip(obs, obs[1:]):
        action = MENU_K8.index_of(online.select(o))
        reward = rng.uniform(-2.0, 0.0)
        online.update(reward, nxt)
        transitions.append(Transition(ObsFeatures(o.mean_latency_us, o.tail_latency_us, o.collision_rate, 8.0), action,
                                      reward, ObsFeatures(nxt.mean_latency_us, nxt.tail_latency_us, nxt.collision_rate, 8.0)))
    batch.learn_batch(transitions)
    assert online.q == batch.q and online.visits == batch.visits and max(max(c) for c in online.visits.values()) > 10


# ======================================================================
# 5. 체크포인트
# ======================================================================
def test_checkpoint_round_trip_continues_the_visit_counts(tmp_path):
    ts = _random_transitions(3000, seed=11)
    whole = _v3(alpha_schedule="visit")
    whole.learn_batch(ts)
    first = _v3(alpha_schedule="visit")
    first.learn_batch(ts[:1200])
    path = first.save(tmp_path / "round_001.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["alpha_schedule"] == "visit" and data["format"] == "menu-q/3"
    resumed = load_menu_policy(path, feature_set="v3", active_pedca="capable")
    assert resumed.alpha_schedule == "visit" and resumed.q == first.q and resumed.visits == first.visits
    resumed.learn_batch(ts[1200:])
    assert json.dumps(resumed.to_dict()) == json.dumps(whole.to_dict())
    # 스냅샷(워커)도 같은 키를 싣고 돌아온다
    snap = policy_from_snapshot(json.loads(json.dumps(whole.snapshot())), seed=1, epsilon=0.2)
    assert snap.alpha_schedule == "visit" and snap.q == whole.q


def test_old_checkpoint_without_the_key_is_const_and_unknown_values_are_refused(tmp_path):
    ts = _random_transitions(1500, seed=13)
    visit = _v3(alpha_schedule="visit")
    visit.learn_batch(ts[:700])
    old = visit.to_dict()
    del old["alpha_schedule"]                                   # 작업 묶음 3까지의 체크포인트 모양
    restored = MenuQPolicy.from_dict(old)
    assert restored.alpha_schedule == "const"
    const = _v3()
    const.q = {s: list(r) for s, r in restored.q.items()}
    const.visits = {s: list(c) for s, c in restored.visits.items()}
    restored.learn_batch(ts[700:])
    const.learn_batch(ts[700:])
    assert restored.q == const.q and "alpha_schedule" not in restored.to_dict()
    for bad in ("Visit", "1/n", None):
        with pytest.raises(ValueError, match="alpha_schedule"):
            MenuQPolicy.from_dict({**visit.to_dict(), "alpha_schedule": bad})
    with pytest.raises(ValueError, match="결정 87"):
        MenuQPolicy(alpha_schedule="harmonic")


# ======================================================================
# 6. 학습 스크립트 — 기본·명시값·거부·--resume
# ======================================================================
def test_cli_defaults_explicit_values_and_dqn_refusal():
    s3 = _cfg(["--scenario", "s3train"])
    assert s3["alpha_schedule"] == "visit" and s3["policy"]["alpha"] == 0.1
    assert tm.make_policy(s3).alpha_schedule == "visit"
    assert _cfg(["--scenario", "s3train", "--algo", "tabq", "--alpha-schedule", "visit"]) == s3
    # 명시값 존중 — 시범 1 재현·옛 결과 이어 달리기
    pilot1 = _cfg(["--scenario", "s3train", "--menu", "v2-be", "--q-init", "-37", "--active-pedca", "member",
                   "--alpha-schedule", "const"])
    assert pilot1["alpha_schedule"] == "const" and tm.make_policy(pilot1).alpha_schedule == "const"
    # s1s2 기본은 그대로, 명시하면 visit도 받는다
    assert _cfg([])["alpha_schedule"] == "const" and tm.make_policy(_cfg([])).alpha_schedule == "const"
    assert _cfg(["--alpha-schedule", "visit"])["alpha_schedule"] == "visit"
    # DQN: Adam 학습률 — 기본 const, visit은 거부(어느 시나리오든), const 명시는 받는다
    assert _cfg(["--scenario", "s3train", "--algo", "dqn"])["alpha_schedule"] == "const"
    assert _cfg(["--algo", "dqn", "--alpha-schedule", "const"])["alpha_schedule"] == "const"
    for argv in (["--algo", "dqn", "--alpha-schedule", "visit"],
                 ["--scenario", "s3train", "--algo", "dqn", "--alpha-schedule", "visit"],
                 ["--alpha-schedule", "harmonic"]):
        with pytest.raises(SystemExit):
            tm.parse_args(argv)
    # 시범 2 명령(결정 88)의 인자 그대로 — 기본과 같은 설정이고 길이만 다르다
    pilot2 = _cfg(["--scenario", "s3train", "--algo", "tabq", "--seed", "1", "--worker-python", "pypy3", "--workers", "10",
                   "--episodes", "10", "--rounds", "100", "--validate-every", "5", "--menu", "v2-be-off", "--q-init", "-24",
                   "--active-pedca", "capable", "--alpha-schedule", "visit"])
    assert (pilot2["rounds_requested"], pilot2["validation"]["every"], pilot2["alpha_schedule"]) == (100, 5, "visit")
    assert "visit" in tm.dry_run_text(pilot2, list(range(1, 4)), 10, Path("/nonexistent"))


def test_resume_refuses_a_different_schedule_and_old_configs_read_as_const():
    assert "alpha_schedule" in tm.RESUME_KEYS and tm.CONFIG_DEFAULTS["alpha_schedule"] == "const"
    visit = _cfg(["--scenario", "s3train"])
    const = _cfg(["--scenario", "s3train", "--alpha-schedule", "const"])
    for a, b in ((visit, const), (const, visit)):
        with pytest.raises(ValueError, match="--resume.*alpha_schedule"):
            tm._check_resume(a, b)
    # 작업 묶음 3까지의 config.json(키 없음 = const): --alpha-schedule const면 이어지고, s3train의 새 기본(visit)은 거부
    old = {k: v for k, v in const.items() if k != "alpha_schedule"}
    tm._check_resume(const, old)
    with pytest.raises(ValueError, match="alpha_schedule: 'const' → 'visit'"):
        tm._check_resume(visit, old)
    # s1s2·DQN의 옛 결과는 아무것도 주지 않아도 이어진다(둘 다 const)
    for argv in ([], ["--algo", "dqn"], ["--scenario", "s3train", "--algo", "dqn"]):
        cfg = _cfg(argv)
        tm._check_resume(cfg, {k: v for k, v in cfg.items() if k != "alpha_schedule"})


def test_resume_refuses_a_checkpoint_learned_with_another_schedule(tmp_path):
    out = tmp_path / "run"
    (out / tm.CHECKPOINT_DIR).mkdir(parents=True)
    cfg = _cfg(["--scenario", "s3train"])                       # visit
    (out / tm.CONFIG_JSON).write_text(json.dumps(cfg))
    # 설정(메뉴·기준·q_init)은 같고 일정만 다른 체크포인트를 손으로 만든다
    MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", q_init=-24.0, active_pedca="capable").save(
        tm.checkpoint_path(out, "tabq", 1))
    cols = tm.curve_columns(MENU_V2_BE_OFF, "s3train")
    with (out / tm.CURVE_CSV).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerow({c: (1 if c == "round" else "") for c in cols})
    with pytest.raises(ValueError, match="--resume.*학습률 일정"):
        tm.train(cfg, out, resume=True, log=lambda m: None)


# ======================================================================
# 7. 워커 스냅샷
# ======================================================================
def _tiny_jobs(snapshot, n=3, eps=0.5):
    """S1 4대 160 B 0.3 s(창 50 ms) — 작업 5의 S1 경로를 워커 JSON으로(`tests/test_menu_worker.py`와 같은 축소판)."""
    _, args = tm.parse_args(["--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50", "--stas", "4"])
    cfg = tm.build_config(args)
    tasks = [EpisodeTask(round=1, worker=w, kind="S1", num_sta=4, sim_seed=100_000 + 1_000 + w, explore_seed=40 + w)
             for w in range(n)]
    return [job_json(i, t, tm.scenario_params(t, cfg), snapshot, eps) for i, t in enumerate(tasks)]


def _strip(result):
    return dict(fingerprint=result["fingerprint"], modes=result["modes"],
                transitions=[(repr(tuple(t.features)), t.action, repr(t.reward), repr(tuple(t.next_features)))
                             for t in result["transitions"]])


def _serve(lines):
    out = io.StringIO()
    serve(scenario_from_params, stdin=io.StringIO("\n".join(lines) + "\n\n"), stdout=out)
    return [_strip(result_from_json(json.loads(line))) for line in out.getvalue().splitlines()]


def _pool(python, lines):
    pool = ExternalWorkerPool(python, 2, WORKER, cwd=str(REPO))
    try:
        return [_strip(result_from_json(r)) for r in pool.map(lines)]
    finally:
        pool.close()


def test_worker_snapshots_with_the_new_key_run_and_do_not_depend_on_the_schedule():
    ts = [Transition(ObsFeatures(3_000.0, 7_000.0, 0.07, 4.0), a, -0.5 - 0.1 * a, ObsFeatures(3_000.0, 7_000.0, 0.07, 4.0))
          for a in range(8)] * 3
    visit = MenuQPolicy(MENU_K8, seed=3, alpha_schedule="visit")
    visit.learn_batch(ts)
    const_same_q = MenuQPolicy(MENU_K8, seed=3)
    const_same_q.q = {s: list(r) for s, r in visit.q.items()}
    const_same_q.visits = {s: list(c) for s, c in visit.visits.items()}
    snap_v, snap_c = visit.snapshot(), const_same_q.snapshot()
    assert snap_v["alpha_schedule"] == "visit" and "alpha_schedule" not in snap_c
    a = _serve(_tiny_jobs(snap_v))
    b = _serve(_tiny_jobs(snap_c))
    assert a == b and len(a) == 3 and all(r["transitions"] for r in a)   # 워커는 학습하지 않는다 — 같은 Q표면 같은 에피소드
    assert _pool(sys.executable, _tiny_jobs(snap_v)) == a
    if PYPY:
        assert _pool(PYPY, _tiny_jobs(snap_v)) == a                      # PyPy 워커도 새 키를 받는다(결정 43 ④, 비트 동일)


# ======================================================================
# 8. 축소판 학습 — 기록과 이어 달리기
# ======================================================================
TINY = ["--rounds", "2", "--episodes", "3", "--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50",
        "--stas", "4,8", "--s2-fraction", "0", "--menu", "v2-be", "--eps-start", "0.9", "--eps-min", "0.5",
        "--alpha-schedule", "visit", "--workers", "1"]


def _rows(out, name):
    return [{k: v for k, v in r.items() if "wall" not in k and k not in ("elapsed_s", "learn_s")}
            for r in csv.DictReader((out / name).open(encoding="utf-8"))]


def test_tiny_visit_run_records_the_schedule_and_resume_equals_one_shot(tmp_path, capsys):
    whole, split = tmp_path / "whole", tmp_path / "split"
    assert tm.main(TINY + ["--out", str(whole)], log=lambda m: None) == 0
    assert tm.main([*TINY[:1], "1", *TINY[2:], "--out", str(split)], log=lambda m: None) == 0
    assert tm.main(TINY + ["--out", str(split), "--resume"], log=lambda m: None) == 0
    text = capsys.readouterr().out
    assert "max(1/n, 0.1)" in text                                  # curve.md 머리
    cfg = json.loads((whole / "config.json").read_text(encoding="utf-8"))
    assert cfg["alpha_schedule"] == "visit"
    for name in ("round_001.json", "round_002.json"):
        assert json.loads((whole / "checkpoints" / name).read_text(encoding="utf-8"))["alpha_schedule"] == "visit"
    assert (whole / "final.json").read_text(encoding="utf-8") == (split / "final.json").read_text(encoding="utf-8")
    assert _rows(whole, "transitions.csv") == _rows(split, "transitions.csv")
    final = MenuQPolicy.load(whole / "final.json")
    assert final.alpha_schedule == "visit" and final.updates == len(_rows(whole, "transitions.csv"))
    with pytest.raises(SystemExit):                                  # 일정을 바꿔 이어 달리기는 거부
        tm.main([*TINY[:-4], "--alpha-schedule", "const", "--workers", "1", "--out", str(split), "--resume", "--rounds", "3"],
                log=lambda m: None)
    capsys.readouterr()
    assert MENU_V2_BE.to_dict() == cfg["menu"]
