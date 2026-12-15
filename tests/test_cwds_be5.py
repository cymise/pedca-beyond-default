"""experiments/cwds_be5.py — 결정 60 메뉴 v2 × 일반 EDCA BE AIFSN 5 정적 측정 러너의 회귀 검사.

1. 작업 목록·묶음(관문 재실행 2 + 본실험 189, B-BE5 참고 3은 본실험을 앞당김)과 정의(표기·값의 출처·메뉴 v2)
2. 적용 기전: 선별 `measure`·후속 실행기 코드 재사용, 범위 지정 행동이 STA·AP에 BE AIFSN을 걸고 되돌림,
   VO·VI·BK·CW·TXOP·수명으로 새지 않음, 실효 파라미터 확인(통과·거부·AP 몫을 뺀 탐침)
3. 짧은 실제 실행 — 관문 재실행 = 선별 measure 정확히(같은 비교기로 BE5는 다름), 작업자 프로세스
4. 실행기(관문 강제·재개), compat → crosscheck → summarize → audit 전 과정(합성 기록), 변조 검출, CPython 전용 거부
"""
from __future__ import annotations

import copy
import json
import platform
import subprocess
import sys
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

import pytest

from experiments import cwds_be5 as cb
from experiments import cwds_followup as cf
from experiments import cwds_screen as cs

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"
SEEDS = (1, 2, 3)


# ----------------------------------------------------------------------
# 1. 작업 목록·정의
# ----------------------------------------------------------------------
def test_task_counts_groups_and_subsets():
    tasks = cb.enumerate_tasks("v2")
    kinds, groups = {}, {}
    for t in tasks:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    assert len(tasks) == 191 and kinds == {"check": 2, "production": 189} and groups == {"replay": 2, "be5": 189}
    assert len({t["task_key"] for t in tasks}) == len({t["task_id"] for t in tasks}) == 191
    production = [t for t in tasks if t["kind"] == "production"]
    # 7항목 × 조건 9 × seed 1–3, 각각 한 번(결정 60의 설계 — 행의 "63회"는 7 × 9)
    assert sorted((t["condition"], t["base_item"], t["seed"]) for t in production) == sorted(
        (c, b, s) for c in cb.CONDITIONS for b in cb.ITEMS for s in SEEDS)
    assert all(t["be_aifsn"] == 5 and t["item"] == f"{t['base_item']}_be5" and t["mode"] == "be_param"
               for t in production)
    sub = cb.subsets(tasks, "v2")
    assert sub["gate"] == [f"task-{i:03d}" for i in range(5)]  # 계획 순서 맨 앞
    assert sub["replay"] == sub["gate"][:2] and sub["b-be5-reference"] == sub["gate"][2:]
    assert sub["default"] == [t["task_id"] for t in tasks]
    by_id = {t["task_id"]: t for t in tasks}
    replay = [by_id[i] for i in sub["replay"]]
    assert [(t["condition"], t["base_item"], t["seed"]) for t in replay] == [
        (s["condition"], s["item"], s["seed"]) for s in cf.REPLAY_SPECS]
    assert all(t["be_aifsn"] == 3 and t["item"].endswith("_be3") and t["kind"] == "check" for t in replay)
    ref = [by_id[i] for i in sub["b-be5-reference"]]
    assert [(t["condition"], t["item"], t["seed"]) for t in ref] == [
        ("16000B-vo4_be12-burst", f"{cs.M4}_be5", s) for s in SEEDS] and all(t["kind"] == "production" for t in ref)
    cross = [by_id[i] for i in sub["cpython-crosscheck"]]
    assert [(t["condition"], t["menu_name"], t["seed"]) for t in cross] == [
        ("16000B-vo12_be12-spread", "M2", 2), ("160B-vo4_be12-native", "M7", 3)]
    assert all((t["episode_us"], t["warmup_us"]) == (18_000_000, 1_000_000) for t in tasks)
    assert all((t["be_mode"] == "random") == (t["size"] == 16000) for t in tasks)


def test_audit_task_counts_follow_the_menu():
    """audit의 작업 수 확인이 메뉴 판을 따른다(v3 = 6항목 162 + 관문 재실행 2). 예전 감사는 v2의 (2, 189, 191)로 고정돼
    표준 타이밍 재실행 4-6(메뉴 v3 계획)의 감사를 '작업 수' 발견 하나로 FAIL 냈다."""
    for menu, want in cb.AUDIT_TASK_COUNTS.items():
        kinds = [t["kind"] for t in cb.enumerate_tasks(menu)]
        assert (kinds.count("check"), kinds.count("production"), len(kinds)) == want


def test_menu_v2_labels_and_value_sources():
    assert cb.MENU_V2 == {"M1": "a2_cw7-7_ds2_p1_q2", "M2": "a2_cw3-7_ds2_p4_q1", "M3": "a2_cw1-3_ds0_p4_q1",
                          "M4": "a2_cw7-7_ds0_p1_q2", "M6": "a2_cw3-7_ds0_p4_q1", "M7": "a2_cw1-3_ds0_p4_q2",
                          "M8": "a2_cw7-7_ds0_p4_q1"}
    assert cb.MENU_V2_WITH_GAP["M5"] is None and len(cb.labels14()) == 14 == len(set(cb.labels14()))
    # BE AIFSN 5 = AGILE 논문 Table 2(HIGH·LOW), 기본 = AGILE OFF 표(VO 2, BE 3)
    assert cb.BE_AIFSN_ALT == 5 == cs.AGILE_EXPECTED["AGILE-HIGH"]["edca_aifsn"]["BE"]
    assert cb.EDCA_DEFAULT_AIFSN == {"VO": 2, "BE": 3} and cb.BE_AIFSN_VALUES == (3, 5)
    assert cb.be_label(cf.M1, 5) == "a2_cw7-7_ds2_p1_q2_be5" and cb.parse_label("a2_cw7-7_ds2_p1_q2_be5") == (cf.M1, 5)
    assert cb.parse_label(cs.M3) == (cs.M3, 3)
    assert [cb.name_of(x) for x in (cf.M1, cb.be_label(cf.M1, 5), cb.be_label(cs.BUNDLE, 3))] == [
        "M1", "M1+BE5", "M8+BE3"]
    for bad in ("a2_cw7-7_ds2_p1_q2_be4", "a2_cw7-7_ds3_p1_q2_be5", cs.QSRC3):
        with pytest.raises(ValueError):
            cb.parse_label(bad)
    assert all(cb.standard_be(x) for x in cb.labels14())
    plan = cb.plan_value("0" * 40, {"x": "0" * 64}, "v2")
    assert json.loads(cs.canonical(plan)) == plan  # 계획은 JSON 왕복 뒤에도 같아야 load_plan이 받는다


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.cwds_be5; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_measure_reuses_screen_measure_code():
    names = set(cs.measure.__code__.co_names)
    assert set(cb.REBOUND_MEASURE_NAMES) <= names  # 선별 measure가 실제로 이 이름들을 부른다
    assert cb._MEASURE_BE.__code__ is cs.measure.__code__
    g = cb._MEASURE_BE.__globals__
    assert g["_policy_spec"] is cb.policy_spec_be and g["_check_params"] is cb.check_params_be
    assert g["is_standard_item"] is cb.standard_be
    for name in names & set(vars(cs)):  # 나머지(시나리오 빌더 포함)는 선별 모듈의 것 그대로
        if name not in cb.REBOUND_MEASURE_NAMES:
            assert g[name] is vars(cs)[name], name
    assert cs.measure.__globals__["_policy_spec"] is cs._policy_spec  # 선별 모듈은 그대로


def test_runner_functions_reuse_followup_code():
    """실행기·교차 확인은 후속 러너의 코드 객체 그대로이고, 그 코드가 부르는 후속 러너 함수는 전부 이 모듈 것으로 묶였다."""
    for name, rebound in cb.REBOUND_RUNNER.items():
        fn, original = getattr(cb, name), getattr(cf, name)
        assert fn.__code__ is original.__code__, name
        for n in rebound:
            assert fn.__globals__[n] is getattr(cb, n) or fn.__globals__[n] == getattr(cb, n), (name, n)
        used = cb.global_names(original.__code__)
        followup_functions = {n for n in used if isinstance(getattr(cf, n, None), types.FunctionType)
                              and getattr(cf, n).__module__ == cf.__name__}
        assert followup_functions <= set(rebound), (name, followup_functions - set(rebound))
    assert cb.run_tasks.__globals__["EXPERIMENT"] == cb.crosscheck.__globals__["EXPERIMENT"] == "cwds_be5"
    assert cf.run_tasks.__globals__["load_plan"] is cf.load_plan  # 후속 모듈은 그대로
    with pytest.raises(ValueError, match="부르지 않는"):
        cb._rebind(cf.crosscheck, "x", no_such_name=1)


# ----------------------------------------------------------------------
# 2. 적용 기전
# ----------------------------------------------------------------------
def shrink(task, episode_us=200_000, warmup_us=100_000):
    return dict(task, episode_us=episode_us, warmup_us=warmup_us)


def plan_task(condition, base, be=5):
    for t in cb.enumerate_tasks("v2"):
        if (t["condition"], t["base_item"], t["be_aifsn"]) == (condition, base, be):
            return t
    raise KeyError((condition, base, be))


SMOKE = {
    "replay-160": shrink(cb.enumerate_tasks("v2")[1]),                        # M2 BE 3, 160B VO12·BE12
    "be5-16k": shrink(plan_task("16000B-vo4_be12-burst", cs.M4)),         # B-BE5 참고 조건
    "be5-160": shrink(plan_task("160B-vo12_be12-native", cf.M2)),
}
_CACHE = {}


def smoke(name):
    if name not in _CACHE:
        _CACHE[name] = cb.measure(SMOKE[name])
    return _CACHE[name]


def screen_twin(task):
    """선별 러너의 같은 (조건, 메뉴 항목, seed) 작업을 같은 짧은 시간 축으로."""
    for t in cs.enumerate_tasks():
        if t["kind"] == "production" and (t["condition"], t["item"], t["seed"]) == \
                (task["condition"], task["base_item"], task["seed"]):
            return shrink(t, task["episode_us"], task["warmup_us"])
    raise KeyError(task)


def test_be_action_shape():
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    for base in cb.ITEMS:
        for be in (3, 5):
            action = cb.be_action(base, be)
            assert set(action) == {"bss", "sta"} and set(action["bss"]) == {0} and set(action["sta"]) == {cb.AP_ID}
            bss, ap = action["bss"][0], action["sta"][cb.AP_ID]
            assert isinstance(bss, ParamAction) and bss.pedca == parse_combo_label(base)
            assert bss.edca == {"aifsn": {"BE": be}} and ap.edca == {"aifsn": {"BE": be}}  # VO 키 없음 — 부분 갱신
            assert ap.pedca == {} and bss.pedca_enabled is None and ap.pedca_enabled is None
            assert bss.edca["aifsn"] is not ap.edca["aifsn"]  # 두 행동이 dict를 공유하지 않는다


def _edca_snapshot(node):
    return {name: dict(getattr(node.edca_params, name)) for name in ("aifsn", "cwmin", "cwmax", "txop_limit",
                                                                     "msdu_lifetime_us")}


def test_action_applies_be_aifsn_to_stas_and_ap_and_switches_back():
    """실제 env: 1 s 행동이 모든 non-AP STA(BSS 범위)와 AP(STA 범위, ap_edca)의 BE AIFSN을 5로, 다음 행동이 3으로
    되돌린다. EDCAF 캐시도 같이 바뀌고, 그 밖의 EDCA 필드(VO·VI·BK AIFSN, CW, TXOP, 수명)는 끝까지 그대로다."""
    from pedca_sim.agent.env import PedcaEnv
    from pedca_sim.agent.menu import parse_combo_label

    for name in ("be5-160", "be5-16k"):
        task = shrink(SMOKE[name], 400_000, 100_000)
        scenario = cs.build_scenario(task)
        env = PedcaEnv(scenario.build(task["seed"]), window_us=scenario.window_us, enforce_standard_actions=False)
        env.reset(task["seed"])
        nodes = list(env.sim.stations)
        ap = [s for s in nodes if s.is_ap]
        assert [s.id for s in ap] == [cb.AP_ID] and ap[0].edca_params is not ap[0].bss.edca  # AP는 자기 뷰
        before = {s.id: _edca_snapshot(s) for s in nodes}
        assert all(before[s.id]["aifsn"]["BE"] == 3 and before[s.id]["aifsn"]["VO"] == 2 for s in nodes)
        combo = parse_combo_label(task["base_item"])
        for be in (5, 3, 5):
            env.step(cb.be_action(task["base_item"], be))
            for s in nodes:
                now = _edca_snapshot(s)
                assert now["aifsn"] == dict(before[s.id]["aifsn"], BE=be), (name, be, s.id)
                assert {k: now[k] for k in now if k != "aifsn"} == {k: before[s.id][k] for k in now if k != "aifsn"}
                assert s.edcafs["BE"].aifsn == be and s.edcafs["VI"].aifsn == before[s.id]["aifsn"]["VI"]
                if not s.is_ap:
                    assert {k: getattr(s.pedca_params, k) for k in combo} == combo
                    assert s.pedca_params.dsr_min == 0 and not s.pedca_params.legacy_ds_slot_aifsn
            detached = [e["sta_id"] for e in env._detached_sta_params()]
            assert detached == [cb.AP_ID]  # AP 말고 자기 뷰를 가진 STA가 생기지 않는다


@pytest.mark.parametrize("name", sorted(SMOKE))
def test_smoke_one_task_of_each_kind(name):
    task = SMOKE[name]
    result, rl, timing = smoke(name)
    assert result["checks"] == dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                                    ds_cts_counts_consistent=True, trace_complete=True)
    assert result["primary"]["value_us"] > 0 and result["kpi"]["actions_applied"] == 1
    assert result["policy"] == task["item"] and result["standard"] is True
    check = result["params_check"]
    assert check["windows_checked"] == 1  # 200 ms / 100 ms 창 — 워밍업 뒤 모든 창
    want = {"VO": 2, "BE": task["be_aifsn"]}
    assert check["sta_edca_aifsn"] == check["ap_edca_aifsn"] == want and check["legacy_ds_slot_aifsn"] is False
    assert check["expected"]["bss_edca_aifsn"]["BE"] == check["expected"]["ap_edca_aifsn"]["BE"] == task["be_aifsn"]
    assert check["fixed_fields_checked"] == list(cb.FIXED_EDCA_FIELDS)
    (applied,) = result["applied_actions"]
    assert applied["window"] == 1 and applied["action"]["kind"] == "scoped"
    assert applied["action"]["sta"] == {"0": {"edca": {"aifsn": {"BE": task["be_aifsn"]}}}}
    assert result["config_summary"]["aifsn"][0]["BE"] == 3 and result["config_summary"]["legacy_ds_slot_aifsn"] == [False]
    assert rl["item"] == task["item"] and rl["mode"] == "be_param" and rl["n_bins"] == 2 and timing["episode_wall_s"] > 0


def test_replay_path_equals_screen_measure_and_be5_differs():
    """관문 재실행(BE 3을 범위 지정 행동으로 다시 검) = 선별 measure(ParamAction) 정확히. 같은 비교기로 BE5는 다르다."""
    task = SMOKE["replay-160"]
    new, new_rl, _ = smoke("replay-160")
    old, old_rl, _ = cs.measure(screen_twin(task))
    assert new["task"] != old["task"] and new["applied_actions"] != old["applied_actions"]
    rows = cb.compare_replay(new, json.loads(cs.canonical(new_rl)), old, json.loads(cs.canonical(old_rl)))
    assert rows and all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    assert {r["field"].split(".")[0] for r in rows} >= {"result", "task", "rl_series", "expected_difference"}
    assert new["fingerprint"] == old["fingerprint"] and new["final_pedca_params"] == old["final_pedca_params"]
    tampered = copy.deepcopy(old)
    tampered["be"]["model_success_bytes"] += 1
    assert [r["field"] for r in cb.compare_replay(new, new_rl, tampered, old_rl) if not r["equal"]] == [
        "result.be.model_success_bytes"]
    # 같은 조건·seed에서 BE AIFSN 5 — 궤적이 달라진다(비교기가 실제 차이를 잡는다)
    be5_task = shrink(plan_task(task["condition"], task["base_item"]))
    assert be5_task["seed"] == task["seed"]
    be5, be5_rl, _ = cb.measure(be5_task)
    bad = [r["field"] for r in cb.compare_replay(be5, be5_rl, old, old_rl) if not r["equal"]]
    assert "result.fingerprint" in bad


def run_episode_be(task):
    from pedca_sim.harness import run_episode

    scenario = cs.build_scenario(task)
    action, policy = cb.policy_spec_be(task)
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    captured = {}
    ep = run_episode(scenario, policy, task["seed"],
                     inspect=lambda env, _p: captured.update(cs._capture(env, num_vo)))
    return scenario, ep, captured, action


def test_check_params_rejects_wrong_effective_values():
    task = SMOKE["be5-160"]
    scenario, ep, captured, action = run_episode_be(task)
    ok = cb.check_params_be(task, scenario, ep, captured, action)
    assert ok["windows_checked"] == 1 and ok["ap_edca_aifsn"] == {"VO": 2, "BE": 5}

    def broken(mutate):
        e, c = copy.deepcopy(ep), copy.deepcopy(captured)
        mutate(e, c)
        with pytest.raises(ValueError):
            cb.check_params_be(task, scenario, e, c, action)

    measured = [i for i, d in enumerate(ep.decisions) if d["decided"]]

    def set_info(path, value):
        def mutate(e, _c):
            target = e.decisions[measured[0]]["info"]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
        return mutate

    broken(set_info(("aifsn", "BE"), 3))                          # BSS BE가 바뀌지 않음
    broken(set_info(("aifsn", "VO"), 4))                          # VO로 샘
    broken(set_info(("bss_params", 0, "aifsn", "VI"), 3))         # VI로 샘(BSS 뷰)
    broken(set_info(("bss_params", 0, "cwmin", "BE"), 31))        # CW로 샘
    broken(set_info(("bss_params", 0, "txop_limit", "VO"), 12_345))  # TXOP로 샘
    broken(set_info(("bss_params", 0, "pedca", "cwds"), 0))       # P-EDCA 필드가 항목과 다름
    broken(set_info(("pedca_aifsn",), 3))
    broken(set_info(("sta_params",), []))                         # AP 뷰가 기록에 없음

    def ap_field(key, ac, value):
        def mutate(e, _c):
            for entry in e.decisions[measured[0]]["info"]["sta_params"]:
                entry["edca"][key][ac] = value
        return mutate
    broken(ap_field("aifsn", "BE", 3))                            # AP BE가 바뀌지 않음
    broken(ap_field("aifsn", "BK", 2))                            # AP BK로 샘
    broken(ap_field("cwmax", "BE", 1023))                         # AP CW로 샘

    def extra_sta(e, _c):
        e.decisions[measured[0]]["info"]["sta_params"].append(dict(sta_id=3, bss_id=0, edca={}))
    broken(extra_sta)

    def not_applied(e, _c):
        e.decisions[measured[0]]["applied"] = False
    broken(not_applied)

    def warmup_agile(e, _c):
        e.config_summary["aifsn"][0]["BE"] = 5                    # 워밍업이 기본값이 아님
    broken(warmup_agile)

    def ap_final(_e, c):
        next(s for s in c["stations"] if s["is_ap"])["edca_aifsn"]["BE"] = 3
    broken(ap_final)

    def flag_on(_e, c):
        for s in c["stations"]:
            s["legacy_ds_slot_aifsn"] = True
    broken(flag_on)
    with pytest.raises(ValueError):  # 계획과 다른 행동
        cb.check_params_be(task, scenario, ep, captured, cb.be_action(task["base_item"], 3))


def test_probe_check_catches_a_broken_ap_part(monkeypatch):
    """탐침: AP STA 범위 몫을 빼거나(AP BE가 3에 남음) 다른 STA에 주면 측정이 실행을 거부한다. 관문 재실행(BE 3)에서는
    AP 몫을 빼도 AP 값이 정의(BE 3)와 같으므로 통과하는 것이 맞다."""
    original = cb.be_action

    def without_ap(base, be):
        action = original(base, be)
        action.pop("sta")
        return action

    def wrong_sta(base, be):
        action = original(base, be)
        action["sta"] = {1: action["sta"][cb.AP_ID]}
        return action

    task = SMOKE["be5-160"]
    monkeypatch.setattr(cb, "be_action", without_ap)
    with pytest.raises(ValueError, match="AP EDCA AIFSN"):
        cb.measure(task)
    monkeypatch.setattr(cb, "be_action", wrong_sta)
    with pytest.raises(ValueError, match="자기 뷰"):
        cb.measure(task)
    monkeypatch.setattr(cb, "be_action", without_ap)
    result, _rl, _t = cb.measure(SMOKE["replay-160"])
    assert result["params_check"]["ap_edca_aifsn"] == {"VO": 2, "BE": 3}

    def without_bss_edca(base, be):  # AP만 BE 5, non-AP STA는 BE 3에 남음
        from pedca_sim.agent.types import ParamAction

        action = original(base, be)
        action["bss"] = {cb.BSS_ID: ParamAction(pedca=dict(action["bss"][cb.BSS_ID].pedca))}
        return action

    monkeypatch.setattr(cb, "be_action", without_bss_edca)
    with pytest.raises(ValueError, match="BSS EDCA AIFSN"):
        cb.measure(task)


def test_probe_mid_run_ap_revert_is_caught_by_the_window_check(monkeypatch):
    """깨뜨리기 탐침: 행동 없이 시뮬레이터 안에서 AP의 BE AIFSN을 측정 구간 가운데 한 창만 3으로 되돌렸다가 다음 창에 5로
    돌려 놓으면, 끝 시점 확인(최종 AP 값 5)은 통과하지만 창마다 확인이 그 창을 잡는다."""
    from pedca_sim.agent.env import PedcaEnv

    original = PedcaEnv.step
    calls = []

    def step(self, action):
        calls.append(1)
        ap = next(s for s in self.sim.stations if s.is_ap)
        if len(calls) in (3, 4):  # 3번째 결정 직전 = 창 3 시작에 되돌리고, 창 4 시작에 다시 5
            ap.edca_params.aifsn["BE"] = 3 if len(calls) == 3 else 5
            ap.reload_edca_params()
        return original(self, action)

    monkeypatch.setattr(PedcaEnv, "step", step)
    task = shrink(SMOKE["be5-160"], 600_000, 100_000)
    scenario, ep, captured, action = run_episode_be(task)
    assert len(calls) == 5 and next(s for s in captured["stations"] if s["is_ap"])["edca_aifsn"]["BE"] == 5
    windows = {d["window"]: [e["edca"]["aifsn"]["BE"] for e in d["info"]["sta_params"]]
               for d in ep.decisions if d["decided"]}
    assert windows == {1: [5], 2: [5], 3: [3], 4: [5], 5: [5]}
    with pytest.raises(ValueError, match="창 3: AP EDCA AIFSN"):
        cb.check_params_be(task, scenario, ep, captured, action)


def test_worker_process_path_runs_rebound_measure(tmp_path):
    """spawn 작업자에서도 다시 묶은 measure·execute_task가 같은 결과를 낸다(모듈 import 시 묶음)."""
    task = SMOKE["be5-160"]
    sources = cb.source_hashes()
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info = pool.submit(cb._worker, (task, "p" * 64, sources, str(tmp_path), None)).result()
    assert runtime["nice"] >= 10 and runtime["source_sha"] == sources
    assert runtime["python_implementation"] == platform.python_implementation()
    assert result == smoke("be5-160")[0]
    assert cs.read_gzip_json(tmp_path / rl_info["path"]) == json.loads(cs.canonical(smoke("be5-160")[1]))


# ----------------------------------------------------------------------
# 4. 실행기·전 과정(합성 기록)
# ----------------------------------------------------------------------
def make_plan(tmp_path):
    plan = cb.plan_value("0" * 40, cb.source_hashes(), "v2")
    path = tmp_path / "plan.json"
    cs.immutable_json(path, plan)
    return plan, path


def combo_of(label):
    from pedca_sim.agent.menu import parse_combo_label

    return parse_combo_label(label)


def fake_result(task, primary, be_bytes, *, screen=False, ds_events=10):
    """합성 기록. `screen=True`면 선별 비AGILE 항목 모양(1 s ParamAction), 아니면 이 러너 모양(범위 지정 행동)."""
    fp = cs.sha(cs.canonical(dict(k=task["task_key"])))
    if screen:
        combo = combo_of(task["item"])
        actions = [dict(window=1, action={"kind": "param", "pedca": combo})]
        params = dict(mode="param", expected=combo, windows_checked=17)
        standard = True
    else:
        combo = combo_of(task["base_item"])
        edca = {"aifsn": {"BE": task["be_aifsn"]}}
        aifsn = {"VO": 2, "BE": task["be_aifsn"]}
        actions = [dict(window=1, action={"kind": "scoped", "bss": {"0": {"pedca": combo, "edca": edca}},
                                          "sta": {"0": {"edca": edca}}})]
        params = dict(mode="be_param", base_item=task["base_item"], be_aifsn=task["be_aifsn"], windows_checked=17,
                      sta_edca_aifsn=aifsn, ap_edca_aifsn=aifsn, sta_pedca_aifsn=combo["aifsn"],
                      legacy_ds_slot_aifsn=False)
        standard = True
    ds = dict(window_us=[1, 2], events=ds_events, received_events=ds_events - 2, collided_events=2, ds_cts_frames=12,
              senders_per_event={"1": 8}, events_with_ap_overlap=0, events_flag_overlapped=1,
              collided_events_by_partner_class={"rts/sta/edca/VO": 2}, partner_frames_by_class={})
    kpi = dict(rejections=0, actions_applied=1, decisions=17, vo_mean_us=1.0 + primary / 1e9)
    return dict(
        format=1, task=task, condition=task["condition"], item=task["item"], mode=task["mode"], standard=standard,
        scenario="s", policy=task["item"], seed=task["seed"], episode_us=task["episode_us"], window_us=1_000_000,
        num_windows=18, phase_label="p", fingerprint=fp, primary=dict(metric="x", value_us=primary),
        secondary=dict(group_completion_p95_us=primary, harness_worst_vo_p95_us=primary),
        be=dict(txops_total=10 + task["seed"], txops_sta=8, txops_ap=2 + task["seed"], rts_events_sta=8,
                rts_events_ap=2 + task["seed"], model_success_bytes=be_bytes, data_attempt_airtime_us=5),
        mechanism=dict(ds_cts=ds, ds_cts_transmissions=12, pedca_txop_successes=4, pedca_txop_failures=1),
        kpi=kpi, phase_kpi=dict(kpi, worst_vo_p95_us=primary, be_txops=10), event_summary=dict(x=1),
        measurement=None, input_sha256=None, epoch_payload_sha256=None, final_pedca_params={"1": dict(combo)},
        params_check=params, applied_actions=actions, active=dict(num_active_sta=24), trace=dict(digest_sha256=fp),
        config_summary=dict(x=1),
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                    trace_complete=True))


def write_record(out, task, plan, result, impl="PyPy", rl=None):
    rl = rl if rl is not None else dict(format=1, task_id=task["task_id"], task_key=task["task_key"],
                                        item=task["item"], mode=task["mode"], bins=dict(x=[1, 2]),
                                        fragments=dict(sta_id=[task["seed"]]))
    data = cs.gzip_json_bytes(rl)
    rl_path = Path(out) / "rl_series" / f"{task['task_id']}.json.gz"
    rl_path.parent.mkdir(parents=True, exist_ok=True)
    rl_path.write_bytes(data)
    info = dict(path=f"rl_series/{rl_path.name}", sha256=cs.sha(data), bytes=len(data))
    record = dict(format=1, status="complete", task=task, plan_sha=cs.plan_sha(plan), result=result,
                  result_sha=cs.sha(cs.canonical(result)),
                  runtime=dict(host="h", pid=1, python_implementation=impl, python_version="3.12",
                               source_sha=plan["source_sha"], wall_s=1.0),
                  rl_series=info)
    path = Path(out) / "tasks" / f"{task['task_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cs.canonical(record))
    return record


def has_be(c):
    return cs.COMPOSITIONS[c.split("-")[1]][1] > 0


def screen_value(c, item, seed):
    """BE AIFSN 3 값 — 조건마다 메뉴 최선이 돌아가며 바뀐다(16000B-vo12_be0-spread에서는 E·F M3가 최선)."""
    rank = (cb.ITEMS.index(item) + cb.CONDITIONS.index(c)) % 7
    p = 9000.0 + 100.0 * rank + 7 * seed
    b = (1_000_000 + 1000 * seed + 10 * cb.ITEMS.index(item)) if has_be(c) else 0
    return p, b


def be5_value(c, base, seed):
    """BE5 값 — BE 있는 조건은 낮고(14항목 최선이 메뉴 v2 최선과 다르게), BE 없는 조건은 BE 3과 정확히 같다."""
    p, b = screen_value(c, base, seed)
    if not has_be(c):
        return p, 0
    return p - 1500.0 - 3 * seed * seed, b - 20_000 * seed


def build_world(tmp_path):
    """합성 선별(계획·기록·summary45·compat) + E·F 요약 + 후속(계획·B-BE5 기록) + 이 러너의 계획·기록·CPython 폴더."""
    screen_dir = tmp_path / "screen"
    splan = cs.plan_value("1" * 40, cs.source_hashes())
    cs.immutable_json(screen_dir / "plan.json", splan)
    sindex = {(t["condition"], t["item"], t["seed"]): t for t in splan["tasks"]
              if t["kind"] in ("production", "supplement")}
    screen_results = {}
    ef = dict(plan_sha="e" * 64, production_complete=True, records=[])
    table, item_sources = {}, {}
    for c in cb.CONDITIONS:
        table[c], item_sources[c] = {}, {}
        for base in cb.ITEMS:
            values = [screen_value(c, base, s) for s in SEEDS]
            table[c][base] = dict(primary=[v[0] for v in values], be_bytes=[v[1] for v in values], be_txops=[1, 2, 3])
            if c.startswith("16000B-") and base == cs.M3:
                cond = cf._conditions()[c]
                sources = []
                for s, (p, b) in zip(SEEDS, values):
                    result = dict(fingerprint=cs.sha(f"ef{c}{s}".encode()),
                                  measurement=dict(worst_sta_fragment_p95_us=p),
                                  event_summary=dict(
                                      be=dict(sta=dict(model_success_bytes=b // 2), ap=dict(model_success_bytes=b - b // 2)),
                                      sources={f"BE_{r}_pedca{q}": dict(rts_attempts=s + q) for r in ("sta", "ap")
                                               for q in (0, 1)}))
                    task = dict(task_id=f"ef-{c}-{s}", composition=cond["composition"], arrival=cond["arrival"],
                                candidate=cs.M3, seed=s, be_mode="random", legacy=False)
                    ef["records"].append(dict(task=task, result=result, result_sha=cs.sha(cs.canonical(result))))
                    sources.append(dict(kind="reused_ef", task_id=task["task_id"], fingerprint=result["fingerprint"]))
                    # 걸러져야 하는 기록(비호환·고정 BE): 값이 달라도 쓰이면 안 된다
                    for extra in (dict(task, legacy=True, task_id=f"legacy-{c}-{s}"),
                                  dict(task, be_mode="fixed", task_id=f"fixed-{c}-{s}")):
                        bogus = dict(result, measurement=dict(worst_sta_fragment_p95_us=1.0))
                        ef["records"].append(dict(task=extra, result=bogus, result_sha=cs.sha(cs.canonical(bogus))))
                item_sources[c][cs.M3] = sources
                continue
            for s in SEEDS:
                t = sindex[(c, base, s)]
                p, b = screen_value(c, base, s)
                result = fake_result(t, p, b, screen=True)
                write_record(screen_dir / "main", t, splan, result)
                screen_results[(c, base, s)] = (t, result)
    ef_path = tmp_path / "ef" / "summary.json"
    ef_path.parent.mkdir(parents=True)
    ef_path.write_bytes(json.dumps(ef).encode())
    reuse = {r["task"]["task_id"]: r for r in ef["records"]}
    cs.atomic_json(screen_dir / "main" / "compat.json", dict(
        status="PASS", plan_sha=cs.plan_sha(splan), reuse_sources=dict(
            ef_summary=dict(sha256=cs.sha(ef_path.read_bytes())),
            ef_records_result_sha={f"{c}|{cs.M3}|{s}": reuse[f"ef-{c}-{s}"]["result_sha"]
                                   for c in cb.CONDITIONS if c.startswith("16000B-") for s in SEEDS})))
    best = {}
    for c in cb.CONDITIONS:
        means = {b: sum(table[c][b]["primary"]) / 3 for b in cb.ITEMS}
        item = min(cb.ITEMS, key=lambda b: (means[b], cb.ITEMS.index(b)))
        best[c] = dict(item=item, mean=mean(table[c][item]["primary"]), be_bytes_mean=None)
    s45 = dict(format=1, plan_sha=cs.plan_sha(splan), table=table, item_sources=item_sources,
               menu_v2=dict(cb.MENU_V2_WITH_GAP),
               rule45=dict(final_menu=[cs.M3, cs.M4, cs.M6, cs.M7, cs.BUNDLE, cf.M1, cf.M2], final_menu_best=best,
                           baseline={c: dict(item=cs.M4, mean=1.0, be_bytes_mean=None) for c in cb.CONDITIONS}))
    s45_path = screen_dir / "main" / "summary45" / "summary.json"
    cs.atomic_json(s45_path, s45)
    # 후속 러너: 계획 + B-BE5 기록(참고 조건 seed 1–3)
    fdir = tmp_path / "followup"
    fplan = cf.plan_value("2" * 40, cf.source_hashes())
    cs.immutable_json(fdir / "plan.json", fplan)
    for t in fplan["tasks"]:
        if t["group"] == "decomp" and t["item"] == "B-BE5" and t["condition"] == cb.BBE5_REFERENCE["condition"]:
            p, b = be5_value(t["condition"], cs.M4, t["seed"])
            result = fake_result(dict(t, base_item=cs.M4, be_aifsn=5), p + 100.0 * t["seed"], b + 5000)
            result.update(task=t, params_check=dict(mode="b_family", windows_checked=17, legacy_ds_slot_aifsn=True,
                                                    ds_cts_slot_base_aifsn=2))
            write_record(fdir / "main", t, fplan, result)
    # 이 러너
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    for t in plan["tasks"]:
        if t["group"] == "replay":
            st, sres = screen_results[(t["condition"], t["base_item"], t["seed"])]
            mine = fake_result(t, 1.0, 1)
            result = dict(copy.deepcopy(sres), task=t, item=t["item"], mode=t["mode"], policy=t["item"],
                          applied_actions=mine["applied_actions"], params_check=mine["params_check"])
            srl = cs.read_gzip_json(screen_dir / "main" / "rl_series" / f"{st['task_id']}.json.gz")
            write_record(out, t, plan, result, rl=dict(srl, task_id=t["task_id"], task_key=t["task_key"],
                                                       item=t["item"], mode=t["mode"]))
        else:
            p, b = be5_value(t["condition"], t["base_item"], t["seed"])
            write_record(out, t, plan, fake_result(t, p, b))
    for tid in plan["subsets"]["cpython-crosscheck"]:
        record = cs.read_json(out / "tasks" / f"{tid}.json")
        rl = cs.read_gzip_json(out / record["rl_series"]["path"])
        write_record(tmp_path / "cpython", record["task"], plan, record["result"], impl="CPython", rl=rl)
    return dict(plan=plan, path=path, out=out, screen_plan=screen_dir / "plan.json", screen_out=screen_dir / "main",
                s45=s45_path, ef=ef_path, fplan=fdir / "plan.json", fout=fdir / "main", cross=tmp_path / "cross.json",
                cpython=tmp_path / "cpython")


def full_pipeline(w):
    code, compat = cb.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["fplan"], w["fout"])
    assert (code, compat["status"], compat["compared"]) == (0, "PASS", 2), compat["mismatched"] or compat["errors"]
    assert compat["b_be5_reference"]["status"] == "complete", compat["b_be5_reference"]
    code, cross = cb.crosscheck(w["path"], w["out"], w["cpython"], w["cross"])
    assert code == 0 and cross["shared"] == w["plan"]["subsets"]["cpython-crosscheck"]
    return cb.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["ef"],
                        crosscheck_path=w["cross"])


def audit_args(w):
    return (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["ef"])


@pytest.mark.skipif(not CPYTHON, reason="compat·crosscheck·summarize·audit는 CPython 전용")
def test_end_to_end_summary_and_audit(tmp_path):
    w = build_world(tmp_path)
    value = full_pipeline(w)
    rows = value["rows"]
    with_be = [c for c in cb.CONDITIONS if has_be(c)]
    assert len(rows) == 9 * 14 + len(with_be)  # 14항목 최선이 메뉴 v2 최선과 다른 조건(BE 있는 조건)만 한 줄 더
    assert {r["part"] for r in rows} == set(cb.PARTS)
    c = "16000B-vo12_be0-spread"  # E·F M3가 메뉴 v2 최선인 BE 없는 조건
    block = value["conditions"][c]
    assert block["menu_best"]["item"] == cs.M3 and block["values"][cs.M3]["ds_cts_events"] is None
    assert block["best14"] == dict(item=cs.M3, name="M3", mean=block["menu_best"]["mean"], is_menu_best=True)
    m3 = next(r for r in rows if (r["part"], r["condition"], r["reference"]) == ("be5_vs_be3", c, cs.M3))
    assert m3["delta"]["mean"] == 0.0 and m3["be_ratio"] is None and m3["ds_cts_events_reference_mean"] is None
    assert m3["ds_cts_events_item_mean"] == 10
    c = "160B-vo12_be12-native"
    block = value["conditions"][c]
    assert block["best14"]["item"].endswith("_be5") and not block["best14"]["is_menu_best"]
    assert [x["item"] for x in block["ranking14"]][0] == f"{block['menu_best']['item']}_be5"
    row = next(r for r in rows if (r["part"], r["condition"], r["item"], r["reference"]) ==
               ("be5_vs_be3", c, f"{cf.M2}_be5", cf.M2))
    assert row["item_name"] == "M2+BE5" and row["reference_name"] == "M2" and row["be_ratio"] < 1
    assert row["be_delta"]["values"] == [-20_000, -40_000, -60_000] and row["gain_pct"] > 0
    assert len(value["ef_records"]) == 18 and value["gate"]["b_be5_reference"]["status"] == "complete"
    assert value["gate"]["b_be5_reference"]["delta_primary"]["n"] == 3
    summary_dir = w["out"] / "summary"
    md = (summary_dir / "summary.md").read_text()
    assert "결정 60" in md and "M1+BE5" in md and "서술만" in md and "판정 안 함" in md
    for word in ("때문", "원인", "효과"):
        assert word not in md  # 인과 표현 없음
    assert (summary_dir / "items.csv").read_text().count("\n") == len(rows) + 1
    code, report = cb.audit(*audit_args(w))
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    assert report["recomputed_rows"] == len(rows)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_audit_catches_tampering(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    args = audit_args(w)
    summary_path = w["out"] / "summary" / "summary.json"
    pristine = json.loads(summary_path.read_bytes())
    pristine.pop("companion_sha256")

    def tampered(mutate):
        s = copy.deepcopy(pristine)
        mutate(s)
        cb.write_summary_set(summary_path.parent, s)
        code, report = cb.audit(*args)
        cb.write_summary_set(summary_path.parent, pristine)
        return code, {f["kind"] for f in report["findings"]}

    assert cb.audit(*args)[0] == 0
    # 수치·표시를 바꾸고 CSV·MD까지 한 벌로 다시 써도 재계산이 잡는다
    def shift_delta(s):
        s["rows"][0]["delta"]["mean"] += 1.0
    assert tampered(shift_delta) == (1, {"row"})
    assert tampered(lambda s: s["rows"][5].__setitem__("be_ratio", 0.5)) == (1, {"row"})
    assert tampered(lambda s: s["rows"][5].__setitem__("item_name", "M9+BE5")) == (1, {"row"})

    def duplicate(s):
        bogus = copy.deepcopy(s["rows"][0])
        bogus["delta"]["mean"] += 777.0
        s["rows"].insert(0, bogus)
    assert tampered(duplicate) == (1, {"rows"})
    c = "160B-vo12_be12-native"

    def swap_best(s):
        rank = s["conditions"][c]["ranking14"]
        rank[0], rank[1] = rank[1], rank[0]
    assert tampered(swap_best) == (1, {"ranking"})
    # summary.md에 찍히는 표시 칸(메뉴 v2 최선·14항목 최선의 이름, 항목 집합, 교차 확인 상태)도 재계산과 맞댄다
    assert tampered(lambda s: s["conditions"][c]["menu_best"].__setitem__("name", "M5")) == (1, {"menu_best"})
    assert tampered(lambda s: s["conditions"][c]["best14"].__setitem__("name", "M5+BE5")) == (1, {"ranking"})
    assert tampered(lambda s: s["conditions"][c]["values"].pop(cs.M7)) == (1, {"values"})
    assert tampered(lambda s: s["provenance"]["crosscheck"].__setitem__("status", "FAIL")) == (1, {"provenance"})
    assert tampered(lambda s: s["conditions"][c]["values"][cs.M4]["be_bytes"].__setitem__(0, 7)) == (1, {"values"})
    assert tampered(lambda s: s["gate"]["b_be5_reference"]["per_seed"][0].__setitem__("primary_us", 1.0)) == \
        (1, {"gate"})
    # CSV만 바뀜(한 벌이 아님)
    csv_path = summary_path.parent / "items.csv"
    csv_path.write_text(csv_path.read_text().replace("M2+BE5", "M2+BE3", 1))
    code, report = cb.audit(*args)
    assert code == 1 and {f["kind"] for f in report["findings"]} == {"companion"}
    cb.write_summary_set(summary_path.parent, pristine)
    # 원자료 기록 하나(SHA까지 맞춘 변조) — 요약이 가리키는 SHA와 재계산 둘 다 어긋난다
    tid = next(t["task_id"] for t in w["plan"]["tasks"] if t["condition"] == c and t["base_item"] == cf.M2
               and t["kind"] == "production")
    record = cs.read_json(w["out"] / "tasks" / f"{tid}.json")
    record["result"]["primary"]["value_us"] += 500.0
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    code, report = cb.audit(*args)
    assert code == 1 and {"summary", "row"} <= {f["kind"] for f in report["findings"]}
    # 실효 파라미터 요약이 설계와 다르면(AP 몫이 빠진 실행처럼) 감사가 잡는다
    record["result"]["primary"]["value_us"] -= 500.0
    record["result"]["params_check"]["ap_edca_aifsn"] = {"VO": 2, "BE": 3}
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    code, report = cb.audit(*args)
    assert code == 1 and "params" in {f["kind"] for f in report["findings"]}


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_audit_checks_every_field_summary_md_prints(tmp_path):
    """깨뜨리기 패스: summary.md에 찍히지만 감사가 재계산과 맞대지 않던 칸(한 벌로 다시 써도 잡혀야 한다)."""
    w = build_world(tmp_path)
    full_pipeline(w)
    args = audit_args(w)
    summary_path = w["out"] / "summary" / "summary.json"
    pristine = json.loads(summary_path.read_bytes())
    pristine.pop("companion_sha256")

    def tampered(mutate):
        s = copy.deepcopy(pristine)
        mutate(s)
        cb.write_summary_set(summary_path.parent, s)
        code, report = cb.audit(*args)
        cb.write_summary_set(summary_path.parent, pristine)
        return code, {f["kind"] for f in report["findings"]}

    # design에서 항목 하나를 빼면 summary.md의 표에서 그 항목 행이 조용히 사라진다(MD는 요약의 design으로 만든다)
    def drop_item(s):
        s["design"]["items"] = s["design"]["items"][:-1]
    assert tampered(drop_item) == (1, {"summary"})
    assert tampered(lambda s: s["interpreter"].__setitem__("python_implementation", "PyPy")) == (1, {"summary"})
    # 관문 재실행 행(지문 같음·합 유래 차이 칸)
    assert tampered(lambda s: s["gate"]["replay"][0].__setitem__("fingerprint_equal", False)) == (1, {"gate"})
    assert tampered(lambda s: s["gate"]["replay"][1].__setitem__("sum_derived_differences", ["x"])) == (1, {"gate"})
    # 교차 확인 인터프리터 쌍과 '같은 인터프리터끼리' 표시
    assert tampered(lambda s: s["provenance"]["crosscheck"].__setitem__("cross_interpreter", False)) == \
        (1, {"provenance"})
    assert tampered(lambda s: s["provenance"]["crosscheck"].__setitem__("interpreters", [["CPython", "CPython"]])) \
        == (1, {"provenance"})
    # B-BE5 참고: compat 보고와 요약을 함께, 차이·CI·비까지 맞춰 바꿔도 이 러너 기록의 seed 값과 맞대어 잡는다
    compat_path = w["out"] / "compat.json"
    compat0 = json.loads(compat_path.read_bytes())
    compat = copy.deepcopy(compat0)
    ref = compat["b_be5_reference"]
    ref["per_seed"][0]["be_bytes"] += 777
    bb = [r["be_bytes"] for r in ref["per_seed"]]
    fb = [r["followup_be_bytes"] for r in ref["per_seed"]]
    ref.update(delta_be_bytes=cs.paired_ci(bb, fb), be_ratio=mean(bb) / mean(fb))
    cs.atomic_json(compat_path, compat)
    s = copy.deepcopy(pristine)
    s["gate"]["b_be5_reference"] = ref
    cb.write_summary_set(summary_path.parent, s)
    code, report = cb.audit(*args)
    assert code == 1 and {f["kind"] for f in report["findings"]} == {"gate"}
    assert any("B-BE5 참고" in f["detail"] and "기록과 다르다" in f["detail"] for f in report["findings"])
    cs.atomic_json(compat_path, compat0)
    cb.write_summary_set(summary_path.parent, pristine)
    assert cb.audit(*args)[0] == 0


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_audit_rejects_a_summary_built_from_a_mismatched_ef_summary(tmp_path, monkeypatch):
    """깨뜨리기 패스: summarize는 다른 E·F 요약을 거부하지만(선별 compat·summary45와 맞댐), 감사는 그 고리 없이 E·F 파일만
    보았다 — 요약을 그 파일로 다시 만들면(summarize 확인을 우회한 변조의 대역) 감사가 통과했다. 이제 summary45와 맞댄다."""
    w = build_world(tmp_path)
    full_pipeline(w)
    ef = json.loads(w["ef"].read_bytes())
    c = "16000B-vo4_be12-burst"  # M3가 메뉴 v2 최선이 아닌 조건
    for record in ef["records"]:
        t = record["task"]
        if (not t.get("legacy") and t["be_mode"] == "random" and t["candidate"] == cs.M3 and t["seed"] == 1
                and f"16000B-{t['composition']}-{t['arrival']}" == c):
            record["result"]["measurement"]["worst_sta_fragment_p95_us"] -= 4000.0
            record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    other = tmp_path / "ef_other.json"
    other.write_bytes(json.dumps(ef).encode())
    with pytest.raises(ValueError, match="E·F"):  # summarize는 막는다
        cb.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], other,
                     crosscheck_path=w["cross"])

    def unguarded(ef_records, _s45, _screen_compat, condition):
        cond = cf._conditions()[condition]
        results, used = [], {}
        for seed in SEEDS:
            r = ef_records[(cond["composition"], cond["arrival"], cs.M3, seed)]
            results.append(r["result"])
            used[f"{condition}|{cs.M3}|{seed}"] = r["result_sha"]
        return dict(seeds=list(SEEDS), primary=[r["measurement"]["worst_sta_fragment_p95_us"] for r in results],
                    be_bytes=[cs.ef_be_success_bytes(r) for r in results],
                    be_txops=[cs.ef_be_txops(r) for r in results], ds_cts_events=None,
                    ds_cts_received_events=None), used

    monkeypatch.setattr(cb, "_check_screen_compat", lambda *_a: None)
    monkeypatch.setattr(cb, "ef_m3_series", unguarded)
    cb.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], other, crosscheck_path=w["cross"])
    code, report = cb.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], other)
    assert [(f["kind"], f["detail"]) for f in report["findings"]] == [
        ("ef_record", f"{c} M3: E·F 기록 값이 summary45 표와 다르다")]
    # 기록을 바꿔치기(다른 task id)해도 summary45 item_sources와 맞대어 잡는다
    for record in ef["records"]:
        if record["task"].get("task_id") == f"ef-{c}-2":
            record["task"]["task_id"] = "ef-swapped"
    other.write_bytes(json.dumps(ef).encode())
    cb.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], other, crosscheck_path=w["cross"])
    code, report = cb.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], other)
    assert code == 1 and f"{c} M3: E·F 기록이 summary45 item_sources(task id·지문)와 다르다" in \
        [f["detail"] for f in report["findings"]]


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_summarize_guards(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    base = (w["path"], w["out"], w["screen_plan"], w["screen_out"])
    run = dict(crosscheck_path=w["cross"])
    bad45 = tmp_path / "bad45.json"
    # summary45 표가 선별 기록과 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["table"]["160B-vo4_be12-native"][cs.M6]["primary"][0] += 1.0
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="summary45"):
        cb.summarize(*base, bad45, w["ef"], **run)
    # 메뉴 v2가 이 러너의 메뉴와 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["menu_v2"]["M5"] = cs.QSRC3
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="menu_v2"):
        cb.summarize(*base, bad45, w["ef"], **run)
    # E·F 기록 출처가 summary45 item_sources와 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["item_sources"]["16000B-vo4_be12-burst"][cs.M3][1]["fingerprint"] = "0" * 64
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="item_sources"):
        cb.summarize(*base, bad45, w["ef"], **run)
    # E·F 파일이 선별 compat의 재사용 출처와 다르면 멈춘다
    other_ef = tmp_path / "ef2.json"
    other_ef.write_bytes(w["ef"].read_bytes() + b"\n")
    with pytest.raises(ValueError, match="E·F"):
        cb.summarize(*base, w["s45"], other_ef, **run)
    # 교차 확인이 묶음 일부만 비교했으면 멈춘다
    cross = cs.read_json(w["cross"])
    cross["shared"] = cross["shared"][:1]
    bad_cross = tmp_path / "bad_cross.json"
    cs.atomic_json(bad_cross, cross)
    with pytest.raises(ValueError, match="교차 확인"):
        cb.summarize(*base, w["s45"], w["ef"], crosscheck_path=bad_cross)
    # compat의 B-BE5 참고 대조가 complete가 아니면 멈춘다
    compat = cs.read_json(w["out"] / "compat.json")
    compat["b_be5_reference"]["status"] = "incomplete"
    bad_compat = tmp_path / "bad_compat.json"
    cs.atomic_json(bad_compat, compat)
    with pytest.raises(ValueError, match="B-BE5"):
        cb.summarize(*base, w["s45"], w["ef"], compat_path=bad_compat, **run)
    # compat 뒤 관문 기록이 바뀌면 멈춘다
    gate = w["plan"]["subsets"]["replay"][0]
    record = cs.read_json(w["out"] / "tasks" / f"{gate}.json")
    record["result"]["kpi"]["decisions"] = 99
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{gate}.json").write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="compat"):
        cb.summarize(*base, w["s45"], w["ef"], **run)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_compat_replay_gates_and_b_be5_reference_does_not(tmp_path):
    w = build_world(tmp_path)
    # B-BE5 참고는 차이가 있어도(합성 값이 다르다) 관문 상태에 들어가지 않는다
    code, compat = cb.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["fplan"], w["fout"])
    ref = compat["b_be5_reference"]
    assert code == 0 and ref["gated"] is False and not any(r["fingerprint_equal"] for r in ref["per_seed"])
    assert all(r["differing_leaves"] > 0 and r["warmup"] == "default" and r["followup_warmup"] == "AGILE-LOW"
               for r in ref["per_seed"])
    assert ref["delta_primary"]["values"] == [-100.0, -200.0, -300.0] and ref["delta_be_bytes"]["mean"] == -5000
    assert ref["per_seed"][0]["followup_effective"]["legacy_ds_slot_aifsn"] is True
    assert cb.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])
    # 재실행 기록 하나가 선별과 다르면 FAIL, 관문 밖 작업을 배정하지 않는다
    replay = w["plan"]["subsets"]["replay"][1]
    record = cs.read_json(w["out"] / "tasks" / f"{replay}.json")
    record["result"]["be"]["model_success_bytes"] += 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{replay}.json").write_bytes(cs.canonical(record))
    code, compat = cb.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["fplan"], w["fout"])
    assert code == 1 and compat["mismatched"] == [replay]
    by = {c["task_id"]: c for c in compat["comparisons"]}
    assert [m["field"] for m in by[replay]["mismatches"]] == ["result.be.model_success_bytes"]
    assert not cb.gate_passed(w["out"] / "compat.json", w["plan"])
    with pytest.raises(ValueError, match="관문"):
        cb.run_tasks(w["path"], tmp_path / "fresh", workers=0, task_ids="task-010",
                     compat_path=w["out"] / "compat.json", measure_fn=fake_measure)
    # 참고 기록이 아직 없으면 참고 블록만 incomplete — 관문 상태는 재실행으로만 정한다
    record["result"]["be"]["model_success_bytes"] -= 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{replay}.json").write_bytes(cs.canonical(record))
    ref_tid = w["plan"]["subsets"]["b-be5-reference"][0]
    (w["out"] / "tasks" / f"{ref_tid}.json").unlink()
    code, compat = cb.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["fplan"], w["fout"])
    assert code == 0 and compat["b_be5_reference"]["status"] == "incomplete"
    assert compat["b_be5_reference"]["missing"] == [ref_tid]


def fake_measure(task):
    rl = dict(format=1, task_id=task["task_id"], bins=dict(x=[1, 2]), fragments=dict(sta_id=[1]))
    return fake_result(task, 5000.0 + task["seed"], 1000), rl, dict(episode_wall_s=0.01)


def test_run_gate_guard_resume_and_failures(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="관문"):
        cb.run_tasks(path, out, workers=0, measure_fn=fake_measure)  # 인자 없는 run = 전부 — 관문 PASS 전 거부
    calls = []

    def measure(task):
        calls.append(task["task_id"])
        if task["task_id"] == "task-001" and calls.count("task-001") == 1:
            raise RuntimeError("일부러 실패")
        return fake_measure(task)

    summary = cb.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)  # 재실행 2 + 참고 3
    assert summary["done"] == 4 and summary["failed_this_run"] == ["task-001"]
    summary = cb.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure, retry_failed=True)
    assert summary["done"] == 5 and calls.count("task-001") == 2
    record = cs.read_json(out / "tasks" / "task-002.json")
    assert record["runtime"]["source_sha"] == plan["source_sha"] and (out / record["rl_series"]["path"]).is_file()
    assert cs.read_json(out / "manifest.json")["experiment"] == "cwds_be5"
    assert cs.read_json(out / "status.json")["final"] is True
    # 관문 PASS 보고(이 계획, 재실행 전부 같음)가 있으면 나머지를 돌린다 — 참고 3은 판정에 필요 없다
    cs.atomic_json(out / "compat.json", dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
        dict(task_id=tid, equal=True, new_result_sha=cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"])
        for tid in plan["subsets"]["replay"]]))
    assert cb.gate_passed(out / "compat.json", plan) and cb.gate_passed(out / "compat.json", plan, out)
    assert cb.run_tasks(path, out, workers=0, task_ids="task-005,task-006", measure_fn=measure)["done"] == 2
    tampered = cs.read_json(out / "tasks" / "task-005.json")
    tampered["result"]["primary"]["value_us"] = 1.0
    (out / "tasks" / "task-005.json").write_bytes(cs.canonical(tampered))
    with pytest.raises(ValueError, match="SHA"):
        cb.run_tasks(path, out, workers=0, task_ids="task-005", measure_fn=measure)
    (out / "run.lock").write_text("1")
    with pytest.raises(ValueError, match="잠금"):
        cb.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)


def test_gate_rejects_other_plan_incomplete_and_foreign_folder_reports(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    cb.run_tasks(path, out, workers=0, subset="gate", measure_fn=fake_measure)
    replay = plan["subsets"]["replay"]
    shas = {tid: cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"] for tid in replay}

    def report(**change):
        value = dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
            dict(task_id=tid, equal=True, new_result_sha=shas[tid]) for tid in replay])
        value.update(change)
        target = tmp_path / f"compat-{len(list(tmp_path.glob('compat-*')))}.json"
        cs.atomic_json(target, value)
        return target

    assert cb.gate_passed(report(), plan, out)
    assert not cb.gate_passed(report(plan_sha="0" * 64), plan, out)                   # 다른 계획
    assert not cb.gate_passed(report(status="INCOMPLETE"), plan, out)                 # 기록이 다 없음
    assert not cb.gate_passed(report(comparisons=[dict(task_id=replay[0], equal=True)]), plan, out)  # 일부만
    assert not cb.gate_passed(report(comparisons=[dict(task_id=t, equal=t != replay[1], new_result_sha=shas[t])
                                                  for t in replay]), plan, out)       # 하나가 다름
    foreign = report(comparisons=[dict(task_id=tid, equal=True, new_result_sha="f" * 64) for tid in replay])
    assert cb.gate_passed(foreign, plan, tmp_path / "cpython")  # 관문 기록이 없는 폴더(CPython 교차 확인)는 통과
    assert not cb.gate_passed(foreign, plan, out)                # 이 폴더의 관문 기록과 다른 보고는 거부
    with pytest.raises(ValueError, match="관문"):
        cb.run_tasks(path, out, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure, compat_path=foreign)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_crosscheck_requires_every_subset_task(tmp_path):
    plan, path = make_plan(tmp_path)
    for name in ("a", "b"):
        cb.run_tasks(path, tmp_path / name, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure,
                     require_gate=False)
    code, value = cb.crosscheck(path, tmp_path / "a", tmp_path / "b", tmp_path / "x.json")
    assert code == 0 and len(value["shared"]) == 2 and value["experiment"] == "cwds_be5"
    tid = plan["subsets"]["cpython-crosscheck"][1]
    (tmp_path / "b" / "tasks" / f"{tid}.json").unlink()
    code, value = cb.crosscheck(path, tmp_path / "a", tmp_path / "b")
    assert code == 1 and value["missing"] == [tid] and not value["mismatched"]


def test_statistics_commands_refuse_non_cpython(monkeypatch, tmp_path):
    """compat·crosscheck·summarize·audit는 CPython이 아니면 아무것도 읽거나 쓰기 전에 거부한다(결정 42)."""
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    missing = tmp_path / "nothing.json"
    calls = [lambda: cb.run_compat(missing, tmp_path, missing, tmp_path, missing, tmp_path),
             lambda: cb.crosscheck(missing, tmp_path, tmp_path, missing),
             lambda: cb.summarize(missing, tmp_path, missing, tmp_path, missing, missing, crosscheck_path=missing),
             lambda: cb.audit(missing, tmp_path, missing, tmp_path, missing, missing)]
    for call in calls:
        with pytest.raises(SystemExit, match="CPython"):
            call()
    assert list(tmp_path.iterdir()) == []


def test_load_plan_rejects_foreign_or_changed_plans(tmp_path):
    plan, path = make_plan(tmp_path)
    assert cb.load_plan(path) == plan
    foreign = tmp_path / "followup.json"
    cs.immutable_json(foreign, cf.plan_value("0" * 40, {"x": "0" * 64}))
    with pytest.raises(ValueError, match="cwds_be5"):
        cb.load_plan(foreign)
    changed = copy.deepcopy(plan)
    changed["design"]["be_aifsn"]["alternative"] = 4
    other = tmp_path / "changed.json"
    cs.immutable_json(other, changed)
    with pytest.raises(ValueError, match="설계"):
        cb.load_plan(other)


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


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_crosscheck_skip_record_is_summarized_and_audited(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    skip = _skip_record(tmp_path, w["path"], w["cross"])
    value = cb.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["ef"], crosscheck_path=skip)
    assert value["provenance"]["crosscheck"]["status"] == "SKIPPED"
    assert f"생략(이유: {REASON_SKIP}" in (w["out"] / "summary" / "summary.md").read_text()
    code, report = cb.audit(*audit_args(w))
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    # 요약의 생략 기록에서 이유를 지우면 audit가 잡는다
    path = w["out"] / "summary" / "summary.json"
    s = cs.read_json(path)
    s["provenance"]["crosscheck"]["reason"] = ""
    cs.atomic_json(path, s)
    code, report = cb.audit(*audit_args(w))
    assert code == 1 and any(f["kind"] == "provenance" for f in report["findings"])
