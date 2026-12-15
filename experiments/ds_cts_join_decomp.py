"""결정 136 — 기본 P-EDCA의 끔 대비 이점 변화를 DS-CTS 합류 효과와 타이밍 효과로 나눈다(4-1j).

왜
--
4-1(결정 124 재측정, `default_inefficiency.py`)에서 기본 P-EDCA M4(`a2_cw7-7_ds0_p1_q2`, D2.0 Table 37-1)가 P-EDCA 끔
(`nopedca_be3`)보다 최악 VO STA p95 지연이 낮은 혼합 셀이 옛 코드(13 µs 타이밍 + DS-CTS 합류)에서 14셀 중 12셀, 새 코드(표준
타이밍 + 합류 없음)에서 2셀이었다. 새 코드는 두 가지를 한꺼번에 바꿨다 — 타이밍 값(SIFS 16 µs, UHR MU PPDU 등, 결정 126·130·132)과
DS-CTS 합류 가정 제거(결정 134: 남의 DS-CTS를 받은 P-EDCA STA는 합류하지 않고 NAV를 건다). 저자 결정 136이 이를 2 × 2
(타이밍 {표준, 옛} × 합류 {끔, 켬})로 나누라고 정했다. 판정 문장은 쓰지 않는다(해석은 저자).

네 칸과 자료 출처
-----------------
| 칸 | 조건 이름 | 타이밍 | 합류 | M4 행 출처 | 같은 타이밍의 끔 행 출처 |
|---|---|---|---|---|---|
| A | `paper_join` | 옛(`apply_paper_timing`) | 켬 | 옛 4-1 기록(13 µs, 2026-11-20, 2983105) **재사용** | 옛 4-1 기록 |
| B | `std_nojoin` | 표준(기본) | 끔 | 새 4-1 기록(`std16/4-1_…`) **재사용** | 새 4-1 기록 |
| C | `std_join` | 표준 | 켬(`legacy_ds_cts_join = True`) | **새로 70회** | 새 4-1 기록 |
| D | `paper_nojoin` | 옛 | 끔(`apply_paper_timing` 뒤 플래그를 False로) | **새로 70회** | 옛 4-1 기록 |

끔(P-EDCA 멤버 없음)에서는 합류 플래그가 읽히지 않으므로 끔 행은 타이밍에만 달려 있다. 이 러너가 끔을 돌릴 때(앵커만)는 그
타이밍의 기본 프리셋 조건(표준 = `std_nojoin`, 옛 = `paper_join`)으로 돌리고 행의 `ds_cts_join` 칸도 그 값을 적는다.

셀 = 4-1 셀(`default_inefficiency.cells()`) 중 혼합 14셀(VO 수 = STA 수인 전원 VO 4셀 4/4/160, 16/16/{160, 1600, 16000} 제외),
seed 4–8, 5 s, 80 MHz, BSS 1, ideal PHY — 4-1과 같은 실행 설정.

앵커(재현) 확인 — 먼저 돌린다
-----------------------------
재사용하는 두 기록이 지금 코드로 다시 나오는지 seed 4 × 14셀에서 본다: M4 `std_nojoin`(새 기록과), M4 `paper_join`(옛 기록과),
끔 표준(새 기록 끔 행과), 끔 옛(옛 기록 끔 행과) = 56회. 4-1 열 45개 중 `wall_s`만 빼고 44열을 정확히 비교한다(지문 포함).
보고 `reproduction.json`(행마다 일치·불일치·불일치 열·지문 일치·그 행을 쓴 인터프리터, 전체 `exact_match` = 56행 전부 일치).
`summarize`는 `exact_match`가 참이고 그때 대조한 기준 CSV의 SHA-256이 지금과 같을 때만 돈다.

인터프리터: 옛 기록은 CPython 3.14, 새 기록은 PyPy 3.12로 돌았다. CPython 3.12+의 `sum()`은 float를 보정 합산하고 PyPy는
그렇지 않아 float 합계로 만드는 칸(`jain_vo_mean_latency`, `metrics.jains_fairness`)이 끝자리에서 갈릴 수 있다(2026-11-24 실측:
8/4/160 seed 4 옛 + 합류 M4를 PyPy로 돌리면 지문·p95·p99는 같고 jain만 마지막 자리가 달랐다, CPython으로는 44열 전부 같았다).
그래서 앵커는 `--conditions`로 기준 기록마다 그 인터프리터로 따로 돌린다(README). 분해 지표 p95·p99(선형 보간 분위수)와 정수
카운트는 인터프리터와 무관하다.

실행 경로 — 4-1과 같은 행, 조건 훅 하나만 더
--------------------------------------------
`oracle_grid.run_task`는 설정을 안에서 만들어 훅을 끼울 수 없다. 그래서 `run_task`가 `oracle_grid.run_task`(M4)와
`default_inefficiency.run_off_task`(끔)를 **같은 순서로** 따라 하되, `oracle_grid.build_config` 직후·`Simulator(cfg)` 전에
`apply_condition`을 건다. 행은 4-1 열 45개(같은 순서, 같은 되읽기 검사) 뒤에 조건 열 여섯을 붙인다:
`condition`, `timing`, `ds_cts_join`, 그리고 만든 시뮬레이터에서 되읽은 `cfg_sifs_us`·`cfg_ppdu_model`·`cfg_join_all`(모든 STA의
`pedca_params.legacy_ds_cts_join`이 하나의 값이고 기대값과 같아야 한다; `config_summary()["legacy_ds_cts_join"]`도 본다).
되읽기가 조건과 다르면 실행하지 않는다(RuntimeError). 표준 조건의 M4 행이 4-1 경로와 지문까지 같은지는 시험이 고정한다.

분석(`summarize`) — 지표 `worst_vo_p95_us`·`worst_vo_p99_us`, ms로 보고
------------------------------------------------------------------------
셀·seed s마다 d_X(s) = 끔_{X의 타이밍}(s) − M4_X(s), X ∈ {A, B, C, D}(양수 = 기본 P-EDCA가 끔보다 낮음). 셀마다 d_X의 평균과
CI95(Student t, n = 5, t = 2.776 — 4-1과 같은 `mean_ci95`)와 CI가 0보다 전부 위/아래인지. seed 짝 효과(평균·CI95):
합류@표준 = d_C − d_B, 합류@옛 = d_A − d_D, 타이밍@합류 = d_A − d_C, 타이밍@합류없음 = d_D − d_B,
상호작용 = (d_A − d_D) − (d_C − d_B). 항등식 전체 = d_A − d_B = 합류@표준 + 타이밍@합류 = 타이밍@합류없음 + 합류@옛을 seed마다
수치로 확인한다. 14셀 집계: X마다(효과마다) CI가 0보다 전부 위·아래인 셀 수. 기작 참고: 조건·셀마다 M4의 `pedca_txops`·
`ds_transmitted`·`collision_rate` 평균. 다중 비교 보정 없음. 판정 문장 없음(표만).

안전장치
--------
- 실행 전 `pedca_sim/`과 이 러너가 쓰는 experiments 파일의 `git status --porcelain`이 깨끗해야 한다(`--allow-dirty`는 시험 전용,
  manifest에 `dirty: true`가 남고 `summarize`가 거부한다).
- `run_manifest.json`에 호출마다 git HEAD, 소스 SHA-256(`pedca_sim/**/*.py` + experiments 파일), 인터프리터, 호스트, workers,
  시작·끝 UTC, 기준 폴더와 그 `runs.csv` SHA-256을 남긴다. 이어 돌리기(`--resume`)는 앞 호출들과 소스 SHA가 같을 때만.
- 행은 한 줄씩 덧붙이고 디스크까지 내린다(`fsync`) — 중단돼도 끝난 행은 남는다. `--resume`은 남은 행을 검사한 뒤 있는 키를 건너뛴다.
- 기준 폴더 두 곳은 읽기만 한다(출력이 그 안이면 거부).

명령은 experiments/README.md "DS-CTS 합류 분해 (결정 136)".
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import default_inefficiency as di  # noqa: E402
from experiments import oracle_grid as og  # noqa: E402
from pedca_sim.config import (  # noqa: E402
    PAPER_PPDU_MODEL,
    PhyConfig,
    TimingConfig,
    apply_paper_timing,
    paper_timing,
)
from pedca_sim.harness.kpi import result_fingerprint  # noqa: E402
from pedca_sim.harness.report import mean_ci95  # noqa: E402
from pedca_sim.simulator import Simulator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EXPERIMENT = 'ds_cts_join_decomp'
DECISION = 'DECISIONS.md 결정 136 (2026-11-24)'
#: 옛 4-1 기록(13 µs 타이밍 + 합류, 2026-11-20, 커밋 2983105) — git 밖, 읽기만.
DEFAULT_OLD_REF = ROOT / 'experiments/results/default_inefficiency_mini'
#: 새 4-1 기록(표준 타이밍 + 합류 없음, 2026-11-23, 커밋 1b744e5) — git 밖, 읽기만.
DEFAULT_NEW_REF = ROOT / 'experiments/results/std16/4-1_default_inefficiency_20261123'

CANDIDATE = di.DEFAULT          # M4 = a2_cw7-7_ds0_p1_q2 (D2.0 Table 37-1)
OFF = di.OFF                    # nopedca_be3 (메뉴 K = 15 OFF)
SEEDS = di.SEEDS                # 4–8
ANCHOR_SEED = 4
METRICS = (di.METRIC, di.SECONDARY_METRIC)   # worst_vo_p95_us, worst_vo_p99_us

#: 조건 이름 → (타이밍, DS-CTS 합류).
CONDITIONS = {
    'std_nojoin': ('standard', False),
    'std_join': ('standard', True),
    'paper_join': ('paper', True),
    'paper_nojoin': ('paper', False),
}
#: 이 러너가 새로 돌리는 두 칸(C, D). A·B는 4-1 기록을 재사용한다.
NEW_CONDITIONS = ('std_join', 'paper_nojoin')
#: 분해 표의 칸 이름 → 조건.
QUADRANTS = {'A': 'paper_join', 'B': 'std_nojoin', 'C': 'std_join', 'D': 'paper_nojoin'}
#: 끔을 돌릴 때 쓰는 조건 = 그 타이밍의 기본 프리셋(끔에는 P-EDCA 멤버가 없어 합류 플래그가 읽히지 않는다).
OFF_CONDITION = {'standard': 'std_nojoin', 'paper': 'paper_join'}
#: 재사용 기록: 조건 → 기준 폴더 이름('old' = 13 µs, 'new' = 표준).
REFERENCE_OF = {'paper_join': 'old', 'std_nojoin': 'new'}
REFERENCE_OF_TIMING = {'paper': 'old', 'standard': 'new'}

CONDITION_COLUMNS = ('condition', 'timing', 'ds_cts_join', 'cfg_sifs_us', 'cfg_ppdu_model', 'cfg_join_all')
RUN_COLUMNS = (*di.RUN_COLUMNS, *CONDITION_COLUMNS)
#: 앵커 대조 열 = 4-1 열 45개 − wall_s(44개). `default_inefficiency.REPRODUCTION_COLUMNS`는 결정 20 열(41개)이라 4-1이 더한
#: 세 칸(`pedca_on`·`cfg_be_aifsn_sta`·`cfg_be_aifsn_ap`)이 빠져 있다 — 그것을 쓰지 않는다.
REPRODUCTION_COLUMNS = tuple(c for c in di.RUN_COLUMNS if c not in di.REPRODUCTION_EXCLUDED)

#: 이 러너가 실행에 쓰는 experiments 파일(manifest SHA·깨끗함 검사 대상). default_inefficiency·oracle_grid가 import하는 것 포함.
SOURCE_EXPERIMENTS = (*di.SOURCE_EXPERIMENTS, 'rerun_chain.py', 'ds_cts_join_decomp.py')
MANIFEST = 'run_manifest.json'


# ======================================================================
# 셀
# ======================================================================
def cells():
    """4-1 셀 중 혼합 14셀(전원 VO 셀 제외), 4-1과 같은 순서."""
    return [c for c in di.cells() if c['num_vo'] != c['num_sta']]


def cell_ids():
    return [c['cell_id'] for c in cells()]


def cell_by_id(cell_id):
    for cell in cells():
        if cell['cell_id'] == cell_id:
            return cell
    raise ValueError(f'혼합 14셀에 없는 셀 ID: {cell_id}')


def cell_id_of(row):
    """행의 (STA, VO, MSDU) → 4-1 셀 ID(`n{STA}_vo{VO}_msdu{B}`)."""
    return f"n{row['num_sta']}_vo{row['num_vo']}_msdu{row['vo_msdu_bytes']}"


def normalize_cells(value=None):
    if value is None:
        return cell_ids()
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    if not requested or any(not item for item in requested) or len(requested) != len(set(requested)):
        raise ValueError('--cells: 빈 값 또는 중복 셀 ID')
    unknown = sorted(set(requested) - set(cell_ids()))
    if unknown:
        raise ValueError(f'혼합 14셀에 없는 셀 ID: {unknown}')
    return [c for c in cell_ids() if c in set(requested)]


def normalize_seeds(value=None):
    """`4-8` 또는 `4,5,6` → 정렬된 seed 목록. 4–8 밖은 거부(재사용 기록에 없다)."""
    if value is None:
        return list(SEEDS)
    seeds = []
    for part in str(value).split(','):
        part = part.strip()
        if '-' in part:
            lo, hi = (int(x) for x in part.split('-', 1))
            if lo > hi:
                raise ValueError(f'--seeds 범위가 거꾸로다: {part}')
            seeds.extend(range(lo, hi + 1))
        elif part:
            seeds.append(int(part))
    if not seeds or len(seeds) != len(set(seeds)) or not set(seeds) <= set(SEEDS):
        raise ValueError(f'--seeds는 {list(SEEDS)}의 중복 없는 부분집합이어야 한다: {value!r}')
    return sorted(seeds)


def normalize_conditions(value=None):
    if value is None:
        return list(NEW_CONDITIONS)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    unknown = [c for c in requested if c not in CONDITIONS]
    if unknown:
        raise ValueError(f'모르는 조건: {unknown} (알려진 조건 {list(CONDITIONS)})')
    reused = [c for c in requested if c not in NEW_CONDITIONS]
    if reused:
        raise ValueError(f'{reused}는 4-1 기록을 재사용하는 칸이다 — run은 {list(NEW_CONDITIONS)}만 돌린다(재현은 anchor)')
    if not requested or len(requested) != len(set(requested)):
        raise ValueError('--conditions: 빈 값 또는 중복')
    return [c for c in NEW_CONDITIONS if c in set(requested)]


# ======================================================================
# 조건 훅과 되읽기
# ======================================================================
def expected_timing(condition):
    return paper_timing() if CONDITIONS[condition][0] == 'paper' else TimingConfig()


def expected_ppdu_model(condition):
    return PAPER_PPDU_MODEL if CONDITIONS[condition][0] == 'paper' else PhyConfig().ppdu_model


def apply_condition(cfg, condition):
    """`oracle_grid.build_config`가 만든 설정에 조건을 제자리에서 건다(같은 객체 반환).

    표준: 설정이 이미 표준 타이밍·기본 PPDU여야 한다(아니면 RuntimeError) — 바꾸지 않는다. 옛: `apply_paper_timing`.
    그 뒤 최상위 `cfg.pedca`와 모든 BSS의 `pedca`에 합류 플래그를 조건 값으로 쓴다(옛 + 끔이면 `apply_paper_timing`이 켠 것을
    다시 끈다). 설정은 실행마다 새로 만들므로 다른 실행과 객체를 나누지 않는다.
    """
    if condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {condition!r}')
    timing, join = CONDITIONS[condition]
    if cfg.bss is None:
        raise ValueError('apply_condition은 명시형 BSS 설정만 받는다')
    if timing == 'paper':
        apply_paper_timing(cfg)
    elif cfg.timing != TimingConfig() or cfg.phy.ppdu_model != PhyConfig().ppdu_model:
        raise RuntimeError('표준 조건인데 만든 설정이 기본(표준) 타이밍·PPDU가 아니다')
    targets = []
    for obj in [cfg.pedca, *(b.pedca for b in cfg.bss)]:
        if not any(obj is t for t in targets):
            targets.append(obj)
    for obj in targets:
        obj.legacy_ds_cts_join = join
    return cfg


def read_condition(sim, condition):
    """만든 시뮬레이터에서 조건을 되읽는다 → 조건 열 여섯. 기대와 다르면 RuntimeError(실행하지 않는다)."""
    timing, join = CONDITIONS[condition]
    want_timing, want_ppdu = expected_timing(condition), expected_ppdu_model(condition)
    if sim.cfg.timing != want_timing:
        raise RuntimeError(f'{condition}: 타이밍이 닿지 않았다 (SIFS {sim.cfg.timing.sifs_time}, 기대 {want_timing.sifs_time})')
    if sim.cfg.phy.ppdu_model != want_ppdu:
        raise RuntimeError(f'{condition}: PPDU 모델 {sim.cfg.phy.ppdu_model!r} != 기대 {want_ppdu!r}')
    flags = {s.pedca_params.legacy_ds_cts_join for s in sim.stations}
    if flags != {join}:
        raise RuntimeError(f'{condition}: STA의 legacy_ds_cts_join {sorted(flags)} != 기대 {join}')
    summary = sim.config_summary()
    if (not summary['legacy_ds_cts_join'] or any(v is not join for v in summary['legacy_ds_cts_join'])
            or summary['timing_sifs_us'] != want_timing.sifs_time or summary['ppdu_model'] != want_ppdu):
        raise RuntimeError(f'{condition}: config_summary 되읽기 불일치 '
                           f"(join {summary['legacy_ds_cts_join']}, SIFS {summary['timing_sifs_us']}, "
                           f"PPDU {summary['ppdu_model']})")
    return dict(condition=condition, timing=timing, ds_cts_join=join, cfg_sifs_us=sim.cfg.timing.sifs_time,
                cfg_ppdu_model=sim.cfg.phy.ppdu_model, cfg_join_all=flags.pop())


# ======================================================================
# 실행 하나
# ======================================================================
@dataclass(frozen=True)
class Task:
    """행 하나가 될 실행(프로세스 풀 pickle을 위해 모듈 최상위)."""

    combo: str          # CANDIDATE 또는 OFF
    condition: str
    num_sta: int
    num_vo: int
    seed: int
    vo_msdu_bytes: int

    @property
    def cell_id(self):
        return f'n{self.num_sta}_vo{self.num_vo}_msdu{self.vo_msdu_bytes}'

    @property
    def key(self):
        return (self.cell_id, self.combo, self.condition, self.seed)


def row_key(row):
    return (cell_id_of(row), row['combo'], row['condition'], row['seed'])


def _build(task):
    """4-1과 같은 기반 설정(`oracle_grid.build_config` + 기본값 M4) → 조건 훅. 끔도 같은 기반 설정에서 시작한다(4-1과 같다)."""
    cfg = og.build_config(og.DEFAULT_COMBO, task.num_sta, task.seed, episode_us=di.EPISODE_US,
                          vo_msdu_bytes=task.vo_msdu_bytes, bandwidth_mhz=di.BANDWIDTH_MHZ, num_vo=task.num_vo)
    return apply_condition(cfg, task.condition)


def _run_m4(task, started, build=None, read=None):
    """`oracle_grid.run_task`(+ `default_inefficiency.run_task`의 세 칸)와 같은 순서·같은 검사, 조건 훅만 더.

    `build`(작업 → 설정)·`read`(시뮬레이터, 조건 → 조건 열 dict)는 기본이 이 모듈의 `_build`·`read_condition`이다.
    4-1k(`timing_bundle_decomp.py`)가 자기 조건 훅으로 같은 실행 경로를 쓰려고 넘긴다(4-1j 동작은 그대로)."""
    build, read = build or _build, read or read_condition
    cfg = build(task)
    be_sta, be_ap = cfg.bss[0].edca.aifsn['BE'], cfg.bss[0].ap_edca.aifsn['BE']
    sim = Simulator(cfg)
    condition = read(sim, task.condition)
    view, members = og.read_sta_views(sim)
    if view != og.DEFAULT_COMBO:
        raise RuntimeError(f'주입이 STA 뷰에 닿지 않았다: 기대 {CANDIDATE}, 실제 {view.label}')
    if sim.cfg.phy.bandwidth_mhz != di.BANDWIDTH_MHZ:
        raise RuntimeError(f'대역폭이 설정에 닿지 않았다: {sim.cfg.phy.bandwidth_mhz} MHz')
    actual_vo = sum(s.vo_enabled for s in sim.non_ap_stations)
    if members != task.num_vo or actual_vo != task.num_vo:
        raise RuntimeError(f'num_vo가 설정에 닿지 않았다: 기대 {task.num_vo}, VO {actual_vo}, 멤버 {members}')
    result = sim.run()
    if read(sim, task.condition) != condition:
        raise RuntimeError('실행 중 조건 되읽기가 바뀌었다')
    summary = result.config_summary
    row = {
        'combo': CANDIDATE, 'num_sta': task.num_sta, 'seed': task.seed,
        **og.DEFAULT_COMBO.pedca_fields(), 'is_default': True, 'grid': 'coarse',
        'num_vo': summary['num_vo'][0], 'episode_us': di.EPISODE_US, 'vo_msdu_bytes': task.vo_msdu_bytes,
        'bandwidth_mhz': sim.cfg.phy.bandwidth_mhz, 'cfg_sta_view': view.label,
        'cfg_pedca_aifsn': summary['pedca_aifsn'][0], 'cfg_num_pedca': members,
        'cfg_ap_edca_cwmax_be': summary['ap_edca_params'][0]['cwmax']['BE'],
        **og.oracle_kpi(result),
        'pedca_on': True, 'cfg_be_aifsn_sta': be_sta, 'cfg_be_aifsn_ap': be_ap,
        'fingerprint': result_fingerprint(result),
    }
    row['wall_s'] = time.perf_counter() - started
    return {**row, **condition}


def _run_off(task, started, build=None, read=None):
    """`default_inefficiency.run_off_task`와 같은 순서·같은 검사, 조건 훅만 더(설정 → 훅 → Simulator → 끔 행동 → 실행).
    `build`·`read`는 `_run_m4`와 같다."""
    build, read = build or _build, read or read_condition
    cfg = build(task)
    sim = Simulator(cfg)
    condition = read(sim, task.condition)
    _, members_before = og.read_sta_views(sim)
    actual_vo = sum(s.vo_enabled for s in sim.non_ap_stations)
    if members_before != task.num_vo or actual_vo != task.num_vo:
        raise RuntimeError(f'num_vo가 설정에 닿지 않았다: 기대 {task.num_vo}, VO {actual_vo}, 멤버 {members_before}')
    if sim.cfg.phy.bandwidth_mhz != di.BANDWIDTH_MHZ:
        raise RuntimeError(f'대역폭이 설정에 닿지 않았다: {sim.cfg.phy.bandwidth_mhz} MHz')
    di.apply_off(sim)
    members = sum(1 for s in sim.stations if s.pedca_enabled)
    be_sta, be_ap = di.be_aifsn_views(sim)
    if members != 0 or (be_sta, be_ap) != (di.BE_AIFSN_DEFAULT, di.BE_AIFSN_DEFAULT):
        raise RuntimeError(f'끔이 닿지 않았다: 멤버 {members}, BE AIFSN STA {be_sta} AP {be_ap}')
    result = sim.run()
    if any(s.pedca_enabled for s in sim.stations) or di.be_aifsn_views(sim) != (be_sta, be_ap):
        raise RuntimeError('실행 중 끔 상태가 바뀌었다')
    if read(sim, task.condition) != condition:
        raise RuntimeError('실행 중 조건 되읽기가 바뀌었다')
    summary = result.config_summary
    kpi = og.oracle_kpi(result)
    if kpi['ds_transmitted'] != 0 or kpi['pedca_txops'] != 0:
        raise RuntimeError(f"끔인데 P-EDCA 활동이 있다: DS-CTS {kpi['ds_transmitted']}, P-EDCA TXOP {kpi['pedca_txops']}")
    row = dict(combo=OFF, num_sta=task.num_sta, seed=task.seed,
        **{name: None for name in og.PARAM_COLUMNS}, is_default=False, grid='pedca_off',
        num_vo=summary['num_vo'][0], episode_us=di.EPISODE_US, vo_msdu_bytes=task.vo_msdu_bytes,
        bandwidth_mhz=sim.cfg.phy.bandwidth_mhz, cfg_sta_view=None, cfg_pedca_aifsn=None,
        cfg_num_pedca=members, cfg_ap_edca_cwmax_be=summary['ap_edca_params'][0]['cwmax']['BE'],
        **kpi, pedca_on=False, cfg_be_aifsn_sta=be_sta, cfg_be_aifsn_ap=be_ap,
        fingerprint=result_fingerprint(result))
    row['wall_s'] = time.perf_counter() - started
    return {**row, **condition}


def run_task(task):
    """실행 하나 → 행(`RUN_COLUMNS` 순서). 4-1 열 45개 + 조건 열 여섯."""
    if task.condition not in CONDITIONS:
        raise ValueError(f'모르는 조건: {task.condition!r}')
    started = time.perf_counter()
    if task.combo == CANDIDATE:
        row = _run_m4(task, started)
    elif task.combo == OFF:
        if task.condition != OFF_CONDITION[CONDITIONS[task.condition][0]]:
            raise ValueError(f'끔은 그 타이밍의 기본 조건({sorted(OFF_CONDITION.values())})으로만 돌린다: {task.condition}')
        row = _run_off(task, started)
    else:
        raise ValueError(f'이 러너의 후보는 {CANDIDATE}·{OFF}뿐이다: {task.combo!r}')
    if tuple(row) != RUN_COLUMNS:
        raise RuntimeError('행의 열 순서가 RUN_COLUMNS와 다르다')
    validate_row(row)
    return row


def execute(tasks, workers, on_row):
    """워커 1이면 현재 프로세스, 아니면 프로세스 풀(`default_inefficiency.execute`와 같은 형태). 실패하면 남은 작업 취소."""
    if not tasks:
        return
    n_workers = max(1, min(workers, len(tasks)))
    if n_workers == 1:
        for task in tasks:
            on_row(task, run_task(task))
        return
    pool = ProcessPoolExecutor(max_workers=n_workers)
    try:
        futures = {pool.submit(run_task, task): task for task in tasks}
        for future in as_completed(futures):
            on_row(futures[future], future.result())
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)


# ======================================================================
# runs.csv
# ======================================================================
def validate_row(row, context='행'):
    """4-1 행 조건(`default_inefficiency.validate_row`) + 조건 열 조건."""
    cell = cell_by_id(cell_id_of(row))
    context = f'{context} {row_key(row)}'
    di.validate_row(row, cell, context)
    if row['combo'] not in (CANDIDATE, OFF):
        raise ValueError(f'{context}: 후보 {row["combo"]}는 이 러너 밖이다')
    condition = row['condition']
    if condition not in CONDITIONS:
        raise ValueError(f'{context}: 모르는 조건')
    timing, join = CONDITIONS[condition]
    if (row['timing'], row['ds_cts_join'], row['cfg_join_all']) != (timing, join, join):
        raise ValueError(f'{context}: 조건 열 불일치')
    if (row['cfg_sifs_us'], row['cfg_ppdu_model']) != (expected_timing(condition).sifs_time,
                                                       expected_ppdu_model(condition)):
        raise ValueError(f'{context}: 타이밍 되읽기 불일치')
    if row['combo'] == OFF and condition != OFF_CONDITION[timing]:
        raise ValueError(f'{context}: 끔 행의 조건이 그 타이밍의 기본 조건이 아니다')


def parse_row(raw):
    """CSV 한 행 → 타입대로(4-1 열은 `default_inefficiency.parse_row`). 깨졌으면 None."""
    base = di.parse_row(raw)
    if base is None:
        return None
    try:
        values = {c: raw[c] for c in CONDITION_COLUMNS}
        if any(v is None for v in values.values()) or None in raw:
            return None
        for c in ('ds_cts_join', 'cfg_join_all'):
            if values[c] not in ('True', 'False'):
                return None
            values[c] = values[c] == 'True'
        values['cfg_sifs_us'] = int(values['cfg_sifs_us'])
        if not all(values[c] for c in ('condition', 'timing', 'cfg_ppdu_model')):
            return None
        return {**base, **values}
    except (KeyError, ValueError, TypeError):
        return None


def load_rows(path):
    """runs.csv → 검사한 행. 헤더 불일치·깨진 행·중복 키는 버리지 않고 거부한다."""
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
# 계보(manifest)
# ======================================================================
def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout.decode()


def source_paths():
    paths = sorted((ROOT / 'pedca_sim').rglob('*.py'))
    return paths + [ROOT / 'experiments' / name for name in SOURCE_EXPERIMENTS]


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): di.sha256(p) for p in source_paths()}


def dirty_sources():
    """`pedca_sim/`과 실행에 쓰는 experiments 파일의 `git status --porcelain`(미추적 포함). 빈 문자열이면 깨끗하다."""
    return git('status', '--porcelain', '--', 'pedca_sim', *(f'experiments/{n}' for n in SOURCE_EXPERIMENTS)).strip()


def reference_hashes(reference, ids):
    reference = Path(reference)
    return {cid: di.sha256(reference / cid / 'runs.csv') for cid in ids}


def check_out_dir(out, references):
    out = Path(out).resolve()
    for ref in references:
        ref = Path(ref).resolve()
        if out == ref or out.is_relative_to(ref) or ref.is_relative_to(out):
            raise ValueError(f'출력 폴더 {out}가 기준 기록 폴더 {ref}와 겹친다 — 기준은 읽기만 한다')
    return out


class Invocation:
    """`run_manifest.json`의 `invocations`에 호출 하나를 남긴다(잠금 포함). 앞 호출과 소스 SHA가 다르면 거부."""

    def __init__(self, out, action, *, workers, allow_dirty, details):
        self.out = Path(out)
        self.path = self.out / MANIFEST
        dirty = dirty_sources()
        if dirty and not allow_dirty:
            raise ValueError('실행 소스가 git에서 깨끗하지 않다(먼저 커밋할 것):\n' + dirty)
        sources = source_hashes()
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
                if self.manifest.get('experiment') != EXPERIMENT:
                    raise ValueError(f'{self.path}: 다른 실험의 manifest')
                for prior in self.manifest['invocations']:
                    if prior.get('source_sha256') != sources:
                        raise ValueError(f'{self.path}: 앞 호출({prior.get("action")}, {prior.get("started_utc")})과 '
                                         '실행 소스 SHA가 다르다 — 섞지 않는다. 새 --out을 쓸 것')
            else:
                self.manifest = dict(format=1, experiment=EXPERIMENT, decision=DECISION, invocations=[])
            self.record = dict(action=action, status='running', started_utc=di.now(),
                git_head=git('rev-parse', 'HEAD').strip(), git_status_porcelain=dirty, dirty=bool(dirty),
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


def _run_tasks_into(paths, tasks, workers, invocation):
    """작업을 돌려 조건별 CSV에 한 행씩 덧붙인다. 실패하면 manifest에 failed를 남기고 다시 던진다."""
    written = {name: 0 for name in paths}
    keys = invocation.record.setdefault('row_keys_written', [])
    started = time.perf_counter()

    def persist(task, row):
        name = task.condition if len(paths) > 1 else next(iter(paths))
        append_row(paths[name], row)
        written[name] += 1
        keys.append(key_text(row_key(row)))

    try:
        execute(tasks, workers, persist)
    except BaseException:
        invocation.finish('failed', rows_written=written, wall_s=time.perf_counter() - started)
        raise
    invocation.save()   # 쓴 행 키를 보고(`writers`)보다 먼저 디스크에 남긴다
    return written, time.perf_counter() - started


def key_text(key):
    return '|'.join(str(part) for part in key)


def writers(out):
    """manifest의 호출 기록 → {행 키 문자열: 그 행을 쓴 호출의 인터프리터}."""
    path = Path(out) / MANIFEST
    if not path.is_file():
        return {}
    out_map = {}
    for inv in json.loads(path.read_text(encoding='utf-8')).get('invocations', []):
        for key in inv.get('row_keys_written', []):
            out_map[key] = dict(implementation=inv.get('implementation'), python=inv.get('python', '').split()[0],
                                started_utc=inv.get('started_utc'))
    return out_map


def _existing(path, resume):
    if not path.exists():
        return []
    if not resume:
        raise ValueError(f'{path}가 이미 있다 — 이어 돌리려면 --resume')
    return load_rows(path)


def _check_manifest_for_resume(out, paths, resume):
    """CSV가 있는데 manifest가 없으면 계보를 알 수 없어 거부한다."""
    if any(p.exists() for p in paths) and not (Path(out) / MANIFEST).exists():
        raise ValueError(f'{out}/{MANIFEST} 없이 runs.csv가 있다 — 계보 모르는 행을 잇지 않는다')


# ======================================================================
# anchor — 재사용 기록 재현 확인
# ======================================================================
ANCHOR_SETS = ((CANDIDATE, 'std_nojoin'), (CANDIDATE, 'paper_join'), (OFF, 'std_nojoin'), (OFF, 'paper_join'))
ANCHOR_CONDITIONS = ('std_nojoin', 'paper_join')


def normalize_anchor_conditions(value=None):
    """앵커의 `--conditions` — 재사용 칸 두 조건의 부분집합. 기준 기록마다 그 기록을 만든 인터프리터로 따로 돌릴 때 쓴다
    (옛 기록 = CPython 3.14, 새 기록 = PyPy 3.12; float 합계 칸이 인터프리터마다 끝자리가 다를 수 있다 — README)."""
    if value is None:
        return list(ANCHOR_CONDITIONS)
    requested = [item.strip() for item in value.split(',')] if isinstance(value, str) else list(value)
    if not requested or len(requested) != len(set(requested)) or not set(requested) <= set(ANCHOR_CONDITIONS):
        raise ValueError(f'anchor --conditions는 {list(ANCHOR_CONDITIONS)}의 중복 없는 부분집합이어야 한다: {value!r}')
    return [c for c in ANCHOR_CONDITIONS if c in set(requested)]


def anchor_tasks(ids, conditions=ANCHOR_CONDITIONS):
    return [Task(combo, condition, cell['num_sta'], cell['num_vo'], ANCHOR_SEED, cell['vo_msdu_bytes'])
            for cell in cells() if cell['cell_id'] in ids for combo, condition in ANCHOR_SETS
            if condition in conditions]


def reference_python(reference):
    """기준 기록 run_manifest.json의 인터프리터 문자열(없으면 None)."""
    path = Path(reference) / 'run_manifest.json'
    try:
        return json.loads(path.read_text(encoding='utf-8')).get('python')
    except (OSError, ValueError):
        return None


def reference_rows(reference, cell):
    """4-1 기록 한 셀(8후보 × seed 4–8 전부, `default_inefficiency.read_rows`로 검사) → {(후보, seed): 행}."""
    path = Path(reference) / cell['cell_id'] / 'runs.csv'
    if not path.is_file():
        raise ValueError(f'기준 기록이 없다: {path}')
    rows = di.read_rows(path, cell, complete=True)
    return di._keyed_once(rows, f'기준 {path}', cell['cell_id'])


def compare_anchor(rows, refs, written_by=None):
    """앵커 행마다 기준 행과 `REPRODUCTION_COLUMNS`를 정확히 비교한다. refs = {'old': 경로, 'new': 경로}.

    판정은 정확 일치뿐이다. 불일치 행에는 진단만 덧붙인다 — 지문 일치 여부, float 칸의 최대 상대차, 그 행을 쓴 인터프리터."""
    written_by = written_by or {}
    out, cache = [], {}
    for row in sorted(rows, key=lambda r: (cell_ids().index(cell_id_of(r)), r['combo'], r['condition'])):
        cell = cell_by_id(cell_id_of(row))
        which = REFERENCE_OF[row['condition']]
        if (which, cell['cell_id']) not in cache:
            cache[(which, cell['cell_id'])] = reference_rows(refs[which], cell)
        ref = cache[(which, cell['cell_id'])].get((row['combo'], row['seed']))
        if ref is None:
            raise ValueError(f'기준 {which}에 {cell["cell_id"]} {row["combo"]} seed {row["seed"]} 행이 없다')
        diffs = [dict(column=c, new=row[c], reference=ref[c]) for c in REPRODUCTION_COLUMNS
                 if not di._same(row[c], ref[c])]
        rel = [abs(m['new'] - m['reference']) / max(abs(m['reference']), 1e-300) for m in diffs
               if isinstance(m['new'], float) and isinstance(m['reference'], float)
               and math.isfinite(m['new']) and math.isfinite(m['reference'])]
        out.append(dict(cell_id=cell['cell_id'], combo=row['combo'], condition=row['condition'], seed=row['seed'],
                        reference=which, match=not diffs, mismatches=diffs,
                        mismatch_columns=[m['column'] for m in diffs],
                        fingerprint_match=row['fingerprint'] == ref['fingerprint'],
                        max_float_rel_diff=max(rel) if rel else None,
                        written_by=written_by.get(key_text(row_key(row))),
                        fingerprint=row['fingerprint'], reference_fingerprint=ref['fingerprint']))
    return out


def reproduction_report(rows, refs, ids, written_by=None):
    compared = compare_anchor(rows, refs, written_by)
    expected = len(cell_ids()) * len(ANCHOR_SETS)
    mismatched = [r for r in compared if not r['match']]
    complete = len(compared) == expected and ids == cell_ids()
    shown = [{**r, 'mismatches': [{k: (repr(v) if isinstance(v, float) and not math.isfinite(v) else v)
                                   for k, v in m.items()} for m in r['mismatches']]} for r in compared]
    return dict(experiment=EXPERIMENT, decision=DECISION, seed=ANCHOR_SEED,
        columns=list(REPRODUCTION_COLUMNS), excluded_columns=dict(di.REPRODUCTION_EXCLUDED),
        references={k: dict(path=str(Path(v).resolve()), runs_csv_sha256=reference_hashes(v, ids)) for k, v in refs.items()},
        reference_python={k: reference_python(v) for k, v in refs.items()},
        cells=ids, expected_rows=expected, compared_rows=len(compared), matched_rows=len(compared) - len(mismatched),
        mismatched_rows=len(mismatched), complete=complete,
        fingerprint_mismatched_rows=sum(not r['fingerprint_match'] for r in compared),
        all_compared_match=bool(compared) and not mismatched,
        exact_match=complete and not mismatched, rows=shown)


def run_anchor(out, *, workers=1, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, cells_arg=None, resume=False,
               dry_run=False, allow_dirty=False, conditions=None):
    refs = dict(old=Path(old_ref), new=Path(new_ref))
    out = check_out_dir(out, refs.values())
    ids = normalize_cells(cells_arg)
    conditions = normalize_anchor_conditions(conditions)
    tasks = anchor_tasks(ids, conditions)
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    if dry_run:
        print(json.dumps(dict(action='anchor', task_count=len(tasks), cells=ids, sets=[list(s) for s in ANCHOR_SETS],
                              seed=ANCHOR_SEED, workers=workers, wall_estimate=estimate(tasks, workers)),
                         ensure_ascii=False, indent=2))
        return None
    for which, ref in refs.items():
        for cid in ids:
            if not (ref / cid / 'runs.csv').is_file():
                raise ValueError(f'기준 기록({which})이 없다: {ref / cid / "runs.csv"}')
    path = out / 'anchor' / 'runs.csv'
    _check_manifest_for_resume(out, [path], resume)
    existing = _existing(path, resume)
    done = {row_key(r) for r in existing}
    stray = done - {t.key for t in anchor_tasks(cell_ids())}
    if stray:
        raise ValueError(f'{path}: 앵커 계획 밖 행 {sorted(stray)[:3]}…')
    todo = [t for t in tasks if t.key not in done]
    invocation = Invocation(out, 'anchor', workers=workers, allow_dirty=allow_dirty, details=dict(
        cells=ids, seeds=[ANCHOR_SEED], sets=[list(s) for s in ANCHOR_SETS if s[1] in conditions], resume=resume,
        task_count=len(tasks), skipped_existing=len(tasks) - len(todo),
        references={k: dict(path=str(v.resolve()), runs_csv_sha256=reference_hashes(v, ids)) for k, v in refs.items()}))
    print(f'{di.now()} anchor: {len(todo)}회 실행(이미 있음 {len(tasks) - len(todo)})', flush=True)
    written, wall = _run_tasks_into({'anchor': path}, todo, workers, invocation)
    # 보고는 이 파일에 쌓인 앵커 행 전부로 낸다(다른 인터프리터로 돈 앞 호출의 조건 포함) — 56행이 다 있어야 exact_match.
    try:
        report_ids = cell_ids() if cells_arg is None else ids
        rows = [r for r in load_rows(path) if cell_id_of(r) in report_ids]
        report = reproduction_report(rows, refs, report_ids, writers(out))
        di.write_json(out / 'reproduction.json', report)
    except BaseException:
        # 보고 단계 실패(기준 행 누락 등)도 잠금을 풀고 failed를 남긴다.
        invocation.finish('failed', rows_written=written, wall_s=wall)
        raise
    invocation.finish('completed', rows_written=written, wall_s=wall, reproduction_exact_match=report['exact_match'],
                      reproduction_sha256=di.sha256(out / 'reproduction.json'))
    print(f"앵커 재현: 비교 {report['compared_rows']}/{report['expected_rows']}행, 일치 {report['matched_rows']}, "
          f"불일치 {report['mismatched_rows']}, exact_match={report['exact_match']} → {out / 'reproduction.json'}")
    return report


# ======================================================================
# run — 새 두 칸(C, D)
# ======================================================================
def main_tasks(conditions, ids, seeds):
    return [Task(CANDIDATE, condition, cell['num_sta'], cell['num_vo'], seed, cell['vo_msdu_bytes'])
            for condition in conditions for cell in cells() if cell['cell_id'] in ids for seed in seeds]


def estimate(tasks, workers):
    """거친 벽시계 추정 — `oracle_grid.task_cost_s`(CPython, 12 workers 실측 직선) 합 / workers. PyPy는 훨씬 짧다(README 실측)."""
    total = sum(og.task_cost_s(t.num_sta, di.EPISODE_US) for t in tasks)
    return dict(model='oracle_grid.task_cost_s (CPython, 12 workers 실측 직선) 합 / workers',
                cpython_run_s_sum=total, cpython_wall_h=total / max(1, workers) / 3600)


def run_main(out, *, workers=1, conditions=None, cells_arg=None, seeds_arg=None, resume=False, dry_run=False,
             allow_dirty=False, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF):
    out = check_out_dir(out, (old_ref, new_ref))
    conditions = normalize_conditions(conditions)
    ids = normalize_cells(cells_arg)
    seeds = normalize_seeds(seeds_arg)
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    tasks = main_tasks(conditions, ids, seeds)
    if dry_run:
        print(json.dumps(dict(action='run', task_count=len(tasks), conditions=conditions, cells=ids, seeds=seeds,
                              workers=workers, wall_estimate=estimate(tasks, workers)), ensure_ascii=False, indent=2))
        return None
    paths = {c: out / c / 'runs.csv' for c in conditions}
    _check_manifest_for_resume(out, paths.values(), resume)
    done = set()
    for condition, path in paths.items():
        rows = _existing(path, resume)
        if any(r['condition'] != condition or r['combo'] != CANDIDATE for r in rows):
            raise ValueError(f'{path}: 다른 조건·후보 행이 섞였다')
        done |= {row_key(r) for r in rows}
    todo = [t for t in tasks if t.key not in done]
    # 이 호출은 기준 기록을 읽지 않지만, 분해에서 짝이 될 기록을 계보에 남긴다(없으면 None).
    references = {k: (dict(path=str(Path(v).resolve()), runs_csv_sha256=reference_hashes(v, ids))
                      if all((Path(v) / cid / 'runs.csv').is_file() for cid in ids) else None)
                  for k, v in (('old', old_ref), ('new', new_ref))}
    invocation = Invocation(out, 'run', workers=workers, allow_dirty=allow_dirty, details=dict(
        conditions=conditions, cells=ids, seeds=seeds, resume=resume, task_count=len(tasks),
        skipped_existing=len(tasks) - len(todo), references=references))
    print(f'{di.now()} run: {len(todo)}회 실행(이미 있음 {len(tasks) - len(todo)})', flush=True)
    written, wall = _run_tasks_into(paths, todo, workers, invocation)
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
# summarize — 분해 표
# ======================================================================
EFFECTS = (
    ('total', 'd_A − d_B (전체 변화)', lambda d: d['A'] - d['B']),
    ('join_at_std', 'd_C − d_B (합류@표준)', lambda d: d['C'] - d['B']),
    ('join_at_paper', 'd_A − d_D (합류@옛)', lambda d: d['A'] - d['D']),
    ('timing_at_join', 'd_A − d_C (타이밍@합류)', lambda d: d['A'] - d['C']),
    ('timing_at_nojoin', 'd_D − d_B (타이밍@합류없음)', lambda d: d['D'] - d['B']),
    ('interaction', '(d_A − d_D) − (d_C − d_B) (상호작용)', lambda d: (d['A'] - d['D']) - (d['C'] - d['B'])),
)
MECHANISM_KPIS = ('pedca_txops', 'ds_transmitted', 'collision_rate')
IDENTITY_TOL_US = 1e-6


def _index(rows, what):
    out = {}
    for r in rows:
        key = (cell_id_of(r), r['seed'])
        if key in out:
            raise ValueError(f'{what}: 같은 (셀, seed) 행이 둘 이상이다 {key}')
        out[key] = r
    expected = {(cid, s) for cid in cell_ids() for s in SEEDS}
    missing = expected - set(out)
    if missing:
        raise ValueError(f'{what}: 14셀 × seed 4–8 중 {len(missing)}행이 없다(예: {sorted(missing)[:3]})')
    extra = set(out) - expected
    if extra:
        raise ValueError(f'{what}: 계획 밖 행 {sorted(extra)[:3]}')
    return out


def load_inputs(out, old_ref, new_ref):
    """A·B·끔 두 벌은 4-1 기록에서, C·D는 이 러너의 runs.csv에서 → {이름: {(셀, seed): 행}}."""
    sets = {'A': [], 'B': [], 'OFF_paper': [], 'OFF_standard': []}
    for cell in cells():
        for ref, m4_name, off_name in ((old_ref, 'A', 'OFF_paper'), (new_ref, 'B', 'OFF_standard')):
            keyed = reference_rows(ref, cell)
            for (combo, _seed), row in keyed.items():
                if combo == CANDIDATE:
                    sets[m4_name].append(row)
                elif combo == OFF:
                    sets[off_name].append(row)
    for name, condition in (('C', 'std_join'), ('D', 'paper_nojoin')):
        path = Path(out) / condition / 'runs.csv'
        if not path.is_file():
            raise ValueError(f'{name}({condition}) 기록이 없다: {path}')
        rows = load_rows(path)
        if any(r['condition'] != condition or r['combo'] != CANDIDATE for r in rows):
            raise ValueError(f'{path}: 다른 조건·후보 행이 섞였다')
        sets[name] = rows
    return {name: _index(rows, name) for name, rows in sets.items()}


def per_seed_d(data, cell_id, metric):
    """d_X(s) = 끔_{X의 타이밍}(s) − M4_X(s) (us), seed 4–8 순서."""
    out = {}
    for quadrant, condition in QUADRANTS.items():
        off = data[f'OFF_{CONDITIONS[condition][0]}']
        out[quadrant] = [off[(cell_id, s)][metric] - data[quadrant][(cell_id, s)][metric] for s in SEEDS]
    return out


def check_identities(d):
    """seed마다 전체 = 합류@표준 + 타이밍@합류 = 타이밍@합류없음 + 합류@옛, 상호작용 = 두 합류 효과 차 = 두 타이밍 효과 차."""
    for i in range(len(SEEDS)):
        x = {q: d[q][i] for q in QUADRANTS}
        effects = {name: fn(x) for name, _label, fn in EFFECTS}
        checks = (
            (effects['total'], effects['join_at_std'] + effects['timing_at_join']),
            (effects['total'], effects['timing_at_nojoin'] + effects['join_at_paper']),
            (effects['interaction'], effects['join_at_paper'] - effects['join_at_std']),
            (effects['interaction'], effects['timing_at_join'] - effects['timing_at_nojoin']),
        )
        for left, right in checks:
            if not math.isclose(left, right, rel_tol=0.0, abs_tol=IDENTITY_TOL_US):
                raise AssertionError(f'분해 항등식이 깨졌다: {left} != {right}')


def _ci_side(stats):
    return stats['ci95_low'] > 0, stats['ci95_high'] < 0


def decompose_cell(data, cell):
    """셀 하나 → 지표마다 분해 레코드(us 값은 ms로 바꿔 싣는다)."""
    records = []
    mech = {}
    for quadrant, condition in QUADRANTS.items():
        for kpi in MECHANISM_KPIS:
            mech[f'm4_{quadrant}_{kpi}_mean'] = mean_ci95([data[quadrant][(cell['cell_id'], s)][kpi] for s in SEEDS])['mean']
    for metric in METRICS:
        d = per_seed_d(data, cell['cell_id'], metric)
        check_identities(d)
        r = dict(cell_id=cell['cell_id'], num_sta=cell['num_sta'], num_vo=cell['num_vo'],
                 vo_msdu_bytes=cell['vo_msdu_bytes'], metric=metric, seed_n=len(SEEDS))
        for timing in ('standard', 'paper'):
            r[f'off_{timing}_mean_ms'] = mean_ci95([data[f'OFF_{timing}'][(cell['cell_id'], s)][metric]
                                                    for s in SEEDS])['mean'] / 1000
        for quadrant, condition in QUADRANTS.items():
            r[f'm4_{quadrant}_mean_ms'] = mean_ci95([data[quadrant][(cell['cell_id'], s)][metric]
                                                     for s in SEEDS])['mean'] / 1000
        series = dict(d)
        for name, _label, fn in EFFECTS:
            series[name] = [fn({q: d[q][i] for q in QUADRANTS}) for i in range(len(SEEDS))]
        for name, values in series.items():
            prefix = f'd_{name}' if name in QUADRANTS else name
            stats = mean_ci95(values)
            above, below = _ci_side(stats)
            r.update({f'{prefix}_mean_ms': stats['mean'] / 1000, f'{prefix}_ci95_low_ms': stats['ci95_low'] / 1000,
                      f'{prefix}_ci95_high_ms': stats['ci95_high'] / 1000, f'{prefix}_ci_above0': above,
                      f'{prefix}_ci_below0': below,
                      f'{prefix}_per_seed_ms': json.dumps([v / 1000 for v in values])})
        r.update(mech)
        records.append(r)
    return records


def aggregate(records):
    """지표·칸(효과)마다 CI가 0보다 전부 위·아래인 셀 수."""
    out = {}
    for metric in METRICS:
        rows = [r for r in records if r['metric'] == metric]
        for prefix in [f'd_{q}' for q in QUADRANTS] + [name for name, _l, _f in EFFECTS]:
            out[(metric, prefix)] = dict(above=sum(r[f'{prefix}_ci_above0'] for r in rows),
                                         below=sum(r[f'{prefix}_ci_below0'] for r in rows), cells=len(rows))
    return out


def _manifest_lineage(out, allow_dirty):
    path = Path(out) / MANIFEST
    if not path.is_file():
        raise ValueError(f'{path}가 없다')
    manifest = json.loads(path.read_text(encoding='utf-8'))
    invocations = manifest.get('invocations') or []
    if not invocations:
        raise ValueError(f'{path}: 호출 기록이 없다')
    if len({json.dumps(i['source_sha256'], sort_keys=True) for i in invocations}) != 1:
        raise ValueError(f'{path}: 호출마다 실행 소스 SHA가 다르다')
    if any(i.get('dirty') for i in invocations) and not allow_dirty:
        raise ValueError(f'{path}: 깨끗하지 않은 소스로 돈 호출이 있다(--allow-dirty는 시험 전용)')
    return manifest


def summarize(out, *, old_ref=DEFAULT_OLD_REF, new_ref=DEFAULT_NEW_REF, allow_dirty=False):
    out = check_out_dir(out, (old_ref, new_ref))
    manifest = _manifest_lineage(out, allow_dirty)
    rep_path = out / 'reproduction.json'
    if not rep_path.is_file():
        raise ValueError(f'{rep_path}가 없다 — anchor를 먼저 돌릴 것')
    reproduction = json.loads(rep_path.read_text(encoding='utf-8'))
    if reproduction.get('exact_match') is not True:
        raise ValueError('앵커 재현이 exact_match가 아니다 — 재사용 기록을 믿을 수 없어 요약하지 않는다')
    refs = dict(old=Path(old_ref), new=Path(new_ref))
    current = {k: dict(path=str(v.resolve()), runs_csv_sha256=reference_hashes(v, cell_ids())) for k, v in refs.items()}
    if reproduction.get('references') != current:
        raise ValueError('앵커 때 대조한 기준 기록(경로·SHA)과 지금 기준 기록이 다르다')
    data = load_inputs(out, refs['old'], refs['new'])
    records = [r for cell in cells() for r in decompose_cell(data, cell)]
    counts = aggregate(records)
    og.write_dict_csv(out / 'decomposition.csv', records)
    write_summary_md(out / 'summary.md', records, counts, reproduction, refs, manifest)
    di.write_json(out / 'summary_manifest.json', dict(experiment=EXPERIMENT, decision=DECISION, created_utc=di.now(),
        run_manifest_sha256=di.sha256(out / MANIFEST), reproduction_sha256=di.sha256(rep_path), references=current,
        runs_csv_sha256={c: di.sha256(out / c / 'runs.csv') for c in NEW_CONDITIONS},
        decomposition_sha256=di.sha256(out / 'decomposition.csv'), summary_sha256=di.sha256(out / 'summary.md'),
        records=len(records)))
    print(f"분해 {len(records)}행 → {out / 'decomposition.csv'}, {out / 'summary.md'}")
    return records


def write_summary_md(path, records, counts, reproduction, refs, manifest):
    ms = lambda v: f'{v:+.3f}'  # noqa: E731
    ci = lambda r, p: f"{ms(r[p + '_mean_ms'])} [{ms(r[p + '_ci95_low_ms'])}, {ms(r[p + '_ci95_high_ms'])}]"  # noqa: E731
    mark = lambda r, p: '>0' if r[p + '_ci_above0'] else ('<0' if r[p + '_ci_below0'] else '')  # noqa: E731
    heads = sorted({i['git_head'] for i in manifest['invocations']})
    lines = [
        '# 4-1j DS-CTS 합류 분해 (결정 136) — 표만, 해석은 저자(결정 136)', '',
        f'혼합 {len(cells())}셀(4-1 셀 중 전원 VO 4셀 제외) × 기본 P-EDCA M4(`{CANDIDATE}`) × seed 4–8, 5 s, 80 MHz, BSS 1, ideal PHY.',
        f'칸: A = 옛 타이밍 + 합류(옛 4-1 기록 `{refs["old"].resolve()}`), B = 표준 + 합류 없음(새 4-1 기록 `{refs["new"].resolve()}`), '
        'C = 표준 + 합류(이 실행 `std_join/`), D = 옛 + 합류 없음(이 실행 `paper_nojoin/`). 끔(`nopedca_be3`)은 같은 타이밍의 4-1 기록.',
        'd_X(s) = 끔_{X의 타이밍}(s) − M4_X(s), 단위 ms(양수 = M4가 끔보다 낮다). 평균 [CI95], Student t n = 5(t = 2.776). '
        '`>0`/`<0` = CI 전체가 0보다 위/아래. 다중 비교 보정 없음.',
        '효과(seed 짝): 합류@표준 = d_C − d_B, 합류@옛 = d_A − d_D, 타이밍@합류 = d_A − d_C, 타이밍@합류없음 = d_D − d_B, '
        '상호작용 = (d_A − d_D) − (d_C − d_B). 전체 = d_A − d_B = 합류@표준 + 타이밍@합류 = 타이밍@합류없음 + 합류@옛(seed마다 수치 확인).',
        f"앵커 재현(seed {reproduction['seed']}): {reproduction['matched_rows']}/{reproduction['expected_rows']}행 일치, "
        f"exact_match = {reproduction['exact_match']}. 실행 커밋 {', '.join(heads)}.", '',
        '## 14셀 집계 — CI가 0보다 전부 위/아래인 셀 수', '',
        '| 지표 | ' + ' | '.join([f'd_{q}' for q in QUADRANTS] + [n for n, _l, _f in EFFECTS]) + ' |',
        '|---|' + '---|' * (len(QUADRANTS) + len(EFFECTS))]
    for metric in METRICS:
        cells_ = [counts[(metric, p)] for p in [f'd_{q}' for q in QUADRANTS] + [n for n, _l, _f in EFFECTS]]
        lines.append(f'| {metric} | ' + ' | '.join(f"{c['above']} / {c['below']}" for c in cells_) + ' |')
    lines += ['', '칸의 값은 "위 / 아래" 셀 수(14셀 중).', '']
    for metric in METRICS:
        rows = [r for r in records if r['metric'] == metric]
        lines += [f'## {metric} — 끔 − M4 (d_X, ms)', '',
                  '| STA/VO/B | 끔 표준 | 끔 옛 | d_A 옛+합류 | d_B 표준 | d_C 표준+합류 | d_D 옛 |',
                  '|---|---|---|---|---|---|---|']
        for r in rows:
            lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | {r['off_standard_mean_ms']:.3f} | "
                         f"{r['off_paper_mean_ms']:.3f} | " + ' | '.join(f"{ci(r, f'd_{q}')} {mark(r, f'd_{q}')}".rstrip()
                                                                          for q in QUADRANTS) + ' |')
        lines += ['', f'## {metric} — 효과 분해 (ms)', '',
                  '| STA/VO/B | ' + ' | '.join(label for _n, label, _f in EFFECTS) + ' |',
                  '|---|' + '---|' * len(EFFECTS)]
        for r in rows:
            lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | "
                         + ' | '.join(f'{ci(r, n)} {mark(r, n)}'.rstrip() for n, _l, _f in EFFECTS) + ' |')
        lines.append('')
    lines += ['## 기작 참고 — M4 평균(seed 4–8)', '',
              '| STA/VO/B | ' + ' | '.join(f'{k} {q}' for k in MECHANISM_KPIS for q in QUADRANTS) + ' |',
              '|---|' + '---|' * (len(MECHANISM_KPIS) * len(QUADRANTS))]
    for r in [r for r in records if r['metric'] == METRICS[0]]:
        vals = []
        for k in MECHANISM_KPIS:
            for q in QUADRANTS:
                v = r[f'm4_{q}_{k}_mean']
                vals.append(f'{v:.4f}' if k == 'collision_rate' else f'{v:.1f}')
        lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | " + ' | '.join(vals) + ' |')
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


# ======================================================================
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('action', choices=('anchor', 'run', 'summarize'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--old-ref', type=Path, default=DEFAULT_OLD_REF, help='옛 4-1 기록 폴더(13 µs + 합류, 읽기만)')
    parser.add_argument('--new-ref', type=Path, default=DEFAULT_NEW_REF, help='새 4-1 기록 폴더(표준 + 합류 없음, 읽기만)')
    parser.add_argument('--conditions', help=f'run: 쉼표 구분, 기본 {",".join(NEW_CONDITIONS)}; '
                        f'anchor: {",".join(ANCHOR_CONDITIONS)}의 부분집합(기본 둘 다)')
    parser.add_argument('--cells', help='쉼표 구분 셀 ID(기본 혼합 14셀)')
    parser.add_argument('--seeds', help='run: 예 4-8 또는 4,5(기본 4-8)')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-dirty', action='store_true', help='시험 전용 — 깨끗하지 않은 소스로 실행(manifest에 남고 summarize가 거부)')
    args = parser.parse_args(argv)
    if args.action == 'anchor':
        report = run_anchor(args.out, workers=args.workers, old_ref=args.old_ref, new_ref=args.new_ref,
                            cells_arg=args.cells, resume=args.resume, dry_run=args.dry_run, allow_dirty=args.allow_dirty,
                            conditions=args.conditions)
        # 0 = exact_match(56행 전부 일치), 2 = 비교한 행은 모두 일치하나 아직 56행이 아님, 1 = 불일치.
        if report is None or report['exact_match']:
            return 0
        return 2 if report['all_compared_match'] else 1
    if args.action == 'run':
        run_main(args.out, workers=args.workers, conditions=args.conditions, cells_arg=args.cells,
                 seeds_arg=args.seeds, resume=args.resume, dry_run=args.dry_run, allow_dirty=args.allow_dirty,
                 old_ref=args.old_ref, new_ref=args.new_ref)
        return 0
    summarize(args.out, old_ref=args.old_ref, new_ref=args.new_ref, allow_dirty=args.allow_dirty)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
