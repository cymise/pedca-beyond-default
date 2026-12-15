"""legacy 버전에서 실제로 발생했던 버그에 대한 회귀 테스트.

각 테스트는 legacy 코드의 어느 부분이 왜 깨졌는지를 명시한다.
"""

import pytest

from pedca_sim import SimConfig, Simulator
from pedca_sim.config import AC_LIST


def _run(sim_time=400_000, **kwargs):
    kwargs.setdefault("num_sta", 10)
    kwargs.setdefault("num_vo", 4)
    kwargs.setdefault("num_pedca", 2)
    kwargs.setdefault("seed", 7)
    cfg = SimConfig(sim_time=sim_time, **kwargs)
    sim = Simulator(cfg)
    return sim, sim.run()


# ----------------------------------------------------------------------
# [BUG-1] configure_hidden_nodes 무한 루프
# ----------------------------------------------------------------------
@pytest.mark.parametrize("num_hidden", [1, 2, 3, 4, 5, 8, 9])
@pytest.mark.parametrize("seed", [0, 1, 2, 3, 7])
def test_hidden_node_setup_always_terminates(num_hidden, seed):
    """legacy: `while any(degree < d)` 안에서 이미 연결된 쌍만 계속 뽑히면
    루프 본문이 no-op이 되어 영원히 끝나지 않았다. 시뮬레이션이 시작되기 전에
    멈추기 때문에 '알 수 없는 이유로 멈춘다'로 보였다.

    수정: 진행이 없으면 빠져나오는 반복 상한을 둔다.
    """
    cfg = SimConfig(
        sim_time=1, num_sta=10, num_vo=4, num_pedca=2,
        num_hidden=num_hidden, seed=seed,
    )
    sim = Simulator(cfg)  # 여기서 멈추면 테스트가 타임아웃된다
    for sta in sim.non_ap_stations:
        # 히든 노드 관계는 항상 대칭이어야 한다
        for peer_id in sta.hidden_nodes:
            peer = next(s for s in sim.stations if s.id == peer_id)
            assert sta.id in peer.hidden_nodes


# ----------------------------------------------------------------------
# [BUG-2] 큐가 비지 않아 같은 프레임이 무한 재전송
# ----------------------------------------------------------------------
def test_vo_success_count_matches_arrival_rate():
    """전송 성공 시 큐 헤드를 꺼내지 않으면 같은 프레임이 계속 성공 처리되어
    성공 건수가 실제 생성량의 수 배로 부풀고, 지연도 무한히 커진다.
    """
    sim_time = 500_000
    sim, res = _run(sim_time=sim_time)
    # 평균 도착 간격 16ms, VO STA 4대
    expected = 4 * sim_time / 16_000
    actual = len(res.latencies("VO"))
    assert 0.6 * expected <= actual <= 1.4 * expected, (
        f"VO 성공 {actual}건은 예상 도착량 {expected:.0f}건과 크게 다르다"
    )


def test_no_frame_counted_twice():
    """동일 프레임 객체가 성공 목록에 두 번 들어가면 안 된다."""
    sim, _ = _run()
    for sta in sim.stations:
        for ac in AC_LIST:
            frames = sta.edcafs[ac].tx_success
            assert len({id(f) for f in frames}) == len(frames)


def test_latency_is_bounded():
    """지연이 시뮬레이션 시간 규모로 발산하지 않아야 한다."""
    sim_time = 500_000
    _, res = _run(sim_time=sim_time)
    latencies = res.latencies("VO")
    assert latencies
    assert max(latencies) < sim_time / 2


# ----------------------------------------------------------------------
# [BUG-3] 백오프 카운터가 -1에 머무름
# ----------------------------------------------------------------------
def test_backoff_never_negative():
    """legacy는 백오프를 -1까지 내리고 -1에서 전송 판정을 했는데,
    전송 후 초기화되지 않는 경로가 있어 매 슬롯마다 전송 조건이 참이 되었다.
    """
    sim, _ = _run(sim_time=200_000)
    for sta in sim.stations:
        for ac in AC_LIST:
            bo = sta.edcafs[ac].backoff
            assert bo is None or bo >= 0, f"STA{sta.id} {ac} backoff={bo}"


def test_cw_stays_within_bounds():
    sim, _ = _run(sim_time=200_000)
    for sta in sim.stations:
        for ac in AC_LIST:
            e = sta.edcafs[ac]
            assert e.cwmin <= e.cw <= e.cwmax
            assert 0 <= e.qsrc <= e.short_retry_limit


# ----------------------------------------------------------------------
# [BUG-4] 전역 프레임 템플릿 오염
# ----------------------------------------------------------------------
def test_frames_are_independent_objects():
    """legacy PEDCA_sim.py 의 `rtsframe = Template_RTS` (copy 누락) 때문에
    전역 템플릿이 통째로 오염되어 모든 STA의 RTS duration이 뒤섞였다.
    """
    sim, _ = _run(sim_time=200_000)
    all_frames = [
        f
        for sta in sim.stations
        for ac in AC_LIST
        for f in sta.edcafs[ac].tx_success
    ]
    assert len({id(f) for f in all_frames}) == len(all_frames)
    # 서로 다른 STA의 프레임은 서로 다른 tx를 가진다
    by_tx = {}
    for f in all_frames:
        by_tx.setdefault(f.tx, set()).add(f.ac)
    assert len(by_tx) > 1


# ----------------------------------------------------------------------
# [BUG-5] TXOP 상태가 초기화되지 않고 남음
# ----------------------------------------------------------------------
def test_no_sta_stuck_in_txop():
    """legacy는 실패 경로에서 txac/txframe/txindex 중 일부만 초기화해서
    STA가 영구히 '전송 중' 상태로 남을 수 있었다 (livelock).
    """
    sim, _ = _run(sim_time=400_000)
    for sta in sim.stations:
        if sta.txop is None:
            continue
        # 남아있다면 아직 응답 대기 시한 안이어야 한다
        assert sta.txop.timeout_at >= sim.clock - 1, (
            f"STA{sta.id} 가 만료된 TXOP({sta.txop.stage})에 갇혀 있다"
        )


def test_every_sta_makes_progress():
    """모든 STA가 시뮬레이션 동안 최소 한 번은 전송에 성공해야 한다 (기아 없음)."""
    sim, res = _run(sim_time=800_000)
    for sta in sim.non_ap_stations:
        total = sum(len(sta.edcafs[ac].tx_success) for ac in AC_LIST)
        assert total > 0, f"STA{sta.id} 가 한 번도 전송하지 못했다"


# ----------------------------------------------------------------------
# 재현성
# ----------------------------------------------------------------------
def test_same_seed_gives_same_result():
    """legacy는 random 전역 상태를 써서 재현이 불가능했다."""
    _, a = _run(sim_time=200_000, seed=123)
    _, b = _run(sim_time=200_000, seed=123)
    assert a.latencies("VO") == b.latencies("VO")


def test_different_seed_gives_different_result():
    _, a = _run(sim_time=200_000, seed=1)
    _, b = _run(sim_time=200_000, seed=2)
    assert a.latencies("VO") != b.latencies("VO")


# ----------------------------------------------------------------------
# [BUG-11] EIFS 플래그가 정상 수신 전까지 계속 유지됨
# ----------------------------------------------------------------------
def _eifs_scenario(cause_error: bool):
    """오류 수신(또는 정상 수신) 후, 자기 전송만 반복했을 때의 use_eifs 상태."""
    from pedca_sim.frames import Frame, FrameKind

    cfg = SimConfig(sim_time=1, num_sta=4, num_vo=2, num_pedca=0, seed=1)
    sim = Simulator(cfg)
    ch, sta = sim.channel, sim.stations[3]

    ch.transmit(Frame(kind=FrameKind.RTS, tx=1, rx=0, start_time=0, end_time=52, duration=200))
    if cause_error:  # 겹치는 프레임 하나 더 -> FCS 오류
        ch.transmit(Frame(kind=FrameKind.RTS, tx=2, rx=0, start_time=0, end_time=52, duration=200))
    for t in range(0, 60):
        sta._receive(t, ch)
        sta.medium.update(t, sta._medium_busy(t, ch))
        ch.prune(t)
    after_rx = sta.medium.use_eifs

    # 이후 자기 전송으로만 busy 발생 (수신 이벤트 없음)
    for cycle in range(3):
        base = 300 + cycle * 400
        f = Frame(kind=FrameKind.DATA, tx=3, rx=0, start_time=base, end_time=base + 150, duration=0)
        ch.transmit(f)
        sta._tx_busy_until = f.end_time
        for t in range(base, base + 300):
            sta._receive(t, ch)
            sta.medium.update(t, sta._medium_busy(t, ch))
            ch.prune(t)
    return after_rx, sta.medium.use_eifs


def test_eifs_applies_after_fcs_error():
    """802.11-2020 §10.3.2.3.7: FCS 오류 수신 후 EIFS를 써야 한다."""
    after_rx, _ = _eifs_scenario(cause_error=True)
    assert after_rx is True


def test_eifs_clears_on_next_busy_period():
    """§10.23.2.4: 다음 IFS는 '그 busy 구간이 어떻게 끝났는가'로 정해진다.

    오류 수신 후 자기 전송으로 busy가 생기면, 그 구간은 오류 수신으로 끝난 것이
    아니므로 다음 IFS는 EIFS가 아니라 AIFS여야 한다.

    (버그: use_eifs를 '정상 수신이 있을 때만' 껐기 때문에, 정상 수신이 없는 STA는
     슬롯 경계마다 AIFS 31us 대신 EIFS 76us를 영구히 사용했다.)
    """
    _, after_own_tx = _eifs_scenario(cause_error=True)
    assert after_own_tx is False, "오류 수신 후 EIFS가 무한히 유지된다"


def test_no_eifs_after_clean_reception():
    """정상 수신으로 끝난 busy 구간 뒤에는 EIFS를 쓰지 않는다."""
    after_rx, after_own_tx = _eifs_scenario(cause_error=False)
    assert after_rx is False
    assert after_own_tx is False


def test_eifs_formula_matches_standard():
    """§10.3.2.3.7 + §10.3.7: EDCA는 EIFS - DIFS + AIFS[AC] 를 쓴다.

    EIFS = aSIFSTime + ACKTxTime + DIFS 이므로
    EIFS - DIFS + AIFS[AC] = aSIFSTime + ACKTxTime + AIFS[AC].

    여기서 ACKTxTime은 "lowest PHY mandatory rate"(6 Mb/s)의 Ack 길이 44 µs다(식 (10-7)) —
    응답 Ack 길이(12 Mb/s 32 µs)와 다른 필드(`eifs_ack_tx_time`)다(결정 126, 127, 감사 §3.2).
    """
    cfg = SimConfig(sim_time=1, num_sta=4, num_vo=2, num_pedca=0)
    sta = Simulator(cfg).stations[1]
    t = cfg.timing
    assert (t.eifs_ack_tx_time, t.ack_tx_time) == (44, 32)
    for ac in AC_LIST:
        edcaf = sta.edcafs[ac]
        assert edcaf.eifs(t) == t.sifs_time + t.eifs_ack_tx_time + edcaf.aifs(t)
    assert sta.edcafs["VO"].eifs(t) == 16 + 44 + 34 == 94
