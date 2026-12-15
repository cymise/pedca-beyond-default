"""메뉴 K = 15 — 메뉴 v2 × BE AIFSN {3, 5} + "P-EDCA 끔 + BE AIFSN 3"(결정 83, `MENU_V2_BE_OFF`)와 env 멤버십 키 ⑦.

1. 정의 — 인덱스 0..13 = `MENU_V2_BE` 그대로, 14 = `OFF`(`nopedca_be3` = 결정 72 대조의 `OFF+BE3`), 행동 모양(끔이 아닌 항목은
   `"pedca_members": "original"`), 직렬화 왕복, `index_of`의 모든 형태, 거부(모순·불완전 항목). K = 14 메뉴의 모양은 그대로.
2. env ⑦ — "off"는 모든 non-AP STA를 빼고 "original"은 시나리오의 원래 멤버(BE STA 제외)만 되살린다. 이미 원래대로면 아무 STA도
   건드리지 않는다. 모순·잘못된 값은 아무것도 적용하지 않고 거부(전부-또는-무). info의 멤버십 기록.
3. 끔 = 결정 72 대조의 행동(`experiments/cwds_be_nopedca.py`의 BSS `pedca_enabled=False` + AP BE AIFSN) — 경계 시각(short contention 중,
   DS-CTS 송신 중, P-EDCA TXOP 중)에서 걸어도 시뮬레이션이 비트 동일(per-STA 결과 + 전 RNG 스트림 최종 상태).
4. 경계의 모델링 가정(STANDARD-NOTES §8.1) — short contention 정리, 송신 중인 DS-CTS는 NAV로만 받힘, P-EDCA TXOP은 끝까지 가고 정리는
   TXOP 끝에, 끔·켬이 PSRC·QSRC·억제 타이머·큐·다른 AC의 백오프를 건드리지 않음.
5. 한 실행 안의 끔 → 켬 → 끔 — 끔 창마다 P-EDCA 활동 0(결정 72의 점검 성질: DS-CTS 송신·P-EDCA TXOP 시작·멤버 0), 켬 창은 원래
   멤버만(BE STA 제외) DS-CTS 재개, 매 창 `applied_problems`·`live_problems` 일치.
6. 끔을 고르지 않는 K = 15 실행 = 같은 선택의 K = 14 실행(지문·전 RNG 상태·관측·보상·전이·KPI가 비트 동일, info는 ⑦ 키만 다름).
"""

from __future__ import annotations

import copy
import functools
import hashlib
import json
from dataclasses import asdict

import pytest

from pedca_sim.agent import PedcaEnv
from pedca_sim.agent.menu import (
    BE_AIFSN_DEFAULT,
    MENU_V2_BE,
    MENU_V2_BE_OFF,
    MENUS,
    ActionMenu,
    menu_by_name,
    parse_off_label,
)
from pedca_sim.agent.menu_rl import transitions_from_records
from pedca_sim.agent.types import ParamAction
from pedca_sim.harness import PolicySpec, describe_action, run_episode, s1_intel
from pedca_sim.harness.kpi import TIMING_KPI_KEYS
from pedca_sim.scenarios import intel_1144_config

OFF = MENU_V2_BE_OFF.index_of("OFF")
#: 작은 설정 — 8 STA(VO 1–6 = 원래 P-EDCA 멤버, BE 7–8 = full buffer BE, 멤버 아님), 1600 B, AP 자기 EDCA 뷰(1144r1).
NUM_STA, NUM_VO, MSDU = 8, 6, 1600
WINDOW_US = 50_000


def _cfg(seed=1, sim_time_us=400_000):
    return intel_1144_config(NUM_STA, MSDU, pedca=True, seed=seed, sim_time_us=sim_time_us, num_vo=NUM_VO)


def _env(seed=1, sim_time_us=400_000, **kw):
    env = PedcaEnv(_cfg(seed, sim_time_us), window_us=WINDOW_US, enforce_standard_actions=True, **kw)
    env.reset(seed)
    return env


def _payload(sim) -> str:
    """per-STA 결과(`asdict`) + 전 RNG 스트림 최종 상태 + 매체 합계 + 시계 — `tests/test_activity.py`의 지문과 같은 내용."""
    res = sim.collect()
    streams = sorted((str(key), rng.getstate()) for key, rng in sim.streams._streams.items())
    payload = [[asdict(s) for s in res.sta_stats], streams, res.total_transmissions, res.medium_collisions, sim.clock]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=repr).encode()).hexdigest()


#: 결정 72 대조(`experiments/cwds_be_nopedca.py`)의 `OFF+BE3` 행동 — BSS 범위 멤버십 끔 + EDCA BE AIFSN, AP는 STA 범위 BE AIFSN.
def _nopedca_action(be=BE_AIFSN_DEFAULT):
    return {"bss": {0: ParamAction(edca={"aifsn": {"BE": be}}, pedca_enabled=False)},
            "sta": {0: ParamAction(edca={"aifsn": {"BE": be}})}}


# ======================================================================
# 1. 정의
# ======================================================================
def test_k15_is_the_k14_menu_plus_off_be3():
    m = MENU_V2_BE_OFF
    assert len(m) == 15 and m.off_indices == (14,) and m.has_off and OFF == 14
    assert m.names[:14] == MENU_V2_BE.names and m.labels[:14] == MENU_V2_BE.labels
    assert (m.names[14], m.labels[14]) == ("OFF", "nopedca_be3")
    assert m.to_dict()["items"][:14] == MENU_V2_BE.to_dict()["items"]
    assert m.to_dict()["items"][14] == {"name": "OFF", "label": "nopedca_be3", "pedca": {}, "edca_be_aifsn": 3,
                                         "pedca_enabled": False}
    assert m.default_name == "M4" and m.sets_be_aifsn and m.strict and not m.pins_dsr_min
    assert MENUS["v2-be-off"] is m and menu_by_name("v2-be-off") is m
    # 결정 72 대조 러너의 표기와 같은 글자(GLOSSARY §11 `nopedca_be3` / `OFF+BE3`)
    from experiments import cwds_be_nopedca as nb

    assert nb.OFF_BE3 == m.labels[OFF] and parse_off_label(nb.OFF_BE3) == BE_AIFSN_DEFAULT == nb.BE_AIFSN_DEFAULT
    # K = 14 메뉴는 그대로(끔이 없다 — 행동에 ⑦ 키가 없다)
    assert not MENU_V2_BE.has_off and all("pedca_members" not in MENU_V2_BE[i] for i in range(14))


def test_action_shapes_and_round_trips():
    m = MENU_V2_BE_OFF
    off = m[OFF]
    assert off == {"all": ParamAction(edca={"aifsn": {"BE": 3}}), "ap": ParamAction(edca={"aifsn": {"BE": 3}}),
                   "pedca_members": "off"}
    for i in range(14):
        action = m[i]
        assert action["pedca_members"] == "original"
        assert {k: v for k, v in action.items() if k != "pedca_members"} == MENU_V2_BE[i]
    assert m.item_action(OFF) == ParamAction(edca={"aifsn": {"BE": 3}}, pedca_enabled=False)
    back = ActionMenu.from_dict(json.loads(json.dumps(m.to_dict())))
    assert back == m and back.off_indices == (14,)
    for i in range(15):
        for form in (m[i], describe_action(m[i]), m.item_action(i), m.names[i], m.labels[i]):
            assert m.index_of(form) == i, (i, form)
    assert m.pinned().off_indices == (14,) and m.pinned()[OFF] == off


def test_menu_construction_refusals():
    with pytest.raises(ValueError, match="P-EDCA 파라미터를 담지 않는다"):
        ActionMenu([("A", "a2_cw7-7_ds0_p1_q2"),
                    ("OFF", ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"BE": 3}}, pedca_enabled=False))])
    with pytest.raises(ValueError, match="BE AIFSN을 지정해야"):
        ActionMenu([("A", "a2_cw7-7_ds0_p1_q2"), ("OFF", ParamAction(pedca_enabled=False))])
    with pytest.raises(ValueError, match="끔 항목"):
        ActionMenu([("A", ParamAction(pedca=MENU_V2_BE.items[0].pedca, pedca_enabled=True))])
    # 끔은 BE AIFSN을 지정하므로 전 항목이 BE를 지정해야 한다(결정 60의 전부-또는-무)
    with pytest.raises(ValueError, match="모든 항목이 지정"):
        ActionMenu([("A", "a2_cw7-7_ds0_p1_q2"), ("OFF", "nopedca_be3")])
    with pytest.raises(ValueError, match="표준 인코딩"):  # 표준 밖 BE AIFSN(non-AP STA AIFSN ≥ 2 — §10.23.2.4)
        ActionMenu([("A", "a2_cw7-7_ds0_p1_q2_be5"), ("OFF", "nopedca_be1")])


def test_index_of_refuses_forms_of_the_other_menu():
    k15, k14 = MENU_V2_BE_OFF, MENU_V2_BE
    with pytest.raises(ValueError, match="멤버십 키"):
        k15.index_of(k14[0])                                   # K = 14 행동(⑦ 없음)은 K = 15 항목이 아니다
    with pytest.raises(ValueError, match="끔 항목이 없다"):
        k14.index_of(k15[0])
    with pytest.raises(ValueError, match="끔 행동은 P-EDCA"):
        k15.index_of({**k15[0], "pedca_members": "off"})
    with pytest.raises(ValueError, match="여섯 필드"):
        k15.index_of({**k15[OFF], "pedca_members": "original"})
    with pytest.raises(ValueError, match="멤버십을 담고"):
        k14.index_of(ParamAction(edca={"aifsn": {"BE": 3}}, pedca_enabled=False))


# ======================================================================
# 2. env ⑦
# ======================================================================
def _members(env):
    return sorted(s.id for s in env.sim.stations if not s.is_ap and s.pedca_enabled)


def test_off_and_original_restore_exactly_the_build_time_members():
    env = _env(sim_time_us=200_000)
    assert sorted(env.original_pedca_members) == list(range(1, NUM_VO + 1)) == _members(env)
    r = env.step(MENU_V2_BE_OFF[OFF])
    assert _members(env) == [] and r.observation.num_pedca == 0
    assert r.info["pedca_members"] == {"set": "off", "members": [], "original": list(range(1, 7)),
                                       "changed": list(range(1, 7))}
    assert r.info["params"]["pedca_members"] == "off"
    r = env.step(MENU_V2_BE_OFF[5])
    # BE STA 7·8은 멤버가 되지 않는다 — BSS 범위 pedca_enabled=True(모든 non-AP STA)와 다르다.
    assert _members(env) == list(range(1, 7)) and r.observation.num_pedca == 6
    assert r.info["pedca_members"]["changed"] == list(range(1, 7)) and r.info["pedca_members"]["set"] == "original"
    assert MENU_V2_BE_OFF.applied_problems(5, r.info) == []
    assert MENU_V2_BE_OFF.live_problems(5, env.sim, env.original_pedca_members) == []


def test_original_when_already_original_touches_nothing(monkeypatch):
    env = _env(sim_time_us=150_000)
    calls = []
    real = env.sim._set_pedca_membership
    monkeypatch.setattr(env.sim, "_set_pedca_membership", lambda sta, on: (calls.append((sta.id, on)), real(sta, on)))
    r = env.step(MENU_V2_BE_OFF[3])
    assert calls == [] and r.info["pedca_members"]["changed"] == []
    env.step(MENU_V2_BE_OFF[OFF])
    assert calls == [(i, False) for i in range(1, 7)]   # 시뮬레이터 STA 순서
    calls.clear()
    env.step(MENU_V2_BE_OFF[OFF])                         # 이미 꺼져 있으면 다시 부르지 않는다
    assert calls == []


def test_member_key_refusals_apply_nothing():
    env = _env(sim_time_us=150_000)
    be_before = env.sim.bss[0].edca.aifsn["BE"]
    bad = [
        {**MENU_V2_BE_OFF[7], "pedca_members": "on"},
        {**MENU_V2_BE_OFF[7], "pedca_members": True},
        {"all": ParamAction(edca={"aifsn": {"BE": 5}}, pedca_enabled=False), "pedca_members": "original"},
        {"all": ParamAction(edca={"aifsn": {"BE": 5}}), "sta": {7: ParamAction(pedca_enabled=True)},
         "pedca_members": "off"},
    ]
    for action in bad:
        with pytest.raises(ValueError, match="pedca_members"):
            env.step(action)
        assert env.sim.bss[0].edca.aifsn["BE"] == be_before and _members(env) == list(range(1, 7))
    # describe_action은 ⑦ 키를 그대로 싣는다(하네스 결정 로그)
    assert describe_action(MENU_V2_BE_OFF[OFF])["pedca_members"] == "off"
    assert describe_action(MENU_V2_BE_OFF[0])["kind"] == "scoped"


def test_applied_problems_catch_membership_mismatches():
    env = _env(sim_time_us=150_000)
    r = env.step(MENU_V2_BE_OFF[OFF])
    assert MENU_V2_BE_OFF.applied_problems(OFF, r.info) == []
    assert any("멤버십 행동" in p or "멤버" in p for p in MENU_V2_BE_OFF.applied_problems(0, r.info))
    info = copy.deepcopy(r.info)
    info["pedca_members"]["members"] = [1]
    assert MENU_V2_BE_OFF.applied_problems(OFF, info)
    del info["pedca_members"]
    assert MENU_V2_BE_OFF.applied_problems(OFF, info)
    # 실효 값: 끔이면 non-AP STA 전원이 멤버가 아니다
    assert MENU_V2_BE_OFF.live_problems(OFF, env.sim) == []
    env.sim.non_ap_stations[2].pedca_enabled = True
    assert MENU_V2_BE_OFF.live_problems(OFF, env.sim)


# ======================================================================
# 3·4. 경계 — 끔 = 결정 72 대조 행동(비트 동일) + 모델링 가정
# ======================================================================
def _run_to(env, predicate, limit_us=250_000):
    """틱 단위로 돌려 `predicate(sim)`가 참인 첫 시각에 멈춘다(그 시각의 틱은 아직 돌지 않았다)."""
    sim = env.sim
    while sim.clock < limit_us:
        found = predicate(sim)
        if found is not None:
            return found
        sim.run_until(sim.clock + 1)
    pytest.fail("이 설정에서 찾는 상태가 나오지 않았다")


def _contending(sim):
    return next((s for s in sim.non_ap_stations if s.pedca.contending and s.txop is None), None)


def _ds_on_air(sim):
    return next((s for s in sim.non_ap_stations
                 if s.pedca.contending and s.txop is None and s._self_transmitting(sim.clock)), None)


def _pedca_txop(sim):
    return next((s for s in sim.non_ap_stations if s.txop is not None and s.txop.via_pedca), None)


@pytest.mark.parametrize("moment", [_contending, _ds_on_air, _pedca_txop], ids=["contending", "ds-cts-on-air", "pedca-txop"])
def test_off_equals_the_decision72_action_at_the_boundary(moment):
    """같은 seed의 두 실행을 같은 경계 시각까지 돌리고, 한쪽은 메뉴 끔(⑦ "off"), 다른 쪽은 결정 72 대조의 행동을 걸어 50 ms를 더 돈다."""
    out = []
    for action in (MENU_V2_BE_OFF[OFF], _nopedca_action()):
        env = _env(sim_time_us=300_000)
        _run_to(env, moment)
        at = env.sim.clock
        env._apply_action(action)
        env.sim.run_until(at + 50_000)
        out.append((at, _payload(env.sim)))
    assert out[0] == out[1]


def test_off_mid_short_contention_ends_it_and_keeps_penalty_state():
    env = _env(sim_time_us=300_000)
    sta = _run_to(env, _contending)
    others = {s.id: (s.pedca.psrc, s.pedca.suppressed_until, s.edcafs["VO"].qsrc, len(s.edcafs["VO"].queue),
                     s.edcafs["BE"].backoff, len(s.edcafs["BE"].queue)) for s in env.sim.stations}
    env._apply_action(MENU_V2_BE_OFF[OFF])
    assert not sta.pedca_enabled and not sta.pedca.contending and sta.pedca.saved_edca is None and sta.pedca.ds_slot is None
    assert not any(sta.edcafs[ac].suspended for ac in ("VI", "BE", "BK"))
    vo = sta.edcafs["VO"]
    assert (vo.aifsn, vo.cwmin, vo.cwmax) == (sta.edca_params.aifsn["VO"], sta.edca_params.cwmin["VO"],
                                             sta.edca_params.cwmax["VO"])
    # PSRC·억제 타이머·QSRC·큐는 그대로(끔·켬으로 PSRC 상한을 우회할 수 없다 — STANDARD-NOTES §8.1).
    # BE 백오프는 short contention 동안 정지돼 있던 STA만 그대로 재개된다(값 불변).
    after = {s.id: (s.pedca.psrc, s.pedca.suppressed_until, s.edcafs["VO"].qsrc, len(s.edcafs["VO"].queue),
                    s.edcafs["BE"].backoff, len(s.edcafs["BE"].queue)) for s in env.sim.stations}
    assert after == others
    env._apply_action(MENU_V2_BE_OFF[0])   # 바로 켬 — 원래 멤버만, 펜널티 상태 그대로
    assert _members(env) == list(range(1, 7))
    assert {s.id: (s.pedca.psrc, s.pedca.suppressed_until, s.edcafs["VO"].qsrc) for s in env.sim.stations} == {
        k: v[:3] for k, v in others.items()}


def test_a_ds_cts_on_air_at_off_is_received_as_a_plain_nav():
    env = _env(sim_time_us=300_000)
    sender = _run_to(env, _ds_on_air)
    psrc = sender.pedca.psrc
    env._apply_action(MENU_V2_BE_OFF[OFF])
    end = sender._tx_busy_until
    ds_total = sum(s.pedca.ds_transmitted for s in env.sim.stations)
    env.sim.run_until(end + 200)
    # 다른 STA는 멤버가 아니어서 합류하지 않는다(그 DS-CTS의 Duration으로 NAV만 건다) — short contention 0, 새 DS-CTS 0.
    assert not any(s.pedca.contending for s in env.sim.stations)
    assert sum(s.pedca.ds_transmitted for s in env.sim.stations) == ds_total
    assert any(s.nav_until >= end for s in env.sim.stations if s is not sender and not s.is_ap)
    assert sender.pedca.psrc == psrc   # 이미 보낸 DS-CTS의 PSRC 증가는 남는다


def test_off_mid_pedca_txop_defers_cleanup_to_the_txop_end_and_on_restores_members():
    env = _env(sim_time_us=300_000)
    sta = _run_to(env, _pedca_txop)
    env._apply_action(MENU_V2_BE_OFF[OFF])
    assert not sta.pedca_enabled and sta.pedca.contending and sta.txop is not None   # TXOP은 끝까지 간다
    txops = sum(s.pedca_txops for s in env.sim.stations)
    while sta.txop is not None:
        env.sim.run_until(env.sim.clock + 1)
    assert not sta.pedca.contending and sta.pedca.saved_edca is None
    env.sim.run_until(env.sim.clock + 20_000)
    assert sum(s.pedca_txops for s in env.sim.stations) == txops   # 끔 뒤 새 P-EDCA TXOP 0
    env._apply_action(MENU_V2_BE_OFF[1])
    assert _members(env) == list(range(1, 7))


# ======================================================================
# 5. 한 실행 안의 끔 → 켬 → 끔 (결정 72의 점검 성질)
# ======================================================================
class _SequencePolicy:
    """창마다 정해 둔 메뉴 인덱스를 내는 시험용 정책."""

    def __init__(self, menu, indices):
        self.menu, self.indices, self.k = menu, list(indices), 0
        self.last_rationale = None

    def select(self, obs):
        index = self.indices[min(self.k, len(self.indices) - 1)]
        self.k += 1
        self.last_rationale = f"{self.menu.name_of(index)} seq"
        return self.menu[index]


def _scenario(episode_us):
    return s1_intel(NUM_STA, MSDU, episode_us=episode_us, window_us=WINDOW_US, warmup_windows=1, num_vo=NUM_VO)


def _episode(menu, indices, episode_us, seed=3, keep=None):
    spec = PolicySpec(f"seq-{len(menu)}", functools.partial(_SequencePolicy, menu, indices), enforce_standard_actions=True)
    holder = {}

    def inspect(env, policy):
        holder["payload"] = _payload(env.sim)
        holder["original"] = env.original_pedca_members

    ep = run_episode(_scenario(episode_us), spec, seed, inspect=inspect)
    return ep, holder


def test_off_on_off_in_one_run_keeps_pedca_silent_while_off():
    m = MENU_V2_BE_OFF
    seq = [0, 0, OFF, OFF, 9, 2, 2, OFF, OFF, 1]           # M1 · OFF · M3-be5 · M3 · OFF · M2
    ep, holder = _episode(m, seq, episode_us=WINDOW_US * (len(seq) + 1))
    decided = [d for d in ep.decisions if d["decided"]]
    nxt = [d["obs"] for d in decided[1:]] + [ep.final_obs]
    assert ep.kpi["rejections"] == 0
    ds_on = 0
    for d, after, index in zip(decided, nxt, seq):
        assert m.applied_problems(index, d["info"]) == []
        assert d["info"]["pedca_members"]["original"] == sorted(holder["original"]) == list(range(1, 7))
        if m.is_off(index):
            # 결정 72 점검 성질: 끔이 걸린 창에는 DS-CTS 송신·P-EDCA 멤버가 0이다.
            assert after["ds_transmitted"] == 0 and after["num_pedca"] == 0
            assert d["info"]["pedca_members"]["members"] == []
        else:
            assert after["num_pedca"] == 6 and d["info"]["pedca_members"]["members"] == list(range(1, 7))
            ds_on += after["ds_transmitted"]
        assert d["info"]["bss_params"][0]["aifsn"]["BE"] == m.items[index].be_aifsn
    assert ds_on > 0   # 켬 창에서는 DS-CTS가 다시 나간다(재활성 경로)
    # 전이로도 같은 인덱스(학습 자료의 행동 = 고른 항목)
    assert [t.action for t in transitions_from_records(ep.decisions, ep.final_obs, m, feature_set="v1")] == seq


# ======================================================================
# 6. 끔을 고르지 않으면 K = 15 = K = 14 (비트 동일)
# ======================================================================
def _strip_members(info):
    info = copy.deepcopy(info)
    info.pop("pedca_members", None)
    if isinstance(info.get("params"), dict):
        info["params"].pop("pedca_members", None)
    return info


def test_k15_without_off_is_bit_identical_to_k14():
    seq = [0, 7, 7, 3, 12, 5, 0, 13]                         # BE 3 ↔ 5 전환 포함, 끔 없음
    episode_us = WINDOW_US * (len(seq) + 1)
    ep14, h14 = _episode(MENU_V2_BE, seq, episode_us)
    ep15, h15 = _episode(MENU_V2_BE_OFF, seq, episode_us)
    assert ep14.fingerprint == ep15.fingerprint and h14["payload"] == h15["payload"]   # 전 RNG 스트림 최종 상태까지
    assert ep14.final_obs == ep15.final_obs
    assert {k: v for k, v in ep14.kpi.items() if k not in TIMING_KPI_KEYS} == {
        k: v for k, v in ep15.kpi.items() if k not in TIMING_KPI_KEYS}
    for a, b in zip(ep14.decisions, ep15.decisions):
        for key in ("obs", "reward", "start_us", "end_us", "applied", "rejection"):
            assert a[key] == b[key], key
        assert {k: v for k, v in a["window_kpi"].items() if k not in TIMING_KPI_KEYS} == {
            k: v for k, v in b["window_kpi"].items() if k not in TIMING_KPI_KEYS}
        if b["decided"]:
            assert b["info"]["pedca_members"]["changed"] == []   # 멤버십을 한 번도 건드리지 않았다
            assert _strip_members(a["info"]) == _strip_members(b["info"])
            assert {k: v for k, v in b["action"].items() if k != "pedca_members"} == a["action"]
    t14 = transitions_from_records(ep14.decisions, ep14.final_obs, MENU_V2_BE, feature_set="v1")
    t15 = transitions_from_records(ep15.decisions, ep15.final_obs, MENU_V2_BE_OFF, feature_set="v1")
    assert [(t.features, t.action, t.reward, t.next_features) for t in t14] == [
        (t.features, t.action, t.reward, t.next_features) for t in t15]
