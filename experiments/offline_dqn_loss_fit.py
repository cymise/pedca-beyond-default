"""DQN 손실 척도 진단 — 6-2 DQN 정책의 학습 전이에 새 신경망을 손실 변형별로 다시 맞춘다(시뮬레이션 없음).

근거: docs/PREREG-rl-capture-followup-2026-11-26.md §3 "0단계: 오프라인 맞춤", docs/REVIEW-rl-capture-2026-11-26.md §4.
가설: 학습된 DQN이 저밀도 상태에서 진입에 덜 다치는 항목을 고르지 못한 것은 손실이 Huber κ 1(TD 오차를 ±1로 자름)인데 보상은
척도 조정 없이 쓰였기 때문(중앙값 −1.89, 최소 −30.46)일 수 있다. 그러면 드문 진입 벌점(경계 관측은 저밀도 정상 상태와 같다)이
평균이 아니라 중앙값 쪽으로 다뤄져 BE5 항목들이 거의 같아진다.

## 변형 (PREREG §3)

- **A** 학습 때와 같음 — 보상 그대로, `huber_delta` 1.0.
- **B** 보상 그대로, 오차 자르기 없음 — `huber_delta` = `UNCLIPPED_DELTA`(1e9). 보상 범위(최소 −30.46)와 Q 범위(수십) 안의
  |δ|는 이 값에 닿지 않으므로 Huber ≡ ½δ²(제곱 손실)이다. 맞춘 뒤 전 전이의 |δ| 최댓값을 함께 적는다.
- **C** 보상 ÷ 32, `huber_delta` 1.0. 32 = 측정 최소 보상의 크기 30.46 이상인 가장 작은 2의 거듭제곱(REVIEW §1).
  출력층 편향 초기값 `q_init`도 같은 32로 나눈다(−24 → −0.75). `q_init`의 근거가 "보상 수준 ÷ (1 − γ)"(결정 81·86,
  `menu_rl.V3_Q_INIT_TABQ`)이므로 같은 규칙을 나눈 보상에 적용한 것이다. 나누지 않으면 Adam lr 1e-3이 편향을 스텝당 약 lr만
  움직여(train_menu_rl 독스트링) 16,000 스텝 안에 −24에서 −0.75 근처로 오지 못할 수 있다.
- **C_q24**(보조) 보상 ÷ 32, κ 1.0, `q_init`는 나누지 않음(−24) — 위 선택이 결과를 바꾸는지 보는 대조. 사전 등록의 세 변형 밖이다.

나머지는 학습과 같다: 같은 `MenuDQNPolicy` 클래스와 생성 인자(`train_menu_rl.make_policy`를 config.json에서 그대로 따른다 —
은닉 32·32, Adam lr 1e-3, γ 0.9, 배치 32, 버퍼 50,000, 타깃망 50스텝마다, 입력 표준화 v3·로그 지연·활성 P-EDCA 지원 기준),
망 초기화 seed `derive_seed(seed, "menu-rl-init")`(변형 사이 같음), `MenuDQNPolicy.train_step` 그대로(종료 처리 없음 — 학습도
마지막 결정의 s'에서 부트스트랩한다).

## 맞춤 일정 두 가지

- **uniform**(지시한 주 일정): 정책의 전이 전부(11,200개)를 버퍼에 넣고 경사 스텝 = 라운드 수 × `dqn_steps`(80 × 200 = 16,000,
  학습의 총 학습기 스텝과 같다)을 균등 복원 추출로 돈다. 미니배치 난수는 `derive_seed(seed, "offline-dqn-loss-fit-uniform")` —
  변형 사이 같다(공통 난수).
- **replay**: 학습 그대로 라운드마다 그 라운드의 전이 140개를 넣고 `dqn_steps`번, 미니배치 난수 `derive_seed(seed,
  "menu-rl-dqn-train", r)`(`train_menu_rl.learn`). 변형 A는 학습된 `final.npz`의 가중치를 부동소수 오차 안에서 재현한다
  (요약에 최대 차이를 적는다). 이것은 "같은 자료 흐름을 다른 손실로 학습했다면"이고 자료 자체는 학습된 정책의 행동으로 모인
  것이다(오프라인 — 행동이 바뀌면 모일 자료도 바뀐다는 점은 이 진단 밖).

## 탐침 상태와 출력

탐침 = 첫 조성이 VO4·BE12인 에피소드(`S3T-vo4_be12-…`, BE 짝 둘)의 step 3–7 관측(중복 제거 없음). step 3–6은 저밀도 정상
상태, step 7은 경계 결정(관측은 저밀도와 같다). 정책 × 일정 × 변형마다: 탐침의 greedy 항목이 진입에 약한 무리(M6·M3 계열,
-be5 포함) / 덜 다치는 무리(M1·M4 계열, -be5 포함, OFF) / 그 밖(M7·M8 계열)인 비율, 최상위 항목 분포, 탐침 평균
Q(M1-be5) − Q(M6-be5)(각 변형 자기 척도, C는 ×32도), 학습된 `final.npz` greedy와의 일치율, 맞춘 뒤 전 전이의 |δ| > 1 비율.

    python3 experiments/offline_dqn_loss_fit.py \\
        --runs-root experiments/results/std16/6-2_main_rl_20261123 \\
        --out experiments/results/std16/offline_dqn_loss_fit_20261126

결과는 `summary.json`·`summary.md`·`per_policy.csv`. seed가 고정이라 같은 입력이면 같은 값이다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from pedca_sim.agent.menu import ActionMenu  # noqa: E402
from pedca_sim.agent.menu_dqn import MenuDQNPolicy  # noqa: E402
from pedca_sim.agent.menu_rl import ObsFeaturesV3, Transition  # noqa: E402
from pedca_sim.rng import derive_seed  # noqa: E402

#: 오차 자르기 없음(B)의 κ — 모듈 독스트링. 맞춘 뒤 |δ| 최댓값을 요약에 적어 닿지 않았음을 보인다.
UNCLIPPED_DELTA = 1e9
#: C의 보상 나눗수 — 측정 최소 보상 −30.46(REVIEW-rl-capture-2026-11-26 §1) 이상인 가장 작은 2의 거듭제곱(PREREG §3).
REWARD_DIVISOR = 32.0


@dataclass(frozen=True)
class Variant:
    """손실 변형 — 보상 나눗수, Huber κ, q_init 나눗수(모듈 독스트링)."""

    name: str
    reward_divisor: float
    huber_delta: float
    q_init_divisor: float
    note: str


VARIANTS: dict[str, Variant] = {
    "A": Variant("A", 1.0, 1.0, 1.0, "학습 때와 같음(보상 그대로, κ 1)"),
    "B": Variant("B", 1.0, UNCLIPPED_DELTA, 1.0, "보상 그대로, 오차 자르기 없음(κ 1e9 ≡ 제곱 손실)"),
    "C": Variant("C", REWARD_DIVISOR, 1.0, REWARD_DIVISOR, "보상 ÷ 32, κ 1, q_init ÷ 32"),
    "C_q24": Variant("C_q24", REWARD_DIVISOR, 1.0, 1.0, "보조: 보상 ÷ 32, κ 1, q_init 그대로"),
}
DEFAULT_VARIANTS = ("A", "B", "C", "C_q24")
SCHEDULES = ("uniform", "replay")
#: uniform 일정의 미니배치 난수 이름 — 새 이름이라 학습 난수와 겹치지 않는다.
UNIFORM_LABEL = "offline-dqn-loss-fit-uniform"
#: 학습과 같은 이름(`train_menu_rl.make_policy`·`learn`).
INIT_LABEL = "menu-rl-init"
TRAIN_LABEL = "menu-rl-dqn-train"

#: 관측 열(`transitions.csv`) — `ObsFeaturesV3` 순서.
S_COLUMNS = ("s_mean_us", "s_worst_p95_us", "s_coll", "s_active", "s_active_pedca", "s_ds_rx")
S2_COLUMNS = tuple("s2" + c[1:] for c in S_COLUMNS)
#: 탐침 = 첫 조성이 이것인 에피소드의 step 3–7(PREREG §3, 지시문).
PROBE_FIRST_COMPOSITION = "vo4_be12"
PROBE_STEPS = (3, 4, 5, 6, 7)
BOUNDARY_STEP = 7
#: 무리(PREREG §3 — REVIEW §2-1): 진입에 약함 = M6·M3 계열, 덜 다침 = M1·M4 계열과 OFF, 그 밖 = M7·M8 계열.
SENSITIVE_BASES = frozenset({"M6", "M3"})
ROBUST_BASES = frozenset({"M1", "M4", "OFF"})
GAP_ITEMS = ("M1-be5", "M6-be5")
PROBE_GROUPS = ("all", "steady", "boundary")


def item_family(name: str) -> str:
    """메뉴 항목 이름 → "sensitive"/"robust"/"other". `-be5` 꼬리는 같은 계열로 본다."""
    base = name.split("-be", 1)[0]
    if base in SENSITIVE_BASES:
        return "sensitive"
    if base in ROBUST_BASES:
        return "robust"
    return "other"


# ======================================================================
# 자료
# ======================================================================
@dataclass
class RunData:
    """한 정책의 학습 전이(파일 순서 = 학습 때 버퍼에 들어간 순서)."""

    name: str
    cfg: dict
    s: np.ndarray        # (n, 6) 원값 관측
    a: np.ndarray        # (n,) 메뉴 인덱스
    r: np.ndarray        # (n,) 보상(원척도)
    s2: np.ndarray       # (n, 6)
    rounds: np.ndarray   # (n,)
    steps: np.ndarray    # (n,)
    first_comp: np.ndarray  # (n,) 첫 조성 문자열
    second_comp: np.ndarray  # (n,) 둘째 조성 문자열(보고용)

    @property
    def menu(self) -> ActionMenu:
        return ActionMenu.from_dict(self.cfg["menu"])

    @property
    def names(self) -> list[str]:
        return [item["name"] for item in self.cfg["menu"]["items"]]


def compositions(scenario: str) -> tuple[str, str]:
    """`S3T-vo4_be12-vo12_be0` → (`vo4_be12`, `vo12_be0`)."""
    parts = scenario.split("-")
    if len(parts) != 3 or parts[0] != "S3T":
        raise ValueError(f"S3T 시나리오 이름이 아니다: {scenario!r}")
    return parts[1], parts[2]


def load_run(run_dir: Path) -> RunData:
    """`config.json` + `transitions.csv` → `RunData`. DQN·s3train·v3 설정만 받는다."""
    run_dir = Path(run_dir)
    cfg = json.loads((run_dir / "config.json").read_text())
    if cfg.get("algo") != "dqn" or cfg.get("feature_set") != "v3":
        raise ValueError(f"{run_dir}: DQN·관측 v3 설정이 아니다")
    with open(run_dir / "transitions.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"{run_dir}: 전이가 없다")
    missing = [c for c in (*S_COLUMNS, *S2_COLUMNS, "round", "step", "action", "reward", "scenario") if c not in rows[0]]
    if missing:
        raise ValueError(f"{run_dir}/transitions.csv에 열이 없다: {missing}")
    s = np.array([[float(row[c]) for c in S_COLUMNS] for row in rows])
    s2 = np.array([[float(row[c]) for c in S2_COLUMNS] for row in rows])
    a = np.array([int(row["action"]) for row in rows], dtype=np.int64)
    r = np.array([float(row["reward"]) for row in rows])
    k = len(cfg["menu"]["items"])
    if a.min() < 0 or a.max() >= k:
        raise ValueError(f"{run_dir}: 행동 인덱스가 메뉴(K = {k}) 밖이다")
    return RunData(
        name=run_dir.name,
        cfg=cfg,
        s=s,
        a=a,
        r=r,
        s2=s2,
        rounds=np.array([int(row["round"]) for row in rows], dtype=np.int64),
        steps=np.array([int(row["step"]) for row in rows], dtype=np.int64),
        first_comp=np.array([compositions(row["scenario"])[0] for row in rows]),
        second_comp=np.array([compositions(row["scenario"])[1] for row in rows]),
    )


def check_against_checkpoint(run: RunData, final_path: Path) -> dict:
    """`final.npz`의 재생 버퍼가 `transitions.csv`와 같은 순서·값인지(학습이 본 자료가 이것인지) 확인한다."""
    with np.load(final_path, allow_pickle=False) as data:
        meta = json.loads(str(data["meta"]))
        n = int(meta["buffer"]["size"])
        same = (
            n == len(run.r)
            and np.array_equal(data["buf_s"][:n], run.s, equal_nan=True)
            and np.array_equal(data["buf_s2"][:n], run.s2, equal_nan=True)
            and np.array_equal(data["buf_a"][:n], run.a)
            and np.array_equal(data["buf_r"][:n], run.r)
        )
    return {
        "buffer_matches_transitions": bool(same),
        "buffer_size": n,
        "huber_delta": meta["config"]["huber_delta"],
        "train_steps_done": int(meta["train_steps_done"]),
    }


def probe_mask(run: RunData, group: str = "all") -> np.ndarray:
    """탐침 행 — 첫 조성 VO4·BE12, step 3–7(`steady` 3–6, `boundary` 7)."""
    steps = {"all": PROBE_STEPS, "steady": PROBE_STEPS[:-1], "boundary": (BOUNDARY_STEP,)}[group]
    return (run.first_comp == PROBE_FIRST_COMPOSITION) & np.isin(run.steps, steps)


# ======================================================================
# 맞춤
# ======================================================================
def build_policy(cfg: Mapping, variant: Variant) -> MenuDQNPolicy:
    """`train_menu_rl.make_policy`(DQN 갈래)와 같은 생성 인자 + 변형의 κ·q_init."""
    pol = cfg["policy"]
    return MenuDQNPolicy(
        ActionMenu.from_dict(cfg["menu"]),
        hidden=pol["hidden"],
        lr=pol["lr"],
        gamma=pol["gamma"],
        batch_size=pol["batch_size"],
        buffer_size=pol["buffer_size"],
        target_sync=pol["target_sync"],
        train_steps=cfg["dqn_steps"],
        q_init=pol["q_init"] / variant.q_init_divisor,
        epsilon=cfg["epsilon"]["start"],
        use_active_sta=cfg["use_active_sta"],
        seed=derive_seed(cfg["seed"], INIT_LABEL),
        feature_set=cfg["feature_set"],
        active_pedca="capable" if cfg.get("active_pedca_capable") else "member",
        allow_placeholder=bool(cfg.get("allow_placeholder_constants", False)),
        huber_delta=variant.huber_delta,
    )


def _transitions(run: RunData, idx: np.ndarray, divisor: float) -> list[Transition]:
    return [
        Transition(ObsFeaturesV3(*run.s[i]), int(run.a[i]), float(run.r[i]) / divisor, ObsFeaturesV3(*run.s2[i]))
        for i in idx
    ]


def total_steps(run: RunData) -> int:
    """학습의 총 학습기 스텝 = 라운드 수 × `dqn_steps`."""
    return len(np.unique(run.rounds)) * int(run.cfg["dqn_steps"])


def fit(run: RunData, variant: Variant, schedule: str, *, steps: int | None = None) -> MenuDQNPolicy:
    """새 망을 `run`의 전이에 맞춘다 — 모듈 독스트링 "맞춤 일정 두 가지". `steps`는 uniform 총 스텝(기본 `total_steps`)."""
    policy = build_policy(run.cfg, variant)
    seed = int(run.cfg["seed"])
    if schedule == "replay":
        if steps is not None:
            raise ValueError("replay 일정은 학습의 라운드·스텝을 그대로 쓴다 — steps를 주지 않는다")
        for rnd in np.unique(run.rounds):
            idx = np.flatnonzero(run.rounds == rnd)
            rng = np.random.default_rng(derive_seed(seed, TRAIN_LABEL, int(rnd)))
            policy.learn_batch(_transitions(run, idx, variant.reward_divisor), steps=int(run.cfg["dqn_steps"]), rng=rng)
    elif schedule == "uniform":
        n_steps = total_steps(run) if steps is None else int(steps)
        rng = np.random.default_rng(derive_seed(seed, UNIFORM_LABEL))
        idx = np.arange(len(run.r))
        policy.learn_batch(_transitions(run, idx, variant.reward_divisor), steps=n_steps, rng=rng)
    else:
        raise ValueError(f"일정 {schedule!r} 는 {SCHEDULES} 중 하나")
    return policy


def q_matrix(policy: MenuDQNPolicy, features: np.ndarray) -> np.ndarray:
    """원값 관측 (n, 6) → Q (n, K) — 온라인 망."""
    if len(features) == 0:
        return np.zeros((0, len(policy.menu)))
    return policy.online.forward(policy.vectors(features))


def td_errors(policy: MenuDQNPolicy, run: RunData, divisor: float) -> np.ndarray:
    """맞춘 망(온라인·타깃)으로 전 전이의 δ = Q(s, a) − (r/÷ + γ max Q_target(s')) — `train_step`과 같은 식."""
    y = run.r / divisor + policy.gamma * policy.target.forward(policy.vectors(run.s2)).max(axis=1)
    q = policy.online.forward(policy.vectors(run.s))
    return q[np.arange(len(run.a)), run.a] - y


# ======================================================================
# 요약
# ======================================================================
def choice_stats(q: np.ndarray, names: Sequence[str], gap_scale: float = 1.0) -> dict:
    """탐침 Q → 무리 비율·항목 분포·Q 간격(M1-be5 − M6-be5). argmax 동률은 낮은 인덱스(`_eval_choice`와 같다)."""
    n = len(q)
    greedy = np.argmax(q, axis=1) if n else np.zeros(0, dtype=int)
    counts = Counter(names[i] for i in greedy)
    fam = Counter(item_family(names[i]) for i in greedy)
    i1, i6 = names.index(GAP_ITEMS[0]), names.index(GAP_ITEMS[1])
    gap = q[:, i1] - q[:, i6] if n else np.zeros(0)
    top = max(names, key=lambda nm: (counts.get(nm, 0), -names.index(nm))) if n else ""
    return {
        "n": n,
        "frac_sensitive": fam.get("sensitive", 0) / n if n else math.nan,
        "frac_robust": fam.get("robust", 0) / n if n else math.nan,
        "frac_other": fam.get("other", 0) / n if n else math.nan,
        "counts": {nm: counts.get(nm, 0) for nm in names},
        "top_item": top,
        "top_frac": counts.get(top, 0) / n if n else math.nan,
        "q_gap_mean": float(gap.mean()) if n else math.nan,
        "q_gap_mean_rescaled": float(gap.mean() * gap_scale) if n else math.nan,
        "greedy": greedy,
    }


def analyse_policy(run_dir: Path, schedules: Sequence[str], variants: Sequence[str], *, log=print) -> dict:
    """정책 하나 — 학습된 정책과 일정 × 변형의 탐침 통계."""
    run = load_run(run_dir)
    names = run.names
    for item in GAP_ITEMS:
        if item not in names:
            raise ValueError(f"{run_dir}: 메뉴에 {item}가 없다")
    ckpt = check_against_checkpoint(run, run_dir / "final.npz")
    masks = {g: probe_mask(run, g) for g in PROBE_GROUPS}
    trained = MenuDQNPolicy.load(run_dir / "final.npz", greedy=True)
    trained_greedy = {}
    out: dict = {"policy": run.name, "seed": int(run.cfg["seed"]), "checkpoint": ckpt,
                 "n_transitions": int(len(run.r)), "total_steps": total_steps(run),
                 "probe_counts": {g: int(m.sum()) for g, m in masks.items()},
                 "probe_counts_by_second": {f"{PROBE_FIRST_COMPOSITION}>{k}": int(v) for k, v in sorted(
                     Counter(run.second_comp[masks["all"]].tolist()).items())},
                 "results": []}
    for g, m in masks.items():
        st = choice_stats(q_matrix(trained, run.s[m]), names)
        trained_greedy[g] = st.pop("greedy")
        out["results"].append({"schedule": "trained", "variant": "final.npz", "group": g, **st,
                               "agree_trained": 1.0, "agree_trained_family": 1.0,
                               "clip_frac": math.nan, "max_abs_td": math.nan,
                               "max_weight_diff_vs_final": 0.0, "wall_s": 0.0})
    final_weights = [p.copy() for p in trained.online.params()]
    for schedule in schedules:
        for vname in variants:
            variant = VARIANTS[vname]
            t0 = time.perf_counter()
            policy = fit(run, variant, schedule)
            wall = time.perf_counter() - t0
            delta = td_errors(policy, run, variant.reward_divisor)
            wdiff = max(float(np.max(np.abs(p - f))) for p, f in zip(policy.online.params(), final_weights))
            for g, m in masks.items():
                st = choice_stats(q_matrix(policy, run.s[m]), names, gap_scale=variant.reward_divisor)
                greedy = st.pop("greedy")
                agree = float(np.mean(greedy == trained_greedy[g])) if len(greedy) else math.nan
                out["results"].append({
                    "schedule": schedule, "variant": vname, "group": g, **st, "agree_trained": agree,
                    "agree_trained_family": _family_agreement(greedy, trained_greedy[g], names),
                    "clip_frac": float(np.mean(np.abs(delta) > 1.0)), "max_abs_td": float(np.max(np.abs(delta))),
                    "max_weight_diff_vs_final": wdiff, "wall_s": wall,
                })
            log(f"  {run.name} {schedule:7s} {vname:5s} {wall:5.1f} s")
    return out


def _family_agreement(greedy: np.ndarray, reference: np.ndarray, names: Sequence[str]) -> float:
    """두 greedy 선택의 무리(약함·덜 다침·그 밖)가 같은 탐침 비율."""
    if not len(greedy):
        return math.nan
    return float(np.mean([item_family(names[i]) == item_family(names[j]) for i, j in zip(greedy, reference)]))


def pool(policies: Sequence[dict], names: Sequence[str]) -> list[dict]:
    """정책을 합친 값 — 무리 비율은 탐침 수 가중(전체 개수 합), Q 간격은 탐침 가중 평균, 일치율도 탐침 가중."""
    keys = []
    for row in policies[0]["results"]:
        keys.append((row["schedule"], row["variant"], row["group"]))
    pooled = []
    for key in keys:
        rows = [r for p in policies for r in p["results"] if (r["schedule"], r["variant"], r["group"]) == key]
        n = sum(r["n"] for r in rows)
        counts = {nm: sum(r["counts"][nm] for r in rows) for nm in names}
        fam = Counter()
        for nm, c in counts.items():
            fam[item_family(nm)] += c
        w = lambda field: sum(r[field] * r["n"] for r in rows) / n if n else math.nan  # noqa: E731
        pooled.append({
            "schedule": key[0], "variant": key[1], "group": key[2], "n": n,
            "frac_sensitive": fam["sensitive"] / n if n else math.nan,
            "frac_robust": fam["robust"] / n if n else math.nan,
            "frac_other": fam["other"] / n if n else math.nan,
            "counts": counts,
            "q_gap_mean": w("q_gap_mean"),
            "q_gap_mean_rescaled": w("q_gap_mean_rescaled"),
            "agree_trained": w("agree_trained"),
            "agree_trained_family": w("agree_trained_family"),
            "top_items": [r["top_item"] for r in rows],
            "q_gap_by_policy": [r["q_gap_mean_rescaled"] for r in rows],
            "policies_gap_positive": sum(r["q_gap_mean"] > 0 for r in rows),
            "clip_frac_mean": float(np.mean([r["clip_frac"] for r in rows])),
            "max_abs_td": float(np.max([r["max_abs_td"] for r in rows])),
            "max_weight_diff_vs_final": float(np.max([r["max_weight_diff_vs_final"] for r in rows])),
        })
    return pooled


CSV_FIELDS = ("policy", "seed", "schedule", "variant", "group", "n", "frac_sensitive", "frac_robust", "frac_other",
              "top_item", "top_frac", "q_gap_mean", "q_gap_mean_rescaled", "agree_trained", "agree_trained_family", "clip_frac", "max_abs_td",
              "max_weight_diff_vs_final", "wall_s")


def write_outputs(out_dir: Path, policies: list[dict], pooled: list[dict], meta: dict) -> None:
    """`summary.json`·`summary.md`·`per_policy.csv`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    names = meta["menu_names"]
    with open(out_dir / "per_policy.csv", "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([*CSV_FIELDS, *(f"n_{nm}" for nm in names)])
        for p in policies:
            for r in p["results"]:
                row = {"policy": p["policy"], "seed": p["seed"], **r}
                writer.writerow([_fmt(row[f]) for f in CSV_FIELDS] + [r["counts"][nm] for nm in names])
    (out_dir / "summary.json").write_text(json.dumps(
        {"meta": meta, "pooled": pooled, "policies": policies}, ensure_ascii=False, indent=1, default=_json_default))
    (out_dir / "summary.md").write_text(render_md(policies, pooled, meta))


def _fmt(v):
    if isinstance(v, float):
        return "" if math.isnan(v) else f"{v:.6g}"
    return v


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(type(o))


def render_md(policies: list[dict], pooled: list[dict], meta: dict) -> str:
    """요약 표(한국어). 해석은 싣지 않는다 — 수치만."""
    lines = [
        "# DQN 손실 척도 오프라인 맞춤 (PREREG-rl-capture-followup-2026-11-26 §3, 0단계)",
        "",
        f"- 입력: `{meta['runs_root']}` 의 {', '.join(p['policy'] for p in policies)}",
        f"- 변형: " + "; ".join(f"**{v}** {VARIANTS[v].note}" for v in meta["variants"]),
        f"- 일정: uniform(전 전이 균등 추출, 총 스텝 {policies[0]['total_steps']}) · replay(학습 라운드 순서·난수 그대로)",
        f"- 탐침: 첫 조성 VO4·BE12 에피소드의 step 3–7. 정책당 탐침 수 "
        + ", ".join(f"{p['policy'].split('_')[-1]} {p['probe_counts']['all']}" for p in policies)
        + f" (합 {sum(p['probe_counts']['all'] for p in policies)})",
        "- 무리: 약함 = M6·M3 계열(-be5 포함), 덜 다침 = M1·M4 계열(-be5 포함)·OFF, 그 밖 = M7·M8 계열",
        "- Q 간격 = 탐침 평균 Q(M1-be5) − Q(M6-be5). '×÷' 열은 C 변형을 ×32로 되돌린 값(A·B는 같다). 양수면 M1-be5가 위",
        f"- 벽시계 합 {meta['wall_s']:.0f} s, numpy {meta['numpy']}",
        "",
    ]
    for group, title in (("all", "탐침 전체(step 3–7)"), ("steady", "저밀도 정상(step 3–6)"), ("boundary", "경계(step 7)")):
        lines += [f"## {title}", "",
                  "| 일정 | 변형 | 탐침 | 약함 % | 덜 다침 % | 그 밖 % | Q 간격(자기 척도) | Q 간격 ×÷ | 간격>0 정책 수 | 학습 정책과 항목 일치 % | 무리 일치 % | 정책별 최상위 항목(s1…s10) |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for r in pooled:
            if r["group"] != group:
                continue
            lines.append(
                f"| {r['schedule']} | {r['variant']} | {r['n']} | {100 * r['frac_sensitive']:.1f} | "
                f"{100 * r['frac_robust']:.1f} | {100 * r['frac_other']:.1f} | {r['q_gap_mean']:+.3f} | "
                f"{r['q_gap_mean_rescaled']:+.3f} | {r['policies_gap_positive']}/{len(r['top_items'])} | "
                f"{100 * r['agree_trained']:.1f} | {100 * r['agree_trained_family']:.1f} | {' '.join(r['top_items'])} |")
        lines.append("")
    lines += ["## 맞춤 진단", "",
              "| 일정 | 변형 | 전 전이 |δ| > 1 비율(정책 평균) | 전 전이 |δ| 최댓값 | final.npz 가중치와 최대 차이 |",
              "|---|---|---:|---:|---:|"]
    for r in pooled:
        if r["group"] == "all" and r["schedule"] != "trained":
            lines.append(f"| {r['schedule']} | {r['variant']} | {r['clip_frac_mean']:.3f} | {r['max_abs_td']:.2f} | "
                         f"{r['max_weight_diff_vs_final']:.3g} |")
    lines += ["", "## 탐침 최상위 항목 분포(탐침 전체, 정책 합)", "",
              "| 일정 | 변형 | " + " | ".join(meta["menu_names"]) + " |",
              "|---|---|" + "---:|" * len(meta["menu_names"])]
    for r in pooled:
        if r["group"] == "all":
            lines.append(f"| {r['schedule']} | {r['variant']} | "
                         + " | ".join(str(r["counts"][nm]) for nm in meta["menu_names"]) + " |")
    lines += ["", "## 정책별 Q 간격(탐침 전체, C는 ×32)", "",
              "| 일정 | 변형 | " + " | ".join(p["policy"].split("_")[-1] for p in policies) + " |",
              "|---|---|" + "---:|" * len(policies)]
    for r in pooled:
        if r["group"] == "all":
            lines.append(f"| {r['schedule']} | {r['variant']} | "
                         + " | ".join(f"{g:+.2f}" for g in r["q_gap_by_policy"]) + " |")
    lines += ["", "## 자료 확인", ""]
    for p in policies:
        c = p["checkpoint"]
        lines.append(f"- {p['policy']}: 전이 {p['n_transitions']}, final.npz 버퍼 일치 {c['buffer_matches_transitions']}, "
                     f"κ {c['huber_delta']}, 학습 스텝 {c['train_steps_done']}, 탐침 둘째 조성 {p['probe_counts_by_second']}")
    return "\n".join(lines) + "\n"


def parse_seeds(text: str) -> list[int]:
    """"1-10" 또는 "1,3,5" → seed 목록."""
    out: list[int] = []
    for part in text.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            out += list(range(int(lo), int(hi) + 1))
        else:
            out.append(int(part))
    return out


def main(argv: Sequence[str] | None = None) -> dict:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs-root", type=Path, required=True, help="6-2 학습 결과 폴더(main_dqn_s{seed}/를 담음)")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seeds", default="1-10")
    p.add_argument("--schedules", default=",".join(SCHEDULES))
    p.add_argument("--variants", default=",".join(DEFAULT_VARIANTS))
    args = p.parse_args(argv)
    schedules = [s for s in args.schedules.split(",") if s]
    variants = [v for v in args.variants.split(",") if v]
    for s in schedules:
        if s not in SCHEDULES:
            p.error(f"일정 {s!r} 는 {SCHEDULES} 중 하나")
    for v in variants:
        if v not in VARIANTS:
            p.error(f"변형 {v!r} 는 {tuple(VARIANTS)} 중 하나")
    t0 = time.perf_counter()
    policies = []
    for seed in parse_seeds(args.seeds):
        run_dir = args.runs_root / f"main_dqn_s{seed}"
        print(f"{run_dir.name} …", flush=True)
        policies.append(analyse_policy(run_dir, schedules, variants))
    names = [item["name"] for item in json.loads((args.runs_root / f"main_dqn_s{parse_seeds(args.seeds)[0]}"
                                                  / "config.json").read_text())["menu"]["items"]]
    pooled = pool(policies, names)
    meta = {
        "runs_root": str(args.runs_root), "seeds": parse_seeds(args.seeds), "schedules": schedules,
        "variants": variants, "variant_defs": {v: VARIANTS[v].__dict__ for v in variants},
        "reward_divisor": REWARD_DIVISOR, "unclipped_delta": UNCLIPPED_DELTA, "uniform_label": UNIFORM_LABEL,
        "menu_names": names, "wall_s": time.perf_counter() - t0, "numpy": np.__version__,
        "doc": "docs/PREREG-rl-capture-followup-2026-11-26.md §3",
    }
    write_outputs(args.out, policies, pooled, meta)
    print(f"→ {args.out} ({meta['wall_s']:.0f} s)")
    return {"meta": meta, "pooled": pooled, "policies": policies}


if __name__ == "__main__":
    main()
