"""결정 83 ③ — 메뉴 K = 15(메뉴 v2 × BE AIFSN {3, 5} + "P-EDCA 끔 + BE AIFSN 3")의 S3 상한(P1\\*·P2) 재측정 동반 모듈.

무엇을 하나
-----------
결정 83(2026-11-06)은 RL 행동에 **"P-EDCA 끔 + BE AIFSN 3"**(이름 `OFF`, 표기 `nopedca_be3` — 결정 72 대조의 `OFF+BE3`) 한 항목을
더해 K = 15로 하고, S3 상한(원래 판·BE 보호 판, 결정 53·74)을 K = 15로 다시 재라고 했다. 이 모듈은 `s3_menu_v2_beguard.py`가
`s3_menu_v2.py`에 얹힌 것과 같은 방식으로 두 기존 실행에 얹힌다 — 14항목의 기록은 전부 그대로 다시 쓰고, **끔 항목만** 새로 잰다.

- **다시 쓰는 것**: S3 상한 실행(`s3_menu_v2` — 선택 단계 420 + 평가 100)과 BE 보호 판 실행(`s3_menu_v2_beguard` — 일정이 바뀐 칸의
  평가 기록). 경로는 CLI 인자로 받고 읽기만 한다. 두 실행의 고정 선택(S3 평가 계획, BE 보호 판 계획)은 끔을 뺀 재계산과 정확히
  같아야 한다(계획·고정 때 확인).
- **새로 재는 것 = 끔 항목**:
  - 정적 기준 2크기 × 3조성 × seed 1–3 = 18 — 정적 출처를 계획에서 고른다(`--static-source`):
    - `decision72`: 결정 72 대조(`cwds_be_nopedca`, 항목 `nopedca_be3`)의 기록을 다시 쓴다. 조건 `16000B-{조성}-spread`·
      `160B-{조성}-native`가 S3 정적 조건과 같다. **다시 쓰는 조건**: 관문 재실행 2개(16000 B·160 B VO12·BE12 seed 1)를 이 모듈의
      정적 끔 경로로 다시 돌려 결정 72 기록과 정확히 같아야 한다(지문 + 실행 식별·행동 기술·확인 요약을 뺀 결과 전체 + RL 부가
      파일, 합 유래 실수만 상대 1e-12). PASS 전에는 그 18 기록을 쓰지 않는다(`freeze`가 거부).
    - `new`: 18회를 이 모듈의 정적 끔 경로로 새로 돈다.
  - 선택 전환 S3a·S3b × 2크기 × seed 1–3 = 12(끔을 1 s부터 끝까지 고정).
  - 평가(seed 19–23, 결정 55): 두 판 × (크기·시나리오·P1\\*·P2) 중 **K = 15 일정이 그 판의 K = 14 일정과 다른 칸만**(최대 80회).
    일정이 같은 칸, 그리고 같은 일정의 기록이 이미 있는 칸(S3·BE 보호 판·이 모듈의 원래 판 새 실행)은 그 기록을 다시 쓴다. P0·AGILE은
    S3 기록 그대로.

끔·켬을 거는 방식 — 작업 묶음 3 A의 경로(env 멤버십 키 ⑦)
-------------------------------------------------------
- 끔: `{"bss": {0: ParamAction(EDCA BE 3)}, "sta": {AP: ParamAction(EDCA BE 3)}, "pedca_members": "off"}` — 모든 non-AP STA가
  P-EDCA에서 빠지고 BE AIFSN 3(STA·AP). P-EDCA 여섯 필드는 건드리지 않는다(멤버가 없어 쓰이지 않는다 — 결정 72 대조와 같다).
- 끔이 든 일정(P2가 구간 경계에서 끔 ↔ 켬을 바꿀 수 있다)은 세 적용 모두 BSS·AP에 BE AIFSN을 명시하고 ⑦ 키를 싣는다 — 끔 구간은
  `"off"`, 그 밖의 구간은 항목의 여섯 필드 + BE AIFSN + `"original"`(시나리오의 원래 멤버 = VO STA 1–12만 되살린다, BE STA 제외).
  끔이 없는 일정은 `s3_menu_v2`의 행동 그대로다(⑦ 키 없음) — 관문 재실행이 그것을 원래 기록과 맞대 보인다.
- 경계의 모델링 가정(short contention·송신 중 DS-CTS·P-EDCA TXOP·PSRC)은 STANDARD-NOTES §8.1.

측정 경로
---------
- 정적 끔: `cwds_screen.measure` 원문에서 끝 관측 활성 P-EDCA 확인 한 줄만 바꾼 파생 measure(`cwds_be_nopedca.derived_measure_source`
  — 결정 72 대조와 같은 원문·같은 한 줄)에 이 모듈의 정책·확인·표준 판정·활성 기대값(끔 = 0)을 묶는다. 확인은 결정 72 대조의
  확인(`cwds_be_nopedca.check_params_control`, 창마다 멤버 0·DS-CTS 0·EDCA·P-EDCA·AP 값·끝 상태)에 ⑦ 기록(끔·원래 멤버·바뀐 STA)을 더한다.
- 전환: `s3_menu_v2.measure_transition`의 코드 객체를 그대로 쓰고 이름 여섯(`check_schedule`·`transition_policy_spec`·
  `check_effective`·`item_name`·`item_parts`·`standard_item`)만 끔을 아는 이 모듈 것으로 묶는다. 끔이 없는 일정에서는 그 여섯이
  `s3_menu_v2`의 것과 같은 값을 낸다. 끔이 든 일정의 실효 값 확인: 창마다 행동 기술, ⑦ 기록(설정·멤버·원래·바뀐 STA), 창 끝 관측의
  멤버 수(끔 0, 켬 12), 끔 창의 DS-CTS 송신 0(창 KPI와 채널 기록), BSS·AP EDCA AIFSN VO·BE, BSS P-EDCA 여섯 필드(끔 동안은 직전 값 그대로),
  끝 상태(멤버십·여섯 필드·EDCA AIFSN).

선택 — 같은 규칙, 같은 코드
---------------------------
원래 판 = `s3_menu_v2.select_payload`, BE 보호 판 = `s3_menu_v2_beguard.be_guard` + `select_payload_guarded`를 **15항목**(14 + 끔, 끔이
맨 뒤)에 그대로 부른다. 그 함수들은 끔 표기를 BE AIFSN 3 항목으로 다룬다(`_be5` 꼬리가 없다): 동률 = 항목 순서(끔이 마지막), 결정 66의
BE 짝 이어받기 — 끔에는 짝(`nopedca_be3_be5`)이 없어 끔 구간은 이어받지 않고, 끔 구간 뒤의 이어받기는 끔의 BE AIFSN 3을 잇는다. 결정 74
보호는 BE AIFSN 5 항목만 빼므로 끔은 빠지지 않는다. P1\\* 점수 = seed마다 max 구간(구간 p95 / 정적 기준 − 1)의 평균, 정적 기준 = 그 판의
조성 최선(끔일 수 있다)의 정적 평균. 끔을 뺀 입력의 재계산 = 고정된 14항목 선택(S3 평가 계획·BE 보호 판 계획)임을 확인한다.

바탕 항목 집합 (결정 135 ①, 2026-11-23)
-----------------------------------
끔을 더할 바탕은 S3 계획의 항목 집합이다(`s3.item_set`). 13 µs 결과는 메뉴 v2 × BE AIFSN 14항목(`menu_v2_be`) + 끔 = K = 15, 표준 타이밍
재실행(5-3)은 메뉴 v3 × BE AIFSN 12항목(`menu_v3_be`) + 끔 = **K = 13**이다. 코드·JSON의 이름(`items15`, `k14`·`k15` 키, "15항목")은 "끔 없는
바탕"·"끔을 더한 메뉴"를 뜻하는 옛 이름 그대로 두었다 — 메뉴 v3 바탕이면 그 값이 12·13항목이다. 바탕이 메뉴 v3이면 설계에 `base_item_set`이
더해지고, 요약 글의 K 표기는 12·13으로 바뀐다(`_menu_k_text`). 옛 14항목 계획은 설계가 글자 그대로 같아 그대로 읽힌다.

명령
----
`plan`(CPython, 소스 커밋 필요) → `run --subset gate` → `compat`(CPython) → `run --subset selection` → `freeze`(CPython, 두 판 선택 →
`eval_plan.json`) → `run --subset evaluation`(일정이 바뀐 칸만) → `run --subset cpython-crosscheck`(CPython, 다른 폴더) → `crosscheck` →
`summarize` → `audit`. 정확한 명령은 experiments/README.md "메뉴 K = 15 S3 상한 (결정 83)". `run`은 PyPy에서도 돈다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`s3_menu_v2`·`s3_menu_v2_beguard`·`cwds_be_nopedca`(넷 다 표준 라이브러리만)만
import한다. 기존 파일은 읽고 부르기만 한다(본실행 계획이 그 SHA를 고정한다).
"""
from __future__ import annotations

import __future__ as future_flags
import argparse
import csv
import functools
import gzip
import hashlib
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

from experiments import cwds_be_nopedca as nb  # noqa: E402  (결정 72 대조 — 읽기·호출만)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import s3_menu_v2 as m  # noqa: E402  (S3 상한 러너 — 읽기·호출만)
from experiments import s3_menu_v2_beguard as bg  # noqa: E402  (BE 보호 판 — 읽기·호출만)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

FORMAT = m.FORMAT
EXPERIMENT = "s3_menu_v2_off"
EVAL_EXPERIMENT = "s3_menu_v2_off_eval"
#: 이 모듈이 구현하는 저자 결정. 83 ③ = K = 15 S3 상한(원래 판·BE 보호 판). 맥락: 28·29(관문·보고 이름), 32(16000 B 펼쳐 넣기),
#: 42·78(PyPy·CPython 검증), 44·47(BE 성공 바이트·10 % 표시), 53·55·60·66(원래 판), 69(RL 갈림길), 72(끔 대조), 73(묶음 완료), 74(BE 보호 판).
DECISIONS = ["83"]
CONTEXT_DECISIONS = ["28", "29", "32", "42", "44", "47", "53", "55", "60", "66", "69", "72", "73", "74", "78"]
#: 끔 항목 — 표기는 결정 72 대조와 같은 글자(`nopedca_be3`), 이름은 메뉴 K = 15의 이름(`agent.menu.MENU_V2_BE_OFF`).
OFF = nb.OFF_BE3
OFF_NAME = "OFF"
OFF_BE_AIFSN = m.DEFAULT_EDCA_AIFSN["BE"]
#: 결정 83 ③은 14항목 집합(결정 60) 위에 끔 하나를 더한다 — 13 µs 결과(K = 15)의 바탕 집합.
BASE_ITEM_SET = "menu_v2_be"
#: 받는 바탕 집합. 결정 135 ①(2026-11-23): 표준 타이밍 재실행은 메뉴 v3 × BE AIFSN 12항목(`menu_v3_be`) 위에 끔을 더해 K = 13이다.
#: 바탕은 S3 계획(`s3_menu_v2 plan --item-set`)이 정하고 이 계획의 `s3.item_set`에 실린다 — 이 모듈은 고르지 않는다.
BASE_ITEM_SETS = (BASE_ITEM_SET, "menu_v3_be")
VARIANTS = bg.VARIANTS
VARIANT_NAMES = bg.VARIANT_NAMES
CHANGED_POLICIES = ("P1star", "P2")
REPORT_POLICIES = bg.REPORT_POLICIES
STATIC_SOURCES = ("decision72", "new")
#: 관문 재실행(평가): 기존 S3 평가 작업 하나를 이 모듈의 전환 경로로 — 끔이 없는 일정이라 원래 기록과 정확히 같아야 한다.
REPLAY_EVAL = dict(payload=16000, scenario="S3a", policy="P2", seed=19)
#: 관문 재실행(정적, `decision72`만): 결정 72 기록 두 개를 이 모듈의 정적 끔 경로로 — 두 빌더(16000 B 펼쳐 넣기·160 B)를 하나씩.
#: P-EDCA를 켜면 DS-CTS가 가장 많은 조성(VO12·BE12)이라 끔의 차이가 가장 크게 드러나는 칸이다(결정 72 점검과 같은 이유).
STATIC_REPLAYS = (dict(payload=16000, composition="vo12_be12", seed=1), dict(payload=160, composition="vo12_be12", seed=1))
#: CPython 교차 확인(결정 78 — 새 경로가 처음 쓰이는 실험): 정적 끔 하나, 끔 전환 하나, 끔 ↔ 켬 P2 하나(없으면 관문 재실행).
CROSSCHECK_STATIC = dict(payload=16000, composition="vo12_be12", seed=2)
CROSSCHECK_TRANSITION = dict(payload=160, scenario="S3b", seed=3)
CROSSCHECK_EVAL_SEED = 21
SOURCE_FILE = "experiments/s3_menu_v2_off.py"
#: `s3_menu_v2`가 고정한 소스 밖에서 이 모듈의 실행 결과에 닿는 파일(재묶기 원본·결정 72 확인·파생 measure 원문의 한 줄).
EXTRA_SOURCES = ("experiments/s3_menu_v2_beguard.py", "experiments/cwds_be_nopedca.py", "experiments/cwds_be5.py",
                 "experiments/cwds_followup.py")
TASK_PREFIX = "off-"
SUMMARY_DIR = "summary"


def _jl(value):
    """정규 JSON으로 왕복한 값(계획·기록 파일에서 읽은 값과 같은 모양)."""
    return json.loads(cs.canonical(value))


# ======================================================================
# 항목 — 끔을 아는 판(끔이 아니면 `s3_menu_v2`의 것과 같은 값)
# ======================================================================
def is_off(label) -> bool:
    return label == OFF


def base_items(base: str = BASE_ITEM_SET) -> list[str]:
    """끔을 뺀 바탕 항목(K14 또는 메뉴 v3의 K12)."""
    if base not in BASE_ITEM_SETS:
        raise ValueError(f"끔을 더할 바탕 항목 집합은 {BASE_ITEM_SETS} 중 하나 (받은 값 {base!r})")
    return list(m.ITEM_SETS[base])


def items15(base: str = BASE_ITEM_SET) -> list[str]:
    """바탕 항목 + 끔(맨 뒤). 이름은 K = 15 때 그대로다 — 메뉴 v3 바탕이면 13항목(K = 13)."""
    return base_items(base) + [OFF]


def plan_base(plan) -> str:
    """계획의 바탕 항목 집합(`s3.item_set`)."""
    base = (plan.get("s3") or {}).get("item_set")
    if base not in BASE_ITEM_SETS:
        raise ValueError(f"계획의 바탕 항목 집합을 모른다: {base!r}")
    return base


def item_parts(label: str) -> tuple[str, int]:
    """항목 표기 → (P-EDCA 조합 표기, BE AIFSN). 끔은 (끔 표기, 3) — `s3_menu_v2.item_parts`가 끔 표기에 내는 값과 같다."""
    if is_off(label):
        return OFF, OFF_BE_AIFSN
    return m.item_parts(label)


def item_name(label: str) -> str:
    return OFF_NAME if is_off(label) else m.item_name(label)


def standard_item(label: str) -> bool:
    """끔 = 표준(EDCA BE AIFSN 3은 §9.4.2.27 인코딩 안, 멤버십은 인코딩되는 값이 아니다 — D2.1 §37.2.2 ¶0의 AP 동작)."""
    return True if is_off(label) else m.standard_item(label)


def item_names(base: str = BASE_ITEM_SET) -> dict:
    return {i: item_name(i) for i in items15(base)}


def has_off(schedule) -> bool:
    return schedule is not None and any(is_off(x) for x in schedule)


# ======================================================================
# 행동·정책 (시뮬레이터 import는 함수 안에서만)
# ======================================================================
def off_schedule_action(label: str) -> dict:
    """끔이 든 일정의 행동 하나 — BSS·AP에 BE AIFSN 명시 + ⑦(끔 = "off", 그 밖 = 항목의 여섯 필드 + "original")."""
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    if is_off(label):
        return {"bss": {0: ParamAction(edca={"aifsn": {"BE": OFF_BE_AIFSN}})},
                "sta": {m.AP_ID: ParamAction(edca={"aifsn": {"BE": OFF_BE_AIFSN}})}, "pedca_members": "off"}
    pedca_label, be = m.item_parts(label)
    return {"bss": {0: ParamAction(pedca=parse_combo_label(pedca_label), edca={"aifsn": {"BE": be}})},
            "sta": {m.AP_ID: ParamAction(edca={"aifsn": {"BE": be}})}, "pedca_members": "original"}


def schedule_actions(schedule) -> list:
    """일정의 행동. 끔이 들면 셋 다 ⑦을 실은 범위 지정 행동, 아니면 `s3_menu_v2.schedule_actions` 그대로."""
    if has_off(schedule):
        return [off_schedule_action(label) for label in schedule]
    return m.schedule_actions(schedule)


class OffFixedPolicy(m.FixedActionPolicy):
    """첫 결정(워밍업 창 끝)에 끔 행동 하나를 내고 그 뒤로는 None — `s3_menu_v2.FixedActionPolicy`와 같은 동작, 행동만 ⑦."""

    def __init__(self, label: str) -> None:
        if not is_off(label):
            raise ValueError(f"OffFixedPolicy는 끔 항목만 받는다 (받은 값 {label!r})")
        self.label = label
        self.action = off_schedule_action(label)
        self._issued = False
        self.last_rationale = None


class OffScheduledPolicy(m.ScheduledActionPolicy):
    """`s3_menu_v2.ScheduledActionPolicy`와 같은 규칙(창 경계 시각이 at_us 이상이 되는 첫 결정), 행동만 끔을 아는 판."""

    def __init__(self, schedule) -> None:
        self.entries = sorted(((int(at), label) for at, label in schedule), key=lambda e: e[0])
        self.actions = schedule_actions([label for _, label in self.entries])
        self._next = 0
        self.last_rationale = None


def transition_policy_spec(task, schedule, phase_us):
    """전환 실행의 정책. 끔이 없으면 `s3_menu_v2.transition_policy_spec` 그대로(원래 기록과 같은 행동)."""
    if not has_off(schedule):
        return m.transition_policy_spec(task, schedule, phase_us)
    from pedca_sim.harness import PolicySpec

    name = m.policy_name(task)
    if task["policy"] == "P2":
        times = (0, phase_us, 2 * phase_us)
        return PolicySpec(name, functools.partial(OffScheduledPolicy, list(zip(times, schedule))))
    return PolicySpec(name, functools.partial(OffFixedPolicy, schedule[0]))


def _rebind(fn, name, **names):
    """`fn`의 코드 객체를 그대로 쓰고 전역 이름 몇 개만 바꿔 묶은 새 함수(`s3_menu_v2_beguard._rebind`와 같은 규칙 — 바꿀 이름은 그
    코드가 실제로 부르는 이름이어야 한다)."""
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


#: 일정 검사 — `s3_menu_v2.check_schedule` 코드 그대로, 항목 해석만 끔을 아는 판(끔 표기를 받는다).
check_schedule = _rebind(m.check_schedule, "check_schedule", item_parts=item_parts)


# ======================================================================
# 실효 값 확인
# ======================================================================
#: 시나리오의 원래 P-EDCA 멤버 = VO STA 1–12(S3 설정 `intel_1144_config(24, …, num_vo=12, pedca=True)`, `num_pedca` = 12).
ORIGINAL_MEMBERS = list(range(1, 13))


def _member_record(state_on: bool, previous_on: bool) -> dict:
    """끔이 든 일정의 창 info에 실려야 할 ⑦ 기록."""
    return dict(set="original" if state_on else "off", members=list(ORIGINAL_MEMBERS) if state_on else [],
                original=list(ORIGINAL_MEMBERS),
                changed=[] if state_on == previous_on else list(ORIGINAL_MEMBERS))


def check_effective(ep, captured, apps) -> dict:
    """끔이 없으면 `s3_menu_v2.check_effective` 그대로. 끔이 들면 같은 확인 + 멤버십(모듈 독스트링 "측정 경로")."""
    if not any(is_off(label) for _, label in apps):
        return m.check_effective(ep, captured, apps)
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.harness.runner import describe_action

    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    applied = [d for d in decisions if d["applied"]]
    if [d["start_us"] for d in applied] != [at for at, _ in apps]:
        raise ValueError(f"적용 시각 불일치: {[d['start_us'] for d in applied]} != {[at for at, _ in apps]}")
    ap_ids = captured["ap_ids"]
    if ap_ids != [m.AP_ID]:
        raise ValueError(f"AP id가 {m.AP_ID}가 아니다: {ap_ids}")
    summary = ep.config_summary
    warm = {ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")}
    warm_ap = {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")}
    if (warm != m.DEFAULT_EDCA_AIFSN or warm_ap != m.DEFAULT_EDCA_AIFSN or summary["pedca_aifsn"] != [m.M4_PEDCA["aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [False] or summary["num_pedca"] != [len(ORIGINAL_MEMBERS)]):
        raise ValueError(f"워밍업 설정이 기본값이 아니다: STA {warm} AP {warm_ap}")
    by_start = {at: label for at, label in apps}
    post = nb._post_window_observations(ep)
    pedca, be, on = dict(m.M4_PEDCA), m.DEFAULT_EDCA_AIFSN["BE"], True
    decided = [d for d in decisions if d["decided"]]
    membership, off_windows = [], 0
    for d in decided:
        label = by_start.get(d["start_us"])
        expected_action = None if label is None else off_schedule_action(label)
        if d["action"] != describe_action(expected_action):
            raise ValueError(f"창 {d['window']}: 적용 행동 {d['action']} != 계획")
        info = d["info"]
        if label is not None:
            previous = on
            if is_off(label):
                be, on = OFF_BE_AIFSN, False
            else:
                pedca_label, be = m.item_parts(label)
                pedca, on = parse_combo_label(pedca_label), True
            want = _member_record(on, previous)
            if info.get("pedca_members") != want:
                raise ValueError(f"창 {d['window']}: ⑦ 멤버십 기록 {info.get('pedca_members')} != {want}")
        elif "pedca_members" in info:
            raise ValueError(f"창 {d['window']}: 행동이 없는 창에 ⑦ 기록이 있다")
        after = post[d["window"]]
        want_n = len(ORIGINAL_MEMBERS) if on else 0
        if after["num_pedca"] != want_n:
            raise ValueError(f"창 {d['window']}: 창 끝 P-EDCA 멤버 {after['num_pedca']} != {want_n}")
        if not on:
            off_windows += 1
            if d["window_kpi"]["ds_transmitted"] != 0:
                raise ValueError(f"창 {d['window']}: 끔 구간에 DS-CTS 송신 {d['window_kpi']['ds_transmitted']}")
        membership.append(on)
        view = info["bss_params"][0]["pedca"]
        if {k: view.get(k) for k in m.PEDCA_KEYS} != pedca or view.get("dsr_min", 0) != 0:
            raise ValueError(f"창 {d['window']}: BSS P-EDCA {view} != {pedca}")
        if info["pedca_aifsn"] != pedca["aifsn"]:
            raise ValueError(f"창 {d['window']}: P-EDCA AIFSN 불일치")
        want_aifsn = {"VO": m.DEFAULT_EDCA_AIFSN["VO"], "BE": be}
        if {ac: info["aifsn"][ac] for ac in ("VO", "BE")} != want_aifsn:
            raise ValueError(f"창 {d['window']}: BSS EDCA AIFSN {info['aifsn']} != {want_aifsn}")
        entries = info["sta_params"]
        if any(e["sta_id"] not in ap_ids for e in entries):
            raise ValueError(f"창 {d['window']}: AP 말고 자기 뷰를 가진 STA가 있다")
        ap = [e for e in entries if e["sta_id"] in ap_ids]
        if len(ap) != 1 or "edca" not in ap[0] or {ac: ap[0]["edca"]["aifsn"][ac] for ac in ("VO", "BE")} != want_aifsn:
            raise ValueError(f"창 {d['window']}: AP EDCA AIFSN 불일치")
    # 채널 기록: 끔 구간에 시작한 DS-CTS 0(창 KPI와 다른 경로).
    off_spans, current = [], None
    for at, label in apps:
        if current is not None:
            off_spans.append((current, at))
            current = None
        if is_off(label):
            current = at
    if current is not None:
        off_spans.append((current, ep.episode_us))
    trace = captured.get("trace")
    ds_in_off = None
    if trace is not None:
        ds_in_off = sum(1 for f in trace.frames if f.kind == "ds_cts" and any(a <= f.start_time < b for a, b in off_spans))
        if ds_in_off:
            raise ValueError(f"끔 구간에 시작한 DS-CTS 프레임 {ds_in_off}개")
    final_edca = {"VO": m.DEFAULT_EDCA_AIFSN["VO"], "BE": be}
    stations = captured["stations"]
    vo_stas = [s for s in stations if not s["is_ap"] and s["vo_enabled"]]
    if [s["id"] for s in vo_stas] != ORIGINAL_MEMBERS:
        raise ValueError("VO STA가 1–12가 아니다")
    final = {}
    for s in stations:
        if s["edca_aifsn"] != final_edca:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN {s['edca_aifsn']} != {final_edca}")
        if not s["is_ap"] and s["legacy_ds_slot_aifsn"]:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그가 켜져 있다")
        member_want = on and not s["is_ap"] and s["id"] in ORIGINAL_MEMBERS
        if s["pedca_member"] != member_want:
            raise ValueError(f"노드 {s['id']}: 최종 멤버십 {s['pedca_member']} != {member_want}")
    for s in vo_stas:
        actual = {k: s["pedca"][k] for k in m.PEDCA_KEYS}
        if actual != pedca or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA {s['pedca']} != {pedca}")
        final[str(s["id"])] = actual
    return dict(mode="param_off", applications=[[at, label] for at, label in apps], windows_checked=len(decided),
                expected=pedca, final_edca_aifsn=final_edca, ap_edca_aifsn=final_edca, explicit_be=True,
                window_pedca_on=membership, off_windows=off_windows, off_spans_us=[list(s) for s in off_spans],
                ds_cts_frames_in_off_spans=ds_in_off, final_members_on=on, final_pedca_params=final)


# ---- 정적 끔: 결정 72 대조의 파생 measure 원문에 이 모듈의 정책·확인을 묶는다 ----
def static_policy_spec(task):
    from pedca_sim.harness import PolicySpec

    if not is_off(task["item"]):
        raise ValueError(f"이 모듈의 정적 작업은 끔 항목만 있다 (받은 값 {task['item']!r})")
    return off_schedule_action(task["item"]), PolicySpec(m.policy_name(task), functools.partial(OffFixedPolicy, task["item"]))


def _nb_task(task) -> dict:
    """결정 72 대조의 확인 함수가 읽는 작업 모양(방식·멤버십 끔·BE AIFSN) — 물리 축은 그대로."""
    return dict(task, mode=nb.MODE, pedca_off=True, be_aifsn=OFF_BE_AIFSN)


def static_check_params(task, scenario, ep, captured, action) -> dict:
    """결정 72 대조의 확인(`cwds_be_nopedca.check_params_control` — 창마다 멤버 0·DS-CTS 0·EDCA·P-EDCA·AP·끝 상태) + ⑦ 기록."""
    out = nb.check_params_control(_nb_task(task), scenario, ep, captured, action)
    applied = [d for d in ep.decisions if d["applied"]]
    want = _member_record(False, True)
    got = applied[0]["info"].get("pedca_members")
    if got != want:
        raise ValueError(f"⑦ 멤버십 기록 {got} != {want}")
    return dict(out, membership_action=got)


def expected_active(task, num_vo, num_be) -> dict:
    """파생 measure의 끝 관측 확인 기대값 — 끔이라 활성 P-EDCA 0(`cwds_be_nopedca.expected_active`와 같은 식)."""
    return dict(num_active_sta=num_vo + num_be, num_active_pedca=0)


def _derive_static_measure():
    """결정 72 대조와 같은 파생 원문(`cwds_screen.measure`에서 한 줄만 바꾼 것)을 선별 파일 이름·줄 번호로 컴파일하고, 선별 모듈 전역의
    사본에 이 모듈의 함수 넷을 묶는다(선별·결정 72 모듈은 그대로)."""
    text, first = nb.derived_measure_source()
    code = compile("\n" * (first - 1) + text, cs.__file__, "exec",
                   flags=future_flags.annotations.compiler_flag, dont_inherit=True)
    namespace = dict(vars(cs))
    namespace.update(_policy_spec=static_policy_spec, _check_params=static_check_params,
                     is_standard_item=standard_item, _expected_active=expected_active)
    exec(code, namespace)  # noqa: S102 — 선별 파일 원문(계획이 SHA를 고정)만 실행한다
    fn = namespace["measure"]
    fn.__name__ = fn.__qualname__ = "measure_static_off"
    fn.__module__ = __name__
    fn.__doc__ = "정적 끔 측정 — 결정 72 대조의 파생 measure 원문, 정책(⑦ 끔)·확인·표준 표시는 이 모듈."
    return fn


_MEASURE_STATIC_OFF = _derive_static_measure()
#: 전환 측정 — `s3_menu_v2.measure_transition` 코드 그대로, 끔을 아는 이름 여섯만 바꿔 묶는다.
REBOUND_TRANSITION = ("check_schedule", "transition_policy_spec", "check_effective", "item_name", "item_parts",
                      "standard_item")
measure_transition = _rebind(m.measure_transition, "measure_transition", check_schedule=check_schedule,
                             transition_policy_spec=transition_policy_spec, check_effective=check_effective,
                             item_name=item_name, item_parts=item_parts, standard_item=standard_item)


def measure(task: dict, schedule=None, *, trace: bool = True):
    """작업 하나. 정적 = 끔 정적 경로, 전환 = 재묶은 전환 경로."""
    if task["kind"] == "static":
        if schedule is not None:
            raise ValueError("정적 작업에는 일정이 없다")
        return _MEASURE_STATIC_OFF(task, trace=trace)
    if task["kind"] == "transition":
        return measure_transition(task, schedule, trace=trace)
    raise ValueError(f"알 수 없는 작업 종류 {task['kind']!r}")


# ======================================================================
# 선택 — `s3_menu_v2`·`s3_menu_v2_beguard`의 함수 그대로(15항목)
# ======================================================================
def selection_inputs_off(off_static, off_be, off_transition) -> dict:
    """끔 기록의 값 → 크기별 {static_p95_us[comp][OFF], be_success_bytes[comp][OFF], transition_phase_p95_us[scen][OFF]}(seed 1–3)."""
    out = {}
    for p in m.PAYLOADS:
        out[str(p)] = dict(
            static_p95_us={c: {OFF: [off_static[(p, c, s)] for s in m.SELECTION_SEEDS]} for c in m.COMPOSITIONS},
            be_success_bytes={c: {OFF: [off_be[(p, c, s)] for s in m.SELECTION_SEEDS]} for c in m.COMPOSITIONS},
            transition_phase_p95_us={sc: {OFF: [off_transition[(p, sc, s)] for s in m.SELECTION_SEEDS]}
                                     for sc in m.SCENARIOS})
    return out


def merge_inputs(k14_inputs, off_inputs) -> dict:
    """14항목 입력(BE 보호 판 계획의 `inputs`) + 끔 입력 → 15항목 입력(끔이 맨 뒤)."""
    out = {}
    for p in m.PAYLOADS:
        a, b = k14_inputs[str(p)], off_inputs[str(p)]
        out[str(p)] = {key: {g: dict(a[key][g], **b[key][g]) for g in a[key]} for key in a}
    return out


def restrict_inputs(inputs, items) -> dict:
    return {p: {key: {g: {i: v[i] for i in items} for g, v in x[key].items()} for key in x} for p, x in inputs.items()}


def select_both(inputs, items) -> dict:
    """두 판의 선택(원래 판 = `s3_menu_v2.select_payload`, BE 보호 판 = `s3_menu_v2_beguard`의 보호 표 + `select_payload_guarded`)."""
    guard, original, guarded = {}, {}, {}
    for p in m.PAYLOADS:
        x = inputs[str(p)]
        guard[str(p)] = bg.be_guard(items, x["be_success_bytes"])
        original[str(p)] = m.select_payload(items, x["static_p95_us"], x["transition_phase_p95_us"])
        guarded[str(p)] = bg.select_payload_guarded(items, x["static_p95_us"], x["transition_phase_p95_us"], guard[str(p)])
    return dict(guard=guard, original=original, beguard=guarded)


def schedules_by_variant(selection) -> dict:
    """{판: {크기: {시나리오: {P1star, P2}}}}."""
    return {v: {p: bg.schedules_of(selection[v][p]) for p in selection[v]} for v in VARIANTS}


def off_share(selection) -> dict:
    """끔이 고른 자리: 판·크기마다 조성 최선이 끔인 조성, 시나리오마다 P1*가 끔인가, P2 구간 중 끔인 구간과 끔 ↔ 켬 전환 수."""
    out = {}
    for v in VARIANTS:
        out[v] = {}
        for p, sel in selection[v].items():
            p2 = {s: [is_off(x) for x in sel["p2_schedule_by_scenario"][s]] for s in m.SCENARIOS}
            out[v][p] = dict(
                composition_best_off=[c for c in m.COMPOSITIONS if is_off(sel["p2_by_composition"][c])],
                p1star_off={s: is_off(sel["p1star_by_scenario"][s]) for s in m.SCENARIOS},
                p2_phase_off=p2, p2_off_phases=sum(sum(x) for x in p2.values()),
                p2_phases=sum(len(x) for x in p2.values()),
                p2_membership_switches=sum(sum(a != b for a, b in zip(x, x[1:])) for x in p2.values()))
    return out


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이
# ======================================================================
def _keyed(task, index) -> dict:
    task = {k: v for k, v in task.items() if k not in ("task_id", "task_key")}
    task["task_key"] = cs.sha(cs.canonical(task))
    task["task_id"] = f"{TASK_PREFIX}{index:03d}"
    return task


def static_off_task(payload, composition, seed, stage="selection") -> dict:
    t = m._static_task(payload, composition, OFF, seed)
    t.update(name=OFF_NAME, stage=stage)
    return t


def transition_off_task(payload, scenario, seed) -> dict:
    t = m._transition_task("selection", payload, scenario, seed, item=OFF)
    t["name"] = OFF_NAME
    return t


def build_tasks(static_source, s3_tasks, s3_bindings, s3_eval_plan_sha) -> list[dict]:
    """관문 재실행 → (새 정적 끔 18) → 끔 전환 12 → 평가 후보 80(판 × 크기 × 시나리오 × P1*·P2 × seed 19–23). 순서가 배정 순서다."""
    s3_eval = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in s3_tasks if t["stage"] == "evaluation"}
    tasks = []
    key = (REPLAY_EVAL["payload"], REPLAY_EVAL["scenario"], REPLAY_EVAL["policy"], REPLAY_EVAL["seed"])
    orig = s3_eval[key]
    replay = {k: v for k, v in orig.items() if k not in ("task_id", "task_key")}
    replay.update(stage="replay", group="gate", variant="replay", original_task_id=orig["task_id"],
                  schedule=s3_bindings[orig["task_id"]]["schedule"], s3_eval_plan_sha=s3_eval_plan_sha)
    tasks.append(replay)
    if static_source == "decision72":
        for spec in STATIC_REPLAYS:
            t = static_off_task(spec["payload"], spec["composition"], spec["seed"], stage="replay")
            t.update(group="gate", decision72_condition=t["condition"])
            tasks.append(t)
    else:
        for p in m.PAYLOADS:
            for c in m.COMPOSITIONS:
                for s in m.SELECTION_SEEDS:
                    tasks.append(dict(static_off_task(p, c, s), group="off_static"))
    for p in m.PAYLOADS:
        for sc in m.SCENARIOS:
            for s in m.SELECTION_SEEDS:
                tasks.append(dict(transition_off_task(p, sc, s), group="off_transition"))
    for v in VARIANTS:
        for p in m.PAYLOADS:
            for sc in m.SCENARIOS:
                for pol in CHANGED_POLICIES:
                    for s in m.EVAL_SEEDS:
                        base = {k: x for k, x in s3_eval[(p, sc, pol, s)].items() if k not in ("task_id", "task_key")}
                        tasks.append(dict(base, variant=v, group="evaluation", original_task_id=s3_eval[(p, sc, pol, s)]["task_id"]))
    return [_keyed(t, i) for i, t in enumerate(tasks)]


def subsets(tasks) -> dict:
    """이름 붙은 묶음. `gate` = 관문 재실행, `selection` = 끔 선택 단계(정적 + 전환), `evaluation` = 평가 후보 전부(`run`은 고정 평가
    계획이 '실행'으로 묶은 것만 돌린다), `cpython-crosscheck` = 계획 때 정해지는 부분(정적 끔·끔 전환) — 끔 ↔ 켬 P2는 고정 뒤에 더한다."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    cross = []
    for t in tasks:
        if t["kind"] == "static" and (t["payload"], t["composition"], t["seed"]) == tuple(CROSSCHECK_STATIC.values()) \
                and t["stage"] == "selection":
            cross.append(t["task_id"])
    if not cross:  # decision72 — 새 정적 경로는 관문 재실행(16000 B)뿐
        cross += ids(lambda t: t["kind"] == "static" and t["stage"] == "replay" and t["payload"] == 16000)
    cross += ids(lambda t: t["group"] == "off_transition" and (t["payload"], t["scenario"], t["seed"])
                 == tuple(CROSSCHECK_TRANSITION.values()))
    return {"gate": ids(lambda t: t["group"] == "gate"),
            "selection": ids(lambda t: t["stage"] == "selection"),
            "selection-static": ids(lambda t: t["stage"] == "selection" and t["kind"] == "static"),
            "selection-transition": ids(lambda t: t["stage"] == "selection" and t["kind"] == "transition"),
            "evaluation": ids(lambda t: t["stage"] == "evaluation"),
            "cpython-crosscheck": cross}


def counts_of(tasks, subs) -> dict:
    return dict(total=len(tasks), gate=len(subs["gate"]), selection=len(subs["selection"]),
                off_static_new=len(subs["selection-static"]), off_transition=len(subs["selection-transition"]),
                evaluation_candidates=len(subs["evaluation"]), crosscheck_planned=len(subs["cpython-crosscheck"]),
                max_evaluation_runs=len(VARIANTS) * len(CHANGED_POLICIES) * len(m.SCENARIOS) * len(m.PAYLOADS)
                * len(m.EVAL_SEEDS))


# ======================================================================
# 설계·소스·계획
# ======================================================================
def design(static_source: str, base: str = BASE_ITEM_SET) -> dict:
    """계획에 고정하는 규칙(결과 전 등록). summarize·audit가 대조한다. 바탕이 옛 14항목이면 13 µs 계획과 글자 그대로 같은 값이고,
    메뉴 v3 바탕이면 `base_item_set` 키가 더해진다(결정 135 ①)."""
    if static_source not in STATIC_SOURCES:
        raise ValueError(f"정적 출처는 {STATIC_SOURCES} 중 하나 (받은 값 {static_source!r})")
    n = len(base_items(base))
    extra = {} if base == BASE_ITEM_SET else dict(base_item_set=base)
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS), **extra,
        items=items15(base), item_names=item_names(base), off=dict(label=OFF, name=OFF_NAME, be_aifsn=OFF_BE_AIFSN,
                                                                    original_members=list(ORIGINAL_MEMBERS)),
        static_source=static_source,
        static_source_rule=(
            "decision72: OFF static references = decision-72 control records (item nopedca_be3, conditions "
            "16000B-<comp>-spread and 160B-<comp>-native, seeds 1-3), used only after the gate re-runs "
            + ", ".join(f"{s['payload']} B {s['composition']} seed {s['seed']}" for s in STATIC_REPLAYS)
            + " through this module's static OFF path equal the decision-72 records exactly (result except "
            + ", ".join(nb.REPLAY_EXCLUDED_KEYS) + "; rl_series except " + ", ".join(nb.RL_IDENTITY_KEYS)
            + "; sum-derived floats rel 1e-12; task axes and item equal)"
            if static_source == "decision72" else "new: the 18 OFF statics are run through this module's static OFF path"),
        off_application=("OFF: one scoped action {bss: {0: ParamAction(edca BE 3)}, sta: {AP: ParamAction(edca BE 3)}, "
                         "pedca_members: 'off'} (env key 7, work package 3 A); schedules containing OFF issue all three "
                         "applications with explicit BE AIFSN at BSS and AP and pedca_members 'off' (OFF phase) or "
                         "'original' (other phases: item six fields, restores members VO STA 1-12 only); schedules without "
                         "OFF = s3_menu_v2 actions"),
        static_measure=("cwds_be_nopedca.derived_measure_source (cwds_screen.measure with the end-of-run active P-EDCA "
                        "line replaced) with this module's policy, check (cwds_be_nopedca.check_params_control + env "
                        "key 7 record), standard flag and expected active P-EDCA 0"),
        transition_measure=("s3_menu_v2.measure_transition code object with " + ", ".join(REBOUND_TRANSITION)
                            + " rebound (identical values for schedules without OFF)"),
        effective_check_off=("every decided window: action description, env key 7 record (set/members/original/changed), "
                             "end-of-window num_pedca (OFF 0, ON 12), OFF windows window_kpi ds_transmitted 0 and no "
                             "DS-CTS frame starting in an OFF span, BSS EDCA AIFSN VO/BE, BSS P-EDCA six fields (unchanged "
                             "while OFF), AP EDCA AIFSN; final membership, six fields, EDCA AIFSN"),
        selection=("original = s3_menu_v2.select_payload, BE-guarded = s3_menu_v2_beguard.be_guard + "
                   f"select_payload_guarded, on the {n + 1} items ({n} + OFF last); OFF is a BE AIFSN 3 item without a BE "
                   "pair (no decision-66 inheritance into OFF; inheritance after an OFF phase keeps BE 3); the guard "
                   f"never removes OFF; with OFF removed the recomputation equals the frozen {n}-item selections"),
        evaluation=("cells (variant, payload, scenario, P1*/P2, seed 19-23): reuse a record with the same policy and "
                    "schedule if one exists (K14 original = S3 evaluation record, K14 BE-guarded = BE-guard record or "
                    "S3 record, else this module's original-variant run); otherwise run with this module's transition "
                    "path; P0 and AGILE = S3 records"),
        replay=dict(evaluation=dict(REPLAY_EVAL), static=[dict(s) for s in STATIC_REPLAYS] if static_source == "decision72"
                    else [], rule=("result except task and rl_series except task_id/task_key exact (sum-derived floats "
                                   "rel 1e-12), task physical axes and binding equal; run refuses non-gate tasks "
                                   "without PASS")),
        crosscheck=("CPython re-run (decision 78, new path): one OFF static (16000 B VO12-BE12; decision72 = the 16000 B "
                    "static replay), one OFF transition (160 B S3b seed 3), one P2 run with an OFF<->ON schedule at seed "
                    "21 if any (else the evaluation replay)"),
        report=("per variant: K14 vs K15 side by side — schedules, OFF share, per-phase P1*/P2 p95 and the decision-28 "
                "gate, BE success bytes vs P0 (decision 47), 16000 B group completion p95 (decision 73), decision 29/53/69 "
                "readings; no variant is chosen"),
    )


def source_hashes(repo: Path = REPO) -> dict:
    out = m.source_hashes(repo)
    for name in EXTRA_SOURCES + (SOURCE_FILE,):
        out[name] = cs.file_sha(repo / name)
    return out


def _k14_reference(s3plan, s3ev, bgplan) -> dict:
    """14항목 판들의 평가 일정·기록 출처 — 칸 (크기, 시나리오, 정책, seed)마다."""
    tasks = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in s3plan["tasks"] if t["stage"] == "evaluation"}
    bg_rows = {(r["payload"], r["scenario"], r["policy"]): r for r in bgplan["schedule_diff"]}
    bg_tasks = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in bgplan["tasks"] if t["group"] == "guarded"}
    out = []
    for (p, sc, pol, s), t in sorted(tasks.items(), key=lambda kv: (m.PAYLOADS.index(kv[0][0]), kv[0][1], kv[0][2], kv[0][3])):
        if pol not in CHANGED_POLICIES:
            continue
        original = s3ev["bindings"][t["task_id"]]["schedule"]
        row = bg_rows[(p, sc, pol)]
        if row["changed"]:
            g_sched, g_src = row["guarded"], ["beguard", bg_tasks[(p, sc, pol, s)]["task_id"]]
        else:
            g_sched, g_src = original, ["s3", t["task_id"]]
        out.append(dict(payload=p, scenario=sc, policy=pol, seed=s, s3_task_id=t["task_id"],
                        original=dict(schedule=original, source=["s3", t["task_id"]]),
                        beguard=dict(schedule=g_sched, source=g_src)))
    return out


def plan_value(git_commit, sources, static_source, s3plan, s3ev, s3_selection_records, bgplan, d72=None) -> dict:
    """S3·BE 보호 판(·결정 72) 입력 → 계획. 14항목 입력에서 다시 낸 두 판의 선택이 고정된 것과 같아야 한다."""
    base = s3plan["design"]["item_set"]
    if base not in BASE_ITEM_SETS:
        raise ValueError(f"결정 83은 BE 판 항목 집합({BASE_ITEM_SETS}) 위에 끔을 더한다 — S3 계획 항목 집합 {base}")
    shas = {tid: s3_selection_records[tid]["result_sha"] for tid in sorted(s3_selection_records)}
    if set(shas) != set(s3plan["subsets"]["selection"]) or s3ev.get("selection_records") != shas:
        raise ValueError("S3 선택 기록이 S3 평가 계획이 고정한 것과 다르다")
    if bgplan["s3"]["plan_sha"] != m.plan_sha(s3plan) or bgplan["s3"]["eval_plan_sha"] != m.eval_plan_sha(s3ev):
        raise ValueError("BE 보호 판 계획이 이 S3 계획·평가 계획의 것이 아니다")
    inputs = _jl(bg.selection_inputs(s3plan, s3_selection_records))
    if inputs != bgplan["inputs"]:
        raise ValueError("S3 선택 기록에서 뽑은 14항목 입력이 BE 보호 판 계획의 입력과 다르다")
    k14 = _jl(select_both(inputs, base_items(base)))
    if k14["original"] != s3ev["selection"] or k14["beguard"] != bgplan["guarded_selection"] or k14["guard"] != bgplan["guard"]:
        raise ValueError("14항목 입력에서 다시 낸 선택이 S3 평가 계획·BE 보호 판 계획의 선택과 다르다")
    if (static_source == "decision72") != (d72 is not None):
        raise ValueError("정적 출처 decision72는 결정 72 계획·기록이 있어야 하고, new는 받지 않는다")
    tasks = build_tasks(static_source, s3plan["tasks"], s3ev["bindings"], m.eval_plan_sha(s3ev))
    subs = subsets(tasks)
    return _jl(dict(
        format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources, static_source=static_source,
        s3=dict(experiment=m.EXPERIMENT, plan_sha=m.plan_sha(s3plan), eval_plan_sha=m.eval_plan_sha(s3ev),
                item_set=base, git_commit=s3plan["git_commit"], selection_records=shas),
        beguard=dict(experiment=bg.EXPERIMENT, plan_sha=bg.plan_sha(bgplan), git_commit=bgplan["git_commit"]),
        decision72=d72, design=design(static_source, base), k14_inputs=inputs,
        k14_selection=dict(original=k14["original"], beguard=k14["beguard"]), k14_guard=k14["guard"],
        k14_reference=_k14_reference(s3plan, s3ev, bgplan), tasks=tasks, subsets=subs, counts=counts_of(tasks, subs)))


def _s3_paths(s3_output, s3_compat_path=None, s3_eval_plan_path=None):
    return bg._s3_paths(s3_output, s3_compat_path, s3_eval_plan_path)


def load_s3_selection(s3_plan_path, s3_output, *, s3_compat_path=None, s3_eval_plan_path=None):
    """S3 계획(소스 SHA 확인 없음 — 그 실행은 본실행 계획의 소스로 돌았다) + 관문 PASS + 고정 평가 계획 + 선택 기록 전부(검증 통과)."""
    s3plan = m.load_plan(s3_plan_path)
    s3_output, compat, ev_path = _s3_paths(s3_output, s3_compat_path, s3_eval_plan_path)
    if not m.gate_passed(compat, s3plan, s3_output):
        raise ValueError(f"S3 관문 compat PASS가 아니다: {compat}")
    if not ev_path.is_file():
        raise ValueError(f"S3 고정 평가 계획이 없다: {ev_path}")
    s3ev = m.load_eval_plan(ev_path, s3plan)
    records = m.load_records(s3plan, s3_output, s3plan["subsets"]["selection"])
    return s3plan, s3ev, records


def load_beguard(bg_plan_path, bg_output, *, bg_compat_path=None):
    """BE 보호 판 계획(선택 다시 계산) + 그 관문 compat PASS."""
    bgplan = bg.load_plan(bg_plan_path, recompute=True)
    compat = Path(bg_compat_path) if bg_compat_path else Path(bg_output) / "compat.json"
    if not m.gate_passed(compat, bgplan, bg_output):
        raise ValueError(f"BE 보호 판 관문 compat PASS가 아니다: {compat}")
    return bgplan


def d72_record_ids(d72plan) -> dict:
    """결정 72 계획에서 S3 정적 조건의 끔 작업 — {(크기, 조성, seed): task_id}."""
    out = {}
    for t in d72plan["tasks"]:
        if t["kind"] != "production" or t["item"] != OFF:
            continue
        for p in m.PAYLOADS:
            cond = cs.condition_key(dict(size=p, composition=t["composition"], arrival=m.ARRIVAL[p]))
            if t["condition"] == cond:
                out[(p, t["composition"], t["seed"])] = t["task_id"]
    want = {(p, c, s) for p in m.PAYLOADS for c in m.COMPOSITIONS for s in m.SELECTION_SEEDS}
    if set(out) != want:
        raise ValueError(f"결정 72 계획에 S3 정적 조건의 끔 작업이 다 있지 않다: 빠짐 {sorted(want - set(out))}")
    return out


def load_decision72(d72_plan_path, d72_output, *, d72_compat_path=None):
    """결정 72 계획 + 그 관문 PASS + S3 정적 조건의 끔 기록 18(검증 통과) → (계획, {키: 기록})."""
    d72plan = nb.load_plan(d72_plan_path)
    compat = Path(d72_compat_path) if d72_compat_path else Path(d72_output) / "compat.json"
    if not nb.gate_passed(compat, d72plan, d72_output):
        raise ValueError(f"결정 72 관문 compat PASS가 아니다: {compat}")
    ids = d72_record_ids(d72plan)
    records = cs.load_records(d72plan, d72_output, list(ids.values()))
    for tid, record in records.items():
        if not cs._rl_ok(d72_output, record):
            raise ValueError(f"결정 72 RL 부가 파일 누락·불일치: {tid}")
    return d72plan, {k: records[tid] for k, tid in ids.items()}


def d72_fixed(d72plan, d72_records) -> dict:
    return dict(experiment=nb.EXPERIMENT, plan_sha=nb.plan_sha(d72plan), git_commit=d72plan["git_commit"],
                records=[dict(payload=p, composition=c, seed=s, task_id=r["task"]["task_id"], result_sha=r["result_sha"])
                         for (p, c, s), r in sorted(d72_records.items(), key=lambda kv: (m.PAYLOADS.index(kv[0][0]),
                                                                                         kv[0][1], kv[0][2]))])


def create_plan(path, static_source, s3_plan_path, s3_output, bg_plan_path, bg_output, *, d72_plan_path=None,
                d72_output=None, s3_compat_path=None, s3_eval_plan_path=None, bg_compat_path=None,
                d72_compat_path=None) -> dict:
    """소스가 HEAD에 커밋돼 있을 때, S3 선택 단계·BE 보호 판 계획(·결정 72 기록)이 다 있을 때만 만든다."""
    cs.require_cpython("plan")
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        shown = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO, capture_output=True)
        if shown.returncode != 0 or cs.sha(shown.stdout) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    s3plan, s3ev, records = load_s3_selection(s3_plan_path, s3_output, s3_compat_path=s3_compat_path,
                                              s3_eval_plan_path=s3_eval_plan_path)
    bgplan = load_beguard(bg_plan_path, bg_output, bg_compat_path=bg_compat_path)
    d72 = None
    if static_source == "decision72":
        if d72_plan_path is None or d72_output is None:
            raise ValueError("--static-source decision72는 --d72-plan·--d72-output이 필요하다")
        d72plan, d72_records = load_decision72(d72_plan_path, d72_output, d72_compat_path=d72_compat_path)
        d72 = d72_fixed(d72plan, d72_records)
    value = plan_value(commit, sources, static_source, s3plan, s3ev, records, bgplan, d72)
    cs.immutable_json(path, value)
    return value


def load_plan(path, *, recompute=False) -> dict:
    """계획을 읽고 맞댄다. 언제나: 설계·작업 목록·묶음·수(부동소수 계산 없음 — PyPy `run`). `recompute=True`(CPython): 14항목
    입력에서 두 판의 선택을 다시 내어 실린 것과 같아야 한다."""
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("s3_menu_v2_off 계획이 아니다")
    source = plan.get("static_source")
    base = plan_base(plan)
    if source not in STATIC_SOURCES or plan.get("design") != design(source, base):
        raise ValueError("계획의 설계가 이 모듈의 고정 설계와 다르다")
    if (source == "decision72") != isinstance(plan.get("decision72"), dict):
        raise ValueError("계획의 정적 출처와 결정 72 고정이 맞지 않다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40 or not plan.get("source_sha"):
        raise ValueError("계획에 git commit·source SHA 누락")
    tasks = plan["tasks"]
    if tasks != _jl([_keyed({k: v for k, v in t.items() if k not in ("task_id", "task_key")}, i)
                     for i, t in enumerate(tasks)]):
        raise ValueError("계획 작업의 id·key가 내용과 맞지 않다")
    subs = subsets(tasks)
    if plan.get("subsets") != subs or plan.get("counts") != counts_of(tasks, subs):
        raise ValueError("계획의 묶음·수가 작업 목록에서 유도한 것과 다르다")
    shape = [(t["group"], t["kind"], t["payload"], t.get("composition"), t.get("scenario"), t.get("policy"),
              t.get("variant"), t["seed"]) for t in tasks]
    want = []
    want.append(("gate", "transition", REPLAY_EVAL["payload"], None, REPLAY_EVAL["scenario"], REPLAY_EVAL["policy"],
                 "replay", REPLAY_EVAL["seed"]))
    if source == "decision72":
        want += [("gate", "static", s["payload"], s["composition"], None, None, None, s["seed"]) for s in STATIC_REPLAYS]
    else:
        want += [("off_static", "static", p, c, None, None, None, s) for p in m.PAYLOADS for c in m.COMPOSITIONS
                 for s in m.SELECTION_SEEDS]
    want += [("off_transition", "transition", p, None, sc, "fixed", None, s) for p in m.PAYLOADS for sc in m.SCENARIOS
             for s in m.SELECTION_SEEDS]
    want += [("evaluation", "transition", p, None, sc, pol, v, s) for v in VARIANTS for p in m.PAYLOADS
             for sc in m.SCENARIOS for pol in CHANGED_POLICIES for s in m.EVAL_SEEDS]
    if shape != want:
        raise ValueError("계획의 작업 목록 모양이 이 모듈의 고정 목록과 다르다")
    if recompute:
        k14 = _jl(select_both(plan["k14_inputs"], base_items(base)))
        if (k14["original"], k14["beguard"], k14["guard"]) != (plan["k14_selection"]["original"],
                                                               plan["k14_selection"]["beguard"], plan["k14_guard"]):
            raise ValueError("계획의 14항목 선택이 실린 입력에서 다시 계산한 것과 다르다")
    return plan


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


def check_s3_and_bg(plan, s3plan, s3ev, bgplan) -> None:
    if (m.plan_sha(s3plan), m.eval_plan_sha(s3ev)) != (plan["s3"]["plan_sha"], plan["s3"]["eval_plan_sha"]):
        raise ValueError("S3 계획·평가 계획이 이 계획이 고정한 것과 다르다")
    if bg.plan_sha(bgplan) != plan["beguard"]["plan_sha"]:
        raise ValueError("BE 보호 판 계획이 이 계획이 고정한 것과 다르다")


def check_d72(plan, d72plan, d72_records) -> None:
    if _jl(d72_fixed(d72plan, d72_records)) != plan["decision72"]:
        raise ValueError("결정 72 계획·기록이 이 계획이 고정한 것과 다르다")


# ======================================================================
# 실행 — `s3_menu_v2`의 실행기 코드 객체에 이 모듈의 이름만 묶는다
# ======================================================================
def task_schedule(task, bindings=None):
    """작업의 일정. 정적 None, 끔 선택 전환 = 끔 셋, 평가 관문 재실행 = 계획의 일정, 평가 후보 = 고정 평가 계획."""
    if task["kind"] == "static":
        return None
    if task["stage"] == "selection":
        return [task["item"]] * 3
    if task["stage"] == "replay":
        return None if task["schedule"] is None else list(task["schedule"])
    if bindings is None or task["task_id"] not in bindings or bindings[task["task_id"]].get("schedule") is None:
        raise ValueError(f"평가 작업의 일정이 고정되지 않았다(freeze 먼저): {task['task_id']}")
    return list(bindings[task["task_id"]]["schedule"])


def expected_binding(task, eval_plan, eval_sha):
    """기록에 실을 고정. 평가 관문 재실행 = S3 기록과 같은 모양(S3 평가 계획 SHA·정책·일정), 평가 후보 = 이 모듈의 평가 계획."""
    if task["stage"] == "replay" and task["kind"] == "transition":
        return dict(eval_plan_sha=task["s3_eval_plan_sha"], policy=task["policy"], schedule=task["schedule"])
    if task["stage"] != "evaluation":
        return None
    if eval_plan is None:
        raise ValueError(f"평가 계획 없이 평가 기록을 검증할 수 없다: {task['task_id']}")
    b = eval_plan["bindings"][task["task_id"]]
    if b["action"] != "run":
        raise ValueError(f"{task['task_id']}: 고정 평가 계획이 이 칸을 실행으로 묶지 않았다({b['action']})")
    return dict(eval_plan_sha=eval_sha, policy=b["policy"], schedule=b["schedule"])


validate_completion = _rebind(m.validate_completion, "validate_completion", task_schedule=task_schedule)


def _worker(args):
    task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


execute_task = _rebind(m.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
load_records = _rebind(m.load_records, "load_records", validate_completion=validate_completion,
                       expected_binding=expected_binding)


def load_eval_plan(path, plan) -> dict:
    """고정 평가 계획을 읽고 내부 일관성을 본다(비교만 — 부동소수 계산 없음, PyPy `run`): 조성 최선 = 실린 정적 평균 최소, P1* = 실린
    점수 최소(BE 보호 판은 후보만), 일정·고정 = 선택과 계획의 14항목 참조에서 유도한 것."""
    value = cs.read_json(path)
    items = items15(plan_base(plan))
    if (value.get("format") != FORMAT or value.get("experiment") != EVAL_EXPERIMENT
            or value.get("plan_sha") != plan_sha(plan)):
        raise ValueError("평가 계획이 이 계획의 것이 아니다")
    if set(value.get("selection_records") or {}) != set(plan["subsets"]["selection"]):
        raise ValueError("평가 계획의 끔 선택 기록 목록이 계획과 다르다")
    for p in m.PAYLOADS:
        so, sg, g = value["selection"]["original"][str(p)], value["selection"]["beguard"][str(p)], value["guard"][str(p)]
        allowed = {c: [i for i in items if i not in g[c]["excluded"]] for c in m.COMPOSITIONS}
        for sel, cand in ((so, {c: items for c in m.COMPOSITIONS}), (sg, allowed)):
            for c in m.COMPOSITIONS:
                ms = sel["static_mean_us"][c]
                if set(ms) != set(items) or sel["p2_by_composition"][c] != min(cand[c], key=lambda i: (ms[i], items.index(i))):
                    raise ValueError(f"평가 계획의 조성 최선이 실린 정적 평균과 맞지 않다: {p} {c}")
        for s in m.SCENARIOS:
            if so["p2_schedule_by_scenario"][s] != m.p2_phase_schedule(items, so["static_mean_us"], so["p2_by_composition"],
                                                                       s)["schedule"]:
                raise ValueError(f"평가 계획의 원래 판 P2 일정이 맞지 않다: {p} {s}")
            if sg["p2_schedule_by_scenario"][s] != bg.p2_phase_schedule_guarded(
                    items, sg["static_mean_us"], sg["p2_by_composition"], s, allowed)["schedule"]:
                raise ValueError(f"평가 계획의 BE 보호 판 P2 일정이 맞지 않다: {p} {s}")
            sc = so["p1star_scores"][s]
            if so["p1star_by_scenario"][s] != min(items, key=lambda i: (sc[i], items.index(i))):
                raise ValueError(f"평가 계획의 원래 판 P1*가 실린 점수와 맞지 않다: {p} {s}")
            out = bg.p1star_excluded(g, s)
            scg = sg["p1star_scores"][s]
            if sg["p1star_by_scenario"][s] != min([i for i in items if i not in out], key=lambda i: (scg[i], items.index(i))):
                raise ValueError(f"평가 계획의 BE 보호 판 P1*가 실린 점수와 맞지 않다: {p} {s}")
    if value.get("bindings") != _jl(bindings_from(plan, value["selection"])):
        raise ValueError("평가 계획의 고정이 선택과 14항목 참조에서 유도한 것과 다르다")
    return value


run_tasks = _rebind(m.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources,
                    load_eval_plan=load_eval_plan, expected_binding=expected_binding,
                    validate_completion=validate_completion, task_schedule=task_schedule, execute_task=execute_task,
                    _worker=_worker, EXPERIMENT=EXPERIMENT)
#: `s3_menu_v2`에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "load_records": ("validate_completion", "expected_binding"),
    "validate_completion": ("task_schedule",),
    "run_tasks": ("load_plan", "verify_sources", "load_eval_plan", "expected_binding", "validate_completion",
                  "task_schedule", "execute_task", "_worker", "EXPERIMENT"),
    "check_schedule": ("item_parts",),
    "measure_transition": REBOUND_TRANSITION,
}


def effective_ids(plan, subset, eval_plan) -> list[str]:
    """`evaluation` = 평가 계획이 '실행'으로 묶은 후보, `cpython-crosscheck` = 계획의 정적·전환 + 끔 ↔ 켬 P2(평가 계획에서)."""
    if subset == "evaluation":
        return [tid for tid in plan["subsets"]["evaluation"] if eval_plan["bindings"][tid]["action"] == "run"]
    if subset == "cpython-crosscheck":
        return list(plan["subsets"]["cpython-crosscheck"]) + list(eval_plan["crosscheck_extra"])
    return list(plan["subsets"][subset])


def run(plan_path, output, *, subset=None, task_ids=None, eval_plan_path=None, compat_path=None, **kw) -> dict:
    """`run_tasks` 앞단 — `evaluation`·`cpython-crosscheck` 묶음은 고정 평가 계획에서 실제로 돌릴 작업만 고른다.

    `cpython-crosscheck`는 관문 작업(평가 재실행, decision72면 정적 재실행)을 담을 수 있다. 그 CPython 기록은 합 유래 실수 때문에
    본실행 관문 기록과 SHA가 다를 수 있어, `run_tasks`의 폴더별 관문 확인(이 폴더의 관문 기록 = 보고의 기록)이 재개를 막는다. 그래서
    이 묶음은 **본실행 관문 보고가 이 계획의 PASS인지**를 여기서 직접 보고(폴더 대조 없이), `run_tasks`의 그 확인은 끈다."""
    if subset in ("evaluation", "cpython-crosscheck"):
        plan = load_plan(plan_path)
        ev_path = Path(eval_plan_path) if eval_plan_path else Path(output) / "eval_plan.json"
        if not ev_path.is_file():
            raise ValueError(f"{subset}는 고정 평가 계획이 있어야 고를 수 있다 — `freeze` 먼저 (평가 계획 {ev_path})")
        ids = effective_ids(plan, subset, load_eval_plan(ev_path, plan))
        if not ids:
            return dict(done=0, assigned=0, failed_this_run=[], failed_earlier=[], stopped=False)
        if subset == "cpython-crosscheck":
            report = Path(compat_path) if compat_path else Path(output) / "compat.json"
            if not m.gate_passed(report, plan):
                raise ValueError(f"관문 compat PASS 전에는 교차 확인을 돌리지 않는다 (보고 {report})")
            return run_tasks(plan_path, output, task_ids=",".join(ids), eval_plan_path=ev_path, compat_path=report,
                             require_gate=False, **kw)
        return run_tasks(plan_path, output, task_ids=",".join(ids), eval_plan_path=ev_path, compat_path=compat_path, **kw)
    return run_tasks(plan_path, output, subset=subset, task_ids=task_ids, eval_plan_path=eval_plan_path,
                     compat_path=compat_path, **kw)


# ======================================================================
# compat — 평가 관문 재실행 대 S3 기록, 정적 관문 재실행 대 결정 72 기록
# ======================================================================
def compare_eval_replay(task, record, rl, old_record, old_rl) -> list[dict]:
    rows = cs.compare_fields("result", nb.cf._without(record["result"], ("task",)), nb.cf._without(old_record["result"], ("task",)))
    rows += cs.compare_fields("rl_series", nb.cf._without(rl, nb.cf.RL_IDENTITY_KEYS),
                              nb.cf._without(old_rl, nb.cf.RL_IDENTITY_KEYS))
    axes = ("kind", "payload", "size", "arrival", "be_mode", "scenario", "policy", "item", "name", "seed", "episode_us",
            "warmup_us", "window_us")
    rows += cs.compare_fields("task", {k: task.get(k) for k in axes}, {k: old_record["task"].get(k) for k in axes})
    rows += cs.compare_fields("binding", {"b": record["binding"]}, {"b": old_record["binding"]})
    return rows


def compare_static_replay(task, record, rl, old_record, old_rl) -> list[dict]:
    rows = cs.compare_fields("result", nb.cf._without(record["result"], nb.REPLAY_EXCLUDED_KEYS),
                             nb.cf._without(old_record["result"], nb.REPLAY_EXCLUDED_KEYS))
    rows += cs.compare_fields("rl_series", nb.cf._without(rl, nb.RL_IDENTITY_KEYS), nb.cf._without(old_rl, nb.RL_IDENTITY_KEYS))
    rows += cs.compare_fields("task", dict({k: task[k] for k in nb.REPLAY_TASK_AXES}, item=task["item"]),
                              dict({k: old_record["task"][k] for k in nb.REPLAY_TASK_AXES}, item=old_record["task"]["item"]))
    edca = {"aifsn": {"BE": OFF_BE_AIFSN}}
    new, old = record["result"]["applied_actions"], old_record["result"]["applied_actions"]
    shape = (len(new) == len(old) == 1 and new[0]["window"] == old[0]["window"] == 1
             and new[0]["action"] == {"kind": "scoped", "bss": {"0": {"edca": edca}}, "sta": {"0": {"edca": edca}},
                                      "pedca_members": "off"}
             and old[0]["action"] == {"kind": "scoped", "bss": {"0": {"edca": edca, "pedca_enabled": False}},
                                      "sta": {"0": {"edca": edca}}})
    rows.append(dict(field="expected_difference.applied_actions(new env key 7 'off', decision 72 BSS pedca_enabled False)",
                     mode="exact", equal=shape, new=new, old=old))
    return rows


def _summarize_rows(rows) -> tuple[dict, list, list]:
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return modes, [r for r in rows if not r["equal"]], [r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]]


def run_compat(plan_path, output, s3_plan_path, s3_output, *, s3_eval_plan_path=None, d72_plan_path=None,
               d72_output=None, d72_compat_path=None, report=None) -> tuple[int, dict]:
    """관문 비교. 0 = PASS, 1 = 불일치·오류, 3 = 관문 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path, recompute=True)
    s3plan = m.load_plan(s3_plan_path)
    s3_output, _, ev_path = _s3_paths(s3_output, None, s3_eval_plan_path)
    s3ev = m.load_eval_plan(ev_path, s3plan)
    if (m.plan_sha(s3plan), m.eval_plan_sha(s3ev)) != (plan["s3"]["plan_sha"], plan["s3"]["eval_plan_sha"]):
        raise ValueError("S3 계획·평가 계획이 이 계획이 고정한 것과 다르다")
    d72_records = None
    if plan["static_source"] == "decision72":
        if d72_plan_path is None or d72_output is None:
            raise ValueError("정적 출처 decision72의 compat은 --d72-plan·--d72-output이 필요하다")
        d72plan, d72_records = load_decision72(d72_plan_path, d72_output, d72_compat_path=d72_compat_path)
        check_d72(plan, d72plan, d72_records)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    gate = list(plan["subsets"]["gate"])
    records = load_records(plan, output, gate, require_all=False)
    errors, comparisons = [], []
    for tid in gate:
        if tid not in records:
            continue
        task = tasks[tid]
        try:
            rl = cs.read_gzip_json(Path(output) / records[tid]["rl_series"]["path"])
            if task["kind"] == "transition":
                old = m.load_records(s3plan, s3_output, [task["original_task_id"]], eval_plan=s3ev)[task["original_task_id"]]
                old_rl = cs.read_gzip_json(s3_output / old["rl_series"]["path"])
                rows = compare_eval_replay(task, records[tid], rl, old, old_rl)
                source = dict(kind="s3", task_id=old["task"]["task_id"], result_sha=old["result_sha"])
            else:
                old = d72_records[(task["payload"], task["composition"], task["seed"])]
                old_rl = cs.read_gzip_json(Path(d72_output) / old["rl_series"]["path"])
                rows = compare_static_replay(task, records[tid], rl, old, old_rl)
                source = dict(kind="decision72", task_id=old["task"]["task_id"], result_sha=old["result_sha"])
            modes, mismatches, sum_diffs = _summarize_rows(rows)
            comparisons.append(dict(
                task_id=tid, kind=task["kind"], payload=task["payload"], seed=task["seed"],
                composition=task.get("composition"), scenario=task.get("scenario"), policy=task.get("policy"),
                original=source, new_result_sha=records[tid]["result_sha"],
                fingerprint_equal=records[tid]["result"]["fingerprint"] == old["result"]["fingerprint"],
                compared_fields_by_mode=modes, equal=bool(rows) and not mismatches, mismatches=mismatches,
                sum_derived_differences=sum_diffs,
                sanity=(nb.sanity_counts(records[tid]["result"], rl, task["warmup_us"], cs.BIN_US)
                        if task["kind"] == "static" else None),
                new_interpreter=records[tid]["runtime"].get("python_implementation"),
                original_interpreter=old["runtime"].get("python_implementation")))
        except Exception as exc:
            errors.append(dict(task_id=tid, error=repr(exc)))
    missing = [tid for tid in gate if tid not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status, checked_utc=cs.utc_now(),
                 targets=len(gate), compared=len(comparisons), missing=missing, mismatched=mismatched, errors=errors,
                 s3=dict(plan_sha=plan["s3"]["plan_sha"], eval_plan_sha=plan["s3"]["eval_plan_sha"],
                         output=str(s3_output.resolve())),
                 decision72=None if d72_records is None else dict(plan_sha=plan["decision72"]["plan_sha"],
                                                                 output=str(Path(d72_output).resolve())),
                 rule=plan["design"]["replay"], comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# freeze — 끔 선택 기록 + (결정 72 기록) → 두 판의 K = 15 선택 → 평가 고정
# ======================================================================
def off_values(plan, records, d72_records=None) -> tuple[dict, dict, dict]:
    """끔 기록 → (정적 p95, 정적 BE 성공 바이트, 전환 구간 p95). 정적은 출처(새 기록 또는 결정 72 기록)에서."""
    static, be, trans = {}, {}, {}
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    for tid in plan["subsets"]["selection"]:
        t, r = tasks[tid], records[tid]["result"]
        if t["kind"] == "static":
            static[(t["payload"], t["composition"], t["seed"])] = r["secondary"]["harness_worst_vo_p95_us"]
            be[(t["payload"], t["composition"], t["seed"])] = r["be"]["model_success_bytes"]
        else:
            trans[(t["payload"], t["scenario"], t["seed"])] = [p["worst_vo_p95_us"] for p in r["phases"]]
    if plan["static_source"] == "decision72":
        for key, rec in d72_records.items():
            static[key] = rec["result"]["secondary"]["harness_worst_vo_p95_us"]
            be[key] = rec["result"]["be"]["model_success_bytes"]
    return static, be, trans


def bindings_from(plan, selection) -> dict:
    """평가 후보마다 고정: 일정, 그리고 같은 정책·같은 일정의 기록이 있으면 재사용(출처), 없으면 실행(모듈 독스트링 "평가")."""
    sched = schedules_by_variant(selection)
    ref = {(r["payload"], r["scenario"], r["policy"], r["seed"]): r for r in plan["k14_reference"]}
    out, run_of = {}, {}
    for t in plan["tasks"]:
        if t["stage"] != "evaluation":
            continue
        key = (t["payload"], t["scenario"], t["policy"], t["seed"])
        r = ref[key]
        schedule = sched[t["variant"]][str(t["payload"])][t["scenario"]][t["policy"]]
        k14 = r[t["variant"]]["schedule"]
        options = ([(r["original"]["schedule"], r["original"]["source"]), (r["beguard"]["schedule"], r["beguard"]["source"])]
                   if t["variant"] == "original" else
                   [(r["beguard"]["schedule"], r["beguard"]["source"]), (r["original"]["schedule"], r["original"]["source"])])
        if t["variant"] == "beguard" and key in run_of:
            options.append(run_of[key])
        source = next((src for sch, src in options if sch == schedule), None)
        action = "run" if source is None else "reuse"
        if action == "run":
            source = ["off", t["task_id"]]
            if t["variant"] == "original":
                run_of[key] = (schedule, source)
        out[t["task_id"]] = dict(variant=t["variant"], policy=t["policy"], schedule=schedule, k14_schedule=k14,
                                 changed=schedule != k14, action=action, source=source)
    return out


def crosscheck_extra(plan, bindings) -> list[str]:
    """끔 ↔ 켬 P2 하나(seed 21, 실행 칸 중 계획 순서 처음) — 없으면 실행 칸 중 seed 21 처음, 그것도 없으면 평가 관문 재실행."""
    run = [t for t in plan["tasks"] if t["stage"] == "evaluation" and bindings[t["task_id"]]["action"] == "run"]
    switch = [t for t in run if t["policy"] == "P2" and t["seed"] == CROSSCHECK_EVAL_SEED
              and has_off(bindings[t["task_id"]]["schedule"]) and not all(is_off(x) for x in bindings[t["task_id"]]["schedule"])]
    if switch:
        return [switch[0]["task_id"]]
    any21 = [t for t in run if t["seed"] == CROSSCHECK_EVAL_SEED]
    if any21:
        return [any21[0]["task_id"]]
    return [plan["subsets"]["gate"][0]]


def eval_plan_value(plan, inputs15, selection, selection_records, d72_records) -> dict:
    bindings = bindings_from(plan, selection)
    runs = sum(1 for b in bindings.values() if b["action"] == "run")
    return _jl(dict(format=FORMAT, experiment=EVAL_EXPERIMENT, plan_sha=plan_sha(plan), inputs=inputs15,
                    guard=selection["guard"], selection=dict(original=selection["original"], beguard=selection["beguard"]),
                    selection_records=selection_records, decision72_records=d72_records, bindings=bindings,
                    crosscheck_extra=crosscheck_extra(plan, bindings), off_share=off_share(selection),
                    counts=dict(evaluation_runs=runs, evaluation_reused=len(bindings) - runs,
                                changed_cells=sum(1 for b in bindings.values() if b["changed"]),
                                max_evaluation_runs=plan["counts"]["max_evaluation_runs"])))


def eval_plan_sha(value) -> str:
    return cs.sha(cs.canonical(value))


def compute_selection(plan, records, d72_records=None) -> tuple[dict, dict]:
    """끔 기록 → 15항목 입력과 두 판의 선택. 끔을 뺀 재계산 = 계획의 14항목 선택(정확히)."""
    static, be, trans = off_values(plan, records, d72_records)
    inputs15 = _jl(merge_inputs(plan["k14_inputs"], selection_inputs_off(static, be, trans)))
    base = plan_base(plan)
    if restrict_inputs(inputs15, base_items(base)) != plan["k14_inputs"]:
        raise ValueError("15항목 입력에서 끔을 뺀 것이 계획의 14항목 입력과 다르다")
    k14 = _jl(select_both(plan["k14_inputs"], base_items(base)))
    if (k14["original"], k14["beguard"]) != (plan["k14_selection"]["original"], plan["k14_selection"]["beguard"]):
        raise ValueError("끔을 뺀 재계산이 고정된 14항목 선택과 다르다")
    return inputs15, _jl(select_both(inputs15, items15(base)))


def freeze(plan_path, output, *, compat_path=None, eval_plan_path=None, d72_plan_path=None, d72_output=None,
           d72_compat_path=None) -> dict:
    """관문 PASS + 끔 선택 기록 전부(+ 결정 72 기록) → 두 판의 K = 15 선택 → 평가 계획 고정(한 번 쓰면 바꾸지 않는다)."""
    cs.require_cpython("freeze")
    plan = load_plan(plan_path, recompute=True)
    output = Path(output)
    report = Path(compat_path) if compat_path else output / "compat.json"
    if not m.gate_passed(report, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {report}")
    d72_records = d72_shas = None
    if plan["static_source"] == "decision72":
        if d72_plan_path is None or d72_output is None:
            raise ValueError("정적 출처 decision72의 freeze는 --d72-plan·--d72-output이 필요하다")
        d72plan, d72_records = load_decision72(d72_plan_path, d72_output, d72_compat_path=d72_compat_path)
        check_d72(plan, d72plan, d72_records)
        d72_shas = {r["task_id"]: r["result_sha"] for r in plan["decision72"]["records"]}
    records = load_records(plan, output, plan["subsets"]["selection"])
    inputs15, selection = compute_selection(plan, records, d72_records)
    value = eval_plan_value(plan, inputs15, selection, {tid: records[tid]["result_sha"] for tid in sorted(records)}, d72_shas)
    path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    cs.immutable_json(path, value)
    return value


# ======================================================================
# crosscheck — 계획의 정적·전환 + 끔 ↔ 켬 P2(평가 계획에서)
# ======================================================================
def crosscheck(plan_path, dir_a, dir_b, report=None, eval_plan_path=None) -> tuple[int, dict]:
    """교차 확인 작업을 두 폴더에서 비교한다(`s3_menu_v2.crosscheck`와 같은 규칙 — 결과·RL 부가 파일 정확히, 합 유래 실수만 1e-12,
    작업이 두 폴더에 다 있어야 PASS). 작업 = `effective_ids(…, "cpython-crosscheck", 평가 계획)`."""
    cs.require_cpython("crosscheck")
    plan = load_plan(plan_path)
    ev_path = Path(eval_plan_path) if eval_plan_path else Path(dir_a) / "eval_plan.json"
    eval_plan = load_eval_plan(ev_path, plan)
    ids = effective_ids(plan, "cpython-crosscheck", eval_plan)
    a = load_records(plan, dir_a, ids, require_all=False, eval_plan=eval_plan)
    b = load_records(plan, dir_b, ids, require_all=False, eval_plan=eval_plan)
    shared = [tid for tid in ids if tid in a and tid in b]
    comparisons = []
    for tid in shared:
        rows = cs.compare_fields("result", a[tid]["result"], b[tid]["result"])
        rl_a, rl_b = (cs.read_gzip_json(Path(d) / r[tid]["rl_series"]["path"]) for d, r in ((dir_a, a), (dir_b, b)))
        rows += cs.compare_fields("rl_series", rl_a, rl_b)
        rows += cs.compare_fields("binding", {"b": a[tid]["binding"]}, {"b": b[tid]["binding"]})
        modes, mismatches, sum_diffs = _summarize_rows(rows)
        comparisons.append(dict(
            task_id=tid, name=a[tid]["task"]["name"], kind=a[tid]["task"]["kind"], seed=a[tid]["task"]["seed"],
            equal=not mismatches, mismatches=mismatches, compared_fields_by_mode=modes,
            result_sha_a=a[tid]["result_sha"], result_sha_b=b[tid]["result_sha"], sum_derived_differences=sum_diffs,
            interpreter_a={k: a[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            interpreter_b={k: b[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            wall_s_a=a[tid]["runtime"]["wall_s"], wall_s_b=b[tid]["runtime"]["wall_s"]))
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    missing = [tid for tid in ids if tid not in shared]
    status = "PASS" if shared and not mismatched and not missing else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), eval_plan_sha=eval_plan_sha(eval_plan),
                 status=status, checked_utc=cs.utc_now(), dir_a=str(Path(dir_a).resolve()), dir_b=str(Path(dir_b).resolve()),
                 expected=ids, shared=shared, missing=missing, mismatched=mismatched,
                 rule=("all crosscheck tasks present in both; exact except sum_derived_rel_1e-12: "
                       + ", ".join(sorted(cs.SUM_DERIVED_FLOAT_KEYS))),
                 comparisons=comparisons, interpreter=cs.interpreter())
    if report is not None:
        cs.atomic_json(report, value)
    return (0 if status == "PASS" else 1), value


def check_crosscheck_report(cross, plan, eval_plan, records) -> dict:
    # 표준 타이밍 재실행(결정 129 D4 (나)): `rerun_chain.py skip-crosscheck`가 만든 이 계획의 생략 기록이면 이유·근거를
    # 요약에 싣는다. 다른 계획의 생략 기록·형식 오류는 ValueError.
    skipped = rc.crosscheck_skip(cross, plan_sha(plan))
    if skipped is not None:
        return dict(skipped, dir_b=None, interpreters_b=[])
    ids = effective_ids(plan, "cpython-crosscheck", eval_plan)
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != plan_sha(plan)
            or cross.get("eval_plan_sha") != eval_plan_sha(eval_plan) or cross.get("expected") != ids
            or cross.get("shared") != ids or cross.get("missing") or cross.get("mismatched")):
        raise ValueError("crosscheck가 이 계획·평가 계획의 교차 확인 작업 전부 PASS가 아니다")
    for c in cross["comparisons"]:
        if not c["equal"] or records[c["task_id"]]["result_sha"] != c["result_sha_a"]:
            raise ValueError(f"crosscheck 뒤 본실행 기록이 바뀜: {c['task_id']}")
    return dict(status=cross["status"], checked_utc=cross["checked_utc"], dir_b=cross["dir_b"],
                interpreters_b=sorted({c["interpreter_b"]["python_implementation"] for c in cross["comparisons"]}))


# ======================================================================
# summarize — 두 판 × K14·K15 나란히(CPython)
# ======================================================================
#: K = 15 평가 표 — `s3_menu_v2.evaluation_tables` 코드 그대로, 항목 이름만 끔을 아는 판.
evaluation_tables = _rebind(m.evaluation_tables, "evaluation_tables", item_name=item_name)


def _as_eval_record(record) -> dict:
    """기록 → `evaluation_tables`가 읽는 모양(task = 결과의 측정 작업, result)."""
    return dict(task=record["result"]["task"], result=record["result"])


def k15_record_set(plan, eval_plan, variant, s3_records, bg_records, off_records) -> dict:
    """K = 15 한 판의 평가 기록 묶음: P0·AGILE = S3 기록, P1*·P2 = 고정의 출처(S3·BE 보호 판·이 모듈)."""
    by_cell = {}
    for t in plan["tasks"]:
        if t["stage"] != "evaluation" or t["variant"] != variant:
            continue
        kind, tid = eval_plan["bindings"][t["task_id"]]["source"]
        src = {"s3": s3_records, "beguard": bg_records, "off": off_records}[kind][tid]
        by_cell[(t["payload"], t["scenario"], t["policy"], t["seed"])] = _as_eval_record(src)
    out = {}
    for tid, record in s3_records.items():
        t = record["task"]
        if t["stage"] != "evaluation":
            continue
        key = (t["payload"], t["scenario"], t["policy"], t["seed"])
        out[tid] = by_cell.get(key, record)
    if len(out) != len(m.PAYLOADS) * len(m.SCENARIOS) * len(m.EVAL_POLICIES) * len(m.EVAL_SEEDS):
        raise ValueError("평가 기록 수가 계획과 다르다")
    return out


def load_s3_all(plan, s3_plan_path, s3_output, *, s3_compat_path=None, s3_eval_plan_path=None):
    """S3 계획·평가 계획·선택+평가 기록 전부(검증 통과, 이 계획이 고정한 것)."""
    s3plan = m.load_plan(s3_plan_path)
    s3_output, compat, ev_path = _s3_paths(s3_output, s3_compat_path, s3_eval_plan_path)
    if not m.gate_passed(compat, s3plan, s3_output):
        raise ValueError(f"S3 관문 compat PASS가 아니다: {compat}")
    s3ev = m.load_eval_plan(ev_path, s3plan)
    if (m.plan_sha(s3plan), m.eval_plan_sha(s3ev)) != (plan["s3"]["plan_sha"], plan["s3"]["eval_plan_sha"]):
        raise ValueError("S3 계획·평가 계획이 이 계획이 고정한 것과 다르다")
    records = m.load_records(s3plan, s3_output, s3plan["subsets"]["selection"] + s3plan["subsets"]["evaluation"], eval_plan=s3ev)
    shas = {tid: records[tid]["result_sha"] for tid in sorted(s3plan["subsets"]["selection"])}
    if shas != plan["s3"]["selection_records"]:
        raise ValueError("S3 선택 기록이 이 계획이 고정한 것과 다르다")
    return s3plan, s3ev, records, s3_output


def load_bg_all(plan, bg_plan_path, bg_output, *, bg_compat_path=None):
    bgplan = load_beguard(bg_plan_path, bg_output, bg_compat_path=bg_compat_path)
    if bg.plan_sha(bgplan) != plan["beguard"]["plan_sha"]:
        raise ValueError("BE 보호 판 계획이 이 계획이 고정한 것과 다르다")
    ids = [t["task_id"] for t in bgplan["tasks"]]
    return bgplan, bg.load_records(bgplan, bg_output, ids)


def k14_vs_k15(k14_comp, k15_comp) -> list[dict]:
    """구간마다 K14·K15의 P1*·P2 항목·p95·관문 — 한 판."""
    rows = []
    for p in m.REPORT_PAYLOADS:
        for s in m.SCENARIOS:
            for label in m.phase_labels(s):
                a, b = k14_comp[p][s]["phases"][label], k15_comp[p][s]["phases"][label]
                rows.append(dict(payload=int(p), scenario=s, phase=label, composition=a["composition"],
                                 k14=dict(p1star=a["policies"]["P1star"]["item"], p2=a["policies"]["P2"]["item"],
                                          p1star_p95=a["gate"]["p1star_p95_us"]["mean"], p2_p95=a["gate"]["p2_p95_us"]["mean"],
                                          gate=a["gate"]["gate_numeric_conditions_met"]),
                                 k15=dict(p1star=b["policies"]["P1star"]["item"], p2=b["policies"]["P2"]["item"],
                                          p1star_p95=b["gate"]["p1star_p95_us"]["mean"], p2_p95=b["gate"]["p2_p95_us"]["mean"],
                                          gate=b["gate"]["gate_numeric_conditions_met"])))
    return rows


def summary_rows(variants) -> list[dict]:
    rows = []
    for v in VARIANTS:
        for menu in ("k14", "k15"):
            comp = variants[v][menu]["comparison"]
            for payload in m.PAYLOADS:
                for scen in m.SCENARIOS:
                    block = comp[str(payload)][scen]
                    for label, ph in block["phases"].items():
                        for pol in REPORT_POLICIES:
                            x = ph["policies"][pol]
                            rows.append(dict(variant=v, menu=menu, payload=payload, scenario=scen, phase=label,
                                             composition=ph["composition"], be_active=ph["be_active"], policy=pol,
                                             item=x["item_name"], off=None if x["item"] is None else is_off(x["item"]),
                                             be_aifsn=None if x["item"] is None else item_parts(x["item"])[1],
                                             p95=x["p95_us"], p95_values=x["p95_seed_values"],
                                             delta_vs_p2=x["vs_p2"]["paired_delta_us"],
                                             relative_regret_vs_p2_pct=x["vs_p2"]["relative_regret_pct"],
                                             gate_met=ph["gate"]["gate_numeric_conditions_met"] if pol == "P1star" else None,
                                             be_bytes=x["be_success_bytes"], be_bytes_vs_p0=x["be_success_bytes_vs_p0"],
                                             group=None))
                    for pol in REPORT_POLICIES:
                        w = block["whole"][pol]
                        rows.append(dict(variant=v, menu=menu, payload=payload, scenario=scen, phase="whole",
                                         composition=None, be_active=None, policy=pol, item=None, off=None, be_aifsn=None,
                                         p95=None, p95_values=None, delta_vs_p2=None, relative_regret_vs_p2_pct=None,
                                         gate_met=None, be_bytes=w["be_success_bytes"],
                                         be_bytes_vs_p0=w["be_success_bytes_vs_p0"],
                                         group=block["group_completion_p95_us"][pol]))
    return rows


CSV_COLUMNS = ("variant", "menu", "payload", "scenario", "phase", "composition", "be_active", "policy", "item", "off",
               "be_aifsn", "p95_mean_us", "p95_ci95_low_us", "p95_ci95_high_us", "p95_seed19_us", "p95_seed20_us",
               "p95_seed21_us", "p95_seed22_us", "p95_seed23_us", "delta_vs_p2_mean_us", "delta_vs_p2_ci95_low_us",
               "delta_vs_p2_ci95_high_us", "relative_regret_vs_p2_pct", "gate_met", "be_success_bytes_mean",
               "be_bytes_vs_p0_pct", "be_bytes_flag_decrease_10pct", "group_completion_p95_mean_us",
               "group_completion_p95_ci95_low_us", "group_completion_p95_ci95_high_us")


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    cell = m._cell
    for r in rows:
        p, d, g = r["p95"], r["delta_vs_p2"], r["group"]
        seeds = r["p95_values"] or [None] * len(m.EVAL_SEEDS)
        writer.writerow([cell(x) for x in (
            r["variant"], r["menu"], r["payload"], r["scenario"], r["phase"], r["composition"], r["be_active"], r["policy"],
            r["item"], r["off"], r["be_aifsn"], p and p["mean"], p and p["ci95_low"], p and p["ci95_high"], *seeds,
            d and d["mean"], d and d["ci95_low"], d and d["ci95_high"], r["relative_regret_vs_p2_pct"], r["gate_met"],
            r["be_bytes"]["mean"], r["be_bytes_vs_p0"]["relative_change_pct"], r["be_bytes_vs_p0"]["flag_decrease_10pct"],
            g and g["mean"], g and g["ci95_low"], g and g["ci95_high"])])
    return buffer.getvalue()


def _sched_text(names, schedule, inherited=None):
    return bg._sched_text(names, schedule, inherited)


def _menu_k_text(text: str, d: dict) -> str:
    """요약 글의 메뉴 크기 표기를 계획의 바탕에 맞춘다. 13 µs 바탕(14 + 끔)이면 글자 그대로, 메뉴 v3 바탕(12 + 끔, 결정 135 ①)이면
    "K14"·"K = 14"·"14항목" → 12, "K15"·"K = 15"·"15항목" → 13, "메뉴 v2" → "메뉴 v3". JSON 키(`k14`·`k15` = 끔 없음·끔 있음)는 그대로다."""
    if "base_item_set" not in d:
        return text
    kb, kk = len(d["items"]) - 1, len(d["items"])
    for old, new in (("K14", f"K{kb}"), ("K15", f"K{kk}"), ("K = 14", f"K = {kb}"), ("K = 15", f"K = {kk}"),
                     ("14항목", f"{kb}항목"), ("15항목", f"{kk}항목"), ("메뉴 v2", "메뉴 v3")):
        text = text.replace(old, new)
    return text


def markdown(value) -> str:
    """사람이 읽는 한국어 요약 초안. 수치 정본은 summary.json. 두 판 중 어느 판을 쓸지, 끔을 어떻게 읽을지는 고르지 않는다."""
    names = value["item_names"]
    ms, ci_ms, pct, mb = m._ms, m._ci_ms, m._pct, m._mb
    lines = ["# 메뉴 K = 15 S3 상한 — P-EDCA 끔 항목을 더한 재측정 요약 초안 (결정 83, 저자 검토 전)", "",
             f"계획 SHA `{value['plan_sha']}` · 평가 계획 SHA `{value['eval_plan_sha']}` · S3 계획 SHA `{value['s3_plan_sha']}` · "
             f"BE 보호 판 계획 SHA `{value['beguard_plan_sha']}` · 정적 출처 **{value['static_source']}** · 관문 "
             f"{value['provenance']['compat']['status']} · 교차 확인 {value['provenance']['crosscheck']['status']} · 계산 "
             f"{value['interpreter']['python_implementation']} {value['interpreter']['python_version']}", "",
             "**K = 14** = 결과 전에 고정한 메뉴 v2 × BE AIFSN {3, 5}의 상한(원래 판 `s3_menu_v2`, BE 보호 판 `s3_menu_v2_beguard`). "
             "**K = 15** = 같은 기록에 **OFF**(= P-EDCA 끔 + BE AIFSN 3, `nopedca_be3`, 결정 72 대조의 `OFF+BE3`)를 더해 같은 규칙으로 "
             "다시 고른 것(동률 = 항목 순서, OFF가 마지막; 결정 66 이어받기 — OFF에는 BE 짝이 없다; 결정 74 보호는 BE AIFSN 5 항목만 "
             "빼므로 OFF는 빠지지 않는다). 일정이 같은 칸은 기존 기록을 쓰고, 바뀐 칸만 seed 19–23을 새로 돌렸다. 지연 = 구간 최악 "
             "VO STA p95(ms), CI95 t = 2.776(n = 5).", "",
             "**두 판 중 어느 판을 쓸지, 끔 선택을 어떻게 해석할지는 저자가 정한다 — 이 요약은 고르지 않는다.** 켬·끔 선택은 파라미터 "
             "조정과 따로 읽는다(결정 83 비고, `ParamAction.pedca_enabled` AS-2 주석).", ""]
    lines += ["## 1. 결정 69 읽기 — 판·메뉴마다", ""]
    for v in VARIANTS:
        for menu in ("k14", "k15"):
            r = value["variants"][v][menu]
            lines.append(f"- {VARIANT_NAMES[v]} · K = {14 if menu == 'k14' else 15}: {r['decision69']['text']} "
                         f"(결정 29 보고 이름 **{r['decision29']['category']}**)")
        same = value["variants"][v]["k14"]["decision69"]["rl_training"] == value["variants"][v]["k15"]["decision69"]["rl_training"]
        lines.append(f"  - K = 14 대 K = 15의 결정 69 읽기는 {'같다' if same else '**다르다**'}.")
    lines.append("")
    lines += ["## 2. OFF 정적 기준 (seed 1–3)", "",
              f"정적 출처: {value['static_source']}"
              + (" — 결정 72 대조 기록(관문 재실행 2개가 이 모듈의 정적 끔 경로와 정확히 같음을 확인한 뒤)." if value["static_source"]
                 == "decision72" else " — 이 모듈의 정적 끔 경로로 새로 돈 18회."), "",
              "| 크기 | 조성 | OFF 정적 ms | K14 원래 판 조성 최선 (ms) | K15 원래 판 조성 최선 | K15 BE 보호 판 조성 최선 |",
              "|---|---|---|---|---|---|"]
    for payload in m.REPORT_PAYLOADS:
        so14 = value["k14_selection"]["original"][payload]
        so, sg = value["selection"]["original"][payload], value["selection"]["beguard"][payload]
        for c in m.COMPOSITIONS:
            lines.append(f"| {payload} B | {c} | {ms(so['static_mean_us'][c][OFF])} | {names[so14['p2_by_composition'][c]]} "
                         f"({ms(so14['static_reference_mean_us'][c])}) | {names[so['p2_by_composition'][c]]} "
                         f"({ms(so['static_reference_mean_us'][c])}) | {names[sg['p2_by_composition'][c]]} "
                         f"({ms(sg['static_reference_mean_us'][c])}) |")
    lines.append("")
    lines += ["## 3. 선택 — 두 판 × K14·K15", "",
              "| 크기 | 시나리오 | 판 | K14 P1\\* | K15 P1\\* | K14 P2 | K15 P2 |", "|---|---|---|---|---|---|---|"]
    for payload in m.REPORT_PAYLOADS:
        for s in m.SCENARIOS:
            for v in VARIANTS:
                a, b = value["k14_selection"][v][payload], value["selection"][v][payload]
                lines.append(f"| {payload} B | {s} | {VARIANT_NAMES[v]} | {names[a['p1star_by_scenario'][s]]} | "
                             f"{names[b['p1star_by_scenario'][s]]} | "
                             f"{_sched_text(names, a['p2_schedule_by_scenario'][s], a['p2_be_inherited_by_scenario'][s])} | "
                             f"{_sched_text(names, b['p2_schedule_by_scenario'][s], b['p2_be_inherited_by_scenario'][s])} |")
    lines.append("")
    lines += ["## 4. OFF 선택 비율(켬·끔, 결정 83 비고)", "",
              "| 판 | 크기 | 조성 최선이 OFF | P1\\*가 OFF | P2의 OFF 구간 | 끔 ↔ 켬 전환 |", "|---|---|---|---|---|---|"]
    for v in VARIANTS:
        for payload in m.REPORT_PAYLOADS:
            o = value["off_share"][v][payload]
            lines.append(f"| {VARIANT_NAMES[v]} | {payload} B | {', '.join(o['composition_best_off']) or '없음'} | "
                         f"{', '.join(s for s, x in o['p1star_off'].items() if x) or '없음'} | "
                         f"{o['p2_off_phases']}/{o['p2_phases']} | {o['p2_membership_switches']} |")
    lines.append("")
    lines += ["## 5. 일정이 바뀐 칸과 새 실행", ""]
    counts = value["evaluation_counts"]
    lines += [f"평가 후보 {len(value['bindings'])}칸 중 일정이 K = 14와 다른 칸 {counts['changed_cells']}, 새 실행 "
              f"{counts['evaluation_runs']}회(최대 {counts['max_evaluation_runs']}), 기존 기록 재사용 {counts['evaluation_reused']}.", ""]
    for row in value["schedule_changes"]:
        lines.append(f"- {VARIANT_NAMES[row['variant']]} {row['payload']} B {row['scenario']} {row['policy']}: "
                     f"{_sched_text(names, row['k14'])} ⇒ {_sched_text(names, row['k15'])}")
    lines.append("")
    lines += ["## 6. 관문(결정 28) — K14 대 K15, 평가 seed 19–23", ""]
    for v in VARIANTS:
        lines += [f"### {VARIANT_NAMES[v]}", "",
                  "| 크기 | 시나리오 | 구간 | K14 P1\\*/P2 | K15 P1\\*/P2 | K14 P1\\* ms | K14 P2 ms | K15 P1\\* ms | K15 P2 ms | K14 관문 | K15 관문 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in value["variants"][v]["k14_vs_k15"]:
            a, b = row["k14"], row["k15"]
            lines.append(f"| {row['payload']} B | {row['scenario']} | {row['phase']} | {names[a['p1star']]}/{names[a['p2']]} | "
                         f"{names[b['p1star']]}/{names[b['p2']]} | {ms(a['p1star_p95'])} | {ms(a['p2_p95'])} | "
                         f"{ms(b['p1star_p95'])} | {ms(b['p2_p95'])} | {'충족' if a['gate'] else '미충족'} | "
                         f"{'충족' if b['gate'] else '미충족'} |")
        lines.append("")
    lines += ["## 7. BE 비용(결정 44·47) — K15, P0 대비", "",
              "BE MB = BE 성공 모델 바이트(STA·AP). **⚑ = 10 % 이상 감소**(결정 47). P0는 두 판에서 같은 기록.", "",
              "| 판 | 크기 | 시나리오 | 구간 | P0 MB | P1\\* MB (변화 %) | P2 MB (변화 %) |", "|---|---|---|---|---|---|---|"]
    for v in VARIANTS:
        for payload in m.REPORT_PAYLOADS:
            for s in m.SCENARIOS:
                block = value["variants"][v]["k15"]["comparison"][payload][s]
                for label in list(m.phase_labels(s)) + ["whole"]:
                    cells = block["whole"] if label == "whole" else block["phases"][label]["policies"]

                    def show(pol):
                        f = cells[pol]["be_success_bytes_vs_p0"]
                        return (f"{mb(cells[pol]['be_success_bytes'])} ({pct(f['relative_change_pct'])}"
                                f"{' ⚑' if f['flag_decrease_10pct'] else ''})")
                    lines.append(f"| {VARIANT_NAMES[v]} | {payload} B | {s} | {'[1 s, 끝)' if label == 'whole' else label} | "
                                 f"{mb(cells['P0']['be_success_bytes'])} | {show('P1star')} | {show('P2')} |")
    lines.append("")
    lines += ["## 8. 16000 B 묶음 완료 지연 p95(결정 73 필수 보조, ms)", "",
              "| 판 | 시나리오 | 메뉴 | P0 | P1\\* | P2 |", "|---|---|---|---|---|---|"]
    for v in VARIANTS:
        for s in m.SCENARIOS:
            for menu in ("k14", "k15"):
                gc = value["variants"][v][menu]["comparison"]["16000"][s]["group_completion_p95_us"]
                lines.append(f"| {VARIANT_NAMES[v]} | {s} | K = {14 if menu == 'k14' else 15} | {ci_ms(gc['P0'])} | "
                             f"{ci_ms(gc['P1star'])} | {ci_ms(gc['P2'])} |")
    lines += ["", "'프레임 단위로도 줄었다'는 결정 62 기준(독립 seed 재현)을 통과한 곳에서만 쓴다(결정 73).", "",
              "## 9. 점검", "",
              f"- 관문 재실행: {value['provenance']['compat']['status']} — "
              + "; ".join(f"{c['kind']} {c['payload']} B {c.get('composition') or c.get('scenario')} seed {c['seed']} "
                          f"{'같음' if c['equal'] else '다름'}" for c in value["provenance"]["compat"]["comparisons"]) + ".",
              f"- 끔 점검(정적 끔, 결정 72 성질 — 1 s 뒤 DS-CTS 송신·멤버): DS-CTS 송신 합 {value['off_checks']['static_ds_after_warmup']}, "
              f"창 멤버 최대 {value['off_checks']['static_window_members_max']}; 끔 일정 전환 실행의 끔 창 DS-CTS 합 "
              f"{value['off_checks']['transition_off_window_ds']}(실행 {value['off_checks']['transition_runs_with_off']}개).",
              f"- CPython 교차 확인: {value['provenance']['crosscheck']['status']}.",
              "- K14 평가 표는 S3·BE 보호 판 기록에서 `s3_menu_v2.evaluation_tables`로 다시 냈다(그 두 실행의 요약과 같은 코드).",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료에서 다시 계산해 맞댄다.", ""]
    return _menu_k_text("\n".join(lines), value["design"])


def write_summary_set(out: Path, value: dict) -> dict:
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)
    m._write_bytes_atomic(out / "items.csv", csv_body)
    m._write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


def off_checks(plan, records, eval_plan, off_eval) -> dict:
    """끔 점검 모음: 정적 끔(새 기록 또는 관문 재실행)의 1 s 뒤 DS-CTS 송신·창 멤버, 끔이 든 전환 실행의 끔 창 DS-CTS."""
    static_ds, members = 0, 0
    for t in plan["tasks"]:
        if t["kind"] == "static" and t["task_id"] in records:
            pc = records[t["task_id"]]["result"]["params_check"]
            static_ds += pc["ds_cts_frames_after_warmup"]
            members = max(members, max(pc["window_num_pedca"]))
    trans = [r for r in list(records.values()) + list(off_eval.values())
             if r["result"]["task"]["kind"] == "transition" and has_off(r["result"]["schedule"])]
    return dict(static_ds_after_warmup=static_ds, static_window_members_max=members,
                transition_runs_with_off=len(trans),
                transition_off_window_ds=sum(r["result"]["params_check"]["ds_cts_frames_in_off_spans"] for r in trans))


def summarize(plan_path, output, s3_plan_path, s3_output, bg_plan_path, bg_output, *, crosscheck_path,
              compat_path=None, eval_plan_path=None, s3_compat_path=None, s3_eval_plan_path=None, bg_compat_path=None,
              d72_plan_path=None, d72_output=None, d72_compat_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path, recompute=True)
    output = Path(output)
    s3plan, s3ev, s3_records, s3_output = load_s3_all(plan, s3_plan_path, s3_output, s3_compat_path=s3_compat_path,
                                                      s3_eval_plan_path=s3_eval_plan_path)
    bgplan, bg_records = load_bg_all(plan, bg_plan_path, bg_output, bg_compat_path=bg_compat_path)
    compat_file = Path(compat_path) if compat_path else output / "compat.json"
    if not m.gate_passed(compat_file, plan, output):
        raise ValueError(f"관문 compat PASS가 아니다: {compat_file}")
    compat = cs.read_json(compat_file)
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    eval_plan = load_eval_plan(ev_path, plan)
    d72_records = None
    if plan["static_source"] == "decision72":
        d72plan, d72_records = load_decision72(d72_plan_path, d72_output, d72_compat_path=d72_compat_path)
        check_d72(plan, d72plan, d72_records)
    run_ids = effective_ids(plan, "evaluation", eval_plan)
    ids = plan["subsets"]["gate"] + plan["subsets"]["selection"] + run_ids
    records = load_records(plan, output, ids, eval_plan=eval_plan)
    for c in compat["comparisons"]:
        if records[c["task_id"]]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {c['task_id']}")
        src = c["original"]
        pool = s3_records if src["kind"] == "s3" else {r["task"]["task_id"]: r for r in (d72_records or {}).values()}
        if src["task_id"] not in pool or pool[src["task_id"]]["result_sha"] != src["result_sha"]:
            raise ValueError(f"관문 재실행 보고가 이 원래 기록과 비교한 것이 아니다: {c['task_id']}")
    inputs15, selection = compute_selection(plan, {tid: records[tid] for tid in plan["subsets"]["selection"]}, d72_records)
    if (inputs15, selection["guard"]) != (eval_plan["inputs"], eval_plan["guard"]) or \
            dict(original=selection["original"], beguard=selection["beguard"]) != eval_plan["selection"]:
        raise ValueError("평가 계획의 입력·선택이 지금 끔 기록에서 다시 계산한 것과 다르다")
    cross_ids = effective_ids(plan, "cpython-crosscheck", eval_plan)
    cross = check_crosscheck_report(cs.read_json(crosscheck_path), plan, eval_plan,
                                    load_records(plan, output, cross_ids, eval_plan=eval_plan))
    off_eval = {tid: records[tid] for tid in run_ids}
    k14_tables = dict(original=m.evaluation_tables(s3plan, s3_records, None),
                      beguard=m.evaluation_tables(s3plan, bg.guarded_record_set(bgplan, s3_records, bg_records), None))
    variants = {}
    for v in VARIANTS:
        rec15 = k15_record_set(plan, eval_plan, v, s3_records, bg_records, off_eval)
        t15 = evaluation_tables(s3plan, rec15, None)
        block = {}
        for menu, table, sel in (("k14", k14_tables[v], plan["k14_selection"][v]), ("k15", t15, eval_plan["selection"][v])):
            comp = {str(p): {s: bg.comparison_block(table, p, s) for s in m.SCENARIOS} for p in m.PAYLOADS}
            for p in m.PAYLOADS:
                want = bg.schedules_of(sel[str(p)])
                for s in m.SCENARIOS:
                    got = comp[str(p)][s]["schedules"]
                    if got["P1star"] != want[s]["P1star"] or got["P2"] != want[s]["P2"] or got["P0"] is not None:
                        raise ValueError(f"{v} {menu} {p} {s}: 평가 기록의 일정이 그 판의 선택과 다르다")
            block[menu] = dict(comparison=comp, be_cost_flags=bg.be_cost_flags(comp), **bg.readings(comp))
        block["k14_vs_k15"] = k14_vs_k15(block["k14"]["comparison"], block["k15"]["comparison"])
        variants[v] = block
    changes = []
    for t in plan["tasks"]:
        b = eval_plan["bindings"].get(t["task_id"])
        if b is None or t["seed"] != m.EVAL_SEEDS[0] or not b["changed"]:
            continue
        changes.append(dict(variant=t["variant"], payload=t["payload"], scenario=t["scenario"], policy=t["policy"],
                            k14=b["k14_schedule"], k15=b["schedule"]))
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), eval_plan_sha=eval_plan_sha(eval_plan),
        s3_plan_sha=plan["s3"]["plan_sha"], s3_eval_plan_sha=plan["s3"]["eval_plan_sha"],
        beguard_plan_sha=plan["beguard"]["plan_sha"], static_source=plan["static_source"], draft=True,
        note="저자 검토 전 초안. 두 판 × K14·K15를 나란히 싣고 어느 판도 고르지 않는다.",
        decisions=list(DECISIONS), interpreter=cs.interpreter(), design=plan["design"], item_names=item_names(plan_base(plan)),
        provenance=dict(
            compat=dict(status=compat["status"], checked_utc=compat["checked_utc"],
                        comparisons=[dict(task_id=c["task_id"], kind=c["kind"], payload=c["payload"], seed=c["seed"],
                                          composition=c.get("composition"), scenario=c.get("scenario"), equal=c["equal"],
                                          original=c["original"]) for c in compat["comparisons"]]),
            crosscheck=cross, module_sha=cs.file_sha(Path(__file__).resolve()),
            module_matches_plan=cs.file_sha(Path(__file__).resolve()) == plan["source_sha"].get(SOURCE_FILE)),
        records=[dict(task_id=tid, result_sha=records[tid]["result_sha"]) for tid in ids],
        k14_selection=plan["k14_selection"], selection=eval_plan["selection"], guard=eval_plan["guard"],
        off_share=eval_plan["off_share"], bindings=eval_plan["bindings"], evaluation_counts=eval_plan["counts"],
        schedule_changes=changes, off_checks=off_checks(plan, records, eval_plan, off_eval), variants=variants,
        rows=summary_rows(variants))
    out = Path(summary_dir or output / SUMMARY_DIR)
    return write_summary_set(out, _jl(value))


# ======================================================================
# audit — 원자료(기록 JSON·RL 부가 파일)에서 다시 계산(선택·요약 계산 코드를 쓰지 않는다)
# ======================================================================
def _a_select(items, static, be_bytes, trans, variant, design_) -> dict:
    """감사용 선택(원래 판·BE 보호 판) — `select_payload`·`be_guard`를 쓰지 않는 다른 코드. 끔·BE 짝 규칙은 계획 설계 값만으로."""
    sfx, off = "_be5", design_["off"]["label"]
    comps = list(m.COMPOSITIONS)
    ms = {c: {i: sum(static[c][i]) / len(static[c][i]) for i in items} for c in comps}
    excluded = {c: [] for c in comps}
    if variant == "beguard":
        for c in comps:
            if m.COMPOSITIONS[c][1] == 0:
                continue
            for i in items:
                if i.endswith(sfx):
                    s5, s3_ = sum(be_bytes[c][i]), sum(be_bytes[c][i[:-len(sfx)]])
                    if 10 * s5 * len(be_bytes[c][i[:-len(sfx)]]) < 9 * s3_ * len(be_bytes[c][i]):
                        excluded[c].append(i)

    def best_of(cands, val):
        best = cands[0]
        for i in cands[1:]:
            if val[i] < val[best]:
                best = i
        return best

    allowed = {c: [i for i in items if i not in excluded[c]] for c in comps}
    best = {c: best_of(allowed[c], ms[c]) for c in comps}
    refs = {c: ms[c][best[c]] for c in comps}
    p2 = {}
    for sc in m.SCENARIOS:
        seq = []
        for k, comp in enumerate(m.PHASE_COMPOSITIONS[sc]):
            chosen = best[comp]
            plain = chosen[:-len(sfx)] if chosen.endswith(sfx) else chosen
            twin = plain + sfx
            tie = (chosen != off and plain in allowed[comp] and twin in allowed[comp] and ms[comp][plain] == ms[comp][twin])
            if tie and k:
                chosen = twin if seq[-1].endswith(sfx) else plain
            seq.append(chosen)
        p2[sc] = seq
    scores = {sc: {i: sum(max(v / refs[c] - 1 for v, c in zip(ph, m.PHASE_COMPOSITIONS[sc])) for ph in trans[sc][i])
                   / len(trans[sc][i]) for i in items} for sc in m.SCENARIOS}
    p1 = {}
    for sc in m.SCENARIOS:
        out = [i for c in m.PHASE_COMPOSITIONS[sc] for i in excluded[c]]
        p1[sc] = best_of([i for i in items if i not in out], scores[sc])
    return dict(best=best, refs=refs, p2=p2, p1=p1, scores=scores, excluded=excluded)


def audit(plan_path, output, s3_plan_path, s3_output, bg_plan_path, bg_output, *, crosscheck_path, compat_path=None,
          eval_plan_path=None, s3_eval_plan_path=None, d72_output=None, s3_audit_path=None, bg_audit_path=None,
          summary_path=None, report=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md와 평가 계획의 유도 값을 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    a_sha, a_close, a_ci5 = m._a_sha, m._a_close, m._a_ci5
    output, s3_output, bg_output = Path(output), Path(s3_output), Path(bg_output)
    plan = json.loads(Path(plan_path).read_bytes())
    psha = a_sha(plan)
    ev_path = Path(eval_plan_path) if eval_plan_path else output / "eval_plan.json"
    ev = json.loads(ev_path.read_bytes())
    evsha = a_sha(ev)
    s3plan = json.loads(Path(s3_plan_path).read_bytes())
    s3sha = a_sha(s3plan)
    s3ev = json.loads((Path(s3_eval_plan_path) if s3_eval_plan_path else s3_output / "eval_plan.json").read_bytes())
    bgplan = json.loads(Path(bg_plan_path).read_bytes())
    summary_file = Path(summary_path or output / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    d = plan.get("design") or {}
    try:
        audit_base = plan_base(plan)
    except ValueError:
        audit_base = BASE_ITEM_SET
        note("plan", "계획의 바탕 항목 집합(s3.item_set)을 모른다")
    if d != design(plan.get("static_source", "new"), audit_base):
        note("plan", "계획의 설계가 이 모듈의 고정 설계와 다르다")
    if (plan["s3"]["plan_sha"], plan["s3"]["eval_plan_sha"], plan["beguard"]["plan_sha"]) != (s3sha, a_sha(s3ev), a_sha(bgplan)):
        note("inputs", "S3·BE 보호 판 계획 SHA가 계획에 고정한 것과 다르다")
    if (summary.get("plan_sha"), summary.get("eval_plan_sha")) != (psha, evsha) or ev.get("plan_sha") != psha:
        note("summary", "요약·평가 계획의 계획 SHA가 다르다")
    items = d.get("items", [])
    off = d.get("off", {}).get("label")
    comps, scenarios, payloads = list(m.COMPOSITIONS), list(m.SCENARIOS), list(m.PAYLOADS)
    seeds_sel, seeds_ev = list(m.SELECTION_SEEDS), list(m.EVAL_SEEDS)
    phase_us = m.EPISODE_US // 3

    def read(folder, tid, want_plan, want_task=None):
        path = Path(folder) / "tasks" / f"{tid}.json"
        if not path.is_file():
            note("missing", f"{Path(folder).name}/{tid}")
            return None, None
        rec = json.loads(path.read_bytes())
        if a_sha(rec["result"]) != rec.get("result_sha") or rec.get("plan_sha") != want_plan or \
                (want_task is not None and rec.get("task") != want_task):
            note("record", f"{tid}: SHA·계획·task 불일치")
        info = rec.get("rl_series") or {}
        rl_path = Path(folder) / str(info.get("path", ""))
        data = rl_path.read_bytes() if info and rl_path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != info.get("sha256"):
            note("rl_series", f"{tid}: RL 부가 파일 SHA 불일치")
            return rec, None
        return rec, json.loads(gzip.decompress(data))

    def phase_p95(rec, rl, scen, tid):
        out = []
        for k, comp in enumerate(m.PHASE_COMPOSITIONS[scen]):
            start = m.WARMUP_US if k == 0 else k * phase_us
            got = m._a_phase_p95(rl, range(1, m.COMPOSITIONS[comp][0] + 1), start, (k + 1) * phase_us) if rl else None
            val = rec["result"]["phases"][k]["worst_vo_p95_us"]
            if rl is not None and not a_close(got, val):
                note("p95", f"{tid}: 구간 {k} p95 {val} 대 원기록 {got}")
            out.append(val)
        return out

    mine = {}
    try:
        tasks = {t["task_id"]: t for t in plan["tasks"]}
        # 1) 15항목 입력 — S3 선택 기록 + 끔 기록(+ 결정 72 기록)
        static, be, trans = {}, {}, {}
        for t in s3plan["tasks"]:
            if t["stage"] != "selection":
                continue
            rec, _ = read(s3_output, t["task_id"], s3sha, t)
            if rec is None:
                continue
            r = rec["result"]
            if rec["result_sha"] != plan["s3"]["selection_records"].get(t["task_id"]):
                note("s3_records", f"{t['task_id']}: S3 선택 기록 SHA가 계획과 다르다")
            if t["kind"] == "static":
                static[(t["payload"], t["composition"], t["item"], t["seed"])] = r["secondary"]["harness_worst_vo_p95_us"]
                be[(t["payload"], t["composition"], t["item"], t["seed"])] = r["be"]["model_success_bytes"]
            else:
                trans[(t["payload"], t["scenario"], t["item"], t["seed"])] = [p["worst_vo_p95_us"] for p in r["phases"]]
        sel_shas = {}
        for tid in plan["subsets"]["selection"]:
            t = tasks[tid]
            rec, rl = read(output, tid, psha, t)
            if rec is None:
                continue
            sel_shas[tid] = rec["result_sha"]
            r = rec["result"]
            if t["kind"] == "static":
                static[(t["payload"], t["composition"], off, t["seed"])] = r["secondary"]["harness_worst_vo_p95_us"]
                be[(t["payload"], t["composition"], off, t["seed"])] = r["be"]["model_success_bytes"]
            else:
                trans[(t["payload"], t["scenario"], off, t["seed"])] = phase_p95(rec, rl, t["scenario"], tid)
        if sel_shas != ev.get("selection_records"):
            note("records", "평가 계획의 끔 선택 기록 SHA가 지금 기록과 다르다")
        if plan.get("static_source") == "decision72":
            d72_dir = Path(d72_output) if d72_output else None
            for x in plan["decision72"]["records"]:
                if d72_dir is None:
                    note("decision72", "결정 72 결과 폴더가 주어지지 않았다")
                    break
                rec = json.loads((d72_dir / "tasks" / f"{x['task_id']}.json").read_bytes())
                if a_sha(rec["result"]) != x["result_sha"] or rec["result_sha"] != x["result_sha"]:
                    note("decision72", f"{x['task_id']}: 결정 72 기록 SHA가 계획과 다르다")
                key = (x["payload"], x["composition"], off, x["seed"])
                static[key] = rec["result"]["secondary"]["harness_worst_vo_p95_us"]
                be[key] = rec["result"]["be"]["model_success_bytes"]
        mine_inputs = {str(p): dict(
            static_p95_us={c: {i: [static[(p, c, i, s)] for s in seeds_sel] for i in items} for c in comps},
            be_success_bytes={c: {i: [be[(p, c, i, s)] for s in seeds_sel] for i in items} for c in comps},
            transition_phase_p95_us={sc: {i: [trans[(p, sc, i, s)] for s in seeds_sel] for i in items} for sc in scenarios})
            for p in payloads}
        if mine_inputs != ev["inputs"]:
            note("inputs", "평가 계획의 15항목 입력이 기록에서 다시 뽑은 것과 다르다")
        # 2) 두 판의 선택(다른 코드), 14항목 재계산 = 계획
        msel = {}
        for v in VARIANTS:
            msel[v] = {}
            for p in payloads:
                x = mine_inputs[str(p)]
                for its, which in ((items, "k15"), ([i for i in items if i != off], "k14")):
                    sel = _a_select(its, {c: {i: x["static_p95_us"][c][i] for i in its} for c in comps},
                                    {c: {i: x["be_success_bytes"][c][i] for i in its} for c in comps},
                                    {sc: {i: x["transition_phase_p95_us"][sc][i] for i in its} for sc in scenarios}, v, d)
                    ps = ev["selection"][v][str(p)] if which == "k15" else plan["k14_selection"][v][str(p)]
                    if ps["p2_by_composition"] != sel["best"] or ps["p1star_by_scenario"] != sel["p1"] or \
                            ps["p2_schedule_by_scenario"] != sel["p2"]:
                        note("selection", f"{v} {which} {p}: 선택 {ps['p2_by_composition']} {ps['p1star_by_scenario']} "
                                          f"{ps['p2_schedule_by_scenario']} 대 감사 {sel['best']} {sel['p1']} {sel['p2']}")
                    if any(not a_close(ps["static_reference_mean_us"][c], sel["refs"][c]) for c in comps) or any(
                            not a_close(ps["p1star_scores"][sc][i], sel["scores"][sc][i]) for sc in scenarios for i in its):
                        note("selection", f"{v} {which} {p}: 정적 기준·P1* 점수 불일치")
                    if which == "k15":
                        msel[v][str(p)] = sel
                    elif v == "original" and (ps != s3ev["selection"][str(p)]):
                        note("selection", f"{p}: 계획의 14항목 원래 판 선택이 S3 평가 계획과 다르다")
                    elif v == "beguard" and ps != bgplan["guarded_selection"][str(p)]:
                        note("selection", f"{p}: 계획의 14항목 BE 보호 판 선택이 BE 보호 판 계획과 다르다")
            if summary.get("selection", {}).get(v) != ev["selection"][v]:
                note("summary", f"{v}: 요약의 선택이 평가 계획과 다르다")
        # 3) 끔 선택 비율, 고정(일정·재사용·실행)
        for v in VARIANTS:
            for p in payloads:
                sel = msel[v][str(p)]
                p2 = {sc: [x == off for x in sel["p2"][sc]] for sc in scenarios}
                want = dict(composition_best_off=[c for c in comps if sel["best"][c] == off],
                            p1star_off={sc: sel["p1"][sc] == off for sc in scenarios}, p2_phase_off=p2,
                            p2_off_phases=sum(sum(x) for x in p2.values()), p2_phases=sum(len(x) for x in p2.values()),
                            p2_membership_switches=sum(sum(a != b for a, b in zip(x, x[1:])) for x in p2.values()))
                if ev["off_share"][v][str(p)] != want or summary.get("off_share", {}).get(v, {}).get(str(p)) != want:
                    note("off_share", f"{v} {p}: 끔 선택 비율 {ev['off_share'][v][str(p)]} 대 감사 {want}")
        ref = {(r["payload"], r["scenario"], r["policy"], r["seed"]): r for r in plan["k14_reference"]}
        runs_of, want_bind = {}, {}
        for t in plan["tasks"]:
            if t["stage"] != "evaluation":
                continue
            key = (t["payload"], t["scenario"], t["policy"], t["seed"])
            sel = msel[t["variant"]][str(t["payload"])]
            sched = [sel["p1"][t["scenario"]]] * 3 if t["policy"] == "P1star" else sel["p2"][t["scenario"]]
            r = ref[key]
            order = ["original", "beguard"] if t["variant"] == "original" else ["beguard", "original"]
            src = next((r[o]["source"] for o in order if r[o]["schedule"] == sched), None)
            if src is None and t["variant"] == "beguard" and key in runs_of and runs_of[key][0] == sched:
                src = runs_of[key][1]
            action = "reuse" if src is not None else "run"
            if src is None:
                src = ["off", t["task_id"]]
                if t["variant"] == "original":
                    runs_of[key] = (sched, src)
            want_bind[t["task_id"]] = dict(variant=t["variant"], policy=t["policy"], schedule=sched,
                                           k14_schedule=r[t["variant"]]["schedule"], changed=sched != r[t["variant"]]["schedule"],
                                           action=action, source=src)
        if ev.get("bindings") != want_bind or summary.get("bindings") != want_bind:
            note("bindings", "평가 계획·요약의 고정(일정·재사용·실행)이 감사와 다르다")
        # 4) 평가 기록(새 실행: 원기록에서 구간 p95) → 판마다 K15 관문·BE 표시·결정 69
        s3_eval = {(t["payload"], t["scenario"], t["policy"], t["seed"]): t for t in s3plan["tasks"] if t["stage"] == "evaluation"}
        bg_tasks = {t["task_id"]: t for t in bgplan["tasks"]}
        cache = {}

        def values_of(src, scen):
            kind, tid = src
            if (kind, tid) in cache:
                return cache[(kind, tid)]
            if kind == "s3":
                rec, rl = read(s3_output, tid, s3sha, s3_eval[next(k for k, t in s3_eval.items() if t["task_id"] == tid)])
            elif kind == "beguard":
                rec, rl = read(bg_output, tid, a_sha(bgplan), bg_tasks[tid])
            else:
                rec, rl = read(output, tid, psha, tasks[tid])
                if rec is not None and (rec.get("binding") or {}).get("schedule") != want_bind[tid]["schedule"]:
                    note("binding", f"{tid}: 기록의 일정이 고정과 다르다")
            if rec is None:
                cache[(kind, tid)] = None
                return None
            out = (phase_p95(rec, rl, scen, tid), rec["result"])
            cache[(kind, tid)] = out
            return out

        for v in VARIANTS:
            hits = {"160": [], "16000": []}
            for p in payloads:
                for sc in scenarios:
                    data = {}
                    for pol in REPORT_POLICIES:
                        rows = []
                        for s in seeds_ev:
                            if pol == "P0":
                                src = ["s3", s3_eval[(p, sc, pol, s)]["task_id"]]
                            else:
                                tid = next(t["task_id"] for t in plan["tasks"] if t["stage"] == "evaluation" and
                                           (t["variant"], t["payload"], t["scenario"], t["policy"], t["seed"]) == (v, p, sc, pol, s))
                                src = want_bind[tid]["source"]
                            rows.append(values_of(src, sc))
                        data[pol] = rows
                    if any(x is None for rows in data.values() for x in rows):
                        continue
                    block = summary["variants"][v]["k15"]["comparison"][str(p)][sc]
                    for k, comp in enumerate(m.PHASE_COMPOSITIONS[sc]):
                        label = m.phase_labels(sc)[k]
                        vals = {pol: [x[0][k] for x in data[pol]] for pol in REPORT_POLICIES}
                        dd = [a - b for a, b in zip(vals["P1star"], vals["P2"])]
                        mean_d, lo, hi = a_ci5(dd)
                        base = sum(vals["P2"]) / 5
                        rel = None if base == 0 else 100 * (sum(vals["P1star"]) / 5 - base) / base
                        met = rel is not None and rel >= 10 and lo > 0
                        g = block["phases"][label]["gate"]
                        if g["gate_numeric_conditions_met"] != met or not a_close(g["relative_regret_pct"], rel) or \
                                not a_close(g["paired_delta_us"]["mean"], mean_d):
                            note("gate", f"{v} K15 {p} {sc} {label}: 요약 {g['gate_numeric_conditions_met']} 대 감사 {met}")
                        if met:
                            hits[str(p)].append([sc, label])
                        b0 = [x[1]["phases"][k]["be_success_bytes"]["total"] for x in data["P0"]]
                        for pol in REPORT_POLICIES:
                            b = [x[1]["phases"][k]["be_success_bytes"]["total"] for x in data[pol]]
                            p0b = sum(b0) / 5
                            brel = None if p0b == 0 else 100 * (sum(b) / 5 - p0b) / p0b
                            sv = block["phases"][label]["policies"][pol]
                            if sv["be_success_bytes_vs_p0"]["flag_decrease_10pct"] != (brel is not None and brel <= -10) \
                                    or not a_close(sv["be_success_bytes_vs_p0"]["relative_change_pct"], brel) \
                                    or sv["p95_seed_values"] != vals[pol]:
                                note("be", f"{v} K15 {p} {sc} {label} {pol}: BE 표시·p95 값")
                    if p == 16000:
                        for pol in REPORT_POLICIES:
                            gv = [x[1]["group_diagnostics"]["worst_sta_group_completion_p95_us"] for x in data[pol]]
                            gc = block["group_completion_p95_us"][pol]
                            m_, lo_, hi_ = a_ci5(gv)
                            if gc is None or not all(a_close(gc[k_], x_) for k_, x_ in (("mean", m_), ("ci95_low", lo_),
                                                                                       ("ci95_high", hi_))):
                                note("group", f"{v} K15 {p} {sc} {pol}: 묶음 완료 p95")
            r69 = summary["variants"][v]["k15"]["decision69"]
            if r69["rl_training"] != bool(hits["16000"]) or r69["gate_phases"] != hits["16000"]:
                note("decision69", f"{v} K15: 요약 RL {r69['rl_training']} {r69['gate_phases']} 대 감사 {hits['16000']}")
            mine[v] = dict(rl_training_k15=bool(hits["16000"]), gate_phases_16000_k15=hits["16000"], met_160_k15=hits["160"])
        # 5) 동반 파일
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
        n_rows = len(list(csv.DictReader(io.StringIO(texts["items.csv"].decode("utf-8")))))
        if n_rows != len(VARIANTS) * 2 * len(payloads) * len(scenarios) * (3 * len(REPORT_POLICIES) + len(REPORT_POLICIES)):
            note("csv", f"CSV 행 수 {n_rows}")
    except (KeyError, TypeError, IndexError, ZeroDivisionError, StopIteration) as exc:
        note("missing_value", repr(exc))
    # 6) 관문·교차 확인 보고, S3·BE 보호 판 감사
    compat = json.loads((Path(compat_path) if compat_path else output / "compat.json").read_bytes())
    if compat.get("status") != "PASS" or compat.get("plan_sha") != psha or \
            sorted(c["task_id"] for c in compat.get("comparisons", []) if c.get("equal")) != sorted(plan["subsets"]["gate"]):
        note("compat", "관문 재실행 보고가 이 계획의 PASS가 아니다")
    cross = json.loads(Path(crosscheck_path).read_bytes())
    want_cross = list(plan["subsets"]["cpython-crosscheck"]) + list(ev.get("crosscheck_extra", []))
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != psha or cross.get("eval_plan_sha") != evsha or
            cross.get("shared") != want_cross) and not rc.is_crosscheck_skip(cross, psha):
        note("crosscheck", "교차 확인 보고가 이 계획·평가 계획의 PASS(또는 이 계획의 생략 기록)가 아니다")
    for name, path, want in (("s3_audit", s3_audit_path or s3_output / m.SUMMARY_DIR / "audit.json", s3sha),
                             ("beguard_audit", bg_audit_path or bg_output / bg.SUMMARY_DIR / "audit.json", a_sha(bgplan))):
        rep = json.loads(Path(path).read_bytes()) if Path(path).is_file() else {}
        if rep.get("status") != "PASS" or rep.get("plan_sha") != want:
            note(name, f"그 실행의 감사가 PASS가 아니다: {path}")
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, eval_plan_sha=evsha, status=status,
                 audited_utc=cs.utc_now(), interpreter=cs.interpreter(), findings=findings, recomputed=mine)
    cs.atomic_json(report or summary_file.parent / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def _base_args(parser, *, s3=True, bg_=True, d72=True):
    if s3:
        parser.add_argument("--s3-plan", required=True, type=Path, help="S3 상한 plan.json (읽기만)")
        parser.add_argument("--s3-output", required=True, type=Path, help="S3 상한 결과 폴더(읽기만)")
        parser.add_argument("--s3-eval-plan", type=Path, help="S3 고정 평가 계획(기본 <s3-output>/eval_plan.json)")
    if bg_:
        parser.add_argument("--bg-plan", required=True, type=Path, help="BE 보호 판 plan.json (읽기만)")
        parser.add_argument("--bg-output", required=True, type=Path, help="BE 보호 판 결과 폴더(읽기만)")
    if d72:
        parser.add_argument("--d72-plan", type=Path, help="결정 72 대조 plan.json (정적 출처 decision72, 읽기만)")
        parser.add_argument("--d72-output", type=Path, help="결정 72 대조 결과 폴더(읽기만)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 83 메뉴 K = 15 S3 상한(P-EDCA 끔 항목)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(CPython, 소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--static-source", required=True, choices=STATIC_SOURCES)
    _base_args(p)
    r = sub.add_parser("run", help="작업 실행·재개(PyPy 가능)")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group(required=True)
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID")
    picked.add_argument("--subset", help="gate, selection, evaluation, cpython-crosscheck")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
    r.add_argument("--eval-plan", type=Path, help="고정 평가 계획(기본 <output>/eval_plan.json)")
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--max-failures", type=int, default=5)
    c = sub.add_parser("compat", help="관문: 평가 재실행 대 S3 기록, 정적 재실행 대 결정 72 기록(CPython)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    _base_args(c, bg_=False)
    c.add_argument("--report", type=Path)
    f = sub.add_parser("freeze", help="두 판의 K = 15 선택 → 평가 계획 고정(CPython)")
    f.add_argument("--plan", required=True, type=Path)
    f.add_argument("--output", required=True, type=Path)
    f.add_argument("--compat", type=Path)
    _base_args(f, s3=False, bg_=False)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 작업 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path)
    x.add_argument("--b", required=True, type=Path)
    x.add_argument("--report", required=True, type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        _base_args(s)
        s.add_argument("--crosscheck", required=True, type=Path, help="이 모듈의 crosscheck 보고(PASS여야 함)")
        s.add_argument("--compat", type=Path)
        if name == "summarize":
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--s3-audit", type=Path, help="S3 audit.json(기본 <s3-output>/summary/audit.json)")
            s.add_argument("--bg-audit", type=Path, help="BE 보호 판 audit.json(기본 <bg-output>/summary/audit.json)")
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, args.static_source, args.s3_plan, args.s3_output, args.bg_plan, args.bg_output,
                            d72_plan_path=args.d72_plan, d72_output=args.d72_output, s3_eval_plan_path=args.s3_eval_plan)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run(args.plan, args.output, subset=args.subset, task_ids=args.task_ids, workers=args.workers,
                             stop_file=args.stop_file, retry_failed=args.retry_failed, max_failures=args.max_failures,
                             compat_path=args.compat, eval_plan_path=args.eval_plan), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.s3_plan, args.s3_output, s3_eval_plan_path=args.s3_eval_plan,
                                 d72_plan_path=args.d72_plan, d72_output=args.d72_output, report=args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=value["missing"],
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "freeze":
        value = freeze(args.plan, args.output, compat_path=args.compat, d72_plan_path=args.d72_plan, d72_output=args.d72_output)
        print(json.dumps(dict(eval_plan_sha=eval_plan_sha(value), counts=value["counts"], off_share=value["off_share"]),
                         ensure_ascii=False))
        return 0
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.s3_plan, args.s3_output, args.bg_plan, args.bg_output,
                          crosscheck_path=args.crosscheck, compat_path=args.compat, s3_eval_plan_path=args.s3_eval_plan,
                          d72_plan_path=args.d72_plan, d72_output=args.d72_output, summary_dir=args.summary_dir)
        print(json.dumps({v: {menu: dict(decision69=value["variants"][v][menu]["decision69"]["rl_training"],
                                         decision29=value["variants"][v][menu]["decision29"]["category"])
                              for menu in ("k14", "k15")} for v in VARIANTS}, ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.s3_plan, args.s3_output, args.bg_plan, args.bg_output,
                        crosscheck_path=args.crosscheck, compat_path=args.compat, s3_eval_plan_path=args.s3_eval_plan,
                        d72_output=args.d72_output, s3_audit_path=args.s3_audit, bg_audit_path=args.bg_audit,
                        summary_path=args.summary, report=args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
