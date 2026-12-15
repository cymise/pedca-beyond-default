"""experiments/cwds_screen.py — 결정 33·35·39·41 CWds 정적 선별 러너의 회귀 검사.

1. 작업 목록(504 + 2 + 보충 18)·표기·묶음
2. DS-CTS 수신 이벤트(결정 35) — 합성 프레임 기록: 같은 파형 묶음, 채널 플래그가 놓치는 비대칭 겹침, AP 겹침
3. 편입 판정·차례로 메꾸기·동률(표준 값 우선) — 합성 표
4. compat 비교기(정확 대 합 유래 실수 1e-12)
5. 짧은 실제 실행: 16000 B ds-1to0 분산, 160 B ds3, AGILE LOW·HIGH, QSRC 3 — 거부 0·의도한 파라미터·RL 칸 합
6. 채널 기록을 켜고 꺼도 지문·지표가 같다
7. 실행기(in-process)의 재개·실패 기록, 작업자 프로세스 경로, summarize → audit 전 과정(합성 기록)
"""
from __future__ import annotations

import copy
import json
import math
import platform
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from experiments import cwds_screen as cs

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"


# ----------------------------------------------------------------------
# 1. 작업 목록
# ----------------------------------------------------------------------
def test_task_counts_and_groups():
    tasks = cs.enumerate_tasks()
    kinds = [t["kind"] for t in tasks]
    assert (len(tasks), kinds.count("production"), kinds.count("compat"), kinds.count("supplement")) == (524, 504, 2, 18)
    groups = {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    assert groups == {"reuse_compat": 2, "cw": 405, "qsrc3": 27, "agile": 54, "m7_baseline": 18, "be_bytes_160": 18}
    assert len({t["task_id"] for t in tasks}) == len({t["task_key"] for t in tasks}) == 524
    keys = [(t["condition"], t["item"], t["seed"], t["kind"]) for t in tasks]
    assert len(set(keys)) == len(keys)
    assert len(cs.conditions()) == 9
    cw = [t for t in tasks if t["group"] == "cw"]
    assert {(t["setting"]) for t in cw} == set(cs.DS_SETTINGS)
    assert sum(t["setting"] == "ds0" for t in cw) == 81
    assert {t["condition"] for t in tasks if t["group"] == "m7_baseline"} == {
        c for c in (cs.condition_key(x) for x in cs.conditions()) if c.startswith("16000B")}
    assert all(t["episode_us"] == 18_000_000 and t["warmup_us"] == 1_000_000 for t in tasks)
    assert all((t["be_mode"] == "random") == (t["size"] == 16000) for t in tasks)


def test_labels_parse_to_intended_parameters():
    from pedca_sim.agent.menu import parse_combo_label

    expected = {"ds0": (0, 0), "ds1": (0, 1), "ds2": (0, 2), "ds3": (0, 3), "ds-1to0": (-1, 0)}
    for t in cs.enumerate_tasks():
        if t["mode"] != "param":
            assert t["item"] in cs.AGILE_ITEMS and t["base"] is None
            continue
        fields = parse_combo_label(t["item"])
        if t["group"] == "cw":
            base = parse_combo_label(t["base"])
            dsr_min, cwds = expected[t["setting"]]
            assert fields.get("dsr_min", 0) == dsr_min and fields["cwds"] == cwds
            # ds 필드 말고는 바탕 후보와 같다; 표준 표기에는 dsr_min 키가 없다(여분 키 없음).
            assert {k: v for k, v in fields.items() if k not in ("cwds", "dsr_min")} == \
                   {k: v for k, v in base.items() if k != "cwds"}
            assert ("dsr_min" in fields) == (t["setting"] == "ds-1to0")
    assert parse_combo_label(cs.QSRC3)["qsrc_threshold"] == 3
    assert cs.variant_label(cs.BUNDLE, "ds-1to0") == "a2_cw7-7_ds-1to0_p4_q1"
    assert len(cs.eligible_items()) == 13
    standard = {i: cs.is_standard_item(i) for i in cs.eligible_items() + list(cs.AGILE_ITEMS)}
    assert [i for i, s in standard.items() if not s] == [
        "a2_cw7-7_ds3_p1_q2", "a2_cw7-7_ds-1to0_p1_q2", "a2_cw7-7_ds3_p4_q1", "a2_cw7-7_ds-1to0_p4_q1",
        "a2_cw3-7_ds3_p4_q1", "a2_cw3-7_ds-1to0_p4_q1", "AGILE-LOW"]


def test_subsets_gate_first_and_crosscheck():
    tasks = cs.enumerate_tasks()
    sub = cs.subsets(tasks)
    assert sub["gate"] == [f"task-{i:03d}" for i in range(83)]  # 계획 순서 맨 앞
    gate = [t for t in tasks if t["task_id"] in sub["gate"]]
    assert sum(t["group"] == "reuse_compat" for t in gate) == 2
    assert {t["item"] for t in gate if t["group"] == "cw"} == set(cs.CW_BASES)
    assert len(sub["default"]) == 506 and not set(sub["be-bytes-160"]) & set(sub["default"])
    by_id = {t["task_id"]: t for t in tasks}
    cross = [(by_id[i]["condition"], by_id[i]["item"], by_id[i]["seed"]) for i in sub["cpython-crosscheck"]]
    assert cross == [("16000B-vo12_be12-spread", "a2_cw7-7_ds-1to0_p4_q1", 1),
                     ("16000B-vo4_be12-burst", "a2_cw3-7_ds3_p4_q1", 2),
                     ("160B-vo12_be12-native", "a2_cw7-7_ds2_p1_q2", 3),
                     ("160B-vo4_be12-native", "AGILE-LOW", 1),
                     ("16000B-vo12_be0-burst", cs.QSRC3, 1)]
    plan = cs.plan_value("0" * 40, {"x": "0" * 64})
    assert cs.parse_task_ids(None, plan) == sub["default"]
    assert cs.parse_task_ids(None, plan, "gate") == sub["gate"]
    with pytest.raises(ValueError):
        cs.parse_task_ids("task-001", plan, "gate")
    with pytest.raises(ValueError):
        cs.parse_task_ids(None, plan, "nope")


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.cwds_screen; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


# ----------------------------------------------------------------------
# 2. DS-CTS 수신 이벤트
# ----------------------------------------------------------------------
def frame(kind, tx, start, end, via_pedca=False, ac="VO", overlapped=False):
    return dict(kind=kind, tx=tx, start_time=start, end_time=end, via_pedca=via_pedca, ac=ac,
                overlapped=overlapped)


AP = {0}


def test_identical_ds_cts_form_one_received_event():
    frames = [frame("ds_cts", 1, 100, 128), frame("ds_cts", 2, 100, 128), frame("ds_cts", 3, 100, 128),
              frame("rts", 1, 200, 228, via_pedca=True), frame("cts", 0, 241, 269)]
    events = cs.ds_cts_events(frames, AP)
    assert len(events) == 1
    assert events[0]["senders"] == 3 and events[0]["received"] and not events[0]["partners"]
    s = cs.summarize_ds_cts(events, 0, 1000)
    assert (s["events"], s["received_events"], s["ds_cts_frames"], s["senders_per_event"]) == (1, 1, 3, {"3": 1})


def test_late_overlap_missed_by_channel_flag_is_counted():
    # DS-CTS가 먼저 올라가고 일반 경로 STA의 RTS가 그 안에서 시작한다. 채널 플래그는 RTS에만 붙는다.
    frames = [frame("ds_cts", 1, 100, 128, overlapped=False),
              frame("rts", 5, 110, 138, via_pedca=False, ac="VO", overlapped=True)]
    (ev,) = cs.ds_cts_events(frames, AP)
    assert not ev["received"] and not ev["flag_overlapped"]
    assert ev["partners"] == ["rts/sta/edca/VO"]
    s = cs.summarize_ds_cts([ev], 0, 1000)
    assert s["collided_events"] == 1 and s["events_flag_overlapped"] == 0
    assert s["collided_events_by_partner_class"] == {"rts/sta/edca/VO": 1}
    # 먼저 시작해 걸쳐 있는 긴 프레임도(상한 탐색 창 안) 겹침이다.
    (ev,) = cs.ds_cts_events([frame("data", 9, 0, 105, ac="BE"), frame("ds_cts", 1, 100, 128)], AP)
    assert not ev["received"] and ev["partners"] == ["data/sta/edca/BE"]


def test_half_open_intervals_and_different_identity_ds_cts():
    # 맞닿기만 한 프레임은 겹침이 아니다.
    frames = [frame("ack", 0, 72, 100), frame("ds_cts", 1, 100, 128), frame("rts", 2, 128, 156)]
    (ev,) = cs.ds_cts_events(frames, AP)
    assert ev["received"]
    # 시작이 다른 DS-CTS 둘은 서로 다른 파형 — 둘 다 충돌.
    events = cs.ds_cts_events([frame("ds_cts", 1, 100, 128), frame("ds_cts", 2, 109, 137)], AP)
    assert [e["received"] for e in events] == [False, False]
    assert events[0]["partners"] == ["ds_cts/sta/edca/VO"]


def test_ap_transmission_makes_event_unreceived():
    (ev,) = cs.ds_cts_events([frame("ds_cts", 1, 100, 128), frame("data", 0, 90, 300, ac="BE")], AP)
    assert not ev["received"] and ev["ap_overlap"] and ev["partners"] == ["data/ap/edca/BE"]
    (ev,) = cs.ds_cts_events([frame("ds_cts", 0, 100, 128)], AP)  # AP가 그 DS-CTS의 송신자
    assert not ev["received"] and ev["ap_overlap"]
    assert cs.summarize_ds_cts([ev], 0, 1000)["events_with_ap_overlap"] == 1


def test_measurement_window_and_bins():
    frames = [frame("ds_cts", 1, 50, 78), frame("ds_cts", 1, 150, 178), frame("ds_cts", 2, 150, 178)]
    events = cs.ds_cts_events(frames, AP)
    s = cs.summarize_ds_cts(events, 100, 200)
    assert (s["events"], s["ds_cts_frames"]) == (1, 2)
    assert cs.bin_counts([0, 99_999, 100_000, 1_799_999], 1_800_000, 100_000)[:2] == [2, 1]
    with pytest.raises(ValueError):
        cs.bin_counts([1_800_000], 1_800_000, 100_000)


# ----------------------------------------------------------------------
# 3. 편입 판정 · 차례로 메꾸기 · 동률
# ----------------------------------------------------------------------
B1, B2 = "a2_cw1-3_ds0_p4_q1", "a2_cw7-7_ds0_p1_q2"
E_STD, E_NON, E_STD2 = "a2_cw7-7_ds1_p1_q2", "a2_cw7-7_ds3_p1_q2", "a2_cw7-7_ds2_p1_q2"


def entry(values, be=(100.0, 100.0, 100.0)):
    return dict(primary=list(values), be_bytes=None if be is None else list(be), be_txops=[1, 1, 1])


def test_gain_threshold_and_be_guard():
    table = {"cA": {B1: entry([100, 100, 100]), B2: entry([110, 110, 110]),
                    E_STD: entry([89, 90, 91], be=(95, 95, 95)),        # 이득 10 %, BE 0.95 → 통과
                    E_NON: entry([80, 80, 80], be=(85, 85, 85)),        # 이득 20 %, BE 0.85 → 보호 실패
                    E_STD2: entry([91, 91, 91])},                       # 이득 9 % → 불통과
             "cB": {B1: entry([100, 100, 100], be=None), B2: entry([100, 101, 102], be=None),
                    E_STD: entry([100, 100, 100], be=None), E_NON: entry([95, 95, 95], be=None),
                    E_STD2: entry([85, 85, 85], be=None)}}              # BE 없는 조건: 보호 없음
    rule = cs.evaluate_rule(table, {"cA": True, "cB": False}, [B1, B2], [E_STD, E_NON, E_STD2],
                            [B1, B2, E_STD, E_NON, E_STD2])
    v = rule["verdicts"]
    assert rule["baseline"]["cA"]["item"] == B1 and rule["baseline"]["cA"]["be_bytes_mean"] == 100
    assert math.isclose(v[E_STD]["conditions"]["cA"]["gain_pct"], 10.0)
    assert v[E_STD]["passing_conditions"] == ["cA"]
    assert v[E_NON]["conditions"]["cA"]["be_ok"] is False and not v[E_NON]["passes"]
    assert v[E_STD2]["passing_conditions"] == ["cB"]
    assert v[E_STD2]["conditions"]["cB"]["be_bytes_ratio"] is None
    assert rule["passing"] == [E_STD, E_STD2]


def test_missing_baseline_bytes_blocks_only_when_needed():
    table = {"c": {B1: entry([100, 100, 100], be=None), B2: entry([120, 120, 120]),
                   E_STD: entry([95, 95, 95])}}
    rule = cs.evaluate_rule(table, {"c": True}, [B1, B2], [E_STD], [B1, B2, E_STD])
    assert rule["verdicts"][E_STD]["conditions"]["c"]["be_ok"] is None  # 이득 5 % — 보호 판정이 필요 없다
    table["c"][E_STD] = entry([85, 85, 85])
    with pytest.raises(ValueError, match="be-bytes-160"):
        cs.evaluate_rule(table, {"c": True}, [B1, B2], [E_STD], [B1, B2, E_STD])


def test_greedy_reduces_regret_and_stops():
    # 조건 셋. E_STD는 cA, E_STD2는 cB를 고친다. E_NON은 cA에서 E_STD보다 아주 조금 낫지만 seed 짝이 흔들린다.
    table = {
        "cA": {B1: entry([100, 100, 100]), B2: entry([105, 105, 105]), E_STD: entry([80, 82, 84]),
               E_NON: entry([79, 83, 83]), E_STD2: entry([100, 100, 100])},
        "cB": {B1: entry([100, 100, 100]), B2: entry([100, 100, 100]), E_STD: entry([100, 100, 100]),
               E_NON: entry([100, 100, 100]), E_STD2: entry([70, 70, 70])},
        "cC": {B1: entry([100, 100, 100]), B2: entry([100, 100, 100]), E_STD: entry([101, 101, 101]),
               E_NON: entry([101, 101, 101]), E_STD2: entry([101, 101, 101])},
    }
    has_be = {c: True for c in table}
    items = [E_STD, E_NON, E_STD2]
    rule = cs.evaluate_rule(table, has_be, [B1, B2], items, [B1, B2] + items, slots=("M1", "M2", "M5"))
    # 1단계: E_STD2(cB 손해율 30/70) 2단계: E_NON과 E_STD는 축소가 거의 같고 CI가 0 포함 → 표준 E_STD
    # 3단계: E_NON은 cA 알려진 최선이라 손해율 합을 아직 조금 줄인다 → 규칙대로 셋째로 들어간다.
    assert rule["added"] == [E_STD2, E_STD, E_NON]
    step2 = rule["greedy"][1]
    assert step2["tie"]["top"] == E_NON and step2["tie"]["second"] == E_STD
    assert step2["tie"]["tied"] and step2["tie"]["standard_preferred"]
    assert rule["slot_assignment"] == {"M1": E_STD2, "M2": E_STD, "M5": E_NON}
    assert rule["final_regret"]["cB"] == 0 and rule["greedy"][0]["regret_sum_after"] < rule["greedy"][0]["regret_sum_before"]
    # 같은 값의 후보 둘: 하나를 넣으면 다른 하나는 손해율을 줄이지 못해 멈춘다.
    twin = {"c": {B1: entry([100] * 3), E_STD: entry([80, 81, 82]), E_STD2: entry([80, 81, 82])}}
    rule = cs.evaluate_rule(twin, {"c": True}, [B1], [E_STD, E_STD2], [B1, E_STD, E_STD2])
    assert rule["added"] == [E_STD] and rule["stop_reason"] == "no passing item reduces the regret sum"
    assert rule["greedy"][0]["tie"]["tied"] and not rule["greedy"][0]["tie"]["standard_preferred"]


def test_greedy_keeps_nonstandard_when_separable_and_caps_at_three():
    table = {"cA": {B1: entry([100, 100, 100]), B2: entry([100, 100, 100]),
                    E_NON: entry([60, 61, 62]), E_STD: entry([80, 81, 82])}}
    rule = cs.evaluate_rule(table, {"cA": False}, [B1, B2], [E_NON, E_STD], [B1, B2, E_NON, E_STD])
    assert rule["added"] == [E_NON]            # 차이 CI가 0을 넘어 가를 수 있다 → 비표준이 그대로 1위
    assert rule["greedy"][0]["tie"]["tied"] is False
    labels = [f"a2_cw7-7_ds{d}_p{p}_q2" for d in (1, 2) for p in (1, 2)]
    table = {f"c{i}": {B1: entry([100] * 3), **{lab: entry([100] * 3) for lab in labels}} for i in range(4)}
    for i, lab in enumerate(labels):
        table[f"c{i}"][lab] = entry([50 + i, 50 + i, 50 + i])
    rule = cs.evaluate_rule(table, {c: False for c in table}, [B1], labels, [B1] + labels)
    assert len(rule["added"]) == 3 and rule["stop_reason"] == "all free slots filled"
    rule = cs.evaluate_rule({"c": {B1: entry([100] * 3), E_STD: entry([95] * 3)}}, {"c": False},
                            [B1], [E_STD], [B1, E_STD])
    assert rule["added"] == [] and rule["stop_reason"] == "no passing item left"


# ----------------------------------------------------------------------
# 4. compat 비교기
# ----------------------------------------------------------------------
def test_compare_fields_exact_and_sum_derived():
    x = 3285.258339192251
    rows = cs.compare_fields("kpi", {"vo_mean_us": x, "worst_vo_p95_us": 8793.3, "be_txops": 8444},
                             {"vo_mean_us": math.nextafter(x, 0), "worst_vo_p95_us": 8793.3, "be_txops": 8444})
    modes = {r["field"]: (r["mode"], r["equal"]) for r in rows}
    assert modes["kpi.vo_mean_us"] == ("sum_derived_rel_1e-12", True)
    assert modes["kpi.worst_vo_p95_us"] == ("exact", True)
    rows = cs.compare_fields("kpi", {"worst_vo_p95_us": 8793.3}, {"worst_vo_p95_us": math.nextafter(8793.3, 0)})
    assert not rows[0]["equal"]                                  # p95는 정확히
    rows = cs.compare_fields("kpi", {"vo_mean_us": 1.0}, {"vo_mean_us": 1.0 + 1e-9})
    assert not rows[0]["equal"]                                  # 1e-12를 넘는 차이
    rows = cs.compare_fields("x", {"a": 1}, {"a": 1.0})
    assert not rows[0]["equal"]                                  # 정수 대 실수는 다르다
    rows = cs.compare_fields("x", {"a": 1}, {"b": 1})
    assert [r["equal"] for r in rows] == [False, False]          # 빠진 키


def _new_16k_result(task):
    return dict(task=task, fingerprint="a" * 64, primary=dict(metric="worst_sta_fragment_p95_us", value_us=9196.0),
                input_sha256="b" * 64, epoch_payload_sha256="c" * 64,
                measurement=dict(worst_sta_fragment_p95_us=9196.0, completed_fragments=10,
                                 fragment_p95_by_sta_us={"1": 9196.0}, missing_fragment_sta=[]),
                event_summary=dict(be=dict(sta=dict(model_success_bytes=10, rts=3), ap=dict(model_success_bytes=5)),
                                   sources={f"BE_{r}_pedca{p}": dict(rts_attempts=(7 if (r, p) == ("sta", 0) else 0))
                                            for r in ("sta", "ap") for p in (0, 1)}),
                final_pedca_params={"1": dict(aifsn=2)}, kpi=dict(vo_mean_us=3670.0, be_txops=9),
                be=dict(txops_total=7))


def test_compat_one_16000_detects_each_exact_field():
    task = next(t for t in cs.enumerate_tasks() if t["group"] == "reuse_compat" and t["size"] == 16000)
    new = _new_16k_result(task)
    old = {k: copy.deepcopy(v) for k, v in new.items() if k not in ("task", "primary", "be")}
    old["measurement"] = {k: v for k, v in old["measurement"].items() if not isinstance(v, list)}
    old["kpi"]["decision_ms_mean"] = 0.001  # 벽시계 KPI는 비교에서 뺀다
    ef = {(task["composition"], task["arrival"], task["item"], task["seed"]):
          dict(task=dict(task_id="task-999"), result=old, result_sha="d" * 64)}
    record = dict(result=new, result_sha="e" * 64, runtime=dict(python_implementation="PyPy"))
    out = cs.compat_one(task, record, ef, None)
    assert out["equal"], out["mismatches"]
    for field, value in (("fingerprint", "f" * 64), ("input_sha256", "0" * 64), ("epoch_payload_sha256", "1" * 64)):
        bad = copy.deepcopy(ef)
        bad[next(iter(bad))]["result"][field] = value
        out = cs.compat_one(task, record, bad, None)
        assert not out["equal"] and out["mismatches"][0]["field"] == field
    bad = copy.deepcopy(ef)
    bad[next(iter(bad))]["result"]["measurement"]["worst_sta_fragment_p95_us"] = 9197.0
    out = cs.compat_one(task, record, bad, None)
    assert {m["field"] for m in out["mismatches"]} == {"primary.worst_sta_fragment_p95_us",
                                                       "measurement.worst_sta_fragment_p95_us"}
    bad = copy.deepcopy(ef)
    bad[next(iter(bad))]["result"]["kpi"]["vo_mean_us"] = math.nextafter(3670.0, 0)
    out = cs.compat_one(task, record, bad, None)
    assert out["equal"] and out["compared_fields_by_mode"]["sum_derived_rel_1e-12"] == 1


def test_compat_one_160_reads_s3_record(tmp_path):
    task = next(t for t in cs.enumerate_tasks() if t["group"] == "reuse_compat" and t["size"] == 160)
    label = cs.s3_phase_label(task["composition"])
    phase = dict(worst_vo_p95_us=5765.6, be_txops=47, vo_mean_us=10.0)
    old = dict(scenario=task["composition"], policy="M7", seed=1, vo_msdu_bytes=160, episode_us=18_000_000,
               window_us=1_000_000, fingerprint="a" * 64, phase_kpi={label: dict(phase, decision_ms_max=1.0)},
               kpi=dict(rejections=0), decisions=[dict(window=0, applied=False, action=None),
                                                  dict(window=1, applied=True, action={"kind": "param"})])
    (tmp_path / "vo4_be12__M7__1.json").write_text(json.dumps(old))
    new = dict(fingerprint="a" * 64, primary=dict(value_us=5765.6), phase_kpi=phase, kpi=dict(rejections=0),
               applied_actions=[dict(window=1, action={"kind": "param"})])
    record = dict(result=new, result_sha="e" * 64, runtime={})
    assert cs.compat_one(task, record, {}, tmp_path)["equal"]
    new["applied_actions"] = []
    assert not cs.compat_one(task, record, {}, tmp_path)["equal"]


# ----------------------------------------------------------------------
# 5–6. 짧은 실제 실행
# ----------------------------------------------------------------------
def tiny(size, composition, arrival, item, seed=1, episode_us=200_000, warmup_us=100_000):
    cond = dict(size=size, composition=composition, arrival=arrival, be_mode="random" if size == 16000 else None)
    task = cs._task("production", "smoke", cond, item, seed)
    task.update(episode_us=episode_us, warmup_us=warmup_us, task_id="task-900")
    return task


SMOKE = {
    "16k-ds-1to0-spread": tiny(16000, "vo12_be12", "spread", "a2_cw7-7_ds-1to0_p4_q1"),
    "160-ds3": tiny(160, "vo12_be12", "native", "a2_cw7-7_ds3_p1_q2"),
    "160-agile-low": tiny(160, "vo4_be12", "native", "AGILE-LOW"),
    "16k-agile-high": tiny(16000, "vo4_be12", "burst", "AGILE-HIGH"),
    "16k-qsrc3": tiny(16000, "vo12_be0", "burst", cs.QSRC3),
}
_CACHE = {}


def smoke(name, trace=True):
    key = (name, trace)
    if key not in _CACHE:
        _CACHE[key] = cs.measure(SMOKE[name], trace=trace)
    return _CACHE[key]


@pytest.mark.parametrize("name", sorted(SMOKE))
def test_smoke_runs_no_rejection_and_intended_params(name):
    result, rl, timing = smoke(name)
    task = SMOKE[name]
    assert result["checks"]["rejections"] == 0 and result["kpi"]["rejections"] == 0
    assert result["phase_kpi"]["rejections"] == 0
    assert result["primary"]["value_us"] > 0
    assert result["be"]["txops_sta"] == result["be"]["rts_events_sta"]
    assert result["be"]["txops_ap"] == result["be"]["rts_events_ap"]
    check = result["params_check"]
    assert check["windows_checked"] == 1  # 200 ms / 100 ms 창, warm-up 1창 뒤 모든 창
    if task["mode"] == "param":
        from pedca_sim.agent.menu import parse_combo_label
        expected = parse_combo_label(task["item"])
        assert check["expected"] == expected
        assert all(v == {k: expected[k] for k in v} for v in result["final_pedca_params"].values())
        assert len(result["applied_actions"]) == 1 and result["applied_actions"][0]["window"] == 1
        assert result["applied_actions"][0]["action"]["pedca"] == expected
        assert check["dsr_min_active"] is (True if expected.get("dsr_min") == -1 else None)
    else:
        table = cs.AGILE_EXPECTED[task["item"]]
        assert result["applied_actions"] == []
        assert check["sta_edca_aifsn"] == table["edca_aifsn"] == check["ap_edca_aifsn"]
        assert check["sta_pedca_aifsn"] == table["pedca_aifsn"]
        assert check["legacy_ds_slot_aifsn"] is table["legacy_ds_slot_aifsn"]
        assert result["config_summary"]["pedca_aifsn"] == [table["pedca_aifsn"]]
        assert result["config_summary"]["ap_edca_params"][0]["aifsn"]["BE"] == table["edca_aifsn"]["BE"]
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    assert result["active"] == dict(num_active_sta=num_vo + num_be, num_active_pedca=num_vo)
    assert timing["episode_wall_s"] > 0 and "decision_ms_mean" not in result["kpi"]


def test_agile_low_active_for_stas_and_ap_in_measured_window():
    """LOW: P-EDCA AIFSN 3 + DS-CTS 호환 플래그, EDCA VO 2/BE 5 — STA와 AP 모두, 창마다(_check_params가 창마다
    본 것을 다시 실제 설정으로 확인). HIGH: VO 4/BE 5."""
    from pedca_sim.agent.env import PedcaEnv

    for name, item in (("160-agile-low", "AGILE-LOW"), ("16k-agile-high", "AGILE-HIGH")):
        task = SMOKE[name]
        scenario = cs.build_scenario(task)
        env = PedcaEnv(scenario.build(task["seed"]), window_us=scenario.window_us)
        env.reset(task["seed"])
        env.step({})  # 측정 창 하나
        table = cs.AGILE_EXPECTED[item]
        aps = [s for s in env.sim.stations if s.is_ap]
        stas = [s for s in env.sim.stations if not s.is_ap]
        assert len(aps) == 1
        assert {ac: aps[0].edca_params.aifsn[ac] for ac in ("VO", "BE")} == table["edca_aifsn"]
        for sta in stas:
            assert {ac: sta.edca_params.aifsn[ac] for ac in ("VO", "BE")} == table["edca_aifsn"]
            assert sta.pedca_params.aifsn == table["pedca_aifsn"]
            assert sta.pedca_params.legacy_ds_slot_aifsn is table["legacy_ds_slot_aifsn"]
        scenario.check_config(scenario.build(task["seed"]), task["seed"])  # env가 다시 쓰지 않는다


def test_rl_series_bins_sum_to_run_totals():
    from experiments.burst_spread_inputs import input_records

    for name in SMOKE:
        result, rl, _ = smoke(name)
        task = SMOKE[name]
        assert rl["n_bins"] == task["episode_us"] // cs.BIN_US == 2
        totals = result["trace"]["episode_totals"]
        assert set(rl["bins"]) == set(totals)
        for key, values in rl["bins"].items():
            assert len(values) == rl["n_bins"] and all(isinstance(v, int) and v >= 0 for v in values)
            assert sum(values) == totals[key], (name, key)
        assert totals["channel_transmissions"] == result["trace"]["frames"]
        # 측정 구간 칸만 더하면 측정 구간 셈과 같다.
        assert rl["bins"]["ds_cts_events"][1] == result["mechanism"]["ds_cts"]["events"]
        assert rl["bins"]["ds_cts_received_events"][1] == result["mechanism"]["ds_cts"]["received_events"]
        assert rl["bins"]["be_txops_sta"][1] == result["be"]["txops_sta"]
        frags = rl["fragments"]
        assert len(frags["sta_id"]) == len(frags["enqueue_us"]) == len(frags["success_us"]) > 0
        assert all(s == -1 or s >= e for e, s in zip(frags["enqueue_us"], frags["success_us"]))
        num_vo, _ = cs.COMPOSITIONS[task["composition"]]
        assert set(frags["sta_id"]) <= set(range(1, num_vo + 1))
        if task["size"] == 16000:
            records = input_records(task["seed"], num_vo, task["arrival"], episode_us=task["episode_us"], warmup_us=0)
            assert len(frags["sta_id"]) == len(records)
        assert (rl["num_active_sta"], rl["num_active_pedca"], rl["item"], rl["seed"]) == (
            result["active"]["num_active_sta"], result["active"]["num_active_pedca"], task["item"], task["seed"])


def test_ds_cts_counts_consistent_with_harness():
    result, _, _ = smoke("16k-ds-1to0-spread")
    ds = result["mechanism"]["ds_cts"]
    assert ds["events"] > 0 and ds["received_events"] + ds["collided_events"] == ds["events"]
    assert ds["ds_cts_frames"] == result["phase_kpi"]["ds_transmitted"] == result["mechanism"]["ds_cts_transmissions"]
    assert ds["events_flag_overlapped"] <= ds["collided_events"]  # 플래그는 대칭 계산의 부분집합


@pytest.mark.parametrize("name", ["16k-ds-1to0-spread", "160-agile-low"])
def test_channel_trace_changes_no_fingerprint_or_result(name):
    on, _, _ = smoke(name, trace=True)
    off, _, _ = smoke(name, trace=False)
    assert on["fingerprint"] == off["fingerprint"]
    for key in ("primary", "secondary", "be", "phase_kpi", "kpi", "event_summary", "measurement",
                "input_sha256", "epoch_payload_sha256", "final_pedca_params", "applied_actions", "config_summary"):
        assert on[key] == off[key], key
    assert off["trace"] is None and on["trace"]["frames"] > 0


# ----------------------------------------------------------------------
# 7. 실행기 · 작업자 · summarize → audit
# ----------------------------------------------------------------------
def make_plan(tmp_path, standard_only=False):
    plan = cs.plan_value("0" * 40, cs.source_hashes(), standard_only)
    path = tmp_path / "plan.json"
    cs.immutable_json(path, plan)
    return plan, path


def fake_result(task, primary=None, be_bytes=None, fingerprint=None):
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    p = primary if primary is not None else 5000.0 + task["seed"]
    b = be_bytes if be_bytes is not None else (0 if num_be == 0 else 1_000_000)
    fp = fingerprint or cs.sha(cs.canonical(dict(task=task["task_key"])))
    ds = dict(window_us=[1, 2], events=10, received_events=8, collided_events=2, ds_cts_frames=12,
              senders_per_event={"1": 8, "2": 2}, events_with_ap_overlap=0, events_flag_overlapped=1,
              collided_events_by_partner_class={"rts/sta/edca/VO": 2}, partner_frames_by_class={})
    return dict(
        format=1, task=task, fingerprint=fp, primary=dict(metric="x", value_us=p),
        secondary=dict(group_completion_p95_us=p, harness_worst_vo_p95_us=p),
        be=dict(txops_total=10, txops_sta=8, txops_ap=2, rts_events_sta=8, rts_events_ap=2,
                model_success_bytes=b, data_attempt_airtime_us=5),
        mechanism=dict(ds_cts=ds, ds_cts_transmissions=12, pedca_txop_successes=4, pedca_txop_failures=1,
                       vo_data_mpdu_mean_per_ppdu=1.5),
        kpi=dict(rejections=0, vo_mean_us=1.0), phase_kpi=dict(worst_vo_p95_us=p, be_txops=10, vo_mean_us=1.0),
        input_sha256="b" * 64, epoch_payload_sha256="c" * 64,
        measurement=dict(worst_sta_fragment_p95_us=p), event_summary=dict(
            be=dict(sta=dict(model_success_bytes=b), ap=dict(model_success_bytes=0)),
            sources={f"BE_{r}_pedca{q}": dict(rts_attempts=(10 if (r, q) == ("sta", 0) else 0))
                     for r in ("sta", "ap") for q in (0, 1)}),
        final_pedca_params={}, applied_actions=[dict(window=1, action={"kind": "param"})],
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, trace_complete=True))


def fake_measure(task):
    if task["item"] == "boom":
        raise RuntimeError("boom")
    rl = dict(format=1, task_id=task["task_id"], bins=dict(x=[1, 2]), fragments=dict(sta_id=[1]))
    return fake_result(task), rl, dict(episode_wall_s=0.01)


def test_run_resume_and_failure_record(tmp_path, monkeypatch):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    ids = "task-000,task-001,task-002"
    calls = []

    def measure(task):
        calls.append(task["task_id"])
        if task["task_id"] == "task-001" and len([c for c in calls if c == "task-001"]) == 1:
            raise RuntimeError("일부러 실패")
        return fake_measure(task)

    summary = cs.run_tasks(path, out, workers=0, task_ids=ids, measure_fn=measure)
    assert summary["done"] == 2 and summary["failed_this_run"] == ["task-001"]
    failure = json.loads((out / "failures" / "task-001.json").read_text())
    assert "일부러 실패" in failure["error"] and failure["python_implementation"]
    record = cs.read_json(out / "tasks" / "task-000.json")
    assert record["runtime"]["python_implementation"] == platform.python_implementation()
    assert record["runtime"]["source_sha"] == plan["source_sha"] and record["runtime"]["host"]
    assert (out / record["rl_series"]["path"]).is_file()
    # 재개: 끝난 것은 건너뛰고 실패한 것은 자동으로 다시 돌리지 않는다.
    summary = cs.run_tasks(path, out, workers=0, task_ids=ids, measure_fn=measure)
    assert summary["done"] == 2 and summary["failed_earlier"] == ["task-001"] and calls.count("task-001") == 1
    summary = cs.run_tasks(path, out, workers=0, task_ids=ids, measure_fn=measure, retry_failed=True)
    assert summary["done"] == 3 and calls.count("task-001") == 2
    assert not (out / "failures" / "task-001.json").exists()
    assert list((out / "failures" / "retried").iterdir())
    status = json.loads((out / "status.json").read_text())
    assert status["final"] and status["done"] == 3
    # 기록을 손대면 재개가 거부한다.
    tampered = cs.read_json(out / "tasks" / "task-000.json")
    tampered["result"]["primary"]["value_us"] = 1.0
    (out / "tasks" / "task-000.json").write_bytes(cs.canonical(tampered))
    with pytest.raises(ValueError, match="SHA"):
        cs.run_tasks(path, out, workers=0, task_ids=ids, measure_fn=measure)
    # 잠금이 있으면 시작하지 않는다.
    (out / "run.lock").write_text("1")
    with pytest.raises(ValueError, match="잠금"):
        cs.run_tasks(path, out, workers=0, task_ids=ids, measure_fn=measure)


def test_stop_file_and_gate_subset(tmp_path):
    _, path = make_plan(tmp_path)
    stop = tmp_path / "STOP"
    stop.write_text("")
    summary = cs.run_tasks(path, tmp_path / "run", workers=0, subset="gate", stop_file=stop, measure_fn=fake_measure)
    assert summary == dict(done=0, assigned=83, failed_this_run=[], failed_earlier=[], stopped=True)


def test_rl_series_is_deterministic_and_immutable(tmp_path):
    value = dict(a=[1, 2, 3], b="x")
    info = cs.immutable_gzip_json(tmp_path / "rl_series" / "t.json.gz", value)
    assert info["sha256"] == cs.sha(cs.gzip_json_bytes(value))
    assert cs.immutable_gzip_json(tmp_path / "rl_series" / "t.json.gz", value) == info
    with pytest.raises(ValueError):
        cs.immutable_gzip_json(tmp_path / "rl_series" / "t.json.gz", dict(a=[1]))


def test_worker_process_path_runs_real_measure(tmp_path):
    """작업자 경로(spawn 피클·renice·실제 측정·RL 파일)를 짧은 작업 하나로 돌린다 — PyPy에서도 같은 시험."""
    task = SMOKE["160-ds3"]
    sources = cs.source_hashes()
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info = pool.submit(cs._worker, (task, "p" * 64, sources, str(tmp_path), None)).result()
    assert runtime["nice"] >= 10 and runtime["python_implementation"] == platform.python_implementation()
    assert runtime["source_sha"] == sources and runtime["wall_s"] > 0
    assert result == smoke("160-ds3")[0]  # 같은 입력 → 같은 결정적 결과
    rl = cs.read_gzip_json(tmp_path / rl_info["path"])
    assert rl == json.loads(cs.canonical(smoke("160-ds3")[1]))


def build_synthetic_screen(tmp_path, standard_only=False, special_extra=None):
    """summarize·audit 전 과정용 합성 결과: 506 기록 + 예전 E·F 요약 + S3 디렉터리 + compat PASS.

    `standard_only` = 표준 값 전용 계획(결정 129), `special_extra` = 조건·항목별 주 지표를 더 덮어쓴다."""
    plan, path = make_plan(tmp_path, standard_only)
    out = tmp_path / "run"
    (out / "tasks").mkdir(parents=True)
    psha = cs.plan_sha(plan)
    # 조건 16000B-vo12_be12-spread에서 ds1(M4 바탕)이 20 % 좋고 BE도 유지, 160B-vo12_be12에서 QSRC 3이 15 % 좋다.
    special = {("16000B-vo12_be12-spread", "a2_cw7-7_ds1_p1_q2"): 4000.0,
               ("16000B-vo12_be12-spread", "a2_cw7-7_ds3_p1_q2"): 3900.0,  # 더 좋지만 BE 바이트 손실
               ("160B-vo12_be12-native", cs.QSRC3): 4250.0, **(special_extra or {})}
    results = {}
    for task in plan["tasks"]:
        if task["kind"] == "supplement":
            continue
        p = special.get((task["condition"], task["item"]))
        bytes_ = 500_000 if task["item"] == "a2_cw7-7_ds3_p1_q2" else None
        result = fake_result(task, primary=None if p is None else p + task["seed"], be_bytes=bytes_)
        results[task["task_id"]] = result
        record = dict(format=1, status="complete", task=task, plan_sha=psha, result=result,
                      result_sha=cs.sha(cs.canonical(result)),
                      runtime=dict(host="h", python_implementation="PyPy", python_version="3.12",
                                   source_sha=plan["source_sha"], wall_s=1.0),
                      rl_series=dict(path=f"rl_series/{task['task_id']}.json.gz", sha256="0" * 64, bytes=1))
        cs.immutable_json(out / "tasks" / f"{task['task_id']}.json", record)
    # 예전 E·F 기록: 새 ds0 기록과 같은 값 + M3
    ef_records = []
    for cond in cs.conditions():
        if cond["size"] != 16000:
            continue
        for item in (cs.M3, cs.M4, cs.M6, cs.BUNDLE):
            for seed in cs.SEEDS:
                twin = next((t for t in plan["tasks"] if t["condition"] == cs.condition_key(cond)
                             and t["item"] == item and t["seed"] == seed and t["group"] in ("cw", "reuse_compat")), None)
                base_task = twin or cs._task("production", "x", cond, item, seed)
                if twin is None:
                    base_task["task_key"] = cs.sha(cs.canonical(dict(m3=cs.condition_key(cond), seed=seed)))
                new = results[twin["task_id"]] if twin else fake_result(base_task)
                old = {k: copy.deepcopy(new[k]) for k in ("fingerprint", "input_sha256", "epoch_payload_sha256",
                                                          "measurement", "event_summary", "final_pedca_params", "kpi")}
                old_task = dict(composition=cond["composition"], arrival=cond["arrival"], be_mode="random",
                                candidate=item, seed=seed, legacy=False, task_id=f"task-{len(ef_records):03d}")
                ef_records.append(dict(task=old_task, result=old, result_sha=cs.sha(cs.canonical(old))))
    ef_path = tmp_path / "ef_summary.json"
    ef_path.write_text(json.dumps(dict(plan_sha="x", production_complete=150, records=ef_records)))
    s3 = tmp_path / "s3"
    s3.mkdir()
    for cond in cs.conditions():
        if cond["size"] != 160:
            continue
        label = cs.s3_phase_label(cond["composition"])
        for item in (cs.M3, cs.M4, cs.M6, cs.M7, cs.BUNDLE):
            for seed in cs.SEEDS:
                twin = next((t for t in plan["tasks"] if t["condition"] == cs.condition_key(cond)
                             and t["item"] == item and t["seed"] == seed and t["group"] in ("cw", "reuse_compat")), None)
                new = results[twin["task_id"]] if twin else fake_result(cs._task("production", "x", cond, item, seed)
                                                                        | dict(task_key="k"))
                row = dict(scenario=cond["composition"], policy=cs.S3_POLICY_NAMES[item], seed=seed, vo_msdu_bytes=160,
                           episode_us=18_000_000, window_us=1_000_000, fingerprint=new["fingerprint"],
                           phase_kpi={label: dict(new["phase_kpi"], decision_ms_mean=0.1)},
                           kpi=dict(new["kpi"]), decisions=[dict(window=1, applied=True, action={"kind": "param"})])
                (s3 / f"{cond['composition']}__{cs.S3_POLICY_NAMES[item]}__{seed}.json").write_text(json.dumps(row))
    # 보충 묶음(160 B M3·M7 새 실행): 지문·주 지표가 재사용 S3 기록과 같고 BE 성공 바이트를 싣는다.
    for task in plan["tasks"]:
        if task["kind"] != "supplement":
            continue
        row = json.loads((s3 / f"{task['composition']}__{cs.S3_POLICY_NAMES[task['item']]}__{task['seed']}.json")
                         .read_text())
        p = row["phase_kpi"][cs.s3_phase_label(task["composition"])]["worst_vo_p95_us"]
        result = fake_result(task, primary=p, fingerprint=row["fingerprint"])
        record = dict(format=1, status="complete", task=task, plan_sha=psha, result=result,
                      result_sha=cs.sha(cs.canonical(result)),
                      runtime=dict(host="h", python_implementation="PyPy", python_version="3.12",
                                   source_sha=plan["source_sha"], wall_s=1.0),
                      rl_series=dict(path=f"rl_series/{task['task_id']}.json.gz", sha256="0" * 64, bytes=1))
        cs.immutable_json(out / "tasks" / f"{task['task_id']}.json", record)
    return plan, path, out, ef_path, s3


@pytest.mark.skipif(not CPYTHON, reason="compat·summarize·audit는 CPython 전용")
def test_compat_summarize_audit_end_to_end(tmp_path):
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    code, compat = cs.run_compat(path, out, ef_path, s3)
    assert (code, compat["status"], compat["compared"]) == (0, "PASS", 83), compat["errors"] or compat["mismatched"]
    value = cs.summarize(path, out, ef_path, s3)
    v = value["verdicts"]
    assert v["a2_cw7-7_ds1_p1_q2"]["passing_conditions"] == ["16000B-vo12_be12-spread"]
    assert v["a2_cw7-7_ds3_p1_q2"]["conditions"]["16000B-vo12_be12-spread"]["be_ok"] is False
    assert v[cs.QSRC3]["passing_conditions"] == ["160B-vo12_be12-native"]
    assert set(value["added"]) == {"a2_cw7-7_ds1_p1_q2", cs.QSRC3}
    assert value["menu_v2"]["M8"] == cs.BUNDLE and value["menu_v2"]["M5"] is None
    assert (out / "summary" / "items.csv").read_text().count("\n") == 9 * 20 + 1
    assert "차례로 메꾸기" in (out / "summary" / "summary.md").read_text()
    code, report = cs.audit(path, out, ef_path, s3)
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    # 요약을 손대면 audit가 잡는다.
    summary_path = out / "summary" / "summary.json"
    tampered = json.loads(summary_path.read_text())
    tampered["added"] = tampered["added"][:1]
    tampered["verdicts"][cs.QSRC3]["passing_conditions"] = []
    summary_path.write_bytes(cs.canonical(tampered))
    code, report = cs.audit(path, out, ef_path, s3)
    assert code == 1 and {f["kind"] for f in report["findings"]} >= {"greedy", "verdict"}


@pytest.mark.skipif(not CPYTHON, reason="compat·summarize는 CPython 전용")
def test_summarize_needs_be_bytes_supplement_only_when_guard_needs_it(tmp_path):
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    supplement = plan["subsets"]["be-bytes-160"]
    for tid in supplement:
        (out / "tasks" / f"{tid}.json").unlink()
    # 160B-vo12_be12에서 QSRC 3이 문턱을 넘었고 기준 최선이 재사용 M3라 바이트가 필요하다.
    with pytest.raises(ValueError, match="be-bytes-160"):
        cs.summarize(path, out, ef_path, s3)
    # 보충 기록이 재사용 기록과 다르면(지문) 쓰지 않는다.
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path / "again")
    record = cs.read_json(out / "tasks" / f"{supplement[0]}.json")
    record["result"]["fingerprint"] = "7" * 64
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (out / "tasks" / f"{supplement[0]}.json").write_bytes(cs.canonical(record))
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    with pytest.raises(ValueError, match="보충"):
        cs.summarize(path, out, ef_path, s3)


@pytest.mark.skipif(not CPYTHON, reason="compat·summarize는 CPython 전용")
def test_summarize_refuses_without_compat_pass(tmp_path):
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path)
    # 예전 기록 하나의 지문을 바꾸면 compat FAIL → summarize 거부
    rows = json.loads(ef_path.read_text())
    target = next(r for r in rows["records"] if r["task"]["candidate"] == cs.M4)
    target["result"]["fingerprint"] = "9" * 64
    target["result_sha"] = cs.sha(cs.canonical(target["result"]))
    ef_path.write_text(json.dumps(rows))
    code, compat = cs.run_compat(path, out, ef_path, s3)
    assert code == 1 and compat["status"] == "FAIL" and len(compat["mismatched"]) == 1
    with pytest.raises(ValueError, match="compat"):
        cs.summarize(path, out, ef_path, s3)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_crosscheck_two_dirs(tmp_path):
    plan, path = make_plan(tmp_path)
    for name in ("a", "b"):
        cs.run_tasks(path, tmp_path / name, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure)
    code, value = cs.crosscheck(path, tmp_path / "a", tmp_path / "b", subset="cpython-crosscheck")
    assert code == 0 and len(value["shared"]) == 5 and value["comparisons"][0]["interpreter_a"]["python_implementation"]
    tid = value["shared"][0]
    for field, change in (("vo_mean_us", lambda x: math.nextafter(x, 0)), ("be_txops", lambda x: x + 1)):
        record = cs.read_json(tmp_path / "b" / "tasks" / f"{tid}.json")
        record["result"]["phase_kpi"][field] = change(record["result"]["phase_kpi"][field])
        record["result_sha"] = cs.sha(cs.canonical(record["result"]))
        (tmp_path / "b" / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
        code, value = cs.crosscheck(path, tmp_path / "a", tmp_path / "b")
        if field == "vo_mean_us":   # 합 유래 실수 1 ulp — 통과, 표시
            assert code == 0 and value["comparisons"][0]["sum_derived_differences"] == ["result.phase_kpi.vo_mean_us"]
        else:                        # 정수 계수기 — 실패
            assert code == 1 and value["mismatched"] == [tid]


@pytest.mark.skipif(CPYTHON, reason="PyPy에서만: 통계 명령은 CPython 전용이어야 한다")
def test_statistics_commands_refuse_non_cpython(tmp_path):
    with pytest.raises(SystemExit):
        cs.require_cpython("summarize")


def fast_measure_for_pool(task):
    """작업자 프로세스용 가짜 측정(모듈 수준 — spawn 피클)."""
    if task["task_id"] == "task-003":
        raise RuntimeError("작업자 실패")
    return fake_measure(task)


def test_process_pool_dispatch_loop(tmp_path):
    """실제 배정 루프(workers ≥ 1, spawn 작업자): 측정만 빠른 가짜로 바꿔 renice·실패 기록·재개를 본다."""
    _, path = make_plan(tmp_path)
    out = tmp_path / "run"
    ids = ",".join(f"task-{i:03d}" for i in range(6))
    summary = cs.run_tasks(path, out, workers=2, task_ids=ids, measure_fn=fast_measure_for_pool)
    assert summary["done"] == 5 and summary["failed_this_run"] == ["task-003"]
    records = [cs.read_json(out / "tasks" / f"task-{i:03d}.json") for i in (0, 1, 2, 4, 5)]
    assert all(r["runtime"]["nice"] >= 10 for r in records)
    assert {r["runtime"]["pid"] for r in records} != {__import__("os").getpid()}
    assert json.loads((out / "failures" / "task-003.json").read_text())["error"].startswith("RuntimeError")
    summary = cs.run_tasks(path, out, workers=2, task_ids=ids, measure_fn=fast_measure_for_pool)
    assert summary["done"] == 5 and summary["failed_earlier"] == ["task-003"]


# ----------------------------------------------------------------------
# 표준 값 전용 후보(결정 129 — 표준 타이밍 재선별): §9.4.2.360.3 밖 후보를 빼고 나머지 규칙은 그대로
# ----------------------------------------------------------------------
def test_standard_violations_follow_the_field_encoding():
    assert cs.standard_violations(cs.M4) == [] and cs.standard_violations(cs.QSRC3) == []
    assert cs.standard_violations("AGILE-HIGH") == []
    assert any("AIFSN 3" in r for r in cs.standard_violations("AGILE-LOW"))
    assert cs.standard_violations("a2_cw7-7_ds3_p1_q2") == ["CWds 3 — §9.4.2.360.3 reserved"]
    assert "DSr 하한 -1" in cs.standard_violations("a2_cw7-7_ds-1to0_p4_q1")[0]
    assert "AIFSN 3" in cs.standard_violations("a3_cw7-7_ds0_p1_q2")[0]
    assert "CWmin 5" in cs.standard_violations("a2_cw5-7_ds0_p1_q2")[0]
    assert "PSRC 문턱 5" in cs.standard_violations("a2_cw7-7_ds0_p5_q2")[0]
    assert "QSRC 문턱 4" in cs.standard_violations("a2_cw7-7_ds0_p1_q4")[0]
    with pytest.raises(ValueError):
        cs.standard_violations("M4")
    # is_standard_item(동률 규칙)과 판정이 어긋나지 않는다
    for item in cs.eligible_items() + list(cs.AGILE_ITEMS):
        assert cs.is_standard_item(item) == (not cs.standard_violations(item)), item


def test_standard_only_design_drops_nonstandard_candidates_and_keeps_old_design():
    assert "candidate_filter" not in cs.design() and cs.design()["eligible_items"] == cs.eligible_items()
    d = cs.design(standard_only=True)
    std = cs.eligible_items(standard_only=True)
    assert d["eligible_items"] == std and len(std) == 7
    assert all(not cs.standard_violations(i) for i in std)
    excluded = d["candidate_filter"]["excluded"]
    assert [e["item"] for e in excluded] == [i for i in cs.eligible_items() if i not in std]
    assert len(excluded) == 6 and all(e["reasons"] for e in excluded)
    assert {k: v for k, v in d.items() if k not in ("eligible_items", "candidate_filter")} == \
        {k: v for k, v in cs.design().items() if k != "eligible_items"}  # 다른 규칙은 그대로
    # 작업 목록은 같다(빠진 후보도 실행·보고) — 묶음·교차 확인도 그대로
    a, b = cs.plan_value("0" * 40, {"x": "y"}), cs.plan_value("0" * 40, {"x": "y"}, standard_only=True)
    assert a["tasks"] == b["tasks"] and a["subsets"] == b["subsets"] and cs.plan_sha(a) != cs.plan_sha(b)


def test_load_plan_accepts_both_designs_but_not_a_mixed_one(tmp_path):
    plan, path = make_plan(tmp_path, standard_only=True)
    assert cs.load_plan(path)["design"]["candidate_filter"]["mode"] == "standard_only"
    mixed = dict(plan, design=dict(plan["design"], eligible_items=cs.eligible_items()))
    bad = tmp_path / "bad.json"
    cs.immutable_json(bad, mixed)
    with pytest.raises(ValueError, match="고정 설계"):
        cs.load_plan(bad)


@pytest.mark.skipif(not CPYTHON, reason="compat·summarize·audit는 CPython 전용")
def test_standard_only_screen_never_adds_a_nonstandard_item(tmp_path):
    # 표준 밖 DSr [−1, 0] 변형이 가장 좋아도(옛 계획이면 편입) 표준 값 전용 계획은 후보로 보지 않는다.
    extra = {("16000B-vo12_be12-spread", "a2_cw7-7_ds-1to0_p1_q2"): 3000.0}
    plan, path, out, ef_path, s3 = build_synthetic_screen(tmp_path, standard_only=True, special_extra=extra)
    assert cs.run_compat(path, out, ef_path, s3)[0] == 0
    value = cs.summarize(path, out, ef_path, s3)
    assert "a2_cw7-7_ds-1to0_p1_q2" not in value["verdicts"] and "a2_cw7-7_ds-1to0_p1_q2" not in value["added"]
    assert set(value["added"]) == {"a2_cw7-7_ds1_p1_q2", cs.QSRC3}
    roles = {(r["condition"], r["item"]): r["role"] for r in value["rows"]}
    assert roles[("16000B-vo12_be12-spread", "a2_cw7-7_ds-1to0_p1_q2")] == "excluded_nonstandard"
    assert value["design"]["candidate_filter"]["excluded"][1]["item"] == "a2_cw7-7_ds-1to0_p1_q2"
    md = (out / "summary" / "summary.md").read_text()
    assert "후보 거름(결정 129" in md and "`a2_cw3-7_ds3_p4_q1` — CWds 3" in md
    code, report = cs.audit(path, out, ef_path, s3)
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    # 같은 기록에 옛 계획(인자 없음)을 쓰면 그 변형이 후보가 되어 편입된다 — 옛 동작은 그대로
    old_plan, old_path, old_out, old_ef, old_s3 = build_synthetic_screen(tmp_path / "old", special_extra=extra)
    assert cs.run_compat(old_path, old_out, old_ef, old_s3)[0] == 0
    assert "a2_cw7-7_ds-1to0_p1_q2" in cs.summarize(old_path, old_out, old_ef, old_s3)["added"]


def test_plan_cli_has_standard_only_flag(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(cs, "create_plan", lambda path, standard_only=False: seen.update(s=standard_only) or
                        cs.plan_value("0" * 40, {"x": "y"}, standard_only))
    assert cs.main(["plan", "--plan", str(tmp_path / "p.json"), "--standard-only"]) == 0 and seen["s"] is True
    assert cs.main(["plan", "--plan", str(tmp_path / "q.json")]) == 0 and seen["s"] is False
