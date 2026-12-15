"""결정 112 — 3GPP TR 38.838 Model 1 트래픽으로 메뉴 RL을 학습하는 경로(`menu_rl_s3train_tr`·`train_menu_rl --traffic`)와 그 평가·요약
(`eval_menu_rl_s3_trt`·`tr38838_capture --eval-retrained`)의 회귀 검사.

1. 학습 에피소드·검증 시나리오 — 16000 B 학습과 같은 배치·결정 시각·env 선택지, VO 플로우만 3GPP. 입력 = 실제 생성기의 큐(학습 배치). 검증 =
   3GPP 평가 빌더. 워커 시나리오 설명(16000 B는 키 없음 → 원래 함수). CPython·PyPy가 같은 시나리오를 만든다.
2. 기본 경로 바이트 불변 — 설정·작업 JSON 다이제스트(이 선택지 전 코드에서 잰 값)와 짧은 실제 학습(1라운드·에피소드 2·검증 1점)의 결과 다이제스트.
3. 3GPP 학습 설정 — `s3train`·검증 절의 트래픽 표시, s1s2 거부, `--resume`의 트래픽 혼합 거부, 짧은 실제 3GPP 학습, 큐 `add-train` 인자 통과.
4. 평가 러너 — 재바인딩(코드 객체 그대로), 학습 확인(3GPP 표시만 다르고 나머지는 같은 확인), 계획의 학습 트래픽, 동결 계획과 서로 거부.
5. 요약·audit(합성 기록) — RL(3GPP 학습) 절, 3GPP 학습 − 동결, 행동 분포, 학습 기록, 변조·혼합 검출, 선택 입력이 없으면 요약이 그대로.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import importlib
import importlib.util
import json
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import eval_menu_rl_s3_trt as trt
from experiments import menu_rl_s3train as s3t
from experiments import menu_rl_s3train_tr as s3tr
from experiments import rl_capture as rc
from experiments import s3_tr38838 as st
from experiments import tr38838_capture as tc
from experiments import tr38838_inputs as tri
from pedca_sim.agent.menu import MENU_V2_BE_OFF
from pedca_sim.agent.menu_train import S3T_SIM_SEED_BASE, EpisodeTask, collect_episode

REPO = Path(__file__).resolve().parents[1]
EXPERIMENTS = REPO / "experiments"
PYPY = shutil.which("pypy3")
tet = importlib.import_module("test_eval_tr38838")        # 합성 3GPP RL 평가(그 시험 파일의 것을 그대로 쓴다)
s3w = importlib.import_module("test_s3_tr38838")          # 합성 3GPP S3 상한 전 과정
tadv = importlib.import_module("test_tr38838_adversarial")  # 실제 생성기의 큐를 읽는 도구


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, EXPERIMENTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tm = _load("train_menu_rl")
#: 작업 큐(tools/distrib/queue.py)는 이 저장소에 없을 수 있다 — 없으면 큐 시험 하나만 건너뛴다.
_QUEUE_PY = REPO / "tools" / "distrib" / "queue.py"
dq = sys.modules.get("distrib_queue")
if dq is None and _QUEUE_PY.exists():
    _qspec = importlib.util.spec_from_file_location("distrib_queue", _QUEUE_PY)
    dq = importlib.util.module_from_spec(_qspec)
    sys.modules["distrib_queue"] = dq
    _qspec.loader.exec_module(dq)

#: 본 학습(결정 94–96) 큐 작업 인자 — 결정 112는 여기에 `--traffic tr38838m1`만 더한다.
MAIN_ARGS = ["--scenario", "s3train", "--episodes", "10", "--rounds", "80", "--validate-every", "5", "--menu", "v2-be-off",
             "--q-init", "-24", "--active-pedca", "capable"]


# ======================================================================
# 1. 학습 에피소드·검증 시나리오
# ======================================================================
def test_training_episode_is_the_16000_scenario_with_only_the_vo_flow_replaced():
    a, b = "vo4_be12", "vo12_be0"
    old, new = s3t.s3train_scenario(a, b), s3tr.s3train_scenario_tr(a, b)
    assert new.name == f"S3T-{a}-{b}-tr38838m1" and old.name == f"S3T-{a}-{b}"
    assert (new.window_us, new.phases, new.env_options) == (old.window_us, old.phases, old.env_options) == (
        500_000, old.phases, s3t.S3T_ENV)
    assert [(p.start_us, p.end_us) for p in new.phases] == [(1_000_000, 4_500_000), (4_500_000, 8_000_000)]
    for seed in (0, S3T_SIM_SEED_BASE + 1_000):
        x, y = old.build(seed), new.build(seed)
        assert y.bss[0].vo_flows == (tri.Tr38838Model1Flow(False),) and y.sim_time == 8_000_000
        assert replace(y.bss[0], vo_flows=x.bss[0].vo_flows) == x.bss[0]       # BE·활동 일정·EDCA·AP 전부 같다
        assert replace(y, bss=x.bss) == x
        assert y.bss[0].edca.txop_limit_random["BE"] == (1500, 5000)
    # 결정 시각(결정 38: 500 ms, 첫 결정 1 s)과 조성 일정은 16000 B와 같은 함수
    assert s3t.composition_at(a, b, 4_499_999) == a and s3t.composition_at(a, b, 4_500_000) == b
    short = s3tr.s3train_scenario_tr(a, b, phase_us=500_000)
    assert short.name.endswith("-wu1000000-p500000-tr38838m1") and short.build(1).sim_time == 2_000_000
    with pytest.raises(ValueError, match="서로 다른"):
        s3tr.s3train_scenario_tr(a, a)
    with pytest.raises(ValueError, match="배수"):
        s3tr.s3train_scenario_tr(a, b, phase_us=300_000)


@pytest.mark.parametrize("pair", [("vo4_be12", "vo12_be12"), ("vo12_be0", "vo4_be12")])
def test_training_episode_inputs_equal_the_real_generator_queues(pair):
    """학습 배치(조성 A → B, 활동 구간 재시작)의 3GPP 입력 기록(`tr38838_inputs.input_data`) = 실제 생성기·활동 게이트가 큐에 넣는 것."""
    a, b = pair
    layout = s3t.s3train_layout(a, b, phase_us=500_000)
    spec = s3tr.s3train_scenario_tr(a, b, phase_us=500_000)
    seed = S3T_SIM_SEED_BASE + 3_000 + 1
    queues, _ = tadv._generator_queues(spec.build(seed), 997)
    records, frames = tri.input_data(seed, layout)
    want = {}
    for r in records:
        want.setdefault(r["sta_id"], []).append((r["enqueue_us"], r["size_bytes"]))
    assert {k: v for k, v in queues.items() if v} == want
    assert frames and all(f["n_fragments"] == len(tri.fragment_sizes(f["frame_bytes"])) for f in frames)
    # VO 4대 조성의 STA 5–12는 A 구간에 도착이 없다(활동 일정)
    late = [f for f in frames if f["sta_id"] > 4]
    border = layout[0][2]
    assert all(f["epoch_us"] >= border for f in late) == (a == "vo4_be12")


def test_a_short_real_3gpp_training_episode_switches_composition_and_logs_reward_v3():
    from pedca_sim.agent.menu_rl import V3_Q_INIT, MenuQPolicy

    task = EpisodeTask(round=1, worker=0, kind="S3T", num_sta=None, sim_seed=S3T_SIM_SEED_BASE + 1_000, explore_seed=7,
                       compositions=("vo4_be12", "vo12_be0"))
    spec = s3tr.s3train_scenario_tr("vo4_be12", "vo12_be0", phase_us=500_000)
    policy = MenuQPolicy(MENU_V2_BE_OFF, feature_set="v3", q_init=V3_Q_INIT, seed=1, active_pedca="capable")
    res = collect_episode((task, spec, policy.snapshot(), 1.0))
    ts = res["transitions"]
    assert len(ts) == 2 and res["action_windows"] == [[1_000_000, 1_500_000], [1_500_000, 2_000_000]]
    assert ts[0].features.num_active_sta == 16 and ts[1].next_features.num_active_sta == 24
    assert res["rejections"] == 0 and res["scenario"] == spec.name


def test_validation_scenario_is_the_3gpp_evaluation_builder():
    for name in ("S3a", "S3b"):
        val = s3tr.validation_scenario_tr(name)
        task = dict(scenario=name, traffic=et.TRAFFIC, episode_us=ev.EPISODE_US, warmup_us=ev.WARMUP_US,
                    window_us=ev.DECISION_US, jitter=False, seed=24)
        evspec, _ = et.build_scenario(task, trace=False)
        assert val.name == evspec.name == f"{name}-tr38838m1" and val.window_us == evspec.window_us == 500_000
        assert val.phases == evspec.phases and val.build(24) == evspec.build(24)
        # 학습의 검증 env 선택지(지원 기준 켬) = 평가 env
        env = tm.env_options_of(tm.build_config(tm.parse_args(MAIN_ARGS + ["--traffic", "tr38838m1"])[1]))
        assert replace(val, env_options=env).env_options == evspec.env_options
        assert [s3t.validation_composition_at(name, t) for t in (0, 6_000_000, 12_000_000)] == list(ev.PHASE_COMPOSITIONS[name])


def test_scenario_params_without_traffic_go_to_the_16000_function():
    env = s3t.env_options_dict(s3t.S3T_ENV)
    s3 = dict(kind="S3T", a="vo12_be12", b="vo4_be12", warmup_us=1_000_000, phase_us=3_500_000, window_us=500_000, env_options=env)
    v = dict(kind="S3V", name="S3b", episode_us=18_000_000, warmup_us=1_000_000, window_us=500_000, env_options=env)
    for params in (s3, v):
        a, b = s3tr.scenario_from_params(params), s3t.scenario_from_params(params)
        assert a.name == b.name and a.build(5) == b.build(5) and a.env_options == b.env_options
        tr = s3tr.scenario_from_params(dict(params, traffic="tr38838m1"))
        assert tr.name == b.name + "-tr38838m1"
        assert tr.build(5).bss[0].vo_flows == (tri.Tr38838Model1Flow(False),) and tr.env_options == b.env_options
    with pytest.raises(ValueError, match="traffic"):
        s3tr.scenario_from_params(dict(s3, traffic="spread16000"))     # 16000 B는 키를 싣지 않는다
    with pytest.raises(ValueError, match="S3T·S3V"):
        s3tr.scenario_from_params(dict(kind="S1", traffic="tr38838m1"))
    from experiments import menu_rl_tick, menu_rl_worker

    # 워커는 틱 가속 표시(결정 164)를 보는 `menu_rl_tick`을 거친다 — 표시가 없으면 이 함수 그대로다(tests/test_train_menu_rl_options.py).
    assert menu_rl_worker.scenario_from_params is menu_rl_tick.scenario_from_params
    assert menu_rl_tick.s3tr.scenario_from_params is s3tr.scenario_from_params
    assert s3tr.COST_RATIO == st.TR_RATIO


_PARITY = r"""
import hashlib, json, sys
sys.path.insert(0, sys.argv[1])
from experiments import menu_rl_s3train_tr as m
from experiments import tr38838_inputs as tri
from experiments import menu_rl_s3train as s3t
out = {}
for params in json.loads(sys.argv[2]):
    spec = m.scenario_from_params(params)
    cfg = spec.build(params["seed"])
    out[spec.name] = hashlib.sha256((repr(cfg) + repr(spec.env_options) + repr(spec.phases) + str(spec.window_us)).encode()).hexdigest()
layout = s3t.s3train_layout("vo12_be12", "vo4_be12")
out["inputs"] = hashlib.sha256(json.dumps(tri.input_data(1001003, layout), sort_keys=True).encode()).hexdigest()
print(json.dumps(out, sort_keys=True))
"""


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다")
def test_master_cpython_and_worker_pypy_build_the_same_3gpp_scenarios(tmp_path):
    env = s3t.env_options_dict(replace(s3t.S3T_ENV, active_pedca_capable=True))
    params = [dict(kind="S3T", a="vo12_be12", b="vo4_be12", warmup_us=1_000_000, phase_us=3_500_000, window_us=500_000,
                   env_options=env, traffic="tr38838m1", seed=1_001_003),
              dict(kind="S3V", name="S3a", episode_us=18_000_000, warmup_us=1_000_000, window_us=500_000, env_options=env,
                   traffic="tr38838m1", seed=24)]
    script = tmp_path / "parity.py"
    script.write_text(_PARITY, encoding="utf-8")
    outs = [subprocess.run([py, str(script), str(REPO), json.dumps(params)], capture_output=True, text=True, check=True).stdout
            for py in (sys.executable, PYPY)]
    assert outs[0] == outs[1] and len(json.loads(outs[0])) == 3


# ======================================================================
# 2. 기본 경로 바이트 불변 (값은 이 선택지 전 코드 de4c286에서 잰 것)
# ======================================================================
def _h(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


#: (설정 인자, 설정 다이제스트, 작업 JSON 다이제스트) — 설정은 `git_head`를 뺀 dict, 작업 JSON은 라운드 1·2·3·80 계획과 5라운드 검증 작업의
#: `scenario_params`. 본 학습 인자(TabularQ seed 1·DQN seed 2)와 s1s2 기본.
DEFAULT_DIGESTS = (
    (MAIN_ARGS + ["--algo", "tabq", "--seed", "1"], "b08e9d9f2557325736a7823949a6b72c6d3bb274876bb31993a7a3361caf4819",
     "085e2e742b5e0d20d563e7a6670db12eeb99f5194a3013388ef09eb0f6c868e5"),
    (MAIN_ARGS + ["--algo", "dqn", "--seed", "2"], "67c51b3b5c8b18799f2ec75a7e00ee905898905764f0c7929a85cd5bac6b2301",
     "12e08671935af7a8d93140e64fc70418f07525264fe3b9fbae83d1996ca5cc77"),
    ([], "33139bb64b6fb8f9ad7066f87a76646ca8c0001fa56bfc3e23a4cb701b349f44", None),
)


@pytest.mark.parametrize("argv,cfg_digest,jobs_digest", DEFAULT_DIGESTS)
def test_default_config_and_job_json_are_unchanged(argv, cfg_digest, jobs_digest):
    for extra in ([], ["--traffic", "spread16000"]):
        if extra and not argv:
            continue
        cfg = tm.build_config(tm.parse_args(argv + extra)[1])
        assert _h({k: v for k, v in cfg.items() if k != "git_head"}) == cfg_digest
        if jobs_digest:
            jobs = [tm.scenario_params(t, cfg) for r in (1, 2, 3, 80) for t in tm.plan_round(cfg, r)]
            jobs += [tm.scenario_params(t, cfg) for t in tm.validation_tasks(cfg, 5)]
            assert _h(jobs) == jobs_digest and not any("traffic" in j for j in jobs)
            assert "traffic" not in cfg["s3train"] and "traffic" not in cfg["validation"] and tm.traffic_of(cfg) == "spread16000"


#: 짧은 실제 학습(TabularQ seed 1, 1라운드 × 에피소드 2, 구간 0.5 s, 검증 seed 24 × 4.5 s)의 결과 다이제스트 — de4c286에서 잰 값.
#: 벽시계 열(`*wall*`·`elapsed_s`·`learn_s`)과 실행 환경 키(`git_head`·`worker_python`·`workers`)는 뺀다(큐 중복 대조와 같은 규칙).
#: 결정 135 ①(2026-11-23) 뒤 s3train의 기본 메뉴는 메뉴 v3 K = 13이다 — 아래 지문은 메뉴 K = 15 학습의 것이라 `--menu v2-be-off`를 명시한다
#: (트래픽 선택지가 16000 B 학습을 바꾸지 않았다는 이 시험의 뜻은 그대로). 메뉴 v3 기본 학습의 지문은 `SHORT_DIGESTS_V3`.
SHORT_ARGS = ["--scenario", "s3train", "--algo", "tabq", "--seed", "1", "--rounds", "1", "--episodes", "2", "--s3-phase-s", "0.5",
              "--workers", "2", "--validate-every", "1", "--validate-seeds", "24", "--validate-episode-s", "4.5",
              "--menu", "v2-be-off"]
#: 옛 타이밍(2026-11-23 표준 타이밍 정렬 전, aSIFSTime 13 µs·HE SU) 시뮬레이터로 낸 값 — 기록으로 남긴다.
LEGACY_SHORT_DIGESTS = {
    "config_text": "4741ff769e16eefa98261c8b3d0fe95314946ccdf980119f9ec795ec8a4a6db8",
    "curve.csv": "6472d3357945f50e8b3ce47c6af69807fd356b60a34de21f11a617806f73c2ee",
    "transitions.csv": "61ca1e625016f271f434d9d18d5ff74ca0aa396922ac15f8d8763f8b5a9406e4",
    "episodes.csv": "ba0495a1d67bb04db167930ff94d576afa9b5de5dc858571728d9f9f54bf9bd1",
    "validation.csv": "44aad4eb8ce71f44845fc6b86e8159ff65d2e67076641eb7ac9e6ae1284f6c2e",
    "validation.md": "2649ef247957ced6455433728c5f18ffc257da83908484328fc700db619b8253",
    "round_001.json": "eb801a84268a362dd3878ed8ba95d3065f0f4421d85a775722dc768e6c79037c",
    "final.json": "eb801a84268a362dd3878ed8ba95d3065f0f4421d85a775722dc768e6c79037c",
}

#: 표준 타이밍 기본(결정 126, 127, 129, 130, 132 — 커밋 ef9f4bc)과 DS-CTS 합류 제거(결정 134 — `git log --grep="DS-CTS join"`, 메뉴의
#: CWds 2 항목 궤적이 바뀐다)로 재생성한 값(적대적 검증 2026-11-23). 형식별 수신 시작 지연(4a377bc)은 이 값을 바꾸지 않았다.
#: `config_text`는 그대로다 — 기본 학습 설정은 바뀌지 않았고, 시뮬레이터 결과에서 나온 파일만 바뀌었다(아래 시험이 확인).
#: 2026-11-24 관측 상수 표준 타이밍 재도출(결정 133 ① — `menu_rl.V3_EDGES` 등)로 다시 재생성: TabularQ 칸 경계가 바뀌어 상태가 달라지므로
#: `curve.csv`(greedy 최빈 열)·`validation.csv`·`validation.md`·체크포인트(`v3_edges`)가 바뀌고, 라운드 1의 전이·에피소드(모든 Q가 초기값이라
#: 경계와 무관한 선택)와 설정 텍스트는 그대로다. 재생성 전 값: curve 1e28b454…, validation.csv ae05a8ab…, validation.md b063bddc…,
#: round_001·final 3176bf7e….
SHORT_DIGESTS = {
    "config_text": "4741ff769e16eefa98261c8b3d0fe95314946ccdf980119f9ec795ec8a4a6db8",
    "curve.csv": "9009800a859af60cba36d872bc64102f8cd4137081e8eb6e82a6153c23ee5ebf",
    "transitions.csv": "223a47cdc5dfa85ecab8ccc15974c7eb1909e467be5ee8001621dcd515abdee3",
    "episodes.csv": "5e8137fb7a84c81cd8e53d43c7321c11937d73855dea02afc4ce536a2efaea1e",
    "validation.csv": "3abd321d48053dffa9e3700a9e30d213d5b95d4cfcef7132b3095cb7c7a8c05b",
    "validation.md": "2d573fbdfafc6bcb373aecce2023c78ceae969aef3bf8e44682f79030ac9d12a",
    "round_001.json": "cee9ee0c7badf3615afb49b7d8e0aa21f6818abe24fab69830c4d1bf9a1068ae",
    "final.json": "cee9ee0c7badf3615afb49b7d8e0aa21f6818abe24fab69830c4d1bf9a1068ae",
}
WALL = ("round_wall_s", "episode_wall_max_s", "elapsed_s", "learn_s", "validation_wall_s", "wall_s")


#: 결정 135 ①(2026-11-23) 뒤 s3train 기본(메뉴 v3 K = 13, `--menu` 없음)의 같은 짧은 학습 — 표준 타이밍 시뮬레이터로 낸 새 지문(골든 추가).
#: 2026-11-24 관측 상수 재도출(결정 133 ①)로 `SHORT_DIGESTS`와 같은 파일들만 다시 재생성(전 값: curve 6852a1a4…, validation.csv 06128ca9…,
#: validation.md 6292c76f…, round_001·final e0f71fb3…).
SHORT_DIGESTS_V3 = {
    "config_text": "1d3efb7f801dbbf6c7f7060d2d9b161a8fc03f1e3589806fd1663d8f912e73fa",
    "curve.csv": "acefdaf6f52f8d10e2cbd7ca6ff0f682f3b6f32a14aa95ea61d9e86cbe6d4caa",
    "transitions.csv": "6f419f0628fef52501a70c11a004c68cebe1e1d966b258fcc60895d1307663d0",
    "episodes.csv": "a3703a98caae83f679acda1883e713a1edc45551d5f2f5dc978ccac6411ca50d",
    "validation.csv": "68ab1068b93032d65064a73ed8f54c873e85d28720ce4fdbfbf75bafcd1675c2",
    "validation.md": "d7fb477ac10f9f65860e3fb075cd596a3660db26ee5cc439024fa06c6abb32fa",
    "round_001.json": "fb69f3de9da435be8969f87d8cdc76e1d27ae2ac126c53c107bad0a21e9990a2",
    "final.json": "fb69f3de9da435be8969f87d8cdc76e1d27ae2ac126c53c107bad0a21e9990a2",
}


def run_digests(out: Path) -> dict:
    d = {}
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    for k in ("git_head", "worker_python", "workers"):
        cfg[k] = None
    d["config_text"] = hashlib.sha256((json.dumps(cfg, ensure_ascii=False, indent=1) + "\n").encode()).hexdigest()
    for name in ("curve.csv", "transitions.csv", "episodes.csv", "validation.csv"):
        with (out / name).open(newline="", encoding="utf-8") as f:
            rows = [{k: v for k, v in r.items() if k not in WALL} for r in csv.DictReader(f)]
        d[name] = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    d["validation.md"] = hashlib.sha256((out / "validation.md").read_bytes()).hexdigest()
    for p in sorted((out / "checkpoints").iterdir()) + [out / "final.json"]:
        d[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return d


def test_a_short_real_default_training_is_byte_identical_to_the_code_before_the_traffic_option(tmp_path, capsys):
    out = tmp_path / "default"
    python = PYPY or sys.executable
    assert tm.main(SHORT_ARGS + ["--worker-python", python, "--out", str(out)], log=lambda m: None) == 0
    capsys.readouterr()
    assert run_digests(out) == SHORT_DIGESTS
    # 타이밍이 바꾼 것은 시뮬레이터 결과 파일뿐이다 — 학습 설정 텍스트는 옛 값 그대로.
    assert SHORT_DIGESTS["config_text"] == LEGACY_SHORT_DIGESTS["config_text"]
    assert all(SHORT_DIGESTS[k] != LEGACY_SHORT_DIGESTS[k] for k in SHORT_DIGESTS if k != "config_text")
    assert "16000 B 펼쳐 넣기" in (out / "curve.md").read_text(encoding="utf-8")


def test_a_short_real_default_training_uses_menu_v3(tmp_path, capsys):
    """결정 135 ①: `--menu` 없는 s3train = 메뉴 v3 K = 13. 같은 라운드 계획·seed에서 메뉴만 다르다(설정·결과 지문이 K = 15와 다르다)."""
    out = tmp_path / "v3"
    python = PYPY or sys.executable
    args = [a for a in SHORT_ARGS if a not in ("--menu", "v2-be-off")]
    assert tm.main(args + ["--worker-python", python, "--out", str(out)], log=lambda m: None) == 0
    capsys.readouterr()
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["menu_name"] == "v3-be-off" and len(cfg["menu"]["items"]) == 13
    assert run_digests(out) == SHORT_DIGESTS_V3
    assert all(SHORT_DIGESTS_V3[k] != SHORT_DIGESTS[k] for k in SHORT_DIGESTS)


# ======================================================================
# 3. 3GPP 학습 설정·이어 달리기·큐
# ======================================================================
def test_3gpp_config_records_the_traffic_and_the_rest_is_the_main_training():
    base = tm.build_config(tm.parse_args(MAIN_ARGS + ["--algo", "dqn", "--seed", "2"])[1])
    cfg = tm.build_config(tm.parse_args(MAIN_ARGS + ["--algo", "dqn", "--seed", "2", "--traffic", "tr38838m1"])[1])
    assert {k for k in cfg if cfg[k] != base[k]} == {"s3train", "validation"}
    assert cfg["s3train"]["traffic"] == "tr38838m1" and cfg["s3train"]["arrival"] == "burst" and "vo_msdu_bytes" not in cfg["s3train"]
    assert cfg["s3train"]["traffic_params"] == tri.Tr38838Model1Flow(False).params() and cfg["s3train"]["jitter"] is False
    assert {k: v for k, v in cfg["s3train"].items() if k in base["s3train"] and k != "arrival"} == {
        k: v for k, v in base["s3train"].items() if k not in ("vo_msdu_bytes", "arrival")}
    assert cfg["validation"] == dict(base["validation"], traffic="tr38838m1")
    assert tm.traffic_of(cfg) == "tr38838m1" and tm.traffic_of(base) == "spread16000"
    # 작업 JSON: 키 `traffic` 하나만 더해지고 계획·seed는 같다
    jobs_b = [tm.scenario_params(t, base) for t in tm.plan_round(base, 3) + tm.validation_tasks(base, 5)]
    jobs_c = [tm.scenario_params(t, cfg) for t in tm.plan_round(cfg, 3) + tm.validation_tasks(cfg, 5)]
    assert [dict(j, traffic="tr38838m1") for j in jobs_b] == jobs_c
    assert [t.sim_seed for t in tm.plan_round(cfg, 3)] == [t.sim_seed for t in tm.plan_round(base, 3)]
    # 학습 config가 평가 러너의 3GPP 학습 확인을 통과하고 16000 B 확인은 통과하지 못한다(JSON 왕복 뒤)
    cfg_json = json.loads(json.dumps(cfg))
    trt.check_training_config_tr(cfg_json)
    with pytest.raises(ValueError, match="vo_msdu_bytes"):
        ev.check_training_config(cfg_json)
    with pytest.raises(ValueError, match="traffic"):
        trt.check_training_config_tr(json.loads(json.dumps(base)))
    # 예상 시간 = 16000 B 모형 × 0.8
    t = tm.plan_round(cfg, 1)[0]
    assert tm.episode_cost_s(t, cfg) == pytest.approx(0.8 * tm.episode_cost_s(t, base))


def test_traffic_option_is_s3train_only_and_resume_refuses_a_different_traffic(tmp_path, capsys):
    with pytest.raises(SystemExit):
        tm.parse_args(["--traffic", "tr38838m1"])
    with pytest.raises(SystemExit):
        tm.parse_args(MAIN_ARGS + ["--traffic", "spread"])
    tm.parse_args(["--traffic", "spread16000"])            # s1s2에 기본값을 명시하는 것은 받는다
    tr = tm.build_config(tm.parse_args(MAIN_ARGS + ["--traffic", "tr38838m1"])[1])
    sp = tm.build_config(tm.parse_args(MAIN_ARGS)[1])
    for a, b in ((tr, sp), (sp, tr)):
        with pytest.raises(ValueError, match="s3train"):
            tm._check_resume(a, b)
    tm._check_resume(tr, json.loads(json.dumps(tr)))
    # 검증 절과 학습 절의 트래픽이 다르면 작업을 만들지 않는다
    mixed = dict(tr, validation=dict(tr["validation"], traffic="spread16000"))
    with pytest.raises(ValueError, match="섞지 않는다"):
        tm.scenario_params(tm.validation_tasks(mixed, 5)[0], mixed)
    assert tm.main(MAIN_ARGS + ["--traffic", "tr38838m1", "--algo", "tabq", "--seed", "1", "--dry-run", "--rounds", "2",
                                "--validate-every", "2", "--out", str(tmp_path / "x")]) == 0
    text = capsys.readouterr().out
    assert "VO tr38838m1" in text and "3GPP TR 38.838 Model 1(결정 112)" in text and "3GPP 비 상한 0.8" in text
    assert not (tmp_path / "x").exists()


@pytest.mark.skipif(PYPY is None, reason="pypy3이 없다(CPython 워커로는 이 시험이 수 분 걸린다)")
def test_a_short_real_3gpp_training_and_resume_refusal(tmp_path, capsys):
    out = tmp_path / "tr"
    argv = SHORT_ARGS + ["--traffic", "tr38838m1", "--worker-python", PYPY, "--out", str(out)]
    logs = []
    assert tm.main(argv, log=logs.append) == 0
    capsys.readouterr()
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["s3train"]["traffic"] == "tr38838m1" and cfg["validation"]["traffic"] == "tr38838m1"
    eps = list(csv.DictReader((out / "episodes.csv").open(encoding="utf-8")))
    assert all(r["scenario"].endswith("-tr38838m1") for r in eps) and len(eps) == 2
    val = list(csv.DictReader((out / "validation.csv").open(encoding="utf-8")))
    assert [(r["scenario"], r["seed"], r["decisions"]) for r in val] == [("S3a", "24", "7"), ("S3b", "24", "7")]
    assert "3GPP TR 38.838 Model 1(결정 112)" in (out / "curve.md").read_text(encoding="utf-8")
    assert any("트래픽 tr38838m1" in m for m in logs)
    # 16000 B 기본 실행과 같은 라운드 계획·seed, 다른 트래픽 → 다른 지문
    base = tmp_path / "base"
    assert tm.main(SHORT_ARGS + ["--worker-python", PYPY, "--out", str(base)], log=lambda m: None) == 0
    capsys.readouterr()
    eb = list(csv.DictReader((base / "episodes.csv").open(encoding="utf-8")))
    assert [(r["sim_seed"], r["explore_seed"]) for r in eps] == [(r["sim_seed"], r["explore_seed"]) for r in eb]
    assert all(a["fingerprint"] != b["fingerprint"] for a, b in zip(eps, eb))
    # 트래픽을 빼고 이어 달리면 거부(설정의 s3train 절이 다르다), 같은 트래픽이면 이어 달린다
    with pytest.raises(SystemExit):
        tm.main([a for a in argv if a not in ("--traffic", "tr38838m1")] + ["--resume", "--rounds", "2"], log=lambda m: None)
    capsys.readouterr()
    argv2 = list(argv)
    argv2[argv2.index("--rounds") + 1] = "2"
    assert tm.main(argv2 + ["--resume"], log=lambda m: None) == 0
    capsys.readouterr()
    assert [r["round"] for r in csv.DictReader((out / "curve.csv").open(encoding="utf-8"))] == ["1", "2"]
    # 학습 체크포인트 → 평가 러너의 정책 항목(학습 확인만 3GPP 판 — 짧은 검증 길이·라운드는 시험용으로 고쳐 넣는다)
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    cfg["validation"]["episode_us"] = ev.EPISODE_US
    (out / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="phase_us"):          # 줄인 배치(구간 0.5 s)는 3GPP 학습 확인이 거른다(깨뜨리기)
        trt.policy_entry(out / "final.json", expect_rounds=None)
    cfg["s3train"]["phase_us"] = s3t.PHASE_US
    (out / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    entry, snap = trt.policy_entry(out / "final.json", expect_rounds=None)
    assert entry["name"] == "TabQ-s1" and entry["active_pedca"] == "capable" and snap["algo"] == "tabq"
    with pytest.raises(ValueError, match="거부"):
        ev.policy_entry(out / "final.json", expect_rounds=None)          # 16000 B 평가 러너는 3GPP 학습 체크포인트를 받지 않는다


@pytest.mark.skipif(dq is None, reason="tools/distrib/queue.py(작업 큐)가 없다")
def test_queue_add_train_passes_the_traffic_and_places_the_runs():
    for algo, seed in (("tabq", 1), ("dqn", 3)):
        args = MAIN_ARGS + ["--traffic", "tr38838m1", "--algo", algo, "--seed", str(seed)]
        extra = dict(require=["train-ok"], forbid=["numpy25"] if algo == "dqn" else [])
        spec = dq.make_train_spec(args, tid=f"tr-{algo}-s{seed}", commit="0" * 40, out_name=f"main_tr_{algo}_s{seed}", **extra)
        assert spec["id"] == f"tr-{algo}-s{seed}" and spec["out_name"] == f"main_tr_{algo}_s{seed}" and spec["train_args"] == args
        node = {"python": "/py", "pypy": "/pypy", "workers": 10, "repo": "/r"}
        argv = dq.resolve_argv(spec, node, "/o", resume=False)
        assert argv[2:2 + len(args)] == args
        _, parsed = tm.parse_args(argv[2:])                         # 노드에서 학습 스크립트가 그대로 받는다
        assert parsed.traffic == "tr38838m1" and parsed.out == "/o" and parsed.worker_python == "/pypy"
        st_ = {"id": spec["id"], "status": "queued", "runs": [], "failures": 0, "failed_nodes": [], "pinned_tags": None}
        node_a = {"name": "node-a", "tags": ["train-ok", "resume-ok", "dqn-ok", "numpy25"]}
        node_b = {"name": "node-b", "tags": ["train-ok", "resume-ok", "dqn-ok", "numpy126"]}
        node_c = {"name": "node-c", "tags": ["resume-ok", "dqn-ok", "numpy126"]}
        node_d = {"name": "node-d", "tags": ["train-ok", "resume-ok"], "drained": True}
        ok = {n["name"]: dq.eligible(spec, st_, n, "0" * 40, has_seed)[0]
              for n in (node_a, node_b, node_c, node_d) for has_seed in (False, True)}
        assert ok == ({"node-a": True, "node-b": True, "node-c": False, "node-d": False} if algo == "tabq"
                      else {"node-a": False, "node-b": True, "node-c": False, "node-d": False})


# ======================================================================
# 4. 평가 러너
# ======================================================================
def test_rebound_evaluation_functions_are_the_original_code_objects():
    for name, keys in trt.REBOUND_RUNNER.items():
        fn = getattr(trt, name)
        orig = getattr(ev, name) if name == "policy_entry" else getattr(et, name)
        assert fn.__code__ is orig.__code__, name
        for key in keys:
            if key == "__file__":
                assert fn.__globals__[key] == str(Path(trt.__file__).resolve())
            elif key == "check_training_config":
                assert fn.__globals__[key] is trt.check_training_config_tr
            else:
                assert fn.__globals__[key] is getattr(trt, key), (name, key)
        # 다시 묶은 함수의 전역은 묶을 때의 사본이라 그 뒤 모듈에 생긴 이름(`__warningregistry__` 등)은 없을 수 있다 — 있는 이름만 맞댄다
        assert all(fn.__globals__[k] is v for k, v in orig.__globals__.items() if k not in keys and k in fn.__globals__), name
        assert set(orig.__globals__) - set(fn.__globals__) <= {"__warningregistry__"}, name
    assert trt.measure is et.measure and trt.validate_record is et.validate_record
    assert et.run.__globals__["load_plan"] is et.load_plan               # 동결 러너는 그대로
    srcs = trt.source_hashes()
    assert set(srcs) == set(et.source_hashes()) | {"experiments/eval_menu_rl_s3_trt.py", "experiments/menu_rl_s3train_tr.py"}


def _tr_config():
    return json.loads(json.dumps(tm.build_config(tm.parse_args(MAIN_ARGS + ["--traffic", "tr38838m1", "--algo", "tabq",
                                                                            "--seed", "1"])[1])))


@pytest.mark.parametrize("mutate,msg", [
    (lambda c: c.update(rounds_requested=79), "rounds_requested"),
    (lambda c: c.update(menu_name="v2-be"), "menu_name"),
    (lambda c: c.update(reward="v2"), "reward"),
    (lambda c: c.update(active_pedca_capable=False), "active_pedca_capable"),
    (lambda c: c["validation"].update(seeds=[20, 24]), "검증 seed"),
    (lambda c: c["validation"].update(episode_us=4_500_000), "validation.episode_us"),
    (lambda c: c["validation"].pop("traffic"), "validation.traffic"),
    (lambda c: c["s3train"]["traffic_params"].update(fps=30), "traffic_params"),
    (lambda c: c["s3train"].update(warmup_us=500_000), "warmup_us"),
    (lambda c: c["s3train"].update(vo_msdu_bytes=16000), "vo_msdu_bytes"),
    (lambda c: c["s3train"].update(phase_us=500_000), "phase_us"),
    (lambda c: c["s3train"]["pairs"].pop(), "pairs"),
    (lambda c: c.update(algo="ppo"), "algo"),
])
def test_training_check_keeps_the_16000_checks_and_only_swaps_the_traffic(mutate, msg):
    cfg = _tr_config()
    trt.check_training_config_tr(cfg)
    mutate(cfg)
    with pytest.raises(ValueError, match=msg):
        trt.check_training_config_tr(cfg)


def fake_plan_trt(policies=None):
    index = tet.fake_index()
    refs_tr = dict(P0=dict(path="c.json", task_id="tr-260", source=["s3_tr38838", "tr-260"], result_sha="0" * 64,
                           schedule=None, window_us=1_000_000),
                   P2beguard=dict(path="d.json", task_id="tr-280", source=["s3_tr38838", "tr-280"], result_sha="0" * 64,
                                  schedule=index["schedules"]["beguard"]["S3a"]["P2"], window_us=1_000_000))
    pols = tet.fake_policies() if policies is None else policies
    with tet.synthetic_k15():
        return trt.plan_value(pols, tet.fake_refs16(), refs_tr, index, k15_dir="k15", k14_dir="k14", s3tr_plan="p.json",
                              git_commit="a" * 40, sources=trt.source_hashes(), training_traffic=trt.training_traffic_of(pols))


def test_plan_records_the_3gpp_training_and_the_two_runners_refuse_each_other(tmp_path):
    plan = fake_plan_trt()
    sub = plan["subsets"]
    assert len(sub["gate"]) == 4 and len(sub["evaluation"]) == 60 and sub["rule"] == [] and plan["rule_items"] == {}
    assert plan["training_traffic"]["name"] == "tr38838m1" and plan["eval_traffic"] == st.traffic_spec()
    assert plan["training_traffic"]["s3train"] == st._jl(s3tr.expected_s3train_tr())
    assert (plan["experiment"], plan["plan_kind"], plan["decisions"]) == ("eval_menu_rl_s3_trt", "tr38838-trained", ["112", "71", "102"])
    frozen = tet.fake_plan(())
    assert plan["tasks"] == frozen["tasks"] and plan["subsets"] == frozen["subsets"]      # 같은 작업(같은 측정 경로)
    (tmp_path / "trt.json").write_bytes(cs.canonical(plan))
    (tmp_path / "frozen.json").write_bytes(cs.canonical(frozen))
    trt.load_plan(tmp_path / "trt.json")
    with pytest.raises(ValueError, match="계획이 아니다"):
        trt.load_plan(tmp_path / "frozen.json")
    with pytest.raises(ValueError, match="계획이 아니다"):
        et.load_plan(tmp_path / "trt.json")
    for mutate, msg in ((lambda p: p["training_traffic"].update(name="spread16000"), "학습 트래픽"),
                        (lambda p: p["training_traffic"]["s3train"].update(arrival="spread"), "학습 트래픽"),
                        (lambda p: p["eval_traffic"]["params"].update(fps=30), "평가 트래픽"),
                        (lambda p: p.update(rule_items={"tr38838": {}}), "규칙"),
                        (lambda p: p["design"].update(policy="x"), "설계"),
                        (lambda p: p["tasks"][10].update(seed=7), "작업 목록")):
        bad = copy.deepcopy(plan)
        mutate(bad)
        (tmp_path / "bad.json").write_bytes(cs.canonical(bad))
        with pytest.raises(ValueError, match=msg):
            trt.load_plan(tmp_path / "bad.json")
    for bad in ("tr38838", "spread16000", "tr38838,spread16000"):
        with pytest.raises(ValueError, match="none"):
            trt.parse_rule_items(bad)
    assert trt.parse_rule_items("none") == [] and trt.parse_rule_items(None) == []
    text = trt.plan_text(plan)
    assert "학습 트래픽 tr38838m1 → 평가 트래픽 tr38838m1(결정 112 — 3GPP로 학습한 정책)" in text and "재학습 없음" not in text


# ======================================================================
# 5. 요약·audit(합성 기록)
# ======================================================================
def _decisions(task, plan, result, shift):
    """합성 RL 결과에 결정 행·결정 요약(실제 measure의 모양 — `eval_menu_rl_s3.decision_summary`)을 더한다."""
    menu = MENU_V2_BE_OFF
    items = tet.policy_items(dict(task, train_seed=task["train_seed"] + shift), plan)
    phase_us = task["episode_us"] // 3
    rows = []
    for w, start in enumerate(range(ev.OBS_WINDOW_US, task["episode_us"], task["window_us"])):
        end = start + task["window_us"]
        label = items[min(2, start // phase_us)]
        idx = menu.labels.index(label)
        item = menu.items[idx]
        ph = next((p["label"] for p in result["phases"] if p["start_us"] <= start and end <= p["end_us"]), None)
        rows.append(dict(window=w + 2, start_us=start, end_us=end, phase=ph, index=idx, item=item.name, label=label,
                         mode="unseen" if (w + task["seed"]) % 4 == 0 else "greedy", off=bool(item.is_off), be_aifsn=item.be_aifsn,
                         b_after=0, imputed_after=[0, 0, None]))
    return dict(result, decisions=rows, decision_summary=ev.decision_summary(rows, [p["label"] for p in result["phases"]], menu.names),
                item_names=list(menu.names), off_items=[menu.name_of(i) for i in menu.off_indices],
                be5_items=[it.name for it in menu.items if it.be_aifsn == 5])


def measure_with(shift):
    def fn(task, plan, plan_dir, *, trace=True):
        moved = dict(task, train_seed=task["train_seed"] + shift)
        result, samples, timing = tet.fake_rl_measure(moved, plan, plan_dir, trace=trace)
        result = dict(result, task=task)
        return st._jl(_decisions(task, plan, result, shift)), samples, timing
    return fn


def training_dir(root: Path, algo: str, seed: int) -> dict:
    """합성 학습 폴더(config.json·curve.csv 12라운드·validation.csv 5·10·12라운드 × S3a·S3b × seed 24·25)."""
    d = root / f"{algo}_s{seed}"
    d.mkdir(parents=True)
    (d / "config.json").write_text(json.dumps(dict(algo=algo, seed=seed, traffic="tr38838m1")), encoding="utf-8")
    (d / "final.json").write_text("{}", encoding="utf-8")
    k = (1 if algo == "tabq" else 2) * seed
    with (d / "curve.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["round", "mean_reward", "off_share"])
        w.writeheader()
        for r in range(1, 13):
            w.writerow(dict(round=r, mean_reward=-3.0 + 0.1 * r + 0.01 * k, off_share=0.05 * (r % 5)))
    cols = tm.validation_columns(MENU_V2_BE_OFF)
    with (d / "validation.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in (5, 10, 12):
            for sc in ("S3a", "S3b"):
                for s in (24, 25):
                    row = {c: 0 for c in cols}
                    row.update(round=r, scenario=sc, seed=s, decisions=34, mean_reward=-2.0 - 0.01 * (r + s + k),
                               b_mean=0.1 * (s - 24), phase1_worst_p95_us=5000 + r + s, phase2_worst_p95_us=9000 + k,
                               phase3_worst_p95_us="" if (r, sc, s) == (5, "S3b", 25) else 6000,
                               n_vo12_be12=(s - 24) * 3, be5_vo12_be12=0.5 if s == 25 else "nan", unseen=s - 24,
                               imputed_windows=0, imputed_max_us="", off_share=0.25, off_vo4_be12=0.1, off_vo12_be12=0.9,
                               off_vo12_be0="nan" if sc == "S3a" else 1.0, fingerprint="f", wall_s=1.0)
                    w.writerow(row)
    return dict(checkpoint=str(d / "final.json"), config=str(d / "config.json"), config_sha256=cs.file_sha(d / "config.json"))


def build_eval(root: Path, s3: dict, *, retrained: bool) -> dict:
    index = et.tr_index(s3["path"], s3["out"])
    refs_tr = et.tr_gate_references(index)
    pols = tet.fake_policies()
    if retrained:
        pols = [dict(p, **training_dir(root / "train", p["algo"], p["train_seed"])) for p in pols]
        with tet.synthetic_k15():
            plan = trt.plan_value(pols, tet.fake_refs16(), refs_tr, index, k15_dir="k15", k14_dir="k14", s3tr_plan=s3["path"],
                                  git_commit="a" * 40, sources=trt.source_hashes(), training_traffic=trt.training_traffic_of(pols))
        runner, out = trt, root / "eval_trt"
    else:
        with tet.synthetic_k15():
            plan = et.plan_value(pols, tet.fake_refs16(), refs_tr, index, {}, k15_dir="k15", k14_dir="k14", s3tr_plan=s3["path"],
                                 git_commit="a" * 40, sources=et.source_hashes(), training_traffic=et.training_traffic_of(pols))
        runner, out = et, root / "eval"
    out.mkdir(parents=True)
    (out / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    cs.atomic_json(out / ev.COMPAT_JSON, dict(status="PASS", plan_sha=runner.plan_sha(plan), comparisons=[
        dict(task_id=t, equal=True, new_result_sha=None) for t in plan["subsets"]["gate"]]))
    for tid in plan["subsets"]["evaluation"]:
        runner.execute(out / ev.PLAN_JSON, out, tid, measure_fn=measure_with(1 if retrained else 0), renice=False)
    return dict(out=out, plan=plan)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        tet.patch_all(mp)
        root = tmp_path_factory.mktemp("trt")
        s3 = s3w.build_world(root / "s3")
        frozen = build_eval(root, s3, retrained=False)
        retrained = build_eval(root, s3, retrained=True)
        plain = tc.summarize(s3["path"], s3["out"], frozen["out"], skip_crosscheck="합성", reps=200, summary_dir=root / "plain")
        summary = tc.summarize(s3["path"], s3["out"], frozen["out"], skip_crosscheck="합성", reps=200,
                               eval_retrained=retrained["out"], skip_retrained_crosscheck="합성")
        code, aud = tc.audit(s3["path"], s3["out"], frozen["out"], eval_retrained=retrained["out"])
        yield dict(root=root, s3=s3, frozen=frozen, retrained=retrained, plain=plain, summary=summary, code=code, audit=aud)


@pytest.fixture
def small(monkeypatch):
    tet.patch_all(monkeypatch)


def test_retrained_summary_end_to_end(world, small):
    assert world["code"] == 0, world["audit"]["findings"][:5]
    s = world["summary"]
    r = s["retrained"]
    assert r["header"] == tc.RETRAINED_HEADER and r["training_traffic"]["name"] == "tr38838m1"
    assert s["training_traffic"]["name"] == "spread16000" and r["eval_traffic"] == s["eval_traffic"]
    assert {k: v for k, v in s.items() if k != "retrained"} == world["plain"]          # 동결 절은 선택 입력과 무관
    assert len(r["cells"]) == len(s["cells"]) and [c["kind"] for c in r["cells"]] == [c["kind"] for c in s["cells"]]
    assert {c["kind"] for c in r["cells"]} == {"ratio", "ms"}
    ratio = next(c for c in r["cells"] if c["kind"] == "ratio")
    assert ratio["algos"]["tabq"]["capture"] is not None
    frozen_cell = next(c for c in s["cells"] if (c["variant"], c["scenario"], c["phase"]) ==
                       (ratio["variant"], ratio["scenario"], ratio["phase"]))
    assert ratio["algos"]["dqn"]["frozen_mean_us"] == pytest.approx(frozen_cell["algos"]["dqn"]["rl_mean_us"])
    m = r["minus_frozen"][0]["algos"]["tabq"]
    assert m["train_seeds"] == [1, 2, 3] and set(m["pairs"]) == {"s1", "s2", "s3"} and m["diff"]["df"] == 2
    assert m["diff"]["mean"] == pytest.approx(m["retrained_mean_us"] - m["frozen_mean_us"])
    assert any(x["algos"]["tabq"]["diff"]["mean"] != 0 for x in r["minus_frozen"])           # 합성 결과가 실제로 다르다
    a = next(x for x in r["actions"] if x["phase"] == "whole")
    assert a["retrained"]["tabq"]["chosen"] == a["frozen"]["tabq"]["chosen"] > 0 and a["retrained"]["tabq"]["top_items"]
    assert set(r["training"]) == {p["name"] for p in world["retrained"]["plan"]["policies"]}
    t = r["training"]["TabQ-s1"]
    assert [(b["first"], b["last"]) for b in t["reward_blocks"]] == [(1, 10), (11, 12)] and t["validation_rounds"] == [5, 10, 12]
    assert t["validation_last"]["S3a"]["seeds"] == [24, 25] and t["validation_last"]["S3a"]["be5_vo12_be12"] == 0.5
    v5 = next(e for e in t["validation_curve"] if e["round"] == 5)
    assert v5["scenarios"]["S3b"]["phase_p95_us"][2] is None
    md = (world["frozen"]["out"] / "summary" / tc.SUMMARY_MD).read_text(encoding="utf-8")
    assert tc.RETRAINED_HEADER in md and "학습 기록" in md and "3GPP 학습 − 동결" in md
    rows = (world["frozen"]["out"] / "summary" / tc.SUMMARY_CSV).read_text(encoding="utf-8").splitlines()
    assert any(",rl3gpp_minus_frozen_us," in x for x in rows) and any(",rl3gpp|dqn," in x for x in rows)


def test_without_the_option_the_summary_files_are_the_old_ones(world, small, tmp_path):
    a = tc.summarize(world["s3"]["path"], world["s3"]["out"], world["frozen"]["out"], skip_crosscheck="합성", reps=200,
                     summary_dir=tmp_path / "a")
    assert a == world["plain"] and "retrained" not in a
    for name in (tc.SUMMARY_JSON, tc.SUMMARY_MD, tc.SUMMARY_CSV):
        assert (tmp_path / "a" / name).read_bytes() == (world["root"] / "plain" / name).read_bytes()
    code, value = tc.audit(world["s3"]["path"], world["s3"]["out"], world["frozen"]["out"],
                           summary_path=tmp_path / "a" / tc.SUMMARY_JSON, report=tmp_path / "a" / "audit.json")
    assert code == 0 and "retrained" not in value["checked"]


def _copy(world, tmp_path):
    out = tmp_path / "eval"
    shutil.copytree(world["frozen"]["out"], out)
    rout = tmp_path / "eval_trt"
    shutil.copytree(world["retrained"]["out"], rout)
    return out, rout


def _summary(out):
    return json.loads((out / "summary" / tc.SUMMARY_JSON).read_text(encoding="utf-8"))


def test_audit_detects_tampering_with_the_retrained_section(world, small, tmp_path):
    s3 = world["s3"]
    out, rout = _copy(world, tmp_path)
    # ① 3GPP 학습 기록 하나의 구간 값(SHA는 다시 맞춘다)
    tid = world["retrained"]["plan"]["subsets"]["evaluation"][3]
    path = rout / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    rec["result"]["phases"][1]["worst_vo_p95_us"] += 500.0
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    s = _summary(out)
    s["retrained"]["records"][tid] = rec["result_sha"]
    cs.atomic_json(out / "summary" / tc.SUMMARY_JSON, s)
    code, value = tc.audit(s3["path"], s3["out"], out, eval_retrained=rout)
    assert code == 1 and any(f["check"].startswith(f"retrained phase p95 {tid}") for f in value["findings"])
    # ② 요약의 3GPP 학습 − 동결 구간·행동 분포·학습 기록
    for mutate, prefix in ((lambda r: r["minus_frozen"][2]["algos"]["dqn"]["diff"].update(low=-1.0), "minus frozen dqn"),
                           (lambda r: r["minus_frozen"][0]["algos"]["tabq"]["bootstrap"].update(high=9e9), "minus frozen boot"),
                           (lambda r: r["actions"][1]["retrained"]["tabq"].update(off_share=0.123), "retrained actions retrained"),
                           (lambda r: r["actions"][0]["frozen"]["dqn"].update(top_items=[["M3", 1.0]]), "retrained actions frozen"),
                           (lambda r: r["cells"][0]["algos"]["dqn"].update(frozen_mean_us=1.0), "retrained means dqn"),
                           (lambda r: r["be_cost"][0]["retrained"]["tabq"].update(mean_pct=55.0), "retrained be retrained"),
                           (lambda r: r["training"]["DQN-s2"]["reward_blocks"][0].update(mean_reward=0.0), "training blocks"),
                           (lambda r: r["training"]["TabQ-s3"]["validation_last"]["S3b"].update(unseen=99), "training validation last")):
        out2, rout2 = _copy(world, tmp_path / prefix.replace(" ", "_"))
        s = _summary(out2)
        mutate(s["retrained"])
        cs.atomic_json(out2 / "summary" / tc.SUMMARY_JSON, s)
        code, value = tc.audit(s3["path"], s3["out"], out2, eval_retrained=rout2)
        assert code == 1 and any(f["check"].startswith(prefix) for f in value["findings"]), (prefix, value["findings"][:3])
    # ③ 학습 CSV를 요약 뒤에 바꾸면 파일 SHA가 어긋난다
    out3, rout3 = _copy(world, tmp_path / "csv")
    curve = Path(world["retrained"]["plan"]["policies"][0]["checkpoint"]).parent / "curve.csv"
    saved = curve.read_bytes()
    try:
        curve.write_bytes(saved + b"13,-1.0,0.0\n")
        code, value = tc.audit(s3["path"], s3["out"], out3, eval_retrained=rout3)
        assert code == 1 and any(f["check"].startswith("training files") for f in value["findings"])
    finally:
        curve.write_bytes(saved)
    # ④ 절과 폴더 중 하나만
    code, value = tc.audit(s3["path"], s3["out"], out3)
    assert code == 1 and any(f["check"] == "retrained input" for f in value["findings"])


def test_summary_refuses_mixed_or_unpaired_inputs(world, small, tmp_path, monkeypatch):
    s3 = world["s3"]
    out, rout = _copy(world, tmp_path)
    # 동결 폴더와 3GPP 학습 폴더를 바꿔 넣으면 각 러너의 load_plan이 거부한다
    with pytest.raises(ValueError):
        tc.summarize(s3["path"], s3["out"], rout, skip_crosscheck="x", reps=10, eval_retrained=out,
                     skip_retrained_crosscheck="x", summary_dir=tmp_path / "s1")
    # 같은 폴더를 두 번(3GPP 학습 자리에 동결 폴더)
    with pytest.raises(ValueError, match="계획이 아니다"):
        tc.summarize(s3["path"], s3["out"], out, skip_crosscheck="x", reps=10, eval_retrained=out,
                     skip_retrained_crosscheck="x", summary_dir=tmp_path / "s2")
    # 교차 확인 보고도 이유도 없으면 거부
    with pytest.raises((ValueError, FileNotFoundError)):
        tc.summarize(s3["path"], s3["out"], out, skip_crosscheck="x", reps=10, eval_retrained=rout, summary_dir=tmp_path / "s3")
    # 3GPP 학습 계획이 고정한 S3 상한이 다르다
    plan = cs.read_json(rout / ev.PLAN_JSON)
    plan["baselines"]["s3_tr38838"]["plan_sha"] = "9" * 64
    (rout / ev.PLAN_JSON).unlink()
    (rout / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    with pytest.raises(ValueError):
        tc.summarize(s3["path"], s3["out"], out, skip_crosscheck="x", reps=10, eval_retrained=rout, skip_retrained_crosscheck="x",
                     summary_dir=tmp_path / "s4")
    # 학습 seed가 짝이 맞지 않는다
    with pytest.raises(ValueError, match="짝"):
        tc.paired_minus_frozen({1: [1.0] * 5, 2: [1.0] * 5, 4: [1.0] * 5}, {1: [0.0] * 5, 2: [0.0] * 5, 3: [0.0] * 5}, key="k", reps=10)
    # 계획의 학습 seed가 동결과 다르면(관문·교차 확인보다 먼저) 거부 — 작업 목록이 seed를 품어 실제 계획은 load_plan이 먼저 막으므로 읽기를 바꿔 본다
    x = dict(plan=world["frozen"]["plan"], splan=cs.read_json(s3["path"]), eplan=cs.read_json(s3["out"] / "eval_plan.json"))
    plan = cs.read_json(world["retrained"]["out"] / ev.PLAN_JSON)
    for p in plan["policies"]:
        p["train_seed"] += 3 if p["algo"] == "dqn" else 0
    monkeypatch.setattr(trt, "load_plan", lambda path: plan)
    with pytest.raises(ValueError, match="짝"):
        tc.load_retrained(x, world["retrained"]["out"], skip_crosscheck="x")


def test_paired_minus_frozen_is_the_paired_difference():
    tt = {1: [10.0, 11, 12, 13, 14], 2: [5.0, 5, 6, 6, 7], 3: [9.0, 8, 7, 6, 5]}
    fz = {1: [9.0, 11, 11, 12, 13], 2: [6.0, 6, 6, 6, 6], 3: [9.0, 9, 9, 9, 9]}
    b = tc.paired_minus_frozen(tt, fz, key="t", reps=500)
    d = {s: [a - c for a, c in zip(tt[s], fz[s])] for s in tt}
    assert b["pairs"]["s1"]["mean"] == pytest.approx(sum(d[1]) / 5) and b["pairs"]["s1"]["df"] == 4
    assert b["diff"]["mean"] == pytest.approx(sum(sum(v) / 5 for v in d.values()) / 3) and b["diff"]["df"] == 2
    lo, hi = tc._a_boot([d[1], d[2], d[3]], {"zero": [0.0] * 5}, reps=500, key="t", ratio=False)[0]["zero"]
    assert (b["bootstrap"]["low"], b["bootstrap"]["high"]) == pytest.approx((lo, hi))
    assert b["bootstrap"]["low"] <= b["diff"]["mean"] <= b["bootstrap"]["high"]


def test_frozen_and_retrained_names_and_files_of_the_new_modules():
    """동결 파일은 그대로(SHA 고정 — `test_tr38838_traffic.FROZEN_SOURCES`), 새 모듈은 그 파일을 import만 한다."""
    frozen = importlib.import_module("test_tr38838_traffic").FROZEN_SOURCES
    for name, sha in frozen.items():
        assert hashlib.sha256((EXPERIMENTS / name).read_bytes()).hexdigest() == sha, name
    for path in ("menu_rl_s3train_tr.py", "eval_menu_rl_s3_trt.py"):
        text = (EXPERIMENTS / path).read_text(encoding="utf-8")
        assert "결정 112" in text


def test_cli_writes_the_retrained_summary_and_audit_beside_the_frozen_ones(world, small, tmp_path, capsys):
    """깨뜨리기: `--eval-retrained` 요약·audit를 기본 위치에 쓰면 동결 요약·audit 보고를 덮는다 — CLI `--summary-dir`·`--report`로 따로 쓴다."""
    s3 = world["s3"]
    out, rout = _copy(world, tmp_path)
    before = {p.name: p.read_bytes() for p in (out / "summary").iterdir()}
    assert tc.main(["summarize", "--s3tr-plan", str(s3["path"]), "--s3tr-output", str(s3["out"]), "--eval", str(out),
                    "--skip-crosscheck", "합성", "--bootstrap-reps", "200", "--eval-retrained", str(rout),
                    "--skip-retrained-crosscheck", "합성", "--summary-dir", str(rout / "summary")]) == 0
    assert json.loads(capsys.readouterr().out)["retrained"] is True
    assert {p.name: p.read_bytes() for p in (out / "summary").iterdir()} == before          # 동결 요약은 그대로
    assert tc.main(["audit", "--s3tr-plan", str(s3["path"]), "--s3tr-output", str(s3["out"]), "--eval", str(out),
                    "--eval-retrained", str(rout), "--summary", str(rout / "summary" / tc.SUMMARY_JSON),
                    "--report", str(rout / "summary" / tc.AUDIT_JSON)]) == 0
    capsys.readouterr()
    assert {p.name: p.read_bytes() for p in (out / "summary").iterdir()} == before
    assert cs.read_json(rout / "summary" / tc.AUDIT_JSON)["status"] == "PASS"
