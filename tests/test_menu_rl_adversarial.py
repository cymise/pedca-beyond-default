"""메뉴 RL(작업 5, 커밋 24da4e4 + 관측 특징 v2 86b73ff)의 적대적 검증 — "깨뜨리기" 패스 (AGENTS.md §2-9).

보고된 결과(밤샘 30라운드 학습 `tabq_v2`·`dqn`, 평가 `eval_v2`)를 바꿀 수 있는 결함을 먼저 찾고, 그다음 결과에는
닿지 않는 경계·오류 경로를 본다. 결과를 바꾸는 결함은 고치지 않고 `xfail(strict=True)`로 남기는 규칙이었는데, 이번
패스에서는 **그런 결함이 나오지 않았다** — 아래 1·2절은 "없다"를 테스트로 고정한 것이다. 3절 이후의 "고침" 표시는
결과에 닿지 않는 결함을 고친 것이다(기존 v1 정책 동작·체크포인트·밤샘 결과와 비트 동일).

  1. **밤샘 결과의 내부 정합**(로컬 결과가 있을 때만 — git 밖): transitions.csv를 다시 먹이면 30라운드의 체크포인트가
     TabularQ·DQN 모두 비트 동일하게 재생된다(마스터 갱신 = 문서의 식), 보상 = 다음 창 관측의 env 보상(창 정렬),
     s′(k) = s(k+1)(한 칸 밀림 없음), 에피소드당 전이 17개, 시뮬레이션·탐색 seed = `round_plan`, 평가 결정 로그 = 체크포인트의
     greedy 재생, P1·P2의 적용 창, 평가 표의 숫자 = phases.csv에서 다시 계산한 값.
  2. **학습·평가 seed 누출 없음**: 학습 시뮬레이션 seed(≥ 101,000)는 평가 seed 1–5·실험 6 seed와 겹치지 않는다.
     라운드 0·음수와 라운드당 에피소드 > 1,000(seed가 다음 라운드와 겹침)은 이제 거부한다(고침).
  3. **TD 목표·에피소드 끝**: 마지막 전이는 `final_obs`로 부트스트랩하고 에피소드끼리 잇지 않는다. 보상 = s′의 보상.
     TD 목표의 max는 미시도 행동(q_init)도 포함한다(설계 — 평가 모드의 "시도한 행동 중"과 다르다는 메모를 고정).
  4. **평가 모드는 난수를 쓰지 않는다**(TabularQ·DQN, 미방문 상태 포함).
  5. **체크포인트 손상 거부**(고침): TabularQ Q표의 NaN·inf, 음수 방문 수, Q 행이 없는 방문 상태.
  6. **DQN 입력 검사**(고침): 메뉴 밖 행동(특히 음수 인덱스 −1은 조용히 마지막 행동으로 학습됐다), 잘못된 steps·특징 폭은
     버퍼를 건드리지 않고 거부, NaN q_init 거부. DQN의 이어 달리기(`--resume`) = 한 번에 달리기, 프로세스 수 무관.
  7. **학습 스크립트 인자**(고침): 첫 라운드 시뮬레이션이 다 끝난 뒤(분 단위)에야 터지던 `--sweeps 0`·`--dqn-steps −1`,
     config.json을 쓴 뒤에 터지던 정책 인자(γ > 1, NaN q_init, DQN 크기 0)를 실행 전에 거부. `--resume`이 코드 상수
     (seed 기준·S2 구성·warm-up·VO 크기·보상 가중치)의 변경을 거부하고, 이어 달린 커밋을 config.json에 남긴다.
  8. **평가 기준선의 메뉴**(고침): P1-M3·P2는 체크포인트 메뉴에서 이름으로 행동을 꺼낸다 — 이름이 결정 14와 다른
     조합을 가리키는 메뉴는 거부.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import math
import pickle
import statistics
import sys
from pathlib import Path

import numpy as np
import pytest

from pedca_sim.agent import MENU_K8, ActionMenu, MenuQPolicy, RewardWeights, load_menu_policy, policy_from_snapshot
from pedca_sim.agent.menu_dqn import MenuDQNPolicy
from pedca_sim.agent.menu_rl import ObsFeatures, Transition, features_from_log, transitions_from_records
from pedca_sim.agent.menu_train import (
    SEED_STRIDE,
    SIM_SEED_BASE,
    collect_episode,
    round_plan,
    scenario_for,
)
from pedca_sim.harness import PolicySpec, observation_from_log, run_episode, s2_intel
from pedca_sim.harness.report import mean_ci95, t_critical_95

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
RESULTS = EXPERIMENTS / "results" / "menu_rl"


def _load(name: str):
    """`experiments/`는 패키지가 아니다 — 파일에서 적재하고 이름으로 등록한다(다른 테스트 파일과 같은 규칙)."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")
em = _load("eval_menu_rl")


def _quiet(_msg: str) -> None:
    pass


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _results_dir(name: str) -> Path:
    """로컬 결과(git 밖)가 없으면 건너뛴다 — seed 고정이라 README의 명령으로 다시 만들 수 있다."""
    path = RESULTS / name
    if not (path / "config.json").is_file() and not (path / "summary.md").is_file():
        pytest.skip(f"{path} 가 없다 — 밤샘 결과(git 밖)가 있는 기계에서만 비교한다")
    return path


def _features(row: dict, prefix: str) -> ObsFeatures:
    return ObsFeatures(
        float(row[f"{prefix}_mean_us"]), float(row[f"{prefix}_tail_us"]), float(row[f"{prefix}_coll"]),
        float(row[f"{prefix}_active"]),
    )


def _transitions_by_round(rows: list[dict]) -> dict[int, list[Transition]]:
    out: dict[int, list[Transition]] = {}
    for row in rows:
        out.setdefault(int(row["round"]), []).append(
            Transition(_features(row, "s"), int(row["action"]), float(row["reward"]), _features(row, "s2"))
        )
    return out


def _env_reward(f: ObsFeatures) -> float:
    """`RewardWeights().compute`와 같은 식을 특징에서 — 식 (15), 지연 NaN은 정규화 1.0."""
    w = RewardWeights()
    mean = f.mean_latency_us / w.latency_scale
    tail = f.tail_latency_us / w.latency_scale
    mean = mean if math.isfinite(mean) else 1.0
    tail = tail if math.isfinite(tail) else 1.0
    return -(w.w_mean * mean + w.w_tail * tail + w.w_collision * f.collision_rate)


# ======================================================================
# 1. 밤샘 결과의 내부 정합 (로컬 결과가 있을 때만)
# ======================================================================
def test_overnight_tabq_checkpoints_replay_bit_exactly_from_transitions():
    """transitions.csv를 워커 → 창 순서로 다시 먹이면 라운드마다 체크포인트의 Q표·방문 수가 그대로 나온다.

    마스터 갱신이 문서의 식 (14)(α·γ·q_init = config.json, sweeps 1)이고, 라운드 r의 스냅샷이 라운드 r−1 체크포인트라는 뜻이다.
    """
    out = _results_dir("tabq_v2")
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    rows = _rows(out / "transitions.csv")
    order = sorted(rows, key=lambda r: (int(r["round"]), int(r["worker"]), int(r["step"])))
    assert order == rows  # CSV 순서 = 마스터가 반영한 순서
    policy = tm.make_policy(cfg)
    by_round = _transitions_by_round(rows)
    assert sorted(by_round) == list(range(1, cfg["rounds_requested"] + 1))
    for r, transitions in sorted(by_round.items()):
        tm.learn(policy, cfg, transitions, r)
        saved = json.loads(tm.checkpoint_path(out, "tabq", r).read_text(encoding="utf-8"))
        mine = policy.to_dict()
        assert mine["q"] == saved["q"] and mine["visits"] == saved["visits"], f"라운드 {r}"
    final = json.loads((out / "final.json").read_text(encoding="utf-8"))
    assert final["q"] == policy.to_dict()["q"] and final["updates"] == len(rows)


def test_overnight_dqn_checkpoints_replay_bit_exactly_from_transitions():
    """DQN도 같다 — 라운드마다 (seed, r)에서 유도한 미니배치 난수, 경사 스텝 200, 타깃 동기 50 스텝."""
    out = _results_dir("dqn")
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    policy = tm.make_policy(cfg)
    by_round = _transitions_by_round(_rows(out / "transitions.csv"))
    for r, transitions in sorted(by_round.items()):
        tm.learn(policy, cfg, transitions, r)
        if r in (1, len(by_round)):
            saved = MenuDQNPolicy.load(tm.checkpoint_path(out, "dqn", r))
            for mine, theirs in zip(policy.online.params() + policy.target.params(),
                                    saved.online.params() + saved.target.params()):
                assert np.array_equal(mine, theirs), f"라운드 {r}"
            assert policy.train_steps_done == saved.train_steps_done == 200 * r
    final = MenuDQNPolicy.load(out / "final.npz")
    q = final.online.forward(final.vectors([t.features for ts in by_round.values() for t in ts]))
    assert np.isfinite(q).all() and -8.0 < q.min() and q.max() < -4.0  # 값 폭주 없음 (보상 ≈ −0.6의 할인 합 ≈ −6)


@pytest.mark.parametrize("name", ["tabq_v2", "dqn"])
def test_overnight_transitions_are_window_aligned_and_use_the_planned_seeds(name):
    """보상 = s′(그 행동이 다스린 창)의 env 보상, s′(k) = s(k+1), 에피소드당 결정 17회, seed = `round_plan`."""
    out = _results_dir(name)
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    rows = _rows(out / "transitions.csv")
    episodes: dict[tuple[int, int], list[dict]] = {}
    for row in rows:
        episodes.setdefault((int(row["round"]), int(row["worker"])), []).append(row)
    assert len(episodes) == cfg["rounds_requested"] * cfg["episodes_per_round"]
    for (r, w), steps in episodes.items():
        assert [int(s["step"]) for s in steps] == list(range(17))  # 18 s ÷ 1 s 창 − 창 0
        for a, b in zip(steps, steps[1:]):
            assert _features(a, "s2") == _features(b, "s")
        for s in steps:
            assert float(s["reward"]) == _env_reward(_features(s, "s2"))  # 정확히 같다 (같은 식)
            assert all(math.isfinite(v) for v in _features(s, "s"))  # 1144r1에서 VO 표본 없는 창은 없었다
    planned = {}
    for r in range(1, cfg["rounds_requested"] + 1):
        for t in round_plan(cfg["seed"], r, cfg["episodes_per_round"], cfg["stas"], cfg["s2_fraction"]):
            planned[(t.round, t.worker)] = t
    for row in _rows(out / "episodes.csv"):
        task = planned[(int(row["round"]), int(row["worker"]))]
        assert int(row["sim_seed"]) == task.sim_seed and int(row["explore_seed"]) == task.explore_seed
        assert row["kind"] == task.kind and (row["num_sta"] or None) == (None if task.num_sta is None else str(task.num_sta))
        assert int(row["rejections"]) == 0
    sim_seeds = {t.sim_seed for t in planned.values()}
    assert len(sim_seeds) == len(planned)
    assert sim_seeds.isdisjoint(em.SEEDS) and min(sim_seeds) > max(em.SEEDS)


#: eval_v2가 평가한 체크포인트의 다이제스트 (`tests/test_obs_features_v2.py`와 같은 값) — 다시 학습해 바뀌었으면 건너뛴다.
_EVALUATED = {"tabq_v2/final.json": "e57e20ae2b38114ceda6fc4bee8ca3ec78513931ffd970b3ce5124aa354b1593",
              "dqn/final.npz": "5f57554c37b4ee3e6ef31d47eb0630e237d0de7298bec27c6de70e15ba3caa37"}


def test_overnight_evaluation_logs_replay_from_the_checkpoints():
    """eval_v2의 결정 로그 = 로컬 체크포인트의 greedy 재생(행동·근거 문자열 전부), P1·P2의 적용 창, seed 짝."""
    out = _results_dir("eval_v2")
    for rel, sha in _EVALUATED.items():
        path = RESULTS / rel
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            pytest.skip(f"{rel} 가 없거나 eval_v2가 평가한 파일이 아니다")
    tabq = RESULTS / "tabq_v2" / "final.json"
    dqn = RESULTS / "dqn" / "final.npz"
    learned = {"P3-menuQ": load_menu_policy(tabq, greedy=True), "P8-DQN": load_menu_policy(dqn, greedy=True)}
    expected_p2 = {sc.spec.name: sc.p2_plan for sc in em.build_scenarios()}
    replayed = 0
    for scenario_dir in sorted(p for p in out.iterdir() if p.is_dir()):
        seeds_by_policy: dict[str, set[int]] = {}
        for path in sorted((scenario_dir / "decisions").glob("*.jsonl")):
            _, policy_name, seed = path.stem.split("__")
            seeds_by_policy.setdefault(policy_name, set()).add(int(seed))
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
            applied = [(rec["window"], MENU_K8.name_of(MENU_K8.index_of(rec["action"])))
                       for rec in records if rec.get("action") is not None]
            if policy_name in learned:
                policy = learned[policy_name]
                for rec in records:
                    if not rec["decided"]:
                        continue
                    action = policy.select(observation_from_log(rec["obs"]))
                    assert MENU_K8.index_of(action) == MENU_K8.index_of(rec["action"])
                    assert rec["rationale"] == policy.last_rationale and policy.last_mode == "greedy"
                    assert rec["applied"] and rec["rejection"] is None
                    replayed += 1
            elif policy_name == "P1-M3":
                assert applied == [(1, "M3")]  # 첫 결정(창 1)에 한 번
            elif policy_name == "P2":
                # 예약 at_us → 창 경계 시각이 at_us 이상인 첫 창 (창 1 s, at 0은 첫 결정 = 창 1)
                plan = [(max(1, at // 1_000_000), item) for at, item in expected_p2[scenario_dir.name]]
                assert applied == plan
            else:
                assert policy_name == "P0" and applied == []
        assert seeds_by_policy and all(s == set(em.SEEDS) for s in seeds_by_policy.values())  # 전 정책이 같은 seed
    assert replayed == 2 * 5 * 5 * 17  # 정책 2 × 시나리오 5 × seed 5 × 결정 17


def test_overnight_evaluation_tables_recompute_from_phase_rows():
    """summary.md (a)의 mean ± CI95(t = 2.776, n = 5)와 (b)의 paired 격차가 phases.csv에서 다시 계산한 값과 같다."""
    out = _results_dir("eval_v2")
    summary = (out / "summary.md").read_text(encoding="utf-8")
    assert t_critical_95(4) == 2.776
    checked = 0
    for scenario_dir in sorted(p for p in out.iterdir() if p.is_dir()):
        data: dict[str, dict[str, dict[int, float]]] = {}
        for row in _rows(scenario_dir / "phases.csv"):
            data.setdefault(row["phase"], {}).setdefault(row["policy"], {})[int(row["seed"])] = (
                float(row["worst_vo_p95_us"]) * 1e-3)
        steady = data["steady"]
        cells = []
        for policy in ("P0", "P1-M3", "P2", "P3-menuQ", "P8-DQN"):
            stats = mean_ci95([steady[policy][s] for s in em.SEEDS])
            half = statistics.stdev(steady[policy].values()) * 2.776 / math.sqrt(5)
            assert stats["ci95_half"] == pytest.approx(half, rel=1e-12)
            cells.append(f"{stats['mean']:.2f} ± {stats['ci95_half']:.2f}")
        for policy, cell in zip(("P0", "P1-M3", "P2", "P3-menuQ", "P8-DQN"), cells):
            assert any(line.startswith(f"| {policy} |") and cell in line for line in summary.splitlines()), (
                scenario_dir.name, policy, cell)
        for learned in ("P3-menuQ", "P8-DQN"):
            diffs = [steady[learned][s] - steady["P1-M3"][s] for s in em.SEEDS]
            stats = mean_ci95(diffs)
            cell = f"{stats['mean']:+.2f} [{stats['ci95_low']:+.2f}, {stats['ci95_high']:+.2f}]"
            assert any(line.startswith(f"| {learned} − P1-M3 |") and cell in line for line in summary.splitlines())
            checked += 1
    assert checked == 10


# ======================================================================
# 2. 학습·평가 seed 누출
# ======================================================================
def test_training_simulation_seeds_never_meet_the_evaluation_seeds():
    """기본 설정(seed 0, 30라운드 × 8)의 학습 seed는 전부 다르고, 평가 seed 1–5·실험 6 seed 1–5보다 위다."""
    s2_oracle = _load("s2_oracle")
    seeds = [t.sim_seed for r in range(1, tm.ROUNDS + 1) for t in round_plan(0, r, tm.EPISODES_PER_ROUND)]
    assert len(set(seeds)) == len(seeds) == tm.ROUNDS * tm.EPISODES_PER_ROUND
    assert min(seeds) == SIM_SEED_BASE + SEED_STRIDE
    assert set(seeds).isdisjoint(em.SEEDS) and set(seeds).isdisjoint(s2_oracle.SEEDS)
    # 라운드당 에피소드가 상한(1,000)이어도 라운드 사이에 겹치지 않는다
    wide = [t.sim_seed for r in (1, 2) for t in round_plan(0, r, SEED_STRIDE, s2_fraction=0.0)]
    assert len(set(wide)) == len(wide)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"round_number": 0}, "라운드 번호"),
        ({"round_number": -100}, "라운드 번호"),  # 고치기 전: seed 0–7 — 평가 seed 1–5와 겹쳤다
        ({"round_number": True}, "라운드 번호"),
        ({"episodes": SEED_STRIDE + 1}, "겹친다"),  # 고치기 전: 라운드 r 워커 1,000 = 라운드 r+1 워커 0
        ({"episodes": True}, "에피소드"),
    ],
)
def test_round_plan_refuses_plans_whose_seeds_could_collide(kwargs, match):
    """(고침) 라운드 0·음수, 라운드당 에피소드 > `SEED_STRIDE`는 seed 규칙이 깨지므로 거부한다."""
    args = {"seed": 0, "round_number": 1, "episodes": 8, **kwargs}
    with pytest.raises(ValueError, match=match):
        round_plan(**args)


def test_s4_is_held_out_from_training():
    """평가의 S4(STA 6·10·14, 16 → 8 → 16)는 학습 분포(S1 STA 4·8·12·16, S2 8 → 16 → 8)에 없다."""
    train_keys = {t.scenario_key for r in range(1, 31) for t in round_plan(0, r, 8)}
    assert train_keys == {"S2", "S1-4", "S1-8", "S1-12", "S1-16"}
    s4 = [sc for sc in em.build_scenarios() if sc.key.startswith("S4")]
    assert [sc.phase_stas for sc in s4] == [(6,), (10,), (14,), (16, 8, 16)]
    assert not set(em.S4_STATIC_STAS) & set(tm.STAS) and em.S4_REVERSED_STAS != em.S2_STAS


# ======================================================================
# 3. TD 목표·에피소드 끝·보상 정렬 (실제 하네스 에피소드)
# ======================================================================
TINY_S2 = s2_intel(((8, 100_000), (16, 100_000), (8, 100_000)), window_us=50_000, warmup_windows=1)


def _tiny_episode(seed: int):
    spec = PolicySpec("q", lambda: MenuQPolicy(seed=seed, epsilon=0.5), learn=False)
    return run_episode(TINY_S2, spec, seed)


def test_transitions_end_with_final_obs_and_never_chain_two_episodes():
    """마지막 전이의 s′ = 그 에피소드의 `final_obs`(잘림 → 부트스트랩), 다음 에피소드의 첫 관측이 아니다.

    보상은 s′(그 행동이 다스린 창)의 env 보상이고, 결정 k의 s는 창 k−1의 관측(창 0은 기본값으로 돈다)이다.
    """
    eps = [_tiny_episode(seed) for seed in (101, 202)]
    chains = [transitions_from_records(ep.decisions, ep.final_obs, MENU_K8) for ep in eps]
    for ep, chain in zip(eps, chains):
        decided = [rec for rec in ep.decisions if rec["decided"]]
        assert len(chain) == len(decided) == 5
        assert chain[-1].next_features == features_from_log(ep.final_obs)
        for k, (rec, t) in enumerate(zip(decided, chain)):
            assert t.features == features_from_log(rec["obs"])
            assert t.reward == rec["reward"] == _env_reward(t.next_features)
            assert rec["obs"]["window_index"] == rec["window"] - 1
    assert chains[0][-1].next_features != chains[1][0].features
    # 두 에피소드를 이어 붙여 학습해도 에피소드 1의 마지막 갱신은 자기 final_obs 상태로 부트스트랩한다
    q = MenuQPolicy(q_init=-6.0)
    s_final = q.state_of(chains[0][-1].next_features)
    q.q[s_final] = [-1.0] * len(MENU_K8)  # 표시: 이 상태의 max = −1
    last = chains[0][-1]
    before = q.q_values(last.features)[last.action]
    q.learn_batch(chains[0][-1:])
    after = q.q_values(last.features)[last.action]
    assert after == pytest.approx(before + q.alpha * (last.reward + q.gamma * -1.0 - before))


def test_the_td_target_maxes_over_untried_actions_too():
    """설계 고정(메모): 학습의 TD 목표 max는 미시도 행동의 q_init도 포함하고, 평가 모드는 시도한 행동만 고른다.

    시도한 행동이 전부 q_init보다 나쁜 상태 s′에서는 목표가 q_init으로 부풀려진다(밤샘 tabq_v2 최종 표에서 46 상태 중 3).
    식 (14)·DESIGN-agent-policy §7.4 그대로라 결함이 아니다 — 평가 규칙과의 차이를 남겨 둔다.
    """
    q = MenuQPolicy(q_init=-6.0, alpha=1.0, gamma=0.9)
    s, s2 = (0, 0, 0), (1, 1, 1)
    q.td_update(s2, 0, -0.9, s2)  # s′에서 시도한 행동 0: Q = −0.9 + 0.9·(−6) = −6.3 < q_init
    assert q.q[s2][0] == pytest.approx(-6.3)
    q.td_update(s, 1, -0.5, s2)
    assert q.q[s][1] == pytest.approx(-0.5 + 0.9 * -6.0)  # max는 미시도 행동의 −6
    assert q._eval_choice(ObsFeatures(2_700.0, 7_000.0, 0.07, 8.0)) == (0, "greedy")  # (1, 1, 1) — 평가: 시도한 0


def test_collect_episode_rewards_are_the_window_rewards():
    """워커 경로(`collect_episode`)의 전이도 보상 = s′의 env 보상, 에피소드 안에서 s′(k) = s(k+1)."""
    task = round_plan(0, 1, 1)[0]
    sc = scenario_for(task, episode_us=300_000, phase_us=100_000, window_us=50_000)
    res = collect_episode((task, sc, MenuDQNPolicy(seed=3).snapshot(), 0.3))
    chain = res["transitions"]
    assert len(chain) == 5 and res["rejections"] == 0
    assert all(t.reward == _env_reward(t.next_features) for t in chain)
    assert all(a.next_features == b.features for a, b in zip(chain, chain[1:]))


# ======================================================================
# 4. 평가 모드는 난수를 쓰지 않는다
# ======================================================================
class _NoRandom:
    def __getattr__(self, name):
        raise AssertionError(f"평가 모드가 난수({name})를 썼다")


def test_greedy_mode_never_touches_the_rng_even_for_unseen_states():
    q = MenuQPolicy(seed=1)
    q.td_update((1, 1, 1), 2, -0.5, (1, 1, 1))
    frozen = MenuQPolicy.from_dict(q.to_dict(), greedy=True)
    frozen.rng = _NoRandom()
    seen = ObsFeatures(2_700.0, 7_000.0, 0.07, 8.0)  # (1, 1, 1)
    unseen = ObsFeatures(float("nan"), float("nan"), 0.2, 8.0)  # (3, 3, 3) — VO 표본이 없는 창
    assert frozen.choose(seen) == (2, "greedy") and frozen.choose(unseen) == (2, "unseen")
    dqn = policy_from_snapshot(MenuDQNPolicy(seed=4).snapshot(), greedy=True)
    dqn.rng = _NoRandom()
    first = [dqn.choose(f) for f in (seen, unseen)]
    assert first == [dqn.choose(f) for f in (seen, unseen)] and all(m == "greedy" for _, m in first)


def test_dqn_snapshot_survives_pickle_bit_exactly():
    """워커(spawn)로 가는 DQN 스냅샷 → pickle → 정책의 Q값이 원본과 비트 동일하다."""
    src = MenuDQNPolicy(seed=11)
    rng = np.random.default_rng(0)
    batch = [Transition(ObsFeatures(*x), int(a), -0.6, ObsFeatures(*x)) for x, a in
             zip(rng.uniform([2000, 5000, 0.05, 4], [4000, 10000, 0.1, 16], size=(64, 4)), rng.integers(0, 8, 64))]
    src.learn_batch(batch, steps=20, rng=np.random.default_rng(1))
    clone = pickle.loads(pickle.dumps(policy_from_snapshot(src.snapshot(), greedy=True)))
    for t in batch:
        assert clone.q_values(t.features) == src.q_values(t.features)


# ======================================================================
# 5. TabularQ 체크포인트 손상 거부 (고침)
# ======================================================================
def _small_table() -> dict:
    q = MenuQPolicy(seed=1)
    q.td_update((0, 0, 0), 1, -0.5, (1, 1, 1))
    return json.loads(json.dumps(q.to_dict()))


@pytest.mark.parametrize(
    "corrupt, match",
    [
        (lambda d: d["q"]["0,0,0"].__setitem__(1, float("nan")), "유한하지 않은"),
        (lambda d: d["q"]["1,1,1"].__setitem__(0, float("inf")), "유한하지 않은"),
        (lambda d: d["visits"]["0,0,0"].__setitem__(1, -3), "음수 방문"),
        (lambda d: d["visits"].__setitem__("2,2,2", [0, 4, 0, 0, 0, 0, 0, 0]), "Q표에 없다"),
    ],
)
def test_corrupt_tabular_checkpoints_are_refused(corrupt, match):
    """(고침) 고치기 전에는 그대로 읽혀 NaN이 max·비교를 조용히 틀거나, 평가 모드에서 KeyError로 죽었다."""
    data = _small_table()
    corrupt(data)
    with pytest.raises(ValueError, match=match):
        MenuQPolicy.from_dict(data)
    assert MenuQPolicy.from_dict(_small_table()).to_dict() == _small_table()  # 정상 파일은 그대로


# ======================================================================
# 6. DQN 입력 검사·이어 달리기 (고침 + 고정)
# ======================================================================
def _t(action, reward=-0.6, width=4) -> Transition:
    f = ObsFeatures(3_000.0, 7_000.0, 0.07, 8.0) if width == 4 else (3_000.0, 7_000.0, 0.07, 8.0, 2.0, 30.0)
    return Transition(f, action, reward, f)


@pytest.mark.parametrize("action", [-1, 8, 99, True, 2.0])
def test_dqn_refuses_actions_outside_the_menu_without_touching_the_buffer(action):
    """(고침) 고치기 전: −1은 `q[rows, a]`에서 마지막 행동(M8)으로 조용히 학습됐고, 8 이상은 버퍼에 들어간 뒤 IndexError."""
    p = MenuDQNPolicy(seed=1, batch_size=1)
    with pytest.raises(ValueError, match="메뉴 범위"):
        p.learn_batch([_t(0), _t(action)], steps=1)
    assert len(p.buffer) == 0 and p.train_steps_done == 0  # 전부 아니면 무
    with pytest.raises(ValueError, match="메뉴 범위"):
        p._learn_one(_t(action))
    assert len(p.buffer) == 0
    q = MenuQPolicy()
    with pytest.raises(ValueError, match="메뉴 범위"):  # TabularQ는 원래 거부했다 — 두 정책이 같은 규칙
        q.learn_batch([_t(action)])


def test_dqn_learn_batch_checks_steps_and_widths_before_adding():
    """(고침) 고치기 전에는 전이를 버퍼에 넣은 뒤에야 steps를 검사해, 거부된 호출이 버퍼를 바꿔 놓았다."""
    p = MenuDQNPolicy(seed=1)
    with pytest.raises(ValueError, match="steps"):
        p.learn_batch([_t(0), _t(1)], steps=-1)
    with pytest.raises(ValueError, match="특징 집합"):
        p.learn_batch([_t(0), _t(1, width=6)], steps=1)
    with pytest.raises(ValueError, match="유한"):
        p.learn_batch([_t(0), _t(1, reward=float("nan"))], steps=1)
    assert len(p.buffer) == 0 and p.train_steps_done == 0
    assert p.learn_batch([_t(0), _t(np.int64(1))], steps=1)["added"] == 2  # numpy 정수 행동은 받는다


def test_dqn_refuses_a_non_finite_q_init():
    """(고침) TabularQ는 거부했지만 DQN은 받아서 출력 편향이 NaN → Q 전부 NaN → argmax가 늘 0이 됐다."""
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError, match="q_init"):
            MenuDQNPolicy(q_init=bad)
        with pytest.raises(ValueError, match="q_init"):
            MenuQPolicy(q_init=bad)


TINY_DQN = ["--algo", "dqn", "--rounds", "2", "--episodes", "2", "--episode-s", "0.3", "--phase-s", "0.1",
            "--window-ms", "50", "--stas", "4,8", "--dqn-steps", "3"]


def _dqn_config(*extra: str) -> dict:
    _, args = tm.parse_args(TINY_DQN + list(extra))
    return tm.build_config(args)


def test_dqn_resume_equals_one_run_across_worker_counts(tmp_path):
    """DQN 라운드식 학습 — 프로세스 1개로 한 번에 2라운드 = 프로세스 2개로 1라운드 + `--resume`(가중치·타깃망·Adam·버퍼·전이).

    기존 테스트는 TabularQ만 이것을 확인했다. 이어 달린 커밋은 config.json의 `resumes`에 남는다(고침).
    """
    one = tmp_path / "one"
    tm.train(_dqn_config("--workers", "1"), one, log=_quiet)
    split = tmp_path / "split"
    tm.train(_dqn_config("--workers", "2", "--rounds", "1"), split, log=_quiet)
    tm.train(_dqn_config("--workers", "2"), split, resume=True, log=_quiet)
    a, b = MenuDQNPolicy.load(one / "final.npz"), MenuDQNPolicy.load(split / "final.npz")
    for x, y in zip(a.online.params() + a.target.params(), b.online.params() + b.target.params()):
        assert np.array_equal(x, y)
    assert a.optimizer.t == b.optimizer.t == 6 and all(np.array_equal(x, y) for x, y in zip(a.optimizer.m, b.optimizer.m))
    assert np.array_equal(a.buffer.s, b.buffer.s) and len(a.buffer) == len(b.buffer) == 2 * 2 * 5
    assert (one / "transitions.csv").read_bytes() == (split / "transitions.csv").read_bytes()
    saved = json.loads((split / "config.json").read_text(encoding="utf-8"))
    assert [r["from_round"] for r in saved["resumes"]] == [2] and "git_head" in saved["resumes"][0]
    assert "resumes" not in json.loads((one / "config.json").read_text(encoding="utf-8"))


# ======================================================================
# 7. 학습 스크립트 인자 (고침)
# ======================================================================
@pytest.mark.parametrize(
    "argv",
    [
        ["--sweeps", "0"],  # 고치기 전: 첫 라운드 시뮬레이션(≈ 6분)이 끝난 뒤 learn_batch에서 ValueError
        ["--algo", "dqn", "--dqn-steps", "-1"],  # 같은 지점
        ["--gamma", "1.5"],  # 고치기 전: config.json을 쓴 뒤 make_policy에서 ValueError → 다음 실행이 --overwrite를 요구
        ["--alpha", "0"],
        ["--q-init", "nan"],
        ["--algo", "dqn", "--q-init", "nan"],
        ["--algo", "dqn", "--dqn-hidden", "0"],
        ["--algo", "dqn", "--dqn-batch", "0"],
        ["--episodes", str(SEED_STRIDE + 1)],
    ],
)
def test_bad_policy_arguments_are_refused_before_anything_is_written(argv, tmp_path):
    out = tmp_path / "x"
    for extra in (["--dry-run"], []):
        with pytest.raises(SystemExit):
            tm.main(argv + extra + ["--rounds", "1", "--out", str(out)], log=_quiet)
        assert not out.exists()


@pytest.mark.parametrize(
    "key, value",
    [("sim_seed_base", 7), ("s2_stas", [8, 12, 8]), ("warmup_windows", 2), ("vo_msdu_bytes", 1600),
     ("reward_weights", {"w_mean": 1.0, "w_tail": 2.0, "w_collision": 1.0, "latency_scale": 16000.0})],
)
def test_resume_refuses_when_a_code_constant_changed(key, value, tmp_path):
    """(고침) seed 기준·S2 구성·warm-up·VO 크기·보상 가중치는 CLI가 아니라 코드 상수다 — 이어 달리는 코드에서 바뀌었으면
    이어 달린 라운드가 config.json과 다른 조건으로 돌면서 config.json은 옛 값을 싣게 되므로 거부한다."""
    cfg = _dqn_config()
    saved = {**cfg, key: value}
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "config.json").write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match=f"--resume.*{key}"):
        tm.train(cfg, tmp_path, resume=True, log=_quiet)
    assert key in tm.RESUME_KEYS


# ======================================================================
# 8. 평가 기준선의 메뉴 (고침)
# ======================================================================
def _swapped_menu() -> ActionMenu:
    items = [(it.name, it.label) for it in MENU_K8.items]
    labels = dict(items)
    labels["M3"], labels["M6"] = labels["M6"], labels["M3"]
    return ActionMenu([(name, labels[name]) for name, _ in items], default="M4")


def test_evaluation_refuses_a_menu_whose_baseline_names_mean_other_combos(tmp_path, capsys):
    """(고침) 고치기 전: M3·M6을 바꾼 메뉴의 체크포인트로 평가하면 "P1-M3"이 실제로는 `a2_cw3-7_ds0_p4_q1`로 돌았다."""
    em.check_baseline_menu(MENU_K8)
    swapped = _swapped_menu()
    with pytest.raises(ValueError, match="M3"):
        em.check_baseline_menu(swapped)
    path = MenuQPolicy(swapped).save(tmp_path / "swapped.json")
    with pytest.raises(SystemExit):
        em.main(["--checkpoint", str(path), "--dry-run", "--out", str(tmp_path / "none")])
    assert "기준 정책" in capsys.readouterr().err
    with pytest.raises(ValueError, match="기준 정책"):
        em.run_evaluation([str(path)], (1,), groups=("s2",), out_dir=tmp_path / "none", log=_quiet)
    assert not (tmp_path / "none").exists()
    # 기준 항목(M1·M2·M3)이 결정 14와 같으면 나머지가 달라도 비교할 수 있다
    relabeled = ActionMenu([(it.name, it.label) for it in MENU_K8.items[:4]], default="M4")
    em.check_baseline_menu(relabeled)
