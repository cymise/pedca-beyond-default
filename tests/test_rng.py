"""난수 스트림 분리 검증 (pedca_sim/rng.py).

분리 이전에는 토폴로지 · 트래픽 · 백오프 · 처리 순서가 단일 스트림을 공유해서,
P-EDCA를 켜고 끄는 것만으로 AC_VO 도착 시각이 갈라졌다 (seed 1에서 t=28 ms부터,
seed 3에서는 도착 개수까지 76 vs 77). '같은 seed'로 비교한 두 조건이 실제로는
서로 다른 트래픽을 받고 있었다는 뜻이라, 관측된 차이에 P-EDCA 효과와 난수 발산이
섞였다. 아래 테스트가 그 회귀를 막는다.
"""

from __future__ import annotations

import pytest

from pedca_sim import AgileMode, SimConfig, Simulator
from pedca_sim.rng import RngStreams, derive_seed

SIM_TIME = 300_000


def arrival_times(pedca_on=True, num_sta=10, num_vo=4, seed=1, agile=None):
    """AC_VO 프레임이 큐에 들어간 시각을 STA별로 기록한다."""
    cfg = SimConfig(sim_time=SIM_TIME, num_sta=num_sta, num_vo=num_vo,
                    num_pedca=2, seed=seed)
    cfg.pedca.enabled = pedca_on
    if agile is not None:
        cfg.agile_mode = agile
        cfg.apply_agile_mode()
    sim = Simulator(cfg)
    seq: dict[int, list[int]] = {}
    original = sim.traffic.step

    def traced(sta, now):
        before = len(sta.edcafs["VO"].queue)
        original(sta, now)
        if len(sta.edcafs["VO"].queue) > before:
            seq.setdefault(sta.id, []).append(now)

    sim.traffic.step = traced
    sim.run()
    return seq


# ----------------------------------------------------------------------
# 스트림 유도
# ----------------------------------------------------------------------
def test_streams_are_stable_and_distinct():
    a, b = RngStreams(1), RngStreams(1)
    assert a.traffic(3).random() == b.traffic(3).random()
    assert RngStreams(1).traffic(3).random() != RngStreams(2).traffic(3).random()
    assert RngStreams(1).traffic(3).random() != RngStreams(1).traffic(4).random()
    assert RngStreams(1).traffic(3).random() != RngStreams(1).mac(3, "VO").random()


def test_seed_derivation_does_not_use_salted_hash():
    """내장 hash()는 프로세스마다 salt가 달라 재현성을 깬다. 고정값으로 못박는다."""
    assert derive_seed(1, "traffic", 3) == derive_seed(1, "traffic", 3)
    assert derive_seed(1, "traffic", 3) == 13155666955013618902


def test_stream_lookup_returns_same_object():
    s = RngStreams(1)
    assert s.traffic(3) is s.traffic(3)
    assert s.topology is s.topology


# ----------------------------------------------------------------------
# CRN — 트래픽이 MAC 조건과 독립인가
# ----------------------------------------------------------------------
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_traffic_identical_across_pedca_on_off(seed):
    """P-EDCA on/off 비교가 진짜 paired가 되려면 트래픽이 같아야 한다."""
    assert arrival_times(True, seed=seed) == arrival_times(False, seed=seed)


@pytest.mark.parametrize("mode", [AgileMode.HIGH, AgileMode.LOW])
def test_traffic_identical_across_agile_modes(mode):
    assert arrival_times(seed=1, agile=mode) == arrival_times(seed=1)


def test_traffic_of_existing_stations_unchanged_when_adding_stations():
    """STA 수 스윕에서 기존 STA의 도착 과정이 흔들리면 곡선에 잡음이 섞인다."""
    small = arrival_times(num_sta=10, seed=1)
    large = arrival_times(num_sta=20, seed=1)
    for sta_id, times in small.items():
        assert large[sta_id] == times


def test_backoff_stream_seeded_independently_of_station_count():
    """(STA, AC) 스트림의 seed는 STA 수와 무관하다 — 다른 STA가 이 스트림을 밀 수 없다.

    주의: 이것이 "백오프 **값**이 같다"를 뜻하지는 **않는다.** `invoke_backoff()`는
    `randint(0, cw)`를 부르고 cw는 MAC 상태(충돌 이력)이므로, STA 수가 달라지면
    뽑는 **범위**가 달라진다. `Random._randbelow`는 범위에 따라 소비하는 비트 수가
    달라서, 범위가 한 번 갈리면 그 뒤로는 값도 갈린다. 실측:

        STA 1 / AC_VO 의 (cw, 값) 앞 4개
          10 STA: (7,4) (3,0) (3,0) (3,3)
          20 STA: (3,2) (3,0) (3,0) (3,3)

    이건 결함이 아니라 측정 대상이다 — 경쟁이 늘면 CW가 커지는 게 EDCA다.
    스트림 분리가 보장하는 것은 "**다른 STA의 난수 소비가 이 STA를 흔들지 않는다**"
    이지 "실현이 같다"가 아니다.

    반면 트래픽은 뽑는 범위가 `[vo_arrival_min, vo_arrival_max]` 상수라서
    실현까지 완전히 고정된다. 위쪽 CRN 테스트들이 그것을 검증한다.
    """

    def fresh_stream(num_sta):
        cfg = SimConfig(sim_time=SIM_TIME, num_sta=num_sta, num_vo=4,
                        num_pedca=2, seed=1)
        return Simulator(cfg).stations[1].edcafs["VO"].rng

    a, b = fresh_stream(10), fresh_stream(20)
    assert [a.randint(0, 7) for _ in range(20)] == [b.randint(0, 7) for _ in range(20)]


def test_streams_do_not_perturb_each_other():
    """한 스트림에서 아무리 뽑아도 다른 스트림의 수열은 그대로다."""
    untouched = RngStreams(1).mac(2, "VO")
    reference = [untouched.randint(0, 15) for _ in range(5)]

    s = RngStreams(1)
    for _ in range(1000):
        s.mac(1, "VO").randint(0, 15)
        s.traffic(1).randint(0, 100)
        s.order.random()
    assert [s.mac(2, "VO").randint(0, 15) for _ in range(5)] == reference


# ----------------------------------------------------------------------
# 재현성
# ----------------------------------------------------------------------
def test_same_seed_reproduces_run():
    def run():
        return Simulator(SimConfig(sim_time=SIM_TIME, num_sta=10, num_vo=4,
                                   num_pedca=2, seed=7)).run()

    a, b = run(), run()
    assert a.mean_latency("VO") == b.mean_latency("VO")
    assert a.total_transmissions == b.total_transmissions


def test_unseeded_run_records_a_replayable_seed():
    """seed=None이어도 실제 쓰인 master seed가 기록되어 사후 재현이 가능해야 한다."""
    first = Simulator(SimConfig(sim_time=SIM_TIME, num_sta=10, num_vo=4,
                                num_pedca=2)).run()
    master = first.config_summary["seed"]
    assert master is not None
    assert first.config_summary["seed_was_given"] is False

    replay = Simulator(SimConfig(sim_time=SIM_TIME, num_sta=10, num_vo=4,
                                 num_pedca=2, seed=master)).run()
    assert replay.mean_latency("VO") == first.mean_latency("VO")
    assert replay.config_summary["seed_was_given"] is True
