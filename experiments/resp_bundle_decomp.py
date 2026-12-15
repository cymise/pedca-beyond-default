"""4-1k의 ② 응답·타임아웃 묶음을 네 값으로 나눈다(4-1l, 결정 149·150 — 결정 139 재개).

왜
--
4-1k(결정 137, `timing_bundle_decomp.py`)에서 기본 P-EDCA M4(`a2_cw7-7_ds0_p1_q2`, D2.0 Table 37-1)와 P-EDCA 끔(`nopedca_be3`)의
최악 VO STA p95·p99 차이(끔 − M4)가 옛 타이밍 → 표준 타이밍으로 가며 줄어든 몫은 거의 모두 ② 응답·타임아웃 묶음에서 나왔다.
그 묶음의 네 값을 하나씩 표준으로 바꿔 잰다(4-1k와 같은 설계, 묶음 대신 필드 — 결정 149). BlockAck 길이만은 표준 타임아웃
위에서 잰다(결정 150 BA (나)), 쌍 "EIFS의 Ack 길이 + 타임아웃"을 기본 실행에 넣는다(결정 150 쌍 (ㄱ)). 판정 문장은 쓰지 않는다(해석은 저자).

네 값 — 옛 값(`paper_timing()`) → 표준 값(`TimingConfig()` 기본). 4-1k ② 묶음(`timing_bundle_decomp.BUNDLES['resp']`)과 같은 필드·같은 순서
---------------------------------------------------------------------------------------------------------------------------
| 짧은 이름 | 필드 | 옛 → 표준 |
|---|---|---|
| `rxdelay` | `timing.non_ht_rx_phy_start_delay` | 24 → 20 µs (REVmf Table 17-25) |
| `eifsack` | `timing.eifs_ack_tx_time` | 32 → 44 µs (REVmf §10.3.7 식 (10-7)) |
| `ba` | `timing.block_ack_tx_time` | 32 → 60 µs (§17.4.3 식 (17-29), Compressed BA 56 B @ 12 Mb/s) |
| `timeout` | `timing.legacy_response_timeout` | True → False (§10.3.2.9 ¶4, §10.23.2.2 ¶0, §10.23.2.4 c)) |

값의 근거는 `pedca_sim/config.py` `TimingConfig` 필드 주석과 `paper_timing()` 독스트링. 네 값이 4-1k ② 묶음과 다르면 이 모듈은
import 때 멈춘다(`_check_fields`). 두 프리셋이 같은 값인 이웃 필드 — 표준 타임아웃이 읽는 `response_rx_phy_start_delay`(20),
옛 타임아웃이 읽는 `rx_phy_start_delay`(24)·`ack_tx_time`(32), `cts_time`(44) — 는 어느 조건에서도 바뀌지 않는다(시험이 고정).

필드 사이 결합(적대적 검증, 2026-11-24 — 시험이 고정)
------------------------------------------------------
- **`ba` 단독은 퇴화한다.** 옛 응답 타임아웃 규칙은 데이터 뒤 AckTimeout의 응답 길이로 BlockAck이어도 `ack_tx_time`(32)을 쓴다
  (`sta.py` `_service_txop`의 `_response_timeout_at(frame.end_time, t.ack_tx_time)` — "재현 그대로 둔다"). 그래서 타임아웃 끝 =
  송신 끝 + SIFS + `rx_phy_start_delay`(24) + 32이고, BlockAck(VO는 4-1 모든 셀에서 BA 협정이 있다)이 60 µs면 응답 끝 = 송신 끝 +
  SIFS + 60이 그보다 늦어 **모든 BA 교환이 실패**한다. 실측(PyPy, 5 s, seed 4): 8/2/160·16/8/1600에서 M4·끔 모두 VO 전달 0
  (`worst_vo_p95_us`·`p99` = NaN) → 4-1 행 검사(`density_judgment.validate_kpi_values`)가 그 행을 거부한다. 이 러너는 그런 조건을
  돌리기 전에 거부한다(`degenerate_reason` — `run`은 조건 하나라도 걸리면 아무것도 돌리지 않는다, `--dry-run`은 경고만 싣는다).
  **결정 150 BA (나)**: `ba` 단독(`paper_ba_std`)은 기본 실행에 없고(고르면 거부), BlockAck 길이는 `ba+timeout`
  (`paper_ba_timeout_std`, BlockAck 60 + 표준 타임아웃)과 `timeout`을 맞대어 **표준 타임아웃 아래의 조건부 몫**으로 낸다.
- `rxdelay` 단독은 옛 규칙 아래에서 궤적을 바꾸지 않았다(0.1 s·1 s 짧은 실행, 세 셀 × M4·끔 지문 동일). 옛 타임아웃은
  `rx_phy_start_delay`(24)를 읽고 non-HT 필드를 읽지 않는다. 표준 타임아웃은 응답의 PHY-RXSTART(송신 끝 + SIFS + `rxdelay`)가
  타임아웃(SIFS + 슬롯 + 20) 안에 드는지를 보므로 `rxdelay`는 `timeout`과 엮인다(13 + 24 = 37 ≤ 42 — 어느 조합도 그 경계를 넘지
  않는다; 시험이 고정). 요약은 조건마다 지문이 출발점과 같은 행 수를 낸다.
- 짝 `eifsack+timeout`(기본 실행, 결정 150 쌍 (ㄱ)): 검토 중인 가설 — 표준 규칙에서 실패한 송신자는 타임아웃 끝 + AIFS로 재경쟁하고 곁의 STA는
  EIFS(SIFS + `eifs_ack_tx_time` + AIFS)를 쓰니, EIFS 길이와 타임아웃 규칙이 함께 작용한다 — 를 위해 둘 다 바꾼 조건을 하나 둔다.

조건과 자료 출처
----------------
| 조건 | 바꾼 값(`fields_std`) | 출처 |
|---|---|---|
| `paper_nojoin` (출발점 = 4-1j 칸 D = 4-1k base) | 없음 | M4 = 4-1j 기록, 끔 = 옛 4-1 기록 **재사용**(4-1k와 같다) |
| `paper_rxdelay_std` · `paper_eifsack_std` · `paper_timeout_std` | 하나씩 | **새로** M4 + 끔 각 140회 |
| `paper_ba_timeout_std` | `ba+timeout` | **새로** 140회(BA 조건부 몫용, 결정 150) |
| `paper_eifsack_timeout_std` | `eifsack+timeout` | **새로** 140회(짝, 결정 150) |
| `paper_ba_std` (기본 실행 밖) | `ba` | 퇴화 — `--conditions ba`로 골라도 거부한다 |
| `paper_allfields_std` (분할 확인) | 넷 모두 | 앵커만 seed 4 M4 + 끔 28회 — 4-1k `paper_resp_std` 행과 정확히 같아야 한다 |
| 도착점 `resp` = 4-1k `paper_resp_std` | 넷 모두(4-1k ②) | 4-1k 기록 **재사용** |

새 실행 = 5 조건 × {M4, 끔} × 혼합 14셀(4-1j와 같은 `ds_cts_join_decomp.cells()`) × seed 4–8 = 700회, 5 s, 80 MHz,
BSS 1, ideal PHY, 모든 조건 DS-CTS 합류 끔.

앵커 — 먼저 돈다. `--groups`로 기준 기록마다 그 인터프리터로
-----------------------------------------------------------
| 묶음(`--groups`) | 실행 | 대조 기준 | 기준 인터프리터 |
|---|---|---|---|
| `base_off` | 끔 `paper_nojoin` seed 4 × 14셀 | 옛 4-1 기록 끔 행 | CPython 3.14 |
| `base_m4` | M4 `paper_nojoin` seed 4 × 14셀 | 4-1j `paper_nojoin` 행(+ 되읽기 열 SIFS·PPDU·합류) | PyPy 3.12 |
| `partition` | M4·끔 `paper_allfields_std` seed 4 × 14셀 | 4-1k `paper_resp_std` 행(+ 되읽기 열 전부) | PyPy 3.12 |

= 56회. 4-1 열 45개 중 `wall_s`만 빼고 44열(지문 포함)을 정확히 비교한다. 보고 `reproduction.json`(`exact_match`,
`partition_exact_match`). 4-1k 기록은 `reproduction.json`의 `exact_match`·`partition_exact_match`가 참이고 manifest가 깨끗해야 하며,
그 앵커가 대조한 옛 4-1·새 4-1·4-1j 기준 파일 SHA-256이 이 러너에 준 기준 파일과 같아야 받는다(경로는 기계마다 달라 SHA만 본다).
`summarize`는 앵커가 정확히 같고 앵커 때 기준 파일 SHA가 지금과 같을 때만 돈다.

분석(`summarize`) — 4-1k와 같은 부호
-----------------------------------
조건 X마다 Δ_X(s) = 끔_X(s) − M4_X(s)(양수 = M4가 끔보다 낮다), 셀마다 seed 짝 평균·CI95(Student t, n = 5, t = 2.776, `mean_ci95`).
몫(seed 짝, 양수 = 표준으로 바꾸니 줄었다; 차이 Δ, 끔 수준, M4 수준 모두 같은 식):
  rxdelay·eifsack·timeout 몫 = base − 그 조건 (예: 차이 Δ_base − Δ_eifsack).
  **BA 몫(표준 타임아웃 아래 조건부, 결정 150)** = timeout − ba+timeout (차이 Δ_timeout − Δ_ba+timeout).
  전체 = base − resp(4-1k ② 몫과 같은 양).
  상호작용 잔차 = 전체 − (rxdelay + eifsack + timeout + BA|timeout).
산술: timeout 몫 + BA|timeout 몫 = (base − timeout) + (timeout − ba+timeout) = base − ba+timeout 이 그대로 이어지므로(망원 합),
잔차 = (ba+timeout − resp) − rxdelay 몫 − eifsack 몫 이다. 즉 잔차는 "BA·타임아웃을 표준으로 둔 뒤 rxdelay·eifsack을 더 바꾼 몫"이
"출발점에서 rxdelay·eifsack 하나씩의 몫"과 얼마나 다른지(rxdelay·eifsack과 {BA, 타임아웃}의 상호작용)다. BA와 타임아웃 사이의
상호작용은 BA 몫을 조건부로 정의하면서 BA 몫 안에 들어가 잔차에는 없다(옛 타임아웃 아래의 BA 몫은 퇴화라 정의되지 않는다).
짝 몫 = base − eifsack+timeout, 짝 상호작용 = 짝 몫 − (eifsack 몫 + timeout 몫) = Δ_base − Δ_짝 − (eff_eifsack + eff_timeout).
항등식은 seed마다 수치로 확인.
14셀 집계(0 밖 셀 수, 셀 평균의 단순 평균·최소·최대), 기작 참고(M4 `pedca_txops`·`ds_transmitted`·`collision_rate`, 끔
`collision_rate`), 조건마다 지문이 출발점과 같은 행 수. `--fields`로 네 값 중 일부만 몫에 넣을 수 있다(빠진 값의 몫은 잔차에 든다 —
summary.md 머리에 적는다; 기본은 넷 모두. `ba`를 넣으면 `timeout`·`ba+timeout` 기록이 필요하다). 다중 비교 보정 없음. 판정 문장 없음.

안전장치·계보는 4-1k와 같다(`timing_bundle_decomp`의 `Invocation`·`_run_tasks_into`·`execute`를 그대로 쓴다). 명령은
experiments/README.md "응답·타임아웃 묶음 분해 (4-1l)".
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import json
import math
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import default_inefficiency as di  # noqa: E402
from experiments import ds_cts_join_decomp as j  # noqa: E402
from experiments import oracle_grid as og  # noqa: E402
from experiments import timing_bundle_decomp as k  # noqa: E402
from pedca_sim.config import TimingConfig, paper_timing  # noqa: E402
from pedca_sim.harness.report import mean_ci95  # noqa: E402

ROOT = k.ROOT
EXPERIMENT = 'resp_bundle_decomp'
DECISION = 'DECISIONS.md 결정 149·150 (2026-11-24) — 4-1l(결정 139 재개)'
DEFAULT_OLD_REF = k.DEFAULT_OLD_REF      # 옛 4-1(13 µs + 합류, 2026-11-20, CPython 3.14)
DEFAULT_NEW_REF = k.DEFAULT_NEW_REF      # 새 4-1(표준 + 합류 없음, 2026-11-23, PyPy 3.12) — 4-1k 앵커 계보 대조에만
DEFAULT_JOIN_REF = k.DEFAULT_JOIN_REF    # 4-1j 출력(paper_nojoin = 출발점 M4)
#: 4-1k 출력(결정 137) — `paper_resp_std/runs.csv`가 도착점. git 밖, 읽기만.
DEFAULT_BUNDLE_REF = ROOT / 'experiments/results/std16/4-1k_timing_bundle_decomp_20261124'
BASE_CONDITION = k.BASE_CONDITION_4_1J   # 'paper_nojoin'
ENDPOINT_CONDITION_4_1K = 'paper_resp_std'
ENDPOINT_BUNDLE = 'resp'                 # 4-1k ② 묶음 이름

CANDIDATE = k.CANDIDATE
OFF = k.OFF
SEEDS = k.SEEDS
ANCHOR_SEED = k.ANCHOR_SEED
METRICS = k.METRICS
Task = k.Task

# ======================================================================
# 네 값과 조건
# ======================================================================
#: 짧은 이름 → `TimingConfig` 필드. 순서는 4-1k ② 묶음과 같다.
FIELDS = {
    'rxdelay': 'non_ht_rx_phy_start_delay',
    'eifsack': 'eifs_ack_tx_time',
    'ba': 'block_ack_tx_time',
    'timeout': 'legacy_response_timeout',
}
FIELD_ORDER = tuple(FIELDS)


def _check_fields():
    """네 값이 4-1k ② 묶음과 정확히 같은지(필드·순서·설정 부분) — 다르면 import 때 멈춘다."""
    _symbol, part, fields = k.BUNDLES[ENDPOINT_BUNDLE]
    if part != 'timing' or tuple(FIELDS.values()) != tuple(fields):
        raise RuntimeError(f'4-1l의 네 값 {tuple(FIELDS.values())}이 4-1k ② 묶음 {fields}와 다르다')


_check_fields()

#: 조건 이름 → 표준 값으로 바꾼 값(짧은 이름). 출발점은 4-1k `paper_nojoin`과 같은 설정이다.
CONDITIONS = {
    BASE_CONDITION: (),
    'paper_rxdelay_std': ('rxdelay',),
    'paper_eifsack_std': ('eifsack',),
    'paper_ba_std': ('ba',),
    'paper_timeout_std': ('timeout',),
    'paper_ba_timeout_std': ('ba', 'timeout'),
    'paper_eifsack_timeout_std': ('eifsack', 'timeout'),
    'paper_allfields_std': FIELD_ORDER,
}
#: 기본 본 실행(결정 150): 값 하나씩 셋 + BA 조건부 몫용 `ba+timeout` + 짝 `eifsack+timeout`.
NEW_CONDITIONS = ('paper_rxdelay_std', 'paper_eifsack_std', 'paper_timeout_std', 'paper_ba_timeout_std',
                  'paper_eifsack_timeout_std')
#: 기본 실행 밖. `ba` 단독은 퇴화 조건이라 `--conditions`로 골라도 `run`이 거부한다(이유를 보이려고 이름만 남긴다).
OPTIONAL_CONDITIONS = ('paper_ba_std',)
RUN_CONDITIONS = (*NEW_CONDITIONS, *OPTIONAL_CONDITIONS)
PAIR_CONDITION = 'paper_eifsack_timeout_std'
PAIR_FIELDS = CONDITIONS[PAIR_CONDITION]
PARTITION_CONDITION = 'paper_allfields_std'
#: 분석 표의 짧은 이름 → 조건. `resp`는 4-1k 기록(조건 `paper_resp_std`).
KEYS = {'base': BASE_CONDITION, 'rxdelay': 'paper_rxdelay_std', 'eifsack': 'paper_eifsack_std',
        'timeout': 'paper_timeout_std', 'batimeout': 'paper_ba_timeout_std', 'pair': PAIR_CONDITION,
        'resp': ENDPOINT_CONDITION_4_1K}
#: 값 → (몫의 출발 조건, 몫의 도착 조건). 몫 = 출발 − 도착. BA만 표준 타임아웃 위에서 잰다(결정 150 BA (나)).
FIELD_EFFECT = {'rxdelay': ('base', 'rxdelay'), 'eifsack': ('base', 'eifsack'), 'timeout': ('base', 'timeout'),
                'ba': ('timeout', 'batimeout')}


def fields_label(condition):
    """조건 → `fields_std` 칸 값(예: 'eifsack', 'eifsack+timeout', '없음')."""
    return '+'.join(CONDITIONS[condition]) or '없음'


#: `--conditions`가 받는 별칭(짧은 이름·`fields_std` 칸 값) → 조건.
ALIASES = {fields_label(c): c for c in RUN_CONDITIONS}


def expected_timing(condition):
    std = TimingConfig()
    return dataclasses.replace(paper_timing(), **{FIELDS[f]: getattr(std, FIELDS[f]) for f in CONDITIONS[condition]})


def expected_phy(_condition=None):
    """PHY는 모든 조건에서 출발점(옛 PPDU 모델)과 같다 — ③ 묶음은 바꾸지 않는다."""
    return k.expected_phy(BASE_CONDITION)


def degenerate_reason(timing):
    """설정이 응답 교환을 구조적으로 실패시키면 그 이유(문자열), 아니면 None.

    옛 응답 타임아웃(`legacy_response_timeout`): 데이터 뒤 AckTimeout 끝 = 송신 끝 + SIFS + `rx_phy_start_delay` + `ack_tx_time`
    (BlockAck이어도 `ack_tx_time` — `sta.py` `_service_txop`). 응답 끝 = 송신 끝 + SIFS + 응답 길이. 그래서 응답 길이가
    `rx_phy_start_delay + ack_tx_time`보다 길면 응답이 끝나기 전에 실패가 선언된다(옛 규칙은 응답 끝 + 지연을 **넘긴** 틱에 실패).
    CTS는 타임아웃 식이 `cts_time`을 쓰므로 해당 없음. 표준 규칙(False): 응답 PHY-RXSTART(송신 끝 + SIFS + non-HT 수신 시작
    지연)가 타임아웃(SIFS + 슬롯 + `response_rx_phy_start_delay`) 뒤면 기다리지 않고 실패한다.
    """
    if timing.legacy_response_timeout:
        limit = timing.rx_phy_start_delay + timing.ack_tx_time
        for name in ('ack_tx_time', 'block_ack_tx_time'):
            if getattr(timing, name) > limit:
                return (f'옛 응답 타임아웃 규칙에서 {name} {getattr(timing, name)} µs > rx_phy_start_delay '
                        f'{timing.rx_phy_start_delay} + ack_tx_time {timing.ack_tx_time} = {limit} µs — 응답이 끝나기 전에 '
                        '타임아웃(모든 BlockAck 교환 실패, VO 전달 0; sta.py `_service_txop`의 AckTimeout은 BA여도 ack_tx_time을 쓴다)')
        return None
    rx_start = timing.sifs_time + timing.non_ht_rx_phy_start_delay
    if rx_start > timing.response_timeout():
        return (f'표준 응답 타임아웃 {timing.response_timeout()} µs 안에 응답 PHY-RXSTART({rx_start} µs)가 오지 않는다')
    return None


def apply_condition(cfg, condition):
    """`oracle_grid.build_config`가 만든 설정에 조건을 제자리에서 건다(같은 객체 반환).

    4-1k `apply_condition(cfg, 'paper_nojoin')`(= `apply_paper_timing` 뒤 최상위·모든 BSS 합류 끔) → 고른 값의 필드만 표준 기본값.
    """
    if condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {condition!r}')
    k.apply_condition(cfg, BASE_CONDITION)
    std = TimingConfig()
    cfg.timing = dataclasses.replace(cfg.timing, **{FIELDS[f]: getattr(std, FIELDS[f]) for f in CONDITIONS[condition]})
    return cfg


CONDITION_COLUMNS = ('condition', 'fields_std', *k.CONDITION_COLUMNS[2:])
RUN_COLUMNS = (*di.RUN_COLUMNS, *CONDITION_COLUMNS)
REPRODUCTION_COLUMNS = k.REPRODUCTION_COLUMNS   # 4-1 열 45개 − wall_s
#: 되읽기 열(합류·cfg_*) — 4-1k 행과 이름이 같다. 분할 확인에서 4-1k 행과 함께 맞댄다.
READBACK_COLUMNS = k.CONDITION_COLUMNS[2:]
DATA_RX_PHY_START_DELAY_US = k.DATA_RX_PHY_START_DELAY_US


def expected_columns(condition):
    """조건 → 되읽기로 나와야 하는 조건 열 값(데이터 PPDU 수신 시작 지연은 시뮬레이터에서 읽는다 — 제외)."""
    t, phy = expected_timing(condition), expected_phy(condition)
    return dict(condition=condition, fields_std=fields_label(condition), ds_cts_join=False, cfg_sifs_us=t.sifs_time,
                cfg_pifs_us=t.pifs_time, cfg_non_ht_rx_phy_start_delay_us=t.non_ht_rx_phy_start_delay,
                cfg_eifs_ack_tx_us=t.eifs_ack_tx_time, cfg_block_ack_tx_us=t.block_ack_tx_time,
                cfg_legacy_response_timeout=t.legacy_response_timeout, cfg_ppdu_model=phy.ppdu_model,
                cfg_join_all=False)


def read_condition(sim, condition):
    """만든 시뮬레이터에서 조건을 되읽는다 → 조건 열(4-1k `read_back`과 같은 검사). 다르면 RuntimeError."""
    if condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {condition!r}')
    back = k.read_back(sim, condition, expected_timing(condition), expected_phy(condition))
    return dict(condition=condition, fields_std=fields_label(condition), **back)


# ======================================================================
# 실행 하나
# ======================================================================
def build_config(task):
    """4-1과 같은 기반 설정(`oracle_grid.build_config` + 기본값 M4) → 이 러너의 조건 훅(끔도 같은 기반)."""
    cfg = og.build_config(og.DEFAULT_COMBO, task.num_sta, task.seed, episode_us=di.EPISODE_US,
                          vo_msdu_bytes=task.vo_msdu_bytes, bandwidth_mhz=di.BANDWIDTH_MHZ, num_vo=task.num_vo)
    return apply_condition(cfg, task.condition)


def run_task(task):
    """실행 하나 → 행(`RUN_COLUMNS` 순서). 4-1j 실행 함수에 이 러너의 훅·되읽기를 넘긴다. 퇴화 조건은 돌리지 않는다."""
    if task.condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {task.condition!r}')
    reason = degenerate_reason(expected_timing(task.condition))
    if reason:
        raise ValueError(f'{task.condition}: 퇴화 조건 — {reason}')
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


def execute(tasks, workers, on_row):
    """4-1k `execute`에 이 모듈의 `run_task`를 넘긴다(부를 때 찾는다 — 시험의 monkeypatch가 닿는다)."""
    return k.execute(tasks, workers, on_row, run=run_task)


# ======================================================================
# runs.csv
# ======================================================================
row_key = k.row_key
key_text = k.key_text
cells = k.cells
cell_ids = k.cell_ids
cell_id_of = k.cell_id_of
_BOOL_COLUMNS = k._BOOL_COLUMNS
_INT_COLUMNS = k._INT_COLUMNS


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
# 계보(manifest) — 4-1k `Invocation`을 이 실험 이름·소스로
# ======================================================================
SOURCE_EXPERIMENTS = (*k.SOURCE_EXPERIMENTS, 'resp_bundle_decomp.py')
MANIFEST = k.MANIFEST


def source_paths():
    paths = sorted((ROOT / 'pedca_sim').rglob('*.py'))
    return paths + [ROOT / 'experiments' / name for name in SOURCE_EXPERIMENTS]


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): di.sha256(p) for p in source_paths()}


def dirty_sources():
    return j.git('status', '--porcelain', '--', 'pedca_sim', *(f'experiments/{n}' for n in SOURCE_EXPERIMENTS)).strip()


class Invocation(k.Invocation):
    """4-1k `Invocation` — 실험 이름·결정·소스 검사만 이 모듈 것."""

    experiment = EXPERIMENT
    decision = DECISION

    def _dirty_sources(self):
        return dirty_sources()

    def _source_hashes(self):
        return source_hashes()


#: 4-1k 출력에서 읽는 파일(도착점 행·앵커 보고·계보).
BUNDLE_FILES = (f'{ENDPOINT_CONDITION_4_1K}/runs.csv', 'reproduction.json', MANIFEST)
JOIN_FILES = (f'{BASE_CONDITION}/runs.csv', 'reproduction.json', MANIFEST)


def make_refs(old_ref, new_ref, join_ref, bundle_ref):
    return dict(old=Path(old_ref), new=Path(new_ref), join=Path(join_ref), bundle=Path(bundle_ref))


def reference_files(refs, ids=None):
    """기준 파일 → SHA-256. old·new = 셀마다 runs.csv, join = 4-1j 세 파일, bundle = 4-1k 세 파일."""
    out = k.reference_files({n: refs[n] for n in ('old', 'new', 'join') if n in refs}, ids)
    if 'bundle' in refs:
        root = Path(refs['bundle'])
        out['bundle'] = dict(path=str(root.resolve()), sha256={rel: di.sha256(root / rel) for rel in BUNDLE_FILES})
    return out


def check_references_exist(refs, ids):
    for name in ('old', 'new'):
        for cid in ids:
            if not (Path(refs[name]) / cid / 'runs.csv').is_file():
                raise ValueError(f'기준 기록({name})이 없다: {Path(refs[name]) / cid / "runs.csv"}')
    for name, files in (('join', JOIN_FILES), ('bundle', BUNDLE_FILES)):
        for rel in files:
            if not (Path(refs[name]) / rel).is_file():
                raise ValueError(f'기준 기록({name})이 없다: {Path(refs[name]) / rel}')


def check_out_dir(out, refs):
    return j.check_out_dir(out, list(refs.values()))


def _existing(path, resume):
    if not path.exists():
        return []
    if not resume:
        raise ValueError(f'{path}가 이미 있다 — 이어 돌리려면 --resume')
    return load_rows(path)


def _check_manifest_for_resume(out, paths):
    if any(p.exists() for p in paths) and not (Path(out) / MANIFEST).exists():
        raise ValueError(f'{out}/{MANIFEST} 없이 runs.csv가 있다 — 계보 모르는 행을 잇지 않는다')


def writers(out):
    return j.writers(out)


def _run_tasks_into(path_of, tasks, workers, invocation):
    return k._run_tasks_into(path_of, tasks, workers, invocation, execute_fn=execute, append=append_row)


# ======================================================================
# 재사용 기록 — 4-1j 출발점 M4(4-1k와 같은 검사), 4-1k 도착점
# ======================================================================
load_join_base = k.load_join_base
_index = k._index


def load_bundle_endpoint(bundle_ref):
    """4-1k `paper_resp_std/runs.csv` → {'m4': {(셀, seed): 행}, 'off': {...}}.

    4-1k `reproduction.json`의 `exact_match`·`partition_exact_match`가 참이고 manifest가 깨끗해야(4-1k `_manifest_lineage`) 받는다.
    행은 4-1k `load_rows`(4-1k 조건 열 검사)를 거치고, 모두 조건 `paper_resp_std`·묶음 '②'여야 한다."""
    root = Path(bundle_ref)
    rep = json.loads((root / 'reproduction.json').read_text(encoding='utf-8'))
    if rep.get('exact_match') is not True or rep.get('partition_exact_match') is not True:
        raise ValueError(f'{root}: 4-1k 앵커가 exact_match가 아니다 — 도착점을 재사용하지 않는다')
    k._manifest_lineage(root, allow_dirty=False)
    rows = k.load_rows(root / ENDPOINT_CONDITION_4_1K / 'runs.csv')
    want_label = k.bundles_label(ENDPOINT_CONDITION_4_1K)
    for r in rows:
        if r['condition'] != ENDPOINT_CONDITION_4_1K or r['bundles_std'] != want_label:
            raise ValueError(f'{root}: 도착점이 아닌 행 {row_key(r)}')
    return dict(m4=_index([r for r in rows if r['combo'] == CANDIDATE], '4-1k paper_resp_std M4'),
                off=_index([r for r in rows if r['combo'] == OFF], '4-1k paper_resp_std 끔'))


def check_bundle_lineage(refs):
    """4-1k 앵커가 대조한 기준 파일 SHA(옛·새 4-1 셀별 runs.csv, 4-1j 세 파일) = 이 러너에 준 기준 파일 SHA인지.

    출발점(4-1j D·옛 4-1 끔)과 도착점(4-1k)이 같은 기록에 기대는지 확인한다. 경로는 기계마다 달라 SHA만 본다."""
    rep = json.loads((Path(refs['bundle']) / 'reproduction.json').read_text(encoding='utf-8'))
    theirs = rep.get('references') or {}
    mine = k.reference_files({n: refs[n] for n in ('old', 'new', 'join')})
    for name, field in (('old', 'runs_csv_sha256'), ('new', 'runs_csv_sha256'), ('join', 'sha256')):
        if (theirs.get(name) or {}).get(field) != mine[name][field]:
            raise ValueError(f'4-1k 앵커가 대조한 {name} 기준 파일 SHA와 이 러너에 준 {name} 기준 파일 SHA가 다르다')


# ======================================================================
# anchor — 재사용 기록 재현 + 분할 확인
# ======================================================================
#: 앵커 묶음 → (실행 집합 [(후보, 조건)], 기준 이름). 'old' = 옛 4-1, 'join' = 4-1j D, 'bundle' = 4-1k `paper_resp_std`.
ANCHOR_GROUPS = {
    'base_off': (((OFF, BASE_CONDITION),), 'old'),
    'base_m4': (((CANDIDATE, BASE_CONDITION),), 'join'),
    'partition': (((CANDIDATE, PARTITION_CONDITION), (OFF, PARTITION_CONDITION)), 'bundle'),
}
JOIN_EXTRA_COLUMNS = k.JOIN_EXTRA_COLUMNS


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
    """앵커 행 → (묶음, 기준 이름, 기준 행, 기준 인터프리터, 더 맞댈 열 [(기준 열, 이 러너 열)])."""
    group = anchor_group_of(row['combo'], row['condition'])
    which = ANCHOR_GROUPS[group][1]
    cell = j.cell_by_id(cell_id_of(row))
    if which == 'join':
        if 'join' not in cache:
            cache['join'] = (load_join_base(refs['join']), j.writers(refs['join']))
        keyed, written = cache['join']
        ref = keyed.get((cell['cell_id'], row['seed']))
        impl = (written.get(key_text((cell['cell_id'], CANDIDATE, BASE_CONDITION, row['seed']))) or {}).get(
            'implementation')
        return group, which, ref, impl, JOIN_EXTRA_COLUMNS
    if which == 'bundle':
        if 'bundle' not in cache:
            cache['bundle'] = (load_bundle_endpoint(refs['bundle']), j.writers(refs['bundle']))
        data, written = cache['bundle']
        ref = data['m4' if row['combo'] == CANDIDATE else 'off'].get((cell['cell_id'], row['seed']))
        impl = (written.get(key_text((cell['cell_id'], row['combo'], ENDPOINT_CONDITION_4_1K, row['seed']))) or {}).get(
            'implementation')
        return group, which, ref, impl, tuple((c, c) for c in READBACK_COLUMNS)
    if (which, cell['cell_id']) not in cache:
        cache[(which, cell['cell_id'])] = j.reference_rows(refs[which], cell)
    ref = cache[(which, cell['cell_id'])].get((row['combo'], row['seed']))
    return group, which, ref, k.implementation_of(j.reference_python(refs[which])), ()


def compare_anchor(rows, refs, written_by=None):
    """앵커 행마다 기준 행과 `REPRODUCTION_COLUMNS`(+ 기준에 따라 되읽기 열)를 정확히 비교한다. 판정은 정확 일치뿐."""
    written_by = written_by or {}
    out, cache = [], {}
    order = {name: i for i, name in enumerate(ANCHOR_GROUPS)}
    for row in sorted(rows, key=lambda r: (order[anchor_group_of(r['combo'], r['condition'])],
                                           cell_ids().index(cell_id_of(r)), r['combo'])):
        group, which, ref, ref_impl, extra = _reference_row(row, refs, cache)
        if ref is None:
            raise ValueError(f'기준 {which}에 {cell_id_of(row)} {row["combo"]} seed {row["seed"]} 행이 없다')
        diffs = [dict(column=c, new=row[c], reference=ref[c]) for c in REPRODUCTION_COLUMNS if not di._same(row[c], ref[c])]
        diffs += [dict(column=mine, new=row[mine], reference=ref[theirs]) for theirs, mine in extra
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
    shown = [{**r, 'mismatches': [{key: (repr(v) if isinstance(v, float) and not math.isfinite(v) else v)
                                   for key, v in m.items()} for m in r['mismatches']]} for r in compared]
    return dict(experiment=EXPERIMENT, decision=DECISION, seed=ANCHOR_SEED,
        columns=list(REPRODUCTION_COLUMNS), excluded_columns=dict(di.REPRODUCTION_EXCLUDED),
        join_extra_columns=[m for _t, m in JOIN_EXTRA_COLUMNS], bundle_extra_columns=list(READBACK_COLUMNS),
        references=reference_files(refs, ids), reference_python={n: j.reference_python(v) for n, v in refs.items()},
        cells=ids, groups=groups, expected_rows=expected, compared_rows=len(compared),
        matched_rows=len(compared) - len(mismatched), mismatched_rows=len(mismatched), complete=complete,
        fingerprint_mismatched_rows=sum(not r['fingerprint_match'] for r in compared),
        interpreter_mismatched_rows=sum(r['interpreter_match'] is False for r in compared),
        all_compared_match=bool(compared) and not mismatched,
        partition_exact_match=groups['partition']['exact_match'],
        exact_match=complete and not mismatched, rows=shown)


def _validate_references(refs, ids):
    """실행·요약 전에 재사용 기록 네 곳을 확인한다(있음, 4-1j·4-1k 계보, 4-1k가 같은 기준 위에 섰는지)."""
    check_references_exist(refs, ids)
    load_join_base(refs['join'])
    load_bundle_endpoint(refs['bundle'])
    check_bundle_lineage(refs)


def run_anchor(out, *, workers=1, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF,
               bundle_ref=DEFAULT_BUNDLE_REF, cells_arg=None, groups=None, resume=False, dry_run=False,
               allow_dirty=False):
    refs = make_refs(old_ref, new_ref, join_ref, bundle_ref)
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
    _validate_references(refs, ids)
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
    # 보고는 이 파일에 쌓인 앵커 행 전부로 낸다(다른 인터프리터로 돈 앞 호출의 묶음 포함) — 56행이 다 있어야 exact_match.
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
# run — 다섯 조건(값 하나씩 셋 + ba+timeout + 짝) × {M4, 끔}
# ======================================================================
def normalize_conditions(value=None):
    """`--conditions` → 조건 목록(`RUN_CONDITIONS` 순서). 조건 이름이나 별칭(`rxdelay`, `eifsack+timeout` …)을 받는다."""
    if value is None:
        return list(NEW_CONDITIONS)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    mapped = [ALIASES.get(c, c) for c in requested]
    unknown = [c for c, m in zip(requested, mapped) if m not in CONDITIONS]
    if unknown:
        raise ValueError(f'모르는 조건: {unknown} (실행 조건 {list(RUN_CONDITIONS)}, 별칭 {list(ALIASES)})')
    other = [c for c in mapped if c not in RUN_CONDITIONS]
    if other:
        raise ValueError(f'{other}는 재사용 칸이거나 앵커 전용이다 — run은 {list(RUN_CONDITIONS)}만 돌린다')
    if not mapped or len(mapped) != len(set(mapped)):
        raise ValueError('--conditions: 빈 값 또는 중복')
    return [c for c in RUN_CONDITIONS if c in set(mapped)]


def main_tasks(conditions, ids, seeds):
    return [Task(combo, condition, cell['num_sta'], cell['num_vo'], seed, cell['vo_msdu_bytes'])
            for condition in conditions for cell in cells() if cell['cell_id'] in ids
            for combo in (CANDIDATE, OFF) for seed in seeds]


def degenerate_conditions(conditions):
    """조건 → 퇴화 이유(퇴화한 것만)."""
    return {c: r for c in conditions if (r := degenerate_reason(expected_timing(c)))}


def run_main(out, *, workers=1, conditions=None, cells_arg=None, seeds_arg=None, resume=False, dry_run=False,
             allow_dirty=False, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF,
             bundle_ref=DEFAULT_BUNDLE_REF):
    refs = make_refs(old_ref, new_ref, join_ref, bundle_ref)
    out = check_out_dir(out, refs)
    conditions = normalize_conditions(conditions)
    ids = j.normalize_cells(cells_arg)
    seeds = j.normalize_seeds(seeds_arg)
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    tasks = main_tasks(conditions, ids, seeds)
    degenerate = degenerate_conditions(conditions)
    if dry_run:
        print(json.dumps(dict(action='run', task_count=len(tasks), conditions=conditions,
                              fields_std={c: fields_label(c) for c in conditions},
                              task_count_by_condition={c: len(main_tasks([c], ids, seeds)) for c in conditions},
                              cells=ids, seeds=seeds, combos=[CANDIDATE, OFF], workers=workers,
                              degenerate_conditions=degenerate, wall_estimate=j.estimate(tasks, workers)),
                         ensure_ascii=False, indent=2))
        return None
    if degenerate:
        raise ValueError('퇴화 조건은 돌리지 않는다(결정 150 — README 4-1l): '
                         + '; '.join(f'{c}: {r}' for c, r in degenerate.items())
                         + ' — 나머지만 돌리려면 --conditions로 고를 것')
    paths = {c: out / c / 'runs.csv' for c in conditions}
    _check_manifest_for_resume(out, [out / c / 'runs.csv' for c in RUN_CONDITIONS])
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
    available = {n: v for n, v in refs.items()
                 if (n == 'join' and all((v / rel).is_file() for rel in JOIN_FILES))
                 or (n == 'bundle' and all((v / rel).is_file() for rel in BUNDLE_FILES))
                 or (n in ('old', 'new') and all((v / cid / 'runs.csv').is_file() for cid in ids))}
    invocation = Invocation(out, 'run', workers=workers, allow_dirty=allow_dirty, details=dict(
        conditions=conditions, cells=ids, seeds=seeds, resume=resume, task_count=len(tasks),
        skipped_existing=len(tasks) - len(todo),
        references={**{n: None for n in refs}, **reference_files(available, ids)}))
    print(f'{di.now()} run {conditions}: {len(todo)}회 실행(이미 있음 {len(tasks) - len(todo)})', flush=True)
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
# summarize — 네 값 분해 표
# ======================================================================
QUANTITIES = k.QUANTITIES
QUANTITY_LABEL = k.QUANTITY_LABEL
MECHANISM_KPIS = k.MECHANISM_KPIS
IDENTITY_TOL_US = k.IDENTITY_TOL_US
LABELS = {'base': 'base(옛, 합류 없음)', 'rxdelay': 'rxdelay', 'eifsack': 'eifsack', 'timeout': 'timeout',
          'batimeout': 'ba+timeout', 'pair': 'eifsack+timeout', 'resp': '② 넷 모두(4-1k)'}
FIELD_TEXT = {'rxdelay': '`non_ht_rx_phy_start_delay` 24 → 20 µs', 'eifsack': '`eifs_ack_tx_time` 32 → 44 µs',
              'ba': '`block_ack_tx_time` 32 → 60 µs', 'timeout': '`legacy_response_timeout` True → False'}


def normalize_fields(value=None):
    """`summarize --fields` → 몫에 넣을 값(`FIELD_ORDER` 순서). 기본 넷 모두."""
    if value is None:
        return list(FIELD_ORDER)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    if not requested or len(requested) != len(set(requested)) or not set(requested) <= set(FIELD_ORDER):
        raise ValueError(f'--fields는 {list(FIELD_ORDER)}의 중복 없는 부분집합이어야 한다: {value!r}')
    return [f for f in FIELD_ORDER if f in set(requested)]


def effect_names(fields, pair):
    """효과 이름 → 설명(순서대로). `<수준>_eff_<이름>` 열로 낸다."""
    out = []
    for f in fields:
        if f == 'ba':
            out.append(('ba', 'BA 몫(표준 타임아웃 아래 조건부) = timeout − ba+timeout'))
        else:
            out.append((f, f'{f} 몫 = base − {f}'))
    out += [('total', '전체 = base − ② 넷 모두(4-1k)'),
            ('resid', '상호작용 잔차 = 전체 − (' + ' + '.join('BA|timeout' if f == 'ba' else f for f in fields) + ')')]
    if pair:
        out.append(('pair', '짝 몫 = base − eifsack+timeout'))
        if set(PAIR_FIELDS) <= set(fields):
            out.append(('pairint', '짝 상호작용 = 짝 몫 − (eifsack 몫 + timeout 몫)'))
    return out


def effects_per_seed(levels, fields):
    """수준 → 효과 → seed별 값. 몫_f = 출발 − 도착(`FIELD_EFFECT` — BA만 timeout − ba+timeout), 전체 = base − resp,
    잔차 = 전체 − Σ 몫, 짝 몫 = base − 짝, 짝 상호작용 = 짝 몫 − (eifsack + timeout). 부호는 4-1k와 같다."""
    n = len(SEEDS)
    out = {}
    for q in QUANTITIES:
        base = levels['base'][q]
        e = {}
        for f in fields:
            start, cond = FIELD_EFFECT[f]
            e[f] = [levels[start][q][i] - levels[cond][q][i] for i in range(n)]
        e['total'] = [base[i] - levels['resp'][q][i] for i in range(n)]
        e['resid'] = [e['total'][i] - sum(e[f][i] for f in fields) for i in range(n)]
        if 'pair' in levels:
            e['pair'] = [base[i] - levels['pair'][q][i] for i in range(n)]
            if set(PAIR_FIELDS) <= set(fields):
                e['pairint'] = [e['pair'][i] - sum(e[f][i] for f in PAIR_FIELDS) for i in range(n)]
        out[q] = e
    return out


def check_identities(levels, effects, fields):
    """4-1k 항등식(차이 = 끔 − M4, 몫의 차이 = 끔 몫 − M4 몫, 전체 = Σ 몫 + 잔차 = base − resp) + 몫마다 출발 − 도착
    (BA = timeout − ba+timeout) + 짝 상호작용 = Δ_base − Δ_짝 − (eifsack 몫 + timeout 몫)(수준마다)."""
    k.check_identities(levels, effects, parts=fields, endpoint='resp')
    close = lambda a, b: math.isclose(a, b, rel_tol=0.0, abs_tol=IDENTITY_TOL_US)  # noqa: E731
    for i in range(len(SEEDS)):
        for q in QUANTITIES:
            e = effects[q]
            for f in fields:
                start, cond = FIELD_EFFECT[f]
                if not close(e[f][i], levels[start][q][i] - levels[cond][q][i]):
                    raise AssertionError(f'항등식이 깨졌다: {q} {f} 몫 != {start} − {cond}')
            if 'pairint' in e:
                want = levels['base'][q][i] - levels['pair'][q][i] - sum(e[f][i] for f in PAIR_FIELDS)
                if not close(e['pairint'][i], want):
                    raise AssertionError(f'항등식이 깨졌다: {q} 짝 상호작용 != base − 짝 − (eifsack + timeout)')


def needed_keys(fields):
    """몫에 넣을 값 → 이 러너의 기록에서 읽을 조건 짧은 이름(`KEYS` 순서). 짝은 늘 읽는다(결정 150 쌍 (ㄱ))."""
    need = {key for f in fields for key in FIELD_EFFECT[f]} | {'pair'}
    return [key for key in KEYS if key in need and key not in ('base', 'resp')]


def load_inputs(out, refs, fields):
    """짧은 이름 → {'m4': {(셀, seed): 행}, 'off': {...}}.

    base M4 = 4-1j D, base 끔 = 옛 4-1 끔, resp = 4-1k `paper_resp_std`, 나머지(값 하나씩·ba+timeout·짝) = 이 러너의 runs.csv."""
    off_rows = [row for cell in cells() for (combo, _s), row in j.reference_rows(refs['old'], cell).items() if combo == OFF]
    data = {'base': dict(m4=load_join_base(refs['join']), off=_index(off_rows, 'base 끔(옛 4-1)')),
            'resp': load_bundle_endpoint(refs['bundle'])}
    for key in needed_keys(fields):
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


def level_keys(data):
    """분석에 쓰는 조건 짧은 이름(`KEYS` 순서, 있는 것만)."""
    return [key for key in KEYS if key in data]


def decompose_cell(data, cell, fields):
    """셀 하나 → 지표마다 분해 레코드(us 값은 ms로)."""
    cid = cell['cell_id']
    keys = level_keys(data)
    effects_list = effect_names(fields, 'pair' in data)
    mech = {}
    for key in keys:
        for kpi in MECHANISM_KPIS:
            mech[f'm4_{key}_{kpi}_mean'] = mean_ci95([data[key]['m4'][(cid, s)][kpi] for s in SEEDS])['mean']
        mech[f'off_{key}_collision_rate_mean'] = mean_ci95([data[key]['off'][(cid, s)]['collision_rate']
                                                            for s in SEEDS])['mean']
        if key != 'base':
            for side in ('m4', 'off'):   # 지문이 출발점과 같은 seed 수(같은 seed·후보끼리)
                mech[f'same_fp_{key}_{side}'] = sum(data[key][side][(cid, s)]['fingerprint']
                                                    == data['base'][side][(cid, s)]['fingerprint'] for s in SEEDS)
    records = []
    for metric in METRICS:
        levels = k.per_seed_levels(data, cid, metric, keys=keys)
        effects = effects_per_seed(levels, fields)
        check_identities(levels, effects, fields)
        if [name for name in effects['gap']] != [name for name, _l in effects_list]:
            raise AssertionError('효과 목록이 어긋났다')
        r = dict(cell_id=cid, num_sta=cell['num_sta'], num_vo=cell['num_vo'], vo_msdu_bytes=cell['vo_msdu_bytes'],
                 metric=metric, seed_n=len(SEEDS))
        for key in keys:
            r[f'off_{key}_mean_ms'] = mean_ci95(levels[key]['off'])['mean'] / 1000
            r[f'm4_{key}_mean_ms'] = mean_ci95(levels[key]['m4'])['mean'] / 1000
            r.update(k._stats_columns(f'delta_{key}', levels[key]['gap']))
        for q in QUANTITIES:
            for name, _label in effects_list:
                r.update(k._stats_columns(f'{q}_eff_{name}', effects[q][name]))
        r.update(mech)
        records.append(r)
    return records


def aggregate_prefixes(keys, fields, pair):
    return [f'delta_{key}' for key in keys] + [f'{q}_eff_{name}' for q in QUANTITIES
                                               for name, _l in effect_names(fields, pair)]


def summarize(out, *, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, join_ref=DEFAULT_JOIN_REF,
              bundle_ref=DEFAULT_BUNDLE_REF, fields=None, allow_dirty=False):
    refs = make_refs(old_ref, new_ref, join_ref, bundle_ref)
    out = check_out_dir(out, refs)
    fields = normalize_fields(fields)
    manifest = k._manifest_lineage(out, allow_dirty, experiment=EXPERIMENT)
    rep_path = out / 'reproduction.json'
    if not rep_path.is_file():
        raise ValueError(f'{rep_path}가 없다 — anchor를 먼저 돌릴 것')
    reproduction = json.loads(rep_path.read_text(encoding='utf-8'))
    if reproduction.get('exact_match') is not True or reproduction.get('partition_exact_match') is not True:
        raise ValueError('앵커(재사용 재현·분할 확인)가 exact_match가 아니다 — 요약하지 않는다')
    current = reference_files(refs)
    if reproduction.get('references') != current:
        raise ValueError('앵커 때 대조한 기준 기록(경로·SHA)과 지금 기준 기록이 다르다')
    check_bundle_lineage(refs)
    data = load_inputs(out, refs, fields)
    keys, pair = level_keys(data), 'pair' in data
    records = [r for cell in cells() for r in decompose_cell(data, cell, fields)]
    counts = k.aggregate(records, prefixes=aggregate_prefixes(keys, fields, pair))
    og.write_dict_csv(out / 'decomposition.csv', records)
    og.write_dict_csv(out / 'aggregate.csv', [dict(metric=m, value=p, **v) for (m, p), v in counts.items()])
    write_summary_md(out / 'summary.md', records, counts, reproduction, refs, manifest, keys, fields, pair)
    used = [KEYS[key] for key in keys if key not in ('base', 'resp')]
    di.write_json(out / 'summary_manifest.json', dict(experiment=EXPERIMENT, decision=DECISION, created_utc=di.now(),
        fields=fields, omitted_fields=[f for f in FIELD_ORDER if f not in fields], pair_included=pair,
        run_manifest_sha256=di.sha256(out / MANIFEST), reproduction_sha256=di.sha256(rep_path), references=current,
        runs_csv_sha256={c: di.sha256(out / c / 'runs.csv') for c in used},
        decomposition_sha256=di.sha256(out / 'decomposition.csv'), aggregate_sha256=di.sha256(out / 'aggregate.csv'),
        summary_sha256=di.sha256(out / 'summary.md'), records=len(records)))
    print(f"분해 {len(records)}행 → {out / 'decomposition.csv'}, {out / 'aggregate.csv'}, {out / 'summary.md'}")
    return records


def write_summary_md(path, records, counts, reproduction, refs, manifest, keys, fields, pair):
    ms = lambda v: f'{v:+.3f}'  # noqa: E731
    ci = lambda r, p: f"{ms(r[p + '_mean_ms'])} [{ms(r[p + '_ci95_low_ms'])}, {ms(r[p + '_ci95_high_ms'])}]"  # noqa: E731
    mark = lambda r, p: '>0' if r[p + '_ci_above0'] else ('<0' if r[p + '_ci_below0'] else '')  # noqa: E731
    cell_name = lambda r: f"{r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']}"  # noqa: E731
    effects_list = effect_names(fields, pair)
    omitted = [f for f in FIELD_ORDER if f not in fields]
    heads = sorted({i['git_head'] for i in manifest['invocations']})
    impls = sorted({f"{i['action']}: {i['implementation']}" for i in manifest['invocations']})
    groups = reproduction.get('groups', {})
    lines = [
        '# 4-1l 응답·타임아웃 묶음(②) 네 값 분해 — 표만, 해석은 저자', '',
        f'혼합 {len(cells())}셀(4-1 셀 중 전원 VO 4셀 제외) × {{기본 P-EDCA M4 `{CANDIDATE}`, 끔 `{OFF}`}} × seed 4–8, '
        '5 s, 80 MHz, BSS 1, ideal PHY. 모든 조건 DS-CTS 합류 끔, 옛 SIFS 13 µs·옛 PPDU 모델.',
        '값(옛 → 표준): ' + ' · '.join(f'{f} {FIELD_TEXT[f]}' for f in FIELD_ORDER) + '.',
        f'조건: base = 4-1j 칸 D(M4 `{refs["join"].resolve()}/paper_nojoin`, 끔 옛 4-1 `{refs["old"].resolve()}`), '
        'rxdelay·eifsack·timeout = base에서 그 값만 표준, ba+timeout = BlockAck 길이와 타임아웃 규칙을 함께 표준, '
        'eifsack+timeout = 두 값을 함께 표준(모두 이 실행, 결정 150), '
        + f'② 넷 모두 = 4-1k `paper_resp_std`(`{refs["bundle"].resolve()}`). '
        'BA 단독(옛 타임아웃 + BlockAck 60 µs)은 모든 BlockAck 교환이 실패하는 퇴화 조건이라 돌리지 않았다.',
        'Δ_X(s) = 끔_X(s) − M4_X(s), 단위 ms(양수 = M4가 끔보다 낮다). 평균 [CI95], Student t n = 5(t = 2.776). '
        '`>0`/`<0` = CI 전체가 0보다 위/아래. 다중 비교 보정 없음.',
        '몫(seed 짝, 양수 = 표준으로 바꾸니 값이 줄었다 — 4-1k와 같은 부호; 차이·끔 수준·M4 수준 모두 같은 식, 차이 몫 = 끔 몫 − M4 몫): '
        'rxdelay·eifsack·timeout 몫 = base − 그 조건(예: Δ_base − Δ_eifsack). '
        '**BA 몫은 표준 타임아웃 아래의 조건부 몫**(결정 150) = timeout − ba+timeout(Δ_timeout − Δ_ba+timeout) — '
        '옛 타임아웃 아래의 BA 몫이 아니다. 전체 = base − ② 넷 모두(= 4-1k의 ② 몫). '
        '상호작용 잔차 = 전체 − (rxdelay + eifsack + timeout + BA|timeout). timeout 몫 + BA|timeout 몫 = base − ba+timeout이므로 '
        '잔차 = (ba+timeout − ② 넷 모두) − rxdelay 몫 − eifsack 몫, 곧 rxdelay·eifsack과 {BA, 타임아웃}의 상호작용이다 '
        '(BA와 타임아웃 사이의 상호작용은 BA 조건부 몫 안에 든다)'
        + ('. 짝 상호작용 = 짝 몫 − (eifsack 몫 + timeout 몫) = Δ_base − Δ_eifsack+timeout − (eff_eifsack + eff_timeout)' if pair else '')
        + '. 항등식은 seed마다 수치로 확인했다.',
        ('몫에 넣은 값: ' + ', '.join(fields) + (f' — **빠진 값 {", ".join(omitted)}의 몫은 잔차에 들어 있다**' if omitted else '')
         + '.'),
        f"앵커(seed {reproduction['seed']}): {reproduction['matched_rows']}/{reproduction['expected_rows']}행 일치, "
        f"exact_match = {reproduction['exact_match']}; 묶음별 "
        + ', '.join(f"{g} {v['matched_rows']}/{v['expected_rows']}" for g, v in groups.items())
        + f". 분할 확인(네 값을 모두 바꾼 `{PARTITION_CONDITION}` = 4-1k `paper_resp_std` 행) = "
        f"{reproduction['partition_exact_match']}. 실행 커밋 {', '.join(heads)}; 인터프리터 {'; '.join(impls)}.", '',
        '## 14셀 집계', '',
        '"위 / 아래" = CI95가 0보다 전부 위 / 아래인 셀 수(14셀 중). 셀 평균 = 14셀 평균값의 단순 평균(가중 없음, CI 없음), [최소, 최대].', '']
    for metric in METRICS:
        lines += [f'### {metric}', '', '| 값 | 위 / 아래 | 셀 평균 ms [최소, 최대] |', '|---|---|---|']
        for key in keys:
            c = counts[(metric, f'delta_{key}')]
            lines.append(f"| Δ {LABELS[key]} | {c['above']} / {c['below']} | {ms(c['mean_of_cell_means_ms'])} "
                         f"[{ms(c['min_ms'])}, {ms(c['max_ms'])}] |")
        for q in QUANTITIES:
            for name, label in effects_list:
                c = counts[(metric, f'{q}_eff_{name}')]
                lines.append(f"| {QUANTITY_LABEL[q]} {label} | {c['above']} / {c['below']} | "
                             f"{ms(c['mean_of_cell_means_ms'])} [{ms(c['min_ms'])}, {ms(c['max_ms'])}] |")
        lines.append('')
    for metric in METRICS:
        rows = [r for r in records if r['metric'] == metric]
        lines += [f'## {metric} — 조건별 Δ = 끔 − M4 (ms)', '',
                  '| STA/VO/B | ' + ' | '.join(f'Δ {LABELS[key]}' for key in keys) + ' |', '|---|' + '---|' * len(keys)]
        for r in rows:
            lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{ci(r, f'delta_{key}')} {mark(r, f'delta_{key}')}".rstrip()
                                                          for key in keys) + ' |')
        lines += ['', f'## {metric} — 조건별 끔·M4 평균 (ms)', '',
                  '| STA/VO/B | ' + ' | '.join(f'끔 {key}' for key in keys) + ' | '
                  + ' | '.join(f'M4 {key}' for key in keys) + ' |', '|---|' + '---|' * (2 * len(keys))]
        for r in rows:
            lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{r[f'off_{key}_mean_ms']:.3f}" for key in keys) + ' | '
                         + ' | '.join(f"{r[f'm4_{key}_mean_ms']:.3f}" for key in keys) + ' |')
        for q in QUANTITIES:
            lines += ['', f'## {metric} — {QUANTITY_LABEL[q]}의 몫 (ms)', '',
                      '| STA/VO/B | ' + ' | '.join(label for _n, label in effects_list) + ' |',
                      '|---|' + '---|' * len(effects_list)]
            for r in rows:
                lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{ci(r, f'{q}_eff_{n}')} {mark(r, f'{q}_eff_{n}')}".rstrip()
                                                              for n, _l in effects_list) + ' |')
        lines.append('')
    first = [r for r in records if r['metric'] == METRICS[0]]
    lines += ['## 기작 참고 — 조건별 seed 4–8 평균', '',
              '| STA/VO/B | ' + ' | '.join(f'M4 {kpi} {key}' for kpi in MECHANISM_KPIS for key in keys)
              + ' | ' + ' | '.join(f'끔 collision_rate {key}' for key in keys) + ' |',
              '|---|' + '---|' * (len(MECHANISM_KPIS) * len(keys) + len(keys))]
    for r in first:
        vals = [f"{r[f'm4_{key}_{kpi}_mean']:.4f}" if kpi == 'collision_rate' else f"{r[f'm4_{key}_{kpi}_mean']:.1f}"
                for kpi in MECHANISM_KPIS for key in keys]
        vals += [f"{r[f'off_{key}_collision_rate_mean']:.4f}" for key in keys]
        lines.append(f'| {cell_name(r)} | ' + ' | '.join(vals) + ' |')
    others = [key for key in keys if key != 'base']
    lines += ['', '## 지문이 base와 같은 seed 수 (셀마다 5 중, M4 / 끔)', '',
              '같은 셀·같은 seed·같은 후보의 base 행과 `fingerprint`가 같은 행 수. 5 / 5면 그 조건이 그 셀의 궤적을 바꾸지 않았다는 뜻이다.', '',
              '| STA/VO/B | ' + ' | '.join(LABELS[key] for key in others) + ' |', '|---|' + '---|' * len(others)]
    for r in first:
        lines.append(f'| {cell_name(r)} | ' + ' | '.join(f"{r[f'same_fp_{key}_m4']} / {r[f'same_fp_{key}_off']}"
                                                      for key in others) + ' |')
    lines.append('| 합계(70 중) | ' + ' | '.join(f"{sum(r[f'same_fp_{key}_m4'] for r in first)} / "
                                               f"{sum(r[f'same_fp_{key}_off'] for r in first)}" for key in others) + ' |')
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


# ======================================================================
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('action', choices=('anchor', 'run', 'summarize'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--old-ref', type=Path, default=DEFAULT_OLD_REF, help='옛 4-1 기록 폴더(13 µs + 합류, CPython, 읽기만)')
    parser.add_argument('--new-ref', type=Path, default=DEFAULT_NEW_REF,
                        help='새 4-1 기록 폴더(표준 + 합류 없음, PyPy, 읽기만 — 4-1k 앵커 계보 대조에만 쓴다)')
    parser.add_argument('--join-ref', type=Path, default=DEFAULT_JOIN_REF, help='4-1j 출력 폴더(paper_nojoin = 출발점 M4, 읽기만)')
    parser.add_argument('--bundle-ref', type=Path, default=DEFAULT_BUNDLE_REF,
                        help='4-1k 출력 폴더(paper_resp_std = 도착점, 읽기만)')
    parser.add_argument('--groups', help=f'anchor: {",".join(ANCHOR_GROUPS)}의 부분집합(기본 전부)')
    parser.add_argument('--conditions', help=f'run: 쉼표 구분, 기본 {",".join(NEW_CONDITIONS)}; 퇴화로 거부되는 '
                                             f'{",".join(OPTIONAL_CONDITIONS)}; 별칭 {",".join(ALIASES)}')
    parser.add_argument('--fields', help=f'summarize: 몫에 넣을 값(기본 {",".join(FIELD_ORDER)}; 빠진 값의 몫은 잔차에 든다)')
    parser.add_argument('--cells', help='쉼표 구분 셀 ID(기본 혼합 14셀)')
    parser.add_argument('--seeds', help='run: 예 4-8 또는 4,5(기본 4-8)')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-dirty', action='store_true', help='시험 전용 — 깨끗하지 않은 소스로 실행(manifest에 남고 summarize가 거부)')
    args = parser.parse_args(argv)
    refs = dict(old_ref=args.old_ref, new_ref=args.new_ref, join_ref=args.join_ref, bundle_ref=args.bundle_ref)
    if args.action == 'anchor':
        report = run_anchor(args.out, workers=args.workers, cells_arg=args.cells, groups=args.groups, resume=args.resume,
                            dry_run=args.dry_run, allow_dirty=args.allow_dirty, **refs)
        # 0 = exact_match(56행 전부 일치), 2 = 비교한 행은 모두 일치하나 아직 56행이 아님, 1 = 불일치.
        if report is None or report['exact_match']:
            return 0
        return 2 if report['all_compared_match'] else 1
    if args.action == 'run':
        run_main(args.out, workers=args.workers, conditions=args.conditions, cells_arg=args.cells, seeds_arg=args.seeds,
                 resume=args.resume, dry_run=args.dry_run, allow_dirty=args.allow_dirty, **refs)
        return 0
    summarize(args.out, fields=args.fields, allow_dirty=args.allow_dirty, **refs)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
