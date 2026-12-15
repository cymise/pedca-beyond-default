"""관측 특징 v3의 상수 도출과 `rl_series` 재구성 증명 (RL 재학습 작업 묶음 2 A, DESIGN-agent-policy §7.14).

두 명령:

- `derive` — 메뉴 v2 S3 상한 러너(결정 53)의 **선택 단계 16000 B 기록**(정적 3조성 + S3a·S3b 전환, 메뉴 v2 × BE AIFSN 14항목,
  seed 1–3)에서 1 s 미끄럼 창(500 ms마다, 결정 38)의 관측 좌표를 `pedca_sim.agent.rl_series`로 다시 계산하고, 같은 규칙(사분위·
  중앙값·표준편차를 유효숫자 2자리로 반올림 — 아래)으로 TabularQ 칸 경계·DQN 표준화 상수·q_init을 낸다. 코드의 상수
  (`menu_rl.V3_EDGES`, `menu_dqn.FEATURE_CENTER_V3`·`FEATURE_SCALE_V3`, `menu_rl.V3_Q_INIT`)와 같은지 확인한다(`--check`;
  `--against 13us`면 13 µs 시기의 값 `menu_rl.*_13US`와).
- `prove` — 짧은 실제 실행을 온라인 env(500 ms 결정·1 s 창·관측 v3·보상 v3·결정 67)로 돌리면서 같은 실행의 `rl_series`를
  러너와 같은 정의로 떠서, 관측 시각마다 좌표를 맞댄다(PyPy에서 빠르다). DS-CTS 수신 이벤트의 창 귀속 차이(시작 vs 끝)를 센다.

## 상수 규칙 (v1·v2를 잡은 방식 — DESIGN-agent-policy §7.2·§7.11 — 을 그대로)

- 연속 좌표(평균 지연·최악 STA p95·충돌률·DS-CTS 수신 이벤트)의 **TabularQ 경계 = 창 분포의 사분위(25·50·75 %, `metrics.percentile`)를
  유효숫자 2자리로 반올림**. v1·v2는 "대략 사분위를 반올림"(손으로 고른 둥근 값)이었다 — 같은 방법을 재현 가능한 반올림 규칙으로 적는다.
- 개수 좌표(활성 STA·활성 P-EDCA STA)의 경계 = v1·v2의 밀도 경계 5/9/13 그대로(§7.11 — 사분위가 아니라 측정한 밀도 점이 칸으로
  갈리게 고른 값). S3 조성 셋은 (활성 STA 칸, 활성 P-EDCA 칸) = VO4·BE12 (3, 0), VO12·BE12 (3, 2), VO12·BE0 (2, 2)로 갈린다. 사분위로는
  활성 P-EDCA(값 4·12뿐)의 경계가 겹쳐 만들 수 없다.
- **DQN 표준화**: 연속 좌표 = 중앙값 ± 모표준편차(v1 "평균 지연 2.77 ± 0.45 ms → 2.8 ± 0.5", v2 "DS-CTS 중앙값 52·표준편차 73 → 50 ± 75"),
  개수 좌표 = 평균 ± 모표준편차(v1·v2 "밀도 축 평균 10·표준편차 4.5"). 결정 52 비고대로 **지연 두 좌표는 로그**: 중심은 지연 중앙값(us,
  유효숫자 2자리 — 입력에서 ln을 취한다), 척도는 ln 지연의 모표준편차(유효숫자 2자리). 전부 유효숫자 2자리.
- **q_init = 보상의 가운데 값 / (1 − γ)**, γ = 0.9(결정 64 ④). 가운데 값 = 창 보상의 중앙값(v1 "운용 범위 보상의 중간 −0.7"과 같은 뜻 —
  시도한 행동이 그보다 좋으면 앞서고 나쁘면 뒤지는 중립 초기화). 보상 v3 = 보상 v2 − b인데 **b는 기록으로 재구성할 수 없다**
  (`rl_series` 모듈 독스트링). 그래서 b의 확정 한계(`b_lower`·`b_upper`)로 중앙값의 구간 [median(r2 − b_upper), median(r2 − b_lower)]을
  정확히 구하고, 그 **구간의 가운데**를 유효숫자 2자리로 반올림한다(구간 안의 어느 값과도 차이가 가장 작은 선택). 이것은 근사이고
  결정 대기다(DESIGN-agent-policy §7.14 "결정 대기").

## 원천 기록 — 무엇을 쓰고 무엇을 빼나

- 쓴다: `s3_menu_v2_20261105` 계획의 `stage == "selection"`·`payload == 16000`(펼쳐 넣기, BE TXOP U[1500, 5000] µs) 210회 — 정적 126
  (14항목 × 3조성 × seed 3) + 전환 84(14항목 × S3a·S3b × seed 3, 항목 하나를 끝까지 고정). 행동 집합이 학습 메뉴(`MENU_V2_BE`)와 같고
  조성이 학습 조성(결정 79)과 같다. 창은 관측 시각 T = 1.0, 1.5, …, 18.0 s(첫 관측 = warm-up 창 [0, 1) s — 정책이 첫 결정에 보는 것)의
  [T − 1 s, T) — 실행당 35개, 모두 7,350창.
- **메뉴 v3(결정 135 ①, 2026-11-23)**: 표준 타이밍 재실행(6-0)의 원천은 `s3_menu_v2 plan`의 기본 항목 집합 `menu_v3_be`(메뉴 v3 6항목 × BE
  AIFSN {3, 5} = 12항목)로 만든 5-1 기록이다 — 정적 108 + 전환 72 = 180회, 6,300창. 원천 항목은 계획의 항목 집합의 메뉴(`MENU_V2_BE` 또는
  `MENU_V3_BE`) 안이어야 한다(`source_menu`). `prove`의 고정 항목도 `--menu`(기본 `v3-be`)의 이름으로 고른다(`PROVE_CASES`).
  이 원천으로 도출한 값(2026-11-24, 결정 133 ① — 본실행 기계의 커밋 2fb9ec8, 출력 `std16/6-0_v3_constants_20261123/`)이 지금의 코드
  상수이고 `SOURCE_REL`의 기본이다(`std16/5-1_s3_menu_v2_20261123`). 위 13 µs 원천(`SOURCE_REL_13US`)과 그 값(`menu_rl.*_13US`)은 기록·
  재현용으로 남는다: `derive --check --against 13us`(원천을 주지 않으면 `SOURCE_DIR_13US`).
- 뺀다: 평가 seed 19–23(결정 55)·검증 seed 24–28(결정 61) — 코드가 거부한다. 160 B(결정 53 — 학습하지 않음). 독립 seed 4–8
  (`cwds_followup` indep). 메뉴 밖 항목(선별의 ds1·ds3·QSRC 3·AGILE 등)과 한꺼번에 도착(burst). `cwds_screen`·`cwds_be5`의 16000 B 펼쳐
  넣기 기록 중 메뉴 v2 항목은 S3 상한의 정적 실행과 같은 시뮬레이션이라(같은 항목·조성·seed의 겹치는 기록 55·63개의 지문이 모두
  같다) 넣으면 두 번 세게 된다.

실행 (CPython 또는 PyPy, 표준 라이브러리만):

    python3 experiments/menu_rl_constants.py derive --check            # 상수 도출 + 코드 상수와 대조 (약 15 s)
    python3 experiments/menu_rl_constants.py derive --check --against 13us   # 13 µs 시기 원천(SOURCE_REL_13US)·상수의 재현
    python3 experiments/menu_rl_constants.py derive --out experiments/results/menu_rl/v3_constants
    pypy3 experiments/menu_rl_constants.py prove --episode-s 8         # 온라인 env 대 재구성 (8 s 실행 4개, 몇 분)
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from pedca_sim.agent.rl_series import (  # noqa: E402
    RL_BIN_US, S3_COMPOSITIONS, SeriesIndex, load_rl_series, quartiles, reward_v2_of,
)

#: 원천 폴더 (git 밖) — 저장소 안의 상대 경로. **코드 상수(`menu_rl.V3_EDGES` 등)를 낸 원천**이 기본이다: 표준 타이밍 재실행 5-1
#: (메뉴 v3 S3 상한, 항목 집합 `menu_v3_be` — 2026-11-24 재도출, 결정 133 ①; 본실행 기계에서 돌렸고 출력 사본은
#: `std16/6-0_v3_constants_20261123/`). worktree에서는 주 작업 트리의 것을 찾는다(`source_dir`).
SOURCE_REL = Path("experiments") / "results" / "std16" / "5-1_s3_menu_v2_20261123"
#: 13 µs 시기의 원천(본실행 결과의 사본, 메뉴 v2 S3 상한 210개) — `menu_rl.V3_EDGES_13US` 등을 낸 것(`derive --against 13us`).
SOURCE_REL_13US = Path("experiments") / "results" / "mini_copy_20261105" / "s3_menu_v2_20261105"


def source_dir(rel: Path = SOURCE_REL) -> Path:
    """원천 폴더 — 이 저장소에 없으면 git 공통 디렉터리의 주 작업 트리(결과 파일은 git 밖이라 worktree에 복사되지 않는다)."""
    here = REPO / rel
    if here.exists():
        return here
    import subprocess

    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO,
                                capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # git이 없거나 저장소 밖
        return here
    return Path(common).parent / rel


SOURCE_DIR = source_dir()
SOURCE_DIR_13US = source_dir(SOURCE_REL_13US)
SELECTION_SEEDS = (1, 2, 3)
#: 이 범위의 seed가 원천에 섞이면 거부한다 — 평가(결정 55)·검증(결정 61).
FORBIDDEN_SEEDS = frozenset(range(19, 29))
DECISION_US = 500_000
OBS_WINDOW_US = 1_000_000
GAMMA = 0.9
#: 개수 좌표의 경계 — v1·v2의 밀도 경계(`menu_rl.STA_EDGES`·`PEDCA_EDGES`).
COUNT_EDGES = (5.0, 9.0, 13.0)
LATENCY_COORDS = ("mean_latency_us", "worst_vo_p95_us")
CONTINUOUS_COORDS = ("mean_latency_us", "worst_vo_p95_us", "collision_rate", "ds_cts_received_events")
COUNT_COORDS = ("num_active_sta", "num_active_pedca")
#: `ObsFeaturesV3` 순서.
V3_ORDER = ("mean_latency_us", "worst_vo_p95_us", "collision_rate", "num_active_sta", "num_active_pedca",
            "ds_cts_received_events")


def sig2(x: float) -> float:
    """유효숫자 2자리 반올림 (모듈 독스트링 "상수 규칙"). 0은 0."""
    if x == 0 or not math.isfinite(x):
        return x
    digits = 1 - int(math.floor(math.log10(abs(x))))
    return round(x, digits)


def _strict(edges) -> tuple[float, ...]:
    edges = tuple(float(e) for e in edges)
    if list(edges) != sorted(set(edges)):
        raise ValueError(f"반올림한 경계가 엄격히 증가하지 않는다: {edges}")
    return edges


# ======================================================================
# 원천
# ======================================================================
#: S3 상한 계획의 항목 집합 → 원천 항목이 들어 있어야 할 학습 메뉴 이름(`agent.menu.MENUS`). 결정 60(13 µs)·135 ①(표준 타이밍).
SOURCE_MENU_BY_ITEM_SET = {"menu_v2_be": "v2-be", "menu_v3_be": "v3-be"}


def source_menu(plan: dict):
    """원천 계획의 항목 집합 → 학습 메뉴(BE 판). 모르는 집합이면 거부한다."""
    from pedca_sim.agent.menu import menu_by_name

    item_set = (plan.get("design") or {}).get("item_set")
    if item_set not in SOURCE_MENU_BY_ITEM_SET:
        raise ValueError(f"원천 계획의 항목 집합 {item_set!r}는 {sorted(SOURCE_MENU_BY_ITEM_SET)} 중 하나여야 한다")
    return menu_by_name(SOURCE_MENU_BY_ITEM_SET[item_set])


def source_tasks(folder: Path = SOURCE_DIR) -> list[dict]:
    """원천 작업 목록 (모듈 독스트링 "원천 기록"). 금지 seed·다른 크기·도착이 섞이면 거부한다."""
    plan = json.loads((Path(folder) / "plan.json").read_text(encoding="utf-8"))
    if plan.get("experiment") != "s3_menu_v2":
        raise ValueError(f"{folder}: s3_menu_v2 계획이 아니다")
    labels = set(source_menu(plan).labels)
    tasks = [t for t in plan["tasks"] if t.get("stage") == "selection" and t.get("payload") == 16000]
    for t in tasks:
        if t["seed"] in FORBIDDEN_SEEDS or t["seed"] not in SELECTION_SEEDS:
            raise ValueError(f"{t['task_id']}: 원천에 쓸 수 없는 seed {t['seed']}")
        if (t.get("arrival"), t.get("be_mode"), t["kind"]) not in (("spread", "random", "static"),
                                                                   ("spread", "random", "transition")):
            raise ValueError(f"{t['task_id']}: 16000 B 펼쳐 넣기·BE TXOP 무작위가 아니다")
        if t["item"] not in labels:
            raise ValueError(f"{t['task_id']}: 학습 메뉴(BE 판) 밖 항목 {t['item']}")
    return tasks


def source_windows(folder: Path = SOURCE_DIR, *, queue_age: bool = True) -> list[dict]:
    """원천 기록의 창 전부 — 창 dict에 기록 정보(`task_id`·`kind`·`group`·`item`·`seed`)를 붙인다."""
    rows = []
    for t in source_tasks(folder):
        rl = load_rl_series(Path(folder) / "main" / "rl_series" / f"{t['task_id']}.json.gz")
        if rl.get("task_id") != t["task_id"] or rl.get("seed") != t["seed"]:
            raise ValueError(f"{t['task_id']}: 부가 파일이 계획과 다르다")
        index = SeriesIndex(rl)
        if index.has_drops:
            raise ValueError(f"{t['task_id']}: VO 폐기가 있어 결정 67 대체를 재구성할 수 없다")
        for w in index.windows(DECISION_US, OBS_WINDOW_US, queue_age=queue_age):
            w.update(task_id=t["task_id"], kind=t["kind"], group=t.get("composition") or t.get("scenario"),
                     item=t["item"], seed=t["seed"])
            rows.append(w)
    return rows


# ======================================================================
# 도출
# ======================================================================
def derive(rows: list[dict], gamma: float = GAMMA) -> dict:
    """창들 → 상수와 그 근거 수치 (모듈 독스트링 "상수 규칙")."""
    raw: dict = {}
    for key in V3_ORDER:
        values = [r[key] for r in rows]
        good = [float(v) for v in values if math.isfinite(v)]
        raw[key] = dict(n=len(good), nan=len(values) - len(good), quartiles=quartiles(good),
                        median=statistics.median(good), mean=statistics.fmean(good), pstdev=statistics.pstdev(good),
                        min=min(good), max=max(good))
        if key in LATENCY_COORDS:
            logs = [math.log(v) for v in good]
            raw[key]["ln_median"] = statistics.median(logs)
            raw[key]["ln_pstdev"] = statistics.pstdev(logs)
    edges = []
    for key in V3_ORDER:
        if key in COUNT_COORDS:
            edges.append(COUNT_EDGES)
        else:
            edges.append(_strict(sig2(q) for q in raw[key]["quartiles"]))
    center, scale = [], []
    for key in V3_ORDER:
        stats = raw[key]
        if key in LATENCY_COORDS:
            center.append(sig2(stats["median"]))   # us — 입력에서 ln
            scale.append(sig2(stats["ln_pstdev"]))
        elif key in COUNT_COORDS:
            center.append(sig2(stats["mean"]))
            scale.append(sig2(stats["pstdev"]))
        else:
            center.append(sig2(stats["median"]))
            scale.append(sig2(stats["pstdev"]))
    r2 = [reward_v2_of(r) for r in rows]
    lo = [x - r["b_upper"] for x, r in zip(r2, rows)]
    hi = [x - r["b_lower"] for x, r in zip(r2, rows)]
    med_lo, med_hi = statistics.median(lo), statistics.median(hi)
    mid = sig2((med_lo + med_hi) / 2)
    q_init = round(mid / (1.0 - gamma), 6)
    return dict(
        windows=len(rows),
        records=len({r["task_id"] for r in rows}),
        raw=raw,
        v3_edges=[list(e) for e in edges],
        feature_center=center,
        feature_scale=scale,
        latency_transform="log",
        reward=dict(
            reward_v2_quartiles=quartiles(r2), reward_v2_median=statistics.median(r2),
            reward_v3_median_bounds=[med_lo, med_hi],
            b_lower_mean=statistics.fmean(r["b_lower"] for r in rows),
            b_upper_mean=statistics.fmean(r["b_upper"] for r in rows),
            b_determined_windows=sum(1 for r in rows if r["b_lower"] == r["b_upper"]),
            mid_reward=mid, gamma=gamma, q_init=q_init,
            q_init_if_reward_v2_only=round(sig2(statistics.median(r2)) / (1.0 - gamma), 6),
        ),
        groups={g: sum(1 for r in rows if r["group"] == g) for g in sorted({r["group"] for r in rows})},
        imputed_windows=sum(1 for r in rows if r.get("worst_vo_p95_imputed")),
        fallback_windows=sum(1 for r in rows if r.get("worst_vo_p95_fallback")),
    )


#: 대조할 코드 상수의 판 — "std"(지금의 기본 상수, 표준 타이밍 2026-11-24) 또는 "13us"(`menu_rl.*_13US`, 그 전의 값).
CODE_CONSTANT_SETS = ("std", "13us")


def code_constants(which: str = "std") -> dict:
    """코드에 넣은 상수 (대조용). `which` = "13us"면 13 µs 시기의 값(`menu_rl.V3_EDGES_13US` 등 — 기록·재현용)."""
    # DQN 상수도 `menu_rl`에 있다(numpy 없는 PyPy에서도 읽힌다 — `menu_dqn`이 다시 내보낸다).
    from pedca_sim.agent import menu_rl as mr

    if which not in CODE_CONSTANT_SETS:
        raise ValueError(f"which={which!r} 는 {list(CODE_CONSTANT_SETS)} 중 하나여야 한다")
    suffix = "" if which == "std" else "_13US"
    edges = getattr(mr, "V3_EDGES" + suffix)
    out = dict(v3_edges=[list(e) for e in edges], q_init=getattr(mr, "V3_Q_INIT" + suffix))
    out.update(feature_center=list(getattr(mr, "FEATURE_CENTER_V3" + suffix)),
               feature_scale=list(getattr(mr, "FEATURE_SCALE_V3" + suffix)),
               latency_transform=mr.V3_LATENCY_TRANSFORM)
    return out


def check_against_code(derived: dict, which: str = "std") -> list[str]:
    """도출값과 코드 상수(`code_constants(which)`)가 다른 항목 (없으면 빈 목록)."""
    code = code_constants(which)
    problems = []
    for key in ("v3_edges", "feature_center", "feature_scale", "latency_transform"):
        if derived[key] != code[key]:
            problems.append(f"{key}: 도출 {derived[key]} ≠ 코드 {code[key]}")
    if derived["reward"]["q_init"] != code["q_init"]:
        problems.append(f"q_init: 도출 {derived['reward']['q_init']} ≠ 코드 {code['q_init']}")
    return problems


def markdown(derived: dict, *, static_only: dict | None = None) -> str:
    """도출 결과의 표 (DESIGN-agent-policy §7.14에 옮기는 것)."""
    names = dict(mean_latency_us="평균 VO 지연 (us)", worst_vo_p95_us="최악 VO STA p95 (us)", collision_rate="충돌률",
                 num_active_sta="활성 STA 수", num_active_pedca="활성 P-EDCA STA 수",
                 ds_cts_received_events="DS-CTS 수신 이벤트 (1 s)")
    lines = [
        f"원천: 기록 {derived['records']}개, 창 {derived['windows']}개 (조성·시나리오별 창: {derived['groups']}), 결정 67 대체가 쓰인 창 "
        f"{derived['imputed_windows']}, 대체 폴백 {derived['fallback_windows']}",
        "",
        "| 좌표 | 사분위 (25/50/75) | 평균 ± 모표준편차 | ln 중앙값 ± 모표준편차 | TabularQ 경계 | DQN 중심 ± 척도 |",
        "|---|---|---|---|---|---|",
    ]
    for i, key in enumerate(V3_ORDER):
        s = derived["raw"][key]
        q = "/".join(f"{v:.4g}" for v in s["quartiles"])
        ln = f"{s['ln_median']:.4f} ± {s['ln_pstdev']:.4f}" if "ln_median" in s else "—"
        dqn = (f"ln({derived['feature_center'][i]:g}) ± {derived['feature_scale'][i]:g}" if key in LATENCY_COORDS
               else f"{derived['feature_center'][i]:g} ± {derived['feature_scale'][i]:g}")
        lines.append(f"| {names[key]} | {q} | {s['mean']:.4g} ± {s['pstdev']:.4g} | {ln} | "
                     f"{'/'.join(f'{e:g}' for e in derived['v3_edges'][i])} | {dqn} |")
    rw = derived["reward"]
    lines += [
        "",
        f"보상 v2 사분위 {'/'.join(f'{v:.4f}' for v in rw['reward_v2_quartiles'])}, 중앙값 {rw['reward_v2_median']:.4f}. "
        f"b 확정 창 {rw['b_determined_windows']}/{derived['windows']} (b 아래 한계 평균 {rw['b_lower_mean']:.3f}, 위 한계 평균 "
        f"{rw['b_upper_mean']:.3f}) → 보상 v3 중앙값 ∈ [{rw['reward_v3_median_bounds'][0]:.4f}, {rw['reward_v3_median_bounds'][1]:.4f}], "
        f"가운데 {rw['mid_reward']:g} → q_init = {rw['mid_reward']:g} / (1 − {rw['gamma']:g}) = {rw['q_init']:g} "
        f"(보상 v2만 쓰면 {rw['q_init_if_reward_v2_only']:g}).",
    ]
    if static_only is not None:
        same = all(static_only[k] == derived[k] for k in ("v3_edges", "feature_center", "feature_scale"))
        lines.append(f"민감도: 정적 기록만({static_only['records']}개)으로 도출하면 경계·표준화 상수가 "
                     f"{'같다' if same else '다르다 — ' + json.dumps({k: static_only[k] for k in ('v3_edges', 'feature_center', 'feature_scale')})}"
                     f", q_init {static_only['reward']['q_init']:g}.")
    return "\n".join(lines) + "\n"


# ======================================================================
# 증명 — 온라인 env 대 재구성
# ======================================================================
class FixedMenuPolicy:
    """결정마다 메뉴 항목 하나(`menu[index]`, 메뉴 = `menu_name` — 기본 13 µs의 `v2-be`)를 낸다 — 같은 값 재적용은 비트 동일한 no-op."""

    def __init__(self, index: int, menu_name: str = "v2-be") -> None:
        from pedca_sim.agent.menu import menu_by_name

        self.menu = menu_by_name(menu_name)
        self.index = index
        self.last_rationale = None

    def select(self, obs):
        return self.menu[self.index]


def proof_scenario(layout, *, episode_us: int, decision_us: int = DECISION_US, obs_window_us: int = OBS_WINDOW_US,
                   trace: bool = True, name: str = "prove"):
    """S3 빌더(`s3_density_intel` + 16000 B 펼쳐 넣기 `s3_spread_measure._build_spread`, 결정 32) + 채널 기록 + 관측 v3 env 선택지."""
    from experiments import cwds_screen as cs
    from experiments import s3_spread_measure as sm
    from pedca_sim.agent.env import EnvOptions
    from pedca_sim.harness.spec import s3_density_intel

    base = s3_density_intel(tuple(layout), vo_msdu_bytes=16000, window_us=decision_us,
                            warmup_windows=obs_window_us // decision_us, name=name)
    spread = functools.partial(sm._build_spread, build=base.build, episode_us=episode_us)
    build = functools.partial(cs._screen_build, inner=spread, agile_mode=None, trace=trace)
    return replace(base, build=build, env_options=EnvOptions(obs_window_us=obs_window_us, obs_v3=True, reward="v3",
                                                              worst_p95_queue_age=True))


def capture_series(env, episode_us: int, events) -> dict:
    """끝난 실행에서 `rl_series`를 러너와 **같은 정의**로 뜬다(`cwds_screen.measure`·`s3_menu_v2._rl_bins`의 칸 정의와 조각 기록).

    조각은 `cwds_screen._capture` + `_vo_fragments`(VO STA 1–12 — 전환 기록과 같은 `num_vo=12`), 칸은 `cwds_screen.bin_counts`와
    `ds_cts_events`, BE TXOP 시도는 러너와 같은 계측 사건(`burst_spread_measure.instrument_events`의 `rts`·`ac == "BE"`). 재구성에
    쓰는 칸만 뜬다. 시험이 정적 실행에서 `cwds_screen.measure`의 실제 부가 파일과 같음을 확인한다.
    """
    from experiments import cwds_screen as cs

    captured = cs._capture(env, 12)
    frames = captured["trace"].frames
    events_ds = cs.ds_cts_events(frames, captured["ap_ids"])
    bc = functools.partial(cs.bin_counts, episode_us=episode_us)
    be_rts = [e for e in events if e["kind"] == "rts" and e["ac"] == "BE"]
    return dict(
        episode_us=episode_us, bin_us=RL_BIN_US, n_bins=episode_us // RL_BIN_US,
        fragments=cs._vo_fragments({}, captured),
        bins=dict(
            channel_transmissions=bc(f.start_time for f in frames),
            channel_collision_events=bc(f.start_time for f in frames if f.overlapped),
            ds_cts_events=bc(ev["start_us"] for ev in events_ds),
            ds_cts_received_events=bc(ev["start_us"] for ev in events_ds if ev["received"]),
            be_txops_sta=bc(e["start_us"] for e in be_rts if not e["is_ap"]),
            be_txops_ap=bc(e["start_us"] for e in be_rts if e["is_ap"]),
        ),
    )


def _same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def compare_episode(ep, rl: dict, layout, obs_window_us: int = OBS_WINDOW_US) -> dict:
    """결정 로그의 관측(+ 최종 관측)과 재구성 창을 좌표마다 맞댄다. 반환: 좌표별 (비교 수, 불일치 수)와 DS-CTS 차이 분포."""
    index = SeriesIndex(rl, layout=layout)
    observations = [r["obs"] for r in ep.decisions if r.get("decided")] + [ep.final_obs]
    rewards = [r["reward"] for r in ep.decisions if r.get("decided")]
    exact_keys = ("mean_latency_us", "vo_success", "worst_vo_p95_us", "collision_rate", "num_active_sta",
                  "num_active_pedca", "num_active_be_sta", "worst_vo_p95_missing", "worst_vo_p95_imputed",
                  "worst_vo_p95_fallback", "vo_population", "vo_samples_by_sta", "vo_queued_by_sta",
                  "vo_queue_age_by_sta", "vo_residual_samples")
    counts = {k: [0, 0] for k in exact_keys + ("reward_v2", "b_in_bounds")}
    ds = []
    for k, obs in enumerate(observations):
        end = obs["time_us"]
        w = index.window(end - obs_window_us, end, queue_age=True)
        for key in exact_keys:
            online = obs.get(key)
            offline = w[key]
            if online is None and isinstance(offline, float) and math.isnan(offline):
                online = offline  # JSON null = NaN
            if isinstance(offline, dict):
                offline = {str(i): v for i, v in offline.items()}
                online = {str(i): v for i, v in (online or {}).items()}
            counts[key][0] += 1
            counts[key][1] += 0 if _same(online, offline) else 1
        online_b = obs.get("be_starvation_indicator")
        counts["b_in_bounds"][0] += 1
        counts["b_in_bounds"][1] += 0 if w["b_lower"] <= online_b <= w["b_upper"] else 1
        if k:  # 보상 = 그 결정 뒤 창(= 이 관측)에서. 보상 v3 = v2 − b
            counts["reward_v2"][0] += 1
            counts["reward_v2"][1] += 0 if rewards[k - 1] == reward_v2_of(w) - online_b else 1
        ds.append(w["ds_cts_received_events"] - obs["ds_cts_received_events"])
    return dict(coordinates={k: dict(compared=v[0], mismatched=v[1]) for k, v in counts.items()},
                ds_cts_offline_minus_online=ds,
                ds_cts_windows_differing=sum(1 for d in ds if d), ds_cts_max_abs=max((abs(d) for d in ds), default=0))


def prove_one(layout, item_index: int, seed: int, *, episode_us: int, decision_us: int = DECISION_US, menu_name: str = "v2-be",
              obs_window_us: int = OBS_WINDOW_US) -> dict:
    """실행 하나를 돌려 `compare_episode` 결과와 지문을 돌려준다."""
    from experiments.burst_spread_measure import instrument_events
    from pedca_sim.harness import PolicySpec, run_episode

    spec = proof_scenario(layout, episode_us=episode_us, decision_us=decision_us, obs_window_us=obs_window_us)
    captured = {}
    started = time.time()
    with instrument_events(True) as events:
        ep = run_episode(spec, PolicySpec(f"item{item_index}", functools.partial(FixedMenuPolicy, item_index, menu_name),
                                          enforce_standard_actions=True), seed,
                         inspect=lambda env, _p: captured.update(env=env))
    captured["rl"] = capture_series(captured["env"], episode_us, events)
    out = compare_episode(ep, captured["rl"], layout, obs_window_us)
    out.update(layout=[list(p) for p in layout], item=item_index, seed=seed, fingerprint=ep.fingerprint,
               wall_s=round(time.time() - started, 1))
    return out


#: `prove`의 기본 실행 — 정적 VO12·BE12(BE 3·BE 5), 전환 VO4·BE12 → VO12·BE12, VO12·BE12 → VO12·BE0 (결정 79의 A → B 모양).
#: 항목은 메뉴 이름으로 — 메뉴 v2(`v2-be`)는 옛 인덱스 6·13·0·8(M8, M8-be5, M1, M2-be5) 그대로, 메뉴 v3(`v3-be`, 결정 135 ①)은 M2가 없어
#: 마지막 칸을 CWds 2를 쓰는 BE 5 항목 M1-be5로 둔다.
PROVE_CASES = {
    "v2-be": ((("vo12_be12",), "M8"), (("vo12_be12",), "M8-be5"), (("vo4_be12", "vo12_be12"), "M1"),
              (("vo12_be12", "vo12_be0"), "M2-be5")),
    "v3-be": ((("vo12_be12",), "M8"), (("vo12_be12",), "M8-be5"), (("vo4_be12", "vo12_be12"), "M1"),
              (("vo12_be12", "vo12_be0"), "M1-be5")),
}
PROVE_DEFAULT_MENU = "v3-be"


def prove_layout(comps, episode_us: int, warmup_us: int = OBS_WINDOW_US) -> tuple:
    """결정 79 모양의 배치 — 조성 하나면 전체, 둘이면 warm-up + 앞 조성(나머지의 절반) + 뒤 조성(절반)."""
    if len(comps) == 1:
        return ((*S3_COMPOSITIONS[comps[0]], episode_us),)
    half = (episode_us - warmup_us) // 2
    return ((*S3_COMPOSITIONS[comps[0]], warmup_us + half), (*S3_COMPOSITIONS[comps[1]], episode_us - warmup_us - half))


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("derive", help="원천 기록에서 상수 도출")
    d.add_argument("--source", default=None, help="원천 폴더 (기본 SOURCE_DIR, --against 13us면 SOURCE_DIR_13US)")
    d.add_argument("--out", default=None, help="derivation.json·derivation.md를 쓸 디렉터리")
    d.add_argument("--check", action="store_true", help="코드 상수와 다르면 실패")
    d.add_argument("--against", choices=CODE_CONSTANT_SETS, default="std",
                   help="--check가 대조할 코드 상수 — std(기본, 지금 상수) 또는 13us(옛 원천 SOURCE_REL_13US의 값 재현)")
    pr = sub.add_parser("prove", help="짧은 실제 실행으로 온라인 env와 재구성을 맞댄다")
    pr.add_argument("--episode-s", type=float, default=3.0)
    pr.add_argument("--seed", type=int, default=1)
    pr.add_argument("--menu", choices=sorted(PROVE_CASES), default=PROVE_DEFAULT_MENU,
                    help="고정 항목을 고를 학습 메뉴 — v3-be(기본, 결정 135 ①) 또는 v2-be(13 µs 재현)")
    pr.add_argument("--out", default=None)
    args = p.parse_args(argv)
    if args.cmd == "derive":
        source = args.source or (SOURCE_DIR_13US if args.against == "13us" else SOURCE_DIR)
        rows = source_windows(Path(source))
        derived = derive(rows)
        static = derive([r for r in rows if r["kind"] == "static"])
        static["records"] = len({r["task_id"] for r in rows if r["kind"] == "static"})
        text = markdown(derived, static_only=static)
        print(text)
        print(json.dumps({k: derived[k] for k in ("v3_edges", "feature_center", "feature_scale", "latency_transform")}
                         | {"q_init": derived["reward"]["q_init"]}, ensure_ascii=False))
        if args.out:
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            (out / "derivation.json").write_text(json.dumps(dict(derived=derived, static_only=static), ensure_ascii=False,
                                                            indent=1) + "\n", encoding="utf-8")
            (out / "derivation.md").write_text(text, encoding="utf-8")
        if args.check:
            problems = check_against_code(derived, args.against)
            if problems:
                print("코드 상수와 다르다:\n  " + "\n  ".join(problems), file=sys.stderr)
                return 1
            print("코드 상수와 같다.")
        return 0
    from pedca_sim.agent.menu import menu_by_name

    episode_us = int(round(args.episode_s * 1e6))
    results = []
    prove_menu = menu_by_name(args.menu)
    for comps, item_name in PROVE_CASES[args.menu]:
        item = prove_menu.index_of(item_name)
        res = prove_one(prove_layout(comps, episode_us), item, args.seed, episode_us=episode_us, menu_name=args.menu)
        res["compositions"] = list(comps)
        results.append(res)
        bad = {k: v for k, v in res["coordinates"].items() if v["mismatched"]}
        print(f"{'→'.join(comps)} 항목 {item} seed {args.seed}: 관측 {res['coordinates']['mean_latency_us']['compared']}개, "
              f"불일치 {bad or '없음'}, DS-CTS 차이 창 {res['ds_cts_windows_differing']} (최대 {res['ds_cts_max_abs']}), "
              f"{res['wall_s']} s", flush=True)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "prove.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if all(not v["mismatched"] for r in results for v in r["coordinates"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
