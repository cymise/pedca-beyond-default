"""experiments/s3_tr38838.py `plan --jitter`(결정 116, 기본 끔)의 회귀 검사.

1. 기본 계획은 바뀌지 않는다 — 결정 116 이전 코드(b0a3bd4)에서 잰 SHA 고정, 새 인자 `jitter=False` = 인자 없음.
2. 지터 계획: 계획·설계 트래픽이 지터 켬, 3GPP 작업 전부 지터 켬, 관문 작업은 그대로(같은 task_id·task_key), 설계 결정에 116, 계획 SHA 다름.
3. CLI `plan --dry-run --jitter`는 쓰지 않고 수를 찍는다. `load_plan`은 지터 하나만 어긋나도 거부한다.
4. 기록 검증: 지터 작업 ↔ 지터 플로우만 통과, 계획 지터 ≠ 작업 지터 거부. 지터 정적 작업의 빌더 = 지터 플로우(시뮬레이션 없이).
5. 합성 전 과정(짧은 시간 축): 지터 계획으로 관문 → compat → 정적 선택 → (전환 선택 → freeze → 평가 → 교차 확인 → summarize → audit),
   기본 계획의 compat·출력 폴더와 섞이지 않음, 요약 표시 "지터 켬".
"""
from __future__ import annotations

import copy
import json
import shutil

import pytest

import test_s3_tr38838 as T
from experiments import cwds_screen as cs
from experiments import s3_tr38838 as st
from experiments import tr38838_inputs as tri

#: 결정 116 이전 코드(b0a3bd4 — `--jitter` 없음)에서 잰 값. 기본 계획이 바이트 단위로 같다는 증거(바뀌면 기본 계획이 바뀐 것이다).
PRE116_PLAN_SHA_NO_REFS = "ce941ba249d0448762c2d70079b81a8041aa415acc5d5c37c2cab350149ff4c7"
PRE116_PLAN_SHA_FAKE_REFS = "fb2c83c60c9e760f233e58fcb050a9144b4052c5e32964cf778355e1af3e826f"
PRE116_DESIGN_SHA = "b3dc78d64b53bc49df87be12d2928c76fbe7e836712e3186bfd73e4cd1c0b979"


def _sha(value) -> str:
    return cs.sha(cs.canonical(value))


# ----------------------------------------------------------------------
# 1. 기본 계획은 그대로
# ----------------------------------------------------------------------
def test_default_plan_is_byte_identical_to_pre116():
    assert st.JITTER is False and st.DECISIONS == ["71", "102"] and st.JITTER_DECISIONS == ["116"]
    assert _sha(st.plan_value("a" * 40, {"x": "y"}, None)) == PRE116_PLAN_SHA_NO_REFS
    assert _sha(st.plan_value("a" * 40, {"x": "y"}, T.fake_refs())) == PRE116_PLAN_SHA_FAKE_REFS
    assert _sha(st.design()) == PRE116_DESIGN_SHA
    # 새 인자 jitter=False = 인자 없음(모든 층)
    refs = T.fake_refs()
    assert st.plan_value("a" * 40, {"x": "y"}, refs, jitter=False) == st.plan_value("a" * 40, {"x": "y"}, refs)
    assert st.enumerate_tasks(refs, False) == st.enumerate_tasks(refs) and st.design(False) == st.design()
    assert st.create_plan(None, dry_run=True, jitter=False) == st.create_plan(None, dry_run=True)
    plan = st.plan_value("a" * 40, {"x": "y"}, refs)
    assert plan["traffic"]["jitter"] is False and plan["design"]["decisions"] == ["71", "102"]
    assert all(t["jitter"] is False for t in plan["tasks"])


def test_jitter_must_be_a_bool():
    for bad in (1, "true", None):
        with pytest.raises(ValueError, match="bool"):
            st.plan_value("a" * 40, {}, None, jitter=bad)
        with pytest.raises(ValueError, match="bool"):
            st.create_plan(None, dry_run=True, jitter=bad)


# ----------------------------------------------------------------------
# 2. 지터 계획의 모양
# ----------------------------------------------------------------------
def test_jitter_plan_shape():
    refs = T.fake_refs()
    base = st.plan_value("a" * 40, {"x": "y"}, refs)
    jit = st.plan_value("a" * 40, {"x": "y"}, refs, jitter=True)
    spec = st.traffic_spec(st.TRAFFIC, True)
    assert jit["traffic"] == spec == jit["design"]["traffic"] and spec["jitter"] is True
    assert spec["params"] == st._jl(tri.Tr38838Model1Flow(True).params()) and spec["params"]["grid_shift_us"] == tri.JITTER_MAX_US
    assert (spec["params"]["jitter_std_us"], spec["params"]["jitter_max_us"]) == (tri.JITTER_STD_US, tri.JITTER_MAX_US) == (2000, 4000)
    assert jit["design"]["decisions"] == ["71", "102", "116"]
    assert {k: v for k, v in jit["design"].items() if k not in ("decisions", "traffic")} == \
        {k: v for k, v in base["design"].items() if k not in ("decisions", "traffic")}
    assert jit["counts"] == base["counts"] and jit["subsets"] == base["subsets"]
    assert [t["task_id"] for t in jit["tasks"]] == [t["task_id"] for t in base["tasks"]]
    for a, b in zip(base["tasks"], jit["tasks"]):
        if a["group"] == "gate":
            assert b == a and b["traffic"] == st.SPREAD and b["jitter"] is False  # 관문은 그대로(task_key까지)
        else:
            assert b["jitter"] is True and b["traffic"] == st.TRAFFIC and b["task_key"] != a["task_key"]
            assert {k: v for k, v in b.items() if k not in ("jitter", "task_key")} == \
                {k: v for k, v in a.items() if k not in ("jitter", "task_key")}
    groups = {t["group"] for t in jit["tasks"] if t["jitter"]}
    assert groups == {"static", "selection_transition", "evaluation"}
    assert sum(t["jitter"] for t in jit["tasks"]) == 135 + 90 + 70
    assert st.plan_sha(jit) != st.plan_sha(base)


def test_cli_dry_run_jitter_prints_counts(tmp_path, capsys):
    path = tmp_path / "plan.json"
    assert st.main(["plan", "--plan", str(path), "--dry-run", "--jitter"]) == 0
    out = capsys.readouterr().out
    assert "지터 켬" in out and "작업 303개" in out and "정적 선택 135" in out and "결정 116" in out
    assert "selection-static 135" in out and "실행 수 283–303" in out
    assert not path.exists()
    assert st.main(["plan", "--plan", str(path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "지터 끔" in out and "결정 116" not in out and not path.exists()


def test_load_plan_accepts_jitter_and_refuses_any_mismatch(tmp_path):
    plan = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs(), jitter=True)
    loaded = st.load_plan(T._write_plan(tmp_path / "ok.json", plan))
    assert loaded == plan and st.plan_jitter(loaded) is True
    cases = []
    bad = copy.deepcopy(plan)
    bad["tasks"][20]["jitter"] = False  # 작업 하나만 지터 끔
    cases.append((bad, "작업 목록"))
    bad = copy.deepcopy(plan)
    bad["traffic"] = st.traffic_spec()  # 계획 트래픽만 끔(작업·설계는 켬)
    cases.append((bad, "설계"))
    bad = copy.deepcopy(plan)
    bad["traffic"]["jitter"] = "yes"
    cases.append((bad, "bool"))
    bad = copy.deepcopy(plan)
    del bad["traffic"]
    cases.append((bad, "bool"))
    bad = copy.deepcopy(plan)
    bad["design"]["decisions"] = ["71", "102"]  # 결정 116 표시를 지움
    cases.append((bad, "설계"))
    base = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs())
    bad = copy.deepcopy(base)
    bad["design"]["decisions"] = ["71", "102", "116"]  # 기본 계획에 116을 붙임
    cases.append((bad, "설계"))
    bad = copy.deepcopy(base)
    for t in bad["tasks"]:
        if t["group"] != "gate":
            t["jitter"] = True  # 기본 계획의 작업만 지터 켬
    cases.append((bad, "작업 목록"))
    bad = copy.deepcopy(plan)
    next(t for t in bad["tasks"] if t["group"] == "gate")["jitter"] = True  # 관문에 지터
    cases.append((bad, "작업 목록"))
    for i, (value, msg) in enumerate(cases):
        with pytest.raises(ValueError, match=msg):
            st.load_plan(T._write_plan(tmp_path / f"bad{i}.json", value))


# ----------------------------------------------------------------------
# 4. 기록 검증·빌더
# ----------------------------------------------------------------------
def _jrecord(task, jitter):
    params = st.traffic_spec(st.TRAFFIC, jitter)["params"]
    block = dict(traffic=st.TRAFFIC)
    if task["kind"] == "static":
        return dict(result=dict(measurement=dict(block, vo_flow=params), input_sha256="a" * 64))
    return dict(result=dict(vo_flow=params, group_diagnostics=block, input_sha256="a" * 64))


def test_record_traffic_with_jitter():
    plan = st.plan_value("a" * 40, {}, T.fake_refs(), jitter=True)
    static = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "static")
    trans = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "transition")
    gate = next(t for t in plan["tasks"] if t["group"] == "gate")
    assert st.task_plan_traffic(static) == plan["traffic"] == st.task_plan_traffic(trans)
    assert st.task_plan_traffic(gate) == st.traffic_spec() and st.task_plan_traffic(dict(static, jitter=False)) == st.traffic_spec()
    for task in (static, trans):
        st.check_record_traffic(_jrecord(task, True), task, plan["traffic"])          # 맞으면 통과
        with pytest.raises(ValueError, match="플로우"):
            st.check_record_traffic(_jrecord(task, False), task, plan["traffic"])     # 지터 끔으로 돈 기록
        with pytest.raises(ValueError, match="계획"):
            st.check_record_traffic(_jrecord(task, True), task, st.traffic_spec())   # 계획 끔 ↔ 작업 켬
        with pytest.raises(ValueError, match="계획"):
            st.check_record_traffic(_jrecord(task, False), dict(task, jitter=False), plan["traffic"])  # 계획 켬 ↔ 작업 끔
    with pytest.raises(ValueError, match="bool"):
        st.task_plan_traffic(dict(static, jitter="true"))


def test_validate_completion_rejects_a_record_from_the_other_plan():
    """기록의 task가 계획 작업과 지터만 달라도 `_validate_base`가, 실린 플로우가 다르면 `check_record_traffic`이 거부한다."""
    plan = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs(), jitter=True)
    task = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "static")
    with pytest.MonkeyPatch.context() as mp:
        T.patch_small(mp)
        result, _, _ = T.fake_measure(task)
    result = st._jl(result)
    result["measurement"]["vo_flow"] = st.traffic_spec(st.TRAFFIC, True)["params"]
    rec = dict(format=st.FORMAT, status="complete", task=task, plan_sha="p" * 64, binding=None, result=result,
               result_sha=cs.sha(cs.canonical(result)), runtime=dict(source_sha={"x": "y"}, host="h", python_implementation="CPython"))
    st.validate_completion(rec, task, "p" * 64, {"x": "y"}, None)
    off_task = dict(task, jitter=False)
    with pytest.raises(ValueError, match="구조"):
        st.validate_completion(rec, off_task, "p" * 64, {"x": "y"}, None)  # 계획(끔) 작업 ↔ 기록(켬) task
    r2 = copy.deepcopy(result)
    r2["measurement"]["vo_flow"] = st.traffic_spec()["params"]
    rec2 = dict(rec, result=r2, result_sha=cs.sha(cs.canonical(r2)))
    with pytest.raises(ValueError, match="플로우"):
        st.validate_completion(rec2, task, "p" * 64, {"x": "y"}, None)


def test_jitter_task_builds_a_jitter_flow_without_simulating():
    task = dict(T._ids(st.tr_static_task("vo12_be0", T.M4, 2, True)), **T.STATIC_G)
    config = st.build_scenario(task, trace=False).build(task["seed"])
    (bss,) = config.bss
    assert bss.vo_flows == (tri.Tr38838Model1Flow(True),) and bss.vo_flows[0].grid_shift_us == tri.JITTER_MAX_US
    st._traffic_flow_info(task, tri.Tr38838Model1Flow(True))
    with pytest.raises(ValueError, match="3GPP 트래픽과 다르다"):
        st._traffic_flow_info(task, tri.Tr38838Model1Flow(False))
    tt = dict(T._ids(st.tr_transition_task("selection", "S3b", 1, item=T.OFF, jitter=True)), **T.TRANS_G)
    spec, _ = st.build_transition_scenario(tt, trace=False)
    assert spec.build(1).bss[0].vo_flows == (tri.Tr38838Model1Flow(True),) and spec.name.endswith("-jitter")
    # 입력 기록도 지터를 따른다(같은 seed·배치, 지터만 다름 → 다른 입력)
    layout = tri.static_layout(12, 0, T.STATIC_G["episode_us"])
    on, _ = tri.input_data(2, layout, jitter=True)
    off_, _ = tri.input_data(2, layout, jitter=False)
    assert st._digests(on)[0] != st._digests(off_)[0]


# ----------------------------------------------------------------------
# 5. 합성 전 과정(짧은 시간 축) — 지터 계획
# ----------------------------------------------------------------------
def fake_measure_jitter(task, schedule=None, *, trace=True):
    """`test_s3_tr38838.fake_measure` + 실린 VO 플로우를 작업의 지터로(실제 측정은 `Tr38838Model1Flow(task jitter).params()`를 싣는다)."""
    result, rl, timing = T.fake_measure(task, schedule, trace=trace)
    if task.get("traffic") == st.TRAFFIC:
        params = st.traffic_spec(st.TRAFFIC, task["jitter"])["params"]
        if task["kind"] == "static":
            result["measurement"]["vo_flow"] = params
        else:
            result["vo_flow"] = params
    return st._jl(result), rl, timing


def build_jitter_world(root):
    refs = T.make_references(root / "refs")
    plan = st.plan_value("a" * 40, st.source_hashes(), refs, jitter=True)
    path = T._write_plan(root / "plan.json", plan)
    base_path = T._write_plan(root / "plan-default.json", st.plan_value("a" * 40, st.source_hashes(), refs))
    out = root / "main"
    kw = dict(workers=0, measure_fn=fake_measure_jitter)
    w = dict(root=root, path=path, base_path=base_path, out=out, plan=plan)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        st.run(path, out, subset="selection-static", **kw)  # 관문 전에는 3GPP 작업을 배정하지 않는다
    st.run(path, out, subset="gate", **kw)
    w["compat_code"], w["compat"] = st.run_compat(path, out)
    st.run(path, out, subset="selection-static", **kw)
    w["static_records"] = st.load_records(plan, out, plan["subsets"]["selection-static"])
    # 결정 116은 여기까지. 나머지는 지터 계획을 읽는 단계가 조용히 잘못 표시하지 않는지 본다.
    st.run(path, out, subset="selection-transition", **kw)
    w["eval_plan"] = st.freeze(path, out)
    st.run(path, out, subset="evaluation", **kw)
    cpy = root / "cpython"
    st.run_tasks(path, cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", **kw)
    w["cross_code"], _ = st.crosscheck(path, out, cpy, root / "crosscheck.json")
    w["summary"] = st.summarize(path, out, crosscheck_path=root / "crosscheck.json")
    w["audit_code"], w["audit"] = st.audit(path, out, crosscheck_path=root / "crosscheck.json")
    return w


@pytest.fixture(scope="module")
def jworld(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        T.patch_small(mp)
        yield build_jitter_world(tmp_path_factory.mktemp("s3trj"))


@pytest.fixture
def small(monkeypatch):
    T.patch_small(monkeypatch)


def test_jitter_world_gate_compat_and_static_cells(jworld, small):
    assert jworld["compat_code"] == 0 and jworld["compat"]["status"] == "PASS" and jworld["compat"]["compared"] == 8
    recs = jworld["static_records"]
    assert len(recs) == 135
    for r in recs.values():
        assert r["task"]["jitter"] is True and r["task"]["kind"] == "static"
        assert r["result"]["measurement"]["vo_flow"] == st.traffic_spec(st.TRAFFIC, True)["params"]
    gate = st.load_records(jworld["plan"], jworld["out"], jworld["plan"]["subsets"]["gate"])
    assert all(r["task"]["traffic"] == st.SPREAD and r["task"]["jitter"] is False for r in gate.values())


def test_jitter_world_downstream_labels_jitter(jworld, small):
    assert jworld["cross_code"] == 0 and jworld["audit_code"] == 0, jworld["audit"]["findings"][:3]
    assert jworld["eval_plan"]["traffic"]["jitter"] is True
    s = jworld["summary"]
    assert s["traffic"] == st.traffic_spec(st.TRAFFIC, True)
    md = (jworld["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    first = md.splitlines()[0]
    assert "결정 116 지터 켬" in first and "(지터 켬)" in md and "지터 True" not in md
    # 하류 RL 평가는 평가 트래픽이 지터 끔이라 이 계획을 받지 않는다(그 러너의 `index["traffic"] != st.traffic_spec()` 거부 조건)
    assert s["traffic"] != st.traffic_spec()


def test_jitter_world_does_not_mix_with_the_default_plan(jworld, small, tmp_path):
    base = cs.read_json(jworld["base_path"])
    # 지터 계획의 compat 보고는 기본 계획의 관문 PASS가 아니다(계획 SHA)
    assert st.gate_passed(jworld["out"] / "compat.json", st.load_plan(jworld["base_path"])) is False
    # 기본 계획을 지터 폴더에 돌리면 manifest(계획 SHA)가 달라 멈춘다
    with pytest.raises(ValueError, match="기존 기록과 불일치"):
        st.run_tasks(jworld["base_path"], jworld["out"], subset="gate", workers=0, measure_fn=fake_measure_jitter)
    # 지터 기록을 기본 계획으로 읽으면 거부(기록 task ≠ 계획 작업)
    with pytest.raises(ValueError):
        st.load_records(base, jworld["out"], base["subsets"]["selection-static"][:1])
    # 지터 폴더의 기록 하나를 지터 끔으로 바꿔 넣으면(결과 SHA까지 맞춰도) 지터 계획의 검증이 거부한다
    out = tmp_path / "x"
    shutil.copytree(jworld["out"] / "tasks", out / "tasks")
    shutil.copytree(jworld["out"] / "rl_series", out / "rl_series")
    tid = jworld["plan"]["subsets"]["selection-static"][0]
    rec = cs.read_json(out / "tasks" / f"{tid}.json")
    rec["result"]["measurement"]["vo_flow"] = st.traffic_spec()["params"]
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    (out / "tasks" / f"{tid}.json").write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="플로우"):
        st.load_records(jworld["plan"], out, [tid])


def test_jitter_world_audit_flags_a_record_task_with_another_jitter(jworld, small, tmp_path):
    root = tmp_path / "w"
    shutil.copytree(jworld["root"], root)
    out = root / "main"
    tid = jworld["plan"]["subsets"]["selection-static"][3]
    path = out / "tasks" / f"{tid}.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    rec["task"]["jitter"] = False
    path.write_bytes(cs.canonical(rec))
    code, value = st.audit(root / "plan.json", out, crosscheck_path=root / "crosscheck.json")
    assert code == 1 and any(f["check"] in (f"record {tid}", f"record traffic {tid}") for f in value["findings"])
