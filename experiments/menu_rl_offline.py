"""오프라인 사전학습의 가능성 점검 — `rl_series`에서 실제 전이만으로 데이터셋 만들기 (결정 43 ①②, RL 재학습 작업 묶음 2 D).

DESIGN-agent-policy §7.14 D. 원천은 13 µs 시기 특징 v3 상수의 것과 같다(`menu_rl_constants.SOURCE_DIR_13US`·`source_tasks` — 메뉴 v2 S3 상한
선택 단계 16000 B 210개, seed 1–3; 칸 경계 `menu_rl.V3_EDGES_13US`).

**실제 전이만**(검토 항목 3): 한 기록 안의 연속한 500 ms 결정 시각 쌍만 (s, a, r, s′)로 만든다 — 기록끼리 잇지 않는다. 정적·고정 항목
기록은 행동이 상수(첫 결정 1 s에 기본값 M4 → 그 항목으로 바뀌는 것 하나만 전환), 구간 오라클 P2 기록은 구간 경계에서 실제로 바뀐다 — 그러나
**P2 기록은 평가 seed 19–23(결정 55)뿐**이라 쓰지 않는다(이 스크립트가 세어 보고한다).

**보상.** 보상 v2(결정 36)는 정확히 재구성되고, **보상 v3의 b(결정 77)는 재구성할 수 없다**(`rl_series`에 BE 성공이 없고 BE TXOP 시도만 있다).
그래서 `build`는 보상 v2 데이터셋만 만들고, 전이마다 s′ 창의 b 확정 한계를 싣고 확정 비율을 센다. 보상 v3로 사전학습할지는 결정 대기다.

    python3 experiments/menu_rl_offline.py build --out experiments/results/menu_rl/offline_v2      # 데이터셋 + 요약 (약 20 s)
    python3 experiments/menu_rl_offline.py build --fit                                              # + TabularQ 오프라인 적합 점검

출력(`--out`): `transitions.jsonl`(전이 한 줄씩 — 기록·시각·특징·행동·보상 v2·b 한계), `summary.json`·`summary.md`.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# 13 µs 시기의 원천(메뉴 v2 S3 상한 210개)에 묶인 점검이다 — 2026-11-24 `menu_rl_constants.SOURCE_DIR`의 기본이 표준 타이밍 5-1(메뉴 v3)로
# 바뀌어도 이 점검은 그 원천·`MENU_V2_BE`·13 µs 칸 경계(`V3_EDGES_13US`)로 그대로 돈다.
from experiments.menu_rl_constants import FORBIDDEN_SEEDS, SOURCE_DIR_13US as SOURCE_DIR, source_tasks  # noqa: E402
from pedca_sim.agent.menu import MENU_V2_BE  # noqa: E402
from pedca_sim.agent.rl_series import SeriesIndex, load_rl_series, offline_transitions, record_schedule  # noqa: E402


def check_schedule_against_record(schedule, record: dict) -> None:
    """적용 일정의 시각이 실행 기록(`result.applied_actions`의 `start_us`, 정적 기록은 창 번호 × 결정 간격)과 같은가 — 다르면 ValueError."""
    result = record["result"]
    applied = [int(a.get("start_us", a["window"] * result["window_us"])) for a in result["applied_actions"]]
    if applied != [at for at, _ in schedule]:
        raise ValueError(f"{record['task']['task_id']}: 적용 시각 {applied} ≠ 일정 {[at for at, _ in schedule]}")


def switching_records(folder: Path) -> dict:
    """행동이 구간 경계에서 바뀌는 기록(P2)의 seed — 평가 seed뿐인지 보고한다."""
    plan = json.loads((Path(folder) / "plan.json").read_text(encoding="utf-8"))
    p2 = [t for t in plan["tasks"] if t.get("kind") == "transition" and t.get("policy") == "P2"]
    return dict(count=len(p2), seeds=sorted({t["seed"] for t in p2}),
                usable=[t["task_id"] for t in p2 if t["seed"] not in FORBIDDEN_SEEDS and t["seed"] in (1, 2, 3)])


def build(folder: Path = SOURCE_DIR) -> tuple[list[dict], dict]:
    rows = []
    per_record = []
    for task in source_tasks(folder):
        tid = task["task_id"]
        rl = load_rl_series(Path(folder) / "main" / "rl_series" / f"{tid}.json.gz")
        record = json.loads((Path(folder) / "main" / "tasks" / f"{tid}.json").read_text(encoding="utf-8"))
        schedule = record_schedule(task, rl)
        check_schedule_against_record(schedule, record)
        index = SeriesIndex(rl)
        ts = offline_transitions(index, schedule, MENU_V2_BE)
        per_record.append(len(ts))
        for t in ts:
            rows.append(dict(task_id=tid, kind=task["kind"], group=task.get("composition") or task.get("scenario"),
                             seed=task["seed"], t_us=t["t_us"], s=list(t["features"]), a=t["action"], label=t["label"],
                             r=t["reward"], s2=list(t["next_features"]), b_lower=t["b_lower"], b_upper=t["b_upper"]))
    actions = collections.Counter(MENU_V2_BE.name_of(r["a"]) for r in rows)
    switches = sum(1 for prev, cur in zip(rows, rows[1:]) if prev["task_id"] == cur["task_id"] and prev["a"] != cur["a"])
    determined = sum(1 for r in rows if r["b_lower"] == r["b_upper"])
    rewards = [r["r"] for r in rows]
    summary = dict(
        records=len(per_record), transitions=len(rows), per_record=sorted(set(per_record)),
        actions=dict(sorted(actions.items())), groups=dict(collections.Counter(r["group"] for r in rows)),
        action_switches_within_records=switches,
        reward_v2=dict(mean=statistics.fmean(rewards), median=statistics.median(rewards), min=min(rewards), max=max(rewards)),
        b_determined=determined, b_determined_frac=determined / len(rows),
        b_certain_one=sum(1 for r in rows if r["b_lower"] == 1), b_certain_zero=sum(1 for r in rows if r["b_upper"] == 0),
        switching_records=switching_records(folder),
    )
    return rows, summary


def fit_tabq(rows: list[dict], sweeps: int = 10) -> dict:
    """보상 v2 데이터셋으로 TabularQ를 오프라인 적합(실현 가능성 점검 — 사전학습 결정 전이라 체크포인트로 쓰지 않는다)."""
    from pedca_sim.agent.menu_rl import V3_EDGES_13US, MenuQPolicy, ObsFeaturesV3, Transition

    policy = MenuQPolicy(MENU_V2_BE, feature_set="v3", v3_edges=V3_EDGES_13US, q_init=round(statistics.median(r["r"] for r in rows) / 0.1, 6))
    ts = [Transition(ObsFeaturesV3(*r["s"]), r["a"], r["r"], ObsFeaturesV3(*r["s2"])) for r in rows]
    stats = policy.learn_batch(ts, sweeps=sweeps)
    by_group = collections.defaultdict(collections.Counter)
    for r, t in zip(rows, ts):
        by_group[r["group"]][MENU_V2_BE.name_of(policy.greedy_index(t.features))] += 1
    return dict(sweeps=sweeps, q_init=policy.q_init, states_visited=stats["states_visited"], td_abs_mean=stats["td_abs_mean"],
                greedy_by_group={g: dict(c.most_common(3)) for g, c in sorted(by_group.items())})


def markdown(summary: dict, fit: dict | None) -> str:
    sw = summary["switching_records"]
    lines = [
        f"- 기록 {summary['records']}개 → 전이 {summary['transitions']}개(기록당 {summary['per_record']}), 행동 {len(summary['actions'])}종 "
        f"{summary['actions']}",
        f"- 기록 안의 행동 전환 {summary['action_switches_within_records']}회 — 정적·고정 항목 기록이라 행동이 상수다(첫 결정 T = 1 s의 s만 "
        "기본값 M4로 돈 warm-up 창이라 '기본값 → 항목' 상태 변화를 담는다). P2(구간 경계 전환) 기록: "
        f"{sw['count']}개, seed {sw['seeds']} — 쓸 수 있는 것(선택 seed 1–3) {len(sw['usable'])}개",
        f"- 보상 v2: 평균 {summary['reward_v2']['mean']:.4f}, 중앙값 {summary['reward_v2']['median']:.4f}, 범위 "
        f"[{summary['reward_v2']['min']:.4f}, {summary['reward_v2']['max']:.4f}] — 정확",
        f"- b(보상 v3): s′ 창에서 확정 {summary['b_determined']} / {summary['transitions']} ({100 * summary['b_determined_frac']:.1f} %) — "
        f"b = 1 확정 {summary['b_certain_one']}, b = 0 확정(활성 BE STA 없음) {summary['b_certain_zero']}; 나머지는 재구성 불가",
    ]
    if fit:
        lines.append(f"- TabularQ 오프라인 적합(보상 v2, {fit['sweeps']}회 훑기, q_init {fit['q_init']:g}): 방문 상태 {fit['states_visited']}, "
                     f"조성별 greedy 상위 {fit['greedy_by_group']}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--source", default=str(SOURCE_DIR))
    b.add_argument("--out", default=None)
    b.add_argument("--fit", action="store_true", help="TabularQ 오프라인 적합 점검(보상 v2)")
    args = p.parse_args(argv)
    rows, summary = build(Path(args.source))
    fit = fit_tabq(rows) if args.fit else None
    text = markdown(summary, fit)
    print(text)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        with (out / "transitions.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        (out / "summary.json").write_text(json.dumps(dict(summary=summary, fit=fit), ensure_ascii=False, indent=1) + "\n",
                                          encoding="utf-8")
        (out / "summary.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
