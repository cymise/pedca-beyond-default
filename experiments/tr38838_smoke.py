"""결정 71·102 1단계 — TR 38.838 Model 1 트래픽으로 에피소드 하나를 돌려 입력 기록·프레임 지표·벽시계를 확인한다(본 측정 아님).

무엇을 하나
-----------
P0(기본 설정, 행동 없음 — `DefaultPolicy`)으로 정적 조성 하나 또는 S3a·S3b 하나를 돌린다. 측정 경로는 S3 상한 기록과 같은 감쌈
(`cwds_screen._screen_build` — 채널 기록 켬)과 계측(`burst_spread_measure.instrument_events`)을 켜서 2단계 러너의 벽시계에 가깝게 한다.
그리고
  1. 실제 VO 큐 투입(성공 + 폐기 + 종료 큐)이 `tr38838_inputs.input_data`의 레코드와 **하나하나** 같은지(폐기가 없으면 FIFO 순서까지 —
     `s3_spread_measure._check_fifo`, 하네스 창별 원표본까지 맞댄다; 폐기가 있으면 다중집합 대조만 — `tr38838_metrics.frame_outcomes`),
  2. 프레임 지표(`tr38838_metrics.frame_metrics` — 프레임 완료 p95·PDB 만족률 정의안),
  3. 상식 점검 값(프레임당 평균 바이트·조각 수, STA당 제공 부하 Mbps, 구간 최악 VO STA 조각 p95, BE 성공 바이트),
  4. 벽시계(인터프리터 이름과 함께)
를 JSON으로 낸다. 결정 71·102의 본 측정은 2단계 러너(DESIGN-agent-policy §7.21)가 한다 — 이 스크립트는 판정하지 않는다.

    python3 experiments/tr38838_smoke.py --scenario S3a --seed 19 --out /tmp/x.json
    pypy3   experiments/tr38838_smoke.py --scenario S3a --seed 19
    python3 experiments/tr38838_smoke.py --static vo4_be12 --seed 1 --episode-us 2000000
"""

from __future__ import annotations

import argparse
import functools
import json
import platform
import sys
import time
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import tr38838_inputs as tri  # noqa: E402
from experiments import tr38838_metrics as trm  # noqa: E402

#: 정적 조성(`cwds_screen.COMPOSITIONS`·`s3_menu_v2`와 같은 셋).
COMPOSITIONS = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}


def _scenario(kind: str, *, episode_us: int, warmup_us: int, window_us: int, jitter: bool):
    """(ScenarioSpec, 구간 배치). kind = S3a·S3b 또는 정적 조성 이름."""
    if kind in ("S3a", "S3b"):
        spec = tri.make_s3_scenario(kind, traffic=tri.TRAFFIC_TR38838M1, episode_us=episode_us, warmup_us=warmup_us,
                                    window_us=window_us, jitter=jitter)
        layout = tri.s3_layout(kind, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    elif kind in COMPOSITIONS:
        num_vo, num_be = COMPOSITIONS[kind]
        spec = tri.make_static_scenario(num_vo, num_be, traffic=tri.TRAFFIC_TR38838M1, episode_us=episode_us,
                                        warmup_us=warmup_us, jitter=jitter)
        layout = tri.static_layout(num_vo, num_be, episode_us)
    else:
        raise ValueError(f"알 수 없는 시나리오 {kind!r}")
    return spec, layout


def run_smoke(kind: str, seed: int, *, episode_us: int = tri.EPISODE_US, warmup_us: int = tri.WARMUP_US,
              window_us: int = tri.WINDOW_US, jitter: bool = False, trace: bool = True, instrument: bool = True) -> dict:
    """에피소드 하나(P0) → 확인·지표·상식 점검·벽시계(모듈 독스트링). 확인이 어긋나면 ValueError."""
    from experiments import cwds_screen as cs
    from experiments import s3_spread_measure as sm
    from experiments.burst_spread_measure import instrument_events, summarize_events
    from pedca_sim.harness import DefaultPolicy, PolicySpec, run_episode
    from pedca_sim.harness.spec import ScenarioSpec

    t0 = time.perf_counter()
    base, layout = _scenario(kind, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us, jitter=jitter)
    spec = ScenarioSpec(name=base.name, window_us=base.window_us, phases=base.phases,
                        build=functools.partial(cs._screen_build, inner=base.build, agile_mode=None, trace=trace))
    spec.check_config(spec.build(seed), seed)
    captured, flow_info = {}, {}

    def inspect(env, _policy):
        (bss,) = env.sim.cfg.bss
        (flow,) = bss.vo_flows
        if flow != tri.Tr38838Model1Flow(jitter):
            raise ValueError("실제 VO 플로우가 요청과 다름")
        for edca in (bss.edca, bss.ap_edca):
            if edca is None or edca.txop_limit_random.get("BE") != sm.BE_TXOP_RANGE_US:
                raise ValueError("STA/AP의 BE 무작위 TXOP 범위 불일치")
        flow_info.update(flow.params())
        captured.update(cs._capture(env, len(tri.VO_IDS)))

    with instrument_events(instrument) as events:
        ep = run_episode(spec, PolicySpec("P0", DefaultPolicy), seed, inspect=inspect)
    t_sim = time.perf_counter()

    records, frames = tri.input_data(seed, layout, jitter=jitter)
    vo = captured["vo"]
    successes = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]]
                 for sid, v in vo.items()}
    queued = {sid: [(e, b) for e, b in v["queue"]] for sid, v in vo.items()}
    dropped = {sid: [(e, b) for e, b in v["dropped"]] for sid, v in vo.items()}
    # 확인 1a: 다중집합(폐기가 있어도) — frame_outcomes가 다르면 ValueError.
    trm.frame_outcomes(records, successes, dropped, queued)
    fifo_checked = False
    if not any(dropped.values()):
        # 확인 1b: FIFO 순서·창별 원표본까지(`_check_fifo` — S3 측정과 같은 함수).
        drops = {sid: dict(v["drops"]) for sid, v in vo.items()}
        queues = {sid: [dict(enqueue_us=e, size_bytes=b) for e, b in v["queue"]] for sid, v in vo.items()}
        sm._check_fifo(records, successes, queues, drops, episode_us, ep.window_us, ep.window_vo_samples)
        fifo_checked = True

    phases = [dict(label=p.label, start_us=p.start_us, end_us=p.end_us, sta_ids=list(p.kpi_sta_ids))
              for p in spec.phases]
    metrics = trm.frame_metrics(records, frames, successes, queued, dropped, phases=phases, warmup_us=warmup_us,
                                episode_us=episode_us, pdb_us=tri.PDB_US, target=tri.PDB_TARGET)

    # 상식 점검: 측정 구간 [warm-up, 끝)의 프레임으로 본 제공 부하(STA·활성 시간 가중).
    active_us = {}
    for p in spec.phases:
        for sta in p.kpi_sta_ids:
            active_us[sta] = active_us.get(sta, 0) + (p.end_us - p.start_us)
    measured = [f for f in frames if f["epoch_us"] >= warmup_us]
    bytes_by_sta = {}
    for f in measured:
        bytes_by_sta[f["sta_id"]] = bytes_by_sta.get(f["sta_id"], 0) + f["frame_bytes"]
    load_mbps = {str(sta): 8 * bytes_by_sta.get(sta, 0) / active_us[sta] for sta in sorted(active_us)}
    be = None
    if instrument:
        summary = summarize_events(events, warmup_us, episode_us)
        be = dict(model_success_bytes={r: summary["be"][r]["model_success_bytes"] for r in ("sta", "ap")})
    t_end = time.perf_counter()
    return dict(
        scenario=spec.name, kind=kind, seed=seed, jitter=jitter, episode_us=episode_us, warmup_us=warmup_us,
        window_us=ep.window_us, interpreter=f"{platform.python_implementation()} {platform.python_version()}",
        wall_s=dict(episode=ep.wall_s, simulate_total=t_sim - t0, total=t_end - t0),
        fingerprint=ep.fingerprint, vo_flow=flow_info, fifo_checked=fifo_checked,
        sanity=dict(
            frames_measured=len(measured),
            mean_frame_bytes=sum(f["frame_bytes"] for f in measured) / len(measured),
            mean_fragments_per_frame=sum(f["n_fragments"] for f in measured) / len(measured),
            min_frame_bytes=min(f["frame_bytes"] for f in measured),
            max_frame_bytes=max(f["frame_bytes"] for f in measured),
            offered_load_mbps_by_sta=load_mbps,
            offered_load_mbps_mean=sum(load_mbps.values()) / len(load_mbps),
            phase_worst_vo_fragment_p95_us={p.label: ep.phase_kpi[p.label]["worst_vo_p95_us"] for p in spec.phases},
            vo_drops=dict(retry=sum(v["drops"]["retry"] for v in vo.values()),
                          lifetime=sum(v["drops"]["lifetime"] for v in vo.values())),
            be=be),
        frame_metrics=metrics,
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--scenario", choices=("S3a", "S3b"))
    which.add_argument("--static", choices=sorted(COMPOSITIONS))
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--episode-us", type=int, default=tri.EPISODE_US)
    ap.add_argument("--warmup-us", type=int, default=tri.WARMUP_US)
    ap.add_argument("--window-us", type=int, default=tri.WINDOW_US)
    ap.add_argument("--jitter", action="store_true", help="지터 켬 경로(결정 102 기본은 끔)")
    ap.add_argument("--out", type=Path, help="결과 JSON(없으면 표준 출력)")
    args = ap.parse_args(argv)
    result = run_smoke(args.scenario or args.static, args.seed, episode_us=args.episode_us,
                       warmup_us=args.warmup_us, window_us=args.window_us, jitter=args.jitter)
    text = json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"{args.out}: {result['interpreter']} wall {result['wall_s']['total']:.1f} s")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
