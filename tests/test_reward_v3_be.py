"""결정 75·77 — 보상 v3 = −(L̄/16 ms + q⁹⁵(최악 VO STA)/16 ms + c + b), b = **창 전체 BE 굶주림 지시자**(결정 77: 같은 관측 창에
활성 BE STA가 있고 그 STA들의 BE 성공 전송 합계가 0이면 1, 아니면 0 — 결정 75의 "무전송 STA 비율"을 대체).
`EnvOptions(reward="v3")` / `PedcaEnv(reward_weights=RewardWeightsV3())`, 기본 끔. DESIGN-agent-policy §7.13.

1. 합성 입력(`be_starvation_window`) — BE STA 없음 = 0, 전원 굶음 = 1, 한 STA만 한 번 성공 = 0(부분 굶김은 b에 들지 않는다).
2. 실제 실행 — 활성 BE STA(트래픽 설정 + 게이트, AP 제외)와 성공(ACK/BA로 확인된 BE MSDU, 성공 처리 시각이 창 안)을 시뮬레이터 기록으로
   따로 세어 env 값과 맞댄다. 미끄럼 창이 게이트 경계(꺼짐·켜짐)를 넘을 때 모집단 = 창에 게이트가 걸린 BE STA. 합성 굶김 BE STA.
3. 보상 v3 = 보상 v2 − b(같은 관측), 결정 로그 → 전이.
4. 16000 B VO12 + BE12 펼쳐 넣기, M1 대 M1+BE5 — 행동 뒤 1 s 창에서 BE5는 b = 1(BE 성공 0건), M1은 b = 0(BE 성공이 있다).
5. 끄면 비트 동일 — 이 플래그 전 코드(b5bce54)로 계산한 골든, 기본·v2 env의 관측 dict에 새 키 없음.
6. 학습·평가 스크립트 — `--reward v3`, `config.json`의 `reward`·`reward_weights`, `--resume` 비교.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.env import EnvOptions, be_starvation_window
from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_rl import transitions_from_records
from pedca_sim.agent.types import Observation, RewardWeightsV2, RewardWeightsV3, reward_weights
from pedca_sim.config import spans_overlap
from pedca_sim.harness import PolicySpec, run_episode, s1_intel
from pedca_sim.harness.result import jsonable
from pedca_sim.config import apply_paper_timing
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.sta import STA

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
BE_KEYS = ("num_active_be_sta", "num_be_success", "num_be_zero_success_sta", "be_starvation_indicator")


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


def _sha(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=repr).encode()).hexdigest()


#: 이 플래그 전 코드(b5bce54 — 결정 67 커밋도 같은 값)로 계산한 골든: BE STA가 있고 게이트가 바뀌는 env 실행(메뉴 v2-BE 순환,
#: 50 ms 결정 · 100 ms 미끄럼 창 · 관측 v3)의 관측·보상·info, 보상 v1과 v2. **옛 타이밍** 값이다 — 2026-11-23 표준 타이밍
#: 정렬(결정 126, 127, 129, 130) 뒤로는 재현 프리셋(`apply_paper_timing`)을 입힌 같은 실행이 이 값을 낸다.
LEGACY_GOLDEN_FLAG_OFF = {
    "v1": "fb667018f99209207b07263555de3e57bf0515a6ed29265b0f4a7c64fa9d2d4a",
    "v2": "19448dead254a486d82fd5cf0f4e12ad12d3d2fba9c9008274953c46f3186222",
}
#: BE STA 3·4는 100 ms에 게이트가 꺼지고 5는 150 ms에 켜진다. VO STA는 1·2, BE STA는 3–8(intel_1144_config(8) — 0467r1 표).
GATES = {3: [(0, 100_000)], 4: [(0, 100_000)], 5: [(150_000, 300_000)]}


#: 표준 타이밍 기본(2026-11-23)에서 재생성한 같은 실행의 골든 — 플래그를 끈 경로의 지문 고정.
GOLDEN_FLAG_OFF = {
    "v1": "3765dc4f779129829b5708b6a1ca7e0ab4dcef54f49a8e90db604e65b1cd510c",
    "v2": "26f209f67db0e24edca74864d8762ec4914c3e4a5f21987593e5d931a11abb85",
}


def _config(seed: int = 4, gates=GATES, sim_time_us: int = 300_000, paper: bool = False):
    cfg = intel_1144_config(8, 160, pedca=True, seed=seed, sim_time_us=sim_time_us, activity_windows=gates)
    return apply_paper_timing(cfg) if paper else cfg


def _run(env: PedcaEnv, seed: int, cycle: bool = True):
    """(관측, 보상, info) 목록 — 첫 항목은 reset 관측(보상 없음)."""
    out = [(env.reset(seed), None, None)]
    k, done = 0, False
    while not done:
        k += 1
        res = env.step(MENU_V2_BE[(k * 5) % len(MENU_V2_BE)] if cycle else {})
        out.append((res.observation, res.reward, res.info))
        done = res.terminated
    return out


def _digest(paper: bool = False, **kw) -> str:
    env = PedcaEnv(_config(paper=paper), window_us=50_000, obs_window_us=100_000, obs_v3=True, **kw)
    rows = _run(env, 4)
    payload = [jsonable(rows[0][0].to_dict())] + [
        [jsonable(o.to_dict()), jsonable(r), jsonable(i)] for o, r, i in rows[1:]]
    return _sha([payload, env.sim.channel.transmission_count, env.sim.clock])


# ======================================================================
# 1. 합성 입력
# ======================================================================
def test_no_active_be_sta_gives_zero():
    assert be_starvation_window([], {}) == {
        "num_active_be_sta": 0, "num_be_success": 0, "num_be_zero_success_sta": 0, "be_starvation_indicator": 0}
    assert be_starvation_window([], {13: 0, 14: 5})["be_starvation_indicator"] == 0  # 모집단 밖 STA는 세지 않는다


def test_all_active_be_stas_starved_gives_one():
    out = be_starvation_window([13, 14, 15], {})
    assert out == {"num_active_be_sta": 3, "num_be_success": 0, "num_be_zero_success_sta": 3, "be_starvation_indicator": 1}
    assert be_starvation_window([13, 14], {13: 0, 14: 0})["be_starvation_indicator"] == 1
    assert be_starvation_window([13], {13: 0, 99: 50})["be_starvation_indicator"] == 1  # 모집단 밖 STA의 성공은 구하지 않는다


def test_one_sta_succeeding_once_while_the_rest_starve_gives_zero():
    out = be_starvation_window([16, 13, 14, 15], {13: 1})
    assert out == {"num_active_be_sta": 4, "num_be_success": 1, "num_be_zero_success_sta": 3, "be_starvation_indicator": 0}
    # 부분 굶김은 b에 들지 않는다(결정 77·47) — 성공 1건이든 400건이든, 굶는 STA가 몇이든 b = 0
    for successes in ({13: 400}, {13: 1, 14: 1, 15: 1, 16: 1}, {13: 1, 14: 0}):
        assert be_starvation_window([13, 14, 15, 16], successes)["be_starvation_indicator"] == 0
    assert be_starvation_window([13, 14], {13: 40, 14: 2, 99: 7})["num_be_success"] == 42


def test_reward_v3_is_reward_v2_minus_b_on_synthetic_observations():
    base = Observation(
        mean_latency_us=3_200.0, tail_latency_us=7_000.0, collision_rate=0.1, window_index=1, time_us=1,
        tail_percentile=95.0, vo_success=5, vo_drop_rate=0.0, pedca_mean_latency_us=math.nan,
        legacy_mean_latency_us=math.nan, fairness=1.0, ds_transmitted=3, airtime_utilization=0.5, queue_depth_vo=0.0,
        current_action=None, num_sta=8, num_pedca=2, worst_vo_p95_us=8_000.0,
    )
    for b, total in ((0, 3), (1, 0)):
        obs = replace(base, num_active_be_sta=12, num_be_success=total, num_be_zero_success_sta=11 if total else 12,
                      be_starvation_indicator=b)
        assert RewardWeightsV3().compute(obs) == pytest.approx(RewardWeightsV2().compute(obs) - b)
    zero = replace(base, be_starvation_indicator=0)
    assert RewardWeightsV3().compute(zero) == RewardWeightsV2().compute(zero)  # b = 0이면 정확히 같다
    assert RewardWeightsV3().compute(replace(zero, be_starvation_indicator=1)) == pytest.approx(-(0.2 + 0.5 + 0.1 + 1.0))
    nan_tail = replace(zero, worst_vo_p95_us=math.nan, be_starvation_indicator=1)
    assert RewardWeightsV3().compute(nan_tail) == pytest.approx(-(0.2 + 1.0 + 0.1 + 1.0))  # 결측 규칙은 v2와 같다
    with pytest.raises(ValueError, match="be_starvation_indicator"):
        RewardWeightsV3().compute(base)  # env가 b를 계산하지 않은 관측
    with pytest.raises(ValueError, match="worst_vo_p95_us"):
        RewardWeightsV3().compute(replace(zero, worst_vo_p95_us=None))
    with pytest.raises(ValueError, match="w_be"):
        RewardWeightsV3(w_be=0)
    assert type(reward_weights("v3")) is RewardWeightsV3 and RewardWeightsV3().w_be == 1.0


# ======================================================================
# 2. 실제 실행 — 독립 셈과 맞대기, 미끄럼 창이 게이트 경계를 넘을 때
# ======================================================================
def _independent(env: PedcaEnv, start: int, end: int) -> tuple[list, int, int]:
    """시뮬레이터 기록만으로 센 (활성 BE STA, 무전송 STA 수, BE 성공 합계) — BE 상향 트래픽 = 트래픽 설정의 full buffer BE(non-AP),
    활성 = 게이트가 [start, end)에 한 틱이라도 걸림, 성공 = BE `tx_success`의 처리 시각(end_time) ∈ [start, end)."""
    active, zero, total = [], 0, 0
    for sta in env.sim.stations:
        if sta.is_ap or "BE" not in sta.bss.traffic.full_buffer_acs or sta.vo_enabled:
            continue
        spans = sta.bss.activity_of(sta.id)
        if spans is not None and not spans_overlap(spans, start, end):
            continue
        active.append(sta.id)
        n = sum(start <= f.end_time < end for f in sta.edcafs["BE"].tx_success)
        zero += n == 0
        total += n
    return active, zero, total


def test_sliding_windows_across_gate_edges_count_only_gated_be_stas_and_successes_inside_the_window():
    """50 ms 결정 · 100 ms 미끄럼 창. BE STA 3·4는 100 ms에 꺼지고 5는 150 ms에 켜진다.
    - 창 [50, 150) ms: 3·4는 활성(앞 절반), 5는 아직 아니다 → 모집단 {3, 4, 6, 7, 8}.
    - 창 [100, 200) ms: 3·4는 게이트가 꺼져 모집단 밖 — 남은 큐로 BE를 보내도 세지 않는다. 5는 켜짐 → {5, 6, 7, 8}.
    모든 창의 셈이 시뮬레이터 기록으로 따로 센 값과 같다."""
    env = PedcaEnv(_config(), window_us=50_000, obs_window_us=100_000, reward_weights=RewardWeightsV3())
    rows = _run(env, 4, cycle=False)
    by_time = {o.time_us: o for o, _, _ in rows}
    for o, reward, _ in rows:
        start = max(0, o.time_us - 100_000)
        active, zero, total = _independent(env, start, o.time_us)
        assert (o.num_active_be_sta, o.num_be_zero_success_sta, o.num_be_success) == (len(active), zero, total), o.time_us
        assert o.be_starvation_indicator == (1 if active and total == 0 else 0)
        if reward is not None:
            assert reward == RewardWeightsV3().compute(o)
    assert _independent(env, 50_000, 150_000)[0] == [3, 4, 6, 7, 8] and by_time[150_000].num_active_be_sta == 5
    assert _independent(env, 100_000, 200_000)[0] == [5, 6, 7, 8] and by_time[200_000].num_active_be_sta == 4
    assert by_time[100_000].num_active_be_sta == 5  # 첫 창 [0, 100): 3·4·6·7·8 (5는 150 ms부터)
    # AP는 하향 BE를 보내도 세지 않는다 — 모집단은 언제나 non-AP BE STA(최대 6대)다
    assert all(o.num_active_be_sta <= 6 for o, _, _ in rows)


@pytest.fixture
def starving_be(monkeypatch):
    """지정한 BE STA가 처음부터 전송하지 못하게 한다(합성 굶김)."""
    starved: set = set()
    original = STA.update

    def update(self, now, channel):
        if self.id in starved:
            return None
        return original(self, now, channel)

    monkeypatch.setattr(STA, "update", update)
    return starved


@pytest.mark.parametrize("ids", [(3, 4, 5, 6, 7, 8), (3, 4, 5), ()], ids=["all", "half", "none"])
def test_starved_be_stas_in_a_real_run(starving_be, ids):
    """BE STA 6대 중 `ids`가 전송하지 못한다(합성 굶김). 전원이면 창마다 b = 1. 절반이면 나머지 셋이 성공하는 창은 b = 0이다 —
    굶는 STA가 있어도 창 합계가 1건 이상이면 0(결정 77). 셈(활성 수·성공 합계·무전송 STA 수)은 기록으로 따로 센 값과 같다."""
    starving_be.update(ids)
    env = PedcaEnv(_config(gates=None, sim_time_us=200_000), window_us=50_000, obs_window_us=100_000,
                   reward_weights=RewardWeightsV3())
    rows = _run(env, 4, cycle=False)
    indicators = []
    for o, reward, _ in rows:
        active, zero, total = _independent(env, max(0, o.time_us - 100_000), o.time_us)
        assert o.num_active_be_sta == len(active) == 6 and o.num_be_zero_success_sta == zero >= len(ids)
        assert o.num_be_success == total and o.be_starvation_indicator == (1 if total == 0 else 0)
        indicators.append(o.be_starvation_indicator)
        if reward is not None:
            assert reward == pytest.approx(RewardWeightsV2().compute(o) - o.be_starvation_indicator)
    if len(ids) == 6:
        assert indicators == [1] * len(rows)
    else:
        assert indicators == [0] * len(rows)  # 이 실행에서는 남은 BE STA가 100 ms 창마다 적어도 한 번 성공한다
    if ids == (3, 4, 5):
        assert all(not env.sim.stations[i].edcafs["BE"].tx_success for i in ids)  # 굶긴 STA는 끝까지 0


def test_no_be_traffic_gives_zero_in_a_real_run():
    config = intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=150_000, num_vo=4)  # 전원 VO = BE 없음
    env = PedcaEnv(config, window_us=50_000, reward_weights=RewardWeightsV3())
    for o, reward, _ in _run(env, 1, cycle=False):
        assert (o.num_active_be_sta, o.num_be_success, o.num_be_zero_success_sta, o.be_starvation_indicator) == (0, 0, 0, 0)
        if reward is not None:
            assert reward == RewardWeightsV2().compute(o)


# ======================================================================
# 3. 보상 v3 = 보상 v2 − b (실제 관측), 결정 로그 → 전이
# ======================================================================
def test_reward_v3_equals_reward_v2_minus_b_through_the_harness():
    base = s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=2)

    class Cycle:
        def __init__(self):
            self.i = 0

        def select(self, obs):
            self.i += 1
            return MENU_V2_BE[(self.i * 3) % len(MENU_V2_BE)]

    spec = PolicySpec("cycle", Cycle, enforce_standard_actions=True)
    v2 = run_episode(replace(base, env_options=EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v2")), spec, 2)
    v3 = run_episode(replace(base, env_options=EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v3")), spec, 2)
    assert v2.fingerprint == v3.fingerprint  # 보상은 시뮬레이션을 바꾸지 않는다
    assert v3.env_options["reward"] == "v3" and not any(k in v2.decisions[1]["obs"] for k in BE_KEYS)
    for r2, r3 in zip(v2.decisions[1:], v3.decisions[1:]):
        assert r3["info"]["reward_version"] == "v3" and r2["info"]["reward_version"] == "v2"
    t2 = transitions_from_records(v2.decisions, v2.final_obs, MENU_V2_BE, feature_set="v3")
    t3 = transitions_from_records(v3.decisions, v3.final_obs, MENU_V2_BE, feature_set="v3")
    nexts = [r["obs"] for r in v3.decisions[2:]] + [v3.final_obs]
    assert len(t2) == len(t3) == len(nexts) == 6
    for a, b, nxt in zip(t2, t3, nexts):
        assert b.reward == pytest.approx(a.reward - nxt["be_starvation_indicator"])
        assert nxt["num_active_be_sta"] == 6 and nxt["be_starvation_indicator"] == (0 if nxt["num_be_success"] else 1)
        assert a.features == b.features and a.action == b.action


# ======================================================================
# 4. 16000 B VO12 + BE12 펼쳐 넣기 — M1 대 M1+BE5 (결정 75·77의 동기)
# ======================================================================
#: seed 1, 행동 뒤 [1, 2) s 창의 (BE 성공 합계, 무전송 BE STA 수, b). 첫 창 [0, 1 s)(기본값)은 둘 다 같다.
EXPECTED_SPREAD = {"M1": (3, 11, 0), "M1-be5": (0, 12, 1)}


@pytest.mark.parametrize("item", ["M1", "M1-be5"])
def test_be5_starves_be_entirely_where_be3_still_delivers_in_the_spread_condition(item):
    """2 s 실행, 1 s 창: 첫 창 [0, 1 s)는 기본값, 1 s에 항목을 걸고 [1, 2) s 창을 본다. 결정 75의 동기 조건(BE AIFSN 5 정적 결과:
    BE 0.00–0.07배, 지연 이득 없음). BE3(M1)은 이 창에 BE STA 12대 중 1대가 BE 성공 3건을 내 b = 0, BE5는 성공 0건이라 b = 1 —
    보상 v3에서 M1이 M1+BE5보다 1만큼 높다(결정 75의 처음 정의 '무전송 STA 비율'로는 11/12 대 12/12로 1/12만 갈렸다, 결정 77).
    500 ms 결정·1 s 미끄럼 창의 더 긴 측정은 DESIGN-agent-policy §7.13 "보상 v3".

    **옛 타이밍 측정이라 재현 프리셋(`apply_paper_timing`)으로 고정한다.** 표준 타이밍(2026-11-23)에서는 같은
    창에서 M1도 BE 성공 0건(0, 12, 1)이다 — 결정 75의 동기 수치는 표준 타이밍으로 다시 잴 항목이다."""
    from experiments.burst_spread_inputs import make_scenario

    spec = make_scenario(12, 12, "spread", "random", episode_us=2_000_000, warmup_us=1_000_000)
    env = PedcaEnv(apply_paper_timing(spec.build(1)), window_us=1_000_000,
                   reward_weights=RewardWeightsV3())
    env.reset(1)
    result = env.step(MENU_V2_BE[MENU_V2_BE.index_of(item)])
    obs = result.observation
    assert result.terminated and obs.time_us == 2_000_000 and obs.num_active_be_sta == 12
    assert result.reward == pytest.approx(RewardWeightsV2().compute(obs) - obs.be_starvation_indicator)
    assert (obs.num_be_success, obs.num_be_zero_success_sta, obs.be_starvation_indicator) == EXPECTED_SPREAD[item]


# ======================================================================
# 5. 끄면 비트 동일
# ======================================================================
def test_flag_off_is_bit_identical_to_the_code_before_reward_v3():
    """재현 프리셋(옛 타이밍)에서 플래그 전 코드와 비트 동일 — 그 위에서 잰 원래 성질."""
    assert _digest(paper=True) == LEGACY_GOLDEN_FLAG_OFF["v1"]
    assert _digest(paper=True, reward_weights=RewardWeightsV2()) == LEGACY_GOLDEN_FLAG_OFF["v2"]


def test_flag_off_keeps_its_standard_timing_golden():
    """표준 타이밍 기본의 같은 실행 — 2026-11-23 재생성 값."""
    assert _digest() == GOLDEN_FLAG_OFF["v1"]
    assert _digest(reward_weights=RewardWeightsV2()) == GOLDEN_FLAG_OFF["v2"]


def test_reward_v3_changes_only_the_reward_and_adds_the_be_keys():
    off = PedcaEnv(_config(), window_us=50_000, obs_window_us=100_000, obs_v3=True, reward_weights=RewardWeightsV2())
    on = PedcaEnv(_config(), window_us=50_000, obs_window_us=100_000, obs_v3=True, reward_weights=RewardWeightsV3())
    a, b = _run(off, 4), _run(on, 4)
    assert off.sim.channel.transmission_count == on.sim.channel.transmission_count
    for (oa, ra, ia), (ob, rb, ib) in zip(a, b):
        da, db = oa.to_dict(), ob.to_dict()
        assert not any(k in da for k in BE_KEYS) and all(k in db for k in BE_KEYS)
        assert jsonable({k: v for k, v in db.items() if k not in BE_KEYS}) == jsonable(da)
        if ra is not None:
            assert rb == pytest.approx(ra - ob.be_starvation_indicator)
            assert {k: v for k, v in ib.items() if k != "reward_version"} == {
                k: v for k, v in ia.items() if k != "reward_version"}
    assert EnvOptions().env_kwargs() == {} and "reward_weights" not in EnvOptions(obs_v3=True).env_kwargs()


# ======================================================================
# 6. 스크립트
# ======================================================================
def test_training_and_evaluation_scripts_accept_reward_v3(tmp_path, capsys):
    _, args = tm.parse_args(["--reward", "v3"])
    cfg = tm.build_config(args)
    assert cfg["reward"] == "v3" and cfg["reward_weights"] == {
        "w_mean": 1.0, "w_tail": 1.0, "w_collision": 1.0, "w_be": 1.0, "latency_scale": 16_000.0}
    assert tm.env_options_of(cfg) == EnvOptions(reward="v3")
    assert type(EnvOptions(reward="v3").env_kwargs()["reward_weights"]) is RewardWeightsV3
    _, v2_args = tm.parse_args(["--reward", "v2"])
    v2_cfg = tm.build_config(v2_args)
    with pytest.raises(ValueError, match="reward"):
        tm._check_resume(cfg, v2_cfg)
    _, both = tm.parse_args(["--reward", "v3", "--worst-p95-queue-age"])  # 결정 67과 함께
    assert tm.env_options_of(tm.build_config(both)) == EnvOptions(reward="v3", worst_p95_queue_age=True)
    assert tm.main(["--reward", "v3", "--dry-run", "--rounds", "1", "--out", str(tmp_path / "x")]) == 0
    assert "보상 v3" in capsys.readouterr().out
    assert em.eval_env_options([], reward="v3") == EnvOptions(reward="v3")
