"""표준 타이밍 재실행(결정 126·127·129–131)의 "새 체인" 관문 도구.

왜 필요한가
-----------
러너 대부분은 본실행 전에 몇 개를 다시 돌려 **앞 러너의 기록과 비트 단위로 맞대는 관문**(compat·REF·gate)을 갖는다.
지금까지 그 "앞 기록"은 옛 13 µs 시뮬레이터의 결과였다. 결정 127 D2(기본 타이밍을 표준으로)부터는 이 대조가 설계상
모두 실패한다. 결정 127 D4 (가)는 **대조 대상을 새 체인의 기록으로 다시 지정**한다 — 체인의 앞 러너가 새 기준 기록을
만들고, 뒤 러너가 그것과 맞댄다(docs/INVENTORY-rerun-2026-11-23.md §2, §4 O14).

러너의 관문 코드는 그대로 둔다. 거의 모든 러너가 기준 기록의 위치를 이미 명령행 인자로 받으므로(`--screen-output`,
`--reference`, `--k15` 등) "새 체인 기록을 기준으로" = 그 인자에 새 체인의 출력 폴더를 준다. 이 모듈은 그 앞뒤에 끼우는
점검을 맡는다.

- `check` — 새 실행 폴더와 기준 폴더의 **시뮬레이터 타이밍 식별 정보**가 같은지 본다. 13 µs 기록과 16 µs 기록이
  섞이면 러너의 비트 대조가 "어딘가 다르다"로만 실패하거나, 대조 없이 데이터로 재사용되는 기록(예: 선별의 재사용 M3)이
  조용히 섞인다. 이 점검은 그것을 **이름 붙여** 막는다. 옛 13 µs 기록을 일부러 맞댈 때(옛 결과 재현)는
  `--allow-legacy-reference`로만 연다.
- `stamp` — 결과 폴더(와 요약 폴더)에 `simulator_timing.json`을 남긴다. 기록의 `config_summary`에 타이밍 키가 있으면
  거기서 읽고(폴더 안 모든 기록이 같은 값이어야 한다), CSV만 남기는 러너(오라클 그리드·결정 20·결정 124)는 실행
  manifest의 `pedca_sim` 소스 SHA가 지금 트리와 같을 때만 지금 코드의 설정을 찍어(probe) 남긴다.
- `same` — **체인의 첫 러너**(앞 기록이 없는 것)의 자체 점검: 같은 작업을 다른 기계(hostcheck)나 같은 기계에서 다시
  돌린 두 폴더가 같은지. 무엇을 비교했고 무엇을 뺐는지(벽시계·호스트) 보고에 남긴다.
- `skip` / `skip-crosscheck` — 대조 생략은 **명시적 인자와 기록으로만**. 결정 129 D4 (나)(CPython 교차 확인은 바뀐
  시뮬레이터 경로를 대표 실행으로 한 번만)에 따라 러너 계열의 교차 확인을 생략할 때, 러너의 `--crosscheck` 자리에
  넣을 "생략 기록"을 만든다. 대표 교차 확인 보고(PASS)를 하나 이상 가리켜야 한다. 러너는 이 기록을 받으면 요약에
  `SKIPPED`와 이유를 싣는다(`crosscheck_skip`).
- `burst-spread-seal` — 묶음·분산 탐색(burst_spread) 새 실행을 결정 32 펼쳐 넣기 러너(s3_spread)가 읽는 형태
  (`independent_audit.json`·`COMPLETED.json`)로 봉인한다. 옛 봉인은 결과 폴더의 별도 감사 스크립트가 만들었고 저장소에
  없다 — 여기서는 burst_spread 자신의 코드로 원기록 153개를 다시 검증하고 요약을 다시 계산해 바이트가 같을 때만 쓴다
  (독립 코드가 아니라 같은 코드의 재계산임을 기록에 밝힌다).
- `steps` — 재실행 체인(아래 `CHAIN`)을 출력한다. experiments/README.md "표준 타이밍 재실행" 절이 같은 순서다.

타이밍 식별 정보
---------------
`Simulator.config_summary()`의 `timing_*`·`ppdu_*` 키(결정 127 D2 "`config_summary()`에 타이밍 키", 결정 130 UHR MU
PPDU)를 그대로 모은 dict다. 키가 하나도 없으면 **빈 dict = "unrecorded"** — 타이밍 키가 생기기 전 시뮬레이터(13 µs,
HE SU)의 기록이다. 이 모듈은 키 이름을 고정하지 않는다(접두어만 본다) — 구현 쪽이 키를 더해도 따라간다.

이 파일은 모듈 수준에서 표준 라이브러리만 import한다(PyPy·CPython 어디서나). 시뮬레이터는 `probe_identity`
안에서만 부른다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FORMAT = 1
#: `config_summary` 안의 타이밍 식별 키 접두어(구현 쪽 2026-11-23 — `timing_sifs_us`, `ppdu_model` 등).
TIMING_PREFIXES = ("timing_", "ppdu_")
#: 결과 폴더·요약 폴더에 남기는 타이밍 식별 파일 이름.
SIDECAR = "simulator_timing.json"
#: 결과 폴더 안의 점검 보고 폴더(check·skip 보고).
CHECK_DIR = "chain_checks"
#: 타이밍 키가 없는 기록의 표시.
UNRECORDED = "unrecorded"
#: `same`이 비교에서 빼는 키(어느 깊이든) — 벽시계·호스트·실행 정보. 시뮬레이션 결과가 아니다.
VOLATILE_KEYS = frozenset({
    "wall_s", "started_utc", "finished_utc", "checked_utc", "hostname", "host", "host_id", "runtime",
    "decision_ms", "decision_ms_mean", "decision_ms_max", "result_sha", "elapsed_s", "pid",
})
#: `same`의 CSV 비교에서 빼는 열.
VOLATILE_COLUMNS = frozenset({"wall_s"})
#: 스캔에서 빼는 파일(이 모듈이 쓰는 것).
_SKIP_NAMES = frozenset({SIDECAR})
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
#: 생략 기록의 결정 근거 기본값(결정 129 D4 (나)).
DEFAULT_SKIP_DECISION = "결정 129 D4 (나) — CPython 교차 확인은 바뀐 시뮬레이터 경로의 대표 실행으로 한 번만(2026-11-23)"


# ======================================================================
# 재실행 체인 — docs/INVENTORY-rerun-2026-11-23.md §1 번호, §2 의존 순서(결정 127 D6: 본문 인용 전부 + O9·O11)
# ======================================================================
#: id = INVENTORY 표 번호, needs = 기준 기록을 대는 앞 단계, gate = 새 체인에서의 관문 기준, head = 체인 첫 러너.
CHAIN = (
    dict(id="P-6", runner="main_1144.py", needs=(), head=True,
         gate="관문 없음(0467r1 공개값 대비 출력만). 자체 점검: 같은 명령 두 기계 `same`(CSV)"),
    dict(id="P-7", runner="validation_0932.py", needs=(), head=True,
         gate="관문 없음(0932r2 공개 곡선 대비 출력만). 자체 점검: `same`(CSV)"),
    dict(id="P-1", runner="oracle_grid.py", needs=(), head=True,
         gate="관문 없음. config.json의 simulator_timing이 다르면 resume 거부. 자체 점검: 일부 조합 두 기계 `same`"),
    dict(id="P-2", runner="oracle_grid.py + density_judgment.py + density_crosscheck.py", needs=("P-1",), head=False,
         gate="밀도 runs.csv를 같은 체인의 oracle_grid 출력에서만 읽는다(`check`는 stamp로)"),
    dict(id="P-3", runner="density_seed48.py", needs=(), head=True,
         gate="관문 없음(계보만). 자체 점검: 셀 하나 두 기계 `same`"),
    dict(id="4-1", runner="default_inefficiency.py", needs=("P-3",), head=False,
         gate="`reproduce --reference <새 P-3 출력>` — 결정 20 375행 비트 일치"),
    dict(id="P-4", runner="burst_spread.py", needs=(), head=True,
         gate="관문 없음(호환 3회는 실행만). 자체 점검: 호환 3 + 본 2 작업 두 기계 `same` → `burst-spread-seal`"),
    dict(id="5-4", runner="s3_stage1.py", needs=("P-3",), head=False,
         gate="승인 파일의 task A = 새 P-3 manifest. 자체 점검: 선택 행 몇 개 두 기계 `same`"),
    dict(id="P-5", runner="s3_spread.py (+ s3_spread_audit.py)", needs=("P-4",), head=False,
         gate="`prepare-static --prior-root <새 P-4> --prior-plan-sha … --prior-commit …`(새 체인 계보)"),
    dict(id="4-4", runner="cwds_screen.py + cwds_screen_menu45.py", needs=("P-4", "5-4"), head=False,
         gate="`compat --ef-summary <새 P-4 요약> --s3-selection <새 5-4 160 B 선택>` — ds0 81 + 재사용 2 비트 일치"),
    dict(id="4-5", runner="cwds_followup.py (+ group_completion.py)", needs=("4-4",), head=False,
         gate="`compat --screen-plan/--screen-output <새 4-4>` — 재현 2 + 재구성 6"),
    dict(id="4-6", runner="cwds_be5.py", needs=("4-4", "4-5", "P-4"), head=False,
         gate="`compat` — 재현 2(선별 기록) + B-BE5 참고 3(후속 기록)"),
    dict(id="4-3", runner="cwds_be_nopedca.py", needs=("4-4", "4-6"), head=False,
         gate="`compat` — 재현 1(선별 M4) + 0 셈 1"),
    dict(id="4-2", runner="off_arrival_confirm.py", needs=("4-5", "4-3"), head=False,
         gate="`compat --reference <새 4-5>` — 후속 독립 seed M4 10개(축으로 찾음)"),
    dict(id="5-1", runner="s3_menu_v2.py", needs=("P-5", "5-4"), head=False,
         gate="`compat --d32-static/--d32-selection <새 P-5> --s1-selection <새 5-4>`"),
    dict(id="5-2", runner="s3_menu_v2_beguard.py", needs=("5-1",), head=False,
         gate="`compat` — 평가 재실행 1(새 5-1 기록)"),
    dict(id="5-3", runner="s3_menu_v2_off.py", needs=("5-1", "5-2", "4-3"), head=False,
         gate="`compat` — 평가 재실행 1 + 결정 72 정적 재실행 2(새 4-3 기록)"),
    dict(id="6-0", runner="menu_rl_constants.py", needs=("5-1",), head=False,
         gate="`derive --source <새 5-1>` — 상수가 바뀌면 pedca_sim/agent 변경(멈춤 지점)"),
    dict(id="6-2", runner="train_menu_rl.py --scenario s3train", needs=("5-3", "6-0"), head=False,
         gate="관문 없음. 새 --out 폴더만(옛 폴더 resume 금지). DQN은 시작한 기계에서 끝까지(결정 131)"),
    dict(id="6-3", runner="eval_menu_rl_s3.py + rl_capture.py", needs=("6-2", "5-3", "5-1"), head=False,
         gate="`compat` — 관문 2(K15·K14 새 기록)"),
    dict(id="6-4", runner="eval_menu_rl_s3.py plan-lagged + rl_lag_capture.py", needs=("6-3",), head=False,
         gate="관문 3 + d0 동일(본 평가 기록)"),
    dict(id="6-5", runner="eval_menu_rl_s3.py plan-rule + rl_rule_capture.py", needs=("6-3",), head=False,
         gate="관문 2 + 첫 구간 일치(K15 P2)"),
    dict(id="7-1", runner="s3_tr38838.py", needs=("5-1", "5-3"), head=False,
         gate="`compat` — 16000 B 관문 8(K14·K15 새 기록)"),
    dict(id="7-3", runner="s3_tr38838.py --jitter (+ tr38838_static_compare.py)", needs=("7-1",), head=False,
         gate="7-1과 같은 관문"),
    dict(id="7-4", runner="s3_tr38838.py --rate-mbps 20", needs=("7-1",), head=False,
         gate="7-1과 같은 관문"),
    dict(id="7-2", runner="eval_menu_rl_s3_tr.py + tr38838_capture.py", needs=("6-2", "7-1"), head=False,
         gate="관문 4(K15·K14 + 새 7-1 기록)"),
    dict(id="7-5", runner="train_menu_rl.py --traffic tr38838m1", needs=("6-0",), head=False,
         gate="관문 없음. 새 --out 폴더만"),
    dict(id="7-6", runner="eval_menu_rl_s3_trt.py + tr38838_capture.py --eval-retrained", needs=("7-5", "7-1"),
         head=False, gate="관문 4(7-2와 같음)"),
    dict(id="8-1", runner="obss_static.py", needs=("5-3",), head=False,
         gate="`compat` — 단일 BSS 대 2 BSS 조용함(같은 계획 안의 두 새 실행, 옛 기록 없음)"),
    dict(id="6-7", runner="train_menu_rl.py (s1·s2) + eval_menu_rl.py + s2_oracle.py", needs=(), head=True,
         gate="관문 없음(옛 S2 RL 음성 결과, 결정 127 D6 O9). 새 --out 폴더만"),
)


def chain_step(step_id: str) -> dict:
    for step in CHAIN:
        if step["id"] == step_id:
            return step
    raise ValueError(f"재실행 체인에 없는 단계: {step_id} (있는 것: {', '.join(s['id'] for s in CHAIN)})")


# ======================================================================
# 정규 JSON · 기록
# ======================================================================
def canonical(value) -> bytes:
    """러너들(cwds_screen·burst_spread)과 같은 정규형 — 계획 SHA 계산이 같다."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_json(path, value) -> None:
    """보고처럼 다시 쓰는 파일 — 임시 파일을 다 쓴 뒤 교체한다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(canonical(value))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_once(path, value, *, same=None) -> None:
    """한 번 쓴 기록은 바꾸지 않는다. 이미 있으면 `same(old, new)`(기본: 같은 값)일 때만 통과."""
    path = Path(path)
    if path.exists():
        old = json.loads(path.read_bytes())
        if not (same(old, value) if same else old == value):
            raise ValueError(f"기존 기록과 다르다 — 덮어쓰지 않는다: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(canonical(value))
            handle.flush()
            os.fsync(handle.fileno())
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def git_head() -> str | None:
    try:
        return subprocess.run(("git", "rev-parse", "HEAD"), cwd=REPO, check=True,
                              capture_output=True).stdout.decode().strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def pedca_sim_sources(repo: Path = REPO) -> dict:
    """지금 트리의 `pedca_sim/**/*.py` SHA — 러너들의 `source_sha`와 같은 키 모양(저장소 기준 상대 경로)."""
    return {p.relative_to(repo).as_posix(): file_sha(p) for p in sorted((repo / "pedca_sim").rglob("*.py"))}


# ======================================================================
# 타이밍 식별 정보
# ======================================================================
def timing_identity(config_summary) -> dict:
    """`config_summary`에서 타이밍·PPDU 식별 키만 모은다. 없으면 빈 dict(= unrecorded, 타이밍 키 이전 기록)."""
    if not isinstance(config_summary, dict):
        return {}
    return {k: config_summary[k] for k in sorted(config_summary) if k.startswith(TIMING_PREFIXES)}


def identity_label(identity: dict) -> str:
    """사람이 읽는 짧은 이름 — 보고·오류 문구용."""
    if not identity:
        return f"{UNRECORDED}(타이밍 키 없는 기록 — 결정 126 이전 시뮬레이터, aSIFSTime 13 µs·HE SU)"
    parts = []
    if "timing_sifs_us" in identity:
        parts.append(f"SIFS {identity['timing_sifs_us']} µs")
    if "ppdu_model" in identity:
        parts.append(f"PPDU {identity['ppdu_model']}")
    parts.append(f"키 {len(identity)}개, sha {sha(canonical(identity))[:12]}")
    return ", ".join(parts)


def identity_sha(identity: dict) -> str:
    return sha(canonical(identity))


#: 타이밍 식별 정보를 직접 담는 키 — 기록이 config_summary 대신 식별 정보만 옮겨 적은 경우(s3_spread 정적 참조 등).
IDENTITY_KEY = "simulator_timing"


def iter_identities(value):
    """JSON 값 안의 모든 타이밍 식별 정보(어느 깊이든). `config_summary` dict는 `timing_identity`로 줄이고,
    `simulator_timing` dict는 그대로 쓴다. 기록 모양이 러너마다 달라 키 이름으로 찾는다."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                if key == "config_summary" and isinstance(child, dict):
                    yield timing_identity(child)
                elif key == IDENTITY_KEY and isinstance(child, dict):
                    yield timing_identity(child)
                elif isinstance(child, (dict, list)):
                    stack.append(child)
        elif isinstance(item, list):
            stack.extend(c for c in item if isinstance(c, (dict, list)))


def _scan_files(root: Path):
    for pattern in ("*.json", "*.jsonl"):
        for path in sorted(root.rglob(pattern)):
            if path.name in _SKIP_NAMES or path.name.startswith(".") or CHECK_DIR in path.relative_to(root).parts:
                continue
            yield path


def scan(root) -> dict:
    """폴더 아래 JSON·JSONL 기록의 `config_summary`에서 타이밍 식별 정보를 모은다(gz는 읽지 않는다 — RL 부가 파일).

    돌려주는 값: identities = {식별 SHA: {identity, files, example}}, files_scanned, files_with_summary, unreadable."""
    root = Path(root)
    if not root.exists():
        raise ValueError(f"폴더가 없다: {root}")
    paths = [root] if root.is_file() else list(_scan_files(root))
    identities, with_summary, unreadable = {}, 0, []
    base = root.parent if root.is_file() else root
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
            values = ([json.loads(line) for line in text.splitlines() if line.strip()]
                      if path.suffix == ".jsonl" else [json.loads(text)])
        except (OSError, ValueError):
            unreadable.append(path.relative_to(base).as_posix())
            continue
        found = False
        for value in values:
            for ident in iter_identities(value):
                found = True
                key = identity_sha(ident)
                slot = identities.setdefault(key, dict(identity=ident, files=set(), example=None))
                slot["files"].add(path.relative_to(base).as_posix())
                slot["example"] = slot["example"] or path.relative_to(base).as_posix()
        with_summary += found
    return dict(identities={k: dict(identity=v["identity"], files=len(v["files"]), example=v["example"])
                            for k, v in sorted(identities.items())},
                files_scanned=len(paths), files_with_summary=with_summary, unreadable=unreadable)


def read_sidecar(folder) -> dict | None:
    path = Path(folder) / SIDECAR
    if not path.is_file():
        return None
    value = json.loads(path.read_bytes())
    if value.get("format") != FORMAT or value.get("kind") != "simulator_timing" or \
            not isinstance(value.get("identity"), dict) or value.get("identity_sha") != identity_sha(value["identity"]):
        raise ValueError(f"타이밍 식별 파일 형식 오류: {path}")
    return value


def folder_identity(folder) -> dict:
    """폴더 하나의 타이밍 식별 정보. 기록에서 읽고(전부 같아야 한다), 기록이 없으면 `simulator_timing.json`(stamp)을 쓴다.

    둘 다 있으면 서로 같아야 한다. 어느 쪽도 없으면 ValueError — 무엇과 맞대는지 모르는 채 통과시키지 않는다."""
    folder = Path(folder)
    scanned = scan(folder)
    sidecar = read_sidecar(folder) if folder.is_dir() else None
    ids = scanned["identities"]
    if len(ids) > 1:
        detail = "; ".join(f"{identity_label(v['identity'])} — {v['files']}개 파일(예: {v['example']})" for v in ids.values())
        raise ValueError(f"{folder}: 한 폴더에 타이밍이 다른 기록이 섞였다 — {detail}")
    if ids:
        identity = next(iter(ids.values()))["identity"]
        source = "records"
        if sidecar is not None and sidecar["identity"] != identity:
            raise ValueError(f"{folder}: 기록의 타이밍({identity_label(identity)})과 {SIDECAR}"
                             f"({identity_label(sidecar['identity'])})가 다르다")
    elif sidecar is not None:
        identity, source = sidecar["identity"], f"{SIDECAR}({sidecar.get('source')})"
    else:
        raise ValueError(f"{folder}: 타이밍을 알 수 있는 기록(config_summary)도 {SIDECAR}도 없다 — "
                         f"CSV만 남기는 러너면 먼저 `rerun_chain.py stamp --probe --bind-manifest …`")
    return dict(path=str(folder.resolve()), identity=identity, identity_sha=identity_sha(identity),
                label=identity_label(identity), source=source, files_scanned=scanned["files_scanned"],
                files_with_summary=scanned["files_with_summary"])


def probe_identity() -> dict:
    """지금 코드의 기본 1144 설정(`intel_1144_config`)으로 시뮬레이터를 만들어 타이밍 식별 정보를 읽는다(실행하지 않는다)."""
    from pedca_sim.scenarios import intel_1144_config
    from pedca_sim.simulator import Simulator
    return timing_identity(Simulator(intel_1144_config(4, 160, pedca=True, seed=1)).config_summary())


def bind_manifest(path, repo: Path = REPO) -> dict:
    """실행 manifest의 `pedca_sim` 소스 SHA가 지금 트리와 같은지 — 같을 때만 probe 값이 그 실행의 타이밍이다."""
    path = Path(path)
    manifest = json.loads(path.read_bytes())
    sources = manifest.get("source_sha256") or manifest.get("source_sha") or {}
    recorded = {k: v for k, v in sources.items() if k.startswith("pedca_sim/")} if isinstance(sources, dict) else {}
    if not recorded:
        raise ValueError(f"{path}: manifest에 pedca_sim 소스 SHA(source_sha256·source_sha)가 없다 — probe를 묶을 수 없다")
    now = pedca_sim_sources(repo)
    if recorded != now:
        changed = sorted(set(recorded) ^ set(now) | {k for k in recorded.keys() & now.keys() if recorded[k] != now[k]})
        raise ValueError(f"{path}: 실행 때의 pedca_sim 소스와 지금 트리가 다르다({len(changed)}개, 예: {changed[:3]}) — "
                         "그 실행을 한 커밋에서 stamp한다")
    return dict(manifest=str(path.resolve()), manifest_sha256=file_sha(path), pedca_sim_files=len(recorded))


# ======================================================================
# stamp · check · skip
# ======================================================================
def stamp(output, *, step: str, probe: bool = False, manifest=None, also=()) -> dict:
    """결과 폴더(와 `also` 폴더들 — 요약 폴더)에 `simulator_timing.json`을 남긴다."""
    chain_step(step)
    output = Path(output)
    scanned = scan(output)
    ids = scanned["identities"]
    binding = None
    if len(ids) > 1:
        folder_identity(output)  # 섞임 오류 문구를 그대로 낸다
    if ids:
        if probe:
            raise ValueError(f"{output}: 기록에 config_summary가 있다 — probe 대신 기록에서 읽는다(--probe를 빼라)")
        identity, source = next(iter(ids.values()))["identity"], "records"
    elif probe:
        if manifest is None:
            raise ValueError("--probe에는 --bind-manifest가 필요하다(실행 때 pedca_sim 소스 = 지금 트리 확인)")
        binding = bind_manifest(manifest)
        identity, source = probe_identity(), "probe"
    else:
        raise ValueError(f"{output}: config_summary가 있는 기록이 없다 — CSV만 남기는 러너면 --probe --bind-manifest")
    value = dict(format=FORMAT, kind="simulator_timing", step=step, identity=identity,
                 identity_sha=identity_sha(identity), label=identity_label(identity), source=source,
                 files_with_summary=scanned["files_with_summary"], binding=binding,
                 pedca_sim_sha256=sha(canonical(pedca_sim_sources())), git_commit=git_head(), created_utc=utc_now())

    def same(old, new):
        keep = ("format", "kind", "step", "identity", "identity_sha", "source")
        return all(old.get(k) == new.get(k) for k in keep)

    for folder in (output, *map(Path, also)):
        write_once(folder / SIDECAR, value, same=same)
    return value


def check(step: str, new, references, *, allow_legacy: bool = False, report=None) -> tuple[int, dict]:
    """새 실행 폴더와 기준 폴더들의 타이밍 식별 정보를 맞댄다. 러너의 compat·reproduce 바로 앞에 돈다.

    판정: PASS = 새 기록에 타이밍 키가 있고 기준이 모두 같은 값 / LEGACY_REFERENCE = `--allow-legacy-reference`로 연
    옛 기록 대조(옛 결과 재현) / FAIL = 그 밖(섞임, 타이밍 다름, 식별 불가)."""
    info = chain_step(step)
    new = Path(new)
    problems, refs = [], []
    try:
        mine = folder_identity(new)
    except ValueError as exc:
        mine, problems = None, [str(exc)]
    if mine is not None and not mine["identity"] and not allow_legacy:
        problems.append(f"새 기록에 타이밍 키가 없다({mine['label']}) — 표준 타이밍 시뮬레이터로 돈 기록이 아니다. "
                        "옛 결과 재현이면 --allow-legacy-reference")
    legacy_used = False
    for ref in references:
        try:
            theirs = folder_identity(ref)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        refs.append(theirs)
        if mine is None:
            continue
        if theirs["identity_sha"] == mine["identity_sha"]:
            legacy_used |= not theirs["identity"]
            continue
        if not theirs["identity"] and allow_legacy:
            legacy_used = True
            continue
        problems.append(f"기준 {ref}의 타이밍({theirs['label']})이 새 기록({mine['label']})과 다르다 — "
                        + ("옛 13 µs 기록이다. 새 체인 기록을 기준으로 주거나, 옛 결과 재현이면 --allow-legacy-reference"
                           if not theirs["identity"] else "다른 타이밍의 기록을 섞지 않는다"))
    if not references and not info["head"]:
        problems.append(f"단계 {step}는 체인 첫 러너가 아니다 — 기준 폴더(--reference)가 필요하다(앞 단계: {', '.join(info['needs'])})")
    status = "FAIL" if problems else ("LEGACY_REFERENCE" if legacy_used and allow_legacy else "PASS")
    value = dict(format=FORMAT, kind="chain_check", step=step, runner=info["runner"], gate=info["gate"], status=status,
                 new=mine, references=refs, allow_legacy_reference=allow_legacy, problems=problems,
                 checked_utc=utc_now(), git_commit=git_head())
    target = Path(report) if report else (new if new.is_dir() else new.parent) / CHECK_DIR / f"{step}-check.json"
    atomic_json(target, value)
    return (0 if status in ("PASS", "LEGACY_REFERENCE") else 1), value


def _reason(reason: str) -> str:
    reason = (reason or "").strip()
    if len(reason) < 10:
        raise ValueError("생략 이유는 문장으로 적는다(10자 이상) — 요약에 그대로 남는다")
    return reason


def skip(step: str, output, *, what: str, reason: str, decision: str = "") -> dict:
    """대조(관문 일부·자체 점검)를 생략한다는 명시적 기록. `<output>/chain_checks/<step>-skip-<what>.json`."""
    info = chain_step(step)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", what or ""):
        raise ValueError("--what은 소문자·숫자·-·_ 이름(예: hostcheck, crosscheck)")
    value = dict(format=FORMAT, kind="chain_skip", status="SKIPPED", step=step, runner=info["runner"], what=what,
                 reason=_reason(reason), decision=decision.strip(), created_utc=utc_now(), git_commit=git_head())
    path = Path(output) / CHECK_DIR / f"{step}-skip-{what}.json"
    write_once(path, value, same=lambda old, new: all(old.get(k) == new.get(k) for k in ("step", "what", "reason")))
    return value


def make_crosscheck_skip(plan_path, *, reason: str, representative, decision: str = DEFAULT_SKIP_DECISION) -> dict:
    """러너의 `--crosscheck` 자리에 넣는 생략 기록. 대표 교차 확인 보고(PASS)를 하나 이상 가리킨다."""
    plan_path = Path(plan_path)
    plan = json.loads(plan_path.read_bytes())
    reps = []
    for path in representative:
        path = Path(path)
        rep = json.loads(path.read_bytes())
        if rep.get("status") != "PASS":
            raise ValueError(f"대표 교차 확인 보고가 PASS가 아니다: {path} ({rep.get('status')})")
        reps.append(dict(path=str(path.resolve()), sha256=file_sha(path), status="PASS",
                         experiment=rep.get("experiment"), plan_sha=rep.get("plan_sha")))
    if not reps:
        raise ValueError("대표 교차 확인 보고(--representative)가 하나 이상 필요하다 — 결정 129 D4 (나)의 '한 번'이 그것이다")
    return dict(format=FORMAT, kind="crosscheck_skip", status="SKIPPED", plan_sha=sha(canonical(plan)),
                plan_path=str(plan_path.resolve()), experiment=plan.get("experiment"), reason=_reason(reason),
                decision=decision.strip() or DEFAULT_SKIP_DECISION, representative=reps,
                created_utc=utc_now(), git_commit=git_head())


def crosscheck_skip(report, plan_sha: str) -> dict | None:
    """러너 쪽: `--crosscheck`로 받은 보고가 생략 기록이면 검증해 요약에 실을 dict를, 아니면 None을 돌려준다.

    생략 기록인데 이 계획의 것이 아니거나 형식이 틀리면 ValueError(조용히 PASS 경로로 넘기지 않는다)."""
    if not isinstance(report, dict) or report.get("kind") != "crosscheck_skip":
        return None
    reps = report.get("representative")
    if (report.get("format") != FORMAT or report.get("status") != "SKIPPED" or report.get("plan_sha") != plan_sha
            or not isinstance(report.get("reason"), str) or len(report["reason"].strip()) < 10
            or not isinstance(report.get("decision"), str) or not report["decision"]
            or not isinstance(reps, list) or not reps
            or any(r.get("status") != "PASS" or not HEX64.match(str(r.get("sha256", ""))) for r in reps)):
        raise ValueError("교차 확인 생략 기록이 이 계획의 것이 아니거나 형식(이유·결정·대표 PASS 보고)이 틀렸다")
    return dict(status="SKIPPED", reason=report["reason"], decision=report["decision"],
                representative=[dict(path=r["path"], sha256=r["sha256"]) for r in reps],
                checked_utc=report.get("created_utc"))


def summary_crosscheck_ok(cross) -> bool:
    """감사 쪽: 요약에 실린 교차 확인 상태가 PASS이거나, 이유·결정·대표 보고를 갖춘 SKIPPED인가."""
    if not isinstance(cross, dict):
        return False
    if cross.get("status") == "PASS":
        return True
    reps = cross.get("representative")
    return (cross.get("status") == "SKIPPED" and isinstance(cross.get("reason"), str)
            and len(cross["reason"].strip()) >= 10 and bool(cross.get("decision"))
            and isinstance(reps, list) and bool(reps) and all(HEX64.match(str(r.get("sha256", ""))) for r in reps))


def crosscheck_text(cross, pass_text: str) -> str:
    """요약 md의 교차 확인 칸. PASS 등은 러너의 원래 문구(`pass_text`) 그대로, 생략이면 이유·근거를 적는다."""
    if isinstance(cross, dict) and cross.get("status") == "SKIPPED":
        return (f"생략(이유: {cross.get('reason')} · 근거: {cross.get('decision')} · "
                f"대표 교차 확인 {len(cross.get('representative') or [])}개)")
    return pass_text


def is_crosscheck_skip(report, plan_sha: str) -> bool:
    """감사 쪽: 보고가 이 계획의 올바른 생략 기록인가(틀리면 False — 감사는 발견으로 적는다)."""
    try:
        return crosscheck_skip(report, plan_sha) is not None
    except ValueError:
        return False


# ======================================================================
# same — 체인 첫 러너의 자체 점검(기기 간 대조·같은 실행의 재실행 일치)
# ======================================================================
def strip_volatile(value):
    """비교에서 뺄 키(VOLATILE_KEYS)를 어느 깊이든 지운 사본."""
    if isinstance(value, dict):
        return {k: strip_volatile(v) for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [strip_volatile(v) for v in value]
    return value


def _record_files(root: Path) -> dict:
    """결과 기록 파일(상대 경로 → 경로). 계획·요약·보고처럼 결과가 아닌 JSON은 `result`·`fingerprint`가 없어 빠진다."""
    out = {}
    for path in _scan_files(root):
        if path.suffix != ".json":
            continue
        try:
            value = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) and ("result" in value or "fingerprint" in value):
            out[path.relative_to(root).as_posix()] = path
    return out


def _csv_rows(path: Path) -> tuple[list[str], dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        keyed = {}
        keys = [k for k in ("combo", "num_sta", "seed", "mode", "num_vo") if k in header]
        for index, row in enumerate(reader):
            key = tuple(row[k] for k in keys) if keys else (str(index),)
            if key in keyed:
                raise ValueError(f"{path}: 같은 키의 행이 두 번 있다 {key}")
            keyed[key] = {k: v for k, v in row.items() if k not in VOLATILE_COLUMNS}
    return header, keyed


def same(a, b, *, report=None, step: str | None = None, min_items: int = 1) -> tuple[int, dict]:
    """두 폴더의 공통 결과가 같은가. JSON 기록(`result`·`fingerprint`가 있는 것)은 VOLATILE_KEYS를 뺀 전체,
    CSV(폴더면 `runs.csv`, 두 인자가 파일이면 그 CSV)는 VOLATILE_COLUMNS를 뺀 행 전체를 키(combo·num_sta·seed 등)로
    맞댄다. 정확히 같아야 한다."""
    if step is not None:
        chain_step(step)
    a, b = Path(a), Path(b)
    compared, mismatched = [], []
    if a.is_file() and b.is_file():
        # CSV 한 파일씩(main_1144·validation_0932처럼 출력이 파일 하나인 러너)
        ra, rb = {}, {}
        ca, cb = {a.name: a}, {a.name: b}
    else:
        ra, rb = _record_files(a), _record_files(b)
        # 폴더 안 CSV는 원 행 파일(`runs.csv`)만 — 요약 표는 부분 재실행이면 당연히 달라 비교 대상이 아니다.
        ca = {p.relative_to(a).as_posix(): p for p in a.rglob("runs.csv")}
        cb = {p.relative_to(b).as_posix(): p for p in b.rglob("runs.csv")}
    for rel in sorted(ra.keys() & rb.keys()):
        va, vb = (strip_volatile(json.loads(p.read_bytes())) for p in (ra[rel], rb[rel]))
        compared.append(rel)
        if canonical(va) != canonical(vb):
            mismatched.append(rel)
    for rel in sorted(ca.keys() & cb.keys()):
        ha, rows_a = _csv_rows(ca[rel])
        hb, rows_b = _csv_rows(cb[rel])
        if [h for h in ha if h not in VOLATILE_COLUMNS] != [h for h in hb if h not in VOLATILE_COLUMNS]:
            mismatched.append(f"{rel}#header")
            continue
        for key in sorted(rows_a.keys() & rows_b.keys()):
            label = f"{rel}#{'|'.join(key)}"
            compared.append(label)
            if rows_a[key] != rows_b[key]:
                mismatched.append(label)
    problems = []
    if len(compared) < min_items:
        problems.append(f"공통 결과가 {len(compared)}개 — 최소 {min_items}개를 두 폴더에서 돌려야 한다")
    if mismatched:
        problems.append(f"다른 결과 {len(mismatched)}개(예: {mismatched[:5]})")
    status = "FAIL" if problems else "PASS"
    value = dict(format=FORMAT, kind="chain_same", step=step, status=status, dir_a=str(a.resolve()), dir_b=str(b.resolve()),
                 compared=compared, mismatched=mismatched, problems=problems,
                 excluded_keys=sorted(VOLATILE_KEYS), excluded_columns=sorted(VOLATILE_COLUMNS),
                 rule="정확히 같음(실수 허용 오차 없음) — 같은 인터프리터 계열끼리 비교한다(PyPy↔CPython은 러너의 crosscheck)",
                 checked_utc=utc_now())
    target = Path(report) if report else (a.parent if a.is_file() else a) / CHECK_DIR / f"{step or 'same'}-same.json"
    atomic_json(target, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# burst-spread-seal — 결정 32 펼쳐 넣기(s3_spread prepare-static)가 읽는 봉인
# ======================================================================
def burst_spread_seal(root, *, host_dirs=("mini-main",)) -> dict:
    """`<root>/plan.json`·`<root>/summary.json`·`<root>/<host>/tasks/` 새 burst_spread 실행을 다시 검증해 봉인한다.

    검증: 계획(burst_spread.load_plan, 소스가 지금 트리와 같음), 호스트 manifest·완료 기록(merge_results — 153개 전부,
    중복 없음), 요약 = 원기록에서 다시 계산한 요약(바이트 동일), 모든 기록의 타이밍 식별 정보가 하나.
    쓰는 것: `independent_audit.json`(status PASS, tasks_audited 153)과 `COMPLETED.json` — s3_spread·s3_spread_audit가
    요구하는 키. 같은 코드의 재계산이라는 사실을 `auditor`·`independence`에 적는다."""
    from experiments import burst_spread as bs
    root = Path(root).resolve()
    plan_path, summary_path = root / "plan.json", root / "summary.json"
    plan = bs.load_plan(plan_path, verify_sources=True)
    plan_bytes, summary_bytes = plan_path.read_bytes(), summary_path.read_bytes()
    plan_sha = sha(plan_bytes)
    if plan_sha != sha(bs.canonical(plan)):
        raise ValueError("plan.json이 정규 JSON이 아니다")
    dirs = [root / d for d in host_dirs]
    merged = bs.merge_results(plan, dirs)
    expected_ids = [t["task_id"] for t in plan["tasks"]]
    if sorted(merged) != sorted(expected_ids):
        raise ValueError(f"완료 기록이 계획 {len(expected_ids)}개와 다르다(있음 {len(merged)}개) — 호환 3개까지 전부 돌린다")
    recomputed = bs.canonical(bs.summarize(plan, merged))
    if recomputed != summary_bytes:
        raise ValueError("summary.json이 원기록에서 다시 계산한 요약과 바이트가 다르다(같은 --inputs 순서로 summarize했는가)")
    identities = {}
    for d in dirs:
        for key, val in scan(d / "tasks")["identities"].items():
            identities[key] = val["identity"]
    if len(identities) != 1:
        raise ValueError(f"기록의 타이밍 식별 정보가 하나가 아니다: {[identity_label(v) for v in identities.values()]}")
    identity = next(iter(identities.values()))
    production = sum(not t["legacy"] for t in plan["tasks"])
    compatibility = sum(bool(t["legacy"]) for t in plan["tasks"])
    audit = dict(format=FORMAT, status="PASS", errors=[], tasks_audited=len(merged), plan_sha256=plan_sha,
                 summary_sha256=sha(summary_bytes), host_dirs=list(host_dirs), simulator_timing=identity,
                 simulator_timing_label=identity_label(identity),
                 auditor="experiments/rerun_chain.py burst-spread-seal",
                 independence="같은 burst_spread 코드로 원기록 검증·요약 재계산(별도 코드의 독립 감사 아님)",
                 checked_utc=utc_now(), git_commit=git_head())
    write_once(root / "independent_audit.json", audit,
               same=lambda old, new: all(old.get(k) == new.get(k) for k in
                                         ("plan_sha256", "summary_sha256", "tasks_audited", "status", "simulator_timing")))
    audit_bytes = (root / "independent_audit.json").read_bytes()
    completed = dict(format=FORMAT, production=production, compatibility=compatibility, plan_sha256=plan_sha,
                     summary_sha256=sha(summary_bytes), audit_sha256=sha(audit_bytes),
                     sealed_by="experiments/rerun_chain.py burst-spread-seal", sealed_utc=utc_now())
    write_once(root / "COMPLETED.json", completed,
               same=lambda old, new: all(old.get(k) == new.get(k) for k in
                                         ("production", "compatibility", "plan_sha256", "summary_sha256", "audit_sha256")))
    return dict(plan_sha=plan_sha, plan_git_commit=plan["git_commit"], tasks=len(merged),
                simulator_timing=identity_label(identity))


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("identity", help="폴더의 타이밍 식별 정보를 출력(쓰지 않음)")
    p.add_argument("folders", nargs="+", type=Path)

    p = sub.add_parser("stamp", help="결과·요약 폴더에 simulator_timing.json을 남긴다")
    p.add_argument("--step", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--also", action="append", default=[], type=Path, help="같은 파일을 둘 폴더(요약 폴더 등), 여러 번")
    p.add_argument("--probe", action="store_true", help="CSV만 남기는 러너 — 지금 코드의 설정을 찍는다(--bind-manifest 필수)")
    p.add_argument("--bind-manifest", type=Path, help="실행 manifest(pedca_sim 소스 SHA가 지금 트리와 같아야 한다)")

    p = sub.add_parser("check", help="새 실행 폴더와 기준 폴더의 타이밍이 같은가(러너 compat 앞)")
    p.add_argument("--step", required=True)
    p.add_argument("--new", required=True, type=Path)
    p.add_argument("--reference", action="append", default=[], type=Path, help="기준 폴더(새 체인의 앞 단계 출력), 여러 번")
    p.add_argument("--allow-legacy-reference", action="store_true",
                   help="옛 13 µs(타이밍 키 없는) 기록과 맞대기를 다시 켠다 — 옛 결과 재현 때만")
    p.add_argument("--report", type=Path)

    p = sub.add_parser("skip", help="대조 생략의 명시적 기록(요약 폴더에 남는다)")
    p.add_argument("--step", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--what", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--decision", default="")

    p = sub.add_parser("skip-crosscheck", help="러너 --crosscheck 자리에 넣을 교차 확인 생략 기록(결정 129 D4 (나))")
    p.add_argument("--plan", required=True, type=Path, help="그 러너의 plan.json")
    p.add_argument("--representative", action="append", required=True, type=Path, help="대표 교차 확인 보고(PASS), 여러 번")
    p.add_argument("--reason", required=True)
    p.add_argument("--decision", default=DEFAULT_SKIP_DECISION)
    p.add_argument("--out", required=True, type=Path)

    p = sub.add_parser("same", help="체인 첫 러너의 자체 점검 — 두 폴더(두 기계·재실행)의 공통 결과가 같은가")
    p.add_argument("--a", required=True, type=Path)
    p.add_argument("--b", required=True, type=Path)
    p.add_argument("--step")
    p.add_argument("--min-items", type=int, default=1)
    p.add_argument("--report", type=Path)

    p = sub.add_parser("burst-spread-seal", help="새 burst_spread 실행을 s3_spread가 읽는 봉인으로")
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--host-dir", action="append", default=None, help="tasks/가 있는 하위 폴더(기본 mini-main), 여러 번")

    sub.add_parser("steps", help="재실행 체인 단계 목록")
    args = parser.parse_args(argv)
    try:
        if args.command == "identity":
            for folder in args.folders:
                info = folder_identity(folder)
                print(f"{folder}: {info['label']} (출처 {info['source']}, config_summary 파일 {info['files_with_summary']}개)")
            return 0
        if args.command == "stamp":
            value = stamp(args.output, step=args.step, probe=args.probe, manifest=args.bind_manifest, also=args.also)
            print(f"{args.step}: {value['label']} → {args.output / SIDECAR}")
            return 0
        if args.command == "check":
            code, value = check(args.step, args.new, args.reference, allow_legacy=args.allow_legacy_reference,
                                report=args.report)
            print(f"{args.step} 타이밍 대조 {value['status']}" + "".join(f"\n  - {p}" for p in value["problems"]))
            return code
        if args.command == "skip":
            value = skip(args.step, args.output, what=args.what, reason=args.reason, decision=args.decision)
            print(f"{args.step} {args.what} 생략 기록: {value['reason']}")
            return 0
        if args.command == "skip-crosscheck":
            value = make_crosscheck_skip(args.plan, reason=args.reason, representative=args.representative,
                                         decision=args.decision)
            write_once(args.out, value, same=lambda old, new: all(
                old.get(k) == new.get(k) for k in ("plan_sha", "reason", "decision", "representative")))
            print(f"교차 확인 생략 기록: {args.out} (계획 {value['plan_sha'][:12]}, 대표 {len(value['representative'])}개)")
            return 0
        if args.command == "same":
            code, value = same(args.a, args.b, report=args.report, step=args.step, min_items=args.min_items)
            print(f"same {value['status']}: 비교 {len(value['compared'])}개" + "".join(f"\n  - {p}" for p in value["problems"]))
            return code
        if args.command == "burst-spread-seal":
            value = burst_spread_seal(args.root, host_dirs=tuple(args.host_dir or ("mini-main",)))
            print(json.dumps(value, ensure_ascii=False))
            return 0
        for step in CHAIN:
            needs = ", ".join(step["needs"]) or "—"
            print(f"{step['id']:>4}  {'[첫]' if step['head'] else '    '} {step['runner']}  ← {needs}\n        관문: {step['gate']}")
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
