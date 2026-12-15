"""세션(자식 프로세스)과 HTTP API 검증.

**시뮬레이션은 UI 스레드에서 돌면 안 된다** — CPU 바운드 단일 스레드이고 2 s
실행에 15~40 s가 걸린다. 여기서 보는 것은 그 분리가 실제로 되어 있고,
돌아가는 중에도 제어와 질의가 먹는가다.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from pedca_gui.scenario import DEFAULT_SPEC
from pedca_gui.server import make_server
from pedca_gui.session import Session, SessionError, SessionStore

SHORT = {
    "phy_model": "simple", "seed": 1, "sim_time": 40_000,
    "topology": {"layout": "single"},
    "trace": {"frames": True, "receptions": True, "max_frames": 50_000},
    "bss": [{"num_sta": 5, "num_vo": 3, "num_pedca": 1, "cell_radius_m": 6.0}],
}


def wait_until(predicate, timeout=60.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


# ======================================================================
# 세션
# ======================================================================
@pytest.fixture
def session():
    s = Session(SHORT)
    yield s
    s.close()


def test_session_runs_in_a_separate_process(session):
    import os

    assert session.process.pid != os.getpid()
    assert session.process.is_alive()


def test_run_to_completion(session):
    session.run()
    assert wait_until(lambda: session.snapshot().get("done")), session.snapshot()
    assert session.snapshot()["clock_us"] == SHORT["sim_time"]


def test_run_until_stops_at_the_deadline(session):
    session.run(until_us=10_000)
    assert wait_until(lambda: not session.snapshot()["running"])
    state = session.snapshot()
    assert state["clock_us"] == 10_000 and not state["done"]


def test_pause_stops_progress(session):
    session.run()
    assert wait_until(lambda: session.snapshot()["clock_us"] > 0)
    session.pause()
    assert wait_until(lambda: not session.snapshot()["running"])
    frozen = session.snapshot()["clock_us"]
    time.sleep(0.4)
    assert session.snapshot()["clock_us"] == frozen
    session.run()          # 재개된다
    assert wait_until(lambda: session.snapshot()["clock_us"] > frozen)


def test_step_advances_exactly(session):
    session.step(3_000)
    assert wait_until(lambda: session.snapshot()["clock_us"] == 3_000)
    session.step(1_000)
    assert wait_until(lambda: session.snapshot()["clock_us"] == 4_000)


def test_results_query_while_paused(session):
    session.run(until_us=20_000)
    assert wait_until(lambda: not session.snapshot()["running"])
    payload = session.query("results")["results"]
    assert payload["sim_time_us"] == 20_000
    assert any(g["key"] == "pedca" for g in payload["groups"])


def test_timeline_query_returns_only_the_window(session):
    session.run()
    assert wait_until(lambda: session.snapshot().get("done"))
    data = session.query("timeline", start_us=10_000, end_us=15_000)
    assert data["trace_enabled"]
    assert all(f["start_time"] < 15_000 and f["end_time"] > 10_000 for f in data["frames"])
    ids = {f["frame_id"] for f in data["frames"]}
    assert {r["frame_id"] for r in data["receptions"]} <= ids


def test_timeline_limit_is_reported_not_silent(session):
    session.run()
    assert wait_until(lambda: session.snapshot().get("done"))
    data = session.query("timeline", start_us=0, end_us=SHORT["sim_time"], limit=3)
    assert len(data["frames"]) == 3 and data["clipped"] is True


def test_query_works_while_running(session):
    """돌아가는 중에도 화면이 갱신되어야 한다 (진행 표시의 전제)."""
    session.run()
    payload = session.query("state", timeout=20.0)
    assert payload["clock_us"] >= 0
    session.pause()


def test_bad_spec_reports_error_instead_of_hanging():
    s = Session({"phy_model": "simple", "topology": {"layout": "single"},
                 "bss": [{"num_sta": 4}, {"num_sta": 4}]})
    try:
        assert wait_until(lambda: s.error is not None, timeout=20.0)
        assert "single" in s.error["message"]
    finally:
        s.close()


def test_closed_session_rejects_commands(session):
    session.close()
    with pytest.raises(SessionError):
        session.run()


def test_store_evicts_oldest_beyond_the_cap():
    store = SessionStore(max_sessions=2)
    try:
        a = store.create(SHORT)
        time.sleep(0.01)
        b = store.create(SHORT)
        time.sleep(0.01)
        c = store.create(SHORT)
        assert wait_until(lambda: not a.process.is_alive(), timeout=10.0)
        assert {s["session_id"] for s in store.list()} == {b.id, c.id}
    finally:
        store.close_all()


# ======================================================================
# HTTP
# ======================================================================
@pytest.fixture(scope="module")
def server():
    srv = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    host, port = srv.server_address[:2]
    yield f"http://{host}:{port}"
    srv.shutdown()
    srv.server_close()


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=60) as r:
        return r.status, r.read(), r.headers


def post(base, path, payload):
    req = urllib.request.Request(
        base + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.read(), r.headers


def test_index_and_static_are_served(server):
    status, body, _ = get(server, "/")
    assert status == 200 and b"P-EDCA-SIM" in body
    assert get(server, "/static/app.js")[0] == 200
    assert get(server, "/static/style.css")[0] == 200


def test_static_path_traversal_is_blocked(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        get(server, "/static/../../pedca_sim/simulator.py")
    assert exc.value.code == 404


def test_defaults_include_presets(server):
    data = json.loads(get(server, "/api/defaults")[1])
    assert data["spec"] == DEFAULT_SPEC
    assert [p["id"] for p in data["presets"]]


def test_preview_returns_svg_and_tables(server):
    status, body, _ = post(server, "/api/preview", {"spec": SHORT})
    data = json.loads(body)
    assert status == 200
    assert data["svg"].startswith("<svg")
    assert data["topology"]["sensing_summary"]["nodes"] == 6
    assert len(data["topology"]["sta_links"]) == 5


def test_bad_spec_is_400_not_500(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(server, "/api/preview", {"spec": {"phy_model": "quantum"}})
    assert exc.value.code == 400
    assert "phy_model" in json.loads(exc.value.read())["error"]


def test_figure_export_svg_and_pdf(server):
    for fmt, magic, ctype in (("svg", b"<?xml", "image/svg+xml"),
                              ("pdf", b"%PDF", "application/pdf")):
        status, body, headers = post(
            server, f"/api/figure?format={fmt}",
            {"kind": "placement", "spec": SHORT, "options": {"rings": "aps"}})
        assert status == 200 and body.startswith(magic)
        assert headers["Content-Type"] == ctype
        assert "attachment" in headers["Content-Disposition"]


def test_pdf_export_forces_latin_labels(server):
    """표준 14폰트에는 한글이 없다 — PDF는 영문 라벨로 고정한다."""
    body = post(server, "/api/figure?format=pdf",
                {"kind": "placement", "spec": SHORT, "options": {"lang": "ko"}})[1]
    assert body.startswith(b"%PDF")
    assert "히든".encode("utf-8") not in body


def test_unknown_format_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(server, "/api/figure?format=eps", {"kind": "placement", "spec": SHORT})
    assert exc.value.code == 400


def test_session_lifecycle_over_http(server):
    created = json.loads(post(server, "/api/session", {"spec": SHORT})[1])
    sid = created["session_id"]
    assert created["sim_time_us"] == SHORT["sim_time"]
    assert created["ap_ids"] == [0]
    try:
        post(server, f"/api/session/{sid}/control", {"action": "run"})
        assert wait_until(
            lambda: json.loads(get(server, f"/api/session/{sid}/state")[1]).get("done"),
            timeout=90.0)

        results = json.loads(get(server, f"/api/session/{sid}/results?chart=1")[1])
        assert results["results"]["groups"]
        assert results["chart_svg"].startswith("<svg")

        timeline = json.loads(
            get(server, f"/api/session/{sid}/timeline?start_us=0&end_us=5000&svg=1")[1])
        assert timeline["svg"].startswith("<svg")
    finally:
        req = urllib.request.Request(f"{server}/api/session/{sid}", method="DELETE")
        with urllib.request.urlopen(req, timeout=30) as r:
            assert r.status == 200


def test_unknown_session_is_409(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        get(server, "/api/session/deadbeef/state")
    assert exc.value.code == 409


def test_unknown_route_is_404(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        get(server, "/api/nope")
    assert exc.value.code == 404


# ======================================================================
# 2026-09-22 — 폼 메타와 시나리오 프리셋 엔드포인트
# ======================================================================
def test_defaults_carry_the_form_metadata(server):
    """브라우저가 AC 목록·EdcaConfig 기본값을 자기 코드에 적어 두면 시뮬레이터가
    바뀔 때 조용히 갈라진다 — 서버가 읽어서 내보낸다."""
    from pedca_sim.config import AC_LIST, EdcaConfig

    data = json.loads(get(server, "/api/defaults")[1])
    form = data["form"]
    assert form["ac_list"] == list(AC_LIST)
    assert form["edca_defaults"]["cwmin"] == dict(EdcaConfig().cwmin)
    assert [f["name"] for f in form["compat_flags"]] == [
        "legacy_self_eifs", "legacy_lock_without_preamble", "legacy_blind_tail_eifs"]
    assert "미배선" in form["unwired"]["rts_cts"]
    assert {k["kind"] for k in form["flow_kinds"]} == {"cbr", "uniform_period"}
    assert [l["name"] for l in form["flow_lists"]] == [
        "flows", "vo_flows", "downlink_vo_flows"]
    assert [p["id"] for p in data["scenario_presets"]] == ["tgbn_0932", "intel_1144"]


def test_scenario_endpoint_returns_a_spec_and_its_reference(server):
    status, body, _ = post(server, "/api/scenario", {
        "preset": "tgbn_0932",
        "params": {"scenario": "A", "rate_bps": 5e6, "sim_time_us": 100_000},
    })
    data = json.loads(body)
    assert status == 200
    assert data["spec"]["phy_model"] == "ideal"
    assert data["spec"]["timing"]["sifs_time"] == 16        # 표준 기본값 (결정 126, 127)
    assert data["spec"]["bss"][0]["ds_duration"] == 81       # 표준 고정 (bn D2.1 §37.2.2 ¶2)
    assert data["scenario"]["preset"] == "tgbn_0932"
    assert data["reference"]["doc"] == "11-26/0932r2"
    # 돌려받은 명세는 그대로 다시 쓸 수 있어야 한다 (폼이 고쳐 보내는 것과 같은 경로).
    assert post(server, "/api/preview", {"spec": data["spec"]})[0] == 200


def test_scenario_endpoint_reports_a_bad_preset_as_400(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(server, "/api/scenario", {"preset": "nope"})
    assert exc.value.code == 400


def test_scenario_endpoint_reports_an_off_axis_parameter_as_400(server):
    """0467r1 슬라이드 5의 표에 없는 STA 수는 설정 함수가 거부한다 (ULL 수를 여기서
    발명하면 원문에 없는 조합이 원문 값인 것처럼 섞인다) — 500이 아니라 400이어야 한다."""
    with pytest.raises(urllib.error.HTTPError) as exc:
        post(server, "/api/scenario", {"preset": "intel_1144", "params": {"num_sta": 20}})
    assert exc.value.code == 400
    assert "num_sta=20" in json.loads(exc.value.read())["error"]


def test_a_buildable_run_without_a_reference_row_says_so(server):
    """STA 7대는 **설정은 된다**(25 % 규칙 표에 있다). 다만 대조표 축에 없으므로
    표를 지어내지 않고 왜 없는지 적는다."""
    data = json.loads(post(server, "/api/scenario",
                           {"preset": "intel_1144", "params": {"num_sta": 7}})[1])
    assert data["spec"]["bss"][0]["num_sta"] == 7
    assert "rows" not in data["reference"] and "num_sta=7" in data["reference"]["error"]


def test_session_results_include_the_kpi_for_a_preset_run(server):
    """프리셋 명세로 세션을 돌리면 결과에 원문 대조표와 같은 KPI가 실려 온다."""
    spec = json.loads(post(server, "/api/scenario", {
        "preset": "tgbn_0932",
        "params": {"scenario": "A", "rate_bps": 1e6, "sim_time_us": 60_000},
    })[1])["spec"]
    created = json.loads(post(server, "/api/session", {"spec": spec})[1])
    sid = created["session_id"]
    try:
        post(server, f"/api/session/{sid}/control", {"action": "run"})
        assert wait_until(
            lambda: json.loads(get(server, f"/api/session/{sid}/state")[1]).get("done"),
            timeout=120.0)
        results = json.loads(get(server, f"/api/session/{sid}/results")[1])["results"]
        assert results["kpi"]["kpi"] == "worst_sta_p95"
        assert results["kpi"]["sta_ids"] == [1, 2, 3, 4, 5]
        assert results["reference"]["doc"] == "11-26/0932r2"
        assert results["scenario"]["preset"] == "tgbn_0932"
        # 설정 요약은 dict 그대로 — 새 키가 그대로 실려 온다.
        assert "txop_limit_random" in results["config_summary"]
        assert "legacy_blind_tail_eifs" in results["config_summary"]
    finally:
        req = urllib.request.Request(f"{server}/api/session/{sid}", method="DELETE")
        urllib.request.urlopen(req, timeout=30).close()


def test_timeline_reports_whether_receptions_were_recorded(server):
    """타임라인은 '기록이 없다'와 '기록이 꺼져 있다'를 다르게 그린다."""
    spec = dict(SHORT, trace={"frames": True, "receptions": False, "max_frames": 1000})
    created = json.loads(post(server, "/api/session", {"spec": spec})[1])
    sid = created["session_id"]
    try:
        post(server, f"/api/session/{sid}/control", {"action": "run"})
        assert wait_until(
            lambda: json.loads(get(server, f"/api/session/{sid}/state")[1]).get("done"),
            timeout=90.0)
        data = json.loads(
            get(server, f"/api/session/{sid}/timeline?start_us=0&end_us=40000&svg=1")[1])
        assert data["trace_enabled"] and data["receptions_enabled"] is False
        assert "기록 없음" not in data["svg"]
        assert any("수신 기록이 꺼져" in n for n in data["figure_notes"])
    finally:
        req = urllib.request.Request(f"{server}/api/session/{sid}", method="DELETE")
        urllib.request.urlopen(req, timeout=30).close()


# ======================================================================
# 2026-09-28 — BSS 카드 절의 펼침 상태
# ======================================================================
def test_app_js_keeps_the_bss_section_keys(server):
    """구조를 바꾸면 renderBssList가 카드를 다시 만든다. 펼쳐 둔 절은
    state.openSections에 `data-section` 키로 들고 있다가 되살리므로, 키가 이름을
    잃으면 그 절은 다시 그릴 때마다 조용히 접힌다 — 싼 가드."""
    body = get(server, "/static/app.js")[1].decode("utf-8")
    for name in ("pedca", "edca", "ap_edca", "traffic", "flows"):
        assert f'data-section="{name}"' in body, name
