"""experiments/eval_menu_rl_s3_tr.py·tr38838_capture.py — 결정 71·102 2단계 RL·규칙 평가 러너와 "응용 모델 일반화" 요약·audit의 회귀 검사.

1. 재바인딩(`eval_menu_rl_s3` 코드 객체 그대로)·measure 사본(줄 묶음 정확히 한 번)·규칙 항목 출처(기본값 없음)·규칙 (가) 읽기
2. 계획 모양(관문 4, RL 60, 규칙 출처 × 20, 교차 확인), 학습·평가 트래픽, 트래픽 혼합 거부
3. 감사의 독립 재생성 = `tr38838_inputs.input_data`(S3a·S3b·지터 끔/켬), 감사의 프레임 재계산 = `tr38838_metrics.frame_metrics`(폐기·큐·늦음 포함)
4. 전 과정(합성 기록, 짧은 시간 축 3 s): 3GPP S3 상한 → RL·규칙 → 응용 모델 일반화 요약 → audit, 변조·혼합 검출
5. 짧은 실제 실행(6 s): 16000 B 관문 경로 = 원래 RL 경로, 3GPP RL 경로(500 ms) = 3GPP S3 상한 사본(1 s)의 관문 대조, 끔 아닌 높은 수 항목 규칙
"""
from __future__ import annotations

import contextlib
import copy
import importlib
import inspect
import json
import random
import shutil
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import rl_capture as rc
from experiments import s3_tr38838 as st
from experiments import tr38838_capture as tc
from experiments import tr38838_inputs as tri
from experiments import tr38838_metrics as trm

s3t = importlib.import_module("test_s3_tr38838")  # 합성 3GPP S3 상한 전 과정(그 시험 파일의 것을 그대로 쓴다)


@contextlib.contextmanager
def synthetic_k15(menu_name: str = ev.LEGACY_MENU_NAME):
    """합성 계획의 K15 폴더 이름 `"k15"`(없는 폴더)를 `menu_name` 메뉴로 읽게 한다 — `eval_menu_rl_s3.k15_menu_name`은 계획 없는
    폴더를 13 µs 메뉴로 넘기지 않고 거부한다(메뉴 v3 커밋 적대적 검토 N5). 다른 폴더는 그대로 읽는다."""
    real = ev.k15_menu_name
    ev.k15_menu_name = lambda k15_dir: menu_name if str(k15_dir) == "k15" else real(k15_dir)
    try:
        yield
    finally:
        ev.k15_menu_name = real

OFF = st.OFF
M2, M4, M6 = st.m.M2, cs.M4, cs.M6
BE5 = st.m.BE5_SUFFIX


# ----------------------------------------------------------------------
# 1. 재바인딩·사본·규칙 항목
# ----------------------------------------------------------------------
def test_rebound_functions_are_original_code_objects():
    for name, rebound in et.REBOUND_RUNNER.items():
        fn, orig = getattr(et, name), getattr(ev, name)
        assert fn.__code__ is orig.__code__, name
        for key in rebound:
            if key == "__file__":
                assert fn.__globals__[key] == str(Path(et.__file__).resolve())
            else:
                assert fn.__globals__[key] is getattr(et, key), (name, key)
        assert all(fn.__globals__[k] is v for k, v in vars(ev).items() if k not in rebound), name
    assert vars(ev)["run"].__globals__["__file__"] == ev.__file__  # 원래 러너는 그대로


def test_measure_copy_changes_only_the_listed_lines():
    text = "".join(inspect.getsourcelines(ev.measure)[0])
    want = text
    for old, new in et.MEASURE_REPLACEMENTS:
        assert text.count(old) == 1 and new != old
        assert "TRAFFIC_TR38838M1" in new or "_traffic_samples" in new
        want = want.replace(old, new)
    assert et.measure_source()[0] == want
    g = et.measure.__globals__
    assert et.measure.__code__.co_filename == ev.__file__
    assert g["build_scenario"] is et.build_scenario and g["policy_spec"] is et.policy_spec
    assert g["_traffic_transition"] is st._traffic_transition and g["_traffic_flow_info"] is st._traffic_flow_info
    assert vars(ev)["measure"].__globals__ is vars(ev) and "TRAFFIC_TR38838M1" not in vars(ev)
    with pytest.raises(RuntimeError, match="정확히 한 번"):
        st.derive_source(text.replace("    records, partial_groups = sm._input_data(seed, layout, episode_us)\n",
                                      "    records, partial_groups = sm._input_data(seed, layout, episode_us)  # x\n"),
                         et.MEASURE_REPLACEMENTS)


def test_rule_items_have_no_default():
    for bad in (None, "", " ", "tr38838,none", "x", "tr38838,tr38838"):
        with pytest.raises(ValueError):
            et.parse_rule_items(bad)
    assert et.parse_rule_items("none") == []
    assert et.parse_rule_items("spread16000,tr38838") == ["tr38838", "spread16000"]
    assert et.parse_rule_items("spread16000") == ["spread16000"]


def _index(be_vo4, vo12_be12, vo12_be0, og_vo4=None):
    def scheds(vo4):
        return {"S3a": {"P2": [vo4, vo12_be12, vo4]}, "S3b": {"P2": [vo12_be12, vo12_be0, vo12_be12]}}

    return dict(schedules={"beguard": scheds(be_vo4), "original": scheds(og_vo4 or be_vo4)})


def _item(low, high, other, *, off=frozenset({OFF})):
    return dict(on_label=low, off_label=high, high_is_off=high in off, low_is_off=low in off, fixed_item=low == high,
                high_composition="vo12_be12", vo12_items=dict(vo12_be12=high, vo12_be0=other), vo12_items_differ=high != other)


def test_tr_rule_items_reading():
    """결정 111: 낮은 수 = VO4·BE12 항목(끔이어도), 높은 수 = VO12·BE12 항목(VO12·BE0와 달라도), 같으면 고정 항목 — 거부하지 않는다."""
    items = et.tr_rule_items(_index(M6 + BE5, OFF, OFF, M2 + BE5))
    assert items == {"beguard": _item(M6 + BE5, OFF, OFF), "original": _item(M2 + BE5, OFF, OFF)}
    assert all(et.is_decision106_shape(v) and not et.rule_is_fixed(v) for v in items.values())
    gen = et.tr_rule_items(_index(M6 + BE5, M4, M4))
    assert gen["beguard"] == _item(M6 + BE5, M4, M4) and not et.is_decision106_shape(gen["beguard"])
    # VO12 두 조성의 항목이 다르다 → VO12·BE12 항목(두 방향 모두)
    assert et.tr_rule_items(_index(M6 + BE5, OFF, M4))["beguard"] == _item(M6 + BE5, OFF, M4)
    assert et.tr_rule_items(_index(M6 + BE5, M4, OFF))["beguard"] == _item(M6 + BE5, M4, OFF)
    # VO4 항목이 끔 → 낮은 수 끔, 높은 수 VO12·BE12 항목(결정 111 비고의 해석)
    assert et.tr_rule_items(_index(OFF, M4, M4))["beguard"] == _item(OFF, M4, M4)
    # 두 항목이 같다 → 고정 항목(켬 항목·끔 항목 모두)
    for same in (M4, OFF):
        fixed = et.tr_rule_items(_index(same, same, M6))["beguard"]
        assert fixed == _item(same, same, M6) and et.rule_is_fixed(fixed) and fixed["fixed_item"]
    # 자료 모순(한 조성의 항목이 시나리오마다 다름)은 여전히 거부
    bad = _index(M6 + BE5, OFF, OFF)
    bad["schedules"]["beguard"]["S3b"]["P2"] = [M4, OFF, OFF]  # VO12·BE12가 S3a에서 OFF, S3b에서 M4
    with pytest.raises(ValueError, match="하나가 아니다"):
        et.tr_rule_items(bad)


def test_rule_items_policy_follows_rule_choice():
    class O:
        def __init__(self, n):
            self.num_active_pedca = n

    pol = et.RuleItemsPolicy(M6 + BE5, M4)
    menu = pol.menu
    assert pol.select(O(4)) == menu[menu.labels.index(M6 + BE5)] and pol.select(O(12)) == menu[menu.labels.index(M4)]
    assert pol.select(O(8)) == menu[menu.labels.index(M4)] and pol.select(O(7)) == menu[menu.labels.index(M6 + BE5)]
    # 결정 111: 고정 항목·낮은 수 끔도 돈다
    fixed = et.RuleItemsPolicy(M4, M4)
    assert fixed.fixed_item and all(fixed.select(O(n)) == menu[menu.labels.index(M4)] for n in (0, 4, 8, 12))
    low_off = et.RuleItemsPolicy(OFF, M4)
    assert low_off.select(O(4)) == menu[menu.labels.index(OFF)] and low_off.select(O(12)) == menu[menu.labels.index(M4)]
    with pytest.raises(ValueError):
        et.RuleItemsPolicy("no-such-item", M4)
    with pytest.raises(ValueError):
        pol.select(O(None))


@pytest.mark.parametrize("on,off,cls", [(M6 + BE5, OFF, "MenuRulePolicy"), (M6 + BE5, M4, "RuleItemsPolicy"),
                                        (OFF, M4, "RuleItemsPolicy"), (M4, M4, "RuleItemsPolicy"),
                                        (OFF, OFF, "RuleItemsPolicy")])
def test_rule_policy_spec_dispatch(on, off, cls):
    """결정 106 배치(낮은 수 켬·높은 수 끔)만 `eval_menu_rl_s3.MenuRulePolicy`, 결정 111의 나머지 경우는 `RuleItemsPolicy`."""
    task = dict(kind="rule", policy="P-rule", rule=dict(count=ev.RULE_COUNT_KEY, threshold=8, on_label=on, off_label=off))
    spec = et.policy_spec(task, {}, Path("."))
    pol = spec.make()
    assert type(pol).__name__ == cls and not spec.learn


# ----------------------------------------------------------------------
# 2. 계획 모양·트래픽
# ----------------------------------------------------------------------
def fake_policies(n_per_algo=3):
    out = []
    for algo in ("tabq", "dqn"):
        for s in range(1, n_per_algo + 1):
            out.append(dict(name=f"{ev.ALGO_LABEL[algo]}-s{s}", algo=algo, train_seed=s, checkpoint=f"x/{algo}{s}",
                            checkpoint_sha256="0" * 64, config_sha256="1" * 64, snapshot_file=f"policies/{algo}{s}.json",
                            snapshot_sha256="2" * 64))
    return out


def fake_refs16():
    sched = [M6 + BE5, OFF, M6 + BE5]
    return dict(P0=dict(path="a.json", task_id="task-420", source=["s3", "task-420"], result_sha="0" * 64, schedule=None,
                        window_us=1_000_000),
                P2beguard=dict(path="b.json", task_id="off-060", source=["off", "off-060"], result_sha="0" * 64,
                               schedule=sched, window_us=1_000_000))


def fake_index():
    sched = {"beguard": {"S3a": {"P1star": [M4] * 3, "P2": [M6 + BE5, OFF, M6 + BE5]},
                         "S3b": {"P1star": [OFF] * 3, "P2": [OFF] * 3}},
             "original": {"S3a": {"P1star": [M4] * 3, "P2": [M2 + BE5, OFF, M2 + BE5]},
                          "S3b": {"P1star": [OFF] * 3, "P2": [OFF] * 3}}}
    return dict(plan_sha="3" * 64, eval_plan_sha="4" * 64, output="out", traffic=st.traffic_spec(), schedules=sched,
                records={})


def fake_plan(rule_sources=("tr38838", "spread16000"), policies=None):
    index = fake_index()
    refs_tr = dict(P0=dict(path="c.json", task_id="tr-260", source=["s3_tr38838", "tr-260"], result_sha="0" * 64,
                           schedule=None, window_us=1_000_000),
                   P2beguard=dict(path="d.json", task_id="tr-280", source=["s3_tr38838", "tr-280"], result_sha="0" * 64,
                                  schedule=index["schedules"]["beguard"]["S3a"]["P2"], window_us=1_000_000))
    items = {s: et.tr_rule_items(index) for s in rule_sources}
    pols = fake_policies() if policies is None else policies
    with synthetic_k15():
        return et.plan_value(pols, fake_refs16(), refs_tr, index, items, k15_dir="k15", k14_dir="k14", s3tr_plan="p.json",
                             git_commit="a" * 40, sources=et.source_hashes(), training_traffic=et.training_traffic_of(pols))


@pytest.mark.parametrize("sources", [(), ("tr38838",), ("tr38838", "spread16000")])
def test_plan_shape(sources):
    plan = fake_plan(sources)
    sub = plan["subsets"]
    assert len(sub["gate"]) == 4 and len(sub["evaluation"]) == 60 and len(sub["rule"]) == 20 * len(sources)
    assert sub["cpython-crosscheck"] == ["eval-TabQ-s1-S3a-s21", "eval-DQN-s1-S3b-s22"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    assert [tasks[t]["traffic"] for t in sub["gate"]] == [st.SPREAD, st.SPREAD, st.TRAFFIC, st.TRAFFIC]
    # 16000 B 관문 = eval_menu_rl_s3의 관문 작업 dict + 트래픽 표시
    for old in ev.enumerate_tasks([], fake_refs16()):
        assert {k: v for k, v in tasks[old["task_id"]].items() if k not in ("traffic", "jitter")} == st._jl(old)
    assert all(tasks[t]["traffic"] == st.TRAFFIC and tasks[t]["payload"] == st.TRAFFIC for t in sub["evaluation"] + sub["rule"])
    assert plan["training_traffic"]["name"] == st.SPREAD and plan["training_traffic"]["s3train"] == ev.EXPECTED_S3TRAIN
    assert plan["eval_traffic"] == st.traffic_spec() and plan["design"]["rule"]["item_sources"] == list(sources)
    for tid in sub["rule"]:
        t = tasks[tid]
        assert t["rule"]["count"] == ev.RULE_COUNT_KEY and t["rule"]["threshold"] == ev.RULE_THRESHOLD
        assert tid == et.rule_task_id(t["rule_item_source"], t["variant"], t["scenario"], t["seed"])


def test_load_plan_checks_traffic_and_tasks(tmp_path):
    plan = fake_plan()
    (tmp_path / "ok.json").write_bytes(cs.canonical(plan))
    et.load_plan(tmp_path / "ok.json")
    for mutate, msg in ((lambda p: p["eval_traffic"]["params"].update(fps=30), "평가 트래픽"),
                        (lambda p: p["training_traffic"]["s3train"].update(arrival="burst"), "학습 트래픽"),
                        (lambda p: p["tasks"][10].update(traffic=st.SPREAD), "작업 목록"),
                        (lambda p: p["rule_items"]["tr38838"]["beguard"].update(on_label=M4), "작업 목록"),
                        (lambda p: p.update(plan_kind="rule-baseline"), "계획이 아니다")):
        bad = copy.deepcopy(plan)
        mutate(bad)
        (tmp_path / "bad.json").write_bytes(cs.canonical(bad))
        with pytest.raises(ValueError, match=msg):
            et.load_plan(tmp_path / "bad.json")


def test_record_traffic_mixing_is_refused():
    plan = fake_plan(("tr38838",))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    params = plan["eval_traffic"]["params"]
    tr_rec = dict(result=dict(vo_flow=params, group_diagnostics=dict(traffic=st.TRAFFIC)))
    sp_rec = dict(result=dict(vo_flow=dict(arrival="spread"), group_diagnostics=dict(worst_sta_group_completion_p95_us=1)))
    et.check_record_traffic(tr_rec, tasks["eval-TabQ-s1-S3a-s19"], plan)
    et.check_record_traffic(sp_rec, tasks["gate-P0-S3a-s19"], plan)
    et.check_record_traffic(tr_rec, tasks["gate-tr-P0-S3a-s19"], plan)
    rule = tasks["rule-tr38838-beguard-S3b-s20"]
    for rec, task in ((sp_rec, tasks["eval-TabQ-s1-S3a-s19"]),        # 16000 B 기록을 3GPP RL 작업으로
                      (tr_rec, tasks["gate-P0-S3a-s19"]),             # 3GPP 기록을 16000 B 관문으로
                      (sp_rec, tasks["gate-tr-P0-S3a-s19"]),          # 16000 B 기록을 3GPP 관문으로
                      (tr_rec, dict(rule, traffic=st.SPREAD)),        # 16000 B로 표시한 규칙 작업
                      (tr_rec, dict(rule, jitter=True))):             # 지터만 다른 작업
        with pytest.raises(ValueError):
            et.check_record_traffic(rec, task, plan)
    other = copy.deepcopy(tr_rec)
    other["result"]["vo_flow"]["mean_frame_bytes"] = 1.0
    with pytest.raises(ValueError, match="3GPP"):
        et.check_record_traffic(other, tasks["eval-TabQ-s1-S3a-s19"], plan)


# ----------------------------------------------------------------------
# 3. 감사의 독립 재생성·재계산 = 1단계 모듈
# ----------------------------------------------------------------------
@pytest.mark.parametrize("scenario", ["S3a", "S3b"])
@pytest.mark.parametrize("jitter", [False, True])
def test_audit_regeneration_equals_input_data(scenario, jitter):
    params = tri.Tr38838Model1Flow(jitter).params()
    design = st.design()
    for seed in (1, 19, 23):
        want_records, want_frames = tri.input_data(seed, tri.s3_layout(scenario), jitter=jitter)
        records, frames = tc.regenerate_inputs(params, seed, tc.scenario_spans(design, scenario, tri.EPISODE_US))
        assert records == want_records
        assert [(f["sta_id"], f["frame_id"], f["epoch_us"], f["n"], f["bytes"]) for f in frames] == [
            (f["sta_id"], f["frame_id"], f["epoch_us"], f["n_fragments"], f["frame_bytes"]) for f in want_frames]
        assert tc._digest(records) == st._digests(want_records)[0]


def test_audit_frames_equals_frame_metrics():
    """감사의 프레임 완료·PDB = `tr38838_metrics.frame_metrics`(폐기 없음: 늦음·큐 포함 / 폐기 있음: 완료 None)."""
    layout = tri.s3_layout("S3a", episode_us=3_000_000, warmup_us=500_000, window_us=500_000)
    records, frames = tri.input_data(7, layout)
    phases = [dict(label=f"p{k + 1}", start_us=max(k * 1_000_000, 500_000), end_us=(k + 1) * 1_000_000,
                   sta_ids=list(range(1, (12 if k == 1 else 4) + 1))) for k in range(3)]
    for drops in (False, True):
        rng = random.Random(5)
        vo = {s: dict(success=[], queue=[], dropped=[]) for s in range(1, 13)}
        last = {}
        for r in records:
            v = vo[r["sta_id"]]
            if drops and r["frame_id"] == 3 and r["fragment_id"] == 0:
                v["dropped"].append((r["enqueue_us"], r["size_bytes"]))
                continue
            done = max(r["enqueue_us"] + rng.choice((500, 2_000, 29_000, 30_000, 31_000, 45_000)),
                       last.get(r["sta_id"], 0))
            if done < 2_950_000 and not v["queue"]:
                v["success"].append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=done))
                last[r["sta_id"]] = done
            else:
                v["queue"].append((r["enqueue_us"], r["size_bytes"]))
        fm = trm.frame_metrics(records, frames, {s: v["success"] for s, v in vo.items()},
                               {s: v["queue"] for s, v in vo.items()}, {s: v["dropped"] for s, v in vo.items()},
                               phases=phases, warmup_us=500_000, episode_us=3_000_000, pdb_us=30_000, target=0.99)
        frags = dict(sta_id=[], enqueue_us=[], success_us=[])
        for s, v in sorted(vo.items()):
            rows = [(x["enqueue_us"], x["success_us"]) for x in v["success"]] + [(e, -2) for e, _ in v["dropped"]] + \
                [(e, -1) for e, _ in v["queue"]]
            for e, t in rows:
                frags["sta_id"].append(s)
                frags["enqueue_us"].append(e)
                frags["success_us"].append(t)
        regen = [dict(sta_id=f["sta_id"], frame_id=f["frame_id"], epoch_us=f["epoch_us"], n=f["n_fragments"]) for f in frames]
        a = tc.audit_frames(regen, frags, warmup_us=500_000, episode_us=3_000_000, phases=phases, pdb_us=30_000, target=0.99)
        assert not a["problems"] and a["any_drop"] is drops
        fc = fm["frame_completion"]
        assert a["values"]["whole"]["fc"] == (None if drops else fc["worst_sta_group_completion_p95_us"])
        late = fm["pdb_whole"]["unsatisfied"]["late"]
        assert late > 0 and fm["pdb_whole"]["unsatisfied"]["undelivered"] > 0
        assert (fm["pdb_whole"]["unsatisfied"]["dropped"] > 0) is drops
        for label, pdb in [("whole", fm["pdb_whole"])] + list(fm["pdb_by_phase"].items()):
            v = a["values"][label]
            assert (v["worst"], v["frac"], v["pooled"]) == (pdb["worst_sta_rate"], pdb["fraction_sta_meeting_target"],
                                                            pdb["pooled_rate"]), label
            if not drops and label != "whole":
                assert v["fc"] == fm["frame_completion_by_phase"][label]["worst_sta_frame_completion_p95_us"]
    # 조각 수가 어긋나면 문제로 잡는다
    frags["sta_id"].append(1)
    frags["enqueue_us"].append(regen[0]["epoch_us"])
    frags["success_us"].append(-1)
    assert tc.audit_frames(regen, frags, warmup_us=500_000, episode_us=3_000_000, phases=phases, pdb_us=30_000,
                           target=0.99)["problems"]


# ----------------------------------------------------------------------
# 4. 전 과정(합성): 3GPP S3 상한 → RL·규칙 → 요약 → audit
# ----------------------------------------------------------------------
RL_SMALL = dict(EPISODE_US=3_000_000, WARMUP_US=500_000)


def patch_all(mp):
    s3t.patch_small(mp)
    for k, v in RL_SMALL.items():
        mp.setattr(ev, k, v)


def policy_items(task, plan):
    """합성 RL·규칙의 구간별 항목. RL: 정책마다 다른 섞음, 규칙: 규칙(활성 수)대로."""
    sc = task["scenario"]
    comps = ev.PHASE_COMPOSITIONS[sc]
    if task["kind"] == "rule":
        r = task["rule"]
        return [r["off_label"] if ev.COMPOSITIONS[c][0] >= r["threshold"] else r["on_label"] for c in comps]
    p2 = plan["tr_schedules"]["beguard"][sc]["P2"]
    p1 = plan["tr_schedules"]["beguard"][sc]["P1star"]
    k = task["train_seed"] + (0 if task["algo"] == "tabq" else 1)
    return [p2[i] if (i + k) % 3 else p1[i] for i in range(3)]


def fake_rl_measure(task, plan, plan_dir, *, trace=True):
    sched = policy_items(task, plan)
    result, rl, _ = s3t.fake_measure(dict(st.tr_transition_task("evaluation", task["scenario"], task["seed"], policy="P2"),
                                          episode_us=task["episode_us"], warmup_us=task["warmup_us"],
                                          window_us=task["window_us"], task_id="x", task_key="k"), sched)
    bounds = [(a, a + task["window_us"]) for a in range(0, task["episode_us"], task["window_us"])]
    windows = [{} for _ in bounds]
    for sid, e, t in zip(rl["fragments"]["sta_id"], rl["fragments"]["enqueue_us"], rl["fragments"]["success_us"]):
        if t >= 0:
            windows[t // task["window_us"]].setdefault(str(sid), []).append(t - e)
    out = dict(result, task=task, checks=dict(result["checks"], fifo_checked=True), env_options=dict(ev.EXPECTED_ENV))
    if task["kind"] == "rule":
        # 결정 행(실제 measure의 `decision_rows(..., active_pedca=True)` 모양 중 audit가 읽는 키) — 관측 창 1 s 뒤 결정 창마다, 본 활성 수 =
        # 그 결정 시작이 든 구간의 VO 수, 낸 항목 = 규칙(적대적 검증이 더한 audit 확인이 읽는다).
        r, phase_us = task["rule"], task["episode_us"] // 3
        comps = ev.PHASE_COMPOSITIONS[task["scenario"]]
        out["decisions"] = []
        for w, start in enumerate(range(ev.OBS_WINDOW_US, task["episode_us"], task["window_us"])):
            count = ev.COMPOSITIONS[comps[start // phase_us]][0]
            out["decisions"].append(dict(window=w + 1, start_us=start, active_pedca=count,
                                         label=ev.rule_choice(count, r["on_label"], r["off_label"], r["threshold"])))
    return st._jl(out), st._jl(dict(bounds=[list(b) for b in bounds], windows=windows, fragments=rl["fragments"])), {}


def build_eval_world(root: Path, s3: dict, sources=("tr38838", "spread16000")) -> dict:
    index = et.tr_index(s3["path"], s3["out"])
    refs_tr = et.tr_gate_references(index)
    from pedca_sim.agent.menu import MENU_V2_BE_OFF as menu

    spread_items = {v: dict(on_label=menu.labels[menu.names.index(name)], off_label=OFF, high_is_off=True)
                    for v, name in ev.RULE_EXPECTED_ON_ITEM.items()}  # 결정 106 문구의 16000 B 항목(합성 — K15 기록 없이)
    items = {s: (et.tr_rule_items(index) if s == "tr38838" else spread_items) for s in sources}
    pols = fake_policies()
    with synthetic_k15():
        plan = et.plan_value(pols, fake_refs16(), refs_tr, index, items, k15_dir="k15", k14_dir="k14", s3tr_plan=s3["path"],
                             git_commit="a" * 40, sources=et.source_hashes(), training_traffic=et.training_traffic_of(pols))
    out = root / "eval"
    out.mkdir(parents=True)
    (out / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    cs.atomic_json(out / ev.COMPAT_JSON, dict(status="PASS", plan_sha=et.plan_sha(plan), comparisons=[
        dict(task_id=t, equal=True, new_result_sha=None) for t in plan["subsets"]["gate"]]))
    for tid in plan["subsets"]["evaluation"] + plan["subsets"]["rule"]:
        et.execute(out / ev.PLAN_JSON, out, tid, measure_fn=fake_rl_measure, renice=False)
    summary = tc.summarize(s3["path"], s3["out"], out, skip_crosscheck="합성 시험", reps=200)
    code, aud = tc.audit(s3["path"], s3["out"], out)
    return dict(out=out, plan=plan, summary=summary, audit_code=code, audit=aud, index=index)


@pytest.fixture(scope="module")
def worlds(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        patch_all(mp)
        root = tmp_path_factory.mktemp("trcap")
        s3 = s3t.build_world(root / "s3")
        yield dict(s3=s3, eval=build_eval_world(root, s3))


@pytest.fixture
def small(monkeypatch):
    patch_all(monkeypatch)


def test_generalization_end_to_end(worlds, small):
    e = worlds["eval"]
    assert e["audit_code"] == 0, e["audit"]["findings"][:5]
    s = e["summary"]
    assert s["header"] == tc.HEADER and s["training_traffic"]["name"] == st.SPREAD and s["eval_traffic"] == st.traffic_spec()
    assert s["eval"]["rule_item_sources"] == ["tr38838", "spread16000"] and s["eval"]["crosscheck"]["status"] == "SKIPPED"
    assert len(s["cells"]) == 12 and {c["kind"] for c in s["cells"]} <= {"ratio", "ms"}
    c = next(c for c in s["cells"] if c["kind"] == "ratio")
    assert c["algos"]["tabq"]["capture"] is not None and set(c["rules"]) == {"tr38838", "spread16000"}
    assert set(c["rules"]["tr38838"]["rl_minus_rule"]) == {"tabq", "dqn"}
    f = next(f for f in s["frames"] if f["phase"] == "whole")
    assert f["P0"]["frame_completion_p95_us"] is not None and f["rl"]["tabq"]["pdb_pooled_rate"] is not None
    assert (e["out"] / "summary" / tc.SUMMARY_MD).read_text().startswith("# 응용 모델 일반화")
    rows = (e["out"] / "summary" / tc.SUMMARY_CSV).read_text().splitlines()
    assert rows[0].startswith("variant,scenario,phase") and len(rows) > 12
    # 규칙 (가) = 3GPP P2 일정에서 읽은 항목, 규칙 기록은 결정마다 규칙대로(합성 측정) — 구간 p95가 규칙 일정을 따른다
    assert e["plan"]["rule_items"]["tr38838"] == et.tr_rule_items(e["index"])


def test_generalization_audit_detects_tampered_frames(worlds, small, tmp_path):
    out = tmp_path / "eval"
    shutil.copytree(worlds["eval"]["out"], out)
    tid = worlds["eval"]["plan"]["subsets"]["rule"][0]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["group_diagnostics"]["pdb_whole"]["pooled_rate"] = 0.5
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    summary = json.loads((out / "summary" / tc.SUMMARY_JSON).read_text())
    summary["eval"]["records"][tid] = rec["result_sha"]
    cs.atomic_json(out / "summary" / tc.SUMMARY_JSON, summary)
    code, value = tc.audit(worlds["s3"]["path"], worlds["s3"]["out"], out)
    assert code == 1 and any(f["check"].startswith(f"frame {tid}") for f in value["findings"])


def test_generalization_audit_detects_a_changed_input(worlds, small, tmp_path):
    out = tmp_path / "eval"
    shutil.copytree(worlds["eval"]["out"], out)
    tid = worlds["eval"]["plan"]["subsets"]["evaluation"][0]
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["input_sha256"] = "f" * 64
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    summary = json.loads((out / "summary" / tc.SUMMARY_JSON).read_text())
    summary["eval"]["records"][tid] = rec["result_sha"]
    cs.atomic_json(out / "summary" / tc.SUMMARY_JSON, summary)
    code, value = tc.audit(worlds["s3"]["path"], worlds["s3"]["out"], out)
    assert code == 1 and any(f["check"] == f"input sha {tid}" for f in value["findings"])


def test_generalization_summary_refuses_mixed_inputs(worlds, small, tmp_path):
    # RL·규칙 계획이 고정한 3GPP S3 상한과 다른 S3 상한(계획 SHA)
    out = tmp_path / "eval"
    shutil.copytree(worlds["eval"]["out"], out)
    plan = cs.read_json(out / ev.PLAN_JSON)
    plan["baselines"]["s3_tr38838"]["plan_sha"] = "9" * 64
    (out / ev.PLAN_JSON).unlink()
    (out / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    with pytest.raises(ValueError):
        tc.summarize(worlds["s3"]["path"], worlds["s3"]["out"], out, skip_crosscheck="x", reps=10)
    # 3GPP S3 상한 items.csv가 기록과 다르다
    items = tmp_path / "items.csv"
    text = (worlds["s3"]["out"] / "summary" / "items.csv").read_text().splitlines()
    head = text[0].split(",")
    row = text[1].split(",")
    row[head.index("p95_mean_us")] = "1.0"
    items.write_text("\n".join([text[0], ",".join(row)] + text[2:]) + "\n")
    with pytest.raises(ValueError, match="items.csv"):
        tc.summarize(worlds["s3"]["path"], worlds["s3"]["out"], worlds["eval"]["out"], skip_crosscheck="x", reps=10,
                     s3tr_items=items, summary_dir=tmp_path / "sum")


def test_generalization_requires_crosscheck_or_reason(worlds, small, tmp_path):
    with pytest.raises((ValueError, FileNotFoundError)):
        tc.summarize(worlds["s3"]["path"], worlds["s3"]["out"], worlds["eval"]["out"], reps=10, summary_dir=tmp_path / "s")


# ----------------------------------------------------------------------
# 5. 짧은 실제 실행(6 s — RL 경로의 최소 축: 관측 창 1 s ≤ warm-up < 구간, S3 상한 1 s 창과 맞대려면 구간 2 s)
# ----------------------------------------------------------------------
#: 6 s 3GPP RL 실행은 CPython에서 약 170 s(개발 기계)라 PyPy 하위 프로세스로 돌린다(없으면 건너뛴다 — `test_menu_worker`와 같은 관행).
PYPY = shutil.which("pypy3")
REAL_SCRIPT = r"""
import json, sys
from pathlib import Path
sys.path.insert(0, %(repo)r)
from experiments import cwds_screen as cs, eval_menu_rl_s3 as ev, eval_menu_rl_s3_tr as et, s3_tr38838 as st
G6 = dict(episode_us=6_000_000, warmup_us=1_000_000)
plan = dict(policies=[])
out = {}
# (1) 16000 B 관문 경로: 사본 = 원래 RL measure
t = dict(ev._task("gate-P0-S3a-s19", "gate", "P0", "P0", "S3a", 19, reference=None), **G6)
a = ev.measure(t, plan, Path("."))
b = et.measure(dict(t, traffic=st.SPREAD, jitter=False), plan, Path("."))
strip = lambda r: st._jl({k: v for k, v in r.items() if k != "task"})
out["spread_equal"] = strip(a[0]) == strip(b[0]) and st._jl(a[1]) == st._jl(b[1]) and "fragments" not in b[1]
# (2) 3GPP 관문: RL 경로(500 ms 결정) = S3 상한 사본(1 s 창)
sched = [cs.M6 + "_be5", st.OFF, cs.M6 + "_be5"]
rt = dict(et._task("gate-tr-P2beguard-S3a-s19", "gate", "schedule", "P2-beguard", "S3a", 19, traffic=st.TRAFFIC,
                   schedule=sched, variant="beguard", reference=None), **G6)
new, samples, _ = et.measure(rt, plan, Path("."))
s3_task = dict(st.tr_transition_task("evaluation", "S3a", 19, policy="P2", variant="beguard"), **G6, window_us=1_000_000,
               task_id="x", task_key="k")
ref, _, _ = st.measure(s3_task, sched)
out["tr_gate_diffs"] = ev.gate_compare(st._jl(new), st._jl(ref))
et.check_record_traffic(dict(result=st._jl(new)), rt, dict(eval_traffic=st.traffic_spec()))
out["fragments"] = len(samples["fragments"]["sta_id"]) == new["group_diagnostics"]["counts"]["fragments"]
out["fifo"] = new["checks"]["fifo_checked"] is True and new["group_note"] is None
# (3) 끔 아닌 높은 수 항목의 규칙(규칙 (가)의 일반화)
rule = dict(count=ev.RULE_COUNT_KEY, threshold=ev.RULE_THRESHOLD, on_label=cs.M6 + "_be5", off_label=cs.M4)
rr = dict(et._task("rule-tr38838-beguard-S3a-s19", "rule", "rule", "P-rule-tr38838-beguard", "S3a", 19, traffic=st.TRAFFIC,
                   variant="beguard", rule_item_source="tr38838", rule=rule), **G6)
res, _, _ = et.measure(rr, plan, Path("."))
rows = res["decisions"]
out["rule_rows"] = len(rows)
out["rule_problems"] = ev.rule_row_problems(rows, rule)
out["rule_high"] = sorted({r["label"] for r in rows if r["active_pedca"] >= 8})
out["rule_counts"] = sorted({r["active_pedca"] for r in rows})
# (4) 결정 111: 낮은 수 항목이 끔(VO4·BE12 P2 = 끔)인 규칙 — 낮은 수 → 끔, 높은 수 → VO12·BE12 항목(RuleItemsPolicy)
rule4 = dict(rule, on_label=st.OFF, off_label=cs.M4)
res4, _, _ = et.measure(dict(rr, task_id="rule-tr38838-original-S3a-s19", variant="original", rule=rule4), plan, Path("."))
rows4 = res4["decisions"]
out["rule4_problems"] = ev.rule_row_problems(rows4, rule4)
out["rule4_pairs"] = sorted({(r["active_pedca"], r["label"]) for r in rows4})
print(json.dumps(out))
"""


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다")
def test_real_rl_paths_on_pypy():
    """(1) 16000 B 관문 경로 = 원래 RL 경로(결과·원표본), (2) 3GPP RL 경로(500 ms) = 3GPP S3 상한 사본(1 s)의 관문 대조(차이 없음),
    (3) 끔 아닌 높은 수 항목의 규칙 — 결정마다 규칙대로, (4) 낮은 수 항목이 끔인 규칙(결정 111) — 낮은 수 → 끔, 높은 수 → VO12·BE12 항목."""
    import subprocess

    proc = subprocess.run([PYPY, "-c", REAL_SCRIPT % dict(repo=str(Path(__file__).resolve().parents[1]))],
                          capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-3000:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["spread_equal"] is True
    assert out["tr_gate_diffs"] == [] and out["fragments"] and out["fifo"]
    assert out["rule_rows"] == 10 and out["rule_problems"] == []
    assert out["rule_high"] == [M4] and out["rule_counts"] == [4, 12]
    assert out["rule4_problems"] == [] and out["rule4_pairs"] == [[4, OFF], [12, M4]]


# ----------------------------------------------------------------------
# 6. 깨뜨리기 패스에서 더한 것
# ----------------------------------------------------------------------
def test_audit_is_independent_of_summary_and_traffic_modules():
    """audit와 그 부품은 요약 코드·3GPP 모듈·rl_capture를 이름으로 부르지 않는다(모듈 수준 import도 없다)."""
    import subprocess
    import sys

    from experiments import s3_menu_v2_beguard as bg

    banned = {"tri", "trm", "st", "rc", "et", "ev", "capture_cells", "be_cells", "frame_cells", "build_summary",
              "load_inputs", "_frame_stats", "_rule_block", "side_16000", "et_sources"}
    for fn in (tc.audit, tc.regenerate_inputs, tc.audit_frames, tc._a_boot, tc.scenario_spans, tc._digest, tc._q_ci,
               tc._q_pct, tc._q_worst):
        assert not (bg.global_names(fn.__code__) & banned), fn.__name__
    code = ("import sys; sys.path.insert(0, %r); import experiments.tr38838_capture; "
            "print(sorted(k for k in sys.modules if k.startswith('experiments.')))") % str(Path(__file__).resolve().parents[1])
    mods = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert "tr38838_inputs" not in mods and "tr38838_metrics" not in mods and "s3_tr38838" not in mods


def test_a_16000_folder_is_not_read_as_3gpp(tmp_path):
    """16000 B 결과 폴더(다른 러너의 계획)를 3GPP 계획으로 읽으면 거부한다(요약·audit의 혼합 방지)."""
    from experiments import s3_menu_v2_off as off

    (tmp_path / "a.json").write_bytes(cs.canonical(dict(format=st.FORMAT, experiment=off.EXPERIMENT, traffic=None)))
    with pytest.raises(ValueError, match="s3_tr38838 계획이 아니다"):
        st.load_plan(tmp_path / "a.json")
    (tmp_path / "b.json").write_bytes(cs.canonical(dict(format=ev.FORMAT, experiment=ev.EXPERIMENT)))
    with pytest.raises(ValueError, match="계획이 아니다"):
        et.load_plan(tmp_path / "b.json")


# ----------------------------------------------------------------------
# 7. 결정 109(보조 PDB 10 ms)·결정 108·110·111 표시 — 응용 모델 일반화 요약·audit
# ----------------------------------------------------------------------
def resign(out: Path, tid: str, mutate) -> None:
    """기록 하나를 바꾸고 SHA·요약의 기록 SHA를 맞춘다(audit의 SHA 확인을 지나 내용 확인까지 가게)."""
    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    mutate(rec["result"])
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    rewrite_summary(out, lambda s: s["eval"]["records"].__setitem__(tid, rec["result_sha"]))


def rewrite_summary(out: Path, mutate) -> None:
    path = out / "summary" / tc.SUMMARY_JSON
    s = json.loads(path.read_text())
    mutate(s)
    cs.atomic_json(path, s)


def _aux_differs(rec) -> bool:
    g = rec["result"]["group_diagnostics"]
    return g["pdb_aux_whole"]["pooled_rate"] != g["pdb_whole"]["pooled_rate"]


def test_generalization_summary_reports_aux_pdb(worlds, small):
    """요약 JSON·CSV·MD에 보조(PDB 10 ms, 결정 109) 값이 주 PDB 30 ms 옆에 실린다(전체·구간, 최악 STA·목표 충족 STA 비율·합산)."""
    import csv as _csv

    e = worlds["eval"]
    s = e["summary"]
    assert {k: s["statistics"]["pdb"][k] for k in ("primary_us", "aux_us", "target", "definition")} == dict(
        primary_us=30_000, aux_us=10_000, target=0.99, definition="decision 109")
    for f in s["frames"]:
        for v in [f["P0"], f["P1star"], f["P2"], *f["rl"].values(), *f["rules"].values()]:
            assert set(tc.FRAME_KEYS) <= set(v) and v["pdb_aux_pooled_rate"] is not None
    assert {f["phase"] for f in s["frames"]} >= {"whole", *rc.phase_labels("S3a")}
    assert any(f["P0"]["pdb_aux_pooled_rate"] < f["P0"]["pdb_pooled_rate"] for f in s["frames"])  # 합성 자료가 10 ms 경계를 지난다
    rows = list(_csv.DictReader((e["out"] / "summary" / tc.SUMMARY_CSV).open(encoding="utf-8")))
    frame_rows = [r for r in rows if r["row"] in tc.FRAME_KEYS]
    assert {r["row"] for r in frame_rows} == set(tc.FRAME_KEYS)
    assert {r["pdb_us"] for r in frame_rows if r["row"].startswith("pdb_aux_")} == {"10000"}
    assert {r["pdb_us"] for r in frame_rows if r["row"].startswith("pdb_") and not r["row"].startswith("pdb_aux_")} == {"30000"}
    assert {r["pdb_us"] for r in frame_rows if r["row"] == "frame_completion_p95_us"} == {""}
    assert {r["rule_fixed_item"] for r in frame_rows if r["algo_or_source"].startswith("rule|")} == {"false"}
    f0 = next(f for f in s["frames"] if f["variant"] == "beguard" and f["scenario"] == "S3a" and f["phase"] == "whole")
    r0 = next(r for r in frame_rows if (r["variant"], r["scenario"], r["phase"], r["row"], r["algo_or_source"])
              == ("beguard", "S3a", "whole", "pdb_aux_pooled_rate", "P0"))
    assert float(r0["value_mean"]) == f0["P0"]["pdb_aux_pooled_rate"]
    md = (e["out"] / "summary" / tc.SUMMARY_MD).read_text()
    assert "**주 PDB 30 ms**(결정 102)" in md and "**보조(PDB 10 ms, 결정 109)**" in md
    assert "결정 108" in md and "결정 110" in md and "열린 결정" not in md and "정의안" not in md
    # 결정 111 표시: 합성 3GPP P2(VO4 켬, VO12 둘 다 끔)는 결정 106 배치 — 고정 항목 아님. 16000 B 출처도 같은 표시.
    for src in ("tr38838", "spread16000"):
        for v in ("beguard", "original"):
            assert s["eval"]["rule_item_flags"][src][v] == dict(fixed_item=False, decision106_shape=True,
                                                                vo12_items_differ=False)
    assert "규칙 = 고정 항목" not in md


def test_phase_frame_refuses_records_without_aux_pdb():
    """결정 109 이전 모양의 기록(보조 키 없음)을 요약이 조용히 읽지 않는다."""
    pdb = dict(worst_sta_rate=1.0, fraction_sta_meeting_target=1.0, pooled_rate=1.0)
    with pytest.raises(ValueError, match="결정 109"):
        tc._phase_frame(dict(group_diagnostics=dict(pdb_whole=pdb, pdb_by_phase={})), "whole")
    with pytest.raises(ValueError, match="결정 109"):
        st._pdb_columns([dict(pdb_whole=pdb, pdb_by_phase={})], [], "pdb_aux")


def test_generalization_audit_recomputes_aux_pdb(worlds, small, tmp_path):
    """보조 값을 주 PDB 값으로 바꿔 쓴 기록(10 ms를 쓰지 않은 구현)·보조 키가 없는 기록 → audit FAIL. 주 PDB 확인은 그대로 지난다."""
    e = worlds["eval"]
    tid = next(t for t in e["plan"]["subsets"]["evaluation"] if _aux_differs(cs.read_json(e["out"] / "tasks" / f"{t}.json")))
    out = tmp_path / "a"
    shutil.copytree(e["out"], out)
    resign(out, tid, lambda r: r["group_diagnostics"].__setitem__("pdb_aux_whole",
                                                                  copy.deepcopy(r["group_diagnostics"]["pdb_whole"])))
    code, value = tc.audit(worlds["s3"]["path"], worlds["s3"]["out"], out)
    checks = {f["check"] for f in value["findings"]}
    assert code == 1 and f"frame aux {tid} whole" in checks and f"frame {tid} whole" not in checks, sorted(checks)[:5]
    out = tmp_path / "b"
    shutil.copytree(e["out"], out)

    def strip(r):
        for k in ("pdb_aux_whole", "pdb_aux_by_phase", "pdb_aux_us"):
            r["group_diagnostics"].pop(k)

    resign(out, tid, strip)
    code, value = tc.audit(worlds["s3"]["path"], worlds["s3"]["out"], out)
    checks = {f["check"] for f in value["findings"]}
    assert code == 1 and f"pdb keys {tid}" in checks and f"frame aux {tid} whole" in checks


@pytest.mark.parametrize("mutate,check", [
    (lambda s: s["frames"][0]["P0"].__setitem__("pdb_aux_pooled_rate", 0.5), "frames P0"),
    (lambda s: s["frames"][1]["rules"]["tr38838"].__setitem__("pdb_aux_worst_sta_rate", 0.25), "frames rule|tr38838"),
    (lambda s: s["statistics"]["pdb"].__setitem__("aux_us", 15_000), "pdb budgets"),
    (lambda s: s["eval"]["rule_item_flags"]["tr38838"]["beguard"].__setitem__("fixed_item", True),
     "rule flags tr38838 beguard"),
    (lambda s: s["eval"]["rule_item_flags"]["spread16000"]["original"].__setitem__("decision106_shape", False),
     "rule flags spread16000 original"),
    (lambda s: s["eval"].__setitem__("plan_sha", "0" * 64), "rl plan sha"),
])
def test_generalization_audit_detects_tampered_aux_and_flags(worlds, small, tmp_path, mutate, check):
    """요약의 보조 PDB 평균·PDB 값 기술·결정 111 표시를 바꾸면 audit FAIL(기록에서 다시 낸 값·계획 항목과 맞댄다)."""
    out = tmp_path / "eval"
    shutil.copytree(worlds["eval"]["out"], out)
    rewrite_summary(out, mutate)
    code, value = tc.audit(worlds["s3"]["path"], worlds["s3"]["out"], out)
    assert code == 1 and any(f["check"].startswith(check) for f in value["findings"]), value["findings"][:5]


def test_audit_frames_aux_boundary_equals_frame_metrics():
    """보조 10 ms 경계(9,999·10,000·10,001 µs)·끝 − 10 ms 코호트 상한·폐기·큐: audit의 독립 계산 = `frame_metrics(aux_pdb_us=10 ms)`.
    흔한 실수(경계 제외 `< 10 ms`, 주 PDB 상한 30 ms를 그대로 씀)와는 다른 답이라 audit가 그런 실수를 잡는다."""
    layout = tri.s3_layout("S3b", episode_us=3_000_000, warmup_us=500_000, window_us=500_000)
    records, frames = tri.input_data(11, layout)
    phases = [dict(label=f"p{k + 1}", start_us=max(k * 1_000_000, 500_000), end_us=(k + 1) * 1_000_000,
                   sta_ids=list(range(1, 13))) for k in range(3)]
    rng = random.Random(109)
    delay = {(f["sta_id"], f["frame_id"]): rng.choice((2_000, 9_999, 10_000, 10_001, 10_000, 25_000))
             for f in frames}
    vo = {s: dict(success=[], queue=[], dropped=[]) for s in range(1, 13)}
    last = {}
    for r in records:
        v, key = vo[r["sta_id"]], (r["sta_id"], r["frame_id"])
        if r["frame_id"] == 40 and r["fragment_id"] == 1 and r["sta_id"] == 3:  # 워밍업 뒤 프레임의 조각 하나를 폐기
            v["dropped"].append((r["enqueue_us"], r["size_bytes"]))
            continue
        done = r["enqueue_us"] + (500 if r["fragment_id"] == 0 else delay[key])  # 프레임 완료 = 그 프레임의 지연
        done = max(done, last.get(r["sta_id"], 0))
        if done < 2_995_000 and not v["queue"]:
            v["success"].append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=done))
            last[r["sta_id"]] = done
        else:
            v["queue"].append((r["enqueue_us"], r["size_bytes"]))
    succ = {s: v["success"] for s, v in vo.items()}
    queued = {s: v["queue"] for s, v in vo.items()}
    dropped = {s: v["dropped"] for s, v in vo.items()}
    kw = dict(phases=phases, warmup_us=500_000, episode_us=3_000_000, pdb_us=30_000, target=0.99)
    fm = trm.frame_metrics(records, frames, succ, queued, dropped, aux_pdb_us=10_000, **kw)
    frags = dict(sta_id=[], enqueue_us=[], success_us=[])
    for s, v in sorted(vo.items()):
        for e, t in [(x["enqueue_us"], x["success_us"]) for x in v["success"]] + [(e, -2) for e, _ in v["dropped"]] + \
                [(e, -1) for e, _ in v["queue"]]:
            frags["sta_id"].append(s)
            frags["enqueue_us"].append(e)
            frags["success_us"].append(t)
    regen = [dict(sta_id=f["sta_id"], frame_id=f["frame_id"], epoch_us=f["epoch_us"], n=f["n_fragments"]) for f in frames]
    a = tc.audit_frames(regen, frags, aux_pdb_us=10_000, **kw)
    assert not a["problems"] and a["any_drop"]
    for label, pdb in [("whole", fm["pdb_aux_whole"])] + list(fm["pdb_aux_by_phase"].items()):
        v = a["values"][label]
        assert (v["aux_worst"], v["aux_frac"], v["aux_pooled"]) == (pdb["worst_sta_rate"], pdb["fraction_sta_meeting_target"],
                                                                    pdb["pooled_rate"]), label
    # 자료가 경계를 지난다: 정확히 10 ms 만족·10 ms + 1 µs 늦음이 둘 다 있고, 실수한 계산과 답이 다르다
    assert fm["pdb_aux_whole"]["unsatisfied"]["late"] > 0 and fm["pdb_aux_whole"]["unsatisfied"]["dropped"] == 1
    gaps = {x["success_us"] - x["enqueue_us"] for v in succ.values() for x in v if 500_000 <= x["enqueue_us"] < 2_990_000}
    assert {10_000, 10_001} <= gaps
    strict = trm.frame_metrics(records, frames, succ, queued, dropped, aux_pdb_us=9_999, **kw)["pdb_aux_whole"]
    assert strict["pooled_rate"] != fm["pdb_aux_whole"]["pooled_rate"]
    wrong_horizon = trm.pdb_satisfaction(frames, trm.frame_outcomes(records, succ, dropped, queued),
                                         [dict(label="w", start_us=500_000, end_us=3_000_000 - 30_000,
                                               sta_ids=list(range(1, 13)))],
                                         episode_us=3_000_000, pdb_us=10_000, target=0.99)["w"]
    assert wrong_horizon["cohort_frames"] < fm["pdb_aux_whole"]["cohort_frames"]
