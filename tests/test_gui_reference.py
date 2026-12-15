"""시나리오 프리셋과 원문 대조표 (pedca_gui/reference.py).

여기서 지키려는 것 둘이다.

1. **프리셋 버튼이 원문 설정을 그대로 준다** — `pedca_sim.scenarios`의 설정 함수를
   직접 부른 것과 같은 실행이어야 한다. 폼을 거치면서 값이 하나라도 달라지면
   "GUI로 돌린 재현"이 재현이 아니게 된다.
2. **KPI를 GUI가 다시 구현하지 않는다** — `worst_sta_p95`·
   `aggregate_vo_latency_percentile`을 그대로 쓴다. 다시 구현하면 실험 스크립트
   (`experiments/`)와 값이 갈라지고, 그 차이는 논문 표에서야 드러난다.
"""

from __future__ import annotations

import json

import pytest

from pedca_sim import Simulator
from pedca_sim.scenarios import (
    INTEL_0467_REFERENCE,
    TGBN_0932_REFERENCE,
    aggregate_vo_latency_percentile,
    intel_1144_config,
    pedca_sta_ids,
    tgbn_0932_config,
    worst_sta_p95,
)
from pedca_gui.reference import (
    SCENARIO_PRESETS, reference_table, scenario_kpi, scenario_preset, scenario_spec,
)
from pedca_gui.results import results_payload, sta_extras
from pedca_gui.scenario import SpecError, build_config

SHORT_US = 150_000


def test_presets_are_listed_with_what_the_ui_needs():
    for preset in SCENARIO_PRESETS:
        assert preset["id"] and preset["name"] and preset["why"]
        assert preset["doc"] and preset["kpi_label"]
        for param in preset["params"]:
            assert {"name", "label", "type"} <= set(param)
            assert param["type"] in ("int", "bool", "choice")
    assert {p["id"] for p in SCENARIO_PRESETS} == {"tgbn_0932", "intel_1144"}


def test_unknown_preset_is_a_spec_error():
    with pytest.raises(SpecError) as exc:
        scenario_spec("tgbn_9999")
    assert "tgbn_9999" in str(exc.value)


def test_unknown_parameter_is_a_spec_error():
    with pytest.raises(SpecError) as exc:
        scenario_spec("tgbn_0932", {"scenario": "A", "rate": 5e6})
    assert "rate" in str(exc.value)


def test_preset_defaults_fill_in():
    spec = scenario_spec("intel_1144")
    params = spec["scenario"]["params"]
    assert params["num_sta"] == 8 and params["bandwidth_mhz"] == 80
    assert params["qsrc_threshold"] == 2 and params["enforce_psrc_limit"] is True


@pytest.mark.parametrize("preset_id,params,direct", [
    ("tgbn_0932", {"scenario": "A", "rate_bps": 5e6, "pedca": True, "seed": 1,
                   "sim_time_us": SHORT_US},
     lambda: tgbn_0932_config("A", 5e6, pedca=True, seed=1, sim_time_us=SHORT_US)),
    ("tgbn_0932", {"scenario": "B", "rate_bps": 1e7, "pedca": False, "seed": 2,
                   "sim_time_us": SHORT_US},
     lambda: tgbn_0932_config("B", 1e7, pedca=False, seed=2, sim_time_us=SHORT_US)),
    ("intel_1144", {"num_sta": 8, "vo_msdu_bytes": 1_600, "pedca": True, "seed": 1,
                    "sim_time_us": SHORT_US},
     lambda: intel_1144_config(8, 1_600, pedca=True, seed=1, sim_time_us=SHORT_US)),
    ("intel_1144", {"num_sta": 16, "vo_msdu_bytes": 16_000, "pedca": False,
                    "seed": 1, "sim_time_us": SHORT_US, "bandwidth_mhz": 20,
                    "qsrc_threshold": 1, "enforce_psrc_limit": False},
     lambda: intel_1144_config(16, 16_000, pedca=False, seed=1, sim_time_us=SHORT_US,
                               bandwidth_mhz=20, qsrc_threshold=1,
                               enforce_psrc_limit=False)),
])
def test_preset_spec_equals_calling_the_scenario_function(preset_id, params, direct):
    """폼을 거친 설정이 **원문 설정 함수와 같은 실행**이어야 한다."""
    spec = scenario_spec(preset_id, params)
    assert json.loads(json.dumps(spec)) == spec       # 명세는 저장 가능해야 한다
    expected = direct()
    got = build_config(spec)
    assert Simulator(got).config_summary() == Simulator(expected).config_summary()
    assert got.timing == expected.timing and got.phy == expected.phy
    for a, b in zip(expected.bss, got.bss):
        assert (a.edca, a.pedca, a.traffic, a.ap_edca) == (b.edca, b.pedca,
                                                           b.traffic, b.ap_edca)
        assert (a.flows, a.vo_flows, a.downlink_vo_flows) == (
            b.flows, b.vo_flows, b.downlink_vo_flows)


def test_spec_carries_its_provenance_and_build_config_ignores_it():
    """명세가 "무엇의 재현이었는가"를 들고 다닌다. 설정은 아니므로 무시된다."""
    spec = scenario_spec("tgbn_0932", {"scenario": "A", "sim_time_us": SHORT_US})
    assert spec["scenario"]["preset"] == "tgbn_0932"
    assert spec["scenario"]["params"]["scenario"] == "A"
    build_config(spec)       # 모르는 최상위 키에 걸려 넘어지지 않는다


def test_0932_reference_table_is_converted_to_microseconds():
    table = reference_table({"preset": "tgbn_0932",
                             "params": {"scenario": "A", "rate_bps": 5e6}})
    eht_s, pedca_s = TGBN_0932_REFERENCE["A"][5e6]
    row = next(r for r in table["rows"] if r["rate_bps"] == 5e6)
    assert row["eht_us"] == pytest.approx(eht_s * 1e6)
    assert row["pedca_us"] == pytest.approx(pedca_s * 1e6)
    assert row["reduction_pct"] == pytest.approx(42.857, abs=1e-3)   # 원문 42.86 %
    assert row["current"] and table["unit"] == "us"
    assert sum(1 for r in table["rows"] if r["current"]) == 1


def test_0467_reference_table_is_converted_to_microseconds():
    table = reference_table({"preset": "intel_1144", "params": {"num_sta": 8}})
    vo_ms, ds_ms = INTEL_0467_REFERENCE[(8, 2)]["p95"]
    row = next(r for r in table["rows"] if r["key"] == "p95")
    assert row["legacy_us"] == pytest.approx(vo_ms * 1e3)
    assert row["ds_us"] == pytest.approx(ds_ms * 1e3)
    assert "20 MHz" in table["note"]        # 원문 설정과의 차이를 적어 둔다


def test_reference_table_refuses_to_invent_a_row():
    """폼에서 STA 수를 표 밖으로 옮기는 것은 자연스러운 조작이다 — 표를 지어내지 않는다."""
    table = reference_table({"preset": "intel_1144", "params": {"num_sta": 7}})
    assert "rows" not in table and "num_sta=7" in table["error"]


def test_no_scenario_means_no_table():
    assert reference_table(None) is None
    assert reference_table({"preset": "something-else"}) is None


# ======================================================================
# KPI — 우리 관측 쪽
# ======================================================================
@pytest.fixture(scope="module")
def run_0932():
    spec = scenario_spec("tgbn_0932", {"scenario": "A", "rate_bps": 1e6,
                                       "pedca": True, "seed": 1,
                                       "sim_time_us": SHORT_US})
    cfg = build_config(spec)
    sim = Simulator(cfg)
    sim.run()
    return spec, cfg, sim


def test_0932_kpi_matches_the_simulator_helper(run_0932):
    spec, cfg, sim = run_0932
    res = sim.collect()
    kpi = scenario_kpi(res, cfg, spec["scenario"])
    expected = worst_sta_p95(res, pedca_sta_ids(cfg))
    assert kpi["kpi"] == "worst_sta_p95"
    assert kpi["worst_p95_us"] == pytest.approx(expected["worst_p95_us"])
    assert kpi["worst_sta_id"] == expected["worst_sta_id"]
    assert kpi["sta_ids"] == [1, 2, 3, 4, 5]        # BSS 0의 local 1..5
    assert len(kpi["per_sta_p95_us"]) == 5


def test_results_payload_puts_the_kpi_beside_the_reference(run_0932):
    spec, cfg, sim = run_0932
    payload = results_payload(sim.collect(), extras=sta_extras(sim.stations),
                              cfg=cfg, scenario=spec["scenario"])
    assert payload["kpi"]["worst_p95_us"] is not None
    assert payload["reference"]["doc"] == "11-26/0932r2"
    assert payload["reference"]["kpi"] == payload["kpi"]["kpi"]
    assert payload["scenario"]["preset"] == "tgbn_0932"


def test_1144_kpi_is_the_pooled_percentile():
    spec = scenario_spec("intel_1144", {"num_sta": 8, "vo_msdu_bytes": 160,
                                        "pedca": True, "seed": 1,
                                        "sim_time_us": SHORT_US})
    cfg = build_config(spec)
    sim = Simulator(cfg)
    sim.run()
    res = sim.collect()
    kpi = scenario_kpi(res, cfg, spec["scenario"])
    assert kpi["kpi"] == "aggregate_vo_latency_percentile"
    for name, q in (("p90", 90.0), ("p95", 95.0), ("p99", 99.0)):
        assert kpi["percentiles_us"][name] == pytest.approx(
            aggregate_vo_latency_percentile(res, q))
    assert kpi["n"] > 0 and "AP를 뺀" in kpi["note"]


def test_kpi_reports_a_broken_premise_instead_of_raising(run_0932):
    """폼에서 STA를 5대 미만으로 줄이면 0932의 "앞 5대"가 성립하지 않는다."""
    _spec, _cfg, sim = run_0932
    cfg = build_config({"phy_model": "ideal", "bss": [{"num_sta": 3, "num_vo": 3,
                                                      "num_pedca": 1}]})
    kpi = scenario_kpi(sim.collect(), cfg, {"preset": "tgbn_0932", "params": {}})
    assert "error" in kpi and "5" in kpi["error"]


def test_nan_kpi_is_none_not_zero(run_0932):
    """성공 프레임이 없으면 '측정이 없다'이지 0이 아니다 — JSON에는 None으로."""
    spec, cfg, _sim = run_0932
    sim = Simulator(build_config(spec))
    sim.run_until(200)          # 아무것도 완료되지 않는 구간
    kpi = scenario_kpi(sim.collect(), cfg, spec["scenario"])
    assert kpi["worst_p95_us"] is None
    json.dumps(kpi)             # NaN은 JSON에 실을 수 없다


def test_preset_lookup_is_public():
    assert scenario_preset("intel_1144")["kpi"] == "aggregate_vo_latency_percentile"
