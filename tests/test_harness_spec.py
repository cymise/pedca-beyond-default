"""평가 하네스 스펙 — 시나리오·구간·정책 값 객체와 S1 팩토리 (`pedca_sim.harness.spec`).

고정하는 성질:

  1. 이름 규칙 — 결정 로그 파일 이름(`{scenario}__{policy}__{seed}.jsonl`)이 되므로
     경로 문자와 구분자 `__`를 막는다.
  2. 구간 경계는 창 경계에 맞아야 한다 — 표본을 창 번호로 귀속하기 때문이다. 마지막
     창이 `sim_time`에서 잘리므로 에피소드 끝은 배수가 아니어도 경계다.
  3. `s1_intel`은 `intel_1144_config` 위에 얹고, seed·길이·P-EDCA를 하네스가 정한다.
  4. 스펙은 pickle된다 — `run_matrix`의 프로세스 병렬이 그 위에 선다.

시뮬레이션은 돌리지 않는다 (설정 생성만).
"""

from __future__ import annotations

import functools
import pickle

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    s1_intel,
)
from pedca_sim.agent import ParamAction
from pedca_sim.scenarios import intel_1144_config


def _build(seed: int) -> SimConfig:
    """모듈 수준 build (pickle 가능)."""
    return intel_1144_config(4, 160, pedca=True, seed=seed, sim_time_us=500_000)


def _scenario(phases, window_us=100_000, name="sc") -> ScenarioSpec:
    return ScenarioSpec(name=name, build=_build, window_us=window_us, phases=tuple(phases))


def _summary(cfg: SimConfig) -> dict:
    """설정의 지문 대용 — 시뮬레이터를 만들기만 하고 돌리지 않는다."""
    return Simulator(cfg).config_summary()


# ======================================================================
# 1. 이름 규칙
# ======================================================================
@pytest.mark.parametrize("name", ["S1-n8-160B", "P0", "p1.psrc_4", "a"])
def test_good_names_are_accepted(name):
    assert PolicySpec(name, DefaultPolicy).name == name
    assert _scenario([PhaseSpec("all", 0, 500_000)], name=name).name == name


@pytest.mark.parametrize("name", ["", "a/b", "a b", "_lead", "-lead", "S1__P0", "x\\y", "a\n", 3])
def test_bad_names_are_rejected(name):
    with pytest.raises(ValueError):
        PolicySpec(name, DefaultPolicy)
    with pytest.raises(ValueError):
        _scenario([PhaseSpec("all", 0, 500_000)], name=name)


# ======================================================================
# 2. 구간
# ======================================================================
@pytest.mark.parametrize(
    "start,end", [(0, 0), (5, 3), (-1, 10), (0.0, 10), (0, True)]
)
def test_phase_bounds_are_checked(start, end):
    with pytest.raises(ValueError):
        PhaseSpec("p", start, end)


def test_phase_population_is_normalized_and_checked():
    phase = PhaseSpec("p", 0, 10, kpi_sta_ids=[3, 1])
    assert phase.kpi_sta_ids == (3, 1)  # 순서는 준 그대로, 튜플로
    for bad in ([], [1, 1], [1, "2"], [True]):
        with pytest.raises(ValueError):
            PhaseSpec("p", 0, 10, kpi_sta_ids=bad)


def test_phase_covers_whole_windows_only():
    phase = PhaseSpec("p", 200, 500)
    assert phase.covers(200, 300) and phase.covers(400, 500)
    assert not phase.covers(100, 200) and not phase.covers(500, 600)
    assert phase.to_dict() == {
        "label": "p", "start_us": 200, "end_us": 500, "kpi_sta_ids": None,
    }


def test_scenario_validates_its_fields():
    good = [PhaseSpec("a", 0, 100_000)]
    with pytest.raises(TypeError):
        ScenarioSpec("sc", build="not callable", window_us=100_000, phases=tuple(good))
    for window in (0, -5, 1.5, True):
        with pytest.raises(ValueError):
            _scenario(good, window_us=window)
    with pytest.raises(ValueError, match="하나도"):
        _scenario([])
    with pytest.raises(ValueError, match="겹친다"):
        _scenario([PhaseSpec("a", 0, 100_000), PhaseSpec("a", 100_000, 200_000)])
    with pytest.raises(TypeError):
        _scenario([("a", 0, 100_000)])


def test_phase_boundaries_must_sit_on_window_boundaries():
    """창 한가운데의 경계는 거부한다 — 표본을 어느 구간에 넣을지 정할 수 없다."""
    _scenario([PhaseSpec("a", 0, 200_000), PhaseSpec("b", 200_000, 500_000)]).check_phases(500_000)
    with pytest.raises(ValueError, match="창 경계"):
        _scenario([PhaseSpec("a", 0, 150_000)]).check_phases(500_000)
    with pytest.raises(ValueError, match="창 경계"):
        _scenario([PhaseSpec("a", 50_000, 200_000)]).check_phases(500_000)


def test_the_episode_end_is_a_boundary_even_off_the_grid():
    """마지막 창은 sim_time에서 잘린다 — 그 끝은 창 경계다."""
    _scenario([PhaseSpec("a", 0, 1_100_000)], window_us=1_000_000).check_phases(1_100_000)
    with pytest.raises(ValueError, match="넘는다"):
        _scenario([PhaseSpec("a", 0, 600_000)]).check_phases(500_000)


# ======================================================================
# 3. 정책 스펙
# ======================================================================
def test_policy_spec_defaults_and_checks():
    spec = PolicySpec("P0", DefaultPolicy)
    assert (spec.enforce_standard_actions, spec.sequential, spec.learn) == (True, False, True)
    with pytest.raises(TypeError):
        PolicySpec("P0", make="DefaultPolicy")
    with pytest.raises(TypeError):
        PolicySpec("P0", DefaultPolicy, sequential="yes")


# ======================================================================
# 4. S1 팩토리
# ======================================================================
def test_s1_intel_builds_the_main_set_config():
    spec = s1_intel(8)
    assert spec.name == "S1-n8-160B"
    assert spec.window_us == 1_000_000  # DECISIONS.md 결정 6
    assert spec.phases == (PhaseSpec("steady", 0, 5_000_000),)

    cfg = spec.build(7)
    assert isinstance(cfg, SimConfig)
    assert (cfg.sim_time, cfg.seed) == (5_000_000, 7)
    bss = cfg.resolve_bss()[0]
    assert (bss.num_sta, bss.num_vo, bss.num_pedca) == (8, 2, 2)  # P-EDCA = VO STA 전원
    # 같은 인자의 프리셋과 설정 요약이 같다 (위에 얹었을 뿐 바꾸지 않는다)
    ref = intel_1144_config(8, 160, pedca=True, seed=7, sim_time_us=5_000_000)
    assert _summary(cfg) == _summary(ref)


def test_s1_intel_forwards_preset_arguments_and_names_variants():
    spec = s1_intel(4, 1600, episode_us=2_000_000, window_us=500_000, pedca=False,
                    bandwidth_mhz=20, qsrc_threshold=1)
    assert spec.name == "S1-n4-1600B-edca-e2s-w500ms"  # 기본과 다른 인자가 이름에 남는다
    cfg = spec.build(1)
    bss = cfg.resolve_bss()[0]
    assert bss.num_pedca == 0
    assert cfg.phy.bandwidth_mhz == 20 and bss.pedca.qsrc_threshold == 1
    assert s1_intel(4, name="custom").name == "custom"


def test_s1_intel_warmup_moves_the_kpi_phase_start():
    spec = s1_intel(4, episode_us=3_000_000, window_us=1_000_000, warmup_windows=1)
    assert spec.phases == (PhaseSpec("steady", 1_000_000, 3_000_000),)
    assert spec.name == "S1-n4-160B-e3s-wu1"
    # 결정 간격 비교 축(100 ms·500 ms·비콘 102.4 ms)이 이름으로 갈린다
    assert s1_intel(4, window_us=102_400).name == "S1-n4-160B-w102.4ms"
    with pytest.raises(ValueError, match="다 덮는다"):
        s1_intel(4, episode_us=2_000_000, window_us=1_000_000, warmup_windows=2)


def test_s1_intel_owns_seed_length_and_pedca():
    for kwarg in ("seed", "sim_time_us"):
        with pytest.raises(TypeError, match="하네스가 정하는"):
            s1_intel(4, **{kwarg: 1})


def test_s1_intel_reports_bad_arguments_at_construction():
    """표에 없는 STA 수는 스펙을 만들 때 터진다 — 수백 에피소드를 띄운 뒤가 아니라."""
    with pytest.raises(ValueError, match="0467r1"):
        s1_intel(3)
    assert s1_intel(3, num_vo=1).build(0).resolve_bss()[0].num_vo == 1


def test_specs_are_picklable_for_process_parallelism():
    scenario = s1_intel(4, episode_us=200_000, window_us=100_000)
    policy = PolicySpec(
        "P1", functools.partial(FixedParamsPolicy, ParamAction(pedca={"cwds": 2}))
    )
    scenario2, policy2 = pickle.loads(pickle.dumps((scenario, policy)))
    assert scenario2.name == scenario.name and scenario2.phases == scenario.phases
    assert _summary(scenario2.build(3)) == _summary(scenario.build(3))
    assert policy2.make().action == ParamAction(pedca={"cwds": 2})
