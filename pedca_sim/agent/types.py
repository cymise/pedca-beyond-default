"""에이전트 인터페이스의 기본 타입: 관측(Observation), 행동(Action), 보상.

AGILE 논문 6장(AGILE-Q)의 정의를 그대로 구현한다.
  상태  s_t = (L̄_t, q_t^(τ), c_t)              ... 식 (12)
  행동  A   = {a_EDCA, a_Hi, a_Low}             ... 식 (13)
  보상  r_t = -(w1·L̄_t + w2·q_t^(τ) + w3·c_t)   ... 식 (15)

DQN이든 LLM/SLM이든 이 세 가지만 알면 정책을 붙일 수 있다.

행동 공간 확장(AS-1)으로 `ParamAction`이 추가되었다. 세 모드 중 하나를 고르는
`Action` enum과 달리 **파라미터를 직접 지정한다**. 둘은 병행 가능하며,
`Action` 경로는 AGILE-Q 재현용으로 그대로 남는다.

AS-2는 거기에 **누가 그 파라미터를 정하는가**의 축을 얹는다. 후속 연구의 비교
대상이 셋이다.

  (a) 중앙  — AP가 BSS 전체에 일괄 고지. §9.4.2.360.3의 P-EDCA Operation
             Parameters element가 AP 고지 구조이므로 표준 기본이다.
  (b) 개별  — STA마다 다른 값. 표준에 배포 수단이 **없는** what-if이고,
             개별화가 얼마를 벌어 주는지의 상한을 재는 데 쓴다.
  (c) 하이브리드 — AP가 허용 **범위**를 고지하고 STA가 그 안에서 자율적으로
             고른다. MU-EDCA(§9.4.2.251)와 OBSS PD(§26.10)에 전례가 있다.

(a)(b)는 적용 스코프의 문제라 `Simulator.apply_params`가, (c)는 경계의 문제라
`ActionBounds`가 맡는다. STA별 상태를 보려면 `StaObservation`이 필요하다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict, replace
from enum import Enum
from typing import ClassVar

from ..config import AC_LIST, PEDCA_DS_SLOT_AIFSN, AgileMode, EdcaConfig, PedcaConfig


class Action(str, Enum):
    """AGILE-Q 행동 공간 (식 13). 각 행동은 AIFSN 설정 하나에 대응한다."""

    EDCA = "edca"  # a_EDCA : 표준 EDCA (AIFSN[VO]=2, BE=3, PEDCA=2)
    HIGH = "high"  # a_Hi   : P-EDCA 우선  (VO=4, BE=5, PEDCA=2)
    LOW = "low"  # a_Low  : legacy 우선  (VO=2, BE=5, PEDCA=3)

    def to_agile_mode(self) -> AgileMode:
        return {
            Action.EDCA: AgileMode.OFF,
            Action.HIGH: AgileMode.HIGH,
            Action.LOW: AgileMode.LOW,
        }[self]

    @classmethod
    def from_any(cls, value) -> "Action":
        """문자열/인덱스/Action 무엇이든 Action으로 정규화한다.

        LLM이 "high", "a_Hi", "HIGH", 1 등 어떤 형태로 답해도 받아들이기 위함.
        """
        if isinstance(value, Action):
            return value
        if isinstance(value, int):
            return list(cls)[value]
        text = str(value).strip().lower().lstrip("a_")
        aliases = {
            "edca": cls.EDCA, "off": cls.EDCA, "legacy": cls.EDCA, "0": cls.EDCA,
            "hi": cls.HIGH, "high": cls.HIGH, "1": cls.HIGH,
            "low": cls.LOW, "lo": cls.LOW, "2": cls.LOW,
        }
        if text not in aliases:
            raise ValueError(f"알 수 없는 행동: {value!r} (가능: {[a.value for a in cls]})")
        return aliases[text]


ACTIONS = tuple(Action)


# ----------------------------------------------------------------------
# 파라미터화된 행동 (행동 공간 확장 AS-1)
# ----------------------------------------------------------------------
#: ParamAction이 건드릴 수 있는 P-EDCA 필드 — "P-EDCA 여섯 필드". 전부 D2.0 §9.4.2.360.3의
#: P-EDCA Parameter Set element로 **실제 인코딩되는** 값들이다. (ParamAction은 여기에 표준 밖
#: 연구 확장 `PEDCA_EXTENSION_KEYS`를 더해 받는다 — 아래.)
#: `enabled`/`icr_mode` 같은 구조 스위치는 일부러 뺐다 — 실행 중에 바꾸면
#: 그 실행이 무엇을 측정한 것인지 말할 수 없게 된다.
PEDCA_PARAM_KEYS: tuple[str, ...] = (
    "aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold",
)

#: ParamAction이 받는 **표준 밖 연구 확장** P-EDCA 필드 (인코딩되는 값이 아니다).
#: `dsr_min` = DS-CTS 슬롯 DSr의 하한(`PedcaConfig.dsr_min`, 결정 33) — 표준은 0만 합법이라
#: strict 검증(`ParamAction.validate(strict=True)`)은 0이 아닌 값을 거부한다.
#: `PEDCA_PARAM_KEYS`에 넣지 않은 이유: 그 튜플은 "P-EDCA 여섯 필드"로 메뉴 항목·조합 표기·
#: env info·실험 스크립트가 그대로 쓰므로, 넣으면 기본 실행의 출력 모양이 바뀐다.
PEDCA_EXTENSION_KEYS: tuple[str, ...] = ("dsr_min",)

#: `ParamAction(pedca=...)`·`ActionBounds(pedca=...)`가 받는 키 전체.
PEDCA_ACTION_KEYS: tuple[str, ...] = PEDCA_PARAM_KEYS + PEDCA_EXTENSION_KEYS

#: ParamAction이 건드릴 수 있는 EDCA 필드. 값은 **AC별 dict**다
#: ({"aifsn": {"VO": 2, "BE": 3}} 형태).
EDCA_PARAM_KEYS: tuple[str, ...] = (
    "aifsn", "cwmin", "cwmax", "txop_limit", "msdu_lifetime_us",
)

#: EDCA Parameter Set element 는 **REVmf D2.1 기준 §9.4.2.27** 이다
#: (802.11-2020 에서는 §9.4.2.28 — 이 파일의 다른 §9.4.2.27 인용도 전부 같은 절이다).
#: 원문 대조 기록은 docs/REFERENCES.md §1.
#: AIFSN 필드 폭 (§9.4.2.27 Table 9-146, ACI/AIFSN field의 AIFSN 서브필드 4비트).
_AIFSN_MAX = 15
#: ECWmin/ECWmax 필드 폭 (§9.4.2.27, ECWmin/ECWmax field 각 4비트).
_ECW_MAX = 15
#: TXOP Limit 필드는 16비트이고 단위가 32 us 다 (§9.4.2.27).
_TXOP_UNIT_US = 32
_TXOP_MAX_US = 65_535 * _TXOP_UNIT_US
#: dot11EDCATableMSDULifetime은 TU 단위 Unsigned32 (0..500) 다 (Annex C.3).
_TU_US = 1024
_MSDU_LIFETIME_MAX_US = 500 * _TU_US


def _is_int(value) -> bool:
    """bool은 int의 부분형이지만 파라미터 값으로는 오류다."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_pow2_minus_1(value: int) -> bool:
    return value >= 0 and (value + 1) & value == 0


@dataclass(frozen=True)
class ParamAction:
    """EDCA/P-EDCA 파라미터를 직접 지정하는 행동.

    `Action` enum이 "세 모드 중 하나"였다면 이쪽은 **파라미터 자체**가 행동이다.
    빈 dict는 '그 항목은 그대로'라는 뜻이므로 부분 갱신이 된다.

        ParamAction(pedca={"cwds": 2})                  # DS-CTS 슬롯만 랜덤화
        ParamAction(pedca={"cwds": 0, "dsr_min": -1})   # DSr ∈ {-1, 0} — 표준 밖(결정 33)
        ParamAction(edca={"aifsn": {"VO": 4, "BE": 5}}) # AGILE HIGH와 같은 효과
        ParamAction(pedca_enabled=False)                # P-EDCA 멤버십 해제 (AS-2)

    적용은 `Simulator.apply_params()`가 한다. 스코프(전 BSS / 특정 BSS / 특정 STA)는
    행동이 아니라 적용 지점에서 정한다 — 같은 행동을 BSS별·STA별로 다르게 줄 수
    있어야 다중 BSS 중앙 에이전트도, STA별 에이전트도 붙일 수 있기 때문이다.

    frozen이지만 안에 든 dict까지 얼릴 수는 없다. 생성 시 **사본을 뜨므로**
    호출자가 원본 dict를 나중에 바꿔도 행동은 변하지 않는다.
    """

    pedca: dict = field(default_factory=dict)
    edca: dict = field(default_factory=dict)
    #: P-EDCA **멤버십**: 이 스코프의 STA가 P-EDCA STA인가 (AS-2).
    #: None = 무변경이고 그것이 기본이다.
    #:
    #: 위 두 dict와 성격이 다르다 — `pedca`/`edca`가 §9.4.2.360.3 / §9.4.2.27로
    #: **인코딩되는 값**인 반면 이쪽은 '누가 이 기능을 쓰는가'다. 그래서
    #: `_encoding_problems`의 대상이 아니고(인코딩할 필드가 없다), 허용 여부는
    #: 경계층(`ActionBounds.allow_pedca_enabled`)이 정한다.
    #:
    #: 켜고 끄는 것이 파라미터 조정과 **같은 층의 행동이 아니라는 점**이 연구상
    #: 중요하다: P-EDCA STA 수를 바꾸는 것은 부하 구성을 바꾸는 것이고,
    #: 파라미터 조정과 섞으면 무엇이 개선을 만들었는지 분리되지 않는다.
    pedca_enabled: bool | None = None

    def __post_init__(self) -> None:
        # 형태 검사는 validate()가 한다. 여기서는 사본만 뜨되, dict가 아닌 값이
        # 들어와도 **여기서 죽지 않고** validate()가 무엇이 잘못됐는지 말하게 둔다.
        # 그 약속은 바깥 컨테이너에도 걸린다 — `dict(비매핑)`/`비매핑.items()`가
        # 여기서 TypeError·AttributeError로 터지면 "validate()가 말한다"가 거짓이 된다.
        if hasattr(self.pedca, "items"):
            object.__setattr__(self, "pedca", dict(self.pedca))
        if hasattr(self.edca, "items"):
            object.__setattr__(
                self,
                "edca",
                {
                    name: dict(table) if hasattr(table, "items") else table
                    for name, table in self.edca.items()
                },
            )

    # ------------------------------------------------------------------
    def is_empty(self) -> bool:
        return (
            not self.pedca
            and not any(self.edca.values())
            and self.pedca_enabled is None
        )

    def validate(
        self,
        strict: bool = True,
        base_pedca: PedcaConfig | None = None,
        base_edca: EdcaConfig | None = None,
    ) -> list[str]:
        """행동을 검사한다. 표준 인코딩 위반 목록을 반환한다.

        검사가 **두 층**이라는 점이 중요하다.

        1. 키·타입 오류는 `strict`와 무관하게 항상 ValueError다. 오타 난 키를
           조용히 무시하면 에이전트가 "적용했다"고 믿는 값이 실제로는 반영되지
           않는다 — 학습이 존재하지 않는 인과를 배우게 된다.
        2. **표준 인코딩 가능성**(§9.4.2.360.3 등)은 `strict`일 때만 예외가 된다.
           연구용으로 표준 밖 값을 일부러 쓰는 경로가 이미 있기 때문이다
           (AGILE LOW 모드의 P-EDCA AIFSN=3, `SimConfig.strict_standard` 참조).

        어느 쪽이든 **보고 대상은 이 행동이 건드린 필드가 관여하는 문제뿐이다.**
        기준 설정의 선재 위반을 행동의 잘못으로 세면, 한 번 범위를 벗어난 STA가
        그 필드를 건드리지도 않는 행동까지 영구히 거부당한다.

        `base_pedca`는 **P-EDCA 표준 판정을 바꾸지 않는다.** §9.4.2.360.3의 P-EDCA
        필드에는 교차 제약이 없어 필드별로 독립 판정되기 때문이다 — 이 인자를
        남겨 두는 것은 EDCA 쪽과 호출 형태를 맞추기 위해서다. (`PedcaConfig.validate`
        독스트링 참조.) **예외 하나 — 연구 확장 `dsr_min`의 성립 조건**(결정 33,
        `PedcaConfig.dsr_min_errors`: dsr_min ≤ CWds, 호환 플래그·`randomize_ds_slot=False`와
        동시 불가)은 쌍 조건이라 `base_pedca` 위에 얹어 본다. 이 행동이 `dsr_min`이나
        `cwds`를 건드릴 때만 보고, 걸리면 `strict`와 무관하게 ValueError다(설정 자체가
        성립하지 않으므로 '표준 밖'이 아니라 오류다). `base_pedca`가 None이면 두 키를 한
        행동에 넣은 경우만 Table 37-1 기본값 위에서 본다 — EDCA CWmin/CWmax와 같은 규칙.

        `base_edca`는 반대로 **판정을 바꾼다.** §9.4.2.27에는 필드 간 제약
        CWmin ≤ CWmax 가 있어서, 한쪽만 준 행동은 지금 설정을 모르면 판정할 수
        없다. 그래서 cwmin/cwmax는 **어느 한쪽이라도 건드리면** 병합 결과의 쌍을
        본다. None이면 그 항목은 검사하지 않는다 (두 키를 한 행동에 넣은 경우는
        기준 없이도 그대로 잡힌다).
        """
        self._check_structure()
        self._check_ds_slot_extension(base_pedca)
        problems = self._encoding_problems(base_pedca, base_edca)
        if strict and problems:
            raise ValueError(
                "행동 파라미터가 표준 인코딩 범위를 벗어남:\n  - " + "\n  - ".join(problems)
            )
        return problems

    # ------------------------------------------------------------------
    def _check_structure(self) -> None:
        """키·타입 검사. strict와 무관하게 항상 돈다."""
        if self.pedca_enabled is not None and not isinstance(self.pedca_enabled, bool):
            raise ValueError(
                f"pedca_enabled={self.pedca_enabled!r} 는 bool 이거나 None(무변경)이어야 한다"
            )
        if not hasattr(self.pedca, "items"):
            raise ValueError(
                f"pedca 는 {{필드: 값}} dict 여야 한다 — 받은 값: {self.pedca!r}"
            )
        if not hasattr(self.edca, "items"):
            raise ValueError(
                f"edca 는 {{필드: {{AC: 값}}}} dict 여야 한다 — 받은 값: {self.edca!r}"
            )
        for key, value in self.pedca.items():
            if key not in PEDCA_ACTION_KEYS:
                raise ValueError(
                    f"pedca 키 {key!r} 는 조정 대상이 아니다 (가능: {list(PEDCA_ACTION_KEYS)})"
                )
            if not _is_int(value):
                raise ValueError(f"pedca[{key!r}]={value!r} 는 int 여야 한다")
            if key == "dsr_min":
                # 연구 확장(결정 33): 음수가 쓰임새다(-1 → DS-CTS 슬롯 AIFSN 1). 값만으로 판정되는
                # 하한(AIFSN ≥ 1)은 여기서, 쌍 조건은 `_check_ds_slot_extension`이 본다.
                if PEDCA_DS_SLOT_AIFSN + value < 1:
                    raise ValueError(
                        f"pedca['dsr_min']={value} -> DS-CTS 슬롯 AIFSN "
                        f"{PEDCA_DS_SLOT_AIFSN + value} < 1 (AIFSN 0 = SIFS 간격) — "
                        f"dsr_min ≥ {1 - PEDCA_DS_SLOT_AIFSN} 이어야 한다"
                    )
            elif value < 0:
                raise ValueError(f"pedca[{key!r}]={value} 는 음수일 수 없다")

        for name, table in self.edca.items():
            if name not in EDCA_PARAM_KEYS:
                raise ValueError(
                    f"edca 키 {name!r} 는 조정 대상이 아니다 (가능: {list(EDCA_PARAM_KEYS)})"
                )
            if not hasattr(table, "items"):
                raise ValueError(
                    f"edca[{name!r}] 는 AC별 dict 여야 한다 "
                    f'(예: {{{name!r}: {{"VO": ...}}}}) — 받은 값: {table!r}'
                )
            for ac, value in table.items():
                if ac not in AC_LIST:
                    raise ValueError(
                        f"edca[{name!r}] 의 키 {ac!r} 는 AC가 아니다 (AC_LIST={AC_LIST})"
                    )
                if not _is_int(value):
                    raise ValueError(f"edca[{name!r}][{ac!r}]={value!r} 는 int 여야 한다")
                if value < 0:
                    raise ValueError(f"edca[{name!r}][{ac!r}]={value} 는 음수일 수 없다")
                # EdcaConfig.__post_init__ 과 같은 이유로 0도 막는다: lifetime 0은
                # '미적용'이 아니라 '전부 즉시 폐기'다. 미적용을 원하면 키를 빼야 한다.
                if name == "msdu_lifetime_us" and value == 0:
                    raise ValueError(
                        f"edca['msdu_lifetime_us'][{ac!r}]=0 — MSDU lifetime은 양수여야 "
                        "한다 (0은 미적용이 아니라 즉시 폐기다)"
                    )

    def _check_ds_slot_extension(self, base_pedca: PedcaConfig | None) -> None:
        """연구 확장 `dsr_min`의 쌍 조건(`PedcaConfig.dsr_min_errors`) — 걸리면 ValueError.

        이 행동이 `dsr_min`이나 `cwds`를 건드릴 때만 본다(`validate` 독스트링: 보고 대상은 이
        행동이 건드린 필드가 관여하는 문제뿐). 판정 대상은 **기준 설정에 이 행동을 얹은 결과**다.
        기준이 없으면 두 키가 함께 온 경우만 Table 37-1 기본값 위에서 본다. 결과의 `dsr_min`이
        0이면 `dsr_min_errors`가 즉시 빈 목록을 돌려주므로 표준 행동의 판정은 그대로다.
        """
        touched = {"dsr_min", "cwds"} & set(self.pedca)
        if not touched:
            return
        if base_pedca is None:
            if touched != {"dsr_min", "cwds"}:
                return
            base_pedca = PedcaConfig()
        merged = replace(base_pedca, **self.pedca)
        errors = merged.dsr_min_errors()
        if errors:
            raise ValueError(
                "행동을 적용하면 DS-CTS 슬롯 연구 확장(dsr_min)이 성립하지 않음:\n  - "
                + "\n  - ".join(errors)
            )

    def _encoding_problems(
        self,
        base_pedca: PedcaConfig | None,
        base_edca: "EdcaConfig | None" = None,
    ) -> list[str]:
        """표준 인코딩 가능성 검사. 위반 목록을 반환한다 (예외를 던지지 않는다)."""
        problems: list[str] = []

        # ---- P-EDCA: PedcaConfig.validate 를 그대로 재사용한다 ----
        # 사본에 부분 갱신을 얹고 검사하면 §9.4.2.360.3 판정이 한 곳에만 남는다.
        #
        # 기준을 **Table 37-1 기본값**으로 고정한다 (`base_pedca`가 아니다).
        # §9.4.2.360.3의 P-EDCA 필드에는 교차 제약이 없고 필드별 reserved 규정뿐이라
        # (ECWmin ≤ ECWmax 같은 쌍 조건이 없다 — `PedcaConfig.validate` 참조),
        # 기본값은 전부 합법이므로 여기 남는 문제는 **이 행동이 지정한 필드의 것뿐**이다.
        # 기준을 그대로 쓰면 기준의 **선재 위반**까지 이 행동의 잘못으로 세게 되고,
        # 그러면 한 번 범위를 벗어난 STA가 그 필드를 건드리지도 않는 행동까지 영구히
        # 거부당한다 (경계층에서 복구 불능이 된다).
        #
        # 부르는 것은 `validate`가 아니라 그 표준 판정 부분(`standard_problems`)이다 — 사본의
        # 나머지 필드가 기본값이라, `dsr_min_errors`(연구 확장의 쌍 조건)를 여기서 돌리면
        # `{"dsr_min": 1}`처럼 실제 기준(CWds 2)에서는 성립하는 행동이 CWds 0 기본값 때문에
        # 거부된다. 쌍 조건은 `_check_ds_slot_extension`이 실제 기준 위에서 본다.
        if self.pedca:
            probe = replace(PedcaConfig(), **self.pedca)
            problems.extend(probe.standard_problems())

        # ---- EDCA: §9.4.2.27 (EDCA Parameter Set element) 인코딩 ----
        cwmin = self.edca.get("cwmin", {})
        cwmax = self.edca.get("cwmax", {})
        for ac, value in self.edca.get("aifsn", {}).items():
            # §10.23.2.4: non-AP STA의 AIFSN은 2 이상이다 (AIFSN=1은 AP 전용).
            if value < 2:
                problems.append(f"EDCA AIFSN[{ac}]={value} < 2 (§10.23.2.4: non-AP STA는 2 이상)")
            elif value > _AIFSN_MAX:
                problems.append(
                    f"EDCA AIFSN[{ac}]={value} > {_AIFSN_MAX} — AIFSN 서브필드(4비트) 초과"
                )
        for name, table in (("CWmin", cwmin), ("CWmax", cwmax)):
            for ac, value in table.items():
                if not _is_pow2_minus_1(value):
                    problems.append(
                        f"EDCA {name}[{ac}]={value} 는 2^ECW-1 형태가 아님 -> 인코딩 불가"
                    )
                elif value.bit_length() > _ECW_MAX:
                    problems.append(
                        f"EDCA {name}[{ac}]={value} 는 ECW>{_ECW_MAX} -> 인코딩 불가"
                    )
        # CWmin ≤ CWmax 는 §9.4.2.27의 유일한 **필드 간** 제약이라, 부분 갱신을
        # 행동만 보고 판정할 수 없는 유일한 항목이기도 하다. 기준 설정 위에 얹어
        # 본다 — 그러지 않으면 두 키를 한 행동에 넣으면 잡히고 두 step으로 나눠
        # 주면 통과하는 비대칭이 생기고, strict 스위치가 막으려던 상태(인코딩
        # 불가능한 설정)에 에이전트가 그대로 도달한다.
        merged_min = dict(base_edca.cwmin) if base_edca is not None else {}
        merged_max = dict(base_edca.cwmax) if base_edca is not None else {}
        merged_min.update(cwmin)
        merged_max.update(cwmax)
        for ac in sorted((set(cwmin) | set(cwmax)) & set(merged_min) & set(merged_max)):
            if merged_min[ac] > merged_max[ac]:
                problems.append(
                    f"EDCA CWmin[{ac}]={merged_min[ac]} > CWmax[{ac}]={merged_max[ac]}"
                )
        for ac, value in self.edca.get("txop_limit", {}).items():
            if value % _TXOP_UNIT_US:
                problems.append(
                    f"TXOP limit[{ac}]={value} us 는 {_TXOP_UNIT_US} us 의 배수가 아님 "
                    "(§9.4.2.27: TXOP Limit 필드 단위가 32 us)"
                )
            if value > _TXOP_MAX_US:
                problems.append(f"TXOP limit[{ac}]={value} us > {_TXOP_MAX_US} us (16비트 초과)")
        for ac, value in self.edca.get("msdu_lifetime_us", {}).items():
            if value % _TU_US:
                problems.append(
                    f"msdu_lifetime_us[{ac}]={value} us 는 1 TU(={_TU_US} us)의 배수가 아님 "
                    "(dot11EDCATableMSDULifetime의 단위가 TU)"
                )
            if value > _MSDU_LIFETIME_MAX_US:
                problems.append(
                    f"msdu_lifetime_us[{ac}]={value} us > {_MSDU_LIFETIME_MAX_US} us "
                    "(dot11EDCATableMSDULifetime 최대 500 TU)"
                )
        return problems

    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        """로그·info용 요약. 빈 항목은 싣지 않는다."""
        out: dict = {}
        if self.pedca:
            out["pedca"] = dict(self.pedca)
        edca = {name: dict(table) for name, table in self.edca.items() if table}
        if edca:
            out["edca"] = edca
        if self.pedca_enabled is not None:
            out["pedca_enabled"] = self.pedca_enabled
        return out


# ----------------------------------------------------------------------
# 하이브리드 경계층 (행동 공간 확장 AS-2)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ActionBounds:
    """**AP가 고지한 허용 범위.** STA 스코프 행동이 이 안에 들어와야 한다.

    후속 연구의 세 번째 적용 방식이다. (a) 중앙(AP가 BSS 전체에 고지 —
    §9.4.2.360.3의 P-EDCA Operation Parameters element)과 (b) 개별 STA 지정
    (표준에 배포 수단이 없는 what-if) 사이에, **AP가 범위를 고지하고 STA가 그
    안에서 자율적으로 고르는** 형태가 있다. 표준에 전례가 둘 있다:

      - MU EDCA Parameter Set (§9.4.2.251): AP가 별도의 EDCA 파라미터 집합을
        고지하고 STA가 조건에 따라 그쪽으로 갈아탄다.
      - OBSS PD / spatial reuse (§26.10): AP가 SRP/PD 상한을 고지하고 STA가 그
        상한 안에서 자기 임계값을 정한다.

    즉 '값을 AP가 정한다'와 '값을 STA가 정한다' 사이에 '**범위**를 AP가 정한다'는
    층이 실제로 있다. 이 클래스는 그 층이다.

    ## 통일 관찰: 경계의 **폭**이 제어 전략의 축이다

    (a)(b)(c)를 서로 다른 세 설계로 볼 필요가 없다. 한 필드에 대해 AP가 고지하는
    허용 집합의 폭 하나로 전부 표현된다.

        미기재            좁히지 않음        = 자율 (b)
        중간 집합 {0,1,2}  재량 있음          = 하이브리드 (c)
        싱글턴 {v}         고를 것이 하나뿐    = 사실상 중앙 강제 (a)
        빈 집합 ∅          고를 것이 없음      = 동결 (강제와 **다르다**)

    그래서 AP의 DQN/LM 정책이 '값'이 아니라 '**경계**'를 액션으로 내면, 중앙·
    하이브리드·자율이 서로 다른 아키텍처가 아니라 **같은 컨트롤러의 파라미터**가
    된다. 후속 연구의 비교군이 하나의 연속체 위에 놓인다는 뜻이다.
    (경계를 액션으로 내는 통로는 `agent.env.PedcaEnv`의 ⑤ 형태와
    `set_sta_action_bounds` 다.)

    ## 단, 경계는 **상태 강제가 아니라 변경 필터**다

    싱글턴 {v}가 "사실상 중앙 강제"인 것은 조건부다. 이 클래스는 STA가 **낸 행동**을
    통과시키거나 막을 뿐, 아무 행동도 내지 않은 STA의 현재 값을 v로 끌어오지
    않는다. `check`가 보는 것이 `action.pedca`/`action.edca`에 **실린 필드뿐**인
    것이 그 정의다 (빈 dict = 그 항목은 그대로).

    따라서 싱글턴 고지로 중앙 강제가 성립하려면 실험 규약이 하나 필요하다:
    **협조적 STA 정책이 매 윈도우 그 필드를 포함해 액션을 낸다.** 이것은 코드가
    강제하는 성질이 아니라 실험 설계의 약속이고, 일부러 그렇게 두었다 — 여기서
    코드가 값을 밀어 넣으면 그것은 이미 경계층이 아니라 BSS 스코프 적용
    (`Simulator.apply_params(bss_id=...)`)이고, 그쪽 통로가 이미 있다. 두 통로를
    구분해 두어야 "AP가 강제했다"와 "STA가 고를 것이 없어 그 값을 냈다"가 실험
    로그에서 갈린다.

    ## 읽는 법: 좁히는 것만 적는다

    - 적지 않은 필드는 **좁히지 않는다.** 부분 고지가 자연스러운 형태이기 때문이다
      (AP가 CWds에만 재량을 주고 나머지는 언급하지 않는 식).
    - 어떤 필드를 **아예 못 바꾸게** 하려면 빈 컨테이너를 적는다:
      ``pedca={"aifsn": frozenset()}`` = "AIFSN에는 재량이 없다".
    - 값 컨테이너는 `in` 검사가 되면 무엇이든 된다 — `range(0, 3)`,
      `frozenset({0, 1, 2})`, `(0, 1, 2)` 전부 같은 뜻이다.

    ## `standard_encoding` — strict 검증과의 일원화

    True면 "§9.4.2.360.3 / §9.4.2.27로 인코딩 가능할 것"을 추가 조건으로 건다.
    그 판정은 **`ParamAction.validate`를 그대로 호출해서** 얻는다 — 범위를 여기에
    다시 적어 두면 표준 판정이 두 곳에 생기고, 언젠가 둘이 어긋난다.
    (`PedcaConfig.validate` -> `ParamAction._encoding_problems` -> 여기, 로 한 줄이다.)

    그래서 `STANDARD_BOUNDS`는 "표준 인코딩 가능한 값이면 무엇이든"이라는 뜻의
    프리셋이고, 그 이상으로 좁히고 싶으면 필드를 적어서 쓴다.
    """

    #: {P-EDCA 필드: 허용 값 컨테이너}
    pedca: dict = field(default_factory=dict)
    #: {EDCA 필드: {AC: 허용 값 컨테이너}}
    edca: dict = field(default_factory=dict)
    #: 멤버십 액션(`ParamAction.pedca_enabled`)을 STA 재량으로 허용하는가.
    #: 멤버십은 인코딩되는 값이 아니므로 `standard_encoding`이 판정하지 않는다 —
    #: 이 플래그가 유일한 관문이다.
    #:
    #: 이 클래스의 **기본값은 True**다: 경계를 적지 않은 `ActionBounds()`는
    #: "좁히지 않는다"가 일관된 뜻이기 때문이다. 반면 `STANDARD_BOUNDS`는
    #: False로 둔다 (그 프리셋의 주석 참조) — 두 기본값이 다른 것은 의도적이다.
    allow_pedca_enabled: bool = True
    #: 표준 인코딩 가능성도 요구하는가 (위 독스트링 참조).
    standard_encoding: bool = False

    def __post_init__(self) -> None:
        # ParamAction과 같은 이유로 사본을 뜬다 — frozen이어도 안의 dict는 살아 있다.
        object.__setattr__(
            self,
            "edca",
            {name: dict(table) for name, table in self.edca.items()},
        )
        object.__setattr__(self, "pedca", dict(self.pedca))
        # 고지 자체의 오타는 여기서 잡는다. 오타 난 키가 조용히 무시되면
        # "고지했는데 안 걸린다"가 되어, 경계가 있다고 믿는 실험이 무경계로 돈다.
        for key in self.pedca:
            if key not in PEDCA_ACTION_KEYS:
                raise ValueError(
                    f"ActionBounds.pedca 의 키 {key!r} 는 조정 대상이 아니다 "
                    f"(가능: {list(PEDCA_ACTION_KEYS)})"
                )
        for name, table in self.edca.items():
            if name not in EDCA_PARAM_KEYS:
                raise ValueError(
                    f"ActionBounds.edca 의 키 {name!r} 는 조정 대상이 아니다 "
                    f"(가능: {list(EDCA_PARAM_KEYS)})"
                )
            for ac in table:
                if ac not in AC_LIST:
                    raise ValueError(
                        f"ActionBounds.edca[{name!r}] 의 키 {ac!r} 는 AC가 아니다 "
                        f"(AC_LIST={AC_LIST})"
                    )

    # ------------------------------------------------------------------
    def check(
        self,
        action: ParamAction,
        base_pedca: PedcaConfig | None = None,
        base_edca: EdcaConfig | None = None,
    ) -> list[str]:
        """행동이 고지 범위 안인지 본다. 범위·표준 위반은 목록으로 반환한다.

        예외가 되는 것은 `ParamAction.validate`가 strict와 무관하게 던지는 둘뿐이고, 여기서도 그대로
        ValueError다: 키·타입 오류, 그리고 연구 확장 `dsr_min`의 성립 조건(결정 33 — 이 행동을
        `base_pedca`에 얹은 결과가 dsr_min ≤ CWds 등을 어기는 경우, `ParamAction._check_ds_slot_extension`).
        """
        # 구조 검사를 겸해서 항상 부른다. 결과를 위반으로 **세는지**만 갈린다.
        encoding_problems = action.validate(
            strict=False, base_pedca=base_pedca, base_edca=base_edca
        )

        problems: list[str] = list(encoding_problems) if self.standard_encoding else []
        if action.pedca_enabled is not None and not self.allow_pedca_enabled:
            problems.append(
                "pedca_enabled(P-EDCA 멤버십) 변경은 고지된 재량에 없다"
            )
        for key, value in action.pedca.items():
            allowed = self.pedca.get(key)
            if allowed is None:
                continue  # 고지에 없는 필드는 좁히지 않는다
            if value not in allowed:
                problems.append(
                    f"pedca[{key!r}]={value} 는 고지된 허용 범위 밖이다 "
                    f"(허용: {_bounds_text(allowed)})"
                )
        for name, table in self.edca.items():
            given = action.edca.get(name)
            if not given:
                continue
            for ac, value in given.items():
                allowed = table.get(ac)
                if allowed is None:
                    continue
                if value not in allowed:
                    problems.append(
                        f"edca[{name!r}][{ac!r}]={value} 는 고지된 허용 범위 밖이다 "
                        f"(허용: {_bounds_text(allowed)})"
                    )
        return problems

    def enforce(
        self,
        action: ParamAction,
        base_pedca: PedcaConfig | None = None,
        base_edca: EdcaConfig | None = None,
    ) -> None:
        """`check`의 결과가 비어 있지 않으면 ValueError."""
        problems = self.check(action, base_pedca=base_pedca, base_edca=base_edca)
        if problems:
            raise ValueError(
                "STA 행동이 고지된 허용 범위를 벗어남:\n  - " + "\n  - ".join(problems)
            )

    # ------------------------------------------------------------------
    def is_within_standard(self) -> list[str]:
        """이 **고지 자체**가 표준의 부분집합인가. 문제 목록을 반환한다 (빈 = 통과).

        `check`가 "STA가 낸 행동이 고지 안인가"라면 이쪽은 "**고지가 합법인가**"다.
        AP 정책이 경계를 액션으로 내기 시작하면(위 '통일 관찰' 절) 그 액션에도
        행동과 같은 표준 검증이 필요해진다 — AP가 표준 밖 재량을 고지하는 것은
        AP가 표준 밖 값을 쓰는 것과 같은 층의 이탈이기 때문이다.

        판정은 둘이다.

        1. **명시된 각 컨테이너의 값이 전부 표준 인코딩 가능할 것.** 판정은
           `ParamAction.validate` 를 그대로 호출해서 얻는다 — 범위 숫자를 여기
           다시 적으면 표준 판정이 또 한 곳 생기고 언젠가 어긋난다
           (`STANDARD_BOUNDS` 와 같은 일원화 원칙).
        2. **`allow_pedca_enabled` 가 False 일 것.** 멤버십은 §9.4.2.360.3으로
           인코딩되는 값이 아니라 '누가 이 기능을 쓰는가' = 부하 구성이고, 표준에는
           STA가 자기 멤버십을 자율 결정해 알리는 수단이 없다 (`STANDARD_BOUNDS`
           주석과 같은 근거).

        **적지 않은 필드는 판정하지 않는다.** 미기재 = 자율이므로 그 필드에는
        표준 밖 값도 들어올 수 있지만, 그것을 막는 것은 이 함수가 아니라 행동마다
        도는 `ParamAction.validate(strict=True)` 다 (`PedcaEnv`의
        `enforce_standard_actions`). 두 관문이 겹치지 않고 나뉘어 있다:
        여기는 **고지가 준 재량**, 그쪽은 **실제로 온 값**.

        §9.4.2.27의 CWmin ≤ CWmax 도 여기서 보지 않는다. 그것은 고른 **쌍**의
        성질이지 두 허용 집합의 성질이 아니다 — 어느 집합에서 무엇을 뽑느냐로
        갈리므로 행동 단위(`check`/`validate`)에서만 판정할 수 있다.
        """
        problems: list[str] = []
        if self.allow_pedca_enabled:
            problems.append(
                "allow_pedca_enabled=True — P-EDCA 멤버십은 인코딩되는 값이 아니라 "
                "부하 구성이고, 표준에는 STA가 자기 멤버십을 자율 결정해 알리는 수단이 "
                "없다 (STANDARD_BOUNDS와 같은 근거)"
            )
        for key, allowed in self.pedca.items():
            problems.extend(
                _enumerated_bound_problems(
                    allowed,
                    lambda value, key=key: ParamAction(pedca={key: value}),
                    f"pedca[{key!r}]",
                )
            )
        for name, table in self.edca.items():
            for ac, allowed in table.items():
                label = f"edca[{name!r}][{ac!r}]"
                if name in _STRUCTURAL_EDCA_BOUNDS:
                    unit, max_us, min_us = _STRUCTURAL_EDCA_BOUNDS[name]
                    problems.extend(
                        _structural_bound_problems(
                            allowed, unit, max_us, label, min_us
                        )
                    )
                else:
                    problems.extend(
                        _enumerated_bound_problems(
                            allowed,
                            lambda value, name=name, ac=ac: ParamAction(
                                edca={name: {ac: value}}
                            ),
                            label,
                        )
                    )
        return problems

    def to_dict(self) -> dict:
        """로그·info용 요약.

        허용 범위는 오류 메시지와 **같은 요약 표기**(`_bounds_text`)로 싣는다.
        `sorted()`로 펼치면 `range(0, 2_097_153, 32)` 하나가 65,537원소 리스트가
        되어, 로그용 요약이 로그를 덮는다.
        """
        return {
            "pedca": {k: _bounds_text(v) for k, v in self.pedca.items()},
            "edca": {
                name: {ac: _bounds_text(v) for ac, v in table.items()}
                for name, table in self.edca.items()
            },
            "allow_pedca_enabled": self.allow_pedca_enabled,
            "standard_encoding": self.standard_encoding,
        }


#: 열거로 판정하면 **안 되는** EDCA 필드 -> (단위, 상한, **하한**).
#: 이 둘은 표준 유효값이 각각 65,536개·501개라, 고지가 `range(0, 2_097_121, 32)`
#: 같은 정상적인 형태여도 열거하면 요약 하나 만드는 데 6만 번을 돈다.
#: 대신 range의 (시작값, step, 마지막 값) 세 수만 보면 전 원소의 판정이 끝난다.
#: 숫자는 위 모듈 상수를 그대로 쓴다 — 여기 복제하지 않는다.
#:
#: **하한이 필드마다 다르다.** txop_limit은 0이 유효하지만 msdu_lifetime_us의
#: 0은 `ParamAction._check_structure`가 거부한다 (0은 미적용이 아니라 '전부 즉시
#: 폐기'다 — `EdcaConfig.msdu_lifetime_us` 주석 참조). 그래서 lifetime의 최소
#: 유효값은 1 TU다. 이걸 보지 않으면 구조 판정이 열거 판정과 갈라져서, AP가
#: **아무 STA도 고를 수 없는 값**을 품은 집합을 '표준의 부분집합'으로 고지하게 된다.
_STRUCTURAL_EDCA_BOUNDS: dict[str, tuple[int, int, int]] = {
    "txop_limit": (_TXOP_UNIT_US, _TXOP_MAX_US, 0),
    "msdu_lifetime_us": (_TU_US, _MSDU_LIFETIME_MAX_US, _TU_US),
}


def _enumerated_bound_problems(allowed, probe, label: str) -> list[str]:
    """허용 컨테이너의 값을 하나씩 표준 판정한다. **첫 위반에서 멈춘다.**

    `probe(value)`는 그 값 하나만 담은 `ParamAction`을 만든다. 판정을 그쪽에
    위임하므로 표준 범위 숫자가 여기에 복제되지 않는다.

    ## 왜 넓은 컨테이너에도 안전한가

    조기 종료가 반복 횟수를 **표준 유효값 개수 + 1** 로 묶는다. 유효값을 전부
    지나고 나면 그 다음에 나오는 값은 반드시 위반이기 때문이다. 이 경로를 타는
    필드(aifsn/cwmin/cwmax/cwds/psrc/qsrc, 연구 확장 dsr_min — 표준 유효값은 0 하나)의
    유효값 집합은 전부 16개 이하라,
    `range(0, 2**31)` 같은 고지가 와도 여기서 곧바로 멈춘다.
    (유효값이 수만 개인 필드는 `_STRUCTURAL_EDCA_BOUNDS`로 빠진다.)
    """
    try:
        values = iter(allowed)
    except TypeError:
        return [f"{label}: 허용 값 컨테이너를 순회할 수 없어 판정 불가 — {allowed!r}"]
    for value in values:
        try:
            found = probe(value).validate(strict=False)
        except ValueError as exc:  # 키·타입 오류 (음수, bool, 비-int 등)
            return [f"{label}: {exc}"]
        if found:
            return [f"{label}: {found[0]}"]
    return []


def _structural_bound_problems(
    allowed, unit: int, max_us: int, label: str, min_us: int = 0
) -> list[str]:
    """단위 배수·하한·상한만으로 판정한다 (열거 금지 필드용).

    range면 (시작값, step, 마지막 값)으로 끝난다: 시작값이 단위에 정렬되어 있고
    step이 단위의 배수면 **모든 원소**가 정렬되어 있다. 그 외 컨테이너는 이미
    메모리에 펼쳐져 있으므로(호출자가 그만큼을 직접 만든 것이다) 열거해도
    새로 생기는 비용이 없다.

    `min_us`는 필드별 최소 유효값이다 (`_STRUCTURAL_EDCA_BOUNDS` 주석 참조).
    이 판정이 열거 판정과 같은 답을 내야 한다는 것이 두 전략을 나눈 전제다.
    """
    if isinstance(allowed, range):
        if not allowed:
            return []  # 빈 컨테이너 = 재량 없음. 공허하게 참이다.
        problems: list[str] = []
        first, last = allowed[0], allowed[-1]
        lo, hi = min(first, last), max(first, last)
        if lo < 0:
            problems.append(f"{label}: 최솟값 {lo} 가 음수다")
        if first % unit:
            problems.append(f"{label}: 시작값 {first} 가 {unit} us 의 배수가 아니다")
        elif len(allowed) > 1 and allowed.step % unit:
            problems.append(
                f"{label}: step={allowed.step} 이 {unit} us 의 배수가 아니라 "
                "두 번째 값부터 단위 정렬이 깨진다"
            )
        elif 0 <= lo < min_us:
            # 단위 정렬이 맞는데도 너무 작은 값 — lifetime의 0이 그 경우다.
            # 정렬 위반이 있으면 그쪽이 더 정확한 진단이라 여기까지 오지 않는다.
            problems.append(f"{label}: 최솟값 {lo} 가 최소 유효값 {min_us} us 미만이다")
        if hi > max_us:
            problems.append(f"{label}: 최댓값 {hi} 가 상한 {max_us} us 를 넘는다")
        return problems

    try:
        values = list(allowed)
    except TypeError:
        return [f"{label}: 허용 값 컨테이너를 순회할 수 없어 판정 불가 — {allowed!r}"]
    for value in values:
        if not _is_int(value):
            return [f"{label}: {value!r} 는 int 가 아니다"]
        if value < 0:
            return [f"{label}: {value} 가 음수다"]
        if value % unit:
            return [f"{label}: {value} 가 {unit} us 의 배수가 아니다"]
        if value < min_us:
            return [f"{label}: {value} 가 최소 유효값 {min_us} us 미만이다"]
        if value > max_us:
            return [f"{label}: {value} 가 상한 {max_us} us 를 넘는다"]
    return []


def _bounds_text(allowed) -> str:
    """오류 메시지에 실을 허용 범위 표기. 넓은 range를 통째로 펼치지 않는다."""
    if isinstance(allowed, range):
        return f"range({allowed.start}, {allowed.stop}, {allowed.step})"
    values = sorted(allowed)
    if len(values) > 12:
        return f"{values[:12]} ... ({len(values)}개)"
    return str(values)


#: "표준 인코딩 가능한 값이면 무엇이든" — §9.4.2.360.3 / §9.4.2.27의 유효 범위
#: 그 자체다. 판정은 `ParamAction.validate(strict=...)`가 하므로 범위 숫자가
#: 여기 복제되어 있지 않다 (`ActionBounds` 독스트링 참조).
#:
#: **멤버십은 이 프리셋의 재량에 없다** (`allow_pedca_enabled=False`).
#: `pedca_enabled`는 인코딩되는 값이 아니라 '누가 이 기능을 쓰는가' = 부하 구성이고,
#: 표준에는 STA가 자기 멤버십을 자율 결정해 알리는 수단이 없다. 그래서 "표준
#: 인코딩 가능한 것은 전부"라는 이 프리셋의 의미에 멤버십 재량은 포함되지 않는다.
#: 멤버십까지 STA 재량으로 주려면 그 뜻을 명시해서 따로 만들 것:
#: ``ActionBounds(standard_encoding=True, allow_pedca_enabled=True)``.
STANDARD_BOUNDS = ActionBounds(standard_encoding=True, allow_pedca_enabled=False)


@dataclass
class Observation:
    """관측 윈도우 하나에 대한 채널 상태.

    핵심 3개(mean_latency/tail_latency/collision_rate)는 AGILE-Q 식 (12) 그대로다.
    나머지는 LLM/SLM이 상황을 이해하는 데 쓰는 부가 정보로, DQN은 무시해도 된다.
    """

    # --- AGILE-Q 상태 벡터 s_t ---
    mean_latency_us: float  # L̄_t
    tail_latency_us: float  # q_t^(τ)
    collision_rate: float  # c_t

    # --- 부가 관측 ---
    window_index: int
    time_us: int
    tail_percentile: float
    vo_success: int
    vo_drop_rate: float
    pedca_mean_latency_us: float
    legacy_mean_latency_us: float
    fairness: float
    ds_transmitted: int
    airtime_utilization: float
    queue_depth_vo: float
    current_action: Action
    num_sta: int
    num_pedca: int

    # --- 부가 관측 (추가분) ---
    # 기존 필드의 의미·순서를 바꾸지 않기 위해 뒤에 기본값과 함께 붙인다.
    # 특히 `vo_drop_rate`는 **재시도 한도 폐기** 기준 그대로다 (의미 불변).
    #: 이 윈도우에서 MSDU lifetime 만료로 폐기된 AC_VO 프레임 수 (§10.23.2.12.1 ¶2).
    #: lifetime 미설정(기본)이면 항상 0이다.
    vo_lifetime_drops: int = 0
    #: lifetime 폐기 / (성공 + 재시도폐기 + lifetime폐기) = 큐를 떠난 MSDU 중
    #: lifetime 만료로 나간 비율.
    #: **`vo_drop_rate`와 분모가 다르다.** 그쪽은 (성공 + 재시도폐기)로 남겨 두었다 —
    #: 이미 발표된 결과와 비교되는 지표라 분모를 바꾸면 값의 의미가 끊긴다.
    #: lifetime 미설정(기본)이면 두 분모가 같아지므로 차이는 lifetime을 켰을 때만 생긴다.
    vo_lifetime_drop_rate: float = 0.0
    #: 이 윈도우에 **트래픽 활성 구간이 걸린** non-AP STA 수 (`BssConfig.activity_windows`,
    #: 한 틱이라도 겹치면 활성). 구간이 없는 STA는 늘 활성이라, 구간이 없는 설정에서는
    #: `num_sta`와 같다. S2(STA 수 8 → 16 → 8)에서 바뀌는 STA 수가 관측에 드러나는 자리다
    #: (`num_sta`는 망에 있는 STA 수라 S2 내내 16이다). None(직접 만든 관측·이 필드가 없던
    #: 로그)이면 `num_sta`로 채운다. AGILE-Q 상태 벡터(`to_vector`)에는 들어가지 않는다.
    num_active_sta: int | None = None
    #: 이 윈도우에 트래픽 활성 구간이 걸린 **P-EDCA 멤버**(`pedca_enabled`) non-AP STA 수. 활성 규칙은
    #: `num_active_sta`와 같고(한 틱이라도 겹치면 활성, 구간이 없는 STA는 늘 활성), 멤버십은 `num_pedca`와
    #: 같이 **관측 시점(창 끝)**의 값이다(ParamAction의 멤버십 액션 반영). 결정 22의 S3a(활성 VO 4 → 12 → 4)에서
    #: 바뀌는 P-EDCA 참여자 수가 관측에 드러나는 자리다 — `num_pedca`는 멤버 수라 S3a 내내 12다
    #: (DESIGN-agent-policy §6.8 보강 6). None(직접 만든 관측·이 필드가 없던 로그)이면 `num_pedca`로 채운다.
    #: AGILE-Q 상태 벡터(`to_vector`)에는 들어가지 않는다. env 선택지 `active_pedca_capable`(결정 83 ②)이면 멤버 대신 **P-EDCA 지원**
    #: (시나리오가 만든 원래 P-EDCA STA) 기준으로 센다 — P-EDCA 끔(⑦)이 없는 창에서는 같은 값이다(`agent.env` 독스트링).
    num_active_pedca: int | None = None

    # --- 관측 v3 (결정 34·35·54, 기본 끔 — `PedcaEnv(obs_v3=True)`일 때만 채운다) ---
    # 셋 다 None = "env가 계산하지 않았다". `to_dict()`는 None인 이 키들을 **싣지 않는다** — 기본 실행의
    # 결정 로그·골든 다이제스트 모양이 그대로이게(DESIGN-agent-policy §7.13).
    #: **최악 VO STA p95**(결정 54) — 이 관측 창에 활성 구간이 걸린 non-AP VO STA(`num_active_sta`와 같은
    #: 게이트 규칙)마다 VO 지연의 95백분위(선형 보간, `metrics.percentile`)를 구해 가장 나쁜 값. 하네스 KPI
    #: `worst_vo_p95_us`와 같은 규칙이라 모집단의 STA 하나라도 표본이 0개면 NaN("측정 없음"을 숨기지 않는다).
    #: 결정 67 대체를 켜면(`PedcaEnv(worst_p95_queue_age=True)`) 표본 0 STA를 창 끝 큐의 가장 오래된 VO 프레임 대기
    #: 시간으로 채운 최댓값이다(`agent.env.worst_vo_p95_window`). 보상 v2(결정 36, `RewardWeightsV2`)의 꼬리 항이기도 하다.
    worst_vo_p95_us: float | None = None
    #: 결정 35의 **DS-CTS 이벤트 수** — 시작·끝이 같은 DS-CTS 묶음 = 1. 이 관측 창 `[start, end)` 안에
    #: **수신이 끝난**(이벤트 끝 시각 ∈ [start, end)) 이벤트를 센다(`agent.ds_cts` 독스트링 "창 귀속").
    #: 해석용 기록이다 — 정책 입력은 아래 수신 이벤트 수.
    ds_cts_events: int | None = None
    #: 결정 35의 **DS-CTS 수신 이벤트 수**(관측 v3의 좌표) — 위 이벤트 중 다른 파형의 프레임(AP 송신 포함)이
    #: 하나도 겹치지 않고 AP가 송신자가 아닌 것. `ds_transmitted`(송신 수 합)는 해석용 기록으로 남는다.
    ds_cts_received_events: int | None = None
    # --- 최악 VO STA p95의 진단 (최악 STA p95를 계산할 때만 채운다 — 결측이 정책에 유리하게 숨지 않게) ---
    #: 최악 STA p95의 모집단 = 이 창에 게이트 활성인 non-AP VO STA id(정렬).
    vo_population: list | None = None
    #: 모집단 STA마다 이 창의 VO 성공 표본 수 {sta_id: n} — 0도 싣는다.
    vo_samples_by_sta: dict | None = None
    #: 모집단 STA마다 창 끝에 AC_VO 큐에 남은 MSDU 수 {sta_id: n} (미완료).
    vo_queued_by_sta: dict | None = None
    #: 모집단 밖 STA(게이트가 꺼진 STA의 남은 큐 등)가 이 창에 낸 VO 성공 표본 수 — 평균·합친 p95에는 들고 최악
    #: STA p95에는 들지 않는다.
    vo_residual_samples: int | None = None
    #: 표본 0개인 모집단 STA id — 비어 있지 않으면 `worst_vo_p95_us`는 NaN이다(결측 표시, 0으로 채우지 않는다).
    #: 결정 67 대체(`PedcaEnv(worst_p95_queue_age=True)`)를 켜면 이 목록은 그대로 싣고 값은 아래 대체로 채운다.
    worst_vo_p95_missing: list | None = None
    # --- 결정 67 대체의 진단 (`PedcaEnv(worst_p95_queue_age=True)`일 때만 채운다 — 끄면 None이라 dict에 키가 없다) ---
    #: 모집단 STA마다 창 끝 AC_VO 큐에서 가장 오래된 프레임의 대기 시간 {sta_id: us} — 큐가 비면 None. 표본이 있는 STA도
    #: 싣는다(진단 — 최악값에는 표본 0 STA의 것만 쓴다).
    vo_queue_age_by_sta: dict | None = None
    #: 표본 0이고 큐가 비지 않아 **대기 시간으로 대체한** STA {sta_id: 대체 값 us}.
    worst_vo_p95_imputed: dict | None = None
    #: 표본 0이고 큐도 비어 **같은 창 다른 STA 값의 최댓값**을 쓴 STA {sta_id: 값 us} — 비어 있지 않으면 대체가 쓰였다.
    #: 다른 STA 값이 하나도 없으면 값은 NaN(그 창의 `worst_vo_p95_us`도 NaN).
    worst_vo_p95_fallback: dict | None = None

    # --- 보상 v3의 BE 굶주림 지시자 (결정 75·77 — 보상이 `RewardWeightsV3`일 때만 채운다, 끄면 None이라 dict에 키가 없다) ---
    #: 이 관측 창에 **BE 트래픽이 활성인 non-AP STA** 수 — 트래픽 설정상 BE 상향 트래픽을 가진 STA(`agent.env.carries_be`) 중
    #: 게이트(활성 구간)가 창에 한 틱이라도 걸린 STA(`num_active_sta`와 같은 규칙, 결정 64 ①). AP는 세지 않는다.
    num_active_be_sta: int | None = None
    #: 활성 BE STA들의 이 창 **BE 성공 전송 합계** — BE 성공 = 그 STA가 보낸 BE MSDU가 ACK/BA로 확인되어 성공 처리된 것
    #: (`Edcaf.pop_success`, 처리 시각이 창 `[start, end)` 안 — VO 지연 표본과 같은 귀속). AP의 하향 BE는 들지 않는다.
    num_be_success: int | None = None
    #: 그중 이 창에 BE 성공 전송이 0인 STA 수(진단 — 결정 75의 처음 정의였던 비율의 분자).
    num_be_zero_success_sta: int | None = None
    #: **b = 창 전체 BE 굶주림 지시자**(결정 77) — 활성 BE STA가 있고 `num_be_success`가 0이면 1, 아니면 0(활성 BE STA가 없을 때 포함).
    be_starvation_indicator: int | None = None

    #: `to_dict()`가 None일 때 빼는 관측 v3 키 (위 주석).
    V3_KEYS: ClassVar[tuple[str, ...]] = (
        "worst_vo_p95_us", "ds_cts_events", "ds_cts_received_events", "vo_population", "vo_samples_by_sta",
        "vo_queued_by_sta", "vo_residual_samples", "worst_vo_p95_missing",
        "vo_queue_age_by_sta", "worst_vo_p95_imputed", "worst_vo_p95_fallback",
    )
    #: `to_dict()`가 None일 때 빼는 보상 v3 키 (결정 75 — 위 주석).
    BE_KEYS: ClassVar[tuple[str, ...]] = (
        "num_active_be_sta", "num_be_success", "num_be_zero_success_sta", "be_starvation_indicator",
    )

    def __post_init__(self) -> None:
        if self.num_active_sta is None:
            self.num_active_sta = self.num_sta
        if self.num_active_pedca is None:
            self.num_active_pedca = self.num_pedca

    def to_vector(self) -> list[float]:
        """DQN 입력용 상태 벡터 (AGILE-Q 식 12).

        지연은 VO 평균 도착 간격 16 ms로 정규화해서 collision_rate(0~1)와
        스케일을 맞춘다. 정규화가 없으면 지연항(수천 µs)이 보상을 지배한다.
        """
        scale = 16_000.0
        return [
            self.mean_latency_us / scale,
            self.tail_latency_us / scale,
            self.collision_rate,
        ]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["current_action"] = self.current_action.value
        # 관측 v3·보상 v3 키는 계산했을 때만 싣는다 — 기본 실행의 dict는 이 필드가 생기기 전과 같다.
        for key in self.V3_KEYS + self.BE_KEYS:
            if d[key] is None:
                del d[key]
        return d


@dataclass(frozen=True)
class StaObservation:
    """**STA 하나**의 직전 윈도우 관측 (행동 공간 확장 AS-2).

    `Observation`이 BSS/전역 집계라면 이쪽은 그 집계를 만든 개별 항이다. STA별
    행동을 고르려면 STA별 상태가 필요하다는, 그것뿐인 이유로 존재한다.
    **`Observation`은 전혀 바뀌지 않는다** — 기존 정책·재현 경로가 보는 것은 그대로다.

    지표의 정의는 `Observation`과 맞춰 두었다. 성공/폐기/DS는 **직전 윈도우 델타**,
    큐 깊이·QSRC·PSRC·contending은 **관측 시점의 순간값**이다. 꼬리 지연만 다르다 —
    STA 하나의 윈도우 표본은 대개 한 자릿수라 백분위수가 의미를 갖지 못하므로
    최댓값을 싣는다.
    """

    # --- 정체 ---
    sta_id: int
    bss_id: int
    is_ap: bool
    pedca_enabled: bool
    vo_enabled: bool

    # --- 시각 ---
    window_index: int
    time_us: int

    # --- 직전 윈도우 델타 ---
    vo_success: int
    vo_mean_latency_us: float
    vo_max_latency_us: float
    #: 재시도 한도 폐기 (§10.23.2.12.1 ¶2의 retry limit).
    vo_drops: int
    #: MSDU lifetime 만료 폐기. lifetime 미설정(기본)이면 항상 0이다.
    vo_lifetime_drops: int
    #: 이 윈도우에 이 STA가 보낸 DS-CTS 수 (§37.2.2 ¶2).
    ds_transmitted: int

    # --- 관측 시점 순간값 ---
    queue_depth_vo: int
    qsrc: int  # QSRC[AC_VO] (§10.23.2.2 ¶3)
    psrc: int  # P-EDCA STA retry counter (§37.2.2 ¶1)
    contending: bool  # short contention 진행 중인가

    # --- 지금 이 STA에 적용되어 있는 파라미터 ---
    #: `PEDCA_PARAM_KEYS` + `enabled` (연구 확장 `dsr_min`은 0이 아닐 때만 — 결정 33).
    pedca_params: dict = field(default_factory=dict)
    #: `EDCA_PARAM_KEYS`의 AC_VO 행. 관측이 VO 중심이라 VO만 싣는다.
    edca_vo_params: dict = field(default_factory=dict)
    #: 이 STA가 **자기 사본**을 들고 있는가 (BSS 설정과 분리되었는가).
    #: 우선순위 규칙("STA 사본이 있으면 STA가 이긴다")이 지금 이 STA에 걸려 있는지를
    #: 보는 창이다 — `Simulator.apply_params` 독스트링 참조.
    own_pedca_params: bool = False
    own_edca_params: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RewardWeights:
    """식 (15)의 w1, w2, w3. 모두 양수여야 한다."""

    w_mean: float = 1.0
    w_tail: float = 1.0
    w_collision: float = 1.0
    latency_scale: float = 16_000.0  # 정규화 기준 (VO 평균 도착 간격)

    def __post_init__(self) -> None:
        for name in ("w_mean", "w_tail", "w_collision"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name}는 양수여야 한다 (AGILE 식 15: w_i > 0)")

    def compute(self, obs: Observation) -> float:
        """r_t = -(w1·L̄_t + w2·q_t^(τ) + w3·c_t)"""
        import math

        mean = obs.mean_latency_us / self.latency_scale
        tail = obs.tail_latency_us / self.latency_scale
        if not math.isfinite(mean):
            mean = 1.0
        if not math.isfinite(tail):
            tail = 1.0
        return -(
            self.w_mean * mean
            + self.w_tail * tail
            + self.w_collision * obs.collision_rate
        )


@dataclass
class RewardWeightsV2:
    """**보상 v2** (결정 36) — 식 (15)의 꼬리 항만 평가 지표에 맞춘다.

        r = −( w1 · L̄ / 16 ms + w2 · q⁹⁵(최악 VO STA) / 16 ms + w3 · c )

    평균 지연 L̄·충돌률 c 항과 가중치(전부 1)·정규화(16 ms = VO 평균 도착 간격)는 AGILE-Q 식 15 그대로
    (`RewardWeights`와 같은 기본값). 꼬리 항만 창의 합친 p95(`tail_latency_us`) 대신 **최악 VO STA p95**
    (`Observation.worst_vo_p95_us`, 결정 54와 같은 양)다. 측정 없음(NaN)은 `RewardWeights`와 같이 정규화 1.0
    (= 16 ms)으로 본다. 결정 67 대체(`PedcaEnv(worst_p95_queue_age=True)`)를 켜면 표본 0 STA가 큐 대기 시간으로 채워진
    값을 그대로 받는다 — 이 클래스는 바뀌지 않고 env가 주는 `worst_vo_p95_us`가 달라진다. 그때 NaN은 빈 모집단과
    "전원 표본 0·큐 빔" 창뿐이다.

    `RewardWeights`의 하위 클래스가 아닌 이유: 두 클래스의 필드가 같아 `asdict`가 같으므로, 학습 설정에
    가중치 dict만 적으면 v1과 v2를 가를 수 없다 — 버전은 `version`(클래스 속성)과 학습 설정의 `reward` 키로
    따로 남긴다. env는 `needs_worst_vo_p95`를 보고 관측 v3이 꺼져 있어도 최악 STA p95를 계산한다.
    """

    w_mean: float = 1.0
    w_tail: float = 1.0
    w_collision: float = 1.0
    latency_scale: float = 16_000.0  # 정규화 기준 (VO 평균 도착 간격) — RewardWeights와 같다

    version: ClassVar[str] = "v2"
    needs_worst_vo_p95: ClassVar[bool] = True

    def __post_init__(self) -> None:
        for name in ("w_mean", "w_tail", "w_collision"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name}는 양수여야 한다 (AGILE 식 15: w_i > 0)")

    def compute(self, obs: Observation) -> float:
        """r_t = −(w1·L̄_t + w2·q⁹⁵_t(최악 VO STA) + w3·c_t). 관측에 최악 STA p95가 없으면 ValueError."""
        import math

        worst = obs.worst_vo_p95_us
        if worst is None:
            raise ValueError(
                "보상 v2(결정 36)는 관측의 worst_vo_p95_us가 필요하다 — env가 계산하지 않았다 "
                "(PedcaEnv(reward_weights=RewardWeightsV2())는 자동으로 계산한다)"
            )
        mean = obs.mean_latency_us / self.latency_scale
        tail = worst / self.latency_scale
        if not math.isfinite(mean):
            mean = 1.0
        if not math.isfinite(tail):
            tail = 1.0
        return -(
            self.w_mean * mean
            + self.w_tail * tail
            + self.w_collision * obs.collision_rate
        )


@dataclass
class RewardWeightsV3:
    """**보상 v3** (결정 75·77) — 보상 v2에 **창 전체 BE 굶주림 지시자** b를 더한다.

        r = −( w1 · L̄ / 16 ms + w2 · q⁹⁵(최악 VO STA) / 16 ms + w3 · c + w4 · b )

    b = **창 전체 BE 굶주림 지시자**(결정 77) — 같은 관측 창(1 s 미끄럼 창)에 활성 BE STA가 있고 그 STA들의 BE 성공 전송을 모두
    합쳐 0건이면 1, 아니면 0(활성 BE STA가 없으면 0) — `Observation.be_starvation_indicator`(정의는 env `be_starvation_window`).
    충돌률 c와 같은 0–1 범위이고 가중치는 식 15의 다른 항처럼 1이다(새 상수 없음). 앞 세 항은 `RewardWeightsV2`와 같은 식·같은
    결측 규칙(NaN → 1.0)이다. 결정 75의 처음 정의(활성 BE STA 중 성공 0인 STA의 비율)를 결정 77이 대체했다 — 비율은 BE 3에서도
    ≈ 0.9라 BE 5(1.0)와 창당 ≈ 0.1만 갈렸다. 부분적인 BE 손해는 b에 들지 않는다(결정 47: 보고만).

    왜(결정 75): 16000 B VO12 + BE12 펼쳐 넣기에서 BE AIFSN 5는 지연 이득 없이 BE를 굶기는데(BE3의 0.00–0.07배), 보상 v2는
    BE3와 BE5를 구별하지 못한다. env는 `needs_be_starvation`을 보고 b를 계산하고, `needs_worst_vo_p95`를 보고 관측 v3이
    꺼져 있어도 최악 STA p95를 계산한다. 필드가 v2보다 하나 많아(`w_be`) 학습 설정의 `reward_weights`로도 갈린다.
    """

    w_mean: float = 1.0
    w_tail: float = 1.0
    w_collision: float = 1.0
    w_be: float = 1.0
    latency_scale: float = 16_000.0  # 정규화 기준 (VO 평균 도착 간격) — RewardWeights와 같다

    version: ClassVar[str] = "v3"
    needs_worst_vo_p95: ClassVar[bool] = True
    needs_be_starvation: ClassVar[bool] = True

    def __post_init__(self) -> None:
        for name in ("w_mean", "w_tail", "w_collision", "w_be"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name}는 양수여야 한다 (AGILE 식 15: w_i > 0)")

    def compute(self, obs: Observation) -> float:
        """r_t = −(w1·L̄_t + w2·q⁹⁵_t(최악 VO STA) + w3·c_t + w4·b_t). 관측에 최악 STA p95나 b가 없으면 ValueError."""
        import math

        worst = obs.worst_vo_p95_us
        be = obs.be_starvation_indicator
        if worst is None or be is None:
            raise ValueError(
                "보상 v3(결정 75·77)는 관측의 worst_vo_p95_us와 be_starvation_indicator가 필요하다 — env가 계산하지 않았다 "
                "(PedcaEnv(reward_weights=RewardWeightsV3())는 자동으로 계산한다)"
            )
        mean = obs.mean_latency_us / self.latency_scale
        tail = worst / self.latency_scale
        if not math.isfinite(mean):
            mean = 1.0
        if not math.isfinite(tail):
            tail = 1.0
        return -(
            self.w_mean * mean
            + self.w_tail * tail
            + self.w_collision * obs.collision_rate
            + self.w_be * be
        )


#: 보상 버전 이름 → 클래스. "v1" = 식 (15) 그대로(`RewardWeights`, 기본), "v2" = 결정 36, "v3" = 결정 75·77(v2 + 창 전체 BE 굶주림 지시자).
REWARD_VERSIONS: dict[str, type] = {"v1": RewardWeights, "v2": RewardWeightsV2, "v3": RewardWeightsV3}


def reward_weights(version: str = "v1"):
    """보상 버전 이름 → 기본 가중치 인스턴스. 모르는 이름은 ValueError."""
    if version not in REWARD_VERSIONS:
        raise ValueError(f"보상 버전 {version!r} 는 {list(REWARD_VERSIONS)} 중 하나여야 한다")
    return REWARD_VERSIONS[version]()


def reward_version(weights) -> str:
    """보상 객체의 버전 이름 — `RewardWeightsV2`면 "v2", `RewardWeightsV3`면 "v3", 그 밖(`RewardWeights`·사용자 객체)은 "v1"."""
    return getattr(type(weights), "version", "v1")


@dataclass
class StepResult:
    """env.step() 반환값. gym의 (obs, reward, terminated, info)와 같은 형태."""

    observation: Observation
    reward: float
    terminated: bool
    info: dict = field(default_factory=dict)

    def __iter__(self):
        """gym 스타일 언패킹 지원: obs, reward, done, info = env.step(a)"""
        return iter((self.observation, self.reward, self.terminated, self.info))
