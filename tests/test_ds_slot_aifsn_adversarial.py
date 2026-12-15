"""BUG-17 적대적 검증: 전환 순서·스코프·GUI 입력 보존·경계·trace (2026-10-28)."""

from copy import deepcopy
from itertools import permutations

import pytest

from pedca_gui.scenario import SpecError, build_config, spec_from_config
from pedca_sim import Simulator
from pedca_sim.agent import ParamAction
from pedca_sim.config import AgileMode, BssConfig, PedcaConfig, SimConfig, paper_compat_pedca
from pedca_sim.harness import PhaseSpec, ScenarioSpec
from test_ds_slot_aifsn import (
    _explicit, _flag_state, _on_slot_grid, _record_ds_sends, _trace_gaps, aifs,
)
from test_gui_scenario import _preset_configs


@pytest.mark.parametrize("order", list(permutations(AgileMode)))
@pytest.mark.parametrize("path", ["bss", "config", "runtime"])
def test_all_transition_orders_agree(path, order):
    """세 경로를 모든 전환 순서로 두 번 순환해 이전 LOW의 흔적도 검사한다."""
    obj = {"bss": BssConfig, "config": SimConfig, "runtime": lambda: Simulator(_explicit(sim_time=1))}[path]()
    for mode in order * 2:
        if path == "runtime":
            obj.apply_agile_mode(mode)
            params = [obj.cfg.pedca, *(b.pedca for b in obj.bss), *(s.pedca_params for s in obj.stations)]
        else:
            obj.agile_mode = mode
            obj.apply_agile_mode()
            params = [obj.pedca]
        expected = (3, True) if mode is AgileMode.LOW else (2, False)
        assert all(_flag_state(p) == expected for p in params)


@pytest.mark.parametrize("low_index", [0, 1])
def test_one_low_bss_does_not_change_its_neighbor(low_index):
    cfg = SimConfig(sim_time=1, bss=[BssConfig(bss_id=i) for i in range(2)])
    sim = Simulator(cfg)
    target, other = sim.bss[low_index], sim.bss[1 - low_index]
    before = deepcopy(other)
    for mode in (AgileMode.LOW, AgileMode.HIGH, AgileMode.LOW, AgileMode.OFF):
        target.agile_mode = mode
        target.apply_agile_mode()
        assert other == before
        flags = [b.pedca.legacy_ds_slot_aifsn for b in sim.bss]
        assert sim.config_summary()["legacy_ds_slot_aifsn"] == flags
        for sta in sim.stations:
            assert sta.pedca_params.legacy_ds_slot_aifsn is flags[sta.bss.bss_id]


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("paper", [False, True])
def test_sta_copy_keeps_its_flag_across_global_modes(explicit, paper):
    """STA 우선순위 계약: LOW에서 떼어낸 사본은 OFF/HIGH 뒤에도 (1, True)다."""
    params = paper_compat_pedca() if paper else PedcaConfig()
    cfg = (SimConfig(sim_time=1, bss=[BssConfig(agile_mode=AgileMode.LOW, pedca=params)])
           if explicit else SimConfig(sim_time=1, agile_mode=AgileMode.LOW, pedca=params))
    sim = Simulator(cfg)
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sim.apply_params(ParamAction(pedca={"aifsn": 1}), sta_id=sta.id)
    assert sta.pedca_params is not sta.bss.pedca
    for mode in (AgileMode.OFF, AgileMode.HIGH, AgileMode.LOW):
        sim.apply_agile_mode(mode)
        assert _flag_state(sta.pedca_params) == (1, True)
        sta.pedca.ds_slot = 2
        assert sta._pedca_aifsn_effective() == 3
        expected = (3, True) if mode is AgileMode.LOW else (2, False)
        assert _flag_state(sta.bss.pedca) == expected
    sim.apply_params(ParamAction(pedca={"aifsn": 2}), sta_id=sta.id)
    assert _flag_state(sta.pedca_params) == (2, True)


@pytest.mark.parametrize("leave_low,base", [(True, 2), (False, 1)])
def test_param_action_after_low_has_the_documented_slot(leave_low, base):
    """LOW를 떠난 BSS는 표준 슬롯, LOW를 유지하면 호환 플래그도 유지된다."""
    sim = Simulator(_explicit(cwds=2, trace=True))
    sim.apply_agile_mode(AgileMode.LOW)
    if leave_low:
        sim.apply_agile_mode(AgileMode.OFF)
    sim.apply_params(ParamAction(pedca={"aifsn": 1}))
    assert _flag_state(sim.bss[0].pedca) == (1, not leave_low)
    sends = _record_ds_sends(sim)
    sim.run()
    assert sends and _on_slot_grid(sends, base)
    assert {s.dsr for s in sends} == {0, 1, 2}
    assert {s.vo_aifsn_after for s in sends} == {1}
    for dsr in range(3):
        assert min(s.elapsed for s in sends if s.dsr == dsr) == aifs(base + dsr)
    assert min(_trace_gaps(sim).values()) >= aifs(base)


@pytest.mark.parametrize("legacy,base", [(False, 2), (True, 0)])
def test_aifsn_zero_cwds_two_never_produces_nonpositive_wait(legacy, base):
    """AIFSN=0이어도 SIFS(13 us)가 남는다. 실제 송신 경계와 종료까지 검사한다."""
    sim = Simulator(_explicit(aifsn=0, legacy=legacy, cwds=2))
    sends = _record_ds_sends(sim)
    sim.run()
    assert sends and _on_slot_grid(sends, base)
    assert min(s.elapsed for s in sends) == aifs(base) > 0
    assert sim.clock == sim.cfg.sim_time


@pytest.mark.parametrize("mode", list(AgileMode))
@pytest.mark.parametrize("field", ["aifsn", "legacy_ds_slot_aifsn"])
def test_gui_rejects_shorthand_edits_without_mutating_input(mode, field):
    """결함 재현: resolve_bss가 원본을 고치기 전에 생성 후 주입값을 거부해야 한다."""
    cfg = SimConfig(sim_time=1, seed=1, agile_mode=mode)
    setattr(cfg.pedca, field, 1 if field == "aifsn" else mode is not AgileMode.LOW)
    before = deepcopy(cfg)
    with pytest.raises(SpecError, match=f"pedca.{field}"):
        spec_from_config(cfg)
    assert cfg == before


@pytest.mark.parametrize("mode", list(AgileMode))
def test_gui_shorthand_roundtrip_is_read_only(mode):
    cfg = SimConfig(sim_time=1, seed=1, agile_mode=mode)
    before = deepcopy(cfg)
    back = build_config(spec_from_config(cfg))
    assert cfg == before
    actual = Simulator(back).config_summary()
    expected = Simulator(deepcopy(cfg)).config_summary()
    # 명시형은 BSS별 모드가 정본이며 최상위 agile_mode는 사용하지 않는다.
    actual.pop("agile_mode")
    expected.pop("agile_mode")
    assert actual == expected


@pytest.mark.parametrize("name", sorted(_preset_configs()))
def test_gui_all_documented_presets_are_not_false_positives(name):
    cfg = _preset_configs()[name]
    before = deepcopy(cfg)
    back = build_config(spec_from_config(cfg))
    assert cfg == before
    assert back.bss[0].pedca == cfg.bss[0].pedca


@pytest.mark.parametrize("mode", list(AgileMode))
def test_harness_explicit_flag_rejection_is_named_and_read_only(mode):
    cfg = _explicit(agile=mode, sim_time=1000)
    cfg.bss[0].pedca.legacy_ds_slot_aifsn = mode is not AgileMode.LOW
    before = deepcopy(cfg)
    scenario = ScenarioSpec("bug17", lambda seed: cfg, 1000, (PhaseSpec("all", 0, 1000),))
    with pytest.raises(ValueError, match="legacy_ds_slot_aifsn"):
        scenario.check_config(cfg)
    assert cfg == before


@pytest.mark.parametrize("legacy", [False, True])
def test_strict_checks_encoding_not_the_nonencoded_compatibility_flag(legacy):
    """플래그는 인코딩 필드가 아니므로 strict는 값의 표준 실행 여부를 보증하지 않는다."""
    assert PedcaConfig(aifsn=0, cwds=2, legacy_ds_slot_aifsn=legacy).validate(strict=True) == []
    with pytest.raises(ValueError, match="AIFSN=3"):
        PedcaConfig(aifsn=3, legacy_ds_slot_aifsn=legacy).validate(strict=True)
