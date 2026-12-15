"""experiments/s3_menu_v2_off.py — 결정 83 ③ 메뉴 K = 15(14 + "P-EDCA 끔 + BE AIFSN 3") S3 상한의 회귀 검사.

1. 상수·항목·재바인딩(`s3_menu_v2` 코드 객체 그대로, 끔을 아는 이름만), 정적 끔 measure = 결정 72 파생 원문
2. 선택: 끔이 뒤지면 K15 = K14, 동률 = 항목 순서(끔이 마지막), 결정 66 이어받기(끔에는 짝이 없고, 끔 뒤에는 BE 3), BE 보호가 끔을 빼지
   않음, 감사용 다른 코드와 같은 답
3. 행동·정책·일정 검사(시뮬레이터 없이)
4. 전 과정 두 정적 출처(합성 S3·BE 보호 판·결정 72 기록 → 계획 → 관문 → compat → 끔 선택 → freeze → 바뀐 칸 평가 → 교차 확인 →
   summarize → audit), 관문 강제·변조 검출
5. 짧은 실제 실행: 정적 끔(⑦) = 결정 72 대조 경로(비트 동일), 끔 ↔ 켬 P2 일정의 실효 값 확인, 끔 없는 일정의 재묶은 경로 = 원래 경로
"""
from __future__ import annotations

import copy
import functools
import importlib
import platform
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

bgt = importlib.import_module("test_s3_menu_v2_beguard")  # 합성 S3·BE 보호 판 전 과정(그 시험 파일의 것을 그대로 쓴다)
base = bgt.base

REPO = Path(__file__).resolve().parents[1]
ITEMS14 = list(m.ITEM_SETS["menu_v2_be"])
ITEMS15 = ITEMS14 + [off.OFF]
OFF = off.OFF


# ----------------------------------------------------------------------
# 1. 상수·항목·재바인딩
# ----------------------------------------------------------------------
def test_constants_items_and_menu_label():
    from pedca_sim.agent.menu import MENU_V2_BE_OFF

    assert off.items15() == ITEMS15 and len(ITEMS15) == 15 and ITEMS15[-1] == OFF == nb.OFF_BE3 == "nopedca_be3"
    assert MENU_V2_BE_OFF.labels[-1] == OFF and MENU_V2_BE_OFF.names[-1] == off.OFF_NAME == off.item_name(OFF)
    assert off.item_parts(OFF) == m.item_parts(OFF) == (OFF, 3) and off.standard_item(OFF) is True
    for label in ITEMS14:
        assert (off.item_parts(label), off.item_name(label), off.standard_item(label)) == (
            m.item_parts(label), m.item_name(label), m.standard_item(label))
    assert off.DECISIONS == ["83"] and off.VARIANTS == bg.VARIANTS
    assert off.design("new")["items"] == ITEMS15 and off.design("decision72")["replay"]["static"]
    with pytest.raises(ValueError, match="정적 출처"):
        off.design("x")
    srcs = off.source_hashes()
    assert set(srcs) == set(m.source_hashes()) | set(off.EXTRA_SOURCES) | {off.SOURCE_FILE}


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.s3_menu_v2_off; "
            "print(any(k.startswith('pedca_sim') for k in sys.modules))") % str(REPO)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "False"


def test_rebound_functions_are_original_code_objects():
    for name, rebound in off.REBOUND_RUNNER.items():
        fn, orig = getattr(off, name), getattr(m, name)
        assert fn.__code__ is orig.__code__, name
        for key in rebound:
            assert fn.__globals__[key] is getattr(off, key), (name, key)
        assert all(fn.__globals__[k] is v for k, v in vars(m).items() if k not in rebound), name
    assert off.evaluation_tables.__code__ is m.evaluation_tables.__code__
    assert off.evaluation_tables.__globals__["item_name"] is off.item_name
    with pytest.raises(ValueError, match="부르지 않는 이름"):
        off._rebind(m.execute_task, "x", no_such_name=1)


def test_static_measure_is_the_decision72_derived_source():
    fn = off._MEASURE_STATIC_OFF
    assert fn.__code__.co_filename == cs.__file__
    text, _ = nb.derived_measure_source()
    assert nb.ACTIVE_CHECK_REPLACEMENT in text and nb.ACTIVE_CHECK_LINE not in text
    g = fn.__globals__
    assert (g["_policy_spec"], g["_check_params"], g["is_standard_item"], g["_expected_active"]) == (
        off.static_policy_spec, off.static_check_params, off.standard_item, off.expected_active)
    assert vars(cs)["_policy_spec"] is cs._policy_spec  # 선별 모듈은 그대로
    assert off.expected_active({}, 12, 12) == dict(num_active_sta=24, num_active_pedca=0)


# ----------------------------------------------------------------------
# 2. 선택
# ----------------------------------------------------------------------
def _inputs(rng, off_static=None, off_trans=None, ties=False):
    def val():
        return float(rng.randint(5000, 30000)) if not ties else float(rng.choice((10000, 12000)))

    out = {}
    for p in m.PAYLOADS:
        static = {c: {i: [val() for _ in range(3)] for i in ITEMS14} for c in m.COMPOSITIONS}
        bebytes = {c: {i: [rng.randint(1, 9) * 10 ** 6 for _ in range(3)] for i in ITEMS14} for c in m.COMPOSITIONS}
        trans = {sc: {i: [[val(), val(), val()] for _ in range(3)] for i in ITEMS14} for sc in m.SCENARIOS}
        for c in m.COMPOSITIONS:
            if m.COMPOSITIONS[c][1] == 0:  # BE 없는 조성: X와 X+BE5가 같다(실제처럼)
                for i in ITEMS14:
                    if m.is_be5(i):
                        static[c][i] = list(static[c][m.item_parts(i)[0]])
                        bebytes[c][i] = list(bebytes[c][m.item_parts(i)[0]])
            static[c][OFF] = (off_static or {}).get(c, [99999.0] * 3)
            bebytes[c][OFF] = [1, 1, 1]
        for sc in m.SCENARIOS:
            trans[sc][OFF] = (off_trans or {}).get(sc, [[99999.0] * 3] * 3)
        out[str(p)] = dict(static_p95_us=static, be_success_bytes=bebytes, transition_phase_p95_us=trans)
    return out


@pytest.mark.parametrize("seed", range(6))
def test_off_that_never_wins_leaves_the_k14_selection(seed):
    rng = random.Random(seed)
    inputs = off._jl(_inputs(rng, ties=seed % 2 == 0))
    k15 = off._jl(off.select_both(inputs, ITEMS15))
    k14 = off._jl(off.select_both(off.restrict_inputs(inputs, ITEMS14), ITEMS14))
    for v in off.VARIANTS:
        for p in ("160", "16000"):
            a, b = k15[v][p], k14[v][p]
            for key in ("p2_by_composition", "p2_schedule_by_scenario", "p2_be_inherited_by_scenario", "p1star_by_scenario",
                        "static_reference_mean_us"):
                assert a[key] == b[key], (v, p, key)
    assert k15["guard"] == k14["guard"]  # 끔은 BE5 항목이 아니라 보호 표에 들지 않는다


def test_off_tie_order_inheritance_and_guard():
    rng = random.Random(3)
    inputs = off._jl(_inputs(rng))
    x = inputs["16000"]
    # VO12·BE12: 끔이 최선. VO12·BE0: M1과 M1+BE5가 정확히 동률(BE 없는 조성)이고 최선 → S3b 가운데 구간은 앞 구간(끔)의 BE 3을 잇는다.
    x["static_p95_us"]["vo12_be12"][OFF] = [100.0, 100.0, 100.0]
    for i in ITEMS14:
        x["static_p95_us"]["vo12_be0"][i] = [5000.0] * 3
    x["static_p95_us"]["vo12_be0"][m.M1] = x["static_p95_us"]["vo12_be0"][m.M1 + "_be5"] = [50.0] * 3
    x["static_p95_us"]["vo12_be0"][OFF] = [50.0] * 3                    # 끔도 동률 — 항목 순서로 M1이 이긴다
    x["be_success_bytes"]["vo12_be12"][OFF] = [0, 0, 0]                  # 끔이 BE를 굶겨도 보호는 BE5만 본다
    for i in ITEMS14:
        if m.is_be5(i):
            x["be_success_bytes"]["vo12_be12"][i] = [0, 0, 0]
    sel = off._jl(off.select_both(inputs, ITEMS15))
    for v in off.VARIANTS:
        s = sel[v]["16000"]
        assert s["p2_by_composition"]["vo12_be12"] == OFF and s["p2_by_composition"]["vo12_be0"] == m.M1
        assert s["p2_schedule_by_scenario"]["S3b"] == [OFF, m.M1, OFF]
        assert s["p2_be_inherited_by_scenario"]["S3b"] == [False, True, False]
        assert s["static_reference_mean_us"]["vo12_be12"] == 100.0
    assert OFF not in sel["guard"]["16000"]["vo12_be12"]["excluded"] and sel["guard"]["16000"]["vo12_be12"]["excluded"]
    assert all(r["item"] != OFF for r in sel["guard"]["16000"]["vo12_be12"]["rows"])
    share = off.off_share(sel)
    assert share["original"]["16000"]["composition_best_off"] == ["vo12_be12"]
    assert share["original"]["16000"]["p2_phase_off"]["S3b"] == [True, False, True]
    assert share["original"]["16000"]["p2_membership_switches"] >= 2


@pytest.mark.parametrize("seed", range(5))
def test_audit_selection_code_agrees(seed):
    rng = random.Random(100 + seed)
    win = {c: [float(rng.randint(3000, 40000)) for _ in range(3)] for c in m.COMPOSITIONS}
    inputs = off._jl(_inputs(rng, off_static=win, off_trans={sc: [[float(rng.randint(3000, 40000))] * 3] * 3
                                                             for sc in m.SCENARIOS}, ties=seed % 2 == 1))
    sel = off._jl(off.select_both(inputs, ITEMS15))
    d = off.design("new")
    for v in off.VARIANTS:
        for p in ("160", "16000"):
            x = inputs[p]
            a = off._a_select(ITEMS15, x["static_p95_us"], x["be_success_bytes"], x["transition_phase_p95_us"], v, d)
            s = sel[v][p]
            assert (a["best"], a["p1"], a["p2"]) == (s["p2_by_composition"], s["p1star_by_scenario"],
                                                     s["p2_schedule_by_scenario"]), (v, p)


# ----------------------------------------------------------------------
# 3. 행동·정책·일정 검사
# ----------------------------------------------------------------------
def test_actions_policies_and_schedule_check():
    from pedca_sim.agent.types import ParamAction

    a = off.off_schedule_action(OFF)
    assert a == {"bss": {0: ParamAction(edca={"aifsn": {"BE": 3}})}, "sta": {0: ParamAction(edca={"aifsn": {"BE": 3}})},
                 "pedca_members": "off"}
    b = off.off_schedule_action(m.M1 + "_be5")
    assert b["pedca_members"] == "original" and b["bss"][0].edca == {"aifsn": {"BE": 5}} and b["bss"][0].pedca["cwds"] == 2
    plain = [m.M1, cs.M4 + "_be5", m.M2]
    assert off.schedule_actions(plain) == m.schedule_actions(plain)  # 끔 없는 일정 = 원래 행동
    mixed = off.schedule_actions([OFF, m.M1, OFF])
    assert [x["pedca_members"] for x in mixed] == ["off", "original", "off"]
    assert mixed[1]["bss"][0].edca == {"aifsn": {"BE": 3}}  # BE 3 항목도 BE AIFSN을 명시한다
    task = dict(policy="P2", name="P2", kind="transition")
    spec = off.transition_policy_spec(task, [OFF, m.M1, OFF], 6_000_000)
    pol = spec.make()
    assert isinstance(pol, off.OffScheduledPolicy) and [e[0] for e in pol.entries] == [0, 6_000_000, 12_000_000]
    assert isinstance(off.transition_policy_spec(dict(task, policy="fixed"), [OFF] * 3, 1).make(), off.OffFixedPolicy)
    assert type(off.transition_policy_spec(task, plain, 6_000_000).make()) is not off.OffScheduledPolicy
    off.check_schedule(dict(kind="transition", policy="P2"), [OFF, m.M1, OFF])
    off.check_schedule(dict(kind="transition", policy="fixed", item=OFF), [OFF] * 3)
    with pytest.raises(ValueError):
        off.check_schedule(dict(kind="transition", policy="P1star"), [OFF, m.M1, OFF])
    with pytest.raises(ValueError, match="끔 항목만"):
        off.OffFixedPolicy(m.M1)


def test_plan_task_lists_for_both_static_sources():
    s3_tasks = m.enumerate_tasks("menu_v2_be")
    binds = {t["task_id"]: dict(schedule=[cs.M4] * 3) for t in s3_tasks if t["stage"] == "evaluation"}
    for source, gate, static in (("new", 1, 18), ("decision72", 3, 0)):
        tasks = off.build_tasks(source, s3_tasks, binds, "0" * 64)
        subs = off.subsets(tasks)
        counts = off.counts_of(tasks, subs)
        assert (counts["gate"], counts["off_static_new"], counts["off_transition"], counts["evaluation_candidates"]) == (
            gate, static, 12, 80)
        assert counts["total"] == gate + static + 12 + 80 and counts["max_evaluation_runs"] == 80
        replay = tasks[0]
        assert (replay["payload"], replay["scenario"], replay["policy"], replay["seed"], replay["stage"]) == (
            16000, "S3a", "P2", 19, "replay")
        assert len(subs["cpython-crosscheck"]) == 2
        assert all(t["item"] == OFF and t["name"] == "OFF" for t in tasks if t["stage"] == "selection")


# ----------------------------------------------------------------------
# 4. 전 과정 — 합성 기록
# ----------------------------------------------------------------------
#: 합성: 끔이 VO12·BE12에서 가장 낮고(두 크기) 다른 조성에서는 가장 높다 → P2가 S3a 가운데·S3b 처음과 끝에서 끔으로 바뀐다(끔 ↔ 켬).
OFF_FACTOR = {"vo12_be12": 0.3}


def _off_factor(orig):
    def factor(label, comp):
        if label == OFF:
            return OFF_FACTOR.get(comp, 1.6)
        return orig(label, comp)
    return factor


_S3_TASKS = {t["task_id"]: t for t in m.enumerate_tasks("menu_v2_be")}


def off_fake_measure(task, schedule):
    """합성 측정. 평가 관문 재실행은 원래 S3 작업으로 계산한다(같은 궤적 = 같은 값), 정적 끔·끔 일정은 확인 요약 키를 더한다."""
    if task.get("stage") == "replay" and task["kind"] == "transition":
        result, rl, timing = bgt.s3_fake_measure(_S3_TASKS[task["original_task_id"]], schedule)
        result = dict(result, task=task)
        return result, dict(rl, task_id=task["task_id"], task_key=task["task_key"]), timing
    result, rl, timing = bgt.s3_fake_measure(task, schedule)
    if task["kind"] == "static":
        edca = {"aifsn": {"BE": 3}}
        result["applied_actions"] = [dict(window=1, action={"kind": "scoped", "bss": {"0": {"edca": edca}},
                                                             "sta": {"0": {"edca": edca}}, "pedca_members": "off"})]
        result["params_check"] = dict(pedca_off=True, windows_checked=17, window_num_pedca=[0] * 17,
                                      window_num_active_pedca=[0] * 17, window_ds_transmitted=[0] * 17,
                                      ds_cts_frames_after_warmup=0, pedca_path_frames_after_warmup=0)
        num_vo, num_be = m.COMPOSITIONS[task["composition"]]
        result["mechanism"] = dict(ds_cts=dict(events=0), ds_cts_transmissions=0, pedca_txop_successes=0,
                                   pedca_txop_failures=0)
        result["active"] = dict(num_active_sta=num_vo + num_be, num_active_pedca=0)
        result["phase_kpi"] = dict(result["phase_kpi"], ds_transmitted=0)
        n_bins = task["episode_us"] // cs.BIN_US
        rl = dict(rl, bins={k: [0] * n_bins for k in ("ds_cts_senders", "vo_txop_success_pedca", "vo_txop_failure_pedca")})
    elif off.has_off(schedule):
        result["params_check"] = dict(result["params_check"], ds_cts_frames_in_off_spans=0)
    return result, rl, timing


def _write_record(out, task, plan, result, rl, impl="PyPy"):
    data = cs.gzip_json_bytes(rl)
    rl_path = Path(out) / "rl_series" / f"{task['task_id']}.json.gz"
    rl_path.parent.mkdir(parents=True, exist_ok=True)
    rl_path.write_bytes(data)
    record = dict(format=1, status="complete", task=task, plan_sha=cs.plan_sha(plan), result=result,
                  result_sha=cs.sha(cs.canonical(result)),
                  runtime=dict(host="h", pid=1, python_implementation=impl, python_version="3.12",
                               source_sha=plan["source_sha"], wall_s=1.0),
                  rl_series=dict(path=f"rl_series/{rl_path.name}", sha256=cs.sha(data), bytes=len(data)))
    path = Path(out) / "tasks" / f"{task['task_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cs.canonical(record))
    return record


def _synthetic_d72(root):
    """합성 결정 72 대조: 계획 + S3 정적 조건 끔 기록 18(이 모듈의 합성 정적 끔과 같은 궤적 값, 결정 72 모양) + 관문 PASS."""
    plan = nb.plan_value("2" * 40, nb.source_hashes())
    cs.immutable_json(root / "plan.json", plan)
    out = root / "main"
    ids = off.d72_record_ids(plan)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    edca = {"aifsn": {"BE": 3}}
    written = {}
    for (p, c, s), tid in ids.items():
        mine = dict(off.static_off_task(p, c, s), task_id="x", task_key="y")
        result, rl, _ = off_fake_measure(mine, None)
        t = tasks[tid]
        result = dict(copy.deepcopy(result), task=t, item=t["item"], mode=t["mode"], policy=t["item"],
                      applied_actions=[dict(window=1, action={"kind": "scoped", "bss": {"0": {"edca": edca,
                                                                                               "pedca_enabled": False}},
                                                              "sta": {"0": {"edca": edca}}})],
                      params_check=dict(mode=nb.MODE, item=t["item"]))
        rl = dict(rl, task_id=tid, task_key=t["task_key"], mode=t["mode"])
        written[tid] = _write_record(out, t, plan, result, rl)
    sanity = plan["subsets"]["sanity"][0]
    cs.atomic_json(out / "compat.json", dict(
        status="PASS", plan_sha=cs.plan_sha(plan),
        comparisons=[dict(task_id=tid, equal=True, new_result_sha="f" * 64) for tid in plan["subsets"]["replay"]],
        sanity=[dict(task_id=sanity, ok=True, result_sha=written[sanity]["result_sha"])]))
    return dict(plan_path=root / "plan.json", out=out, plan=plan)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("off")
    s3 = bgt._synthetic_s3(root)
    bgw = bgt._synthetic_bg(s3)
    with pytest.MonkeyPatch.context() as mp:  # 결정 72 합성 기록 = 이 모듈의 합성 정적 끔과 같은 궤적(같은 끔 배율)
        mp.setattr(base, "_factor", _off_factor(base._factor))
        d72 = _synthetic_d72(root / "d72")
    return dict(root=root, s3=s3, bg=bgw, d72=d72)


def _ctx(world):
    return dict(s3_plan_path=world["s3"]["plan_path"], s3_output=world["s3"]["out"], bg_plan_path=world["bg"]["plan_path"],
                bg_output=world["bg"]["out"])


def _make_plan(world, source, root):
    s3plan, s3ev, records = off.load_s3_selection(world["s3"]["plan_path"], world["s3"]["out"])
    bgplan = off.load_beguard(world["bg"]["plan_path"], world["bg"]["out"])
    d72 = None
    if source == "decision72":
        d72 = off.d72_fixed(*off.load_decision72(world["d72"]["plan_path"], world["d72"]["out"]))
    plan = off.plan_value("0" * 40, off.source_hashes(), source, s3plan, s3ev, records, bgplan, d72)
    path = root / "plan.json"
    cs.immutable_json(path, plan)
    assert off.load_plan(path, recompute=True) == plan
    return plan, path


def _d72_args(world, source):
    return dict(d72_plan_path=world["d72"]["plan_path"], d72_output=world["d72"]["out"]) if source == "decision72" else {}


def _pipeline(world, source, root, *, factor=True):
    plan, path = _make_plan(world, source, root)
    out, cpy = root / "main", root / "cpython"
    runner = functools.partial(off.run, path, workers=0, measure_fn=off_fake_measure)
    events = {}
    with pytest.MonkeyPatch.context() as mp:
        if factor:
            mp.setattr(base, "_factor", _off_factor(base._factor))
        with pytest.raises(ValueError, match="관문 compat PASS 전"):
            runner(out, subset="selection")
        with pytest.raises(ValueError, match="고정 평가 계획"):
            runner(out, subset="evaluation")
        assert runner(out, subset="gate")["done"] == plan["counts"]["gate"]
        code, compat = off.run_compat(path, out, world["s3"]["plan_path"], world["s3"]["out"], **_d72_args(world, source))
        events["compat"] = compat
        assert code == 0, (compat["errors"], [c["mismatches"][:2] for c in compat["comparisons"]])
        with pytest.raises(ValueError, match="완료 기록 없음"):
            off.freeze(path, out, **_d72_args(world, source))
        assert runner(out, subset="selection")["done"] == plan["counts"]["selection"]
        eval_plan = off.freeze(path, out, **_d72_args(world, source))
        events["eval_plan"] = eval_plan
        res = runner(out, subset="evaluation")
        assert res["done"] == eval_plan["counts"]["evaluation_runs"]
        runner(cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    code, cross = off.crosscheck(path, out, cpy, root / "crosscheck.json")
    assert code == 0, cross
    summary = off.summarize(path, out, crosscheck_path=root / "crosscheck.json", **_ctx(world), **_d72_args(world, source))
    code, audit = off.audit(path, out, crosscheck_path=root / "crosscheck.json", d72_output=world["d72"]["out"]
                            if source == "decision72" else None, **_ctx(world))
    assert code == 0, audit["findings"][:5]
    return dict(plan=plan, path=path, out=out, cpy=cpy, summary=summary, audit=audit, events=events, root=root)


@pytest.fixture(scope="module")
def new_run(world, tmp_path_factory):
    return _pipeline(world, "new", tmp_path_factory.mktemp("off_new"))


@pytest.fixture(scope="module")
def d72_run(world, tmp_path_factory):
    return _pipeline(world, "decision72", tmp_path_factory.mktemp("off_d72"))


def test_pipeline_new_source(new_run):
    plan, s, ev = new_run["plan"], new_run["summary"], new_run["events"]["eval_plan"]
    assert plan["counts"]["selection"] == 30 and plan["counts"]["gate"] == 1
    assert new_run["audit"]["status"] == "PASS" and s["draft"] is True
    # 합성 자료: 끔이 VO12·BE12 최선 → 두 크기 두 판 모두 그 조성의 조성 최선이 끔, P2가 끔 ↔ 켬
    for v in off.VARIANTS:
        for p in ("160", "16000"):
            share = ev["off_share"][v][p]
            assert share["composition_best_off"] == ["vo12_be12"]
            assert share["p2_phase_off"] == {"S3a": [False, True, False], "S3b": [True, False, True]}
            assert share["p2_membership_switches"] == 4
    runs = [b for b in ev["bindings"].values() if b["action"] == "run"]
    assert runs and all(b["changed"] for b in runs) and ev["counts"]["evaluation_runs"] == len(runs)
    same = [b for b in ev["bindings"].values() if b["source"][0] == "off" and b["variant"] == "beguard"]
    assert all(ev["bindings"][b["source"][1]]["schedule"] == b["schedule"] for b in same)  # 같은 일정은 원래 판 새 실행 재사용
    unchanged = [b for b in ev["bindings"].values() if not b["changed"]]
    assert all(b["action"] == "reuse" and b["source"][0] in ("s3", "beguard") for b in unchanged)
    assert len(ev["crosscheck_extra"]) == 1
    extra = ev["bindings"][ev["crosscheck_extra"][0]]
    assert extra["policy"] == "P2" and off.has_off(extra["schedule"]) and not all(map(off.is_off, extra["schedule"]))
    md = (new_run["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "OFF" in md and "결정 69" in md and "끔 ↔ 켬" in md and "저자가 정한다" in md
    assert len(s["rows"]) == 2 * 2 * 2 * 2 * 12
    for v in off.VARIANTS:
        k15 = s["variants"][v]["k15"]["comparison"]["16000"]["S3b"]["schedules"]["P2"]
        assert k15[0] == OFF and k15[1] != OFF
    assert s["off_checks"]["transition_runs_with_off"] > 0 and s["off_checks"]["transition_off_window_ds"] == 0


def test_pipeline_decision72_source(d72_run, new_run):
    plan, ev = d72_run["plan"], d72_run["events"]["eval_plan"]
    assert plan["counts"]["gate"] == 3 and plan["counts"]["selection"] == 12
    compat = d72_run["events"]["compat"]
    static = [c for c in compat["comparisons"] if c["kind"] == "static"]
    assert len(static) == 2 and all(c["equal"] and c["original"]["kind"] == "decision72" for c in static)
    # 두 출처가 같은 값(합성: 같은 궤적)이면 선택·고정이 같다
    new_ev = new_run["events"]["eval_plan"]
    assert ev["selection"] == new_ev["selection"] and ev["inputs"] == new_ev["inputs"]
    assert [b["schedule"] for b in ev["bindings"].values()] == [b["schedule"] for b in new_ev["bindings"].values()]
    assert ev["decision72_records"] and len(ev["decision72_records"]) == 18 and ev["selection_records"].keys()
    assert d72_run["audit"]["status"] == "PASS"


def _copy(run, tmp_path):
    out = tmp_path / "main"
    shutil.copytree(run["out"], out)
    return out


def test_static_replay_mismatch_blocks_selection(world, tmp_path):
    plan, path = _make_plan(world, "decision72", tmp_path)
    out = tmp_path / "main"

    def perturbed(task, schedule):
        result, rl, timing = off_fake_measure(task, schedule)
        if task["kind"] == "static":
            result = dict(result, secondary=dict(result["secondary"], harness_worst_vo_p95_us=1.0))
        return result, rl, timing

    off.run(path, out, subset="gate", workers=0, measure_fn=perturbed)
    code, compat = off.run_compat(path, out, world["s3"]["plan_path"], world["s3"]["out"], **_d72_args(world, "decision72"))
    assert code == 1 and len(compat["mismatched"]) == 2
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        off.run(path, out, subset="selection", workers=0, measure_fn=off_fake_measure)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        off.freeze(path, out, **_d72_args(world, "decision72"))


def test_plan_refuses_mismatched_inputs(world, tmp_path):
    s3plan, s3ev, records = off.load_s3_selection(world["s3"]["plan_path"], world["s3"]["out"])
    bgplan = off.load_beguard(world["bg"]["plan_path"], world["bg"]["out"])
    with pytest.raises(ValueError, match="결정 72"):
        off.plan_value("0" * 40, off.source_hashes(), "decision72", s3plan, s3ev, records, bgplan, None)
    bad = copy.deepcopy(bgplan)
    bad["inputs"]["160"]["static_p95_us"]["vo4_be12"][cs.M4][0] += 1.0
    with pytest.raises(ValueError, match="입력"):
        off.plan_value("0" * 40, off.source_hashes(), "new", s3plan, s3ev, records, bad, None)
    plan, path = _make_plan(world, "new", tmp_path)
    tampered = copy.deepcopy(plan)
    tampered["tasks"][5]["seed"] = 7
    p2 = tmp_path / "bad.json"
    cs.atomic_json(p2, tampered)
    with pytest.raises(ValueError):
        off.load_plan(p2)
    tampered = copy.deepcopy(plan)
    tampered["k14_selection"]["original"]["160"]["p1star_by_scenario"]["S3a"] = OFF
    cs.atomic_json(p2, tampered)
    off.load_plan(p2)  # 구조는 그대로
    with pytest.raises(ValueError, match="14항목 선택"):
        off.load_plan(p2, recompute=True)


def test_eval_plan_tamper_is_refused(new_run, tmp_path):
    out = _copy(new_run, tmp_path)
    ev = cs.read_json(out / "eval_plan.json")
    tid = next(t for t, b in ev["bindings"].items() if b["action"] == "reuse")
    ev["bindings"][tid]["action"] = "run"
    (out / "eval_plan.json").unlink()
    cs.atomic_json(out / "eval_plan.json", ev)
    with pytest.raises(ValueError, match="고정"):
        off.load_eval_plan(out / "eval_plan.json", new_run["plan"])


def _rewrite_summary(out, mutate):
    path = out / "summary" / "summary.json"
    value = cs.read_json(path)
    value.pop("companion_sha256", None)
    mutate(value)
    off.write_summary_set(out / "summary", value)


def test_audit_catches_consistent_rewrites_and_record_tampering(new_run, world, tmp_path):
    def flip_gate(v):
        ph = v["variants"]["original"]["k15"]["comparison"]["16000"]["S3a"]["phases"]
        label = next(iter(ph))
        ph[label]["gate"]["gate_numeric_conditions_met"] = not ph[label]["gate"]["gate_numeric_conditions_met"]

    def flip_share(v):
        v["off_share"]["beguard"]["160"]["p2_off_phases"] += 1

    def flip_69(v):
        r = v["variants"]["beguard"]["k15"]["decision69"]
        r["rl_training"] = not r["rl_training"]

    for mutate in (flip_gate, flip_share, flip_69):
        out = _copy(new_run, tmp_path / mutate.__name__)
        _rewrite_summary(out, mutate)
        code, report = off.audit(new_run["path"], out, crosscheck_path=new_run["root"] / "crosscheck.json",
                                 **_ctx(world))
        assert code == 1, mutate.__name__
    out = _copy(new_run, tmp_path / "rec")
    victim = next(iter(new_run["plan"]["subsets"]["selection-transition"]))
    rec = cs.read_json(out / "tasks" / f"{victim}.json")
    rec["result"]["phases"][1]["worst_vo_p95_us"] += 7.0
    (out / "tasks" / f"{victim}.json").write_bytes(cs.canonical(rec))
    code, report = off.audit(new_run["path"], out, crosscheck_path=new_run["root"] / "crosscheck.json", **_ctx(world))
    assert code == 1 and any(f["kind"] in ("record", "p95", "records", "inputs") for f in report["findings"])


def test_summarize_refuses_bad_crosscheck(new_run, world, tmp_path):
    out = _copy(new_run, tmp_path)
    cross = cs.read_json(new_run["root"] / "crosscheck.json")
    cross["shared"] = cross["shared"][:-1]
    bad = tmp_path / "cross.json"
    cs.atomic_json(bad, cross)
    with pytest.raises(ValueError, match="crosscheck"):
        off.summarize(new_run["path"], out, crosscheck_path=bad, **_ctx(world))


def test_cpython_only_commands_refuse_other_interpreters(new_run, world, monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    for call in (lambda: off.freeze(new_run["path"], tmp_path),
                 lambda: off.run_compat(new_run["path"], tmp_path, world["s3"]["plan_path"], world["s3"]["out"]),
                 lambda: off.summarize(new_run["path"], tmp_path, crosscheck_path=tmp_path / "x", **_ctx(world)),
                 lambda: off.audit(new_run["path"], tmp_path, crosscheck_path=tmp_path / "x", **_ctx(world)),
                 lambda: off.crosscheck(new_run["path"], tmp_path, tmp_path)):
        with pytest.raises(SystemExit, match="CPython"):
            call()


# ----------------------------------------------------------------------
# 5. 짧은 실제 실행
# ----------------------------------------------------------------------
STATIC_G = dict(episode_us=200_000, warmup_us=100_000)
TRANS_G = dict(episode_us=300_000, warmup_us=50_000, window_us=50_000)


def _keyed(task):
    return off._keyed(task, 900)


def test_smoke_static_off_equals_decision72_path():
    """같은 짧은 정적 작업을 이 모듈의 정적 끔 경로(⑦)와 결정 72 대조 경로(BSS pedca_enabled=False)로 — 관문 재실행 비교가 같음."""
    mine = _keyed(dict(off.static_off_task(160, "vo12_be12", 1, stage="replay"), **STATIC_G))
    new, new_rl, _ = off.measure(mine)
    nb_task = dict(mine, mode=nb.MODE, pedca_off=True, be_aifsn=3, kind="production", group="control")
    old, old_rl, _ = nb.measure(nb_task)
    rows = off.compare_static_replay(mine, dict(result=new), new_rl, dict(result=old, task=nb_task), old_rl)
    bad = [r for r in rows if not r["equal"]]
    assert not bad, bad[:3]
    pc = new["params_check"]
    assert pc["pedca_off"] is True and set(pc["window_num_pedca"]) == {0} and pc["ds_cts_frames_after_warmup"] == 0
    assert pc["membership_action"] == dict(set="off", members=[], original=list(range(1, 13)), changed=list(range(1, 13)))
    assert new["applied_actions"][0]["action"]["pedca_members"] == "off" and new["active"]["num_active_pedca"] == 0
    counts = nb.sanity_counts(new, new_rl, mine["warmup_us"], cs.BIN_US)
    assert counts["rl_ds_cts_senders_after_warmup"] == 0 and counts["ds_cts_transmissions"] == 0


def _eval_task(payload, scenario, policy, seed):
    t = next(x for x in m.enumerate_tasks("menu_v2_be") if x["stage"] == "evaluation" and (x["payload"], x["scenario"], x["policy"],
                                                                               x["seed"]) == (payload, scenario, policy, seed))
    return dict(t, **TRANS_G)


def test_smoke_off_on_off_p2_schedule():
    task = _eval_task(160, "S3a", "P2", 21)
    schedule = [OFF, m.M1 + "_be5", OFF]
    result, rl, _ = off.measure(task, schedule)
    pc = result["params_check"]
    assert pc["mode"] == "param_off" and pc["window_pedca_on"] == [False, True, True, False, False]
    assert pc["off_windows"] == 3 and pc["ds_cts_frames_in_off_spans"] == 0 and pc["final_members_on"] is False
    acts = [a["action"] for a in result["applied_actions"]]
    assert [a["pedca_members"] for a in acts] == ["off", "original", "off"]
    assert [a["bss"]["0"]["edca"]["aifsn"]["BE"] for a in acts] == [3, 5, 3]
    assert result["schedule_names"] == ["OFF", "M1+BE5", "OFF"] and result["be_aifsn_schedule"] == [3, 5, 3]
    assert result["standard"] is True and result["checks"]["rejections"] == 0
    # 켬 구간 뒤 끝에 다시 끔: 최종 P-EDCA 필드는 M1(끔은 건드리지 않는다)
    assert all(v == m.M4_PEDCA | dict(cwds=2) for v in result["final_pedca_params"].values())


def test_smoke_rebound_path_equals_original_without_off():
    task = _eval_task(160, "S3b", "P2", 22)
    schedule = [m.M2 + "_be5", cs.M4 + "_be5", m.M2 + "_be5"]
    a = off.measure(task, schedule)
    b = m.measure(task, schedule)
    assert off._jl(a[0]) == off._jl(b[0]) and off._jl(a[1]) == off._jl(b[1])


def test_effective_check_catches_a_missing_restore(monkeypatch):
    """끔 뒤 켬 항목이 ⑦ "original"을 빼먹으면(멤버가 안 돌아옴) 실효 값 확인이 멈춘다."""
    task = _eval_task(160, "S3a", "P2", 23)
    real = off.off_schedule_action

    def broken(label):
        action = real(label)
        if not off.is_off(label):
            action.pop("pedca_members")
        return action

    monkeypatch.setattr(off, "off_schedule_action", broken)
    with pytest.raises(ValueError):
        off.measure(task, [OFF, m.M1, m.M1])


def test_cpython_folder_resume_tolerates_gate_record_float_difference(d72_run, tmp_path):
    """교차 확인 폴더의 관문 작업(decision72의 정적 재실행) 기록은 합 유래 실수로 SHA가 본실행과 다를 수 있다 — 재개가 막히지 않는다.
    본실행 관문 PASS가 없으면 교차 확인을 돌리지 않는다."""
    cpy = tmp_path / "cpython"
    shutil.copytree(d72_run["cpy"], cpy)
    gate_static = [tid for tid in cs.read_json(d72_run["root"] / "crosscheck.json")["shared"]
                   if tid in d72_run["plan"]["subsets"]["gate"]]
    assert gate_static
    path = cpy / "tasks" / f"{gate_static[0]}.json"
    rec = cs.read_json(path)
    rec["result"]["kpi"]["vo_mean_us"] = rec["result"]["kpi"]["vo_mean_us"] * (1 + 1e-15)
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    out = d72_run["out"]
    res = off.run(d72_run["path"], cpy, subset="cpython-crosscheck", workers=0, measure_fn=off_fake_measure,
                  compat_path=out / "compat.json", eval_plan_path=out / "eval_plan.json")
    assert res["done"] == res["assigned"] > 0
    with pytest.raises(ValueError, match="관문 compat PASS 전"):
        off.run(d72_run["path"], tmp_path / "x", subset="cpython-crosscheck", workers=0, measure_fn=off_fake_measure,
                compat_path=tmp_path / "none.json", eval_plan_path=out / "eval_plan.json")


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


def test_crosscheck_skip_record_is_summarized_and_audited(new_run, world, tmp_path):
    root = tmp_path / "copy"
    shutil.copytree(new_run["out"], root / "main")
    skip = _skip_record(tmp_path, new_run["path"], new_run["root"] / "crosscheck.json")
    s = off.summarize(new_run["path"], root / "main", crosscheck_path=skip, **_ctx(world), **_d72_args(world, "new"))
    assert s["provenance"]["crosscheck"]["status"] == "SKIPPED"
    code, audit = off.audit(new_run["path"], root / "main", crosscheck_path=skip, d72_output=None, **_ctx(world))
    assert code == 0, audit["findings"][:5]
