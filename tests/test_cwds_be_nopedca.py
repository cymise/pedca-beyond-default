"""experiments/cwds_be_nopedca.py — 결정 72 P-EDCA 끈 BE AIFSN 3 대 5 정적 대조 러너의 회귀 검사.

1. 작업 목록·묶음(관문 재실행 1 + 본실험 54, 점검 1은 본실험을 앞당김)과 정의(항목·값의 출처)
2. 측정 경로: 선별 measure 원문에서 한 줄만 바뀐 파생 measure, 원래 measure는 P-EDCA 끈 실행을 거부함, 후속 실행기 코드 재사용
3. 적용 기전: 범위 지정 행동이 모든 non-AP STA 멤버십을 끄고 STA·AP에 BE AIFSN을 건다, 다른 파라미터로 새지 않음,
   관문 행동은 멤버십을 건드리지 않음, 실효 파라미터 확인(통과·거부·AP 몫을 뺀 탐침·중간 되돌림 탐침)
4. 짧은 실제 실행 — 관문 재실행 = 선별 measure 정확히(같은 비교기로 P-EDCA 끔은 다름), 작업자 프로세스
5. 실행기(관문 강제·재개), compat → crosscheck → summarize → audit 전 과정(합성 기록), 상호작용 통계, 변조 검출,
   CPython 전용 거부
6. 깨뜨리기 검증(독립 패스, 2026-11-05): 파생 measure의 서명, 창 안 멤버십 되돌림·AP 몫 탐침, 점검 계수가 닫힌 쪽으로 실패,
   seed 짝을 기록의 seed로 맞댐, 감사가 BE5 관문 재실행 비교까지 봄, 실행 수(55 + 2 = 57)
"""
from __future__ import annotations

import copy
import difflib
import inspect
import json
import platform
import subprocess
import sys
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, stdev

import pytest

from experiments import cwds_be5 as cb
from experiments import cwds_be_nopedca as cn
from experiments import cwds_followup as cf
from experiments import cwds_screen as cs

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"
SEEDS = (1, 2, 3)


# ----------------------------------------------------------------------
# 1. 작업 목록·정의
# ----------------------------------------------------------------------
def test_task_counts_groups_and_subsets():
    tasks = cn.enumerate_tasks()
    kinds, groups = {}, {}
    for t in tasks:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    assert len(tasks) == 55 and kinds == {"check": 1, "production": 54} and groups == {"replay": 1, "control": 54}
    assert len({t["task_key"] for t in tasks}) == len({t["task_id"] for t in tasks}) == 55
    production = [t for t in tasks if t["kind"] == "production"]
    # 결정 72: 항목 2 × 조건 9 × seed 1–3 = 54, 각각 한 번
    assert sorted((t["condition"], t["item"], t["seed"]) for t in production) == sorted(
        (c, i, s) for c in cn.CONDITIONS for i in (cn.OFF_BE3, cn.OFF_BE5) for s in SEEDS)
    assert all(t["pedca_off"] is True and t["mode"] == "be_control" for t in production)
    assert {t["item"]: t["be_aifsn"] for t in production} == {"nopedca_be3": 3, "nopedca_be5": 5}
    sub = cn.subsets(tasks)
    assert sub["gate"] == ["task-000", "task-001"] and sub["replay"] == ["task-000"] and sub["sanity"] == ["task-001"]
    assert sub["default"] == [t["task_id"] for t in tasks]
    by_id = {t["task_id"]: t for t in tasks}
    replay = by_id["task-000"]
    assert (replay["kind"], replay["condition"], replay["screen_item"], replay["seed"], replay["item"],
            replay["pedca_off"], replay["be_aifsn"]) == ("check", "16000B-vo12_be12-spread", cs.M4, 1,
                                                         "pedca_on_be3", False, 3)
    sanity = by_id["task-001"]
    assert (sanity["kind"], sanity["condition"], sanity["item"], sanity["seed"]) == (
        "production", "160B-vo12_be12-native", "nopedca_be3", 1)
    cross = [by_id[i] for i in sub["cpython-crosscheck"]]
    assert [(t["condition"], t["item"], t["seed"]) for t in cross] == [
        ("16000B-vo12_be12-spread", "nopedca_be5", 2), ("160B-vo4_be12-native", "nopedca_be3", 3)]
    assert all((t["episode_us"], t["warmup_us"]) == (18_000_000, 1_000_000) for t in tasks)
    assert all((t["be_mode"] == "random") == (t["size"] == 16000) for t in tasks)


def test_item_definitions_and_value_sources():
    # BE AIFSN 5 = AGILE 논문 Table 2(BE5 러너와 같은 상수), 기본 = AGILE OFF 표(VO 2, BE 3)
    assert cn.BE_AIFSN_ALT == 5 == cb.BE_AIFSN_ALT == cs.AGILE_EXPECTED["AGILE-LOW"]["edca_aifsn"]["BE"]
    assert cn.EDCA_DEFAULT_AIFSN == {"VO": 2, "BE": 3} and cn.BE_AIFSN_DEFAULT == 3
    assert cn.ITEM_SPECS == {"nopedca_be3": dict(pedca_off=True, be_aifsn=3),
                             "nopedca_be5": dict(pedca_off=True, be_aifsn=5),
                             "pedca_on_be3": dict(pedca_off=False, be_aifsn=3)}
    assert cn.M4_BE5 == "a2_cw7-7_ds0_p1_q2_be5" and cn.PEDCA_DEFAULT_ITEM == cs.M4
    assert [cn.name_of(x) for x in cn.CELLS] == ["M4", "M4+BE5", "OFF+BE3", "OFF+BE5"]
    assert all(cn.standard_control(x) for x in cn.ITEM_SPECS) and cn.WINDOWS == 17
    plan = cn.plan_value("0" * 40, {"x": "0" * 64})
    assert json.loads(cs.canonical(plan)) == plan  # 계획은 JSON 왕복 뒤에도 같아야 load_plan이 받는다
    bad = dict(cn.enumerate_tasks()[1], be_aifsn=5)
    with pytest.raises(ValueError, match="이 러너의 작업"):
        cn.policy_spec_control(bad)


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.cwds_be_nopedca; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


# ----------------------------------------------------------------------
# 2. 측정 경로
# ----------------------------------------------------------------------
def test_measure_is_screen_source_with_exactly_one_line_changed(monkeypatch):
    original, first = inspect.getsourcelines(cs.measure)
    derived, first2 = cn.derived_measure_source()
    assert first2 == first
    changed = [line for line in difflib.ndiff(original, derived.splitlines(keepends=True)) if line[:2] in ("- ", "+ ")]
    assert changed == ["- " + cn.ACTIVE_CHECK_LINE, "+ " + cn.ACTIVE_CHECK_REPLACEMENT]
    fn = cn._MEASURE_CONTROL
    assert fn.__code__.co_filename == cs.measure.__code__.co_filename
    assert fn.__code__.co_firstlineno == cs.measure.__code__.co_firstlineno
    assert set(cn.REBOUND_MEASURE_NAMES) <= set(cs.measure.__code__.co_names)  # 선별 measure가 실제로 부르는 이름
    g = fn.__globals__
    assert g["_policy_spec"] is cn.policy_spec_control and g["_check_params"] is cn.check_params_control
    assert g["is_standard_item"] is cn.standard_control and g["_expected_active"] is cn.expected_active
    names = set(fn.__code__.co_names)
    assert "_expected_active" in names and names - {"_expected_active"} <= set(cs.measure.__code__.co_names) | {"dict"}
    for name in names & set(vars(cs)):  # 나머지(시나리오 빌더·측정 부품)는 선별 모듈의 것 그대로
        if name not in cn.REBOUND_MEASURE_NAMES:
            assert g[name] is vars(cs)[name], name
    assert cs.measure.__globals__["_policy_spec"] is cs._policy_spec and "_expected_active" not in vars(cs)
    # P-EDCA 켬이면 기대값 = 선별의 원래 식, 끔이면 활성 멤버 0
    for num_vo, num_be in cs.COMPOSITIONS.values():
        on = cn.expected_active(dict(pedca_off=False), num_vo, num_be)
        assert on == dict(num_active_sta=num_vo + num_be, num_active_pedca=num_vo)
        assert cn.expected_active(dict(pedca_off=True), num_vo, num_be) == dict(on, num_active_pedca=0)
    # 선별 measure가 바뀌어 그 줄이 없으면 import(파생) 단계에서 멈춘다
    monkeypatch.setattr(cs, "measure", cs._check_params)
    with pytest.raises(RuntimeError, match="정확히 한 번"):
        cn.derived_measure_source()


def test_runner_functions_reuse_followup_code():
    """실행기·교차 확인은 후속 러너의 코드 객체 그대로이고, 그 코드가 부르는 후속 러너 함수는 전부 이 모듈 것으로 묶였다."""
    for name, rebound in cn.REBOUND_RUNNER.items():
        fn, original = getattr(cn, name), getattr(cf, name)
        assert fn.__code__ is original.__code__, name
        for n in rebound:
            assert fn.__globals__[n] is getattr(cn, n) or fn.__globals__[n] == getattr(cn, n), (name, n)
        used = cb.global_names(original.__code__)
        followup_functions = {n for n in used if isinstance(getattr(cf, n, None), types.FunctionType)
                              and getattr(cf, n).__module__ == cf.__name__}
        assert followup_functions <= set(rebound), (name, followup_functions - set(rebound))
    assert cn.run_tasks.__globals__["EXPERIMENT"] == cn.crosscheck.__globals__["EXPERIMENT"] == "cwds_be_nopedca"
    assert cn.execute_task.__globals__["measure"] is cn.measure
    assert cf.run_tasks.__globals__["load_plan"] is cf.load_plan and cb.run_tasks.__globals__["load_plan"] is cb.load_plan


# ----------------------------------------------------------------------
# 3. 적용 기전
# ----------------------------------------------------------------------
def shrink(task, episode_us=200_000, warmup_us=100_000):
    return dict(task, episode_us=episode_us, warmup_us=warmup_us)


def plan_task(condition, item, seed=1):
    for t in cn.enumerate_tasks():
        if (t["condition"], t["item"], t["seed"]) == (condition, item, seed):
            return t
    raise KeyError((condition, item, seed))


SMOKE = {
    "replay-16k": shrink(cn.enumerate_tasks()[0]),                              # 관문 재실행, M4 16000B VO12·BE12 펼쳐
    "off5-160": shrink(plan_task("160B-vo12_be12-native", cn.OFF_BE5)),
    "off3-16k": shrink(plan_task("16000B-vo4_be12-burst", cn.OFF_BE3)),
}
_CACHE = {}


def smoke(name):
    if name not in _CACHE:
        _CACHE[name] = cn.measure(SMOKE[name])
    return _CACHE[name]


def screen_twin(task, item=cs.M4):
    """선별 러너의 같은 (조건, 항목, seed) 작업을 같은 짧은 시간 축으로."""
    for t in cs.enumerate_tasks():
        if t["kind"] == "production" and (t["condition"], t["item"], t["seed"]) == (task["condition"], item,
                                                                                     task["seed"]):
            return shrink(t, task["episode_us"], task["warmup_us"])
    raise KeyError(task)


def test_control_action_shape():
    from pedca_sim.agent.types import ParamAction

    for be in (3, 5):
        for off in (True, False):
            action = cn.control_action(be, off)
            assert set(action) == {"bss", "sta"} and set(action["bss"]) == {0} and set(action["sta"]) == {cn.AP_ID}
            bss, ap = action["bss"][0], action["sta"][cn.AP_ID]
            assert isinstance(bss, ParamAction) and bss.pedca == {} and ap.pedca == {}  # P-EDCA 필드는 그대로
            assert bss.edca == {"aifsn": {"BE": be}} and ap.edca == {"aifsn": {"BE": be}}  # VO 키 없음 — 부분 갱신
            # 관문(켬)은 멤버십 칸을 비운다(None = 무변경), AP 몫은 언제나 EDCA만
            assert bss.pedca_enabled is (False if off else None) and ap.pedca_enabled is None
            assert bss.edca["aifsn"] is not ap.edca["aifsn"]


def _edca_snapshot(node):
    return {name: dict(getattr(node.edca_params, name)) for name in ("aifsn", "cwmin", "cwmax", "txop_limit",
                                                                     "msdu_lifetime_us")}


def _pedca_snapshot(node):
    from pedca_sim.agent.types import PEDCA_PARAM_KEYS

    return {k: getattr(node.pedca_params, k) for k in PEDCA_PARAM_KEYS + ("dsr_min", "legacy_ds_slot_aifsn")}


def _env(task):
    from pedca_sim.agent.env import PedcaEnv

    scenario = cs.build_scenario(task)
    env = PedcaEnv(scenario.build(task["seed"]), window_us=scenario.window_us, enforce_standard_actions=False)
    env.reset(task["seed"])
    return env


def test_action_turns_off_every_member_and_sets_be_on_stas_and_ap():
    """실제 env: 1 s 행동이 모든 non-AP STA의 P-EDCA 멤버십을 끄고(BE STA·AP는 원래 멤버 아님), 모든 노드(STA는 BSS 범위,
    AP는 STA 범위 `ap_edca`)의 BE AIFSN을 바꾼다. EDCAF 캐시도 같이 바뀌고, 그 밖의 EDCA 필드(VO·VI·BK AIFSN, CW, TXOP,
    수명)와 P-EDCA 여섯 필드·호환 플래그는 그대로다. 관문 행동(켬)은 멤버십을 건드리지 않는다 — `pedca_enabled=True`였다면
    BE STA까지 멤버가 된다(그래서 None을 쓴다)."""
    from pedca_sim.agent.types import ParamAction

    for name in ("off5-160", "off3-16k"):
        task = shrink(SMOKE[name], 400_000, 100_000)
        env = _env(task)
        nodes = list(env.sim.stations)
        ap = [s for s in nodes if s.is_ap]
        assert [s.id for s in ap] == [cn.AP_ID] and ap[0].edca_params is not ap[0].bss.edca
        members = {s.id for s in nodes if s.pedca_enabled}
        num_vo, _ = cs.COMPOSITIONS[task["composition"]]
        assert members and not any(s.is_ap for s in nodes if s.id in members) and {1, num_vo} <= members
        edca0 = {s.id: _edca_snapshot(s) for s in nodes}
        pedca0 = {s.id: _pedca_snapshot(s) for s in nodes}
        for be in (task["be_aifsn"], 5, 3):
            env.step(cn.control_action(be, True))
            assert not any(s.pedca_enabled for s in nodes), name
            for s in nodes:
                now = _edca_snapshot(s)
                assert now["aifsn"] == dict(edca0[s.id]["aifsn"], BE=be), (name, be, s.id)
                assert {k: now[k] for k in now if k != "aifsn"} == {k: edca0[s.id][k] for k in now if k != "aifsn"}
                assert s.edcafs["BE"].aifsn == be and s.edcafs["VI"].aifsn == edca0[s.id]["aifsn"]["VI"]
                assert s.edcafs["VO"].aifsn == edca0[s.id]["aifsn"]["VO"]
                assert _pedca_snapshot(s) == pedca0[s.id]
            assert [e["sta_id"] for e in env._detached_sta_params()] == [cn.AP_ID]
            assert env._observe().num_pedca == 0
        # 관문 행동(켬): 멤버 집합 그대로
        env = _env(task)
        env.step(cn.control_action(3, False))
        assert {s.id for s in env.sim.stations if s.pedca_enabled} == members
        # 대조: 멤버십 칸 True는 BSS의 non-AP STA 전부를 멤버로 만든다(BE STA 포함) — 관문 행동이 None인 이유
        env = _env(task)
        env.step({"bss": {0: ParamAction(pedca_enabled=True)}})
        non_ap = {s.id for s in env.sim.stations if not s.is_ap}
        assert {s.id for s in env.sim.stations if s.pedca_enabled} == non_ap != members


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
    assert check["fixed_fields_checked"] == list(cn.FIXED_EDCA_FIELDS)
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    assert check["warmup"]["num_active_pedca"] == num_vo  # 워밍업은 P-EDCA 켬
    (applied,) = result["applied_actions"]
    edca = {"aifsn": {"BE": task["be_aifsn"]}}
    assert applied["window"] == 1 and applied["action"]["sta"] == {"0": {"edca": edca}}
    if task["pedca_off"]:
        assert applied["action"]["bss"] == {"0": {"edca": edca, "pedca_enabled": False}}
        assert check["window_num_pedca"] == check["window_num_active_pedca"] == check["window_ds_transmitted"] == [0]
        assert check["ds_cts_frames_after_warmup"] == 0 and check["pedca_members_final"] == 0
        assert result["active"] == dict(num_active_sta=num_vo + num_be, num_active_pedca=0)
        assert result["mechanism"]["ds_cts"]["events"] == 0 == result["mechanism"]["ds_cts_transmissions"]
        assert rl["num_active_pedca"] == 0 and sum(rl["bins"]["ds_cts_senders"][1:]) == 0
    else:
        assert applied["action"]["bss"] == {"0": {"edca": edca}}
        assert check["window_num_active_pedca"] == [num_vo] and result["active"]["num_active_pedca"] == num_vo
    if task["size"] == 16000:
        assert result["secondary"]["group_completion_p95_us"] is not None  # 결정 73 필수 보조 지표가 기록에 있다
    assert result["config_summary"]["aifsn"][0]["BE"] == 3 and result["config_summary"]["pedca_enabled"] == [True]
    assert rl["item"] == task["item"] and rl["mode"] == "be_control" and rl["n_bins"] == 2 and timing["episode_wall_s"] > 0


def test_unmodified_screen_measure_rejects_pedca_off():
    """선별 measure 코드를 그대로(줄 바꿈 없이) 이 러너 함수에 묶으면 P-EDCA 끈 실행이 끝 관측 확인에서 멈춘다 — 파생이 필요한 이유."""
    plain = cb._rebind(cs.measure, "plain", _policy_spec=cn.policy_spec_control, _check_params=cn.check_params_control,
                       is_standard_item=cn.standard_control)
    with pytest.raises(ValueError, match="활성 STA 관측 불일치"):
        plain(SMOKE["off5-160"])


def test_replay_path_equals_screen_measure_and_pedca_off_differs():
    """관문 재실행(이 러너 경로, BE 3, 멤버십 그대로) = 선별 measure(M4 ParamAction) 정확히. 같은 비교기로 P-EDCA 끔은 다르다."""
    task = SMOKE["replay-16k"]
    new, new_rl, _ = smoke("replay-16k")
    old, old_rl, _ = cs.measure(screen_twin(task))
    assert new["task"] != old["task"] and new["applied_actions"] != old["applied_actions"]
    rows = cn.compare_replay(new, json.loads(cs.canonical(new_rl)), old, json.loads(cs.canonical(old_rl)))
    assert rows and all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    assert {r["field"].split(".")[0] for r in rows} >= {"result", "task", "rl_series", "expected_difference"}
    assert new["fingerprint"] == old["fingerprint"] and new["final_pedca_params"] == old["final_pedca_params"]
    assert new["secondary"] == old["secondary"]
    tampered = copy.deepcopy(old)
    tampered["secondary"]["group_completion_p95_us"] += 1
    assert [r["field"] for r in cn.compare_replay(new, new_rl, tampered, old_rl) if not r["equal"]] == [
        "result.secondary.group_completion_p95_us"]
    # 160 B 경로(하네스 구간 KPI)도 같은 모양의 관문 작업이면 선별 measure와 정확히 같다(계획 관문은 16000 B 하나)
    gate160 = shrink(plan_task("160B-vo12_be12-native", cn.OFF_BE3)) | dict(item=cn.ON_BE3, pedca_off=False,
                                                                             screen_item=cs.M4)
    new160, new160_rl, _ = cn.measure(gate160)
    old160, old160_rl, _ = cs.measure(screen_twin(gate160))
    rows160 = cn.compare_replay(new160, json.loads(cs.canonical(new160_rl)), old160,
                                json.loads(cs.canonical(old160_rl)))
    assert rows160 and all(r["equal"] for r in rows160), [r for r in rows160 if not r["equal"]][:3]
    # 같은 조건·seed에서 P-EDCA 끔(BE 3) — 궤적이 달라진다(비교기가 실제 차이를 잡는다)
    off_task = shrink(plan_task(task["condition"], cn.OFF_BE3, task["seed"]))
    off, off_rl, _ = cn.measure(off_task)
    bad = [r["field"] for r in cn.compare_replay(dict(off, task=new["task"]), off_rl, old, old_rl) if not r["equal"]]
    assert "result.fingerprint" in bad and any(f.startswith("expected_difference") for f in bad)


def run_episode_control(task):
    from pedca_sim.harness import run_episode

    scenario = cs.build_scenario(task)
    action, policy = cn.policy_spec_control(task)
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    captured = {}
    ep = run_episode(scenario, policy, task["seed"],
                     inspect=lambda env, _p: captured.update(cs._capture(env, num_vo)))
    return scenario, ep, captured, action


class _FakeFrame:
    def __init__(self, kind, start, via_pedca):
        self.kind, self.start_time, self.via_pedca = kind, start, via_pedca


def test_check_params_rejects_wrong_effective_values():
    task = SMOKE["off5-160"]
    scenario, ep, captured, action = run_episode_control(task)
    ok = cn.check_params_control(task, scenario, ep, captured, action)
    assert ok["windows_checked"] == 1 and ok["ap_edca_aifsn"] == {"VO": 2, "BE": 5} and ok["pedca_off"] is True

    def broken(mutate, match=None):
        e, c = copy.deepcopy(ep), copy.deepcopy(captured)
        mutate(e, c)
        with pytest.raises(ValueError, match=match):
            cn.check_params_control(task, scenario, e, c, action)

    measured = [i for i, d in enumerate(ep.decisions) if d["decided"]]

    def set_info(path, value):
        def mutate(e, _c):
            target = e.decisions[measured[0]]["info"]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
        return mutate

    broken(set_info(("aifsn", "BE"), 3), "BSS EDCA AIFSN")               # BSS BE가 바뀌지 않음
    broken(set_info(("aifsn", "VO"), 4), "BSS EDCA AIFSN")               # VO로 샘
    broken(set_info(("bss_params", 0, "aifsn", "VI"), 3), "BSS EDCA AIFSN")  # VI로 샘(BSS 뷰)
    broken(set_info(("bss_params", 0, "cwmin", "BE"), 31), "cwmin")      # CW로 샘
    broken(set_info(("bss_params", 0, "txop_limit", "VO"), 12_345), "txop")  # TXOP로 샘
    broken(set_info(("bss_params", 0, "pedca", "cwds"), 2), "P-EDCA")    # P-EDCA 필드로 샘
    broken(set_info(("pedca_aifsn",), 3), "P-EDCA")
    broken(set_info(("sta_params",), []), "AP EDCA AIFSN")               # AP 뷰가 기록에 없음

    def ap_field(key, ac, value):
        def mutate(e, _c):
            for entry in e.decisions[measured[0]]["info"]["sta_params"]:
                entry["edca"][key][ac] = value
        return mutate
    broken(ap_field("aifsn", "BE", 3), "AP EDCA AIFSN")                  # AP BE가 바뀌지 않음
    broken(ap_field("aifsn", "BK", 2), "AP EDCA AIFSN")                  # AP BK로 샘
    broken(ap_field("cwmax", "BE", 1023), "AP EDCA cwmax")               # AP CW로 샘

    def extra_sta(e, _c):
        e.decisions[measured[0]]["info"]["sta_params"].append(dict(sta_id=3, bss_id=0, edca={}))
    broken(extra_sta, "자기 뷰")

    def window_member(e, _c):  # 창 끝 관측에 멤버 하나가 남음(멤버십이 꺼지지 않은 창)
        e.final_obs["num_pedca"] = 1
    broken(window_member, "창 1: P-EDCA 멤버")

    def window_ds(e, _c):
        e.decisions[measured[0]]["window_kpi"]["ds_transmitted"] = 2
    broken(window_ds, "DS-CTS 송신")

    def trace_ds(_e, c):  # 1 s 뒤(여기서는 워밍업 100 ms 뒤) DS-CTS 프레임 하나
        c["trace"].frames.append(_FakeFrame("ds_cts", 150_000, False))
    broken(trace_ds, "DS-CTS 프레임")

    def not_applied(e, _c):
        e.decisions[measured[0]]["applied"] = False
    broken(not_applied, "단 한 번")

    def warmup_agile(e, _c):
        e.config_summary["aifsn"][0]["BE"] = 5                          # 워밍업이 기본값이 아님
    broken(warmup_agile, "설정 단계")

    def warmup_off(e, _c):  # 워밍업에 이미 멤버가 없음(설정 단계 경로)
        e.decisions[measured[0]]["obs"]["num_active_pedca"] = 0
    broken(warmup_off, "워밍업 끝")

    def ap_final(_e, c):
        next(s for s in c["stations"] if s["is_ap"])["edca_aifsn"]["BE"] = 3
    broken(ap_final, "최종 EDCA AIFSN")

    def member_final(_e, c):
        next(s for s in c["stations"] if not s["is_ap"])["pedca_member"] = True
    broken(member_final, "끝에 멤버")

    def ap_member(_e, c):
        next(s for s in c["stations"] if s["is_ap"])["pedca_member"] = True
    broken(ap_member, "AP가 P-EDCA 멤버")

    def flag_on(_e, c):
        for s in c["stations"]:
            s["legacy_ds_slot_aifsn"] = True
    broken(flag_on, "호환 플래그")
    with pytest.raises(ValueError, match="계획한 행동"):  # 계획과 다른 행동(멤버십 칸 없음)
        cn.check_params_control(task, scenario, ep, captured, cn.control_action(5, False))
    # P-EDCA 경로 프레임의 꼬리는 실패가 아니라 수·마지막 시각으로 보고한다
    c2 = copy.deepcopy(captured)
    c2["trace"].frames.append(_FakeFrame("data", 120_000, True))
    reported = cn.check_params_control(task, scenario, ep, c2, action)
    assert (reported["pedca_path_frames_after_warmup"], reported["last_pedca_path_frame_start_us"]) == (1, 120_000)


def test_probe_check_catches_broken_parts(monkeypatch):
    """탐침: 행동에서 AP 몫을 빼거나(AP BE가 3에 남음) 다른 STA에 주거나, 멤버십 칸을 빼거나 STA 하나에만 주거나, BSS EDCA를 빼면
    측정이 실행을 거부한다. 관문 재실행(BE 3)에서는 AP 몫을 빼도 AP 값이 정의(BE 3)와 같으므로 통과하는 것이 맞다."""
    from pedca_sim.agent.types import ParamAction

    original = cn.control_action

    def variant(change):
        def build(be, off):
            action = original(be, off)
            change(action, be, off)
            return action
        return build

    task = SMOKE["off5-160"]
    probes = [
        (lambda a, be, off: a.pop("sta"), "AP EDCA AIFSN"),
        (lambda a, be, off: a.__setitem__("sta", {1: a["sta"][cn.AP_ID]}), "자기 뷰"),
        (lambda a, be, off: a["bss"].__setitem__(0, ParamAction(edca={"aifsn": {"BE": be}})), "P-EDCA 멤버"),
        (lambda a, be, off: a.update(bss={0: ParamAction(edca={"aifsn": {"BE": be}})},
                                     sta={cn.AP_ID: a["sta"][cn.AP_ID], 1: ParamAction(pedca_enabled=False)}),
         "자기 뷰|P-EDCA 멤버"),
        (lambda a, be, off: a["bss"].__setitem__(0, ParamAction(pedca_enabled=False)), "BSS EDCA AIFSN"),
    ]
    for change, match in probes:
        monkeypatch.setattr(cn, "control_action", variant(change))
        with pytest.raises(ValueError, match=match):
            cn.measure(task)
    monkeypatch.setattr(cn, "control_action", variant(lambda a, be, off: a.pop("sta")))
    gate = shrink(plan_task("160B-vo12_be12-native", cn.OFF_BE3)) | dict(
        item=cn.ON_BE3, pedca_off=False)  # 관문 모양(멤버십 그대로, BE 3)을 160 B로
    result, _rl, _t = cn.measure(gate)
    assert result["params_check"]["ap_edca_aifsn"] == {"VO": 2, "BE": 3}


def test_probe_mid_run_membership_revert_is_caught_by_the_window_check(monkeypatch):
    """깨뜨리기 탐침: 행동 없이 시뮬레이터 안에서 STA 1의 멤버십을 측정 구간 가운데 한 창만 켰다가 다음 창에 끄면, 끝 시점 확인
    (최종 멤버 0)은 통과하지만 창마다 확인이 그 창을 잡는다."""
    from pedca_sim.agent.env import PedcaEnv

    original = PedcaEnv.step
    calls = []

    def step(self, action):
        calls.append(1)
        sta = next(s for s in self.sim.stations if s.id == 1)
        if len(calls) in (3, 4):  # 3번째 결정 직전 = 창 3 시작에 켜고, 창 4 시작에 다시 끔
            self.sim._set_pedca_membership(sta, len(calls) == 3)
        return original(self, action)

    monkeypatch.setattr(PedcaEnv, "step", step)
    task = shrink(SMOKE["off5-160"], 600_000, 100_000)
    scenario, ep, captured, action = run_episode_control(task)
    assert len(calls) == 5 and not any(s["pedca_member"] for s in captured["stations"])
    post = cn._post_window_observations(ep)
    assert {w: post[w]["num_pedca"] for w in post} == {1: 0, 2: 0, 3: 1, 4: 0, 5: 0}
    with pytest.raises(ValueError, match="창 3: P-EDCA 멤버"):
        cn.check_params_control(task, scenario, ep, captured, action)


def test_worker_process_path_runs_derived_measure(tmp_path):
    """spawn 작업자에서도 파생 measure·다시 묶은 execute_task가 같은 결과를 낸다(모듈 import 시 파생)."""
    task = SMOKE["off5-160"]
    sources = cn.source_hashes()
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info = pool.submit(cn._worker, (task, "p" * 64, sources, str(tmp_path), None)).result()
    assert runtime["nice"] >= 10 and runtime["source_sha"] == sources
    assert runtime["python_implementation"] == platform.python_implementation()
    assert result == smoke("off5-160")[0]
    assert cs.read_gzip_json(tmp_path / rl_info["path"]) == json.loads(cs.canonical(smoke("off5-160")[1]))


# ----------------------------------------------------------------------
# 5. 실행기·전 과정(합성 기록)
# ----------------------------------------------------------------------
M4_COMBO = dict(aifsn=2, cwmin=7, cwmax=7, cwds=0, psrc_threshold=1, qsrc_threshold=2)


def make_plan(tmp_path):
    plan = cn.plan_value("0" * 40, cn.source_hashes())
    path = tmp_path / "plan.json"
    cs.immutable_json(path, plan)
    return plan, path


def has_be(c):
    return cs.COMPOSITIONS[c.split("-")[1]][1] > 0


def fake_rl(task, n_bins=180, pedca_after=0):
    zeros = [0] * n_bins
    bins = {k: list(zeros) for k in ("ds_cts_senders", "vo_txop_success_pedca", "vo_txop_failure_pedca")}
    bins["ds_cts_senders"][3] = 5  # 워밍업 칸의 DS-CTS는 점검에 들지 않는다
    bins["vo_txop_success_pedca"][12] = pedca_after
    return dict(format=1, task_id=task["task_id"], task_key=task["task_key"], item=task["item"], mode=task["mode"],
                bins=bins, fragments=dict(sta_id=[task["seed"]]))


def fake_result(task, primary, be_bytes, *, kind="mine", ds_events=0, group=None, fingerprint=None, pedca_frames=0):
    """합성 기록. kind: `screen`(선별 M4 모양, 1 s ParamAction) · `be5`(BE5 러너 모양) · `mine`(이 러너 모양)."""
    fp = fingerprint or cs.sha(cs.canonical(dict(k=task["task_key"])))
    params = dict(mode="param", expected=M4_COMBO, windows_checked=17)
    actions = [dict(window=1, action={"kind": "param", "pedca": dict(M4_COMBO)})]
    pedca_txops = 5
    if kind == "be5":
        edca = {"aifsn": {"BE": 5}}
        actions = [dict(window=1, action={"kind": "scoped", "bss": {"0": {"pedca": dict(M4_COMBO), "edca": edca}},
                                          "sta": {"0": {"edca": edca}}})]
        params = dict(mode="be_param", base_item=cs.M4, be_aifsn=5, windows_checked=17)
    elif kind == "mine":
        off, be = task["pedca_off"], task["be_aifsn"]
        edca = {"aifsn": {"BE": be}}
        bss = dict(edca=edca, **({"pedca_enabled": False} if off else {}))
        actions = [dict(window=1, action={"kind": "scoped", "bss": {"0": bss}, "sta": {"0": {"edca": edca}}})]
        aifsn = {"VO": 2, "BE": be}
        zero = [0] * 17
        params = dict(mode="be_control", item=task["item"], pedca_off=off, be_aifsn=be, windows_checked=17,
                      sta_edca_aifsn=aifsn, ap_edca_aifsn=aifsn, sta_pedca_aifsn=2, legacy_ds_slot_aifsn=False,
                      window_num_pedca=zero if off else [12] * 17, window_num_active_pedca=zero if off else [12] * 17,
                      window_ds_transmitted=zero if off else [9] * 17, ds_cts_frames_after_warmup=0 if off else 30,
                      pedca_path_frames_after_warmup=pedca_frames,
                      last_pedca_path_frame_start_us=1_000_400 if pedca_frames else None,
                      pedca_members_final=0 if off else 12)
        pedca_txops = 0 if off else 5
    ds = dict(window_us=[1, 2], events=ds_events, received_events=ds_events, collided_events=0,
              ds_cts_frames=ds_events, senders_per_event={}, events_with_ap_overlap=0, events_flag_overlapped=0,
              collided_events_by_partner_class={}, partner_frames_by_class={})
    kpi = dict(rejections=0, actions_applied=1, decisions=17, vo_mean_us=1.0 + primary / 1e9)
    num_vo, num_be = cs.COMPOSITIONS[task["composition"]]
    off = kind == "mine" and task["pedca_off"]
    return dict(
        format=1, task=task, condition=task["condition"], item=task["item"], mode=task["mode"], standard=True,
        scenario="s", policy=task["item"], seed=task["seed"], episode_us=task["episode_us"], window_us=1_000_000,
        num_windows=18, phase_label="p", fingerprint=fp, primary=dict(metric="x", value_us=primary),
        secondary=dict(group_completion_p95_us=group, harness_worst_vo_p95_us=primary),
        be=dict(txops_total=10 + task["seed"], txops_sta=8, txops_ap=2 + task["seed"], rts_events_sta=8,
                rts_events_ap=2 + task["seed"], model_success_bytes=be_bytes, data_attempt_airtime_us=5),
        mechanism=dict(ds_cts=ds, ds_cts_transmissions=ds_events, pedca_txop_successes=pedca_txops,
                       pedca_txop_failures=0),
        kpi=kpi, phase_kpi=dict(kpi, worst_vo_p95_us=primary, be_txops=10, ds_transmitted=ds_events),
        event_summary=dict(x=1), measurement=None, input_sha256=None, epoch_payload_sha256=None,
        final_pedca_params={"1": dict(M4_COMBO)}, params_check=params, applied_actions=actions,
        active=dict(num_active_sta=num_vo + num_be, num_active_pedca=0 if off else num_vo),
        trace=dict(digest_sha256=fp), config_summary=dict(x=1),
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                    trace_complete=True))


def write_record(out, task, plan, result, impl="PyPy", rl=None):
    rl = rl if rl is not None else fake_rl(task)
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


def cell_value(cell, c, s):
    """네 칸의 합성 값 (p95, BE 바이트). 상호작용(seed마다) = (−1500 − 3s²) − (−800 − 5s) = −700 − 3s² + 5s."""
    ci = cn.CONDITIONS.index(c)
    p_on, b_on = 9000.0 + 100.0 * ci + 7 * s, (1_000_000 + 1000 * s) if has_be(c) else 0
    p_off, b_off = 12000.0 + 50.0 * ci + 11 * s, (1_100_000 + 900 * s) if has_be(c) else 0
    if cell == cs.M4:
        return p_on, b_on
    if cell == cn.M4_BE5:
        return (p_on - 1500.0 - 3 * s * s, b_on - 20_000 * s) if has_be(c) else (p_on, b_on)
    if cell == cn.OFF_BE3:
        return p_off, b_off
    return (p_off - 800.0 - 5 * s, b_off - 15_000 * s) if has_be(c) else (p_off, b_off)


def group_value(cell, c, s):
    return cell_value(cell, c, s)[0] + 5000.0 if c.startswith("16000B-") else None


def off_fingerprint(c, s, item):
    """BE 없는 조건에서는 OFF+BE3·OFF+BE5 지문이 같다(합성 — 실제로 BE STA가 없으면 궤적이 같다)."""
    return cs.sha(f"off|{c}|{s}|{item if has_be(c) else '-'}".encode())


def build_world(tmp_path):
    """합성 선별(계획·M4 기록·summary45) + BE5(계획·M4+BE5 기록·관문 compat PASS) + 이 러너의 계획·기록·CPython 폴더."""
    screen_dir = tmp_path / "screen"
    splan = cs.plan_value("1" * 40, cs.source_hashes())
    cs.immutable_json(screen_dir / "plan.json", splan)
    sindex = {(t["condition"], t["item"], t["seed"]): t for t in splan["tasks"]
              if t["kind"] in ("production", "supplement")}
    table, screen_results = {}, {}
    for c in cn.CONDITIONS:
        values = [cell_value(cs.M4, c, s) for s in SEEDS]
        table[c] = {cs.M4: dict(primary=[v[0] for v in values], be_bytes=[v[1] for v in values], be_txops=[1, 2, 3])}
        for s in SEEDS:
            t = sindex[(c, cs.M4, s)]
            p, b = cell_value(cs.M4, c, s)
            result = fake_result(t, p, b, kind="screen", ds_events=10, group=group_value(cs.M4, c, s))
            rl = fake_rl(t)
            write_record(screen_dir / "main", t, splan, result, rl=rl)
            screen_results[(c, s)] = (t, result, rl)
    s45 = dict(format=1, plan_sha=cs.plan_sha(splan), table=table,
               rule45=dict(final_menu_best={c: dict(item=cs.M4, mean=1.0) for c in cn.CONDITIONS},
                           baseline={c: dict(item=cs.M4, mean=1.0) for c in cn.CONDITIONS}))
    s45_path = screen_dir / "main" / "summary45" / "summary.json"
    cs.atomic_json(s45_path, s45)
    # BE5 러너: 계획 + M4+BE5 기록 + 관문 compat PASS
    bdir = tmp_path / "be5"
    bplan = cb.plan_value("3" * 40, cb.source_hashes())
    cs.immutable_json(bdir / "plan.json", bplan)
    for t in bplan["tasks"]:
        if t["kind"] == "production" and t["item"] == cn.M4_BE5:
            p, b = cell_value(cn.M4_BE5, t["condition"], t["seed"])
            write_record(bdir / "main", t, bplan, fake_result(t, p, b, kind="be5", ds_events=8,
                                                              group=group_value(cn.M4_BE5, t["condition"], t["seed"])))
    cs.atomic_json(bdir / "main" / "compat.json", dict(
        status="PASS", plan_sha=cs.plan_sha(bplan),
        comparisons=[dict(task_id=tid, equal=True, new_result_sha="f" * 64) for tid in bplan["subsets"]["replay"]]))
    # 이 러너
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    for t in plan["tasks"]:
        if t["group"] == "replay":
            st, sres, srl = screen_results[(t["condition"], t["seed"])]
            mine = fake_result(t, 1.0, 1)
            result = dict(copy.deepcopy(sres), task=t, item=t["item"], mode=t["mode"], policy=t["item"],
                          applied_actions=mine["applied_actions"], params_check=mine["params_check"])
            write_record(out, t, plan, result, rl=dict(srl, task_id=t["task_id"], task_key=t["task_key"],
                                                       item=t["item"], mode=t["mode"]))
        else:
            p, b = cell_value(t["item"], t["condition"], t["seed"])
            frames = 3 if (t["condition"], t["item"], t["seed"]) == ("16000B-vo4_be12-burst", cn.OFF_BE5, 2) else 0
            write_record(out, t, plan, fake_result(t, p, b, group=group_value(t["item"], t["condition"], t["seed"]),
                                                   fingerprint=off_fingerprint(t["condition"], t["seed"], t["item"]),
                                                   pedca_frames=frames))
    for tid in plan["subsets"]["cpython-crosscheck"]:
        record = cs.read_json(out / "tasks" / f"{tid}.json")
        rl = cs.read_gzip_json(out / record["rl_series"]["path"])
        write_record(tmp_path / "cpython", record["task"], plan, record["result"], impl="CPython", rl=rl)
    return dict(plan=plan, path=path, out=out, screen_plan=screen_dir / "plan.json", screen_out=screen_dir / "main",
                s45=s45_path, bplan=bdir / "plan.json", bout=bdir / "main", cross=tmp_path / "cross.json",
                cpython=tmp_path / "cpython")


def full_pipeline(w):
    code, compat = cn.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert (code, compat["status"], compat["compared"], compat["sanity_checked"]) == (0, "PASS", 1, 1), \
        compat["mismatched"] or compat["sanity_failed"] or compat["errors"]
    code, cross = cn.crosscheck(w["path"], w["out"], w["cpython"], w["cross"])
    assert code == 0 and cross["shared"] == w["plan"]["subsets"]["cpython-crosscheck"]
    return cn.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["bplan"], w["bout"],
                        crosscheck_path=w["cross"])


def audit_args(w):
    return (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["bplan"], w["bout"])


def t_ci(xs):
    m = mean(xs)
    h = cs.T95_DF2 * stdev(xs) / len(xs) ** 0.5
    return m, m - h, m + h


@pytest.mark.skipif(not CPYTHON, reason="compat·crosscheck·summarize·audit는 CPython 전용")
def test_end_to_end_summary_interaction_and_audit(tmp_path):
    w = build_world(tmp_path)
    value = full_pipeline(w)
    rows = value["rows"]
    assert len(rows) == 27 and {r["part"] for r in rows} == set(cn.PARTS)
    by = {(r["part"], r["condition"]): r for r in rows}
    c = "16000B-vo12_be12-spread"
    off, on, inter = by[(cn.PART_OFF, c)], by[(cn.PART_ON, c)], by[(cn.PART_INTERACTION, c)]
    # 상호작용 = seed마다 Δ_on − Δ_off의 평균·CI95(t df 2) — 손으로 계산한 값과 같다
    d_on = [-1500.0 - 3 * s * s for s in SEEDS]
    d_off = [-800.0 - 5 * s for s in SEEDS]
    want = t_ci([a - b for a, b in zip(d_on, d_off)])
    assert inter["delta"]["values"] == [-698.0, -702.0, -712.0]
    assert inter["delta"]["mean"] == pytest.approx(want[0]) and inter["delta"]["ci95"] == pytest.approx(list(want[1:]))
    assert inter["item_estimate"]["values"] == d_on and inter["reference_estimate"]["values"] == d_off
    assert on["delta"]["values"] == d_on and off["delta"]["values"] == d_off
    assert inter["be_delta"]["values"] == [-20_000 * s + 15_000 * s for s in SEEDS]
    assert inter["group_delta"]["values"] == inter["delta"]["values"]  # 합성 묶음 완료 = p95 + 5 ms
    assert off["gain_pct"] == pytest.approx((mean(cell_value(cn.OFF_BE3, c, s)[0] for s in SEEDS)
                                             - mean(cell_value(cn.OFF_BE5, c, s)[0] for s in SEEDS))
                                            / mean(cell_value(cn.OFF_BE3, c, s)[0] for s in SEEDS) * 100)
    assert off["be_ratio"] == pytest.approx(mean(cell_value(cn.OFF_BE5, c, s)[1] for s in SEEDS)
                                            / mean(cell_value(cn.OFF_BE3, c, s)[1] for s in SEEDS))
    assert off["group_delta"]["values"] == off["delta"]["values"] and on["group_gain_pct"] is not None
    assert (off["item_name"], off["reference_name"], on["item_name"], on["reference_name"]) == (
        "OFF+BE5", "OFF+BE3", "M4+BE5", "M4")
    # 160 B는 묶음 완료 칸이 없고, BE 없는 조건은 BE 칸이 없으며 지문 동일성을 싣는다
    c160 = "160B-vo12_be0-native"
    assert by[(cn.PART_OFF, c160)]["group_delta"] is None and value["conditions"][c160]["group_cells"] is None
    assert by[(cn.PART_OFF, c160)]["be_ratio"] is None and by[(cn.PART_INTERACTION, c160)]["be_delta"] is None
    assert by[(cn.PART_INTERACTION, c160)]["delta"]["mean"] == 0.0
    assert value["conditions"][c160]["off_be_identity"] == [True, True, True]
    assert value["conditions"][c]["off_be_identity"] is None
    assert set(value["conditions"][c]["cells"]) == set(cn.CELLS)
    checks = value["pedca_off_checks"]
    assert (checks["runs"], checks["ds_cts_frames_after_warmup_total"], checks["window_num_pedca_max"],
            checks["pedca_path_frames_after_warmup_total"], checks["runs_with_pedca_path_frames_after_warmup"],
            checks["last_pedca_path_frame_start_us_max"]) == (54, 0, 0, 3, 1, 1_000_400)
    assert value["gate"]["sanity"][0]["ok"] is True and value["gate"]["replay"][0]["equal"] is True
    assert value["provenance"]["simulator_sources"]["screen"]["equal"] is True
    assert len(value["screen_records"]) == len(value["be5_records"]) == 27
    summary_dir = w["out"] / "summary"
    md = (summary_dir / "summary.md").read_text()
    assert "결정 72" in md and "OFF+BE5" in md and "상호작용" in md and "묶음 완료" in md and "BE TXOP 시도" in md
    for word in ("때문", "원인", "효과", "기여"):
        assert word not in md  # 인과 표현 없음
    assert (summary_dir / "items.csv").read_text().count("\n") == len(rows) + 1
    code, report = cn.audit(*audit_args(w))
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
        cn.write_summary_set(summary_path.parent, s)
        code, report = cn.audit(*args)
        cn.write_summary_set(summary_path.parent, pristine)
        return code, {f["kind"] for f in report["findings"]}

    assert cn.audit(*args)[0] == 0
    idx = {(r["part"], r["condition"]): i for i, r in enumerate(pristine["rows"])}
    c = "16000B-vo4_be12-spread"
    # 수치·표시를 바꾸고 CSV·MD까지 한 벌로 다시 써도 재계산이 잡는다
    i_int, i_on, i_off = idx[(cn.PART_INTERACTION, c)], idx[(cn.PART_ON, c)], idx[(cn.PART_OFF, c)]
    assert tampered(lambda s: s["rows"][i_int]["delta"].__setitem__("mean", -1.0)) == (1, {"row"})
    assert tampered(lambda s: s["rows"][i_int]["group_delta"]["ci95"].__setitem__(0, -9e9)) == (1, {"row"})
    assert tampered(lambda s: s["rows"][i_on].__setitem__("be_ratio", 0.5)) == (1, {"row"})
    assert tampered(lambda s: s["rows"][i_off].__setitem__("item_name", "OFF+BE3")) == (1, {"row"})
    assert tampered(lambda s: s["rows"][i_off].__setitem__("group_gain_pct", 1.0)) == (1, {"row"})

    def duplicate(s):
        bogus = copy.deepcopy(s["rows"][i_int])
        bogus["delta"]["mean"] += 777.0
        s["rows"].insert(0, bogus)
    assert tampered(duplicate) == (1, {"rows"})
    assert tampered(lambda s: s["conditions"][c]["cells"][cn.OFF_BE5].__setitem__("mean", 1.0)) == (1, {"estimate"})
    assert tampered(lambda s: s["conditions"][c]["values"][cs.M4]["be_bytes"].__setitem__(0, 7)) == (1, {"values"})
    assert tampered(lambda s: s["conditions"]["160B-vo12_be0-native"].__setitem__("off_be_identity", [False] * 3)) \
        == (1, {"values"})
    assert tampered(lambda s: s["pedca_off_checks"].__setitem__("ds_cts_frames_after_warmup_total", 0) or
                    s["pedca_off_checks"].__setitem__("runs_with_pedca_path_frames_after_warmup", 0)) == (1, {"checks"})
    assert tampered(lambda s: s["provenance"]["simulator_sources"]["be5"].__setitem__("equal", False)) == \
        (1, {"provenance"})
    assert tampered(lambda s: s["provenance"]["crosscheck"].__setitem__("status", "FAIL")) == (1, {"provenance"})
    # 요약이 적은 BE5 compat 경로·SHA를 다른 파일로 바꿔도 감사는 인자(기본 BE5 폴더)의 파일로 맞댄다
    other = tmp_path / "other_be5_compat.json"
    other.write_bytes((w["bout"] / "compat.json").read_bytes() + b"\n")
    assert tampered(lambda s: s["provenance"].update(be5_compat=str(other),
                                                     be5_compat_sha256=cs.file_sha(other))) == (1, {"provenance"})
    assert tampered(lambda s: s["gate"]["sanity"][0]["counts"].__setitem__("ds_cts_events", 3) or
                    s["gate"]["sanity"][0].__setitem__("ok", False)) == (1, {"gate"})
    assert tampered(lambda s: s["gate"]["replay"][0].__setitem__("fingerprint_equal", False)) == (1, {"gate"})
    assert tampered(lambda s: s["design"]["names"].__setitem__("nopedca_be5", "X")) == (1, {"summary"})
    assert tampered(lambda s: s["interpreter"].__setitem__("python_implementation", "PyPy")) == (1, {"summary"})
    # CSV만 바뀜(한 벌이 아님)
    csv_path = summary_path.parent / "items.csv"
    csv_path.write_text(csv_path.read_text().replace("OFF+BE5", "OFF+BE3", 1))
    code, report = cn.audit(*args)
    assert code == 1 and {f["kind"] for f in report["findings"]} == {"companion"}
    cn.write_summary_set(summary_path.parent, pristine)
    # 원자료 기록 하나(SHA까지 맞춘 변조) — 요약이 가리키는 SHA와 재계산 둘 다 어긋난다
    tid = next(t["task_id"] for t in w["plan"]["tasks"] if t["condition"] == c and t["item"] == cn.OFF_BE5
               and t["seed"] == 2)
    path = w["out"] / "tasks" / f"{tid}.json"
    record = cs.read_json(path)
    original = copy.deepcopy(record)
    record["result"]["primary"]["value_us"] += 500.0
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    path.write_bytes(cs.canonical(record))
    code, report = cn.audit(*args)
    assert code == 1 and {"summary", "row", "values", "estimate"} <= {f["kind"] for f in report["findings"]}
    # P-EDCA 끔 확인 요약에 창 하나의 멤버가 남은 기록(실행이 그것을 통과시켰다면)은 감사가 잡는다
    record = copy.deepcopy(original)
    record["result"]["params_check"]["window_num_pedca"][5] = 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    path.write_bytes(cs.canonical(record))
    code, report = cn.audit(*args)
    assert code == 1 and "params" in {f["kind"] for f in report["findings"]}
    path.write_bytes(cs.canonical(original))
    # BE5 쪽 기록 하나를 바꾸면(SHA 맞춤) 요약이 가리키는 BE5 기록·재계산이 어긋난다
    bplan = cs.read_json(w["bplan"])
    btid = next(t["task_id"] for t in bplan["tasks"] if t["kind"] == "production" and t["item"] == cn.M4_BE5
                and t["condition"] == c and t["seed"] == 1)
    bpath = w["bout"] / "tasks" / f"{btid}.json"
    brec = cs.read_json(bpath)
    brec["result"]["primary"]["value_us"] -= 250.0
    brec["result_sha"] = cs.sha(cs.canonical(brec["result"]))
    bpath.write_bytes(cs.canonical(brec))
    code, report = cn.audit(*args)
    assert code == 1 and {"summary", "row"} <= {f["kind"] for f in report["findings"]}


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_summarize_guards(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    base = (w["path"], w["out"], w["screen_plan"], w["screen_out"])
    be5 = (w["bplan"], w["bout"])
    run = dict(crosscheck_path=w["cross"])
    # summary45 표가 선별 M4 기록과 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["table"]["160B-vo4_be12-native"][cs.M4]["primary"][0] += 1.0
    bad45 = tmp_path / "bad45.json"
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="summary45"):
        cn.summarize(*base, bad45, *be5, **run)
    # BE5 관문 compat가 PASS가 아니면 멈춘다
    bad_be5 = tmp_path / "be5_compat.json"
    compat = cs.read_json(w["bout"] / "compat.json")
    cs.atomic_json(bad_be5, dict(compat, status="FAIL"))
    with pytest.raises(ValueError, match="BE5"):
        cn.summarize(*base, w["s45"], *be5, be5_compat_path=bad_be5, **run)
    # 교차 확인이 묶음 일부만 비교했으면 멈춘다
    cross = cs.read_json(w["cross"])
    cross["shared"] = cross["shared"][:1]
    bad_cross = tmp_path / "bad_cross.json"
    cs.atomic_json(bad_cross, cross)
    with pytest.raises(ValueError, match="교차 확인"):
        cn.summarize(*base, w["s45"], *be5, crosscheck_path=bad_cross)
    # compat의 점검이 통과가 아니면 멈춘다
    compat = cs.read_json(w["out"] / "compat.json")
    compat["sanity"][0]["ok"] = False
    bad_compat = tmp_path / "bad_compat.json"
    cs.atomic_json(bad_compat, compat)
    with pytest.raises(ValueError, match="점검"):
        cn.summarize(*base, w["s45"], *be5, compat_path=bad_compat, **run)
    # compat 뒤 점검 기록이 바뀌면 멈춘다
    tid = w["plan"]["subsets"]["sanity"][0]
    record = cs.read_json(w["out"] / "tasks" / f"{tid}.json")
    record["result"]["kpi"]["decisions"] = 99
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="compat"):
        cn.summarize(*base, w["s45"], *be5, **run)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_compat_replay_and_sanity_gate(tmp_path):
    w = build_world(tmp_path)
    code, compat = cn.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert code == 0 and compat["comparisons"][0]["screen_item"] == cs.M4
    assert compat["sanity"][0]["ok"] and set(compat["sanity"][0]["counts"]) >= {
        "ds_cts_events", "rl_ds_cts_senders_after_warmup", "rl_pedca_txop_completions_after_warmup"}
    assert cn.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])
    # 재실행 기록 하나가 선별과 다르면 FAIL, 관문 밖 작업을 배정하지 않는다
    replay = w["plan"]["subsets"]["replay"][0]
    rpath = w["out"] / "tasks" / f"{replay}.json"
    pristine = rpath.read_bytes()
    record = cs.read_json(rpath)
    record["result"]["secondary"]["group_completion_p95_us"] += 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    rpath.write_bytes(cs.canonical(record))
    code, compat = cn.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert code == 1 and compat["mismatched"] == [replay]
    assert [m["field"] for m in compat["comparisons"][0]["mismatches"]] == ["result.secondary.group_completion_p95_us"]
    assert not cn.gate_passed(w["out"] / "compat.json", w["plan"])
    with pytest.raises(ValueError, match="관문"):
        cn.run_tasks(w["path"], tmp_path / "fresh", workers=0, task_ids="task-010",
                     compat_path=w["out"] / "compat.json", measure_fn=fake_measure)
    rpath.write_bytes(pristine)
    # 점검 기록에 1 s 뒤 P-EDCA 활동이 있으면(RL 칸의 P-EDCA TXOP 완료) FAIL
    sanity = w["plan"]["subsets"]["sanity"][0]
    spath = w["out"] / "tasks" / f"{sanity}.json"
    srecord = cs.read_json(spath)
    task = srecord["task"]
    write_record(w["out"], task, w["plan"], srecord["result"], rl=fake_rl(task, pedca_after=1))
    code, compat = cn.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert code == 1 and compat["sanity_failed"] == [sanity]
    assert compat["sanity"][0]["counts"]["rl_pedca_txop_completions_after_warmup"] == 1
    assert not cn.gate_passed(w["out"] / "compat.json", w["plan"], w["out"])
    # 점검 기록이 아직 없으면 INCOMPLETE(3)
    spath.unlink()
    code, compat = cn.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert code == 3 and compat["missing"] == [sanity] and compat["status"] == "INCOMPLETE"


def fake_measure(task):
    return fake_result(task, 5000.0 + task["seed"], 1000), fake_rl(task), dict(episode_wall_s=0.01)


def test_run_gate_guard_resume_and_failures(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="관문"):
        cn.run_tasks(path, out, workers=0, measure_fn=fake_measure)  # 인자 없는 run = 전부 — 관문 PASS 전 거부
    calls = []

    def measure(task):
        calls.append(task["task_id"])
        if task["task_id"] == "task-001" and calls.count("task-001") == 1:
            raise RuntimeError("일부러 실패")
        return fake_measure(task)

    summary = cn.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)  # 재실행 1 + 점검 1
    assert summary["done"] == 1 and summary["failed_this_run"] == ["task-001"]
    summary = cn.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure, retry_failed=True)
    assert summary["done"] == 2 and calls.count("task-001") == 2
    record = cs.read_json(out / "tasks" / "task-001.json")
    assert record["runtime"]["source_sha"] == plan["source_sha"] and (out / record["rl_series"]["path"]).is_file()
    assert cs.read_json(out / "manifest.json")["experiment"] == "cwds_be_nopedca"
    assert cs.read_json(out / "status.json")["final"] is True
    shas = {tid: cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"] for tid in plan["subsets"]["gate"]}
    # 재실행만 같고 점검 없는 보고로는 열리지 않는다
    cs.atomic_json(out / "compat.json", dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
        dict(task_id="task-000", equal=True, new_result_sha=shas["task-000"])], sanity=[]))
    assert not cn.gate_passed(out / "compat.json", plan, out)
    cs.atomic_json(out / "compat.json", dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
        dict(task_id="task-000", equal=True, new_result_sha=shas["task-000"])], sanity=[
        dict(task_id="task-001", ok=True, result_sha=shas["task-001"])]))
    assert cn.gate_passed(out / "compat.json", plan) and cn.gate_passed(out / "compat.json", plan, out)
    assert cn.run_tasks(path, out, workers=0, task_ids="task-005,task-006", measure_fn=measure)["done"] == 2
    tampered = cs.read_json(out / "tasks" / "task-005.json")
    tampered["result"]["primary"]["value_us"] = 1.0
    (out / "tasks" / "task-005.json").write_bytes(cs.canonical(tampered))
    with pytest.raises(ValueError, match="SHA"):
        cn.run_tasks(path, out, workers=0, task_ids="task-005", measure_fn=measure)
    (out / "run.lock").write_text("1")
    with pytest.raises(ValueError, match="잠금"):
        cn.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)


def test_gate_rejects_other_plan_and_foreign_folder_reports(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    cn.run_tasks(path, out, workers=0, subset="gate", measure_fn=fake_measure)
    shas = {tid: cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"] for tid in plan["subsets"]["gate"]}

    def report(**change):
        value = dict(status="PASS", plan_sha=cs.plan_sha(plan),
                     comparisons=[dict(task_id="task-000", equal=True, new_result_sha=shas["task-000"])],
                     sanity=[dict(task_id="task-001", ok=True, result_sha=shas["task-001"])])
        value.update(change)
        target = tmp_path / f"compat-{len(list(tmp_path.glob('compat-*')))}.json"
        cs.atomic_json(target, value)
        return target

    assert cn.gate_passed(report(), plan, out)
    assert not cn.gate_passed(report(plan_sha="0" * 64), plan, out)                     # 다른 계획
    assert not cn.gate_passed(report(status="INCOMPLETE"), plan, out)                   # 기록이 다 없음
    assert not cn.gate_passed(report(sanity=[dict(task_id="task-001", ok=False, result_sha=shas["task-001"])]),
                              plan, out)                                                # 점검 실패
    assert not cn.gate_passed(report(comparisons=[dict(task_id="task-000", equal=False,
                                                       new_result_sha=shas["task-000"])]), plan, out)
    foreign = report(comparisons=[dict(task_id="task-000", equal=True, new_result_sha="f" * 64)],
                     sanity=[dict(task_id="task-001", ok=True, result_sha="f" * 64)])
    assert cn.gate_passed(foreign, plan, tmp_path / "cpython")  # 관문 기록이 없는 폴더(CPython 교차 확인)는 통과
    assert not cn.gate_passed(foreign, plan, out)                # 이 폴더의 관문 기록과 다른 보고는 거부
    with pytest.raises(ValueError, match="관문"):
        cn.run_tasks(path, out, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure, compat_path=foreign)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_crosscheck_requires_every_subset_task(tmp_path):
    plan, path = make_plan(tmp_path)
    for name in ("a", "b"):
        cn.run_tasks(path, tmp_path / name, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure,
                     require_gate=False)
    code, value = cn.crosscheck(path, tmp_path / "a", tmp_path / "b", tmp_path / "x.json")
    assert code == 0 and len(value["shared"]) == 2 and value["experiment"] == "cwds_be_nopedca"
    tid = plan["subsets"]["cpython-crosscheck"][1]
    (tmp_path / "b" / "tasks" / f"{tid}.json").unlink()
    code, value = cn.crosscheck(path, tmp_path / "a", tmp_path / "b")
    assert code == 1 and value["missing"] == [tid] and not value["mismatched"]


def test_statistics_commands_refuse_non_cpython(monkeypatch, tmp_path):
    """compat·crosscheck·summarize·audit는 CPython이 아니면 아무것도 읽거나 쓰기 전에 거부한다(결정 42)."""
    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    missing = tmp_path / "nothing.json"
    calls = [lambda: cn.run_compat(missing, tmp_path, missing, tmp_path),
             lambda: cn.crosscheck(missing, tmp_path, tmp_path, missing),
             lambda: cn.summarize(missing, tmp_path, missing, tmp_path, missing, missing, tmp_path,
                                  crosscheck_path=missing),
             lambda: cn.audit(missing, tmp_path, missing, tmp_path, missing, missing, tmp_path)]
    for call in calls:
        with pytest.raises(SystemExit, match="CPython"):
            call()
    assert list(tmp_path.iterdir()) == []


def test_load_plan_rejects_foreign_or_changed_plans(tmp_path):
    plan, path = make_plan(tmp_path)
    assert cn.load_plan(path) == plan
    foreign = tmp_path / "be5.json"
    cs.immutable_json(foreign, cb.plan_value("0" * 40, {"x": "0" * 64}))
    with pytest.raises(ValueError, match="cwds_be_nopedca"):
        cn.load_plan(foreign)
    changed = copy.deepcopy(plan)
    changed["design"]["be_aifsn"]["alternative"] = 4
    other = tmp_path / "changed.json"
    cs.immutable_json(other, changed)
    with pytest.raises(ValueError, match="설계"):
        cn.load_plan(other)


# ----------------------------------------------------------------------
# 6. 깨뜨리기 검증(독립 패스, 2026-11-05) — 발견을 시험으로 고정
# ----------------------------------------------------------------------
def test_breaking_derived_measure_keeps_screen_signature():
    """파생 measure는 선별 measure와 인자·기본값·클로저·플래그·지역 이름·주석이 같다(바뀐 것은 끝 관측 확인 한 줄뿐)."""
    d, o = cn._MEASURE_CONTROL, cs.measure
    assert d.__defaults__ == o.__defaults__ and d.__kwdefaults__ == o.__kwdefaults__ == {"trace": True}
    assert d.__closure__ is None and o.__closure__ is None
    for attr in ("co_flags", "co_argcount", "co_posonlyargcount", "co_kwonlyargcount", "co_varnames", "co_filename",
                 "co_firstlineno"):
        assert getattr(d.__code__, attr) == getattr(o.__code__, attr), attr
    assert set(d.__code__.co_names) ^ set(o.__code__.co_names) == {"_expected_active"}
    assert d.__annotations__ == o.__annotations__
    assert set(d.__globals__) - set(vars(cs)) == {"_expected_active"} and set(vars(cs)) <= set(d.__globals__)


def _run_with_membership_toggles(monkeypatch, task, toggles):
    """시뮬레이터 안에서 정해진 시각에 활성 VO STA 전원의 P-EDCA 멤버십을 바꾸며(행동 없이) 이 러너 경로로 한 에피소드를 돌린다.
    `run_until`은 어디서 끊어도 같은 실행이므로(시뮬레이터 독스트링) 끊는 것 자체는 궤적을 바꾸지 않는다."""
    from pedca_sim.simulator import Simulator

    original = Simulator.run_until

    def run_until(self, deadline):
        for at, on in sorted(toggles):
            if self.clock < at <= deadline:
                original(self, at)
                for s in self.stations:
                    if not s.is_ap and s.vo_enabled:
                        self._set_pedca_membership(s, on)
        original(self, deadline)

    monkeypatch.setattr(Simulator, "run_until", run_until)
    try:
        return run_episode_control(task)
    finally:
        monkeypatch.setattr(Simulator, "run_until", original)


def test_breaking_intra_window_membership_revert(monkeypatch):
    """깨뜨리기 탐침: 측정 구간 첫 창 **안에서** 멤버십을 켰다가 같은 창 안에서 다시 끈다 — 창 끝 관측(멤버 0)과 끝 시점은 통과한다.
    그 사이 DS-CTS가 나가면 창 DS-CTS 송신 확인이 실행을 거부하고, 나가지 않았으면 궤적 자체가 깨끗한 실행과 같다(지문 동일) —
    즉 거부되지 않은 되돌림은 결과에 흔적이 없다."""
    toggles = [(130_000, True), (170_000, False)]  # 워밍업 100 ms 뒤 첫 창 [100, 200) ms 안
    heavy = shrink(plan_task("16000B-vo12_be12-spread", cn.OFF_BE5), 300_000, 100_000)
    scenario, ep, captured, action = _run_with_membership_toggles(monkeypatch, heavy, toggles)
    post = cn._post_window_observations(ep)
    assert all(post[w]["num_pedca"] == 0 for w in post)  # 창 끝 관측만으로는 보이지 않는다
    assert not any(s["pedca_member"] for s in captured["stations"])
    assert any(f.kind == "ds_cts" and 130_000 <= f.start_time < 170_000 for f in captured["trace"].frames)
    with pytest.raises(ValueError, match="창 1: P-EDCA를 껐는데 DS-CTS 송신"):
        cn.check_params_control(heavy, scenario, ep, captured, action)
    # 창 KPI 확인이 없더라도 채널 기록 확인이 같은 실행을 거부한다(이중 확인)
    e = copy.deepcopy(ep)
    for d in e.decisions:
        if d["decided"]:
            d["window_kpi"]["ds_transmitted"] = 0
    with pytest.raises(ValueError, match="DS-CTS 프레임"):
        cn.check_params_control(heavy, scenario, e, captured, action)
    light = shrink(plan_task("160B-vo12_be0-native", cn.OFF_BE5), 300_000, 100_000)
    toggled = _run_with_membership_toggles(monkeypatch, light, toggles)
    clean = run_episode_control(light)
    assert not any(f.kind == "ds_cts" and f.start_time >= 100_000 for f in toggled[2]["trace"].frames)
    cn.check_params_control(light, *toggled)                               # 거부 없음 …
    assert toggled[1].fingerprint == clean[1].fingerprint                  # … 그리고 궤적도 깨끗한 실행과 같다


def test_breaking_ap_part_probes(monkeypatch):
    """깨뜨리기 탐침(AP 몫): AP에 다른 BE 값·VO AIFSN·CW·TXOP·P-EDCA 필드가 새거나, AP를 멤버로 만들거나, AP 몫을 BSS 범위에만
    두면(AP는 `ap_edca` 자기 뷰라 BSS 범위가 닿지 않는다) 측정이 실행을 거부한다."""
    from pedca_sim.agent.types import ParamAction

    original = cn.control_action
    task = SMOKE["off5-160"]

    def ap(**kw):
        def build(be, off):
            return dict(original(be, off), sta={cn.AP_ID: ParamAction(**{k: v(be) if callable(v) else v
                                                                          for k, v in kw.items()})})
        return build

    probes = [
        (ap(edca=lambda be: {"aifsn": {"BE": 3}}), "AP EDCA AIFSN"),                                  # 값이 틀림
        (ap(edca=lambda be: {"aifsn": {"BE": be, "VO": 3}}), "AP EDCA AIFSN"),                        # VO로 샘
        (ap(edca=lambda be: {"aifsn": {"BE": be}, "cwmin": {"BE": 31}}), "AP EDCA cwmin"),             # CW로 샘
        (ap(edca=lambda be: {"aifsn": {"BE": be}, "txop_limit": {"BE": 2080}}), "AP EDCA txop_limit"),  # TXOP로 샘
        (ap(edca=lambda be: {"aifsn": {"BE": be}}, pedca_enabled=True), "AP가 P-EDCA 멤버"),          # AP 멤버십
        (ap(edca=lambda be: {"aifsn": {"BE": be}}, pedca={"cwds": 1}), "AP EDCA AIFSN"),              # AP 뷰에 P-EDCA
        (lambda be, off: {"bss": original(be, off)["bss"]}, "AP EDCA AIFSN"),                          # BSS 범위에만
    ]
    for build, match in probes:
        monkeypatch.setattr(cn, "control_action", build)
        with pytest.raises(ValueError, match=match):
            cn.measure(task)


def _sanity_inputs():
    zero = [0] * 17
    pc = dict(pedca_off=True, ds_cts_frames_after_warmup=0, pedca_path_frames_after_warmup=0, window_num_pedca=zero,
              window_num_active_pedca=zero, window_ds_transmitted=zero, windows_checked=17)
    result = dict(params_check=pc, mechanism=dict(ds_cts=dict(events=0), ds_cts_transmissions=0,
                                                  pedca_txop_successes=0, pedca_txop_failures=0),
                  phase_kpi=dict(ds_transmitted=0), active=dict(num_active_pedca=0))
    bins = {k: [0] * 180 for k in ("ds_cts_senders", "vo_txop_success_pedca", "vo_txop_failure_pedca")}
    return result, dict(bins=bins)


@pytest.mark.parametrize("window_ds", ["missing", [], None])
def test_breaking_sanity_counts_fail_closed_without_window_ds(window_ds):
    """깨뜨리기 발견(점검 계수가 열린 쪽으로 실패): 점검 계수의 창 DS-CTS 송신 합이 `sum(열 or [0])`이라, 열이 빠지거나 빈 확인 요약을 0으로 보고 통과시켰다.
    다른 창 계수(`max(열 or [None])`)처럼 None(= 통과 아님)이어야 한다."""
    result, rl = _sanity_inputs()
    counts = cn.sanity_counts(result, rl, 1_000_000, cs.BIN_US)
    assert cn.sanity_ok(counts, cn.WINDOWS)  # 온전한 기록은 통과
    if window_ds == "missing":
        del result["params_check"]["window_ds_transmitted"]
    else:
        result["params_check"]["window_ds_transmitted"] = window_ds
    counts = cn.sanity_counts(result, rl, 1_000_000, cs.BIN_US)
    assert counts["window_ds_transmitted_sum"] is None and not cn.sanity_ok(counts, cn.WINDOWS)


def test_breaking_seed_pairing_reads_record_seeds():
    """깨뜨리기 발견(seed 짝 확인이 늘 참): `series`가 seed를 상수(SEEDS)로 붙여 비교 행의 seed 짝 확인이 늘 참이었다. 이제 각 결과의 seed를 읽고, 짝이 어긋난
    열(순서가 바뀐 기록)은 비교 행·상호작용 행에서 멈춘다."""
    def res(seed, primary):
        return dict(seed=seed, primary=dict(value_us=primary), be=dict(model_success_bytes=1000 * seed, txops_total=1),
                    secondary=dict(group_completion_p95_us=None), mechanism=dict(ds_cts=dict(events=0)),
                    fingerprint=str(seed))

    good = cn.series([res(s, 100.0 + s) for s in SEEDS])
    assert good["seeds"] == [1, 2, 3]
    swapped = cn.series([res(s, 100.0 + s) for s in (2, 1, 3)])
    assert swapped["seeds"] == [2, 1, 3]
    c = "160B-vo4_be12-native"
    cn.comparison_row(cn.PART_OFF, c, cn.OFF_BE5, cn.OFF_BE3, good, good, True, 160, False)
    with pytest.raises(ValueError, match="seed"):
        cn.comparison_row(cn.PART_OFF, c, cn.OFF_BE5, cn.OFF_BE3, swapped, good, True, 160, False)
    values = {k: good for k in cn.CELLS}
    assert cn.interaction_row(c, values, True, 160, False)["delta"]["values"] == [0.0, 0.0, 0.0]
    for k in cn.CELLS:
        with pytest.raises(ValueError, match="seed"):
            cn.interaction_row(c, dict(values, **{k: swapped}), True, 160, False)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_breaking_audit_checks_be5_compat_replays(tmp_path):
    """깨뜨리기 발견(감사의 BE5 관문 확인이 약함): 감사는 BE5 관문 compat의 상태·계획 SHA·요약의 SHA만 봐서, 재실행 비교가 빠진 PASS 보고(그리고 그 SHA를 적은 요약)를
    통과시켰다. summarize의 `cb.gate_passed`처럼 BE5 재실행 전부가 같다고 적혔는지도 따로 본다."""
    w = build_world(tmp_path)
    full_pipeline(w)
    summary_path = w["out"] / "summary" / "summary.json"
    summary = json.loads(summary_path.read_bytes())
    summary.pop("companion_sha256")
    bplan = cs.read_json(w["bplan"])
    forged = tmp_path / "be5_compat_forged.json"
    cs.atomic_json(forged, dict(status="PASS", plan_sha=cs.plan_sha(bplan), comparisons=[]))
    summary["provenance"].update(be5_compat=str(forged), be5_compat_sha256=cs.file_sha(forged))
    cn.write_summary_set(summary_path.parent, summary)
    code, report = cn.audit(*audit_args(w), be5_compat_path=forged)
    assert code == 1 and [f["kind"] for f in report["findings"]] == ["provenance"]
    assert "재실행" in report["findings"][0]["detail"]


def test_breaking_counts_gate_production_and_cpython_runs():
    """계획 55 = 관문 재실행 1 + 본실험 54(점검 1은 본실험을 앞당긴 것), CPython 표본 2는 본실험 작업의 다른 폴더 재실행 —
    시뮬레이터 실행 57회(README·GLOSSARY·설계 문서의 수)."""
    plan = cn.plan_value("0" * 40, {"x": "0" * 64})
    assert plan["counts"] == dict(total=55, by_kind={"check": 1, "production": 54},
                                  by_group={"replay": 1, "control": 54})
    sub, by_id = plan["subsets"], {t["task_id"]: t for t in plan["tasks"]}
    assert len(sub["gate"]) == 2 and [by_id[i]["kind"] for i in sub["gate"]] == ["check", "production"]
    assert len(sub["cpython-crosscheck"]) == 2 and not set(sub["cpython-crosscheck"]) & set(sub["gate"])
    assert all(by_id[i]["kind"] == "production" for i in sub["cpython-crosscheck"])
    assert plan["counts"]["total"] + len(sub["cpython-crosscheck"]) == 57
    readme_path = REPO / "experiments" / "README.md"
    if not readme_path.exists():
        pytest.skip("experiments/README.md가 없다(README 대조만 건너뛴다)")
    readme = readme_path.read_text()
    section = readme.split("## P-EDCA 끈 BE AIFSN 대조 (결정 72)")[1]
    assert "계획 55회" in section and "시뮬레이터 실행 57회" in section and "본실험 54회" in section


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
    value = cn.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], w["bplan"], w["bout"],
                         crosscheck_path=skip)
    assert value["provenance"]["crosscheck"]["status"] == "SKIPPED"
    code, report = cn.audit(*audit_args(w))
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
