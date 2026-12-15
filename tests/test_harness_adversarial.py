"""평가 하네스 적대적 검증 (구현과 독립된 검증자가 추가).

구현자의 주장을 **구현의 테스트와 다른 방법으로** 다시 확인한다. 통과하는 테스트는
주장을 더 센 형태로 고정하고, `xfail(strict=True)`는 발견한 결함을 재현한다 — 결함이
고쳐지면 strict xfail이 XPASS로 실패하므로 그때 표시를 걷어낼 것.

  1. 지문 보존(더 센 판): 시뮬레이터 **전체 상태**(STA·EDCAF·큐 내용·TXOP·P-EDCA 상태·
     채널·트래픽 생성기·RNG 스트림)의 깊은 값 비교 — seed·STA 수·창 길이(배수 아님 포함).
  2. 짝 비교: 1144r1 명시형 설정에서 BSS·AP·VO STA 스코프로 "지금 값 전부"를 매 창 줘도 무연산.
  3. 창 귀속 = `end_time` 귀속, 폐기(lifetime)까지 창 합 = 전체.
  4. 거부: BSS·STA·경계 섞인 행동의 all-or-nothing, 거부 뒤 유효 행동 = 그 행동만 준 실행.
  5. 경계 조건: warmup, 창 > 에피소드, 배수 아닌 길이, 빈 창, P2 시각, 빈 ParamAction.
  6. 통계: t 표를 수치 적분 없이 불완전 베타로 다시 계산, 분위수 = numpy linear(ulp 이내).
  7. 결함 재현(xfail): AGILE 모드 강제, 합치면 표준 밖인 BSS+STA 행동, overwrite 뒤 옛 로그,
     대소문자만 다른 이름(macOS), make()의 인스턴스 공유, Observation.num_sta, summarize 중복.
     → 하네스 몫(D1·D2·D3·D6·D8)은 작업 1b에서 고쳐 마커를 뗐다(D1·D6은 "거부"를 단언하도록
     바꿈, 상세 회귀 테스트는 tests/test_harness_fixes.py). env 몫 D4(BSS+STA 합성 표준 밖)·
     D5(Observation.num_sta)는 작업 2에서 고쳐 마커를 뗐다(상세 회귀는 tests/test_activity.py).
"""

from __future__ import annotations

import csv
import dataclasses
import enum
import functools
import json
import math
import random
import time
from collections import deque

import numpy as np
import pytest

from pedca_sim import SimConfig, Simulator, TrafficConfig, paper_compat_pedca
from pedca_sim.agent import (
    EDCA_PARAM_KEYS,
    PEDCA_PARAM_KEYS,
    Action,
    ActionBounds,
    ParamAction,
    PedcaEnv,
)
from pedca_sim.traffic import TrafficGenerator
from pedca_sim.config import AgileMode, EdcaConfig
from pedca_sim.harness import (
    KPI_KEYS,
    T_CRIT_95,
    DefaultPolicy,
    EpisodeResult,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    ScheduledParamsPolicy,
    result_fingerprint,
    run_episode,
    run_matrix,
    s1_intel,
    summarize,
)
from pedca_sim.metrics import percentile

P0 = PolicySpec("P0", DefaultPolicy)


# ======================================================================
# 도구 — 시뮬레이터 전체 상태의 깊은 값 직렬화
# ======================================================================
def _ser(o, path=frozenset()):
    """값 비교용 직렬화. 객체 동일성이 아니라 **값**을 본다 (float은 repr — NaN도 같다)."""
    if o is None or isinstance(o, (bool, int, str)):
        return o
    if isinstance(o, float):
        return ("f", repr(o))
    if isinstance(o, enum.Enum):
        return ("E", type(o).__name__, _ser(o.value, path))
    if isinstance(o, random.Random):
        return ("RNG", o.getstate())
    if id(o) in path:
        return ("CYCLE", type(o).__name__)
    path = path | {id(o)}
    if isinstance(o, dict):
        return ("D", sorted((repr(k), _ser(v, path)) for k, v in o.items()))
    if isinstance(o, (list, tuple, deque)):
        return (type(o).__name__, [_ser(x, path) for x in o])
    if isinstance(o, (set, frozenset)):
        return ("S", sorted(repr(_ser(x, path)) for x in o))
    if type(o).__name__ == "Trace":
        return ("SKIP",)
    if hasattr(o, "__dict__"):
        d = dict(vars(o))
        if dataclasses.is_dataclass(o):
            for f in dataclasses.fields(o):
                d.setdefault(f.name, getattr(o, f.name))
        return ("O", type(o).__name__, _ser(d, path))
    return ("R", repr(o))


def _sim_state(sim) -> dict:
    """STA 전부(EDCAF·큐 내용·성공/폐기 리스트·TXOP·P-EDCA·NAV·파라미터 뷰), 채널, 트래픽
    생성기, 처리 순서, BSS·Sim 설정, RNG 스트림 전부. STA마다 들고 있는 `cfg`·`streams`는
    한 번만 싣는다(같은 객체다)."""
    skip = ("cfg", "streams", "trace")
    return {
        "clock": sim.clock,
        "stations": [_ser({k: v for k, v in vars(s).items() if k not in skip})
                     for s in sim.stations],
        "order": [s.id for s in sim._order],
        "channel": _ser(sim.channel),
        # 파생 캐시(`TrafficGenerator.CACHE_ATTRS` — 미세 최적화)는 상태가 아니라 뺀다: 내용이 실행 경로·객체 id에 따라 다르다.
        "traffic": _ser({k: v for k, v in vars(sim.traffic).items()
                         if k != "streams" and k not in TrafficGenerator.CACHE_ATTRS}),
        "streams": _ser(sim.streams),
        "bss": _ser(sim.bss),
        "cfg": _ser(sim.cfg),
    }


def _episode_state(scenario, spec, seed, **kw):
    seen = {}

    def grab(env, policy):
        seen["state"] = _sim_state(env.sim)
        seen["sim"] = env.sim

    ep = run_episode(scenario, spec, seed, inspect=grab, **kw)
    return ep, seen


def _plain_state(scenario, seed):
    sim = Simulator(scenario.build(seed))
    result = sim.run()
    return result, _sim_state(sim)


@pytest.fixture(scope="module")
def small_p0():
    sc = s1_intel(4, episode_us=300_000, window_us=50_000, name="adv4")
    return sc, run_episode(sc, P0, 5)


# ======================================================================
# 1. 지문 보존 — 전체 상태
# ======================================================================
@pytest.mark.parametrize(
    "num_sta,window_us,episode_us,seed",
    [
        (4, 37_000, 300_000, 11),      # 창이 에피소드를 나누지 않는다 (마지막 창 4 ms)
        (8, 100_000, 300_000, 7),
        (8, 70_000, 300_000, 5),       # 마지막 창 20 ms
        (12, 125_000, 375_000, 2),
    ],
)
def test_p0_full_simulator_state_equals_a_plain_run(num_sta, window_us, episode_us, seed):
    sc = s1_intel(num_sta, episode_us=episode_us, window_us=window_us, name=f"deep{num_sta}")
    ep, seen = _episode_state(sc, P0, seed, keep_run_result=True)
    result, plain = _plain_state(sc, seed)
    assert ep.num_windows == math.ceil(episode_us / window_us)
    assert seen["state"] == plain
    assert ep.fingerprint == result_fingerprint(result)
    assert ep.kpi["vo_samples"] > 0


def test_the_deep_state_comparator_is_not_vacuous():
    """대조: 궤적에 아직 안 드러난 설정 변경(CWds 1)도 전체 상태 비교는 잡는다."""
    sc = s1_intel(4, episode_us=100_000, window_us=50_000, name="ctl")
    _, plain = _plain_state(sc, 1)
    _, seen = _episode_state(sc, PolicySpec("ctl", functools.partial(
        FixedParamsPolicy, ParamAction(pedca={"cwds": 1}))), 1)
    assert seen["state"]["bss"] != plain["bss"]  # BSS 설정의 CWds 1 vs 0


class _CurrentValues:
    """매 창: BSS(전 필드)·AP(ap_edca 뷰)·VO STA 하나에 **각자의 지금 값 전부**를 다시 준다."""

    def __init__(self, num_sta: int, episode_us: int):
        bss = s1_intel(num_sta, episode_us=episode_us).build(0).bss[0]
        self.bss = ParamAction(
            pedca={k: getattr(bss.pedca, k) for k in PEDCA_PARAM_KEYS},
            edca={n: dict(getattr(bss.edca, n)) for n in EDCA_PARAM_KEYS if getattr(bss.edca, n)},
        )
        self.ap = ParamAction(
            edca={n: dict(getattr(bss.ap_edca, n)) for n in EDCA_PARAM_KEYS if getattr(bss.ap_edca, n)}
        )

    def select(self, obs):
        return {"bss": {0: self.bss}, "sta": {0: self.ap, 1: self.bss}}


def test_current_values_in_every_scope_are_a_no_op_on_the_1144_config():
    """명시형 BSS(축약형과 달리 copy-on-write가 돌지 않는 형태) + STA 사본 분리까지.

    1144r1의 VO TXOP limit 6,000 us·lifetime = 실행 길이는 strict 인코딩 밖이라
    (32 us 배수 아님, 500 TU 초과) strict env는 거부한다 — 그래서 loose로 적용한다.
    """
    sc = s1_intel(4, episode_us=200_000, window_us=20_000, name="cur")
    spec = PolicySpec("cur", functools.partial(_CurrentValues, 4, 200_000),
                      enforce_standard_actions=False)
    ep, seen = _episode_state(sc, spec, 9)
    assert ep.kpi["actions_applied"] == 9 and ep.kpi["rejections"] == 0
    assert {e["sta_id"] for e in ep.decisions[-1]["info"]["sta_params"]} == {0, 1}  # 사본이 실제로 생겼다
    _, plain = _plain_state(sc, 9)
    assert seen["state"] == plain
    strict = run_episode(sc, PolicySpec("cur-strict", spec.make), 9)
    assert strict.kpi["rejections"] == 9 and strict.kpi["actions_applied"] == 0


# ======================================================================
# 2. 창 귀속과 카운터
# ======================================================================
def test_window_attribution_equals_end_time_attribution_and_lists_are_time_ordered():
    """표본의 창 = 리스트에 붙은 창 = `end_time`이 든 창 (pop_success가 end_time = now로 붙인다)."""
    sc = s1_intel(8, episode_us=300_000, window_us=60_000, name="attr")
    ep, seen = _episode_state(sc, P0, 4)
    sim = seen["sim"]
    for sta in sim.stations:
        for edcaf in sta.edcafs.values():
            ends = [f.end_time for f in edcaf.tx_success]
            assert ends == sorted(ends)
    for record, window in zip(ep.decisions, ep.window_vo_samples):
        a, b = record["start_us"], record["end_us"]
        by_end = {
            sta.id: [f.end_time - f.enqueue_time for f in sta.edcafs["VO"].tx_success
                     if a <= f.end_time < b]
            for sta in sim.stations
        }
        assert window == {k: v for k, v in by_end.items() if v}


def _lossy(seed: int) -> SimConfig:
    """짧은 VO lifetime + 고부하 — lifetime 폐기가 실제로 난다 (축약형: VO STA도 BE를 든다)."""
    return SimConfig(
        sim_time=200_000, num_sta=10, num_vo=6, num_pedca=3, seed=seed,
        strict_standard=False, pedca=paper_compat_pedca(),
        edca=EdcaConfig(msdu_lifetime_us={"VO": 3_072}),
        traffic=TrafficConfig(vo_arrival_min=200, vo_arrival_max=300),
    )


def test_window_sums_equal_the_episode_including_lifetime_drops():
    sc = ScenarioSpec("lossy", _lossy, 40_000,
                      (PhaseSpec("a", 0, 80_000), PhaseSpec("b", 80_000, 200_000)))
    # seed 2: 역할 가정 점검은 활동(성공·폐기)으로 한다. 표준 타이밍(2026-11-23)에서 seed 1은 VO STA의 BE가
    # 200 ms 동안 한 건도 성공·폐기하지 않아 가정이 '깨지지 않은' 실행이 된다 — 아래 NaN 검사가 공허해진다.
    ep = run_episode(sc, P0, 2)
    assert ep.kpi["drops_lifetime"] > 100  # 폐기 경로가 실제로 돌았다
    additive = ("vo_samples", "drops_retry", "drops_lifetime", "vo_drops_retry",
                "vo_drops_lifetime", "ds_transmitted", "pedca_txops", "be_success_ap",
                "be_success_sta", "decisions", "rejections", "actions_applied")
    for key in additive:
        assert sum(r["window_kpi"][key] for r in ep.decisions) == ep.kpi[key], key
        assert ep.phase_kpi["a"][key] + ep.phase_kpi["b"][key] == ep.kpi[key], key
    # 축약형 기본 트래픽은 VO STA에도 BE를 얹는다 -> BE TXOP 역할 가정이 깨져 NaN (숫자를 지어내지 않는다)
    assert math.isnan(ep.kpi["be_txops"]) and math.isnan(ep.kpi["ap_txop_share"])
    assert all(r["window_kpi"]["be_txops"] is None for r in ep.decisions)


# ======================================================================
# 3. 거부 — all-or-nothing, 거부 뒤
# ======================================================================
class _Seq:
    def __init__(self, actions):
        self.actions = list(actions)

    def select(self, obs):
        return self.actions.pop(0) if self.actions else None


def _seq_spec(name, actions, **kw):
    return PolicySpec(name, functools.partial(_Seq, actions), **kw)


_BAD = ParamAction(pedca={"psrc_threshold": 9})
_OK = ParamAction(pedca={"cwds": 2})


@pytest.mark.parametrize(
    "action",
    [
        {"bss": {0: _OK}, "sta": {1: _BAD}},
        {"bss": {0: _BAD}, "sta": {1: _OK}},
        {"bss": {0: _OK}, "bounds": ActionBounds(pedca={"cwds": range(0, 3)})},  # allow_pedca_enabled 기본 True = 표준 밖
        {0: _OK, 7: _OK},  # 없는 BSS
    ],
    ids=["sta-bad", "bss-bad", "bounds-bad", "unknown-bss"],
)
def test_a_rejected_mixed_action_applies_nothing(small_p0, action):
    sc, p0 = small_p0
    ep = run_episode(sc, _seq_spec("mixed", [action]), 5)
    assert ep.kpi["rejections"] == 1 and ep.kpi["actions_applied"] == 0
    assert ep.decisions[1]["rejection"].startswith("ValueError")
    assert ep.fingerprint == p0.fingerprint
    for record in ep.decisions[1:]:
        assert record["info"]["bss_params"][0]["pedca"]["cwds"] == 0
        assert [e["sta_id"] for e in record["info"]["sta_params"]] == [0]  # AP(ap_edca)만
        assert record["info"]["sta_action_bounds"] is None


def test_a_rejection_followed_by_a_valid_action_equals_the_valid_action_alone(small_p0):
    sc, _ = small_p0
    x = ParamAction(edca={"aifsn": {"BE": 7}})
    ep = run_episode(sc, _seq_spec("rej-then-x", [_BAD, x]), 5)
    ref = run_episode(sc, PolicySpec("x-only", functools.partial(
        ScheduledParamsPolicy, [(100_000, x)])), 5)
    assert [r["window"] for r in ep.decisions if r["rejection"]] == [1]
    assert [r["window"] for r in ep.decisions if r["applied"]] == [2]
    assert [r["window"] for r in ref.decisions if r["applied"]] == [2]
    assert ep.fingerprint == ref.fingerprint


def test_strict_env_rejects_a_bss_plus_sta_action_that_is_jointly_out_of_standard(small_p0):
    """D4 (작업 2에서 고침; 검증 당시 strict xfail): ④ 스코프 행동은 BSS·STA 부분을 **각각**
    적용 전 설정 위에서 검사했다. BSS CWmax[VO]=3 + STA1 CWmin[VO]=7은 따로는 합법이지만 적용
    결과 STA1이 CWmin 7 > CWmax 3(§9.4.2.27 인코딩 불가)이 되는데 strict env가 통과시켰다 —
    하네스의 '표준 밖 = 거부'가 깨졌다. 이제 STA 부분을 BSS 적용 뒤의 뷰로 판정한다."""
    sc, _ = small_p0
    action = {"bss": {0: ParamAction(edca={"cwmax": {"VO": 3}})},
              "sta": {1: ParamAction(edca={"cwmin": {"VO": 7}})}}
    ep = run_episode(sc, _seq_spec("joint", [action]), 5)
    sta1 = [e for e in ep.decisions[1]["info"]["sta_params"] if e["sta_id"] == 1]
    assert ep.kpi["rejections"] == 1, (
        f"적용됨: STA1 VO CWmin/CWmax = {sta1[0]['edca']['cwmin']['VO']}/"
        f"{sta1[0]['edca']['cwmax']['VO']}" if sta1 else "적용됨")


# ======================================================================
# 4. 경계 조건
# ======================================================================
def test_warmup_moves_only_the_phase_kpi(tmp_path):
    """warmup_windows=1은 구간 KPI·phases.csv만 바꾼다. episodes.csv와 summarize/paired의
    기본(phase=None)은 첫 창(어떤 정책이든 기본값으로 도는 창)을 포함한 에피소드 전체다 —
    그래서 warm-up 시나리오에 phase=None이면 경고한다(D9, 작업 1b)."""
    sc = s1_intel(4, episode_us=300_000, window_us=100_000, warmup_windows=1, name="wu")
    be7 = PolicySpec("P1-be7", functools.partial(FixedParamsPolicy, ParamAction(edca={"aifsn": {"BE": 7}})))
    res = run_matrix([sc], [P0, be7], [2], workers=1, out_dir=tmp_path)
    p0, p1 = res
    assert p0.decisions[0]["window_kpi"] == p1.decisions[0]["window_kpi"]  # 첫 창은 정책과 무관
    assert p0.window_vo_samples[0] == p1.window_vo_samples[0]
    steady = p0.phase_kpi["steady"]
    assert steady["vo_samples"] == sum(len(v) for w in p0.window_vo_samples[1:] for v in w.values())
    assert steady["decisions"] == 2 and p0.phases[0]["num_windows"] == 2
    with (tmp_path / "phases.csv").open() as f:
        assert {(r["start_us"], r["end_us"], r["num_windows"]) for r in csv.DictReader(f)} == {
            ("100000", "300000", "2")}
    with pytest.warns(UserWarning, match="warm-up"):
        whole = summarize(res, "vo_samples", by=("policy",))
    phase = summarize(res, "vo_samples", by=("policy",), phase="steady")
    assert whole[0]["mean"] == p0.kpi["vo_samples"] > phase[0]["mean"] == steady["vo_samples"]


def test_a_window_longer_than_the_episode_gives_one_window_and_no_decision():
    sc = s1_intel(4, episode_us=200_000, window_us=300_000, name="big")
    ep = run_episode(sc, PolicySpec("P1", functools.partial(
        FixedParamsPolicy, ParamAction(pedca={"cwds": 2}))), 1)
    assert ep.num_windows == 1 and [(r["start_us"], r["end_us"]) for r in ep.decisions] == [(0, 200_000)]
    assert ep.kpi["decisions"] == 0 and ep.kpi["actions_applied"] == 0  # P1은 끝내 못 들어간다
    assert math.isnan(ep.kpi["decision_ms_mean"])
    assert ep.fingerprint == result_fingerprint(Simulator(sc.build(1)).run())


def test_a_non_multiple_episode_with_warmup():
    sc = s1_intel(4, episode_us=250_000, window_us=100_000, warmup_windows=1, name="odd")
    ep = run_episode(sc, P0, 1)
    assert [(r["start_us"], r["end_us"]) for r in ep.decisions] == [
        (0, 100_000), (100_000, 200_000), (200_000, 250_000)]
    assert ep.phases[0]["start_us"] == 100_000 and ep.phases[0]["num_windows"] == 2
    bad = ScenarioSpec("odd-bad", sc.build, 100_000, (PhaseSpec("x", 0, 225_000),))
    with pytest.raises(ValueError, match="창 경계"):
        run_episode(bad, P0, 1)


def test_empty_windows_are_null_in_json_and_one_vo_sta_makes_worst_equal_pooled():
    sc = s1_intel(4, episode_us=60_000, window_us=5_000, name="tinyw")  # VO 1대, 창 5 ms
    ep = run_episode(sc, P0, 1)
    nulls = [r for r in ep.decisions if r["window_kpi"]["worst_vo_p95_us"] is None]
    assert 0 < len(nulls) < ep.num_windows
    assert all(r["window_kpi"]["worst_vo_sta"] == 1 for r in nulls)  # NaN이면 표본 없는 첫 STA
    json.dumps(ep.decisions, allow_nan=False)
    assert ep.kpi["worst_vo_p95_us"] == ep.kpi["pooled_vo_p95_us"]
    assert ep.kpi["worst_vo_sta"] == 1


def test_scheduled_params_off_grid_same_time_past_and_never_due():
    schedule = [
        (250_000, ParamAction(pedca={"cwds": 1})),
        (250_000, ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"BE": 6}})),
        (0, ParamAction(edca={"aifsn": {"BE": 5}})),
        (9_000_000, ParamAction(pedca={"cwds": 0})),   # 에피소드 밖 — 조용히 적용되지 않는다
    ]
    sc = s1_intel(4, episode_us=400_000, window_us=100_000, name="p2")
    ep = run_episode(sc, PolicySpec("P2", functools.partial(ScheduledParamsPolicy, schedule)), 1)
    assert [r["window"] for r in ep.decisions if r["applied"]] == [1, 3]
    pairs = [(r["info"]["bss_params"][0]["pedca"]["cwds"], r["info"]["bss_params"][0]["aifsn"]["BE"])
             for r in ep.decisions[1:]]
    assert pairs == [(0, 5), (0, 5), (2, 6)]
    # 같은 경계의 항목은 하나로 합쳐 all-or-nothing — 뒤 항목이 표준 밖이면 앞 항목도 함께 거부된다
    merged_bad = [(250_000, ParamAction(pedca={"cwds": 1})), (250_000, ParamAction(pedca={"cwds": 3}))]
    ep = run_episode(sc, PolicySpec("P2b", functools.partial(ScheduledParamsPolicy, merged_bad)), 1)
    assert ep.kpi["rejections"] == 1 and ep.kpi["actions_applied"] == 0


def test_an_empty_fixed_action_counts_as_applied_but_changes_nothing(small_p0):
    sc, p0 = small_p0
    ep = run_episode(sc, PolicySpec("empty", functools.partial(FixedParamsPolicy, ParamAction())), 5)
    assert ep.kpi["actions_applied"] == 1 and ep.decisions[1]["action"] == {"kind": "param"}
    assert ep.fingerprint == p0.fingerprint


def test_bss_scope_edca_does_not_reach_the_ap():
    """DESIGN §13 — AP는 ap_edca(자기 뷰)를 들고 있어 BSS 스코프 EDCA 행동이 닿지 않는다."""
    sc = s1_intel(4, episode_us=100_000, window_us=50_000, name="ap")
    seen = {}
    run_episode(sc, PolicySpec("cw", functools.partial(
        FixedParamsPolicy, ParamAction(edca={"cwmin": {"BE": 31}}))), 1,
        inspect=lambda env, pol: seen.update(
            ap=env.sim.stations[0].edcafs["BE"].cwmin, sta=env.sim.stations[1].edcafs["BE"].cwmin))
    assert seen == {"ap": 15, "sta": 31}


# ======================================================================
# 5. 결정 로그
# ======================================================================
_SCHEMA = {"window", "start_us", "end_us", "decided", "obs", "action", "applied", "rejection",
           "decision_ms", "rationale", "policy_trace", "prompt_version", "reward", "info",
           "window_kpi"}


def test_decision_records_have_exactly_the_documented_keys(small_p0):
    _, p0 = small_p0
    assert all(set(r) == _SCHEMA for r in p0.decisions)
    assert all(set(r["window_kpi"]) == set(KPI_KEYS) for r in p0.decisions)


class _SlowUpdate:
    def select(self, obs):
        return None

    def update(self, reward, obs):
        time.sleep(0.05)


def test_decision_latency_excludes_env_step_and_update():
    """select는 즉시 반환, update는 50 ms, 창 하나의 시뮬레이션은 수백 ms — 어느 쪽도 섞이면 안 된다."""
    sc = s1_intel(4, episode_us=150_000, window_us=50_000, name="lat")
    ep = run_episode(sc, PolicySpec("slow-update", _SlowUpdate), 1)
    assert ep.kpi["decisions"] == 2
    assert all(r["decision_ms"] < 25.0 for r in ep.decisions[1:])


# ======================================================================
# 6. 통계 — 독립 계산
# ======================================================================
def _betacf(a, b, x):
    tiny, c, d = 1e-300, 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        for aa in (m * (b - m) * x / ((a - 1 + 2 * m) * (a + 2 * m)),
                   -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 1 + 2 * m))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-15:
            break
    return h


def _betai(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _t_crit_975(df: int) -> float:
    """P(|T| > t) = I_{df/(df+t²)}(df/2, 1/2) = 0.05 를 이분법으로 푼다."""
    lo, hi = 0.0, 100.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _betai(df / 2, 0.5, df / (df + mid * mid)) > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def test_the_t_table_matches_independently_computed_quantiles():
    for df in range(1, 31):
        assert T_CRIT_95[df] == round(_t_crit_975(df), 3), df
    assert round(_t_crit_975(40), 3) == 2.021  # DESIGN §8의 "df 40 실제 2.021"


def test_percentile_is_numpy_linear_up_to_rounding():
    rng = random.Random(0)
    for _ in range(500):
        xs = [rng.randint(100, 30_000) for _ in range(rng.randint(1, 60))]
        for q in (50, 95, 99):
            assert percentile(xs, q) == pytest.approx(float(np.percentile(xs, q)), rel=1e-12, abs=1e-9)
    # 손계산: 11개, q95 -> r = 9.5 -> 100 + 0.5 x 10
    assert percentile([110, 10, 30, 20, 50, 40, 70, 60, 90, 80, 100], 95) == 105.0


# ======================================================================
# 7. 결함 재현 (strict xfail)
# ======================================================================
def _agile_high(seed: int) -> SimConfig:
    return SimConfig(sim_time=200_000, num_sta=6, num_vo=3, num_pedca=2, seed=seed,
                     strict_standard=False, agile_mode=AgileMode.HIGH)


def test_a_static_agile_high_shorthand_config_is_refused():
    """D1 (작업 1b에서 고침; 검증 당시 xfail 이름
    `test_p0_equals_a_plain_run_even_for_a_static_agile_high_config`).

    PedcaEnv.reset()이 cfg.agile_mode = OFF로 강제한다 — 축약형 설정의 AGILE HIGH/LOW(정적
    AGILE 기준선, CLI --agile-mode)는 하네스에서 조용히 OFF로 돌았다. 고친 뒤에는 'P0 = 같은
    설정의 Simulator.run()'이 깨지는 설정을 하네스가 **거부**한다(조용히 다른 실험을 돌리지
    않는다). 거부 전에는 실제로 달랐다는 것도 확인한다.
    """
    sc = ScenarioSpec("agile-high", _agile_high, 100_000, (PhaseSpec("all", 0, 200_000),))
    with pytest.raises(ValueError, match="하네스는 명시형 bss 설정 또는 agile OFF만"):
        run_episode(sc, P0, 3)
    env = PedcaEnv(_agile_high(3), window_us=100_000)
    env.reset(3)
    assert env.sim.bss[0].edca.aifsn["VO"] == 2  # env는 OFF로 돈다
    assert Simulator(_agile_high(3)).bss[0].edca.aifsn["VO"] == 4  # 그냥 실행은 HIGH


def test_overwrite_leaves_only_this_runs_decision_logs(tmp_path):
    """D2 (작업 1b에서 고침): overwrite=True가 CSV·episodes.jsonl만 다시 쓰고 decisions/의 옛
    로그를 남겼다 — decisions/*.jsonl을 모으면(SLM 증류 데이터셋) 지난 실행의 에피소드가 섞였다."""
    sc = s1_intel(4, episode_us=100_000, window_us=50_000, name="ow")
    run_matrix([sc], [P0], [1, 2], workers=1, out_dir=tmp_path)
    run_matrix([sc], [P0], [1], workers=1, out_dir=tmp_path, overwrite=True)
    assert sorted(p.name for p in (tmp_path / "decisions").iterdir()) == ["ow__P0__1.jsonl"]


def test_names_that_collide_case_insensitively_are_refused(tmp_path):
    """D3 (작업 1b에서 고침): 이름 중복 검사가 대소문자를 구분했는데 결정 로그는 파일 이름이다 —
    macOS 기본(APFS, 대소문자 무시)에서 'P1-x'와 'p1-X'의 로그가 같은 파일이 되어 하나가 조용히
    덮어써졌다."""
    sc = s1_intel(4, episode_us=100_000, window_us=50_000, name="cs")
    with pytest.raises(ValueError):
        run_matrix([sc], [PolicySpec("P1-x", DefaultPolicy), PolicySpec("p1-X", DefaultPolicy)],
                   [1], workers=1, out_dir=tmp_path)


_SHARED = FixedParamsPolicy(ParamAction(pedca={"cwds": 2}))


def _shared_make():
    return _SHARED


def test_a_shared_policy_instance_is_detected_or_isolated():
    """D6 (작업 1b에서 고침 — '감지' 쪽): make()가 같은 인스턴스를 돌려줘도 감지하지 않았다 —
    workers=1에서는 두 번째 에피소드부터 P1이 적용되지 않고(관측: [1, 0, 0]), 프로세스 병렬에서는
    pickle 사본이라 적용됐다(관측: [1, 1, 1]). 이제 workers 수와 무관하게 시작 전에 거부한다."""
    sc = s1_intel(4, episode_us=100_000, window_us=50_000, name="sh")
    for workers in (1, 3):
        with pytest.raises(ValueError, match="같은 객체"):
            run_matrix([sc], [PolicySpec("shared", _shared_make)], [1, 2, 3], workers=workers)
    assert _SHARED._issued is False  # 아무 에피소드도 돌지 않았다


@pytest.mark.parametrize("num_sta,num_pedca", [(4, 1), (16, 4)])
def test_observation_station_counts_on_the_1144_config(num_sta, num_pedca):
    """D5 (작업 2에서 고침; 검증 당시 strict xfail): bss= 명시형 설정에서 _observe가
    sim.cfg.num_sta/num_pedca(축약형 기본 10/2)를 읽었다 — LLM 프롬프트에 '10 total, 2 P-EDCA'가
    실렸다. 이제 시뮬레이터의 실제 STA 목록에서 센다(프롬프트 v0.1-dev)."""
    env = PedcaEnv(s1_intel(num_sta).build(1), window_us=20_000)
    obs = env.reset(1)
    assert (obs.num_sta, obs.num_pedca) == (num_sta, num_pedca)


def _fake_ep(policy, seed, value):
    kpi = {key: 0 for key in KPI_KEYS}
    kpi["worst_vo_p95_us"] = value
    return EpisodeResult(scenario="S", policy=policy, seed=seed, window_us=1, episode_us=1, kpi=kpi)


def test_summarize_refuses_duplicate_episodes():
    """D8 (작업 1b에서 고침): paired는 같은 (묶음, 정책, seed) 중복을 ValueError로 막지만
    summarize는 조용히 n을 늘렸다 — 두 실행의 결과 리스트를 이어 붙이면 n이 두 배가 되고 CI가
    좁아졌다."""
    results = [_fake_ep("P0", s, float(s)) for s in (1, 2, 3)]
    with pytest.raises(ValueError):
        summarize(results + results, "worst_vo_p95_us")
