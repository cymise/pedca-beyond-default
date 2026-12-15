"""결정 116 — 정적 셀 채널 접근 비교 표(RESULTS-3gpp-tr38838 §10의 재현 가능한 판). 표준 라이브러리만. 판정 없음.

무엇을 하나
-----------
정적 측정 기록(`<결과 폴더>/tasks/*.json`, 키 `task`·`result`)을 둘 이상의 출처(예: 3GPP 지터 끔 · 3GPP 지터 켬 · 16000 B 펼쳐 넣기 K14)에서
골라, 출처 × 조성 × 항목마다 seed 평균(과 n)을 낸다.

- **L** = `result.primary.value_us`(최악 VO STA 조각 p95, µs → ms). 3GPP 정적은 하네스 [1, 18) s 최악 VO STA p95, 16000 B 펼쳐 넣기는
  코호트 조각 p95 — §10과 같은 값. (`result.kpi.worst_vo_p95_us`는 이 기록들에서 None일 수 있어 쓰지 않는다.)
- **충돌률** `result.kpi.collision_rate`, **BE TXOP** `result.kpi.be_txops`, **P-EDCA TXOP** `result.kpi.pedca_txops`.
- **RTS 시도** `result.event_summary.rts_attempts`, **TXOP 실패** `result.event_summary.txop_failures`.
- **A-MPDU 평균 크기**(VO DATA PPDU당 MPDU 수) = `result.event_summary.vo_data_mpdu_count_distribution`({MPDU 수(문자열): PPDU 수})의
  가중 평균 — 실행마다 낸 뒤 seed 평균. 기록에 측정이 낸 평균(`event_summary.vo_data_mpdu_mean_per_ppdu`)이 있으면 같은지 확인한다.
- 있으면 싣는다(없으면 None — 16000 B 기록에는 PDB가 없다): **프레임 완료 p95** `result.secondary.group_completion_p95_us`(3GPP = 프레임
  완료, 16000 B = 묶음 완료 — 결정 73), **PDB 만족률** `result.measurement.pdb_whole`·`pdb_aux_whole`의 `worst_sta_rate`·`pooled_rate`
  (결정 109 — 주 30 ms, 보조 10 ms).

seed 하나라도 값이 None이면 그 칸의 평균은 None이다(`n_none`에 센다). 필수 키(L·충돌률·BE/P-EDCA TXOP·RTS·TXOP 실패·A-MPDU 분포)가
없으면 멈춘다.

조성마다 **순위**(L 평균 오름차순, 동률은 같은 순위 — 순위 = 1 + 더 작은 항목 수, 표시는 이름순)와 **최선 항목**(L 평균 최소 — 동률이면
전부). **교차 비용**: 조성 A의 최선 항목을 조성 B에서 쓸 때의 L − B의 최선 L(ms). 모든 순서쌍(VO4·BE12 → VO12·BE12와 그 반대, VO12·BE0
쪽도)을 싣고, A의 최선이 동률이면 동률 항목마다 싣는다.

**짝 차이**(`--pair A,B`, 여러 번 가능): 두 출처에 다 있는 조성·항목·seed만, seed마다 L_B − L_A(ms) → 평균, Student t CI95(df = n − 1;
n < 2면 None). 한쪽에만 있는 항목은 `only_in_a`·`only_in_b`로 적고, 짝이 된 seed는 `seeds`에 적는다.

CLI
---
```
python3 experiments/tr38838_static_compare.py --out DIR \\
    --source LABEL=PATH[:KEY=VALUE[,KEY=VALUE…]] --source … [--pair A,B …]
```
- `LABEL`: 영문·숫자·`_`·`-`, 출처마다 달라야 한다. `PATH`: 결과 폴더(그 안의 `tasks/*.json`을 읽는다).
- 필터(선택): `PATH` 뒤 **마지막 `:`** 다음의 `키=값` 쉼표 목록. 기록의 `task[키]`가 값과 같아야 고른다(모두 AND). 값은 기록 값의 형에
  맞춰 비교한다 — 문자열은 그대로, 정수·실수는 수로(`payload=16000` = 정수 16000), bool은 `true`/`false`, None은 `null`. 필터가 없으면
  `tasks/`의 기록 전부(정적이 아니면 멈춘다). 경로에 `:`가 있으면 필터를 꼭 붙인다(마지막 `:` 뒤가 `키=값` 목록이 아니면 멈춘다).
- 예(결정 116, 결과 폴더 기준 상대 경로 — README "결정 116"):
  `--source nojitter=s3_tr38838_20261110/main:group=static,kind=static`
  `--source jitter=s3_tr38838_jitter_<날짜>/main:group=static,kind=static`
  `--source k14=s3_menu_v2_20261105/main:kind=static,arrival=spread,payload=16000` `--pair nojitter,jitter`

출력(`--out DIR`)
-----------------
`compare.json`(정본 — 출처마다 입력 폴더·필터·읽은 파일 수·고른 기록 수·고른 파일 목록·감사용 SHA-256), `compare.csv`(출처 × 조성 × 항목 한
행), `compare.md`(한국어 표). 감사용 SHA-256 = 고른 기록 파일을 파일 이름순으로 `이름\\n<파일 바이트의 sha256 hex>\\n`을 이어 붙인 것의
sha256. **판정 없음** — 순위·차이·구간만 싣는다.

멈추는 경우(조용히 넘기지 않는다): 출처 하나 안에서 (조성, 항목, seed) 중복, 칸 빠짐(출처 안 모든 조성이 같은 항목 집합, 모든 칸이 같은
seed 집합이어야 한다), 같은 항목 이름에 다른 항목 표식(`task.item`), 정적이 아닌 기록, 완료가 아닌 기록, 필수 키 없음, 고른 기록 0,
짝 출처 이름이 없음, 짝 두 출처에서 같은 이름의 항목 표식이 다름.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys

#: 조성 표시 순서(`s3_menu_v2.COMPOSITIONS`와 같은 이름 — 시험이 같은지 본다). 그 밖 조성은 이름순으로 뒤에.
COMPOSITION_ORDER = ("vo4_be12", "vo12_be12", "vo12_be0")
COMPOSITION_NAMES = {"vo4_be12": "VO4·BE12", "vo12_be12": "VO12·BE12", "vo12_be0": "VO12·BE0"}
#: 끔 항목의 표시 이름(`s3_menu_v2_off.OFF_NAME` — 시험이 같은지 본다). 범위 표의 "끔 제외" 열에만 쓴다(§10 "항목 간 지연 폭(끔 제외)").
OFF_NAME = "OFF"
#: Student t 0.975 분위(양측 95 %), 자유도 → 값. df 2·4는 `cwds_screen.T95_DF2`·`cwds_followup.T95_DF4`와 같은 값(시험이 고정),
#: 나머지는 같은 정의(t 분포 CDF = 0.975)로 수치 적분해 1e-11 안에서 확인한 값(2026-11-11, 표준 t 표 12.706·4.303·3.182·2.776·2.571·
#: 2.447·2.365·2.306·2.262·2.228과 일치). 표 밖 자유도는 멈춘다.
T975 = {1: 12.706204736174698, 2: 4.302652729911275, 3: 3.182446305284263, 4: 2.7764451051977987, 5: 2.570581835636314,
        6: 2.4469118511449692, 7: 2.3646242515927844, 8: 2.306004135204166, 9: 2.2621571627982053, 10: 2.2281388519649385}
#: seed 평균을 내는 값(이름, 설명). 앞의 일곱이 필수 키에서 온다.
METRICS = (
    ("l_ms", "L — 최악 VO STA 조각 p95(ms), result.primary.value_us"),
    ("collision_rate", "충돌률, result.kpi.collision_rate"),
    ("ampdu_mean_mpdus", "VO DATA PPDU당 MPDU 수, result.event_summary.vo_data_mpdu_count_distribution 가중 평균"),
    ("rts_attempts", "RTS 시도, result.event_summary.rts_attempts"),
    ("txop_failures", "TXOP 실패, result.event_summary.txop_failures"),
    ("be_txops", "BE TXOP, result.kpi.be_txops"),
    ("pedca_txops", "P-EDCA TXOP, result.kpi.pedca_txops"),
    ("frame_completion_p95_ms", "프레임(묶음) 완료 p95(ms), result.secondary.group_completion_p95_us — 없으면 None"),
    ("pdb_worst_sta_rate", "PDB 30 ms 만족률 최악 STA, result.measurement.pdb_whole.worst_sta_rate — 없으면 None"),
    ("pdb_pooled_rate", "PDB 30 ms 만족률 합산, result.measurement.pdb_whole.pooled_rate — 없으면 None"),
    ("pdb_aux_worst_sta_rate", "보조 PDB 10 ms 만족률 최악 STA, result.measurement.pdb_aux_whole.worst_sta_rate — 없으면 None"),
    ("pdb_aux_pooled_rate", "보조 PDB 10 ms 만족률 합산, result.measurement.pdb_aux_whole.pooled_rate — 없으면 None"),
)
METRIC_NAMES = tuple(name for name, _ in METRICS)
LABEL_RE = re.compile(r"[A-Za-z0-9_-]+")


# ======================================================================
# 인자
# ======================================================================
def parse_filter(text: str) -> dict:
    """`키=값,키=값` → {키: 값 문자열}. 빈 목록·`=` 없는 항목·빈 키·중복 키는 ValueError."""
    out = {}
    for part in text.split(","):
        if "=" not in part:
            raise ValueError(f"필터 항목에 '='가 없다: {part!r} (형식 KEY=VALUE[,KEY=VALUE…])")
        key, value = part.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"필터 항목의 키가 비었다: {part!r}")
        if key in out:
            raise ValueError(f"필터 키가 두 번 나온다: {key}")
        out[key] = value.strip()
    return out


def parse_source(text: str) -> dict:
    """`LABEL=PATH[:필터]` → dict(label, path, filter). 형식은 모듈 독스트링 "CLI"."""
    if "=" not in text:
        raise ValueError(f"출처 형식은 LABEL=PATH[:KEY=VALUE,…]: {text!r}")
    label, rest = text.split("=", 1)
    if not LABEL_RE.fullmatch(label):
        raise ValueError(f"출처 이름은 영문·숫자·_·-만: {label!r}")
    path, filt = rest, {}
    if ":" in rest:
        path, tail = rest.rsplit(":", 1)
        filt = parse_filter(tail)
    if not path:
        raise ValueError(f"출처 {label}: 경로가 비었다")
    return dict(label=label, path=path, filter=filt)


def matches(value, want: str) -> bool:
    """기록 값 `value`가 필터 문자열 `want`와 같은가(기록 값의 형에 맞춰 — 모듈 독스트링 "CLI")."""
    if value is None:
        return want == "null"
    if isinstance(value, bool):
        return want in ("true", "false") and (want == "true") == value
    if isinstance(value, (int, float)):
        try:
            return float(want) == float(value) if isinstance(value, float) else int(want) == value
        except ValueError:
            return False
    if isinstance(value, str):
        return value == want
    return False


# ======================================================================
# 기록 읽기
# ======================================================================
def _need(obj, path: str, where: str):
    """점 경로의 값(키가 없으면 ValueError — 값 None은 그대로)."""
    cur = obj
    for key in path.split("."):
        if not isinstance(cur, dict) or key not in cur:
            raise ValueError(f"{where}: 필수 키 없음 {path}")
        cur = cur[key]
    return cur


def _opt(obj, path: str):
    cur = obj
    for key in path.split("."):
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def _num(value, where: str, name: str):
    """수 또는 None. 그 밖(문자열·bool·비유한)은 ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{where}: {name} 값이 유한한 수가 아니다: {value!r}")
    return value


def ampdu_mean(distribution, where: str):
    """{MPDU 수(문자열): PPDU 수} → PPDU당 MPDU 수 평균. PPDU 0개면 None."""
    if not isinstance(distribution, dict):
        raise ValueError(f"{where}: vo_data_mpdu_count_distribution이 dict가 아니다")
    total = weighted = 0
    for k, v in distribution.items():
        try:
            size = int(k)
        except (TypeError, ValueError):
            raise ValueError(f"{where}: A-MPDU 분포의 키가 정수가 아니다: {k!r}") from None
        if size <= 0 or isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f"{where}: A-MPDU 분포 항목이 이상하다 {k!r}: {v!r}")
        total += v
        weighted += size * v
    return weighted / total if total else None


def record_values(record: dict, where: str) -> dict:
    """정적 기록 하나 → METRICS 값(seed 하나)."""
    result = _need(record, "result", where)
    l_us = _num(_need(result, "primary.value_us", where), where, "primary.value_us")
    if l_us is None or l_us <= 0:
        raise ValueError(f"{where}: primary.value_us가 양수가 아니다: {l_us!r}")
    out = dict(
        l_ms=l_us / 1000.0,
        collision_rate=_num(_need(result, "kpi.collision_rate", where), where, "kpi.collision_rate"),
        ampdu_mean_mpdus=ampdu_mean(_need(result, "event_summary.vo_data_mpdu_count_distribution", where), where),
        rts_attempts=_num(_need(result, "event_summary.rts_attempts", where), where, "event_summary.rts_attempts"),
        txop_failures=_num(_need(result, "event_summary.txop_failures", where), where, "event_summary.txop_failures"),
        be_txops=_num(_need(result, "kpi.be_txops", where), where, "kpi.be_txops"),
        pedca_txops=_num(_need(result, "kpi.pedca_txops", where), where, "kpi.pedca_txops"),
    )
    # 측정이 함께 실은 평균(`cwds_screen.measure`의 `vo_data_mpdu_mean_per_ppdu`)이 있으면 분포에서 낸 값과 같아야 한다(분포를 잘못 읽지 않았다는 확인).
    stored = _num(_opt(result, "event_summary.vo_data_mpdu_mean_per_ppdu"), where, "event_summary.vo_data_mpdu_mean_per_ppdu")
    mine = out["ampdu_mean_mpdus"]
    if stored is not None and (mine is None or abs(stored - mine) > 1e-9 * max(1.0, abs(stored))):
        raise ValueError(f"{where}: A-MPDU 분포 평균 {mine!r} ≠ 기록의 vo_data_mpdu_mean_per_ppdu {stored!r}")
    fc = _num(_opt(result, "secondary.group_completion_p95_us"), where, "secondary.group_completion_p95_us")
    out["frame_completion_p95_ms"] = None if fc is None else fc / 1000.0
    for prefix, block in (("pdb", "pdb_whole"), ("pdb_aux", "pdb_aux_whole")):
        for key in ("worst_sta_rate", "pooled_rate"):
            out[f"{prefix}_{key}"] = _num(_opt(result, f"measurement.{block}.{key}"), where, f"measurement.{block}.{key}")
    return out


def load_source(spec: dict) -> dict:
    """출처 하나: 기록을 골라 칸 {(조성, 항목 이름): {seed: 값}}과 감사 정보를 만든다. 중복·빠짐은 ValueError."""
    label, root = spec["label"], Path(spec["path"])
    tasks_dir = root / "tasks"
    if not tasks_dir.is_dir():
        raise ValueError(f"출처 {label}: {tasks_dir} 폴더가 없다")
    files = sorted(tasks_dir.glob("*.json"))
    picked, cells, item_labels = [], {}, {}
    digest = hashlib.sha256()
    for path in files:
        where = f"{label}:{path.name}"
        data = path.read_bytes()
        try:
            record = json.loads(data)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{where}: JSON이 아니다 ({exc})") from exc
        task = record.get("task") if isinstance(record, dict) else None
        if not isinstance(task, dict):
            raise ValueError(f"{where}: 기록에 task가 없다")
        if not all(matches(task.get(k), v) and (k in task or v == "null") for k, v in spec["filter"].items()):
            continue
        if record.get("status", "complete") != "complete":
            raise ValueError(f"{where}: 완료 기록이 아니다(status = {record.get('status')!r})")
        if task.get("kind") != "static":
            raise ValueError(f"{where}: 정적 작업이 아니다(kind = {task.get('kind')!r}) — 필터에 kind=static을 붙인다")
        comp, name, seed, item = task.get("composition"), task.get("name"), task.get("seed"), task.get("item")
        if not isinstance(comp, str) or not isinstance(name, str) or isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError(f"{where}: task.composition·name·seed가 없거나 형이 다르다")
        if item_labels.setdefault(name, item) != item:
            raise ValueError(f"출처 {label}: 항목 이름 {name}에 다른 표식 {item_labels[name]!r} · {item!r}")
        key = (comp, name)
        if seed in cells.setdefault(key, {}):
            raise ValueError(f"출처 {label}: 중복 기록 (조성 {comp}, 항목 {name}, seed {seed}) — "
                             f"{cells[key][seed]['file']} · {path.name}")
        cells[key][seed] = dict(file=path.name, values=record_values(record, where))
        picked.append(path.name)
        digest.update(f"{path.name}\n{hashlib.sha256(data).hexdigest()}\n".encode())
    if not picked:
        raise ValueError(f"출처 {label}: 고른 기록이 없다(필터 {spec['filter']})")
    comps = sorted({c for c, _ in cells}, key=composition_key)
    items = sorted({n for _, n in cells})
    seeds = sorted({s for by_seed in cells.values() for s in by_seed})
    missing = []
    for c in comps:
        for n in items:
            have = cells.get((c, n), {})
            gone = [s for s in seeds if s not in have]
            if gone:
                missing.append(f"({c}, {n}, seed {gone})")
    if missing:
        raise ValueError(f"출처 {label}: 칸 빠짐 {len(missing)}개 — 모든 조성 × 항목 × seed {seeds}가 있어야 한다: "
                         + "; ".join(missing[:10]) + (" …" if len(missing) > 10 else ""))
    return dict(label=label, path=spec["path"], resolved=str(root.resolve()), filter=dict(spec["filter"]),
                files_scanned=len(files), records=len(picked), files=picked, sha256=digest.hexdigest(),
                compositions=comps, items=items, item_labels={n: item_labels[n] for n in items}, seeds=seeds, cells=cells)


def composition_key(c: str):
    return (COMPOSITION_ORDER.index(c), "") if c in COMPOSITION_ORDER else (len(COMPOSITION_ORDER), c)


# ======================================================================
# 계산
# ======================================================================
def _mean(xs):
    return math.fsum(xs) / len(xs)


def cell_summary(by_seed: dict) -> dict:
    """{seed: dict(values)} → 값마다 dict(mean, n, n_none, seeds)."""
    seeds = sorted(by_seed)
    out = {}
    for name in METRIC_NAMES:
        xs = [by_seed[s]["values"][name] for s in seeds]
        none = sum(x is None for x in xs)
        out[name] = dict(mean=None if none else _mean(xs), n=len(xs), n_none=none)
    out["seeds"] = seeds
    out["l_ms_by_seed"] = {str(s): by_seed[s]["values"]["l_ms"] for s in seeds}
    return out


def ranking(means: dict) -> list[dict]:
    """{항목: L 평균} → 순위 목록(L 오름차순, 동률은 같은 순위·이름순)."""
    order = sorted(means, key=lambda n: (means[n], n))
    return [dict(rank=1 + sum(means[m] < means[n] for m in means), item=n, l_ms=means[n]) for n in order]


def t_ci95(diffs) -> dict:
    """짝 차이의 평균·표준편차·Student t CI95(df = n − 1). n < 2면 CI None."""
    n = len(diffs)
    mu = _mean(diffs)
    if n < 2:
        return dict(mean=mu, n=n, sd=None, t=None, ci95=None)
    if n - 1 not in T975:
        raise ValueError(f"t 분위 표 밖 자유도 {n - 1}(표 {sorted(T975)})")
    sd = math.sqrt(math.fsum((x - mu) ** 2 for x in diffs) / (n - 1))
    half = T975[n - 1] * sd / math.sqrt(n)
    return dict(mean=mu, n=n, sd=sd, t=T975[n - 1], ci95=[mu - half, mu + half])


def source_tables(src: dict) -> dict:
    """출처 하나: 조성마다 칸 요약·순위·최선·범위, 조성 순서쌍마다 교차 비용."""
    comps = {}
    for c in src["compositions"]:
        cells = {n: cell_summary(src["cells"][(c, n)]) for n in src["items"]}
        means = {n: cells[n]["l_ms"]["mean"] for n in src["items"]}
        rank = ranking(means)
        best_l = rank[0]["l_ms"]
        ranges = {}
        for name in METRIC_NAMES:
            vals = [cells[n][name]["mean"] for n in src["items"]]
            ranges[name] = None if any(v is None for v in vals) else [min(vals), max(vals)]
        rest = [means[n] for n in src["items"] if n != OFF_NAME]
        comps[c] = dict(items=cells, ranking=rank, best=[r["item"] for r in rank if r["l_ms"] == best_l], best_l_ms=best_l,
                        ranges=ranges, l_ms_range_without_off=[min(rest), max(rest)] if rest else None)
    crossover = []
    for a in src["compositions"]:
        for b in src["compositions"]:
            if a == b:
                continue
            for item in comps[a]["best"]:
                l_b = comps[b]["items"][item]["l_ms"]["mean"]
                crossover.append(dict(from_composition=a, to_composition=b, item=item, l_in_from_ms=comps[a]["best_l_ms"],
                                      l_in_to_ms=l_b, to_best=comps[b]["best"], to_best_l_ms=comps[b]["best_l_ms"],
                                      cost_ms=l_b - comps[b]["best_l_ms"]))
    return dict(compositions=comps, crossover=crossover)


def paired(a: dict, b: dict) -> dict:
    """출처 a·b의 짝 차이 L_b − L_a(ms), 두 출처에 다 있는 조성·항목·seed만."""
    for name in set(a["items"]) & set(b["items"]):
        if a["item_labels"][name] != b["item_labels"][name]:
            raise ValueError(f"짝 {a['label']}·{b['label']}: 항목 {name}의 표식이 다르다 "
                             f"({a['item_labels'][name]!r} · {b['item_labels'][name]!r})")
    comps = sorted(set(a["compositions"]) & set(b["compositions"]), key=composition_key)
    items = sorted(set(a["items"]) & set(b["items"]))
    rows = []
    for c in comps:
        for n in items:
            ca, cb = a["cells"][(c, n)], b["cells"][(c, n)]
            seeds = sorted(set(ca) & set(cb))
            if not seeds:
                rows.append(dict(composition=c, item=n, seeds=[], diffs_ms=[], estimate=None))
                continue
            diffs = [cb[s]["values"]["l_ms"] - ca[s]["values"]["l_ms"] for s in seeds]
            rows.append(dict(composition=c, item=n, seeds=seeds, diffs_ms=diffs, estimate=t_ci95(diffs)))
    return dict(a=a["label"], b=b["label"], definition="L_b - L_a (ms), same seed", compositions=comps,
                only_in_a=sorted(set(a["items"]) - set(b["items"])), only_in_b=sorted(set(b["items"]) - set(a["items"])),
                compositions_only_in_a=sorted(set(a["compositions"]) - set(b["compositions"])),
                compositions_only_in_b=sorted(set(b["compositions"]) - set(a["compositions"])),
                seeds_only_in_a=sorted(set(a["seeds"]) - set(b["seeds"])), seeds_only_in_b=sorted(set(b["seeds"]) - set(a["seeds"])),
                rows=rows)


def compare(specs, pairs=()) -> dict:
    """출처 specs(`parse_source` 결과) → 비교 값 전체(compare.json)."""
    labels = [s["label"] for s in specs]
    if len(specs) < 2:
        raise ValueError("출처가 둘 이상이어야 한다")
    if len(set(labels)) != len(labels):
        raise ValueError(f"출처 이름이 겹친다: {labels}")
    pair_list = []
    for p in pairs:
        if len(p) != 2 or p[0] == p[1] or not set(p) <= set(labels):
            raise ValueError(f"짝 {p}: 서로 다른 두 출처 이름이어야 한다(있는 것 {labels})")
        pair_list.append(tuple(p))
    sources = [load_source(s) for s in specs]
    by_label = {s["label"]: s for s in sources}
    return dict(
        experiment="tr38838_static_compare", judgement="none — tables only (decision 116; interpretation: author)",
        decisions=["116"], metrics={k: v for k, v in METRICS},
        inputs=[{k: s[k] for k in ("label", "path", "resolved", "filter", "files_scanned", "records", "sha256", "files",
                                   "compositions", "items", "item_labels", "seeds")} for s in sources],
        audit_sha256_definition="sha256 over selected record files sorted by name: '<name>\\n<sha256 hex of file bytes>\\n'",
        sources={s["label"]: source_tables(s) for s in sources},
        pairs=[paired(by_label[a], by_label[b]) for a, b in pair_list])


# ======================================================================
# 출력
# ======================================================================
CSV_COLUMNS = ("source", "composition", "item", "item_label", "rank", "is_best", "n", "seeds") + tuple(
    f"{m}_mean" for m in METRIC_NAMES)


def csv_text(value) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    labels = {i["label"]: i for i in value["inputs"]}
    for label, tables in value["sources"].items():
        for c, block in tables["compositions"].items():
            ranks = {r["item"]: r["rank"] for r in block["ranking"]}
            for r in block["ranking"]:
                cell = block["items"][r["item"]]
                w.writerow([label, c, r["item"], labels[label]["item_labels"][r["item"]], ranks[r["item"]],
                            int(r["item"] in block["best"]), cell["l_ms"]["n"], " ".join(map(str, cell["seeds"]))]
                           + ["" if cell[m]["mean"] is None else repr(cell[m]["mean"]) for m in METRIC_NAMES])
    return buf.getvalue()


def _f(x, digits=2):
    return "—" if x is None else f"{x:.{digits}f}"


def _count(x):
    return "—" if x is None else f"{x:,.0f}"


def _span(r, fmt):
    return "—" if r is None else f"{fmt(r[0])}–{fmt(r[1])}"


def markdown(value) -> str:
    lines = ["# 정적 셀 채널 접근 비교 (결정 116) — 판정 없음", "",
             "RESULTS-3gpp-tr38838 §10 표의 재현 판(`experiments/tr38838_static_compare.py`). 값은 seed 평균, L = 최악 VO STA 조각 p95"
             "(`result.primary.value_us`). 해석은 저자가 한다.", "",
             "## 입력", "", "| 출처 | 폴더 | 필터 | 읽은 파일 | 고른 기록 | 조성 | 항목 수 | seed | SHA-256(감사) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i in value["inputs"]:
        filt = ", ".join(f"{k}={v}" for k, v in i["filter"].items()) or "(없음)"
        lines.append(f"| {i['label']} | `{i['path']}` | {filt} | {i['files_scanned']} | {i['records']} | "
                     f"{', '.join(i['compositions'])} | {len(i['items'])} | {', '.join(map(str, i['seeds']))} | "
                     f"`{i['sha256'][:16]}…` |")
    lines += ["", "## 조성별 범위(항목 평균의 최소–최대)", "",
              "| 조성 | 출처 | L(ms) | L 끔 제외(ms) | 충돌률 | A-MPDU당 MPDU 수 | RTS 시도 | TXOP 실패 | BE TXOP | P-EDCA TXOP | 최선 항목 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    comps = sorted({c for t in value["sources"].values() for c in t["compositions"]}, key=composition_key)
    for c in comps:
        for label, t in value["sources"].items():
            if c not in t["compositions"]:
                continue
            b = t["compositions"][c]
            r = b["ranges"]
            lines.append(f"| {COMPOSITION_NAMES.get(c, c)} | {label} | {_span(r['l_ms'], _f)} | "
                         f"{_span(b['l_ms_range_without_off'], _f)} | {_span(r['collision_rate'], lambda x: _f(x, 3))} | "
                         f"{_span(r['ampdu_mean_mpdus'], _f)} | {_span(r['rts_attempts'], _count)} | "
                         f"{_span(r['txop_failures'], _count)} | {_span(r['be_txops'], _count)} | "
                         f"{_span(r['pedca_txops'], _count)} | {', '.join(b['best'])} ({_f(b['best_l_ms'])}) |")
    lines += ["", "## 교차 비용 — 조성 A의 최선 항목을 조성 B에서 쓸 때 L − B의 최선 L", "",
              "| 출처 | A → B | A 최선 항목 | A에서 L(ms) | B에서 L(ms) | B 최선 | B 최선 L(ms) | 비용(ms) |",
              "|---|---|---|---|---|---|---|---|"]
    for label, t in value["sources"].items():
        for x in t["crossover"]:
            lines.append(f"| {label} | {COMPOSITION_NAMES.get(x['from_composition'], x['from_composition'])} → "
                         f"{COMPOSITION_NAMES.get(x['to_composition'], x['to_composition'])} | {x['item']} | "
                         f"{_f(x['l_in_from_ms'])} | {_f(x['l_in_to_ms'])} | {', '.join(x['to_best'])} | "
                         f"{_f(x['to_best_l_ms'])} | {x['cost_ms']:+.2f} |")
    for p in value["pairs"]:
        lines += ["", f"## 짝 차이 {p['b']} − {p['a']} (L, ms, 같은 seed, t CI95 df = n − 1)", ""]
        for what, ka, kb in (("항목", "only_in_a", "only_in_b"), ("조성", "compositions_only_in_a", "compositions_only_in_b"),
                             ("seed", "seeds_only_in_a", "seeds_only_in_b")):
            if p[ka] or p[kb]:
                lines += [f"한쪽에만 있는 {what}(짝에서 뺌): {p['a']} {p[ka] or '없음'}, {p['b']} {p[kb] or '없음'}.", ""]
        lines += ["| 조성 | 항목 | n | seed | 평균(ms) | CI95(ms) |", "|---|---|---|---|---|---|"]
        for r in p["rows"]:
            e = r["estimate"]
            ci = "—" if e is None or e["ci95"] is None else f"[{e['ci95'][0]:+.2f}, {e['ci95'][1]:+.2f}]"
            lines.append(f"| {COMPOSITION_NAMES.get(r['composition'], r['composition'])} | {r['item']} | "
                         f"{0 if e is None else e['n']} | {', '.join(map(str, r['seeds'])) or '—'} | "
                         f"{'—' if e is None else format(e['mean'], '+.2f')} | {ci} |")
    for label, t in value["sources"].items():
        lines += ["", f"## {label} — 항목별(순위 = L 평균 오름차순)", ""]
        for c, b in t["compositions"].items():
            lines += [f"### {COMPOSITION_NAMES.get(c, c)}", "",
                      "| 순위 | 항목 | L(ms) | 충돌률 | A-MPDU당 MPDU 수 | RTS 시도 | TXOP 실패 | BE TXOP | P-EDCA TXOP | "
                      "프레임 완료 p95(ms) | PDB 30 ms 최악 STA | 보조 PDB 10 ms 최악 STA | n |",
                      "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for r in b["ranking"]:
                cell = b["items"][r["item"]]
                mean = {m: cell[m]["mean"] for m in METRIC_NAMES}
                lines.append(f"| {r['rank']} | {r['item']} | {_f(mean['l_ms'])} | {_f(mean['collision_rate'], 3)} | "
                             f"{_f(mean['ampdu_mean_mpdus'])} | {_count(mean['rts_attempts'])} | "
                             f"{_count(mean['txop_failures'])} | {_count(mean['be_txops'])} | {_count(mean['pedca_txops'])} | "
                             f"{_f(mean['frame_completion_p95_ms'])} | {_f(mean['pdb_worst_sta_rate'], 4)} | "
                             f"{_f(mean['pdb_aux_worst_sta_rate'], 4)} | {cell['l_ms']['n']} |")
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def write_outputs(value, out) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare.json").write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False) + "\n",
                                      encoding="utf-8")
    (out / "compare.csv").write_text(csv_text(value), encoding="utf-8")
    (out / "compare.md").write_text(markdown(value), encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 116 — 정적 셀 채널 접근 비교(RESULTS-3gpp-tr38838 §10 재현), 판정 없음")
    parser.add_argument("--source", action="append", required=True,
                        help="LABEL=PATH[:KEY=VALUE,…] — PATH = 결과 폴더(tasks/*.json), 필터 = task 키=값(모두 AND). 둘 이상")
    parser.add_argument("--pair", action="append", default=[], help="A,B — 짝 차이 L_B − L_A(같은 seed). 여러 번 가능")
    parser.add_argument("--out", required=True, type=Path, help="출력 폴더(compare.json·compare.csv·compare.md)")
    args = parser.parse_args(argv)
    value = compare([parse_source(s) for s in args.source], [tuple(p.split(",")) for p in args.pair])
    write_outputs(value, args.out)
    for label, t in value["sources"].items():
        best = ", ".join(f"{c} {'/'.join(b['best'])} {b['best_l_ms']:.2f} ms" for c, b in t["compositions"].items())
        print(f"{label}: 최선 {best}")
    print(json.dumps(dict(out=str(args.out), records={i["label"]: i["records"] for i in value["inputs"]}), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
