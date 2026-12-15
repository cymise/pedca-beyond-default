"""RL 재학습 작업 묶음 2 A — `rl_series` 재구성과 관측 특징 v3 상수의 도출 (DESIGN-agent-policy §7.14).

1. 합성 기록 — 창 표본(성공 시각 [a, T)), FIFO 큐(결정 67 대체의 입력), 칸 합, 활동 일정, b의 확정 한계, 기록 검사.
2. **실제 실행으로 좌표마다 맞대기** — 온라인 env(관측 v3·보상 v3·결정 67)의 결정 로그 관측과, 같은 실행에서 러너와 같은 정의로 뜬
   `rl_series`의 재구성이 같다: 평균 지연·표본 수·최악 STA p95·결측·대체·폴백·모집단·STA별 표본 수·큐 길이·큐 대기 시간·잔여 표본·
   충돌률·활성 STA·활성 P-EDCA·활성 BE STA, 보상 = 보상 v2 − b. DS-CTS 수신 이벤트는 귀속(시작 vs 끝)이 달라 차이만 센다(≤ 2).
   정적(결정 38 실제 시각 500 ms·1 s) 하나와 게이트가 꺼지고 켜지는 전환(축소 시각) 하나.
3. 그 `rl_series` 뜨기(`capture_series`)가 실제 러너(`cwds_screen.measure`)의 부가 파일과 같다.
4. 원천 데이터가 있으면(git 밖) 상수를 다시 도출해 코드 상수와 같은지.
"""

from __future__ import annotations

import functools
import math
from pathlib import Path

import pytest

from experiments import menu_rl_constants as mc
from pedca_sim.agent.rl_series import (
    SeriesIndex,
    decision_times,
    record_layout,
    reward_v2_of,
)


def _rl(fragments, *, episode_us=1_000_000, bins=None, composition="vo4_be12", **extra):
    n = episode_us // 100_000
    base = {k: [0] * n for k in ("channel_transmissions", "channel_collision_events", "ds_cts_received_events",
                                  "ds_cts_events", "be_txops_sta", "be_txops_ap")}
    base.update(bins or {})
    sta, enq, succ = zip(*fragments) if fragments else ((), (), ())
    return dict(episode_us=episode_us, bin_us=100_000, composition=composition, bins=base,
                fragments=dict(sta_id=list(sta), enqueue_us=list(enq), success_us=list(succ)), **extra)


# ======================================================================
# 1. 합성 기록
# ======================================================================
def test_window_samples_queue_and_bins_on_a_synthetic_record():
    frags = [
        (1, 0, 150_000), (1, 100_000, 250_000), (1, 200_000, -1), (1, 300_000, -1),   # STA 1: 둘 성공, 둘 남음
        (2, 50_000, 120_000), (2, 400_000, 950_000),                                 # STA 2
        (4, 10_000, -1),                                                             # STA 4: 굶음(큐에만)
    ]
    bins = dict(channel_transmissions=[10, 0, 5, 0, 0, 0, 0, 0, 0, 5], channel_collision_events=[1, 0, 2, 0, 0, 0, 0, 0, 0, 1],
                ds_cts_received_events=[0, 3, 0, 0, 0, 0, 0, 0, 0, 1])
    index = SeriesIndex(_rl(frags, bins=bins))
    assert index.samples(1, 0, 200_000) == [150_000] and index.samples(1, 0, 250_001) == [150_000, 150_000]
    assert index.queue_at(1, 250_000) == (2, 100_000)   # 250_000 틱 전: 100_000 조각은 아직 큐(성공 = 그 틱)
    assert index.queue_at(1, 250_001) == (1, 200_000)
    assert index.queue_at(1, 200_000) == (1, 100_000)   # 200_000 투입은 그 틱 — 아직 큐에 없다
    assert index.queue_at(4, 1_000_000) == (1, 10_000) and index.queue_at(3, 500_000) == (0, None)
    w = index.window(0, 300_000)
    assert w["mean_latency_us"] == (150_000 + 150_000 + 70_000) / 3 and w["vo_success"] == 3
    assert w["vo_population"] == [1, 2, 3, 4] and w["worst_vo_p95_missing"] == [3, 4]
    assert w["worst_vo_p95_imputed"] == {4: 290_000} and w["worst_vo_p95_fallback"] == {3: 290_000}
    assert w["worst_vo_p95_us"] == 290_000          # 굶는 STA 4의 큐 대기 시간이 최악
    assert w["collision_rate"] == 3 / 15 and w["ds_cts_received_events"] == 3
    assert (w["num_active_sta"], w["num_active_pedca"], w["num_active_be_sta"]) == (16, 4, 12)
    assert (w["b_lower"], w["b_upper"]) == (1, 1)    # BE RTS 0 → 확정 굶주림
    plain = index.window(0, 300_000, queue_age=False)
    assert math.isnan(plain["worst_vo_p95_us"]) and "worst_vo_p95_imputed" not in plain
    late = index.window(900_000, 1_000_000, queue_age=False)
    assert late["vo_success"] == 1 and late["mean_latency_us"] == 550_000


def test_b_bounds_and_the_rts_lookback():
    rts = [0] * 10
    rts[4] = 2   # [0.4, 0.5) s에 non-AP BE RTS 둘
    index = SeriesIndex(_rl([(1, 0, 10)], bins=dict(be_txops_sta=rts)))
    assert (index.window(500_000, 700_000)["b_lower"], index.window(500_000, 700_000)["b_upper"]) == (0, 1)  # 앞 칸에 RTS
    assert index.window(600_000, 800_000)["b_lower"] == 1
    assert index.window(300_000, 500_000)["b_lower"] == 0
    no_be = SeriesIndex(_rl([(1, 0, 10)], composition="vo12_be0"))
    w = no_be.window(0, 1_000_000)
    assert (w["num_active_be_sta"], w["b_lower"], w["b_upper"], w["num_active_sta"]) == (0, 0, 0, 12)


def test_record_checks_refuse_what_cannot_be_reconstructed():
    with pytest.raises(ValueError, match="FIFO"):
        SeriesIndex(_rl([(1, 100, 200), (1, 50, 300)]))
    with pytest.raises(ValueError, match="처리 순"):
        SeriesIndex(_rl([(1, 0, 300), (1, 10, 200)]))
    with pytest.raises(ValueError, match="성공 → 폐기 → 미완료"):
        SeriesIndex(_rl([(1, 0, -1), (1, 10, 200)]))
    dropped = SeriesIndex(_rl([(1, 0, 100), (1, 10, -2)]))
    assert dropped.has_drops == [1]
    with pytest.raises(ValueError, match="폐기"):
        dropped.window(0, 200_000)
    assert dropped.window(0, 200_000, queue_age=False)["vo_success"] == 1
    with pytest.raises(ValueError, match="칸 경계"):
        SeriesIndex(_rl([])).window(50_000, 200_000)
    with pytest.raises(ValueError, match="S3 조성"):
        SeriesIndex(_rl([], composition="vo16_be0"))


def test_layouts_of_static_and_transition_records_and_decision_times():
    assert record_layout(dict(episode_us=18_000_000, composition="vo12_be0")) == ((12, 0, 18_000_000),)
    phases = [dict(label="p1-vo12-be12", start_us=1_000_000, end_us=6_000_000, kpi_sta_ids=list(range(1, 13))),
              dict(label="p2-vo12-be0", start_us=6_000_000, end_us=12_000_000, kpi_sta_ids=list(range(1, 13))),
              dict(label="p3-vo12-be12", start_us=12_000_000, end_us=18_000_000, kpi_sta_ids=list(range(1, 13)))]
    layout = record_layout(dict(kind="transition", scenario="S3b", episode_us=18_000_000, phases=phases))
    assert layout == ((12, 12, 6_000_000), (12, 0, 6_000_000), (12, 12, 6_000_000))
    with pytest.raises(ValueError, match="활성 VO"):
        record_layout(dict(kind="transition", scenario="S3a", episode_us=18_000_000, phases=phases))
    index = SeriesIndex(_rl([], episode_us=18_000_000, kind="transition", scenario="S3b", phases=phases))
    assert index.window(5_500_000, 6_500_000)["num_active_sta"] == 24   # 경계에 걸친 창 = 두 구간 활성의 합집합
    assert index.window(6_500_000, 7_500_000)["num_active_sta"] == 12
    times = decision_times(18_000_000)
    assert times[0] == 1_000_000 and times[-1] == 18_000_000 and len(times) == 35
    with pytest.raises(ValueError):
        decision_times(18_000_000, 300_000, 1_000_000)


def test_reward_v2_of_a_window_uses_the_env_formula():
    w = dict(mean_latency_us=8_000.0, worst_vo_p95_us=24_000.0, collision_rate=0.25)
    assert reward_v2_of(w) == -(8_000 / 16_000 + 24_000 / 16_000 + 0.25)
    assert reward_v2_of(dict(w, worst_vo_p95_us=float("nan"))) == -(0.5 + 1.0 + 0.25)


def test_rounding_rule_reproduces_the_derivation_steps():
    assert mc.sig2(2450.1628) == 2500 and mc.sig2(7644.77) == 7600 and mc.sig2(10971.26) == 11000
    assert mc.sig2(0.33461) == 0.33 and mc.sig2(1.11302) == 1.1 and mc.sig2(-3.672) == -3.7 and mc.sig2(0) == 0
    with pytest.raises(ValueError, match="엄격히"):
        mc._strict((4.0, 12.0, 12.0))


# ======================================================================
# 2. 실제 실행 — 온라인 env 대 재구성
# ======================================================================
EXACT = ("mean_latency_us", "vo_success", "worst_vo_p95_us", "collision_rate", "num_active_sta", "num_active_pedca",
         "num_active_be_sta", "worst_vo_p95_missing", "worst_vo_p95_imputed", "worst_vo_p95_fallback", "vo_population",
         "vo_samples_by_sta", "vo_queued_by_sta", "vo_queue_age_by_sta", "vo_residual_samples", "reward_v2",
         "b_in_bounds")


def _assert_exact(result, expected_windows):
    coords = result["coordinates"]
    assert set(EXACT) <= set(coords)
    for key in EXACT:
        assert coords[key] == dict(compared=coords[key]["compared"], mismatched=0), key
    assert coords["mean_latency_us"]["compared"] == expected_windows
    assert result["ds_cts_max_abs"] <= 2


def test_reconstruction_equals_the_online_env_at_decision_38_timing():
    """정적 VO4·BE12, 메뉴 항목 M2-be5(BE AIFSN 5 — STA·AP), 2 s: 관측 T = 1.0·1.5·2.0 s의 1 s 창 셋."""
    result = mc.prove_one(mc.prove_layout(("vo4_be12",), 2_000_000), 8, 1, episode_us=2_000_000)
    _assert_exact(result, 3)


def test_reconstruction_equals_the_online_env_across_gate_switches():
    """VO12·BE0 → VO4·BE12(축소 시각: 결정 100 ms·창 200 ms): VO 5–12의 게이트가 꺼지고 BE 13–24가 켜진다 — 경계 창의
    모집단은 합집합, 꺼진 STA의 남은 큐 표본은 잔여, 큐 길이·대기 시간은 STA마다."""
    layout = ((12, 0, 500_000), (4, 12, 300_000))
    result = mc.prove_one(layout, 3, 2, episode_us=800_000, decision_us=100_000, obs_window_us=200_000)
    _assert_exact(result, 7)


# ======================================================================
# 3. capture_series = 실제 러너의 부가 파일
# ======================================================================
def test_capture_series_matches_the_cwds_screen_runner_rl_series():
    from experiments import cwds_screen as cs
    from experiments.burst_spread_measure import instrument_events
    from pedca_sim.agent.menu import MENU_V2_BE
    from pedca_sim.harness import PolicySpec, run_episode

    item = 1  # M2 = a2_cw3-7_ds2_p4_q1 (BE 3)
    task = dict(composition="vo4_be12", seed=3, episode_us=1_000_000, warmup_us=500_000, size=16000,
                arrival="spread", be_mode="random", mode="param", item=MENU_V2_BE.label_of(item),
                condition="16000B-vo4_be12-spread", task_id=None, task_key=None)
    result, rl, _ = cs.measure(task)
    spec = mc.proof_scenario(((4, 12, 1_000_000),), episode_us=1_000_000, decision_us=500_000, obs_window_us=500_000)
    captured = {}
    with instrument_events(True) as events:
        ep = run_episode(spec, PolicySpec("m2", functools.partial(mc.FixedMenuPolicy, item), enforce_standard_actions=True),
                         3, inspect=lambda env, _p: captured.update(env=env))
    assert ep.fingerprint == result["fingerprint"]      # 같은 궤적(메뉴 BE 3 항목 = 선별의 ParamAction(pedca))
    mine = mc.capture_series(captured["env"], 1_000_000, events)
    assert mine["fragments"] == rl["fragments"]
    for key, values in mine["bins"].items():
        assert values == rl["bins"][key], key


# ======================================================================
# 4. 원천 데이터로 상수 다시 도출 (git 밖 — 없으면 건너뛴다)
# ======================================================================
@pytest.mark.skipif(not (mc.SOURCE_DIR_13US / "plan.json").exists(), reason="13 µs 원천 rl_series(git 밖)가 없다")
def test_v3_constants_rederive_from_the_13us_source_records():
    """13 µs 시기의 원천(메뉴 v2 S3 상한 210개) → 13 µs 상수(`menu_rl.*_13US`). 2026-11-24 재도출 뒤에도 그 값이 재현된다."""
    rows = mc.source_windows(mc.SOURCE_DIR_13US)
    derived = mc.derive(rows)
    assert derived["records"] == 210 and derived["windows"] == 210 * 35
    assert set(derived["groups"]) == {"S3a", "S3b", "vo4_be12", "vo12_be12", "vo12_be0"}
    assert {r["seed"] for r in rows} == {1, 2, 3} and not {r["seed"] for r in rows} & mc.FORBIDDEN_SEEDS
    assert mc.check_against_code(derived, "13us") == []
    assert mc.check_against_code(derived) != []               # 지금의 기본 상수(표준 타이밍)와는 다르다
    lo, hi = derived["reward"]["reward_v3_median_bounds"]
    assert lo < hi <= derived["reward"]["reward_v2_median"]   # b ≥ 0 이라 보상 v3 중앙값 ≤ 보상 v2 중앙값


@pytest.mark.skipif(not (mc.SOURCE_DIR / "plan.json").exists(), reason="표준 타이밍 원천 rl_series(git 밖, 본실행 5-1)가 없다")
def test_v3_constants_rederive_from_the_standard_timing_source_records():
    """결정 133 ①: 표준 타이밍 5-1(메뉴 v3, 항목 집합 `menu_v3_be`) 선택 기록 180개 → 지금의 기본 상수."""
    rows = mc.source_windows()
    derived = mc.derive(rows)
    assert derived["records"] == 180 and derived["windows"] == 180 * 35 == 6_300
    assert derived["groups"] == {g: 1_260 for g in ("S3a", "S3b", "vo12_be0", "vo12_be12", "vo4_be12")}
    assert {r["seed"] for r in rows} == {1, 2, 3} and not {r["seed"] for r in rows} & mc.FORBIDDEN_SEEDS
    assert mc.check_against_code(derived) == []


def _derivation_6_0() -> Path:
    return mc.source_dir(Path("experiments") / "results" / "std16" / "6-0_v3_constants_20261123") / "derivation.json"


@pytest.mark.skipif(not _derivation_6_0().exists(), reason="6-0 도출 출력(git 밖)이 없다")
def test_code_constants_are_the_6_0_derivation_output():
    """본실행 기계에서 커밋 2fb9ec8로 낸 6-0 `derivation.json`의 `derived` 값 = 코드 상수(원천 없이도 대조된다)."""
    import json

    out = json.loads(_derivation_6_0().read_text(encoding="utf-8"))
    derived = out["derived"]
    assert derived["records"] == 180 and derived["windows"] == 6_300
    assert derived["imputed_windows"] == 0 and derived["fallback_windows"] == 0
    assert mc.check_against_code(derived) == []
    assert mc.check_against_code(derived, "13us") != []
