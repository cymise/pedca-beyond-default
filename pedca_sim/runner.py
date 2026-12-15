"""여러 설정을 병렬로 실행한다.

## 무엇을 병렬화하는가

**실행 하나 = 프로세스 하나.** 시뮬레이션 내부는 전혀 건드리지 않는다.
매 µs마다 모든 STA가 같은 채널 상태를 읽고 쓰므로 틱 루프는 나눌 수 없다.
따라서 이건 "실행 1회를 빠르게"가 아니라 **"실행 N회를 동시에"** 다.

실험은 대부분 seed/파라미터 스윕이라 실행들이 서로 완전히 독립이다
(embarrassingly parallel). 14코어에서 측정 7.6배.

## 왜 지금은 안전한가

legacy는 `random` 모듈 **전역 상태**를 썼기 때문에 이런 병렬화가 불가능했다 —
프로세스마다 전역 상태가 따로 놀아 재현이 깨진다. BUG-12를 고치면서 난수가
`Simulator` 인스턴스 안에 갇혔으므로(`rng.py`), 이제 `SimConfig`만 자식 프로세스에
넘기면 동일한 결과가 나온다. 공유 상태가 없다.

## 통하지 않는 경우

- **단일 긴 실행** (10 s 이상): 나눌 실행이 하나뿐이다. 이때는 이벤트 구동이
  필요한데, 위험 점검 결과는 `docs/CHECKPOINT.md` 참조.
- **RL 학습 루프**: 정책 갱신이 순차다. 다만 롤아웃은 병렬화할 수 있다
  (vectorized environment) — 학습 시간의 대부분이 그쪽이므로 절반은 통한다.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Callable, Iterable, Sequence

from .config import SimConfig
from .metrics import RunResult
from .simulator import Simulator

__all__ = ["run_many", "default_jobs"]

ProgressFn = Callable[[int, int, SimConfig, RunResult], None]


def default_jobs() -> int:
    return os.cpu_count() or 1


def _run_one(item: tuple[int, SimConfig]) -> tuple[int, RunResult]:
    """워커. spawn 방식에서 pickle 되려면 모듈 최상위에 있어야 한다."""
    index, config = item
    return index, Simulator(config).run()


def run_many(
    configs: Iterable[SimConfig],
    jobs: int | None = None,
    on_result: ProgressFn | None = None,
) -> list[RunResult]:
    """설정들을 실행하고 **입력 순서대로** 결과를 돌려준다.

    Args:
        configs: 실행할 설정들. 서로 독립이어야 한다.
        jobs: 동시 프로세스 수. None이면 CPU 코어 수, 1이면 현재 프로세스에서
            순차 실행(디버깅·테스트용). 실행 수보다 크면 실행 수로 줄인다.
        on_result: 하나 끝날 때마다 `(완료수, 전체, config, result)`로 호출.
            **완료 순서**로 호출되므로 진행 표시에 쓸 수 있다. 반환값 순서와는 다르다.

    결과는 완료 순서와 무관하게 항상 입력 순서로 정렬해 돌려준다.
    그래야 seed를 바꿔가며 만든 표의 행 순서가 실행마다 흔들리지 않는다.

    .. warning::
       **스크립트에서 부를 때는 `if __name__ == "__main__":` 가드가 필요하다.**
       macOS/Windows의 기본 시작 방식(spawn)에서 자식 프로세스가 메인 모듈을 다시
       import 하므로, 가드가 없으면 `run_many` 호출이 재귀 실행되어
       `BrokenProcessPool`로 죽는다. `jobs=1`이면 해당 없다.
    """
    items: Sequence[SimConfig] = list(configs)
    total = len(items)
    if total == 0:
        return []

    workers = default_jobs() if jobs is None else max(1, jobs)
    workers = min(workers, total)

    if workers == 1:
        results: list[RunResult] = []
        for i, cfg in enumerate(items):
            res = Simulator(cfg).run()
            results.append(res)
            if on_result is not None:
                on_result(i + 1, total, cfg, res)
        return results

    out: list[RunResult | None] = [None] * total
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_run_one, (i, cfg)): i for i, cfg in enumerate(items)
        }
        done = 0
        for future in as_completed(futures):
            index, res = future.result()
            out[index] = res
            done += 1
            if on_result is not None:
                on_result(done, total, items[index], res)
    return [r for r in out if r is not None]
