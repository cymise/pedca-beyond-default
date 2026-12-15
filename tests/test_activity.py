"""작업 2 (2026-10-15) — 트래픽 활성 구간 · S2 빌더 · env 결함 D4/D5.

고정하는 것 일곱 묶음.

  1. **지문 (가장 중요)**: 활성 구간 None(기본)과 env 변경이 기본 설정의 결과를 한 톨도 바꾸지
     않는다. 작업 2 **전** 코드(HEAD `8539fcb`, `git archive`로 뜬 사본)로 계산한 골든
     다이제스트 — per-STA 결과 전부(`StaStats` asdict) + **전 RNG 스트림의 최종 상태**(소비량까지)
     + 매체 합계 — 와 비트 동일. 설정은 9.21 본실험 기계장치 커밋의 6설정(`SimConfig()` ·
     `paper_compat_pedca()` · 0932 검증 · 2 BSS ideal · AGILE HIGH/LOW · precise 4 BSS 격자)
     + 1144r1 프리셋 둘(S2의 바탕) + 다운링크 플로우 경로. env는 enum 경로(AGILE-Q 재현)의
     관측(작업 2가 바꾸는 STA 수 세 필드 제외)·행동·보상·최종 상태까지.
     구간이 있어도 전원을 덮는 구간이면 구간 None과 같다(게이트 경로의 투명성).
  2. 설정: 정규화(정렬·겹침/맞닿음 병합·빈 dict → None), 검사, `activity_of`, `config_summary`.
  3. 게이팅 의미: 구간 밖 도착 0건, 구간 시작 = **새 출발**(도착 격자의 평행이동 — 플로우·CBR·
     legacy·다운링크), 비활성 동안 난수를 뽑지 않음, full buffer·다운링크 정지, 큐 자연 배출,
     청킹 불변, 두 번째 구간의 첫 도착 시각.
  4. S2 빌더: 활성 집합(VO {1,2} ∪ BE {5..10}), 구간·kpi_sta_ids·warm-up, 창 경계, 같은 STA
     수의 S1과 같은 구성, 이름, 인자 검사, pickle.
  5. 하네스: S2 P0 = `Simulator.run()`, 구간 KPI 유한, 창 KPI 모집단 = 덮는 구간의 것,
     `check_config`의 seed 검사, 스모크 스크립트(warm-up + 구간 요약).
  6. Observation D5: `num_sta`/`num_pedca`/`num_active_sta`(명시형·축약형·다중 BSS·멤버십 액션).
  7. env D4: BSS+STA 합성 표준 밖 거부(전부-또는-무, 양방향), 닿지 않는 BSS 행동(STA 사본·
     AP `ap_edca`), 비 strict, 경계층.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import importlib.util
import io
import json
import pickle
import warnings
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from pedca_sim import (
    BssConfig,
    CbrFlow,
    SimConfig,
    Simulator,
    UniformPeriodFlow,
    paper_compat_pedca,
)
from pedca_sim.config import apply_paper_timing
from pedca_sim.agent import (
    Action,
    ActionBounds,
    Observation,
    ParamAction,
    PedcaEnv,
    StaticPolicy,
    TabularQPolicy,
)
from pedca_sim.agent.env import STANDARD_SAFE_ACTIONS
from pedca_sim.agent.policies import run_episode as agent_run_episode
from pedca_sim.config import (
    AgileMode,
    EdcaConfig,
    PedcaConfig,
    PhyModel,
    TopologyConfig,
    TrafficConfig,
    normalize_activity_windows,
    spans_active_at,
    spans_overlap,
)
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    observation_from_log,
    result_fingerprint,
    run_episode,
    run_matrix,
    s1_intel,
    s2_activity_windows,
    s2_intel,
    s2_phase_plan,
)
from pedca_sim.placement import GridSites, UniformDisk
from pedca_sim.scenarios import intel_1144_config, intel_num_vo, tgbn_0932_config
from pedca_sim.topology import TGaxEnterprise
from pedca_sim.traffic import TrafficGenerator

P0 = PolicySpec("P0", DefaultPolicy)


# ======================================================================
# 1. 지문 — 작업 2 전 코드의 골든 다이제스트와 비트 동일
# ======================================================================
def _sha(payload) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=repr).encode()
    ).hexdigest()


def _sim_payload(sim, res) -> list:
    """per-STA 결과 전부(`asdict`) + 전 RNG 스트림 최종 상태(소비량까지) + 매체 합계."""
    per_sta = [asdict(s) for s in res.sta_stats]
    streams = sorted(
        (str(key), rng.getstate()) for key, rng in sim.streams._streams.items()
    )
    return [per_sta, streams, res.total_transmissions, res.medium_collisions, sim.clock]


def _sim_fingerprint(cfg: SimConfig) -> str:
    sim = Simulator(cfg)
    res = sim.run()
    return _sha(_sim_payload(sim, res))


def _vo_flow(msdu: int = 400) -> UniformPeriodFlow:
    return UniformPeriodFlow(ac="VO", period_min_us=2_000, period_max_us=4_000,
                             msdu_bytes=msdu)


def _precise_grid() -> SimConfig:
    return SimConfig(
        sim_time=60_000, seed=1, phy_model=PhyModel.PRECISE,
        bss=[
            BssConfig(num_sta=3, num_vo=2, num_pedca=1, measured=(i == 0),
                      edca=EdcaConfig(), pedca=PedcaConfig(), traffic=TrafficConfig(),
                      placement=UniformDisk(cell_radius_m=5.0))
            for i in range(4)
        ],
        topology=TopologyConfig(site_layout=GridSites(columns=2, spacing_m=30.0),
                                path_loss=TGaxEnterprise()),
    )


def _downlink_flows(**bss_kw) -> SimConfig:
    """다운링크 플로우(목적지별) + 전원 목적지 full buffer — `_downlink_step`의 두 갈래."""
    return SimConfig(sim_time=150_000, seed=6, bss=[BssConfig(
        num_sta=4, num_vo=2, num_pedca=1,
        vo_flows=(_vo_flow(),),
        downlink_vo_flows=(_vo_flow(600),),
        traffic=TrafficConfig(full_buffer_acs=("BE",), full_buffer_with_flows=True,
                              full_buffer_on_vo_stas=True,
                              downlink_full_buffer_acs=("BE",)),
        **bss_kw,
    )])


#: 설정 이름 -> 만드는 함수. 골든 값을 뜬 스크립트와 **같은 정의**다(바꾸면 골든도 다시 뜰 것).
CONFIGS = {
    "default": lambda: SimConfig(sim_time=300_000, seed=3),
    "paper_compat": lambda: SimConfig(sim_time=300_000, seed=3, pedca=paper_compat_pedca()),
    "tgbn0932_A": lambda: tgbn_0932_config("A", 5_000_000.0, pedca=True, seed=1,
                                           sim_time_us=200_000),
    "two_bss": lambda: SimConfig(sim_time=200_000, seed=4, bss=[
        BssConfig(num_sta=4, num_vo=2, num_pedca=1),
        BssConfig(num_sta=4, num_vo=2, num_pedca=0, pedca=PedcaConfig(enabled=False)),
    ]),
    "agile_high": lambda: SimConfig(sim_time=300_000, seed=5, agile_mode=AgileMode.HIGH),
    "agile_low": lambda: SimConfig(sim_time=300_000, seed=5, agile_mode=AgileMode.LOW,
                                   strict_standard=False),
    "precise_grid4": _precise_grid,
    "intel16_160B": lambda: intel_1144_config(16, 160, pedca=True, seed=2,
                                              sim_time_us=250_000),
    "intel8_16kB_edca": lambda: intel_1144_config(8, 16_000, pedca=False, seed=1,
                                                  sim_time_us=200_000),
    "downlink_flows": _downlink_flows,
}

#: 작업 2 **전** 코드(HEAD 8539fcb, `git archive HEAD pedca_sim`의 사본)로 계산한 값 — **옛 타이밍**
#: (aSIFSTime 13 µs, HE SU 옛 PPDU 식 등)의 지문이다. 2026-11-23 표준 타이밍 정렬(결정 126, 127, 129, 130)
#: 뒤로는 재현 프리셋(`apply_paper_timing`, 0932는 그 위에 S 16·DS Duration 97)을 입힌 같은 설정이
#: 이 값을 그대로 내야 한다(`test_paper_timing_reproduces_the_pre_standard_fingerprint`).
LEGACY_GOLDEN_SIM = {
    "default": "8555177e05aec6c19e65c7d9a66c306ab909725f6d30a4e24db8af9d8d49f63f",
    "paper_compat": "dbc30208715a8d4b9d84a99477e3412404e803a69bdd25175f8cd13bd0c510b6",
    "tgbn0932_A": "fd99cf84aece8142d5b9e27c11ce86f9dd4089b3f86f67f244b5cbd442813b2d",
    "two_bss": "1b6b896bd4928e31507d328f6458fdcdeacaebf2ba4efe0681ffbc6d5513d762",
    "agile_high": "7f45550aca0a1ecdca6ee7e2d4ff60090b228ab14580b7233cea4a9d2a512d2c",
    "agile_low": "6213f0f64627a1f7e87c3629d3a3ba0bf8e7850153423aa6cc77bd12e8575332",
    "precise_grid4": "b9532fc2d0fecebb20bf0c51363e9e7b25df40e8bb1ce5f27302b43fedb7f697",
    "intel16_160B": "348257489d4195f470d4a3ea01179aea16cf7288eb802c827fcc590dc7fa427e",
    "intel8_16kB_edca": "184a7cbd81def621be037d9a6e583a0c8ff1d570d16703931978ce7b78aae7cc",
    "downlink_flows": "4e5d02fca0384f8aad0b34aa72ede117d878c637f9863c6337fc5da48942832e",
}

#: 표준 타이밍 기본(2026-11-23, 결정 126, 127, 129, 130)의 지문 — 기준 커밋 39eedb0 위의 표준 타이밍 커밋에서
#: 재생성했다(지문 변경, 커밋 본문 참조). 옛 값은 `LEGACY_GOLDEN_SIM`.
GOLDEN_SIM = {
    "default": "34274d7185679ca7df2fc1cece6efa63e559f814a3caa08b7b3df1f9a88721b7",
    "paper_compat": "97fdd3d6ebb15a88cdf37e56fcb661b7acd8e6f8c64b04b61da9d1a80d493d36",
    "tgbn0932_A": "521d72cf0607ef32cc875700de73d31de4449482e9e164313bbe88e92a2d48a0",
    "two_bss": "c50e47c324087e7d6691c113075409b91d044d2042bffe0857dc9c3e20272e17",
    "agile_high": "d99b1807dc4d92998f368232d776277b579bccf478f58de8753c8846572213e7",
    "agile_low": "23b11b6f364ec9bb8f14ce2366537ad4d435c8f6da8460c55c2b1d8d2da441d1",
    # 형식별 수신 시작 지연(non-HT 20 µs, 결정 127 D1·132)으로 precise 잠금 후보 시각이 바뀌어 재생성
    # (cd88a05f… → b7ea80ab…). ideal·simple 설정과 env 지문은 그 변경에 그대로였다.
    "precise_grid4": "b7ea80abb8904e8184dfbe9df90575d0c56abdd7205709fe3356f78ad42d4bf2",
    "intel16_160B": "44f2564e9024a1583364a622aee1c8e3a294da1c6139bb43cc896aa7a0cfc750",
    "intel8_16kB_edca": "9a51e929c64e709301a8002517e9a2d48e53acd982b1ad2705e421b2599f9897",
    "downlink_flows": "26815e585386667733b8bd21eb350c7a6efedb0cb04b829190bea8d49b5ad3c4",
}


def _paper_timed(name: str) -> SimConfig:
    """`CONFIGS[name]`에 재현 프리셋을 입힌 설정 — 2026-11-23 이전 코드와 같은 지문이 나와야 한다.

    0932 프리셋은 옛 코드에서 S 16(나머지 옛 타이밍)·DS-CTS Duration 97 µs였으므로 그대로 되돌린다.
    """
    cfg = apply_paper_timing(CONFIGS[name]())
    if name == "tgbn0932_A":
        cfg.timing = replace(cfg.timing, sifs_time=16)
        for b in cfg.bss:
            b.pedca.ds_duration = 97
    return cfg


#: 관측에서 작업 2가 **바꾸는** 필드 (D5 + 새 필드). 나머지는 비트 동일해야 한다.
#: `num_active_pedca`(결정 22 보강 6, 관측 특징 v2)도 같은 성격의 additive 필드라 뺀다 — 다이제스트 값은
#: 재생성하지 않았다(같은 값 그대로 통과). 활성 구간이 없는 이 네 설정에서는 매 창 `num_pedca`와 같다
#: (`tests/test_obs_features_v2.py`가 따로 확인).
OBS_CHANGED_FIELDS = ("num_sta", "num_pedca", "num_active_sta", "num_active_pedca")


def _obs_payload(obs) -> dict:
    d = obs.to_dict()
    for key in OBS_CHANGED_FIELDS:
        d.pop(key, None)
    return d


class _Cycle:
    """EDCA/HIGH를 번갈아 내는 enum 정책 (명시형 설정의 enum 경로)."""

    def __init__(self):
        self.k = 0

    def select(self, obs):
        self.k += 1
        return Action.HIGH if self.k % 2 else Action.EDCA


def _env_digest(name: str, paper_timed: bool = False) -> str:
    # 재현 프리셋(`apply_paper_timing`)을 env에 넣기 전에 입힌다 — 옛 타이밍 지문 확인용.
    timed = apply_paper_timing if paper_timed else (lambda cfg: cfg)
    if name == "agileq_tabular":
        env = PedcaEnv(timed(SimConfig(sim_time=800_000, seed=5, strict_standard=False)),
                       window_us=100_000)
        policy = TabularQPolicy(seed=0)
    elif name == "agileq_strict":
        env = PedcaEnv(timed(SimConfig(sim_time=600_000, seed=8)), window_us=100_000,
                       enforce_standard_actions=True)
        policy = TabularQPolicy(actions=STANDARD_SAFE_ACTIONS, seed=1)
    elif name == "intel4_enum_cycle":
        env = PedcaEnv(timed(intel_1144_config(4, 160, pedca=True, seed=3,
                                               sim_time_us=400_000)),
                       window_us=100_000)
        policy = _Cycle()
    elif name == "static_high_shorthand":
        env = PedcaEnv(timed(SimConfig(sim_time=400_000, seed=2)), window_us=50_000)
        policy = StaticPolicy("high")
    else:
        raise KeyError(name)
    observations = []
    original_select = policy.select

    def spy(obs):
        observations.append(_obs_payload(obs))
        return original_select(obs)

    policy.select = spy
    total, history = agent_run_episode(env, policy)
    observations.append(_obs_payload(env._observe()))  # 마지막 창의 관측(같은 경계)
    res = env.sim.collect()
    return _sha([total, history, observations, _sim_payload(env.sim, res)])


#: 옛 타이밍(재현 프리셋을 입힌 env 설정)의 지문 — 작업 2 전 코드의 값 그대로.
LEGACY_GOLDEN_ENV = {
    "agileq_tabular": "1f356c58316349b7ceed442c3371cb74ecbf510c6e5d922c7a418dff142839f8",
    "agileq_strict": "838a6f5ee0b42830707a58b48ad903f304ec3d6e75bc10733dd7856af67332e8",
    "intel4_enum_cycle": "3e1c7a77785a431cdfe3848a8013915368d7d34724fc75e53e8dac05103f134c",
    "static_high_shorthand": "0d3aff1d15add52405dddf7dff2d82d5ba9f65f14f414890d227510466b6dc7c",
}

#: 표준 타이밍 기본(2026-11-23)의 env 지문 — 재생성.
GOLDEN_ENV = {
    "agileq_tabular": "7f403f8fa752db559fdd67c75daaf006c4101faf3f518a66f4a04ddfd91db548",
    "agileq_strict": "8dedd1b3080451eafa27de98e78778f22936b07790614de463681c323ba6b7a4",
    "intel4_enum_cycle": "91c0e378c4094bf9fe43e8da0356399264ed9b08721eb5a3f8c2e986f25378b8",
    "static_high_shorthand": "d4ac74e02c336c0db8ecbf1ddcd2225c60c2f2a70e1ed078d8003a819b4b4a63",
}


@pytest.mark.parametrize("name", sorted(CONFIGS))
def test_default_configs_keep_their_pre_task2_fingerprint(name):
    """활성 구간 None = 기본 경로: per-STA 결과 + 전 RNG 스트림 최종 상태가 작업 2 전과 같다."""
    assert _sim_fingerprint(CONFIGS[name]()) == GOLDEN_SIM[name]


@pytest.mark.parametrize("name", sorted(GOLDEN_ENV))
def test_enum_env_path_keeps_its_pre_task2_fingerprint(name):
    """enum 경로(AGILE-Q 재현): 관측 벡터 3개를 포함한 관측(STA 수 세 필드 제외)·행동·보상·
    최종 시뮬레이터 상태가 골든과 같다 — D5·D4·num_active_sta는 enum 결과를 바꾸지 않는다."""
    assert _env_digest(name) == GOLDEN_ENV[name]


@pytest.mark.parametrize("name", sorted(CONFIGS))
def test_paper_timing_reproduces_the_pre_standard_fingerprint(name):
    """재현 프리셋(`apply_paper_timing`)을 입힌 설정은 2026-11-23 이전 코드의 지문 그대로다 —
    두 논문·옛 결과의 재현 경로(옛 타이밍·옛 PPDU 식·옛 응답 타임아웃·BA = Ack 길이)가 비트 단위로 남는다."""
    assert _sim_fingerprint(_paper_timed(name)) == LEGACY_GOLDEN_SIM[name]


@pytest.mark.parametrize("name", sorted(LEGACY_GOLDEN_ENV))
def test_paper_timing_reproduces_the_pre_standard_env_fingerprint(name):
    """env enum 경로도 재현 프리셋을 입히면 2026-11-23 이전 지문 그대로다."""
    assert _env_digest(name, paper_timed=True) == LEGACY_GOLDEN_ENV[name]


def test_standard_and_paper_timing_differ():
    """두 지문 묶음이 실제로 다르다 — 표준 타이밍이 기본 경로에 들어갔다."""
    for name in CONFIGS:
        assert GOLDEN_SIM[name] != LEGACY_GOLDEN_SIM[name], name


def test_the_golden_digest_is_not_vacuous():
    """다이제스트가 실제로 궤적을 본다 — seed 하나만 바꿔도 달라진다."""
    assert _sim_fingerprint(SimConfig(sim_time=300_000, seed=4)) != GOLDEN_SIM["default"]


def _all_windows(cfg: SimConfig, end: int) -> SimConfig:
    """BSS마다 non-AP STA 전원에 [0, end) 구간 — 게이트는 돌지만 아무도 쉬지 않는다."""
    for bss in cfg.bss:
        bss.activity_windows = normalize_activity_windows(
            {local: [(0, end)] for local in range(1, bss.num_sta + 1)}, bss.num_sta
        )
    return cfg


@pytest.mark.parametrize("name", ["intel16_160B", "downlink_flows", "two_bss"])
def test_windows_covering_the_whole_run_equal_no_windows(name):
    """게이트 경로가 투명하다: 전원을 덮는 구간(재시작은 t=0에서만 = 무연산)은 구간 None과 같다."""
    cfg = CONFIGS[name]()
    gated = _all_windows(CONFIGS[name](), cfg.sim_time)
    sim = Simulator(gated)
    assert sim._activity is not None  # 게이트가 실제로 만들어졌다
    res = sim.run()
    assert _sha(_sim_payload(sim, res)) == GOLDEN_SIM[name]


def test_no_gate_is_built_without_windows():
    assert Simulator(CONFIGS["intel16_160B"]())._activity is None
    assert Simulator(SimConfig(sim_time=10, bss=[BssConfig(activity_windows={})]))._activity is None


# ======================================================================
# 2. 설정 — 정규화·검사
# ======================================================================
def test_windows_are_normalized_sorted_and_merged():
    got = normalize_activity_windows(
        {3: [(500, 600), (0, 100), (100, 200), (150, 180), (400, 450)], 1: ()}, num_sta=4
    )
    assert got == {1: (), 3: ((0, 200), (400, 450), (500, 600))}
    assert list(got) == [1, 3]
    assert normalize_activity_windows(got, num_sta=4) == got  # 멱등
    assert normalize_activity_windows(None, 4) is None
    assert normalize_activity_windows({}, 4) is None


@pytest.mark.parametrize(
    "raw,pattern",
    [
        ({0: [(0, 1)]}, "local index"),         # AP
        ({5: [(0, 1)]}, "local index"),         # num_sta 밖
        ({True: [(0, 1)]}, "local index"),
        ({"1": [(0, 1)]}, "local index"),
        ({1: [(10, 10)]}, "start_us < end_us"),
        ({1: [(-1, 10)]}, "start_us < end_us"),
        ({1: [(0.0, 10)]}, "int"),
        ({1: [(0, True)]}, "int"),
        ({1: [(0, 1, 2)]}, "쌍"),
        ({1: "0-10"}, "시퀀스"),
        ([(1, [(0, 1)])], "dict"),
    ],
)
def test_bad_windows_are_rejected_at_construction(raw, pattern):
    with pytest.raises(ValueError, match=pattern):
        BssConfig(num_sta=4, num_vo=2, num_pedca=1, activity_windows=raw)


def test_activity_of_maps_node_ids_per_bss():
    cfg = SimConfig(sim_time=10, bss=[
        BssConfig(num_sta=3, num_vo=1, num_pedca=0, activity_windows={2: [(5, 9)]}),
        BssConfig(num_sta=3, num_vo=1, num_pedca=0, activity_windows={1: [(1, 2)]}),
    ])
    b0, b1 = cfg.bss
    assert (b0.activity_of(2), b0.activity_of(1), b0.activity_of(0)) == (((5, 9),), None, None)
    assert b1.activity_of(101) == ((1, 2),) and b1.activity_of(102) is None
    assert spans_active_at(((5, 9),), 5) and not spans_active_at(((5, 9),), 9)
    assert spans_overlap(((5, 9),), 8, 20) and not spans_overlap(((5, 9),), 9, 20)


def test_config_summary_reports_the_windows():
    off = Simulator(CONFIGS["intel16_160B"]()).config_summary()
    on = Simulator(s2_intel().build(1)).config_summary()
    assert off["activity_windows"] == [None]
    assert on["activity_windows"][0][3] == [[6_000_000, 12_000_000]]
    assert sorted(on["activity_windows"][0]) == [3, 4, 11, 12, 13, 14, 15, 16]


# ======================================================================
# 3. 게이팅 의미
# ======================================================================
def _frames(sta, ac: str) -> list:
    e = sta.edcafs[ac]
    return list(e.queue) + e.tx_success + e.tx_dropped + e.tx_lifetime_dropped


def _enqueues(sta, ac: str) -> list[int]:
    return sorted(f.enqueue_time for f in _frames(sta, ac))


def _sta(sim, sta_id):
    return next(s for s in sim.stations if s.id == sta_id)


T = 400_000
T_ON = 150_000


@pytest.fixture(scope="module")
def intel_pair():
    """같은 seed의 1144r1 8대 — 구간 없음 / STA 2(VO)·7(BE)가 [T_ON, T)만 활성."""
    plain = Simulator(intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=T))
    plain.run()
    gated = Simulator(intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=T,
                                        activity_windows={2: [(T_ON, T)], 7: [(T_ON, T)]}))
    gated.run()
    return plain, gated


def test_no_arrival_outside_the_window(intel_pair):
    _, gated = intel_pair
    vo, be = _enqueues(_sta(gated, 2), "VO"), _enqueues(_sta(gated, 7), "BE")
    assert vo and be
    assert all(T_ON <= t < T for t in vo + be)
    ap_to_7 = [f.enqueue_time for f in _frames(gated.stations[0], "BE") if f.rx == 7]
    assert ap_to_7 and min(ap_to_7) >= T_ON  # 그 STA행 다운링크도 구간을 따른다


def test_a_window_start_is_a_fresh_start_shifted_grid(intel_pair):
    """처음 켜지는 STA의 도착 = 늘 활성인 실행의 도착 + T_ON (트래픽 스트림이 같은 상태에서 시작)."""
    plain, gated = intel_pair
    shifted = [t + T_ON for t in _enqueues(_sta(plain, 2), "VO") if t + T_ON < T]
    assert _enqueues(_sta(gated, 2), "VO") == shifted
    first = _enqueues(_sta(gated, 2), "VO")[0]
    assert T_ON <= first < T_ON + 22_000  # 위상 디더 U[0, period_max)


def test_full_buffer_refills_from_the_window_start(intel_pair):
    _, gated = intel_pair
    be = _enqueues(_sta(gated, 7), "BE")
    assert be[0] == T_ON  # 비어 있으면 그 틱에 채운다 (full buffer는 상태가 없다)


def test_stations_without_windows_are_untouched_by_the_neighbours_windows(intel_pair):
    """VO STA 1의 도착은 STA 2가 쉬어도 같다 (STA별 트래픽 스트림, CRN)."""
    plain, gated = intel_pair
    assert _enqueues(_sta(plain, 1), "VO") == _enqueues(_sta(gated, 1), "VO")


def test_an_inactive_station_draws_no_random_numbers():
    cfg = intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=T,
                            activity_windows={1: [(0, T_ON)], 2: ()})
    sim = Simulator(cfg)
    sim.run_until(T_ON)
    state = sim.streams.traffic(1).getstate()
    sim.run_until(T)
    assert sim.streams.traffic(1).getstate() == state  # 비활성 동안 소비 0
    assert ("traffic", (2,)) not in sim.streams._streams  # 한 번도 켜지지 않으면 스트림도 없다
    assert not _frames(_sta(sim, 2), "VO")


def test_the_second_window_restarts_with_a_fresh_phase_draw():
    """두 번째 구간의 첫 도착 = b + (그 시점 스트림의 다음 위상 추첨) — 이어 붙이지 않고 새로 시작."""
    a, b = 100_000, 250_000
    cfg = intel_1144_config(8, 160, pedca=True, seed=7, sim_time_us=T,
                            activity_windows={1: [(0, a), (b, T)]})
    sim = Simulator(cfg)
    sim.run_until(a)
    probe = sim.streams.traffic(1).__class__()
    probe.setstate(sim.streams.traffic(1).getstate())
    expected_first = b + probe.randint(0, 22_000 - 1)  # UniformPeriodFlow.sta_offset
    sim.run_until(T)
    times = _enqueues(_sta(sim, 1), "VO")
    assert not [t for t in times if a <= t < b]
    assert min(t for t in times if t >= b) == expected_first


@pytest.mark.parametrize("dither", [True, False])
def test_cbr_and_legacy_processes_also_restart_on_a_shifted_grid(dither):
    """CbrFlow(디더 on/off)와 legacy AC_VO 도착도 같은 평행이동 규칙을 따른다. 구간 시작을
    주기의 배수가 아닌 시각으로 둔다 — 배수면 원점을 옮기지 않은 격자와 우연히 겹친다."""
    t_on = 61_234
    cbr = CbrFlow(ac="VO", period_us=3_000, msdu_bytes=400, start_offset_us=500,
                  dither=dither)

    def runs(**bss_kw):
        def one(windows):
            sim = Simulator(SimConfig(sim_time=200_000, seed=2, bss=[BssConfig(
                num_sta=4, num_vo=2, num_pedca=1, activity_windows=windows, **bss_kw)]))
            sim.run()
            return _enqueues(_sta(sim, 2), "VO")
        return one(None), one({2: [(t_on, 200_000)]})

    for kw in ({"flows": (cbr,), "traffic": TrafficConfig(full_buffer_acs=())}, {}):
        plain, gated = runs(**kw)
        assert gated and gated == [t + t_on for t in plain if t + t_on < 200_000], kw


def test_downlink_flows_follow_the_destination_window():
    plain = Simulator(_downlink_flows())
    plain.run()
    gated = Simulator(_downlink_flows(activity_windows={1: [(50_000, 150_000)]}))
    gated.run()

    def dl_vo(sim):
        return sorted(f.enqueue_time for f in _frames(sim.stations[0], "VO") if f.rx == 1)

    assert dl_vo(gated) == [t + 50_000 for t in dl_vo(plain) if t + 50_000 < 150_000]
    dl_be = [f.enqueue_time for f in _frames(gated.stations[0], "BE") if f.rx == 1]
    assert dl_be and min(dl_be) >= 50_000


def test_queues_drain_naturally_after_the_window_ends():
    """구간 끝에서 큐를 비우지 않는다 — 남은 프레임은 정상 전송으로 나가고 새 도착은 없다.
    STA는 남아 있으므로 AP가 큐에 든 그 STA행 프레임도 전달된다(ACK)."""
    t_off = 150_000
    sim = Simulator(intel_1144_config(8, 160, pedca=True, seed=3, sim_time_us=500_000,
                                      activity_windows={7: [(0, t_off)]}))
    sim.run_until(t_off)
    sta7 = _sta(sim, 7)
    queued = list(sta7.edcafs["BE"].queue)
    assert queued  # full buffer라 끝 시각에 프레임이 하나 남아 있다
    sim.run_until(500_000)
    assert all(f.enqueue_time < t_off for f in _frames(sta7, "BE"))
    assert not sta7.edcafs["BE"].queue
    assert any(f is queued[0] for f in sta7.edcafs["BE"].tx_success)
    ap = sim.stations[0]
    late = [f for f in ap.edcafs["BE"].tx_success if f.rx == 7 and f.end_time >= t_off]
    assert late and all(f.enqueue_time < t_off for f in late)


def test_chunked_runs_equal_one_run_across_window_edges():
    """재시작 시각은 run_until을 어디서 끊어도 같다 (경계 바로 앞·위·뒤에서 끊어 본다)."""
    def build():
        return intel_1144_config(8, 160, pedca=True, seed=5, sim_time_us=300_000,
                                 activity_windows={2: [(100_000, 200_000)],
                                                   6: [(0, 120_000), (180_000, 300_000)]})
    one = Simulator(build())
    res_one = one.run()
    chunked = Simulator(build())
    for deadline in (99_999, 100_000, 100_001, 150_000, 180_000, 180_001, 300_000):
        chunked.run_until(deadline)
    assert _sha(_sim_payload(chunked, chunked.collect())) == _sha(_sim_payload(one, res_one))


def test_touching_windows_merge_and_do_not_restart():
    def fp(windows):
        return _sim_fingerprint(intel_1144_config(8, 160, pedca=True, seed=5,
                                                  sim_time_us=200_000,
                                                  activity_windows=windows))
    assert fp({2: [(0, 80_000), (80_000, 200_000)]}) == fp(None)


# ======================================================================
# 4. S2 빌더
# ======================================================================
def test_the_default_s2_plan_matches_the_spec():
    plan = s2_phase_plan()
    assert [(p.label, p.start_us, p.end_us) for p in plan] == [
        ("p1-n8", 0, 6_000_000), ("p2-n16", 6_000_000, 12_000_000),
        ("p3-n8", 12_000_000, 18_000_000)]
    eight = (1, 2, 5, 6, 7, 8, 9, 10)
    assert plan[0].active_ids == eight == plan[2].active_ids
    assert plan[1].active_ids == tuple(range(1, 17))
    assert (plan[0].vo_ids, plan[1].vo_ids) == ((1, 2), (1, 2, 3, 4))
    assert s2_activity_windows(plan) == {
        k: [(6_000_000, 12_000_000)] for k in (3, 4, 11, 12, 13, 14, 15, 16)}


def test_s2_phases_populations_and_warmup():
    sc = s2_intel()
    assert sc.name == "S2-n8-16-8-160B" and sc.window_us == 1_000_000
    assert [(p.label, p.start_us, p.end_us, p.kpi_sta_ids) for p in sc.phases] == [
        ("p1-n8", 1_000_000, 6_000_000, (1, 2)),
        ("p2-n16", 6_000_000, 12_000_000, (1, 2, 3, 4)),
        ("p3-n8", 12_000_000, 18_000_000, (1, 2))]
    cfg = sc.build(5)
    sc.check_config(cfg, 5)  # 구간 경계 = 창 경계, env가 다시 쓰지 않음, seed 일치
    bss = cfg.bss[0]
    assert (cfg.seed, cfg.sim_time, bss.num_sta, bss.num_vo, bss.num_pedca) == (
        5, 18_000_000, 16, 4, 4)


@pytest.mark.parametrize("n", [8, 16])
def test_s2_phases_have_the_s1_composition(n):
    """같은 STA 수의 S1과 같은 구성: 활성 VO·BE 수, P-EDCA VO 수, AP 다운링크 목적지 수."""
    s1 = Simulator(s1_intel(n).build(1))
    s1_vo = [s for s in s1.non_ap_stations if s.vo_enabled]
    s1_be = [s for s in s1.non_ap_stations if not s.vo_enabled]
    plan = s2_phase_plan()
    phase = next(p for p in plan if p.num_sta == n)
    s2 = Simulator(s2_intel().build(1))
    # 그 구간 시작 시각의 segment — 시뮬레이션을 돌리지 않고 게이트가 정한 대상만 본다.
    targets, stop = s2._activity.segment(phase.start_us, s2.cfg.sim_time)
    assert stop == phase.end_us  # 다음 구간 경계에서 끊는다
    active = {s.id for s in targets if not s.is_ap}
    assert active == set(phase.active_ids)
    s2_vo = [s for s in s2.non_ap_stations if s.vo_enabled and s.id in active]
    s2_be = [s for s in s2.non_ap_stations if not s.vo_enabled and s.id in active]
    vo_n = intel_num_vo(n)
    assert (len(s2_vo), len(s2_be)) == (len(s1_vo), len(s1_be)) == (vo_n, n - vo_n)
    assert sum(s.pedca_enabled for s in s2_vo) == sum(s.pedca_enabled for s in s1_vo) == vo_n
    ap2 = s2.stations[0]
    s2_fb = s2.traffic._dl_dests[ap2.id][1]  # 게이트가 이 segment에 갈아끼운 목적지
    s1_fb = TrafficGenerator.downlink_destinations(s1.bss[0])[1]
    assert ap2 in targets and len(s2_fb) == len(s1_fb) == n - vo_n
    assert set(s2_fb) == {s.id for s in s2_be}


def test_s2_names_encode_non_default_arguments():
    assert s2_intel(((8, 3_000_000),) * 3).name == "S2-n8-8-8-160B-d3-3-3s"
    assert s2_intel(pedca=False, window_us=500_000, warmup_windows=0).name == (
        "S2-n8-16-8-160B-edca-w500ms-wu0")
    assert s2_intel(vo_msdu_bytes=1600, name="custom").name == "custom"
    assert s2_intel(warmup_windows=0).phases[0].start_us == 0


@pytest.mark.parametrize(
    "kwargs,error,pattern",
    [
        ({"num_vo": 2}, TypeError, "하네스가 정하는"),
        ({"activity_windows": {}}, TypeError, "하네스가 정하는"),
        ({"seed": 1}, TypeError, "하네스가 정하는"),
        ({"phases": ((8, 1_500_000), (16, 6_000_000))}, ValueError, "배수"),
        ({"phases": ((8, 1_000_000), (16, 6_000_000))}, ValueError, "warm-up"),
        ({"phases": ((3, 6_000_000), (8, 6_000_000))}, ValueError, "0467r1"),
        ({"phases": ()}, ValueError, "하나도 없다"),
        ({"phases": ((8, 0),)}, ValueError, "양의 int"),
        ({"phases": ((8,),)}, ValueError, "쌍"),
        ({"window_us": 0}, ValueError, "window_us"),
    ],
)
def test_s2_rejects_bad_arguments_at_construction(kwargs, error, pattern):
    with pytest.raises(error, match=pattern):
        s2_intel(**kwargs)


def test_s2_forwards_preset_arguments_and_pickles():
    sc = s2_intel(((4, 2_000_000), (12, 2_000_000)), 1600, qsrc_threshold=1,
                  bandwidth_mhz=20)
    cfg = pickle.loads(pickle.dumps(sc)).build(2)
    assert (cfg.bss[0].num_sta, cfg.bss[0].num_vo, cfg.bss[0].pedca.qsrc_threshold) == (12, 3, 1)
    assert cfg.phy.bandwidth_mhz == 20 and cfg.sim_time == 4_000_000
    assert sc.phases[0].kpi_sta_ids == (1,) and sc.phases[1].kpi_sta_ids == (1, 2, 3)
    assert cfg.bss[0].activity_windows == {
        k: ((2_000_000, 4_000_000),) for k in (2, 3, 7, 8, 9, 10, 11, 12)}


# ======================================================================
# 5. 하네스 — S2 에피소드
# ======================================================================
TINY_S2 = s2_intel(((4, 200_000), (8, 200_000), (4, 200_000)), window_us=100_000,
                   name="tiny-s2")


@pytest.fixture(scope="module")
def tiny_s2_p0():
    ep = run_episode(TINY_S2, P0, 3, keep_run_result=True)
    return ep


def test_s2_p0_is_bit_identical_to_a_plain_run(tiny_s2_p0):
    """활성 구간이 있어도 하네스 P0(env 창 단위 청킹) = 같은 설정의 Simulator.run()."""
    sim = Simulator(TINY_S2.build(3))
    res = sim.run()
    assert tiny_s2_p0.fingerprint == result_fingerprint(res)


def test_s2_phase_kpis_use_the_active_vo_population(tiny_s2_p0):
    ep = tiny_s2_p0
    for label, vo in (("p1-n4", {1}), ("p2-n8", {1, 2}), ("p3-n4", {1})):
        kpi = ep.phase_kpi[label]
        assert kpi["worst_vo_p95_us"] == kpi["worst_vo_p95_us"]  # NaN이 아니다
        assert kpi["worst_vo_sta"] in vo
    # 4대 구간에서 VO 2는 쉰다 — 그 구간 창들에는 VO 2의 표본이 없다(창 1 = 100–200 ms)
    assert 2 not in ep.window_vo_samples[1]
    assert 2 in ep.window_vo_samples[3]


def test_window_kpis_follow_the_covering_phase_population(tiny_s2_p0):
    p95 = [r["window_kpi"]["worst_vo_p95_us"] for r in tiny_s2_p0.decisions]
    assert p95[0] is None  # warm-up 창: 덮는 구간이 없어 VO 전원 → 쉬는 VO 2 때문에 NaN(null)
    assert all(v is not None for v in p95[1:])


def test_s2_observations_count_the_active_stations(tiny_s2_p0):
    ep = tiny_s2_p0
    active = [r["obs"]["num_active_sta"] for r in ep.decisions[1:]] + [
        ep.final_obs["num_active_sta"]]
    assert active == [4, 4, 8, 8, 4, 4]  # 창 0..5의 관측
    assert {r["obs"]["num_sta"] for r in ep.decisions[1:]} == {8}
    assert {r["obs"]["num_pedca"] for r in ep.decisions[1:]} == {2}
    logged = observation_from_log(ep.decisions[3]["obs"])
    assert (logged.num_sta, logged.num_pedca, logged.num_active_sta) == (8, 2, 8)


def test_a_fixed_policy_runs_on_s2_without_rejections():
    spec = PolicySpec("P1-psrc4", functools.partial(
        FixedParamsPolicy, ParamAction(pedca={"psrc_threshold": 4})))
    ep = run_episode(TINY_S2, spec, 3)
    assert (ep.kpi["actions_applied"], ep.kpi["rejections"]) == (1, 0)


def _wrong_seed(seed: int) -> SimConfig:
    return intel_1144_config(4, 160, pedca=True, seed=seed + 1, sim_time_us=200_000)


def _no_seed(seed: int) -> SimConfig:
    return intel_1144_config(4, 160, pedca=True, seed=None, sim_time_us=200_000)


@pytest.mark.parametrize("build", [_wrong_seed, _no_seed], ids=["other-seed", "none"])
def test_check_config_refuses_a_build_that_ignores_the_seed(build, tmp_path):
    sc = ScenarioSpec("seedless", build, 100_000, (PhaseSpec("all", 0, 200_000),))
    with pytest.raises(ValueError, match="seed"):
        run_episode(sc, P0, 1)
    with pytest.raises(ValueError, match="seed"):
        run_matrix([sc], [P0], [1], workers=1, out_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()  # 파일을 만들기 전에 멈췄다
    sc.check_config(build(1))  # seed를 주지 않으면 그 검사는 하지 않는다(기존 호출 호환)


_SMOKE_PATH = Path(__file__).resolve().parent.parent / "experiments" / "harness_smoke.py"


def _smoke_module():
    spec = importlib.util.spec_from_file_location("harness_smoke", _SMOKE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "argv,labels",
    [
        (["--stas", "4", "--episode-s", "0.2", "--window-ms", "100"], ["[steady]"]),
        (["--s2", "--s2-stas", "4,5,4", "--phase-s", "0.2", "--window-ms", "100"],
         ["[p1-n4]", "[p2-n5]", "[p3-n4]", "구간별 최악 VO STA p95"]),
    ],
    ids=["s1", "s2"],
)
def test_the_smoke_script_summarizes_after_the_warmup(argv, labels, tmp_path):
    """결정 12(a): 스모크가 warm-up 1창 + 구간 요약을 쓴다 — phase=None 경고가 나오지 않는다."""
    module = _smoke_module()
    out = io.StringIO()
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            module.main(argv + ["--seeds", "1", "--workers", "1", "--out", str(tmp_path)])
    text = out.getvalue()
    assert all(label in text for label in labels)
    assert module.WARMUP_WINDOWS == 1


# ======================================================================
# 6. Observation — STA 수 (D5)와 num_active_sta, 프롬프트 버전
# ======================================================================
def _first_obs(cfg: SimConfig, window_us: int = 20_000, **env_kw) -> Observation:
    return PedcaEnv(cfg, window_us=window_us, **env_kw).reset()


@pytest.mark.parametrize("num_sta", [4, 8, 12, 16])
@pytest.mark.parametrize("pedca", [True, False])
def test_explicit_configs_report_their_real_station_counts(num_sta, pedca):
    obs = _first_obs(intel_1144_config(num_sta, 160, pedca=pedca, seed=1, sim_time_us=40_000))
    vo = intel_num_vo(num_sta)
    assert (obs.num_sta, obs.num_pedca, obs.num_active_sta) == (
        num_sta, vo if pedca else 0, num_sta)


def test_shorthand_and_multi_bss_counts():
    assert (lambda o: (o.num_sta, o.num_pedca, o.num_active_sta))(
        _first_obs(SimConfig(sim_time=40_000, seed=1))) == (10, 2, 10)
    off = SimConfig(sim_time=40_000, seed=1)
    off.pedca.enabled = False  # 축약형 사후 교체 — 예전 관측은 cfg.num_pedca(2)를 실었다
    assert _first_obs(off).num_pedca == 0
    two = _first_obs(CONFIGS["two_bss"]())
    assert (two.num_sta, two.num_pedca, two.num_active_sta) == (8, 1, 8)


def test_num_pedca_follows_a_membership_action():
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=60_000),
                   window_us=20_000)
    assert env.reset().num_pedca == 2
    assert env.step(ParamAction(pedca_enabled=False)).observation.num_pedca == 0


def test_num_active_sta_counts_any_overlap_with_the_window():
    """창 [100k, 200k)에 한 틱이라도 걸리면 활성 — 반열린 구간 경계 그대로."""
    windows = {1: [(150_000, 160_000)],      # 안쪽
               2: [(199_999, 300_000)],      # 마지막 틱
               3: [(200_000, 300_000)],      # 창 끝 = 구간 시작 → 안 걸린다
               4: [(0, 100_000)],            # 구간 끝 = 창 시작 → 안 걸린다
               5: ()}                        # 실행 내내 비활성
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=300_000,
                                     activity_windows=windows), window_us=100_000)
    first = env.reset()  # [0, 100k): 1·2·3·5 쉬고 4 활성 + 구간 없는 6·7·8
    second = env.step({}).observation  # [100k, 200k)
    assert (first.num_sta, first.num_active_sta, second.num_active_sta) == (8, 4, 5)


def test_an_observation_without_the_new_field_defaults_to_num_sta():
    obs = _first_obs(intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=40_000))
    legacy = {k: v for k, v in obs.to_dict().items() if k != "num_active_sta"}
    assert observation_from_log(legacy).num_active_sta == obs.num_sta
    assert len(obs.to_vector()) == 3  # AGILE-Q 상태 벡터는 그대로 3개


def test_the_observation_carries_the_real_counts():
    obs = _first_obs(intel_1144_config(16, 160, pedca=True, seed=1, sim_time_us=40_000))
    assert (obs.num_sta, obs.num_pedca, obs.num_active_sta) == (16, 4, 16)


# ======================================================================
# 7. env — BSS+STA 합성 행동의 표준 검사 (D4)
# ======================================================================
def _strict_env(**kw) -> PedcaEnv:
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=200_000),
                   window_us=20_000, **kw)
    env.reset()
    return env


@pytest.mark.parametrize(
    "bss_edca,sta_edca",
    [({"cwmax": {"VO": 3}}, {"cwmin": {"VO": 7}}),
     ({"cwmin": {"VO": 7}}, {"cwmax": {"VO": 3}})],
    ids=["bss-cwmax+sta-cwmin", "bss-cwmin+sta-cwmax"],
)
def test_a_jointly_out_of_standard_action_is_refused_and_applies_nothing(bss_edca, sta_edca):
    env = _strict_env(enforce_standard_actions=True)
    sta1, bss = _sta(env.sim, 1), env.sim.bss[0]
    before = (dict(bss.edca.cwmin), dict(bss.edca.cwmax), env.sim.clock)
    with pytest.raises(ValueError, match="CWmin\\[VO\\]=7 > CWmax\\[VO\\]=3"):
        env.step({"bss": {0: ParamAction(edca=bss_edca)}, "sta": {1: ParamAction(edca=sta_edca)}})
    assert (dict(bss.edca.cwmin), dict(bss.edca.cwmax), env.sim.clock) == before
    assert sta1.edca_params is bss.edca  # STA 사본도 만들어지지 않았다


def test_a_jointly_valid_action_still_applies():
    env = _strict_env(enforce_standard_actions=True)
    env.step({"bss": {0: ParamAction(edca={"cwmax": {"VO": 15}})},
              "sta": {1: ParamAction(edca={"cwmin": {"VO": 15}})}})
    sta1 = _sta(env.sim, 1)
    assert (sta1.edca_params.cwmin["VO"], sta1.edca_params.cwmax["VO"]) == (15, 15)
    assert env.sim.bss[0].edca.cwmax["VO"] == 15


def test_a_bss_action_that_does_not_reach_the_station_is_not_held_against_it():
    """STA 사본(이전 STA 액션)·AP의 `ap_edca`에는 BSS EDCA 행동이 닿지 않는다 — 판정도 그 뷰로."""
    env = _strict_env(enforce_standard_actions=True)
    env.step({"sta": {1: ParamAction(edca={"cwmax": {"VO": 1023}})}})  # STA 1만 자기 사본
    env.step({"bss": {0: ParamAction(edca={"cwmax": {"VO": 3}})},
              "sta": {1: ParamAction(edca={"cwmin": {"VO": 15}})}})
    sta1 = _sta(env.sim, 1)
    assert (sta1.edca_params.cwmin["VO"], sta1.edca_params.cwmax["VO"]) == (15, 1023)
    # AP(ap_edca BE CW 15/63)는 BSS의 BE CWmax 15를 받지 않는다 → AP CWmin 31은 합법
    env.step({"bss": {0: ParamAction(edca={"cwmax": {"BE": 15}})},
              "sta": {0: ParamAction(edca={"cwmin": {"BE": 31}})}})
    assert env.sim.stations[0].edca_params.cwmin["BE"] == 31
    # 같은 행동을 BE STA에 주면 그 STA는 BSS 값(CWmax 15)을 받으므로 거부
    with pytest.raises(ValueError, match="CWmin\\[BE\\]=31 > CWmax\\[BE\\]=15"):
        env.step({"bss": {0: ParamAction(edca={"cwmax": {"BE": 15}})},
                  "sta": {5: ParamAction(edca={"cwmin": {"BE": 31}})}})


def test_a_non_strict_env_still_lets_research_values_through():
    env = _strict_env()
    env.step({"bss": {0: ParamAction(edca={"cwmax": {"VO": 3}})},
              "sta": {1: ParamAction(edca={"cwmin": {"VO": 7}})}})
    sta1 = _sta(env.sim, 1)
    assert (sta1.edca_params.cwmin["VO"], sta1.edca_params.cwmax["VO"]) == (7, 3)


def test_bounds_with_standard_encoding_judge_the_post_bss_view():
    """경계층(`ActionBounds(standard_encoding=True)`)의 인코딩 판정도 BSS 적용 뒤의 뷰로 본다."""
    env = _strict_env(sta_action_bounds=ActionBounds(standard_encoding=True))
    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({"bss": {0: ParamAction(edca={"cwmax": {"VO": 3}})},
                  "sta": {1: ParamAction(edca={"cwmin": {"VO": 7}})}})
