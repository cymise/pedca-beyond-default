"""결정 118 (라) — 두 평가 결과 폴더에 함께 있는 작업의 기록이 같은지 맞댄다(표준 라이브러리만, 판정 없음).

쓰임: 학습 seed 4·5를 더한 10정책 계획(`eval_menu_rl_s3.py plan`·`eval_menu_rl_s3_tr.py plan`)을 새 폴더에서 돌린 뒤, 옛 6정책 폴더
(`rl_eval_s3_20261108`·`rl_eval_s3_tr_20261110`)와 **함께 있는 작업**(학습 seed 1–3 평가·관문·규칙)의 결과가 바이트 단위로 같은지 본다.
계획 SHA·실행 계보(호스트·시각·인터프리터)는 폴더마다 다르므로 기록 파일 자체가 아니라 **결과**를 맞댄다:

- 작업 정의: 두 계획의 같은 task_id 작업 dict가 같다(같은 정책 이름·학습 seed·시나리오·평가 seed·트래픽).
- 기록: 두 폴더 모두 `tasks/<id>.json`이 있고 상태 complete, 기록의 task = 계획의 작업, `result_sha` = SHA-256(정규 JSON(result)) —
  정규 JSON은 `cwds_screen.canonical`과 같은 규칙(시험이 같음을 고정) — 이고 두 폴더의 `result_sha`가 같다(결과 JSON 바이트 동일).
- 원표본 부가 파일(`samples/<id>.json.gz`): 파일 SHA가 기록과 같고, 압축을 푼 내용의 정규 JSON이 두 폴더에서 같다(gzip 바이트는 비교하지 않는다).

`--subset`(기본 전부)은 옛 계획의 묶음 이름(`gate`·`evaluation`·`rule`·…)으로 범위를 좁힌다. 옛 계획의 작업이 새 계획에 없으면 FAIL(새 계획이
옛 작업을 다 품어야 한다), 새 계획에만 있는 작업(학습 seed 4·5)은 개수만 보고한다. 종료 코드 0 = PASS, 1 = FAIL. `--report`로 JSON 보고를 쓴다.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

EXPERIMENT = "compare_eval_records"
FORMAT = 1


def canonical(value) -> bytes:
    """정규 JSON — `experiments.cwds_screen.canonical`과 같은 규칙(정렬 키·구분자·NaN 금지·끝 줄바꿈)."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _record(out: Path, tid: str, task: dict) -> tuple[dict | None, list[str]]:
    """기록 하나를 읽어 스스로 맞는지 본다 → (요약, 문제 목록)."""
    path = out / "tasks" / f"{tid}.json"
    if not path.is_file():
        return None, [f"기록 없음: {path}"]
    rec = _read_json(path)
    problems = []
    if rec.get("status") != "complete" or not isinstance(rec.get("result"), dict):
        problems.append("완료 기록이 아니다")
        return None, problems
    if rec.get("task") != task:
        problems.append("기록의 task ≠ 계획의 작업")
    if rec.get("result", {}).get("task") not in (None, task):
        problems.append("결과의 task ≠ 계획의 작업")
    result_sha = _sha(canonical(rec["result"]))
    if rec.get("result_sha") != result_sha:
        problems.append("result_sha ≠ SHA-256(정규 JSON(result))")
    samples = rec.get("samples") or {}
    content_sha = None
    if samples:
        sp = out / samples.get("path", "")
        if not sp.is_file():
            problems.append(f"원표본 부가 파일 없음: {sp}")
        else:
            raw = sp.read_bytes()
            if _sha(raw) != samples.get("sha256"):
                problems.append("원표본 부가 파일 SHA ≠ 기록")
            content_sha = _sha(canonical(json.loads(gzip.decompress(raw))))
    return dict(result_sha=result_sha, samples_content_sha=content_sha), problems


def compare(old_dir, new_dir, *, subset: str | None = None) -> dict:
    """옛 폴더와 새 폴더의 공통 작업 기록을 맞댄다(모듈 독스트링). 반환 = 보고 dict(status PASS/FAIL)."""
    old_dir, new_dir = Path(old_dir), Path(new_dir)
    old_plan, new_plan = _read_json(old_dir / "plan.json"), _read_json(new_dir / "plan.json")
    old_tasks = {t["task_id"]: t for t in old_plan["tasks"]}
    new_tasks = {t["task_id"]: t for t in new_plan["tasks"]}
    if subset is None:
        selected = list(old_tasks)
    else:
        if subset not in old_plan.get("subsets", {}):
            raise ValueError(f"옛 계획에 없는 묶음 {subset!r} (있는 것: {sorted(old_plan.get('subsets', {}))})")
        selected = list(old_plan["subsets"][subset])
    rows, findings = [], []
    for tid in selected:
        if tid not in new_tasks:
            findings.append(f"{tid}: 새 계획에 없다")
            rows.append(dict(task_id=tid, status="missing-in-new-plan"))
            continue
        if old_tasks[tid] != new_tasks[tid]:
            findings.append(f"{tid}: 두 계획의 작업 dict가 다르다")
            rows.append(dict(task_id=tid, status="task-differs"))
            continue
        a, pa = _record(old_dir, tid, old_tasks[tid])
        b, pb = _record(new_dir, tid, new_tasks[tid])
        probs = [f"옛: {x}" for x in pa] + [f"새: {x}" for x in pb]
        if probs:
            findings += [f"{tid}: {x}" for x in probs]
            rows.append(dict(task_id=tid, status="record-problem", problems=probs))
            continue
        same_result = a["result_sha"] == b["result_sha"]
        same_samples = a["samples_content_sha"] == b["samples_content_sha"]
        if not same_result:
            findings.append(f"{tid}: 결과가 다르다(result_sha {a['result_sha'][:12]} ≠ {b['result_sha'][:12]})")
        if not same_samples:
            findings.append(f"{tid}: 원표본 내용이 다르다")
        rows.append(dict(task_id=tid, status="identical" if same_result and same_samples else "differs",
                         result_sha=a["result_sha"], new_result_sha=b["result_sha"],
                         samples_content_sha=a["samples_content_sha"], new_samples_content_sha=b["samples_content_sha"]))
    new_only = sorted(set(new_tasks) - set(old_tasks))
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return dict(format=FORMAT, experiment=EXPERIMENT, status="PASS" if not findings and rows else "FAIL",
                old_dir=str(old_dir), new_dir=str(new_dir), subset=subset,
                old_plan_sha=_sha(canonical(old_plan)), new_plan_sha=_sha(canonical(new_plan)),
                compared=len(rows), counts=counts, new_only_tasks=len(new_only), new_only_task_ids=new_only,
                findings=findings[:200], n_findings=len(findings), rows=rows,
                rule="same task dict in both plans; both records complete and self-consistent (result_sha = SHA-256 of the "
                     "canonical result, samples file SHA); equal result_sha and equal canonical decompressed samples")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old", required=True, help="옛 결과 폴더 (예: experiments/results/rl_eval_s3_20261108)")
    ap.add_argument("--new", required=True, help="새 결과 폴더 (10정책 계획)")
    ap.add_argument("--subset", default=None, help="옛 계획의 묶음 이름으로 좁힌다 (기본: 옛 계획의 작업 전부)")
    ap.add_argument("--report", default=None, help="JSON 보고 경로 (기본: 쓰지 않음)")
    args = ap.parse_args(argv)
    rep = compare(args.old, args.new, subset=args.subset)
    if args.report:
        Path(args.report).write_bytes(canonical(rep))
    print(json.dumps(dict(status=rep["status"], compared=rep["compared"], counts=rep["counts"],
                          new_only_tasks=rep["new_only_tasks"], findings=rep["findings"][:20]), ensure_ascii=False, indent=1))
    return 0 if rep["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
