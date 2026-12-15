"""평가 하네스 스모크 — S1(1144r1 본실험 설정) 또는 S2(STA 수 8 → 16 → 8) × P0·P1 × seed.

## 무엇을 보는가

하네스의 배선 점검이다. **판정하지 않는다.** 기본 구성:

  시나리오 : S1 STA 8·16 (`harness.s1_intel`, VO MSDU 160 B, 80 MHz, QSRC 2), warm-up 1창
  정책     : P0 = 기본값 그대로 (`DefaultPolicy`)
             P1-psrc4 = PSRC threshold 4로 고정 (`FixedParamsPolicy`) — Table 37-1 기본 1
  seed     : 1, 2, 3 (paired — 같은 seed면 트래픽 도착이 같다)
  창·길이  : 1 s 창(DECISIONS.md 결정 6), 5 s 에피소드

P1은 **두 번째 창부터** 적용된다 — env는 첫 창을 기본값으로 돌린 뒤 첫 관측을 준다
(docs/DESIGN-harness.md "첫 창의 한계"). 그래서 KPI는 **warm-up 1창을 뺀 구간**
(S1은 `steady`)으로 요약한다(결정 12(a)) — 첫 창은 두 정책이 같다.

`--s2`: S2(`harness.s2_intel`, 16대 설정 + 트래픽 활성 구간, 구간 `p1-n8`·`p2-n16`·`p3-n8`,
구간당 `--phase-s` 초)를 seed 1·2로 돌리고 **구간별** 표를 낸다. 구간 KPI의 모집단은 그
구간의 활성 VO다(쉬는 STA는 빠진다).

## 실행

    python3 experiments/harness_smoke.py                       # S1 기본 (약 2분, 12코어 이상)
    python3 experiments/harness_smoke.py --workers 4 --episode-s 2 --window-ms 500
    python3 experiments/harness_smoke.py --s2                  # S2 18 s × P0·P1 × seed 1·2
    python3 experiments/harness_smoke.py --s2 --s2-stas 4,8,4 --phase-s 1   # 작은 S2

결과는 `experiments/results/harness_smoke/`(S2는 `harness_smoke_s2/`)에 쓴다 — `episodes.csv`(에피소드당 한 행),
`phases.csv`(에피소드 × 구간), `episodes.jsonl`(에피소드당 한 줄, 설정 요약·정책 메타까지),
`decisions/*.jsonl`(창마다 결정 로그 한 줄). 다시 돌리면 덮어쓴다. CSV·JSONL은 git에 넣지
않는다(.gitignore).
"""

from __future__ import annotations

import argparse
import functools
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim.agent import ParamAction  # noqa: E402
from pedca_sim.harness import (  # noqa: E402
    DefaultPolicy,
    FixedParamsPolicy,
    PolicySpec,
    ScenarioSpec,
    paired,
    run_matrix,
    s1_intel,
    s2_intel,
    summarize,
    summary_table,
)

#: KPI 요약에서 뺄 처음 창 수 (결정 12(a) — 창 0은 어떤 정책이든 기본값으로 돈다).
WARMUP_WINDOWS = 1

#: 지연 KPI를 표에서 ms로 보이기 위한 배율 (CSV는 us 그대로).
_US_TO_MS = 1e-3

#: 요약 표에 싣는 KPI — (이름, 배율, 표 제목).
_SUMMARY_METRICS = (
    ("worst_vo_p95_us", _US_TO_MS, "최악 VO STA p95 (ms) — 주 지표"),
    ("worst_vo_p99_us", _US_TO_MS, "최악 VO STA p99 (ms)"),
    ("pooled_vo_p95_us", _US_TO_MS, "합산 VO p95 (ms)"),
    ("vo_samples", 1.0, "VO 표본 수 (구간, 모집단 VO STA)"),
)

#: paired 표에 싣는 KPI.
_PAIRED_METRICS = (
    ("worst_vo_p95_us", _US_TO_MS, "최악 VO STA p95 (ms)"),
    ("worst_vo_p99_us", _US_TO_MS, "최악 VO STA p99 (ms)"),
    ("pooled_vo_p95_us", _US_TO_MS, "합산 VO p95 (ms)"),
    ("ds_transmitted", 1.0, "DS-CTS 송신 수"),
    ("pedca_txops", 1.0, "P-EDCA TXOP 수"),
    ("be_txops", 1.0, "BE TXOP 수 (AP + 비-VO STA)"),
    ("ap_txop_share", 1.0, "AP의 BE TXOP 몫"),
)


def _policies() -> list[PolicySpec]:
    return [
        PolicySpec("P0", DefaultPolicy),
        PolicySpec(
            "P1-psrc4",
            functools.partial(
                FixedParamsPolicy, ParamAction(pedca={"psrc_threshold": 4})
            ),
        ),
    ]


def _scenarios(args) -> list[ScenarioSpec]:
    """S1(STA 수마다 하나) 또는 S2 하나 — 둘 다 warm-up 1창(`WARMUP_WINDOWS`)."""
    window_us = int(round(args.window_ms * 1e3))
    if args.s2:
        phase_us = int(round(args.phase_s * 1e6))
        counts = [int(n) for n in args.s2_stas.split(",") if n.strip()]
        return [s2_intel(tuple((n, phase_us) for n in counts), window_us=window_us,
                         warmup_windows=WARMUP_WINDOWS)]
    episode_us = int(round(args.episode_s * 1e6))
    stas = [int(n) for n in args.stas.split(",") if n.strip()]
    return [s1_intel(n, episode_us=episode_us, window_us=window_us,
                     warmup_windows=WARMUP_WINDOWS) for n in stas]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--workers", type=int, default=None,
                        help="프로세스 수 (기본: CPU 코어 수)")
    parser.add_argument("--episode-s", type=float, default=5.0, help="S1 에피소드 길이 (s)")
    parser.add_argument("--window-ms", type=float, default=1000.0, help="결정 간격 (ms)")
    parser.add_argument("--seeds", default=None,
                        help="쉼표 구분 (기본 S1 1,2,3 / S2 1,2)")
    parser.add_argument("--stas", default="8,16", help="S1의 STA 수 (쉼표 구분)")
    parser.add_argument("--s2", action="store_true",
                        help="S2(STA 수 변화) 스모크 — 구간별 표")
    parser.add_argument("--s2-stas", default="8,16,8",
                        help="S2 구간별 활성 STA 수 (쉼표 구분, 기본 8,16,8)")
    parser.add_argument("--phase-s", type=float, default=6.0, help="S2 구간 길이 (s)")
    parser.add_argument(
        "--out", default=None,
        help="결과 디렉터리 (기본 experiments/results/harness_smoke[_s2])",
    )
    args = parser.parse_args(argv)

    window_us = int(round(args.window_ms * 1e3))
    seeds = [int(s) for s in (args.seeds or ("1,2" if args.s2 else "1,2,3")).split(",")
             if s.strip()]
    out = Path(args.out) if args.out else (
        Path(__file__).resolve().parent / "results"
        / ("harness_smoke_s2" if args.s2 else "harness_smoke")
    )

    scenarios = _scenarios(args)
    episode_us = scenarios[0].build(seeds[0]).sim_time
    policies = _policies()
    total = len(scenarios) * len(policies) * len(seeds)
    print(
        f"{total}회 — 시나리오 {[s.name for s in scenarios]}, 정책 {[p.name for p in policies]}, "
        f"seed {seeds}, 에피소드 {episode_us / 1e6:g} s, 창 {window_us / 1e3:g} ms",
        file=sys.stderr,
    )

    started = time.time()
    results = run_matrix(
        scenarios,
        policies,
        seeds,
        workers=args.workers,
        out_dir=out,
        overwrite=True,
        on_result=lambda done, n, ep: print(
            f"  [{done:3d}/{n}] {time.time() - started:6.0f}s  "
            f"{ep.scenario} {ep.policy} seed {ep.seed}  ({ep.wall_s:.0f} s)",
            file=sys.stderr,
        ),
    )
    elapsed = time.time() - started

    # 구간(phase)별로 요약한다 — warm-up 창은 어느 구간에도 들지 않는다(결정 12(a)).
    # S1은 구간이 `steady` 하나, S2는 STA 수가 일정한 구간마다 하나.
    labels = [p.label for p in scenarios[0].phases]
    for label in labels:
        for metric, scale, title in _SUMMARY_METRICS:
            print()
            print(summary_table(
                summarize(results, metric, phase=label, scale=scale),
                title=f"[{label}] {title}",
            ))
        for metric, scale, title in _PAIRED_METRICS:
            print()
            print(summary_table(
                paired(results, metric, "P0", phase=label, scale=scale),
                title=f"[{label}] paired: {title} — P1 − P0 (음수 = P1이 작다)",
                digits=3 if metric == "ap_txop_share" else 2,
            ))

    if len(labels) > 1:
        # 구간이 여럿이면(S2) 에피소드별 한눈 표 — 구간마다 최악 VO p95 (ms)와 VO 표본 수.
        print()
        print("### 구간별 최악 VO STA p95 (ms) [VO 표본 수] — 에피소드별")
        print()
        print("| scenario | policy | seed | " + " | ".join(labels) + " |")
        print("|---|---|---:|" + "---:|" * len(labels))
        for ep in results:
            cells = []
            for label in labels:
                kpi = ep.phase_kpi[label]
                p95 = kpi["worst_vo_p95_us"]
                cells.append(f"{p95 * _US_TO_MS:.2f} [{kpi['vo_samples']}]")
            print(f"| {ep.scenario} | {ep.policy} | {ep.seed} | " + " | ".join(cells) + " |")

    rejections = sum(ep.kpi["rejections"] for ep in results)
    applied = sum(ep.kpi["actions_applied"] for ep in results)
    decision_max = max(ep.kpi["decision_ms_max"] for ep in results)
    episode_wall = [ep.wall_s for ep in results]
    print()
    print(
        f"결정 {sum(ep.kpi['decisions'] for ep in results)}회, 적용 {applied}회, "
        f"거부 {rejections}회, 결정 지연 최대 {decision_max:.3f} ms"
    )
    print(
        f"벽시계 {elapsed / 60:.1f}분 ({total}회, 에피소드 평균 "
        f"{sum(episode_wall) / len(episode_wall):.0f} s, 최대 {max(episode_wall):.0f} s). "
        f"결과: {out}"
    )
    print("판정은 여기서 하지 않는다 — 배선 점검용 스모크다.")


if __name__ == "__main__":
    main()
