"""실험 1 — AP 간격 스윕 × P-EDCA on/off.

## 무엇을 묻는가

**어느 거리 구간에서 P-EDCA가 작동하는가.** `ideal` 모델은 "전원 상호 가청"에
고정되어 있어서 이 질문 자체가 불가능했다 (docs/DESIGN-phy-topology.md 1.0.3절).

## 읽는 법 — 간격 간 절대값을 비교하면 안 된다

간격이 바뀌면 **경쟁 도메인의 부하도 같이 바뀐다.** 20 m에서는 24대가 한 도메인을
나눠 쓰고, 120 m에서는 BSS마다 6대씩이다. 따라서 간격 축을 따라 지연 절대값을
비교하는 것은 두 변수를 섞는 것이다.

**읽어야 할 것은 각 간격에서의 Δ(on − off)다.** 그 비교는 같은 배치·같은 트래픽에
대한 paired 비교이므로 깨끗하다 (난수 스트림이 용도별로 분리되어 있어 P-EDCA를
켜고 꺼도 도착 시각이 동일하다 — BUG-12 참조).

## 설정

- BSS 4개를 2x2 격자에, BSS당 STA 6대 (VO 3, P-EDCA 1)
- **BSS 0만 통계 대상** — 가장자리 BSS는 이웃 수가 달라 간섭 조건이 다르다
- P-EDCA는 **모든 BSS**에 둔다. DS-CTS가 BSS 경계를 넘어 basic NAV를 거는 것이
  P-EDCA의 설계 의도이므로, 그 상호작용이 관측되려면 이웃도 P-EDCA여야 한다
- D2.0 Table 37-1 기본값 (논문 모델이 아니다)
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim import SimConfig, Simulator, percentile, run_many
from pedca_sim.config import (
    BssConfig,
    EdcaConfig,
    PedcaConfig,
    PhyModel,
    TopologyConfig,
    TrafficConfig,
)
from pedca_sim.placement import GridSites, UniformDisk
from pedca_sim.topology import TGaxEnterprise, cca_ed_threshold_dbm, cca_pd_threshold_dbm

SPACINGS = [15, 20, 25, 30, 40, 50, 60, 80, 120]
SEEDS = list(range(1, 11))
SIM_TIME = 2_000_000
NUM_BSS = 4
CELL_RADIUS_M = 5.0


def make_config(spacing_m: float, seed: int, pedca_on: bool) -> SimConfig:
    return SimConfig(
        sim_time=SIM_TIME,
        seed=seed,
        phy_model=PhyModel.SIMPLE,
        bss=[
            BssConfig(
                num_sta=6, num_vo=3, num_pedca=1,
                measured=(i == 0),
                edca=EdcaConfig(),
                pedca=PedcaConfig(enabled=pedca_on),
                traffic=TrafficConfig(),
                placement=UniformDisk(cell_radius_m=CELL_RADIUS_M),
            )
            for i in range(NUM_BSS)
        ],
        topology=TopologyConfig(
            site_layout=GridSites(columns=2, spacing_m=float(spacing_m)),
            path_loss=TGaxEnterprise(),
        ),
    )


def topology_profile(spacing_m: float) -> dict:
    """실현된 토폴로지 특성. 배치를 가정이 아니라 관측량으로 남긴다."""
    sim = Simulator(make_config(spacing_m, SEEDS[0], True))
    return sim.topology.sensing_summary(
        cca_pd_threshold_dbm(sim.cfg.phy.bandwidth_mhz), cca_ed_threshold_dbm()
    )


def main() -> None:
    plan = [
        (sp, seed, on)
        for sp in SPACINGS
        for seed in SEEDS
        for on in (True, False)
    ]
    print(f"{len(plan)}회 실행 ({len(SPACINGS)} 간격 x {len(SEEDS)} seed x on/off)",
          file=sys.stderr)
    results = run_many(
        [make_config(sp, seed, on) for sp, seed, on in plan],
        on_result=lambda d, t, c, r: (
            print(f"  [{d:3d}/{t}]", file=sys.stderr) if d % 20 == 0 else None
        ),
    )
    by_key = {(sp, seed, on): r for (sp, seed, on), r in zip(plan, results)}

    rows = []
    for sp in SPACINGS:
        prof = topology_profile(sp)
        deltas = {"mean": [], "p95": [], "p99": []}
        on_vals, off_vals, ds_on, rxc_on = [], [], [], []
        for seed in SEEDS:
            on, off = by_key[(sp, seed, True)], by_key[(sp, seed, False)]
            stats = {}
            for label, res in (("on", on), ("off", off)):
                lat = sorted(res.latencies("VO"))
                stats[label] = {
                    "mean": statistics.mean(lat) if lat else float("nan"),
                    "p95": percentile(lat, 95),
                    "p99": percentile(lat, 99),
                }
            for k in deltas:
                deltas[k].append(stats["off"][k] - stats["on"][k])
            on_vals.append(stats["on"]["mean"])
            off_vals.append(stats["off"]["mean"])
            ds_on.append(sum(s.ds_transmitted for s in on.sta_stats))
            rxc_on.append(on.rx_corruption_rate())

        row = {
            "spacing_m": sp,
            "unheard_frac": round(prof["unheard_fraction"], 4),
            "pd_only_frac": round(prof["pd_only_fraction"], 4),
            "mean_on_us": round(statistics.mean(on_vals)),
            "mean_off_us": round(statistics.mean(off_vals)),
            "ds_cts": round(statistics.mean(ds_on)),
            "rx_corruption": round(statistics.mean(rxc_on), 4),
        }
        for k in ("mean", "p95", "p99"):
            d = deltas[k]
            m, sd = statistics.mean(d), statistics.stdev(d)
            se = sd / len(d) ** 0.5
            row[f"d_{k}_us"] = round(m)
            row[f"d_{k}_se"] = round(se)
            row[f"d_{k}_t"] = round(abs(m) / se, 1) if se else float("inf")
            row[f"{k}_wins"] = sum(1 for x in d if x > 0)
        rows.append(row)

    out = Path(__file__).with_suffix(".csv")
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'간격':>6s} {'미감지':>7s} {'PD전용':>7s} | "
          f"{'mean off':>9s} {'mean on':>8s} | "
          f"{'Δmean':>7s}{'':>4s} {'Δp95':>7s}{'':>4s} {'Δp99':>7s}{'':>4s} | "
          f"{'DS-CTS':>7s} {'수신손상':>8s}")
    print("-" * 108)
    for r in rows:
        def cell(k):
            return f"{r[f'd_{k}_us']:+7d}({r[f'{k}_wins']:2d})"
        print(f"{r['spacing_m']:5d}m {r['unheard_frac']:7.1%} {r['pd_only_frac']:7.1%} | "
              f"{r['mean_off_us']:9d} {r['mean_on_us']:8d} | "
              f"{cell('mean')} {cell('p95')} {cell('p99')} | "
              f"{r['ds_cts']:7d} {r['rx_corruption']:8.3f}")
    print("\n괄호는 P-EDCA가 이긴 seed 수 (10 중). |Δ|/SE는 CSV의 d_*_t 열.")
    print(f"CSV: {out}")


if __name__ == "__main__":
    main()
