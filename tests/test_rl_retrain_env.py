"""RL 재학습 작업 묶음 1 — 결정 시각·미끄럼 관측 창(결정 38), 관측 v3(결정 34·35·54), 보상 v2(결정 36), 특징 v3 자리표시자,
그리고 학습·평가 스크립트 배선. DESIGN-agent-policy §7.13.

1. 기본 env는 그대로 — 새 키가 관측 dict·info에 생기지 않는다(골든은 tests/test_activity.py).
2. 500 ms 결정 + 1 s 미끄럼 창의 축소판(50 ms + 100 ms): 첫 결정 = 관측 창 끝, 결정마다 행동 시각·관측 창·보상 창 기록,
   관측 창의 값 = 그 창의 **원표본을 모아** 다시 계산한 값(짧은 창의 p95를 합치지 않는다).
3. 최악 VO STA p95의 결측 — 표본 0개 STA를 빼지도 0으로 채우지도 않는다(NaN + 진단). 게이트가 꺼진 STA의 남은 표본.
4. 활성의 정의 = 트래픽 일정표(게이트) — 게이트가 꺼진 뒤에도 큐가 빠지며 전송하는 BE STA는 활성으로 세지 않는다.
5. 보상 v2 = −(L̄ + 최악 STA p95)/16 ms − c.
6. 특징 v3 — 좌표, 상수(작업 묶음 2부터 기본 = 실제 분포 값, 자리표시자는 명시할 때만 — tests/test_v3_constants.py), 체크포인트 왕복.
7. 학습·평가 스크립트 — `--menu v2-be --features v3 --reward v2 --window-ms --obs-window-ms` 배선과 작은 학습 하나.
"""

from __future__ import annotations

import csv
import functools
import importlib.util
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from pedca_sim.agent import MENU_K8, MenuQPolicy, Observation, PedcaEnv, policy_from_snapshot
from pedca_sim.agent.env import EnvOptions, worst_vo_p95_window
from pedca_sim.agent.menu import MENU_V2, MENU_V2_BE
try:  # DQN은 numpy가 필요하다. PyPy 워커 환경(numpy 없음, 결정 43 ④·52)에서도 나머지(env·관측 v3·TabularQ·스크립트)는 돌게 한다.
    from pedca_sim.agent.menu_dqn import FEATURE_CENTER_V2, FEATURE_SCALE_V2, MenuDQNPolicy
except ImportError:  # pragma: no cover — CPython 개발 환경에는 numpy가 있다
    MenuDQNPolicy = None
from pedca_sim.agent.menu_rl import (
    V3_PLACEHOLDER_EDGES,
    ObsFeaturesV2,
    ObsFeaturesV3,
    features_from_log,
    features_of,
    load_menu_policy,
    transitions_from_records,
)
from pedca_sim.agent.types import Action, RewardWeights, RewardWeightsV2, reward_weights
from pedca_sim.harness import DefaultPolicy, PolicySpec, ScenarioSpec, run_episode, s1_intel, s2_intel
from pedca_sim.harness.kpi import worst_sta_percentile
from pedca_sim.metrics import percentile
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.simulator import Simulator

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
NAN = float("nan")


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

#: 결정 38의 축소판 — 결정 50 ms, 관측 창 100 ms(두 창이 반씩 겹침), warm-up = 관측 창(2창).
SLIDING = EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v2")
TINY = s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=2)
TINY_SLIDING = replace(TINY, env_options=SLIDING)


def _same(a, b) -> bool:
    return (isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b)) or a == b


# ======================================================================
# 1. 기본 env 불변
# ======================================================================
def test_default_env_adds_no_new_keys():
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=150_000), window_us=50_000)
    obs = env.reset(1)
    result = env.step({})
    for key in Observation.V3_KEYS:
        assert key not in obs.to_dict() and key not in result.observation.to_dict()
    for key in ("action_at_us", "obs_window", "reward_window", "obs_start_us", "reward_version"):
        assert key not in result.info
    assert EnvOptions().env_kwargs() == {} and EnvOptions().is_default
    assert ScenarioSpec(name="x", build=TINY.build, window_us=50_000, phases=TINY.phases).env_kwargs() == {}


# ======================================================================
# 2. 결정 시각과 미끄럼 창
# ======================================================================
def test_first_decision_is_at_the_end_of_one_full_observation_window_and_every_decision_logs_its_windows():
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=2, sim_time_us=400_000), window_us=50_000,
                   obs_window_us=100_000, obs_v3=True, reward_weights=RewardWeightsV2())
    obs = env.reset(2)
    assert obs.time_us == 100_000 and obs.window_index == 0  # 첫 관측 = [0, 100 ms) 꽉 찬 창 하나
    times = []
    done = False
    while not done:
        result = env.step({})
        info, now = result.info, result.observation.time_us
        assert info["action_at_us"] == now - 50_000  # 행동은 결정 창의 시작에 걸린다
        assert info["obs_window"] == info["reward_window"] == [now - 100_000, now]  # 관측·보상 = 최근 100 ms
        assert info["reward_version"] == "v2"
        times.append(now)
        done = result.terminated
    assert times == [150_000, 200_000, 250_000, 300_000, 350_000, 400_000]


def test_bad_observation_windows_are_refused():
    with pytest.raises(ValueError, match="배수"):
        PedcaEnv(window_us=50_000, obs_window_us=75_000)
    with pytest.raises(ValueError, match="배수"):
        PedcaEnv(window_us=50_000, obs_window_us=25_000)
    with pytest.raises(ValueError, match="배수"):
        replace(TINY, env_options=EnvOptions(obs_window_us=120_000))
    with pytest.raises(ValueError, match="첫 창"):  # warm-up 1창(50 ms)은 첫 창 [0, 100 ms) 한가운데
        replace(s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=1),
                env_options=EnvOptions(obs_window_us=100_000)).check_phases(400_000)
    assert TINY_SLIDING.first_decision_us == 100_000 and TINY.first_decision_us == 50_000
    with pytest.raises(ValueError):
        EnvOptions(reward="v4")  # v3은 결정 75의 보상(tests/test_reward_v3_be.py)


def test_sliding_window_values_are_recomputed_from_pooled_raw_samples():
    """P0(행동 없음)이라 미끄럼 env와 기본 env의 궤적이 같다(지문). 기본 env 하네스 결과의 창별 원표본을 관측 창 [T−100, T)
    만큼 STA별로 **모아서** p95를 다시 계산하면 미끄럼 env의 `worst_vo_p95_us`·표본 수·평균과 같다 — 50 ms 창 둘의 p95를
    합치지 않는다(독립 검토 [HIGH] 2)."""
    plain = run_episode(TINY, PolicySpec("P0", DefaultPolicy), 3)
    sliding = run_episode(TINY_SLIDING, PolicySpec("P0", DefaultPolicy), 3)
    assert plain.fingerprint == sliding.fingerprint
    windows = {(r["start_us"], r["end_us"]): s for r, s in zip(plain.decisions, plain.window_vo_samples)}
    observations = [r["obs"] for r in sliding.decisions[1:]] + [sliding.final_obs]
    checked = 0
    for obs in observations:
        end = obs["time_us"]
        pooled: dict[int, list[int]] = {}
        for (a, b), samples in windows.items():
            if end - 100_000 <= a and b <= end:
                for sta, values in samples.items():
                    pooled.setdefault(sta, []).extend(values)
        population = obs["vo_population"]
        assert population == [1, 2]
        expected = max(percentile(pooled[i], 95.0) for i in population)
        assert obs["worst_vo_p95_us"] == expected
        assert obs["vo_samples_by_sta"] == {str(i): len(pooled[i]) for i in population}
        assert obs["vo_success"] == sum(len(v) for v in pooled.values())
        everything = [x for v in pooled.values() for x in v]
        assert math.isclose(obs["mean_latency_us"], sum(everything) / len(everything))
        # 짧은 창 p95의 최댓값은 일반적으로 다르다 — 그것을 쓰지 않았음을 확인할 표본
        checked += 1
    assert checked == 7


def test_full_scale_s2_timing_is_34_decisions_with_union_populations_at_phase_edges(monkeypatch):
    """결정 38의 실제 크기 — 500 ms 결정 · 1 s 미끄럼 창 · S2 18 s(6 s × 3, warm-up 1 s = 2창). 위 시험들은 축소판
    (50 ms · 100 ms)이라 실제 크기의 시각 산술을 따로 고정한다(적대적 검증 2026-11-05). 시계만 넘기는 시뮬레이터로 돌린다 —
    결정 시각·창 기록·구간 창 수·경계에 걸친 창의 모집단은 일정표와 시계로만 정해지고 궤적과 무관하다.

    - 창 35개(첫 창 [0, 1 s) + 결정 34회), 첫 결정 1 s, 마지막 창 끝 18 s.
    - 결정마다 `action_at_us` = 결정 창 시작, `obs_window` = `reward_window` = [끝 − 1 s, 끝).
    - KPI 구간 창 수 10 · 12 · 12 (p1은 warm-up 1 s 뒤부터).
    - 구간 경계에 걸친 1 s 창([5.5, 6.5) s, [11.5, 12.5) s)의 모집단 = 두 구간 활성 VO의 합집합, 활성 STA 수도 합집합.
    - 표본이 없으니 전원 결측 — NaN(JSON null)이고 `worst_vo_p95_missing`에 오른다. 보상 v2는 지금 규칙(정규화 1.0).
    """

    def fast_forward(self, deadline):
        self.clock = max(self.clock, min(deadline, self.cfg.sim_time))

    monkeypatch.setattr(Simulator, "run_until", fast_forward)
    scenario = replace(s2_intel(window_us=500_000, warmup_windows=2),
                       env_options=EnvOptions(obs_window_us=1_000_000, obs_v3=True, reward="v2"))
    ep = run_episode(scenario, PolicySpec("P0", DefaultPolicy), 1)
    decided = [r for r in ep.decisions if r["decided"]]
    assert len(ep.decisions) == ep.num_windows == 35 and len(decided) == 34
    assert (ep.decisions[0]["start_us"], ep.decisions[0]["end_us"]) == (0, 1_000_000)
    assert decided[0]["start_us"] == 1_000_000 and decided[-1]["end_us"] == 18_000_000
    for record in decided:
        start, end, info = record["start_us"], record["end_us"], record["info"]
        assert end - start == 500_000
        assert record["obs"]["time_us"] == start  # 정책이 본 관측 = 결정 시각까지의 창
        assert info["action_at_us"] == start
        assert info["obs_window"] == info["reward_window"] == [end - 1_000_000, end]
        assert info["obs_start_us"] == end - 1_000_000
        assert record["reward"] == pytest.approx(-2.0)  # 평균·최악 STA p95 모두 NaN → 1.0씩, 충돌 0
    assert [(p["start_us"], p["num_windows"]) for p in ep.phases] == [
        (1_000_000, 10), (6_000_000, 12), (12_000_000, 12)]
    by_time = {r["obs"]["time_us"]: r["obs"] for r in decided}
    by_time[ep.final_obs["time_us"]] = ep.final_obs
    assert len(by_time) == 35
    expected = {6_000_000: ([1, 2], 8), 6_500_000: ([1, 2, 3, 4], 16), 12_000_000: ([1, 2, 3, 4], 16),
                12_500_000: ([1, 2, 3, 4], 16), 13_000_000: ([1, 2], 8)}
    for t, (population, active) in expected.items():
        assert (by_time[t]["vo_population"], by_time[t]["num_active_sta"]) == (population, active), t
    for obs in by_time.values():
        assert obs["worst_vo_p95_us"] is None and obs["worst_vo_p95_missing"] == obs["vo_population"]


# ======================================================================
# 3. 최악 VO STA p95의 결측 — 합성 입력
# ======================================================================
def test_a_required_sta_with_no_samples_is_missing_not_dropped_or_zero():
    out = worst_vo_p95_window([3, 1, 2], {1: [100, 200, 300], 2: [5_000]}, {1: 0, 2: 1, 3: 7})
    assert math.isnan(out["worst_vo_p95_us"])
    assert out["worst_vo_p95_missing"] == [3] and out["vo_population"] == [1, 2, 3]
    assert out["vo_samples_by_sta"] == {1: 3, 2: 1, 3: 0} and out["vo_queued_by_sta"] == {1: 0, 2: 1, 3: 7}
    # 하네스 KPI와 같은 규칙 (harness.kpi.worst_sta_percentile)
    assert math.isnan(worst_sta_percentile({1: [100, 200, 300], 2: [5_000], 3: []}, 95)[0])


def test_all_stas_without_samples_and_an_empty_population():
    out = worst_vo_p95_window([1, 2], {})
    assert math.isnan(out["worst_vo_p95_us"]) and out["worst_vo_p95_missing"] == [1, 2]
    out = worst_vo_p95_window([], {5: [1, 2, 3]})
    assert math.isnan(out["worst_vo_p95_us"]) and out["worst_vo_p95_missing"] == [] and out["vo_residual_samples"] == 3


def test_residual_samples_of_a_gated_off_sta_are_reported_but_not_in_the_worst():
    out = worst_vo_p95_window([1], {1: [1_000, 2_000], 2: [90_000] * 5})
    assert out["worst_vo_p95_us"] == percentile([1_000, 2_000], 95.0)
    assert out["vo_residual_samples"] == 5
    assert out["worst_vo_p95_us"] == worst_sta_percentile({1: [1_000, 2_000]}, 95)[0]


def test_residual_successes_right_after_a_vo_sta_becomes_inactive_in_a_real_run():
    """16000 B VO STA 2의 게이트를 100 ms에 끈다. [100, 150) 창에서 STA 2는 모집단 밖이지만(게이트) 남은 큐의 조각이
    성공으로 빠진다 — `vo_residual_samples`로만 보이고 최악 STA p95에는 들지 않는다."""
    config = intel_1144_config(8, 16000, pedca=True, seed=1, sim_time_us=200_000, activity_windows={2: [(0, 100_000)]})
    env = PedcaEnv(config, window_us=50_000, obs_v3=True)
    first = env.reset(1)
    second = env.step({}).observation  # [50, 100) — STA 2 활성
    third = env.step({}).observation   # [100, 150) — STA 2 게이트 꺼짐, 큐는 남음
    assert first.vo_population == second.vo_population == [1, 2]
    assert third.vo_population == [1] and third.num_active_sta == 7
    assert third.vo_residual_samples > 0 and third.worst_vo_p95_missing == []
    assert third.vo_success == third.vo_samples_by_sta[1] + third.vo_residual_samples


def test_reward_v2_keeps_the_current_missing_value_rule():
    """보상 v2의 결측(NaN)은 지금의 규칙대로 정규화 1.0(= 16 ms)으로 본다 — 결측을 어떻게 벌할지는 결정 대기(§7.13)."""
    obs = Observation(
        mean_latency_us=3_200.0, tail_latency_us=7_000.0, collision_rate=0.1, window_index=1, time_us=1, tail_percentile=95.0,
        vo_success=5, vo_drop_rate=0.0, pedca_mean_latency_us=NAN, legacy_mean_latency_us=NAN, fairness=1.0,
        ds_transmitted=3, airtime_utilization=0.5, queue_depth_vo=0.0, current_action=Action.EDCA,
        num_sta=8, num_pedca=2, worst_vo_p95_us=8_000.0,
    )
    assert RewardWeightsV2().compute(obs) == pytest.approx(-(0.2 + 0.5 + 0.1))
    assert RewardWeights().compute(obs) == pytest.approx(-(0.2 + 7_000 / 16_000 + 0.1))
    assert RewardWeightsV2().compute(replace(obs, worst_vo_p95_us=NAN)) == pytest.approx(-(0.2 + 1.0 + 0.1))
    with pytest.raises(ValueError, match="worst_vo_p95_us"):
        RewardWeightsV2().compute(replace(obs, worst_vo_p95_us=None))
    assert type(reward_weights("v2")) is RewardWeightsV2 and type(reward_weights()) is RewardWeights


# ======================================================================
# 4. 활성의 정의 — 게이트(일정표), 큐가 빠지는 STA는 활성이 아니다
# ======================================================================
def test_active_counts_follow_the_traffic_gate_while_be_queues_drain_after_it():
    """BE STA 3–8의 게이트를 100 ms에 끈다(S3b 가운데 구간 'BE 0'의 축소판 — RESULTS-s3-spread §4). [100, 150) 창에서
    BE STA와 AP는 남은 큐로 BE를 계속 보내지만 `num_active_sta`는 VO 2대뿐이다 — 활성은 게이트가 걸린 STA 수다(결정 34의
    정답 관측, 특징 v2의 `num_active_pedca`와 같은 정의). AP는 처음부터 세지 않는다."""
    config = intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=200_000,
                               activity_windows={k: [(0, 100_000)] for k in range(3, 9)})
    env = PedcaEnv(config, window_us=50_000)
    env.reset(1)
    before = env.step({}).observation  # [50, 100) — 게이트 켜짐
    counts = {s.id: len(s.edcafs["BE"].tx_success) for s in env.sim.stations}
    after = env.step({}).observation   # [100, 150) — 게이트 꺼짐
    drained = {s.id: len(s.edcafs["BE"].tx_success) - counts[s.id] for s in env.sim.stations}
    assert (before.num_active_sta, before.num_active_pedca) == (8, 2)
    assert (after.num_active_sta, after.num_active_pedca) == (2, 2)
    assert sum(drained[k] for k in range(3, 9)) > 0  # 게이트가 꺼진 BE STA가 실제로 전송했다
    assert drained[0] > 0  # AP도 그 STA들에게 남은 하향 BE를 보낸다


# ======================================================================
# 5–6. 특징 v3 — 좌표·자리표시자·체크포인트
# ======================================================================
@pytest.fixture(scope="module")
def v3_episode():
    spec = PolicySpec("cycle", functools.partial(_Cycle, MENU_V2_BE), enforce_standard_actions=True, learn=False)
    return run_episode(TINY_SLIDING, spec, 1)


class _Cycle:
    def __init__(self, menu) -> None:
        self.menu, self.i = menu, 0

    def select(self, obs):
        self.i += 1
        return self.menu[(self.i * 5) % len(self.menu)]


def test_v3_features_from_env_and_from_logs(v3_episode):
    record = v3_episode.decisions[1]
    feats = features_from_log(record["obs"], "v3")
    assert isinstance(feats, ObsFeaturesV3)
    obs = record["obs"]
    assert feats == ObsFeaturesV3(obs["mean_latency_us"], obs["worst_vo_p95_us"], obs["collision_rate"],
                                  float(obs["num_active_sta"]), float(obs["num_active_pedca"]),
                                  float(obs["ds_cts_received_events"]))
    transitions = transitions_from_records(v3_episode.decisions, v3_episode.final_obs, MENU_V2_BE, feature_set="v3")
    assert len(transitions) == 6 and {t.action for t in transitions} <= set(range(14))
    for t, r in zip(transitions, v3_episode.decisions[1:]):
        nxt = t.next_features
        expected = -(nxt.mean_latency_us / 16_000 + nxt.worst_vo_p95_us / 16_000 + nxt.collision_rate)
        assert t.reward == pytest.approx(expected)  # 보상 v2 = 다음 관측에서
    with pytest.raises(ValueError, match="관측 특징 집합 v3"):
        features_from_log({k: v for k, v in obs.items() if k != "ds_cts_received_events"}, "v3")
    null = dict(obs, worst_vo_p95_us=None)  # JSON null = 측정 없음 → NaN
    assert math.isnan(features_from_log(null, "v3").worst_vo_p95_us)


def test_v3_features_require_the_v3_observation():
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=100_000), window_us=50_000)
    with pytest.raises(ValueError, match="obs_v3=True"):
        features_of(env.reset(1), "v3")


def test_v3_defaults_to_the_real_constants_and_placeholders_only_when_chosen():
    """작업 묶음 2: v3 기본 = 실제 분포에서 잡은 상수(거부 없음). 자리표시자는 `allow_placeholder=True`가 고를 때만."""
    from pedca_sim.agent.menu_rl import V3_EDGES

    default = MenuQPolicy(MENU_V2_BE, feature_set="v3")
    assert not default.placeholder_constants and default.v3_edges == V3_EDGES
    with pytest.raises(ValueError, match="결정 34"):
        MenuQPolicy(MENU_V2_BE, feature_set="v3", use_active_sta=False, allow_placeholder=True)
    allowed = MenuQPolicy(MENU_V2_BE, feature_set="v3", allow_placeholder=True)
    assert allowed.placeholder_constants and allowed.use_active_sta and allowed.v3_edges == tuple(
        tuple(float(x) for x in e) for e in V3_PLACEHOLDER_EDGES)
    explicit = MenuQPolicy(MENU_V2_BE, feature_set="v3", v3_edges=V3_PLACEHOLDER_EDGES)  # 값을 직접 주면 = 사용자의 상수
    assert not explicit.placeholder_constants
    if MenuDQNPolicy is not None:
        from pedca_sim.agent.menu_dqn import FEATURE_CENTER_V3, FEATURE_SCALE_V3

        dqn_default = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=1)
        assert not dqn_default.placeholder_constants and dqn_default.latency_transform == "log"
        assert dqn_default.feature_center == FEATURE_CENTER_V3 and dqn_default.feature_scale == FEATURE_SCALE_V3
        with pytest.raises(ValueError, match="반쪽"):
            MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=1, feature_center=FEATURE_CENTER_V2)
        dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=1, feature_center=FEATURE_CENTER_V2,
                            feature_scale=FEATURE_SCALE_V2)
        assert not dqn.placeholder_constants and dqn.input_dim == 6 and dqn.latency_transform == "linear"
    # 학습 스크립트 — v3은 플래그 없이 실제 상수, 플래그는 자리표시자를 고른다
    _, plain = tm.parse_args(["--features", "v3"])
    plain_cfg = tm.build_config(plain)
    assert not plain_cfg["allow_placeholder_constants"] and not tm.make_policy(plain_cfg).placeholder_constants
    _, args = tm.parse_args(["--features", "v3", "--allow-placeholder-constants"])
    cfg = tm.build_config(args)
    assert cfg["allow_placeholder_constants"] and cfg["use_active_sta"] and cfg["obs_v3"]
    assert tm.make_policy(cfg).placeholder_constants
    with pytest.raises(SystemExit):
        tm.parse_args(["--features", "v2", "--allow-placeholder-constants"])


def test_v3_state_and_mixing_with_v2(v3_episode):
    policy = MenuQPolicy(MENU_V2_BE, feature_set="v3", allow_placeholder=True)
    base = ObsFeaturesV3(3_000.0, 7_000.0, 0.07, 16.0, 4.0, 10.0)
    assert len(policy.state_of(base)) == 6 and policy.bins == (4, 4, 4, 4, 4, 4)
    assert policy.state_of(base) != policy.state_of(base._replace(ds_cts_received_events=90.0))
    assert policy.state_of(base) != policy.state_of(base._replace(worst_vo_p95_us=9_500.0))
    with pytest.raises(ValueError, match="특징 집합"):
        policy.state_of(ObsFeaturesV2(3_000.0, 7_000.0, 0.07, 16.0, 4.0, 10.0))  # 길이는 같고 이름이 다르다
    if MenuDQNPolicy is not None:
        dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=1, allow_placeholder=True)
        with pytest.raises(ValueError, match="특징 집합"):
            dqn.vectors(ObsFeaturesV2(3_000.0, 7_000.0, 0.07, 16.0, 4.0, 10.0))
        assert dqn.vectors(base).shape == (1, 6)


def test_v3_checkpoints_round_trip_with_their_placeholder_flag(tmp_path, v3_episode):
    transitions = transitions_from_records(v3_episode.decisions, v3_episode.final_obs, MENU_V2_BE, feature_set="v3")
    tab = MenuQPolicy(MENU_V2_BE, feature_set="v3", allow_placeholder=True, seed=1)
    tab.learn_batch(transitions)
    policies = [(tab, "t.json")]
    if MenuDQNPolicy is not None:
        dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", allow_placeholder=True, seed=1, batch_size=4)
        dqn.learn_batch(transitions, steps=3)
        policies.append((dqn, "d.npz"))
    for policy, name in policies:
        path = policy.save(tmp_path / name)
        assert policy.format_id.endswith("/3")
        loaded = load_menu_policy(path, feature_set="v3", greedy=True)
        assert loaded.placeholder_constants and loaded.menu == MENU_V2_BE and loaded.use_active_sta
        snap = policy_from_snapshot(policy.snapshot(), greedy=True)
        assert snap.placeholder_constants
        for t in transitions:
            assert loaded.greedy_index(t.features) == snap.greedy_index(t.features)
        with pytest.raises(ValueError, match="v3인데 v2"):
            load_menu_policy(path, feature_set="v2")
    data = tab.to_dict()
    assert data["format"] == "menu-q/3" and data["placeholder_constants"] is True and len(data["v3_edges"]) == 6


# ======================================================================
# 7. 스크립트
# ======================================================================
def test_training_script_options_and_resume_keys(tmp_path, capsys):
    argv = ["--menu", "v2-be", "--features", "v3", "--reward", "v2", "--window-ms", "500", "--obs-window-ms", "1000",
            "--allow-placeholder-constants"]
    assert tm.main(argv + ["--dry-run", "--rounds", "1", "--out", str(tmp_path / "x")]) == 0
    text = capsys.readouterr().out
    assert "메뉴 v2-be K=14" in text and "관측 창 1000 ms" in text and "warm-up 2창" in text and "보상 v2" in text
    _, args = tm.parse_args(argv)
    cfg = tm.build_config(args)
    assert cfg["menu"] == MENU_V2_BE.to_dict() and cfg["menu_name"] == "v2-be" and cfg["reward"] == "v2"
    assert cfg["obs_window_ms"] == 1000 and cfg["warmup_windows"] == 2 and cfg["window_ms"] == 500
    assert tm.env_options_of(cfg) == EnvOptions(obs_window_us=1_000_000, obs_v3=True, reward="v2")
    _, default_args = tm.parse_args([])
    default_cfg = tm.build_config(default_args)
    assert tm.env_options_of(default_cfg) is None and default_cfg["menu"] == MENU_K8.to_dict()
    assert default_cfg["warmup_windows"] == 1 and default_cfg["reward_weights"] == cfg["reward_weights"]
    for key in ("reward", "obs_window_ms", "obs_v3", "allow_placeholder_constants"):
        assert key in tm.RESUME_KEYS
    with pytest.raises(ValueError, match="reward"):
        tm._check_resume({**cfg, "reward": "v1"}, cfg)
    old = {k: v for k, v in default_cfg.items() if k not in ("reward", "obs_window_ms", "obs_v3",
                                                               "allow_placeholder_constants", "menu_name")}
    tm._check_resume(default_cfg, old)  # 키가 없던 이전 결과 = 기본값
    with pytest.raises(SystemExit):
        tm.parse_args(["--window-ms", "500", "--obs-window-ms", "750"])
    assert tm.main(["--menu", "v2", "--dry-run", "--rounds", "1", "--out", str(tmp_path / "y")]) == 0
    assert "메뉴 v2 K=7" in capsys.readouterr().out


def test_tiny_training_with_every_option_then_evaluation(tmp_path, capsys):
    """메뉴 v2-BE × 특징 v3 × 보상 v2 × 미끄럼 창(축소판)으로 TabularQ 한 라운드. 워커가 창마다 고른 항목의 실효 값(STA·AP)을
    확인하고(`applied_problems`), `transitions.csv`는 v3 열, 체크포인트는 자리표시자 표시. 그 체크포인트를 평가 스크립트가
    결정 14 메뉴의 기준 정책과 함께 돌린다."""
    out = tmp_path / "run"
    argv = ["--rounds", "1", "--episodes", "2", "--episode-s", "0.3", "--window-ms", "50", "--obs-window-ms", "100",
            "--stas", "4", "--s2-fraction", "0", "--workers", "1", "--menu", "v2-be", "--features", "v3", "--reward",
            "v2", "--allow-placeholder-constants", "--out", str(out)]
    assert tm.main(argv, log=lambda m: None) == 0
    capsys.readouterr()
    with (out / "transitions.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows and set(tm.TRANSITION_COLUMNS_V3) == set(rows[0]) and len(rows) == 2 * 4
    assert {r["action_name"] for r in rows} <= set(MENU_V2_BE.names)
    final = out / "final.json"
    data = json.loads(final.read_text(encoding="utf-8"))
    assert data["format"] == "menu-q/3" and data["placeholder_constants"] is True
    assert json.loads((out / "config.json").read_text(encoding="utf-8"))["menu_name"] == "v2-be"
    # 평가 — 메뉴 v2-BE 체크포인트의 기준 정책은 결정 14 메뉴에서 꺼낸다
    assert em.baseline_menu(MENU_V2_BE) is MENU_K8 and em.baseline_menu(MENU_V2) is MENU_K8
    assert em.baseline_menu(MENU_K8) is MENU_K8
    assert em.main(["--checkpoint", str(final), "--features", "v3", "--window-ms", "50", "--obs-window-ms", "100",
                    "--phase-s", "0.2", "--episode-s", "0.3", "--scenarios", "s2", "--dry-run",
                    "--out", str(tmp_path / "e")]) == 0
    capsys.readouterr()
    scenarios, results, summary = em.run_evaluation(
        [str(final)], (1,), groups=("s2",), phase_us=200_000, episode_us=300_000, window_us=50_000,
        workers=1, out_dir=tmp_path / "e", log=lambda m: None, feature_sets=["v3"], obs_window_us=100_000)
    (s2,) = scenarios
    assert s2.spec.env_options == EnvOptions(obs_window_us=100_000, obs_v3=True)
    assert s2.spec.phases[0].start_us == 100_000  # warm-up = 관측 창
    eps = results["S2"]
    assert {ep.policy for ep in eps} == {"P0", "P1-M3", "P2", "P3-menuQ"}
    assert all(ep.kpi["rejections"] == 0 for ep in eps)
    p1 = next(ep for ep in eps if ep.policy == "P1-M3")
    assert p1.decisions[1]["action"]["pedca"] == MENU_K8.items[2].pedca  # P1-M3 = 결정 14의 M3
    assert "결정 14 메뉴(`MENU_K8`)" in summary
