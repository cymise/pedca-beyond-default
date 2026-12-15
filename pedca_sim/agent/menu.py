"""행동 메뉴 — 이름 붙은 `ParamAction` K개의 순서 있는 집합 (결정 14, 작업 5).

## 왜 메뉴인가

P-EDCA 파라미터 공간은 §9.4.2.360.3 안에서만 세어도 1,152조합이다(DESIGN-agent-policy §3). 결정 간격
1 s(결정 6)에서 RL 한 스텝 = 시뮬레이션 1 s라, 그 공간을 그대로 학습하기에는 예산이 모자란다. 그래서
정적 오라클 그리드(§6.3)로 행동을 **K ≈ 8개로 추린다**(§6.2 "pruned action set"). RL(P3′ TabularQ,
P8 DQN)은 이 K개 중 하나의 **인덱스**를 고른다 — AGILE-Q의 3행동(식 13)과 같은 꼴이되, 행동 하나하나가
표준 범위 안의 파라미터 조합이다.

## 메뉴 항목의 규칙 — "고르면 언제나 같은 설정"

항목은 **P-EDCA 여섯 필드(`PEDCA_PARAM_KEYS`)를 전부 지정한 `ParamAction`**이어야 한다. `ParamAction`은
부분 갱신이라(빈 항목 = 그대로), 일부 필드만 지정한 항목은 직전에 무엇을 골랐느냐에 따라 결과 설정이
달라진다 — 그러면 같은 인덱스가 같은 행동이 아니게 되어 Q 학습의 전제("행동 a")가 깨진다. 같은 이유로
EDCA 항목·멤버십(`pedca_enabled`)도 받지 않는다(메뉴는 P-EDCA 파라미터 메뉴다).

표준 범위 검사는 **기존 strict 경로를 그대로 부른다**(`ParamAction.validate(strict=True)` →
`PedcaConfig.validate`) — 범위 숫자를 여기 다시 적지 않는다. 표준 밖 항목은 메뉴를 만들 때 ValueError다
(하네스의 strict env가 창마다 거부하는 일을 미리 막는다). 표준 밖 항목(CWds 3, 연구 확장 `dsr_min ≠ 0`)을
일부러 넣으려면 `ActionMenu(..., strict=False)` — 결정 33의 "RL에 CWds 자유도" 경로이고, 그 메뉴는
non-strict env(`PolicySpec(enforce_standard_actions=False)`)에서만 거부 없이 돈다.

### 여섯 필드 밖의 일곱째 — DSr 하한 `dsr_min` (결정 33)

`dsr_min`(DS-CTS 슬롯 DSr의 하한, 표준 0)은 여섯 필드가 아니라서 여섯 필드만 지정한 항목은 그것을 **건드리지
않는다**. 그래서 어떤 항목이 `dsr_min`을 담으면(확장 항목 `ds-1to0` 등, 또는 `dsr_min: 0`을 명시한 항목)
**메뉴의 모든 항목이 `dsr_min`을 명시한다**(없던 항목은 0 = 표준) — 확장 항목을 고른 뒤 표준 항목을 골라도
`dsr_min`이 남지 않게(`pin_dsr_min`과 같은 규칙). 어느 항목도 담지 않으면 항목은 여섯 필드 그대로다 —
`MENU_K8`의 행동 dict·결정 로그·지문은 이 규칙이 생기기 전과 같다. 대신 그런 메뉴의 "고르면 언제나 같은
설정"은 **`dsr_min`이 0인 실행**을 전제한다(기준 설정이나 다른 행동이 `dsr_min`을 바꾸지 않을 것). 그 전제가
없으면 `menu.pinned()`(`pin_dsr_min=True`)로 모든 항목에 `dsr_min: 0`을 실은 사본을 쓴다.

## 조합 표기

`a{AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC}_q{QSRC}` — `experiments/oracle_grid.py`의 `Combo.label`,
DESIGN-agent-policy §6.3 표와 같은 규칙이다(테스트가 고정한다).

연구 확장 DSr 하한(`dsr_min`, 결정 33 — 표준 밖)이 0이 아니면 `ds` 조각만
`ds{dsr_min}to{CWds}`가 된다(예: `a2_cw7-7_ds-1to0_p4_q1` = DSr ∈ {−1, 0}). `dsr_min`이 0이거나
없으면 표기가 위와 글자 그대로 같다 — 기존 표기·결과 키는 바뀌지 않는다. `dsr_min ≠ 0` 항목은 표준 밖이라
`ActionMenu(strict=False)`에만 들어간다(위 "여섯 필드 밖의 일곱째").

## 메뉴 v2 (`MENU_V2`, K = 7 — 결정 45·46, RESULTS-cwds-screen-2026-11-05 §2)

CWds 정적 선별이 정한 메뉴다. **이름은 선별의 자리 이름 M1–M8을 그대로 쓰고 M5는 없다**(3단계에 통과 후보가 없어
빈자리). 인덱스는 0..6으로 빈틈없이 이어진다 — Q표의 행·DQN 출력은 K개 연속 인덱스여야 하기 때문이다. 그래서
M6·M7·M8의 인덱스는 4·5·6이다(자리 번호 − 1이 아니다). 사람이 읽는 기록(결정 로그 `rationale`, 학습 곡선 열,
`transitions.csv`의 `action_name`)은 언제나 이름과 조합 표기로 남고, 인덱스는 학습 내부 표현이다. 자리 이름을 버리고
M1–M7로 다시 번호를 매기지 않은 이유: 결정 45·46·49와 선별 보고서가 M1·M2·M8(재시도 묶음)을 그 이름으로 가리킨다.
**같은 이름이 메뉴마다 다른 조합일 수 있다** — v1(`MENU_K8`)의 M1·M2·M8과 v2의 M1·M2·M8은 다르다. 체크포인트는 메뉴
dict(이름 + 조합)를 함께 싣는다.

## 메뉴 v2 × 일반 EDCA BE AIFSN (`MENU_V2_BE`, K = 14 — 결정 60)

`MENU_V2`의 일곱 항목 각각에 **일반 EDCA BE AIFSN 3 또는 5**를 붙인 메뉴다. 인덱스 0..6 = BE 3(이름·표기가 `MENU_V2`와
같다), 7..13 = 같은 순서의 BE 5 변형(이름 `M1-be5` …, 표기 꼬리 `_be5`). VO AIFSN(2)과 그 밖의 EDCA 필드는 건드리지
않는다. BE 3 = `EdcaConfig()` 기본값(802.11 기본 EDCA 표, AGILE OFF), BE 5 = AGILE 논문 Table 2의 HIGH·LOW BE 값
(`config.AgileMode`) — 둘 다 코드의 원천에서 유도한다(`BE_AIFSN_DEFAULT`·`BE_AIFSN_AGILE`).

BE AIFSN은 **STA와 AP 모두**에 걸려야 한다(결정 60). 1144r1 설정의 AP는 자기 EDCA 뷰(`BssConfig.ap_edca`)를 써서 BSS
범위 행동이 닿지 않으므로, BE 항목을 담은 메뉴의 `menu[i]`는 `ParamAction`이 아니라 env의 범위 지정 행동
`{"all": ParamAction(P-EDCA 여섯 필드 + EDCA {"aifsn": {"BE": b}}), "ap": ParamAction(EDCA {"aifsn": {"BE": b}})}`를
돌려준다(`PedcaEnv` 독스트링 ⑥). 메뉴의 한 항목이라도 BE AIFSN을 지정하면 **전 항목이 지정해야 한다** — 그래야 BE 5를
고른 뒤 BE 3 항목을 고르면 STA·AP가 3으로 돌아온다("고르면 언제나 같은 설정"). 적용 확인은
`ActionMenu.applied_problems`(결정 로그의 `info`)와 `live_problems`(시뮬레이터의 실효 값).

## 메뉴 v2 × BE AIFSN + P-EDCA 끔 (`MENU_V2_BE_OFF`, K = 15 — 결정 83)

`MENU_V2_BE`의 열네 항목 뒤에 **"P-EDCA 끔 + BE AIFSN 3"** 한 항목(이름 `OFF`, 표기 `nopedca_be3` — 결정 72 대조의 `OFF+BE3`,
GLOSSARY §11)을 붙인 메뉴다. 인덱스 0..13은 `MENU_V2_BE`와 같고 14가 끔이다. 끔 = AP가 BSS의 P-EDCA를 끄는 동작(D2.1 §37.2.2 ¶0,
STANDARD-NOTES §8) — 모든 non-AP STA가 P-EDCA에서 빠지고 일반 EDCA BE AIFSN은 3(STA·AP). 결정 72 대조
(`experiments/cwds_be_nopedca.py`)의 `OFF+BE3`와 같은 효과다(지문까지 같음을 시험이 고정). P-EDCA 여섯 파라미터는 건드리지 않는다
(멤버가 없으니 쓰이지 않는다 — 결정 72 대조와 같다).

**끔 항목은 멤버십 행동이라 "고르면 언제나 같은 설정"이 멤버십까지 가야 한다.** 그래서 끔 항목이 있는 메뉴는 `menu[i]`에 env 범위
지정 행동의 멤버십 키 ⑦(`PedcaEnv` 독스트링)을 싣는다:

- 끔: `{"all": ParamAction(EDCA BE 3), "ap": ParamAction(EDCA BE 3), "pedca_members": "off"}`
- 그 밖의 항목: `MENU_V2_BE`의 행동 + `"pedca_members": "original"` — 끔 뒤에 고르면 **시나리오의 원래 P-EDCA 멤버십**(만들 때의 멤버,
  BE STA 제외)을 되살리고, 이미 원래대로면 멤버십을 전혀 건드리지 않는다. 그래서 끔을 고르지 않는 실행은 K = 14 메뉴의 같은 선택과
  비트 동일하다(시험).

끔 항목은 메뉴 항목 규칙("P-EDCA 여섯 필드 전부")의 예외다 — P-EDCA를 쓰지 않으니 여섯 필드가 뜻이 없다. 표준 범위 검사(strict)는
BE AIFSN만 받는다. 켬·끔 선택 비율은 파라미터 조정과 따로 보고한다(결정 83 비고, `ParamAction.pedca_enabled`의 AS-2 주석).

## 메뉴 v3 — 표준 타이밍 재선별 (`MENU_V3` K = 6, `MENU_V3_BE` K = 12, `MENU_V3_BE_OFF` K = 13 — 결정 129·135, 2026-11-23)

시뮬레이터 기본 타이밍을 표준값으로 바꾼 뒤(결정 126–134) 같은 선별 규칙(결정 45·46)을 **표준으로 알릴 수 있는 후보만**(결정 129,
`cwds_screen.py plan --standard-only`)으로 다시 돌린 결과다(재실행 4-4, `std16/4-4_cwds_screen_20261123/main/summary45/summary.json`의
`rule45`·`menu_v2`). 결정 135 ①: 규칙이 낸 메뉴를 그대로 쓴다. 메뉴 v2와 다른 곳은 두 자리뿐이다:

- **M1 = `a2_cw7-7_ds2_p4_q1`**(M8 재시도 묶음 + CWds 2) — 메뉴 v2의 M1(`a2_cw7-7_ds2_p1_q2`, M4 + CWds 2)과 다른 조합이다.
- **M2 빈자리** — 통과 후보가 하나뿐이라 1단계 뒤 멈췄다(메뉴 v2의 M2 = M6 + CWds 2가 없다). M5도 그대로 빈자리다.

자리 이름은 메뉴 v2와 같은 규칙으로 지킨다(M3·M4·M6·M7·M8이 같은 뜻을 유지하도록) — 인덱스 0..5 = M1, M3, M4, M6, M7, M8이고
자리 번호 − 1이 아니다. **같은 이름 M1이 메뉴 v2와 v3에서 다른 조합이다** — 체크포인트·계획은 메뉴 dict(이름 + 조합)를 싣고, 읽는 쪽이
기대 메뉴와 다르면 거부한다. 13 µs 결과의 재현에는 메뉴 v2 상수(`MENU_V2*`, K = 7·14·15)를 그대로 쓴다(바꾸지 않았다).
`MENU_V3_BE`·`MENU_V3_BE_OFF`는 메뉴 v2의 BE·끔 판과 같은 규칙으로 만든다(인덱스 0..5 = BE 3, 6..11 = BE 5, 12 = 끔).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Iterator, Mapping

from ..config import AgileMode, EdcaConfig, PedcaConfig, SimConfig
from .types import PEDCA_PARAM_KEYS, ParamAction

__all__ = [
    "BE_AIFSN_AGILE",
    "BE_AIFSN_DEFAULT",
    "DEFAULT_PEDCA_FIELDS",
    "MENU_K8",
    "MENU_V2",
    "MENU_V2_BE",
    "MENU_V2_BE_OFF",
    "MENU_V3",
    "MENU_V3_BE",
    "MENU_V3_BE_OFF",
    "MENUS",
    "NEW_WORK_MENU",
    "OFF_LABEL_PREFIX",
    "ActionMenu",
    "MenuItem",
    "combo_label",
    "menu_by_name",
    "menu_label",
    "menu_name_of",
    "parse_combo_label",
    "parse_menu_label",
    "parse_off_label",
    "pin_dsr_min",
]

#: 조합 표기의 정규식 (`combo_label`의 역). `ds` 뒤의 `{dsr_min}to`는 연구 확장(결정 33) — 없으면 0.
_LABEL_RE = re.compile(r"a(\d+)_cw(\d+)-(\d+)_ds(?:(-?\d+)to)?(\d+)_p(\d+)_q(\d+)")

#: 항목 이름 규칙 — 하네스 이름 규칙과 같다(`[A-Za-z0-9._-]`, 첫 글자 영숫자). CSV 열 이름으로 쓰인다.
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

#: D2.0 Table 37-1 (AC_VO 행) = `PedcaConfig()`의 기본값. 두 곳에 적지 않는다(`s2_oracle.DEFAULT_FIELDS`와 같은 유도).
DEFAULT_PEDCA_FIELDS: dict[str, int] = {name: getattr(PedcaConfig(), name) for name in PEDCA_PARAM_KEYS}


def _agile_be_aifsn() -> int:
    """AGILE 논문 Table 2의 BE AIFSN — `SimConfig.apply_agile_mode`의 표에서 읽는다(HIGH·LOW가 같아야 한다)."""
    values = set()
    for mode in (AgileMode.HIGH, AgileMode.LOW):
        cfg = SimConfig(agile_mode=mode)
        cfg.apply_agile_mode()
        values.add(cfg.edca.aifsn["BE"])
    (value,) = values  # HIGH·LOW의 BE가 다르면 여기서 멈춘다 — "BE 5"가 무엇인지 모호해진다
    return value


#: 일반 EDCA BE AIFSN 기본값 = `EdcaConfig()`(802.11 기본 EDCA 표, AGILE OFF와 같다) — 3.
BE_AIFSN_DEFAULT: int = EdcaConfig().aifsn["BE"]
#: AGILE 논문 Table 2의 BE AIFSN(HIGH·LOW) — 5. 결정 60의 BE 변형 값.
BE_AIFSN_AGILE: int = _agile_be_aifsn()

#: `menu_label`의 BE 꼬리 (`…_be5`).
_BE_SUFFIX_RE = re.compile(r"(.*)_be(\d+)")

#: 끔 항목(결정 83)의 표기 앞부분 — `nopedca_be{BE AIFSN}`(결정 72 대조 `experiments/cwds_be_nopedca.py`의 `nopedca_be3`과 같다).
OFF_LABEL_PREFIX = "nopedca"
_OFF_LABEL_RE = re.compile(OFF_LABEL_PREFIX + r"_be(\d+)")


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def combo_label(pedca: Mapping[str, int]) -> str:
    """P-EDCA 여섯 필드 → `a{AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC}_q{QSRC}`.

    `pedca`에 연구 확장 `dsr_min`(결정 33)이 있고 0이 아니면 `ds{dsr_min}to{CWds}`로 쓴다.
    0이거나 없으면 기존 표기 그대로다.
    """
    missing = [k for k in PEDCA_PARAM_KEYS if k not in pedca]
    if missing:
        raise ValueError(f"조합 표기에는 P-EDCA 여섯 필드가 다 있어야 한다 — 빠진 것: {missing}")
    dsr_min = pedca.get("dsr_min", 0)
    ds = f"{dsr_min}to{pedca['cwds']}" if dsr_min != 0 else f"{pedca['cwds']}"
    return (
        f"a{pedca['aifsn']}_cw{pedca['cwmin']}-{pedca['cwmax']}_ds{ds}"
        f"_p{pedca['psrc_threshold']}_q{pedca['qsrc_threshold']}"
    )


def parse_combo_label(label: str, *, explicit_dsr_min: bool = False) -> dict[str, int]:
    """`combo_label`의 역. 형식이 틀리면 ValueError.

    기존 표기는 여섯 필드 dict를 그대로 돌려준다. `ds{dsr_min}to{CWds}` 표기(연구 확장, 결정 33)는
    `dsr_min` 키를 더한다. `ds0to…`는 `combo_label`이 만들지 않는 표기라(0이면 `ds{CWds}`) 거부한다 —
    한 설정에 표기가 둘이면 결과 키가 갈라진다.

    `explicit_dsr_min=True`면 표준 표기에도 `dsr_min: 0`을 싣는다. `ParamAction`은 부분 갱신이라
    `dsr_min`이 빠진 행동은 그 값을 그대로 두므로, 표준·확장 후보를 섞는 스케줄·메뉴는 이것(또는
    `pin_dsr_min`)으로 표기가 가리키는 설정 **전체**를 고정해야 한다 — 안 그러면 `ds-1to0` 다음의
    `ds0` 창이 `dsr_min=-1`로 돈다. 기본(False)은 기존 반환값 그대로다.
    """
    match = _LABEL_RE.fullmatch(label) if isinstance(label, str) else None
    if match is None:
        raise ValueError(
            f"조합 표기 {label!r} 가 a{{AIFSN}}_cw{{CWmin}}-{{CWmax}}_ds{{CWds}}_p{{PSRC}}_q{{QSRC}} 형식이 아니다"
        )
    aifsn, cwmin, cwmax, dsr_min, cwds, psrc, qsrc = match.groups()
    fields = dict(zip(PEDCA_PARAM_KEYS, (int(v) for v in (aifsn, cwmin, cwmax, cwds, psrc, qsrc))))
    if dsr_min is not None:
        if int(dsr_min) == 0:
            raise ValueError(
                f"조합 표기 {label!r}: dsr_min 0은 ds{{CWds}}로 쓴다(ds{dsr_min}to{cwds} → ds{cwds})"
            )
        fields["dsr_min"] = int(dsr_min)
    elif explicit_dsr_min:
        fields["dsr_min"] = 0
    return fields


def menu_label(pedca: Mapping[str, int], be_aifsn: int | None = None) -> str:
    """메뉴 항목 표기 — `combo_label` + BE AIFSN이 기본값(`BE_AIFSN_DEFAULT`)과 다르면 꼬리 `_be{값}`(결정 60).

    BE를 지정하지 않은 항목(None)과 BE 기본값(3)을 지정한 항목은 같은 표기다 — `MENU_V2_BE`의 BE 3 항목이 `MENU_V2`와
    같은 표기를 갖게. 한 메뉴 안에서는 BE 지정이 전부이거나 전무라(`ActionMenu`) 표기가 갈라지지 않는다.
    """
    label = combo_label(pedca)
    if be_aifsn is not None and be_aifsn != BE_AIFSN_DEFAULT:
        label += f"_be{be_aifsn}"
    return label


def parse_menu_label(label: str) -> tuple[dict[str, int], int | None]:
    """`menu_label`의 역 — (P-EDCA 필드 dict, BE AIFSN 또는 None). 꼬리가 없으면 BE None.

    `_be{BE_AIFSN_DEFAULT}` 꼬리는 `menu_label`이 만들지 않는 표기라 거부한다(한 설정에 표기가 둘이 되지 않게).
    """
    if not isinstance(label, str):
        raise ValueError(f"메뉴 표기 {label!r} 는 문자열이어야 한다")
    match = _BE_SUFFIX_RE.fullmatch(label)
    if match is None:
        return parse_combo_label(label), None
    be = int(match.group(2))
    if be == BE_AIFSN_DEFAULT:
        raise ValueError(f"메뉴 표기 {label!r}: BE AIFSN {be}(기본값)는 꼬리 없이 쓴다")
    return parse_combo_label(match.group(1)), be


def off_label(be_aifsn: int) -> str:
    """끔 항목(결정 83)의 표기 `nopedca_be{BE AIFSN}` — BE 3이어도 꼬리를 쓴다(결정 72 대조의 `nopedca_be3`과 같은 글자)."""
    return f"{OFF_LABEL_PREFIX}_be{be_aifsn}"


def parse_off_label(label) -> int | None:
    """끔 항목 표기 → BE AIFSN. 끔 표기가 아니면 None(조합 표기는 `parse_menu_label`)."""
    match = _OFF_LABEL_RE.fullmatch(label) if isinstance(label, str) else None
    return None if match is None else int(match.group(1))


def pin_dsr_min(actions: Iterable[ParamAction]) -> list[ParamAction]:
    """행동 하나라도 `dsr_min`을 담으면, CWds를 지정한 모든 행동에 `dsr_min`을 명시한다(없으면 0).

    연구 확장 `dsr_min`(결정 33)은 DSr 창 [dsr_min, CWds]의 아래 끝이다. CWds를 지정한 행동(조합 표기에서
    온 행동은 전부)은 그 창을 정한 것인데, `ParamAction`이 부분 갱신이라 `dsr_min`을 빼면 직전 값이 남는다 —
    `ds-1to0` → `ds0` 스케줄이 `dsr_min=-1`인 채 돌고 로그는 `ds0`이라 적는다. `ds1to2` → `ds0`은
    쌍 조건(dsr_min ≤ CWds)에 걸려 거부되고 `ds1to2`가 계속된다. 이 함수로 고정하면 둘 다 표기대로 된다.

    아무 행동도 `dsr_min`을 담지 않으면 **입력과 같은 내용의 사본**을 돌려준다(표준 스케줄의 행동 dict·
    로그는 그대로). CWds를 지정하지 않은 행동은 건드리지 않는다. 입력은 바꾸지 않는다.
    """
    actions = list(actions)
    for i, action in enumerate(actions):
        if not isinstance(action, ParamAction):
            raise TypeError(f"pin_dsr_min: 항목 {i}가 ParamAction이 아니다 (받은 값 {action!r})")
    return _pin_all(actions, any("dsr_min" in action.pedca for action in actions))


def _pin_all(actions: list[ParamAction], pin: bool = True) -> list[ParamAction]:
    """`pin`이면 CWds를 지정하고 `dsr_min`이 없는 행동에 `dsr_min: 0`을 더한 사본, 아니면 같은 내용의 사본."""
    out = []
    for action in actions:
        pedca = dict(action.pedca)
        if pin and "cwds" in pedca and "dsr_min" not in pedca:
            pedca["dsr_min"] = 0
        out.append(ParamAction(pedca=pedca, edca=action.edca, pedca_enabled=action.pedca_enabled))
    return out


@dataclass(frozen=True)
class MenuItem:
    """메뉴 항목 하나 — 이름과 행동. `action.pedca`는 여섯 필드를 `PEDCA_PARAM_KEYS` 순서로 담는다
    (메뉴가 `dsr_min`을 고정하면 그 뒤에 `dsr_min` — 모듈 독스트링 "여섯 필드 밖의 일곱째")."""

    name: str
    action: ParamAction

    @property
    def pedca(self) -> dict[str, int]:
        return dict(self.action.pedca)

    @property
    def be_aifsn(self) -> int | None:
        """이 항목이 지정한 일반 EDCA BE AIFSN(결정 60) — 지정하지 않았으면 None."""
        return _be_aifsn_of(self.action.edca)

    @property
    def is_off(self) -> bool:
        """P-EDCA 끔 항목인가(결정 83 — `action.pedca_enabled is False`, P-EDCA 필드 없음)."""
        return self.action.pedca_enabled is False

    @property
    def label(self) -> str:
        if self.is_off:
            return off_label(self.be_aifsn)
        return menu_label(self.action.pedca, self.be_aifsn)


def _be_aifsn_of(edca: Mapping) -> int | None:
    """메뉴 항목의 EDCA 부분 → BE AIFSN. 비었으면 None. `{"aifsn": {"BE": int}}` 말고는 ValueError."""
    tables = {name: table for name, table in edca.items() if table}
    if not tables:
        return None
    aifsn = tables.get("aifsn")
    if set(tables) != {"aifsn"} or not isinstance(aifsn, Mapping) or set(aifsn) != {"BE"}:
        raise ValueError(
            f"메뉴 항목의 EDCA 부분은 일반 EDCA BE AIFSN 하나({{'aifsn': {{'BE': n}}}})만 지정할 수 있다 "
            f"(결정 60 — VO AIFSN·CW·TXOP은 건드리지 않는다). 받은 값 {dict(edca)!r}"
        )
    return aifsn["BE"]


def _as_action(where: str, value, strict: bool = True) -> ParamAction:
    """항목 값(ParamAction / 필드 dict / 메뉴 표기) → 검사된 ParamAction (여섯 필드 + 있으면 `dsr_min`, 있으면 EDCA BE AIFSN).

    `strict`면 표준 범위(§9.4.2.360.3, `dsr_min` 0; EDCA AIFSN은 §9.4.2.27·§10.23.2.4)까지, 아니면 키·타입과 성립
    조건(`dsr_min` 쌍 조건)만 본다. EDCA는 BE AIFSN 하나만 받는다(결정 60, 모듈 독스트링).
    """
    if isinstance(value, str) and parse_off_label(value) is not None:
        action = ParamAction(edca={"aifsn": {"BE": parse_off_label(value)}}, pedca_enabled=False)
    elif isinstance(value, str):
        pedca, be = parse_menu_label(value)
        action = ParamAction(pedca=pedca, edca={"aifsn": {"BE": be}} if be is not None else {})
    elif isinstance(value, ParamAction):
        action = value
    elif isinstance(value, Mapping):
        action = ParamAction(pedca=dict(value))
    else:
        raise TypeError(
            f"{where}: 항목은 ParamAction, P-EDCA 필드 dict, 조합 표기 문자열 중 하나여야 한다 "
            f"(받은 값 {value!r})"
        )
    if action.pedca_enabled is False:
        return _as_off_action(where, action, strict)
    if action.pedca_enabled is not None:
        raise ValueError(
            f"{where}: 메뉴 항목은 P-EDCA 파라미터(와 결정 60의 EDCA BE AIFSN)만 지정한다 — pedca_enabled는 끔 항목(결정 83, "
            "pedca_enabled=False + BE AIFSN, P-EDCA 필드 없음)에서만 받는다(켬은 메뉴가 원래 멤버십 복원으로 낸다)"
        )
    try:
        be = _be_aifsn_of(action.edca)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    missing = [k for k in PEDCA_PARAM_KEYS if k not in action.pedca]
    if missing:
        raise ValueError(
            f"{where}: 메뉴 항목은 P-EDCA 여섯 필드를 전부 지정해야 한다 — 빠진 것: {missing} "
            "(일부만 지정하면 직전 선택에 따라 결과 설정이 달라진다)"
        )
    # 키·타입 오류와 표준 범위(§9.4.2.360.3) — 기존 strict 경로 그대로. 범위 숫자를 여기 두지 않는다.
    # 여섯 필드에 CWds가 들어 있으므로 `dsr_min`을 담은 항목은 쌍 조건(dsr_min ≤ CWds)도 여기서 걸린다.
    try:
        action.validate(strict=strict)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    # 순서를 PEDCA_PARAM_KEYS로 맞춘 사본 — to_dict·로그가 항목마다 같은 모양이 되게.
    keys = PEDCA_PARAM_KEYS + (("dsr_min",) if "dsr_min" in action.pedca else ())
    return ParamAction(
        pedca={k: action.pedca[k] for k in keys},
        edca={"aifsn": {"BE": be}} if be is not None else {},
    )


def _as_off_action(where: str, action: ParamAction, strict: bool) -> ParamAction:
    """끔 항목(결정 83) = `ParamAction(edca={"aifsn": {"BE": b}}, pedca_enabled=False)` — P-EDCA 필드 없이, BE AIFSN은 꼭.

    P-EDCA를 끄는 항목은 P-EDCA 파라미터가 뜻이 없어 받지 않는다(결정 72 대조와 같다 — 그 값은 멤버가 없어 쓰이지 않는다).
    BE AIFSN이 없으면 끔 다음 항목이 무엇이냐에 따라 BE가 갈라지므로 거부한다(결정 60의 전부-또는-무와 같은 이유).
    """
    if action.pedca:
        raise ValueError(
            f"{where}: 끔 항목(pedca_enabled=False)은 P-EDCA 파라미터를 담지 않는다 — 받은 값 {action.pedca!r}"
        )
    try:
        be = _be_aifsn_of(action.edca)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    if be is None:
        raise ValueError(f"{where}: 끔 항목은 일반 EDCA BE AIFSN을 지정해야 한다(결정 83: 끔 + BE AIFSN 3)")
    try:
        action.validate(strict=strict)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    return ParamAction(edca={"aifsn": {"BE": be}}, pedca_enabled=False)


class ActionMenu:
    """이름 붙은 `ParamAction` K개의 순서 있는 집합.

        menu = MENU_K8
        menu[2]                      # -> ParamAction(pedca={... M3 ...}) — 부를 때마다 새 사본
        menu.index_of("M3")          # -> 2 (이름)
        menu.index_of("a2_cw1-3_ds0_p4_q1")    # -> 2 (조합 표기)
        menu.index_of(menu[2])       # -> 2 (ParamAction)
        menu.index_of({"kind": "param", "pedca": {...}})   # 하네스 결정 로그의 action 칸 그대로

    Args:
        items: `(이름, 값)` 쌍 또는 `MenuItem`. 값은 `ParamAction`, P-EDCA 여섯 필드 dict, 조합 표기
            문자열 중 하나. 순서가 인덱스다.
        default: 기본 항목 이름. None이면 D2.0 Table 37-1 기본값과 같은 항목이 있으면 그것(없으면 None).
        strict: True(기본)면 항목이 표준 범위 안이어야 한다. False면 표준 밖 항목(CWds 3, `dsr_min ≠ 0`)도
            받는다(성립 조건은 여전히 본다) — `to_dict`에 `"strict": false`로 남는다.
        pin_dsr_min: None(기본)이면 어떤 항목이 `dsr_min`을 담을 때만 전 항목에 `dsr_min`을 명시한다.
            True면 항상(모든 항목에 `dsr_min: 0`까지), False면 고정하지 않는다(그때 `dsr_min`을 담은 항목은
            ValueError — 고르면 설정이 이력에 따라 갈라지므로). 모듈 독스트링 "여섯 필드 밖의 일곱째".

    끔 항목(결정 83 — `"nopedca_be3"` 또는 `ParamAction(edca={"aifsn": {"BE": 3}}, pedca_enabled=False)`)이 하나라도 있으면
    `menu[i]`가 env 멤버십 키 ⑦을 싣는다(모듈 독스트링 "P-EDCA 끔").

    Raises:
        ValueError: 항목이 없음, 이름 규칙·중복(대소문자 무시), 여섯 필드 미지정, EDCA·멤버십 포함(끔 항목 말고),
            표준 범위 밖(strict 경로), 같은 조합 중복, 없는 default.
    """

    def __init__(
        self,
        items: Iterable,
        default: str | None = None,
        *,
        strict: bool = True,
        pin_dsr_min: bool | None = None,
    ) -> None:
        if not isinstance(strict, bool) or pin_dsr_min not in (None, True, False):
            raise TypeError(
                f"strict는 bool, pin_dsr_min은 None/True/False여야 한다 "
                f"(받은 값 {strict!r}, {pin_dsr_min!r})"
            )
        parsed: list[MenuItem] = []
        for i, item in enumerate(items):
            if isinstance(item, MenuItem):
                name, value = item.name, item.action
            else:
                try:
                    name, value = item
                except (TypeError, ValueError):
                    raise TypeError(
                        f"메뉴 항목 {i}는 (이름, 값) 쌍이거나 MenuItem이어야 한다 (받은 값 {item!r})"
                    ) from None
            if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
                raise ValueError(
                    f"메뉴 항목 {i}의 이름 {name!r} 는 [A-Za-z0-9._-]만 쓸 수 있다 (첫 글자는 영숫자)"
                )
            parsed.append(MenuItem(name, _as_action(f"메뉴 항목 {name!r}", value, strict)))
        if not parsed:
            raise ValueError("메뉴에 항목이 하나도 없다")
        carries = [item.name for item in parsed if "dsr_min" in item.action.pedca]
        if pin_dsr_min is False and carries:
            raise ValueError(
                f"pin_dsr_min=False인데 dsr_min을 담은 항목이 있다: {carries} — 고정하지 않으면 그 항목을 "
                "고른 뒤의 다른 항목이 dsr_min을 물려받는다"
            )
        pinned = bool(carries) if pin_dsr_min is None else pin_dsr_min
        if pinned:
            pinned_actions = _pin_all([item.action for item in parsed])
            parsed = [MenuItem(item.name, action) for item, action in zip(parsed, pinned_actions)]
        self._strict = strict
        self._pinned = pinned
        # 결정 60: BE AIFSN은 전부 아니면 전무 — 한 항목만 BE 5를 걸면 그 뒤 다른 항목을 골라도 5가 남는다.
        with_be = [item.name for item in parsed if item.be_aifsn is not None]
        if with_be and len(with_be) != len(parsed):
            raise ValueError(
                f"EDCA BE AIFSN을 지정한 항목({with_be})이 있으면 모든 항목이 지정해야 한다 — 아니면 BE를 바꾼 항목을 "
                "고른 뒤의 다른 항목이 그 값을 물려받는다(고르면 언제나 같은 설정이어야 한다, 결정 60)"
            )
        self._sets_be = bool(with_be)
        #: 끔 항목(결정 83)의 인덱스 — 있으면 `menu[i]`가 멤버십 키 ⑦을 싣는다(모듈 독스트링 "P-EDCA 끔").
        self._off = tuple(i for i, item in enumerate(parsed) if item.is_off)
        folded = [item.name.casefold() for item in parsed]
        if len(set(folded)) != len(folded):
            raise ValueError(f"메뉴 항목 이름이 겹친다(대소문자 무시): {[it.name for it in parsed]}")
        labels = [item.label for item in parsed]
        if len(set(labels)) != len(labels):
            dup = sorted({lab for lab in labels if labels.count(lab) > 1})
            raise ValueError(
                f"같은 조합이 두 번 있다: {dup} — 한 행동이 두 인덱스로 갈라지면 Q값이 나뉜다"
            )
        self._items: tuple[MenuItem, ...] = tuple(parsed)
        self._by_label = {item.label: i for i, item in enumerate(parsed)}
        self._by_name = {item.name: i for i, item in enumerate(parsed)}

        if default is None:
            self._default = self._by_label.get(combo_label(DEFAULT_PEDCA_FIELDS))
        else:
            if default not in self._by_name:
                raise ValueError(f"default {default!r} 가 메뉴에 없다 (있는 것: {list(self._by_name)})")
            self._default = self._by_name[default]

    # ------------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[ParamAction]:
        return (self[i] for i in range(len(self)))

    def __getitem__(self, key) -> "ParamAction | dict":
        """`menu[i]`(int, 음수 허용), `menu["M3"]`(이름), `menu["a2_cw1-3_ds0_p4_q1"]`(조합 표기) → env 행동의 **새** 사본.

        사본을 주는 이유: `ParamAction`은 frozen이지만 안의 dict는 살아 있어, 같은 객체를 돌려주면
        받은 쪽의 수정이 메뉴를 바꾼다. 범위 밖 int는 IndexError, 메뉴에 없는 문자열은 KeyError.

        BE AIFSN을 지정한 메뉴(`MENU_V2_BE`, 결정 60)는 `ParamAction` 대신 env의 범위 지정 행동
        `{"all": ParamAction(P-EDCA + EDCA BE), "ap": ParamAction(EDCA BE)}`를 돌려준다(모듈 독스트링) — AP 자신의
        EDCA 뷰까지 닿게. 그 밖의 메뉴는 지금까지와 같은 `ParamAction`이다.
        """
        if isinstance(key, str):
            index = self._by_name.get(key, self._by_label.get(key))
            if index is None:
                raise KeyError(f"{key!r} 는 메뉴의 이름도 조합 표기도 아니다 ({self!r})")
        elif _is_int(key):
            index = key
        else:
            raise TypeError(f"메뉴 인덱스는 int, 항목 이름, 조합 표기여야 한다 (받은 값 {key!r})")
        item = self._items[index]  # 범위 밖은 IndexError (시퀀스 규칙)
        if not self._sets_be:
            return ParamAction(pedca=dict(item.action.pedca))
        be = item.be_aifsn
        if item.is_off:
            # 끔(결정 83): BE AIFSN은 STA·AP에, P-EDCA는 건드리지 않고 멤버십만 env ⑦ "off"로.
            return {
                "all": ParamAction(edca={"aifsn": {"BE": be}}),
                "ap": ParamAction(edca={"aifsn": {"BE": be}}),
                "pedca_members": "off",
            }
        out = {
            "all": ParamAction(pedca=dict(item.action.pedca), edca={"aifsn": {"BE": be}}),
            "ap": ParamAction(edca={"aifsn": {"BE": be}}),
        }
        if self._off:
            # 끔이 있는 메뉴(결정 83): 끔 뒤에 고르면 원래 멤버십을 되살린다 — 이미 원래대로면 env가 아무 STA도 건드리지 않는다.
            out["pedca_members"] = "original"
        return out

    def item_action(self, key) -> ParamAction:
        """항목의 BSS 범위 `ParamAction`(P-EDCA 여섯 필드 [+ `dsr_min`] [+ EDCA BE AIFSN]) 사본 — 메뉴 형식과 무관하게.

        끔 항목(결정 83)은 `ParamAction(edca={"aifsn": {"BE": b}}, pedca_enabled=False)` — 결정 72 대조의 BSS 범위 행동과 같은 모양.
        """
        if isinstance(key, str):
            key = self.index_of(key)
        item = self._items[key]
        return ParamAction(pedca=dict(item.action.pedca), edca=dict(item.action.edca),
                           pedca_enabled=item.action.pedca_enabled)

    def __eq__(self, other) -> bool:
        if not isinstance(other, ActionMenu):
            return NotImplemented
        return self.to_dict() == other.to_dict()

    def __hash__(self) -> int:
        return hash((tuple((it.name, it.label) for it in self._items), self._default))

    def __repr__(self) -> str:
        body = ", ".join(f"{it.name}={it.label}" for it in self._items)
        return f"ActionMenu({body}; default={self.default_name})"

    # ------------------------------------------------------------------
    @property
    def items(self) -> tuple[MenuItem, ...]:
        return self._items

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(item.name for item in self._items)

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(item.label for item in self._items)

    @property
    def strict(self) -> bool:
        """항목이 표준 범위 안이어야 하는 메뉴인가 (`ActionMenu(strict=...)`)."""
        return self._strict

    @property
    def sets_be_aifsn(self) -> bool:
        """항목이 일반 EDCA BE AIFSN을 지정하는 메뉴인가(결정 60) — 그러면 `menu[i]`는 STA·AP 범위 지정 행동이다."""
        return self._sets_be

    @property
    def off_indices(self) -> tuple[int, ...]:
        """P-EDCA 끔 항목(결정 83)의 인덱스 — 없으면 빈 튜플."""
        return self._off

    @property
    def has_off(self) -> bool:
        """끔 항목이 있는 메뉴인가 — 그러면 `menu[i]`가 env 멤버십 키 ⑦("off"·"original")을 싣는다."""
        return bool(self._off)

    def is_off(self, index: int) -> bool:
        """인덱스 `index`가 끔 항목인가."""
        return self._items[index].is_off

    @property
    def pins_dsr_min(self) -> bool:
        """모든 항목이 `dsr_min`을 명시하는가 (모듈 독스트링 "여섯 필드 밖의 일곱째")."""
        return self._pinned

    def pinned(self) -> "ActionMenu":
        """모든 항목에 `dsr_min`을 명시한 사본 (없던 항목은 0). 이름·순서·default는 그대로.

        `dsr_min`이 바뀔 수 있는 실행(기준 설정에 `dsr_min ≠ 0`이 있거나 다른 행동이 그것을 바꾸는 실행)에서
        표준 메뉴를 쓸 때 — 그러면 표준 항목도 `dsr_min`을 0으로 되돌린다.
        """
        return ActionMenu(
            [(item.name, item.action) for item in self._items],
            default=self.default_name, strict=self._strict, pin_dsr_min=True,
        )

    @property
    def default_index(self) -> int | None:
        """기본 항목의 인덱스 (없으면 None)."""
        return self._default

    @property
    def default_name(self) -> str | None:
        return None if self._default is None else self._items[self._default].name

    def name_of(self, index: int) -> str:
        return self._items[index].name

    def label_of(self, index: int) -> str:
        return self._items[index].label

    def index_of(self, params) -> int:
        """행동·필드 dict·이름·조합 표기 → 인덱스. 메뉴에 없으면 ValueError (`list.index`와 같은 규칙).

        - `ParamAction`: P-EDCA 여섯 필드가 항목과 같고 멤버십이 비어 있어야 같은 항목이다. EDCA는 BE AIFSN을 지정한
          메뉴(결정 60)에서만 `{"aifsn": {"BE": n}}`로 와야 하고, 그 밖의 메뉴에서는 비어 있어야 한다.
        - dict: `"pedca"` 키가 있으면 그 값(하네스 결정 로그의 `action` 칸, `describe_action` — `"edca"` 칸도 함께),
          `"all"` 키가 있으면 env 범위 지정 행동(`menu[i]` 그대로 또는 결정 로그의 `{"kind": "scoped", ...}`) —
          `"ap"` 부분의 BE AIFSN이 `"all"`의 것과 같아야 한다. 그 밖에는 dict 자체를 P-EDCA 필드로 본다.
        - str: 항목 이름 또는 조합 표기.
        """
        if isinstance(params, str):
            if params in self._by_name:
                return self._by_name[params]
            if params in self._by_label:
                return self._by_label[params]
            raise ValueError(f"{params!r} 는 메뉴의 이름도 조합 표기도 아니다 ({self!r})")
        if isinstance(params, Mapping) and "all" in params:
            fields, edca, members = self._scoped_parts(params)
            if members is not None or self._off:
                return self._index_of_membership(fields, edca, members, params)
        elif isinstance(params, ParamAction):
            if params.pedca_enabled is False and not params.pedca and self._off:
                be = _be_aifsn_of(params.edca)
                label = off_label(be) if be is not None else None
                if label not in self._by_label:
                    raise ValueError(f"{params!r} 는 이 메뉴의 끔 항목이 아니다 ({self!r})")
                return self._by_label[label]
            if params.pedca_enabled is not None:
                raise ValueError(f"{params!r} 는 멤버십을 담고 있어 메뉴 항목이 아니다")
            fields, edca = params.pedca, params.edca
        elif isinstance(params, Mapping):
            if "pedca" in params:
                fields, edca = params["pedca"], params.get("edca") or {}
                if "pedca_enabled" in params:
                    raise ValueError(f"{params!r} 는 멤버십을 담고 있어 메뉴 항목이 아니다")
            else:
                fields, edca = params, {}
            if not isinstance(fields, Mapping):
                raise TypeError(f"pedca 칸이 dict가 아니다 (받은 값 {params!r})")
        else:
            raise TypeError(
                f"index_of는 ParamAction, dict, 이름·조합 표기 문자열을 받는다 (받은 값 {params!r})"
            )
        if set(fields) - {"dsr_min"} != set(PEDCA_PARAM_KEYS):
            raise ValueError(
                f"P-EDCA 여섯 필드(+ 선택적으로 dsr_min)가 정확히 있어야 메뉴 항목과 맞댈 수 있다 "
                f"(받은 키 {sorted(fields)})"
            )
        if not isinstance(edca, Mapping):
            raise TypeError(f"edca 칸이 dict가 아니다 (받은 값 {params!r})")
        be = _be_aifsn_of(edca)  # BE AIFSN 말고 다른 EDCA가 있으면 ValueError
        if self._sets_be and be is None:
            raise ValueError(f"이 메뉴의 항목은 EDCA BE AIFSN을 지정한다 — BE 없는 행동은 항목이 아니다 ({self!r})")
        if not self._sets_be and be is not None:
            raise ValueError(f"EDCA BE AIFSN을 담은 행동은 이 메뉴(P-EDCA만 지정)의 항목이 아니다 ({self!r})")
        label = menu_label(fields, be)
        if label not in self._by_label:
            raise ValueError(f"{label} 는 메뉴에 없다 ({self!r})")
        return self._by_label[label]

    def _index_of_membership(self, fields: Mapping, edca: Mapping, members, params) -> int:
        """멤버십 키 ⑦(결정 83)을 담은 범위 지정 행동 → 인덱스. 끔이 있는 메뉴의 행동은 언제나 이 키를 담는다(`__getitem__`)."""
        if not self._off:
            raise ValueError(f"이 메뉴에는 끔 항목이 없다 — 멤버십 키 ⑦을 담은 행동은 항목이 아니다 ({params!r})")
        if members not in ("off", "original"):
            raise ValueError(
                f"끔이 있는 메뉴의 항목은 멤버십 키 ⑦(\"off\"·\"original\")을 담는다 — 받은 값 {members!r} ({params!r})"
            )
        be = _be_aifsn_of(edca)
        if be is None:
            raise ValueError(f"이 메뉴의 항목은 EDCA BE AIFSN을 지정한다 — BE 없는 행동은 항목이 아니다 ({self!r})")
        if members == "off":
            if fields:
                raise ValueError(f"끔 행동은 P-EDCA 파라미터를 담지 않는다 (받은 값 {dict(fields)!r})")
            label = off_label(be)
        else:
            if set(fields) - {"dsr_min"} != set(PEDCA_PARAM_KEYS):
                raise ValueError(
                    f"P-EDCA 여섯 필드(+ 선택적으로 dsr_min)가 정확히 있어야 메뉴 항목과 맞댈 수 있다 "
                    f"(받은 키 {sorted(fields)})"
                )
            label = menu_label(fields, be)
        if label not in self._by_label:
            raise ValueError(f"{label} 는 메뉴에 없다 ({self!r})")
        return self._by_label[label]

    @staticmethod
    def _scoped_parts(params: Mapping) -> tuple[Mapping, Mapping, object]:
        """`{"all": …, "ap": …[, "pedca_members": …]}`(행동 그대로 또는 결정 로그 형태) → ("all"의 P-EDCA 필드, "all"의 EDCA,
        멤버십 키 ⑦의 값 또는 None). 어긋나면 ValueError."""

        def parts(value):
            if isinstance(value, ParamAction):
                if value.pedca_enabled is not None:
                    raise ValueError(f"{value!r} 는 멤버십을 담고 있어 메뉴 항목이 아니다")
                return dict(value.pedca), dict(value.edca)
            if isinstance(value, Mapping):
                if "pedca_enabled" in value:
                    raise ValueError(f"{value!r} 는 멤버십을 담고 있어 메뉴 항목이 아니다")
                return dict(value.get("pedca") or {}), dict(value.get("edca") or {})
            raise TypeError(f"범위 지정 행동의 부분이 ParamAction·dict가 아니다 (받은 값 {value!r})")

        extra = set(params) - {"all", "ap", "kind", "pedca_members"}
        if extra or params.get("kind", "scoped") != "scoped":
            raise ValueError(
                f"메뉴 항목의 범위 지정 행동은 'all'·'ap'(끔이 있는 메뉴는 'pedca_members'까지)만 담는다 (받은 키 {sorted(params)})"
            )
        fields, edca = parts(params["all"])
        if "ap" not in params:
            raise ValueError("BE AIFSN 메뉴 항목은 AP 부분('ap')이 있어야 한다 — AP의 EDCA 뷰에 닿지 않는다")
        ap_pedca, ap_edca = parts(params["ap"])
        if ap_pedca:
            raise ValueError(f"AP 부분은 P-EDCA를 담지 않는다 (받은 값 {ap_pedca!r})")
        if _be_aifsn_of(ap_edca) != _be_aifsn_of(edca):
            raise ValueError(f"AP 부분의 EDCA {ap_edca!r} 가 STA 부분의 BE AIFSN과 다르다 ({edca!r})")
        return fields, edca, params.get("pedca_members")

    # ------------------------------------------------------------------
    def applied_problems(self, index: int, info: Mapping) -> list[str]:
        """결정 로그 한 창의 `info`(env `StepResult.info`)가 항목 `index`의 **실효 값**과 맞는가 — 어긋난 점 목록(맞으면 빈 목록).

        - 모든 BSS의 `bss_params[*]["pedca"]`(그 창 동안 걸린 값) = 항목의 여섯 필드(+ `dsr_min`; info는 0이 아닐 때만
          싣는다 — 없으면 0). 항목이 `dsr_min`을 담지 않으면 실효 `dsr_min`은 0이어야 한다.
        - BE 메뉴(결정 60)면 `bss_params[*]["aifsn"]["BE"]` = 항목의 BE AIFSN, 그리고 이 창의 행동이 닿은 AP 전부
          (`info["params"]["ap"]`의 id)의 실효 EDCA(`info["sta_params"]`의 그 AP 항목 `edca.aifsn.BE`)도 같다.
          AP가 `sta_params`에 없으면(자기 뷰가 없는 AP) 그 BSS의 값으로 본다(BSS가 하나일 때).
        - 끔이 있는 메뉴(결정 83)면 멤버십도 본다 — env ⑦이 이 창의 info에 실은 `pedca_members`: 끔 항목은 멤버 0, 그 밖의 항목은
          멤버 = 시나리오의 원래 멤버. 끔 항목은 P-EDCA 필드를 보지 않는다(건드리지 않는 항목이라 직전 항목의 값이 남는다 — 멤버가
          없어 쓰이지 않는다).
        """
        item = self._items[index]
        problems: list[str] = []
        if self._off:
            problems += self._membership_problems(item, info)
        expected = {} if item.is_off else dict(item.action.pedca)
        for entry in info.get("bss_params") or []:
            view = entry.get("pedca") or {}
            for key, value in expected.items():
                got = view.get(key, 0 if key == "dsr_min" else None)
                if got != value:
                    problems.append(f"BSS {entry.get('bss_id')}: P-EDCA {key} = {got!r} ≠ {value!r}")
            if not item.is_off and "dsr_min" not in expected and view.get("dsr_min", 0) != 0:
                problems.append(f"BSS {entry.get('bss_id')}: dsr_min = {view.get('dsr_min')!r} ≠ 0")
        if not self._sets_be:
            return problems
        be = item.be_aifsn
        bss_be = {}
        for entry in info.get("bss_params") or []:
            got = (entry.get("aifsn") or {}).get("BE")
            bss_be[entry.get("bss_id")] = got
            if got != be:
                problems.append(f"BSS {entry.get('bss_id')}: EDCA AIFSN[BE] = {got!r} ≠ {be}")
        params = info.get("params") if isinstance(info.get("params"), Mapping) else {}
        ap_ids = [str(k) for k in (params.get("ap") or {})]
        if not ap_ids:
            problems.append("이 창의 행동에 AP 부분('ap')이 없다 — AP의 BE AIFSN을 확인할 수 없다")
        own = {str(e.get("sta_id")): e for e in info.get("sta_params") or []}
        for ap in ap_ids:
            entry = own.get(ap)
            if entry is not None and "edca" in entry:
                got = (entry["edca"].get("aifsn") or {}).get("BE")
            else:
                got = next(iter(bss_be.values())) if len(bss_be) == 1 else None
            if got != be:
                problems.append(f"AP {ap}: EDCA AIFSN[BE] = {got!r} ≠ {be}")
        return problems

    @staticmethod
    def _membership_problems(item: MenuItem, info: Mapping) -> list[str]:
        """끔이 있는 메뉴(결정 83): 이 창 info의 env ⑦ 멤버십(`pedca_members`)이 항목과 맞는가."""
        state = info.get("pedca_members")
        if not isinstance(state, Mapping):
            return ["이 창의 info에 멤버십(pedca_members)이 없다 — 끔이 있는 메뉴의 항목은 env ⑦ 키를 싣는다"]
        want_set = "off" if item.is_off else "original"
        problems = []
        if state.get("set") != want_set:
            problems.append(f"멤버십 행동 {state.get('set')!r} ≠ {want_set!r}")
        members = list(state.get("members") or [])
        expected = [] if item.is_off else list(state.get("original") or [])
        if members != expected:
            problems.append(f"P-EDCA 멤버 {members} ≠ {expected}")
        return problems

    def live_problems(self, index: int, sim, original_members=None) -> list[str]:
        """시뮬레이터의 **실효 값**이 항목 `index`와 맞는가 — 어긋난 점 목록(맞으면 빈 목록). 시험·감사용.

        non-AP STA마다 자기 P-EDCA 뷰의 여섯 필드(+ `dsr_min`; 항목에 없으면 0)를 본다. BE 메뉴(결정 60)면 STA·AP
        전부의 EDCA 뷰 `aifsn["BE"]`와 EDCAF가 실제로 쓰는 값(`edcafs["BE"].aifsn`)을 본다. 끔 항목(결정 83)이면 P-EDCA 필드 대신
        모든 non-AP STA가 멤버가 아님을 보고, 끔이 있는 메뉴의 다른 항목은 `original_members`(env의 `original_pedca_members`)를 주면
        멤버 = 그 집합임을 본다.
        """
        item = self._items[index]
        problems: list[str] = []
        expected = {} if item.is_off else dict(item.action.pedca)
        if not item.is_off:
            expected.setdefault("dsr_min", 0)
        for sta in sim.stations:
            if not sta.is_ap and item.is_off and sta.pedca_enabled:
                problems.append(f"STA {sta.id}: 끔인데 P-EDCA 멤버다")
            if not sta.is_ap and not item.is_off and self._off and original_members is not None:
                if sta.pedca_enabled != (sta.id in original_members):
                    problems.append(f"STA {sta.id}: 멤버십 {sta.pedca_enabled} ≠ 원래 {sta.id in original_members}")
            if not sta.is_ap:
                for key, value in expected.items():
                    got = getattr(sta.pedca_params, key)
                    if got != value:
                        problems.append(f"STA {sta.id}: P-EDCA {key} = {got!r} ≠ {value!r}")
            if self._sets_be:
                be = item.be_aifsn
                view, cache = sta.edca_params.aifsn["BE"], sta.edcafs["BE"].aifsn
                if (view, cache) != (be, be):
                    who = "AP" if sta.is_ap else "STA"
                    problems.append(f"{who} {sta.id}: EDCA AIFSN[BE] 뷰 {view} · EDCAF {cache} ≠ {be}")
        return problems

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        """JSON으로 쓸 수 있는 표현 — 체크포인트·결과 파일에 메뉴를 함께 싣는다.

        BE 메뉴(결정 60)의 항목은 `"edca_be_aifsn"` 키를 더 싣는다 — 그 밖의 메뉴는 이 키가 생기기 전과 같은 모양.
        """
        items = []
        for item in self._items:
            entry = {"name": item.name, "label": item.label, "pedca": item.pedca}
            if item.be_aifsn is not None:
                entry["edca_be_aifsn"] = item.be_aifsn
            if item.is_off:
                # 끔 항목(결정 83)만 이 키를 싣는다 — 그 밖의 메뉴의 dict 모양은 그대로.
                entry["pedca_enabled"] = False
            items.append(entry)
        out = {"items": items, "default": self.default_name}
        # strict 메뉴(기본)의 표현은 이 키가 생기기 전과 같다 — 체크포인트·결과 파일 모양 불변.
        if not self._strict:
            out["strict"] = False
        return out

    @classmethod
    def from_dict(cls, data: Mapping) -> "ActionMenu":
        """`to_dict`의 역. `label`이 있으면 `pedca`(·BE AIFSN)와 맞는지 확인한다(손으로 고친 파일의 불일치 방지)."""
        try:
            raw_items = data["items"]
        except (TypeError, KeyError):
            raise ValueError(f"메뉴 dict에 'items'가 없다 (받은 값 {data!r})") from None
        items = []
        for entry in raw_items:
            pedca = {k: entry["pedca"][k] for k in entry["pedca"]}
            be = entry.get("edca_be_aifsn")
            if "pedca_enabled" in entry:
                if entry["pedca_enabled"] is not False or pedca:
                    raise ValueError(f"메뉴 항목 {entry.get('name')!r}: pedca_enabled는 끔 항목(False, P-EDCA 필드 없음)만 싣는다")
                if be is None or entry.get("label", off_label(be)) != off_label(be):
                    raise ValueError(f"메뉴 항목 {entry.get('name')!r}: 끔 항목의 label·BE AIFSN이 맞지 않는다 ({entry!r})")
                items.append((entry["name"], ParamAction(edca={"aifsn": {"BE": be}}, pedca_enabled=False)))
                continue
            if "label" in entry and entry["label"] != menu_label(pedca, be):
                raise ValueError(
                    f"메뉴 항목 {entry.get('name')!r}: label {entry['label']!r} 와 pedca "
                    f"{menu_label(pedca, be)!r} 가 다르다"
                )
            value = pedca if be is None else ParamAction(pedca=pedca, edca={"aifsn": {"BE": be}})
            items.append((entry["name"], value))
        # `dsr_min` 고정은 항목의 pedca가 담고 있으므로(전 항목 명시) 자동 규칙으로 되살아난다.
        return cls(items, default=data.get("default"), strict=data.get("strict", True))


#: **결정 14 (저자, 2026-10-28)의 메뉴 K = 8** — 제안 8개 채택. 전부 AIFSN 2·CWds 0.
#: 출처는 DESIGN-agent-policy §6.3(거친 그리드 seed 1–3의 STA 수별 최선)과 "재seed 검사"(seed 4–6에서
#: 1위가 된 조합)·16 kB·20 MHz 표. M4가 D2.0 기본값(Table 37-1)이다.
MENU_K8 = ActionMenu(
    [
        ("M1", "a2_cw1-3_ds0_p2_q1"),  # CW 1/3 · QSRC 1 · PSRC 2 — S1 4대 최선(seed 1–3)
        ("M2", "a2_cw1-3_ds0_p3_q1"),  # CW 1/3 · QSRC 1 · PSRC 3 — S1 8대 최선
        ("M3", "a2_cw1-3_ds0_p4_q1"),  # CW 1/3 · QSRC 1 · PSRC 4 — S1 12·16대 최선(정적 오라클 P1)
        ("M4", "a2_cw7-7_ds0_p1_q2"),  # D2.0 기본값 (Table 37-1)
        ("M5", "a2_cw7-7_ds0_p1_q1"),  # 기본값에서 QSRC만 1
        ("M6", "a2_cw3-7_ds0_p4_q1"),  # CW 3/7 · QSRC 1 · PSRC 4 — 재seed 12·16대 1위, 20 MHz 8·16대
        ("M7", "a2_cw1-3_ds0_p4_q2"),  # CW 1/3 · QSRC 2 · PSRC 4 — QSRC 대조
        ("M8", "a2_cw1-3_ds0_p1_q1"),  # CW 1/3 · QSRC 1 · PSRC 1 — 재seed 4대 1위
    ],
    default="M4",
)


#: **메뉴 v2 (K = 7)** — CWds 정적 선별의 결정 45·46 규칙 결과(RESULTS-cwds-screen-2026-11-05 §2; 결정 56이 RL 행동 단위로
#: 채택). 자리 이름 M1–M8, M5는 빈자리(모듈 독스트링 "메뉴 v2"). 인덱스 0..6 = M1, M2, M3, M4, M6, M7, M8.
#: 전 항목 표준(CWds ≤ 2, `dsr_min` 없음 — 표준 0을 전제, 아니면 `.pinned()`). M4가 D2.0 기본값(Table 37-1).
MENU_V2 = ActionMenu(
    [
        ("M1", "a2_cw7-7_ds2_p1_q2"),  # M4 + CWds 2 — 1단계(CWds 3과 동률, 표준 값 우선) · 펼쳐 넣기 VO 12대 −24~25 %
        ("M2", "a2_cw3-7_ds2_p4_q1"),  # M6 + CWds 2 — 2단계(ds-1to0과 동률, 표준 값 우선) · VO12·BE12 등 −4~11 %
        ("M3", "a2_cw1-3_ds0_p4_q1"),  # 기준 — 메뉴 v1 M3 (CW 1/3 · PSRC 4 · QSRC 1)
        ("M4", "a2_cw7-7_ds0_p1_q2"),  # 기준 — D2.0 기본값 (Table 37-1)
        ("M6", "a2_cw3-7_ds0_p4_q1"),  # 기준 — 메뉴 v1 M6 (CW 3/7 · PSRC 4 · QSRC 1)
        ("M7", "a2_cw1-3_ds0_p4_q2"),  # 기준 — 메뉴 v1 M7 (M3에서 QSRC만 2)
        ("M8", "a2_cw7-7_ds0_p4_q1"),  # 기준 — 재시도 묶음 (M4에서 PSRC 4 · QSRC 1)
    ],
    default="M4",
)

#: **메뉴 v2 × 일반 EDCA BE AIFSN {3, 5} (K = 14)** — 결정 60. 인덱스 0..6 = `MENU_V2` 항목 + BE 3(이름·표기가 `MENU_V2`와
#: 같다), 7..13 = 같은 순서 + BE 5(이름 `M1-be5` …, 표기 꼬리 `_be5`). `menu[i]`는 STA(전 BSS)와 AP 모두에 BE AIFSN을
#: 거는 범위 지정 행동이다(모듈 독스트링). BE 3 = `BE_AIFSN_DEFAULT`, BE 5 = `BE_AIFSN_AGILE`(AGILE 논문 Table 2).
MENU_V2_BE = ActionMenu(
    [(it.name, ParamAction(pedca=it.pedca, edca={"aifsn": {"BE": BE_AIFSN_DEFAULT}})) for it in MENU_V2.items]
    + [(f"{it.name}-be{BE_AIFSN_AGILE}", ParamAction(pedca=it.pedca, edca={"aifsn": {"BE": BE_AIFSN_AGILE}}))
       for it in MENU_V2.items],
    default="M4",
)

#: **메뉴 v2 × BE AIFSN {3, 5} + P-EDCA 끔 (K = 15)** — 결정 83. 인덱스 0..13 = `MENU_V2_BE` 그대로, 14 = `OFF`(표기 `nopedca_be3`
#: = 결정 72 대조의 `OFF+BE3`): 모든 non-AP STA가 P-EDCA에서 빠지고 일반 EDCA BE AIFSN 3(STA·AP, `BE_AIFSN_DEFAULT`). 끔이 있어
#: `menu[i]`가 env 멤버십 키 ⑦을 싣는다 — 끔이 아닌 항목은 원래 멤버십을 되살린다(모듈 독스트링 "P-EDCA 끔").
MENU_V2_BE_OFF = ActionMenu(
    [(it.name, it.action) for it in MENU_V2_BE.items] + [("OFF", off_label(BE_AIFSN_DEFAULT))],
    default="M4",
)


#: **메뉴 v3 (K = 6)** — 표준 타이밍 재선별(재실행 4-4, 결정 45·46 규칙 + 결정 129 표준 후보만, 결정 135 ① 채택). 자리 이름 M1–M8,
#: M2·M5는 빈자리(모듈 독스트링 "메뉴 v3"). 인덱스 0..5 = M1, M3, M4, M6, M7, M8. **M1이 메뉴 v2와 다르다**(M8 + CWds 2).
#: 전 항목 표준(CWds ≤ 2, `dsr_min` 없음). M4가 D2.0 기본값(Table 37-1).
MENU_V3 = ActionMenu(
    [
        ("M1", "a2_cw7-7_ds2_p4_q1"),  # M8 + CWds 2 — 1단계 유일 통과(16000 B VO12 펼쳐 넣기 −25~29 %), 2단계 통과 후보 없음
        ("M3", "a2_cw1-3_ds0_p4_q1"),  # 기준 — 메뉴 v1 M3
        ("M4", "a2_cw7-7_ds0_p1_q2"),  # 기준 — D2.0 기본값 (Table 37-1)
        ("M6", "a2_cw3-7_ds0_p4_q1"),  # 기준 — 메뉴 v1 M6
        ("M7", "a2_cw1-3_ds0_p4_q2"),  # 기준 — 메뉴 v1 M7
        ("M8", "a2_cw7-7_ds0_p4_q1"),  # 기준 — 재시도 묶음
    ],
    default="M4",
)

#: **메뉴 v3 × 일반 EDCA BE AIFSN {3, 5} (K = 12)** — `MENU_V2_BE`와 같은 규칙(결정 60). 인덱스 0..5 = BE 3, 6..11 = BE 5.
MENU_V3_BE = ActionMenu(
    [(it.name, ParamAction(pedca=it.pedca, edca={"aifsn": {"BE": BE_AIFSN_DEFAULT}})) for it in MENU_V3.items]
    + [(f"{it.name}-be{BE_AIFSN_AGILE}", ParamAction(pedca=it.pedca, edca={"aifsn": {"BE": BE_AIFSN_AGILE}}))
       for it in MENU_V3.items],
    default="M4",
)

#: **메뉴 v3 × BE AIFSN {3, 5} + P-EDCA 끔 (K = 13)** — `MENU_V2_BE_OFF`와 같은 규칙(결정 83). 인덱스 0..11 = `MENU_V3_BE`, 12 = `OFF`.
MENU_V3_BE_OFF = ActionMenu(
    [(it.name, it.action) for it in MENU_V3_BE.items] + [("OFF", off_label(BE_AIFSN_DEFAULT))],
    default="M4",
)

#: 학습·평가 스크립트의 `--menu` 이름 → 메뉴. "k8" = 결정 14(s1s2 기본), "v2" = 결정 45·46·56, "v2-be" = 결정 60, "v2-be-off" = 결정 83
#: (메뉴 v2 셋은 13 µs 결과 재현용), "v3"·"v3-be"·"v3-be-off" = 표준 타이밍 재선별(결정 135 ①, K = 6·12·13).
MENUS: dict[str, ActionMenu] = {"k8": MENU_K8, "v2": MENU_V2, "v2-be": MENU_V2_BE, "v2-be-off": MENU_V2_BE_OFF,
                                "v3": MENU_V3, "v3-be": MENU_V3_BE, "v3-be-off": MENU_V3_BE_OFF}
#: 새 작업(표준 타이밍 재실행 6-x·7-x·8-x)의 끔 있는 메뉴 이름 — `--scenario s3train`의 기본(결정 135 ①).
NEW_WORK_MENU = "v3-be-off"


def menu_name_of(menu: "ActionMenu") -> str | None:
    """메뉴 → `MENUS`의 이름(같은 항목·기본값인 첫 이름). 등록되지 않은 메뉴는 None."""
    for name, candidate in MENUS.items():
        if candidate == menu:
            return name
    return None


def menu_by_name(name: str) -> ActionMenu:
    """`--menu` 이름 → 메뉴. 모르는 이름은 ValueError."""
    if name not in MENUS:
        raise ValueError(f"메뉴 이름 {name!r} 는 {list(MENUS)} 중 하나여야 한다")
    return MENUS[name]
