"""작업 2(트래픽 활성 구간 · S2 · env D4/D5) 적대적 검증 — 구현과 독립된 검증자가 추가 (2026-10-15).

구현자의 주장을 **구현의 테스트와 다른 방법으로** 다시 확인한다. 통과하는 테스트는 주장을 더 센
형태로 고정하고, `xfail(strict=True)`는 발견한 결함을 재현한다 — 고치면 XPASS로 실패하므로 그때
표시를 걷어낼 것.

  1. 게이트 경로 투명성(더 센 판): 트래픽 경로 전부(legacy AC_VO · CBR 디더 · UniformPeriodFlow ·
     다운링크 플로우 · 다운링크 full buffer · 다중 BSS · precise)에서, 한 STA에만 실행 전체를 덮는
     구간을 줘도 구간 None과 **시뮬레이터 전체 상태**(큐 내용·트래픽 생성기·RNG 스트림까지)가 같다.
  2. 청킹 불변: precise 2 BSS·BSS마다 다른 구간·홀수 경계(0·sim_time·1틱 구간 포함)에서 무작위
     분할 실행 == 일괄 실행, env 창이 구간 경계와 어긋나도(7 ms·33.333 ms) P0 == `run()`.
  3. 의미: 다운링크 스트림(`traffic_dl`)도 쉬는 동안 소비 0, AP는 쉬는 목적지를 보충하지 않는다,
     1틱 구간, legacy 두 번째 구간의 새 출발, 하네스 짝 비교(P0 vs P1 VO 도착 동일), S2 ↔ S1 짝
     (DESIGN-traffic §11.3 (b)의 "S1-n16·S1-n8과 같은 도착" 주장).
  4. 설정: 겹침·중첩·중복 병합 = 합집합의 실행, `replace`·SimConfig 재검증 멱등. 결함 재현(고쳐져 통과):
     **생성 뒤 대입한 구간은 정규화·검사를 건너뛴다** — `Simulator.run()`과 하네스 P0(env가
     `replace`로 다시 정규화)가 갈라진다.
  5. env D4: 무작위 BSS+STA 혼합 행동 150회 — strict env가 받으면 모든 STA 뷰가 인코딩 가능,
     거부하면 상태(뷰 객체 동일성·EDCAF 캐시·경계·시계)가 그대로. 두 BSS가 EdcaConfig를 공유할 때.
  6. env D5: 둘째 BSS의 구간(노드 id 101+), BSS 스코프 멤버십, 짧은 마지막 창.
  7. 하네스: 겹치는 구간의 창 모집단 = 첫 구간, warm-up 0인 S2의 창 KPI, 표의 모든 STA 수 조합의
     S2 구성 = S1 구성. 결함 재현(xfail): GUI `spec_from_config`가 활성 구간을 조용히 떨군다.
"""

from __future__ import annotations

import dataclasses
import enum
import functools
import math
import random
from collections import deque

import pytest

from pedca_sim import (
    BssConfig,
    CbrFlow,
    SimConfig,
    Simulator,
    TrafficConfig,
    UniformPeriodFlow,
)
from pedca_sim.agent import ActionBounds, ParamAction, PedcaEnv
from pedca_sim.config import (
    AC_LIST,
    EdcaConfig,
    PedcaConfig,
    PhyModel,
    TopologyConfig,
    normalize_activity_windows,
)
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    result_fingerprint,
    run_episode,
    s2_intel,
    s2_phase_plan,
)
from pedca_sim.placement import GridSites, UniformDisk
from pedca_sim.scenarios import intel_1144_config, intel_num_vo
from pedca_sim.topology import TGaxEnterprise
from pedca_sim.traffic import TrafficGenerator

P0 = PolicySpec("P0", DefaultPolicy)


# ======================================================================
# 도구 — 시뮬레이터 전체 상태의 깊은 값 직렬화 (test_harness_adversarial.py와 같은 방식)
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


def _sim_state(sim, *, with_config: bool = True) -> dict:
    """STA 전부(EDCAF·큐 내용·성공/폐기 리스트·TXOP·P-EDCA·NAV·뷰), 채널, 트래픽 생성기(대기
    도착·평행이동량·원점·다운링크 목적지), 처리 순서, RNG 스트림 전부. `with_config=False`면 BSS·Sim
    설정을 빼고 본다 — 설정에 든 활성 구간 자체가 다른 두 실행(구간 None vs 전부 덮는 구간)의 궤적을
    비교할 때. STA가 들고 있는 `bss`도 같은 이유로 뺀다."""
    skip = ("cfg", "streams", "trace") + (() if with_config else ("bss",))
    state = {
        "clock": sim.clock,
        "stations": [_ser({k: v for k, v in vars(s).items() if k not in skip})
                     for s in sim.stations],
        "order": [s.id for s in sim._order],
        "channel": _ser(sim.channel),
        # 파생 캐시(`TrafficGenerator.CACHE_ATTRS` — 미세 최적화)는 상태가 아니라 뺀다: 내용이 실행 경로·객체 id에 따라 다르다.
        "traffic": _ser({k: v for k, v in vars(sim.traffic).items()
                         if k not in ("streams", "_origins") + TrafficGenerator.CACHE_ATTRS}),
        "streams": _ser(sim.streams),
    }
    if with_config:
        state["bss"] = _ser(sim.bss)
        state["cfg"] = _ser(sim.cfg)
        state["origins"] = _ser(sim.traffic._origins)
    return state


def _frames(sta, ac: str) -> list:
    e = sta.edcafs[ac]
    return list(e.queue) + e.tx_success + e.tx_dropped + e.tx_lifetime_dropped


def _enqueues(sta, ac: str) -> list[int]:
    return sorted(f.enqueue_time for f in _frames(sta, ac))


def _sta(sim, sta_id):
    return next(s for s in sim.stations if s.id == sta_id)


def _vo(msdu: int = 400) -> UniformPeriodFlow:
    return UniformPeriodFlow(ac="VO", period_min_us=2_000, period_max_us=4_000, msdu_bytes=msdu)


# ======================================================================
# 설정 — 트래픽 경로를 전부 지나는 작은 설정들
# ======================================================================
def _legacy_two_bss(**w):
    """legacy AC_VO 경로(플로우 없음) + BE full buffer, 2 BSS (노드 id 1..4, 101..103)."""
    return SimConfig(sim_time=120_000, seed=21, bss=[
        BssConfig(num_sta=4, num_vo=2, num_pedca=1, activity_windows=w.get("w0")),
        BssConfig(num_sta=3, num_vo=1, num_pedca=1, activity_windows=w.get("w1")),
    ])


def _cbr_dither(**w):
    """CbrFlow(디더 on, start_offset) 전원 + BE full buffer — 난수 없는 격자의 평행이동."""
    cbr = CbrFlow(ac="VO", period_us=3_000, msdu_bytes=400, start_offset_us=700, dither=True)
    return SimConfig(sim_time=120_000, seed=22, bss=[BssConfig(
        num_sta=5, num_vo=3, num_pedca=2, flows=(cbr,),
        traffic=TrafficConfig(full_buffer_acs=("BE",), full_buffer_with_flows=True),
        activity_windows=w.get("w0"))])


def _precise_dl(**w):
    """precise 2 BSS 격자 — BSS 0: VO 플로우 + 다운링크 플로우 + 다운링크 full buffer(비-VO),
    BSS 1: legacy AC_VO. 활성 구간은 BSS마다 따로."""
    return SimConfig(
        sim_time=w.get("sim_time", 90_000), seed=11, phy_model=PhyModel.PRECISE,
        bss=[
            BssConfig(num_sta=4, num_vo=2, num_pedca=1, vo_flows=(_vo(),),
                      downlink_vo_flows=(_vo(600),),
                      traffic=TrafficConfig(full_buffer_acs=("BE",), full_buffer_with_flows=True,
                                            full_buffer_on_vo_stas=False,
                                            downlink_full_buffer_acs=("BE",)),
                      placement=UniformDisk(cell_radius_m=5.0), activity_windows=w.get("w0")),
            BssConfig(num_sta=3, num_vo=1, num_pedca=1, placement=UniformDisk(cell_radius_m=5.0),
                      activity_windows=w.get("w1")),
        ],
        topology=TopologyConfig(site_layout=GridSites(columns=2, spacing_m=20.0),
                                path_loss=TGaxEnterprise()),
    )


# ======================================================================
# 1. 게이트 경로 투명성 — 트래픽 경로 전부, 전체 상태
# ======================================================================
@pytest.mark.parametrize(
    "build,windows",
    [
        (_legacy_two_bss, {"w1": {2: [(0, 120_000)]}}),            # 둘째 BSS의 legacy VO STA
        (_legacy_two_bss, {"w0": {3: [(0, 10**9)]}}),             # 끝이 sim_time을 한참 넘는다
        (_cbr_dither, {"w0": {2: [(0, 120_000)]}}),               # CBR 디더(첫 추첨 분기)
        (_precise_dl, {"w0": {1: [(0, 90_000)], 3: [(0, 95_000)]}}),  # 다운링크 목적지 둘
    ],
    ids=["legacy-bss1", "legacy-beyond-end", "cbr-dither", "precise-downlink"],
)
def test_a_window_covering_the_run_is_invisible_in_the_full_state(build, windows):
    """t=0에서 시작해 실행 끝을 덮는 구간 = 구간 없음 — 게이트가 만들어지고(대상 목록·다운링크
    목적지를 segment마다 다시 정하고, t=0 재시작을 부르고) 그래도 상태가 한 톨도 다르지 않다."""
    plain = Simulator(build())
    plain.run()
    gated = Simulator(build(**windows))
    assert gated._activity is not None
    gated.run()
    assert _sim_state(gated, with_config=False) == _sim_state(plain, with_config=False)


# ======================================================================
# 2. 청킹 불변 — segment·창·임의 분할이 섞여도
# ======================================================================
#: 홀수 경계, 1틱 구간, t=0 시작, sim_time 끝, 맞닿음(병합), sim_time 뒤 시작, 거의 전 구간.
_W0 = {1: [(12_345, 47_891), (60_001, 90_000)], 3: [(0, 1)],
       4: [(33_333, 33_334), (70_000, 200_000)]}
_W1 = {1: [(0, 25_000), (25_000, 40_000)], 2: [(90_000, 95_000)], 3: [(5, 89_999)]}


@pytest.fixture(scope="module")
def precise_reference():
    sim = Simulator(_precise_dl(w0=_W0, w1=_W1))
    sim.run()
    return _sim_state(sim)


@pytest.mark.parametrize("trial", [0, 1])
def test_random_chunking_equals_one_run_on_a_precise_two_bss_grid(trial, precise_reference):
    rng = random.Random(trial)
    edges = sorted({t for w in (_W0, _W1) for spans in w.values() for s in spans for t in s})
    points = set(rng.sample(range(1, 90_000), 20))
    for e in edges:
        points |= {e - 1, e, e + 1}
    sim = Simulator(_precise_dl(w0=_W0, w1=_W1))
    for p in sorted(p for p in points if 0 < p < 90_000) + [90_000, 90_000]:
        sim.run_until(p)  # 같은 deadline 두 번(무진행 호출)도 섞는다
    assert _sim_state(sim) == precise_reference


@pytest.mark.parametrize("window_us", [7_000, 33_333])
def test_env_windows_misaligned_with_the_edges_equal_a_plain_run(window_us, precise_reference):
    """env 창(= run_until 청킹)이 구간 경계와 어긋나도 P0 궤적 == `run()` (마지막 창은 잘린다)."""
    env = PedcaEnv(_precise_dl(w0=_W0, w1=_W1), window_us=window_us)
    env.reset(11)
    while env.sim.clock < env.sim.cfg.sim_time:
        env.step({})
    state = _sim_state(env.sim)
    # env.reset이 BssConfig를 `replace`로 떠서 설정 객체는 다르지만 값은 같다 — 전부 비교한다.
    assert state == precise_reference


# ======================================================================
# 3. 의미
# ======================================================================
def test_downlink_streams_draw_nothing_while_the_destination_rests():
    """AP → STA 1 다운링크 플로우의 스트림(`traffic_dl(1)`)도 STA 1이 쉬는 동안 소비 0이고,
    다시 켜지면 이어서 새 출발한다 — 두 번째 구간 첫 도착 = b + 다음 위상 추첨."""
    a, b, end = 30_000, 80_000, 120_000
    sim = Simulator(_precise_dl(w0={1: [(0, a), (b, end)]}, sim_time=end))
    sim.run_until(a + 1)
    dl = sim.streams.traffic_dl(1)
    state = dl.getstate()
    sim.run_until(b)
    assert dl.getstate() == state
    probe = random.Random()
    probe.setstate(state)
    expected_first = b + probe.randint(0, 4_000 - 1)  # UniformPeriodFlow.sta_offset (디더)
    sim.run_until(end)
    times = sorted(f.enqueue_time for f in _frames(sim.stations[0], "VO") if f.rx == 1)
    assert not [t for t in times if a <= t < b]
    assert min(t for t in times if t >= b) == expected_first


def test_the_ap_never_refills_a_resting_destination():
    """AP 다운링크 full buffer의 RA = 쉬는 STA인 프레임은 그 STA의 구간 안에서만 만들어진다
    (구간 둘, 사이에 쉼). 큐에 남아 있던 것은 구간 밖에서도 나갈 수 있다(자연 배출)."""
    spans = [(10_000, 30_000), (60_000, 75_000)]
    sim = Simulator(_precise_dl(w0={3: spans, 4: [(0, 5_000)]}))
    sim.run()
    ap = sim.stations[0]
    for rx, sp in ((3, spans), (4, [(0, 5_000)])):
        made = [f.enqueue_time for f in _frames(ap, "BE") if f.rx == rx]
        assert made and all(any(s <= t < e for s, e in sp) for t in made), (rx, made)
        up = _enqueues(_sta(sim, rx), "BE")
        assert up and all(any(s <= t < e for s, e in sp) for t in up), (rx, up)


def test_a_one_tick_window_admits_exactly_its_tick():
    """구간 `[t, t+1)`: BE full buffer는 그 틱에 1개(큐가 비어 있으므로), AP의 그 RA도 그 틱에 1개.
    VO 플로우는 첫 도착이 t + 위상 ≥ t+1이 될 수 있어 0개일 수 있다 — 위상이 0이 아니면 0개."""
    t = 41_111
    sim = Simulator(_precise_dl(w0={3: [(t, t + 1)]}))
    sim.run()
    assert _enqueues(_sta(sim, 3), "BE") == [t]
    assert [f.enqueue_time for f in _frames(sim.stations[0], "BE") if f.rx == 3] == [t]


def test_legacy_vo_second_window_is_a_fresh_start_from_the_continuing_stream():
    """legacy AC_VO(플로우 없음)의 두 번째 구간: 첫 도착 = b + U[0, vo_arrival_max] (이어지는
    스트림의 다음 추첨). legacy는 첫 추첨 틱에 enqueue하지 않으므로 그 값이 0이면 b+1이다."""
    a, b = 40_000, 70_000
    sim = Simulator(_legacy_two_bss(w0={2: [(0, a), (b, 120_000)]}))
    sim.run_until(a)
    probe = random.Random()
    probe.setstate(sim.streams.traffic(2).getstate())
    first = b + probe.randint(0, sim.bss[0].traffic.vo_arrival_max)
    sim.run_until(120_000)
    times = _enqueues(_sta(sim, 2), "VO")
    assert not [x for x in times if a <= x < b]
    assert min(x for x in times if x >= b) == max(first, b + 1)


def _vo_arrivals_by_sta(sim) -> dict[int, list[int]]:
    return {s.id: _enqueues(s, "VO") for s in sim.stations if not s.is_ap}


def test_the_harness_pairs_policies_on_identical_vo_arrivals():
    """CRN: 같은 seed·같은 구간에서 정책만 다른 두 에피소드의 VO 도착이 STA마다 같다(궤적은 다르다)."""
    sc = s2_intel(((4, 200_000), (8, 200_000), (4, 200_000)), window_us=100_000, name="crn")
    got = {}

    def grab(tag):
        def inspect(env, policy):
            got[tag] = (_vo_arrivals_by_sta(env.sim), result_fingerprint(env.sim.collect()))
        return inspect

    p1 = PolicySpec("P1", functools.partial(FixedParamsPolicy, ParamAction(
        pedca={"psrc_threshold": 4}, edca={"aifsn": {"VO": 3}})))
    run_episode(sc, P0, 5, inspect=grab("p0"))
    ep1 = run_episode(sc, p1, 5, inspect=grab("p1"))
    assert ep1.kpi["actions_applied"] == 1 and ep1.kpi["rejections"] == 0
    assert got["p0"][1] != got["p1"][1]  # 정책이 궤적을 바꿨다 (대조)
    assert got["p0"][0] == got["p1"][0]
    assert got["p0"][0][2] and got["p0"][0][1]  # VO 2(쉬다 켜짐)·VO 1(항상 활성) 모두 표본이 있다


def test_s2_vo_arrivals_pair_with_the_static_s1_runs():
    """DESIGN-traffic §11.3 (b) · GUIDE §7: 같은 seed에서 S2의 VO 1·2 도착 = S1-n16(= S1-n8) 도착,
    VO 3·4의 [p2) 도착 = S1-n16의 같은 STA의 [0, p2 길이) 도착을 p2 시작만큼 민 것."""
    d = 200_000
    s2 = Simulator(s2_intel(((8, d), (16, d), (8, d)), window_us=100_000).build(4))
    s2.run()
    s1_16 = Simulator(intel_1144_config(16, 160, pedca=True, seed=4, sim_time_us=3 * d))
    s1_16.run()
    s1_8 = Simulator(intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=3 * d))
    s1_8.run()
    a2, a16, a8 = (_vo_arrivals_by_sta(s) for s in (s2, s1_16, s1_8))
    for sid in (1, 2):
        assert a2[sid] and a2[sid] == a16[sid] == a8[sid]
    for sid in (3, 4):
        assert a2[sid] and a2[sid] == [t + d for t in a16[sid] if t < d]


# ======================================================================
# 4. 설정 — 병합·멱등, 그리고 생성 뒤 대입 (결함)
# ======================================================================
def test_overlapping_nested_and_duplicate_windows_run_like_their_union():
    """의미 = 합집합: 겹침·중첩·중복·역순 목록을 생성 시에 주면 병합한 한 구간과 같은 실행이다
    (중간 시작 150k·160k에서 재시작하지 않는다)."""
    raw = {2: [(150_000, 250_000), (100_000, 200_000), (160_000, 170_000), (100_000, 200_000)]}
    merged = {2: [(100_000, 250_000)]}
    assert normalize_activity_windows(raw, 8) == {2: ((100_000, 250_000),)}

    def state(windows):
        sim = Simulator(intel_1144_config(8, 160, pedca=True, seed=6, sim_time_us=300_000,
                                          activity_windows=windows))
        sim.run()
        return _sim_state(sim)

    assert state(raw) == state(merged)


def test_normalized_windows_survive_replace_and_simconfig_revalidation():
    b = BssConfig(num_sta=4, num_vo=2, num_pedca=1,
                  activity_windows={4: [(5, 9), (0, 5)], 1: [(3, 4)]})
    norm = {1: ((3, 4),), 4: ((0, 9),)}
    assert b.activity_windows == norm
    assert dataclasses.replace(b).activity_windows == norm
    cfg = SimConfig(sim_time=10, bss=[b, dataclasses.replace(b)])
    assert [x.activity_windows for x in cfg.bss] == [norm, norm]
    assert cfg.bss[1].activity_of(104) == ((0, 9),) and cfg.bss[1].activity_of(4) is None


def _raw_overlap_build(seed):
    """생성 **뒤에** 정규화하지 않은 구간을 대입한다 — 이 저장소에서 흔한 사용법이다
    (`cfg.pedca = paper_compat_pedca()`, 테스트의 `bss.activity_windows = ...`)."""
    cfg = intel_1144_config(8, 160, pedca=True, seed=seed, sim_time_us=300_000)
    cfg.bss[0].activity_windows = {2: [(0, 200_000), (100_000, 300_000)]}
    return cfg


def test_windows_assigned_after_construction_keep_p0_equal_to_a_plain_run():
    sc = ScenarioSpec("raw-overlap", _raw_overlap_build, 100_000,
                      (PhaseSpec("all", 0, 300_000),))
    ep = run_episode(sc, P0, 3)
    assert ep.fingerprint == result_fingerprint(Simulator(_raw_overlap_build(3)).run())


@pytest.mark.parametrize("bad", [{2: [(200_000, 100_000)]}, {0: [(0, 5)]}, {2: [(1e5, 2e5)]}],
                         ids=["reversed", "ap-key", "float"])
def test_invalid_windows_assigned_after_construction_are_rejected(bad):
    cfg = intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=10_000)
    cfg.bss[0].activity_windows = bad
    with pytest.raises(ValueError):
        Simulator(cfg)


def test_a_window_starting_at_or_after_sim_time_never_activates():
    """경계 = sim_time(또는 그 뒤)인 구간은 받는다(BSS는 실행 길이를 모른다) — 그 STA는 실행 내내
    조용하고 트래픽 스트림도 만들어지지 않는다. 오타(60 s ↔ 6 s)는 `config_summary`로만 보인다."""
    cfg = intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=100_000,
                            activity_windows={2: [(100_000, 200_000)], 7: [(100_000, 100_001)]})
    sim = Simulator(cfg)
    sim.run()
    assert ("traffic", (2,)) not in sim.streams._streams
    assert not _frames(_sta(sim, 2), "VO") and not _frames(_sta(sim, 7), "BE")
    assert sim.config_summary()["activity_windows"][0][2] == [[100_000, 200_000]]


# ======================================================================
# 5. env D4 — 무작위 혼합 행동의 성질
# ======================================================================
_CW = (1, 3, 7, 15, 31, 63, 127, 255, 511, 1023)


def _views(sim) -> list:
    """STA마다 (뷰 객체 id, 뷰의 값, EDCAF 캐시) + BSS 설정 — 거부 전후 비교용."""
    out = []
    for s in sim.stations:
        e = s.edca_params
        out.append((
            s.id, id(e), id(s.pedca_params),
            {k: dict(getattr(e, k)) for k in ("aifsn", "cwmin", "cwmax", "txop_limit",
                                              "msdu_lifetime_us")},
            dict(vars(s.pedca_params)),
            {ac: (f.aifsn, f.cwmin, f.cwmax, f.cw) for ac, f in s.edcafs.items()},
            s.pedca_enabled,
        ))
    for b in sim.bss:
        out.append((b.bss_id, id(b.edca), id(b.pedca), dict(b.edca.cwmin), dict(b.edca.cwmax),
                    dict(vars(b.pedca))))
    return out


def _random_param(rng, ac: str) -> ParamAction:
    """한 AC의 CWmin/CWmax(둘 중 하나 또는 둘 다) + 가끔 AIFSN — 같은 AC를 BSS·STA가 함께 건드리게
    해서 "따로는 합법, 합치면 CWmin > CWmax"(D4)가 자주 나오도록 한다."""
    edca: dict = {name: {ac: rng.choice(_CW)}
                  for name in rng.sample(("cwmin", "cwmax"), rng.randint(1, 2))}
    if rng.random() < 0.3:
        edca["aifsn"] = {rng.choice(AC_LIST): rng.randint(2, 7)}
    return ParamAction(edca=edca)


@pytest.mark.parametrize(
    "build",
    [lambda: intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=400_000),
     lambda: SimConfig(sim_time=400_000, seed=1)],
    ids=["1144-ap_edca", "shorthand-shared-objects"],
)
def test_random_mixed_actions_never_leave_an_unencodable_view(build):
    """strict env에 BSS+STA 혼합 행동을 150번 준다 — 명시형(AP는 `ap_edca` 자기 뷰)과 축약형(BSS
    설정이 SimConfig와 공유 → copy-on-write, AP도 BSS 뷰). 세 번에 한 번 env를 새로 시작해 **모든
    STA가 BSS 뷰를 보는 상태**(D4가 사는 곳)와 STA 사본이 쌓인 상태를 섞는다. 받아들였으면 **모든**
    STA·AP 뷰가 CWmin ≤ CWmax, 거부했으면 상태가 거부 전과 같다. D4를 되돌린 사본에서는 실패한다
    (검증 때 결함 주입으로 확인)."""
    rng = random.Random(2026)
    env = PedcaEnv(build(), window_us=1_000, enforce_standard_actions=True)
    accepted = rejected = 0
    for trial in range(150):
        if trial % 3 == 0:
            env.reset()
        ids = [s.id for s in env.sim.stations]
        ac = rng.choice(("VO", "BE"))
        action = {"bss": {0: _random_param(rng, ac)} if rng.random() < 0.8 else {},
                  "sta": {sid: _random_param(rng, ac)
                          for sid in rng.sample(ids, rng.randint(1, 3))}}
        before = (_views(env.sim), env.sim.clock)
        try:
            env.step(action)
        except ValueError:
            rejected += 1
            assert (_views(env.sim), env.sim.clock) == before
            continue
        accepted += 1
        for s in env.sim.stations:
            e = s.edca_params
            bad = [x for x in AC_LIST if e.cwmin[x] > e.cwmax[x]]
            assert not bad, (s.id, action, bad)
    assert accepted > 20 and rejected > 20  # 양쪽 갈래가 실제로 돌았다


def test_two_bss_sharing_one_edca_object_are_judged_by_reach():
    """EdcaConfig 객체 하나로 만든 두 BSS(`PedcaEnv.reset`이 BSS마다 떼어 낸다): BSS 0 행동은 BSS 0에만
    닿으므로 BSS 1 STA는 자기 뷰로 판정(통과), BSS 1 행동이면 BSS 1 STA는 그 뒤의 뷰로 판정(거부)."""
    shared = EdcaConfig()

    def env():
        e = PedcaEnv(SimConfig(sim_time=100_000, seed=1, bss=[
            BssConfig(num_sta=3, num_vo=2, num_pedca=1, edca=shared),
            BssConfig(num_sta=3, num_vo=2, num_pedca=1, edca=shared)]),
            window_us=10_000, enforce_standard_actions=True)
        e.reset()
        return e

    cut = ParamAction(edca={"cwmax": {"VO": 3}})
    raise_min = ParamAction(edca={"cwmin": {"VO": 7}})
    ok = env()
    ok.step({"bss": {0: cut}, "sta": {101: raise_min}})
    s101 = _sta(ok.sim, 101)
    assert (s101.edca_params.cwmin["VO"], s101.edca_params.cwmax["VO"]) == (7, 7)
    assert ok.sim.bss[0].edca.cwmax["VO"] == 3 and ok.sim.bss[1].edca.cwmax["VO"] == 7
    bad = env()
    before = _views(bad.sim)
    with pytest.raises(ValueError, match="CWmin\\[VO\\]=7 > CWmax\\[VO\\]=3"):
        bad.step({"bss": {1: cut}, "sta": {101: raise_min}})
    assert _views(bad.sim) == before


def test_new_bounds_and_a_bss_part_in_the_same_step_judge_the_post_bss_view():
    """⑤ 경계 교체 + ④ BSS + STA 한 step: 새 경계(인코딩 요구)로, BSS 적용 뒤 뷰 위에서 판정 —
    비 strict env에서도 STA 부분은 경계층이 거부하고, 경계 교체까지 아무것도 적용되지 않는다."""
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=100_000),
                   window_us=10_000)
    env.reset()
    before = (_views(env.sim), env.sta_action_bounds)
    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({"bounds": ActionBounds(standard_encoding=True),
                  "bss": {0: ParamAction(edca={"cwmax": {"VO": 3}})},
                  "sta": {1: ParamAction(edca={"cwmin": {"VO": 7}})}})
    assert (_views(env.sim), env.sta_action_bounds) == before


# ======================================================================
# 6. env D5
# ======================================================================
def test_num_active_sta_maps_the_windows_of_the_second_bss():
    """둘째 BSS(노드 id 101..103)의 구간이 그 노드에 걸린다 — local index ↔ 노드 id 변환."""
    env = PedcaEnv(_legacy_two_bss(w1={1: [(30_000, 60_000)], 3: ()}), window_us=30_000)
    obs = [env.reset()] + [env.step({}).observation for _ in range(3)]
    # 창 [0,30k): 101·103 쉼 / [30k,60k): 103만 쉼 / 그 뒤: 101·103 쉼. BSS 0은 늘 4대 활성.
    assert [o.num_active_sta for o in obs] == [5, 6, 5, 5]
    assert {o.num_sta for o in obs} == {7} and {o.num_pedca for o in obs} == {2}


def test_num_pedca_follows_a_bss_scoped_membership_action_in_two_bss():
    env = PedcaEnv(_legacy_two_bss(), window_us=20_000)
    assert env.reset().num_pedca == 2
    assert env.step({1: ParamAction(pedca_enabled=False)}).observation.num_pedca == 1
    # BSS 1의 P-EDCA가 꺼진(`pedca.enabled=False`) 설정에서는 멤버십 액션으로도 켜지지 않는다
    off = SimConfig(sim_time=60_000, seed=1, bss=[
        BssConfig(num_sta=3, num_vo=2, num_pedca=1),
        BssConfig(num_sta=3, num_vo=2, num_pedca=0, pedca=PedcaConfig(enabled=False))])
    env2 = PedcaEnv(off, window_us=20_000)
    assert env2.reset().num_pedca == 1
    assert env2.step({"sta": {101: ParamAction(pedca_enabled=True)}}).observation.num_pedca == 1


def test_num_active_sta_on_a_short_last_window():
    """sim_time이 창의 배수가 아니면 마지막 창이 잘린다 — 그 짧은 창 `[90k, 100k)`의 겹침으로 센다."""
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=100_000,
                                     activity_windows={1: [(95_000, 200_000)],
                                                       2: [(0, 90_000)]}),
                   window_us=30_000)
    env.reset()
    last = None
    while env.sim.clock < env.sim.cfg.sim_time:
        last = env.step({}).observation
    assert last.time_us == 100_000 and last.num_active_sta == 3  # 1 활성, 2 쉼, 3·4 구간 없음


# ======================================================================
# 7. 하네스 — 창 모집단·S2 구성
# ======================================================================
def test_the_window_population_is_the_first_declared_covering_phase():
    """겹치는 구간(허용된다): 창 KPI 모집단 = 선언 순서상 첫 구간 — 구간 KPI는 각자의 모집단."""
    sc = ScenarioSpec(
        "overlap", lambda seed: intel_1144_config(8, 160, pedca=True, seed=seed,
                                                  sim_time_us=200_000),
        100_000, (PhaseSpec("only-1", 0, 200_000, kpi_sta_ids=(1,)),
                  PhaseSpec("all", 0, 200_000)))
    ep = run_episode(sc, P0, 2)
    assert {r["window_kpi"]["worst_vo_sta"] for r in ep.decisions} == {1}
    assert ep.phase_kpi["only-1"]["worst_vo_sta"] == 1
    assert ep.phase_kpi["all"]["vo_samples"] > ep.phase_kpi["only-1"]["vo_samples"]


def test_s2_without_warmup_has_finite_window_kpis_everywhere():
    """warm-up 0이면 창 0도 첫 구간에 덮여 모집단 = 활성 VO — null 창 KPI가 없다.
    (warm-up 1창이면 창 0만 VO 전원 모집단이라 null — DESIGN-harness §16에 적힌 그대로.)"""
    sc = s2_intel(((4, 200_000), (8, 200_000)), window_us=100_000, warmup_windows=0, name="wu0")
    ep = run_episode(sc, P0, 3)
    assert all(r["window_kpi"]["worst_vo_p95_us"] is not None for r in ep.decisions)
    assert ep.phases[0]["start_us"] == 0


@pytest.mark.parametrize("plan", [(16, 8, 16), (4, 12, 8, 16, 5), (9, 13)])
def test_every_s2_phase_has_the_s1_composition(plan):
    """표의 어떤 STA 수 조합이든: 구간 활성 VO 수 = `intel_num_vo(n)`, BE 수 = n − 그 값, 작은 구간의
    집합 ⊂ 큰 구간의 집합, BE id는 최대 설정의 첫 BE부터 — 그리고 게이트가 정한 대상이 그 집합이다."""
    d = 100_000
    phases = tuple((n, d) for n in plan)
    sc = s2_intel(phases, window_us=d, warmup_windows=0, name="comp")
    sim = Simulator(sc.build(1))
    n_max, v_max = max(plan), intel_num_vo(max(plan))
    for p in s2_phase_plan(phases):
        v = intel_num_vo(p.num_sta)
        assert p.vo_ids == tuple(range(1, v + 1))
        assert p.be_ids == tuple(range(v_max + 1, v_max + 1 + p.num_sta - v))
        assert max(p.active_ids) <= n_max
        targets, stop = sim._activity.segment(p.start_us, sim.cfg.sim_time) \
            if sim._activity is not None else (sim.non_ap_stations, sim.cfg.sim_time)
        assert {s.id for s in targets if not s.is_ap} == set(p.active_ids)
    for small, big in zip(sorted(s2_phase_plan(phases), key=lambda p: p.num_sta),
                          sorted(s2_phase_plan(phases), key=lambda p: p.num_sta)[1:]):
        assert set(small.active_ids) <= set(big.active_ids)


def test_the_gui_round_trip_does_not_silently_drop_activity_windows():
    from pedca_gui.scenario import SpecError, build_config, spec_from_config

    cfg = s2_intel(((8, 2_000_000), (16, 2_000_000)), window_us=1_000_000).build(1)
    try:
        back = build_config(spec_from_config(cfg))
    except SpecError:
        return  # 거부 = 계약 준수
    assert back.bss[0].activity_windows == cfg.bss[0].activity_windows
