"""BSS별 독립 설정 검증 (config.BssConfig, simulator 다중 AP).

전역 카운트(`num_sta`/`num_vo`/`num_pedca`)로는 "BSS 0만 P-EDCA를 켜고 나머지는
legacy" 같은 구성이 불가능했다. 다중 BSS 실험의 대부분이 그 형태다.

가장 중요한 회귀 기준: **단일 BSS 축약형의 동작이 바뀌지 않는다.**
"""

from __future__ import annotations

import pytest

from pedca_sim import SimConfig, Simulator, paper_compat_pedca
from pedca_sim.config import (
    BSS_ID_STRIDE,
    AgileMode,
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    TrafficConfig,
)

SIM = 200_000


def fresh_bss(**kw) -> BssConfig:
    """BssConfig는 기본 dataclass를 공유하지 않도록 매번 새로 만든다."""
    kw.setdefault("edca", EdcaConfig())
    kw.setdefault("pedca", PedcaConfig())
    kw.setdefault("traffic", TrafficConfig())
    return BssConfig(**kw)


# ======================================================================
# 축약형 하위 호환
# ======================================================================
def test_shorthand_makes_one_bss_with_current_numbering():
    cfg = SimConfig(num_sta=10, num_vo=4, num_pedca=2)
    bss = cfg.resolve_bss()
    assert len(bss) == 1
    assert bss[0].ap_id == 0
    assert list(bss[0].station_ids()) == list(range(1, 11))


def test_shorthand_shares_config_objects():
    cfg = SimConfig()
    assert cfg.resolve_bss()[0].pedca is cfg.pedca
    assert cfg.resolve_bss()[0].edca is cfg.edca


def test_replacing_pedca_after_construction_still_applies():
    """`cfg.pedca = paper_compat_pedca()`는 기존 코드의 표준 사용법이다.

    축약형 BSS를 __post_init__에서 굳혀 버리면 이 교체가 조용히 무시된다.
    실제로 그렇게 만들었다가 논문 모델이 기본값과 같은 결과를 내는 버그가 났다.
    """
    cfg = SimConfig(sim_time=SIM, seed=1)
    cfg.pedca = paper_compat_pedca()
    sim = Simulator(cfg)
    assert sim.bss[0].pedca is cfg.pedca
    assert sim.bss[0].pedca.require_qsrc_gate is False
    # 그리고 실제로 동작이 달라져야 한다 (논문 모델은 DS-CTS를 훨씬 자주 쏜다)
    paper = Simulator(cfg).run()
    plain = Simulator(SimConfig(sim_time=SIM, seed=1)).run()
    ds = lambda r: sum(s.ds_transmitted for s in r.sta_stats)
    assert ds(paper) > 5 * ds(plain)


def test_shorthand_validation_still_fires():
    with pytest.raises(ValueError, match="num_vo"):
        SimConfig(num_sta=3, num_vo=4)
    with pytest.raises(ValueError, match="num_pedca"):
        SimConfig(num_sta=10, num_vo=2, num_pedca=4)


# ======================================================================
# 다중 BSS
# ======================================================================
def two_bss(**overrides) -> SimConfig:
    spec = dict(sim_time=SIM, seed=1)
    spec.update(overrides)
    return SimConfig(
        bss=[
            fresh_bss(num_sta=6, num_vo=3, num_pedca=2),
            fresh_bss(num_sta=6, num_vo=3, num_pedca=0, pedca=PedcaConfig(enabled=False)),
        ],
        **spec,
    )


def test_node_ids_are_blocked_per_bss():
    sim = Simulator(two_bss())
    ids = [s.id for s in sim.stations]
    assert ids[:7] == [0, 1, 2, 3, 4, 5, 6]
    assert ids[7:] == [100, 101, 102, 103, 104, 105, 106]
    assert [s.id for s in sim.stations if s.is_ap] == [0, BSS_ID_STRIDE]


def test_each_sta_addresses_its_own_ap():
    """전역 AP_ID 상수를 쓰면 모든 STA가 BSS 0의 AP에게 보내게 된다."""
    sim = Simulator(two_bss())
    sim.run_until(60_000)
    seen = set()
    for sta in sim.stations:
        for ac, edcaf in sta.edcafs.items():
            for f in list(edcaf.queue) + edcaf.tx_success:
                seen.add((sta.bss_id, f.rx))
    assert seen  # 큐가 비어 있으면 검증이 무의미하다
    for bss_id, rx in seen:
        assert rx == bss_id * BSS_ID_STRIDE


def test_pedca_can_be_enabled_per_bss():
    sim = Simulator(two_bss())
    res = sim.run()
    by_bss = {}
    for s in res.sta_stats:
        by_bss.setdefault(s.bss_id, 0)
        by_bss[s.bss_id] += s.ds_transmitted
    assert by_bss[0] > 0      # BSS 0은 P-EDCA 켜짐
    assert by_bss[1] == 0     # BSS 1은 legacy


def test_bss_can_have_different_edca_parameters():
    cfg = SimConfig(
        sim_time=SIM, seed=1,
        bss=[
            fresh_bss(num_sta=4, num_vo=2, num_pedca=1, agile_mode=AgileMode.HIGH),
            fresh_bss(num_sta=4, num_vo=2, num_pedca=1, agile_mode=AgileMode.OFF),
        ],
    )
    sim = Simulator(cfg)
    aifsn = {s.bss_id: s.edcafs["VO"].aifsn for s in sim.stations}
    assert aifsn[0] == 4      # HIGH: AIFSN[VO] = 4
    assert aifsn[1] == 2      # OFF:  AIFSN[VO] = 2


def test_measured_flag_restricts_default_statistics():
    """격자 배치에서 가장자리 BSS를 통계에서 빼기 위한 것."""
    cfg = SimConfig(
        sim_time=SIM, seed=1,
        bss=[
            fresh_bss(num_sta=6, num_vo=3, num_pedca=1, measured=True),
            fresh_bss(num_sta=6, num_vo=3, num_pedca=1, measured=False),
        ],
    )
    res = Simulator(cfg).run()
    only_measured = res.latencies("VO")
    assert len(only_measured) == len(res.latencies("VO", bss=0))
    # bss를 명시하면 measured 플래그를 무시한다
    assert len(res.latencies("VO", bss=1)) > 0
    assert res.bss_ids() == [0, 1]


def test_result_carries_bss_identity():
    res = Simulator(two_bss()).run()
    aps = [s for s in res.sta_stats if s.is_ap]
    assert [s.sta_id for s in aps] == [0, BSS_ID_STRIDE]
    assert {s.bss_id for s in res.sta_stats} == {0, 1}


def test_station_count_overflowing_the_id_block_is_rejected():
    with pytest.raises(ValueError, match="BSS_ID_STRIDE"):
        fresh_bss(num_sta=BSS_ID_STRIDE, num_vo=1, num_pedca=0)


def test_agile_mode_change_applies_to_every_bss():
    sim = Simulator(two_bss())
    sim.apply_agile_mode(AgileMode.HIGH)
    for sta in sim.stations:
        assert sta.edcafs["VO"].aifsn == 4
