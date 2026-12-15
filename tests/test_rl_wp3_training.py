"""RL 작업 묶음 3 C — 학습 프리셋(결정 81·83)·명시값 존중·`--resume` 거부·끔 비율 보고·DQN K = 15.

1. `--scenario s3train` 기본 = 메뉴 K = 15(`v2-be-off`)·활성 P-EDCA 지원 기준(결정 83 ②)·TabularQ q_init −24(결정 81). DQN 출력 편향
   초기값도 −24(결정 86 — 결정 85 ①의 −37 유지를 바꿨다), 명시한 `--q-init`이 우선한다. 시범 1은 명시 인자(`--menu v2-be --q-init -37 --active-pedca member`)로
   그대로 재현된다(설정이 시범 1과 같다).
2. 명시값 존중(작업 묶음 2 적대적 검증 남긴 점 ①): `--q-init -7`은 −7로 남는다. 결정 79·38·83 ②와 모순되는 명시값은 거부한다
   (`--window-ms 1000`·`--obs-window-ms 2000`·`--features v2`·`--menu v2`·`--menu v2-be-off --active-pedca member`). s1s2 기본은 그대로.
3. `--resume`: 메뉴·특징 기준·q_init이 다르면 거부, 체크포인트의 활성 P-EDCA 기준이 설정과 다르면 거부, `curve.csv` 머리줄이 지금 열과
   다르면 거부(남긴 점 ⑤ — `_append_csv`도 머리줄을 본다).
4. 끔 비율 보고: 전체·조성별(VO4·BE12, VO12·BE12, VO12·BE0)·greedy — `curve.csv`·`validation.csv`·`validation.md`·라운드 로그. BE5 비율·결정 67
   대체 열은 그대로. 끔이 없는 메뉴의 열은 작업 묶음 2와 같다.
5. DQN K = 15: 출력 15, 순수 Python 순전파 = numpy(Q ≤ 1e-12, 같은 greedy), 끔 ↔ 켬이 섞인 학습에서 PyPy 워커 = CPython 워커(비트 동일).
6. 축소판 s3train TabularQ(K = 15) — 결과 파일의 새 열·설정·최종 체크포인트(q_init −24, 지원 기준, 메뉴 K = 15).
"""

from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from pedca_sim.agent.menu import MENU_V2_BE, MENU_V2_BE_OFF
from pedca_sim.agent.menu_dqn import MenuDQNPolicy
from pedca_sim.agent.menu_pyforward import snapshot_to_json
from pedca_sim.agent.menu_rl import (
    V3_Q_INIT,
    V3_Q_INIT_13US,
    V3_Q_INIT_TABQ,
    MenuQPolicy,
    ObsFeaturesV3,
    load_menu_policy,
    policy_from_snapshot,
)
from pedca_sim.agent.menu_train import EpisodeTask

REPO = Path(__file__).resolve().parents[1]
PYPY = shutil.which("pypy3")
OFF = MENU_V2_BE_OFF.index_of("OFF")


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "experiments" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")


def _cfg(argv):
    _, args = tm.parse_args(argv)
    return tm.build_config(args)


# ======================================================================
# 1·2. 프리셋과 명시값
# ======================================================================
def test_s3train_defaults_are_k15_capability_and_q_init_minus_24():
    # 결정 135 ①(2026-11-23): 기본 메뉴는 메뉴 v3 K = 13(`tests/test_menu_v3.py`). K = 15 설정은 `--menu v2-be-off`로 그대로 재현된다.
    cfg = _cfg(["--scenario", "s3train", "--menu", "v2-be-off"])
    assert V3_Q_INIT_TABQ == -24.0 and V3_Q_INIT == -33.0        # V3_Q_INIT: 2026-11-24 표준 타이밍 재도출(결정 133 ①)
    assert (cfg["menu_name"], cfg["feature_set"], cfg["reward"], cfg["window_ms"], cfg["obs_window_ms"]) == (
        "v2-be-off", "v3", "v3", 500.0, 1000.0)
    assert cfg["worst_p95_queue_age"] and cfg["active_pedca_capable"] is True and cfg["policy"]["q_init"] == -24.0
    assert cfg["menu"] == MENU_V2_BE_OFF.to_dict()
    policy = tm.make_policy(cfg)
    assert len(policy.menu) == 15 and policy.q_init == -24.0 and policy.active_pedca == "capable"
    assert tm.env_options_of(cfg).active_pedca_capable is True
    # DQN: 결정 86 — 출력 편향 초기값도 −24(결정 85 ①의 −37 유지를 바꿨다). 명시한 --q-init은 그대로 이긴다.
    dqn = _cfg(["--scenario", "s3train", "--algo", "dqn", "--menu", "v2-be-off"])
    assert dqn["policy"]["q_init"] == V3_Q_INIT_TABQ == -24.0 and dqn["menu_name"] == "v2-be-off"
    dqn_policy = tm.make_policy(dqn)
    assert dqn_policy.active_pedca == "capable" and len(dqn_policy.menu) == 15 and dqn_policy.q_init == -24.0
    assert np.all(dqn_policy.online.biases[-1] == -24.0) and dqn_policy.online.biases[-1].shape == (15,)   # 출력 편향 = q_init
    for explicit in ("-37", "-7", "-24"):
        cfg_x = _cfg(["--scenario", "s3train", "--algo", "dqn", "--q-init", explicit, "--menu", "v2-be-off"])
        assert cfg_x["policy"]["q_init"] == float(explicit) and tm.make_policy(cfg_x).q_init == float(explicit)
    assert V3_Q_INIT_13US == -37.0                              # 시범 1의 값(명시로 재현)은 13 µs 상수로 남는다


def test_pilot1_is_reproduced_by_explicit_flags():
    cfg = _cfg(["--scenario", "s3train", "--menu", "v2-be", "--q-init", "-37", "--active-pedca", "member"])
    assert cfg["menu"] == MENU_V2_BE.to_dict() and cfg["policy"]["q_init"] == -37.0 and cfg["active_pedca_capable"] is False
    assert tm.env_options_of(cfg) == tm.env_options_of({**cfg, "active_pedca_capable": False})
    # 시범 1(작업 묶음 2 코드)의 config.json에는 `active_pedca_capable` 키가 없다 — 없으면 False라 `--resume` 비교가 같다.
    old = {k: v for k, v in cfg.items() if k != "active_pedca_capable"}
    tm._check_resume(cfg, old)
    assert "active_pedca_capable" not in tm.s3t.env_options_dict(tm.env_options_of(cfg))   # 워커 작업 JSON도 시범 1과 같다
    assert tm.make_policy(cfg).active_pedca == "member"


def test_explicit_values_are_respected_or_refused_loudly():
    assert _cfg(["--scenario", "s3train", "--q-init", "-7"])["policy"]["q_init"] == -7.0          # 남긴 점 ①
    assert _cfg(["--scenario", "s3train", "--q-init", "-30"])["policy"]["q_init"] == -30.0
    # 기본과 같은 값을 명시해도 같은 설정이다(시범 2 명령이 그렇게 적는다)
    assert _cfg(["--scenario", "s3train", "--window-ms", "500", "--obs-window-ms", "1000", "--features", "v3",
                 "--reward", "v3", "--worst-p95-queue-age", "--menu", "v3-be-off", "--active-pedca", "capable",
                 "--q-init", "-24"]) == _cfg(["--scenario", "s3train"])
    for bad in (["--window-ms", "1000"], ["--obs-window-ms", "2000"], ["--features", "v2"], ["--reward", "v2"],
                ["--menu", "v2"], ["--menu", "k8"], ["--active-pedca", "member"],
                ["--menu", "v2-be-off", "--active-pedca", "member"], ["--allow-placeholder-constants"]):
        with pytest.raises(SystemExit):
            tm.parse_args(["--scenario", "s3train", *bad])
    # s1s2 기본은 그대로(작업 5·작업 묶음 1)
    s1 = _cfg([])
    assert (s1["menu_name"], s1["feature_set"], s1["reward"], s1["window_ms"], s1["obs_window_ms"],
            s1["worst_p95_queue_age"], s1["active_pedca_capable"], s1["policy"]["q_init"]) == (
        "k8", "v1", "v1", 1000.0, None, False, False, -7.0)
    assert _cfg(["--menu", "v2-be-off", "--features", "v2", "--active-pedca", "capable"])["active_pedca_capable"] is True


def test_resume_refuses_mismatched_menu_feature_mode_and_q_init():
    base = _cfg(["--scenario", "s3train"])
    for key in ("menu", "active_pedca_capable", "policy"):
        assert key in tm.RESUME_KEYS
    for other in (_cfg(["--scenario", "s3train", "--menu", "v2-be"]),
                  _cfg(["--scenario", "s3train", "--menu", "v2-be", "--active-pedca", "member"]),
                  _cfg(["--scenario", "s3train", "--q-init", "-37"])):
        with pytest.raises(ValueError, match="--resume"):
            tm._check_resume(other, base)
    # DQN(결정 86): 새 기본 −24로 시작한 실행은 같은 기본으로 이어 달리고, 작업 묶음 2·결정 85 ①의 −37로 시작한 실행은 인자 없이
    # 이어 달리면 거부한다(q_init이 `policy`에 있다). −37을 명시하면 그 실행을 이어 달릴 수 있다.
    dqn24 = _cfg(["--scenario", "s3train", "--algo", "dqn"])
    dqn37 = _cfg(["--scenario", "s3train", "--algo", "dqn", "--q-init", "-37"])
    tm._check_resume(_cfg(["--scenario", "s3train", "--algo", "dqn"]), dqn24)
    tm._check_resume(_cfg(["--scenario", "s3train", "--algo", "dqn", "--q-init", "-37"]), dqn37)
    with pytest.raises(ValueError, match="--resume.*q_init"):
        tm._check_resume(dqn24, dqn37)
    with pytest.raises(ValueError, match="--resume.*q_init"):
        tm._check_resume(dqn37, dqn24)


def test_checkpoint_records_the_feature_mode_and_load_checks_it(tmp_path):
    cfg = _cfg(["--scenario", "s3train", "--menu", "v2-be-off"])  # K = 15 체크포인트(13 µs 재현 — 기본은 메뉴 v3, 결정 135 ①)
    policy = tm.make_policy(cfg)
    path = policy.save(tmp_path / "r1.json")
    data = json.loads(path.read_text())
    assert data["active_pedca"] == "capable" and data["q_init"] == -24.0 and len(data["menu"]["items"]) == 15
    assert load_menu_policy(path, active_pedca="capable").active_pedca == "capable"
    with pytest.raises(ValueError, match="활성 P-EDCA"):
        load_menu_policy(path, active_pedca="member")
    # 지원 기준이 아닌 체크포인트는 키가 없다(작업 묶음 2 모양 그대로)
    assert "active_pedca" not in MenuQPolicy(MENU_V2_BE, feature_set="v3").to_dict()
    dqn = MenuDQNPolicy(MENU_V2_BE_OFF, feature_set="v3", active_pedca="capable", seed=1)
    assert dqn.config()["active_pedca"] == "capable" and "active_pedca" not in MenuDQNPolicy(MENU_V2_BE, feature_set="v3").config()
    p = dqn.save(tmp_path / "r1.npz")
    assert MenuDQNPolicy.load(p).active_pedca == "capable"
    assert policy_from_snapshot(snapshot_to_json(dqn.snapshot()), pure=True).active_pedca == "capable"
    with pytest.raises(ValueError, match="active_pedca"):
        MenuQPolicy(MENU_V2_BE_OFF, active_pedca="on")


def test_resume_refuses_a_checkpoint_with_another_feature_mode(tmp_path):
    out = tmp_path / "run"
    out.mkdir()
    cfg = _cfg(["--scenario", "s3train"])
    (out / tm.CONFIG_JSON).write_text(json.dumps(cfg))
    (out / tm.CHECKPOINT_DIR).mkdir()
    # 메뉴는 같게(K = 15) 두고 기준만 다른 체크포인트를 손으로 만든다
    bad = MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", q_init=-24.0, active_pedca="member")
    bad.save(tm.checkpoint_path(out, "tabq", 1))
    with (out / tm.CURVE_CSV).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=tm.curve_columns(MENU_V2_BE_OFF, "s3train"))
        w.writeheader()
        w.writerow({c: (1 if c == "round" else "") for c in tm.curve_columns(MENU_V2_BE_OFF, "s3train")})
    with pytest.raises(ValueError, match="--resume.*활성 P-EDCA"):
        tm.train(cfg, out, resume=True, log=lambda m: None)


def test_curve_csv_header_mismatch_is_refused(tmp_path):
    path = tmp_path / "curve.csv"
    tm._append_csv(path, ["round", "a"], [{"round": 1, "a": 2}])
    tm._append_csv(path, ["round", "a"], [{"round": 2, "a": 3}])
    with pytest.raises(ValueError, match="머리줄"):
        tm._append_csv(path, ["round", "a", "b"], [{"round": 3, "a": 1, "b": 2}])
    # --resume: 열이 다른 curve.csv(여기서는 끔 열이 없는 K = 14 열)는 라운드를 돌리기 전에 거부
    out = tmp_path / "run"
    out.mkdir()
    cfg = _cfg(["--scenario", "s3train"])
    (out / tm.CONFIG_JSON).write_text(json.dumps(cfg))
    old_cols = tm.curve_columns(MENU_V2_BE, "s3train")
    with (out / tm.CURVE_CSV).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=old_cols)
        w.writeheader()
    with pytest.raises(ValueError, match="--resume.*curve.csv"):
        tm.train(cfg, out, resume=True, log=lambda m: None)


# ======================================================================
# 4. 끔 비율 보고
# ======================================================================
def _fake_result(actions, comps, worker=0):
    feats = ObsFeaturesV3(5000.0, 9000.0, 0.2, 24.0, 12.0, 300.0)
    from pedca_sim.agent.menu_rl import Transition

    task = EpisodeTask(round=1, worker=worker, kind="S3T", num_sta=None, sim_seed=1_001_000 + worker,
                       explore_seed=1, compositions=comps)
    starts = [1_000_000 + 500_000 * k for k in range(len(actions))]
    return dict(task=task, scenario="S3T", transitions=[Transition(feats, a, -1.0, feats) for a in actions],
                modes=["explore"] * len(actions), action_windows=[[s, s + 500_000] for s in starts],
                be_starvation=[0] * len(actions), queue_age_imputed=[[0, 0, None]] * len(actions), wall_s=1.0,
                decisions=len(actions), rejections=0, fingerprint="x", phase_worst_p95_us={"a": 1.0, "b": 2.0})


def test_off_share_overall_and_by_composition():
    cfg = _cfg(["--scenario", "s3train"])
    # 8 s 에피소드: [1.0, 4.5) s = A, 그 뒤 = B (결정 79). 결정 14번.
    a = _fake_result([OFF] * 7 + [0] * 7, ("vo12_be12", "vo4_be12"))
    b = _fake_result([OFF, 3, OFF, 3, 3, 3, 3] + [OFF] * 7, ("vo12_be0", "vo12_be12"), worker=1)
    share = tm.off_share([a, b], cfg, MENU_V2_BE_OFF)
    assert share["n"] == 28 and share["off"] == pytest.approx((7 + 2 + 7) / 28)
    assert share["by_composition"] == {"vo4_be12": 0.0, "vo12_be12": 1.0, "vo12_be0": pytest.approx(2 / 7)}
    cols = tm.curve_columns(MENU_V2_BE_OFF, "s3train")
    assert {"act_OFF", "greedy_OFF", "off_share", "greedy_off_share", "off_vo4_be12", "off_vo12_be12",
            "off_vo12_be0"} <= set(cols)
    assert set(tm.CURVE_COLUMNS_S3T) <= set(cols)   # BE5 비율·b·학습자 시간 열은 그대로
    # 끔이 없는 메뉴의 열은 작업 묶음 2와 같다(시범 1 재현·이어 달리기)
    assert not any(c.startswith("off_") or c == "greedy_off_share" for c in tm.curve_columns(MENU_V2_BE, "s3train"))
    vcols = tm.validation_columns(MENU_V2_BE_OFF)
    assert {"off_share", "off_vo4_be12", "off_vo12_be12", "off_vo12_be0", "imputed_windows", "be5_vo12_be12"} <= set(vcols)
    assert tm.validation_columns(MENU_V2_BE) == tm.VALIDATION_COLUMNS
    text = tm.off_text(share)
    assert "끔" in text and "VO12·BE12 1.00" in text


# ======================================================================
# 5. DQN K = 15 — 순수 순전파·PyPy 워커
# ======================================================================
def test_dqn_k15_pure_forward_matches_numpy():
    rng = np.random.default_rng(5)
    dqn = MenuDQNPolicy(MENU_V2_BE_OFF, feature_set="v3", seed=3, active_pedca="capable")
    assert dqn.online.params()[-1].shape == (15,)
    for p in dqn.online.params():
        p[...] = rng.normal(0.0, 0.5, size=p.shape)
    pure = policy_from_snapshot(json.loads(json.dumps(snapshot_to_json(dqn.snapshot()))), pure=True, greedy=True)
    for _ in range(300):
        f = ObsFeaturesV3(float(rng.uniform(1, 2e5)), float(rng.uniform(1, 3e5)), float(rng.uniform(0, 0.6)),
                          float(rng.integers(0, 25)), float(rng.integers(0, 13)), float(rng.uniform(0, 3000)))
        q_np, q_py = dqn.q_values(f), pure.q_values(f)
        assert len(q_py) == 15 and max(abs(x - y) for x, y in zip(q_np, q_py)) <= 1e-12
        assert int(np.argmax(q_np)) == pure.greedy_index(f) == dqn.greedy_index(f)


TINY = ["--rounds", "2", "--episodes", "3", "--episode-s", "0.3", "--phase-s", "0.1", "--window-ms", "50",
        "--stas", "4", "--s2-fraction", "0", "--menu", "v2-be-off", "--eps-start", "0.9", "--eps-min", "0.5"]


def _rows(out, name):
    return [{k: v for k, v in r.items() if "wall" not in k and k not in ("elapsed_s", "learn_s")}
            for r in csv.DictReader((out / name).open(encoding="utf-8"))]


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다")
def test_dqn_k15_with_off_switches_pypy_workers_equal_cpython_workers(tmp_path, capsys):
    runs = {}
    for name, python in (("cpy", sys.executable), ("pypy", PYPY)):
        out = tmp_path / name
        assert tm.main(TINY + ["--algo", "dqn", "--worker-python", python, "--workers", "2", "--out", str(out)],
                       log=lambda m: None) == 0
        runs[name] = out
    capsys.readouterr()
    a, b = runs["cpy"], runs["pypy"]
    assert _rows(a, "transitions.csv") == _rows(b, "transitions.csv")
    assert _rows(a, "episodes.csv") == _rows(b, "episodes.csv") and _rows(a, "curve.csv") == _rows(b, "curve.csv")
    x, y = MenuDQNPolicy.load(a / "final.npz"), MenuDQNPolicy.load(b / "final.npz")
    assert all(np.array_equal(p, q) for p, q in zip(x.online.params(), y.online.params()))
    names = [r["action_name"] for r in _rows(a, "transitions.csv")]
    assert "OFF" in names and any(n != "OFF" for n in names)
    # 끔 → 켬 전환이 실제로 있었다(같은 에피소드 안에서 OFF 다음 다른 항목)
    rows = _rows(a, "transitions.csv")
    assert any(r1["action_name"] == "OFF" and r2["action_name"] != "OFF" and (r1["round"], r1["worker"]) == (
        r2["round"], r2["worker"]) for r1, r2 in zip(rows, rows[1:]))


# ======================================================================
# 6. 축소판 s3train TabularQ (K = 15)
# ======================================================================
def test_tiny_s3train_k15_run_reports_off_shares(tmp_path, capsys):
    python = PYPY or sys.executable
    out = tmp_path / "pilot2"
    logs: list[str] = []
    argv = ["--scenario", "s3train", "--algo", "tabq", "--seed", "1", "--rounds", "1", "--episodes", "2",
            "--s3-phase-s", "0.5", "--worker-python", python, "--workers", "2", "--validate-every", "1",
            "--validate-seeds", "24", "--validate-episode-s", "4.5", "--eps-start", "1.0", "--eps-min", "1.0",
            "--menu", "v2-be-off", "--out", str(out)]
    assert tm.main(argv, log=logs.append) == 0
    capsys.readouterr()
    (curve,) = list(csv.DictReader((out / "curve.csv").open(encoding="utf-8")))
    for key in ("off_share", "greedy_off_share", "off_vo4_be12", "off_vo12_be12", "off_vo12_be0", "be5_vo12_be12",
                "act_OFF"):
        assert key in curve
    trans = list(csv.DictReader((out / "transitions.csv").open(encoding="utf-8")))
    n_off = sum(r["action_name"] == "OFF" for r in trans)
    assert float(curve["off_share"]) == pytest.approx(n_off / len(trans)) and int(curve["act_OFF"]) == n_off
    val = list(csv.DictReader((out / "validation.csv").open(encoding="utf-8")))
    assert {"off_share", "off_vo12_be12"} <= set(val[0]) and len(val) == 2
    assert "끔" in (out / "validation.md").read_text(encoding="utf-8")
    assert any("끔" in m for m in logs)
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["active_pedca_capable"] is True and cfg["menu_name"] == "v2-be-off" and cfg["policy"]["q_init"] == -24.0
    final = json.loads((out / "final.json").read_text(encoding="utf-8"))
    assert final["q_init"] == -24.0 and final["active_pedca"] == "capable" and len(final["menu"]["items"]) == 15
