"""결정 53·55·60·66 — 메뉴 v2(× 일반 EDCA BE AIFSN)의 S3 조건 전환 상한(P1*·P2) 측정 러너.

무엇을 하나
-----------
S3a(VO 4 → 12 → 4, BE 12 고정)·S3b(VO 12 고정, BE 12 → 0 → 12)에서 학습 없는 적응 상한을 두 VO 발생량으로 잰다.
RL 정책(결정 52·56)을 비교할 기준이고, 결정 53의 "160 B에 이득이 있나" 점검이다.

- **크기**: 16000 B 펼쳐 넣기(결정 32 — 11조각을 909 µs 간격, BE TXOP U[1500, 5000] µs, 18 s, 6 s 구간)와
  160 B 원래 도착(결정 22 1단계).
- **항목 집합**(계획에 고정, `plan --item-set`): 기본 `menu_v3_be` = 메뉴 v3 6항목 × 일반 EDCA BE AIFSN {3, 5}
  = 12항목(결정 135 ① — 표준 타이밍 재선별, M1 = M8 + CWds 2, M2·M5 빈자리). `menu_v3` = 6항목. 13 µs 결과 재현은
  `menu_v2_be` = 메뉴 v2 7항목 × BE AIFSN {3, 5} = 14항목(결정 60, 옛 기본)·`menu_v2` = 7항목 — 옛 계획은 그대로 읽힌다(설계의
  메뉴 키가 `menu_v2`, 새 집합은 `menu_v3`). BE AIFSN 5 항목의 표기는 메뉴 표기 + `_be5`. 아래의 "14항목"은 BE 판 집합(지금
  기본은 12항목)을 뜻한다.
  - BE AIFSN 3 항목: 1 s 첫 결정에 `ParamAction(pedca=...)` 하나 — 선별·결정 32·1단계와 같은 행동.
  - BE AIFSN 5 항목: 1 s 첫 결정에 범위 지정 행동 하나 — BSS 0: `ParamAction(pedca=..., edca={"aifsn": {"BE": 5}})`,
    AP(STA 범위, id 0): `ParamAction(edca={"aifsn": {"BE": 5}})`. AP는 자기 `ap_edca`를 써서 BSS EDCA 행동이 닿지
    않는다(GUIDE §5d 우선순위 — `cwds_followup.py`와 같은 방식). 값 5 = AGILE 논문 Table 2(`AgileMode`, 결정 60).
  - P2 일정에 BE AIFSN 5 항목이 하나라도 있으면 세 적용 모두 BE AIFSN(3 또는 5)을 BSS·AP에 명시한 범위 지정
    행동으로 낸다(구간이 바뀔 때 3으로 되돌리기 위해). 없으면 하네스 `ScheduledParamsPolicy` 그대로.
- **선택 단계**(결정 22·27b·28·31·32, seed 1–3):
  - 정적 기준: 항목 × 조성 3(vo4_be12·vo12_be12·vo12_be0) × 크기 2 × seed 3. 18 s 정적 실행의 최악 VO STA p95
    (성공 시각 [1, 18) s) — 결정 32 `s3_spread.completion_static_p95`·1단계 정적 p95와 같은 양. 실행은 CWds 선별의
    `cwds_screen.measure` 코드 그대로(모든 항목에서 정책·확인·표준 판정 함수 셋만 이 러너의 것으로 바꿔 묶는다 — BE AIFSN 3
    항목의 행동은 선별과 같은 `ParamAction(pedca)`, 정책 스펙은 표준 강제 켬(메뉴 v2는 모두 표준이라 궤적은 같다), 확인은
    STA·AP EDCA AIFSN까지).
  - 전환 선택: 항목 × S3a·S3b × 크기 2 × seed 3, 항목 하나를 끝까지 고정.
  - 조성 최선 = 조성마다 정적 기준 seed 평균 최선 항목(`p2_by_composition`, 정적 기준 = 그 평균). P1* = 전환 선택 실행에서
    seed마다 max_구간(구간 p95 / 그 조성 정적 기준 − 1)을 구해 seed 평균한 점수가 가장 낮은 고정 항목. 동률은 항목 순서
    (BE AIFSN 3 항목이 먼저). 여기까지는 1단계 `s3_stage1.select`·결정 32 `s3_spread.static_estimates`+`choose_p1star`와
    같은 규칙이다(시험이 같은 입력으로 고정).
  - P2 일정(결정 66, 시나리오의 구간마다): P-EDCA 조합 = 그 구간 조성의 조성 최선 항목의 조합(지금과 같다). BE AIFSN은 그
    조합의 BE AIFSN 3·5 항목(BE 짝)의 정적 seed 평균이 정확히 같으면(선택의 동률 기준과 같은 `==`) **앞 구간 P2 항목의 BE
    AIFSN을 이어받고**, 첫 구간이거나 동률이 아니면 조성 최선 그대로다. BE 없는 조성(S3b 가운데 vo12_be0)에서는 X와 X+BE5의
    정적 궤적이 비트 단위로 같아, 항목 순서 동률 규칙이면 측정 근거 없이 P2가 BE AIFSN 5 → 3 → 5로 바뀌기 때문이다. 정적 기준
    (P1* 점수의 분모)은 동률이라 그대로이고 P1*에는 영향이 없다. 7항목 집합에는 BE 짝이 없어 일정이 기존 파이프라인의
    `[p2_by_composition[c] …]`와 같고, 14항목 집합에서는 이 규칙이 일부러 기존 동률 순서와 갈라진다(`p2_schedule_by_scenario`,
    이어받은 구간은 `p2_be_inherited_by_scenario`).
- **평가 단계**(결정 55, seed 19–23): P0(기본값 = M4, `DefaultPolicy`)·P1*·P2·AGILE HIGH·AGILE LOW × S3a·S3b × 크기 2.
  정책이 겹쳐도(예: P1* = M4 = P0, P2 = P1*) 따로 돌리고 같음(일정·지문)을 보고한다. AGILE은 `cwds_screen.py`와 같은
  설정 단계 `BssConfig(agile_mode=...)` + 행동 없음(비교 기준선만).
- **관문**(결정 28): 구간마다 상대 손해 100 × (평균 P1* − 평균 P2) / 평균 P2 ≥ 10 이고 같은 seed 짝 차이 P1* − P2의
  CI95 하한 > 0이면 수치 조건 충족. t = 2.776(`s3_stage1.ci`, 결정 28을 계산한 기존 파이프라인 그대로), 절대 ms 문턱
  없음, 다중 비교 보정 없음. 크기별로 따로 보고하고, 결정 29의 보고 이름(통과·약한 통과·주판정 불통과, 큰 크기 통과·
  불통과)을 160 B 주판정 + 16000 B 보조로 붙인다(1600 B는 이 계획에서 재지 않음).
- **비용**(결정 44·47): 정책별·구간별 BE 성공 모델 바이트(STA·AP)와 BE TXOP **시도** 수. P0 대비 BE 성공 바이트가
  10 % 이상 줄면 표시한다. 기전: DS-CTS 수신 이벤트(결정 35, `cwds_screen.ds_cts_events`).

검증 층(결정 42 방식)
--------------------
- 계획이 소스 SHA·커밋·설계(`design()`)·작업 목록을 고정한다. 소스가 바뀌면 `run`이 배정을 멈춘다.
- 시작 관문 `gate`(계획 순서 맨 앞, 전부 선택 단계 작업): 정적 vo4_be12 M4·M6, 정적 vo12_be0 M4, 전환 S3a M4·M6
  (seed 1, 두 크기) → 결정 32 기록(정적 기준·선택 기록)·1단계 기록과 정확히 대조. 14항목 집합이면 정적 vo12_be0 M4+BE5도
  넣어 M4와 궤적이 같아야 한다(BE 없는 조성에서 범위 지정 행동 자체는 궤적을 바꾸지 않음). **`run`은 관문 `compat` PASS
  보고 없이 관문 밖 작업을 배정하지 않는다.**
- 평가 작업은 `freeze`(CPython, 선택 기록 전부 + compat PASS)로 고정한 `eval_plan.json`이 있어야 배정한다. 평가 기록에는
  그 SHA와 적용한 일정이 들어간다.
- CPython 교차 확인 3(`cpython-crosscheck`) → `crosscheck`가 두 폴더에 다 있고 같아야 PASS.
- `summarize`·`audit`·`compat`·`freeze`·`crosscheck`는 CPython에서만 돈다. `audit`는 시뮬레이터·summarize 계산을 쓰지 않고
  기록 JSON과 RL 부가 파일(VO 조각 원기록)에서 구간 p95부터 다시 계산한다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`(역시 표준 라이브러리만)만 import한다. 시뮬레이터와 기존 측정
부품(`s3_spread_measure`·`burst_spread_measure`·`s3_stage1`)은 함수 안에서 부른다. 기존 파일은 읽고 부르기만 한다.
"""
from __future__ import annotations

import argparse
import csv
import functools
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import socket
from statistics import mean
import subprocess
import sys
import time
import traceback
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만, 파일은 바꾸지 않는다)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

#: 완료 기록 형식(선별 러너와 같은 값).
FORMAT = cs.FORMAT
EXPERIMENT = "s3_menu_v2"
EVAL_EXPERIMENT = "s3_menu_v2_eval"
#: 이 러너가 구현하는 저자 결정. 53 = 메뉴 v2의 S3 상한(16000 B 펼쳐 넣기·160 B), 55 = 평가 seed 19–23,
#: 60 = 행동 = 메뉴 v2 × BE AIFSN {3, 5}(K = 14), 66 = P2의 BE 짝 정확한 동률 → 앞 구간 BE AIFSN 이어받기.
#: 맥락: 22·27·27b·28·29·31·32(관문·선택 규칙), 35(DS-CTS 수신 이벤트),
#: 42(PyPy·CPython 검증), 44·47(BE 성공 바이트·10 % 표시), 45·46(메뉴 v2).
DECISIONS = ["53", "55", "60", "66"]
CONTEXT_DECISIONS = ["22", "27", "27b", "28", "29", "31", "32", "35", "42", "44", "45", "46", "47"]

# ----------------------------------------------------------------------
# 항목 — 한 곳에서 정의한다
# ----------------------------------------------------------------------
M1 = cs.variant_label(cs.M4, "ds2")   # a2_cw7-7_ds2_p1_q2 — 메뉴 v2 M1(결정 45·46)
M2 = cs.variant_label(cs.M6, "ds2")   # a2_cw3-7_ds2_p4_q1 — 메뉴 v2 M2
M8 = cs.BUNDLE                         # a2_cw7-7_ds0_p4_q1 — 재시도 묶음
#: 메뉴 v2(RESULTS-cwds-screen-2026-11-05 §2, K = 7, M5 빈자리). 순서 = 동률 순서. 13 µs 결과 재현용.
MENU_V2 = {"M1": M1, "M2": M2, "M3": cs.M3, "M4": cs.M4, "M6": cs.M6, "M7": cs.M7, "M8": M8}
#: 메뉴 v3의 M1 = 재시도 묶음(M8) + CWds 2 — 표준 타이밍 재선별(재실행 4-4, 결정 45·46·129)의 유일한 편입 항목.
M1_V3 = cs.variant_label(cs.BUNDLE, "ds2")   # a2_cw7-7_ds2_p4_q1
#: 메뉴 v3(K = 6, M2·M5 빈자리 — 결정 135 ①, `pedca_sim.agent.menu.MENU_V3`와 같음을 시험이 고정). 순서 = 동률 순서.
MENU_V3 = {"M1": M1_V3, "M3": cs.M3, "M4": cs.M4, "M6": cs.M6, "M7": cs.M7, "M8": M8}
#: 항목 표기 → 사람이 읽는 이름. 두 메뉴의 M1은 다른 조합이라 표기가 겹치지 않는다(메뉴 v2 이름이 먼저 — 옛 계획의 이름 그대로).
_MENU_NAMES = {**{v: k for k, v in MENU_V3.items()}, **{v: k for k, v in MENU_V2.items()}}
#: 1144r1 설정의 일반 EDCA AIFSN(STA·AP 모두, AGILE OFF 표 = `cwds_followup.EDCA_OFF_AIFSN`). 실행마다 설정 요약으로 확인.
DEFAULT_EDCA_AIFSN = {"VO": 2, "BE": 3}
#: 결정 60: BE AIFSN 손잡이의 값 5 = AGILE 논문 Table 2(`AgileMode` HIGH·LOW의 BE AIFSN).
BE_AIFSN_HANDLE = 5
BE5_SUFFIX = "_be5"
ITEM_SETS = {
    "menu_v2": tuple(MENU_V2.values()),
    "menu_v2_be": tuple(MENU_V2.values()) + tuple(v + BE5_SUFFIX for v in MENU_V2.values()),
    "menu_v3": tuple(MENU_V3.values()),
    "menu_v3_be": tuple(MENU_V3.values()) + tuple(v + BE5_SUFFIX for v in MENU_V3.values()),
}
#: 항목 집합 → 그 메뉴(이름 → P-EDCA 조합). 설계에 `menu_v2` 또는 `menu_v3` 키로 실린다.
MENU_OF_ITEM_SET = {"menu_v2": MENU_V2, "menu_v2_be": MENU_V2, "menu_v3": MENU_V3, "menu_v3_be": MENU_V3}
#: 결정 60(2026-11-05): BE AIFSN {3, 5}를 붙인 집합. 결정 135 ①(2026-11-23): 기본 = 메뉴 v3 × BE AIFSN = 12항목(표준 타이밍 재선별).
#: 13 µs 결과(14항목)의 재현은 `plan --item-set menu_v2_be` — 옛 계획(`menu_v2_be`)은 그대로 읽힌다.
DEFAULT_ITEM_SET = "menu_v3_be"
#: CPython 교차 확인의 고정 항목(BE 판이면 BE AIFSN 5 범위 지정 행동) — 메뉴에서 CWds 2를 쓰는 마지막 편입 항목.
CROSSCHECK_FIXED_ITEM = {"menu_v2": M1, "menu_v2_be": M2 + BE5_SUFFIX,
                         "menu_v3": M1_V3, "menu_v3_be": M1_V3 + BE5_SUFFIX}
#: 단일 BSS의 AP 노드 id. 실행마다 `captured["ap_ids"] == [AP_ID]`를 확인한다.
AP_ID = 0
P0_ITEM = cs.M4
#: D2.0 Table 37-1 AC_VO 행 = M4 = 기본 P-EDCA(`parse_combo_label(M4)`와 같음을 시험이 고정한다).
M4_PEDCA = dict(aifsn=2, cwmin=7, cwmax=7, cwds=0, psrc_threshold=1, qsrc_threshold=2)
PEDCA_KEYS = ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold")

# ----------------------------------------------------------------------
# 실험 축
# ----------------------------------------------------------------------
PAYLOADS = (16000, 160)
ARRIVAL = {16000: "spread", 160: "native"}
BE_MODE = {16000: "random", 160: None}
COMPOSITIONS = cs.COMPOSITIONS
SCENARIOS = ("S3a", "S3b")
#: `s3_stage1.PHASE_COMPOSITIONS`와 같다(시험).
PHASE_COMPOSITIONS = {"S3a": ("vo4_be12", "vo12_be12", "vo4_be12"),
                      "S3b": ("vo12_be12", "vo12_be0", "vo12_be12")}
SELECTION_SEEDS = (1, 2, 3)
#: 결정 55: 새 평가 seed 19–23(14–18은 결정 32 평가에 썼다).
EVAL_SEEDS = (19, 20, 21, 22, 23)
EVAL_POLICIES = ("P0", "P1star", "P2", "AGILE-HIGH", "AGILE-LOW")
AGILE_POLICIES = ("AGILE-HIGH", "AGILE-LOW")
EPISODE_US = 18_000_000
WARMUP_US = 1_000_000
WINDOW_US = 1_000_000
#: 결정 28: 상대 10 %(문턱의 근거는 결정 28), CI95 하한 > 0, t = 2.776(n = 5, `s3_stage1.ci`).
GATE_THRESHOLD_PCT = 10.0
T95_GATE = 2.776
#: 결정 47: BE 성공 바이트 P0 대비 10 % 이상 감소 표시(판정 2 K1 (iii)과 같은 10 %, 지표는 결정 44).
BE_FLAG_PCT = -10.0
#: 결정 29 보고 이름(GLOSSARY §9).
CATEGORY_PASS = "통과"
CATEGORY_WEAK = "약한 통과"
CATEGORY_LARGE_ONLY = "주판정 불통과, 큰 크기 통과"
CATEGORY_FAIL = "불통과"
TIMING_KPI_KEYS = cs.TIMING_KPI_KEYS
HEX64 = cs.HEX64
SUMMARY_DIR = "summary"
#: 보고서의 크기 순서 — 주판정 160 B 먼저(결정 28·29).
REPORT_PAYLOADS = ("160", "16000")

SOURCE_FILES = ("experiments/s3_menu_v2.py", "experiments/cwds_screen.py", "experiments/burst_spread_inputs.py",
                "experiments/burst_spread_measure.py", "experiments/burst_spread.py",
                "experiments/s3_spread_measure.py", "experiments/s3_stage1.py")


def item_parts(label: str) -> tuple[str, int]:
    """항목 표기 → (P-EDCA 조합 표기, 일반 EDCA BE AIFSN)."""
    if not isinstance(label, str) or not label:
        raise ValueError(f"항목 표기가 아니다: {label!r}")
    if label.endswith(BE5_SUFFIX):
        return label[:-len(BE5_SUFFIX)], BE_AIFSN_HANDLE
    return label, DEFAULT_EDCA_AIFSN["BE"]


def item_label(pedca_label: str, be: int) -> str:
    """(P-EDCA 조합 표기, 일반 EDCA BE AIFSN) → 항목 표기(`item_parts`의 역)."""
    if be == DEFAULT_EDCA_AIFSN["BE"]:
        return pedca_label
    if be == BE_AIFSN_HANDLE:
        return pedca_label + BE5_SUFFIX
    raise ValueError(f"이 러너에 없는 BE AIFSN {be!r}")


def is_be5(label: str) -> bool:
    return item_parts(label)[1] == BE_AIFSN_HANDLE


def item_name(label: str) -> str:
    """사람이 읽는 이름(예: `M2+BE5`)."""
    pedca_label, be = item_parts(label)
    name = _MENU_NAMES.get(pedca_label)
    if name is not None:
        return name if be == DEFAULT_EDCA_AIFSN["BE"] else f"{name}+BE{be}"
    return label


def policy_name(task) -> str:
    """하네스 정책 이름(`[A-Za-z0-9._-]`) — 사람이 읽는 이름의 `+`를 `-`로."""
    return task["name"].replace("+", "-")


def standard_item(label: str) -> bool:
    """§9.4.2.360.3·§9.4.2.27 인코딩 안인가. 메뉴 v2 항목은 모두 표준, BE AIFSN 5도 EDCA 인코딩 안."""
    if label in AGILE_POLICIES:
        return cs.is_standard_item(label)
    return cs.is_standard_item(item_parts(label)[0])


def phase_labels(scenario: str) -> tuple[str, ...]:
    """`s3_stage1.phase_labels`와 같은 구간 이름."""
    return tuple(f"p{i}-vo{COMPOSITIONS[c][0]}-be{COMPOSITIONS[c][1]}"
                 for i, c in enumerate(PHASE_COMPOSITIONS[scenario], 1))


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이 만든다
# ======================================================================
def _static_task(payload, composition, item, seed) -> dict:
    cond = dict(size=payload, composition=composition, arrival=ARRIVAL[payload])
    # cs.measure가 읽는 키(선별 작업과 같은 모양) + 이 러너의 키.
    return dict(stage="selection", kind="static", group="static", payload=payload, size=payload,
                composition=composition, arrival=ARRIVAL[payload], be_mode=BE_MODE[payload],
                condition=cs.condition_key(cond), item=item, name=item_name(item), mode="param", seed=seed,
                episode_us=EPISODE_US, warmup_us=WARMUP_US)


def _transition_task(stage, payload, scenario, seed, *, item=None, policy=None) -> dict:
    if stage == "selection":
        policy, name = "fixed", item_name(item)
    else:
        name = policy
    return dict(stage=stage, kind="transition", group=f"{stage}_transition", payload=payload, size=payload,
                arrival=ARRIVAL[payload], be_mode=BE_MODE[payload], scenario=scenario, policy=policy, item=item,
                name=name, seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US, window_us=WINDOW_US)


def gate_specs(item_set: str) -> list[dict]:
    """관문 작업(전부 선택 단계 작업). 기존 기록과 대조할 수 있는 BE AIFSN 3 항목 + BE 동일성 점검(14항목)."""
    specs = []
    for payload in PAYLOADS:
        for item in (cs.M4, cs.M6):
            specs.append(dict(kind="static", payload=payload, composition="vo4_be12", item=item, seed=1))
        specs.append(dict(kind="static", payload=payload, composition="vo12_be0", item=cs.M4, seed=1))
        if cs.M4 + BE5_SUFFIX in ITEM_SETS[item_set]:
            specs.append(dict(kind="static", payload=payload, composition="vo12_be0", item=cs.M4 + BE5_SUFFIX, seed=1))
        for item in (cs.M4, cs.M6):
            specs.append(dict(kind="transition", payload=payload, scenario="S3a", item=item, seed=1))
    return specs


def _spec_key(t) -> tuple:
    if t["kind"] == "static":
        return ("static", t["payload"], t["composition"], t["item"], t["seed"])
    return ("transition", t["stage"], t["payload"], t["scenario"], t.get("item"), t["policy"], t["seed"])


def enumerate_tasks(item_set: str = DEFAULT_ITEM_SET) -> list[dict]:
    """관문 → 나머지 정적 기준 → 나머지 전환 선택 → 평가. 순서가 곧 배정 순서다."""
    items = ITEM_SETS[item_set]
    static = [_static_task(p, c, i, s) for p in PAYLOADS for c in COMPOSITIONS for i in items for s in SELECTION_SEEDS]
    selection = [_transition_task("selection", p, sc, s, item=i)
                 for p in PAYLOADS for sc in SCENARIOS for i in items for s in SELECTION_SEEDS]
    evaluation = [_transition_task("evaluation", p, sc, s, policy=pol)
                  for p in PAYLOADS for sc in SCENARIOS for pol in EVAL_POLICIES for s in EVAL_SEEDS]
    gate_keys = []
    for spec in gate_specs(item_set):
        if spec["kind"] == "static":
            gate_keys.append(("static", spec["payload"], spec["composition"], spec["item"], spec["seed"]))
        else:
            gate_keys.append(("transition", "selection", spec["payload"], spec["scenario"], spec["item"], "fixed",
                              spec["seed"]))
    pool = {_spec_key(t): t for t in static + selection}
    if not set(gate_keys) <= set(pool):
        raise ValueError("관문 작업이 선택 단계 작업 목록에 없다")
    gate = [pool[k] for k in gate_keys]
    rest = [t for t in static + selection if _spec_key(t) not in set(gate_keys)]
    tasks = gate + rest + evaluation
    keys = [_spec_key(t) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("작업 목록에 같은 작업이 둘 있다")
    for index, task in enumerate(tasks):
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def crosscheck_specs(item_set: str) -> list[dict]:
    """CPython 교차 확인 3개(결정 42 방식) — 전환 측정 함수의 새 경로를 하나씩: 고정 항목(14항목이면 BE AIFSN 5
    범위 지정 행동), 160 B P2 일정, 16000 B AGILE LOW."""
    first = CROSSCHECK_FIXED_ITEM[item_set]
    return [dict(stage="selection", payload=16000, scenario="S3a", item=first, policy="fixed", seed=2),
            dict(stage="evaluation", payload=160, scenario="S3b", item=None, policy="P2", seed=21),
            dict(stage="evaluation", payload=16000, scenario="S3a", item=None, policy="AGILE-LOW", seed=23)]


def subsets(tasks, item_set: str) -> dict:
    """이름 붙은 묶음. `gate` = 관문(계획 순서 맨 앞), `selection` = 정적 기준 + 전환 선택(관문 포함),
    `evaluation` = 평가 100, `cpython-crosscheck` = 교차 확인 3. 인자 없는 `run`은 없다(묶음을 명시한다)."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    cross = []
    for spec in crosscheck_specs(item_set):
        match = ids(lambda t: t["kind"] == "transition" and all(t.get(k) == v for k, v in spec.items()))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    n_gate = len(gate_specs(item_set))
    return {"gate": ids(lambda t: int(t["task_id"][5:]) < n_gate),
            "selection": ids(lambda t: t["stage"] == "selection"),
            "selection-static": ids(lambda t: t["kind"] == "static"),
            "selection-transition": ids(lambda t: t["stage"] == "selection" and t["kind"] == "transition"),
            "evaluation": ids(lambda t: t["stage"] == "evaluation"),
            "cpython-crosscheck": cross}


def _menu_design(item_set: str) -> dict:
    """설계의 메뉴 키 — 메뉴 v2 집합은 옛 계획과 같은 `menu_v2`, 메뉴 v3 집합은 `menu_v3`(+ 출처, 결정 135 ①)."""
    if MENU_OF_ITEM_SET[item_set] is MENU_V2:
        return dict(menu_v2=dict(MENU_V2))
    return dict(menu_v3=dict(MENU_V3),
                menu_source=("standard-timing CWds re-screen (rerun step 4-4, decisions 45/46 rule with standard-only "
                             "candidates per decision 129; adopted by decision 135 (1)): M1 = M8 + CWds 2, M2 and M5 empty"))


def design(item_set: str = DEFAULT_ITEM_SET) -> dict:
    """계획에 고정하는 정의·규칙(결과 전 등록). summarize·audit가 이 값과 모듈 상수를 대조한다."""
    if item_set not in ITEM_SETS:
        raise ValueError(f"알 수 없는 항목 집합 {item_set!r} (있는 것: {sorted(ITEM_SETS)})")
    items = list(ITEM_SETS[item_set])
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS),
        item_set=item_set, items=items, item_names={i: item_name(i) for i in items},
        **_menu_design(item_set), default_edca_aifsn=dict(DEFAULT_EDCA_AIFSN), be_aifsn_handle=BE_AIFSN_HANDLE,
        be5_label_suffix=BE5_SUFFIX,
        item_application=("BE AIFSN 3 item: one ParamAction(pedca=<item>) at the first decision (= warm-up end), as "
                          "the screen, decision 32 and stage 1; BE AIFSN 5 item: one scoped action at the first "
                          "decision: bss {0: ParamAction(pedca=<item>, edca={'aifsn': {'BE': 5}})}, sta {AP: "
                          "ParamAction(edca={'aifsn': {'BE': 5}})}; P2 schedules containing a BE AIFSN 5 item issue "
                          "all three applications as scoped actions with the explicit BE AIFSN (3 or 5) for BSS and AP"),
        effective_check=("every decided window: BSS P-EDCA six fields, BSS EDCA AIFSN VO/BE, AP EDCA AIFSN VO/BE, no "
                         "non-AP STA with its own view; warm-up (config summary) = EDCA VO 2/BE 3 (STA and AP), P-EDCA "
                         "AIFSN 2, legacy DS-CTS flag off; final: every node EDCA AIFSN, every VO STA P-EDCA and "
                         "membership; AGILE runs: cwds_screen._check_params AGILE branch"),
        payloads=list(PAYLOADS), arrival={str(k): v for k, v in ARRIVAL.items()},
        be_txop_random_us=[1500, 5000], spread_us=909,
        compositions={k: list(v) for k, v in COMPOSITIONS.items()},
        scenarios=list(SCENARIOS), phase_compositions={k: list(v) for k, v in PHASE_COMPOSITIONS.items()},
        episode_us=EPISODE_US, warmup_us=WARMUP_US, window_us=WINDOW_US, rl_bin_us=cs.BIN_US,
        selection_seeds=list(SELECTION_SEEDS), evaluation_seeds=list(EVAL_SEEDS),
        evaluation_policies=list(EVAL_POLICIES),
        p0="DefaultPolicy (no action; scenario default = M4 P-EDCA, EDCA BE AIFSN 3), as stage 1",
        agile=("explicit config-time BssConfig(agile_mode=HIGH|LOW) via cwds_screen._screen_build, DefaultPolicy, "
               "enforce_standard_actions=False; comparison baseline only"),
        static_metric=("worst VO STA p95 by success time over [warm-up, episode) = harness phase worst_vo_p95_us of "
                       "the static run (16000 B: = s3_spread.completion_static_p95; 160 B: = stage-1 static p95); "
                       "run with cwds_screen.measure code"),
        composition_best=("per (payload, composition) minimum over items of the seed 1-3 mean static metric; ties -> "
                          "item order (p2_by_composition; its mean is the static reference)"),
        p2_selector=("per (payload, scenario, phase): P-EDCA combo = that of the phase composition's composition_best "
                     "(unchanged); BE AIFSN (decision 66): if the combo's BE AIFSN 3 and 5 items are both in the item "
                     "set and their seed 1-3 mean static metrics are exactly equal (==, the selection tie criterion) "
                     "and the phase is not the first, keep the BE AIFSN of the previous phase's P2 item (marked "
                     "p2_be_inherited_by_scenario); otherwise the composition_best item. The 7-item set has no BE "
                     "pairs, so its schedule equals the legacy [composition_best per phase]; the 14-item set departs "
                     "from the legacy tie order on purpose. P1* and the static reference are unaffected"),
        p1star_selector=("per (payload, scenario) minimum over items of mean over seeds 1-3 of max over phases of "
                         "(fixed-item phase p95 / selected static composition mean - 1); ties -> item order"),
        phase_metric="worst VO STA p95 of fragments/packets assigned to a phase by success time, active VO population",
        gate=dict(threshold_pct=GATE_THRESHOLD_PCT, ci95_lower_gt_us=0, absolute_ms_threshold=None, t=T95_GATE,
                  rule="100*(mean(P1*)-mean(P2))/mean(P2) >= 10 AND paired CI95(P1*-P2) lower > 0, per phase; "
                       "no multiplicity correction; payloads reported separately"),
        decision29=dict(primary_payload=160, large_payloads=[16000],
                        pass_=f"{CATEGORY_PASS}: a 160 B phase with BE participants (scenario setting) meets the gate",
                        weak=f"{CATEGORY_WEAK}: the only 160 B phase meeting it is S3b [6,12) s (VO 12, BE 0)",
                        large_only=f"{CATEGORY_LARGE_ONLY}: no 160 B phase, at least one 16000 B phase",
                        fail=f"{CATEGORY_FAIL}: no phase in either payload (not equivalence)",
                        note="1600 B is not measured with menu v2"),
        be_metric="BE success model bytes (STA+AP) of BE DATA started in the phase and acknowledged (decision 44)",
        be_attempts_metric="harness phase be_txops = BE TXOP attempts started with RTS (reported, labelled attempts)",
        be_flag=dict(reference="P0", threshold_pct=BE_FLAG_PCT,
                     rule="100*(mean(policy)-mean(P0))/mean(P0) <= -10 flagged, every phase and [warm-up, end)"),
        ds_cts_event="decision 35 (cwds_screen.ds_cts_events) per phase",
        identity=("policies sharing an effective schedule are still run as separate tasks; summary reports the "
                  "schedule identity and per-seed fingerprint equality"),
        be_free_identity=("static vo12_be0 (no BE traffic): item X and X_be5 must have equal fingerprints "
                          "(reported; the M4 pair is a gate task)"),
        gate_tasks=gate_specs(item_set), crosscheck=crosscheck_specs(item_set),
        compat=("16000 B static: secondary.harness_worst_vo_p95_us == decision-32 static reference completion_p95_us "
                "and primary (E/F cohort) == epoch_p95_us; 160 B static: cwds_screen.compat_one against the stage-1 "
                "record; transitions: fingerprint, phase_kpi, kpi (timing keys removed), applied actions, window "
                "sample digest, two-window transition p95 (+ 16000 B: input/epoch SHA, event summaries, group "
                "diagnostics, final P-EDCA) exact, sum-derived floats rel 1e-12; BE identity: M4_be5 vs M4 "
                "trajectory fields exact"),
    )


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + 측정 함수가 부르는 기존 실험 파일."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def plan_value(git_commit: str, sources: dict, item_set: str = DEFAULT_ITEM_SET) -> dict:
    tasks = enumerate_tasks(item_set)
    groups = {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    subs = subsets(tasks, item_set)
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), by_group=groups, **{k: len(v) for k, v in subs.items()}),
                subsets=subs, design=design(item_set), tasks=tasks)


def create_plan(path, item_set: str = DEFAULT_ITEM_SET) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    design(item_set)
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        shown = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO, capture_output=True)
        if shown.returncode != 0 or cs.sha(shown.stdout) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, item_set)
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("s3_menu_v2 계획이 아니다")
    item_set = (plan.get("design") or {}).get("item_set")
    if item_set not in ITEM_SETS:
        raise ValueError(f"계획의 항목 집합을 모른다: {item_set!r}")
    tasks = enumerate_tasks(item_set)
    if (plan.get("tasks") != tasks or plan.get("design") != design(item_set)
            or plan.get("subsets") != subsets(tasks, item_set)):
        raise ValueError("계획의 작업 목록·묶음·설계가 이 러너의 고정 설계와 다르다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40:
        raise ValueError("계획에 git commit 누락")
    if not plan.get("source_sha"):
        raise ValueError("계획에 source SHA 누락")
    return plan


def plan_items(plan) -> list[str]:
    return list(plan["design"]["items"])


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


# ======================================================================
# 행동·정책 (시뮬레이터 import는 함수 안에서만)
# ======================================================================
def item_action(label: str, *, explicit_be: bool = False):
    """항목의 행동. BE AIFSN 3 항목은 `ParamAction(pedca)`(기존 파이프라인과 같은 행동), BE AIFSN 5 항목 또는
    `explicit_be`는 BSS·AP에 BE AIFSN을 명시한 범위 지정 행동."""
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    pedca_label, be = item_parts(label)
    pedca = parse_combo_label(pedca_label)
    if be == DEFAULT_EDCA_AIFSN["BE"] and not explicit_be:
        return ParamAction(pedca=pedca)
    return {"bss": {0: ParamAction(pedca=pedca, edca={"aifsn": {"BE": be}})},
            "sta": {AP_ID: ParamAction(edca={"aifsn": {"BE": be}})}}


def schedule_actions(schedule) -> list:
    """일정(구간마다 항목 표기 3개)의 행동. BE AIFSN 5가 섞이면 모두 BE를 명시한 범위 지정 행동."""
    explicit = any(is_be5(label) for label in schedule)
    return [item_action(label, explicit_be=explicit) for label in schedule]


class FixedActionPolicy:
    """첫 결정(워밍업 창 끝)에 행동 하나(범위 지정 포함)를 내고 그 뒤로는 None — 하네스 `FixedParamsPolicy`의
    범위 지정판(그 정책은 ParamAction만 받는다). 행동은 에피소드마다 항목 표기에서 새로 만든다."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.action = item_action(label)
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs):
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        self.last_rationale = f"{self.label}: 첫 결정에 한 번 적용"
        return self.action


class ScheduledActionPolicy:
    """하네스 `ScheduledParamsPolicy`와 같은 규칙(각 항목은 창 경계 시각 `obs.time_us`가 at_us 이상이 되는 첫 결정에
    적용)의 범위 지정판. 한 결정에 두 항목이 도래하면 오류(이 계획의 일정은 겹치지 않는다)."""

    def __init__(self, schedule) -> None:
        self.entries = sorted(((int(at), label) for at, label in schedule), key=lambda e: e[0])
        self.actions = schedule_actions([label for _, label in self.entries])
        self._next = 0
        self.last_rationale: str | None = None

    def select(self, obs):
        due = []
        while self._next < len(self.entries) and self.entries[self._next][0] <= obs.time_us:
            due.append(self._next)
            self._next += 1
        if not due:
            self.last_rationale = None
            return None
        if len(due) > 1:
            raise ValueError(f"한 결정에 일정 항목 {len(due)}개가 도래했다")
        self.last_rationale = f"예약 적용 at_us={self.entries[due[0]][0]} (창 경계 {obs.time_us} us)"
        return self.actions[due[0]]


def applications(task, schedule, phase_us, window_us) -> list[tuple[int, str]]:
    """(적용 시각 = 결정 창 시작, 항목 표기). P0·AGILE은 빈 목록."""
    if task["kind"] == "static":
        return [(window_us, task["item"])]
    policy = task["policy"]
    if policy in ("P0",) + AGILE_POLICIES:
        return []
    if policy == "P2":
        return [(window_us, schedule[0]), (phase_us, schedule[1]), (2 * phase_us, schedule[2])]
    return [(window_us, schedule[0])]


def check_schedule(task, schedule, items=None) -> None:
    """작업과 일정이 맞는가(선택 = 항목 하나를 세 구간에, 평가 P1* = 같은 항목 셋, P2 = 셋, P0·AGILE = None)."""
    if task["kind"] == "static":
        if schedule is not None:
            raise ValueError("정적 작업에는 일정이 없다")
        return
    policy = task["policy"]
    if policy in ("P0",) + AGILE_POLICIES:
        if schedule is not None:
            raise ValueError(f"{policy}에는 일정이 없다")
        return
    if not isinstance(schedule, list) or len(schedule) != 3:
        raise ValueError(f"{policy}: 일정은 항목 표기 세 개")
    for label in schedule:
        item_parts(label)
        if items is not None and label not in items:
            raise ValueError(f"계획 항목 집합 밖의 항목: {label}")
    if policy == "fixed" and schedule != [task["item"]] * 3:
        raise ValueError("선택 작업의 일정은 그 항목 셋")
    if policy == "P1star" and len(set(schedule)) != 1:
        raise ValueError("P1*의 일정은 같은 항목 셋")


def transition_policy_spec(task, schedule, phase_us):
    """전환 실행의 정책. BE AIFSN 3만인 고정·P2는 하네스 정책 그대로(기존 파이프라인과 같은 행동)."""
    from pedca_sim.harness import DefaultPolicy, FixedParamsPolicy, PolicySpec, ScheduledParamsPolicy

    policy = task["policy"]
    name = policy_name(task)
    if policy in AGILE_POLICIES:
        return PolicySpec(name, DefaultPolicy, enforce_standard_actions=False)
    if policy == "P0":
        return PolicySpec(name, DefaultPolicy)
    if policy == "P2":
        times = (0, phase_us, 2 * phase_us)
        if any(is_be5(label) for label in schedule):
            return PolicySpec(name, functools.partial(ScheduledActionPolicy, list(zip(times, schedule))))
        actions = schedule_actions(schedule)
        return PolicySpec(name, functools.partial(ScheduledParamsPolicy, list(zip(times, actions))))
    label = schedule[0]
    if is_be5(label):
        return PolicySpec(name, functools.partial(FixedActionPolicy, label))
    return PolicySpec(name, functools.partial(FixedParamsPolicy, item_action(label)))


# ======================================================================
# 실효 파라미터 확인 — 정적·전환 공통(AGILE은 선별 함수)
# ======================================================================
def check_effective(ep, captured, apps) -> dict:
    """거부 0, 계획한 시각에만 계획한 행동, 그리고 측정 구간 모든 창에서 STA(BSS 뷰)·AP의 실효 값이 일정과 같은가.

    창마다(행동 뒤 env info): BSS P-EDCA 여섯 필드(dsr_min = 0), P-EDCA AIFSN, BSS EDCA AIFSN VO·BE, AP의 EDCA AIFSN
    VO·BE(AP는 자기 뷰), AP 말고 자기 뷰를 가진 STA 없음. 워밍업(설정 요약 = 첫 창 끝, 행동 전): EDCA VO 2/BE 3(STA·AP),
    P-EDCA AIFSN 2, DS-CTS 호환 플래그 꺼짐. 끝: 모든 노드 EDCA AIFSN, 모든 VO STA의 P-EDCA·멤버십·dsr_min 0.
    """
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.harness.runner import describe_action

    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    applied = [d for d in decisions if d["applied"]]
    if [d["start_us"] for d in applied] != [at for at, _ in apps]:
        raise ValueError(f"적용 시각 불일치: {[d['start_us'] for d in applied]} != {[at for at, _ in apps]}")
    ap_ids = captured["ap_ids"]
    if ap_ids != [AP_ID]:
        raise ValueError(f"AP id가 {AP_ID}가 아니다: {ap_ids}")
    summary = ep.config_summary
    warm = {ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")}
    warm_ap = {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")}
    if (warm != DEFAULT_EDCA_AIFSN or warm_ap != DEFAULT_EDCA_AIFSN or summary["pedca_aifsn"] != [M4_PEDCA["aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [False]):
        raise ValueError(f"워밍업 설정이 기본값이 아니다: STA {warm} AP {warm_ap}")
    explicit = any(is_be5(label) for _, label in apps) and len(apps) > 1
    by_start = {at: label for at, label in apps}
    pedca, be = dict(M4_PEDCA), DEFAULT_EDCA_AIFSN["BE"]
    decided = [d for d in decisions if d["decided"]]
    for d in decided:
        label = by_start.get(d["start_us"])
        expected_action = None if label is None else item_action(label, explicit_be=explicit)
        if d["action"] != describe_action(expected_action):
            raise ValueError(f"창 {d['window']}: 적용 행동 {d['action']} != 계획")
        if label is not None:
            pedca_label, be = item_parts(label)
            pedca = parse_combo_label(pedca_label)
        info = d["info"]
        view = info["bss_params"][0]["pedca"]
        if {k: view.get(k) for k in PEDCA_KEYS} != pedca or view.get("dsr_min", 0) != 0:
            raise ValueError(f"창 {d['window']}: BSS P-EDCA {view} != {pedca}")
        if info["pedca_aifsn"] != pedca["aifsn"]:
            raise ValueError(f"창 {d['window']}: P-EDCA AIFSN 불일치")
        want = {"VO": DEFAULT_EDCA_AIFSN["VO"], "BE": be}
        if {ac: info["aifsn"][ac] for ac in ("VO", "BE")} != want:
            raise ValueError(f"창 {d['window']}: BSS EDCA AIFSN {info['aifsn']} != {want}")
        entries = info["sta_params"]
        if any(e["sta_id"] not in ap_ids for e in entries):
            raise ValueError(f"창 {d['window']}: AP 말고 자기 뷰를 가진 STA가 있다")
        ap = [e for e in entries if e["sta_id"] in ap_ids]
        if len(ap) != 1 or "edca" not in ap[0] or {ac: ap[0]["edca"]["aifsn"][ac] for ac in ("VO", "BE")} != want:
            raise ValueError(f"창 {d['window']}: AP EDCA AIFSN 불일치")
    final_edca = {"VO": DEFAULT_EDCA_AIFSN["VO"], "BE": be}
    stations = captured["stations"]
    vo_stas = [s for s in stations if not s["is_ap"] and s["vo_enabled"]]
    if not vo_stas:
        raise ValueError("VO STA가 없다")
    final = {}
    for s in stations:
        if s["edca_aifsn"] != final_edca:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN {s['edca_aifsn']} != {final_edca}")
        if not s["is_ap"] and s["legacy_ds_slot_aifsn"]:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그가 켜져 있다")
    for s in vo_stas:
        actual = {k: s["pedca"][k] for k in PEDCA_KEYS}
        if not s["pedca_member"] or actual != pedca or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA {s['pedca']} != {pedca}")
        final[str(s["id"])] = actual
    return dict(mode="param", applications=[[at, label] for at, label in apps], windows_checked=len(decided),
                expected=pedca, final_edca_aifsn=final_edca, ap_edca_aifsn=final_edca, explicit_be=explicit,
                final_pedca_params=final)


# ---- 정적 기준: cwds_screen.measure 코드에 정책·확인 함수만 바꿔 묶는다 ----
def static_policy_spec(task):
    from pedca_sim.harness import FixedParamsPolicy, PolicySpec

    label = task["item"]
    action = item_action(label)
    if is_be5(label):
        return action, PolicySpec(policy_name(task), functools.partial(FixedActionPolicy, label))
    return action, PolicySpec(label, functools.partial(FixedParamsPolicy, action))


def static_check_params(task, scenario, ep, captured, action) -> dict:
    """정적 실행: 첫 창 직후 행동 하나, 측정 구간 모든 창·끝에서 실효 값(STA·AP EDCA BE AIFSN 포함)."""
    num_vo, _ = COMPOSITIONS[task["composition"]]
    active = [s for s in captured["stations"] if not s["is_ap"] and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    out = check_effective(ep, captured, [(scenario.window_us, task["item"])])
    out["final_pedca_params"] = {k: v for k, v in out["final_pedca_params"].items() if 1 <= int(k) <= num_vo}
    return out


def _rebind_static_measure():
    """`cwds_screen.measure`의 코드 객체를 그대로 쓰고 전역 이름 셋만 이 모듈의 함수로 묶는다(선별 파일은 그대로)."""
    namespace = dict(vars(cs))
    namespace.update(_policy_spec=static_policy_spec, _check_params=static_check_params, is_standard_item=standard_item)
    fn = types.FunctionType(cs.measure.__code__, namespace, "measure_static", cs.measure.__defaults__,
                            cs.measure.__closure__)
    fn.__kwdefaults__ = dict(cs.measure.__kwdefaults__ or {})
    fn.__doc__ = "정적 기준 측정 — cwds_screen.measure와 같은 코드, 정책·확인만 이 러너."
    return fn


_MEASURE_STATIC = _rebind_static_measure()
#: `_rebind_static_measure`가 바꿔 묶는 이름(시험이 그 코드가 이 이름을 실제로 부르는지 고정한다).
REBOUND_NAMES = ("_policy_spec", "_check_params", "is_standard_item")


# ======================================================================
# 전환 측정
# ======================================================================
def _strip_timing(kpi: dict) -> dict:
    return {k: v for k, v in kpi.items() if k not in TIMING_KPI_KEYS}


def transition_worst_p95(window_samples, sta_ids, start_window, n_windows=2):
    """전환 직후 n개 창의 STA별 원표본을 합친 최악 STA p95(`s3_stage1.transition_p95`와 같은 정의, 창·구간 길이만
    일반화 — 시험이 계획 시간 축에서 같은 값을 고정한다). 표본 없는 STA가 있으면 None."""
    from pedca_sim.harness.kpi import worst_sta_percentile

    windows = window_samples[start_window:start_window + n_windows]
    per_sta = {i: [d for w in windows for d in w.get(str(i), w.get(i, []))] for i in sta_ids}
    value, _ = worst_sta_percentile(per_sta, 95)
    return value if math.isfinite(value) else None


def window_samples_sha(window_samples) -> str:
    """창별 VO 원표본의 다이제스트 — 키를 문자열로 바꾼 정규 JSON(JSON에서 다시 읽은 예전 기록과 같은 값이 나온다)."""
    from pedca_sim.harness.result import jsonable

    return cs.sha(cs.canonical(jsonable(window_samples)))


def build_transition_scenario(task: dict, *, trace: bool = True):
    """전환 시나리오. 16000 B = `s3_spread_measure.make_scenario`(결정 32), 160 B = `s3_stage1.scenario`(1단계, 계획
    시간 축) — 둘 다 채널 기록·AGILE을 `cwds_screen._screen_build`로 감싼다(선별 AGILE과 같은 설정 단계 방식)."""
    from experiments import s3_spread_measure as sm
    from pedca_sim.config import AgileMode
    from pedca_sim.harness.spec import ScenarioSpec, s3_density_intel

    name = task["scenario"]
    episode_us, warmup_us, window_us = task["episode_us"], task["warmup_us"], task["window_us"]
    layout = sm._phase_layout(name, episode_us, warmup_us, window_us)
    if task["payload"] == 16000:
        base = sm.make_scenario(name, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    elif task["payload"] == 160:
        if (episode_us, warmup_us, window_us) == (EPISODE_US, WARMUP_US, WINDOW_US):
            from experiments.s3_stage1 import scenario as stage1_scenario
            base = stage1_scenario(name, 160)  # 1단계와 글자 그대로 같은 호출
        else:  # 짧은 시험용 — 시간 축만 다르다
            base = s3_density_intel(layout, vo_msdu_bytes=160, window_us=window_us,
                                    warmup_windows=warmup_us // window_us, name=name)
    else:
        raise ValueError(f"알 수 없는 크기 {task['payload']}")
    agile = {"AGILE-HIGH": AgileMode.HIGH, "AGILE-LOW": AgileMode.LOW}.get(task["policy"])
    spec_name = base.name if agile is None else f"{base.name}-{task['policy'].lower()}"
    spec = ScenarioSpec(name=spec_name, window_us=base.window_us, phases=base.phases,
                        build=functools.partial(cs._screen_build, inner=base.build, agile_mode=agile, trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec, layout


def _check_windows(successes, window_samples, window_us, episode_us) -> None:
    """160 B: VO 성공 기록(성공 시각으로 창 배정, 지연 = 성공 − 큐 투입)과 하네스 창별 원표본이 같은가."""
    actual = [{} for _ in window_samples]
    for sta_id, rows in sorted(successes.items()):
        last = -1
        for row in rows:
            enqueue, done = row["enqueue_us"], row["success_us"]
            if not enqueue <= done < episode_us or done < last:
                raise ValueError(f"STA {sta_id}: 성공 기록 시각 범위 또는 순서 오류")
            last = done
            actual[done // window_us].setdefault(sta_id, []).append(done - enqueue)
    if actual != window_samples:
        raise ValueError("VO 성공 시각과 창별 원 지연 표본 불일치")


def _rl_bins(frames, events_ds, events, captured, ep, episode_us) -> tuple[dict, dict]:
    """RL 부가 파일의 100 ms 칸 계수기 — `cwds_screen.measure`와 같은 정의·키."""
    bc = cs.bin_counts
    whole = cs.summarize_ds_cts(events_ds, 0, episode_us)
    vo_txops = [e for e in events if e["kind"] == "txop_complete" and e["ac"] == "VO" and not e["is_ap"]]
    be_rts = [e for e in events if e["kind"] == "rts" and e["ac"] == "BE"]
    bins = dict(
        channel_transmissions=bc((f.start_time for f in frames), episode_us),
        channel_collision_events=bc((f.start_time for f in frames if f.overlapped), episode_us),
        ds_cts_senders=bc((f.start_time for f in frames if f.kind == "ds_cts"), episode_us),
        ds_cts_events=bc((ev["start_us"] for ev in events_ds), episode_us),
        ds_cts_received_events=bc((ev["start_us"] for ev in events_ds if ev["received"]), episode_us),
        be_txops_sta=bc((e["start_us"] for e in be_rts if not e["is_ap"]), episode_us),
        be_txops_ap=bc((e["start_us"] for e in be_rts if e["is_ap"]), episode_us),
        vo_txop_success_pedca=bc((e["end_us"] for e in vo_txops if e["via_pedca"] and e["success"]), episode_us),
        vo_txop_failure_pedca=bc((e["end_us"] for e in vo_txops if e["via_pedca"] and not e["success"]), episode_us),
        vo_txop_success_edca=bc((e["end_us"] for e in vo_txops if not e["via_pedca"] and e["success"]), episode_us),
        vo_txop_failure_edca=bc((e["end_us"] for e in vo_txops if not e["via_pedca"] and not e["success"]), episode_us),
    )
    totals = dict(
        channel_transmissions=captured["transmissions"], channel_collision_events=captured["collision_events"],
        ds_cts_senders=ep.kpi["ds_transmitted"], ds_cts_events=whole["events"],
        ds_cts_received_events=whole["received_events"],
        be_txops_sta=ep.kpi["be_txops_sta"], be_txops_ap=ep.kpi["be_txops_ap"],
        vo_txop_success_pedca=sum(1 for e in vo_txops if e["via_pedca"] and e["success"]),
        vo_txop_failure_pedca=sum(1 for e in vo_txops if e["via_pedca"] and not e["success"]),
        vo_txop_success_edca=sum(1 for e in vo_txops if not e["via_pedca"] and e["success"]),
        vo_txop_failure_edca=sum(1 for e in vo_txops if not e["via_pedca"] and not e["success"]),
    )
    return bins, totals


def measure_transition(task: dict, schedule, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """전환 작업 하나. 반환 (결정적 결과, RL 부가 내용 또는 None, 벽시계 정보). `trace=False`는 시험 전용."""
    from experiments import s3_spread_measure as sm
    from experiments.burst_spread_inputs import BurstSpreadFlow
    from experiments.burst_spread_measure import digest, instrument_events, summarize_events
    from pedca_sim.harness import run_episode
    from pedca_sim.harness.result import jsonable

    check_schedule(task, schedule)
    payload, name, seed = task["payload"], task["scenario"], task["seed"]
    episode_us, warmup_us, window_us = task["episode_us"], task["warmup_us"], task["window_us"]
    if episode_us % cs.BIN_US:
        raise ValueError("에피소드 길이는 100 ms의 배수")
    scenario, layout = build_transition_scenario(task, trace=trace)
    phase_us = episode_us // 3
    policy = transition_policy_spec(task, schedule, phase_us)
    captured, flow_info = {}, {}

    def inspect(env, _policy):
        (bss,) = env.sim.cfg.bss
        for edca in (bss.edca, bss.ap_edca):
            if edca is None or edca.txop_limit_random.get("BE") != sm.BE_TXOP_RANGE_US:
                raise ValueError("STA/AP의 BE 무작위 TXOP 범위 불일치")
        (flow,) = bss.vo_flows
        if payload == 16000:
            if flow != BurstSpreadFlow("spread", episode_us):
                raise ValueError("실제 VO 플로우가 계획과 다름")
            flow_info.update(arrival=flow.arrival, offsets_us=list(flow.offsets_us), msdu_bytes=16000)
        else:
            if (flow.msdu_bytes, flow.split_bytes) != (160, 1500):
                raise ValueError("실제 VO 흐름 크기 불일치")
            flow_info.update(msdu_bytes=flow.msdu_bytes, split_bytes=flow.split_bytes)
        captured.update(cs._capture(env, len(sm.VO_IDS)))

    with instrument_events(True) as events:
        ep = run_episode(scenario, policy, seed, inspect=inspect)
    if not flow_info:
        raise ValueError("VO 흐름 확인 누락")
    if task["policy"] in AGILE_POLICIES:
        params = cs._check_params(dict(mode=task["policy"].lower().replace("-", "_"), item=task["policy"],
                                       composition="vo12_be12"), scenario, ep, captured, None)
    else:
        params = check_effective(ep, captured, applications(task, schedule, phase_us, scenario.window_us))
    sm._check_phases(ep, scenario)

    vo = captured["vo"]
    successes = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]]
                 for sid, v in vo.items()}
    input_sha = epoch_sha = groups = None
    if payload == 16000:
        records, partial_groups = sm._input_data(seed, layout, episode_us)
        queues = {sid: [dict(enqueue_us=e, size_bytes=b) for e, b in v["queue"]] for sid, v in vo.items()}
        drops = {sid: dict(v["drops"]) for sid, v in vo.items()}
        by_sta = sm._check_fifo(records, successes, queues, drops, episode_us, window_us, ep.window_vo_samples)
        groups = sm._group_diagnostics(by_sta, successes, partial_groups, warmup_us)
        input_sha = digest(records)
        epoch_sha = digest([{k: v for k, v in row.items() if k != "enqueue_us"} for row in records])
    else:
        _check_windows(successes, ep.window_vo_samples, window_us, episode_us)

    # ---- 채널 기록 → DS-CTS 수신 이벤트(결정 35) ----
    rl = trace_info = events_ds = None
    if trace:
        tr = captured["trace"]
        if tr is None or tr.truncated:
            raise ValueError("채널 기록이 없거나 잘렸다")
        frames = tr.frames
        if len(frames) != captured["transmissions"]:
            raise ValueError("채널 기록 수 ≠ 채널 전송 수")
        h = hashlib.sha256()
        by_kind = {}
        for f in frames:
            h.update(f"{f.frame_id},{f.kind},{f.tx},{f.rx},{f.start_time},{f.end_time},{f.ac},"
                     f"{f.ppdu_format},{int(f.via_pedca)},{int(f.overlapped)},{f.mpdu_count}\n".encode())
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        flagged = sum(f.overlapped for f in frames)
        if flagged != captured["collision_events"]:
            raise ValueError("기록의 겹침 플래그 수 ≠ 채널 충돌 수")
        events_ds = cs.ds_cts_events(frames, captured["ap_ids"])
        trace_info = dict(frames=len(frames), by_kind=dict(sorted(by_kind.items())),
                          flag_overlapped_frames=flagged, digest_sha256=h.hexdigest())

    # ---- 구간별 값 ----
    phases, phase_events = [], {}
    for spec, comp in zip(scenario.phases, PHASE_COMPOSITIONS[name]):
        num_vo, num_be = COMPOSITIONS[comp]
        ev = summarize_events(events, spec.start_us, spec.end_us)
        phase_events[spec.label] = ev
        kpi = ep.phase_kpi[spec.label]
        rts = {role: sum(ev["sources"][f"BE_{role}_pedca{p}"]["rts_attempts"] for p in (0, 1)) for role in ("sta", "ap")}
        if (kpi["be_txops_sta"], kpi["be_txops_ap"]) != (rts["sta"], rts["ap"]):
            raise ValueError(f"{spec.label}: BE TXOP(하네스) ≠ 계측 BE RTS")
        ds = None
        if trace:
            ds = cs.summarize_ds_cts(events_ds, spec.start_us, spec.end_us)
            if not ds["ds_cts_frames"] == ev["ds_cts_transmissions"] == kpi["ds_transmitted"]:
                raise ValueError(f"{spec.label}: DS-CTS 송신 수 불일치(기록·계측·하네스)")
        phases.append(dict(
            label=spec.label, composition=comp, vo=num_vo, be=num_be, be_active=num_be > 0,
            start_us=spec.start_us, end_us=spec.end_us, kpi_sta_ids=list(spec.kpi_sta_ids),
            worst_vo_p95_us=kpi["worst_vo_p95_us"],
            be_success_bytes=dict(sta=ev["be"]["sta"]["model_success_bytes"], ap=ev["be"]["ap"]["model_success_bytes"],
                                  total=ev["be"]["sta"]["model_success_bytes"] + ev["be"]["ap"]["model_success_bytes"]),
            be_txop_attempts=dict(total=kpi["be_txops"], sta=kpi["be_txops_sta"], ap=kpi["be_txops_ap"]),
            ds_cts=ds, vo_drops=dict(retry=kpi["vo_drops_retry"], lifetime=kpi["vo_drops_lifetime"])))
        if kpi["be_txops"] != kpi["be_txops_sta"] + kpi["be_txops_ap"]:
            raise ValueError(f"{spec.label}: BE TXOP 합계 불일치")
    event_summary = summarize_events(events, warmup_us, episode_us)
    whole = dict(start_us=warmup_us, end_us=episode_us,
                 be_success_bytes={k: sum(p["be_success_bytes"][k] for p in phases) for k in ("sta", "ap", "total")},
                 be_txop_attempts={k: sum(p["be_txop_attempts"][k] for p in phases) for k in ("sta", "ap", "total")},
                 ds_cts=cs.summarize_ds_cts(events_ds, warmup_us, episode_us) if trace else None)
    if whole["be_success_bytes"]["total"] != sum(event_summary["be"][r]["model_success_bytes"] for r in ("sta", "ap")):
        raise ValueError("구간 BE 성공 바이트 합 ≠ 측정 구간 전체")

    transition = {}
    phase_windows = phase_us // window_us
    for index in (1, 2):
        sta_ids = range(1, COMPOSITIONS[PHASE_COMPOSITIONS[name][index]][0] + 1)
        transition[str(index * phase_us)] = transition_worst_p95(ep.window_vo_samples, sta_ids, index * phase_windows)
    applied = [dict(window=d["window"], start_us=d["start_us"], action=d["action"]) for d in ep.decisions if d["applied"]]
    actions = [a["action"] for a in applied]

    if trace:
        bins, totals = _rl_bins(frames, events_ds, events, captured, ep, episode_us)
        trace_info["episode_totals"] = totals
        rl = dict(format=1, task_id=task.get("task_id"), task_key=task.get("task_key"), kind="transition",
                  payload=payload, scenario=name, policy=task["policy"], item=task.get("item"), schedule=schedule,
                  seed=seed, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us, bin_us=cs.BIN_US,
                  n_bins=episode_us // cs.BIN_US,
                  phases=[dict(label=p["label"], start_us=p["start_us"], end_us=p["end_us"],
                               kpi_sta_ids=p["kpi_sta_ids"]) for p in phases],
                  fragments=cs._vo_fragments(task, captured), bins=bins,
                  definitions=dict(
                      fragments="VO STA 1-12 MSDU/fragment records over the whole episode; success_us = ACK/BlockAck "
                                "time; -1 = still queued at episode end; -2 = dropped",
                      bins="same keys and definitions as cwds_screen rl_series (100 ms bins by start/end time)"))
    result = jsonable(dict(
        format=FORMAT, task=task, kind="transition", payload=payload, scenario=ep.scenario, policy=ep.policy,
        seed=ep.seed, episode_us=ep.episode_us, window_us=ep.window_us, num_windows=ep.num_windows,
        schedule=schedule, schedule_names=None if schedule is None else [item_name(s) for s in schedule],
        be_aifsn_schedule=None if schedule is None else [item_parts(s)[1] for s in schedule],
        standard=standard_item(task["policy"]) if task["policy"] in AGILE_POLICIES
        else all(standard_item(s) for s in (schedule or [P0_ITEM])),
        fingerprint=ep.fingerprint, phases=phases, whole=whole,
        phase_kpi={k: _strip_timing(v) for k, v in ep.phase_kpi.items()}, kpi=_strip_timing(ep.kpi),
        event_summary=event_summary, phase_events=phase_events, transition_worst_vo_p95_us=transition,
        applied_actions=applied, parameter_changes=sum(a != b for a, b in zip(actions, actions[1:])),
        final_pedca_params=params["final_pedca_params"], params_check=params,
        input_sha256=input_sha, epoch_payload_sha256=epoch_sha, group_diagnostics=groups,
        window_vo_samples_sha256=window_samples_sha(ep.window_vo_samples), vo_flow=flow_info,
        trace=trace_info, config_summary=ep.config_summary,
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                    ds_cts_counts_consistent=bool(trace), trace_complete=bool(trace), windows_match_successes=True,
                    phases_recomputed=True),
    ))
    timing = dict(episode_wall_s=ep.wall_s, decision_ms_mean=ep.kpi.get("decision_ms_mean"),
                  decision_ms_max=ep.kpi.get("decision_ms_max"))
    return result, rl, jsonable(timing)


def measure(task: dict, schedule=None, *, trace: bool = True):
    """작업 하나. 정적 = `cwds_screen.measure` 코드(정책·확인만 바꿔 묶음), 전환 = `measure_transition`."""
    if task["kind"] == "static":
        if schedule is not None:
            raise ValueError("정적 작업에는 일정이 없다")
        return _MEASURE_STATIC(task, trace=trace)
    if task["kind"] == "transition":
        return measure_transition(task, schedule, trace=trace)
    raise ValueError(f"알 수 없는 작업 종류 {task['kind']!r}")


# ======================================================================
# 실행기 — 선별 러너와 같은 규칙(계획 SHA·소스 SHA·재개·실패 기록·RL 부가 파일) + 관문·평가 고정 강제
# ======================================================================
def execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, *, renice=True, measure_fn=None):
    """작업자 본체. 소스 SHA를 앞뒤로 확인하고, RL 부가 파일을 먼저 쓴 뒤 결과를 돌려준다."""
    nice = cs._renice() if renice else None
    started, began = cs.utc_now(), time.monotonic()
    before = source_hashes()
    if before != plan_sources:
        raise ValueError("작업자 소스 SHA가 계획과 다르다")
    result, rl, timing = (measure_fn or measure)(task, schedule)
    if source_hashes() != before:
        raise ValueError("실행 중 소스 변경")
    rl_info = cs.immutable_gzip_json(Path(output) / "rl_series" / f"{task['task_id']}.json.gz", rl)
    runtime = dict(host=socket.gethostname(), pid=os.getpid(), nice=nice, started_utc=started,
                   finished_utc=cs.utc_now(), wall_s=time.monotonic() - began, git_head=cs.git_head_or_none(),
                   source_sha=before, plan_sha=plan_sha_value, **cs.interpreter(), **timing)
    return result, runtime, rl_info, binding


def _worker(args):
    task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def task_schedule(task, bindings=None):
    """작업의 일정. 정적 None, 선택 전환 = 항목 셋, 평가 = 고정 평가 계획(P0·AGILE은 None)."""
    if task["kind"] == "static":
        return None
    if task["stage"] == "selection":
        return [task["item"]] * 3
    if task["policy"] in ("P0",) + AGILE_POLICIES:
        return None
    if bindings is None or task["task_id"] not in bindings:
        raise ValueError(f"평가 작업의 일정이 고정되지 않았다(freeze 먼저): {task['task_id']}")
    return list(bindings[task["task_id"]]["schedule"])


def validate_completion(record, task, plan_sha_value, plan_sources, binding) -> None:
    """완료 기록 하나를 검증한다(재개·요약 공통). `binding` = 평가 작업이면 dict(eval_plan_sha, policy, schedule),
    아니면 None. 어긋나면 ValueError."""
    tid = task["task_id"]
    if (record.get("format") != FORMAT or record.get("status") != "complete" or record.get("task") != task
            or record.get("plan_sha") != plan_sha_value or not isinstance(record.get("result"), dict)
            or record.get("result_sha") != cs.sha(cs.canonical(record["result"]))):
        raise ValueError(f"완료 기록 구조·SHA 불일치: {tid}")
    if record.get("binding") != binding:
        raise ValueError(f"완료 기록의 평가 고정(binding)이 다르다: {tid}")
    result = record["result"]
    if result.get("task") != task or not HEX64.fullmatch(str(result.get("fingerprint", ""))):
        raise ValueError(f"결과 task·지문 불일치: {tid}")
    checks = result.get("checks", {})
    if (checks.get("rejections") != 0 or checks.get("params_active") is not True
            or checks.get("be_txops_equals_be_rts") is not True or checks.get("trace_complete") is not True):
        raise ValueError(f"실행 확인 항목 실패: {tid}")

    def positive(v):
        return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v > 0

    if task["kind"] == "static":
        if not positive(result.get("primary", {}).get("value_us")) or \
                not positive(result.get("secondary", {}).get("harness_worst_vo_p95_us")):
            raise ValueError(f"정적 주 지표 누락: {tid}")
    else:
        schedule = task_schedule(task, None if binding is None else {tid: binding})
        phases = result.get("phases")
        if (result.get("schedule") != schedule or not isinstance(phases, list)
                or [p.get("label") for p in phases] != list(phase_labels(task["scenario"]))
                or not all(positive(p.get("worst_vo_p95_us")) for p in phases)
                or checks.get("windows_match_successes") is not True or checks.get("phases_recomputed") is not True):
            raise ValueError(f"전환 결과의 일정·구간 값 불일치: {tid}")
    runtime = record.get("runtime", {})
    if runtime.get("source_sha") != plan_sources or not runtime.get("host") or not runtime.get("python_implementation"):
        raise ValueError(f"실행 계보(소스·호스트·인터프리터) 누락: {tid}")


def expected_binding(task, eval_plan, eval_sha):
    if task["stage"] != "evaluation":
        return None
    if eval_plan is None:
        raise ValueError(f"평가 계획 없이 평가 기록을 검증할 수 없다: {task['task_id']}")
    b = eval_plan["bindings"][task["task_id"]]
    return dict(eval_plan_sha=eval_sha, policy=b["policy"], schedule=b["schedule"])


def load_records(plan, output, ids, *, require_all=True, eval_plan=None) -> dict:
    """완료 기록 {task_id: record}(검증 통과, RL 부가 파일 SHA 포함)."""
    psha, sources = plan_sha(plan), plan["source_sha"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ev_sha = None if eval_plan is None else eval_plan_sha(eval_plan)
    records = {}
    for tid in ids:
        path = Path(output) / "tasks" / f"{tid}.json"
        if not path.exists():
            if require_all:
                raise ValueError(f"완료 기록 없음: {tid}")
            continue
        record = cs.read_json(path)
        validate_completion(record, tasks[tid], psha, sources, expected_binding(tasks[tid], eval_plan, ev_sha))
        if not cs._rl_ok(output, record):
            raise ValueError(f"RL 부가 파일 누락·불일치: {tid}")
        records[tid] = record
    return records


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(관문 작업 전부 비교·일치). `output`의 관문 기록이 있으면 보고가 비교한 기록과
    같아야 한다(다른 폴더의 보고로 이 폴더의 다른 관문 기록을 건너뛰지 못하게)."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comparisons = report.get("comparisons", [])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comparisons if c.get("equal")) == sorted(plan["subsets"]["gate"])):
        return False
    if output is not None:
        for c in comparisons:
            record_path = Path(output) / "tasks" / f"{c['task_id']}.json"
            if record_path.exists() and cs.read_json(record_path).get("result_sha") != c.get("new_result_sha"):
                return False
    return True


def parse_task_ids(value, plan, subset=None) -> list[str]:
    """실행할 task ID(계획 순서). 쉼표 목록 또는 묶음 이름 — 둘 중 하나만, 그리고 반드시 하나."""
    known = [t["task_id"] for t in plan["tasks"]]
    if (value is None) == (subset is None):
        raise ValueError("--task-ids 또는 --subset 하나를 준다(인자 없는 run은 없다)")
    if subset is not None:
        if subset not in plan["subsets"]:
            raise ValueError(f"계획에 없는 묶음 {subset!r} (있는 것: {sorted(plan['subsets'])})")
        ids = list(plan["subsets"][subset])
    else:
        ids = [x.strip() for x in value.split(",") if x.strip()]
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(known):
        raise ValueError("task ID 중복 또는 알 수 없는 ID")
    order = {tid: i for i, tid in enumerate(known)}
    return sorted(ids, key=order.__getitem__)


def run_tasks(plan_path, output, *, workers=10, stop_file=None, task_ids=None, subset=None, retry_failed=False,
              max_failures=5, measure_fn=None, compat_path=None, eval_plan_path=None, require_gate=True) -> dict:
    """계획의 작업을 돌린다. 관문 밖 작업은 관문 compat PASS 뒤에만, 평가 작업은 고정 평가 계획이 있을 때만 배정한다.

    끝난 작업(검증 통과)은 건너뛰고, 실패는 `failures/`에 기록만 하고 자동으로 다시 돌리지 않는다. workers = 0은 같은
    프로세스에서 차례로(시험·진단용). `measure_fn`은 시험 전용(모듈 수준 함수여야 작업자로 넘어간다).
    `require_gate=False`는 시험 전용이다(CLI에는 없다).
    """
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

    if workers < 0:
        raise ValueError("workers는 0 이상")
    plan = load_plan(plan_path)
    verify_sources(plan)
    psha = plan_sha(plan)
    sources = plan["source_sha"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ids = parse_task_ids(task_ids, plan, subset)
    output = Path(output)
    gate = set(plan["subsets"]["gate"])
    if require_gate and any(tid not in gate for tid in ids):
        report = Path(compat_path) if compat_path else output / "compat.json"
        if not gate_passed(report, plan, output):
            raise ValueError(f"관문 compat PASS 전에는 관문 밖 작업을 돌리지 않는다 — `run --subset gate` → `compat` "
                             f"(보고 {report})")
    eval_plan = ev_sha = None
    if any(tasks[tid]["stage"] == "evaluation" for tid in ids):
        ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
        if not ev_path.is_file():
            raise ValueError(f"평가 작업은 고정 평가 계획이 있어야 돈다 — 선택 단계 → `freeze` (평가 계획 {ev_path})")
        eval_plan = load_eval_plan(ev_path, plan)
        ev_sha = eval_plan_sha(eval_plan)
        # 평가 계획을 만든 폴더(= 평가 계획이 그 폴더 안에 있다)만 선택 기록 SHA를 맞댄다. 다른 폴더(CPython 교차 확인)는
        # 같은 작업을 다른 인터프리터로 돌린 기록이라 합 유래 실수 때문에 SHA가 다를 수 있다 — 그 대조는 crosscheck가 한다.
        if ev_path.resolve().parent == output.resolve():
            for tid, want in eval_plan["selection_records"].items():
                path = output / "tasks" / f"{tid}.json"
                if path.exists() and cs.read_json(path).get("result_sha") != want:
                    raise ValueError(f"이 폴더의 선택 기록이 평가 계획이 고정한 기록과 다르다: {tid}")
    output.mkdir(parents=True, exist_ok=True)
    cs.immutable_json(output / "manifest.json", dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha,
                                                     git_commit=plan["git_commit"], source_sha=sources))
    lock = output / "run.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise ValueError(f"실행 잠금 존재(PID 확인 뒤 제거): {lock}") from exc
    os.write(fd, f"{os.getpid()} {socket.gethostname()} {cs.utc_now()}\n".encode())
    os.close(fd)
    status = dict(format=FORMAT, plan_sha=psha, pid=os.getpid(), host=socket.gethostname(), workers=workers,
                  started_utc=cs.utc_now(), assigned=len(ids), eval_plan_sha=ev_sha, **cs.interpreter())
    try:
        pending, done, failed_before = [], 0, []
        for tid in ids:
            path = output / "tasks" / f"{tid}.json"
            fail = output / "failures" / f"{tid}.json"
            if path.exists():
                record = cs.read_json(path)
                validate_completion(record, tasks[tid], psha, sources, expected_binding(tasks[tid], eval_plan, ev_sha))
                if not cs._rl_ok(output, record):
                    raise ValueError(f"RL 부가 파일 누락·불일치: {tid}")
                done += 1
            elif fail.exists() and not retry_failed:
                failed_before.append(tid)
            else:
                if fail.exists():
                    archive = output / "failures" / "retried" / f"{tid}.{time.time_ns()}.json"
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(fail, archive)
                pending.append(tasks[tid])
        failed, stopped, active_ids = [], False, []
        t0 = time.monotonic()

        def write_status(final=False):
            elapsed = time.monotonic() - t0
            new = done - status.get("done_at_start", done)
            remaining = len(pending) - new - len(failed)
            cs.atomic_json(output / "status.json", dict(
                status, updated_utc=cs.utc_now(), done=done, failed_this_run=failed,
                failed_earlier_not_retried=failed_before, active=sorted(active_ids),
                remaining_not_started=max(remaining - len(active_ids), 0), stopped=stopped, final=final,
                elapsed_s=elapsed, eta_s=(elapsed / new * remaining if new else None)))

        def job(task):
            binding = expected_binding(task, eval_plan, ev_sha)
            return task, task_schedule(task, None if eval_plan is None else eval_plan["bindings"]), binding

        def accept(task, payload):
            nonlocal done
            result, runtime, rl_info, binding = payload
            verify_sources(plan)
            record = dict(format=FORMAT, status="complete", task=task, plan_sha=psha, binding=binding, result=result,
                          result_sha=cs.sha(cs.canonical(result)), runtime=runtime, rl_series=rl_info)
            validate_completion(record, task, psha, sources, expected_binding(task, eval_plan, ev_sha))
            cs.immutable_json(output / "tasks" / f"{task['task_id']}.json", record)
            done += 1
            print(json.dumps(dict(done=done, assigned=len(ids), task_id=task["task_id"], name=task["name"],
                                  kind=task["kind"], payload=task["payload"], seed=task["seed"],
                                  wall_s=round(runtime["wall_s"], 1)), ensure_ascii=False), flush=True)

        def reject(task, exc):
            failed.append(task["task_id"])
            cs.atomic_json(output / "failures" / f"{task['task_id']}.json", dict(
                format=FORMAT, status="failed", task=task, plan_sha=psha, error=repr(exc),
                traceback="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
                host=socket.gethostname(), finished_utc=cs.utc_now(), **cs.interpreter()))
            print(json.dumps(dict(failed=task["task_id"], error=repr(exc)), ensure_ascii=False), flush=True)

        status["done_at_start"] = done
        write_status()
        if workers == 0:
            for task in pending:
                if stop_file and Path(stop_file).exists():
                    stopped = True
                    break
                if len(failed) >= max_failures:
                    break
                verify_sources(plan)
                try:
                    t, schedule, binding = job(task)
                    accept(task, execute_task(t, schedule, binding, psha, sources, output, renice=False,
                                              measure_fn=measure_fn))
                except Exception as exc:  # 실패는 기록하고 다음으로
                    reject(task, exc)
                write_status()
        else:
            iterator = iter(pending)
            with ProcessPoolExecutor(max_workers=workers) as pool:
                active, exhausted = {}, False
                while active or not exhausted:
                    while len(active) < workers and not exhausted:
                        if stop_file and Path(stop_file).exists():
                            stopped = exhausted = True
                            break
                        if len(failed) >= max_failures:
                            exhausted = True
                            break
                        verify_sources(plan)
                        task = next(iterator, None)
                        if task is None:
                            exhausted = True
                            break
                        t, schedule, binding = job(task)
                        active[pool.submit(_worker, (t, schedule, binding, psha, sources, str(output),
                                                     measure_fn))] = task
                        active_ids.append(task["task_id"])
                    write_status()
                    if not active:
                        break
                    finished, _ = wait(active, return_when=FIRST_COMPLETED)
                    for future in finished:
                        task = active.pop(future)
                        active_ids.remove(task["task_id"])
                        try:
                            accept(task, future.result())
                        except Exception as exc:
                            reject(task, exc)
                            if type(exc).__name__ == "BrokenProcessPool":
                                for other in list(active.values()):
                                    reject(other, exc)
                                active.clear()
                                active_ids.clear()
                                exhausted = True
                    write_status()
        write_status(final=True)
        return dict(done=done, assigned=len(ids), failed_this_run=failed, failed_earlier=failed_before,
                    stopped=stopped)
    finally:
        lock.unlink(missing_ok=True)


# ======================================================================
# 선택(P1*·P2) — 순수 함수, 항목 집합에 일반적
# ======================================================================
def p2_phase_schedule(items, static_mean, p2_by_composition, scenario) -> dict:
    """결정 66 — 한 시나리오의 P2 일정(구간마다 항목)과 표시.

    구간 k의 P-EDCA 조합 = 그 구간 조성의 조성 최선 항목(`p2_by_composition`)의 조합 — 지금과 같다. 그 조합의 BE AIFSN 3·5
    항목(BE 짝)이 둘 다 항목 집합에 있고 정적 seed 평균이 정확히 같으면(`==` — 선택 `min`의 동률 기준) 첫 구간이 아닌 한 앞 구간
    P2 항목의 BE AIFSN을 이어받는다. 첫 구간이거나 동률이 아니면 조성 최선 그대로(동률 = 항목 순서, BE AIFSN 3 먼저).
    반환: schedule(항목 셋), be_pair_tied(BE 짝 정확한 동률), be_aifsn_inherited(이어받기 규칙이 BE AIFSN을 정함).
    """
    items = list(items)
    schedule, tied, inherited = [], [], []
    for k, comp in enumerate(PHASE_COMPOSITIONS[scenario]):
        best = p2_by_composition[comp]
        combo, _ = item_parts(best)
        pair = [item_label(combo, be) for be in (DEFAULT_EDCA_AIFSN["BE"], BE_AIFSN_HANDLE)]
        tie = all(x in items for x in pair) and static_mean[comp][pair[0]] == static_mean[comp][pair[1]]
        pick = item_label(combo, item_parts(schedule[-1])[1]) if tie and k > 0 else best
        schedule.append(pick)
        tied.append(tie)
        inherited.append(tie and k > 0)
    return dict(schedule=schedule, be_pair_tied=tied, be_aifsn_inherited=inherited)


def select_payload(items, static, transition) -> dict:
    """한 크기의 선택. static[comp][item] = seed 1–3 정적 p95 목록, transition[scenario][item] = seed마다 [구간 p95 셋].

    조성 최선·정적 기준·P1*는 `s3_stage1.select`·`s3_spread.static_estimates`+`choose_p1star`와 같은 식(같은 연산 순서,
    `statistics.mean`). P2 일정은 `p2_phase_schedule`(결정 66) — 7항목 집합에서는 기존 일정과 같다."""
    items = list(items)
    means = {c: {i: mean(static[c][i]) for i in items} for c in COMPOSITIONS}
    p2 = {c: min(items, key=lambda i: (means[c][i], items.index(i))) for c in COMPOSITIONS}
    refs = {c: means[c][p2[c]] for c in COMPOSITIONS}
    p2_phases = {s: p2_phase_schedule(items, means, p2, s) for s in SCENARIOS}
    scores = {s: {i: mean(max(v / refs[c] - 1 for v, c in zip(seed_phases, PHASE_COMPOSITIONS[s]))
                          for seed_phases in transition[s][i]) for i in items} for s in SCENARIOS}
    p1 = {s: min(items, key=lambda i: (scores[s][i], items.index(i))) for s in SCENARIOS}
    phase_means, phase_best = {}, {}
    for s in SCENARIOS:
        phase_means[s], phase_best[s] = {}, {}
        for k, label in enumerate(phase_labels(s)):
            phase_means[s][label] = {i: mean(seed_phases[k] for seed_phases in transition[s][i]) for i in items}
            phase_best[s][label] = min(items, key=lambda i: (phase_means[s][label][i], items.index(i)))
    return dict(static_mean_us=means, p2_by_composition=p2, static_reference_mean_us=refs,
                p2_schedule_by_scenario={s: v["schedule"] for s, v in p2_phases.items()},
                p2_be_pair_tied_by_scenario={s: v["be_pair_tied"] for s, v in p2_phases.items()},
                p2_be_inherited_by_scenario={s: v["be_aifsn_inherited"] for s, v in p2_phases.items()},
                p1star_scores=scores, p1star_by_scenario=p1,
                transition_phase_mean_us=phase_means, transition_phase_best_informational=phase_best)


def selection_inputs(plan, records) -> tuple[dict, dict]:
    """완료 기록 → (정적 값, 전환 값) 표(크기 문자열 키)."""
    items = plan_items(plan)
    by = {}
    for record in records.values():
        t = record["task"]
        if t["stage"] != "selection":
            continue
        r = record["result"]
        if t["kind"] == "static":
            by[("static", t["payload"], t["composition"], t["item"], t["seed"])] = r["secondary"]["harness_worst_vo_p95_us"]
        else:
            by[("transition", t["payload"], t["scenario"], t["item"], t["seed"])] = [p["worst_vo_p95_us"]
                                                                                    for p in r["phases"]]
    static, transition = {}, {}
    for p in PAYLOADS:
        static[str(p)] = {c: {i: [by[("static", p, c, i, s)] for s in SELECTION_SEEDS] for i in items}
                          for c in COMPOSITIONS}
        transition[str(p)] = {sc: {i: [by[("transition", p, sc, i, s)] for s in SELECTION_SEEDS] for i in items}
                              for sc in SCENARIOS}
    return static, transition


def select(plan, records) -> dict:
    items = plan_items(plan)
    static, transition = selection_inputs(plan, records)
    return {str(p): select_payload(items, static[str(p)], transition[str(p)]) for p in PAYLOADS}


def bindings_from_selection(plan, selection) -> dict:
    """평가 작업마다 정책과 일정. P1* = 고정 항목 셋, P2 = 시나리오의 P2 일정(결정 66), P0·AGILE = None."""
    out = {}
    for t in plan["tasks"]:
        if t["stage"] != "evaluation":
            continue
        sel = selection[str(t["payload"])]
        if t["policy"] == "P1star":
            schedule = [sel["p1star_by_scenario"][t["scenario"]]] * 3
        elif t["policy"] == "P2":
            schedule = list(sel["p2_schedule_by_scenario"][t["scenario"]])
        else:
            schedule = None
        out[t["task_id"]] = dict(policy=t["policy"], schedule=schedule)
    return out


def eval_plan_value(plan, selection, selection_records) -> dict:
    return dict(format=FORMAT, experiment=EVAL_EXPERIMENT, plan_sha=plan_sha(plan), item_set=plan["design"]["item_set"],
                selection=selection, selection_records=selection_records,
                bindings=bindings_from_selection(plan, selection))


def eval_plan_sha(value) -> str:
    return cs.sha(cs.canonical(value))


def load_eval_plan(path, plan) -> dict:
    """고정 평가 계획을 읽고 내부 일관성을 본다(선택 = 실린 점수의 최솟값, 일정 = 선택에서 유도). 기록과의 대조는
    run(같은 폴더의 선택 기록 SHA)·summarize(선택 다시 계산)가 한다."""
    value = cs.read_json(path)
    items = plan_items(plan)
    if (value.get("format") != FORMAT or value.get("experiment") != EVAL_EXPERIMENT
            or value.get("plan_sha") != plan_sha(plan) or value.get("item_set") != plan["design"]["item_set"]):
        raise ValueError("평가 계획이 이 계획의 것이 아니다")
    sel_ids = set(plan["subsets"]["selection"])
    records = value.get("selection_records") or {}
    if set(records) != sel_ids or not all(HEX64.fullmatch(str(v)) for v in records.values()):
        raise ValueError("평가 계획의 선택 기록 목록이 계획과 다르다")
    for p in PAYLOADS:
        sel = value["selection"][str(p)]
        for c in COMPOSITIONS:
            m = sel["static_mean_us"][c]
            if set(m) != set(items) or sel["p2_by_composition"][c] != min(items, key=lambda i: (m[i], items.index(i))) \
                    or sel["static_reference_mean_us"][c] != m[sel["p2_by_composition"][c]]:
                raise ValueError(f"평가 계획의 P2 선택이 실린 정적 평균과 맞지 않다: {p} {c}")
        for s in SCENARIOS:
            want = p2_phase_schedule(items, sel["static_mean_us"], sel["p2_by_composition"], s)
            if (sel["p2_schedule_by_scenario"][s] != want["schedule"]
                    or sel["p2_be_pair_tied_by_scenario"][s] != want["be_pair_tied"]
                    or sel["p2_be_inherited_by_scenario"][s] != want["be_aifsn_inherited"]):
                raise ValueError(f"평가 계획의 P2 일정·BE AIFSN 이어받기 표시가 실린 정적 평균과 맞지 않다(결정 66): {p} {s}")
            sc = sel["p1star_scores"][s]
            if set(sc) != set(items) or sel["p1star_by_scenario"][s] != min(items, key=lambda i: (sc[i], items.index(i))):
                raise ValueError(f"평가 계획의 P1* 선택이 실린 점수와 맞지 않다: {p} {s}")
    if value.get("bindings") != bindings_from_selection(plan, value["selection"]):
        raise ValueError("평가 계획의 일정이 선택에서 유도한 것과 다르다")
    return value


def freeze(plan_path, output, *, compat_path=None, eval_plan_path=None) -> dict:
    """선택 단계 기록 전부(검증 통과) + 관문 PASS → P1*·P2 선택 → 평가 계획 고정(한 번 쓰면 바꾸지 않는다)."""
    cs.require_cpython("freeze")
    plan = load_plan(plan_path)
    output = Path(output)
    report = Path(compat_path) if compat_path else output / "compat.json"
    if not gate_passed(report, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {report}")
    records = load_records(plan, output, plan["subsets"]["selection"])
    selection = select(plan, records)
    value = eval_plan_value(plan, selection, {tid: r["result_sha"] for tid, r in sorted(records.items())})
    path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    cs.immutable_json(path, value)
    return value


# ======================================================================
# compat — 관문 작업을 결정 32·1단계 기록과 맞댄다(경로는 CLI 인자, 읽기만)
# ======================================================================
def _rows_summary(task, rows, source, record) -> dict:
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], kind=task["kind"], payload=task["payload"], name=task["name"],
                seed=task["seed"], old_source=source, new_result_sha=record["result_sha"],
                compared_fields_by_mode=modes, equal=bool(rows) and not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=record["runtime"].get("python_implementation"))


def load_d32_static(path) -> tuple[dict, dict]:
    """결정 32 정적 기준(`static_reference.json` 또는 그것을 담은 `plan.json`) → {(조성, 후보, seed): 행}."""
    data = Path(path).read_bytes()
    value = json.loads(data)
    if "static_reference" in value:
        value = value["static_reference"]
    out = {}
    for row in value["records"]:
        t = row["task"]
        if t.get("arrival", "spread") != "spread" or t.get("be_mode", "random") != "random" or t.get("legacy"):
            continue
        key = (t["composition"], t["candidate"], t["seed"])
        if key in out:
            raise ValueError(f"결정 32 정적 기준 중복: {key}")
        out[key] = row
    return out, dict(path=str(Path(path).resolve()), sha256=cs.sha(data))


def compare_static_16000(task, record, d32_static) -> list[dict]:
    """16000 B 정적: 성공 시각 [1, 18) 최악 STA p95(= 결정 32 completion_p95_us)와 E·F 코호트 p95(= epoch_p95_us)."""
    key = (task["composition"], task["item"], task["seed"])
    if key not in d32_static:
        raise ValueError(f"결정 32 정적 기준에 없다: {key}")
    old = d32_static[key]
    result = record["result"]
    return (cs.compare_fields("completion_p95_us", result["secondary"]["harness_worst_vo_p95_us"],
                              old["completion_p95_us"])
            + cs.compare_fields("epoch_p95_us", result["primary"]["value_us"], old["epoch_p95_us"]))


def _old_transition_common(new, old_phase_kpi, old_kpi, old_decisions, old_windows, scenario) -> list[dict]:
    rows = []
    for label in phase_labels(scenario):
        rows += cs.compare_fields(f"phase_kpi.{label}", new["phase_kpi"][label], _strip_timing(old_phase_kpi[label]))
        rows += cs.compare_fields(f"phase_p95.{label}", [p for p in new["phases"] if p["label"] == label][0]
                                  ["worst_vo_p95_us"], old_phase_kpi[label]["worst_vo_p95_us"])
    rows += cs.compare_fields("kpi", new["kpi"], _strip_timing(old_kpi))
    old_applied = [dict(window=d["window"], start_us=d["start_us"], action=d["action"]) for d in old_decisions
                   if d["applied"]]
    rows += cs.compare_fields("applied_actions", {"list": new["applied_actions"]}, {"list": old_applied})
    rows += cs.compare_fields("window_vo_samples_sha256", new["window_vo_samples_sha256"],
                              cs.sha(cs.canonical(old_windows)))
    phase_us = new["episode_us"] // 3
    phase_windows = phase_us // new["window_us"]
    for index in (1, 2):
        sta_ids = range(1, COMPOSITIONS[PHASE_COMPOSITIONS[scenario][index]][0] + 1)
        old_value = transition_worst_p95(old_windows, sta_ids, index * phase_windows)
        rows += cs.compare_fields(f"transition_worst_vo_p95_us.{index * phase_us}",
                                  new["transition_worst_vo_p95_us"][str(index * phase_us)], old_value)
    return rows


def compare_transition_d32(task, record, old) -> list[dict]:
    """16000 B 전환 대 결정 32 선택 기록(`s3_spread_measure.run_one` 결과)."""
    new = record["result"]
    rows = cs.compare_fields("fingerprint", new["fingerprint"], old["fingerprint"])
    rows += _old_transition_common(new, old["phase_kpi"], old["kpi"], old["decisions"], old["window_vo_samples"],
                                   task["scenario"])
    for key in ("input_sha256", "epoch_payload_sha256", "event_summary", "phase_events", "group_diagnostics",
                "final_pedca_params"):
        rows += cs.compare_fields(key, new[key], old[key])
    return rows


def compare_transition_stage1(task, record, old) -> list[dict]:
    """160 B 전환 대 1단계 선택 행(`s3_stage1.worker` 결과)."""
    new = record["result"]
    rows = cs.compare_fields("fingerprint", new["fingerprint"], old["fingerprint"])
    rows += _old_transition_common(new, old["phase_kpi"], old["kpi"], old["decisions"], old["window_vo_samples"],
                                   task["scenario"])
    return rows


#: BE 동일성 점검(BE 없는 조성의 X 대 X_be5)에서 대조하는 결과 필드 — 궤적에서 나온 값과 설정 단계 값.
BE_IDENTITY_FIELDS = ("fingerprint", "primary", "secondary", "be", "mechanism", "measurement", "event_summary",
                      "input_sha256", "epoch_payload_sha256", "phase_kpi", "kpi", "active", "final_pedca_params",
                      "config_summary", "scenario", "seed", "episode_us", "window_us", "num_windows", "phase_label",
                      "condition")
#: 같은 비교에서 트레이스 다이제스트는 정확히 같아야 한다(채널 프레임 전체).
BE_IDENTITY_RL_SKIP = ("task_id", "task_key", "item")


def compare_be_identity(new_record, new_rl, base_record, base_rl) -> list[dict]:
    """BE 없는 조성에서 X_be5 대 X: 궤적 값·채널 기록 다이제스트·RL 부가 파일이 같아야 한다(행동 표기만 다름)."""
    a, b = new_record["result"], base_record["result"]
    rows = []
    for key in BE_IDENTITY_FIELDS:
        rows += cs.compare_fields(key, a.get(key), b.get(key))
    rows += cs.compare_fields("trace.digest_sha256", a["trace"]["digest_sha256"], b["trace"]["digest_sha256"])
    rows += cs.compare_fields("rl_series", {k: v for k, v in new_rl.items() if k not in BE_IDENTITY_RL_SKIP},
                              {k: v for k, v in base_rl.items() if k not in BE_IDENTITY_RL_SKIP})
    return rows


def d32_selection_task(scenario, candidate, seed) -> dict:
    """결정 32 선택 작업(`s3_spread.stage_tasks("selection")`)에서 (시나리오, 후보, seed)의 작업."""
    from experiments import s3_spread

    match = [t for t in s3_spread.stage_tasks("selection")
             if (t["scenario"], t["policy"], t["seed"]) == (scenario, candidate, seed)]
    if len(match) != 1:
        raise ValueError(f"결정 32 선택 작업을 하나로 못 찾음: {scenario} {candidate} {seed}")
    return match[0]


def load_d32_selection(directory, scenario, candidate, seed) -> tuple[dict, dict]:
    """결정 32 선택 기록 하나(`<dir>/tasks/<id>.json` 또는 `<dir>/<id>.json`) — task·결과 SHA를 확인한다."""
    from experiments.burst_spread import canonical as bs_canonical, sha as bs_sha

    task = d32_selection_task(scenario, candidate, seed)
    directory = Path(directory)
    path = directory / "tasks" / f"{task['task_id']}.json"
    if not path.exists():
        path = directory / f"{task['task_id']}.json"
    data = path.read_bytes()
    record = json.loads(data)
    if record.get("task") != task or record.get("result_sha") != bs_sha(bs_canonical(record["result"])):
        raise ValueError(f"결정 32 선택 기록의 task·SHA 불일치: {path}")
    return record["result"], dict(path=str(path.resolve()), sha256=cs.sha(data), task_id=task["task_id"])


def stage1_name(item) -> str:
    """1단계 정책 이름(`s3_stage1.CANDIDATES`의 키) — 관문 항목(M4·M6)은 메뉴 이름 그대로.

    메뉴 v2 이름과 1단계 이름은 M4·M6에서만 같은 조합을 가리킨다(1단계 M1·M2·M8은 메뉴 v1 조합). 이름만 맞고 조합이
    다른 예전 기록을 대조하지 않도록 `s3_stage1.CANDIDATES`의 조합까지 확인한다.
    """
    from experiments import s3_stage1

    for name, label in MENU_V2.items():
        if label == item:
            if s3_stage1.CANDIDATES.get(name) != item:
                raise ValueError(f"1단계 {name}은 다른 조합이다({s3_stage1.CANDIDATES.get(name)} ≠ {item})")
            return name
    raise ValueError(f"1단계 이름 없음: {item}")


def load_stage1_row(directory, scenario, item, seed) -> tuple[dict, dict]:
    path = Path(directory) / f"{scenario}__{stage1_name(item)}__{seed}.json"
    data = path.read_bytes()
    row = json.loads(data)
    if (row.get("scenario"), row.get("policy"), row.get("seed"), row.get("vo_msdu_bytes"), row.get("episode_us"),
            row.get("window_us")) != (scenario, stage1_name(item), seed, 160, EPISODE_US, WINDOW_US):
        raise ValueError(f"1단계 기록 축 불일치: {path}")
    return row, dict(path=str(path.resolve()), sha256=cs.sha(data))


def be_identity_base_id(task, plan) -> str | None:
    """BE 동일성 점검 작업(정적 X_be5)이면 짝(정적 X, 같은 크기·조성·seed)의 task ID, 아니면 None."""
    if task["kind"] != "static" or not is_be5(task["item"]):
        return None
    base_item = item_parts(task["item"])[0]
    (base,) = [t["task_id"] for t in plan["tasks"] if t["kind"] == "static"
               and (t["payload"], t["composition"], t["item"], t["seed"])
               == (task["payload"], task["composition"], base_item, task["seed"])]
    return base


def compat_one(task, record, output, sources, records) -> dict:
    """관문 작업 하나 대 예전 기록(또는 BE 동일성 점검의 짝)."""
    if task["kind"] == "static" and is_be5(task["item"]):
        base_item = item_parts(task["item"])[0]
        base = [r for r in records.values() if r["task"]["kind"] == "static"
                and (r["task"]["payload"], r["task"]["composition"], r["task"]["item"], r["task"]["seed"])
                == (task["payload"], task["composition"], base_item, task["seed"])]
        if len(base) != 1:
            raise ValueError(f"BE 동일성 점검의 짝({base_item}) 기록이 아직 없다")
        (base,) = base
        rows = compare_be_identity(record, cs.read_gzip_json(Path(output) / record["rl_series"]["path"]),
                                   base, cs.read_gzip_json(Path(output) / base["rl_series"]["path"]))
        source = dict(kind="be_identity", task_id=base["task"]["task_id"], result_sha=base["result_sha"])
    elif task["kind"] == "static" and task["payload"] == 16000:
        rows = compare_static_16000(task, record, sources["d32_static"])
        source = dict(kind="d32_static_reference", **sources["d32_static_meta"])
    elif task["kind"] == "static":
        c = cs.compat_one(task, record, {}, sources["s1_selection"])
        return dict(task_id=task["task_id"], kind="static", payload=160, name=task["name"], seed=task["seed"],
                    old_source=c["old_source"], new_result_sha=record["result_sha"],
                    compared_fields_by_mode=c["compared_fields_by_mode"], equal=c["equal"], mismatches=c["mismatches"],
                    sum_derived_differences=[m["field"] for m in c["mismatches"] if m["mode"] != "exact"],
                    new_interpreter=record["runtime"].get("python_implementation"))
    elif task["payload"] == 16000:
        old, meta = load_d32_selection(sources["d32_selection"], task["scenario"], task["item"], task["seed"])
        rows = compare_transition_d32(task, record, old)
        source = dict(kind="d32_selection", **meta)
    else:
        old, meta = load_stage1_row(sources["s1_selection"], task["scenario"], task["item"], task["seed"])
        rows = compare_transition_stage1(task, record, old)
        source = dict(kind="stage1_selection", **meta)
    return _rows_summary(task, rows, source, record)


def run_compat(plan_path, output, d32_static, d32_selection, s1_selection, report=None) -> tuple[int, dict]:
    """관문 비교. 반환 (종료 코드, 보고): 0 = PASS, 1 = 불일치·오류, 3 = 아직 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    targets = [t for t in plan["tasks"] if t["task_id"] in set(plan["subsets"]["gate"])]
    records = load_records(plan, output, [t["task_id"] for t in targets], require_all=False)
    errors, comparisons = [], []
    sources = dict(d32_selection=str(d32_selection), s1_selection=str(s1_selection))
    try:
        sources["d32_static"], sources["d32_static_meta"] = load_d32_static(d32_static)
    except Exception as exc:
        errors.append(dict(task_id=None, error=f"결정 32 정적 기준 읽기 실패: {exc!r}"))
        sources["d32_static"], sources["d32_static_meta"] = {}, {}
    waiting = []
    for task in targets:
        if task["task_id"] not in records:
            continue
        # BE 동일성 점검은 짝 기록이 있어야 비교할 수 있다 — 짝이 아직 없으면 오류(FAIL)가 아니라 대기(INCOMPLETE).
        base = be_identity_base_id(task, plan)
        if base is not None and base not in records:
            waiting.append(task["task_id"])
            continue
        try:
            comparisons.append(compat_one(task, records[task["task_id"]], output, sources, records))
        except Exception as exc:
            errors.append(dict(task_id=task["task_id"], error=repr(exc)))
    missing = [t["task_id"] for t in targets if t["task_id"] not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing or waiting else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), targets=len(targets), compared=len(comparisons), missing=missing,
                 waiting_for_pair=waiting, mismatched=mismatched, errors=errors,
                 old_paths=dict(d32_static=str(Path(d32_static).resolve()),
                                d32_selection=str(Path(d32_selection).resolve()),
                                s1_selection=str(Path(s1_selection).resolve())),
                 rule=plan["design"]["compat"], comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# crosscheck — 같은 계획의 두 결과 폴더(PyPy 본실행 a 대 CPython b)
# ======================================================================
def crosscheck(plan_path, dir_a, dir_b, report=None, eval_plan_path=None) -> tuple[int, dict]:
    """교차 확인 묶음을 두 폴더에서 비교한다. 결과 전체·RL 부가 파일 정확히(합 유래 실수만 1e-12), 묶음 작업이 **두
    폴더에 다 있어야** PASS. a = 본실행 폴더. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("crosscheck")
    plan = load_plan(plan_path)
    ids = list(plan["subsets"]["cpython-crosscheck"])
    ev_path = Path(eval_plan_path) if eval_plan_path else Path(dir_a) / "eval_plan.json"
    eval_plan = load_eval_plan(ev_path, plan) if ev_path.is_file() else None
    a = load_records(plan, dir_a, ids, require_all=False, eval_plan=eval_plan)
    b = load_records(plan, dir_b, ids, require_all=False, eval_plan=eval_plan)
    shared = [tid for tid in ids if tid in a and tid in b]
    comparisons = []
    for tid in shared:
        rows = cs.compare_fields("result", a[tid]["result"], b[tid]["result"])
        rl_a, rl_b = (cs.read_gzip_json(Path(d) / r[tid]["rl_series"]["path"]) for d, r in ((dir_a, a), (dir_b, b)))
        rows += cs.compare_fields("rl_series", rl_a, rl_b)
        rows += cs.compare_fields("binding", {"b": a[tid]["binding"]}, {"b": b[tid]["binding"]})
        modes = {}
        for row in rows:
            modes[row["mode"]] = modes.get(row["mode"], 0) + 1
        mismatches = [row for row in rows if not row["equal"]]
        comparisons.append(dict(
            task_id=tid, name=a[tid]["task"]["name"], kind=a[tid]["task"]["kind"], seed=a[tid]["task"]["seed"],
            equal=not mismatches, mismatches=mismatches, compared_fields_by_mode=modes,
            result_sha_a=a[tid]["result_sha"], result_sha_b=b[tid]["result_sha"],
            sum_derived_differences=[row["field"] for row in rows if row["mode"] != "exact" and row["new"] != row["old"]],
            interpreter_a={k: a[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            interpreter_b={k: b[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            wall_s_a=a[tid]["runtime"]["wall_s"], wall_s_b=b[tid]["runtime"]["wall_s"]))
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    missing = [tid for tid in ids if tid not in shared]
    status = "PASS" if shared and not mismatched and not missing else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), dir_a=str(Path(dir_a).resolve()), dir_b=str(Path(dir_b).resolve()),
                 expected=ids, shared=shared, missing=missing, mismatched=mismatched,
                 rule=("all subset tasks present in both; exact for everything except sum_derived_rel_1e-12: "
                       + ", ".join(sorted(cs.SUM_DERIVED_FLOAT_KEYS))),
                 comparisons=comparisons, interpreter=cs.interpreter())
    if report is not None:
        cs.atomic_json(report, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# summarize — 통계(CPython)
# ======================================================================
def _stage1():
    from experiments import s3_stage1
    return s3_stage1


def gate_numbers(p1star, p2) -> dict:
    """결정 28 관문 한 칸(구간 하나). `s3_stage1.ci`·`relative`를 그대로 쓴다(t = 2.776)."""
    s1 = _stage1()
    delta = s1.ci(a - b for a, b in zip(p1star, p2))
    pct = s1.relative(p1star, p2)
    met = pct is not None and pct >= GATE_THRESHOLD_PCT and delta["ci95_low"] > 0
    return dict(p1star_p95_us=s1.ci(p1star), p2_p95_us=s1.ci(p2), paired_delta_us=delta, relative_regret_pct=pct,
                p2_reduction_pct=(None if not mean(p1star) else 100 * (mean(p1star) - mean(p2)) / mean(p1star)),
                gate_numeric_conditions_met=met)


def be_flag(values, reference) -> dict:
    """결정 47: P0 대비 BE 성공 바이트 변화. 10 % 이상 감소면 표시."""
    s1 = _stage1()
    rel = s1.relative(values, reference)
    base = mean(reference)
    return dict(paired_delta=s1.ci(a - b for a, b in zip(values, reference)), relative_change_pct=rel,
                ratio=None if not base else mean(values) / base,
                flag_decrease_10pct=rel is not None and rel <= BE_FLAG_PCT)


def decision29_category(met: dict, be_active: dict) -> dict:
    """결정 29 보고 이름. met[payload str][(scenario, label)] = bool, be_active[(scenario, label)] = bool."""
    hits160 = [k for k, v in met["160"].items() if v]
    hits_large = [k for k, v in met["16000"].items() if v]
    if hits160:
        category = CATEGORY_PASS if any(be_active[k] for k in hits160) else CATEGORY_WEAK
    else:
        category = CATEGORY_LARGE_ONLY if hits_large else CATEGORY_FAIL
    return dict(category=category, met_160=[list(k) for k in hits160], met_16000=[list(k) for k in hits_large])


def _ci_or_none(values):
    return None if any(v is None for v in values) else _stage1().ci(values)


def evaluation_tables(plan, records, selection) -> dict:
    s1 = _stage1()
    by = {}
    for record in records.values():
        t = record["task"]
        if t["stage"] == "evaluation":
            by[(t["payload"], t["scenario"], t["policy"], t["seed"])] = record["result"]
    out = {}
    for payload in PAYLOADS:
        out[str(payload)] = {}
        for scen in SCENARIOS:
            res = {pol: [by[(payload, scen, pol, s)] for s in EVAL_SEEDS] for pol in EVAL_POLICIES}
            schedules = {pol: res[pol][0]["schedule"] for pol in EVAL_POLICIES}
            phases = {}
            for k, label in enumerate(phase_labels(scen)):
                comp = PHASE_COMPOSITIONS[scen][k]
                ph = {pol: [r["phases"][k] for r in res[pol]] for pol in EVAL_POLICIES}
                ref = [p["worst_vo_p95_us"] for p in ph["P2"]]
                p0_bytes = [p["be_success_bytes"]["total"] for p in ph["P0"]]
                p0_att = [p["be_txop_attempts"]["total"] for p in ph["P0"]]
                pols = {}
                for pol in EVAL_POLICIES:
                    rows = ph[pol]
                    v = [p["worst_vo_p95_us"] for p in rows]
                    b = [p["be_success_bytes"]["total"] for p in rows]
                    a = [p["be_txop_attempts"]["total"] for p in rows]
                    ds = [p["ds_cts"] for p in rows]
                    sched = schedules[pol]
                    pols[pol] = dict(
                        item=None if sched is None else sched[k],
                        item_name=None if sched is None else item_name(sched[k]),
                        p95_us=s1.ci(v), p95_seed_values=list(v),
                        vs_p2=dict(paired_delta_us=s1.ci(x - y for x, y in zip(v, ref)),
                                   relative_regret_pct=s1.relative(v, ref)),
                        be_success_bytes={kk: s1.ci(p["be_success_bytes"][kk] for p in rows) for kk in ("total", "sta", "ap")},
                        be_success_bytes_vs_p0=be_flag(b, p0_bytes),
                        be_txop_attempts={kk: s1.ci(p["be_txop_attempts"][kk] for p in rows) for kk in ("total", "sta", "ap")},
                        be_txop_attempts_vs_p0=dict(paired_delta=s1.ci(x - y for x, y in zip(a, p0_att)),
                                                    relative_change_pct=s1.relative(a, p0_att)),
                        ds_cts=dict(events=s1.ci(d["events"] for d in ds),
                                    received_events=s1.ci(d["received_events"] for d in ds),
                                    collided_events=s1.ci(d["collided_events"] for d in ds),
                                    ds_cts_frames=s1.ci(d["ds_cts_frames"] for d in ds)),
                        vo_drops_total=sum(p["vo_drops"]["retry"] + p["vo_drops"]["lifetime"] for p in rows))
                gate = gate_numbers([p["worst_vo_p95_us"] for p in ph["P1star"]], ref)
                phases[label] = dict(composition=comp, vo=COMPOSITIONS[comp][0], be=COMPOSITIONS[comp][1],
                                     be_active=COMPOSITIONS[comp][1] > 0, policies=pols, gate=gate)
            whole = {}
            p0_bytes = [r["whole"]["be_success_bytes"]["total"] for r in res["P0"]]
            p0_att = [r["whole"]["be_txop_attempts"]["total"] for r in res["P0"]]
            for pol in EVAL_POLICIES:
                b = [r["whole"]["be_success_bytes"]["total"] for r in res[pol]]
                a = [r["whole"]["be_txop_attempts"]["total"] for r in res[pol]]
                whole[pol] = dict(be_success_bytes=s1.ci(b), be_success_bytes_vs_p0=be_flag(b, p0_bytes),
                                  be_txop_attempts=s1.ci(a),
                                  be_txop_attempts_vs_p0=dict(paired_delta=s1.ci(x - y for x, y in zip(a, p0_att)),
                                                              relative_change_pct=s1.relative(a, p0_att)),
                                  ds_cts_events=s1.ci(r["whole"]["ds_cts"]["events"] for r in res[pol]),
                                  ds_cts_received_events=s1.ci(r["whole"]["ds_cts"]["received_events"] for r in res[pol]))
            regret_max, regret_mean, transitions, groups, changes = {}, {}, {}, {}, {}
            p2 = res["P2"]
            for pol in EVAL_POLICIES:
                per_seed = [[100 * (r["phases"][k]["worst_vo_p95_us"] / q["phases"][k]["worst_vo_p95_us"] - 1)
                             for k in range(3)] for r, q in zip(res[pol], p2)]
                regret_max[pol] = s1.ci(max(x) for x in per_seed)
                regret_mean[pol] = s1.ci(mean(x) for x in per_seed)
                transitions[pol] = {b: _ci_or_none([r["transition_worst_vo_p95_us"][b] for r in res[pol]])
                                    for b in res[pol][0]["transition_worst_vo_p95_us"]}
                groups[pol] = (None if payload != 16000 else
                               _ci_or_none([r["group_diagnostics"]["worst_sta_group_completion_p95_us"]
                                            for r in res[pol]]))
                changes[pol] = [r["parameter_changes"] for r in res[pol]]
            effective = dict(schedules)
            effective["P0"] = [P0_ITEM] * 3
            identity = []
            for i, pa in enumerate(("P0", "P1star", "P2")):
                for pb in ("P0", "P1star", "P2")[i + 1:]:
                    same = [x["fingerprint"] == y["fingerprint"] for x, y in zip(res[pa], res[pb])]
                    identity.append(dict(a=pa, b=pb, same_effective_schedule=effective[pa] == effective[pb],
                                         fingerprint_equal_by_seed=same, fingerprints_equal_all_seeds=all(same)))
            out[str(payload)][scen] = dict(
                schedules={pol: schedules[pol] for pol in EVAL_POLICIES}, effective_schedules=effective,
                phases=phases, whole=whole, max_phase_regret_pct=regret_max, mean_phase_regret_pct=regret_mean,
                transition_worst_vo_p95_us=transitions, group_completion_p95_us=groups, policy_changes=changes,
                identity=identity,
                gate_numeric_conditions_met=any(p["gate"]["gate_numeric_conditions_met"] for p in phases.values()))
    return out


def be_free_identity(plan, records) -> dict:
    """BE 없는 정적 조성(vo12_be0)에서 X 대 X_be5의 지문(크기·seed마다). 14항목 집합에서만 의미가 있다."""
    fp = {}
    for r in records.values():
        t = r["task"]
        if t["kind"] == "static" and t["composition"] == "vo12_be0":
            fp[(t["payload"], t["item"], t["seed"])] = r["result"]["fingerprint"]
    rows = []
    for item in plan_items(plan):
        if not is_be5(item):
            continue
        base = item_parts(item)[0]
        for p in PAYLOADS:
            for s in SELECTION_SEEDS:
                rows.append(dict(payload=p, item=item, base=base, seed=s,
                                 equal=fp[(p, item, s)] == fp[(p, base, s)]))
    return dict(checked=len(rows), all_equal=all(r["equal"] for r in rows),
                mismatches=[r for r in rows if not r["equal"]])


def p2_inheritance_rows(selection) -> list[dict]:
    """결정 66: BE 짝 정확한 동률로 앞 구간 BE AIFSN을 이어받은 P2 구간(크기·시나리오·구간 순). `changed` = 이어받은 항목이
    조성 최선(기존 동률 순서의 항목)과 다른가."""
    rows = []
    for p in PAYLOADS:
        sel = selection[str(p)]
        for s in SCENARIOS:
            for k, label in enumerate(phase_labels(s)):
                if not sel["p2_be_inherited_by_scenario"][s][k]:
                    continue
                comp = PHASE_COMPOSITIONS[s][k]
                item = sel["p2_schedule_by_scenario"][s][k]
                best = sel["p2_by_composition"][comp]
                rows.append(dict(payload=p, scenario=s, phase=label, composition=comp, item=item,
                                 be_aifsn=item_parts(item)[1],
                                 previous_item=sel["p2_schedule_by_scenario"][s][k - 1],
                                 composition_best=best, changed=item != best))
    return rows


def summary_rows(evaluation) -> list[dict]:
    rows = []
    for payload, scens in evaluation.items():
        for scen, block in scens.items():
            for label, ph in block["phases"].items():
                for pol, v in ph["policies"].items():
                    rows.append(dict(
                        payload=int(payload), scenario=scen, phase=label, composition=ph["composition"],
                        be_active=ph["be_active"], policy=pol, item=v["item_name"],
                        be_aifsn=None if v["item"] is None else item_parts(v["item"])[1],
                        p95=v["p95_us"], p95_values=v["p95_seed_values"], delta_vs_p2=v["vs_p2"]["paired_delta_us"],
                        relative_regret_vs_p2_pct=v["vs_p2"]["relative_regret_pct"],
                        gate_met=ph["gate"]["gate_numeric_conditions_met"] if pol == "P1star" else None,
                        be_bytes=v["be_success_bytes"]["total"], be_bytes_vs_p0=v["be_success_bytes_vs_p0"],
                        be_attempts=v["be_txop_attempts"]["total"],
                        be_attempts_vs_p0_pct=v["be_txop_attempts_vs_p0"]["relative_change_pct"],
                        ds_cts_events=v["ds_cts"]["events"], ds_cts_received=v["ds_cts"]["received_events"]))
            for pol, v in block["whole"].items():
                rows.append(dict(
                    payload=int(payload), scenario=scen, phase="whole", composition=None, be_active=None, policy=pol,
                    item=None, be_aifsn=None, p95=None, p95_values=None, delta_vs_p2=None, relative_regret_vs_p2_pct=None, gate_met=None,
                    be_bytes=v["be_success_bytes"], be_bytes_vs_p0=v["be_success_bytes_vs_p0"],
                    be_attempts=v["be_txop_attempts"],
                    be_attempts_vs_p0_pct=v["be_txop_attempts_vs_p0"]["relative_change_pct"],
                    ds_cts_events=v["ds_cts_events"], ds_cts_received=v["ds_cts_received_events"]))
    return rows


CSV_COLUMNS = ("payload", "scenario", "phase", "composition", "be_active", "policy", "item", "be_aifsn",
               "p95_mean_us", "p95_ci95_low_us", "p95_ci95_high_us", "p95_seed19_us", "p95_seed20_us", "p95_seed21_us",
               "p95_seed22_us", "p95_seed23_us", "delta_vs_p2_mean_us", "delta_vs_p2_ci95_low_us",
               "delta_vs_p2_ci95_high_us", "relative_regret_vs_p2_pct", "gate_met", "be_success_bytes_mean",
               "be_bytes_vs_p0_pct", "be_bytes_vs_p0_ratio", "be_bytes_flag_decrease_10pct",
               "be_txop_attempts_mean", "be_attempts_vs_p0_pct", "ds_cts_events_mean", "ds_cts_received_events_mean")


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, float):
        return repr(x)
    return str(x)


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in rows:
        p, d = r["p95"], r["delta_vs_p2"]
        seeds = r["p95_values"] or [None] * 5
        writer.writerow([_cell(x) for x in (
            r["payload"], r["scenario"], r["phase"], r["composition"], r["be_active"], r["policy"], r["item"],
            r["be_aifsn"], p and p["mean"], p and p["ci95_low"], p and p["ci95_high"], *seeds,
            d and d["mean"], d and d["ci95_low"], d and d["ci95_high"], r["relative_regret_vs_p2_pct"], r["gate_met"],
            r["be_bytes"]["mean"], r["be_bytes_vs_p0"]["relative_change_pct"], r["be_bytes_vs_p0"]["ratio"],
            r["be_bytes_vs_p0"]["flag_decrease_10pct"], r["be_attempts"]["mean"], r["be_attempts_vs_p0_pct"],
            r["ds_cts_events"]["mean"], r["ds_cts_received"]["mean"])])
    return buffer.getvalue()


def _ms(us):
    return "—" if us is None else f"{us / 1000:.3f}"


def _pct(x):
    return "—" if x is None else f"{x:+.2f}"


def _ci_ms(est):
    if est is None:
        return "—"
    return f"{est['mean'] / 1000:.3f} [{est['ci95_low'] / 1000:.3f}, {est['ci95_high'] / 1000:.3f}]"


def _mb(est):
    return "—" if est is None else f"{est['mean'] / 1e6:.3f}"


def markdown(value) -> str:
    """사람이 읽는 한국어 요약 초안. 수치 정본은 summary.json."""
    names = value["design"]["item_names"]
    menu_title = "메뉴 v2" if "menu_v2" in value["design"] else "메뉴 v3(표준 타이밍 재선별, 결정 135 ①)"
    lines = [f"# {menu_title} S3 상한 — 요약 초안 (저자 검토 전)", "",
             f"계획 SHA `{value['plan_sha']}` · 평가 계획 SHA `{value['eval_plan_sha']}` · 항목 집합 "
             f"`{value['design']['item_set']}`({len(value['design']['items'])}항목) · compat {value['provenance']['compat']['status']} · "
             f"crosscheck {value['provenance']['crosscheck']['status']} · 계산 {value['interpreter']['python_implementation']} "
             f"{value['interpreter']['python_version']}", "",
             "P1\\* = 선택 seed 1–3으로 고른 시나리오 전체 고정 항목, P2 = 조성별 정적 최선 항목을 구간 경계에서 바꾸는 구간 "
             "오라클(BE 짝이 정확히 동률인 구간은 앞 구간 BE AIFSN을 이어받는다 — 결정 66, 표시 ↩), P0 = 기본값(M4, 행동 "
             "없음). 둘 다 학습 정책이 아니다. 지연 = 구간에 성공 시각으로 배정한 VO 표본의 최악 "
             "STA p95(ms). 평가 seed 19–23, CI95는 t = 2.776(n = 5). `+BE5` = 일반 EDCA BE AIFSN 5(STA·AP, 결정 60).", "",
             "## 1. 결정 29 보고 이름과 결정 53", "",
             f"- **결정 29: {value['decision29']['category']}** — 160 B 충족 구간 "
             f"{value['decision29']['met_160'] or '없음'}, 16000 B 충족 구간 {value['decision29']['met_16000'] or '없음'}.",
             f"- **결정 53(160 B에 이득이 있나)**: {value['decision53']['text']}",
             "- 관문(결정 28) = 구간마다 100 × (P1\\* − P2) / P2 ≥ 10 이고 같은 seed 짝 차이의 CI95 하한 > 0. 다중 비교 보정 "
             "없음, 절대 ms 문턱 없음. 수치 조건 충족은 동등성·인과의 증명이 아니다.", ""]
    lines += ["## 2. 선택 (seed 1–3)", ""]
    for payload in REPORT_PAYLOADS:
        sel = value["selection"][payload]
        lines += [f"### {payload} B", "",
                  "| 조성 | 조성 최선 항목 | 정적 기준 ms |", "|---|---|---|"]
        for c in COMPOSITIONS:
            item = sel["p2_by_composition"][c]
            lines.append(f"| {c} | {names[item]} | {_ms(sel['static_reference_mean_us'][c])} |")
        lines += ["", "| 시나리오 | P1\\* 항목 | P1\\* 점수 % | P2 일정 (↩ = BE AIFSN 이어받기, 결정 66) |",
                  "|---|---|---|---|"]
        for s in SCENARIOS:
            p1 = sel["p1star_by_scenario"][s]
            sched = " → ".join(names[x] + (" ↩" if inh else "") for x, inh in
                               zip(sel["p2_schedule_by_scenario"][s], sel["p2_be_inherited_by_scenario"][s]))
            lines.append(f"| {s} | {names[p1]} | {100 * sel['p1star_scores'][s][p1]:.3f} | {sched} |")
        inherited = [r for r in value["p2_be_inheritance"] if str(r["payload"]) == payload]
        lines += ["", "결정 66 이어받기(BE 짝 X·X+BE5의 정적 seed 평균이 정확히 같은 구간 → 앞 구간 P2의 BE AIFSN): "
                  + ("; ".join(f"{r['scenario']} {r['phase']} {names[r['item']]}(앞 구간 {names[r['previous_item']]}, "
                               f"조성 최선 {names[r['composition_best']]} — "
                               f"{'바뀜' if r['changed'] else '같음'})" for r in inherited) or "없음") + "."]
        lines += ["", "P1\\* 점수(%, 작을수록 좋음 — seed마다 max 구간(구간 p95 / 정적 기준 − 1)의 평균):", "",
                  "| 항목 | " + " | ".join(SCENARIOS) + " |", "|---|" + "---|" * len(SCENARIOS)]
        for item in value["design"]["items"]:
            lines.append(f"| {names[item]} | " + " | ".join(f"{100 * sel['p1star_scores'][s][item]:.3f}"
                                                          for s in SCENARIOS) + " |")
        lines.append("")
    lines += ["## 3. 관문 — 평가 seed 19–23", ""]
    for payload in REPORT_PAYLOADS:
        scens = value["evaluation"][payload]
        role = "주판정" if payload == "160" else "보조"
        lines += [f"### {payload} B ({role})", "",
                  "| 시나리오 | 구간 | P1\\* ms | P2 ms | 짝차 P1\\*−P2 ms | 고정 손해율 % | P2 감소율 % | 수치 조건 |",
                  "|---|---|---|---|---|---|---|---|"]
        for s in SCENARIOS:
            block = scens[s]
            for label in phase_labels(s):
                g = block["phases"][label]["gate"]
                lines.append(f"| {s} | {label} | {_ci_ms(g['p1star_p95_us'])} | {_ci_ms(g['p2_p95_us'])} | "
                             f"{_ci_ms(g['paired_delta_us'])} | {_pct(g['relative_regret_pct'])} | "
                             f"{_pct(g['p2_reduction_pct'])} | {'충족' if g['gate_numeric_conditions_met'] else '미충족'} |")
        lines.append("")
        for s in SCENARIOS:
            block = scens[s]
            ident = "; ".join(f"{i['a']}·{i['b']} 일정 {'같음' if i['same_effective_schedule'] else '다름'}"
                              f"{', 지문 5 seed 모두 같음' if i['fingerprints_equal_all_seeds'] else ''}"
                              for i in block["identity"])
            sched = {pol: (" → ".join(names[x] for x in block["schedules"][pol]) if block["schedules"][pol] else "—")
                     for pol in EVAL_POLICIES}
            lines.append(f"- {s}: P1\\* {sched['P1star']}, P2 {sched['P2']}. 정책 동일성: {ident}.")
        lines.append("")
    lines += ["## 4. 정책별 구간 값 — 지연·BE 비용(결정 44·47)·DS-CTS(결정 35)", "",
              "BE 바이트 = BE 성공 모델 바이트(STA·AP, MB). 변화 % = P0 대비, **⚑ = 10 % 이상 감소**(결정 47). BE 시도 = BE TXOP "
              "**시도** 수(RTS로 시작, CTS 실패 포함 — 보고만). S3b 가운데 구간은 BE 신규 입력이 꺼진 구간이라 BE 값은 잔여 배출이다.", ""]
    for payload in REPORT_PAYLOADS:
        for s in SCENARIOS:
            block = value["evaluation"][payload][s]
            lines += [f"### {payload} B · {s}", "",
                      "| 구간 | 정책 | 항목 | p95 ms | Δ vs P2 ms | BE MB | BE 변화 % | BE 시도 | 시도 변화 % | DS-CTS 이벤트 | 수신 |",
                      "|---|---|---|---|---|---|---|---|---|---|---|"]
            for label in phase_labels(s):
                for pol in EVAL_POLICIES:
                    v = block["phases"][label]["policies"][pol]
                    flag = v["be_success_bytes_vs_p0"]
                    lines.append(
                        f"| {label} | {pol} | {v['item_name'] or '—'} | {_ci_ms(v['p95_us'])} | "
                        f"{_ci_ms(v['vs_p2']['paired_delta_us'])} | {_mb(v['be_success_bytes']['total'])} | "
                        f"{_pct(flag['relative_change_pct'])}{' ⚑' if flag['flag_decrease_10pct'] else ''} | "
                        f"{v['be_txop_attempts']['total']['mean']:.1f} | "
                        f"{_pct(v['be_txop_attempts_vs_p0']['relative_change_pct'])} | "
                        f"{v['ds_cts']['events']['mean']:.1f} | {v['ds_cts']['received_events']['mean']:.1f} |")
            for pol in EVAL_POLICIES:
                v = block["whole"][pol]
                flag = v["be_success_bytes_vs_p0"]
                lines.append(f"| [1 s, 끝) | {pol} | — | — | — | {_mb(v['be_success_bytes'])} | "
                             f"{_pct(flag['relative_change_pct'])}{' ⚑' if flag['flag_decrease_10pct'] else ''} | "
                             f"{v['be_txop_attempts']['mean']:.1f} | "
                             f"{_pct(v['be_txop_attempts_vs_p0']['relative_change_pct'])} | "
                             f"{v['ds_cts_events']['mean']:.1f} | {v['ds_cts_received_events']['mean']:.1f} |")
            lines.append("")
            reg = block["max_phase_regret_pct"]
            lines.append("- 구간 최대 손해율 %(대 P2, seed마다 최댓값의 평균): "
                         + ", ".join(f"{pol} {reg[pol]['mean']:+.2f}" for pol in EVAL_POLICIES))
            tr = block["transition_worst_vo_p95_us"]
            lines.append("- 전환 직후 2개 창 최악 STA p95 ms(관문과 분리한 보조 진단): "
                         + "; ".join(f"{pol} " + ", ".join(f"{int(b) // 1_000_000} s {_ci_ms(tr[pol][b])}"
                                                          for b in sorted(tr[pol], key=int))
                                     for pol in EVAL_POLICIES))
            if payload == "16000":
                gc = block["group_completion_p95_us"]
                lines.append("- 묶음 완료 지연 최악 STA p95 ms(실행 전체): "
                             + ", ".join(f"{pol} {_ci_ms(gc[pol])}" for pol in EVAL_POLICIES))
            lines.append("")
    flags = value["be_cost_flags"]
    lines += ["## 5. BE 비용 표시(결정 47) 모음", ""]
    if not flags:
        lines.append("BE 성공 바이트가 P0 대비 10 % 이상 줄어든 칸이 없다.")
    for f in flags:
        lines.append(f"- {f['payload']} B {f['scenario']} {f['phase']} {f['policy']}: {_pct(f['relative_change_pct'])} %"
                     f"{' (BE 꺼진 구간 — 잔여 배출)' if f['be_active'] is False else ''}")
    ident = value["be_free_identity"]
    lines += ["", "## 6. 점검", "",
              f"- BE 없는 정적 조성(vo12_be0)의 X 대 X+BE5 지문 동일성: {ident['checked']}쌍 중 "
              f"{'전부 같음' if ident['all_equal'] else str(len(ident['mismatches'])) + '쌍 다름'}"
              + ("(7항목 집합 — 해당 없음)" if not ident["checked"] else "") + ".",
              "- 선택 단계의 정적 기준·평가 단계의 전환 실행은 지표가 조금 다르다(결정 27b) — 선택 표의 점수는 독립 평가 결과가 아니다.",
              "- AGILE은 설정 단계에서 켜져 워밍업부터 AGILE로 돌고(F7), 다른 정책은 1 s 첫 결정부터 바뀐다.",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료에서 다시 계산해 맞댄다.", ""]
    return "\n".join(lines)


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다 — CSV·MD를 먼저, 두 파일의 SHA를 실은 JSON을 **마지막에**(한 벌 확정 표시)."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    _write_bytes_atomic(out / "items.csv", csv_body)
    _write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


def _check_crosscheck_report(cross, plan, records) -> dict:
    # 표준 타이밍 재실행(결정 129 D4 (나)): `rerun_chain.py skip-crosscheck`가 만든 이 계획의 생략 기록이면 이유·근거를
    # 요약에 싣는다. 다른 계획의 생략 기록·형식 오류는 ValueError.
    skipped = rc.crosscheck_skip(cross, plan_sha(plan))
    if skipped is not None:
        return dict(skipped, dir_b=None, interpreters_b=[])
    ids = list(plan["subsets"]["cpython-crosscheck"])
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != plan_sha(plan) or cross.get("expected") != ids
            or cross.get("shared") != ids or cross.get("missing") or cross.get("mismatched")):
        raise ValueError("crosscheck가 이 계획의 교차 확인 묶음 전부 PASS가 아니다")
    for c in cross["comparisons"]:
        if not c["equal"] or records[c["task_id"]]["result_sha"] != c["result_sha_a"]:
            raise ValueError(f"crosscheck 뒤 본실행 기록이 바뀜: {c['task_id']}")
    return dict(status=cross["status"], checked_utc=cross["checked_utc"], dir_b=cross["dir_b"],
                interpreters_b=sorted({c["interpreter_b"]["python_implementation"] for c in cross["comparisons"]}))


def summarize(plan_path, output, *, crosscheck_path, compat_path=None, eval_plan_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path)
    psha = plan_sha(plan)
    output = Path(output)
    compat_file = Path(compat_path) if compat_path else output / "compat.json"
    if not gate_passed(compat_file, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {compat_file}")
    compat = cs.read_json(compat_file)
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    eval_plan = load_eval_plan(ev_path, plan)
    ev_sha = eval_plan_sha(eval_plan)
    ids = plan["subsets"]["selection"] + plan["subsets"]["evaluation"]
    records = load_records(plan, output, ids, eval_plan=eval_plan)
    for c in compat["comparisons"]:
        if records[c["task_id"]]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {c['task_id']}")
    selection_records = {tid: records[tid]["result_sha"] for tid in plan["subsets"]["selection"]}
    if eval_plan_value(plan, select(plan, records), dict(sorted(selection_records.items()))) != eval_plan:
        raise ValueError("평가 계획이 지금 선택 기록에서 다시 계산한 선택과 다르다")
    cross = _check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    selection = eval_plan["selection"]
    evaluation = evaluation_tables(plan, records, selection)
    met = {str(p): {(s, label): ph["gate"]["gate_numeric_conditions_met"]
                    for s, block in evaluation[str(p)].items() for label, ph in block["phases"].items()}
           for p in PAYLOADS}
    be_active = {(s, label): ph["be_active"] for s, block in evaluation["160"].items()
                 for label, ph in block["phases"].items()}
    d29 = decision29_category(met, be_active)
    gain160 = bool(d29["met_160"])
    d53 = dict(gain_at_160=gain160, category=d29["category"],
               text=("160 B에서 관문 수치 조건을 충족한 구간이 있다(" + d29["category"] + "). 결정 53 해석대로 수치와 "
                     "함께 160 B 학습 여부를 저자에게 다시 묻는다(자동으로 학습하지 않음)."
                     + (" 결정 29 ①: 약한 통과는 RL 재학습 전 저자가 다시 확인한다." if d29["category"] == CATEGORY_WEAK else ""))
               if gain160 else
               "160 B에서 관문 수치 조건을 충족한 구간이 없다 — 결정 53의 '이득이 있으면 학습 고려' 조건이 서지 않는다"
               "(동등성 입증은 아니다).")
    flags = []
    for p, scens in evaluation.items():
        for s, block in scens.items():
            for label, ph in block["phases"].items():
                for pol, v in ph["policies"].items():
                    if v["be_success_bytes_vs_p0"]["flag_decrease_10pct"]:
                        flags.append(dict(payload=int(p), scenario=s, phase=label, policy=pol, be_active=ph["be_active"],
                                          relative_change_pct=v["be_success_bytes_vs_p0"]["relative_change_pct"]))
            for pol, v in block["whole"].items():
                if v["be_success_bytes_vs_p0"]["flag_decrease_10pct"]:
                    flags.append(dict(payload=int(p), scenario=s, phase="whole", policy=pol, be_active=None,
                                      relative_change_pct=v["be_success_bytes_vs_p0"]["relative_change_pct"]))
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, eval_plan_sha=ev_sha, draft=True,
        note="저자 검토 전 초안. 결정 53·55·60·66과 결정 28·29의 사전 등록 규칙 그대로 계산.",
        decisions=list(DECISIONS), interpreter=cs.interpreter(), design=plan["design"],
        provenance=dict(compat=dict(status=compat["status"], checked_utc=compat["checked_utc"],
                                    old_paths=compat.get("old_paths")),
                        crosscheck=cross, module_sha=cs.file_sha(Path(__file__).resolve()),
                        runner_matches_plan=cs.file_sha(Path(__file__).resolve())
                        == plan["source_sha"].get("experiments/s3_menu_v2.py")),
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
        selection=selection, p2_be_inheritance=p2_inheritance_rows(selection), evaluation=evaluation,
        decision29=d29, decision53=d53, be_cost_flags=flags,
        be_free_identity=be_free_identity(plan, records), rows=summary_rows(evaluation))
    out = Path(summary_dir or output / SUMMARY_DIR)
    return write_summary_set(out, value)


# ======================================================================
# audit — 원자료(JSON·RL 부가 파일)에서 다시 계산(시뮬레이터·summarize 계산 코드를 쓰지 않는다)
# ======================================================================
_A_T5 = 2.776


def _a_dumps(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def _a_sha(value) -> str:
    return hashlib.sha256(_a_dumps(value)).hexdigest()


def _a_pct(values, q=95.0):
    xs = sorted(values)
    if not xs:
        return float("nan")
    if len(xs) == 1:
        return float(xs[0])
    rank = q / 100.0 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    if lo == hi:
        return float(xs[int(rank)])
    return float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo))


def _a_worst(per_sta: dict):
    values = [_a_pct(v) for v in per_sta.values()]
    if not values or any(math.isnan(v) for v in values):
        return None
    return max(values)


def _a_ci5(xs):
    xs = list(xs)
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    h = _A_T5 * math.sqrt(var) / math.sqrt(n)
    return m, m - h, m + h


def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _a_p2_phases(d, ms, best) -> dict:
    """감사용 P2 일정(결정 66) — 선택 코드(`item_parts`·`item_label`·`p2_phase_schedule`)를 쓰지 않고 계획 설계 값만으로.

    ms[comp][item] = 정적 seed 평균, best[comp] = 조성 최선 항목. 반환 {시나리오: [(항목, 짝 동률, 이어받음) × 구간]}."""
    sfx = d["be5_label_suffix"]
    out = {}
    for sc in d["scenarios"]:
        seq = []
        for k, comp in enumerate(d["phase_compositions"][sc]):
            chosen = best[comp]
            plain = chosen[:-len(sfx)] if chosen.endswith(sfx) else chosen
            twin = plain + sfx
            tie = plain in ms[comp] and twin in ms[comp] and ms[comp][plain] == ms[comp][twin]
            if tie and k:
                chosen = twin if seq[-1][0].endswith(sfx) else plain
            seq.append((chosen, tie, bool(tie and k)))
        out[sc] = seq
    return out


def _a_phase_p95(rl, sta_ids, start, end):
    frag = rl["fragments"]
    per = {i: [] for i in sta_ids}
    for sid, enq, done in zip(frag["sta_id"], frag["enqueue_us"], frag["success_us"]):
        if sid in per and done >= 0 and start <= done < end:
            per[sid].append(done - enq)
    return _a_worst(per)


def audit(plan_path, output, *, crosscheck_path, compat_path=None, eval_plan_path=None, summary_path=None,
          report=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md를 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    output = Path(output)
    plan = json.loads(Path(plan_path).read_bytes())
    psha = _a_sha(plan)
    d = plan["design"]
    items = d["items"]
    tasks = plan["tasks"]
    n_items = len(items)
    counts = {}
    for t in tasks:
        counts[(t["stage"], t["kind"])] = counts.get((t["stage"], t["kind"]), 0) + 1
    want = {("selection", "static"): n_items * 3 * 2 * 3, ("selection", "transition"): n_items * 2 * 2 * 3,
            ("evaluation", "transition"): 2 * 2 * 5 * 5}
    if counts != want:
        note("plan", f"작업 수 {counts} != {want}")
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    ev = json.loads(ev_path.read_bytes())
    ev_sha = _a_sha(ev)
    if ev.get("plan_sha") != psha:
        note("eval_plan", "평가 계획의 계획 SHA가 다르다")
    summary_file = Path(summary_path or output / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    if summary.get("plan_sha") != psha or summary.get("eval_plan_sha") != ev_sha:
        note("summary", "요약의 계획·평가 계획 SHA가 다르다")
    # 1) 기록과 RL 부가 파일: SHA·계보, 구간 p95를 VO 조각 원기록에서 다시 계산
    res, shas = {}, {}
    ep_us, wu_us = d["episode_us"], d["warmup_us"]
    phase_us = ep_us // 3
    for t in tasks:
        tid = t["task_id"]
        path = output / "tasks" / f"{tid}.json"
        if not path.exists():
            note("missing", tid)
            continue
        rec = json.loads(path.read_bytes())
        r = rec["result"]
        if _a_sha(r) != rec["result_sha"] or rec["plan_sha"] != psha or rec["task"] != t or r.get("task") != t:
            note("record", f"{tid}: SHA·계획·task 불일치")
        if rec["runtime"].get("source_sha") != plan["source_sha"]:
            note("record", f"{tid}: 실행 소스 SHA가 계획과 다름")
        if t["stage"] == "evaluation":
            b = ev["bindings"].get(tid, {})
            if rec.get("binding") != dict(eval_plan_sha=ev_sha, policy=b.get("policy"), schedule=b.get("schedule")) \
                    or r.get("schedule") != b.get("schedule"):
                note("binding", f"{tid}: 평가 고정 일정 불일치")
        elif rec.get("binding") is not None:
            note("binding", f"{tid}: 선택 기록에 평가 고정이 있다")
        rl_path = output / rec["rl_series"]["path"]
        data = rl_path.read_bytes() if rl_path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != rec["rl_series"]["sha256"]:
            note("rl_series", f"{tid}: RL 부가 파일 SHA 불일치")
            continue
        rl = json.loads(gzip.decompress(data))
        if t["kind"] == "static":
            vo = d["compositions"][t["composition"]][0]
            got = _a_phase_p95(rl, range(1, vo + 1), wu_us, ep_us)
            if not _a_close(got, r["secondary"]["harness_worst_vo_p95_us"]):
                note("p95", f"{tid}: 정적 p95 {r['secondary']['harness_worst_vo_p95_us']} 대 원기록 {got}")
            res[tid] = dict(static=r["secondary"]["harness_worst_vo_p95_us"], fingerprint=r["fingerprint"])
        else:
            comps = d["phase_compositions"][t["scenario"]]
            values = []
            for k, comp in enumerate(comps):
                vo = d["compositions"][comp][0]
                start = wu_us if k == 0 else k * phase_us
                got = _a_phase_p95(rl, range(1, vo + 1), start, (k + 1) * phase_us)
                ph = r["phases"][k]
                if not _a_close(got, ph["worst_vo_p95_us"]) or \
                        not _a_close(got, r["phase_kpi"][ph["label"]]["worst_vo_p95_us"]):
                    note("p95", f"{tid}: 구간 {k} p95 {ph['worst_vo_p95_us']} 대 원기록 {got}")
                ev_be = r["phase_events"][ph["label"]]["be"]
                if ph["be_success_bytes"]["total"] != ev_be["sta"]["model_success_bytes"] + ev_be["ap"]["model_success_bytes"] \
                        or ph["be_txop_attempts"]["total"] != r["phase_kpi"][ph["label"]]["be_txops"]:
                    note("phase", f"{tid}: 구간 {k} BE 요약 ≠ 원 계측")
                values.append(got)
            for k in (1, 2):
                vo = d["compositions"][comps[k]][0]
                b0 = k * phase_us
                got = _a_phase_p95(rl, range(1, vo + 1), b0, b0 + 2 * d["window_us"])
                if not _a_close(got, r["transition_worst_vo_p95_us"][str(b0)]):
                    note("transition", f"{tid}: 전환 {b0} p95 불일치")
            res[tid] = dict(phases=values, result=r)
        shas[tid] = rec["result_sha"]
    if {x["task_id"]: x["result_sha"] for x in summary.get("records", [])} != shas:
        note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
    by = {}
    for t in tasks:
        if t["task_id"] in res:
            by[(t["stage"], t["kind"], t["payload"], t.get("composition") or t["scenario"], t.get("item") or t["policy"],
                t["seed"])] = res[t["task_id"]]
    try:
        # 2) 선택 다시 계산(다른 코드)
        mine_sel = {}
        for p in d["payloads"]:
            ms, p2, refs = {}, {}, {}
            for c in d["compositions"]:
                ms[c] = {i: sum(by[("selection", "static", p, c, i, s)]["static"] for s in (1, 2, 3)) / 3 for i in items}
                best = items[0]
                for i in items[1:]:
                    if ms[c][i] < ms[c][best]:
                        best = i
                p2[c], refs[c] = best, ms[c][best]
            p1, scores = {}, {}
            for sc in d["scenarios"]:
                scores[sc] = {}
                for i in items:
                    per_seed = []
                    for s in (1, 2, 3):
                        ph = by[("selection", "transition", p, sc, i, s)]["phases"]
                        per_seed.append(max(v / refs[c] - 1 for v, c in zip(ph, d["phase_compositions"][sc])))
                    scores[sc][i] = sum(per_seed) / 3
                best = items[0]
                for i in items[1:]:
                    if scores[sc][i] < scores[sc][best]:
                        best = i
                p1[sc] = best
            phases66 = _a_p2_phases(d, ms, p2)
            sched = {sc: [x[0] for x in v] for sc, v in phases66.items()}
            tied = {sc: [x[1] for x in v] for sc, v in phases66.items()}
            inherited = {sc: [x[2] for x in v] for sc, v in phases66.items()}
            mine_sel[str(p)] = dict(p2=p2, refs=refs, p1=p1, scores=scores, p2_schedule=sched, p2_tied=tied,
                                    p2_inherited=inherited)
            for name, sel in (("eval_plan", ev["selection"][str(p)]), ("summary", summary["selection"][str(p)])):
                if sel["p2_by_composition"] != p2 or sel["p1star_by_scenario"] != p1:
                    note("selection", f"{name} {p}: P2 {sel['p2_by_composition']} P1* {sel['p1star_by_scenario']} 대 "
                                      f"감사 {p2} {p1}")
                if (sel["p2_schedule_by_scenario"] != sched or sel["p2_be_pair_tied_by_scenario"] != tied
                        or sel["p2_be_inherited_by_scenario"] != inherited):
                    note("selection", f"{name} {p}: P2 일정 {sel['p2_schedule_by_scenario']} 이어받음 "
                                      f"{sel['p2_be_inherited_by_scenario']} 대 감사 {sched} {inherited} (결정 66)")
                for c in refs:
                    if not _a_close(sel["static_reference_mean_us"][c], refs[c]):
                        note("selection", f"{name} {p} {c}: 정적 기준 불일치")
                for sc in scores:
                    for i in items:
                        if not _a_close(sel["p1star_scores"][sc][i], scores[sc][i]):
                            note("selection", f"{name} {p} {sc} {i}: P1* 점수 불일치")
        # 3) 일정 고정
        for t in tasks:
            if t["stage"] != "evaluation":
                continue
            m = mine_sel[str(t["payload"])]
            sched = ([m["p1"][t["scenario"]]] * 3 if t["policy"] == "P1star" else
                     list(m["p2_schedule"][t["scenario"]]) if t["policy"] == "P2" else None)
            if ev["bindings"][t["task_id"]] != dict(policy=t["policy"], schedule=sched):
                note("binding", f"{t['task_id']}: 평가 계획의 일정 ≠ 감사 선택")
        # 결정 66 이어받기 표시 모음(summary.json의 p2_be_inheritance) — 감사 선택에서 다시 만든다
        mine_inh = []
        for p in d["payloads"]:
            m = mine_sel[str(p)]
            for sc in d["scenarios"]:
                comps = d["phase_compositions"][sc]
                for k, comp in enumerate(comps):
                    if not m["p2_inherited"][sc][k]:
                        continue
                    lab = m["p2_schedule"][sc][k]
                    mine_inh.append(dict(
                        payload=p, scenario=sc, phase=f"p{k + 1}-vo{d['compositions'][comp][0]}-be{d['compositions'][comp][1]}",
                        composition=comp, item=lab,
                        be_aifsn=d["be_aifsn_handle"] if lab.endswith(d["be5_label_suffix"]) else d["default_edca_aifsn"]["BE"],
                        previous_item=m["p2_schedule"][sc][k - 1], composition_best=m["p2"][comp],
                        changed=lab != m["p2"][comp]))
        if summary.get("p2_be_inheritance") != mine_inh:
            note("selection", f"요약의 BE AIFSN 이어받기 모음 {summary.get('p2_be_inheritance')} 대 감사 {mine_inh} (결정 66)")
        # 4) 평가 다시 계산
        hits = {"160": [], "16000": []}
        mine_flags = set()
        csv_expect = {}

        def same_ci(est, values):
            """요약의 CI 한 칸(평균·하한·상한)이 감사가 같은 seed 값에서 다시 낸 CI와 같은가."""
            m_, lo_, hi_ = _a_ci5(values)
            return est is not None and all(_a_close(est[k_], x_) for k_, x_ in
                                           (("mean", m_), ("ci95_low", lo_), ("ci95_high", hi_)))

        for p in d["payloads"]:
            for sc in d["scenarios"]:
                block = summary["evaluation"][str(p)][sc]
                rows = {pol: [by[("evaluation", "transition", p, sc, pol, s)]["result"] for s in d["evaluation_seeds"]]
                        for pol in d["evaluation_policies"]}
                # 일정: 평가 계획(위 3)에서 감사 선택과 맞댄 것)의 일정이 요약의 정책별 일정과 같아야 한다
                sched_of = {}
                for pol in d["evaluation_policies"]:
                    found = {_a_sha(ev["bindings"][t["task_id"]]["schedule"]) for t in tasks
                             if t["stage"] == "evaluation" and (t["payload"], t["scenario"], t["policy"]) == (p, sc, pol)}
                    one = [ev["bindings"][t["task_id"]]["schedule"] for t in tasks if t["stage"] == "evaluation"
                           and (t["payload"], t["scenario"], t["policy"]) == (p, sc, pol)][0]
                    sched_of[pol] = one
                    if len(found) != 1 or block["schedules"][pol] != one:
                        note("schedule", f"{p} {sc} {pol}: 요약 일정 {block['schedules'][pol]} 대 평가 계획 {one}")
                # 결정 27 종합 지표(구간 최대 손해율)·구간 평균 손해율, 전환 직후 2창 집계 — 다른 코드로
                for pol in d["evaluation_policies"]:
                    per_seed = [[100 * (r["phases"][k]["worst_vo_p95_us"] / q["phases"][k]["worst_vo_p95_us"] - 1)
                                 for k in range(3)] for r, q in zip(rows[pol], rows["P2"])]
                    if not same_ci(block["max_phase_regret_pct"][pol], [max(x) for x in per_seed]) or \
                            not same_ci(block["mean_phase_regret_pct"][pol], [sum(x) / 3 for x in per_seed]):
                        note("regret", f"{p} {sc} {pol}: 구간 최대·평균 손해율")
                    tr = block["transition_worst_vo_p95_us"][pol]
                    if sorted(tr, key=int) != [str(k * phase_us) for k in (1, 2)]:
                        note("transition", f"{p} {sc} {pol}: 전환 경계 {sorted(tr)}")
                    for b0 in tr:
                        vals = [r["transition_worst_vo_p95_us"].get(b0) for r in rows[pol]]
                        if (tr[b0] is None) != any(x is None for x in vals) or \
                                (tr[b0] is not None and not same_ci(tr[b0], vals)):
                            note("transition", f"{p} {sc} {pol} {b0}: 전환 2창 집계")
                for k, comp in enumerate(d["phase_compositions"][sc]):
                    label = rows["P2"][0]["phases"][k]["label"]
                    ph = block["phases"][label]
                    v = {pol: [r["phases"][k]["worst_vo_p95_us"] for r in rows[pol]] for pol in rows}
                    b = {pol: [r["phases"][k]["be_success_bytes"]["total"] for r in rows[pol]] for pol in rows}
                    m1, lo, hi = _a_ci5([x - y for x, y in zip(v["P1star"], v["P2"])])
                    base = sum(v["P2"]) / 5
                    rel = None if base == 0 else 100 * (sum(v["P1star"]) / 5 - base) / base
                    met = rel is not None and rel >= 10 and lo > 0
                    g = ph["gate"]
                    if (g["gate_numeric_conditions_met"] != met or not _a_close(g["paired_delta_us"]["ci95_low"], lo)
                            or not _a_close(g["relative_regret_pct"], rel)
                            or not same_ci(g["paired_delta_us"], [x - y for x, y in zip(v["P1star"], v["P2"])])
                            or not same_ci(g["p1star_p95_us"], v["P1star"]) or not same_ci(g["p2_p95_us"], v["P2"])):
                        note("gate", f"{p} {sc} {label}: 요약 {g['gate_numeric_conditions_met']} 대 감사 {met}")
                    if met:
                        hits[str(p)].append((sc, label, d["compositions"][comp][1] > 0))
                    p0b = sum(b["P0"]) / 5
                    for pol in d["evaluation_policies"]:
                        sv = ph["policies"][pol]
                        mean_v = sum(v[pol]) / 5
                        pc = _a_ci5(v[pol])
                        if not same_ci(sv["p95_us"], v[pol]) or sv["p95_seed_values"] != v[pol]:
                            note("eval", f"{p} {sc} {label} {pol}: p95 평균·CI·seed 값")
                        dm = _a_ci5([x - y for x, y in zip(v[pol], v["P2"])])
                        if not same_ci(sv["vs_p2"]["paired_delta_us"], [x - y for x, y in zip(v[pol], v["P2"])]):
                            note("eval", f"{p} {sc} {label} {pol}: P2 대비 차이")
                        lab = None if sched_of[pol] is None else sched_of[pol][k]
                        name = None if lab is None else d["item_names"][lab]
                        be_a = (None if lab is None else d["be_aifsn_handle"] if lab.endswith(d["be5_label_suffix"])
                                else d["default_edca_aifsn"]["BE"])
                        if sv["item"] != lab or sv["item_name"] != name:
                            note("eval", f"{p} {sc} {label} {pol}: 항목 {sv['item']} 대 일정 {lab}")
                        brel = None if p0b == 0 else 100 * (sum(b[pol]) / 5 - p0b) / p0b
                        flag = brel is not None and brel <= -10
                        if sv["be_success_bytes_vs_p0"]["flag_decrease_10pct"] != flag or \
                                not _a_close(sv["be_success_bytes_vs_p0"]["relative_change_pct"], brel):
                            note("be", f"{p} {sc} {label} {pol}: BE 표시 {sv['be_success_bytes_vs_p0']} 대 감사 {brel}")
                        if flag:
                            mine_flags.add((p, sc, label, pol))
                        csv_expect[(str(p), sc, label, pol)] = dict(
                            p95=mean_v, p95_lo=pc[1], p95_hi=pc[2], seeds=v[pol], delta=dm[0], delta_lo=dm[1],
                            delta_hi=dm[2], brel=brel, flag=flag, gate=met if pol == "P1star" else None, item=name,
                            be_aifsn=be_a)
                wb = {pol: [r["whole"]["be_success_bytes"]["total"] for r in rows[pol]] for pol in rows}
                p0w = sum(wb["P0"]) / 5
                for pol in d["evaluation_policies"]:
                    if sum(r["phases"][k]["be_success_bytes"]["total"] for r in rows[pol][:1] for k in range(3)) != \
                            rows[pol][0]["whole"]["be_success_bytes"]["total"]:
                        note("be", f"{p} {sc} {pol}: 구간 합 ≠ 전체")
                    brel = None if p0w == 0 else 100 * (sum(wb[pol]) / 5 - p0w) / p0w
                    flag = brel is not None and brel <= -10
                    if block["whole"][pol]["be_success_bytes_vs_p0"]["flag_decrease_10pct"] != flag:
                        note("be", f"{p} {sc} whole {pol}: BE 표시")
                    if flag:
                        mine_flags.add((p, sc, "whole", pol))
                    csv_expect[(str(p), sc, "whole", pol)] = dict(
                        p95=None, p95_lo=None, p95_hi=None, seeds=[None] * 5, delta=None, delta_lo=None, delta_hi=None,
                        brel=brel, flag=flag, gate=None, item=None, be_aifsn=None)
        summary_flags = {(f["payload"], f["scenario"], f["phase"], f["policy"]) for f in summary["be_cost_flags"]}
        if summary_flags != mine_flags:
            note("be", f"BE 표시 모음 불일치: 요약만 {sorted(summary_flags - mine_flags)}, 감사만 {sorted(mine_flags - summary_flags)}")
        # 결정 29 보고 이름 — 다른 코드
        if hits["160"]:
            cat = "통과" if any(be for _, _, be in hits["160"]) else "약한 통과"
        elif hits["16000"]:
            cat = "주판정 불통과, 큰 크기 통과"
        else:
            cat = "불통과"
        if summary["decision29"]["category"] != cat or summary["decision53"]["gain_at_160"] != bool(hits["160"]):
            note("decision29", f"요약 {summary['decision29']['category']} 대 감사 {cat}")
        # BE 없는 조성 동일성
        mism = 0
        for i in items:
            if not i.endswith(d["be5_label_suffix"]):
                continue
            base_item = i[:-len(d["be5_label_suffix"])]
            for p in d["payloads"]:
                for s in (1, 2, 3):
                    if by[("selection", "static", p, "vo12_be0", i, s)]["fingerprint"] != \
                            by[("selection", "static", p, "vo12_be0", base_item, s)]["fingerprint"]:
                        mism += 1
        if len(summary["be_free_identity"]["mismatches"]) != mism:
            note("be_identity", f"요약 {len(summary['be_free_identity']['mismatches'])} 대 감사 {mism}")
        # 5) 동반 파일: SHA, 그리고 CSV 수치 칸을 감사 값과 맞댄다
        comp_sha = summary.get("companion_sha256", {})
        texts = {}
        for name in ("items.csv", "summary.md"):
            fp = summary_file.parent / name
            data = fp.read_bytes() if fp.is_file() else b""
            texts[name] = data
            if hashlib.sha256(data).hexdigest() != comp_sha.get(name):
                note("companion", f"{name}: SHA가 summary.json의 기록과 다르다")
        body = dict(summary)
        body.pop("companion_sha256", None)
        if texts["summary.md"] != markdown(body).encode("utf-8") or texts["items.csv"] != csv_text(body["rows"]).encode("utf-8"):
            note("companion", "items.csv·summary.md가 summary.json에서 다시 만든 것과 다르다")
        seen = set()
        for row in csv.DictReader(io.StringIO(texts["items.csv"].decode("utf-8"))):
            key = (row["payload"], row["scenario"], row["phase"], row["policy"])
            if key in seen:
                note("csv", f"같은 행이 둘: {key}")
            seen.add(key)
            exp = csv_expect.get(key)
            if exp is None:
                note("csv", f"감사가 모르는 행: {key}")
                continue

            def num(x):
                return None if x == "" else float(x)

            numeric = [("p95_mean_us", exp["p95"]), ("p95_ci95_low_us", exp["p95_lo"]), ("p95_ci95_high_us", exp["p95_hi"]),
                       ("delta_vs_p2_mean_us", exp["delta"]), ("delta_vs_p2_ci95_low_us", exp["delta_lo"]),
                       ("delta_vs_p2_ci95_high_us", exp["delta_hi"]), ("be_bytes_vs_p0_pct", exp["brel"])]
            numeric += [(f"p95_seed{s}_us", x) for s, x in zip(d["evaluation_seeds"], exp["seeds"])]
            if any(not _a_close(num(row[col]), want) for col, want in numeric) \
                    or row["be_bytes_flag_decrease_10pct"] != ("true" if exp["flag"] else "false") \
                    or row["gate_met"] != ("" if exp["gate"] is None else "true" if exp["gate"] else "false") \
                    or row["item"] != ("" if exp["item"] is None else exp["item"]) \
                    or row["be_aifsn"] != ("" if exp["be_aifsn"] is None else str(exp["be_aifsn"])):
                note("csv", f"{key}: CSV 칸이 감사 값과 다르다")
        if seen != set(csv_expect):
            note("csv", f"CSV 행 집합 불일치(빠짐 {len(set(csv_expect) - seen)})")
    except KeyError as exc:
        note("missing_value", repr(exc))
    # 6) 관문·교차 확인 보고
    compat = json.loads((Path(compat_path) if compat_path else output / "compat.json").read_bytes())
    if compat.get("status") != "PASS" or compat.get("plan_sha") != psha or \
            sorted(c["task_id"] for c in compat["comparisons"] if c["equal"]) != sorted(plan["subsets"]["gate"]):
        note("compat", "관문 보고가 이 계획의 PASS가 아니다")
    else:
        for c in compat["comparisons"]:
            if shas.get(c["task_id"]) != c["new_result_sha"]:
                note("compat", f"{c['task_id']}: 관문 뒤 기록이 바뀜")
    cross = json.loads(Path(crosscheck_path).read_bytes())
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != psha or
            cross.get("shared") != plan["subsets"]["cpython-crosscheck"]) and not rc.is_crosscheck_skip(cross, psha):
        note("crosscheck", "교차 확인 보고가 이 계획의 PASS(또는 이 계획의 생략 기록)가 아니다")
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, eval_plan_sha=ev_sha, status=status,
                 audited_utc=cs.utc_now(), interpreter=cs.interpreter(), findings=findings,
                 recomputed=dict(selection=locals().get("mine_sel"), decision29=locals().get("cat")))
    cs.atomic_json(report or summary_file.parent / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 53·55·60·66 메뉴 v2 S3 상한 러너")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--item-set", choices=sorted(ITEM_SETS), default=DEFAULT_ITEM_SET,
                   help=f"항목 집합(기본 {DEFAULT_ITEM_SET} = 메뉴 v3 × BE AIFSN 12항목, 결정 135 ①; "
                        "menu_v2_be = 13 µs 14항목 재현, 결정 60)")
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group(required=True)
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID")
    picked.add_argument("--subset", help="계획의 묶음(gate, selection, evaluation, cpython-crosscheck, ...)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
    r.add_argument("--eval-plan", type=Path, help="고정 평가 계획(기본 <output>/eval_plan.json)")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    c = sub.add_parser("compat", help="관문 작업을 결정 32·1단계 기록과 대조(CPython)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    c.add_argument("--d32-static", required=True, type=Path,
                   help="결정 32 static_reference.json 또는 그것을 담은 plan.json (읽기만)")
    c.add_argument("--d32-selection", required=True, type=Path,
                   help="결정 32 selection 폴더(tasks/selection-NNN.json이 있는 곳, 읽기만)")
    c.add_argument("--s1-selection", required=True, type=Path,
                   help="1단계 160 B selection 폴더(S3a__M4__1.json·vo4_be12__M4__1.json, 읽기만)")
    c.add_argument("--report", type=Path)
    f = sub.add_parser("freeze", help="선택 기록 → P1*·P2 → 평가 계획 고정(CPython)")
    f.add_argument("--plan", required=True, type=Path)
    f.add_argument("--output", required=True, type=Path)
    f.add_argument("--compat", type=Path)
    f.add_argument("--eval-plan", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path, help="본실행(PyPy) 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    x.add_argument("--eval-plan", type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--crosscheck", required=True, type=Path, help="crosscheck 보고(PASS여야 함)")
        s.add_argument("--compat", type=Path)
        s.add_argument("--eval-plan", type=Path)
        if name == "summarize":
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, args.item_set)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat,
                                   eval_plan_path=args.eval_plan), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.d32_static, args.d32_selection, args.s1_selection,
                                 args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "freeze":
        value = freeze(args.plan, args.output, compat_path=args.compat, eval_plan_path=args.eval_plan)
        print(json.dumps(dict(eval_plan_sha=eval_plan_sha(value), selection={
            p: dict(composition_best=v["p2_by_composition"], p2_schedule=v["p2_schedule_by_scenario"],
                    p2_be_inherited=v["p2_be_inherited_by_scenario"], p1star=v["p1star_by_scenario"])
            for p, v in value["selection"].items()}),
            ensure_ascii=False))
        return 0
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report, args.eval_plan)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                          eval_plan_path=args.eval_plan, summary_dir=args.summary_dir)
        print(json.dumps(dict(decision29=value["decision29"]["category"], gain_at_160=value["decision53"]["gain_at_160"],
                              be_flags=len(value["be_cost_flags"])), ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                        eval_plan_path=args.eval_plan, summary_path=args.summary, report=args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
