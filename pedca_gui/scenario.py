"""시나리오 명세 (JSON) <-> `SimConfig`.

브라우저가 보내는 것은 **평범한 dict**다. 그 dict를 자식 프로세스로 그대로 넘겨
거기서 `SimConfig`를 만든다 — spawn 방식에서는 자식이 부모의 객체를 물려받지
않으므로, 설정 객체가 아니라 명세를 넘기는 편이 안전하고 재현 기록으로도 쓸 수 있다
(명세를 저장하면 그 실행을 그대로 되살릴 수 있다).

**BSS별 독립 설정이 이 시뮬레이터의 주 용도다**(docs/PROMPT-gui.md B절).
그래서 `bss`는 항상 리스트고, "BSS 0만 P-EDCA, 나머지는 legacy"가 명세에서
자연스럽게 표현된다. 각 BSS는 **자기 dataclass를 갖는다** — 공유하면 한 BSS의
AIFSN 변경이 전부에 반영된다 (`cli.py`가 같은 이유로 같은 일을 한다).

## 명세의 모양

    {
      "sim_time": 500000, "seed": 1, "phy_model": "simple",
      "rts_cts": true,             # **미배선** (GUIDE §4) — 어디서도 읽지 않는다
      "num_hidden": 0,             # ideal 전용. simple/precise에서는 떨군다
      "strict_standard": false,    # true면 표준 밖 P-EDCA 조합을 **막는다**
      "phy":      { ...PhyConfig 필드...,  "legacy_self_eifs": false, ... },
      "timing":   { ...TimingConfig 필드... },
      "topology": { "layout": "grid", "ap_spacing_m": 30.0, ... },
      "trace":    { "frames": true, "receptions": true, "max_frames": 200000 },
      "bss": [{
        "num_sta": 8, "num_vo": 4, "num_pedca": 2, "measured": true,
        "agile_mode": "off", "icr_mode": 0,
        "pedca_enabled": true, "paper_model": false,
        "qsrc_threshold": 2, "psrc_threshold": 1, "cwds": 0, ...,
        "edca":    { ...EdcaConfig 필드... },
        "ap_edca": null | { ...EdcaConfig 필드... },
        "traffic": { ...TrafficConfig 필드... },
        "flows": [], "vo_flows": [], "downlink_vo_flows": [],
        "placement": "uniform_disk", "cell_radius_m": 5.0
      }]
    }

BSS의 **평평한 키는 P-EDCA 것이다** (`cwmin`/`cwmax`/`cwds`/`*_threshold`/게이트 셋).
EDCA는 이름이 겹치므로(`aifsn`/`cwmin`/`cwmax`) `edca` 하위 객체로 내린다.

**빠진 키는 시뮬레이터 기본값이다** — 명세가 값을 발명하지 않는다.
(`DEFAULT_SPEC`이 채우는 몇 개는 예외이고, 그건 UI의 초기 화면이라는 뜻이다.)
`tests/test_gui_scenario.py`가 키마다 그것을 고정한다.

**P-EDCA AIFSN은 명세 키가 아니다.** `BssConfig.apply_agile_mode()`가 AGILE 모드에서
유도하므로(off/high → 2, low → 3) 따로 주면 조용히 덮어써진다. EDCA AIFSN의 VO·BE도
같은 이유로 AGILE 모드가 덮어쓴다 (VI·BK는 자유). DS-CTS 슬롯 호환 플래그
`PedcaConfig.legacy_ds_slot_aifsn`(BUG-17)도 같다 — off/high → False(표준 2+DSr),
low → True(논문 모델 3+DSr). 그래서 `spec_from_config`는 설정을 만든 **뒤** 이 둘을
고친 설정을 조용히 정규화하지 않고 `SpecError`로 거부한다(`_agile_rewrites`).

의존관계 검증은 **전부 시뮬레이터가 한다** — BA ↔ lifetime, multi_exchange ↔ BA,
txop_sharing ↔ multi_exchange, `txop_limit_random`의 sink, AC별 테이블의 부분 dict
거부, `ap_edca`의 타입. GUI는 그 ValueError를 `SpecError`로 바꿔 보여주기만 한다
(docs/PROMPT-gui.md 부록 1·3).
"""

from __future__ import annotations

import copy
import dataclasses

from pedca_sim.config import (
    AC_LIST,
    MSDU_LIFETIME_DEFAULT_US,
    AgileMode,
    BssConfig,
    EdcaConfig,
    IcrMode,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    SimConfig,
    TimingConfig,
    TopologyConfig,
    TraceConfig,
    TrafficConfig,
    paper_compat_pedca,
)
from pedca_sim.placement import (
    Clustered,
    GridSites,
    LineSites,
    SingleSite,
    UniformDisk,
    UniformSquare,
)
from pedca_sim.topology import (
    TGaxEnterprise,
    TGaxIndoorSmallBss,
    TGaxResidential,
)
from pedca_sim.traffic import CbrFlow, UniformPeriodFlow

__all__ = [
    "DEFAULT_SPEC", "FLOW_KINDS", "build_config", "form_meta", "normalise_spec",
    "cell_radii", "spec_from_config", "standard_warnings", "SpecError",
]


class SpecError(ValueError):
    """명세가 잘못됐다. 서버가 400으로 돌려준다."""


DEFAULT_SPEC: dict = {
    "sim_time": 500_000,
    "seed": 1,
    "phy_model": "simple",
    # **미배선**이다 (GUIDE §4, 2026-09-18 확인): 필드만 있고 코드가 읽지 않으므로
    # False로 둬도 RTS는 항상 켜진다. 명세에서 지우지 않는 이유는 `SimConfig`에
    # 여전히 있는 필드라서다 — UI가 "미배선"이라고 적어 둔다.
    "rts_cts": True,
    "num_hidden": 0,
    # 표준 밖 P-EDCA 조합을 **막지 않고 알린다** (`standard_warnings`). 연구용으로
    # 일부러 벗어나는 경우가 있기 때문이다. true로 두면 시뮬레이터가 막는다.
    "strict_standard": False,
    "phy": {"mcs": 7, "bandwidth_mhz": 80, "spatial_streams": 2},
    "topology": {
        "layout": "grid",
        "columns": 2,
        "ap_spacing_m": 30.0,
        "walls_between_bss": False,
        "path_loss": "tgax_enterprise",
        "freq_ghz": 5.0,
        "shadowing_sigma_db": 0.0,
    },
    "trace": {"frames": True, "receptions": True, "max_frames": 200_000},
    "bss": [
        {
            "num_sta": 8, "num_vo": 4, "num_pedca": 2,
            "pedca_enabled": True, "paper_model": False,
            "agile_mode": "off", "icr_mode": 0, "measured": True,
            "placement": "uniform_disk", "cell_radius_m": 5.0,
        },
        {
            "num_sta": 8, "num_vo": 4, "num_pedca": 0,
            "pedca_enabled": False, "paper_model": False,
            "agile_mode": "off", "icr_mode": 0, "measured": False,
            "placement": "uniform_disk", "cell_radius_m": 5.0,
        },
    ],
}

_PATH_LOSS = {
    "tgax_enterprise": TGaxEnterprise,
    "tgax_residential": TGaxResidential,
    "tgax_indoor_small_bss": TGaxIndoorSmallBss,
}


def _get(d: dict, key: str, default):
    value = d.get(key, default)
    return default if value is None else value


# ======================================================================
# 값 변환 — 브라우저는 JSON 숫자/문자열을 보낸다
# ======================================================================
def _int(value, where: str) -> int:
    """정수 하나. **float를 조용히 자르지 않는다.**

    `txop_limit_random`의 경계는 `random.randint`가 읽으므로 float가 들어가면 첫
    TXOP에서 TypeError로 죽는다 (`EdcaConfig.__post_init__`이 그래서 타입을 본다).
    여기서 먼저 걸러 `SpecError`로 만든다 — 브라우저의 `<input type=number>`는
    사용자가 "1.5"를 넣을 수 있는 통로다.
    """
    if isinstance(value, bool):
        raise SpecError(f"{where}: 정수여야 한다 (참/거짓을 받았다)")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not value.is_integer():
            raise SpecError(f"{where}: 정수여야 한다 (받은 값 {value!r})")
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    raise SpecError(f"{where}: 정수여야 한다 (받은 값 {value!r})")


def _float(value, where: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise SpecError(f"{where}: 수여야 한다 (받은 값 {value!r})") from None


def _ac(value, where: str) -> str:
    if value not in AC_LIST:
        raise SpecError(
            f"{where}: {value!r}는 AC가 아니다 (있는 것: {', '.join(AC_LIST)})"
        )
    return value


def _acs(value, where: str) -> tuple[str, ...]:
    """AC 목록. **빈 목록도 뜻이 있다** (`full_buffer_acs: []` = 배경 트래픽 없음)."""
    if isinstance(value, str):
        value = [value]
    try:
        items = list(value)
    except TypeError:
        raise SpecError(f"{where}: AC 목록이어야 한다 (받은 값 {value!r})") from None
    return tuple(_ac(ac, where) for ac in items)


def _ac_ints(value, where: str) -> dict[str, int]:
    if not isinstance(value, dict):
        raise SpecError(f"{where}: AC별 객체여야 한다 (받은 값 {value!r})")
    return {
        _ac(ac, where): _int(v, f"{where}[{ac}]") for ac, v in value.items()
    }


def _ac_spans(value, where: str) -> dict[str, tuple[int, int]]:
    """AC별 `(lo, hi)`. `txop_limit_random` 전용."""
    if not isinstance(value, dict):
        raise SpecError(f"{where}: AC별 객체여야 한다 (받은 값 {value!r})")
    out: dict[str, tuple[int, int]] = {}
    for ac, span in value.items():
        _ac(ac, where)
        if isinstance(span, dict):
            span = [span.get("lo"), span.get("hi")]
        try:
            lo, hi = span
        except (TypeError, ValueError):
            raise SpecError(
                f"{where}[{ac}]: (lo, hi) 두 값이어야 한다 (받은 값 {span!r})"
            ) from None
        out[ac] = (_int(lo, f"{where}[{ac}].lo"), _int(hi, f"{where}[{ac}].hi"))
    return out


def _str(value, where: str) -> str:
    if not isinstance(value, str):
        raise SpecError(f"{where}: 문자열이어야 한다 (받은 값 {value!r})")
    return value


_CONVERT = {
    "int": _int,
    "float": _float,
    "bool": lambda v, where: bool(v),
    "ac": _ac,
    "acs": _acs,
    "ac_int": _ac_ints,
    "ac_span": _ac_spans,
    "int_or_none": lambda v, where: None if v is None else _int(v, where),
    "str": lambda v, where: _str(v, where),
}


def _fields(data: dict, schema: dict[str, str], where: str) -> dict:
    """스키마에 있는 키만 변환한다. **모르는 키는 거부한다.**

    조용히 무시하면 오타가 "설정했는데 안 먹는다"로 나타난다 — 그 증상은 실행을
    다 돌린 뒤에야 보이고, 무엇이 안 먹었는지도 말해 주지 않는다.
    `null`은 '미지정'으로 보고 건너뛴다 (그 필드의 시뮬레이터 기본값이 쓰인다).
    단 `int_or_none`은 `null` 자체가 뜻이 있으므로 넘긴다.
    """
    out: dict = {}
    for key, value in (data or {}).items():
        kind = schema.get(key)
        if kind is None:
            raise SpecError(
                f"{where}: 모르는 필드 {key!r} (있는 것: {', '.join(sorted(schema))})"
            )
        if value is None and kind != "int_or_none":
            continue
        out[key] = _CONVERT[kind](value, f"{where}.{key}")
    return out


# ======================================================================
# dataclass 별 스키마
# ======================================================================
#: `EdcaConfig` — 부록 1의 MAC 필드 다섯과 부록 3의 `txop_limit_random`을 포함한다.
_EDCA_SCHEMA: dict[str, str] = {
    "a_cwmin": "int", "a_cwmax": "int", "short_retry_limit": "int",
    "aifsn": "ac_int", "cwmin": "ac_int", "cwmax": "ac_int",
    "txop_limit": "ac_int",
    "txop_limit_random": "ac_span",
    "msdu_lifetime_us": "ac_int",
    "block_ack_acs": "acs",
    "ba_buffer_size": "int",
    "multi_exchange": "bool",
    "txop_sharing": "bool",
}

_TRAFFIC_SCHEMA: dict[str, str] = {
    "vo_arrival_min": "int", "vo_arrival_max": "int",
    "vo_payload_bytes": "int", "vo_mac_header_bytes": "int",
    "mac_header_bytes": "int",
    "full_buffer_acs": "acs",
    "full_buffer_on_vo_stas": "bool",
    "full_buffer_with_flows": "bool",
    "downlink_full_buffer_acs": "acs",
}

#: `PedcaConfig` — BSS dict의 **평평한** 키들. `aifsn`과 `legacy_ds_slot_aifsn`은 여기
#: 없다 (AGILE 모드가 정한다 — 넣어 봐야 `BssConfig.__post_init__`이 덮어쓴다).
_PEDCA_SCHEMA: dict[str, str] = {
    "cwmin": "int", "cwmax": "int", "cwds": "int",
    "psrc_threshold": "int", "qsrc_threshold": "int",
    "ds_duration": "int", "ds_cts_time": "int", "ds_suppression_timer": "int",
    "require_qsrc_gate": "bool", "randomize_ds_slot": "bool",
    "enforce_psrc_limit": "bool",
    # DS-CTS 합류 호환 플래그(결정 134, 기본 False = 표준; 논문 재현만 True).
    "legacy_ds_cts_join": "bool",
}

_PHY_SCHEMA: dict[str, str] = {
    "mcs": "int", "bandwidth_mhz": "int", "spatial_streams": "int",
    "cca_pd_dbm": "float", "cca_ed_dbm": "float", "noise_figure_db": "float",
    "implementation_margin_db": "float",
    "sinr_include_sub_pd_interference": "bool",
    # 호환 플래그 셋 — 전부 기본 False, **표준 근거 없음**, V2 이력 비교 전용.
    # 조합 표는 GUIDE §9 "호환 플래그 조합".
    "legacy_self_eifs": "bool",
    "legacy_lock_without_preamble": "bool",
    "legacy_blind_tail_eifs": "bool",
    # 데이터 PPDU 길이 모델(결정 127, 129, 130). 문자열 모델 이름은 str, 나머지는 int.
    "ppdu_model": "str",
    "packet_extension_us": "int",
    "uhr_sig_mcs": "int",
}

_TIMING_SCHEMA: dict[str, str] = {
    **{name: "int" for name in (
        "slot_time", "sifs_time", "pifs_time", "rx_phy_start_delay",
        "rx_tx_turnaround_time", "cca_time", "ack_tx_time", "rts_time", "cts_time",
        # 2026-11-23 표준 타이밍 정렬(결정 126, 127)로 생긴 필드.
        "eifs_ack_tx_time", "block_ack_tx_time",
        # 형식별 수신 시작 지연(결정 127 D1, 132) — non-HT 20 µs.
        "non_ht_rx_phy_start_delay",
    )},
    # 재현 프리셋 전용 옛 응답 타임아웃 규칙 — 표준 근거 없음.
    "legacy_response_timeout": "bool",
}

#: 플로우 두 종류 (GUIDE §5c). `kind`로 고른다.
_FLOW_SCHEMA: dict[str, dict[str, str]] = {
    "cbr": {
        "ac": "ac", "period_us": "int", "msdu_bytes": "int",
        "start_offset_us": "int", "dither": "bool",
    },
    "uniform_period": {
        "ac": "ac", "period_min_us": "int", "period_max_us": "int",
        "msdu_bytes": "int",
        # null = 분할 없음. 기본값 1500과 구별되어야 하므로 int_or_none이다.
        "split_bytes": "int_or_none", "dither": "bool",
    },
}
FLOW_KINDS = tuple(_FLOW_SCHEMA)
_FLOW_CLASS = {"cbr": CbrFlow, "uniform_period": UniformPeriodFlow}
#: 기본값이 없는 필드 = 없으면 dataclass가 TypeError를 내는 것들.
_FLOW_REQUIRED = {
    "cbr": ("ac", "period_us", "msdu_bytes"),
    "uniform_period": ("ac", "period_min_us", "period_max_us", "msdu_bytes"),
}
_FLOW_LISTS = ("flows", "vo_flows", "downlink_vo_flows")


def _construct(cls, kwargs: dict, where: str):
    """dataclass를 만들고 그 검증 예외를 `SpecError`로 바꾼다.

    시뮬레이터의 `__post_init__`이 의존관계를 전부 검사하고 **왜 틀렸는지 긴
    메시지를 준다** (BA에 lifetime이 필요한 이유까지). 그 메시지가 UI에 그대로
    올라가는 것이 GUI가 할 일이다 — 여기서 다시 쓰지 않는다.
    """
    try:
        return cls(**kwargs)
    except (ValueError, TypeError) as exc:
        raise SpecError(f"{where}: {exc}") from None


def _edca(data: dict | None, where: str) -> EdcaConfig:
    """`EdcaConfig` 하나. 빠진 키는 시뮬레이터 기본값이다.

    **AC별 테이블(`aifsn`/`cwmin`/`cwmax`)은 네 AC를 전부 담아야 한다** —
    부분 dict는 `EdcaConfig.__post_init__`이 거부한다 (`ap_edca=EdcaConfig(cwmax=
    {"BE": 63})`처럼 한 AC만 바꾸려다 나머지를 지우는 실수를 잡으려고). UI는 항상
    네 AC를 다 보낸다.
    """
    if not data:
        return EdcaConfig()
    return _construct(EdcaConfig, _fields(data, _EDCA_SCHEMA, where), where)


def _traffic(data: dict | None, where: str) -> TrafficConfig:
    if not data:
        return TrafficConfig()
    return _construct(TrafficConfig, _fields(data, _TRAFFIC_SCHEMA, where), where)


def _flow(item, where: str):
    if not isinstance(item, dict):
        raise SpecError(f"{where}: 플로우는 객체여야 한다 (받은 값 {item!r})")
    kind = item.get("kind") or "cbr"
    schema = _FLOW_SCHEMA.get(kind)
    if schema is None:
        raise SpecError(
            f"{where}: 모르는 플로우 종류 {kind!r} (있는 것: {', '.join(FLOW_KINDS)})"
        )
    payload = {k: v for k, v in item.items() if k != "kind"}
    kwargs = _fields(payload, schema, where)
    # 없는 필드를 dataclass의 TypeError로 알리면 "missing 2 required positional
    # arguments"가 UI에 뜬다 — 무엇을 채워야 하는지를 폼의 말로 먼저 말한다.
    missing = [name for name in _FLOW_REQUIRED[kind] if name not in kwargs]
    if missing:
        raise SpecError(
            f"{where}: {kind} 플로우에 {missing} 가 없다 "
            f"(필수: {', '.join(_FLOW_REQUIRED[kind])})"
        )
    return _construct(_FLOW_CLASS[kind], kwargs, where)


def _flows(value, where: str) -> tuple:
    if not value:
        return ()
    if not isinstance(value, list):
        raise SpecError(f"{where}: 플로우 목록이어야 한다 (받은 값 {value!r})")
    return tuple(_flow(item, f"{where}[{i}]") for i, item in enumerate(value))


def normalise_spec(spec: dict | None) -> dict:
    """빠진 항목을 기본값으로 채운다. 브라우저가 일부만 보내도 되게.

    채우는 것은 `DEFAULT_SPEC`에 있는 것뿐이다 — 새로 늘어난 손잡이(`edca`·
    `traffic`·플로우·호환 플래그)는 **명세에 없으면 없는 것**이고, 그래야 "GUI를
    거친 실행"과 "`SimConfig()` 기본"이 갈라지지 않는다.
    """
    out = copy.deepcopy(DEFAULT_SPEC)
    if not spec:
        return out
    for key, value in spec.items():
        if key in ("phy", "topology", "trace") and isinstance(value, dict):
            out[key].update(value)
        elif key == "bss":
            if not isinstance(value, list) or not value:
                raise SpecError("bss는 비어 있지 않은 리스트여야 한다")
            base = copy.deepcopy(DEFAULT_SPEC["bss"][0])
            merged = []
            for i, b in enumerate(value):
                if not isinstance(b, dict):
                    raise SpecError(f"bss[{i}]가 객체가 아니다")
                item = copy.deepcopy(base)
                item.update(b)
                merged.append(item)
            out["bss"] = merged
        else:
            out[key] = value
    return out


def _placement(b: dict, where: str):
    kind = _get(b, "placement", "uniform_disk")
    if kind == "uniform_disk":
        return UniformDisk(
            cell_radius_m=_float(_get(b, "cell_radius_m", 5.0), f"{where}.cell_radius_m"),
            min_ap_distance_m=_float(
                _get(b, "min_ap_distance_m", 1.0), f"{where}.min_ap_distance_m"),
        )
    if kind == "uniform_square":
        return UniformSquare(side_m=_float(_get(b, "side_m", 10.0), f"{where}.side_m"))
    if kind == "clustered":
        # `Clustered`의 반경 필드 이름은 **`area_radius_m`**이다 (군집 중심을 뿌리는
        # 반경). 명세는 원 하나를 그리는 `cell_radius_m`을 공통 이름으로 쓰므로
        # 여기서 옮긴다 — `cell_radii()`가 그리는 원과 같은 값이어야 한다.
        return Clustered(
            clusters=_int(_get(b, "clusters", 2), f"{where}.clusters"),
            cluster_radius_m=_float(
                _get(b, "cluster_radius_m", 2.0), f"{where}.cluster_radius_m"),
            area_radius_m=_float(
                _get(b, "area_radius_m", _get(b, "cell_radius_m", 5.0)),
                f"{where}.area_radius_m"),
        )
    raise SpecError(f"모르는 placement: {kind}")


def _site_layout(t: dict, num_bss: int):
    kind = _get(t, "layout", "grid")
    if kind == "single":
        if num_bss != 1:
            raise SpecError("layout=single 은 BSS 1개일 때만 쓴다")
        return SingleSite()
    if kind == "grid":
        return GridSites(
            columns=max(1, int(_get(t, "columns", 2))),
            spacing_m=float(_get(t, "ap_spacing_m", 30.0)),
            walls_between_bss=bool(_get(t, "walls_between_bss", False)),
        )
    if kind == "line":
        return LineSites(
            spacing_m=float(_get(t, "ap_spacing_m", 30.0)),
            walls_between_bss=bool(_get(t, "walls_between_bss", False)),
        )
    raise SpecError(f"모르는 layout: {kind}")


def _pedca(b: dict, where: str) -> PedcaConfig:
    """BSS dict의 평평한 키에서 `PedcaConfig`.

    `paper_model`이 두 논문 재현용 출발점(게이트 셋 off, `ds_duration=63`)을 주고,
    그 위에 명시된 D2.0 손잡이가 얹힌다. 즉 프리셋을 역전개할 때 게이트 값을 전부
    실어 보내면 `paper_model=False`로도 같은 설정이 복원된다.
    """
    pedca = paper_compat_pedca() if bool(_get(b, "paper_model", False)) else PedcaConfig()
    pedca.enabled = bool(_get(b, "pedca_enabled", True))
    try:
        pedca.icr_mode = IcrMode(int(_get(b, "icr_mode", 0)))
    except ValueError as exc:
        raise SpecError(f"{where}: icr_mode: {exc}") from None
    known = {k: v for k, v in b.items() if k in _PEDCA_SCHEMA}
    for field_name, value in _fields(known, _PEDCA_SCHEMA, where).items():
        setattr(pedca, field_name, value)
    return pedca


def build_config(spec: dict | None) -> SimConfig:
    """명세로 `SimConfig`를 만든다. 잘못된 값은 `SpecError`로 올린다."""
    s = normalise_spec(spec)
    try:
        phy_model = PhyModel(_get(s, "phy_model", "simple"))
    except ValueError:
        raise SpecError(f"모르는 phy_model: {s.get('phy_model')}") from None

    bss_specs = s["bss"]
    geometric = phy_model is not PhyModel.IDEAL

    t = s["topology"]
    if geometric:
        pl_kind = _get(t, "path_loss", "tgax_enterprise")
        if pl_kind not in _PATH_LOSS:
            raise SpecError(f"모르는 path_loss: {pl_kind}")
        topology = TopologyConfig(
            site_layout=_site_layout(t, len(bss_specs)),
            path_loss=_PATH_LOSS[pl_kind](),
            freq_ghz=float(_get(t, "freq_ghz", 5.0)),
            shadowing_sigma_db=float(_get(t, "shadowing_sigma_db", 0.0)),
        )
    else:
        # ideal에는 기하 배치가 없다. 배치 설정을 넣으면 조용히 무시되는 대신
        # 아무것도 안 넣는다 — 무시되는 설정이 UI에 남아 있으면 오해를 만든다.
        topology = TopologyConfig()

    phy = _construct(PhyConfig, _fields(s["phy"], _PHY_SCHEMA, "phy"), "phy")
    timing = _construct(
        TimingConfig, _fields(s.get("timing"), _TIMING_SCHEMA, "timing"), "timing")

    tr = s["trace"]
    trace = TraceConfig(
        frames=bool(_get(tr, "frames", False)),
        receptions=bool(_get(tr, "receptions", False)),
        max_frames=(None if tr.get("max_frames") in (None, 0, "")
                    else int(tr["max_frames"])),
    )

    bss_list: list[BssConfig] = []
    for i, b in enumerate(bss_specs):
        where = f"bss[{i}]"
        try:
            mode = AgileMode(_get(b, "agile_mode", "off"))
        except ValueError:
            raise SpecError(f"{where}: 모르는 agile_mode: {b.get('agile_mode')}") from None
        ap_edca = b.get("ap_edca")
        kwargs = dict(
            num_sta=_int(_get(b, "num_sta", 8), f"{where}.num_sta"),
            num_vo=_int(_get(b, "num_vo", 4), f"{where}.num_vo"),
            num_pedca=_int(_get(b, "num_pedca", 2), f"{where}.num_pedca"),
            edca=_edca(b.get("edca"), f"{where}.edca"),
            # **AP 전용 EDCA는 EdcaConfig 통째 교체다** (GUIDE §5c). `edca`의
            # block_ack_acs·msdu_lifetime_us·txop_limit_random은 AP에 가지 않는다.
            ap_edca=(None if ap_edca is None else _edca(ap_edca, f"{where}.ap_edca")),
            pedca=_pedca(b, where),
            traffic=_traffic(b.get("traffic"), f"{where}.traffic"),
            agile_mode=mode,
            measured=bool(_get(b, "measured", True)),
            placement=_placement(b, where) if geometric else None,
        )
        for name in _FLOW_LISTS:
            kwargs[name] = _flows(b.get(name), f"{where}.{name}")
        for name in ("ap_tx_power_dbm", "sta_tx_power_dbm"):
            if b.get(name) is not None:
                kwargs[name] = _float(b[name], f"{where}.{name}")
        # BssConfig가 표준/구조 제약을 검증한다 (num_vo <= num_sta, BA에 크기 있는
        # 트래픽이 있는가, txop_limit_random에 sink가 있는가 등). 그대로 올리면
        # 서버가 500을 내므로 400으로 바꿔 준다.
        bss_list.append(_construct(BssConfig, kwargs, where))

    seed = s.get("seed")
    strict = bool(_get(s, "strict_standard", False))
    try:
        cfg = SimConfig(
            sim_time=_int(_get(s, "sim_time", 500_000), "sim_time"),
            seed=None if seed in (None, "") else _int(seed, "seed"),
            bss=bss_list,
            phy=phy,
            timing=timing,
            topology=topology,
            trace=trace,
            phy_model=phy_model,
            rts_cts=bool(_get(s, "rts_cts", True)),
            num_hidden=(_int(_get(s, "num_hidden", 0), "num_hidden")
                        if not geometric else 0),
            # `bss`를 직접 준 이상 아래 둘은 BSS에 쓰이지 않지만, `__post_init__`이
            # **이 객체로** strict 표준 검사를 돈다. BSS 0의 사본을 넣어 검사가
            # 실제 설정을 보게 한다 (`pedca_sim.scenarios`가 같은 일을 한다).
            # BSS 1 이후는 `standard_warnings()`가 본다.
            edca=copy.deepcopy(bss_list[0].edca),
            pedca=copy.deepcopy(bss_list[0].pedca),
            # 기본은 막지 않고 알린다 (`standard_warnings`) — AGILE LOW 같은
            # 연구용 설정을 아예 못 쓰게 되기 때문이다. 명세가 true를 주면 막는다.
            strict_standard=strict,
        )
    except (ValueError, NotImplementedError) as exc:
        raise SpecError(str(exc)) from None
    return cfg


def cell_radii(spec: dict | None) -> dict[int, float]:
    """BSS별 셀 반경 — 배치 뷰가 원을 그리는 데 쓴다.

    `UniformDisk`가 아니면 원이 의미가 없으므로 넣지 않는다.
    """
    s = normalise_spec(spec)
    out: dict[int, float] = {}
    for i, b in enumerate(s["bss"]):
        kind = _get(b, "placement", "uniform_disk")
        if kind == "uniform_disk":
            out[i] = float(_get(b, "cell_radius_m", 5.0))
        elif kind == "clustered":
            out[i] = float(_get(b, "area_radius_m", _get(b, "cell_radius_m", 5.0)))
    return out


# ======================================================================
# 역전개 — `SimConfig` -> 명세
# ======================================================================
def _dataclass_spec(obj, schema: dict[str, str], where: str) -> dict:
    """스키마에 있는 필드를 dict로. 값은 JSON으로 실을 수 있는 모양으로 바꾼다."""
    out: dict = {}
    for key, kind in schema.items():
        value = getattr(obj, key)
        if value is None:
            continue
        if kind == "acs":
            out[key] = sorted(value) if isinstance(value, frozenset) else list(value)
        elif kind == "ac_span":
            out[key] = {ac: [int(lo), int(hi)] for ac, (lo, hi) in value.items()}
        elif kind == "ac_int":
            out[key] = {ac: int(v) for ac, v in value.items()}
        elif kind == "bool":
            out[key] = bool(value)
        elif kind == "float":
            out[key] = float(value)
        elif kind == "str":
            out[key] = str(value)
        else:
            out[key] = int(value)
    return out


def _flow_spec(flow, where: str) -> dict:
    for kind, cls in _FLOW_CLASS.items():
        if isinstance(flow, cls):
            out = {"kind": kind}
            for key, conv in _FLOW_SCHEMA[kind].items():
                value = getattr(flow, key)
                out[key] = (bool(value) if conv == "bool"
                            else value if value is None or conv == "ac"
                            else int(value))
            return out
    raise SpecError(
        f"{where}: {type(flow).__name__}은 명세로 표현할 수 없는 플로우다 "
        f"(있는 것: {', '.join(FLOW_KINDS)}). 커스텀 `FlowSource`는 폼에 역전개할 수 "
        "없으므로 스크립트에서 쓸 것 (GUIDE §5c)."
    )


def _topology_spec(cfg) -> dict:
    """`TopologyConfig` -> 명세의 topology 절.

    `site_layout`이 GUI가 모르는 종류(`ExplicitSites`·TGax 사무실 계층 등)면
    **BSS 수에 맞는 기본 배치로 떨어뜨리고 그 사실을 남긴다** — 폼에 없는 배치를
    "복원했다"고 보여주면 그림과 실행이 갈라진다.
    """
    layout = cfg.topology.site_layout
    out: dict = {
        "freq_ghz": float(cfg.topology.freq_ghz),
        "shadowing_sigma_db": float(cfg.topology.shadowing_sigma_db),
    }
    for key, cls in _PATH_LOSS.items():
        if isinstance(cfg.topology.path_loss, cls):
            out["path_loss"] = key
            break
    else:
        out["path_loss"] = "tgax_enterprise"
    if isinstance(layout, SingleSite):
        out["layout"] = "single"
    elif isinstance(layout, GridSites):
        out.update(layout="grid", columns=int(layout.columns),
                   ap_spacing_m=float(layout.spacing_m),
                   walls_between_bss=bool(layout.walls_between_bss))
    elif isinstance(layout, LineSites):
        out.update(layout="line", ap_spacing_m=float(layout.spacing_m),
                   walls_between_bss=bool(layout.walls_between_bss))
    else:
        out["layout"] = "single" if len(cfg.bss or [1]) == 1 else "grid"
    return out


def _placement_spec(placement) -> dict:
    if isinstance(placement, UniformDisk):
        return {"placement": "uniform_disk",
                "cell_radius_m": float(placement.cell_radius_m),
                "min_ap_distance_m": float(placement.min_ap_distance_m)}
    if isinstance(placement, UniformSquare):
        return {"placement": "uniform_square", "side_m": float(placement.side_m)}
    if isinstance(placement, Clustered):
        return {"placement": "clustered", "clusters": int(placement.clusters),
                "cluster_radius_m": float(placement.cluster_radius_m),
                "area_radius_m": float(placement.area_radius_m),
                "cell_radius_m": float(placement.area_radius_m)}
    # 명세에 없는 배치(FixedStations 등)는 그림만 달라지므로 기본값으로 둔다.
    return {"placement": "uniform_disk", "cell_radius_m": 5.0}


def _agile_rewrites(b: BssConfig | SimConfig) -> list[str]:
    """이 BSS의 P-EDCA 값 중 `apply_agile_mode()`가 **다시 쓸** 것 = 설정을 만든 뒤 고친 값.

    명세는 P-EDCA AIFSN과 DS-CTS 슬롯 호환 플래그(`legacy_ds_slot_aifsn`)를 싣지 않는다 —
    둘 다 AGILE 모드에서 유도되고, `build_config`가 만드는 `BssConfig`의 `__post_init__`이
    그 값으로 덮어쓴다. 그러니 생성 뒤 고친 값(예: `experiments/oracle_grid.py`의 AIFSN 1
    주입, BUG-17 이전 동작을 되살리려고 켠 플래그)은 왕복에서 **조용히 사라진다**.
    AGILE 표를 여기 다시 적지 않고 사본 위에서 `apply_agile_mode()`를 돌려 비교한다
    (`pedca_sim.harness.spec._env_rewrites`와 같은 방식) — 원래 설정은 건드리지 않는다.
    """
    probe = copy.copy(b)                    # 얕은 사본 — __post_init__을 다시 돌지 않는다
    probe.edca = copy.deepcopy(b.edca)
    probe.pedca = copy.deepcopy(b.pedca)
    if isinstance(b, BssConfig):
        probe.ap_edca = copy.deepcopy(b.ap_edca)
    probe.apply_agile_mode()
    return [
        f"pedca.{f.name}={getattr(b.pedca, f.name)!r} "
        f"(AGILE {b.agile_mode.value}이면 {getattr(probe.pedca, f.name)!r})"
        for f in dataclasses.fields(b.pedca)
        if getattr(b.pedca, f.name) != getattr(probe.pedca, f.name)
    ]


def spec_from_config(cfg: SimConfig) -> dict:
    """`SimConfig` -> 명세. **프리셋을 폼에 역전개하는 데 쓴다.**

    `pedca_sim.scenarios`의 프리셋 함수가 주는 설정을 사용자가 고칠 수 있게
    하려면 폼이 그 설정을 되읽어야 한다. 그래서 왕복이 계약이다 —
    `build_config(spec_from_config(cfg))`가 원래 설정과 같은 실행을 준다
    (`tests/test_gui_scenario.py`가 프리셋마다 `config_summary()`로 고정한다).

    표현할 수 없는 것은 조용히 떨구지 않고 `SpecError`를 올린다 (커스텀 플로우,
    활성 구간, 생성 뒤 고친 P-EDCA AIFSN·`legacy_ds_slot_aifsn` — `_agile_rewrites`).
    """
    # 축약형 resolve_bss()는 공유 pedca를 생성자의 AGILE 값으로 덮는다.
    # 먼저 원본을 검사하고, 정상값도 사본에서 풀어 이 읽기 API의 입력을 보존한다.
    sources = cfg.bss if cfg.bss is not None else [cfg]
    for b in sources:
        rewrites = _agile_rewrites(b)
        if rewrites:
            raise SpecError(
                f"bss[{getattr(b, 'bss_id', 0)}]: " + "; ".join(rewrites) + " — 명세는 P-EDCA AIFSN과 "
                "DS-CTS 슬롯 호환 플래그 legacy_ds_slot_aifsn을 AGILE 모드에서 유도한다"
                "(off/high → 2·False, low → 3·True). 설정을 만든 뒤 고친 값은 표현할 수 "
                "없으므로 조용히 떨구지 않고 거부한다 (docs/BUGS-FIXED.md BUG-17)"
            )
    if cfg.bss is None:
        cfg = copy.deepcopy(cfg)
    bss_specs = []
    for b in cfg.resolve_bss():
        if b.activity_windows is not None:
            raise SpecError(
                f"bss[{b.bss_id}].activity_windows: GUI는 아직 트래픽 활성 구간을 표현하지 "
                "못한다 (PROMPT-gui 부록 4) — 조용히 떨구지 않고 거부한다"
            )
        if b.pedca.dsr_min != 0:
            raise SpecError(
                f"bss[{b.bss_id}].pedca.dsr_min={b.pedca.dsr_min}: 명세는 연구 확장 DSr 하한"
                "(결정 33, 표준 밖)을 싣지 않는다 — 왕복하면 0(표준)으로 돌아가므로 조용히 "
                "떨구지 않고 거부한다"
            )
        item: dict = {
            "num_sta": int(b.num_sta), "num_vo": int(b.num_vo),
            "num_pedca": int(b.num_pedca),
            "measured": bool(b.measured),
            "agile_mode": b.agile_mode.value,
            "icr_mode": int(b.pedca.icr_mode),
            "pedca_enabled": bool(b.pedca.enabled),
            # 게이트 값을 전부 실어 보내므로 출발점을 D2.0 기본으로 둘 수 있다.
            "paper_model": False,
            "edca": _dataclass_spec(b.edca, _EDCA_SCHEMA, "edca"),
            "ap_edca": (None if b.ap_edca is None
                        else _dataclass_spec(b.ap_edca, _EDCA_SCHEMA, "ap_edca")),
            "traffic": _dataclass_spec(b.traffic, _TRAFFIC_SCHEMA, "traffic"),
        }
        item.update(_dataclass_spec(b.pedca, _PEDCA_SCHEMA, "pedca"))
        for name in _FLOW_LISTS:
            item[name] = [
                _flow_spec(f, f"bss[{b.bss_id}].{name}[{i}]")
                for i, f in enumerate(getattr(b, name))
            ]
        item.update(_placement_spec(b.placement))
        if b.ap_tx_power_dbm is not None:
            item["ap_tx_power_dbm"] = float(b.ap_tx_power_dbm)
        if b.sta_tx_power_dbm is not None:
            item["sta_tx_power_dbm"] = float(b.sta_tx_power_dbm)
        bss_specs.append(item)

    return {
        "sim_time": int(cfg.sim_time),
        "seed": cfg.seed,
        "phy_model": cfg.phy_model.value,
        "rts_cts": bool(cfg.rts_cts),
        "num_hidden": int(cfg.num_hidden),
        "strict_standard": bool(cfg.strict_standard),
        "phy": _dataclass_spec(cfg.phy, _PHY_SCHEMA, "phy"),
        "timing": _dataclass_spec(cfg.timing, _TIMING_SCHEMA, "timing"),
        "topology": _topology_spec(cfg),
        "trace": {
            "frames": bool(cfg.trace.frames),
            "receptions": bool(cfg.trace.receptions),
            "max_frames": cfg.trace.max_frames,
        },
        "bss": bss_specs,
    }


def form_meta() -> dict:
    """폼이 그리는 데 필요한 **시뮬레이터 쪽 기본값과 필드 목록**.

    브라우저가 AC 목록이나 CWmin 기본값을 자기 코드에 적어 두면 시뮬레이터가
    바뀔 때 조용히 갈라진다. 그래서 여기서 한 번 읽어 내보낸다.

    `edca_defaults`가 특히 중요하다 — AC별 테이블은 **네 AC를 전부** 보내야
    하므로(부분 dict는 거부된다), 폼이 한 AC만 고쳤을 때 나머지를 이 값으로
    채워 보낸다.
    """
    base = EdcaConfig()
    pedca = PedcaConfig()
    traffic = TrafficConfig()
    return {
        "ac_list": list(AC_LIST),
        "edca_defaults": {
            "aifsn": dict(base.aifsn),
            "cwmin": dict(base.cwmin),
            "cwmax": dict(base.cwmax),
            "txop_limit": dict(base.txop_limit),
            "ba_buffer_size": base.ba_buffer_size,
            "short_retry_limit": base.short_retry_limit,
        },
        "msdu_lifetime_default_us": MSDU_LIFETIME_DEFAULT_US,
        "pedca_defaults": {
            name: getattr(pedca, name) for name in _PEDCA_SCHEMA
        },
        "pedca_aifsn_note": (
            "P-EDCA AIFSN은 AGILE 모드가 정한다 (off/high → 2, low → 3) — "
            "따로 줄 수 없다. EDCA AIFSN의 VO·BE도 AGILE 모드가 덮어쓴다. "
            "DS-CTS 슬롯은 표준대로 2+DSr(§37.2.2 ¶2)이고 low만 논문 모델대로 3+DSr "
            "(호환 플래그 legacy_ds_slot_aifsn, BUG-17)"
        ),
        "traffic_defaults": {
            "vo_arrival_min": traffic.vo_arrival_min,
            "vo_arrival_max": traffic.vo_arrival_max,
            "vo_payload_bytes": traffic.vo_payload_bytes,
            "vo_mac_header_bytes": traffic.vo_mac_header_bytes,
            "mac_header_bytes": traffic.mac_header_bytes,
            "full_buffer_acs": list(traffic.full_buffer_acs),
            "downlink_full_buffer_acs": list(traffic.downlink_full_buffer_acs),
            "full_buffer_on_vo_stas": traffic.full_buffer_on_vo_stas,
            "full_buffer_with_flows": traffic.full_buffer_with_flows,
        },
        "flow_kinds": [
            {"kind": "cbr", "label": "CbrFlow (고정 주기)",
             "fields": [
                 {"name": "period_us", "label": "주기 (us)", "default": 10_000},
                 {"name": "msdu_bytes", "label": "MSDU (B)", "default": 160},
                 {"name": "start_offset_us", "label": "시작 오프셋 (us)", "default": 0},
             ],
             "dither_default": False,
             "note": "난수를 쓰지 않는다. dither를 끄면 BSS 전원이 같은 틱에 도착해 "
                     "매 주기 충돌이 확정된다 (GUIDE §5c)"},
            {"kind": "uniform_period", "label": "UniformPeriodFlow (U[min,max] 갱신)",
             "fields": [
                 {"name": "period_min_us", "label": "주기 최소 (us)", "default": 10_000},
                 {"name": "period_max_us", "label": "주기 최대 (us)", "default": 22_000},
                 {"name": "msdu_bytes", "label": "MSDU (B)", "default": 1_600},
                 {"name": "split_bytes", "label": "분할 단위 (B, 비우면 분할 없음)",
                  "default": 1_500, "nullable": True},
             ],
             "dither_default": True,
             "note": "본실험 세트의 ULL 트래픽. MSDU가 분할 단위를 넘으면 같은 틱 "
                     "버스트로 쪼갠다 (16,000 B → 10×1,500 + 1,000)"},
        ],
        "flow_lists": [
            {"name": "flows", "label": "flows (BSS 전원)"},
            {"name": "vo_flows", "label": "vo_flows (VO STA만)"},
            {"name": "downlink_vo_flows", "label": "downlink_vo_flows (AP → 각 VO STA)"},
        ],
        "compat_flags": [
            {"name": "legacy_self_eifs", "label": "legacy_self_eifs (BUG-14 이전)",
             "note": "자기 송신 구간 안에 완전히 든 프레임에도 EIFS·rx_corrupted. "
                     "BUG-16 이후 ideal/simple에서는 legacy_blind_tail_eifs와 "
                     "함께여야 효과가 있다"},
            {"name": "legacy_lock_without_preamble",
             "label": "legacy_lock_without_preamble (BUG-15 이전, precise 전용)",
             "note": "프리앰블이 자기 송신에 묻힌 프레임도 잠가 중간부터 복조. "
                     "혼자 켜면 세 PHY 모델의 동등성이 깨진다 — "
                     "legacy_blind_tail_eifs와 함께 켤 것"},
            {"name": "legacy_blind_tail_eifs",
             "label": "legacy_blind_tail_eifs (BUG-16 이전)",
             "note": "블라인드 프레임의 꼬리를 오류 수신으로 세어 EIFS. 세 모델 공통"},
        ],
        "compat_note": (
            "전부 기본 False, **표준 근거 없음**, V2 이력 비교 전용이다. 켜면 동작 "
            "지문이 바뀐다. BUG-14 이전 동작 복원은 조합이다 — ideal/simple은 "
            "legacy_self_eifs + legacy_blind_tail_eifs, precise는 거기에 "
            "legacy_lock_without_preamble까지 셋 (docs/GUIDE.md §9 '호환 플래그 조합')"
        ),
        "unwired": {
            "rts_cts": "미배선 — 필드만 있고 코드가 읽지 않는다. RTS/CTS는 항상 "
                       "켜져 있고 False로 둬도 아무 효과가 없다 (GUIDE §4)",
        },
    }


def standard_warnings(cfg: SimConfig) -> list[str]:
    """표준 인코딩 범위를 벗어난 설정을 **막지 않고 알린다.**

    연구용으로 일부러 벗어나는 경우가 있다 (AGILE LOW 모드의 AIFSN=3은 D2.0에서
    reserved다). 그래서 strict로 막는 대신 UI에 띄운다 — 명세가
    `strict_standard: true`를 주면 시뮬레이터가 막는다.

    호환 플래그(BUG-14/15/16 이전 동작)는 **표준 근거가 없고 지문을 바꾸므로**
    켜져 있다는 사실 자체를 경고로 올린다 (GUIDE §9 "호환 플래그 조합").
    """
    out: list[str] = []
    for b in cfg.bss or []:
        # `validate(strict=False)` 대신 두 판정을 따로 부른다 — validate는 연구 확장 `dsr_min`의 성립
        # 조건(결정 33)이 깨지면 strict와 무관하게 던지는데, 이 함수는 막지 않고 알리는 자리다. 생성 뒤
        # 직접 대입한 모순 설정도 경고로 올린다(그대로 실행하면 DS-CTS 추첨에서 ValueError로 멈춘다).
        for problem in b.pedca.dsr_min_errors():
            out.append(
                f"BSS {b.bss_id}: dsr_min 연구 확장이 성립하지 않는다 — {problem} "
                "(실행하면 DS-CTS 슬롯 추첨에서 멈춘다)"
            )
        for problem in b.pedca.standard_problems():
            out.append(f"BSS {b.bss_id}: {problem}")
        if b.agile_mode is AgileMode.LOW:
            out.append(
                f"BSS {b.bss_id}: AGILE LOW 모드의 P-EDCA AIFSN=3은 "
                "D2.0 §9.4.2.360.3에서 인코딩 불가 (연구용 확장). DS-CTS 슬롯도 "
                "3+DSr이다(legacy_ds_slot_aifsn — 논문 모델, 표준 ¶2는 2+DSr)"
            )
    for flag, note in (
        ("legacy_self_eifs",
         "BUG-14 이전 동작(자기 송신 중 프레임에도 EIFS). "
         "ideal/simple에서는 legacy_blind_tail_eifs와 함께여야 효과가 있다"),
        ("legacy_lock_without_preamble",
         "BUG-15 이전 동작(precise 전용). 혼자 켜면 세 PHY 모델의 동등성이 깨진다"),
        ("legacy_blind_tail_eifs",
         "BUG-16 이전 동작(블라인드 프레임의 꼬리를 오류 수신으로)"),
    ):
        if getattr(cfg.phy, flag):
            out.append(
                f"호환 플래그 {flag}가 켜져 있다 — {note}. **표준 근거 없음**, "
                "V2 이력 비교 전용이고 동작 지문이 바뀐다 (GUIDE §9)"
            )
    return out
