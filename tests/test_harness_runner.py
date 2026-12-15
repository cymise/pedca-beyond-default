"""평가 하네스 러너 (`pedca_sim.harness.runner`) — 에피소드 루프·결정 로그·행렬.

가장 중요한 성질이 맨 앞이다: **하네스는 시뮬레이터를 바꾸지 않는다.**

  1. 지문 보존 — P0 에피소드의 per-STA 통계·MAC 상태·RNG 스트림 최종 상태가 같은
     `SimConfig`의 `Simulator.run()`과 비트 동일하다 (창 100 ms·1 s 둘 다). 전제는
     `run_until` 청킹 불변(tests/test_bounds_channel.py)이다.
  2. 짝 비교 — "기본값과 같은 값"을 주는 P1은 P0과 비트 동일하다(`apply_params`가 같은
     값을 다시 넣어도 백오프·CW·난수를 건드리지 않는다). 진짜 변경은 궤적을 바꾼다.
  3. 창별 포착 — 창마다 길이 차분으로 자른 VO 표본을 이으면 `collect()`의 지연 리스트와
     같고, 구간 KPI가 전체 KPI와 맞물린다.
  4. 결정 로그 — P1은 첫 결정에만, P2는 예약된 창에만 적용되고, 표준 밖 행동은 거부로
     기록된 채 에피소드가 끝까지 간다. 결정 지연이 기록된다.
  5. 행렬 — 순서가 결정적이고 workers 수와 무관하며, CSV·JSONL을 쓴다.
"""

from __future__ import annotations

import csv
import functools
import importlib.util
import json
import math
import os
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from pedca_sim import SimConfig, Simulator, TrafficConfig, paper_compat_pedca
from pedca_sim.agent import (
    EDCA_PARAM_KEYS,
    PEDCA_PARAM_KEYS,
    STANDARD_SAFE_ACTIONS,
    Action,
    ParamAction,
    PedcaEnv,
    StaticPolicy,
    TabularQPolicy,
    ThresholdPolicy,
)
from pedca_sim.harness import (
    KPI_KEYS,
    TIMING_KPI_KEYS,
    DefaultPolicy,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    ScheduledParamsPolicy,
    pooled_percentile,
    result_fingerprint,
    run_episode,
    run_matrix,
    s1_intel,
    worst_sta_percentile,
)
from pedca_sim.scenarios import aggregate_vo_latency_percentile, worst_sta_p95

SEED = 3
#: 100 ms 창 × 5 = 0.5 s. 4 STA(VO 1, 비-VO 3, AP 다운링크) — 1144r1 기계장치 전부가 돈다.
SC = s1_intel(4, episode_us=500_000, window_us=100_000)
#: 1 s 창 × 2 (두 번째 창은 0.1 s에서 잘린다). 2 STA(VO 1, 비-VO 1)로 가볍게.
SC_1S = s1_intel(2, num_vo=1, episode_us=1_100_000, window_us=1_000_000, name="S1-n2-w1s")
#: 100 ms 창 × 2 = 0.2 s — 행렬·파일 테스트처럼 에피소드를 여러 번 도는 곳에 쓴다.
TINY = s1_intel(4, episode_us=200_000, window_us=100_000, name="tiny")
P0 = PolicySpec("P0", DefaultPolicy)
SMOKE_PATH = Path(__file__).resolve().parent.parent / "experiments" / "harness_smoke.py"


def _fixed(action: ParamAction, name: str = "P1", **kw) -> PolicySpec:
    return PolicySpec(name, functools.partial(FixedParamsPolicy, action), **kw)


TINY_POLICIES = [P0, _fixed(ParamAction(edca={"aifsn": {"BE": 7}}), "P1-be7")]


def _mac_state(sim: Simulator) -> dict:
    """시뮬레이터의 관측 가능한 상태 + **난수 소비량**까지 (test_main_set 지문과 같은 취지)."""
    return {
        "clock": sim.clock,
        "tx": sim.channel.transmission_count,
        "collisions": sim.channel.collision_events,
        "airtime": sim.channel.busy_airtime,
        "sta": [
            (
                s.id,
                [
                    (ac, e.cw, e.backoff, e.aifsn, e.cwmin, e.cwmax, e.qsrc, len(e.queue))
                    for ac, e in sorted(s.edcafs.items())
                ],
                s.pedca.psrc, s.pedca.contending, s.pedca.ds_transmitted, s.nav_until,
                s.edca_txops, s.pedca_txops,
            )
            for s in sim.stations
        ],
        "streams": {str(k): r.getstate() for k, r in sim.streams._streams.items()},
    }


def _episode(scenario, policy_spec, seed=SEED, **kw):
    """에피소드 + 끝난 시점의 시뮬레이터 상태 + 정책 인스턴스."""
    seen = {}

    def grab(env, policy):
        seen["state"] = _mac_state(env.sim)
        seen["policy"] = policy

    ep = run_episode(scenario, policy_spec, seed, inspect=grab, **kw)
    return ep, seen["state"], seen["policy"]


def _plain(scenario, seed=SEED):
    sim = Simulator(scenario.build(seed))
    result = sim.run()
    return result, _mac_state(sim)


@pytest.fixture(scope="module")
def p0():
    return _episode(SC, P0, keep_run_result=True)


@pytest.fixture(scope="module")
def plain():
    return _plain(SC)


def _bss_value(record: dict, key: str):
    return record["info"]["bss_params"][0]["pedca"][key]


# ======================================================================
# 1. 지문 보존
# ======================================================================
def _assert_bit_identical(ep, state, result, plain_state):
    assert [asdict(s) for s in ep.run_result.sta_stats] == [asdict(s) for s in result.sta_stats]
    assert (ep.run_result.total_transmissions, ep.run_result.medium_collisions) == (
        result.total_transmissions, result.medium_collisions,
    )
    assert state == plain_state  # CW·백오프·큐·PSRC·NAV·RNG 스트림 상태까지
    assert ep.fingerprint == result_fingerprint(result)


def test_p0_episode_is_bit_identical_to_a_plain_run_100ms(p0, plain):
    ep, state, _ = p0
    result, plain_state = plain
    assert ep.num_windows == 5 and ep.kpi["decisions"] == 4
    assert ep.kpi["vo_samples"] > 0 and ep.kpi["be_txops"] > 0  # 빈 실행이 아니다
    _assert_bit_identical(ep, state, result, plain_state)


def test_p0_episode_is_bit_identical_to_a_plain_run_1s():
    """결정 간격 1 s(본실험 기본) — 마지막 창이 sim_time에서 잘리는 경로까지."""
    ep, state, _ = _episode(SC_1S, P0, keep_run_result=True)
    result, plain_state = _plain(SC_1S)
    assert ep.num_windows == 2
    assert [(r["start_us"], r["end_us"]) for r in ep.decisions] == [
        (0, 1_000_000), (1_000_000, 1_100_000),
    ]
    _assert_bit_identical(ep, state, result, plain_state)


def test_enforcing_the_standard_does_not_touch_a_p0_run(p0):
    """strict 스위치는 행동 검사일 뿐 시뮬레이션이 아니다."""
    loose = run_episode(SC, PolicySpec("P0-loose", DefaultPolicy,
                                       enforce_standard_actions=False), SEED)
    assert loose.fingerprint == p0[0].fingerprint


# ======================================================================
# 2. 짝 비교 — 기본값과 같은 ParamAction은 no-op이다
# ======================================================================
def test_p1_with_the_default_values_is_identical_to_p0(p0):
    """Table 37-1 PSRC 1 + 기본 AIFSN[VO] 2를 '적용'해도 궤적이 그대로다.

    `apply_params`는 copy-on-write(공유 시에만)·Edcaf 캐시 재주입을 하지만 진행 중인
    백오프·CW는 건드리지 않고 난수도 소비하지 않는다 — 같은 값이면 무연산이어야 한다.
    """
    action = ParamAction(pedca={"psrc_threshold": 1, "cwds": 0}, edca={"aifsn": {"VO": 2}})
    ep, state, _ = _episode(SC, _fixed(action, "P1-default"))
    assert ep.kpi["actions_applied"] == 1
    assert ep.fingerprint == p0[0].fingerprint
    assert state == p0[1]


def test_a_real_parameter_change_moves_the_trajectory(p0):
    """위 등식이 무언가를 검증한다는 대조 — BE AIFSN 3 -> 7은 궤적을 바꾼다."""
    ep, state, _ = _episode(SC, _fixed(ParamAction(edca={"aifsn": {"BE": 7}}), "P1-be7"))
    assert ep.kpi["actions_applied"] == 1
    assert ep.fingerprint != p0[0].fingerprint
    assert state != p0[1]
    assert ep.decisions[1]["info"]["bss_params"][0]["aifsn"]["BE"] == 7


class _EmptyParams:
    def select(self, obs):
        return ParamAction()


def test_an_empty_param_action_every_window_is_also_a_no_op(p0):
    """하네스는 None을 빈 dict로 번역하지만, 빈 ParamAction도 결과가 같다."""
    ep = run_episode(SC, PolicySpec("empty", _EmptyParams), SEED)
    assert ep.kpi["actions_applied"] == 4
    assert ep.fingerprint == p0[0].fingerprint


def _highload_config(seed: int) -> SimConfig:
    """P-EDCA가 거의 쉬지 않는 고부하(논문 모델) — test_bounds_channel의 청킹 설정과 같다.

    **축약형**이라 BSS가 SimConfig의 edca/pedca 객체를 공유한다 — `apply_params`의
    copy-on-write가 실제로 도는 형태다.
    """
    return SimConfig(
        sim_time=300_000, num_sta=8, num_vo=8, num_pedca=3, seed=seed,
        strict_standard=False, pedca=paper_compat_pedca(),
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
    )


HIGHLOAD = ScenarioSpec("highload", _highload_config, 50_000, (PhaseSpec("all", 0, 300_000),))


def _current_values_action() -> ParamAction:
    """고부하 설정의 **지금 값 전부**를 그대로 담은 행동."""
    cfg = _highload_config(0)
    return ParamAction(
        pedca={key: getattr(cfg.pedca, key) for key in PEDCA_PARAM_KEYS},
        edca={
            name: dict(getattr(cfg.edca, name))
            for name in EDCA_PARAM_KEYS
            if getattr(cfg.edca, name)  # 빈 dict(lifetime 미설정)는 행동에 넣지 않는다
        },
    )


class _CurrentValuesEveryWindow:
    def select(self, obs):
        return _current_values_action()


def test_current_values_are_a_no_op_even_during_short_contention():
    """공유 설정의 copy-on-write + short contention 중 `saved_edca` 갱신 경로에서도 무연산.

    `reload_edca_params`는 short contention 중인 AC_VO의 EDCAF 대신 백업(`saved_edca`)을
    갱신한다 — 그 분기가 실제로 돌았는지 먼저 확인한다(창 경계 다섯 중 셋 이상에서 누군가
    contention 중). 같은 값이면 그 분기도 궤적을 바꾸지 않아야 한다.
    """
    plain = Simulator(_highload_config(5))
    contending = []
    for boundary in range(50_000, 300_000, 50_000):
        plain.run_until(boundary)
        contending.append(any(s.pedca.saved_edca is not None for s in plain.stations))
    assert sum(contending) >= 3
    plain_result = plain.run()

    ep, state, _ = _episode(HIGHLOAD, PolicySpec("current", _CurrentValuesEveryWindow), seed=5)
    assert ep.kpi["actions_applied"] == 5 and ep.kpi["rejections"] == 0
    assert ep.kpi["ds_transmitted"] > 1000  # P-EDCA가 실제로 쉬지 않았다
    assert ep.fingerprint == result_fingerprint(plain_result)
    assert state == _mac_state(plain)


def test_the_env_itself_does_not_accept_none():
    """하네스가 None을 번역하는 이유 — `Action.from_any(None)`이 ValueError다."""
    env = PedcaEnv(SC.build(SEED), window_us=100_000)
    env.reset(SEED)
    clock = env.sim.clock
    with pytest.raises(ValueError, match="알 수 없는 행동"):
        env.step(None)
    assert env.sim.clock == clock  # 거부는 창을 돌리기 전에 일어난다
    env.step({})  # 빈 dict = env의 no-op
    assert env.sim.clock == clock + 100_000


# ======================================================================
# 3. 창별 포착과 구간 KPI
# ======================================================================
def test_window_samples_concatenate_to_the_run_result(p0):
    ep = p0[0]
    by_id = {s.sta_id: s for s in ep.run_result.sta_stats}
    for sta_id, stats in by_id.items():
        joined = [x for window in ep.window_vo_samples for x in window.get(sta_id, [])]
        assert joined == stats.latencies["VO"]
    merged = {}
    for window in ep.window_vo_samples:
        for sta_id, samples in window.items():
            merged.setdefault(sta_id, []).extend(samples)
    vo_ids = [s.sta_id for s in ep.run_result.sta_stats if s.vo_enabled and not s.is_ap]
    assert pooled_percentile({i: merged.get(i, []) for i in vo_ids}, 95) == (
        aggregate_vo_latency_percentile(ep.run_result, 95)
    )
    assert worst_sta_percentile({i: merged.get(i, []) for i in vo_ids}, 95)[0] == (
        worst_sta_p95(ep.run_result, vo_ids)["worst_p95_us"]
    )


def test_window_counter_deltas_sum_to_collect():
    """창 경계 차분의 합 = `collect()` — 키(STA×AC) 하나하나까지. t=0 출발점 0의 확인이기도 하다.

    고르지 않은 경계로 끊는다 (창 길이와 무관하게 성립해야 한다).
    """
    from pedca_sim.harness.kpi import Counters
    from pedca_sim.harness.runner import _WindowRecorder

    sim = Simulator(TINY.build(SEED))
    sim.run_until(37_000)
    recorder = _WindowRecorder(sim)  # 첫 창이 이미 돈 뒤에 만들어진다 (env.reset과 같다)
    recorder.close()
    for boundary in (90_001, 150_000, 200_000):
        sim.run_until(boundary)
        recorder.close()
    total = Counters.total(w.counters for w in recorder.windows)
    assert total.comparable() == Counters.from_run_result(sim.collect()).comparable()
    assert total.transmissions > 0 and sum(total.success.values()) > 0
    assert [(w.start_us, w.end_us) for w in recorder.windows] == [
        (0, 37_000), (37_000, 90_001), (90_001, 150_000), (150_000, 200_000),
    ]


def test_a_whole_episode_phase_equals_the_episode_kpi(p0):
    """구간 KPI(창별 표본·카운터 차분)와 전체 KPI(collect())가 같은 수를 낸다."""
    ep = p0[0]
    phase = ep.phase_kpi["steady"]
    for key in KPI_KEYS:
        if key in TIMING_KPI_KEYS:
            continue
        a, b = ep.kpi[key], phase[key]
        assert (a == b) or (isinstance(a, float) and math.isnan(a) and math.isnan(b)), key


def test_two_phases_split_the_episode_without_changing_it(p0):
    two = ScenarioSpec(
        "two-phase", SC.build, 100_000,
        (PhaseSpec("a", 0, 200_000), PhaseSpec("b", 200_000, 500_000)),
    )
    ep = run_episode(two, P0, SEED)
    assert ep.fingerprint == p0[0].fingerprint  # 구간 정의는 궤적과 무관하다
    a, b, whole = ep.phase_kpi["a"], ep.phase_kpi["b"], ep.kpi
    for key in ("vo_samples", "be_txops", "be_success_ap", "be_success_sta",
                "ds_transmitted", "pedca_txops", "drops_retry", "decisions"):
        assert a[key] + b[key] == whole[key], key
    assert (a["decisions"], b["decisions"]) == (1, 3)  # 창 1 / 창 2·3·4
    assert [p["num_windows"] for p in ep.phases] == [2, 3]
    first = {}
    for window in ep.window_vo_samples[:2]:
        for sta_id, samples in window.items():
            first.setdefault(sta_id, []).extend(samples)
    assert a["worst_vo_p95_us"] == worst_sta_percentile({1: first.get(1, [])}, 95)[0]


def test_a_phase_boundary_inside_a_window_is_rejected():
    bad = ScenarioSpec("bad", SC.build, 100_000, (PhaseSpec("a", 0, 150_000),))
    with pytest.raises(ValueError, match="창 경계"):
        run_episode(bad, P0, SEED)


def test_a_phase_population_must_be_vo_stations():
    bad = ScenarioSpec("bad", SC.build, 100_000,
                       (PhaseSpec("a", 0, 500_000, kpi_sta_ids=(2,)),))
    with pytest.raises(ValueError, match="VO STA가 아니다"):
        run_episode(bad, P0, SEED)


def test_window_kpi_rows_follow_the_windows(p0):
    ep = p0[0]
    per_window = [r["window_kpi"]["vo_samples"] for r in ep.decisions]
    assert per_window == [sum(len(v) for v in w.values()) for w in ep.window_vo_samples]
    assert sum(per_window) == ep.kpi["vo_samples"]


# ======================================================================
# 4. 결정 로그
# ======================================================================
def test_the_log_has_one_record_per_window_and_reads_as_input_then_action(p0):
    ep = p0[0]
    assert [r["window"] for r in ep.decisions] == list(range(5))
    first, second = ep.decisions[0], ep.decisions[1]
    assert first["decided"] is False and first["obs"] is None and first["info"] is None
    # 결정의 입력은 직전 창의 관측이다 — 같은 줄의 행동이 다스리는 창은 그다음 창
    assert second["obs"]["window_index"] == 0 and second["obs"]["time_us"] == 100_000
    assert second["start_us"] == 100_000 and second["info"]["clock_us"] == 200_000
    for record in ep.decisions:
        json.dumps(record, allow_nan=False)  # NaN 토큰 없이 직렬화된다
    assert ep.final_obs["window_index"] == 4


def test_fixed_params_apply_only_at_the_first_decision():
    ep, _, _ = _episode(SC, _fixed(ParamAction(pedca={"psrc_threshold": 4}), "P1-psrc4"))
    applied = [r["window"] for r in ep.decisions if r["applied"]]
    assert applied == [1]
    assert ep.decisions[1]["action"] == {"kind": "param", "pedca": {"psrc_threshold": 4}}
    assert ep.decisions[1]["rationale"]
    assert [r["action"] for r in ep.decisions[2:]] == [None] * 3
    assert [_bss_value(r, "psrc_threshold") for r in ep.decisions[1:]] == [4] * 4


def test_scheduled_params_apply_exactly_once_at_the_due_window():
    schedule = [(250_000, ParamAction(pedca={"cwds": 2}))]
    spec = PolicySpec("P2", functools.partial(ScheduledParamsPolicy, schedule))
    ep, _, _ = _episode(SC, spec)
    applied = [r["window"] for r in ep.decisions if r["applied"]]
    assert applied == [3]  # 창 경계 300 ms가 250 ms 이후 첫 경계다
    assert [_bss_value(r, "cwds") for r in ep.decisions[1:]] == [0, 0, 2, 2]
    assert "250000" in ep.decisions[3]["rationale"]
    assert ep.kpi["actions_applied"] == 1 and ep.kpi["rejections"] == 0


def test_an_out_of_standard_action_is_rejected_and_the_episode_goes_on(p0):
    ep, _, _ = _episode(SC, _fixed(ParamAction(pedca={"psrc_threshold": 9}), "P1-psrc9"))
    record = ep.decisions[1]
    assert record["applied"] is False
    assert record["rejection"].startswith("ValueError") and "PSRC" in record["rejection"]
    assert ep.kpi["rejections"] == 1 and ep.kpi["actions_applied"] == 0
    assert ep.num_windows == 5 and ep.decisions[-1]["end_us"] == 500_000
    assert ep.fingerprint == p0[0].fingerprint  # 거부된 창은 no-op으로 돌았다


def test_the_same_action_passes_when_the_standard_is_not_enforced():
    ep = run_episode(
        SC, _fixed(ParamAction(pedca={"psrc_threshold": 9}), "P1-psrc9-loose",
                   enforce_standard_actions=False), SEED,
    )
    assert ep.kpi["rejections"] == 0 and ep.kpi["actions_applied"] == 1
    assert _bss_value(ep.decisions[-1], "psrc_threshold") == 9


class _Garbage:
    """env가 해석할 수 없는 행동을 번갈아 낸다 — 정책 버그의 대역."""

    def __init__(self):
        self.items = iter(["turbo", 5, 2.5, {"bss": "x"}])

    def select(self, obs):
        return next(self.items)


def test_malformed_actions_are_rejections_not_crashes():
    ep = run_episode(SC, PolicySpec("garbage", _Garbage), SEED)
    reasons = [r["rejection"].split(":")[0] for r in ep.decisions[1:]]
    assert reasons == ["ValueError", "IndexError", "ValueError", "ValueError"]
    assert ep.kpi["rejections"] == 4
    assert ep.decisions[1]["action"] == {"kind": "raw", "repr": "'turbo'"}


class _Boom:
    def select(self, obs):
        raise RuntimeError("정책 버그")


def test_policy_exceptions_are_not_swallowed():
    with pytest.raises(RuntimeError, match="정책 버그"):
        run_episode(SC, PolicySpec("boom", _Boom), SEED)


class _Slow:
    def __init__(self):
        self.last_rationale = None

    def select(self, obs):
        time.sleep(0.003)
        return None


def test_decision_latency_is_measured():
    ep = run_episode(SC, PolicySpec("slow", _Slow), SEED)
    latencies = [r["decision_ms"] for r in ep.decisions]
    assert latencies[0] is None  # 창 0은 결정이 없다
    # sleep(3 ms)는 최소 3 ms를 보장한다 — 시계 해상도 차이만큼 여유를 둔다
    assert all(ms >= 2.5 for ms in latencies[1:])
    assert ep.kpi["decision_ms_max"] >= ep.kpi["decision_ms_mean"] >= 2.5


def test_decision_latency_is_non_negative_for_a_trivial_policy(p0):
    ep = p0[0]
    assert all(r["decision_ms"] >= 0.0 for r in ep.decisions[1:])
    assert 0.0 <= ep.kpi["decision_ms_mean"] <= ep.kpi["decision_ms_max"]


# ======================================================================
# 5. 기존 정책이 어댑터 없이 꽂힌다
# ======================================================================
def test_enum_policies_plug_in_and_disallowed_modes_are_rejected():
    high = run_episode(SC, PolicySpec("static-high", functools.partial(StaticPolicy, Action.HIGH)),
                       SEED)
    assert high.kpi["actions_applied"] == 4
    assert high.decisions[2]["action"] == {"kind": "enum", "value": "high"}
    assert high.decisions[2]["info"]["aifsn"]["VO"] == 4
    # LOW는 AIFSN[P-EDCA]=3(reserved)이라 strict env에서 매 창 거부된다
    low = run_episode(SC, PolicySpec("static-low", functools.partial(StaticPolicy, Action.LOW)),
                      SEED)
    assert low.kpi["rejections"] == 4 and low.kpi["actions_applied"] == 0


def test_tabular_q_is_updated_after_every_window():
    spec = PolicySpec("tq", functools.partial(TabularQPolicy, actions=STANDARD_SAFE_ACTIONS,
                                              seed=1))
    ep, _, policy = _episode(SC, spec)
    assert ep.kpi["rejections"] == 0
    assert policy.epsilon == pytest.approx(0.2 * 0.995 ** 4)  # update 4회
    frozen = PolicySpec("tq-frozen", spec.make, learn=False)
    _, _, policy = _episode(SC, frozen)
    assert policy.epsilon == 0.2


class _Prompted:
    """`last_prompt` 규약을 따르는 가짜 프롬프트 정책."""

    def __init__(self):
        self.last_prompt = None

    def select(self, obs):
        self.last_prompt = f"window {obs.window_index}"
        return None


def test_the_last_prompt_attribute_is_logged():
    ep = run_episode(TINY, PolicySpec("prompted", _Prompted), SEED)
    assert ep.decisions[1]["policy_trace"] == {"prompt": "window 0"}


def test_threshold_policy_plugs_in():
    spec = PolicySpec("thr", functools.partial(ThresholdPolicy, actions=STANDARD_SAFE_ACTIONS))
    ep = run_episode(TINY, spec, SEED)
    assert ep.kpi["rejections"] == 0
    assert ep.decisions[1]["action"]["kind"] == "enum"
    assert ep.policy_meta["actions"] == ["edca", "high"]


# ======================================================================
# 6. 행렬
# ======================================================================
def _comparable(ep) -> dict:
    """벽시계 값만 뺀 결과 (결정성 비교용)."""
    return {
        "key": ep.key,
        "fingerprint": ep.fingerprint,
        "kpi": {k: v for k, v in ep.kpi.items() if k not in TIMING_KPI_KEYS},
        "phase_kpi": {
            label: {k: v for k, v in kpi.items() if k not in TIMING_KPI_KEYS}
            for label, kpi in ep.phase_kpi.items()
        },
        "decisions": [
            {k: v for k, v in r.items() if k not in ("decision_ms", "window_kpi")}
            for r in ep.decisions
        ],
        "samples": ep.window_vo_samples,
    }


def _nan_safe(obj):
    return json.loads(json.dumps(obj, default=str).replace("NaN", "null"))


def test_matrix_order_is_deterministic_and_independent_of_workers():
    one = run_matrix([TINY], TINY_POLICIES, [1, 2], workers=1)
    four = run_matrix([TINY], TINY_POLICIES, [1, 2], workers=4)
    expected = [("tiny", p, s) for p in ("P0", "P1-be7") for s in (1, 2)]
    assert [ep.key for ep in one] == [ep.key for ep in four] == expected
    assert _nan_safe([_comparable(ep) for ep in one]) == _nan_safe(
        [_comparable(ep) for ep in four]
    )
    assert one[0].fingerprint != one[2].fingerprint  # 정책이 실제로 갈렸다


def test_matrix_writes_csv_and_jsonl(tmp_path):
    seen = []
    results = run_matrix([TINY], TINY_POLICIES, [1, 2], workers=2, out_dir=tmp_path,
                         on_result=lambda done, total, ep: seen.append((done, total)))
    assert sorted(seen) == [(1, 4), (2, 4), (3, 4), (4, 4)]
    with (tmp_path / "episodes.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [(r["policy"], r["seed"]) for r in rows] == [
        ("P0", "1"), ("P0", "2"), ("P1-be7", "1"), ("P1-be7", "2"),
    ]
    assert set(KPI_KEYS) <= set(rows[0])
    assert rows[0]["fingerprint"] == results[0].fingerprint
    assert rows[0]["num_sta"] == "4" and rows[0]["enforce_standard_actions"] == "True"
    with (tmp_path / "phases.csv").open() as f:
        phases = list(csv.DictReader(f))
    assert [r["phase"] for r in phases] == ["steady"] * 4
    logs = sorted(p.name for p in (tmp_path / "decisions").iterdir())
    assert logs == sorted(f"tiny__{p}__{s}.jsonl" for p in ("P0", "P1-be7") for s in (1, 2))
    lines = (tmp_path / "decisions" / "tiny__P1-be7__2.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines]
    assert [r["window"] for r in records] == [0, 1]
    assert records == results[3].decisions  # 메모리와 파일이 같은 값이다
    # episodes.jsonl — CSV가 못 담는 중첩 정보(설정 요약·구간·정책 메타)까지
    episodes = [json.loads(line) for line in
                (tmp_path / "episodes.jsonl").read_text().splitlines()]
    assert [(e["policy"], e["seed"]) for e in episodes] == [
        ("P0", 1), ("P0", 2), ("P1-be7", 1), ("P1-be7", 2),
    ]
    first = episodes[0]
    assert first["config_summary"]["num_sta_total"] == 4
    assert first["config_summary"] == json.loads(json.dumps(results[0].config_summary))
    assert first["phases"][0]["label"] == "steady" and first["fingerprint"] == results[0].fingerprint
    assert (tmp_path / first["decision_log"]).is_file()


def test_matrix_refuses_to_mix_with_old_results(tmp_path):
    run_matrix([TINY], [P0], [1], workers=1, out_dir=tmp_path)
    with pytest.raises(FileExistsError, match="이전 결과"):
        run_matrix([TINY], [P0], [1], workers=1, out_dir=tmp_path)
    run_matrix([TINY], [P0], [1], workers=1, out_dir=tmp_path, overwrite=True)
    with (tmp_path / "episodes.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 1  # 덮어썼다 — 두 실행이 섞이지 않는다


def test_unpicklable_specs_are_refused_before_spawning(tmp_path):
    lam = PolicySpec("lam", lambda: DefaultPolicy())
    with pytest.raises(TypeError, match="pickle"):
        run_matrix([TINY], [P0, lam], [1, 2], workers=2, out_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()  # 결과 파일을 만들기 전에 멈췄다
    # 같은 프로세스(workers=1)에서는 람다도 된다
    (ep,) = run_matrix([TINY], [lam], [1], workers=1)
    assert ep.kpi["decisions"] == 1


class _PidPolicy:
    def __init__(self):
        self.last_rationale = None

    def select(self, obs):
        self.last_rationale = f"pid={os.getpid()}"
        return None


def test_sequential_policies_run_in_the_calling_process():
    seq = PolicySpec("seq", _PidPolicy, sequential=True)
    results = run_matrix([TINY], [P0, seq], [1, 2], workers=2)
    assert [ep.key[1:] for ep in results] == [("P0", 1), ("P0", 2), ("seq", 1), ("seq", 2)]
    for ep in results[2:]:
        assert ep.decisions[1]["rationale"] == f"pid={os.getpid()}"
    assert results[0].fingerprint == results[2].fingerprint  # 둘 다 아무것도 안 바꿨다


def test_matrix_axes_are_validated():
    with pytest.raises(ValueError, match="하나 이상"):
        run_matrix([], [P0], [1])
    with pytest.raises(ValueError, match="겹친다"):
        run_matrix([TINY, TINY], [P0], [1])
    with pytest.raises(ValueError, match="겹친다"):
        run_matrix([TINY], [P0, PolicySpec("P0", DefaultPolicy)], [1])
    with pytest.raises(ValueError, match="겹친다"):
        run_matrix([TINY], [P0], [1, 1])
    with pytest.raises(TypeError):
        run_matrix([TINY], [P0], ["1"])
    with pytest.raises(ValueError, match="workers"):
        run_matrix([TINY], [P0], [1], workers=0)


def test_the_smoke_script_runs(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("harness_smoke", SMOKE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(["--workers", "1", "--episode-s", "0.2", "--window-ms", "100",
                 "--stas", "4", "--seeds", "1", "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert "최악 VO STA p95" in out and "paired" in out
    with (tmp_path / "episodes.csv").open() as f:
        assert [r["policy"] for r in csv.DictReader(f)] == ["P0", "P1-psrc4"]
