"""STA별 파라미터 뷰와 하이브리드 경계층 — 행동 공간 확장 AS-2.

AS-1이 "무엇을 바꾸는가"(파라미터 자체가 행동)였다면 AS-2는 **누가 정하는가**다.

  (a) 중앙       AP가 BSS 전체에 고지 — §9.4.2.360.3의 P-EDCA Operation
                 Parameters element가 AP 고지 구조라 표준 기본이다.
  (b) 개별 STA   표준에 배포 수단이 없는 what-if. 개별화의 상한을 잰다.
  (c) 하이브리드 AP가 허용 **범위**를 고지하고 STA가 그 안에서 자율적으로 고른다.
                 MU-EDCA(§9.4.2.251)·OBSS PD(§26.10) 전례.

검증의 축은 다섯이다.

1. **기본 경로 불변**: STA별 액션을 쓰지 않으면 뷰는 BSS 설정 객체 **그 자체**이고
   (identity), 궤적도 관측도 AS-2 이전과 같아야 한다.
2. **격리**: STA 하나에 준 액션이 같은 BSS의 다른 STA에 새면 안 된다.
3. **우선순위**: STA 사본이 있으면 STA가 이긴다. 뒤에 온 BSS 고지가 사본을 조용히
   덮지 않는다. 반대로 사본이 **없는** STA에는 BSS 고지가 반드시 닿아야 한다
   (copy-on-write가 BSS 설정 객체를 갈아끼우므로 뷰를 함께 옮겨야 한다).
4. **멤버십**: P-EDCA를 끄는 시점에 §37.2.2 ¶2 상태가 남아 있으면 그 STA는 영구히
   멈춘다 — 정리가 되는가.
5. **경계층**: STA 스코프 행동만 고지 범위를 받고, 중앙 행동은 받지 않는다.
"""

from __future__ import annotations

import math

import pytest

from pedca_sim import (
    AC_LIST,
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
def _single_cfg(sim_time: int = 500_000, seed: int = 5, **kw) -> SimConfig:
    """축약형 단일 BSS. edca/pedca 객체를 SimConfig와 **공유**하는 형태다."""
    kw.setdefault("num_sta", 10)
    kw.setdefault("num_vo", 4)
    kw.setdefault("num_pedca", 2)
    return SimConfig(sim_time=sim_time, seed=seed, strict_standard=False, **kw)


def _two_bss_cfg(shared: bool = True, sim_time: int = 300_000, seed: int = 5) -> SimConfig:
    """BSS 2개 명시형. shared면 두 BssConfig가 같은 설정 객체를 든다."""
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


def _pedca_cfg(sim_time: int = 300_000, seed: int = 5) -> SimConfig:
    """P-EDCA가 자주 트리거되는 설정 (논문 재현 모드: QSRC 게이트·PSRC 상한 없음)."""
    return SimConfig(
        sim_time=sim_time, num_sta=8, num_vo=8, num_pedca=3, seed=seed,
        strict_standard=False, pedca=paper_compat_pedca(),
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
    )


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
                s.pedca.ds_transmitted,
                s.pedca.psrc,
            )
            for s in sim.stations
        ],
    }


def _run_to_contention(sim: Simulator, limit: int = 200_000):
    """short contention 중이고 TXOP은 아직 없는 STA를 하나 찾는다."""
    for t in range(1, limit):
        sim.run_until(t)
        found = next(
            (s for s in sim.non_ap_stations if s.pedca.contending and s.txop is None),
            None,
        )
        if found is not None:
            return found
    raise AssertionError("이 설정에서 short contention이 한 번도 일어나지 않았다")


# ======================================================================
# 1. 기본 경로 불변
# ======================================================================
def test_parameter_views_are_the_bss_objects_themselves():
    """뷰의 기본값은 **사본이 아니라 같은 객체**다 — 이 identity가 불변의 조건이다."""
    cfg = _single_cfg(sim_time=1)
    sim = Simulator(cfg)
    for sta in sim.stations:
        assert sta.pedca_params is sta.bss.pedca
        assert sta.edca_params is sta.bss.edca
        # 축약형이므로 SimConfig의 객체이기도 하다
        assert sta.pedca_params is cfg.pedca
        assert sta.edca_params is cfg.edca


def test_views_do_not_change_the_default_trajectory():
    """뷰를 거친 읽기가 `self.bss.*` 직접 읽기와 같은 궤적을 남기는지 라이브 대조."""
    control = Simulator(_pedca_cfg(sim_time=300_000))
    control.run_until(300_000)

    viewed = Simulator(_pedca_cfg(sim_time=300_000))
    # 뷰를 명시적으로 다시 붙여도(같은 객체이므로 무연산) 결과가 같아야 한다
    for sta in viewed.stations:
        sta.pedca_params = sta.bss.pedca
        sta.edca_params = sta.bss.edca
    viewed.run_until(300_000)

    assert _fingerprint(viewed) == _fingerprint(control)


def test_an_episode_without_sta_actions_matches_a_raw_run():
    """STA 스코프를 쓰지 않는 에피소드는 순수 시뮬 경로와 윈도우마다 같아야 한다.

    기준값을 하드코딩하지 않고 같은 seed의 대조군을 그때그때 만든다
    (tests/test_param_actions.py의 AS-1 전례).
    """
    actions = [
        ParamAction(edca={"aifsn": {"VO": 4}}),
        ParamAction(pedca={"cwds": 2}),
        ParamAction(),
    ]

    env = PedcaEnv(_single_cfg(sim_time=500_000), window_us=WINDOW)
    env.reset(seed=9)
    env_states = [_fingerprint(env.sim)]
    env_obs = []
    for action in actions:
        result = env.step(action)
        env_states.append(_fingerprint(env.sim))
        env_obs.append(result)

    # --- env를 쓰지 않는 경로 ---
    sim = Simulator(_single_cfg(sim_time=500_000, seed=9))
    sim.run_until(WINDOW)
    raw_states = [_fingerprint(sim)]
    for i, action in enumerate(actions, start=2):
        sim.apply_params(action)
        sim.run_until(i * WINDOW)
        raw_states.append(_fingerprint(sim))

    assert env_states == raw_states
    assert all(math.isfinite(r.reward) for r in env_obs)


def test_detaching_a_view_with_the_same_values_changes_nothing():
    """STA 사본을 뜨는 것 자체가 궤적을 흔들면 안 된다 (난수 소비·카운터 초기화 금지).

    대조군이 같은 지점에서 `run_until`을 끊는 것은 이제 **필요 없다.** 예전에는
    `run_until`이 매 호출마다 STA 처리 순서 리스트를 원래 순서로 다시 만들어서,
    끊는 지점이 다르면 그것만으로 셔플 수열이 갈라졌다. AS-3에서 그 리스트를
    인스턴스 상태로 옮겨 청킹이 불변이 되었으므로(`Simulator.__init__` 주석,
    `tests/test_bounds_channel.py`), 대조군의 분할은 남겨 두어도 무해한 잉여다 —
    여기서 재는 것은 '사본 분리가 궤적을 흔드는가' 하나로 좁혀졌다.
    """
    baseline = Simulator(_pedca_cfg(sim_time=300_000))
    baseline.run_until(150_000)
    baseline.run_until(300_000)

    detached = Simulator(_pedca_cfg(sim_time=300_000))
    detached.run_until(150_000)
    sta = detached.non_ap_stations[0]
    current = sta.pedca_params
    detached.apply_params(
        ParamAction(
            pedca={"cwds": current.cwds, "aifsn": current.aifsn},
            edca={"aifsn": dict(sta.edca_params.aifsn)},
        ),
        sta_id=sta.id,
    )
    assert sta.pedca_params is not detached.bss[0].pedca  # 실제로 사본을 떴다
    assert sta.edca_params is not detached.bss[0].edca
    detached.run_until(300_000)

    assert _fingerprint(detached) == _fingerprint(baseline)


# ======================================================================
# 2. STA 스코프 격리
# ======================================================================
def test_a_sta_scoped_action_reaches_only_that_sta():
    """CWds를 STA 하나에만 주면 그 STA의 DS 슬롯만 랜덤화된다 (§37.2.2 ¶2)."""
    sim = Simulator(_single_cfg(sim_time=1))
    target, other = [s for s in sim.non_ap_stations if s.pedca_enabled][:2]

    sim.apply_params(ParamAction(pedca={"cwds": 2}), sta_id=target.id)

    # 대상만 사본을 들고, 나머지는 **공유 객체 그대로**다
    assert target.pedca_params is not sim.bss[0].pedca
    assert other.pedca_params is sim.bss[0].pedca
    assert all(
        s.pedca_params is sim.bss[0].pedca for s in sim.stations if s is not target
    )
    assert sim.bss[0].pedca.cwds == 0

    slots = set()
    for _ in range(100):
        target._choose_ds_slot()
        slots.add(target.pedca.ds_slot)
    assert slots == {0, 1, 2}

    for _ in range(20):
        other._choose_ds_slot()
        assert other.pedca.ds_slot == 0


def test_a_sta_scoped_edca_action_only_moves_that_stas_edcafs():
    sim = Simulator(_single_cfg(sim_time=1))
    target = sim.non_ap_stations[0]

    sim.apply_params(
        ParamAction(edca={"aifsn": {"VO": 5}, "msdu_lifetime_us": {"VO": 40_960}}),
        sta_id=target.id,
    )

    assert target.edcafs["VO"].aifsn == 5
    assert target.edcafs["VO"].lifetime_us == 40_960
    assert target._lifetime_acs == ("VO",)
    for sta in sim.stations:
        if sta is target:
            continue
        assert sta.edcafs["VO"].aifsn == 2
        assert sta.edcafs["VO"].lifetime_us is None
        assert sta._lifetime_acs == ()
    assert sim.bss[0].edca.aifsn["VO"] == 2


def test_sta_scope_does_not_leak_into_the_base_config():
    """`PedcaEnv.reset()`이 얕은 사본을 뜨므로, 사본 분리가 없으면 에피소드가 오염된다."""
    cfg = _single_cfg(sim_time=300_000)
    env = PedcaEnv(cfg, window_us=WINDOW)
    env.reset(seed=3)
    sta_id = env.sim.non_ap_stations[0].id
    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2}, edca={"cwmin": {"VO": 7}})}})

    assert cfg.pedca.cwds == 0
    assert cfg.edca.cwmin["VO"] == 3

    env.reset(seed=3)
    assert all(s.pedca_params.cwds == 0 for s in env.sim.stations)
    assert all(s.edca_params.cwmin["VO"] == 3 for s in env.sim.stations)


def test_unknown_sta_id_and_scope_mismatch_are_rejected():
    sim = Simulator(_two_bss_cfg())
    with pytest.raises(ValueError, match="sta_id"):
        sim.apply_params(ParamAction(pedca={"cwds": 1}), sta_id=9999)
    # bss_id와 sta_id가 어긋나면 조용히 한쪽을 버리지 않고 거부한다
    sta = [s for s in sim.stations if s.bss_id == 0][1]
    with pytest.raises(ValueError, match="어긋난"):
        sim.apply_params(ParamAction(pedca={"cwds": 1}), bss_id=1, sta_id=sta.id)
    # 정합하면 통과한다
    sim.apply_params(ParamAction(pedca={"cwds": 1}), bss_id=0, sta_id=sta.id)
    assert sta.pedca_params.cwds == 1


def test_the_ap_can_be_addressed_by_sta_id():
    """다운링크 실험 대비 — AP(local 0)도 STA 스코프 대상이다."""
    sim = Simulator(_single_cfg(sim_time=1))
    ap = next(s for s in sim.stations if s.is_ap)
    sim.apply_params(ParamAction(edca={"aifsn": {"BE": 4}}), sta_id=ap.id)
    assert ap.edcafs["BE"].aifsn == 4
    assert all(s.edcafs["BE"].aifsn == 3 for s in sim.non_ap_stations)


# ======================================================================
# 3. 우선순위 규칙
# ======================================================================
def test_a_sta_copy_wins_over_a_later_bss_announcement():
    sim = Simulator(_single_cfg(sim_time=1))
    target = sim.non_ap_stations[0]
    others = [s for s in sim.stations if s is not target]

    sim.apply_params(
        ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 5}}), sta_id=target.id
    )
    sim.apply_params(ParamAction(pedca={"cwds": 1}, edca={"aifsn": {"VO": 7}}))

    # 사본을 가진 STA는 옛 값을 지킨다
    assert target.pedca_params.cwds == 2
    assert target.edca_params.aifsn["VO"] == 5
    assert target.edcafs["VO"].aifsn == 5
    # 나머지는 새 고지를 받는다
    assert all(s.pedca_params.cwds == 1 for s in others)
    assert all(s.edcafs["VO"].aifsn == 7 for s in others)


def test_a_bss_announcement_still_reaches_stations_after_copy_on_write():
    """copy-on-write가 BSS 설정 객체를 **갈아끼우므로** 뷰를 함께 옮겨야 한다.

    옮기지 않으면 STA 뷰가 옛 객체를 붙잡은 채로 남아, BSS 스코프 액션이 그 BSS의
    **모든** STA에서 조용히 사라진다 (AS-2가 만든 새 함정).
    """
    sim = Simulator(_two_bss_cfg(shared=True))
    assert sim.bss[0].pedca is sim.bss[1].pedca  # 전제: 실제로 공유 중이다
    old_pedca, old_edca = sim.bss[1].pedca, sim.bss[1].edca

    sim.apply_params(
        ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 5}}), bss_id=1
    )

    assert sim.bss[1].pedca is not old_pedca  # 실제로 갈아끼워졌다
    assert sim.bss[1].edca is not old_edca
    for sta in sim.stations:
        expected = 2 if sta.bss_id == 1 else 0
        assert sta.pedca_params.cwds == expected
        assert sta.pedca_params is sta.bss.pedca
        assert sta.edca_params is sta.bss.edca
        assert sta.edcafs["VO"].aifsn == (5 if sta.bss_id == 1 else 2)


def test_copy_on_write_does_not_drag_a_sta_copy_back_to_the_bss():
    """뷰 재연결은 **옛 객체를 보고 있던 STA만** 대상이다."""
    sim = Simulator(_two_bss_cfg(shared=True))
    target = next(s for s in sim.stations if s.bss_id == 1 and not s.is_ap)
    sim.apply_params(ParamAction(pedca={"cwds": 2}), sta_id=target.id)
    own = target.pedca_params

    sim.apply_params(ParamAction(pedca={"cwds": 1}), bss_id=1)

    assert target.pedca_params is own and own.cwds == 2
    assert sim.bss[1].pedca.cwds == 1
    assert sim.bss[0].pedca.cwds == 0


def test_agile_mode_also_respects_the_priority_rule():
    """`apply_agile_mode`도 뷰를 읽는다 — 사본을 가진 STA는 모드 전환에 끌려가지 않는다."""
    sim = Simulator(_single_cfg(sim_time=1))
    target = sim.non_ap_stations[0]
    sim.apply_params(ParamAction(edca={"aifsn": {"VO": 6}}), sta_id=target.id)

    sim.apply_agile_mode(Action.HIGH.to_agile_mode())

    assert target.edcafs["VO"].aifsn == 6
    assert all(s.edcafs["VO"].aifsn == 4 for s in sim.stations if s is not target)


# ======================================================================
# 4. 멤버십 (pedca_enabled)
# ======================================================================
def test_membership_is_a_no_op_by_default():
    """`pedca_enabled=None`(기본)은 멤버십을 건드리지 않는다."""
    sim = Simulator(_single_cfg(sim_time=1))
    before = [(s.id, s.pedca_enabled) for s in sim.stations]
    sim.apply_params(ParamAction(pedca={"cwds": 1}))
    assert [(s.id, s.pedca_enabled) for s in sim.stations] == before


def test_bss_scope_membership_covers_every_non_ap_station():
    """§37.2.2는 P-EDCA를 non-AP STA의 기능으로 규정한다 — AP는 대상이 아니다."""
    sim = Simulator(_single_cfg(sim_time=1))
    assert sum(s.pedca_enabled for s in sim.stations) == 2

    sim.apply_params(ParamAction(pedca_enabled=True))
    assert all(s.pedca_enabled for s in sim.non_ap_stations)
    assert not next(s for s in sim.stations if s.is_ap).pedca_enabled

    sim.apply_params(ParamAction(pedca_enabled=False))
    assert not any(s.pedca_enabled for s in sim.stations)


def test_membership_respects_the_bss_level_pedca_switch():
    """`PedcaConfig.enabled=False`면 멤버십 액션으로도 켜지지 않는다."""
    sim = Simulator(_single_cfg(sim_time=1, pedca=PedcaConfig(enabled=False)))
    sim.apply_params(ParamAction(pedca_enabled=True))
    assert not any(s.pedca_enabled for s in sim.stations)


def test_disabling_pedca_mid_contention_cleans_up():
    """끄는 시점에 §37.2.2 ¶2 상태가 남으면 그 STA의 VI/BE/BK가 영구히 정지한다."""
    sim = Simulator(_pedca_cfg(sim_time=300_000))
    sta = _run_to_contention(sim)
    assert sta.pedca.saved_edca is not None
    assert all(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))
    ds_before = sta.pedca.ds_transmitted

    sim.apply_params(ParamAction(pedca_enabled=False), sta_id=sta.id)

    assert sta.pedca_enabled is False
    assert sta.pedca.contending is False
    assert sta.pedca.saved_edca is None
    assert sta.pedca.ds_slot is None
    assert not any(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))
    # 복원된 EDCA 파라미터로 돌아와 있다
    assert (sta.edcafs["VO"].aifsn, sta.edcafs["VO"].cwmin) == (
        sta.edca_params.aifsn["VO"], sta.edca_params.cwmin["VO"],
    )

    edca_txops_before = sta.edca_txops
    sim.run_until(min(sim.clock + 100_000, 300_000))
    assert sta.pedca.ds_transmitted == ds_before  # 더 이상 DS를 보내지 않는다
    # 정리가 안 됐으면 여기가 0이다 — VI/BE/BK가 suspended인 채로 남기 때문이다
    assert sta.edca_txops > edca_txops_before
    # 같은 BSS의 다른 P-EDCA STA는 계속 보낸다 (= 매체가 죽은 게 아니다)
    peers = [s for s in sim.non_ap_stations if s is not sta and s.pedca_enabled]
    assert sum(s.pedca.ds_transmitted for s in peers) > 0


def test_re_enabling_pedca_resumes_ds_transmission():
    sim = Simulator(_pedca_cfg(sim_time=400_000))
    sta = _run_to_contention(sim)
    sim.apply_params(ParamAction(pedca_enabled=False), sta_id=sta.id)
    sim.run_until(min(sim.clock + 50_000, 400_000))
    ds_off = sta.pedca.ds_transmitted

    sim.apply_params(ParamAction(pedca_enabled=True), sta_id=sta.id)
    assert sta.pedca_enabled is True
    sim.run_until(min(sim.clock + 150_000, 400_000))
    assert sta.pedca.ds_transmitted > ds_off


def test_membership_does_not_launder_the_psrc_counter():
    """토글 하나로 PSRC 상한(§37.2.2 ¶1)을 우회할 수 있으면 그것은 배선이 아니라 새 규칙이다."""
    sim = Simulator(_single_cfg(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sta.pedca.psrc = 3
    sta.pedca.suppressed_until = 12_345

    sim.apply_params(ParamAction(pedca_enabled=False), sta_id=sta.id)
    sim.apply_params(ParamAction(pedca_enabled=True), sta_id=sta.id)

    assert sta.pedca.psrc == 3
    assert sta.pedca.suppressed_until == 12_345


def test_disabling_pedca_during_a_txop_defers_the_cleanup():
    """TXOP이 진행 중이면 정리는 `_complete_txop`이 한다 — 여기서 미리 하면 안 된다.

    §37.2.2 ¶5의 종료 처리는 TXOP 종료 시점의 성공 여부로 `restore_backoff`가
    갈린다. 멤버십을 끄는 시점에 앞당겨 부르면 그 판단 전에 백오프를 뽑고,
    `_complete_txop`이 다시 부를 때는 이미 정리가 끝나 조기 반환하므로 —
    **성공한 TXOP인데 백오프를 다시 뽑은** 실행이 된다.
    """
    sim = Simulator(_pedca_cfg(sim_time=300_000))
    sta = None
    for t in range(1, 300_000):
        sim.run_until(t)
        sta = next(
            (s for s in sim.non_ap_stations if s.txop is not None and s.txop.via_pedca),
            None,
        )
        if sta is not None:
            break
    assert sta is not None, "이 설정에서 P-EDCA TXOP이 한 번도 열리지 않았다"
    vo = sta.edcafs["VO"]
    backoff_before, cw_before = vo.backoff, vo.cw

    sim.apply_params(ParamAction(pedca_enabled=False), sta_id=sta.id)

    # 멤버십만 내려간다 — §37.2.2 ¶2 상태는 TXOP이 끝날 때까지 그대로다
    assert sta.pedca_enabled is False
    assert sta.pedca.contending is True
    assert sta.pedca.saved_edca is not None
    assert all(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))
    assert (vo.backoff, vo.cw) == (backoff_before, cw_before)

    # TXOP이 끝나면 `_complete_txop`이 정식으로 정리한다
    for t in range(sim.clock + 1, sim.clock + 30_000):
        sim.run_until(t)
        if sta.txop is None:
            break
    assert sta.txop is None
    assert sta.pedca.contending is False
    assert sta.pedca.saved_edca is None
    assert not any(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))


def test_a_membership_action_sees_the_edca_values_from_the_same_action():
    """한 행동이 EDCA와 멤버십을 함께 바꾸면 **새 값으로** short contention을 끝내야 한다.

    `reload_edca_params`가 먼저 백업(`saved_edca`)을 새 값으로 갱신하고, 그 다음
    `_exit_short_contention`이 그것을 되살린다. 순서가 뒤집히면 exit이 **옛**
    CWmin/CWmax로 §37.2.2 ¶6의 CW를 계산하고, 뒤이은 재주입은 cw를 손대지 않으므로
    새 범위 밖의 CW가 그대로 남는다.
    """
    sim = Simulator(_pedca_cfg(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    vo = sta.edcafs["VO"]
    sta._enter_short_contention(0, 100)
    assert sta.pedca.saved_edca == (2, 3, 7)  # 옛 EDCA 값

    sim.apply_params(
        ParamAction(
            edca={"aifsn": {"VO": 4}, "cwmin": {"VO": 15}, "cwmax": {"VO": 1023}},
            pedca_enabled=False,
        ),
        sta_id=sta.id,
    )

    assert sta.pedca.contending is False
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == (4, 15, 1023)
    # 옛 CWmax(7)로 계산됐으면 여기가 7 이하다
    assert vo.cw >= 15
    assert vo.backoff is not None and vo.backoff <= vo.cw


def test_membership_action_shape_is_checked():
    with pytest.raises(ValueError, match="pedca_enabled"):
        ParamAction(pedca_enabled=1).validate(strict=False)
    assert ParamAction(pedca_enabled=True).to_dict() == {"pedca_enabled": True}
    assert not ParamAction(pedca_enabled=False).is_empty()
    assert ParamAction().is_empty()


# ======================================================================
# 5. saved_edca (short contention 중 STA 스코프 적용)
# ======================================================================
def test_sta_scoped_action_updates_the_backup_of_a_contending_sta():
    """§37.2.2 ¶2로 백업된 EDCA 값이 exit 때 **옛 값으로** 되살아나면 안 된다."""
    sim = Simulator(_pedca_cfg(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    other = next(s for s in sim.non_ap_stations if s is not sta)
    vo = sta.edcafs["VO"]
    sta._enter_short_contention(0, 100)
    assert sta.pedca.saved_edca == (2, 3, 7)
    pedca_params = (vo.aifsn, vo.cwmin, vo.cwmax)

    sim.apply_params(
        ParamAction(edca={"aifsn": {"VO": 4}, "cwmin": {"VO": 7}}), sta_id=sta.id
    )

    # 진행 중인 short contention은 진입할 때의 P-EDCA 파라미터로 끝난다
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == pedca_params
    assert sta.pedca.saved_edca == (4, 7, 7)
    # 다른 STA는 영향을 받지 않는다
    assert other.edcafs["VO"].aifsn == 2

    sta._exit_short_contention(200)
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == (4, 7, 7)


# ======================================================================
# 6. 하이브리드 경계층 (ActionBounds)
# ======================================================================
def test_bounds_only_narrow_what_they_mention():
    bounds = ActionBounds(pedca={"cwds": (0, 1, 2)})
    assert bounds.check(ParamAction(pedca={"cwds": 2})) == []
    assert bounds.check(ParamAction(pedca={"cwds": 3}))
    # 고지에 없는 필드는 좁히지 않는다
    assert bounds.check(ParamAction(pedca={"qsrc_threshold": 9})) == []


def test_an_empty_container_means_no_discretion_at_all():
    bounds = ActionBounds(pedca={"aifsn": frozenset()})
    problems = bounds.check(ParamAction(pedca={"aifsn": 2}))
    assert problems and "허용 범위 밖" in problems[0]


def test_standard_bounds_agree_with_strict_validation():
    """`STANDARD_BOUNDS`가 strict 검증을 **재사용**하는지 확인한다 (범위 복제 금지).

    범위 숫자를 경계층에 다시 적어 두면 표준 판정이 두 곳에 생기고 언젠가 어긋난다.
    두 경로가 모든 후보에서 같은 답을 내야 한다.
    """
    candidates = [
        ParamAction(pedca={"cwds": v}) for v in range(0, 5)
    ] + [
        ParamAction(pedca={"aifsn": v}) for v in range(0, 5)
    ] + [
        ParamAction(pedca={"psrc_threshold": v}) for v in range(1, 6)
    ] + [
        ParamAction(pedca={"cwmin": v}) for v in (0, 1, 3, 7, 15)
    ] + [
        ParamAction(edca={"aifsn": {"VO": v}}) for v in range(1, 18)
    ] + [
        ParamAction(edca={"txop_limit": {"BE": v}}) for v in (2528, 2530)
    ]
    for action in candidates:
        bounded = bool(STANDARD_BOUNDS.check(action))
        try:
            action.validate(strict=True)
            strict_rejected = False
        except ValueError:
            strict_rejected = True
        assert bounded == strict_rejected, action.to_dict()


def test_standard_bounds_do_not_hand_membership_to_the_sta():
    """`pedca_enabled`는 인코딩되는 값이 아니라 부하 구성이다.

    표준에는 STA가 자기 P-EDCA 멤버십을 자율 결정해 알리는 수단이 없으므로,
    "표준 인코딩 가능한 것은 전부"라는 `STANDARD_BOUNDS`의 의미에 멤버십 재량은
    포함되지 않는다. 파라미터 재량과는 다른 층이라 `standard_encoding`이 판정하지
    못하고, `allow_pedca_enabled` 하나가 유일한 관문이다.
    """
    assert STANDARD_BOUNDS.allow_pedca_enabled is False
    for action in (ParamAction(pedca_enabled=True), ParamAction(pedca_enabled=False)):
        problems = STANDARD_BOUNDS.check(action)
        assert any("멤버십" in p for p in problems), problems

    # 파라미터 재량은 그대로다 (멤버십만 빠졌지 범위가 좁아진 게 아니다)
    assert STANDARD_BOUNDS.check(ParamAction(pedca={"cwds": 2})) == []

    # 명시하면 여전히 줄 수 있다 — 기본값이 바뀐 것이지 길이 막힌 게 아니다
    permissive = ActionBounds(standard_encoding=True, allow_pedca_enabled=True)
    assert permissive.check(ParamAction(pedca_enabled=False)) == []
    # 경계를 적지 않은 ActionBounds()의 기본은 여전히 "좁히지 않는다"
    assert ActionBounds().check(ParamAction(pedca_enabled=False)) == []


def test_bounds_summarise_ranges_instead_of_expanding_them():
    """`to_dict()`는 로그용 요약이다 — 넓은 range를 통째로 펼치면 로그를 덮는다."""
    bounds = ActionBounds(
        pedca={"cwds": frozenset({0, 1, 2})},
        edca={"txop_limit": {"VO": range(0, 2_097_153, 32)}},
    )
    d = bounds.to_dict()
    assert d["edca"]["txop_limit"]["VO"] == "range(0, 2097153, 32)"
    assert d["pedca"]["cwds"] == "[0, 1, 2]"
    assert d["allow_pedca_enabled"] is True and d["standard_encoding"] is False


def test_bounds_reject_a_bad_key_at_construction():
    """고지 자체의 오타가 조용히 무시되면 무경계 실험이 경계 실험으로 오인된다."""
    with pytest.raises(ValueError, match="조정 대상"):
        ActionBounds(pedca={"bogus": (1,)})
    with pytest.raises(ValueError, match="조정 대상"):
        ActionBounds(edca={"bogus": {"VO": (1,)}})
    with pytest.raises(ValueError, match="AC가 아니다"):
        ActionBounds(edca={"aifsn": {"PEDCA": (2,)}})


def test_bounds_apply_to_sta_actions_only():
    bounds = ActionBounds(
        pedca={"cwds": (0, 1, 2)},
        edca={"aifsn": {"VO": range(2, 5)}},
        allow_pedca_enabled=False,
    )
    env = PedcaEnv(
        _single_cfg(sim_time=400_000), window_us=WINDOW, sta_action_bounds=bounds
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id

    # 범위 안: 통과한다
    _, _, _, info = env.step(
        {"sta": {sta_id: ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 4}})}}
    )
    assert info["action"] == "param_scoped"
    assert info["sta_params"][0]["sta_id"] == sta_id

    # 범위 밖: 거부한다
    for bad in (
        ParamAction(pedca={"cwds": 3}),
        ParamAction(edca={"aifsn": {"VO": 7}}),
        ParamAction(pedca_enabled=True),
    ):
        with pytest.raises(ValueError, match="고지된 허용 범위"):
            env.step({"sta": {sta_id: bad}})

    # 중앙 액션은 경계층과 무관하다 (AP 자신에 대한 제약이 아니다)
    env.step(ParamAction(pedca={"cwds": 3}))
    assert env.sim.bss[0].pedca.cwds == 3
    env.step({"bss": {0: ParamAction(edca={"aifsn": {"VO": 7}})}})
    assert env.sim.bss[0].edca.aifsn["VO"] == 7


def test_bounds_and_strict_encoding_are_different_axes():
    """`enforce_standard_actions`는 '인코딩 가능한가', 경계층은 'AP가 준 재량인가'."""
    loose = PedcaEnv(
        _single_cfg(sim_time=300_000),
        window_us=WINDOW,
        sta_action_bounds=ActionBounds(pedca={"cwds": (0, 1, 2, 3)}),
    )
    loose.reset(seed=9)
    sta_id = loose.sim.non_ap_stations[0].id
    # 표준 밖(cwds=3)이지만 AP가 재량을 줬다 -> strict를 끄면 통과한다
    loose.step({"sta": {sta_id: ParamAction(pedca={"cwds": 3})}})
    assert loose.sim.non_ap_stations[0].pedca_params.cwds == 3

    strict = PedcaEnv(
        _single_cfg(sim_time=300_000),
        window_us=WINDOW,
        enforce_standard_actions=True,
        sta_action_bounds=ActionBounds(pedca={"cwds": (0, 1, 2, 3)}),
    )
    strict.reset(seed=9)
    with pytest.raises(ValueError, match="표준 인코딩"):
        strict.step({"sta": {sta_id: ParamAction(pedca={"cwds": 3})}})


def test_bounds_do_not_inherit_the_bases_own_violations():
    """경계층은 **행동이 건드린 필드**만 판정한다 — 안 그러면 복구 불능이 된다.

    P-EDCA 판정이 기준과 무관한 것은 표준 정합이다: §9.4.2.360.3은 필드별
    reserved 값만 규정하고 필드 간 조건을 두지 않는다
    (`PedcaConfig.validate` 독스트링 참조).

    그래서 어떤 경로로든 뷰가 범위를 벗어난 STA도, 그 필드를 건드리지 않는
    행동은 계속 받을 수 있어야 한다. 기준의 선재 위반까지 세면 그 STA는 경계층
    아래에서 영원히 아무 행동도 못 받는다.
    """
    env = PedcaEnv(
        _single_cfg(sim_time=300_000),
        window_us=WINDOW,
        enforce_standard_actions=True,
        sta_action_bounds=STANDARD_BOUNDS,
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id
    sta = next(s for s in env.sim.stations if s.id == sta_id)

    # 경계층 밖 경로로 이 STA를 표준 밖 상태(cwds=3, §9.4.2.360.3 reserved)로 만든다
    env.sim.apply_params(ParamAction(pedca={"cwds": 3}), sta_id=sta_id)
    assert sta.pedca_params.cwds == 3

    # cwds를 건드리지 않는 행동은 그대로 통과한다
    env.step({"sta": {sta_id: ParamAction(pedca={"cwmin": 3})}})
    assert (sta.pedca_params.cwds, sta.pedca_params.cwmin) == (3, 3)

    # 반면 그 필드를 직접 건드리면 여전히 거부된다
    with pytest.raises(ValueError, match="CWds"):
        env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 3})}})


def test_edca_partial_updates_are_judged_against_the_stas_own_view():
    """'부분 갱신은 그 STA의 현재 뷰로 판정한다'가 **실제로 판정을 바꾸는** 축.

    P-EDCA 판정은 필드마다 독립이라 base를 BSS 것으로 바꿔도 결과가 같다 —
    위 테스트만으로는 기준이 STA 뷰인지 BSS 설정인지 구분되지 않는다.
    §9.4.2.28의 CWmin ≤ CWmax 는 필드 간 제약이라 여기서 처음으로 갈린다.
    """
    env = PedcaEnv(
        _single_cfg(sim_time=300_000),
        window_us=WINDOW,
        enforce_standard_actions=True,
        sta_action_bounds=STANDARD_BOUNDS,
    )
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id
    sta = next(s for s in env.sim.stations if s.id == sta_id)

    # 이 STA만 CWmax[VO]를 올린다 (BSS는 7 그대로)
    env.step({"sta": {sta_id: ParamAction(edca={"cwmax": {"VO": 1023}})}})
    assert sta.edca_params.cwmax["VO"] == 1023
    assert env.sim.bss[0].edca.cwmax["VO"] == 7

    # 그 STA에게 CWmin=15는 자기 뷰(CWmax=1023) 아래이므로 유효하다
    env.step({"sta": {sta_id: ParamAction(edca={"cwmin": {"VO": 15}})}})
    assert sta.edca_params.cwmin["VO"] == 15

    # 같은 행동을 BSS(CWmax=7)에 주면 인코딩 불가다
    with pytest.raises(ValueError, match="표준 인코딩"):
        env.step({"bss": {0: ParamAction(edca={"cwmin": {"VO": 15}})}})
    assert env.sim.bss[0].edca.cwmin["VO"] == 3


# ======================================================================
# 7. env 입력 형태 ④
# ======================================================================
def test_scoped_form_mixes_bss_and_sta_actions():
    env = PedcaEnv(_two_bss_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    sta = next(s for s in env.sim.stations if s.bss_id == 0 and not s.is_ap)

    _, _, _, info = env.step({
        "bss": {0: ParamAction(edca={"aifsn": {"VO": 4}})},
        "sta": {sta.id: ParamAction(edca={"aifsn": {"VO": 6}})},
    })

    assert info["action"] == "param_scoped"
    assert info["params"]["bss"][0] == {"edca": {"aifsn": {"VO": 4}}}
    assert info["params"]["sta"][sta.id] == {"edca": {"aifsn": {"VO": 6}}}
    # BSS 먼저, STA 나중 -> 같은 step 안에서도 STA가 이긴다
    assert sta.edcafs["VO"].aifsn == 6
    peers = [s for s in env.sim.stations if s.bss_id == 0 and s is not sta]
    assert all(s.edcafs["VO"].aifsn == 4 for s in peers)
    assert all(s.edcafs["VO"].aifsn == 2 for s in env.sim.stations if s.bss_id == 1)


def test_int_keyed_dict_is_still_read_as_bss_scope():
    """AS-1의 ③ 형태는 하위호환으로 그대로 남는다."""
    env = PedcaEnv(_two_bss_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    _, _, _, info = env.step({1: ParamAction(pedca={"cwds": 2})})
    assert info["action"] == "param_per_bss"
    assert env.sim.bss[1].pedca.cwds == 2 and env.sim.bss[0].pedca.cwds == 0


@pytest.mark.parametrize(
    "action,needle",
    [
        ({"sta": {"3": ParamAction()}}, "sta_id"),
        ({"sta": {9999: ParamAction()}}, "STA가 없다"),
        ({"sta": {1: {"pedca": {"cwds": 1}}}}, "ParamAction이 아니다"),
        ({"sta": [ParamAction()]}, "sta"),
        ({"bss": [ParamAction()]}, "bss"),
        ({"bss": {"0": ParamAction()}}, "bss_id"),
    ],
)
def test_scoped_form_shape_is_checked(action, needle):
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    with pytest.raises(ValueError, match=needle):
        env.step(action)


def test_scoped_form_is_all_or_nothing():
    """하나라도 잘못됐으면 **아무것도 적용하지 않고** 거부한다."""
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id
    with pytest.raises(ValueError):
        env.step({
            "bss": {0: ParamAction(edca={"aifsn": {"VO": 4}})},
            "sta": {sta_id: ParamAction(pedca={"bogus": 1})},
        })
    assert env.sim.bss[0].edca.aifsn["VO"] == 2
    assert all(s.edca_params is env.sim.bss[0].edca for s in env.sim.stations)


def test_scoped_form_rejects_an_unknown_bss_id_before_applying():
    """④의 all-or-nothing은 '없는 BSS'에서도 지켜져야 한다.

    BSS 항목은 존재 검사를 받지 않아서(`_normalize_per_bss` vs `_normalize_per_sta`)
    적용 루프 안에서야 거절됐고, 그 앞의 BSS 항목은 이미 반영된 뒤였다.
    """
    env = PedcaEnv(_two_bss_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    sta_id = env.sim.non_ap_stations[0].id
    before = env.sim.bss[0].edca.aifsn["VO"]
    with pytest.raises(ValueError, match="bss_id"):
        env.step({
            "bss": {
                0: ParamAction(edca={"aifsn": {"VO": 7}}),
                99: ParamAction(pedca={"cwds": 1}),
            },
            "sta": {sta_id: ParamAction(pedca={"cwds": 2})},
        })
    assert env.sim.bss[0].edca.aifsn["VO"] == before
    assert all(s.pedca_params is s.bss.pedca for s in env.sim.stations)


def test_mixed_key_dict_is_not_mistaken_for_the_scoped_form():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=9)
    with pytest.raises(ValueError, match="bss_id"):
        env.step({0: ParamAction(pedca={"cwds": 1}), "sta": {}})


# ======================================================================
# 8. STA별 관측
# ======================================================================
def test_sta_observations_sum_to_the_aggregate_observation():
    env = PedcaEnv(_pedca_cfg(sim_time=400_000), window_us=WINDOW)
    env.reset(seed=5)
    for _ in range(3):
        obs = env.step(Action.EDCA).observation
        per_sta = env.sta_observations()

        # 같은 윈도우를 가리켜야 한다 (`window_index`는 _observe 직후에 증가한다)
        assert {o.window_index for o in per_sta} == {obs.window_index}
        assert {o.time_us for o in per_sta} == {obs.time_us}
        assert sum(o.vo_success for o in per_sta) == obs.vo_success
        assert sum(o.ds_transmitted for o in per_sta) == obs.ds_transmitted
        assert sum(o.vo_lifetime_drops for o in per_sta) == obs.vo_lifetime_drops

        # 지연 평균은 성공 수 가중 평균으로 전체 평균과 같아야 한다
        counted = [o for o in per_sta if o.vo_success]
        if counted:
            total = sum(o.vo_mean_latency_us * o.vo_success for o in counted)
            assert total / sum(o.vo_success for o in counted) == pytest.approx(
                obs.mean_latency_us
            )
            assert max(o.vo_max_latency_us for o in counted) >= obs.tail_latency_us

        # 큐 깊이도 같은 모집단(vo_enabled)에서 나온 평균이다
        depths = [o.queue_depth_vo for o in per_sta if o.vo_enabled]
        assert sum(depths) / len(depths) == pytest.approx(obs.queue_depth_vo)


def test_sta_observation_carries_the_parameters_actually_in_force():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=5)
    sta_id = env.sim.non_ap_stations[0].id

    before = env.sta_observation(sta_id)
    assert before.own_pedca_params is False and before.own_edca_params is False
    assert before.pedca_params["cwds"] == 0
    assert before.edca_vo_params["aifsn"] == 2

    env.step({"sta": {sta_id: ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 5}})}})
    after = env.sta_observation(sta_id)
    assert after.own_pedca_params is True and after.own_edca_params is True
    assert after.pedca_params["cwds"] == 2
    assert after.edca_vo_params["aifsn"] == 5
    # 나머지 STA는 여전히 BSS 고지를 본다
    other = env.sta_observation(env.sim.non_ap_stations[1].id)
    assert other.own_pedca_params is False
    assert other.pedca_params["cwds"] == 0
    assert other.edca_vo_params["aifsn"] == 2


def test_sta_observation_is_frozen_and_round_trips():
    from pedca_sim.agent import StaObservation

    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    env.reset(seed=5)
    obs = env.sta_observation(env.sim.non_ap_stations[0].id)
    with pytest.raises(Exception):
        obs.sta_id = 99
    assert StaObservation(**obs.to_dict()) == obs
    assert set(obs.pedca_params) >= {"aifsn", "cwmin", "cwmax", "cwds", "enabled"}
    assert set(obs.edca_vo_params) == {
        "aifsn", "cwmin", "cwmax", "txop_limit", "msdu_lifetime_us"
    }


def test_sta_observation_rejects_an_unknown_sta_and_needs_a_reset():
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    with pytest.raises(RuntimeError, match="reset"):
        env.sta_observation(1)
    env.reset(seed=5)
    with pytest.raises(ValueError, match="sta_id"):
        env.sta_observation(9999)


def test_the_aggregate_observation_is_unchanged_by_as2():
    """기존 `Observation`은 필드도 차원도 그대로다 (기존 정책이 그대로 꽂힌다)."""
    env = PedcaEnv(_single_cfg(sim_time=300_000), window_us=WINDOW)
    obs = env.reset(seed=5)
    assert len(obs.to_vector()) == 3 == env.observation_dim
    assert obs.current_action is Action.EDCA
    assert set(AC_LIST) == {"VO", "VI", "BE", "BK"}
