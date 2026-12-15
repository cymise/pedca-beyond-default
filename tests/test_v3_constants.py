"""관측 특징 v3의 실제 상수 — 정책 쪽 (RL 재학습 작업 묶음 2 A, DESIGN-agent-policy §7.14).

도출 자체(원천 기록 → 사분위·중앙값·표준편차 → 유효숫자 2자리)는 tests/test_rl_series.py가 원천 데이터로 다시 계산해 맞댄다.
여기서는 그 상수가 정책에 어떻게 들어가는지:

1. TabularQ v3 기본 경계 = `V3_EDGES` — S3 조성 셋이 (활성 STA 칸, 활성 P-EDCA 칸)으로 갈린다.
2. DQN v3 기본 = `FEATURE_CENTER_V3`·`FEATURE_SCALE_V3` + 지연 로그 변환. numpy 입력 = 순수 Python `feature_row`(비트 동일).
3. 체크포인트·스냅샷 왕복이 변환을 싣고, 작업 묶음 1의 v3 체크포인트(키 없음, 자리표시자)는 선형으로 되살아난다.
4. q_init 상수.
5. 13 µs 시기(2026-11-24 표준 타이밍 재도출 전)의 상수로 학습한 체크포인트는 그 상수로 되살아난다 — 새 기본 상수로 다시 해석되지 않는다
   (결정 133 ①, `menu_rl.*_13US`).
"""

from __future__ import annotations

import json
import math

import pytest

from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_rl import (
    FEATURE_CENTER_V3,
    FEATURE_CENTER_V3_13US,
    FEATURE_SCALE_V3,
    FEATURE_SCALE_V3_13US,
    V3_EDGES,
    V3_EDGES_13US,
    V3_LATENCY_TRANSFORM,
    V3_Q_INIT,
    V3_Q_INIT_13US,
    MenuQPolicy,
    ObsFeaturesV3,
    feature_row,
    load_menu_policy,
    policy_from_snapshot,
)

np = pytest.importorskip("numpy")
from pedca_sim.agent.menu_dqn import (  # noqa: E402
    FEATURE_CENTER_V3_PLACEHOLDER,
    INPUT_CLIP,
    LATENCY_SATURATION_US,
    MenuDQNPolicy,
    feature_vector,
)

#: S3 조성의 대표 관측 (평균·최악 지연은 원천 창의 조성별 중앙값 근처) — (활성 STA, 활성 P-EDCA)가 조성을 정한다.
VO4_BE12 = ObsFeaturesV3(2_300.0, 7_100.0, 0.11, 16.0, 4.0, 160.0)
VO12_BE12 = ObsFeaturesV3(9_900.0, 57_000.0, 0.33, 24.0, 12.0, 1_100.0)
VO12_BE0 = ObsFeaturesV3(9_900.0, 55_000.0, 0.36, 12.0, 12.0, 1_200.0)


def test_v3_tabular_edges_separate_the_three_s3_compositions():
    policy = MenuQPolicy(MENU_V2_BE, feature_set="v3")
    assert policy.v3_edges == V3_EDGES and policy.bins == (4, 4, 4, 4, 4, 4)
    states = {name: policy.state_of(f) for name, f in
              (("vo4_be12", VO4_BE12), ("vo12_be12", VO12_BE12), ("vo12_be0", VO12_BE0))}
    assert {k: s[3:5] for k, s in states.items()} == {"vo4_be12": (3, 0), "vo12_be12": (3, 2), "vo12_be0": (2, 2)}
    assert len(set(states.values())) == 3
    assert policy.state_of(VO4_BE12._replace(worst_vo_p95_us=float("nan")))[1] == 3   # NaN = 맨 위 칸(지금 규칙)
    for edges in V3_EDGES:
        assert list(edges) == sorted(set(edges))


def test_v3_dqn_inputs_use_log_latency_and_match_the_pure_python_row_bit_for_bit():
    dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=4)
    assert dqn.latency_transform == V3_LATENCY_TRANSFORM == "log"
    assert (dqn.feature_center, dqn.feature_scale) == (FEATURE_CENTER_V3, FEATURE_SCALE_V3)
    x = dqn.vectors(VO12_BE12)[0]
    assert x[0] == (math.log(9_900.0) - math.log(6_400.0)) / 0.99
    assert x[1] == (math.log(57_000.0) - math.log(33_000.0)) / 1.4
    assert x[2] == (0.33 - 0.26) / 0.093 and x[3] == (24.0 - 18.0) / 5.1 and x[5] == (1_100.0 - 1_100.0) / 490.0
    rng = np.random.default_rng(7)
    feats = [ObsFeaturesV3(float(rng.uniform(1, 2e5)), float(rng.uniform(1, 3e5)), float(rng.uniform(0, 0.6)),
                           float(rng.integers(0, 25)), float(rng.integers(0, 13)), float(rng.uniform(0, 3000)))
             for _ in range(200)]
    feats += [VO4_BE12._replace(mean_latency_us=float("nan"), worst_vo_p95_us=float("inf")),
              VO4_BE12._replace(collision_rate=float("nan")), VO4_BE12._replace(mean_latency_us=0.0)]
    batch = dqn.vectors(feats)
    for f, row in zip(feats, batch.tolist()):
        assert row == feature_row(f, True, FEATURE_CENTER_V3, FEATURE_SCALE_V3, feature_set="v3", latency_transform="log")
    nan_row = feature_row(feats[-3], True, FEATURE_CENTER_V3, FEATURE_SCALE_V3, feature_set="v3", latency_transform="log")
    assert nan_row[0] == (math.log(LATENCY_SATURATION_US) - math.log(6_400.0)) / 0.99   # 측정 없음 = 16 ms
    assert nan_row[1] == (math.log(LATENCY_SATURATION_US) - math.log(33_000.0)) / 1.4
    assert feature_row(feats[-2], True, FEATURE_CENTER_V3, FEATURE_SCALE_V3, feature_set="v3",
                       latency_transform="log")[2] == 0.0
    assert all(-INPUT_CLIP <= v <= INPUT_CLIP for row in batch.tolist() for v in row)
    # 같은 함수가 v1·v2의 numpy 식과도 같다(v1·v2는 numpy 경로 그대로)
    from pedca_sim.agent.menu_dqn import FEATURE_CENTER, FEATURE_SCALE
    from pedca_sim.agent.menu_rl import ObsFeatures

    v1 = ObsFeatures(2_700.0, float("nan"), 0.08, 9.0)
    assert feature_vector([v1], True, feature_set="v1")[0].tolist() == pytest.approx(
        feature_row(v1, True, FEATURE_CENTER, FEATURE_SCALE, feature_set="v1"), abs=1e-15)
    with pytest.raises(ValueError, match="선형"):
        feature_vector([v1], True, feature_set="v1", latency_transform="log")
    with pytest.raises(ValueError, match="latency_transform"):
        MenuDQNPolicy(MENU_V2_BE, feature_set="v3", latency_transform="sqrt")


def test_v3_checkpoints_record_the_transform_and_old_placeholder_checkpoints_stay_linear(tmp_path):
    dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=2, batch_size=2)
    path = dqn.save(tmp_path / "d.npz")
    loaded = load_menu_policy(path, feature_set="v3", greedy=True)
    assert loaded.latency_transform == "log" and loaded.feature_center == FEATURE_CENTER_V3
    snap = policy_from_snapshot(dqn.snapshot(), greedy=True)
    assert snap.latency_transform == "log"
    for f in (VO4_BE12, VO12_BE12, VO12_BE0):
        assert loaded.q_values(f) == dqn.q_values(f) == snap.q_values(f)
    # 작업 묶음 1의 v3 체크포인트: config에 latency_transform이 없고 자리표시자(선형)였다
    old = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=2, allow_placeholder=True)
    assert old.latency_transform == "linear" and old.feature_center == FEATURE_CENTER_V3_PLACEHOLDER
    snapshot = old.snapshot()
    snapshot["config"] = {k: v for k, v in snapshot["config"].items() if k != "latency_transform"}
    revived = policy_from_snapshot(snapshot, greedy=True)
    assert revived.latency_transform == "linear" and revived.placeholder_constants
    assert revived.q_values(VO12_BE12) == old.q_values(VO12_BE12)
    tab = MenuQPolicy(MENU_V2_BE, feature_set="v3", q_init=V3_Q_INIT)
    data = json.loads(json.dumps(tab.to_dict()))
    assert data["v3_edges"] == [list(e) for e in V3_EDGES] and data["placeholder_constants"] is False
    assert MenuQPolicy.from_dict(data).v3_edges == V3_EDGES and data["q_init"] == -33.0


def test_q_init_is_the_middle_of_the_reward_v3_median_bounds_over_one_minus_gamma():
    from experiments.menu_rl_constants import sig2

    # 표준 타이밍 원천(5-1 메뉴 v3, 6,300창 — 6-0 derivation.json)에서 보상 v3 중앙값 ∈ [−3.5466, −3.0380] → 가운데 −3.29 → −3.3
    lo, hi = -3.5465825552006867, -3.038013478031222
    assert sig2((lo + hi) / 2) == -3.3 and V3_Q_INIT == round(-3.3 / (1 - 0.9), 6) == -33.0
    # 13 µs 원천(7,350창)에서 [−3.8700, −3.4736] (tests/test_rl_series.py가 데이터로 다시 계산) → 가운데 −3.67 → −3.7
    lo, hi = -3.8700010610782902, -3.4736091791622425
    assert sig2((lo + hi) / 2) == -3.7 and V3_Q_INIT_13US == round(-3.7 / (1 - 0.9), 6) == -37.0


def test_standard_timing_constants_are_the_6_0_derivation():
    """결정 133 ①: 기본 상수 = 6-0 derivation.json의 `derived` 값(5-1 메뉴 v3 선택 기록 180개·6,300창). 13 µs 값은 다른 이름으로 남는다."""
    assert V3_EDGES == ((2_200.0, 6_400.0, 13_000.0), (6_400.0, 33_000.0, 110_000.0), (0.1, 0.26, 0.29),
                        (5.0, 9.0, 13.0), (5.0, 9.0, 13.0), (700.0, 1_100.0, 1_500.0))
    assert FEATURE_CENTER_V3 == (6_400.0, 33_000.0, 0.26, 18.0, 9.4, 1_100.0)
    assert FEATURE_SCALE_V3 == (0.99, 1.4, 0.093, 5.1, 3.7, 490.0)
    assert V3_LATENCY_TRANSFORM == "log" and V3_Q_INIT == -33.0
    assert V3_EDGES_13US == ((2_500.0, 7_600.0, 11_000.0), (7_500.0, 38_000.0, 69_000.0), (0.11, 0.33, 0.37),
                             (5.0, 9.0, 13.0), (5.0, 9.0, 13.0), (160.0, 810.0, 1_500.0))
    assert FEATURE_CENTER_V3_13US == (7_600.0, 38_000.0, 0.33, 18.0, 9.4, 810.0)
    assert FEATURE_SCALE_V3_13US == (0.81, 1.1, 0.12, 5.1, 3.7, 570.0) and V3_Q_INIT_13US == -37.0
    # 바꾸지 않는 것: 지연 대체값(VO 평균 도착 간격 — 트래픽 파라미터), 결정 81·86의 학습 Q 초기값
    from pedca_sim.agent.menu_rl import V3_Q_INIT_TABQ

    assert LATENCY_SATURATION_US == 16_000.0 and V3_Q_INIT_TABQ == -24.0


def test_13us_checkpoints_keep_their_constants_after_the_rederivation(tmp_path):
    """13 µs 시기에 학습한 체크포인트(옛 기본 상수가 실린 것)는 새 기본 상수가 아니라 실린 상수로 되살아난다."""
    from pedca_sim.agent.menu_pyforward import MenuDQNForwardPolicy, snapshot_to_json
    from pedca_sim.agent.menu_rl import Transition

    # TabularQ: 옛 기본 경계로 만든 정책(그때는 v3_edges=None이 이 값이었다)의 JSON 체크포인트
    tab = MenuQPolicy(MENU_V2_BE, feature_set="v3", v3_edges=V3_EDGES_13US, q_init=V3_Q_INIT_13US)
    tab.learn_batch([Transition(VO12_BE12, 3, -4.0, VO12_BE12)])
    path = tab.save(tmp_path / "t.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["v3_edges"] == [list(e) for e in V3_EDGES_13US] and data["q_init"] == -37.0
    revived = load_menu_policy(path, feature_set="v3", greedy=True)
    assert revived.v3_edges == V3_EDGES_13US != V3_EDGES and revived.q_init == -37.0
    # 두 경계가 칸을 다르게 가른다(같은 관측이 다른 상태) — 다시 해석되면 Q표가 다른 칸을 읽는다
    probe = ObsFeaturesV3(12_000.0, 80_000.0, 0.30, 24.0, 12.0, 1_000.0)
    assert revived.state_of(probe) == tab.state_of(probe) != MenuQPolicy(MENU_V2_BE, feature_set="v3").state_of(probe)
    assert revived.q_values(VO12_BE12) == tab.q_values(VO12_BE12)
    # DQN: 옛 기본 표준화(로그 지연)로 만든 정책의 체크포인트 — numpy 순전파와 순수 Python 순전파 모두 실린 상수로
    dqn = MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=3, batch_size=2, feature_center=FEATURE_CENTER_V3_13US,
                        feature_scale=FEATURE_SCALE_V3_13US, latency_transform="log", q_init=V3_Q_INIT_13US)
    loaded = load_menu_policy(dqn.save(tmp_path / "d.npz"), feature_set="v3", greedy=True)
    assert (loaded.feature_center, loaded.feature_scale) == (FEATURE_CENTER_V3_13US, FEATURE_SCALE_V3_13US)
    assert loaded.latency_transform == "log" and not loaded.placeholder_constants and loaded.q_init == -37.0
    snap = dqn.snapshot()
    pyf = MenuDQNForwardPolicy(json.loads(json.dumps(snapshot_to_json(snap))), greedy=True)
    assert (pyf.feature_center, pyf.feature_scale) == (FEATURE_CENTER_V3_13US, FEATURE_SCALE_V3_13US)
    for f in (VO4_BE12, VO12_BE12, VO12_BE0, probe):
        assert loaded.q_values(f) == dqn.q_values(f) == policy_from_snapshot(snap, greedy=True).q_values(f)
        assert pyf.q_values(f) == pytest.approx(dqn.q_values(f), rel=1e-12, abs=1e-12)
    assert MenuDQNPolicy(MENU_V2_BE, feature_set="v3", seed=3).vectors(probe).tolist() != loaded.vectors(probe).tolist()
