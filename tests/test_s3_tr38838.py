"""experiments/s3_tr38838.py — 결정 71·102 2단계 3GPP TR 38.838 Model 1 S3 상한 러너의 회귀 검사.

1. 상수·소스·재바인딩, 측정 사본(원문의 줄 묶음이 정확히 한 번 — 바뀐 원문이면 멈춤, 원래 모듈은 그대로)
2. 계획 모양·실행 수(관문 8 = 기존 작업 dict, 정적 135, 전환 90, 평가 후보 70, 교차 확인 2), dry-run 예상 시간
3. 선택 = K15 함수(`s3_menu_v2_off.select_both`와 같은 값), 평가 재사용 규칙
4. 트래픽 혼합 거부(작업·계획·기록), TR 상수 블록이 바뀌면 소스 SHA가 바뀌어 `run`이 멈춤
5. 전 과정(합성 기록 — 짧은 시간 축 3 s): 계획 → 관문 → compat → 선택 → freeze → 평가 → 교차 확인 → summarize → audit, 관문 강제·변조 검출
6. 짧은 실제 실행: compat-16000(새 경로의 16000 B = 원래 경로, 바이트 단위), 3GPP 정적·전환(입력 기록·프레임 진단·플로우 기록)
"""
from __future__ import annotations

import copy
import hashlib
import inspect
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experiments import cwds_be_nopedca as nb
from experiments import cwds_screen as cs
from experiments import s3_menu_v2 as m
from experiments import s3_menu_v2_beguard as bg
from experiments import s3_menu_v2_off as off
from experiments import s3_tr38838 as st
from experiments import tr38838_inputs as tri

REPO = Path(__file__).resolve().parents[1]
ITEMS = list(st.ITEMS)
OFF = off.OFF
M4, M6 = cs.M4, cs.M6
BE5 = m.BE5_SUFFIX
#: 이 러너가 읽고 부르는 기존 실험 파일 중 `test_tr38838_traffic.FROZEN_SOURCES`에 없는 것(K15 정적 끔 경로가 쓰는 원문).
#: 2026-11-23 의도한 변경: 셋 다 교차 확인 생략 기록 수용(결정 129 D4 (나)) — 측정 경로는 그대로.
#: 2026-11-23 의도한 변경(결정 135 ①): cwds_followup·cwds_be5 — 메뉴 v3 판(비교쌍·항목·`plan --menu`), 메뉴 v2 판과 측정 경로는 그대로.
#: 2026-11-24 의도한 변경: cwds_followup summarize·audit가 선별이 재사용한 16000 B M3(E·F 기록, `--ef-summary`)를 읽고, 두 러너 audit의 작업 수가
#: 메뉴 판을 따른다 — 실행·측정 경로(run·measure·compat·crosscheck)는 그대로.
#: 2026-12-15 공개용 정리: cwds_be_nopedca·cwds_followup — 주석·보고 문자열에서 작성 도구 이름만 지웠다. 실행·측정 경로는 그대로다.
FROZEN_EXTRA = {
    "cwds_be_nopedca.py": "5c3a4076fa0c7484f170e60f0d80c53ff8c97570da48a5173656ab18c5d9e1f1",
    "cwds_be5.py": "788d448b5449da6e14b29d8f4660eb8fbdf643cd8bc69164ec551a4a60ae93ca",
    "cwds_followup.py": "253572b77a398fcf8bd479a5697cfbf844f7fcfed5d520b7e40912f2fd560bc8",
}


# ----------------------------------------------------------------------
# 1. 상수·소스·재바인딩·측정 사본
# ----------------------------------------------------------------------
def test_constants_and_traffic_spec():
    assert ITEMS == off.items15() and len(ITEMS) == 15 and ITEMS[-1] == OFF
    assert st.TRAFFIC == "tr38838m1" and st.SPREAD == "spread16000" and st.JITTER is False
    spec = st.traffic_spec()
    assert spec == dict(name="tr38838m1", jitter=False, params=st._jl(tri.Tr38838Model1Flow(False).params()))
    assert spec["params"]["pdb_us"] == tri.PDB_US and spec["params"]["rate_bps"] == tri.RATE_BPS
    assert st.traffic_spec(st.SPREAD)["params"]["arrival"] == "spread"
    with pytest.raises(ValueError):
        st.traffic_spec(st.SPREAD, True)
    assert st.DECISIONS == ["71", "102"] and st.VARIANTS == bg.VARIANTS
    assert st.GATE_K14_SPECS == tuple(s for s in m.gate_specs("menu_v2_be") if s["payload"] == 16000)
    srcs = st.source_hashes()
    assert set(srcs) == set(off.source_hashes()) | set(st.TR_SOURCES) | {st.SOURCE_FILE}


def test_frozen_sources_unchanged():
    for name, sha in FROZEN_EXTRA.items():
        assert hashlib.sha256((REPO / "experiments" / name).read_bytes()).hexdigest() == sha, name


def test_rebound_runner_functions_are_original_code_objects():
    for name, rebound in st.REBOUND_RUNNER.items():
        fn = getattr(st, name)
        orig = m.validate_completion if name == "_validate_base" else getattr(m, name)
        assert fn.__code__ is orig.__code__, name
        for key in rebound:
            assert fn.__globals__[key] is getattr(st, key), (name, key)
        assert all(fn.__globals__[k] is v for k, v in vars(m).items() if k not in rebound), name
    assert st.crosscheck.__code__ is m.crosscheck.__code__ and st.crosscheck.__globals__["load_records"] is st.load_records
    assert st.evaluation_tables.__code__ is m.evaluation_tables.__code__
    assert st.evaluation_tables.__globals__["PAYLOADS"] == (st.TRAFFIC,)
    assert st.evaluation_tables.__globals__["item_name"] is off.item_name


def test_measure_copies_change_only_the_listed_lines():
    # 원문에 바꿀 줄 묶음이 정확히 한 번씩 있다(정적 켬 원문·결정 72 파생 원문·전환 원문).
    static_src = "".join(inspect.getsourcelines(cs.measure)[0])
    derived_src, _ = nb.derived_measure_source()
    trans_src = "".join(inspect.getsourcelines(m.measure_transition)[0])
    for text, reps in ((static_src, st.STATIC_REPLACEMENTS), (derived_src, st.STATIC_REPLACEMENTS),
                       (trans_src, st.TRANSITION_REPLACEMENTS)):
        for old, new in reps:
            assert text.count(old) == 1 and new != old
            if "_traffic_capture" in new:  # 정적 플로우 확인: inspect 람다의 함수 이름 하나만 바뀐다
                assert new == old.replace("_capture(env, num_vo)", "_traffic_capture(task, env, num_vo)")
            else:  # 그 밖: 3GPP 분기를 앞에 더하고 원래 줄은 모두 남는다(16000 B 분기 그대로)
                assert "TRAFFIC_TR38838M1" in new and all(line.lstrip() in new for line in old.splitlines())
    # 사본 = 원문 + 바꾼 줄뿐(다른 글자는 그대로)
    text, _ = st.static_measure_source(False)
    want = static_src
    for old, new in st.STATIC_REPLACEMENTS:
        want = want.replace(old, new)
    assert text == want
    # 바뀐 원문이면 멈춘다
    with pytest.raises(RuntimeError, match="정확히 한 번"):
        st.derive_source(static_src.replace("_capture(env, num_vo)", "_capture(env,num_vo)"), st.STATIC_REPLACEMENTS)
    with pytest.raises(RuntimeError, match="정확히 한 번"):
        st.derive_source(static_src + static_src, st.STATIC_REPLACEMENTS)


def test_measure_copies_bind_the_runner_names_and_leave_originals_alone():
    for fn, check, pol in ((st._MEASURE_STATIC, m.static_check_params, m.static_policy_spec),
                           (st._MEASURE_STATIC_OFF, off.static_check_params, off.static_policy_spec)):
        g = fn.__globals__
        assert fn.__code__.co_filename == cs.__file__
        assert g["_check_params"] is check and g["_policy_spec"] is pol and g["build_scenario"] is st.build_scenario
        assert g["_traffic_capture"] is st._traffic_capture and g["TRAFFIC_TR38838M1"] == st.TRAFFIC
    assert st._MEASURE_STATIC_OFF.__globals__["_expected_active"] is off.expected_active
    g = st.measure_transition.__globals__
    assert st.measure_transition.__code__.co_filename == m.__file__
    for name in off.REBOUND_TRANSITION:
        assert g[name] is getattr(off, name), name
    assert g["build_transition_scenario"] is st.build_transition_scenario
    # 원래 모듈의 함수·전역은 그대로
    assert vars(cs)["measure"].__globals__ is vars(cs) and vars(cs)["build_scenario"].__module__ == cs.__name__
    assert vars(m)["measure_transition"].__globals__ is vars(m) and m.build_transition_scenario.__module__ == m.__name__
    assert "TRAFFIC_TR38838M1" not in vars(cs) and "TRAFFIC_TR38838M1" not in vars(m)


def test_importing_the_runner_does_not_change_existing_plans():
    """기존 러너의 계획 값(작업 목록·설계)은 이 러너를 import해도 같다(다른 프로세스 대조)."""
    code = ("import sys, hashlib; sys.path.insert(0, %r); %s from experiments import s3_menu_v2 as m, s3_menu_v2_off as o, "
            "cwds_screen as cs; print(cs.sha(cs.canonical([m.enumerate_tasks(), m.design(), o.design('decision72')])))")
    a = subprocess.run([sys.executable, "-c", code % (str(REPO), "")], capture_output=True, text=True, check=True).stdout
    b = subprocess.run([sys.executable, "-c", code % (str(REPO), "import experiments.s3_tr38838;")],
                       capture_output=True, text=True, check=True).stdout
    assert a == b and len(a.strip()) == 64


# ----------------------------------------------------------------------
# 2. 계획 모양
# ----------------------------------------------------------------------
def fake_refs() -> dict:
    refs = {}
    for t in st.gate_tasks(None):
        sched = t.get("schedule")
        if t["reference_key"].startswith("k15|evaluation"):
            sched = [M6 + BE5, OFF, M6 + BE5]
        refs[t["reference_key"]] = dict(path=f"x/{t['reference_key']}.json", task_id="t", result_sha="0" * 64,
                                        rl_sha256="0" * 64, plan_sha="0" * 64, schedule=sched,
                                        binding=dict(eval_plan_sha="e" * 64, policy="P2", schedule=sched)
                                        if t["reference_key"].startswith("k15|evaluation") else None)
    return refs


def test_plan_shape_and_counts():
    plan = st.plan_value("a" * 40, {"x": "y"}, fake_refs())
    tasks = plan["tasks"]
    c = plan["counts"]
    assert (c["total"], c["gate"], c["selection_static"], c["selection_transition"], c["evaluation_candidates"],
            c["crosscheck"]) == (303, 8, 135, 90, 70, 2)
    assert (c["evaluation_base"], c["evaluation_variant_min"], c["evaluation_variant_max"]) == (30, 20, 40)
    assert len({t["task_id"] for t in tasks}) == len(tasks) == 303 and len({t["task_key"] for t in tasks}) == 303
    gate = [t for t in tasks if t["group"] == "gate"]
    assert [t["task_id"] for t in gate] == plan["subsets"]["gate"] == [f"tr-{i:03d}" for i in range(8)]
    assert all(t["traffic"] == st.SPREAD and t["payload"] == 16000 and t["stage"] == "gate" for t in gate)
    assert all(t["traffic"] == st.TRAFFIC and t["payload"] == st.TRAFFIC and t["jitter"] is False
               for t in tasks if t["group"] != "gate")
    # 관문 작업의 물리 축 = 기존 작업 dict(K14 관문·K15 정적 끔·K15 평가 작업 모양)
    olds = [m._static_task(s["payload"], s["composition"], s["item"], s["seed"]) if s["kind"] == "static"
            else m._transition_task("selection", s["payload"], s["scenario"], s["seed"], item=s["item"])
            for s in st.GATE_K14_SPECS]
    olds.append(off.static_off_task(16000, "vo12_be12", 1))
    olds.append(m._transition_task("evaluation", 16000, "S3a", 19, policy="P2"))
    for new, old in zip(gate, olds):
        assert {k: new.get(k) for k in st.GATE_TASK_AXES} == {k: old.get(k) for k in st.GATE_TASK_AXES}
    assert gate[-1]["schedule"] == [M6 + BE5, OFF, M6 + BE5] and gate[-1]["binding"]["policy"] == "P2"
    static = [t for t in tasks if t["stage"] == "selection" and t["kind"] == "static"]
    assert {(t["composition"], t["item"], t["seed"]) for t in static} == {
        (c_, i, s) for c_ in st.COMPOSITIONS for i in ITEMS for s in st.SELECTION_SEEDS}
    ev_tasks = [t for t in tasks if t["stage"] == "evaluation"]
    assert sorted({(t["policy"], t["variant"]) for t in ev_tasks}, key=str) == sorted(
        {("P0", None), ("AGILE-HIGH", None), ("AGILE-LOW", None)} | {(p, v) for p in ("P1star", "P2") for v in st.VARIANTS},
        key=str)
    cross = [t for t in tasks if t["task_id"] in plan["subsets"]["cpython-crosscheck"]]
    assert [(t["kind"], t["item"], t["seed"]) for t in cross] == [("static", m.M2 + BE5, 2), ("transition", OFF, 3)]
    assert plan["traffic"] == st.traffic_spec() and plan["design"]["traffic"] == st.traffic_spec()


def test_dry_run_estimate_and_text():
    plan = st.create_plan(None, dry_run=True)
    text = st.plan_text(plan, 10)
    assert "작업 303개" in text and "dry-run" in text and "실행 수 283–303" in text
    e = st.estimate(plan["counts"], 10)
    assert e["runs"] == [283, 303] and e["selection_min"] == [41.4, 55.2] and e["evaluation_min"] == [9.0, 16.8]
    assert e["gate_min"] == [3.0, 4.0]  # 관문은 16000 B 실행(3–4분)


def test_load_plan_refuses_dry_run_plan(tmp_path):
    plan = st.create_plan(None, dry_run=True)
    plan["git_commit"] = "a" * 40
    p = tmp_path / "plan.json"
    p.write_bytes(cs.canonical(plan))
    with pytest.raises(ValueError, match="dry-run"):
        st.load_plan(p)


# ----------------------------------------------------------------------
# 3. 선택 = K15 함수
# ----------------------------------------------------------------------
def _inputs(rng, ties=False):
    def val():
        return float(rng.choice((10000, 12000))) if ties else float(rng.randint(5000, 30000))

    static = {c: {i: [val() for _ in range(3)] for i in ITEMS} for c in st.COMPOSITIONS}
    be = {c: {i: [rng.randint(1, 9) * 10 ** 6 for _ in range(3)] for i in ITEMS} for c in st.COMPOSITIONS}
    trans = {sc: {i: [[val(), val(), val()] for _ in range(3)] for i in ITEMS} for sc in st.SCENARIOS}
    for i in ITEMS:
        if m.is_be5(i):  # BE 없는 조성: X와 X+BE5가 같다(실제처럼 — 결정 66 이어받기가 일어난다)
            static["vo12_be0"][i] = list(static["vo12_be0"][m.item_parts(i)[0]])
            be["vo12_be0"][i] = list(be["vo12_be0"][m.item_parts(i)[0]])
    return st._jl(dict(static_p95_us=static, be_success_bytes=be, transition_phase_p95_us=trans))


@pytest.mark.parametrize("seed", range(8))
def test_selection_equals_k15_select_both(seed):
    x = _inputs(random.Random(seed), ties=seed % 2 == 1)
    mine = st.select_both(x)
    k15 = off._jl(off.select_both({"16000": x, "160": x}, ITEMS))
    assert mine["original"] == k15["original"]["16000"] and mine["beguard"] == k15["beguard"]["16000"]
    assert mine["guard"] == k15["guard"]["16000"]


def test_bindings_reuse_rule():
    plan = st.plan_value("a" * 40, {}, fake_refs())
    x = _inputs(random.Random(3))
    sel = st.select_both(x)
    b = st.bindings_from(plan, sel)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    sched = st.schedules_by_variant(sel)
    assert set(b) == set(plan["subsets"]["evaluation"])
    for tid, x_ in b.items():
        t = tasks[tid]
        if t["policy"] in st.BASE_POLICIES:
            assert x_ == dict(policy=t["policy"], variant=None, schedule=None, action="run", source=tid)
        elif t["variant"] == "beguard" and sched["beguard"][t["scenario"]][t["policy"]] == sched["original"][t["scenario"]][t["policy"]]:
            src = tasks[x_["source"]]
            assert x_["action"] == "reuse" and (src["variant"], src["policy"], src["scenario"], src["seed"]) == (
                "original", t["policy"], t["scenario"], t["seed"])
        else:
            assert x_["action"] == "run" and x_["source"] == tid
            assert x_["schedule"] == sched[t["variant"]][t["scenario"]][t["policy"]]


# ----------------------------------------------------------------------
# 4. 트래픽 혼합 거부·소스 SHA
# ----------------------------------------------------------------------
def _tr_record(kind="transition"):
    params = st.traffic_spec()["params"]
    block = dict(traffic=st.TRAFFIC)
    if kind == "static":
        return dict(result=dict(measurement=dict(block, vo_flow=params), input_sha256="a" * 64))
    return dict(result=dict(vo_flow=params, group_diagnostics=block, input_sha256="a" * 64))


def test_traffic_mixing_is_refused():
    plan = st.plan_value("a" * 40, {}, fake_refs())
    tasks = plan["tasks"]
    gate = next(t for t in tasks if t["group"] == "gate" and t["kind"] == "transition")
    trans = next(t for t in tasks if t["stage"] == "selection" and t["kind"] == "transition")
    static = next(t for t in tasks if t["stage"] == "selection" and t["kind"] == "static")
    spec = plan["traffic"]
    st.check_record_traffic(_tr_record(), trans, spec)
    st.check_record_traffic(_tr_record("static"), static, spec)
    spread_trans = dict(result=dict(vo_flow=dict(arrival="spread"), group_diagnostics=dict(worst=1), input_sha256="b"))
    st.check_record_traffic(spread_trans, gate, spec)
    cases = [
        (spread_trans, trans, spec, "플로우"),                                 # 16000 B 기록을 3GPP 작업으로
        (_tr_record(), gate, spec, "펼쳐 넣기"),                                 # 3GPP 기록을 16000 B 관문으로
        (_tr_record(), dict(trans, traffic=st.SPREAD), spec, "계획"),            # 작업 트래픽 ≠ 계획
        (_tr_record(), dict(trans, jitter=True), spec, "계획"),                  # 지터만 다름
        (_tr_record(), trans, st.traffic_spec(st.TRAFFIC, True), "계획"),        # 계획이 지터 켬
        (_tr_record(), dict(gate, traffic=st.TRAFFIC), spec, "관문"),            # 관문 작업이 3GPP
        (_tr_record(), {k: v for k, v in trans.items() if k != "traffic"}, spec, "트래픽이 없다"),
    ]
    for rec, task, sp, msg in cases:
        with pytest.raises(ValueError, match=msg):
            st.check_record_traffic(rec, task, sp)
    bad = copy.deepcopy(_tr_record())
    bad["result"]["vo_flow"]["rate_bps"] = 20_000_000  # 다른 TR 상수로 돈 기록
    with pytest.raises(ValueError, match="플로우"):
        st.check_record_traffic(bad, trans, spec)
    bad = copy.deepcopy(_tr_record("static"))
    del bad["result"]["measurement"]["traffic"]
    with pytest.raises(ValueError, match="프레임 진단"):
        st.check_record_traffic(bad, static, spec)
    with pytest.raises(ValueError, match="트래픽"):
        st.selection_inputs({"x": dict(task=dict(static, traffic=st.SPREAD), result={})})


def _write_plan(path, plan):
    path.write_bytes(cs.canonical(plan))
    return path


def test_load_plan_refuses_changed_traffic_or_tasks(tmp_path):
    plan = st.plan_value("a" * 40, {"x": "y"}, fake_refs())
    st.load_plan(_write_plan(tmp_path / "ok.json", plan))
    bad = copy.deepcopy(plan)
    bad["traffic"]["params"]["fps"] = 30
    with pytest.raises(ValueError, match="트래픽"):
        st.load_plan(_write_plan(tmp_path / "a.json", bad))
    bad = copy.deepcopy(plan)
    bad["tasks"][20]["traffic"] = st.SPREAD
    with pytest.raises(ValueError, match="작업 목록"):
        st.load_plan(_write_plan(tmp_path / "b.json", bad))


def test_tr_constant_change_changes_source_sha_and_stops_run(tmp_path):
    """TR 상수 블록(`tr38838_inputs.py`)이 바뀌면 그 파일의 SHA만 바뀌고, 계획의 SHA와 다르면 `run`이 배정 전에 멈춘다."""
    repo = tmp_path / "repo"
    sources = st.source_hashes()
    for name in sources:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, repo / name)
    path = repo / "experiments" / "tr38838_inputs.py"
    text = path.read_text(encoding="utf-8")
    assert text.count("RATE_BPS = 10_000_000\n") == 1
    path.write_text(text.replace("RATE_BPS = 10_000_000\n", "RATE_BPS = 20_000_000\n"), encoding="utf-8")
    changed = st.source_hashes(repo)
    assert {k for k in sources if sources[k] != changed[k]} == {"experiments/tr38838_inputs.py"}
    plan = st.plan_value("a" * 40, changed, fake_refs())  # 다른 상수로 만든 계획(그 상수의 SHA)
    p = _write_plan(tmp_path / "plan.json", plan)
    with pytest.raises(ValueError, match="소스 SHA"):
        st.verify_sources(st.load_plan(p))
    with pytest.raises(ValueError, match="소스 SHA"):
        st.run_tasks(p, tmp_path / "out", subset="gate", workers=0)


# ----------------------------------------------------------------------
# 5. 전 과정(합성 기록, 짧은 시간 축)
# ----------------------------------------------------------------------
SMALL = dict(EPISODE_US=3_000_000, WARMUP_US=500_000, WINDOW_US=500_000)
_INPUTS = {}


def patch_small(mp):
    for k, v in SMALL.items():
        mp.setattr(st, k, v)


def item_base_us(item, n_vo) -> int:
    """합성 지연 기준(µs) — 정적 선택과 같은 방향(VO4 조성 → M6+BE5, VO12 조성 → 끔이 가장 낮다)이라 S3a의 P2가 고정 항목보다
    뚜렷이 낮다(결정 28 관문 충족 칸 = 비율 칸이 생긴다). S3b는 P2 = P1* = 끔이라 분모 0(ms 칸)."""
    best = M6 + BE5 if n_vo == 4 else OFF
    if item == best:
        return 3000
    return 9000 if item in (OFF, M6 + BE5) else 5000 + 150 * (ITEMS.index(item) % 7)


def static_value(task) -> float:
    c, i, s = task["composition"], task["item"], task["seed"]
    if c == "vo4_be12":
        v = 5000.0 if i == M6 + BE5 else (5100.0 if i == m.M2 + BE5 else 6000.0 + ITEMS.index(i))
    else:
        v = 4000.0 if i == OFF else 7000.0 + ITEMS.index(i)
    return v + s


def static_be(task) -> int:
    base = 50_000_000 if st.COMPOSITIONS[task["composition"]][1] else 0
    return base - (2_000_000 if task["item"].endswith(BE5) else 0) + task["seed"]


def _tr_inputs(task):
    key = (task["seed"], task["scenario"], task["episode_us"], task["warmup_us"], task["window_us"])
    if key not in _INPUTS:
        layout = tri.s3_layout(task["scenario"], episode_us=task["episode_us"], warmup_us=task["warmup_us"],
                               window_us=task["window_us"])
        _INPUTS[key] = (layout, *tri.input_data(task["seed"], layout))
    return _INPUTS[key]


def synth_vo(task, schedule):
    """3GPP 입력 + 항목별 합성 지연 → `cwds_screen._capture`의 `vo` 모양(성공은 FIFO·시간 순, 끝을 넘으면 큐)."""
    layout, records, frames = _tr_inputs(task)
    phase_us = task["episode_us"] // 3
    vo = {sta: dict(success=[], queue=[], dropped=[], drops=dict(retry=0, lifetime=0), active=True) for sta in range(1, 13)}
    last = {}
    comps = st.PHASE_COMPOSITIONS[task["scenario"]]
    for r in records:
        k = min(2, r["epoch_us"] // phase_us)
        item = schedule[k] if schedule else M4
        # 프레임 23개에 하나(약 4 % — p95 위치는 거의 그대로)는 7 ms 늦춘다: 보조 PDB 10 ms 경계를 지나 30 ms·10 ms 값이 달라지게(결정 109
        # 보조 열의 요약·audit 대조가 의미 있게).
        done = r["enqueue_us"] + item_base_us(item, st.COMPOSITIONS[comps[k]][0]) + 37 * r["fragment_id"] \
            + (r["frame_id"] * 131 + r["sta_id"] * 17) % 700 + (7_000 if r["frame_id"] % 23 == 5 else 0)
        done = max(done, last.get(r["sta_id"], 0))
        v = vo[r["sta_id"]]
        if done < task["episode_us"] and not v["queue"]:
            v["success"].append((r["enqueue_us"], r["size_bytes"], done))
            last[r["sta_id"]] = done
        else:
            v["queue"].append((r["enqueue_us"], r["size_bytes"]))
    return layout, records, frames, vo


def fake_measure(task, schedule=None, *, trace=True):
    """합성 측정 — 검증·요약·audit가 읽는 키를 실제 측정과 같은 모양으로(구간 p95는 RL 부가 파일의 조각에서 다시 낼 수 있게)."""
    traffic = task.get("traffic", st.SPREAD)
    fp = cs.sha(cs.canonical([task.get(k) for k in st.GATE_TASK_AXES] + [schedule]))
    if task["kind"] == "static":
        v = static_value(task) if traffic == st.TRAFFIC else 9999.0 + task["seed"]
        meas = (dict(traffic=st.TRAFFIC, vo_flow=st.traffic_spec()["params"], worst_sta_group_completion_p95_us=v)
                if traffic == st.TRAFFIC else dict(worst_sta_fragment_p95_us=v))
        result = dict(format=st.FORMAT, task=task, item=task["item"], fingerprint=fp,
                      primary=dict(metric="worst_vo_p95_us", value_us=v),
                      secondary=dict(harness_worst_vo_p95_us=v, group_completion_p95_us=None),
                      be=dict(model_success_bytes=static_be(task)), measurement=meas, input_sha256="c" * 64,
                      checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                                  ds_cts_counts_consistent=True, trace_complete=True))
        return st._jl(result), dict(format=1, task_id=task.get("task_id"), task_key=task.get("task_key"), v=v), {}
    sched = schedule if schedule is not None else None
    layout, records, frames, vo = synth_vo(task, sched)
    phases, frags = [], dict(sta_id=[], enqueue_us=[], success_us=[])
    for sta in sorted(vo):
        for e, _, t in vo[sta]["success"]:
            frags["sta_id"].append(sta)
            frags["enqueue_us"].append(e)
            frags["success_us"].append(t)
        for e, _ in vo[sta]["queue"]:
            frags["sta_id"].append(sta)
            frags["enqueue_us"].append(e)
            frags["success_us"].append(-1)
    phase_us = task["episode_us"] // 3
    for k, comp in enumerate(st.PHASE_COMPOSITIONS[task["scenario"]]):
        n_vo, n_be = st.COMPOSITIONS[comp]
        start = max(k * phase_us, task["warmup_us"])
        end = (k + 1) * phase_us
        stas = list(range(1, n_vo + 1))
        per = {s: [] for s in stas}
        for sid, e, t in zip(frags["sta_id"], frags["enqueue_us"], frags["success_us"]):
            if sid in per and t >= 0 and start <= t < end:
                per[sid].append(t - e)
        p95 = st._a_phase_p95(dict(fragments=frags), start, end, stas)
        item = (sched or [M4] * 3)[k]
        be = (40_000_000 if n_be else 0) - (3_000_000 if item.endswith(BE5) and n_be else 0) + task["seed"]
        phases.append(dict(label=f"p{k + 1}-vo{n_vo}-be{n_be}", composition=comp, vo=n_vo, be=n_be, be_active=n_be > 0,
                           start_us=start, end_us=end, kpi_sta_ids=stas, worst_vo_p95_us=p95,
                           be_success_bytes=dict(sta=be, ap=0, total=be), be_txop_attempts=dict(sta=10, ap=1, total=11),
                           ds_cts=dict(events=1, received_events=1, collided_events=0, ds_cts_frames=1),
                           vo_drops=dict(retry=0, lifetime=0)))
    if traffic == st.TRAFFIC:
        sp = [dict(label=p["label"], start_us=p["start_us"], end_us=p["end_us"], sta_ids=p["kpi_sta_ids"]) for p in phases]
        groups = st.frame_block(task, records, frames, vo, sp, True)
        flow = st.traffic_spec()["params"]
    else:
        groups, flow = dict(worst_sta_group_completion_p95_us=1.0), dict(arrival="spread")
    whole_be = sum(p["be_success_bytes"]["total"] for p in phases)
    result = dict(format=st.FORMAT, task=task, kind="transition", payload=task["payload"], scenario=task["scenario"],
                  policy=task["name"], seed=task["seed"], episode_us=task["episode_us"], window_us=task["window_us"],
                  schedule=sched, fingerprint=fp, phases=phases,
                  whole=dict(be_success_bytes=dict(sta=whole_be, ap=0, total=whole_be),
                             be_txop_attempts=dict(sta=30, ap=3, total=33), ds_cts=dict(events=3, received_events=3)),
                  transition_worst_vo_p95_us={"1000000": 1.0, "2000000": 1.0}, parameter_changes=0,
                  group_diagnostics=groups, vo_flow=flow, input_sha256=st._digests(records)[0],
                  checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                              trace_complete=True, windows_match_successes=True, phases_recomputed=True))
    rl = dict(format=1, task_id=task.get("task_id"), task_key=task.get("task_key"), kind="transition",
              phases=[dict(label=p["label"], start_us=p["start_us"], end_us=p["end_us"], kpi_sta_ids=p["kpi_sta_ids"])
                      for p in phases], fragments=frags)
    return st._jl(result), st._jl(rl), {}


def write_reference(root: Path, task: dict, schedule, binding) -> dict:
    """관문 기준 기록(기존 실행이 쓴 것과 같은 모양) — 같은 합성 측정을 원래 작업 dict로."""
    out = root / "main"
    result, rl, _ = fake_measure(task, schedule)
    info = cs.immutable_gzip_json(out / "rl_series" / f"{task['task_id']}.json.gz", rl)
    rec = dict(format=st.FORMAT, status="complete", task=task, plan_sha="0" * 64, binding=binding, result=result,
               result_sha=cs.sha(cs.canonical(result)), runtime=dict(python_implementation="PyPy"), rl_series=info)
    path = out / "tasks" / f"{task['task_id']}.json"
    cs.immutable_json(path, rec)
    return dict(path=str(path), task_id=task["task_id"], result_sha=rec["result_sha"], rl_sha256=info["sha256"],
                plan_sha="0" * 64, schedule=schedule, binding=binding)


def make_references(root: Path) -> dict:
    refs = {}
    for i, t in enumerate(st.gate_tasks(None)):
        key = t["reference_key"]
        orig = {k: v for k, v in t.items() if k not in ("traffic", "jitter", "reference_key", "reference", "group", "stage",
                                                         "binding", "schedule", "variant")}
        orig.update(task_id=f"old-{i:03d}", task_key="k", stage="selection", group="static")
        sched = binding = None
        if t["kind"] == "transition":
            if key.startswith("k15|evaluation"):
                sched = [M6 + BE5, OFF, M6 + BE5]
                binding = dict(eval_plan_sha="e" * 64, policy="P2", schedule=sched)
                orig.update(stage="evaluation")
            else:
                sched = [t["item"]] * 3
        refs[key] = write_reference(root / key.split("|")[0], orig, sched, binding)
    return st._jl(refs)


def build_world(root: Path) -> dict:
    """합성 전 과정: 계획 → 관문 → compat → 선택 → freeze → 평가 → 교차 확인(다른 폴더, 같은 합성 측정) → summarize → audit."""
    refs = make_references(root / "refs")
    plan = st.plan_value("a" * 40, st.source_hashes(), refs)
    path = _write_plan(root / "plan.json", plan)
    out = root / "main"
    kw = dict(workers=0, measure_fn=fake_measure)
    st.run_tasks(path, out, subset="gate", **kw)
    code, compat = st.run_compat(path, out)
    st.run_tasks(path, out, subset="selection", **kw)
    ev_plan = st.freeze(path, out)
    st.run(path, out, subset="evaluation", **kw)
    cpy = root / "cpython"
    st.run_tasks(path, cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", **kw)
    xcode, cross = st.crosscheck(path, out, cpy, root / "crosscheck.json")
    summary = st.summarize(path, out, crosscheck_path=root / "crosscheck.json")
    acode, aud = st.audit(path, out, crosscheck_path=root / "crosscheck.json")
    return dict(root=root, path=path, out=out, plan=plan, refs=refs, compat=compat, compat_code=code, eval_plan=ev_plan,
                cross_code=xcode, summary=summary, audit_code=acode, audit=aud)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        patch_small(mp)
        yield build_world(tmp_path_factory.mktemp("s3tr"))


@pytest.fixture
def small(monkeypatch):
    patch_small(monkeypatch)


def test_world_end_to_end(world, small):
    assert world["compat_code"] == 0 and world["compat"]["status"] == "PASS" and world["compat"]["compared"] == 8
    assert all(c["equal"] and c["fingerprint_equal"] for c in world["compat"]["comparisons"])
    assert world["cross_code"] == 0 and world["audit_code"] == 0, world["audit"]["findings"][:3]
    ev_plan = world["eval_plan"]
    sel = ev_plan["selection"]
    assert sel["original"]["p2_by_composition"] == dict(vo4_be12=M6 + BE5, vo12_be12=OFF, vo12_be0=OFF)
    assert sel["beguard"]["p2_by_composition"]["vo4_be12"] in (M6 + BE5, M4, m.M2 + BE5)
    assert ev_plan["counts"]["evaluation_runs"] + ev_plan["counts"]["evaluation_reused"] == 70
    s = world["summary"]
    assert s["traffic"] == st.traffic_spec() and s["judgement"].startswith("none")
    assert set(s["evaluation"]) == set(st.VARIANTS) and set(s["evaluation"]["beguard"]) == {st.TRAFFIC}
    fr = {(r["variant"], r["policy"], r["scenario"]): r for r in s["frames"]}
    assert fr[(None, "P0", "S3a")]["frame_completion_mean_us"] is not None
    assert all(r["vo_drops"] == 0 for r in s["frames"])
    items = (world["out"] / "summary" / "items.csv").read_text().splitlines()
    assert items[0].startswith("variant,scenario,phase") and len(items) > 1


def test_world_gate_is_enforced_and_eval_needs_freeze(world, small, tmp_path):
    out = tmp_path / "x"
    with pytest.raises(ValueError, match="관문 compat PASS"):
        st.run_tasks(world["path"], out, subset="selection", workers=0, measure_fn=fake_measure)
    shutil.copytree(world["out"] / "tasks", out / "tasks")
    shutil.copytree(world["out"] / "rl_series", out / "rl_series")
    shutil.copyfile(world["out"] / "compat.json", out / "compat.json")
    with pytest.raises(ValueError, match="freeze"):
        st.run(world["path"], out, subset="evaluation", workers=0, measure_fn=fake_measure)


def test_world_compat_detects_a_changed_reference(world, small, tmp_path):
    root = tmp_path / "w"
    shutil.copytree(world["root"], root)
    refs = st._jl({k: dict(v, path=v["path"].replace(str(world["root"]), str(root))) for k, v in world["refs"].items()})
    plan = st.plan_value("a" * 40, st.source_hashes(), refs)
    path = _write_plan(root / "plan2.json", plan)
    out = root / "main2"
    st.run_tasks(path, out, subset="gate", workers=0, measure_fn=fake_measure)
    key = next(k for k in refs if k.startswith("k14|static"))
    rpath = Path(refs[key]["path"])
    rec = cs.read_json(rpath)
    rec["result"]["primary"]["value_us"] += 1
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    rpath.unlink()
    rpath.write_bytes(cs.canonical(rec))
    code, value = st.run_compat(path, out)
    assert code == 1 and value["status"] == "FAIL" and value["errors"] and "계획 때와 다르다" in value["errors"][0]["error"]


def test_world_audit_detects_tampering(world, small, tmp_path):
    root = tmp_path / "w"
    shutil.copytree(world["root"], root)
    out = root / "main"
    tid = next(iter(world["summary"]["records"]))
    tid = next(t for t in world["summary"]["records"] if t in world["plan"]["subsets"]["evaluation"])
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["phases"][0]["worst_vo_p95_us"] += 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    code, value = st.audit(root / "plan.json", out, crosscheck_path=root / "crosscheck.json")
    assert code == 1 and any("p95" in f["check"] or "record" in f["check"] for f in value["findings"])


def test_world_summary_refuses_changed_selection_record(world, small, tmp_path):
    root = tmp_path / "w"
    shutil.copytree(world["root"], root)
    out = root / "main"
    tid = world["plan"]["subsets"]["selection-static"][0]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["secondary"]["harness_worst_vo_p95_us"] += 5
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="평가 계획"):
        st.summarize(root / "plan.json", out, crosscheck_path=root / "crosscheck.json")


# ----------------------------------------------------------------------
# 6. 짧은 실제 실행
# ----------------------------------------------------------------------
STATIC_G = dict(episode_us=200_000, warmup_us=100_000)
TRANS_G = dict(episode_us=300_000, warmup_us=50_000, window_us=50_000)


def _ids(task):
    return dict(task, task_id="x-900", task_key="k")


def _strip(r):
    return st._jl({k: v for k, v in r.items() if k != "task"})


@pytest.mark.parametrize("which", ["k14-static-be5", "k15-static-off", "k15-eval-p2-off"])
def test_compat16000_new_path_reproduces_the_original(which):
    """새 경로를 `spread16000`으로 돌리면 원래 경로(K14 `s3_menu_v2.measure`·K15 `s3_menu_v2_off.measure`)와 결과(`task` 빼고)·
    RL 부가 파일이 바이트 단위로 같다 — 관문 compat-16000의 짧은 시간 축 판."""
    gate = dict(traffic=st.SPREAD, jitter=False, stage="gate", group="gate")
    if which == "k14-static-be5":
        t = _ids(dict(m._static_task(16000, "vo12_be0", M4 + BE5, 1), **STATIC_G))
        a, b = m.measure(t), st.measure(dict(t, **gate))
    elif which == "k15-static-off":
        t = _ids(dict(off.static_off_task(16000, "vo12_be12", 1, stage="replay"), **STATIC_G))
        a, b = off.measure(t), st.measure(dict(t, **gate))
    else:
        sched = [M6 + BE5, OFF, M6 + BE5]
        t = _ids(dict(m._transition_task("evaluation", 16000, "S3a", 19, policy="P2"), **TRANS_G))
        a, b = off.measure(t, sched), st.measure(dict(t, schedule=sched, **gate), sched)
    assert _strip(a[0]) == _strip(b[0]) and st._jl(a[1]) == st._jl(b[1])
    rows = st.compare_gate(dict(t, **gate), dict(result=st._jl(b[0]), binding=None), st._jl(b[1]),
                           dict(result=st._jl(a[0]), task=t, binding=None), st._jl(a[1]))
    assert rows and all(r["equal"] for r in rows)


def test_tr_static_short_run_records_traffic_and_frames():
    t = _ids(dict(st.tr_static_task("vo4_be12", m.M2 + BE5, 2), **STATIC_G))
    result, rl, _ = st.measure(t)
    st.check_record_traffic(dict(result=st._jl(result)), t, st.traffic_spec())
    meas = result["measurement"]
    records, frames = tri.input_data(2, tri.static_layout(4, 12, STATIC_G["episode_us"]))
    assert result["input_sha256"] == st._digests(records)[0] and meas["vo_flow"] == tri.Tr38838Model1Flow(False).params()
    assert meas["fifo_checked"] is True and meas["frame_completion_available"] is True
    assert result["primary"]["value_us"] == result["secondary"]["harness_worst_vo_p95_us"] > 0
    assert set(meas["pdb_by_phase"]) == {result["phase_label"]} and meas["counts"]["frames"] == len(frames)
    assert sorted(set(rl["fragments"]["sta_id"])) == [1, 2, 3, 4]
    assert result["params_check"]["explicit_be"] is False or result["params_check"]["mode"] == "param"


def test_tr_transition_short_run_off_schedule():
    t = _ids(dict(st.tr_transition_task("selection", "S3b", 3, item=OFF), **TRANS_G))
    result, rl, _ = st.measure(t, [OFF] * 3)
    st.check_record_traffic(dict(result=st._jl(result)), t, st.traffic_spec())
    g = result["group_diagnostics"]
    assert result["vo_flow"] == tri.Tr38838Model1Flow(False).params() and g["traffic"] == st.TRAFFIC
    layout = tri.s3_layout("S3b", **TRANS_G)
    records, frames = tri.input_data(3, layout)
    assert result["input_sha256"] == st._digests(records)[0] and g["counts"]["frames"] == len(frames)
    assert result["params_check"]["mode"] == "param_off" and result["checks"]["windows_match_successes"] is True
    assert [p["label"] for p in result["phases"]] == list(m.phase_labels("S3b"))
    assert set(g["pdb_by_phase"]) == set(m.phase_labels("S3b"))
    # 같은 작업 = 같은 결과(결정성)
    again, _, _ = st.measure(t, [OFF] * 3)
    assert st._jl(again) == st._jl(result)


def test_flow_check_refuses_a_task_with_another_traffic():
    t = _ids(dict(st.tr_static_task("vo4_be12", M4, 1), **STATIC_G, jitter=True))  # 빌더는 지터 켬, 작업도 켬 → 통과
    st.measure(t)
    with pytest.raises(ValueError):
        st._traffic_flow_info(dict(t, jitter=False), tri.Tr38838Model1Flow(True))


# ----------------------------------------------------------------------
# 7. 입력 확인(합성)
# ----------------------------------------------------------------------
def _vo_from(records, drop_first=False, swap=False, lose=False):
    vo = {}
    for r in records:
        v = vo.setdefault(r["sta_id"], dict(success=[], queue=[], dropped=[], drops=dict(retry=0, lifetime=0)))
        v["success"].append((r["enqueue_us"], r["size_bytes"], r["enqueue_us"] + 100 + r["fragment_id"]))
    sta = next(iter(vo))
    if drop_first:
        e, b, _ = vo[sta]["success"].pop(0)
        vo[sta]["dropped"].append((e, b))
        vo[sta]["drops"]["retry"] = 1
    if swap:  # 다른 프레임의 조각과 자리를 바꾼다(투입 시각이 다르다 — 다중집합은 같고 FIFO 순서만 어긋난다)
        s = vo[sta]["success"]
        j = next(i for i, x in enumerate(s) if x[0] != s[0][0])
        s[0], s[j] = (s[j][0], s[j][1], s[0][2]), (s[0][0], s[0][1], s[j][2])
    if lose:
        vo[sta]["success"].pop()
    return vo


def _windows(vo, window_us, episode_us):
    out = [{} for _ in range(episode_us // window_us)]
    for sta, v in sorted(vo.items()):
        for e, _, t in v["success"]:
            out[t // window_us].setdefault(sta, []).append(t - e)
    return out


def test_check_vo_inputs_multiset_fifo_and_drops():
    records, _ = tri.input_data(5, tri.static_layout(4, 12, 200_000))
    vo = _vo_from(records)
    assert st.check_vo_inputs(records, vo, _windows(vo, 100_000, 200_000), 100_000, 200_000) is True
    vo = _vo_from(records, drop_first=True)
    assert st.check_vo_inputs(records, vo, _windows(vo, 100_000, 200_000), 100_000, 200_000) is False
    vo = _vo_from(records, swap=True)
    with pytest.raises(ValueError, match="순서"):
        st.check_vo_inputs(records, vo, _windows(vo, 100_000, 200_000), 100_000, 200_000)
    vo = _vo_from(records, lose=True)
    with pytest.raises(ValueError, match="다중집합"):
        st.check_vo_inputs(records, vo, _windows(vo, 100_000, 200_000), 100_000, 200_000)
    vo = _vo_from(records)
    w = _windows(vo, 100_000, 200_000)
    w[0][1] = w[0][1][:-1]
    with pytest.raises(ValueError, match="창별"):
        st.check_vo_inputs(records, vo, w, 100_000, 200_000)


# ----------------------------------------------------------------------
# 8. 결정 109 — 보조 PDB 10 ms가 측정 기록·S3 상한 요약에 함께 실린다
# ----------------------------------------------------------------------
def test_frame_block_carries_primary_and_aux_pdb():
    """`frame_block`(정적·전환·RL 측정 사본이 모두 부르는 곳): 주 PDB 키(30 ms) 그대로 + 보조 키(10 ms) = 같은 함수를 10 ms로 부른 값."""
    from experiments import tr38838_metrics as trm

    task = dict(seed=4, scenario="S3a", episode_us=3_000_000, warmup_us=500_000, window_us=500_000)
    _, records, frames, vo = synth_vo(task, [M6 + BE5, OFF, M6 + BE5])
    phases = [dict(label=f"p{k + 1}", start_us=max(k * 1_000_000, 500_000), end_us=(k + 1) * 1_000_000,
                   sta_ids=list(range(1, (12 if k == 1 else 4) + 1))) for k in range(3)]
    g = st.frame_block(task, records, frames, vo, phases, True)
    assert (g["pdb_us"], g["pdb_aux_us"], g["pdb_target"]) == (30_000, 10_000, 0.99)
    successes = {s: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]] for s, v in vo.items()}
    queued = {s: list(v["queue"]) for s, v in vo.items()}
    dropped = {s: [] for s in vo}
    for budget, key in ((30_000, "pdb"), (10_000, "pdb_aux")):
        fm = trm.frame_metrics(records, frames, successes, queued, dropped, phases=phases, warmup_us=500_000,
                               episode_us=3_000_000, pdb_us=budget, target=0.99)
        assert st._jl(g[key + "_whole"]) == st._jl(fm["pdb_whole"]) and st._jl(g[key + "_by_phase"]) == st._jl(fm["pdb_by_phase"])
    # 합성 지연(3–10.4 ms)이 10 ms 경계를 지나 두 PDB 값이 실제로 다르다(audit 대조가 의미 있게)
    assert g["pdb_aux_whole"]["pooled_rate"] < g["pdb_whole"]["pooled_rate"]
    assert "decision 109" in g["definitions"]["pdb_satisfaction"]


def test_world_summary_has_aux_pdb_columns(world, small):
    """S3 상한 요약: 프레임 표에 보조(10 ms) 평균, items.csv에 보조 열, summary.md에 주 30 ms·보조 10 ms 표시."""
    import csv as _csv

    s = world["summary"]
    for r in s["frames"]:
        assert set(r["pdb_aux_mean"]) == set(r["pdb_mean"]) and r["pdb_aux_mean"]["whole"]["pooled_rate"] is not None
    assert any(r["pdb_aux_mean"]["whole"]["pooled_rate"] != r["pdb_mean"]["whole"]["pooled_rate"] for r in s["frames"])
    rows = list(_csv.DictReader((world["out"] / "summary" / "items.csv").open(encoding="utf-8")))
    assert {"pdb_aux_worst_sta_rate_mean", "pdb_aux_pooled_rate_mean", "pdb_aux_fraction_sta_meeting_target_mean"} <= set(rows[0])
    fr = {(r["variant"], r["policy"], r["scenario"]): r for r in s["frames"]}
    for row in rows:
        key = (None if row["policy"] in st.BASE_POLICIES else row["variant"], row["policy"], row["scenario"])
        want = fr[key]["pdb_aux_mean"]["whole" if row["phase"] == "whole" else row["phase"]]["pooled_rate"]
        assert float(row["pdb_aux_pooled_rate_mean"]) == want
    md = (world["out"] / "summary" / "summary.md").read_text()
    assert "주 PDB 30 ms" in md and "보조(PDB 10 ms, 결정 109)" in md and "저자 확인 전" not in md


# ----------------------------------------------------------------------
# 표준 타이밍 재실행 — 교차 확인 생략 기록(결정 129 D4 (나), `rerun_chain.py skip-crosscheck`)
# ----------------------------------------------------------------------
REASON_SKIP = "결정 129 D4 (나) — 바뀐 경로의 CPython 대조는 대표 실행으로 한 번만 했다"


def _skip_record(tmp_path, plan_path, representative, name="skip.json"):
    from experiments import rerun_chain as rc
    path = tmp_path / name
    cs.atomic_json(path, rc.make_crosscheck_skip(plan_path, reason=REASON_SKIP, representative=[representative]))
    return path


def _other_plan(tmp_path, plan_path):
    """같은 모양의 다른 계획(git_commit만 다름) — 그 계획의 생략 기록은 이 계획에서 거부돼야 한다."""
    other = tmp_path / "other_plan.json"
    other.write_bytes(cs.canonical(dict(cs.read_json(plan_path), git_commit="1" * 40)))
    return other


def test_crosscheck_skip_record_is_summarized(world, small, tmp_path):
    skip = _skip_record(tmp_path, world["path"], world["root"] / "crosscheck.json")
    s = st.summarize(world["path"], world["out"], crosscheck_path=skip, summary_dir=tmp_path / "s")
    assert s["checks"]["crosscheck"] == "SKIPPED" and s["checks"]["crosscheck_skip"]["reason"] == REASON_SKIP
    assert s["checks"]["crosscheck_interpreters"] == []
