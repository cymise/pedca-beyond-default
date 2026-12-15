"""BUG-17 호출 비용 재측정: 이전/현재 함수를 교대 timeit, 실제 호출 수로 실행 비중 추정.

기본값에서 두 함수의 반환은 같다. 프로파일러 오버헤드는 분모에 쓰지 않는다.
반복 7쌍 × 100만 호출은 측정 프로토콜이며 시뮬레이션 파라미터가 아니다.
"""
from __future__ import annotations

import argparse
import cProfile
import json
import statistics
import sys
import time
import timeit
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pedca_sim import Simulator
from pedca_sim.scenarios import intel_1144_config
from pedca_sim.sta import STA


def old_rule(self):
    """BUG-17 이전 함수 그대로. aifsn=2에서는 현재 함수와 같은 실행이다."""
    base = self.pedca_params.aifsn
    if self.pedca.ds_slot is None:
        return base
    return base + self.pedca.ds_slot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    factory = lambda: intel_1144_config(16, 160, pedca=True, seed=1, sim_time_us=300_000)
    sim = Simulator(factory())
    sta = next(s for s in sim.non_ap_stations if s.pedca_enabled)
    current = STA._pedca_aifsn_effective
    deltas = []
    measurements = []
    for slot in (None, 0, 2):
        sta.pedca.ds_slot = slot
        for pair in range(7):
            values = {}
            for name, fn in ((('old', old_rule), ('current', current)) if pair % 2 == 0
                             else (('current', current), ('old', old_rule))):
                values[name] = timeit.timeit(lambda: fn(sta), number=1_000_000) / 1_000_000
            deltas.append(values['current'] - values['old'])
            measurements.append({'slot': slot, 'pair': pair, **values})
    elapsed = []
    for _ in range(3):
        sim = Simulator(factory())
        start = time.perf_counter()
        sim.run()
        elapsed.append(time.perf_counter() - start)
    sim = Simulator(factory())
    profile = cProfile.Profile()
    profile.runcall(sim.run)
    calls = sum(x.callcount for x in profile.getstats() if x.code == current.__code__)
    median_delta = statistics.median(deltas)
    baseline = statistics.median(elapsed)
    output = dict(calls=calls, unprofiled_wall_s=elapsed, median_extra_ns=median_delta * 1e9,
                  projected_overhead_pct=100 * median_delta * calls / baseline,
                  max_pair_projected_overhead_pct=100 * max(deltas) * calls / baseline,
                  measurements=measurements,
                  limitation='호출 비용 × 실측 호출 수 / 비프로파일 실행시간 추정. 전체 실행 A/B 신뢰구간이 아님.')
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: v for k, v in output.items() if k != 'measurements'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
