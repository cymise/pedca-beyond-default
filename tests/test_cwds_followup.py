"""experiments/cwds_followup.py — 결정 47–49 CWds 후속 러너(AGILE LOW 분해·독립 seed)의 회귀 검사.

1. 작업 목록·묶음(관문 8 + B 54 + C 55 + 워밍업 대조 27, 결정 50)과 사전 등록 정의(B 항목 값, 비교쌍, 분류 — 결정 49·51)
2. B 계열 기전: `cwds_screen.measure` 코드 재사용, 범위 지정 행동, 실효 파라미터 확인(통과·거부), 실제 env 값
3. 짧은 실제 실행 — 작업 종류마다 하나(선별 재실행·재조합·B-BE5·B-PA3·C·선택 B-0), 재조합 = AGILE-LOW 정확히
4. 분류·통계 단위 시험
5. 실행기(관문 강제·재개)·작업자 프로세스, compat → crosscheck → summarize → audit 전 과정(합성 기록)과 변조 검출
"""
from __future__ import annotations

import copy
import json
import math
import platform
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from experiments import cwds_followup as cf
from experiments import cwds_screen as cs

REPO = Path(__file__).resolve().parents[1]
CPYTHON = platform.python_implementation() == "CPython"


# ----------------------------------------------------------------------
# 1. 작업 목록·정의
# ----------------------------------------------------------------------
def test_task_counts_groups_and_subsets():
    tasks = cf.enumerate_tasks("v2")
    kinds, groups = {}, {}
    for t in tasks:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    assert len(tasks) == 144
    assert kinds == {"check": 8, "production": 109, "control": 27}
    assert groups == {"replay": 2, "recomp": 6, "decomp": 54, "indep": 55, "warmup_control": 27}
    assert len({t["task_key"] for t in tasks}) == len({t["task_id"] for t in tasks}) == 144
    sub = cf.subsets(tasks, "v2")
    assert sub["gate"] == [f"task-{i:03d}" for i in range(8)]  # 계획 순서 맨 앞
    assert len(sub["default"]) == 117 and not set(sub["warmup-control"]) & set(sub["default"])
    assert (len(sub["part-b"]), len(sub["part-c"]), len(sub["warmup-control"])) == (54, 55, 27)
    by_id = {t["task_id"]: t for t in tasks}
    b = [by_id[i] for i in sub["part-b"]]
    assert {t["item"] for t in b} == {"B-BE5", "B-PA3"} and {t["seed"] for t in b} == {1, 2, 3}
    assert len({t["condition"] for t in b}) == 9 and all(t["mode"] == "b_family" for t in b)
    c = [by_id[i] for i in sub["part-c"]]
    assert {t["seed"] for t in c} == {4, 5, 6, 7, 8} and all(t["mode"] == "param" for t in c)
    keys = {(t["condition"], t["item"]) for t in c}
    for pair in cf.PAIRS:
        assert {(pair["condition"], pair["item"]), (pair["condition"], pair["reference"])} <= keys
    assert ("16000B-vo12_be12-spread", cs.QSRC3) in keys and len(keys) == 11
    recomp = [t for t in tasks if t["group"] == "recomp"]
    assert {(t["condition"], t["item"]) for t in recomp} == {(x, "B-BE5-PA3") for x in cf.RECOMP_CONDITIONS}
    assert sorted(t["seed"] for t in recomp) == [1, 1, 2, 2, 3, 3]
    cross = [(by_id[i]["item"], by_id[i]["part"]) for i in sub["cpython-crosscheck"]]
    assert cross == [("B-BE5", "B"), ("B-PA3", "B"), (cf.M1, "C")]
    control = [by_id[i] for i in sub["warmup-control"]]
    assert {t["item"] for t in control} == {"B-0"} and all(t["kind"] == "control" for t in control)
    assert all((t["episode_us"], t["warmup_us"]) == (18_000_000, 1_000_000) for t in tasks)
    assert all((t["be_mode"] == "random") == (t["size"] == 16000) for t in tasks)


def test_replay_targets_are_screen_tasks_and_pairs_are_menu_items():
    screen = {(t["condition"], t["item"], t["seed"]) for t in cs.enumerate_tasks() if t["kind"] == "production"}
    for spec in cf.REPLAY_SPECS:
        assert (spec["condition"], spec["item"], spec["seed"]) in screen and spec["seed"] in (1, 2, 3)
    for c in cf.RECOMP_CONDITIONS:
        assert all((c, "AGILE-LOW", s) in screen for s in (1, 2, 3))
    assert cf.M1 == "a2_cw7-7_ds2_p1_q2" and cf.M2 == "a2_cw3-7_ds2_p4_q1" and cf.M8 == cs.BUNDLE
    assert [(p["pair"], p["item"], p["reference"]) for p in cf.PAIRS] == [
        ("C1", cf.M1, cs.M4), ("C2", cf.M1, cs.M4), ("C3", cf.M2, cs.M6), ("C4", cf.M2, cs.BUNDLE),
        ("C5", cf.M2, cs.BUNDLE)]
    # 비교쌍의 항목·기준은 전부 선별에 seed 1–3 새 기록이 있다(선택 단계 방향을 거기서 읽는다).
    for p in cf.PAIRS:
        for item in (p["item"], p["reference"]):
            assert all((p["condition"], item, s) in screen for s in (1, 2, 3))
    assert all((cf.TRADEOFF["condition"], i, s) in screen for i in cf.TRADEOFF["items"] for s in (1, 2, 3))


def test_b_item_definitions_change_exactly_one_component():
    from pedca_sim.agent.menu import parse_combo_label

    m4 = parse_combo_label(cs.M4)
    assert cf.M4_PEDCA == m4
    low = cs.AGILE_EXPECTED["AGILE-LOW"]
    items = cf.B_ITEMS
    # B-BE5: EDCA BE 5(AGILE LOW 값), P-EDCA = M4 그대로, DS-CTS base 2(표준과 같은 동작)
    assert items["B-BE5"]["edca_aifsn"] == {"VO": 2, "BE": low["edca_aifsn"]["BE"]} == {"VO": 2, "BE": 5}
    assert items["B-BE5"]["pedca"] == m4 and items["B-BE5"]["ds_cts_slot_base_aifsn"] == 2
    # B-PA3: EDCA는 기본(VO 2/BE 3), P-EDCA AIFSN 3 + DS-CTS 3 + DSr(AGILE LOW의 P-EDCA 요소)
    assert items["B-PA3"]["edca_aifsn"] == cf.EDCA_OFF_AIFSN == {"VO": 2, "BE": 3}
    assert items["B-PA3"]["pedca"] == dict(m4, aifsn=low["pedca_aifsn"]) and low["pedca_aifsn"] == 3
    assert items["B-PA3"]["ds_cts_slot_base_aifsn"] == 3 and items["B-PA3"]["legacy_ds_slot_aifsn"] is True
    # 재조합 = AGILE LOW 표 그대로, B-0 = 측정 구간 M4
    assert items["B-BE5-PA3"]["edca_aifsn"] == low["edca_aifsn"]
    assert items["B-BE5-PA3"]["pedca"]["aifsn"] == low["pedca_aifsn"]
    assert items["B-BE5-PA3"]["legacy_ds_slot_aifsn"] is low["legacy_ds_slot_aifsn"]
    assert items["B-0"]["edca_aifsn"] == cf.EDCA_OFF_AIFSN and items["B-0"]["pedca"] == m4
    for name in ("B-BE5", "B-PA3"):
        diff = {"BE": items[name]["edca_aifsn"]["BE"] != 3, "PA": items[name]["pedca"]["aifsn"] != 2}
        assert sum(diff.values()) == 1, name
    assert cf.B_WARMUP == dict(edca_aifsn=low["edca_aifsn"], pedca_aifsn=3, legacy_ds_slot_aifsn=True)
    assert [cf.B_ITEMS[i]["standard_measured"] for i in ("B-BE5", "B-PA3", "B-BE5-PA3", "B-0")] == [
        True, False, False, True]


def test_b_action_shape_and_design_round_trip():
    from pedca_sim.agent.types import ParamAction

    for item, spec in cf.B_ITEMS.items():
        action = cf.b_action(item)
        assert set(action) == {"bss", "sta"} and set(action["bss"]) == {0} and set(action["sta"]) == {cf.AP_ID}
        bss, ap = action["bss"][0], action["sta"][cf.AP_ID]
        assert isinstance(bss, ParamAction) and bss.pedca == spec["pedca"]
        assert bss.edca == {"aifsn": spec["edca_aifsn"]} and ap.edca == {"aifsn": spec["edca_aifsn"]}
        assert ap.pedca == {} and bss.pedca_enabled is None
    # 계획에 넣는 설계·작업은 JSON 왕복 뒤에도 같아야 load_plan이 받는다(튜플 금지).
    plan = cf.plan_value("0" * 40, {"x": "0" * 64}, "v2")
    assert json.loads(cs.canonical(plan)) == plan


def test_module_import_is_stdlib_only():
    code = ("import sys; sys.path.insert(0, %r); import experiments.cwds_followup; "
            "print(sorted(m for m in sys.modules if m.startswith(('pedca_sim', 'numpy'))))" % str(REPO))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_measure_b_reuses_screen_measure_code():
    names = set(cs.measure.__code__.co_names)
    assert set(cf.REBOUND_NAMES) <= names  # 선별 measure가 실제로 이 이름들을 부른다
    assert cf._MEASURE_B.__code__ is cs.measure.__code__
    g = cf._MEASURE_B.__globals__
    assert g["build_scenario"] is cf.build_scenario_b and g["_policy_spec"] is cf.policy_spec_b
    assert g["_check_params"] is cf.check_params_b and g["is_standard_item"] is cf.standard_b
    for name in names & set(vars(cs)):  # 나머지는 선별 모듈의 것 그대로
        if name not in cf.REBOUND_NAMES:
            assert g[name] is vars(cs)[name], name
    assert cs.measure.__globals__["build_scenario"] is cs.build_scenario  # 선별 모듈은 그대로


# ----------------------------------------------------------------------
# 2–3. 짧은 실제 실행
# ----------------------------------------------------------------------
def shrink(task, episode_us=200_000, warmup_us=100_000):
    return dict(task, episode_us=episode_us, warmup_us=warmup_us)


def plan_task(group, item=None, condition=None):
    for t in cf.enumerate_tasks("v2"):
        if t["group"] == group and (item is None or t["item"] == item) and \
                (condition is None or t["condition"] == condition):
            return t
    raise KeyError((group, item, condition))


SMOKE = {
    "replay-160": shrink(plan_task("replay", cf.M2)),
    "recomp-160": shrink(plan_task("recomp", condition="160B-vo4_be12-native")),
    "b-be5-16k": shrink(plan_task("decomp", "B-BE5", "16000B-vo12_be12-burst")),
    "b-pa3-160": shrink(plan_task("decomp", "B-PA3", "160B-vo12_be12-native")),
    "c-qsrc3-16k": shrink(plan_task("indep", cs.QSRC3)),
    "b0-160": shrink(plan_task("warmup_control", "B-0", "160B-vo12_be0-native")),
}
_CACHE = {}


def smoke(name):
    if name not in _CACHE:
        _CACHE[name] = cf.measure(SMOKE[name])
    return _CACHE[name]


def screen_twin(task, item=None):
    """선별 러너의 같은 (조건, 항목, seed) 작업을 같은 짧은 시간 축으로."""
    for t in cs.enumerate_tasks():
        if t["kind"] == "production" and (t["condition"], t["item"], t["seed"]) == \
                (task["condition"], item or task["item"], task["seed"]):
            return shrink(t, task["episode_us"], task["warmup_us"])
    raise KeyError(task)


@pytest.mark.parametrize("name", sorted(SMOKE))
def test_smoke_one_task_of_each_kind(name):
    task = SMOKE[name]
    result, rl, timing = smoke(name)
    assert result["checks"] == dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                                    ds_cts_counts_consistent=True, trace_complete=True)
    assert result["primary"]["value_us"] > 0 and result["kpi"]["actions_applied"] == 1
    assert len(result["applied_actions"]) == 1 and result["applied_actions"][0]["window"] == 1
    check = result["params_check"]
    assert check["windows_checked"] == 1  # 200 ms / 100 ms 창 — 워밍업 뒤 모든 창
    if task["mode"] == "b_family":
        spec = cf.B_ITEMS[task["item"]]
        assert result["scenario"].endswith("-agile-low") and result["policy"] == task["item"]
        assert result["applied_actions"][0]["action"]["kind"] == "scoped"
        assert check["sta_edca_aifsn"] == check["ap_edca_aifsn"] == spec["edca_aifsn"]
        assert check["sta_pedca_aifsn"] == spec["pedca"]["aifsn"]
        assert check["ds_cts_slot_base_aifsn"] == spec["ds_cts_slot_base_aifsn"]
        assert all(v == spec["pedca"] for v in result["final_pedca_params"].values())
        assert result["config_summary"]["legacy_ds_slot_aifsn"] == [True]  # 워밍업 = AGILE LOW
        assert result["config_summary"]["pedca_aifsn"] == [3]
        assert result["standard"] is spec["standard_measured"]
    else:
        assert check["mode"] == "param" and result["config_summary"]["legacy_ds_slot_aifsn"] == [False]
    assert rl["item"] == task["item"] and rl["n_bins"] == 2 and timing["episode_wall_s"] > 0


def test_recomposition_reproduces_agile_low_exactly_and_items_do_not():
    task = SMOKE["recomp-160"]
    new, new_rl, _ = smoke("recomp-160")
    old, old_rl, _ = cs.measure(screen_twin(task, "AGILE-LOW"))
    rows = cf.compare_recomposition(new, json.loads(cs.canonical(new_rl)), old, json.loads(cs.canonical(old_rl)))
    assert all(r["equal"] for r in rows), [r for r in rows if not r["equal"]][:3]
    assert new["fingerprint"] == old["fingerprint"] and new["primary"] == old["primary"]
    assert {r["field"].split(".")[0] for r in rows} >= {"fingerprint", "primary", "be", "trace", "kpi", "rl_series",
                                                        "config_summary", "mechanism"}
    # 같은 비교에서 B-PA3(BE만 되돌림)는 달라야 한다 — 비교기가 실제 차이를 잡는다.
    pa3, pa3_rl, _ = cf.measure(dict(task, item="B-PA3"))
    bad = [r for r in cf.compare_recomposition(pa3, pa3_rl, old, old_rl) if not r["equal"]]
    assert any(r["field"] == "fingerprint" for r in bad)


def test_replay_matches_screen_measure():
    task = SMOKE["replay-160"]
    new, new_rl, _ = smoke("replay-160")
    old, old_rl, _ = cs.measure(screen_twin(task))
    assert new["task"] != old["task"]
    rows = cf.compare_replay(new, json.loads(cs.canonical(new_rl)), old, json.loads(cs.canonical(old_rl)))
    assert rows and all(r["equal"] for r in rows)
    tampered = copy.deepcopy(old)
    tampered["be"]["model_success_bytes"] += 1
    assert [r["field"] for r in cf.compare_replay(new, new_rl, tampered, old_rl) if not r["equal"]] == [
        "result.be.model_success_bytes"]


def run_b_episode(task):
    from pedca_sim.harness import run_episode

    scenario = cf.build_scenario_b(task)
    action, policy = cf.policy_spec_b(task)
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    captured = {}
    ep = run_episode(scenario, policy, task["seed"],
                     inspect=lambda env, _p: captured.update(cs._capture(env, num_vo)))
    return scenario, ep, captured, action


def test_check_params_b_rejects_wrong_effective_values():
    task = SMOKE["b-pa3-160"]
    scenario, ep, captured, action = run_b_episode(task)
    ok = cf.check_params_b(task, scenario, ep, captured, action)
    assert ok["windows_checked"] == 1 and ok["ap_edca_aifsn"] == {"VO": 2, "BE": 3}

    def broken(mutate):
        e, c = copy.deepcopy(ep), copy.deepcopy(captured)
        mutate(e, c)
        with pytest.raises(ValueError):
            cf.check_params_b(task, scenario, e, c, action)

    measured = [i for i, d in enumerate(ep.decisions) if d["decided"]]

    def set_info(path, value):
        def mutate(e, _c):
            info = e.decisions[measured[0]]["info"]
            target = info
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
        return mutate

    broken(set_info(("aifsn", "BE"), 5))                         # BSS EDCA BE가 AGILE 값으로 남음
    broken(set_info(("pedca_aifsn",), 2))                        # P-EDCA AIFSN이 M4 값
    broken(set_info(("bss_params", 0, "pedca", "cwds"), 2))      # 다른 P-EDCA 필드가 바뀜
    broken(set_info(("sta_params",), []))                        # AP 뷰가 기록에 없음

    def ap_be(e, _c):
        for entry in e.decisions[measured[0]]["info"]["sta_params"]:
            entry["edca"]["aifsn"]["BE"] = 5                     # AP BE가 되돌아가지 않음
    broken(ap_be)

    def extra_sta(e, _c):
        e.decisions[measured[0]]["info"]["sta_params"].append(dict(sta_id=3, bss_id=0, pedca={}))
    broken(extra_sta)

    def not_applied(e, _c):
        e.decisions[measured[0]]["applied"] = False
    broken(not_applied)

    def warmup_off(e, _c):
        e.config_summary["legacy_ds_slot_aifsn"] = [False]       # 워밍업이 AGILE LOW가 아님
    broken(warmup_off)

    def flag_off(_e, c):
        for s in c["stations"]:
            s["legacy_ds_slot_aifsn"] = False                    # DS-CTS 슬롯이 표준 2 + DSr
    broken(flag_off)

    def ap_final(_e, c):
        next(s for s in c["stations"] if s["is_ap"])["edca_aifsn"]["BE"] = 5
    broken(ap_final)
    with pytest.raises(ValueError):  # 계획과 다른 행동
        cf.check_params_b(task, scenario, ep, captured, cf.b_action("B-BE5"))


def test_effective_parameters_in_env_for_stas_and_ap():
    """창 하나를 돌린 뒤 실제 STA·AP 객체의 값: 워밍업 = AGILE LOW, 1 s 행동 뒤 = 항목 값, 실효 DS-CTS base."""
    from pedca_sim.agent.env import PedcaEnv

    for name in ("b-be5-16k", "b-pa3-160"):
        task = SMOKE[name]
        spec = cf.B_ITEMS[task["item"]]
        scenario = cf.build_scenario_b(task)
        env = PedcaEnv(scenario.build(task["seed"]), window_us=scenario.window_us)
        env.reset(task["seed"])
        stas = [s for s in env.sim.stations if not s.is_ap]
        ap = [s for s in env.sim.stations if s.is_ap]
        assert [s.id for s in ap] == [cf.AP_ID]
        for node in stas + ap:
            assert {ac: node.edca_params.aifsn[ac] for ac in ("VO", "BE")} == cf.B_WARMUP["edca_aifsn"]
        assert all(s.pedca_params.aifsn == 3 and s.pedca_params.legacy_ds_slot_aifsn for s in stas)
        env.step(cf.b_action(task["item"]))
        for node in stas + ap:
            assert {ac: node.edca_params.aifsn[ac] for ac in ("VO", "BE")} == spec["edca_aifsn"], node.id
            assert {ac: node.edcafs[ac].aifsn for ac in ("VO", "BE")} == spec["edca_aifsn"] or \
                node.pedca.saved_edca is not None  # Edcaf 캐시도(경쟁 중 VO는 백업 쪽)
        for sta in stas:
            assert {k: getattr(sta.pedca_params, k) for k in spec["pedca"]} == spec["pedca"]
            assert sta.pedca_params.legacy_ds_slot_aifsn is True and sta.pedca_params.dsr_min == 0
            saved = sta.pedca.ds_slot
            sta.pedca.ds_slot = None
            assert sta._pedca_aifsn_effective() == spec["ds_cts_slot_base_aifsn"]
            sta.pedca.ds_slot = saved
        scenario.check_config(scenario.build(task["seed"]), task["seed"])  # env가 설정을 다시 쓰지 않는다


def test_worker_process_path_runs_b_measure(tmp_path):
    """spawn 작업자에서도 다시 묶은 measure가 같은 결과를 낸다(모듈 import 시 묶음)."""
    task = SMOKE["b0-160"]
    sources = cf.source_hashes()
    with ProcessPoolExecutor(max_workers=1) as pool:
        result, runtime, rl_info = pool.submit(cf._worker, (task, "p" * 64, sources, str(tmp_path), None)).result()
    assert runtime["nice"] >= 10 and runtime["source_sha"] == sources
    assert runtime["python_implementation"] == platform.python_implementation()
    assert result == smoke("b0-160")[0]  # 같은 입력 → 같은 결정적 결과
    assert cs.read_gzip_json(tmp_path / rl_info["path"]) == json.loads(cs.canonical(smoke("b0-160")[1]))


# ----------------------------------------------------------------------
# 4. 분류·통계
# ----------------------------------------------------------------------
def est(mean_, lo, hi):
    return dict(n=5, mean=mean_, ci95=[lo, hi], values=[])


def test_classification_rules():
    assert cf.classify(-100.0, est(-50.0, -80.0, -10.0)) == "재현"
    assert cf.classify(-100.0, est(-50.0, -80.0, 20.0)) == "방향만"
    assert cf.classify(-100.0, est(40.0, 10.0, 70.0)) == "반대"
    assert cf.classify(-100.0, est(40.0, -10.0, 70.0)) == "불확정"   # 결정 51: 반대 방향, 0 포함
    assert cf.classify(0.0, est(-50.0, -80.0, -10.0)) == "불확정"    # 선택 단계 방향 없음
    assert cf.classify(-100.0, est(0.0, -1.0, 1.0)) == "불확정"     # 평균 차이 정확히 0
    assert cf.classify(100.0, est(50.0, 10.0, 90.0)) == "재현"
    assert cf.classify(100.0, est(-50.0, -90.0, -10.0)) == "반대"
    assert cf.classify(-1.0, est(-5.0, -5.0, 0.0)) == "방향만"       # 경계: 0을 포함
    rng = random.Random(7)
    for _ in range(2000):
        sel = rng.choice([-1.0, 1.0, 0.0]) * rng.random()
        values = [rng.gauss(rng.choice([-2, 0, 2]), 1) for _ in range(5)]
        e = cf.estimate(values)
        assert cf.classify(sel, e) == cf._a_class(sel, e["ci95"][0], e["mean"], e["ci95"][1])
        assert cf.classify(sel, e) in cf.CLASSES  # 결정 51: 어떤 경우도 표시 없이 남지 않는다


def test_estimates_and_t_constants():
    x = (4.302652729911275, 2.7764451051977987)
    assert cf.T95 == {3: x[0], 5: x[1]} and cf._A_T == cf.T95 and cs.T95_DF2 == x[0]
    t = cf.T95_DF4
    u = t / math.sqrt(t * t + 4)
    assert abs(0.5 + 0.75 * u - 0.25 * u ** 3 - 0.975) < 1e-14  # Student t df = 4 닫힌 꼴 CDF
    assert cf.estimate([1.0, 2.0, 3.0]) == cs.seed_estimate([1.0, 2.0, 3.0])
    e = cf.estimate([1.0, 2.0, 3.0, 4.0, 5.0])
    half = cf.T95_DF4 * math.sqrt(2.5) / math.sqrt(5)
    assert e["n"] == 5 and e["mean"] == 3.0 and e["ci95"] == pytest.approx([3.0 - half, 3.0 + half], rel=1e-15)
    assert cf.paired([3.0, 4.0, 6.0], [1.0, 1.0, 1.0]) == cs.paired_ci([3.0, 4.0, 6.0], [1.0, 1.0, 1.0])
    with pytest.raises(ValueError):
        cf.estimate([1.0, 2.0, 3.0, 4.0])
    d = cf.decompose({"a": [5.0, 6.0, 7.0], "b": [1.0, 1.0, 2.0], "c": [2.0, 2.0, 2.0], "m": [1.0, 0.0, 1.0]},
                     {"x": [["a", "m"], ["b", "c"]]})
    assert d["x"]["values"] == [3.0, 3.0, 4.0]
    assert cf.b_pairs(["B-BE5", "B-PA3"], cs.M4) == [
        ("B-BE5", cs.M4), ("B-PA3", cs.M4), ("AGILE-LOW", cs.M4), ("AGILE-LOW", "B-PA3"), ("AGILE-LOW", "B-BE5")]
    assert len(cf.b_pairs(["B-BE5", "B-PA3", "B-0"], cf.M2)) == 13


# ----------------------------------------------------------------------
# 5. 실행기·전 과정(합성 기록)
# ----------------------------------------------------------------------
def make_plan(tmp_path):
    plan = cf.plan_value("0" * 40, cf.source_hashes(), "v2")
    path = tmp_path / "plan.json"
    cs.immutable_json(path, plan)
    return plan, path


def fake_params(task):
    """합성 기록의 실효 파라미터 확인 요약 — 러너가 실제로 싣는 모양(audit가 계획 설계와 맞댄다)."""
    if task["mode"] == "b_family":
        spec = cf.B_ITEMS[task["item"]]
        check = dict(mode="b_family", windows_checked=17, sta_edca_aifsn=spec["edca_aifsn"],
                     ap_edca_aifsn=spec["edca_aifsn"], sta_pedca_aifsn=spec["pedca"]["aifsn"],
                     legacy_ds_slot_aifsn=spec["legacy_ds_slot_aifsn"],
                     ds_cts_slot_base_aifsn=spec["ds_cts_slot_base_aifsn"])
        return check, {"1": dict(spec["pedca"])}, spec["standard_measured"]
    if task["mode"] == "param":
        return dict(mode="param", expected={"aifsn": 2}, windows_checked=17), {"1": {"aifsn": 2}}, True
    return dict(mode=task["mode"], windows_checked=17), {"1": {"aifsn": 3}}, False


def fake_result(task, primary, be_bytes, *, fingerprint=None, actions=1):
    fp = fingerprint or cs.sha(cs.canonical(dict(k=task["task_key"])))
    params_check, final_params, standard = fake_params(task)
    ds = dict(window_us=[1, 2], events=10, received_events=8, collided_events=2, ds_cts_frames=12,
              senders_per_event={"1": 8, "2": 2}, events_with_ap_overlap=0, events_flag_overlapped=1,
              collided_events_by_partner_class={"rts/sta/edca/VO": 2}, partner_frames_by_class={})
    kpi = dict(rejections=0, actions_applied=actions, decisions=17, vo_mean_us=1.0 + primary / 1e9)
    return dict(
        format=1, task=task, condition=task["condition"], item=task["item"], mode=task["mode"], standard=standard,
        scenario="s", policy=task["item"], seed=task["seed"], episode_us=task["episode_us"], window_us=1_000_000,
        num_windows=18, phase_label="p", fingerprint=fp, primary=dict(metric="x", value_us=primary),
        secondary=dict(group_completion_p95_us=primary, harness_worst_vo_p95_us=primary),
        be=dict(txops_total=10, txops_sta=8, txops_ap=2, rts_events_sta=8, rts_events_ap=2,
                model_success_bytes=be_bytes, data_attempt_airtime_us=5),
        mechanism=dict(ds_cts=ds, ds_cts_transmissions=12, pedca_txop_successes=4, pedca_txop_failures=1),
        kpi=kpi, phase_kpi=dict(kpi, worst_vo_p95_us=primary, be_txops=10), event_summary=dict(x=1),
        measurement=None, input_sha256=None, epoch_payload_sha256=None, final_pedca_params=final_params,
        params_check=params_check, applied_actions=[dict(window=1, action={"kind": "param"})] * actions,
        active=dict(num_active_sta=24), trace=dict(digest_sha256=fp), config_summary=dict(x=1),
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, ds_cts_counts_consistent=True,
                    trace_complete=True))


def write_record(out, task, plan, result, impl="PyPy", rl=None):
    rl = rl if rl is not None else dict(format=1, task_id=task["task_id"], task_key=task["task_key"],
                                        item=task["item"], mode=task["mode"], bins=dict(x=[1, 2]),
                                        fragments=dict(sta_id=[task["seed"]]))
    data = cs.gzip_json_bytes(rl)  # 합성 기록은 fsync 없이 바로 쓴다(시험 속도)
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


PAIR_BY_COND = {p["condition"]: p for p in cf.PAIRS}
#: seed 4–8 항목 − 기준 짝 차이(µs) — C1·C5 재현, C2 방향만, C3 반대, C4 불확정(결정 51)이 되게.
C_DELTAS = {"C1": [-1000.0, -1010.0, -990.0, -1005.0, -995.0], "C2": [300.0, -500.0, 400.0, -600.0, 100.0],
            "C3": [970.0, 960.0, 980.0, 965.0, 975.0], "C4": [500.0, -300.0, 600.0, -400.0, 100.0],
            "C5": [-800.0, -790.0, -810.0, -805.0, -795.0]}


def screen_value(c, item, seed):
    has_be = cs.COMPOSITIONS[c.split("-")[1]][1] > 0
    pair = PAIR_BY_COND.get(c)
    if item == "AGILE-LOW":
        p = 7000.0 + 10 * seed
    elif pair and item == pair["item"]:
        p = 8000.0 + seed
    elif item == cs.M4 or (pair and item == pair["reference"]):
        p = 9000.0 + 7 * seed
    else:
        p = 9500.0 + 11 * seed + len(item)
    b = (1_000_000 + 1000 * seed + 10 * len(item)) if has_be else 0
    return p, b


def new_value(c, item, seed):
    has_be = cs.COMPOSITIONS[c.split("-")[1]][1] > 0
    b = (900_000 + 2000 * seed + 10 * len(item)) if has_be else 0
    if item in ("B-BE5", "B-PA3", "B-0"):
        p = {"B-BE5": 7200.0 + 5 * seed, "B-PA3": 8800.0 + 9 * seed * seed, "B-0": 9050.0 + 3 * seed}[item]
        return p, b
    pair = PAIR_BY_COND.get(c)
    ref = 9000.0 + 7 * seed
    if pair and item == pair["reference"]:
        return ref, b
    if pair and item == pair["item"]:
        return ref + C_DELTAS[pair["pair"]][seed - 4], b - 50_000 * (pair["pair"] == "C1")
    if item == cs.QSRC3:
        return 8500.0 + 2 * seed, b + 400_000
    raise KeyError((c, item, seed))


def build_world(tmp_path, *, control=False):
    """합성 선별(계획·기록·summary45) + 이 러너의 계획·기록. 관문 기록은 선별 기록을 그대로 복제한다."""
    screen_dir = tmp_path / "screen"
    splan = cs.plan_value("1" * 40, cs.source_hashes())
    cs.immutable_json(screen_dir / "plan.json", splan)
    screen_results = {}
    for t in splan["tasks"]:
        if t["kind"] == "compat":
            continue
        p, b = screen_value(t["condition"], t["item"], t["seed"])
        result = fake_result(t, p, b, actions=0 if t["item"] == "AGILE-LOW" else 1)
        write_record(screen_dir / "main", t, splan, result)
        screen_results[(t["condition"], t["item"], t["seed"])] = (t, result)
    conds = [cs.condition_key(c) for c in cs.conditions()]
    best = {c: cs.M4 for c in conds}
    best.update({"16000B-vo4_be12-burst": cs.M6, "160B-vo4_be12-native": cs.M3})
    baseline = dict(best)
    for p in cf.PAIRS:
        best[p["condition"]], baseline[p["condition"]] = p["item"], p["reference"]
    table = {c: {"AGILE-LOW": dict(primary=[screen_value(c, "AGILE-LOW", s)[0] for s in (1, 2, 3)],
                                   be_bytes=[screen_value(c, "AGILE-LOW", s)[1] for s in (1, 2, 3)])} for c in conds}
    s45 = dict(format=1, plan_sha=cs.plan_sha(splan), table=table,
               rule45=dict(final_menu_best={c: dict(item=best[c], mean=1.0, be_bytes_mean=None) for c in conds},
                           baseline={c: dict(item=baseline[c], mean=1.0, be_bytes_mean=None) for c in conds}))
    s45_path = screen_dir / "main" / "summary45" / "summary.json"
    cs.atomic_json(s45_path, s45)
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    for t in plan["tasks"]:
        if t["kind"] == "control" and not control:
            continue
        if t["group"] == "replay":
            st, sres = screen_results[(t["condition"], t["item"], t["seed"])]
            result = dict(copy.deepcopy(sres), task=t)
            srl = cs.read_gzip_json(screen_dir / "main" / "rl_series" / f"{st['task_id']}.json.gz")
            write_record(out, t, plan, result, rl=dict(srl, task_id=t["task_id"], task_key=t["task_key"]))
        elif t["group"] == "recomp":
            st, sres = screen_results[(t["condition"], "AGILE-LOW", t["seed"])]
            result = copy.deepcopy(sres)
            result.update(task=t, item=t["item"], mode=t["mode"], policy=t["item"],
                          applied_actions=[dict(window=1, action={"kind": "scoped"})])
            result["kpi"]["actions_applied"] = result["phase_kpi"]["actions_applied"] = 1
            srl = cs.read_gzip_json(screen_dir / "main" / "rl_series" / f"{st['task_id']}.json.gz")
            write_record(out, t, plan, result, rl=dict(srl, task_id=t["task_id"], task_key=t["task_key"],
                                                       item=t["item"], mode=t["mode"]))
        else:
            p, b = new_value(t["condition"], t["item"], t["seed"])
            write_record(out, t, plan, fake_result(t, p, b))
    # CPython 교차 확인 폴더: 같은 결과, 인터프리터만 CPython
    for tid in plan["subsets"]["cpython-crosscheck"]:
        record = cs.read_json(out / "tasks" / f"{tid}.json")
        rl = cs.read_gzip_json(out / record["rl_series"]["path"])
        write_record(tmp_path / "cpython", record["task"], plan, record["result"], impl="CPython", rl=rl)
    return dict(plan=plan, path=path, out=out, screen_plan=screen_dir / "plan.json", screen_out=screen_dir / "main",
                s45=s45_path, cross=tmp_path / "cross.json", cpython=tmp_path / "cpython")


def full_pipeline(w):
    code, compat = cf.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert (code, compat["status"], compat["compared"]) == (0, "PASS", 8), compat["mismatched"] or compat["errors"]
    code, cross = cf.crosscheck(w["path"], w["out"], w["cpython"], w["cross"])
    assert code == 0 and cross["shared"] == w["plan"]["subsets"]["cpython-crosscheck"]
    return cf.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], crosscheck_path=w["cross"])


@pytest.mark.skipif(not CPYTHON, reason="compat·crosscheck·summarize·audit는 CPython 전용")
def test_end_to_end_summary_classification_and_audit(tmp_path):
    w = build_world(tmp_path)
    value = full_pipeline(w)
    classes = {r["pair"]: r["classification"] for r in value["rows"] if r["part"] == "C"}
    assert classes == {"C1": "재현", "C2": "방향만", "C3": "반대", "C4": "불확정", "C5": "재현"}
    trade = [r for r in value["rows"] if r["part"] == "C-tradeoff"]
    assert [(r["item"], r["reference"]) for r in trade] == [tuple(p) for p in cf.TRADEOFF["pairs"]]
    assert all(r["classification"] is None and r["selection"]["delta"]["n"] == 3 for r in trade)
    assert all(r["classification"] is None for r in value["rows"] if r["part"] == "B")
    c1 = next(r for r in value["rows"] if r.get("pair") == "C1")
    assert c1["delta"]["n"] == 5 and c1["selection"]["delta"]["n"] == 3 and c1["selection_direction"] == "item_lower"
    assert c1["be_delta"]["mean"] == -50_000 and c1["be_ratio"] < 1 and len(c1["be_seed_ratios"]) == 5
    c2 = next(r for r in value["rows"] if r.get("pair") == "C2")
    assert c2["be_ratio"] is None and c2["be_delta"] is None  # VO12·BE0: BE 없음
    rows_b = [r for r in value["rows"] if r["part"] == "B"]
    assert len(rows_b) == 7 * 9 + 2 * 5  # 메뉴 최선이 M4인 조건 둘은 겹치는 쌍을 한 번만
    block = value["part_b"]["160B-vo4_be12-native"]
    assert block["menu_best"]["item"] == cs.M3 and cs.M3 in block["values"]  # 보충 기록에서 읽음
    d = block["decomposition"]
    assert set(d) == set(cf.DECOMP_TERMS)
    a, b5, p3, m4 = (block["values"][k]["primary"] for k in ("AGILE-LOW", "B-BE5", "B-PA3", cs.M4))
    assert d["interaction_vs_m4"]["values"] == [w_ - x - y + z for w_, x, y, z in zip(a, b5, p3, m4)]
    assert value["part_c"]["tradeoff"]["items"][cs.QSRC3]["be_mbps_mean"] > 0
    assert not value["warmup_control_included"]
    summary_dir = w["out"] / "summary"
    md = (summary_dir / "summary.md").read_text()
    assert "불확정" in md and "미분류" not in md and "워밍업" in md and "C4" in md
    assert "기록 없음" in md and "결정 50" in md  # 워밍업 대조가 없으면 결정 50의 미실행으로 드러낸다
    assert (summary_dir / "items.csv").read_text().count("\n") == len(value["rows"]) + 1
    code, report = cf.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    assert report["recomputed_rows"] == len(value["rows"])


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_audit_catches_tampering(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    args = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    summary_path = w["out"] / "summary" / "summary.json"
    pristine = summary_path.read_bytes()

    def audit_kinds():
        code, report = cf.audit(*args)
        return code, {f["kind"] for f in report["findings"]}

    # (가) 요약의 수치 하나
    s = json.loads(pristine)
    s["rows"][0]["delta"]["mean"] += 1.0
    summary_path.write_bytes(cs.canonical(s))
    code, kinds = audit_kinds()
    assert code == 1 and "row" in kinds
    # (나) 분류만 바꾸고 CSV·MD까지 다시 만들어 한 벌로 맞춰도 재계산이 잡는다
    s = json.loads(pristine)
    s.pop("companion_sha256")
    for r in s["rows"]:
        if r.get("pair") == "C4":
            r["classification"] = "방향만"
    cf.write_summary_set(summary_path.parent, s)
    code, kinds = audit_kinds()
    assert code == 1 and kinds == {"classification"}
    # (다) CSV만 바뀜(한 벌이 아님)
    summary_path.write_bytes(pristine)
    s = json.loads(pristine)
    s.pop("companion_sha256")
    cf.write_summary_set(summary_path.parent, s)
    assert audit_kinds()[0] == 0
    csv_path = summary_path.parent / "items.csv"
    csv_path.write_text(csv_path.read_text().replace("재현", "반대", 1))
    code, kinds = audit_kinds()
    assert code == 1 and kinds == {"companion"}
    cf.write_summary_set(summary_path.parent, s)
    # (라) 분해 칸
    s2 = copy.deepcopy(s)
    s2["part_b"]["16000B-vo4_be12-burst"]["decomposition"]["be5_alone_vs_m4"]["ci95"][0] -= 5.0
    cf.write_summary_set(summary_path.parent, s2)
    assert audit_kinds() == (1, {"decomposition"})
    cf.write_summary_set(summary_path.parent, s)
    # (마) 원자료 기록 하나(SHA까지 맞춘 변조) — 요약이 가리키는 SHA와 재계산 둘 다 어긋난다
    tid = w["plan"]["subsets"]["part-c"][0]
    record = cs.read_json(w["out"] / "tasks" / f"{tid}.json")
    record["result"]["primary"]["value_us"] += 500.0
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    code, kinds = audit_kinds()
    assert code == 1 and {"summary", "row"} <= kinds


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_summarize_guards(tmp_path):
    w = build_world(tmp_path)
    full_pipeline(w)
    run = dict(crosscheck_path=w["cross"])
    base = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    # summary45 표가 선별 기록과 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["table"]["16000B-vo12_be12-spread"]["AGILE-LOW"]["primary"][0] += 1.0
    bad45 = tmp_path / "bad45.json"
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="summary45"):
        cf.summarize(*base[:4], bad45, **run)
    # 사전 등록 비교쌍이 선별 결과와 다르면 멈춘다
    s45 = cs.read_json(w["s45"])
    s45["rule45"]["baseline"]["16000B-vo4_be12-spread"]["item"] = cs.M3
    cs.atomic_json(bad45, s45)
    with pytest.raises(ValueError, match="C3"):
        cf.summarize(*base[:4], bad45, **run)
    # 교차 확인이 묶음 일부만 비교했으면(F5) 멈춘다
    cross = cs.read_json(w["cross"])
    cross["shared"] = cross["shared"][:2]
    bad_cross = tmp_path / "bad_cross.json"
    cs.atomic_json(bad_cross, cross)
    with pytest.raises(ValueError, match="교차 확인"):
        cf.summarize(*base, crosscheck_path=bad_cross)
    # 워밍업 대조 묶음이 일부만 있으면 멈춘다
    t = next(x for x in w["plan"]["tasks"] if x["kind"] == "control")
    p, b = new_value(t["condition"], t["item"], t["seed"])
    write_record(w["out"], t, w["plan"], fake_result(t, p, b))
    with pytest.raises(ValueError, match="warmup-control"):
        cf.summarize(*base, **run)
    # compat 뒤 관문 기록이 바뀌면 멈춘다
    (w["out"] / "tasks" / f"{t['task_id']}.json").unlink()
    gate = w["plan"]["subsets"]["gate"][0]
    record = cs.read_json(w["out"] / "tasks" / f"{gate}.json")
    record["runtime"]["wall_s"] = 2.0
    record["result"]["kpi"]["decisions"] = 99
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{gate}.json").write_bytes(cs.canonical(record))
    with pytest.raises(ValueError, match="compat"):
        cf.summarize(*base, **run)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_warmup_control_included_when_complete(tmp_path):
    w = build_world(tmp_path, control=True)
    value = full_pipeline(w)
    assert value["warmup_control_included"] and len(value["control_records"]) == 27
    block = value["part_b"]["16000B-vo12_be12-burst"]
    assert set(block["decomposition"]) == set(cf.DECOMP_TERMS) | set(cf.DECOMP_TERMS_CONTROL)
    assert "B-0" in block["values"]
    assert len([r for r in value["rows"] if r["part"] == "B"]) == 7 * 13 + 2 * 8
    code, report = cf.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    assert code == 0, report["findings"]


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_compat_detects_recomposition_and_replay_mismatch(tmp_path):
    w = build_world(tmp_path)
    gate = w["plan"]["subsets"]["gate"]
    recomp = next(t for t in w["plan"]["tasks"] if t["group"] == "recomp")
    record = cs.read_json(w["out"] / "tasks" / f"{recomp['task_id']}.json")
    record["result"]["fingerprint"] = "f" * 64
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{recomp['task_id']}.json").write_bytes(cs.canonical(record))
    replay = next(t for t in w["plan"]["tasks"] if t["group"] == "replay")
    record = cs.read_json(w["out"] / "tasks" / f"{replay['task_id']}.json")
    record["result"]["be"]["model_success_bytes"] += 1
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{replay['task_id']}.json").write_bytes(cs.canonical(record))
    code, compat = cf.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])
    assert code == 1 and sorted(compat["mismatched"]) == sorted([recomp["task_id"], replay["task_id"]])
    by = {c["task_id"]: c for c in compat["comparisons"]}
    assert by[recomp["task_id"]]["fingerprint_equal"] is False
    assert [m["field"] for m in by[replay["task_id"]]["mismatches"]] == ["result.be.model_success_bytes"]
    assert len(compat["comparisons"]) == len(gate)
    # 관문이 PASS가 아니면 관문 밖 작업을 배정하지 않는다
    assert not cf.gate_passed(w["out"] / "compat.json", w["plan"])
    with pytest.raises(ValueError, match="관문"):
        cf.run_tasks(w["path"], tmp_path / "fresh", workers=0, subset="part-b", compat_path=w["out"] / "compat.json",
                     measure_fn=fake_measure)


def fake_measure(task):
    if task["item"] == "boom":
        raise RuntimeError("boom")
    rl = dict(format=1, task_id=task["task_id"], bins=dict(x=[1, 2]), fragments=dict(sta_id=[1]))
    return fake_result(task, 5000.0 + task["seed"], 1000), rl, dict(episode_wall_s=0.01)


def test_run_gate_guard_resume_and_failures(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="관문"):
        cf.run_tasks(path, out, workers=0, measure_fn=fake_measure)
    calls = []

    def measure(task):
        calls.append(task["task_id"])
        if task["task_id"] == "task-001" and calls.count("task-001") == 1:
            raise RuntimeError("일부러 실패")
        return fake_measure(task)

    summary = cf.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)
    assert summary["done"] == 7 and summary["failed_this_run"] == ["task-001"]
    summary = cf.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure, retry_failed=True)
    assert summary["done"] == 8 and calls.count("task-001") == 2
    record = cs.read_json(out / "tasks" / "task-000.json")
    assert record["runtime"]["source_sha"] == plan["source_sha"] and (out / record["rl_series"]["path"]).is_file()
    # 관문 PASS 보고(이 계획, 관문 전부 같음)가 있으면 나머지를 돌린다
    cs.atomic_json(out / "compat.json", dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
        dict(task_id=tid, equal=True, new_result_sha=cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"])
        for tid in plan["subsets"]["gate"]]))
    assert cf.gate_passed(out / "compat.json", plan) and cf.gate_passed(out / "compat.json", plan, out)
    summary = cf.run_tasks(path, out, workers=0, task_ids="task-008,task-009", measure_fn=measure)
    assert summary["done"] == 2
    # 기록을 손대면 재개가 거부한다
    tampered = cs.read_json(out / "tasks" / "task-008.json")
    tampered["result"]["primary"]["value_us"] = 1.0
    (out / "tasks" / "task-008.json").write_bytes(cs.canonical(tampered))
    with pytest.raises(ValueError, match="SHA"):
        cf.run_tasks(path, out, workers=0, task_ids="task-008", measure_fn=measure)
    (out / "run.lock").write_text("1")
    with pytest.raises(ValueError, match="잠금"):
        cf.run_tasks(path, out, workers=0, subset="gate", measure_fn=measure)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_crosscheck_requires_every_subset_task(tmp_path):
    plan, path = make_plan(tmp_path)
    for name in ("a", "b"):
        cf.run_tasks(path, tmp_path / name, workers=0, subset="cpython-crosscheck", measure_fn=fake_measure,
                     require_gate=False)
    code, value = cf.crosscheck(path, tmp_path / "a", tmp_path / "b", tmp_path / "x.json")
    assert code == 0 and len(value["shared"]) == 3 and value["comparisons"][0]["result_sha_a"]
    tid = plan["subsets"]["cpython-crosscheck"][2]
    (tmp_path / "b" / "tasks" / f"{tid}.json").unlink()
    code, value = cf.crosscheck(path, tmp_path / "a", tmp_path / "b")
    assert code == 1 and value["missing"] == [tid] and not value["mismatched"]


def test_load_plan_rejects_foreign_or_changed_plans(tmp_path):
    plan, path = make_plan(tmp_path)
    assert cf.load_plan(path) == plan
    screen = tmp_path / "screen.json"
    cs.immutable_json(screen, cs.plan_value("0" * 40, {"x": "0" * 64}))
    with pytest.raises(ValueError, match="cwds_followup"):
        cf.load_plan(screen)
    changed = copy.deepcopy(plan)
    changed["design"]["pairs"][0]["reference"] = cs.M3
    other = tmp_path / "changed.json"
    cs.immutable_json(other, changed)
    with pytest.raises(ValueError, match="설계"):
        cf.load_plan(other)


# ----------------------------------------------------------------------
# 6. 깨뜨리기 검증(2026-11-05)에서 고정한 것 — 결정 50·51, 실효 파라미터 탐침, 관문·감사 보강
# ----------------------------------------------------------------------
@pytest.mark.parametrize("selection, values, label", [
    (-1000.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "재현"),     # 같은 방향, CI95 0 밖
    (-1000.0, [-900.0, 400.0, -1100.0, 300.0, -50.0], "방향만"),        # 같은 방향, CI95 0 포함
    (-1000.0, [900.0, -400.0, 1100.0, -300.0, 50.0], "불확정"),         # 반대 방향, CI95 0 포함
    (-1000.0, [500.0, -300.0, 600.0, -400.0, -400.0], "불확정"),        # 평균 차이 정확히 0
    (0.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "불확정"),      # 선택 단계 평균 차이 정확히 0
    (-1000.0, [900.0, 1000.0, 1100.0, 950.0, 1050.0], "반대"),          # 반대 방향, CI95 0 밖
    (1000.0, [-900.0, -1000.0, -1100.0, -950.0, -1050.0], "반대"),
])
def test_decision51_four_labels_cover_every_case(selection, values, label):
    """결정 51: 네 칸(재현·방향만·불확정·반대), 평균 차이가 정확히 0인 경우 포함. 감사의 따로 짠 분류도 같다."""
    e = cf.estimate(values)
    if values == [500.0, -300.0, 600.0, -400.0, -400.0]:
        assert e["mean"] == 0.0  # 정확히 0 — 방향이 없다
    assert cf.classify(selection, e) == label
    assert cf._a_class(selection, e["ci95"][0], e["mean"], e["ci95"][1]) == label
    assert cf.CLASSES == ("재현", "방향만", "불확정", "반대")
    design = cf.design("v2")["classification"]
    assert design["labels"] == list(cf.CLASSES) and "미분류" not in json.dumps(design, ensure_ascii=False)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_exact_zero_mean_pair_is_undetermined_end_to_end(tmp_path, monkeypatch):
    """C4의 seed 4–8 평균 차이가 정확히 0이면 요약·CSV·MD·감사가 모두 '불확정'(결정 51)."""
    monkeypatch.setitem(C_DELTAS, "C4", [500.0, -300.0, 600.0, -400.0, -400.0])
    w = build_world(tmp_path)
    value = full_pipeline(w)
    c4 = next(r for r in value["rows"] if r.get("pair") == "C4")
    assert c4["delta"]["mean"] == 0.0 and c4["classification"] == "불확정"
    code, report = cf.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    assert code == 0, report["findings"]
    assert "불확정 2" not in (w["out"] / "summary" / "summary.md").read_text()  # C4 하나만
    assert "불확정 1" in (w["out"] / "summary" / "summary.md").read_text()


def test_all_conditions_agile_low_and_default_configs_match_the_b_definitions():
    """9조건 전부(관문 재조합은 2조건만 돈다): 설정 단계 AGILE LOW의 P-EDCA 나머지 다섯 필드 = M4, 기본 설정 = M4,
    AP는 `ap_edca`(자기 뷰), 두 설정의 EDCA는 AIFSN VO·BE 말고 같다 — 1 s 행동의 여섯 필드가 AIFSN 말고는 아무것도
    바꾸지 않고, B-BE5-PA3 = AGILE-LOW라는 재조합 논리가 9조건 모두에 선다."""
    import dataclasses

    for task in (t for t in cf.enumerate_tasks("v2") if t["group"] == "decomp" and t["item"] == "B-BE5" and t["seed"] == 1):
        low = cf.build_scenario_b(task).build(1)
        default = cs.build_scenario(dict(task, mode="param", item=cs.M4)).build(1)
        (bl,), (bd,) = low.bss, default.bss
        six = {k: getattr(bl.pedca, k) for k in cf.M4_PEDCA}
        assert six == dict(cf.M4_PEDCA, aifsn=3) and bl.pedca.dsr_min == 0 and bl.pedca.legacy_ds_slot_aifsn
        assert {k: getattr(bd.pedca, k) for k in cf.M4_PEDCA} == cf.M4_PEDCA and not bd.pedca.legacy_ds_slot_aifsn
        assert bl.ap_edca is not None and bd.ap_edca is not None, task["condition"]
        assert {ac: bl.edca.aifsn[ac] for ac in ("VO", "BE")} == {ac: bl.ap_edca.aifsn[ac] for ac in ("VO", "BE")} \
            == cf.B_WARMUP["edca_aifsn"]
        for name in ("aifsn", "cwmin", "cwmax", "txop_limit", "msdu_lifetime_us"):
            for edca_l, edca_d in ((bl.edca, bd.edca), (bl.ap_edca, bd.ap_edca)):
                got, want = dict(getattr(edca_l, name)), dict(getattr(edca_d, name))
                if name == "aifsn":
                    got.pop("VO"), got.pop("BE"), want.pop("VO"), want.pop("BE")
                assert got == want, (task["condition"], name)
        other = {f.name for f in dataclasses.fields(bl.pedca)} - set(cf.M4_PEDCA) - {"legacy_ds_slot_aifsn"}
        assert {k: getattr(bl.pedca, k) for k in other} == {k: getattr(bd.pedca, k) for k in other}


@pytest.mark.parametrize("name", ["b-be5-16k", "b-pa3-160"])
def test_scoped_action_does_not_leak_into_cw_txop_or_other_acs(name):
    """측정 구간 모든 창: BSS EDCA의 CW·TXOP·수명·VI/BK AIFSN과 AP 뷰의 AIFSN 밖 필드가 설정 단계 값 그대로."""
    from pedca_sim.harness.result import jsonable

    task = SMOKE[name]
    scenario, ep, captured, action = run_b_episode(task)
    (bss,) = scenario.build(task["seed"]).bss
    for d in (d for d in ep.decisions if d["decided"]):
        view = d["info"]["bss_params"][0]
        for key in ("cwmin", "cwmax", "txop_limit", "msdu_lifetime_us"):
            assert view[key] == jsonable(dict(getattr(bss.edca, key))), key
        assert {ac: view["aifsn"][ac] for ac in ("VI", "BK")} == {ac: bss.edca.aifsn[ac] for ac in ("VI", "BK")}
        (ap,) = d["info"]["sta_params"]
        assert set(ap) == {"sta_id", "bss_id", "edca"}  # AP는 P-EDCA 사본을 갖지 않는다(행동이 닿지 않음)
        for key in ("cwmin", "cwmax", "txop_limit", "msdu_lifetime_us"):
            assert ap["edca"][key] == jsonable(dict(getattr(bss.ap_edca, key))), key


def test_probe_check_catches_a_broken_ap_part(monkeypatch):
    """탐침: AP STA 범위 행동을 빼거나(AP BE가 AGILE 5에 남음) 다른 STA에 주면 B 측정이 실행을 거부한다.
    B-BE5에서는 AP 몫을 빼도 AP 값이 정의(BE 5)와 같으므로 통과하는 것이 맞다."""
    original = cf.b_action

    def without_ap(item):
        action = original(item)
        action.pop("sta")
        return action

    def wrong_sta(item):
        action = original(item)
        action["sta"] = {1: action["sta"][cf.AP_ID]}
        return action

    task = SMOKE["b-pa3-160"]
    monkeypatch.setattr(cf, "b_action", without_ap)
    with pytest.raises(ValueError, match="AP EDCA AIFSN"):
        cf.measure(task)
    monkeypatch.setattr(cf, "b_action", wrong_sta)
    with pytest.raises(ValueError, match="자기 뷰"):
        cf.measure(task)
    monkeypatch.setattr(cf, "b_action", without_ap)
    result, _rl, _t = cf.measure(SMOKE["b-be5-16k"])
    assert result["params_check"]["ap_edca_aifsn"] == {"VO": 2, "BE": 5}


def test_seeds_4_to_8_streams_are_disjoint_from_seeds_1_to_3():
    """seed 4–8의 난수 스트림은 seed 1–3과 겹치지 않는다(master seed·이름·STA를 SHA-256으로 섞는다 — seed + STA 같은
    더하기 유도였다면 seed 4 STA 1 = seed 1 STA 4가 됐다). 16000 B 입력 레코드도 서로 다르다."""
    from experiments.burst_spread_inputs import input_records
    from pedca_sim.rng import derive_seed

    labels = [("traffic", s) for s in range(13)] + [("mac", s, ac) for s in range(13) for ac in ("VO", "BE")] \
        + [("pedca", s) for s in range(13)] + [("txop", s) for s in range(13)] + [("order",), ("topology",)]
    old = {derive_seed(m, *lab) for m in cf.SEEDS_B for lab in labels}
    new = {derive_seed(m, *lab) for m in cf.SEEDS_C for lab in labels}
    assert len(old) == 3 * len(labels) and len(new) == 5 * len(labels) and not old & new
    first = {s: input_records(s, 12, "spread", episode_us=2_000_000, warmup_us=1_000_000)[:20] for s in (1, 4)}
    assert first[1] != first[4]


def test_warmup_control_is_gated_like_the_default_tasks(tmp_path):
    """결정 50: `run --subset warmup-control`도 관문 compat PASS 뒤에만 배정된다(B·C와 같다)."""
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="관문"):
        cf.run_tasks(path, out, workers=0, subset="warmup-control", measure_fn=fake_measure)
    cf.run_tasks(path, out, workers=0, subset="gate", measure_fn=fake_measure)
    gate = plan["subsets"]["gate"]
    shas = {tid: cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"] for tid in gate}
    cs.atomic_json(out / "compat.json", dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
        dict(task_id=tid, equal=True, new_result_sha=shas[tid]) for tid in gate]))
    ids = plan["subsets"]["warmup-control"][:2]
    assert cf.run_tasks(path, out, workers=0, task_ids=",".join(ids), measure_fn=fake_measure)["done"] == 2


def test_gate_rejects_other_plan_incomplete_and_foreign_folder_reports(tmp_path):
    plan, path = make_plan(tmp_path)
    out = tmp_path / "run"
    cf.run_tasks(path, out, workers=0, subset="gate", measure_fn=fake_measure)
    gate = plan["subsets"]["gate"]
    shas = {tid: cs.read_json(out / "tasks" / f"{tid}.json")["result_sha"] for tid in gate}

    def report(**change):
        value = dict(status="PASS", plan_sha=cs.plan_sha(plan), comparisons=[
            dict(task_id=tid, equal=True, new_result_sha=shas[tid]) for tid in gate])
        value.update(change)
        target = tmp_path / f"compat-{len(list(tmp_path.glob('compat-*')))}.json"
        cs.atomic_json(target, value)
        return target

    assert cf.gate_passed(report(), plan, out)
    assert not cf.gate_passed(report(plan_sha="0" * 64), plan, out)                     # 다른 계획
    assert not cf.gate_passed(report(status="INCOMPLETE"), plan, out)                   # 기록이 다 없음
    assert not cf.gate_passed(report(comparisons=[dict(task_id=gate[0], equal=True)]), plan, out)  # 일부만
    foreign = report(comparisons=[dict(task_id=tid, equal=True, new_result_sha="f" * 64) for tid in gate])
    assert cf.gate_passed(foreign, plan, tmp_path / "cpython")  # 관문 기록이 없는 폴더(CPython 교차 확인)는 통과
    assert not cf.gate_passed(foreign, plan, out)                # 이 폴더의 관문 기록과 다른 보고는 거부
    with pytest.raises(ValueError, match="관문"):
        cf.run_tasks(path, out, workers=0, subset="part-c", measure_fn=fake_measure, compat_path=foreign)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_audit_catches_duplicate_rows_and_unchecked_columns(tmp_path):
    """깨뜨리기 발견: 같은 열쇠의 행을 하나 더 넣거나(MD는 첫 행을 보여 줌), CSV·MD에만 찍히는 칸(항목 CI, BE 바이트
    평균, BE 시도, DS-CTS, 맞바꿈 표의 seed 1–3 값)을 바꾸고 한 벌로 다시 써도 감사가 잡아야 한다."""
    w = build_world(tmp_path, control=True)
    full_pipeline(w)
    args = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    summary_path = w["out"] / "summary" / "summary.json"
    pristine = json.loads(summary_path.read_bytes())
    pristine.pop("companion_sha256")

    def tampered(mutate):
        s = copy.deepcopy(pristine)
        mutate(s)
        cf.write_summary_set(summary_path.parent, s)
        code, report = cf.audit(*args)
        cf.write_summary_set(summary_path.parent, pristine)
        return code, {f["kind"] for f in report["findings"]}

    def duplicate(s):
        bogus = copy.deepcopy(s["rows"][0])
        bogus["delta"]["mean"] += 777.0
        s["rows"].insert(0, bogus)
    assert tampered(duplicate) == (1, {"rows"})
    for mutate in (lambda s: s["rows"][3]["item_estimate"]["ci95"].__setitem__(0, -1.0),
                   lambda s: s["rows"][3].__setitem__("be_item_mean", 1),
                   lambda s: s["rows"][3].__setitem__("be_txops_item_mean", 1.5),
                   lambda s: s["rows"][3].__setitem__("ds_cts_received_events_item_mean", 0.5),
                   lambda s: s["rows"][-1]["selection"].__setitem__("gain_pct", 99.0),
                   lambda s: s["rows"][3].__setitem__("warmup_item", "default")):
        assert tampered(mutate) == (1, {"row"})
    trade = cs.QSRC3
    assert tampered(lambda s: s["part_c"]["tradeoff"]["items"][trade].__setitem__(
        "selection_be_mbps_mean", 1.0)) == (1, {"tradeoff"})
    assert tampered(lambda s: s["part_b"]["160B-vo12_be0-native"].__setitem__("has_be", True)) == (1, {"values"})
    assert cf.audit(*args)[0] == 0
    # 기록 쪽: B 기록의 실효 파라미터 요약이 설계와 다르면(SHA까지 맞춘 변조) 감사가 잡는다
    tid = w["plan"]["subsets"]["part-b"][0]
    record = cs.read_json(w["out"] / "tasks" / f"{tid}.json")
    record["result"]["params_check"]["ap_edca_aifsn"] = {"VO": 2, "BE": 3 if record["task"]["item"] == "B-BE5" else 5}
    record["result_sha"] = cs.sha(cs.canonical(record["result"]))
    (w["out"] / "tasks" / f"{tid}.json").write_bytes(cs.canonical(record))
    code, report = cf.audit(*args)
    assert code == 1 and "params" in {f["kind"] for f in report["findings"]}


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
    full_pipeline(w)  # 대표 보고 자리에 이 세계의 PASS 교차 확인 보고를 쓴다
    skip = _skip_record(tmp_path, w["path"], w["cross"])
    value = cf.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], crosscheck_path=skip)
    cross = value["provenance"]["crosscheck"]
    assert cross["status"] == "SKIPPED" and cross["reason"] == REASON_SKIP and cross["interpreters"] == []
    assert f"생략(이유: {REASON_SKIP}" in (w["out"] / "summary" / "summary.md").read_text()
    code, report = cf.audit(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    bad = _skip_record(tmp_path, _other_plan(tmp_path, w["path"]), w["cross"], "bad.json")
    with pytest.raises(ValueError, match="이 계획"):
        cf.summarize(w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"], crosscheck_path=bad)


# ----------------------------------------------------------------------
# 표준 타이밍 재실행 4-5 — 메뉴 최선이 선별이 재사용한 기준 항목(16000 B M3, 실험 E·F 요약 기록)인 조건
# (메뉴 v3 재선별에서 16000B-vo4_be12-burst의 메뉴 최선 = 기준 최선 = M3였고, 예전 summarize는 선별 새 기록만 읽어 멈췄다)
# ----------------------------------------------------------------------
EF_COND = "16000B-vo4_be12-burst"


def ef_world(tmp_path):
    """`build_world` + 그 조건의 메뉴 최선을 M3로: E·F 요약(M3 seed 1–3, 걸러져야 하는 비호환·고정 BE 기록 포함),
    선별 compat 보고의 재사용 출처, summary45 표(be_txops까지)·item_sources — 선별 러너가 실제로 남기는 모양."""
    w = build_world(tmp_path)
    cond = cf._conditions()[EF_COND]
    ef = dict(plan_sha="e" * 64, production_complete=True, records=[])
    sources, cell = [], dict(primary=[], be_bytes=[], be_txops=[])
    for s in cf.SEEDS_B:
        p, b = screen_value(EF_COND, cs.M3, s)
        result = dict(fingerprint=cs.sha(f"ef{s}".encode()), measurement=dict(worst_sta_fragment_p95_us=p),
                      event_summary=dict(be=dict(sta=dict(model_success_bytes=b // 2),
                                                 ap=dict(model_success_bytes=b - b // 2)),
                                         sources={f"BE_{r}_pedca{q}": dict(rts_attempts=10 * s + q + (r == "ap"))
                                                  for r in ("sta", "ap") for q in (0, 1)}))
        task = dict(task_id=f"ef-{s}", composition=cond["composition"], arrival=cond["arrival"], candidate=cs.M3,
                    seed=s, be_mode="random", legacy=False)
        ef["records"].append(dict(task=task, result=result, result_sha=cs.sha(cs.canonical(result))))
        for extra in (dict(task, legacy=True, task_id=f"legacy-{s}"), dict(task, be_mode="fixed", task_id=f"fixed-{s}")):
            bogus = dict(result, measurement=dict(worst_sta_fragment_p95_us=1.0))
            ef["records"].append(dict(task=extra, result=bogus, result_sha=cs.sha(cs.canonical(bogus))))
        sources.append(dict(kind="reused_ef", task_id=task["task_id"], fingerprint=result["fingerprint"]))
        cell["primary"].append(p)
        cell["be_bytes"].append(b)
        cell["be_txops"].append(cs.ef_be_txops(result))
    ef_path = tmp_path / "ef" / "summary.json"
    ef_path.parent.mkdir(parents=True)
    ef_path.write_bytes(json.dumps(ef).encode())
    splan = cs.read_json(w["screen_plan"])
    by_id = {r["task"]["task_id"]: r for r in ef["records"]}
    cs.atomic_json(w["screen_out"] / "compat.json", dict(
        status="PASS", plan_sha=cs.plan_sha(splan), reuse_sources=dict(
            ef_summary=dict(sha256=cs.sha(ef_path.read_bytes())),
            ef_records_result_sha={f"{EF_COND}|{cs.M3}|{s}": by_id[f"ef-{s}"]["result_sha"] for s in cf.SEEDS_B})))
    s45 = cs.read_json(w["s45"])
    s45["table"][EF_COND][cs.M3] = cell
    s45["item_sources"] = {EF_COND: {cs.M3: sources}}
    for key in ("final_menu_best", "baseline"):
        s45["rule45"][key][EF_COND]["item"] = cs.M3
    cs.atomic_json(w["s45"], s45)
    return dict(w, ef=ef_path, ef_value=ef, cell=cell)


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_menu_best_reused_baseline_reads_ef_summary(tmp_path):
    w = ef_world(tmp_path)
    args = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    # 예전처럼 선별 새 기록만 읽으면 멈춘다 — 멈춤 문구가 무엇을 줄지 알려 준다
    with pytest.raises(ValueError, match="--ef-summary"):
        full_pipeline(w)
    value = cf.summarize(*args, crosscheck_path=w["cross"], ef_summary=w["ef"])
    block = value["part_b"][EF_COND]
    assert block["menu_best"]["item"] == cs.M3
    m3 = block["values"][cs.M3]
    assert m3 == dict(seeds=[1, 2, 3], primary=w["cell"]["primary"], be_bytes=w["cell"]["be_bytes"],
                      be_txops=w["cell"]["be_txops"], ds_cts_events=None, ds_cts_received_events=None,
                      source=cf.SOURCE_EF_REUSE)
    # 선별 새 기록 값 열에는 출처 표시가 없다(13 µs 출력과 같은 모양)
    assert all("source" not in v for c, b in value["part_b"].items() for k, v in b["values"].items()
               if (c, k) != (EF_COND, cs.M3))
    rows = [r for r in value["rows"] if r["condition"] == EF_COND and r["part"] == "B"]
    vs_m3 = [r for r in rows if r["reference"] == cs.M3]
    assert {r["item"] for r in vs_m3} == {"B-BE5", "B-PA3", "AGILE-LOW", cs.M4}
    assert not [r for r in rows if r["item"] == cs.M3]  # M3은 기준으로만 쓰인다 — DS-CTS 칸(항목 쪽)에 닿지 않는다
    for r in vs_m3:
        assert r["reference_estimate"]["values"] == w["cell"]["primary"]
        assert r["be_txops_reference_mean"] == sum(w["cell"]["be_txops"]) / 3
    assert all(r["ds_cts_events_item_mean"] is not None for r in value["rows"])
    assert [e["key"] for e in value["ef_records"]] == [f"{EF_COND}|{cs.M3}|{s}" for s in (1, 2, 3)]
    prov = value["provenance"]
    assert prov["ef_summary_sha256"] == cs.sha(w["ef"].read_bytes())
    assert prov["screen_compat_sha256"] == cs.file_sha(w["screen_out"] / "compat.json")
    md = (w["out"] / "summary" / "summary.md").read_text()
    assert "선별이 실험 E·F 요약 기록을 재사용한 값" in md and f"B {EF_COND} M3" in md
    code, report = cf.audit(*args, ef_summary=w["ef"])
    assert (code, report["status"]) == (0, "PASS"), report["findings"]
    # 감사에 --ef-summary가 없으면 FAIL(재사용 값을 다시 계산할 수 없다)
    code, report = cf.audit(*args, report=tmp_path / "a.json")
    assert code == 1 and {"provenance", "missing_value"} <= {f["kind"] for f in report["findings"]}


def test_comparison_row_carries_missing_ds_cts_as_none():
    """값 열에 DS-CTS 칸이 없으면(E·F 재사용) 행의 DS-CTS 평균은 None — 0이나 다른 값으로 채우지 않는다."""
    vi = dict(seeds=[1, 2, 3], primary=[1.0, 2.0, 3.0], be_bytes=[1, 2, 3], be_txops=[1, 1, 1],
              ds_cts_events=None, ds_cts_received_events=None, source=cf.SOURCE_EF_REUSE)
    vr = dict(vi, primary=[2.0, 3.0, 4.0], ds_cts_events=[1, 2, 3], ds_cts_received_events=[1, 1, 1])
    vr.pop("source")
    row = cf.comparison_row("B", EF_COND, cs.M3, cs.M4, vi, vr, True)
    assert row["ds_cts_events_item_mean"] is None and row["ds_cts_received_events_item_mean"] is None
    assert row["delta"]["mean"] == -1.0
    line = cf.csv_text([row]).splitlines()[1].split(",")
    cols = list(cf.CSV_COLUMNS)
    assert line[cols.index("ds_cts_events_item_mean")] == "" and line[cols.index("ds_cts_received_events_item_mean")] == ""


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_reused_baseline_guards_and_audit_tampering(tmp_path):
    w = ef_world(tmp_path)
    args = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    run = dict(crosscheck_path=w["cross"], ef_summary=w["ef"])
    assert cf.run_compat(w["path"], w["out"], w["screen_plan"], w["screen_out"])[0] == 0
    assert cf.crosscheck(w["path"], w["out"], w["cpython"], w["cross"])[0] == 0
    s45_good = cs.read_json(w["s45"])

    def with_s45(mutate):
        s45 = copy.deepcopy(s45_good)
        mutate(s45)
        bad = tmp_path / "bad45.json"
        cs.atomic_json(bad, s45)
        return bad

    def bump(field):
        def mutate(s):
            s["table"][EF_COND][cs.M3][field][1] += 1
        return mutate
    # summary45 표의 seed 값(주 지표·BE 바이트·BE 시도)이 E·F 기록과 하나라도 다르면 멈춘다
    for field in ("primary", "be_bytes", "be_txops"):
        with pytest.raises(ValueError, match="summary45 표와 E·F"):
            cf.summarize(*args[:4], with_s45(bump(field)), **run)
    # item_sources의 task id·지문이 다르면 멈춘다
    bad = with_s45(lambda s: s["item_sources"][EF_COND][cs.M3][0].__setitem__("fingerprint", "0" * 64))
    with pytest.raises(ValueError, match="item_sources"):
        cf.summarize(*args[:4], bad, **run)
    # 선별 compat의 재사용 출처(E·F 파일 SHA·기록 SHA)·상태가 다르면 멈춘다
    other_ef = tmp_path / "ef2.json"
    other_ef.write_bytes(w["ef"].read_bytes() + b" ")
    with pytest.raises(ValueError, match="E·F summary.json SHA"):
        cf.summarize(*args, crosscheck_path=w["cross"], ef_summary=other_ef)
    compat = cs.read_json(w["screen_out"] / "compat.json")
    compat["reuse_sources"]["ef_records_result_sha"][f"{EF_COND}|{cs.M3}|2"] = "0" * 64
    bad_compat = tmp_path / "screen_compat.json"
    cs.atomic_json(bad_compat, compat)
    with pytest.raises(ValueError, match="재사용 출처"):
        cf.summarize(*args, **run, screen_compat_path=bad_compat)
    compat.update(status="FAIL")
    cs.atomic_json(bad_compat, compat)
    with pytest.raises(ValueError, match="PASS"):
        cf.summarize(*args, **run, screen_compat_path=bad_compat)
    # 감사: 재사용 값·출처 표시·목록을 바꾸고 한 벌로 다시 써도 잡는다
    cf.summarize(*args, **run)
    summary_path = w["out"] / "summary" / "summary.json"
    pristine = json.loads(summary_path.read_bytes())
    pristine.pop("companion_sha256")

    def tampered(mutate):
        s = copy.deepcopy(pristine)
        mutate(s)
        cf.write_summary_set(summary_path.parent, s)
        code, report = cf.audit(*args, ef_summary=w["ef"])
        cf.write_summary_set(summary_path.parent, pristine)
        return code, {f["kind"] for f in report["findings"]}

    def m3(s):
        return s["part_b"][EF_COND]["values"][cs.M3]
    assert tampered(lambda s: m3(s).pop("source")) == (1, {"values"})
    assert tampered(lambda s: m3(s).__setitem__("ds_cts_events", [0, 0, 0])) == (1, {"values"})
    assert tampered(lambda s: s["part_b"][EF_COND]["values"][cs.M4].__setitem__("source", "ef_reuse")) == (1, {"values"})
    assert tampered(lambda s: s["ef_records"].pop()) == (1, {"ef_record"})
    assert tampered(lambda s: s["provenance"].__setitem__("ef_summary_sha256", "0" * 64)) == (1, {"provenance"})
    assert cf.audit(*args, ef_summary=w["ef"])[0] == 0
    # 감사 입력: E·F 기록 값이 summary45 표와 다르면(그 E·F 파일로 요약도 다시 만든 경우까지) 감사가 잡는다
    ef = copy.deepcopy(w["ef_value"])
    ef["records"][0]["result"]["measurement"]["worst_sta_fragment_p95_us"] += 3.0
    ef["records"][0]["result_sha"] = cs.sha(cs.canonical(ef["records"][0]["result"]))
    w["ef"].write_bytes(json.dumps(ef).encode())
    code, report = cf.audit(*args, ef_summary=w["ef"])
    assert code == 1 and "ef_record" in {f["kind"] for f in report["findings"]}


def test_audit_task_counts_follow_the_menu():
    """audit의 작업 수 확인이 메뉴 판을 따른다(메뉴 v3 계획 = 본실험 89, v2 = 109) — 예전 감사는 109로 고정돼 v3 계획을 FAIL로 냈다."""
    for menu, want in cf.AUDIT_TASK_COUNTS.items():
        kinds = [t["kind"] for t in cf.enumerate_tasks(menu)]
        assert (kinds.count("check"), kinds.count("production"), kinds.count("control")) == want


BEFORE_FIX = "1242d88"  # 재사용 출처 읽기가 생기기 전 러너(표준 타이밍 재실행 B2 재시작 시점의 main)


def _old_module(tmp_path):
    """고치기 전 러너를 git에서 꺼내 모듈로 올린다(tmp 폴더에서, sys.path는 되돌린다) — 꺼낼 수 없으면 건너뛴다."""
    import importlib.util
    try:
        source = subprocess.run(("git", "show", f"{BEFORE_FIX}:experiments/cwds_followup.py"), cwd=REPO,
                                check=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"git에서 {BEFORE_FIX}의 러너를 꺼낼 수 없다")
    path = tmp_path / "old" / "cwds_followup_before_fix.py"
    path.parent.mkdir()
    path.write_bytes(source)
    saved = list(sys.path)
    try:
        spec = importlib.util.spec_from_file_location("cwds_followup_before_fix", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


@pytest.mark.skipif(not CPYTHON, reason="CPython 전용")
def test_summary_without_reuse_is_byte_identical_to_the_runner_before_the_fix(tmp_path):
    """재사용 값이 필요 없는 요약(13 µs 체인 모양, --ef-summary 없음)은 고치기 전 러너와 같다 — JSON은 러너 판 표시인
    `provenance.module_sha` 하나만 다르고, CSV·MD는 바이트가 같다."""
    old = _old_module(tmp_path)
    w = build_world(tmp_path, control=True)
    full_pipeline(w)
    args = (w["path"], w["out"], w["screen_plan"], w["screen_out"], w["s45"])
    old.summarize(*args, crosscheck_path=w["cross"], summary_dir=tmp_path / "before")
    new_dir, old_dir = w["out"] / "summary", tmp_path / "before"
    a, b = (json.loads((d / "summary.json").read_bytes()) for d in (new_dir, old_dir))
    assert a["provenance"].pop("module_sha") != b["provenance"].pop("module_sha")
    assert a == b
    for name in ("items.csv", "summary.md"):
        assert (new_dir / name).read_bytes() == (old_dir / name).read_bytes()
    assert cf.audit(*args)[0] == 0
