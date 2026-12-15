"""메뉴 RL 학습 선택지 `--huber-delta`·`--tick-accel`(2026-11-26 — PREREG-rl-capture-followup §3, 결정 164·166 (마))의 회귀 검사.

1. 기본 불변 — 두 선택지를 주지 않거나 기본값을 명시하면 config.json·작업 JSON에 새 키가 없고 이 선택지 전과 같다(설정·작업 다이제스트는
   `test_menu_rl_s3train_tr.DEFAULT_DIGESTS`가 이 선택지 전 코드의 값으로 지킨다 — 여기서는 키가 없음과 명시 기본 = 무지정을 본다).
2. 기록 — 켜면 최상위 `huber_delta`·`tick_accel`만 더해지고, 작업 JSON은 시나리오 설명마다 `tick_accel: true` 하나만 더해진다.
3. 잘못된 값 거부 — TabularQ의 κ, 0·음수·NaN·inf, 시나리오 설명의 true 아닌 표시.
4. κ가 정책·스냅샷·저장된 체크포인트 meta(`config.huber_delta`)에 닿는다.
5. 틱 플래그가 워커 경로의 `SimConfig`에 닿는다 — 워커 함수(`menu_rl_worker.scenario_from_params`), `run_job`, pickle(프로세스 풀),
   PyPy 하위 프로세스. 끈 쪽은 플래그 셋이 끔이고, 켠 쪽도 세 플래그 밖의 설정은 같다.
6. 옛 설정(키 없음) — 기본으로 읽고, `--resume` 비교·체크포인트 κ 대조.
7. 짧은 실제 학습 — 틱 가속을 켠 TabularQ 짧은 학습이 이 선택지 전 코드의 골든 결과(`SHORT_DIGESTS`)와 설정 텍스트 밖에서 같고,
   κ를 바꾼 DQN 짧은 학습의 `final.npz`에 κ가 남으며 이어 달리기가 κ 혼합을 거부한다.
"""
from __future__ import annotations

import copy
import importlib
import inspect
import json
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experiments import menu_rl_s3train_tr as s3tr
from experiments import menu_rl_tick as mtick
from pedca_sim.agent import load_menu_policy
from pedca_sim.agent.menu_worker import job_json, run_job

REPO = Path(__file__).resolve().parents[1]
PYPY = shutil.which("pypy3")
trt = importlib.import_module("test_menu_rl_s3train_tr")   # 짧은 학습 인자·골든 다이제스트·다이제스트 함수를 그대로 쓴다
tm = trt.tm

#: 6-2 본 학습(DQN) 인자 — `experiments/results/std16/_scripts/phaseC/dqn_determinism.zsh`와 같다(워커·출력 제외).
MAIN_DQN = ["--scenario", "s3train", "--episodes", "10", "--rounds", "80", "--validate-every", "5", "--menu", "v3-be-off",
            "--q-init", "-24", "--active-pedca", "capable", "--algo", "dqn", "--seed", "1"]
MAIN_TABQ = [a if a != "dqn" else "tabq" for a in MAIN_DQN]
NEW_KEYS = ("huber_delta", "tick_accel")


def _cfg(argv: list[str]) -> dict:
    cfg = tm.build_config(tm.parse_args(argv)[1])
    cfg.pop("git_head")
    return cfg


def _jobs(cfg: dict) -> list[dict]:
    jobs = [tm.scenario_params(t, cfg) for r in (1, 2, 80) for t in tm.plan_round(cfg, r)]
    return jobs + [tm.scenario_params(t, cfg) for t in tm.validation_tasks(cfg, 5)]


# ======================================================================
# 1·2. 기본 불변과 기록
# ======================================================================
def test_default_kappa_is_the_menu_dqn_constructor_default():
    from pedca_sim.agent.menu_dqn import MenuDQNPolicy

    assert inspect.signature(MenuDQNPolicy.__init__).parameters["huber_delta"].default == tm.DQN_HUBER_DELTA_DEFAULT == 1.0


@pytest.mark.parametrize("argv", [MAIN_DQN, MAIN_TABQ, ["--algo", "dqn"], []])
def test_defaults_add_no_keys_and_an_explicit_default_kappa_is_the_same(argv):
    cfg = _cfg(argv)
    assert not any(k in cfg for k in NEW_KEYS)
    if "dqn" in argv:
        assert _cfg(argv + ["--huber-delta", "1.0"]) == _cfg(argv + ["--huber-delta", "1"]) == cfg
        assert tm.huber_delta_of(cfg) == 1.0
    else:
        assert tm.huber_delta_of(cfg) is None
    assert tm.tick_accel_of(cfg) is False and tm._options_text(cfg) == ""
    if cfg["scenario"] == "s3train":
        assert not any(mtick.TICK_ACCEL_KEY in j for j in _jobs(cfg))


def test_main_dqn_config_matches_the_6_2_config_with_the_options_off():
    """6-2 본 학습 DQN seed 1의 config.json(개발 기계, 8806b5b)과 — 실행 환경 키를 빼면 — 같다(새 키 없음)."""
    path = REPO / "experiments/results/std16/6-2_main_rl_20261123/main_dqn_s1/config.json"
    if not path.exists():
        pytest.skip("6-2 결과가 이 기계에 없다")
    saved = json.loads(path.read_text(encoding="utf-8"))
    cfg = _cfg(MAIN_DQN + ["--worker-python", saved["worker_python"], "--workers", str(saved["workers"])])
    assert {k: v for k, v in saved.items() if k != "git_head"} == cfg
    tm._check_resume(cfg, saved)


def test_options_are_recorded_as_two_top_level_keys_and_one_job_marker():
    base = _cfg(MAIN_DQN)
    on = _cfg(MAIN_DQN + ["--huber-delta", "1e9", "--tick-accel"])
    assert {k for k in set(on) | set(base) if on.get(k) != base.get(k)} == set(NEW_KEYS)
    assert on["huber_delta"] == 1e9 and on["tick_accel"] is True and on["policy"] == base["policy"]
    assert json.loads(json.dumps(on)) == on                    # config.json에 그대로 쓰인다(유한수)
    assert tm.huber_delta_of(on) == 1e9 and tm.tick_accel_of(on)
    assert "Huber κ 1e+09" in tm._options_text(on) and "틱 가속" in tm._options_text(on)
    jobs_on, jobs_off = _jobs(on), _jobs(base)
    assert all(j.pop(mtick.TICK_ACCEL_KEY) is True for j in jobs_on) and jobs_on == jobs_off
    only_kappa = _cfg(MAIN_DQN + ["--huber-delta", "0.5"])
    assert only_kappa["huber_delta"] == 0.5 and "tick_accel" not in only_kappa
    only_tick = _cfg(MAIN_TABQ + ["--tick-accel"])
    assert only_tick["tick_accel"] is True and "huber_delta" not in only_tick


# ======================================================================
# 3. 잘못된 값
# ======================================================================
@pytest.mark.parametrize("extra", [
    ["--algo", "tabq", "--huber-delta", "1"],
    ["--algo", "dqn", "--huber-delta", "0"],
    ["--algo", "dqn", "--huber-delta", "-1"],
    ["--algo", "dqn", "--huber-delta", "nan"],
    ["--algo", "dqn", "--huber-delta", "inf"],
    ["--algo", "dqn", "--huber-delta", "abc"],
])
def test_invalid_kappa_is_rejected(extra, capsys):
    with pytest.raises(SystemExit):
        tm.parse_args(extra)
    assert "--huber-delta" in capsys.readouterr().err


@pytest.mark.parametrize("marker", [False, 1, "true", None])
def test_scenario_marker_must_be_true(marker):
    params = tm.scenario_params(tm.plan_round(_cfg(MAIN_DQN), 1)[0], _cfg(MAIN_DQN))
    with pytest.raises(ValueError, match="tick_accel"):
        mtick.scenario_from_params(dict(params, tick_accel=marker))


# ======================================================================
# 4. κ → 정책·스냅샷·체크포인트
# ======================================================================
@pytest.mark.parametrize("kappa", [None, "1e9", "0.25"])
def test_kappa_reaches_the_policy_and_the_saved_meta(kappa, tmp_path):
    cfg = _cfg(MAIN_DQN + ([] if kappa is None else ["--huber-delta", kappa]))
    want = 1.0 if kappa is None else float(kappa)
    policy = tm.make_policy(cfg)
    assert policy.huber_delta == want and policy.snapshot()["config"]["huber_delta"] == want
    path = policy.save(tmp_path / "p.npz")
    assert load_menu_policy(path).huber_delta == want
    if kappa is None:   # 기본 κ의 정책은 이 선택지 전 생성 호출(κ 인자 없음)과 같은 가중치·설정이다
        from pedca_sim.agent.menu_dqn import MenuDQNPolicy

        ref = copy.deepcopy(cfg)
        pol = ref["policy"]
        old = MenuDQNPolicy(tm.ActionMenu.from_dict(ref["menu"]), hidden=pol["hidden"], lr=pol["lr"], gamma=pol["gamma"],
                            batch_size=pol["batch_size"], buffer_size=pol["buffer_size"], target_sync=pol["target_sync"],
                            train_steps=ref["dqn_steps"], q_init=pol["q_init"], epsilon=ref["epsilon"]["start"],
                            use_active_sta=ref["use_active_sta"], seed=tm.derive_seed(ref["seed"], "menu-rl-init"),
                            feature_set="v3", active_pedca="capable", allow_placeholder=False)
        a, b = policy.snapshot(), old.snapshot()
        assert a["config"] == b["config"] and all((x == y).all() for x, y in zip(a["weights"], b["weights"]))


# ======================================================================
# 5. 틱 플래그 → 워커 경로의 SimConfig
# ======================================================================
def _flags(config) -> tuple:
    return tuple(getattr(config, f) for f in mtick.TICK_ACCEL_FLAGS)


def _without_flags(config) -> str:
    for f in mtick.TICK_ACCEL_FLAGS:
        setattr(config, f, False)
    return repr(config)


def test_tick_flags_reach_the_simconfig_through_the_worker_function_and_pickle():
    from experiments import menu_rl_worker

    off, on = _cfg(MAIN_DQN), _cfg(MAIN_DQN + ["--tick-accel"])
    tasks = tm.plan_round(off, 1)[:2] + tm.validation_tasks(off, 5)[:1] + tm.validation_tasks(off, 5)[-1:]
    for task in tasks:
        seed = task.sim_seed
        line_off = job_json(0, task, tm.scenario_params(task, off), {}, 0.0)
        line_on = job_json(0, task, tm.scenario_params(task, on), {}, 0.0)
        assert line_on != line_off and json.loads(line_on)["scenario"][mtick.TICK_ACCEL_KEY] is True
        spec_off = menu_rl_worker.scenario_from_params(json.loads(line_off)["scenario"])
        spec_on = menu_rl_worker.scenario_from_params(json.loads(line_on)["scenario"])
        assert (spec_on.name, spec_on.window_us, spec_on.phases, spec_on.env_options) == \
               (spec_off.name, spec_off.window_us, spec_off.phases, spec_off.env_options)
        c_off, c_on = spec_off.build(seed), spec_on.build(seed)
        assert _flags(c_off) == (False, False, False) and _flags(c_on) == (True, True, True)
        assert _without_flags(c_on) == _without_flags(spec_off.build(seed))
        assert _flags(pickle.loads(pickle.dumps(spec_on)).build(seed)) == (True, True, True)   # 프로세스 풀(spawn)
        # 표시가 없으면 3GPP·16000 B 공통 함수 그대로(같은 이름·설정)
        ref = s3tr.scenario_from_params(json.loads(line_off)["scenario"])
        assert ref.name == spec_off.name and repr(ref.build(seed)) == repr(spec_off.build(seed))


def test_run_job_builds_the_episode_from_the_flagged_config(monkeypatch):
    """`run_job`(워커 루프의 작업 하나)이 감싼 시나리오를 그대로 `collect_episode`에 넘긴다 — 에피소드는 가짜로 바꿔 설정만 본다."""
    import pedca_sim.agent.menu_worker as mw

    seen = []

    def fake_collect(job, *, pure, greedy):
        task, scenario, snapshot, eps = job
        seen.append(_flags(scenario.build(task.sim_seed)))
        raise RuntimeError("stop")

    monkeypatch.setattr(mw, "collect_episode", fake_collect)
    for cfg, want in ((_cfg(MAIN_DQN), (False,) * 3), (_cfg(MAIN_DQN + ["--tick-accel"]), (True,) * 3)):
        task = tm.plan_round(cfg, 1)[0]
        with pytest.raises(RuntimeError, match="stop"):
            run_job(json.loads(job_json(0, task, tm.scenario_params(task, cfg), {}, 0.1)), mtick.scenario_from_params)
        assert seen[-1] == want


_SUB = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from experiments.menu_rl_worker import scenario_from_params
out = []
for line in sys.stdin:
    job = json.loads(line)
    c = scenario_from_params(job["scenario"]).build(job["task"]["sim_seed"])
    out.append([c.schedule_traffic, c.skip_stable_rx, c.jump_mac_events])
print(json.dumps(out))
"""


@pytest.mark.parametrize("python", [sys.executable, PYPY], ids=["cpython", "pypy"])
def test_worker_interpreter_applies_the_flags_from_the_job_json(python, tmp_path):
    if python is None:
        pytest.skip("pypy3이 없다")
    off, on = _cfg(MAIN_DQN), _cfg(MAIN_DQN + ["--tick-accel"])
    task, vtask = tm.plan_round(off, 3)[0], tm.validation_tasks(off, 5)[3]
    lines = [job_json(i, t, tm.scenario_params(t, c), {}, 0.0) for i, (t, c) in
             enumerate(((task, off), (task, on), (vtask, off), (vtask, on)))]
    script = tmp_path / "w.py"
    script.write_text(_SUB, encoding="utf-8")
    res = subprocess.run([python, str(script), str(REPO)], input="\n".join(lines) + "\n", capture_output=True, text=True,
                         check=True)
    assert json.loads(res.stdout) == [[False] * 3, [True] * 3, [False] * 3, [True] * 3]


# ======================================================================
# 6. 옛 설정(키 없음)
# ======================================================================
def test_old_config_without_the_keys_reads_as_defaults_and_resume_compares():
    old_dqn, old_tabq = _cfg(MAIN_DQN), _cfg(MAIN_TABQ)
    assert tm.huber_delta_of(old_dqn) == 1.0 and tm.huber_delta_of(old_tabq) is None
    assert not tm.tick_accel_of(old_dqn) and not tm.tick_accel_of(old_tabq)
    assert tm.make_policy(old_dqn).huber_delta == 1.0
    tm._check_resume(_cfg(MAIN_DQN), old_dqn)
    tm._check_resume(_cfg(MAIN_DQN + ["--huber-delta", "1"]), old_dqn)
    tm._check_resume(_cfg(MAIN_DQN), dict(old_dqn, huber_delta=1.0))     # 손으로 적은 1.0 = 없음
    for extra, key in ((["--huber-delta", "1e9"], "huber_delta"), (["--tick-accel"], "tick_accel")):
        with pytest.raises(ValueError, match=f"--resume: .*{key}"):
            tm._check_resume(_cfg(MAIN_DQN + extra), old_dqn)
        with pytest.raises(ValueError, match=f"--resume: .*{key}"):
            tm._check_resume(old_dqn, _cfg(MAIN_DQN + extra))
        tm._check_resume(_cfg(MAIN_DQN + extra), _cfg(MAIN_DQN + extra))


# ======================================================================
# 7. 짧은 실제 학습
# ======================================================================
def test_a_short_real_training_with_tick_accel_matches_the_golden_results(tmp_path, capsys):
    """`test_menu_rl_s3train_tr`의 짧은 TabularQ 학습(1라운드 × 에피소드 2, 검증 seed 24 × 4.5 s)을 틱 가속으로 — 결과 파일·체크포인트가
    이 선택지 전 코드의 골든(`SHORT_DIGESTS`)과 같고, 설정 텍스트만 `tick_accel` 한 키로 다르다."""
    out = tmp_path / "tick"
    python = PYPY or sys.executable
    assert tm.main(trt.SHORT_ARGS + ["--tick-accel", "--worker-python", python, "--out", str(out)], log=lambda m: None) == 0
    capsys.readouterr()
    got = trt.run_digests(out)
    assert {k: v for k, v in got.items() if k != "config_text"} == {k: v for k, v in trt.SHORT_DIGESTS.items() if k != "config_text"}
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg.pop("tick_accel") is True
    (out / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assert trt.run_digests(out)["config_text"] == trt.SHORT_DIGESTS["config_text"]
    assert "틱 가속" in (out / "curve.md").read_text(encoding="utf-8")


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다(CPython 워커로는 이 시험이 수 분 걸린다)")
def test_a_short_real_dqn_training_records_kappa_and_resume_refuses_a_mix(tmp_path, capsys):
    out = tmp_path / "dqn"
    base = ["--scenario", "s3train", "--algo", "dqn", "--seed", "1", "--episodes", "2", "--s3-phase-s", "0.5", "--workers", "2",
            "--dqn-steps", "5", "--worker-python", PYPY, "--out", str(out)]
    assert tm.main(base + ["--rounds", "1", "--huber-delta", "1e9"], log=lambda m: None) == 0
    capsys.readouterr()
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["huber_delta"] == 1e9 and "tick_accel" not in cfg
    for path in (out / "final.npz", out / "checkpoints" / "round_001.npz"):
        assert load_menu_policy(path).huber_delta == 1e9
    resume = base + ["--rounds", "2", "--resume"]
    for extra in (["--huber-delta", "1"], [], ["--huber-delta", "1e9", "--tick-accel"]):   # 설정 키가 다르면 거부
        with pytest.raises(SystemExit):
            tm.main(resume + extra, log=lambda m: None)
        assert "--resume: 저장된 설정과 다른 키" in capsys.readouterr().err
    # 설정에서 κ를 지운(= 기본 κ) 기록을 기본 인자로 이으면 설정 비교는 통과하지만 체크포인트 κ 1e9가 달라 거부한다.
    cfg.pop("huber_delta")
    (out / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        tm.main(resume, log=lambda m: None)
    assert "Huber κ" in capsys.readouterr().err
    assert len(tm._read_csv(out / "curve.csv")) == 1                     # 거부된 이어 달리기는 라운드를 돌리지 않았다
