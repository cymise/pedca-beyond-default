"""RL 재학습 작업 묶음 2 D — 오프라인 사전학습 데이터셋(정확한 부분만) (결정 43 ①②, DESIGN-agent-policy §7.14 D).

1. 적용 일정 — 정적·고정 항목·구간 오라클(P2)·P0/AGILE 거부.
2. 실제 전이만 — 한 기록 안의 연속한 결정 시각 쌍, s′(t) = s(t+1), 행동 = 그 시각에 걸린 항목, 보상 = s′ 창의 보상 v2. 보상 v3은 거부.
3. 원천 데이터가 있으면(git 밖): 210 기록 → 7,140 전이, 일정 = 실행 기록의 적용 시각, P2 기록은 평가 seed뿐.
"""

from __future__ import annotations

import pytest

from pedca_sim.agent.menu import MENU_V2_BE
from pedca_sim.agent.rl_series import SeriesIndex, label_at, offline_transitions, record_schedule, reward_v2_of


def _rl(episode_us=3_000_000, **extra):
    n = episode_us // 100_000
    bins = {k: [0] * n for k in ("channel_transmissions", "channel_collision_events", "ds_cts_received_events",
                                  "ds_cts_events", "be_txops_sta", "be_txops_ap")}
    bins["channel_transmissions"] = [10] * n
    bins["channel_collision_events"] = [i % 3 for i in range(n)]
    bins["be_txops_sta"][15] = 1
    sta, enq, succ = [], [], []
    for sid in (1, 2, 3, 4):
        for k in range(0, episode_us - 200_000, 50_000):
            sta.append(sid)
            enq.append(k + sid)
            succ.append(k + sid + 20_000 + 1_000 * sid)
    return dict(episode_us=episode_us, warmup_us=1_000_000, bin_us=100_000, composition="vo4_be12", bins=bins,
                fragments=dict(sta_id=sta, enqueue_us=enq, success_us=succ), **extra)


def test_schedules_of_static_fixed_and_interval_oracle_records():
    m4, m1b5 = MENU_V2_BE.label_of(3), MENU_V2_BE.label_of(7)
    assert record_schedule(dict(kind="static", item=m1b5), dict(episode_us=18_000_000, warmup_us=1_000_000)) == [
        (1_000_000, m1b5)]
    rl = dict(episode_us=18_000_000, schedule=[m4, m1b5, m4])
    fixed = dict(kind="transition", policy="fixed", window_us=1_000_000)
    assert record_schedule(fixed, dict(rl, schedule=[m1b5] * 3)) == [(1_000_000, m1b5)]
    p2 = record_schedule(dict(fixed, policy="P2"), rl)
    assert p2 == [(1_000_000, m4), (6_000_000, m1b5), (12_000_000, m4)]
    assert [label_at(p2, t) for t in (1_000_000, 5_500_000, 6_000_000, 11_500_000, 12_000_000)] == [m4, m4, m1b5, m1b5, m4]
    with pytest.raises(ValueError, match="메뉴 항목이 아니다"):
        record_schedule(dict(fixed, policy="AGILE-LOW"), dict(rl, schedule=None))
    with pytest.raises(ValueError, match="아직"):
        label_at(p2, 500_000)


def test_offline_transitions_are_real_consecutive_pairs_inside_one_record():
    index = SeriesIndex(_rl())
    m6 = MENU_V2_BE.label_of(4)
    ts = offline_transitions(index, [(1_000_000, m6)], MENU_V2_BE)
    assert [t["t_us"] for t in ts] == [1_000_000, 1_500_000, 2_000_000, 2_500_000]   # 마지막 결정 = 끝 − 0.5 s
    assert {t["action"] for t in ts} == {4} and {t["label"] for t in ts} == {m6}
    for t, nxt in zip(ts, ts[1:]):
        assert t["next_features"] == nxt["features"]                                  # s′(t) = s(t+1) — 같은 기록 안
    for t in ts:
        w = index.window(t["t_us"] + 500_000 - 1_000_000, t["t_us"] + 500_000)
        assert t["reward"] == reward_v2_of(w) and (t["b_lower"], t["b_upper"]) == (w["b_lower"], w["b_upper"])
    assert ts[0]["features"].num_active_sta == 16 and ts[0]["features"].ds_cts_received_events == 0
    with pytest.raises(ValueError, match="재구성할 수 없다"):
        offline_transitions(index, [(1_000_000, m6)], MENU_V2_BE, reward="v3")


@pytest.fixture(scope="module")
def offline_module():
    from experiments import menu_rl_offline as mo

    if not (mo.SOURCE_DIR / "plan.json").exists():
        pytest.skip("원천 rl_series(git 밖)가 없다")
    return mo


def test_offline_dataset_from_the_source_records(offline_module):
    rows, summary = offline_module.build()
    assert summary["records"] == 210 and summary["transitions"] == 210 * 34 and summary["per_record"] == [34]
    assert set(summary["actions"]) == set(MENU_V2_BE.names) and summary["action_switches_within_records"] == 0
    assert summary["switching_records"]["usable"] == [] and set(summary["switching_records"]["seeds"]) <= set(range(19, 24))
    assert 0 < summary["b_determined"] < summary["transitions"]
    assert {r["seed"] for r in rows} == {1, 2, 3}
