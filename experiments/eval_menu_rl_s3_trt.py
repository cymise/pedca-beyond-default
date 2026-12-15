"""결정 112 — 3GPP TR 38.838 Model 1로 **학습한** 메뉴 정책(RL(3GPP 학습))의 3GPP S3 평가 러너(`eval_menu_rl_s3_tr`의 감쌈).

무엇을 하나
-----------
`train_menu_rl.py --scenario s3train --traffic tr38838m1`(결정 112 — 본 학습 결정 94–96과 같은 설정, 트래픽만 3GPP)로 학습한 정책 6개(TabularQ·DQN
× 학습 seed 1–3, 80라운드 마지막, greedy)를 동결 정책(16000 B 학습, `eval_menu_rl_s3_tr`)과 **같은 경로**로 3GPP S3a·S3b × 평가 seed 19–23(60회)에서
돌린다. 판정하지 않는다 — 동결 정책 옆의 "RL(3GPP 학습)" 열은 `tr38838_capture.py summarize --eval-retrained`가 만든다(DESIGN-agent-policy §7.23).

같은 것과 다른 것
-----------------
- **같다**(`eval_menu_rl_s3_tr` 그대로 부른다 — 코드 객체 재사용): 작업 목록(`plan_value`·`enumerate_tasks` — 관문 4 = 16000 B 2 + 3GPP 2, RL 정책 ×
  S3a·S3b × seed 19–23, CPython 교차 확인 2), 측정 사본(`measure` — 3GPP 입력 기록·프레임 완료·PDB 30/10 ms), 빌더(3GPP S3 + 학습 env 선택지
  `eval_menu_rl_s3.EXPECTED_ENV` + 채널 기록), 기록 검증(트래픽 혼합 거부), 관문 대조·교차 확인. 실행기(`execute`·`run`·`compat`·`crosscheck`)는 코드
  객체에 이 모듈의 `load_plan`·`source_hashes` 등 이름만 묶는다(`s3_tr38838._rebind`).
- **다르다**: ① 학습 확인 — `eval_menu_rl_s3.check_training_config`의 `EXPECTED_TRAINING`(s3train·500 ms·1 s 창·관측 v3·보상 v3·결정 67·지원 기준·
  메뉴 K = 15·활성 STA 좌표)·검증 길이·검증 seed 겹침·라운드 80(결정 94)·알고리즘 확인은 **그대로**, `s3train` 절만 3GPP 학습 표시
  (`menu_rl_s3train_tr.expected_s3train_tr()` — warm-up·BE TXOP·`traffic = tr38838m1`·`arrival = burst`·지터 끔·TR 파라미터, `vo_msdu_bytes` 없음)와
  검증 절 `traffic = tr38838m1`을 본다(`check_training_config_tr`). ② 계획의 `training_traffic.name = tr38838m1`, `experiment`·`plan_kind`가 이 러너의 것
  (동결 러너 `eval_menu_rl_s3_tr.load_plan`은 이 계획을, 이 러너의 `load_plan`은 동결 계획을 거부한다). ③ 규칙 작업 없음(`--rule-items`는 `none`만 —
  규칙 기준선은 학습과 무관하고 동결 평가 폴더에 이미 있다).
- **RL 관측 상수**는 체크포인트에 저장된 16000 B 상수 그대로(DECISIONS 열린 결정 권고 (나) 전제 — 학습도 같은 상수). 3GPP로 다시 잡는 경로는 없다.

왜 새 파일인가
--------------
`eval_menu_rl_s3_tr.py`는 끝난 3GPP RL·규칙 평가 계획(RESULTS-3gpp-tr38838-2026-11-10)이 소스 SHA로 고정한다(`source_hashes`의 `SOURCE_FILE`).
고치면 그 계획의 `run`·재개가 멈추므로 읽고 부르기만 한다. 이 계획은 이 파일과 `menu_rl_s3train_tr.py`(3GPP 학습 표시의 정의)를 더 고정한다.

명령 (experiments/README "3GPP 학습 — 결정 112")
-----------------------------------------------
`plan`(CPython + numpy) → `run --subset gate` → `compat` → `run --subset evaluation` → `run --subset cpython-crosscheck`(CPython, 다른 폴더) →
`crosscheck` → `tr38838_capture.py summarize·audit --eval-retrained`.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import eval_menu_rl_s3 as ev  # noqa: E402  (RL S3 평가 러너 — 읽기·호출만)
from experiments import eval_menu_rl_s3_tr as et  # noqa: E402  (3GPP RL·규칙 평가 러너 — 읽기·호출만, 끝난 계획이 SHA 고정)
from experiments import menu_rl_s3train_tr as s3tr  # noqa: E402  (3GPP 학습 표시)
from experiments import s3_tr38838 as st  # noqa: E402

FORMAT = ev.FORMAT
EXPERIMENT = "eval_menu_rl_s3_trt"
PLAN_KIND = "tr38838-trained"
#: 이 러너가 구현하는 저자 결정: 112(3GPP로 학습), 71·102(3GPP 응용 모델·Model 1 기본값).
DECISIONS = ["112", "71", "102"]
SOURCE_FILE = "experiments/eval_menu_rl_s3_trt.py"
#: `eval_menu_rl_s3_tr.source_hashes` 밖에서 계획 판단에 닿는 파일.
EXTRA_SOURCES = ("experiments/menu_rl_s3train_tr.py",)
TRAINING_TRAFFIC = s3tr.TRAFFIC_TR38838M1
TRAFFIC = et.TRAFFIC


def _jl(value):
    return json.loads(cs.canonical(value))


def source_hashes(repo: Path = REPO) -> dict:
    """결과에 닿는 소스: 동결 3GPP 러너가 고정한 것 전부 + 3GPP 학습 표시 모듈 + 이 러너."""
    out = dict(et.source_hashes(repo))
    for name in EXTRA_SOURCES + (SOURCE_FILE,):
        out[name] = cs.file_sha(repo / name)
    return out


def sources_dirty() -> list[str]:
    files = sorted({k for k in source_hashes() if not k.startswith("pedca_sim/")})
    out = ev._git("status", "--porcelain", "--", "pedca_sim", *files)
    return [line[3:] for line in out.splitlines() if line.strip()]


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단(계획을 만든 커밋으로 돌아가거나 새 계획)")


# ======================================================================
# 학습 확인 (3GPP 학습)
# ======================================================================
def check_training_config_tr(cfg: dict, *, expect_rounds: int | None = ev.EXPECTED_ROUNDS) -> None:
    """3GPP 학습 config.json이 이 평가의 env·시나리오와 같은 설정으로 학습한 것인가(`eval_menu_rl_s3.check_training_config`의 3GPP 판).
    `EXPECTED_TRAINING`·검증 길이·검증 seed·라운드·알고리즘 확인은 같고, `s3train` 절·검증 절의 트래픽만 3GPP 학습 표시를 본다."""
    bad = []
    for key, want in ev.EXPECTED_TRAINING.items():
        if cfg.get(key) != want:
            bad.append(f"{key}={cfg.get(key)!r} (기대 {want!r})")
    s3 = cfg.get("s3train") or {}
    for key, want in _jl(s3tr.expected_s3train_tr()).items():
        if _jl(s3.get(key)) != want:
            bad.append(f"s3train.{key}={s3.get(key)!r} (기대 {want!r})")
    if "vo_msdu_bytes" in s3:
        bad.append(f"s3train.vo_msdu_bytes={s3['vo_msdu_bytes']!r} — 16000 B 학습 표시(3GPP 학습에는 없다)")
    val = cfg.get("validation") or {}
    if val.get("episode_us") != ev.EPISODE_US:
        bad.append(f"validation.episode_us={val.get('episode_us')!r} (기대 {ev.EPISODE_US})")
    if val.get("traffic") != TRAINING_TRAFFIC:
        bad.append(f"validation.traffic={val.get('traffic')!r} (기대 {TRAINING_TRAFFIC!r} — 검증도 3GPP)")
    if set(val.get("seeds") or ()) & set(ev.EVAL_SEEDS):
        bad.append(f"검증 seed {val.get('seeds')}가 평가 seed {list(ev.EVAL_SEEDS)}와 겹친다(결정 61)")
    if expect_rounds is not None and cfg.get("rounds_requested") != expect_rounds:
        bad.append(f"rounds_requested={cfg.get('rounds_requested')!r} (기대 {expect_rounds} — 결정 94·112)")
    if cfg.get("algo") not in ev.ALGOS:
        bad.append(f"algo={cfg.get('algo')!r}")
    if cfg.get("menu_name") not in ev.OFF_MENU_NAMES:
        bad.append(f"menu_name={cfg.get('menu_name')!r} (기대 {' 또는 '.join(ev.OFF_MENU_NAMES)} — 결정 83·135)")
    if bad:
        raise ValueError("3GPP 학습 설정이 이 평가의 env·시나리오와 다르다(거부): " + "; ".join(bad))


#: `eval_menu_rl_s3.policy_entry`(학습 config·체크포인트·메뉴·특징·지원 기준·env·마지막 라운드 확인)의 코드 그대로, 학습 확인만 3GPP 판.
policy_entry = st._rebind(ev.policy_entry, "policy_entry", check_training_config=check_training_config_tr)


def training_traffic_of(entries) -> dict:
    """학습 트래픽 — 체크포인트 config의 `s3train`(`policy_entry`가 `check_training_config_tr`로 이미 확인)."""
    return dict(name=TRAINING_TRAFFIC, s3train=s3tr.expected_s3train_tr(), checked_by="eval_menu_rl_s3_trt.check_training_config_tr",
                configs=[e["config_sha256"] for e in entries])


# ======================================================================
# 계획
# ======================================================================
def parse_rule_items(value) -> list[str]:
    """`--rule-items` — 이 러너는 `none`만(규칙 기준선은 학습과 무관, 동결 평가 폴더의 규칙 기록을 그대로 쓴다)."""
    names = et.parse_rule_items("none" if value is None else value)
    if names:
        raise ValueError("이 러너(3GPP 학습 RL)는 규칙 작업을 돌리지 않는다 — --rule-items none (규칙 기록은 동결 평가 폴더의 것)")
    return names


def design(menu_name: str = ev.LEGACY_MENU_NAME) -> dict:
    """설계 = 동결 러너의 설계(규칙 출처 없음) + 3GPP 학습 표시. 메뉴 v3 계획(결정 135 ①)은 메뉴 표기만 K = 13."""
    from pedca_sim.agent.menu import menu_by_name

    menu_text = "K = 15 menu" if menu_name == ev.LEGACY_MENU_NAME else f"K = {len(menu_by_name(menu_name))} menu ({menu_name})"
    out = dict(et.design([]))
    out.update(
        decisions=DECISIONS,
        policy=("policy_from_snapshot(greedy=True, pure=True) on the 3GPP-trained checkpoint snapshot (train_menu_rl.py --scenario "
                f"s3train --traffic tr38838m1, decision 112; settings of decisions 94-96: {menu_text}, 80 rounds, 10 episodes/round)"),
        observation_constants=("16000 B constants as stored in the checkpoints (V3 edges, DQN feature scaling, latency saturation "
                               "16000 us, reward latency_scale) for training and evaluation — open decision, recommendation (b)"),
        training=("decision 79 episodes (warm-up 1 s + A 3.5 s + B 3.5 s) and validation S3a/S3b seeds 24-28 with the VO flow "
                  "replaced by tr38838m1 (menu_rl_s3train_tr; BE, activity, decision times, env options unchanged)"),
    )
    return out


def plan_value(policies, refs16, refs_tr, index, *, k15_dir, k14_dir, s3tr_plan, git_commit, sources, training_traffic) -> dict:
    """동결 러너의 계획(`eval_menu_rl_s3_tr.plan_value`, 규칙 없음)에 이 러너의 이름·설계·학습 트래픽."""
    plan = et.plan_value(policies, refs16, refs_tr, index, {}, k15_dir=k15_dir, k14_dir=k14_dir, s3tr_plan=s3tr_plan,
                         git_commit=git_commit, sources=sources, training_traffic=training_traffic)
    return _jl(dict(plan, experiment=EXPERIMENT, plan_kind=PLAN_KIND, decisions=DECISIONS, design=design(ev.plan_menu_name(plan))))


def create_plan(out, checkpoints, *, k15_dir, k14_dir, s3tr_plan, s3tr_output, rule_items="none", names=None, dry_run=False,
                require_clean=True, expect_rounds=ev.EXPECTED_ROUNDS) -> dict:
    """계획을 만든다(CPython + numpy). 같은 계획이 이미 있으면 통과, 다른 계획이 있으면 거부(새 폴더를 쓴다)."""
    out = Path(out)
    parse_rule_items(rule_items)
    if require_clean and not dry_run:
        dirty = sources_dirty()
        if dirty:
            raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")
    if names is not None and len(names) != len(checkpoints):
        raise ValueError(f"--names {len(names)}개 ≠ --checkpoint {len(checkpoints)}개")
    entries, snaps = [], {}
    menu_name = ev.k15_menu_name(k15_dir)
    for i, cp in enumerate(checkpoints):
        entry, snap = policy_entry(cp, name=None if names is None else names[i], expect_rounds=expect_rounds,
                                   menu_name=menu_name)
        if entry["name"] in snaps:
            raise ValueError(f"정책 이름이 겹친다: {entry['name']}")
        entries.append(entry)
        snaps[entry["name"]] = snap
    index = et.tr_index(s3tr_plan, s3tr_output)
    if index["traffic"] != st.traffic_spec():
        raise ValueError("3GPP S3 상한 기록의 트래픽이 이 러너의 평가 트래픽과 다르다")
    plan = plan_value(entries, ev.gate_references(k15_dir, k14_dir), et.tr_gate_references(index), index, k15_dir=k15_dir,
                      k14_dir=k14_dir, s3tr_plan=s3tr_plan, git_commit=cs.git_head_or_none(), sources=source_hashes(),
                      training_traffic=training_traffic_of(entries))
    if dry_run:
        return plan
    existing = out / ev.PLAN_JSON
    if existing.exists():
        if cs.read_json(existing) == plan:
            return plan
        raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(새 출력 폴더를 쓴다)")
    for name, snap in snaps.items():
        cs.immutable_json(out / "policies" / f"{name}.json", snap)
    cs.immutable_json(existing, plan)
    return plan


def load_plan(path) -> dict:
    """계획을 읽고 맞댄다: 이 러너의 것·평가 트래픽(지금 TR 상수)·학습 트래픽(3GPP 학습 표시)·설계·규칙 없음·작업 목록·묶음."""
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT or plan.get("plan_kind") != PLAN_KIND:
        raise ValueError(f"이 러너의 계획이 아니다: {path}")
    if plan.get("eval_traffic") != st.traffic_spec():
        raise ValueError("계획의 평가 트래픽이 지금 코드의 트래픽(TR 상수 블록)과 다르다 — 상수가 바뀌었으면 새 계획")
    tt = plan.get("training_traffic") or {}
    if tt.get("name") != TRAINING_TRAFFIC or tt.get("s3train") != _jl(s3tr.expected_s3train_tr()):
        raise ValueError("계획의 학습 트래픽이 3GPP 학습(tr38838m1, menu_rl_s3train_tr.expected_s3train_tr)이 아니다")
    if plan.get("rule_items") != {}:
        raise ValueError("이 러너의 계획에는 규칙 작업이 없다")
    if plan.get("design") != _jl(design(ev.plan_menu_name(plan))) or plan.get("decisions") != DECISIONS:
        raise ValueError("계획의 설계가 이 러너의 고정 설계와 다르다")
    tasks = et.enumerate_tasks(plan["policies"], plan["references"], plan["tr_references"], {})
    if plan.get("tasks") != tasks or plan.get("subsets") != et.subsets_of(plan["policies"], tasks):
        raise ValueError("계획의 작업 목록·묶음이 실린 기준에서 만든 것과 다르다")
    return plan


def plan_sha(plan) -> str:
    return ev.plan_sha(plan)


# ======================================================================
# 실행기 — 동결 러너(`eval_menu_rl_s3_tr`)의 함수에 이 모듈의 이름만 묶는다
# ======================================================================
measure = et.measure
validate_record = et.validate_record
load_records = et.load_records
execute = st._rebind(et.execute, "execute", load_plan=load_plan, source_hashes=source_hashes)
task_main = st._rebind(et.task_main, "task_main", execute=execute)
run = st._rebind(et.run, "run", load_plan=load_plan, verify_sources=verify_sources, __file__=str(Path(__file__).resolve()))
compat = st._rebind(et.compat, "compat", load_plan=load_plan, EXPERIMENT=EXPERIMENT)
crosscheck = st._rebind(et.crosscheck, "crosscheck", load_plan=load_plan, EXPERIMENT=EXPERIMENT)
#: 동결 러너에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "policy_entry": ("check_training_config",),
    "execute": ("load_plan", "source_hashes"),
    "task_main": ("execute",),
    "run": ("load_plan", "verify_sources", "__file__"),
    "compat": ("load_plan", "EXPERIMENT"),
    "crosscheck": ("load_plan", "EXPERIMENT"),
}


def plan_text(plan, workers=10) -> str:
    """`eval_menu_rl_s3_tr.plan_text`의 문구에서 "재학습 없음"만 이 러너의 것으로."""
    text = et.plan_text(plan, workers)
    return text.replace("(재학습 없음)", "(결정 112 — 3GPP로 학습한 정책)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="계획 만들기 (CPython + numpy)")
    p.add_argument("--out", required=True)
    p.add_argument("--checkpoint", action="append", required=True, help="3GPP 학습 체크포인트(final.*) — 학습 폴더에 config.json·curve.csv")
    p.add_argument("--names", default=None)
    p.add_argument("--k15", required=True, help="16000 B K15 S3 상한 폴더(관문 16000 B)")
    p.add_argument("--k14", required=True)
    p.add_argument("--s3tr-plan", required=True, help="3GPP S3 상한 계획(s3_tr38838) — 동결 평가와 같은 것")
    p.add_argument("--s3tr-output", required=True, help="3GPP S3 상한 결과 폴더(main)")
    p.add_argument("--rule-items", default="none", help="none만(규칙 작업 없음 — 기본 none)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("run", help="작업 실행 (PyPy 가능)")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p.add_argument("--subset", default=None)
    p.add_argument("--task-ids", default=None)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--python", default=None)
    p.add_argument("--compat", default=None)
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("compat", help="관문 대조")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p = sub.add_parser("crosscheck", help="CPython 교차 확인 대조 (결정 78)")
    p.add_argument("--plan", required=True)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p = sub.add_parser("_task")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--task-id", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "_task":
        return task_main(args.plan, args.out, args.task_id)
    if args.cmd == "plan":
        cs.require_cpython("plan")
        names = None if args.names is None else [x.strip() for x in args.names.split(",")]
        plan = create_plan(args.out, args.checkpoint, k15_dir=args.k15, k14_dir=args.k14, s3tr_plan=args.s3tr_plan,
                           s3tr_output=args.s3tr_output, rule_items=args.rule_items, names=names, dry_run=args.dry_run)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {plan_sha(plan)}")
        return 0
    if args.cmd == "run":
        plan_path = args.plan or str(Path(args.out) / ev.PLAN_JSON)
        res = run(plan_path, args.out, subset=args.subset, task_ids=args.task_ids, workers=args.workers,
                  python=args.python, compat_path=args.compat, retry_failed=args.retry_failed, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if not res.get("failed") else 1
    if args.cmd == "compat":
        code, report = compat(args.plan or str(Path(args.out) / ev.PLAN_JSON), args.out)
        print(json.dumps(dict(status=report["status"], comparisons=[
            dict(task_id=c["task_id"], equal=c["equal"], differences=[d["field"] for d in c["differences"]])
            for c in report["comparisons"]]), ensure_ascii=False, indent=1))
        return code
    if args.cmd == "crosscheck":
        code, report = crosscheck(args.plan, args.a, args.b)
        print(json.dumps(dict(status=report["status"]), ensure_ascii=False))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
