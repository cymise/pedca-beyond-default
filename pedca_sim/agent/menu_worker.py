"""메뉴 RL 학습의 **외부 인터프리터 워커** — PyPy 워커(시뮬레이션·행동 선택) + CPython 학습자(결정 43 ④, DESIGN-agent-policy §7.14 C).

## 라운드 구조

    마스터(CPython + numpy): 스냅샷 → 작업(JSON) ─→ 워커 N개(PyPy, 표준 라이브러리만) ─→ 결과(JSON: 전이·요약) → 학습자 갱신

- 작업 하나 = 에피소드 하나: `{"index", "task"(EpisodeTask dict), "scenario"(시나리오 설명 dict), "snapshot", "epsilon", "greedy"}`.
  시나리오 설명은 워커 스크립트의 `scenario_factory`가 `ScenarioSpec`으로 바꾼다(`experiments/menu_rl_s3train.scenario_from_params`).
- 워커는 `menu_train.collect_episode(..., pure=True)` — TabularQ는 원래 순수 Python이고 DQN은 `menu_pyforward`의 순수 Python 순전파다.
  그래서 **워커가 어느 인터프리터든(CPython·PyPy) 같은 코드 경로**이고, numpy를 쓰지 않는다.
- 결과는 작업 번호 자리에 넣는다 — 워커 수·완료 순서와 무관하다(시험: 워커 1·2·3개, CPython·PyPy 워커가 같은 전이를 낸다).
- JSON의 실수는 `repr` 왕복이라 정확하다(NaN·inf도 Python json의 확장 토큰으로 왕복). 스냅샷도 JSON으로 간다(DQN 가중치는
  `menu_pyforward.snapshot_to_json` — float64 → Python float, 정확).

## `sum()` 차이 (결정 43 비고)

CPython 3.12+의 `sum()`은 실수에 보정 합(Neumaier)을 쓰고 PyPy는 그냥 더한다. 학습에 들어가는 값 — 관측 특징(평균 지연 = **정수**
지연의 합/개수, p95 = 정렬·보간, 충돌률 = 정수 비), 보상(식 15의 명시적 `+`), 행동 선택(TabularQ 표 조회·`max`, DQN 순전파의 명시적 누적
`acc += x·w`), ε-greedy 난수(`random.Random` — 두 인터프리터가 같은 `random.py`) — 어디에도 실수 `sum()`이 없다. `sum()`은 하네스 KPI
(`vo_mean_us`·`jain_vo_mean_latency` 등 보고용)와 관측의 `fairness`(특징 아님)에만 있다. 그래서 보정 합 대체(shim)는 넣지 않았다 —
시험이 짧은 실제 에피소드에서 CPython 워커와 PyPy 워커의 전이(특징·행동·보상)·지문이 **비트 단위로 같음**을 확인한다.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
from dataclasses import asdict
from typing import Callable, Mapping, Sequence

from .menu_rl import FEATURE_CLASSES, Transition, snapshot_feature_set
from .menu_train import EpisodeTask, collect_episode

__all__ = [
    "ExternalWorkerPool",
    "WorkerError",
    "job_json",
    "result_from_json",
    "run_job",
    "serve",
]


class WorkerError(RuntimeError):
    """워커가 작업에서 예외를 냈다 — 메시지에 워커의 traceback이 들어 있다."""


def task_to_dict(task: EpisodeTask) -> dict:
    data = asdict(task)
    if data.get("compositions") is not None:
        data["compositions"] = list(data["compositions"])
    return data


def task_from_dict(data: Mapping) -> EpisodeTask:
    data = dict(data)
    if data.get("compositions") is not None:
        data["compositions"] = tuple(data["compositions"])
    return EpisodeTask(**data)


def job_json(index: int, task: EpisodeTask, scenario: Mapping, snapshot: Mapping, epsilon: float,
             *, greedy: bool = False) -> str:
    """작업 하나의 JSON 한 줄. 스냅샷은 JSON 가능해야 한다(DQN이면 `menu_pyforward.snapshot_to_json`)."""
    return json.dumps(dict(index=index, task=task_to_dict(task), scenario=dict(scenario), snapshot=snapshot,
                           epsilon=epsilon, greedy=greedy), ensure_ascii=False)


def _result_to_json(index: int, res: dict, feature_set: str) -> dict:
    return dict(
        index=index,
        task=task_to_dict(res["task"]),
        scenario=res["scenario"],
        feature_set=feature_set,
        transitions=[[list(t.features), t.action, t.reward, list(t.next_features)] for t in res["transitions"]],
        **{k: res[k] for k in ("modes", "action_windows", "be_starvation", "queue_age_imputed", "wall_s", "decisions",
                               "rejections", "fingerprint", "phase_worst_p95_us")},
    )


def result_from_json(data: Mapping) -> dict:
    """워커 결과 JSON → `collect_episode`와 같은 모양의 dict (전이는 `Transition`, 특징은 특징 집합의 이름 있는 튜플)."""
    if "error" in data:
        raise WorkerError(f"워커 작업 {data.get('index')} 실패:\n{data['error']}")
    cls = FEATURE_CLASSES[data["feature_set"]]
    out = {k: v for k, v in data.items() if k not in ("index", "task", "transitions", "feature_set")}
    out["task"] = task_from_dict(data["task"])
    out["transitions"] = [Transition(cls(*s), int(a), float(r), cls(*s2)) for s, a, r, s2 in data["transitions"]]
    return out


def run_job(job: Mapping, scenario_factory: Callable[[Mapping], object]) -> dict:
    """작업 dict → 결과 JSON dict (워커 안에서 돈다). 언제나 순수 Python 경로(`pure=True`)."""
    task = task_from_dict(job["task"])
    scenario = scenario_factory(job["scenario"])
    snapshot = job["snapshot"]
    res = collect_episode((task, scenario, snapshot, job["epsilon"]), pure=True, greedy=bool(job.get("greedy")))
    return _result_to_json(job["index"], res, snapshot_feature_set(snapshot))


def serve(scenario_factory: Callable[[Mapping], object], stdin=None, stdout=None) -> None:
    """워커 루프 — 표준 입력에서 작업 JSON을 한 줄씩 읽어 결과 JSON을 한 줄씩 쓴다. 입력이 끝나면 끝난다."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        if not line.strip():
            continue
        index = None
        try:
            job = json.loads(line)
            index = job.get("index")
            out = run_job(job, scenario_factory)
        except Exception:  # 마스터에 traceback을 돌려준다 — 워커는 다음 작업을 계속 받는다
            out = dict(index=index, error=traceback.format_exc())
        stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        stdout.flush()


class ExternalWorkerPool:
    """`python script` 프로세스 N개를 띄워 작업을 나눠 준다. 결과는 작업 순서로 돌려준다(완료 순서·워커 수와 무관).

    Args:
        python: 워커 인터프리터 경로(예: `pypy3`).
        workers: 프로세스 수.
        script: 워커 스크립트(`serve`를 부르는 것 — `experiments/menu_rl_worker.py`).
        cwd: 작업 디렉터리(저장소 뿌리).
    """

    def __init__(self, python: str, workers: int, script: str, *, cwd: str | None = None) -> None:
        if workers < 1:
            raise ValueError(f"워커 수 {workers} 는 1 이상")
        self.python = python
        self.script = script
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONHASHSEED="0")
        self.procs = [
            subprocess.Popen([python, script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=cwd, env=env,
                             text=True, encoding="utf-8", bufsize=1)
            for _ in range(workers)
        ]

    def map(self, jobs: Sequence[str]) -> list[dict]:
        """작업 JSON 줄들 → 결과 JSON dict들(같은 순서). 워커 하나라도 실패하면 `WorkerError`."""
        pending: queue.Queue = queue.Queue()
        for i, line in enumerate(jobs):
            pending.put((i, line))
        results: list = [None] * len(jobs)
        errors: list[str] = []

        def drive(proc: subprocess.Popen) -> None:
            while not errors:
                try:
                    i, line = pending.get_nowait()
                except queue.Empty:
                    return
                try:
                    proc.stdin.write(line + "\n")
                    proc.stdin.flush()
                    reply = proc.stdout.readline()
                    if not reply:
                        raise WorkerError(f"워커 {proc.pid}가 응답 없이 끝났다 (종료 코드 {proc.poll()})")
                    data = json.loads(reply)
                    if "error" in data:
                        raise WorkerError(f"워커 작업 {i} 실패:\n{data['error']}")
                    results[i] = data
                except Exception as exc:  # 다른 스레드가 멈추게 하고 마스터에서 다시 던진다
                    errors.append(str(exc))
                    return

        threads = [threading.Thread(target=drive, args=(p,), daemon=True) for p in self.procs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if errors:
            raise WorkerError(errors[0])
        return results

    def close(self) -> None:
        for p in self.procs:
            try:
                p.stdin.close()
            except Exception:
                pass
        for p in self.procs:
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
