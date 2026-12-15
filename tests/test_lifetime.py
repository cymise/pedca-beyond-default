"""MSDU lifetime 폐기 검증 (pedca_sim/edcaf.py::expire_lifetime).

IEEE P802.11REVmf D2.1 §10.23.2.12.1 ¶1–¶2: QoS STA는 MSDU가 MAC에 전달된 시점부터
transmit MSDU timer를 유지하고, AC별 dot11EDCATableMSDULifetime을 초과하면 재시도를
중단하고 그 MSDU를 **폐기**한다. Annex C.3(dot11EDCAEntry 6)의 DEFVAL은 500 TU다.

**가장 중요한 성질: 기본(빈 dict)에서 동작이 바뀌지 않는다.** 폐기 경로가 하나 늘면
발표된 두 논문의 재현 기준선이 깨지므로, shadowing·trace와 같은 opt-in 규칙을 따른다.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import pytest

from pedca_sim import CbrFlow, SimConfig, Simulator
from pedca_sim.config import (
    AC_LIST,
    MSDU_LIFETIME_DEFAULT_US,
    AgileMode,
    BssConfig,
    EdcaConfig,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.edcaf import Edcaf
from pedca_sim.frames import Frame, FrameKind
from pedca_sim.phy import vo_txop_duration

LIFETIME = 10_000


def _edcaf(lifetime: int | None = LIFETIME, limit: int = 7) -> Edcaf:
    return Edcaf(
        ac="VO", aifsn=2, cwmin=3, cwmax=63,
        short_retry_limit=limit, rng=random.Random(0), lifetime_us=lifetime,
    )


def _frame(enqueue_time: int = 0, frame_id: int = 0) -> Frame:
    return Frame(
        kind=FrameKind.DATA, tx=1, rx=0, start_time=0, end_time=1,
        ac="VO", enqueue_time=enqueue_time, frame_id=frame_id,
    )


def _sim(lifetime: dict | None = None, **kw) -> Simulator:
    kw.setdefault("sim_time", 1)
    kw.setdefault("num_sta", 4)
    kw.setdefault("num_vo", 2)
    kw.setdefault("num_pedca", 0)
    kw.setdefault("seed", 1)
    if lifetime is not None:
        kw["edca"] = EdcaConfig(msdu_lifetime_us=lifetime)
    return Simulator(SimConfig(**kw))


# ======================================================================
# 표준 값
# ======================================================================
def test_default_lifetime_is_500_tu():
    """Annex C.3 dot11EDCAEntry 6: UNITS TUs, DEFVAL 500. 1 TU = 1024 us."""
    assert MSDU_LIFETIME_DEFAULT_US == 500 * 1024 == 512_000


# ======================================================================
# 기본은 미적용 — 하드 제약
# ======================================================================
def test_default_config_applies_no_lifetime():
    assert EdcaConfig().msdu_lifetime_us == {}
    sim = _sim()
    for sta in sim.stations:
        assert sta._lifetime_acs == ()
        for ac in AC_LIST:
            assert sta.edcafs[ac].lifetime_us is None


def test_expire_is_a_noop_without_lifetime():
    """미적용이면 아무리 오래된 프레임도 건드리지 않는다."""
    e = _edcaf(lifetime=None)
    e.enqueue(_frame(enqueue_time=0))
    assert e.expire_lifetime(10**9) == 0
    assert len(e.queue) == 1
    assert e.tx_lifetime_dropped == []


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_unreachable_lifetime_does_not_change_behaviour(seed):
    """시뮬레이션 시간보다 긴 lifetime = 한 번도 발동하지 않음 -> 동작 완전 동일.

    발동하지 않는 기능이 결과를 바꾸면 난수를 소비했거나 제어 흐름에 개입한 것이다.
    """
    base = dict(sim_time=200_000, num_sta=8, num_vo=4, num_pedca=2, seed=seed)
    off = Simulator(SimConfig(**base)).run()
    on = Simulator(
        SimConfig(**base, edca=EdcaConfig(msdu_lifetime_us={ac: 10**9 for ac in AC_LIST}))
    ).run()
    for a, b in zip(off.sta_stats, on.sta_stats):
        assert a.latencies == b.latencies
        assert a.dropped == b.dropped
        assert a.internal_collisions == b.internal_collisions
        assert a.external_failures == b.external_failures
        assert a.ds_transmitted == b.ds_transmitted
        assert sum(b.lifetime_dropped.values()) == 0


# ======================================================================
# 폐기 판정
# ======================================================================
def test_old_head_is_discarded_and_recorded():
    e = _edcaf()
    e.enqueue(_frame(enqueue_time=0))
    assert e.expire_lifetime(LIFETIME) == 1
    assert not e.queue
    assert [f.frame_id for f in e.tx_lifetime_dropped] == [0]
    # 폐기 시각이 end_time에 남는다 -> 지연 통계를 뽑을 수 있다
    assert e.tx_lifetime_dropped[0].end_time == LIFETIME


@pytest.mark.parametrize(
    "age,expect_dropped",
    [(LIFETIME - 1, False), (LIFETIME, True), (LIFETIME + 1, True)],
)
def test_boundary_is_inclusive(age, expect_dropped):
    """경계는 **도달 시점**(`>=`)이다. 표준 문구와의 차이를 여기에 못박는다.

    §10.23.2.12.1 ¶2는 lifetime을 '초과(exceeds)'로 규정하므로, 문면 그대로라면
    `>` 여야 하고 나이 == lifetime 인 MSDU는 아직 살아 있다. 구현은 `>=` 를 써서
    도달 시점에 폐기한다 — 즉 표준보다 **1 us 이르다**.

    **그 1 us는 관측될 수 없다.** 검사가 lazy이기 때문이다: 만료 순간이 아니라
    다음 채널 접근 시도(`sta.py::_channel_access`)에서만 돌아가므로, 실제 폐기
    시각은 어느 규칙을 쓰든 만료 시각보다 뒤다. 두 규칙이 갈라지려면 나이가
    정확히 lifetime인 바로 그 틱에 채널 접근이 일어나고 그 틱에 전송까지
    성공해야 하는데, 그때 폐기되는 프레임은 어차피 그 전송에 실려 나가지 못한다.
    (docs/GUIDE.md §8 이탈점 표에 같은 내용이 기록되어 있다.)

    아래는 그 `>=` 경계 자체를 고정한다 — 나이 lifetime-1 은 생존, lifetime 은 폐기.
    """
    e = _edcaf()
    e.enqueue(_frame(enqueue_time=0))
    dropped = e.expire_lifetime(age)
    assert bool(dropped) is expect_dropped
    assert len(e.queue) == (0 if expect_dropped else 1)


def test_prefix_scan_stops_at_first_live_frame():
    """FIFO라 enqueue_time이 단조 -> 앞에서부터 보다가 처음 살아있는 것에서 멈춘다."""
    e = _edcaf()
    for i, t in enumerate((0, 100, LIFETIME, LIFETIME + 500)):
        e.enqueue(_frame(enqueue_time=t, frame_id=i))
    # now = LIFETIME + 200 -> 0, 100 만 만료 (200, LIFETIME+500 은 생존)
    assert e.expire_lifetime(LIFETIME + 200) == 2
    assert [f.frame_id for f in e.queue] == [2, 3]
    assert [f.frame_id for f in e.tx_lifetime_dropped] == [0, 1]


def test_lifetime_drop_is_counted_apart_from_retry_drop():
    """폐기 근거가 다르므로 집계도 분리된다 (retry limit vs. lifetime)."""
    e = _edcaf(limit=2)
    e.enqueue(_frame(enqueue_time=0, frame_id=0))       # 재시도 한도로 폐기시킬 것
    e.enqueue(_frame(enqueue_time=0, frame_id=1))       # lifetime으로 폐기시킬 것
    e.on_failure(now=1)
    assert e.on_failure(now=2) is True                  # frame 0 -> tx_dropped
    assert [f.frame_id for f in e.tx_dropped] == [0]
    assert e.tx_lifetime_dropped == []

    e.expire_lifetime(LIFETIME)
    assert [f.frame_id for f in e.tx_dropped] == [0]    # 기존 집계는 그대로
    assert [f.frame_id for f in e.tx_lifetime_dropped] == [1]


def test_expire_does_not_touch_qsrc_or_cw():
    """폐기는 §10.23.2.12.1(MSDU 단위), CW/QSRC 갱신은 §10.23.2.2 ¶3(실패 처리).

    lifetime 만료는 전송 실패가 아니므로 경쟁 상태를 움직일 근거가 없다.
    """
    e = _edcaf()
    e.enqueue(_frame(enqueue_time=0))
    e.on_failure(now=1)                      # CW를 한 번 키워 둔다
    cw, qsrc, backoff = e.cw, e.qsrc, e.backoff
    assert qsrc == 1 and cw > e.cwmin
    e.expire_lifetime(LIFETIME)
    assert (e.cw, e.qsrc, e.backoff) == (cw, qsrc, backoff)


def test_expired_head_does_not_carry_retry_count_to_next_frame():
    """폐기된 head의 retry count가 다음 프레임으로 새지 않는다."""
    e = _edcaf()
    e.enqueue(_frame(enqueue_time=0, frame_id=0))
    e.enqueue(_frame(enqueue_time=LIFETIME, frame_id=1))
    e.on_failure(now=1)
    assert e.queue[0].retry_count == 1
    e.expire_lifetime(LIFETIME)
    assert e.queue[0].frame_id == 1
    assert e.queue[0].retry_count == 0


# ======================================================================
# STA 연결 지점
# ======================================================================
def test_channel_access_expires_queued_frames():
    sim = _sim(lifetime={"VO": LIFETIME})
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    vo.enqueue(_frame(enqueue_time=0))
    sta._channel_access(LIFETIME - 1, sim.channel)
    assert len(vo.queue) == 1
    sta._channel_access(LIFETIME, sim.channel)
    assert not vo.queue
    assert len(vo.tx_lifetime_dropped) == 1


def test_acs_without_lifetime_are_untouched():
    """설정된 AC만 만료 검사를 받는다."""
    sim = _sim(lifetime={"VO": LIFETIME})
    sta = sim.non_ap_stations[0]
    assert sta._lifetime_acs == ("VO",)
    sta.edcafs["BE"].enqueue(_frame(enqueue_time=0))
    sta._channel_access(10 * LIFETIME, sim.channel)
    assert len(sta.edcafs["BE"].queue) == 1


def test_expiry_is_deferred_until_the_txop_ends():
    """TXOP이 도는 동안 만료 폐기가 유예된다 — 그리고 **그 유예가 왜 필요한가**.

    전송 중인 head를 pop해 버리면 그 TXOP이 끝날 때 `_complete_txop -> on_failure`가
    큐에 남은 **다음** 프레임의 retry count를 대신 올린다 (on_failure는 head가 그
    TXOP의 프레임이라는 전제로 frame retry count와 QSRC를 동기시킨다). 즉 실패의
    책임이 엉뚱한 MSDU에 청구된다.

    유예를 담당하는 것은 `_channel_access` **첫 줄의 이른 반환**이므로, 여기서는
    `sta.update()` — 실제 진입점 — 을 태워서 결합을 확인한다. (이전 판은
    `_channel_access`를 직접 부르고 `sta.txop`을 손으로 세팅해서, 그 이른 반환만
    확인할 뿐 위의 결합은 건드리지 못했다.)
    """
    lifetime = 20
    sim = _sim(lifetime={"VO": lifetime})
    sta = sim.non_ap_stations[0]
    vo = sta.edcafs["VO"]
    vo.enqueue(_frame(enqueue_time=0, frame_id=0))
    vo.enqueue(_frame(enqueue_time=0, frame_id=1))

    # 실제 TXOP을 연다 (RTS가 매체에 나간다). CTS 타임아웃 전까지는 진행 중이다.
    sta._start_txop(0, "VO", sim.channel, via_pedca=False)
    assert sta.txop is not None
    # 아직 타임아웃 처리 전. 표준 응답 타임아웃(2026-11-23)은 timeout_at **그 틱**에 판정하므로
    # 한 틱 앞을 쓴다(옛 규칙은 now > timeout_at).
    now = sta.txop.timeout_at - 1
    assert now > lifetime, "이 시각에 두 프레임 모두 이미 만료 나이여야 한다"

    sta.update(now, sim.channel)
    assert sta.txop is not None, "TXOP이 먼저 끝나 버려 시나리오가 성립하지 않았다"
    assert [f.frame_id for f in vo.queue] == [0, 1], "TXOP 중인데 head가 사라졌다"

    # TXOP 실패 -> 책임은 **실제로 전송된** head(frame 0)에 청구되어야 한다.
    sta._complete_txop(now, success=False)
    assert vo.queue[0].frame_id == 0 and vo.queue[0].retry_count == 1
    assert vo.queue[1].retry_count == 0, "다음 프레임이 남의 실패를 뒤집어썼다"

    # TXOP이 끝나면 같은 검사가 곧바로 돈다.
    sta.update(now + 1, sim.channel)
    assert not vo.queue
    assert [f.frame_id for f in vo.tx_lifetime_dropped] == [0, 1]


def test_expiry_runs_even_while_medium_is_busy():
    """transmit MSDU timer는 매체 상태와 무관하게 간다 (§10.23.2.12.1 ¶1)."""
    sim = _sim(lifetime={"VO": LIFETIME})
    sta = sim.non_ap_stations[0]
    sta.medium.busy = True
    sta.edcafs["VO"].enqueue(_frame(enqueue_time=0))
    sta._channel_access(LIFETIME, sim.channel)
    assert not sta.edcafs["VO"].queue


# ======================================================================
# 시뮬레이션 통합
# ======================================================================
def _overload(seed: int = 5, lifetime: int | None = None) -> SimConfig:
    """AC_VO 도착 간격을 300~400 us로 줄여 큐를 일부러 밀리게 한다.

    docs/DESIGN-traffic.md §4b(1)의 실측 설정이다 — 집성이 없어 TXOP당 MSDU가
    하나뿐이라, 이 부하에서는 지연이 100 ms 규모로 발산한다.
    """
    kw = dict(
        sim_time=300_000, num_sta=8, num_vo=8, num_pedca=2, seed=seed,
        traffic=TrafficConfig(vo_arrival_min=300, vo_arrival_max=400),
    )
    if lifetime is not None:
        kw["edca"] = EdcaConfig(msdu_lifetime_us={"VO": lifetime})
    return SimConfig(**kw)


def test_lifetime_bounds_queueing_delay():
    """과부하에서 lifetime을 켜면 **성공 프레임의 지연에 상한**이 생긴다.

    상한의 유도: 프레임이 TXOP을 시작할 수 있는 것은 같은 틱에 만료 검사를 통과한
    경우뿐이므로 시작 시점의 나이 < lifetime 이고, 거기에 TXOP 1회 길이
    (RTS+CTS+DATA+ACK+3·SIFS)가 더해진 것이 최대다.
    """
    cfg_off, cfg_on = _overload(), _overload(lifetime=20_000)
    off = Simulator(cfg_off).run()
    on = Simulator(cfg_on).run()

    bound = 20_000 + vo_txop_duration(190, cfg_on.phy, cfg_on.timing)
    assert max(off.latencies("VO")) > 5 * bound, "과부하 설정이 아니다 (기준선이 무의미)"
    assert max(on.latencies("VO")) <= bound
    assert on.mean_latency("VO") < off.mean_latency("VO")


def test_overload_drops_are_reported_as_lifetime_not_retry():
    on = Simulator(_overload(lifetime=20_000)).run()
    off = Simulator(_overload()).run()
    assert on.summary()["lifetime_dropped"] > 0
    assert off.summary()["lifetime_dropped"] == 0
    # 설정하지 않은 AC는 한 건도 폐기되지 않는다
    assert all(s.lifetime_dropped["BE"] == 0 for s in on.sta_stats)
    # 재시도 폐기는 오히려 줄어든다 — 한도에 닿기 전에 lifetime이 먼저 걷어낸다
    assert sum(s.dropped["VO"] for s in on.sta_stats) < sum(
        s.dropped["VO"] for s in off.sta_stats
    )


def test_lifetime_does_not_strand_a_pedca_sta():
    """lifetime 폐기는 P-EDCA short contention 중에 AC_VO 큐를 **비울 수 있다.**

    §37.2.2 ¶5/¶6이 상정하지 않은 상태다 (sta.py `_channel_access`의 NOTE 참조).
    실제로 STA가 정지하지 않는지 — 즉 다른 EDCAF가 영구히 suspended로 남거나
    한 STA가 전송을 못 하게 되지 않는지 — 고정해 둔다.
    """
    cfg = _overload(lifetime=5_000)
    cfg.num_pedca = 4
    sim = Simulator(cfg)
    sim.run()
    for sta in sim.non_ap_stations:
        assert sta.edcafs["VO"].tx_success, f"STA{sta.id} 가 한 번도 성공하지 못했다"
        for ac in ("VI", "BE", "BK"):
            if sta.edcafs[ac].suspended:
                assert sta.pedca.contending, (
                    f"STA{sta.id} {ac} 가 contention 밖에서 suspended로 남았다"
                )


@dataclass(frozen=True)
class _OneShotVo:
    """t=`at` 에 AC_VO MSDU 하나. 그 뒤로는 도착이 없다.

    "AC_VO 도착이 끊긴다"를 만들기 위한 것이다 — legacy CBR은 10~22 ms마다 새
    프레임을 넣어서 정지 상태를 우연히 풀어 버린다.
    """

    ac: str = "VO"
    at: int = 2_000
    msdu_bytes: int = 160

    def next_arrivals(self, now, rng):
        return [(self.at, self.msdu_bytes)] if now <= self.at else []


def test_lifetime_does_not_freeze_a_pedca_sta_on_an_idle_medium():
    """short contention 중 AC_VO 큐가 lifetime 폐기로 비면 contention을 끝내야 한다.

    §37.2.2 ¶2는 contention 동안 AC_VO 이외 EDCAF를 정지시킨다. ¶5/¶6이 규정하는
    종료 사유는 "TXOP 획득 후 종료"와 "매체 busy" 둘뿐인데, 표준 아래에서 AC_VO
    큐가 비는 경로가 성공적 TXOP뿐이라 그것으로 충분했다. lifetime 폐기가 세 번째
    경로를 만든다.

    그 상태를 방치하면 STA가 **영구히 멈춘다**: 큐가 비어 AC_VO 후보가 없고,
    P-EDCA 슬롯 경계 처리는 `not contending` 아래에 있어 다시 돌지 않으며,
    VI/BE/BK는 suspended다. 아무것도 전송하지 않으니 매체가 busy가 되지 않고,
    그래서 ¶6의 종료 조건도 영원히 성립하지 않는다.

    AC_VO 도착이 끊긴 플로우 + 혼자 있는 BSS(매체가 영영 idle)로 그 상황을 만든다.
    `test_lifetime_does_not_strand_a_pedca_sta`가 이것을 못 잡는 이유는 그쪽이
    과부하 시나리오라 매체가 곧 busy가 되어 ¶6으로 빠져나오기 때문이다.
    """
    bss = BssConfig(
        num_sta=1, num_vo=1, num_pedca=1,
        # QSRC 게이트 없이 곧바로 DS-CTS를 보내는 논문 모델. 혼자 있는 STA는
        # 충돌하지 않아 QSRC가 오르지 않으므로 D2.0 게이트로는 시나리오가 안 만들어진다.
        pedca=paper_compat_pedca(),
        flows=(_OneShotVo(), CbrFlow(ac="BE", period_us=500, msdu_bytes=1_000)),
        # short contention(백오프 U[0,7] 슬롯) 안에 만료되도록 짧게 잡는다.
        edca=EdcaConfig(msdu_lifetime_us={"VO": 40}),
    )
    sim = Simulator(SimConfig(sim_time=200_000, seed=1, bss=[bss]))
    sim.run()
    sta = sim.non_ap_stations[0]
    vo, be = sta.edcafs["VO"], sta.edcafs["BE"]

    # --- 전제 조건: 이 시나리오가 실제로 그 상태를 만들었는가 (vacuous 방지) ---
    assert sta.pedca.ds_transmitted == 1, "DS-CTS가 나가지 않아 시나리오가 성립하지 않았다"
    assert len(vo.tx_lifetime_dropped) == 1, "AC_VO 프레임이 contention 중에 만료되지 않았다"
    assert not vo.tx_success

    # --- 본 검증 ---
    assert not sta.pedca.contending, "AC_VO 큐가 빈 채로 short contention이 끝나지 않았다"
    for ac in ("VI", "BE", "BK"):
        assert not sta.edcafs[ac].suspended, f"AC_{ac} 가 영구히 suspended로 남았다"
    # 매체가 계속 idle이므로, 정지가 풀리지 않으면 AC_BE는 여기서 완전히 굶는다.
    assert len(be.tx_success) > 300, (
        f"AC_BE 성공 {len(be.tx_success)}건 (도착 400건) — STA가 정지했다"
    )


def test_config_summary_exposes_lifetime():
    sim = Simulator(_overload(lifetime=20_000))
    assert sim.config_summary()["msdu_lifetime_us"] == [{"VO": 20_000}]
    assert Simulator(_overload()).config_summary()["msdu_lifetime_us"] == [{}]


# ======================================================================
# 설정 검증
# ======================================================================
@pytest.mark.parametrize("bad", [{"VO": 0}, {"VO": -1}, {"BE": -512_000}])
def test_non_positive_lifetime_is_rejected(bad):
    with pytest.raises(ValueError, match="양수"):
        EdcaConfig(msdu_lifetime_us=bad)


def test_unknown_ac_is_rejected():
    with pytest.raises(ValueError, match="AC가 아니다"):
        EdcaConfig(msdu_lifetime_us={"PEDCA": 512_000})


def test_with_agile_mode_preserves_lifetime():
    """에이전트가 런타임에 만드는 사본에서 설정이 조용히 사라지면 안 된다."""
    cfg = SimConfig(edca=EdcaConfig(msdu_lifetime_us={"VO": 512_000}))
    clone = cfg.with_agile_mode(AgileMode.HIGH)
    assert clone.edca.msdu_lifetime_us == {"VO": 512_000}
    # 사본이므로 원본과 dict를 공유하지 않는다
    clone.edca.msdu_lifetime_us["VO"] = 1
    assert cfg.edca.msdu_lifetime_us == {"VO": 512_000}
