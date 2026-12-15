"""결정 60 — 메뉴 v2 7항목 × 일반 EDCA BE AIFSN 5 정적 측정 러너.

무엇을 하나
-----------
결정 60(2026-11-05, RL 행동 = 메뉴 v2 항목 × BE AIFSN {3, 5}, K = 14)의 첫 단계다. 메뉴 v2 7항목(M1·M2·M3·M4·M6·M7·M8,
결정 45·46) 각각에 일반 EDCA BE AIFSN 5를 더한 항목을 선별(`cwds_screen.py`)과 같은 조건 9개 × seed 1–3에서 정적으로 잰다.
표기는 `<항목 표기>_be5`(예: `a2_cw7-7_ds2_p1_q2_be5`), 보고 이름은 `M1+BE5`. BE AIFSN 3 쪽(메뉴 v2 항목 그대로)은 새로
돌리지 않고 선별 기록을 읽는다.

- **본실험 189회** = 7항목 × 조건 9 × seed 1–3. 결정 60 행은 "9조건 × seed 1–3 = 63회"라고 적었는데 63 = 7 × 9다(seed를
  곱하면 189). 이 러너는 적힌 설계(7항목 × 조건 9 × seed 1–3, 같은 seed 짝 CI95에 seed 3개가 필요)를 따르고 횟수 차이는
  결정 대기로 보고한다.
- **관문 묶음 `gate` 5회**(계획 순서 맨 앞, `compat` 전에 돌릴 수 있는 것 전부):
  - **재실행 2(판정, 묶음 `replay`)**: 후속 러너의 선별 재실행과 같은 두 선별 작업(M1 16000B-vo12_be12-spread seed 1,
    M2 160B-vo12_be12-native seed 1)을 **이 러너의 적용 경로**(아래 범위 지정 행동)로 BE AIFSN **3**을 걸어 다시 돌린다
    (표기 `_be3`, 관문 전용). 선별 기록과 결과·RL 부가 파일이 정확히 같아야 한다 — 실행 식별(`task`·`item`·`mode`·`policy`)과
    행동 기술(`applied_actions`, 범위 지정 대 ParamAction)·확인 요약(`params_check`)만 다르고, 그 둘도 모양을 따로 확인한다.
    같으면 (1) 범위 지정 행동으로 EDCA AIFSN을 다시 거는 것 자체는 궤적을 바꾸지 않고(`Simulator.apply_params` 규칙 3 — 난수를
    뽑지 않고 백오프·CW를 건드리지 않는다) (2) 선별 뒤 시뮬레이터·측정이 바뀌지 않았다. 따라서 `_be5`와 선별 항목의 차이는
    BE AIFSN 값에서만 온다(차이의 정의일 뿐, 기전을 말하지 않는다).
  - **B-BE5 참고 3(판정 안 함, 묶음 `b-be5-reference`)**: 본실험 작업 `M4+BE5` 16000B-vo4_be12-burst seed 1–3을 앞당겨
    돌린 것이다(따로 더 돌리지 않는다). 후속 러너의 B-BE5 기록(결정 48)과 서술적으로 비교한다. 측정 구간의 실효 값은 같다
    (EDCA VO 2·BE 5 STA·AP, P-EDCA = M4, 실효 DS-CTS 슬롯 base 2). 그러나 B-BE5는 워밍업이 AGILE LOW이고 DS-CTS 호환 플래그가
    켜져 있어(base는 2로 같음) 같을 필요가 없다 — 차이만 적고 관문 판정에 쓰지 않는다.
- `run`은 관문 `compat` PASS 보고(재실행 2 일치) 없이는 `gate` 밖 작업을 배정하지 않는다(후속 러너와 같은 규칙).

적용 — 선별의 비AGILE 항목과 같은 시점, 값 하나만 더
--------------------------------------------------
- 워밍업 [0, 1 s): 기본 설정(= 선별 비AGILE 항목·M4 값). 설정 단계에는 아무것도 넣지 않는다(`cwds_screen.build_scenario`
  그대로, AGILE 아님).
- 1 s 첫 결정에 **범위 지정 행동 하나**: BSS 범위 `ParamAction(pedca=항목의 P-EDCA 여섯 필드, edca={"aifsn": {"BE": 5}})`
  + AP STA 범위 `ParamAction(edca={"aifsn": {"BE": 5}})`. AP는 `ap_edca`(1144r1 AP CW 15/63)를 자기 뷰로 쓰므로 BSS EDCA
  행동이 닿지 않는다(GUIDE §5d 우선순위 규칙) — 후속 러너 B 항목과 같은 이유로 STA 범위로 따로 준다. VO AIFSN 2와 나머지
  EDCA 값(VI·BK AIFSN, CWmin·CWmax, TXOP limit, MSDU lifetime)은 건드리지 않는다(부분 갱신, `ParamAction` 독스트링).
- 값의 근거: BE AIFSN 5 = AGILE 논문 Table 2(`AgileMode` HIGH·LOW의 BE, `cwds_screen.AGILE_EXPECTED`), 기본 BE 3·VO 2 =
  AGILE OFF 표(`cwds_followup.EDCA_OFF_AIFSN`). 둘 다 §9.4.2.27 인코딩 안이다(non-AP STA AIFSN ≥ 2 — §10.23.2.4,
  4비트 서브필드 ≤ 15 — `ParamAction._encoding_problems`). 표준의 EDCA 갱신은 즉시 적용이 아니므로(REVmf §10.2.3.2)
  결정 38의 즉시 적용 학술 가정을 BE AIFSN에도 확장한다(결정 60 행).
- 실행마다 확인(아니면 그 실행은 실패로 기록): 거부 0, 1 s에 계획한 행동 하나, 측정 구간 **모든 창**에서 BSS EDCA AIFSN
  전체(VO·VI·BE·BK) = 설정 값에서 BE만 바뀐 값, BSS P-EDCA 여섯 필드 = 항목 값(dsr_min 0), BSS CW·TXOP·수명 = 설정 값,
  AP 자기 뷰의 AIFSN 전체 = `ap_edca`에서 BE만 바뀐 값, AP CW·TXOP·수명 = `ap_edca`, AP 말고 자기 뷰를 가진 STA 없음.
  설정 단계(= 워밍업) = 기본값(EDCA VO 2/BE 3 STA·AP, P-EDCA = M4, 호환 플래그 꺼짐). 끝 시점의 모든 노드 EDCA AIFSN VO·BE,
  non-AP STA의 P-EDCA·호환 플래그, 활성 VO STA의 P-EDCA 멤버십.

측정 — 선별과 같다
------------------
에피소드 18 s, 워밍업 1 s, 측정 17 s. 주 지표 = 최악 VO STA 조각 p95(16000 B는 실험 E·F 코호트, 160 B는 하네스 구간 KPI),
BE 성공 모델 바이트(결정 44), BE TXOP 시도 수(보고만), DS-CTS 수신 이벤트(결정 35), `rl_series` 부가 파일(오프라인 RL 자료).
`cwds_screen.measure`의 **코드 객체를 그대로** 쓰고 전역 이름 셋(`_policy_spec`·`_check_params`·`is_standard_item`)만 이 모듈의
함수로 묶는다(`_MEASURE_BE`, 후속 러너 B 계열과 같은 방식). 시나리오는 선별 빌더 그대로다. 실행기(`run_tasks`·`execute_task`)와
`crosscheck`도 후속 러너의 코드 객체를 그대로 쓰고 계획·관문·측정 이름만 이 모듈 것으로 묶는다 — 실행 규칙(계획 SHA·소스 SHA
고정, 재개, 실패 기록, `STOP`, `status.json`, 잠금, RL 부가 파일, 관문 강제)이 갈라질 수 없다. 기존 실험 파일은 바꾸지 않는다.

BE AIFSN 3 쪽 기록(선별, 읽기만)
-------------------------------
조건마다 메뉴 v2 7항목의 seed 1–3 값은 선별 결과 폴더의 기록에서 읽는다(`cwds_followup.Screen` — 본실험·보충 기록).
- 16000 B M3만 선별 새 기록이 없다(선별도 실험 E·F 요약을 재사용했다 — `cwds_screen.build_table`). 그 값은 E·F `summary.json`
  (CLI 인자)에서 선별과 같은 함수(`load_ef_summary`·`ef_be_success_bytes`·`ef_be_txops`)로 읽고, 선별 compat 보고의
  재사용 출처 SHA(E·F 파일·기록 결과 SHA)와 summary45의 `item_sources`(task id·지문)·`table`(seed 값)이 같은지 확인한다.
  E·F 기록에는 DS-CTS 수신 이벤트가 없다(결정 35 계측 이전) — 그 칸은 비운다.
- 160 B M3·M7은 선별 보충 묶음(`be-bytes-160`) 기록이다(지문·주 지표가 재사용 S3 기록과 같음을 선별이 확인).
- 선별에서 읽은 값은 summary45 `table`의 seed 값과 같아야 한다(`cwds_followup._screen_series`).

통계·보고(CPython만, 결정 42) — 인과를 말하지 않는다
---------------------------------------------------
조건·항목마다:
- **항목+BE5 − 항목(BE AIFSN 3)**: 같은 seed 짝 차이·CI95(`cwds_screen.paired_ci`, Student t df 2), 이득 % = (기준 − 항목) /
  기준 × 100, BE 성공 바이트 비(평균 비, seed별 비)와 같은 seed 짝 BE 바이트 차이의 CI95. BE TXOP 시도·DS-CTS 이벤트(보고만).
- **항목+BE5 대 그 조건의 메뉴 v2 최선**(선별 `summary45/summary.json`의 `rule45.final_menu_best[c]`, BE AIFSN 3): 같은 통계.
- **14항목(메뉴 v2 ∪ BE5) 중 최선** — 주 지표 seed 평균 순서와 최선(같으면 정해 둔 항목 순서), 서술만. 선택 규칙은 없다
  (결정 60으로 K = 14에 모두 들어간다). 최선이 메뉴 v2 최선과 다르면 그 차이 한 줄(같은 통계)을 싣는다.

명령
----
`plan` → `run --subset gate` → `compat` → `run`(나머지) → `run --subset cpython-crosscheck`(CPython, 다른 폴더) →
`crosscheck` → `summarize` → `audit`. 정확한 명령은 experiments/README.md "BE AIFSN 5 정적 측정 (결정 60)". `run`은 PyPy에서도
돈다. `compat`·`crosscheck`·`summarize`·`audit`는 CPython에서만 돈다. 선별·후속·E·F 기록은 CLI 인자로 받고 **읽기만** 한다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`cwds_followup`(둘 다 표준 라이브러리만)만 import한다.

메뉴 v3 (결정 135 ①, 2026-11-23): 위의 7항목·189회는 메뉴 v2(13 µs) 판이다. 새 계획의 기본은 `plan --menu v3` — 메뉴 v3 6항목(M1 = M8 + CWds 2, M2 없음)
× 조건 9 × seed 1–3 = 162회 + 관문 재실행 2(후속 러너 메뉴 v3 판의 선별 재실행과 같은 두 작업). 설계에 `menu`·`menu_v3`, 선별 summary45의 메뉴와
대조한다(`with_gaps`).
"""
from __future__ import annotations

import argparse
import csv
import functools
import hashlib
import io
import json
import math
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_followup as cf  # noqa: E402  (후속 러너 — 읽기·호출만)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

#: 완료 기록 형식 — `cwds_screen.validate_completion`·`load_records`를 그대로 쓰므로 같은 값이어야 한다.
FORMAT = cs.FORMAT
EXPERIMENT = "cwds_be5"
#: 이 러너가 구현하는 저자 결정(DECISIONS.md 60, 2026-11-05). 맥락: 측정·관문·메뉴 v2·B-BE5·워밍업.
DECISIONS = ["60"]
CONTEXT_DECISIONS = ["35", "42", "44", "45", "46", "48", "50"]
SEEDS = cs.SEEDS
EPISODE_US = cs.EPISODE_US
WARMUP_US = cs.WARMUP_US
#: 측정 구간 길이 [1 s, 18 s) — BE 처리율(Mbps) 환산용.
MEASURE_US = EPISODE_US - WARMUP_US
#: 단일 BSS의 BSS id·AP 노드 id. 실행마다 `captured["ap_ids"] == [AP_ID]`를 확인한다.
BSS_ID = 0
AP_ID = cf.AP_ID
#: AGILE OFF 표 = 기본 설정의 EDCA AIFSN(STA·AP): VO 2, BE 3.
EDCA_DEFAULT_AIFSN = dict(cf.EDCA_OFF_AIFSN)
BE_AIFSN_DEFAULT = EDCA_DEFAULT_AIFSN["BE"]
#: 결정 60의 BE AIFSN 5 — AGILE 논문 Table 2(HIGH·LOW 모두 BE 5).
BE_AIFSN_ALT = cs.AGILE_EXPECTED["AGILE-LOW"]["edca_aifsn"]["BE"]
#: 결정 60: BE AIFSN 손잡이의 두 값 {3, 5}.
BE_AIFSN_VALUES = (BE_AIFSN_DEFAULT, BE_AIFSN_ALT)
#: 메뉴 v2(결정 45·46, RESULTS-cwds-screen §2) — M5는 빈자리. 선별 summary45의 `menu_v2`와 같아야 한다.
MENU_V2 = {"M1": cf.M1, "M2": cf.M2, "M3": cs.M3, "M4": cs.M4, "M6": cs.M6, "M7": cs.M7, "M8": cs.BUNDLE}
MENU_V2_WITH_GAP = {"M1": cf.M1, "M2": cf.M2, "M3": cs.M3, "M4": cs.M4, "M5": None, "M6": cs.M6, "M7": cs.M7,
                    "M8": cs.BUNDLE}
#: 메뉴 v3(표준 타이밍 재선별, 결정 135 ①) — M1 = M8 + CWds 2, M2·M5 빈자리. 재실행 4-4 summary45의 `menu_v2` 키(선별 러너가 쓰는 이름)와 같아야 한다.
MENU_V3 = {"M1": cf.M1_V3, "M3": cs.M3, "M4": cs.M4, "M6": cs.M6, "M7": cs.M7, "M8": cs.BUNDLE}
#: 항목 순서(보고·동률 처리) = 메뉴 자리 순서. 아래 `ITEMS`·`REPLAY_SPECS`·`CROSSCHECK_SPECS`는 메뉴 v2(13 µs) 판이고, 계산 함수는 계획의
#: 메뉴 판(`plan_menu`, 설계의 `menu` — 없으면 "v2")으로 `MENU_SPECS`를 다시 읽는다.
ITEMS = list(MENU_V2.values())
#: 표기 → 메뉴 이름. 두 메뉴의 M1은 다른 조합이라 표기가 겹치지 않는다.
MENU_NAME = {**{label: name for name, label in MENU_V3.items()}, **{label: name for name, label in MENU_V2.items()}}
CONDITIONS = [cs.condition_key(c) for c in cs.conditions()]
#: 관문 재실행 — 후속 러너의 선별 재실행과 같은 두 작업(16000 B·160 B 경로 하나씩).
REPLAY_SPECS = cf.REPLAY_SPECS
#: B-BE5 참고 대조(판정 안 함): 본실험 M4+BE5 이 조건 seed 1–3을 앞당겨 후속 B-BE5와 비교한다.
BBE5_REFERENCE = dict(condition="16000B-vo4_be12-burst", base_item=cs.M4, be_aifsn=BE_AIFSN_ALT,
                      followup_item="B-BE5", seeds=list(SEEDS))
#: CPython 교차 확인 2개(결정 42 방식) — 16000 B·160 B 경로 하나씩, BSS + AP 범위 행동 경로.
CROSSCHECK_SPECS = (
    dict(condition="16000B-vo12_be12-spread", base_item=cf.M2, seed=2),
    dict(condition="160B-vo4_be12-native", base_item=cs.M7, seed=3),
)
#: 메뉴 v3 판 — 16000 B 쪽은 메뉴 v2의 M2(CWds 2 항목) 자리에 메뉴 v3의 CWds 2 항목 M1.
CROSSCHECK_SPECS_V3 = (
    dict(condition="16000B-vo12_be12-spread", base_item=cf.M1_V3, seed=2),
    dict(condition="160B-vo4_be12-native", base_item=cs.M7, seed=3),
)
#: 메뉴 판 → (메뉴, 관문 재실행, 교차 확인). 새 계획의 기본은 "v3"(`plan --menu`, 결정 135 ①).
MENU_SPECS = {
    "v2": dict(menu=MENU_V2, replay=cf.REPLAY_SPECS, crosscheck=CROSSCHECK_SPECS),
    "v3": dict(menu=MENU_V3, replay=cf.REPLAY_SPECS_V3, crosscheck=CROSSCHECK_SPECS_V3),
}
DEFAULT_MENU = "v3"
#: audit가 확인하는 메뉴 판별 작업 수(관문 재실행 check, 본실험 production, 전체) — `enumerate_tasks`와 같음을 시험이 고정.
AUDIT_TASK_COUNTS = {"v2": (2, 189, 191), "v3": (2, 162, 164)}


def menu_specs(menu: str) -> dict:
    if menu not in MENU_SPECS:
        raise ValueError(f"메뉴 판 {menu!r}는 {sorted(MENU_SPECS)} 중 하나여야 한다")
    return MENU_SPECS[menu]


def items_of(menu: str = "v2") -> list[str]:
    return list(menu_specs(menu)["menu"].values())


def plan_menu(plan) -> str:
    """계획의 메뉴 판 — 설계에 `menu`가 없으면 "v2"(결정 135 전 계획)."""
    menu = (plan.get("design") or {}).get("menu", "v2")
    menu_specs(menu)
    return menu


def with_gaps(menu_dict: dict) -> dict:
    """메뉴 dict → 선별 summary45 `menu_v2` 모양(M1–M8, 빈자리 None)."""
    return {**{f"M{i}": None for i in range(1, 9)}, **menu_dict}
#: 행동이 건드리면 안 되는 EDCA 필드(AIFSN 말고) — 창마다 BSS·AP 뷰가 설정 값 그대로인지 본다.
FIXED_EDCA_FIELDS = ("cwmin", "cwmax", "txop_limit", "msdu_lifetime_us")
#: 관문 재실행 비교에서 빼는 결과 키 — 실행 식별·행동 기술·확인 요약(모양은 따로 확인).
REPLAY_EXCLUDED_KEYS = ("task", "item", "mode", "policy", "applied_actions", "params_check")
#: 재실행 비교에서 `task`의 물리 축(같아야 한다).
REPLAY_TASK_AXES = ("size", "composition", "arrival", "be_mode", "condition", "seed", "episode_us", "warmup_us")
#: RL 부가 파일에서 실행 식별만 다른 키.
RL_IDENTITY_KEYS = tuple(cf.RL_IDENTITY_KEYS) + ("item", "mode")
#: `cwds_screen.measure`에서 이 러너용으로 바꿔 묶는 전역 이름(시험이 그 코드가 이 이름을 실제로 부르는지 고정한다).
REBOUND_MEASURE_NAMES = ("_policy_spec", "_check_params", "is_standard_item")
SUMMARY_DIR = "summary"
PART_VS_BE3 = "be5_vs_be3"
PART_VS_MENU_BEST = "be5_vs_menu_best"
PART_BEST14 = "best14_vs_menu_best"
PARTS = (PART_VS_BE3, PART_VS_MENU_BEST, PART_BEST14)


# ======================================================================
# 표기
# ======================================================================
_BE_LABEL_RE = re.compile(r"(?P<base>.+)_be(?P<be>\d+)\Z")


def be_label(base: str, be_aifsn: int) -> str:
    """메뉴 항목 표기 + `_be{AIFSN}` (예: `a2_cw7-7_ds2_p1_q2_be5`)."""
    if base not in MENU_NAME or be_aifsn not in BE_AIFSN_VALUES:
        raise ValueError(f"표기 불가: {base!r} BE {be_aifsn!r}")
    return f"{base}_be{be_aifsn}"


def parse_label(label: str) -> tuple[str, int]:
    """표기 → (메뉴 항목 표기, BE AIFSN). 접미사 없는 메뉴 항목은 BE AIFSN 3(선별 기록)."""
    if label in MENU_NAME:
        return label, BE_AIFSN_DEFAULT
    match = _BE_LABEL_RE.fullmatch(label) if isinstance(label, str) else None
    if match is None or match["base"] not in MENU_NAME or int(match["be"]) not in BE_AIFSN_VALUES:
        raise ValueError(f"알 수 없는 표기 {label!r}")
    return match["base"], int(match["be"])


def name_of(label: str) -> str:
    """보고 이름: 메뉴 항목 = `M1`, BE5 = `M1+BE5`, 관문의 BE3 재실행 = `M1+BE3`."""
    base, be = parse_label(label)
    return MENU_NAME[base] if label == base else f"{MENU_NAME[base]}+BE{be}"


def labels14(menu: str = "v2") -> list[str]:
    """K = 14(결정 60): 메뉴 v2 7항목(BE AIFSN 3) 다음에 BE5 7항목 — 보고·동률 처리 순서. 메뉴 v3이면 6 + 6 = 12항목."""
    items = items_of(menu)
    return list(items) + [be_label(b, BE_AIFSN_ALT) for b in items]


def standard_be(label: str) -> bool:
    """측정 구간 값이 표준 인코딩 안인가: 메뉴 항목(§9.4.2.360.3) 그리고 BE AIFSN(§9.4.2.27, §10.23.2.4: 2–15)."""
    base, be = parse_label(label)
    return cs.is_standard_item(base) and 2 <= be <= 15


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이 만든다
# ======================================================================
def _task(kind, group, cond, base, be_aifsn, seed) -> dict:
    cs.label_ds(base)  # 표기 확인
    return dict(kind=kind, group=group, size=cond["size"], composition=cond["composition"],
                arrival=cond["arrival"], be_mode=cond["be_mode"], condition=cs.condition_key(cond),
                item=be_label(base, be_aifsn), base_item=base, menu_name=MENU_NAME[base], be_aifsn=be_aifsn,
                mode="be_param", seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US)


def enumerate_tasks(menu: str = DEFAULT_MENU) -> list[dict]:
    """관문 재실행 2 → B-BE5 참고 3(본실험 작업을 앞당김) → 나머지 본실험(메뉴 v2 186, 메뉴 v3 159). 순서가 곧 배정 순서다."""
    conds = cf._conditions()
    tasks = []
    for spec in menu_specs(menu)["replay"]:
        tasks.append(_task("check", "replay", conds[spec["condition"]], spec["item"], BE_AIFSN_DEFAULT, spec["seed"]))
    ref = BBE5_REFERENCE
    early = [(ref["condition"], ref["base_item"], s) for s in ref["seeds"]]
    for c, base, seed in early:
        tasks.append(_task("production", "be5", conds[c], base, ref["be_aifsn"], seed))
    for c, cond in conds.items():
        for base in items_of(menu):
            for seed in SEEDS:
                if (c, base, seed) not in early:
                    tasks.append(_task("production", "be5", cond, base, BE_AIFSN_ALT, seed))
    keys = [(t["kind"], t["condition"], t["item"], t["seed"]) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("작업 목록에 같은 (종류, 조건, 항목, seed)가 둘 있다")
    for index, task in enumerate(tasks):
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def subsets(tasks, menu: str = DEFAULT_MENU) -> dict:
    """이름 붙은 작업 묶음. `gate` = compat 전에 돌릴 수 있는 것(재실행 2 + B-BE5 참고 3, 계획 순서 맨 앞),
    `replay` = 관문 판정 2, `b-be5-reference` = 서술 비교 3(본실험 작업), `default` = 전부(인자 없는 `run`)."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    ref = BBE5_REFERENCE
    cross = []
    for spec in menu_specs(menu)["crosscheck"]:
        label = be_label(spec["base_item"], BE_AIFSN_ALT)
        match = ids(lambda t: t["kind"] == "production"
                    and (t["condition"], t["item"], t["seed"]) == (spec["condition"], label, spec["seed"]))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    reference = ids(lambda t: t["kind"] == "production" and t["condition"] == ref["condition"]
                    and t["item"] == be_label(ref["base_item"], ref["be_aifsn"]) and t["seed"] in ref["seeds"])
    replay = ids(lambda t: t["group"] == "replay")
    return {"gate": replay + reference, "replay": replay, "b-be5-reference": reference,
            "default": ids(lambda t: True), "cpython-crosscheck": cross}


def design(menu: str = DEFAULT_MENU) -> dict:
    """계획에 고정하는 정의·규칙(결과 전 등록). summarize·audit가 이 값과 모듈 상수를 대조한다. 메뉴 v2 판은 결정 135 전 계획과
    글자 그대로 같은 값, 메뉴 v3 판은 메뉴 키가 `menu_v3`이고 `menu`가 더해진다."""
    spec_set = menu_specs(menu)
    menu_key = dict(menu_v2=dict(MENU_V2)) if menu == "v2" else dict(menu=menu, menu_v3=dict(MENU_V3))
    REPLAY_SPECS = spec_set["replay"]  # noqa: N806
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS),
        conditions=list(CONDITIONS), seeds=list(SEEDS), episode_us=EPISODE_US, warmup_us=WARMUP_US,
        measure_us=MEASURE_US, rl_bin_us=cs.BIN_US,
        **menu_key, items=items_of(menu), labels14=labels14(menu),
        be_aifsn=dict(default=BE_AIFSN_DEFAULT, alternative=BE_AIFSN_ALT, values=list(BE_AIFSN_VALUES),
                      source="AGILE paper Table 2 (AgileMode HIGH/LOW BE AIFSN 5); default = AGILE OFF table "
                             "(VO 2, BE 3)"),
        edca_default_aifsn=dict(EDCA_DEFAULT_AIFSN),
        application=("warmup [0, 1 s) = default config (as the screen's non-AGILE items); one scoped action at the "
                     "first decision (1 s): bss {0: ParamAction(pedca=<item six fields>, edca={'aifsn': {'BE': "
                     "be_aifsn}})}, sta {AP: ParamAction(edca={'aifsn': {'BE': be_aifsn}})}; VO AIFSN and every other "
                     "EDCA field unchanged"),
        params_check=("every measured window: BSS EDCA AIFSN (all ACs) = config with BE replaced, BSS P-EDCA six "
                      "fields = item (dsr_min 0), BSS " + "/".join(FIXED_EDCA_FIELDS) + " = config, AP own view AIFSN "
                      "(all ACs) = ap_edca with BE replaced, AP " + "/".join(FIXED_EDCA_FIELDS) + " = ap_edca, no "
                      "non-AP STA with its own view; config time (warmup) = default; end state of all nodes"),
        replay=dict(specs=[dict(s) for s in REPLAY_SPECS], be_aifsn=BE_AIFSN_DEFAULT,
                    rule=("screen task re-run through this runner's scoped action with BE AIFSN 3: result except "
                          + ", ".join(REPLAY_EXCLUDED_KEYS) + " and rl_series except " + ", ".join(RL_IDENTITY_KEYS)
                          + " exact (sum-derived floats rel 1e-12); task axes "
                          + ", ".join(REPLAY_TASK_AXES) + " and base item equal; applied action shape checked "
                          "(new: one scoped action at window 1 with the item's P-EDCA and BE AIFSN 3 for BSS and AP; "
                          "screen: one ParamAction at window 1 with the same P-EDCA)")),
        b_be5_reference=dict(BBE5_REFERENCE, gated=False,
                             note=("descriptive only: same measured-window values as follow-up B-BE5 but B-BE5 had an "
                                   "AGILE LOW warmup and the DS-CTS compatibility flag on (base 2); differences are "
                                   "reported, never gated")),
        reference_values=("BE AIFSN 3 values = screen records (production and supplement be-bytes-160) via "
                          "cwds_followup.Screen, equal to summary45 table seed values; 16000 B M3 = experiment E/F "
                          "summary records as in cwds_screen.build_table, matched to the screen compat reuse sources "
                          "and summary45 item_sources (no DS-CTS events)"),
        comparisons=dict(
            be5_vs_be3="per condition and item: item_be5 - item (BE AIFSN 3)",
            be5_vs_menu_best="per condition and item: item_be5 - menu v2 best of the condition "
                             "(summary45 rule45.final_menu_best[c], BE AIFSN 3)",
            best14=("per condition: order of the 14 items (menu v2 at BE AIFSN 3 and BE5) by seed-mean primary, ties by "
                    "labels14 order; descriptive only, no selection rule (decision 60: K = 14 includes all); when the "
                    "best differs from the menu v2 best, one row best14 - menu v2 best")),
        gain_pct="(reference_mean - item_mean) / reference_mean * 100 (positive = item lower p95)",
        delta="paired seed difference item - reference (us), CI95 Student t df=2 (cwds_screen.paired_ci)",
        t95_df2=cs.T95_DF2,
        be_metric="BE success model bytes (STA+AP) in [warmup, episode) (decision 44, same as the screen)",
        be_ratio=("mean(item BE bytes) / mean(reference BE bytes); per-seed ratios; paired CI95 of the BE byte "
                  "difference item - reference"),
        be_attempts_metric="harness phase be_txops = TXOP attempts (reported only)",
        primary={"16000": "worst VO STA fragment p95, E/F cohort (burst_spread_measure.reconstruct)",
                 "160": "harness phase worst_vo_p95_us"},
        ds_cts_event="decision 35 (cwds_screen.ds_cts_events); none in reused E/F records",
        wording="differences and CI95 only, no causal claim",
    )


SOURCE_FILES = ("experiments/cwds_be5.py", "experiments/cwds_followup.py", "experiments/cwds_screen.py",
                "experiments/burst_spread_inputs.py", "experiments/burst_spread_measure.py")


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + 후속 러너(실행기) + 선별 러너(측정 본체) + 측정 부품 둘."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def plan_value(git_commit: str, sources: dict, menu: str = DEFAULT_MENU) -> dict:
    tasks = enumerate_tasks(menu)
    groups, kinds = {}, {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), by_kind=kinds, by_group=groups),
                subsets=subsets(tasks, menu), design=design(menu), tasks=tasks)


def create_plan(path, menu: str = DEFAULT_MENU) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        if cs.sha(data) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, menu)
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("cwds_be5 계획이 아니다")
    menu = plan_menu(plan)
    tasks = enumerate_tasks(menu)
    if plan.get("tasks") != tasks or plan.get("design") != design(menu) or plan.get("subsets") != subsets(tasks, menu):
        raise ValueError("계획의 작업 목록·묶음·설계가 이 러너의 고정 설계와 다르다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40:
        raise ValueError("계획에 git commit 누락")
    if not plan.get("source_sha"):
        raise ValueError("계획에 source SHA 누락")
    return plan


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


# ======================================================================
# 실행 — 시뮬레이터 import는 함수 안에서만
# ======================================================================
def be_action(base_item: str, be_aifsn: int) -> dict:
    """항목 + BE AIFSN의 1 s 행동(범위 지정형 ④). BSS = P-EDCA 여섯 필드 + EDCA BE AIFSN, AP STA 범위 = EDCA BE AIFSN.

    부분 갱신이라 VO·VI·BK AIFSN과 CW·TXOP·수명은 그대로다. ParamAction 둘은 dict를 공유하지 않는다."""
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    return {"bss": {BSS_ID: ParamAction(pedca=parse_combo_label(base_item), edca={"aifsn": {"BE": be_aifsn}})},
            "sta": {AP_ID: ParamAction(edca={"aifsn": {"BE": be_aifsn}})}}


class FixedScopedActionPolicy:
    """첫 결정(워밍업 창 끝 = 1 s)에 항목의 범위 지정 행동을 한 번 내고 그 뒤로는 None.

    하네스 `FixedParamsPolicy`(P1)의 범위 지정판이다(`cwds_followup.FixedScopedPolicy`와 같은 동작, 행동만 이 러너의 것).
    행동은 에피소드마다 새로 만든다(정책 인스턴스는 `PolicySpec.make`가 에피소드마다 만든다).
    """

    def __init__(self, label: str, base_item: str, be_aifsn: int) -> None:
        self.label = label
        self.action = be_action(base_item, be_aifsn)
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs):
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        self.last_rationale = f"{self.label}: 첫 결정에 한 번 적용(BSS P-EDCA·EDCA BE AIFSN + AP EDCA BE AIFSN)"
        return self.action


def policy_spec_be(task):
    from pedca_sim.harness import PolicySpec

    if task["mode"] != "be_param" or parse_label(task["item"]) != (task["base_item"], task["be_aifsn"]):
        raise ValueError(f"이 러너의 작업이 아니다: {task['item']!r}")
    policy = PolicySpec(task["item"], functools.partial(FixedScopedActionPolicy, task["item"], task["base_item"],
                                                        task["be_aifsn"]), enforce_standard_actions=False)
    return be_action(task["base_item"], task["be_aifsn"]), policy


def _view(value):
    from pedca_sim.harness.result import jsonable

    return jsonable(dict(value))


def check_params_be(task, scenario, ep, captured, action) -> dict:
    """거부 0, 1 s에 계획한 행동 하나, 측정 구간 모든 창·끝 시점에 STA·AP의 실효 값이 항목 정의와 같은가. 아니면 ValueError.

    창마다(행동 뒤 env info): BSS EDCA AIFSN 전체 = 설정 값에서 BE만 바뀐 값, BSS P-EDCA = 항목 여섯 필드(dsr_min 키 없음 = 0),
    BSS CW·TXOP·수명 = 설정 값, AP 자기 뷰의 AIFSN 전체 = `ap_edca`에서 BE만 바뀐 값, AP CW·TXOP·수명 = `ap_edca`, AP 말고는
    자기 뷰를 가진 STA가 없음(= 모든 non-AP STA가 BSS 값). 설정 단계(첫 창 끝, 행동 전 = 워밍업) = 기본값. 끝 시점: 모든 노드의
    EDCA AIFSN VO·BE, non-AP STA의 P-EDCA·호환 플래그, 활성 VO STA의 P-EDCA 멤버십.
    """
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.harness.runner import describe_action

    combo = parse_combo_label(task["base_item"])
    m4 = parse_combo_label(cs.M4)
    be = task["be_aifsn"]
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    if scenario.window_us != task["warmup_us"]:
        raise ValueError("워밍업이 첫 창 하나가 아니다")
    applied = [d for d in decisions if d["applied"]]
    if len(applied) != 1 or applied[0]["start_us"] != scenario.window_us:
        raise ValueError("첫 창 직후 단 한 번 행동을 적용해야 함")
    if applied[0]["action"] != describe_action(action):
        raise ValueError("적용한 행동이 계획한 행동과 다르다")
    ap_ids = captured["ap_ids"]
    if ap_ids != [AP_ID]:
        raise ValueError(f"AP id가 {AP_ID}가 아니다: {ap_ids}")
    (bss_cfg,) = scenario.build(task["seed"]).bss
    if bss_cfg.ap_edca is None:
        raise ValueError("AP가 자기 EDCA(ap_edca)를 쓰지 않는 설정이다")
    config_aifsn, config_ap_aifsn = _view(bss_cfg.edca.aifsn), _view(bss_cfg.ap_edca.aifsn)
    if {ac: config_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN or \
            {ac: config_ap_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN:
        raise ValueError("설정의 EDCA AIFSN VO·BE가 기본값(VO 2/BE 3)이 아니다")
    want_bss = dict(config_aifsn, BE=be)
    want_ap = dict(config_ap_aifsn, BE=be)
    fixed_bss = {k: _view(getattr(bss_cfg.edca, k)) for k in FIXED_EDCA_FIELDS}
    fixed_ap = {k: _view(getattr(bss_cfg.ap_edca, k)) for k in FIXED_EDCA_FIELDS}
    measured = [d for d in decisions if d["decided"]]
    for d in measured:
        info = d["info"]
        view = info["bss_params"][0]
        if info["aifsn"] != want_bss or view["aifsn"] != want_bss:
            raise ValueError(f"창 {d['window']}: BSS EDCA AIFSN 불일치 {info['aifsn']}")
        if info["pedca_aifsn"] != combo["aifsn"] or view["pedca"] != combo:
            raise ValueError(f"창 {d['window']}: BSS P-EDCA 불일치 {view['pedca']}")
        for key in FIXED_EDCA_FIELDS:
            if view[key] != fixed_bss[key]:
                raise ValueError(f"창 {d['window']}: BSS EDCA {key}가 설정 값과 다르다")
        entries = info["sta_params"]
        if any(e["sta_id"] not in ap_ids for e in entries):
            raise ValueError(f"창 {d['window']}: AP 말고 자기 뷰를 가진 STA가 있다")
        ap = [e for e in entries if e["sta_id"] in ap_ids]
        if len(ap) != 1 or "edca" not in ap[0] or "pedca" in ap[0] or ap[0]["edca"]["aifsn"] != want_ap:
            raise ValueError(f"창 {d['window']}: AP EDCA AIFSN 불일치")
        for key in FIXED_EDCA_FIELDS:
            if ap[0]["edca"][key] != fixed_ap[key]:
                raise ValueError(f"창 {d['window']}: AP EDCA {key}가 ap_edca와 다르다")
    summary = ep.config_summary
    warm = {ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")}
    warm_ap = {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")}
    if (warm != EDCA_DEFAULT_AIFSN or warm_ap != EDCA_DEFAULT_AIFSN or summary["pedca_aifsn"] != [m4["aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [False] or summary["agile_mode"] != "off"
            or {k: getattr(bss_cfg.pedca, k) for k in m4} != m4 or bss_cfg.pedca.dsr_min != 0):
        raise ValueError("설정 단계(워밍업) 값이 기본값(M4·EDCA VO 2/BE 3)이 아니다")
    stations = captured["stations"]
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    active_vo = [s for s in stations if not s["is_ap"] and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active_vo) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    want_final = {"VO": EDCA_DEFAULT_AIFSN["VO"], "BE": be}
    for s in stations:
        if s["edca_aifsn"] != want_final:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN 불일치 {s['edca_aifsn']}")
        if s["is_ap"]:
            continue
        if {k: s["pedca"][k] for k in combo} != combo or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA 불일치 {s['pedca']}")
        if s["legacy_ds_slot_aifsn"] is not False:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그가 켜져 있다")
    for s in active_vo:
        if not s["pedca_member"]:
            raise ValueError(f"STA {s['id']}: P-EDCA 멤버가 아님")
    ap_station = [s for s in stations if s["is_ap"]]
    return dict(mode="be_param", base_item=task["base_item"], be_aifsn=be,
                expected=dict(pedca=combo, bss_edca_aifsn=want_bss, ap_edca_aifsn=want_ap),
                warmup=dict(edca_aifsn=dict(EDCA_DEFAULT_AIFSN), pedca=m4, legacy_ds_slot_aifsn=False),
                windows_checked=len(measured), fixed_fields_checked=list(FIXED_EDCA_FIELDS),
                sta_edca_aifsn=active_vo[0]["edca_aifsn"], ap_edca_aifsn=ap_station[0]["edca_aifsn"],
                sta_pedca_aifsn=active_vo[0]["pedca"]["aifsn"], legacy_ds_slot_aifsn=False,
                final_pedca_params={str(s["id"]): {k: s["pedca"][k] for k in combo} for s in active_vo})


def _rebind(fn, name, **names):
    """다른 실험 모듈 함수 `fn`의 코드 객체를 그대로 쓰고, 전역 이름 몇 개만 바꿔 묶은 새 함수(코드 복제 없음).

    바꿀 이름은 그 코드(안쪽 함수 포함)가 실제로 부르는 이름이어야 한다 — 오타로 아무것도 안 바뀌는 일을 막는다."""
    missing = set(names) - global_names(fn.__code__)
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


def global_names(code) -> set:
    """코드 객체(안쪽 함수 포함)가 이름으로 찾는 것 전부(`co_names`)."""
    names = set(code.co_names)
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            names |= global_names(const)
    return names


_MEASURE_BE = _rebind(cs.measure, "measure_be", _policy_spec=policy_spec_be, _check_params=check_params_be,
                      is_standard_item=standard_be)
_MEASURE_BE.__doc__ = "BE 항목 측정 — cwds_screen.measure와 같은 코드, 정책·확인·표준 표시만 이 러너의 것."


def measure(task: dict, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """작업 하나(관문 재실행·본실험 모두 같은 경로) = `cwds_screen.measure` 코드에 이 러너의 정책·확인을 묶은 것."""
    if task["mode"] != "be_param":
        raise ValueError(f"알 수 없는 방식 {task['mode']!r}")
    return _MEASURE_BE(task, trace=trace)


def _worker(args):
    task, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(재실행 2 전부 비교·일치 — B-BE5 참고는 판정에 쓰지 않는다).

    `output`을 주면 그 폴더에 있는 재실행 기록이 보고가 비교한 기록(`new_result_sha`)과 같아야 한다 — 다른 폴더에서 만든
    보고로 이 폴더의 다른 관문 기록을 건너뛰지 못하게. 관문 기록이 없는 폴더(CPython 교차 확인 폴더)는 본실행 보고를 쓴다."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comparisons = report.get("comparisons", [])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comparisons if c.get("equal")) == sorted(plan["subsets"]["replay"])):
        return False
    if output is not None:
        for c in comparisons:
            record_path = Path(output) / "tasks" / f"{c['task_id']}.json"
            if record_path.exists() and cs.read_json(record_path).get("result_sha") != c.get("new_result_sha"):
                return False
    return True


# ======================================================================
# compat — 관문 재실행(판정)과 B-BE5 참고 대조(서술)
# ======================================================================
def compare_replay(new_result, new_rl, old_result, old_rl) -> list[dict]:
    """관문 재실행: 결과(실행 식별·행동 기술·확인 요약 빼고)와 RL 부가 파일(실행 식별 빼고)을 잎마다 정확히(합 유래 실수만
    1e-12), 작업 물리 축과 항목, 그리고 두 행동 기술의 모양(새 = 범위 지정 BE 3, 선별 = ParamAction, P-EDCA 같음)."""
    rows = cs.compare_fields("result", cf._without(new_result, REPLAY_EXCLUDED_KEYS),
                             cf._without(old_result, REPLAY_EXCLUDED_KEYS))
    new_task, old_task = new_result["task"], old_result["task"]
    rows += cs.compare_fields("task", dict({k: new_task[k] for k in REPLAY_TASK_AXES}, item=new_task["base_item"]),
                              dict({k: old_task[k] for k in REPLAY_TASK_AXES}, item=old_task["item"]))
    rows += cs.compare_fields("rl_series", cf._without(new_rl, RL_IDENTITY_KEYS), cf._without(old_rl, RL_IDENTITY_KEYS))
    new_actions, old_actions = new_result["applied_actions"], old_result["applied_actions"]
    shape = False
    if len(new_actions) == 1 and len(old_actions) == 1 and new_actions[0]["window"] == old_actions[0]["window"] == 1:
        a, b = new_actions[0]["action"], old_actions[0]["action"]
        edca = {"aifsn": {"BE": new_task["be_aifsn"]}}
        shape = (a.get("kind") == "scoped" and b.get("kind") == "param" and set(a) == {"kind", "bss", "sta"}
                 and a["bss"] == {str(BSS_ID): {"pedca": b.get("pedca"), "edca": edca}}
                 and a["sta"] == {str(AP_ID): {"edca": edca}} and set(b) == {"kind", "pedca"}
                 and new_task["be_aifsn"] == BE_AIFSN_DEFAULT)
    rows.append(dict(field="expected_difference.applied_actions(new scoped BE 3 + same P-EDCA, screen ParamAction)",
                     mode="exact", equal=shape, new=new_actions, old=old_actions))
    return rows


def compat_one(task, record, output, screen) -> dict:
    result = record["result"]
    if not cs._rl_ok(output, record):
        raise ValueError(f"RL 부가 파일 누락·불일치: {task['task_id']}")
    new_rl = cs.read_gzip_json(Path(output) / record["rl_series"]["path"])
    old = screen.record(task["condition"], task["base_item"], task["seed"])
    rows = compare_replay(result, new_rl, old["result"], screen.rl(task["condition"], task["base_item"], task["seed"]))
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], group=task["group"], condition=task["condition"], item=task["item"],
                base_item=task["base_item"], seed=task["seed"], screen_item=task["base_item"],
                screen_task_id=old["task"]["task_id"], screen_result_sha=old["result_sha"],
                new_result_sha=record["result_sha"],
                fingerprint_equal=result["fingerprint"] == old["result"]["fingerprint"],
                primary_equal=result["primary"] == old["result"]["primary"],
                compared_fields_by_mode=modes, equal=not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=record["runtime"].get("python_implementation"),
                screen_interpreter=old["runtime"].get("python_implementation"))


def _effective(result) -> dict:
    """기록의 실효 파라미터 확인 요약 중 두 러너에 공통인 칸."""
    pc = result.get("params_check") or {}
    return {k: pc.get(k) for k in ("mode", "sta_edca_aifsn", "ap_edca_aifsn", "sta_pedca_aifsn",
                                   "legacy_ds_slot_aifsn", "ds_cts_slot_base_aifsn", "windows_checked")}


def b_be5_reference(plan, output, followup_plan, followup_output) -> dict:
    """B-BE5 참고 대조(서술, 판정 안 함): 본실험 M4+BE5(이 조건 seed 1–3) 대 후속 러너 B-BE5 기록."""
    ref = BBE5_REFERENCE
    fplan = cf.load_plan(followup_plan)
    findex = {(t["condition"], t["item"], t["seed"]): t for t in fplan["tasks"] if t["group"] == "decomp"}
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ids = plan["subsets"]["b-be5-reference"]
    new = cs.load_records(plan, output, ids, require_all=False)
    per_seed, missing = [], []
    for tid in ids:
        t = tasks[tid]
        ft = findex[(t["condition"], ref["followup_item"], t["seed"])]
        if tid not in new:
            missing.append(tid)
            continue
        old = cs.load_records(fplan, followup_output, [ft["task_id"]])[ft["task_id"]]
        a, b = new[tid]["result"], old["result"]
        rows = []
        for key in cf.RECOMP_FIELDS:
            rows += cs.compare_fields(key, a[key], b[key])
        differing = [r["field"] for r in rows if not r["equal"]]
        per_seed.append(dict(
            seed=t["seed"], task_id=tid, result_sha=new[tid]["result_sha"], followup_task_id=ft["task_id"],
            followup_result_sha=old["result_sha"], fingerprint_equal=a["fingerprint"] == b["fingerprint"],
            primary_us=a["primary"]["value_us"], followup_primary_us=b["primary"]["value_us"],
            be_bytes=a["be"]["model_success_bytes"], followup_be_bytes=b["be"]["model_success_bytes"],
            be_txops=a["be"]["txops_total"], followup_be_txops=b["be"]["txops_total"],
            ds_cts_events=a["mechanism"]["ds_cts"]["events"],
            followup_ds_cts_events=b["mechanism"]["ds_cts"]["events"],
            compared_leaves=len(rows), differing_leaves=len(differing), differing_fields_first=differing[:12],
            effective=_effective(a), followup_effective=_effective(b),
            warmup="default", followup_warmup="AGILE-LOW"))
    value = dict(condition=ref["condition"], item=be_label(ref["base_item"], ref["be_aifsn"]),
                 followup_item=ref["followup_item"], gated=False,
                 followup_plan_sha=cf.plan_sha(fplan), followup_output=str(Path(followup_output).resolve()),
                 status="complete" if not missing else "incomplete", missing=missing,
                 compared_fields=list(cf.RECOMP_FIELDS), per_seed=per_seed,
                 delta_primary=None, delta_be_bytes=None, gain_pct=None, be_ratio=None,
                 note=design()["b_be5_reference"]["note"])
    if not missing:
        p = [r["primary_us"] for r in per_seed]
        fp = [r["followup_primary_us"] for r in per_seed]
        bb = [r["be_bytes"] for r in per_seed]
        fb = [r["followup_be_bytes"] for r in per_seed]
        value.update(delta_primary=cs.paired_ci(p, fp), delta_be_bytes=cs.paired_ci(bb, fb),
                     gain_pct=(mean(fp) - mean(p)) / mean(fp) * 100,
                     be_ratio=mean(bb) / mean(fb) if mean(fb) else None)
    return value


def run_compat(plan_path, output, screen_plan, screen_output, followup_plan, followup_output,
               report=None) -> tuple[int, dict]:
    """관문 비교. 반환 (종료 코드, 보고): 0 = PASS, 1 = 불일치·오류, 3 = 아직 재실행 기록이 다 없음.
    B-BE5 참고 대조는 보고에 싣되 상태에 넣지 않는다(판정 안 함)."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    targets = [t for t in plan["tasks"] if t["task_id"] in plan["subsets"]["replay"]]
    records = cs.load_records(plan, output, [t["task_id"] for t in targets], require_all=False)
    screen = cf.Screen(screen_plan, screen_output)
    comparisons, errors = [], []
    for task in targets:
        if task["task_id"] not in records:
            continue
        try:
            comparisons.append(compat_one(task, records[task["task_id"]], output, screen))
        except Exception as exc:
            errors.append(dict(task_id=task["task_id"], error=repr(exc)))
    missing = [t["task_id"] for t in targets if t["task_id"] not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    try:
        reference = b_be5_reference(plan, output, followup_plan, followup_output)
    except Exception as exc:  # 서술 대조 — 관문 상태에 넣지 않고 보고만 한다(summarize가 complete를 요구한다)
        reference = dict(status="error", error=repr(exc), gated=False)
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), targets=len(targets), compared=len(comparisons), missing=missing,
                 mismatched=mismatched, errors=errors,
                 screen=dict(plan_sha=screen.plan_sha, output=str(screen.output.resolve()), records=screen.used()),
                 rule=design()["replay"]["rule"], comparisons=comparisons, b_be5_reference=reference,
                 interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# summarize — 통계(CPython)
# ======================================================================
def _mean_list(values):
    return None if values is None else mean(values)


def new_series(results, seeds) -> dict:
    """이 러너의 기록(seed 순) → 값 열(`cwds_followup._series`와 같은 칸)."""
    return cf._series(results, seeds)


def ef_m3_series(ef_records, s45, screen_compat, condition) -> tuple[dict, dict]:
    """16000 B M3(BE AIFSN 3)의 seed 1–3 값 — 선별이 재사용한 E·F 요약 기록. 출처를 선별 compat·summary45와 맞댄다."""
    cond = cf._conditions()[condition]
    if cond["size"] != 16000:
        raise ValueError(f"E·F 기록은 16000 B만: {condition}")
    reuse = (screen_compat.get("reuse_sources") or {}).get("ef_records_result_sha") or {}
    sources = ((s45.get("item_sources") or {}).get(condition) or {}).get(cs.M3) or []
    if len(sources) != len(SEEDS):
        raise ValueError(f"summary45 item_sources에 {condition} M3 seed 3개가 없다")
    results, used = [], {}
    for k, seed in enumerate(SEEDS):
        key = (cond["composition"], cond["arrival"], cs.M3, seed)
        record = ef_records.get(key)
        if record is None:
            raise ValueError(f"E·F 기록 없음: {key}")
        if reuse.get(f"{condition}|{cs.M3}|{seed}") != record["result_sha"]:
            raise ValueError(f"E·F 기록 SHA가 선별 compat의 재사용 출처와 다르다: {condition} seed {seed}")
        src = sources[k]
        if (src.get("kind") != "reused_ef" or src.get("task_id") != record["task"]["task_id"]
                or src.get("fingerprint") != record["result"]["fingerprint"]):
            raise ValueError(f"summary45 item_sources와 E·F 기록이 다르다: {condition} seed {seed}")
        results.append(record["result"])
        used[f"{condition}|{cs.M3}|{seed}"] = record["result_sha"]
    series = dict(seeds=list(SEEDS),
                  primary=[r["measurement"]["worst_sta_fragment_p95_us"] for r in results],
                  be_bytes=[cs.ef_be_success_bytes(r) for r in results],
                  be_txops=[cs.ef_be_txops(r) for r in results],
                  ds_cts_events=None, ds_cts_received_events=None)
    cell = ((s45.get("table") or {}).get(condition) or {}).get(cs.M3)
    if cell is None or cell["primary"] != series["primary"] or cell.get("be_bytes") != series["be_bytes"]:
        raise ValueError(f"summary45 표와 E·F 기록의 seed 값이 다르다: {condition} M3")
    return series, used


def comparison_row(part, condition, item, reference, vi, vr, has_be) -> dict:
    """비교 한 줄(항목 − 기준, 같은 seed 1–3). vi·vr = 값 열(DS-CTS 열은 없으면 None)."""
    if vi["seeds"] != vr["seeds"] or list(vi["seeds"]) != list(SEEDS):
        raise ValueError("seed가 다르다")
    ei, er = cs.seed_estimate(vi["primary"]), cs.seed_estimate(vr["primary"])
    row = dict(part=part, condition=condition, item=item, item_name=name_of(item),
               item_be_aifsn=parse_label(item)[1], reference=reference, reference_name=name_of(reference),
               reference_be_aifsn=parse_label(reference)[1], seeds=list(vi["seeds"]), has_be=has_be,
               item_estimate=ei, reference_estimate=er, delta=cs.paired_ci(vi["primary"], vr["primary"]),
               gain_pct=(er["mean"] - ei["mean"]) / er["mean"] * 100,
               be_item_mean=None, be_reference_mean=None, be_ratio=None, be_seed_ratios=None, be_delta=None,
               be_txops_item_mean=mean(vi["be_txops"]), be_txops_reference_mean=mean(vr["be_txops"]),
               ds_cts_events_item_mean=_mean_list(vi["ds_cts_events"]),
               ds_cts_received_events_item_mean=_mean_list(vi["ds_cts_received_events"]),
               ds_cts_events_reference_mean=_mean_list(vr["ds_cts_events"]),
               ds_cts_received_events_reference_mean=_mean_list(vr["ds_cts_received_events"]))
    if has_be:
        # 기준 바이트가 0이면 그 비만 정의되지 않는다(None) — 짝 차이 CI는 그대로 낸다.
        row["be_item_mean"], row["be_reference_mean"] = mean(vi["be_bytes"]), mean(vr["be_bytes"])
        row["be_ratio"] = row["be_item_mean"] / row["be_reference_mean"] if row["be_reference_mean"] else None
        row["be_seed_ratios"] = [x / y if y else None for x, y in zip(vi["be_bytes"], vr["be_bytes"])]
        row["be_delta"] = cs.paired_ci(vi["be_bytes"], vr["be_bytes"])
    return row


def ranking(values: dict, order: list[str], has_be: bool, menu_best: str) -> list[dict]:
    """14항목의 주 지표 seed 평균 순서(같으면 `order` 순서). 서술용 — 선택 규칙이 아니다."""
    menu_bytes = mean(values[menu_best]["be_bytes"]) if has_be else None
    out = []
    for label in sorted(order, key=lambda x: (mean(values[x]["primary"]), order.index(x))):
        est = cs.seed_estimate(values[label]["primary"])
        be_mean = mean(values[label]["be_bytes"]) if has_be else None
        out.append(dict(item=label, name=name_of(label), base_item=parse_label(label)[0],
                        be_aifsn=parse_label(label)[1], mean=est["mean"], ci95=est["ci95"], be_bytes_mean=be_mean,
                        be_ratio_vs_menu_best=(be_mean / menu_bytes if has_be and menu_bytes else None)))
    return out


def _check_gate_report(compat, plan, records, screen) -> dict:
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan):
        raise ValueError("관문 compat가 PASS가 아니거나 다른 계획의 보고다")
    replay = plan["subsets"]["replay"]
    seen = {c["task_id"]: c for c in compat["comparisons"]}
    if sorted(seen) != sorted(replay) or not all(c["equal"] for c in seen.values()):
        raise ValueError("compat가 관문 재실행 전부를 같다고 확인하지 않았다")
    for tid, c in seen.items():
        if records[tid]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {tid}")
    if compat["screen"]["plan_sha"] != screen.plan_sha:
        raise ValueError("compat의 선별 계획이 지금 선별 계획과 다르다")
    for c in seen.values():
        now = screen.record(c["condition"], c["screen_item"], c["seed"])
        if now["result_sha"] != c["screen_result_sha"]:
            raise ValueError(f"compat 뒤 선별 기록이 바뀜: {c['screen_task_id']}")
    reference = compat.get("b_be5_reference") or {}
    if reference.get("status") != "complete":
        raise ValueError("compat의 B-BE5 참고 대조가 complete가 아니다 — 참고 3회를 돌린 뒤 compat를 다시 돌릴 것")
    for row in reference["per_seed"]:
        if records[row["task_id"]]["result_sha"] != row["result_sha"]:
            raise ValueError(f"compat 뒤 B-BE5 참고 기록이 바뀜: {row['task_id']}")
    replay_summary = [dict(task_id=c["task_id"], condition=c["condition"], item=c["item"], base_item=c["base_item"],
                           seed=c["seed"], equal=c["equal"], fingerprint_equal=c["fingerprint_equal"],
                           primary_equal=c["primary_equal"], compared_fields_by_mode=c["compared_fields_by_mode"],
                           sum_derived_differences=c["sum_derived_differences"],
                           screen_task_id=c["screen_task_id"], screen_result_sha=c["screen_result_sha"])
                      for c in sorted(seen.values(), key=lambda c: c["task_id"])]
    return dict(replay=replay_summary, b_be5_reference=reference)


def _check_menu_v2(s45, menu: str = "v2") -> None:
    """선별 summary45의 메뉴(키 이름은 선별 러너의 `menu_v2`)가 계획의 메뉴 판과 같은가."""
    items = items_of(menu)
    if s45.get("menu_v2") != with_gaps(menu_specs(menu)["menu"]):
        raise ValueError(f"summary45 menu_v2가 이 러너의 메뉴 {menu}와 다르다: {s45.get('menu_v2')}")
    rule = s45["rule45"]
    if sorted(rule.get("final_menu", [])) != sorted(items):
        raise ValueError(f"summary45 rule45.final_menu가 메뉴 {menu} {len(items)}항목이 아니다")
    for c in CONDITIONS:
        if rule["final_menu_best"][c]["item"] not in items:
            raise ValueError(f"summary45 메뉴 v2 최선이 메뉴 밖 항목: {c}")


def _check_screen_compat(screen_compat, screen, ef_meta) -> None:
    if screen_compat.get("status") != "PASS" or screen_compat.get("plan_sha") != screen.plan_sha:
        raise ValueError("선별 compat 보고가 PASS가 아니거나 다른 선별 계획의 보고다")
    if ((screen_compat.get("reuse_sources") or {}).get("ef_summary") or {}).get("sha256") != ef_meta["sha256"]:
        raise ValueError("E·F summary.json SHA가 선별 compat의 재사용 출처와 다르다")


def build_conditions(new, screen, s45, ef_records, screen_compat, menu: str = "v2") -> tuple[dict, list, dict]:
    blocks, rows, ef_used = {}, [], {}
    order = labels14(menu)
    ITEMS = items_of(menu)  # noqa: N806
    for c in CONDITIONS:
        has_be = cf.has_be_condition(c)
        size = cf._conditions()[c]["size"]
        values = {}
        for base in ITEMS:
            if size == 16000 and base == cs.M3:
                values[base], used = ef_m3_series(ef_records, s45, screen_compat, c)
                ef_used.update(used)
            else:
                values[base] = cf._screen_series(screen, s45, c, base, SEEDS)
            label = be_label(base, BE_AIFSN_ALT)
            values[label] = new_series([new[(c, label, s)] for s in SEEDS], SEEDS)
        best = s45["rule45"]["final_menu_best"][c]
        menu_best = best["item"]
        if not math.isclose(best["mean"], mean(values[menu_best]["primary"]), rel_tol=1e-12, abs_tol=0.0):
            raise ValueError(f"summary45 메뉴 v2 최선 평균이 선별 기록과 다르다: {c}")
        for base in ITEMS:
            label = be_label(base, BE_AIFSN_ALT)
            rows.append(comparison_row(PART_VS_BE3, c, label, base, values[label], values[base], has_be))
        for base in ITEMS:
            label = be_label(base, BE_AIFSN_ALT)
            rows.append(comparison_row(PART_VS_MENU_BEST, c, label, menu_best, values[label], values[menu_best],
                                       has_be))
        ranked = ranking(values, order, has_be, menu_best)
        best14 = ranked[0]["item"]
        if best14 != menu_best:
            rows.append(comparison_row(PART_BEST14, c, best14, menu_best, values[best14], values[menu_best], has_be))
        blocks[c] = dict(has_be=has_be, menu_best=dict(item=menu_best, name=name_of(menu_best),
                                                       mean=mean(values[menu_best]["primary"])),
                         values=values, estimates={k: cs.seed_estimate(values[k]["primary"]) for k in order},
                         ranking14=ranked, best14=dict(item=best14, name=name_of(best14), mean=ranked[0]["mean"],
                                                       is_menu_best=best14 == menu_best))
    return blocks, rows, ef_used


def summarize(plan_path, output, screen_plan, screen_output, screen_summary45, ef_summary, *, crosscheck_path,
              compat_path=None, screen_compat_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path)
    psha = plan_sha(plan)
    records = cs.load_records(plan, output, plan["subsets"]["default"])
    screen = cf.Screen(screen_plan, screen_output)
    compat = cs.read_json(compat_path or Path(output) / "compat.json")
    gate = _check_gate_report(compat, plan, records, screen)
    cross = cf._check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = cs.read_json(screen_summary45)
    cf._check_s45(s45, screen)
    _check_menu_v2(s45, plan_menu(plan))
    ef_records, ef_meta = cs.load_ef_summary(ef_summary)
    screen_compat_file = Path(screen_compat_path or Path(screen_output) / "compat.json")
    screen_compat = cs.read_json(screen_compat_file)
    _check_screen_compat(screen_compat, screen, ef_meta)
    new = {}
    for record in records.values():
        t = record["task"]
        if t["kind"] == "production":
            new[(t["condition"], t["item"], t["seed"])] = record["result"]
    blocks, rows, ef_used = build_conditions(new, screen, s45, ef_records, screen_compat, plan_menu(plan))
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, draft=True,
        note="저자 검토 전 초안. 결정 60의 정적 측정 — 사전 등록 비교 그대로 계산, 선택 규칙 없음.",
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS), interpreter=cs.interpreter(),
        design=plan["design"],
        provenance=dict(compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]), crosscheck=cross,
                        screen_plan_sha=screen.plan_sha, screen_output=str(screen.output.resolve()),
                        screen_summary45=str(Path(screen_summary45).resolve()), screen_summary45_sha256=cs.sha(s45_bytes),
                        screen_compat=str(screen_compat_file.resolve()),
                        screen_compat_sha256=cs.file_sha(screen_compat_file),
                        ef_summary=ef_meta["path"], ef_summary_sha256=ef_meta["sha256"],
                        module_sha=cs.file_sha(Path(__file__).resolve())),
        gate=gate,
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
        screen_records=[dict(task_id=tid, result_sha=s) for tid, s in screen.used().items()],
        ef_records=[dict(key=k, result_sha=v) for k, v in sorted(ef_used.items())],
        conditions=blocks, rows=rows)
    out = Path(summary_dir or Path(output) / SUMMARY_DIR)
    return write_summary_set(out, value)


CSV_COLUMNS = (
    "part", "condition", "item", "item_name", "item_be_aifsn", "reference", "reference_name", "reference_be_aifsn",
    "seeds", "has_be", "item_mean_us", "item_ci95_low_us", "item_ci95_high_us", "item_values_us", "reference_mean_us",
    "reference_ci95_low_us", "reference_ci95_high_us", "reference_values_us", "delta_mean_us", "delta_ci95_low_us",
    "delta_ci95_high_us", "gain_pct", "be_item_bytes_mean", "be_reference_bytes_mean", "be_ratio", "be_seed_ratios",
    "be_delta_mean_bytes", "be_delta_ci95_low_bytes", "be_delta_ci95_high_bytes", "be_txops_item_mean",
    "be_txops_reference_mean", "ds_cts_events_item_mean", "ds_cts_received_events_item_mean",
    "ds_cts_events_reference_mean", "ds_cts_received_events_reference_mean")


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        be_delta = r["be_delta"] or {"mean": None, "ci95": [None, None]}
        ei, er = r["item_estimate"], r["reference_estimate"]
        writer.writerow({k: cf._cell(v) for k, v in dict(
            part=r["part"], condition=r["condition"], item=r["item"], item_name=r["item_name"],
            item_be_aifsn=r["item_be_aifsn"], reference=r["reference"], reference_name=r["reference_name"],
            reference_be_aifsn=r["reference_be_aifsn"], seeds=r["seeds"], has_be=r["has_be"],
            item_mean_us=ei["mean"], item_ci95_low_us=ei["ci95"][0], item_ci95_high_us=ei["ci95"][1],
            item_values_us=ei["values"], reference_mean_us=er["mean"], reference_ci95_low_us=er["ci95"][0],
            reference_ci95_high_us=er["ci95"][1], reference_values_us=er["values"], delta_mean_us=r["delta"]["mean"],
            delta_ci95_low_us=r["delta"]["ci95"][0], delta_ci95_high_us=r["delta"]["ci95"][1], gain_pct=r["gain_pct"],
            be_item_bytes_mean=r["be_item_mean"], be_reference_bytes_mean=r["be_reference_mean"],
            be_ratio=r["be_ratio"], be_seed_ratios=r["be_seed_ratios"], be_delta_mean_bytes=be_delta["mean"],
            be_delta_ci95_low_bytes=be_delta["ci95"][0], be_delta_ci95_high_bytes=be_delta["ci95"][1],
            be_txops_item_mean=r["be_txops_item_mean"], be_txops_reference_mean=r["be_txops_reference_mean"],
            ds_cts_events_item_mean=r["ds_cts_events_item_mean"],
            ds_cts_received_events_item_mean=r["ds_cts_received_events_item_mean"],
            ds_cts_events_reference_mean=r["ds_cts_events_reference_mean"],
            ds_cts_received_events_reference_mean=r["ds_cts_received_events_reference_mean"]).items()})
    return buffer.getvalue()


def _est(est) -> str:
    """p95 추정 'm (낮음, 높음)' ms."""
    return f"{cf._ms(est['mean'])} ({cf._ms(est['ci95'][0])}, {cf._ms(est['ci95'][1])})"


def _arrow(a, b, digits=1) -> str:
    return f"{cf._num(a, digits)} → {cf._num(b, digits)}"


def markdown(value) -> str:
    """사람이 읽는 표(한국어). `summary.json`만으로 다시 만들 수 있다(audit가 바이트를 맞댄다) — 순서는 계획 설계에서."""
    prov = value["provenance"]
    cross = prov["crosscheck"]
    cross_text = rc.crosscheck_text(cross, f"{cross['status']}({', '.join('/'.join(x) for x in cross['interpreters'])}"
                                           f"{'' if cross['cross_interpreter'] else ' — **같은 인터프리터끼리의 비교**'})")
    design_ = value["design"]
    conds, items = design_["conditions"], design_["items"]
    be_alt = design_["be_aifsn"]["alternative"]
    lines = [
        "# BE AIFSN 5 정적 측정 (결정 60) — 요약 초안 (저자 검토 전)", "",
        f"계획 SHA `{value['plan_sha']}` · 관문 compat {prov['compat']['status']} · CPython 교차 확인 {cross_text} · 계산 "
        f"{value['interpreter']['python_implementation']} {value['interpreter']['python_version']} · 선별 계획 SHA "
        f"`{prov['screen_plan_sha']}` · summary45 SHA `{prov['screen_summary45_sha256']}` · E·F SHA "
        f"`{prov['ef_summary_sha256']}`", "",
        "**적용**: 워밍업 [0, 1 s)은 기본 설정(선별의 비AGILE 항목과 같음). 1 s 첫 결정에 메뉴 v2 항목의 P-EDCA 여섯 필드와 "
        f"일반 EDCA BE AIFSN {be_alt}를 BSS(STA)와 AP(`ap_edca`, STA 범위)에 함께 건다. VO AIFSN 2와 나머지 EDCA 값은 그대로이고, "
        "실행마다 측정 구간 모든 창에서 STA·AP의 실효 값을 확인했다. `M1+BE5` = M1 항목 + BE AIFSN 5, `M1` = 선별 기록(BE AIFSN 3).", "",
        "주 지표 = 최악 VO STA 조각 p95(ms; 16000 B는 E·F 코호트, 160 B는 하네스 구간 KPI). Δ = 항목 − 기준(같은 seed 1–3 짝 "
        "차이, CI95 Student t df 2). 이득 % = (기준 − 항목) / 기준 × 100. BE 비 = BE 성공 바이트 평균 비(STA·AP, 결정 44), "
        "BE Δ = 같은 seed 짝 BE 바이트 차이(MB, CI95). BE 시도 = BE TXOP 시도 수(보고만). DS-CTS = 결정 35 수신 이벤트 수"
        "(16000 B M3는 재사용 E·F 기록이라 없음 — —). 인과를 말하지 않는다 — 차이와 CI만 적는다.", "",
        f"## 1. 항목+BE{be_alt} − 항목(BE AIFSN 3, 선별 기록)", "",
        "| 조건 | BE | 항목 | p95 ms BE 3 (CI95) | p95 ms BE 5 (CI95) | Δ ms (CI95) | 이득 % | BE 비 | BE Δ MB (CI95) | "
        "BE 시도 3 → 5 | DS-CTS 이벤트 3 → 5 |",
        "|---|---|---|---|---|---|---|---|---|---|---|"]
    rows = value["rows"]

    def find(part, c, item, ref):
        for r in rows:
            if (r["part"], r["condition"], r["item"], r["reference"]) == (part, c, item, ref):
                return r
        return None

    def be5(base):
        return f"{base}_be{be_alt}"

    blocks = value["conditions"]
    for c in conds:
        block = blocks[c]
        for base in items:
            r = find(PART_VS_BE3, c, be5(base), base)
            lines.append(
                f"| {c} | {'있음' if block['has_be'] else '없음'} | {r['item_name']} | {_est(r['reference_estimate'])} | "
                f"{_est(r['item_estimate'])} | {cf._dci(r['delta'])} | {cf._pct(r['gain_pct'])} | {cf._num(r['be_ratio'])} | "
                f"{cf._mb(r['be_delta'])} | {_arrow(r['be_txops_reference_mean'], r['be_txops_item_mean'])} | "
                f"{_arrow(r['ds_cts_events_reference_mean'], r['ds_cts_events_item_mean'])} |")
    lines += ["", f"## 2. 항목+BE{be_alt} 대 그 조건의 메뉴 v2 최선(선별 summary45 `rule45.final_menu_best`, BE AIFSN 3)", "",
              "| 조건 | 메뉴 v2 최선 p95 ms | 항목 | p95 ms (CI95) | Δ ms (CI95) | 이득 % | BE 비 | BE Δ MB (CI95) |",
              "|---|---|---|---|---|---|---|---|"]
    for c in conds:
        best = blocks[c]["menu_best"]
        for base in items:
            r = find(PART_VS_MENU_BEST, c, be5(base), best["item"])
            lines.append(
                f"| {c} | {best['name']} {cf._ms(best['mean'])} | {r['item_name']} | {_est(r['item_estimate'])} | "
                f"{cf._dci(r['delta'])} | {cf._pct(r['gain_pct'])} | {cf._num(r['be_ratio'])} | {cf._mb(r['be_delta'])} |")
    lines += ["", "## 3. 14항목(메뉴 v2 ∪ BE5) 중 주 지표 최선 — 서술만, 선택 규칙 없음", "",
              "결정 60으로 K = 14에 모두 들어간다. 아래는 조건별 seed 평균 순서이고, 같은 값이면 메뉴 v2 다음 BE5의 자리 순서다.", "",
              "| 조건 | BE | 14항목 최선 | p95 ms (CI95) | 메뉴 v2 최선 | 최선 − 메뉴 v2 최선 Δ ms (CI95) | 이득 % | BE 비 |",
              "|---|---|---|---|---|---|---|---|"]
    for c in conds:
        block = blocks[c]
        top = block["ranking14"][0]
        best = block["menu_best"]
        r = find(PART_BEST14, c, top["item"], best["item"])
        lines.append(
            f"| {c} | {'있음' if block['has_be'] else '없음'} | {top['name']} | {cf._ms(top['mean'])} "
            f"({cf._ms(top['ci95'][0])}, {cf._ms(top['ci95'][1])}) | {best['name']} {cf._ms(best['mean'])} | "
            f"{cf._dci(r['delta']) if r else '— (같은 항목)'} | {cf._pct(r['gain_pct']) if r else '—'} | "
            f"{cf._num(r['be_ratio']) if r else '—'} |")
    lines += ["", "순서(p95 ms 낮은 순, 괄호는 BE 바이트 비 대 메뉴 v2 최선):", ""]
    for c in conds:
        lines.append(f"- {c}: " + " < ".join(
            f"{x['name']} {cf._ms(x['mean'])}" + (f" ({cf._num(x['be_ratio_vs_menu_best'], 2)})"
                                                 if blocks[c]["has_be"] else "")
            for x in blocks[c]["ranking14"]))
    gate = value["gate"]
    lines += ["", "## 4. 관문", "", "재실행(판정) — 선별 작업을 이 러너의 범위 지정 행동 경로로 BE AIFSN 3을 걸어 다시 돌린 것:", "",
              "| 작업 | 조건 | 항목 | seed | 결과·RL 부가 파일 일치 | 지문 같음 | 합 유래 실수 차이 |", "|---|---|---|---|---|---|---|"]
    for g in gate["replay"]:
        lines.append(f"| {g['task_id']} | {g['condition']} | {name_of(g['item'])} | {g['seed']} | "
                     f"{'예' if g['equal'] else '아니오'} | {'예' if g['fingerprint_equal'] else '아니오'} | "
                     f"{', '.join(g['sum_derived_differences']) or '없음'} |")
    ref = gate["b_be5_reference"]
    lines += ["", f"B-BE5 참고(판정 안 함) — {ref['condition']}, {name_of(ref['item'])}(워밍업 기본값) 대 후속 "
                  f"{ref['followup_item']}(워밍업 AGILE LOW, DS-CTS 호환 플래그 켜짐·base 2). 측정 구간 실효 값은 같고 "
                  "워밍업이 다르다 — 차이만 적는다:", "",
              "| seed | M4+BE5 p95 ms | B-BE5 p95 ms | M4+BE5 BE MB | B-BE5 BE MB | 지문 같음 | 다른 잎 / 비교 잎 |",
              "|---|---|---|---|---|---|---|"]
    for r in ref["per_seed"]:
        lines.append(f"| {r['seed']} | {cf._ms(r['primary_us'])} | {cf._ms(r['followup_primary_us'])} | "
                     f"{r['be_bytes'] / 1e6:.2f} | {r['followup_be_bytes'] / 1e6:.2f} | "
                     f"{'예' if r['fingerprint_equal'] else '아니오'} | {r['differing_leaves']} / {r['compared_leaves']} |")
    lines += ["", f"M4+BE5 − B-BE5: p95 Δ ms {cf._dci(ref['delta_primary'])}, 이득 % {cf._pct(ref['gain_pct'])}, "
                  f"BE Δ MB {cf._mb(ref['delta_be_bytes'])}, BE 비 {cf._num(ref['be_ratio'])}.",
              "", "## 메모", "",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료(이 러너·선별·E·F 기록)에서 다시 계산해 맞댄다.",
              "- BE 비의 짝 CI는 같은 seed 짝 BE 바이트 차이의 CI95로 적었다(결정 47 행의 표기 형식).",
              "- 16000 B M3(BE AIFSN 3)는 선별처럼 실험 E·F 요약 기록을 쓴다(선별 compat 재사용 출처·summary45 표와 같음을 확인).",
              "- 14항목 순서는 서술이다. 메뉴·RL 행동 집합은 결정 60 그대로(K = 14)이고 여기서 고르지 않는다.", ""]
    return "\n".join(lines)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다. CSV·MD를 먼저 쓰고 두 파일의 SHA를 실은 JSON을 **마지막에** 쓴다 — JSON이 한 벌의 확정
    표시다(중간에 멈추면 옛 JSON의 동반 SHA가 새 CSV·MD와 맞지 않아 audit가 FAIL)."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    cf._write_bytes_atomic(out / "items.csv", csv_body)
    cf._write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


# ======================================================================
# audit — 원자료(JSON)에서 다시 계산(시뮬레이터·summarize 계산 코드를 쓰지 않는다)
# ======================================================================
def _a_mean(xs):
    return sum(xs) / len(xs)


def _a_close3(got_est, mine) -> bool:
    return got_est is not None and all(cf._a_close(x, y) for x, y in zip((got_est["mean"], *got_est["ci95"]), mine))


def audit(plan_path, output, screen_plan, screen_output, screen_summary45, ef_summary, summary_path=None,
          report=None, compat_path=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md를 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL.

    기록마다 SHA·계획·소스·확인 항목·실효 파라미터 요약(계획 설계 값), 선별 기록·E·F 기록에서 BE AIFSN 3 값, 이 러너
    기록에서 BE5 값을 읽어 모든 비교 행·추정·14항목 순서·관문 블록을 다른 코드로 다시 계산한다. 같은 (부분, 조건, 항목, 기준)
    행이 둘 이상이면 FAIL. `items.csv`·`summary.md`의 동반 SHA와 JSON에서 다시 만든 바이트를 본다.

    summary.md에 찍히는 칸은 모두 원자료·입력과 맞댄다: 요약의 design = 계획 설계(표의 조건·항목 순서가 여기서 나온다),
    계산 인터프리터 = CPython, 16000 B M3의 E·F 값·출처 = summary45 표·item_sources(선별 계획에 묶임), 관문 재실행 행 =
    compat 비교(작업 축은 계획, 선별 기록 SHA는 지금 파일), B-BE5 참고의 seed 값 = 이 러너 기록, 교차 확인 인터프리터 쌍의
    a 쪽 = 본실행 기록(b 쪽은 summarize가 crosscheck 보고에서 확인한다)."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    plan = json.loads(Path(plan_path).read_bytes())
    psha = hashlib.sha256(cf._a_dumps(plan)).hexdigest()
    kinds = [t["kind"] for t in plan["tasks"]]
    # 메뉴 판별 작업 수: 관문 재실행 2 + 본실험(항목 수 × 조건 9 × seed 3) — v2 7항목 189, v3 6항목 162(결정 135 ①)
    want_counts = AUDIT_TASK_COUNTS.get((plan.get("design") or {}).get("menu", "v2"))
    if (kinds.count("check"), kinds.count("production"), len(kinds)) != want_counts:
        note("plan", f"작업 수(관문 재실행, 본실험, 전체)가 메뉴 판의 {want_counts}가 아니다")
    summary_file = Path(summary_path or Path(output) / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    design_ = plan["design"]
    # summary.md는 요약의 design(조건·항목 순서, BE 값)으로 표를 만든다 — 계획 설계와 다르면 행이 조용히 빠질 수 있다.
    if summary.get("design") != design_:
        note("summary", "요약의 design이 계획의 설계와 다르다(summary.md의 표가 이 값으로 만들어진다)")
    if (summary.get("interpreter") or {}).get("python_implementation") != "CPython":
        note("summary", "요약을 CPython이 계산하지 않았다(결정 42)")
    windows = (design_["episode_us"] - design_["warmup_us"]) // design_["warmup_us"]
    default_aifsn = design_["edca_default_aifsn"]
    vals, shas, impls = {}, {}, {}
    for t in plan["tasks"]:
        path = Path(output) / "tasks" / f"{t['task_id']}.json"
        if not path.exists():
            note("missing", t["task_id"])
            continue
        rec = json.loads(path.read_bytes())
        if (hashlib.sha256(cf._a_dumps(rec["result"])).hexdigest() != rec["result_sha"] or rec["plan_sha"] != psha
                or rec["task"] != t or rec["runtime"].get("source_sha") != plan["source_sha"]):
            note("record", f"{t['task_id']}: SHA·계획·task·소스 불일치")
        shas[t["task_id"]] = rec["result_sha"]
        impls[t["task_id"]] = (rec.get("runtime") or {}).get("python_implementation")
        res = rec["result"]
        try:
            if res["checks"]["rejections"] != 0 or res["kpi"]["rejections"] != 0 or \
                    res["checks"]["params_active"] is not True:
                note("record", f"{t['task_id']}: 거부 또는 파라미터 확인 실패")
            if (res["be"]["txops_sta"], res["be"]["txops_ap"]) != (res["be"]["rts_events_sta"],
                                                                   res["be"]["rts_events_ap"]):
                note("record", f"{t['task_id']}: BE TXOP ≠ BE RTS")
            pc = res["params_check"]
            want_aifsn = {"VO": default_aifsn["VO"], "BE": t["be_aifsn"]}
            combo = None
            m = re.fullmatch(r"a(\d+)_cw(\d+)-(\d+)_ds(\d+)_p(\d+)_q(\d+)", t["base_item"])
            if m:
                combo = dict(zip(("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold"),
                                 (int(x) for x in m.groups())))
            got = (pc.get("mode"), pc.get("windows_checked"), pc.get("sta_edca_aifsn"), pc.get("ap_edca_aifsn"),
                   pc.get("sta_pedca_aifsn"), pc.get("legacy_ds_slot_aifsn"), pc.get("be_aifsn"), pc.get("base_item"))
            want = ("be_param", windows, want_aifsn, want_aifsn, combo and combo["aifsn"], False, t["be_aifsn"],
                    t["base_item"])
            if got != want:
                note("params", f"{t['task_id']}: 실효 파라미터 요약 {got} ≠ 설계 {want}")
            if combo is None or any(v != combo for v in (res.get("final_pedca_params") or {"-": None}).values()):
                note("params", f"{t['task_id']}: 최종 P-EDCA ≠ 항목")
            if res.get("standard") is not True:
                note("params", f"{t['task_id']}: 표준 표시가 참이 아니다")
            acts = res.get("applied_actions") or []
            edca = {"aifsn": {"BE": t["be_aifsn"]}}
            if len(acts) != 1 or acts[0].get("window") != 1 or acts[0]["action"].get("kind") != "scoped" or \
                    acts[0]["action"].get("sta") != {str(AP_ID): {"edca": edca}} or \
                    acts[0]["action"].get("bss") != {str(BSS_ID): {"pedca": combo, "edca": edca}}:
                note("params", f"{t['task_id']}: 적용 행동이 설계(1 s 범위 지정 하나)와 다르다")
            if t["kind"] == "production":
                ds = res["mechanism"]["ds_cts"]
                vals[(t["condition"], t["item"], t["seed"])] = (
                    res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                    ds["events"], ds["received_events"])
        except (KeyError, TypeError, AttributeError) as exc:
            note("record", f"{t['task_id']}: {exc!r}")
    if summary.get("plan_sha") != psha:
        note("summary", "요약의 계획 SHA가 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("records", [])} != shas:
        note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
    # 선별 기록 — 계획을 훑어 (조건, 항목, seed) → task id, 기록 SHA를 직접 확인
    splan = json.loads(Path(screen_plan).read_bytes())
    spsha = hashlib.sha256(cf._a_dumps(splan)).hexdigest()
    sindex = {(t["condition"], t["item"], t["seed"]): t["task_id"] for t in splan["tasks"]
              if t["kind"] in ("production", "supplement")}
    sread = {}

    def sval(c, item, seed):
        tid = sindex[(c, item, seed)]
        rec = json.loads((Path(screen_output) / "tasks" / f"{tid}.json").read_bytes())
        if hashlib.sha256(cf._a_dumps(rec["result"])).hexdigest() != rec["result_sha"] or rec["plan_sha"] != spsha:
            note("screen_record", f"{tid}: SHA·계획 불일치")
        sread[tid] = rec["result_sha"]
        res = rec["result"]
        ds = res["mechanism"]["ds_cts"]
        return (res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                ds["events"], ds["received_events"])

    # E·F 요약 — 16000 B M3(선별이 재사용한 기록)
    ef_bytes = Path(ef_summary).read_bytes()
    ef_sha = hashlib.sha256(ef_bytes).hexdigest()
    efvals, efshas, efsrc = {}, {}, {}
    for rec in json.loads(ef_bytes)["records"]:
        task = rec["task"]
        if task.get("legacy") or task.get("be_mode") != "random" or task.get("candidate") != cs.M3:
            continue
        if hashlib.sha256(cf._a_dumps(rec["result"])).hexdigest() != rec["result_sha"]:
            note("ef_record", f"{task.get('task_id')}: SHA 불일치")
        c = f"16000B-{task['composition']}-{task['arrival']}"
        if (c, task["seed"]) in efvals:
            note("ef_record", f"{c} M3 seed {task['seed']}: E·F 기록이 둘 이상")
        res = rec["result"]
        efsrc[(c, task["seed"])] = ("reused_ef", task.get("task_id"), res.get("fingerprint"))
        be_bytes = res["event_summary"]["be"]["sta"]["model_success_bytes"] + \
            res["event_summary"]["be"]["ap"]["model_success_bytes"]
        txops = sum(res["event_summary"]["sources"][f"BE_{role}_pedca{p}"]["rts_attempts"]
                    for role in ("sta", "ap") for p in (0, 1))
        efvals[(c, task["seed"])] = (res["measurement"]["worst_sta_fragment_p95_us"], be_bytes, txops, None, None)
        efshas[f"{c}|{cs.M3}|{task['seed']}"] = rec["result_sha"]
    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = json.loads(s45_bytes)
    if s45.get("plan_sha") != spsha:
        note("summary45", "summary45의 계획 SHA가 선별 계획과 다르다")
    # 16000 B M3(BE AIFSN 3)는 E·F 기록에서 읽는다 — 그 값·출처가 선별 계획에 묶인 summary45의 표·item_sources와 같아야
    # 한다. 이것이 없으면 감사는 다른 E·F 요약(요약도 그것으로 다시 만든 경우)을 가려내지 못한다.
    for c in design_["conditions"]:
        if not c.startswith("16000B-"):
            continue
        try:
            got = [efvals[(c, s)] for s in (1, 2, 3)]
            cell = s45["table"][c][cs.M3]
            sources = s45["item_sources"][c][cs.M3]
            if cell["primary"] != [g[0] for g in got] or cell.get("be_bytes") != [g[1] for g in got]:
                note("ef_record", f"{c} M3: E·F 기록 값이 summary45 표와 다르다")
            if [(x.get("kind"), x.get("task_id"), x.get("fingerprint")) for x in sources] != \
                    [efsrc[(c, s)] for s in (1, 2, 3)]:
                note("ef_record", f"{c} M3: E·F 기록이 summary45 item_sources(task id·지문)와 다르다")
        except (KeyError, TypeError, AttributeError) as exc:
            note("ef_record", f"{c} M3: {exc!r}")
    menu = design_.get("menu_v3") or design_["menu_v2"]  # 메뉴 v3 계획(결정 135 ①)은 `menu_v3`
    if s45.get("menu_v2") != with_gaps(menu) or sorted(s45.get("rule45", {}).get("final_menu", [])) != \
            sorted(menu.values()):
        note("summary45", "summary45 메뉴 v2가 계획 설계와 다르다")
    prov = summary.get("provenance", {})
    if (prov.get("screen_plan_sha") != spsha or prov.get("screen_summary45_sha256") != hashlib.sha256(s45_bytes).hexdigest()
            or prov.get("ef_summary_sha256") != ef_sha):
        note("provenance", "요약의 선별 계획·summary45·E·F SHA가 지금 입력과 다르다")
    if not rc.summary_crosscheck_ok(prov.get("crosscheck")) or (prov.get("compat") or {}).get("status") != "PASS":
        note("provenance", "요약의 CPython 교차 확인(PASS 또는 이유 있는 생략)·관문 compat 상태가 아니다")
    # 교차 확인을 생략한 요약(결정 129 D4 (나))에는 인터프리터 쌍이 없다 — 쌍 대조는 PASS일 때만.
    skipped = (prov.get("crosscheck") or {}).get("status") == "SKIPPED"
    # summary.md 머리에 찍히는 인터프리터 쌍: a 쪽 = 본실행 폴더 기록의 인터프리터, '같은 인터프리터끼리' 표시는 쌍에서 나온다.
    pairs = (prov.get("crosscheck") or {}).get("interpreters") or []
    try:
        a_side = sorted({impls.get(tid) for tid in plan["subsets"]["cpython-crosscheck"]})
        if not skipped and (not pairs or sorted({p[0] for p in pairs}) != a_side or
                            (prov.get("crosscheck") or {}).get("cross_interpreter") is not all(p[0] != p[1] for p in pairs)):
            note("provenance", f"요약의 교차 확인 인터프리터 쌍 {pairs}이 기록(a 쪽 {a_side})·표시와 맞지 않다")
    except (KeyError, TypeError, IndexError) as exc:
        note("provenance", repr(exc))
    items = design_["items"]
    alt = design_["be_aifsn"]["alternative"]
    names = {v: k for k, v in menu.items()}
    order = items + [f"{b}_be{alt}" for b in items]

    def disp(label):
        if label in names:
            return names[label]
        base, be = label.rsplit("_be", 1)
        return f"{names[base]}+BE{be}"

    def ci(xs):
        return cf._a_ci(list(xs))

    expect, efused = {}, {}
    try:
        for c in design_["conditions"]:
            has_be = int(c.split("-")[1].split("_be")[1]) > 0
            size16k = c.startswith("16000B-")
            data = {}
            for base in items:
                if size16k and base == cs.M3:
                    rows_ = [efvals[(c, s)] for s in (1, 2, 3)]
                    for s in (1, 2, 3):
                        efused[f"{c}|{cs.M3}|{s}"] = efshas[f"{c}|{cs.M3}|{s}"]
                else:
                    rows_ = [sval(c, base, s) for s in (1, 2, 3)]
                data[base] = tuple([r[k] for r in rows_] for k in range(5))
                label = f"{base}_be{alt}"
                rows_ = [vals[(c, label, s)] for s in (1, 2, 3)]
                data[label] = tuple([r[k] for r in rows_] for k in range(5))
            block = summary["conditions"][c]
            if block.get("has_be") is not has_be:
                note("values", f"{c}: has_be")
            if set(block.get("values", {})) != set(order) or set(block.get("estimates", {})) != set(order):
                note("values", f"{c}: 항목 집합이 14항목과 다르다")
            for label in order:
                got = block["values"].get(label, {})
                d = data[label]
                ds_none = d[3][0] is None
                want_series = dict(primary=d[0], be_bytes=d[1], be_txops=d[2],
                                   ds_cts_events=None if ds_none else d[3],
                                   ds_cts_received_events=None if ds_none else d[4])
                if any(got.get(k) != v for k, v in want_series.items()):
                    note("values", f"{c} {label}")
                if not _a_close3(block["estimates"].get(label), ci(d[0])):
                    note("estimate", f"{c} {label}")
            menu_best = s45["rule45"]["final_menu_best"][c]["item"]
            if block["menu_best"]["item"] != menu_best or block["menu_best"].get("name") != disp(menu_best) or \
                    not cf._a_close(block["menu_best"]["mean"], _a_mean(data[menu_best][0])):
                note("menu_best", f"{c}: 요약 {block['menu_best']['item']} 대 summary45 {menu_best}")
            means = {label: _a_mean(data[label][0]) for label in order}
            mine_order = sorted(order, key=lambda x: (means[x], order.index(x)))
            got_rank = block.get("ranking14", [])
            if [x.get("item") for x in got_rank] != mine_order:
                note("ranking", f"{c}: 순서 {[x.get('item') for x in got_rank][:3]} 대 {mine_order[:3]}")
            menu_bytes = _a_mean(data[menu_best][1])
            for x in got_rank:
                label = x.get("item")
                if label not in data:
                    continue
                mine_ratio = (_a_mean(data[label][1]) / menu_bytes) if has_be and menu_bytes else None
                if (not cf._a_close(x.get("mean"), means[label]) or not _a_close3(dict(mean=x.get("mean"),
                                                                                       ci95=x.get("ci95")),
                                                                                  ci(data[label][0]))
                        or not cf._a_close(x.get("be_ratio_vs_menu_best"), mine_ratio)
                        or x.get("name") != disp(label)
                        or not cf._a_close(x.get("be_bytes_mean"), _a_mean(data[label][1]) if has_be else None)):
                    note("ranking", f"{c} {label}")
            if block["best14"].get("item") != mine_order[0] or block["best14"].get("name") != disp(mine_order[0]) \
                    or not cf._a_close(block["best14"].get("mean"), means[mine_order[0]]) \
                    or block["best14"].get("is_menu_best") is not (mine_order[0] == menu_best):
                note("ranking", f"{c}: 14항목 최선")
            pairs = [("be5_vs_be3", f"{b}_be{alt}", b) for b in items]
            pairs += [("be5_vs_menu_best", f"{b}_be{alt}", menu_best) for b in items]
            if mine_order[0] != menu_best:
                pairs.append(("best14_vs_menu_best", mine_order[0], menu_best))
            for part, item, ref in pairs:
                pi, bi, ti, ei, ri = data[item]
                pr, br, tr, er, rr = data[ref]
                d = ci([a - b for a, b in zip(pi, pr)])
                expect[(part, c, item, ref)] = dict(
                    item_est=ci(pi), ref_est=ci(pr), item_values=pi, ref_values=pr, delta=d,
                    gain=(_a_mean(pr) - _a_mean(pi)) * 100.0 / _a_mean(pr), has_be=has_be,
                    be_item=_a_mean(bi) if has_be else None, be_ref=_a_mean(br) if has_be else None,
                    be_ratio=(sum(bi) / sum(br) if has_be and sum(br) else None),
                    be_seed_ratios=([a / b if b else None for a, b in zip(bi, br)] if has_be else None),
                    be_delta=(ci([a - b for a, b in zip(bi, br)]) if has_be else None),
                    txops_item=_a_mean(ti), txops_ref=_a_mean(tr),
                    ds_item=None if ei[0] is None else _a_mean(ei), ds_rcv_item=None if ri[0] is None else _a_mean(ri),
                    ds_ref=None if er[0] is None else _a_mean(er), ds_rcv_ref=None if rr[0] is None else _a_mean(rr),
                    names=(disp(item), disp(ref)),
                    be_values=(int(item.rsplit("_be", 1)[1]) if item not in names else 3,
                               int(ref.rsplit("_be", 1)[1]) if ref not in names else 3))
        got = {(r["part"], r["condition"], r["item"], r["reference"]): r for r in summary["rows"]}
        if len(got) != len(summary["rows"]):
            note("rows", f"같은 (부분, 조건, 항목, 기준) 행이 둘 이상: 행 {len(summary['rows'])} 대 열쇠 {len(got)}")
        if set(got) != set(expect):
            note("rows", f"행 집합 불일치: 요약에만 {sorted(set(got) - set(expect))[:3]}, 감사에만 "
                         f"{sorted(set(expect) - set(got))[:3]}")
        for key, e in expect.items():
            r = got.get(key)
            if r is None:
                continue
            checks = [("item_mean", r["item_estimate"]["mean"], e["item_est"][0]),
                      ("item_ci95_low", r["item_estimate"]["ci95"][0], e["item_est"][1]),
                      ("item_ci95_high", r["item_estimate"]["ci95"][1], e["item_est"][2]),
                      ("reference_mean", r["reference_estimate"]["mean"], e["ref_est"][0]),
                      ("reference_ci95_low", r["reference_estimate"]["ci95"][0], e["ref_est"][1]),
                      ("reference_ci95_high", r["reference_estimate"]["ci95"][1], e["ref_est"][2]),
                      ("delta_mean", r["delta"]["mean"], e["delta"][0]),
                      ("delta_low", r["delta"]["ci95"][0], e["delta"][1]),
                      ("delta_high", r["delta"]["ci95"][1], e["delta"][2]),
                      ("gain_pct", r["gain_pct"], e["gain"]), ("be_ratio", r["be_ratio"], e["be_ratio"]),
                      ("be_item_mean", r["be_item_mean"], e["be_item"]),
                      ("be_reference_mean", r["be_reference_mean"], e["be_ref"]),
                      ("be_txops_item_mean", r["be_txops_item_mean"], e["txops_item"]),
                      ("be_txops_reference_mean", r["be_txops_reference_mean"], e["txops_ref"]),
                      ("ds_cts_events_item_mean", r["ds_cts_events_item_mean"], e["ds_item"]),
                      ("ds_cts_received_events_item_mean", r["ds_cts_received_events_item_mean"], e["ds_rcv_item"]),
                      ("ds_cts_events_reference_mean", r["ds_cts_events_reference_mean"], e["ds_ref"]),
                      ("ds_cts_received_events_reference_mean", r["ds_cts_received_events_reference_mean"],
                       e["ds_rcv_ref"])]
            rb = r["be_delta"] or {"mean": None, "ci95": [None, None]}
            eb = e["be_delta"] or (None, None, None)
            checks += [("be_delta_mean", rb["mean"], eb[0]), ("be_delta_low", rb["ci95"][0], eb[1]),
                       ("be_delta_high", rb["ci95"][1], eb[2])]
            labels = dict(item_name=e["names"][0], reference_name=e["names"][1], has_be=e["has_be"],
                          seeds=[1, 2, 3], item_be_aifsn=e["be_values"][0], reference_be_aifsn=e["be_values"][1])
            for name, want in labels.items():
                if r.get(name) != want:
                    note("row", f"{key} {name}: 요약 {r.get(name)!r} 대 감사 {want!r}")
            if r["item_estimate"].get("values") != e["item_values"] or \
                    r["reference_estimate"].get("values") != e["ref_values"]:
                note("row", f"{key} seed 값")
            got_ratios, want_ratios = r.get("be_seed_ratios"), e["be_seed_ratios"]
            if (got_ratios is None) != (want_ratios is None) or (want_ratios is not None and (
                    len(got_ratios) != len(want_ratios)
                    or not all(cf._a_close(a, b) for a, b in zip(got_ratios, want_ratios)))):
                note("row", f"{key} be_seed_ratios")
            for name, a, b in checks:
                if not cf._a_close(a, b):
                    note("row", f"{key} {name}: 요약 {a} 대 감사 {b}")
    except (KeyError, TypeError, ZeroDivisionError, IndexError, AttributeError, ValueError) as exc:
        note("missing_value", repr(exc))
    # 요약이 가리키는 선별·E·F 기록: 감사가 읽은 것과 같아야 하고, 각 SHA가 지금 파일과 같아야 한다.
    listed = {r["task_id"]: r["result_sha"] for r in summary.get("screen_records", [])}
    if not set(sread) <= set(listed):
        note("summary", "요약의 선별 기록 목록에 감사가 쓴 기록이 빠졌다")
    for tid, digest in listed.items():
        if sread.get(tid, digest) != digest:
            note("summary", f"선별 기록 {tid}의 SHA가 요약과 다르다")
    if {r["key"]: r["result_sha"] for r in summary.get("ef_records", [])} != efused:
        note("summary", "요약이 가리키는 E·F 기록이 감사가 쓴 기록과 다르다")
    # 관문 블록: compat 보고와 같아야 하고, 참고 대조의 수치를 다시 계산한다.
    try:
        compat = json.loads(Path(compat_path or Path(output) / "compat.json").read_bytes())
        gate = summary.get("gate", {})
        if compat.get("status") != "PASS" or compat.get("plan_sha") != psha:
            note("gate", "compat 보고가 이 계획의 PASS가 아니다")
        if sorted(c["task_id"] for c in compat.get("comparisons", []) if c.get("equal")) != \
                sorted(plan["subsets"]["replay"]):
            note("gate", "compat가 재실행 전부를 같다고 확인하지 않았다")
        for c in compat.get("comparisons", []):
            if shas.get(c["task_id"]) != c.get("new_result_sha"):
                note("gate", f"compat 뒤 관문 기록이 바뀜: {c['task_id']}")
        if [g.get("task_id") for g in gate.get("replay", [])] != sorted(plan["subsets"]["replay"]) or \
                not all(g.get("equal") is True for g in gate.get("replay", [])):
            note("gate", "요약의 재실행 목록이 계획·compat와 다르다")
        if (prov.get("compat") or {}).get("checked_utc") != compat.get("checked_utc"):
            note("gate", "요약의 compat 시각이 compat 보고와 다르다")
        # 재실행 행(summary.md 관문 표): compat 비교를 계획 작업·선별 기록과 따로 맞대고, 요약 행 전체가 그것과 같아야 한다.
        tasks_by_id = {x["task_id"]: x for x in plan["tasks"]}
        want_replay = []
        for c in sorted(compat.get("comparisons", []), key=lambda x: x["task_id"]):
            t = tasks_by_id[c["task_id"]]
            if (c["condition"], c["item"], c["base_item"], c["seed"]) != \
                    (t["condition"], t["item"], t["base_item"], t["seed"]):
                note("gate", f"compat 비교 {c['task_id']}의 작업 축이 계획과 다르다")
            if c.get("equal") is True and not (c.get("fingerprint_equal") is True and c.get("primary_equal") is True
                                               and c.get("mismatches") == []):
                note("gate", f"compat 비교 {c['task_id']}: 일치인데 지문·주 지표·불일치 목록이 맞지 않다")
            stid = sindex.get((t["condition"], t["base_item"], t["seed"]))
            if stid is None or c["screen_task_id"] != stid or json.loads(
                    (Path(screen_output) / "tasks" / f"{stid}.json").read_bytes())["result_sha"] != \
                    c["screen_result_sha"]:
                note("gate", f"compat 비교 {c['task_id']}의 선별 기록이 지금 선별 기록과 다르다")
            want_replay.append({k: c.get(k) for k in (
                "task_id", "condition", "item", "base_item", "seed", "equal", "fingerprint_equal", "primary_equal",
                "compared_fields_by_mode", "sum_derived_differences", "screen_task_id", "screen_result_sha")})
        if gate.get("replay") != want_replay:
            note("gate", "요약의 재실행 행이 compat 비교와 다르다")
        ref = gate.get("b_be5_reference") or {}
        if ref != compat.get("b_be5_reference"):
            note("gate", "요약의 B-BE5 참고 블록이 compat 보고와 다르다")
        per = ref.get("per_seed") or []
        if ref.get("status") != "complete" or [r["task_id"] for r in per] != plan["subsets"]["b-be5-reference"]:
            note("gate", "B-BE5 참고 대조가 complete가 아니다")
        for r in per:
            t = next(x for x in plan["tasks"] if x["task_id"] == r["task_id"])
            mine = vals.get((t["condition"], t["item"], t["seed"]), (None,) * 5)
            if shas.get(r["task_id"]) != r["result_sha"] or \
                    (r["primary_us"], r["be_bytes"], r["be_txops"], r["ds_cts_events"]) != mine[:4]:
                note("gate", f"B-BE5 참고 {r['task_id']}: 기록과 다르다")
        if per:
            p = [r["primary_us"] for r in per]
            fp = [r["followup_primary_us"] for r in per]
            bb = [r["be_bytes"] for r in per]
            fb = [r["followup_be_bytes"] for r in per]
            if not (_a_close3(ref.get("delta_primary"), ci([a - b for a, b in zip(p, fp)]))
                    and _a_close3(ref.get("delta_be_bytes"), ci([a - b for a, b in zip(bb, fb)]))
                    and cf._a_close(ref.get("gain_pct"), (_a_mean(fp) - _a_mean(p)) * 100.0 / _a_mean(fp))
                    and cf._a_close(ref.get("be_ratio"), sum(bb) / sum(fb) if sum(fb) else None)):
                note("gate", "B-BE5 참고 대조의 차이·CI가 per_seed 값과 다르다")
    except (OSError, KeyError, TypeError, ValueError, StopIteration, ZeroDivisionError) as exc:
        note("gate", repr(exc))
    # 한 벌: 동반 파일 SHA와 다시 만든 바이트
    out = summary_file.parent
    companions = summary.get("companion_sha256", {})
    try:
        body = dict(summary)
        body.pop("companion_sha256", None)
        regenerated = {"items.csv": csv_text(body["rows"]).encode("utf-8"),
                       "summary.md": markdown(body).encode("utf-8")}
        for name, data in regenerated.items():
            on_disk = (out / name).read_bytes()
            if hashlib.sha256(on_disk).hexdigest() != companions.get(name):
                note("companion", f"{name}: SHA가 summary.json의 동반 SHA와 다르다(한 벌이 아님)")
            if on_disk != data:
                note("companion", f"{name}: summary.json에서 다시 만든 것과 바이트가 다르다")
    except (KeyError, TypeError, OSError, ValueError) as exc:
        note("companion", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, status=status, audited_utc=cs.utc_now(),
                 interpreter=cs.interpreter(), findings=findings, recomputed_rows=len(expect))
    cs.atomic_json(report or out / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# 실행기·교차 확인 — 후속 러너의 코드 객체를 그대로, 계획·관문·측정 이름만 이 모듈 것으로
# ======================================================================
execute_task = _rebind(cf.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
run_tasks = _rebind(cf.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources, plan_sha=plan_sha,
                    gate_passed=gate_passed, _worker=_worker, execute_task=execute_task, EXPERIMENT=EXPERIMENT,
                    FORMAT=FORMAT)
crosscheck = _rebind(cf.crosscheck, "crosscheck", load_plan=load_plan, plan_sha=plan_sha, EXPERIMENT=EXPERIMENT,
                     FORMAT=FORMAT)
#: 이 모듈이 후속 러너에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "run_tasks": ("load_plan", "verify_sources", "plan_sha", "gate_passed", "_worker", "execute_task", "EXPERIMENT",
                  "FORMAT"),
    "crosscheck": ("load_plan", "plan_sha", "EXPERIMENT", "FORMAT"),
}


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 60 메뉴 v2 × BE AIFSN 5 정적 측정 러너")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--menu", choices=sorted(MENU_SPECS), default=DEFAULT_MENU,
                   help="메뉴 판 — v3(기본, 표준 타이밍 재선별 6항목, 결정 135 ①) 또는 v2(13 µs 7항목 재현)")
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group()
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID(기본: default 묶음 = 전부, 계획 순서)")
    picked.add_argument("--subset", help="계획의 묶음(gate, replay, b-be5-reference, default, cpython-crosscheck)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json) — gate 밖 작업의 전제")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    c = sub.add_parser("compat", help="관문: 재실행 2 대 선별 기록(판정) + B-BE5 참고 대조(서술)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    c.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
    c.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(tasks/ 가 있는 곳, 읽기만)")
    c.add_argument("--followup-plan", required=True, type=Path, help="후속 plan.json (읽기만)")
    c.add_argument("--followup-output", required=True, type=Path, help="후속 결과 폴더(읽기만)")
    c.add_argument("--report", type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
        s.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(읽기만)")
        s.add_argument("--screen-summary45", required=True, type=Path, help="선별 summary45/summary.json (읽기만)")
        s.add_argument("--ef-summary", required=True, type=Path, help="실험 E·F summary.json (읽기만, 16000 B M3)")
        s.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
        if name == "summarize":
            s.add_argument("--crosscheck", required=True, type=Path, help="crosscheck 보고(PASS여야 함)")
            s.add_argument("--screen-compat", type=Path, help="선별 compat 보고(기본 <screen-output>/compat.json)")
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path, help="본실행(PyPy) 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, args.menu)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.screen_plan, args.screen_output, args.followup_plan,
                                 args.followup_output, args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"],
                              b_be5_reference=value["b_be5_reference"].get("status")), ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                          args.ef_summary, crosscheck_path=args.crosscheck, compat_path=args.compat,
                          screen_compat_path=args.screen_compat, summary_dir=args.summary_dir)
        print(json.dumps(dict(rows=len(value["rows"]), best14={
            c: b["best14"]["name"] for c, b in value["conditions"].items()}), ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                        args.ef_summary, args.summary, args.report, args.compat)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
