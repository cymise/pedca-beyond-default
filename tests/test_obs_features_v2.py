"""관측 특징 v2 (결정 22 보강 6) — `Observation.num_active_pedca`와 메뉴 정책의 `feature_set="v2"`.

고정하는 성질 여섯 묶음:

  1. `num_active_pedca` — 활성 구간이 있는 설정에서 창마다 "활성 구간이 걸린 P-EDCA 멤버 수"(`num_active_sta`와
     같은 반열린 구간 규칙 — 창 끝 = 구간 시작·구간 끝 = 창 시작은 안 걸리고, 1 µs 겹침은 걸린다), 모든 멤버가
     쉬는 창은 0(멤버 수 `num_pedca`는 그대로), 활성 구간이 없으면 매 창 `num_pedca`, 멤버십 액션(BSS·STA 스코프)
     뒤에는 바뀐 멤버십으로 센다, 다중 BSS 합계·잘린 마지막 창·끝난 뒤 길이 0 창. 관측 셈만 하므로 시뮬레이터
     지문(`result_fingerprint`)은 같다.
  2. 기본 채움 — None이면 `num_pedca`, 명시한 0은 0 그대로. `to_vector`는 3개 그대로.
  3. 로그 왕복 — 하네스 결정 로그의 `obs`에 실리고 `observation_from_log`·`features_from_log`로 돌아온다. 이 키가
     없는 옛 로그는 `num_pedca`로 채운다.
  4. v1 불변 — 작업 5의 정책이 같은 입력에 같은 상태·행동·Q를 낸다(변경 전 코드로 만든 다이제스트; 로컬
     체크포인트가 있고 해시가 같을 때만 그 부분을 확인한다). v1 체크포인트 형식·키.
  5. v2 — 활성 P-EDCA 수만 달라도 상태가 다르다(v1은 같다), 칸 경계, DQN 입력 차원·열, 특징 집합을 섞으면 거부,
     전이 변환·온라인 갱신.
  6. 체크포인트 — 특징 집합 기록·불일치 거부(TabularQ·DQN·스냅샷), 형식 문자열과 특징 집합의 정합, 스크립트
     `--features`(학습 dry-run·작은 v2 학습·resume 거부, 평가 dry-run의 확인).
"""

from __future__ import annotations

import csv
import functools
import hashlib
import importlib.util
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import pytest

from pedca_sim.agent import (
    MENU_K8,
    Action,
    MenuQPolicy,
    Observation,
    ObsFeatures,
    ObsFeaturesV2,
    ParamAction,
    PedcaEnv,
    Transition,
    load_menu_policy,
    policy_from_snapshot,
)
from pedca_sim.agent.menu_dqn import (
    FEATURE_CENTER,
    FEATURE_CENTER_V2,
    FEATURE_SCALE_V2,
    MenuDQNPolicy,
    ReplayBuffer,
    feature_vector,
)
from pedca_sim.agent.menu_rl import (
    DS_EDGES,
    PEDCA_EDGES,
    STA_EDGES,
    bucket,
    check_feature_set,
    features_from_log,
    features_of,
    snapshot_feature_set,
    transitions_from_records,
)
from pedca_sim.agent.menu_train import SIM_SEED_BASE, EpisodeTask, collect_episode, scenario_for
from pedca_sim.config import SimConfig
from pedca_sim.harness import DefaultPolicy, PhaseSpec, PolicySpec, ScenarioSpec, observation_from_log, run_episode
from pedca_sim.harness.kpi import result_fingerprint
from pedca_sim.harness.result import jsonable
from pedca_sim.scenarios import intel_1144_config

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
RESULTS = EXPERIMENTS / "results" / "menu_rl"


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


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _same(a, b) -> bool:
    """NaN끼리도 같다고 보는 원소별 비교 (측정 없는 창의 지연은 NaN)."""
    return len(a) == len(b) and all((x == y) or (math.isnan(x) and math.isnan(y)) for x, y in zip(a, b))


# ======================================================================
# 1. Observation.num_active_pedca — env
# ======================================================================
#: 8 STA, VO(= P-EDCA) 1–4, BE 5–8(구간 없음 = 늘 활성). 창 50 ms × 6.
#:   1: [0, 200k)   2: [0, 50_001) — 창 1에 1 µs 걸친다   3: [120k, 130k) — 창 2 안쪽   4: [100k, 200k)
#: 창 0 [0, 50k): 1·2 / 창 1 [50k, 100k): 1·2 (4는 창 끝 = 구간 시작이라 안 걸림) / 창 2: 1·3·4 / 창 3: 1·4 /
#: 창 4 [200k, 250k): 없음 (1·4는 구간 끝 = 창 시작) / 창 5: 없음.
WINDOWS = {1: [(0, 200_000)], 2: [(0, 50_001)], 3: [(120_000, 130_000)], 4: [(100_000, 200_000)]}
EXPECTED_ACTIVE_PEDCA = [2, 2, 3, 2, 0, 0]
EXPECTED_ACTIVE_STA = [n + 4 for n in EXPECTED_ACTIVE_PEDCA]  # BE 4대는 늘 활성
WINDOW_US = 50_000
SIM_US = 300_000


def _windowed_config(seed: int = 1, windows=WINDOWS) -> SimConfig:
    return intel_1144_config(8, 160, pedca=True, seed=seed, sim_time_us=SIM_US, num_vo=4, activity_windows=windows)


def _all_observations(env: PedcaEnv, actions=None) -> list[Observation]:
    """창마다의 관측(reset의 창 0 포함). `actions[k]`는 창 k+1 앞에 적용할 행동(없으면 무행동 `{}`)."""
    seq = [env.reset()]
    k = 0
    while True:
        action = actions[k] if actions and k < len(actions) else {}
        step = env.step(action)
        seq.append(step.observation)
        k += 1
        if step.terminated:
            return seq


def test_num_active_pedca_counts_active_members_with_half_open_windows():
    obs = _all_observations(PedcaEnv(_windowed_config(), window_us=WINDOW_US))
    assert [o.num_active_pedca for o in obs] == EXPECTED_ACTIVE_PEDCA
    assert [o.num_active_sta for o in obs] == EXPECTED_ACTIVE_STA
    assert {o.num_pedca for o in obs} == {4}  # 멤버 수는 내내 4 — 바뀌는 것은 활성 멤버 수뿐
    assert {o.num_sta for o in obs} == {8}


def test_all_members_inactive_gives_zero_not_the_member_count():
    """멤버가 전부 쉬는 창(4·5)은 0이다 — None 채움(`num_pedca`)과 섞이지 않는다."""
    obs = _all_observations(PedcaEnv(_windowed_config(), window_us=WINDOW_US))
    quiet = obs[4:]
    assert all(o.num_active_pedca == 0 and o.num_pedca == 4 for o in quiet)
    logged = json.loads(json.dumps(jsonable(quiet[0].to_dict())))
    assert logged["num_active_pedca"] == 0
    assert observation_from_log(logged).num_active_pedca == 0
    assert features_from_log(logged, "v2").num_active_pedca == 0.0


def test_without_activity_windows_it_equals_num_pedca_every_window():
    """구간 없는 설정(골든 다이제스트의 기본 경로) — 매 창 `num_pedca`와 같다."""
    for cfg in (SimConfig(sim_time=200_000, seed=2), intel_1144_config(16, 160, pedca=True, seed=3,
                                                                       sim_time_us=200_000)):
        obs = _all_observations(PedcaEnv(cfg, window_us=WINDOW_US))
        assert all(o.num_active_pedca == o.num_pedca for o in obs)
        assert all(o.num_active_sta == o.num_sta for o in obs)
    off = intel_1144_config(8, 160, pedca=False, seed=1, sim_time_us=100_000)
    assert {o.num_active_pedca for o in _all_observations(PedcaEnv(off, window_us=WINDOW_US))} == {0}


def test_membership_actions_change_the_count_from_the_next_window():
    """멤버십은 관측 시점의 값이다(`num_pedca`와 같은 규칙) — BSS 스코프·STA 스코프 둘 다."""
    bss = _all_observations(PedcaEnv(_windowed_config(), window_us=WINDOW_US),
                            [{}, ParamAction(pedca_enabled=False), {}, ParamAction(pedca_enabled=True)])
    assert [(o.num_pedca, o.num_active_pedca) for o in bss] == [
        (4, 2), (4, 2), (0, 0), (0, 0), (8, 4), (8, 4)]  # 다시 켜면 BE 4대까지 멤버 — 늘 활성이라 4
    sta = _all_observations(PedcaEnv(_windowed_config(), window_us=WINDOW_US),
                            [{"sta": {1: ParamAction(pedca_enabled=False)}}])
    assert [(o.num_pedca, o.num_active_pedca) for o in sta] == [
        (4, 2), (3, 1), (3, 2), (3, 1), (3, 0), (3, 0)]  # STA 1이 빠짐: 창 2는 3·4, 창 3은 4


def test_multi_bss_and_short_or_zero_length_windows():
    """다중 BSS는 합계(둘째 BSS의 local ↔ 노드 id 변환 포함), 잘린 마지막 창은 그 겹침, 끝난 뒤 길이 0 창은 그 시각."""
    from pedca_sim.config import BssConfig

    two = SimConfig(sim_time=120_000, seed=21, bss=[
        BssConfig(num_sta=4, num_vo=2, num_pedca=1),
        BssConfig(num_sta=3, num_vo=1, num_pedca=1, activity_windows={1: [(30_000, 60_000)], 3: ()}),
    ])
    env = PedcaEnv(two, window_us=30_000)
    obs = [env.reset()] + [env.step({}).observation for _ in range(3)]
    assert [(o.num_pedca, o.num_active_pedca) for o in obs] == [(2, 1), (2, 2), (2, 1), (2, 1)]  # 101은 창 1만
    short = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=100_000, num_vo=2,
                                       activity_windows={1: [(95_000, 200_000)], 2: [(0, 90_000)]}),
                     window_us=30_000)
    seq = _all_observations(short)
    assert [(o.time_us, o.num_active_pedca) for o in seq] == [
        (30_000, 1), (60_000, 1), (90_000, 1), (100_000, 1)]  # 마지막 [90k, 100k): 1만(95k부터) 활성
    after = short.step({}).observation  # 길이 0 창 — 100k에 활성인가 (1: [95k, 200k))
    assert after.time_us == 100_000 and after.num_active_pedca == 1


def test_counting_does_not_touch_the_simulation():
    """관측 셈은 시뮬레이터 상태·RNG에 닿지 않는다 — 같은 설정의 직접 실행과 지문이 같다."""
    from pedca_sim.simulator import Simulator

    env = PedcaEnv(_windowed_config(seed=4), window_us=WINDOW_US)
    _all_observations(env)
    direct = Simulator(_windowed_config(seed=4))
    direct.run_until(SIM_US)
    assert result_fingerprint(env.sim.collect()) == result_fingerprint(direct.collect())


# ======================================================================
# 2. 기본 채움
# ======================================================================
def _obs(active_pedca=None, num_pedca=12, ds=40, mean=3_000.0, tail=7_000.0, coll=0.07, active=16) -> Observation:
    kwargs = dict(
        mean_latency_us=mean, tail_latency_us=tail, collision_rate=coll, window_index=1, time_us=1_000_000,
        tail_percentile=95.0, vo_success=100, vo_drop_rate=0.0, pedca_mean_latency_us=mean,
        legacy_mean_latency_us=float("nan"), fairness=1.0, ds_transmitted=ds, airtime_utilization=0.5,
        queue_depth_vo=0.1, current_action=Action.EDCA, num_sta=24, num_pedca=num_pedca, num_active_sta=active,
    )
    if active_pedca is not None:
        kwargs["num_active_pedca"] = active_pedca
    return Observation(**kwargs)


def test_default_fill_is_num_pedca_and_an_explicit_zero_stays():
    assert _obs().num_active_pedca == 12
    assert _obs(active_pedca=0).num_active_pedca == 0
    assert _obs(active_pedca=4).num_active_pedca == 4
    assert _obs(active_pedca=4).to_vector() == _obs(active_pedca=12).to_vector()  # AGILE-Q 상태 벡터 불변
    assert len(_obs().to_vector()) == 3


# ======================================================================
# 3. 로그 왕복
# ======================================================================
def _build_windowed(seed: int) -> SimConfig:
    return _windowed_config(seed=seed)


WINDOWED_SCENARIO = ScenarioSpec(
    name="v2-windowed", build=_build_windowed, window_us=WINDOW_US, phases=(PhaseSpec("all", 0, SIM_US),)
)


@pytest.fixture(scope="module")
def windowed_episode():
    return run_episode(WINDOWED_SCENARIO, PolicySpec("P0", DefaultPolicy), 1)


def test_the_decision_log_carries_num_active_pedca_and_round_trips(windowed_episode):
    ep = windowed_episode
    logged = [r["obs"] for r in ep.decisions[1:]] + [ep.final_obs]
    assert [o["num_active_pedca"] for o in logged] == EXPECTED_ACTIVE_PEDCA
    for raw in logged:
        raw = json.loads(json.dumps(raw))  # JSONL로 쓰고 읽은 것과 같다
        back = observation_from_log(raw)
        assert back.num_active_pedca == raw["num_active_pedca"]
        assert jsonable(back.to_dict()) == raw
        for fs in ("v1", "v2"):
            a, b = features_from_log(raw, fs), features_of(back, fs)
            assert type(a) is type(b) and _same(a, b)


def test_old_logs_without_the_key_still_load(windowed_episode):
    raw = dict(windowed_episode.decisions[3]["obs"])  # 창 2 — 활성 멤버 3, 멤버 4
    assert raw["num_active_pedca"] == 3 and raw["num_pedca"] == 4
    del raw["num_active_pedca"]
    assert observation_from_log(raw).num_active_pedca == 4
    assert features_from_log(raw, "v2").num_active_pedca == 4.0
    del raw["num_active_sta"]
    assert features_from_log(raw, "v1") == features_of(observation_from_log(raw), "v1")


def test_transitions_follow_the_requested_feature_set(windowed_episode):
    ep = run_episode(WINDOWED_SCENARIO, PolicySpec(
        "q", functools.partial(policy_from_snapshot, MenuQPolicy(seed=1, feature_set="v2").snapshot(), seed=2),
        learn=False, enforce_standard_actions=True), 1)
    v1 = transitions_from_records(ep.decisions, ep.final_obs, MENU_K8)
    v2 = transitions_from_records(ep.decisions, ep.final_obs, MENU_K8, feature_set="v2")
    assert all(type(t.features) is ObsFeatures for t in v1)
    assert all(type(t.features) is ObsFeaturesV2 and type(t.next_features) is ObsFeaturesV2 for t in v2)
    assert [t.next_features.num_active_pedca for t in v2] == [float(n) for n in EXPECTED_ACTIVE_PEDCA[1:]]
    assert all(_same(a.features[:4], b.features) for a, b in zip(v2, v1))
    with pytest.raises(ValueError, match="관측 특징 집합"):
        transitions_from_records(ep.decisions, ep.final_obs, MENU_K8, feature_set="v3")


# ======================================================================
# 4. v1 불변 — 변경 전 코드(작업 5, e7e7d7d)로 만든 다이제스트
# ======================================================================
def _grid() -> list[ObsFeatures]:
    """고정 입력 402개 — NaN 지연, 경계값 정확히 포함."""
    rng = random.Random(12345)
    grid = []
    for _ in range(400):
        grid.append(ObsFeatures(
            rng.choice([float("nan"), rng.uniform(1500, 4500)]),
            rng.choice([float("nan"), rng.uniform(4000, 12000)]),
            rng.uniform(0.03, 0.12), float(rng.randint(2, 20))))
    grid += [ObsFeatures(2500.0, 6000.0, 0.06, 5.0), ObsFeatures(3500.0, 9000.0, 0.09, 13.0)]
    return grid


def _fresh_transitions(grid) -> list[Transition]:
    return [Transition(grid[i], i % 8, -0.5 - 0.001 * i, grid[i + 1]) for i in range(300)]


def _legacy_dict(policy: MenuQPolicy) -> dict:
    data = policy.to_dict()
    assert data.pop("feature_set") == "v1" and data["format"] == "menu-q/1"
    assert "pedca_edges" not in data and "ds_edges" not in data
    return json.loads(json.dumps(data))


def test_fresh_v1_tabular_training_matches_the_pre_v2_code():
    grid = _grid()
    q = MenuQPolicy(seed=3)
    q.learn_batch(_fresh_transitions(grid), sweeps=2)
    assert _sha(_legacy_dict(q)) == "78b200d51dc9f8c8d669b2b8ce0c89d5cee7d8e74a0956a8a246e9302719ce9b"
    qa = MenuQPolicy(seed=3, use_active_sta=True)
    qa.learn_batch(_fresh_transitions(grid))
    assert _sha(_legacy_dict(qa)) == "f14b40d0a9bf7dab84617f94789fe4cd20ad588789d031c1dbf953c6007c1b49"
    # 명시적 v1 = 기본
    explicit = MenuQPolicy(seed=3, feature_set="v1")
    explicit.learn_batch(_fresh_transitions(grid), sweeps=2)
    assert explicit.to_dict() == q.to_dict() and explicit.bins == (4, 4, 4)


#: 로컬 체크포인트(git 밖) — 해시가 같을 때만 비교한다(다시 학습해 바뀌었으면 건너뛴다).
TABQ_V2_SHA = "e57e20ae2b38114ceda6fc4bee8ca3ec78513931ffd970b3ce5124aa354b1593"
DQN_SHA = "5f57554c37b4ee3e6ef31d47eb0630e237d0de7298bec27c6de70e15ba3caa37"


def _checkpoint(rel: str, sha: str) -> Path:
    path = RESULTS / rel
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        pytest.skip(f"{rel} 가 없거나 바뀌었다 — 변경 전 다이제스트와 비교할 수 없다")
    return path


def test_existing_tabular_checkpoint_acts_exactly_as_before():
    path = _checkpoint("tabq_v2/final.json", TABQ_V2_SHA)
    grid = _grid()
    pol = load_menu_policy(path, greedy=True)
    assert pol.feature_set == "v1" and "feature_set" not in json.loads(path.read_text())  # 작업 5의 파일
    assert load_menu_policy(path, feature_set="v1").q == pol.q
    assert _sha([list(pol._eval_choice(f)) for f in grid]) == (
        "950fa54fdd8fc09f1188e24a0554434467f6bfcfb6e26d765051275dd8f10f7e")
    assert _sha([list(pol.state_of(f)) for f in grid]) == (
        "17d1afb88420caca9affe64b634c292a2f7c3231fd02c51a6295676bba016b47")
    assert _sha([pol.q_values(f) for f in grid]) == "8b3fad14e2e53f5d1f682494e70978f1489cb6227634e2fc20e878e28df8442e"
    train = load_menu_policy(path, seed=7, epsilon=0.3)
    assert _sha([list(train.choose(f)) for f in grid[:200]]) == (
        "2e0ff6a62b3984369ea927a84acdf4b0789989a02c670e4705a3e6b7077e6fba")


def test_existing_dqn_checkpoint_acts_exactly_as_before():
    path = _checkpoint("dqn/final.npz", DQN_SHA)
    grid = _grid()
    pol = load_menu_policy(path, greedy=True)
    assert pol.feature_set == "v1" and pol.input_dim == 3 and pol.feature_center == FEATURE_CENTER
    assert _sha([list(pol._eval_choice(f)) for f in grid]) == (
        "d93b7196bb81ebc4583a53cb27fef89dea8050f9e05061629bf0d4aff36cae8d")
    train = load_menu_policy(path, seed=7, epsilon=0.3)
    assert _sha([list(train.choose(f)) for f in grid[:200]]) == (
        "95c1bbf4fea7db0ba35d7faa3a3b95879dcc225644269afd9b13651c7e0e7450")
    assert pol.q_values(grid[0]) == pytest.approx([
        -6.365693394999558, -6.621804818147894, -6.730931413777265, -5.61787328086553,
        -6.049885221350677, -6.020263383512775, -6.079203529382303, -6.310404778834784], abs=1e-12)


def test_v1_checkpoints_record_v1_and_old_ones_load_as_v1(tmp_path):
    q = MenuQPolicy(seed=1)
    data = q.to_dict()
    assert data["feature_set"] == "v1" and data["format"] == "menu-q/1"
    old = {k: v for k, v in data.items() if k != "feature_set"}  # 작업 5의 체크포인트
    assert MenuQPolicy.from_dict(old).feature_set == "v1"
    assert MenuQPolicy.from_dict(old, feature_set="v1").to_dict() == data
    d = MenuDQNPolicy(seed=1)
    snap = d.snapshot()
    assert snap["format"] == "menu-dqn/1" and snap["config"]["feature_set"] == "v1" and d.input_dim == 3
    old_snap = {**snap, "config": {k: v for k, v in snap["config"].items() if k != "feature_set"}}
    assert MenuDQNPolicy.from_snapshot(old_snap).feature_set == "v1"
    assert snapshot_feature_set(old_snap) == snapshot_feature_set(old) == "v1"


# ======================================================================
# 5. v2 — 상태·입력
# ======================================================================
def test_v2_state_differs_when_only_the_active_pedca_count_changes():
    low, high = _obs(active_pedca=4), _obs(active_pedca=12)  # S3a의 두 체제 — 활성 STA 16은 같다
    v1, v2 = MenuQPolicy(), MenuQPolicy(feature_set="v2")
    assert v1.state_of(features_of(low)) == v1.state_of(features_of(high))
    s_low, s_high = v2.state_of(features_of(low, "v2")), v2.state_of(features_of(high, "v2"))
    assert s_low != s_high and s_low[:3] == s_high[:3] == v1.state_of(features_of(low))
    assert (s_low[3], s_high[3]) == (0, 2)  # PEDCA_EDGES (5, 9, 13)
    assert v2.bins == (4, 4, 4, 4, 4)
    both = MenuQPolicy(feature_set="v2", use_active_sta=True)
    assert both.bins == (4, 4, 4, 4, 4, 4)
    assert both.state_of(features_of(low, "v2"))[3:] == (bucket(16, STA_EDGES), 0, bucket(40, DS_EDGES))


def test_v2_edges():
    assert PEDCA_EDGES == STA_EDGES == (5, 9, 13)
    assert [bucket(n, PEDCA_EDGES) for n in (0, 4, 5, 8, 10, 12, 13, 16)] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert DS_EDGES == (30, 50, 80)
    assert [bucket(n, DS_EDGES) for n in (0, 29, 30, 49, 50, 79, 80, 288)] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert bucket(float("nan"), DS_EDGES) == 3  # 측정 없음은 맨 위 칸 (bucket 규칙)


def test_dqn_v2_inputs():
    pol = MenuDQNPolicy(seed=1, feature_set="v2")
    assert pol.input_dim == 5 and pol.online.sizes[0] == 5 and pol.buffer.width == 6
    assert pol.feature_center == FEATURE_CENTER_V2 and pol.feature_scale == FEATURE_SCALE_V2
    assert MenuDQNPolicy(seed=1, feature_set="v2", use_active_sta=True).input_dim == 6
    f_low, f_high = features_of(_obs(active_pedca=4), "v2"), features_of(_obs(active_pedca=12), "v2")
    x = pol.vectors([f_low, f_high])
    assert x.shape == (2, 5) and (x[0] != x[1]).tolist() == [False, False, False, True, False]
    assert x[:, 3].tolist() == [(4 - 10) / 4, (12 - 10) / 4] and x[0, 4] == (40 - 50) / 75
    assert pol.q_values(f_low) != pol.q_values(f_high)
    nan = ObsFeaturesV2(*(float("nan"),) * 6)
    assert feature_vector([nan], True, feature_set="v2")[0, 3:].tolist() == [0.0, 0.0, 0.0]  # NaN = center
    # v1 경로의 기본 인자는 그대로
    v1 = ObsFeatures(3000.0, 7000.0, 0.07, 8.0)
    assert feature_vector([v1], False).tolist() == feature_vector([v1], False, FEATURE_CENTER).tolist()


def test_mixing_feature_sets_is_refused():
    v1f, v2f = ObsFeatures(3000.0, 7000.0, 0.07, 8.0), features_of(_obs(), "v2")
    with pytest.raises(ValueError, match="특징 집합"):
        MenuQPolicy().state_of(v2f)
    with pytest.raises(ValueError, match="특징 집합"):
        MenuQPolicy(feature_set="v2").state_of(v1f)
    with pytest.raises(ValueError, match="특징 집합"):
        MenuDQNPolicy(seed=1).vectors(v2f)
    with pytest.raises(ValueError, match="특징 집합"):
        MenuDQNPolicy(seed=1, feature_set="v2").vectors(v1f)
    with pytest.raises(ValueError, match="특징 집합"):
        ReplayBuffer(4, 6).add(Transition(v1f, 0, -0.5, v1f))
    with pytest.raises(ValueError, match="관측 특징 집합"):
        MenuQPolicy(feature_set="v4")  # 작업 묶음 2부터 v3은 실제 상수로 만들어진다(tests/test_v3_constants.py)
    with pytest.raises(ValueError, match="관측 특징 집합"):
        check_feature_set(None)
    with pytest.raises(ValueError, match="6개"):
        MenuDQNPolicy(seed=1, feature_set="v2", feature_center=FEATURE_CENTER)


def test_v2_policies_learn_online_and_in_batches():
    q = MenuQPolicy(seed=2, feature_set="v2", epsilon=0.0)
    q.select(_obs(active_pedca=4))
    q.update(-0.6, _obs(active_pedca=12))
    (state,) = q.visits
    assert len(state) == 5 and state[3] == 0 and q.updates == 1
    trs = [Transition(features_of(_obs(active_pedca=n), "v2"), 2, -0.6, features_of(_obs(active_pedca=n), "v2"))
           for n in (4, 12)]
    stats = q.learn_batch(trs)
    assert stats["updates"] == 2 and stats["states_visited"] == 2
    d = MenuDQNPolicy(seed=2, feature_set="v2", batch_size=2, epsilon=0.0)
    out = d.learn_batch(trs, steps=3, rng=np.random.default_rng(0))
    assert out["updates"] == 3 and math.isfinite(out["loss_mean"]) and d.buffer.s.shape[1] == 6
    d.select(_obs(active_pedca=4))
    d.update(-0.6, _obs(active_pedca=12))
    assert len(d.buffer) == 3


# ======================================================================
# 6. 체크포인트·스냅샷·스크립트
# ======================================================================
def _trained_v2() -> MenuQPolicy:
    q = MenuQPolicy(seed=3, feature_set="v2")
    q.learn_batch([Transition(features_of(_obs(active_pedca=n, ds=d), "v2"), n % 8, -0.6,
                              features_of(_obs(active_pedca=12), "v2")) for n in (2, 4, 12) for d in (10, 60, 200)])
    return q


def test_v2_tabular_checkpoint_round_trips_and_refuses_a_mismatch(tmp_path):
    q = _trained_v2()
    data = q.to_dict()
    assert data["format"] == "menu-q/2" and data["feature_set"] == "v2"
    assert data["pedca_edges"] == list(PEDCA_EDGES) and data["ds_edges"] == list(DS_EDGES)
    path = q.save(tmp_path / "f2.json")
    for loaded in (MenuQPolicy.load(path), load_menu_policy(path, feature_set="v2"),
                   policy_from_snapshot(json.loads(path.read_text()), feature_set="v2")):
        assert loaded.to_dict() == data and loaded.feature_set == "v2"
    probe = features_of(_obs(active_pedca=4, ds=60), "v2")
    assert load_menu_policy(path, greedy=True).greedy_index(probe) == q.greedy_index(probe)
    for loader in (lambda: MenuQPolicy.load(path, feature_set="v1"),
                   lambda: load_menu_policy(path, feature_set="v1"),
                   lambda: policy_from_snapshot(data, feature_set="v1")):
        with pytest.raises(ValueError, match="관측 특징 집합은 v2인데 v1로"):
            loader()
    v1_path = MenuQPolicy(seed=1).save(tmp_path / "f1.json")
    with pytest.raises(ValueError, match="관측 특징 집합은 v1인데 v2로"):
        load_menu_policy(v1_path, feature_set="v2")


def test_format_and_feature_set_must_agree():
    data = _trained_v2().to_dict()
    with pytest.raises(ValueError, match="어긋난다"):
        MenuQPolicy.from_dict({**data, "format": "menu-q/1"})  # v2 표를 옛 형식으로 — 옛 코드가 오독할 조합
    with pytest.raises(ValueError, match="어긋난다"):
        MenuQPolicy.from_dict({k: v for k, v in data.items() if k != "feature_set"})  # /2인데 기록 없음
    with pytest.raises(ValueError, match="알 수 없다"):
        MenuQPolicy.from_dict({**data, "feature_set": "v4"})  # (v3은 RL 재학습 작업 묶음 1에서 생겼다 — 없는 집합은 v4)
    with pytest.raises(ValueError, match="어긋난다"):
        MenuQPolicy.from_dict({**data, "feature_set": "v3"})  # v3 기록인데 /2 형식
    v1 = MenuQPolicy(seed=1).to_dict()
    with pytest.raises(ValueError, match="좌표"):
        MenuQPolicy.from_dict({**v1, "q": {"0,0,0,0,0": [0.0] * 8}})  # v2 상태 키가 v1 표에 섞임


def test_v2_dqn_checkpoint_and_snapshot_refuse_a_mismatch(tmp_path):
    d = MenuDQNPolicy(seed=4, feature_set="v2")
    snap = d.snapshot()
    assert snap["format"] == "menu-dqn/2" and snap["config"]["feature_set"] == "v2"
    assert snapshot_feature_set(snap) == "v2"
    path = d.save(tmp_path / "d2.npz")
    loaded = load_menu_policy(path, feature_set="v2")
    probe = features_of(_obs(active_pedca=4), "v2")
    assert loaded.feature_set == "v2" and loaded.q_values(probe) == d.q_values(probe)
    assert policy_from_snapshot(snap).q_values(probe) == d.q_values(probe)
    with pytest.raises(ValueError, match="관측 특징 집합은 v2인데 v1로"):
        load_menu_policy(path, feature_set="v1")
    with pytest.raises(ValueError, match="관측 특징 집합은 v2인데 v1로"):
        policy_from_snapshot(snap, feature_set="v1")
    with pytest.raises(ValueError, match="관측 특징 집합은 v1인데 v2로"):
        load_menu_policy(MenuDQNPolicy(seed=1).save(tmp_path / "d1.npz"), feature_set="v2")
    with pytest.raises(ValueError, match="어긋난다"):
        MenuDQNPolicy.from_snapshot({**snap, "format": "menu-dqn/1"})


def test_the_worker_uses_the_snapshot_feature_set():
    task = EpisodeTask(1, 0, "S2", None, SIM_SEED_BASE + 1_000, 7)
    sc = scenario_for(task, episode_us=300_000, phase_us=100_000, window_us=50_000)
    res = collect_episode((task, sc, MenuQPolicy(seed=1, feature_set="v2").snapshot(), 0.3))
    assert len(res["transitions"]) == 5 and res["rejections"] == 0
    assert all(type(t.features) is ObsFeaturesV2 for t in res["transitions"])
    # S2(8 → 16 → 8, VO 1–4 중 8대 구간은 1·2만 활성): 활성 P-EDCA 수가 2 ↔ 4로 바뀐다
    assert {t.next_features.num_active_pedca for t in res["transitions"]} == {2.0, 4.0}


def test_training_script_features_flag(tmp_path, capsys):
    assert tm.main(["--dry-run", "--features", "v2", "--out", str(tmp_path / "x")]) == 0
    assert "관측 특징 v2" in capsys.readouterr().out and not (tmp_path / "x").exists()
    assert tm.main(["--dry-run", "--out", str(tmp_path / "x")]) == 0
    assert "관측 특징 v1" in capsys.readouterr().out
    _, args = tm.parse_args([])
    assert tm.build_config(args)["feature_set"] == "v1"
    with pytest.raises(SystemExit):  # 없는 특징 집합 (v3은 작업 묶음 2부터 플래그 없이 돈다 — tests/test_rl_retrain_env.py)
        tm.main(["--dry-run", "--features", "v4", "--out", str(tmp_path / "x")])


TINY = ["--rounds", "1", "--episodes", "2", "--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50",
        "--stas", "4,8", "--workers", "1"]


def _config(*extra: str) -> dict:
    _, args = tm.parse_args(TINY + list(extra))
    return tm.build_config(args)


def test_tiny_v2_training_writes_v2_checkpoints_and_columns(tmp_path):
    out = tmp_path / "f2"
    result = tm.train(_config("--features", "v2"), out, log=lambda m: None)
    assert result["policy"].feature_set == "v2"
    data = json.loads((out / "final.json").read_text())
    assert data["format"] == "menu-q/2" and data["feature_set"] == "v2"
    assert json.loads((out / "config.json").read_text())["feature_set"] == "v2"
    with (out / "transitions.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 10 and list(rows[0])[-4:] == tm.TRANSITION_COLUMNS_V2_EXTRA
    assert all(r["s_active_pedca"] != "" and r["s_ds"] != "" for r in rows)
    assert "관측 특징 v2" in (out / "curve.md").read_text(encoding="utf-8")
    # 특징 집합을 바꾼 resume은 거부 (--resume 설정 대조)
    with pytest.raises(ValueError, match="feature_set"):
        tm.train(_config("--rounds", "2"), out, resume=True, log=lambda m: None)
    # v2 결과를 v2로 이어 달리기
    tm.train(_config("--features", "v2", "--rounds", "2"), out, resume=True, log=lambda m: None)
    assert load_menu_policy(out / "final.json", feature_set="v2").feature_set == "v2"


def test_resume_of_a_pre_v2_result_directory_is_v1(tmp_path):
    """`feature_set` 키가 없는 config.json(작업 5의 결과)은 v1로 이어 달린다 — 열도 v1 그대로."""
    out = tmp_path / "old"
    tm.train(_config(), out, log=lambda m: None)
    cfg_path = out / "config.json"
    cfg = json.loads(cfg_path.read_text())
    del cfg["feature_set"]
    cfg_path.write_text(json.dumps(cfg))
    tm.train(_config("--rounds", "2"), out, resume=True, log=lambda m: None)
    with (out / "transitions.csv").open(newline="", encoding="utf-8") as f:
        assert next(csv.reader(f)) == tm.TRANSITION_COLUMNS
    with pytest.raises(ValueError, match="feature_set"):
        tm.train(_config("--rounds", "3", "--features", "v2"), out, resume=True, log=lambda m: None)


def test_evaluation_script_features_flag(tmp_path, capsys):
    f1 = str(MenuQPolicy(seed=1).save(tmp_path / "f1.json"))
    f2 = str(_trained_v2().save(tmp_path / "f2.json"))
    out = str(tmp_path / "none")
    with pytest.raises(SystemExit):  # 기본 --features v1 — v2 체크포인트는 확인에 걸린다
        em.main(["--checkpoint", f2, "--dry-run", "--out", out])
    assert "관측 특징 집합은 v2인데 v1로" in capsys.readouterr().err
    assert em.main(["--checkpoint", f2, "--features", "v2", "--dry-run", "--out", out]) == 0
    assert "P3-menuQ(tabq, 특징 v2)" in capsys.readouterr().out
    assert em.main(["--checkpoint", f1, "--checkpoint", f2, "--features", "v1,v2", "--dry-run", "--out", out]) == 0
    text = capsys.readouterr().out
    assert "P3-menuQ(tabq, 특징 v1)" in text and "P3-menuQ-2(tabq, 특징 v2)" in text
    for bad in (["--features", "v1,v2,v1"], ["--features", "v2,v1"], ["--features", "v9"]):
        with pytest.raises(SystemExit):
            em.main(["--checkpoint", f1, "--checkpoint", f2, *bad, "--dry-run", "--out", out])
    assert not Path(out).exists()
    learned = em.load_learned([f1, f2], feature_sets=["v1", "v2"])
    assert [lp.feature_set for lp in learned] == ["v1", "v2"]
    assert snapshot_feature_set(learned[1].snapshot) == "v2"
