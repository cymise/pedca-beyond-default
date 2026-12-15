"""틱 가속(`schedule_traffic`·`skip_stable_rx`·`jump_mac_events`)의 독립 교차 검증 (2026-11-26).

같은 설정을 **참조 경로(세 플래그 끔)** 와 가속 경로로 돌려 프레임·수신 기록, 경계마다의 MAC 상태·큐·
도착 대기열·전 난수 스트림·단말 처리 순서를 맞댄다. 참조 경로가 `de47778` 이전 엔진과 같다는 것은 골든
지문(`tests/test_activity.py`)이 지키므로, 여기서는 한 트리 안에서 두 경로를 비교한다.

시험 셋이 지키는 것은 `pedca_sim/event_clock.py`가 "다음에 깨어날 시각"으로 꼽는 조건 하나하나다. 조건을 한
줄씩 지운 변형본 14개로 탐지력을 쟀다(변형 시험 — 표의 '잡는 시험'은 그 변형본에서 실패하는 시험).

| 지운 조건 | 잡는 시험 |
|---|---|
| 수신 시작 시각(프레임 시작 + aRxPHYStartDelay) | 무작위, 표적, 격자 밖, 타임아웃 훑기 |
| 응답 타임아웃 | 무작위, 표적, 격자 밖, 타임아웃 훑기 |
| 같은 틱에 새 송신이 생기면 다음 µs 방문 | 표적, 격자 밖, 타임아웃 훑기 |
| MSDU 수명 만료 | 무작위, 표적 |
| 매체 감지 시각(프레임 시작 + aCCATime) | 무작위, 표적, 격자 밖, 타임아웃 훑기 |
| short contention 종료 판정(DS-CTS 끝 + 1) | 무작위, 타임아웃 훑기 |
| NAV 만료 | 무작위, 표적, 격자 밖, 타임아웃 훑기 |
| 포화 큐 보충이 필요하면 다음 µs 방문 | 무작위 |
| 예약 응답 시작(프레임 끝 + SIFS) | 격자 밖, 타임아웃 훑기 |
| TXOP 안 다음 송신(응답 끝 + SIFS) | 격자 밖 |
| EIFS일 때 슬롯 격자 원점 | 무작위, 타임아웃 훑기 |
| DS-CTS 억제 타이머 만료 | 표적 |
| 백오프 미정이면 다음 µs | (없음 — 아래 주) |
| P-EDCA 조건과 DS 슬롯이 어긋나면 다음 µs | (없음 — 아래 주) |

주: 마지막 두 조건은 변형본을 무작위 60건·표적 120건(PyPy, 더 긴 실행)에 걸어도 차이가 나지 않았다. 코드로 보면
`_channel_access`가 백오프·P-EDCA 판정 전에 반환한 유휴 틱(short contention이 AC_VO 수명 만료로 끝난 틱 등)
에서만 참이 되는 드문 상태다. 둘 다 더 일찍 깨우는 방향이라 남겨 두는 쪽이 안전하고, 이 파일의 시험으로는
지켜지지 않는다 — 그 두 줄을 고칠 때는 따로 확인할 것.

'격자 밖'이 따로 있는 이유: 기본 설정에서는 예약 응답·다음 송신·NAV 만료가 **다른 단말의 슬롯 격자**와
같은 µs에 온다(유휴 단말의 격자 원점이 프레임 끝 + SIFS이고 DS-CTS Duration 81 µs가 슬롯 9 µs의 배수다).
그래서 그 조건을 지워도 흔한 시나리오는 통과한다. 전원이 NAV로 막힌 상황을 만들어야 드러난다.

설정 생성기는 case 번호만의 함수다. 실패하면 메시지에 case·모드·처음 갈라진 경계 시각과 상태 키가 나온다.
"""
from __future__ import annotations

import hashlib
import itertools
import random

import pytest

from pedca_sim import BssConfig, CbrFlow, SimConfig, Simulator
from pedca_sim.agent.types import ParamAction
from pedca_sim.config import (
    AgileMode, EdcaConfig, IcrMode, PedcaConfig, PhyConfig, TimingConfig, TraceConfig, TrafficConfig,
    paper_timing,
)
from pedca_sim.frames import Frame, FrameKind, PpduFormat

#: 가속 경로 — 이름과 켜는 플래그. 참조 경로는 빈 dict.
FAST = {
    "jump": dict(jump_mac_events=True),
    "all": dict(schedule_traffic=True, skip_stable_rx=True, jump_mac_events=True),
    "traffic+rx": dict(schedule_traffic=True, skip_stable_rx=True),
}


# ----------------------------------------------------------------------------------------------------
# 상태 추출 — 두 실행을 값으로 맞대기 위해 객체를 튜플·dict로 편다
# ----------------------------------------------------------------------------------------------------
def _frame(f):
    return (f.kind.value, f.tx, f.rx, f.start_time, f.end_time, f.duration, f.ac, f.enqueue_time,
            f.retry_count, f.payload_bytes, f.mpdu_count, f.frame_id)


def _state(sim):
    """시각 `sim.clock`의 시뮬레이터 상태 — MAC·큐·트래픽 대기열·채널·난수·처리 순서."""
    out = dict(clock=sim.clock, order=[s.id for s in sim._order])
    for s in sim.stations:
        m, p, t = s.medium, s.pedca, s.txop
        out[f"sta{s.id}"] = dict(
            medium=(m.idle_since, m.busy, m.use_eifs, m.last_rx_error), nav=s.nav_until,
            tx_busy=s._tx_busy_until, tx_intervals=tuple(s._tx_intervals),
            pedca=(p.psrc, p.ds_slot, p.contending, p.contention_active_since, p.saved_edca,
                   p.suppressed_until, p.ds_transmitted, s.pedca_enabled),
            txop=None if t is None else (
                t.ac, t.via_pedca, t.stage, None if t.awaiting is None else t.awaiting.value, t.timeout_at,
                t.rx_wait_until, t.next_tx_at, t.current_ac, t.data_length, t.mpdu_count, t.multi,
                t.txop_end, t.exchanges, _frame(t.data_frame)),
            pending=sorted((repr(k), v.corrupted, v.heard, v.frame.frame_id) for k, v in s._pending_rx.items()),
            responses=[_frame(f) for f in s._scheduled_responses],
            counts=(s.rx_decoded, s.rx_corrupted, s.pedca_txops, s.edca_txops, tuple(s.ampdu_mpdus),
                    tuple(s.txop_exchanges)),
            next_vo=s.next_vo_arrival,
            edcafs={ac: (
                [_frame(f) for f in e.queue], e.backoff, e.qsrc, e.cw, e.suspended,
                (e.aifsn, e.cwmin, e.cwmax, e.lifetime_us),
                [(f.enqueue_time, f.end_time) for f in e.tx_success],
                [(f.enqueue_time, f.end_time) for f in e.tx_dropped],
                [(f.enqueue_time, f.end_time) for f in e.tx_lifetime_dropped],
                (e.internal_collisions, e.external_failures),
            ) for ac, e in s.edcafs.items()},
        )
    traffic, channel = sim.traffic, sim.channel
    out["rng"] = {repr(k): hashlib.sha256(repr(v.getstate()).encode()).hexdigest()
                  for k, v in sim.streams._streams.items()}
    out["flow_pending"] = {repr(k): list(v) for k, v in traffic._flow_pending.items()}
    out["dl_pending"] = {repr(k): list(v) for k, v in traffic._dl_pending.items()}
    out["channel"] = (channel.collision_events, channel.transmission_count, channel.busy_airtime,
                      [_frame(f) for f in channel])
    return out


def _outcome(sim, snaps):
    return dict(
        snaps=snaps,
        frames=[(f.frame_id, f.kind, f.tx, f.rx, f.start_time, f.end_time, f.ac, f.ppdu_format, f.via_pedca,
                 f.overlapped, f.mpdu_count) for f in sim.trace.frames],
        receptions=[(x.frame_id, x.receiver, x.decoded) for x in sim.trace.receptions],
        collect=repr(sim.collect()),
    )


def _first_difference(ref, got):
    """두 결과가 처음 갈라지는 곳을 한 줄로. 같으면 None."""
    for name in ("frames", "receptions"):
        for i, (a, b) in enumerate(itertools.zip_longest(ref[name], got[name])):
            if a != b:
                return f"{name}[{i}]: 참조 {a} / 가속 {b}"
    for i, (a, b) in enumerate(itertools.zip_longest(ref["snaps"], got["snaps"])):
        if a != b:
            if not (isinstance(a, dict) and isinstance(b, dict)):
                return f"경계 {i}: 참조 {a} / 가속 {b}"
            keys = [k for k in a if a[k] != b.get(k)]
            detail = ""
            if keys and isinstance(a[keys[0]], dict):
                inner = [k for k in a[keys[0]] if a[keys[0]][k] != b[keys[0]].get(k)]
                detail = f" — {keys[0]}.{inner[0]}: 참조 {a[keys[0]][inner[0]]} / 가속 {b[keys[0]][inner[0]]}"
            return f"경계 {i}(시각 {a['clock']} µs)에서 다른 키 {keys}{detail}"
    if ref["collect"] != got["collect"]:
        return "collect() 결과"
    return None


def _assert_same(ref, got, label):
    difference = _first_difference(ref, got)
    assert difference is None, f"{label}: {difference}"


# ----------------------------------------------------------------------------------------------------
# 1. 무작위 설정 — 트래픽 경로·수명·BA·ICR 모드·활성 구간·경계에서의 파라미터 변경을 섞는다
# ----------------------------------------------------------------------------------------------------
def _random_config(case: int, attempt: int):
    r = random.Random(case * 7919 + 13 + attempt * 104729)
    num_sta = r.choice([1, 2, 3, 5, 8])
    num_vo = r.randint(0, num_sta)
    num_pedca = r.randint(0, num_vo)
    sim_time = r.choice([12_000, 20_000])
    lifetime = {}
    if r.random() < 0.5:
        lifetime = {ac: r.choice([3, 300, 1024, 5 * 1024])
                    for ac in r.sample(["VO", "BE", "VI", "BK"], r.randint(1, 3))}
    ba, multi, sharing = frozenset(), False, False
    if lifetime and r.random() < 0.6:
        ba = frozenset(lifetime)
        multi = r.random() < 0.6
        sharing = multi and r.random() < 0.5
    edca = EdcaConfig(msdu_lifetime_us=lifetime, block_ack_acs=ba, multi_exchange=multi, txop_sharing=sharing,
                      short_retry_limit=r.choice([2, 4, 7]))
    pedca = PedcaConfig(
        cwds=r.choice([0, 0, 1, 3, 7]), psrc_threshold=r.choice([1, 2, 4]), qsrc_threshold=r.choice([0, 1, 2]),
        require_qsrc_gate=r.random() < 0.7, enforce_psrc_limit=r.random() < 0.8,
        icr_mode=r.choice(list(IcrMode)), ds_suppression_timer=r.choice([137, 1000, 5000]),
        legacy_ds_cts_join=r.random() < 0.25, aifsn=r.choice([2, 2, 3]), cwmin=r.choice([0, 3, 7]), cwmax=7,
    )
    flows = vo_flows = downlink = ()
    kind = r.choice(["legacy", "legacy", "vo_flows", "flows", "vo_flows_dl"])
    period, msdu = r.choice([333, 800, 2000]), r.choice([120, 400, 1500])
    if kind == "vo_flows":
        vo_flows = (CbrFlow(ac="VO", msdu_bytes=msdu, period_us=period),)
    elif kind == "flows":
        flows = (CbrFlow(ac="VO", msdu_bytes=msdu, period_us=period),
                 CbrFlow(ac="VI", msdu_bytes=1200, period_us=period * 3 + 7))
    elif kind == "vo_flows_dl":
        vo_flows = (CbrFlow(ac="VO", msdu_bytes=msdu, period_us=period),)
        downlink = (CbrFlow(ac="VO", msdu_bytes=msdu, period_us=period + 11),)
    traffic = TrafficConfig(
        full_buffer_acs=r.choice([("BE",), ("BE",), (), ("BE", "BK")]),
        downlink_full_buffer_acs=r.choice([(), (), ("BE",)]),
        full_buffer_with_flows=r.random() < 0.7, full_buffer_on_vo_stas=r.random() < 0.7,
        vo_arrival_min=r.choice([0, 50, 2000]), vo_arrival_max=r.choice([60, 3000, 6000]),
    )
    if traffic.vo_arrival_min > traffic.vo_arrival_max:
        traffic.vo_arrival_min = 0
    windows = None
    if r.random() < 0.5 and num_sta >= 2:
        windows = {}
        for local in r.sample(range(1, num_sta + 1), r.randint(1, min(3, num_sta))):
            a = r.randrange(0, sim_time // 2)
            b = r.randrange(a + 1, sim_time)
            spans = [(a, b)]
            if r.random() < 0.4 and b + 2 < sim_time:
                spans.append((r.randrange(b + 1, sim_time), sim_time))
            windows[local] = spans
    bss = BssConfig(num_sta=num_sta, num_vo=num_vo, num_pedca=num_pedca, edca=edca, pedca=pedca, traffic=traffic,
                    flows=flows, vo_flows=vo_flows, downlink_vo_flows=downlink, activity_windows=windows,
                    agile_mode=r.choice([AgileMode.OFF, AgileMode.OFF, AgileMode.LOW, AgileMode.HIGH]))
    cfg = SimConfig(bss=[bss], sim_time=sim_time, seed=20261126 + case, strict_standard=False,
                    timing=paper_timing() if r.random() < 0.25 else TimingConfig(),
                    phy=PhyConfig(legacy_blind_tail_eifs=r.random() < 0.15, legacy_self_eifs=r.random() < 0.15),
                    trace=TraceConfig(frames=True, receptions=True))
    cuts = sorted({r.randrange(1, sim_time) for _ in range(r.choice([0, 3, 12]))})
    return cfg, cuts, [_random_action(r, wide=True) for _ in cuts]


def _targeted_config(case: int, attempt: int):
    """ICR 타이머 + 짧은 AC_VO 수명 + 세 AC 도착 + 촘촘한 경계 — DS-CTS 억제 만료 직후의 경계를 노린다."""
    r = random.Random(case * 104723 + attempt)
    num_sta = r.choice([2, 3, 4])
    edca = EdcaConfig(msdu_lifetime_us={"VO": r.choice([60, 90, 120, 200, 400])},
                      short_retry_limit=r.choice([2, 7]))
    pedca = PedcaConfig(cwds=r.choice([0, 1, 3]), psrc_threshold=r.choice([1, 2, 4]), qsrc_threshold=0,
                        require_qsrc_gate=False, enforce_psrc_limit=r.random() < 0.5,
                        icr_mode=r.choice(list(IcrMode)), ds_suppression_timer=r.choice([61, 137, 500]),
                        cwmin=7, cwmax=7, legacy_ds_cts_join=r.random() < 0.3)
    flows = (CbrFlow(ac="VO", msdu_bytes=200, period_us=r.choice([97, 211, 503])),
             CbrFlow(ac="VI", msdu_bytes=300, period_us=r.choice([53, 131, 389])),
             CbrFlow(ac="BE", msdu_bytes=300, period_us=r.choice([71, 173, 997])))
    bss = BssConfig(num_sta=num_sta, num_vo=num_sta, num_pedca=num_sta, edca=edca, pedca=pedca, flows=flows,
                    traffic=TrafficConfig(full_buffer_acs=()))
    sim_time = 12_000
    cfg = SimConfig(bss=[bss], sim_time=sim_time, seed=20261126 + case, strict_standard=False,
                    timing=paper_timing() if r.random() < 0.2 else TimingConfig(),
                    trace=TraceConfig(frames=True, receptions=True))
    cuts = sorted({r.randrange(1, sim_time) for _ in range(150)})
    return cfg, cuts, [_random_action(r, wide=False) for _ in cuts]


def _random_action(r: random.Random, wide: bool):
    """경계에서 적용할 행동(정책 창의 `apply_params` 흉내). None이면 그대로 진행."""
    a = r.random()
    if not wide:
        if a < 0.1:
            return ("params", dict(pedca={"cwds": r.choice([0, 1, 3, 7])}))
        if a < 0.13:
            return ("params", dict(pedca_enabled=r.random() < 0.6))
        return None
    if a < 0.25:
        return ("params", dict(pedca={"cwds": r.choice([0, 1, 3]), "psrc_threshold": r.choice([1, 2, 4])}))
    if a < 0.45:
        return ("params", dict(edca={"aifsn": {"VO": r.choice([2, 3, 4]), "BE": r.choice([3, 5, 7])},
                                     "cwmin": {"VO": r.choice([3, 7])}}))
    if a < 0.6:
        return ("params", dict(pedca_enabled=r.random() < 0.5))
    if a < 0.7:
        return ("params", dict(edca={"msdu_lifetime_us": {"VO": r.choice([1024, 4096])}}))
    if a < 0.8:
        return ("agile", r.choice(list(AgileMode)))
    return None


def _build(case: int):
    """설정 검증을 통과하는 첫 시도. case >= 10000은 표적 생성기."""
    make = _targeted_config if case >= 10000 else _random_config
    for attempt in range(200):
        try:
            Simulator(make(case, attempt)[0])
        except ValueError:
            continue
        return make(case, attempt)
    raise AssertionError(f"case {case}: 유효한 설정을 만들지 못했다")


def _run_case(case: int, flags: dict):
    cfg, cuts, actions = _build(case)
    for name, value in flags.items():
        setattr(cfg, name, value)
    sim = Simulator(cfg)
    snaps = []
    for cut, action in zip(cuts, actions):
        sim.run_until(cut)
        snaps.append(_state(sim))
        if action is None:
            continue
        try:
            if action[0] == "params":
                sim.apply_params(ParamAction(**action[1]))
            else:
                sim.apply_agile_mode(action[1])
        except ValueError as exc:  # 설정 조합상 거부되는 행동 — 두 경로에서 똑같이 거부되어야 한다
            snaps.append(("거부", str(exc)[:60]))
    sim.run_until(cfg.sim_time)
    snaps.append(_state(sim))
    return _outcome(sim, snaps), sim


#: 변형 시험으로 고른 case — 함께 위 표의 '무작위' 칸을 덮는다(조건마다 둘 이상이 잡도록 여유를 뒀다).
RANDOM_CASES = (500, 502, 505, 507, 511, 522, 524, 539)
#: 표적 case — 10002는 DS-CTS 억제 타이머 만료, 10011은 '새 송신 다음 µs'를 지운 변형본에서 실패한다.
TARGETED_CASES = (10002, 10011)


@pytest.mark.parametrize("case", RANDOM_CASES + TARGETED_CASES)
def test_random_configuration_matches_reference(case):
    ref, _ = _run_case(case, {})
    assert ref["frames"], "프레임이 하나도 없는 설정은 비교가 되지 않는다"
    for name, flags in FAST.items():
        got, sim = _run_case(case, flags)
        assert (sim.skipped_mac_ticks > 0) == ("jump_mac_events" in flags)
        _assert_same(ref, got, f"case {case} seed {20261126 + case} 모드 {name}")


# ----------------------------------------------------------------------------------------------------
# 2. 격자 밖 — 전원이 NAV로 막힌 동안의 예약 응답·TXOP 다음 송신·NAV 만료
# ----------------------------------------------------------------------------------------------------
def _off_grid(flags: dict, legacy: bool, rts_at: int, nav: int, f2: int):
    """STA 3의 프레임(없는 주소, Duration `nav`)이 AP까지 전원에게 NAV를 건 뒤의 교환.

    f2 == 0: STA 1이 `rts_at`에 RTS → AP의 CTS(RTS 끝 + SIFS) → STA 1의 DATA(CTS 끝 + SIFS) → AP의 Ack.
    f2 > 0: NAV 중인 STA 4에게 Ack를 요구하는 프레임이 `f2`에 시작 — 응답 시각이 누구의 격자와도 무관하다.
    유휴 격자를 가진 단말은 STA 3 하나뿐이라, 위 시각들은 각자의 조건으로만 방문된다.
    """
    bss = BssConfig(num_sta=4, num_vo=4, num_pedca=0, traffic=TrafficConfig(full_buffer_acs=()))
    sim = Simulator(SimConfig(sim_time=1400, seed=20261126, bss=[bss],
                              timing=paper_timing() if legacy else TimingConfig(),
                              trace=TraceConfig(frames=True, receptions=True), **flags))
    channel = sim.channel
    channel.transmit(Frame(kind=FrameKind.DATA, tx=3, rx=99, start_time=0, end_time=30, duration=nav))
    if f2:
        channel.transmit(Frame(kind=FrameKind.DATA, tx=3, rx=4, start_time=f2, end_time=f2 + 37, duration=48,
                               solicits=FrameKind.ACK))
    sim.run_until(rts_at)
    sender = sim.stations[1]
    sender.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=1, rx=0, start_time=0, end_time=1, ac="VO",
                                      enqueue_time=rts_at))
    if not f2:
        sender._start_txop(rts_at, "VO", channel, via_pedca=False)
    snaps = []
    for cut in (rts_at + 60, rts_at + 130, 900, 1400):
        sim.run_until(cut)
        snaps.append(_state(sim))
    delivered = sum(len(e.tx_success) for s in sim.stations for e in s.edcafs.values())
    return _outcome(sim, snaps), delivered


@pytest.mark.parametrize("legacy", [False, True])
def test_events_off_every_other_stations_slot_grid(legacy):
    delivered = 0
    for rts_at, nav, f2 in itertools.product(range(31, 49), (500, 503, 82), (0, 304)):
        ref, ok = _off_grid({}, legacy, rts_at, nav, f2)
        delivered += ok
        for name in ("jump", "all"):
            got, _ = _off_grid(FAST[name], legacy, rts_at, nav, f2)
            _assert_same(ref, got, f"격자 밖 옛타이밍={legacy} rts_at={rts_at} nav={nav} f2={f2} 모드 {name}")
    assert delivered, "교환이 한 번도 성공하지 않으면 응답·다음 송신 시각을 지나지 않은 것이다"


# ----------------------------------------------------------------------------------------------------
# 3. 타임아웃 훑기 — 응답을 기다리는 동안 남의 프레임이 시작하는 시각·길이·형식을 1 µs씩 민다
# ----------------------------------------------------------------------------------------------------
def _timeout_case(flags: dict, legacy: bool, arrival: int, length: int, fmt, solicit: bool, senders: int):
    """t=0에 STA `senders`대가 RTS를 내고(1대 = 정상 CTS, 2대 = 충돌), STA 3의 프레임이 `arrival`에 시작한다."""
    bss = BssConfig(num_sta=4, num_vo=4, num_pedca=2, pedca=PedcaConfig(qsrc_threshold=1))
    sim = Simulator(SimConfig(sim_time=700, seed=20261126, bss=[bss],
                              timing=paper_timing() if legacy else TimingConfig(),
                              trace=TraceConfig(frames=True, receptions=True), **flags))
    for sta in sim.stations[1:1 + senders]:
        sta.edcafs["VO"].enqueue(Frame(kind=FrameKind.DATA, tx=sta.id, rx=0, start_time=0, end_time=1, ac="VO",
                                       enqueue_time=0))
        sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    extra = dict(ppdu_format=fmt) if fmt is not None else {}
    sim.channel.transmit(Frame(kind=FrameKind.DATA, tx=3, rx=4 if solicit else 0, start_time=arrival,
                               end_time=arrival + length, duration=60 if solicit else 0,
                               solicits=FrameKind.ACK if solicit else None, **extra))
    snaps = []
    for cut in (97, 98, 130, 400, 700):
        sim.run_until(cut)
        snaps.append(_state(sim))
    return _outcome(sim, snaps)


@pytest.mark.parametrize(("legacy", "senders"), [(False, 2), (True, 2), (False, 1)])
def test_foreign_frame_swept_across_the_response_timeout(legacy, senders):
    # 표준 타임아웃 끝 = RTS 끝(52) + 45 = 97 µs, 옛 규칙 = 52 + 16 + 24 + 44 = 136 µs. 수신 시작이 그 앞·같은 틱·
    # 뒤에 오는 경우를 모두 지난다(non-HT 20 µs, 그 밖 24 µs).
    arrivals = range(66, 82) if not legacy else range(105, 121)
    for arrival, length, fmt, solicit in itertools.product(
            arrivals, (1, 20, 21, 25, 52), (None, PpduFormat.NON_HT), (False, True)):
        ref = _timeout_case({}, legacy, arrival, length, fmt, solicit, senders)
        for name in ("jump", "all"):
            got = _timeout_case(FAST[name], legacy, arrival, length, fmt, solicit, senders)
            _assert_same(ref, got, f"타임아웃 옛타이밍={legacy} 송신={senders} 시작={arrival} 길이={length} "
                                   f"형식={fmt} 응답요구={solicit} 모드 {name}")
