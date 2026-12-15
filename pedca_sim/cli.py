"""커맨드라인 실행기.

사용 예:
  # 단일 실행
  python -m pedca_sim --num-sta 20 --agile-mode high --seed 1

  # 논문 스타일 스윕 (STA 수 x 모드 x 반복) -> CSV
  python -m pedca_sim sweep --sta-counts 10,20,30,40 --modes off,high --iterations 5 \\
      --out results.csv

  # 에이전트 에피소드
  python -m pedca_sim agent --policy tabular-q --window-us 100000
"""

from __future__ import annotations

import argparse
import csv
import math
import json
import sys
from dataclasses import replace

from .config import (
    AgileMode,
    BssConfig,
    EdcaConfig,
    IcrMode,
    PedcaConfig,
    PhyModel,
    SimConfig,
    TopologyConfig,
    TrafficConfig,
    apply_paper_timing,
    paper_compat_pedca,
)
from .runner import default_jobs, run_many
from .simulator import Simulator


def _build_pedca(args) -> PedcaConfig:
    pedca = paper_compat_pedca() if args.paper_model else PedcaConfig()
    pedca.icr_mode = IcrMode(args.icr_mode)
    pedca.enabled = not args.no_pedca
    if args.pedca_timer is not None:
        pedca.ds_suppression_timer = args.pedca_timer
    return pedca


def build_config(args) -> SimConfig:
    phy_model = PhyModel(args.phy_model)
    topology = TopologyConfig()
    placement = None
    if phy_model is not PhyModel.IDEAL:
        from .placement import GridSites, SingleSite, UniformDisk

        placement = UniformDisk(cell_radius_m=args.cell_radius)
        topology = TopologyConfig(
            site_layout=(
                SingleSite() if args.num_bss <= 1
                else GridSites(columns=math.ceil(math.sqrt(args.num_bss)),
                               spacing_m=args.ap_spacing)
            )
        )

    common = dict(
        sim_time=args.sim_time,
        num_hidden=args.num_hidden,
        seed=args.seed,
        phy_model=phy_model,
        topology=topology,
        agile_mode=AgileMode(args.agile_mode),
        # AGILE LOW 모드는 표준 범위를 벗어나므로 strict 검사를 끈다.
        strict_standard=False,
    )
    if args.num_bss <= 1:
        cfg = SimConfig(
            num_sta=args.num_sta, num_vo=args.num_vo, num_pedca=args.num_pedca,
            pedca=_build_pedca(args), **common,
        )
        if placement is not None:
            cfg.resolve_bss()  # 축약형 검증
            cfg.bss = [
                BssConfig(
                    num_sta=args.num_sta, num_vo=args.num_vo, num_pedca=args.num_pedca,
                    edca=cfg.edca, pedca=cfg.pedca, traffic=cfg.traffic,
                    agile_mode=cfg.agile_mode, placement=placement,
                )
            ]
            cfg.bss[0].bss_id = 0
        return _paper_timing_if_asked(cfg, args)

    # BSS마다 자기 dataclass를 갖게 한다. 공유하면 한 BSS의 AIFSN 변경이 전부에 반영된다.
    # 통계는 BSS 0에서만 뽑는다 — 가장자리 BSS는 이웃 수가 달라 간섭 조건이 다르다
    # (docs/DESIGN-phy-topology.md 1.0.1절).
    cfg = SimConfig(
        bss=[
            BssConfig(
                num_sta=args.num_sta, num_vo=args.num_vo, num_pedca=args.num_pedca,
                edca=EdcaConfig(), pedca=_build_pedca(args), traffic=TrafficConfig(),
                agile_mode=AgileMode(args.agile_mode),
                measured=(i == 0), placement=placement,
            )
            for i in range(args.num_bss)
        ],
        **common,
    )
    return _paper_timing_if_asked(cfg, args)


def _paper_timing_if_asked(cfg: SimConfig, args) -> SimConfig:
    """`--paper-model`이면 두 논문의 타이밍·PPDU 식도 함께 쓴다 (`apply_paper_timing`).

    논문 재현 경로는 P-EDCA 모델만이 아니라 타이밍(aSIFSTime 13 µs 등)과 PPDU 길이 식까지 옛 것을
    **명시적으로** 받아야 발표된 결과가 나온다(결정 126, 127 — 기본은 표준 타이밍).
    """
    if args.paper_model:
        apply_paper_timing(cfg)
    return cfg


def add_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--sim-time", type=int, default=5_000_000, help="시뮬레이션 시간 (us)")
    p.add_argument("--num-sta", type=int, default=10)
    p.add_argument("--num-vo", type=int, default=4)
    p.add_argument("--num-pedca", type=int, default=2)
    p.add_argument("--num-hidden", type=int, default=0,
                   help="히든 노드 수 (phy_model=ideal 전용). simple에서는 배치에서 유도된다")
    p.add_argument(
        "--phy-model", choices=[m.value for m in PhyModel], default=PhyModel.IDEAL.value,
        help="ideal: 전원 상호 가청 (발표 논문의 가정) / "
             "simple: 좌표+경로손실로 CCA-PD/ED 센싱 유도",
    )
    p.add_argument("--ap-spacing", type=float, default=20.0,
                   help="simple + --num-bss>1 에서 AP 간 거리 (m)")
    p.add_argument("--cell-radius", type=float, default=5.0,
                   help="simple 에서 BSS 셀 반경 (m)")
    p.add_argument(
        "--num-bss", type=int, default=1,
        help="BSS 수. 2 이상이면 같은 설정을 복제하고 BSS 0만 통계 대상으로 둔다 "
             "(가장자리 BSS는 이웃 수가 달라 조건이 다르다). BSS마다 다른 설정을 "
             "주려면 Python API로 SimConfig(bss=[BssConfig(...), ...]) 를 쓸 것.",
    )
    p.add_argument("--seed", type=int, default=None)
    p.add_argument(
        "--agile-mode", choices=[m.value for m in AgileMode], default=AgileMode.OFF.value
    )
    p.add_argument(
        "--icr-mode", type=int, choices=[int(m) for m in IcrMode], default=0,
        help="내부 충돌 해소: 0=P-EDCA 우선(표준), 1=EDCAF 우선, 2/3=+DS 억제 타이머",
    )
    p.add_argument("--no-pedca", action="store_true", help="P-EDCA 비활성화 (순수 EDCA)")
    p.add_argument("--pedca-timer", type=int, default=None, help="DS 억제 타이머 (us)")
    p.add_argument(
        "--paper-model", action="store_true",
        help="D2.0 대신 AGILE/GLOBECOM 논문의 P-EDCA 모델 사용 (QSRC 게이트/DSr 없음). "
             "타이밍(aSIFSTime 13 µs 등)과 HE SU PPDU 옛 길이 식도 논문 것으로 바꾼다",
    )


def cmd_run(args) -> int:
    cfg = build_config(args)
    result = Simulator(cfg).run()
    summary = result.summary()
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
        return 0

    # 축약형 필드(cfg.num_sta 등)는 --num-bss로 BSS를 직접 구성하면 갱신되지 않는다.
    # 실제로 만들어진 BSS에서 읽는다.
    bss = cfg.resolve_bss()
    head = " + ".join(
        f"{b.num_sta} STA({b.num_vo} VO, {b.num_pedca} P-EDCA)"
        f"{'' if b.measured else '*'}"
        for b in bss
    )
    print(f"=== P-EDCA-SIM V2 | BSS {len(bss)}개 | {head} "
          f"| AGILE={cfg.agile_mode.value} ===")
    if len(bss) > 1:
        print(f"  (* = 통계 제외. 측정 대상 BSS: {summary['measured_bss']})")
    print(f"AIFSN         : {summary['aifsn'][0]}  P-EDCA={summary['pedca_aifsn'][0]}"
          f"{'  (BSS 0 기준)' if len(bss) > 1 else ''}")
    print(f"AC_VO 성공     : {summary['vo_success']} 프레임")
    print(f"평균 지연      : {summary['vo_mean_latency_us']:.0f} us "
          f"(P-EDCA {summary['vo_mean_latency_pedca_us']:.0f} / "
          f"legacy {summary['vo_mean_latency_legacy_us']:.0f})")
    pct = summary["vo_percentiles_us"]
    print("지연 백분위    : " + "  ".join(f"{k}%={v:.0f}us" for k, v in pct.items()))
    print(f"Jain fairness : {summary['vo_fairness']:.4f}")
    print(f"충돌률        : {summary['collision_rate']:.4f}")
    print(f"드롭률 VO/BE  : {summary['vo_drop_rate']:.4f} / {summary['be_drop_rate']:.4f}")
    print(f"DS-CTS 전송   : {summary['ds_transmitted']}  "
          f"(P-EDCA TXOP {summary['pedca_txops']} / EDCA TXOP {summary['edca_txops']})")
    return 0


def cmd_sweep(args) -> int:
    sta_counts = [int(x) for x in args.sta_counts.split(",")]
    modes = [AgileMode(x.strip()) for x in args.modes.split(",")]

    # 실행 설정을 먼저 전부 만든다. 서로 독립이므로 병렬로 돌릴 수 있다
    # (pedca_sim/runner.py 참조). 결과는 입력 순서로 돌아온다.
    plan: list[tuple[int, AgileMode, int]] = []
    configs: list[SimConfig] = []
    for n in sta_counts:
        for mode in modes:
            for it in range(args.iterations):
                cfg = build_config(args)
                # 논문 설정: VO는 전체의 20%, 그중 절반이 P-EDCA
                num_vo = max(1, round(n * args.vo_ratio))
                cfg = replace(
                    cfg, num_sta=n, num_vo=num_vo,
                    num_pedca=max(0, num_vo // 2),
                    seed=(args.seed or 0) + it, agile_mode=mode,
                )
                cfg.apply_agile_mode()
                plan.append((n, mode, it))
                configs.append(cfg)

    jobs = default_jobs() if args.jobs is None else args.jobs
    jobs = min(max(1, jobs), len(configs))
    print(f"{len(configs)}개 실행 / 프로세스 {jobs}개", file=sys.stderr)

    def progress(done, total, cfg, res):
        s = res.summary()
        print(f"  [{done:3d}/{total}] {cfg.num_sta:3d} STA / "
              f"{cfg.agile_mode.value:5s} / seed {cfg.seed} "
              f"mean={s['vo_mean_latency_us']:8.0f}us  "
              f"p95={s['vo_percentiles_us'][95]:8.0f}us", file=sys.stderr)

    results = run_many(configs, jobs=jobs, on_result=progress)

    rows = []
    for (n, mode, it), res in zip(plan, results):
        s = res.summary()
        pct = s["vo_percentiles_us"]
        rows.append({
            "num_sta": n, "agile_mode": mode.value, "iteration": it,
            "mean_latency_us": s["vo_mean_latency_us"],
            "mean_latency_pedca_us": s["vo_mean_latency_pedca_us"],
            "mean_latency_legacy_us": s["vo_mean_latency_legacy_us"],
            "p90_us": pct[90], "p95_us": pct[95],
            "p99_us": pct[99], "p999_us": pct[99.9],
            "fairness": s["vo_fairness"],
            "collision_rate": s["collision_rate"],
            "vo_drop_rate": s["vo_drop_rate"],
            "vo_success": s["vo_success"],
        })

    if args.out:
        with open(args.out, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"{len(rows)}개 결과를 {args.out}에 저장했다.")
    else:
        print(json.dumps(rows, indent=2, default=str))
    return 0


def cmd_agent(args) -> int:
    from .agent import (
        PedcaEnv, RandomPolicy, StaticPolicy, TabularQPolicy, ThresholdPolicy,
        Action, run_episode,
    )

    cfg = build_config(args)
    env = PedcaEnv(cfg, window_us=args.window_us, tail_percentile=args.tail_percentile)
    policies = {
        "static-edca": lambda: StaticPolicy(Action.EDCA),
        "static-high": lambda: StaticPolicy(Action.HIGH),
        "static-low": lambda: StaticPolicy(Action.LOW),
        "random": lambda: RandomPolicy(seed=args.seed),
        "threshold": ThresholdPolicy,
        "tabular-q": lambda: TabularQPolicy(seed=args.seed),
    }
    policy = policies[args.policy]()

    total, history = run_episode(env, policy)
    print(f"=== policy={args.policy}  windows={len(history)}  "
          f"total reward={total:.3f}  mean={total/max(len(history),1):.3f} ===")
    for h in history:
        print(f"  w{h['window']:<3d} {h['action']:<5s} r={h['reward']:+.3f}  "
              f"mean={h['mean_latency_us']:8.0f}us  tail={h['tail_latency_us']:8.0f}us  "
              f"coll={h['collision_rate']:.3f}")
    if args.out:
        with open(args.out, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(history[0].keys()))
            writer.writeheader()
            writer.writerows(history)
        print(f"기록을 {args.out}에 저장했다.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="pedca_sim", description="IEEE 802.11bn P-EDCA 시뮬레이터 V2"
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="단일 시뮬레이션 (기본)")
    add_common_args(p_run)
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_sweep = sub.add_parser("sweep", help="파라미터 스윕 -> CSV")
    add_common_args(p_sweep)
    p_sweep.add_argument("--sta-counts", default="10,15,20,25,30,35,40")
    p_sweep.add_argument("--modes", default="off,high")
    p_sweep.add_argument("--iterations", type=int, default=5)
    p_sweep.add_argument("--vo-ratio", type=float, default=0.2)
    p_sweep.add_argument("--out", default=None)
    p_sweep.add_argument(
        "-j", "--jobs", type=int, default=None,
        help="동시 실행 프로세스 수 (기본: CPU 코어 수, 1이면 순차)",
    )
    p_sweep.set_defaults(func=cmd_sweep)

    p_agent = sub.add_parser("agent", help="에이전트 에피소드 실행")
    add_common_args(p_agent)
    p_agent.add_argument(
        "--policy", default="tabular-q",
        choices=["static-edca", "static-high", "static-low", "random", "threshold", "tabular-q"],
    )
    p_agent.add_argument("--window-us", type=int, default=100_000)
    p_agent.add_argument("--tail-percentile", type=float, default=95.0)
    p_agent.add_argument("--out", default=None)
    p_agent.set_defaults(func=cmd_agent)

    # 서브커맨드 없이 호출하면 run으로 취급
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-"):
        argv = ["run"] + argv

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
