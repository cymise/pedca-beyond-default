"""결정 35 DS-CTS 수신 이벤트의 **온라인** 계수기(`pedca_sim.agent.ds_cts`) — RL 재학습 작업 묶음 1, 관측 v3.

무엇을 무엇과 맞대나 (DESIGN-agent-policy §7.13 "DS-CTS 수신 이벤트"):

1. **이벤트 하나하나** — 실행이 끝난 뒤(`finish`) 온라인 계수기의 이벤트 목록 (시작, 끝, 송신자 수, 수신 여부, AP 겹침)이
   `experiments/cwds_screen.py::ds_cts_events`(오프라인, 기록 전체)와 **완전히 같다**. 합성 기록과 실제 실행(seed 셋 ×
   설정 셋 — 기본값, CWds 2(공격적 항목), DSr 하한 −1(`ds-1to0`, 표준 밖)).
2. **창의 수** — 관측 창 [a, t)의 (이벤트 수, 수신 이벤트 수) = 오프라인 이벤트 중 **끝 시각이 [a, t)인 것**. 시작 시각으로
   센 오프라인 `summarize_ds_cts`·`rl_series` 칸과 다른 것은 창 경계에 걸친 이벤트뿐이다 — 그 차이도 정확히 고정한다.
3. **인과(독립 검토, 결정 57 [HIGH] 1)** — 시각 t의 관측은 t 전에 시작한 프레임만으로 정해지고, 기록 전체로 계산해
   t로 자른 것과 같다(앞부분 일치). 끝이 t 뒤인 이벤트는 t에 세지 않는다(수신이 확정될 때 그 창에서 센다, 실패면 영영
   수신으로 세지 않는다).
4. 계수기를 끼워도 시뮬레이션이 바뀌지 않는다(지문).
"""

from __future__ import annotations

import functools
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from experiments import cwds_screen as cs
from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.ds_cts import DsCtsReceptionCounter
from pedca_sim.agent.menu import MENU_V2_BE, parse_combo_label
from pedca_sim.agent.types import Action, ParamAction
from pedca_sim.config import TraceConfig
from pedca_sim.harness import DefaultPolicy, EnvOptions, FixedParamsPolicy, PolicySpec, run_episode, s1_intel
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.simulator import Simulator

AP = frozenset({0})
EVENT_KEYS = ("start_us", "end_us", "senders", "received", "ap_overlap")


def frame(kind, tx, start, end, ac="VO"):
    """채널 기록 한 줄 — `FrameRecord`의 계수기가 읽는 속성만 (오프라인 함수는 dict로 받는다)."""
    return dict(kind=kind, tx=tx, start_time=start, end_time=end, via_pedca=False, ac=ac, overlapped=False)


def feed(frames, cutoff=None, keep=True) -> DsCtsReceptionCounter:
    """시작 시각 순으로 계수기에 넣는다. `cutoff`를 주면 그 전에 시작한 프레임만 넣고 `advance(cutoff)`."""
    counter = DsCtsReceptionCounter(AP, keep_events=keep)
    for f in sorted(frames, key=lambda f: (f["start_time"], f["end_time"])):
        if cutoff is not None and f["start_time"] >= cutoff:
            break
        counter.add_frame(SimpleNamespace(**f))
    if cutoff is not None:
        counter.advance(cutoff)
    return counter


def offline(frames) -> list[dict]:
    return [{k: ev[k] for k in EVENT_KEYS} for ev in cs.ds_cts_events(frames, AP)]


def offline_counts_by_end(events, start, end) -> tuple[int, int]:
    """오프라인 이벤트(기록 전체로 판정) 중 끝 시각이 [start, end)인 것의 (수, 수신 수) — 온라인의 창 귀속."""
    chosen = [e for e in events if start <= e["end_us"] < end]
    return len(chosen), sum(e["received"] for e in chosen)


# ----------------------------------------------------------------------
# 1. 합성 기록 — 오프라인 시험(tests/test_cwds_screen.py §2)과 같은 경우
# ----------------------------------------------------------------------
@pytest.mark.parametrize("frames", [
    [frame("ds_cts", 1, 100, 128), frame("ds_cts", 2, 100, 128), frame("ds_cts", 3, 100, 128),
     frame("rts", 1, 200, 228), frame("cts", 0, 241, 269)],                      # 같은 파형 셋 = 이벤트 하나, 수신
    [frame("ds_cts", 1, 100, 128), frame("rts", 5, 110, 138)],                   # 늦게 시작한 RTS — 채널 플래그가 놓치는 겹침
    [frame("data", 9, 0, 105, ac="BE"), frame("ds_cts", 1, 100, 128)],           # 먼저 시작해 걸친 프레임
    [frame("ack", 0, 72, 100), frame("ds_cts", 1, 100, 128), frame("rts", 2, 128, 156)],  # 맞닿기만 = 겹침 아님
    [frame("ds_cts", 1, 100, 128), frame("ds_cts", 2, 109, 137)],                # 시작이 다른 DS-CTS = 다른 파형
    [frame("ds_cts", 1, 100, 128), frame("data", 0, 90, 300, ac="BE")],          # AP 송신과 겹침
    [frame("ds_cts", 0, 100, 128)],                                              # AP가 송신자
    [frame("ds_cts", 1, 100, 128), frame("ds_cts", 2, 100, 128), frame("rts", 3, 100, 128)],  # 같은 틱의 다른 파형
])
def test_synthetic_records_match_the_offline_definition(frames):
    counter = feed(frames)
    counter.finish()
    assert counter.event_dicts() == offline(frames)


def test_review_causal_case_is_not_counted_before_its_reception_is_confirmed():
    """독립 검토 [HIGH] 1의 합성 경우: DS-CTS [t−10, t+20) · 간섭 RTS [t+5, t+100).

    t까지의 프레임만 보면 그 DS-CTS는 수신된 것처럼 보이지만, 기록 전체로는 수신 안 됨이다. 온라인 계수기는 t에 이 이벤트를
    **세지 않는다**(끝이 t 뒤라 확정 전). 수신 확정 시각(t+20) 뒤의 창에서는 이벤트 1, 수신 0으로 센다.
    """
    t = 1_000
    frames = [frame("ds_cts", 1, t - 10, t + 20), frame("rts", 5, t + 5, t + 100)]
    prefix = feed(frames, cutoff=t)
    assert prefix.counts(0, t) == (0, 0)  # 확정 전 — 세지 않는다(수신으로 세는 미래 정보 누출이 없다)
    full = feed(frames)
    full.advance(t + 100)
    assert full.counts(0, t) == (0, 0)
    assert full.counts(t, t + 100) == (1, 0)  # 수신이 확정되는 창에서 — 실패로
    assert offline(frames)[0]["received"] is False
    # 간섭이 없으면 같은 이벤트는 끝(t+20) 뒤의 창에서 수신으로 센다.
    alone = feed(frames[:1])
    alone.advance(t + 20)
    assert alone.counts(0, t) == (0, 0) and alone.counts(t, t + 21) == (1, 1)


def _random_frames(rng: random.Random, n: int = 160) -> list[dict]:
    """무작위 기록 — DS-CTS 묶음(같은 시작·끝, 송신자 1–3)과 일반 프레임(AP 포함)을 섞는다. 시작은 겹치게 촘촘히."""
    frames, t = [], 0
    for _ in range(n):
        t += rng.choice((0, 0, 3, 9, 20, 41, 80))
        if rng.random() < 0.45:
            dur = rng.choice((28, 44))
            for tx in rng.sample(range(1, 9), rng.randint(1, 3)):
                frames.append(frame("ds_cts", tx, t, t + dur))
        else:
            frames.append(frame(rng.choice(("rts", "cts", "data", "ack")), rng.choice((0, 1, 2, 3, 9)), t,
                                t + rng.choice((16, 28, 44, 120, 300))))
    return frames


@pytest.mark.parametrize("seed", range(8))
def test_random_records_match_offline_and_every_cutoff_is_prefix_consistent(seed):
    """앞부분 일치(독립 검토 [HIGH] 1): t 전에 시작한 프레임만 넣은 계수기의 창 [a, t) 수 = 기록 전체를 넣은 계수기의
    같은 창 수 = 기록 전체로 판정한 오프라인 이벤트 중 끝이 [a, t)인 것. 경계에 걸친 프레임·이벤트가 반드시 생기도록
    기록 전체 범위의 모든 시작·끝 시각과 그 ±1을 잘라 본다."""
    rng = random.Random(seed)
    frames = _random_frames(rng)
    events = offline(frames)
    full = feed(frames)
    full.finish()
    assert full.event_dicts() == events
    times = sorted({f[k] + d for f in frames for k in ("start_time", "end_time") for d in (-1, 0, 1) if f[k] + d > 0})
    straddled = 0
    for t in times[:: max(1, len(times) // 60)]:
        prefix = feed(frames, cutoff=t, keep=False)
        for a in (0, max(0, t - 200), max(0, t - 37)):
            assert prefix.counts(a, t) == offline_counts_by_end(events, a, t)
        straddled += any(e["start_us"] < t < e["end_us"] for e in events)
    assert straddled  # 경계에 걸친 이벤트가 실제로 시험되었다


def test_start_times_must_not_decrease():
    counter = DsCtsReceptionCounter(AP)
    counter.add_frame(SimpleNamespace(**frame("rts", 1, 100, 128)))
    with pytest.raises(RuntimeError, match="시작 시각"):
        counter.add_frame(SimpleNamespace(**frame("rts", 2, 99, 128)))


# ----------------------------------------------------------------------
# 2. 실제 실행 — 설정 셋 × seed 셋
# ----------------------------------------------------------------------
#: 기본값(M4) · CWds 2(메뉴 v2 M2와 같은 축 — 공격적 CW 1/3 · PSRC 4) · DSr 하한 −1(결정 33, 표준 밖).
CONFIGS = ("a2_cw7-7_ds0_p1_q2", "a2_cw1-3_ds2_p4_q1", "a2_cw7-7_ds-1to0_p4_q1")
WINDOW_US = 50_000
OBS_WINDOW_US = 100_000
SIM_US = 300_000


def _traced_config(seed: int):
    cfg = intel_1144_config(16, 160, pedca=True, seed=seed, sim_time_us=SIM_US, num_vo=4)
    return replace(cfg, trace=TraceConfig(frames=True), strict_standard=False)


def _keeping_install(original):
    def install(sim, *, keep_events=False):
        return original(sim, keep_events=True)
    return install


#: 같은 슬롯 DS-CTS 묶음(senders >= 2)이 실제로 나오는 seed. 표준 타이밍(결정 126, 127, 130)과 형식별 수신 지연(결정 132)
#: 뒤에는 seed 2에 묶음이 없어 (1, 3, 4)로 옮겼다가, DS-CTS 합류 제거(결정 134 — CWds > 0 궤적이 바뀐다) 뒤에는 seed 4에
#: 묶음이 없고 1–3에는 두 항목 모두 묶음 1–5건이 있어(적대적 검증 2026-11-23 실측) 원래의 (1, 2, 3)으로 돌아왔다.
SEEDS = (1, 2, 3)


@pytest.mark.parametrize("label", CONFIGS)
@pytest.mark.parametrize("seed", SEEDS)
def test_real_runs_match_the_offline_counter_event_by_event_and_window_by_window(label, seed, monkeypatch):
    """env(관측 v3, 50 ms 결정 · 100 ms 미끄럼 창)로 돌린 실행의 채널 기록 전체를 오프라인 `cs.ds_cts_events`에 넣는다.

    - 이벤트 목록이 끝까지(`finish`) 같다.
    - 창마다 `ds_cts_events`·`ds_cts_received_events` = 오프라인 이벤트 중 끝이 그 관측 창 [obs_start, t)인 것.
    - 시작 시각으로 센 오프라인 합계(`summarize_ds_cts(events, 0, T)`)와 끝 시각으로 센 온라인 합계의 차이 = T에 걸쳐
      끝나지 않은 이벤트뿐(정확히 그 수).
    """
    monkeypatch.setattr(DsCtsReceptionCounter, "install", staticmethod(_keeping_install(DsCtsReceptionCounter.install)))
    env = PedcaEnv(_traced_config(seed), window_us=WINDOW_US, obs_window_us=OBS_WINDOW_US, obs_v3=True)
    observations = [env.reset(seed)]
    infos = []
    action = ParamAction(pedca=parse_combo_label(label))
    done = False
    while not done:
        result = env.step(action)
        observations.append(result.observation)
        infos.append(result.info)
        done = result.terminated
    sim = env.sim
    ap_ids = [s.id for s in sim.stations if s.is_ap]
    raw = cs.ds_cts_events(sim.trace.frames, ap_ids)
    events = [{k: ev[k] for k in EVENT_KEYS} for ev in raw]
    assert events, "DS-CTS가 하나도 없는 실행은 시험이 아니다"
    starts = [0] + [info["obs_window"][0] for info in infos]
    for obs, start in zip(observations, starts):
        assert (obs.ds_cts_events, obs.ds_cts_received_events) == offline_counts_by_end(events, start, obs.time_us)
    counter = env._ds_counter
    counter.finish()
    assert counter.event_dicts() == events
    if label != CONFIGS[0]:
        assert max(e["senders"] for e in events) >= 2  # 같은 파형 묶음이 실제로 시험되었다
    by_start = cs.summarize_ds_cts(raw, 0, SIM_US)
    by_end = offline_counts_by_end(events, 0, SIM_US)
    straddle = [e for e in events if e["start_us"] < SIM_US <= e["end_us"]]
    assert by_start["events"] - by_end[0] == len(straddle)
    assert by_start["received_events"] - by_end[1] == sum(e["received"] for e in straddle)


#: 위 셋 밖의 두 경로(적대적 검증 2026-11-05): AGILE LOW(enum — P-EDCA AIFSN 3 + DS-CTS 슬롯 호환 플래그, BUG-17이라 DS-CTS
#: 시각 격자가 다르다)와 메뉴 v2-BE의 `M1-be5`(CWds 2 + STA·AP의 BE AIFSN 5 — 범위 지정 형태 ⑥, AP 하향 BE의 시각이 바뀐다).
OTHER_PATHS = {"agile-low": Action.LOW, "v2be-M1-be5": MENU_V2_BE["M1-be5"]}
OTHER_SEED = 3


@pytest.mark.parametrize("path", sorted(OTHER_PATHS))
def test_agile_low_and_a_be5_menu_item_also_match_the_offline_counter(path, monkeypatch):
    monkeypatch.setattr(DsCtsReceptionCounter, "install", staticmethod(_keeping_install(DsCtsReceptionCounter.install)))
    # seed 3: 표준 타이밍에서 seed 2는 두 경로 모두 묶음이 없다(AGILE LOW 단독 3건, M1-be5 단독 3건 — 위 SEEDS 주석).
    env = PedcaEnv(_traced_config(OTHER_SEED), window_us=WINDOW_US, obs_window_us=OBS_WINDOW_US, obs_v3=True)
    observations = [env.reset(OTHER_SEED)]
    starts = [0]
    done = False
    while not done:
        result = env.step(OTHER_PATHS[path])
        observations.append(result.observation)
        starts.append(result.info["obs_window"][0])
        done = result.terminated
    sim = env.sim
    raw = cs.ds_cts_events(sim.trace.frames, [s.id for s in sim.stations if s.is_ap])
    events = [{k: ev[k] for k in EVENT_KEYS} for ev in raw]
    assert events and max(e["senders"] for e in events) >= 2
    for obs, start in zip(observations, starts):
        assert (obs.ds_cts_events, obs.ds_cts_received_events) == offline_counts_by_end(events, start, obs.time_us)
    env._ds_counter.finish()
    assert env._ds_counter.event_dicts() == events
    if path == "v2be-M1-be5":
        assert {s.edcafs["BE"].aifsn for s in sim.stations} == {5}  # STA와 AP 모두
    else:
        assert {s.pedca_params.aifsn for s in sim.stations if not s.is_ap} == {3}


@pytest.mark.parametrize("policy", ["P0", "P1-cwds2"])
@pytest.mark.parametrize("obs_window_us", [None, 100_000])
def test_the_counter_and_the_v3_options_do_not_touch_the_simulation(policy, obs_window_us):
    """관측 v3(계수기)·보상 v2를 켜고 끈 두 하네스 에피소드(같은 결정 시각)의 지문·행동·KPI가 같다 — 관측만 늘어난다.

    미끄럼 창(결정 38)은 첫 결정 시각을 관측 창 끝으로 옮기는 **타이밍** 변경이라, 행동하는 정책이면 궤적이 달라지는 것이
    정상이다 — 그래서 같은 관측 창끼리 비교한다. 행동하지 않는 P0은 미끄럼 창을 켜도 기본 env와 지문이 같다.
    """
    base = s1_intel(8, episode_us=400_000, window_us=50_000, warmup_windows=2)
    plain = base if obs_window_us is None else replace(base, env_options=EnvOptions(obs_window_us=obs_window_us))
    with_v3 = replace(base, env_options=EnvOptions(obs_window_us=obs_window_us, obs_v3=True, reward="v2"))
    make = DefaultPolicy if policy == "P0" else functools.partial(
        FixedParamsPolicy, ParamAction(pedca=parse_combo_label("a2_cw3-7_ds2_p4_q1")))
    a = run_episode(plain, PolicySpec(policy, make), 4)
    b = run_episode(with_v3, PolicySpec(policy, make), 4)
    assert a.fingerprint == b.fingerprint
    assert [r["action"] for r in a.decisions] == [r["action"] for r in b.decisions]
    assert a.phase_kpi["steady"] == b.phase_kpi["steady"] or all(
        a.phase_kpi["steady"][k] == b.phase_kpi["steady"][k]
        for k in a.phase_kpi["steady"] if not k.startswith("decision_ms"))
    # 기본 env의 결정 로그 관측에는 v3 키가 없다(모양 불변) — v3 env에는 있다.
    assert "ds_cts_received_events" not in a.decisions[1]["obs"]
    assert "ds_cts_received_events" in b.decisions[1]["obs"] and "worst_vo_p95_us" in b.decisions[1]["obs"]
    assert b.env_options == {"obs_window_us": obs_window_us, "obs_v3": True, "reward": "v2"}
    if policy == "P0":
        assert run_episode(base, PolicySpec(policy, make), 4).fingerprint == b.fingerprint
