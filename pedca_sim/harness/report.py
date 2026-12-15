"""결과 보고 — seed 간 평균·95 % 신뢰구간, paired 차이, CSV, 마크다운 표.

## 신뢰구간

seed 간 표본 평균의 95 % CI = mean ± t(0.975, n−1) · s / √n (s = 표본 표준편차, n−1).
t 임계값은 **df 1~30의 표를 상수로** 둔다(`T_CRIT_95`, 교과서 3자리 값) — scipy를 쓰지
않기 위해서다. df > 30은 정규 근사 1.96이다(df 40이면 실제 2.021, 120이면 1.980이라
CI가 그만큼 좁게 나온다 — seed를 31개 이상 쓸 일은 이 연구에 없다).

## NaN 규약

KPI가 NaN인 seed(예: 표본 0개 STA가 있어 최악 STA p95가 정의되지 않음)가 묶음에
하나라도 있으면 그 묶음의 mean·std·CI는 **NaN**이고 `n_nan`이 그 수를 센다.
`experiments/main_1144.py::_agg`와 같은 규약이다 — 측정 없음을 평균에 묻지 않는다.

## paired

같은 (시나리오, seed)에서 `정책 − 기준` 차이를 내고, 그 차이들의 평균·CI를 본다.
seed가 같으면 트래픽 도착이 같으므로(CRN, rng.py) 이것이 표본 간 분산을 지운 비교다.
**음수 = 기준보다 작다**(지연 KPI면 개선). 상대 변화는 평균의 비율
`mean_diff / ref_mean × 100`이다 (점추정만 — 비율의 CI는 내지 않는다).

## 중복과 warm-up

- 같은 에피소드(시나리오, 정책, seed)가 두 번 들어오면 `summarize`·`paired` 둘 다
  ValueError다 — 두 실행의 결과 리스트를 이어 붙이면 n이 두 배가 되고 CI가 좁아진다(D8).
- `phase=None`(기본)은 **에피소드 전체** KPI다. warm-up이 있는 시나리오(모든 구간이 0보다
  뒤에서 시작 — `s1_intel(warmup_windows=1)` 등)에서는 어떤 정책이든 기본값으로 도는 첫
  창이 거기에 들어가므로 `UserWarning`을 낸다(D9). 정책 비교는 `phase="steady"`처럼 구간을
  줄 것 (DECISIONS.md 결정 12(a)).
"""

from __future__ import annotations

import csv
import math
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Sequence

from .result import EPISODE_COLUMNS, PHASE_COLUMNS, episode_row, phase_rows

if TYPE_CHECKING:  # 실행 시점 순환 import 없음 — 타입 표기용
    from .result import EpisodeResult

__all__ = [
    "T_CRIT_95",
    "Z_95",
    "mean_ci95",
    "paired",
    "summarize",
    "summary_table",
    "t_critical_95",
    "to_csv",
]

_NAN = float("nan")

#: 양측 95 % t 임계값 t(0.975, df), df = 1..30 (교과서 표, 소수 3자리).
T_CRIT_95: dict[int, float] = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}

#: df > 30의 정규 근사.
Z_95 = 1.96

#: summarize/paired의 `by`에 쓸 수 있는 EpisodeResult 속성.
_GROUP_KEYS = ("scenario", "policy", "seed", "window_us", "episode_us")


def t_critical_95(df: int) -> float:
    """양측 95 % t 임계값. df < 1이면 NaN (표본 1개로는 산포를 모른다)."""
    if df < 1:
        return _NAN
    return T_CRIT_95.get(df, Z_95)


def mean_ci95(values: Sequence[float]) -> dict:
    """표본 평균과 95 % CI. 반환 키: n, n_nan, mean, std, ci95_half, ci95_low, ci95_high.

    n = 1이면 mean만 있고 나머지는 NaN. NaN이 하나라도 있으면 전부 NaN (모듈 독스트링).
    """
    vals = [float(v) for v in values]
    n = len(vals)
    n_nan = sum(1 for v in vals if math.isnan(v))
    out = {
        "n": n, "n_nan": n_nan, "mean": _NAN, "std": _NAN,
        "ci95_half": _NAN, "ci95_low": _NAN, "ci95_high": _NAN,
    }
    if n == 0 or n_nan:
        return out
    mean = sum(vals) / n
    out["mean"] = mean
    if n < 2:
        return out
    std = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    half = t_critical_95(n - 1) * std / math.sqrt(n)
    out.update(std=std, ci95_half=half, ci95_low=mean - half, ci95_high=mean + half)
    return out


def _metric(ep: "EpisodeResult", metric: str, phase: str | None) -> float:
    """에피소드 하나의 KPI 값. 구간·KPI가 없으면 무엇이 있는지 적어 KeyError."""
    if phase is None:
        source = ep.kpi
    else:
        if phase not in ep.phase_kpi:
            raise KeyError(
                f"{ep.key}: 구간 {phase!r} 가 없다 (있는 것: {list(ep.phase_kpi)})"
            )
        source = ep.phase_kpi[phase]
    if metric not in source:
        raise KeyError(f"{ep.key}: KPI {metric!r} 가 없다 (있는 것: {list(source)})")
    value = source[metric]
    return _NAN if value is None else float(value)


def _check_by(by: Sequence[str]) -> tuple[str, ...]:
    by = tuple(by)
    bad = [k for k in by if k not in _GROUP_KEYS]
    if bad:
        raise ValueError(f"by={by}: {bad} 는 묶음 키가 아니다 (가능: {list(_GROUP_KEYS)})")
    return by


def _kpi_start_us(ep: "EpisodeResult") -> int:
    """KPI 구간이 시작하는 시각 = 구간 시작의 최솟값 (구간 정보가 없으면 0).

    0보다 크면 그 앞의 창(들)은 **어느 구간에도 들지 않는다** — warm-up이다
    (`s1_intel(warmup_windows=n)`이면 n × window_us).
    """
    starts = [p["start_us"] for p in ep.phases if isinstance(p, dict) and "start_us" in p]
    return min(starts) if starts else 0


def _warn_if_warmup_included(results: Sequence["EpisodeResult"], phase: str | None) -> None:
    """`phase=None`인데 warm-up 시나리오가 섞여 있으면 UserWarning (D9).

    stacklevel=3 — 경고가 `summarize`/`paired`를 부른 줄을 가리키게.
    """
    if phase is not None:
        return
    warm: dict[str, int] = {}
    for ep in results:
        start = _kpi_start_us(ep)
        if start > 0:
            warm.setdefault(ep.scenario, start)
    if not warm:
        return
    listed = ", ".join(f"{name!r}(앞 {start} us)" for name, start in warm.items())
    labels = sorted({
        p["label"] for ep in results for p in ep.phases if isinstance(p, dict) and "label" in p
    })
    warnings.warn(
        f"phase=None은 에피소드 전체 KPI다 — warm-up이 있는 시나리오 {listed}에서는 어떤 "
        "정책이든 기본값으로 도는 첫 창이 그 값에 들어간다. 정책 비교라면 phase=<구간 label>을 "
        f"줄 것(이 결과의 구간: {labels}; s1_intel이면 'steady'. DECISIONS.md 결정 12(a)). "
        "전체가 의도라면 이 경고는 무시해도 된다.",
        UserWarning,
        stacklevel=3,
    )


def _check_unique_episodes(results: Sequence["EpisodeResult"]) -> None:
    """같은 에피소드 키(시나리오, 정책, seed)가 두 번 있으면 ValueError (D8)."""
    seen: set = set()
    for ep in results:
        if ep.key in seen:
            scenario, policy, seed = ep.key
            raise ValueError(
                f"시나리오 {scenario!r} 정책 {policy!r} seed {seed}가 두 번 있다 — 같은 "
                "에피소드를 두 번 세면 n이 부풀고 CI가 좁아진다(두 실행의 결과 리스트를 "
                "이어 붙였나?)"
            )
        seen.add(ep.key)


def summarize(
    results: Iterable["EpisodeResult"],
    metric: str,
    by: Sequence[str] = ("scenario", "policy"),
    *,
    phase: str | None = None,
    scale: float = 1.0,
) -> list[dict]:
    """묶음별 seed 간 n·mean·std·95 % CI.

    Args:
        results: `run_matrix`/`run_episode`의 결과들. 같은 에피소드(시나리오, 정책, seed)가
            두 번 있으면 ValueError(D8). 묶음(by)이 여러 시나리오를 합치는 것은 된다 —
            서로 다른 에피소드다.
        metric: KPI 이름 (`kpi.KPI_KEYS`).
        by: 묶음 키 (EpisodeResult 속성). 묶음 순서는 결과에 처음 나온 순서다.
        phase: None이면 에피소드 전체 KPI, 주면 그 구간의 KPI. warm-up 시나리오에 None이면
            UserWarning(D9 — 모듈 독스트링).
        scale: 값에 곱할 배율 (us → ms면 1e-3). CI는 선형이라 배율 뒤 계산과 같다.
    """
    by = _check_by(by)
    results = list(results)
    _check_unique_episodes(results)
    _warn_if_warmup_included(results, phase)
    groups: dict[tuple, list[float]] = {}
    for ep in results:
        key = tuple(getattr(ep, k) for k in by)
        groups.setdefault(key, []).append(_metric(ep, metric, phase) * scale)
    return [
        {**dict(zip(by, key)), "metric": metric, "phase": phase, **mean_ci95(values)}
        for key, values in groups.items()
    ]


def paired(
    results: Iterable["EpisodeResult"],
    metric: str,
    reference_policy: str,
    *,
    by: Sequence[str] = ("scenario",),
    phase: str | None = None,
    scale: float = 1.0,
) -> list[dict]:
    """같은 (묶음, seed)에서 `정책 − 기준`의 차이 — 평균·95 % CI·상대 변화 %.

    짝이 없는 seed(한쪽에만 있는 seed)는 **제외하고 경고**한다. 같은 (묶음, 정책, seed)가
    두 번 나오면 어느 쪽과 짝지을지 정할 수 없으므로 ValueError. 기준 정책이 결과 어디에도
    없으면(이름 오타) ValueError, 일부 묶음에만 없으면 그 묶음을 건너뛰고 경고한다.
    warm-up 시나리오에 `phase=None`이면 UserWarning(D9 — 모듈 독스트링).

    반환 행 키: by…, policy, reference, metric, phase, n, n_nan, ref_mean, policy_mean,
    mean_diff, std_diff, ci95_half, ci95_low, ci95_high, rel_change_pct, seeds.
    """
    by = _check_by(by)
    if "policy" in by or "seed" in by:
        raise ValueError("paired의 by에는 policy·seed를 넣지 않는다 — 짝을 그것으로 맞춘다")
    results = list(results)
    _warn_if_warmup_included(results, phase)
    table: dict[tuple, dict[str, dict[int, float]]] = {}
    for ep in results:
        group = tuple(getattr(ep, k) for k in by)
        per_seed = table.setdefault(group, {}).setdefault(ep.policy, {})
        if ep.seed in per_seed:
            raise ValueError(
                f"{dict(zip(by, group))} 정책 {ep.policy!r} seed {ep.seed}가 두 번 있다 — "
                "어느 결과와 짝지을지 정할 수 없다"
            )
        per_seed[ep.seed] = _metric(ep, metric, phase) * scale
    if not any(reference_policy in per_policy for per_policy in table.values()):
        raise ValueError(
            f"기준 정책 {reference_policy!r} 가 결과에 없다 "
            f"(있는 것: {sorted({p for pp in table.values() for p in pp})})"
        )

    rows = []
    for group, per_policy in table.items():
        label = dict(zip(by, group))
        ref = per_policy.get(reference_policy)
        if ref is None:
            warnings.warn(
                f"{label}: 기준 정책 {reference_policy!r} 가 없어 이 묶음을 건너뛴다",
                stacklevel=2,
            )
            continue
        for policy, values in per_policy.items():
            if policy == reference_policy:
                continue
            common = [s for s in ref if s in values]
            only_ref = [s for s in ref if s not in values]
            only_policy = [s for s in values if s not in ref]
            if only_ref or only_policy:
                warnings.warn(
                    f"{label} {policy!r} vs {reference_policy!r}: 짝 없는 seed를 뺀다 — "
                    f"기준에만 {only_ref}, {policy!r}에만 {only_policy}",
                    stacklevel=2,
                )
            stats = mean_ci95([values[s] - ref[s] for s in common])
            ref_mean = mean_ci95([ref[s] for s in common])["mean"]
            policy_mean = mean_ci95([values[s] for s in common])["mean"]
            rel = (
                stats["mean"] / ref_mean * 100.0
                if ref_mean and math.isfinite(ref_mean) and math.isfinite(stats["mean"])
                else _NAN
            )
            rows.append(
                {
                    **label,
                    "policy": policy,
                    "reference": reference_policy,
                    "metric": metric,
                    "phase": phase,
                    "n": stats["n"],
                    "n_nan": stats["n_nan"],
                    "ref_mean": ref_mean,
                    "policy_mean": policy_mean,
                    "mean_diff": stats["mean"],
                    "std_diff": stats["std"],
                    "ci95_half": stats["ci95_half"],
                    "ci95_low": stats["ci95_low"],
                    "ci95_high": stats["ci95_high"],
                    "rel_change_pct": rel,
                    "seeds": common,
                }
            )
    return rows


def to_csv(
    results: Iterable["EpisodeResult"], path: str | Path, *, table: str = "episodes"
) -> Path:
    """결과를 CSV로 쓴다. `run_matrix(out_dir=...)`가 쓰는 것과 같은 열이다.

    `table="episodes"`(에피소드당 한 행, 전체 KPI) 또는 `"phases"`(에피소드 × 구간).
    """
    if table == "episodes":
        columns, rows = EPISODE_COLUMNS, [episode_row(ep) for ep in results]
    elif table == "phases":
        columns, rows = PHASE_COLUMNS, [row for ep in results for row in phase_rows(ep)]
    else:
        raise ValueError(f"table={table!r} — 'episodes' 또는 'phases'")
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)
    return path


# ======================================================================
# 표
# ======================================================================
_SUMMARY_COLUMNS = ("n", "mean", "std", "ci95")
_PAIRED_COLUMNS = ("policy", "n", "ref_mean", "policy_mean", "mean_diff", "ci95", "rel_change_pct")


def _default_columns(row: dict) -> list[str]:
    keys = [k for k in _GROUP_KEYS if k in row and k != "policy"]
    if "mean_diff" in row:
        return keys + list(_PAIRED_COLUMNS)
    return keys + (["policy"] if "policy" in row else []) + list(_SUMMARY_COLUMNS)


def _cell(row: dict, column: str, digits: int) -> str:
    if column == "ci95":
        low, high = row.get("ci95_low"), row.get("ci95_high")
        if low is None or high is None:
            return ""
        return f"[{_cell({'v': low}, 'v', digits)}, {_cell({'v': high}, 'v', digits)}]"
    value = row.get(column)
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return "nan" if math.isnan(value) else f"{value:.{digits}f}"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return str(value)


def summary_table(
    rows: Sequence[dict],
    columns: Sequence[str] | None = None,
    *,
    digits: int = 2,
    title: str | None = None,
) -> str:
    """`summarize`/`paired`의 행을 마크다운 표로. 빈 입력이면 '(행 없음)'.

    `columns`를 주지 않으면 행 종류에 맞는 기본 열을 고른다. 가상 열 `ci95`는
    `[ci95_low, ci95_high]`로 그린다. 숫자는 `digits` 자리.
    """
    lines = []
    if title:
        lines.append(f"### {title}")
        lines.append("")
    if not rows:
        lines.append("(행 없음)")
        return "\n".join(lines)
    cols = list(columns) if columns is not None else _default_columns(rows[0])
    lines.append("| " + " | ".join(cols) + " |")
    lines.append(
        "|" + "|".join(
            "---:" if c in ("n", "mean", "std", "ref_mean", "policy_mean", "mean_diff",
                            "rel_change_pct", "std_diff") else "---"
            for c in cols
        ) + "|"
    )
    for row in rows:
        lines.append("| " + " | ".join(_cell(row, c, digits) for c in cols) + " |")
    return "\n".join(lines)
