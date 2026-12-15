"""메뉴 RL (작업 5) — `ActionMenu`·이산화·TabularQ 갱신·ε·save/load·DQN 수식·하네스 거부 0.

고정하는 성질 여섯 묶음:

  1. 메뉴 — 결정 14의 K = 8(순서·이름·조합 표기 = 오라클 그리드 표기), 기본값 = Table 37-1, `menu[i]`가
     여섯 필드 전부의 strict 합법 `ParamAction`(새 사본), `index_of` 왕복, 표준 범위 검사는 기존 strict 경로.
  2. 이산화 — `bucket` 규칙(경계는 위 칸, NaN·inf는 맨 위), `AGILE_Q_EDGES` = `TabularQPolicy._discretize`,
     1 s 기본 경계, `num_active_sta` 플래그, 로그 dict와 Observation의 특징이 같다.
  3. TabularQ — 식 (14) 손계산(q_init 0·−7), 온라인 update·ε 감쇠, learn_batch의 순서·sweeps, 선택 규칙
     (학습 모드 동률 무작위·ε 탐색 / 평가 모드 결정적·시도한 행동만·미방문 상태 전역 최빈).
  4. ε 스케줄·save/load(JSON 비트 왕복)·스냅샷 분배.
  5. DQN — MLP 순전파·SGD 한 스텝 손계산, Huber 자르기, Adam 첫 스텝, 역전파 = 수치 미분, 타깃망 주기,
     작은 문맥 밴딧 학습, npz 저장·이어 학습 동일, 초기화(출력 편향 = q_init), 온라인 update.
  6. 하네스 — 메뉴 항목 8개 전부 strict env에서 거부 0, 창마다 적용 값 = 고른 항목; 결정 로그 → 전이 정렬.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import math
import pickle
import random
import sys
from pathlib import Path

import numpy as np
import pytest

from pedca_sim.agent import (
    MENU_K8,
    PEDCA_PARAM_KEYS,
    Action,
    ActionMenu,
    EpsilonSchedule,
    MenuQPolicy,
    Observation,
    ObsFeatures,
    ParamAction,
    TabularQPolicy,
    Transition,
    combo_label,
    load_menu_policy,
    parse_combo_label,
    policy_from_snapshot,
)
from pedca_sim.agent.menu import DEFAULT_PEDCA_FIELDS
from pedca_sim.agent.menu_dqn import (
    FEATURE_CENTER,
    FEATURE_SCALE,
    MLP,
    SGD,
    Adam,
    MenuDQNPolicy,
    ReplayBuffer,
    feature_vector,
    huber,
    huber_grad,
)
from pedca_sim.agent.menu_rl import (
    AGILE_Q_EDGES,
    DEFAULT_EDGES,
    STA_EDGES,
    bucket,
    features_from_log,
    features_of,
    transitions_from_records,
)
from pedca_sim.config import PedcaConfig
from pedca_sim.harness import PolicySpec, describe_action, observation_from_log, run_episode, s1_intel, s2_intel
from pedca_sim.harness.result import jsonable

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"

#: 결정 14 (DECISIONS.md, 2026-10-28)의 메뉴 — 순서가 인덱스다.
DECISION_14 = (
    "a2_cw1-3_ds0_p2_q1",
    "a2_cw1-3_ds0_p3_q1",
    "a2_cw1-3_ds0_p4_q1",
    "a2_cw7-7_ds0_p1_q2",
    "a2_cw7-7_ds0_p1_q1",
    "a2_cw3-7_ds0_p4_q1",
    "a2_cw1-3_ds0_p4_q2",
    "a2_cw1-3_ds0_p1_q1",
)

#: 작은 S1 — 4대, 0.45 s, 창 50 ms(창 9개 = 결정 8회). 작은 S2 — 구간 0.1 s × 3, 창 50 ms(결정 5회).
TINY_S1 = s1_intel(4, episode_us=450_000, window_us=50_000, warmup_windows=1)
TINY_S2 = s2_intel(((8, 100_000), (16, 100_000), (8, 100_000)), window_us=50_000, warmup_windows=1)


def _load(name: str):
    """`experiments/`는 패키지가 아니다 — 파일에서 적재하고 이름으로 등록한다."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _obs(mean=3_000.0, tail=7_000.0, coll=0.07, active=8, num_sta=16) -> Observation:
    return Observation(
        mean_latency_us=mean, tail_latency_us=tail, collision_rate=coll, window_index=1,
        time_us=1_000_000, tail_percentile=95.0, vo_success=100, vo_drop_rate=0.0,
        pedca_mean_latency_us=mean, legacy_mean_latency_us=float("nan"), fairness=1.0,
        ds_transmitted=10, airtime_utilization=0.5, queue_depth_vo=0.1, current_action=Action.EDCA,
        num_sta=num_sta, num_pedca=4, num_active_sta=active,
    )


def _feat(mean=3_000.0, tail=7_000.0, coll=0.07, active=8.0) -> ObsFeatures:
    return ObsFeatures(mean, tail, coll, active)


def _same_features(a: ObsFeatures, b: ObsFeatures) -> bool:
    return all((math.isnan(x) and math.isnan(y)) or x == y for x, y in zip(a, b))


def _two_item_menu() -> ActionMenu:
    return ActionMenu([("A", "a2_cw1-3_ds0_p4_q1"), ("B", "a2_cw7-7_ds0_p1_q2")])


# ======================================================================
# 1. 메뉴
# ======================================================================
def test_menu_k8_is_decision_14():
    assert len(MENU_K8) == 8
    assert MENU_K8.labels == DECISION_14
    assert MENU_K8.names == tuple(f"M{i}" for i in range(1, 9))
    assert MENU_K8.default_index == 3 and MENU_K8.default_name == "M4"
    for item in MENU_K8.items:
        assert item.pedca["aifsn"] == 2 and item.pedca["cwds"] == 0  # 결정 14: 전부 AIFSN 2 · CWds 0


def test_menu_labels_match_the_oracle_grid_notation():
    """조합 표기가 `oracle_grid.Combo.label`과 같고, 8개 전부 거친 72조합 안에 있다(§6.3의 재료)."""
    og = _load("oracle_grid")
    coarse = {c.label for c in og.coarse_grid()}
    for item in MENU_K8.items:
        assert og.Combo(**item.pedca).label == item.label
        assert item.label in coarse
    assert MENU_K8.label_of(MENU_K8.default_index) == og.DEFAULT_COMBO.label


def test_the_default_item_is_table_37_1():
    assert MENU_K8[3].pedca == {k: getattr(PedcaConfig(), k) for k in PEDCA_PARAM_KEYS} == DEFAULT_PEDCA_FIELDS


def test_getitem_returns_complete_strict_fresh_copies():
    for i in range(len(MENU_K8)):
        action = MENU_K8[i]
        assert isinstance(action, ParamAction)
        assert tuple(action.pedca) == PEDCA_PARAM_KEYS  # 여섯 필드 전부, 같은 순서
        assert action.edca == {} and action.pedca_enabled is None
        assert action.validate(strict=True) == []
    copy = MENU_K8[2]
    copy.pedca["psrc_threshold"] = 1  # 받은 쪽의 수정이 메뉴를 바꾸지 않는다
    assert MENU_K8[2].pedca["psrc_threshold"] == 4
    assert MENU_K8[2] is not MENU_K8[2]
    assert MENU_K8[-1] == MENU_K8[7] and MENU_K8["M3"] == MENU_K8[2] == MENU_K8["a2_cw1-3_ds0_p4_q1"]
    with pytest.raises(IndexError):
        MENU_K8[8]
    with pytest.raises(KeyError):
        MENU_K8["M9"]
    for bad in (True, 1.0, None):
        with pytest.raises(TypeError):
            MENU_K8[bad]
    assert list(MENU_K8) == [MENU_K8[i] for i in range(8)]


def test_index_of_round_trips_every_form():
    for i, item in enumerate(MENU_K8.items):
        assert MENU_K8.index_of(MENU_K8[i]) == i
        assert MENU_K8.index_of(item.label) == i
        assert MENU_K8.index_of(item.name) == i
        assert MENU_K8.index_of(dict(item.pedca)) == i
        assert MENU_K8.index_of(describe_action(MENU_K8[i])) == i  # 하네스 결정 로그의 action 칸
        assert MENU_K8.index_of(json.loads(json.dumps(describe_action(MENU_K8[i])))) == i


@pytest.mark.parametrize(
    "params, exc",
    [
        ("a2_cw7-7_ds0_p2_q2", ValueError),  # 메뉴 밖 조합 (§6.3 M5 후보였던 것)
        ("M9", ValueError),
        ({"aifsn": 2, "cwmin": 1}, ValueError),  # 여섯 필드가 아님
        (ParamAction(pedca=dict(MENU_K8.items[0].pedca), edca={"aifsn": {"VO": 2}}), ValueError),
        (ParamAction(pedca=dict(MENU_K8.items[0].pedca), pedca_enabled=True), ValueError),
        (3, TypeError),
        ({"kind": "param", "pedca": "x"}, TypeError),
    ],
)
def test_index_of_rejects_what_is_not_a_menu_item(params, exc):
    with pytest.raises(exc):
        MENU_K8.index_of(params)


@pytest.mark.parametrize(
    "items, match",
    [
        ([("X", "a2_cw1-3_ds0_p5_q1")], "표준"),  # PSRC 5 — strict 경로(PedcaConfig.validate)
        ([("X", "a3_cw1-3_ds0_p4_q1")], "표준"),  # AIFSN 3 reserved
        ([("X", "a2_cw1-3_ds3_p4_q1")], "표준"),  # CWds 3 reserved
        ([("X", "a2_cw2-3_ds0_p4_q1")], "표준"),  # CWmin 2 — 2^ECW−1 아님
        ([("X", "a2_cw1-3_ds0_p4_q0")], "표준"),  # QSRC 0
        ([("X", {"aifsn": 2, "cwmin": 1, "cwmax": 3, "cwds": 0, "psrc_threshold": 4})], "여섯 필드"),
        ([("X", ParamAction(pedca=dict(DEFAULT_PEDCA_FIELDS), edca={"aifsn": {"VO": 3}}))], "EDCA"),
        ([("X", ParamAction(pedca=dict(DEFAULT_PEDCA_FIELDS), pedca_enabled=False))], "pedca_enabled"),
        ([("X", "a2_cw1-3_ds0_p4_q1"), ("Y", "a2_cw1-3_ds0_p4_q1")], "같은 조합"),
        ([("X", "a2_cw1-3_ds0_p4_q1"), ("x", "a2_cw1-3_ds0_p3_q1")], "이름이 겹친다"),
        ([("bad name", "a2_cw1-3_ds0_p4_q1")], "이름"),
        ([], "하나도 없다"),
    ],
)
def test_menu_construction_refuses_bad_items(items, match):
    with pytest.raises(ValueError, match=match):
        ActionMenu(items)


def test_menu_construction_type_errors_and_bad_default():
    with pytest.raises(TypeError):
        ActionMenu(["a2_cw1-3_ds0_p4_q1"])  # (이름, 값) 쌍이 아님
    with pytest.raises(TypeError):
        ActionMenu([("X", 42)])
    with pytest.raises(ValueError, match="default"):
        ActionMenu([("X", "a2_cw1-3_ds0_p4_q1")], default="Y")


def test_menu_default_is_autodetected_from_table_37_1():
    menu = ActionMenu([("A", "a2_cw1-3_ds0_p4_q1"), ("B", "a2_cw7-7_ds0_p1_q2")])
    assert menu.default_index == 1 and menu.default_name == "B"
    assert ActionMenu([("A", "a2_cw1-3_ds0_p4_q1")]).default_index is None


def test_menu_dict_round_trip_and_json():
    data = json.loads(json.dumps(MENU_K8.to_dict()))
    assert ActionMenu.from_dict(data) == MENU_K8
    assert hash(ActionMenu.from_dict(data)) == hash(MENU_K8)
    data["items"][0]["label"] = "a2_cw7-7_ds0_p1_q2"
    with pytest.raises(ValueError, match="label"):
        ActionMenu.from_dict(data)
    with pytest.raises(ValueError, match="items"):
        ActionMenu.from_dict({"x": 1})


def test_combo_label_and_parse_round_trip():
    for label in DECISION_14:
        fields = parse_combo_label(label)
        assert tuple(fields) == PEDCA_PARAM_KEYS
        assert combo_label(fields) == label
    for bad in ("a2_cw1-3_ds0_p4", "x", "a2_cw1-3_ds0_p4_q1 ", 7):
        with pytest.raises(ValueError):
            parse_combo_label(bad)
    with pytest.raises(ValueError, match="빠진"):
        combo_label({"aifsn": 2})


# ======================================================================
# 2. 이산화
# ======================================================================
def test_bucket_semantics():
    edges = (1.0, 2.0, 3.0)
    assert [bucket(v, edges) for v in (-5.0, 0.5, 1.0, 1.5, 2.0, 2.999, 3.0, 99.0)] == [0, 0, 1, 1, 2, 2, 3, 3]
    for v in (float("nan"), float("inf"), float("-inf")):
        assert bucket(v, edges) == 3  # 측정 없음 = 최악 칸 (TabularQPolicy와 같다)


def test_agile_edges_reproduce_tabular_q_discretization():
    """`AGILE_Q_EDGES`의 칸 = `TabularQPolicy._discretize` (무작위 관측 + 경계값 + NaN)."""
    tq = TabularQPolicy()
    mq = MenuQPolicy(edges=AGILE_Q_EDGES)
    rng = random.Random(5)
    values = [(rng.uniform(-100, 20_000), rng.uniform(0, 40_000), rng.uniform(0, 1.2)) for _ in range(500)]
    values += [(4_000.0, 8_000.0, 0.25), (8_000.0, 16_000.0, 0.5), (12_000.0, 24_000.0, 0.75),
               (16_000.0, 32_000.0, 1.0), (0.0, 0.0, 0.0), (float("nan"), float("nan"), 0.1)]
    for mean, tail, coll in values:
        obs = _obs(mean, tail, coll)
        assert mq.state_of(features_of(obs)) == tq._discretize(obs), (mean, tail, coll)


def test_default_edges_for_the_one_second_regime():
    q = MenuQPolicy()
    assert q.edges == DEFAULT_EDGES and q.bins == (4, 4, 4)
    assert q.state_of(_feat(2_400, 5_900, 0.059)) == (0, 0, 0)
    assert q.state_of(_feat(2_500, 6_000, 0.06)) == (1, 1, 1)  # 경계값은 위 칸
    assert q.state_of(_feat(3_200, 8_000, 0.08)) == (2, 2, 2)
    assert q.state_of(_feat(3_600, 9_500, 0.12)) == (3, 3, 3)
    assert q.state_of(_feat(float("nan"), float("nan"), 0.07)) == (3, 3, 1)


def test_active_sta_flag_adds_the_fourth_coordinate():
    off = MenuQPolicy()
    on = MenuQPolicy(use_active_sta=True)
    assert len(off.state_of(_feat(active=16))) == 3 and on.bins == (4, 4, 4, 4)
    assert STA_EDGES == (5, 9, 13)
    expected = {4: 0, 6: 1, 8: 1, 10: 2, 12: 2, 14: 3, 16: 3}
    for n, b in expected.items():
        assert on.state_of(_feat(active=float(n)))[3] == b, n
    with pytest.raises(ValueError):
        MenuQPolicy(edges=((1, 2, 3), (1, 2, 3)))  # 세 묶음이 아님
    with pytest.raises(ValueError):
        MenuQPolicy(edges=((3, 2, 1), (1, 2, 3), (1, 2, 3)))  # 증가하지 않음


def test_features_from_log_match_the_observation_round_trip():
    obs = _obs(mean=float("nan"), tail=float("nan"), coll=0.0, active=8)
    logged = json.loads(json.dumps(jsonable(obs.to_dict())))
    assert logged["mean_latency_us"] is None  # JSON에는 NaN이 없다
    assert _same_features(features_from_log(logged), features_of(observation_from_log(logged)))
    assert _same_features(features_from_log(logged), features_of(obs))
    legacy = dict(logged)
    del legacy["num_active_sta"]
    assert features_from_log(legacy).num_active_sta == 16.0  # 옛 로그 — num_sta로 채운다
    with pytest.raises(TypeError):
        features_from_log(None)


# ======================================================================
# 3. TabularQ
# ======================================================================
def test_q_update_is_equation_14_by_hand():
    """α 0.5, γ 0.9 — 손으로 계산한 값과 같다 (q_init 0과 −7 둘 다)."""
    q = MenuQPolicy(alpha=0.5, gamma=0.9, q_init=0.0)
    s, s2 = (0, 0, 0), (1, 1, 1)
    assert q.td_update(s, 2, -0.6, s2) == pytest.approx(-0.6)  # target −0.6 + 0.9·0
    assert q.q[s][2] == pytest.approx(-0.3)
    q.td_update(s2, 5, -0.8, s)  # max Q(s) = 0 (다른 행동이 0)
    assert q.q[s2][5] == pytest.approx(-0.4)
    td = q.td_update(s, 2, -0.5, s2)  # max Q(s2) = 0 → target −0.5, td = −0.2
    assert td == pytest.approx(-0.2) and q.q[s][2] == pytest.approx(-0.4)
    assert q.visits[s] == [0, 0, 2, 0, 0, 0, 0, 0] and q.updates == 3

    q7 = MenuQPolicy(alpha=0.5, gamma=0.9)  # q_init −7
    assert q7.td_update(s, 2, -0.6, s2) == pytest.approx(0.1)  # −0.6 + 0.9·(−7) − (−7)
    assert q7.q[s][2] == pytest.approx(-6.95)
    assert q7.q[s][0] == -7.0 and q7.q[s2] == [-7.0] * 8


def test_learn_batch_applies_transitions_in_order_with_sweeps():
    s_feat, s2_feat = _feat(2_400, 5_900, 0.059), _feat(3_200, 8_000, 0.08)
    t1 = Transition(s_feat, 2, -0.6, s2_feat)
    t2 = Transition(s_feat, 2, -1.0, s2_feat)
    a = MenuQPolicy(alpha=0.5, gamma=0.0, q_init=0.0)
    b = MenuQPolicy(alpha=0.5, gamma=0.0, q_init=0.0)
    a.learn_batch([t1, t2])
    b.learn_batch([t2, t1])
    # γ = 0: Q = α r2 + (1−α) α r1 — 순서가 결과를 정한다
    assert a.q[(0, 0, 0)][2] == pytest.approx(0.5 * -1.0 + 0.5 * 0.5 * -0.6)
    assert b.q[(0, 0, 0)][2] == pytest.approx(0.5 * -0.6 + 0.5 * 0.5 * -1.0)
    c, d = MenuQPolicy(epsilon=0.3), MenuQPolicy(epsilon=0.3)
    stats = c.learn_batch([t1, t2], sweeps=2)
    d.learn_batch([t1, t2])
    d.learn_batch([t1, t2])
    assert c.q == d.q and stats["updates"] == 4 and stats["states_visited"] == 1
    assert c.epsilon == 0.3  # 라운드 갱신은 ε를 건드리지 않는다
    with pytest.raises(ValueError):
        c.learn_batch([t1], sweeps=0)
    with pytest.raises(ValueError, match="유한"):
        c.learn_batch([Transition(s_feat, 2, float("nan"), s2_feat)])
    with pytest.raises(ValueError, match="범위"):
        c.td_update((0, 0, 0), 8, -0.5, (0, 0, 0))


def test_online_update_matches_equation_14_and_decays_epsilon():
    q = MenuQPolicy(alpha=0.5, gamma=0.9, q_init=0.0, epsilon=0.2, epsilon_decay=0.5, epsilon_min=0.05, seed=1)
    q.update(-1.0, _obs())  # select 전 — 아무것도 하지 않는다
    assert q.q == {} and q.epsilon == 0.2
    obs1, obs2 = _obs(2_400, 5_900, 0.059), _obs(3_200, 8_000, 0.08)
    action = q.select(obs1)
    index = MENU_K8.index_of(action)
    q.update(-0.6, obs2)
    assert q.q[(0, 0, 0)][index] == pytest.approx(0.5 * -0.6)
    assert q.epsilon == pytest.approx(0.1)
    q.update(-0.6, obs2)
    q.update(-0.6, obs2)
    assert q.epsilon == pytest.approx(0.05)  # 하한


def test_training_mode_breaks_ties_randomly_and_explores():
    picks = set()
    for seed in range(40):
        q = MenuQPolicy(epsilon=0.0, seed=seed)
        q.select(_obs())
        assert q.last_mode == "greedy-tie" and q.last_rationale.endswith("greedy-tie")
        picks.add(q.last_index)
    assert len(picks) >= 6  # 처음엔 Q가 전부 같아 무작위
    q = MenuQPolicy(epsilon=1.0, seed=3)
    seen = set()
    for _ in range(400):
        q.select(_obs())
        assert q.last_mode == "explore"
        seen.add(q.last_index)
    assert seen == set(range(8))


def test_greedy_mode_is_deterministic_uses_tried_actions_and_falls_back():
    q = MenuQPolicy(alpha=1.0, gamma=0.0, q_init=0.0, greedy=True, seed=1)
    a_state = q.state_of(_feat(2_400, 5_900, 0.059))
    q.td_update(a_state, 2, -0.3, a_state)
    q.td_update(a_state, 4, -0.5, a_state)
    # 미시도 행동의 Q(0)는 시도한 것(−0.3)보다 크지만 증거가 아니다 — 평가 모드는 시도한 것 중에서
    state_before = q.rng.getstate()
    assert MENU_K8.index_of(q.select(_obs(2_400, 5_900, 0.059))) == 2
    assert q.last_rationale == "M3 greedy"
    assert q.rng.getstate() == state_before  # 평가 모드는 난수를 뽑지 않는다
    # 학습 모드라면 미시도(0)가 이긴다
    q.greedy = False
    q.epsilon = 0.0
    assert q.choose(_feat(2_400, 5_900, 0.059))[0] not in (2, 4)
    q.greedy = True
    # 미방문 상태 → 방문 수로 가중한 최빈 평가 선택 = M3
    b_state = q.state_of(_feat(3_200, 8_000, 0.08))
    q.td_update(b_state, 6, -0.2, b_state)  # 방문 1 — M7
    assert q.select(_obs(3_600, 9_500, 0.12)) == MENU_K8[2] and q.last_mode == "unseen"
    # 학습이 전혀 없으면 기본 항목(M4)
    empty = MenuQPolicy(greedy=True)
    assert empty.select(_obs()) == MENU_K8[3] and empty.last_rationale == "M4 unseen"
    assert empty.greedy_index(_feat()) == 3


# ======================================================================
# 4. ε 스케줄·save/load·스냅샷
# ======================================================================
def test_epsilon_schedule_per_round():
    sched = EpsilonSchedule()
    assert sched(1) == pytest.approx(0.3) and sched(2) == pytest.approx(0.27) and sched(3) == pytest.approx(0.243)
    assert sched(17) == pytest.approx(0.3 * 0.9**16)
    assert sched(18) == pytest.approx(0.3 * 0.9**17) and sched(18) > 0.05
    assert sched(19) == 0.05 and sched(100) == 0.05
    values = [sched(r) for r in range(1, 40)]
    assert values == sorted(values, reverse=True)
    assert EpsilonSchedule(0.5, 1.0, 0.1)(30) == 0.5
    for bad in ((1.5, 0.9, 0.05), (0.3, 0.0, 0.05), (0.3, 1.2, 0.05), (0.1, 0.9, 0.2)):
        with pytest.raises(ValueError):
            EpsilonSchedule(*bad)
    for bad_round in (0, -1, True, 1.0):
        with pytest.raises(ValueError):
            sched(bad_round)


def _trained_tabq(**kwargs) -> MenuQPolicy:
    q = MenuQPolicy(seed=2, **kwargs)
    rng = random.Random(9)
    transitions = [
        Transition(_feat(rng.uniform(2_000, 4_000), rng.uniform(5_000, 10_000), rng.uniform(0.05, 0.1),
                         rng.choice((4.0, 8.0, 16.0))),
                   rng.randrange(8), -rng.uniform(0.4, 1.1),
                   _feat(rng.uniform(2_000, 4_000), rng.uniform(5_000, 10_000), rng.uniform(0.05, 0.1)))
        for _ in range(300)
    ]
    q.learn_batch(transitions)
    return q


def test_tabq_save_load_round_trip_is_bit_exact(tmp_path):
    q = _trained_tabq(use_active_sta=True)
    path = q.save(tmp_path / "q.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == "menu-q/1" and data["menu"] == MENU_K8.to_dict()
    loaded = MenuQPolicy.load(path)
    assert loaded.to_dict() == q.to_dict()
    assert loaded.q == q.q and loaded.visits == q.visits and loaded.updates == q.updates == 300
    rng = random.Random(4)
    for _ in range(200):
        f = _feat(rng.uniform(1_500, 5_000), rng.uniform(3_000, 12_000), rng.uniform(0, 0.2), rng.choice((4.0, 16.0)))
        assert loaded.greedy_index(f) == q.greedy_index(f) and loaded.q_values(f) == q.q_values(f)
    over = MenuQPolicy.load(path, epsilon=0.7, greedy=True, seed=5)
    assert over.epsilon == 0.7 and over.greedy and over.q == q.q


def test_policy_from_snapshot_gives_fresh_picklable_instances():
    q = _trained_tabq()
    make = functools.partial(policy_from_snapshot, q.snapshot(), seed=3, epsilon=0.4)
    a, b = make(), pickle.loads(pickle.dumps(make))()
    assert a is not b and a.q == b.q == q.q and a.epsilon == 0.4 and not a.greedy
    assert policy_from_snapshot(q.snapshot(), greedy=True).greedy
    with pytest.raises(ValueError, match="형식"):
        policy_from_snapshot({"format": "nope"})
    bad = q.to_dict()
    bad["q"] = {"0,0,0": [0.0] * 3}
    with pytest.raises(ValueError, match="행동 수"):
        MenuQPolicy.from_dict(bad)
    with pytest.raises(ValueError, match="형식"):
        MenuQPolicy.from_dict({**q.to_dict(), "format": "menu-dqn/1"})


def test_load_menu_policy_dispatches_on_the_extension(tmp_path):
    q_path = _trained_tabq().save(tmp_path / "a.json")
    d_path = MenuDQNPolicy(seed=1).save(tmp_path / "b.npz")
    assert isinstance(load_menu_policy(q_path), MenuQPolicy)
    assert isinstance(load_menu_policy(d_path), MenuDQNPolicy)
    with pytest.raises(ValueError, match="확장자"):
        load_menu_policy(tmp_path / "c.txt")
    with pytest.raises(ValueError, match=".npz"):
        MenuDQNPolicy(seed=1).save(tmp_path / "d.bin")


# ======================================================================
# 5. DQN
# ======================================================================
def test_mlp_forward_by_hand():
    net = MLP([np.array([[1.0, -1.0], [2.0, 0.5]]), np.array([[1.0], [-2.0]])],
              [np.array([0.5, -1.0]), np.array([0.25])])
    # x = [1, 2]: z = [1 + 4 + 0.5, −1 + 1 − 1] = [5.5, −1] → ReLU [5.5, 0] → 5.5 + 0.25
    out = net.forward(np.array([[1.0, 2.0], [0.0, 0.0]]))
    assert out.shape == (2, 1)
    assert out[0, 0] == pytest.approx(5.75)
    assert out[1, 0] == pytest.approx(0.5 * 1.0 + 0.0 + 0.25)  # z = [0.5, −1] → [0.5, 0]
    assert net.sizes == (2, 2, 1)
    with pytest.raises(ValueError):
        MLP([np.zeros((2, 3)), np.zeros((2, 1))], [np.zeros(3), np.zeros(1)])  # 층 사이 모양 불일치


def _tiny_dqn(**kwargs) -> MenuDQNPolicy:
    """메뉴 2 · 은닉 2 · 입력 3, 가중치를 손으로 정한 망 (SGD 손계산용)."""
    p = MenuDQNPolicy(_two_item_menu(), hidden=(2,), optimizer="sgd", lr=0.1, gamma=0.5, batch_size=1,
                      seed=0, **kwargs)
    MenuDQNPolicy._set_params(p.online, [
        np.array([[1.0, -1.0], [0.0, 0.0], [0.0, 0.0]]), np.array([0.0, 0.5]),
        np.array([[1.0, 2.0], [3.0, -1.0]]), np.array([0.0, 0.0]),
    ])
    p.target.load_params(p.online)
    return p


# 표준화 뒤 입력이 [1, 0, 0]인 특징과 [0, 0, 0]인 특징.
_X1 = [[FEATURE_CENTER[0] + FEATURE_SCALE[0], FEATURE_CENTER[1], FEATURE_CENTER[2], FEATURE_CENTER[3]]]
_X0 = [list(FEATURE_CENTER)]


def test_dqn_sgd_step_by_hand():
    """q(x1) = [1, 2], q_target(x0) = [1.5, −0.5] → y = 1 + 0.5·1.5 = 1.75, δ = −0.75 — 기울기·갱신을 손으로."""
    p = _tiny_dqn(target_sync=10)
    assert p.vectors(np.array(_X1)).tolist() == [[1.0, 0.0, 0.0]]
    assert p.online.forward(p.vectors(np.array(_X1))).tolist() == [[1.0, 2.0]]
    loss = p.train_step(np.array(_X1), np.array([0]), np.array([1.0]), np.array(_X0))
    assert loss == pytest.approx(0.5 * 0.75**2)
    w0, b0, w1, b1 = p.online.params()
    assert w1 == pytest.approx(np.array([[1.075, 2.0], [3.0, -1.0]]))
    assert b1 == pytest.approx(np.array([0.075, 0.0]))
    assert w0 == pytest.approx(np.array([[1.075, -1.0], [0.0, 0.0], [0.0, 0.0]]))  # 둘째 은닉은 ReLU 0 → 기울기 0
    assert b0 == pytest.approx(np.array([0.075, 0.5]))
    assert p.q_values(ObsFeatures(*_X1[0]))[0] == pytest.approx(1.15 * 1.075 + 0.075)
    assert p.target.params()[2].tolist() == [[1.0, 2.0], [3.0, -1.0]]  # 아직 동기화 전


def test_huber_and_td_clipping():
    d = np.array([0.5, 2.0, -3.0])
    assert huber(d).tolist() == pytest.approx([0.125, 1.5, 2.5])
    assert huber_grad(d).tolist() == [0.5, 1.0, -1.0]
    p = _tiny_dqn()
    p.train_step(np.array(_X1), np.array([0]), np.array([10.0]), np.array(_X0))  # δ = 1 − 10.75 → 잘려서 −1
    assert p.online.params()[2][0, 0] == pytest.approx(1.0 + 0.1 * 1.0)


def test_adam_first_and_second_step():
    params = [np.array([1.0, -2.0])]
    opt = Adam(lr=0.01)
    g1 = np.array([0.5, -4.0])
    opt.step(params, [g1])
    assert params[0].tolist() == pytest.approx([0.99, -1.99], abs=1e-9)  # 첫 스텝 = lr·sign(g)
    g2 = np.array([1.0, 1.0])
    m = 0.9 * 0.1 * g1 + 0.1 * g2
    v = 0.999 * 0.001 * g1**2 + 0.001 * g2**2
    expected = np.array([0.99, -1.99]) - 0.01 * (m / (1 - 0.9**2)) / (np.sqrt(v / (1 - 0.999**2)) + 1e-8)
    opt.step(params, [g2])
    assert params[0].tolist() == pytest.approx(expected.tolist())
    assert opt.t == 2
    sgd_params = [np.array([1.0])]
    SGD(0.5).step(sgd_params, [np.array([2.0])])
    assert sgd_params[0].tolist() == [0.0]


def test_backprop_matches_finite_differences():
    rng = np.random.default_rng(3)
    net = MLP.init((3, 5, 4, 2), rng, out_scale=1.0)
    x = rng.normal(size=(6, 3))
    weight = rng.normal(size=(6, 2))

    def loss() -> float:
        return float((net.forward(x) * weight).sum())

    out, cache = net.forward_cache(x)
    grads = net.backward(cache, weight)
    eps = 1e-6
    for param, grad in zip(net.params(), grads):
        flat, gflat = param.reshape(-1), grad.reshape(-1)
        for i in range(flat.size):
            keep = flat[i]
            flat[i] = keep + eps
            up = loss()
            flat[i] = keep - eps
            down = loss()
            flat[i] = keep
            assert (up - down) / (2 * eps) == pytest.approx(gflat[i], rel=1e-5, abs=1e-7)


def test_target_network_syncs_every_target_sync_steps():
    p = _tiny_dqn(target_sync=3)
    before = [a.copy() for a in p.target.params()]
    batch = (np.array(_X1), np.array([0]), np.array([1.0]), np.array(_X0))
    p.train_step(*batch)
    p.train_step(*batch)
    assert all(np.array_equal(a, b) for a, b in zip(p.target.params(), before))
    p.train_step(*batch)
    assert all(np.array_equal(a, b) for a, b in zip(p.target.params(), p.online.params()))
    assert p.train_steps_done == 3


def test_dqn_learns_a_small_contextual_bandit():
    """γ = 0, 두 문맥 — 문맥 A에서는 항목 0, B에서는 항목 1이 좋다. 경사 스텝 600번이면 greedy가 맞힌다."""
    p = MenuDQNPolicy(_two_item_menu(), gamma=0.0, seed=4, greedy=True, q_init=-0.75)
    rng = np.random.default_rng(1)
    transitions = []
    for _ in range(200):
        ctx = rng.integers(2)
        feat = _feat(2_300.0 if ctx == 0 else 3_400.0, 5_500.0 if ctx == 0 else 9_000.0, 0.07)
        action = int(rng.integers(2))
        good = action == ctx
        transitions.append(Transition(feat, action, (-0.5 if good else -1.0) + rng.normal(0, 0.05), feat))
    stats = p.learn_batch(transitions, steps=600, rng=np.random.default_rng(2))
    assert stats["updates"] == 600 and stats["buffer"] == 200
    assert p.greedy_index(_feat(2_300.0, 5_500.0, 0.07)) == 0
    assert p.greedy_index(_feat(3_400.0, 9_000.0, 0.07)) == 1


def test_dqn_save_load_then_continue_is_identical(tmp_path):
    rng = np.random.default_rng(6)

    def batch(n):
        return [Transition(_feat(*rng.uniform((2_000, 5_000, 0.05), (4_000, 10_000, 0.1))), int(rng.integers(8)),
                           -float(rng.uniform(0.4, 1.0)), _feat(*rng.uniform((2_000, 5_000, 0.05), (4_000, 10_000, 0.1))))
                for _ in range(n)]

    p = MenuDQNPolicy(seed=11, target_sync=7)
    p.learn_batch(batch(50), steps=20)
    q = MenuDQNPolicy.load(p.save(tmp_path / "p.npz"))
    for a, b in zip(p.online.params() + p.target.params(), q.online.params() + q.target.params()):
        assert np.array_equal(a, b)
    assert q.optimizer.t == p.optimizer.t == 20 and q.train_steps_done == 20
    assert len(q.buffer) == 50 and np.array_equal(q.buffer.s[:50], p.buffer.s[:50])
    more = batch(30)
    p.learn_batch(more, steps=15, rng=np.random.default_rng(7))
    q.learn_batch(more, steps=15, rng=np.random.default_rng(7))
    for a, b in zip(p.online.params() + p.target.params(), q.online.params() + q.target.params()):
        assert np.array_equal(a, b)
    # 저장된 미니배치 난수 상태도 되살아난다 (seed를 주지 않으면)
    r = MenuDQNPolicy.load(p.save(tmp_path / "p2.npz"))
    p.learn_batch([], steps=3)
    r.learn_batch([], steps=3)
    assert all(np.array_equal(a, b) for a, b in zip(p.online.params(), r.online.params()))
    # 워커 스냅샷은 같은 Q를 낸다
    w = MenuDQNPolicy.from_snapshot(pickle.loads(pickle.dumps(p.snapshot())), epsilon=0.2)
    f = _feat()
    assert w.q_values(f) == p.q_values(f) and w.epsilon == 0.2 and len(w.buffer) == 0


def test_dqn_initialization_and_inputs():
    p = MenuDQNPolicy(seed=1)
    assert p.online.sizes == (3, 32, 32, 8) and MenuDQNPolicy(seed=1, use_active_sta=True).online.sizes[0] == 4
    assert p.online.biases[-1].tolist() == [-7.0] * 8  # 출력 편향 = q_init
    q = p.q_values(_feat())
    assert max(abs(v + 7.0) for v in q) < 0.1  # 처음 Q는 행동 사이에 거의 같다
    x = feature_vector([_feat(float("nan"), float("nan"), float("nan"), float("nan"))], use_active_sta=True)
    assert x.tolist() == [[5.0, 5.0, 0.0, 0.0]]  # 측정 없음 = 16 ms → 표준화 뒤 상한 5로 잘림
    assert feature_vector([_feat(0.0, 0.0, 1.0, 100.0)], use_active_sta=True).tolist() == [[-5.0, -4.466666666666667, 5.0, 5.0]]
    assert MenuDQNPolicy(seed=1).online.params()[0].tolist() == p.online.params()[0].tolist()  # seed 결정성
    with pytest.raises(ValueError):
        MenuDQNPolicy(hidden=())
    with pytest.raises(ValueError):
        MenuDQNPolicy(optimizer="rmsprop")
    with pytest.raises(ValueError):
        MenuDQNPolicy(seed=-1)


def test_dqn_online_update_and_greedy_mode():
    p = MenuDQNPolicy(seed=2, batch_size=2, epsilon=0.2, epsilon_decay=0.5, epsilon_min=0.05)
    p.select(_obs())
    p.update(-0.7, _obs(3_200, 8_000, 0.08))
    assert len(p.buffer) == 1 and p.train_steps_done == 0 and p.epsilon == pytest.approx(0.1)
    p.select(_obs(3_200, 8_000, 0.08))
    p.update(-0.6, _obs())
    assert len(p.buffer) == 2 and p.train_steps_done == 1 and p.epsilon == pytest.approx(0.05)
    g = MenuDQNPolicy(seed=2, greedy=True)
    for arr in g.online.params():
        arr[...] = 0.0  # Q가 전부 같다 → argmax는 낮은 인덱스
    before = g.rng.getstate()
    assert g.select(_obs()) == MENU_K8[0] and g.last_rationale == "M1 greedy"
    assert g.rng.getstate() == before
    buf = ReplayBuffer(2)
    for r in (-1.0, -2.0, -3.0):
        buf.add(Transition(_feat(), 0, r, _feat()))
    assert len(buf) == 2 and sorted(buf.r.tolist()) == [-3.0, -2.0]  # 가득 차면 가장 오래된 것부터
    with pytest.raises(ValueError):
        ReplayBuffer(0)


# ======================================================================
# 6. 하네스
# ======================================================================
class CyclePolicy:
    """창마다 메뉴 항목을 차례로 낸다 — 8개 전부를 strict env에 넣어 보기 위한 정책."""

    def __init__(self) -> None:
        self.i = 0

    def select(self, obs):
        action = MENU_K8[self.i % len(MENU_K8)]
        self.i += 1
        return action


def test_every_menu_item_is_accepted_by_the_strict_harness():
    ep = run_episode(TINY_S1, PolicySpec("cycle", CyclePolicy, enforce_standard_actions=True), 3)
    assert ep.kpi["decisions"] == 8 and ep.kpi["actions_applied"] == 8 and ep.kpi["rejections"] == 0
    for k, record in enumerate(ep.decisions[1:]):
        applied = record["info"]["bss_params"][0]["pedca"]  # 그 창 동안 걸린 값
        assert combo_label(applied) == MENU_K8.labels[k]
        assert MENU_K8.index_of(record["action"]) == k


@pytest.mark.parametrize("algo", ["tabq", "dqn"])
def test_menu_policies_run_in_the_harness_without_rejections(algo):
    base = MenuQPolicy(seed=1) if algo == "tabq" else MenuDQNPolicy(seed=1)
    spec = PolicySpec(algo, functools.partial(policy_from_snapshot, base.snapshot(), seed=4, epsilon=0.5),
                      enforce_standard_actions=True, learn=False)
    ep = run_episode(TINY_S2, spec, 2)
    assert ep.kpi["decisions"] == 5 and ep.kpi["actions_applied"] == 5 and ep.kpi["rejections"] == 0
    assert ep.policy_meta["actions"] == list(MENU_K8.labels)  # 하네스가 메뉴를 결과 파일에 싣는다
    modes = [r["rationale"].split()[1] for r in ep.decisions[1:]]
    assert set(modes) <= {"explore", "greedy", "greedy-tie"}


def test_transitions_from_records_are_aligned_with_the_decision_log():
    spec = PolicySpec("q", functools.partial(policy_from_snapshot, MenuQPolicy(seed=1).snapshot(), seed=4,
                                             epsilon=0.5), learn=False)
    ep = run_episode(TINY_S2, spec, 2)
    ts = transitions_from_records(ep.decisions, ep.final_obs, MENU_K8)
    decided = [r for r in ep.decisions if r["decided"]]
    assert len(ts) == len(decided) == 5
    for k, (t, record) in enumerate(zip(ts, decided)):
        assert _same_features(t.features, features_from_log(record["obs"]))
        assert t.action == MENU_K8.index_of(record["action"]) and t.reward == record["reward"]
        nxt = ts[k + 1].features if k + 1 < len(ts) else features_from_log(ep.final_obs)
        assert _same_features(t.next_features, nxt)  # s'(k) = s(k + 1)
    assert decided[0]["obs"]["window_index"] == 0  # 첫 결정의 입력 = warm-up 창(기본값으로 돈 창)
    # 행동이 없는 레코드는 메뉴 정책의 것이 아니다 / 거부 창은 기본으로 넣고 원하면 뺀다
    broken = [dict(r) for r in ep.decisions]
    broken[2]["action"] = None
    with pytest.raises(ValueError, match="행동이 없다"):
        transitions_from_records(broken, ep.final_obs, MENU_K8)
    marked = [dict(r) for r in ep.decisions]
    marked[3]["rejection"] = "ValueError: x"
    assert len(transitions_from_records(marked, ep.final_obs, MENU_K8)) == 5
    assert len(transitions_from_records(marked, ep.final_obs, MENU_K8, skip_rejected=True)) == 4
