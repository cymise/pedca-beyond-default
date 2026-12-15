"""결정 71·102 2단계 — 3GPP TR 38.838 AR 상향 영상 Model 1 트래픽(`tr38838m1`)의 S3 상한(P1\\*·P2) 러너.

무엇을 하나
-----------
16000 B 펼쳐 넣기의 K = 15 S3 상한 파이프라인(`s3_menu_v2` 선택 규칙 → `s3_menu_v2_beguard` 보호 판 → `s3_menu_v2_off` 끔 항목)을
**같은 규칙·같은 코드**로 3GPP Model 1 트래픽에 다시 돈다(DESIGN-agent-policy §7.21 "2단계 설계", 구현 기록 §7.22). 판정하지 않는다.

- **항목** = 메뉴 K = 15(`s3_menu_v2_off.items15()` — 메뉴 v2 7 × BE AIFSN {3, 5} + 끔 `nopedca_be3`, 끔이 맨 뒤 = 동률 순서).
- **정적 선택** 15항목 × 조성 3(VO4·BE12, VO12·BE12, VO12·BE0) × seed 1–3 = 135. 정적 값 = 하네스 [1, 18) s 최악 VO STA p95
  (`secondary.harness_worst_vo_p95_us`), 보호 판용 = BE 성공 바이트(`be.model_success_bytes`, 결정 44).
- **전환 선택** 15항목 × S3a·S3b × seed 1–3 = 90(항목 하나를 끝까지 고정). 값 = 구간 p95 셋(`phases[*].worst_vo_p95_us`).
- **선택(`freeze`, CPython)** — 기존 함수를 그대로 부른다: 원래 판 = `s3_menu_v2.select_payload`, 보호 판 = `s3_menu_v2_beguard.be_guard` +
  `select_payload_guarded`(결정 74 0.9배, 정확한 유리수), 결정 66 이어받기, 동률 = 항목 순서. K15 모듈의 `select_both`와 같은 값(시험).
- **평가(seed 19–23, 결정 55)** 후보 70 = P0·AGILE HIGH·AGILE LOW × S3a·S3b × 5(판과 무관) + 두 판 × P1\\*·P2 × S3a·S3b × 5. 보호 판의
  일정이 같은 칸의 원래 판 일정과 같으면 그 기록을 다시 쓴다(`eval_plan.json`의 `bindings[*].action == "reuse"` — K15 모듈과 같은 재사용).
- **관문 compat-16000**(`run --subset gate` → `compat`): 새 측정 경로를 `traffic = spread16000`으로 돌려 기존 기록을 **바이트 단위로**
  재현하는지 본다 — K14 S3 상한 관문과 같은 작업(정적 VO4·BE12 M4·M6, VO12·BE0 M4·M4+BE5, 전환 S3a M4·M6, seed 1, 16000 B)과 K15
  정적 끔 재실행(VO12·BE12 seed 1)·K15 보호 판 S3a P2 seed 19(`off-060`). 규칙 = 결과(`task` 빼고)·RL 부가 파일(실행 식별 빼고) 정확히,
  합 유래 실수만 상대 1e-12, 작업 물리 축·고정(binding) 같음. **PASS 전에는 3GPP 작업을 배정하지 않는다.**

측정 경로 — 기존 측정 함수의 사본, 바꾸는 곳 넷
--------------------------------------------
기존 측정 함수(`cwds_screen.measure` — 정적 켬, 결정 72 파생 원문 — 정적 끔, `s3_menu_v2.measure_transition` — 전환)는 함수 안에서 VO 플로우·
입력 기록·묶음 진단을 직접 부르므로 이름을 다시 묶는 것만으로는 트래픽을 바꿀 수 없다. 그래서 **원문을 읽어 정확히 한 번씩 나오는 줄 묶음만
바꾼 사본**을 원래 파일 이름으로 컴파일한다(`cwds_be_nopedca.derived_measure_source`와 같은 방식 — 바꿀 줄이 정확히 한 번이 아니면 멈춘다):

1. **빌더**: 전역 이름 `build_scenario`·`build_transition_scenario`를 트래픽을 아는 판으로 묶는다(`spread16000`이면 기존 함수 그대로).
2. **플로우 확인**: 정적은 `inspect` 람다가 `_traffic_capture`(실제 VO 플로우 = 작업의 트래픽, BE TXOP 범위)를, 전환은 `_traffic_flow_info`를 부른다.
3. **입력 기록** · 4. **프레임 진단**: `traffic == tr38838m1`이면 `tr38838_inputs.input_data`(입력 기록)와 `tr38838_metrics.frame_metrics`
   (프레임 완료 p95·PDB 만족률 — 결정 109 정의, 주 PDB 30 ms + 보조 10 ms)로, 아니면 원래 분기 그대로.

`spread16000`이면 원래 코드와 같은 문장만 실행된다 — 그 증거가 관문 compat-16000(바이트 재현)과 시험(짧은 시간 축의 실제 실행)이다.
3GPP 경로의 확인: 입력 기록 = 실제 큐 투입(다중집합 — 폐기가 있어도), 성공 시각 = 하네스 창별 원표본, 폐기가 없으면 FIFO 순서까지.
VO 폐기가 있으면 실행을 실패로 두지 않고 프레임 완료를 None + 이유로 남긴다(PDB는 폐기를 불만족으로 센다 — §7.21 "못 확인한 것").

트래픽 기록 — 섞이면 거부
------------------------
계획 `traffic` = {이름, 지터, `Tr38838Model1Flow(지터).params()`}, `source_sha`에 `tr38838_inputs.py`·`tr38838_metrics.py`(TR 상수 블록이 바뀌면
SHA가 바뀌어 `run`이 멈춘다 — 원문 대조로 상수를 고치면 새 계획). 작업마다 `traffic`(관문만 `spread16000`), 기록마다 실제 플로우
(`vo_flow` — 정적은 `measurement.vo_flow`). 완료 기록 검증이 작업·계획·기록의 트래픽이 같은지 본다. 선택·고정·요약은 이 계획의 기록만 읽는다.

명령 (실행 순서 — experiments/README "3GPP TR 38.838 S3 상한 (결정 71·102 2단계)")
------------------------------------------------------------------------------
`plan`(CPython, 소스 커밋 필요, `--dry-run`은 쓰지 않고 수·예상 시간만) → `run --subset gate`(PyPy 가능) → `compat`(CPython) →
`run --subset selection` → `freeze`(CPython) → `run --subset evaluation`('실행' 칸만) → `run --subset cpython-crosscheck`(CPython, 다른 폴더) →
`crosscheck` → `summarize` → `audit`. RL·규칙 평가는 `eval_menu_rl_s3_tr.py`, 응용 모델 일반화 표는 `tr38838_capture.py`.

결정 116 — 지터 켬(`plan --jitter`, 기본 끔)
-----------------------------------------
`plan --jitter`는 TR 38.838 Table 5.1.1.2-1의 선택 값(절단 정규, 표준편차 2 ms, 범위 [−4, 4] ms — `tr38838_inputs.JITTER_STD_US`·
`JITTER_MAX_US`, 이미 시험된 `Tr38838Model1Flow(jitter=True)` 경로)으로 계획을 만든다. 계획 `traffic`·설계 `traffic`이 `jitter = true`,
3GPP 작업 전부(정적·전환 선택·평가 후보)가 `jitter = true`, 설계 `decisions`에 "116"이 붙는다. 관문 compat-16000 작업(16000 B, 지터 없음)은
그대로다(경로 확인이라 지터와 무관). 플래그가 없으면 계획은 지금과 바이트 단위로 같다(결정 102 기본값 — 시험이 고정). 계획을 읽는
쪽(`load_plan`)은 계획에 실린 지터로 트래픽·설계·작업 목록을 다시 만들어 맞대므로 지터 계획과 기본 계획이 섞이지 않는다. 결정 116은 관문과
정적 셀만 돈다(`run --subset gate` → `compat` → `run --subset selection-static`, 비교 표는 `tr38838_static_compare.py`). 전환·평가는
결과를 본 뒤 다시 묻는다 — `freeze`·`summarize`·`audit`도 지터 계획을 읽고(표시 "지터 켬"), 하류 RL 평가(`eval_menu_rl_s3_tr.py`)는
평가 트래픽이 지터 끔이라 지터 계획을 거부한다.

결정 118 (나) — 20 Mbps(`plan --rate-mbps 20`, 기본 10)
-------------------------------------------------
`plan --rate-mbps 20`은 TR 38.838 Table 5.5.2.1-1의 선택 전송률 R = 20 Mbps(기본 10 Mbps — 결정 102)로 계획을 만든다(프레임 평균
R×1e6/F/8 ≈ 41,667 B, 같은 절단 정규 규칙 — `tr38838_inputs.frame_size_params`). 계획·설계 `traffic.params`의 `rate_bps`·`mean_frame_bytes`가
20 Mbps 값이고, 3GPP 작업 전부에 `rate_mbps = 20` 키가 붙으며(기본 10 Mbps 작업에는 키가 없다 — 그래서 기본 계획이 바이트 단위로 같다),
설계 `decisions`에 "118"이 붙는다(`RATE_DECISIONS`). 관문 compat-16000 작업은 그대로다. `load_plan`은 계획 트래픽의 `rate_bps`에서 전송률을 읽어
트래픽·설계·작업 목록을 다시 만들어 맞대므로 10 Mbps 계획·기록과 20 Mbps 계획·기록이 섞이지 않는다(기록 ↔ 플로우는 `check_record_traffic`).
지터와 함께 켤 수 있다(`--jitter --rate-mbps 20` — 결정 116 + 118). 결정 118 (나)는 관문과 정적 셀만 돈다(지터 끔). 하류 RL·규칙 평가
(`eval_menu_rl_s3_tr.py`·`eval_menu_rl_s3_trt.py`)는 평가 트래픽이 10 Mbps라 20 Mbps 계획을 거부한다(넓히지 않았다).

이 파일은 모듈 수준에서 표준 라이브러리와 기존 실험 모듈(`cwds_screen`·`cwds_be_nopedca`·`s3_menu_v2`·`s3_menu_v2_beguard`·
`s3_menu_v2_off`·`tr38838_inputs`·`tr38838_metrics`)만 import한다(`tr38838_metrics`가 `pedca_sim.metrics`·`harness.kpi`를 import하므로
기존 S3 러너와 달리 "표준 라이브러리만"은 아니다). 기존 파일은 읽고 부르기만 한다(끝난 계획이 그 SHA를 고정한다).
"""
from __future__ import annotations

import __future__ as future_flags
import argparse
import csv
import functools
import inspect as _inspect
import io
import json
import math
from pathlib import Path
from statistics import mean
import subprocess
import sys
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_be_nopedca as nb  # noqa: E402  (결정 72 파생 원문 — 읽기·호출만)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import s3_menu_v2 as m  # noqa: E402  (S3 상한 러너 — 읽기·호출만)
from experiments import s3_menu_v2_beguard as bg  # noqa: E402  (BE 보호 판 — 읽기·호출만)
from experiments import s3_menu_v2_off as off  # noqa: E402  (K = 15 끔 항목 — 읽기·호출만)
from experiments import tr38838_inputs as tri  # noqa: E402  (3GPP 플로우·입력 기록·빌더)
from experiments import tr38838_metrics as trm  # noqa: E402  (프레임 완료·PDB 만족률)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

FORMAT = m.FORMAT
EXPERIMENT = "s3_tr38838"
EVAL_EXPERIMENT = "s3_tr38838_eval"
#: 이 러너가 구현하는 저자 결정. 71 = 3GPP 응용 모델 추가 검증, 102 = TR 38.838 Model 1 기본값. 맥락: 28·29(관문·보고 이름), 32(16000 B
#: 펼쳐 넣기 — 관문 대조 경로), 42·78(PyPy·CPython 검증), 44·47(BE 성공 바이트·10 % 표시), 53·55·60·66(S3 상한 규칙), 73(묶음 완료),
#: 74(BE 보호 판), 83(끔·K = 15), 106(규칙 기준선 — RL 러너가 이 기록의 P2 항목을 읽는다).
DECISIONS = ["71", "102"]
CONTEXT_DECISIONS = ["28", "29", "32", "42", "44", "47", "53", "55", "60", "66", "73", "74", "78", "83", "106"]

TRAFFIC = tri.TRAFFIC_TR38838M1
SPREAD = tri.TRAFFIC_SPREAD16000
#: 결정 102: 지터 끔이 기본값. 결정 116: 계획 CLI `plan --jitter`(기본 끔)로 지터 켬 계획을 만든다(TR Table 5.1.1.2-1 선택 값 —
#: `tr38838_inputs.JITTER_STD_US`·`JITTER_MAX_US`). 기본값은 바꾸지 않는다 — 플래그 없는 계획은 지금과 바이트 단위로 같다.
JITTER = False
#: 지터 켬 계획만 설계 `decisions`에 더하는 결정(결정 116). 기본(지터 끔) 계획의 `decisions`는 `DECISIONS` 그대로다.
JITTER_DECISIONS = ["116"]
#: 전송률(Mbps) — 결정 102: 10이 기본값. 결정 118 (나): 계획 CLI `plan --rate-mbps 20`으로 TR Table 5.5.2.1-1의 선택 값 20 Mbps 계획을 만든다.
#: 기본값은 바꾸지 않는다 — 플래그 없는 계획은 지금과 바이트 단위로 같다(기본 전송률 작업에는 `rate_mbps` 키를 싣지 않는다).
RATE_MBPS = tri.DEFAULT_RATE_MBPS
RATES_MBPS = tri.RATES_MBPS
#: 기본이 아닌 전송률 계획만 설계 `decisions`에 더하는 결정(결정 118 (나)).
RATE_DECISIONS = ["118"]
#: 메뉴 K = 15(결정 83) — 14항목 + 끔(맨 뒤). 13 µs 바탕(`menu_v2_be`)의 항목이다 — 계획의 바탕은 설계 `base_item_set`(없으면 13 µs)이고,
#: 계산 함수는 계획의 항목(`plan_items`)을 쓴다. 결정 135 ①: 계획은 `--k15`(K15 상한 계획)의 바탕을 따른다 — 표준 타이밍 재실행의 K15 폴더는
#: 메뉴 v3 바탕(`menu_v3_be`, 13항목)이라 새 계획이 저절로 K = 13이 된다. `--k15` 없는 계획(dry-run·시험)만 13 µs 바탕이다(옛 계획 바이트 그대로).
ITEMS = tuple(off.items15())


def items_of(base: str = off.BASE_ITEM_SET) -> tuple:
    return tuple(off.items15(base))


def plan_base(plan) -> str:
    """계획의 바탕 항목 집합 — 설계에 `base_item_set`이 없으면 13 µs(`menu_v2_be`)."""
    base = (plan.get("design") or {}).get("base_item_set", off.BASE_ITEM_SET)
    off.base_items(base)
    return base


def plan_items(plan) -> list:
    return list(plan["design"]["items"])
OFF = off.OFF
COMPOSITIONS = m.COMPOSITIONS
SCENARIOS = m.SCENARIOS
PHASE_COMPOSITIONS = m.PHASE_COMPOSITIONS
SELECTION_SEEDS = m.SELECTION_SEEDS
EVAL_SEEDS = m.EVAL_SEEDS
EPISODE_US, WARMUP_US, WINDOW_US = m.EPISODE_US, m.WARMUP_US, m.WINDOW_US
VARIANTS = bg.VARIANTS
VARIANT_NAMES = bg.VARIANT_NAMES
#: 판과 무관한 평가 정책(P0 = 기본 설정, AGILE = 비교 기준선 — `s3_menu_v2`와 같다).
BASE_POLICIES = ("P0",) + m.AGILE_POLICIES
#: 판마다 일정이 다른 평가 정책.
VARIANT_POLICIES = ("P1star", "P2")
#: 3GPP 작업의 도착 표기(묶음 도착 — §7.21 해석 1)와 BE TXOP 방식(U[1500, 5000] µs — 16000 B S3와 같다).
ARRIVAL = "burst"
BE_MODE = "random"
#: 관문 compat-16000의 작업(DESIGN-agent-policy §7.21 측정 계획 표 첫 행). 16000 B만 — 이 러너의 트래픽 선택지는 `spread16000`·`tr38838m1`.
GATE_K14_SPECS = tuple(s for s in m.gate_specs("menu_v2_be") if s["payload"] == 16000)
GATE_K15_STATIC = dict(payload=16000, composition="vo12_be12", seed=1)
GATE_K15_EVAL = dict(variant="beguard", policy="P2", scenario="S3a", seed=19)
#: CPython 교차 확인(결정 42·78 — 3GPP 입력 기록·프레임 진단이 새 경로): 정적 하나(BE5 범위 지정 행동 + VO4 모집단), 전환 하나(끔 경로).
CROSSCHECK_STATIC = dict(composition="vo4_be12", item=m.M2 + m.BE5_SUFFIX, seed=2)
#: 바탕마다 정적 교차 확인 — 메뉴 v3에는 M2가 없어 CWds 2를 쓰는 BE5 항목 M1+BE5(`s3_menu_v2.CROSSCHECK_FIXED_ITEM`과 같은 선택).
CROSSCHECK_STATIC_BY_BASE = {off.BASE_ITEM_SET: CROSSCHECK_STATIC,
                             "menu_v3_be": dict(composition="vo4_be12", item=m.M1_V3 + m.BE5_SUFFIX, seed=2)}
CROSSCHECK_TRANSITION = dict(scenario="S3b", item=OFF, seed=3)
#: 예상 시간 모형 — 본실행 기계 PyPy의 16000 B S3 18 s 실행 3–4분(§7.20 README, `eval_menu_rl_s3.COST_S_PER_SIM_S` = 10 s/sim s)에 3GPP/16000 B
#: 벽시계 비 0.6–0.8(§7.21 스모크: 개발 기계 PyPy 41.7 s 대 54–72 s)을 곱한다. CPython은 같은 개발 기계 비 12배(§7.21)를 PyPy 하한에 곱한다.
PYPY_S_PER_RUN_16000 = 180.0
TR_RATIO = (0.6, 0.8)
#: 관문 compat-16000은 16000 B 실행 — 본실행 기계 PyPy 3–4분(같은 근거).
GATE_RATIO = (1.0, 4 / 3)
CPYTHON_OVER_PYPY = 12.0
TASK_PREFIX = "tr-"
SUMMARY_DIR = "summary"
SOURCE_FILE = "experiments/s3_tr38838.py"
#: `s3_menu_v2_off.source_hashes` 밖에서 결과에 닿는 파일.
TR_SOURCES = ("experiments/tr38838_inputs.py", "experiments/tr38838_metrics.py")
#: compat에서 RL 부가 파일의 실행 식별 키(같을 필요 없음 — `cwds_followup.RL_IDENTITY_KEYS`와 같다).
RL_IDENTITY_KEYS = ("task_id", "task_key")
#: compat에서 같아야 하는 작업 물리 축.
GATE_TASK_AXES = ("kind", "payload", "size", "arrival", "be_mode", "composition", "condition", "scenario", "policy",
                  "item", "name", "mode", "seed", "episode_us", "warmup_us", "window_us")


def _jl(value):
    """정규 JSON으로 왕복한 값(계획·기록 파일에서 읽은 값과 같은 모양)."""
    return json.loads(cs.canonical(value))


def resolve(path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO / p


def rel(path) -> str:
    p = Path(path).resolve()
    try:
        return p.relative_to(REPO).as_posix()
    except ValueError:
        return str(p)


# ======================================================================
# 트래픽 기록
# ======================================================================
def traffic_spec(name: str = TRAFFIC, jitter: bool = JITTER, rate_mbps: int = RATE_MBPS) -> dict:
    """계획·작업·요약에 싣는 트래픽 기술. 3GPP = 플로우 `params()`(TR 상수 블록 값 — 전송률은 `params.rate_bps`), 16000 B = 결정 32 펼쳐 넣기.
    모양은 전송률과 무관하게 {name, jitter, params}다(기본 전송률의 기술이 지금과 같게 — 전송률은 `params`에만 있다)."""
    tri.check_traffic(name, jitter, rate_mbps)
    if name == TRAFFIC:
        params = tri.Tr38838Model1Flow(jitter, rate_mbps=rate_mbps).params()
    else:
        params = dict(traffic=SPREAD, arrival="spread", msdu_bytes=16000, fragments=11, spread_us=909,
                      period_us=[10_000, 22_000], source="decision 32 (burst_spread_inputs.BurstSpreadFlow('spread', episode))")
    return _jl(dict(name=name, jitter=jitter, params=params))


def jitter_label(jitter) -> str:
    """사람이 읽는 지터 표시 — 켬/끔(계획 출력·요약 머리)."""
    return "켬" if jitter is True else "끔"


def rate_label(rate_mbps) -> str:
    """사람이 읽는 전송률 표시 — `20 Mbps`(계획 출력·요약 머리, 기본이 아닌 전송률일 때만 싣는다)."""
    return f"{rate_mbps} Mbps"


def traffic_rate_mbps(traffic) -> int:
    """트래픽 기술(3GPP)의 전송률(Mbps) = `params.rate_bps` / 10⁶. 정수 Mbps가 아니거나 선택지(10·20) 밖이면 ValueError."""
    params = traffic.get("params") if isinstance(traffic, dict) else None
    bps = params.get("rate_bps") if isinstance(params, dict) else None
    if type(bps) is not int or bps % 1_000_000:
        raise ValueError(f"트래픽 기술에 전송률(params.rate_bps, 정수 Mbps)이 없다: {bps!r}")
    rate = bps // 1_000_000
    if rate not in RATES_MBPS:
        raise ValueError(f"트래픽 기술의 전송률 {rate} Mbps는 선택지 {RATES_MBPS}가 아니다")
    return rate


def plan_rate_mbps(plan: dict) -> int:
    """계획에 실린 전송률(`traffic.params.rate_bps`, 결정 118 (나)). 없거나 선택지 밖이면 ValueError."""
    return traffic_rate_mbps(plan.get("traffic"))


def task_rate_mbps(task: dict) -> int:
    """작업의 전송률. 키 `rate_mbps`가 없으면 기본 10 Mbps(결정 102 — 기본 계획의 작업 모양 그대로), 있으면 기본이 아닌 선택 값(20)이어야 한다
    (한 전송률에 한 표기 — `rate_mbps = 10`을 명시한 작업은 거부). 관문(16000 B) 작업에는 키가 없어야 한다."""
    if "rate_mbps" not in task:
        return RATE_MBPS
    rate = task["rate_mbps"]
    tri.check_rate(rate)
    if rate == RATE_MBPS:
        raise ValueError(f"{task.get('task_id')}: 기본 전송률 작업은 rate_mbps 키를 싣지 않는다")
    if task.get("traffic") != TRAFFIC or task.get("group") == "gate":
        raise ValueError(f"{task.get('task_id')}: 전송률 선택은 3GPP 작업에만 있다")
    return rate


def _with_rate(task: dict, rate_mbps: int) -> dict:
    """작업 dict에 전송률을 싣는다 — 기본 전송률이면 그대로(키 없음), 20 Mbps면 `rate_mbps = 20`."""
    tri.check_rate(rate_mbps)
    return task if rate_mbps == RATE_MBPS else dict(task, rate_mbps=rate_mbps)


def plan_jitter(plan: dict) -> bool:
    """계획에 실린 지터(`traffic.jitter`). bool이 아니면 ValueError."""
    traffic = plan.get("traffic")
    jitter = traffic.get("jitter") if isinstance(traffic, dict) else None
    if type(jitter) is not bool:
        raise ValueError("계획의 트래픽에 지터(bool)가 없다 — s3_tr38838 계획이 아니다")
    return jitter


def task_plan_traffic(task: dict) -> dict:
    """완료 기록 검증에 쓰는 계획 트래픽 — 3GPP 작업이면 그 작업의 지터로(결정 116), 그 밖(관문 등)은 기본값.

    `validate_completion`은 계획을 받지 않으므로(재바인딩한 `s3_menu_v2` 실행기의 호출 모양) 계획의 지터·전송률(결정 118 (나))을 작업에서
    읽는다. 그래도 섞이지
    않는다: 계획 ↔ 작업은 `load_plan`이 작업 목록을 계획의 지터로 다시 만들어 맞대고, 기록 ↔ 작업은 `_validate_base`가 기록의 `task` =
    계획의 작업인지 본다. 기록 ↔ 실제 플로우는 `check_record_traffic`이 본다(지터만 달라도 `params`가 다르다)."""
    if task.get("group") != "gate" and task.get("traffic") == TRAFFIC:
        return traffic_spec(TRAFFIC, task.get("jitter"), task_rate_mbps(task))
    return traffic_spec()


def record_flow(result: dict, task: dict):
    """기록에 실린 실제 VO 플로우 기술(3GPP만): 정적 = `measurement.vo_flow`, 전환 = `vo_flow`."""
    if task["kind"] == "static":
        return (result.get("measurement") or {}).get("vo_flow")
    return result.get("vo_flow")


def check_record_traffic(record: dict, task: dict, plan_traffic: dict) -> None:
    """작업·계획·기록의 트래픽이 같은가. 다르면 ValueError(트래픽 혼합 거부)."""
    tid = task.get("task_id")
    name = task.get("traffic")
    if name not in tri.TRAFFICS:
        raise ValueError(f"{tid}: 작업에 트래픽이 없다")
    result = record["result"]
    if task.get("group") == "gate":
        if name != SPREAD or "rate_mbps" in task:
            raise ValueError(f"{tid}: 관문 compat-16000 작업은 spread16000(전송률 선택 없음)이어야 한다")
    elif name != plan_traffic["name"] or task.get("jitter") != plan_traffic["jitter"]:
        raise ValueError(f"{tid}: 작업 트래픽 {name}/{task.get('jitter')} ≠ 계획 {plan_traffic['name']}/{plan_traffic['jitter']}")
    elif task_rate_mbps(task) != traffic_rate_mbps(plan_traffic):
        raise ValueError(f"{tid}: 작업 전송률 {task_rate_mbps(task)} Mbps ≠ 계획 {traffic_rate_mbps(plan_traffic)} Mbps")
    flow = record_flow(result, task)
    if name == TRAFFIC:
        if flow != traffic_spec(TRAFFIC, task["jitter"], task_rate_mbps(task))["params"]:
            raise ValueError(f"{tid}: 기록의 실제 VO 플로우가 작업 트래픽과 다르다")
        block = result.get("measurement") if task["kind"] == "static" else result.get("group_diagnostics")
        if not isinstance(block, dict) or block.get("traffic") != TRAFFIC or not result.get("input_sha256"):
            raise ValueError(f"{tid}: 3GPP 기록의 프레임 진단·입력 SHA 누락")
    else:
        if task["kind"] == "static":
            if flow is not None or not result.get("input_sha256"):
                raise ValueError(f"{tid}: 16000 B 정적 기록에 3GPP 플로우가 있거나 입력 SHA가 없다")
        elif (flow or {}).get("arrival") != "spread" or (result.get("group_diagnostics") or {}).get("traffic") is not None:
            raise ValueError(f"{tid}: 16000 B 전환 기록의 플로우가 펼쳐 넣기가 아니다")


# ======================================================================
# 측정 — 기존 측정 함수 원문의 사본(바꾸는 곳 넷)
# ======================================================================
def _traffic_flow_info(task, flow) -> dict:
    """3GPP 작업: 실제 VO 플로우 = `Tr38838Model1Flow(작업 지터, 작업 전송률)`인가 → 기록용 `params()`."""
    want = tri.Tr38838Model1Flow(task["jitter"], rate_mbps=task_rate_mbps(task))
    if flow != want:
        raise ValueError(f"실제 VO 플로우가 작업의 3GPP 트래픽과 다르다: {flow!r} != {want!r}")
    return flow.params()


def _traffic_capture(task, env, num_vo):
    """정적 측정의 `inspect` — VO 플로우·BE TXOP 범위를 작업의 트래픽과 맞대고 `cwds_screen._capture`를 그대로 돌려준다."""
    from experiments import s3_spread_measure as sm
    from experiments.burst_spread_inputs import BurstSpreadFlow

    (bss,) = env.sim.cfg.bss
    (flow,) = bss.vo_flows
    if task.get("traffic") == TRAFFIC:
        _traffic_flow_info(task, flow)
    elif task.get("traffic") == SPREAD:
        if flow != BurstSpreadFlow(task["arrival"], task["episode_us"]):
            raise ValueError("실제 VO 플로우가 16000 B 펼쳐 넣기가 아니다")
    else:
        raise ValueError(f"작업에 알 수 없는 트래픽 {task.get('traffic')!r}")
    for edca in (bss.edca, bss.ap_edca):
        if edca is None or edca.txop_limit_random.get("BE") != sm.BE_TXOP_RANGE_US:
            raise ValueError("STA/AP의 BE 무작위 TXOP 범위 불일치")
    return cs._capture(env, num_vo)


def check_vo_inputs(records, vo, window_samples, window_us, episode_us) -> bool:
    """입력 기록 = 실제 큐 투입(3GPP 경로). 반환 = FIFO 순서까지 확인했나(폐기가 없을 때만).

    - 다중집합: STA마다 (투입, 바이트)의 입력 = 성공 + 폐기 + 종료 큐(`tr38838_metrics.frame_outcomes` — 폐기가 있어도 정의된다).
    - 성공 시각 → 하네스 창별 원표본(`s3_menu_v2._check_windows` — 성공 시각으로 창 배정, 지연 = 성공 − 투입).
    - 폐기가 없으면 STA마다 (성공 FIFO, 종료 큐) = 입력 순서(`s3_spread_measure._check_fifo`의 앞 절반과 같은 대조, STA 집합만 일반화)."""
    successes = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]] for sid, v in vo.items()}
    queued = {sid: [(e, b) for e, b in v["queue"]] for sid, v in vo.items()}
    dropped = {sid: [(e, b) for e, b in v["dropped"]] for sid, v in vo.items()}
    if {r["sta_id"] for r in records} - set(vo):
        raise ValueError("입력 기록에 측정되지 않은 VO STA가 있다")
    trm.frame_outcomes(records, successes, dropped, queued)
    m._check_windows(successes, window_samples, window_us, episode_us)
    if any(dropped.values()):
        return False
    by_sta = {sid: [] for sid in vo}
    for row in records:
        by_sta[row["sta_id"]].append((row["enqueue_us"], row["size_bytes"]))
    for sid, expected in by_sta.items():
        observed = [(r["enqueue_us"], r["size_bytes"]) for r in successes[sid]] + list(queued[sid])
        if observed != expected:
            raise ValueError(f"STA {sid}: 성공 FIFO와 종료 큐가 입력 순서와 다르다")
    return True


def frame_block(task, records, frames, vo, phases, fifo) -> dict:
    """프레임 진단 묶음(정적 `measurement`·전환 `group_diagnostics`에 싣는 것). 프레임 완료 키는 `_group_diagnostics`와 같은 이름으로
    맨 위에 펼친다(기존 요약의 읽기 코드 — `worst_sta_group_completion_p95_us` — 가 그대로 읽는다).

    PDB 만족률(결정 109): 주 PDB 30 ms = `pdb_whole`·`pdb_by_phase`·`pdb_us`(키 그대로), 보조 PDB 10 ms = `pdb_aux_whole`·
    `pdb_aux_by_phase`·`pdb_aux_us`(같은 정의·같은 목표, 같은 실행에서). RL·규칙 측정 사본(`eval_menu_rl_s3_tr.measure`)도
    `_traffic_transition` → 이 함수를 부르므로 같은 키를 싣는다."""
    successes = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]] for sid, v in vo.items()}
    queued = {sid: [(e, b) for e, b in v["queue"]] for sid, v in vo.items()}
    dropped = {sid: [(e, b) for e, b in v["dropped"]] for sid, v in vo.items()}
    fm = trm.frame_metrics(records, frames, successes, queued, dropped, phases=phases, warmup_us=task["warmup_us"],
                           episode_us=task["episode_us"], pdb_us=tri.PDB_US, target=tri.PDB_TARGET,
                           aux_pdb_us=tri.PDB_AUX_US)
    fc = fm["frame_completion"]
    return dict(fc or {}, traffic=TRAFFIC, fifo_checked=fifo, frame_completion_available=fc is not None,
                frame_completion_note=fm["frame_completion_note"], frame_completion_by_phase=fm["frame_completion_by_phase"],
                pdb_whole=fm["pdb_whole"], pdb_by_phase=fm["pdb_by_phase"], counts=fm["counts"],
                definitions=fm["definitions"], pdb_us=tri.PDB_US, pdb_target=tri.PDB_TARGET,
                pdb_aux_whole=fm["pdb_aux_whole"], pdb_aux_by_phase=fm["pdb_aux_by_phase"], pdb_aux_us=tri.PDB_AUX_US)


def _digests(records) -> tuple[str, str]:
    from experiments.burst_spread_measure import digest

    return digest(records), digest([{k: v for k, v in r.items() if k != "enqueue_us"} for r in records])


def _traffic_static(task, vo, ep, phase_spec):
    """정적 3GPP 작업의 입력 기록·프레임 진단 → (입력 SHA, epoch SHA, measurement, 주 지표 이름, 주 지표, 코호트).

    주 지표 = 하네스 구간(측정 구간 전체)의 최악 VO STA p95 — 160 B 정적과 같은 양(정적 선택 값 `secondary.harness_worst_vo_p95_us`와
    같다). 코호트는 None(16000 B의 `reconstruct` 코호트에 해당하는 것이 없다 — `vo_rts_per_1000_cohort_fragments`는 None)."""
    num_vo, num_be = COMPOSITIONS[task["composition"]]
    records, frames = tri.input_data(task["seed"], tri.static_layout(num_vo, num_be, task["episode_us"]),
                                     jitter=task["jitter"], rate_mbps=task_rate_mbps(task))
    fifo = check_vo_inputs(records, vo, ep.window_vo_samples, ep.window_us, task["episode_us"])
    phases = [dict(label=phase_spec.label, start_us=phase_spec.start_us, end_us=phase_spec.end_us,
                   sta_ids=list(phase_spec.kpi_sta_ids))]
    block = frame_block(task, records, frames, vo, phases, fifo)
    block["vo_flow"] = tri.Tr38838Model1Flow(task["jitter"], rate_mbps=task_rate_mbps(task)).params()
    input_sha, epoch_sha = _digests(records)
    return input_sha, epoch_sha, block, "worst_vo_p95_us", ep.phase_kpi[phase_spec.label]["worst_vo_p95_us"], None


def _traffic_transition(task, layout, vo, window_samples, window_us, scenario):
    """전환(·RL) 3GPP 작업의 입력 기록·프레임 진단 → (입력 SHA, epoch SHA, group_diagnostics 자리에 싣는 묶음)."""
    records, frames = tri.input_data(task["seed"], layout, jitter=task["jitter"], rate_mbps=task_rate_mbps(task))
    fifo = check_vo_inputs(records, vo, window_samples, window_us, task["episode_us"])
    phases = [dict(label=p.label, start_us=p.start_us, end_us=p.end_us, sta_ids=list(p.kpi_sta_ids))
              for p in scenario.phases]
    input_sha, epoch_sha = _digests(records)
    return input_sha, epoch_sha, frame_block(task, records, frames, vo, phases, fifo)


def build_scenario(task: dict, *, trace: bool = True):
    """정적 작업의 ScenarioSpec. 16000 B = `cwds_screen.build_scenario` 그대로, 3GPP = `tr38838_inputs.make_static_scenario`
    (같은 기반 설정에 VO 플로우만 교체) + 채널 기록(같은 감쌈 `cwds_screen._screen_build`)."""
    from pedca_sim.harness.spec import ScenarioSpec

    if task.get("traffic") == SPREAD:
        return cs.build_scenario(task, trace=trace)
    if task.get("traffic") != TRAFFIC or task["mode"] != "param":
        raise ValueError(f"정적 작업의 트래픽·방식이 이 러너의 것이 아니다: {task.get('traffic')!r} {task['mode']!r}")
    num_vo, num_be = COMPOSITIONS[task["composition"]]
    base = tri.make_static_scenario(num_vo, num_be, traffic=TRAFFIC, episode_us=task["episode_us"],
                                    warmup_us=task["warmup_us"], jitter=task["jitter"], rate_mbps=task_rate_mbps(task))
    spec = ScenarioSpec(name=base.name, window_us=base.window_us, phases=base.phases,
                        build=functools.partial(cs._screen_build, inner=base.build, agile_mode=None, trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec


def build_transition_scenario(task: dict, *, trace: bool = True):
    """전환 작업의 (ScenarioSpec, 구간 배치). 16000 B = `s3_menu_v2.build_transition_scenario` 그대로, 3GPP =
    `tr38838_inputs.make_s3_scenario` + 같은 감쌈(채널 기록·AGILE 설정 단계)."""
    from pedca_sim.config import AgileMode
    from pedca_sim.harness.spec import ScenarioSpec

    if task.get("traffic") == SPREAD:
        return m.build_transition_scenario(task, trace=trace)
    if task.get("traffic") != TRAFFIC:
        raise ValueError(f"전환 작업의 트래픽이 이 러너의 것이 아니다: {task.get('traffic')!r}")
    name = task["scenario"]
    episode_us, warmup_us, window_us = task["episode_us"], task["warmup_us"], task["window_us"]
    base = tri.make_s3_scenario(name, traffic=TRAFFIC, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us,
                                jitter=task["jitter"], rate_mbps=task_rate_mbps(task))
    layout = tri.s3_layout(name, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    agile = {"AGILE-HIGH": AgileMode.HIGH, "AGILE-LOW": AgileMode.LOW}.get(task["policy"])
    spec_name = base.name if agile is None else f"{base.name}-{task['policy'].lower()}"
    spec = ScenarioSpec(name=spec_name, window_us=base.window_us, phases=base.phases,
                        build=functools.partial(cs._screen_build, inner=base.build, agile_mode=agile, trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec, layout


#: 정적 측정 원문(`cwds_screen.measure`, 결정 72 파생 원문도 같은 줄)에서 바꾸는 줄 묶음 — (원래, 바꾼 것). 각각 정확히 한 번 나와야 한다.
STATIC_REPLACEMENTS = (
    ("        ep = run_episode(scenario, policy, seed,\n"
     "                         inspect=lambda env, _policy: captured.update(_capture(env, num_vo)))\n",
     "        ep = run_episode(scenario, policy, seed,\n"
     "                         inspect=lambda env, _policy: captured.update(_traffic_capture(task, env, num_vo)))\n"),
    ("    if task[\"size\"] == 16000:\n"
     "        records = list(input_records(seed, num_vo, task[\"arrival\"], episode_us=episode_us, warmup_us=0))\n",
     "    if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "        input_sha, epoch_sha, measurement, primary_metric, primary, cohort = _traffic_static(task, vo, ep, phase_spec)\n"
     "    elif task[\"size\"] == 16000:\n"
     "        records = list(input_records(seed, num_vo, task[\"arrival\"], episode_us=episode_us, warmup_us=0))\n"),
)
#: 전환 측정 원문(`s3_menu_v2.measure_transition`)에서 바꾸는 줄 묶음.
TRANSITION_REPLACEMENTS = (
    ("        (flow,) = bss.vo_flows\n"
     "        if payload == 16000:\n"
     "            if flow != BurstSpreadFlow(\"spread\", episode_us):\n",
     "        (flow,) = bss.vo_flows\n"
     "        if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "            flow_info.update(_traffic_flow_info(task, flow))\n"
     "        elif payload == 16000:\n"
     "            if flow != BurstSpreadFlow(\"spread\", episode_us):\n"),
    ("    if payload == 16000:\n"
     "        records, partial_groups = sm._input_data(seed, layout, episode_us)\n",
     "    if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "        input_sha, epoch_sha, groups = _traffic_transition(task, layout, vo, ep.window_vo_samples, window_us, scenario)\n"
     "    elif payload == 16000:\n"
     "        records, partial_groups = sm._input_data(seed, layout, episode_us)\n"),
)
#: 사본에 묶는 이 모듈의 이름(바꾼 줄이 부르는 것 + 빌더).
TRAFFIC_NAMES = dict(TRAFFIC_TR38838M1=TRAFFIC, _traffic_capture=_traffic_capture, _traffic_static=_traffic_static,
                     _traffic_flow_info=_traffic_flow_info, _traffic_transition=_traffic_transition)


def derive_source(text: str, replacements) -> str:
    """원문에서 줄 묶음을 바꾼다. 각 원래 묶음이 정확히 한 번 나오지 않으면 멈춘다(원본이 바뀌었다는 뜻)."""
    for old, new in replacements:
        if text.count(old) != 1:
            raise RuntimeError(f"측정 원문에 바꿀 줄 묶음이 정확히 한 번 있지 않다 — 원본이 바뀌었다:\n{old}")
        text = text.replace(old, new)
    return text


def _compile_derived(text: str, first: int, filename: str, namespace: dict, defname: str, name: str, doc: str):
    """원문 사본을 원래 파일 이름·줄 번호로 컴파일해 `namespace`에서 정의하고 그 함수(`defname`)를 돌려준다."""
    code = compile("\n" * (first - 1) + text, filename, "exec", flags=future_flags.annotations.compiler_flag,
                   dont_inherit=True)
    exec(code, namespace)  # noqa: S102 — 기존 측정 파일 원문(계획이 SHA를 고정)에 고정된 줄 바꿈만 한 것
    fn = namespace[defname]
    if fn.__code__.co_filename != filename or fn.__code__.co_firstlineno != first:
        raise RuntimeError(f"사본 {defname}의 컴파일 위치가 원문과 다르다")
    fn.__name__ = fn.__qualname__ = name
    fn.__module__ = __name__
    fn.__doc__ = doc
    return fn


def static_measure_source(off_item: bool) -> tuple[str, int]:
    """정적 측정 사본의 원문과 첫 줄 번호. 끔 = 결정 72 파생 원문(끝 관측 활성 확인 한 줄만 바꾼 것), 켬 = `cwds_screen.measure` 원문."""
    if off_item:
        text, first = nb.derived_measure_source()
    else:
        lines, first = _inspect.getsourcelines(cs.measure)
        text = "".join(lines)
    return derive_source(text, STATIC_REPLACEMENTS), first


def transition_measure_source() -> tuple[str, int]:
    lines, first = _inspect.getsourcelines(m.measure_transition)
    return derive_source("".join(lines), TRANSITION_REPLACEMENTS), first


def _derive_static(off_item: bool):
    """정적 측정 사본. 묶는 이름 = 기존 러너가 묶은 것(켬 = `s3_menu_v2._rebind_static_measure`, 끔 = `s3_menu_v2_off._derive_static_measure`)
    + 빌더(`build_scenario`) + 바꾼 줄이 부르는 이 모듈의 이름."""
    text, first = static_measure_source(off_item)
    namespace = dict(vars(cs))
    if off_item:
        namespace.update(_policy_spec=off.static_policy_spec, _check_params=off.static_check_params,
                         is_standard_item=off.standard_item, _expected_active=off.expected_active)
    else:
        namespace.update(_policy_spec=m.static_policy_spec, _check_params=m.static_check_params,
                         is_standard_item=m.standard_item)
    namespace.update(build_scenario=build_scenario, **TRAFFIC_NAMES)
    return _compile_derived(text, first, cs.__file__, namespace, "measure",
                            "measure_static_off" if off_item else "measure_static",
                            "정적 측정 사본 — 원문은 cwds_screen.measure(끔은 결정 72 파생 원문), 바꾼 곳은 STATIC_REPLACEMENTS·빌더.")


def _derive_transition():
    """전환 측정 사본. 묶는 이름 = K15 모듈이 끔을 알게 묶은 여섯(`s3_menu_v2_off.REBOUND_TRANSITION`) + 빌더 + 바꾼 줄의 이름."""
    text, first = transition_measure_source()
    namespace = dict(vars(m))
    namespace.update({name: getattr(off, name) for name in off.REBOUND_TRANSITION})
    namespace.update(build_transition_scenario=build_transition_scenario, **TRAFFIC_NAMES)
    return _compile_derived(text, first, m.__file__, namespace, "measure_transition", "measure_transition",
                            "전환 측정 사본 — 원문은 s3_menu_v2.measure_transition, 바꾼 곳은 TRANSITION_REPLACEMENTS·빌더, 끔을 아는 "
                            "이름 여섯은 s3_menu_v2_off와 같다.")


_MEASURE_STATIC = _derive_static(False)
_MEASURE_STATIC_OFF = _derive_static(True)
measure_transition = _derive_transition()


def measure(task: dict, schedule=None, *, trace: bool = True):
    """작업 하나. 정적 = 정적 사본(끔 항목은 끔 사본), 전환 = 전환 사본."""
    if task["kind"] == "static":
        if schedule is not None:
            raise ValueError("정적 작업에는 일정이 없다")
        return (_MEASURE_STATIC_OFF if off.is_off(task["item"]) else _MEASURE_STATIC)(task, trace=trace)
    if task["kind"] == "transition":
        return measure_transition(task, schedule, trace=trace)
    raise ValueError(f"알 수 없는 작업 종류 {task['kind']!r}")


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이
# ======================================================================
def tr_static_task(composition, item, seed, jitter: bool = JITTER, rate_mbps: int = RATE_MBPS) -> dict:
    cond = f"{TRAFFIC}-{composition}-{ARRIVAL}"
    return _with_rate(dict(stage="selection", kind="static", group="static", traffic=TRAFFIC, jitter=jitter, payload=TRAFFIC,
                           size=TRAFFIC, composition=composition, arrival=ARRIVAL, be_mode=BE_MODE, condition=cond, item=item,
                           name=off.item_name(item), mode="param", seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US),
                      rate_mbps)


def tr_transition_task(stage, scenario, seed, *, item=None, policy=None, variant=None, jitter: bool = JITTER,
                       rate_mbps: int = RATE_MBPS) -> dict:
    if stage == "selection":
        policy, name, group = "fixed", off.item_name(item), "selection_transition"
    else:
        name, group = policy, "evaluation"
    return _with_rate(dict(stage=stage, kind="transition", group=group, traffic=TRAFFIC, jitter=jitter, payload=TRAFFIC,
                           size=TRAFFIC, arrival=ARRIVAL, be_mode=BE_MODE, scenario=scenario, policy=policy, item=item,
                           name=name, variant=variant, seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US,
                           window_us=WINDOW_US),
                      rate_mbps)


def gate_tasks(references: dict | None) -> list[dict]:
    """관문 compat-16000 작업(16000 B, `traffic = spread16000`) — 기존 작업 dict를 그대로 만들고 트래픽·관문 표시·기준 기록을 더한다.

    K14 정적·전환은 `s3_menu_v2._static_task`·`_transition_task`, K15 정적 끔은 `s3_menu_v2_off.static_off_task`, K15 보호 판 P2는 S3 평가 작업
    모양(`_transition_task("evaluation", …)`) + 기준 기록의 일정·고정. `references` = None이면(계획 dry-run) 기준을 비운다."""
    refs = references or {}
    out = []
    for spec in GATE_K14_SPECS:
        if spec["kind"] == "static":
            t = m._static_task(spec["payload"], spec["composition"], spec["item"], spec["seed"])
            key = f"k14|static|{spec['composition']}|{spec['item']}|{spec['seed']}"
        else:
            t = m._transition_task("selection", spec["payload"], spec["scenario"], spec["seed"], item=spec["item"])
            t["schedule"] = [spec["item"]] * 3
            key = f"k14|transition|{spec['scenario']}|{spec['item']}|{spec['seed']}"
        out.append(dict(t, stage="gate", group="gate", traffic=SPREAD, jitter=False, reference_key=key,
                        reference=refs.get(key)))
    t = off.static_off_task(GATE_K15_STATIC["payload"], GATE_K15_STATIC["composition"], GATE_K15_STATIC["seed"])
    key = f"k15|static|{GATE_K15_STATIC['composition']}|{OFF}|{GATE_K15_STATIC['seed']}"
    out.append(dict(t, stage="gate", group="gate", traffic=SPREAD, jitter=False, reference_key=key, reference=refs.get(key)))
    g = GATE_K15_EVAL
    t = m._transition_task("evaluation", 16000, g["scenario"], g["seed"], policy=g["policy"])
    key = f"k15|evaluation|{g['variant']}|{g['policy']}|{g['scenario']}|{g['seed']}"
    ref = refs.get(key)
    out.append(dict(t, stage="gate", group="gate", traffic=SPREAD, jitter=False, variant=g["variant"], reference_key=key,
                    reference=ref, schedule=None if ref is None else ref["schedule"],
                    binding=None if ref is None else ref["binding"]))
    return out


def enumerate_tasks(references: dict | None, jitter: bool = JITTER, rate_mbps: int = RATE_MBPS,
                    base: str = off.BASE_ITEM_SET) -> list[dict]:
    """관문 8 → 정적 선택 135(메뉴 v3 바탕 117) → 전환 선택 90(78) → 평가 후보 70. 순서가 배정 순서다. `jitter`(결정 116)·
    `rate_mbps`(결정 118 (나))는 3GPP 작업에만 — 관문은 16000 B 그대로. `base` = 끔을 더할 바탕(결정 135 ①)."""
    tri.check_traffic(TRAFFIC, jitter, rate_mbps)
    ITEMS = items_of(base)  # noqa: N806
    kw = dict(jitter=jitter, rate_mbps=rate_mbps)
    tasks = gate_tasks(references)
    tasks += [tr_static_task(c, i, s, **kw) for c in COMPOSITIONS for i in ITEMS for s in SELECTION_SEEDS]
    tasks += [tr_transition_task("selection", sc, s, item=i, **kw)
              for sc in SCENARIOS for i in ITEMS for s in SELECTION_SEEDS]
    for sc in SCENARIOS:
        for pol in BASE_POLICIES:
            tasks += [tr_transition_task("evaluation", sc, s, policy=pol, **kw) for s in EVAL_SEEDS]
        for v in VARIANTS:
            for pol in VARIANT_POLICIES:
                tasks += [tr_transition_task("evaluation", sc, s, policy=pol, variant=v, **kw) for s in EVAL_SEEDS]
    out = []
    for index, task in enumerate(tasks):
        task = {k: v for k, v in task.items() if k not in ("task_id", "task_key")}
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"{TASK_PREFIX}{index:03d}"
        out.append(task)
    return _jl(out)


def subsets(tasks, base: str = off.BASE_ITEM_SET) -> dict:
    """이름 붙은 묶음. `gate` = 관문 compat-16000, `selection` = 정적 + 전환 선택, `evaluation` = 평가 후보 전부(`run`은 고정 평가
    계획이 '실행'으로 묶은 칸만 돈다), `cpython-crosscheck` = 정적 하나·전환 하나(결정 78)."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    static_spec = CROSSCHECK_STATIC_BY_BASE[base]
    cross = ids(lambda t: t["stage"] == "selection" and t["kind"] == "static"
                and (t["composition"], t["item"], t["seed"]) == tuple(static_spec.values()))
    cross += ids(lambda t: t["stage"] == "selection" and t["kind"] == "transition"
                 and (t["scenario"], t["item"], t["seed"]) == tuple(CROSSCHECK_TRANSITION.values()))
    return {"gate": ids(lambda t: t["group"] == "gate"),
            "selection": ids(lambda t: t["stage"] == "selection"),
            "selection-static": ids(lambda t: t["stage"] == "selection" and t["kind"] == "static"),
            "selection-transition": ids(lambda t: t["stage"] == "selection" and t["kind"] == "transition"),
            "evaluation": ids(lambda t: t["stage"] == "evaluation"),
            "cpython-crosscheck": cross}


def counts_of(subs) -> dict:
    n_eval = len(subs["evaluation"])
    base = len(BASE_POLICIES) * len(SCENARIOS) * len(EVAL_SEEDS)
    return dict(total=sum(len(subs[k]) for k in ("gate", "selection", "evaluation")), gate=len(subs["gate"]),
                selection_static=len(subs["selection-static"]), selection_transition=len(subs["selection-transition"]),
                evaluation_candidates=n_eval, evaluation_base=base,
                evaluation_variant_max=n_eval - base, evaluation_variant_min=n_eval - base - (n_eval - base) // 2,
                crosscheck=len(subs["cpython-crosscheck"]))


def estimate(counts: dict, workers: int = 10) -> dict:
    """예상 벽시계(분) — 묶음 수 × 실행 1회(PyPy, 16000 B 3분 × 3GPP 비 0.6–0.8). CPython 교차 확인은 따로(동시 실행)."""
    def span(n, ratio=TR_RATIO):
        batches = math.ceil(n / max(workers, 1))
        return [round(batches * PYPY_S_PER_RUN_16000 * r / 60, 1) for r in ratio]

    runs_min = counts["gate"] + counts["selection_static"] + counts["selection_transition"] + counts["evaluation_base"] \
        + counts["evaluation_variant_min"]
    runs_max = runs_min - counts["evaluation_variant_min"] + counts["evaluation_variant_max"]
    return dict(workers=workers, runs=[runs_min, runs_max],
                gate_min=span(counts["gate"], GATE_RATIO),
                selection_min=span(counts["selection_static"] + counts["selection_transition"]),
                evaluation_min=[span(counts["evaluation_base"] + counts["evaluation_variant_min"])[0],
                                span(counts["evaluation_base"] + counts["evaluation_variant_max"])[1]],
                crosscheck_cpython_min=[round(PYPY_S_PER_RUN_16000 * TR_RATIO[0] * CPYTHON_OVER_PYPY / 60, 1),
                                        round(PYPY_S_PER_RUN_16000 * TR_RATIO[1] * CPYTHON_OVER_PYPY / 60, 1)],
                model=("PyPy 16000 B S3 18 s run 180 s on the main run machine (eval_menu_rl_s3.COST_S_PER_SIM_S) x 3GPP/16000 B "
                       "wall ratio 0.6-0.8 (DESIGN-agent-policy 7.21 smoke; gate = 16000 B runs x 1.0-1.33, 3-4 min); "
                       "CPython x12 (same smoke)"))


# ======================================================================
# 설계·소스·계획
# ======================================================================
def design(jitter: bool = JITTER, rate_mbps: int = RATE_MBPS, base: str = off.BASE_ITEM_SET) -> dict:
    """계획에 고정하는 규칙(결과 전 등록). summarize·audit가 대조한다. 지터 켬(결정 116)이면 `decisions`에 116이 붙고 `traffic`이 켬이다.
    기본이 아닌 전송률(결정 118 (나), 20 Mbps)이면 `decisions`에 118이 붙고 `traffic.params`가 그 전송률이다. 바탕이 13 µs(`menu_v2_be`)면
    결정 135 전과 같은 값, 메뉴 v3 바탕이면 `base_item_set`이 더해지고 항목·교차 확인이 그 바탕의 것이다."""
    tri.check_traffic(TRAFFIC, jitter, rate_mbps)
    ITEMS = items_of(base)  # noqa: N806
    CROSSCHECK_STATIC = CROSSCHECK_STATIC_BY_BASE[base]  # noqa: N806
    extra = {} if base == off.BASE_ITEM_SET else dict(base_item_set=base)
    return dict(
        decisions=list(DECISIONS) + (list(JITTER_DECISIONS) if jitter else [])
        + (list(RATE_DECISIONS) if rate_mbps != RATE_MBPS else []), context_decisions=list(CONTEXT_DECISIONS), **extra,
        traffic=traffic_spec(TRAFFIC, jitter, rate_mbps), items=list(ITEMS), item_names=off.item_names(base), off=OFF,
        compositions={k: list(v) for k, v in COMPOSITIONS.items()}, scenarios=list(SCENARIOS),
        phase_compositions={k: list(v) for k, v in PHASE_COMPOSITIONS.items()},
        selection_seeds=list(SELECTION_SEEDS), evaluation_seeds=list(EVAL_SEEDS), base_policies=list(BASE_POLICIES),
        variant_policies=list(VARIANT_POLICIES), variants=list(VARIANTS), episode_us=EPISODE_US, warmup_us=WARMUP_US,
        window_us=WINDOW_US, be_txop_random_us=[1500, 5000],
        builders=("static: tr38838_inputs.make_static_scenario(traffic=tr38838m1) + cwds_screen._screen_build(trace); "
                  "transition: tr38838_inputs.make_s3_scenario(traffic=tr38838m1) + cwds_screen._screen_build(trace, AGILE "
                  "config-time); spread16000 gate tasks: the existing builders unchanged"),
        measure=("copies of cwds_screen.measure (OFF: decision-72 derived source) and s3_menu_v2.measure_transition with "
                 "exactly-once line replacements (STATIC_REPLACEMENTS, TRANSITION_REPLACEMENTS) and rebound builders; names "
                 "bound as in s3_menu_v2 / s3_menu_v2_off; tr38838m1: input records tr38838_inputs.input_data (multiset = "
                 "queue entries, success times = harness window samples, FIFO order when no VO drop), frame metrics "
                 "tr38838_metrics.frame_metrics (frame completion p95, PDB satisfaction decision-109 definition at the primary "
                 "30 ms and the auxiliary 10 ms PDB); VO drops do "
                 "not fail a run (frame completion None + note)"),
        static_metric="secondary.harness_worst_vo_p95_us (harness [1, 18) s worst VO STA p95), as s3_menu_v2",
        be_metric="static be.model_success_bytes (decision 44), seeds 1-3, for the decision-74 guard",
        selection=("original = s3_menu_v2.select_payload, BE-guarded = s3_menu_v2_beguard.be_guard + "
                   f"select_payload_guarded, on the {len(ITEMS)} items (OFF last) — the functions s3_menu_v2_off.select_both calls"),
        evaluation=("P0/AGILE-HIGH/AGILE-LOW x S3a/S3b x seeds 19-23 (variant-free) + variant x P1*/P2 x S3a/S3b x seeds "
                    "19-23; a BE-guarded cell whose schedule equals the original cell's schedule reuses that record"),
        gate=dict(specs=dict(k14=[dict(s) for s in GATE_K14_SPECS], k15_static=dict(GATE_K15_STATIC),
                             k15_evaluation=dict(GATE_K15_EVAL)),
                  rule=("new path with traffic spread16000: result except task and rl_series except "
                        + "/".join(RL_IDENTITY_KEYS) + " exact (sum-derived floats rel 1e-12), task axes "
                        + ", ".join(GATE_TASK_AXES) + " and binding equal; run refuses tr38838m1 tasks without PASS")),
        crosscheck=dict(static=dict(CROSSCHECK_STATIC), transition=dict(CROSSCHECK_TRANSITION),
                        rule="CPython re-run in another folder; exact except sum-derived floats rel 1e-12 (s3_menu_v2.crosscheck)"),
        report="per variant: schedules, per-phase P0/P1*/P2/AGILE p95, decision-28 gate, BE vs P0 (decision 47), frame "
               "completion p95 and PDB satisfaction (decision 109: primary 30 ms, auxiliary 10 ms); no verdict (decision 71)",
    )


def source_hashes(repo: Path = REPO) -> dict:
    """결과에 닿는 소스: K15 모듈이 고정한 것 전부(시뮬레이터·S3 상한·보호 판·끔·결정 72 원문) + 3GPP 두 모듈 + 이 러너."""
    out = off.source_hashes(repo)
    for name in TR_SOURCES + (SOURCE_FILE,):
        out[name] = cs.file_sha(repo / name)
    return out


def _check_ref_record(path: Path, *, want_task: dict) -> dict:
    record = cs.read_json(path)
    if record.get("status") != "complete" or record.get("result_sha") != cs.sha(cs.canonical(record.get("result"))):
        raise ValueError(f"기준 기록이 완료·SHA 검증에 실패: {path}")
    out_dir = path.parent.parent
    if not cs._rl_ok(out_dir, record):
        raise ValueError(f"기준 기록의 RL 부가 파일 누락·불일치: {path}")
    task = record["task"]
    for k, v in want_task.items():
        if task.get(k) != v:
            raise ValueError(f"기준 기록의 작업 축 {k} = {task.get(k)!r} ≠ {v!r}: {path}")
    return record


def gate_references(k15_dir, k14_dir) -> dict:
    """관문 compat-16000의 기준 기록(읽기만) — K14 S3 상한 계획의 관문 작업, K15 계획의 정적 끔 작업·보호 판 S3a P2 seed 19 기록.

    K14 계획은 `s3_menu_v2.load_plan`으로, K15 계획·평가 계획은 그 모듈의 `load_plan`·`load_eval_plan`으로 검증하고, 기록은 완료·SHA·RL
    부가 파일·작업 축을 확인한다. 반환 {기준 키: dict(path, task_id, result_sha, rl_sha256, plan_sha, schedule, binding)}."""
    from experiments import eval_menu_rl_s3 as ev

    p14, p15 = ev.k14_paths(k14_dir), ev.k15_paths(k15_dir)
    plan14 = m.load_plan(p14["plan"])
    plan15 = off.load_plan(p15["plan"])
    if plan14["design"]["item_set"] != off.plan_base(plan15):
        raise ValueError(f"K14 계획의 항목 집합 {plan14['design']['item_set']} ≠ K15 계획의 바탕 {off.plan_base(plan15)}")
    ev15 = off.load_eval_plan(p15["eval_plan"], plan15)
    refs = {}
    for t in gate_tasks(None):
        key = t["reference_key"]
        if key.startswith("k14|"):
            want = {k: t[k] for k in ("kind", "payload", "seed") + (("composition", "item") if t["kind"] == "static"
                                                                     else ("scenario", "item", "policy"))}
            matches = [x for x in plan14["tasks"] if x["stage"] == "selection" and all(x.get(k) == v for k, v in want.items())]
            plan_sha_value, tasks_dir = m.plan_sha(plan14), p14["tasks"]
        elif t["kind"] == "static":
            want = dict(kind="static", payload=16000, composition=t["composition"], item=OFF, seed=t["seed"])
            matches = [x for x in plan15["tasks"] if all(x.get(k) == v for k, v in want.items())]
            plan_sha_value, tasks_dir = off.plan_sha(plan15), p15["tasks"]
        else:
            g = GATE_K15_EVAL
            want = dict(kind="transition", payload=16000, scenario=g["scenario"], policy=g["policy"], seed=g["seed"])
            matches = [x for x in plan15["tasks"] if x["group"] == "evaluation" and x.get("variant") == g["variant"]
                       and all(x.get(k) == v for k, v in want.items())]
            plan_sha_value, tasks_dir = off.plan_sha(plan15), p15["tasks"]
        if len(matches) != 1:
            raise ValueError(f"관문 기준 작업을 하나로 못 찾음: {key} ({len(matches)}개)")
        src = matches[0]
        schedule = binding = None
        if key.startswith("k15|evaluation"):
            b = ev15["bindings"][src["task_id"]]
            kind, src_id = b["source"]
            bg_entry = None
            # 기록 출처는 `eval_menu_rl_s3.baseline_index`와 같은 셋 — off = K15, s3 = K14, beguard = K15 계획이 고정한 BE 보호 판
            # (`eval_menu_rl_s3.beguard_source` — K15 폴더 옆에서 계획 SHA로 찾는다). 모르는 출처는 거부(옛 코드는 off가 아니면 K14로 봤다).
            if kind == "off":
                tasks_dir = p15["tasks"]
            elif kind == "s3":
                tasks_dir = p14["tasks"]
            elif kind == ev.BEGUARD_SOURCE:
                bg_entry = ev.beguard_entry(ev.beguard_source(k15_dir), src_id, b, src)
                tasks_dir = bg_entry["path"].parent
            else:
                raise ValueError(f"알 수 없는 기록 출처 {b['source']} ({src['task_id']})")
            schedule = list(b["schedule"])
            record = _check_ref_record(tasks_dir / f"{src_id}.json", want_task=want)
            if record["result"].get("schedule") != schedule:
                raise ValueError(f"관문 기준 기록의 일정이 K15 평가 계획과 다르다: {key}")
            if bg_entry is not None and (record.get("plan_sha") != bg_entry["record_plan_sha"]
                                         or record.get("task") != bg_entry["record_task"]):
                raise ValueError(f"관문 기준 BE 보호 판 기록의 계획 SHA·작업이 K15 계획이 고정한 것과 다르다: {key}")
            binding = record["binding"]
            task_id = src_id
        else:
            record = _check_ref_record(tasks_dir / f"{src['task_id']}.json", want_task=want)
            task_id = src["task_id"]
            if t["kind"] == "transition":
                schedule = [t["item"]] * 3
        refs[key] = dict(path=rel(tasks_dir / f"{task_id}.json"), task_id=task_id, result_sha=record["result_sha"],
                         rl_sha256=record["rl_series"]["sha256"], plan_sha=plan_sha_value, schedule=schedule,
                         binding=binding)
    return _jl(refs)


def base_of_k15(k15_dir) -> str:
    """K15 상한 결과 폴더의 바탕 항목 집합(`s3_menu_v2_off` 계획의 `s3.item_set`) — 3GPP 상한은 같은 메뉴로 잰다(결정 135 ①)."""
    from experiments import eval_menu_rl_s3 as ev

    return off.plan_base(cs.read_json(ev.k15_paths(k15_dir)["plan"]))


def plan_value(git_commit: str, sources: dict, references: dict | None, *, k15_dir=None, k14_dir=None,
               jitter: bool = JITTER, rate_mbps: int = RATE_MBPS, base: str | None = None) -> dict:
    if base is None:
        base = base_of_k15(k15_dir) if k15_dir is not None else off.BASE_ITEM_SET
    tasks = enumerate_tasks(references, jitter, rate_mbps, base)
    subs = subsets(tasks, base)
    return _jl(dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                    traffic=traffic_spec(TRAFFIC, jitter, rate_mbps), design=design(jitter, rate_mbps, base),
                    baselines=dict(k15=None if k15_dir is None else rel(resolve(k15_dir)),
                                   k14=None if k14_dir is None else rel(resolve(k14_dir))),
                    references=references, tasks=tasks, subsets=subs, counts=counts_of(subs)))


def create_plan(path, *, k15_dir=None, k14_dir=None, dry_run=False, jitter: bool = JITTER,
                rate_mbps: int = RATE_MBPS) -> dict:
    """계획을 만든다. dry-run이 아니면 소스가 HEAD에 커밋돼 있어야 하고 K14·K15 기준 기록이 있어야 한다. 같은 계획이 이미 있으면 통과,
    다른 계획이면 거부(덮어쓰지 않는다 — 새 경로를 쓴다). `jitter`(결정 116, CLI `--jitter`)는 기본 끔, `rate_mbps`(결정 118 (나), CLI
    `--rate-mbps`)는 기본 10."""
    tri.check_traffic(TRAFFIC, jitter, rate_mbps)
    sources = source_hashes()
    if dry_run:
        refs = gate_references(k15_dir, k14_dir) if (k15_dir and k14_dir) else None
        return plan_value(cs.git_head_or_none() or "0" * 40, sources, refs, k15_dir=k15_dir, k14_dir=k14_dir,
                          jitter=jitter, rate_mbps=rate_mbps)
    if not (k15_dir and k14_dir):
        raise ValueError("계획에는 --k15·--k14(관문 compat-16000 기준 기록)가 필요하다")
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        shown = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO, capture_output=True)
        if shown.returncode != 0 or cs.sha(shown.stdout) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, gate_references(k15_dir, k14_dir), k15_dir=k15_dir, k14_dir=k14_dir,
                       jitter=jitter, rate_mbps=rate_mbps)
    path = Path(path)
    if path.exists():
        if cs.read_json(path) == value:
            return value
        raise ValueError(f"{path}에 다른 계획이 있다 — 덮어쓰지 않는다(새 경로를 쓴다)")
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    """계획을 읽고 맞댄다(부동소수 계산 없음 — PyPy `run`): 형식·트래픽(지금 코드의 TR 상수 = 계획의 것)·설계·작업 목록·묶음·수.
    지터(결정 116)는 계획에 실린 값(`traffic.jitter`)으로, 전송률(결정 118 (나))은 계획 트래픽의 `params.rate_bps`로 트래픽·설계·작업 목록을
    다시 만들어 맞댄다 — 작업 하나의 지터·전송률만 달라도 거부."""
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("s3_tr38838 계획이 아니다")
    jitter = plan_jitter(plan)
    rate = plan_rate_mbps(plan)
    if plan.get("traffic") != traffic_spec(TRAFFIC, jitter, rate):
        raise ValueError("계획의 트래픽이 지금 코드의 트래픽(TR 상수 블록)과 다르다 — 상수가 바뀌었으면 새 계획")
    base = plan_base(plan)
    if plan.get("design") != _jl(design(jitter, rate, base)):
        raise ValueError("계획의 설계가 이 러너의 고정 설계와 다르다")
    tasks = enumerate_tasks(plan.get("references"), jitter, rate, base)
    if (plan.get("tasks") != tasks or plan.get("subsets") != subsets(tasks, base)
            or plan.get("counts") != counts_of(subsets(tasks, base))):
        raise ValueError("계획의 작업 목록·묶음·수가 이 러너의 고정 목록과 다르다")
    if not plan.get("references") or any(t["reference"] is None for t in tasks if t["group"] == "gate"):
        raise ValueError("계획에 관문 기준 기록이 없다(dry-run 계획은 실행할 수 없다)")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40 or not plan.get("source_sha"):
        raise ValueError("계획에 git commit·source SHA 누락")
    return plan


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단(TR 상수 블록·측정 파일이 바뀌었으면 새 계획)")


# ======================================================================
# 실행 — `s3_menu_v2`의 실행기 코드 객체에 이 모듈의 이름만 묶는다
# ======================================================================
def task_schedule(task, bindings=None):
    """정적 None, 선택 전환 = 항목 셋, 관문 전환 = 작업의 일정, 평가 = 고정 평가 계획('실행' 칸만, P0·AGILE은 None)."""
    if task["kind"] == "static":
        return None
    if task["stage"] == "selection":
        return [task["item"]] * 3
    if task["stage"] == "gate":
        return None if task.get("schedule") is None else list(task["schedule"])
    if task["policy"] in BASE_POLICIES:
        return None
    if bindings is None or task["task_id"] not in bindings or bindings[task["task_id"]].get("schedule") is None:
        raise ValueError(f"평가 작업의 일정이 고정되지 않았다(freeze 먼저): {task['task_id']}")
    return list(bindings[task["task_id"]]["schedule"])


def expected_binding(task, eval_plan, eval_sha):
    """기록에 실을 고정. 관문 평가 재실행 = 기준 기록의 고정 그대로, 평가 = 이 러너의 평가 계획('실행' 칸만)."""
    if task["stage"] == "gate":
        return task.get("binding")
    if task["stage"] != "evaluation":
        return None
    if eval_plan is None:
        raise ValueError(f"평가 계획 없이 평가 기록을 검증할 수 없다: {task['task_id']}")
    b = eval_plan["bindings"][task["task_id"]]
    if b["action"] != "run":
        raise ValueError(f"{task['task_id']}: 고정 평가 계획이 이 칸을 실행으로 묶지 않았다({b['action']})")
    return dict(eval_plan_sha=eval_sha, policy=b["policy"], schedule=b["schedule"])


def _rebind(fn, name, **names):
    """`fn`의 코드 객체를 그대로 쓰고 전역 이름 몇 개만 바꿔 묶은 새 함수(`s3_menu_v2_beguard._rebind`와 같은 규칙)."""
    missing = set(names) - bg.global_names(fn.__code__)
    if missing:
        raise ValueError(f"{fn.__qualname__}가 부르지 않는 이름: {sorted(missing)}")
    namespace = dict(fn.__globals__)
    namespace.update(names)
    new = types.FunctionType(fn.__code__, namespace, name, fn.__defaults__, fn.__closure__)
    new.__kwdefaults__ = dict(fn.__kwdefaults__ or {})
    new.__doc__ = fn.__doc__
    new.__qualname__ = name
    new.__module__ = __name__
    return new


_validate_base = _rebind(m.validate_completion, "_validate_base", task_schedule=task_schedule)


def validate_completion(record, task, plan_sha_value, plan_sources, binding) -> None:
    """`s3_menu_v2.validate_completion`(일정 = 이 러너의 `task_schedule`) + 트래픽 혼합 거부(`check_record_traffic` — 계획 트래픽은
    `task_plan_traffic`, 결정 116·118)."""
    _validate_base(record, task, plan_sha_value, plan_sources, binding)
    check_record_traffic(record, task, task_plan_traffic(task))


def _worker(args):
    task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


execute_task = _rebind(m.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
load_records = _rebind(m.load_records, "load_records", validate_completion=validate_completion,
                       expected_binding=expected_binding)


def _check_choice(items, values, chosen, candidates=None) -> bool:
    cand = list(items) if candidates is None else list(candidates)
    return chosen == min(cand, key=lambda i: (values[i], list(items).index(i)))


def load_eval_plan(path, plan) -> dict:
    """고정 평가 계획을 읽고 내부 일관성을 본다(비교만 — PyPy `run`): 조성 최선·P1*가 실린 값의 최소, 일정 = 결정 66(보호 판은 후보 제한),
    고정 = 선택에서 유도한 것. 기록과의 대조(선택 다시 계산)는 summarize·audit가 한다."""
    value = cs.read_json(path)
    items = plan_items(plan)
    if (value.get("format") != FORMAT or value.get("experiment") != EVAL_EXPERIMENT
            or value.get("plan_sha") != plan_sha(plan) or value.get("traffic") != plan["traffic"]
            or value.get("items") != items):
        raise ValueError("평가 계획이 이 계획의 것이 아니다")
    if set(value.get("selection_records") or {}) != set(plan["subsets"]["selection"]):
        raise ValueError("평가 계획의 선택 기록 목록이 계획과 다르다")
    so, sg, g = value["selection"]["original"], value["selection"]["beguard"], value["guard"]
    allowed = {c: [i for i in items if i not in g[c]["excluded"]] for c in COMPOSITIONS}
    for sel, cand in ((so, {c: items for c in COMPOSITIONS}), (sg, allowed)):
        for c in COMPOSITIONS:
            ms = sel["static_mean_us"][c]
            if set(ms) != set(items) or not _check_choice(items, ms, sel["p2_by_composition"][c], cand[c]):
                raise ValueError(f"평가 계획의 조성 최선이 실린 정적 평균과 맞지 않다: {c}")
    for s in SCENARIOS:
        if so["p2_schedule_by_scenario"][s] != m.p2_phase_schedule(items, so["static_mean_us"], so["p2_by_composition"],
                                                                   s)["schedule"]:
            raise ValueError(f"평가 계획의 원래 판 P2 일정이 맞지 않다: {s}")
        if sg["p2_schedule_by_scenario"][s] != bg.p2_phase_schedule_guarded(
                items, sg["static_mean_us"], sg["p2_by_composition"], s, allowed)["schedule"]:
            raise ValueError(f"평가 계획의 BE 보호 판 P2 일정이 맞지 않다: {s}")
        if not _check_choice(items, so["p1star_scores"][s], so["p1star_by_scenario"][s]):
            raise ValueError(f"평가 계획의 원래 판 P1*가 실린 점수와 맞지 않다: {s}")
        out = bg.p1star_excluded(g, s)
        if not _check_choice(items, sg["p1star_scores"][s], sg["p1star_by_scenario"][s],
                             [i for i in items if i not in out]):
            raise ValueError(f"평가 계획의 BE 보호 판 P1*가 실린 점수와 맞지 않다: {s}")
    if value.get("bindings") != _jl(bindings_from(plan, value["selection"])):
        raise ValueError("평가 계획의 고정이 선택에서 유도한 것과 다르다")
    return value


run_tasks = _rebind(m.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources,
                    load_eval_plan=load_eval_plan, expected_binding=expected_binding,
                    validate_completion=validate_completion, task_schedule=task_schedule, execute_task=execute_task,
                    _worker=_worker, EXPERIMENT=EXPERIMENT)
#: `s3_menu_v2`에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "load_records": ("validate_completion", "expected_binding"),
    "_validate_base": ("task_schedule",),
    "run_tasks": ("load_plan", "verify_sources", "load_eval_plan", "expected_binding", "validate_completion",
                  "task_schedule", "execute_task", "_worker", "EXPERIMENT"),
}


def effective_ids(plan, subset, eval_plan) -> list[str]:
    if subset == "evaluation":
        return [tid for tid in plan["subsets"]["evaluation"] if eval_plan["bindings"][tid]["action"] == "run"]
    return list(plan["subsets"][subset])


def run(plan_path, output, *, subset=None, task_ids=None, eval_plan_path=None, compat_path=None, **kw) -> dict:
    """`run_tasks` 앞단 — `evaluation`은 고정 평가 계획이 '실행'으로 묶은 칸만 고른다(K15 모듈과 같은 방식)."""
    if subset == "evaluation":
        plan = load_plan(plan_path)
        ev_path = Path(eval_plan_path) if eval_plan_path else Path(output) / "eval_plan.json"
        if not ev_path.is_file():
            raise ValueError(f"evaluation은 고정 평가 계획이 있어야 고를 수 있다 — `freeze` 먼저 (평가 계획 {ev_path})")
        ids = effective_ids(plan, subset, load_eval_plan(ev_path, plan))
        return run_tasks(plan_path, output, task_ids=",".join(ids), eval_plan_path=ev_path, compat_path=compat_path, **kw)
    return run_tasks(plan_path, output, subset=subset, task_ids=task_ids, eval_plan_path=eval_plan_path,
                     compat_path=compat_path, **kw)


# ======================================================================
# compat — 관문 compat-16000(새 경로의 16000 B 실행 대 기존 기록)
# ======================================================================
def _without(value: dict, keys) -> dict:
    return {k: v for k, v in value.items() if k not in keys}


def compare_gate(task, record, rl, old_record, old_rl) -> list[dict]:
    """결과(`task` 빼고)·RL 부가 파일(실행 식별 빼고) 잎마다 정확히(합 유래 실수만 1e-12), 작업 물리 축·고정 같음."""
    rows = cs.compare_fields("result", _without(record["result"], ("task",)), _without(old_record["result"], ("task",)))
    rows += cs.compare_fields("rl_series", _without(rl, RL_IDENTITY_KEYS), _without(old_rl, RL_IDENTITY_KEYS))
    rows += cs.compare_fields("task", {k: task.get(k) for k in GATE_TASK_AXES},
                              {k: old_record["task"].get(k) for k in GATE_TASK_AXES})
    rows += cs.compare_fields("binding", {"b": record.get("binding")}, {"b": old_record.get("binding")})
    return rows


def run_compat(plan_path, output, report=None) -> tuple[int, dict]:
    """관문 비교. 0 = PASS, 1 = 불일치·오류, 3 = 관문 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    gate = list(plan["subsets"]["gate"])
    records = load_records(plan, output, gate, require_all=False)
    errors, comparisons = [], []
    for tid in gate:
        if tid not in records:
            continue
        task = tasks[tid]
        try:
            ref = task["reference"]
            path = resolve(ref["path"])
            old = _check_ref_record(path, want_task={})
            if old["result_sha"] != ref["result_sha"] or old["rl_series"]["sha256"] != ref["rl_sha256"]:
                raise ValueError(f"기준 기록이 계획 때와 다르다: {ref['path']}")
            rl = cs.read_gzip_json(Path(output) / records[tid]["rl_series"]["path"])
            old_rl = cs.read_gzip_json(path.parent.parent / old["rl_series"]["path"])
            rows = compare_gate(task, records[tid], rl, old, old_rl)
            mismatches = [r for r in rows if not r["equal"]]
            modes = {}
            for r in rows:
                modes[r["mode"]] = modes.get(r["mode"], 0) + 1
            comparisons.append(dict(
                task_id=tid, kind=task["kind"], reference_key=task["reference_key"], reference=ref["path"],
                reference_task_id=ref["task_id"], new_result_sha=records[tid]["result_sha"],
                original_result_sha=old["result_sha"],
                fingerprint_equal=records[tid]["result"]["fingerprint"] == old["result"]["fingerprint"],
                compared_fields_by_mode=modes, equal=bool(rows) and not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=records[tid]["runtime"].get("python_implementation"),
                original_interpreter=old["runtime"].get("python_implementation")))
        except Exception as exc:
            errors.append(dict(task_id=tid, error=repr(exc)))
    missing = [tid for tid in gate if tid not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status, checked_utc=cs.utc_now(),
                 targets=len(gate), compared=len(comparisons), missing=missing, mismatched=mismatched, errors=errors,
                 rule=plan["design"]["gate"]["rule"], comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# freeze — 선택 기록 → 두 판의 선택 → 평가 고정
# ======================================================================
def selection_inputs(records, items=ITEMS) -> dict:
    """선택 기록 → {static_p95_us[comp][item], be_success_bytes[comp][item], transition_phase_p95_us[scen][item]}(seed 1–3 값).
    `s3_menu_v2_beguard.selection_inputs`와 같은 값(정적 p95 = `secondary.harness_worst_vo_p95_us`, BE = `be.model_success_bytes`,
    전환 = 구간 p95 셋) — 한 트래픽."""
    static, be, trans = {}, {}, {}
    for record in records.values():
        t, r = record["task"], record["result"]
        if t["stage"] != "selection":
            continue
        if t["traffic"] != TRAFFIC:
            raise ValueError(f"선택 기록의 트래픽이 {TRAFFIC}가 아니다: {t['task_id']}")
        if t["kind"] == "static":
            static[(t["composition"], t["item"], t["seed"])] = r["secondary"]["harness_worst_vo_p95_us"]
            be[(t["composition"], t["item"], t["seed"])] = r["be"]["model_success_bytes"]
        else:
            trans[(t["scenario"], t["item"], t["seed"])] = [p["worst_vo_p95_us"] for p in r["phases"]]
    return _jl(dict(
        static_p95_us={c: {i: [static[(c, i, s)] for s in SELECTION_SEEDS] for i in items} for c in COMPOSITIONS},
        be_success_bytes={c: {i: [be[(c, i, s)] for s in SELECTION_SEEDS] for i in items} for c in COMPOSITIONS},
        transition_phase_p95_us={sc: {i: [trans[(sc, i, s)] for s in SELECTION_SEEDS] for i in items} for sc in SCENARIOS}))


def select_both(inputs, items=ITEMS) -> dict:
    """두 판의 선택 — `s3_menu_v2_off.select_both`가 크기마다 부르는 함수 그대로(원래 판 `select_payload`, 보호 판 `be_guard` +
    `select_payload_guarded`), 한 트래픽."""
    items = list(items)
    guard = bg.be_guard(items, inputs["be_success_bytes"])
    original = m.select_payload(items, inputs["static_p95_us"], inputs["transition_phase_p95_us"])
    guarded = bg.select_payload_guarded(items, inputs["static_p95_us"], inputs["transition_phase_p95_us"], guard)
    return _jl(dict(guard=guard, original=original, beguard=guarded))


def schedules_by_variant(selection) -> dict:
    return {v: bg.schedules_of(selection[v]) for v in VARIANTS}


def bindings_from(plan, selection) -> dict:
    """평가 후보마다 고정: P0·AGILE = 일정 없음·실행, P1*·P2 = 그 판의 일정. 보호 판 칸의 일정이 같은 칸(시나리오·정책·seed)의 원래 판
    일정과 같으면 원래 판 기록을 다시 쓴다(`reuse`, 출처 = 원래 판 작업)."""
    sched = schedules_by_variant(selection)
    tasks = [t for t in plan["tasks"] if t["stage"] == "evaluation"]
    original = {(t["scenario"], t["policy"], t["seed"]): t["task_id"] for t in tasks if t["variant"] == "original"}
    out = {}
    for t in tasks:
        tid, pol = t["task_id"], t["policy"]
        if pol in BASE_POLICIES:
            out[tid] = dict(policy=pol, variant=None, schedule=None, action="run", source=tid)
            continue
        s = list(sched[t["variant"]][t["scenario"]][pol])
        if t["variant"] == "beguard" and s == sched["original"][t["scenario"]][pol]:
            out[tid] = dict(policy=pol, variant="beguard", schedule=s, action="reuse",
                            source=original[(t["scenario"], pol, t["seed"])])
        else:
            out[tid] = dict(policy=pol, variant=t["variant"], schedule=s, action="run", source=tid)
    return out


def eval_plan_value(plan, inputs, selection, selection_records) -> dict:
    bindings = bindings_from(plan, selection)
    runs = sum(b["action"] == "run" for b in bindings.values())
    return _jl(dict(format=FORMAT, experiment=EVAL_EXPERIMENT, plan_sha=plan_sha(plan), traffic=plan["traffic"],
                    items=plan_items(plan), inputs=inputs, guard=selection["guard"],
                    selection=dict(original=selection["original"], beguard=selection["beguard"]),
                    selection_records=selection_records, bindings=bindings,
                    counts=dict(evaluation_runs=runs, evaluation_reused=len(bindings) - runs)))


def eval_plan_sha(value) -> str:
    return cs.sha(cs.canonical(value))


def gate_passed(compat_path, plan, output=None) -> bool:
    return m.gate_passed(compat_path, plan, output)


def freeze(plan_path, output, *, compat_path=None, eval_plan_path=None) -> dict:
    """선택 기록 전부(검증 통과) + 관문 PASS → 두 판의 선택 → 평가 계획 고정(한 번 쓰면 바꾸지 않는다)."""
    cs.require_cpython("freeze")
    plan = load_plan(plan_path)
    output = Path(output)
    report = Path(compat_path) if compat_path else output / "compat.json"
    if not gate_passed(report, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {report}")
    records = load_records(plan, output, plan["subsets"]["selection"])
    inputs = selection_inputs(records, plan_items(plan))
    selection = select_both(inputs, plan_items(plan))
    value = eval_plan_value(plan, inputs, selection, {tid: r["result_sha"] for tid, r in sorted(records.items())})
    path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    cs.immutable_json(path, value)
    return value


crosscheck = _rebind(m.crosscheck, "crosscheck", load_plan=load_plan, load_eval_plan=load_eval_plan,
                     load_records=load_records, EXPERIMENT=EXPERIMENT)


# ======================================================================
# 기록 읽기 — 판별 평가 기록 묶음(요약·RL 러너·응용 모델 일반화 요약 공통)
# ======================================================================
def load_all(plan_path, output, *, compat_path=None, eval_plan_path=None):
    """계획·평가 계획·선택 + 평가('실행' 칸) 기록 전부(검증 통과) + 관문 PASS. 평가 계획의 입력·선택은 지금 기록에서 다시 계산한 것과
    같아야 한다(CPython — 같은 함수)."""
    plan = load_plan(plan_path)
    output = Path(output)
    report = Path(compat_path) if compat_path else output / "compat.json"
    if not gate_passed(report, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {report}")
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    eval_plan = load_eval_plan(ev_path, plan)
    sel = load_records(plan, output, plan["subsets"]["selection"])
    if {tid: r["result_sha"] for tid, r in sel.items()} != eval_plan["selection_records"]:
        raise ValueError("선택 기록이 평가 계획이 고정한 기록과 다르다")
    inputs = selection_inputs(sel, plan_items(plan))
    if inputs != eval_plan["inputs"] or select_both(inputs, plan_items(plan)) != dict(guard=eval_plan["guard"],
                                                                                         **eval_plan["selection"]):
        raise ValueError("평가 계획의 입력·선택이 지금 선택 기록에서 다시 계산한 것과 다르다")
    run_ids = effective_ids(plan, "evaluation", eval_plan)
    evals = load_records(plan, output, run_ids, eval_plan=eval_plan)
    return plan, eval_plan, sel, evals


def variant_records(plan, eval_plan, evals, variant) -> dict:
    """판 하나의 평가 기록 {(정책, 시나리오, seed): 기록} — P0·AGILE은 공통, P1*·P2는 그 판(다시 쓰는 칸은 출처 기록)."""
    out = {}
    for t in plan["tasks"]:
        if t["stage"] != "evaluation" or t["variant"] not in (None, variant):
            continue
        b = eval_plan["bindings"][t["task_id"]]
        out[(t["policy"], t["scenario"], t["seed"])] = evals[b["source"]]
    return out


def variant_results(plan, eval_plan, evals) -> dict:
    """{(판|None, 정책, 시나리오): {seed: 결과}} — `rl_capture.load_baselines`의 `values`와 같은 모양(P0·AGILE은 판 None)."""
    out = {}
    for v in VARIANTS:
        for (pol, sc, seed), rec in variant_records(plan, eval_plan, evals, v).items():
            key = (None if pol in BASE_POLICIES else v, pol, sc)
            out.setdefault(key, {})[seed] = rec["result"]
    return out


# ======================================================================
# summarize — S3 상한 표(CPython)
# ======================================================================
#: 평가 표 — `s3_menu_v2.evaluation_tables` 코드 그대로, 크기 축 = 이 트래픽 하나, 항목 이름 = 끔을 아는 판.
evaluation_tables = _rebind(m.evaluation_tables, "evaluation_tables", item_name=off.item_name, PAYLOADS=(TRAFFIC,))


def _eval_records_for_table(plan, eval_plan, evals, variant) -> dict:
    """`evaluation_tables`가 읽는 모양({임의 키: 기록}, 작업 축 (payload, scenario, policy, seed)) — 판 하나."""
    out = {}
    for (pol, sc, seed), rec in variant_records(plan, eval_plan, evals, variant).items():
        task = dict(rec["task"], policy=pol, scenario=sc, seed=seed, payload=TRAFFIC, stage="evaluation")
        out[f"{pol}|{sc}|{seed}"] = dict(rec, task=task)
    return out


def _mean_or_none(xs):
    return None if not xs or any(x is None for x in xs) else mean(xs)


def frame_tables(results) -> list[dict]:
    """정책 × 시나리오: 프레임 완료 p95(전체·구간, 결정 73 — 3GPP 프레임), PDB 만족률(결정 109 — 최악 STA·목표 충족 STA 비율·합산; 주 30 ms
    `pdb`·보조 10 ms `pdb_aux`), 폐기 칸 표시."""
    rows = []
    for (variant, pol, sc), by_seed in sorted(results.items(), key=lambda kv: (str(kv[0][0]), kv[0][1], kv[0][2])):
        res = [by_seed[s] for s in EVAL_SEEDS]
        g = [r["group_diagnostics"] for r in res]
        labels = list(m.phase_labels(sc))
        rows.append(dict(
            variant=variant, policy=pol, scenario=sc,
            frame_completion_p95_us=dict(whole=[x.get("worst_sta_group_completion_p95_us") for x in g],
                                         **{lb: [(x["frame_completion_by_phase"] or {}).get(lb, {})
                                                 .get("worst_sta_frame_completion_p95_us") for x in g] for lb in labels}),
            frame_completion_mean_us=_mean_or_none([x.get("worst_sta_group_completion_p95_us") for x in g]),
            frame_completion_unavailable_seeds=[s for s, x in zip(EVAL_SEEDS, g) if not x["frame_completion_available"]],
            unfinished_frames=[x.get("unfinished_groups") for x in g],
            pdb=_pdb_columns(g, labels, "pdb"), pdb_aux=_pdb_columns(g, labels, "pdb_aux"),
            vo_drops=sum(x["counts"]["dropped_fragments"] for x in g)))
    for r in rows:
        for key in ("pdb", "pdb_aux"):
            r[key + "_mean"] = {lb: {k: _mean_or_none(v) for k, v in d.items() if k != "unsatisfied"}
                                for lb, d in r[key].items()}
    return rows


def _pdb_columns(g, labels, prefix) -> dict:
    """seed별 PDB 값 열 — prefix `pdb` = 주 PDB 30 ms, `pdb_aux` = 보조 10 ms(결정 109). 보조 키가 없는 기록(결정 109 이전)은 거부."""
    if any(prefix + "_whole" not in x for x in g):
        raise ValueError(f"기록에 {prefix}_whole이 없다 — 결정 109 이전 기록(새 계획으로 다시 돈다)")
    out = {lb: dict(worst_sta_rate=[x[prefix + "_by_phase"][lb]["worst_sta_rate"] for x in g],
                    fraction_sta_meeting_target=[x[prefix + "_by_phase"][lb]["fraction_sta_meeting_target"] for x in g],
                    pooled_rate=[x[prefix + "_by_phase"][lb]["pooled_rate"] for x in g]) for lb in labels}
    out["whole"] = dict(worst_sta_rate=[x[prefix + "_whole"]["worst_sta_rate"] for x in g],
                        fraction_sta_meeting_target=[x[prefix + "_whole"]["fraction_sta_meeting_target"] for x in g],
                        pooled_rate=[x[prefix + "_whole"]["pooled_rate"] for x in g],
                        unsatisfied={k: sum(x[prefix + "_whole"]["unsatisfied"][k] for x in g)
                                     for k in ("late", "dropped", "undelivered")})
    return out


ITEM_COLUMNS = ("variant", "scenario", "phase", "composition", "policy", "item", "p95_mean_us",
                *(f"p95_seed{s}_us" for s in EVAL_SEEDS), "gate_met", "be_success_bytes_mean", "be_vs_p0_pct", "be_flag",
                "frame_completion_p95_mean_us", "pdb_worst_sta_rate_mean", "pdb_pooled_rate_mean",
                "pdb_fraction_sta_meeting_target_mean", "pdb_aux_worst_sta_rate_mean", "pdb_aux_pooled_rate_mean",
                "pdb_aux_fraction_sta_meeting_target_mean")


def item_rows(tables, frames) -> list[dict]:
    """판 × 시나리오 × 구간(+ 전체) × 정책 행 — `tr38838_capture`가 다시 계산해 맞대는 표."""
    fidx = {(r["variant"], r["policy"], r["scenario"]): r for r in frames}
    rows = []
    for v in VARIANTS:
        block = tables[v][TRAFFIC]
        for sc in SCENARIOS:
            b = block[sc]
            for label, ph in list(b["phases"].items()) + [("whole", None)]:
                for pol in ("P0", "P1star", "P2") + m.AGILE_POLICIES:
                    fr = fidx[(None if pol in BASE_POLICIES else v, pol, sc)]
                    if ph is None:
                        w = b["whole"][pol]
                        row = dict(variant=v, scenario=sc, phase="whole", composition="", policy=pol, item="",
                                   p95_mean_us=None, gate_met=None, be_success_bytes_mean=w["be_success_bytes"]["mean"],
                                   be_vs_p0_pct=w["be_success_bytes_vs_p0"]["relative_change_pct"],
                                   be_flag=w["be_success_bytes_vs_p0"]["flag_decrease_10pct"],
                                   frame_completion_p95_mean_us=fr["frame_completion_mean_us"])
                        row.update({f"p95_seed{s}_us": None for s in EVAL_SEEDS})
                    else:
                        x = ph["policies"][pol]
                        row = dict(variant=v, scenario=sc, phase=label, composition=ph["composition"], policy=pol,
                                   item=x["item_name"] or "", p95_mean_us=x["p95_us"]["mean"],
                                   gate_met=ph["gate"]["gate_numeric_conditions_met"] if pol == "P1star" else None,
                                   be_success_bytes_mean=x["be_success_bytes"]["total"]["mean"],
                                   be_vs_p0_pct=x["be_success_bytes_vs_p0"]["relative_change_pct"],
                                   be_flag=x["be_success_bytes_vs_p0"]["flag_decrease_10pct"],
                                   frame_completion_p95_mean_us=_mean_or_none(fr["frame_completion_p95_us"][label]))
                        row.update({f"p95_seed{s}_us": val for s, val in zip(EVAL_SEEDS, x["p95_seed_values"])})
                    for key in ("pdb", "pdb_aux"):
                        pm = fr[key + "_mean"]["whole" if ph is None else label]
                        row.update({f"{key}_worst_sta_rate_mean": pm["worst_sta_rate"],
                                    f"{key}_pooled_rate_mean": pm["pooled_rate"],
                                    f"{key}_fraction_sta_meeting_target_mean": pm["fraction_sta_meeting_target"]})
                    rows.append(row)
    return rows


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, bool):
        return "true" if x else "false"
    return repr(x) if isinstance(x, float) else str(x)


def csv_text(columns, rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in columns])
    return buf.getvalue()


def _ms(us):
    return "—" if us is None else f"{us / 1000:.2f}"


def _pct(x):
    return "—" if x is None else f"{x:+.1f} %"


def _rate(x):
    return "—" if x is None else f"{100 * x:.2f} %"


def markdown(value) -> str:
    names = value["item_names"]
    jittered = value["traffic"]["jitter"] is True
    rate = traffic_rate_mbps(value["traffic"])
    rated = rate != RATE_MBPS
    lines = [f"# 3GPP TR 38.838 Model 1 S3 상한 (결정 71·102 2단계{' · 결정 116 지터 켬' if jittered else ''}"
             f"{f' · 결정 118 (나) {rate_label(rate)}' if rated else ''}) — 판정 없음", "",
             f"트래픽 `{value['traffic']['name']}`(지터 {jitter_label(value['traffic']['jitter'])}"
             f"{f', {rate_label(rate)}' if rated else ''}), 계획 `{value['plan_sha'][:12]}`, "
             f"평가 계획 `{value['eval_plan_sha'][:12]}`. TR 수치는 TR 38.838 V17.0.0 원문과 대조함(`tr38838_inputs.py` 상수 블록). "
             f"PDB 만족률은 결정 109 정의 — 주 PDB 30 ms(TR Table 5.5.2.1-1 기본, 결정 102), "
             f"보조 PDB 10 ms(같은 표의 선택 값, 결정 109).", ""]
    for v in VARIANTS:
        sel = value["selection"][v]
        lines += [f"## {VARIANT_NAMES[v]}", "",
                  "조성 최선: " + ", ".join(f"{c} {names[sel['p2_by_composition'][c]]}" for c in COMPOSITIONS), ""]
        for sc in SCENARIOS:
            b = value["evaluation"][v][TRAFFIC][sc]
            sched = b["schedules"]
            lines += [f"### {sc} — P1\\* {[names[i] for i in sched['P1star']]} · P2 {[names[i] for i in sched['P2']]}", "",
                      "| 구간 | P0 | P1\\* | P2 | AGILE-LOW | AGILE-HIGH | 관문(결정 28) | P2 BE vs P0 |",
                      "|---|---|---|---|---|---|---|---|"]
            for label, ph in b["phases"].items():
                p = ph["policies"]
                lines.append(f"| {label} | " + " | ".join(_ms(p[pol]["p95_us"]["mean"]) for pol in
                                                        ("P0", "P1star", "P2", "AGILE-LOW", "AGILE-HIGH"))
                             + f" | {'충족' if ph['gate']['gate_numeric_conditions_met'] else '미충족'} "
                             f"({_pct(ph['gate']['relative_regret_pct'])}) | "
                             f"{_pct(p['P2']['be_success_bytes_vs_p0']['relative_change_pct'])}"
                             f"{' ⚑' if p['P2']['be_success_bytes_vs_p0']['flag_decrease_10pct'] else ''} |")
            lines.append("")
        lines += ["전체 [1, 18) s — PDB 열 = **주 PDB 30 ms**(결정 102), 보조 열 = **보조(PDB 10 ms, 결정 109)**:", "",
                  "| 정책 | 시나리오 | 프레임 완료 p95(ms, 전체) | PDB 최악 STA | PDB 목표 충족 STA | PDB 합산 | "
                  "보조 10 ms 최악 STA | 보조 10 ms 목표 충족 STA | 보조 10 ms 합산 | VO 폐기 |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in value["frames"]:
            if r["variant"] not in (None, v):
                continue
            pm, am = r["pdb_mean"]["whole"], r["pdb_aux_mean"]["whole"]
            lines.append(f"| {r['policy']} | {r['scenario']} | {_ms(r['frame_completion_mean_us'])} | "
                         f"{_rate(pm['worst_sta_rate'])} | {_rate(pm['fraction_sta_meeting_target'])} | "
                         f"{_rate(pm['pooled_rate'])} | {_rate(am['worst_sta_rate'])} | "
                         f"{_rate(am['fraction_sta_meeting_target'])} | {_rate(am['pooled_rate'])} | {r['vo_drops']} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def summarize(plan_path, output, *, crosscheck_path, compat_path=None, eval_plan_path=None, summary_dir=None) -> dict:
    """S3 상한 요약(`<output>/summary/`): `summary.json`(정본)·`items.csv`·`summary.md`. 판정 없음."""
    cs.require_cpython("summarize")
    plan, eval_plan, sel, evals = load_all(plan_path, output, compat_path=compat_path, eval_plan_path=eval_plan_path)
    cross = cs.read_json(crosscheck_path)
    # 표준 타이밍 재실행(결정 129 D4 (나)): `rerun_chain.py skip-crosscheck`가 만든 이 계획의 생략 기록이면 이유·근거를
    # 요약에 싣는다. 다른 계획의 생략 기록·형식 오류는 ValueError.
    skipped = rc.crosscheck_skip(cross, plan_sha(plan))
    if skipped is None and (cross.get("status") != "PASS" or cross.get("plan_sha") != plan_sha(plan)
                            or cross.get("shared") != plan["subsets"]["cpython-crosscheck"]):
        raise ValueError("crosscheck가 이 계획의 교차 확인 작업 전부 PASS가 아니다")
    for c in ([] if skipped else cross["comparisons"]):
        if sel[c["task_id"]]["result_sha"] != c["result_sha_a"]:
            raise ValueError(f"crosscheck 뒤 본실행 기록이 바뀜: {c['task_id']}")
    skip_extra = dict(crosscheck_skip=skipped) if skipped else {}
    tables = {v: evaluation_tables(plan, _eval_records_for_table(plan, eval_plan, evals, v),
                                   {TRAFFIC: eval_plan["selection"][v]}) for v in VARIANTS}
    frames = frame_tables(variant_results(plan, eval_plan, evals))
    value = _jl(dict(
        format=FORMAT, experiment=EXPERIMENT, judgement="none — tables only (decision 71: additional validation)",
        plan_sha=plan_sha(plan), eval_plan_sha=eval_plan_sha(eval_plan), traffic=plan["traffic"],
        item_names=off.item_names(plan_base(plan)), guard=eval_plan["guard"], selection=eval_plan["selection"],
        schedules=schedules_by_variant(eval_plan["selection"]), bindings=eval_plan["bindings"],
        evaluation=tables, frames=frames,
        records={tid: r["result_sha"] for tid, r in sorted({**sel, **evals}.items())},
        checks=dict(compat="PASS", crosscheck=cross["status"], crosscheck_interpreters=sorted(
            {c["interpreter_b"]["python_implementation"] for c in cross.get("comparisons", [])}), **skip_extra)))
    rows = item_rows(value["evaluation"], value["frames"])
    out = Path(summary_dir) if summary_dir else Path(output) / SUMMARY_DIR
    out.mkdir(parents=True, exist_ok=True)
    cs.atomic_json(out / "summary.json", value)
    (out / "items.csv").write_text(csv_text(ITEM_COLUMNS, rows), encoding="utf-8")
    (out / "summary.md").write_text(markdown(value), encoding="utf-8")
    return value


# ======================================================================
# audit — 요약·선택 코드를 쓰지 않고 기록에서 다시 계산(CPython)
# ======================================================================
def _a_mean(xs):
    from fractions import Fraction

    xs = list(xs)
    return float(sum((Fraction(x) for x in xs), Fraction(0)) / len(xs))


def _a_pct(values, q=95.0):
    xs = sorted(values)
    if not xs:
        return None
    rank = q / 100.0 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return float(xs[lo]) if lo == hi else float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo))


def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _a_select(d, static, be, trans, variant):
    """감사용 선택 — 선택 함수(`select_payload`·`be_guard`·`select_payload_guarded`)를 쓰지 않고 계획 설계 값으로 다시."""
    items = d["items"]
    sfx = m.BE5_SUFFIX

    def plain(i):
        return i[:-len(sfx)] if i.endswith(sfx) else i

    excluded = {}
    for c, (n_vo, n_be) in d["compositions"].items():
        excluded[c] = []
        if n_be == 0 or variant == "original":
            continue
        for i in items:
            if i.endswith(sfx) and 10 * sum(be[c][i]) * len(be[c][plain(i)]) < 9 * sum(be[c][plain(i)]) * len(be[c][i]):
                excluded[c].append(i)
    means = {c: {i: _a_mean(static[c][i]) for i in items} for c in d["compositions"]}
    best = {c: min((i for i in items if i not in excluded[c]), key=lambda i: (means[c][i], items.index(i)))
            for c in d["compositions"]}
    ref = {c: means[c][best[c]] for c in d["compositions"]}
    p2 = {}
    for sc in d["scenarios"]:
        seq = []
        for k, comp in enumerate(d["phase_compositions"][sc]):
            pick = best[comp]
            a, b = plain(pick), plain(pick) + sfx
            tie = (a in items and b in items and a not in excluded[comp] and b not in excluded[comp]
                   and means[comp][a] == means[comp][b])
            if tie and k:
                pick = b if seq[-1].endswith(sfx) else a
            seq.append(pick)
        p2[sc] = seq
    p1 = {}
    for sc in d["scenarios"]:
        comps = d["phase_compositions"][sc]
        out = [i for c in comps for i in excluded[c]]
        scores = {i: _a_mean([max(v / ref[c] - 1 for v, c in zip(seed_phases, comps)) for seed_phases in trans[sc][i]])
                  for i in items}
        p1[sc] = min((i for i in items if i not in out), key=lambda i: (scores[i], items.index(i)))
    return dict(excluded=excluded, best=best, reference=ref, p2=p2, p1star=p1)


def _a_phase_p95(rl, start, end, stas):
    per = {i: [] for i in stas}
    f = rl["fragments"]
    for sid, enq, done in zip(f["sta_id"], f["enqueue_us"], f["success_us"]):
        if sid in per and done >= 0 and start <= done < end:
            per[sid].append(done - enq)
    vals = [_a_pct(v) for v in per.values()]
    return None if not vals or None in vals else max(vals)


def _a_rate_equal(task, traffic) -> bool:
    """audit: 기록 작업의 전송률 = 계획 설계 트래픽의 전송률(결정 118 (나)). 읽을 수 없으면 거짓(발견으로 남긴다)."""
    try:
        return task_rate_mbps(task) == traffic_rate_mbps(traffic)
    except ValueError:
        return False


def audit(plan_path, output, *, crosscheck_path, compat_path=None, eval_plan_path=None, summary_path=None,
          report=None) -> tuple[int, dict]:
    """선택(두 판)·고정(일정·재사용)·평가 구간 p95(RL 부가 파일의 조각 원기록에서)·관문(결정 28)·BE 표시를 다시 계산해 요약과 맞댄다.
    프레임 완료·PDB의 독립 재계산(입력 재생성 포함)은 `tr38838_capture.py audit`가 한다. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("audit")
    output = Path(output)
    plan = cs.read_json(plan_path)
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    eplan = cs.read_json(ev_path)
    summary = cs.read_json(summary_path or output / SUMMARY_DIR / "summary.json")
    findings = []

    def check(name, ok, detail=None):
        if not ok:
            findings.append(dict(check=name, detail=detail))

    d = plan["design"]
    check("plan sha", summary["plan_sha"] == cs.sha(cs.canonical(plan)))
    check("eval plan sha", summary["eval_plan_sha"] == cs.sha(cs.canonical(eplan)))
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    recs = {}
    for tid, sha in summary["records"].items():
        r = cs.read_json(output / "tasks" / f"{tid}.json")
        ok = r["result_sha"] == sha == cs.sha(cs.canonical(r["result"])) and r["task"] == tasks[tid]
        check(f"record {tid}", ok)
        check(f"record traffic {tid}", r["task"]["traffic"] == d["traffic"]["name"]
              and r["task"].get("jitter") is d["traffic"]["jitter"] and _a_rate_equal(r["task"], d["traffic"]))
        recs[tid] = r
    static, be, trans = {}, {}, {}
    for tid in plan["subsets"]["selection"]:
        t, res = tasks[tid], recs[tid]["result"]
        if t["kind"] == "static":
            static.setdefault(t["composition"], {}).setdefault(t["item"], []).append(res["secondary"]["harness_worst_vo_p95_us"])
            be.setdefault(t["composition"], {}).setdefault(t["item"], []).append(res["be"]["model_success_bytes"])
        else:
            rl = cs.read_gzip_json(output / recs[tid]["rl_series"]["path"])
            vals = [_a_phase_p95(rl, p["start_us"], p["end_us"], p["kpi_sta_ids"]) for p in rl["phases"]]
            check(f"selection phase p95 {tid}", all(_a_close(a, p["worst_vo_p95_us"]) for a, p in zip(vals, res["phases"])))
            trans.setdefault(t["scenario"], {}).setdefault(t["item"], []).append([p["worst_vo_p95_us"] for p in res["phases"]])
    sched = {}
    for v in d["variants"]:
        a = _a_select(d, static, be, trans, v)
        sel = summary["selection"][v]
        check(f"{v} composition best", a["best"] == sel["p2_by_composition"], [a["best"], sel["p2_by_composition"]])
        check(f"{v} static reference", all(_a_close(a["reference"][c], sel["static_reference_mean_us"][c]) for c in a["best"]))
        check(f"{v} P2 schedules", a["p2"] == sel["p2_schedule_by_scenario"], [a["p2"], sel["p2_schedule_by_scenario"]])
        check(f"{v} P1*", a["p1star"] == sel["p1star_by_scenario"], [a["p1star"], sel["p1star_by_scenario"]])
        if v == "beguard":
            check("guard excluded", a["excluded"] == {c: summary["guard"][c]["excluded"] for c in a["excluded"]})
        sched[v] = {sc: {"P1star": [a["p1star"][sc]] * 3, "P2": a["p2"][sc]} for sc in d["scenarios"]}
    # 고정(재사용 규칙)
    for tid, b in eplan["bindings"].items():
        t = tasks[tid]
        if t["policy"] in d["base_policies"]:
            check(f"binding {tid}", b["schedule"] is None and b["action"] == "run")
            continue
        s = sched[t["variant"]][t["scenario"]][t["policy"]]
        reuse = t["variant"] == "beguard" and s == sched["original"][t["scenario"]][t["policy"]]
        check(f"binding {tid}", b["schedule"] == s and b["action"] == ("reuse" if reuse else "run"))
        if reuse:
            src = tasks[b["source"]]
            check(f"binding source {tid}", (src["variant"], src["scenario"], src["policy"], src["seed"])
                  == ("original", t["scenario"], t["policy"], t["seed"]))
    # 평가 구간 p95 → 관문·BE 표시
    t_crit = 2.776
    for v in d["variants"]:
        vals, bebytes = {}, {}
        for t in plan["tasks"]:
            if t["stage"] != "evaluation" or t.get("variant") not in (None, v):
                continue
            r = recs[eplan["bindings"][t["task_id"]]["source"]]
            rl = cs.read_gzip_json(output / r["rl_series"]["path"])
            for k, p in enumerate(rl["phases"]):
                x = _a_phase_p95(rl, p["start_us"], p["end_us"], p["kpi_sta_ids"])
                check(f"eval phase p95 {r['task']['task_id']} {p['label']}", _a_close(x, r["result"]["phases"][k]["worst_vo_p95_us"]))
                vals.setdefault((t["policy"], t["scenario"], p["label"]), {})[t["seed"]] = x
                bebytes.setdefault((t["policy"], t["scenario"], p["label"]), {})[t["seed"]] = \
                    r["result"]["phases"][k]["be_success_bytes"]["total"]
        for sc in d["scenarios"]:
            block = summary["evaluation"][v][d["traffic"]["name"]][sc]
            for label, ph in block["phases"].items():
                p1 = [vals[("P1star", sc, label)][s] for s in d["evaluation_seeds"]]
                p2 = [vals[("P2", sc, label)][s] for s in d["evaluation_seeds"]]
                diff = [a - b for a, b in zip(p1, p2)]
                mu = sum(diff) / len(diff)
                sd = math.sqrt(sum((x - mu) ** 2 for x in diff) / (len(diff) - 1))
                low = mu - t_crit * sd / math.sqrt(len(diff))
                rel_pct = 100 * (sum(p1) / len(p1) - sum(p2) / len(p2)) / (sum(p2) / len(p2))
                met = rel_pct >= 10.0 and low > 0
                check(f"{v} {sc} {label} gate", met == ph["gate"]["gate_numeric_conditions_met"]
                      and _a_close(rel_pct, ph["gate"]["relative_regret_pct"]))
                p0 = [bebytes[("P0", sc, label)][s] for s in d["evaluation_seeds"]]
                for pol in ("P1star", "P2") + tuple(m.AGILE_POLICIES):
                    x = [bebytes[(pol, sc, label)][s] for s in d["evaluation_seeds"]]
                    pct = 100 * (sum(x) - sum(p0)) / sum(p0) if sum(p0) else None
                    got = ph["policies"][pol]["be_success_bytes_vs_p0"]
                    check(f"{v} {sc} {label} {pol} BE", _a_close(pct, got["relative_change_pct"])
                          and (pct is not None and pct <= -10.0) == got["flag_decrease_10pct"])
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, status=status, plan_sha=summary["plan_sha"], findings=findings,
                 checked=("selection inputs and both variants' choices (own code), bindings and reuse, selection and "
                          "evaluation phase p95 from rl_series fragments, decision-28 gate, BE vs P0 flags"),
                 checked_utc=cs.utc_now(), interpreter=cs.interpreter())
    cs.atomic_json(report or output / SUMMARY_DIR / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def plan_text(plan, workers=10) -> str:
    c = plan["counts"]
    e = estimate(c, workers)
    rate = traffic_rate_mbps(plan["traffic"])
    rated = f", {rate_label(rate)}" if rate != RATE_MBPS else ""
    lines = [f"계획 {EXPERIMENT}: 트래픽 {plan['traffic']['name']}(지터 {jitter_label(plan['traffic']['jitter'])}{rated}), "
             f"작업 {c['total']}개 "
             f"(관문 compat-16000 {c['gate']}, 정적 선택 {c['selection_static']}, 전환 선택 {c['selection_transition']}, "
             f"평가 후보 {c['evaluation_candidates']} — 판 무관 {c['evaluation_base']} + 판별 {c['evaluation_variant_min']}–"
             f"{c['evaluation_variant_max']} 실행), CPython 교차 확인 {c['crosscheck']}",
             f"  실행 수 {e['runs'][0]}–{e['runs'][1]}(평가 재사용에 따라), 예상(PyPy {workers} 워커): 관문 {e['gate_min'][0]}–"
             f"{e['gate_min'][1]}분, 선택 {e['selection_min'][0]}–{e['selection_min'][1]}분, 평가 {e['evaluation_min'][0]}–"
             f"{e['evaluation_min'][1]}분, CPython 교차 확인 {e['crosscheck_cpython_min'][0]}–{e['crosscheck_cpython_min'][1]}분(병렬)"]
    if plan["traffic"]["jitter"] is True:
        p = plan["traffic"]["params"]
        batches = math.ceil(c["selection_static"] / max(workers, 1))
        static_min = [round(batches * PYPY_S_PER_RUN_16000 * r / 60, 1) for r in TR_RATIO]
        lines.append(f"  결정 116 지터 켬: 절단 정규 표준편차 {p['jitter_std_us']} µs, 범위 ±{p['jitter_max_us']} µs, 격자 이동 "
                     f"{p['grid_shift_us']} µs — 3GPP 작업 전부 지터 켬, 관문 compat-16000(16000 B)은 그대로. 결정 116은 관문 → compat → "
                     f"정적 선택(selection-static {c['selection_static']}, 예상 {static_min[0]}–{static_min[1]}분 — 지터 끔의 3GPP 비 "
                     f"{TR_RATIO[0]}–{TR_RATIO[1]} 그대로, 지터 켬 실측 없음)만 돈다")
    if rate != RATE_MBPS:
        p = plan["traffic"]["params"]
        mean, std, low, high = tri.frame_size_params(rate)
        batches = math.ceil(c["selection_static"] / max(workers, 1))
        static_min = [round(batches * PYPY_S_PER_RUN_16000 * r / 60, 1) for r in TR_RATIO]
        gate_ratio_min = [round(batches * PYPY_S_PER_RUN_16000 * r / 60, 1) for r in GATE_RATIO]
        lines.append(f"  결정 118 (나) {rate_label(rate)}: TR 38.838 Table 5.5.2.1-1 선택 전송률(기본 {RATE_MBPS} Mbps) — "
                     f"rate_bps {p['rate_bps']}, 프레임 평균 {mean:,.2f} B(표준편차 {std:,.1f} B, 범위 [{low:,.2f}, {high:,.2f}] B), "
                     f"평균 프레임 = 1500 B 조각 약 {mean / tri.SPLIT_BYTES:.1f}개분·최대 {math.ceil(high / tri.SPLIT_BYTES)}개. 3GPP 작업 전부 "
                     f"rate_mbps = {rate}, 관문 compat-16000(16000 B)은 그대로. 결정 118 (나)는 관문 → compat → 정적 선택(selection-static "
                     f"{c['selection_static']})만 돈다 — 예상 {static_min[0]}–{static_min[1]}분은 {RATE_MBPS} Mbps 3GPP 비 {TR_RATIO[0]}–{TR_RATIO[1]} "
                     f"그대로이고, 16000 B 실행 비({GATE_RATIO[0]}–{round(GATE_RATIO[1], 2)})면 {gate_ratio_min[0]}–{gate_ratio_min[1]}분. "
                     f"{rate_label(rate)} 벽시계 비는 실측 없음(프레임이 {rate // RATE_MBPS}배 크다 — 위 예상 전부 근사)")
    for t in plan["tasks"]:
        if t["group"] == "gate":
            r = t["reference"]
            lines.append(f"  관문 {t['task_id']} {t['kind']} {t.get('composition') or t.get('scenario')} {t['name']} "
                         f"seed {t['seed']} ← {'(dry-run: 기준 없음)' if r is None else r['path']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 71·102 2단계 — 3GPP TR 38.838 Model 1 S3 상한 러너")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--k15", type=Path, help="K15 S3 상한 결과 폴더(s3_menu_v2_off_…, 읽기만)")
    p.add_argument("--k14", type=Path, help="K14 S3 상한 결과 폴더(s3_menu_v2_…, 읽기만)")
    p.add_argument("--dry-run", action="store_true", help="쓰지 않고 수·예상 시간만(--k15·--k14 없으면 관문 기준 없이)")
    p.add_argument("--jitter", action="store_true",
                   help="결정 116: 3GPP 작업을 지터 켬(TR 38.838 Table 5.1.1.2-1 선택 값)으로 — 기본 끔(결정 102)")
    p.add_argument("--rate-mbps", type=int, choices=RATES_MBPS, default=RATE_MBPS,
                   help="결정 118 (나): 3GPP 작업의 전송률 R(Mbps, TR 38.838 Table 5.5.2.1-1 — 10 기본·20 선택) — 기본 10(결정 102)")
    p.add_argument("--workers", type=int, default=10)
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group(required=True)
    picked.add_argument("--task-ids")
    picked.add_argument("--subset", help="gate, selection, selection-static, selection-transition, evaluation, cpython-crosscheck")
    r.add_argument("--compat", type=Path)
    r.add_argument("--eval-plan", type=Path)
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--max-failures", type=int, default=5)
    c = sub.add_parser("compat", help="관문 compat-16000(CPython)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    c.add_argument("--report", type=Path)
    f = sub.add_parser("freeze", help="선택 기록 → 두 판 → 평가 계획 고정(CPython)")
    f.add_argument("--plan", required=True, type=Path)
    f.add_argument("--output", required=True, type=Path)
    f.add_argument("--compat", type=Path)
    f.add_argument("--eval-plan", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path)
    x.add_argument("--b", required=True, type=Path)
    x.add_argument("--report", required=True, type=Path)
    x.add_argument("--eval-plan", type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--crosscheck", required=True, type=Path)
        s.add_argument("--compat", type=Path)
        s.add_argument("--eval-plan", type=Path)
        if name == "summarize":
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, k15_dir=args.k15, k14_dir=args.k14, dry_run=args.dry_run, jitter=args.jitter,
                            rate_mbps=args.rate_mbps)
        print(plan_text(value, args.workers))
        if not args.dry_run:
            print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run(args.plan, args.output, workers=args.workers, stop_file=args.stop_file, task_ids=args.task_ids,
                             subset=args.subset, retry_failed=args.retry_failed, max_failures=args.max_failures,
                             compat_path=args.compat, eval_plan_path=args.eval_plan), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "freeze":
        value = freeze(args.plan, args.output, compat_path=args.compat, eval_plan_path=args.eval_plan)
        print(json.dumps(dict(eval_plan_sha=eval_plan_sha(value), counts=value["counts"],
                              schedules=schedules_by_variant(value["selection"])), ensure_ascii=False))
        return 0
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report, args.eval_plan)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                          eval_plan_path=args.eval_plan, summary_dir=args.summary_dir)
        print(json.dumps(dict(schedules=value["schedules"]), ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                        eval_plan_path=args.eval_plan, summary_path=args.summary, report=args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
