"""RL 재학습 작업 묶음 2 B — 결정 79의 학습 에피소드와 `train_menu_rl.py --scenario s3train` 배선 (DESIGN-agent-policy §7.14 B).

1. 계획 — 순서쌍(서로 다른 조성) 균등 무작위, 결정적, 시뮬레이션 seed가 다른 범위와 겹치지 않음.
2. 시나리오 — 8 s = warm-up 1 s + A 3.5 s + B 3.5 s, S3 빌더 그대로(24 STA, 활동 일정, 16000 B 펼쳐 넣기, BE TXOP U[1500, 5000] µs),
   결정 38 시각과 학습 env 선택지. 검증 시나리오 S3a·S3b.
3. 짧은 실제 에피소드(축소 구간) — 전이·조성 전환·메뉴 적용 확인·보상 v3.
4. 스크립트 — s3train이 고정하는 선택지, 충돌 거부, dry-run, `--resume` 키.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

from experiments import menu_rl_s3train as s3t
from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.menu_rl import V3_Q_INIT, V3_Q_INIT_TABQ, MenuQPolicy
from pedca_sim.agent.menu_train import S3T_SIM_SEED_BASE, SIM_SEED_BASE, EpisodeTask, collect_episode, round_plan_s3

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")


# ======================================================================
# 1. 계획
# ======================================================================
def test_s3train_plan_draws_ordered_pairs_of_different_compositions_deterministically():
    assert len(s3t.S3T_PAIRS) == 6 and all(a != b for a, b in s3t.S3T_PAIRS)
    assert set(s3t.S3T_PAIRS) == {(a, b) for a in s3t.S3T_COMPOSITIONS for b in s3t.S3T_COMPOSITIONS if a != b}
    plan = round_plan_s3(0, 3, 10, s3t.S3T_PAIRS)
    assert plan == round_plan_s3(0, 3, 10, s3t.S3T_PAIRS) and plan != round_plan_s3(1, 3, 10, s3t.S3T_PAIRS)
    assert [t.sim_seed for t in plan] == [S3T_SIM_SEED_BASE + 3_000 + w for w in range(10)]
    assert all(t.kind == "S3T" and t.compositions in s3t.S3T_PAIRS for t in plan)
    assert round_plan_s3(0, 3, 4, s3t.S3T_PAIRS) == plan[:4]          # 앞 워커는 에피소드 수와 무관
    seen = {t.compositions for r in range(1, 21) for t in round_plan_s3(0, r, 10, s3t.S3T_PAIRS)}
    assert seen == set(s3t.S3T_PAIRS)
    # seed 범위: 선택 1–3·독립 4–8·9–28·작업 5 학습(100,000 + 1,000·r + w, r ≤ 899)과 겹치지 않는다
    assert min(t.sim_seed for t in round_plan_s3(0, 1, 1, s3t.S3T_PAIRS)) > SIM_SEED_BASE + 1_000 * 899 + 999
    assert plan[0].scenario_key == f"S3T-{plan[0].compositions[0]}>{plan[0].compositions[1]}"
    with pytest.raises(ValueError, match="서로 다른"):
        round_plan_s3(0, 1, 2, [("vo4_be12", "vo4_be12")])
    with pytest.raises(ValueError, match="라운드"):
        round_plan_s3(0, 0, 2, s3t.S3T_PAIRS)


# ======================================================================
# 2. 시나리오
# ======================================================================
def test_s3train_scenario_is_the_s3_builder_with_decision_79_lengths():
    spec = s3t.s3train_scenario("vo4_be12", "vo12_be0")
    assert spec.env_options == s3t.S3T_ENV and spec.window_us == 500_000
    assert [(p.start_us, p.end_us) for p in spec.phases] == [(1_000_000, 4_500_000), (4_500_000, 8_000_000)]
    assert [list(p.kpi_sta_ids) for p in spec.phases] == [[1, 2, 3, 4], list(range(1, 13))]
    config = spec.build(5)
    assert config.sim_time == 8_000_000
    (bss,) = config.bss
    (flow,) = bss.vo_flows
    assert type(flow).__name__ == "BurstSpreadFlow" and flow.arrival == "spread" and flow.episode_us == 8_000_000
    for edca in (bss.edca, bss.ap_edca):
        assert edca.txop_limit_random["BE"] == (1500, 5000)
    acts = bss.activity_windows
    assert 1 not in acts and 4 not in acts   # VO 1–4는 두 구간 모두 활성(키 생략)
    assert list(acts[5]) == [(4_500_000, 8_000_000)] and list(acts[13]) == [(0, 4_500_000)]
    assert s3t.composition_at("vo4_be12", "vo12_be0", 4_000_000) == "vo4_be12"
    assert s3t.composition_at("vo4_be12", "vo12_be0", 4_500_000) == "vo12_be0"
    with pytest.raises(ValueError, match="서로 다른"):
        s3t.s3train_layout("vo4_be12", "vo4_be12")
    val = s3t.validation_scenario("S3b")
    assert val.window_us == 500_000 and val.build(24).sim_time == 18_000_000 and len(val.phases) == 3
    assert [s3t.validation_composition_at("S3b", t) for t in (0, 6_000_000, 17_500_000)] == [
        "vo12_be12", "vo12_be0", "vo12_be12"]
    params = dict(kind="S3T", a="vo12_be12", b="vo4_be12", warmup_us=1_000_000, phase_us=3_500_000, window_us=500_000,
                  env_options=s3t.env_options_dict(s3t.S3T_ENV))
    assert s3t.scenario_from_params(params).name == "S3T-vo12_be12-vo4_be12"
    with pytest.raises(ValueError, match="종류"):
        s3t.scenario_from_params(dict(kind="S9"))


def test_a_short_real_s3train_episode_switches_composition_and_logs_reward_v3():
    """축소(구간 0.5 s → 2 s): 결정 T = 1.0·1.5 s, s′ = 1.5·2.0 s. 창 [1.0, 2.0)은 A·B 활성의 합집합."""
    task = EpisodeTask(round=1, worker=0, kind="S3T", num_sta=None, sim_seed=S3T_SIM_SEED_BASE + 1_000,
                       explore_seed=7, compositions=("vo4_be12", "vo12_be0"))
    spec = s3t.s3train_scenario("vo4_be12", "vo12_be0", phase_us=500_000)
    policy = MenuQPolicy(MENU_V2_BE, feature_set="v3", q_init=V3_Q_INIT, seed=1)
    res = collect_episode((task, spec, policy.snapshot(), 1.0))
    ts = res["transitions"]
    assert len(ts) == 2 and res["action_windows"] == [[1_000_000, 1_500_000], [1_500_000, 2_000_000]]
    assert ts[0].features.num_active_sta == 16 and ts[0].features.num_active_pedca == 4
    assert ts[1].next_features.num_active_sta == 24 and ts[1].next_features.num_active_pedca == 12   # 합집합
    for t, b in zip(ts, res["be_starvation"]):
        assert b in (0, 1)
        nxt = t.next_features
        assert t.reward == -(nxt.mean_latency_us / 16_000 + nxt.worst_vo_p95_us / 16_000 + nxt.collision_rate + b)
    assert res["rejections"] == 0 and all(m == "explore" for m in res["modes"])


# ======================================================================
# 4. 스크립트
# ======================================================================
def test_s3train_option_fixes_the_decisions_settings_and_refuses_conflicts(tmp_path, capsys):
    _, args = tm.parse_args(["--scenario", "s3train"])
    cfg = tm.build_config(args)
    # 결정 81·83(2026-11-06)으로 기본이 메뉴 K = 15·TabularQ q_init −24·활성 P-EDCA 지원 기준이 됐다(시범 1의 v2-be·−37은 명시로 재현 —
    # `tests/test_rl_wp3_training.py`). 결정 135 ①(2026-11-23)으로 메뉴 기본이 메뉴 v3 K = 13(`v3-be-off`) — K = 15는 `--menu v2-be-off`.
    assert (cfg["menu_name"], cfg["feature_set"], cfg["reward"], cfg["window_ms"], cfg["obs_window_ms"]) == (
        "v3-be-off", "v3", "v3", 500.0, 1000.0)
    assert cfg["worst_p95_queue_age"] and cfg["obs_v3"] and cfg["policy"]["q_init"] == V3_Q_INIT_TABQ == -24.0
    assert cfg["active_pedca_capable"] is True and V3_Q_INIT == -33.0   # 도출 규칙의 값(2026-11-24 표준 타이밍 재도출), 기본 아님
    assert cfg["s3train"]["pairs"] == [list(p) for p in s3t.S3T_PAIRS] and cfg["s3train"]["phase_us"] == 3_500_000
    assert cfg["s3train"]["sim_seed_base"] == 1_000_000 and cfg["warmup_windows"] == 2 and cfg["validation"] is None
    assert not tm.make_policy(cfg).placeholder_constants
    _, again = tm.parse_args(["--scenario", "s3train", "--menu", "v2-be", "--q-init", "-30"])
    assert tm.build_config(again)["policy"]["q_init"] == -30.0
    for bad in (["--menu", "v2"], ["--features", "v2"], ["--reward", "v2"], ["--window-ms", "250"],
                ["--obs-window-ms", "2000"], ["--allow-placeholder-constants"], ["--s3-phase-s", "0.3"],
                ["--validate-every", "1", "--validate-seeds", "20,24"], ["--validate-every", "1", "--validate-episode-s", "3"]):
        with pytest.raises(SystemExit):
            tm.parse_args(["--scenario", "s3train", *bad])
    with pytest.raises(SystemExit):
        tm.parse_args(["--validate-every", "1"])        # s1s2에는 검증이 없다
    for key in ("scenario", "s3train"):
        assert key in tm.RESUME_KEYS
    _, old = tm.parse_args([])
    old_cfg = {k: v for k, v in tm.build_config(old).items() if k not in ("scenario", "s3train", "validation")}
    tm._check_resume(tm.build_config(old), old_cfg)   # 키가 없던 이전 결과 = s1s2
    assert tm.main(["--scenario", "s3train", "--dry-run", "--rounds", "2", "--validate-every", "2",
                    "--out", str(tmp_path / "x")]) == 0
    text = capsys.readouterr().out
    assert "s3train(결정 79)" in text and "VO 16000 B" in text and "검증(보고 전용)" in text and "S3T-" in text
    assert not (tmp_path / "x").exists()


# ======================================================================
# 5. 시범 학습 배선 (작업 묶음 2 E) — 축소판 한 라운드: PyPy 워커 + CPython 학습자 + 검증 곡선 + BE5 비율
# ======================================================================
def test_tiny_s3train_pilot_logs_validation_curves_wall_times_and_the_be5_share(tmp_path, capsys):
    import csv
    import json
    import shutil

    python = shutil.which("pypy3") or sys.executable
    out = tmp_path / "pilot"
    argv = ["--scenario", "s3train", "--algo", "tabq", "--seed", "1", "--rounds", "1", "--episodes", "2",
            "--s3-phase-s", "0.5", "--worker-python", python, "--workers", "2", "--validate-every", "1",
            "--validate-seeds", "24", "--validate-episode-s", "4.5", "--out", str(out)]
    logs: list[str] = []
    assert tm.main(argv, log=logs.append) == 0
    capsys.readouterr()
    (curve,) = list(csv.DictReader((out / "curve.csv").open(encoding="utf-8")))
    for key in tm.CURVE_COLUMNS_S3T + ["round_wall_s", "episode_wall_max_s"]:
        assert curve[key] != ""
    assert float(curve["validation_wall_s"]) > 0 and int(curve["transitions"]) == 4
    assert 0.0 <= float(curve["b_mean"]) <= 1.0
    trans = list(csv.DictReader((out / "transitions.csv").open(encoding="utf-8")))
    assert set(tm.transition_columns("v3", "s3train")) == set(trans[0]) and len(trans) == 4
    assert {r["composition"] for r in trans} <= set(s3t.S3T_COMPOSITIONS) and {r["b"] for r in trans} <= {"0", "1"}
    n_vo12 = sum(r["composition"] == "vo12_be12" for r in trans)
    assert int(curve["n_vo12_be12"]) == n_vo12
    if n_vo12:
        be5 = sum(r["composition"] == "vo12_be12" and r["action_name"].endswith("be5") for r in trans) / n_vo12
        assert float(curve["be5_vo12_be12"]) == be5
    val = list(csv.DictReader((out / "validation.csv").open(encoding="utf-8")))
    assert [(r["scenario"], r["seed"]) for r in val] == [("S3a", "24"), ("S3b", "24")]
    assert all(int(r["decisions"]) == 7 and r["phase3_worst_p95_us"] != "" for r in val)
    assert (out / "validation.md").exists() and any("검증 S3a" in m for m in logs)
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["scenario"] == "s3train" and cfg["validation"]["seeds"] == [24] and cfg["worker_python"] == python
    final = json.loads((out / "final.json").read_text(encoding="utf-8"))
    assert final["format"] == "menu-q/3" and final["placeholder_constants"] is False and final["q_init"] == -24.0   # 결정 81
