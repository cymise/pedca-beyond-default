"""진단 스윕 — 0932r2 시나리오 A에서 **P-EDCA 경로가 왜 거의 안 열리는가**.

## 무엇을 묻는가

`experiments/validation_0932.py`의 결과는 EHT 기준선 절대값은 중간 구간에서 맞는데
(5M 7.0 vs 8.4 ms, 10M 11.5 vs 12.4) **P-EDCA 이득이 안 나온다** — 원문 42~52%
감소 대비 우리는 −3~−10%(= 오히려 악화)다. 같은 실행의 관측을 보면 P-EDCA 경로가
거의 안 열린다: 5M에서 전체 TXOP의 3.2%만 P-EDCA다.

가설은 **게이트**다. D2.0 §37.2.2 ¶1의 개시 조건을 문자 그대로 구현하면
(`_pedca_conditions_met`)

    QSRC[AC_VO] >= qsrc_threshold(2)   AND   PSRC < psrc_threshold(1)

이고, 전자는 "AC_VO가 연속 2회 실패"를, 후자는 "직전 DS-CTS 이후 아직 성공하지
못했으면 다시 쏘지 말 것"을 뜻한다. 부하가 낮아 연속 2회 실패가 드물면 P-EDCA는
드물게만 발동한다. 원문 구현이 이 게이트를 (전부 또는 일부) 두지 않았다면 발동
빈도가 훨씬 높고, 그것이 곡선 차이의 원인일 수 있다.

## 이 스크립트는 판정하지 않는다

게이트 파라미터를 하나씩 풀어 **발동 빈도와 이득이 같이 움직이는지**만 본다.
"어느 쪽이 맞다"는 원문 구현을 볼 수 없는 지금 할 말이 아니다. 표와 관측만 싣는다.

변형은 `pedca_sim/`을 전혀 건드리지 않는다 — `tgbn_0932_config`가 돌려준
SimConfig의 `bss[*].pedca` 필드를 **생성 후** 바꾼다. 프리셋의 지문은 그대로다.

  V0 reference   프리셋 그대로 (기존 결과와 일치 확인용)
  V1 qsrc=1      실패 **1회** 후 자격 (게이트를 반만 푼다)
  V2 gate off    QSRC 게이트 제거, PSRC 상한 유지 — 발표 논문 모델
  V3 gate+psrc   둘 다 제거 — 항상 DS-CTS 가능 (상한 참고치)
  V4 psrc=4      DS 연속 시도 4회 허용, QSRC 게이트는 유지
  V5 ds=81       DS-CTS Duration을 표준값 81 us로 (97 대비 민감도)

pedca off(=EHT baseline)는 P-EDCA 파라미터를 읽지 않으므로 변형과 무관하다
(`_pedca_conditions_met`가 `pedca_enabled`에서 먼저 끝난다). V0 off 3 seed를
공용 baseline으로 쓰고, Δ%는 **같은 seed**의 off와 짝지어 낸다 (CRN, rng.py).

## 실행

    python3 experiments/validation_0932_diag.py
    python3 experiments/validation_0932_diag.py --smoke   # 0.5 s x seed 1, 배선 점검
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim import run_many
from pedca_sim.config import SimConfig
from pedca_sim.scenarios import (
    pedca_sta_ids,
    reduction_pct,
    reference_row,
    tgbn_0932_config,
    worst_sta_p95,
)

#: 이 진단은 시나리오 A만 본다. B는 A의 원인이 밝혀진 뒤에 볼 것.
SCENARIO = "A"

#: 원문 곡선의 중간 두 점. EHT 절대값이 맞는 구간이라 이득만 떼어 볼 수 있다.
RATES = (5e6, 1e7)

#: 변형. `(이름, 한 줄 설명, {PedcaConfig 필드: 값})`.
#: 빈 dict = 프리셋 그대로.
VARIANTS: tuple[tuple[str, str, dict], ...] = (
    ("V0_reference", "프리셋 그대로 (QSRC>=2 & PSRC<1)", {}),
    ("V1_qsrc1", "qsrc_threshold=1 — 실패 1회 후 자격", {"qsrc_threshold": 1}),
    ("V2_no_qsrc_gate", "require_qsrc_gate=False — 항상 자격, PSRC 유지",
     {"require_qsrc_gate": False}),
    ("V3_no_gates", "QSRC 게이트 + PSRC 상한 모두 해제 (상한 참고치)",
     {"require_qsrc_gate": False, "enforce_psrc_limit": False}),
    ("V4_psrc4", "psrc_threshold=4 — DS 연속 시도 확대, QSRC 게이트 유지",
     {"psrc_threshold": 4}),
    ("V5_ds81", "ds_duration=81 — 표준값 (97 대비 민감도)", {"ds_duration": 81}),
)

#: 변형과 무관한 baseline을 제공하는 변형 이름. Δ%의 분모가 여기서 온다.
BASELINE_VARIANT = "V0_reference"


# ----------------------------------------------------------------------
def build_config(
    variant: str, rate: float, pedca: bool, seed: int, sim_time_us: int
) -> SimConfig:
    """프리셋을 만든 뒤 P-EDCA 필드만 갈아끼운다.

    `tgbn_0932_config`는 BSS마다 `_pedca_config()`를 **새로** 부르므로 BSS 간
    PedcaConfig 공유가 없다 — 그래도 여기서 확인한다. 프리셋 구현이 바뀌어
    객체를 공유하게 되면 한 BSS만 바꾸려던 것이 전부에 퍼지고, 그 오염은
    조용하다 (`simulator._detached_copy` 독스트링과 같은 함정).
    """
    overrides = dict(VARIANTS_BY_NAME[variant])
    cfg = tgbn_0932_config(SCENARIO, rate, pedca, seed, sim_time_us)

    objs = [b.pedca for b in cfg.bss] + [cfg.pedca]
    for i, a in enumerate(objs):
        for b in objs[i + 1 :]:
            if a is b:
                raise AssertionError(
                    "PedcaConfig 객체가 공유되고 있다 — 변형 적용이 다른 BSS로 "
                    "번진다. tgbn_0932_config가 BSS마다 새 객체를 주는지 확인할 것."
                )

    if not overrides:
        return cfg
    # `replace`로 새 객체를 만들어 넣는다. 필드를 in-place로 쓰면 위의 공유 검사가
    # 무의미해질 미래(객체를 공유하게 바뀐 경우)에도 오염이 번지지 않는다.
    # PedcaConfig에는 dict 필드가 없으므로 `_detached_copy`가 필요하지 않다.
    for bss in cfg.bss:
        bss.pedca = replace(bss.pedca, **overrides)
    cfg.pedca = replace(cfg.pedca, **overrides)
    # 프리셋은 strict 검사를 켜 둔다. 생성 후 수정은 __post_init__을 다시 돌지
    # 않으므로 여기서 직접 부른다 — 모든 변형 값이 D2.0 §9.4.2.360.3 범위 안이다.
    cfg.pedca.validate(strict=True)
    for bss in cfg.bss:
        bss.pedca.validate(strict=True)
    return cfg


VARIANTS_BY_NAME = {name: over for name, _, over in VARIANTS}
VARIANT_DESC = {name: desc for name, desc, _ in VARIANTS}


def _row(variant: str, rate: float, mode: str, seed: int, sim_time_us: int, result) -> dict:
    cfg = build_config(variant, rate, mode == "pedca", seed, sim_time_us)
    ids = pedca_sta_ids(cfg)
    kpi = worst_sta_p95(result, ids)
    summary = result.summary()
    p = cfg.bss[0].pedca

    pedca_txops = summary["pedca_txops"]
    edca_txops = summary["edca_txops"]
    total_txops = pedca_txops + edca_txops
    ds = summary["ds_transmitted"]

    row = {
        "variant": variant,
        "scenario": SCENARIO,
        "rate_bps": int(rate),
        "mode": mode,
        "seed": seed,
        "sim_time_us": sim_time_us,
        "worst_p95_us": round(kpi["worst_p95_us"], 1),
        "worst_sta_id": kpi["worst_sta_id"],
        "pedca_txops": pedca_txops,
        "edca_txops": edca_txops,
        # 전체 TXOP 중 P-EDCA 경로로 열린 비율. "게이트가 얼마나 열리는가"의 직접 관측.
        "pedca_txop_share_pct": round(100.0 * pedca_txops / total_txops, 3)
        if total_txops else 0.0,
        "ds_transmitted": ds,
        # DS-CTS 한 번이 P-EDCA TXOP 하나로 이어지는 비율. 1보다 훨씬 작으면
        # 병목이 게이트가 아니라 **DS-CTS 이후 short contention**이라는 뜻이다.
        "pedca_txops_per_ds": round(pedca_txops / ds, 3) if ds else float("nan"),
        # P-EDCA STA 집단 vs 비-P-EDCA STA 집단의 평균 AC_VO 지연 (us).
        # baseline 실행에서는 전원 미지원이라 pedca 쪽이 NaN이다.
        "mean_lat_pedca_us": round(summary["vo_mean_latency_pedca_us"], 1)
        if not math.isnan(summary["vo_mean_latency_pedca_us"]) else float("nan"),
        "mean_lat_legacy_us": round(summary["vo_mean_latency_legacy_us"], 1)
        if not math.isnan(summary["vo_mean_latency_legacy_us"]) else float("nan"),
        "vo_success_total": summary["vo_success"],
        "dropped": sum(sum(s.dropped.values()) for s in result.sta_stats),
        "lifetime_dropped": summary["lifetime_dropped"],
        "collision_rate": round(summary["collision_rate"], 4),
        # 적용된 P-EDCA 파라미터를 행마다 남긴다 — CSV만 보고도 변형이 재구성된다.
        "qsrc_threshold": p.qsrc_threshold,
        "psrc_threshold": p.psrc_threshold,
        "require_qsrc_gate": p.require_qsrc_gate,
        "enforce_psrc_limit": p.enforce_psrc_limit,
        "ds_duration": p.ds_duration,
    }
    for i, sta_id in enumerate(ids, start=1):
        row[f"p95_sta_{i}"] = round(kpi["per_sta_p95_us"][sta_id], 1)
    return row


def _agg(values: list[float]) -> tuple[float, float, float]:
    """(mean, min, max). NaN이 하나라도 있으면 전부 NaN이다."""
    if not values or any(math.isnan(v) for v in values):
        return float("nan"), float("nan"), float("nan")
    return statistics.mean(values), min(values), max(values)


def _print_table(rows: list[dict], seeds: list[int]) -> None:
    """변형 x rate 표. Δ%는 **seed별로 짝지어** 낸 뒤 평균·min–max로 싣는다."""
    idx: dict[tuple[str, float, str, int], dict] = {
        (r["variant"], float(r["rate_bps"]), r["mode"], int(r["seed"])): r for r in rows
    }

    print(f"\n### 시나리오 {SCENARIO} 진단 — 최악 STA의 95%ile AC_VO 지연, seed {seeds}")
    head = (
        f"{'변형':<16s} {'rate':>5s} | {'EHT P95':>8s} {'P-EDCA P95':>10s} | "
        f"{'Δ%':>7s} {'[min-max]':>16s} | {'ref Δ%':>7s} | "
        f"{'P-TXOP%':>8s} {'DS-CTS':>7s} {'TXOP/DS':>7s} | "
        f"{'평균 P-EDCA':>11s} {'평균 legacy':>11s}"
    )
    print(head)
    print("-" * len(head))

    for variant, _, _ in VARIANTS:
        for rate in RATES:
            eht_vals, ped_vals, deltas = [], [], []
            for seed in seeds:
                base = idx.get((BASELINE_VARIANT, rate, "eht", seed))
                ped = idx.get((variant, rate, "pedca", seed))
                if base is None or ped is None:
                    continue
                eht_vals.append(base["worst_p95_us"])
                ped_vals.append(ped["worst_p95_us"])
                deltas.append(reduction_pct(base["worst_p95_us"], ped["worst_p95_us"]))
            if not deltas:
                continue
            sel = [idx[(variant, rate, "pedca", s)] for s in seeds
                   if (variant, rate, "pedca", s) in idx]
            m = lambda k: statistics.mean(r[k] for r in sel)  # noqa: E731
            eht, ped_p95, d = _agg(eht_vals), _agg(ped_vals), _agg(deltas)
            ref = reference_row(SCENARIO, rate)
            print(
                f"{variant:<16s} {rate / 1e6:4.0f}M | "
                f"{eht[0]:8.0f} {ped_p95[0]:10.0f} | "
                f"{d[0]:7.1f} [{d[1]:6.1f}-{d[2]:6.1f}] | "
                f"{ref['ref_reduction_pct']:7.1f} | "
                f"{m('pedca_txop_share_pct'):8.2f} {m('ds_transmitted'):7.0f} "
                f"{m('pedca_txops_per_ds'):7.2f} | "
                f"{m('mean_lat_pedca_us'):11.0f} {m('mean_lat_legacy_us'):11.0f}"
            )
        print()

    print("변형 설명:")
    for name, desc, over in VARIANTS:
        print(f"  {name:<16s} {desc}" + (f"   {over}" if over else ""))


def _print_baseline(rows: list[dict], seeds: list[int]) -> None:
    """공용 baseline(V0 off)을 따로 싣는다 — 분모가 흔들리지 않는지 보이게."""
    print(f"\n### 공용 baseline (V0 pedca off, seed {seeds}) — 변형과 무관해야 한다")
    head = (
        f"{'rate':>5s} | {'P95 (seed별)':>28s} | {'평균':>8s} | "
        f"{'ref EHT':>8s} | {'EDCA TXOP':>10s} {'충돌률':>7s}"
    )
    print(head)
    print("-" * len(head))
    for rate in RATES:
        sel = [r for r in rows
               if r["variant"] == BASELINE_VARIANT
               and r["mode"] == "eht" and float(r["rate_bps"]) == rate]
        if not sel:
            continue
        sel.sort(key=lambda r: r["seed"])
        per = " ".join(f"{r['worst_p95_us']:8.0f}" for r in sel)
        ref = reference_row(SCENARIO, rate)
        print(
            f"{rate / 1e6:4.0f}M | {per:>28s} | "
            f"{statistics.mean(r['worst_p95_us'] for r in sel):8.0f} | "
            f"{ref['ref_eht_p95_us']:8.0f} | "
            f"{statistics.mean(r['edca_txops'] for r in sel):10.0f} "
            f"{statistics.mean(r['collision_rate'] for r in sel):7.3f}"
        )


def _print_health(rows: list[dict]) -> None:
    """과부하·폐기 징후. 0이 아니면 위의 P95를 곧바로 읽을 수 없다."""
    bad = [r for r in rows if r["dropped"] or r["lifetime_dropped"]]
    print("\n### 건강성 점검 (retry 폐기 / lifetime 폐기)")
    if not bad:
        print("  전 실행 0건 — BA 하의 무한 큐 가정대로다.")
        return
    for r in bad:
        print(
            f"  {r['variant']} {r['rate_bps']} {r['mode']} seed{r['seed']}: "
            f"retry={r['dropped']} lifetime={r['lifetime_dropped']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sim-time-s", type=float, default=10.0)
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument("--smoke", action="store_true",
                        help="0.5 s x seed 1 로 배선만 점검한다 (결과는 의미 없다)")
    parser.add_argument("--jobs", type=int, default=None)
    parser.add_argument(
        "--out", default=str(Path(__file__).with_name("validation_0932_diag.csv"))
    )
    args = parser.parse_args()

    if args.smoke:
        sim_time_us, seeds = 500_000, [1]
    else:
        sim_time_us = int(round(args.sim_time_s * 1e6))
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    # pedca on은 변형마다, off는 baseline 변형에서만 (P-EDCA 파라미터를 읽지 않으므로).
    plan = [
        (variant, rate, "pedca", seed)
        for variant, _, _ in VARIANTS
        for rate in RATES
        for seed in seeds
    ] + [
        (BASELINE_VARIANT, rate, "eht", seed)
        for rate in RATES
        for seed in seeds
    ]

    print(
        f"{len(plan)}회 실행 — 시나리오 {SCENARIO}, 변형 {len(VARIANTS)}개, "
        f"rate {[f'{r / 1e6:g}M' for r in RATES]}, {sim_time_us / 1e6:g} s, seed {seeds}",
        file=sys.stderr,
    )

    started = time.time()
    results = run_many(
        [build_config(v, rate, mode == "pedca", seed, sim_time_us)
         for v, rate, mode, seed in plan],
        jobs=args.jobs,
        on_result=lambda d, t, c, r: print(
            f"  [{d:3d}/{t}] {time.time() - started:6.0f}s", file=sys.stderr
        ),
    )
    elapsed = time.time() - started

    rows = [
        _row(variant, rate, mode, seed, sim_time_us, result)
        for (variant, rate, mode, seed), result in zip(plan, results)
    ]

    out = Path(args.out)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    _print_baseline(rows, seeds)
    _print_table(rows, seeds)
    _print_health(rows)

    print(f"\n실행 시간 {elapsed / 60:.1f}분 ({len(plan)}회). CSV: {out}")
    print("판정은 여기서 하지 않는다 — 발동 빈도와 이득이 같이 움직이는지만 본다.")


if __name__ == "__main__":
    # run_many는 spawn 방식에서 메인 모듈을 다시 import 한다 (runner.py의 경고).
    main()
