"""실험 2 — `precise`가 `simple`의 무엇을 바꾸는가.

`simple`은 "복조 가능한 파형이 둘 이상 겹치면 실패"이고 `precise`는 그 판정을
**SINR ≥ 요구 SNR**로 바꾼다. 바뀌는 방향이 둘이라 부호가 미리 정해지지 않는다:

- **capture** — 전력차가 크면 겹쳐도 강한 쪽이 산다 → `simple`보다 **덜** 깨진다
- **저 SNR 실패** — 간섭이 없어도 멀면 깨진다 → `simple`보다 **더** 깨진다

간격이 좁으면 첫째가, 넓으면 둘째가 우세할 것으로 예상한다. 그 교차가 보이는지가
이 실험의 요지다.
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from experiments.spacing_sweep import make_config
from pedca_sim import percentile, run_many
from pedca_sim.config import PhyModel

SPACINGS = [20, 30, 40, 60, 80]
SEEDS = list(range(1, 6))


def config(spacing, seed, model):
    cfg = make_config(spacing, seed, pedca_on=True)
    cfg.sim_time = 1_000_000
    cfg.phy_model = model
    return cfg


def main() -> None:
    plan = [(sp, sd, m) for sp in SPACINGS for sd in SEEDS
            for m in (PhyModel.SIMPLE, PhyModel.PRECISE)]
    results = run_many([config(sp, sd, m) for sp, sd, m in plan])
    by = {k: r for k, r in zip(plan, results)}

    print(f"{'간격':>6s} | {'모델':>8s} {'수신 정상':>9s} {'수신 손상':>9s} {'손상률':>7s} "
          f"| {'VO 성공':>8s} {'VO 평균':>8s} {'VO p95':>8s} {'드롭':>5s}")
    print("-" * 96)
    for sp in SPACINGS:
        for m in (PhyModel.SIMPLE, PhyModel.PRECISE):
            rs = [by[(sp, sd, m)] for sd in SEEDS]
            dec = statistics.mean(sum(s.rx_decoded for s in r.sta_stats) for r in rs)
            cor = statistics.mean(sum(s.rx_corrupted for s in r.sta_stats) for r in rs)
            rate = statistics.mean(r.rx_corruption_rate() for r in rs)
            ok = statistics.mean(len(r.latencies("VO")) for r in rs)
            mean = statistics.mean(statistics.mean(r.latencies("VO")) for r in rs)
            p95 = statistics.mean(percentile(r.latencies("VO"), 95) for r in rs)
            drop = statistics.mean(
                sum(s.dropped.get("VO", 0) for s in r.sta_stats if s.measured)
                for r in rs
            )
            print(f"{sp:5d}m | {m.value:>8s} {dec:9.0f} {cor:9.0f} {rate:7.3f} "
                  f"| {ok:8.0f} {mean:8.0f} {p95:8.0f} {drop:5.0f}")
        print()


if __name__ == "__main__":
    main()
