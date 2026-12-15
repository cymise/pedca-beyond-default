"""결정 67·75·77 깨뜨리기 (2026-11-05, 두 번째 적대적 검증 — 커밋 ad6f5c9·faae839·66fc399, 구현과 다른 검증자).

`tests/test_worst_p95_queue_age.py`·`tests/test_reward_v3_be.py`는 합성 굶김(STA의 `update`를 막아 큐만 쌓이게 한 실행)과 합성 입력으로
규칙을 고정한다. 여기서는 **막지 않은 실제 경합**에서 env 값을 실행 뒤의 시뮬레이터 기록으로 따로 다시 세어 맞댄다.

1. 결정 67 큐 대기 시간 = 사후 재계산. 창 끝 T마다 모집단 STA 전원의 `vo_queue_age_by_sta`가, 실행이 끝난 뒤 그 STA의 VO 프레임 전부
   (성공 `tx_success`·재시도 한도 폐기 `tx_dropped`·lifetime 폐기 `tx_lifetime_dropped`·남은 큐) 중 **T 전에 들어왔고 T 전에 큐를 떠나지
   않은 것**(떠난 시각 `end_time` ≥ T 또는 아직 큐)의 가장 이른 enqueue로 센 T − enqueue와 같다. 두 실행 — 1144r1 BA + 짧은 VO lifetime
   (lifetime 폐기 있음), 축약형 non-BA(재시도 한도 폐기 있음) — 에서 그 가장 오래된 프레임이 **전송 중**(TXOP 진행)·**재시도 중**(QSRC 또는
   frame retry count > 0)인 창이 실제로 나온다. 머리가 같은 프레임인 동안 대기 시간은 정확히 결정 간격만큼 는다(단조). 결측 STA 목록·대체·
   폴백·최악값도 같은 기록(성공 시각이 창 안인 표본의 p95)으로 다시 계산해 맞댄다.
2. 보상 v3와 대체 값이 결정 로그의 JSON 왕복(`jsonable` → JSON → `observation_from_log`)을 견딘다 — 다시 계산한 보상·특징 v3가 env 값과 같다.
3. AP 하향 BE 성공이 **실제로 있는** 창에서도 b는 non-AP BE STA만 본다(AP 성공이 있어도 b = 1).
"""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.menu_rl import features_from_log, features_of
from pedca_sim.agent.types import RewardWeightsV3
from pedca_sim.config import SimConfig
from pedca_sim.harness.result import jsonable, observation_from_log
from pedca_sim.metrics import percentile
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.traffic import TrafficGenerator

WIN_US = 5_000
OBS_US = 10_000


def _lifetime_config():
    """1144r1 16대(VO 8 = BA, BE 8) + VO MSDU lifetime 2 ms — 경합 중 lifetime 폐기가 일어난다."""
    config = intel_1144_config(16, 160, pedca=True, seed=3, sim_time_us=200_000, num_vo=8)
    (bss,) = config.bss
    edca = replace(bss.edca, msdu_lifetime_us={**bss.edca.msdu_lifetime_us, "VO": 2_000})
    return replace(config, bss=[replace(bss, edca=edca)])


def _legacy_config():
    """축약형 20대 전원 VO(P-EDCA 4) — BA 없음, 재시도 한도 폐기가 일어난다."""
    return SimConfig(sim_time=200_000, seed=3, strict_standard=False, num_sta=20, num_vo=20, num_pedca=4)


def _run_logged(config):
    """5 ms 결정 · 10 ms 미끄럼 창, 보상 v3 + 결정 67. 창 끝마다 (T, 관측, 보상, 모집단 STA의 머리 상태)를 남긴다."""
    env = PedcaEnv(config, window_us=WIN_US, obs_window_us=OBS_US, obs_v3=True, reward_weights=RewardWeightsV3(),
                   worst_p95_queue_age=True)
    obs, reward, done = env.reset(3), None, False
    log = []
    while True:
        heads = {}
        for sta in env.sim.stations:
            if sta.id in obs.vo_population:
                edcaf = sta.edcafs["VO"]
                head = edcaf.queue[0] if edcaf.queue else None
                heads[sta.id] = dict(
                    head=id(head) if head is not None else None,
                    in_flight=head is not None and sta.txop is not None,
                    in_retry=head is not None and bool(head.retry_count or edcaf.qsrc),
                )
        log.append((env.sim.clock, obs, reward, heads))
        if done:
            break
        result = env.step({})
        obs, reward, done = result.observation, result.reward, result.terminated
    return env, log


def _frames(env) -> dict:
    """STA별 VO 프레임 전부 (enqueue, 큐를 떠난 시각 또는 None, 성공인가, 객체 id) — 실행이 끝난 뒤의 기록."""
    out = {}
    for sta in env.sim.stations:
        edcaf = sta.edcafs["VO"]
        out[sta.id] = (
            [(f.enqueue_time, f.end_time, True, id(f)) for f in edcaf.tx_success]
            + [(f.enqueue_time, f.end_time, False, id(f)) for f in list(edcaf.tx_dropped) + list(edcaf.tx_lifetime_dropped)]
            + [(f.enqueue_time, None, False, id(f)) for f in edcaf.queue]
        )
    return out


@pytest.mark.parametrize("build", [_lifetime_config, _legacy_config], ids=["ba-lifetime", "legacy-retry"])
def test_queue_age_and_imputation_match_a_post_hoc_recount_under_real_contention(build):
    env, log = _run_logged(build())
    frames = _frames(env)
    drops = sum(len(s.edcafs["VO"].tx_dropped) + len(s.edcafs["VO"].tx_lifetime_dropped) for s in env.sim.stations)
    in_flight = in_retry = imputed = fallback = same_head_pairs = 0
    previous: dict = {}
    for t, obs, _, heads in log:
        start = max(0, t - OBS_US)
        values = {}
        missing, ages = [], {}
        for sid in obs.vo_population:
            pending = [(en, fid) for en, end, _, fid in frames[sid] if en < t and (end is None or end >= t)]
            oldest = min(pending) if pending else None
            ages[sid] = t - oldest[0] if oldest else None
            # 정의: 아직 성공·폐기되지 않은 프레임 전부 — 전송 중·재시도 중인 머리 프레임 포함
            assert obs.vo_queue_age_by_sta[sid] == ages[sid], (t, sid)
            if oldest is not None and heads[sid]["head"] == oldest[1]:
                in_flight += heads[sid]["in_flight"]
                in_retry += heads[sid]["in_retry"]
            # 단조: 머리가 같은 프레임인 동안 대기 시간은 시계만큼 는다
            if oldest is not None and previous.get(sid, (None,))[0] == oldest[1]:
                assert ages[sid] - previous[sid][1] == t - previous[sid][2]
                same_head_pairs += 1
            previous[sid] = (oldest[1], ages[sid], t) if oldest else (None, None, t)
            samples = [end - en for en, end, ok, _ in frames[sid] if ok and start <= end < t]
            assert obs.vo_samples_by_sta[sid] == len(samples)
            if samples:
                values[sid] = percentile(samples, 95.0)
            else:
                missing.append(sid)
        assert obs.worst_vo_p95_missing == sorted(missing)
        values.update({sid: float(ages[sid]) for sid in missing if ages[sid] is not None})
        worst = max(values.values()) if values else float("nan")
        assert obs.worst_vo_p95_imputed == {sid: float(ages[sid]) for sid in missing if ages[sid] is not None}
        expected_fallback = {sid: worst for sid in missing if ages[sid] is None}
        assert obs.worst_vo_p95_fallback.keys() == expected_fallback.keys()
        assert all(math.isnan(v) if math.isnan(worst) else v == worst for v in obs.worst_vo_p95_fallback.values())
        assert (math.isnan(obs.worst_vo_p95_us) and math.isnan(worst)) or obs.worst_vo_p95_us == worst
        imputed += len(obs.worst_vo_p95_imputed)
        fallback += len(obs.worst_vo_p95_fallback)
    # 이 실행이 실제로 시험한 것: 전송 중·재시도 중 머리, 폐기, 대체·폴백, 같은 머리가 이어진 창
    assert in_flight >= 1 and in_retry >= 1 and drops >= 1, (in_flight, in_retry, drops)
    assert imputed >= 1 and fallback >= 1, (imputed, fallback)
    # lifetime 2 ms < 결정 간격 5 ms라 BA 실행에서는 머리가 두 창 끝을 넘겨 살아남지 못한다 — 단조는 non-BA 실행이 맡는다
    assert same_head_pairs >= (1 if build is _legacy_config else 0), same_head_pairs


def test_reward_v3_and_the_imputed_value_survive_the_decision_log_json_round_trip():
    env, log = _run_logged(_legacy_config())
    seen_nan = seen_imputed = seen_b = 0
    for _, obs, reward, _ in log:
        logged = json.loads(json.dumps(jsonable(obs.to_dict()), allow_nan=False))
        back = observation_from_log(logged)
        a, b = features_of(obs, "v3"), features_from_log(logged, "v3")
        assert all((math.isnan(x) and math.isnan(y)) or x == y for x, y in zip(a, b))
        assert back.be_starvation_indicator == obs.be_starvation_indicator
        if reward is not None:
            assert RewardWeightsV3().compute(back) == reward
        seen_nan += math.isnan(obs.worst_vo_p95_us)
        seen_imputed += bool(obs.worst_vo_p95_imputed)
        seen_b += obs.be_starvation_indicator
    assert seen_imputed >= 1  # 대체 값이 실린 창을 실제로 지났다
    assert seen_b == 0  # 축약형 전원 VO = BE STA 없음 → b = 0


@pytest.fixture
def no_uplink_be(monkeypatch):
    """non-AP STA의 full buffer BE 채우기만 막는다(트래픽 설정의 역할 `_full_buffer_acs`는 그대로 — `carries_be`는 여전히 참).
    AP의 하향 BE는 그대로 그 STA들에게 가고 STA들은 응답한다."""
    original = TrafficGenerator.step

    def step(self, sta, now):
        if sta.is_ap or "BE" not in sta._full_buffer_acs:
            return original(self, sta, now)
        saved = sta._full_buffer_acs
        sta._full_buffer_acs = tuple(ac for ac in saved if ac != "BE")
        try:
            return original(self, sta, now)
        finally:
            sta._full_buffer_acs = saved

    monkeypatch.setattr(TrafficGenerator, "step", step)


def test_b_ignores_ap_downlink_be_successes_that_actually_happen(no_uplink_be):
    config = intel_1144_config(8, 160, pedca=True, seed=4, sim_time_us=200_000)
    env = PedcaEnv(config, window_us=50_000, obs_window_us=100_000, reward_weights=RewardWeightsV3())
    rows = [(env.reset(4), None)]
    done = False
    while not done:
        result = env.step({})
        rows.append((result.observation, result.reward))
        done = result.terminated
    (ap,) = [s for s in env.sim.stations if s.is_ap]
    ap_successes = []
    for obs, reward in rows:
        start = max(0, obs.time_us - 100_000)
        ap_successes.append(sum(1 for f in ap.edcafs["BE"].tx_success if start <= f.end_time < obs.time_us))
        assert obs.num_active_be_sta == 6 and obs.num_be_success == 0 and obs.be_starvation_indicator == 1
        if reward is not None:
            assert reward == pytest.approx(RewardWeightsV3().compute(obs))
    assert all(n > 0 for n in ap_successes), ap_successes  # AP 하향 BE는 창마다 성공했지만 b에 들지 않았다


# ======================================================================
# 4. 학습 → 평가 끝까지: 보상 v3 + 결정 67 (축소판)
# ======================================================================
def _load(name: str):
    import importlib.util
    import sys
    from pathlib import Path

    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent.parent / "experiments" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _v2_from_columns(row: dict, prefix: str) -> float:
    """`transitions.csv`의 s′ 열(평균·최악 STA p95·충돌률)로 보상 v2를 다시 계산한다 — `RewardWeightsV2.compute`와 같은 식·결측 규칙."""
    mean = float(row[f"{prefix}mean_us"]) / 16_000.0
    tail = float(row[f"{prefix}worst_p95_us"]) / 16_000.0
    mean = mean if math.isfinite(mean) else 1.0
    tail = tail if math.isfinite(tail) else 1.0
    return -(mean + tail + float(row[f"{prefix}coll"]))


def test_tiny_training_and_evaluation_with_reward_v3_and_queue_age_keep_every_record_consistent(tmp_path, capsys):
    """메뉴 v2-BE × 특징 v3 × 보상 v3 × 결정 67 × 미끄럼 창(축소판) TabularQ 한 라운드 → 평가. config.json이 둘을 싣고, 전이의 보상은
    s′ 열로 다시 계산한 보상 v2에서 b ∈ {0, 1}만큼 낮고, `--resume`은 보상·결정 67이 다르면 거부하며, 평가의 `episodes.jsonl`·결정 로그가
    env 선택지와 보상 v3(= 다음 관측으로 다시 계산한 값)를 싣는다."""
    import csv

    tm, em = _load("train_menu_rl"), _load("eval_menu_rl")
    out = tmp_path / "run"
    base = ["--rounds", "1", "--episodes", "2", "--episode-s", "0.3", "--window-ms", "50", "--obs-window-ms", "100",
            "--stas", "8", "--s2-fraction", "0", "--workers", "1", "--menu", "v2-be", "--features", "v3",
            "--allow-placeholder-constants", "--out", str(out)]
    assert tm.main(base + ["--reward", "v3", "--worst-p95-queue-age"], log=lambda m: None) == 0
    capsys.readouterr()
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert cfg["reward"] == "v3" and cfg["worst_p95_queue_age"] is True and cfg["reward_weights"]["w_be"] == 1.0
    with (out / "transitions.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows
    for row in rows:
        b = _v2_from_columns(row, "s2_") - float(row["reward"])
        assert min(abs(b), abs(b - 1.0)) < 1e-9, row  # 보상 v3 = 보상 v2 − b, b는 0 또는 1
    # 같은 out에 다른 보상·결정 67로 이어 달리기 → 거부
    for other, key in ((["--reward", "v2", "--worst-p95-queue-age"], "reward"), (["--reward", "v3"], "worst_p95_queue_age")):
        capsys.readouterr()
        with pytest.raises(SystemExit):
            tm.main(base + other + ["--resume", "--rounds", "2"], log=lambda m: None)
        err = capsys.readouterr().err
        assert "--resume: 저장된 설정과 다른 키" in err and f"{key}:" in err, err
    assert json.loads((out / "config.json").read_text(encoding="utf-8")) == cfg  # 거부된 이어 달리기는 설정을 건드리지 않는다
    # 평가 — 같은 선택지로
    final = out / "final.json"
    scenarios, results, _ = em.run_evaluation(
        [str(final)], (1,), groups=("s2",), phase_us=200_000, episode_us=300_000, window_us=50_000, workers=1,
        out_dir=tmp_path / "e", log=lambda m: None, feature_sets=["v3"], obs_window_us=100_000, reward="v3",
        worst_p95_queue_age=True)
    expected = {"obs_window_us": 100_000, "obs_v3": True, "reward": "v3", "worst_p95_queue_age": True}
    eps = results["S2"]
    assert eps and all(ep.env_options == expected for ep in eps)
    lines = [json.loads(line) for path in (tmp_path / "e").rglob("episodes.jsonl")
             for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == len(eps) and all(rec["env_options"] == expected for rec in lines)
    checked = 0
    for ep in eps:
        nexts = [r["obs"] for r in ep.decisions[1:]] + [ep.final_obs]
        for record, nxt in zip(ep.decisions, nexts):
            if record["reward"] is None:
                continue
            assert record["info"]["reward_version"] == "v3"
            assert RewardWeightsV3().compute(observation_from_log(nxt)) == record["reward"]
            assert "be_starvation_indicator" in nxt and "vo_queue_age_by_sta" in nxt
            checked += 1
    assert checked >= 4


def test_the_new_options_do_not_change_the_v3_constant_choice():
    """보상 v3·결정 67을 함께 줘도 특징 v3 상수 고르기는 그대로다.

    작업 묶음 2(DESIGN-agent-policy §7.14 A)부터 v3 기본 = 실제 분포에서 잡은 상수이고,
    `--allow-placeholder-constants`는 작업 묶음 1의 자리표시자를 **고르는** 선택지다(배선 점검용).
    이 시험은 원래 "자리표시자 거부가 새 선택지로 우회되지 않는다"를 고정했다 — 거부가 사라진 뒤에도
    같은 뜻(새 선택지가 상수 고르기에 끼어들지 않음)을 지킨다. 결정 79 학습(`--scenario s3train`)은
    자리표시자를 거부한다.
    """
    tm = _load("train_menu_rl")
    _, plain = tm.parse_args(["--features", "v3", "--reward", "v3", "--worst-p95-queue-age"])
    plain_cfg = tm.build_config(plain)
    assert plain_cfg["allow_placeholder_constants"] is False
    assert not tm.make_policy(plain_cfg).placeholder_constants
    _, args = tm.parse_args(["--features", "v3", "--reward", "v3", "--worst-p95-queue-age", "--allow-placeholder-constants"])
    cfg = tm.build_config(args)
    assert cfg["allow_placeholder_constants"] is True
    assert tm.make_policy(cfg).placeholder_constants
    assert not tm.make_policy({**cfg, "allow_placeholder_constants": False}).placeholder_constants
    with pytest.raises(SystemExit):
        tm.parse_args(["--scenario", "s3train", "--allow-placeholder-constants"])
