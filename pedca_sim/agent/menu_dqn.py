"""**P8** — 메뉴 위의 DQN: numpy MLP, ε-greedy, 경험 재생, 타깃망 (작업 5, DESIGN-agent-policy §7).

`MenuQPolicy`(P3′)와 **같은 인터페이스**다 — `select(obs) -> ParamAction`(메뉴 항목), `update(reward, obs)`,
`learn_batch(전이들)`, `snapshot()`/`save()`/`load()`, `greedy` 평가 모드. 표가 신경망으로 바뀐 것뿐이다
(AGILE 논문 식 14는 원래 DQN 갱신식이다).

이 환경에는 torch가 없다 → **numpy만으로** 순전파·역전파·Adam을 직접 쓴다. numpy는 패키지의 선언된
의존성이 아니므로(`pyproject.toml`의 `dependencies = []`) 이 모듈은 `pedca_sim.agent`를 import할 때
불러오지 않는다 — `from pedca_sim.agent import MenuDQNPolicy`가 처음 쓰일 때 지연 import된다.

## 망

입력 d(= 3, `use_active_sta`면 4) → ReLU 32 → ReLU 32 → 선형 K(= 메뉴 크기). 입력은 식 (12)의
(L̄, q⁹⁵, c[, 활성 STA 수])를 **고정 상수로 표준화**한 것이다: (x − center) / scale, ±5로 자름.
center·scale은 `MenuQPolicy.DEFAULT_EDGES`와 같은 388창 관측에서 잡은 값(평균 2.8 ms ± 0.5, p95 6.7 ms ±
1.5, 충돌 0.070 ± 0.015, STA 10 ± 4)이고 체크포인트에 함께 저장된다. 측정 없음(NaN 지연)은
`RewardWeights`와 같이 16 ms(정규화 1.0)로 본다.

**관측 특징 v2**(`feature_set="v2"`, 결정 22 보강 6 — `menu_rl` 독스트링): 입력 뒤에 활성 P-EDCA STA 수와 창의
DS-CTS 수가 붙는다(d = 5, `use_active_sta`면 6). 표준화 상수는 `FEATURE_CENTER_V2`·`FEATURE_SCALE_V2`(주석). 기본은 v1 —
v1의 입력·망·체크포인트는 작업 5와 같다(체크포인트 config에 `feature_set: "v1"`만 더해진다).

**관측 특징 v3**(`feature_set="v3"`, 결정 34·35·54 — `menu_rl` 독스트링 "관측 특징 v3"): 입력 여섯 = (평균 지연, 최악 VO
STA p95, 충돌률, 활성 STA, 활성 P-EDCA, DS-CTS 수신 이벤트) — 활성 STA는 언제나 들어간다. 표준화 상수는 RL 재학습 작업 묶음 2에서
실제 분포로 잡은 `FEATURE_CENTER_V3`·`FEATURE_SCALE_V3`(`menu_rl`의 주석 — 원천·방법; 2026-11-24 표준 타이밍에서 다시 뽑았다,
결정 133 ① — 13 µs 값은 `menu_rl.FEATURE_*_V3_13US`, 옛 체크포인트는 config에 실린 상수로 돈다)이고, 결정 52 비고대로 **지연 두 좌표는 로그**
(`latency_transform="log"`: (ln x − ln c) / s)다. `allow_placeholder=True`면 작업 묶음 1의 자리표시자(`FEATURE_*_V3_PLACEHOLDER`, 선형)를
고른다. 직접 준 상수의 변환은 `latency_transform`(기본 선형 — 작업 묶음 1의 직접 지정과 같다). v3 입력은 순수 Python
`menu_rl.feature_row`로 줄마다 만든다 — numpy 없는 PyPy 워커의 순전파(`menu_pyforward`)와 입력이 비트 단위로 같다.

초기화: 은닉층 He(N(0, 2/fan_in)), 출력층은 N(0, (0.01)²/fan_in)으로 작게 + **편향 = `q_init`(−7.0)** —
처음 Q가 행동 사이에 거의 같고 할인 합 수준에 있다(TabularQ의 중립 초기화와 같은 취지, `menu_rl` 독스트링).

## 학습

    y = r + γ · max_a' Q_target(s', a')
    δ = Q(s, a) − y,  손실 = 평균 Huber_κ(δ) (κ = 1) → ∂L/∂Q(s, a) = clip(δ, −κ, κ) / B

Adam(lr 1e-3, β 0.9/0.999, ε 1e-8; `optimizer="sgd"`면 θ ← θ − lr·g), 미니배치 32(재생 버퍼에서 복원 추출),
타깃망은 경사 스텝 `target_sync`(기본 50)번마다 복사. 라운드식 학습(`learn_batch`)은 전이를 버퍼에 넣고
경사 스텝 `train_steps`(기본 200)번 — 미니배치 난수는 호출자가 라운드마다 준다(결정성). 온라인
`update`는 버퍼가 배치 크기 이상이면 스텝 1번 + ε 감쇠(`MenuQPolicy`와 같은 규칙).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np

from .menu import MENU_K8, ActionMenu
from .menu_rl import (
    DEFAULT_FEATURE_SET,
    FEATURE_CENTER_V3,
    FEATURE_SCALE_V3,
    INPUT_CLIP,
    LATENCY_SATURATION_US,
    V3_LATENCY_TRANSFORM,
    check_latency_transform,
    feature_row,
    MenuPolicyBase,
    ObsFeatures,
    ObsFeaturesV2,
    Transition,
    _check_reward,
    _check_unit,
    _match_feature_set,
    _recorded_feature_set,
    check_feature_set,
    check_feature_tuple,
    resolve_use_active_sta,
)

__all__ = [
    "FEATURE_CENTER",
    "FEATURE_CENTER_V2",
    "FEATURE_SCALE",
    "FEATURE_SCALE_V2",
    "FEATURE_CENTER_V3",
    "FEATURE_CENTER_V3_PLACEHOLDER",
    "FEATURE_SCALE_V3",
    "FEATURE_SCALE_V3_PLACEHOLDER",
    "V3_LATENCY_TRANSFORM",
    "FEATURE_WIDTH",
    "MLP",
    "Adam",
    "MenuDQNPolicy",
    "ReplayBuffer",
    "SGD",
    "feature_vector",
    "huber",
    "huber_grad",
]

#: 입력 표준화 — (평균 지연 us, p95 지연 us, 충돌률, 활성 STA 수). 모듈 독스트링.
FEATURE_CENTER: tuple[float, ...] = (2_800.0, 6_700.0, 0.070, 10.0)
FEATURE_SCALE: tuple[float, ...] = (500.0, 1_500.0, 0.015, 4.0)
#: v2 입력 표준화 — v1의 넷 + (활성 P-EDCA STA 수, 창의 DS-CTS 수).
#: 활성 P-EDCA: 10 ± 4 — 최선 설정이 바뀐 것으로 측정된 밀도 축(DESIGN-agent-policy §6.6, VO 4·8·12·16)의 평균 10·
#: 표준편차 4.5를 반올림(활성 STA 수와 같은 상수). DS-CTS: 50 ± 75 — `menu_rl.DS_EDGES`와 같은 388창의 중앙값 52·
#: 표준편차 73을 반올림(기존 상수도 대략 중앙값 ± 표준편차다 — 평균 지연 2.77 ± 0.45 ms → 2.8 ± 0.5).
FEATURE_CENTER_V2: tuple[float, ...] = FEATURE_CENTER + (10.0, 50.0)
FEATURE_SCALE_V2: tuple[float, ...] = FEATURE_SCALE + (4.0, 75.0)
#: **v3 입력 표준화 — 자리표시자(PLACEHOLDER, 근거 없음)**, 작업 묶음 1의 배선 점검용(선형). 좌표 = (평균 지연 us, 최악 VO STA
#: p95 us, 충돌률, 활성 STA, 활성 P-EDCA, DS-CTS 수신 이벤트). v2 상수를 좌표 대응대로 빌렸다 — v3 분포의 근거가 아니다. 학습에는
#: `FEATURE_CENTER_V3`·`FEATURE_SCALE_V3`(`menu_rl`, 로그 지연)를 쓴다. `allow_placeholder=True`가 이 값을 고른다.
FEATURE_CENTER_V3_PLACEHOLDER: tuple[float, ...] = FEATURE_CENTER_V2
FEATURE_SCALE_V3_PLACEHOLDER: tuple[float, ...] = FEATURE_SCALE_V2
#: 특징 집합별 원값 특징 수 (`ObsFeatures` 4, `ObsFeaturesV2` 6, `ObsFeaturesV3` 6).
FEATURE_WIDTH: dict[str, int] = {"v1": 4, "v2": 6, "v3": 6}
#: 특징 집합별 기본 상수 — v3은 실제 상수(`menu_rl.FEATURE_CENTER_V3` — 로그 지연와 함께).
_DEFAULT_CENTER = {"v1": FEATURE_CENTER, "v2": FEATURE_CENTER_V2, "v3": FEATURE_CENTER_V3}
_DEFAULT_SCALE = {"v1": FEATURE_SCALE, "v2": FEATURE_SCALE_V2, "v3": FEATURE_SCALE_V3}
# LATENCY_SATURATION_US(16 ms — 측정 없는 지연의 대체값)·INPUT_CLIP(±5)은 `menu_rl`에서 온다(순수 Python 순전파와 공유).


def _features_matrix(features: Sequence[ObsFeatures] | np.ndarray, width: int = 4) -> np.ndarray:
    """특징들 → (n, width) float 배열 (NaN 그대로). width = 4(v1) 또는 6(v2)."""
    arr = np.asarray(features, dtype=float)
    if arr.ndim == 1:
        arr = arr[None, :]
    if arr.shape[1] != width:
        what = (
            "4개(평균, p95, 충돌률, 활성 STA)" if width == 4
            else f"{width}개(평균, p95, 충돌률, 활성 STA, 활성 P-EDCA, DS-CTS)"
        )
        raise ValueError(f"특징은 {what}여야 한다 (받은 모양 {arr.shape}) — 특징 집합이 다르다")
    return arr


def feature_vector(
    features: Sequence[ObsFeatures | ObsFeaturesV2] | np.ndarray,
    use_active_sta: bool,
    center: Sequence[float] | None = None,
    scale: Sequence[float] | None = None,
    *,
    feature_set: str = DEFAULT_FEATURE_SET,
    latency_transform: str | None = None,
) -> np.ndarray:
    """특징 → 망 입력 (n, d). 지연의 NaN은 16 ms, 나머지의 NaN은 center(= 0), 표준화 뒤 ±5로 자른다.

    v1: 열 (평균, p95, 충돌[, 활성 STA]). v2: v1의 열 뒤에 (활성 P-EDCA, DS-CTS). v3: 여섯 열 전부(평균, 최악 STA p95,
    충돌, 활성 STA, 활성 P-EDCA, DS-CTS 수신 이벤트 — `use_active_sta`와 무관). center·scale 기본값은 특징 집합의 것
    (`FEATURE_CENTER`/`_V2`/`_V3`). `latency_transform` None이면 v3 기본 상수일 때 "log"(`V3_LATENCY_TRANSFORM`), 그 밖은 "linear".
    v3은 줄마다 `menu_rl.feature_row`(순수 Python)로 만든다 — PyPy 워커의 입력과 비트 단위로 같다. v1·v2는 작업 5의 numpy 식 그대로다.
    """
    feature_set = check_feature_set(feature_set)
    width = FEATURE_WIDTH[feature_set]
    if latency_transform is None:
        latency_transform = V3_LATENCY_TRANSFORM if feature_set == "v3" and center is None else "linear"
    check_latency_transform(latency_transform, feature_set)
    center = _DEFAULT_CENTER[feature_set] if center is None else center
    scale = _DEFAULT_SCALE[feature_set] if scale is None else scale
    arr = _features_matrix(features, width).copy()
    center_arr = np.asarray(center, dtype=float)
    scale_arr = np.asarray(scale, dtype=float)
    if center_arr.shape != (width,) or scale_arr.shape != (width,):
        raise ValueError(f"center·scale은 {width}개여야 한다 (특징 집합 {feature_set})")
    if feature_set == "v3":
        center_t = tuple(float(c) for c in center_arr)
        scale_t = tuple(float(c) for c in scale_arr)
        return np.array(
            [feature_row(tuple(row), True, center_t, scale_t, feature_set="v3", latency_transform=latency_transform)
             for row in arr.tolist()],
            dtype=float,
        ).reshape(len(arr), width)
    for col in (0, 1):
        bad = ~np.isfinite(arr[:, col])
        arr[bad, col] = LATENCY_SATURATION_US
    for col in range(2, width):
        bad = ~np.isfinite(arr[:, col])
        arr[bad, col] = center_arr[col]
    out = np.clip((arr - center_arr) / scale_arr, -INPUT_CLIP, INPUT_CLIP)
    if feature_set == "v1":
        return out if use_active_sta else out[:, :3]
    return out if use_active_sta else out[:, [0, 1, 2, 4, 5]]


def huber(delta: np.ndarray, kappa: float = 1.0) -> np.ndarray:
    """Huber 손실 — |δ| ≤ κ면 δ²/2, 아니면 κ(|δ| − κ/2)."""
    a = np.abs(delta)
    return np.where(a <= kappa, 0.5 * delta**2, kappa * (a - 0.5 * kappa))


def huber_grad(delta: np.ndarray, kappa: float = 1.0) -> np.ndarray:
    """∂Huber/∂δ = clip(δ, −κ, κ) (DQN의 오차 자르기)."""
    return np.clip(delta, -kappa, kappa)


# ======================================================================
# MLP
# ======================================================================
class MLP:
    """완전연결 망 — 은닉층 ReLU, 출력층 선형. W_l의 모양은 (입력, 출력)."""

    def __init__(self, weights: Sequence[np.ndarray], biases: Sequence[np.ndarray]) -> None:
        if len(weights) != len(biases) or not weights:
            raise ValueError("weights와 biases는 같은 길이(≥ 1)여야 한다")
        self.weights = [np.array(w, dtype=float) for w in weights]
        self.biases = [np.array(b, dtype=float) for b in biases]
        for i, (w, b) in enumerate(zip(self.weights, self.biases)):
            if w.ndim != 2 or b.shape != (w.shape[1],):
                raise ValueError(f"층 {i}: W {w.shape}, b {b.shape} 의 모양이 맞지 않는다")
            if i and w.shape[0] != self.weights[i - 1].shape[1]:
                raise ValueError(f"층 {i}: 입력 {w.shape[0]} ≠ 앞 층 출력 {self.weights[i - 1].shape[1]}")

    @classmethod
    def init(
        cls,
        sizes: Sequence[int],
        rng: np.random.Generator,
        *,
        out_bias: float = 0.0,
        out_scale: float = 0.01,
    ) -> "MLP":
        """He 초기화(은닉층), 작은 출력층 + 편향 `out_bias` (모듈 독스트링)."""
        sizes = [int(s) for s in sizes]
        if len(sizes) < 2 or any(s < 1 for s in sizes):
            raise ValueError(f"층 크기 {sizes} — 입력·출력을 포함해 2개 이상의 양수")
        weights, biases = [], []
        last = len(sizes) - 2
        for i, (fan_in, fan_out) in enumerate(zip(sizes[:-1], sizes[1:])):
            if i < last:
                w = rng.normal(0.0, math.sqrt(2.0 / fan_in), size=(fan_in, fan_out))
                b = np.zeros(fan_out)
            else:
                w = rng.normal(0.0, out_scale / math.sqrt(fan_in), size=(fan_in, fan_out))
                b = np.full(fan_out, float(out_bias))
            weights.append(w)
            biases.append(b)
        return cls(weights, biases)

    @property
    def sizes(self) -> tuple[int, ...]:
        return (self.weights[0].shape[0],) + tuple(w.shape[1] for w in self.weights)

    def params(self) -> list[np.ndarray]:
        """[W0, b0, W1, b1, ...] — 옵티마이저가 제자리에서 고친다."""
        out: list[np.ndarray] = []
        for w, b in zip(self.weights, self.biases):
            out += [w, b]
        return out

    def copy(self) -> "MLP":
        return MLP([w.copy() for w in self.weights], [b.copy() for b in self.biases])

    def load_params(self, other: "MLP") -> None:
        """다른 망의 값을 제자리로 복사한다 (타깃망 동기화)."""
        for dst, src in zip(self.params(), other.params()):
            dst[...] = src

    def forward(self, x: np.ndarray) -> np.ndarray:
        return self.forward_cache(x)[0]

    def forward_cache(self, x: np.ndarray) -> tuple[np.ndarray, tuple[list, list]]:
        """순전파. (출력, (층별 입력, 층별 선형 출력))."""
        a = np.asarray(x, dtype=float)
        if a.ndim == 1:
            a = a[None, :]
        inputs, preacts = [], []
        last = len(self.weights) - 1
        for i, (w, b) in enumerate(zip(self.weights, self.biases)):
            inputs.append(a)
            z = a @ w + b
            preacts.append(z)
            a = np.maximum(z, 0.0) if i < last else z
        return a, (inputs, preacts)

    def backward(self, cache: tuple[list, list], grad_out: np.ndarray) -> list[np.ndarray]:
        """역전파 — ∂L/∂출력 → `params()` 순서의 기울기. ReLU의 0에서 미분은 0."""
        inputs, preacts = cache
        n = len(self.weights)
        grads_w: list[np.ndarray] = [np.empty(0)] * n
        grads_b: list[np.ndarray] = [np.empty(0)] * n
        g = np.asarray(grad_out, dtype=float)
        for i in reversed(range(n)):
            if i < n - 1:
                g = g * (preacts[i] > 0.0)
            grads_w[i] = inputs[i].T @ g
            grads_b[i] = g.sum(axis=0)
            if i > 0:
                g = g @ self.weights[i].T
        out: list[np.ndarray] = []
        for gw, gb in zip(grads_w, grads_b):
            out += [gw, gb]
        return out


# ======================================================================
# 옵티마이저
# ======================================================================
class SGD:
    """θ ← θ − lr·g."""

    name = "sgd"

    def __init__(self, lr: float) -> None:
        self.lr = float(lr)

    def step(self, params: Sequence[np.ndarray], grads: Sequence[np.ndarray]) -> None:
        for p, g in zip(params, grads):
            p -= self.lr * g

    def state_arrays(self) -> dict:
        return {}

    def state_meta(self) -> dict:
        return {}

    def load_state(self, arrays: Mapping, meta: Mapping) -> None:
        pass


class Adam:
    """Adam (Kingma & Ba) — 편향 보정 포함. 첫 스텝은 θ ← θ − lr·g/(|g| + ε)."""

    name = "adam"

    def __init__(self, lr: float = 1e-3, beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8) -> None:
        self.lr, self.beta1, self.beta2, self.eps = float(lr), float(beta1), float(beta2), float(eps)
        self.t = 0
        self.m: list[np.ndarray] | None = None
        self.v: list[np.ndarray] | None = None

    def step(self, params: Sequence[np.ndarray], grads: Sequence[np.ndarray]) -> None:
        if self.m is None:
            self.m = [np.zeros_like(p) for p in params]
            self.v = [np.zeros_like(p) for p in params]
        self.t += 1
        c1 = 1.0 - self.beta1**self.t
        c2 = 1.0 - self.beta2**self.t
        for p, g, m, v in zip(params, grads, self.m, self.v):
            m *= self.beta1
            m += (1.0 - self.beta1) * g
            v *= self.beta2
            v += (1.0 - self.beta2) * g * g
            p -= self.lr * (m / c1) / (np.sqrt(v / c2) + self.eps)

    def state_arrays(self) -> dict:
        if self.m is None:
            return {}
        out = {}
        for i, (m, v) in enumerate(zip(self.m, self.v)):
            out[f"adam_m_{i}"] = m
            out[f"adam_v_{i}"] = v
        return out

    def state_meta(self) -> dict:
        return {"t": self.t, "beta1": self.beta1, "beta2": self.beta2, "eps": self.eps}

    def load_state(self, arrays: Mapping, meta: Mapping) -> None:
        self.t = int(meta.get("t", 0))
        keys = sorted(
            (k for k in arrays if k.startswith("adam_m_")), key=lambda k: int(k.rsplit("_", 1)[1])
        )
        if keys:
            self.m = [np.array(arrays[k], dtype=float) for k in keys]
            self.v = [np.array(arrays[k.replace("adam_m_", "adam_v_")], dtype=float) for k in keys]


# ======================================================================
# 재생 버퍼
# ======================================================================
class ReplayBuffer:
    """고정 용량 고리 버퍼 — 원값 특징 `width`개(s, s'; v1 4, v2 6), 행동, 보상. 가득 차면 가장 오래된 것부터 덮는다."""

    def __init__(self, capacity: int, width: int = 4) -> None:
        if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1:
            raise ValueError(f"재생 버퍼 용량 {capacity!r} 는 1 이상의 int여야 한다")
        if width not in FEATURE_WIDTH.values():
            raise ValueError(f"재생 버퍼 특징 폭 {width!r} 는 {sorted(set(FEATURE_WIDTH.values()))} 중 하나")
        self.capacity = capacity
        self.width = width
        self.s = np.zeros((capacity, width))
        self.a = np.zeros(capacity, dtype=np.int64)
        self.r = np.zeros(capacity)
        self.s2 = np.zeros((capacity, width))
        self.size = 0
        self.pos = 0

    def __len__(self) -> int:
        return self.size

    def add(self, t: Transition) -> None:
        if len(t.features) != self.width or len(t.next_features) != self.width:
            raise ValueError(
                f"전이 특징 길이 {len(t.features)}/{len(t.next_features)} ≠ 버퍼 폭 {self.width} — 특징 집합이 다르다"
            )
        i = self.pos
        self.s[i] = t.features
        self.a[i] = t.action
        self.r[i] = t.reward
        self.s2[i] = t.next_features
        self.pos = (self.pos + 1) % self.capacity
        self.size = min(self.size + 1, self.capacity)

    def sample(self, rng: np.random.Generator, batch: int):
        """복원 추출 `batch`개 — (s, a, r, s'). 버퍼가 비어 있으면 ValueError."""
        if self.size == 0:
            raise ValueError("빈 재생 버퍼에서 표본을 뽑을 수 없다")
        idx = rng.integers(0, self.size, size=batch)
        return self.s[idx], self.a[idx], self.r[idx], self.s2[idx]

    def state_arrays(self) -> dict:
        return {"buf_s": self.s, "buf_a": self.a, "buf_r": self.r, "buf_s2": self.s2}

    def load_state(self, arrays: Mapping, size: int, pos: int) -> None:
        if arrays["buf_s"].shape != self.s.shape:
            raise ValueError(f"저장된 버퍼 모양 {arrays['buf_s'].shape} ≠ 용량 {self.s.shape}")
        self.s[...] = arrays["buf_s"]
        self.a[...] = arrays["buf_a"]
        self.r[...] = arrays["buf_r"]
        self.s2[...] = arrays["buf_s2"]
        self.size, self.pos = int(size), int(pos)


# ======================================================================
# P8 정책
# ======================================================================
def _np_rng(seed: int | None, stream: int) -> np.random.Generator:
    """seed(+ 용도 번호) → numpy 발생기. seed None이면 무작위."""
    if seed is None:
        return np.random.default_rng()
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError(f"seed={seed!r} 는 0 이상의 int 또는 None이어야 한다")
    return np.random.default_rng([seed, stream])


_INIT_STREAM = 0x1D17
_TRAIN_STREAM = 0x7EA1


class MenuDQNPolicy(MenuPolicyBase):
    """**P8** — 메뉴 인덱스를 행동으로 하는 DQN (모듈 독스트링).

    Args:
        menu: 행동 메뉴 (기본 `MENU_K8`). 출력 수 = 메뉴 크기.
        hidden: 은닉층 크기 (기본 (32, 32)).
        lr, optimizer: 학습률과 "adam"(기본)/"sgd".
        gamma: 할인율 (기본 0.9 — TabularQ와 같다).
        batch_size, buffer_size: 미니배치·재생 버퍼 용량.
        target_sync: 타깃망 복사 주기(경사 스텝 수).
        train_steps: `learn_batch`가 기본으로 도는 경사 스텝 수(라운드당).
        huber_delta: Huber κ.
        q_init: 출력층 편향의 초기값 (기본 −7.0).
        epsilon, epsilon_decay, epsilon_min: `MenuQPolicy`와 같은 의미.
        use_active_sta: 입력에 활성 STA 수를 넣는가 (기본 False — 입력 3).
        feature_center, feature_scale: 입력 표준화 상수 (기본 = 특징 집합의 것: v1 4개, v2 6개).
        seed: 탐색 난수, 망 초기화, 미니배치 난수의 seed (용도별로 갈라 쓴다).
        greedy: 평가 모드 (argmax, 동률은 낮은 인덱스, 난수 없음).
        feature_set: 관측 특징 집합 (기본 "v1"). "v2"면 입력 뒤에 활성 P-EDCA STA 수·DS-CTS 수 (모듈 독스트링).
        allow_placeholder: v3 상수를 주지 않았을 때 작업 묶음 1의 자리표시자 상수(선형)를 고른다(배선 점검용).
        latency_transform: 지연 두 좌표의 입력 변환 "linear"/"log" — None이면 v3 기본 상수일 때 "log", 그 밖은 "linear".
            v1·v2는 "linear"만.
    """

    algo = "dqn"
    #: v1 체크포인트의 형식 문자열 (작업 5 그대로 — 옛 코드도 읽는다).
    FORMAT = "menu-dqn/1"
    #: v2의 형식 문자열 — 옛 코드가 v2 체크포인트를 거부하게 한다.
    FORMAT_V2 = "menu-dqn/2"
    #: v3의 형식 문자열 — v2까지의 코드가 v3 체크포인트를 거부하게 한다.
    FORMAT_V3 = "menu-dqn/3"

    def __init__(
        self,
        menu: ActionMenu = MENU_K8,
        *,
        hidden: Sequence[int] = (32, 32),
        lr: float = 1e-3,
        optimizer: str = "adam",
        gamma: float = 0.9,
        batch_size: int = 32,
        buffer_size: int = 50_000,
        target_sync: int = 50,
        train_steps: int = 200,
        huber_delta: float = 1.0,
        q_init: float = -7.0,
        epsilon: float = 0.2,
        epsilon_decay: float = 0.995,
        epsilon_min: float = 0.01,
        use_active_sta: bool | None = None,
        feature_center: Sequence[float] | None = None,
        feature_scale: Sequence[float] | None = None,
        seed: int | None = None,
        greedy: bool = False,
        feature_set: str = DEFAULT_FEATURE_SET,
        allow_placeholder: bool = False,
        latency_transform: str | None = None,
        active_pedca: str = "member",
    ) -> None:
        feature_set = check_feature_set(feature_set)
        use_active_sta = resolve_use_active_sta(use_active_sta, feature_set)
        if feature_set == "v3" and (feature_center is None) != (feature_scale is None):
            raise ValueError("v3의 feature_center·feature_scale은 둘 다 주거나 둘 다 비워야 한다(반쪽 자리표시자 금지)")
        #: v3 표준화 상수가 자리표시자인가 (스냅샷·체크포인트 config에 `placeholder_constants`로 남는다). 상수를 주지 않으면
        #: 실제 상수(로그 지연), `allow_placeholder=True`면 자리표시자(선형)를 고른다.
        self.placeholder_constants = feature_set == "v3" and feature_center is None and bool(allow_placeholder)
        if latency_transform is None:
            latency_transform = (
                V3_LATENCY_TRANSFORM if feature_set == "v3" and feature_center is None and not allow_placeholder
                else "linear"
            )
        #: 지연 두 좌표의 입력 변환 (v1·v2 "linear", v3 실제 상수 "log").
        self.latency_transform = check_latency_transform(latency_transform, feature_set)
        if self.placeholder_constants:
            feature_center, feature_scale = FEATURE_CENTER_V3_PLACEHOLDER, FEATURE_SCALE_V3_PLACEHOLDER
        super().__init__(
            menu,
            epsilon=epsilon,
            epsilon_decay=epsilon_decay,
            epsilon_min=epsilon_min,
            use_active_sta=use_active_sta,
            seed=seed,
            greedy=greedy,
            feature_set=feature_set,
            active_pedca=active_pedca,
        )
        self.hidden = tuple(int(h) for h in hidden)
        if not self.hidden or any(h < 1 for h in self.hidden):
            raise ValueError(f"hidden={hidden!r} — 양수 크기의 은닉층이 하나 이상")
        self.lr = float(lr)
        if not self.lr > 0:
            raise ValueError(f"lr={lr} 는 양수")
        if optimizer not in ("adam", "sgd"):
            raise ValueError(f"optimizer={optimizer!r} 는 'adam' 또는 'sgd'")
        self.optimizer_name = optimizer
        self.gamma = _check_unit("gamma", gamma)
        for name, value in (("batch_size", batch_size), ("target_sync", target_sync), ("train_steps", train_steps)):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name}={value!r} 는 1 이상의 int")
        self.batch_size = batch_size
        self.target_sync = target_sync
        self.train_steps = train_steps
        self.huber_delta = float(huber_delta)
        if not self.huber_delta > 0:
            raise ValueError(f"huber_delta={huber_delta} 는 양수")
        self.q_init = float(q_init)
        if not math.isfinite(self.q_init):  # `MenuQPolicy`와 같은 검사 — NaN 편향이면 Q가 전부 NaN이 된다
            raise ValueError(f"q_init={q_init} 는 유한해야 한다")
        width = FEATURE_WIDTH[self.feature_set]
        if feature_center is None:
            feature_center = _DEFAULT_CENTER[self.feature_set]
        if feature_scale is None:
            feature_scale = _DEFAULT_SCALE[self.feature_set]
        self.feature_center = tuple(float(v) for v in feature_center)
        self.feature_scale = tuple(float(v) for v in feature_scale)
        if (
            len(self.feature_center) != width
            or len(self.feature_scale) != width
            or min(self.feature_scale) <= 0
        ):
            raise ValueError(f"feature_center·feature_scale은 {width}개(특징 집합 {self.feature_set}), scale은 양수")

        self.input_dim = (
            6 if self.feature_set == "v3"
            else (4 if self.use_active_sta else 3) + (2 if self.feature_set == "v2" else 0)
        )
        self.online = MLP.init(
            (self.input_dim, *self.hidden, len(self.menu)),
            _np_rng(seed, _INIT_STREAM),
            out_bias=self.q_init,
        )
        self.target = self.online.copy()
        self.optimizer = Adam(self.lr) if optimizer == "adam" else SGD(self.lr)
        self.buffer = ReplayBuffer(buffer_size, width)
        self.train_rng = _np_rng(seed, _TRAIN_STREAM)
        self.train_steps_done = 0
        self.last_loss = float("nan")

    # ------------------------------------------------------------------
    @property
    def format_id(self) -> str:
        """이 정책의 스냅샷·체크포인트 형식 문자열 — v1 `FORMAT`, v2 `FORMAT_V2`, v3 `FORMAT_V3`."""
        return {"v1": self.FORMAT, "v2": self.FORMAT_V2, "v3": self.FORMAT_V3}[self.feature_set]

    def vectors(self, features) -> np.ndarray:
        """특징(하나 또는 여럿) → 망 입력 (n, d)."""
        if hasattr(features, "_fields"):
            check_feature_tuple(features, self.feature_set)
        return feature_vector(
            features, self.use_active_sta, self.feature_center, self.feature_scale, feature_set=self.feature_set,
            latency_transform=self.latency_transform,
        )

    def q_values(self, features: ObsFeatures) -> list[float]:
        return self.online.forward(self.vectors(features))[0].tolist()

    def _train_choice(self, features: ObsFeatures) -> tuple[int, str]:
        row = self.q_values(features)
        best = max(row)
        ties = [i for i, value in enumerate(row) if value == best]
        if len(ties) == 1:
            return ties[0], "greedy"
        return self.rng.choice(ties), "greedy-tie"

    def _eval_choice(self, features: ObsFeatures) -> tuple[int, str]:
        row = self.q_values(features)
        return int(np.argmax(row)), "greedy"  # argmax = 동률이면 낮은 인덱스

    # ------------------------------------------------------------------
    def train_step(self, s: np.ndarray, a: np.ndarray, r: np.ndarray, s2: np.ndarray) -> float:
        """경사 스텝 한 번 (모듈 독스트링의 식). 손실(평균 Huber)을 돌려준다."""
        x = self.vectors(s)
        x2 = self.vectors(s2)
        a = np.asarray(a, dtype=np.int64)
        r = np.asarray(r, dtype=float)
        y = r + self.gamma * self.target.forward(x2).max(axis=1)
        q, cache = self.online.forward_cache(x)
        rows = np.arange(len(a))
        delta = q[rows, a] - y
        grad_out = np.zeros_like(q)
        grad_out[rows, a] = huber_grad(delta, self.huber_delta) / len(a)
        grads = self.online.backward(cache, grad_out)
        self.optimizer.step(self.online.params(), grads)
        self.train_steps_done += 1
        if self.train_steps_done % self.target_sync == 0:
            self.target.load_params(self.online)
        self.last_loss = float(huber(delta, self.huber_delta).mean())
        return self.last_loss

    def _check_transition(self, transition: Transition) -> None:
        """버퍼에 넣기 전 검사 — 보상이 유한하고 행동이 메뉴 인덱스(0..K−1의 int)이며 특징 길이가 버퍼 폭과 같은가.

        `MenuQPolicy.td_update`와 같은 행동 검사다. 이것이 없으면 음수 인덱스(−1)가 `q[rows, a]`에서 **마지막
        행동**으로 조용히 학습되고, K 이상은 버퍼를 오염시킨 뒤 경사 스텝에서야 IndexError가 난다.
        """
        _check_reward(transition.reward)
        action = transition.action
        if not isinstance(action, (int, np.integer)) or isinstance(action, bool) or not 0 <= action < len(self.menu):
            raise ValueError(f"행동 인덱스 {action!r} 가 메뉴 범위(0..{len(self.menu) - 1}) 밖이다")
        width = self.buffer.width
        if len(transition.features) != width or len(transition.next_features) != width:
            raise ValueError(
                f"전이 특징 길이 {len(transition.features)}/{len(transition.next_features)} ≠ 버퍼 폭 {width} — "
                "특징 집합이 다르다"
            )
        # v2·v3은 폭이 같다(6) — 이름 있는 튜플이면 칸 이름으로 특징 집합을 가른다.
        check_feature_tuple(transition.features, self.feature_set)
        check_feature_tuple(transition.next_features, self.feature_set)

    def _learn_one(self, transition: Transition) -> None:
        self._check_transition(transition)
        self.buffer.add(transition)
        if len(self.buffer) >= self.batch_size:
            self.train_step(*self.buffer.sample(self.train_rng, self.batch_size))

    def learn_batch(
        self,
        transitions: Iterable[Transition],
        *,
        steps: int | None = None,
        rng: np.random.Generator | None = None,
    ) -> dict:
        """전이를 버퍼에 넣고 경사 스텝 `steps`(기본 `train_steps`)번. ε는 건드리지 않는다.

        `rng`(미니배치 추출)를 주면 그것을 쓴다 — 라운드식 학습은 라운드마다 seed에서 유도한 발생기를
        넘겨 이어 달리기(`--resume`)와 한 번에 달리기가 같게 한다.
        """
        # 인자·전이를 먼저 전부 검사한다 — 잘못된 것이 있으면 버퍼를 건드리지 않고 거부(전부 아니면 무).
        steps = self.train_steps if steps is None else steps
        if not isinstance(steps, int) or isinstance(steps, bool) or steps < 0:
            raise ValueError(f"steps={steps!r} 는 0 이상의 int")
        transitions = list(transitions)
        for t in transitions:
            self._check_transition(t)
        added = 0
        for t in transitions:
            self.buffer.add(t)
            added += 1
        rng = self.train_rng if rng is None else rng
        losses = []
        if len(self.buffer):
            for _ in range(steps):
                losses.append(self.train_step(*self.buffer.sample(rng, self.batch_size)))
        return {
            "updates": len(losses),
            "added": added,
            "loss_mean": float(np.mean(losses)) if losses else float("nan"),
            "buffer": len(self.buffer),
        }

    # ------------------------------------------------------------------
    def config(self) -> dict:
        return {
            "hidden": list(self.hidden),
            "lr": self.lr,
            "optimizer": self.optimizer_name,
            "gamma": self.gamma,
            "batch_size": self.batch_size,
            "buffer_size": self.buffer.capacity,
            "target_sync": self.target_sync,
            "train_steps": self.train_steps,
            "huber_delta": self.huber_delta,
            "q_init": self.q_init,
            "epsilon": self.epsilon,
            "epsilon_decay": self.epsilon_decay,
            "epsilon_min": self.epsilon_min,
            "use_active_sta": self.use_active_sta,
            "feature_set": self.feature_set,
            "feature_center": list(self.feature_center),
            "feature_scale": list(self.feature_scale),
            # v3만 — v1·v2 체크포인트의 config 모양은 그대로다.
            **({"placeholder_constants": self.placeholder_constants, "latency_transform": self.latency_transform}
               if self.feature_set == "v3" else {}),
            # 결정 83 ②의 지원 기준만 — 멤버 기준 체크포인트의 config 모양은 그대로(`menu_rl` 독스트링 "활성 P-EDCA 기준").
            **({"active_pedca": self.active_pedca} if self.active_pedca != "member" else {}),
        }

    def snapshot(self) -> dict:
        """워커용 가벼운 스냅샷 — 설정·메뉴·온라인 망 가중치만(버퍼·옵티마이저·타깃망 없음). pickle된다."""
        return {
            "format": self.format_id,
            "algo": self.algo,
            "menu": self.menu.to_dict(),
            "config": self.config(),
            "weights": [p.copy() for p in self.online.params()],
            "train_steps_done": self.train_steps_done,
        }

    @classmethod
    def _from_config(
        cls, menu: ActionMenu, config: Mapping, *, seed, epsilon, greedy
    ) -> "MenuDQNPolicy":
        policy = cls._construct(menu, config, seed=seed, epsilon=epsilon, greedy=greedy)
        # 기록된 상수로 만든 뒤(코드의 자리표시자 값이 바뀌어도 학습 때의 상수로 돈다) 자리표시자 여부를 되살린다.
        policy.placeholder_constants = bool(config.get("placeholder_constants", False))
        return policy

    @classmethod
    def _construct(
        cls, menu: ActionMenu, config: Mapping, *, seed, epsilon, greedy
    ) -> "MenuDQNPolicy":
        return cls(
            menu,
            hidden=config["hidden"],
            lr=config["lr"],
            optimizer=config["optimizer"],
            gamma=config["gamma"],
            batch_size=config["batch_size"],
            buffer_size=config["buffer_size"],
            target_sync=config["target_sync"],
            train_steps=config["train_steps"],
            huber_delta=config["huber_delta"],
            q_init=config["q_init"],
            epsilon=config["epsilon"] if epsilon is None else epsilon,
            epsilon_decay=config["epsilon_decay"],
            epsilon_min=config["epsilon_min"],
            use_active_sta=config["use_active_sta"],
            feature_center=config["feature_center"],
            feature_scale=config["feature_scale"],
            seed=seed,
            greedy=greedy,
            feature_set=config.get("feature_set", DEFAULT_FEATURE_SET),
            # 작업 묶음 1의 v3 체크포인트(키 없음)는 자리표시자·선형이었다 — 기록된 상수와 함께 선형으로 되살린다.
            latency_transform=config.get("latency_transform", "linear"),
            active_pedca=config.get("active_pedca", "member"),
        )

    @classmethod
    def _check_format(cls, fmt, config: Mapping, feature_set: str | None, what: str) -> None:
        """형식 문자열·기록된 특징 집합·요청한 특징 집합의 정합 (`menu_rl._recorded_feature_set`)."""
        formats = (cls.FORMAT, cls.FORMAT_V2, cls.FORMAT_V3)
        if fmt not in formats:
            raise ValueError(f"MenuDQNPolicy {what} 아니다: {fmt!r} (기대 {' / '.join(formats)})")
        recorded = _recorded_feature_set(config, formats.index(fmt) + 1, "DQN")
        _match_feature_set(recorded, feature_set, "DQN")

    @staticmethod
    def _set_params(net: MLP, arrays: Sequence[np.ndarray]) -> None:
        params = net.params()
        if len(arrays) != len(params):
            raise ValueError(f"가중치 배열 수 {len(arrays)} ≠ 망의 {len(params)}")
        for dst, src in zip(params, arrays):
            src = np.asarray(src, dtype=float)
            if dst.shape != src.shape:
                raise ValueError(f"가중치 모양 {src.shape} ≠ 망의 {dst.shape}")
            dst[...] = src

    @classmethod
    def from_snapshot(
        cls,
        snapshot: Mapping,
        *,
        seed: int | None = None,
        epsilon: float | None = None,
        greedy: bool = False,
        feature_set: str | None = None,
    ) -> "MenuDQNPolicy":
        """`snapshot`의 역. `feature_set`을 주면 기록된 특징 집합과 다를 때 거부한다."""
        cls._check_format(snapshot.get("format"), snapshot.get("config", {}), feature_set, "형식이")
        menu = ActionMenu.from_dict(snapshot["menu"])
        policy = cls._from_config(menu, snapshot["config"], seed=seed, epsilon=epsilon, greedy=greedy)
        cls._set_params(policy.online, snapshot["weights"])
        policy.target.load_params(policy.online)
        policy.train_steps_done = int(snapshot.get("train_steps_done", 0))
        return policy

    def save(self, path: str | Path) -> Path:
        """전부를 npz 하나로 — 온라인·타깃 가중치, 옵티마이저 상태, 재생 버퍼, 설정(JSON), 미니배치 난수 상태.

        `load` 뒤 학습을 이어 가면 저장하지 않고 이어 간 것과 같다(테스트). 확장자는 `.npz`여야 한다
        (`np.savez`가 붙이는 것을 막기 위해 미리 확인).
        """
        path = Path(path)
        if path.suffix != ".npz":
            raise ValueError(f"DQN 체크포인트는 .npz여야 한다 (받은 값 {path})")
        meta = {
            "format": self.format_id,
            "algo": self.algo,
            "menu": self.menu.to_dict(),
            "config": self.config(),
            "train_steps_done": self.train_steps_done,
            "optimizer": self.optimizer.state_meta(),
            "buffer": {"size": self.buffer.size, "pos": self.buffer.pos},
            "train_rng": self.train_rng.bit_generator.state,
            "last_loss": None if math.isnan(self.last_loss) else self.last_loss,
        }
        arrays: dict[str, np.ndarray] = {"meta": np.array(json.dumps(meta, ensure_ascii=False))}
        for i, p in enumerate(self.online.params()):
            arrays[f"online_{i}"] = p
        for i, p in enumerate(self.target.params()):
            arrays[f"target_{i}"] = p
        arrays.update(self.optimizer.state_arrays())
        arrays.update(self.buffer.state_arrays())
        np.savez(path, **arrays)
        return path

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        seed: int | None = None,
        epsilon: float | None = None,
        greedy: bool = False,
        feature_set: str | None = None,
    ) -> "MenuDQNPolicy":
        """`save`의 역. `seed`를 주지 않으면 저장된 미니배치 난수 상태를 되살린다(탐색 난수는 seed로 새로).

        `feature_set`을 주면 기록된 특징 집합(config의 `feature_set`, 없으면 v1)과 다를 때 거부한다.
        """
        with np.load(Path(path), allow_pickle=False) as data:
            arrays = {k: data[k] for k in data.files}
        meta = json.loads(str(arrays.pop("meta")))
        cls._check_format(meta.get("format"), meta.get("config", {}), feature_set, "체크포인트가")
        menu = ActionMenu.from_dict(meta["menu"])
        policy = cls._from_config(menu, meta["config"], seed=seed, epsilon=epsilon, greedy=greedy)
        n = len(policy.online.params())
        cls._set_params(policy.online, [arrays[f"online_{i}"] for i in range(n)])
        cls._set_params(policy.target, [arrays[f"target_{i}"] for i in range(n)])
        policy.optimizer.load_state(arrays, meta.get("optimizer", {}))
        policy.buffer.load_state(arrays, meta["buffer"]["size"], meta["buffer"]["pos"])
        policy.train_steps_done = int(meta.get("train_steps_done", 0))
        if seed is None and meta.get("train_rng"):
            policy.train_rng.bit_generator.state = meta["train_rng"]
        loss = meta.get("last_loss")
        policy.last_loss = float("nan") if loss is None else float(loss)
        return policy
