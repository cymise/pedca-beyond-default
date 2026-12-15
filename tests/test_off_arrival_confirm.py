"""experiments/off_arrival_confirm.py — 결정 125 기본 P-EDCA(M4) 대 끔(OFF) 투입 방식 확인 러너의 회귀 검사.

1. 계획 모양(조건 4 × 항목 2 × seed 4–8 = 40, 관문 10이 맨 앞)·계획 파일 = make_plan() 바이트·변조 거부·커밋 요구
2. 측정 경로: OFF 파생 measure = 선별 measure 원문에서 두 줄만 다름, M4 = 후속·선별 measure 그대로, 실행기 코드 재사용
3. OFF t = 0 경로 = 설정 단계 끔(짧은 에피소드, 네 조건) — 지문·KPI·창 관측, 끔 확인이 깨진 끔을 잡는다, 작업자 프로세스
4. 관문 비교: 일치면 PASS(RL 압축 바이트·gzip OS 바이트 무시·RL 내용), 불일치·참조 기록 없음은 FAIL, 기록 없음은 INCOMPLETE
5. 관문 PASS 전 본실험 거부·재개·잠금, 통계(합성 값, 결정 49·51 네 분류), summarize 전 과정, CPython 전용 거부, 벽시계 추정
"""
from __future__ import annotations

import copy
import difflib
import functools
import inspect
import json
import math
import platform
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, stdev

import pytest

from experiments import cwds_be5 as cb
from experiments import cwds_be_nopedca as cn
from experiments import cwds_followup as cf
from experiments import cwds_screen as cs
from experiments import off_arrival_confirm as oc

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"
SEEDS = (4, 5, 6, 7, 8)


# ----------------------------------------------------------------------
# 1. 계획
# ----------------------------------------------------------------------
def test_plan_shape_tasks_and_subsets():
    plan = oc.make_plan()
    tasks = plan["tasks"]
    assert plan["decision"] == "DECISIONS.md 결정 125 (2026-11-20)" and plan["experiment"] == "off_arrival_confirm"
    assert plan["run_count"] == len(tasks) == 40
    assert [t["task_id"] for t in tasks] == [f"task-{i:03d}" for i in range(40)]
    combos = {(t["condition"], t["item"], t["seed"]) for t in tasks}
    assert combos == {(c, i, s) for c in oc.CONDITIONS for i in (oc.M4, oc.OFF) for s in SEEDS}
    assert set(oc.CONDITIONS) == {"16000B-vo12_be12-burst", "16000B-vo12_be12-spread", "16000B-vo12_be0-burst",
                                  "16000B-vo12_be0-spread"}
    for t in tasks:
        assert (t["episode_us"], t["warmup_us"], t["size"], t["be_mode"]) == (18_000_000, 1_000_000, 16000, "random")
        assert t["mode"] == ("param" if t["item"] == cs.M4 else "pedca_off_t0")
        assert t["task_key"] == cs.sha(cs.canonical({k: v for k, v in t.items() if k not in ("task_key", "task_id")}))
    sub = plan["subsets"]
    assert sub["gate"] == [f"task-{i:03d}" for i in range(10)]  # 관문 = 계획 맨 앞
    gate = [tasks[int(tid[-3:])] for tid in sub["gate"]]
    assert {(t["condition"], t["seed"]) for t in gate} == {(c, s) for c in oc.GATE_CONDITIONS for s in SEEDS}
    assert all(t["item"] == cs.M4 for t in gate)
    assert sub["production"] == [f"task-{i:03d}" for i in range(10, 40)] and sub["default"] == sub["gate"] + sub["production"]
    cross = [tasks[int(tid[-3:])] for tid in sub["cpython-crosscheck"]]
    assert all(t["item"] == oc.OFF for t in cross) and len(cross) == 2
    # 항목 이름의 출처: 메뉴 K = 15 끔 = 결정 72 OFF+BE3 = 결정 124 nopedca_be3, M4 = D2.0 Table 37-1
    from experiments import default_inefficiency as di
    from pedca_sim.agent.menu import MENU_V2_BE_OFF, parse_combo_label

    assert oc.OFF == cn.OFF_BE3 == di.OFF == MENU_V2_BE_OFF.labels[MENU_V2_BE_OFF.index_of("OFF")] == "nopedca_be3"
    assert parse_combo_label(oc.M4) == cf.M4_PEDCA
    assert plan["comparisons"]["t95_df4"] == cf.T95_DF4 and round(cf.T95_DF4, 3) == 2.776
    assert plan["classification"]["labels"] == list(cf.CLASSES)


def test_committed_plan_file_equals_make_plan_and_tampering_is_rejected(tmp_path):
    assert oc.DEFAULT_PLAN.read_bytes() == oc.plan_bytes()  # 저장소의 계획 파일 = make_plan() 바이트
    assert oc.load_plan(oc.DEFAULT_PLAN) == oc.make_plan()
    path = tmp_path / "plan.json"
    path.write_bytes(oc.plan_bytes())
    assert oc.load_plan(path) == oc.make_plan()
    value = oc.make_plan()
    value["seeds"] = [4, 5, 6, 7, 9]
    for bad in (oc.plan_bytes(value), oc.plan_bytes().replace(b'"seed": 8', b'"seed": 9', 1),
                oc.plan_bytes() + b"\n", oc.plan_bytes().replace(b"\n", b"\r\n")):
        path.write_bytes(bad)
        with pytest.raises(ValueError, match="바이트"):
            oc.load_plan(path)
    # plan 명령은 다른 내용을 덮어쓰지 않는다
    with pytest.raises(ValueError, match="덮어쓰지"):
        oc.write_plan(path)
    fresh = tmp_path / "new" / "plan.json"
    assert oc.write_plan(fresh) == oc.make_plan() and fresh.read_bytes() == oc.plan_bytes()


def test_real_run_requires_committed_plan(tmp_path):
    path = tmp_path / "plan.json"
    path.write_bytes(oc.plan_bytes())
    with pytest.raises(ValueError):
        oc.runtime_plan(path)  # 저장소 밖(커밋 불가) 계획 — 또는 커밋 안 된 소스 — 로는 실제 실행을 시작하지 않는다
    with pytest.raises(ValueError, match="저장소 밖|커밋"):
        oc.committed_plan(path, {})


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.off_arrival_confirm; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


# ----------------------------------------------------------------------
# 2. 측정 경로
# ----------------------------------------------------------------------
def test_off_measure_is_screen_source_with_exactly_two_lines_changed(monkeypatch):
    original, first = inspect.getsourcelines(cs.measure)
    derived, first2 = oc.derived_measure_source()
    assert first2 == first
    changed = [line for line in difflib.ndiff(original, derived.splitlines(keepends=True)) if line[:2] in ("- ", "+ ")]
    assert sorted(changed) == sorted(["- " + cn.ACTIVE_CHECK_LINE, "+ " + cn.ACTIVE_CHECK_REPLACEMENT,
                                      "- " + oc.RUN_EPISODE_IMPORT_LINE, "+ " + oc.RUN_EPISODE_REPLACEMENT])
    fn = oc._MEASURE_OFF
    assert fn.__code__.co_filename == cs.measure.__code__.co_filename
    assert fn.__code__.co_firstlineno == cs.measure.__code__.co_firstlineno
    assert set(oc.REBOUND_MEASURE_NAMES) <= cb.global_names(cs.measure.__code__)  # 선별 measure가 실제로 부른다
    g = fn.__globals__
    assert (g["_policy_spec"], g["_check_params"], g["is_standard_item"], g["_capture"], g["_expected_active"],
            g["_run_episode_t0"]) == (oc.policy_spec_off, oc.check_params_off, oc.standard_off, oc.capture_off,
                                      oc.expected_active_off, oc._run_episode_t0)
    names = cb.global_names(fn.__code__)
    assert names - cb.global_names(cs.measure.__code__) == {"_expected_active", "_run_episode_t0"}
    for name in names & set(vars(cs)):  # 나머지(빌더·측정 부품)는 선별 모듈의 것 그대로
        if name not in oc.REBOUND_MEASURE_NAMES:
            assert g[name] is vars(cs)[name], name
    assert cs.measure.__globals__["_policy_spec"] is cs._policy_spec and "_run_episode_t0" not in vars(cs)
    monkeypatch.setattr(cs, "measure", cs._check_params)  # 선별 measure가 바뀌면 파생에서 멈춘다
    with pytest.raises(RuntimeError, match="정확히 한 번"):
        oc.derived_measure_source()


def test_t0_machinery_reuses_harness_code_objects():
    from pedca_sim.agent.env import PedcaEnv
    from pedca_sim.harness import runner

    env_cls = oc.t0_env_class()
    assert issubclass(env_cls, PedcaEnv) and env_cls.reset.__code__ is PedcaEnv.reset.__code__
    assert env_cls.reset.__globals__["Simulator"] is oc.simulator_off_at_start
    assert set(vars(env_cls)) - {"__module__", "__doc__", "reset"} == set()  # reset 말고는 그대로 물려받는다
    run = oc._run_episode_t0()
    assert run.__code__ is runner.run_episode.__code__ and run.__globals__["PedcaEnv"] is env_cls
    assert runner.run_episode.__globals__["PedcaEnv"] is PedcaEnv  # 하네스 모듈은 그대로


def test_runner_functions_reuse_followup_code():
    for name, rebound in oc.REBOUND_RUNNER.items():
        fn, original = getattr(oc, name), getattr(cf, name)
        assert fn.__code__ is original.__code__, name
        for n in rebound:
            assert fn.__globals__[n] is getattr(oc, n) or fn.__globals__[n] == getattr(oc, n) \
                or (n == "load_plan" and fn.__globals__[n] is oc.runtime_plan), (name, n)
        used = cb.global_names(original.__code__)
        followup_functions = {n for n in used if isinstance(getattr(cf, n, None), type(cf.load_plan))
                              and getattr(cf, n).__module__ == cf.__name__}
        assert followup_functions <= set(rebound), (name, followup_functions - set(rebound))
    assert oc.run_tasks.__globals__["load_plan"] is oc.runtime_plan  # 실제 실행 = 커밋된 계획·소스
    assert set(oc.REBOUND_CROSSCHECK) <= cb.global_names(cf.crosscheck.__code__)
    cross_used = {n for n in cb.global_names(cf.crosscheck.__code__) if isinstance(getattr(cf, n, None), type(cf.load_plan))
                  and getattr(cf, n).__module__ == cf.__name__}
    assert cross_used <= set(oc.REBOUND_CROSSCHECK)
    assert oc.execute_task.__globals__["measure"] is oc.measure and oc.run_tasks.__globals__["EXPERIMENT"] == oc.EXPERIMENT
    assert cf.run_tasks.__globals__["load_plan"] is cf.load_plan


# ----------------------------------------------------------------------
# 3. OFF t = 0 경로(짧은 실제 실행)
# ----------------------------------------------------------------------
SHORT_US, SHORT_WARMUP = 200_000, 100_000


def short(task):
    return dict(task, episode_us=SHORT_US, warmup_us=SHORT_WARMUP)


def plan_task(condition, item, seed=4):
    for t in oc.enumerate_tasks():
        if (t["condition"], t["item"], t["seed"]) == (condition, item, seed):
            return t
    raise KeyError((condition, item, seed))


def config_off_scenario(task):
    """설정 단계 끔: 같은 빌더(`burst_spread_inputs.make_scenario`와 같은 내용)에 `s3_static_intel(pedca=False)` —
    VO STA 전원 legacy EDCA(`intel_1144_config(pedca=False)`)."""
    from experiments import burst_spread_inputs as bsi
    from pedca_sim.harness.spec import ScenarioSpec, s3_static_intel

    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    episode, warmup = task["episode_us"], task["warmup_us"]
    window = math.gcd(1_000_000, episode, warmup)
    base = s3_static_intel(num_vo, num_be, 16_000, episode_us=episode, window_us=window,
                           warmup_windows=warmup // window, pedca=False, name="config-off")
    inner = functools.partial(bsi._build_scenario, base=base, arrival=task["arrival"], be_mode=task["be_mode"],
                              episode_us=episode, legacy=False)
    spec = ScenarioSpec(name="config-off", window_us=window, phases=base.phases,
                        build=functools.partial(cs._screen_build, inner=inner, agile_mode=None, trace=True))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec


def _strip(kpi):
    return {k: v for k, v in kpi.items() if k not in cs.TIMING_KPI_KEYS}


_CACHE = {}


def off_short(condition):
    if condition not in _CACHE:
        _CACHE[condition] = oc.measure(short(plan_task(condition, oc.OFF)))
    return _CACHE[condition]


@pytest.mark.parametrize("condition", oc.CONDITIONS)
def test_t0_off_equals_config_stage_off(condition):
    """t = 0 끔(결정 124 apply_off, env 생성 직후) = 설정 단계 끔 — 지문·KPI·구간 KPI·창 관측·창 KPI. config_summary만 다르다."""
    from pedca_sim.harness import DefaultPolicy, PolicySpec, run_episode

    task = short(plan_task(condition, oc.OFF))
    a = oc._run_episode_t0()(cs.build_scenario(task), PolicySpec("p", DefaultPolicy), task["seed"])
    b = run_episode(config_off_scenario(task), PolicySpec("p", DefaultPolicy), task["seed"])
    assert a.fingerprint == b.fingerprint
    assert _strip(a.kpi) == _strip(b.kpi)
    assert {k: _strip(v) for k, v in a.phase_kpi.items()} == {k: _strip(v) for k, v in b.phase_kpi.items()}
    assert [d["obs"] for d in a.decisions] == [d["obs"] for d in b.decisions]
    assert [_strip(d["window_kpi"]) for d in a.decisions] == [_strip(d["window_kpi"]) for d in b.decisions]
    assert a.config_summary["num_pedca"] == [12] and b.config_summary["num_pedca"] == [0]  # 설정의 기록만 다르다
    # 러너의 전체 측정(확인·점검 계수 포함)도 같은 궤적이다
    from pedca_sim.harness.result import jsonable

    result, rl, _ = off_short(condition)
    assert result["fingerprint"] == b.fingerprint
    assert result["phase_kpi"] == jsonable(_strip(b.phase_kpi[result["phase_label"]]))


@pytest.mark.parametrize("condition", ["16000B-vo12_be12-spread", "16000B-vo12_be0-burst"])
def test_off_run_checks_and_record_shape(condition):
    task = short(plan_task(condition, oc.OFF))
    result, rl, timing = off_short(condition)
    assert result["checks"] == dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                                    ds_cts_counts_consistent=True, trace_complete=True)
    assert result["applied_actions"] == [] and result["kpi"]["actions_applied"] == 0
    assert result["policy"] == oc.OFF and result["standard"] is True and result["mode"] == "pedca_off_t0"
    pc = result["params_check"]
    assert pc["t0"] == dict(clock_us=0, members_before=list(range(1, 13)), members_after=[], be_aifsn_sta=3,
                            be_aifsn_ap=3, menu_label=oc.OFF)
    assert pc["window_num_pedca"] == pc["window_num_active_pedca"] == pc["window_ds_transmitted"] == [0, 0]
    assert pc["windows_checked"] == 1 and pc["windows_with_warmup"] == 2
    assert pc["ds_cts_frames_from_t0"] == 0 == pc["pedca_path_frames_from_t0"] and pc["pedca_members_final"] == 0
    assert pc["sta_edca_aifsn"] == pc["ap_edca_aifsn"] == {"VO": 2, "BE": 3}
    assert set(result["off_activity_t0"].values()) == {0}
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    assert result["active"] == dict(num_active_sta=num_vo + num_be, num_active_pedca=0)
    assert result["secondary"]["group_completion_p95_us"] is not None and result["primary"]["value_us"] > 0
    assert rl["item"] == oc.OFF and rl["mode"] == "pedca_off_t0" and rl["num_active_pedca"] == 0
    assert sum(rl["bins"]["ds_cts_senders"]) == 0 and timing["episode_wall_s"] > 0


def test_m4_path_is_followup_measure_and_differs_from_off():
    """M4 = CWds 후속·선별 measure 그대로(같은 결과), 같은 조건·seed의 OFF와 궤적이 다르다(비교기가 차이를 잡는다)."""
    task = short(plan_task("16000B-vo12_be12-spread", cs.M4))
    new, new_rl, _ = oc.measure(task)
    old, old_rl, _ = cs.measure(task)
    assert new == old and new_rl == old_rl
    assert new["applied_actions"] == [dict(window=1, action={"kind": "param", "pedca": cf.M4_PEDCA})]
    off, off_rl, _ = off_short("16000B-vo12_be12-spread")
    assert off["fingerprint"] != new["fingerprint"]
    with pytest.raises(ValueError, match="방식"):
        oc.measure(dict(task, mode="be_control"))


def test_off_check_catches_a_broken_off(monkeypatch):
    """끔이 반쯤만 걸리면(멤버십을 안 끔 / BE AIFSN만 바뀜) 실행이 실패한다."""
    from experiments import default_inefficiency as di

    task = short(plan_task("16000B-vo12_be0-burst", oc.OFF, 5))

    def half_off(sim):
        action = di.MENU_V2_BE_OFF[di.OFF_INDEX]
        sim.apply_params(action["all"])  # 멤버십은 그대로

    monkeypatch.setattr(di, "apply_off", half_off)
    with pytest.raises(ValueError, match="t = 0 적용 기록"):
        oc.measure(task)


def test_off_check_requires_the_t0_hook(monkeypatch):
    """env가 t = 0 경로를 타지 않으면(보통 run_episode) 기록이 없어 실패한다 — 끔 없이 통과하지 않는다."""
    from pedca_sim.harness import runner

    monkeypatch.setitem(oc._T0_CACHE, "run_episode", runner.run_episode)
    with pytest.raises(ValueError, match="t = 0 적용 기록이 없다"):
        oc.measure(short(plan_task("16000B-vo12_be0-burst", oc.OFF, 6)))


def test_worker_process_runs_off_path(tmp_path):
    """spawn 작업자에서도 파생 measure·t = 0 기계장치·다시 묶은 execute_task가 같은 결과를 낸다."""
    task = short(plan_task("16000B-vo12_be0-burst", oc.OFF))
    sources = oc.source_hashes()
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info = pool.submit(oc._worker, (task, "p" * 64, sources, str(tmp_path), None)).result()
    assert runtime["source_sha"] == sources and runtime["python_implementation"] == platform.python_implementation()
    assert result == off_short("16000B-vo12_be0-burst")[0]
    assert cs.read_gzip_json(tmp_path / rl_info["path"]) == json.loads(cs.canonical(off_short("16000B-vo12_be0-burst")[1]))


# ----------------------------------------------------------------------
# 4·5. 합성 세계 — 참조(후속) 기록, 이 러너의 기록, 결정 72 요약
# ----------------------------------------------------------------------
#: 조건별 합성 OFF − M4(seed 4–8)와 결정 72 seed 1–3의 방향 — 결정 49·51 네 분류를 하나씩 만든다.
NEW_DELTA = {
    "16000B-vo12_be12-burst": [3000.0, 3050.0, 2950.0, 3030.0, 2970.0],    # 결정 72 + → 재현
    "16000B-vo12_be12-spread": [2000.0, 2040.0, 1960.0, 2020.0, 1980.0],   # 결정 72 − → 반대
    "16000B-vo12_be0-burst": [100.0, -80.0, 60.0, -50.0, 20.0],            # 결정 72 + → 방향만
    "16000B-vo12_be0-spread": [100.0, -80.0, 60.0, -50.0, 20.0],           # 결정 72 − → 불확정
}
EXPECTED_CLASS = {"16000B-vo12_be12-burst": cf.CLASS_REPRODUCED, "16000B-vo12_be12-spread": cf.CLASS_OPPOSITE,
                  "16000B-vo12_be0-burst": cf.CLASS_DIRECTION_ONLY, "16000B-vo12_be0-spread": cf.CLASS_UNDETERMINED}
D72_SIGN = {"16000B-vo12_be12-burst": 1, "16000B-vo12_be12-spread": -1, "16000B-vo12_be0-burst": 1,
            "16000B-vo12_be0-spread": -1}


def has_be(c):
    return cs.COMPOSITIONS[c.split("-")[1]][1] > 0


def m4_value(c, s):
    return 9000.0 + 1000.0 * oc.CONDITIONS.index(c) + 10 * s


def off_value(c, s):
    return m4_value(c, s) + NEW_DELTA[c][SEEDS.index(s)]


def be_value(item, c, s):
    if not has_be(c):
        return 0
    return 1_000_000 + 1000 * s if item == cs.M4 else 1_100_000 + 900 * s


def fake_rl(task):
    return dict(format=1, task_id=task["task_id"], task_key=task["task_key"], item=task["item"], mode=task["mode"],
                condition=task["condition"], num_active_pedca=0 if task["item"] == oc.OFF else 12,
                bins=dict(ds_cts_senders=[task["seed"], 0, 1]), fragments=dict(sta_id=[task["seed"]]))


def fake_result(task, primary, be_bytes):
    off = task["item"] == oc.OFF
    params = dict(mode=task["mode"], windows_checked=17)
    if off:
        params.update(windows_with_warmup=18, t0=dict(members_before=list(range(1, 13)), members_after=[]))
    result = dict(
        format=1, task=task, condition=task["condition"], item=task["item"], mode=task["mode"], policy=task["item"],
        seed=task["seed"], fingerprint=cs.sha(cs.canonical(dict(k=task["condition"], i=task["item"], s=task["seed"]))),
        primary=dict(metric="worst_sta_fragment_p95_us", value_us=primary),
        secondary=dict(group_completion_p95_us=primary + 5000.0),
        be=dict(txops_total=10 + task["seed"], model_success_bytes=be_bytes),
        mechanism=dict(ds_cts=dict(events=0 if off else 7, received_events=0 if off else 5)),
        kpi=dict(vo_mean_us=1.0 + primary / 1e9), params_check=params,
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                    trace_complete=True))
    if off:
        result["off_activity_t0"] = dict(ds_cts_events=0, rl_ds_cts_senders=0)
    return result


def write_ref_record(ref_dir, ftask, fplan, result, rl, *, os_byte=None, with_rl_file=False, layout="flat"):
    data = bytearray(cs.gzip_json_bytes(rl))
    if os_byte is not None:
        data[oc.GZIP_OS_BYTE] = os_byte
    if with_rl_file:
        path = Path(ref_dir) / "rl_series" / f"{ftask['task_id']}.json.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(data))
    record = dict(format=1, status="complete", task=ftask, plan_sha=cf.plan_sha(fplan), result=result,
                  result_sha=cs.sha(cs.canonical(result)),
                  runtime=dict(host="mini", pid=1, python_implementation="PyPy", python_version="3.12",
                               source_sha=fplan["source_sha"], wall_s=1.0),
                  rl_series=dict(path=f"rl_series/{ftask['task_id']}.json.gz", sha256=cs.sha(bytes(data)),
                                 bytes=len(data)))
    target = Path(ref_dir) / (f"{ftask['task_id']}.json" if layout == "flat" else f"tasks/{ftask['task_id']}.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(cs.canonical(record))
    return record


def build_reference(ref_dir, *, os_byte=0x13, with_rl_file=False):
    """합성 후속 계획 + M4 seed 4–8 펼쳐 넣기 두 조건 기록(PyPy가 쓰는 gzip OS 바이트 0x13로)."""
    fplan = cf.plan_value("2" * 40, cf.source_hashes(), "v2")
    cs.immutable_json(Path(ref_dir) / "followup_plan.json", fplan)
    refs = {}
    for t in fplan["tasks"]:
        if t["kind"] == "production" and t["group"] == "indep" and t["item"] == cs.M4 \
                and t["condition"] in oc.GATE_CONDITIONS:
            c, s = t["condition"], t["seed"]
            result, rl = fake_result(t, m4_value(c, s), be_value(cs.M4, c, s)), fake_rl(t)
            write_ref_record(ref_dir, t, fplan, result, rl, os_byte=os_byte, with_rl_file=with_rl_file)
            refs[(c, s)] = (t, result, rl)
    assert len(refs) == 10
    return fplan, refs


def make_world(tmp_path, monkeypatch, **ref_kwargs):
    """계획(커밋 검사는 시험에서만 끈다) + 합성 참조 + 합성 측정(관문 작업은 참조 결과에 작업만 바꾼 것)."""
    monkeypatch.setattr(oc, "committed_sources", lambda sources: None)
    monkeypatch.setattr(oc, "committed_plan", lambda path, sources: "0" * 40)
    path = tmp_path / "plan.json"
    path.write_bytes(oc.plan_bytes())
    fplan, refs = build_reference(tmp_path / "ref", **ref_kwargs)

    def measure(task):
        c, s = task["condition"], task["seed"]
        if task["item"] == cs.M4 and c in oc.GATE_CONDITIONS:
            _, result, rl = refs[(c, s)]
            return (dict(copy.deepcopy(result), task=task),
                    dict(rl, task_id=task["task_id"], task_key=task["task_key"]), dict(episode_wall_s=0.01))
        value = m4_value(c, s) if task["item"] == cs.M4 else off_value(c, s)
        return fake_result(task, value, be_value(task["item"], c, s)), fake_rl(task), dict(episode_wall_s=0.01)

    # 실행 계획 = 사전 고정 설계 + 계보(시험의 커밋 "0"*40, 지금 소스) — run_tasks가 매니페스트에 쓰는 것과 같다
    plan = dict(oc.make_plan(), git_commit="0" * 40, source_sha=oc.source_hashes())
    return dict(path=path, out=tmp_path / "run", ref=tmp_path / "ref", fplan=fplan, refs=refs, measure=measure,
                plan=plan)


def d72_summary(path):
    """합성 결정 72 요약 — 조건마다 M4·OFF+BE3 seed 1–3 값(방향 = D72_SIGN)."""
    conditions = {}
    for c in oc.CONDITIONS:
        m4 = [m4_value(c, s) - 50.0 for s in (1, 2, 3)]
        off = [v + D72_SIGN[c] * (2000.0 + 30 * i) for i, v in enumerate(m4)]
        values = {}
        for label, p in ((cn.M4, m4), (cn.OFF_BE3, off)):
            values[label] = dict(seeds=[1, 2, 3], primary=p, group_completion=[x + 4000.0 for x in p],
                                 be_bytes=[(900_000 if label == cn.M4 else 950_000) + s if has_be(c) else 0
                                           for s in (1, 2, 3)], be_txops=[1, 2, 3], ds_cts_events=[0, 0, 0],
                                 fingerprints=["x"] * 3)
        conditions[c] = dict(values=values, has_be=has_be(c), size=16000)
    value = dict(format=1, experiment="cwds_be_nopedca", plan_sha="d" * 64, conditions=conditions)
    path.write_bytes(cs.canonical(value))
    return value


@pytest.mark.skipif(not CPYTHON, reason="compat는 CPython 전용")
@pytest.mark.parametrize("variant", [dict(), dict(os_byte=None, with_rl_file=True)])
def test_gate_compare_passes_on_exact_match(tmp_path, monkeypatch, variant):
    w = make_world(tmp_path, monkeypatch, **variant)
    oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=w["measure"])
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert (code, compat["status"], compat["compared"]) == (0, "PASS", 10), compat["errors"] or compat["mismatched"]
    first = compat["comparisons"][0]
    assert first["reference_task_id"] == "task-067" and first["fingerprint_equal"] and first["primary_equal"]
    assert first["reference_rl_content_compared"] is bool(variant.get("with_rl_file"))
    rows = oc.compare_reference(cs.read_json(w["out"] / "tasks" / "task-000.json")["result"],
                                cs.read_gzip_json(w["out"] / "rl_series" / "task-000.json.gz"),
                                cs.read_json(w["ref"] / "task-067.json"))
    (gz,) = [r for r in rows if r["field"].startswith("rl_series.gzip")]
    # 참조가 다른 인터프리터의 gzip OS 바이트(0x13)로 썼어도 내용이 같으면 같다; 같은 인터프리터면 자기 바이트로 맞는다
    want_os = variant.get("os_byte", 0x13)
    assert gz["equal"] and gz["new"]["reference_os_byte"] == (gz["new"]["own_os_byte"] if want_os is None else want_os)
    assert oc.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])
    # 관문 PASS 뒤에야 본실험이 돈다
    summary = oc.run_tasks(w["path"], w["out"], workers=0, subset="production", measure_fn=w["measure"])
    assert summary["done"] == 30 and summary["failed_this_run"] == [] and len(list((w["out"] / "tasks").iterdir())) == 40


@pytest.mark.skipif(not CPYTHON, reason="compat는 CPython 전용")
def test_gate_compare_fails_on_mismatch_missing_reference_and_missing_record(tmp_path, monkeypatch):
    w = make_world(tmp_path, monkeypatch)
    oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=w["measure"])
    rpath = w["out"] / "tasks" / "task-007.json"
    pristine = rpath.read_bytes()
    # (1) 결과 잎 하나가 다르면 FAIL — 그 잎만 불일치
    record = cs.read_json(rpath)
    record["result"]["secondary"]["group_completion_p95_us"] += 1e-9
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    rpath.write_bytes(cs.canonical(record))
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert code == 1 and compat["mismatched"] == ["task-007"]
    bad = [c for c in compat["comparisons"] if c["task_id"] == "task-007"][0]
    assert [m["field"] for m in bad["mismatches"]] == ["result.secondary.group_completion_p95_us"]
    assert not oc.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])
    with pytest.raises(ValueError, match="관문"):
        oc.run_tasks(w["path"], w["out"], workers=0, subset="production", measure_fn=w["measure"])
    rpath.write_bytes(pristine)
    # (2) RL 부가 내용이 한 값이라도 다르면 압축 바이트 비교가 FAIL
    rl_path = w["out"] / "rl_series" / "task-001.json.gz"
    rl_pristine = rl_path.read_bytes()
    rl = cs.read_gzip_json(rl_path)
    rl["bins"]["ds_cts_senders"][2] += 1
    rl_path.write_bytes(cs.gzip_json_bytes(rl))
    rec1 = cs.read_json(w["out"] / "tasks" / "task-001.json")
    rec1["rl_series"] = dict(rec1["rl_series"], sha256=cs.file_sha(rl_path), bytes=rl_path.stat().st_size)
    (w["out"] / "tasks" / "task-001.json").write_bytes(cs.canonical(rec1))
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert code == 1 and compat["mismatched"] == ["task-001"]
    bad = [c for c in compat["comparisons"] if c["task_id"] == "task-001"][0]
    assert [m["field"] for m in bad["mismatches"]][0].startswith("rl_series.gzip")
    rl_path.write_bytes(rl_pristine)
    rec1["rl_series"] = dict(rec1["rl_series"], sha256=cs.file_sha(rl_path), bytes=rl_path.stat().st_size)
    (w["out"] / "tasks" / "task-001.json").write_bytes(cs.canonical(rec1))
    # (3) 작업의 물리 축이 다르면(다른 seed의 참조를 맞댐) FAIL
    rows = oc.compare_reference(cs.read_json(w["out"] / "tasks" / "task-000.json")["result"],
                                cs.read_gzip_json(w["out"] / "rl_series" / "task-000.json.gz"),
                                cs.read_json(w["ref"] / "task-068.json"))
    assert {"task.seed", "result.seed", "result.fingerprint"} <= {r["field"] for r in rows if not r["equal"]}
    # (4) 참조 기록 파일이 없으면 오류 = FAIL(조용히 건너뛰지 않는다)
    (w["ref"] / "task-080.json").rename(w["ref"] / "task-080.json.bak")
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert code == 1 and compat["status"] == "FAIL" and [e["task_id"] for e in compat["errors"]] == ["task-008"]
    assert "참조 기록 파일이 없다" in compat["errors"][0]["error"]
    (w["ref"] / "task-080.json.bak").rename(w["ref"] / "task-080.json")
    # (5) 참조 기록이 변조되면(결과 SHA 불일치) 오류
    ref = cs.read_json(w["ref"] / "task-069.json")
    ref["result"]["primary"]["value_us"] += 1
    (w["ref"] / "task-069.json").write_bytes(cs.canonical(ref))
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert code == 1 and [e["task_id"] for e in compat["errors"]] == ["task-002"]
    ref["result"]["primary"]["value_us"] -= 1
    (w["ref"] / "task-069.json").write_bytes(cs.canonical(ref))
    # (6) 이 러너의 관문 기록이 아직 없으면 INCOMPLETE(3) — 관문은 열리지 않는다
    (w["out"] / "tasks" / "task-009.json").unlink()
    code, compat = oc.run_compat(w["path"], w["out"], w["ref"])
    assert (code, compat["status"], compat["missing"]) == (3, "INCOMPLETE", ["task-009"])
    assert not oc.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])


def test_production_refuses_without_gate_pass_and_resume_lock(tmp_path, monkeypatch):
    w = make_world(tmp_path, monkeypatch)
    for kwargs in (dict(), dict(subset="production"), dict(task_ids="task-010"), dict(subset="cpython-crosscheck")):
        with pytest.raises(ValueError, match="관문"):
            oc.run_tasks(w["path"], w["out"], workers=0, measure_fn=w["measure"], **kwargs)
    assert not (w["out"] / "tasks").exists()
    calls = []

    def flaky(task):
        calls.append(task["task_id"])
        if task["task_id"] == "task-003" and calls.count("task-003") == 1:
            raise RuntimeError("일부러 실패")
        return w["measure"](task)

    summary = oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=flaky)
    assert summary["done"] == 9 and summary["failed_this_run"] == ["task-003"]
    summary = oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=flaky, retry_failed=True)
    assert summary["done"] == 10 and calls.count("task-003") == 2 and calls.count("task-000") == 1  # 재개
    manifest = cs.read_json(w["out"] / "manifest.json")
    assert manifest["experiment"] == oc.EXPERIMENT and manifest["plan_sha"] == oc.plan_sha(w["plan"])
    # 다른 계획의 PASS 보고·다른 폴더 기록의 보고로는 열리지 않는다
    shas = {tid: cs.read_json(w["out"] / "tasks" / f"{tid}.json")["result_sha"] for tid in w["plan"]["subsets"]["gate"]}

    def report(**change):
        value = dict(status="PASS", experiment=oc.EXPERIMENT, plan_sha=oc.plan_sha(w["plan"]),
                     comparisons=[dict(task_id=t, equal=True, new_result_sha=s) for t, s in shas.items()])
        value.update(change)
        target = tmp_path / f"compat-{len(list(tmp_path.glob('compat-*')))}.json"
        cs.atomic_json(target, value)
        return target

    assert oc.gate_passed(report(), w["plan"], w["out"])
    assert not oc.gate_passed(report(plan_sha="0" * 64), w["plan"], w["out"])
    assert not oc.gate_passed(report(experiment="cwds_followup"), w["plan"], w["out"])
    assert not oc.gate_passed(report(comparisons=[dict(task_id=t, equal=True, new_result_sha=s)
                                                  for t, s in list(shas.items())[:9]]), w["plan"], w["out"])
    assert not oc.gate_passed(report(comparisons=[dict(task_id=t, equal=True, new_result_sha="f" * 64)
                                                  for t in shas]), w["plan"], w["out"])
    (w["out"] / "run.lock").write_text("1")
    with pytest.raises(ValueError, match="잠금"):
        oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=w["measure"])


def t4_ci(xs):
    m = mean(xs)
    h = cf.T95_DF4 * stdev(xs) / math.sqrt(len(xs))
    return m, m - h, m + h


def series_for(item, c):
    results = []
    for s in SEEDS:
        task = plan_task(c, item, s)
        value = m4_value(c, s) if item == cs.M4 else off_value(c, s)
        results.append(fake_result(task, value, be_value(item, c, s)))
    return oc.series(results, SEEDS)


def test_statistics_and_classification_on_synthetic_rows(tmp_path):
    d72 = d72_summary(tmp_path / "d72.json")
    for c in oc.CONDITIONS:
        v_m4, v_off = series_for(cs.M4, c), series_for(oc.OFF, c)
        d_m4, d_off = oc.d72_series(d72, c, cn.M4), oc.d72_series(d72, c, cn.OFF_BE3)
        row = oc.comparison_row(c, v_off, v_m4, d_off, d_m4)
        diffs = [o - m for o, m in zip(v_off["primary"], v_m4["primary"])]
        m, lo, hi = t4_ci(diffs)
        assert row["delta"]["mean"] == pytest.approx(m) and row["delta"]["ci95"] == pytest.approx([lo, hi])
        assert row["delta"]["values"] == diffs and row["seeds"] == list(SEEDS)
        assert row["gain_pct"] == pytest.approx((mean(v_m4["primary"]) - mean(v_off["primary"]))
                                                / mean(v_m4["primary"]) * 100)
        assert row["classification"] == EXPECTED_CLASS[c], c
        assert row["selection_direction"] == ("item_higher" if D72_SIGN[c] > 0 else "item_lower")
        assert (row["item_name"], row["reference_name"]) == ("OFF", "M4")
        if has_be(c):
            assert row["be_ratio"] == pytest.approx(mean(v_off["be_bytes"]) / mean(v_m4["be_bytes"]))
            assert row["be_delta"]["mean"] == pytest.approx(mean(x - y for x, y in zip(v_off["be_bytes"],
                                                                                        v_m4["be_bytes"])))
        else:
            assert row["be_ratio"] is None and row["be_delta"] is None
        g = row["group"]
        assert g["delta"]["mean"] == pytest.approx(m) and g["gain_pct"] == pytest.approx(
            (mean(v_m4["group_completion"]) - mean(v_off["group_completion"])) / mean(v_m4["group_completion"]) * 100)
        # 결정 72 seed 1–3 나란히(df 2)
        d = row["decision72"]
        d_diffs = [o - m for o, m in zip(d_off["primary"], d_m4["primary"])]
        h2 = cs.T95_DF2 * stdev(d_diffs) / math.sqrt(3)
        assert d["delta"]["mean"] == pytest.approx(mean(d_diffs))
        assert d["delta"]["ci95"] == pytest.approx([mean(d_diffs) - h2, mean(d_diffs) + h2])
        assert d["m4_estimate"]["values"] == d_m4["primary"] and d["off_estimate"]["values"] == d_off["primary"]
        assert row["selection"]["delta"]["mean"] == pytest.approx(mean(d_diffs))
    # 평균 차이가 정확히 0이면(결정 51) 불확정, seed 짝이 아니면 거부
    zero = dict(series_for(cs.M4, oc.CONDITIONS[0]))
    row = oc.comparison_row(oc.CONDITIONS[0], zero, zero, oc.d72_series(d72, oc.CONDITIONS[0], cn.OFF_BE3),
                            oc.d72_series(d72, oc.CONDITIONS[0], cn.M4))
    assert row["classification"] == cf.CLASS_UNDETERMINED
    with pytest.raises(ValueError, match="seed"):
        oc.comparison_row(oc.CONDITIONS[0], dict(zero, seeds=[1, 2, 3, 4, 5]), zero,
                          oc.d72_series(d72, oc.CONDITIONS[0], cn.OFF_BE3), oc.d72_series(d72, oc.CONDITIONS[0], cn.M4))
    with pytest.raises(ValueError, match="seed"):
        oc.series([fake_result(plan_task(oc.CONDITIONS[0], cs.M4, s), 1.0, 0) for s in (5, 4, 6, 7, 8)], SEEDS)
    bad = copy.deepcopy(d72)
    bad["experiment"] = "cwds_followup"
    (tmp_path / "bad.json").write_bytes(cs.canonical(bad))
    with pytest.raises(ValueError, match="결정 72"):
        oc.load_d72(tmp_path / "bad.json")


@pytest.mark.skipif(not CPYTHON, reason="compat·crosscheck·summarize는 CPython 전용")
def test_end_to_end_summary(tmp_path, monkeypatch):
    w = make_world(tmp_path, monkeypatch)
    oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=w["measure"])
    assert oc.run_compat(w["path"], w["out"], w["ref"])[0] == 0
    oc.run_tasks(w["path"], w["out"], workers=0, measure_fn=w["measure"])
    d72 = d72_summary(tmp_path / "d72.json")
    # 기록이 PyPy가 아니면(여기서는 CPython) 교차 확인 없이도 된다. PyPy 기록이 섞이면 교차 확인 보고가 필요하다.
    value = oc.summarize(w["path"], w["out"], tmp_path / "d72.json")
    assert [r["condition"] for r in value["rows"]] == list(oc.CONDITIONS)
    assert {r["condition"]: r["classification"] for r in value["rows"]} == EXPECTED_CLASS
    assert value["off_checks"]["runs"] == 20 and value["off_checks"]["activity_nonzero"] == 0
    assert value["provenance"]["gate"]["status"] == "PASS" and len(value["provenance"]["gate"]["compared"]) == 10
    assert value["values"]["16000B-vo12_be12-burst"]["decision72_M4"]["primary"] == \
        d72["conditions"]["16000B-vo12_be12-burst"]["values"][cn.M4]["primary"]
    out = w["out"] / "summary"
    written = cs.read_json(out / "summary.json")
    assert written["companion_sha256"] == {"items.csv": cs.file_sha(out / "items.csv"),
                                           "summary.md": cs.file_sha(out / "summary.md")}
    assert (out / "items.csv").read_text().count("\n") == 5 and "결정 125" in (out / "summary.md").read_text()
    # 관문 기록이 compat 뒤 바뀌면 거부
    rpath = w["out"] / "tasks" / "task-004.json"
    record = cs.read_json(rpath)
    record["result"]["kpi"]["vo_mean_us"] += 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    rpath.write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="compat 뒤"):
        oc.summarize(w["path"], w["out"], tmp_path / "d72.json")


@pytest.mark.skipif(not CPYTHON, reason="crosscheck·summarize는 CPython 전용")
def test_pypy_records_need_a_crosscheck_report(tmp_path, monkeypatch):
    w = make_world(tmp_path, monkeypatch)
    oc.run_tasks(w["path"], w["out"], workers=0, subset="gate", measure_fn=w["measure"])
    assert oc.run_compat(w["path"], w["out"], w["ref"])[0] == 0
    oc.run_tasks(w["path"], w["out"], workers=0, measure_fn=w["measure"])
    d72_summary(tmp_path / "d72.json")
    rpath = w["out"] / "tasks" / "task-030.json"
    record = cs.read_json(rpath)
    record["runtime"]["python_implementation"] = "PyPy"
    rpath.write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="교차 확인"):
        oc.summarize(w["path"], w["out"], tmp_path / "d72.json")
    oc.run_tasks(w["path"], tmp_path / "cpy", workers=0, subset="cpython-crosscheck", measure_fn=w["measure"],
                 compat_path=w["out"] / "compat.json")
    code, cross = oc.crosscheck(w["path"], w["out"], tmp_path / "cpy", tmp_path / "cross.json")
    assert code == 0 and cross["shared"] == w["plan"]["subsets"]["cpython-crosscheck"]
    value = oc.summarize(w["path"], w["out"], tmp_path / "d72.json", crosscheck_path=tmp_path / "cross.json")
    assert value["provenance"]["crosscheck"]["status"] == "PASS" and value["run_interpreters"] == ["CPython", "PyPy"]


def test_statistics_commands_refuse_non_cpython(monkeypatch, tmp_path):
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    missing = tmp_path / "nothing.json"
    for call in (lambda: oc.run_compat(missing, tmp_path, tmp_path), lambda: oc.crosscheck(missing, tmp_path, tmp_path,
                                                                                           missing),
                 lambda: oc.summarize(missing, tmp_path, missing)):
        with pytest.raises(SystemExit, match="CPython"):
            call()
    assert list(tmp_path.iterdir()) == []


def test_dry_run_estimate(capsys):
    plan = oc.make_plan()
    assert set(oc.RUN_COST_S) == {(c, i) for c in oc.CONDITIONS for i in (cs.M4, oc.OFF)}
    full = oc.estimate(plan, plan["subsets"]["default"], 12)
    assert full["cpu_s"] == 5 * sum(oc.RUN_COST_S.values()) and full["ideal_s"] == pytest.approx(full["cpu_s"] / 12)
    gate = oc.estimate(plan, plan["subsets"]["gate"], 12)
    assert gate["rounds_s"] == max(oc.RUN_COST_S[(c, cs.M4)] for c in oc.GATE_CONDITIONS)
    assert oc.main(["run", "--plan", str(oc.DEFAULT_PLAN), "--dry-run", "--workers", "12"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["tasks"] == 40 and printed["workers"] == 12 and printed["plan_file_sha256"] == cs.sha(oc.plan_bytes())
