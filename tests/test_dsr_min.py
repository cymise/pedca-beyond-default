"""연구 확장 `PedcaConfig.dsr_min` — DS-CTS 슬롯 DSr의 하한 (결정 33, 2026-11-04).

D2.0 §37.2.2 ¶2는 DS-CTS 슬롯 AIFSN을 2 + DSr, DSr ~ U[0, CWds]로 둔다. 저자의 "[−1, 0]" 선별은
DSr ∈ {−1, 0}(DS-CTS 슬롯 AIFSN 1 또는 2 반반)이라 표준 밖이고, 그 손잡이가 `dsr_min`(기본 0)이다.
CWds 3(§9.4.2.360.3 reserved)은 non-strict에서 이미 쓸 수 있고 여기서 그 동작을 고정한다.
계약 여덟 묶음.

  1. **기본 경로 불변**: `dsr_min` 기본 0, 확장 전 `_choose_ds_slot`(이 파일의 `_pre_extension_choose`
     = 옛 함수 그대로)을 끼운 실행과 비트 동일(per-STA 결과 + 전 RNG 스트림 최종 상태 — 난수 소비 수와
     순서까지). 확장을 켠 설정은 갈라진다(동등성이 공허하지 않다는 증거). 골든은 `tests/test_activity.py`.
  2. **[−1, 0]**: 추첨이 {−1, 0} 반반, DS-CTS가 AIFSN 1(22 µs)과 2(31 µs) 두 슬롯 경계에서 실제로 나간다 —
     trace 간격 최솟값 22 µs(PIFS 간격). P-EDCA TXOP도 그 뒤에 정상으로 성공한다.
  3. **CWds 3**(non-strict): DSr ∈ {0..3} → DS-CTS 슬롯 AIFSN {2..5}; strict는 기존 메시지로 거부.
  4. **검증**: `dsr_min ≠ 0`은 "표준 밖"(strict 거부, non-strict 허용). 모순(AIFSN < 1, dsr_min > CWds,
     호환 플래그·AGILE LOW와 동시, `randomize_ds_slot=False`와 동시)은 strict와 무관하게 오류 — 축약형·
     명시형 설정, AGILE LOW 런타임 전환, 추첨 직전의 마지막 방어까지.
  5. **ParamAction·ActionBounds**: `dsr_min` 키(음수 허용, 하한 −1), 기준 설정 위의 쌍 판정, 실행 중 적용은
     **다음 DSr 추첨부터**, 적용 전 원자적 거부, strict env·하네스 거부와 non-strict 적용. 하네스에서 돌리는
     두 길: 행동 경로는 `PolicySpec(enforce_standard_actions=False)`, 설정 주입 경로는 `strict_standard=False`.
  6. **조합 표기**: 기존 표기 글자 그대로, `ds{dsr_min}to{CWds}` 왕복, 비정규 표기 거부, 메뉴는 strict 그대로.
  7. **기록**: `config_summary()["pedca_dsr_min"]`·env info의 `dsr_min`은 0이 아닐 때만(표준 실행의 모양 불변).
  8. **GUI**: 명세가 `dsr_min`을 싣지 않으므로 `spec_from_config`가 거부(조용히 0으로 돌리지 않는다).
"""

from __future__ import annotations

import bisect
import functools
import hashlib
import json
from collections import Counter
from dataclasses import asdict

import pytest

from pedca_gui.scenario import SpecError, build_config, spec_from_config, standard_warnings
from pedca_sim import Simulator
from pedca_sim.agent import (
    MENU_K8,
    PEDCA_ACTION_KEYS,
    PEDCA_PARAM_KEYS,
    STANDARD_BOUNDS,
    ActionBounds,
    ActionMenu,
    ParamAction,
    PedcaEnv,
)
from pedca_sim.agent.menu import combo_label, parse_combo_label, pin_dsr_min
from pedca_sim.config import (
    PEDCA_DS_SLOT_AIFSN,
    AgileMode,
    BssConfig,
    PedcaConfig,
    SimConfig,
    TimingConfig,
    TraceConfig,
    paper_compat_pedca,
)
from pedca_sim.frames import FrameKind
from pedca_sim.harness import (
    DefaultPolicy,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    ScheduledParamsPolicy,
    run_episode,
    s1_intel,
)
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.sta import STA

T = TimingConfig()
SLOT = T.slot_time
#: `_channel_access`가 EIFS일 때 P-EDCA IFS에 더하는 몫 (aSIFSTime + AckTxTime(최저 필수 전송률),
#: §10.3.7 식 (10-7) — `TimingConfig.eifs_minus_difs`, 표준 16 + 44 = 60).
EIFS_EXTRA = T.eifs_minus_difs()


def aifs(n: int) -> int:
    """AIFS = n × aSlotTime + aSIFSTime (§10.23.2.4) — 1이면 25 µs(= PIFS, 식 (10-5)), 2이면 34 µs."""
    return n * SLOT + T.sifs_time


# ======================================================================
# 도우미
# ======================================================================
def _explicit(*, cwds: int = 0, dsr_min: int = 0, seed: int = 3, sim_time: int = 300_000,
              trace: bool = False, strict: bool = False, gate: bool = False) -> SimConfig:
    """명시형 BSS 1개(STA 6 = VO 4(P-EDCA 2) + BE full buffer 2). `tests/test_ds_slot_aifsn.py`와 같은 구성.

    `gate=False`(QSRC 게이트 off)가 기본인 이유도 같다 — 게이트가 있으면 DS-CTS가 300 ms에 몇 건뿐이라
    첫 슬롯 경계 송신을 세기 어렵다. `dsr_min`·`cwds`는 AGILE 모드가 덮지 않으므로 생성자 인자로 준다.
    """
    return SimConfig(
        sim_time=sim_time, seed=seed, trace=TraceConfig(frames=trace), strict_standard=strict,
        bss=[BssConfig(num_sta=6, num_vo=4, num_pedca=2,
                       pedca=PedcaConfig(require_qsrc_gate=gate, cwds=cwds, dsr_min=dsr_min))],
    )


def _fingerprint(cfg: SimConfig) -> str:
    """`tests/test_activity.py::_sim_payload`와 같은 내용 — per-STA 결과 전부 + 전 RNG 스트림
    최종 상태(소비량까지) + 매체 합계."""
    sim = Simulator(cfg)
    res = sim.run()
    per_sta = [asdict(s) for s in res.sta_stats]
    streams = sorted((str(k), rng.getstate()) for k, rng in sim.streams._streams.items())
    payload = [per_sta, streams, res.total_transmissions, res.medium_collisions, sim.clock]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=repr).encode()).hexdigest()


def _pre_extension_choose(self) -> None:
    """확장 **이전** `STA._choose_ds_slot` 그대로 — 실행 시 동등성의 기준 동작."""
    cfg = self.pedca_params
    if not cfg.randomize_ds_slot or cfg.cwds == 0:
        self.pedca.ds_slot = 0
    else:
        self.pedca.ds_slot = self.rng.randint(0, cfg.cwds)


def _pre_extension_fingerprint(monkeypatch, factory) -> str:
    with monkeypatch.context() as m:
        m.setattr(STA, "_choose_ds_slot", _pre_extension_choose)
        return _fingerprint(factory())


def _record_ds_sends(sim: Simulator) -> list[tuple[int, int, int, int]]:
    """STA마다 `_transmit_ds_cts`를 감싸 (sta, now, elapsed, dsr)를 기록한다. 난수·흐름 불변.

    `elapsed` = now − idle 시작 − (EIFS면 그 가산) — 슬롯 경계 규칙상 AIFS(2+DSr) + k·aSlotTime.
    `_enter_short_contention`이 `idle_since`를 옮기므로 원래 함수를 부르기 **전에** 읽는다.
    """
    sends: list[tuple[int, int, int, int]] = []
    for sta in sim.stations:
        original = sta._transmit_ds_cts

        def wrapped(now, channel, _sta=sta, _original=original):
            idle, eifs, dsr = _sta.medium.idle_since, _sta.medium.use_eifs, _sta.pedca.ds_slot
            frame = _original(now, channel)
            sends.append((_sta.id, now, now - idle - (EIFS_EXTRA if eifs else 0), dsr))
            return frame

        sta._transmit_ds_cts = wrapped
    return sends


def _record_draws(sim: Simulator) -> list[tuple[int, int, int]]:
    """STA마다 `_choose_ds_slot`을 감싸 (clock, sta, 뽑힌 DSr)를 기록한다."""
    draws: list[tuple[int, int, int]] = []
    for sta in sim.stations:
        original = sta._choose_ds_slot

        def wrapped(_sta=sta, _original=original):
            _original()
            draws.append((sim.clock, _sta.id, _sta.pedca.ds_slot))

        sta._choose_ds_slot = wrapped
    return draws


def _trace_gaps(sim: Simulator) -> dict[int, int]:
    """trace의 DS-CTS 시작 시각 → (시작 − 그 전에 끝난 프레임 중 가장 늦은 끝).

    ideal·히든 없음·BSS 하나라 송신자는 모든 프레임을 듣는다 — 이 간격 ≥ 그 STA가 센 idle.
    """
    frames = sim.trace.frames
    assert not sim.trace.truncated
    ends = sorted(f.end_time for f in frames)
    gaps: dict[int, int] = {}
    for r in frames:
        if r.kind != FrameKind.DS_CTS.value:
            continue
        i = bisect.bisect_right(ends, r.start_time)
        assert i > 0
        gaps[r.start_time] = r.start_time - ends[i - 1]
    return gaps


def _run_with_sends(cfg: SimConfig):
    sim = Simulator(cfg)
    sends = _record_ds_sends(sim)
    result = sim.run()
    assert len(sends) >= 20, f"DS-CTS가 너무 적다 ({len(sends)}건) — 설정이 경로를 안 탄다"
    return sim, sends, result


def _on_slot_grid(sends) -> bool:
    """모든 송신이 AIFS(2+DSr) 이후의 슬롯 경계(k ≥ 0)에 있다."""
    return all(
        e >= aifs(PEDCA_DS_SLOT_AIFSN + d) and (e - aifs(PEDCA_DS_SLOT_AIFSN + d)) % SLOT == 0
        for _, _, e, d in sends
    )


def _first_boundary_sends(sends) -> dict[int, int]:
    """DSr → 첫 슬롯 경계(k = 0)에서 나간 송신의 elapsed."""
    return {d: e for _, _, e, d in sends if e == aifs(PEDCA_DS_SLOT_AIFSN + d)}


# ======================================================================
# 1. 기본 경로 불변
# ======================================================================
def test_dsr_min_defaults_to_the_standard_zero():
    assert PedcaConfig().dsr_min == 0
    assert paper_compat_pedca().dsr_min == 0
    assert SimConfig(sim_time=1).pedca.dsr_min == 0
    assert PedcaConfig().validate(strict=True) == []
    assert PedcaConfig().dsr_min_errors() == []


#: 확장 전 `_choose_ds_slot`과 비트 동일해야 하는 설정 — CWds 0(난수 없음)·CWds 2(난수)·랜덤화 off(paper)·
#: AGILE LOW(호환 플래그)·명시형 `dsr_min=0`.
SAME_AS_BEFORE = {
    "default": lambda: SimConfig(sim_time=200_000, seed=3),
    "paper_compat": lambda: SimConfig(sim_time=200_000, seed=3, pedca=paper_compat_pedca()),
    "agile_low": lambda: SimConfig(sim_time=200_000, seed=5, agile_mode=AgileMode.LOW,
                                   strict_standard=False),
    "explicit_cwds0": lambda: _explicit(sim_time=200_000),
    "explicit_cwds2": lambda: _explicit(cwds=2, sim_time=200_000),
    "explicit_cwds2_dsr0_given": lambda: _explicit(cwds=2, dsr_min=0, sim_time=200_000),
}

#: 확장을 켠 설정 — 확장 전 규칙(DSr ≥ 0)과 **갈라져야** 한다.
DIFFERENT_FROM_BEFORE = {
    "minus1_to_0": lambda: _explicit(cwds=0, dsr_min=-1, sim_time=200_000),
    "minus1_to_2": lambda: _explicit(cwds=2, dsr_min=-1, sim_time=200_000),
}


@pytest.mark.parametrize("name", sorted(SAME_AS_BEFORE))
def test_paths_with_dsr_min_zero_equal_the_pre_extension_rule(name, monkeypatch):
    factory = SAME_AS_BEFORE[name]
    assert _fingerprint(factory()) == _pre_extension_fingerprint(monkeypatch, factory)


@pytest.mark.parametrize("name", sorted(DIFFERENT_FROM_BEFORE))
def test_the_extension_diverges_from_the_pre_extension_rule(name, monkeypatch):
    factory = DIFFERENT_FROM_BEFORE[name]
    assert _fingerprint(factory()) != _pre_extension_fingerprint(monkeypatch, factory)


def test_an_explicit_zero_is_the_same_run_as_the_default():
    """`dsr_min=0`을 명시해도 필드가 없던 설정과 같은 궤적 — CWds 0·2."""
    for cwds in (0, 2):
        assert _fingerprint(_explicit(cwds=cwds, sim_time=200_000)) == \
            _fingerprint(_explicit(cwds=cwds, dsr_min=0, sim_time=200_000))


def test_cwds_zero_draws_no_random_number_on_the_standard_path():
    """표준 경로의 CWds 0 지름길(난수 없음)이 그대로다 — 추첨이 일어나도 스트림 상태가 안 움직인다."""
    sim = Simulator(_explicit(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    before = sta.rng.getstate()
    for _ in range(50):
        sta.pedca.ds_slot = None
        sta._choose_ds_slot()
        assert sta.pedca.ds_slot == 0
    assert sta.rng.getstate() == before


# ======================================================================
# 2. [−1, 0] — DS-CTS 슬롯 AIFSN 1 또는 2
# ======================================================================
def test_minus_one_to_zero_draws_both_values_evenly():
    """U[−1, 0] 추첨 2,000회 — 두 값만, 각 45–55 %(이항 표준편차 1.1 %p의 4.5배 안)."""
    sim = Simulator(_explicit(dsr_min=-1, sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    counts: Counter = Counter()
    aifsns = set()
    for _ in range(2000):
        sta.pedca.ds_slot = None
        sta._choose_ds_slot()
        counts[sta.pedca.ds_slot] += 1
        aifsns.add(sta._pedca_aifsn_effective())
    assert set(counts) == {-1, 0}
    assert all(900 <= c <= 1100 for c in counts.values()), counts
    assert aifsns == {1, 2}


def test_ds_cts_goes_out_at_both_the_aifsn_1_and_aifsn_2_slot_boundaries():
    """trace로 본다: DSr −1이면 첫 슬롯 경계가 AIFS 1 = 25 µs(PIFS 간격), 0이면 34 µs. 모든 송신이
    AIFS(2+DSr) 이후 슬롯 격자 위에 있고, trace 간격 최솟값이 22 µs(AIFSN 1 슬롯이 실제로 쓰였다)."""
    sim, sends, _ = _run_with_sends(_explicit(dsr_min=-1, trace=True))
    assert {d for *_, d in sends} == {-1, 0}
    assert _first_boundary_sends(sends) == {-1: aifs(1), 0: aifs(2)} == {-1: 25, 0: 34}
    assert _on_slot_grid(sends)
    gaps = _trace_gaps(sim)
    assert set(gaps) == {now for _, now, _, _ in sends}  # trace와 기록이 같은 DS-CTS를 본다
    assert min(gaps.values()) == aifs(1)
    assert all(gaps[now] >= aifs(PEDCA_DS_SLOT_AIFSN + d) for _, now, _, d in sends)


def test_the_aifsn_1_slot_leads_to_working_pedca_txops():
    """AIFSN 1 슬롯에서 나간 DS-CTS 뒤에도 short contention·TXOP이 정상으로 돈다 — VO가 성공하고
    DS-CTS 수가 표준 실행과 같은 크기다(슬롯만 바뀌었다)."""
    _, sends, result = _run_with_sends(_explicit(dsr_min=-1))
    _, base_sends, base = _run_with_sends(_explicit())
    def vo_success(res):
        return sum(len(s.latencies.get("VO", [])) for s in res.sta_stats)

    assert vo_success(result) > 0
    assert 0.5 * len(base_sends) <= len(sends) <= 2 * len(base_sends)
    assert vo_success(result) >= 0.8 * vo_success(base)
    assert sum(s.pedca_txops for s in result.sta_stats) > 0


# ======================================================================
# 3. CWds 3 (non-strict) — DS-CTS 슬롯 AIFSN 2..5
# ======================================================================
def test_cwds_three_is_usable_in_non_strict_mode():
    sim, sends, _ = _run_with_sends(_explicit(cwds=3, trace=True, sim_time=600_000))
    assert {d for *_, d in sends} == {0, 1, 2, 3}
    assert _first_boundary_sends(sends) == {d: aifs(2 + d) for d in range(4)}
    assert {PEDCA_DS_SLOT_AIFSN + d for *_, d in sends} == {2, 3, 4, 5}
    assert _on_slot_grid(sends)
    assert min(_trace_gaps(sim).values()) == aifs(2)


def test_cwds_three_keeps_the_existing_strict_message():
    with pytest.raises(ValueError, match=r"CWds=3 는 0/1/2 만 유효 \(3 reserved\)"):
        PedcaConfig(cwds=3).validate(strict=True)
    with pytest.raises(ValueError, match="CWds=3"):
        SimConfig(sim_time=1, pedca=PedcaConfig(cwds=3))
    assert PedcaConfig(cwds=3).validate(strict=False) == ["CWds=3 는 0/1/2 만 유효 (3 reserved)"]
    assert SimConfig(sim_time=1, strict_standard=False, pedca=PedcaConfig(cwds=3)).pedca.cwds == 3


def test_a_positive_lower_bound_narrows_the_window():
    """dsr_min 1, CWds 2 → DSr ∈ {1, 2} (표준 밖이지만 성립한다)."""
    _, sends, _ = _run_with_sends(_explicit(cwds=2, dsr_min=1))
    assert {d for *_, d in sends} == {1, 2}
    assert _on_slot_grid(sends)


# ======================================================================
# 4. 검증
# ======================================================================
def test_a_nonzero_lower_bound_is_outside_the_standard():
    problems = PedcaConfig(dsr_min=-1).validate(strict=False)
    assert len(problems) == 1
    assert "표준 밖" in problems[0] and "§37.2.2 ¶2" in problems[0] and "§10.23.2.4" in problems[0]
    with pytest.raises(ValueError, match="dsr_min=-1"):
        PedcaConfig(dsr_min=-1).validate(strict=True)
    # 하한이 양수면 AIFSN ≥ 2는 지키지만 여전히 [0, CWds] 밖이다.
    positive = PedcaConfig(cwds=2, dsr_min=1).validate(strict=False)
    assert len(positive) == 1 and "§37.2.2 ¶2" in positive[0] and "§10.23.2.4" not in positive[0]


@pytest.mark.parametrize(
    "fields,needle",
    [
        ({"dsr_min": -2}, "< 1"),                                      # AIFSN 0 = SIFS
        ({"dsr_min": -5, "cwds": 2}, "< 1"),
        ({"dsr_min": 1}, "범위가 비었다"),                              # dsr_min > CWds 0
        ({"dsr_min": 3, "cwds": 2}, "범위가 비었다"),
        ({"dsr_min": -1, "legacy_ds_slot_aifsn": True}, "legacy_ds_slot_aifsn"),
        ({"dsr_min": -1, "randomize_ds_slot": False}, "randomize_ds_slot"),
        ({"dsr_min": True}, "int"),
    ],
)
def test_contradictions_are_errors_even_in_non_strict_mode(fields, needle):
    pedca = PedcaConfig(**fields)
    assert any(needle in e for e in pedca.dsr_min_errors())
    with pytest.raises(ValueError, match="성립하지 않음"):
        pedca.validate(strict=False)


def test_shorthand_configs_follow_the_strict_switch():
    with pytest.raises(ValueError, match="표준 밖"):
        SimConfig(sim_time=1, pedca=PedcaConfig(dsr_min=-1))
    assert SimConfig(sim_time=1, strict_standard=False, pedca=PedcaConfig(dsr_min=-1)).pedca.dsr_min == -1
    with pytest.raises(ValueError, match="성립하지 않음"):
        SimConfig(sim_time=1, strict_standard=False, pedca=PedcaConfig(dsr_min=1))
    # paper 모델은 DSr 랜덤화를 끈다 — 모순.
    with pytest.raises(ValueError, match="randomize_ds_slot"):
        SimConfig(sim_time=1, strict_standard=False, pedca=paper_compat_pedca(dsr_min=-1))


def test_explicit_bss_configs_are_checked_too():
    """명시형 BSS의 `pedca`는 축약형 검사가 보지 않던 자리다 — `dsr_min ≠ 0`인 BSS만 같은 규칙으로 본다."""
    with pytest.raises(ValueError, match="표준 밖"):
        _explicit(dsr_min=-1, strict=True)
    assert _explicit(dsr_min=-1).bss[0].pedca.dsr_min == -1
    with pytest.raises(ValueError, match="범위가 비었다"):
        _explicit(dsr_min=2, cwds=1)


def test_agile_low_cannot_carry_the_extension():
    """AGILE LOW는 호환 플래그를 켠다(BUG-17) — base가 모호해지므로 생성·런타임 모두 거부."""
    with pytest.raises(ValueError, match="legacy_ds_slot_aifsn"):
        SimConfig(sim_time=1, agile_mode=AgileMode.LOW, pedca=PedcaConfig(dsr_min=-1))
    with pytest.raises(ValueError, match="legacy_ds_slot_aifsn"):
        SimConfig(sim_time=1, strict_standard=False,
                  bss=[BssConfig(agile_mode=AgileMode.LOW, pedca=PedcaConfig(dsr_min=-1))])
    sim = Simulator(_explicit(dsr_min=-1, sim_time=1))
    with pytest.raises(ValueError, match="AGILE LOW"):
        sim.apply_agile_mode(AgileMode.LOW)
    # 아무것도 바뀌지 않았다 (검사가 먼저다).
    assert sim.cfg.agile_mode is AgileMode.OFF and sim.bss[0].agile_mode is AgileMode.OFF
    assert sim.bss[0].pedca.legacy_ds_slot_aifsn is False and sim.bss[0].pedca.aifsn == 2
    sim.apply_agile_mode(AgileMode.HIGH)  # LOW가 아니면 그대로 된다
    assert sim.bss[0].edca.aifsn["VO"] == 4


def test_the_draw_is_the_last_line_of_defence():
    """설정 검사를 우회해 조합이 깨져도(생성 뒤 대입) 엉뚱한 슬롯에 보내지 않고 추첨에서 멈춘다."""
    sim = Simulator(_explicit(dsr_min=-1, sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sta.pedca_params.legacy_ds_slot_aifsn = True
    with pytest.raises(ValueError, match=f"STA {sta.id}"):
        sta._choose_ds_slot()


# ======================================================================
# 5. ParamAction · ActionBounds · 실행 중 적용
# ======================================================================
def test_param_action_accepts_the_new_key():
    assert "dsr_min" in PEDCA_ACTION_KEYS and "dsr_min" not in PEDCA_PARAM_KEYS
    problems = ParamAction(pedca={"dsr_min": -1}).validate(strict=False)
    assert len(problems) == 1 and "표준 밖" in problems[0]
    with pytest.raises(ValueError, match="표준 인코딩 범위"):
        ParamAction(pedca={"dsr_min": -1}).validate(strict=True)
    assert ParamAction(pedca={"dsr_min": 0}).validate(strict=True) == []
    for bad, needle in ((-2, "< 1"), (True, "int"), (-1.0, "int")):
        with pytest.raises(ValueError, match=needle):
            ParamAction(pedca={"dsr_min": bad}).validate(strict=False)
    # 다른 키의 음수 금지는 그대로다.
    with pytest.raises(ValueError, match="음수일 수 없다"):
        ParamAction(pedca={"cwds": -1}).validate(strict=False)


def test_param_action_judges_the_pair_on_the_resulting_config():
    """쌍 조건은 기준 설정에 얹은 결과로 — 기준이 없으면 두 키가 함께 온 경우만."""
    one = ParamAction(pedca={"dsr_min": 1})
    assert len(one.validate(strict=False)) == 1                       # 기준 없음 → 쌍 판정 안 함
    assert len(one.validate(strict=False, base_pedca=PedcaConfig(cwds=2))) == 1
    with pytest.raises(ValueError, match="범위가 비었다"):
        one.validate(strict=False, base_pedca=PedcaConfig())         # CWds 0 위
    with pytest.raises(ValueError, match="범위가 비었다"):
        ParamAction(pedca={"dsr_min": 1, "cwds": 0}).validate(strict=False)
    with pytest.raises(ValueError, match="범위가 비었다"):               # CWds를 줄여 깨뜨리는 쪽
        ParamAction(pedca={"cwds": 0}).validate(
            strict=False, base_pedca=PedcaConfig(cwds=2, dsr_min=1))
    with pytest.raises(ValueError, match="legacy_ds_slot_aifsn"):     # AGILE LOW 기준 위
        ParamAction(pedca={"dsr_min": -1}).validate(
            strict=False, base_pedca=PedcaConfig(aifsn=3, legacy_ds_slot_aifsn=True))
    # 표준 행동은 기준의 확장 상태와 무관하게 그대로 판정된다(건드린 필드만 본다).
    assert ParamAction(pedca={"psrc_threshold": 4}).validate(
        strict=True, base_pedca=PedcaConfig(dsr_min=-1, legacy_ds_slot_aifsn=True)) == []


def test_action_bounds_accept_the_key_and_standard_bounds_reject_the_value():
    bounds = ActionBounds(pedca={"dsr_min": {-1, 0}})
    assert bounds.check(ParamAction(pedca={"dsr_min": -1})) == []
    assert bounds.check(ParamAction(pedca={"dsr_min": 1})) != []
    assert any("dsr_min" in p for p in bounds.is_within_standard())
    assert ActionBounds(pedca={"dsr_min": {0}}, allow_pedca_enabled=False).is_within_standard() == []
    assert STANDARD_BOUNDS.check(ParamAction(pedca={"dsr_min": -1})) != []
    assert STANDARD_BOUNDS.check(ParamAction(pedca={"dsr_min": 0})) == []


def test_a_mid_run_change_takes_effect_at_the_next_draw():
    """OFF 설정에 실행 중 `dsr_min=-1` → 0. 추첨 기록으로 본다: 바꾼 뒤의 추첨만 새 범위를 따른다.
    이미 뽑아 둔 DSr는 적용이 건드리지 않는다(`apply_params` 규칙 3 — 진행 중인 경쟁 상태 불변)."""
    sim = Simulator(_explicit(sim_time=450_000))
    draws = _record_draws(sim)
    sends = _record_ds_sends(sim)
    sim.run_until(150_000)
    pending = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    pending.pedca.ds_slot = 0
    sim.apply_params(ParamAction(pedca={"dsr_min": -1}))
    assert pending.pedca.ds_slot == 0
    assert sim.bss[0].pedca.dsr_min == -1
    sim.run_until(300_000)
    sim.apply_params(ParamAction(pedca={"dsr_min": 0}))
    sim.run_until(450_000)

    def segment(lo, hi):
        return {d for t, _, d in draws if lo <= t < hi}

    assert segment(0, 150_000) == {0}
    assert segment(150_000, 300_000) == {-1, 0}
    assert segment(300_000, 450_000) == {0}
    assert any(e == aifs(1) for _, now, e, d in sends if 150_000 <= now < 300_000 and d == -1)
    assert _on_slot_grid(sends)


def test_sta_scope_applies_only_to_that_sta():
    sim = Simulator(_explicit(sim_time=300_000))
    pedca_stas = [s for s in sim.non_ap_stations if s.pedca_enabled]
    target, other = pedca_stas[0], pedca_stas[1]
    sim.apply_params(ParamAction(pedca={"dsr_min": -1}), sta_id=target.id)
    draws = _record_draws(sim)
    sim.run()
    assert {d for _, sta, d in draws if sta == target.id} == {-1, 0}
    assert {d for _, sta, d in draws if sta == other.id} == {0}
    assert sim.bss[0].pedca.dsr_min == 0


def test_apply_params_refuses_a_broken_result_without_changing_anything():
    sim = Simulator(_explicit(sim_time=1))
    with pytest.raises(ValueError, match="범위가 비었다"):
        sim.apply_params(ParamAction(pedca={"dsr_min": 1}))         # CWds 0 위
    assert sim.bss[0].pedca.dsr_min == 0
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    with pytest.raises(ValueError, match="범위가 비었다"):
        sim.apply_params(ParamAction(pedca={"dsr_min": 1, "psrc_threshold": 4}), sta_id=sta.id)
    assert sta.pedca_params is sim.bss[0].pedca and sim.bss[0].pedca.psrc_threshold == 1
    sim.apply_params(ParamAction(pedca={"cwds": 2, "dsr_min": 1}))   # 함께 주면 성립
    assert (sim.bss[0].pedca.cwds, sim.bss[0].pedca.dsr_min) == (2, 1)


def test_a_strict_env_rejects_and_a_non_strict_env_applies():
    base = _explicit(sim_time=200_000)
    strict_env = PedcaEnv(base, window_us=50_000, enforce_standard_actions=True)
    strict_env.reset(seed=3)
    with pytest.raises(ValueError, match="표준 인코딩 범위"):
        strict_env.step(ParamAction(pedca={"dsr_min": -1}))
    loose_env = PedcaEnv(base, window_us=50_000, enforce_standard_actions=False)
    loose_env.reset(seed=3)
    info = loose_env.step(ParamAction(pedca={"dsr_min": -1})).info
    assert info["bss_params"][0]["pedca"]["dsr_min"] == -1
    with pytest.raises(ValueError, match="범위가 비었다"):             # 모순은 non-strict에서도 오류
        loose_env.step(ParamAction(pedca={"dsr_min": 1}))


TINY = s1_intel(4, episode_us=200_000, window_us=50_000, warmup_windows=1, name="tiny")


@pytest.mark.parametrize("enforce", [True, False])
def test_the_harness_follows_enforce_standard_actions(enforce):
    """하네스로 [−1, 0]을 돌리려면 `PolicySpec(enforce_standard_actions=False)` — 기본(True)은 거부로 기록."""
    action = ParamAction(pedca={"cwds": 0, "dsr_min": -1})
    spec = PolicySpec(f"fixed-{enforce}", lambda: FixedParamsPolicy(action),
                      enforce_standard_actions=enforce)
    ep = run_episode(TINY, spec, 1)
    first = ep.decisions[1]
    if enforce:
        assert first["rejection"] is not None and "dsr_min" in first["rejection"]
        assert "dsr_min" not in first["info"]["bss_params"][0]["pedca"]
    else:
        assert first["rejection"] is None and first["applied"] is True
        assert all(r["info"]["bss_params"][0]["pedca"]["dsr_min"] == -1 for r in ep.decisions[1:])


def _injected_intel(seed: int, *, strict: bool) -> SimConfig:
    """`intel_1144_config`(strict 켬)를 만든 **뒤** BSS의 `pedca`에 `dsr_min`을 주입하는 경로 —
    `experiments/oracle_grid.py::inject_pedca`와 같은 꼴. `strict_standard`도 함께 고쳐야 env.reset의
    설정 사본(`replace` → `SimConfig.__post_init__`)이 받아 준다."""
    cfg = intel_1144_config(4, 160, pedca=True, seed=seed, sim_time_us=200_000)
    cfg.bss[0].pedca.dsr_min = -1
    cfg.strict_standard = strict
    return cfg


@pytest.mark.parametrize("strict", [False, True])
def test_config_injection_in_the_harness_needs_strict_off(strict):
    scenario = ScenarioSpec(f"inject-{strict}", functools.partial(_injected_intel, strict=strict),
                            50_000, (PhaseSpec("all", 50_000, 200_000),))
    scenario.check_config(_injected_intel(1, strict=strict), seed=1)  # env가 다시 쓰는 값은 없다
    spec = PolicySpec(f"p0-{strict}", DefaultPolicy)
    if strict:
        with pytest.raises(ValueError, match="표준 밖"):
            run_episode(scenario, spec, 1)
    else:
        ep = run_episode(scenario, spec, 1)
        assert ep.config_summary["pedca_dsr_min"] == [-1]


# ======================================================================
# 6. 조합 표기
# ======================================================================
SIX = {"aifsn": 2, "cwmin": 7, "cwmax": 7, "cwds": 0, "psrc_threshold": 4, "qsrc_threshold": 1}


def test_existing_labels_are_unchanged():
    assert combo_label(SIX) == "a2_cw7-7_ds0_p4_q1"
    assert combo_label({**SIX, "dsr_min": 0}) == "a2_cw7-7_ds0_p4_q1"
    for label in MENU_K8.labels:
        assert set(parse_combo_label(label)) == set(PEDCA_PARAM_KEYS)
        assert combo_label(parse_combo_label(label)) == label


@pytest.mark.parametrize(
    "fields,label",
    [
        ({**SIX, "dsr_min": -1}, "a2_cw7-7_ds-1to0_p4_q1"),
        ({**SIX, "cwds": 2, "dsr_min": -1}, "a2_cw7-7_ds-1to2_p4_q1"),
        ({**SIX, "cwds": 2, "dsr_min": 1}, "a2_cw7-7_ds1to2_p4_q1"),
    ],
)
def test_extended_labels_round_trip(fields, label):
    assert combo_label(fields) == label
    assert parse_combo_label(label) == fields
    assert combo_label(parse_combo_label(label)) == label


def test_a_non_canonical_zero_lower_bound_is_refused():
    with pytest.raises(ValueError, match="ds2"):
        parse_combo_label("a2_cw7-7_ds0to2_p4_q1")
    with pytest.raises(ValueError, match="형식이 아니다"):
        parse_combo_label("a2_cw7-7_ds-1to-1_p4_q1")


def test_the_menu_stays_strict():
    """메뉴 항목은 strict 합법이어야 한다 — 확장 표기는 표기 함수에서만 쓰인다(메뉴 편입은 결정 33의 다음 단계)."""
    with pytest.raises(ValueError, match="표준 인코딩 범위"):
        ActionMenu([("X", "a2_cw7-7_ds-1to0_p4_q1")])


# ======================================================================
# 7. 기록 — 0이 아닐 때만 싣는다
# ======================================================================
def test_config_summary_reports_only_a_nonzero_lower_bound():
    assert "pedca_dsr_min" not in Simulator(SimConfig(sim_time=1)).config_summary()
    assert "pedca_dsr_min" not in Simulator(_explicit(cwds=2, sim_time=1)).config_summary()
    assert Simulator(_explicit(dsr_min=-1, sim_time=1)).config_summary()["pedca_dsr_min"] == [-1]
    mixed = SimConfig(sim_time=1, strict_standard=False,
                      bss=[BssConfig(), BssConfig(pedca=PedcaConfig(dsr_min=-1))])
    assert Simulator(mixed).config_summary()["pedca_dsr_min"] == [0, -1]


def test_env_info_keeps_the_six_fields_on_standard_runs():
    env = PedcaEnv(_explicit(sim_time=100_000), window_us=50_000)
    env.reset(seed=1)
    info = env.step(ParamAction(pedca={"cwds": 2})).info
    assert tuple(info["bss_params"][0]["pedca"]) == PEDCA_PARAM_KEYS
    sta = next(s for s in env.sim.non_ap_stations if s.pedca_enabled)
    assert "dsr_min" not in env.sta_observation(sta.id).pedca_params
    info = env.step({"sta": {sta.id: ParamAction(pedca={"dsr_min": -1})}}).info
    assert [e["pedca"]["dsr_min"] for e in info["sta_params"] if e["sta_id"] == sta.id] == [-1]
    assert "dsr_min" not in info["bss_params"][0]["pedca"]
    assert env.sta_observation(sta.id).pedca_params["dsr_min"] == -1


# ======================================================================
# 8. GUI
# ======================================================================
def test_the_gui_refuses_a_lower_bound_it_cannot_express():
    cfg = build_config({"phy_model": "ideal", "sim_time": 1_000,
                        "bss": [{"num_sta": 4, "num_vo": 2, "num_pedca": 1}]})
    spec_from_config(cfg)  # 표준이면 통과
    cfg.bss[0].pedca.dsr_min = -1
    with pytest.raises(SpecError, match="dsr_min"):
        spec_from_config(cfg)
    assert any("표준 밖" in w for w in standard_warnings(cfg))


# ======================================================================
# 9. 적대적 검증 후속 (판정 SHIP WITH NOTES) — 부분 갱신 함정(M1)·잔여 음수 DSr(L2)·문구(L3)
# ======================================================================
EXT = "a2_cw7-7_ds-1to0_p4_q1"
EXT_POS = "a2_cw7-7_ds1to2_p4_q1"
STD = "a2_cw7-7_ds0_p4_q1"
SCHED = s1_intel(4, episode_us=400_000, window_us=100_000, warmup_windows=1, name="sched")


def _schedule_rows(actions):
    """창 경계 0·200 ms에 두 행동을 예약한 P2 실행 → 창마다 (시작, 적용, 거부, dsr_min, CWds)."""
    spec = PolicySpec("P2-sched", functools.partial(
        ScheduledParamsPolicy, [(0, actions[0]), (200_000, actions[1])]),
        enforce_standard_actions=False)
    ep = run_episode(SCHED, spec, 1)
    return [(r["start_us"], r["applied"], r["rejection"],
             r["info"]["bss_params"][0]["pedca"].get("dsr_min", 0),
             r["info"]["bss_params"][0]["pedca"]["cwds"]) for r in ep.decisions[1:]]


def test_probe_5b_a_raw_standard_label_keeps_the_extension_and_pinning_resets_it():
    """`ds-1to0` → `ds0`: 날 표기(부분 갱신)면 `ds0` 창이 dsr_min −1로 돈다 — 그 함정을 고정해 두고,
    `pin_dsr_min`·`explicit_dsr_min`이면 표기대로 0으로 돌아온다."""
    raw = [ParamAction(pedca=parse_combo_label(EXT)), ParamAction(pedca=parse_combo_label(STD))]
    assert [row[3] for row in _schedule_rows(raw)] == [-1, -1, -1]            # 함정(문서화된 부분 갱신)
    pinned = pin_dsr_min(raw)
    assert pinned[1].pedca["dsr_min"] == 0 and raw[1].pedca.get("dsr_min") is None  # 입력 불변
    explicit = [ParamAction(pedca=parse_combo_label(lab, explicit_dsr_min=True)) for lab in (EXT, STD)]
    assert [a.pedca for a in explicit] == [a.pedca for a in pinned]
    rows = _schedule_rows(pinned)
    assert [(r[0], r[3]) for r in rows] == [(100_000, -1), (200_000, 0), (300_000, 0)]
    assert all(r[2] is None for r in rows)


def test_probe_5c_a_raw_switch_from_ds1to2_to_ds0_is_rejected_and_pinning_applies_it():
    """`ds1to2` → `ds0`: 날 표기면 쌍 조건(dsr_min 1 > CWds 0)에 걸려 거부되고 `ds1to2`가 계속된다."""
    raw = [ParamAction(pedca=parse_combo_label(EXT_POS)), ParamAction(pedca=parse_combo_label(STD))]
    rows = _schedule_rows(raw)
    assert rows[1][1] is False and "범위가 비었다" in rows[1][2]
    assert [(r[3], r[4]) for r in rows] == [(1, 2), (1, 2), (1, 2)]
    rows = _schedule_rows(pin_dsr_min(raw))
    assert all(r[2] is None for r in rows)
    assert [(r[3], r[4]) for r in rows] == [(1, 2), (0, 0), (0, 0)]


def test_probe_2b_a_menu_item_pins_dsr_min_when_the_menu_or_run_needs_it():
    """dsr_min −1 기준(strict env) 위의 표준 메뉴 항목: `MENU_K8`(여섯 필드)은 dsr_min을 건드리지 않는다 —
    "dsr_min 0인 실행"이 전제인 메뉴다. `MENU_K8.pinned()`의 같은 항목은 0으로 되돌리고 strict env도 받는다."""
    def applied(item):
        env = PedcaEnv(_explicit(dsr_min=-1, sim_time=200_000), window_us=50_000,
                       enforce_standard_actions=True)
        env.reset(seed=3)
        return env.step(item).info["bss_params"][0]["pedca"]

    assert applied(MENU_K8[3])["dsr_min"] == -1
    after = applied(MENU_K8.pinned()[3])
    assert "dsr_min" not in after and combo_label(after) == MENU_K8.label_of(3)


def test_menu_k8_keeps_its_exact_shape():
    """`dsr_min`을 담지 않은 메뉴는 이 규칙 전과 같은 여섯 필드 dict·to_dict·표기."""
    assert MENU_K8.strict is True and MENU_K8.pins_dsr_min is False
    assert MENU_K8.labels == (
        "a2_cw1-3_ds0_p2_q1", "a2_cw1-3_ds0_p3_q1", "a2_cw1-3_ds0_p4_q1", "a2_cw7-7_ds0_p1_q2",
        "a2_cw7-7_ds0_p1_q1", "a2_cw3-7_ds0_p4_q1", "a2_cw1-3_ds0_p4_q2", "a2_cw1-3_ds0_p1_q1",
    )
    data = MENU_K8.to_dict()
    assert set(data) == {"items", "default"}
    assert all(tuple(entry["pedca"]) == PEDCA_PARAM_KEYS for entry in data["items"])
    assert all(tuple(action.pedca) == PEDCA_PARAM_KEYS for action in MENU_K8)
    assert ActionMenu.from_dict(data) == MENU_K8


def test_a_menu_with_an_extended_item_pins_every_item():
    menu = ActionMenu([("EXT", EXT), ("STD", STD), ("M4", "a2_cw7-7_ds0_p1_q2")], strict=False)
    assert menu.pins_dsr_min and not menu.strict
    assert [a.pedca["dsr_min"] for a in menu] == [-1, 0, 0]
    assert menu.labels == (EXT, STD, "a2_cw7-7_ds0_p1_q2")       # 표기는 그대로(0이면 ds{CWds})
    assert menu.default_name == "M4"
    data = menu.to_dict()
    assert data["strict"] is False
    assert ActionMenu.from_dict(data) == menu
    # 로그의 action 칸(일곱 키)·여섯 키 dict·표기 모두 맞댈 수 있다.
    assert menu.index_of({"kind": "param", "pedca": menu[1].pedca}) == 1
    assert menu.index_of(parse_combo_label(STD)) == 1
    assert menu.index_of(EXT) == 0
    # 표준 메뉴에 dsr_min: 0을 명시한 항목 하나만 있어도 전 항목이 고정된다(명시가 곧 요청).
    explicit = ActionMenu([("A", {**parse_combo_label(STD), "dsr_min": 0}), ("B", "a2_cw1-3_ds0_p4_q1")])
    assert explicit.strict and explicit.pins_dsr_min
    assert [a.pedca["dsr_min"] for a in explicit] == [0, 0]


def test_menu_pinning_switches_and_strictness():
    with pytest.raises(ValueError, match="표준 인코딩 범위"):
        ActionMenu([("EXT", EXT), ("STD", STD)])                     # strict 기본
    with pytest.raises(ValueError, match="pin_dsr_min=False"):
        ActionMenu([("EXT", EXT), ("STD", STD)], strict=False, pin_dsr_min=False)
    with pytest.raises(ValueError, match="범위가 비었다"):             # 성립 조건은 non-strict도 본다
        ActionMenu([("BAD", {**parse_combo_label(STD), "dsr_min": 1})], strict=False)
    cwds3 = ActionMenu([("C3", "a2_cw7-7_ds3_p4_q1")], strict=False)
    assert not cwds3.pins_dsr_min and cwds3[0].pedca["cwds"] == 3
    with pytest.raises(TypeError):
        ActionMenu([("STD", STD)], strict="no")
    pinned = MENU_K8.pinned()
    assert pinned.names == MENU_K8.names and pinned.default_name == "M4" and pinned.strict
    assert ActionMenu.from_dict(pinned.to_dict()) == pinned


def test_pin_dsr_min_leaves_standard_schedules_alone():
    std = [ParamAction(pedca=parse_combo_label(STD)), ParamAction(pedca={"psrc_threshold": 2})]
    assert [a.pedca for a in pin_dsr_min(std)] == [a.pedca for a in std]
    mixed = pin_dsr_min([ParamAction(pedca={"dsr_min": -1, "cwds": 0}),
                         ParamAction(pedca={"psrc_threshold": 2}),   # CWds 없음 → 건드리지 않음
                         ParamAction(pedca={"cwds": 2}, edca={"aifsn": {"VO": 4}})])
    assert [a.pedca for a in mixed] == [{"dsr_min": -1, "cwds": 0}, {"psrc_threshold": 2},
                                        {"cwds": 2, "dsr_min": 0}]
    assert mixed[2].edca == {"aifsn": {"VO": 4}}
    with pytest.raises(TypeError):
        pin_dsr_min([{"cwds": 0}])


def test_l2_agile_low_clears_a_stale_negative_draw():
    """dsr_min을 0으로 되돌린 직후 남은 DSr −1이 LOW(base 3)로 새지 않는다 — 3 + (−1) = 2 대신 다시 뽑는다."""
    sim = Simulator(_explicit(dsr_min=-1, sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sta.pedca.ds_slot = -1
    sim.apply_params(ParamAction(pedca={"dsr_min": 0}))
    assert sta.pedca.ds_slot == -1                                  # 다음 추첨부터 반영 규칙 그대로
    sim.apply_agile_mode(AgileMode.LOW)
    assert sta.pedca_params.legacy_ds_slot_aifsn is True
    assert sta.pedca.ds_slot is None and sta._pedca_aifsn_effective() == 3
    sta._choose_ds_slot()
    assert sta.pedca.ds_slot == 0 and sta._pedca_aifsn_effective() == 3


def test_l2_a_sta_copy_keeps_its_valid_negative_draw_under_low():
    """STA 사본(dsr_min −1, 호환 플래그 False)은 LOW가 닿지 않으므로 그 추첨(2 + (−1) = 1)도 유효하다."""
    sim = Simulator(_explicit(sim_time=1))
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    sim.apply_params(ParamAction(pedca={"dsr_min": -1}), sta_id=sta.id)
    sta.pedca.ds_slot = -1
    sim.apply_agile_mode(AgileMode.LOW)
    assert sta.pedca_params.legacy_ds_slot_aifsn is False
    assert sta.pedca.ds_slot == -1 and sta._pedca_aifsn_effective() == 1


def test_l2_the_cleanup_never_fires_on_standard_runs():
    """OFF → LOW → OFF 런타임 전환(enum env 경로, CWds 2): 표준 경로의 DSr는 음수가 될 수 없어 정리 조건이
    한 번도 참이 아니다 — 그래서 AGILE 실행의 궤적은 그대로다(골든은 `tests/test_activity.py`의 enum env 4건)."""
    sim = Simulator(_explicit(cwds=2, sim_time=300_000))
    draws = _record_draws(sim)
    seen_at_switch = []
    for mode, until in ((None, 100_000), (AgileMode.LOW, 200_000), (AgileMode.OFF, 300_000)):
        if mode is not None:
            seen_at_switch.append([s.pedca.ds_slot for s in sim.stations])
            sim.apply_agile_mode(mode)
        sim.run_until(until)
    assert draws and min(d for *_, d in draws) == 0
    assert all(slot is None or slot >= 0 for row in seen_at_switch for slot in row)


def test_l3_action_bounds_check_raises_only_for_structure_and_the_pair_rule():
    bounds = ActionBounds(pedca={"dsr_min": {-1, 0}})
    assert bounds.check(ParamAction(pedca={"dsr_min": -1}), base_pedca=PedcaConfig()) == []
    with pytest.raises(ValueError, match="범위가 비었다"):
        bounds.check(ParamAction(pedca={"dsr_min": 1}), base_pedca=PedcaConfig())
    with pytest.raises(ValueError, match="조정 대상이 아니다"):
        bounds.check(ParamAction(pedca={"bogus": 1}))


def test_l3_gui_warns_instead_of_raising_on_a_contradiction():
    cfg = build_config({"phy_model": "ideal", "sim_time": 1_000,
                        "bss": [{"num_sta": 4, "num_vo": 2, "num_pedca": 1}]})
    cfg.bss[0].pedca.dsr_min = 1                                    # CWds 0 위 — 성립하지 않음
    warned = standard_warnings(cfg)
    assert any("성립하지 않는다" in w and "범위가 비었다" in w for w in warned)
    assert any("표준 밖" in w for w in warned)
    cfg.bss[0].pedca.dsr_min = "x"                                  # 타입 오류도 경고로
    assert any("int여야 한다" in w for w in standard_warnings(cfg))
