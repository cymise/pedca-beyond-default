"""정책(policy) 구현.

모든 정책은 `select(obs) -> Action` 하나만 구현하면 된다.
DQN, LLM, SLM, 규칙 기반 무엇이든 이 인터페이스만 맞추면 env에 꽂힌다.

여기서는 외부 의존성 없이 동작하는 베이스라인들을 제공한다.
  - StaticPolicy      : 고정 모드 (논문 Fig. 6~8 재현용 대조군)
  - RandomPolicy      : 무작위 (하한선)
  - ThresholdPolicy   : 규칙 기반 (LLM/DQN이 이겨야 할 기준선)
  - TabularQPolicy    : 상태를 이산화한 Q-learning (AGILE-Q의 경량 버전)

DQN(신경망)은 torch/tf 의존성이 필요하므로 여기 넣지 않는다.
TabularQPolicy와 동일한 인터페이스로 감싸면 그대로 교체된다.
"""

from __future__ import annotations

import math
import random
from typing import Protocol

from .types import ACTIONS, Action, Observation


class Policy(Protocol):
    """에이전트가 만족해야 할 유일한 계약."""

    def select(self, obs: Observation) -> Action: ...


class StaticPolicy:
    """항상 같은 모드를 쓴다. 논문의 고정 모드 결과를 재현할 때 사용."""

    def __init__(self, action: Action | str = Action.EDCA) -> None:
        self.action = Action.from_any(action)

    def select(self, obs: Observation) -> Action:
        return self.action


class RandomPolicy:
    def __init__(self, actions=ACTIONS, seed: int | None = None) -> None:
        self.actions = tuple(actions)
        self.rng = random.Random(seed)

    def select(self, obs: Observation) -> Action:
        return self.rng.choice(self.actions)


class ThresholdPolicy:
    """규칙 기반 베이스라인.

    지연 tail이 목표를 넘으면 P-EDCA를 우선(HIGH)하고,
    충분히 여유가 있으면 공정성을 위해 legacy 우선(LOW)으로 돌린다.
    학습 기반 정책이 최소한 이것보다는 나아야 의미가 있다.
    """

    def __init__(
        self,
        tail_target_us: float = 10_000.0,
        relax_ratio: float = 0.5,
        actions=ACTIONS,
    ) -> None:
        self.tail_target_us = tail_target_us
        self.relax_ratio = relax_ratio
        self.actions = tuple(actions)

    def select(self, obs: Observation) -> Action:
        tail = obs.tail_latency_us
        if not math.isfinite(tail):
            return Action.EDCA
        if tail > self.tail_target_us and Action.HIGH in self.actions:
            return Action.HIGH
        if tail < self.tail_target_us * self.relax_ratio and Action.LOW in self.actions:
            return Action.LOW
        return Action.EDCA


class TabularQPolicy:
    """상태를 이산화한 ε-greedy Q-learning (AGILE-Q Algorithm 2의 경량 버전).

    AGILE 논문 식 (14)의 DQN 갱신식을 테이블 형태로 구현한 것이다.
        Q(s,a) <- Q(s,a) + α[r + γ·max_a' Q(s',a') - Q(s,a)]

    신경망 DQN으로 갈아끼울 때 이 클래스가 참조 구현이자 성능 하한선이 된다.
    """

    def __init__(
        self,
        actions=ACTIONS,
        alpha: float = 0.1,
        gamma: float = 0.9,
        epsilon: float = 0.2,
        epsilon_decay: float = 0.995,
        epsilon_min: float = 0.01,
        bins: int = 4,
        seed: int | None = None,
    ) -> None:
        self.actions = tuple(actions)
        self.alpha = alpha
        self.gamma = gamma
        self.epsilon = epsilon
        self.epsilon_decay = epsilon_decay
        self.epsilon_min = epsilon_min
        self.bins = bins
        self.rng = random.Random(seed)
        self.q: dict[tuple, dict[Action, float]] = {}
        self._last: tuple[tuple, Action] | None = None

    # ------------------------------------------------------------------
    def _discretize(self, obs: Observation) -> tuple:
        """연속 상태 s_t를 이산 격자로 매핑한다."""

        def bucket(value: float, hi: float) -> int:
            if not math.isfinite(value):
                return self.bins - 1
            return min(int(max(value, 0.0) / hi * self.bins), self.bins - 1)

        return (
            bucket(obs.mean_latency_us, 16_000.0),
            bucket(obs.tail_latency_us, 32_000.0),
            bucket(obs.collision_rate, 1.0),
        )

    def _row(self, state: tuple) -> dict[Action, float]:
        return self.q.setdefault(state, {a: 0.0 for a in self.actions})

    # ------------------------------------------------------------------
    def select(self, obs: Observation) -> Action:
        state = self._discretize(obs)
        row = self._row(state)
        if self.rng.random() < self.epsilon:
            action = self.rng.choice(self.actions)
        else:
            best = max(row.values())
            action = self.rng.choice([a for a, v in row.items() if v == best])
        self._last = (state, action)
        return action

    def update(self, reward: float, next_obs: Observation) -> None:
        """식 (14)의 Q 갱신. env.step() 이후에 호출한다."""
        if self._last is None:
            return
        state, action = self._last
        next_state = self._discretize(next_obs)
        target = reward + self.gamma * max(self._row(next_state).values())
        row = self._row(state)
        row[action] += self.alpha * (target - row[action])
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)

    def greedy_table(self) -> dict[tuple, str]:
        """학습된 정책을 사람이 읽을 수 있게 덤프한다."""
        return {
            state: max(row, key=row.get).value for state, row in sorted(self.q.items())
        }


def run_episode(env, policy, max_steps: int | None = None, learn: bool = True):
    """정책을 한 에피소드 굴린다. 학습 가능한 정책이면 update()도 호출한다.

    프롬프트 기반 정책(LLM/SLM)처럼 `prompt_version` 속성을 가진 정책이면
    스텝 기록에 `"prompt_version"` 키가 붙는다. 속성이 없는 정책(StaticPolicy,
    TabularQPolicy 등)의 기록 형식은 그대로다 — 프롬프트가 없는 정책에 프롬프트
    버전을 붙이면 기록이 거짓말이 된다.

    Returns:
        (총 보상, 스텝 기록 리스트)
    """
    prompt_version = getattr(policy, "prompt_version", None)
    obs = env.reset()
    total_reward = 0.0
    history = []
    step = 0
    while True:
        action = policy.select(obs)
        result = env.step(action)
        total_reward += result.reward
        entry = {
            "window": obs.window_index,
            "action": action.value,
            "reward": result.reward,
            "mean_latency_us": result.observation.mean_latency_us,
            "tail_latency_us": result.observation.tail_latency_us,
            "collision_rate": result.observation.collision_rate,
        }
        if prompt_version is not None:
            entry["prompt_version"] = prompt_version
        history.append(entry)
        if learn and hasattr(policy, "update"):
            policy.update(result.reward, result.observation)
        obs = result.observation
        step += 1
        if result.terminated or (max_steps is not None and step >= max_steps):
            break
    return total_reward, history
