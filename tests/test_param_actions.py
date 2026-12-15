"""파라미터화된 행동(ParamAction)과 스코프 적용 검증 — 행동 공간 확장 AS-1.

세 모드 중 하나를 고르던 `Action` enum 대신, EDCA/P-EDCA 파라미터 자체를 행동으로
쓴다. 검증의 축은 넷이다.

1. **기존 동작 보존**: `Action` enum 경로는 env를 쓰지 않는 순수 시뮬 경로와
   완전히 같은 지문을 남겨야 한다 (AGILE-Q 재현 결과의 기준선).
2. **스코프**: BSS 하나만 지정했으면 다른 BSS는 설정도 동작도 그대로여야 한다.
   설정 객체가 공유될 수 있으므로(config.py `resolve_bss`) copy-on-write가 필수다.
3. **캐시 일관성**: Edcaf가 복사해 들고 있는 파라미터는 다시 밀어 넣어야 하고,
   그러면서도 진행 중인 백오프는 건드리면 안 된다.
4. **표준 범위**: §9.4.2.360.3 / §9.4.2.28 인코딩 가능성은 strict일 때만 강제한다.
"""

from __future__ import annotations

import math

import pytest

from pedca_sim import (
    AgileMode,
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    SimConfig,
    Simulator,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.agent import Action, ParamAction, PedcaEnv, RewardWeights

WINDOW = 100_000


# ======================================================================
# 헬퍼
# ======================================================================
def _single_cfg(sim_time: int = 500_000, seed: int = 5, **kw) -> SimConfig:
    """축약형 단일 BSS. edca/pedca 객체를 SimConfig와 **공유**하는 형태다."""
    kw.setdefault("num_sta", 10)
    kw.setdefault("num_vo", 4)
    kw.setdefault("num_pedca", 2)
    return SimConfig(
        sim_time=sim_time, seed=seed, strict_standard=False, **kw
    )


def _overload_cfg(sim_time: int = 400_000, seed: int = 5, **kw) -> SimConfig:
    """AC_VO 도착 간격을 300~400 us로 줄인 과부하 (docs/DESIGN-traffic.md §4b(1)).

    큐가 밀려야 CW가 커지고 lifetime 폐기도 일어난다 — 그 두 성질을 보는 테스트가
    쓰는 공통 설정이다. tests/test_lifetime.py::_overload 와 같은 값이다.
    """
    kw.setdefault("num_sta", 8)
    kw.setdefault("num_vo", 8)
    kw.setdefault("num_pedca", 2)
    kw.setdefault("traffic", TrafficConfig(vo_arrival_min=300, vo_arrival_max=400))
    return _single_cfg(sim_time=sim_time, seed=seed, **kw)


def _two_bss_cfg(shared: bool = False, sim_time: int = 300_000, seed: int = 5) -> SimConfig:
    """BSS 2개 명시형.

    `shared=True`면 두 BssConfig가 **같은** EdcaConfig/PedcaConfig 객체를 든다.
    실험 스크립트에서 흔한 형태이고, copy-on-write가 없으면 여기서 스코프가 샌다.
    """
    if shared:
        edca, pedca = EdcaConfig(), PedcaConfig()
        bss = [
            BssConfig(num_sta=6, num_vo=3, num_pedca=2, edca=edca, pedca=pedca),
            BssConfig(num_sta=6, num_vo=3, num_pedca=2, edca=edca, pedca=pedca),
        ]
    else:
        bss = [
            BssConfig(num_sta=6, num_vo=3, num_pedca=2),
            BssConfig(num_sta=6, num_vo=3, num_pedca=2),
        ]
    return SimConfig(sim_time=sim_time, seed=seed, strict_standard=False, bss=bss)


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
                len(s.edcafs["VO"].tx_lifetime_dropped),
                s.edcafs["VO"].cw,
                s.edcafs["VO"].backoff,
                s.edcafs["VO"].aifsn,
                s.pedca.ds_transmitted,
                s.pedca.psrc,
            )
            for s in sim.stations
        ],
    }


def _edcaf_view(sim: Simulator, bss_id: int, ac: str = "VO") -> list[tuple]:
    return [
        (s.id, s.edcafs[ac].aifsn, s.edcafs[ac].cwmin, s.edcafs[ac].cwmax,
         s.edcafs[ac].lifetime_us)
        for s in sim.stations
        if s.bss_id == bss_id
    ]


# ======================================================================
# 1. ParamAction 검증
# ======================================================================
def test_empty_action_is_a_no_op_shape():
    action = ParamAction()
    assert action.is_empty()
    assert action.to_dict() == {}
    assert action.validate(strict=True) == []


def test_partial_update_is_the_normal_case():
    """빈 항목은 '그대로 둔다'는 뜻이다 — 전 파라미터를 매번 지정할 필요가 없다."""
    action = ParamAction(pedca={"cwds": 2})
    assert not action.is_empty()
    assert action.validate(strict=True) == []
    assert action.to_dict() == {"pedca": {"cwds": 2}}


def test_action_copies_the_dicts_it_is_given():
    """호출자가 나중에 원본 dict를 바꿔도 행동은 변하지 않아야 한다."""
    source = {"cwds": 1}
    inner = {"VO": 4}
    action = ParamAction(pedca=source, edca={"aifsn": inner})
    source["cwds"] = 2
    inner["VO"] = 9
    assert action.pedca == {"cwds": 1}
    assert action.edca == {"aifsn": {"VO": 4}}


def test_action_is_frozen():
    action = ParamAction(pedca={"cwds": 1})
    with pytest.raises(Exception):
        action.pedca = {}


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize(
    "kwargs",
    [
        {"pedca": {"bogus": 1}},
        {"pedca": {"enabled": 1}},          # 조정 대상이 아닌 구조 스위치
        {"edca": {"bogus": {"VO": 1}}},
        {"edca": {"aifsn": {"PEDCA": 2}}},  # AC가 아님
        {"edca": {"short_retry_limit": {"VO": 3}}},
    ],
)
def test_unknown_keys_are_rejected_regardless_of_strict(kwargs, strict):
    """오타 난 키를 조용히 무시하면 에이전트가 없는 인과를 배운다."""
    with pytest.raises(ValueError):
        ParamAction(**kwargs).validate(strict=strict)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"pedca": {"cwds": 1.5}},
        {"pedca": {"cwds": True}},          # bool은 int의 부분형이지만 값으로는 오류
        {"pedca": {"cwds": "2"}},
        {"pedca": {"cwds": -1}},
        {"edca": {"aifsn": {"VO": None}}},
        {"edca": {"aifsn": {"VO": -2}}},
        {"edca": {"msdu_lifetime_us": {"VO": 0}}},  # 0은 미적용이 아니라 즉시 폐기
        {"edca": {"aifsn": 4}},                     # AC별 dict가 아님
    ],
)
def test_malformed_values_are_rejected_regardless_of_strict(kwargs):
    with pytest.raises(ValueError):
        ParamAction(**kwargs).validate(strict=False)


@pytest.mark.parametrize("bad", [[1, 2], "x", 3, ("cwds", 1)])
def test_a_non_mapping_container_is_reported_by_validate(bad):
    """생성자는 죽지 않고 `validate()`가 무엇이 잘못됐는지 말한다.

    그 약속이 안쪽 AC별 dict에만 걸려 있어서, 바깥 컨테이너가 dict가 아니면
    `__post_init__`이 AttributeError/TypeError로 먼저 터졌다 — 어느 인자가
    잘못됐는지 말해 주지 않는 실패다.
    """
    for action in (ParamAction(pedca=bad), ParamAction(edca=bad)):
        with pytest.raises(ValueError, match="dict 여야 한다"):
            action.validate(strict=False)


def test_strict_only_changes_the_standard_range_verdict():
    """cwds=3은 §9.4.2.360.3에서 reserved다. strict면 거부, 아니면 보고만 한다."""
    action = ParamAction(pedca={"cwds": 3})
    problems = action.validate(strict=False)
    assert problems and "CWds" in problems[0]
    with pytest.raises(ValueError, match="표준 인코딩"):
        action.validate(strict=True)


@pytest.mark.parametrize(
    "pedca,needle",
    [
        ({"aifsn": 3}, "AIFSN"),          # 3 이상 reserved
        ({"cwmin": 15}, "CWmin"),         # ECW<=3 이어야 하므로 {0,1,3,7}만
        ({"cwmax": 5}, "CWmax"),          # 2^ECW-1 형태가 아님
        ({"cwds": 3}, "CWds"),
        ({"psrc_threshold": 5}, "PSRC"),  # 1..4
        ({"qsrc_threshold": 4}, "QSRC"),  # 1..3
    ],
)
def test_pedca_range_check_reuses_pedca_config(pedca, needle):
    """P-EDCA 판정은 `PedcaConfig.validate` 한 곳에만 있어야 한다."""
    problems = ParamAction(pedca=pedca).validate(strict=False)
    assert any(needle in p for p in problems), problems


@pytest.mark.parametrize(
    "edca,needle",
    [
        ({"aifsn": {"VO": 1}}, "AIFSN"),               # non-AP STA는 2 이상
        ({"aifsn": {"VO": 16}}, "AIFSN"),              # 4비트 초과
        ({"cwmin": {"VO": 5}}, "CWmin"),               # 2^ECW-1 형태가 아님
        ({"cwmin": {"VO": 15}, "cwmax": {"VO": 7}}, "CWmin"),  # min > max
        ({"txop_limit": {"VO": 2090}}, "TXOP"),        # 32 us 배수가 아님
        ({"msdu_lifetime_us": {"VO": 20_000}}, "1 TU"),  # TU 배수가 아님
        ({"msdu_lifetime_us": {"VO": 10 ** 9}}, "500 TU"),
    ],
)
def test_edca_encoding_problems_are_reported(edca, needle):
    problems = ParamAction(edca=edca).validate(strict=False)
    assert any(needle in p for p in problems), problems
    with pytest.raises(ValueError):
        ParamAction(edca=edca).validate(strict=True)


def test_paper_defaults_are_encodable():
    """기본 설정을 그대로 되쓰는 행동은 strict에서도 통과해야 한다."""
    edca, pedca = EdcaConfig(), PedcaConfig()
    action = ParamAction(
        pedca={k: getattr(pedca, k) for k in ("aifsn", "cwmin", "cwmax", "cwds")},
        edca={
            "aifsn": dict(edca.aifsn),
            "cwmin": dict(edca.cwmin),
            "cwmax": dict(edca.cwmax),
            "txop_limit": dict(edca.txop_limit),
        },
    )
    assert action.validate(strict=True) == []


def test_pedca_partial_updates_are_judged_field_by_field():
    """P-EDCA 판정이 **기준 설정과 무관**한 것은 표준 그대로다.

    §9.4.2.360.3은 P-EDCA 필드마다 reserved 값을 규정할 뿐 필드 간 조건을 두지
    않는다 (§9.4.2.28의 ECWmin ≤ ECWmax 같은 쌍 제약이 없다). 그래서 CWmin=1,
    CWmax=0 조합도 인코딩 자체는 가능하고, 부분 갱신의 판정은 그 행동이 지정한
    필드만으로 닫힌다.

    따라서 **기준의 선재 위반은 이 행동의 잘못이 아니다.** 그렇게 세면 어떤
    이유로든 한 번 범위를 벗어난 STA가 그 필드를 건드리지도 않는 행동까지
    영구히 거부당한다 (경계층에서 복구 불능이 된다).
    """
    base = PedcaConfig(cwmin=1)
    assert ParamAction(pedca={"cwmax": 0}).validate(strict=False, base_pedca=base) == []

    low = PedcaConfig(aifsn=3)  # AGILE LOW — 이미 표준 밖인 기준
    assert ParamAction(pedca={"cwds": 1}).validate(strict=False, base_pedca=low) == []
    # 그 필드를 **직접** 건드리면 당연히 잡힌다
    problems = ParamAction(pedca={"aifsn": 3}).validate(strict=False, base_pedca=low)
    assert any("AIFSN" in p for p in problems)


def test_partial_edca_update_is_judged_against_the_current_config():
    """EDCA 부분 갱신도 **적용 결과**로 판정해야 한다 (P-EDCA와 같은 규칙).

    CWmin ≤ CWmax 는 §9.4.2.28의 유일한 **필드 간** 제약이다. 한쪽만 준 행동은
    지금 설정을 모르면 판정할 수 없는데, base 없이 보면 위반이 없으므로
    `enforce_standard_actions=True` 인 env가 CWmin > CWmax 인 결과를 만들어 낼 수
    있었다 — strict 스위치가 존재하는 이유(에이전트가 표준 밖으로 못 나가게 하는 것)를
    정면으로 무효화한다. 두 키를 **한 행동에** 넣으면 잡히는데 나눠 주면 통과하는
    비대칭이라 더 나쁘다.
    """
    base = EdcaConfig()  # AC_VO: CWmin=3, CWmax=7
    action = ParamAction(edca={"cwmin": {"VO": 1023}})
    # 기준이 없으면 판정할 수 없다 — 이 자체는 그대로 둔다.
    assert action.validate(strict=False) == []
    problems = action.validate(strict=False, base_edca=base)
    assert any("CWmin[VO]" in p and "CWmax[VO]" in p for p in problems), problems

    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW,
                   enforce_standard_actions=True)
    env.reset(seed=9)
    with pytest.raises(ValueError, match="표준 인코딩"):
        env.step(action)
    assert env.sim.bss[0].edca.cwmin["VO"] == 3


# ======================================================================
# 2. 스코프와 copy-on-write
# ======================================================================
def test_scope_limits_the_change_to_one_bss():
    sim = Simulator(_two_bss_cfg())
    sim.apply_params(ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 5}}), bss_id=1)

    assert sim.bss[1].pedca.cwds == 2
    assert sim.bss[1].edca.aifsn["VO"] == 5
    assert sim.bss[0].pedca.cwds == 0
    assert sim.bss[0].edca.aifsn["VO"] == 2
    # BSS 0의 STA들은 EDCAF 캐시까지 그대로여야 한다
    assert all(aifsn == 2 for _, aifsn, _, _, _ in _edcaf_view(sim, 0))
    assert all(aifsn == 5 for _, aifsn, _, _, _ in _edcaf_view(sim, 1))


def test_shared_config_objects_are_copied_on_write():
    """두 BSS가 같은 설정 객체를 들고 있어도 스코프 밖은 오염되지 않는다."""
    cfg = _two_bss_cfg(shared=True)
    sim = Simulator(cfg)
    assert sim.bss[0].pedca is sim.bss[1].pedca  # 전제: 실제로 공유 중이다
    assert sim.bss[0].edca is sim.bss[1].edca

    sim.apply_params(ParamAction(pedca={"cwds": 2}, edca={"cwmin": {"VO": 7}}), bss_id=1)

    assert sim.bss[0].pedca is not sim.bss[1].pedca
    assert sim.bss[0].edca is not sim.bss[1].edca
    assert sim.bss[0].pedca.cwds == 0 and sim.bss[1].pedca.cwds == 2
    assert sim.bss[0].edca.cwmin["VO"] == 3 and sim.bss[1].edca.cwmin["VO"] == 7


def test_copy_on_write_also_detaches_the_inner_dicts():
    """dataclasses.replace만으로는 dict 필드가 **같은 객체**로 넘어간다.

    이게 빠지면 사본을 만들고도 `edca.aifsn["VO"] = ...` 가 원본을 바꾼다.
    """
    sim = Simulator(_two_bss_cfg(shared=True))
    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 5}}), bss_id=1)
    for name in ("aifsn", "cwmin", "cwmax", "txop_limit", "msdu_lifetime_us"):
        assert getattr(sim.bss[0].edca, name) is not getattr(sim.bss[1].edca, name)


def test_shorthand_config_is_detached_from_sim_config():
    """축약형에서는 BSS가 SimConfig의 객체를 공유한다 — 거기서도 떼어낸다.

    `PedcaEnv.reset()`이 `replace(base_config)`로 얕은 사본을 만들기 때문에,
    떼어내지 않으면 이번 에피소드의 액션이 다음 에피소드의 출발점을 오염시킨다.
    """
    cfg = _single_cfg()
    sim = Simulator(cfg)
    assert sim.bss[0].pedca is cfg.pedca  # 전제: 축약형은 공유한다

    sim.apply_params(ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 5}}))

    assert sim.bss[0].pedca is not cfg.pedca
    assert sim.bss[0].pedca.cwds == 2 and cfg.pedca.cwds == 0
    assert sim.bss[0].edca.aifsn["VO"] == 5 and cfg.edca.aifsn["VO"] == 2


def test_episode_actions_do_not_leak_into_the_base_config():
    """같은 base config로 만든 두 에피소드가 같은 출발점에서 시작해야 한다."""
    cfg = _single_cfg(sim_time=300_000)
    env = PedcaEnv(cfg, window_us=WINDOW)
    env.reset(seed=3)
    env.step(ParamAction(pedca={"cwds": 2}, edca={"cwmin": {"VO": 7}}))
    assert cfg.pedca.cwds == 0
    assert cfg.edca.cwmin["VO"] == 3

    env.reset(seed=3)
    assert env.sim.bss[0].pedca.cwds == 0
    assert env.sim.bss[0].edca.cwmin["VO"] == 3


def test_episode_actions_do_not_leak_when_bss_are_given_explicitly():
    """BSS를 직접 준 설정에서도 에피소드가 격리되어야 한다.

    `reset()`의 `replace(base_config)`는 얕은 사본이라 **BssConfig 객체를 그대로**
    물려준다. `apply_params`의 copy-on-write는 설정 객체가 스코프 밖(다른 BSS나
    SimConfig)과 공유될 때만 도는데, 명시형에서 BSS마다 자기 EdcaConfig/PedcaConfig를
    들면 어느 쪽도 아니다 — 그래서 액션이 base config의 BssConfig를 **직접** 고치고
    다음 에피소드가 그 값에서 출발한다. 축약형만 SimConfig 공유 덕에 우연히 막혔다.

    enum 경로(`apply_agile_mode`)도 같은 BssConfig를 고치므로 함께 본다.
    """
    cfg = _two_bss_cfg(shared=False, sim_time=300_000)
    env = PedcaEnv(cfg, window_us=WINDOW)
    env.reset(seed=3)
    env.step(ParamAction(pedca={"cwds": 2}, edca={"cwmin": {"VO": 7}}))
    env.step(Action.HIGH)

    assert cfg.bss[0].pedca.cwds == 0
    assert cfg.bss[0].edca.cwmin["VO"] == 3
    assert cfg.bss[0].edca.aifsn["VO"] == 2
    assert cfg.bss[0].agile_mode is AgileMode.OFF

    env.reset(seed=3)
    assert env.sim.bss[0].pedca.cwds == 0
    assert env.sim.bss[0].edca.cwmin["VO"] == 3
    assert env.sim.bss[0].edca.aifsn["VO"] == 2


def test_out_of_scope_bss_keeps_its_parameters():
    """스코프 밖 BSS는 설정 객체도, STA가 캐시한 값도 그대로여야 한다.

    **동작 지문까지 같기를 요구하지는 않는다.** IDEAL PHY에서는 모든 STA가 서로를
    듣기 때문에(`Simulator._apply_sensing`) BSS 1의 AIFSN을 바꾸면 매체 점유가
    달라져 BSS 0의 궤적도 정당하게 달라진다. 여기서 막으려는 것은 '설정이 새는 것'
    이지 '전파가 닿는 것'이 아니다.
    """
    sim = Simulator(_two_bss_cfg(shared=True))
    sim.run_until(50_000)
    before = _edcaf_view(sim, 0)

    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 7}}), bss_id=1)

    assert _edcaf_view(sim, 0) == before
    assert all(aifsn == 7 for _, aifsn, _, _, _ in _edcaf_view(sim, 1))


def test_applying_the_current_values_changes_nothing():
    """지금 값을 그대로 다시 넣는 행동은 시뮬레이션을 흔들면 안 된다.

    적용 자체가 난수를 소비하거나 카운터를 초기화하면 여기서 드러난다.
    """
    baseline = Simulator(_two_bss_cfg(shared=True))
    baseline.run_until(150_000)

    identity = Simulator(_two_bss_cfg(shared=True))
    identity.run_until(50_000)
    current = identity.bss[1]
    identity.apply_params(
        ParamAction(
            pedca={"cwds": current.pedca.cwds, "aifsn": current.pedca.aifsn},
            edca={"aifsn": dict(current.edca.aifsn), "cwmin": dict(current.edca.cwmin)},
        ),
        bss_id=1,
    )
    identity.run_until(150_000)
    assert _fingerprint(identity) == _fingerprint(baseline)

    # 반면 진짜 변경은 궤적을 바꾼다 (아니면 위 등식이 아무것도 검증하지 않는다)
    changed = Simulator(_two_bss_cfg(shared=True))
    changed.run_until(50_000)
    changed.apply_params(ParamAction(edca={"aifsn": {"VO": 7}}), bss_id=1)
    changed.run_until(150_000)
    assert _fingerprint(changed) != _fingerprint(baseline)


def test_unknown_bss_id_is_rejected():
    sim = Simulator(_two_bss_cfg())
    with pytest.raises(ValueError, match="bss_id"):
        sim.apply_params(ParamAction(pedca={"cwds": 1}), bss_id=7)


def test_apply_params_validates_structure_even_when_called_directly():
    sim = Simulator(_single_cfg(sim_time=1))
    with pytest.raises(ValueError):
        sim.apply_params(ParamAction(pedca={"bogus": 1}))


# ======================================================================
# 3. 캐시 재주입
# ======================================================================
def test_cached_edca_params_reach_the_edcafs():
    """Edcaf는 aifsn/cwmin/cwmax/lifetime을 **복사**해 들고 있다 (edcaf.py)."""
    sim = Simulator(_single_cfg(sim_time=1))
    sim.apply_params(
        ParamAction(
            edca={
                "aifsn": {"VO": 4},
                "cwmin": {"VO": 7},
                "cwmax": {"VO": 15},
                "msdu_lifetime_us": {"VO": 40_960},
            }
        )
    )
    for _, aifsn, cwmin, cwmax, lifetime in _edcaf_view(sim, 0):
        assert (aifsn, cwmin, cwmax, lifetime) == (4, 7, 15, 40_960)


def test_txop_limit_needs_no_cache_push():
    """txop_limit은 STA가 `self.bss`로 매번 live로 읽는다 (sta.py::_txop_duration)."""
    sim = Simulator(_single_cfg(sim_time=1))
    sim.apply_params(ParamAction(edca={"txop_limit": {"BE": 3200}}))
    assert all(s.bss.edca.txop_limit["BE"] == 3200 for s in sim.stations)


def test_ongoing_backoff_is_not_disturbed():
    """진행 중인 백오프 카운터와 CW는 그대로다 (다음 추첨부터 반영).

    새 CWmax가 지금 CW보다 작아도 clamp하지 않는다 — 여기서 CW를 강제로 줄이면
    표준에 없는 '파라미터 변경에 의한 백오프 재추첨'이 생긴다.
    """
    sim = Simulator(_overload_cfg(sim_time=200_000))
    sim.run_until(120_000)
    before = [(s.id, s.edcafs["VO"].backoff, s.edcafs["VO"].cw) for s in sim.stations]
    assert any(cw > 3 for _, _, cw in before), "CW가 한 번도 커지지 않은 실행이다"

    sim.apply_params(ParamAction(edca={"cwmin": {"VO": 1}, "cwmax": {"VO": 1}}))

    after = [(s.id, s.edcafs["VO"].backoff, s.edcafs["VO"].cw) for s in sim.stations]
    assert after == before
    # 다음 double_cw/reset_cw 에서 자연히 새 범위로 수렴한다
    edcaf = sim.non_ap_stations[0].edcafs["VO"]
    edcaf.reset_cw()
    assert edcaf.cw == 1


def test_lifetime_can_be_enabled_mid_run():
    """`_lifetime_acs`는 __init__에서 굳혀 두는 캐시다 — 갱신하지 않으면 무시된다."""
    sim = Simulator(_overload_cfg(sim_time=300_000))
    sim.run_until(150_000)
    assert all(not s._lifetime_acs for s in sim.stations)
    assert sum(len(s.edcafs["VO"].tx_lifetime_dropped) for s in sim.stations) == 0

    sim.apply_params(ParamAction(edca={"msdu_lifetime_us": {"VO": 20_480}}))
    assert all(s._lifetime_acs == ("VO",) for s in sim.stations)

    sim.run_until(300_000)
    assert sum(len(s.edcafs["VO"].tx_lifetime_dropped) for s in sim.stations) > 0


# ======================================================================
# 4. short contention 중 적용
# ======================================================================
def _pedca_sim(sim_time: int = 300_000, seed: int = 5) -> Simulator:
    """P-EDCA가 자주 트리거되는 설정 (논문 재현 모드: QSRC 게이트 없음)."""
    return Simulator(
        SimConfig(
            sim_time=sim_time, num_sta=8, num_vo=8, num_pedca=3, seed=seed,
            strict_standard=False, pedca=paper_compat_pedca(),
            traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
        )
    )


def test_params_applied_during_short_contention_survive_the_exit():
    """§37.2.2 ¶2로 백업된 EDCA 값이 exit 때 **옛 값으로** 되살아나면 안 된다."""
    sim = _pedca_sim(sim_time=1)
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    vo = sta.edcafs["VO"]
    sta._enter_short_contention(0, 100)
    assert sta.pedca.saved_edca == (2, 3, 7)  # 진입 전 EDCA 값이 백업되어 있다
    pedca_params = (vo.aifsn, vo.cwmin, vo.cwmax)

    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 4}, "cwmin": {"VO": 7}}))

    # 진행 중인 short contention은 **진입할 때의 P-EDCA 파라미터로** 끝난다
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == pedca_params
    # 백업이 새 값으로 갱신되어 있어야 한다
    assert sta.pedca.saved_edca == (4, 7, 7)

    sta._exit_short_contention(200)
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == (4, 7, 7)


def test_non_contending_stations_take_the_new_values_immediately():
    sim = _pedca_sim(sim_time=1)
    contending = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    contending._enter_short_contention(0, 100)
    other = next(s for s in sim.non_ap_stations if s is not contending)

    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 4}}))

    assert other.edcafs["VO"].aifsn == 4
    assert other.pedca.saved_edca is None


def test_a_real_run_reaches_short_contention_and_keeps_the_new_params():
    """백서 상태가 아니라 **실제 실행 중**에도 같은 처리가 되는지 본다."""
    sim = _pedca_sim(sim_time=200_000)
    found = None
    for t in range(1, 200_000):
        sim.run_until(t)
        found = next((s for s in sim.non_ap_stations if s.pedca.contending), None)
        if found is not None:
            break
    assert found is not None, "이 설정에서 short contention이 한 번도 일어나지 않았다"

    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 4}, "cwmax": {"VO": 15}}))
    assert found.pedca.saved_edca[0] == 4
    assert found.pedca.saved_edca[2] == 15

    # 종료 뒤에는 새 값으로 경쟁한다
    for t in range(sim.clock + 1, sim.clock + 20_000):
        sim.run_until(t)
        if not found.pedca.contending:
            break
    assert not found.pedca.contending
    assert found.edcafs["VO"].aifsn == 4
    assert found.edcafs["VO"].cwmax == 15


# ======================================================================
# 5. env 하위호환 — enum 경로는 순수 시뮬 경로와 같아야 한다
# ======================================================================
def test_enum_action_path_matches_a_raw_simulator_run():
    """`Action` enum 경로가 env 없는 시뮬 경로와 **윈도우마다** 같은 상태여야 한다.

    기준값을 하드코딩하지 않고, 같은 seed의 순수 시뮬 실행을 그때그때 만들어
    비교한다 (AGILE-Q 재현 결과의 기준선이 이 등가성이다).
    """
    actions = [Action.HIGH, Action.EDCA, Action.LOW, Action.HIGH]
    weights = RewardWeights()

    env = PedcaEnv(_single_cfg(sim_time=600_000), window_us=WINDOW)
    env.reset(seed=9)
    env_states, env_obs = [_fingerprint(env.sim)], []
    for action in actions:
        result = env.step(action)
        env_states.append(_fingerprint(env.sim))
        env_obs.append(result)

    # --- env를 쓰지 않는 경로 ---
    cfg = _single_cfg(sim_time=600_000, seed=9)
    cfg.agile_mode = AgileMode.OFF
    cfg.apply_agile_mode()
    sim = Simulator(cfg)
    sim.run_until(WINDOW)
    raw_states = [_fingerprint(sim)]
    for i, action in enumerate(actions, start=2):
        sim.apply_agile_mode(action.to_agile_mode())
        sim.run_until(i * WINDOW)
        raw_states.append(_fingerprint(sim))

    assert env_states == raw_states

    # 관측도 그 상태에서 유도된 값이어야 한다 (윈도우 구간 VO 지연의 평균)
    for step_index, result in enumerate(env_obs):
        prev = raw_states[step_index]["sta"]
        curr = raw_states[step_index + 1]["sta"]
        window_lat = [
            lat
            for (_, before, *_), (_, after, *_) in zip(prev, curr)
            for lat in after[len(before):]
        ]
        expected = sum(window_lat) / len(window_lat) if window_lat else float("nan")
        assert result.observation.vo_success == len(window_lat)
        if window_lat:
            assert result.observation.mean_latency_us == pytest.approx(expected)
        assert result.reward == pytest.approx(weights.compute(result.observation))


def test_existing_info_fields_keep_their_meaning():
    env = PedcaEnv(_single_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=9)
    _, _, _, info = env.step(Action.HIGH)
    assert info["action"] == "high"
    assert info["aifsn"]["VO"] == 4 and info["aifsn"]["BE"] == 5
    assert info["pedca_aifsn"] == 2
    _, _, _, info = env.step(Action.LOW)
    assert info["aifsn"]["VO"] == 2 and info["aifsn"]["BE"] == 5
    assert info["pedca_aifsn"] == 3


def test_disallowed_enum_action_is_still_rejected():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW,
                   allowed_actions=(Action.EDCA,))
    env.reset(seed=9)
    with pytest.raises(ValueError, match="허용되지"):
        env.step(Action.HIGH)


# ======================================================================
# 6. env 신규 경로
# ======================================================================
def test_env_accepts_a_param_action():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    action = ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 4}})
    obs, reward, done, info = env.step(action)

    assert info["action"] == "param"
    assert info["params"] == {"pedca": {"cwds": 2}, "edca": {"aifsn": {"VO": 4}}}
    assert info["bss_params"][0]["pedca"]["cwds"] == 2
    assert info["aifsn"]["VO"] == 4
    assert isinstance(reward, float) and math.isfinite(reward)
    # enum 행동의 의미(마지막으로 고른 모드)는 파라미터 액션이 바꾸지 않는다
    assert obs.current_action is Action.EDCA


def test_env_accepts_per_bss_actions():
    env = PedcaEnv(_two_bss_cfg(shared=True, sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    _, _, _, info = env.step(
        {0: ParamAction(edca={"aifsn": {"VO": 4}}), 1: ParamAction(pedca={"cwds": 2})}
    )
    assert info["action"] == "param_per_bss"
    assert info["bss_params"][0]["aifsn"]["VO"] == 4
    assert info["bss_params"][1]["aifsn"]["VO"] == 2
    assert info["bss_params"][0]["pedca"]["cwds"] == 0
    assert info["bss_params"][1]["pedca"]["cwds"] == 2


@pytest.mark.parametrize(
    "action",
    [
        {"pedca": {"cwds": 1}},                 # ParamAction을 dict로 흉내낸 것
        {0: {"pedca": {"cwds": 1}}},            # 값이 ParamAction이 아님
        {"0": ParamAction(pedca={"cwds": 1})},  # 키가 int가 아님
    ],
)
def test_per_bss_action_shape_is_checked(action):
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    with pytest.raises(ValueError):
        env.step(action)


def test_per_bss_action_is_all_or_nothing():
    """하나라도 잘못됐으면 **아무것도 적용하지 않고** 거부한다."""
    env = PedcaEnv(_two_bss_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    with pytest.raises(ValueError):
        env.step({0: ParamAction(edca={"aifsn": {"VO": 4}}), 1: "high"})
    assert env.sim.bss[0].edca.aifsn["VO"] == 2


def test_an_unknown_bss_id_is_rejected_before_anything_is_applied():
    """존재하지 않는 bss_id가 섞여 있으면 **앞의 것도** 적용되면 안 된다.

    `_normalize_per_bss`는 키가 int인지만 보고 그 BSS가 실제로 있는지는 보지
    않았다(`_normalize_per_sta`는 처음부터 봤다). 그래서 검사 단계를 전부 통과한
    뒤 **적용 루프 안에서** `_target_bss`가 처음으로 거절했고, 그 시점에는 앞
    항목이 이미 반영되어 있었다 — 거절된 step이 시뮬레이터를 절반만 바꿔 놓는다.
    """
    env = PedcaEnv(_two_bss_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    before = env.sim.bss[0].edca.aifsn["VO"]
    with pytest.raises(ValueError, match="bss_id"):
        env.step({
            0: ParamAction(edca={"aifsn": {"VO": 7}}),
            99: ParamAction(pedca={"cwds": 1}),
        })
    assert env.sim.bss[0].edca.aifsn["VO"] == before


def test_enforce_standard_actions_makes_param_steps_strict():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW,
                   enforce_standard_actions=True)
    env.reset(seed=9)
    with pytest.raises(ValueError, match="표준 인코딩"):
        env.step(ParamAction(pedca={"cwds": 3}))
    # 같은 행동이 비-strict env에서는 통과한다 (연구용 표준 밖 실험 경로)
    loose = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    loose.reset(seed=9)
    loose.step(ParamAction(pedca={"cwds": 3}))
    assert loose.sim.bss[0].pedca.cwds == 3


def test_cwds_reaches_the_ds_cts_slot_selection():
    """CWds는 DS-CTS 전송 슬롯 AIFSN = 2 + DSr 로 들어간다 (§37.2.2 ¶2).

    base는 P-EDCA AIFSN이 아니라 2 고정이다 (BUG-17 — 그 전에는 P-EDCA AIFSN + DSr였다;
    tests/test_ds_slot_aifsn.py). 이 설정은 P-EDCA AIFSN도 2라 두 규칙의 값이 같다.
    """
    sim = Simulator(_single_cfg(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)

    sta._choose_ds_slot()
    assert sta.pedca.ds_slot == 0  # 기본 CWds=0 = 랜덤화 비활성
    assert sta._pedca_aifsn_effective() == 2

    sim.apply_params(ParamAction(pedca={"cwds": 2}))

    slots = set()
    for _ in range(100):
        sta._choose_ds_slot()
        slots.add(sta.pedca.ds_slot)
    assert slots == {0, 1, 2}
    sta.pedca.ds_slot = 2
    assert sta._pedca_aifsn_effective() == 2 + 2


def test_cwds_change_actually_moves_the_simulation():
    """같은 seed에서 CWds만 바꾸면 이후 궤적이 갈라져야 한다 (파라미터가 실제로 닿는다)."""
    def episode(action):
        env = PedcaEnv(
            SimConfig(
                sim_time=400_000, num_sta=8, num_vo=8, num_pedca=3, seed=5,
                strict_standard=False, pedca=paper_compat_pedca(randomize_ds_slot=True),
                traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
            ),
            window_us=WINDOW,
        )
        env.reset(seed=5)
        out = []
        for _ in range(3):
            result = env.step(action) if action is not None else env.step(Action.EDCA)
            out.append((result.observation.mean_latency_us, result.observation.ds_transmitted))
        return out

    same = episode(ParamAction(pedca={"cwds": 0}))  # 기본값을 되쓰는 행동 = 변화 없음
    baseline = episode(None)
    changed = episode(ParamAction(pedca={"cwds": 2}))
    assert same == baseline
    assert changed != baseline


# ======================================================================
# 7. 관측 확장
# ======================================================================
def test_lifetime_drops_show_up_in_the_observation():
    """lifetime을 켠 과부하 설정에서 새 관측이 실제로 0이 아니어야 한다."""
    cfg = _overload_cfg(edca=EdcaConfig(msdu_lifetime_us={"VO": 20_480}))
    env = PedcaEnv(cfg, window_us=WINDOW)
    env.reset(seed=5)
    totals = []
    for _ in range(3):
        obs = env.step(Action.EDCA).observation
        totals.append(obs.vo_lifetime_drops)
        assert 0.0 <= obs.vo_lifetime_drop_rate <= 1.0
    assert sum(totals) > 0
    # 윈도우 델타여야 한다 (누적이면 단조 증가한다)
    assert max(totals) < sum(totals)


def test_lifetime_observation_is_zero_by_default():
    """기본 설정에는 lifetime 폐기 경로가 없다 — 새 필드는 조용히 0이다."""
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    obs = env.reset(seed=5)
    assert obs.vo_lifetime_drops == 0 and obs.vo_lifetime_drop_rate == 0.0
    result = env.step(Action.EDCA)
    assert result.observation.vo_lifetime_drops == 0
    assert result.observation.vo_lifetime_drop_rate == 0.0


def test_observation_stays_reconstructible_and_three_dimensional():
    """새 필드는 additive다: 상태 벡터(식 12)도, to_dict 왕복도 그대로다."""
    from pedca_sim.agent import Observation

    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    obs = env.reset(seed=5)
    assert len(obs.to_vector()) == 3 == env.observation_dim
    clone = Observation(**{**obs.to_dict(), "current_action": obs.current_action})
    assert clone == obs
