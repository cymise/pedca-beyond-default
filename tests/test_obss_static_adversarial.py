"""결정 117 — 전원 가청 2 BSS 정적 셀 러너(`experiments/obss_static.py`)의 적대적 검증(깨뜨리기) 시험.

구현자와 다른 컨텍스트의 검증 패스(AGENTS §2-9)가 찾은 것을 고정한다. 러너의 되읽기 확인(`check_params`)을 믿지 않고
시뮬레이터의 실제 STA 뷰를 창마다 따로 읽는다.

- 행동 범위: 단독에서 B(STA 101–108·AP 100)의 EDCA 뷰·EDCAF 캐시·P-EDCA 뷰·멤버십이 한 번도 바뀌지 않는가, 공동에서 두 BSS·두 AP
  모두 바뀌는가, 끔이 A의 non-AP STA만 빼는가 — `Simulator.run_until`·`apply_params`를 감싸 독립적으로 읽는다.
- 되읽기 확인이 잡는가: 행동 생성기(`cell_action`)를 일부러 틀리게 바꾸면 작업이 실패하는가.
- legacy 이웃: B가 DS-CTS를 한 번도 보내지 않고 short contention에 한 번도 들지 않으며, 들은 DS-CTS에는 NAV만 거는가.
  `pedca=False`가 `num_pedca = 0`(P-EDCA 스위치 켬)과 궤적이 같은가(다른 값이 딸려 바뀌지 않았는가).
- B 설정 = A 설정(EDCA·AP EDCA·P-EDCA·트래픽·lifetime·TXOP 무작위화)인가 — 문서화된 차이(STA 수·멤버 수·활성 구간·legacy 스위치) 말고.
- 관문의 단일 BSS 다리 = 기존 K = 15 정적 경로(`s3_menu_v2.measure`·`s3_menu_v2_off.measure`)인가(지문·L·BE 바이트).
- L_A·L_B를 RL 부가 파일의 조각 기록에서 이 파일의 백분위 구현으로 다시 계산해 맞는가, BSS별 셈이 영역 셈으로 합쳐지는가.
- 관문 비교가 변조를 잡는가(그리고 무엇을 비교하지 않는가), 기록 섞임·빠짐·잘림·이어 달리기, audit의 독립성과 요약 변조.

실제 시뮬레이션은 0.2 s(워밍업 0.1 s — 창 0.1 s)만 쓴다(개발 기계 계산 규칙).
"""
from __future__ import annotations

import dataclasses
import functools
import json
import math
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import obss_static as o  # noqa: E402
from experiments import s3_menu_v2 as m  # noqa: E402
from experiments import s3_menu_v2_beguard as bg  # noqa: E402
from experiments import s3_menu_v2_off as off  # noqa: E402
import test_obss_static as base  # noqa: E402  (합성 측정·파이프라인 — 읽기·호출만)

#: 짧은 시간 축(시험 전용): 0.2 s, 워밍업 0.1 s → 창 0.1 s(= 워밍업). 조각 모집단 [0.1 s, 0.2 s − 9090 µs).
EP, WU = 200_000, 100_000
M4, M4BE5, M2, M2BE5, OFF = m.P0_ITEM, m.P0_ITEM + m.BE5_SUFFIX, m.M2, m.M2 + m.BE5_SUFFIX, o.OFF
B_NODES = (o.B_AP_ID,) + o.B_STA_IDS


def _task(condition, item, seed=1):
    return dict(o.cell_task(condition, item, seed, episode_us=EP, warmup_us=WU), task_id="t", task_key="k")


# ======================================================================
# 독립 기록기 — 창마다 시뮬레이터의 실제 STA 뷰를 읽는다(러너 코드 밖)
# ======================================================================
def _snapshot(sim) -> dict:
    out = {}
    for s in sim.stations:
        out[s.id] = dict(
            edca=json.dumps(dataclasses.asdict(s.edca_params), sort_keys=True, default=str),
            edcaf={ac: (f.aifsn, f.cwmin, f.cwmax) for ac, f in sorted(s.edcafs.items())},
            pedca=json.dumps(dataclasses.asdict(s.pedca_params), sort_keys=True, default=str),
            member=bool(s.pedca_enabled))
    return out


@functools.lru_cache(maxsize=None)
def _recorded(condition, item):
    """o.run_cell을 감싼 기록: (적용 호출 목록, 창 끝 스냅숏 목록, short contention 진입, DS-CTS 수신, 날 결과)."""
    from pedca_sim.simulator import Simulator
    from pedca_sim.sta import STA

    log = dict(apply=[], snaps=[], short=[], dscts=[])
    orig = (Simulator.run_until, Simulator.apply_params, STA._enter_short_contention, STA._on_ds_cts)

    def run_until(self, deadline):
        r = orig[0](self, deadline)
        log["snaps"].append((self.clock, _snapshot(self)))
        return r

    def apply_params(self, action, bss_id=None, sta_id=None):
        log["apply"].append((bss_id, sta_id))
        return orig[1](self, action, bss_id, sta_id)

    def short(self, now, *a, **k):
        log["short"].append(self.id)
        return orig[2](self, now, *a, **k)

    def dscts(self, now, frame):
        before = self.pedca.contending
        r = orig[3](self, now, frame)
        log["dscts"].append((self.id, frame.tx, bool(self.pedca.contending and not before),
                             self.nav_until >= frame.end_time + frame.duration > frame.end_time))
        return r

    # 클래스 속성을 잠시 바꾼다(같은 프로세스 안에서만, finally에서 되돌린다).
    Simulator.run_until, Simulator.apply_params, STA._enter_short_contention, STA._on_ds_cts = (
        run_until, apply_params, short, dscts)
    try:
        raw = o.run_cell(_task(condition, item))
    finally:
        Simulator.run_until, Simulator.apply_params, STA._enter_short_contention, STA._on_ds_cts = orig
    return log, raw


def _changed(snaps, nodes):
    first = snaps[0][1]
    out = {}
    for _clock, s in snaps:
        for sid in nodes:
            diff = sorted(k for k in s[sid] if s[sid][k] != first[sid][k])
            if diff:
                out.setdefault(sid, set()).update(diff)
    return out


# ======================================================================
# 1. 행동 범위 — 독립 되읽기
# ======================================================================
@pytest.mark.parametrize("item", (M2BE5, OFF))
def test_solo_never_touches_bss_b_in_any_window(item):
    log, raw = _recorded("pedca-solo", item)
    snaps = log["snaps"]
    # 창 둘(워밍업 끝 = 행동 전, 에피소드 끝) — 첫 스냅숏은 행동 전 상태다
    assert len(snaps) == EP // WU and log["apply"]
    # 적용 지점은 BSS 0(범위)과 AP 0(STA 범위)뿐 — B에 닿는 호출이 하나도 없다
    assert all(b in (0, None) and (s is None or s == 0) for b, s in log["apply"]), log["apply"]
    assert _changed(snaps, B_NODES) == {}
    final = snaps[-1][1]
    assert all(final[i]["member"] for i in o.B_STA_IDS) and not final[o.B_AP_ID]["member"]
    a_changed = _changed(snaps, range(0, 25))
    if item == OFF:
        # 끔 = A의 non-AP STA 멤버십만(원래 멤버 1–12), A의 EDCA·P-EDCA 값은 그대로(BE AIFSN 3 = 기본)
        assert {sid: d for sid, d in a_changed.items()} == {sid: {"member"} for sid in range(1, 13)}
        assert not any(final[i]["member"] for i in range(0, 25))
    else:
        assert set(a_changed) == set(range(0, 25))  # BE AIFSN 5는 A의 모든 노드(AP 0 포함)에, P-EDCA 값은 A 뷰 전부에
        assert all("member" not in d for d in a_changed.values())


@pytest.mark.parametrize("item", (M2BE5, OFF))
def test_joint_reaches_both_bsss_and_both_aps(item):
    from pedca_sim.agent.menu import parse_combo_label

    log, raw = _recorded("pedca-joint", item)
    assert sorted(log["apply"], key=str) == sorted([(0, None), (1, None), (None, 0), (None, 100)], key=str)
    final = log["snaps"][-1][1]
    if item == OFF:
        assert not any(final[i]["member"] for i in list(range(0, 25)) + list(B_NODES))
        assert _changed(log["snaps"], o.B_STA_IDS) == {sid: {"member"} for sid in o.B_STA_IDS}
    else:
        want = parse_combo_label(M2)
        sim_sta = {sid: json.loads(final[sid]["edca"]) for sid in list(range(0, 25)) + list(B_NODES)}
        assert all(v["aifsn"]["BE"] == 5 and v["aifsn"]["VO"] == m.DEFAULT_EDCA_AIFSN["VO"] for v in sim_sta.values())
        for sid in list(range(1, 25)) + list(o.B_STA_IDS):
            p = json.loads(final[sid]["pedca"])
            assert {k: p[k] for k in m.PEDCA_KEYS} == {k: want[k] for k in m.PEDCA_KEYS}
        assert all(final[i]["member"] for i in o.B_STA_IDS)


# ======================================================================
# 2. 되읽기 확인이 틀린 행동을 잡는가
# ======================================================================
#: 원래 행동 생성기(아래 틀린 생성기들이 이것을 고쳐 쓴다).
_RIGHT = o.cell_action


def _wrong_solo_also_b(control, label):
    """단독인데 B에도 P-EDCA 항목을 건다(AP 범위는 그대로 AP 0만 — 미묘한 형태)."""
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    right = _RIGHT(control, label)
    right["bss"][o.B_BSS] = ParamAction(pedca=parse_combo_label(off.item_parts(label)[0]))
    return right


def _wrong_be5_ap_missing(control, label):
    """BE AIFSN 5를 BSS 범위에만 걸고 AP(자기 뷰)에는 빼먹는다."""
    right = _RIGHT(control, label)
    right.pop("sta")
    return right


def _wrong_off_members_left(control, label):
    """끔인데 멤버십을 끄지 않는다(BE AIFSN만)."""
    from pedca_sim.agent.types import ParamAction

    right = _RIGHT(control, label)
    right["bss"] = {b: ParamAction(edca={"aifsn": {"BE": 3}}) for b in right["bss"]}
    return right


def _wrong_off_b_too(control, label):
    """단독 끔인데 B의 멤버십도 끈다."""
    from pedca_sim.agent.types import ParamAction

    right = _RIGHT(control, label)
    right["bss"][o.B_BSS] = ParamAction(edca={"aifsn": {"BE": 3}}, pedca_enabled=False)
    return right


def _wrong_joint_ap100_missing(control, label):
    """공동 BE AIFSN 5인데 B의 AP(100)를 빼먹는다."""
    right = _RIGHT(control, label)
    right["sta"].pop(o.B_AP_ID)
    return right


@pytest.mark.parametrize("condition,item,wrong", [
    ("pedca-solo", M2BE5, _wrong_solo_also_b),
    ("pedca-solo", M2BE5, _wrong_be5_ap_missing),
    ("pedca-solo", OFF, _wrong_off_members_left),
    ("pedca-solo", OFF, _wrong_off_b_too),
    ("pedca-joint", M2BE5, _wrong_joint_ap100_missing),
], ids=["solo-also-B", "BE5-AP-missing", "OFF-members-left", "OFF-B-too", "joint-AP100-missing"])
def test_wrong_action_generator_fails_the_task(monkeypatch, condition, item, wrong):
    """행동 생성기를 틀리게 바꾸면 계획 행동 = 적용 행동이라 기술 비교는 통과한다 — 실효 값 확인이 잡아야 한다."""
    monkeypatch.setattr(o, "cell_action", wrong)
    task = _task(condition, item)
    raw = o.run_cell(task)
    from pedca_sim.harness.runner import describe_action

    applied = [d for d in raw["ep"].decisions if d["applied"]]
    assert len(applied) == 1 and applied[0]["action"] == describe_action(raw["action"])  # 기술 비교는 통과한다
    assert applied[0]["action"] != describe_action(_RIGHT(task["control"], item))
    with pytest.raises(ValueError):
        o.check_params(task, raw["scenario"], raw["ep"], raw["captured"], raw["action"])


# ======================================================================
# 3. legacy 이웃
# ======================================================================
def test_legacy_neighbour_never_uses_pedca_and_only_sets_nav():
    log, raw = _recorded("legacy", M4BE5)
    frames = raw["captured"]["trace"].frames
    assert not any(f.kind == "ds_cts" and f.tx >= 100 for f in frames)  # 워밍업 포함 에피소드 전체
    assert any(f.kind == "ds_cts" and f.tx < 100 for f in frames)
    assert not [sid for sid in log["short"] if sid >= 100]
    heard = [x for x in log["dscts"] if x[0] in o.B_STA_IDS]
    assert heard and not any(joined for _sid, _tx, joined, _nav in heard)  # 합류 없음
    assert all(nav for _sid, _tx, _j, nav in heard)  # 들은 DS-CTS마다 NAV(끝 + Duration 81 µs)가 걸렸다
    assert all(tx < 100 for _sid, tx, _j, _nav in heard)
    assert not any(final["member"] for sid, final in log["snaps"][-1][1].items() if sid >= 100)


def test_pedca_false_equals_num_pedca_zero_for_the_neighbour():
    """`intel_1144_config(pedca=False)`가 바꾸는 것은 `num_pedca = 0`과 BSS P-EDCA 스위치뿐이고, 스위치 자체는 궤적을 바꾸지 않는다."""
    from dataclasses import replace
    from pedca_sim.harness.kpi import result_fingerprint
    from pedca_sim.simulator import Simulator

    spec = o.build_scenario(_task("legacy", M4))
    config = spec.build(2)
    a, b = config.bss
    assert b.num_pedca == 0 and b.pedca.enabled is False
    fresh = spec.build(2)  # 실행이 설정 객체를 건드려도 두 실행이 서로 섞이지 않게 따로 만든다
    a2, b2 = fresh.bss
    pedca_on = replace(b2.pedca, enabled=True)
    assert dataclasses.asdict(pedca_on) == dataclasses.asdict(a2.pedca)  # 스위치 말고는 A의 P-EDCA 설정과 같다
    alt = replace(fresh, bss=[a2, replace(b2, pedca=pedca_on)])
    assert alt.bss[1].num_pedca == 0 and alt.bss[1].pedca.enabled is True
    runs = []
    for cfg in (config, alt):
        sim = Simulator(cfg)
        rr = sim.run()
        runs.append((result_fingerprint(rr), [dataclasses.astuple(f) for f in sim.trace.frames]))
    assert runs[0] == runs[1]


# ======================================================================
# 4. B 설정 = A 설정(문서화된 차이 말고)
# ======================================================================
@pytest.mark.parametrize("neighbour", o.NEIGHBOURS)
def test_bss_b_settings_equal_bss_a_except_documented(neighbour):
    from pedca_sim.simulator import Simulator

    condition = {"quiet": "quiet", "legacy": "legacy", "pedca": "pedca-solo"}[neighbour]
    config = o.build_scenario(_task(condition, M4)).build(1)
    a, b = config.bss
    documented = {"num_sta", "num_vo", "num_pedca", "activity_windows", "bss_id", "pedca"}
    for field in dataclasses.fields(a):
        if field.name not in documented:
            assert getattr(a, field.name) == getattr(b, field.name), field.name
    pa, pb = dataclasses.asdict(a.pedca), dataclasses.asdict(b.pedca)
    assert pb.pop("enabled") is (neighbour != "legacy") and pa.pop("enabled") is True and pa == pb
    # lifetime·TXOP 무작위화(BE)·VO TXOP limit — 시간 축 하나로 정해지는 값이 A와 같다
    assert b.edca.msdu_lifetime_us["VO"] == EP and b.edca.txop_limit_random == a.edca.txop_limit_random
    assert b.edca.txop_limit["VO"] == a.edca.txop_limit["VO"] and "BE" in b.edca.txop_limit_random
    assert b.ap_edca.txop_limit_random == a.ap_edca.txop_limit_random and "BE" in b.ap_edca.txop_limit_random
    sim = Simulator(config)
    by_id = {s.id: s for s in sim.stations}
    assert dataclasses.asdict(by_id[101].edca_params) == dataclasses.asdict(by_id[1].edca_params)
    assert dataclasses.asdict(by_id[100].edca_params) == dataclasses.asdict(by_id[0].edca_params)
    for sid in o.B_STA_IDS:
        sa, sb = by_id[1], by_id[sid]
        assert {ac: (f.aifsn, f.cwmin, f.cwmax) for ac, f in sb.edcafs.items()} == \
            {ac: (f.aifsn, f.cwmin, f.cwmax) for ac, f in sa.edcafs.items()}
        assert sb.vo_enabled and not sb.is_ap
    # B의 AP는 다운링크 BE 스위치는 A와 같이 켜져 있지만 목적지가 없다(B에 비-VO STA 없음) — BE를 만들지 않는다
    assert by_id[100].bss.has_downlink_traffic() is by_id[0].bss.has_downlink_traffic() is True
    assert type(sim.traffic).downlink_destinations(b) == ((), ())
    assert type(sim.traffic).downlink_destinations(a)[1] == tuple(range(13, 25))


# ======================================================================
# 5. 관문의 단일 BSS 다리 = 기존 K = 15 정적 경로
# ======================================================================
@pytest.mark.parametrize("item", o.GATE_ITEMS)
def test_gate_single_leg_equals_existing_k15_static_path(item):
    k15 = dict(m._static_task(o.PAYLOAD, o.COMPOSITION, item, 1), episode_us=EP, warmup_us=WU, task_id="t", task_key="k")
    ref = (off.measure if o.is_off(item) else m.measure)(k15)[0]
    mine = o.measure(dict(o.single_task(item, 1, episode_us=EP, warmup_us=WU), task_id="t", task_key="k"))[0]
    assert mine["fingerprint"] == ref["fingerprint"]
    assert mine["L_A_us"] == ref["primary"]["value_us"]
    assert mine["bss"]["A"]["be"]["model_success_bytes"] == ref["be"]["model_success_bytes"]
    assert mine["bss"]["A"]["group_completion_p95_us"] == ref["measurement"]["worst_sta_group_completion_p95_us"]


# ======================================================================
# 6. 지표 — RL 조각 기록에서 독립 재계산, BSS별 셈의 합
# ======================================================================
def _pct(values, q=95.0):
    xs = sorted(values)
    if len(xs) == 1:
        return float(xs[0])
    rank = q / 100.0 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo))


def _worst(cols, warmup_us, episode_us):
    """결정 73: 활성 VO STA마다 조각 지연 p95(코호트 warmup ≤ epoch < episode − 9090, 미완료 제외) → 최악 STA."""
    per = {}
    for sid, epoch, enq, end in zip(cols["sta_id"], cols["epoch_us"], cols["enqueue_us"], cols["success_us"]):
        if warmup_us <= epoch < episode_us - 9090 and end >= 0:
            per.setdefault(sid, []).append(end - enq)
    return max(_pct(v) for v in per.values()), sorted(per)


@functools.lru_cache(maxsize=None)
def _measured(condition, item):
    return o.measure(_task(condition, item))


@pytest.mark.parametrize("condition", ("legacy", "pedca-solo"))
def test_l_a_l_b_recomputed_from_side_file_and_bss_split_sums(condition):
    result, rl, _ = _measured(condition, M4)
    la, a_ids = _worst(rl["fragments"]["A"], WU, EP)
    lb, b_ids = _worst(rl["fragments"]["B"], WU, EP)
    assert (la, lb) == (result["L_A_us"], result["L_B_us"])
    assert a_ids == list(o.A_VO_IDS) and b_ids == list(o.B_STA_IDS)
    A, B, area = result["bss"]["A"], result["bss"]["B"], result["area"]
    assert A["ds_cts_frames"] + B["ds_cts_frames"] == area["ds_cts_frames"]
    assert A["ds_cts_transmissions"] + B["ds_cts_transmissions"] == area["event_summary"]["ds_cts_transmissions"]
    assert A["rts_attempts"] + B["rts_attempts"] == area["event_summary"]["rts_attempts"]
    assert A["frames_sent"] + B["frames_sent"] == area["channel_transmissions"]
    # BE는 A에만 있다(B = AP + VO 8대). B 쪽은 시도·전송·성공 모두 0, A 쪽은 BE 시도가 측정 구간에 있다.
    assert B["be"]["model_success_bytes"] == B["be"]["model_transmitted_bytes"] == B["be"]["data_attempts"] == 0
    assert B["be"]["rts_attempts_sta"] == B["be"]["rts_attempts_ap"] == 0
    assert A["be"]["data_attempts"] > 0 and A["be"]["model_transmitted_bytes"] > 0
    assert A["be"]["rts_attempts_sta"] + A["be"]["rts_attempts_ap"] > 0
    # A의 BE **성공** 바이트 > 0은 이 짧은 실행(측정 100 ms)의 표본 성질이다. 2026-11-23 표준 타이밍(결정 126, 127,
    # 130)에서 legacy 조건은 측정 구간 BE 데이터가 1회뿐이고 그것이 에피소드 끝(197.7 ms 시작, 201.7 ms 끝)에 걸려
    # 성공 판정 전이다(옛 타이밍 재현 프리셋에서는 4회 성공) — VO 16000 B 부하에서 RTS 실패율 약 70 %인 영역이라
    # BE 성공 횟수가 0–몇 회로 흔들린다. 그래서 성공 바이트는 P-EDCA 조건에서만 확인한다(적대적 검증 2026-11-23).
    if condition != "legacy":
        assert A["be"]["model_success_bytes"] > 0
    assert B["edca_vo_txop_successes"] + B["pedca_txop_successes"] > 0
    if condition == "legacy":
        assert B["pedca_txop_successes"] == B["pedca_txop_failures"] == B["ds_cts_transmissions"] == 0


def test_m4_solo_equals_m4_joint_on_a_short_run():
    """요약의 내부 일치(M4 단독 = M4 공동)가 실제로 성립하는가: B에 기본값과 같은 M4를 다시 거는 것은 궤적을 바꾸지 않는다."""
    solo, _, _ = _measured("pedca-solo", M4)
    joint, _, _ = _measured("pedca-joint", M4)
    assert solo["fingerprint"] == joint["fingerprint"]
    assert (solo["L_A_us"], solo["L_B_us"]) == (joint["L_A_us"], joint["L_B_us"])
    assert solo["area"]["frames_multiset_sha256"] == joint["area"]["frames_multiset_sha256"]


# ======================================================================
# 7. 관문 비교 — 무엇을 잡고 무엇을 비교하지 않는가(합성 기록)
# ======================================================================
def _fake_gate_pair(item=M4BE5):
    s = dict(o.single_task(item, 1, episode_us=EP * 2, warmup_us=WU * 2), task_id="s", task_key="ks")
    q = dict(o.cell_task("quiet", item, 1, episode_us=EP * 2, warmup_us=WU * 2), task_id="q", task_key="kq")
    (rs, ls, _), (rq, lq, _) = base.fake_measure(s), base.fake_measure(q)
    return {"result": rs, "task": s}, {"result": rq, "task": q}, ls, lq


def test_compare_gate_catches_tampering_on_compared_fields():
    rs, rq, ls, lq = _fake_gate_pair()
    rows, _ = o.compare_gate(rs, rq, ls, lq)
    assert rows and all(r["equal"] for r in rows)
    tampers = (
        lambda r, l: r["result"]["sta_stats_sha256"].update({"0": "0" * 64}),
        lambda r, l: r["result"]["bss"]["A"].update(ds_cts_transmissions=r["result"]["bss"]["A"]["ds_cts_transmissions"] + 1),
        lambda r, l: r["result"].update(L_A_us=r["result"]["L_A_us"] + 0.5),
        lambda r, l: l["fragments"]["A"]["success_us"].__setitem__(0, l["fragments"]["A"]["success_us"][0] + 1),
        lambda r, l: r["result"]["bss"]["B"].update(frames_sent=1),
        lambda r, l: r["result"]["area"].update(channel_transmissions=11),
        lambda r, l: r["result"]["applied_actions"].append(dict(window=2, action={})),
        lambda r, l: r["task"].update(seed=2),
    )
    for k, tamper in enumerate(tampers):
        rs, rq, ls, lq = _fake_gate_pair()
        tamper(rq, lq)
        rows, _ = o.compare_gate(rs, rq, ls, lq)
        assert not all(r["equal"] for r in rows), k


def test_compare_gate_reports_but_does_not_compare_order_sensitive_fields():
    """망 지문·채널 충돌 계수는 보고만 한다(같은 틱 처리 순서 — 모듈 독스트링 "관문"). 그 밖에 비교하지 않는 A 필드도 여기서 고정한다:
    끝 상태(`final_nodes`·`final_pedca_params`·`params_check`)는 두 실행 모두 `check_params`가 같은 기대값으로 막고, 하네스 구간 KPI는
    A STA의 `StaStats`(SHA로 비교)와 순서에 민감한 충돌률에서 나온다."""
    rs, rq, ls, lq = _fake_gate_pair()
    rq["result"]["fingerprint"] = "f" * 64
    rq["result"]["area"]["channel_collision_events"] += 7
    rq["result"]["area"]["collision_rate"] += 0.1
    rows, reported = o.compare_gate(rs, rq, ls, lq)
    assert all(r["equal"] for r in rows)
    assert reported["network_fingerprint_equal"] is False
    assert reported["collision_events_quiet"] == reported["collision_events_single"] + 7


def test_same_tick_order_explanation_holds_in_simulator_code():
    """관문이 망 지문을 빼는 근거를 코드로 고정한다: (1) 처리 순서는 전용 `order` 스트림의 셔플이고 노드 수가 다르면 순열이 다르다,
    (2) 겹침 플래그는 송신 시점의 `_active`만 보는 비대칭 판정이고 같은 파형(동시 DS-CTS)은 충돌이 아니다,
    (3) 같은 틱에 시작한 프레임은 CCA 지연(aCCATime)·수신 시작 지연(aRxPHYStartDelay) 때문에 그 틱의 다른 STA 판정에 보이지 않는다."""
    import inspect
    from pedca_sim.channel import Channel
    from pedca_sim.config import TimingConfig
    from pedca_sim.sta import STA
    from pedca_sim.simulator import Simulator

    run_src = inspect.getsource(Simulator.run_until)
    assert "order_rng.shuffle(order)" in run_src and "self._order" in run_src
    tx_src = inspect.getsource(Channel.transmit)
    assert "for other in self._active" in tx_src and "other.identity != identity" in tx_src
    assert "f.start_time > now - delay" in inspect.getsource(STA._phy_busy)
    # 2026-11-23 표준 타이밍(결정 130): UHR 데이터 PPDU는 수신 시작 지연이 따로다(bn D2.1 Table 38-61, 40 µs) —
    # 같은 틱에 시작한 프레임이 보이지 않는다는 근거는 그대로이고, 두 지연이 모두 양수여야 한다.
    open_src = inspect.getsource(STA._open_rx)
    # 2026-11-23 형식별 수신 시작 지연(결정 127 D1, 132): non-HT 20, UHR 40, 그 밖(HE) rx_delay 24.
    assert "self._non_ht_rx_delay if fmt is _NON_HT" in open_src and "else self._uhr_rx_delay if fmt is _UHR else rx_delay" in open_src
    from pedca_sim.config import PhyConfig
    from pedca_sim.phy import data_ppdu_model
    t = TimingConfig()
    phy = PhyConfig()
    assert t.cca_time > 0 and t.rx_phy_start_delay > 0 and t.non_ht_rx_phy_start_delay > 0
    assert data_ppdu_model(phy).rx_phy_start_delay_us(phy, t) > 0


# ======================================================================
# 8. 기록 무결성 — 섞임·빠짐·잘림·이어 달리기(합성 측정)
# ======================================================================
@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    return base._pipeline(tmp_path_factory.mktemp("obss_adv"))


def _copy(pipeline, dst: Path) -> Path:
    out = dst / "main"
    shutil.copytree(pipeline["out"], out)
    return out


def _cross_for(pipeline, out, dst) -> Path:
    cross = cs.read_json(pipeline["root"] / "cross.json")
    cross["dir_a"] = str(out.resolve())
    path = dst / "cross.json"
    cs.atomic_json(path, cross)
    return path


def test_record_from_other_plan_is_refused(pipeline, tmp_path):
    other = o.plan_value("1" * 40, o.source_hashes(), episode_us=EP * 2, warmup_us=WU * 2)
    other_path = tmp_path / "other_plan.json"
    cs.immutable_json(other_path, other)
    other_out = tmp_path / "other"
    o.run_tasks(other_path, other_out, workers=0, measure_fn=base.fake_measure, subset="gate")
    out = _copy(pipeline, tmp_path)
    tid = pipeline["plan"]["subsets"]["gate"][0]
    (out / "tasks" / f"{tid}.json").unlink()
    shutil.copy(other_out / "tasks" / f"{tid}.json", out / "tasks" / f"{tid}.json")
    with pytest.raises(ValueError):
        o.run_tasks(pipeline["path"], out, workers=0, measure_fn=base.fake_measure, subset="gate")
    with pytest.raises(ValueError):
        o.load_records(pipeline["plan"], out, [tid])


def test_swapped_missing_truncated_records_stop_summarize_and_fail_audit(pipeline, tmp_path):
    main = pipeline["plan"]["subsets"]["main"]

    def swap(out):
        a, b = (out / "tasks" / f"{main[k]}.json" for k in (10, 11))
        tmp = a.with_suffix(".swap")
        a.rename(tmp)
        b.rename(a)
        tmp.rename(b)

    def truncate(out):
        path = out / "tasks" / f"{main[30]}.json"
        path.write_bytes(path.read_bytes()[:200])

    cases = {
        "swap": swap,
        "missing": lambda out: (out / "tasks" / f"{main[20]}.json").unlink(),
        "truncated": truncate,
        "rl-missing": lambda out: (out / "rl_series" / f"{main[40]}.json.gz").unlink(),
    }
    for name, damage in cases.items():
        dst = tmp_path / name
        out = _copy(pipeline, dst)
        cross = _cross_for(pipeline, out, dst)
        damage(out)
        with pytest.raises(Exception):
            o.summarize(pipeline["path"], out, crosscheck_path=cross, summary_dir=dst / "s")
        code, rep = o.audit(pipeline["path"], out, crosscheck_path=cross)
        assert code == 1 and rep["problems"], name


def test_source_change_stops_run(pipeline, tmp_path, monkeypatch):
    """소스 SHA가 계획과 다르면 실행·재개가 시작부터 멈춘다."""
    out = _copy(pipeline, tmp_path)
    real = o.source_hashes()
    changed = dict(real, **{o.SOURCE_FILE: "0" * 64})
    monkeypatch.setattr(o, "source_hashes", lambda repo=o.REPO: changed)
    with pytest.raises(ValueError, match="소스"):
        o.run_tasks(pipeline["path"], out, workers=0, measure_fn=base.fake_measure, subset="gate")


def test_resume_after_side_file_written_but_record_missing(pipeline, tmp_path):
    """작업자가 RL 부가 파일을 쓰고 기록을 쓰기 전에 죽은 경우: 다시 돌리면 같은 부가 파일을 확인하고 기록을 쓴다. 반쯤 쓴 임시 파일은 무시한다."""
    out = _copy(pipeline, tmp_path)
    tid = pipeline["plan"]["subsets"]["gate"][1]
    record = out / "tasks" / f"{tid}.json"
    before = cs.read_json(record)
    record.unlink()
    (out / "tasks" / f".{tid}.json.123.456.tmp").write_bytes(b'{"half":')
    (out / "compat.json").unlink()  # 관문 보고는 다시 만든다
    result = o.run_tasks(pipeline["path"], out, workers=0, measure_fn=base.fake_measure, subset="gate")
    assert result["done"] == 6 and not result["failed_this_run"]
    assert cs.read_json(record)["result_sha"] == before["result_sha"]


# ======================================================================
# 9. 요약·audit
# ======================================================================
def test_audit_does_not_call_summary_code(pipeline, monkeypatch, tmp_path):
    """audit가 요약 함수(순위·BE 보호·추정·칸 값)를 부르지 않는다 — 그것들을 터뜨려도 PASS."""
    def boom(*a, **k):
        raise AssertionError("audit가 요약 코드를 불렀다")

    for name in ("summary_value", "cell_values", "ranking", "guard_of", "estimate", "markdown", "measure", "run_cell",
                 "_bss_block"):
        monkeypatch.setattr(o, name, boom)
    monkeypatch.setattr(cs, "seed_estimate", boom)
    monkeypatch.setattr(bg, "be_guard", boom)
    code, rep = o.audit(pipeline["path"], pipeline["out"], crosscheck_path=pipeline["root"] / "cross.json",
                        report=tmp_path / "audit.json")
    assert code == 0, rep["problems"]


def test_audit_catches_dropped_seed_column_and_rank_tampering(pipeline, tmp_path):
    """적대적 검증에서 고친 것: zip이 짧은 쪽에서 멈춰 seed 칸이 빠진 요약을 통과시키던 구멍, 순위 번호·끔 자리·quiet 최선의 순위를
    다시 계산하지 않던 구멍."""
    def drop_seed(v):
        cell = v["cells"]["legacy"][M4]
        cell["L_A_us"] = cell["L_A_us"][:2]

    def off_rank(v):
        v["off_place"]["original"]["quiet"]["rank"] += 1

    def rank_number(v):
        r = v["ranking"]["original"]["pedca-joint"]["rank"]
        a, b = list(r)[:2]
        r[a], r[b] = r[b], r[a]

    def qbr(v):
        x = v["cross_cost"]["original"]["conditions"]["legacy"]
        x["quiet_best_rank"] = (x["quiet_best_rank"] or 0) + 1

    def off_ci(v):
        v["off_place"]["beguard"]["legacy"]["estimate"]["ci95"][1] += 1.0

    for name, mutate in (("drop_seed", drop_seed), ("off_rank", off_rank), ("rank_number", rank_number),
                         ("qbr", qbr), ("off_ci", off_ci)):
        dst = tmp_path / name
        out = _copy(pipeline, dst)
        cross = _cross_for(pipeline, out, dst)
        spath = out / "summary" / "obss_static_summary.json"
        value = cs.read_json(spath)
        before = cs.canonical(value)
        mutate(value)
        assert cs.canonical(value) != before, name
        cs.atomic_json(spath, value)
        code, rep = o.audit(pipeline["path"], out, crosscheck_path=cross)
        assert code == 1 and rep["problems"], name


def test_paired_sign_and_cross_cost_follow_headers(pipeline):
    v = pipeline["summary"]
    for i in (M4, OFF, M2BE5):
        for name, a, b, metrics in o.PAIRS:
            assert name == f"{a} - {b}"
            for metric in metrics:
                want = [x - y for x, y in zip(v["cells"][a][i][f"{metric}_us"], v["cells"][b][i][f"{metric}_us"])]
                assert v["paired"][i][name][metric]["diffs_us"] == want
                est = v["paired"][i][name][metric]["estimate"]
                half = cs.T95_DF2 * (sum((d - est["mean"]) ** 2 for d in want) / 2) ** 0.5 / math.sqrt(3)
                assert est["ci95"] == pytest.approx([est["mean"] - half, est["mean"] + half], rel=1e-12, abs=1e-9)
    for variant in o.VARIANTS:
        cc = v["cross_cost"][variant]
        for c in o.ACTIVE_CONDITIONS:
            x = cc["conditions"][c]
            # 원래 판이면 seed 평균 차이는 언제나 0 이상(그 조건 최선 = seed 평균 최소의 정의 — seed 하나하나는 음수일 수 있다).
            # BE 보호 판에서 quiet 최선이 그 조건에서 빠졌으면 순위가 None이고 평균 차이가 음수일 수 있다 — 보고만 한다(판정 없음).
            if variant == "original":
                assert x["estimate"]["mean"] >= -1e-9
            if x["quiet_best_rank"] is None:
                assert cc["quiet_best"] in v["ranking"][variant][c]["excluded"]


def test_ranking_ties_break_by_item_order_in_summary_and_audit_rule():
    values = {"c": {i: {"L_A_us": [5.0, 6.0, 7.0]} for i in o.ITEMS}}
    assert o.ranking(values, "c") == list(o.ITEMS)
    values["c"][OFF]["L_A_us"] = [1.0, 1.0, 1.0]
    assert o.ranking(values, "c")[0] == OFF
    # audit의 정렬 키(합, 항목 순서)도 같은 동률 규칙이다
    order = sorted(o.ITEMS, key=lambda i: (sum(values["c"][i]["L_A_us"]), o.ITEMS.index(i)))
    assert order == o.ranking(values, "c")


def test_guard_call_has_original_rule_meaning():
    """`guard_of`는 `be_guard`에 조성 다섯 칸(모두 A의 값)을 넣고 VO4·BE12 칸만 읽는다 — 조성 칸이 BE 없는 조성이어도 결과가 같다."""
    assert bg.be_active(o.COMPOSITION) is True
    values = {"x": {i: {"be_A_bytes": [1000, 1000, 1000]} for i in o.ITEMS}}
    for i in o.ITEMS:
        if m.is_be5(i):
            values["x"][i]["be_A_bytes"] = [899, 900, 900]  # 평균 899.67 < 0.9 × 1000 → 빠진다(정확한 유리수)
    assert o.guard_of(values, "x")["excluded"] == [i for i in o.ITEMS if m.is_be5(i)]
    for i in o.ITEMS:
        if m.is_be5(i):
            values["x"][i]["be_A_bytes"] = [900, 900, 900]  # 정확히 0.9 × → 빠지지 않는다(엄격한 <)
    assert o.guard_of(values, "x")["excluded"] == []


# ======================================================================
# 10. CPython 3.10 — 새 두 파일과 그 import 닫힘(저장소 안)
# ======================================================================
def test_import_closure_parses_as_python310_and_avoids_311_apis():
    import ast
    import re

    files, todo = {}, ["experiments.obss_static"]
    while todo:
        name = todo.pop()
        if name in files:
            continue
        path = REPO / (name.replace(".", "/") + ".py")
        if not path.exists():
            path = REPO / name.replace(".", "/") / "__init__.py"
        if not path.exists():
            continue
        files[name] = path
        pkg = name if path.name == "__init__.py" else name.rsplit(".", 1)[0]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                todo += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mod = node.module if not node.level else ".".join(
                    pkg.split(".")[: len(pkg.split(".")) - node.level + 1] + ([node.module] if node.module else []))
                todo += [mod] + [f"{mod}.{a.name}" for a in node.names]
    assert {"experiments.obss_static", "pedca_sim.simulator", "experiments.burst_spread_measure"} <= set(files)
    api = re.compile(r"datetime\.UTC\b|import[^\n]*\bUTC\b|\btomllib\b|typing\.Self\b|import[^\n]*\bSelf\b|except\s*\*|"
                     r"\bStrEnum\b|itertools\.batched|math\.sumprod|\bTaskGroup\b|\bExceptionGroup\b|\.add_note\(|"
                     r"hashlib\.file_digest|asyncio\.timeout\(")
    for name, path in files.items():
        text = path.read_text(encoding="utf-8")
        ast.parse(text, feature_version=(3, 10))
        hits = [ln for ln in text.splitlines() if api.search(ln) and not ln.lstrip().startswith("#")]
        assert not hits, (name, hits)
    # 이 파일은 문법만(위 정규식 문자열이 자기 자신에 걸리므로 API 검사에서 뺀다)
    ast.parse(Path(__file__).read_text(encoding="utf-8"), feature_version=(3, 10))
