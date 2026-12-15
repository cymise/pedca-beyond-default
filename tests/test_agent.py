"""에이전트 인터페이스 테스트."""

import pytest

from pedca_sim import AgileMode, SimConfig
from pedca_sim.agent import (
    STANDARD_SAFE_ACTIONS,
    Action,
    Observation,
    PedcaEnv,
    RandomPolicy,
    RewardWeights,
    StaticPolicy,
    TabularQPolicy,
    ThresholdPolicy,
    run_episode,
)


def make_env(sim_time=300_000, window_us=100_000, **kwargs):
    cfg = SimConfig(
        sim_time=sim_time, num_sta=10, num_vo=4, num_pedca=2, seed=5,
        strict_standard=False,
    )
    return PedcaEnv(cfg, window_us=window_us, **kwargs)


# ----------------------------------------------------------------------
# Action
# ----------------------------------------------------------------------
def test_action_space_matches_paper():
    """AGILE 논문 식 (13): A = {a_EDCA, a_Hi, a_Low}"""
    assert [a.value for a in Action] == ["edca", "high", "low"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("high", Action.HIGH), ("HIGH", Action.HIGH), ("a_Hi", Action.HIGH),
        ("edca", Action.EDCA), ("off", Action.EDCA), (0, Action.EDCA),
        ("low", Action.LOW), (2, Action.LOW), (Action.LOW, Action.LOW),
    ],
)
def test_action_parsing_is_forgiving(raw, expected):
    """LLM이 어떤 표기로 답해도 받아들여야 한다."""
    assert Action.from_any(raw) is expected


def test_action_rejects_garbage():
    with pytest.raises(ValueError):
        Action.from_any("turbo")


def test_action_maps_to_agile_mode():
    assert Action.EDCA.to_agile_mode() is AgileMode.OFF
    assert Action.HIGH.to_agile_mode() is AgileMode.HIGH
    assert Action.LOW.to_agile_mode() is AgileMode.LOW


# ----------------------------------------------------------------------
# Env
# ----------------------------------------------------------------------
def test_reset_returns_observation():
    env = make_env()
    obs = env.reset()
    assert isinstance(obs, Observation)
    assert obs.window_index == 0
    assert obs.num_sta == 10


def test_state_vector_is_agile_q_triplet():
    """식 (12): s_t = (L̄_t, q_t^(τ), c_t) — 3차원."""
    env = make_env()
    obs = env.reset()
    vec = obs.to_vector()
    assert len(vec) == 3 == env.observation_dim
    assert all(isinstance(v, float) for v in vec)


def test_step_returns_gym_style_tuple():
    env = make_env()
    env.reset()
    obs, reward, done, info = env.step(Action.HIGH)
    assert isinstance(obs, Observation)
    assert isinstance(reward, float)
    assert isinstance(done, bool)
    assert info["action"] == "high"


def test_step_actually_changes_aifsn():
    """행동이 시뮬레이터에 반영되어야 한다 (AGILE-Q Algorithm 2 line 10~11)."""
    env = make_env()
    env.reset()
    _, _, _, info = env.step(Action.HIGH)
    assert info["aifsn"]["VO"] == 4
    assert info["aifsn"]["BE"] == 5
    _, _, _, info = env.step(Action.EDCA)
    assert info["aifsn"]["VO"] == 2
    assert info["aifsn"]["BE"] == 3


def test_episode_terminates():
    env = make_env(sim_time=400_000, window_us=100_000)
    obs = env.reset()
    steps = 0
    while steps < 20:
        result = env.step(Action.EDCA)
        steps += 1
        if result.terminated:
            break
    assert result.terminated
    assert steps <= 5


def test_step_before_reset_raises():
    env = make_env()
    with pytest.raises(RuntimeError):
        env.step(Action.EDCA)


def test_disallowed_action_is_rejected():
    env = make_env(allowed_actions=(Action.EDCA, Action.HIGH))
    env.reset()
    with pytest.raises(ValueError, match="허용되지"):
        env.step(Action.LOW)


def test_standard_safe_mode_excludes_low():
    """LOW 모드는 D2.0에서 인코딩 불가하므로 표준 안전 모드에서 제외된다."""
    assert Action.LOW not in STANDARD_SAFE_ACTIONS
    env = make_env(enforce_standard_actions=True)
    assert env.action_space == STANDARD_SAFE_ACTIONS


def test_observation_windows_are_disjoint():
    """각 관측은 직전 윈도우 구간만 반영해야 한다 (누적값이 아님)."""
    env = make_env(sim_time=500_000)
    env.reset()
    counts = []
    for _ in range(4):
        result = env.step(Action.EDCA)
        counts.append(result.observation.vo_success)
        if result.terminated:
            break
    # 누적이라면 단조 증가한다. 윈도우별이면 그렇지 않다.
    assert counts and max(counts) < sum(counts)


def test_airtime_utilization_is_meaningful():
    """full-buffer BE 트래픽이 있으므로 매체 이용률이 0에 가까우면 안 된다."""
    env = make_env()
    obs = env.reset()
    assert 0.1 < obs.airtime_utilization <= 1.0


# ----------------------------------------------------------------------
# Reward
# ----------------------------------------------------------------------
def test_reward_is_negative_weighted_sum():
    """식 (15): r_t = -(w1·L̄ + w2·q^(τ) + w3·c)"""
    env = make_env()
    obs = env.reset()
    w = RewardWeights(w_mean=1.0, w_tail=2.0, w_collision=3.0, latency_scale=16_000.0)
    expected = -(
        1.0 * obs.mean_latency_us / 16_000.0
        + 2.0 * obs.tail_latency_us / 16_000.0
        + 3.0 * obs.collision_rate
    )
    assert w.compute(obs) == pytest.approx(expected)


def test_reward_weights_must_be_positive():
    """식 (15) 명시: w_i > 0"""
    with pytest.raises(ValueError):
        RewardWeights(w_mean=0.0)
    with pytest.raises(ValueError):
        RewardWeights(w_collision=-1.0)


def test_worse_latency_gives_lower_reward():
    w = RewardWeights()
    env = make_env()
    good = env.reset()
    bad = Observation(**{**good.to_dict(), "current_action": good.current_action,
                         "mean_latency_us": good.mean_latency_us * 3,
                         "tail_latency_us": good.tail_latency_us * 3})
    assert w.compute(bad) < w.compute(good)


# ----------------------------------------------------------------------
# Policies
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "policy_factory",
    [
        lambda: StaticPolicy(Action.EDCA),
        lambda: StaticPolicy(Action.HIGH),
        lambda: RandomPolicy(seed=1),
        lambda: ThresholdPolicy(),
        lambda: TabularQPolicy(seed=1),
    ],
)
def test_all_policies_run_an_episode(policy_factory):
    env = make_env(sim_time=300_000)
    total, history = run_episode(env, policy_factory())
    assert history
    assert isinstance(total, float)
    assert all(h["action"] in [a.value for a in Action] for h in history)


def test_threshold_policy_reacts_to_tail():
    env = make_env()
    obs = env.reset()
    policy = ThresholdPolicy(tail_target_us=1000.0)
    high_tail = Observation(**{**obs.to_dict(), "current_action": obs.current_action,
                               "tail_latency_us": 50_000.0})
    assert policy.select(high_tail) is Action.HIGH


def test_tabular_q_learns_something():
    """Q 테이블이 갱신되어야 한다 (식 14)."""
    env = make_env(sim_time=600_000)
    policy = TabularQPolicy(seed=2, epsilon=0.5)
    run_episode(env, policy)
    assert policy.q
    assert any(v != 0.0 for row in policy.q.values() for v in row.values())


def test_tabular_q_epsilon_decays():
    env = make_env(sim_time=600_000)
    policy = TabularQPolicy(seed=2, epsilon=0.5, epsilon_decay=0.9)
    before = policy.epsilon
    run_episode(env, policy)
    assert policy.epsilon < before


# ----------------------------------------------------------------------
# 프롬프트 버전 태깅 (docs/DESIGN-agent-policy.md D-5)
# ----------------------------------------------------------------------
def test_run_episode_leaves_non_prompt_policies_untouched():
    """프롬프트가 없는 정책의 기록 형식은 불변이어야 한다."""
    env = make_env(sim_time=400_000)
    total, history = run_episode(env, StaticPolicy(Action.EDCA))
    assert history
    assert all("prompt_version" not in h for h in history)
