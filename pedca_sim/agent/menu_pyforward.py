"""P8(DQN)의 **순수 Python 순전파** — numpy 없는 PyPy 학습 워커가 행동을 고른다 (결정 43 ④, 결정 52 비고, DESIGN-agent-policy §7.14).

학습을 둘로 나눈다(RL 재학습 작업 묶음 2 C):

- **워커**(PyPy, numpy 없음): 시뮬레이션과 행동 선택. DQN이면 이 모듈의 `MenuDQNForwardPolicy`가 스냅샷의 가중치로 순전파한다.
- **학습자**(CPython + numpy): TabularQ 갱신, DQN 역전파·Adam(`menu_dqn.MenuDQNPolicy`).

`MenuDQNForwardPolicy`는 `MenuDQNPolicy`와 **같은 선택 규칙**이다 — 학습 모드 ε-greedy(같은 난수 소비: `rng.random()` → 탐색이면
`randrange(K)`, 아니면 argmax, 동률은 `rng.choice`), 평가 모드는 첫 최댓값(= `np.argmax`). 입력은 `menu_rl.feature_row`(v3이면
`MenuDQNPolicy`도 같은 함수로 만든다 — 비트 단위로 같은 입력), 층마다 z_j = Σ_k x_k·W[k][j] + b_j를 **명시적 순서의 누적**으로
더한다(`sum()`을 쓰지 않는다 — CPython 3.12+의 `sum()`은 보정 합이고 PyPy는 아니다, 결정 43 비고). numpy의 행렬곱(BLAS)과는 더하는
순서가 달라 Q값이 마지막 자리에서 다를 수 있다 — 시험이 무작위 상태·가중치에서 Q 차이 ≤ 1e-12와 같은 greedy 행동을 확인한다.
같은 워커 경로(이 모듈)는 CPython과 PyPy에서 비트 단위로 같다(IEEE 연산 순서가 같다 — 시험).

학습은 하지 않는다(`update`·`learn_batch`는 거부). 스냅샷(`MenuDQNPolicy.snapshot()`, JSON으로 옮기면 가중치는 중첩 리스트)에서 만든다.
"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from .menu import ActionMenu
from .menu_rl import (
    FEATURE_CENTER_V3,
    FEATURE_SCALE_V3,
    V3_LATENCY_TRANSFORM,
    MenuPolicyBase,
    _match_feature_set,
    _recorded_feature_set,
    check_feature_tuple,
    check_latency_transform,
    feature_row,
)

__all__ = [
    "FEATURE_CENTER_V3",
    "FEATURE_SCALE_V3",
    "V3_LATENCY_TRANSFORM",
    "MenuDQNForwardPolicy",
    "forward",
    "snapshot_to_json",
]

#: `MenuDQNPolicy`의 형식 문자열(`menu-dqn/1`·`/2`·`/3`) — numpy 모듈을 import하지 않으려고 같은 값을 둔다(시험이 같음을 확인).
DQN_FORMATS = ("menu-dqn/1", "menu-dqn/2", "menu-dqn/3")


def _matrix(value) -> list[list[float]]:
    rows = value.tolist() if hasattr(value, "tolist") else value
    return [[float(x) for x in row] for row in rows]


def _vector(value) -> list[float]:
    vals = value.tolist() if hasattr(value, "tolist") else value
    return [float(x) for x in vals]


def forward(layers: Sequence[tuple[list[list[float]], list[float]]], x: Sequence[float]) -> list[float]:
    """MLP 순전파 — 은닉층 ReLU, 출력층 선형. `layers` = [(W(입력×출력), b), ...]. 누적은 k 순서대로(모듈 독스트링)."""
    a = [float(v) for v in x]
    last = len(layers) - 1
    for i, (w, b) in enumerate(layers):
        if len(w) != len(a):
            raise ValueError(f"층 {i}: 입력 {len(a)} ≠ 가중치 행 {len(w)}")
        out = []
        for j in range(len(b)):
            acc = 0.0
            for k in range(len(a)):
                acc += a[k] * w[k][j]
            z = acc + b[j]
            out.append(max(z, 0.0) if i < last else z)  # = np.maximum(z, 0) (NaN은 그대로)
        a = out
    return a


def snapshot_to_json(snapshot: Mapping) -> dict:
    """DQN 스냅샷의 numpy 가중치를 중첩 리스트로 바꾼 사본(JSON으로 워커에 보낸다). float64 → Python float는 정확하다."""
    out = dict(snapshot)
    if "weights" in out:
        out["weights"] = [w.tolist() if hasattr(w, "tolist") else w for w in out["weights"]]
    return out


class MenuDQNForwardPolicy(MenuPolicyBase):
    """DQN 스냅샷의 순수 Python 순전파 정책 — 선택 규칙은 `MenuDQNPolicy`와 같다(모듈 독스트링). 학습하지 않는다."""

    algo = "dqn"

    def __init__(
        self,
        snapshot: Mapping,
        *,
        seed: int | None = None,
        epsilon: float | None = None,
        greedy: bool = False,
        feature_set: str | None = None,
    ) -> None:
        fmt = snapshot.get("format")
        if fmt not in DQN_FORMATS:
            raise ValueError(f"MenuDQNPolicy 스냅샷 형식이 아니다: {fmt!r} (기대 {' / '.join(DQN_FORMATS)})")
        config = snapshot["config"]
        recorded = _recorded_feature_set(config, DQN_FORMATS.index(fmt) + 1, "DQN")
        _match_feature_set(recorded, feature_set, "DQN")
        menu = ActionMenu.from_dict(snapshot["menu"])
        super().__init__(
            menu,
            epsilon=config["epsilon"] if epsilon is None else epsilon,
            epsilon_decay=config["epsilon_decay"],
            epsilon_min=config["epsilon_min"],
            use_active_sta=config["use_active_sta"],
            seed=seed,
            greedy=greedy,
            feature_set=recorded,
            active_pedca=config.get("active_pedca", "member"),
        )
        self.snapshot_data = snapshot
        self.feature_center = tuple(float(v) for v in config["feature_center"])
        self.feature_scale = tuple(float(v) for v in config["feature_scale"])
        self.latency_transform = check_latency_transform(config.get("latency_transform", "linear"), recorded)
        self.placeholder_constants = bool(config.get("placeholder_constants", False))
        self.q_init = float(config["q_init"])
        weights = list(snapshot["weights"])
        if len(weights) % 2:
            raise ValueError("가중치는 [W0, b0, W1, b1, ...] 짝이어야 한다")
        self.layers = [(_matrix(weights[i]), _vector(weights[i + 1])) for i in range(0, len(weights), 2)]
        if len(self.layers[-1][1]) != len(menu):
            raise ValueError(f"출력 {len(self.layers[-1][1])} ≠ 메뉴 {len(menu)}")
        self.train_steps_done = int(snapshot.get("train_steps_done", 0))

    def input_row(self, features) -> list[float]:
        if hasattr(features, "_fields"):
            check_feature_tuple(features, self.feature_set)
        return feature_row(tuple(features), self.use_active_sta, self.feature_center, self.feature_scale,
                           feature_set=self.feature_set, latency_transform=self.latency_transform)

    def q_values(self, features) -> list[float]:
        return forward(self.layers, self.input_row(features))

    def _train_choice(self, features) -> tuple[int, str]:
        row = self.q_values(features)
        best = max(row)
        ties = [i for i, value in enumerate(row) if value == best]
        if len(ties) == 1:
            return ties[0], "greedy"
        return self.rng.choice(ties), "greedy-tie"

    def _eval_choice(self, features) -> tuple[int, str]:
        row = self.q_values(features)
        best = 0
        for i, value in enumerate(row):  # 첫 최댓값 = np.argmax (NaN이 있으면 np.argmax처럼 첫 NaN)
            if math.isnan(value):
                return i, "greedy"
            if value > row[best]:
                best = i
        return best, "greedy"

    def _learn_one(self, transition) -> None:
        raise TypeError("MenuDQNForwardPolicy는 순전파 전용이다 — 학습은 CPython 학습자(MenuDQNPolicy)가 한다")

    def learn_batch(self, *args, **kwargs):
        raise TypeError("MenuDQNForwardPolicy는 순전파 전용이다 — 학습은 CPython 학습자(MenuDQNPolicy)가 한다")

    def snapshot(self) -> Mapping:
        return self.snapshot_data
