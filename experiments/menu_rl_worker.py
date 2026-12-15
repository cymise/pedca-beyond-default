"""메뉴 RL 학습의 외부 워커 스크립트 — `train_menu_rl.py --worker-python pypy3`가 띄운다(결정 43 ④, DESIGN-agent-policy §7.14 C).

표준 입력으로 작업(JSON 한 줄)을 받아 에피소드를 돌리고 결과(JSON 한 줄)를 표준 출력으로 돌려준다(`pedca_sim.agent.menu_worker.serve`).
표준 라이브러리만 쓴다(PyPy에 numpy가 없다 — DQN 행동 선택은 순수 Python 순전파). 시뮬레이터·정책이 표준 출력에 무엇을 쓰더라도 통신
줄과 섞이지 않게, 통신은 원래 표준 출력으로 하고 `sys.stdout`은 표준 오류로 돌린다.

    pypy3 experiments/menu_rl_worker.py < jobs.jsonl > results.jsonl
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments.menu_rl_tick import scenario_from_params  # noqa: E402  (16000 B는 menu_rl_s3train 그대로, 3GPP는 결정 112, 틱 가속 표시는 결정 164)
from pedca_sim.agent.menu_worker import serve  # noqa: E402


def main() -> int:
    channel = sys.stdout
    sys.stdout = sys.stderr
    serve(scenario_from_params, stdin=sys.stdin, stdout=channel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
