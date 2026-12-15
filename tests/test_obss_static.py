"""결정 117 — 전원 가청 2 BSS 정적 셀 러너(`experiments/obss_static.py`) 시험.

- 빌더(노드 id·역할·멤버십·활성 구간·플로우), 행동 범위(단독에서 B 불변, 공동에서 둘 다, 끔은 A만), 짧은 에피소드의 관문(단일 BSS와 2 BSS
  quiet의 A가 같다)은 실제 시뮬레이션(0.4 s, 워밍업 0.2 s)으로 본다.
- 계획 결정성·작업 수, 실행기(관문 강제·이어 달리기), compat·crosscheck·summarize·audit는 합성 측정(`fake_measure`)으로 본다.
- 깨뜨리기: 기록 변조·RL 부가 파일 변조·요약 변조가 audit에 잡히는가, 잘못된 기대값이 `check_params`에 잡히는가.
"""
from __future__ import annotations

import ast
import functools
import hashlib
import json
import random
import shutil
import sys
import tokenize
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import burst_spread_inputs as bsi  # noqa: E402
from experiments import cwds_screen as cs  # noqa: E402
from experiments import obss_static as o  # noqa: E402
from experiments import s3_menu_v2 as m  # noqa: E402
from experiments import s3_menu_v2_beguard as bg  # noqa: E402
from experiments import s3_menu_v2_off as off  # noqa: E402

#: 짧은 시간 축(시험 전용): 0.4 s, 워밍업 0.2 s → 창 0.2 s(= 워밍업), 조각 모집단 [0.2 s, 0.4 s − 9090 µs).
EP, WU = 400_000, 200_000
M4, M4BE5, M2BE5, OFF = m.P0_ITEM, m.P0_ITEM + m.BE5_SUFFIX, m.M2 + m.BE5_SUFFIX, o.OFF


# ======================================================================
# 상수·설계
# ======================================================================
def test_constants_match_existing_definitions():
    from pedca_sim.config import BSS_ID_STRIDE

    assert o.BSS_ID_STRIDE == BSS_ID_STRIDE
    assert o.ITEMS == tuple(off.items15()) and len(o.ITEMS) == 15 and o.ITEMS[-1] == OFF
    assert (o.A_NUM_VO, o.A_NUM_BE) == (4, 12) and o.A_MEMBERS == tuple(range(1, 13))
    assert o.B_AP_ID == 100 and o.B_STA_IDS == tuple(range(101, 109))
    assert o.SEEDS == (1, 2, 3) and (o.EPISODE_US, o.WARMUP_US, o.WINDOW_US) == (18_000_000, 1_000_000, 1_000_000)
    assert (o.ARRIVAL, o.BE_MODE) == ("spread", "random")
    assert o.T95_DF2 == cs.T95_DF2
    assert set(o.CONDITIONS) == {"quiet", "legacy", "pedca-solo", "pedca-joint"}
    for name, names in o.REBOUND_RUNNER.items():
        original = {"execute_task": m.execute_task, "load_records": m.load_records, "run_tasks": m.run_tasks}[name]
        assert set(names) <= bg.global_names(original.__code__)


def test_plan_is_deterministic_and_counts():
    a = o.plan_value("0" * 40, {"x": "y"})
    b = o.plan_value("0" * 40, {"x": "y"})
    assert cs.canonical(a) == cs.canonical(b)
    assert a["counts"] == {"total": 183, "gate": 6, "main": 180, "main-quiet": 45, "main-legacy": 45,
                           "main-pedca-solo": 45, "main-pedca-joint": 45, "cpython-crosscheck": 2}
    tasks = {t["task_id"]: t for t in a["tasks"]}
    gate = [tasks[t] for t in a["subsets"]["gate"]]
    assert [t["kind"] for t in gate] == ["single"] * 3 + ["cell"] * 3
    assert {(t["item"], t["seed"]) for t in gate} == {(i, 1) for i in o.GATE_ITEMS}
    assert all(t["condition"] == "quiet" for t in gate[3:])
    assert set(a["subsets"]["gate"][3:]) <= set(a["subsets"]["main"])
    main = [tasks[t] for t in a["subsets"]["main"]]
    assert sorted((t["condition"], t["item"], t["seed"]) for t in main) == sorted(
        (c, i, s) for c in o.CONDITIONS for i in o.ITEMS for s in o.SEEDS)
    cross = [tasks[t] for t in a["subsets"]["cpython-crosscheck"]]
    assert [(t["condition"], t["item"], t["seed"]) for t in cross] == [("pedca-solo", OFF, 2), ("pedca-joint", M2BE5, 3)]
    assert len({t["task_key"] for t in a["tasks"]}) == 183
    # 시간 축이 다르면 다른 계획(같은 SHA가 아니다)
    c = o.plan_value("0" * 40, {"x": "y"}, episode_us=EP, warmup_us=WU)
    assert cs.plan_sha(c) != cs.plan_sha(a)


def test_load_plan_rejects_tampering(tmp_path):
    plan = o.plan_value("0" * 40, o.source_hashes())
    path = tmp_path / "plan.json"
    cs.immutable_json(path, plan)
    assert o.load_plan(path) == plan
    for mutate in (lambda p: p["tasks"][7].update(seed=9), lambda p: p["subsets"]["gate"].pop(),
                   lambda p: p["design"].update(seeds=[1, 2]), lambda p: p.update(git_commit="abc")):
        bad = json.loads(json.dumps(plan))
        mutate(bad)
        bad_path = tmp_path / f"bad{id(mutate)}.json"
        cs.immutable_json(bad_path, bad)
        with pytest.raises(ValueError):
            o.load_plan(bad_path)


def test_task_checks_refuse_wrong_axes():
    t = o.cell_task("quiet", M4, 1, episode_us=EP, warmup_us=WU)
    for bad in (dict(t, item="M9"), dict(t, neighbour="pedca"), dict(t, composition="vo12_be12"),
                dict(t, warmup_us=300_000), dict(t, kind="transition")):
        with pytest.raises(ValueError):
            o._check_task(bad)
    with pytest.raises(ValueError):
        o.cell_task("quiet", "not-an-item", 1)


def test_neighbour_inputs_match_existing_input_records():
    got = o.neighbour_input_records(2, (1, 2, 3, 4), episode_us=EP)
    assert got == bsi.input_records(2, 4, "spread", episode_us=EP, warmup_us=0)
    b = o.neighbour_input_records(2, o.B_STA_IDS, episode_us=EP)
    assert {r["sta_id"] for r in b} == set(o.B_STA_IDS)
    assert all(r["enqueue_us"] - r["epoch_us"] == bsi.SPREAD_OFFSETS_US[r["fragment_id"]] for r in b)


def test_cpython310_syntax():
    """다른 기계(Linux)의 CPython 3.10에서 import되는 문법인가: 3.10 문법 파서 + f-string 안의 같은 따옴표(3.12+ 전용)."""
    for path in (REPO / o.SOURCE_FILE, Path(__file__)):
        text = path.read_text(encoding="utf-8")
        ast.parse(text, feature_version=(3, 10))
        if sys.version_info < (3, 12):
            continue
        stack = []
        with path.open("rb") as handle:
            for tok in tokenize.tokenize(handle.readline):
                if tok.type == tokenize.FSTRING_START:
                    quote = tok.string.lstrip("rRbBfFuU")[:1]
                    assert not stack or stack[-1] != quote, f"{path.name}:{tok.start[0]} f-string 안 같은 따옴표"
                    stack.append(quote)
                elif tok.type == tokenize.FSTRING_END:
                    stack.pop()
                elif tok.type == tokenize.STRING and stack:
                    quote = tok.string.lstrip("rRbBfFuU")[:1]
                    assert quote != stack[-1], f"{path.name}:{tok.start[0]} f-string 안 같은 따옴표"


# ======================================================================
# 빌더 — 시뮬레이션 없이 설정·노드만
# ======================================================================
@pytest.mark.parametrize("neighbour", o.NEIGHBOURS)
def test_builder_nodes_roles_membership_activity_flows(neighbour):
    from pedca_sim.config import PhyModel
    from pedca_sim.simulator import Simulator

    condition = {"quiet": "quiet", "legacy": "legacy", "pedca": "pedca-solo"}[neighbour]
    task = o.cell_task(condition, M4, 3, episode_us=EP, warmup_us=WU)
    spec = o.build_scenario(task)
    config = spec.build(3)
    single = o.build_scenario(o.single_task(M4, 3, episode_us=EP, warmup_us=WU)).build(3)
    assert config.seed == 3 and config.phy_model is PhyModel.IDEAL and config.trace.frames
    a, b = config.bss
    assert (a.bss_id, b.bss_id) == (0, 1)
    # A는 기존 빌더의 설정 그대로(BSS 설정 값이 같다)
    (sa,) = single.bss
    for field in ("num_sta", "num_vo", "num_pedca", "activity_windows", "edca", "ap_edca", "pedca", "traffic"):
        assert getattr(a, field) == getattr(sa, field), field
    assert a.vo_flows == sa.vo_flows == (bsi.BurstSpreadFlow("spread", EP),)
    # B: AP + VO 8, BE 없음, A와 같은 값의 사본
    assert (b.num_sta, b.num_vo) == (8, 8)
    assert b.num_pedca == (0 if neighbour == "legacy" else 8)
    assert b.pedca.enabled is (neighbour != "legacy")
    assert b.vo_flows == (bsi.BurstSpreadFlow("spread", EP),)
    assert b.edca == a.edca and b.ap_edca == a.ap_edca and b.traffic == a.traffic
    assert b.edca is not a.edca and b.ap_edca is not a.ap_edca and b.pedca is not a.pedca
    if neighbour != "legacy":
        assert b.pedca == a.pedca
    assert b.activity_windows == ({i: () for i in range(1, 9)} if neighbour == "quiet" else None)
    sim = Simulator(config)
    ids = [s.id for s in sim.stations]
    assert ids == list(range(0, 25)) + list(range(100, 109))
    roles = {s.id: (s.is_ap, s.vo_enabled, bool(s.pedca_enabled)) for s in sim.stations}
    assert roles[0] == roles[100] == (True, False, False)
    assert all(roles[i] == (False, True, True) for i in range(1, 13))
    assert all(roles[i] == (False, False, False) for i in range(13, 25))
    assert all(roles[i] == (False, True, neighbour != "legacy") for i in o.B_STA_IDS)
    (phase_a,) = o.build_scenario(o.single_task(M4, 3, episode_us=EP, warmup_us=WU)).phases
    assert spec.phases == (phase_a, type(phase_a)("bss-b", WU, EP, kpi_sta_ids=o.B_STA_IDS))
    assert phase_a.kpi_sta_ids == o.A_VO_IDS and (phase_a.start_us, phase_a.end_us) == (WU, EP)


def test_cell_action_scopes():
    from pedca_sim.agent.menu import parse_combo_label

    solo = o.cell_action("solo", M4)
    assert set(solo) == {"bss"} and set(solo["bss"]) == {0}
    assert solo["bss"][0].pedca == parse_combo_label(M4)
    joint = o.cell_action("joint", M2BE5)
    assert set(joint["bss"]) == {0, 1} and set(joint["sta"]) == {0, 100}
    assert all(p.edca["aifsn"] == {"BE": 5} for p in joint["bss"].values())
    assert all(p.edca["aifsn"] == {"BE": 5} for p in joint["sta"].values())
    assert joint["bss"][0].pedca is not joint["bss"][1].pedca
    so = o.cell_action("solo", OFF)
    assert set(so["bss"]) == {0} and set(so["sta"]) == {0}
    assert so["bss"][0].pedca_enabled is False and not so["bss"][0].pedca
    jo = o.cell_action("joint", OFF)
    assert set(jo["bss"]) == {0, 1} and set(jo["sta"]) == {0, 100}
    assert all(p.pedca_enabled is False for p in jo["bss"].values())
    with pytest.raises(ValueError):
        o.cell_action("both", M4)
    # 단일 BSS 관문 작업은 K = 15 정적 셀의 행동을 그대로 쓴다
    from pedca_sim.harness.runner import describe_action

    for item, ref in ((M4, m.static_policy_spec), (M4BE5, m.static_policy_spec), (OFF, off.static_policy_spec)):
        task = o.single_task(item, 1)
        assert describe_action(o.policy_spec(task)[0]) == describe_action(ref(task)[0])


# ======================================================================
# 실제 짧은 실행 — 관문·행동 범위
# ======================================================================
@functools.lru_cache(maxsize=None)
def _measured(kind, condition, item, seed=1):
    task = (o.single_task(item, seed, episode_us=EP, warmup_us=WU) if kind == "single"
            else o.cell_task(condition, item, seed, episode_us=EP, warmup_us=WU))
    return o.measure(dict(task, task_id="t", task_key="k"))


@pytest.mark.parametrize("item", o.GATE_ITEMS)
def test_gate_quiet_two_bss_reproduces_single_bss_for_a(item):
    rs, ls, _ = _measured("single", "single", item)
    rq, lq, _ = _measured("cell", "quiet", item)
    rows, reported = o.compare_gate({"result": rs, "task": rs["task"]}, {"result": rq, "task": rq["task"]}, ls, lq)
    assert rows and all(r["equal"] for r in rows), [r for r in rows if not r["equal"]]
    assert rs["sta_stats_sha256"]["0"] == rq["sta_stats_sha256"]["0"]
    assert rs["L_A_us"] == rq["L_A_us"] and rq["L_B_us"] is None
    assert rq["bss"]["B"]["frames_sent"] == 0 and rq["checks"]["neighbour_silent"] is True
    # 프레임 다중집합(겹침 플래그 제외)은 영역 전체로도 같다 — B가 아무것도 보내지 않았다
    assert reported["area_frames_multiset_equal"]


def test_action_scope_solo_leaves_b_and_off_only_a():
    r, _, _ = _measured("cell", "pedca-solo", OFF)
    nodes = r["final_nodes"]
    assert all(not nodes[str(i)]["member"] for i in range(1, 25))
    assert all(nodes[str(i)]["member"] for i in o.B_STA_IDS)
    assert nodes["0"]["be_aifsn"] == nodes["100"]["be_aifsn"] == 3
    assert r["bss"]["A"]["ds_cts_transmissions"] == 0 and r["bss"]["B"]["ds_cts_transmissions"] > 0
    assert r["params_check"]["final_members"] == {"0": [], "1": list(o.B_STA_IDS)}
    assert all(r["final_pedca_params"][str(i)] == {k: m.M4_PEDCA[k] for k in m.PEDCA_KEYS} for i in o.B_STA_IDS)
    r5, _, _ = _measured("cell", "pedca-solo", M2BE5)
    n5 = r5["final_nodes"]
    assert n5["0"]["be_aifsn"] == 5 and all(n5[str(i)]["be_aifsn"] == 5 for i in range(1, 25))
    assert n5["100"]["be_aifsn"] == 3 and all(n5[str(i)]["be_aifsn"] == 3 for i in o.B_STA_IDS)
    from pedca_sim.agent.menu import parse_combo_label

    want = parse_combo_label(m.M2)
    assert all(r5["final_pedca_params"][str(i)] == {k: want[k] for k in m.PEDCA_KEYS} for i in range(1, 5))
    assert all(r5["final_pedca_params"][str(i)] == {k: m.M4_PEDCA[k] for k in m.PEDCA_KEYS} for i in o.B_STA_IDS)


def test_action_scope_joint_reaches_both():
    r, _, _ = _measured("cell", "pedca-joint", OFF)
    assert not any(n["member"] for n in r["final_nodes"].values())
    assert r["bss"]["A"]["ds_cts_transmissions"] == r["bss"]["B"]["ds_cts_transmissions"] == 0
    r5, _, _ = _measured("cell", "pedca-joint", M2BE5)
    assert all(n["be_aifsn"] == 5 for n in r5["final_nodes"].values())
    from pedca_sim.agent.menu import parse_combo_label

    want = parse_combo_label(m.M2)
    assert all(v == {k: want[k] for k in m.PEDCA_KEYS} for v in r5["final_pedca_params"].values())
    assert r5["params_check"]["ap_actions"] == [0, 100]


def test_legacy_neighbour_has_no_members_and_positive_l_b():
    r, _, _ = _measured("cell", "legacy", M4BE5)
    assert r["params_check"]["final_members"]["1"] == []
    assert r["bss"]["B"]["ds_cts_transmissions"] == 0 and r["bss"]["B"]["pedca_txop_successes"] == 0
    assert r["L_B_us"] > 0 and r["config_summary"]["pedca_enabled"] == [True, False]
    assert r["config_summary"]["num_pedca"] == [12, 0]


def test_check_params_catches_wrong_expectations():
    """깨뜨리기: 같은 실행을 다른 조건·항목의 기대값으로 확인하면 걸린다."""
    task = o.cell_task("pedca-solo", M2BE5, 1, episode_us=EP, warmup_us=WU)
    raw = o.run_cell(task)
    args = (raw["scenario"], raw["ep"], raw["captured"], raw["action"])
    o.check_params(task, *args)
    for bad in (dict(task, condition="pedca-joint", control="joint"), dict(task, condition="legacy", neighbour="legacy"),
                dict(task, item=M4BE5, name="M4+BE5"), dict(task, item=OFF, name="OFF")):
        with pytest.raises(ValueError):
            o.check_params(bad, *args)
    # 행동 기술이 다르면(같은 범위, 다른 값) 걸린다
    with pytest.raises(ValueError):
        o.check_params(task, raw["scenario"], raw["ep"], raw["captured"], o.cell_action("joint", M2BE5))


# ======================================================================
# 합성 측정 — 실행기·compat·crosscheck·summarize·audit
# ======================================================================
def _fake_block(rng, ids, active, ep, wu, be_scale):
    from experiments.burst_spread_measure import reconstruct

    records, success = [], {}
    for sid in ids:
        if not active:
            continue
        epoch = rng.randint(0, 9_000)
        g = 0
        while epoch < ep - bsi.TAIL_US:
            done = []
            for f, (dt, size) in enumerate(zip(bsi.SPREAD_OFFSETS_US, bsi.FRAGMENT_BYTES)):
                records.append(dict(sta_id=sid, group_id=g, fragment_id=f, size_bytes=size, epoch_us=epoch,
                                    enqueue_us=epoch + dt))
                end = min(epoch + dt + rng.randint(500, 40_000), ep)  # 성공 시각은 에피소드 안(reconstruct의 범위 검사)
                done.append(dict(enqueue_us=epoch + dt, size_bytes=size, success_us=end))
            success.setdefault(sid, []).extend(done)
            epoch += rng.randint(10_000, 22_000)
            g += 1
    if records:
        last = [r for r in records if r["sta_id"] == ids[-1]][-1]
        success[ids[-1]] = [x for x in success[ids[-1]] if x["enqueue_us"] != last["enqueue_us"]]
    measured = reconstruct(records, success, ep, wu) if records else None
    block = dict(
        L_us=None if measured is None else measured["worst_sta_fragment_p95_us"],
        group_completion_p95_us=None if measured is None else measured["worst_sta_group_completion_p95_us"],
        be=dict(model_success_bytes=0 if not be_scale else rng.randint(1, 10) * be_scale),
        ds_cts_transmissions=rng.randint(0, 50), pedca_txop_successes=rng.randint(0, 9), pedca_txop_failures=rng.randint(0, 3),
        frames_sent=0 if not active else rng.randint(1, 500))
    return block, o._fragment_columns(records, success)


def fake_measure(task, schedule=None):
    """합성 결과. 단일 BSS와 quiet의 A는 같은 난수(관문 PASS), B는 조건별. 항목 BE5는 BE 바이트를 작게(BE 보호가 걸리게)."""
    assert schedule is None
    ep, wu = task["episode_us"], task["warmup_us"]
    cond_a = "quiet" if task["condition"] in ("single", "quiet") else task["condition"]
    rng_a = random.Random(f"{cond_a}|{task['item']}|{task['seed']}")
    be_scale = 100 if task["item"].endswith("_be5") else 1000
    block_a, frag_a = _fake_block(rng_a, list(o.A_VO_IDS), True, ep, wu, be_scale)
    two = task["kind"] == "cell"
    active_b = two and task["neighbour"] != "quiet"
    rng_b = random.Random(f"B|{task['condition']}|{task['item']}|{task['seed']}")
    block_b, frag_b = _fake_block(rng_b, list(o.B_STA_IDS), active_b, ep, wu, 0)
    fp = hashlib.sha256(f"{task['condition']}|{task['item']}|{task['seed']}".encode()).hexdigest()
    if task["condition"] in ("pedca-solo", "pedca-joint") and task["item"] == M4:
        fp = hashlib.sha256(f"m4|{task['seed']}".encode()).hexdigest()
    result = dict(
        format=o.FORMAT, task=task, layout=task["layout"], condition=task["condition"], item=task["item"], seed=task["seed"],
        fingerprint=fp, sta_stats_sha256={"0": hashlib.sha256(f"{cond_a}{task['item']}{task['seed']}".encode()).hexdigest()},
        L_A_us=block_a["L_us"], L_B_us=block_b["L_us"] if two else None,
        bss={"A": block_a, **({"B": block_b} if two else {})},
        area=dict(collision_rate=rng_b.random(), event_summary=dict(rts_attempts=rng_b.randint(1, 9), txop_failures=1,
                                                                    vo_data_mpdu_mean_per_ppdu=2.5),
                  channel_transmissions=10, channel_collision_events=rng_b.randint(0, 3), frames_multiset_sha256="x"),
        applied_actions=[dict(window=1, action={})],
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, trace_complete=True,
                    ds_cts_counts_consistent=True, fifo_inputs_match=True, no_vo_drops=True,
                    neighbour_silent=True if two and task["neighbour"] == "quiet" else None))
    rl = dict(format=1, task_id=task["task_id"], task_key=task["task_key"], condition=task["condition"], item=task["item"],
              seed=task["seed"], episode_us=ep, warmup_us=wu, tail_us=bsi.TAIL_US,
              fragments={"A": frag_a, **({"B": frag_b} if two else {})})
    return o._jl(result), o._jl(rl), dict(episode_wall_s=0.0)


def _pipeline(root: Path):
    plan = o.plan_value("0" * 40, o.source_hashes(), episode_us=EP, warmup_us=WU)
    path = root / "plan.json"
    cs.immutable_json(path, plan)
    out, cross_dir = root / "main", root / "cpython"
    run = functools.partial(o.run_tasks, path, workers=0, measure_fn=fake_measure)
    with pytest.raises(ValueError, match="관문"):
        run(out, subset="main")
    first = run(out, subset="gate")
    assert first["done"] == 6 and not first["failed_this_run"]
    again = run(out, subset="gate")
    assert again == dict(first)  # 이어 달리기: 끝난 6개를 검증만 하고 건너뛴다
    assert o.run_compat(path, out)[0] == 0
    assert run(out, subset="main")["done"] == 180
    assert run(cross_dir, subset="cpython-crosscheck", compat_path=out / "compat.json")["done"] == 2
    code, cross = o.crosscheck(path, out, cross_dir, root / "cross.json")
    assert code == 0, cross
    value = o.summarize(path, out, crosscheck_path=root / "cross.json")
    code, rep = o.audit(path, out, crosscheck_path=root / "cross.json")
    assert code == 0, rep["problems"]
    return dict(plan=plan, path=path, out=out, root=root, summary=value)


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    return _pipeline(tmp_path_factory.mktemp("obss"))


def test_pipeline_summary_shape(pipeline):
    assert "작업 183" in o.plan_text(pipeline["plan"])
    v = pipeline["summary"]
    assert v["gate"]["status"] == "PASS" and v["crosscheck"]["status"] == "PASS"
    assert set(v["cells"]) == set(o.CONDITIONS) and all(set(v["cells"][c]) == set(o.ITEMS) for c in o.CONDITIONS)
    assert all(v["cells"]["quiet"][i]["L_B_mean_us"] is None for i in o.ITEMS)
    for variant in o.VARIANTS:
        for c in o.CONDITIONS:
            r = v["ranking"][variant][c]
            assert r["best"] == r["order"][0]
            means = [v["cells"][c][i]["L_A_mean_us"] for i in r["order"]]
            assert means == sorted(means)
    # 합성 BE5 바이트는 BE3 짝의 1/10 수준 → BE 보호가 BE5 항목을 뺀다(규칙은 결정 74 그대로)
    assert all(set(v["be_guard"][c]["excluded"]) <= {i for i in o.ITEMS if m.is_be5(i)} for c in o.CONDITIONS)
    assert any(v["be_guard"][c]["excluded"] for c in o.CONDITIONS)
    assert v["consistency"]["all_equal"] is True
    assert set(v["paired"][M4]) == {n for n, _, _, _ in o.PAIRS}
    md = (pipeline["out"] / "summary" / "obss_static_summary.md").read_text(encoding="utf-8")
    assert "판정 없음" in md and "교차 비용" in md
    # 판정 문장을 쓰지 않는다
    for word in ("적응 여지가 있다", "적응 여지가 없다", "통과", "불통과"):
        assert word not in md


def test_guard_matches_existing_rule(pipeline):
    """`guard_of`가 `s3_menu_v2_beguard.be_guard`의 VO4·BE12 칸과 같은 값을 낸다(입력 하나)."""
    rng = random.Random(5)
    values = {"x": {i: {"be_A_bytes": [rng.randint(0, 10_000) for _ in o.SEEDS]} for i in o.ITEMS}}
    got = o.guard_of(values, "x")
    want = bg.be_guard(list(o.ITEMS), {c: {i: values["x"][i]["be_A_bytes"] for i in o.ITEMS} for c in m.COMPOSITIONS})
    assert got == o._jl(want[o.COMPOSITION])


def _copy(pipeline, tmp_path) -> Path:
    out = tmp_path / "main"
    shutil.copytree(pipeline["out"], out)
    return out


def _cross_for(pipeline, out, tmp_path) -> Path:
    cross = cs.read_json(pipeline["root"] / "cross.json")
    cross["dir_a"] = str(out.resolve())
    path = tmp_path / "cross.json"
    cs.atomic_json(path, cross)
    return path


def test_audit_catches_record_side_file_and_summary_tampering(pipeline, tmp_path):
    plan, path = pipeline["plan"], pipeline["path"]
    tid = plan["subsets"]["main"][17]

    # 1) 기록 값과 그 SHA를 함께 고친다 → RL 조각에서 다시 계산한 L_A와 어긋난다
    out = _copy(pipeline, tmp_path / "rec")
    cross = _cross_for(pipeline, out, tmp_path / "rec")
    rec_path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(rec_path)
    rec["result"]["L_A_us"] += 1.0
    rec["result"]["bss"]["A"]["L_us"] += 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    rec_path.unlink()
    cs.atomic_json(rec_path, rec)
    code, rep = o.audit(path, out, crosscheck_path=cross)
    assert code == 1 and any("L_A" in p or "결과 SHA" in p for p in rep["problems"])

    # 2) RL 부가 파일을 바꾼다 → SHA 불일치
    out = _copy(pipeline, tmp_path / "rl")
    cross = _cross_for(pipeline, out, tmp_path / "rl")
    rec = cs.read_json(out / "tasks" / f"{tid}.json")
    rl_path = out / rec["rl_series"]["path"]
    rl = cs.read_gzip_json(rl_path)
    rl["fragments"]["A"]["success_us"][3] += 7
    rl_path.write_bytes(cs.gzip_json_bytes(rl))
    code, rep = o.audit(path, out, crosscheck_path=cross)
    assert code == 1 and any("RL 부가 파일" in p for p in rep["problems"])

    # 3) 요약의 순위·교차 비용을 바꾼다
    for name, mutate in (("rank", lambda v: v["ranking"]["original"]["legacy"]["order"].reverse()),
                         ("cost", lambda v: v["cross_cost"]["original"]["conditions"]["legacy"]["estimate"].update(mean=1.0)),
                         ("pair", lambda v: v["paired"][OFF]["legacy - quiet"]["L_A"]["estimate"].update(mean=-3.0)),
                         ("guard", lambda v: v["be_guard"]["quiet"].update(excluded=[])),
                         ("cell", lambda v: v["cells"]["pedca-joint"][M4]["be_A_bytes"].reverse()),
                         ("missing", lambda v: v["cells"]["quiet"].pop(M4)),
                         ("lb", lambda v: v["cells"]["legacy"][OFF].update(L_B_mean_us=1.0)),
                         ("consistency", lambda v: v["consistency"]["seeds"][0].update(fingerprint_equal=False))):
        out = _copy(pipeline, tmp_path / name)
        cross = _cross_for(pipeline, out, tmp_path / name)
        spath = out / "summary" / "obss_static_summary.json"
        value = cs.read_json(spath)
        before = cs.canonical(value)
        mutate(value)
        if cs.canonical(value) == before:  # 바꿔도 같은 값이면(예: 이미 빈 목록) 이 변조는 의미가 없다
            continue
        cs.atomic_json(spath, value)
        code, rep = o.audit(path, out, crosscheck_path=cross)
        assert code == 1 and rep["problems"], name


def test_resume_refuses_tampered_record_and_gate_report(pipeline, tmp_path):
    tid = pipeline["plan"]["subsets"]["gate"][0]
    # 결과만 고치고 SHA는 그대로 → 이어 달리기가 기록 검증에서 멈춘다
    out = _copy(pipeline, tmp_path / "a")
    rec_path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(rec_path)
    rec["result"]["L_A_us"] = 1.0
    rec_path.unlink()
    cs.atomic_json(rec_path, rec)
    with pytest.raises(ValueError):
        o.run_tasks(pipeline["path"], out, workers=0, measure_fn=fake_measure, subset="gate")
    # 결과와 SHA를 함께 고친다 → 기록 검증은 통과하지만 관문 보고(비교한 기록의 SHA)와 어긋나 관문 밖 작업이 막힌다
    out = _copy(pipeline, tmp_path / "b")
    rec_path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(rec_path)
    rec["result"]["L_A_us"] = 1.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    rec_path.unlink()
    cs.atomic_json(rec_path, rec)
    assert not o.gate_passed(out / "compat.json", pipeline["plan"], out)
    with pytest.raises(ValueError, match="관문"):
        o.run_tasks(pipeline["path"], out, workers=0, measure_fn=fake_measure, subset="main")
    assert o.gate_passed(pipeline["out"] / "compat.json", pipeline["plan"], pipeline["out"])
    assert not o.gate_passed(tmp_path / "없음.json", pipeline["plan"])


def test_compat_fails_when_quiet_a_differs(pipeline, tmp_path):
    """깨뜨리기: quiet 셀의 A가 단일 BSS와 다르면 관문이 FAIL이고 본 셀이 배정되지 않는다."""
    root = tmp_path
    plan = pipeline["plan"]
    path = root / "plan.json"
    cs.immutable_json(path, plan)
    out = root / "main"

    def perturbed(task, schedule=None):
        result, rl, timing = fake_measure(task, schedule)
        if task["kind"] == "cell" and task["item"] == OFF:
            result["bss"]["A"]["be"]["model_success_bytes"] += 1
        return result, rl, timing

    o.run_tasks(path, out, workers=0, measure_fn=perturbed, subset="gate")
    code, value = o.run_compat(path, out)
    assert code == 1 and value["mismatched"] == [OFF]
    with pytest.raises(ValueError, match="관문"):
        o.run_tasks(path, out, workers=0, measure_fn=perturbed, subset="main")


def test_crosscheck_detects_difference(pipeline, tmp_path):
    out = _copy(pipeline, tmp_path)
    other = tmp_path / "other"

    def perturbed(task, schedule=None):
        result, rl, timing = fake_measure(task, schedule)
        result["bss"]["A"]["ds_cts_transmissions"] += 1
        return result, rl, timing

    o.run_tasks(pipeline["path"], other, workers=0, measure_fn=perturbed, subset="cpython-crosscheck",
                compat_path=out / "compat.json")
    code, value = o.crosscheck(pipeline["path"], out, other, tmp_path / "cross.json")
    assert code == 1 and value["mismatched"] == pipeline["plan"]["subsets"]["cpython-crosscheck"]
    with pytest.raises(ValueError, match="교차 확인"):
        o.summarize(pipeline["path"], out, crosscheck_path=tmp_path / "cross.json")


def test_cpython_only_commands_refuse_other_interpreters(pipeline, monkeypatch, tmp_path):
    import platform

    monkeypatch.setattr(platform, "python_implementation", lambda: "PyPy")
    with pytest.raises(SystemExit):
        o.run_compat(pipeline["path"], pipeline["out"], tmp_path / "c.json")
    with pytest.raises(SystemExit):
        o.summarize(pipeline["path"], pipeline["out"], crosscheck_path=pipeline["root"] / "cross.json",
                    summary_dir=tmp_path)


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


def test_crosscheck_skip_record_is_summarized_and_audited(pipeline, tmp_path):
    skip = _skip_record(tmp_path, pipeline["path"], pipeline["root"] / "cross.json")
    value = o.summarize(pipeline["path"], pipeline["out"], crosscheck_path=skip, summary_dir=tmp_path / "s")
    assert value["crosscheck"]["status"] == "SKIPPED" and value["crosscheck"]["reason"] == REASON_SKIP
    code, rep = o.audit(pipeline["path"], pipeline["out"], crosscheck_path=skip,
                        summary_path=tmp_path / "s" / "obss_static_summary.json", report=tmp_path / "s" / "audit.json")
    assert code == 0, rep["problems"]
    bad = _skip_record(tmp_path, _other_plan(tmp_path, pipeline["path"]), pipeline["root"] / "cross.json", "bad.json")
    with pytest.raises(ValueError, match="이 계획"):
        o.summarize(pipeline["path"], pipeline["out"], crosscheck_path=bad, summary_dir=tmp_path / "s2")
