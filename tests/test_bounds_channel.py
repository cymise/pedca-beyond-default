"""청킹 불변성과 **경계 채널** — 행동 공간 확장 AS-3.

AS-2가 "AP가 범위를 고지하고 STA가 그 안에서 고른다"였다면, AS-3은 그 **범위
자체를 AP의 액션으로** 만든다. 그러면 `ActionBounds` 독스트링의 통일 관찰이
실험 가능한 형태가 된다: 한 필드의 허용 집합 폭이 곧 제어 전략의 축이라

    미기재 = 자율   중간 집합 = 하이브리드   싱글턴 {v} = 사실상 중앙 강제
    빈 집합 ∅ = 동결 (강제와 다르다 — 아무 값도 고를 수 없다)

가 전부 같은 액션 공간의 점이 된다. AP의 DQN/LM 정책이 값이 아니라 경계를 내면
중앙·하이브리드·자율이 **같은 컨트롤러의 파라미터**가 된다.

여기서 고정하는 성질은 넷이다.

1. **청킹 불변**: `run_until(b)` 한 번 = `run_until(a)` + `run_until(b)` 두 번.
   경계를 윈도우마다 갈아끼우는 실험은 곧 시뮬레이터를 잘게 끊어 도는 실험이라,
   "몇 조각으로 쪼갰는가"가 결과에 섞이면 AS-3의 모든 측정이 오염된다.
2. **원자성**: 경계 교체도 all-or-nothing에 포함된다. 거절된 step이 경계만 바꿔
   놓으면 다음 step의 판정 기준이 조용히 옮겨간다.
3. **표준 부분집합**: 고지 자체가 표준 밖 재량을 주지 않는가
   (`ActionBounds.is_within_standard`).
4. **필터-비-상태**: 싱글턴 고지는 STA 값을 끌어오지 **않는다.** 중앙 강제는
   "협조적 STA가 매 윈도우 그 필드를 실어 보낸다"는 실험 규약과 짝일 때만
   성립한다 — 코드가 아니라 규약이라는 점이 이 파일에서 고정된다.
"""

from __future__ import annotations

import pytest

from pedca_sim import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    SimConfig,
    Simulator,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.agent import (
    STANDARD_BOUNDS,
    Action,
    ActionBounds,
    ParamAction,
    PedcaEnv,
)

WINDOW = 100_000


# ======================================================================
# 헬퍼
# ======================================================================
def _single_cfg(sim_time: int = 300_000, seed: int = 5, **kw) -> SimConfig:
    """축약형 단일 BSS. edca/pedca 객체를 SimConfig와 공유하는 형태다."""
    kw.setdefault("num_sta", 10)
    kw.setdefault("num_vo", 4)
    kw.setdefault("num_pedca", 2)
    return SimConfig(sim_time=sim_time, seed=seed, strict_standard=False, **kw)


def _pedca_highload_cfg(sim_time: int = 300_000, seed: int = 5) -> SimConfig:
    """P-EDCA가 자주 트리거되는 고부하 설정 (논문 재현 모드).

    **청킹 수정 전에 실제로 갈라졌던 설정이다.** DS-CTS와 short contention이
    끊임없이 겹쳐서 STA 처리 순서가 결과를 바꾸므로, 셔플 수열이 어긋나면
    지문이 곧바로 달라진다. 가벼운 설정은 순서에 둔감해서 갈라지지 않았다 —
    그래서 이 설정이 없으면 이 테스트는 아무것도 검증하지 못한다.
    """
    return SimConfig(
        sim_time=sim_time, num_sta=8, num_vo=8, num_pedca=3, seed=seed,
        strict_standard=False, pedca=paper_compat_pedca(),
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
    )


def _two_bss_cfg(sim_time: int = 300_000, seed: int = 5) -> SimConfig:
    """BSS 2개 명시형. 두 BssConfig가 같은 설정 객체를 든다."""
    edca, pedca = EdcaConfig(), PedcaConfig()
    return SimConfig(
        sim_time=sim_time, seed=seed, strict_standard=False,
        bss=[
            BssConfig(num_sta=6, num_vo=6, num_pedca=2, edca=edca, pedca=pedca),
            BssConfig(num_sta=6, num_vo=6, num_pedca=2, edca=edca, pedca=pedca),
        ],
    )


CHUNKING_CONFIGS = {
    "shorthand_single_bss": _single_cfg,
    "pedca_highload": _pedca_highload_cfg,
    "two_bss": _two_bss_cfg,
}


def _fingerprint(sim: Simulator) -> dict:
    """시뮬레이터의 관측 가능한 상태 전부. 두 실행이 같은지 판정하는 데 쓴다."""
    return {
        "clock": sim.clock,
        "tx": sim.channel.transmission_count,
        "collisions": sim.channel.collision_events,
        "airtime": sim.channel.busy_airtime,
        "sta": [
            (
                s.id,
                [f.end_time - f.enqueue_time for f in s.edcafs["VO"].tx_success],
                len(s.edcafs["VO"].tx_dropped),
                s.edcafs["VO"].cw,
                s.edcafs["VO"].backoff,
                s.edcafs["VO"].aifsn,
                len(s.edcafs["VO"].queue),
                s.pedca.ds_transmitted,
                s.pedca.psrc,
                s.pedca.contending,
                s.edca_txops,
            )
            for s in sim.stations
        ],
    }


def _cwds(env: PedcaEnv) -> list[int]:
    return [s.pedca_params.cwds for s in env.sim.non_ap_stations]


# ======================================================================
# 1. 청킹 불변 (run_until)
# ======================================================================
@pytest.mark.parametrize("name", sorted(CHUNKING_CONFIGS))
def test_chunked_runs_match_a_single_run(name):
    """어디서 끊어 불러도 같은 실행이다.

    끊는 지점이 결과를 바꿨던 원인은 `run_until`이 STA 처리 순서 리스트를 **매
    호출마다 원래 순서로 다시 만들었기** 때문이다. 셔플은 '지금 순서'에 적용되는
    치환이라, 같은 난수열이라도 리스트가 리셋되면 결과 순서가 갈라진다.

    이것은 편의 문제가 아니라 에이전트 경로 전체의 전제다 — `PedcaEnv`는 윈도우
    단위로 `run_until`을 부르므로, 윈도우 개수를 바꾸면 그것만으로 궤적이 달라져서
    "윈도우 100 ms와 50 ms의 비교"가 정책 비교가 아니라 난수 비교가 된다.
    """
    make = CHUNKING_CONFIGS[name]

    whole = Simulator(make())
    whole.run_until(300_000)

    # 고르지 않은 조각으로 끊는다 (윈도우 경계와 무관하게 성립해야 한다)
    split = Simulator(make())
    for deadline in (1, 97_003, 97_004, 201_111, 299_999, 300_000):
        split.run_until(deadline)

    assert _fingerprint(split) == _fingerprint(whole)


def test_chunking_invariance_holds_through_the_env_window_loop():
    """env를 윈도우 단위로 도는 것과 순수 시뮬을 한 번에 도는 것이 같아야 한다."""
    env = PedcaEnv(_pedca_highload_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=5)
    for _ in range(2):
        env.step(Action.EDCA)

    whole = Simulator(_pedca_highload_cfg(sim_time=300_000, seed=5))
    whole.run_until(300_000)

    assert _fingerprint(env.sim) == _fingerprint(whole)


def test_a_past_deadline_is_a_no_op():
    """이미 지난 시각으로 부르면 아무 일도 없어야 한다 (조각 경계의 퇴화 사례)."""
    sim = Simulator(_pedca_highload_cfg())
    sim.run_until(120_000)
    before = _fingerprint(sim)
    sim.run_until(50_000)
    assert _fingerprint(sim) == before


# ======================================================================
# 2. 경계 교체 (⑤ 형태)
# ======================================================================
def test_bounds_can_be_replaced_by_an_ap_meta_action():
    """⑤로 갈아끼운 경계가 **그 다음 STA 액션부터** 판정 기준이 된다."""
    env = PedcaEnv(
        _single_cfg(sim_time=600_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(pedca={"cwds": frozenset({0})}),
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    # 옛 경계에서는 cwds=2가 재량 밖이다
    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})

    # AP가 재량을 넓힌다 (경계만 내는 step)
    _, _, _, info = env.step({"bounds": ActionBounds(pedca={"cwds": (0, 1, 2)})})
    assert info["params"]["bounds"]["pedca"]["cwds"] == "[0, 1, 2]"
    assert info["sta_action_bounds"]["pedca"]["cwds"] == "[0, 1, 2]"

    # 이제 통과한다
    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})
    assert env.sim.non_ap_stations[0].pedca_params.cwds == 2


def test_a_sta_action_in_the_same_step_is_judged_by_the_new_bounds():
    """같은 step에서 넓힌 재량은 그 step의 STA 액션에 **곧바로** 적용된다.

    옛 경계로 판정하면 "AP가 재량을 주고 STA가 그것을 쓴다"가 반드시 한 윈도우
    늦어져서, 하이브리드 모델의 정상 동작이 표현되지 않는다.
    """
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(pedca={"cwds": frozenset({0})}),
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    env.step({
        "bounds": ActionBounds(pedca={"cwds": (0, 1, 2)}),
        "sta": {sta_id: ParamAction(pedca={"cwds": 2})},
    })
    assert env.sim.non_ap_stations[0].pedca_params.cwds == 2


def test_bounds_replacement_is_whole_not_partial():
    """교체는 **전체**다 — 옛 고지의 다른 필드가 남아 있으면 안 된다.

    부분 갱신이면 "지금 고지가 무엇인가"를 알기 위해 과거 step을 전부 재생해야
    하고, 그러면 경계가 관측 가능한 액션이 되지 못한다.
    """
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(
            pedca={"cwds": frozenset({0}), "cwmin": frozenset({7})}
        ),
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    env.step({"bounds": ActionBounds(pedca={"cwds": (0, 1, 2)})})
    assert env.sta_action_bounds.pedca.keys() == {"cwds"}
    # 옛 고지에 있던 cwmin 제한은 사라졌다 (미기재 = 좁히지 않음)
    env.step({"sta": {sta_id: ParamAction(pedca={"cwmin": 3})}})
    assert env.sim.non_ap_stations[0].pedca_params.cwmin == 3


def test_bounds_can_be_cleared_to_full_autonomy():
    """`{"bounds": None}` = 경계 해제. '미기재'의 극단이라 표현할 수 있어야 한다."""
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(pedca={"cwds": frozenset({0})}),
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    _, _, _, info = env.step({"bounds": None})
    assert env.sta_action_bounds is None
    assert info["sta_action_bounds"] is None
    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})
    assert env.sim.non_ap_stations[0].pedca_params.cwds == 2


def test_the_setter_replaces_bounds_between_windows():
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    env.set_sta_action_bounds(ActionBounds(pedca={"cwds": frozenset({1})}))
    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})
    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 1})}})
    assert env.sim.non_ap_stations[0].pedca_params.cwds == 1


@pytest.mark.parametrize("bad", [ParamAction(), {"cwds": (0, 1)}, 3, "wide"])
def test_a_non_bounds_value_is_rejected(bad):
    """`ActionBounds`가 아닌 값이 조용히 통과하면 무경계 실험이 경계 실험으로 오인된다."""
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    with pytest.raises(ValueError, match="ActionBounds"):
        env.step({"bounds": bad})
    with pytest.raises(ValueError, match="ActionBounds"):
        env.set_sta_action_bounds(bad)


def test_info_carries_the_bounds_in_force_on_every_step():
    """경계가 AP 액션이 된 이상 매 step 관측 가능해야 한다 (range는 요약형으로)."""
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(edca={"txop_limit": {"VO": range(0, 3200, 32)}}),
    )
    env.reset(seed=9)
    # 경계를 건드리지 않는 step에도 실린다
    _, _, _, info = env.step(Action.EDCA)
    assert info["sta_action_bounds"]["edca"]["txop_limit"]["VO"] == "range(0, 3200, 32)"
    # 반면 "이 step이 고지한 경계"는 교체가 있을 때만 실린다
    assert "params" not in info

    env_none = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env_none.reset(seed=9)
    assert env_none.step(Action.EDCA).info["sta_action_bounds"] is None


# ======================================================================
# 3. 원자성 — 경계 교체도 all-or-nothing이다
# ======================================================================
def test_a_rejected_step_leaves_the_old_bounds_in_place():
    """새 경계를 위반하는 STA 액션이 같은 step에 있으면 **경계도** 바뀌지 않는다.

    바뀌어 버리면 거절된 step이 다음 step의 판정 기준을 조용히 옮겨 놓는다.
    """
    old = ActionBounds(pedca={"cwds": frozenset({0})})
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW, sta_action_bounds=old)
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({
            "bounds": ActionBounds(pedca={"cwds": (0, 1)}),
            "sta": {sta_id: ParamAction(pedca={"cwds": 2})},  # 새 경계로도 밖이다
        })

    assert env.sta_action_bounds is old
    assert _cwds(env) == [0] * len(env.sim.non_ap_stations)
    assert all(s.pedca_params is s.bss.pedca for s in env.sim.stations)


def test_a_rejected_step_applies_neither_bss_nor_sta_nor_bounds():
    """세 항목이 한 step에 있고 마지막(BSS)이 걸려도 앞의 둘이 남으면 안 된다."""
    old = ActionBounds(pedca={"cwds": (0, 1, 2)})
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW, sta_action_bounds=old)
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id
    aifsn_before = env.sim.bss[0].edca.aifsn["VO"]

    with pytest.raises(ValueError, match="bss_id"):
        env.step({
            "bounds": ActionBounds(pedca={"cwds": frozenset({2})}),
            "sta": {sta_id: ParamAction(pedca={"cwds": 2})},
            "bss": {99: ParamAction(edca={"aifsn": {"VO": 5}})},
        })

    assert env.sta_action_bounds is old
    assert _cwds(env) == [0] * len(env.sim.non_ap_stations)
    assert env.sim.bss[0].edca.aifsn["VO"] == aifsn_before


def test_an_invalid_new_bound_rejects_the_whole_step():
    """경계 자체가 걸리면(strict) 같은 step의 멀쩡한 STA 액션도 적용되지 않는다."""
    old = ActionBounds(pedca={"cwds": (0, 1, 2)}, allow_pedca_enabled=False)
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        enforce_standard_actions=True,
        sta_action_bounds=old,
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    with pytest.raises(ValueError, match="표준의 부분집합"):
        env.step({
            "bounds": ActionBounds(pedca={"cwds": (0, 1, 2, 3)}, allow_pedca_enabled=False),
            "sta": {sta_id: ParamAction(pedca={"cwds": 2})},
        })

    assert env.sta_action_bounds is old
    assert _cwds(env) == [0] * len(env.sim.non_ap_stations)


# ======================================================================
# 4. 표준 부분집합 (`ActionBounds.is_within_standard`)
# ======================================================================
def test_standard_bounds_is_a_standard_subset():
    assert STANDARD_BOUNDS.is_within_standard() == []


def test_an_unnarrowed_bounds_only_fails_on_membership():
    """`ActionBounds()`의 기본은 '좁히지 않는다'이고, 멤버십 재량만 표준 밖이다."""
    problems = ActionBounds().is_within_standard()
    assert len(problems) == 1 and "멤버십" in problems[0]
    assert ActionBounds(allow_pedca_enabled=False).is_within_standard() == []


@pytest.mark.parametrize(
    "bounds, needle",
    [
        (ActionBounds(pedca={"cwds": (0, 1, 2, 3)}, allow_pedca_enabled=False), "CWds"),
        (ActionBounds(pedca={"aifsn": frozenset({3})}, allow_pedca_enabled=False), "AIFSN"),
        (ActionBounds(pedca={"cwmin": (0, 1, 3, 15)}, allow_pedca_enabled=False), "CWmin"),
        (ActionBounds(pedca={"psrc_threshold": range(1, 6)}, allow_pedca_enabled=False), "PSRC"),
        (ActionBounds(pedca={"qsrc_threshold": (0,)}, allow_pedca_enabled=False), "QSRC"),
        (ActionBounds(edca={"aifsn": {"VO": range(1, 4)}}, allow_pedca_enabled=False), "AIFSN"),
        (ActionBounds(edca={"cwmin": {"VO": (2,)}}, allow_pedca_enabled=False), "CWmin"),
        (ActionBounds(edca={"txop_limit": {"VO": (2530,)}}, allow_pedca_enabled=False), "배수"),
        (ActionBounds(edca={"msdu_lifetime_us": {"VO": (1000,)}}, allow_pedca_enabled=False), "배수"),
        (ActionBounds(allow_pedca_enabled=True), "멤버십"),
    ],
)
def test_out_of_standard_bounds_are_reported(bounds, needle):
    problems = bounds.is_within_standard()
    assert problems and any(needle in p for p in problems), problems


@pytest.mark.parametrize(
    "bounds",
    [
        ActionBounds(pedca={"cwds": (0, 1, 2)}, allow_pedca_enabled=False),
        ActionBounds(pedca={"aifsn": range(0, 3)}, allow_pedca_enabled=False),
        ActionBounds(pedca={"cwmin": (0, 1, 3, 7)}, allow_pedca_enabled=False),
        ActionBounds(edca={"aifsn": {"VO": range(2, 16)}}, allow_pedca_enabled=False),
        ActionBounds(edca={"cwmin": {"VO": (3, 7, 15)}}, allow_pedca_enabled=False),
        ActionBounds(edca={"txop_limit": {"VO": range(0, 3200, 32)}}, allow_pedca_enabled=False),
        ActionBounds(
            edca={"msdu_lifetime_us": {"VO": range(1024, 20481, 1024)}},
            allow_pedca_enabled=False,
        ),
        # 빈 컨테이너 = 동결. 고를 값이 없으니 표준 밖 값도 없다 (공허하게 참).
        ActionBounds(pedca={"cwds": frozenset()}, allow_pedca_enabled=False),
    ],
)
def test_standard_subsets_pass(bounds):
    assert bounds.is_within_standard() == []


def test_a_wide_range_is_judged_without_being_enumerated():
    """넓은 고지가 와도 열거하지 않는다 — 요약 하나 만드는 데 수만 번을 돌면 안 된다.

    두 전략이 있고 필드마다 다르다.
      - 유효값이 작은 필드(aifsn/cw/cwds/psrc/qsrc): 열거하되 **첫 위반에서 멈춘다.**
        유효값을 다 지나면 그 다음 값은 반드시 위반이므로 반복 횟수가 유효값
        개수 + 1로 묶인다.
      - 유효값이 수만 개인 필드(txop_limit/msdu_lifetime_us): (시작값, step,
        마지막 값)만 보는 **구조 판정**.
    """
    # 2^31 짜리 고지도 즉시 판정된다 (첫 위반 = 2)
    wide = ActionBounds(pedca={"cwmin": range(0, 2**31)}, allow_pedca_enabled=False)
    problems = wide.is_within_standard()
    assert len(problems) == 1 and "CWmin=2" in problems[0]

    # 구조 판정: step 정렬이 깨지면 두 번째 원소부터 인코딩 불가다
    misaligned = ActionBounds(
        edca={"txop_limit": {"VO": range(0, 3200, 30)}}, allow_pedca_enabled=False
    )
    assert any("step=30" in p for p in misaligned.is_within_standard())

    # 구조 판정: 상한 초과
    too_high = ActionBounds(
        edca={"msdu_lifetime_us": {"VO": range(1024, 1024 * 502, 1024)}},
        allow_pedca_enabled=False,
    )
    assert any("상한" in p for p in too_high.is_within_standard())


def test_is_within_standard_does_not_duplicate_the_range_numbers():
    """판정이 `ParamAction.validate`와 같은 답을 내야 한다 (표준 판정 일원화).

    경계층에 범위 숫자를 다시 적으면 표준 판정이 두 곳에 생기고 언젠가 어긋난다.
    싱글턴 경계 하나하나가 그 값의 strict 판정과 같은지 전수 대조한다.
    """
    cases = (
        [("pedca", "cwds", v) for v in range(0, 5)]
        + [("pedca", "aifsn", v) for v in range(0, 5)]
        + [("pedca", "cwmin", v) for v in (0, 1, 2, 3, 7, 15)]
        + [("pedca", "psrc_threshold", v) for v in range(1, 6)]
        + [("pedca", "qsrc_threshold", v) for v in range(1, 5)]
        + [("edca", "aifsn", v) for v in range(2, 18)]
        + [("edca", "cwmax", v) for v in (3, 7, 8, 1023)]
    )
    for kind, key, value in cases:
        if kind == "pedca":
            bounds = ActionBounds(pedca={key: (value,)}, allow_pedca_enabled=False)
            action = ParamAction(pedca={key: value})
        else:
            bounds = ActionBounds(edca={key: {"VO": (value,)}}, allow_pedca_enabled=False)
            action = ParamAction(edca={key: {"VO": value}})
        try:
            action.validate(strict=True)
            strict_rejected = False
        except ValueError:
            strict_rejected = True
        assert bool(bounds.is_within_standard()) == strict_rejected, (kind, key, value)


def test_structurally_judged_fields_agree_with_strict_validation_too():
    """구조 판정 필드도 행동 판정과 **같은 답**을 내야 한다.

    위 전수 대조는 열거 판정 필드만 훑는다. 그런데 판정 로직이 실제로 **따로
    적혀 있는** 곳은 구조 판정 쪽(txop_limit, msdu_lifetime_us)이므로, 두 전략이
    어긋난다면 거기서 어긋난다 — 전수 대조가 비어 있는 자리가 곧 위험한 자리다.

    lifetime의 **0**이 그랬다. 행동 층은 0을 거부한다 (`ParamAction`: 0은 미적용이
    아니라 '전부 즉시 폐기'다). 구조 판정은 배수·상한·음수만 봐서 0을 통과시켰다.
    그러면 AP가 `range(0, 512001, 1024)` 처럼 **아무 STA도 고를 수 없는 값이 섞인**
    집합을 '표준의 부분집합'으로 고지하게 된다 — 싱글턴 {0} 고지는 아예
    "고를 값이 하나 있는데 그것을 고르면 거절"이라는 상태가 된다.
    """
    cases = (
        # (필드, 값) — 32 us 배수/16비트 상한(=65535*32)
        [("txop_limit", v) for v in (0, 32, 2528, 2530, 2_097_120, 2_097_152)]
        # 1 TU=1024 us 배수 / 500 TU 상한(=512000)
        + [("msdu_lifetime_us", v) for v in (0, 1000, 1024, 512_000, 513_024)]
    )
    for name, value in cases:
        bounds = ActionBounds(edca={name: {"VO": (value,)}}, allow_pedca_enabled=False)
        action = ParamAction(edca={name: {"VO": value}})
        try:
            action.validate(strict=True)
            strict_rejected = False
        except ValueError:
            strict_rejected = True
        assert bool(bounds.is_within_standard()) == strict_rejected, (name, value)

    # range 고지도 같다 — 0을 품으면 그 집합은 표준의 부분집합이 아니다
    with_zero = ActionBounds(
        edca={"msdu_lifetime_us": {"VO": range(0, 512_001, 1024)}},
        allow_pedca_enabled=False,
    )
    assert with_zero.is_within_standard()
    without_zero = ActionBounds(
        edca={"msdu_lifetime_us": {"VO": range(1024, 512_001, 1024)}},
        allow_pedca_enabled=False,
    )
    assert without_zero.is_within_standard() == []
    # txop_limit의 0은 반대로 **유효**하다 (하한이 필드마다 다르다)
    assert ActionBounds(
        edca={"txop_limit": {"VO": range(0, 3200, 32)}}, allow_pedca_enabled=False
    ).is_within_standard() == []


def test_unmentioned_fields_are_not_judged_by_is_within_standard():
    """미기재 = 자율. 그 필드의 표준 준수는 행동마다 도는 strict 검증이 맡는다.

    두 관문이 겹치지 않고 나뉘어 있다: 여기는 **고지가 준 재량**, 그쪽은
    **실제로 온 값**.
    """
    bounds = ActionBounds(pedca={"cwds": (0, 1, 2)}, allow_pedca_enabled=False)
    assert bounds.is_within_standard() == []  # aifsn 등은 미기재라 판정 대상이 아니다

    env = PedcaEnv(
        _single_cfg(sim_time=300_000),
        window_us=WINDOW,
        enforce_standard_actions=True,
    )
    env.reset(seed=9)
    env.step({"bounds": bounds})
    sta_id = env.sim.non_ap_stations[0].id
    # 미기재 필드라도 표준 밖 값은 strict 검증이 막는다
    with pytest.raises(ValueError, match="표준 인코딩"):
        env.step({"sta": {sta_id: ParamAction(pedca={"aifsn": 3})}})


@pytest.mark.parametrize(
    "bounds",
    [
        ActionBounds(pedca={"cwds": (0, 1, 2, 3)}, allow_pedca_enabled=False),
        ActionBounds(pedca={"aifsn": frozenset({3})}, allow_pedca_enabled=False),
        ActionBounds(pedca={"cwds": (0, 1, 2)}, allow_pedca_enabled=True),
    ],
)
def test_strict_env_refuses_an_out_of_standard_announcement(bounds):
    """strict 실행에서 AP가 표준 밖 재량을 고지하는 것은 AP가 표준 밖 값을 쓰는 것과 같다.

    검사가 걸리는 곳은 **채널**(⑤ / `set_sta_action_bounds`)이다. 생성자 초기
    경계는 일부러 이 강제를 받지 않는다 — 그쪽은 실험자의 세팅이고, 표준 밖 값을
    일부러 넣는 연구 경로를 적용 지점에서 막지 않는 것이 이 코드베이스의 기존
    원칙이다 (`PedcaEnv._checked_bounds` 독스트링 참조).
    """
    strict = PedcaEnv(
        _single_cfg(sim_time=300_000), window_us=WINDOW, enforce_standard_actions=True
    )
    strict.reset(seed=9)
    with pytest.raises(ValueError, match="표준의 부분집합"):
        strict.step({"bounds": bounds})
    with pytest.raises(ValueError, match="표준의 부분집합"):
        strict.set_sta_action_bounds(bounds)
    assert strict.sta_action_bounds is None  # 거절된 고지는 남지 않는다

    # 비-strict 실행에서는 같은 고지가 그대로 받아들여진다 (두 축은 독립이다)
    loose = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    loose.reset(seed=9)
    loose.step({"bounds": bounds})
    assert loose.sta_action_bounds is bounds


# ======================================================================
# 5. 싱글턴 = 사실상 중앙 강제 (단, 협조적 STA 정책이라는 규약과 짝이다)
# ======================================================================
def test_a_singleton_bound_plus_a_cooperative_policy_is_central_enforcement():
    """싱글턴 {2} 고지 + 매 윈도우 cwds를 실어 보내는 STA = 1 윈도우 안에 전 STA 수렴.

    이것이 "AP가 경계를 액션으로 내면 중앙 강제도 같은 컨트롤러의 한 점"이라는
    주장의 실물이다. 폭이 1이면 STA의 자율은 형식만 남는다.
    """
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)
    assert _cwds(env) == [0] * len(env.sim.non_ap_stations)

    sta_ids = [s.id for s in env.sim.non_ap_stations]
    env.step({
        "bounds": ActionBounds(pedca={"cwds": frozenset({2})}),
        # 협조적 STA 정책: 고지된 필드를 매 윈도우 자기 액션에 포함시킨다.
        # 싱글턴 아래에서 고를 수 있는 값은 하나뿐이므로 전원이 같은 값을 낸다.
        "sta": {sid: ParamAction(pedca={"cwds": 2}) for sid in sta_ids},
    })

    assert _cwds(env) == [2] * len(sta_ids)


def test_a_singleton_bound_alone_does_not_move_anything():
    """**경계는 상태 강제가 아니라 변경 필터다.** 고지만으로는 값이 움직이지 않는다.

    이 성질이 없으면 `ActionBounds`는 조용한 BSS 스코프 적용이 되고, "AP가
    강제했다"와 "STA가 고를 것이 없어 그 값을 냈다"가 실험 로그에서 구분되지
    않는다. 중앙 강제의 성립에는 협조적 STA 정책이라는 **실험 규약**이 필요하다 —
    코드가 아니다.
    """
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)

    # 고지만 하고 여러 윈도우를 돌려도 아무 값도 바뀌지 않는다
    env.step({"bounds": ActionBounds(pedca={"cwds": frozenset({2})})})
    for _ in range(2):
        env.step(Action.EDCA)
    assert _cwds(env) == [0] * len(env.sim.non_ap_stations)
    assert all(s.pedca_params is s.bss.pedca for s in env.sim.stations)


def test_a_sta_that_omits_the_field_is_not_forced_to_the_singleton():
    """cwds를 안 건드리는 액션은 cwds를 옮기지 않는다 (부분 갱신 의미론 그대로).

    비협조적 STA(또는 그 필드에 관심이 없는 STA)는 싱글턴 고지 아래에서도 옛 값을
    유지한다. 규약이 곧 강제라는 것을 여기서 못박는다.
    """
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)
    cooperative, aloof = [s.id for s in env.sim.non_ap_stations[:2]]

    env.step({
        "bounds": ActionBounds(pedca={"cwds": frozenset({2})}),
        "sta": {
            cooperative: ParamAction(pedca={"cwds": 2}),
            # 액션은 내지만 고지된 필드를 싣지 않는다
            aloof: ParamAction(pedca={"cwmin": 3}),
        },
    })

    by_id = {s.id: s for s in env.sim.non_ap_stations}
    assert by_id[cooperative].pedca_params.cwds == 2
    assert by_id[aloof].pedca_params.cwds == 0  # 강제되지 않았다
    assert by_id[aloof].pedca_params.cwmin == 3


# ======================================================================
# 6. 빈 집합 = 동결 (강제와 다르다)
# ======================================================================
def test_an_empty_bound_freezes_only_that_field():
    """∅ = '이 필드에는 재량이 없다'. 값이 v로 **가는** 것이 아니라 **못 움직인다.**"""
    env = PedcaEnv(
        _single_cfg(sim_time=400_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(pedca={"cwds": frozenset()}),
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    # 지금 값과 같은 값으로도 못 바꾼다 — 동결은 '변경 금지'다
    for value in (0, 1, 2):
        with pytest.raises(ValueError, match="고지된 허용 범위"):
            env.step({"sta": {sta_id: ParamAction(pedca={"cwds": value})}})

    # 다른 필드는 그대로 통과한다 (동결은 그 필드에만 걸린다)
    env.step({"sta": {sta_id: ParamAction(pedca={"cwmin": 3}, edca={"aifsn": {"VO": 4}})}})
    sta = env.sim.non_ap_stations[0]
    assert (sta.pedca_params.cwmin, sta.pedca_params.cwds) == (3, 0)
    assert sta.edca_params.aifsn["VO"] == 4


def test_freezing_differs_from_enforcing_in_the_log():
    """∅과 싱글턴은 같은 '재량 없음'이 아니다 — 도달 가능한 값 집합이 다르다."""
    frozen = ActionBounds(pedca={"cwds": frozenset()})
    forced = ActionBounds(pedca={"cwds": frozenset({2})})
    assert frozen.to_dict()["pedca"]["cwds"] == "[]"
    assert forced.to_dict()["pedca"]["cwds"] == "[2]"
    assert frozen.check(ParamAction(pedca={"cwds": 2}))
    assert forced.check(ParamAction(pedca={"cwds": 2})) == []


# ======================================================================
# 7. 에피소드 격리 — reset은 초기 경계로 되돌린다
# ======================================================================
def test_reset_restores_the_initial_bounds():
    """액션으로 바꾼 경계가 다음 에피소드로 새면 에피소드 번호가 숨은 상태가 된다."""
    initial = ActionBounds(pedca={"cwds": frozenset({0})})
    env = PedcaEnv(
        _single_cfg(sim_time=400_000), window_us=WINDOW, sta_action_bounds=initial
    )
    env.reset(seed=9)
    env.step({"bounds": ActionBounds(pedca={"cwds": (0, 1, 2)})})
    assert env.sta_action_bounds is not initial

    env.reset(seed=9)
    assert env.sta_action_bounds is initial
    sta_id = env.sim.non_ap_stations[0].id
    with pytest.raises(ValueError, match="고지된 허용 범위"):
        env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})


def test_reset_restores_the_absence_of_bounds_too():
    """경계 없이 시작한 env는 ⑤로 경계를 받았어도 reset 후 다시 무경계다."""
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)
    env.step({"bounds": ActionBounds(pedca={"cwds": frozenset({1})})})
    assert env.sta_action_bounds is not None

    env.reset(seed=9)
    assert env.sta_action_bounds is None
    sta_id = env.sim.non_ap_stations[0].id
    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2})}})  # 자율이다
    assert env.sim.non_ap_stations[0].pedca_params.cwds == 2


def test_bounds_actions_do_not_change_the_trajectory():
    """경계 교체는 **판정 기준**만 바꾼다 — 시뮬레이터를 흔들면 안 된다.

    흔들면 "경계를 넓혔더니 좋아졌다"가 경계의 효과인지 난수의 효과인지 갈리지
    않는다.
    """
    plain = PedcaEnv(_pedca_highload_cfg(sim_time=400_000), window_us=WINDOW)
    plain.reset(seed=5)
    for _ in range(3):
        plain.step(Action.EDCA)

    announced = PedcaEnv(_pedca_highload_cfg(sim_time=400_000), window_us=WINDOW)
    announced.reset(seed=5)
    announced.step({"bounds": ActionBounds(pedca={"cwds": (0, 1, 2)})})
    announced.step({"bounds": None})
    announced.step({"bounds": STANDARD_BOUNDS})

    assert _fingerprint(announced.sim) == _fingerprint(plain.sim)
