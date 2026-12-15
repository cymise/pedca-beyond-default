"""결정 33·35·39·41 — DS-CTS 슬롯 무작위화(CWds) 정적 선별 러너.

무엇을 하나
-----------
조건 9개(16000 B 조성 3 × 한꺼번에·펼쳐 넣기 + 160 B 조성 3 × 원래 도착)에서 정적 후보를
seed 1–3으로 돌리고, 결과 전에 고정한 편입 기준(결정 39 ⑤, 결정 41 ①–③)으로 메뉴 v2의 빈자리
(M1·M2·M5)를 차례로 메꾼다. 작업은 본실험 504회 + 재사용 호환 확인 2회 = 506회(인자 없는 `run`)이고,
기본 실행 밖에 보충 묶음 `be-bytes-160` 18회(아래 "비용")가 계획에 따로 있다.

- CW 묶음 405: 후보 M4 `a2_cw7-7_ds0_p1_q2`·재시도 묶음 `a2_cw7-7_ds0_p4_q1`·M6 `a2_cw3-7_ds0_p4_q1`
  × 설정 ds0(재실행)·ds1·ds2·ds3·ds-1to0(DSr ∈ {−1, 0}) × 조건 9 × seed 3.
- QSRC 3 27: `a2_cw7-7_ds0_p1_q3` × 9 × 3.
- AGILE 54: HIGH·LOW × 9 × 3 — 설정 단계의 명시형 `BssConfig(agile_mode=...)`(GUIDE §5e), 정책은
  `DefaultPolicy`(행동 없음). M4 `ParamAction`을 얹지 않는다 — 그 `aifsn: 2`가 LOW의 P-EDCA AIFSN 3을 덮는다.
- 기준 전용 M7 `a2_cw1-3_ds0_p4_q2` 16000 B 18: 6 × 3 (16000 B 실험 E·F에 M7이 없었다).
- 재사용 호환 2: M3 16000 B vo12_be12 펼쳐 넣기 seed 1, M7 160 B vo4_be12 seed 1 — 예전 M3·M7 기록을
  재사용해도 되는지 보이는 대조.

모든 작업은 `PolicySpec(..., enforce_standard_actions=False)`로 돈다(표준 밖 cwds 3·dsr_min −1·AGILE
LOW가 섞여 있다). 실행마다 거부 0, 측정 구간 모든 창에서 의도한 파라미터가 걸려 있음을 확인한다.
표준 표기에는 `dsr_min`을 명시하지 않는다(`pin_dsr_min`·`explicit_dsr_min` 안 씀) — 실행마다 고정 항목
하나만 적용하므로 부분 갱신 함정이 생기지 않고, 여분의 `dsr_min: 0` 키는 결정 로그를 바꿔 예전 실행과의
대조를 깬다(CHECKPOINT §0e dsr_min 블록, GUIDE §5d).

측정
----
- 주 지표 = 최악 VO STA 조각 p95. 16000 B는 실험 E·F의 코호트 정의(`burst_spread_measure.reconstruct`,
  `warmup ≤ epoch < episode − 9090`), 160 B는 하네스 `worst_vo_p95_us`(측정 구간 = warm-up 뒤 구간).
  16000 B는 묶음 완료 p95도 기록한다.
- 비용 = **BE 성공 모델 바이트(STA·AP)** — `instrument_events`의 `model_success_bytes`(실험 E·F와 같은 정의,
  측정 구간에 시작해 ACK를 받은 BE DATA). 편입 기준의 BE 보호(결정 39 ⑤, 지표는 결정 44 — 선별 실행 전에
  TXOP 시도 수에서 성공 바이트로 바꿈)가 이 값을 쓴다. `be_txops`(하네스 구간 KPI — RTS로 시작한 TXOP
  **시도** 수, CTS 실패 포함이라 충돌이 늘면 커질 수 있다)는 "시도"로 표시해 함께 싣는다. 실행마다
  `be_txops` = 계측된 BE RTS 수(STA·AP 각각)를 확인한다. 시도 바이트·시도 점유 시간도 싣는다.
  예전 160 B S3 기록에는 바이트 계수기가 없다(계측 없이 돈 실행) — 그 조건의 기준 최선이 재사용 M3·M7이고
  보호 판정이 실제로 필요할 때만 보충 묶음 `be-bytes-160`(160 B M3·M7 새 실행 18회, 기본 실행 밖)이 있어야
  summarize가 계산한다. 없으면 무엇을 돌릴지 말하고 멈춘다.
- 기전 = DS-CTS **수신 이벤트**(결정 35): 채널 프레임 기록(`TraceConfig(frames=True)`)에서 시작·끝이 같은
  DS-CTS를 한 이벤트로 묶고, 그 구간에 **다른 파형**의 프레임이 하나라도 겹치면(AP 송신 포함) 수신
  안 됨으로 센다. 채널의 `overlapped` 플래그는 송신 시점에 이미 올라가 있던 프레임만 보므로(GUIDE §5e
  끝의 주의) 겹침을 모든 프레임에 대해 대칭으로 다시 계산한다. 측정 구간 [warm-up, 끝)에서 시작한
  이벤트만 센다. 겹친 상대 프레임 종류(예: 일반 경로 STA의 RTS = AGILE의 같은 슬롯 충돌)도 센다.
  이상적 PHY(전원 상호 가청, 숨은 단말 0)를 전제한다 — 이 실험 설정이 그렇다.
- DS-CTS 송신 수, P-EDCA 경로 TXOP 성공·실패, VO 집성(PPDU당 MPDU)도 기록한다.
- 채널 기록은 리스트 추가뿐이라 지문을 바꾸지 않는다(tests/test_cwds_screen.py가 켜고 끈 두 실행의 지문·
  지표가 같음을 고정한다). 실행 JSON에는 기록 전체가 아니라 셈과 기록 다이제스트만 남긴다.
- 부가 파일 `rl_series/<task_id>.json.gz`: 오프라인 RL 재구성용 VO 조각 기록 + 100 ms 칸 계수기
  (summarize·audit는 읽지 않는다).

명령
----
`plan` → `run --workers N --stop-file F` → `compat` → `summarize` → `audit`. 정확한 명령은
experiments/README.md "CWds 정적 선별" 절. `run`은 PyPy 3.12에서도 돈다(표준 라이브러리만, numpy 없음 — 결정 42: 본실행은 PyPy, 관문 83회 + CPython
교차 확인 5회).
`summarize`·`audit`·`compat`은 CPython에서만 돈다 — 보고하는 통계를 모두 CPython이 계산하게 한다.
`audit`는 시뮬레이터를 import하지 않고 실행 JSON만으로 다시 계산한다.

이 파일은 모듈 수준에서 표준 라이브러리만 import한다. 시뮬레이터는 `measure` 안에서만 부른다.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import socket
from statistics import mean, stdev
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FORMAT = 1
EXPERIMENT = "cwds_screen"
COMPOSITIONS = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}
SEEDS = (1, 2, 3)
EPISODE_US = 18_000_000
WARMUP_US = 1_000_000
#: RL 부가 파일의 시간 칸(100 ms). 500 ms 결정·1 s 미끄럼 창(결정 37·38)을 모두 재구성할 수 있는 공약수.
BIN_US = 100_000
#: Student t(df=2) 양측 95 % — seed 3개의 평균·짝지은 차이(DESIGN-agent-policy §6.3, burst_spread와 같은 값).
T95_DF2 = 4.302652729911275
#: 결정 39 ⑤: 10 %는 결정 28 관문, BE 10 %는 결정 18(STA·AP 합계).
GAIN_THRESHOLD_PCT = 10.0
BE_KEEP_RATIO = 0.9
#: 결정 39 ⑤: K = 8 유지, M8 → 재시도 묶음, 편입은 M1·M2·M5 자리부터.
FREE_SLOTS = ("M1", "M2", "M5")

M3 = "a2_cw1-3_ds0_p4_q1"
M4 = "a2_cw7-7_ds0_p1_q2"
M6 = "a2_cw3-7_ds0_p4_q1"
M7 = "a2_cw1-3_ds0_p4_q2"
BUNDLE = "a2_cw7-7_ds0_p4_q1"
QSRC3 = "a2_cw7-7_ds0_p1_q3"
#: 결정 41 ①: "CWds 0 최선" = 메뉴 v2에 남는 항목 전부 중 최선.
BASELINE_ITEMS = {"M3": M3, "M4": M4, "M6": M6, "M7": M7, "M8(bundle)": BUNDLE}
#: 결정 39 ②: CWds 변형의 바탕 후보(16000 B S3에서 1위였던 셋).
CW_BASES = (M4, BUNDLE, M6)
DS_SETTINGS = ("ds0", "ds1", "ds2", "ds3", "ds-1to0")
AGILE_ITEMS = ("AGILE-HIGH", "AGILE-LOW")
#: AGILE 논문 Table 2(`BssConfig.apply_agile_mode`) — 측정 구간에서 STA·AP에 걸려 있어야 하는 값.
AGILE_EXPECTED = {
    "AGILE-HIGH": dict(edca_aifsn={"VO": 4, "BE": 5}, pedca_aifsn=2, legacy_ds_slot_aifsn=False),
    "AGILE-LOW": dict(edca_aifsn={"VO": 2, "BE": 5}, pedca_aifsn=3, legacy_ds_slot_aifsn=True),
}
#: 예전 S3 선택 기록의 정책 이름(s3_stage1.CANDIDATES) — 메뉴 항목은 M1–M8, 나머지 둘은 표기 그대로.
S3_POLICY_NAMES = {M3: "M3", M4: "M4", M6: "M6", M7: "M7", BUNDLE: BUNDLE}
REUSE_COMPAT = (
    dict(size=16000, composition="vo12_be12", arrival="spread", item=M3, seed=1),
    dict(size=160, composition="vo4_be12", arrival="native", item=M7, seed=1),
)
#: 하네스 KPI 중 벽시계 값 — 결과(`result`)에서 빼서 실행 정보(`runtime`)에 둔다.
TIMING_KPI_KEYS = ("decision_ms_mean", "decision_ms_max")
#: CPython 3.12+ `sum()`은 부동소수 보정 합을 쓰고 PyPy는 쓰지 않는다 — 합에서 나온 실수 KPI는
#: 마지막 ulp가 다를 수 있다. compat는 이 키만 상대 오차 1e-12로 비교하고 그렇게 표시한다.
SUM_DERIVED_FLOAT_KEYS = frozenset({"vo_mean_us", "jain_vo_mean_latency"})
SUM_DERIVED_REL_TOL = 1e-12
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
TASK_ID = re.compile(r"task-\d{3}\Z")


# ======================================================================
# 정규 JSON · 원자적 기록
# ======================================================================
def canonical(value) -> bytes:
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


def read_json(path):
    """이 러너가 쓴 정규 JSON을 읽는다. 정규형이 아니면(손으로 고친 파일 등) 거부한다."""
    data = Path(path).read_bytes()
    value = json.loads(data)
    if canonical(value) != data:
        raise ValueError(f"비정규 JSON: {path}")
    return value


def _write_new(path: Path, data: bytes) -> bool:
    """임시 파일을 다 쓰고 fsync한 뒤 배타적으로 연결한다. 이미 있으면 False(덮어쓰지 않는다)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, path)
            return True
        except FileExistsError:
            return False
    finally:
        tmp.unlink(missing_ok=True)


def immutable_json(path, value) -> None:
    """한 번 쓴 기록은 바꾸지 않는다. 같은 값이면 통과, 다르면 ValueError."""
    path = Path(path)
    if path.exists() or not _write_new(path, canonical(value)):
        if read_json(path) != value:
            raise ValueError(f"기존 기록과 불일치: {path}")


def atomic_json(path, value) -> None:
    """상태·보고처럼 다시 쓰는 파일 — 임시 파일을 다 쓴 뒤 교체한다."""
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


def gzip_json_bytes(value) -> bytes:
    """mtime=0으로 압축한다 — 같은 내용이면 같은 바이트(재실행 비교·SHA가 시각에 흔들리지 않게)."""
    return gzip.compress(canonical(value), compresslevel=6, mtime=0)


def read_gzip_json(path):
    value = json.loads(gzip.decompress(Path(path).read_bytes()))
    return value


def immutable_gzip_json(path, value) -> dict:
    """RL 부가 파일을 원자적으로 쓴다. 이미 있으면 압축을 푼 내용이 같아야 한다."""
    path = Path(path)
    data = gzip_json_bytes(value)
    if path.exists() or not _write_new(path, data):
        if read_gzip_json(path) != json.loads(canonical(value)):
            raise ValueError(f"기존 RL 부가 파일과 불일치: {path}")
    return dict(path=f"rl_series/{path.name}", sha256=file_sha(path), bytes=path.stat().st_size)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ======================================================================
# 작업 목록 (결정 39·41) — 시뮬레이터 import 없이 만든다
# ======================================================================
def conditions() -> list[dict]:
    """조건 9개. 16000 B는 실험 E·F의 BE TXOP 무작위 팔(`be_mode="random"`)."""
    out = [dict(size=16000, composition=c, arrival=a, be_mode="random")
           for c in COMPOSITIONS for a in ("burst", "spread")]
    out += [dict(size=160, composition=c, arrival="native", be_mode=None) for c in COMPOSITIONS]
    return out


def condition_key(item: dict) -> str:
    return f"{item['size']}B-{item['composition']}-{item['arrival']}"


def variant_label(base: str, setting: str) -> str:
    """바탕 후보 표기의 `ds0`을 설정으로 바꾼다(`ds-1to0` = dsr_min −1, CWds 0 — GUIDE §5d 표기)."""
    if "_ds0_" not in base or setting not in DS_SETTINGS:
        raise ValueError(f"변형 표기 불가: {base!r} {setting!r}")
    return base.replace("_ds0_", f"_{setting}_")


_DS_RE = re.compile(r"_ds(?:(-?\d+)to)?(\d+)_")


def label_ds(label: str) -> tuple[int, int]:
    """표기에서 (dsr_min, CWds). AGILE은 (0, 0)."""
    if label in AGILE_ITEMS:
        return 0, 0
    match = _DS_RE.search(label)
    if match is None:
        raise ValueError(f"표기에 ds 필드가 없다: {label!r}")
    return int(match.group(1) or 0), int(match.group(2))


def is_standard_item(label: str) -> bool:
    """§9.4.2.360.3 인코딩 안인가. CWds 3(reserved)·dsr_min ≠ 0·AGILE LOW(P-EDCA AIFSN 3)는 표준 밖."""
    if label == "AGILE-LOW":
        return False
    if label == "AGILE-HIGH":
        return True
    dsr_min, cwds = label_ds(label)
    return dsr_min == 0 and cwds <= 2


#: P-EDCA Operation Parameters 필드의 인코딩 범위 — P802.11bn D2.1 §9.4.2.360.3(D2.0 동문, docs/REFERENCES.md의
#: §9.4.2.360.3 행): AIFSN ≤ 2(3 이상 reserved), CWmin·CWmax = 2^ECW − 1, ECW ≤ 3, CWds ∈ {0, 1, 2}(3 reserved),
#: PSRC 문턱 1..4, QSRC 문턱 1..3. DSr 하한은 §37.2.2 ¶2(DSr ∈ [0, CWds])라 0만 표준이다(GUIDE §8 `dsr_min`).
STANDARD_FIELD_RANGES = dict(aifsn=(0, 2), cw=(0, 1, 3, 7), cwds=(0, 2), dsr_min=0, psrc=(1, 4), qsrc=(1, 3))
_LABEL_RE = re.compile(r"a(\d+)_cw(\d+)-(\d+)_ds(?:(-?\d+)to)?(\d+)_p(\d+)_q(\d+)")


def standard_violations(label: str) -> list[str]:
    """항목이 §9.4.2.360.3 인코딩(과 §37.2.2 ¶2의 DSr 하한 0) 밖인 이유들. 빈 목록 = 표준으로 알릴 수 있는 값.

    결정 129 해석(2026-11-23): 표준 타이밍 재선별에서는 후보를 표준으로 알릴 수 있는 값으로만 제한한다."""
    if label == "AGILE-LOW":
        return ["P-EDCA AIFSN 3 — §9.4.2.360.3 AIFSN ≥ 3 reserved",
                "DS-CTS 슬롯 base = P-EDCA AIFSN(AGILE 논문 모델 호환 플래그) — §37.2.2 ¶2의 2 + DSr가 아니다"]
    if label == "AGILE-HIGH":
        return []
    m = _LABEL_RE.fullmatch(label)
    if m is None:
        raise ValueError(f"표준 범위를 판정할 수 없는 표기: {label!r}")
    aifsn, cwmin, cwmax, dsr_min, cwds, psrc, qsrc = (int(g) if g is not None else 0 for g in m.groups())
    r = STANDARD_FIELD_RANGES
    out = []
    if not r["aifsn"][0] <= aifsn <= r["aifsn"][1]:
        out.append(f"P-EDCA AIFSN {aifsn} — §9.4.2.360.3 AIFSN ≥ 3 reserved")
    for name, value in (("CWmin", cwmin), ("CWmax", cwmax)):
        if value not in r["cw"]:
            out.append(f"{name} {value} — §9.4.2.360.3 2^ECW − 1, ECW ≤ 3 밖")
    if not r["cwds"][0] <= cwds <= r["cwds"][1]:
        out.append(f"CWds {cwds} — §9.4.2.360.3 reserved")
    if dsr_min != r["dsr_min"]:
        out.append(f"DSr 하한 {dsr_min} — §37.2.2 ¶2 DSr ∈ [0, CWds] 밖(DS-CTS 슬롯 AIFSN {2 + dsr_min}, 표준 밖)")
    if not r["psrc"][0] <= psrc <= r["psrc"][1]:
        out.append(f"PSRC 문턱 {psrc} — §9.4.2.360.3 1..4 밖")
    if not r["qsrc"][0] <= qsrc <= r["qsrc"][1]:
        out.append(f"QSRC 문턱 {qsrc} — §9.4.2.360.3 1..3 밖")
    return out


def eligible_items(standard_only: bool = False) -> list[str]:
    """편입 후보 13개: CWds 변형 12(cwds ≠ 0 또는 dsr_min ≠ 0) + QSRC 3. AGILE은 후보가 아니다(결정 41 ③).

    `standard_only`(표준 타이밍 재선별, 결정 129)면 `standard_violations`가 빈 후보만 — CWds 3·DSr 하한 −1 변형이 빠진다.
    빠진 항목도 실행·보고는 그대로 한다(작업 목록 불변 — 표의 `role` = excluded_nonstandard)."""
    items = [variant_label(base, s) for base in CW_BASES for s in DS_SETTINGS if s != "ds0"]
    items = items + [QSRC3]
    return [i for i in items if not standard_violations(i)] if standard_only else items


def excluded_candidates() -> list[dict]:
    """표준 값 전용 모드에서 후보에서 빼는 항목과 이유(계획·요약에 그대로 싣는다)."""
    return [dict(item=i, reasons=standard_violations(i)) for i in eligible_items() if standard_violations(i)]


def _task(kind, group, cond, item, seed, base=None, setting=None):
    mode = {"AGILE-HIGH": "agile_high", "AGILE-LOW": "agile_low"}.get(item, "param")
    return dict(kind=kind, group=group, size=cond["size"], composition=cond["composition"],
                arrival=cond["arrival"], be_mode=cond["be_mode"], condition=condition_key(cond),
                item=item, mode=mode, base=base, setting=setting, seed=seed,
                episode_us=EPISODE_US, warmup_us=WARMUP_US)


def enumerate_tasks() -> list[dict]:
    """506개 작업. 순서: 재사용 호환 2 → ds0 재실행 81(호환 대조 대상, 일찍 `compat`를 돌릴 수 있게) → 나머지."""
    conds = {condition_key(c): c for c in conditions()}
    tasks = []
    for spec in REUSE_COMPAT:
        cond = next(c for c in conds.values() if (c["size"], c["composition"], c["arrival"])
                    == (spec["size"], spec["composition"], spec["arrival"]))
        tasks.append(_task("compat", "reuse_compat", cond, spec["item"], spec["seed"]))
    for cond in conds.values():
        for base in CW_BASES:
            for seed in SEEDS:
                tasks.append(_task("production", "cw", cond, base, seed, base=base, setting="ds0"))
    for cond in conds.values():
        for base in CW_BASES:
            for setting in DS_SETTINGS[1:]:
                for seed in SEEDS:
                    tasks.append(_task("production", "cw", cond, variant_label(base, setting), seed,
                                       base=base, setting=setting))
    for cond in conds.values():
        for seed in SEEDS:
            tasks.append(_task("production", "qsrc3", cond, QSRC3, seed))
    for cond in conds.values():
        for item in AGILE_ITEMS:
            for seed in SEEDS:
                tasks.append(_task("production", "agile", cond, item, seed))
    for cond in conds.values():
        if cond["size"] == 16000:
            for seed in SEEDS:
                tasks.append(_task("production", "m7_baseline", cond, M7, seed))
    # 보충(기본 실행 밖): 160 B M3·M7 새 실행 — 재사용 S3 기록에 없는 BE 성공 바이트를 위한 것.
    for cond in conds.values():
        if cond["size"] == 160:
            for item in (M3, M7):
                for seed in SEEDS:
                    tasks.append(_task("supplement", "be_bytes_160", cond, item, seed))
    for index, task in enumerate(tasks):
        task["task_key"] = sha(canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def compat_targets(tasks) -> list[dict]:
    """compat가 예전 기록과 맞대는 새 기록: 세 후보의 ds0 81개 + 재사용 호환 2개(= 관문 묶음 83)."""
    return [t for t in tasks if t["group"] == "reuse_compat"
            or (t["group"] == "cw" and t["setting"] == "ds0")]


#: CPython 교차 확인용 5개 — 새 코드 경로(dsr_min −1·CWds 3·160 B CWds·AGILE LOW·QSRC 3)를 하나씩 덮는다.
CROSSCHECK_SPECS = (
    dict(condition="16000B-vo12_be12-spread", item="a2_cw7-7_ds-1to0_p4_q1", seed=1),
    dict(condition="16000B-vo4_be12-burst", item="a2_cw3-7_ds3_p4_q1", seed=2),
    dict(condition="160B-vo12_be12-native", item="a2_cw7-7_ds2_p1_q2", seed=3),
    dict(condition="160B-vo4_be12-native", item="AGILE-LOW", seed=1),
    dict(condition="16000B-vo12_be0-burst", item=QSRC3, seed=1),
)


def subsets(tasks) -> dict:
    """이름 붙은 작업 묶음. `gate` = compat 관문 83(계획 순서 맨 앞), `cpython-crosscheck` = 위 5개,
    `be-bytes-160` = 보충 18(기본 실행 밖), `default` = 본실험 504 + 재사용 호환 2(인자 없는 `run`)."""
    cross = []
    for spec in CROSSCHECK_SPECS:
        match = [t["task_id"] for t in tasks if t["kind"] == "production"
                 and (t["condition"], t["item"], t["seed"]) == (spec["condition"], spec["item"], spec["seed"])]
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    return {"gate": [t["task_id"] for t in compat_targets(tasks)], "cpython-crosscheck": cross,
            "be-bytes-160": [t["task_id"] for t in tasks if t["kind"] == "supplement"],
            "default": [t["task_id"] for t in tasks if t["kind"] != "supplement"]}


def design(standard_only: bool = False) -> dict:
    """계획에 고정하는 판정 규칙(결과 전에 등록). summarize·audit가 이 값과 모듈 상수를 대조한다.

    `standard_only`면 후보(`eligible_items`)를 표준 값으로 거르고 거른 목록·이유·근거를 `candidate_filter`에 싣는다.
    다른 규칙(10 % 이득, BE 0.9배, 빈자리 셋, 동률이면 표준 우선)은 그대로다. 인자 없으면 옛 설계와 바이트까지 같다."""
    value = _design_base()
    if standard_only:
        value["eligible_items"] = eligible_items(standard_only=True)
        value["candidate_filter"] = dict(
            mode="standard_only",
            decision="129 D3 (2026-11-23): reselect with the same rule, candidates limited to values that can be "
                     "signalled by the standard",
            basis="P802.11bn D2.1 §9.4.2.360.3 field encoding (AIFSN <= 2, CWmin/CWmax = 2^ECW-1 with ECW <= 3, "
                  "CWds in {0,1,2}, PSRC 1..4, QSRC 1..3) and §37.2.2 ¶2 DSr in [0, CWds] (DSr lower bound 0)",
            excluded=excluded_candidates(),
            measured="excluded items still run and are reported (role excluded_nonstandard) but are never eligible; "
                     "known best = baseline + eligible items (same formula as before)")
    return value


def _design_base() -> dict:
    return dict(
        decisions=["33", "35", "39", "41"],
        conditions=[condition_key(c) for c in conditions()],
        seeds=list(SEEDS), episode_us=EPISODE_US, warmup_us=WARMUP_US, rl_bin_us=BIN_US,
        baseline_items=BASELINE_ITEMS, eligible_items=eligible_items(), agile_items=list(AGILE_ITEMS),
        agile_role="comparison baseline only, never eligible (decision 41 ③)",
        gain_pct="(base - item) / base * 100, base = best seed mean of baseline items in the condition",
        gain_threshold_pct=GAIN_THRESHOLD_PCT, be_keep_ratio=BE_KEEP_RATIO,
        be_metric="BE success model bytes (STA+AP) from instrument_events: BE DATA started in "
                  "[warmup, episode) and acknowledged (E/F model_success_bytes); decision 44 (2026-11-04, "
                  "before any screen result) replacing be_txops",
        be_attempts_metric="harness phase be_txops = TXOP attempts started with RTS incl. CTS failures "
                           "(reported only, labeled attempts; = BE RTS attempts by per-run check)",
        be_bytes_160_supplement="reused 160 B S3 M3/M7 records carry no byte counter; when a 160 B guard "
                                "needs a reused baseline-best item's bytes, summarize requires subset "
                                "be-bytes-160 (fresh 160 B M3/M7 runs whose fingerprint and primary must "
                                "equal the reused records)",
        pass_rule="gain >= 10 % in at least one condition AND (no BE in that condition OR "
                  "BE success bytes mean(item) >= 0.9 * BE success bytes mean(baseline-best item) there)",
        greedy="menu starts at baseline items; regret(c) = (menu_best - known_best) / known_best, "
               "known_best over all measured non-AGILE items; add the passing item that most reduces "
               "sum_c regret; stop at 3 or when no passing item reduces it",
        tie="top two by reduction are tied when, in every condition where either lowers the menu best, "
            "the paired seed CI95 of their difference includes 0; on a tie prefer a standard item "
            "(cwds <= 2, dsr_min 0) over a non-standard one (cwds 3, dsr_min -1)",
        free_slots=list(FREE_SLOTS), m8="retry bundle " + BUNDLE, t95_df2=T95_DF2,
        primary={"16000": "worst VO STA fragment p95, E/F cohort (burst_spread_measure.reconstruct)",
                 "160": "harness phase worst_vo_p95_us"},
        ds_cts_event="decision 35: identical (start, end) DS-CTS = one event; received iff no frame of "
                     "another signal identity (incl. any AP transmission) overlaps it, overlap symmetric "
                     "over all frames; events starting in [warmup, episode)",
    )


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스. 시뮬레이터 전체 + 이 러너 + 가져다 쓰는 측정 부품 둘."""
    files = sorted((repo / "pedca_sim").rglob("*.py"))
    files += [repo / "experiments" / name for name in
              ("cwds_screen.py", "burst_spread_inputs.py", "burst_spread_measure.py")]
    return {p.relative_to(repo).as_posix(): file_sha(p) for p in files}


def git(*args) -> str:
    return subprocess.run(("git", *args), cwd=REPO, check=True,
                          capture_output=True).stdout.decode().strip()


def git_head_or_none() -> str | None:
    try:
        return git("rev-parse", "HEAD")
    except Exception:
        return None


def plan_value(git_commit: str, sources: dict, standard_only: bool = False) -> dict:
    tasks = enumerate_tasks()
    groups = {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), production=sum(t["kind"] == "production" for t in tasks),
                            compat=sum(t["kind"] == "compat" for t in tasks),
                            supplement=sum(t["kind"] == "supplement" for t in tasks), by_group=groups),
                subsets=subsets(tasks), design=design(standard_only), tasks=tasks)


def create_plan(path, standard_only: bool = False) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(재현: 계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    sources = source_hashes()
    commit = git("rev-parse", "HEAD")
    for name, digest in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        if sha(data) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, standard_only)
    immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("cwds_screen 계획이 아니다")
    tasks = enumerate_tasks()
    # 표준 값 전용 계획(결정 129, `plan --standard-only`)이면 그 설계와, 아니면 옛 설계와 맞댄다.
    want = design(standard_only=True) if "candidate_filter" in (plan.get("design") or {}) else design()
    if plan.get("tasks") != tasks or plan.get("design") != want or plan.get("subsets") != subsets(tasks):
        raise ValueError("계획의 작업 목록·묶음·판정 규칙이 이 러너의 고정 설계와 다르다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40:
        raise ValueError("계획에 git commit 누락")
    if not plan.get("source_sha"):
        raise ValueError("계획에 source SHA 누락")
    return plan


def plan_sha(plan) -> str:
    return sha(canonical(plan))


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


# ======================================================================
# DS-CTS 수신 이벤트 (결정 35) — 순수 함수, 합성 기록으로 시험한다
# ======================================================================
def _frame_row(frame) -> tuple:
    """FrameRecord 또는 같은 키의 dict → (start, end, kind, tx, via_pedca, ac, overlapped)."""
    get = frame.get if isinstance(frame, dict) else (lambda key, default=None: getattr(frame, key, default))
    return (get("start_time"), get("end_time"), str(get("kind")), get("tx"),
            bool(get("via_pedca", False)), get("ac"), bool(get("overlapped", False)))


def partner_class(row, ap_ids) -> str:
    """겹친 상대 프레임의 분류 `종류/송신자 역할/경로/AC` (예: `rts/sta/edca/BE`)."""
    _, _, kind, tx, via_pedca, ac, _ = row
    return f"{kind}/{'ap' if tx in ap_ids else 'sta'}/{'pedca' if via_pedca else 'edca'}/{ac or '-'}"


def ds_cts_events(frames, ap_ids) -> list[dict]:
    """DS-CTS 이벤트 목록(시작 시각순).

    - 시작·끝이 같은 DS-CTS 프레임 = 같은 파형(`Frame.signal_identity`) = 이벤트 하나. 송신자 수를 센다.
    - 이벤트 구간 [s, e)와 겹치는(`start < e and s < end`) 다른 파형의 프레임이 하나라도 있으면 수신
      안 됨. 시작·끝이 다른 DS-CTS도 다른 파형이다. 겹침은 모든 프레임에 대해 대칭으로 본다 — 채널
      `overlapped` 플래그(송신 시점에 이미 올라간 프레임만 봄)는 늦게 시작한 상대를 놓친다.
    - AP가 그 구간에 송신 중이면(겹친 프레임의 송신자가 AP, 또는 AP가 그 DS-CTS의 송신자) 수신 안 됨.
    - `flag_overlapped`: 묶음의 어느 DS-CTS에든 채널 플래그가 붙었는가(비대칭 진단용).
    """
    ap_ids = frozenset(ap_ids)
    rows = sorted((_frame_row(f) for f in frames), key=lambda r: (r[0], r[1]))
    starts = [r[0] for r in rows]
    max_duration = max((r[1] - r[0] for r in rows), default=0)
    groups: dict[tuple[int, int], list] = {}
    for row in rows:
        if row[2] == "ds_cts":
            groups.setdefault((row[0], row[1]), []).append(row)
    events = []
    for (s, e), members in sorted(groups.items()):
        lo = bisect.bisect_left(starts, s - max_duration)
        hi = bisect.bisect_left(starts, e)
        partners = [r for r in rows[lo:hi]
                    if r[1] > s and not (r[2] == "ds_cts" and r[0] == s and r[1] == e)]
        sender_ap = any(m[3] in ap_ids for m in members)
        ap_overlap = sender_ap or any(r[3] in ap_ids for r in partners)
        events.append(dict(
            start_us=s, end_us=e, senders=len(members),
            received=not partners and not sender_ap,
            ap_overlap=ap_overlap,
            flag_overlapped=any(m[6] for m in members),
            partners=sorted(partner_class(r, ap_ids) for r in partners),
        ))
    return events


def summarize_ds_cts(events, start_us, end_us) -> dict:
    """[start_us, end_us)에서 시작한 이벤트의 셈."""
    selected = [ev for ev in events if start_us <= ev["start_us"] < end_us]
    senders_hist, frames_by_class, events_by_class = {}, {}, {}
    for ev in selected:
        key = str(ev["senders"])
        senders_hist[key] = senders_hist.get(key, 0) + 1
        for cls in ev["partners"]:
            frames_by_class[cls] = frames_by_class.get(cls, 0) + 1
        for cls in set(ev["partners"]):
            events_by_class[cls] = events_by_class.get(cls, 0) + 1
    received = sum(ev["received"] for ev in selected)
    return dict(
        window_us=[start_us, end_us],
        events=len(selected), received_events=received, collided_events=len(selected) - received,
        ds_cts_frames=sum(ev["senders"] for ev in selected),
        senders_per_event=dict(sorted(senders_hist.items(), key=lambda kv: int(kv[0]))),
        events_with_ap_overlap=sum(ev["ap_overlap"] for ev in selected),
        events_flag_overlapped=sum(ev["flag_overlapped"] for ev in selected),
        collided_events_by_partner_class=dict(sorted(events_by_class.items())),
        partner_frames_by_class=dict(sorted(frames_by_class.items())),
    )


def bin_counts(times, episode_us, bin_us=BIN_US) -> list[int]:
    """시각 목록 → [0, episode) 100 ms 칸 계수. 범위 밖 시각은 오류(조용히 버리지 않는다)."""
    n = episode_us // bin_us
    counts = [0] * n
    for t in times:
        if not 0 <= t < episode_us:
            raise ValueError(f"칸 범위 밖 시각 {t}")
        counts[t // bin_us] += 1
    return counts


# ======================================================================
# 실행 (시뮬레이터 import는 이 절의 함수 안에서만)
# ======================================================================
def _screen_build(seed, *, inner, agile_mode, trace):
    """기존 빌더의 설정을 받아 (1) AGILE이면 명시형 BSS의 `agile_mode`를 정하고 (2) 채널 기록을 켠다.

    `replace(bss, agile_mode=...)`는 `BssConfig.__post_init__` → `apply_agile_mode()`로 STA EDCA AIFSN과
    P-EDCA AIFSN·DS-CTS 호환 플래그, 그리고 `ap_edca`의 AIFSN까지 표 값으로 민다. 하네스 env.reset()도 같은
    BSS 사본을 떠서 같은 일을 하므로(`ScenarioSpec.check_config`의 D1) 설정이 다시 쓰이지 않는다.
    """
    from dataclasses import replace
    from pedca_sim.config import TraceConfig

    config = inner(seed)
    changes = {}
    if agile_mode is not None:
        (bss,) = config.bss
        changes["bss"] = [replace(bss, agile_mode=agile_mode)]
    if trace:
        changes["trace"] = TraceConfig(frames=True)
    return replace(config, **changes) if changes else config


def build_scenario(task: dict, *, trace: bool = True):
    """작업의 ScenarioSpec. 16000 B는 `burst_spread_measure.run_one`, 160 B는 `s3_stage1`의 정적 선택과 같은 빌더."""
    import functools
    import math as _math
    from experiments.burst_spread_inputs import make_scenario
    from pedca_sim.config import AgileMode
    from pedca_sim.harness.spec import ScenarioSpec, s3_static_intel

    num_vo, num_be = COMPOSITIONS[task["composition"]]
    episode_us, warmup_us = task["episode_us"], task["warmup_us"]
    if task["size"] == 16000:
        base = make_scenario(num_vo, num_be, task["arrival"], task["be_mode"],
                             episode_us=episode_us, warmup_us=warmup_us)
    elif task["size"] == 160:
        if task["arrival"] != "native":
            raise ValueError("160 B는 원래 도착만")
        if (episode_us, warmup_us) == (EPISODE_US, WARMUP_US):
            # s3_stage1.scenario()와 글자 그대로 같은 호출.
            base = s3_static_intel(num_vo, num_be, vo_msdu_bytes=160, name=task["composition"])
        else:  # 짧은 시험용 — 시간 축만 다르다.
            window_us = _math.gcd(1_000_000, episode_us, warmup_us)
            base = s3_static_intel(num_vo, num_be, vo_msdu_bytes=160, episode_us=episode_us,
                                   window_us=window_us, warmup_windows=warmup_us // window_us,
                                   name=task["composition"])
    else:
        raise ValueError(f"알 수 없는 크기 {task['size']}")
    agile = {"agile_high": AgileMode.HIGH, "agile_low": AgileMode.LOW}.get(task["mode"])
    name = base.name if agile is None else f"{base.name}-{task['mode'].replace('_', '-')}"
    spec = ScenarioSpec(name=name, window_us=base.window_us, phases=base.phases,
                        build=functools.partial(_screen_build, inner=base.build, agile_mode=agile,
                                                trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec


def _policy_spec(task):
    import functools
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction
    from pedca_sim.harness import DefaultPolicy, FixedParamsPolicy, PolicySpec

    if task["mode"] == "param":
        action = ParamAction(pedca=parse_combo_label(task["item"]))
        return action, PolicySpec(task["item"], functools.partial(FixedParamsPolicy, action),
                                  enforce_standard_actions=False)
    return None, PolicySpec(task["item"], DefaultPolicy, enforce_standard_actions=False)


def _capture(env, num_vo):
    """에피소드가 끝난 시점의 STA 상태(파라미터·VO 큐)와 채널 기록을 꺼낸다."""
    from pedca_sim.agent.types import PEDCA_PARAM_KEYS

    sim = env.sim
    stations, vo = [], {}
    for sta in sim.stations:
        stations.append(dict(
            id=sta.id, is_ap=sta.is_ap, vo_enabled=sta.vo_enabled, pedca_member=bool(sta.pedca_enabled),
            edca_aifsn={ac: sta.edca_params.aifsn[ac] for ac in ("VO", "BE")},
            pedca={**{k: getattr(sta.pedca_params, k) for k in PEDCA_PARAM_KEYS},
                   "dsr_min": sta.pedca_params.dsr_min},
            legacy_ds_slot_aifsn=bool(sta.pedca_params.legacy_ds_slot_aifsn)))
        if sta.is_ap or not sta.vo_enabled:
            continue
        edcaf = sta.edcafs["VO"]
        vo[sta.id] = dict(
            success=[(f.enqueue_time, f.payload_bytes, f.end_time) for f in edcaf.tx_success],
            queue=[(f.enqueue_time, f.payload_bytes) for f in edcaf.queue],
            dropped=[(f.enqueue_time, f.payload_bytes) for f in
                     list(edcaf.tx_dropped) + list(edcaf.tx_lifetime_dropped)],
            drops=dict(retry=len(edcaf.tx_dropped), lifetime=len(edcaf.tx_lifetime_dropped)),
            active=1 <= sta.id <= num_vo)
    trace = sim.trace
    return dict(stations=stations, vo=vo, trace=trace,
                ap_ids=[s.id for s in sim.stations if s.is_ap],
                transmissions=sim.channel.transmission_count,
                collision_events=sim.channel.collision_events)


def _strip_timing(kpi: dict) -> dict:
    return {k: v for k, v in kpi.items() if k not in TIMING_KPI_KEYS}


def _check_params(task, scenario, ep, captured, action) -> dict:
    """거부 0, 의도한 파라미터가 측정 구간의 모든 창과 끝 시점에 STA·AP에 걸려 있는가. 아니면 ValueError."""
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    applied = [d for d in decisions if d["applied"]]
    measured = [d for d in decisions if d["decided"]]  # 창 1부터 = warm-up 뒤 모든 창
    stations = captured["stations"]
    num_vo, _ = COMPOSITIONS[task["composition"]]
    active_vo = [s for s in stations if not s.get("is_ap") and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active_vo) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    if task["mode"] == "param":
        expected = dict(action.pedca)
        if len(applied) != 1 or applied[0]["start_us"] != scenario.window_us:
            raise ValueError("첫 창 직후 단 한 번 정책을 적용해야 함")
        for d in measured:
            view = d["info"]["bss_params"][0]["pedca"]
            for key, value in expected.items():
                if view.get(key, 0 if key == "dsr_min" else None) != value:
                    raise ValueError(f"창 {d['window']}: BSS P-EDCA {key} 불일치")
        final = {}
        for s in active_vo:
            if not s["pedca_member"]:
                raise ValueError(f"STA {s['id']}: P-EDCA 멤버가 아님")
            actual = {k: s["pedca"][k] for k in expected}
            if actual != expected:
                raise ValueError(f"STA {s['id']}: 최종 P-EDCA 파라미터 불일치 {actual} != {expected}")
            if s["pedca"]["dsr_min"] != expected.get("dsr_min", 0):
                raise ValueError(f"STA {s['id']}: dsr_min 불일치")
            final[str(s["id"])] = actual
        return dict(mode="param", expected=expected, windows_checked=len(measured), final_pedca_params=final,
                    dsr_min_active=(all(s["pedca"]["dsr_min"] == -1 for s in active_vo)
                                    if expected.get("dsr_min") == -1 else None))
    table = AGILE_EXPECTED[task["item"]]
    if applied:
        raise ValueError("AGILE 기준선에 정책 행동이 적용됨")
    for d in measured:
        info = d["info"]
        if {ac: info["aifsn"][ac] for ac in ("VO", "BE")} != table["edca_aifsn"]:
            raise ValueError(f"창 {d['window']}: BSS EDCA AIFSN 불일치")
        if info["pedca_aifsn"] != table["pedca_aifsn"]:
            raise ValueError(f"창 {d['window']}: P-EDCA AIFSN 불일치")
        ap_entries = [e for e in info["sta_params"] if e["sta_id"] in captured["ap_ids"]]
        if len(ap_entries) != 1 or {ac: ap_entries[0]["edca"]["aifsn"][ac] for ac in ("VO", "BE")} != table["edca_aifsn"]:
            raise ValueError(f"창 {d['window']}: AP EDCA AIFSN 불일치")
    for s in stations:
        if s["edca_aifsn"] != table["edca_aifsn"]:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN 불일치 {s['edca_aifsn']}")
        if not s["is_ap"] and (s["pedca"]["aifsn"] != table["pedca_aifsn"]
                               or s["legacy_ds_slot_aifsn"] != table["legacy_ds_slot_aifsn"]):
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA AIFSN·DS-CTS 호환 플래그 불일치")
    summary = ep.config_summary
    if (summary["pedca_aifsn"] != [table["pedca_aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [table["legacy_ds_slot_aifsn"]]
            or {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")} != table["edca_aifsn"]):
        raise ValueError("설정 요약의 AGILE 값 불일치")
    ap = [s for s in stations if s["is_ap"]]
    return dict(mode=task["mode"], expected=table, windows_checked=len(measured),
                sta_edca_aifsn=active_vo[0]["edca_aifsn"], sta_pedca_aifsn=active_vo[0]["pedca"]["aifsn"],
                ap_edca_aifsn=ap[0]["edca_aifsn"], legacy_ds_slot_aifsn=table["legacy_ds_slot_aifsn"],
                final_pedca_params={str(s["id"]): {k: s["pedca"][k] for k in
                                                   ("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold",
                                                    "qsrc_threshold")} for s in active_vo})


def _vo_fragments(task, captured):
    """RL 부가 파일의 조각 기록(성공 → 폐기 −2 → 미완료 −1 순, STA 순)."""
    sta_ids, enqueue, success = [], [], []
    for sid in sorted(captured["vo"]):
        v = captured["vo"][sid]
        if not v["active"]:
            if v["success"] or v["queue"] or v["dropped"]:
                raise ValueError(f"비활성 VO STA {sid}에 트래픽")
            continue
        rows = [(e, t) for e, _, t in v["success"]] + [(e, -2) for e, _ in v["dropped"]] \
            + [(e, -1) for e, _ in v["queue"]]
        for e, t in rows:
            sta_ids.append(sid)
            enqueue.append(e)
            success.append(t)
    return dict(sta_id=sta_ids, enqueue_us=enqueue, success_us=success)


def measure(task: dict, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """작업 하나를 돌린다. 반환: (결정적 결과, RL 부가 내용 또는 None, 벽시계 정보).

    `trace=False`는 시험 전용(채널 기록을 켜고 끈 두 실행의 대조) — 기록에서 오는 셈이 빠진다.
    """
    from experiments.burst_spread_inputs import input_records
    from experiments.burst_spread_measure import digest, instrument_events, reconstruct, summarize_events
    from pedca_sim.harness import run_episode
    from pedca_sim.harness.result import jsonable

    num_vo, num_be = COMPOSITIONS[task["composition"]]
    seed, episode_us, warmup_us = task["seed"], task["episode_us"], task["warmup_us"]
    if episode_us % BIN_US:
        raise ValueError("에피소드 길이는 100 ms의 배수")
    scenario = build_scenario(task, trace=trace)
    action, policy = _policy_spec(task)
    captured = {}
    with instrument_events(True) as events:
        ep = run_episode(scenario, policy, seed,
                         inspect=lambda env, _policy: captured.update(_capture(env, num_vo)))
    params = _check_params(task, scenario, ep, captured, action)
    (phase_spec,) = scenario.phases
    if (phase_spec.start_us, phase_spec.end_us) != (warmup_us, episode_us):
        raise ValueError("측정 구간이 [warm-up, 끝)이 아님")
    phase = ep.phase_kpi[phase_spec.label]
    final_obs = ep.final_obs or {}
    active = dict(num_active_sta=final_obs.get("num_active_sta"),
                  num_active_pedca=final_obs.get("num_active_pedca"))
    if active != dict(num_active_sta=num_vo + num_be, num_active_pedca=num_vo):
        raise ValueError(f"활성 STA 관측 불일치 {active}")

    # ---- VO 지연 ----
    vo = {sid: v for sid, v in captured["vo"].items() if v["active"]}
    input_sha = epoch_sha = measurement = None
    if task["size"] == 16000:
        records = list(input_records(seed, num_vo, task["arrival"], episode_us=episode_us, warmup_us=0))
        if any(v["drops"]["retry"] or v["drops"]["lifetime"] for v in vo.values()):
            raise ValueError("VO 폐기가 있어 FIFO 복원 불가")
        success = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]]
                   for sid, v in vo.items()}
        for sid in success:
            expected = [r for r in records if r["sta_id"] == sid][len(success[sid]):]
            if [(r["enqueue_us"], r["size_bytes"]) for r in expected] != [tuple(q) for q in vo[sid]["queue"]]:
                raise ValueError(f"STA {sid}: 미완료 입력과 실제 큐 불일치")
        measured = reconstruct(records, success, episode_us, warmup_us)
        measurement = {k: v for k, v in measured.items() if not isinstance(v, list)}
        measurement["missing_fragment_sta"] = measured["missing_fragment_sta"]
        measurement["missing_group_sta"] = measured["missing_group_sta"]
        primary_metric, primary = "worst_sta_fragment_p95_us", measured["worst_sta_fragment_p95_us"]
        input_sha = digest(records)
        epoch_sha = digest([{k: r[k] for k in ("sta_id", "group_id", "fragment_id", "size_bytes", "epoch_us")}
                            for r in records])
        cohort = len(measured["fragments"])
    else:
        primary_metric, primary = "worst_vo_p95_us", phase["worst_vo_p95_us"]
        cohort = None
    if not isinstance(primary, (int, float)) or not math.isfinite(primary) or primary <= 0:
        raise ValueError(f"주 지표가 유한 양수가 아님: {primary!r}")

    # ---- 계측 사건(run_one과 같은 요약) ----
    summary = summarize_events(events, warmup_us, episode_us)
    vo_rts = sum(v["rts_attempts"] for k, v in summary["sources"].items() if k.startswith("VO_sta_"))
    histogram = summary["vo_data_mpdu_count_distribution"]
    ppdus = sum(histogram.values())
    summary["vo_rts_per_1000_cohort_fragments"] = 1000 * vo_rts / cohort if cohort else None
    summary["vo_data_mpdu_mean_per_ppdu"] = (sum(int(k) * v for k, v in histogram.items()) / ppdus
                                             if ppdus else None)
    sources = summary["sources"]
    rts = {role: sum(sources[f"BE_{role}_pedca{p}"]["rts_attempts"] for p in (0, 1)) for role in ("sta", "ap")}
    be = dict(txops_total=phase["be_txops"], txops_sta=phase["be_txops_sta"], txops_ap=phase["be_txops_ap"],
              rts_events_sta=rts["sta"], rts_events_ap=rts["ap"],
              model_success_bytes=sum(summary["be"][r]["model_success_bytes"] for r in ("sta", "ap")),
              model_transmitted_bytes=sum(summary["be"][r]["model_transmitted_bytes"] for r in ("sta", "ap")),
              data_attempts=sum(summary["be"][r]["data_attempts"] for r in ("sta", "ap")),
              data_attempt_airtime_us=sum(summary["be"][r]["data_attempt_airtime_us"] for r in ("sta", "ap")))
    if (be["txops_sta"], be["txops_ap"]) != (rts["sta"], rts["ap"]):
        raise ValueError(f"BE TXOP(하네스) ≠ 계측 BE RTS: {be}")
    pedca_path = sources["VO_sta_pedca1"]
    edca_path = sources["VO_sta_pedca0"]

    # ---- 채널 기록 → DS-CTS 수신 이벤트 ----
    rl = None
    trace_info = ds_cts = None
    if trace:
        tr = captured["trace"]
        if tr is None or tr.truncated:
            raise ValueError("채널 기록이 없거나 잘렸다")
        frames = tr.frames
        if len(frames) != captured["transmissions"]:
            raise ValueError("채널 기록 수 ≠ 채널 전송 수")
        h = hashlib.sha256()
        by_kind = {}
        for f in frames:
            h.update(f"{f.frame_id},{f.kind},{f.tx},{f.rx},{f.start_time},{f.end_time},{f.ac},"
                     f"{f.ppdu_format},{int(f.via_pedca)},{int(f.overlapped)},{f.mpdu_count}\n".encode())
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        flagged = sum(f.overlapped for f in frames)
        if flagged != captured["collision_events"]:
            raise ValueError("기록의 겹침 플래그 수 ≠ 채널 충돌 수")
        events_ds = ds_cts_events(frames, captured["ap_ids"])
        ds_cts = summarize_ds_cts(events_ds, warmup_us, episode_us)
        if not ds_cts["ds_cts_frames"] == summary["ds_cts_transmissions"] == phase["ds_transmitted"]:
            raise ValueError("DS-CTS 송신 수 불일치(기록·계측·하네스)")
        trace_info = dict(frames=len(frames), by_kind=dict(sorted(by_kind.items())),
                          flag_overlapped_frames=flagged, digest_sha256=h.hexdigest())
        whole = summarize_ds_cts(events_ds, 0, episode_us)
        vo_txops = [e for e in events if e["kind"] == "txop_complete" and e["ac"] == "VO" and not e["is_ap"]]
        be_rts = [e for e in events if e["kind"] == "rts" and e["ac"] == "BE"]
        bins = dict(
            channel_transmissions=bin_counts((f.start_time for f in frames), episode_us),
            channel_collision_events=bin_counts((f.start_time for f in frames if f.overlapped), episode_us),
            ds_cts_senders=bin_counts((f.start_time for f in frames if f.kind == "ds_cts"), episode_us),
            ds_cts_events=bin_counts((ev["start_us"] for ev in events_ds), episode_us),
            ds_cts_received_events=bin_counts((ev["start_us"] for ev in events_ds if ev["received"]), episode_us),
            be_txops_sta=bin_counts((e["start_us"] for e in be_rts if not e["is_ap"]), episode_us),
            be_txops_ap=bin_counts((e["start_us"] for e in be_rts if e["is_ap"]), episode_us),
            vo_txop_success_pedca=bin_counts((e["end_us"] for e in vo_txops if e["via_pedca"] and e["success"]), episode_us),
            vo_txop_failure_pedca=bin_counts((e["end_us"] for e in vo_txops if e["via_pedca"] and not e["success"]), episode_us),
            vo_txop_success_edca=bin_counts((e["end_us"] for e in vo_txops if not e["via_pedca"] and e["success"]), episode_us),
            vo_txop_failure_edca=bin_counts((e["end_us"] for e in vo_txops if not e["via_pedca"] and not e["success"]), episode_us),
        )
        # 칸 합과 맞대는 에피소드 전체 총계 — 칸과 다른 경로(채널·하네스 KPI)에서 가져온다.
        totals = dict(
            channel_transmissions=captured["transmissions"],
            channel_collision_events=captured["collision_events"],
            ds_cts_senders=ep.kpi["ds_transmitted"],
            ds_cts_events=whole["events"], ds_cts_received_events=whole["received_events"],
            be_txops_sta=ep.kpi["be_txops_sta"], be_txops_ap=ep.kpi["be_txops_ap"],
            vo_txop_success_pedca=sum(1 for e in vo_txops if e["via_pedca"] and e["success"]),
            vo_txop_failure_pedca=sum(1 for e in vo_txops if e["via_pedca"] and not e["success"]),
            vo_txop_success_edca=sum(1 for e in vo_txops if not e["via_pedca"] and e["success"]),
            vo_txop_failure_edca=sum(1 for e in vo_txops if not e["via_pedca"] and not e["success"]),
        )
        rl = dict(format=1, task_id=task.get("task_id"), task_key=task.get("task_key"),
                  condition=task["condition"], item=task["item"], mode=task["mode"], size=task["size"],
                  composition=task["composition"], arrival=task["arrival"], seed=seed,
                  num_active_sta=active["num_active_sta"], num_active_pedca=active["num_active_pedca"],
                  episode_us=episode_us, warmup_us=warmup_us, bin_us=BIN_US, n_bins=episode_us // BIN_US,
                  fragments=_vo_fragments(task, captured), bins=bins,
                  definitions=dict(
                      fragments="active VO STA MSDU/fragment records over the whole episode; success_us = "
                                "ACK/BlockAck time; -1 = still queued at episode end; -2 = dropped",
                      channel_transmissions="frames put on the medium, by start time",
                      channel_collision_events="channel overlapped flag at transmit time (asymmetric; "
                                               "= RunResult medium collisions), by start time",
                      ds_cts_senders="DS-CTS frames, by start time",
                      ds_cts_events="decision 35 events (identical start/end = 1), by event start",
                      ds_cts_received_events="events with no overlapping frame of another identity and no "
                                             "AP transmission, by event start",
                      be_txops="BE TXOP starts (= BE RTS attempts; harness be_txops), by RTS start",
                      vo_txop="VO STA TXOP completions by end time; pedca = P-EDCA path (after DS-CTS)"))
        trace_info["episode_totals"] = totals
    result = jsonable(dict(
        format=FORMAT, task=task, condition=task["condition"], item=task["item"], mode=task["mode"],
        standard=is_standard_item(task["item"]),
        scenario=ep.scenario, policy=ep.policy, seed=ep.seed, episode_us=ep.episode_us,
        window_us=ep.window_us, num_windows=ep.num_windows, phase_label=phase_spec.label,
        fingerprint=ep.fingerprint,
        primary=dict(metric=primary_metric, value_us=primary),
        secondary=dict(
            group_completion_p95_us=(measurement or {}).get("worst_sta_group_completion_p95_us"),
            harness_worst_vo_p95_us=phase["worst_vo_p95_us"], harness_worst_vo_p99_us=phase["worst_vo_p99_us"],
            pooled_vo_p95_us=phase["pooled_vo_p95_us"]),
        be=be,
        mechanism=dict(
            ds_cts=ds_cts, ds_cts_transmissions=summary["ds_cts_transmissions"],
            pedca_txop_successes=pedca_path["txop_successes"], pedca_txop_failures=pedca_path["txop_failures"],
            edca_vo_txop_successes=edca_path["txop_successes"], edca_vo_txop_failures=edca_path["txop_failures"],
            vo_data_mpdu_mean_per_ppdu=summary["vo_data_mpdu_mean_per_ppdu"],
            vo_data_mpdu_count_distribution=histogram),
        phase_kpi=_strip_timing(phase), kpi=_strip_timing(ep.kpi),
        event_summary=summary, measurement=measurement,
        input_sha256=input_sha, epoch_payload_sha256=epoch_sha,
        final_pedca_params=params["final_pedca_params"], params_check=params,
        applied_actions=[dict(window=d["window"], action=d["action"]) for d in ep.decisions if d["applied"]],
        active=active, trace=trace_info, config_summary=ep.config_summary,
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True,
                    ds_cts_counts_consistent=bool(trace), trace_complete=bool(trace)),
    ))
    timing = dict(episode_wall_s=ep.wall_s,
                  decision_ms_mean=ep.kpi.get("decision_ms_mean"), decision_ms_max=ep.kpi.get("decision_ms_max"))
    return result, rl, jsonable(timing)


def _renice(target=10) -> int | None:
    """작업자만 nice 10 이상으로 낮춘다(burst_spread._worker와 같은 규칙)."""
    if not hasattr(os, "nice"):
        return None
    current = os.nice(0)
    if current < target:
        current = os.nice(target - current)
    return current


def interpreter() -> dict:
    return dict(python_implementation=platform.python_implementation(),
                python_version=platform.python_version(), python_full=sys.version.replace("\n", " "),
                platform=platform.platform())


def execute_task(task, plan_sha_value, plan_sources, output, *, renice=True, measure_fn=None):
    """작업자 본체. 소스 SHA를 앞뒤로 확인하고, RL 부가 파일을 먼저 쓴 뒤 결과를 돌려준다."""
    nice = _renice() if renice else None
    started, began = utc_now(), time.monotonic()
    before = source_hashes()
    if before != plan_sources:
        raise ValueError("작업자 소스 SHA가 계획과 다르다")
    result, rl, timing = (measure_fn or measure)(task)
    if source_hashes() != before:
        raise ValueError("실행 중 소스 변경")
    rl_info = immutable_gzip_json(Path(output) / "rl_series" / f"{task['task_id']}.json.gz", rl)
    runtime = dict(host=socket.gethostname(), pid=os.getpid(), nice=nice, started_utc=started,
                   finished_utc=utc_now(), wall_s=time.monotonic() - began, git_head=git_head_or_none(),
                   source_sha=before, plan_sha=plan_sha_value, **interpreter(), **timing)
    return result, runtime, rl_info


def _worker(args):
    task, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def validate_completion(record, task, plan_sha_value, plan_sources) -> None:
    """완료 기록 하나를 검증한다. 어긋나면 ValueError(재개·요약 모두 이것을 쓴다)."""
    if (record.get("format") != FORMAT or record.get("status") != "complete"
            or record.get("task") != task or record.get("plan_sha") != plan_sha_value
            or not isinstance(record.get("result"), dict)
            or record.get("result_sha") != sha(canonical(record["result"]))):
        raise ValueError(f"완료 기록 구조·SHA 불일치: {task['task_id']}")
    result = record["result"]
    if result.get("task") != task or not HEX64.fullmatch(str(result.get("fingerprint", ""))):
        raise ValueError(f"결과 task·지문 불일치: {task['task_id']}")
    checks = result.get("checks", {})
    if (checks.get("rejections") != 0 or checks.get("params_active") is not True
            or checks.get("be_txops_equals_be_rts") is not True or checks.get("trace_complete") is not True):
        raise ValueError(f"실행 확인 항목 실패: {task['task_id']}")
    value = result.get("primary", {}).get("value_us")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"주 지표 누락: {task['task_id']}")
    runtime = record.get("runtime", {})
    if runtime.get("source_sha") != plan_sources or not runtime.get("host") or not runtime.get("python_implementation"):
        raise ValueError(f"실행 계보(소스·호스트·인터프리터) 누락: {task['task_id']}")


def _rl_ok(output, record) -> bool:
    info = record.get("rl_series") or {}
    path = Path(output) / str(info.get("path", ""))
    return bool(info) and path.is_file() and file_sha(path) == info.get("sha256")


def parse_task_ids(value, plan, subset=None) -> list[str]:
    """실행할 task ID(계획 순서). `value`(쉼표 목록)와 `subset`(계획의 이름 붙은 묶음)은 함께 쓰지 않는다."""
    known = [t["task_id"] for t in plan["tasks"]]
    if value is not None and subset is not None:
        raise ValueError("--task-ids와 --subset은 함께 쓰지 않는다")
    if subset is not None:
        if subset not in plan["subsets"]:
            raise ValueError(f"계획에 없는 묶음 {subset!r} (있는 것: {sorted(plan['subsets'])})")
        ids = list(plan["subsets"][subset])
    elif value is None:
        return list(plan["subsets"]["default"])
    else:
        ids = [x.strip() for x in value.split(",") if x.strip()]
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(known):
        raise ValueError("task ID 중복 또는 알 수 없는 ID")
    order = {tid: i for i, tid in enumerate(known)}
    return sorted(ids, key=order.__getitem__)


def run_tasks(plan_path, output, *, workers=10, stop_file=None, task_ids=None, subset=None,
              retry_failed=False, max_failures=5, measure_fn=None) -> dict:
    """계획의 작업을 돌린다. 끝난 작업(검증 통과)은 건너뛰고, 실패는 기록만 하고 자동으로 다시 돌리지 않는다.

    배정 순서는 계획 순서다 — 관문 묶음 83(`gate`)이 맨 앞이라 전체 실행에서도 먼저 끝난다.
    workers = 0은 같은 프로세스에서 차례로 돈다(시험·진단용, renice 안 함). `measure_fn`은 시험 전용
    (기본 None = `measure`) — 작업자 프로세스로 넘길 때는 모듈 수준 함수여야 한다(spawn 피클).
    """
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

    if workers < 0:
        raise ValueError("workers는 0 이상")
    plan = load_plan(plan_path)
    verify_sources(plan)
    psha = plan_sha(plan)
    sources = plan["source_sha"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ids = parse_task_ids(task_ids, plan, subset)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    immutable_json(output / "manifest.json", dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha,
                                                  git_commit=plan["git_commit"], source_sha=sources))
    lock = output / "run.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise ValueError(f"실행 잠금 존재(PID 확인 뒤 제거): {lock}") from exc
    os.write(fd, f"{os.getpid()} {socket.gethostname()} {utc_now()}\n".encode())
    os.close(fd)
    status = dict(format=FORMAT, plan_sha=psha, pid=os.getpid(), host=socket.gethostname(),
                  workers=workers, started_utc=utc_now(), assigned=len(ids), **interpreter())
    try:
        pending, done, failed_before = [], 0, []
        for tid in ids:
            path = output / "tasks" / f"{tid}.json"
            fail = output / "failures" / f"{tid}.json"
            if path.exists():
                record = read_json(path)
                validate_completion(record, tasks[tid], psha, sources)
                if not _rl_ok(output, record):
                    raise ValueError(f"RL 부가 파일 누락·불일치: {tid}")
                done += 1
            elif fail.exists() and not retry_failed:
                failed_before.append(tid)
            else:
                if fail.exists():
                    archive = output / "failures" / "retried" / f"{tid}.{time.time_ns()}.json"
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(fail, archive)
                pending.append(tasks[tid])
        failed, stopped, active_ids = [], False, []
        t0 = time.monotonic()

        def write_status(final=False):
            elapsed = time.monotonic() - t0
            new = done - status.get("done_at_start", done)
            remaining = len(pending) - new - len(failed)
            atomic_json(output / "status.json", dict(
                status, updated_utc=utc_now(), done=done, failed_this_run=failed,
                failed_earlier_not_retried=failed_before, active=sorted(active_ids),
                remaining_not_started=max(remaining - len(active_ids), 0), stopped=stopped, final=final,
                elapsed_s=elapsed, eta_s=(elapsed / new * remaining if new else None)))

        def accept(task, payload):
            nonlocal done
            result, runtime, rl_info = payload
            verify_sources(plan)
            record = dict(format=FORMAT, status="complete", task=task, plan_sha=psha, result=result,
                          result_sha=sha(canonical(result)), runtime=runtime, rl_series=rl_info)
            validate_completion(record, task, psha, sources)
            immutable_json(output / "tasks" / f"{task['task_id']}.json", record)
            done += 1
            print(json.dumps(dict(done=done, assigned=len(ids), task_id=task["task_id"], item=task["item"],
                                  condition=task["condition"], seed=task["seed"],
                                  wall_s=round(runtime["wall_s"], 1)), ensure_ascii=False), flush=True)

        def reject(task, exc):
            failed.append(task["task_id"])
            atomic_json(output / "failures" / f"{task['task_id']}.json", dict(
                format=FORMAT, status="failed", task=task, plan_sha=psha, error=repr(exc),
                traceback="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
                host=socket.gethostname(), finished_utc=utc_now(), **interpreter()))
            print(json.dumps(dict(failed=task["task_id"], error=repr(exc)), ensure_ascii=False), flush=True)

        status["done_at_start"] = done
        write_status()
        if workers == 0:
            for task in pending:
                if stop_file and Path(stop_file).exists():
                    stopped = True
                    break
                if len(failed) >= max_failures:
                    break
                verify_sources(plan)
                try:
                    accept(task, execute_task(task, psha, sources, output, renice=False, measure_fn=measure_fn))
                except Exception as exc:  # 실패는 기록하고 다음으로
                    reject(task, exc)
                write_status()
        else:
            iterator = iter(pending)
            with ProcessPoolExecutor(max_workers=workers) as pool:
                active, exhausted = {}, False
                while active or not exhausted:
                    while len(active) < workers and not exhausted:
                        if stop_file and Path(stop_file).exists():
                            stopped = exhausted = True
                            break
                        if len(failed) >= max_failures:
                            exhausted = True
                            break
                        verify_sources(plan)
                        task = next(iterator, None)
                        if task is None:
                            exhausted = True
                            break
                        active[pool.submit(_worker, (task, psha, sources, str(output), measure_fn))] = task
                        active_ids.append(task["task_id"])
                    write_status()
                    if not active:
                        break
                    finished, _ = wait(active, return_when=FIRST_COMPLETED)
                    for future in finished:
                        task = active.pop(future)
                        active_ids.remove(task["task_id"])
                        try:
                            accept(task, future.result())
                        except Exception as exc:
                            reject(task, exc)
                            if type(exc).__name__ == "BrokenProcessPool":
                                for other in list(active.values()):
                                    reject(other, exc)
                                active.clear()
                                active_ids.clear()
                                exhausted = True
                    write_status()
        write_status(final=True)
        return dict(done=done, assigned=len(ids), failed_this_run=failed, failed_earlier=failed_before,
                    stopped=stopped)
    finally:
        lock.unlink(missing_ok=True)


# ======================================================================
# 기록 읽기 (compat·summarize 공통) — 시뮬레이터 import 없음
# ======================================================================
def require_cpython(command: str) -> None:
    """보고하는 통계는 CPython이 계산한다(PyPy와 실수 합의 마지막 ulp가 다를 수 있다)."""
    if platform.python_implementation() != "CPython":
        raise SystemExit(f"{command}는 CPython에서만 실행한다 (지금: {platform.python_implementation()})")


def load_records(plan, output, ids=None, *, require_all=True) -> dict:
    psha, sources = plan_sha(plan), plan["source_sha"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    wanted = list(tasks) if ids is None else list(ids)
    records = {}
    for tid in wanted:
        path = Path(output) / "tasks" / f"{tid}.json"
        if not path.exists():
            if require_all:
                raise ValueError(f"완료 기록 없음: {tid}")
            continue
        record = read_json(path)
        validate_completion(record, tasks[tid], psha, sources)
        records[tid] = record
    return records


def load_ef_summary(path) -> tuple[dict, dict]:
    """실험 E·F 요약(summary.json)의 압축 기록. 키 = (조성, 도착, 후보, seed), BE TXOP 무작위·비호환 실행만."""
    data = Path(path).read_bytes()
    summary = json.loads(data)
    out = {}
    for record in summary["records"]:
        task = record["task"]
        if task.get("legacy") or task.get("be_mode") != "random":
            continue
        if record.get("result_sha") != sha(canonical(record["result"])):
            raise ValueError(f"E·F 압축 기록 SHA 불일치: {task.get('task_id')}")
        key = (task["composition"], task["arrival"], task["candidate"], task["seed"])
        if key in out:
            raise ValueError(f"E·F 기록 중복: {key}")
        out[key] = record
    meta = dict(path=str(Path(path).resolve()), sha256=sha(data), plan_sha=summary.get("plan_sha"),
                production_complete=summary.get("production_complete"))
    return out, meta


def ef_be_txops(result) -> int:
    """예전 16000 B 압축 기록의 측정 구간 BE TXOP = BE RTS 시도(STA·AP). 새 실행마다 하네스 값과 같음을 확인했다."""
    sources = result["event_summary"]["sources"]
    return sum(sources[f"BE_{role}_pedca{p}"]["rts_attempts"] for role in ("sta", "ap") for p in (0, 1))


def s3_record_path(directory, composition, item, seed) -> Path:
    return Path(directory) / f"{composition}__{S3_POLICY_NAMES[item]}__{seed}.json"


def load_s3_record(directory, composition, item, seed) -> tuple[dict, dict]:
    path = s3_record_path(directory, composition, item, seed)
    data = path.read_bytes()
    row = json.loads(data)
    if (row.get("scenario"), row.get("policy"), row.get("seed"), row.get("vo_msdu_bytes"),
            row.get("episode_us"), row.get("window_us")) != (composition, S3_POLICY_NAMES[item], seed, 160,
                                                             EPISODE_US, 1_000_000):
        raise ValueError(f"S3 기록 축 불일치: {path}")
    return row, dict(path=str(path.resolve()), sha256=sha(data))


def s3_phase_label(composition) -> str:
    vo, be = COMPOSITIONS[composition]
    return f"p1-vo{vo}-be{be}"


# ======================================================================
# compat — 새 ds0 기록과 재사용 호환 2회를 예전 기록과 맞댄다
# ======================================================================
def _leaves(value, prefix=""):
    if isinstance(value, dict):
        for key in sorted(value):
            yield from _leaves(value[key], f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix, value


def compare_fields(name, new, old) -> list[dict]:
    """두 값을 잎마다 비교한다. 정수·문자열·대부분의 실수는 정확히, 합에서 나온 실수
    (`SUM_DERIVED_FLOAT_KEYS`)만 상대 오차 1e-12. 잎 하나마다 비교 방식을 표시한다."""
    new_leaves, old_leaves = dict(_leaves(new, name)), dict(_leaves(old, name))
    rows = []
    for path in sorted(set(new_leaves) | set(old_leaves)):
        a, b = new_leaves.get(path, "<없음>"), old_leaves.get(path, "<없음>")
        key = path.rsplit(".", 1)[-1]
        floats = all(isinstance(x, float) for x in (a, b))
        if key in SUM_DERIVED_FLOAT_KEYS and floats:
            mode = "sum_derived_rel_1e-12"
            equal = math.isclose(a, b, rel_tol=SUM_DERIVED_REL_TOL, abs_tol=0.0)
        else:
            mode = "exact"
            equal = type(a) is type(b) and a == b
        rows.append(dict(field=path, mode=mode, equal=equal, new=a, old=b))
    return rows


def compat_one(task, record, ef_records, s3_dir) -> dict:
    """새 기록 하나 대 예전 기록 하나. 반환: 비교 결과(불일치 잎과 방식별 비교 수)."""
    result = record["result"]
    rows = []
    if task["size"] == 16000:
        key = (task["composition"], task["arrival"], task["item"], task["seed"])
        if key not in ef_records:
            raise ValueError(f"예전 E·F 기록 없음: {key}")
        old_record = ef_records[key]
        old = old_record["result"]
        source = dict(kind="ef_summary", task_id=old_record["task"]["task_id"], result_sha=old_record["result_sha"])
        rows += compare_fields("fingerprint", result["fingerprint"], old["fingerprint"])
        rows += compare_fields("primary.worst_sta_fragment_p95_us", result["primary"]["value_us"],
                               old["measurement"]["worst_sta_fragment_p95_us"])
        rows += compare_fields("input_sha256", result["input_sha256"], old["input_sha256"])
        rows += compare_fields("epoch_payload_sha256", result["epoch_payload_sha256"], old["epoch_payload_sha256"])
        new_measure = {k: v for k, v in result["measurement"].items() if not isinstance(v, list)}
        rows += compare_fields("measurement", new_measure, old["measurement"])
        rows += compare_fields("event_summary", result["event_summary"], old["event_summary"])
        rows += compare_fields("final_pedca_params", result["final_pedca_params"], old["final_pedca_params"])
        rows += compare_fields("kpi", result["kpi"], _strip_timing(old["kpi"]))
        rows += compare_fields("be_txops_total(new phase KPI vs old BE RTS)", result["be"]["txops_total"],
                               ef_be_txops(old))
    else:
        old, meta = load_s3_record(s3_dir, task["composition"], task["item"], task["seed"])
        source = dict(kind="s3_selection", **meta)
        label = s3_phase_label(task["composition"])
        rows += compare_fields("fingerprint", result["fingerprint"], old["fingerprint"])
        rows += compare_fields("primary.worst_vo_p95_us", result["primary"]["value_us"],
                               old["phase_kpi"][label]["worst_vo_p95_us"])
        rows += compare_fields("phase_kpi", result["phase_kpi"], _strip_timing(old["phase_kpi"][label]))
        rows += compare_fields("kpi", result["kpi"], _strip_timing(old["kpi"]))
        old_applied = [dict(window=d["window"], action=d["action"]) for d in old["decisions"] if d["applied"]]
        rows += compare_fields("applied_actions", {"list": result["applied_actions"]}, {"list": old_applied})
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], condition=task["condition"], item=task["item"], seed=task["seed"],
                new_result_sha=record["result_sha"], old_source=source, compared_fields_by_mode=modes,
                equal=not mismatches, mismatches=mismatches,
                new_interpreter=record["runtime"].get("python_implementation"))


def reuse_sources(ef_meta, ef_records, s3_dir) -> dict:
    """summarize가 재사용할 예전 기록(16000 B M3, 160 B M3·M7)의 출처 SHA — compat가 고정하고 summarize가 맞댄다."""
    ef = {}
    for cond in conditions():
        if cond["size"] != 16000:
            continue
        for seed in SEEDS:
            record = ef_records[(cond["composition"], cond["arrival"], M3, seed)]
            ef[f"{condition_key(cond)}|{M3}|{seed}"] = record["result_sha"]
    s3 = {}
    for cond in conditions():
        if cond["size"] != 160:
            continue
        for item in (M3, M7):
            for seed in SEEDS:
                _, meta = load_s3_record(s3_dir, cond["composition"], item, seed)
                s3[f"{condition_key(cond)}|{item}|{seed}"] = meta["sha256"]
    return dict(ef_summary=ef_meta, ef_records_result_sha=ef, s3_selection_dir=str(Path(s3_dir).resolve()),
                s3_files_sha256=s3)


def run_compat(plan_path, output, ef_summary, s3_dir, report=None) -> tuple[int, dict]:
    """반환 (종료 코드, 보고). 0 = PASS, 1 = 불일치, 3 = 아직 기록이 다 없음(불일치는 없음)."""
    require_cpython("compat")
    plan = load_plan(plan_path)
    targets = compat_targets(plan["tasks"])
    records = load_records(plan, output, [t["task_id"] for t in targets], require_all=False)
    ef_records, ef_meta = load_ef_summary(ef_summary)
    comparisons, errors = [], []
    for task in targets:
        if task["task_id"] not in records:
            continue
        try:
            comparisons.append(compat_one(task, records[task["task_id"]], ef_records, s3_dir))
        except Exception as exc:
            errors.append(dict(task_id=task["task_id"], error=repr(exc)))
    missing = [t["task_id"] for t in targets if t["task_id"] not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    try:
        sources = reuse_sources(ef_meta, ef_records, s3_dir)
    except Exception as exc:
        sources = None
        errors.append(dict(task_id=None, error=f"재사용 기록 읽기 실패: {exc!r}"))
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=utc_now(), targets=len(targets), compared=len(comparisons), missing=missing,
                 mismatched=mismatched, errors=errors, reuse_sources=sources,
                 rule=("exact: fingerprint, primary p95 (interpolated percentile), input/epoch SHA, ints, "
                       "other floats; sum_derived_rel_1e-12: " + ", ".join(sorted(SUM_DERIVED_FLOAT_KEYS))),
                 comparisons=comparisons, **{"interpreter": interpreter()})
    atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# crosscheck — 같은 계획의 두 결과 폴더(예: PyPy 본실행 대 CPython 재실행)를 맞댄다
# ======================================================================
def crosscheck(plan_path, dir_a, dir_b, report=None, subset=None) -> tuple[int, dict]:
    """두 폴더에 다 있는 task를 비교한다. 결과 전체(지문·주 p95·입력 SHA·DS-CTS 셈·모든 정수 계수기)와
    RL 부가 파일(조각 배열·100 ms 칸)은 정확히, 합에서 나온 실수만 상대 오차 1e-12(표시). 0 = PASS, 1 = FAIL."""
    plan = load_plan(plan_path)
    ids = parse_task_ids(None, plan, subset)
    a = load_records(plan, dir_a, ids, require_all=False)
    b = load_records(plan, dir_b, ids, require_all=False)
    shared = [tid for tid in ids if tid in a and tid in b]
    comparisons = []
    for tid in shared:
        rows = compare_fields("result", a[tid]["result"], b[tid]["result"])
        rl_a, rl_b = (read_gzip_json(Path(d) / r[tid]["rl_series"]["path"]) for d, r in ((dir_a, a), (dir_b, b)))
        rows += compare_fields("rl_series", rl_a, rl_b)
        modes = {}
        for row in rows:
            modes[row["mode"]] = modes.get(row["mode"], 0) + 1
        mismatches = [row for row in rows if not row["equal"]]
        comparisons.append(dict(
            task_id=tid, item=a[tid]["task"]["item"], condition=a[tid]["task"]["condition"],
            seed=a[tid]["task"]["seed"], equal=not mismatches, mismatches=mismatches,
            compared_fields_by_mode=modes, result_sha_identical=a[tid]["result_sha"] == b[tid]["result_sha"],
            sum_derived_differences=[row["field"] for row in rows
                                     if row["mode"] != "exact" and row["new"] != row["old"]],
            interpreter_a={k: a[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            interpreter_b={k: b[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            wall_s_a=a[tid]["runtime"]["wall_s"], wall_s_b=b[tid]["runtime"]["wall_s"]))
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "PASS" if shared and not mismatched else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=utc_now(), dir_a=str(Path(dir_a).resolve()), dir_b=str(Path(dir_b).resolve()),
                 subset=subset, shared=shared, only_a=sorted(set(a) - set(b)), only_b=sorted(set(b) - set(a)),
                 mismatched=mismatched,
                 rule=("exact for everything (fingerprint, primary p95, input/epoch SHA, DS-CTS counts, integer "
                       "counters, rl_series arrays) except sum_derived_rel_1e-12: "
                       + ", ".join(sorted(SUM_DERIVED_FLOAT_KEYS))),
                 comparisons=comparisons, interpreter=interpreter())
    if report is not None:
        atomic_json(report, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# summarize — 결과 전에 고정한 규칙(결정 39 ⑤, 결정 41 ①–③)
# ======================================================================
def seed_estimate(values) -> dict:
    values = list(values)
    if len(values) != len(SEEDS) or any(v is None for v in values):
        raise ValueError(f"seed 3개 값이 필요: {values}")
    m = mean(values)
    half = T95_DF2 * stdev(values) / math.sqrt(len(values))
    return dict(n=len(values), mean=m, ci95=[m - half, m + half], values=values)


def paired_ci(a, b) -> dict:
    """같은 seed 짝 차이 a − b의 평균·CI95."""
    return seed_estimate([x - y for x, y in zip(a, b)])


def ci_includes_zero(estimate) -> bool:
    low, high = estimate["ci95"]
    return low <= 0 <= high


def evaluate_rule(table, has_be, baseline, eligible, nonagile, *, standard=is_standard_item,
                  threshold=GAIN_THRESHOLD_PCT, be_ratio=BE_KEEP_RATIO, slots=FREE_SLOTS) -> dict:
    """판정 규칙 본체(순수 함수 — 합성 자료로 시험한다).

    table[c][item] = dict(primary=[seed 값 3], be_bytes=[seed 값 3] 또는 None); has_be[c] = BE가 있는 조건인가.
    BE 보호는 성공 바이트(`be_bytes`)로 본다. 기준 최선 항목의 바이트가 없으면(재사용 160 B S3 기록) 그 조건에서
    이득이 문턱을 넘은 후보가 있을 때만 판정이 막히고 ValueError로 무엇을 돌릴지 알린다(규칙을 바꾸지 않는다).
    baseline·eligible·nonagile = 항목 표기 목록(nonagile은 알려진 최선의 모집단).
    """
    conds = list(table)
    means = {c: {i: mean(table[c][i]["primary"]) for i in table[c]} for c in conds}

    def bytes_mean(c, item):
        values = table[c][item].get("be_bytes")
        return None if values is None else mean(values)

    base = {}
    for c in conds:
        best = min(baseline, key=lambda i: (means[c][i], baseline.index(i)))
        base[c] = dict(item=best, mean=means[c][best],
                       be_bytes_mean=bytes_mean(c, best) if has_be[c] else None)
    verdicts = {}
    for item in eligible:
        per = {}
        for c in conds:
            gain = (base[c]["mean"] - means[c][item]) / base[c]["mean"] * 100
            ratio = None
            if has_be[c] and base[c]["be_bytes_mean"] is not None:
                ratio = bytes_mean(c, item) / base[c]["be_bytes_mean"]
            if not has_be[c]:
                be_ok = True
            elif ratio is not None:
                be_ok = ratio >= be_ratio
            elif gain >= threshold:
                raise ValueError(
                    f"{c}: 후보 {item}의 이득 {gain:.2f} %가 문턱을 넘었는데 기준 최선 {base[c]['item']}의 BE 성공 "
                    "바이트가 없다(재사용 160 B S3 기록) — `run --subset be-bytes-160`을 돌린 뒤 다시 summarize")
            else:
                be_ok = None  # 이득 문턱 미달이라 판정에 필요 없다
            per[c] = dict(gain_pct=gain, be_bytes_ratio=ratio, be_ok=be_ok,
                          passes=gain >= threshold and be_ok is True,
                          delta_vs_baseline_best=paired_ci(table[c][item]["primary"],
                                                           table[c][base[c]["item"]]["primary"]))
        verdicts[item] = dict(conditions=per, passes=any(v["passes"] for v in per.values()),
                              passing_conditions=[c for c in conds if per[c]["passes"]],
                              standard=standard(item))
    known_best = {c: min(means[c][i] for i in nonagile) for c in conds}

    def regret(menu):
        return {c: (min(means[c][i] for i in menu) - known_best[c]) / known_best[c] for c in conds}

    menu = list(baseline)
    pool = [i for i in eligible if verdicts[i]["passes"]]
    trace, added = [], []
    stop = None
    while len(added) < len(slots):
        current = regret(menu)
        total = sum(current.values())
        ranked = []
        for item in pool:
            after = regret(menu + [item])
            ranked.append(dict(item=item, reduction=total - sum(after.values()), standard=standard(item),
                               driving=[c for c in conds if means[c][item] < min(means[c][i] for i in menu)]))
        ranked = [r for r in ranked if r["reduction"] > 0]
        if not ranked:
            stop = "no passing item reduces the regret sum" if pool else "no passing item left"
            break
        ranked.sort(key=lambda r: (-r["reduction"], not r["standard"], r["item"]))
        top, chosen, tie = ranked[0], ranked[0], None
        if len(ranked) > 1:
            second = ranked[1]
            drive = [c for c in conds if c in set(top["driving"]) | set(second["driving"])]
            cis = {c: paired_ci(table[c][top["item"]]["primary"], table[c][second["item"]]["primary"])
                   for c in drive}
            tied = bool(drive) and all(ci_includes_zero(v) for v in cis.values())
            swap = tied and not top["standard"] and second["standard"]
            tie = dict(top=top["item"], second=second["item"], conditions=drive, paired_ci=cis, tied=tied,
                       standard_preferred=swap)
            if swap:
                chosen = second
        menu.append(chosen["item"])
        pool.remove(chosen["item"])
        added.append(chosen["item"])
        trace.append(dict(step=len(added), slot=slots[len(added) - 1], chosen=chosen["item"],
                          regret_sum_before=total, regret_sum_after=sum(regret(menu).values()),
                          regret_before=current, regret_after=regret(menu), ranked=ranked, tie=tie))
    if stop is None:
        stop = "all free slots filled"
    return dict(means=means, baseline=base, known_best=known_best, verdicts=verdicts,
                passing=[i for i in eligible if verdicts[i]["passes"]], greedy=trace, added=added,
                stop_reason=stop, final_menu=menu, final_regret=regret(menu),
                slot_assignment=dict(zip(slots, added)))


def _mean_or_none(values):
    values = [v for v in values if v is not None]
    return mean(values) if len(values) == len(SEEDS) else None


def _ratio(num, den):
    return None if not den else num / den


def mechanism_row(results) -> dict:
    """새 실행 seed 3개의 기전 지표(seed 평균). 비율은 seed 합으로 낸다."""
    ds = [r["mechanism"]["ds_cts"] for r in results]
    events = sum(d["events"] for d in ds)
    pedca_s = sum(r["mechanism"]["pedca_txop_successes"] for r in results)
    pedca_f = sum(r["mechanism"]["pedca_txop_failures"] for r in results)
    classes = {}
    for d in ds:
        for cls, n in d["collided_events_by_partner_class"].items():
            classes[cls] = classes.get(cls, 0) + n
    return dict(
        ds_cts_events_mean=mean(d["events"] for d in ds),
        ds_cts_received_events_mean=mean(d["received_events"] for d in ds),
        ds_cts_collided_ratio=_ratio(sum(d["collided_events"] for d in ds), events),
        ds_cts_flag_collided_ratio=_ratio(sum(d["events_flag_overlapped"] for d in ds), events),
        ds_cts_senders_per_event=_ratio(sum(d["ds_cts_frames"] for d in ds), events),
        ds_cts_transmissions_mean=mean(r["mechanism"]["ds_cts_transmissions"] for r in results),
        collided_events_by_partner_class_total=dict(sorted(classes.items())),
        pedca_txop_success_rate=_ratio(pedca_s, pedca_s + pedca_f),
        pedca_txop_successes_mean=mean(r["mechanism"]["pedca_txop_successes"] for r in results),
        vo_data_mpdu_mean_per_ppdu=_mean_or_none([r["mechanism"]["vo_data_mpdu_mean_per_ppdu"] for r in results]),
        be_model_success_bytes_mean=mean(r["be"]["model_success_bytes"] for r in results),
        be_data_attempt_airtime_us_mean=mean(r["be"]["data_attempt_airtime_us"] for r in results),
        group_completion_p95_us_mean=_mean_or_none([r["secondary"]["group_completion_p95_us"] for r in results]),
        harness_worst_vo_p95_us_mean=_mean_or_none([r["secondary"]["harness_worst_vo_p95_us"] for r in results]),
    )


def check_compat_report(compat, plan, records, ef_meta, ef_records, s3_dir) -> None:
    """summarize 전: compat PASS, 같은 계획·같은 새 기록·같은 예전 출처인가. 아니면 ValueError."""
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan):
        raise ValueError("compat가 PASS가 아니거나 다른 계획의 보고다 — 재사용 M3·M7을 쓰지 않는다")
    targets = compat_targets(plan["tasks"])
    seen = {c["task_id"]: c for c in compat["comparisons"]}
    if set(seen) != {t["task_id"] for t in targets} or not all(c["equal"] for c in seen.values()):
        raise ValueError("compat가 대상 83개를 모두 같다고 확인하지 않았다")
    for tid, c in seen.items():
        if records[tid]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 새 기록이 바뀜: {tid}")
    expected = reuse_sources(ef_meta, ef_records, s3_dir)
    if compat.get("reuse_sources") != expected:
        raise ValueError("재사용 예전 기록의 출처·SHA가 compat 때와 다르다")


def ef_be_success_bytes(result) -> int:
    """예전 16000 B 압축 기록의 BE 성공 모델 바이트(STA·AP) — 새 실행과 같은 `summarize_events` 정의."""
    return sum(result["event_summary"]["be"][role]["model_success_bytes"] for role in ("sta", "ap"))


def build_table(plan, records, ef_records, s3_dir, supplement=None) -> tuple[dict, dict, dict]:
    """조건 × 항목 표. 반환 (table, provenance, mechanism).

    table[c][item] = dict(primary, be_bytes(보호 판정용 성공 바이트, 없으면 None), be_txops(시도 수, 보고용)).
    재사용 160 B M3·M7의 바이트는 보충 묶음 기록이 seed 3개 다 있을 때만 채운다 — 그 기록의 지문·주 지표가
    재사용 기록과 정확히 같아야 한다(아니면 ValueError).
    """
    by_key = {}
    for record in records.values():
        t = record["task"]
        if t["kind"] == "production":
            by_key[(t["condition"], t["item"], t["seed"])] = record["result"]
    extra = {}
    for record in (supplement or {}).values():
        t = record["task"]
        extra[(t["condition"], t["item"], t["seed"])] = record["result"]
    table, provenance, mechanism = {}, {}, {}
    for cond in conditions():
        c = condition_key(cond)
        table[c], provenance[c], mechanism[c] = {}, {}, {}
        items = [M3, M4, M6, M7, BUNDLE] + eligible_items() + list(AGILE_ITEMS)
        for item in items:
            reused = item == M3 or (item == M7 and cond["size"] == 160)
            primary, be_bytes, be_txops, src = [], [], [], []
            new_results = []
            for seed in SEEDS:
                if not reused:
                    r = by_key[(c, item, seed)]
                    primary.append(r["primary"]["value_us"])
                    be_bytes.append(r["be"]["model_success_bytes"])
                    be_txops.append(r["be"]["txops_total"])
                    src.append(dict(kind="new", fingerprint=r["fingerprint"]))
                    new_results.append(r)
                elif cond["size"] == 16000:
                    old = ef_records[(cond["composition"], cond["arrival"], item, seed)]
                    primary.append(old["result"]["measurement"]["worst_sta_fragment_p95_us"])
                    be_bytes.append(ef_be_success_bytes(old["result"]))
                    be_txops.append(ef_be_txops(old["result"]))
                    src.append(dict(kind="reused_ef", task_id=old["task"]["task_id"],
                                    fingerprint=old["result"]["fingerprint"]))
                else:
                    old, meta = load_s3_record(s3_dir, cond["composition"], item, seed)
                    kpi = old["phase_kpi"][s3_phase_label(cond["composition"])]
                    primary.append(kpi["worst_vo_p95_us"])
                    be_txops.append(kpi["be_txops"])
                    fresh = extra.get((c, item, seed))
                    if fresh is not None and (fresh["fingerprint"] != old["fingerprint"]
                                              or fresh["primary"]["value_us"] != kpi["worst_vo_p95_us"]):
                        raise ValueError(f"보충 기록이 재사용 S3 기록과 다르다: {c} {item} seed {seed}")
                    be_bytes.append(None if fresh is None else fresh["be"]["model_success_bytes"])
                    src.append(dict(kind="reused_s3", sha256=meta["sha256"], fingerprint=old["fingerprint"],
                                    be_bytes_from_supplement=fresh is not None))
            table[c][item] = dict(primary=primary, be_bytes=None if None in be_bytes else be_bytes,
                                  be_txops=be_txops)
            provenance[c][item] = src
            mechanism[c][item] = mechanism_row(new_results) if new_results else None
    return table, provenance, mechanism


def menu_name(item) -> str | None:
    for name, label in BASELINE_ITEMS.items():
        if label == item:
            return name
    return None


def summarize(plan_path, output, ef_summary, s3_dir, compat_path=None, summary_dir=None) -> dict:
    require_cpython("summarize")
    plan = load_plan(plan_path)
    records = load_records(plan, output, plan["subsets"]["default"])
    ef_records, ef_meta = load_ef_summary(ef_summary)
    compat = read_json(compat_path or Path(output) / "compat.json")
    check_compat_report(compat, plan, records, ef_meta, ef_records, s3_dir)
    supplement = load_records(plan, output, plan["subsets"]["be-bytes-160"], require_all=False)
    table, provenance, mechanism = build_table(plan, records, ef_records, s3_dir, supplement)
    has_be = {condition_key(c): COMPOSITIONS[c["composition"]][1] > 0 for c in conditions()}
    baseline = [M3, M4, M6, M7, BUNDLE]
    eligible = list(plan["design"]["eligible_items"])  # 표준 값 전용 계획이면 거른 후보(결정 129)
    excluded = {e["item"] for e in plan["design"].get("candidate_filter", {}).get("excluded", [])}
    rule = evaluate_rule(table, has_be, baseline, eligible, baseline + eligible)
    conds = list(table)
    rows = []
    for c in conds:
        base = rule["baseline"][c]
        base_txops = mean(table[c][base["item"]]["be_txops"])
        for item in table[c]:
            est = seed_estimate(table[c][item]["primary"])
            bytes_values = table[c][item]["be_bytes"]
            bytes_est = None if bytes_values is None else seed_estimate(bytes_values)
            txops_est = seed_estimate(table[c][item]["be_txops"])
            delta = paired_ci(table[c][item]["primary"], table[c][base["item"]]["primary"])
            verdict = rule["verdicts"].get(item, {}).get("conditions", {}).get(c)
            rows.append(dict(
                condition=c, item=item, menu_name=menu_name(item),
                role=("baseline" if item in baseline else "eligible" if item in eligible
                      else "excluded_nonstandard" if item in excluded else "agile_comparison"),
                standard=is_standard_item(item), source=provenance[c][item][0]["kind"],
                primary=est, gain_pct=(base["mean"] - est["mean"]) / base["mean"] * 100,
                delta_vs_baseline_best=delta,
                be_success_bytes=bytes_est,
                be_bytes_ratio_vs_baseline_best=(bytes_est["mean"] / base["be_bytes_mean"]
                                                 if has_be[c] and bytes_est and base["be_bytes_mean"] else None),
                be_txop_attempts=txops_est,
                be_txop_attempts_ratio_vs_baseline_best=(txops_est["mean"] / base_txops
                                                         if has_be[c] and base_txops else None),
                be_guard_ok=(verdict["be_ok"] if verdict else None),
                passes_condition=(verdict["passes"] if verdict else None),
                mechanism=mechanism[c][item]))
    menu_v2 = {"M1": None, "M2": None, "M3": M3, "M4": M4, "M5": None, "M6": M6, "M7": M7, "M8": BUNDLE}
    menu_v2.update(rule["slot_assignment"])
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), draft=True,
                 note="저자 검토 전 초안. 결정 39 ⑤·41 ①–③의 사전 등록 규칙 그대로 계산.",
                 compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]),
                 interpreter=interpreter(), design=plan["design"], has_be=has_be,
                 records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
                 supplement_records=[dict(task_id=tid, result_sha=r["result_sha"])
                                     for tid, r in sorted(supplement.items())],
                 table=table, provenance=provenance, rows=rows,
                 baseline=rule["baseline"], known_best=rule["known_best"],
                 verdicts=rule["verdicts"], passing=rule["passing"], greedy=rule["greedy"],
                 added=rule["added"], stop_reason=rule["stop_reason"], final_regret=rule["final_regret"],
                 menu_v2=menu_v2)
    out = Path(summary_dir or Path(output) / "summary")
    out.mkdir(parents=True, exist_ok=True)
    atomic_json(out / "summary.json", value)
    write_csv(out / "items.csv", rows)
    (out / "summary.md").write_text(markdown(value), encoding="utf-8")
    return value


def write_csv(path, rows) -> None:
    columns = ["condition", "item", "menu_name", "role", "standard", "source", "mean_us", "ci95_low_us",
               "ci95_high_us", "seed1_us", "seed2_us", "seed3_us", "gain_pct", "delta_mean_us",
               "delta_ci95_low_us", "delta_ci95_high_us", "be_success_bytes_mean",
               "be_bytes_ratio_vs_baseline_best", "be_guard_ok", "be_txop_attempts_mean",
               "be_txop_attempts_ratio_vs_baseline_best", "passes_condition", "ds_cts_events_mean", "ds_cts_received_events_mean", "ds_cts_collided_ratio",
               "ds_cts_flag_collided_ratio", "ds_cts_senders_per_event", "pedca_txop_success_rate",
               "vo_data_mpdu_mean_per_ppdu", "group_completion_p95_us_mean"]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for r in rows:
            m = r["mechanism"] or {}
            writer.writerow(dict(
                condition=r["condition"], item=r["item"], menu_name=r["menu_name"] or "", role=r["role"],
                standard=r["standard"], source=r["source"], mean_us=r["primary"]["mean"],
                ci95_low_us=r["primary"]["ci95"][0], ci95_high_us=r["primary"]["ci95"][1],
                seed1_us=r["primary"]["values"][0], seed2_us=r["primary"]["values"][1],
                seed3_us=r["primary"]["values"][2], gain_pct=r["gain_pct"],
                delta_mean_us=r["delta_vs_baseline_best"]["mean"],
                delta_ci95_low_us=r["delta_vs_baseline_best"]["ci95"][0],
                delta_ci95_high_us=r["delta_vs_baseline_best"]["ci95"][1],
                be_success_bytes_mean=(r["be_success_bytes"] or {}).get("mean"),
                be_bytes_ratio_vs_baseline_best=r["be_bytes_ratio_vs_baseline_best"],
                be_guard_ok="" if r["be_guard_ok"] is None else r["be_guard_ok"],
                be_txop_attempts_mean=r["be_txop_attempts"]["mean"],
                be_txop_attempts_ratio_vs_baseline_best=r["be_txop_attempts_ratio_vs_baseline_best"],
                passes_condition="" if r["passes_condition"] is None else r["passes_condition"],
                **{k: m.get(k) for k in ("ds_cts_events_mean", "ds_cts_received_events_mean",
                                         "ds_cts_collided_ratio", "ds_cts_flag_collided_ratio",
                                         "ds_cts_senders_per_event", "pedca_txop_success_rate",
                                         "vo_data_mpdu_mean_per_ppdu", "group_completion_p95_us_mean")}))


def _ms(us):
    return "—" if us is None else f"{us / 1000:.3f}"


def _pct(x):
    return "—" if x is None else f"{x:+.1f}"


def _num(x, digits=3):
    return "—" if x is None else f"{x:.{digits}f}"


def candidate_filter_lines(design_value) -> list[str]:
    """표준 값 전용 계획이면 요약 md 머리에 뺀 후보와 이유를 적는다(옛 계획이면 빈 목록 — 옛 요약 바이트 그대로)."""
    f = design_value.get("candidate_filter")
    if not f:
        return []
    lines = [f"**후보 거름(결정 129, 표준 값 전용)**: 후보 {len(design_value['eligible_items'])}개만 편입 대상. "
             f"근거 {f['basis']}. 뺀 후보 {len(f['excluded'])}개(실행·보고는 함, 역할 excluded_nonstandard):", ""]
    lines += [f"- `{e['item']}` — {'; '.join(e['reasons'])}" for e in f["excluded"]]
    return lines + [""]


def markdown(value) -> str:
    """사람이 읽는 표 초안(조건별 전 항목·편입 판정·차례로 메꾸기·기전)."""
    lines = ["# CWds 정적 선별 — 요약 초안 (저자 검토 전)", "",
             f"계획 SHA `{value['plan_sha']}` · compat {value['compat']['status']} · 계산 "
             f"{value['interpreter']['python_implementation']} {value['interpreter']['python_version']}", "",
             *candidate_filter_lines(value["design"]),
             "주 지표 = 최악 VO STA 조각 p95(ms, seed 1–3 평균). 이득 % = (기준 − 항목) / 기준 × 100, 기준 = 그 조건의 "
             "M3·M4·M6·M7·재시도 묶음(M8) 중 최선. Δ = 항목 − 기준 최선 항목(같은 seed 짝, CI95 t df=2). "
             "BE 바이트 비 = BE 성공 모델 바이트(STA·AP) 평균 / 기준 최선 항목의 평균(편입 보호 판정, ≥ 0.9). "
             "BE 시도 비 = BE TXOP **시도** 수(RTS로 시작, CTS 실패 포함) 평균의 같은 비 — 보고용. "
             "AGILE은 비교용이며 후보가 아니다. "
             "표준 밖: CWds 3·dsr_min −1(`ds-1to0`)·AGILE LOW.", ""]
    rows_by_cond = {}
    for r in value["rows"]:
        rows_by_cond.setdefault(r["condition"], []).append(r)
    for c, rows in rows_by_cond.items():
        base = value["baseline"][c]
        lines += [f"## {c}", "", f"기준 최선 = `{base['item']}` {_ms(base['mean'])} ms · 알려진 최선 "
                  f"{_ms(value['known_best'][c])} ms", "",
                  "| 항목 | 메뉴 | 역할 | 표준 | 출처 | p95 ms | CI95 | 이득 % | Δ ms (CI95) | BE 바이트 비 | BE 시도 비 | 통과 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: r["primary"]["mean"]):
            p, d = r["primary"], r["delta_vs_baseline_best"]
            lines.append(
                f"| `{r['item']}` | {r['menu_name'] or ''} | {r['role']} | {'예' if r['standard'] else '아니오'} | "
                f"{r['source']} | {_ms(p['mean'])} | {_ms(p['ci95'][0])}–{_ms(p['ci95'][1])} | "
                f"{_pct(r['gain_pct'])} | {_ms(d['mean'])} ({_ms(d['ci95'][0])}, {_ms(d['ci95'][1])}) | "
                f"{_num(r['be_bytes_ratio_vs_baseline_best'])} | {_num(r['be_txop_attempts_ratio_vs_baseline_best'])} | "
                f"{'' if r['passes_condition'] is None else ('통과' if r['passes_condition'] else '—')} |")
        lines += ["", "기전(새 실행만, seed 평균·비율은 seed 합):", "",
                  "| 항목 | DS-CTS 이벤트 | 수신 | 겹침 비율 | 플래그 겹침 비율 | 이벤트당 송신자 | P-EDCA TXOP 성공률 | VO MPDU/PPDU |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: r["item"]):
            m = r["mechanism"]
            if not m:
                continue
            lines.append(f"| `{r['item']}` | {_num(m['ds_cts_events_mean'], 1)} | "
                         f"{_num(m['ds_cts_received_events_mean'], 1)} | {_num(m['ds_cts_collided_ratio'])} | "
                         f"{_num(m['ds_cts_flag_collided_ratio'])} | {_num(m['ds_cts_senders_per_event'])} | "
                         f"{_num(m['pedca_txop_success_rate'])} | {_num(m['vo_data_mpdu_mean_per_ppdu'], 2)} |")
        lines.append("")
    lines += ["## 편입 판정 (결정 39 ⑤)", "", "| 후보 | 표준 | 통과 조건 | 최대 이득 % (조건) | 판정 |", "|---|---|---|---|---|"]
    for item, v in value["verdicts"].items():
        best_c = max(v["conditions"], key=lambda c: v["conditions"][c]["gain_pct"])
        lines.append(f"| `{item}` | {'예' if v['standard'] else '아니오'} | {', '.join(v['passing_conditions']) or '—'} | "
                     f"{_pct(v['conditions'][best_c]['gain_pct'])} ({best_c}) | {'통과' if v['passes'] else '불통과'} |")
    lines += ["", "## 차례로 메꾸기 (결정 41 ②)", ""]
    if not value["greedy"]:
        lines.append(f"편입 없음 — {value['stop_reason']}.")
    for step in value["greedy"]:
        tie = step["tie"]
        tie_text = "" if not tie else (f" · 1·2위 `{tie['top']}`·`{tie['second']}` 가를 수 없음={tie['tied']}"
                                       f"{', 표준 값 우선 적용' if tie['standard_preferred'] else ''}")
        lines.append(f"{step['step']}. {step['slot']} ← `{step['chosen']}` — 손해율 합 {step['regret_sum_before']:.4f} → "
                     f"{step['regret_sum_after']:.4f}{tie_text}")
    lines += ["", f"멈춤: {value['stop_reason']}.", "", "메뉴 v2 초안: " + ", ".join(
        f"{k} = `{v}`" if v else f"{k} = (기존 유지 또는 미정)" for k, v in value["menu_v2"].items()), ""]
    return "\n".join(lines)


# ======================================================================
# audit — 실행 JSON만으로 다시 계산(표준 라이브러리, 시뮬레이터 import 없음, summarize와 다른 코드)
# ======================================================================
def _audit_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def audit(plan_path, output, ef_summary, s3_dir, summary_path=None, report=None) -> tuple[int, dict]:
    require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    plan = json.loads(Path(plan_path).read_bytes())
    tasks = plan["tasks"]
    psha = hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode() + b"\n").hexdigest()
    kinds = [t["kind"] for t in tasks]
    if (kinds.count("production"), kinds.count("compat"), kinds.count("supplement")) != (504, 2, 18):
        note("plan", "작업 수가 본실험 504 + 호환 2 + 보충 18이 아니다")
    # 1) 새 기록: SHA·계획·task 대조, 값 표 (값 = (주 지표, BE 성공 바이트))
    values = {}
    sha_by_task, supplement_sha = {}, {}
    fresh_160 = {}
    for t in tasks:
        path = Path(output) / "tasks" / f"{t['task_id']}.json"
        if not path.exists():
            if t["kind"] != "supplement":
                note("missing", t["task_id"])
            continue
        rec = json.loads(path.read_bytes())
        body = json.dumps(rec["result"], ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode() + b"\n"
        if hashlib.sha256(body).hexdigest() != rec["result_sha"] or rec["plan_sha"] != psha or rec["task"] != t:
            note("record", f"{t['task_id']}: SHA·계획·task 불일치")
        if rec["runtime"].get("source_sha") != plan["source_sha"]:
            note("record", f"{t['task_id']}: 실행 소스 SHA가 계획과 다름")
        res = rec["result"]
        if res["checks"]["rejections"] != 0 or res["kpi"]["rejections"] != 0:
            note("record", f"{t['task_id']}: 거부 있음")
        if res["be"]["txops_sta"] != res["be"]["rts_events_sta"] or res["be"]["txops_ap"] != res["be"]["rts_events_ap"]:
            note("record", f"{t['task_id']}: BE TXOP ≠ BE RTS")
        if t["kind"] == "supplement":
            supplement_sha[t["task_id"]] = rec["result_sha"]
            fresh_160[(t["condition"], t["item"], t["seed"])] = res
            continue
        sha_by_task[t["task_id"]] = rec["result_sha"]
        if t["kind"] == "production":
            values[(t["condition"], t["item"], t["seed"])] = (res["primary"]["value_us"],
                                                              res["be"]["model_success_bytes"])
    # 2) 재사용 기록: E·F 요약은 후보·seed로, S3는 디렉터리를 훑어 파일 이름으로 찾는다
    ef = json.loads(Path(ef_summary).read_bytes())
    for rec in ef["records"]:
        task = rec["task"]
        if task.get("legacy") or task.get("be_mode") != "random" or task["candidate"] != M3:
            continue
        cond = f"16000B-{task['composition']}-{task['arrival']}"
        res = rec["result"]
        be_bytes = 0
        for role, row in res["event_summary"]["be"].items():
            be_bytes += row["model_success_bytes"]
        values[(cond, M3, task["seed"])] = (res["measurement"]["worst_sta_fragment_p95_us"], be_bytes)
    wanted = {"M3": M3, "M7": M7}
    for path in sorted(Path(s3_dir).glob("*__*__*.json")):
        comp, name, seed = path.stem.split("__")
        if comp not in COMPOSITIONS or name not in wanted:
            continue
        row = json.loads(path.read_bytes())
        vo, be = COMPOSITIONS[comp]
        kpi = row["phase_kpi"][f"p1-vo{vo}-be{be}"]
        key = (f"160B-{comp}-native", wanted[name], int(seed))
        fresh = fresh_160.get(key)
        if fresh is not None and (fresh["fingerprint"] != row["fingerprint"]
                                  or fresh["primary"]["value_us"] != kpi["worst_vo_p95_us"]):
            note("supplement", f"{key}: 보충 기록이 재사용 S3 기록과 다름")
        values[key] = (kpi["worst_vo_p95_us"], None if fresh is None else fresh["be"]["model_success_bytes"])
    # 3) 규칙 다시 계산
    summary = json.loads(Path(summary_path or Path(output) / "summary" / "summary.json").read_bytes())
    if summary.get("plan_sha") != psha:
        note("summary", "요약의 계획 SHA가 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary["records"]} != sha_by_task:
        note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("supplement_records", [])} != supplement_sha:
        note("summary", "요약이 가리키는 보충 기록이 지금 보충 기록과 다르다")
    cond_names = plan["design"]["conditions"]
    base_items = list(plan["design"]["baseline_items"].values())
    cand = plan["design"]["eligible_items"]
    agile = plan["design"]["agile_items"]
    # 표준 값 전용 계획(결정 129)에서 후보에서 뺀 항목 — 편입 판정에는 안 들어가지만 표 행은 같은 방법으로 맞댄다.
    excluded = [e["item"] for e in plan["design"].get("candidate_filter", {}).get("excluded", [])]

    def avg(c, item, k=0):
        xs = [values[(c, item, s)][k] for s in (1, 2, 3)]
        if any(x is None for x in xs):
            return None
        return sum(xs) / 3.0

    def tci(xs):
        m = sum(xs) / 3.0
        var = sum((x - m) ** 2 for x in xs) / 2.0
        h = 4.302652729911275 * math.sqrt(var) / math.sqrt(3.0)
        return m - h, m + h

    summary_rows = {(r["condition"], r["item"]): r for r in summary["rows"]}
    try:
        mine_base, mine_pass, mine_known = {}, {}, {}
        for c in cond_names:
            scored = sorted(base_items, key=lambda i: (avg(c, i), base_items.index(i)))
            mine_base[c] = scored[0]
            mine_known[c] = min(avg(c, i) for i in base_items + cand)
            sb = summary["baseline"][c]
            if sb["item"] != scored[0] or not _audit_close(sb["mean"], avg(c, scored[0])):
                note("baseline", f"{c}: 요약 {sb['item']} {sb['mean']} 대 감사 {scored[0]} {avg(c, scored[0])}")
            if not _audit_close(summary["known_best"][c], mine_known[c]):
                note("known_best", c)
            for item in base_items + cand + excluded + agile:
                summary_row = summary_rows.get((c, item))
                if summary_row is None:
                    note("row", f"{c} {item}: 요약 행 없음")
                    continue
                if not _audit_close(summary_row["primary"]["mean"], avg(c, item)):
                    note("mean", f"{c} {item}")
                g = (avg(c, scored[0]) - avg(c, item)) * 100.0 / avg(c, scored[0])
                if not _audit_close(summary_row["gain_pct"], g):
                    note("gain", f"{c} {item}")
        has_be = {c: COMPOSITIONS[c.split("-")[1]][1] > 0 for c in cond_names}
        for item in cand:
            ok_conditions = []
            for c in cond_names:
                g = (avg(c, mine_base[c]) - avg(c, item)) / avg(c, mine_base[c]) * 100.0
                base_bytes = avg(c, mine_base[c], 1)
                reported = summary["verdicts"][item]["conditions"][c].get("be_bytes_ratio")
                if has_be[c] and base_bytes is not None:
                    if not _audit_close(reported, avg(c, item, 1) / base_bytes):
                        note("be_ratio", f"{c} {item}: 요약 {reported}")
                elif reported is not None:
                    note("be_ratio", f"{c} {item}: 요약에 있는 BE 비를 감사가 계산할 수 없다")
                if g < 10.0:
                    continue
                if not has_be[c]:
                    ok_conditions.append(c)
                    continue
                if base_bytes is None:
                    note("be_guard", f"{c} {item}: 기준 최선 {mine_base[c]}의 BE 성공 바이트가 없어 판정 불가")
                    continue
                if avg(c, item, 1) >= 0.9 * base_bytes:
                    ok_conditions.append(c)
            mine_pass[item] = ok_conditions
            sv = summary["verdicts"][item]
            if sv["passing_conditions"] != ok_conditions or sv["passes"] != bool(ok_conditions):
                note("verdict", f"{item}: 요약 {sv['passing_conditions']} 대 감사 {ok_conditions}")
        # 차례로 메꾸기 — 독립 구현
        menu = list(base_items)
        left = [i for i in cand if mine_pass[i]]
        chosen_seq = []

        def regret_total(m):
            total = 0.0
            for c in cond_names:
                total += (min(avg(c, i) for i in m) - mine_known[c]) / mine_known[c]
            return total

        def std(item):
            m = re.search(r"_ds(?:(-?\d+)to)?(\d+)_", item)
            return int(m.group(1) or 0) == 0 and int(m.group(2)) <= 2

        while len(chosen_seq) < 3 and left:
            now = regret_total(menu)
            gains = sorted(((now - regret_total(menu + [i]), i) for i in left),
                           key=lambda x: (-x[0], not std(x[1]), x[1]))
            gains = [g for g in gains if g[0] > 0]
            if not gains:
                break
            pick = gains[0][1]
            if len(gains) > 1:
                a, b = gains[0][1], gains[1][1]
                drive = []
                for c in cond_names:
                    menu_best = min(avg(c, i) for i in menu)
                    if avg(c, a) < menu_best or avg(c, b) < menu_best:
                        drive.append(c)
                inside = []
                for c in drive:
                    lo, hi = tci([values[(c, a, s)][0] - values[(c, b, s)][0] for s in (1, 2, 3)])
                    inside.append(lo <= 0 <= hi)
                if drive and all(inside) and not std(a) and std(b):
                    pick = b
            chosen_seq.append(pick)
            menu.append(pick)
            left.remove(pick)
        if chosen_seq != summary["added"]:
            note("greedy", f"요약 {summary['added']} 대 감사 {chosen_seq}")
        if dict(zip(plan["design"]["free_slots"], chosen_seq)) != {k: v for k, v in summary["menu_v2"].items()
                                                                     if k in plan["design"]["free_slots"] and v}:
            note("menu_v2", "빈자리 배정 불일치")
    except KeyError as exc:
        note("missing_value", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, status=status, audited_utc=utc_now(),
                 interpreter=interpreter(), findings=findings,
                 recomputed=dict(added=locals().get("chosen_seq"), baseline=locals().get("mine_base")))
    atomic_json(report or Path(output) / "summary" / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 33·39·41 CWds 정적 선별 러너")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--standard-only", action="store_true",
                   help="표준 타이밍 재선별(결정 129): §9.4.2.360.3 밖 후보(CWds 3, DSr 하한 −1 등)를 후보에서 뺀다. "
                        "없으면 옛 계획 그대로")
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group()
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID(기본: 전부, 계획 순서)")
    picked.add_argument("--subset", help="계획의 이름 붙은 묶음(gate, cpython-crosscheck)")
    picked.add_argument("--gate-first", action="store_true", help="관문 묶음 83개만 돌린다(= --subset gate)")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    x = sub.add_parser("crosscheck", help="두 결과 폴더의 공통 task 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path)
    x.add_argument("--b", required=True, type=Path)
    x.add_argument("--subset")
    x.add_argument("--report", type=Path)
    for name in ("compat", "summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--ef-summary", required=True, type=Path, help="실험 E·F summary.json (읽기만)")
        s.add_argument("--s3-selection", required=True, type=Path, help="S3 160 B selection 디렉터리 (읽기만)")
        if name == "compat":
            s.add_argument("--report", type=Path)
        if name == "summarize":
            s.add_argument("--compat", type=Path)
            s.add_argument("--summary-dir", type=Path)
        if name == "audit":
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, standard_only=args.standard_only)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset="gate" if args.gate_first else args.subset,
                                   retry_failed=args.retry_failed, max_failures=args.max_failures),
                         ensure_ascii=False))
        return 0
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report, args.subset)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), mismatched=value["mismatched"]),
                         ensure_ascii=False))
        return code
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.ef_summary, args.s3_selection, args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.ef_summary, args.s3_selection, args.compat, args.summary_dir)
        print(json.dumps(dict(passing=value["passing"], added=value["added"], stop=value["stop_reason"]),
                         ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.ef_summary, args.s3_selection, args.summary, args.report)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
