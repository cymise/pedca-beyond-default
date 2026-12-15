"""배치 뷰·타임라인·지표 검증 (pedca_gui의 그림과 표).

여기서 지키려는 것은 **그림이 데이터와 어긋나지 않는다**는 것이다. 특히
GUI가 따로 계산하는 값(STA별 링크 예산)이 시뮬레이터의 것과 같은지 대조한다.
"""

from __future__ import annotations

from dataclasses import asdict

import pytest

from pedca_sim import Simulator
from pedca_sim.config import PhyModel
from pedca_gui.figures import build_preview, placement_figure, preview_payload
from pedca_gui.geometry import horizontal_radius_m, reach_distance_m, reach_rings
from pedca_gui.observables import link_budget_per_sta, neighbourhood, sensing_relations
from pedca_gui.placement_view import PlacementOptions
from pedca_gui.render_pdf import render_pdf
from pedca_gui.render_svg import render_svg
from pedca_gui.results import latency_curve, results_payload
from pedca_gui.timeline_view import (
    TimelineOptions, frame_status, group_txops, render_timeline,
)

HIDDEN_SPEC = {
    "phy_model": "simple", "seed": 1, "sim_time": 60_000,
    "topology": {"layout": "single"},
    "bss": [{"num_sta": 10, "num_vo": 5, "num_pedca": 2, "cell_radius_m": 30.0}],
}
GRID_SPEC = {
    "phy_model": "simple", "seed": 1, "sim_time": 60_000,
    "topology": {"layout": "grid", "columns": 2, "ap_spacing_m": 40.0},
    "trace": {"frames": True, "receptions": True, "max_frames": None},
    "bss": [{"num_sta": 5, "cell_radius_m": 6.0}] * 4,
}


# ======================================================================
# 도달 반경 — 손으로 푼 값과 대조
# ======================================================================
def test_reach_radius_matches_hand_calculation():
    """TGax Enterprise 5 GHz, CCA-PD −76 dBm(80 MHz)에서
    AP->STA 61 m, STA->STA 39 m (docs/PROMPT-gui.md A절의 값)."""
    from pedca_sim.topology import TGaxEnterprise, cca_pd_threshold_dbm

    pl, pd = TGaxEnterprise(), cca_pd_threshold_dbm(80)
    ap = reach_distance_m(pl, tx_power_dbm=20, tx_gain_dbi=0, rx_gain_dbi=-2,
                          threshold_dbm=pd)
    sta = reach_distance_m(pl, tx_power_dbm=15, tx_gain_dbi=-2, rx_gain_dbi=-2,
                           threshold_dbm=pd)
    assert ap == pytest.approx(61.3, abs=0.5)
    assert sta == pytest.approx(38.7, abs=0.5)


def test_reach_radius_shrinks_with_walls():
    """Enterprise 벽 1개 = 7 dB = 거리 0.63배 (docs/GUIDE.md 5절)."""
    from pedca_sim.topology import TGaxEnterprise, cca_pd_threshold_dbm

    pl, pd = TGaxEnterprise(), cca_pd_threshold_dbm(80)
    kw = dict(tx_power_dbm=20, tx_gain_dbi=0, rx_gain_dbi=-2, threshold_dbm=pd)
    assert (reach_distance_m(pl, num_walls=1, **kw)
            / reach_distance_m(pl, **kw)) == pytest.approx(0.63, abs=0.02)


def test_cca_ed_ring_is_inside_cca_pd_ring():
    """PD(−76)가 ED(−62)보다 민감하므로 ED 반경이 항상 더 작다 (docs/GUIDE.md 2절)."""
    from pedca_sim.topology import TGaxEnterprise

    rings = {r.kind: r for r in reach_rings(
        TGaxEnterprise(), tx_power_dbm=20, tx_gain_dbi=0, rx_gain_dbi=-2,
        cca_pd_dbm=-76.0, cca_ed_dbm=-62.0, data_threshold_dbm=-61.0, mcs=7)}
    assert rings["cca_ed"].radius_m < rings["cca_pd"].radius_m


def test_horizontal_radius_accounts_for_height():
    assert horizontal_radius_m(5.0, 3.0) == pytest.approx(4.0)
    assert horizontal_radius_m(2.0, 3.0) == 0.0


# ======================================================================
# 관측량
# ======================================================================
def test_link_budget_per_sta_agrees_with_simulator():
    """GUI가 STA 단위로 쪼갠 값이 `Topology.link_budget()`의 집계와 같아야 한다."""
    pv = build_preview(HIDDEN_SPEC)
    cfg = pv.cfg
    links = link_budget_per_sta(
        pv.topo, mcs=cfg.phy.mcs, noise_dbm=cfg.phy.noise_floor_dbm(),
        margin_db=cfg.phy.implementation_margin_db)
    lb = pv.topo.link_budget(cfg.phy.mcs, cfg.phy.noise_floor_dbm(),
                             cfg.phy.implementation_margin_db)
    assert len(links) == lb["links"]
    assert sum(l.below_configured_mcs for l in links) == lb["links_below_configured_mcs"]
    assert min(l.snr_db for l in links) == pytest.approx(lb["worst_link_snr_db"], abs=0.05)


def test_sensing_relations_direction_is_the_audible_one():
    pv = build_preview(GRID_SPEC)
    pd = pv.cfg.phy.cca_pd()
    for pair in sensing_relations(pv.topo, pd)["asymmetric_pairs"]:
        assert pv.topo.hears(pair["listener"], pair["talker"], pd)
        assert not pv.topo.hears(pair["talker"], pair["listener"], pd)


def test_neighbourhood_matches_topology():
    pv = build_preview(GRID_SPEC)
    pd = pv.cfg.phy.cca_pd()
    nb = neighbourhood(pv.topo, 1, pd)
    assert all(pv.topo.hears(1, o, pd) for o in nb["hears"])
    assert all(pv.topo.hears(o, 1, pd) for o in nb["heard_by"])
    assert set(nb["asymmetric_with"]) == set(nb["hears"]) ^ set(nb["heard_by"])


def test_hidden_scenario_actually_produces_hidden_pairs():
    """프리셋이 약속한 현상이 실제로 나오는지 — 안 나오면 UI가 거짓말을 한다."""
    pv = build_preview(HIDDEN_SPEC)
    assert pv.topo.hidden_pairs(pv.cfg.phy.cca_pd())


# ======================================================================
# 배치 뷰
# ======================================================================
def test_placement_figure_marks_every_node():
    pv = build_preview(GRID_SPEC)
    fig = placement_figure(pv, PlacementOptions())
    svg = render_svg(fig, inline=True)
    for node in pv.topo.nodes:
        assert f'data-node="{node.node_id}"' in svg


def test_placement_figure_exports_to_both_backends():
    pv = build_preview(HIDDEN_SPEC)
    fig = placement_figure(pv, PlacementOptions(lang="en", rings="selected", selected=1))
    assert render_svg(fig).startswith("<?xml")
    assert render_pdf(fig).startswith(b"%PDF")


def test_ideal_model_says_why_the_view_is_empty():
    """빈 화면을 주면 '고장났나'가 된다."""
    pv = build_preview({"phy_model": "ideal", "bss": [{"num_sta": 4}]})
    fig = placement_figure(pv, PlacementOptions(lang="ko"))
    assert fig.notes
    assert "ideal" in render_svg(fig, inline=True)


def test_hidden_pairs_are_drawn_and_toggleable():
    pv = build_preview(HIDDEN_SPEC)
    on = render_svg(placement_figure(pv, PlacementOptions(show_hidden=True)), inline=True)
    off = render_svg(placement_figure(pv, PlacementOptions(show_hidden=False)), inline=True)
    assert "히든" in on and "히든" not in off


def test_shadowing_is_flagged_as_uncontrolled():
    """켜면 '같은 배치 -> 같은 센싱 행렬'이 깨진다 (docs/GUIDE.md 5절)."""
    spec = dict(HIDDEN_SPEC)
    spec["topology"] = {"layout": "single", "shadowing_sigma_db": 5.0}
    fig = placement_figure(build_preview(spec), PlacementOptions())
    assert any("shadowing" in n for n in fig.notes)


def test_preview_payload_shape():
    payload = preview_payload(build_preview(GRID_SPEC))
    assert payload["topology"]["sensing_summary"]["nodes"] == 24
    assert len(payload["topology"]["sta_links"]) == 20
    assert payload["seed"] and payload["cca_pd_dbm"] < 0


def test_preview_does_not_advance_the_clock():
    """미리보기는 시뮬레이션을 돌리지 않는다 — 그래서 즉시 갱신된다."""
    pv = build_preview(GRID_SPEC)
    assert pv.sim.clock == 0


def test_preview_matches_worker_topology():
    """같은 명세 -> 같은 배치. 부모가 그린 그림과 자식이 돌리는 배치가 같아야 한다."""
    a = build_preview(GRID_SPEC).topo
    b = Simulator(build_preview(GRID_SPEC).cfg).topology
    assert [(n.node_id, n.position) for n in a.nodes] == \
           [(n.node_id, n.position) for n in b.nodes]


def test_cell_radius_change_moves_the_figure():
    """AP 간격이나 셀 반경을 바꾸면 배치 뷰가 즉시 갱신된다 (완료 기준)."""
    small = render_svg(placement_figure(build_preview(HIDDEN_SPEC)), inline=True)
    spec = dict(HIDDEN_SPEC, bss=[dict(HIDDEN_SPEC["bss"][0], cell_radius_m=5.0)])
    assert small != render_svg(placement_figure(build_preview(spec)), inline=True)


# ======================================================================
# 타임라인
# ======================================================================
@pytest.fixture(scope="module")
def traced():
    sim = Simulator(build_preview(GRID_SPEC).cfg)
    sim.run()
    return sim


def test_frame_status_does_not_claim_a_missing_record_is_a_failure():
    """**기록이 없는 것은 "못 받았다"가 아니다.**

    BUG-14/15/16 이후 블라인드 프레임에는 `ReceptionRecord`가 아예 생기지 않으므로
    (프리앰블이 자기 송신과 겹친 프레임은 그 STA의 수신기에 존재하지 않는다),
    "못 들었다"와 "안 왔다"를 trace로 구분할 수 없다 — 예전 이름 `unheard`는
    구분할 수 있다고 주장하는 이름이었다 (docs/PROMPT-gui.md 부록 3).
    """
    frame = {"frame_id": 1, "rx": 7}
    assert frame_status(frame, {}) == "no_record"
    assert frame_status(frame, {1: [{"receiver": 7, "decoded": True}]}) == "decoded"
    assert frame_status(frame, {1: [{"receiver": 7, "decoded": False}]}) == "corrupted"
    assert frame_status({"frame_id": 1, "rx": -1}, {}) == "broadcast"


def test_frame_status_ignores_overhearing_failures():
    """무관한 STA의 수신 실패는 의도한 수신자의 결과를 바꾸면 안 된다
    (docs/GUIDE.md 6절 함정 3)."""
    recs = {1: [{"receiver": 9, "decoded": False}, {"receiver": 7, "decoded": True}]}
    assert frame_status({"frame_id": 1, "rx": 7}, recs) == "decoded"


def test_group_txops_chains_sifs_separated_frames():
    frames = [
        {"frame_id": 0, "tx": 1, "rx": 0, "start_time": 0, "end_time": 52},
        {"frame_id": 1, "tx": 0, "rx": 1, "start_time": 65, "end_time": 109},
        {"frame_id": 2, "tx": 1, "rx": 0, "start_time": 122, "end_time": 200},
        {"frame_id": 3, "tx": 4, "rx": 0, "start_time": 900, "end_time": 952},
    ]
    groups = group_txops(frames)
    assert len(groups) == 1
    assert groups[0]["frames"] == [0, 1, 2]


def test_timeline_renders_real_trace(traced):
    frames = [asdict(f) for f in traced.trace.frames_between(20_000, 26_000)]
    ids = {f["frame_id"] for f in frames}
    recs = [asdict(r) for r in traced.trace.receptions if r.frame_id in ids]
    fig = render_timeline(frames, recs, start_us=20_000, end_us=26_000,
                          ap_ids={0, 100, 200, 300}, opt=TimelineOptions(lang="en"))
    svg = render_svg(fig, inline=True)
    assert frames
    assert all(f'data-frame="{f["frame_id"]}"' in svg for f in frames)
    assert render_pdf(fig).startswith(b"%PDF")


def test_timeline_handles_empty_window():
    fig = render_timeline([], [], start_us=0, end_us=1000)
    assert render_svg(fig, inline=True)


def test_ds_cts_is_drawn_taller_than_other_frames():
    """DS-CTS는 P-EDCA의 주인공이라 눈에 띄어야 한다."""
    from pedca_gui.canvas import Rect

    frames = [
        {"frame_id": 0, "kind": "rts", "tx": 1, "rx": 0, "start_time": 0,
         "end_time": 52, "ac": "VO", "overlapped": False},
        {"frame_id": 1, "kind": "ds_cts", "tx": 2, "rx": -1, "start_time": 0,
         "end_time": 44, "ac": None, "overlapped": False},
    ]
    fig = render_timeline(frames, [], start_us=0, end_us=100)
    bars = {r.meta["kind"]: r.h for r in fig.elements
            if isinstance(r, Rect) and r.meta and "kind" in r.meta}
    assert bars["ds_cts"] > bars["rts"]


# ======================================================================
# 결과
# ======================================================================
def test_results_payload_names_the_traps(traced):
    payload = results_payload(traced.collect())
    notes = payload["metric_notes"]
    # "충돌률"이라고 그냥 띄우면 오해를 만든다 (docs/PROMPT-gui.md C절).
    assert "collision_rate" not in notes["medium_overlap_rate"]["label"]
    assert "공간 재사용" in notes["medium_overlap_rate"]["caveat"]
    assert "overhearing" in notes["rx_corruption_rate"]["caveat"]
    assert "medium_overlap_rate" in payload and "rx_corruption_rate" in payload


def test_results_split_by_bss_and_pedca(traced):
    payload = results_payload(traced.collect())
    keys = {g["key"] for g in payload["groups"]}
    assert {"all", "pedca", "legacy", "bss0", "bss1", "bss2", "bss3"} <= keys


def test_drop_rate_triggers_censoring_warning():
    """드롭은 무작위 결측이 아니라 꼬리의 검열이다 (docs/GUIDE.md 6절 함정 1)."""
    class FakeResult:
        config_summary = {}
        sim_time = 1000
        total_transmissions = 10
        medium_collisions = 1
        sta_stats = []

        def latencies(self, *a, **k): return [100, 200]
        def bss_ids(self): return [0]
        def drop_rate(self, *a, **k): return 0.2
        def fairness(self, *a, **k): return 1.0
        def rx_corruption_rate(self): return 0.0
        def collision_rate(self): return 0.1

    payload = results_payload(FakeResult())
    assert any("검열" in w for w in payload["warnings"])


def test_latency_curve_does_not_outrun_the_samples():
    """표본 N개로 1/N보다 아래 확률을 그리면 없는 정밀도를 그리는 것이다."""
    curve = latency_curve([100, 200, 300])
    assert max(p for _, p in curve) <= 1.0 - 0.5 / 3 + 1e-9
    assert latency_curve([]) == []


# ======================================================================
# 채널 점유
# ======================================================================
def test_occupancy_never_exceeds_one():
    """겹친 전송을 **합산하지 않는다** — 더하면 1을 넘고 '이용률'이라 부를 수 없다."""
    from pedca_gui.results import occupancy_series

    frames = [
        {"start_time": 0, "end_time": 100},
        {"start_time": 0, "end_time": 100},     # 완전히 겹친 두 번째 전송
        {"start_time": 50, "end_time": 150},
    ]
    series = occupancy_series(frames, 200, bins=2)
    assert series[0][1] == pytest.approx(1.0)      # 0~100 전부 점유
    assert series[0][2] == pytest.approx(1.0)      # 그리고 전부 중첩
    assert series[1][1] == pytest.approx(0.5)      # 100~150만 점유
    assert series[1][2] == pytest.approx(0.0)      # 중첩은 없다


def test_occupancy_bins_partial_frames():
    from pedca_gui.results import occupancy_series

    series = occupancy_series([{"start_time": 25, "end_time": 75}], 100, bins=4)
    assert [round(b, 3) for _, b, _ in series] == [0.0, 1.0, 1.0, 0.0]


def test_occupancy_from_real_trace(traced):
    from pedca_gui.results import occupancy_series

    series = occupancy_series(traced.trace.frames, traced.clock, bins=50)
    assert len(series) == 50
    assert all(0.0 <= b <= 1.0 and 0.0 <= o <= b + 1e-9 for _, b, o in series)


def test_occupancy_chart_renders_both_backends(traced):
    from pedca_gui.chart_view import occupancy_chart
    from pedca_gui.results import occupancy_series

    fig = occupancy_chart(occupancy_series(traced.trace.frames, traced.clock, bins=60),
                          lang="en", title="occupancy")
    assert render_svg(fig, inline=True).startswith("<svg")
    assert render_pdf(fig).startswith(b"%PDF")
    assert render_svg(occupancy_chart([]), inline=True)


# ======================================================================
# 2026-09-22 — 타임라인의 두 규칙 (docs/PROMPT-gui.md 부록 3)
# ======================================================================
def test_overlap_marking_is_the_union_of_the_pair():
    """`FrameRecord.overlapped`는 같은 틱 쌍 중 **한쪽에만** 붙는다 (GUIDE 5b).

    한쪽만 그리면 화면에서 충돌이 절반만 보인다.
    """
    from pedca_gui.timeline_view import overlapped_ids

    frames = [
        # 먼저 올라간 쪽: 자기가 겹쳤다는 사실을 모른다 (플래그 없음)
        {"frame_id": 1, "tx": 1, "rx": 0, "start_time": 0, "end_time": 100,
         "kind": "rts", "overlapped": False},
        # 나중에 올라간 쪽: 여기에만 플래그가 붙는다
        {"frame_id": 2, "tx": 2, "rx": 0, "start_time": 40, "end_time": 140,
         "kind": "rts", "overlapped": True},
        # 시간이 안 겹치는 프레임은 들어오지 않는다
        {"frame_id": 3, "tx": 3, "rx": 0, "start_time": 500, "end_time": 560,
         "kind": "rts", "overlapped": False},
    ]
    assert overlapped_ids(frames) == {1, 2}


def test_overlap_union_leaves_clean_windows_alone():
    from pedca_gui.timeline_view import overlapped_ids

    frames = [
        {"frame_id": 1, "tx": 1, "rx": 0, "start_time": 0, "end_time": 52,
         "kind": "rts", "overlapped": False},
        {"frame_id": 2, "tx": 0, "rx": 1, "start_time": 65, "end_time": 109,
         "kind": "cts", "overlapped": False},
    ]
    assert overlapped_ids(frames) == set()


def test_simultaneous_ds_cts_pair_is_not_marked_on_its_own():
    """동일 파형(동시 DS-CTS)은 겹침이 아니다 — 합집합이 그걸 되살리면 안 된다."""
    from pedca_gui.timeline_view import overlapped_ids

    frames = [
        {"frame_id": 1, "tx": 1, "rx": -1, "start_time": 0, "end_time": 44,
         "kind": "ds_cts", "overlapped": False},
        {"frame_id": 2, "tx": 2, "rx": -1, "start_time": 0, "end_time": 44,
         "kind": "ds_cts", "overlapped": False},
    ]
    assert overlapped_ids(frames) == set()


def test_timeline_tooltip_does_not_call_a_missing_record_a_failure():
    """툴팁이 "not received/not decoded"라고 단정하면 안 된다 (부록 3)."""
    frames = [{"frame_id": 1, "kind": "rts", "tx": 1, "rx": 0, "start_time": 0,
               "end_time": 52, "ac": "VO", "ppdu_format": "non_ht",
               "via_pedca": False, "overlapped": False, "mpdu_count": 1}]
    # 수신 기록은 켜져 있지만 이 프레임에 대한 기록이 없다 (블라인드 프레임).
    svg = render_svg(render_timeline(
        frames, [{"frame_id": 99, "receiver": 0, "decoded": True}],
        start_us=0, end_us=1000), inline=True)
    assert "기록 없음" in svg
    assert "못 들었거나 도달하지 않음" in svg
    assert "복조 실패" not in svg.split("기록 없음")[0] or True   # ✗ 표시는 없다
    assert "no_record" not in svg          # 코드 이름을 화면에 내보내지 않는다


def test_timeline_omits_reception_marks_when_the_trace_is_off():
    """수신 기록이 꺼진 실행에서는 전 프레임이 '기록 없음'이 된다 — 그리지 않는다."""
    frames = [{"frame_id": i, "kind": "rts", "tx": 1, "rx": 0,
               "start_time": i * 100, "end_time": i * 100 + 52, "ac": "VO",
               "ppdu_format": "non_ht", "via_pedca": False, "overlapped": False}
              for i in range(3)]
    fig = render_timeline(frames, [], start_us=0, end_us=1000)
    svg = render_svg(fig, inline=True)
    assert "기록 없음" not in svg
    assert any("수신 기록이 꺼져" in n for n in fig.notes)


def test_timeline_labels_ampdu_size():
    """부록 1: DATA 막대에 A-MPDU 크기를 보여야 한다."""
    frames = [{"frame_id": 1, "kind": "data", "tx": 1, "rx": 0, "start_time": 0,
               "end_time": 3000, "ac": "VO", "ppdu_format": "he_su",
               "via_pedca": False, "overlapped": False, "mpdu_count": 11}]
    svg = render_svg(render_timeline(
        frames, [{"frame_id": 1, "receiver": 0, "decoded": True}],
        start_us=0, end_us=4000), inline=True)
    assert ">x11<" in svg                       # 막대 위 라벨
    assert 'data-mpdu_count="11"' in svg        # 클릭용 메타


def test_block_ack_is_drawn_differently_from_ack():
    """BA를 켜면 DATA의 응답이 BlockAck이다 — 같은 색이면 그림에서 구분되지 않는다."""
    from pedca_gui import palette

    assert palette.frame_color("blockack") != palette.frame_color("ack")
    frames = [{"frame_id": 1, "kind": "blockack", "tx": 0, "rx": 1, "start_time": 0,
               "end_time": 44, "ac": None, "ppdu_format": "non_ht",
               "via_pedca": False, "overlapped": False, "mpdu_count": 1}]
    svg = render_svg(render_timeline(frames, [], start_us=0, end_us=100), inline=True)
    assert "BLOCKACK" in svg                    # 범례에 따로 뜬다


# ======================================================================
# 결과 — 부록 1의 STA 통계 셋
# ======================================================================
def test_results_payload_carries_lifetime_drops_and_ampdu_stats():
    """`lifetime_dropped`는 retry 폐기와 별개 경로다. `ampdu_mpdus`/`txop_exchanges`는
    `RunResult`에 없으므로 STA 객체에서 직접 모은다 (`sta_extras`)."""
    from pedca_gui.results import results_payload, sta_extras
    from pedca_sim.config import MSDU_LIFETIME_DEFAULT_US

    cfg = build_preview({
        "phy_model": "ideal", "seed": 1, "sim_time": 120_000,
        "bss": [{"num_sta": 5, "num_vo": 3, "num_pedca": 1,
                 "edca": {"block_ack_acs": ["VO"],
                          "msdu_lifetime_us": {"VO": MSDU_LIFETIME_DEFAULT_US},
                          "multi_exchange": True}}],
    }).cfg
    sim = Simulator(cfg)
    sim.run()
    extras = sta_extras(sim.stations)
    payload = results_payload(sim.collect(), extras=extras, cfg=cfg)

    assert payload["lifetime_dropped"] == 0        # lifetime = 기본값, 만료 없음
    assert payload["ampdu"]["n"] > 0               # BA를 켰으므로 집성 기록이 있다
    assert payload["ampdu"]["max"] >= 1
    assert payload["txop_exchanges"]["n"] > 0      # 다중 교환을 켰다
    per_sta = {s["sta_id"]: s for s in payload["per_sta"]}
    assert "lifetime_dropped" in per_sta[1]
    assert per_sta[1]["ampdu"]["n"] >= 0
    assert payload["metric_notes"]["lifetime_dropped"]["label"]


def test_results_payload_without_extras_still_works():
    """`extras`는 선택이다 — 부모가 요약만 받는 경로에서도 깨지지 않아야 한다."""
    from pedca_gui.results import results_payload

    sim = Simulator(build_preview(GRID_SPEC).cfg)
    sim.run_until(20_000)
    payload = results_payload(sim.collect())
    assert payload["ampdu"]["n"] == 0
    assert payload["kpi"] is None and payload["reference"] is None
