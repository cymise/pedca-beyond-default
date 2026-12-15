"""공인 문서 재현 프리셋과 **원문 대조표** (docs/PROMPT-gui.md 부록 3).

`presets.py`의 프리셋이 "무엇을 보고 싶은가"라면, 여기 있는 둘은 **"원문 숫자와
맞는가"** 다. 버튼을 누르면 `pedca_sim.scenarios`의 설정 함수가 만든 `SimConfig`를
`spec_from_config()`로 폼에 역전개하고(사용자가 고칠 수 있다), 결과 패널에 원문
대조표를 나란히 그린다.

| 프리셋 | 문서 | KPI |
|---|---|---|
| `tgbn_0932` | 11-26/0932r2 (TGbn 공인 P-EDCA 평가) | 최악 STA p95 (`worst_sta_p95`) |
| `intel_1144` | 11-24/1144r1 + 대조표 11-24/0467r1 | 합산 분위수 (`aggregate_vo_latency_percentile`) |

## 명세가 출처를 들고 다닌다

프리셋을 쓰면 명세에 `{"scenario": {"preset": ..., "params": {...}}}`가 얹힌다.
`build_config()`는 이 키를 보지 않는다 (설정이 아니다) — 자식 프로세스가 결과를
만들 때 **어느 KPI를 어느 대조표와 나란히 놓을지** 알기 위한 표시다. 명세를
저장하면 그 실행이 무엇의 재현이었는지도 함께 남는다.

## 단위

- 0932r2 표는 **초(s)** 로, 0467r1 표는 **밀리초(ms)** 로 기재되어 있다. 우리 관측은
  µs이므로 여기서 µs로 환산해 UI에 내보낸다. `pedca_sim.scenarios`의 상수는
  "원문이 적은 그대로"여야 재검증이 가능하므로 그쪽은 건드리지 않는다.
- 사용자가 폼을 고쳐 대조표에 없는 조합(예: 표에 없는 STA 수)이 되면 표를 지어내지
  않고 **왜 없는지 적는다**.
"""

from __future__ import annotations

import math

from pedca_sim.scenarios import (
    INTEL_0467_REFERENCE,
    INTEL_0467_STA_COUNTS,
    INTEL_0467_STATS,
    INTEL_1144_MSDU_BYTES,
    TGBN_0932_RATES,
    TGBN_0932_REFERENCE,
    aggregate_vo_latency_percentile,
    intel_0467_reference_row,
    intel_1144_config,
    pedca_sta_ids,
    pooled_vo_latencies,
    reduction_pct,
    tgbn_0932_config,
    worst_sta_p95,
)

from .scenario import SpecError, spec_from_config

__all__ = [
    "SCENARIO_PRESETS", "scenario_preset", "scenario_spec", "reference_table",
    "scenario_kpi",
]

#: 합산 분위수 대조에 쓰는 백분위 (0467r1 표의 열).
_INTEL_PCTS = {"p90": 90.0, "p95": 95.0, "p99": 99.0}

SCENARIO_PRESETS: list[dict] = [
    {
        "id": "tgbn_0932",
        "name": "검증 세트 — 11-26/0932r2",
        "doc": "IEEE 802.11-26/0932r2 (TGbn 공인 P-EDCA 평가)",
        "why": "제3자 문서의 95%ile 감소율 곡선을 재현하는 설정이다. "
               "KPI는 **P-EDCA STA 5대 중 최악 STA의 p95**이고, 같은 seed의 "
               "P-EDCA/EHT 두 실행을 각각 돌려 비교한다 (한 실행으로는 감소율이 "
               "나오지 않는다). aSIFSTime 16 us · DS duration 97 us처럼 "
               "**이 프리셋에서만** 다른 값이 있다.",
        "kpi": "worst_sta_p95",
        "kpi_label": "최악 STA p95 (AC_VO)",
        "params": [
            {"name": "scenario", "label": "시나리오", "type": "choice",
             "choices": sorted(TGBN_0932_REFERENCE), "default": "A"},
            {"name": "rate_bps", "label": "STA당 부하 (bps)", "type": "choice",
             "choices": [], "default": None, "depends_on": "scenario"},
            {"name": "pedca", "label": "P-EDCA (끄면 EHT baseline)",
             "type": "bool", "default": True},
            {"name": "seed", "label": "seed", "type": "int", "default": 1},
            {"name": "sim_time_us", "label": "실행 길이 (us)", "type": "int",
             "default": 1_000_000,
             "note": "원문은 10 s다. GUI에서 10 s는 수 분 걸리므로 1 s를 기본으로 "
                     "둔다 — **꼬리를 원문과 비교하려면 10 s로 돌릴 것**"},
        ],
        # rate 축은 시나리오별로 다르다 (표의 키에서 유도한다).
        "rate_axis": {k: [float(r) for r in v] for k, v in TGBN_0932_RATES.items()},
    },
    {
        "id": "intel_1144",
        "name": "본실험 세트 — 11-24/1144r1",
        "doc": "IEEE 802.11-24/1144r1 (Intel HiP-EDCA 후속), 대조표 11-24/0467r1",
        "why": "재현이 아니라 **우리 실험의 기반 설정**이다 (PHY는 우리 기본 80 MHz). "
               "원문 숫자와 맞춰 보려면 20 MHz · QSRC 1 · PSRC 무제한으로 돌린다 "
               "(DESIGN-traffic §10.5). KPI는 **ULL 플로우 전체를 합친 분위수**이지 "
               "최악 STA가 아니다.",
        "kpi": "aggregate_vo_latency_percentile",
        "kpi_label": "합산 AC_VO 분위수 (AP 제외)",
        "params": [
            {"name": "num_sta", "label": "STA 수", "type": "choice",
             "choices": list(INTEL_0467_STA_COUNTS), "default": 8},
            {"name": "vo_msdu_bytes", "label": "ULL MSDU (B)", "type": "choice",
             "choices": list(INTEL_1144_MSDU_BYTES), "default": 1_600},
            {"name": "pedca", "label": "P-EDCA (끄면 legacy VO 곡선)",
             "type": "bool", "default": True},
            {"name": "seed", "label": "seed", "type": "int", "default": 1},
            {"name": "sim_time_us", "label": "실행 길이 (us)", "type": "int",
             "default": 1_000_000, "note": "본실험 기본은 5 s다"},
            {"name": "bandwidth_mhz", "label": "대역폭 (MHz)", "type": "choice",
             "choices": [80, 20], "default": 80,
             "note": "80 = 우리 기본, 20 = 원문(교정용)"},
            {"name": "qsrc_threshold", "label": "QSRC threshold", "type": "choice",
             "choices": [2, 1], "default": 2,
             "note": "2 = D2.0 Table 37-1, 1 = 원문의 '실패 1회' 정책"},
            {"name": "enforce_psrc_limit", "label": "PSRC 상한 강제",
             "type": "bool", "default": True,
             "note": "끄면 HiP-EDCA 원안의 PSRC 무제한 — **표준 밖 구성**이고 "
                     "교정 대조에서만 쓴다"},
        ],
    },
]

_BY_ID = {p["id"]: p for p in SCENARIO_PRESETS}


def scenario_preset(preset_id: str) -> dict:
    try:
        return _BY_ID[preset_id]
    except KeyError:
        raise SpecError(
            f"모르는 시나리오 프리셋: {preset_id!r} (있는 것: {', '.join(_BY_ID)})"
        ) from None


def _params(preset: dict, given: dict | None) -> dict:
    """빠진 파라미터를 프리셋 기본값으로 채운다. 모르는 이름은 거부한다."""
    given = dict(given or {})
    names = {p["name"] for p in preset["params"]}
    unknown = sorted(set(given) - names)
    if unknown:
        raise SpecError(
            f"{preset['id']}: 모르는 파라미터 {unknown} (있는 것: {sorted(names)})"
        )
    out: dict = {}
    for spec in preset["params"]:
        name = spec["name"]
        value = given.get(name, spec["default"])
        if spec["type"] == "bool":
            out[name] = bool(value)
        elif spec["type"] == "int":
            out[name] = int(value)
        else:
            out[name] = value
    return out


def scenario_spec(preset_id: str, params: dict | None = None) -> dict:
    """프리셋 -> 명세. **폼에 역전개해 보여줄 수 있는 모양**이다.

    설정 함수의 ValueError(표에 없는 STA 수 등)는 `SpecError`로 바꿔 올린다 —
    폼에서 STA 수를 표 밖으로 옮기는 것이 자연스러운 조작이기 때문이다.
    """
    preset = scenario_preset(preset_id)
    args = _params(preset, params)
    try:
        if preset_id == "tgbn_0932":
            rate = args.get("rate_bps")
            axis = preset["rate_axis"][args["scenario"]]
            cfg = tgbn_0932_config(
                scenario=args["scenario"],
                rate_bps=float(axis[1] if rate in (None, "") else rate),
                pedca=args["pedca"], seed=args["seed"],
                sim_time_us=args["sim_time_us"],
            )
        else:
            cfg = intel_1144_config(
                num_sta=int(args["num_sta"]),
                vo_msdu_bytes=int(args["vo_msdu_bytes"]),
                pedca=args["pedca"], seed=args["seed"],
                sim_time_us=args["sim_time_us"],
                bandwidth_mhz=int(args["bandwidth_mhz"]),
                qsrc_threshold=int(args["qsrc_threshold"]),
                enforce_psrc_limit=args["enforce_psrc_limit"],
            )
    except (ValueError, NotImplementedError) as exc:
        raise SpecError(f"{preset_id}: {exc}") from None

    spec = spec_from_config(cfg)
    # 명세가 출처를 들고 다닌다 (모듈 독스트링). `build_config`는 이 키를 무시한다.
    spec["scenario"] = {"preset": preset_id, "params": args}
    if preset_id == "tgbn_0932":
        spec["scenario"]["params"]["rate_bps"] = float(
            args.get("rate_bps") or preset["rate_axis"][args["scenario"]][1])
    return spec


# ======================================================================
# 원문 대조표
# ======================================================================
def _tgbn_reference(params: dict) -> dict:
    scenario = params.get("scenario", "A")
    table = TGBN_0932_REFERENCE.get(scenario)
    if table is None:
        return {"error": f"0932r2에 시나리오 {scenario!r}가 없다"}
    rate = params.get("rate_bps")
    rows = []
    for r in sorted(table):
        eht_s, pedca_s = table[r]
        rows.append({
            "key": f"{r / 1e6:g} Mbps",
            "rate_bps": r,
            "eht_us": eht_s * 1e6,
            "pedca_us": pedca_s * 1e6,
            "reduction_pct": reduction_pct(eht_s, pedca_s),
            "current": rate is not None and abs(float(rate) - r) < 1e-6,
        })
    return {
        "doc": "11-26/0932r2",
        "unit": "us",
        "kpi": "worst_sta_p95",
        "kpi_label": "최악 STA p95 (AC_VO)",
        "columns": [
            {"key": "key", "label": "STA당 부하"},
            {"key": "eht_us", "label": "EHT p95 (us)"},
            {"key": "pedca_us", "label": "P-EDCA p95 (us)"},
            {"key": "reduction_pct", "label": "감소율 (%)"},
        ],
        "rows": rows,
        "note": "원문 표는 초 단위다 — µs로 환산해 실었다. 감소율은 유도량이고 "
                "(EHT − P-EDCA)/EHT다. **한 실행으로는 감소율이 나오지 않는다** — "
                "같은 seed로 P-EDCA/EHT를 각각 돌려 두 KPI를 비교할 것",
    }


def _intel_reference(params: dict) -> dict:
    num_sta = int(params.get("num_sta") or 0)
    try:
        row = intel_0467_reference_row(num_sta)
    except ValueError as exc:
        return {
            "doc": "11-24/0467r1",
            "error": str(exc),
            "note": "폼의 STA 수가 대조표 축을 벗어났다. 표를 지어내지 않는다 — "
                    f"표에 있는 것: {list(INTEL_0467_STA_COUNTS)}",
        }
    vo_count = next(vo for sta, vo in INTEL_0467_REFERENCE if sta == num_sta)
    rows = []
    for stat in INTEL_0467_STATS:
        vo_ms, ds_ms = row[stat]
        rows.append({
            "key": stat,
            "legacy_us": vo_ms * 1e3,
            "ds_us": ds_ms * 1e3,
            "reduction_pct": reduction_pct(vo_ms, ds_ms),
            "current": True,
        })
    return {
        "doc": "11-24/0467r1",
        "unit": "us",
        "kpi": "aggregate_vo_latency_percentile",
        "kpi_label": "합산 AC_VO 분위수 (AP 제외)",
        "columns": [
            {"key": "key", "label": "통계"},
            {"key": "legacy_us", "label": "legacy VO (us)"},
            {"key": "ds_us", "label": "DS (us)"},
            {"key": "reduction_pct", "label": "감소율 (%)"},
        ],
        "rows": rows,
        "note": f"{num_sta} STA / ULL {vo_count}대 행. 원문 표는 ms 단위이고 "
                "**1 BSS·20 MHz·MSDU 160 B** 설정이다 — 80 MHz 기본으로 돌린 값과 "
                "직접 비교하지 말 것 (교정은 bandwidth_mhz=20, qsrc_threshold=1, "
                "PSRC 무제한). 분위수는 ULL 플로우 전체를 합친 분포다. "
                "16 STA 행의 p95/p99가 13 STA보다 낮은 것은 원문 표가 그렇다",
    }


def reference_table(scenario: dict | None) -> dict | None:
    """명세의 `scenario` 표시 -> 결과 패널 옆에 그릴 대조표."""
    if not scenario:
        return None
    preset_id = scenario.get("preset")
    if preset_id not in _BY_ID:
        return None
    params = scenario.get("params") or {}
    table = (_tgbn_reference(params) if preset_id == "tgbn_0932"
             else _intel_reference(params))
    table["preset"] = preset_id
    table["name"] = _BY_ID[preset_id]["name"]
    table["params"] = params
    return table


# ======================================================================
# 우리 관측 쪽 KPI
# ======================================================================
def _clean(value: float) -> float | None:
    """NaN을 None으로. **0으로도 무한대로도 바꾸지 않는다.**

    `worst_sta_p95`의 NaN은 "성공 프레임이 없다 = 측정 자체가 없다"는 뜻이고,
    0은 완벽한 STA로, 무한대는 측정된 값으로 보인다. JSON에 NaN을 실을 수 없으므로
    None으로 내보내고 UI가 "—"로 그린다.
    """
    return None if value is None or math.isnan(value) else float(value)


def scenario_kpi(res, cfg, scenario: dict | None) -> dict | None:
    """대조표와 **같은 KPI**를 우리 결과에서 뽑는다.

    KPI 계산은 `pedca_sim.scenarios`의 함수를 그대로 쓴다 — GUI가 백분위를 다시
    구현하면 실험 스크립트(`experiments/`)와 값이 갈라진다.
    """
    if not scenario:
        return None
    preset_id = scenario.get("preset")
    if preset_id not in _BY_ID:
        return None
    out: dict = {"preset": preset_id, "kpi": _BY_ID[preset_id]["kpi"],
                 "kpi_label": _BY_ID[preset_id]["kpi_label"]}
    try:
        if preset_id == "tgbn_0932":
            ids = pedca_sta_ids(cfg)
            worst = worst_sta_p95(res, ids)
            out.update(
                worst_p95_us=_clean(worst["worst_p95_us"]),
                worst_sta_id=worst["worst_sta_id"],
                sta_ids=ids,
                per_sta_p95_us={str(k): _clean(v)
                                for k, v in worst["per_sta_p95_us"].items()},
                per_sta_success={str(k): v
                                 for k, v in worst["per_sta_success"].items()},
                note="P-EDCA STA 5대(BSS 0의 local 1..5) 중 최악의 p95. "
                     "baseline 실행에서도 **같은 id**를 본다 (감소율은 같은 STA "
                     "집합의 두 모드 비교여야 한다)",
            )
        else:
            pooled = pooled_vo_latencies(res)
            out.update(
                n=len(pooled),
                percentiles_us={
                    name: _clean(aggregate_vo_latency_percentile(res, q))
                    for name, q in _INTEL_PCTS.items()
                },
                mean_us=(sum(pooled) / len(pooled)) if pooled else None,
                note="AP를 뺀 VO STA 전원의 지연을 합친 뒤 한 번 자른 분위수다 "
                     "(STA별 분위수의 평균이 아니다). 다운링크를 켠 실행에서 "
                     "AP 지연은 여기 들어오지 않는다 — GUIDE §5c",
            )
    except ValueError as exc:
        # 폼을 고쳐 프리셋의 전제를 깬 경우 (STA 수를 5 미만으로 줄이는 등).
        out["error"] = str(exc)
    return out
