"""메뉴 v2(`MENU_V2`, K = 7 — 결정 45·46·56)와 메뉴 v2 × EDCA BE AIFSN(`MENU_V2_BE`, K = 14 — 결정 60).

1. 정의 — 항목·이름·인덱스 순서(자리 이름 M1–M8, M5 없음, 인덱스 0..6)·기본 항목·strict 검증. `MENU_K8`은 그대로.
2. BE 메뉴 — BE 3·5 변형의 구별되는 이름·표기·인덱스, 직렬화 왕복, `index_of`의 모든 형태, 섞인 메뉴 거부.
3. 적용 경로 — strict 하네스에서 14개 전부 거부 0·창마다 실효 값 일치(STA·AP), 에피소드 중 BE 3 → 5 → 3 전환에서
   STA와 AP가 함께 바뀌고 되돌아오며 VO/VI/BK AIFSN·CW·TXOP·lifetime·P-EDCA는 새지 않는다(AP 자기 뷰가 있는 1144r1
   설정과 AP가 BSS 뷰를 공유하는 축약형 설정 둘 다).
4. CWds 2 항목(M1·M2)이 메뉴 경로로 STA마다 걸리고 `dsr_min`은 0 — 기준 설정이 `dsr_min`을 바꿀 수 있으면 `.pinned()`.
"""

from __future__ import annotations

import functools
import json
from dataclasses import replace

import pytest

from pedca_sim.agent import MENU_K8, ActionMenu, PedcaEnv
from pedca_sim.agent.menu import (
    BE_AIFSN_AGILE,
    BE_AIFSN_DEFAULT,
    MENU_V2,
    MENU_V2_BE,
    MENUS,
    combo_label,
    menu_by_name,
    menu_label,
    parse_menu_label,
)
from pedca_sim.agent.types import ParamAction
from pedca_sim.config import AgileMode, EdcaConfig, SimConfig
from pedca_sim.harness import PolicySpec, describe_action, run_episode, s1_intel
from pedca_sim.harness.spec import s3_static_intel
from pedca_sim.scenarios import intel_1144_config

#: RESULTS-cwds-screen-2026-11-05 §2 표 — 자리 이름과 조합 (M5는 빈자리).
MENU_V2_TABLE = (
    ("M1", "a2_cw7-7_ds2_p1_q2"),
    ("M2", "a2_cw3-7_ds2_p4_q1"),
    ("M3", "a2_cw1-3_ds0_p4_q1"),
    ("M4", "a2_cw7-7_ds0_p1_q2"),
    ("M6", "a2_cw3-7_ds0_p4_q1"),
    ("M7", "a2_cw1-3_ds0_p4_q2"),
    ("M8", "a2_cw7-7_ds0_p4_q1"),
)
EDCA_FIELDS = ("aifsn", "cwmin", "cwmax", "txop_limit", "msdu_lifetime_us", "txop_limit_random")


# ======================================================================
# 1. 정의
# ======================================================================
def test_menu_v2_is_the_screen_result_with_slot_names_and_contiguous_indices():
    assert len(MENU_V2) == 7
    assert tuple(zip(MENU_V2.names, MENU_V2.labels)) == MENU_V2_TABLE
    assert "M5" not in MENU_V2.names
    assert [MENU_V2.index_of(n) for n in ("M6", "M7", "M8")] == [4, 5, 6]  # 인덱스 ≠ 자리 번호 − 1
    assert MENU_V2.default_name == "M4" and MENU_V2.default_index == 3
    assert MENU_V2.strict and not MENU_V2.pins_dsr_min and not MENU_V2.sets_be_aifsn
    for i, item in enumerate(MENU_V2.items):
        action = MENU_V2[i]
        assert isinstance(action, ParamAction) and action.edca == {}
        assert action.validate(strict=True) == []  # 표준 인코딩 안
        assert "dsr_min" not in action.pedca and item.pedca["aifsn"] == 2
    assert [MENU_V2[n].pedca["cwds"] for n in ("M1", "M2")] == [2, 2]
    # 메뉴 v1은 그대로다(이전 결과 재현) — 같은 이름이 다른 조합인 자리.
    assert MENU_K8.labels[0] == "a2_cw1-3_ds0_p2_q1" and MENU_K8.label_of(7) == "a2_cw1-3_ds0_p1_q1"
    assert MENU_K8.label_of(MENU_K8.index_of("M8")) != MENU_V2.label_of(MENU_V2.index_of("M8"))
    # 결정 83(2026-11-06)이 "v2-be-off"(K = 15, `tests/test_menu_off.py`)를 더했다 — 앞의 셋은 그대로다. 결정 135 ①(2026-11-23)이
    # 메뉴 v3 셋(K = 6·12·13, `tests/test_menu_v3.py`)을 더했다 — 메뉴 v2 셋은 그대로다(13 µs 재현).
    assert {k: v for k, v in MENUS.items() if not k.startswith("v3")} == {
        "k8": MENU_K8, "v2": MENU_V2, "v2-be": MENU_V2_BE, "v2-be-off": MENUS["v2-be-off"]}
    assert set(MENUS) == {"k8", "v2", "v2-be", "v2-be-off", "v3", "v3-be", "v3-be-off"}
    assert menu_by_name("v2") is MENU_V2
    with pytest.raises(ValueError, match="메뉴 이름"):
        menu_by_name("v9")


def test_be_values_come_from_the_code_sources():
    assert BE_AIFSN_DEFAULT == EdcaConfig().aifsn["BE"] == 3
    for mode in (AgileMode.HIGH, AgileMode.LOW):
        cfg = SimConfig(agile_mode=mode)
        cfg.apply_agile_mode()
        assert cfg.edca.aifsn["BE"] == BE_AIFSN_AGILE == 5  # AGILE 논문 Table 2


def test_menu_v2_be_has_fourteen_distinct_items():
    assert len(MENU_V2_BE) == 14 and MENU_V2_BE.sets_be_aifsn and MENU_V2_BE.strict
    assert MENU_V2_BE.labels[:7] == MENU_V2.labels and MENU_V2_BE.names[:7] == MENU_V2.names
    assert MENU_V2_BE.labels[7:] == tuple(f"{lab}_be5" for lab in MENU_V2.labels)
    assert MENU_V2_BE.names[7:] == tuple(f"{n}-be5" for n in MENU_V2.names)
    assert len(set(MENU_V2_BE.labels)) == len(set(n.casefold() for n in MENU_V2_BE.names)) == 14
    assert MENU_V2_BE.default_name == "M4"
    for i, item in enumerate(MENU_V2_BE.items):
        assert item.be_aifsn == (3 if i < 7 else 5)
        assert item.pedca == MENU_V2.items[i % 7].pedca  # i와 i+7은 같은 P-EDCA 조합
        assert MENU_V2_BE.item_action(i).validate(strict=True) == []
    assert MENU_V2_BE.index_of("a2_cw7-7_ds0_p1_q2") != MENU_V2_BE.index_of("a2_cw7-7_ds0_p1_q2_be5")


def test_menu_labels_with_be_round_trip():
    pedca = MENU_V2.items[0].pedca
    assert menu_label(pedca) == menu_label(pedca, 3) == combo_label(pedca)
    assert menu_label(pedca, 5) == combo_label(pedca) + "_be5"
    assert parse_menu_label(combo_label(pedca) + "_be5") == (pedca, 5)
    assert parse_menu_label(combo_label(pedca)) == (pedca, None)
    with pytest.raises(ValueError, match="꼬리 없이"):
        parse_menu_label(combo_label(pedca) + "_be3")


def test_menu_v2_be_actions_reach_sta_and_ap_and_round_trip_every_form():
    for i in range(14):
        action = MENU_V2_BE[i]
        be = 3 if i < 7 else 5
        assert set(action) == {"all", "ap"}
        assert action["all"].edca == {"aifsn": {"BE": be}} and action["ap"].edca == {"aifsn": {"BE": be}}
        assert action["ap"].pedca == {} and action["all"].pedca == MENU_V2_BE.items[i].pedca
        logged = describe_action(action)
        assert logged["kind"] == "scoped" and set(logged) == {"kind", "all", "ap"}
        for form in (action, logged, json.loads(json.dumps(logged)), MENU_V2_BE.names[i], MENU_V2_BE.labels[i],
                     MENU_V2_BE.item_action(i), {"pedca": MENU_V2_BE.items[i].pedca, "edca": {"aifsn": {"BE": be}}}):
            assert MENU_V2_BE.index_of(form) == i
    # 직렬화 왕복 — BE 3·5 변형이 같은 P-EDCA여도 갈라진 채 돌아온다.
    data = json.loads(json.dumps(MENU_V2_BE.to_dict()))
    assert [e.get("edca_be_aifsn") for e in data["items"]] == [3] * 7 + [5] * 7
    again = ActionMenu.from_dict(data)
    assert again == MENU_V2_BE and again.labels == MENU_V2_BE.labels and again.sets_be_aifsn
    assert "edca_be_aifsn" not in json.dumps(MENU_V2.to_dict())  # 다른 메뉴의 dict 모양은 그대로
    pinned = MENU_V2_BE.pinned()
    assert pinned.labels == MENU_V2_BE.labels and pinned[8]["all"].pedca["dsr_min"] == 0


@pytest.mark.parametrize("params, match", [
    ("a2_cw7-7_ds0_p1_q2", None),  # 표기는 BE 3 항목
    (ParamAction(pedca=MENU_V2.items[3].pedca), "BE 없는"),  # BE 메뉴에 BE 없는 행동
    ({"all": ParamAction(pedca=MENU_V2.items[3].pedca, edca={"aifsn": {"BE": 5}})}, "AP 부분"),
    ({"all": ParamAction(pedca=MENU_V2.items[3].pedca, edca={"aifsn": {"BE": 5}}),
      "ap": ParamAction(edca={"aifsn": {"BE": 3}})}, "다르다"),
    ({"all": ParamAction(pedca=MENU_V2.items[3].pedca, edca={"aifsn": {"BE": 5, "VO": 2}}),
      "ap": ParamAction(edca={"aifsn": {"BE": 5}})}, "BE AIFSN 하나"),
    ({"all": ParamAction(pedca=MENU_V2.items[3].pedca, edca={"aifsn": {"BE": 7}}),
      "ap": ParamAction(edca={"aifsn": {"BE": 7}})}, "메뉴에 없다"),
])
def test_index_of_refuses_what_is_not_a_be_menu_item(params, match):
    if match is None:
        assert MENU_V2_BE.index_of(params) == 3
        return
    with pytest.raises(ValueError, match=match):
        MENU_V2_BE.index_of(params)


def test_plain_menus_refuse_be_actions_and_mixed_menus_are_refused():
    with pytest.raises(ValueError, match="EDCA BE AIFSN을 담은"):
        MENU_V2.index_of(MENU_V2_BE.item_action(10))
    with pytest.raises(ValueError, match="모든 항목이 지정"):
        ActionMenu([("A", "a2_cw7-7_ds0_p1_q2"), ("B", "a2_cw7-7_ds0_p1_q2_be5")])
    with pytest.raises(ValueError, match="EDCA"):
        ActionMenu([("A", ParamAction(pedca=MENU_V2.items[0].pedca, edca={"cwmin": {"BE": 15}}))])
    with pytest.raises(ValueError, match="표준"):  # EDCA AIFSN 1 — §10.23.2.4 non-AP 2 이상
        ActionMenu([("A", ParamAction(pedca=MENU_V2.items[0].pedca, edca={"aifsn": {"BE": 1}}))])


# ======================================================================
# 3. 적용 경로 — strict 하네스·env
# ======================================================================
TINY = s1_intel(4, episode_us=800_000, window_us=50_000, warmup_windows=1)


class CycleMenu:
    """창마다 메뉴 항목을 차례로 낸다(인덱스 순서 `order`)."""

    def __init__(self, menu, order=None) -> None:
        self.menu = menu
        self.order = list(order if order is not None else range(len(menu)))
        self.i = 0

    def select(self, obs):
        action = self.menu[self.order[self.i % len(self.order)]]
        self.i += 1
        return action


@pytest.mark.parametrize("menu", [MENU_V2, MENU_V2_BE], ids=["v2", "v2-be"])
def test_every_item_is_accepted_by_the_strict_harness_and_is_the_effective_value(menu):
    finals = {}
    ep = run_episode(TINY, PolicySpec("cycle", functools.partial(CycleMenu, menu), enforce_standard_actions=True), 3,
                     inspect=lambda env, policy: finals.update(problems=menu.live_problems(
                         (policy.order[(policy.i - 1) % len(policy.order)]), env.sim)))
    assert ep.kpi["rejections"] == 0 and ep.kpi["actions_applied"] == ep.kpi["decisions"] == 15
    for k, record in enumerate(ep.decisions[1:]):
        index = k % len(menu)
        assert menu.index_of(record["action"]) == index
        assert menu.applied_problems(index, record["info"]) == []
        assert combo_label(record["info"]["bss_params"][0]["pedca"]) == combo_label(menu.items[index].pedca)
    assert finals["problems"] == []


def _edca_view(edca) -> dict:
    return {name: dict(getattr(edca, name)) for name in EDCA_FIELDS}


def _everyone(env) -> dict:
    """노드마다 EDCA 뷰 전체 + EDCAF 캐시(AIFSN·CW) + P-EDCA 뷰."""
    out = {}
    for sta in env.sim.stations:
        out[sta.id] = dict(
            edca=_edca_view(sta.edca_params),
            cache={ac: (f.aifsn, f.cwmin, f.cwmax) for ac, f in sta.edcafs.items()},
            pedca={k: getattr(sta.pedca_params, k) for k in
                   ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold", "dsr_min")},
            is_ap=sta.is_ap,
        )
    return out


def _without_be(state: dict) -> dict:
    """BE AIFSN만 지운 사본 — 나머지가 그대로인지 비교하려고."""
    out = json.loads(json.dumps(state, default=str))
    for node in out.values():
        node["edca"]["aifsn"].pop("BE")
        node["cache"].pop("BE")
    return out


@pytest.mark.parametrize("config_kind", ["1144r1-ap-edca", "shorthand"])
def test_be_switch_3_to_5_to_3_moves_stas_and_ap_together_and_leaks_nowhere(config_kind):
    """에피소드 중 M4 → M4-be5 → M4-be5 → M4 → M8-be5 → M8. STA·AP의 BE AIFSN(뷰와 EDCAF가 실제로 쓰는 값)이 창마다
    항목과 같고, 5에서 3으로 돌아오면 AP까지 3이다. VO/VI/BK AIFSN·CWmin·CWmax·TXOP·lifetime·P-EDCA는 BE 전환으로 바뀌지
    않는다(P-EDCA는 항목의 조합만큼만). 1144r1(AP가 `ap_edca` 자기 뷰)과 축약형(AP가 BSS 뷰 공유) 둘 다."""
    if config_kind == "shorthand":
        config = SimConfig(num_sta=4, num_pedca=2, sim_time=400_000, seed=2)
    else:
        config = intel_1144_config(4, 160, pedca=True, seed=2, sim_time_us=400_000)
    env = PedcaEnv(config, window_us=50_000, enforce_standard_actions=True)
    env.reset(2)
    ap_ids = [s.id for s in env.sim.stations if s.is_ap]
    assert ap_ids == [0]
    if config_kind == "1144r1-ap-edca":
        assert env.sim.stations[0].edca_params is env.sim.bss[0].ap_edca  # AP는 BSS 범위 행동이 닿지 않는 자기 뷰
    before = _everyone(env)
    order = ["M4", "M4-be5", "M4-be5", "M4", "M8-be5", "M8"]
    previous = before
    for name in order:
        index = MENU_V2_BE.index_of(name)
        result = env.step(MENU_V2_BE[index])
        be = MENU_V2_BE.items[index].be_aifsn
        assert MENU_V2_BE.applied_problems(index, result.info) == []
        assert MENU_V2_BE.live_problems(index, env.sim) == []
        now = _everyone(env)
        for node in now.values():
            assert node["edca"]["aifsn"]["BE"] == be and node["cache"]["BE"][0] == be
        # BE AIFSN 말고는 직전과 같다(P-EDCA는 항목이 바꾼 만큼 — M4·M8 사이의 PSRC·QSRC).
        a, b = _without_be(previous), _without_be(now)
        for node_id in a:
            assert a[node_id]["edca"] == b[node_id]["edca"]
            assert a[node_id]["cache"] == b[node_id]["cache"] or not now[node_id]["is_ap"] and (
                # VO EDCAF는 short contention 중이면 P-EDCA 값으로 바뀌어 있다(§37.2.2 ¶2) — VO 칸만 그 예외
                {k: v for k, v in a[node_id]["cache"].items() if k != "VO"}
                == {k: v for k, v in b[node_id]["cache"].items() if k != "VO"})
        expected_pedca = MENU_V2_BE.items[index].pedca
        for node in now.values():
            if not node["is_ap"]:
                assert {k: node["pedca"][k] for k in expected_pedca} == expected_pedca and node["pedca"]["dsr_min"] == 0
        previous = now
    # 마지막(M8, BE 3) 뒤 — STA·AP 모두 BE 3, 그 밖의 EDCA는 에피소드 시작 때와 같다.
    final = _everyone(env)
    for node_id, node in final.items():
        assert node["edca"]["aifsn"]["BE"] == 3
        assert node["edca"] == before[node_id]["edca"]


def test_info_check_catches_an_ap_that_did_not_follow():
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=2, sim_time_us=200_000), window_us=50_000,
                   enforce_standard_actions=True)
    env.reset(2)
    index = MENU_V2_BE.index_of("M3-be5")
    # AP 부분 없이 STA만 바꾼 행동 — 1144r1의 AP는 자기 뷰라 BE 3에 남는다.
    result = env.step(ParamAction(pedca=MENU_V2_BE.items[index].pedca, edca={"aifsn": {"BE": 5}}))
    assert env.sim.stations[0].edca_params.aifsn["BE"] == 3
    assert MENU_V2_BE.live_problems(index, env.sim) == ["AP 0: EDCA AIFSN[BE] 뷰 3 · EDCAF 3 ≠ 5"]
    assert any("AP 부분" in p for p in MENU_V2_BE.applied_problems(index, result.info))
    doctored = json.loads(json.dumps(env.step(MENU_V2_BE[index]).info))
    assert MENU_V2_BE.applied_problems(index, doctored) == []
    doctored["sta_params"][0]["edca"]["aifsn"]["BE"] = 3
    assert MENU_V2_BE.applied_problems(index, doctored) == ["AP 0: EDCA AIFSN[BE] = 3 ≠ 5"]


@pytest.mark.parametrize("scenario", [
    s1_intel(8, episode_us=300_000, window_us=50_000, warmup_windows=1),
    s3_static_intel(4, 12, 16000, episode_us=300_000, window_us=50_000, warmup_windows=1),
], ids=["s1-8-160B", "s3-vo4-be12-16000B"])
def test_be3_items_are_exactly_menu_v2(scenario):
    """`MENU_V2_BE`의 BE 3 항목(인덱스 0..6)은 `MENU_V2`와 **같은 실행**이다 — BE 3이 STA·AP의 원래 값이라 AP 뷰를 떼어 내고
    BE 3을 다시 써도 궤적이 바뀌지 않는다(지문). BE 5 항목만이 새 행동이다(적대적 검증 2026-11-05 — AP 하향 BE가 있는 S3 포함)."""
    order = [3, 0, 1, 2, 4, 5, 6, 0]
    plain = run_episode(scenario, PolicySpec("v2", functools.partial(CycleMenu, MENU_V2, order),
                                             enforce_standard_actions=True), 4)
    be3 = run_episode(scenario, PolicySpec("v2-be3", functools.partial(CycleMenu, MENU_V2_BE, order),
                                           enforce_standard_actions=True), 4)
    assert plain.kpi["rejections"] == be3.kpi["rejections"] == 0
    assert plain.fingerprint == be3.fingerprint


@pytest.mark.parametrize("config_kind", ["1144r1-ap-edca", "shorthand"])
def test_a_broken_ap_part_is_caught_and_be5_does_not_survive_reset(config_kind):
    """AP 부분이 STA 부분과 다른 범위 지정 행동(STA BE 5 · AP BE 3)은 `applied_problems`(결정 로그)·`live_problems`(시뮬레이터)가
    둘 다 잡고 `index_of`는 메뉴 항목으로 받지 않는다 — AP가 BSS 뷰를 공유하던 축약형도 같다. 또 BE 5로 끝난 에피소드 뒤
    `reset()`은 STA·AP를 BE 3으로 되돌리고 기준 설정(BSS·`ap_edca`)을 건드리지 않는다(에피소드 격리)."""
    if config_kind == "shorthand":
        config = SimConfig(num_sta=4, num_pedca=2, sim_time=150_000, seed=2)
    else:
        config = intel_1144_config(4, 160, pedca=True, seed=2, sim_time_us=150_000)
    env = PedcaEnv(config, window_us=50_000, enforce_standard_actions=True)
    env.reset(2)
    index = MENU_V2_BE.index_of("M4-be5")
    env.step(MENU_V2_BE[index])
    assert {(s.edca_params.aifsn["BE"], s.edcafs["BE"].aifsn) for s in env.sim.stations} == {(5, 5)}
    broken = {"all": MENU_V2_BE.item_action(index), "ap": ParamAction(edca={"aifsn": {"BE": 3}})}
    info = json.loads(json.dumps(env.step(broken).info, default=str))
    assert MENU_V2_BE.applied_problems(index, info) == ["AP 0: EDCA AIFSN[BE] = 3 ≠ 5"]
    assert MENU_V2_BE.live_problems(index, env.sim) == ["AP 0: EDCA AIFSN[BE] 뷰 3 · EDCAF 3 ≠ 5"]
    with pytest.raises(ValueError, match="AP 부분"):
        MENU_V2_BE.index_of(broken)
    env.step(MENU_V2_BE[index])  # 다시 BE 5로 끝낸다
    env.reset(3)
    assert {(s.edca_params.aifsn["BE"], s.edcafs["BE"].aifsn) for s in env.sim.stations} == {(3, 3)}
    assert config.edca.aifsn["BE"] == 3
    assert all(b.edca.aifsn["BE"] == 3 and (b.ap_edca is None or b.ap_edca.aifsn["BE"] == 3)
               for b in (config.bss or []))


def test_scoped_all_and_ap_keys_are_all_or_nothing():
    env = PedcaEnv(intel_1144_config(4, 160, pedca=True, seed=2, sim_time_us=200_000), window_us=50_000,
                   enforce_standard_actions=True)
    env.reset(2)
    snapshot = _everyone(env)
    bad = {"all": ParamAction(pedca=MENU_V2.items[0].pedca, edca={"aifsn": {"BE": 5}}),
           "ap": ParamAction(edca={"aifsn": {"BE": 1}})}  # AP 부분이 표준 밖 — 전부 거부
    with pytest.raises(ValueError):
        env.step(bad)
    assert _everyone(env) == snapshot
    with pytest.raises(ValueError, match="함께 줄 수 없다"):
        env.step({"all": ParamAction(pedca={"cwds": 1}), "bss": {0: ParamAction(pedca={"cwds": 1})}})
    with pytest.raises(ValueError, match="ParamAction"):
        env.step({"ap": {"aifsn": 5}})
    assert _everyone(env) == snapshot


# ======================================================================
# 4. CWds 2 항목과 dsr_min
# ======================================================================
def test_cwds2_items_reach_every_sta_and_dsr_min_stays_standard():
    env = PedcaEnv(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=300_000), window_us=50_000,
                   enforce_standard_actions=True)
    env.reset(1)
    for name in ("M1", "M2", "M4", "M2"):
        index = MENU_V2.index_of(name)
        result = env.step(MENU_V2[index])
        assert MENU_V2.applied_problems(index, result.info) == [] and MENU_V2.live_problems(index, env.sim) == []
        cwds = MENU_V2.items[index].pedca["cwds"]
        for sta in env.sim.stations:
            if not sta.is_ap:
                assert sta.pedca_params.cwds == cwds and sta.pedca_params.dsr_min == 0
                if sta.pedca.ds_slot is not None:  # 앞 항목에서 뽑힌 슬롯이 남아 있을 수 있다 — 메뉴의 CWds 최대(2) 안
                    assert 0 <= sta.pedca.ds_slot <= 2


def test_a_run_whose_base_moves_dsr_min_needs_the_pinned_menu():
    """기준 설정이 `dsr_min = −1`(결정 33의 연구 확장)이면 `MENU_V2`의 여섯 필드 항목은 `dsr_min`을 건드리지 않아 −1이
    남는다(메뉴 독스트링 "여섯 필드 밖의 일곱째"의 전제). `.pinned()`면 어떤 항목이든 0으로 돌려놓는다."""
    def make_env():
        config = intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=200_000)
        config = replace(config, strict_standard=False)
        config.bss[0].pedca.dsr_min = -1
        env = PedcaEnv(config, window_us=50_000, enforce_standard_actions=False)
        env.reset(1)
        return env

    plain = make_env()
    plain.step(MENU_V2["M1"])
    assert {s.pedca_params.dsr_min for s in plain.sim.stations if not s.is_ap} == {-1}
    pinned_menu = MENU_V2.pinned()
    pinned = make_env()
    for name in ("M1", "M8"):
        index = pinned_menu.index_of(name)
        result = pinned.step(pinned_menu[index])
        assert pinned_menu.applied_problems(index, result.info) == []
        assert {s.pedca_params.dsr_min for s in pinned.sim.stations if not s.is_ap} == {0}
