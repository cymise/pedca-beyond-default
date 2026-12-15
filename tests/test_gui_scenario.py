"""명세 -> SimConfig 변환 검증 (pedca_gui/scenario.py).

**BSS별 독립 설정이 이 시뮬레이터의 주 용도다.** GUI가 그것을 깨뜨리면
("BSS 0만 P-EDCA"가 전부에 반영되는 식) 실험이 조용히 틀린다.
"""

from __future__ import annotations

import pytest

from pedca_sim import Simulator
from pedca_sim.config import AgileMode, PhyModel
from pedca_gui.presets import PRESETS
from pedca_gui.scenario import (
    DEFAULT_SPEC, SpecError, build_config, cell_radii, normalise_spec,
    spec_from_config, standard_warnings,
)


def test_default_spec_builds():
    cfg = build_config(None)
    assert cfg.phy_model is PhyModel.SIMPLE
    assert len(cfg.bss) == 2


def test_partial_spec_is_filled_in():
    spec = normalise_spec({"seed": 7, "bss": [{"num_sta": 3}]})
    assert spec["seed"] == 7
    assert spec["bss"][0]["num_sta"] == 3
    assert spec["bss"][0]["num_vo"] == DEFAULT_SPEC["bss"][0]["num_vo"]
    assert spec["phy"]["mcs"] == DEFAULT_SPEC["phy"]["mcs"]


def test_bss_configs_are_independent():
    """공유하면 한 BSS의 AIFSN 변경이 전부에 반영된다 (cli.py가 같은 이유로 같은 일을 한다)."""
    cfg = build_config({
        "topology": {"layout": "grid", "columns": 2},
        "bss": [
            {"num_sta": 4, "agile_mode": "high", "pedca_enabled": True},
            {"num_sta": 4, "agile_mode": "off", "pedca_enabled": False},
        ],
    })
    a, b = cfg.bss
    assert a.edca is not b.edca and a.pedca is not b.pedca and a.traffic is not b.traffic
    assert a.edca.aifsn["VO"] == 4 and b.edca.aifsn["VO"] == 2
    assert a.pedca.enabled and not b.pedca.enabled


def test_bss_0_only_pedca_is_expressible():
    """docs/PROMPT-gui.md B절이 요구하는 구성."""
    cfg = build_config({
        "topology": {"layout": "grid", "columns": 2},
        "bss": [{"pedca_enabled": True, "measured": True},
                {"pedca_enabled": False, "measured": False},
                {"pedca_enabled": False, "measured": False}],
    })
    assert [b.pedca.enabled for b in cfg.bss] == [True, False, False]
    assert [b.measured for b in cfg.bss] == [True, False, False]
    assert [b.bss_id for b in cfg.bss] == [0, 1, 2]


def test_paper_model_switches_gates_off():
    cfg = build_config({"bss": [{"paper_model": True}], "topology": {"layout": "single"}})
    p = cfg.bss[0].pedca
    assert not p.require_qsrc_gate and not p.randomize_ds_slot and not p.enforce_psrc_limit
    assert p.ds_duration == 63


def test_ideal_model_has_no_placement():
    """ideal에는 기하 배치가 없다 — 무시될 설정을 넣지 않는다."""
    cfg = build_config({"phy_model": "ideal", "bss": [{"num_sta": 5}]})
    assert cfg.bss[0].placement is None
    assert Simulator(cfg).topology is None


def test_num_hidden_is_dropped_for_geometric_models():
    """simple에서 num_hidden은 에러다 (배치에서 유도되므로). GUI가 미리 떨군다."""
    cfg = build_config({"phy_model": "simple", "num_hidden": 3,
                        "topology": {"layout": "single"}, "bss": [{"num_sta": 4}]})
    assert cfg.num_hidden == 0
    Simulator(cfg)   # 예외가 나면 안 된다


def test_num_hidden_survives_for_ideal():
    cfg = build_config({"phy_model": "ideal", "num_hidden": 2, "bss": [{"num_sta": 6}]})
    assert cfg.num_hidden == 2


@pytest.mark.parametrize("spec,message", [
    ({"phy_model": "quantum"}, "phy_model"),
    ({"bss": [{"placement": "spiral"}]}, "placement"),
    ({"topology": {"layout": "hex"}}, "layout"),
    ({"bss": []}, "bss"),
    ({"bss": [{"num_vo": 9, "num_sta": 4}]}, "num_vo"),
    ({"topology": {"layout": "single"}, "bss": [{}, {}]}, "single"),
])
def test_bad_spec_raises_spec_error(spec, message):
    with pytest.raises(SpecError) as exc:
        build_config(spec)
    assert message in str(exc.value)


def test_standard_warnings_report_instead_of_blocking():
    """AGILE LOW는 표준 인코딩 밖이지만 연구용으로 쓴다 — 막지 않고 알린다."""
    cfg = build_config({"bss": [{"agile_mode": "low"}], "topology": {"layout": "single"}})
    warnings = standard_warnings(cfg)
    assert any("reserved" in w for w in warnings)
    assert cfg.bss[0].agile_mode is AgileMode.LOW


def test_cell_radii_follow_placement_kind():
    assert cell_radii({"bss": [{"cell_radius_m": 12.0}]})[0] == 12.0
    assert cell_radii({"bss": [{"placement": "uniform_square", "side_m": 10}]}) == {}


def test_spec_is_json_serialisable():
    """명세를 저장하면 그 실행을 그대로 되살릴 수 있어야 한다."""
    import json

    spec = normalise_spec({"seed": 3})
    assert json.loads(json.dumps(spec)) == spec


@pytest.mark.parametrize("preset", PRESETS, ids=[p["id"] for p in PRESETS])
def test_every_preset_builds_and_starts(preset):
    """프리셋이 깨져 있으면 UI의 첫 클릭에서 터진다."""
    cfg = build_config(preset["spec"])
    sim = Simulator(cfg)
    sim.run_until(2_000)
    assert sim.clock == 2_000


def test_simulator_does_not_depend_on_the_gui():
    """**하드 제약**: `import pedca_sim`이 GUI 패키지를 끌어오면 안 된다.

    의존은 한 방향이다 (pedca_gui -> pedca_sim). 반대로 새면 시뮬레이터를 쓰는
    쪽이 GUI 코드의 변경에 영향을 받게 된다.
    """
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, "-c",
         "import sys, pedca_sim, pedca_sim.cli, pedca_sim.agent;"
         "print([m for m in sys.modules if m.startswith('pedca_gui')])"],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "[]", out.stdout


# ======================================================================
# 2026-09-22 — 부록 1·3으로 늘어난 손잡이
#
# 규칙 하나가 이 절 전부를 지배한다: **키를 빼면 시뮬레이터 기본값**이어야 한다.
# GUI가 값을 발명하면 "GUI로 돌린 실행"과 "SimConfig() 기본"이 조용히 갈라지고,
# 그 차이는 결과를 다 뽑은 뒤에야 보인다.
# ======================================================================
IDEAL = {"phy_model": "ideal", "topology": {"layout": "single"}}


def _bss(update=None, **top):
    """BSS 하나짜리 ideal 설정. 배치 계산을 피해 빠르게 돈다."""
    item = {"num_sta": 6, "num_vo": 3, "num_pedca": 1}
    item.update(update or {})
    return build_config(dict(IDEAL, bss=[item], **top))


def test_omitted_keys_fall_back_to_simulator_defaults():
    from pedca_sim.config import EdcaConfig, TimingConfig, TrafficConfig

    cfg = _bss()
    b = cfg.bss[0]
    assert b.edca == EdcaConfig() and b.traffic == TrafficConfig()
    assert b.ap_edca is None
    assert b.flows == () and b.vo_flows == () and b.downlink_vo_flows == ()
    assert cfg.timing == TimingConfig()
    assert not cfg.phy.legacy_self_eifs
    assert not cfg.phy.legacy_lock_without_preamble
    assert not cfg.phy.legacy_blind_tail_eifs
    # strict는 GUI 기본이 False다 — 막는 대신 standard_warnings로 알린다.
    assert cfg.strict_standard is False


def test_edca_mac_fields_reach_the_config():
    """부록 1의 "지금 반영할 것" 다섯 (lifetime·BA·버퍼·다중 교환·sharing)."""
    cfg = _bss({"edca": {
        "msdu_lifetime_us": {"VO": 512_000},
        "block_ack_acs": ["VO"],
        "ba_buffer_size": 64,
        "multi_exchange": True,
        "txop_sharing": True,
    }})
    e = cfg.bss[0].edca
    assert e.msdu_lifetime_us == {"VO": 512_000}
    assert e.block_ack_acs == frozenset({"VO"})
    assert e.ba_buffer_size == 64
    assert e.multi_exchange and e.txop_sharing


@pytest.mark.parametrize("bss_spec,needle", [
    # 의존관계 검증은 전부 config가 한다 — GUI는 그 메시지를 실어 나른다.
    ({"edca": {"block_ack_acs": ["VO"]}}, "msdu_lifetime_us"),
    ({"edca": {"multi_exchange": True}}, "block_ack_acs"),
    ({"edca": {"txop_sharing": True}}, "multi_exchange"),
    ({"edca": {"ba_buffer_size": 999}}, "1..256"),
    ({"edca": {"block_ack_acs": ["VI"], "msdu_lifetime_us": {"VI": 1000}}}, "AC_VI"),
    # AC별 테이블의 부분 dict는 거부된다 (KeyError를 설정 시점으로 끌어올린 검사).
    ({"edca": {"cwmax": {"BE": 63}}}, "네 AC"),
    ({"ap_edca": {"cwmin": {"VO": 7}}}, "네 AC"),
    # txop_limit_random
    ({"edca": {"txop_limit_random": {"BE": [5000, 1500]}}}, "상한이 하한보다"),
    ({"edca": {"txop_limit_random": {"BE": [0, 5000]}}}, "양수"),
    ({"edca": {"txop_limit_random": {"VI": [1500, 5000]}}}, "읽지 않는다"),
    # 오타는 조용히 무시하지 않는다
    ({"edca": {"block_ack_ac": ["VO"]}}, "모르는 필드"),
    ({"traffic": {"full_buffer_ac": ["BE"]}}, "모르는 필드"),
    ({"edca": {"msdu_lifetime_us": {"XX": 1000}}}, "AC가 아니다"),
])
def test_config_validation_surfaces_as_spec_error(bss_spec, needle):
    with pytest.raises(SpecError) as exc:
        _bss(bss_spec)
    assert needle in str(exc.value), str(exc.value)


def test_txop_limit_random_bounds_must_be_integers():
    """추첨이 `random.randint`이라 float 경계는 첫 TXOP에서 TypeError가 된다."""
    with pytest.raises(SpecError) as exc:
        _bss({"edca": {"txop_limit_random": {"BE": [1500.5, 5000]}}})
    assert "정수" in str(exc.value)


def test_txop_limit_random_with_a_sink_is_accepted():
    cfg = _bss({"edca": {"txop_limit_random": {"BE": [1_500, 5_000]}}})
    assert cfg.bss[0].edca.txop_limit_random == {"BE": (1_500, 5_000)}


def test_ap_edca_is_a_whole_config_not_a_patch():
    """`ap_edca`는 EdcaConfig 통째 교체다 — `edca`의 값이 넘어가지 않는다 (GUIDE 5c)."""
    from pedca_sim.config import EdcaConfig

    cfg = _bss({
        "edca": {"txop_limit_random": {"BE": [1_500, 5_000]}},
        "ap_edca": {"cwmax": dict(EdcaConfig().cwmax, BE=63)},
    })
    ap = cfg.bss[0].ap_edca
    assert ap is not None and ap.cwmax["BE"] == 63
    assert ap.txop_limit_random == {}          # AP에는 따로 줘야 한다
    assert cfg.bss[0].edca.txop_limit_random == {"BE": (1_500, 5_000)}


def test_ap_edca_null_means_ap_shares_the_bss_edca():
    assert _bss({"ap_edca": None}).bss[0].ap_edca is None


def test_flow_editor_builds_both_flow_kinds():
    from pedca_sim.traffic import CbrFlow, UniformPeriodFlow

    cfg = _bss({
        "flows": [{"kind": "cbr", "ac": "VO", "period_us": 1_000,
                   "msdu_bytes": 500, "start_offset_us": 7, "dither": True}],
        "vo_flows": [{"kind": "uniform_period", "ac": "VO", "period_min_us": 10_000,
                      "period_max_us": 22_000, "msdu_bytes": 1_600}],
        "downlink_vo_flows": [{"kind": "cbr", "ac": "VO", "period_us": 5_000,
                               "msdu_bytes": 160}],
    })
    b = cfg.bss[0]
    assert b.flows == (CbrFlow(ac="VO", period_us=1_000, msdu_bytes=500,
                              start_offset_us=7, dither=True),)
    assert b.vo_flows == (UniformPeriodFlow(ac="VO", period_min_us=10_000,
                                           period_max_us=22_000, msdu_bytes=1_600),)
    # 기본값을 발명하지 않는다: CbrFlow는 dither off, UniformPeriodFlow는 on.
    assert b.downlink_vo_flows[0].dither is False
    assert b.vo_flows[0].dither is True and b.vo_flows[0].split_bytes == 1500


def test_flow_split_bytes_null_means_no_split():
    """`null`은 '미지정'이 아니라 **분할 없음**이다 (기본 1500과 달라야 한다)."""
    cfg = _bss({"vo_flows": [{"kind": "uniform_period", "ac": "VO",
                              "period_min_us": 10_000, "period_max_us": 22_000,
                              "msdu_bytes": 16_000, "split_bytes": None}]})
    assert cfg.bss[0].vo_flows[0].split_bytes is None


@pytest.mark.parametrize("flow,needle", [
    ({"kind": "cbr", "period_us": 1_000, "msdu_bytes": 500}, "필수"),
    ({"kind": "uniform_period", "ac": "VO"}, "period_min_us"),
    ({"kind": "poisson", "ac": "VO"}, "모르는 플로우"),
    ({"kind": "cbr", "ac": "XX", "period_us": 1, "msdu_bytes": 1}, "AC가 아니다"),
    ({"kind": "cbr", "ac": "VO", "period_us": 0, "msdu_bytes": 1}, "양수"),
    ({"kind": "uniform_period", "ac": "VO", "period_min_us": 22_000,
      "period_max_us": 10_000, "msdu_bytes": 1}, "period_max_us"),
])
def test_bad_flow_is_a_spec_error(flow, needle):
    with pytest.raises(SpecError) as exc:
        _bss({"flows": [flow]})
    assert needle in str(exc.value), str(exc.value)


def test_traffic_role_switches():
    cfg = _bss({
        "vo_flows": [{"kind": "cbr", "ac": "VO", "period_us": 10_000,
                      "msdu_bytes": 1_600}],
        "traffic": {"full_buffer_acs": ["BE"], "full_buffer_on_vo_stas": False,
                    "full_buffer_with_flows": True,
                    "downlink_full_buffer_acs": ["BE"]},
    })
    t = cfg.bss[0].traffic
    assert t.full_buffer_acs == ("BE",) and t.downlink_full_buffer_acs == ("BE",)
    assert t.full_buffer_with_flows and not t.full_buffer_on_vo_stas


def test_empty_full_buffer_acs_survives():
    """빈 목록은 '미지정'이 아니라 **배경 트래픽 없음**이다 (0932 프리셋이 쓴다)."""
    assert _bss({"traffic": {"full_buffer_acs": []}}).bss[0].traffic.full_buffer_acs == ()


def test_pedca_d20_knobs():
    """부록 3의 D2.0 손잡이. 평평한 키는 P-EDCA 것이다."""
    cfg = _bss({"qsrc_threshold": 1, "psrc_threshold": 4, "cwds": 2,
                "ds_duration": 97, "enforce_psrc_limit": False,
                "require_qsrc_gate": False, "randomize_ds_slot": False})
    p = cfg.bss[0].pedca
    assert (p.qsrc_threshold, p.psrc_threshold, p.cwds, p.ds_duration) == (1, 4, 2, 97)
    assert not p.enforce_psrc_limit and not p.require_qsrc_gate
    assert not p.randomize_ds_slot


def test_compat_flags_are_reported_as_warnings():
    """세 플래그는 표준 근거가 없고 지문을 바꾼다 — 켜져 있으면 알린다 (GUIDE §9)."""
    cfg = build_config(dict(IDEAL, bss=[{"num_sta": 4}], phy={
        "legacy_self_eifs": True, "legacy_lock_without_preamble": True,
        "legacy_blind_tail_eifs": True}))
    assert cfg.phy.legacy_self_eifs and cfg.phy.legacy_blind_tail_eifs
    assert cfg.phy.legacy_lock_without_preamble
    warned = standard_warnings(cfg)
    assert len([w for w in warned if "호환 플래그" in w]) == 3
    assert all("표준 근거 없음" in w for w in warned if "호환 플래그" in w)


def test_strict_standard_blocks_when_asked():
    """기본은 알리고 지나가지만, 명세가 true를 주면 시뮬레이터가 막는다."""
    assert any("CWds" in w for w in standard_warnings(_bss({"cwds": 3})))
    with pytest.raises(SpecError) as exc:
        _bss({"cwds": 3}, strict_standard=True)
    assert "CWds" in str(exc.value)


def test_timing_can_reproduce_the_0932_sifs():
    """0932r2는 aSIFSTime 16 us다 (우리 기본은 13)."""
    assert _bss({}, timing={"sifs_time": 16}).timing.sifs_time == 16


def test_clustered_placement_builds():
    """`Clustered`의 반경 필드는 `area_radius_m`이다 — 이름을 옮겨 준다."""
    from pedca_sim.placement import Clustered

    cfg = build_config({"phy_model": "simple", "topology": {"layout": "single"},
                        "bss": [{"num_sta": 8, "placement": "clustered",
                                 "clusters": 3, "cell_radius_m": 9.0}]})
    place = cfg.bss[0].placement
    assert isinstance(place, Clustered)
    assert place.clusters == 3 and place.area_radius_m == 9.0
    assert cell_radii({"bss": [{"placement": "clustered", "cell_radius_m": 9.0}]}) == {0: 9.0}
    Simulator(cfg)   # 배치가 실제로 만들어진다


def test_rts_cts_is_carried_but_unwired():
    """GUIDE §4: 필드만 있고 코드가 읽지 않는다. UI가 그렇게 표시한다."""
    assert _bss({}, rts_cts=False).rts_cts is False


# ----------------------------------------------------------------------
# 역전개 — 프리셋을 폼에 되읽는다
# ----------------------------------------------------------------------
def _preset_configs():
    from pedca_sim.scenarios import intel_1144_config, tgbn_0932_config

    return {
        "0932-A-pedca": tgbn_0932_config("A", 5e6, pedca=True, seed=1,
                                         sim_time_us=200_000),
        "0932-B-eht": tgbn_0932_config("B", 1e7, pedca=False, seed=3,
                                       sim_time_us=200_000),
        "1144-main": intel_1144_config(8, 1_600, pedca=True, seed=2,
                                       sim_time_us=200_000),
        "1144-calibration": intel_1144_config(
            16, 16_000, pedca=False, seed=1, sim_time_us=200_000,
            bandwidth_mhz=20, qsrc_threshold=1, enforce_psrc_limit=False),
    }


@pytest.mark.parametrize("name", sorted(_preset_configs()))
def test_preset_round_trips_through_the_spec(name):
    """**왕복이 계약이다.** 프리셋을 폼에 역전개해 사용자가 고칠 수 있어야 하므로,
    되읽은 명세가 같은 실행을 줘야 한다. `config_summary()`로 고정한다 —
    dataclass 비교로는 빠뜨린 필드를 못 잡는다."""
    import json

    cfg = _preset_configs()[name]
    spec = spec_from_config(cfg)
    assert json.loads(json.dumps(spec)) == spec     # 명세는 저장 가능해야 한다
    back = build_config(spec)
    assert Simulator(back).config_summary() == Simulator(cfg).config_summary()
    for i, (a, b) in enumerate(zip(cfg.bss, back.bss)):
        assert a.edca == b.edca, i
        assert a.pedca == b.pedca, i
        assert a.traffic == b.traffic, i
        assert a.ap_edca == b.ap_edca, i
        assert (a.flows, a.vo_flows, a.downlink_vo_flows) == (
            b.flows, b.vo_flows, b.downlink_vo_flows), i
    assert back.timing == cfg.timing and back.phy == cfg.phy
    assert back.strict_standard == cfg.strict_standard


def test_spec_from_config_round_trips_the_default_spec():
    cfg = build_config(None)
    assert Simulator(build_config(spec_from_config(cfg))).config_summary() == \
        Simulator(cfg).config_summary()


def test_spec_from_config_refuses_a_flow_it_cannot_express():
    """커스텀 `FlowSource`는 폼에 그릴 수 없다 — 조용히 떨구지 않고 말한다."""
    import dataclasses

    @dataclasses.dataclass(frozen=True)
    class WeirdFlow:
        ac: str = "VO"

        def next_arrivals(self, now, rng):
            return []

    cfg = _bss({})
    cfg.bss[0].flows = (WeirdFlow(),)
    with pytest.raises(SpecError) as exc:
        spec_from_config(cfg)
    assert "WeirdFlow" in str(exc.value)
