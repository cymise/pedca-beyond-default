"""결정 137 — 4-1j의 타이밍 묶음을 세 묶음(① IFS ② 응답·타임아웃 ③ PPDU 모델)으로 나눈다(4-1k).

왜
--
4-1j(결정 136, `ds_cts_join_decomp.py`)에서 기본 P-EDCA M4(`a2_cw7-7_ds0_p1_q2`, D2.0 Table 37-1)와 P-EDCA 끔(`nopedca_be3`)의
최악 VO STA p95·p99 차이(끔 − M4)가 옛 타이밍에서 표준 타이밍으로 가며 줄어든 몫은 DS-CTS 합류가 0이고 전부 타이밍 묶음이었다.
저자 결정 137 (가)가 그 묶음을 셋으로 나눠 한 묶음씩 재라고 정했다. 판정 문장은 쓰지 않는다(해석은 저자).

세 묶음 — 옛 값(`paper_timing()`·`apply_paper_timing`) → 표준 값(`TimingConfig()`·`PhyConfig()` 기본)
---------------------------------------------------------------------------------------------
| 묶음 | 기호 | 필드 | 옛 → 표준 |
|---|---|---|---|
| `ifs` | ① | `timing.sifs_time`, `timing.pifs_time` | 13 → 16, 22 → 25 µs |
| `resp` | ② | `timing.non_ht_rx_phy_start_delay`, `timing.eifs_ack_tx_time`, `timing.block_ack_tx_time`, `timing.legacy_response_timeout` | 24 → 20, 32 → 44, 32 → 60 µs, True → False |
| `ppdu` | ③ | `phy.ppdu_model` | `he_su_legacy_v2` → `uhr_mu`(UHR-SIG MCS 0, PE 0 — 두 쪽 같은 기본값) |

세 묶음은 서로 겹치지 않고 합집합이 `paper_timing()`과 `TimingConfig()`이 다른 필드 + `apply_paper_timing`이 `PhyConfig()`와 다르게
만드는 필드와 정확히 같다(시험이 `dataclasses.fields`로 계산해 고정 — 새로 다른 필드가 생기면 시험이 깨진다).
주의: ③은 필드 하나지만 PPDU 모델이 정하는 것을 함께 바꾼다 — 데이터 PPDU 길이 식, 형식(`he` → `uhr`, EIFS 면제 판정이 본다),
데이터 PPDU 수신 시작 지연(옛 모델은 `timing.rx_phy_start_delay` 24 µs를 읽고 UHR MU는 32 + 4 × N_UHR-SIG = 40 µs, P802.11bn D2.1
Table 38-61). `rx_phy_start_delay`(24)는 두 프리셋이 같아 어느 묶음에도 없다. `pifs_time`은 시뮬레이터가 읽지 않는 정리용 값이다
(config.py `TimingConfig.pifs_time` 주석) — 그래도 차이 필드라 ①에 둔다(결정 137 글자 그대로).

조건과 자료 출처
----------------
| 조건 | 묶음(표준으로 바꾼 것) | 출처 |
|---|---|---|
| `paper_nojoin` (출발점 = 4-1j 칸 D) | 없음 | M4 = 4-1j 기록(`<4-1j>/paper_nojoin/runs.csv`, PyPy), 끔 = 옛 4-1 기록(2026-11-20, CPython) **재사용** |
| `paper_ifs_std` | ① | **새로** M4 + 끔 70회씩 |
| `paper_resp_std` | ② | **새로** 140회 |
| `paper_ppdu_std` | ③ | **새로** 140회 |
| `paper_all_std` (분할 확인) | ①②③ | 앵커만 seed 4 M4 + 끔 28회 — 새 4-1 기록과 44열 정확히 같아야 한다(세 묶음이 차이 전부) |
| `std_nojoin` (도착점) | ①②③(기본 설정 그대로) | 새 4-1 기록(2026-11-23, PyPy) **재사용** |

모든 조건에서 DS-CTS 합류는 끔(`legacy_ds_cts_join = False`, 최상위 `cfg.pedca`와 모든 BSS `pedca`). 출발점을 합류 없는 칸으로 잡은
것은 결정 137의 해석이다(도착점에 합류가 없다). 끔(`nopedca_be3`)은 P-EDCA 멤버가 없어 합류 플래그를 읽지 않는다 — 옛 4-1 끔
기록은 합류 켬 설정(`apply_paper_timing`)으로 돌았지만, 이 러너는 출발점 끔 앵커를 **합류 끔 설정**(`paper_nojoin`)으로 돌려 옛 기록과
대조한다(4-1j는 같은 사실에 기대 `paper_join`으로 돌렸다 — 여기서는 그 사실 자체를 앵커가 확인한다).

새 실행 = 3 조건 × {M4, 끔} × 혼합 14셀(4-1j와 같은 `ds_cts_join_decomp.cells()`) × seed 4–8 = 420회, 5 s, 80 MHz, BSS 1, ideal PHY.

앵커(재현·분할 확인) — 먼저 돌린다. `--groups`로 기준 기록마다 그 인터프리터로 나눠 돌린다
------------------------------------------------------------------------------------
| 묶음 이름(`--groups`) | 실행 | 대조 기준 | 기준을 만든 인터프리터 |
|---|---|---|---|
| `base_off` | 끔 `paper_nojoin` seed 4 × 14셀 | 옛 4-1 기록 끔 행 | CPython 3.14 |
| `base_m4` | M4 `paper_nojoin` seed 4 × 14셀 | 4-1j `paper_nojoin` 행 | PyPy 3.12 |
| `std` | M4·끔 `std_nojoin` seed 4 × 14셀 | 새 4-1 기록 | PyPy 3.12 |
| `partition` | M4·끔 `paper_all_std` seed 4 × 14셀 | 새 4-1 기록 | PyPy 3.12 |

= 84회(재사용 확인 56 + 분할 확인 28). 4-1 열 45개 중 `wall_s`만 빼고 44열을 정확히 비교한다(`ds_cts_join_decomp.REPRODUCTION_COLUMNS`,
지문 포함). `base_m4`는 4-1j 행의 되읽기 열(`cfg_sifs_us`·`cfg_ppdu_model`·`cfg_join_all`)도 맞댄다. CPython 3.12+ `sum()`은 float를
보정 합산하고 PyPy는 그렇지 않아 `jain_vo_mean_latency`가 끝자리에서 갈릴 수 있다(4-1j 실측) — 그래서 기준마다 그 인터프리터로
돈다. 보고 `reproduction.json`: 행마다 일치·불일치 열·지문 일치·쓴 인터프리터·기준 인터프리터, 묶음마다 일치 수, 전체
`exact_match`(84행 전부 일치)와 `partition_exact_match`. `summarize`는 `exact_match`가 참이고 대조한 기준 파일 SHA-256이 지금과 같을
때만 돈다.

실행 경로
---------
4-1j와 같은 실행 함수(`ds_cts_join_decomp._run_m4`·`_run_off` — 4-1과 같은 순서·같은 검사)에 이 러너의 조건 훅(`build_config`)과
되읽기(`read_condition`)를 넘긴다. 조건 훅: `oracle_grid.build_config` → (`std_nojoin`이 아니면) 4-1j `apply_condition(cfg, 'paper_nojoin')`
(= `apply_paper_timing` + 합류 끔) → 고른 묶음의 필드만 표준 값으로. 되읽기: 만든 시뮬레이터의 `cfg.timing`이 기대 타이밍과 같은지(필드
전부), `cfg.phy`가 기본 PHY에서 `ppdu_model`만 기대값인 것과 같은지, 모든 STA의 `pedca_params.legacy_ds_cts_join`과
`config_summary()`(타이밍·PPDU 키, 합류)를 본다. 다르면 실행하지 않는다(RuntimeError). 행 = 4-1 열 45개 + 조건 열(`CONDITION_COLUMNS`:
조건, 표준으로 바꾼 묶음 `bundles_std`, 되읽은 타이밍 여섯 칸·PPDU 모델·데이터 PPDU 수신 시작 지연·합류).

분석(`summarize`) — 지표 `worst_vo_p95_us`·`worst_vo_p99_us`, ms로 보고
------------------------------------------------------------------------
조건 X ∈ {base, ①, ②, ③, std}, 셀·seed s마다 차이 Δ_X(s) = 끔_X(s) − M4_X(s)(양수 = M4가 끔보다 낮다). 셀마다 seed 짝 평균과
CI95(Student t, n = 5, t = 2.776 — 4-1·4-1j와 같은 `mean_ci95`)와 CI가 0보다 전부 위/아래인지.
묶음 k의 몫(seed 짝, 양수 = 표준으로 바꾸니 줄었다 — 4-1j `timing_at_nojoin = d_D − d_B`와 같은 방향):
  차이 몫 Δ_base − Δ_k, 끔 수준 몫 끔_base − 끔_k, M4 수준 몫 M4_base − M4_k (차이 몫 = 끔 몫 − M4 몫).
전체 = Δ_base − Δ_std(끔·M4 수준도 같은 식), 상호작용 잔차 = 전체 − Σ_k 몫_k(셀·seed마다, 평균·CI95).
항등식(차이 = 끔 − M4가 몫·전체·잔차에서 성립, 전체 = Σ 몫 + 잔차)을 seed마다 수치로 확인한다. 14셀 집계: 값마다 CI가 0 위·아래인
셀 수와 셀 평균의 단순 평균·최소·최대(셀 사이 CI는 내지 않는다). 기작 참고: 조건·셀마다 M4의 `pedca_txops`·`ds_transmitted`·
`collision_rate`와 끔의 `collision_rate` 평균. 다중 비교 보정 없음. 판정 문장 없음(표만).

안전장치 — 4-1j와 같다
----------------------
실행 전 `pedca_sim/`과 이 러너가 쓰는 experiments 파일이 git에서 깨끗해야 한다(`--allow-dirty`는 시험 전용, `summarize`가 거부).
`run_manifest.json`에 호출마다 HEAD·소스 SHA-256·인터프리터·호스트·workers·UTC·기준 파일 SHA-256·쓴 행 키. 소스 SHA가 다른 호출은
섞지 않는다. 행은 한 줄씩 `fsync`, `--resume`은 남은 행을 검사한 뒤 있는 키를 건너뛴다. 기준 폴더 세 곳은 읽기만 한다.

명령은 experiments/README.md "타이밍 묶음 분해 (결정 137)".
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor, as_completed
import dataclasses
import json
import math
import os
from pathlib import Path
import platform
import socket
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import default_inefficiency as di  # noqa: E402
from experiments import ds_cts_join_decomp as j  # noqa: E402
from experiments import oracle_grid as og  # noqa: E402
from pedca_sim.config import PAPER_PPDU_MODEL, PhyConfig, TimingConfig, paper_timing  # noqa: E402
from pedca_sim.harness.report import mean_ci95  # noqa: E402

ROOT = j.ROOT
EXPERIMENT = 'timing_bundle_decomp'
DECISION = 'DECISIONS.md 결정 137 (2026-11-24)'
DEFAULT_OLD_REF = j.DEFAULT_OLD_REF     # 옛 4-1(13 µs + 합류, 2026-11-20, CPython 3.14)
DEFAULT_NEW_REF = j.DEFAULT_NEW_REF     # 새 4-1(표준 + 합류 없음, 2026-11-23, PyPy 3.12)
#: 4-1j 출력(결정 136) — `paper_nojoin/runs.csv`가 출발점 M4. git 밖, 읽기만.
DEFAULT_JOIN_REF = ROOT / 'experiments/results/std16/4-1j_join_decomp_20261124'
BASE_CONDITION_4_1J = 'paper_nojoin'

CANDIDATE = j.CANDIDATE   # M4
OFF = j.OFF               # nopedca_be3
SEEDS = j.SEEDS           # 4–8
ANCHOR_SEED = j.ANCHOR_SEED
METRICS = j.METRICS
Task = j.Task

# ======================================================================
# 묶음과 조건
# ======================================================================
#: 묶음 이름 → (기호, 설정 부분('timing' | 'phy'), 필드). 값은 옛 = 4-1j 칸 D의 값, 표준 = `TimingConfig()`·`PhyConfig()` 기본값.
BUNDLES = {
    'ifs': ('①', 'timing', ('sifs_time', 'pifs_time')),
    'resp': ('②', 'timing', ('non_ht_rx_phy_start_delay', 'eifs_ack_tx_time', 'block_ack_tx_time',
                             'legacy_response_timeout')),
    'ppdu': ('③', 'phy', ('ppdu_model',)),
}
BUNDLE_ORDER = tuple(BUNDLES)

#: 조건 이름 → 표준 값으로 바꾼 묶음. `std_nojoin`은 묶음을 바꾸지 않고 기본 설정 그대로(도착점).
CONDITIONS = {
    'paper_nojoin': (),
    'paper_ifs_std': ('ifs',),
    'paper_resp_std': ('resp',),
    'paper_ppdu_std': ('ppdu',),
    'paper_all_std': BUNDLE_ORDER,
    'std_nojoin': BUNDLE_ORDER,
}
#: 이 러너가 본 실행으로 돌리는 세 조건.
NEW_CONDITIONS = ('paper_ifs_std', 'paper_resp_std', 'paper_ppdu_std')
#: 분석 표의 조건 짧은 이름 → 조건.
KEYS = {'base': 'paper_nojoin', 'ifs': 'paper_ifs_std', 'resp': 'paper_resp_std', 'ppdu': 'paper_ppdu_std',
        'std': 'std_nojoin'}


def bundles_label(condition):
    """조건 → `bundles_std` 칸 값(예: '①', '①②③', '없음')."""
    return ''.join(BUNDLES[b][0] for b in CONDITIONS[condition]) or '없음'


def expected_timing(condition):
    if condition == 'std_nojoin':
        return TimingConfig()
    std = TimingConfig()
    changes = {f: getattr(std, f) for b in CONDITIONS[condition] if BUNDLES[b][1] == 'timing' for f in BUNDLES[b][2]}
    return dataclasses.replace(paper_timing(), **changes)


def expected_phy(condition):
    """4-1 셀의 PHY는 `PhyConfig(bandwidth_mhz=80)` = 기본 PHY다. 옛 프리셋은 `ppdu_model`만 바꾼다(PE 0은 기본과 같다)."""
    base = dataclasses.replace(PhyConfig(), bandwidth_mhz=di.BANDWIDTH_MHZ)
    if condition == 'std_nojoin' or 'ppdu' in CONDITIONS[condition]:
        return base
    return dataclasses.replace(base, ppdu_model=PAPER_PPDU_MODEL, packet_extension_us=0)


def apply_condition(cfg, condition):
    """`oracle_grid.build_config`가 만든 설정에 조건을 제자리에서 건다(같은 객체 반환).

    `std_nojoin`: 4-1j `apply_condition(cfg, 'std_nojoin')` — 기본(표준) 설정인지 확인하고 합류를 끈다(이미 끔).
    나머지: 4-1j `apply_condition(cfg, 'paper_nojoin')`(= `apply_paper_timing` 뒤 최상위·모든 BSS 합류 끔) → 고른 묶음의 필드만
    표준 기본값으로 바꾼다. 합류 플래그는 건드리지 않는다(끔 그대로).
    """
    if condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {condition!r}')
    if condition == 'std_nojoin':
        return j.apply_condition(cfg, 'std_nojoin')
    j.apply_condition(cfg, BASE_CONDITION_4_1J)
    std_timing, std_phy = TimingConfig(), PhyConfig()
    for name in CONDITIONS[condition]:
        _symbol, part, fields = BUNDLES[name]
        if part == 'timing':
            cfg.timing = dataclasses.replace(cfg.timing, **{f: getattr(std_timing, f) for f in fields})
        else:
            cfg.phy = dataclasses.replace(cfg.phy, **{f: getattr(std_phy, f) for f in fields})
    return cfg


CONDITION_COLUMNS = ('condition', 'bundles_std', 'ds_cts_join', 'cfg_sifs_us', 'cfg_pifs_us',
                     'cfg_non_ht_rx_phy_start_delay_us', 'cfg_eifs_ack_tx_us', 'cfg_block_ack_tx_us',
                     'cfg_legacy_response_timeout', 'cfg_ppdu_model', 'cfg_data_rx_phy_start_delay_us', 'cfg_join_all')
RUN_COLUMNS = (*di.RUN_COLUMNS, *CONDITION_COLUMNS)
REPRODUCTION_COLUMNS = j.REPRODUCTION_COLUMNS   # 4-1 열 45개 − wall_s
_INT_COLUMNS = ('cfg_sifs_us', 'cfg_pifs_us', 'cfg_non_ht_rx_phy_start_delay_us', 'cfg_eifs_ack_tx_us',
                'cfg_block_ack_tx_us', 'cfg_data_rx_phy_start_delay_us')
_BOOL_COLUMNS = ('ds_cts_join', 'cfg_legacy_response_timeout', 'cfg_join_all')


def expected_columns(condition):
    """조건 → 되읽기로 나와야 하는 조건 열 값(데이터 PPDU 수신 시작 지연은 PPDU 모델 몫이라 시뮬레이터에서 읽는다 — 제외)."""
    t, phy = expected_timing(condition), expected_phy(condition)
    return dict(condition=condition, bundles_std=bundles_label(condition), ds_cts_join=False, cfg_sifs_us=t.sifs_time,
                cfg_pifs_us=t.pifs_time, cfg_non_ht_rx_phy_start_delay_us=t.non_ht_rx_phy_start_delay,
                cfg_eifs_ack_tx_us=t.eifs_ack_tx_time, cfg_block_ack_tx_us=t.block_ack_tx_time,
                cfg_legacy_response_timeout=t.legacy_response_timeout, cfg_ppdu_model=phy.ppdu_model,
                cfg_join_all=False)


#: PPDU 모델 → 데이터 PPDU 수신 시작 지연(us). 옛 모델 = `timing.rx_phy_start_delay`(HE 24, REVmf Table 27-61),
#: UHR MU = 32 + 4 × N_UHR-SIG(MCS 0 → 2) = 40(P802.11bn D2.1 Table 38-61). 되읽기 값과 맞댄다.
DATA_RX_PHY_START_DELAY_US = {PAPER_PPDU_MODEL: TimingConfig().rx_phy_start_delay, 'uhr_mu': 40}


def read_condition(sim, condition):
    """만든 시뮬레이터에서 조건을 되읽는다 → 조건 열. 기대와 다르면 RuntimeError(실행하지 않는다)."""
    if condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {condition!r}')
    back = read_back(sim, condition, expected_timing(condition), expected_phy(condition))
    return dict(condition=condition, bundles_std=bundles_label(condition), **back)


def read_back(sim, condition, want_timing, want_phy):
    """되읽기 본체 — 기대 타이밍·PHY를 받아 `CONDITION_COLUMNS`의 셋째 열부터(합류·cfg_*)를 돌려준다.

    4-1l(`resp_bundle_decomp.py`)이 자기 조건표의 기대값으로 같은 검사를 쓰려고 나눴다(4-1k 동작은 그대로).
    타이밍은 필드 전부, PHY는 필드 전부, 합류는 모든 STA·최상위·모든 BSS, `config_summary()`는 타이밍·PPDU 키를 본다.
    """
    if sim.cfg.timing != want_timing:
        diff = {f.name: (getattr(sim.cfg.timing, f.name), getattr(want_timing, f.name))
                for f in dataclasses.fields(TimingConfig) if getattr(sim.cfg.timing, f.name) != getattr(want_timing, f.name)}
        raise RuntimeError(f'{condition}: 타이밍이 기대와 다르다 (필드: (실제, 기대)) {diff}')
    if sim.cfg.phy != want_phy:
        diff = {f.name: (getattr(sim.cfg.phy, f.name), getattr(want_phy, f.name))
                for f in dataclasses.fields(PhyConfig) if getattr(sim.cfg.phy, f.name) != getattr(want_phy, f.name)}
        raise RuntimeError(f'{condition}: PHY가 기대와 다르다 {diff}')
    flags = {s.pedca_params.legacy_ds_cts_join for s in sim.stations}
    cfg_flags = {sim.cfg.pedca.legacy_ds_cts_join, *(b.pedca.legacy_ds_cts_join for b in sim.cfg.bss or ())}
    if flags != {False} or cfg_flags != {False}:
        raise RuntimeError(f'{condition}: 합류 플래그가 꺼지지 않았다 (STA {sorted(flags)}, 설정 {sorted(cfg_flags)})')
    s = sim.config_summary()
    data_rx = s['ppdu_data_rx_phy_start_delay_us']
    checks = {
        'timing_sifs_us': (s['timing_sifs_us'], want_timing.sifs_time),
        'timing_eifs_ack_us': (s['timing_eifs_ack_us'], want_timing.eifs_ack_tx_time),
        'timing_block_ack_us': (s['timing_block_ack_us'], want_timing.block_ack_tx_time),
        'timing_non_ht_rx_phy_start_delay_us': (s['timing_non_ht_rx_phy_start_delay_us'],
                                                want_timing.non_ht_rx_phy_start_delay),
        'timing_response_timeout': (s['timing_response_timeout'],
                                    'legacy' if want_timing.legacy_response_timeout else 'standard'),
        'ppdu_model': (s['ppdu_model'], want_phy.ppdu_model),
        'ppdu_packet_extension_us': (s['ppdu_packet_extension_us'], 0),
        'ppdu_data_rx_phy_start_delay_us': (data_rx, DATA_RX_PHY_START_DELAY_US[want_phy.ppdu_model]),
    }
    joins = s['legacy_ds_cts_join']
    if not joins or any(v is not False for v in joins):
        checks['legacy_ds_cts_join'] = (joins, [False] * max(1, len(joins or ())))
    bad = {k: v for k, v in checks.items() if v[0] != v[1]}
    if bad:
        raise RuntimeError(f'{condition}: config_summary 되읽기 불일치 (키: (실제, 기대)) {bad}')
    t = sim.cfg.timing
    return dict(ds_cts_join=False,
                cfg_sifs_us=t.sifs_time, cfg_pifs_us=t.pifs_time,
                cfg_non_ht_rx_phy_start_delay_us=t.non_ht_rx_phy_start_delay, cfg_eifs_ack_tx_us=t.eifs_ack_tx_time,
                cfg_block_ack_tx_us=t.block_ack_tx_time, cfg_legacy_response_timeout=t.legacy_response_timeout,
                cfg_ppdu_model=sim.cfg.phy.ppdu_model, cfg_data_rx_phy_start_delay_us=data_rx,
                cfg_join_all=flags.pop())


# ======================================================================
# 실행 하나
# ======================================================================
def build_config(task):
    """4-1과 같은 기반 설정(`oracle_grid.build_config` + 기본값 M4) → 이 러너의 조건 훅. 끔도 같은 기반에서(4-1과 같다)."""
    cfg = og.build_config(og.DEFAULT_COMBO, task.num_sta, task.seed, episode_us=di.EPISODE_US,
                          vo_msdu_bytes=task.vo_msdu_bytes, bandwidth_mhz=di.BANDWIDTH_MHZ, num_vo=task.num_vo)
    return apply_condition(cfg, task.condition)


def run_task(task):
    """실행 하나 → 행(`RUN_COLUMNS` 순서). 4-1j 실행 함수에 이 러너의 훅·되읽기를 넘긴다."""
    if task.condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {task.condition!r}')
    started = time.perf_counter()
    if task.combo == CANDIDATE:
        row = j._run_m4(task, started, build=build_config, read=read_condition)
    elif task.combo == OFF:
        row = j._run_off(task, started, build=build_config, read=read_condition)
    else:
        raise ValueError(f'이 러너의 후보는 {CANDIDATE}·{OFF}뿐이다: {task.combo!r}')
    if tuple(row) != RUN_COLUMNS:
        raise RuntimeError('행의 열 순서가 RUN_COLUMNS와 다르다')
    validate_row(row)
    return row


def execute(tasks, workers, on_row, run=None):
    """워커 1이면 현재 프로세스, 아니면 프로세스 풀(4-1j와 같은 형태). 실패하면 남은 작업 취소.

    `run`(작업 → 행)은 기본이 이 모듈의 `run_task`다(부를 때 찾는다 — 시험의 monkeypatch가 닿는다). 4-1l이 자기 `run_task`를
    넘긴다(프로세스 풀에 넘기므로 모듈 최상위 함수여야 한다)."""
    if not tasks:
        return
    run = run or run_task
    n_workers = max(1, min(workers, len(tasks)))
    if n_workers == 1:
        for task in tasks:
            on_row(task, run(task))
        return
    pool = ProcessPoolExecutor(max_workers=n_workers)
    try:
        futures = {pool.submit(run, task): task for task in tasks}
        for future in as_completed(futures):
            on_row(futures[future], future.result())
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)


# ======================================================================
# runs.csv
# ======================================================================
row_key = j.row_key
key_text = j.key_text
cells = j.cells
cell_ids = j.cell_ids
cell_id_of = j.cell_id_of


def validate_row(row, context='행'):
    """4-1 행 조건(`default_inefficiency.validate_row`) + 조건 열이 조건의 기대값과 같은지."""
    cell = j.cell_by_id(cell_id_of(row))
    context = f'{context} {row_key(row)}'
    di.validate_row(row, cell, context)
    if row['combo'] not in (CANDIDATE, OFF):
        raise ValueError(f'{context}: 후보 {row["combo"]}는 이 러너 밖이다')
    if row['condition'] not in CONDITIONS:
        raise ValueError(f'{context}: 모르는 조건')
    want = expected_columns(row['condition'])
    got = {c: row[c] for c in want}
    if got != want:
        raise ValueError(f'{context}: 조건 열 불일치 {got} != {want}')
    if row['cfg_data_rx_phy_start_delay_us'] != DATA_RX_PHY_START_DELAY_US[row['cfg_ppdu_model']]:
        raise ValueError(f'{context}: 데이터 PPDU 수신 시작 지연 불일치')


def parse_row(raw):
    """CSV 한 행 → 타입대로(4-1 열은 `default_inefficiency.parse_row`). 깨졌으면 None."""
    base = di.parse_row(raw)
    if base is None:
        return None
    try:
        values = {c: raw[c] for c in CONDITION_COLUMNS}
        if any(v is None or v == '' for v in values.values()) or None in raw:
            return None
        for c in _BOOL_COLUMNS:
            if values[c] not in ('True', 'False'):
                return None
            values[c] = values[c] == 'True'
        for c in _INT_COLUMNS:
            values[c] = int(values[c])
        return {**base, **values}
    except (KeyError, ValueError, TypeError):
        return None


def load_rows(path):
    """runs.csv → 검사한 행. 헤더 불일치·깨진 행·중복 키는 거부한다."""
    with Path(path).open(newline='', encoding='utf-8') as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RUN_COLUMNS:
            raise ValueError(f'{path}: CSV 헤더가 이 러너의 RUN_COLUMNS와 다르다')
        rows = []
        for number, raw in enumerate(reader, start=2):
            row = parse_row(raw)
            if row is None:
                raise ValueError(f'{path}:{number}: 깨진 행 — 수동 검토 전에는 잇지 않는다')
            validate_row(row, str(path))
            rows.append(row)
    keys = [row_key(r) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError(f'{path}: 같은 (셀, 후보, 조건, seed) 행이 둘 이상이다')
    return rows


def append_row(path, row):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open('a', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(RUN_COLUMNS)
        writer.writerow([og._format(row[c]) for c in RUN_COLUMNS])
        handle.flush()
        os.fsync(handle.fileno())


# ======================================================================
# 계보(manifest) — 4-1j `Invocation`과 같은 규칙, 이 러너의 소스 목록으로
# ======================================================================
SOURCE_EXPERIMENTS = (*j.SOURCE_EXPERIMENTS, 'timing_bundle_decomp.py')
MANIFEST = j.MANIFEST


def source_paths():
    paths = sorted((ROOT / 'pedca_sim').rglob('*.py'))
    return paths + [ROOT / 'experiments' / name for name in SOURCE_EXPERIMENTS]


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): di.sha256(p) for p in source_paths()}


def dirty_sources():
    return j.git('status', '--porcelain', '--', 'pedca_sim', *(f'experiments/{n}' for n in SOURCE_EXPERIMENTS)).strip()


def reference_files(refs, ids=None):
    """기준 파일 → SHA-256. old·new = 셀마다 runs.csv, join = 4-1j의 `paper_nojoin/runs.csv`·`reproduction.json`·`run_manifest.json`."""
    ids = cell_ids() if ids is None else ids
    out = {}
    for name in ('old', 'new'):
        if name in refs:
            out[name] = dict(path=str(Path(refs[name]).resolve()), runs_csv_sha256=j.reference_hashes(refs[name], ids))
    if 'join' in refs:
        root = Path(refs['join'])
        out['join'] = dict(path=str(root.resolve()), sha256={
            rel: di.sha256(root / rel) for rel in (f'{BASE_CONDITION_4_1J}/runs.csv', 'reproduction.json', MANIFEST)})
    return out


def check_references_exist(refs, ids):
    for name in ('old', 'new'):
        for cid in ids:
            if not (Path(refs[name]) / cid / 'runs.csv').is_file():
                raise ValueError(f'기준 기록({name})이 없다: {Path(refs[name]) / cid / "runs.csv"}')
    for rel in (f'{BASE_CONDITION_4_1J}/runs.csv', 'reproduction.json', MANIFEST):
        if not (Path(refs['join']) / rel).is_file():
            raise ValueError(f'4-1j 기록이 없다: {Path(refs["join"]) / rel}')


class Invocation:
    """`run_manifest.json`의 `invocations`에 호출 하나를 남긴다(잠금 포함). 앞 호출과 소스 SHA가 다르면 거부.

    실험 이름·결정·소스 검사는 클래스 속성과 두 훅(`_dirty_sources`·`_source_hashes`)으로 둔다 — 4-1l이 하위 클래스로 자기
    값을 넣는다(4-1k 동작은 그대로: 훅은 부를 때 이 모듈의 함수를 찾는다)."""

    experiment = EXPERIMENT
    decision = DECISION

    def _dirty_sources(self):
        return dirty_sources()

    def _source_hashes(self):
        return source_hashes()

    def __init__(self, out, action, *, workers, allow_dirty, details):
        self.out = Path(out)
        self.path = self.out / MANIFEST
        dirty = self._dirty_sources()
        if dirty and not allow_dirty:
            raise ValueError('실행 소스가 git에서 깨끗하지 않다(먼저 커밋할 것):\n' + dirty)
        sources = self._source_hashes()
        self.out.mkdir(parents=True, exist_ok=True)
        self.lock = self.out / '.lock'
        try:
            fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise ValueError(f'동시 실행 잠금 존재: {self.lock}; 실행 중인 프로세스를 확인해야 한다') from exc
        os.write(fd, f'{socket.gethostname()} {os.getpid()}\n'.encode())
        os.close(fd)
        try:
            if self.path.exists():
                self.manifest = json.loads(self.path.read_text(encoding='utf-8'))
                if self.manifest.get('experiment') != self.experiment:
                    raise ValueError(f'{self.path}: 다른 실험의 manifest')
                for prior in self.manifest['invocations']:
                    if prior.get('source_sha256') != sources:
                        raise ValueError(f'{self.path}: 앞 호출({prior.get("action")}, {prior.get("started_utc")})과 '
                                         '실행 소스 SHA가 다르다 — 섞지 않는다. 새 --out을 쓸 것')
            else:
                self.manifest = dict(format=1, experiment=self.experiment, decision=self.decision, invocations=[])
            self.record = dict(action=action, status='running', started_utc=di.now(),
                git_head=j.git('rev-parse', 'HEAD').strip(), git_status_porcelain=dirty, dirty=bool(dirty),
                source_sha256=sources, python=sys.version, implementation=platform.python_implementation(),
                platform=platform.platform(), host=socket.gethostname(), workers=workers,
                episode_us=di.EPISODE_US, bandwidth_mhz=di.BANDWIDTH_MHZ, **details)
            self.manifest['invocations'].append(self.record)
            self.save()
        except BaseException:
            self.lock.unlink(missing_ok=True)
            raise

    def save(self):
        di.write_json(self.path, self.manifest)

    def finish(self, status, **extra):
        self.record.update(status=status, completed_utc=di.now(), **extra)
        self.save()
        self.lock.unlink(missing_ok=True)


def _run_tasks_into(path_of, tasks, workers, invocation, execute_fn=None, append=None):
    """작업을 돌려 `path_of(task)` CSV에 한 행씩 덧붙인다. 실패하면 manifest에 failed를 남기고 다시 던진다.

    `execute_fn`·`append`는 기본이 이 모듈의 `execute`·`append_row`다(4-1l이 자기 것을 넘긴다)."""
    execute_fn, append = execute_fn or execute, append or append_row
    written = {}
    keys = invocation.record.setdefault('row_keys_written', [])
    started = time.perf_counter()

    def persist(task, row):
        if row_key(row) != task.key:
            raise RuntimeError(f'행 키 {row_key(row)}가 작업 키 {task.key}와 다르다')
        path = path_of(task)
        append(path, row)
        written[path.parent.name] = written.get(path.parent.name, 0) + 1
        keys.append(key_text(row_key(row)))

    try:
        execute_fn(tasks, workers, persist)
    except BaseException:
        invocation.finish('failed', rows_written=written, wall_s=time.perf_counter() - started)
        raise
    invocation.save()
    return written, time.perf_counter() - started


def writers(out):
    """manifest의 호출 기록 → {행 키 문자열: 그 행을 쓴 호출의 인터프리터}(4-1j와 같은 형식)."""
    return j.writers(out)


def _existing(path, resume):
    if not path.exists():
        return []
    if not resume:
        raise ValueError(f'{path}가 이미 있다 — 이어 돌리려면 --resume')
    return load_rows(path)


def _check_manifest_for_resume(out, paths):
    if any(p.exists() for p in paths) and not (Path(out) / MANIFEST).exists():
        raise ValueError(f'{out}/{MANIFEST} 없이 runs.csv가 있다 — 계보 모르는 행을 잇지 않는다')


def check_out_dir(out, refs):
    return j.check_out_dir(out, list(refs.values()))


def make_refs(old_ref, new_ref, join_ref):
    return dict(old=Path(old_ref), new=Path(new_ref), join=Path(join_ref))


# ======================================================================
# 4-1j 출발점 M4 기록
# ======================================================================
def implementation_of(python_text):
    """인터프리터 문자열 → 'PyPy' | 'CPython' | None."""
    if not python_text:
        return None
    return 'PyPy' if 'PyPy' in python_text else 'CPython'


def load_join_base(join_ref):
    """4-1j `paper_nojoin/runs.csv`(출발점 M4) → {(셀, seed): 행}. 4-1j의 행 검사·계보 검사를 거친다.

    4-1j `reproduction.json`의 `exact_match`가 참이고 manifest가 깨끗한(한 소스 SHA, dirty 없음) 기록만 받는다. 행은 모두
    `paper_nojoin`·M4·SIFS 13·옛 PPDU·합류 끔이어야 한다(다른 칸 — 예: 합류 켬 `std_join`·옛 4-1 M4 — 을 잘못 쓰지 않게)."""
    join_ref = Path(join_ref)
    rep = json.loads((join_ref / 'reproduction.json').read_text(encoding='utf-8'))
    if rep.get('exact_match') is not True:
        raise ValueError(f'{join_ref}: 4-1j 앵커가 exact_match가 아니다 — 출발점 M4를 재사용하지 않는다')
    j._manifest_lineage(join_ref, allow_dirty=False)
    rows = j.load_rows(join_ref / BASE_CONDITION_4_1J / 'runs.csv')
    for r in rows:
        if (r['condition'], r['combo'], r['timing'], r['ds_cts_join'], r['cfg_join_all'], r['cfg_sifs_us'],
                r['cfg_ppdu_model']) != (BASE_CONDITION_4_1J, CANDIDATE, 'paper', False, False,
                                         paper_timing().sifs_time, PAPER_PPDU_MODEL):
            raise ValueError(f'{join_ref}: 출발점이 아닌 행 {row_key(r)}')
    return _index(rows, f'4-1j {BASE_CONDITION_4_1J}')


def join_base_writers(join_ref):
    """4-1j manifest → {행 키 문자열: 그 행을 쓴 인터프리터}."""
    return j.writers(join_ref)


# ======================================================================
# anchor — 재사용 기록 재현 + 분할 확인
# ======================================================================
#: 앵커 묶음 → (실행 집합 [(후보, 조건)], 기준 이름). 기준 이름 'old' = 옛 4-1, 'new' = 새 4-1, 'join' = 4-1j D.
ANCHOR_GROUPS = {
    'base_off': (((OFF, 'paper_nojoin'),), 'old'),
    'base_m4': (((CANDIDATE, 'paper_nojoin'),), 'join'),
    'std': (((CANDIDATE, 'std_nojoin'), (OFF, 'std_nojoin')), 'new'),
    'partition': (((CANDIDATE, 'paper_all_std'), (OFF, 'paper_all_std')), 'new'),
}
#: 4-1j 행과 대조할 때 더 맞대는 되읽기 열(4-1j 열 이름 → 이 러너 열 이름).
JOIN_EXTRA_COLUMNS = (('cfg_sifs_us', 'cfg_sifs_us'), ('cfg_ppdu_model', 'cfg_ppdu_model'), ('cfg_join_all', 'cfg_join_all'))


def anchor_group_of(combo, condition):
    for name, (sets, _ref) in ANCHOR_GROUPS.items():
        if (combo, condition) in sets:
            return name
    raise ValueError(f'앵커 묶음 밖의 (후보, 조건): {(combo, condition)}')


def normalize_groups(value=None):
    if value is None:
        return list(ANCHOR_GROUPS)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    if not requested or len(requested) != len(set(requested)) or not set(requested) <= set(ANCHOR_GROUPS):
        raise ValueError(f'anchor --groups는 {list(ANCHOR_GROUPS)}의 중복 없는 부분집합이어야 한다: {value!r}')
    return [g for g in ANCHOR_GROUPS if g in set(requested)]


def anchor_tasks(ids, groups=tuple(ANCHOR_GROUPS)):
    return [Task(combo, condition, cell['num_sta'], cell['num_vo'], ANCHOR_SEED, cell['vo_msdu_bytes'])
            for group in groups for combo, condition in ANCHOR_GROUPS[group][0]
            for cell in cells() if cell['cell_id'] in ids]


def _reference_row(row, refs, cache):
    """앵커 행 → (기준 이름, 기준 행, 기준 인터프리터)."""
    group = anchor_group_of(row['combo'], row['condition'])
    which = ANCHOR_GROUPS[group][1]
    cell = j.cell_by_id(cell_id_of(row))
    if which == 'join':
        if 'join' not in cache:
            cache['join'] = (load_join_base(refs['join']), join_base_writers(refs['join']))
        keyed, written = cache['join']
        ref = keyed.get((cell['cell_id'], row['seed']))
        impl = (written.get(key_text((cell['cell_id'], CANDIDATE, BASE_CONDITION_4_1J, row['seed']))) or {}).get(
            'implementation')
        return group, which, ref, impl
    if (which, cell['cell_id']) not in cache:
        cache[(which, cell['cell_id'])] = j.reference_rows(refs[which], cell)
    ref = cache[(which, cell['cell_id'])].get((row['combo'], row['seed']))
    return group, which, ref, implementation_of(j.reference_python(refs[which]))


def compare_anchor(rows, refs, written_by=None):
    """앵커 행마다 기준 행과 `REPRODUCTION_COLUMNS`(+ 4-1j 기준이면 되읽기 열)를 정확히 비교한다. 판정은 정확 일치뿐."""
    written_by = written_by or {}
    out, cache = [], {}
    order = {name: i for i, name in enumerate(ANCHOR_GROUPS)}
    for row in sorted(rows, key=lambda r: (order[anchor_group_of(r['combo'], r['condition'])],
                                           cell_ids().index(cell_id_of(r)), r['combo'])):
        group, which, ref, ref_impl = _reference_row(row, refs, cache)
        if ref is None:
            raise ValueError(f'기준 {which}에 {cell_id_of(row)} {row["combo"]} seed {row["seed"]} 행이 없다')
        diffs = [dict(column=c, new=row[c], reference=ref[c]) for c in REPRODUCTION_COLUMNS if not di._same(row[c], ref[c])]
        if which == 'join':
            diffs += [dict(column=mine, new=row[mine], reference=ref[theirs]) for theirs, mine in JOIN_EXTRA_COLUMNS
                      if row[mine] != ref[theirs]]
        rel = [abs(m['new'] - m['reference']) / max(abs(m['reference']), 1e-300) for m in diffs
               if isinstance(m['new'], float) and isinstance(m['reference'], float)
               and math.isfinite(m['new']) and math.isfinite(m['reference'])]
        writer = written_by.get(key_text(row_key(row)))
        out.append(dict(group=group, cell_id=cell_id_of(row), combo=row['combo'], condition=row['condition'],
                        seed=row['seed'], reference=which, match=not diffs, mismatches=diffs,
                        mismatch_columns=[m['column'] for m in diffs], fingerprint_match=row['fingerprint'] == ref['fingerprint'],
                        max_float_rel_diff=max(rel) if rel else None, written_by=writer,
                        reference_implementation=ref_impl,
                        interpreter_match=(writer or {}).get('implementation') == ref_impl if writer and ref_impl else None,
                        fingerprint=row['fingerprint'], reference_fingerprint=ref['fingerprint']))
    return out


def reproduction_report(rows, refs, ids, written_by=None):
    compared = compare_anchor(rows, refs, written_by)
    groups = {}
    for name, (sets, which) in ANCHOR_GROUPS.items():
        mine = [r for r in compared if r['group'] == name]
        expected = len(cell_ids()) * len(sets)
        groups[name] = dict(reference=which, sets=[list(s) for s in sets], expected_rows=expected,
                            compared_rows=len(mine), matched_rows=sum(r['match'] for r in mine),
                            exact_match=len(mine) == expected and all(r['match'] for r in mine) and ids == cell_ids(),
                            interpreter_mismatched_rows=sum(r['interpreter_match'] is False for r in mine))
    expected = sum(g['expected_rows'] for g in groups.values())
    mismatched = [r for r in compared if not r['match']]
    complete = len(compared) == expected and ids == cell_ids()
    shown = [{**r, 'mismatches': [{k: (repr(v) if isinstance(v, float) and not math.isfinite(v) else v)
                                   for k, v in m.items()} for m in r['mismatches']]} for r in compared]
    return dict(experiment=EXPERIMENT, decision=DECISION, seed=ANCHOR_SEED,
        columns=list(REPRODUCTION_COLUMNS), excluded_columns=dict(di.REPRODUCTION_EXCLUDED),
        join_extra_columns=[m for _t, m in JOIN_EXTRA_COLUMNS],
        references=reference_files(refs, ids), reference_python={k: j.reference_python(v) for k, v in refs.items()},
        cells=ids, groups=groups, expected_rows=expected, compared_rows=len(compared),
        matched_rows=len(compared) - len(mismatched), mismatched_rows=len(mismatched), complete=complete,
        fingerprint_mismatched_rows=sum(not r['fingerprint_match'] for r in compared),
        interpreter_mismatched_rows=sum(r['interpreter_match'] is False for r in compared),
        all_compared_match=bool(compared) and not mismatched,
        partition_exact_match=groups['partition']['exact_match'],
        exact_match=complete and not mismatched, rows=shown)


def run_anchor(out, *, workers=1, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF,
               cells_arg=None, groups=None, resume=False, dry_run=False, allow_dirty=False):
    refs = make_refs(old_ref, new_ref, join_ref)
    out = check_out_dir(out, refs)
    ids = j.normalize_cells(cells_arg)
    groups = normalize_groups(groups)
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    tasks = anchor_tasks(ids, groups)
    if dry_run:
        print(json.dumps(dict(action='anchor', task_count=len(tasks), cells=ids, seed=ANCHOR_SEED, workers=workers,
                              groups={g: dict(sets=[list(s) for s in ANCHOR_GROUPS[g][0]], reference=ANCHOR_GROUPS[g][1],
                                              task_count=len(anchor_tasks(ids, [g]))) for g in groups},
                              wall_estimate=j.estimate(tasks, workers)), ensure_ascii=False, indent=2))
        return None
    check_references_exist(refs, ids)
    load_join_base(refs['join'])        # 4-1j 출발점 기록의 계보를 실행 전에 확인
    path = out / 'anchor' / 'runs.csv'
    _check_manifest_for_resume(out, [path])
    existing = _existing(path, resume)
    done = {row_key(r) for r in existing}
    stray = done - {t.key for t in anchor_tasks(cell_ids())}
    if stray:
        raise ValueError(f'{path}: 앵커 계획 밖 행 {sorted(stray)[:3]}…')
    todo = [t for t in tasks if t.key not in done]
    invocation = Invocation(out, 'anchor', workers=workers, allow_dirty=allow_dirty, details=dict(
        cells=ids, seeds=[ANCHOR_SEED], groups=groups, resume=resume, task_count=len(tasks),
        skipped_existing=len(tasks) - len(todo), references=reference_files(refs, ids)))
    print(f'{di.now()} anchor {groups}: {len(todo)}회 실행(이미 있음 {len(tasks) - len(todo)})', flush=True)
    written, wall = _run_tasks_into(lambda _t: path, todo, workers, invocation)
    # 보고는 이 파일에 쌓인 앵커 행 전부로 낸다(다른 인터프리터로 돈 앞 호출의 묶음 포함) — 84행이 다 있어야 exact_match.
    try:
        report_ids = cell_ids() if cells_arg is None else ids
        rows = [r for r in load_rows(path) if cell_id_of(r) in report_ids]
        report = reproduction_report(rows, refs, report_ids, writers(out))
        di.write_json(out / 'reproduction.json', report)
    except BaseException:
        invocation.finish('failed', rows_written=written, wall_s=wall)
        raise
    invocation.finish('completed', rows_written=written, wall_s=wall, reproduction_exact_match=report['exact_match'],
                      reproduction_sha256=di.sha256(out / 'reproduction.json'))
    print(f"앵커: 비교 {report['compared_rows']}/{report['expected_rows']}행, 일치 {report['matched_rows']}, "
          f"불일치 {report['mismatched_rows']}, 분할 확인 exact={report['partition_exact_match']}, "
          f"exact_match={report['exact_match']} → {out / 'reproduction.json'}")
    return report


# ======================================================================
# run — 세 조건 × {M4, 끔}
# ======================================================================
def normalize_conditions(value=None):
    if value is None:
        return list(NEW_CONDITIONS)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    unknown = [c for c in requested if c not in CONDITIONS]
    if unknown:
        raise ValueError(f'모르는 조건: {unknown} (알려진 조건 {list(CONDITIONS)})')
    other = [c for c in requested if c not in NEW_CONDITIONS]
    if other:
        raise ValueError(f'{other}는 재사용 칸이거나 앵커 전용이다 — run은 {list(NEW_CONDITIONS)}만 돌린다')
    if not requested or len(requested) != len(set(requested)):
        raise ValueError('--conditions: 빈 값 또는 중복')
    return [c for c in NEW_CONDITIONS if c in set(requested)]


def main_tasks(conditions, ids, seeds):
    return [Task(combo, condition, cell['num_sta'], cell['num_vo'], seed, cell['vo_msdu_bytes'])
            for condition in conditions for cell in cells() if cell['cell_id'] in ids
            for combo in (CANDIDATE, OFF) for seed in seeds]


def run_main(out, *, workers=1, conditions=None, cells_arg=None, seeds_arg=None, resume=False, dry_run=False,
             allow_dirty=False, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF):
    refs = make_refs(old_ref, new_ref, join_ref)
    out = check_out_dir(out, refs)
    conditions = normalize_conditions(conditions)
    ids = j.normalize_cells(cells_arg)
    seeds = j.normalize_seeds(seeds_arg)
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    tasks = main_tasks(conditions, ids, seeds)
    if dry_run:
        print(json.dumps(dict(action='run', task_count=len(tasks), conditions=conditions, cells=ids, seeds=seeds,
                              combos=[CANDIDATE, OFF], workers=workers, wall_estimate=j.estimate(tasks, workers)),
                         ensure_ascii=False, indent=2))
        return None
    paths = {c: out / c / 'runs.csv' for c in conditions}
    _check_manifest_for_resume(out, [out / c / 'runs.csv' for c in NEW_CONDITIONS])
    done = set()
    for condition, path in paths.items():
        rows = _existing(path, resume)
        if any(r['condition'] != condition for r in rows):
            raise ValueError(f'{path}: 다른 조건 행이 섞였다')
        keys = {row_key(r) for r in rows}
        stray = keys - {t.key for t in main_tasks([condition], cell_ids(), SEEDS)}
        if stray:
            raise ValueError(f'{path}: 계획 밖 행 {sorted(stray)[:3]}…')
        done |= keys
    todo = [t for t in tasks if t.key not in done]
    available = {k: v for k, v in refs.items()
                 if (k == 'join' and (v / BASE_CONDITION_4_1J / 'runs.csv').is_file())
                 or (k != 'join' and all((v / cid / 'runs.csv').is_file() for cid in ids))}
    invocation = Invocation(out, 'run', workers=workers, allow_dirty=allow_dirty, details=dict(
        conditions=conditions, cells=ids, seeds=seeds, resume=resume, task_count=len(tasks),
        skipped_existing=len(tasks) - len(todo),
        references={**{k: None for k in refs}, **reference_files(available, ids)}))
    print(f'{di.now()} run: {len(todo)}회 실행(이미 있음 {len(tasks) - len(todo)})', flush=True)
    written, wall = _run_tasks_into(lambda t: paths[t.condition], todo, workers, invocation)
    try:
        for path in paths.values():
            if path.exists():
                load_rows(path)
    except BaseException:
        invocation.finish('failed', rows_written=written, wall_s=wall)
        raise
    invocation.finish('completed', rows_written=written, wall_s=wall,
                      runs_csv_sha256={c: di.sha256(p) for c, p in paths.items() if p.exists()})
    print(f'{di.now()} run 완료: {written}')
    return written


# ======================================================================
# summarize — 묶음 분해 표
# ======================================================================
#: 수준(quantity): gap = 끔 − M4, off = 끔, m4 = M4. 몫은 모두 "출발점 − 조건"(양수 = 표준으로 바꾸니 줄었다).
QUANTITIES = ('gap', 'off', 'm4')
QUANTITY_LABEL = {'gap': '차이(끔 − M4)', 'off': '끔 수준', 'm4': 'M4 수준'}
#: 효과 이름 → 설명. `<수준>_<효과>` 열로 낸다.
EFFECTS = (
    ('ifs', '① 몫 = base − ①'),
    ('resp', '② 몫 = base − ②'),
    ('ppdu', '③ 몫 = base − ③'),
    ('total', '전체 = base − std'),
    ('resid', '상호작용 잔차 = 전체 − (① + ② + ③)'),
)
MECHANISM_KPIS = j.MECHANISM_KPIS     # pedca_txops, ds_transmitted, collision_rate
IDENTITY_TOL_US = j.IDENTITY_TOL_US


def _index(rows, what):
    return j._index(rows, what)


def load_inputs(out, refs):
    """조건 짧은 이름 → {'m4': {(셀, seed): 행}, 'off': {...}}.

    base M4 = 4-1j D, base 끔 = 옛 4-1 끔, std = 새 4-1 M4·끔, ①②③ = 이 러너의 runs.csv(조건 하나에 M4·끔)."""
    sets = {'base': dict(m4=None, off=[]), 'std': dict(m4=[], off=[])}
    for cell in cells():
        for (combo, _seed), row in j.reference_rows(refs['old'], cell).items():
            if combo == OFF:
                sets['base']['off'].append(row)
        for (combo, _seed), row in j.reference_rows(refs['new'], cell).items():
            if combo == CANDIDATE:
                sets['std']['m4'].append(row)
            elif combo == OFF:
                sets['std']['off'].append(row)
    data = {'base': dict(m4=load_join_base(refs['join']), off=_index(sets['base']['off'], 'base 끔(옛 4-1)')),
            'std': dict(m4=_index(sets['std']['m4'], 'std M4(새 4-1)'), off=_index(sets['std']['off'], 'std 끔(새 4-1)'))}
    for key in ('ifs', 'resp', 'ppdu'):
        condition = KEYS[key]
        path = Path(out) / condition / 'runs.csv'
        if not path.is_file():
            raise ValueError(f'{condition} 기록이 없다: {path}')
        rows = load_rows(path)
        if any(r['condition'] != condition for r in rows):
            raise ValueError(f'{path}: 다른 조건 행이 섞였다')
        data[key] = dict(m4=_index([r for r in rows if r['combo'] == CANDIDATE], f'{condition} M4'),
                         off=_index([r for r in rows if r['combo'] == OFF], f'{condition} 끔'))
    return data


def per_seed_levels(data, cell_id, metric, keys=None):
    """조건 짧은 이름 → {'off': [...], 'm4': [...], 'gap': [...]} (us, seed 4–8 순서 — seed 짝은 이 순서로 맞춘다).
    `keys`는 기본 `KEYS`(4-1l이 자기 조건 이름을 넘긴다)."""
    out = {}
    for key in (KEYS if keys is None else keys):
        off = [data[key]['off'][(cell_id, s)][metric] for s in SEEDS]
        m4 = [data[key]['m4'][(cell_id, s)][metric] for s in SEEDS]
        for s in SEEDS:   # seed 짝 확인: 같은 seed의 행끼리만 뺀다
            if data[key]['off'][(cell_id, s)]['seed'] != s or data[key]['m4'][(cell_id, s)]['seed'] != s:
                raise AssertionError('seed 짝이 어긋났다')
        out[key] = dict(off=off, m4=m4, gap=[o - m for o, m in zip(off, m4)])
    return out


def effects_per_seed(levels, parts=None, endpoint='std'):
    """수준 → 효과 → seed별 값. 몫_k = base − k, 전체 = base − 도착점, 잔차 = 전체 − Σ 몫.
    `parts`(몫을 낼 조건 이름)는 기본 `BUNDLE_ORDER`, 도착점은 기본 'std'(4-1l은 네 값과 ② 전체를 넘긴다)."""
    parts = BUNDLE_ORDER if parts is None else tuple(parts)
    out = {}
    n = len(SEEDS)
    for q in QUANTITIES:
        base = levels['base'][q]
        e = {k: [base[i] - levels[k][q][i] for i in range(n)] for k in parts}
        e['total'] = [base[i] - levels[endpoint][q][i] for i in range(n)]
        e['resid'] = [e['total'][i] - sum(e[k][i] for k in parts) for i in range(n)]
        out[q] = e
    return out


def check_identities(levels, effects, parts=None, endpoint='std'):
    """seed마다: 차이 = 끔 − M4(조건마다), 차이 몫 = 끔 몫 − M4 몫(효과마다), 전체 = Σ 몫 + 잔차(수준마다).
    조건은 `levels`에 있는 것 전부, 효과는 `effects['gap']`에 있는 것 전부(4-1k에서는 `KEYS`·`EFFECTS`와 같다).
    `parts`·`endpoint`는 `effects_per_seed`와 같다."""
    parts = BUNDLE_ORDER if parts is None else tuple(parts)
    close = lambda a, b: math.isclose(a, b, rel_tol=0.0, abs_tol=IDENTITY_TOL_US)  # noqa: E731
    for i in range(len(SEEDS)):
        for key in levels:
            if not close(levels[key]['gap'][i], levels[key]['off'][i] - levels[key]['m4'][i]):
                raise AssertionError(f'항등식이 깨졌다: Δ_{key} != 끔 − M4')
        for name in effects['gap']:
            if not close(effects['gap'][name][i], effects['off'][name][i] - effects['m4'][name][i]):
                raise AssertionError(f'항등식이 깨졌다: 차이 {name} != 끔 {name} − M4 {name}')
        for q in QUANTITIES:
            e = effects[q]
            if not close(e['total'][i], sum(e[k][i] for k in parts) + e['resid'][i]):
                raise AssertionError(f'항등식이 깨졌다: {q} 전체 != Σ 몫 + 잔차')
            if not close(e['total'][i], levels['base'][q][i] - levels[endpoint][q][i]):
                raise AssertionError(f'항등식이 깨졌다: {q} 전체 != base − {endpoint}')


def _stats_columns(prefix, values):
    stats = mean_ci95(values)
    return {f'{prefix}_mean_ms': stats['mean'] / 1000, f'{prefix}_ci95_low_ms': stats['ci95_low'] / 1000,
            f'{prefix}_ci95_high_ms': stats['ci95_high'] / 1000, f'{prefix}_ci_above0': stats['ci95_low'] > 0,
            f'{prefix}_ci_below0': stats['ci95_high'] < 0, f'{prefix}_per_seed_ms': json.dumps([v / 1000 for v in values])}


def decompose_cell(data, cell):
    """셀 하나 → 지표마다 분해 레코드(us 값은 ms로)."""
    cid = cell['cell_id']
    mech = {}
    for key in KEYS:
        for kpi in MECHANISM_KPIS:
            mech[f'm4_{key}_{kpi}_mean'] = mean_ci95([data[key]['m4'][(cid, s)][kpi] for s in SEEDS])['mean']
        mech[f'off_{key}_collision_rate_mean'] = mean_ci95([data[key]['off'][(cid, s)]['collision_rate']
                                                            for s in SEEDS])['mean']
    records = []
    for metric in METRICS:
        levels = per_seed_levels(data, cid, metric)
        effects = effects_per_seed(levels)
        check_identities(levels, effects)
        r = dict(cell_id=cid, num_sta=cell['num_sta'], num_vo=cell['num_vo'], vo_msdu_bytes=cell['vo_msdu_bytes'],
                 metric=metric, seed_n=len(SEEDS))
        for key in KEYS:
            r[f'off_{key}_mean_ms'] = mean_ci95(levels[key]['off'])['mean'] / 1000
            r[f'm4_{key}_mean_ms'] = mean_ci95(levels[key]['m4'])['mean'] / 1000
            r.update(_stats_columns(f'delta_{key}', levels[key]['gap']))
        for q in QUANTITIES:
            for name, _label in EFFECTS:
                r.update(_stats_columns(f'{q}_eff_{name}', effects[q][name]))
        r.update(mech)
        records.append(r)
    return records


def aggregate_prefixes():
    return [f'delta_{k}' for k in KEYS] + [f'{q}_eff_{name}' for q in QUANTITIES for name, _l in EFFECTS]


def aggregate(records, prefixes=None):
    """지표·값마다 14셀 집계: CI가 0 위·아래인 셀 수, 셀 평균의 단순 평균·최소·최대(ms). 셀 사이 CI는 내지 않는다.
    `prefixes`는 기본 `aggregate_prefixes()`(4-1l이 자기 열 머리를 넘긴다)."""
    out = {}
    for metric in METRICS:
        rows = [r for r in records if r['metric'] == metric]
        for prefix in (aggregate_prefixes() if prefixes is None else prefixes):
            means = [r[f'{prefix}_mean_ms'] for r in rows]
            out[(metric, prefix)] = dict(above=sum(r[f'{prefix}_ci_above0'] for r in rows),
                                         below=sum(r[f'{prefix}_ci_below0'] for r in rows), cells=len(rows),
                                         mean_of_cell_means_ms=sum(means) / len(means) if means else float('nan'),
                                         min_ms=min(means) if means else float('nan'),
                                         max_ms=max(means) if means else float('nan'))
    return out


def _manifest_lineage(out, allow_dirty, experiment=None):
    """manifest 계보 검사(한 소스 SHA, dirty 없음). `experiment`는 기본 이 실험(4-1l이 자기 이름을 넘긴다)."""
    path = Path(out) / MANIFEST
    if not path.is_file():
        raise ValueError(f'{path}가 없다')
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if manifest.get('experiment') != (EXPERIMENT if experiment is None else experiment):
        raise ValueError(f'{path}: 다른 실험의 manifest')
    invocations = manifest.get('invocations') or []
    if not invocations:
        raise ValueError(f'{path}: 호출 기록이 없다')
    if len({json.dumps(i['source_sha256'], sort_keys=True) for i in invocations}) != 1:
        raise ValueError(f'{path}: 호출마다 실행 소스 SHA가 다르다')
    if any(i.get('dirty') for i in invocations) and not allow_dirty:
        raise ValueError(f'{path}: 깨끗하지 않은 소스로 돈 호출이 있다(--allow-dirty는 시험 전용)')
    return manifest


def summarize(out, *, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF, allow_dirty=False):
    refs = make_refs(old_ref, new_ref, join_ref)
    out = check_out_dir(out, refs)
    manifest = _manifest_lineage(out, allow_dirty)
    rep_path = out / 'reproduction.json'
    if not rep_path.is_file():
        raise ValueError(f'{rep_path}가 없다 — anchor를 먼저 돌릴 것')
    reproduction = json.loads(rep_path.read_text(encoding='utf-8'))
    if reproduction.get('exact_match') is not True or reproduction.get('partition_exact_match') is not True:
        raise ValueError('앵커(재사용 재현·분할 확인)가 exact_match가 아니다 — 요약하지 않는다')
    current = reference_files(refs)
    if reproduction.get('references') != current:
        raise ValueError('앵커 때 대조한 기준 기록(경로·SHA)과 지금 기준 기록이 다르다')
    data = load_inputs(out, refs)
    records = [r for cell in cells() for r in decompose_cell(data, cell)]
    counts = aggregate(records)
    og.write_dict_csv(out / 'decomposition.csv', records)
    agg_rows = [dict(metric=m, value=p, **v) for (m, p), v in counts.items()]
    og.write_dict_csv(out / 'aggregate.csv', agg_rows)
    write_summary_md(out / 'summary.md', records, counts, reproduction, refs, manifest)
    di.write_json(out / 'summary_manifest.json', dict(experiment=EXPERIMENT, decision=DECISION, created_utc=di.now(),
        run_manifest_sha256=di.sha256(out / MANIFEST), reproduction_sha256=di.sha256(rep_path), references=current,
        runs_csv_sha256={c: di.sha256(out / c / 'runs.csv') for c in NEW_CONDITIONS},
        decomposition_sha256=di.sha256(out / 'decomposition.csv'), aggregate_sha256=di.sha256(out / 'aggregate.csv'),
        summary_sha256=di.sha256(out / 'summary.md'), records=len(records)))
    print(f"분해 {len(records)}행 → {out / 'decomposition.csv'}, {out / 'aggregate.csv'}, {out / 'summary.md'}")
    return records


def write_summary_md(path, records, counts, reproduction, refs, manifest):
    ms = lambda v: f'{v:+.3f}'  # noqa: E731
    ci = lambda r, p: f"{ms(r[p + '_mean_ms'])} [{ms(r[p + '_ci95_low_ms'])}, {ms(r[p + '_ci95_high_ms'])}]"  # noqa: E731
    mark = lambda r, p: '>0' if r[p + '_ci_above0'] else ('<0' if r[p + '_ci_below0'] else '')  # noqa: E731
    cell_name = lambda r: f"{r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']}"  # noqa: E731
    heads = sorted({i['git_head'] for i in manifest['invocations']})
    impls = sorted({f"{i['action']}: {i['implementation']}" for i in manifest['invocations']})
    groups = reproduction.get('groups', {})
    labels = {'base': 'base(옛, 합류 없음)', 'ifs': '① IFS', 'resp': '② 응답·타임아웃', 'ppdu': '③ PPDU', 'std': 'std(표준)'}
    lines = [
        '# 4-1k 타이밍 묶음 분해 (결정 137) — 표만, 해석은 저자', '',
        f'혼합 {len(cells())}셀(4-1 셀 중 전원 VO 4셀 제외) × {{기본 P-EDCA M4 `{CANDIDATE}`, 끔 `{OFF}`}} × seed 4–8, '
        '5 s, 80 MHz, BSS 1, ideal PHY. 모든 조건 DS-CTS 합류 끔.',
        '묶음(옛 → 표준): ① `sifs_time` 13 → 16, `pifs_time` 22 → 25 µs · ② `non_ht_rx_phy_start_delay` 24 → 20, '
        '`eifs_ack_tx_time` 32 → 44, `block_ack_tx_time` 32 → 60 µs, `legacy_response_timeout` True → False · '
        '③ `ppdu_model` `he_su_legacy_v2` → `uhr_mu`(데이터 PPDU 수신 시작 지연 24 → 40 µs 포함).',
        f'조건: base = 옛 타이밍 + 합류 없음(4-1j 칸 D — M4 `{refs["join"].resolve()}/paper_nojoin`, '
        f'끔 옛 4-1 `{refs["old"].resolve()}`), ①·②·③ = base에서 그 묶음만 표준(이 실행), '
        f'std = 표준(새 4-1 `{refs["new"].resolve()}`).',
        'Δ_X(s) = 끔_X(s) − M4_X(s), 단위 ms(양수 = M4가 끔보다 낮다). 평균 [CI95], Student t n = 5(t = 2.776). '
        '`>0`/`<0` = CI 전체가 0보다 위/아래. 다중 비교 보정 없음.',
        '몫(seed 짝, 양수 = 표준으로 바꾸니 값이 줄었다): 차이 몫 = Δ_base − Δ_k, 끔 몫 = 끔_base − 끔_k, M4 몫 = M4_base − M4_k '
        '(차이 몫 = 끔 몫 − M4 몫). 전체 = base − std, 상호작용 잔차 = 전체 − (① + ② + ③). 항등식은 seed마다 수치로 확인했다.',
        f"앵커(seed {reproduction['seed']}): {reproduction['matched_rows']}/{reproduction['expected_rows']}행 44열 일치, "
        f"exact_match = {reproduction['exact_match']}; 묶음별 "
        + ', '.join(f"{g} {v['matched_rows']}/{v['expected_rows']}" for g, v in groups.items())
        + f". 분할 확인(①②③을 모두 바꾼 `paper_all_std` = 새 4-1 기록) = {reproduction['partition_exact_match']}. "
        f"실행 커밋 {', '.join(heads)}; 인터프리터 {'; '.join(impls)}.", '',
        '## 14셀 집계', '',
        '"위 / 아래" = CI95가 0보다 전부 위 / 아래인 셀 수(14셀 중). 셀 평균 = 14셀 평균값의 단순 평균(가중 없음, CI 없음), [최소, 최대].', '']
    for metric in METRICS:
        lines += [f'### {metric}', '', '| 값 | 위 / 아래 | 셀 평균 ms [최소, 최대] |', '|---|---|---|']
        for key in KEYS:
            c = counts[(metric, f'delta_{key}')]
            lines.append(f"| Δ {labels[key]} | {c['above']} / {c['below']} | {ms(c['mean_of_cell_means_ms'])} "
                         f"[{ms(c['min_ms'])}, {ms(c['max_ms'])}] |")
        for q in QUANTITIES:
            for name, label in EFFECTS:
                c = counts[(metric, f'{q}_eff_{name}')]
                lines.append(f"| {QUANTITY_LABEL[q]} {label} | {c['above']} / {c['below']} | "
                             f"{ms(c['mean_of_cell_means_ms'])} [{ms(c['min_ms'])}, {ms(c['max_ms'])}] |")
        lines.append('')
    for metric in METRICS:
        rows = [r for r in records if r['metric'] == metric]
        lines += [f'## {metric} — 조건별 Δ = 끔 − M4 (ms)', '',
                  '| STA/VO/B | ' + ' | '.join(f'Δ {labels[k]}' for k in KEYS) + ' |', '|---|' + '---|' * len(KEYS)]
        for r in rows:
            lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{ci(r, f'delta_{k}')} {mark(r, f'delta_{k}')}".rstrip()
                                                          for k in KEYS) + ' |')
        lines += ['', f'## {metric} — 조건별 끔·M4 평균 (ms)', '',
                  '| STA/VO/B | ' + ' | '.join(f'끔 {k}' for k in KEYS) + ' | ' + ' | '.join(f'M4 {k}' for k in KEYS) + ' |',
                  '|---|' + '---|' * (2 * len(KEYS))]
        for r in rows:
            lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{r[f'off_{k}_mean_ms']:.3f}" for k in KEYS) + ' | '
                         + ' | '.join(f"{r[f'm4_{k}_mean_ms']:.3f}" for k in KEYS) + ' |')
        for q in QUANTITIES:
            lines += ['', f'## {metric} — {QUANTITY_LABEL[q]}의 몫 (ms)', '',
                      '| STA/VO/B | ' + ' | '.join(label for _n, label in EFFECTS) + ' |', '|---|' + '---|' * len(EFFECTS)]
            for r in rows:
                lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{ci(r, f'{q}_eff_{n}')} {mark(r, f'{q}_eff_{n}')}".rstrip()
                                                              for n, _l in EFFECTS) + ' |')
        lines.append('')
    lines += ['## 기작 참고 — 조건별 seed 4–8 평균', '',
              '| STA/VO/B | ' + ' | '.join(f'M4 {kpi} {k}' for kpi in MECHANISM_KPIS for k in KEYS)
              + ' | ' + ' | '.join(f'끔 collision_rate {k}' for k in KEYS) + ' |',
              '|---|' + '---|' * (len(MECHANISM_KPIS) * len(KEYS) + len(KEYS))]
    for r in [r for r in records if r['metric'] == METRICS[0]]:
        vals = [f"{r[f'm4_{k}_{kpi}_mean']:.4f}" if kpi == 'collision_rate' else f"{r[f'm4_{k}_{kpi}_mean']:.1f}"
                for kpi in MECHANISM_KPIS for k in KEYS]
        vals += [f"{r[f'off_{k}_collision_rate_mean']:.4f}" for k in KEYS]
        lines.append(f'| {cell_name(r)} | ' + ' | '.join(vals) + ' |')
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


# ======================================================================
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('action', choices=('anchor', 'run', 'summarize'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--old-ref', type=Path, default=DEFAULT_OLD_REF, help='옛 4-1 기록 폴더(13 µs + 합류, CPython, 읽기만)')
    parser.add_argument('--new-ref', type=Path, default=DEFAULT_NEW_REF, help='새 4-1 기록 폴더(표준 + 합류 없음, PyPy, 읽기만)')
    parser.add_argument('--join-ref', type=Path, default=DEFAULT_JOIN_REF, help='4-1j 출력 폴더(paper_nojoin = 출발점 M4, 읽기만)')
    parser.add_argument('--groups', help=f'anchor: {",".join(ANCHOR_GROUPS)}의 부분집합(기본 전부)')
    parser.add_argument('--conditions', help=f'run: 쉼표 구분, 기본 {",".join(NEW_CONDITIONS)}')
    parser.add_argument('--cells', help='쉼표 구분 셀 ID(기본 혼합 14셀)')
    parser.add_argument('--seeds', help='run: 예 4-8 또는 4,5(기본 4-8)')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-dirty', action='store_true', help='시험 전용 — 깨끗하지 않은 소스로 실행(manifest에 남고 summarize가 거부)')
    args = parser.parse_args(argv)
    refs = dict(old_ref=args.old_ref, new_ref=args.new_ref, join_ref=args.join_ref)
    if args.action == 'anchor':
        report = run_anchor(args.out, workers=args.workers, cells_arg=args.cells, groups=args.groups, resume=args.resume,
                            dry_run=args.dry_run, allow_dirty=args.allow_dirty, **refs)
        # 0 = exact_match(84행 전부 일치), 2 = 비교한 행은 모두 일치하나 아직 84행이 아님, 1 = 불일치.
        if report is None or report['exact_match']:
            return 0
        return 2 if report['all_compared_match'] else 1
    if args.action == 'run':
        run_main(args.out, workers=args.workers, conditions=args.conditions, cells_arg=args.cells, seeds_arg=args.seeds,
                 resume=args.resume, dry_run=args.dry_run, allow_dirty=args.allow_dirty, **refs)
        return 0
    summarize(args.out, allow_dirty=args.allow_dirty, **refs)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
