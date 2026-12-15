"""보관한 TabularQ 학습·검증 에피소드를 같은 입력으로 반복해 틱 최적화의 효과를 잰다.

각 모드는 별도의 PyPy 프로세스에서 실행한다. 첫 회는 JIT 예열, 이후가 측정이다.
예: pypy3 experiments/benchmark_tick_cost.py /경로/main_tabq_s1/config.json --mode both
출력은 회차별 JSONL이다. 벽시계를 뺀 워커 출력 전체의 SHA-256을 모드 간 대조한다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments import menu_rl_s3train_tr, train_menu_rl
from pedca_sim.agent.menu_rl import load_menu_policy
from pedca_sim.agent.menu_worker import job_json, run_job


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--mode", choices=("baseline", "traffic", "rx", "both", "events"), required=True)
    parser.add_argument("--repeat", type=int, default=2, help="예열 뒤 측정 횟수")
    parser.add_argument("--validation", action="store_true",
                        help="마지막 정책의 첫 검증 에피소드(검증 시나리오·seed 순)를 재생")
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text())
    if cfg["algo"] != "tabq" or cfg["scenario"] != "s3train" or args.repeat < 1:
        parser.error("s3train TabularQ 설정과 1 이상의 측정 횟수가 필요하다")
    if args.validation:
        if not cfg.get("validation"):
            parser.error("설정에 검증 일정이 없다")
        task = train_menu_rl.validation_tasks(cfg, cfg["rounds_requested"])[0]
        policy = load_menu_policy(args.config.with_name("final.json"))
        epsilon = 0.0
        with args.config.with_name("validation.csv").open() as records:
            expected = next(row["fingerprint"] for row in csv.DictReader(records)
                            if int(row["round"]) == task.round and int(row["seed"]) == task.sim_seed
                            and row["scenario"] == task.compositions[0])
    else:
        task = train_menu_rl.plan_round(cfg, 1)[0]
        policy = train_menu_rl.make_policy(cfg)
        epsilon = cfg["epsilon"]["start"]
        with args.config.with_name("episodes.csv").open() as records:
            expected = next(row["fingerprint"] for row in csv.DictReader(records)
                            if int(row["round"]) == task.round and int(row["worker"]) == task.worker)
    job = json.loads(job_json(0, task, train_menu_rl.scenario_params(task, cfg),
                              policy.snapshot(), epsilon, greedy=args.validation))

    def scenario_factory(params):
        spec = menu_rl_s3train_tr.scenario_from_params(params)

        def build(seed):
            config = spec.build(seed)
            config.schedule_traffic = args.mode in ("traffic", "both", "events")
            config.skip_stable_rx = args.mode in ("rx", "both", "events")
            config.jump_mac_events = args.mode == "events"
            return config

        return replace(spec, build=build)

    for i in range(args.repeat + 1):
        start = time.perf_counter()
        out = run_job(job, scenario_factory)
        elapsed = time.perf_counter() - start
        if out["fingerprint"] != expected:
            raise ValueError(f"{args.mode} 모드 결과가 보관된 에피소드와 다르다")
        out.pop("wall_s")
        encoded = json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
        print(json.dumps(dict(mode=args.mode, warmup=i == 0, seconds=elapsed,
                              fingerprint=expected, worker_sha256=hashlib.sha256(encoded).hexdigest())),
              flush=True)


if __name__ == "__main__":
    main()
