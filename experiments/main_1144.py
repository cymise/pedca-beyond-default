"""본실험 세트 — IEEE 802.11-24/1144r1 (Intel HiP-EDCA 후속) 트래픽 위의 P-EDCA.

## 무엇을 묻는가

검증 세트(`validation_0932.py`)가 "우리 숫자가 제3자 문서와 맞는가"를 물었다면,
여기는 **그 문서들의 트래픽 설정 위에서 본실험을 돌린다.** 두 모드가 있다.

  `--mode calibrate` : 원문 설정 그대로(20 MHz, DS 자격 = 실패 1회, LL 160 B)
      돌려 11-24/0467r1 슬라이드 7의 **합산 분위수 표**와 대조한다. 교정이므로
      KPI가 최악 STA가 아니라 **BSS의 ULL 플로우 전체를 합친 분포**다
      (docs/DESIGN-traffic.md §10.5).
  `--mode main`      : 우리 설정(80 MHz, QSRC 2 = D2.0 Table 37-1)에서
      STA 수 x VO MSDU 크기 x P-EDCA on/off 격자를 돌린다. KPI는 §10.2 결정 9의
      **최악 VO STA p95**이고, 합산 p95도 함께 싣는다.

설정·가정은 전부 `pedca_sim/scenarios.py` 모듈 독스트링의 표에 있다. 원문이 적지
않은 항목(aSIFSTime, 배치, 도착 위상, AP 스케줄러)이 여럿이므로 표를 먼저 볼 것.

## 읽는 법

이 스크립트는 **판정하지 않는다.** 표를 만들고 관측만 싣는다. 판정과 해석은
`docs/DESIGN-traffic.md` §10에 적는다.

같은 seed의 두 모드는 동일한 도착 시각을 받으므로(CRN, rng.py) 각 행은 paired
비교다. seed 간 산포는 mean과 [min-max]로 함께 싣는다.

**AP가 경쟁자로 들어와 있다** (다운링크 full-buffer BE). 업링크만 재던 이전
실험들과 절대값을 비교하면 안 된다 (DESIGN-traffic.md §4).

## 실행

    python3 experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3
    python3 experiments/main_1144.py --mode calibrate --psrc-unlimited --sim-time-s 5 --seeds 1,2,3
    python3 experiments/main_1144.py --mode main --sim-time-s 5 --seeds 1,2,3
    python3 experiments/main_1144.py --mode main --smoke     # 배선 점검용, 결과는 무의미

`--psrc-unlimited`는 **교정 전용**이다 — 원문의 DS 정책은 HiP-EDCA 원안이라 PSRC
상한이 없고(§10.5 "교정 시 주의"), 0932 검증의 귀속(§9.6)이 PSRC 1을 재시도를 막는
병목으로 지목했다. 두 변형을 나란히 두고 읽어야 하므로 기본 CSV 이름과 표 제목에
변형이 드러난다. 본실험 격자에 이 플래그를 주면 거부된다 (§10.2 결정 6이 표준 준수).

seed 3개 기준 교정은 36회(STA 6 x 모드 2 x seed 3), 본실험은 96회
(STA 4 x MSDU 4 x 모드 2 x seed 3)다. 비용은 STA 수에 거의 비례한다 —
16 STA의 5 s 실행 1회가 약 2분이다.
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
    INTEL_0467_STA_COUNTS,
    INTEL_0467_STATS,
    INTEL_1144_MSDU_BYTES,
    aggregate_vo_latency_percentile,
    intel_0467_reference_row,
    intel_1144_config,
    pooled_vo_latencies,
    reduction_pct,
    worst_sta_p95,
)

#: 본실험 격자의 STA 수 축 (1144r1 슬라이드 8). 교정 축은 대조표에서 유도한다.
MAIN_STA_COUNTS = (4, 8, 12, 16)

#: 교정 모드의 두 곡선 이름. 원문 표의 열 이름 그대로다 —
#: `VO` = ULL 전원이 legacy EDCA, `DS` = ULL 전원이 DS(HiP-EDCA).
CALIBRATE_MODES = ("vo", "ds")

#: 본실험 모드의 두 조건. 이름을 교정과 다르게 두는 이유는 축이 다르기 때문이다
#: (교정은 원문 곡선 대조, 본실험은 우리 설정의 on/off 비교).
MAIN_MODES = ("edca", "pedca")

#: 교정 모드 고정값 — 원문 설정 (DESIGN-traffic.md §10.5의 "교정 시 주의").
CALIBRATE_MSDU_BYTES = 160
CALIBRATE_BANDWIDTH_MHZ = 20
CALIBRATE_QSRC_THRESHOLD = 1

#: 본실험 모드 고정값 — 우리 설정 (§10.2 결정 1·6).
MAIN_BANDWIDTH_MHZ = 80
MAIN_QSRC_THRESHOLD = 2


# ======================================================================
# 실행 계획
# ======================================================================
def _plan(
    mode_set: str, seeds: list[int], smoke: bool, psrc_unlimited: bool = False
) -> list[dict]:
    """실행 하나당 dict 하나. 키가 그대로 CSV의 시나리오 열이 된다.

    `psrc_unlimited`는 **교정 전용 변형**이다 (§10.5 "교정 시 주의" — 원문은
    HiP-EDCA 원안이라 PSRC 상한이 없다). 본실험 격자는 §10.2 결정 6의 표준 준수
    기본을 쓰므로 `main`에서는 항상 True(=상한 적용)다.
    """
    if mode_set == "calibrate":
        stas = (5, 8) if smoke else INTEL_0467_STA_COUNTS
        return [
            {
                "mode_set": "calibrate",
                "num_sta": num_sta,
                "vo_msdu_bytes": CALIBRATE_MSDU_BYTES,
                "bandwidth_mhz": CALIBRATE_BANDWIDTH_MHZ,
                "qsrc_threshold": CALIBRATE_QSRC_THRESHOLD,
                "enforce_psrc_limit": not psrc_unlimited,
                "mode": mode,
                "seed": seed,
            }
            for num_sta in stas
            for mode in CALIBRATE_MODES
            for seed in seeds
        ]
    stas = (4, 8) if smoke else MAIN_STA_COUNTS
    msdus = (160, 16000) if smoke else INTEL_1144_MSDU_BYTES
    return [
        {
            "mode_set": "main",
            "num_sta": num_sta,
            "vo_msdu_bytes": msdu,
            "bandwidth_mhz": MAIN_BANDWIDTH_MHZ,
            "qsrc_threshold": MAIN_QSRC_THRESHOLD,
            # 본실험은 표준 준수 기본이다 (§10.2 결정 6) — 변형은 교정에서만.
            "enforce_psrc_limit": True,
            "mode": mode,
            "seed": seed,
        }
        for num_sta in stas
        for msdu in msdus
        for mode in MAIN_MODES
        for seed in seeds
    ]


def _config(item: dict, sim_time_us: int):
    """계획 항목 하나를 `SimConfig`로. 모드 이름이 P-EDCA on/off를 정한다."""
    return intel_1144_config(
        item["num_sta"],
        item["vo_msdu_bytes"],
        pedca=item["mode"] in ("ds", "pedca"),
        seed=item["seed"],
        sim_time_us=sim_time_us,
        bandwidth_mhz=item["bandwidth_mhz"],
        qsrc_threshold=item["qsrc_threshold"],
        enforce_psrc_limit=item["enforce_psrc_limit"],
    )


# ======================================================================
# 행 만들기
# ======================================================================
def _row(item: dict, sim_time_us: int, result) -> dict:
    """실행 하나를 CSV 한 행으로.

    지연은 전부 **us**로 싣는다 (표에서만 ms로 바꾼다 — 원문 표가 ms다).

    BE TXOP을 AP와 STA로 나누는 근거: 이 프리셋에서 AP는 다운링크 BE만,
    비-VO STA는 업링크 BE만 갖는다 (`full_buffer_on_vo_stas=False`이므로 VO STA는
    BE를 아예 받지 않는다). 따라서 `StaStats.edca_txops`(AC 무관 집계)가 역할별로
    곧 BE TXOP 수다. VO STA의 `edca_txops`는 AC_VO의 것이라 여기 섞지 않는다.
    """
    cfg = _config(item, sim_time_us)
    bss = cfg.resolve_bss()[0]
    vo_ids = list(bss.vo_station_ids())
    kpi = worst_sta_p95(result, vo_ids)
    summary = result.summary()

    by_id = {s.sta_id: s for s in result.sta_stats}
    ap = by_id[bss.ap_id]
    non_vo_ids = list(bss.non_vo_station_ids())
    be_txops_ap = ap.edca_txops
    be_txops_sta = sum(by_id[i].edca_txops for i in non_vo_ids)
    be_txops_total = be_txops_ap + be_txops_sta

    pooled = pooled_vo_latencies(result)
    row = dict(item)
    row.update(
        {
            "num_vo": bss.num_vo,
            "num_pedca": bss.num_pedca,
            "sim_time_us": sim_time_us,
            # ---- KPI: 합산 분포 (0467r1 대조) ----
            "vo_pooled_mean_us": round(statistics.mean(pooled), 1) if pooled else float("nan"),
            "vo_pooled_p90_us": round(aggregate_vo_latency_percentile(result, 90), 1),
            "vo_pooled_p95_us": round(aggregate_vo_latency_percentile(result, 95), 1),
            "vo_pooled_p99_us": round(aggregate_vo_latency_percentile(result, 99), 1),
            "vo_success_total": len(pooled),
            # ---- KPI: 최악 STA (§10.2 결정 9) ----
            "worst_p95_us": round(kpi["worst_p95_us"], 1),
            "worst_sta_id": kpi["worst_sta_id"],
            # ---- 관측 ----
            "ds_transmitted": summary["ds_transmitted"],
            "pedca_txops": summary["pedca_txops"],
            "edca_txops": summary["edca_txops"],
            "be_txops_ap": be_txops_ap,
            "be_txops_sta": be_txops_sta,
            "ap_txop_share": round(be_txops_ap / be_txops_total, 4) if be_txops_total else float("nan"),
            "be_success_ap": ap.success_count("BE"),
            "be_success_sta": sum(by_id[i].success_count("BE") for i in non_vo_ids),
            "collision_rate": round(summary["collision_rate"], 4),
            # BA 하에서는 retry-limit 폐기가 없다 (§10.23.2.12.1 ¶1) — VO는 0이어야
            # 하고, BE(비-BA)의 폐기는 여기 섞여 들어온다.
            "dropped": sum(sum(s.dropped.values()) for s in result.sta_stats),
            # lifetime = 실행 길이이므로 만료도 없어야 한다 (사실상 무한 큐).
            "lifetime_dropped": summary["lifetime_dropped"],
            # ---- 설정 지문 (config_summary에서 그대로 — 0932 CSV와 같은 규약) ----
            "cfg_txop_limit_random": summary["txop_limit_random"][0],
            "cfg_ap_edca": summary["ap_edca"][0],
            "cfg_ap_edca_cwmax_be": summary["ap_edca_params"][0]["cwmax"]["BE"],
            "cfg_ap_txop_limit_random": summary["ap_edca_params"][0]["txop_limit_random"],
            "cfg_full_buffer_acs": summary["full_buffer_acs"][0],
            "cfg_full_buffer_with_flows": summary["full_buffer_with_flows"][0],
            "cfg_full_buffer_on_vo_stas": summary["full_buffer_on_vo_stas"][0],
            "cfg_downlink_full_buffer_acs": summary["downlink_full_buffer_acs"][0],
            "cfg_num_vo_flows": summary["num_vo_flows"][0],
            "cfg_block_ack_acs": summary["block_ack_acs"][0],
            "cfg_phy_model": summary["phy_model"],
            # PSRC 상한은 위 시나리오 열 `enforce_psrc_limit` 하나로 족하다 —
            # `config_summary()["pedca_enforce_psrc_limit"]`가 같은 값을 싣게 되어
            # (형제 스위치 둘과 같은 BSS별 리스트) 되읽기 열이 중복이 됐다.
            # 프리셋이 그 값을 실제로 싣는지는 tests/test_main_1144.py가 고정한다.
            "cfg_psrc_threshold": bss.pedca.psrc_threshold,
        }
    )
    return row


def _agg(values: list[float]) -> tuple[float, float, float]:
    """(mean, min, max). NaN이 하나라도 있으면 mean도 NaN이다 (0932와 같은 규약)."""
    if not values or any(math.isnan(v) for v in values):
        return float("nan"), float("nan"), float("nan")
    return statistics.mean(values), min(values), max(values)


def _pick(rows: list[dict], key: str, **match) -> list[float]:
    return [
        r[key] for r in rows if all(r[k] == v for k, v in match.items())
    ]


def _mean(rows: list[dict], key: str, **match) -> float:
    sel = _pick(rows, key, **match)
    return statistics.mean(sel) if sel else float("nan")


# ======================================================================
# 표 — 교정
# ======================================================================
def _print_calibrate_table(rows: list[dict], seeds: list[int]) -> None:
    """0467r1 슬라이드 7과의 대조. 단위는 **ms** (원문 표 그대로).

    PSRC 변형을 헤더에 적는다 — 두 표(상한 1 / 무제한)가 파일로만 구분되면
    나중에 어느 쪽 숫자인지 말할 수 없게 된다 (§10.5, §9.6).
    """
    psrc = (
        "PSRC 1 (D2.0 Table 37-1)"
        if all(r["enforce_psrc_limit"] for r in rows)
        else "PSRC 무제한 (HiP-EDCA 원안, 표준 밖)"
    )
    print(
        f"\n### 교정 — 11-24/0467r1 슬라이드 7 대조 "
        f"(1 BSS, LL {CALIBRATE_MSDU_BYTES} B, {CALIBRATE_BANDWIDTH_MHZ} MHz, "
        f"QSRC {CALIBRATE_QSRC_THRESHOLD}, {psrc}), seed {seeds}"
    )
    print(
        "합산 ULL 지연 (ms, 선형 보간 분위수). "
        "Δ% = (ours − ref) / ref × 100. ref = 원문 값."
    )
    head = (
        f"{'STA/ULL':>8s} {'stat':>5s} | {'ours VO':>8s} {'[min-max]':>17s} "
        f"{'ref VO':>7s} {'Δ%':>8s} | {'ours DS':>8s} {'[min-max]':>17s} "
        f"{'ref DS':>7s} {'Δ%':>8s}"
    )
    print(head)
    print("-" * len(head))
    stas = sorted({r["num_sta"] for r in rows})
    for num_sta in stas:
        ref = intel_0467_reference_row(num_sta)
        num_vo = next(r["num_vo"] for r in rows if r["num_sta"] == num_sta)
        for stat in INTEL_0467_STATS:
            col = f"vo_pooled_{stat}_us"
            vo = _agg(_pick(rows, col, num_sta=num_sta, mode="vo"))
            ds = _agg(_pick(rows, col, num_sta=num_sta, mode="ds"))
            ref_vo, ref_ds = ref[stat]
            print(
                f"{f'{num_sta}/{num_vo}':>8s} {stat:>5s} | "
                f"{vo[0] / 1e3:8.2f} [{vo[1] / 1e3:7.2f}-{vo[2] / 1e3:7.2f}] "
                f"{ref_vo:7.2f} {_delta(vo[0] / 1e3, ref_vo):8.1f} | "
                f"{ds[0] / 1e3:8.2f} [{ds[1] / 1e3:7.2f}-{ds[2] / 1e3:7.2f}] "
                f"{ref_ds:7.2f} {_delta(ds[0] / 1e3, ref_ds):8.1f}"
            )


def _delta(ours: float, ref: float) -> float:
    if not ref or math.isnan(ours):
        return float("nan")
    return (ours - ref) / ref * 100.0


# ======================================================================
# 표 — 본실험
# ======================================================================
def _print_main_table(rows: list[dict], seeds: list[int]) -> None:
    print(
        f"\n### 본실험 — VO 지연 (ms), {MAIN_BANDWIDTH_MHZ} MHz, "
        f"QSRC {MAIN_QSRC_THRESHOLD}, seed {seeds}"
    )
    print(
        "worst = VO STA 중 최악의 p95 (§10.2 결정 9), pooled = ULL 전체 합산 p95. "
        "Δ% = (EDCA − P-EDCA) / EDCA × 100."
    )
    head = (
        f"{'STA/ULL':>8s} {'MSDU':>6s} | {'worst EDCA':>10s} {'[min-max]':>17s} "
        f"{'worst PEDCA':>11s} {'[min-max]':>17s} {'Δ%':>7s} | "
        f"{'pool EDCA':>9s} {'pool PEDCA':>10s} {'Δ%':>7s}"
    )
    print(head)
    print("-" * len(head))
    for num_sta in sorted({r["num_sta"] for r in rows}):
        num_vo = next(r["num_vo"] for r in rows if r["num_sta"] == num_sta)
        for msdu in sorted({r["vo_msdu_bytes"] for r in rows}):
            sel = dict(num_sta=num_sta, vo_msdu_bytes=msdu)
            w_e = _agg(_pick(rows, "worst_p95_us", mode="edca", **sel))
            w_p = _agg(_pick(rows, "worst_p95_us", mode="pedca", **sel))
            p_e = _agg(_pick(rows, "vo_pooled_p95_us", mode="edca", **sel))
            p_p = _agg(_pick(rows, "vo_pooled_p95_us", mode="pedca", **sel))
            print(
                f"{f'{num_sta}/{num_vo}':>8s} {msdu:>6d} | "
                f"{w_e[0] / 1e3:10.2f} [{w_e[1] / 1e3:7.2f}-{w_e[2] / 1e3:7.2f}] "
                f"{w_p[0] / 1e3:11.2f} [{w_p[1] / 1e3:7.2f}-{w_p[2] / 1e3:7.2f}] "
                f"{reduction_pct(w_e[0], w_p[0]):7.1f} | "
                f"{p_e[0] / 1e3:9.2f} {p_p[0] / 1e3:10.2f} "
                f"{reduction_pct(p_e[0], p_p[0]):7.1f}"
            )


# ======================================================================
# 표 — 관측 (두 모드 공통)
# ======================================================================
def _print_observations(rows: list[dict], modes: tuple[str, ...]) -> None:
    """곡선만으로는 안 보이는 것 — 누가 매체를 쓰고 있는가.

    `AP 몫`은 BE TXOP 중 AP의 비율이다. `ap_edca`(CW 15/63)가 없으면 이 값이
    1 % 근처로 내려가고 "양방향 full buffer"가 이름만 남는다 (GUIDE 5c절).
    """
    print("\n### 관측 (seed 평균)")
    head = (
        f"{'STA/ULL':>8s} {'MSDU':>6s} {'mode':>6s} | {'VO 성공':>8s} "
        f"{'DS-CTS':>7s} {'P-EDCA TXOP':>11s} {'EDCA TXOP':>10s} | "
        f"{'BE TXOP AP':>10s} {'BE TXOP STA':>11s} {'AP 몫':>6s} | "
        f"{'충돌률':>7s} {'폐기':>7s} {'lifetime':>8s}"
    )
    print(head)
    print("-" * len(head))
    for num_sta in sorted({r["num_sta"] for r in rows}):
        num_vo = next(r["num_vo"] for r in rows if r["num_sta"] == num_sta)
        for msdu in sorted({r["vo_msdu_bytes"] for r in rows}):
            for mode in modes:
                sel = dict(num_sta=num_sta, vo_msdu_bytes=msdu, mode=mode)
                if not _pick(rows, "seed", **sel):
                    continue
                m = lambda k: _mean(rows, k, **sel)  # noqa: E731
                print(
                    f"{f'{num_sta}/{num_vo}':>8s} {msdu:>6d} {mode:>6s} | "
                    f"{m('vo_success_total'):8.0f} {m('ds_transmitted'):7.0f} "
                    f"{m('pedca_txops'):11.0f} {m('edca_txops'):10.0f} | "
                    f"{m('be_txops_ap'):10.0f} {m('be_txops_sta'):11.0f} "
                    f"{m('ap_txop_share'):6.3f} | "
                    f"{m('collision_rate'):7.3f} {m('dropped'):7.0f} "
                    f"{m('lifetime_dropped'):8.0f}"
                )


# ======================================================================
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--mode", choices=("calibrate", "main"), default="main",
        help="calibrate = 0467r1 대조(20 MHz, QSRC 1), main = 우리 설정(80 MHz, QSRC 2)",
    )
    parser.add_argument(
        "--psrc-unlimited", action="store_true",
        help="교정 전용 — PSRC 상한을 끈다(HiP-EDCA 원안, §10.5 교정 주의). "
             "표준 밖 구성이므로 본실험 격자에서는 쓸 수 없다",
    )
    parser.add_argument("--sim-time-s", type=float, default=5.0)
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument(
        "--smoke", action="store_true",
        help="0.05 s x seed 1 에 축을 줄여 배선만 점검한다 (결과는 의미 없다)",
    )
    parser.add_argument("--jobs", type=int, default=None)
    parser.add_argument(
        "--out", default=None,
        help="CSV 경로. 기본은 experiments/main_1144_<mode>.csv",
    )
    args = parser.parse_args(argv)

    if args.psrc_unlimited and args.mode != "calibrate":
        # 조용히 무시하면 본실험 격자가 §10.2 결정 6(표준 준수)을 벗어난 채로
        # 돌아가고, 그 사실이 표 제목에만 남는다. 설정 시점에 막는다.
        parser.error(
            "--psrc-unlimited 는 --mode calibrate 전용이다 (§10.5의 교정 변형). "
            "본실험 격자는 D2.0 Table 37-1의 PSRC 1이 기본이다 (§10.2 결정 6)."
        )

    if args.smoke:
        sim_time_us, seeds = 50_000, [1]
    else:
        sim_time_us = int(round(args.sim_time_s * 1e6))
        seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    # 두 PSRC 변형이 같은 파일을 덮어쓰면 안 된다 — 이름으로 구분한다.
    suffix = "_psrc_unlimited" if args.psrc_unlimited else ""
    out = Path(
        args.out
        if args.out
        else Path(__file__).with_name(f"main_1144_{args.mode}{suffix}.csv")
    )
    plan = _plan(args.mode, seeds, args.smoke, args.psrc_unlimited)
    print(
        f"{len(plan)}회 실행 — mode={args.mode}, {sim_time_us / 1e6:g} s, "
        f"seed {seeds}, PSRC {'무제한' if args.psrc_unlimited else '1'}",
        file=sys.stderr,
    )

    started = time.time()
    results = run_many(
        [_config(item, sim_time_us) for item in plan],
        jobs=args.jobs,
        on_result=lambda d, t, c, r: print(
            f"  [{d:3d}/{t}] {time.time() - started:6.0f}s", file=sys.stderr
        ),
    )
    elapsed = time.time() - started

    rows = [_row(item, sim_time_us, res) for item, res in zip(plan, results)]

    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    if args.mode == "calibrate":
        _print_calibrate_table(rows, seeds)
        _print_observations(rows, CALIBRATE_MODES)
    else:
        _print_main_table(rows, seeds)
        _print_observations(rows, MAIN_MODES)

    print(
        f"\n실행 시간 {elapsed / 60:.1f}분 ({len(plan)}회, "
        f"{elapsed / len(plan):.1f}s/회). CSV: {out}"
    )
    print(
        "판정은 여기서 하지 않는다 — 가정 표(pedca_sim/scenarios.py 독스트링)와 "
        "docs/DESIGN-traffic.md §10을 함께 보고 해석할 것."
    )


if __name__ == "__main__":
    main()
