"""정적 오라클 그리드 — 학습 사다리 0단 (RQ1, docs/DESIGN-agent-policy.md §6·§6.2).

## 무엇을 묻는가

"표준 범위(D2.0 §9.4.2.360.3) 안에서 P-EDCA 파라미터를 **정적으로** 고르면 D2.0 기본값
(Table 37-1)보다 최악 VO STA p95가 얼마나 주는가"(RQ1)와, RL·LLM이 고를 **행동 메뉴
K ≈ 8**의 재료(§6.2). 이 스크립트는 **판정하지 않는다** — 표만 만든다.

## 결정 (DECISIONS.md 결정 12(b))

env·창·정책 없이 **설정에 파라미터를 박아** `Simulator.run()`으로 돌린다. 기반 설정은
S1과 같은 `scenarios.intel_1144_config(num_sta, msdu, pedca=True, seed=..., bandwidth_mhz=...)`
(기본 80 MHz, QSRC 2, VO STA 전원이 P-EDCA — 가정 표는 그 모듈 독스트링).

## 그리드

| 이름 | 축 | 조합 수 |
|---|---|---|
| `--coarse`(기본) | PSRC {1,2,3,4} × QSRC {1,2,3} × (CWmin, CWmax) {(1,3), (3,7), (7,7)} × AIFSN {1,2}, CWds 0 | 72 |
| `--full` | §9.4.2.360.3 전수: AIFSN {1,2} × CW {0,1,3,7}의 쌍 중 CWmin ≤ CWmax(10쌍) × CWds {0,1,2} × PSRC 1–4 × QSRC 1–3 | 720 |

D2.0 기본값(CW 7/7, AIFSN 2, CWds 0, PSRC 1, QSRC 2 = `PedcaConfig()`)은 두 그리드에 다
있다. **CWmin ≤ CWmax는 그리드의 규칙**이지 표준 검사가 아니다 — §9.4.2.360.3은 P-EDCA
필드 간 조건을 두지 않는다(`PedcaConfig.validate` 독스트링). 거친 그리드는 전수의 부분집합이다.

축: STA {4, 8, 12, 16} × seed {1, 2, 3} × 5 s, VO MSDU 160 B(`--msdu`로 16000 등 보조),
80 MHz(`--bandwidth`로 20 등 — 작업 4b). 대역폭은 `intel_1144_config(bandwidth_mhz=...)`에 그대로
넘긴다. 20 MHz는 0467r1 원문 설정이다(DESIGN-traffic §10.6, DESIGN-agent-policy §6.3). 시뮬레이터에서
대역폭이 바꾸는 것은 데이터 심볼당 비트(`phy.data_tones` 234 / 980)뿐이라 **큰 VO A-MPDU만 길어진다**
(16 kB: 20 MHz 793 us / 80 MHz 221 us). BE full buffer는 TXOP 예산을 심볼 단위로 채워(`bytes_for_duration`)
어느 대역폭에서나 같은 길이이고, VO 160 B의 MPDU 하나(190 B)는 두 대역폭 모두 OFDM 심볼 1개(58 us)라
A-MPDU에 MSDU가 둘 이상 쌓일 때만 갈린다 — 160 B에서는 두 대역폭의 궤적이 같을 수 있다(4대 × 1.1 s
테스트 실행은 지문까지 같다; 8–16대 × 5 s에서는 대개 갈린다. tests/test_oracle_grid.py `BW_MSDU`).
`config_summary()`에는 대역폭이 없으므로 `runs.csv`의 `bandwidth_mhz` 열은 시뮬레이터가 쥔 설정
(`sim.cfg.phy.bandwidth_mhz`)에서 되읽는다(Task와 다르면 RuntimeError).

`--num-vo N`은 모든 `--stas`에 같은 VO/P-EDCA 수를 적용한다(0 ≤ N ≤ 각 STA 수).
생략하면 원문 표(`intel_num_vo`) 그대로다. 밀도별로 `--out`을 나누며, 워커가 실제 VO와
P-EDCA 멤버 수(`cfg_num_pedca`)를 되읽는다. `--resume`은 기존 행의 num_vo가 다르면 거부한다.
`config.json`은 요청 num_vo와 STA별 실제 수를 기록하고, summary 머리·표 제목에도 싣는다.
`--dry-run`은 VO 수를 표시하되 기존 시간 모형은 원문 표 밀도 실측이므로 밀도별 비용 보정은 없다.

## 파라미터 주입 — 왜 "생성 뒤 제자리 변경"인가

설정을 만든 **뒤** 모든 BSS의 `pedca` 객체(+ 최상위 `cfg.pedca`)의 필드를 바꾼다
(`inject_pedca`). 생성자 인자로 넣을 수 없는 이유: `BssConfig.__post_init__`이
`apply_agile_mode()`를 부르고, AGILE OFF가 `pedca.aifsn = 2`로 **덮어쓴다** — `aifsn=1`을
넘겨도 2가 된다. 같은 이유로 주입한 설정을 `dataclasses.replace`로 복사하면 안 된다
(`SimConfig.__post_init__` → 각 `BssConfig.__post_init__` → AIFSN이 2로 돌아가고, 얕은
복사라 **원본 BSS 객체까지** 바뀐다). `PedcaEnv.reset`이 바로 그 복사를 하므로 env 경로로는
설정에 실은 AIFSN 1이 살아남지 못한다 — 결정 12(b)와 별개로 이 스크립트가 env를 거치면 안
되는 이유다. pickle(프로세스 풀)은 `__post_init__`을 부르지 않으므로 안전하다.
축약형 설정(`bss=None`)은 시뮬레이터가 BSS를 새로 만들며 같은 덮어쓰기를 하므로 거부한다.

STA의 P-EDCA 뷰(`STA.pedca_params`)는 `bss.pedca` 객체 **그 자체**다(sta 모듈 독스트링
"STA별 파라미터 뷰", `Simulator.apply_params` 독스트링) — 시뮬레이터를 만들기 전에 객체를
바꾸면 그 BSS의 STA 전원이 새 값을 본다. AP도 같은 `bss.pedca`를 가리키지만 P-EDCA 멤버가
아니고(`pedca_enabled=False`), AP의 EDCA 뷰는 `bss.ap_edca`(CW 15/63)라 주입과 무관하다.
워커가 실행마다 non-AP STA 전원의 뷰를 되읽어 조합과 같은지 확인하고(다르면 RuntimeError)
그 값을 `runs.csv`의 `cfg_*` 열에 싣는다.

표준 범위 검사는 `PedcaConfig.validate(strict=True)`(§9.4.2.360.3 필드별)를 그대로 쓴다.

**주의 — DS-CTS 슬롯 AIFSN 모델이 2026-10-28(BUG-17, 결정 13)에 바뀌었다.** 그 전 코드는 DS-CTS
슬롯 경계의 AIFSN을 `pedca.aifsn + DSr`로 계산했다("AGILE 확장") — AIFSN 2(기본)에서는 D2.0 §37.2.2
¶2의 "2+DSr"과 같지만 **AIFSN 1 조합에서는 DS-CTS도 1+DSr 슬롯에서 나갔다**. 지금 코드는 표준대로
2+DSr 고정이고(`sta.py::_pedca_aifsn_effective`, `config.PEDCA_DS_SLOT_AIFSN`; 옛 동작은 호환 플래그
`legacy_ds_slot_aifsn`) P-EDCA AIFSN은 short contention(¶3)에만 든다. 그래서 **BUG-17 전에 만든
결과(`results/oracle_grid`·`_16k`·`_20m_16k`·`_reseed`)의 AIFSN 1 행은 옛 모델이라 stale**이고
(docs/BUGS-FIXED.md BUG-17), 새로 돌리면 AIFSN 1 행도 표준 모델이다. 요약의 "AIFSN 2 한정" 표는 옛
결과를 읽을 때의 참고용으로 남긴다.

## KPI

하네스 `kpi` 모듈의 함수를 `RunResult`에 **직접** 적용한다(창 없음) — `compute_kpi(
vo_samples_from_result(r), Counters.from_run_result(r), Roles….with_be_check(…))`. 하네스
`run_episode`가 에피소드 전체 KPI를 내는 것과 같은 호출이고, 역할 구분도 `Roles.from_stations`
그대로다(StaStats에 같은 세 속성을 붙여 넘긴다). 그래서 같은 설정·seed의 하네스 P0 에피소드
(창 1 s, warm-up 0)의 전체 KPI와 값이 같다(tests/test_oracle_grid.py). 결정 관련 KPI
(decisions·actions_applied·rejections·decision_ms_*)는 정책이 없으므로 뺀다.

주 지표 = `worst_vo_p95_us` (VO STA별 p95 — 선형 보간 — 의 최댓값, DECISIONS.md 결정 3).
보조: 최악 p99, 합산 p95/p99, DS-CTS 수, P-EDCA TXOP 수, BE TXOP·AP 몫, 폐기.

## 요약 (`summary.md`, stdout에도)

STA 수마다 (a) 기본값 행 (b) 최선 조합 — seed 평균 최악 p95, 95 % CI(seed 간 t, 하네스
`report.mean_ci95`), 기본값 대비 이득 %, 같은 seed의 paired 차이와 그 CI (c) 상위 8개
(d) PSRC × QSRC 히트맵(CW·AIFSN·CWds를 최선 조합의 값으로 고정한 단면, 그리고 D2.0 기본값
단면) (e) 네 STA 수에 걸친 **메뉴 후보** = STA 수별 최선 + 기본값 + 기본값에서 PSRC만
2·3·4 → 중복 제거 → K 목록. 이득 % = (기본값 평균 − 조합 평균) / 기본값 평균 × 100
(양수 = 기본값보다 낮다; 점추정 — 하네스 `paired`처럼 비율의 CI는 내지 않는다).

"최선"은 같은 seed 3개로 72(720)개 중 고른 최솟값이라 그 평균은 **선택 편향**(winner's curse)
만큼 낙관적이다 — 새 seed로 다시 재기 전에는 상한의 점추정으로 읽을 것.

## 파일 (`--out`, 기본 `experiments/results/oracle_grid/`; CSV는 .gitignore 대상)

| 파일 | 내용 |
|---|---|
| `runs.csv` | 한 행 = 조합 × STA × seed. 파라미터 열 + 설정 되읽기(`cfg_*`) + KPI 열 + `fingerprint` + `wall_s`. 실행이 끝날 때마다 한 행씩 덧붙인다(중단돼도 남는다) |
| `summary.md` | 위 요약 |
| `config.json` | 요청 num_vo·STA별 실제 VO 수·그리드·seed·에피소드·MSDU·대역폭 |
| `heatmap_psrc_qsrc.csv` | STA × 단면(best/default) × PSRC × QSRC의 최악 p95 평균·CI·이득 |
| `menu_candidates.csv` | 메뉴 후보 K개와 STA 수별 최악 p95 평균·이득 |
| `run.log` | 백그라운드 실행 시 진행 로그(이 스크립트가 쓰지 않는다 — 실행 명령의 리다이렉트) |

## 실행

    python3 experiments/oracle_grid.py --dry-run                  # 조합 수·예상 시간만
    python3 experiments/oracle_grid.py --stas 8 --seeds 1 --episode-s 1 --out /tmp/og  # 스모크
    nohup python3 experiments/oracle_grid.py > experiments/results/oracle_grid/run.log 2>&1 &
    python3 experiments/oracle_grid.py --resume                   # 중단된 실행 잇기 / 요약만 다시
    python3 experiments/oracle_grid.py --combos a2_cw1-3_ds0_p3_q1,a2_cw7-7_ds0_p1_q2 \\
        --seeds 4,5,6 --out experiments/results/oracle_grid_reseed  # 일부 조합만 (재seed 검사)
    python3 experiments/oracle_grid.py --bandwidth 20 --msdu 16000 --stas 8,12,16 \\
        --out experiments/results/oracle_grid_20m_16k               # 20 MHz (0467r1 설정, 작업 4b)

`runs.csv`가 이미 있으면 `--resume`(있는 (조합, STA, seed)는 건너뜀) 또는 `--overwrite`를
줘야 한다 — 1.5 h짜리 결과를 조용히 덮지 않기 위해서다. `--resume`은 에피소드 길이·MSDU·
대역폭(`--bandwidth`)이 지금 인자와 다른 행이 있으면 거부한다. 남은 실행이 0이면 요약만 다시 쓴다.
대역폭이 기본(80 MHz)이면 dry-run·진행 로그·요약·CSV가 `--bandwidth` 이전과 같다 — 기본과 다를 때만
dry-run·진행 로그에 대역폭이 붙는다(요약 머리에는 원래 대역폭이 있다).

`--combos`(작업 4a)는 **열거 뒤 필터**다 — `--coarse`/`--full`로 열거한 그리드에서 이름이 같은
조합만 남긴다(그리드 순서 유지, 그리드에 없는 이름·중복은 거부). 요약의 "최선"·메뉴 후보는 고른
조합 안에서 계산되고, 메뉴 후보의 PSRC 변형처럼 고른 조합 밖의 행은 nan으로 나온다.
`runs.csv`의 `grid` 열은 열거한 그리드 이름 그대로다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim import PedcaConfig, SimConfig, Simulator  # noqa: E402
from pedca_sim.harness.kpi import (  # noqa: E402
    KPI_KEYS,
    TIMING_KPI_KEYS,
    Counters,
    Roles,
    compute_kpi,
    result_fingerprint,
    vo_samples_from_result,
)
from pedca_sim.harness.report import mean_ci95  # noqa: E402
from pedca_sim.metrics import RunResult  # noqa: E402
from pedca_sim.phy import data_tones  # noqa: E402
from pedca_sim.scenarios import intel_1144_config, intel_num_vo  # noqa: E402
from experiments import rerun_chain  # noqa: E402  (표준 타이밍 재실행 — 타이밍 식별 정보)

# ======================================================================
# 축 (PROMPT-next-tasks.md 작업 3 — 바꾸지 말 것)
# ======================================================================
#: 거친 그리드.
COARSE_AIFSN: tuple[int, ...] = (1, 2)
COARSE_CW: tuple[tuple[int, int], ...] = ((1, 3), (3, 7), (7, 7))
COARSE_CWDS: tuple[int, ...] = (0,)
COARSE_PSRC: tuple[int, ...] = (1, 2, 3, 4)
COARSE_QSRC: tuple[int, ...] = (1, 2, 3)

#: §9.4.2.360.3 전수 (`--full`). CW 값은 2^ECW − 1, ECW ≤ 3.
CW_VALUES: tuple[int, ...] = (0, 1, 3, 7)
FULL_AIFSN: tuple[int, ...] = (1, 2)
FULL_CW: tuple[tuple[int, int], ...] = tuple(
    (lo, hi) for lo in CW_VALUES for hi in CW_VALUES if lo <= hi
)
FULL_CWDS: tuple[int, ...] = (0, 1, 2)
FULL_PSRC: tuple[int, ...] = (1, 2, 3, 4)
FULL_QSRC: tuple[int, ...] = (1, 2, 3)

#: 실험 축 기본값.
STA_COUNTS: tuple[int, ...] = (4, 8, 12, 16)
SEEDS: tuple[int, ...] = (1, 2, 3)
EPISODE_S = 5.0
VO_MSDU_BYTES = 160
WORKERS = 12
#: 채널 대역폭 기본값 (MHz) — `intel_1144_config`의 기본(80, DESIGN-traffic §10.2 결정 1)과 같다
#: (tests/test_oracle_grid.py가 고정). `--bandwidth`로 바꾼다(작업 4b: 20 = 0467r1 원문 설정).
#: 이 값과 같으면 dry-run·진행 로그에 대역폭을 싣지 않는다 — `--bandwidth` 이전 출력과 같게.
BANDWIDTH_MHZ = 80

#: 메뉴 후보의 PSRC 변형 — 기본값에서 PSRC만 바꾼 값 (§6.2).
PSRC_VARIANTS: tuple[int, ...] = (2, 3, 4)

#: 상위 표의 행 수 (작업 3 요약 (c)).
TOP_N = 8

DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "oracle_grid"
RUNS_CSV = "runs.csv"
SUMMARY_MD = "summary.md"
CONFIG_JSON = "config.json"
HEATMAP_CSV = "heatmap_psrc_qsrc.csv"
MENU_CSV = "menu_candidates.csv"

#: 정책이 없으므로 의미가 없는 하네스 KPI (결정 수·적용 수·거부 수·결정 지연).
DECISION_KPI_KEYS: tuple[str, ...] = (
    "decisions", "actions_applied", "rejections", *TIMING_KPI_KEYS,
)
#: `runs.csv`의 KPI 열 — 하네스 `KPI_KEYS`에서 결정 관련 키만 뺀 것 (순서 보존).
ORACLE_KPI_KEYS: tuple[str, ...] = tuple(k for k in KPI_KEYS if k not in DECISION_KPI_KEYS)

#: 예상 시간 모형 — 시뮬레이션 1 s당 벽시계(s) ≈ A + B × STA 수, **12개 동시 실행** 기준.
#: 하네스 스모크(2026-10-14, 12 workers, 5 s 에피소드)의 실측 8 STA 83.9 s · 16 STA 138.9 s에서
#: 맞춘 직선이다. 거친 예상일 뿐이다 — 다른 작업이 CPU를 쓰면 길어진다.
_COST_A_S = 5.8
_COST_B_S = 1.375


# ======================================================================
# 조합
# ======================================================================
@dataclass(frozen=True)
class Combo:
    """P-EDCA 파라미터 조합 하나 — §9.4.2.360.3 P-EDCA Operation Parameters의 여섯 필드."""

    aifsn: int
    cwmin: int
    cwmax: int
    cwds: int
    psrc_threshold: int
    qsrc_threshold: int

    #: `PedcaConfig`의 필드 이름 (주입·되읽기 순서).
    FIELDS = ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold")

    @property
    def label(self) -> str:
        """결과 키. CSV·표에 그대로 쓴다 (쉼표 없음)."""
        return (
            f"a{self.aifsn}_cw{self.cwmin}-{self.cwmax}_ds{self.cwds}"
            f"_p{self.psrc_threshold}_q{self.qsrc_threshold}"
        )

    def pedca_fields(self) -> dict[str, int]:
        return {name: getattr(self, name) for name in self.FIELDS}

    @classmethod
    def from_pedca(cls, pedca: PedcaConfig) -> "Combo":
        """`PedcaConfig`(또는 STA의 `pedca_params` 뷰)의 값을 읽는다."""
        return cls(**{name: getattr(pedca, name) for name in cls.FIELDS})

    def with_(self, **changes) -> "Combo":
        return replace(self, **changes)


#: D2.0 Table 37-1 (AC_VO 행) = `PedcaConfig()`의 기본값에서 **유도한다** — 두 곳에 적지 않는다.
DEFAULT_COMBO = Combo.from_pedca(PedcaConfig())


def _product(aifsns, cws, cwdss, psrcs, qsrcs) -> tuple[Combo, ...]:
    """축의 곱. 중첩 순서 = AIFSN → CW → CWds → PSRC → QSRC (이 순서가 결과 표의 동률 순서)."""
    return tuple(
        Combo(aifsn, cwmin, cwmax, cwds, psrc, qsrc)
        for aifsn in aifsns
        for cwmin, cwmax in cws
        for cwds in cwdss
        for psrc in psrcs
        for qsrc in qsrcs
    )


def coarse_grid() -> tuple[Combo, ...]:
    """거친 그리드 72조합."""
    return _product(COARSE_AIFSN, COARSE_CW, COARSE_CWDS, COARSE_PSRC, COARSE_QSRC)


def full_grid() -> tuple[Combo, ...]:
    """§9.4.2.360.3 전수 720조합 (CWmin ≤ CWmax)."""
    return _product(FULL_AIFSN, FULL_CW, FULL_CWDS, FULL_PSRC, FULL_QSRC)


GRIDS: dict[str, Callable[[], tuple[Combo, ...]]] = {"coarse": coarse_grid, "full": full_grid}


def select_combos(combos: Sequence[Combo], names: Sequence[str]) -> tuple[Combo, ...]:
    """열거한 그리드에서 이름(`Combo.label`)으로 고른다 (`--combos`, 작업 4a 재seed 검사).

    **열거 뒤 필터**다 — 결과는 그리드 순서를 지킨다(준 이름의 순서가 아니다). 그래서 동률 규칙·
    표의 순서가 거친/전수 그리드와 같다. 그리드에 없는 이름(오타·표준 밖·다른 그리드의 조합)과 중복
    이름은 ValueError — 조용히 빼면 "그 조합을 돌렸다"고 믿게 된다.
    """
    names = list(names)
    if not names:
        raise ValueError("--combos: 조합 이름이 하나도 없다")
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ValueError(f"--combos: 같은 이름이 두 번 있다 {dupes}")
    known = {c.label for c in combos}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise ValueError(
            f"--combos: 이 그리드({len(combos)}조합)에 없는 이름 {unknown} — 이름 규칙은 "
            "a{AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC}_q{QSRC} (예: "
            f"{DEFAULT_COMBO.label}). 전수 그리드의 조합이면 --full과 함께 줄 것"
        )
    wanted = set(names)
    return tuple(c for c in combos if c.label in wanted)


# ======================================================================
# 주입
# ======================================================================
def inject_pedca(cfg: SimConfig, combo: Combo) -> SimConfig:
    """모든 BSS의 `pedca` 객체(+ 최상위 `cfg.pedca`)에 조합을 **제자리에서** 박는다.

    값은 먼저 사본으로 §9.4.2.360.3 검사(`PedcaConfig.validate(strict=True)`)를 통과해야
    한다 — 걸리면 설정을 건드리지 않은 채 ValueError. 최상위 `cfg.pedca`는 명시형 BSS
    설정에서 시뮬레이터가 읽지 않지만(`SimConfig.__post_init__`의 strict 검사 대상일 뿐이다)
    설정 객체가 스스로 모순되지 않게 같은 값으로 맞춘다.

    Raises:
        ValueError: 축약형 설정(`cfg.bss is None`) — 시뮬레이터가 BSS를 새로 만들며
            `apply_agile_mode`가 AIFSN을 덮으므로 주입이 살아남지 못한다. 또는 표준 범위 밖.
    """
    if cfg.bss is None:
        raise ValueError(
            "inject_pedca는 명시형 BSS 설정(cfg.bss)만 받는다 — 축약형은 Simulator가 "
            "BssConfig를 새로 만들면서 apply_agile_mode()가 P-EDCA AIFSN을 덮는다"
        )
    values = combo.pedca_fields()
    targets: list[PedcaConfig] = []
    for obj in [b.pedca for b in cfg.bss] + [cfg.pedca]:
        if not any(obj is t for t in targets):
            targets.append(obj)
    for obj in targets:
        # PedcaConfig에는 __post_init__이 없어 replace가 값을 덮지 않는다 (검사용 사본).
        replace(obj, **values).validate(strict=True)
    for obj in targets:
        for name, value in values.items():
            setattr(obj, name, value)
    return cfg


def resolve_num_vo(num_sta: int, num_vo: int | None) -> int:
    """VO/P-EDCA 수: 원문 표 또는 명시값. 범위는 BssConfig의 0..num_sta와 같다."""
    if not isinstance(num_sta, int) or isinstance(num_sta, bool) or num_sta < 1:
        raise ValueError("num_sta는 양의 정수여야 한다")
    if num_vo is None:
        return intel_num_vo(num_sta)
    if not isinstance(num_vo, int) or isinstance(num_vo, bool) or not 0 <= num_vo <= num_sta:
        raise ValueError(f"--num-vo={num_vo!r}: 0 <= num_vo <= num_sta({num_sta})여야 한다")
    return num_vo


def check_density_rows(rows: Sequence[dict], num_vo: int | None, path: Path) -> None:
    """중단 재개 시 표의 수·명시한 수와 워커 되읽기 모두 같은지 검사한다."""
    for row in rows:
        expected = resolve_num_vo(row["num_sta"], num_vo)
        if row["num_vo"] != expected or row["cfg_num_pedca"] != expected:
            raise ValueError(
                f"{path}: num_vo/cfg_num_pedca가 다르다: "
                f"STA {row['num_sta']}, 기존 {row['num_vo']}/{row['cfg_num_pedca']}, "
                f"요청 {expected} — 섞지 않는다. 다른 --out을 쓸 것"
            )


def build_config(
    combo: Combo,
    num_sta: int,
    seed: int,
    *,
    episode_us: int,
    vo_msdu_bytes: int = VO_MSDU_BYTES,
    bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
) -> SimConfig:
    """S1 설정 + 조합 주입. 주입 전 설정은 하네스 `s1_intel(num_sta, vo_msdu_bytes,
    episode_us=..., bandwidth_mhz=...)`의 build(seed)와 같다(`intel_1144_config(..., pedca=True,
    bandwidth_mhz=...)`). 대역폭은 `intel_1144_config`에 그대로 넘긴다(작업 4b)."""
    cfg = intel_1144_config(
        num_sta, vo_msdu_bytes, pedca=True, seed=seed, sim_time_us=episode_us,
        bandwidth_mhz=bandwidth_mhz, num_vo=resolve_num_vo(num_sta, num_vo),
    )
    return inject_pedca(cfg, combo)


def read_sta_views(sim: Simulator) -> tuple[Combo, int]:
    """non-AP STA 전원의 P-EDCA 뷰를 되읽는다 → (조합, P-EDCA 멤버 수).

    뷰가 STA마다 다르면(누군가 STA 스코프 사본을 만들었다) RuntimeError — 이 스크립트의
    전제("BSS 전원이 같은 조합")가 깨진 것이다. AP가 P-EDCA 멤버여도 RuntimeError.
    """
    views = {Combo.from_pedca(s.pedca_params) for s in sim.stations if not s.is_ap}
    if len(views) != 1:
        raise RuntimeError(f"STA마다 P-EDCA 뷰가 다르다: {sorted(v.label for v in views)}")
    if any(s.is_ap and s.pedca_enabled for s in sim.stations):
        raise RuntimeError("AP가 P-EDCA 멤버다 — §37.2.2는 non-AP STA의 기능이다")
    members = sum(1 for s in sim.stations if not s.is_ap and s.pedca_enabled)
    return views.pop(), members


# ======================================================================
# KPI — 하네스 kpi를 RunResult에 직접
# ======================================================================
def roles_from_result(result: RunResult) -> Roles:
    """`Roles.from_stations`를 `RunResult.sta_stats`에 그대로 쓴다 (같은 규칙).

    `from_stations`는 `id`·`vo_enabled`·`is_ap` 세 속성만 읽는다. StaStats는 `sta_id`라
    이름만 맞춰 넘긴다 — 역할 규칙을 여기서 다시 쓰지 않기 위해서다. **리스트로** 넘긴다:
    `from_stations`는 인자를 세 번 순회하므로 제너레이터를 주면 둘째·셋째 역할이 빈다.
    """
    return Roles.from_stations([
        SimpleNamespace(id=s.sta_id, vo_enabled=s.vo_enabled, is_ap=s.is_ap)
        for s in result.sta_stats
    ])


def oracle_kpi(result: RunResult) -> dict:
    """에피소드 전체 KPI (`ORACLE_KPI_KEYS` 순서). 하네스 `run_episode`의 전체 KPI와 같은 호출."""
    counters = Counters.from_run_result(result)
    roles = roles_from_result(result).with_be_check(counters)
    kpi = compute_kpi(vo_samples_from_result(result), counters, roles)
    return {key: kpi[key] for key in ORACLE_KPI_KEYS}


# ======================================================================
# 실행 하나 (프로세스 풀 워커 — spawn에서 pickle되려면 모듈 최상위)
# ======================================================================
@dataclass(frozen=True)
class Task:
    """runs.csv 한 행이 될 실행 하나."""

    combo: Combo
    num_sta: int
    seed: int
    episode_us: int
    vo_msdu_bytes: int
    grid: str
    #: 채널 대역폭 (MHz, `--bandwidth`). 맨 뒤 + 기본값 — 예전 위치 인자 호출이 그대로 돈다.
    #: 키에는 넣지 않는다: 한 runs.csv에 대역폭을 섞지 않는다(`prepare_out`이 거부).
    bandwidth_mhz: int = BANDWIDTH_MHZ
    #: None이면 원문 표, 명시면 모든 STA 수에 같은 VO/P-EDCA 밀도.
    num_vo: int | None = None

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.combo.label, self.num_sta, self.seed)


PARAM_COLUMNS = ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold")
RUN_COLUMNS: tuple[str, ...] = (
    "combo", "num_sta", "seed",
    *PARAM_COLUMNS, "is_default",
    "grid", "num_vo", "episode_us", "vo_msdu_bytes", "bandwidth_mhz",
    # 설정 되읽기 — 주입이 실제 STA 뷰·config_summary에 닿았다는 기록.
    "cfg_sta_view", "cfg_pedca_aifsn", "cfg_num_pedca", "cfg_ap_edca_cwmax_be",
    *ORACLE_KPI_KEYS,
    "fingerprint", "wall_s",
)
#: resume가 같은 실험인지 보는 열 (키 열 셋과 별개로, 행마다 같아야 한다).
_SETTING_COLUMNS = ("episode_us", "vo_msdu_bytes", "bandwidth_mhz")


def run_task(task: Task) -> dict:
    """설정 생성 → 주입 → 되읽기 확인 → `Simulator.run()` → KPI → `runs.csv` 한 행."""
    started = time.perf_counter()
    cfg = build_config(
        task.combo, task.num_sta, task.seed,
        episode_us=task.episode_us, vo_msdu_bytes=task.vo_msdu_bytes,
        bandwidth_mhz=task.bandwidth_mhz, num_vo=task.num_vo,
    )
    sim = Simulator(cfg)
    view, members = read_sta_views(sim)
    if view != task.combo:
        raise RuntimeError(f"주입이 STA 뷰에 닿지 않았다: 기대 {task.combo.label}, 실제 {view.label}")
    # 대역폭 되읽기 — `config_summary()`에 없으므로 시뮬레이터가 쥔 설정에서 읽는다.
    if sim.cfg.phy.bandwidth_mhz != task.bandwidth_mhz:
        raise RuntimeError(
            f"대역폭이 설정에 닿지 않았다: 기대 {task.bandwidth_mhz} MHz, "
            f"실제 {sim.cfg.phy.bandwidth_mhz} MHz"
        )
    expected_vo = resolve_num_vo(task.num_sta, task.num_vo)
    actual_vo = sum(s.vo_enabled for s in sim.non_ap_stations)
    if members != expected_vo or actual_vo != expected_vo:
        raise RuntimeError(
            f"num_vo가 설정에 닿지 않았다: 기대 {expected_vo}, "
            f"실제 VO {actual_vo}, cfg_num_pedca {members}"
        )
    result = sim.run()
    summary = result.config_summary
    row: dict = {
        "combo": task.combo.label,
        "num_sta": task.num_sta,
        "seed": task.seed,
        **task.combo.pedca_fields(),
        "is_default": task.combo == DEFAULT_COMBO,
        "grid": task.grid,
        "num_vo": summary["num_vo"][0],
        "episode_us": task.episode_us,
        "vo_msdu_bytes": task.vo_msdu_bytes,
        "bandwidth_mhz": sim.cfg.phy.bandwidth_mhz,
        "cfg_sta_view": view.label,
        "cfg_pedca_aifsn": summary["pedca_aifsn"][0],
        "cfg_num_pedca": members,
        "cfg_ap_edca_cwmax_be": summary["ap_edca_params"][0]["cwmax"]["BE"],
        **oracle_kpi(result),
        "fingerprint": result_fingerprint(result),
    }
    row["wall_s"] = time.perf_counter() - started
    assert tuple(row) == RUN_COLUMNS  # 열 순서가 상수와 갈라지면 CSV가 조용히 어긋난다
    return row


# ======================================================================
# runs.csv 읽기·쓰기
# ======================================================================
_INT_COLUMNS = {
    "num_sta", "seed", *PARAM_COLUMNS, "num_vo", "episode_us", "vo_msdu_bytes",
    "bandwidth_mhz", "cfg_pedca_aifsn", "cfg_num_pedca", "cfg_ap_edca_cwmax_be",
}
_STR_COLUMNS = {"combo", "grid", "cfg_sta_view", "fingerprint"}
_BOOL_COLUMNS = {"is_default"}


def _number(text: str) -> int | float:
    """KPI 칸 — 정수로 쓴 것은 정수로, 나머지(소수·nan)는 float로 (쓴 그대로 되돌린다)."""
    try:
        return int(text)
    except ValueError:
        return float(text)


def _parse_row(raw: dict) -> dict | None:
    """CSV 한 행을 타입대로. 열이 빠졌거나 값이 깨졌으면(잘린 마지막 줄 등) None."""
    try:
        if raw.get(None) is not None:  # 열보다 값이 많다
            return None
        row: dict = {}
        for col in RUN_COLUMNS:
            value = raw.get(col)
            if value is None:
                return None
            if col in _STR_COLUMNS:
                if not value:
                    return None
                row[col] = value
            elif col in _BOOL_COLUMNS:
                if value not in ("True", "False"):
                    return None
                row[col] = value == "True"
            elif col in _INT_COLUMNS:
                row[col] = int(value)
            elif col == "worst_vo_sta":
                row[col] = int(value) if value else None
            else:
                row[col] = _number(value)
        if row["combo"] != Combo(**{c: row[c] for c in PARAM_COLUMNS}).label:
            return None
        return row
    except (ValueError, TypeError):
        return None


def load_runs(path: Path) -> tuple[list[dict], int]:
    """runs.csv → (유효한 행, 버린 행 수). 헤더가 `RUN_COLUMNS`와 다르면 ValueError."""
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = tuple(reader.fieldnames or ())
        if header != RUN_COLUMNS:
            raise ValueError(
                f"{path}: 열이 이 스크립트의 RUN_COLUMNS와 다르다 — 다른 판의 결과를 잇지 않는다. "
                f"새 --out을 쓰거나 --overwrite로 다시 돌릴 것.\n  파일: {header}\n  기대: {RUN_COLUMNS}"
            )
        rows, bad = [], 0
        for raw in reader:
            row = _parse_row(raw)
            if row is None:
                bad += 1
            else:
                rows.append(row)
    return rows, bad


def _format(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)  # 왕복이 정확하다 (nan은 'nan')
    return str(value)


def write_runs(path: Path, rows: Iterable[dict]) -> None:
    """runs.csv를 통째로 쓴다 (임시 파일 → 이름 바꾸기)."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(RUN_COLUMNS)
        for row in rows:
            writer.writerow([_format(row[c]) for c in RUN_COLUMNS])
    os.replace(tmp, path)


def append_run(path: Path, row: dict) -> None:
    """한 행을 덧붙이고 디스크까지 내린다 — 중단돼도 끝난 행은 남는다."""
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(RUN_COLUMNS)
        writer.writerow([_format(row[c]) for c in RUN_COLUMNS])
        f.flush()
        os.fsync(f.fileno())


# ======================================================================
# 계획
# ======================================================================
def plan_tasks(
    combos: Sequence[Combo],
    stas: Sequence[int],
    seeds: Sequence[int],
    *,
    episode_us: int,
    vo_msdu_bytes: int,
    grid: str,
    done: Iterable[tuple[str, int, int]] = (),
    bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
) -> list[Task]:
    """남은 실행 목록. **STA 수 내림차순**(긴 실행 먼저 — 병렬의 꼬리를 줄인다)."""
    skip = set(done)
    return [
        Task(combo, num_sta, seed, episode_us, vo_msdu_bytes, grid, bandwidth_mhz, num_vo)
        for num_sta in sorted(stas, reverse=True)
        for combo in combos
        for seed in seeds
        if (combo.label, num_sta, seed) not in skip
    ]


def task_cost_s(num_sta: int, episode_us: int) -> float:
    """예상 벽시계 (s, 12개 동시 실행 기준 — `_COST_*` 주석)."""
    return (_COST_A_S + _COST_B_S * num_sta) * episode_us / 1e6


def estimate_wall_s(tasks: Sequence[Task], workers: int) -> float:
    """이상적 분배를 가정한 전체 예상 (s)."""
    if not tasks:
        return 0.0
    return sum(task_cost_s(t.num_sta, t.episode_us) for t in tasks) / max(1, min(workers, len(tasks)))


# ======================================================================
# 요약
# ======================================================================
@dataclass
class ComboStat:
    """(조합, STA 수) 한 칸의 seed 간 통계."""

    combo: Combo
    num_sta: int
    rows: dict[int, dict]          # seed -> runs.csv 행
    complete: bool                 # 요청한 seed가 다 있고 주 지표가 전부 유한한가
    worst: dict                    # mean_ci95(최악 p95, us)
    means: dict = field(default_factory=dict)   # 보조 KPI의 seed 평균
    paired: dict | None = None     # mean_ci95(조합 − 기본값, us) — 같은 seed끼리
    gain_pct: float = float("nan")  # (기본값 평균 − 조합 평균) / 기본값 평균 × 100
    #: 같은 궤적 조합 수(자기 포함) — seed 전부에서 `fingerprint`가 같은 완전한 칸의 수.
    #: 실행 중 한 번도 쓰이지 않은 필드만 다른 조합은 비트 동일한 궤적을 밟는다
    #: (예: DS-CTS가 재시도되지 않으면 PSRC 2·3·4가 같다). 불완전한 칸은 0.
    equiv: int = 0


#: 요약 표에 싣는 보조 KPI (seed 평균).
_AUX_KEYS = (
    "worst_vo_p99_us", "pooled_vo_p95_us", "pooled_vo_p99_us", "vo_samples",
    "ds_transmitted", "pedca_txops", "be_txops", "ap_txop_share",
    "drops_retry", "drops_lifetime", "vo_drops_retry", "vo_drops_lifetime",
)
_MAIN = "worst_vo_p95_us"
_NAN = float("nan")


def _finite(value) -> bool:
    return value is not None and isinstance(value, (int, float)) and math.isfinite(value)


def combo_stats(
    rows: Sequence[dict],
    combos: Sequence[Combo],
    stas: Sequence[int],
    seeds: Sequence[int],
) -> dict[int, dict[str, ComboStat]]:
    """`{STA 수: {조합 label: ComboStat}}` (조합 순서 = 그리드 순서). 요청 밖 행은 무시한다."""
    wanted_seeds = set(seeds)
    index: dict[tuple[str, int], dict[int, dict]] = {}
    for row in rows:
        if row["seed"] in wanted_seeds:
            index.setdefault((row["combo"], row["num_sta"]), {})[row["seed"]] = row
    out: dict[int, dict[str, ComboStat]] = {}
    for n in stas:
        table: dict[str, ComboStat] = {}
        for combo in combos:
            per_seed = index.get((combo.label, n), {})
            if not per_seed:
                continue
            ordered = [per_seed[s] for s in seeds if s in per_seed]
            worst = mean_ci95([r[_MAIN] for r in ordered])
            complete = len(ordered) == len(seeds) and not worst["n_nan"]
            means = {}
            for key in _AUX_KEYS:
                vals = [r[key] for r in ordered]
                means[key] = sum(vals) / len(vals) if all(_finite(v) for v in vals) else _NAN
            table[combo.label] = ComboStat(combo, n, per_seed, complete, worst, means)
        default = table.get(DEFAULT_COMBO.label)
        for stat in table.values():
            if default is None:
                continue
            common = [s for s in seeds if s in stat.rows and s in default.rows]
            stat.paired = mean_ci95(
                [stat.rows[s][_MAIN] - default.rows[s][_MAIN] for s in common]
            )
            ref = default.worst["mean"]
            if _finite(ref) and ref and _finite(stat.worst["mean"]):
                stat.gain_pct = (ref - stat.worst["mean"]) / ref * 100.0
        classes: dict[tuple, int] = {}
        for stat in table.values():
            if stat.complete:
                key = tuple(stat.rows[s]["fingerprint"] for s in seeds)
                classes[key] = classes.get(key, 0) + 1
        for stat in table.values():
            if stat.complete:
                stat.equiv = classes[tuple(stat.rows[s]["fingerprint"] for s in seeds)]
        out[n] = table
    return out


def trajectory_classes(table: dict[str, ComboStat], seeds: Sequence[int]) -> int:
    """완전한 칸들의 궤적 동치류 수 (seed 전부의 지문 튜플이 같은 것끼리 하나)."""
    return len({
        tuple(s.rows[seed]["fingerprint"] for seed in seeds)
        for s in table.values() if s.complete
    })


def ranked(
    table: dict[str, ComboStat], where: Callable[[Combo], bool] | None = None
) -> list[ComboStat]:
    """완전한 칸만(`where`가 있으면 그 조합만), 최악 p95 seed 평균 오름차순.

    동률이면 **기본값이 먼저**, 그다음 그리드 순서 — 아무것도 기본값을 넘지 못하면 "최선"은
    기본값 자신이다(같은 궤적인 다른 조합을 최선이라 부르지 않는다).
    """
    complete = [
        s for s in table.values() if s.complete and (where is None or where(s.combo))
    ]
    return sorted(complete, key=lambda s: (s.worst["mean"], s.combo != DEFAULT_COMBO))


def best_of(
    table: dict[str, ComboStat], where: Callable[[Combo], bool] | None = None
) -> ComboStat | None:
    order = ranked(table, where)
    return order[0] if order else None


def standard_ds_slot(combo: Combo) -> bool:
    """BUG-17(2026-10-28) 전 코드에서도 DS-CTS 슬롯이 D2.0 §37.2.2 ¶2의 "2+DSr"이었던 조합인가 (= P-EDCA AIFSN 2).

    옛 코드는 DS-CTS 슬롯의 AIFSN을 `pedca.aifsn + DSr`로 계산했으므로(모듈 독스트링 "주의")
    그때 돌린 AIFSN 1 조합은 short contention만이 아니라 DS-CTS도 한 슬롯 앞당겼다. 요약은 이
    조건으로 거른 "AIFSN 2 한정" 최선·메뉴를 **참고로** 함께 싣는다(판정은 하지 않는다) — BUG-17
    뒤 코드로 돌린 결과에서는 AIFSN 1 행도 표준 모델이라 이 구분이 모델 차이가 아니다.
    """
    return combo.aifsn == 2


def heatmap_rows(
    stats: dict[int, dict[str, ComboStat]],
    combos: Sequence[Combo],
) -> list[dict]:
    """STA × 단면 × PSRC × QSRC. 단면 `best` = 최선 조합의 AIFSN·CW·CWds, `default` = D2.0 기본값."""
    psrcs = sorted({c.psrc_threshold for c in combos})
    qsrcs = sorted({c.qsrc_threshold for c in combos})
    out = []
    for n, table in stats.items():
        best = best_of(table)
        slices = [("best", best.combo if best else None), ("default", DEFAULT_COMBO)]
        for name, base in slices:
            if base is None:
                continue
            for p in psrcs:
                for q in qsrcs:
                    combo = base.with_(psrc_threshold=p, qsrc_threshold=q)
                    stat = table.get(combo.label)
                    out.append({
                        "num_sta": n,
                        "slice": name,
                        "aifsn": combo.aifsn,
                        "cwmin": combo.cwmin,
                        "cwmax": combo.cwmax,
                        "cwds": combo.cwds,
                        "psrc_threshold": p,
                        "qsrc_threshold": q,
                        "combo": combo.label,
                        "n": stat.worst["n"] if stat else 0,
                        "worst_p95_mean_us": stat.worst["mean"] if stat else _NAN,
                        "worst_p95_ci95_half_us": stat.worst["ci95_half"] if stat else _NAN,
                        "gain_vs_default_pct": stat.gain_pct if stat else _NAN,
                        "equiv": stat.equiv if stat else 0,
                        "is_best": bool(best and combo == best.combo),
                        "is_default": combo == DEFAULT_COMBO,
                    })
    return out


def menu_candidates(
    stats: dict[int, dict[str, ComboStat]],
    combos: Sequence[Combo],
    *,
    where: Callable[[Combo], bool] | None = None,
    menu: str = "spec",
    prefix: str = "M",
) -> list[dict]:
    """STA 수별 최선 + 기본값 + PSRC 변형 → 중복 제거 (첫 등장 순서, 출처는 합친다).

    `where`를 주면 "STA 수별 최선"을 그 조합 안에서만 고른다 (`standard_ds_slot` — 참고 메뉴).
    기본값·PSRC 변형은 둘 다 AIFSN 2라 어느 쪽에도 그대로 들어간다.
    """
    in_grid = {c.label for c in combos}
    sources: list[tuple[Combo, str]] = []
    for n, table in stats.items():
        best = best_of(table, where)
        if best is not None:
            sources.append((best.combo, f"best@{n}"))
    sources.append((DEFAULT_COMBO, "default"))
    for p in PSRC_VARIANTS:
        sources.append((DEFAULT_COMBO.with_(psrc_threshold=p), f"default-psrc{p}"))
    merged: dict[str, dict] = {}
    for combo, source in sources:
        if combo.label not in merged:
            merged[combo.label] = {"combo": combo, "sources": []}
        merged[combo.label]["sources"].append(source)
    out = []
    for i, entry in enumerate(merged.values(), start=1):
        combo: Combo = entry["combo"]
        row = {
            "menu": menu,
            "menu_id": f"{prefix}{i}",
            "combo": combo.label,
            **combo.pedca_fields(),
            "sources": ";".join(entry["sources"]),
            "in_grid": combo.label in in_grid,
        }
        for n, table in stats.items():
            stat = table.get(combo.label)
            row[f"worst_p95_mean_us_n{n}"] = stat.worst["mean"] if stat else _NAN
            row[f"worst_p95_ci95_half_us_n{n}"] = stat.worst["ci95_half"] if stat else _NAN
            row[f"gain_vs_default_pct_n{n}"] = stat.gain_pct if stat else _NAN
            row[f"equiv_n{n}"] = stat.equiv if stat else 0
        out.append(row)
    return out


def write_dict_csv(path: Path, rows: Sequence[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        columns = list(rows[0])
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_format(row[c]) for c in columns])


# ---- 표 그리기 -------------------------------------------------------
def _ms(us, digits: int = 2) -> str:
    return "nan" if not _finite(us) else f"{us / 1e3:.{digits}f}"


def _num(value, digits: int = 0) -> str:
    return "nan" if not _finite(value) else f"{value:.{digits}f}"


def _pct(value) -> str:
    return "nan" if not _finite(value) else f"{value:+.1f}"


def _mean_ci_ms(stats: dict) -> str:
    mean, low, high = stats["mean"], stats["ci95_low"], stats["ci95_high"]
    if not _finite(mean):
        return "nan"
    if not (_finite(low) and _finite(high)):
        return f"{_ms(mean)}"
    return f"{_ms(mean)} [{_ms(low)}, {_ms(high)}]"


def _params(combo: Combo) -> str:
    return (
        f"{combo.aifsn} | {combo.cwmin}/{combo.cwmax} | {combo.cwds} | "
        f"{combo.psrc_threshold} | {combo.qsrc_threshold}"
    )


_ROW_HEAD = (
    "| {first} | 조합 | AIFSN | CW | CWds | PSRC | QSRC | 최악 p95 ms mean [CI95] | 이득 % "
    "| paired Δ ms [CI95] | 최악 p99 ms | 합산 p95 ms | 합산 p99 ms | DS-CTS | P-EDCA TXOP "
    "| BE TXOP | AP 몫 | 폐기 (VO) | 같은 궤적 |"
)
_ROW_RULE = "|---|---|---:|---|---:|---:|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---:|"


def _row_line(first: str, stat: ComboStat) -> str:
    m = stat.means
    paired = "—" if stat.combo == DEFAULT_COMBO else (
        _mean_ci_ms(stat.paired) if stat.paired else "nan"
    )
    gain = "—" if stat.combo == DEFAULT_COMBO else _pct(stat.gain_pct)
    drops = m["drops_retry"] + m["drops_lifetime"]
    vo_drops = m["vo_drops_retry"] + m["vo_drops_lifetime"]
    return (
        f"| {first} | `{stat.combo.label}` | {_params(stat.combo)} | {_mean_ci_ms(stat.worst)} "
        f"| {gain} | {paired} | {_ms(m['worst_vo_p99_us'])} | {_ms(m['pooled_vo_p95_us'])} "
        f"| {_ms(m['pooled_vo_p99_us'])} | {_num(m['ds_transmitted'])} | {_num(m['pedca_txops'])} "
        f"| {_num(m['be_txops'])} | {_num(m['ap_txop_share'], 3)} | {_num(drops)} ({_num(vo_drops)}) "
        f"| {stat.equiv} |"
    )


def _heat_table(table: dict[str, ComboStat], base: Combo, combos: Sequence[Combo]) -> list[str]:
    psrcs = sorted({c.psrc_threshold for c in combos})
    qsrcs = sorted({c.qsrc_threshold for c in combos})
    lines = [
        "| PSRC \\ QSRC | " + " | ".join(str(q) for q in qsrcs) + " |",
        "|---|" + "---:|" * len(qsrcs),
    ]
    for p in psrcs:
        cells = []
        for q in qsrcs:
            stat = table.get(base.with_(psrc_threshold=p, qsrc_threshold=q).label)
            if stat is None:
                cells.append("—")
            else:
                gain = "" if stat.combo == DEFAULT_COMBO else f" ({_pct(stat.gain_pct)})"
                cells.append(f"{_ms(stat.worst['mean'])}{gain}")
        lines.append(f"| {p} | " + " | ".join(cells) + " |")
    return lines


def _counts_vs_default(
    table: dict[str, ComboStat], where: Callable[[Combo], bool] | None = None
) -> tuple[int, int, int]:
    """(기본값보다 평균이 낮은 조합 수, paired CI95 상한 < 0인 조합 수, 비교한 조합 수).

    완전한 칸만(`where`가 있으면 그 조합만) 센다. 기본값이 없거나 불완전하면 전부 0이다.
    """
    default = table.get(DEFAULT_COMBO.label)
    if default is None or not default.complete:
        return 0, 0, 0
    others = [
        s for s in table.values()
        if s.complete and s.combo != DEFAULT_COMBO and (where is None or where(s.combo))
    ]
    lower = sum(1 for s in others if s.worst["mean"] < default.worst["mean"])
    sure = sum(
        1 for s in others
        if s.paired and _finite(s.paired["ci95_high"]) and s.paired["ci95_high"] < 0
    )
    return lower, sure, len(others)


_OVERVIEW_HEAD = (
    "| STA (VO) | 기본값 최악 p95 ms mean [CI95] | 최선 조합 | AIFSN | CW | CWds | PSRC | QSRC "
    "| 최선 최악 p95 ms mean [CI95] | 이득 % | paired Δ ms [CI95] | 기본값보다 평균이 낮은 조합 "
    "| paired CI95 상한 < 0 |",
    "|---|---|---|---:|---|---:|---:|---:|---|---:|---|---:|---:|",
)


def _overview_rows(
    stats: dict[int, dict[str, ComboStat]], where: Callable[[Combo], bool] | None,
    num_vo: int | None = None,
) -> list[str]:
    """개요 표의 행 (STA 수마다 하나). `where`가 있으면 최선·개수를 그 조합 안에서만."""
    out = []
    for n, table in stats.items():
        default = table.get(DEFAULT_COMBO.label)
        best = best_of(table, where)
        lower, sure, others = _counts_vs_default(table, where)
        if best is None:
            best_cells = "— | | | | | | nan | nan | nan"
        elif best.combo == DEFAULT_COMBO:
            best_cells = f"`{best.combo.label}` | {_params(best.combo)} | {_mean_ci_ms(best.worst)} | — | —"
        else:
            best_cells = (
                f"`{best.combo.label}` | {_params(best.combo)} | {_mean_ci_ms(best.worst)} | "
                f"{_pct(best.gain_pct)} | {_mean_ci_ms(best.paired) if best.paired else 'nan'}"
            )
        out.append(
            f"| {n} ({resolve_num_vo(n, num_vo)}) | {_mean_ci_ms(default.worst) if default else 'nan'} | "
            f"{best_cells} | {lower} / {others} | {sure} / {others} |"
        )
    return out


def _menu_table(menu: Sequence[dict], stas: Sequence[int]) -> list[str]:
    lines = [
        "| ID | 조합 | AIFSN | CW | CWds | PSRC | QSRC | 출처 | "
        + " | ".join(f"STA {n}: ms (이득 %)" for n in stas) + " |",
        "|---|---|---:|---|---:|---:|---:|---|" + "---:|" * len(stas),
    ]
    for item in menu:
        combo = Combo(**{c: item[c] for c in PARAM_COLUMNS})
        cells = []
        for n in stas:
            mean = item.get(f"worst_p95_mean_us_n{n}", _NAN)
            gain = item.get(f"gain_vs_default_pct_n{n}", _NAN)
            cells.append(f"{_ms(mean)}" + ("" if combo == DEFAULT_COMBO else f" ({_pct(gain)})"))
        lines.append(
            f"| {item['menu_id']} | `{item['combo']}` | {_params(combo)} | {item['sources']} | "
            + " | ".join(cells) + " |"
        )
    return lines


def render_summary(
    stats: dict[int, dict[str, ComboStat]],
    combos: Sequence[Combo],
    *,
    grid: str,
    seeds: Sequence[int],
    episode_us: int,
    vo_msdu_bytes: int,
    bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
    menu: Sequence[dict],
    runs_total: int,
    menu_a2: Sequence[dict] = (),
    runs_present: int,
    wall_rows: Sequence[dict],
    elapsed_s: float | None = None,
    executed: int | None = None,
    selection: str | None = None,
) -> str:
    """summary.md 본문 (판정 없음 — 표만).

    `selection`: `--combos`로 그리드의 일부만 골랐을 때 그 설명(`selection_note`). None이면 그 줄이 없다.
    """
    stas = list(stats)
    lines: list[str] = [
        "# 정적 오라클 그리드 — 요약 (학습 사다리 0단, RQ1)",
        "",
        f"- 생성: {datetime.now():%Y-%m-%d %H:%M} · `experiments/oracle_grid.py`",
        f"- 그리드: **{grid}** ({len(combos)}조합) · STA {stas} × seed {list(seeds)} × "
        f"{episode_us / 1e6:g} s · {bandwidth_mhz} MHz · VO MSDU {vo_msdu_bytes} B · 기반 설정 = "
        "`intel_1144_config(pedca=True)` 위에 P-EDCA 필드 여섯 개만 주입 (env·창 없음, 결정 12(b))",
        f"- num_vo: {num_vo if num_vo is not None else 'None (원문 표)'} · 실제 STA→VO {dict((n, resolve_num_vo(n, num_vo)) for n in stas)}",
        *([f"- 조합 선택: {selection}"] if selection else []),
        f"- 실행: {runs_present} / {runs_total}회가 runs.csv에 있음"
        + (
            "" if elapsed_s is None
            else " · 이번 호출은 요약만 다시 썼다 (실행 0회)" if not executed
            else f" · 이번 호출 {executed}회, 벽시계 {elapsed_s / 60:.1f}분"
        ),
        "- 주 지표: 최악 VO STA p95 (STA별 p95 선형 보간의 최댓값 — 하네스 `kpi`와 같은 정의). 지연 단위 ms.",
        "- CI95: seed 간 t 분포 (하네스 `report.mean_ci95`; seed 3개면 t = 4.303).",
        "- 이득 % = (기본값 평균 − 조합 평균) / 기본값 평균 × 100 — 양수 = 기본값보다 낮다 (점추정).",
        "- paired Δ = 같은 seed에서 (조합 − 기본값)의 평균과 CI95 — 음수 = 기본값보다 낮다 (CRN).",
        f"- 기본값 = D2.0 Table 37-1 `{DEFAULT_COMBO.label}`. 최선 = 완전한 칸(seed 전부·유한) 중 "
        "최악 p95 seed 평균 최소 — 같은 seed로 고른 값이라 선택 편향만큼 낙관적이다.",
        "- 폐기 열 = 재시도 한도 + lifetime 폐기(전 STA·전 AC), 괄호는 VO STA의 AC_VO.",
        "- **AIFSN 주의**: BUG-17(2026-10-28) 전 코드는 DS-CTS 슬롯 AIFSN을 `pedca.aifsn + DSr`로 "
        "두어 AIFSN 1 조합은 DS-CTS도 한 슬롯 앞당겼다(D2.0/D2.1 §37.2.2 ¶2는 2+DSr 고정, P-EDCA "
        "AIFSN은 ¶3의 short contention용 — 지금 코드는 표준대로다). 그 전에 만든 결과의 AIFSN 1 행은 "
        "stale이고, 그래서 **AIFSN 2 한정** 최선·메뉴를 참고로 함께 싣는다.",
        "- **판정 없음** — 표만 싣는다.",
        "",
        "## 기본값 vs 최선 — STA 수별",
        "",
        *_OVERVIEW_HEAD,
    ]
    lines += _overview_rows(stats, None, num_vo)
    lines += [
        "",
        "### AIFSN 2 한정 최선 (참고 — DS-CTS 슬롯이 표준 2+DSr인 조합만)",
        "",
        *_OVERVIEW_HEAD,
        *_overview_rows(stats, standard_ds_slot, num_vo),
    ]
    for n, table in stats.items():
        default = table.get(DEFAULT_COMBO.label)
        best = best_of(table)
        incomplete = sum(1 for s in table.values() if not s.complete)
        lines += ["", f"## STA {n} (VO {resolve_num_vo(n, num_vo)})", ""]
        lines.append(
            f"궤적 동치류 {trajectory_classes(table, seeds)}개 (완전한 조합 "
            f"{sum(1 for s in table.values() if s.complete)}개 중) — '같은 궤적' 열 = seed 전부에서 "
            "지문(`fingerprint`)이 같은 조합 수(자기 포함)."
        )
        lines.append("")
        if incomplete or len(table) < len(combos):
            lines.append(
                f"_불완전: 행이 없는 조합 {len(combos) - len(table)}개, seed 누락·NaN인 조합 "
                f"{incomplete}개 — 순위에서 뺐다._"
            )
            lines.append("")
        lines += [_ROW_HEAD.format(first="행"), _ROW_RULE]
        if default:
            lines.append(_row_line("기본값", default))
        if best:
            lines.append(_row_line("최선", best))
        best_a2 = best_of(table, standard_ds_slot)
        if best_a2 and best_a2 is not best:
            lines.append(_row_line("최선 (AIFSN 2 한정)", best_a2))
        lines += ["", f"### 상위 {TOP_N}", "", _ROW_HEAD.format(first="순위"), _ROW_RULE]
        for rank, stat in enumerate(ranked(table)[:TOP_N], start=1):
            lines.append(_row_line(str(rank), stat))
        if best:
            lines += [
                "",
                f"### PSRC × QSRC — 최선 단면 (AIFSN {best.combo.aifsn}, CW "
                f"{best.combo.cwmin}/{best.combo.cwmax}, CWds {best.combo.cwds}) — 최악 p95 ms (이득 %)",
                "",
                *_heat_table(table, best.combo, combos),
            ]
        lines += [
            "",
            f"### PSRC × QSRC — D2.0 기본값 단면 (AIFSN {DEFAULT_COMBO.aifsn}, CW "
            f"{DEFAULT_COMBO.cwmin}/{DEFAULT_COMBO.cwmax}, CWds {DEFAULT_COMBO.cwds}) — 최악 p95 ms (이득 %)",
            "",
            *_heat_table(table, DEFAULT_COMBO, combos),
        ]
    lines += [
        "",
        f"## 메뉴 후보 — STA 수별 최선 + 기본값 + PSRC 변형 {list(PSRC_VARIANTS)}, 중복 제거 뒤 K = {len(menu)}",
        "",
        *_menu_table(menu, stas),
    ]
    if menu_a2:
        lines += [
            "",
            f"### 참고: AIFSN 2 한정 메뉴 후보 (STA 수별 최선을 AIFSN 2 안에서), K = {len(menu_a2)}",
            "",
            *_menu_table(menu_a2, stas),
        ]
    lines += ["", "## 벽시계 (runs.csv의 wall_s — 실행 하나의 설정 생성부터 KPI까지)", "",
              "| STA | 실행 수 | 평균 s | 최대 s | 합 h |", "|---:|---:|---:|---:|---:|"]
    for n in stas:
        walls = [r["wall_s"] for r in wall_rows if r["num_sta"] == n]
        if walls:
            lines.append(
                f"| {n} | {len(walls)} | {sum(walls) / len(walls):.1f} | {max(walls):.1f} "
                f"| {sum(walls) / 3600:.2f} |"
            )
    lines.append("")
    return "\n".join(lines)


def summarize_dir(
    out_dir: Path,
    combos: Sequence[Combo],
    *,
    grid: str,
    stas: Sequence[int],
    seeds: Sequence[int],
    episode_us: int,
    vo_msdu_bytes: int,
    bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
    elapsed_s: float | None = None,
    executed: int | None = None,
    selection: str | None = None,
) -> str:
    """runs.csv → summary.md · heatmap_psrc_qsrc.csv · menu_candidates.csv. 본문을 돌려준다.

    `selection`은 `render_summary`로 그대로 넘긴다(`--combos` 설명, None이면 없음).
    요청한 축(조합·STA·seed)과 설정(에피소드 길이·MSDU·대역폭) 밖의 행은 무시한다.
    """
    rows, _bad = load_runs(out_dir / RUNS_CSV)
    wanted = {c.label for c in combos}
    rows = [
        r for r in rows
        if r["combo"] in wanted and r["num_sta"] in stas and r["seed"] in seeds
        and r["episode_us"] == episode_us and r["vo_msdu_bytes"] == vo_msdu_bytes
        and r["bandwidth_mhz"] == bandwidth_mhz
        and r["num_vo"] == resolve_num_vo(r["num_sta"], num_vo)
    ]
    stats = combo_stats(rows, combos, stas, seeds)
    menu = menu_candidates(stats, combos)
    menu_a2 = menu_candidates(
        stats, combos, where=standard_ds_slot, menu="aifsn2-only", prefix="A"
    )
    write_dict_csv(out_dir / HEATMAP_CSV, heatmap_rows(stats, combos))
    write_dict_csv(out_dir / MENU_CSV, menu + menu_a2)
    text = render_summary(
        stats, combos, grid=grid, seeds=seeds, episode_us=episode_us,
        vo_msdu_bytes=vo_msdu_bytes, bandwidth_mhz=bandwidth_mhz, num_vo=num_vo, menu=menu, menu_a2=menu_a2,
        runs_total=len(combos) * len(stas) * len(seeds), runs_present=len(rows),
        wall_rows=rows, elapsed_s=elapsed_s, executed=executed, selection=selection,
    )
    (out_dir / SUMMARY_MD).write_text(text, encoding="utf-8")
    return text


# ======================================================================
# 실행 묶음
# ======================================================================
def bandwidth_note(bandwidth_mhz: int) -> str:
    """dry-run·진행 로그에 붙이는 대역폭 꼬리. 기본(`BANDWIDTH_MHZ`)이면 빈 문자열 —
    `--bandwidth` 이전과 출력이 같다(`--combos`가 없을 때 "조합 선택" 줄이 없는 것과 같은 규칙)."""
    return "" if bandwidth_mhz == BANDWIDTH_MHZ else f", {bandwidth_mhz} MHz"


def _order_key(combos: Sequence[Combo]) -> Callable[[dict], tuple]:
    position = {c.label: i for i, c in enumerate(combos)}
    return lambda r: (position.get(r["combo"], len(position)), r["combo"], r["num_sta"], r["seed"])


def check_resume_timing(out_dir: Path, timing: dict, *, resume: bool, overwrite: bool) -> None:
    """이어 돌릴 runs.csv가 있으면 config.json의 `simulator_timing`이 지금 코드와 같아야 한다.

    키가 없는 config.json(타이밍 키 이전 실행)은 지금 코드도 타이밍 키가 없을 때만 같은 것으로 본다."""
    if overwrite or not resume or not (out_dir / RUNS_CSV).exists():
        return
    path = out_dir / CONFIG_JSON
    old = json.loads(path.read_text(encoding="utf-8")).get("simulator_timing", {}) if path.exists() else {}
    if old != timing:
        raise ValueError(
            f"{out_dir}의 기존 행은 시뮬레이터 타이밍 {rerun_chain.identity_label(old)}, 지금 코드는 "
            f"{rerun_chain.identity_label(timing)} — 섞지 않는다. 다른 --out을 쓸 것"
        )


def prepare_out(
    out_dir: Path, *, resume: bool, overwrite: bool, episode_us: int, vo_msdu_bytes: int,
    bandwidth_mhz: int = BANDWIDTH_MHZ, num_vo: int | None = None,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """out_dir을 실행할 수 있는 상태로 — 이미 있는 행(resume)을 돌려준다.

    - runs.csv가 없으면 빈 목록.
    - 있는데 resume·overwrite 둘 다 아니면 FileExistsError (1.5 h 결과를 조용히 덮지 않는다).
    - overwrite면 지우고 빈 목록. resume면 읽고, 깨진 행(잘린 마지막 줄 등)을 걸러 다시 쓴다.
      에피소드 길이·MSDU·대역폭이 다른 행이 있으면 ValueError (실험을 섞지 않는다).
    """
    path = out_dir / RUNS_CSV
    if not path.exists():
        return []
    if overwrite:
        path.unlink()
        return []
    if not resume:
        raise FileExistsError(
            f"{path}가 이미 있다 — 이어서 돌리려면 --resume, 처음부터면 --overwrite, "
            "아니면 다른 --out을 줄 것"
        )
    rows, bad = load_runs(path)
    check_density_rows(rows, num_vo, path)
    expected = dict(zip(_SETTING_COLUMNS, (episode_us, vo_msdu_bytes, bandwidth_mhz)))
    clash = sorted({
        tuple(r[k] for k in _SETTING_COLUMNS) for r in rows
        if any(r[k] != v for k, v in expected.items())
    })
    if clash:
        raise ValueError(
            f"{path}에 설정이 다른 행이 있다 {_SETTING_COLUMNS} = {clash}, "
            f"지금은 {tuple(expected.values())} — 섞지 않는다. 다른 --out을 쓸 것"
        )
    keys = [(r["combo"], r["num_sta"], r["seed"]) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{path}에 같은 (조합, STA, seed) 행이 두 번 있다 — 손으로 고칠 것")
    if bad:
        log(f"경고: {path}에서 깨진 행 {bad}개를 버리고 다시 썼다 (중단 시 잘린 줄)")
        write_runs(path, rows)
    return rows


def execute(
    tasks: Sequence[Task],
    workers: int,
    on_row: Callable[[Task, dict], None],
) -> None:
    """작업을 돌린다. workers 1이면 현재 프로세스, 아니면 프로세스 풀(`run_many`와 같은 형태).

    `run_many`를 쓰지 않는 이유: 실행마다 벽시계(`wall_s`)를 재고, 시뮬레이터 객체에서 STA
    뷰를 되읽고, 무거운 `RunResult`(BE 지연 리스트까지)를 부모로 보내지 않고 워커에서 행으로
    줄이기 위해서다. 실패하면 남은 작업을 취소하고 첫 오류를 다시 던진다 — 끝난 행은
    `on_row`가 이미 디스크에 썼으므로 `--resume`으로 잇는다.
    """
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


def run_grid(
    combos: Sequence[Combo],
    *,
    grid: str,
    stas: Sequence[int],
    seeds: Sequence[int],
    episode_us: int,
    vo_msdu_bytes: int,
    workers: int,
    out_dir: Path,
    resume: bool = False,
    overwrite: bool = False,
    log: Callable[[str], None] = print,
    selection: str | None = None,
    bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
) -> tuple[str, int, float]:
    """계획 → 실행(행마다 runs.csv에 덧붙임) → 결정적 순서로 다시 쓰기 → 요약.

    `selection`: `--combos`로 고른 경우 요약에 싣는 설명(`selection_note`). None이면 없다.
    `bandwidth_mhz`: 채널 대역폭(`--bandwidth`) — 설정·resume 검사·요약에 그대로 쓴다.

    Returns:
        (summary 본문, 이번에 돌린 실행 수, 벽시계 s).
    """
    for n in stas:
        resolve_num_vo(n, num_vo)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 표준 타이밍 재실행(결정 126·127): runs.csv 행에는 타이밍 열이 없다 — config.json에 시뮬레이터 타이밍 식별 정보를
    # 싣고, 이어 돌리기(resume)는 같은 타이밍일 때만 한다(13 µs 행과 16 µs 행을 한 파일에 섞지 않는다).
    timing = rerun_chain.probe_identity()
    check_resume_timing(out_dir, timing, resume=resume, overwrite=overwrite)
    existing = prepare_out(
        out_dir, resume=resume, overwrite=overwrite,
        episode_us=episode_us, vo_msdu_bytes=vo_msdu_bytes, bandwidth_mhz=bandwidth_mhz, num_vo=num_vo, log=log,
    )
    done_keys = [(r["combo"], r["num_sta"], r["seed"]) for r in existing]
    tasks = plan_tasks(
        combos, stas, seeds, episode_us=episode_us, vo_msdu_bytes=vo_msdu_bytes,
        grid=grid, done=done_keys, bandwidth_mhz=bandwidth_mhz, num_vo=num_vo,
    )
    metadata = dict(num_vo=num_vo, resolved_num_vo={str(n): resolve_num_vo(n, num_vo) for n in stas},
                    stas=list(stas), seeds=list(seeds), grid=grid, combos=[c.label for c in combos],
                    episode_us=episode_us, vo_msdu_bytes=vo_msdu_bytes, bandwidth_mhz=bandwidth_mhz,
                    simulator_timing=timing)
    (out_dir / CONFIG_JSON).write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = len(combos) * len(stas) * len(seeds)
    log(
        f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 시작 — grid={grid} ({len(combos)}조합) × STA {list(stas)} "
        f"× seed {list(seeds)} × {episode_us / 1e6:g} s, MSDU {vo_msdu_bytes} B"
        f"{bandwidth_note(bandwidth_mhz)}{'' if num_vo is None else f', num_vo {num_vo}'}: 전체 {total}회 중 "
        f"남은 {len(tasks)}회, workers {workers}, 예상 {estimate_wall_s(tasks, workers) / 60:.0f}분"
    )
    path = out_dir / RUNS_CSV
    started = time.time()
    cost_total = sum(task_cost_s(t.num_sta, t.episode_us) for t in tasks)
    progress = {"done": 0, "cost": 0.0}

    def on_row(task: Task, row: dict) -> None:
        append_run(path, row)
        progress["done"] += 1
        progress["cost"] += task_cost_s(task.num_sta, task.episode_us)
        elapsed = time.time() - started
        rate = progress["cost"] / elapsed if elapsed > 0 else 0.0
        eta = (cost_total - progress["cost"]) / rate if rate > 0 else float("nan")
        log(
            f"  [{progress['done']:4d}/{len(tasks)}] {elapsed / 60:6.1f}분  n{task.num_sta:<2d} "
            f"s{task.seed} {task.combo.label:<22s} {row['wall_s']:6.1f}s  "
            f"worst p95 {_ms(row['worst_vo_p95_us'])} ms  ETA {eta / 60:5.1f}분"
        )

    execute(tasks, workers, on_row)
    elapsed = time.time() - started

    if not path.exists():
        write_runs(path, [])
    rows, _ = load_runs(path)
    write_runs(path, sorted(rows, key=_order_key(combos)))
    text = summarize_dir(
        out_dir, combos, grid=grid, stas=stas, seeds=seeds, episode_us=episode_us,
        vo_msdu_bytes=vo_msdu_bytes, bandwidth_mhz=bandwidth_mhz, num_vo=num_vo, elapsed_s=elapsed,
        executed=len(tasks), selection=selection,
    )
    log(
        f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 끝 — 이번 {len(tasks)}회, 벽시계 {elapsed / 60:.1f}분. "
        f"결과: {out_dir}"
    )
    return text, len(tasks), elapsed


# ======================================================================
# CLI
# ======================================================================
def _int_list(text: str) -> list[int]:
    values = [int(v) for v in text.split(",") if v.strip()]
    if not values or len(set(values)) != len(values):
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 중복 없는 정수여야 한다: {text!r}")
    return values


def _name_list(text: str) -> list[str]:
    """`--combos`의 값 — 쉼표로 구분한 조합 이름. 빈 목록은 거부(중복·없는 이름은 `select_combos`)."""
    names = [v.strip() for v in text.split(",") if v.strip()]
    if not names:
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 조합 이름이어야 한다: {text!r}")
    return names


def selection_note(selected: Sequence[Combo], grid: str) -> str:
    """`--combos`로 고른 조합의 설명 — dry-run·summary.md에 싣는다."""
    return (
        f"`--combos` {len(selected)} / {len(GRIDS[grid]())}조합 ("
        + ", ".join(f"`{c.label}`" for c in selected) + ")"
    )


def dry_run_text(
    combos: Sequence[Combo], tasks: Sequence[Task], *, grid: str, stas: Sequence[int],
    seeds: Sequence[int], episode_us: int, vo_msdu_bytes: int, workers: int, out_dir: Path,
    existing: int, selection: str | None = None, bandwidth_mhz: int = BANDWIDTH_MHZ,
    num_vo: int | None = None,
) -> str:
    total = len(combos) * len(stas) * len(seeds)
    lines = [
        f"dry-run — grid={grid}: {len(combos)}조합 (기본값 {DEFAULT_COMBO.label} 포함: "
        f"{DEFAULT_COMBO in combos}), STA {list(stas)} × seed {list(seeds)} × {episode_us / 1e6:g} s, "
        f"MSDU {vo_msdu_bytes} B{bandwidth_note(bandwidth_mhz)}",
        *([f"  조합 선택: {selection}"] if selection else []),
        f"  전체 {total}회, runs.csv에 이미 {existing}회, 남은 {len(tasks)}회",
    ]
    for n in sorted(stas):
        sub = [t for t in tasks if t.num_sta == n]
        lines.append(
            f"  STA {n:2d}{'' if num_vo is None else f' (VO {num_vo})'}: {len(sub):4d}회 × 약 {task_cost_s(n, episode_us):.0f} s"
        )
    lines.append(
        f"  예상 벽시계 ≈ {estimate_wall_s(tasks, workers) / 3600:.2f} h (workers {workers}, "
        "12개 동시 실행 기준 모형 — 실측은 부하에 따라 다르다)"
    )
    if num_vo is not None:
        lines.append(f"  num_vo={num_vo}: 모든 STA 수에 적용. 비용 모형은 원문 표 밀도 실측이며 밀도별 보정은 없다")
    if bandwidth_mhz != BANDWIDTH_MHZ:
        lines.append(
            f"  주의: 예상 시간 모형은 {BANDWIDTH_MHZ} MHz 실측에서 맞춘 것이다 — "
            f"{bandwidth_mhz} MHz(--bandwidth)의 단가는 스모크로 잴 것"
        )
    lines.append(f"  결과 디렉터리: {out_dir} (dry-run은 아무것도 쓰지 않는다)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--coarse", dest="grid", action="store_const", const="coarse",
                      help="거친 그리드 72조합 (기본)")
    kind.add_argument("--full", dest="grid", action="store_const", const="full",
                      help="§9.4.2.360.3 전수 720조합")
    parser.set_defaults(grid="coarse")
    parser.add_argument("--workers", type=int, default=WORKERS, help=f"프로세스 수 (기본 {WORKERS})")
    parser.add_argument("--seeds", type=_int_list, default=list(SEEDS), help="예: 1,2,3")
    parser.add_argument("--stas", type=_int_list, default=list(STA_COUNTS), help="예: 4,8,12,16")
    parser.add_argument("--num-vo", type=int, default=None, help="VO/P-EDCA 수 (기본 None=원문 표, 모든 --stas에 적용)")
    parser.add_argument("--episode-s", type=float, default=EPISODE_S, help="실행 길이 (s)")
    parser.add_argument("--msdu", type=int, default=VO_MSDU_BYTES, help="VO MSDU (B), 보조 16000")
    parser.add_argument(
        "--bandwidth", type=int, default=BANDWIDTH_MHZ,
        help=f"채널 대역폭 MHz (기본 {BANDWIDTH_MHZ} = DESIGN-traffic §10.2 결정 1; 20 = 0467r1 원문 "
             "설정, 작업 4b). 시뮬레이터 PHY가 아는 값만 받는다",
    )
    parser.add_argument(
        "--combos", type=_name_list, default=None,
        help="조합 이름 목록(쉼표 구분, 예: a2_cw1-3_ds0_p2_q1,a2_cw7-7_ds0_p1_q2) — 열거한 그리드에서 "
             "이 조합만 돌린다(그리드 순서 유지, 없는 이름은 거부)",
    )
    parser.add_argument("--out", default=None, help=f"결과 디렉터리 (기본 {DEFAULT_OUT})")
    parser.add_argument("--dry-run", action="store_true", help="조합 수·예상 시간만")
    parser.add_argument("--resume", action="store_true",
                        help="runs.csv에 있는 (조합, STA, seed)는 건너뛴다 (남은 게 없으면 요약만)")
    parser.add_argument("--overwrite", action="store_true", help="runs.csv가 있어도 처음부터")
    args = parser.parse_args(argv)

    if args.resume and args.overwrite:
        parser.error("--resume과 --overwrite는 함께 쓸 수 없다")
    if args.workers < 1:
        parser.error("--workers는 1 이상")
    if args.episode_s <= 0 or args.msdu <= 0:
        parser.error("--episode-s·--msdu는 양수")
    try:
        data_tones(args.bandwidth)  # 시뮬레이터 PHY의 대역폭 표 (phy._DATA_TONES) — 두 곳에 적지 않는다
    except ValueError as exc:
        parser.error(f"--bandwidth: {exc}")
    for n in args.stas:
        try:
            resolve_num_vo(n, args.num_vo)
        except ValueError as exc:
            parser.error(str(exc))
    episode_us = int(round(args.episode_s * 1e6))
    out_dir = Path(args.out) if args.out else DEFAULT_OUT
    combos = GRIDS[args.grid]()
    selection = None
    if args.combos is not None:  # 열거 뒤 필터 (그리드 순서 유지)
        try:
            combos = select_combos(combos, args.combos)
        except ValueError as exc:
            parser.error(str(exc))
        selection = selection_note(combos, args.grid)

    if args.dry_run:
        existing: list[dict] = []
        path = out_dir / RUNS_CSV
        if args.resume and path.exists():
            try:
                existing, _ = load_runs(path)
                check_density_rows(existing, args.num_vo, path)
            except ValueError as exc:
                parser.error(str(exc))
            existing = [
                r for r in existing
                if r["episode_us"] == episode_us and r["vo_msdu_bytes"] == args.msdu
                and r["bandwidth_mhz"] == args.bandwidth
            ]
        tasks = plan_tasks(
            combos, args.stas, args.seeds, episode_us=episode_us, vo_msdu_bytes=args.msdu,
            grid=args.grid, done=[(r["combo"], r["num_sta"], r["seed"]) for r in existing],
            bandwidth_mhz=args.bandwidth, num_vo=args.num_vo,
        )
        print(dry_run_text(
            combos, tasks, grid=args.grid, stas=args.stas, seeds=args.seeds,
            episode_us=episode_us, vo_msdu_bytes=args.msdu, workers=args.workers,
            out_dir=out_dir, existing=len(existing), selection=selection,
            bandwidth_mhz=args.bandwidth, num_vo=args.num_vo,
        ))
        if path.exists() and not args.resume:
            print(f"  주의: {path}가 이미 있다 — 실제 실행에는 --resume 또는 --overwrite가 필요하다")
        return 0

    try:
        text, _, _ = run_grid(
            combos, grid=args.grid, stas=args.stas, seeds=args.seeds, episode_us=episode_us,
            vo_msdu_bytes=args.msdu, workers=args.workers, out_dir=out_dir,
            resume=args.resume, overwrite=args.overwrite,
            log=lambda msg: print(msg, file=sys.stderr, flush=True),
            selection=selection, bandwidth_mhz=args.bandwidth, num_vo=args.num_vo,
        )
    except (FileExistsError, ValueError) as exc:
        parser.error(str(exc))
    print(text)
    print("이 스크립트는 표만 싣는다 — 밀도 축 판정은 density_judgment.py와 DESIGN-agent-policy §6.6 참조.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
