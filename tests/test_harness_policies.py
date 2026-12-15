"""하네스 기준 정책 P0·P1·P2 (`pedca_sim.harness.policies`) — 단위 동작.

env 없이 `select`만 본다. 관측은 정책이 읽는 `time_us` 하나만 있으면 되므로 가벼운
대역(stub)을 쓴다. env 위에서의 적용 창은 tests/test_harness_runner.py가 결정 로그로 본다.

고정하는 성질:

  1. None = "이번 창은 바꾸지 않는다" (P0은 항상 None).
  2. P1은 첫 결정에 **한 번만** 행동을 낸다.
  3. P2는 창 경계 시각(`obs.time_us`)이 at_us 이상이 되는 첫 결정에 낸다. 같은 경계에
     여럿이 도래하면 예약 순서대로 겹친다(뒤가 이긴다).
  4. `last_rationale`은 select마다 갱신된다 (행동이 없으면 None).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pedca_sim.agent import ParamAction
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    ScheduledParamsPolicy,
    merge_param_actions,
)


def _obs(time_us: int):
    return SimpleNamespace(time_us=time_us)


def _boundaries(n: int, window_us: int = 100_000) -> list:
    """결정 시점의 관측들 — 첫 결정은 첫 창이 끝난 window_us다."""
    return [_obs(window_us * k) for k in range(1, n + 1)]


def test_default_policy_never_acts():
    policy = DefaultPolicy()
    assert [policy.select(o) for o in _boundaries(5)] == [None] * 5
    assert policy.last_rationale is None


def test_fixed_policy_acts_once_at_the_first_decision():
    action = ParamAction(pedca={"psrc_threshold": 4})
    policy = FixedParamsPolicy(action)
    out = []
    rationales = []
    for o in _boundaries(4):
        out.append(policy.select(o))
        rationales.append(policy.last_rationale)
    assert out == [action, None, None, None]
    assert rationales[0] and rationales[1:] == [None, None, None]


def test_fixed_policy_checks_its_action():
    with pytest.raises(TypeError):
        FixedParamsPolicy({"pedca": {"cwds": 2}})
    with pytest.raises(ValueError, match="조정 대상"):
        FixedParamsPolicy(ParamAction(pedca={"cwdz": 2}))
    # 표준 범위 밖 값은 **정책 생성 시점에는** 막지 않는다 — env가 거부로 기록한다.
    FixedParamsPolicy(ParamAction(pedca={"psrc_threshold": 9}))


def test_scheduled_policy_fires_at_the_first_boundary_at_or_after_at_us():
    a = ParamAction(pedca={"cwds": 1})
    b = ParamAction(pedca={"cwds": 2})
    policy = ScheduledParamsPolicy([(250_000, a), (400_000, b)])
    out = [policy.select(o) for o in _boundaries(6)]
    # 경계 100k 200k 300k(>=250k) 400k(>=400k) 500k 600k
    assert out == [None, None, a, b, None, None]


def test_scheduled_policy_merges_entries_due_at_the_same_boundary():
    policy = ScheduledParamsPolicy([
        (120_000, ParamAction(pedca={"cwds": 1, "psrc_threshold": 2})),
        (150_000, ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"BE": 5}})),
    ])
    assert policy.select(_obs(100_000)) is None
    merged = policy.select(_obs(200_000))
    assert merged == ParamAction(
        pedca={"cwds": 2, "psrc_threshold": 2}, edca={"aifsn": {"BE": 5}}
    )
    assert "120000" in policy.last_rationale and "150000" in policy.last_rationale
    assert policy.select(_obs(300_000)) is None and policy.last_rationale is None


def test_scheduled_policy_sorts_stably_by_time():
    first = ParamAction(pedca={"cwds": 1})
    second = ParamAction(pedca={"cwds": 2})
    late = ParamAction(pedca={"cwds": 0})
    policy = ScheduledParamsPolicy([(500_000, late), (100_000, first), (100_000, second)])
    assert [at for at, _ in policy.schedule] == [100_000, 100_000, 500_000]
    # 같은 시각 두 항목은 준 순서대로 겹친다 -> second가 이긴다
    assert policy.select(_obs(100_000)) == ParamAction(pedca={"cwds": 2})


def test_scheduled_policy_at_zero_still_waits_for_the_first_decision():
    """첫 창은 env가 기본값으로 돌린다 — at_us=0도 첫 결정(첫 창 경계)에 나간다."""
    action = ParamAction(pedca={"cwds": 2})
    policy = ScheduledParamsPolicy([(0, action)])
    assert policy.select(_obs(1_000_000)) == action


@pytest.mark.parametrize(
    "schedule,error",
    [
        ([], ValueError),
        ([(-1, ParamAction())], ValueError),
        ([(1.5, ParamAction())], ValueError),
        ([(True, ParamAction())], ValueError),
        ([(10, "cwds=2")], TypeError),
        ([10], TypeError),
        ([(10, ParamAction(), "extra")], TypeError),
    ],
)
def test_scheduled_policy_validates_its_schedule(schedule, error):
    with pytest.raises(error):
        ScheduledParamsPolicy(schedule)


def test_merge_param_actions_lets_later_fields_win():
    merged = merge_param_actions([
        ParamAction(pedca={"cwds": 1}, edca={"aifsn": {"VO": 2, "BE": 3}}),
        ParamAction(edca={"aifsn": {"BE": 7}, "cwmin": {"BE": 31}}, pedca_enabled=False),
        ParamAction(pedca={"qsrc_threshold": 3}),
    ])
    assert merged == ParamAction(
        pedca={"cwds": 1, "qsrc_threshold": 3},
        edca={"aifsn": {"VO": 2, "BE": 7}, "cwmin": {"BE": 31}},
        pedca_enabled=False,
    )
    assert merge_param_actions([]).is_empty()
