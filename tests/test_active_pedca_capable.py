"""관측의 활성 P-EDCA STA 수 — P-EDCA 지원 기준 (결정 83 ②, `EnvOptions.active_pedca_capable`, 기본 끔).

1. 선택지 모양 — 기본 `EnvOptions`의 `to_dict`·`env_kwargs`·작업 JSON(`menu_rl_s3train.env_options_dict`)은 그대로, 켰을 때만 키가 생긴다.
2. 끔이 없는 실행에서는 지원 = 멤버라 **관측이 비트 동일**하다(게이트가 STA를 끄고 켜는 설정에서 창마다 관측 dict·시뮬레이션 지문) — 특징 v3
   상수(`menu_rl.V3_EDGES` 등, 끔 없는 S3 기록에서 잡았다)의 분포가 그대로라는 근거.
3. 끔(⑦ "off") 뒤: 멤버 기준은 0, 지원 기준은 활성 VO STA 수. S3 조성에서 TabularQ 상태 칸 — 멤버 기준이면 끈 VO12·BE12가 VO4·BE12와
   같은 칸(활성 STA 칸 3, 활성 P-EDCA 칸 0)이 되고, 지원 기준이면 VO12·BE12는 (3, 2)로 갈린다.
"""

from __future__ import annotations

import json

import pytest

from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.env import EnvOptions
from pedca_sim.agent.menu import MENU_V2_BE, MENU_V2_BE_OFF
from pedca_sim.agent.menu_rl import V3_EDGES, MenuQPolicy, features_of
from pedca_sim.harness.spec import s3_static_intel
from pedca_sim.scenarios import intel_1144_config

OFF = MENU_V2_BE_OFF.index_of("OFF")


def test_option_shape_and_job_json():
    from experiments import menu_rl_s3train as s3t

    assert EnvOptions().to_dict() == {"obs_window_us": None, "obs_v3": False, "reward": "v1"}
    assert EnvOptions().env_kwargs() == {} and EnvOptions().is_default
    on = EnvOptions(obs_v3=True, active_pedca_capable=True)
    assert on.to_dict()["active_pedca_capable"] is True and on.env_kwargs()["active_pedca_capable"] is True
    assert "active_pedca_capable" not in s3t.env_options_dict(s3t.S3T_ENV)          # 시범 1의 작업 JSON 그대로
    back = s3t.env_options_dict(EnvOptions(**{**s3t.env_options_dict(s3t.S3T_ENV), "active_pedca_capable": True}))
    assert EnvOptions(**back).active_pedca_capable is True
    with pytest.raises(TypeError, match="active_pedca_capable"):
        EnvOptions(active_pedca_capable=1)


def _gated_env(capable: bool):
    """8 STA(VO 1–6 = P-EDCA STA, BE 7–8), VO 4–6은 [100, 250) ms에만 활성 — 활성 P-EDCA 수가 창마다 바뀐다."""
    windows = {4: [(100_000, 250_000)], 5: [(100_000, 250_000)], 6: [(100_000, 250_000)]}
    cfg = intel_1144_config(8, 1600, pedca=True, seed=2, sim_time_us=350_000, num_vo=6, activity_windows=windows)
    env = PedcaEnv(cfg, window_us=50_000, enforce_standard_actions=True, active_pedca_capable=capable)
    return env


def _canon(value):
    """NaN까지 같은 것으로 비교하려고 JSON 문자열로(`json`은 NaN을 `NaN`으로 쓴다)."""
    return json.dumps(value, sort_keys=True)


def _run(env, actions):
    obs = [env.reset(2).to_dict()]
    for action in actions:
        obs.append(env.step(action).observation.to_dict())
    res = env.sim.collect()
    return obs, (res.total_transmissions, res.medium_collisions, [s.pedca_txops for s in res.sta_stats])


def test_without_off_capability_equals_membership_bit_for_bit():
    actions = [MENU_V2_BE[i] for i in (0, 7, 3, 12, 1, 5)]   # K = 14, BE 3 ↔ 5
    member = _run(_gated_env(False), actions)
    capable = _run(_gated_env(True), actions)
    assert _canon(member) == _canon(capable)
    assert [o["num_active_pedca"] for o in capable[0]] == [3, 3, 6, 6, 6, 3, 3]   # 게이트가 바꾸는 활성 P-EDCA 수
    # K = 15 메뉴로 끔 없이 고른 것도 같다(⑦ "original"은 무연산)
    assert _canon(_run(_gated_env(True), [MENU_V2_BE_OFF[i] for i in (0, 7, 3, 12, 1, 5)])[0]) == _canon(capable[0])


def test_after_off_membership_counts_zero_and_capability_counts_active_vo():
    actions = [MENU_V2_BE_OFF[i] for i in (0, OFF, OFF, OFF, 2, OFF)]
    member, _ = _run(_gated_env(False), actions)
    capable, _ = _run(_gated_env(True), actions)
    # 첫 관측(행동 전)·켬 창은 같고, 끔 창은 멤버 0 대 활성 VO 수(게이트대로 3·6·6·3).
    assert [o["num_active_pedca"] for o in member] == [3, 3, 0, 0, 0, 3, 0]
    assert [o["num_active_pedca"] for o in capable] == [3, 3, 6, 6, 6, 3, 3]
    assert [o["num_pedca"] for o in capable] == [o["num_pedca"] for o in member] == [6, 6, 0, 0, 0, 6, 0]
    for a, b in zip(member, capable):
        assert _canon({k: v for k, v in a.items() if k != "num_active_pedca"}) == _canon(
            {k: v for k, v in b.items() if k != "num_active_pedca"})


@pytest.mark.parametrize("capable", [False, True], ids=["member", "capable"])
def test_s3_off_state_collision_is_resolved_by_capability(capable):
    """S3 조성(24 STA): 끈 VO12·BE12의 TabularQ (활성 STA 칸, 활성 P-EDCA 칸) — 멤버 기준이면 VO4·BE12와 같은 (3, 0)."""
    policy = MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", seed=1)
    states = {}
    for comp, (vo, be) in {"vo4_be12": (4, 12), "vo12_be12": (12, 12)}.items():
        spec = s3_static_intel(vo, be, 160, episode_us=300_000, window_us=100_000, warmup_windows=1)
        env = PedcaEnv(spec.build(1), window_us=100_000, obs_v3=True, active_pedca_capable=capable)
        env.reset(1)
        env.step(MENU_V2_BE_OFF[OFF])
        obs = env.step(MENU_V2_BE_OFF[OFF]).observation
        assert obs.num_pedca == 0
        features = features_of(obs, "v3")
        states[comp] = (policy.state_of(features)[3], policy.state_of(features)[4])
        assert obs.num_active_pedca == (vo if capable else 0)
    assert V3_EDGES[3] == V3_EDGES[4] == (5.0, 9.0, 13.0)
    if capable:
        assert states == {"vo4_be12": (3, 0), "vo12_be12": (3, 2)}
    else:
        assert states == {"vo4_be12": (3, 0), "vo12_be12": (3, 0)}   # 결정 83 ②가 막으려는 겹침
