"""검증 — IEEE 802.11-26/0932r2 (TGbn P-EDCA 평가) 시나리오 A/B 재현.

## 무엇을 묻는가

**우리 시뮬레이터가 제3자 공인 문서의 곡선을 재현하는가.** 지금까지의 실험은
전부 우리 자신의 설정 안에서의 비교(간격 스윕, AGILE 모드 등)였다. 이건 그것과
종류가 다르다 — 바깥에 정답이 있고, 우리 숫자가 그것과 얼마나 벌어지는지를 본다.

재현 대상은 원문의 **"95%ile 지연 감소율 곡선"**이다. KPI는 P-EDCA STA 5대 중
**최악 STA의 95%ile AC_VO 지연**이고, baseline(EHT)은 **같은 5대**를 전원 미지원
실행에서 잰 값이다 (`pedca_sim.scenarios.pedca_sta_ids`).

설정·가정은 전부 `pedca_sim/scenarios.py`의 모듈 독스트링에 표로 있다. 원문이
적지 않은 항목(aSIFSTime, 도착 과정, lifetime, 배경 트래픽 등)이 여럿이므로,
불일치를 읽을 때는 그 표를 먼저 볼 것.

## 읽는 법

이 스크립트는 **판정하지 않는다.** 표를 만들고 관측만 싣는다. "재현했다/못했다"는
가정 표의 어느 항목이 곡선을 움직이는지 따져 본 뒤에 할 말이다.

같은 seed의 두 모드는 동일한 도착 시각을 받으므로(CRN, rng.py) 각 행은 paired
비교다. seed 간 산포는 mean과 [min–max]로 함께 싣는다.

## 실행

    python3 experiments/validation_0932.py --scenario both --sim-time-s 10 --seeds 1,2,3
    python3 experiments/validation_0932.py --smoke      # 0.5 s x seed 1, 배선 점검용

10 s 실행 1회가 시나리오 A 약 2.5분, B 약 5분이다 (14코어에서 전체 약 20분).
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim import run_many
from pedca_sim.scenarios import (
    TGBN_0932_RATES,
    cbr_period_us,
    pedca_sta_ids,
    reduction_pct,
    reference_row,
    tgbn_0932_config,
    worst_sta_p95,
)

MODES = ("eht", "pedca")


def _rate_label(rate_bps: float) -> str:
    return f"{rate_bps / 1e6:g}M"


def _row(scenario: str, rate: float, mode: str, seed: int, sim_time_us: int, result) -> dict:
    """실행 하나를 CSV 한 행으로 만든다."""
    cfg = tgbn_0932_config(scenario, rate, mode == "pedca", seed, sim_time_us)
    ids = pedca_sta_ids(cfg)
    kpi = worst_sta_p95(result, ids)
    summary = result.summary()

    # 제공 부하 대비 실제 전달량. 과부하에서 큐가 폭주하는지를 직접 보여준다.
    # 제공량은 **기댓값**이다 — STA별 위상 디더 때문에 실제 도착 수가 ±1 흔들린다.
    period = cbr_period_us(rate)
    num_sta_total = summary["num_sta_total"]
    offered_total = sim_time_us / period * num_sta_total
    delivered_total = sum(
        len(s.latencies.get("VO", [])) for s in result.sta_stats if not s.is_ap
    )

    row = {
        "scenario": scenario,
        "rate_bps": int(rate),
        "mode": mode,
        "seed": seed,
        "sim_time_us": sim_time_us,
        "worst_p95_us": round(kpi["worst_p95_us"], 1),
        "worst_sta_id": kpi["worst_sta_id"],
        # P-EDCA STA 5대 (= 원문 STA 0–4)의 성공 프레임 수와 P95.
        "vo_success_kpi_stas": sum(kpi["per_sta_success"].values()),
        "vo_success_total": delivered_total,
        "offered_msdus_total": round(offered_total, 1),
        "delivery_ratio": round(delivered_total / offered_total, 4) if offered_total else float("nan"),
        "ds_transmitted": summary["ds_transmitted"],
        "pedca_txops": summary["pedca_txops"],
        "edca_txops": summary["edca_txops"],
        # BA 하에서는 retry-limit 폐기가 없다 (§10.23.2.12.1 ¶1) — 0이어야 한다.
        "dropped": sum(sum(s.dropped.values()) for s in result.sta_stats),
        # lifetime = 실행 길이이므로 만료도 없어야 한다 (사실상 무한 큐).
        "lifetime_dropped": summary["lifetime_dropped"],
        "collision_rate": round(summary["collision_rate"], 4),
    }
    for i, sta_id in enumerate(ids, start=1):
        row[f"p95_sta_{i}"] = round(kpi["per_sta_p95_us"][sta_id], 1)
    return row


def _agg(values: list[float]) -> tuple[float, float, float]:
    """(mean, min, max). NaN이 하나라도 있으면 mean도 NaN이다."""
    if any(math.isnan(v) for v in values):
        return float("nan"), float("nan"), float("nan")
    return statistics.mean(values), min(values), max(values)


def _print_table(scenario: str, rates, rows: list[dict], seeds: list[int]) -> None:
    by_key: dict[tuple[float, str], list[float]] = {}
    for r in rows:
        if r["scenario"] != scenario:
            continue
        by_key.setdefault((float(r["rate_bps"]), r["mode"]), []).append(r["worst_p95_us"])

    print(f"\n### 시나리오 {scenario} — 최악 STA의 95%ile AC_VO 지연 (us), seed {seeds}")
    head = (
        f"{'rate':>6s} | {'ours EHT':>10s} {'[min-max]':>17s} | "
        f"{'ours P-EDCA':>11s} {'[min-max]':>17s} | {'ours Δ%':>7s} | "
        f"{'ref EHT':>8s} {'ref P-EDCA':>10s} {'ref Δ%':>7s}"
    )
    print(head)
    print("-" * len(head))
    for rate in rates:
        eht = _agg(by_key.get((rate, "eht"), []))
        ped = _agg(by_key.get((rate, "pedca"), []))
        ref = reference_row(scenario, rate)
        ours = reduction_pct(eht[0], ped[0])
        print(
            f"{_rate_label(rate):>6s} | "
            f"{eht[0]:10.0f} [{eht[1]:7.0f}-{eht[2]:7.0f}] | "
            f"{ped[0]:11.0f} [{ped[1]:7.0f}-{ped[2]:7.0f}] | "
            f"{ours:7.1f} | "
            f"{ref['ref_eht_p95_us']:8.0f} {ref['ref_pedca_p95_us']:10.0f} "
            f"{ref['ref_reduction_pct']:7.2f}"
        )


def _print_observations(scenario: str, rates, rows: list[dict]) -> None:
    """과부하 징후를 따로 싣는다 — 곡선만으로는 큐 상태가 보이지 않는다."""
    print(f"\n### 시나리오 {scenario} — 관측 (seed 평균)")
    head = (
        f"{'rate':>6s} {'mode':>6s} | {'전달률':>7s} {'성공':>9s} "
        f"{'DS-CTS':>7s} {'P-EDCA TXOP':>11s} {'EDCA TXOP':>10s} "
        f"{'충돌률':>7s} {'retry폐기':>9s} {'lifetime폐기':>12s}"
    )
    print(head)
    print("-" * len(head))
    for rate in rates:
        for mode in MODES:
            sel = [
                r for r in rows
                if r["scenario"] == scenario
                and float(r["rate_bps"]) == rate
                and r["mode"] == mode
            ]
            if not sel:
                continue
            m = lambda k: statistics.mean(r[k] for r in sel)  # noqa: E731
            print(
                f"{_rate_label(rate):>6s} {mode:>6s} | {m('delivery_ratio'):7.3f} "
                f"{m('vo_success_total'):9.0f} {m('ds_transmitted'):7.0f} "
                f"{m('pedca_txops'):11.0f} {m('edca_txops'):10.0f} "
                f"{m('collision_rate'):7.3f} {m('dropped'):9.0f} "
                f"{m('lifetime_dropped'):12.0f}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--scenario", choices=("A", "B", "both"), default="both")
    parser.add_argument("--sim-time-s", type=float, default=10.0)
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument(
        "--smoke", action="store_true",
        help="0.5 s x seed 1 로 줄여 배선만 점검한다 (결과는 의미 없다)",
    )
    parser.add_argument("--jobs", type=int, default=None)
    parser.add_argument(
        "--out", default=str(Path(__file__).with_name("validation_0932.csv"))
    )
    args = parser.parse_args()

    if args.smoke:
        sim_time_us, seeds = 500_000, [1]
    else:
        sim_time_us = int(round(args.sim_time_s * 1e6))
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    scenarios = ["A", "B"] if args.scenario == "both" else [args.scenario]
    plan = [
        (scenario, rate, mode, seed)
        for scenario in scenarios
        for rate in TGBN_0932_RATES[scenario]
        for mode in MODES
        for seed in seeds
    ]
    print(
        f"{len(plan)}회 실행 — 시나리오 {scenarios}, {sim_time_us / 1e6:g} s, seed {seeds}",
        file=sys.stderr,
    )

    started = time.time()
    results = run_many(
        [
            tgbn_0932_config(scenario, rate, mode == "pedca", seed, sim_time_us)
            for scenario, rate, mode, seed in plan
        ],
        jobs=args.jobs,
        on_result=lambda d, t, c, r: print(
            f"  [{d:3d}/{t}] {time.time() - started:6.0f}s", file=sys.stderr
        ),
    )
    elapsed = time.time() - started

    rows = [
        _row(scenario, rate, mode, seed, sim_time_us, result)
        for (scenario, rate, mode, seed), result in zip(plan, results)
    ]

    out = Path(args.out)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    for scenario in scenarios:
        _print_table(scenario, TGBN_0932_RATES[scenario], rows, seeds)
        _print_observations(scenario, TGBN_0932_RATES[scenario], rows)

    print(f"\n실행 시간 {elapsed / 60:.1f}분 ({len(plan)}회). CSV: {out}")
    print(
        "판정은 여기서 하지 않는다 — 가정 표(pedca_sim/scenarios.py 독스트링)를 "
        "함께 보고 해석할 것."
    )


if __name__ == "__main__":
    main()
