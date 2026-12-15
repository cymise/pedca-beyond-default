"""결정 124 — 기본 P-EDCA는 좋은 고정값인가: 사전 고정 정적 셀 재측정(BUG-17 뒤 코드).

무엇을 하나
-----------
결정 124(2026-11-20, 논문 B를 논문 A에 합친다)가 정한 실험이다. 논문 B의 VO 1–4대 그리드는 BUG-17(DS-CTS 슬롯 모델 수정)
전 수치라 본문에 쓰지 않고, 지금 코드로 다시 잰다. 실행 설계는 결정 20(`experiments/density_seed48.py`)과 같다 — 독립 seed 4–8,
80 MHz, 5 s, BSS 1개, ideal PHY, 설정에 파라미터를 박아 `Simulator.run()`(`oracle_grid.run_task`). 묻는 것(결정 124 행):

1. 기본 P-EDCA(D2.0 Table 37-1)가 P-EDCA 끔(일반 EDCA)보다 최악 VO STA 꼬리 지연을 낮추는가.
2. 재시도 묶음(PSRC 1→4, QSRC 2→1)의 이득이 QSRC·PSRC 중 어디서 오는가(2×2와 상호작용 대비).
3. 1144r1 표준 셀(VO = STA의 25 %)에서도 BUG-17 뒤 기본값보다 나은 고정값이 있는가.

결정 20의 다섯 후보는 옛 기록(`experiments/results/density_seed48/<셀>/runs.csv`, git 밖)과 같은 값이 나오는지 대조한다(`reproduce`).

셀 18개
--------
- 결정 20 밀도 축 15셀 = `density_seed48.cells()` 그대로(같은 순서): 4/4/160, 8/4/160, 12/4/160, 16 STA × VO {4, 8, 12, 16} ×
  VO MSDU {160, 1600, 16000}. 표기 `STA/VO/MSDU바이트`.
- 1144r1 표준 셀 3개(VO = STA의 25 %, 160 B): 4/1/160, 8/2/160, 12/3/160. VO 수는 `scenarios.intel_num_vo`의 표(0467r1 슬라이드 5)와
  같은 값을 **명시**한다(`num_vo`를 None으로 두지 않는다 — `oracle_grid.resolve_num_vo`가 명시값을 그대로 쓴다). 4 STA의 1대는 원문
  표에 행이 없어 우리가 25 % 규칙으로 채운 값이다(scenarios 독스트링). 16/4/160은 이미 15셀에 있다.

후보 8개 (이 순서로 고정)
--------------------------
| # | 표기 | 뜻 |
|---|---|---|
| 1 | `a2_cw7-7_ds0_p1_q2` | 기본값(D2.0 Table 37-1 = `PedcaConfig()`) |
| 2 | `a2_cw7-7_ds0_p4_q1` | 재시도 묶음(PSRC 1→4, QSRC 2→1) |
| 3 | `a2_cw3-7_ds0_p4_q1` | M6 |
| 4 | `a1_cw3-7_ds0_p4_q1` | M6 + P-EDCA AIFSN 1 |
| 5 | `a2_cw1-3_ds0_p4_q1` | M3 |
| 6 | `nopedca_be3` | P-EDCA 끔 — VO STA가 일반 EDCA만, BE AIFSN 3 |
| 7 | `a2_cw7-7_ds0_p1_q1` | QSRC만 바꿈(2→1) |
| 8 | `a2_cw7-7_ds0_p4_q2` | PSRC만 바꿈(1→4) |

1–5는 결정 20의 다섯(`density_seed48.LABELS`)과 같은 글자·같은 순서다. 7·8은 거친 그리드(`oracle_grid.coarse_grid`) 안이다.

P-EDCA 끔(`nopedca_be3`) — 메뉴 K = 15의 `OFF`와 같은 설정
---------------------------------------------------------
메뉴 K = 15의 끔 항목(`agent.menu.MENU_V2_BE_OFF`의 `OFF`, 결정 83)과 결정 72 대조의 `OFF+BE3`(`cwds_be_nopedca.py`)와 **같은 행동**을
쓴다. 행동 값은 메뉴에서 읽는다(`MENU_V2_BE_OFF[OFF]` = `{"all": ParamAction(EDCA BE 3), "ap": ParamAction(EDCA BE 3),
"pedca_members": "off"}`). 다른 후보와 같은 설정(`oracle_grid.build_config` — `intel_1144_config(pedca=True)` + 기본값 주입)으로
`Simulator`를 만든 **직후, `run()` 전(t = 0)** 에 env 범위 지정 행동 ⑥⑦과 같은 순서로 건다: 전 BSS 범위 `apply_params(all)` → AP마다
STA 범위 `apply_params(ap, sta_id=AP)` → non-AP STA 전원 `Simulator._set_pedca_membership(sta, False)`. 1 s 워밍업 뒤에 거는 결정 72·83
경로와 달리 결정 20처럼 에피소드 전체를 재므로 처음부터 끈다. t = 0 적용은 설정 단계 경로(`intel_1144_config(pedca=False)`,
`num_pedca=0`)와 지문까지 같다(`tests/test_default_inefficiency.py`가 고정). BE AIFSN 3 = `EdcaConfig()` 기본값(802.11 기본 EDCA 표,
`menu.BE_AIFSN_DEFAULT`) — 1144r1 설정의 STA·AP 값 그대로라 값은 바뀌지 않는다. P-EDCA 여섯 파라미터는 건드리지 않는다(멤버가 없어
쓰이지 않는다 — 결정 72·83과 같다).

끔 행의 **미정 칸**: P-EDCA 여섯 필드(`aifsn`…`qsrc_threshold`)·`cfg_sta_view`·`cfg_pedca_aifsn`은 끔에서 뜻이 없어 빈 칸(되읽으면
None)으로 쓴다 — 값을 지어내지 않는다. `cfg_num_pedca`(0)·`ds_transmitted`·`pedca_txops`는 실제로 센 값이고 끔에서 0이어야 한다
(아니면 그 실행이 실패한다). `grid` = `pedca_off`, `is_default` = False, `pedca_on` = False.

행 열(`RUN_COLUMNS`)
-------------------
`oracle_grid.RUN_COLUMNS`(결정 20의 열) + `pedca_on`·`cfg_be_aifsn_sta`·`cfg_be_aifsn_ap`(지문·벽시계 앞). P-EDCA 후보 행은
`oracle_grid.run_task`가 만든 행 **그대로**에 세 칸만 더한다(결정 20과 같은 실행 경로 — 재현 대조의 전제). BE AIFSN 두 칸은 P-EDCA
후보에서는 설정 값(실행 중 바꾸지 않는다), 끔에서는 행동을 건 뒤 STA·AP 실효 뷰에서 되읽은 값이다.

사전 고정 비교(후보 − 기준, seed 짝, Student t CI95 n = 5, t = 2.776)
---------------------------------------------------------------------
- 결정 20의 일곱 쌍(`density_seed48.PAIRS`, 같은 순서).
- `nopedca_be3 − 기본값`(질문 1), `a2_cw7-7_ds0_p1_q1 − 기본값`·`a2_cw7-7_ds0_p4_q2 − 기본값`(손잡이 하나씩),
  `묶음 − QSRC만`·`묶음 − PSRC만`(2×2의 나머지 두 변).
- 쌍마다 결정 20과 같은 통계·판정 재료(K1(i)(ii)·BE TXOP 합계 비용·VO 폐기·K2·K3, `analyze_cell`)를 낸다. 다중 비교 보정 없음 —
  명목 비교 수 12쌍 × 18셀 = 216(계획 `multiplicity`).
- 셀마다 2×2 상호작용 대비: seed마다 (묶음 − QSRC만) − (PSRC만 − 기본값)의 평균·CI95(p95·p99, `interaction_cell`).
- 새 seed에서 최선을 고르지 않는다. 판정 문장은 쓰지 않는다(표와 판정 재료만 — 해석은 저자 결정).

안전장치(결정 20에서 가져온 것)
-------------------------------
계획 `experiments/plans/default_inefficiency/plan.json`은 `make_plan()`과 바이트 단위 내용이 같아야 하고(`load_plan`), 실제 실행 전에
**HEAD에 커밋되어 있어야** 한다(`committed_plan`). 실행 소스(`pedca_sim/**/*.py` + 이 러너가 쓰는 experiments 파일) SHA256을 manifest에
고정하고 HEAD·실행 커밋과 같아야 한다. 셀마다 행 checkpoint(행 SHA256)·완료 CSV SHA, 재개(`--resume`), 실행 잠금, 셀 잠금,
메뉴 학습 프로세스 확인, `--dry-run`(실행 없이 벽시계 추정), `--cells`+`--run-manifest`로 호스트 분할, `merge`로 합치기,
`summarize`(18셀 전체가 든 manifest 필요), `reproduce`(결정 20 기록 대조).

명령은 experiments/README.md "기본 P-EDCA 비효율 재측정 (결정 124)".
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from experiments import density_crosscheck as dc  # noqa: E402
from experiments import density_judgment as dj  # noqa: E402
from experiments import density_seed48 as ds  # noqa: E402
from experiments import oracle_grid as og  # noqa: E402
from pedca_sim.agent.menu import BE_AIFSN_DEFAULT, MENU_V2_BE_OFF  # noqa: E402
from pedca_sim.harness.kpi import result_fingerprint  # noqa: E402
from pedca_sim.harness.report import mean_ci95  # noqa: E402
from pedca_sim.scenarios import intel_num_vo  # noqa: E402
from pedca_sim.simulator import Simulator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLAN = ROOT / 'experiments/plans/default_inefficiency/plan.json'
DEFAULT_OUT = ROOT / 'experiments/results/default_inefficiency'
#: 결정 20 원 기록(git 밖, 읽기만). 다른 위치면 `reproduce --reference`로 준다.
DEFAULT_REFERENCE = ds.DEFAULT_OUT

#: 결정 20과 같은 실행 설정(`density_seed48.execution_spec`): seed 4–8, 5 s, 80 MHz.
SEEDS = ds.SEEDS
EPISODE_US = 5_000_000
BANDWIDTH_MHZ = 80
METRIC = ds.METRIC
SECONDARY_METRIC = 'worst_vo_p99_us'

#: 메뉴 K = 15의 끔 항목(결정 83) — 이름 `OFF`, 표기 `nopedca_be3`(결정 72 대조 `OFF+BE3`와 같은 글자).
OFF_NAME = 'OFF'
OFF_INDEX = MENU_V2_BE_OFF.index_of(OFF_NAME)
OFF = MENU_V2_BE_OFF.labels[OFF_INDEX]
DEFAULT = og.DEFAULT_COMBO.label
BUNDLE, QSRC_ONLY, PSRC_ONLY = 'a2_cw7-7_ds0_p4_q1', 'a2_cw7-7_ds0_p1_q1', 'a2_cw7-7_ds0_p4_q2'
CANDIDATES = (*ds.LABELS, OFF, QSRC_ONLY, PSRC_ONLY)
PEDCA_CANDIDATES = tuple(label for label in CANDIDATES if label != OFF)
_COMBOS = {combo.label: combo for combo in og.coarse_grid()}

#: 사전 고정 비교쌍(후보, 기준). 앞 일곱 = 결정 20 그대로.
PAIRS = (*ds.PAIRS, (OFF, DEFAULT), (QSRC_ONLY, DEFAULT), (PSRC_ONLY, DEFAULT),
         (BUNDLE, QSRC_ONLY), (BUNDLE, PSRC_ONLY))
#: 1144r1 표준 셀(VO = STA의 25 %, 160 B). 16/4/160은 결정 20 15셀에 이미 있다.
STANDARD_CELLS = tuple((n, intel_num_vo(n), 160) for n in (4, 8, 12))
ROWS_PER_CELL = len(CANDIDATES) * len(SEEDS)

#: 행 열 — 결정 20 열 + 세 칸(지문·벽시계 앞).
EXTRA_COLUMNS = ('pedca_on', 'cfg_be_aifsn_sta', 'cfg_be_aifsn_ap')
RUN_COLUMNS = (*og.RUN_COLUMNS[:-2], *EXTRA_COLUMNS, *og.RUN_COLUMNS[-2:])
#: 끔에서 뜻이 없어 빈 칸으로 쓰는 열(되읽으면 None).
OFF_UNDEFINED_COLUMNS = (*og.PARAM_COLUMNS, 'cfg_sta_view', 'cfg_pedca_aifsn')
#: 재현 대조에서 빼는 열과 이유. 나머지 `oracle_grid.RUN_COLUMNS` 전부를 정확히 비교한다.
REPRODUCTION_EXCLUDED = {
    'wall_s': '실행마다 잰 벽시계(time.perf_counter) — 호스트·동시 부하에 따라 달라지고 시뮬레이션 궤적과 무관하다',
}
REPRODUCTION_COLUMNS = tuple(c for c in og.RUN_COLUMNS if c not in REPRODUCTION_EXCLUDED)


# ======================================================================
# 사전 고정 설계
# ======================================================================
def cells():
    """결정 20 15셀(같은 순서) + 1144r1 표준 셀 3개."""
    return [*ds.cells(), *(dict(cell_id=f'n{n}_vo{v}_msdu{m}', num_sta=n, num_vo=v, vo_msdu_bytes=m)
                            for n, v, m in STANDARD_CELLS)]


def decision20_cell_ids():
    return [cell['cell_id'] for cell in ds.cells()]


def cell_by_id(cell_id):
    for cell in cells():
        if cell['cell_id'] == cell_id:
            return cell
    raise ValueError(f'계획에 없는 셀 ID: {cell_id}')


def normalize_cell_ids(cell_ids=None):
    """`--cells` 정규화 — 계획 순서로, 중복·미지 ID 거부(결정 20과 같은 규칙)."""
    available = [cell['cell_id'] for cell in cells()]
    if cell_ids is None:
        return available
    if isinstance(cell_ids, str):
        cell_ids = [item.strip() for item in cell_ids.split(',')]
    requested = list(cell_ids)
    if not requested or any(not isinstance(item, str) or not item for item in requested):
        raise ValueError('--cells에는 하나 이상의 셀 ID가 필요하다')
    if len(requested) != len(set(requested)):
        raise ValueError('--cells에 중복 셀 ID가 있다')
    unknown = sorted(set(requested) - set(available))
    if unknown:
        raise ValueError(f'계획에 없는 셀 ID: {unknown}')
    chosen = set(requested)
    return [cell_id for cell_id in available if cell_id in chosen]


def candidate_definitions():
    out = []
    notes = {DEFAULT: 'D2.0 Table 37-1 기본값(PedcaConfig())', BUNDLE: '재시도 묶음: PSRC 1→4, QSRC 2→1',
             'a2_cw3-7_ds0_p4_q1': 'M6', 'a1_cw3-7_ds0_p4_q1': 'M6 + P-EDCA AIFSN 1', 'a2_cw1-3_ds0_p4_q1': 'M3',
             QSRC_ONLY: 'QSRC만 2→1', PSRC_ONLY: 'PSRC만 1→4'}
    for label in CANDIDATES:
        if label == OFF:
            out.append(dict(label=OFF, kind='pedca_off', pedca_fields=None, edca_be_aifsn=BE_AIFSN_DEFAULT,
                note='P-EDCA 끔: non-AP STA 전원 P-EDCA 멤버십 끔, 일반 EDCA BE AIFSN 3(STA·AP)',
                same_as='agent.menu.MENU_V2_BE_OFF OFF(결정 83) = cwds_be_nopedca OFF+BE3(결정 72)',
                applied='t=0(Simulator 생성 직후, run 전): 전 BSS apply_params(EDCA BE 3) → AP STA 범위 apply_params(EDCA BE 3) '
                        '→ non-AP STA 전원 _set_pedca_membership(False); 기반 설정은 다른 후보와 같은 build_config(기본값)',
                undefined_columns=list(OFF_UNDEFINED_COLUMNS)))
        else:
            out.append(dict(label=label, kind='pedca', pedca_fields=_COMBOS[label].pedca_fields(),
                            edca_be_aifsn=BE_AIFSN_DEFAULT, note=notes[label]))
    return out


def make_plan():
    """호스트·결과 경로와 독립된 사전 고정 연구 설계(결정 124)."""
    criteria = ds.make_plan()['criteria']
    return dict(format=1, experiment='default_inefficiency', decision='DECISIONS.md 결정 124 (2026-11-20)',
        basis='결정 20(experiments/density_seed48.py, plans/density_seed48/plan.json)과 같은 실행 설정',
        candidate_labels=list(CANDIDATES), candidates=candidate_definitions(),
        seeds=list(SEEDS), episode_us=EPISODE_US, bandwidth_mhz=BANDWIDTH_MHZ, num_bss=1, phy_model='ideal',
        scenario='scenarios.intel_1144_config(num_sta, vo_msdu_bytes, pedca=True, num_vo=명시) + oracle_grid.inject_pedca',
        cells=cells(), run_count=len(cells()) * ROWS_PER_CELL,
        comparisons=[dict(candidate=a, reference=b) for a, b in PAIRS],
        interaction=dict(definition=f'({BUNDLE} − {QSRC_ONLY}) − ({PSRC_ONLY} − {DEFAULT})',
            meaning='QSRC 1에서의 PSRC 1→4 효과 − QSRC 2에서의 PSRC 1→4 효과',
            paired='seed마다 계산한 대비의 평균·CI95', metrics=[METRIC, SECONDARY_METRIC]),
        metric=METRIC, secondary_metric=SECONDARY_METRIC,
        confidence=dict(method='paired seed Student-t CI95', n=5, t=2.776),
        multiplicity=dict(nominal_pair_cell_comparisons=len(PAIRS) * len(cells()),
            interaction_contrasts=len(cells()),
            adjustment=f'없음; 비교쌍 {len(PAIRS)}개 × 셀 {len(cells())}개, 개별 CI95(결정 20과 같음)'),
        selection='새 seed에서 최선을 고르지 않는다; 사전 고정 비교쌍별 증거만 보고',
        criteria=criteria,
        reproduction=dict(reference='결정 20 runs.csv(experiments/results/density_seed48/<cell_id>/runs.csv, git 밖)',
            candidates=list(ds.LABELS), cells=decision20_cell_ids(), seeds=list(SEEDS),
            compared_columns=list(REPRODUCTION_COLUMNS), excluded_columns=dict(REPRODUCTION_EXCLUDED),
            rule='정확히 같음(float도 repr 왕복값 그대로, NaN은 NaN끼리 같음)'))


def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding='utf-8'))
    if plan != make_plan():
        raise ValueError('plan.json이 결정 124의 사전 고정 설계와 다르다')
    return plan


# ======================================================================
# 계보·소스 고정(결정 20과 같은 규칙, 이 모듈의 ROOT·git으로)
# ======================================================================
sha256 = ds.sha256
write_json = ds.write_json
validate_manifest_name = ds.validate_manifest_name
now = ds.now
pct = ds.pct


def row_sha256(row):
    payload = json.dumps({key: row[key] for key in RUN_COLUMNS}, sort_keys=True,
        separators=(',', ':'), ensure_ascii=False, allow_nan=True).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def row_checkpoint_key(row):
    return f"{row['combo']}|{row['seed']}"


def validate_row_checkpoints(record, rows, path):
    checkpoints = record.get('row_checkpoints')
    if not isinstance(checkpoints, dict):
        raise ValueError(f'{path}: row checkpoint 기록 누락')
    actual = {row_checkpoint_key(row): row_sha256(row) for row in rows}
    if checkpoints != actual:
        raise ValueError(f'{path}: 행 checkpoint 불일치(고아 행/변조/누락); 수동 검토 전 재개하지 않는다')


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout


def committed_plan(path):
    """계획 바이트가 HEAD에 커밋되어 있어야 실제 실행할 수 있다(약화 금지)."""
    path = Path(path).resolve()
    relative = path.relative_to(ROOT).as_posix()
    try:
        committed = git('show', f'HEAD:{relative}')
    except subprocess.CalledProcessError as exc:
        raise ValueError('plan.json을 실행 전에 커밋해야 한다(HEAD에 없음)') from exc
    if committed != path.read_bytes():
        raise ValueError('plan.json을 실행 전에 커밋해야 한다')
    return git('rev-parse', 'HEAD').decode().strip()


SOURCE_EXPERIMENTS = ('oracle_grid.py', 'density_judgment.py', 'density_crosscheck.py', 'density_seed48.py',
                      'default_inefficiency.py')


def source_hashes():
    paths = sorted((ROOT / 'pedca_sim').rglob('*.py'))
    paths += [ROOT / 'experiments' / name for name in SOURCE_EXPERIMENTS]
    return {p.relative_to(ROOT).as_posix(): sha256(p) for p in paths}


def committed_sources(sources):
    for name, digest in sources.items():
        try:
            committed = git('show', f'HEAD:{name}')
        except subprocess.CalledProcessError as exc:
            raise ValueError(f'실행 소스가 HEAD에 없다: {name}; 먼저 커밋해야 한다') from exc
        if hashlib.sha256(committed).hexdigest() != digest:
            raise ValueError(f'실행 소스가 HEAD와 다르다: {name}; 먼저 커밋해야 한다')


def validate_execution_commit(execution_sha, plan_path, sources):
    """manifest SHA가 계획·모든 실행 소스의 실제 git tree와 일치해야 한다."""
    if not re.fullmatch(r'[0-9a-f]{40}', str(execution_sha)):
        raise ValueError('manifest 실행 git SHA 형식 불일치')
    paths = dict(sources)
    plan_path = Path(plan_path).resolve()
    paths[plan_path.relative_to(ROOT).as_posix()] = sha256(plan_path)
    for name, digest in paths.items():
        try:
            committed = git('show', f'{execution_sha}:{name}')
        except subprocess.CalledProcessError as exc:
            raise ValueError(f'manifest 실행 git SHA에서 경로를 읽을 수 없다: {name}') from exc
        if hashlib.sha256(committed).hexdigest() != digest:
            raise ValueError(f'manifest 실행 git SHA의 계획/소스와 기록 SHA가 다르다: {name}')


def check_sources(expected):
    if source_hashes() != expected:
        raise ValueError('실행 소스가 최초 manifest와 다르다; 섞어서 재개하지 않는다')


# ======================================================================
# 실행
# ======================================================================
@dataclass(frozen=True)
class Task:
    """행 하나가 될 실행(프로세스 풀 pickle을 위해 모듈 최상위)."""

    candidate: str
    num_sta: int
    num_vo: int
    seed: int
    vo_msdu_bytes: int

    @property
    def key(self):
        return (self.candidate, self.seed)


def plan_cell_tasks(cell, *, candidates=CANDIDATES, seeds=SEEDS, done=()):
    """한 셀의 남은 실행(후보 순서 → seed 순서)."""
    skip = set(done)
    unknown = [label for label in candidates if label not in CANDIDATES]
    if unknown:
        raise ValueError(f'계획 밖 후보: {unknown}')
    return [Task(label, cell['num_sta'], cell['num_vo'], seed, cell['vo_msdu_bytes'])
            for label in candidates for seed in seeds if (label, seed) not in skip]


def oracle_task(task):
    """P-EDCA 후보 → 결정 20과 같은 `oracle_grid.Task`(grid 'coarse', 80 MHz, num_vo 명시)."""
    return og.Task(_COMBOS[task.candidate], task.num_sta, task.seed, EPISODE_US, task.vo_msdu_bytes,
                   'coarse', BANDWIDTH_MHZ, task.num_vo)


def apply_off(sim):
    """메뉴 K = 15 끔 항목의 범위 지정 행동을 env ⑥⑦ 순서로 건다("all" → "ap" → 멤버십 "off")."""
    action = MENU_V2_BE_OFF[OFF_INDEX]
    if set(action) != {'all', 'ap', 'pedca_members'} or action['pedca_members'] != 'off':
        raise RuntimeError(f'메뉴 끔 항목의 행동 모양이 예상과 다르다: {action!r}')
    sim.apply_params(action['all'])
    for sta in sim.stations:
        if sta.is_ap:
            sim.apply_params(action['ap'], sta_id=sta.id)
    for sta in sim.stations:
        if not sta.is_ap and sta.pedca_enabled:
            sim._set_pedca_membership(sta, False)


def be_aifsn_views(sim):
    """non-AP STA·AP 실효 EDCA 뷰의 BE AIFSN — 각 집합 안에서 하나여야 한다."""
    sta = {s.edca_params.aifsn['BE'] for s in sim.stations if not s.is_ap}
    ap = {s.edca_params.aifsn['BE'] for s in sim.stations if s.is_ap}
    if len(sta) != 1 or len(ap) != 1:
        raise RuntimeError(f'BE AIFSN 뷰가 STA마다 다르다: STA {sorted(sta)}, AP {sorted(ap)}')
    return sta.pop(), ap.pop()


def run_off_task(task):
    """P-EDCA 끔 실행 하나 → 행. 결정 20 행과 같은 KPI·지문 경로(`oracle_kpi`·`result_fingerprint`)."""
    started = time.perf_counter()
    cfg = og.build_config(og.DEFAULT_COMBO, task.num_sta, task.seed, episode_us=EPISODE_US,
        vo_msdu_bytes=task.vo_msdu_bytes, bandwidth_mhz=BANDWIDTH_MHZ, num_vo=task.num_vo)
    sim = Simulator(cfg)
    _, members_before = og.read_sta_views(sim)
    actual_vo = sum(s.vo_enabled for s in sim.non_ap_stations)
    if members_before != task.num_vo or actual_vo != task.num_vo:
        raise RuntimeError(f'num_vo가 설정에 닿지 않았다: 기대 {task.num_vo}, VO {actual_vo}, 멤버 {members_before}')
    if sim.cfg.phy.bandwidth_mhz != BANDWIDTH_MHZ:
        raise RuntimeError(f'대역폭이 설정에 닿지 않았다: {sim.cfg.phy.bandwidth_mhz} MHz')
    apply_off(sim)
    members = sum(1 for s in sim.stations if s.pedca_enabled)
    be_sta, be_ap = be_aifsn_views(sim)
    if members != 0 or (be_sta, be_ap) != (BE_AIFSN_DEFAULT, BE_AIFSN_DEFAULT):
        raise RuntimeError(f'끔이 닿지 않았다: 멤버 {members}, BE AIFSN STA {be_sta} AP {be_ap}')
    result = sim.run()
    if any(s.pedca_enabled for s in sim.stations) or be_aifsn_views(sim) != (be_sta, be_ap):
        raise RuntimeError('실행 중 끔 상태가 바뀌었다')
    summary = result.config_summary
    kpi = og.oracle_kpi(result)
    if kpi['ds_transmitted'] != 0 or kpi['pedca_txops'] != 0:
        raise RuntimeError(f"끔인데 P-EDCA 활동이 있다: DS-CTS {kpi['ds_transmitted']}, P-EDCA TXOP {kpi['pedca_txops']}")
    row = dict(combo=OFF, num_sta=task.num_sta, seed=task.seed,
        **{name: None for name in og.PARAM_COLUMNS}, is_default=False, grid='pedca_off',
        num_vo=summary['num_vo'][0], episode_us=EPISODE_US, vo_msdu_bytes=task.vo_msdu_bytes,
        bandwidth_mhz=sim.cfg.phy.bandwidth_mhz, cfg_sta_view=None, cfg_pedca_aifsn=None,
        cfg_num_pedca=members, cfg_ap_edca_cwmax_be=summary['ap_edca_params'][0]['cwmax']['BE'],
        **kpi, pedca_on=False, cfg_be_aifsn_sta=be_sta, cfg_be_aifsn_ap=be_ap,
        fingerprint=result_fingerprint(result))
    row['wall_s'] = time.perf_counter() - started
    if tuple(row) != RUN_COLUMNS:
        raise RuntimeError('끔 행의 열 순서가 RUN_COLUMNS와 다르다')
    return row


def run_task(task):
    """후보 하나 → 행. P-EDCA 후보는 `oracle_grid.run_task` 행 그대로 + 세 칸, 끔은 `run_off_task`."""
    if task.candidate == OFF:
        return run_off_task(task)
    if task.candidate not in PEDCA_CANDIDATES:
        raise ValueError(f'계획 밖 후보: {task.candidate}')
    base = og.run_task(oracle_task(task))
    # P-EDCA 후보는 BE AIFSN을 실행 중 바꾸지 않는다 — 설정 값이 실효 값이다.
    cfg = og.build_config(_COMBOS[task.candidate], task.num_sta, task.seed, episode_us=EPISODE_US,
        vo_msdu_bytes=task.vo_msdu_bytes, bandwidth_mhz=BANDWIDTH_MHZ, num_vo=task.num_vo)
    extra = dict(pedca_on=True, cfg_be_aifsn_sta=cfg.bss[0].edca.aifsn['BE'],
                 cfg_be_aifsn_ap=cfg.bss[0].ap_edca.aifsn['BE'])
    row = {column: (extra[column] if column in extra else base[column]) for column in RUN_COLUMNS}
    return row


def execute(tasks, workers, on_row):
    """`oracle_grid.execute`와 같은 형태 — 워커 1이면 현재 프로세스, 아니면 프로세스 풀. 실패하면 남은 작업 취소."""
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


def execution_spec(cell, out, workers):
    """실제 직접 실행 함수와 고정 인자를 기록한다(CLI 명령을 가장하지 않는다)."""
    return dict(function='experiments.default_inefficiency.execute',
        worker='experiments.default_inefficiency.run_task',
        pedca_worker='experiments.oracle_grid.run_task', off_worker='experiments.default_inefficiency.run_off_task',
        grid='coarse', candidate_labels=list(CANDIDATES), num_sta=cell['num_sta'], num_vo=cell['num_vo'],
        seeds=list(SEEDS), episode_us=EPISODE_US, vo_msdu_bytes=cell['vo_msdu_bytes'],
        bandwidth_mhz=BANDWIDTH_MHZ, workers=workers, runs_csv=str(Path(out) / 'runs.csv'))


def estimate(selected_cells, workers):
    """벽시계 추정(s) — `oracle_grid.task_cost_s` 모형(12 workers 실측 직선, 그 상수의 주석). 셀은 차례로 돈다.

    `ideal_s` = 셀마다 실행 비용 합 / workers. `rounds_s` = 셀마다 ceil(행 수 / workers) 라운드 × 실행 비용(셀 안 꼬리 포함).
    """
    ideal = rounds = 0.0
    per_cell = {}
    for cell in selected_cells:
        cost = og.task_cost_s(cell['num_sta'], EPISODE_US)
        n_workers = max(1, min(workers, ROWS_PER_CELL))
        cell_ideal = cost * ROWS_PER_CELL / n_workers
        cell_rounds = cost * math.ceil(ROWS_PER_CELL / n_workers)
        per_cell[cell['cell_id']] = dict(run_cost_s=cost, ideal_s=cell_ideal, rounds_s=cell_rounds)
        ideal += cell_ideal
        rounds += cell_rounds
    return dict(model='oracle_grid.task_cost_s: (5.8 + 1.375 × STA) s / 시뮬레이션 1 s, 12 workers 실측 직선',
                workers=workers, ideal_s=ideal, rounds_s=rounds, ideal_h=ideal / 3600, rounds_h=rounds / 3600,
                per_cell=per_cell)


# ======================================================================
# runs.csv
# ======================================================================
_EXTRA_INT = {'cfg_be_aifsn_sta', 'cfg_be_aifsn_ap'}
_BOOL = {*og._BOOL_COLUMNS, 'pedca_on'}


def parse_row(raw):
    """CSV 한 행을 타입대로(`oracle_grid._parse_row`와 같은 규칙 + 끔 행의 미정 빈 칸). 깨졌으면 None."""
    try:
        if raw.get(None) is not None:
            return None
        off = raw.get('combo') == OFF
        row = {}
        for col in RUN_COLUMNS:
            value = raw.get(col)
            if value is None:
                return None
            if off and col in OFF_UNDEFINED_COLUMNS:
                if value != '':
                    return None
                row[col] = None
            elif col in og._STR_COLUMNS:
                if not value:
                    return None
                row[col] = value
            elif col in _BOOL:
                if value not in ('True', 'False'):
                    return None
                row[col] = value == 'True'
            elif col in og._INT_COLUMNS or col in _EXTRA_INT:
                row[col] = int(value)
            elif col == 'worst_vo_sta':
                row[col] = int(value) if value else None
            else:
                row[col] = og._number(value)
        if not off and row['combo'] != og.Combo(**{c: row[c] for c in og.PARAM_COLUMNS}).label:
            return None
        return row
    except (ValueError, TypeError):
        return None


def load_runs(path):
    """runs.csv → (유효한 행, 버린 행 수). 헤더가 `RUN_COLUMNS`와 다르면 ValueError."""
    with Path(path).open(newline='', encoding='utf-8') as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RUN_COLUMNS:
            raise ValueError(f'{path}: CSV 헤더 불일치')
        rows, bad = [], 0
        for raw in reader:
            row = parse_row(raw)
            if row is None:
                bad += 1
            else:
                rows.append(row)
    return rows, bad


def write_runs(path, rows):
    tmp = Path(path).with_name(Path(path).name + '.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(RUN_COLUMNS)
        for row in rows:
            writer.writerow([og._format(row[c]) for c in RUN_COLUMNS])
    os.replace(tmp, path)


def append_run(path, row):
    """한 행을 덧붙이고 디스크까지 내린다(`oracle_grid.append_run`과 같은 규칙, 이 러너의 열)."""
    path = Path(path)
    new = not path.exists()
    with path.open('a', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(RUN_COLUMNS)
        writer.writerow([og._format(row[c]) for c in RUN_COLUMNS])
        handle.flush()
        os.fsync(handle.fileno())


def validate_row(r, cell, context):
    """행 하나의 설정 되읽기·KPI 조건(결정 20 `read_rows`의 조건 + 끔 행 조건)."""
    common = (cell['num_sta'], cell['num_vo'], EPISODE_US, cell['vo_msdu_bytes'], BANDWIDTH_MHZ, 63,
              BE_AIFSN_DEFAULT, BE_AIFSN_DEFAULT)
    actual = tuple(r[k] for k in ('num_sta', 'num_vo', 'episode_us', 'vo_msdu_bytes', 'bandwidth_mhz',
                                  'cfg_ap_edca_cwmax_be', 'cfg_be_aifsn_sta', 'cfg_be_aifsn_ap'))
    if actual != common:
        raise ValueError(f'{context}: 설정 되읽기 불일치 {actual} != {common}')
    if r['combo'] == OFF:
        if (r['pedca_on'] is not False or r['grid'] != 'pedca_off' or r['is_default'] is not False
                or r['cfg_num_pedca'] != 0 or any(r[c] is not None for c in OFF_UNDEFINED_COLUMNS)):
            raise ValueError(f'{context}: 끔 행 설정 불일치')
        if r['ds_transmitted'] != 0 or r['pedca_txops'] != 0:
            raise ValueError(f'{context}: 끔 행에 DS-CTS/P-EDCA TXOP이 있다')
    else:
        combo = og.Combo(**{k: r[k] for k in og.PARAM_COLUMNS})
        if (r['pedca_on'] is not True or combo.label != r['combo'] or r['cfg_sta_view'] != combo.label
                or r['cfg_pedca_aifsn'] != combo.aifsn or r['cfg_num_pedca'] != cell['num_vo']
                or r['grid'] != 'coarse' or r['is_default'] != (combo == og.DEFAULT_COMBO)):
            raise ValueError(f'{context}: 설정/파라미터 되읽기 불일치')
    dj.validate_kpi_values(r, context)
    if r[METRIC] <= 0 or not math.isfinite(r['wall_s']) or r['wall_s'] < 0:
        raise ValueError(f'{context}: {METRIC} 양수 조건 또는 wall_s 불일치')
    count_keys = ('be_txops', 'be_txops_sta', 'be_txops_ap', 'drops_retry', 'drops_lifetime',
                  'vo_drops_retry', 'vo_drops_lifetime', 'ds_transmitted', 'pedca_txops')
    if any(r[key] < 0 for key in count_keys):
        raise ValueError(f'{context}: count KPI가 음수다')
    if not math.isclose(r['be_txops'], r['be_txops_sta'] + r['be_txops_ap'], rel_tol=0.0, abs_tol=1e-9):
        raise ValueError(f'{context}: BE TXOP 합계와 STA/AP 합계가 다르다')
    if len(r['fingerprint']) != 64 or any(c not in '0123456789abcdef' for c in r['fingerprint']):
        raise ValueError(f'{context}: fingerprint 형식 불일치')


def read_rows(path, cell, *, complete):
    """손상·중복·설정 혼합을 버리지 않고 거부한다. 재개 시 부분 집합만 허용한다."""
    rows, bad = load_runs(path)
    if bad:
        raise ValueError(f'{path}: 손상 행 {bad}개')
    expected_keys = {(a, s) for a in CANDIDATES for s in SEEDS}
    keys = [(r['combo'], r['seed']) for r in rows]
    if len(keys) != len(set(keys)) or not set(keys) <= expected_keys:
        raise ValueError(f'{path}: 중복 또는 계획 밖 행')
    for r in rows:
        validate_row(r, cell, str(path))
    if complete and set(keys) != expected_keys:
        raise ValueError(f'{path}: 후보×seed 누락 {len(expected_keys - set(keys))}행')
    return rows


def validate_manifest(manifest, plan_path, sources, *, selected_cells=None):
    if (manifest.get('format') != 1 or manifest.get('experiment') != 'default_inefficiency'
            or manifest.get('plan_sha256') != sha256(plan_path) or manifest.get('source_sha256') != sources):
        raise ValueError('manifest의 계획·실행 소스·실험 이름 불일치')
    if (not isinstance(manifest.get('execution_git_sha'), str) or
            not re.fullmatch(r'[0-9a-f]{40}', manifest['execution_git_sha']) or
            not isinstance(sources, dict) or not sources or
            any(not isinstance(v, str) or not re.fullmatch(r'[0-9a-f]{64}', v) for v in sources.values())):
        raise ValueError('manifest 실행 git SHA/소스 SHA 형식 불일치')
    validate_execution_commit(manifest['execution_git_sha'], plan_path, sources)
    records = manifest.get('cells')
    selected = manifest.get('selected_cells')
    if (not isinstance(selected, list) or selected != normalize_cell_ids(selected) or
            not isinstance(records, dict) or not set(records) <= set(selected)):
        raise ValueError('manifest 셀 목록/선택 범위 불일치')
    if selected_cells is not None and selected != normalize_cell_ids(selected_cells):
        raise ValueError('기존 manifest와 요청 --cells 범위가 다르다')


def validate_completed(record, path):
    """완료 판정은 rc0·40행·정상 SHA를 모두 요구한다."""
    if (record.get('status') != 'completed' or record.get('returncode') != 0 or
            record.get('rows') != ROWS_PER_CELL or not isinstance(record.get('csv_sha256'), str) or
            not re.fullmatch(r'[0-9a-f]{64}', record['csv_sha256']) or
            not Path(path).is_file() or record['csv_sha256'] != sha256(path)):
        raise ValueError('완료 기록의 returncode/행 수/CSV SHA 불일치')


def _preflight_cell(cell, record, path):
    if path.exists():
        if record is None:
            raise ValueError(f"{cell['cell_id']}: 시도 기록 없는 CSV")
        rows = read_rows(path, cell, complete=record.get('status') == 'completed')
        validate_row_checkpoints(record, rows, path)
        if record.get('status') == 'completed':
            validate_completed(record, path)
        return rows
    if record is not None and (record.get('status') == 'completed' or record.get('row_checkpoints')):
        raise ValueError(f"{cell['cell_id']}: 기록된 행 checkpoint가 있는데 CSV가 누락됐다")
    return []


def run_plan(plan_path, out, workers, *, resume=False, dry_run=False, cell_ids=None,
             manifest_name='run_manifest.json'):
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    selected = normalize_cell_ids(cell_ids)
    manifest_name = validate_manifest_name(manifest_name)
    selected_cells = [cell for cell in cells() if cell['cell_id'] in selected]
    if workers < 1:
        raise ValueError('workers는 양의 정수여야 한다')
    if dry_run:
        print(json.dumps(dict(run_count=len(selected_cells) * ROWS_PER_CELL, cells=len(selected_cells),
            selected_cells=selected, candidates=list(CANDIDATES), comparisons=len(PAIRS), workers=workers,
            wall_estimate=estimate(selected_cells, workers),
            executions=[execution_spec(c, out / c['cell_id'], workers) for c in selected_cells]),
            ensure_ascii=False, indent=2))
        return
    execution_sha = committed_plan(plan_path)
    out.mkdir(parents=True, exist_ok=True)
    lock = out / f'.{manifest_name}.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ValueError(f'동시 실행 잠금 존재: {lock}; 실행 중인 프로세스를 확인해야 한다') from exc
    try:
        os.write(fd, f'{socket.gethostname()} {os.getpid()}\n'.encode())
        os.close(fd)
        manifest_path = out / manifest_name
        sources = source_hashes()
        committed_sources(sources)
        if manifest_path.exists():
            if not resume:
                raise ValueError('기존 결과는 --resume으로만 재개한다')
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            validate_manifest(manifest, plan_path, sources, selected_cells=selected)
        else:
            if any((out / c['cell_id'] / 'runs.csv').exists() for c in selected_cells):
                raise ValueError('manifest 없는 CSV를 새 실행으로 인정하지 않는다')
            validate_execution_commit(execution_sha, plan_path, sources)
            manifest = dict(format=1, experiment='default_inefficiency', plan_sha256=sha256(plan_path),
                source_sha256=sources, execution_git_sha=execution_sha, started_utc=now(),
                host=socket.gethostname(), hosts=[socket.gethostname()], selected_cells=selected,
                platform=platform.platform(), python=sys.version, cells={})
            write_json(manifest_path, manifest)
        # 손상된 뒤 셀이 발견되기 전에 앞 셀을 실행하지 않도록 전체 결과를 먼저 검사한다.
        for cell in selected_cells:
            _preflight_cell(cell, manifest['cells'].get(cell['cell_id']), out / cell['cell_id'] / 'runs.csv')
        for cell in selected_cells:
            check_sources(sources)
            cell_id = cell['cell_id']
            path = out / cell_id / 'runs.csv'
            record = manifest['cells'].get(cell_id)
            _preflight_cell(cell, record, path)
            if record is not None and record.get('status') == 'completed':
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            history = [] if record is None else [*record.get('attempts', []),
                {k: v for k, v in record.items() if k != 'attempts'}]
            row_checkpoints = {} if record is None else dict(record.get('row_checkpoints', {}))
            record = dict(status='running', started_utc=now(), execution=execution_spec(cell, path.parent, workers),
                          row_checkpoints=row_checkpoints, attempts=history)
            manifest['cells'][cell_id] = record
            write_json(manifest_path, manifest)
            cell_locks = out / '.cell_locks'
            cell_locks.mkdir(exist_ok=True)
            cell_lock = cell_locks / f'{cell_id}.lock'
            try:
                cell_fd = os.open(cell_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError as exc:
                raise ValueError(f'{cell_id}: 다른 manifest가 이미 실행 중이다') from exc
            os.write(cell_fd, f'{socket.gethostname()} {os.getpid()}\n'.encode())
            os.close(cell_fd)
            started = time.perf_counter()
            try:
                # 잠금 대기 사이 다른 실행이 행을 썼다면 오래된 done 집합으로 재실행하지 않는다.
                existing = read_rows(path, cell, complete=False) if path.exists() else []
                validate_row_checkpoints(record, existing, path)
                tasks = plan_cell_tasks(cell, done={(row['combo'], row['seed']) for row in existing})
                print(f'{now()} 시작 {cell_id}: 남은 {len(tasks)}개 직접 실행', flush=True)
                busy = dc.menu_processes()
                if busy:
                    raise RuntimeError('메뉴 학습/평가 프로세스 실행 중: ' + '; '.join(busy))

                def persist_row(task, row):
                    append_run(path, row)
                    record['row_checkpoints'][row_checkpoint_key(row)] = row_sha256(row)
                    write_json(manifest_path, manifest)

                execute(tasks, workers, persist_row)
                record.update(finished_utc=now(), wall_s=time.perf_counter() - started, returncode=0)
                check_sources(sources)
                rows = read_rows(path, cell, complete=True)
                validate_row_checkpoints(record, rows, path)
                record.update(status='completed', csv_sha256=sha256(path), rows=len(rows))
                write_json(manifest_path, manifest)
                print(f'{now()} 완료 {cell_id}: {len(rows)}행', flush=True)
            except BaseException:
                record.update(finished_utc=now(), wall_s=time.perf_counter() - started, status='failed')
                write_json(manifest_path, manifest)
                raise
            finally:
                cell_lock.unlink(missing_ok=True)
        manifest['completed_utc'] = now()
        write_json(manifest_path, manifest)
    finally:
        lock.unlink(missing_ok=True)


def merge_manifests(plan_path, out, manifest_paths):
    """분할 실행 manifest와 셀 CSV를 검증하고 전체 18셀 receipt를 만든다(결정 20 `merge_manifests`와 같은 규칙)."""
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    if len(manifest_paths) < 2:
        raise ValueError('두 개 이상의 source manifest가 필요하다')
    paths = [ds.resolve_source_manifest(path) for path in manifest_paths]
    if len(set(paths)) != len(paths):
        raise ValueError('source manifest 경로가 중복됐다')
    sources = source_hashes()
    expected_plan_sha = sha256(plan_path)
    expected_ids = normalize_cell_ids()
    merged_cells, receipts, hosts, staged, started = {}, [], [], [], []
    first = None
    for manifest_path in paths:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        validate_manifest(manifest, plan_path, sources)
        if manifest['plan_sha256'] != expected_plan_sha:
            raise ValueError(f'{manifest_path}: plan SHA 불일치')
        if first is None:
            first = manifest
        elif (manifest['execution_git_sha'] != first['execution_git_sha'] or
              manifest['source_sha256'] != first['source_sha256']):
            raise ValueError('분할 manifest 간 실행 commit/source/plan 계보가 다르다')
        selected = manifest['selected_cells']
        if set(manifest['cells']) != set(selected):
            raise ValueError(f'{manifest_path}: 선택한 셀 전부의 기록이 없다')
        overlap = set(merged_cells) & set(selected)
        if overlap:
            raise ValueError(f'분할 셀 범위 중복: {sorted(overlap)}')
        host_list = manifest.get('hosts') or [manifest.get('host', 'unknown')]
        hosts.extend(host for host in host_list if host not in hosts)
        started.append(manifest.get('started_utc', ''))
        receipts.append(dict(path=str(manifest_path), sha256=sha256(manifest_path),
            host=manifest.get('host', 'unknown'), hosts=host_list, selected_cells=selected))
        for cell_id in selected:
            cell = cell_by_id(cell_id)
            record = manifest['cells'][cell_id]
            source_csv = Path(record.get('execution', {}).get('runs_csv', ''))
            if not source_csv.is_file():
                source_csv = manifest_path.parent / cell_id / 'runs.csv'
            validate_completed(record, source_csv)
            rows = read_rows(source_csv, cell, complete=True)
            validate_row_checkpoints(record, rows, source_csv)
            dest_csv = out / cell_id / 'runs.csv'
            if dest_csv.exists() and sha256(dest_csv) != record['csv_sha256']:
                raise ValueError(f'{dest_csv}: 기존 CSV가 source receipt와 다르다')
            merged_record = json.loads(json.dumps(record))
            merged_record['receipt_manifest_sha256'] = receipts[-1]['sha256']
            merged_record['receipt_host'] = manifest.get('host', 'unknown')
            merged_record.setdefault('execution', {})
            merged_record['execution']['origin_runs_csv'] = str(source_csv)
            merged_record['execution']['runs_csv'] = str(dest_csv)
            merged_cells[cell_id] = merged_record
            staged.append((source_csv, dest_csv, record['csv_sha256']))
    missing = set(expected_ids) - set(merged_cells)
    if missing:
        raise ValueError(f'분할 결과에 셀이 빠졌다: {sorted(missing)}')
    out.mkdir(parents=True, exist_ok=True)
    final_manifest = out / 'run_manifest.json'
    if final_manifest.exists():
        raise FileExistsError(f'{final_manifest}가 이미 있다; 덮어쓰지 않는다')
    for source_csv, dest_csv, digest in staged:
        dest_csv.parent.mkdir(parents=True, exist_ok=True)
        if dest_csv.exists():
            continue
        shutil.copyfile(source_csv, dest_csv)
        if sha256(dest_csv) != digest:
            raise ValueError(f'복사 후 CSV SHA 불일치: {dest_csv}')
    combined = dict(format=1, experiment='default_inefficiency', plan_sha256=expected_plan_sha,
        source_sha256=first['source_sha256'], execution_git_sha=first['execution_git_sha'],
        host='distributed', hosts=hosts, selected_cells=expected_ids, started_utc=min(started),
        completed_utc=now(), platform='distributed', python=sys.version, merge_receipts=receipts,
        cells=merged_cells)
    write_json(final_manifest, combined)
    validate_manifest(combined, plan_path, sources)
    print(f'병합 완료: {final_manifest} ({len(merged_cells)}셀, {len(hosts)}호스트)')
    return combined


# ======================================================================
# 분석 — 결정 20 `analyze_cell`의 식을 비교쌍 목록으로 일반화
# ======================================================================
def _by_candidate(rows, labels):
    by = {a: {r['seed']: r for r in rows if r['combo'] == a} for a in labels}
    for label, seeds in by.items():
        if set(seeds) != set(SEEDS):
            raise ValueError(f'{label}: seed {sorted(SEEDS)} 전부가 있어야 한다(있는 것 {sorted(seeds)})')
    return by


def analyze_cell(rows, cell, pairs=PAIRS):
    """최선을 고르지 않고 미리 정한 비교쌍을 seed로 조인한다.

    식·판정 재료는 `density_seed48.analyze_cell`과 한 글자도 다르지 않게 옮겼다(그 함수는 결정 20의 일곱 쌍·다섯 후보에 묶여 있다).
    결정 20의 일곱 쌍에 대해 두 함수가 같은 기록을 내는지 시험이 고정한다. 기준 대비 BE 비용·K1(ii)의 "기본값"은 언제나 Table 37-1.
    """
    labels = sorted({a for pair in pairs for a in pair} | {DEFAULT})
    by = _by_candidate(rows, labels)
    get = lambda a, m: [by[a][s][m] for s in SEEDS]  # noqa: E731
    records = []
    for candidate, reference in pairs:
        delta = mean_ci95([a - b for a, b in zip(get(candidate, METRIC), get(reference, METRIC))])
        base_delta = mean_ci95([a - b for a, b in zip(get(candidate, METRIC), get(DEFAULT, METRIC))])
        relative = pct(get(candidate, METRIC), get(reference, METRIC))
        base_change = pct(get(candidate, METRIC), get(DEFAULT, METRIC))
        k1_i = delta['ci95_low'] > 0 and relative is not None and relative >= 10
        k1_ii = base_change is not None and base_change >= 0 and base_delta['ci95_low'] > 0
        metrics = ('be_txops', 'be_txops_sta', 'be_txops_ap')
        changes = {m: pct(get(candidate, m), get(DEFAULT, m)) for m in metrics}
        drops = sum(by[candidate][s]['vo_drops_retry'] + by[candidate][s]['vo_drops_lifetime'] for s in SEEDS)
        k1_be = changes['be_txops'] is not None and changes['be_txops'] <= -10
        k1 = k1_i or k1_ii or k1_be or drops > 0
        latency = delta['ci95_low'] <= 0 <= delta['ci95_high'] or (relative is not None and relative < 10)
        r = dict(**cell, candidate=candidate, reference=reference, seed_n=5,
            relative_reference_pct=relative, default_gain_pct=None if base_change is None else -base_change,
            k1_i_pair=k1_i, k1_ii_default=k1_ii,
            k1_be_total=k1_be if changes['be_txops'] is not None else None,
            vo_drops_total=drops, k1_vo_drop=drops > 0,
            k2_pair_latency_no_k1=(not k1 and latency), be_cost_defined=changes['be_txops'] is not None,
            k3_wide_ci=delta['ci95_high'] - delta['ci95_low'] > abs(delta['mean']))
        for prefix, stats in (('p95_us', mean_ci95(get(candidate, METRIC))),
                ('p99_us', mean_ci95(get(candidate, SECONDARY_METRIC))),
                ('reference_p95_us', mean_ci95(get(reference, METRIC))),
                ('delta_reference_us', delta), ('delta_default_us', base_delta)):
            r.update({f'{prefix}_{k}': v for k, v in stats.items()})
        for m in metrics:
            stats = mean_ci95([a - b for a, b in zip(get(candidate, m), get(DEFAULT, m))])
            r.update({f'{m}_delta_{k}': v for k, v in stats.items()})
            r[f'{m}_change_pct'] = changes[m]
            r[f'{m}_warning_ge10pct'] = changes[m] <= -10 if changes[m] is not None else None
        records.append(r)
    return records


def interaction_cell(rows, cell):
    """2×2 상호작용 대비: seed마다 (묶음 − QSRC만) − (PSRC만 − 기본값). p95·p99 각각 평균·CI95와 두 단순 효과."""
    by = _by_candidate(rows, (DEFAULT, BUNDLE, QSRC_ONLY, PSRC_ONLY))
    r = dict(**cell, contrast=f'({BUNDLE} − {QSRC_ONLY}) − ({PSRC_ONLY} − {DEFAULT})', seed_n=len(SEEDS))
    for tag, metric in (('p95', METRIC), ('p99', SECONDARY_METRIC)):
        at_q1 = [by[BUNDLE][s][metric] - by[QSRC_ONLY][s][metric] for s in SEEDS]
        at_q2 = [by[PSRC_ONLY][s][metric] - by[DEFAULT][s][metric] for s in SEEDS]
        contrast = [a - b for a, b in zip(at_q1, at_q2)]
        stats = mean_ci95(contrast)
        r[f'{tag}_per_seed_us'] = json.dumps(contrast)
        r.update({f'{tag}_interaction_us_{k}': v for k, v in stats.items()})
        r[f'{tag}_interaction_ci_excludes_zero'] = not (stats['ci95_low'] <= 0 <= stats['ci95_high'])
        r.update({f'{tag}_psrc_effect_at_q1_us_{k}': v for k, v in mean_ci95(at_q1).items()})
        r.update({f'{tag}_psrc_effect_at_q2_us_{k}': v for k, v in mean_ci95(at_q2).items()})
    return r


def summarize(plan_path, out):
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    load_plan(plan_path)
    if not (out / 'run_manifest.json').is_file():
        raise ValueError(f'{out}/run_manifest.json이 없다 — 요약에는 18셀 전체 manifest가 필요하다(분할 실행이면 merge 먼저)')
    manifest = json.loads((out / 'run_manifest.json').read_text(encoding='utf-8'))
    validate_manifest(manifest, plan_path, source_hashes())
    all_selected = normalize_cell_ids()
    if manifest['selected_cells'] != all_selected or set(manifest['cells']) != set(all_selected):
        raise ValueError('요약에는 18셀 전체를 포함한 병합 manifest가 필요하다')
    records, interactions = [], []
    for cell in cells():
        path = out / cell['cell_id'] / 'runs.csv'
        validate_completed(manifest['cells'].get(cell['cell_id'], {}), path)
        rows = read_rows(path, cell, complete=True)
        records.extend(analyze_cell(rows, cell))
        interactions.append(interaction_cell(rows, cell))
    og.write_dict_csv(out / 'comparisons.csv', records)
    og.write_dict_csv(out / 'interactions.csv', interactions)
    ms = lambda v: f'{v / 1000:.4f}'  # noqa: E731
    lines = ['# 결정 124 기본 P-EDCA 비효율 재측정 (요약 초안 — 판정 없음)', '',
        f'{len(cells())}셀 × 고정 후보 {len(CANDIDATES)}개 × seed 4–8 = {len(cells()) * ROWS_PER_CELL}회; 5초·80 MHz·BSS 1·ideal PHY. '
        f'사전 고정 비교쌍 {len(PAIRS)}개. 새 seed에서 최선을 선택하지 않았다.',
        'K1은 지연 열세/BE 합계 비용/VO 폐기 조건, K2는 해당 비교쌍의 열세 미검출(동등성 입증 아님), K3는 넓은 CI다(결정 20과 같은 정의). '
        f'다중 비교 보정 없음(비교쌍 {len(PAIRS)} × 셀 {len(cells())} = 명목 비교 {len(PAIRS) * len(cells())}개, 개별 CI95).',
        f'`{OFF}` = P-EDCA 끔(메뉴 K = 15 `OFF`, 일반 EDCA BE AIFSN 3). BE 없는 셀은 BE 비용 미정.',
        f"계획 SHA256 `{sha256(plan_path)}`; 실행 SHA `{manifest['execution_git_sha']}`.", '',
        '## 사전 고정 비교쌍', '',
        '| STA/VO/B | 후보 − 기준 | 후보 p95 ms [CI95] | paired Δ ms [CI95] | 상대 % | K1(i/ii/BE/drop) | K2 | K3 |',
        '|---|---|---|---|---|---|---|---|']
    for r in records:
        ci = lambda p: f"{ms(r[p + '_mean'])} [{ms(r[p + '_ci95_low'])}, {ms(r[p + '_ci95_high'])}]"  # noqa: E731
        flags = '/'.join(str(r[k]) for k in ('k1_i_pair', 'k1_ii_default', 'k1_be_total', 'k1_vo_drop'))
        rel = '미정' if r['relative_reference_pct'] is None else f"{r['relative_reference_pct']:.2f}"
        lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | {r['candidate']} − {r['reference']} | "
                     f"{ci('p95_us')} | {ci('delta_reference_us')} | {rel} | {flags} | {r['k2_pair_latency_no_k1']} | "
                     f"{r['k3_wide_ci']} |")
    lines += ['', f"## 2×2 상호작용 대비 ({interactions[0]['contrast']})", '',
              '| STA/VO/B | p95 대비 ms [CI95] | p99 대비 ms [CI95] | PSRC 효과 @QSRC1 p95 ms | PSRC 효과 @QSRC2 p95 ms |',
              '|---|---|---|---|---|']
    for r in interactions:
        ci = lambda p: f"{ms(r[p + '_mean'])} [{ms(r[p + '_ci95_low'])}, {ms(r[p + '_ci95_high'])}]"  # noqa: E731
        lines.append(f"| {r['num_sta']}/{r['num_vo']}/{r['vo_msdu_bytes']} | {ci('p95_interaction_us')} | "
                     f"{ci('p99_interaction_us')} | {ci('p95_psrc_effect_at_q1_us')} | {ci('p95_psrc_effect_at_q2_us')} |")
    (out / 'summary.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    write_json(out / 'summary_manifest.json', dict(plan_sha256=sha256(plan_path),
        run_manifest_sha256=sha256(out / 'run_manifest.json'), rows=len(records), interaction_rows=len(interactions),
        comparisons_sha256=sha256(out / 'comparisons.csv'), interactions_sha256=sha256(out / 'interactions.csv'),
        summary_sha256=sha256(out / 'summary.md')))
    print(f"{len(records)}개 비교쌍 + {len(interactions)}개 상호작용 대비: {out / 'summary.md'}")


# ======================================================================
# 재현 대조 — 결정 20 다섯 후보 × 15셀 × seed 4–8
# ======================================================================
def _same(a, b):
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return type(a) is type(b) and a == b


def _keyed_once(rows, what, cell_id):
    """(후보, seed) → 행. 같은 키가 둘이면 거부한다 — dict로 접으면 뒤 행이 앞 행을 조용히 가려 불일치를 숨긴다(적대적 검증)."""
    out = {}
    for r in rows:
        key = (r['combo'], r['seed'])
        if key in out:
            raise ValueError(f'{cell_id}: {what}에 같은 (후보, seed) 행이 둘 이상이다: {key}')
        out[key] = r
    return out


def compare_rows(new_rows, reference_rows, cell_id, columns=REPRODUCTION_COLUMNS):
    """한 셀의 새 행과 결정 20 행을 (후보, seed)로 짝지어 열마다 정확히 비교한다. 결정 20 후보만 본다."""
    new = _keyed_once([r for r in new_rows if r['combo'] in ds.LABELS], '새 행', cell_id)
    ref = _keyed_once(reference_rows, '결정 20 행', cell_id)
    mismatches, matched = [], 0
    for key in sorted(set(new) & set(ref)):
        diffs = [dict(cell_id=cell_id, combo=key[0], seed=key[1], column=c, new=new[key][c], reference=ref[key][c])
                 for c in columns if not _same(new[key][c], ref[key][c])]
        mismatches.extend(diffs)
        matched += not diffs
    return dict(compared=len(set(new) & set(ref)), matched_rows=matched, mismatches=mismatches,
                missing_in_new=[list(k) for k in sorted(set(ref) - set(new))],
                missing_in_reference=[list(k) for k in sorted(set(new) - set(ref))])


def reproduce(out, reference=DEFAULT_REFERENCE, *, cell_ids=None, report=None, new_rows_by_cell=None):
    """결정 20 다섯 후보의 새 행을 결정 20 runs.csv와 대조한다. 결정 20 기록은 읽기만 한다.

    `new_rows_by_cell`을 주면 `out`의 CSV 대신 그 행을 쓴다(일부 실행만 대조할 때). 보고는 `report`(기본 `out/reproduction.json`).
    `verdict`(불일치가 하나라도 있으면 `mismatch`):
    - `exact_match` — 고른 셀마다 다섯 후보 × seed 5 = 25행 전부를 비교했고 불일치 0. 15셀 전부(375행)면 `complete`도 참.
    - `partial_match` — 비교한 행은 모두 같지만 고른 셀에 새 행이 빠졌다(일부 실행만 돌린 대조, 또는 셀 CSV 누락).
      CLI는 이때 0이 아닌 값으로 끝난다 — 빠진 행을 "정확히 같음"으로 세지 않는다(적대적 검증에서 고침).
    - `nothing_compared` — 비교한 행이 없다.
    """
    out, reference = Path(out).resolve(), Path(reference).resolve()
    report = Path(report).resolve() if report is not None else out / 'reproduction.json'
    # 결정 20 기록은 읽기만 한다 — 보고를 그 폴더 안에 쓰지 않고, 기록을 자기 자신과 대조하지 않는다(적대적 검증).
    if report.is_relative_to(reference):
        raise ValueError(f'재현 보고를 결정 20 기록 폴더 안에 쓰지 않는다: {report}')
    if new_rows_by_cell is None and out == reference:
        raise ValueError('--out이 결정 20 기록 폴더와 같다 — 기록을 자기 자신과 대조하지 않는다')
    ids = normalize_cell_ids(cell_ids) if cell_ids is not None else decision20_cell_ids()
    outside = [cell_id for cell_id in ids if cell_id not in decision20_cell_ids()]
    if outside:
        raise ValueError(f'결정 20에 없는 셀은 대조할 수 없다: {outside}')
    per_cell, mismatches, totals = {}, [], dict(compared=0, matched_rows=0, missing_in_new=0, missing_in_reference=0)
    for cell_id in ids:
        cell = cell_by_id(cell_id)
        ref_path = reference / cell_id / 'runs.csv'
        if not ref_path.is_file():
            raise ValueError(f'결정 20 기록이 없다: {ref_path}')
        ref_rows = ds.read_rows(ref_path, cell, complete=True)
        if new_rows_by_cell is not None:
            new_rows = new_rows_by_cell.get(cell_id, [])
            for r in new_rows:
                validate_row(r, cell, f'{cell_id} 새 행')
        else:
            path = out / cell_id / 'runs.csv'
            new_rows = read_rows(path, cell, complete=False) if path.is_file() else []
        result = compare_rows(new_rows, ref_rows, cell_id)
        per_cell[cell_id] = {k: (len(v) if isinstance(v, list) else v) for k, v in result.items()}
        mismatches.extend(result['mismatches'])
        for key in totals:
            totals[key] += per_cell[cell_id][key]
    expected_total = len(decision20_cell_ids()) * len(ds.LABELS) * len(SEEDS)
    if mismatches:
        verdict = 'mismatch'
    elif not totals['compared']:
        verdict = 'nothing_compared'
    elif totals['missing_in_new'] or totals['missing_in_reference']:
        verdict = 'partial_match'
    else:
        verdict = 'exact_match'
    # 불일치 칸의 값은 NaN·inf일 수 있다 — JSON에는 repr 문자열로(값을 바꾸지 않고 표기만).
    shown = [{k: (repr(v) if isinstance(v, float) and not math.isfinite(v) else v) for k, v in m.items()}
             for m in mismatches[:200]]
    value = dict(reference=str(reference), cells=ids, columns=list(REPRODUCTION_COLUMNS),
        excluded_columns=dict(REPRODUCTION_EXCLUDED), totals=totals, expected_total=expected_total,
        complete=totals['compared'] == expected_total, verdict=verdict,
        mismatch_count=len(mismatches), mismatches=shown, per_cell=per_cell)
    write_json(report, value)
    print(f"재현 대조: {verdict}, 비교 {totals['compared']}/{expected_total}행, 일치 {totals['matched_rows']}행, "
          f"불일치 칸 {len(mismatches)}개 → {report}")
    return value


# ======================================================================
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('action', choices=('plan', 'run', 'summarize', 'merge', 'reproduce'))
    parser.add_argument('--plan', type=Path, default=DEFAULT_PLAN)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--workers', type=int, default=12)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--cells', help='쉼표 구분 셀 ID; run·reproduce에서만 사용')
    parser.add_argument('--run-manifest', '--manifest-name', dest='manifest_name', default='run_manifest.json',
                        help='run manifest 파일명')
    parser.add_argument('--manifests', nargs='+', type=Path, help='merge에 사용할 source manifest 또는 디렉터리')
    parser.add_argument('--reference', type=Path, default=DEFAULT_REFERENCE, help='결정 20 결과 폴더(reproduce)')
    parser.add_argument('--report', type=Path, help='reproduce 보고 JSON 경로(기본 --out/reproduction.json)')
    args = parser.parse_args(argv)
    if args.action == 'plan':
        if args.plan.exists():
            load_plan(args.plan)
        else:
            write_json(args.plan, make_plan())
        print(f'{args.plan}: {sha256(args.plan)}')
    elif args.action == 'run':
        run_plan(args.plan, args.out, args.workers, resume=args.resume, dry_run=args.dry_run,
                 cell_ids=args.cells, manifest_name=args.manifest_name)
    elif args.action == 'summarize':
        summarize(args.plan, args.out)
    elif args.action == 'reproduce':
        value = reproduce(args.out, args.reference, cell_ids=args.cells, report=args.report)
        return 0 if value['verdict'] == 'exact_match' else 1
    else:
        if not args.manifests or len(args.manifests) < 2:
            parser.error('merge에는 둘 이상의 --manifests 경로가 필요하다')
        merge_manifests(args.plan, args.out, args.manifests)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
