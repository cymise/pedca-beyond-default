"""RL 재학습 작업 묶음 3의 적대적 검증("깨뜨리기", AGENTS.md §2-9) — DESIGN-agent-policy §7.16 "적대적 검증 (작업 묶음 3)".

1. 끔 메뉴의 활성 P-EDCA 기준은 시나리오와 무관하다(결정 83 ②) — s1s2에서도 `--menu v2-be-off`면 지원 기준이 기본이고 멤버 기준
   명시는 거부한다. 검증 전에는 s3train만 막고 s1s2는 멤버 기준을 조용히 받았다(이 검증에서 고쳤다).
2. 끔 의미론을 범위 섞기로 흔든다 — BE5 항목 → 끔에서 STA·AP의 BE AIFSN(뷰와 EDCAF 실효 값)이 3으로 돌아온다; 끔 동안 STA 범위
   `pedca_enabled=True`로 BE STA를 멤버로 만들어도 다음 켬 항목("original")이 그 STA를 빼고 원래 멤버만 남긴다; 끔 동안 P-EDCA
   파라미터만 바꾸는 행동(BSS·STA 범위)은 멤버십을 되살리지 않는다; ⑦만 담은 행동도 같은 규칙.
3. S3 상한 K = 15의 평가 고정(`bindings_from`) — 기록 재사용은 **같은 정책·같은 일정**일 때만: P1\\*가 같은 항목 셋의 P2 기록을 쓰지
   않는다, BE 보호 판은 원래 판의 새 실행·K14 원래 판 기록을, 원래 판은 K14 BE 보호 판 기록을 일정이 같을 때만 쓴다.
4. 짧은 실제 실행 — 본실행 기록(결정 72 대조의 끔 정적 값)으로 미리 보면 생기는 일정: 16000 B S3b P2 = 끔 셋(펼쳐 넣기 빌더, ⑦ "off"를
   세 번 — 두 번째부터 바뀐 STA 없음), 160 B S3b P2 = M1+BE5 → 끔 → M1+BE5(BE 5 → 3 → 5와 끔 ↔ 켬 두 번).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import s3_menu_v2 as m
from experiments import s3_menu_v2_off as off
from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.menu import MENU_V2_BE_OFF
from pedca_sim.agent.types import ParamAction
from pedca_sim.scenarios import intel_1144_config

REPO = Path(__file__).resolve().parents[1]
K15 = MENU_V2_BE_OFF
OFF_INDEX = K15.index_of("OFF")


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "experiments" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")


# ======================================================================
# 1. 끔 메뉴의 지원 기준 — 시나리오와 무관(결정 83 ②)
# ======================================================================
def _cfg(argv):
    _, args = tm.parse_args(argv)
    return tm.build_config(args)


def test_an_off_menu_counts_active_pedca_by_capability_in_every_scenario():
    for argv in (["--menu", "v2-be-off"], ["--menu", "v2-be-off", "--features", "v3"],
                 ["--menu", "v2-be-off", "--active-pedca", "capable"], ["--scenario", "s3train"]):
        cfg = _cfg(argv)
        assert cfg["active_pedca_capable"] is True, argv
        assert tm.make_policy(cfg).active_pedca == "capable"
    for argv in (["--menu", "v2-be-off", "--active-pedca", "member"],
                 ["--menu", "v2-be-off", "--features", "v2", "--active-pedca", "member"],
                 ["--scenario", "s3train", "--active-pedca", "member"]):
        with pytest.raises(SystemExit):
            tm.parse_args(argv)
    # 끔이 없는 메뉴의 s1s2 기본·명시값은 그대로(작업 5·작업 묶음 1)
    assert _cfg([])["active_pedca_capable"] is False
    assert _cfg(["--menu", "v2-be", "--active-pedca", "member"])["active_pedca_capable"] is False
    assert _cfg(["--menu", "v2-be", "--active-pedca", "capable"])["active_pedca_capable"] is True


# ======================================================================
# 2. 끔 의미론 — 범위 섞기
# ======================================================================
#: 작은 설정 — 8 STA(VO 1–6 = 원래 P-EDCA 멤버, BE 7–8 = full buffer BE), 1600 B, AP 자기 EDCA 뷰(1144r1).
def _env():
    cfg = intel_1144_config(8, 1600, pedca=True, seed=1, sim_time_us=600_000, num_vo=6)
    env = PedcaEnv(cfg, window_us=50_000, enforce_standard_actions=True)
    env.reset(1)
    return env


def _members(env):
    return sorted(s.id for s in env.sim.stations if not s.is_ap and s.pedca_enabled)


def _be_aifsn(env):
    """노드마다 (EDCA 뷰의 BE AIFSN, BE EDCAF가 실제로 쓰는 값)."""
    return {s.id: (s.edca_params.aifsn["BE"], s.edcafs["BE"].aifsn) for s in env.sim.stations}


def test_be5_then_off_puts_be3_back_on_every_node():
    env = _env()
    be5 = next(i for i, it in enumerate(K15.items) if it.be_aifsn == 5)
    env.step(K15[be5])
    assert set(_be_aifsn(env).values()) == {(5, 5)}
    r = env.step(K15[OFF_INDEX])
    assert set(_be_aifsn(env).values()) == {(3, 3)}           # STA·AP 모두, 뷰와 EDCAF 실효 값
    assert _members(env) == []
    assert K15.applied_problems(OFF_INDEX, r.info) == [] and K15.live_problems(OFF_INDEX, env.sim) == []


def test_original_drops_a_member_injected_by_sta_scope_while_off():
    env = _env()
    env.step(K15[OFF_INDEX])
    env.step({"sta": {7: ParamAction(pedca_enabled=True)}})   # 끔 동안 BE STA 7을 STA 범위로 멤버로(AS-2 경로)
    assert _members(env) == [7]
    r = env.step(K15[2])                                       # 켬 항목 = ⑦ "original"
    assert _members(env) == [1, 2, 3, 4, 5, 6]
    assert r.info["pedca_members"]["changed"] == [1, 2, 3, 4, 5, 6, 7]
    assert K15.applied_problems(2, r.info) == []
    assert K15.live_problems(2, env.sim, env.original_pedca_members) == []


def test_parameter_actions_while_off_do_not_revive_membership():
    env = _env()
    env.step(K15[OFF_INDEX])
    six = dict(K15.items[3].action.pedca)
    env.step({"all": ParamAction(pedca=six)})                  # BSS 범위 P-EDCA 파라미터만
    env.step({"sta": {2: ParamAction(pedca=six)}})             # STA 범위 P-EDCA 파라미터만(자기 뷰로 분리)
    assert _members(env) == []
    r = env.step({"pedca_members": "off"})                     # ⑦만 담은 행동 — 이미 꺼져 있으면 바뀐 STA 없음
    assert r.info["pedca_members"]["changed"] == [] and _members(env) == []
    r = env.step({"pedca_members": "original"})
    assert _members(env) == [1, 2, 3, 4, 5, 6] and r.info["pedca_members"]["changed"] == [1, 2, 3, 4, 5, 6]


# ======================================================================
# 3. S3 상한 K = 15 — 평가 고정의 재사용 규칙
# ======================================================================
A, B, C = m.M1, m.M2, cs.M4 + "_be5"
OFF = off.OFF


def _k14_world():
    """칸마다 K14 일정(원래 판·BE 보호 판)과 출처. 크기·시나리오별로 경우를 하나씩 심는다."""
    k14 = {  # (크기, 시나리오) → {원래 판: (P1*, P2), BE 보호 판: (P1*, P2)}
        (16000, "S3a"): dict(original=([A] * 3, [C, C, C]), beguard=([A] * 3, [C, C, C])),
        (16000, "S3b"): dict(original=([A] * 3, [A, B, A]), beguard=([A] * 3, [A, B, A])),
        (160, "S3a"): dict(original=([A] * 3, [A, B, A]), beguard=([A] * 3, [A, C, A])),
        (160, "S3b"): dict(original=([A] * 3, [A, B, A]), beguard=([A] * 3, [A, C, A])),
    }
    ref, tasks, n = [], [], 0
    for (p, sc), v in k14.items():
        for k, pol in enumerate(off.CHANGED_POLICIES):
            for s in m.EVAL_SEEDS:
                s3_tid = f"task-{p}-{sc}-{pol}-{s}"
                o, g = v["original"][k], v["beguard"][k]
                ref.append(dict(payload=p, scenario=sc, policy=pol, seed=s, s3_task_id=s3_tid,
                                original=dict(schedule=o, source=["s3", s3_tid]),
                                beguard=dict(schedule=g, source=["s3", s3_tid] if g == o else ["beguard", f"bg-{s3_tid}"])))
    for v in off.VARIANTS:
        for (p, sc) in k14:
            for pol in off.CHANGED_POLICIES:
                for s in m.EVAL_SEEDS:
                    tasks.append(dict(task_id=f"off-{n:03d}", stage="evaluation", variant=v, payload=p, scenario=sc,
                                      policy=pol, seed=s))
                    n += 1
    return dict(k14_reference=ref, tasks=tasks)


def _selection(per):
    """per[(판, 크기, 시나리오)] = (P1* 항목, P2 일정) → `select_both` 모양의 최소 선택."""
    out = {}
    for v in off.VARIANTS:
        out[v] = {}
        for p in m.PAYLOADS:
            out[v][str(p)] = dict(p1star_by_scenario={sc: per[(v, p, sc)][0] for sc in m.SCENARIOS},
                                  p2_schedule_by_scenario={sc: per[(v, p, sc)][1] for sc in m.SCENARIOS})
    return out


def test_evaluation_bindings_reuse_only_the_same_policy_and_the_same_schedule():
    plan = _k14_world()
    sel = _selection({
        # 16000 S3a: K15 원래 판 P1* = C인데 K14 원래 판 P2가 C 셋 — 정책이 달라 P2 기록을 쓰면 안 된다(실행).
        ("original", 16000, "S3a"): (C, [C, C, C]), ("beguard", 16000, "S3a"): (A, [C, C, C]),
        # 16000 S3b: 두 판 다 P2 = 끔 셋 → 원래 판은 실행, BE 보호 판은 원래 판의 새 실행을 쓴다.
        ("original", 16000, "S3b"): (A, [OFF] * 3), ("beguard", 16000, "S3b"): (A, [OFF] * 3),
        # 160 S3a: BE 보호 판 K15 P2 = K14 원래 판 P2(보호 판 K14와 다름) → S3 기록 재사용.
        ("original", 160, "S3a"): (A, [A, B, A]), ("beguard", 160, "S3a"): (A, [A, B, A]),
        # 160 S3b: 원래 판 K15 P2 = K14 BE 보호 판 P2 → BE 보호 판 기록 재사용. BE 보호 판은 끔이 든 다른 일정 → 실행.
        ("original", 160, "S3b"): (A, [A, C, A]), ("beguard", 160, "S3b"): (A, [A, OFF, A]),
    })
    b = off.bindings_from(plan, sel)
    by = {(t["variant"], t["payload"], t["scenario"], t["policy"], t["seed"]): (t["task_id"], b[t["task_id"]])
          for t in plan["tasks"]}
    for s in m.EVAL_SEEDS:
        s3 = f"task-16000-S3a-P1star-{s}"
        tid, x = by[("original", 16000, "S3a", "P1star", s)]
        assert x["action"] == "run" and x["source"] == ["off", tid] and x["changed"]
        assert by[("original", 16000, "S3a", "P2", s)][1]["source"] == ["s3", f"task-16000-S3a-P2-{s}"]
        assert by[("beguard", 16000, "S3a", "P1star", s)][1]["source"] == ["s3", s3]
        tid_o, xo = by[("original", 16000, "S3b", "P2", s)]
        _, xg = by[("beguard", 16000, "S3b", "P2", s)]
        assert xo["action"] == "run" and xg["action"] == "reuse" and xg["source"] == ["off", tid_o]
        _, x = by[("beguard", 160, "S3a", "P2", s)]
        assert x["action"] == "reuse" and x["source"] == ["s3", f"task-160-S3a-P2-{s}"] and x["changed"]
        _, x = by[("original", 160, "S3b", "P2", s)]
        assert x["action"] == "reuse" and x["source"] == ["beguard", f"bg-task-160-S3b-P2-{s}"] and x["changed"]
        tid_g, x = by[("beguard", 160, "S3b", "P2", s)]
        assert x["action"] == "run" and x["source"] == ["off", tid_g]
    runs = sorted({(x["variant"], x["policy"], tuple(x["schedule"])) for x in b.values() if x["action"] == "run"})
    assert runs == [("beguard", "P2", (A, OFF, A)), ("original", "P1star", (C, C, C)), ("original", "P2", (OFF, OFF, OFF))]


# ======================================================================
# 4. 짧은 실제 실행 — 실제 기록으로 미리 보이는 끔 일정
# ======================================================================
TRANS_G = dict(episode_us=300_000, warmup_us=50_000, window_us=50_000)


def _eval_task(payload, scenario, policy, seed):
    t = next(x for x in m.enumerate_tasks("menu_v2_be") if x["stage"] == "evaluation" and (x["payload"], x["scenario"], x["policy"],
                                                                               x["seed"]) == (payload, scenario, policy, seed))
    return dict(t, **TRANS_G)


def test_smoke_all_off_p2_on_the_16000_b_spread_builder():
    result, _, _ = off.measure(_eval_task(16000, "S3b", "P2", 20), [OFF] * 3)
    pc = result["params_check"]
    assert pc["mode"] == "param_off" and pc["window_pedca_on"] == [False] * 5 and pc["off_windows"] == 5
    assert pc["ds_cts_frames_in_off_spans"] == 0 and pc["final_members_on"] is False
    acts = [a["action"] for a in result["applied_actions"]]
    assert [a["pedca_members"] for a in acts] == ["off"] * 3 and result["be_aifsn_schedule"] == [3, 3, 3]
    assert result["checks"]["rejections"] == 0 and result["standard"] is True


def test_smoke_be5_off_be5_p2_flips_be_aifsn_and_membership_twice():
    result, _, _ = off.measure(_eval_task(160, "S3b", "P2", 20), [A + "_be5", OFF, A + "_be5"])
    pc = result["params_check"]
    assert pc["window_pedca_on"] == [True, False, False, True, True] and pc["ds_cts_frames_in_off_spans"] == 0
    assert [a["action"]["pedca_members"] for a in result["applied_actions"]] == ["original", "off", "original"]
    assert result["be_aifsn_schedule"] == [5, 3, 5] and pc["final_members_on"] is True


# ======================================================================
# 5. 평가 스크립트 — K = 15·지원 기준 체크포인트(시험이 없던 경로)
# ======================================================================
def test_evaluation_turns_on_capability_from_the_checkpoint_and_refuses_a_mix(tmp_path):
    from pedca_sim.agent.menu import MENU_K8
    from pedca_sim.agent.menu_rl import MenuQPolicy

    em = _load("eval_menu_rl")
    paths = {}
    for mode in ("capable", "member"):
        policy = MenuQPolicy(K15, feature_set="v3", seed=1, active_pedca=mode)
        paths[mode] = tmp_path / f"{mode}.json"
        policy.save(paths[mode])
    capable = em.load_learned([str(paths["capable"])])
    assert capable[0].active_pedca == "capable" and len(capable[0].menu) == 15
    options = em.eval_env_options(capable, obs_window_us=1_000_000, reward="v3")
    assert options.active_pedca_capable is True and options.obs_v3 is True
    member = em.load_learned([str(paths["member"])])
    assert em.eval_env_options(member, obs_window_us=1_000_000, reward="v3").active_pedca_capable is False
    with pytest.raises(ValueError, match="섞였다"):
        em.eval_env_options(em.load_learned([str(paths["capable"]), str(paths["member"])]), obs_window_us=1_000_000)
    # 기준 정책(P1-M3·P2)은 결정 14 메뉴에서 꺼낸다 — K = 15의 "M3"은 다른 조합이다
    assert em.baseline_menu(K15) is MENU_K8
