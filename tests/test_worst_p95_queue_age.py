"""결정 67 — 최악 VO STA p95에서 표본 0인 활성 VO STA를 **창 끝 큐의 가장 오래된 VO 프레임 대기 시간**으로 대체한다
(`EnvOptions(worst_p95_queue_age=True)` / `PedcaEnv(worst_p95_queue_age=True)`, 기본 끔). DESIGN-agent-policy §7.13.

1. 합성 입력(`worst_vo_p95_window`) — 굶는 STA(큐 있음) = 대기 시간, 큐 빈 STA = 같은 창 다른 STA 값의 최댓값(중립), 섞임,
   값이 하나도 없는 창 = NaN, 단조성(오래 굶을수록 크다).
2. 끄면 b5bce54(이 플래그 전 커밋)와 비트 동일 — 하네스 에피소드의 지문·결정 로그·KPI, env 수준 관측·보상·info의 골든 다이제스트.
3. 실제 실행 — 전송하지 못하게 만든 STA(합성 굶김)의 대체 값 = 창 끝 − 큐 머리 enqueue 시각이고 창마다 커진다. 창 한가운데에서
   게이트가 켜진 STA는 첫 프레임 전에는 대체(중립), 첫 프레임이 큐에 있고 아직 성공하지 않았으면 대기 시간이다.
4. 관측 v3 특징과 보상 v2가 대체 값을 쓴다(하네스 결정 로그 → 전이까지).
5. 선택지 배선 — EnvOptions·PedcaEnv의 거부, 결과 dict 모양, 학습 `config.json`·`--resume`, 평가 스크립트.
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
from pedca_sim.agent.env import EnvOptions, worst_vo_p95_window
from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_rl import features_from_log, features_of, transitions_from_records
from pedca_sim.agent.types import RewardWeightsV2
from pedca_sim.harness import PolicySpec, run_episode, s1_intel
from pedca_sim.harness.kpi import TIMING_KPI_KEYS
from pedca_sim.harness.result import jsonable
from pedca_sim.metrics import percentile
from pedca_sim.config import apply_paper_timing
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.sta import STA

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
NEW_KEYS = ("vo_queue_age_by_sta", "worst_vo_p95_imputed", "worst_vo_p95_fallback")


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


def _p95(values) -> float:
    return percentile(list(values), 95.0)


# ======================================================================
# 1. 합성 입력
# ======================================================================
def test_a_starving_sta_takes_the_age_of_its_oldest_queued_frame():
    samples = {1: [100, 200, 300], 2: [5_000, 6_000]}
    out = worst_vo_p95_window([3, 1, 2], samples, {1: 0, 2: 1, 3: 7}, {1: None, 2: 800, 3: 40_000})
    assert out["worst_vo_p95_missing"] == [3]  # 결측 목록은 그대로
    assert out["worst_vo_p95_imputed"] == {3: 40_000.0} and out["worst_vo_p95_fallback"] == {}
    assert out["worst_vo_p95_us"] == 40_000.0 and isinstance(out["worst_vo_p95_us"], float)
    assert out["vo_queue_age_by_sta"] == {1: None, 2: 800, 3: 40_000}  # 표본이 있는 STA도 진단으로 싣는다
    # 대기 시간이 관측된 p95보다 짧으면 최댓값은 관측된 값 — 표본이 있는 STA의 값(p95)은 대기 시간으로 바뀌지 않는다
    short = worst_vo_p95_window([1, 2, 3], samples, None, {1: None, 2: 90_000, 3: 10})
    assert short["worst_vo_p95_imputed"] == {3: 10.0} and short["worst_vo_p95_us"] == _p95([5_000, 6_000])


def test_an_empty_queue_with_no_samples_takes_the_worst_of_the_other_stas():
    samples = {1: [100, 200, 300], 3: [7_000, 9_000]}
    out = worst_vo_p95_window([1, 2, 3], samples, None, {1: None, 2: None, 3: 5})
    worst = max(_p95(samples[1]), _p95(samples[3]))
    assert out["worst_vo_p95_fallback"] == {2: worst} and out["worst_vo_p95_imputed"] == {}
    assert out["worst_vo_p95_us"] == worst  # 대체 STA는 최댓값을 바꾸지 않는다(중립)
    # 다른 STA에도 값이 없으면 그 창은 지금처럼 NaN
    alone = worst_vo_p95_window([1, 2], {}, None, {1: None, 2: None})
    assert math.isnan(alone["worst_vo_p95_us"]) and alone["worst_vo_p95_missing"] == [1, 2]
    assert set(alone["worst_vo_p95_fallback"]) == {1, 2} and all(math.isnan(v) for v in alone["worst_vo_p95_fallback"].values())
    # 빈 모집단은 지금처럼 NaN(표시는 vo_population == [])
    empty = worst_vo_p95_window([], {5: [1, 2]}, None, {})
    assert math.isnan(empty["worst_vo_p95_us"]) and empty["vo_population"] == [] and empty["worst_vo_p95_missing"] == []
    assert empty["worst_vo_p95_imputed"] == {} == empty["worst_vo_p95_fallback"] and empty["vo_residual_samples"] == 2


def test_a_mix_of_sampled_imputed_and_fallback_stas():
    samples = {1: [1_000, 2_000, 3_000], 4: [12_000]}
    ages = {1: 300, 2: 25_000, 3: None, 4: None, 5: 18_000}
    out = worst_vo_p95_window([1, 2, 3, 4, 5], samples, None, ages)
    assert out["worst_vo_p95_missing"] == [2, 3, 5]
    assert out["worst_vo_p95_imputed"] == {2: 25_000.0, 5: 18_000.0}
    assert out["worst_vo_p95_fallback"] == {3: 25_000.0}  # 다른 STA 값(관측 p95·대기 시간)의 최댓값
    assert out["worst_vo_p95_us"] == 25_000.0
    # 다른 STA가 전부 대체 값뿐이어도(관측 p95 없음) 대체 STA는 그 최댓값을 받는다 — 최악값이 NaN으로 돌아가지 않는다
    only_imputed = worst_vo_p95_window([1, 2], {}, None, {1: 4_000, 2: None})
    assert only_imputed["worst_vo_p95_us"] == 4_000.0 and only_imputed["worst_vo_p95_fallback"] == {2: 4_000.0}


def test_longer_starvation_gives_a_larger_value():
    samples = {1: [8_000, 9_000, 10_000]}
    values = [worst_vo_p95_window([1, 2], samples, None, {1: None, 2: age})["worst_vo_p95_us"]
              for age in (1, 5_000, 9_899, 20_000, 40_000, 1_500_000)]
    assert values == sorted(values) and values[-1] == 1_500_000.0 and values[-2] < values[-1]
    floor = _p95(samples[1])
    assert values[:3] == [floor] * 3  # 관측된 최악값보다 짧게 굶은 동안은 관측된 최악값
    assert all(a < b for a, b in zip(values[3:], values[4:]))  # 그 뒤로는 굶을수록 엄격히 커진다


def test_without_queue_ages_the_function_is_the_previous_rule():
    out = worst_vo_p95_window([3, 1, 2], {1: [100, 200, 300], 2: [5_000]}, {1: 0, 2: 1, 3: 7})
    assert math.isnan(out["worst_vo_p95_us"]) and not any(k in out for k in NEW_KEYS)
    full = worst_vo_p95_window([1, 2], {1: [100, 200, 300], 2: [5_000]})
    on = worst_vo_p95_window([1, 2], {1: [100, 200, 300], 2: [5_000]}, None, {1: 9, 2: None})
    assert on["worst_vo_p95_us"] == full["worst_vo_p95_us"]  # 결측 없는 창은 값이 그대로(결정 67)
    assert {k: v for k, v in on.items() if k not in NEW_KEYS} == full


# ======================================================================
# 2. 끄면 b5bce54와 비트 동일 — 골든(b5bce54 코드를 따로 풀어 같은 함수로 계산한 값)
# ======================================================================
#: **옛 타이밍** 값 — 2026-11-23 표준 타이밍 정렬(결정 126, 127, 129, 130) 뒤로는 env 경로에 재현 프리셋
#: (`apply_paper_timing`)을 입히면 이 값이 나온다. 하네스 경로(`s1_intel`)는 설정을 안에서 만들어 프리셋을 입힐
#: 자리가 없으므로 표준 타이밍에서 재생성한 값만 고정한다.
LEGACY_GOLDEN_FLAG_OFF = {
    "harness": "bb75980dd6593ea60522523336b61fe21dcf5a3d90472f507f25ae2b9eeade5f",
    "env": "00bb1637f04784c1e6742f2d9bce0ab2844e4217b1f88223a6b23e346d5f9f18",
}
#: 표준 타이밍 기본(2026-11-23)에서 재생성한 값.
GOLDEN_FLAG_OFF = {
    "harness": "0f9666b412b687a03f94a94b69b21e19d4e322f7dd5fdd8a8cb18ecb6abc1ac8",
    "env": "4bbb440964616006d32636742849cbd57db4221198b931c43f786cffe0ce3cba",
}


class _CycleBe:
    def __init__(self):
        self.i = 0

    def select(self, obs):
        self.i += 1
        return MENU_V2_BE[(self.i * 5) % len(MENU_V2_BE)]


def _strip_timing(kpi: dict) -> dict:
    return {k: v for k, v in kpi.items() if k not in TIMING_KPI_KEYS}


def _harness_digest(options: EnvOptions) -> str:
    """메뉴 v2-BE를 돌리는 S1 8대 축소판(50 ms 결정 · 100 ms 미끄럼 창 · 관측 v3 · 보상 v2) — 지문·결정 로그(벽시계 제외)·
    최종 관측·KPI."""
    scenario = replace(s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=2), env_options=options)
    ep = run_episode(scenario, PolicySpec("cycle", _CycleBe, enforce_standard_actions=True), 1)
    decisions = [{k: v for k, v in r.items() if k != "decision_ms"} for r in ep.decisions]
    decisions = [dict(r, window_kpi=_strip_timing(r["window_kpi"])) for r in decisions]
    return _sha([ep.fingerprint, decisions, ep.final_obs, jsonable(_strip_timing(ep.kpi)),
                 jsonable({k: _strip_timing(v) for k, v in ep.phase_kpi.items()})])


def _env_rows(paper: bool = False, **flags) -> list:
    """게이트(STA 2: [0, 60 ms) + 149.99 ms부터)와 전송하지 못하는 STA 1(합성 굶김)이 있는 env 실행 — 결측 창이 생긴다."""
    config = intel_1144_config(8, 160, pedca=True, seed=2, sim_time_us=300_000,
                               activity_windows={2: [(0, 60_000), (149_990, 300_000)]})
    if paper:
        apply_paper_timing(config)
    env = PedcaEnv(config, window_us=50_000, obs_window_us=100_000, obs_v3=True, reward_weights=RewardWeightsV2(),
                   **flags)
    obs = env.reset(2)
    starving = next(s for s in env.sim.stations if s.id == 1)
    starving.update = lambda now, channel: None  # STA 1은 전송하지 않는다 — 큐만 쌓인다
    rows = [jsonable(obs.to_dict())]
    done = False
    while not done:
        res = env.step({})
        rows.append([jsonable(res.observation.to_dict()), jsonable(res.reward), jsonable(res.info)])
        done = res.terminated
    return [rows, env.sim.channel.transmission_count, env.sim.clock]


def test_flag_off_is_bit_identical_to_the_commit_before_the_flag():
    off = EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v2")
    assert _harness_digest(off) == GOLDEN_FLAG_OFF["harness"]
    assert _sha(_env_rows()) == GOLDEN_FLAG_OFF["env"]
    assert _sha(_env_rows(worst_p95_queue_age=False)) == GOLDEN_FLAG_OFF["env"]
    # 옛 타이밍(재현 프리셋)에서는 플래그 전 코드(b5bce54)의 값 그대로다.
    assert _sha(_env_rows(paper=True)) == LEGACY_GOLDEN_FLAG_OFF["env"]


def test_flag_on_changes_only_the_worst_value_of_missing_windows_and_adds_diagnostics():
    off, on = _env_rows(), _env_rows(worst_p95_queue_age=True)
    assert off[1:] == on[1:]  # 시뮬레이션은 같다(전송 수·시계)
    imputed_windows = 0
    missing_windows = 0
    for a, b in zip(off[0][1:], on[0][1:]):
        obs_off, obs_on = a[0], b[0]
        assert {k: v for k, v in obs_on.items() if k not in NEW_KEYS + ("worst_vo_p95_us",)} == {
            k: v for k, v in obs_off.items() if k != "worst_vo_p95_us"}
        assert a[2] == b[2]  # info
        if obs_off["worst_vo_p95_missing"]:
            missing_windows += 1
            assert obs_off["worst_vo_p95_us"] is None and obs_on["worst_vo_p95_us"] is not None
            filled = set(obs_on["worst_vo_p95_imputed"]) | set(obs_on["worst_vo_p95_fallback"])
            assert filled == {str(i) for i in obs_off["worst_vo_p95_missing"]}  # 결측 STA마다 정확히 한 규칙
            imputed_windows += bool(obs_on["worst_vo_p95_imputed"])
            assert a[1] != b[1]  # 보상도 바뀐다
        else:
            assert obs_on["worst_vo_p95_us"] == obs_off["worst_vo_p95_us"] and a[1] == b[1]
            assert obs_on["worst_vo_p95_imputed"] == {} == obs_on["worst_vo_p95_fallback"]
    assert imputed_windows >= 2 and missing_windows >= imputed_windows  # STA 1이 굶기 시작한 뒤의 창들


# ======================================================================
# 3. 실제 실행
# ======================================================================
@pytest.fixture
def starving_sta1(monkeypatch):
    """env 안에서 STA 1이 처음부터 전송하지 못하게 한다(합성 굶김 — 큐에 도착만 쌓인다). 하네스가 만드는 env에도 걸린다."""
    original = STA.update

    def update(self, now, channel):
        if self.id == 1 and not self.is_ap:
            return None
        return original(self, now, channel)

    monkeypatch.setattr(STA, "update", update)


def test_a_starving_sta_is_imputed_with_its_head_frame_age_which_grows_every_window(starving_sta1):
    config = intel_1144_config(8, 160, pedca=True, seed=2, sim_time_us=300_000)
    env = PedcaEnv(config, window_us=50_000, obs_window_us=100_000, obs_v3=True, worst_p95_queue_age=True)
    first = env.reset(2)
    sta1, sta2 = (next(s for s in env.sim.stations if s.id == i) for i in (1, 2))
    head = sta1.edcafs["VO"].queue[0].enqueue_time  # 첫 도착 — 성공하지 못하므로 끝까지 머리에 남는다
    assert first.worst_vo_p95_imputed == {1: float(100_000 - head)}
    values = []
    done = False
    while not done:
        result = env.step({})
        obs, done = result.observation, result.terminated
        end = env.sim.clock
        queue = sta1.edcafs["VO"].queue
        age = end - min(f.enqueue_time for f in queue)
        assert obs.vo_samples_by_sta[1] == 0 and obs.worst_vo_p95_missing == [1]
        assert obs.worst_vo_p95_imputed == {1: float(age)} and obs.vo_queue_age_by_sta[1] == age
        assert queue[0].enqueue_time == min(f.enqueue_time for f in queue)  # FIFO — 머리가 가장 오래되었다
        # STA 2의 창 p95(성공 시각이 관측 창 [end − 100 ms, end)인 표본)와 대체 값 중 큰 것
        lat2 = [f.end_time - f.enqueue_time for f in sta2.edcafs["VO"].tx_success if end - 100_000 <= f.end_time < end]
        assert len(lat2) == obs.vo_samples_by_sta[2] > 0 and obs.worst_vo_p95_fallback == {}
        assert obs.worst_vo_p95_us == max(float(age), _p95(lat2))
        values.append(obs.worst_vo_p95_imputed[1])
    assert values == [float(t - head) for t in (150_000, 200_000, 250_000, 300_000)]  # 굶은 만큼 커진다
    assert values[-1] > 100_000  # 창(100 ms)보다 길게 굶었다 — 창 길이에 묶이지 않는다


def test_a_sta_gated_on_mid_window_is_neutral_before_its_first_frame_and_imputed_while_it_waits():
    """STA 2의 게이트를 140 ms에 켠다(창 한가운데). 첫 VO 프레임은 155.354 ms에 들어와 156.425 ms에 성공한다(seed 1).
    13 ms 결정 · 26 ms 미끄럼 창에서:
    - 창 [117, 143) ms: STA 2는 활성(게이트가 창에 걸림)이지만 프레임이 아직 없다 → 큐 빔 → 대체(다른 STA 값의 최댓값, 중립).
    - 창 [130, 156) ms: 첫 프레임이 큐에 있고 아직 성공 전 → 156 000 − 155 354 = 646 us로 대체.
    - 창 [143, 169) ms: 성공 표본이 생겨 대체 없음(값 = 관측 p95)."""
    config = intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=200_000,
                               activity_windows={2: [(140_000, 200_000)]})
    env = PedcaEnv(config, window_us=13_000, obs_window_us=26_000, obs_v3=True, worst_p95_queue_age=True)
    env.reset(1)
    sta2 = next(s for s in env.sim.stations if s.id == 2)
    seen = {}
    done = False
    while not done:
        result = env.step({})
        obs, done = result.observation, result.terminated
        if obs.time_us in (143_000, 156_000, 169_000):
            queue = sta2.edcafs["VO"].queue
            seen[obs.time_us] = (obs, [f.enqueue_time for f in queue])
    before, waiting, served = (seen[t][0] for t in (143_000, 156_000, 169_000))
    assert 2 in before.vo_population and before.vo_samples_by_sta[2] == 0 and seen[143_000][1] == []
    assert before.worst_vo_p95_fallback == {2: before.worst_vo_p95_us} and before.worst_vo_p95_imputed == {}
    assert math.isfinite(before.worst_vo_p95_us)
    assert waiting.vo_samples_by_sta[2] == 0 and seen[156_000][1][0] == 155_354
    assert waiting.worst_vo_p95_imputed == {2: 646.0} and waiting.vo_queue_age_by_sta[2] == 646
    assert waiting.worst_vo_p95_fallback == {}
    assert served.vo_samples_by_sta[2] > 0 and served.worst_vo_p95_missing == [] and served.worst_vo_p95_imputed == {}
    # 같은 실행을 끄고 돌리면 앞의 두 창은 NaN이다(지금 규칙) — 시뮬레이션은 같다
    off = PedcaEnv(config, window_us=13_000, obs_window_us=26_000, obs_v3=True)
    off.reset(1)
    by_time = {}
    done = False
    while not done:
        result = off.step({})
        by_time[result.observation.time_us] = result.observation
        done = result.terminated
    assert math.isnan(by_time[143_000].worst_vo_p95_us) and math.isnan(by_time[156_000].worst_vo_p95_us)
    assert by_time[169_000].worst_vo_p95_us == served.worst_vo_p95_us
    assert off.sim.channel.transmission_count == env.sim.channel.transmission_count


# ======================================================================
# 4. 관측 v3·보상 v2가 대체 값을 쓴다 (하네스 → 결정 로그 → 전이)
# ======================================================================
class _Fixed:
    """메뉴 항목 하나를 창마다 낸다(전이가 메뉴 인덱스를 요구한다)."""

    def select(self, obs):
        return MENU_V2_BE[MENU_V2_BE.index_of("M4")]


def test_observation_v3_and_reward_v2_use_the_imputed_value(starving_sta1):
    base = s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=2)
    spec = PolicySpec("M4", _Fixed, enforce_standard_actions=True)
    off = run_episode(replace(base, env_options=EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v2")), spec, 3)
    on = run_episode(replace(base, env_options=EnvOptions(obs_window_us=100_000, obs_v3=True, reward="v2",
                                                          worst_p95_queue_age=True)), spec, 3)
    assert off.fingerprint == on.fingerprint
    assert on.env_options == {"obs_window_us": 100_000, "obs_v3": True, "reward": "v2", "worst_p95_queue_age": True}
    assert "worst_p95_queue_age" not in off.env_options
    t_off = transitions_from_records(off.decisions, off.final_obs, MENU_V2_BE, feature_set="v3")
    t_on = transitions_from_records(on.decisions, on.final_obs, MENU_V2_BE, feature_set="v3")
    assert len(t_on) == len(t_off) == 6
    previous = 0.0
    for a, b in zip(t_off, t_on):
        nxt = b.next_features
        assert math.isnan(a.next_features.worst_vo_p95_us)  # 끄면 결측 → NaN
        assert a.reward == pytest.approx(-(a.next_features.mean_latency_us / 16_000 + 1.0 + a.next_features.collision_rate))
        assert nxt.worst_vo_p95_us > max(previous, 16_000)  # 켜면 대기 시간 — 창마다 커지고 16 ms보다 길다
        assert b.reward == pytest.approx(-(nxt.mean_latency_us / 16_000 + nxt.worst_vo_p95_us / 16_000 + nxt.collision_rate))
        assert b.reward < a.reward  # 굶은 창이 16 ms(1.0)보다 나쁘게 점수 매겨진다
        previous = nxt.worst_vo_p95_us
    for record in on.decisions[1:] + [{"obs": on.final_obs}]:
        obs = record["obs"]
        assert obs["worst_vo_p95_imputed"] == {"1": obs["worst_vo_p95_us"]}  # JSON 키는 문자열
        assert features_from_log(obs, "v3").worst_vo_p95_us == obs["worst_vo_p95_us"]


def test_the_env_reward_and_features_read_the_imputed_observation(starving_sta1):
    config = intel_1144_config(8, 160, pedca=True, seed=2, sim_time_us=200_000)
    env = PedcaEnv(config, window_us=50_000, obs_window_us=100_000, obs_v3=True, reward_weights=RewardWeightsV2(),
                   worst_p95_queue_age=True)
    env.reset(2)
    result = env.step({})
    obs = result.observation
    assert obs.worst_vo_p95_us == obs.worst_vo_p95_imputed[1]
    assert result.reward == RewardWeightsV2().compute(obs)
    assert features_of(obs, "v3").worst_vo_p95_us == obs.worst_vo_p95_us
    assert all(k in obs.to_dict() for k in NEW_KEYS)


# ======================================================================
# 5. 선택지 배선
# ======================================================================
def test_options_refuse_the_flag_where_no_worst_p95_is_computed_and_keep_the_result_shape():
    with pytest.raises(ValueError, match="결정 67"):
        EnvOptions(worst_p95_queue_age=True)
    with pytest.raises(ValueError, match="결정 67"):
        EnvOptions(obs_window_us=100_000, reward="v1", worst_p95_queue_age=True)
    with pytest.raises(TypeError):
        EnvOptions(obs_v3=True, worst_p95_queue_age=1)
    with pytest.raises(ValueError, match="결정 67"):
        PedcaEnv(window_us=50_000, worst_p95_queue_age=True)
    PedcaEnv(window_us=50_000, reward_weights=RewardWeightsV2(), worst_p95_queue_age=True)  # 보상 v2만으로도 된다
    on = EnvOptions(reward="v2", worst_p95_queue_age=True)
    assert on.env_kwargs()["worst_p95_queue_age"] is True and not on.is_default
    assert on.to_dict() == {"obs_window_us": None, "obs_v3": False, "reward": "v2", "worst_p95_queue_age": True}
    off = EnvOptions(obs_v3=True)
    assert "worst_p95_queue_age" not in off.env_kwargs() and "worst_p95_queue_age" not in off.to_dict()
    assert EnvOptions().env_kwargs() == {}
    # 기본 env의 관측 dict에는 새 키가 없다
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=100_000), window_us=50_000, obs_v3=True)
    assert not any(k in env.reset(1).to_dict() for k in NEW_KEYS)


def test_training_and_evaluation_scripts_carry_the_flag(tmp_path, capsys):
    argv = ["--features", "v3", "--allow-placeholder-constants", "--worst-p95-queue-age"]
    _, args = tm.parse_args(argv)
    cfg = tm.build_config(args)
    assert cfg["worst_p95_queue_age"] is True and "worst_p95_queue_age" in tm.RESUME_KEYS
    assert tm.env_options_of(cfg) == EnvOptions(obs_v3=True, worst_p95_queue_age=True)
    _, plain = tm.parse_args(["--features", "v3", "--allow-placeholder-constants"])
    plain_cfg = tm.build_config(plain)
    assert plain_cfg["worst_p95_queue_age"] is False
    with pytest.raises(ValueError, match="worst_p95_queue_age"):
        tm._check_resume(cfg, plain_cfg)
    tm._check_resume(plain_cfg, {k: v for k, v in plain_cfg.items() if k != "worst_p95_queue_age"})  # 이전 결과 = 끔
    with pytest.raises(SystemExit):  # 최악 STA p95를 쓰지 않는 설정에서는 거부
        tm.parse_args(["--worst-p95-queue-age"])
    _, reward_only = tm.parse_args(["--reward", "v2", "--worst-p95-queue-age"])
    assert tm.env_options_of(tm.build_config(reward_only)) == EnvOptions(reward="v2", worst_p95_queue_age=True)
    assert tm.main(argv + ["--dry-run", "--rounds", "1", "--out", str(tmp_path / "x")]) == 0
    assert "큐 대기 시간(결정 67)" in capsys.readouterr().out
    # 평가 — 같은 선택지가 시나리오의 env 선택지로 간다
    assert em.eval_env_options([], reward="v2", worst_p95_queue_age=True) == EnvOptions(reward="v2",
                                                                                       worst_p95_queue_age=True)
    with pytest.raises(ValueError, match="결정 67"):
        em.eval_env_options([], worst_p95_queue_age=True)
