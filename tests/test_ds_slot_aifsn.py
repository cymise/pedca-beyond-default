"""작업 5a (2026-10-28) — DS-CTS 슬롯 AIFSN 표준화 (BUG-17, DECISIONS.md 결정 13).

D2.0/D2.1 §37.2.2 ¶2는 P-EDCA 슬롯 경계(= DS-CTS 전송 슬롯)의 AIFSN[AC_VO]를 **2+DSr로
고정**하고, P-EDCA Operation Parameters의 AIFSN(§9.4.2.360.3)은 ¶3의 short contention —
DS-CTS 이후 EDCAF[AC_VO] — 에만 쓴다. V2는 2026-10-28 전까지 DS-CTS 슬롯에도 P-EDCA
AIFSN을 썼다(base = `pedca.aifsn`, "AGILE 확장"). 고친 뒤의 계약 일곱 묶음.

  1. 단위: `_pedca_aifsn_effective` = 2 + DSr (플래그 off), P-EDCA AIFSN + DSr (플래그 on).
  2. **AGILE 모드가 플래그를 정한다** — LOW만 True, OFF/HIGH는 False(생성·런타임 전환 모두;
     LOW에서 OFF로 되돌리면 꺼진다). 생성자 인자는 P-EDCA AIFSN처럼 덮어써지고, 생성 뒤
     고친 값은 `replace`(= env.reset)가 되돌리며 하네스가 거부한다.
  3. **지문 — 실행 시 동등성**: 수정 **전** 규칙(이 파일의 `_pre_fix_rule` = 옛 함수 그대로)을
     끼운 실행과 비트 동일(per-STA 결과 + 전 RNG 스트림 최종 상태) — 기본·paper·AGILE HIGH·
     AGILE LOW(자동 플래그, 축약형·명시형·paper LOW), 그리고 AIFSN 1을 주입하고 플래그를 켠
     설정. 플래그를 끄면(LOW 강제 off, AIFSN 1 표준) 갈라진다 — 동등성이 공허하지 않다는 증거.
     저장된 골든은 `tests/test_activity.py`(10설정·enum env 4건)가 그대로 본다.
  4. **trace**: DS-CTS 시작 − 직전에 끝난 프레임의 끝 ≥ AIFS(2+DSr)이고, 첫 슬롯 경계 송신은
     정확히 AIFS(2+DSr) — P-EDCA AIFSN이 1이어도 31 µs, 플래그를 켜면 옛 22 µs(1+DSr).
     CWds > 0의 DSr와 결합, AGILE LOW는 40 µs(3+DSr), 런타임 OFF → LOW → OFF.
  5. ¶3 불변: DS-CTS 직후 EDCAF[AC_VO]의 AIFSN = P-EDCA AIFSN. `ParamAction(aifsn 1)` 경로(RL).
  6. `config_summary()["legacy_ds_slot_aifsn"]`, strict 검증 불변.
  7. GUI: 플래그는 명세 키가 아니고 AGILE 모드에서 유도 — 왕복 보존, 생성 뒤 고친 P-EDCA
     AIFSN·플래그는 `spec_from_config`가 `SpecError`로 거부(조용히 떨구지 않는다).

**P-EDCA AIFSN ≠ 2를 만드는 법.** 생성자 인자(`PedcaConfig(aifsn=1)`)는 `BssConfig.__post_init__`
→ `apply_agile_mode()`가 AGILE 값(2)으로 덮어쓴다(2절이 그 계약을 고정한다). 그래서 이 파일은
`experiments/oracle_grid.py::inject_pedca`와 같이 **명시형 설정을 만든 뒤, 시뮬레이터를 만들기
전에** BSS의 `pedca`를 고친다(`_explicit`) — Simulator 생성·pickle은 `__post_init__`을 다시 돌지
않으므로 값이 남는다. 런타임 경로(`Simulator.apply_params`)는 5절이 따로 본다.
"""

from __future__ import annotations

import bisect
import hashlib
import json
from dataclasses import asdict, dataclass, replace

import pytest

from pedca_gui.scenario import SpecError, build_config, spec_from_config, standard_warnings
from pedca_sim import Simulator
from pedca_sim.agent import ParamAction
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
from pedca_sim.harness import PhaseSpec, ScenarioSpec
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.sta import STA

T = TimingConfig()
SLOT = T.slot_time
#: `_channel_access`가 EIFS일 때 P-EDCA IFS에 더하는 몫 (aSIFSTime + ACKTxTime).
EIFS_EXTRA = T.eifs_minus_difs()  # aSIFSTime + AckTxTime(6 Mb/s) — §10.3.7 식 (10-7), 표준 60 µs


def aifs(n: int) -> int:
    """AIFS = n × aSlotTime + aSIFSTime (§10.23.2.4) — 2이면 34 µs, 1이면 25 µs(= PIFS), 3이면 43 µs (aSIFSTime 16)."""
    return n * SLOT + T.sifs_time


# ======================================================================
# 도우미
# ======================================================================
def _explicit(*, aifsn: int | None = None, legacy: bool | None = None,
              agile: AgileMode = AgileMode.OFF, gate: bool = False, cwds: int = 0,
              seed: int = 3, sim_time: int = 300_000, trace: bool = False) -> SimConfig:
    """명시형 BSS 1개(STA 6 = VO 4(P-EDCA 2) + BE full buffer 2). AIFSN·플래그는 **생성 뒤** 주입.

    `gate=False`(QSRC 게이트 off, 논문 모델의 스위치)가 기본인 이유: 게이트가 있으면 DS-CTS가
    300 ms에 몇 건뿐이라 첫 슬롯 경계 송신을 세기 어렵다. 슬롯 시각 규칙은 게이트와 무관하다.
    """
    cfg = SimConfig(
        sim_time=sim_time, seed=seed, trace=TraceConfig(frames=trace),
        bss=[BssConfig(num_sta=6, num_vo=4, num_pedca=2, agile_mode=agile,
                       pedca=PedcaConfig(require_qsrc_gate=gate, cwds=cwds))],
    )
    pedca = cfg.bss[0].pedca
    if aifsn is not None:
        pedca.aifsn = aifsn
    if legacy is not None:
        pedca.legacy_ds_slot_aifsn = legacy
    return cfg


@dataclass(frozen=True)
class _DsSend:
    """DS-CTS 한 건 — 송신 STA가 그 순간 본 매체 상태."""

    sta: int
    now: int
    #: now − idle 시작 − (EIFS면 그 가산). 슬롯 경계 규칙상 AIFS(base+DSr) + k·aSlotTime.
    elapsed: int
    dsr: int
    #: DS-CTS 직후 EDCAF[AC_VO]의 AIFSN (¶3: P-EDCA AIFSN이어야 한다).
    vo_aifsn_after: int


def _record_ds_sends(sim: Simulator) -> list[_DsSend]:
    """STA마다 `_transmit_ds_cts`를 감싸 기록한다. 난수·제어 흐름에 손대지 않는다.

    `_enter_short_contention`이 `idle_since`를 DS-CTS 끝으로 옮기므로 **원래 함수를 부르기
    전에** 읽는다. `ds_slot`은 그 시도의 DSr로 남아 있다(contention이 끝날 때 지워진다).
    """
    sends: list[_DsSend] = []
    for sta in sim.stations:
        original = sta._transmit_ds_cts

        def wrapped(now, channel, _sta=sta, _original=original):
            idle, eifs, dsr = _sta.medium.idle_since, _sta.medium.use_eifs, _sta.pedca.ds_slot
            frame = _original(now, channel)
            sends.append(_DsSend(_sta.id, now, now - idle - (EIFS_EXTRA if eifs else 0), dsr,
                                 _sta.edcafs["VO"].aifsn))
            return frame

        sta._transmit_ds_cts = wrapped
    return sends


def _trace_gaps(sim: Simulator) -> dict[int, int]:
    """trace의 DS-CTS 시작 시각 → (시작 − 그 전에 끝난 프레임 중 가장 늦은 끝).

    ideal·히든 없음·BSS 하나라 송신자는 모든 프레임을 듣는다(자기 송신도 busy) — 그 STA의
    idle 시작은 '직전 끝' 이후이므로 이 간격 ≥ 그 STA가 센 idle ≥ AIFS(base+DSr). 같은 틱의
    동시 DS-CTS(BUG-10, 동일 파형)는 같은 키 하나로 모인다.
    """
    frames = sim.trace.frames
    assert not sim.trace.truncated
    ends = sorted(f.end_time for f in frames)
    gaps: dict[int, int] = {}
    for r in frames:
        if r.kind != FrameKind.DS_CTS.value:
            continue
        i = bisect.bisect_right(ends, r.start_time)
        assert i > 0, "DS-CTS 전에 끝난 프레임이 없다"
        gaps[r.start_time] = r.start_time - ends[i - 1]
    return gaps


def _fingerprint(cfg: SimConfig) -> str:
    """`tests/test_activity.py::_sim_payload`와 같은 내용 — per-STA 결과 전부 + 전 RNG
    스트림 최종 상태(소비량까지) + 매체 합계."""
    sim = Simulator(cfg)
    res = sim.run()
    per_sta = [asdict(s) for s in res.sta_stats]
    streams = sorted((str(k), rng.getstate()) for k, rng in sim.streams._streams.items())
    payload = [per_sta, streams, res.total_transmissions, res.medium_collisions, sim.clock]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=repr).encode()).hexdigest()


def _pre_fix_rule(self) -> int:
    """BUG-17 **이전** `STA._pedca_aifsn_effective` 그대로 — 실행 시 동등성의 기준 동작."""
    base = self.pedca_params.aifsn
    if self.pedca.ds_slot is None:
        return base
    return base + self.pedca.ds_slot


def _pre_fix_fingerprint(monkeypatch, factory) -> str:
    with monkeypatch.context() as m:
        m.setattr(STA, "_pedca_aifsn_effective", _pre_fix_rule)
        return _fingerprint(factory())


def _flag_state(pedca: PedcaConfig) -> tuple[int, bool]:
    return pedca.aifsn, pedca.legacy_ds_slot_aifsn


# ======================================================================
# 1. 단위 — DS-CTS 슬롯 AIFSN = 2 + DSr (플래그 off) / P-EDCA AIFSN + DSr (플래그 on)
# ======================================================================
@pytest.mark.parametrize("aifsn", [0, 1, 2, 3])
def test_the_ds_slot_aifsn_is_two_plus_dsr_unless_the_flag_is_on(aifsn):
    """§9.4.2.360.3이 인코딩하는 0·1·2와 AGILE LOW의 3 전부. base는 P-EDCA AIFSN과 무관하게 2."""
    assert PEDCA_DS_SLOT_AIFSN == 2
    for legacy, base in ((False, PEDCA_DS_SLOT_AIFSN), (True, aifsn)):
        sim = Simulator(_explicit(aifsn=aifsn, legacy=legacy, sim_time=1))
        sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
        assert _flag_state(sta.pedca_params) == (aifsn, legacy)  # 주입이 STA 뷰까지 닿았다
        for ds_slot in (None, 0, 1, 2):
            sta.pedca.ds_slot = ds_slot
            assert sta._pedca_aifsn_effective() == base + (ds_slot or 0), (legacy, ds_slot)


# ======================================================================
# 2. AGILE 모드가 플래그를 정한다
# ======================================================================
def test_the_flag_is_off_by_default_and_paper_compat_keeps_aifsn_two():
    """기본(표준)은 False. `paper_compat_pedca()`는 P-EDCA AIFSN을 건드리지 않으므로(2) 따로
    처리할 것이 없다 — AIFSN 2에서는 논문 모델과 표준이 같은 슬롯이다."""
    assert PedcaConfig().legacy_ds_slot_aifsn is False
    assert _flag_state(SimConfig().pedca) == (2, False)
    assert _flag_state(paper_compat_pedca()) == (2, False)
    assert _flag_state(SimConfig(pedca=paper_compat_pedca()).pedca) == (2, False)


@pytest.mark.parametrize(
    "mode,expected",
    [(AgileMode.OFF, (2, False)), (AgileMode.HIGH, (2, False)), (AgileMode.LOW, (3, True))],
)
def test_agile_mode_sets_the_flag_at_construction(mode, expected):
    """축약형·명시형 모두, 그리고 시뮬레이터가 실제로 쓰는 BSS(`resolve_bss`)와 STA 뷰까지."""
    shorthand = SimConfig(sim_time=1, agile_mode=mode, strict_standard=False)
    explicit = SimConfig(sim_time=1, bss=[BssConfig(agile_mode=mode)])
    assert _flag_state(shorthand.pedca) == expected
    assert _flag_state(explicit.bss[0].pedca) == expected
    for cfg in (shorthand, explicit):
        sim = Simulator(cfg)
        assert _flag_state(sim.bss[0].pedca) == expected
        assert all(_flag_state(s.pedca_params) == expected for s in sim.stations)


def test_the_runtime_agile_switch_sets_and_clears_the_flag():
    """enum env 경로(`Simulator.apply_agile_mode`): LOW에서 켜지고 OFF/HIGH로 돌아오면 꺼진다
    (결정: OFF 적용 시 False로 되돌림 — LOW의 흔적이 뒤따르는 ParamAction에 새지 않게)."""
    for cfg in (SimConfig(sim_time=1, strict_standard=False), _explicit(sim_time=1)):
        sim = Simulator(cfg)
        for mode, expected in ((AgileMode.LOW, (3, True)), (AgileMode.OFF, (2, False)),
                               (AgileMode.LOW, (3, True)), (AgileMode.HIGH, (2, False))):
            sim.apply_agile_mode(mode)
            assert _flag_state(sim.cfg.pedca) == expected, mode
            assert all(_flag_state(b.pedca) == expected for b in sim.bss), mode
            assert all(_flag_state(s.pedca_params) == expected for s in sim.stations), mode


def test_a_constructor_value_is_overwritten_like_the_pedca_aifsn():
    """계약 고정: P-EDCA AIFSN과 플래그는 **AGILE 모드가 소유**한다 — 생성자 인자로 준 값은
    `__post_init__` → `apply_agile_mode()`가 덮어쓴다. 그래서 AIFSN 1(또는 OFF에서 플래그
    True)을 쓰려면 이 파일의 `_explicit`처럼 생성 뒤에 주입하거나 런타임 `apply_params`로 준다."""
    given = PedcaConfig(aifsn=1, legacy_ds_slot_aifsn=True)
    assert _flag_state(BssConfig(pedca=given).pedca) == (2, False)
    assert _flag_state(SimConfig(sim_time=1, pedca=PedcaConfig(aifsn=1,
                                                               legacy_ds_slot_aifsn=True)).pedca) \
        == (2, False)
    low = PedcaConfig(aifsn=1, legacy_ds_slot_aifsn=False)
    assert _flag_state(BssConfig(agile_mode=AgileMode.LOW, pedca=low).pedca) == (3, True)


def test_dataclass_replace_returns_an_injected_flag_to_the_agile_value():
    """`replace`는 `__post_init__`을 다시 돈다(env.reset이 BSS 사본을 뜨는 방식) — 주입한
    AIFSN과 플래그가 AGILE 값으로 돌아간다. 생성 뒤 주입은 env를 거치지 않는 경로 전용이다."""
    cfg = _explicit(aifsn=1, legacy=True, sim_time=1)
    copy = replace(cfg)
    assert _flag_state(copy.bss[0].pedca) == (2, False)


def test_the_harness_refuses_a_flag_edited_after_construction():
    """`ScenarioSpec.check_config`의 D1 검사(env가 다시 쓰는 값)가 새 필드도 본다 — 하네스
    코드는 그대로다(pedca 필드 전부를 비교하므로)."""
    def build(seed: int) -> SimConfig:
        cfg = intel_1144_config(4, 160, pedca=True, seed=seed, sim_time_us=200_000)
        cfg.bss[0].pedca.legacy_ds_slot_aifsn = True
        return cfg

    scenario = ScenarioSpec("bug17", build, 100_000, (PhaseSpec("all", 0, 200_000),))
    with pytest.raises(ValueError, match="BSS 0 pedca.legacy_ds_slot_aifsn True -> False"):
        scenario.check_config(build(1), seed=1)


# ======================================================================
# 3. 지문 — 수정 전 규칙과의 실행 시 동등성
# ======================================================================
def _low10(forced: bool | None = None) -> SimConfig:
    """명시형 AGILE LOW, STA 10대(축약형 기본과 같은 구성), QSRC 게이트 **on**(표준 그대로) —
    200 ms에 DS-CTS 몇 건. `forced`를 주면 생성 뒤 플래그를 그 값으로 고친다.

    seed 3: 표준 타이밍(2026-11-23, 결정 132 포함)에서 seed 5는 200 ms에 DS-CTS가 1건뿐이고 seed 6은
    0건이라(QSRC 게이트) 아래 '갈라져야 한다' 시험이 공허해진다 — DS-CTS 3건이 나는 seed 3으로 옮겼다
    (옛 타이밍에서는 seed 5에 3건)."""
    cfg = SimConfig(sim_time=200_000, seed=3, bss=[BssConfig(agile_mode=AgileMode.LOW)])
    if forced is not None:
        cfg.bss[0].pedca.legacy_ds_slot_aifsn = forced
    return cfg


#: P-EDCA AIFSN이 2이거나(OFF·HIGH·paper) AGILE LOW(자동 플래그)이거나 플래그를 켠 설정 —
#: 수정 전 규칙과 비트 동일해야 한다.
SAME_AS_BEFORE = {
    "default": lambda: SimConfig(sim_time=200_000, seed=3),
    "paper_compat": lambda: SimConfig(sim_time=200_000, seed=3, pedca=paper_compat_pedca()),
    "agile_high": lambda: SimConfig(sim_time=200_000, seed=5, agile_mode=AgileMode.HIGH),
    "agile_low": lambda: SimConfig(sim_time=200_000, seed=5, agile_mode=AgileMode.LOW,
                                   strict_standard=False),
    "agile_low_paper": lambda: SimConfig(sim_time=200_000, seed=2, agile_mode=AgileMode.LOW,
                                         strict_standard=False, pedca=paper_compat_pedca()),
    "agile_low_explicit": _low10,
    "agile_low_no_gate": lambda: _explicit(agile=AgileMode.LOW, seed=5, sim_time=200_000),
    "aifsn1_with_flag": lambda: _explicit(aifsn=1, legacy=True, cwds=2, sim_time=200_000),
}

#: 플래그를 끈 AIFSN ≠ 2 — 수정 전 규칙과 **갈라져야** 한다. 위의 같은 설정(LOW 둘, AIFSN 1)
#: 에서 플래그만 다르므로, 위 동등성이 "DS-CTS 슬롯 경로가 안 돌아서" 성립한 것이 아니라는 증거다.
DIFFERENT_FROM_BEFORE = {
    "agile_low_explicit_flag_forced_off": lambda: _low10(forced=False),
    "agile_low_no_gate_flag_forced_off": lambda: _explicit(agile=AgileMode.LOW, legacy=False,
                                                           seed=5, sim_time=200_000),
    "aifsn1_standard": lambda: _explicit(aifsn=1, legacy=False, cwds=2, sim_time=200_000),
}


@pytest.mark.parametrize("name", sorted(SAME_AS_BEFORE))
def test_paths_that_keep_the_fingerprint_equal_the_pre_fix_rule(name, monkeypatch):
    factory = SAME_AS_BEFORE[name]
    assert _fingerprint(factory()) == _pre_fix_fingerprint(monkeypatch, factory)


@pytest.mark.parametrize("name", sorted(DIFFERENT_FROM_BEFORE))
def test_the_standard_ds_slot_diverges_from_the_pre_fix_rule(name, monkeypatch):
    factory = DIFFERENT_FROM_BEFORE[name]
    assert _fingerprint(factory()) != _pre_fix_fingerprint(monkeypatch, factory)


def test_at_aifsn_two_the_flag_changes_nothing():
    """P-EDCA AIFSN 2에서는 두 갈래가 같은 값 — 플래그를 켜도 끄도 같은 궤적(CWds 2 포함)."""
    off = _fingerprint(_explicit(aifsn=2, legacy=False, cwds=2, sim_time=200_000))
    on = _fingerprint(_explicit(aifsn=2, legacy=True, cwds=2, sim_time=200_000))
    assert off == on


# ======================================================================
# 4. trace — DS-CTS 시작 시각
# ======================================================================
def _run_with_sends(cfg: SimConfig) -> tuple[Simulator, list[_DsSend]]:
    sim = Simulator(cfg)
    sends = _record_ds_sends(sim)
    sim.run()
    assert len(sends) >= 20, f"DS-CTS가 너무 적다 ({len(sends)}건) — 설정이 경로를 안 탄다"
    return sim, sends


def _on_slot_grid(sends: list[_DsSend], base: int) -> bool:
    """모든 송신이 AIFS(base+DSr) 이후의 슬롯 경계(k ≥ 0)에 있다."""
    return all(
        x.elapsed >= aifs(base + x.dsr) and (x.elapsed - aifs(base + x.dsr)) % SLOT == 0
        for x in sends
    )


def test_with_pedca_aifsn_1_the_ds_cts_still_waits_aifs_of_2_plus_dsr():
    """trace로 본다: 간격 ≥ 34 µs 이고 최소는 정확히 34 µs(첫 P-EDCA 슬롯 경계, DSr 0; aSIFSTime 16).
    P-EDCA AIFSN 1(25 µs)은 DS-CTS 슬롯에 쓰이지 않는다."""
    sim, sends = _run_with_sends(_explicit(aifsn=1, legacy=False, trace=True))
    assert sim.bss[0].pedca.aifsn == 1  # 주입이 살아 있다 (공허한 AIFSN 2 실행이 아니다)
    gaps = _trace_gaps(sim)
    assert set(gaps) == {x.now for x in sends}  # trace와 기록이 같은 DS-CTS를 본다
    assert min(gaps.values()) == aifs(2) == 34
    assert all(gaps[x.now] >= aifs(2 + x.dsr) for x in sends)
    assert _on_slot_grid(sends, base=2)


def test_the_flag_restores_the_old_aifs_of_1_plus_dsr():
    """BUG-17 이전 동작: 같은 설정에 플래그만 켜면 DS-CTS가 25 µs(AIFSN 1)에 나간다 — 표준에선 불가능한 값."""
    sim, sends = _run_with_sends(_explicit(aifsn=1, legacy=True, trace=True))
    gaps = _trace_gaps(sim)
    assert min(gaps.values()) == aifs(1) == 25
    assert _on_slot_grid(sends, base=1)


@pytest.mark.parametrize("legacy,base", [(False, 2), (True, 1)])
def test_dsr_randomization_stacks_on_the_ds_slot_base(legacy, base):
    """CWds 2: DSr ∈ {0,1,2}마다 첫 슬롯 경계 송신이 정확히 AIFS(base+DSr) — 표준이면
    34/43/52 µs, 플래그(AIFSN 1)면 25/34/43 µs. trace 간격도 그 아래로 내려가지 않는다."""
    sim, sends = _run_with_sends(_explicit(aifsn=1, legacy=legacy, cwds=2, trace=True))
    gaps = _trace_gaps(sim)
    assert {x.dsr for x in sends} == {0, 1, 2}
    firsts = {x.dsr: x.elapsed for x in sends if x.elapsed == aifs(base + x.dsr)}
    assert firsts == {d: aifs(base + d) for d in (0, 1, 2)}
    assert _on_slot_grid(sends, base=base)
    assert all(gaps[x.now] >= aifs(base + x.dsr) for x in sends)


@pytest.mark.parametrize("legacy,base", [(None, 3), (False, 2)])
def test_agile_low_sends_ds_cts_at_aifs_of_3_plus_dsr(legacy, base):
    """AGILE LOW = 논문 모델: 자동 플래그로 DS-CTS 3+DSr(43 µs). 플래그를 강제로 끄면 표준 34 µs."""
    sim, sends = _run_with_sends(_explicit(agile=AgileMode.LOW, legacy=legacy, trace=True))
    assert _flag_state(sim.bss[0].pedca) == (3, base == 3)
    assert min(_trace_gaps(sim).values()) == aifs(base)
    assert _on_slot_grid(sends, base=base)


def test_a_runtime_switch_to_low_and_back_moves_the_ds_cts_slot():
    """OFF → LOW → OFF (enum env 경로): LOW 구간은 43 µs, OFF로 돌아오면 플래그가 꺼져 34 µs."""
    sim = Simulator(_explicit(sim_time=450_000))
    sends = _record_ds_sends(sim)
    segments = []
    for mode, until in ((None, 150_000), (AgileMode.LOW, 300_000), (AgileMode.OFF, 450_000)):
        if mode is not None:
            sim.apply_agile_mode(mode)
        start = len(sends)
        sim.run_until(until)
        segments.append(sends[start:])
    assert all(len(seg) >= 5 for seg in segments), [len(seg) for seg in segments]
    assert [min(x.elapsed for x in seg) for seg in segments] == [aifs(2), aifs(3), aifs(2)]


# ======================================================================
# 5. ¶3 불변 — short contention은 P-EDCA AIFSN을 쓴다
# ======================================================================
@pytest.mark.parametrize("legacy", [False, True])
def test_short_contention_still_uses_the_pedca_aifsn(legacy):
    """¶3: DS-CTS 직후 EDCAF[AC_VO]의 AIFSN = P-EDCA AIFSN(1). 플래그와 무관 — 바뀐 것은 슬롯뿐."""
    _, sends = _run_with_sends(_explicit(aifsn=1, legacy=legacy))
    assert {x.vo_aifsn_after for x in sends} == {1}


def test_a_param_action_aifsn_1_moves_only_the_short_contention():
    """RL·LLM 경로: `apply_params(ParamAction(pedca={"aifsn": 1}))`(OFF 설정, 플래그 False)는
    short contention만 1로 바꾸고 DS-CTS 슬롯은 표준 2+DSr 그대로."""
    sim = Simulator(_explicit())
    sim.apply_params(ParamAction(pedca={"aifsn": 1}))
    assert _flag_state(sim.bss[0].pedca) == (1, False)
    sends = _record_ds_sends(sim)
    sim.run()
    assert len(sends) >= 20
    assert min(x.elapsed for x in sends) == aifs(2)
    assert _on_slot_grid(sends, base=2)
    assert {x.vo_aifsn_after for x in sends} == {1}


# ======================================================================
# 6. config_summary · strict 검증
# ======================================================================
def test_config_summary_reports_the_flag_per_bss():
    assert Simulator(SimConfig(sim_time=1)).config_summary()["legacy_ds_slot_aifsn"] == [False]
    low = SimConfig(sim_time=1, agile_mode=AgileMode.LOW, strict_standard=False)
    assert Simulator(low).config_summary()["legacy_ds_slot_aifsn"] == [True]
    mixed = SimConfig(sim_time=1, bss=[BssConfig(agile_mode=AgileMode.LOW), BssConfig()])
    assert Simulator(mixed).config_summary()["legacy_ds_slot_aifsn"] == [True, False]
    injected = _explicit(aifsn=1, legacy=True, sim_time=1)
    summary = Simulator(injected).config_summary()
    assert (summary["pedca_aifsn"], summary["legacy_ds_slot_aifsn"]) == ([1], [True])


def test_strict_validation_does_not_look_at_the_flag():
    """§9.4.2.360.3 필드별 검사 그대로 — 플래그는 인코딩되는 필드가 아니다."""
    assert PedcaConfig(aifsn=1, legacy_ds_slot_aifsn=True).validate(strict=True) == []
    with pytest.raises(ValueError, match="AIFSN=3"):
        PedcaConfig(aifsn=3, legacy_ds_slot_aifsn=True).validate(strict=True)
    with pytest.raises(ValueError, match="AIFSN=3"):
        PedcaConfig(aifsn=3, legacy_ds_slot_aifsn=False).validate(strict=True)
    # AGILE LOW는 예전처럼 strict 검사를 면제받는다 (SimConfig.__post_init__).
    assert SimConfig(sim_time=1, agile_mode=AgileMode.LOW).pedca.legacy_ds_slot_aifsn is True


# ======================================================================
# 7. GUI — 명세 키가 아니라 AGILE 모드에서 유도, 생성 뒤 고친 값은 거부
# ======================================================================
def _gui(mode: str) -> SimConfig:
    return build_config({"phy_model": "ideal", "sim_time": 1_000,
                         "bss": [{"agile_mode": mode, "num_sta": 4, "num_vo": 2,
                                  "num_pedca": 1}]})


@pytest.mark.parametrize("mode,flag", [("off", False), ("high", False), ("low", True)])
def test_the_gui_round_trip_derives_the_flag_from_the_agile_mode(mode, flag):
    cfg = _gui(mode)
    assert cfg.bss[0].pedca.legacy_ds_slot_aifsn is flag
    spec = spec_from_config(cfg)
    assert "legacy_ds_slot_aifsn" not in spec["bss"][0]  # P-EDCA AIFSN처럼 명세 키가 아니다
    back = build_config(spec)
    assert back.bss[0].pedca == cfg.bss[0].pedca
    assert Simulator(back).config_summary() == Simulator(cfg).config_summary()


@pytest.mark.parametrize(
    "mode,field,value",
    [("off", "legacy_ds_slot_aifsn", True), ("low", "legacy_ds_slot_aifsn", False),
     ("off", "aifsn", 1)],
)
def test_the_gui_refuses_a_pedca_value_edited_after_construction(mode, field, value):
    """그대로 두면 왕복에서 조용히 AGILE 값으로 돌아간다 — 거부하고, 원래 설정은 건드리지 않는다."""
    cfg = _gui(mode)
    setattr(cfg.bss[0].pedca, field, value)
    with pytest.raises(SpecError, match=f"pedca.{field}"):
        spec_from_config(cfg)
    assert getattr(cfg.bss[0].pedca, field) == value


def test_the_gui_low_warning_mentions_the_ds_cts_slot():
    warned = standard_warnings(_gui("low"))
    assert any("DS-CTS 슬롯" in w and "legacy_ds_slot_aifsn" in w for w in warned)
    assert not any("legacy_ds_slot_aifsn" in w for w in standard_warnings(_gui("off")))
