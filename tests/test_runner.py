"""병렬 실행기 검증 (pedca_sim/runner.py).

실행 하나 = 프로세스 하나. 시뮬레이션 내부는 병렬화하지 않는다.
legacy는 `random` 전역 상태를 써서 이게 불가능했고, BUG-12를 고치면서
난수가 Simulator 인스턴스에 갇힌 덕분에 가능해졌다.
"""

from __future__ import annotations

from pedca_sim import SimConfig, Simulator, run_many
from pedca_sim.runner import default_jobs

SIM = 60_000


def configs(count: int = 6) -> list[SimConfig]:
    # STA 수를 섞어 실행 시간이 달라지게 한다 -> 완료 순서가 입력 순서와 어긋난다.
    sizes = [6, 14, 8, 12, 7, 10]
    return [
        SimConfig(sim_time=SIM, num_sta=sizes[i % len(sizes)], num_vo=3,
                  num_pedca=1, seed=i + 1)
        for i in range(count)
    ]


def signature(res) -> tuple:
    return (
        res.total_transmissions,
        res.medium_collisions,
        tuple(
            (s.sta_id, s.ds_transmitted, tuple(s.latencies["VO"]), s.dropped["VO"])
            for s in res.sta_stats
        ),
    )


def test_parallel_matches_sequential():
    """병렬 결과가 순차 결과와 완전히 같아야 한다."""
    cfgs = configs()
    sequential = [signature(r) for r in run_many(cfgs, jobs=1)]
    parallel = [signature(r) for r in run_many(cfgs, jobs=4)]
    assert parallel == sequential


def test_parallel_matches_direct_simulator():
    """run_many를 거치지 않은 직접 실행과도 같아야 한다."""
    cfgs = configs(3)
    direct = [signature(Simulator(c).run()) for c in cfgs]
    assert [signature(r) for r in run_many(cfgs, jobs=3)] == direct


def test_results_follow_input_order_not_completion_order():
    """완료 순서가 뒤섞여도 반환 순서는 입력 순서다.

    seed와 STA 수가 섞여 있으므로 실행 시간이 제각각이고, 완료 순서는
    입력 순서와 다르다. 표의 행 순서가 실행마다 흔들리면 안 된다.
    """
    cfgs = configs()
    results = run_many(cfgs, jobs=4)
    assert len(results) == len(cfgs)
    for cfg, res in zip(cfgs, results):
        assert res.config_summary["num_sta_total"] == cfg.num_sta
        assert res.config_summary["seed"] == cfg.seed


def test_progress_callback_fires_once_per_config():
    seen = []
    cfgs = configs(4)
    run_many(cfgs, jobs=2, on_result=lambda d, t, c, r: seen.append((d, t, c.seed)))
    assert len(seen) == 4
    assert [d for d, _, _ in seen] == [1, 2, 3, 4]      # 완료 수는 단조 증가
    assert {t for _, t, _ in seen} == {4}               # 전체 수는 일정
    assert {s for _, _, s in seen} == {c.seed for c in cfgs}


def test_empty_input():
    assert run_many([]) == []


def test_jobs_is_clamped_to_work_available():
    """실행 수보다 많은 프로세스를 요청해도 문제없어야 한다."""
    cfgs = configs(2)
    assert len(run_many(cfgs, jobs=64)) == 2


def test_default_jobs_is_sane():
    assert default_jobs() >= 1
