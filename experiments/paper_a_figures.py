"""논문 A(Computer Networks 투고)의 빠진 그림 네 장 — 표준 타이밍 재측정(std16) 결과에서 그린다.

그림(원고 자리 → 이름):
- 그림 4(4.2절) `fig4_best_map` — 조건별 최선 고정 설정 지도. (a) 4-1 기본값 재평가 18셀 × 후보 8, 독립 seed 4–8,
  (b) 정적 9조건 × 메뉴 13항목(K13) 최선, BE 보호 기준과 지연만의 기준, 선택 seed 1–3(4-4·4-6·4-3, 5-3과 대조).
- 3.4절 `fig_scenarios` — S_VO(S3a)·S_BE(S3b) 시간표: 구간별 활성 VO·BE STA 수, warm-up, 구간 경계, 결정 시각.
  값은 코드(`pedca_sim.harness.spec`의 S3 구간, `experiments.eval_menu_rl_s3`의 시간 상수)에서 읽는다.
- 6.2절 `fig_capture` — 구간별 포착률(점 + 95 % 구간)과 RL − P2(ms). 6-3 `capture.csv`, 6-5 `rule_capture.csv`.
- 6.3절 `fig_delay_be` — 지연–BE 평면. 6-3·6-5 `summary.json`, 6-3 `capture.csv`.
- 부록(6장) `fig_boundary_actions` — 결정 시각별 끔 비율(6-3 평가 기록 `result.decisions`, 정책 단위 부트스트랩 구간)과
  P2·P2-지연·규칙 일정(6-4·6-5 기록, BE 보호 판).
- 6장 끝(3GPP 절) `fig_3gpp_pdb` — 3GPP AR 영상 전환 시나리오의 정책별 PDB 10 ms 최악 VO STA 만족률과
  만족률 99 % 이상 VO STA 비율(7-2·7-6 `generalization.json`, 전체 측정, BE 보호 판; 결정 223 B1).

명령(그림 그리기는 matplotlib가 있는 해석기, 저장소 밖 가상환경):

    python3 experiments/paper_a_figures.py --fig all
    python3 experiments/paper_a_figures.py --fig fig_capture --out /tmp/figs
    python3 experiments/paper_a_figures.py --fig all --data-only     # matplotlib 없이 JSON만
    python3 experiments/paper_a_figures.py --fig all --compact --out /tmp/figs_compact

`--compact`(기본 off, 2026-12-07 결정 251·256–258 분량 줄이기)는 그림 다섯 장을 패널 하나만 남긴 판으로 그린다:
`fig4_best_map`(b1)·`fig_capture`(a)·`fig_delay_be`(a)·`fig_3gpp_pdb`(a)는 한 단 폭(88 mm), `fig_boundary_actions`(a)는
전체 폭 판과 한 단 폭 판(`fig_boundary_actions_1col`) 둘. JSON은 기본 판과 같다(그릴 패널만 고른다).
줄인 판은 `_figures`(학위논문용 전체 패널 판)를 덮어쓰지 않게 `--out`을 따로 준다.

`--root`(기본 `experiments/results/std16`)는 결과 뿌리, `--out`(기본 `<root>/_figures`)은 출력 폴더다.
그림마다 `<이름>.pdf`(벡터, 글꼴 내장)·`<이름>.png`(300 dpi)·`<이름>.json`(그린 수 전부와 출처 파일·SHA-256)을 쓴다.

규약: 저장소는 표준 라이브러리만 쓴다 — 자료 추출(아래 `extract_*`·`load_*`·`select_*`)은 표준 라이브러리 함수이고,
matplotlib는 그리기 함수 안에서만 import한다(`tests/test_paper_a_figures.py`가 추출을 `python3 -m pytest`로 시험).
판정은 하지 않는다 — 요약 파일이 낸 수를 옮기거나, 같은 정의로 다시 셈한 수(4-1 순위·K13 선택)만 쓴다.
그림 글자는 영어(투고 원고가 영어), 주석은 한국어(AGENTS §2-3).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = REPO / "experiments" / "results" / "std16"

# ----------------------------------------------------------------------
# 결과 폴더(std16 뿌리 기준, RESULTS-std16-rerun-2026-11-24.md의 단계 번호)
# ----------------------------------------------------------------------
DIR_4_1 = "4-1_default_inefficiency_20261123"
DIR_4_3 = "4-3_cwds_be_nopedca_20261123"
DIR_4_4 = "4-4_cwds_screen_20261123"
DIR_4_6 = "4-6_cwds_be5_20261123"
DIR_5_3 = "5-3_s3_menu_v2_off_20261123"
DIR_6_3 = "6-3_rl_eval_s3_20261123"
DIR_6_4 = "6-4_rl_lag_20261123"
DIR_6_5 = "6-5_rl_rule_20261123"

FIGURES = ("fig4_best_map", "fig_scenarios", "fig_capture", "fig_delay_be", "fig_boundary_actions", "fig_3gpp_pdb")

#: Student t 임계값(양쪽 95 %) — 요약 파일들이 쓰는 값과 같다(6-3 `statistics.t` = {4: 2.776, 9: 2.262}, 4-3 n = 3 → 4.303).
T95 = {2: 4.303, 4: 2.776, 9: 2.262}

# ----------------------------------------------------------------------
# 통계 도우미(표준 라이브러리)
# ----------------------------------------------------------------------


def mean(values) -> float:
    values = list(values)
    if not values:
        raise ValueError("빈 목록의 평균")
    return sum(values) / len(values)


def t_interval(values) -> dict:
    """평균과 Student t 95 % 구간(자유도 n − 1). n = 3·5·10만 허용 — 임계값을 요약 파일과 같게 쓰려고."""
    values = [float(v) for v in values]
    n = len(values)
    if n - 1 not in T95:
        raise ValueError(f"t 구간: n = {n}은 지원하지 않는다(자유도 {sorted(T95)})")
    m = mean(values)
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))
    half = T95[n - 1] * sd / math.sqrt(n)
    return {"mean": m, "low": m - half, "high": m + half, "half": half, "sd": sd, "n": n, "df": n - 1}


def paired_interval(a: dict, b: dict) -> dict:
    """같은 seed끼리 a − b의 t 95 % 구간. a·b = {seed: 값}, seed 집합이 같아야 한다."""
    if set(a) != set(b):
        raise ValueError(f"짝 구간: seed가 다르다 {sorted(a)} 대 {sorted(b)}")
    seeds = sorted(a)
    out = t_interval([a[s] - b[s] for s in seeds])
    out["seeds"] = seeds
    return out


def includes_zero(interval: dict) -> bool:
    return interval["low"] <= 0.0 <= interval["high"]


def gain_pct(reference: float, value: float) -> float:
    """이득 % = (기준 − 값)/기준 × 100(양수 = 값이 낮음) — RESULTS §0.2 정의."""
    return (reference - value) / reference * 100.0


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def source_entry(root: Path, path: Path) -> dict:
    """JSON에 남길 출처 한 줄 — std16 뿌리 기준 상대 경로와 SHA-256."""
    path = Path(path)
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        rel = str(path)
    return {"path": rel, "sha256": file_sha256(path)}


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def _floats(text: str) -> list[float]:
    return [float(x) for x in text.split()]


# ======================================================================
# 그림 4(a) — 4-1 기본값 재평가 18셀 × 후보 8 (seed 4–8)
# ======================================================================
#: 후보 조합 → 그림 표기(메뉴 v3 이름이 있으면 그 이름, GLOSSARY §3·§3.2). 순서 = 동률일 때 앞선 것.
#: 그림의 메뉴 항목 표기는 논문 A 이름 A0–A5다(결정 187·189). 저장소 이름과의 대응(GLOSSARY §3.3):
#: A0 = M4(기본값), A1 = M8(재시도 묶음), A2 = M6, A3 = M3, A4 = M7, A5 = M1(메뉴 v3).
CANDIDATES_4_1 = {
    "a2_cw7-7_ds0_p1_q2": "A0",        # 표준 기본값(Table 37-1), 저장소 M4
    "a2_cw7-7_ds0_p4_q1": "A1",        # 재시도 묶음(PSRC 1 → 4, QSRC 2 → 1), 저장소 M8
    "a2_cw7-7_ds0_p1_q1": "QSRC1",     # QSRC만
    "a2_cw7-7_ds0_p4_q2": "PSRC4",     # PSRC만
    "a2_cw3-7_ds0_p4_q1": "A2",        # 저장소 M6
    "a1_cw3-7_ds0_p4_q1": "AIFSN1",    # A2(M6)에서 P-EDCA AIFSN만 1(결정 21)
    "a2_cw1-3_ds0_p4_q1": "A3",        # 저장소 M3
    "nopedca_be3": "OFF",              # P-EDCA 끔 + BE AIFSN 3
}
DEFAULT_4_1 = "a2_cw7-7_ds0_p1_q2"
SEEDS_4_1 = (4, 5, 6, 7, 8)
#: 4-1 셀(총 STA, VO STA, VO MSDU 바이트) — RESULTS §1 4-1 표의 18행 순서.
CELLS_4_1 = (
    (4, 1, 160), (8, 2, 160), (12, 3, 160), (16, 4, 160), (8, 4, 160), (12, 4, 160),
    (16, 4, 1600), (16, 4, 16000), (16, 8, 160), (16, 8, 1600), (16, 8, 16000),
    (16, 12, 160), (16, 12, 1600), (16, 12, 16000), (4, 4, 160), (16, 16, 160), (16, 16, 1600), (16, 16, 16000),
)


def cell_dir_name(num_sta: int, num_vo: int, msdu: int) -> str:
    return f"n{num_sta}_vo{num_vo}_msdu{msdu}"


def load_4_1_runs(root: Path) -> tuple[dict, list[dict]]:
    """4-1 셀별 `runs.csv`에서 {셀: {조합: {seed: 최악 VO STA p95 µs}}}와 출처 목록을 만든다."""
    root = Path(root)
    runs, sources = {}, []
    for cell in CELLS_4_1:
        path = root / DIR_4_1 / cell_dir_name(*cell) / "runs.csv"
        per = {}
        for row in _read_csv(path):
            combo = row["combo"]
            if combo not in CANDIDATES_4_1:
                raise ValueError(f"{path}: 모르는 후보 {combo}")
            seed = int(row["seed"])
            if seed in per.setdefault(combo, {}):
                raise ValueError(f"{path}: {combo} seed {seed} 중복")
            per[combo][seed] = float(row["worst_vo_p95_us"])
        runs[cell] = per
        sources.append(source_entry(root, path))
    return runs, sources


def rank_candidates(per_item: dict, default: str, order: list[str], t_seeds=None) -> dict:
    """후보를 seed 평균(µs)으로 순위 매기고 1위·2위·짝 차이 구간·기본값 대비 이득을 낸다.

    per_item = {항목: {seed: 값}}. 동률은 `order`의 앞선 항목. 2위 − 1위의 짝 t 95 % 구간이 0을 포함하면
    `distinguishable = False`(그림의 빗금). 기본값은 후보에 있어야 한다(이득 ≥ 0이 보장된다).
    """
    if default not in per_item:
        raise ValueError(f"기본 항목 {default}가 후보에 없다")
    seed_sets = {frozenset(v) for v in per_item.values()}
    if len(seed_sets) != 1:
        raise ValueError("후보마다 seed가 다르다")
    seeds = sorted(next(iter(seed_sets)))
    if t_seeds is not None and tuple(seeds) != tuple(t_seeds):
        raise ValueError(f"seed {seeds}가 기대 {list(t_seeds)}와 다르다")
    means = {k: mean(v.values()) for k, v in per_item.items()}
    pos = {k: i for i, k in enumerate(order)}
    ranking = sorted(per_item, key=lambda k: (means[k], pos.get(k, len(order))))
    best, runner = ranking[0], ranking[1]
    delta = paired_interval(per_item[runner], per_item[best])
    return {
        "best": best, "runner_up": runner, "ranking": ranking, "means_us": means, "seeds": seeds,
        "best_mean_us": means[best], "runner_up_mean_us": means[runner], "default_mean_us": means[default],
        "gain_vs_default_pct": gain_pct(means[default], means[best]),
        "runner_minus_best_us": {k: delta[k] for k in ("mean", "low", "high", "df")},
        "distinguishable": not includes_zero(delta),
    }


def extract_fig4a(root: Path) -> dict:
    runs, sources = load_4_1_runs(root)
    order = list(CANDIDATES_4_1)
    cells = []
    for cell in CELLS_4_1:
        r = rank_candidates(runs[cell], DEFAULT_4_1, order, SEEDS_4_1)
        num_sta, num_vo, msdu = cell
        cells.append({
            "cell": f"{num_sta}/{num_vo}/{msdu}", "num_sta": num_sta, "num_vo": num_vo, "msdu_bytes": msdu,
            # VO 25 % 조건 = 원고 3.2절 정의: 1144r1 BSS 크기 축의 160 B 네 조건만(결정 240).
            # VO4-BE12-1.6kB, -16kB도 VO 비율은 25 %지만 VO 밀도 축 조건이라 테두리를 긋지 않는다.
            "vo_25pct": num_vo * 4 == num_sta and msdu == 160, "all_vo": num_vo == num_sta,
            "best": r["best"], "best_label": CANDIDATES_4_1[r["best"]],
            "runner_up": r["runner_up"], "runner_up_label": CANDIDATES_4_1[r["runner_up"]],
            "best_mean_ms": r["best_mean_us"] / 1e3, "runner_up_mean_ms": r["runner_up_mean_us"] / 1e3,
            "default_mean_ms": r["default_mean_us"] / 1e3, "gain_vs_default_pct": r["gain_vs_default_pct"],
            "runner_minus_best_ms": {k: (v / 1e3 if k != "df" else v) for k, v in r["runner_minus_best_us"].items()},
            "hatched": not r["distinguishable"],
            "means_ms": {CANDIDATES_4_1[k]: v / 1e3 for k, v in r["means_us"].items()},
        })
    return {"cells": cells, "seeds": list(SEEDS_4_1), "candidates": dict(CANDIDATES_4_1), "sources": sources,
            "rule": "best = lowest mean over seeds 4-8 of worst-VO-STA p95; hatched = paired t95 (df 4) "
                    "of runner-up minus best includes 0; gain = (M4 - best)/M4 x 100"}


# ======================================================================
# 그림 4(b) — 정적 9조건 × K13(메뉴 v3 × BE AIFSN {3, 5} + OFF), seed 1–3
# ======================================================================
#: 4-4 조건 이름 → (크기, 조성, 투입 방식). 160 B는 조각이 없어 투입 방식 축이 없다(`native`).
CONDITIONS_4_4 = (
    "160B-vo4_be12-native", "160B-vo12_be12-native", "160B-vo12_be0-native",
    "16000B-vo4_be12-burst", "16000B-vo12_be12-burst", "16000B-vo12_be0-burst",
    "16000B-vo4_be12-spread", "16000B-vo12_be12-spread", "16000B-vo12_be0-spread",
)
#: K13 항목 순서(5-3 `item_names`와 같은 이름, 동률이면 앞선 것 — OFF가 마지막, 5-3 요약 머리).
K13_BASE = ("a2_cw7-7_ds2_p4_q1", "a2_cw1-3_ds0_p4_q1", "a2_cw7-7_ds0_p1_q2", "a2_cw3-7_ds0_p4_q1",
            "a2_cw1-3_ds0_p4_q2", "a2_cw7-7_ds0_p4_q1")
#: 논문 A 표기(결정 187·189). 저장소 메뉴 v3 이름은 주석: M1, M3, M4, M6, M7, M8 순.
K13_NAMES = {"a2_cw7-7_ds2_p4_q1": "A5", "a2_cw1-3_ds0_p4_q1": "A3", "a2_cw7-7_ds0_p1_q2": "A0",
             "a2_cw3-7_ds0_p4_q1": "A2", "a2_cw1-3_ds0_p4_q2": "A4", "a2_cw7-7_ds0_p4_q1": "A1"}
OFF_ITEM = "nopedca_be3"
K13_ORDER = list(K13_BASE) + [b + "_be5" for b in K13_BASE] + [OFF_ITEM]
DEFAULT_K13 = "a2_cw7-7_ds0_p1_q2"
SEEDS_STATIC = (1, 2, 3)
#: 결정 74(BE 보호 판): BE 성공 바이트가 BE3 짝의 0.9배 미만인 BE5 항목을 뺀다.
BE_GUARD_RATIO = 0.9


def k13_label(item: str) -> str:
    if item == OFF_ITEM:
        return "OFF"
    if item.endswith("_be5"):
        return K13_NAMES[item[:-4]] + "+BE5"
    return K13_NAMES[item]


def parse_condition(cond: str) -> dict:
    size, comp, arrival = cond.split("-")
    vo, be = comp.split("_")
    return {"condition": cond, "msdu_bytes": int(size[:-1]), "composition": comp,
            "num_vo": int(vo[2:]), "num_be": int(be[2:]), "arrival": arrival}


def load_static_k13(root: Path) -> tuple[dict, list[dict]]:
    """4-4(BE3 메뉴 v3 6항목)·4-6(BE5 6항목, BE 비)·4-3(OFF)에서 조건별 K13 seed 1–3 값을 모은다.

    반환 {조건: {"has_be": bool, "items": {항목: {"values": {seed: µs}, "be_ratio": BE5/BE3 또는 None}}}}.
    BE5의 BE3 짝 값은 4-6의 `reference_values_us`와 4-4의 seed 값이 같아야 한다(다르면 오류 — 출처 대조).
    """
    root = Path(root)
    p44 = root / DIR_4_4 / "main" / "summary45" / "items.csv"
    p46 = root / DIR_4_6 / "main" / "summary" / "items.csv"
    p43 = root / DIR_4_3 / "main" / "summary" / "items.csv"
    data = {c: {"has_be": parse_condition(c)["num_be"] > 0, "items": {}} for c in CONDITIONS_4_4}
    for row in _read_csv(p44):
        if row["item"] in K13_BASE and row["condition"] in data:
            vals = {s: float(row[f"seed{s}_us"]) for s in SEEDS_STATIC}
            data[row["condition"]]["items"][row["item"]] = {"values": vals, "be_ratio": None,
                                                           "source": "4-4 summary45/items.csv"}
    for row in _read_csv(p46):
        if row["part"] != "be5_vs_be3" or row["condition"] not in data:
            continue
        cond = data[row["condition"]]
        seeds = [int(s) for s in row["seeds"].split()]
        if tuple(seeds) != SEEDS_STATIC:
            raise ValueError(f"4-6 {row['condition']} {row['item']}: seed {seeds}")
        ref = cond["items"].get(row["reference"])
        ref_vals = dict(zip(seeds, _floats(row["reference_values_us"])))
        if ref is None or any(abs(ref["values"][s] - ref_vals[s]) > 1e-6 for s in seeds):
            raise ValueError(f"4-6 {row['condition']} {row['item']}: BE3 짝 값이 4-4와 다르다")
        ratio = float(row["be_ratio"]) if row["be_ratio"] not in ("", "nan") else None
        cond["items"][row["item"]] = {"values": dict(zip(seeds, _floats(row["item_values_us"]))),
                                      "be_ratio": ratio, "source": "4-6 summary/items.csv"}
    for row in _read_csv(p43):
        if row["part"] != "be5_minus_be3_pedca_off" or row["condition"] not in data:
            continue
        seeds = [int(s) for s in row["seeds"].split()]
        if row["reference"] != OFF_ITEM or tuple(seeds) != SEEDS_STATIC:
            raise ValueError(f"4-3 {row['condition']}: 기준이 OFF+BE3·seed 1–3이 아니다")
        data[row["condition"]]["items"][OFF_ITEM] = {
            "values": dict(zip(seeds, _floats(row["reference_values_us"]))), "be_ratio": None,
            "source": "4-3 summary/items.csv (reference OFF+BE3)"}
    for cond, d in data.items():
        missing = [k for k in K13_ORDER if k not in d["items"]]
        if missing:
            raise ValueError(f"{cond}: K13 항목 누락 {missing}")
    return data, [source_entry(root, p) for p in (p44, p46, p43)]


def k13_candidates(cond: dict, criterion: str) -> tuple[dict, list[str], list[str]]:
    """기준에 맞는 후보 집합. criterion = "beguard"(결정 74) 또는 "delay"(지연만, 원래 판).

    BE가 없는 조건에서는 BE AIFSN이 어떤 프레임에도 쓰이지 않아 BE5 항목 값이 BE3 짝과 seed마다 같다 —
    같은 설정의 두 이름이므로 BE5 쪽을 접는다(같지 않으면 오류). 반환 (후보, 접은 항목, 보호로 뺀 항목).
    """
    if criterion not in ("beguard", "delay"):
        raise ValueError(f"모르는 기준 {criterion}")
    items = cond["items"]
    cands, folded, excluded = {}, [], []
    for name in K13_ORDER:
        rec = items[name]
        if name.endswith("_be5"):
            base = items[name[:-4]]
            if not cond["has_be"]:
                if any(abs(rec["values"][s] - base["values"][s]) > 1e-6 for s in rec["values"]):
                    raise ValueError(f"BE 없는 조건에서 {name}이 BE3 짝과 다르다")
                folded.append(name)
                continue
            if criterion == "beguard" and rec["be_ratio"] is not None and rec["be_ratio"] < BE_GUARD_RATIO:
                excluded.append(name)
                continue
        cands[name] = rec["values"]
    return cands, folded, excluded


def select_k13(cond: dict, criterion: str) -> dict:
    cands, folded, excluded = k13_candidates(cond, criterion)
    r = rank_candidates(cands, DEFAULT_K13, K13_ORDER, SEEDS_STATIC)
    return {
        "best": r["best"], "best_label": k13_label(r["best"]),
        "runner_up": r["runner_up"], "runner_up_label": k13_label(r["runner_up"]),
        "best_mean_ms": r["best_mean_us"] / 1e3, "runner_up_mean_ms": r["runner_up_mean_us"] / 1e3,
        "default_mean_ms": r["default_mean_us"] / 1e3, "gain_vs_default_pct": r["gain_vs_default_pct"],
        "runner_minus_best_ms": {k: (v / 1e3 if k != "df" else v) for k, v in r["runner_minus_best_us"].items()},
        "hatched": not r["distinguishable"],
        "folded_be5_items": [k13_label(k) for k in folded], "excluded_by_guard": [k13_label(k) for k in excluded],
        "be_ratio_of_best_vs_be3_pair": cond["items"][r["best"]]["be_ratio"],
    }


#: 5-3 대조의 평균 허용 상대 차이. 16000 B에서 4-4·4-6·4-3의 주 지표는 조각 p95(`primary.worst_sta_fragment_p95_us`)이고
#: 5-3(S3 상한)은 하네스 구간 KPI(`secondary.harness_worst_vo_p95_us`) — 같은 실행의 두 정의라 조금 다르다(160 B는 같다).
CROSSCHECK_REL_TOL = 0.01


def crosscheck_5_3(root: Path, static: dict) -> dict:
    """5-3 `summary.json`(K13 조성 최선 기록)과 대조 — 겹치는 6조건(160 B 셋, 16000 B 펼쳐 넣기 셋)의 두 판 조성 최선
    항목(정확히 같아야)과 13항목 평균(160 B는 정확히, 16000 B는 상대 차이 ≤ 1 %, 정의 차이 — 위 주석).
    반환 {"status": "PASS"/"FAIL", "selection_mismatches", "mean_mismatches", "max_rel_diff_by_payload", ...}."""
    path = Path(root) / DIR_5_3 / "main" / "summary" / "summary.json"
    s = json.loads(path.read_text())
    sel_bad, mean_bad, checked = [], [], 0
    max_rel = {"160": 0.0, "16000": 0.0}
    variant_of = {"beguard": "beguard", "delay": "original"}
    for payload, arrival in (("160", "native"), ("16000", "spread")):
        tol = 1e-9 if payload == "160" else CROSSCHECK_REL_TOL
        for comp in ("vo4_be12", "vo12_be12", "vo12_be0"):
            cond = f"{payload}B-{comp}-{arrival}"
            ref_means = s["selection"]["beguard"][payload]["static_mean_us"][comp]
            for item, ref in ref_means.items():
                mine = mean(static[cond]["items"][item]["values"].values())
                rel = abs(mine - ref) / ref
                max_rel[payload] = max(max_rel[payload], rel)
                checked += 1
                if rel > tol:
                    mean_bad.append(f"{cond} {item}: {mine:.2f} vs 5-3 {ref:.2f} µs")
            for criterion, variant in variant_of.items():
                want = s["selection"][variant][payload]["p2_by_composition"][comp]
                got = select_k13(static[cond], criterion)["best"]
                checked += 1
                if got != want:
                    sel_bad.append(f"{cond} {criterion}: best {got} != 5-3 {want}")
    return {"status": "PASS" if not (sel_bad or mean_bad) else "FAIL", "checked": checked,
            "selection_mismatches": sel_bad, "mean_mismatches": mean_bad, "max_rel_diff_by_payload": max_rel,
            "note": "16000 B: fragment p95 (4-4/4-6/4-3 primary) vs harness phase KPI (5-3) of the same runs",
            "source": source_entry(Path(root), path)}


def extract_fig4b(root: Path) -> dict:
    static, sources = load_static_k13(root)
    rows = []
    for cond in CONDITIONS_4_4:
        meta = parse_condition(cond)
        entry = dict(meta)
        for criterion in ("beguard", "delay"):
            entry[criterion] = select_k13(static[cond], criterion)
        rows.append(entry)
    return {"conditions": rows, "seeds": list(SEEDS_STATIC), "crosscheck_5_3": crosscheck_5_3(root, static),
            "sources": sources,
            "rule": "K13 = menu v3 (paper names A0-A5 = repo M4, M8, M6, M3, M7, M1) x BE AIFSN {3, 5} + OFF; best = lowest mean over seeds 1-3; "
                    "beguard drops BE5 items whose BE success bytes < 0.9 x their BE3 pair (decision 74); BE5 items are "
                    "folded into their BE3 pair where no BE STA is active (identical values); hatched = paired t95 (df 2) "
                    "of runner-up minus best includes 0; gain = (M4 - best)/M4 x 100. Selection-seed estimate (biased low)."}


def extract_fig4(root: Path) -> dict:
    return {"figure": "fig4_best_map", "a": extract_fig4a(root), "b": extract_fig4b(root)}


# ======================================================================
# 3.4절 — 시나리오 시간표
# ======================================================================


def extract_scenarios() -> dict:
    """S3a(S_VO)·S3b(S_BE)의 구간·활성 수·warm-up·결정 시각을 코드에서 읽는다(산문이 아니라).

    구간·활성 수 = `pedca_sim.harness.spec.s3_phase_plan(S3A/S3B_DEFAULT_PHASES)`, 에피소드·warm-up·결정 간격·관측 창 =
    `experiments.eval_menu_rl_s3`(EPISODE_US, WARMUP_US, DECISION_US, OBS_WINDOW_US, PHASE_COMPOSITIONS).
    결정 시각은 warm-up 끝부터 결정 간격마다(평가 기록의 `decisions[*].start_us`와 같다 — 시험에서 대조).
    """
    from pedca_sim.harness import spec
    from experiments import eval_menu_rl_s3 as ev

    out = {"episode_s": ev.EPISODE_US / 1e6, "warmup_s": ev.WARMUP_US / 1e6, "decision_period_s": ev.DECISION_US / 1e6,
           "obs_window_s": ev.OBS_WINDOW_US / 1e6, "vo_msdu_bytes": ev.PAYLOAD, "arrival": "spread",
           "decision_times_s": [t / 1e6 for t in range(ev.WARMUP_US, ev.EPISODE_US, ev.DECISION_US)],
           "scenarios": {}, "sources": ["pedca_sim/harness/spec.py (S3A_DEFAULT_PHASES, S3B_DEFAULT_PHASES, s3_phase_plan)",
                                        "experiments/eval_menu_rl_s3.py (EPISODE_US, WARMUP_US, DECISION_US, OBS_WINDOW_US)"]}
    for name, phases, paper in (("S3a", spec.S3A_DEFAULT_PHASES, "S_VO"), ("S3b", spec.S3B_DEFAULT_PHASES, "S_BE")):
        plan = spec.s3_phase_plan(phases)
        if plan[-1].end_us != ev.EPISODE_US:
            raise ValueError(f"{name}: 구간 끝 {plan[-1].end_us} != 에피소드 {ev.EPISODE_US}")
        comps = [f"vo{p.num_active_vo}_be{p.num_active_be}" for p in plan]
        if tuple(comps) != tuple(ev.PHASE_COMPOSITIONS[name]):
            raise ValueError(f"{name}: 구간 조성 {comps}가 평가 러너와 다르다")
        out["scenarios"][name] = {
            "paper_name": paper,
            "segments": [{"label": p.label, "start_s": p.start_us / 1e6, "end_s": p.end_us / 1e6,
                          "kpi_start_s": (ev.WARMUP_US if i == 0 else p.start_us) / 1e6,
                          "num_vo": p.num_active_vo, "num_be": p.num_active_be}
                         for i, p in enumerate(plan)],
        }
    return {"figure": "fig_scenarios", **out}


# ======================================================================
# 6.2절 — 포착률과 RL − P2
# ======================================================================
SEGMENTS = (("S3a", "p1-vo4-be12"), ("S3a", "p2-vo12-be12"), ("S3a", "p3-vo4-be12"),
            ("S3b", "p1-vo12-be12"), ("S3b", "p2-vo12-be0"), ("S3b", "p3-vo12-be12"))
ALGOS = (("dqn", "DQN"), ("tabq", "TabularQ"))
PRIMARY_VARIANT = "beguard"


def _fnum(text: str):
    return None if text in ("", None) else float(text)


def extract_capture(root: Path) -> dict:
    """6-3 `capture.csv`(알고리즘별 ALL 행, BE 보호 판)와 6-5 `rule_capture.csv`(rule 행)에서 구간마다 포착률·RL − P2.

    포착률은 관문 충족 칸(`kind = ratio`)에만 있다. `kind = ms` 칸의 csv `capture_pct` 열은 ms 차이라 쓰지 않는다.
    """
    root = Path(root)
    p_cap = root / DIR_6_3 / "summary" / "capture.csv"
    p_rule = root / DIR_6_5 / "summary" / "rule_capture.csv"
    cap = [r for r in _read_csv(p_cap) if r["variant"] == PRIMARY_VARIANT and r["policy"] == "ALL"]
    rule = [r for r in _read_csv(p_rule) if r["variant"] == PRIMARY_VARIANT and r["row"] == "rule"]
    segments = []
    for scen, phase in SEGMENTS:
        rows = {r["algo"]: r for r in cap if r["scenario"] == scen and r["phase"] == phase}
        rr = [r for r in rule if r["scenario"] == scen and r["phase"] == phase]
        if set(rows) != {a for a, _ in ALGOS} or len(rr) != 1:
            raise ValueError(f"{scen} {phase}: 행이 모자라다")
        rr = rr[0]
        first = rows["dqn"]
        ratio = first["kind"] == "ratio"
        seg = {"scenario": scen, "phase": phase, "kind": first["kind"], "gate_met": first["gate_met"] == "True",
               "p1star_ms": float(first["p1star_mean_us"]) / 1e3, "p2_ms": float(first["p2_mean_us"]) / 1e3,
               "denominator_ms": float(first["denominator_mean_us"]) / 1e3, "series": {}}
        for algo, label in ALGOS:
            r = rows[algo]
            if r["kind"] != first["kind"] or abs(float(r["denominator_mean_us"]) - float(first["denominator_mean_us"])) > 1e-6:
                raise ValueError(f"{scen} {phase}: 알고리즘마다 분모가 다르다")
            seg["series"][label] = {
                "interval": "t df 9 over 10 training seeds (eval seeds 19-23 fixed)",
                "L_ms": float(r["rl_mean_us"]) / 1e3,
                "capture_pct": ({"mean": float(r["capture_pct"]), "low": float(r["capture_low"]),
                                 "high": float(r["capture_high"])} if ratio else None),
                "minus_p2_ms": {"mean": float(r["diff_p2_mean_us"]) / 1e3, "low": float(r["diff_p2_low_us"]) / 1e3,
                                "high": float(r["diff_p2_high_us"]) / 1e3},
            }
        if abs(float(rr["denominator_mean_us"]) - float(first["denominator_mean_us"])) > 1e-6:
            raise ValueError(f"{scen} {phase}: 규칙 요약의 분모가 6-3과 다르다")
        rule_cap = _fnum(rr["rule_capture_pct"])
        rmp2 = {"mean": _fnum(rr["rule_minus_p2_mean_us"]), "low": _fnum(rr["rule_minus_p2_low_us"]),
                "high": _fnum(rr["rule_minus_p2_high_us"])}
        seg["series"]["Rule"] = {
            "interval": "delta interval df 4 over eval seeds 19-23 (ratio); paired t df 4 (ms)",
            "L_ms": float(rr["rule_mean_us"]) / 1e3,
            "capture_pct": ({"mean": rule_cap, "low": float(rr["rule_capture_low"]),
                             "high": float(rr["rule_capture_high"])} if ratio else None),
            "minus_p2_ms": ({k: v / 1e3 for k, v in rmp2.items()} if rmp2["mean"] is not None
                            else {"mean": 0.0, "low": 0.0, "high": 0.0, "note": "rule = P2 (identical records)"}),
        }
        if rmp2["mean"] is None and abs(float(rr["rule_mean_us"]) - float(first["p2_mean_us"])) > 1e-6:
            raise ValueError(f"{scen} {phase}: 규칙 ms 칸이 비었는데 규칙 ≠ P2")
        segments.append(seg)
    return {"figure": "fig_capture", "variant": PRIMARY_VARIANT, "segments": segments,
            "sources": [source_entry(root, p_cap), source_entry(root, p_rule)],
            "definition": "capture = 100 x (L_P1* - L_X)/(L_P1* - L_P2), ratio of means over eval seeds 19-23 "
                          "(decision 97); only where the decision-28 gate is met (S3a). L = segment worst VO STA p95."}


# ======================================================================
# 6.3절 — 지연–BE 평면
# ======================================================================
DELAY_BE_PANELS = (("S3a", "p1-vo4-be12"), ("S3a", "p3-vo4-be12"), ("S3a", "whole"))


def extract_delay_be(root: Path) -> dict:
    """S_VO의 저밀도 두 구간(x = 그 구간 BE 성공 바이트 P0 대비 %, y = 구간 L)과 측정 전체(x = [1, 18) s BE %,
    y = 16000 B 묶음 완료 p95)에서 점마다 값. RL만 학습 seed 10개 t df 9 구간(평가 seed 고정 조건)."""
    root = Path(root)
    p63 = root / DIR_6_3 / "summary" / "summary.json"
    p65 = root / DIR_6_5 / "summary" / "summary.json"
    p_cap = root / DIR_6_3 / "summary" / "capture.csv"
    s63 = json.loads(p63.read_text())
    s65 = json.loads(p65.read_text())
    cap = _read_csv(p_cap)
    panels = []
    for scen, phase in DELAY_BE_PANELS:
        be = [e for e in s63["be_cost"] if e["scenario"] == scen and e["phase"] == phase]
        rule_be = [e for e in s65["be_cost"] if e["scenario"] == scen and e["phase"] == phase
                   and e["variant"] == PRIMARY_VARIANT]
        if len(be) != 1 or len(rule_be) != 1:
            raise ValueError(f"{scen} {phase}: BE 비용 행이 하나가 아니다")
        be, rule_be = be[0], rule_be[0]
        if abs(be["p0_mean_bytes"] - rule_be["p0_mean_bytes"]) > 1e-6:
            raise ValueError(f"{scen} {phase}: 6-3과 6-5의 P0 바이트가 다르다")
        refx = be["reference_pct_vs_p0"]
        pts = {}
        if phase == "whole":
            gc = [g for g in s63["group_completion"] if g["scenario"] == scen][0]
            rgc = [g for g in s65["group_completion"] if g["scenario"] == scen and g["variant"] == PRIMARY_VARIANT][0]
            refy = {k: v / 1e3 for k, v in gc["reference_mean_us"].items()}
            pts["P0"] = {"x": 0.0, "y": refy["P0"]}
            for var in ("beguard", "original"):
                for pol in ("P1star", "P2"):
                    pts[f"{pol}|{var}"] = {"x": refx[f"{var}|{pol}"], "y": refy[f"{var}|{pol}"]}
            pts["Rule"] = {"x": rule_be["pct_vs_p0"], "y": rgc["mean_us"]["mean"] / 1e3}
            for algo, label in ALGOS:
                a = be["algos"][algo]["pct_vs_p0"]
                g = gc["algos"][algo]["mean_us"]
                pts[label] = {"x": a["mean"], "x_low": a["low"], "x_high": a["high"],
                              "y": g["mean"] / 1e3, "y_low": g["low"] / 1e3, "y_high": g["high"] / 1e3}
            y_def = "worst-STA 16000 B frame completion p95 over [1, 18) s (decision 73)"
            missing = ["AGILE-LOW", "AGILE-HIGH (no group-completion value in the 6-3 summary)"]
        else:
            ref = [r for r in s63["references"] if r["scenario"] == scen and r["phase"] == phase][0]
            refy = {k: v / 1e3 for k, v in ref["reference_mean_us"].items()}
            pts["P0"] = {"x": 0.0, "y": refy["P0"]}
            for var in ("beguard", "original"):
                row = [r for r in cap if r["variant"] == var and r["scenario"] == scen and r["phase"] == phase
                       and r["policy"] == "ALL" and r["algo"] == "dqn"][0]
                pts[f"P1star|{var}"] = {"x": refx[f"{var}|P1star"], "y": float(row["p1star_mean_us"]) / 1e3}
                pts[f"P2|{var}"] = {"x": refx[f"{var}|P2"], "y": float(row["p2_mean_us"]) / 1e3}
            for ag in ("AGILE-LOW", "AGILE-HIGH"):
                pts[ag] = {"x": refx[ag], "y": refy[ag]}
            pts["Rule"] = {"x": rule_be["pct_vs_p0"],
                           "y": mean(s65["rule_p95_us"][f"{PRIMARY_VARIANT}|{scen}|{phase}"]) / 1e3}
            for algo, label in ALGOS:
                a = be["algos"][algo]["pct_vs_p0"]
                pol = [p["name"] for p in s63["policies"] if p["algo"] == algo]
                per_policy = [mean(s63["rl_p95_us"][f"{n}|{scen}|{phase}"]) for n in pol]
                ci = t_interval(per_policy)
                pts[label] = {"x": a["mean"], "x_low": a["low"], "x_high": a["high"],
                              "y": ci["mean"] / 1e3, "y_low": ci["low"] / 1e3, "y_high": ci["high"] / 1e3}
                crow = [r for r in cap if r["variant"] == PRIMARY_VARIANT and r["scenario"] == scen
                        and r["phase"] == phase and r["policy"] == "ALL" and r["algo"] == algo][0]
                if abs(ci["mean"] - float(crow["rl_mean_us"])) > 1e-6:
                    raise ValueError(f"{scen} {phase} {label}: RL 평균이 capture.csv와 다르다")
            y_def = "segment worst VO STA p95 latency L"
            missing = []
        panels.append({"scenario": scen, "phase": phase, "points": pts, "y_definition": y_def,
                       "x_definition": "BE success bytes (STA + AP) relative to P0, ratio of means (decision 44/47)",
                       "not_available": missing})
    return {"figure": "fig_delay_be", "panels": panels,
            "sources": [source_entry(root, p63), source_entry(root, p65), source_entry(root, p_cap)],
            "intervals": "RL only: t df 9 over 10 training seeds, eval seeds 19-23 fixed; other points are "
                         "deterministic schedules on the same 5 eval seeds (means only)"}


# ======================================================================
# 그리기(matplotlib는 여기서만 import)
# ======================================================================
MM = 1 / 25.4
#: 원고 표기(결정 223 B7, GLOSSARY §18.1) — VO 프레임 크기 식별자, kB = 1,000 B.
SIZE_ID = {160: "160B", 1600: "1.6kB", 16000: "16kB"}
#: 원고 Fig 1–3(블록도, 타이밍도)과 같은 색 — 그 PNG에서 뽑은 값. P-EDCA 파랑 한 색, 검정, 중립 회색만 쓴다.
#: 흑백 인쇄에서도 계열이 갈리도록 색 말고 표식 모양, 표식 속(채움/비움), 선 종류를 함께 바꾼다
#: (저자 2026-11-26 "흑백 구분이 가능한 형태", "Fig 1, 2, 3이랑 통일되는 느낌"). 색만으로 구분되는 짝은 두지 않는다.
INK = "#000000"
INK2 = "#404040"
BLUE = "#054d9e"        # Fig 1–3의 P-EDCA 파랑
GREY_DARK = "#5a5a5a"   # Fig 1의 진한 회색
GREY = "#7f7f7f"
GREY_LINE = "#979797"   # Fig 2·3의 슬롯 경계 점선
GREY_FILL = "#e6e6e6"   # Fig 2·3의 Busy 채움
GREY_PALE = "#f5f5f5"   # Fig 2의 연한 상자 바탕
# 격자선: 인쇄에서 #e6e6e6이 거의 보이지 않아 회색은 유지하되 진하게(2026-12-15 저자 교정 "회색은 유지하되, 진하게").
GRID = "#a6a6a6"
AXIS = INK
SURFACE = "#ffffff"
#: 계열 표기 — DQN: 파랑 속 찬 원 + 실선, TabularQ: 검정 속 빈 네모 + 파선, Rule: 회색 속 찬 세모 + 점선.
#: 흑백에서는 진한 원(실선) / 흰 네모(파선) / 중간 회색 세모(점선)로 갈린다.
SERIES = {"DQN": BLUE, "TabularQ": INK, "Rule": GREY}
MARKERS = {"DQN": "o", "TabularQ": "s", "Rule": "^"}
HOLLOW = {"DQN": False, "TabularQ": True, "Rule": False}
LINESTYLES = {"DQN": "-", "TabularQ": (0, (3.2, 1.6)), "Rule": (0, (1.0, 1.4))}
#: 순차 색띠 — Fig 1–3 파랑으로 끝나는 한 색상 띠. 밝기가 한 방향으로만 줄어 흑백에서도 순서가 남는다.
SEQ_RAMP = ("#d9e5f4", "#b5cbe7", "#8fb0da", "#6893c9", "#3f74b6", "#1c5ca8", "#054d9e", "#043f84", "#03316a")
VO_COLOR = BLUE
BE_COLOR = INK
BOUNDARY_DASH = (0, (3.0, 2.0))


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams.update({
        # Fig 1–3의 Helvetica와 같은 꼴인 Arial — macOS Helvetica.ttc에는 화살표(→, ↓)가 없어 대체 글꼴이 섞인다.
        # 수식($S_{VO}$)도 같은 글꼴로.
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "mathtext.fontset": "custom", "mathtext.rm": "Arial", "mathtext.it": "Arial:italic",
        "mathtext.bf": "Arial:bold",
        "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
        "legend.fontsize": 6.5, "pdf.fonttype": 42, "ps.fonttype": 42, "axes.edgecolor": AXIS,
        "axes.linewidth": 0.6, "xtick.color": INK, "ytick.color": INK, "axes.labelcolor": INK,
        "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
        "hatch.linewidth": 0.5, "savefig.facecolor": SURFACE, "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE, "mathtext.default": "regular",
    })
    return matplotlib, plt


def _marker_kw(name: str, size: float = 4.2) -> dict:
    """계열 표식 — 속 찬 표식은 흰 테두리(겹침 구분), 속 빈 표식은 흰 속 + 계열색 테두리.
    세모는 같은 크기 값에서 원, 네모보다 작아 보이므로 1.2배로 맞춘다."""
    if MARKERS[name] == "^":
        size *= 1.2
    if HOLLOW[name]:
        return dict(marker=MARKERS[name], markersize=size, markerfacecolor=SURFACE, markeredgecolor=SERIES[name],
                    markeredgewidth=0.9)
    return dict(marker=MARKERS[name], markersize=size, markerfacecolor=SERIES[name], markeredgecolor=SURFACE,
                markeredgewidth=0.5)


def _series_handle(name: str, line: bool = True, size: float = 4.2):
    """범례 손잡이 — 표식과 선 종류를 함께 보여 흑백에서도 읽히게."""
    from matplotlib.lines import Line2D
    return Line2D([], [], color=SERIES[name], linestyle=LINESTYLES[name] if line else "none", linewidth=1.0,
                  label=name, **_marker_kw(name, size))


def _save(fig, out: Path, name: str, data: dict) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / f"{name}.pdf", out / f"{name}.png", out / f"{name}.json"]
    fig.savefig(paths[0])
    fig.savefig(paths[1], dpi=300)
    _write_json(paths[2], data)
    return paths


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=False) + "\n")


def _seq_cmap():
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("seq_blue", SEQ_RAMP)


def _text_on(rgba) -> str:
    """채움 위 글자색 — 상대 휘도로 흰색/거의 검정(palette.md 규칙)."""
    r, g, b = rgba[:3]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#ffffff" if lum < 0.30 else INK


def _clean_axes(ax, grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if grid_axis:
        ax.grid(True, axis=grid_axis, color=GRID, linewidth=0.5)
        ax.set_axisbelow(True)


GAIN_MAX = 50.0


def _tile(ax, x, y, gain, label, hatched, cmap, norm, outline=False, w=1.0, h=1.0, fs=6.3, label_dy=0.0):
    from matplotlib.patches import Rectangle
    face = cmap(norm(gain))
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor=face, edgecolor=SURFACE, linewidth=1.2, zorder=1))
    if hatched:
        # 빗금은 칸 밝기에 맞춰 흰색/검정 — 진한 칸에서도 흑백 인쇄에서 보이게(Fig 3의 빗금 칸과 같은 "////").
        hatch_ink = (1, 1, 1, 0.75) if _text_on(face) == "#ffffff" else (0, 0, 0, 0.55)
        ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor="none", edgecolor=hatch_ink,
                               hatch="////", linewidth=0, zorder=2))
    if outline:
        ax.add_patch(Rectangle((x - w / 2 + 0.04, y - h / 2 + 0.06), w - 0.08, h - 0.12, facecolor="none",
                               edgecolor=INK, linewidth=1.1, zorder=3))
    # 글자는 굵은 검정 + 뒤에 흰 바탕 — 칸 색, 빗금, 흑백 인쇄와 무관하게 대비가 같다(저자 2026-11-26 "조건 박스 안의
    # 글자가 더 잘 보이게 … Bold체나, 별도 글자 뒤 컬러 지정"). 바탕 둘레로 칸 색과 빗금은 그대로 보인다.
    bbox = dict(boxstyle="round,pad=0.18,rounding_size=0.12", facecolor=SURFACE, edgecolor="none", alpha=0.92)
    ax.text(x, y + label_dy, f"{label}\n{gain:+.1f}%", ha="center", va="center", fontsize=fs, fontweight="bold", color=INK,
            zorder=4, linespacing=1.1, bbox=bbox)


def _cell_label(sel: dict) -> str:
    """칸 글자: 최선 항목, 2위와 가를 수 없으면 "최선 ≈ 2위"(빗금과 같은 뜻을 글자로도 — 회색조 인쇄 대비)."""
    return sel["best_label"] if not sel["hatched"] else f"{sel['best_label']} ≈ {sel['runner_up_label']}"


def draw_fig4(data: dict, out: Path, compact: bool = False) -> list[Path]:
    if compact:
        return draw_fig4_compact(data, out)
    matplotlib, plt = _mpl()
    from matplotlib.colors import Normalize
    from matplotlib.patches import Patch, Rectangle
    cmap, norm = _seq_cmap(), Normalize(0.0, GAIN_MAX)
    fig = plt.figure(figsize=(190 * MM, 150 * MM))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.32, 1.0], hspace=0.50, left=0.135, right=0.90, top=0.95, bottom=0.07)
    # (a) 열 = VO 수, 행 = (MSDU, 총 STA). 총 STA 16을 위 세 행에, 160 B의 작은 BSS를 아래 세 행에.
    ax = fig.add_subplot(gs[0])
    cols = [1, 2, 3, 4, 8, 12, 16]
    rows = [(16000, 16), (1600, 16), (160, 16), (160, 12), (160, 8), (160, 4)]
    for c in data["a"]["cells"]:
        x = cols.index(c["num_vo"])
        y = len(rows) - 1 - rows.index((c["msdu_bytes"], c["num_sta"]))
        # (a)는 18셀 모두 1위와 2위가 구별되지 않아 빗금이 정보를 주지 않는다 — 빗금 없이 "A ≈ B" 글자만 두고
        # 캡션에 적는다(저자 2026-11-25 "(a) 빗금 빼고"). JSON의 hatched 값(통계 판정)은 그대로 남긴다.
        # "all VO" 칸은 모서리 표시와 겹치지 않게 칸 글자를 조금 내린다
        _tile(ax, x, y, c["gain_vs_default_pct"], _cell_label(c), False, cmap, norm, outline=c["vo_25pct"],
              label_dy=-0.1 if c["all_vo"] else 0.0)
        if c["all_vo"]:
            # 칸 글자와 같은 굵은 검정 + 흰 바탕(저자 2026-11-26 "all VO 표시도 굵게, 잘 보이게")
            ax.text(x + 0.45, y + 0.42, "all VO", ha="right", va="top", fontsize=5.6, fontweight="bold", color=INK,
                    zorder=5, bbox=dict(boxstyle="round,pad=0.15,rounding_size=0.1", facecolor=SURFACE,
                                        edgecolor="none", alpha=0.92))
    for x in range(len(cols)):
        for y in range(len(rows)):
            if not any(cols.index(c["num_vo"]) == x and len(rows) - 1 - rows.index((c["msdu_bytes"], c["num_sta"])) == y
                       for c in data["a"]["cells"]):
                ax.add_patch(Rectangle((x - 0.5, y - 0.5), 1, 1, facecolor=GREY_PALE, edgecolor=SURFACE,
                                       linewidth=1.2, zorder=0))
    ax.set_xlim(-0.5, len(cols) - 0.5)
    ax.set_ylim(-0.5, len(rows) - 0.5)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([str(c) for c in cols])
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{SIZE_ID[m]}, {n} STAs" for m, n in reversed(rows)])
    ax.axhline(2.5, color=INK, linewidth=0.7, linestyle=BOUNDARY_DASH)
    ax.set_xlabel("Number of VO STAs (P-EDCA capable)")
    ax.set_ylabel("VO frame size, total STAs")
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_title("(a) Default re-evaluation: best of 8 fixed candidates per condition (re-measurement set)",
                 loc="left", fontsize=7.5, color=INK)
    # (b) 두 3 × 3 격자: 행 = 조성, 열 = 크기·투입 방식.
    sub = gs[1].subgridspec(1, 2, wspace=0.08)
    comps = [("vo4_be12", "VO4-BE12"), ("vo12_be12", "VO12-BE12"), ("vo12_be0", "VO12-BE0")]
    arrs = [(160, "native", "160B"), (16000, "burst", "16kB\nburst"), (16000, "spread", "16kB\nspread")]
    titles = {"beguard": "(b1) BE-protected selection (BE5 loss vs. BE3 pair ≤ 10%)", "delay": "(b2) Delay-only selection"}
    for k, crit in enumerate(("beguard", "delay")):
        bx = fig.add_subplot(sub[k])
        for row in data["b"]["conditions"]:
            x = [(m, a) for m, a, _ in arrs].index((row["msdu_bytes"], row["arrival"]))
            y = len(comps) - 1 - [c for c, _ in comps].index(row["composition"])
            sel = row[crit]
            _tile(bx, x, y, sel["gain_vs_default_pct"], _cell_label(sel), sel["hatched"], cmap, norm)
        bx.set_xlim(-0.5, 2.5)
        bx.set_ylim(-0.5, 2.5)
        bx.set_xticks(range(3))
        bx.set_xticklabels([t for _, _, t in arrs])
        bx.set_yticks(range(3))
        bx.set_yticklabels([t for _, t in reversed(comps)] if k == 0 else [])
        bx.tick_params(length=0)
        for side in bx.spines.values():
            side.set_visible(False)
        bx.set_title(titles[crit], loc="left", fontsize=7.5, color=INK)
    top_b = bx.get_position().y1
    fig.text(0.135, top_b + 0.045, "(b) Static conditions: best of the 13-item action menu (selection set)",
             fontsize=7.5, color=INK, ha="left")
    # 색 막대와 범례
    cax = fig.add_axes([0.925, 0.40, 0.013, 0.52])
    from matplotlib.cm import ScalarMappable
    cb = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=cax)
    cb.set_label("Gain of the best item over default A0 (%)", fontsize=6.5)
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=6, length=2)
    handles = [Patch(facecolor=SEQ_RAMP[0], edgecolor=(0, 0, 0, 0.55), hatch="////", linewidth=0,
                     label="(b) Best not distinguishable from runner-up (paired 95% CI includes 0); 'A ≈ B' in all (a) conditions"),
               Patch(facecolor="none", edgecolor=INK, linewidth=1.1, label="VO 25% condition")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.135, 0.0), ncol=2, frameon=False, fontsize=6.3,
               handlelength=1.6, handleheight=1.0, columnspacing=1.5)
    return _save(fig, out, "fig4_best_map", data)


def draw_scenarios(data: dict, out: Path) -> list[Path]:
    matplotlib, plt = _mpl()
    fig, axes = plt.subplots(2, 1, figsize=(90 * MM, 80 * MM), sharex=True)
    fig.subplots_adjust(left=0.13, right=0.97, top=0.87, bottom=0.17, hspace=0.45)
    T = data["episode_s"]
    for ax, name in zip(axes, ("S3a", "S3b")):
        sc = data["scenarios"][name]
        segs = sc["segments"]
        ax.axvspan(0, data["warmup_s"], color=GREY_FILL, zorder=0, linewidth=0)
        for s in segs[1:]:
            ax.axvline(s["start_s"], color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
        # VO = 파랑 실선 + 속 찬 원, BE = 검정 파선 + 속 빈 네모 — 흑백에서는 선 종류와 표식 속으로 갈린다.
        styles = {"num_vo": dict(color=VO_COLOR, linestyle="-", linewidth=1.6, mk="o", hollow=False),
                  "num_be": dict(color=BE_COLOR, linestyle=(0, (3.2, 1.6)), linewidth=1.2, mk="s", hollow=True)}
        for key in ("num_vo", "num_be"):
            st = styles[key]
            # 두 수가 같은 구간은 선이 겹쳐 하나가 가려지므로 그림에서만 ±0.25 띄운다(값 표기는 그대로).
            nudge = {"num_vo": 0.25, "num_be": -0.25}[key]
            xs, ys = [], []
            for s in segs:
                y = s[key] + (nudge if s["num_vo"] == s["num_be"] else 0.0)
                xs += [s["start_s"], s["end_s"]]
                ys += [y, y]
            ax.plot(xs, ys, color=st["color"], linewidth=st["linewidth"], linestyle=st["linestyle"],
                    solid_capstyle="butt", dash_capstyle="butt", zorder=3)
            # 구간 가운데 표식 + 직접 값 표기
            mkw = (dict(markerfacecolor=SURFACE, markeredgecolor=st["color"], markeredgewidth=0.9) if st["hollow"]
                   else dict(markerfacecolor=st["color"], markeredgecolor=SURFACE, markeredgewidth=0.6))
            for s in segs:
                # VO 표식은 구간 가운데보다 0.6 s 왼쪽, BE는 오른쪽 — 두 수가 같은 구간에서 표식이 서로 가리지 않게.
                xm = (s["start_s"] + s["end_s"]) / 2 + {"num_vo": -0.6, "num_be": 0.6}[key]
                ax.plot([xm], [s[key] + (nudge if s["num_vo"] == s["num_be"] else 0.0)], marker=st["mk"],
                        markersize=3.8, linestyle="none", zorder=4, **mkw)
        for s in segs:
            xm = (s["start_s"] + s["end_s"]) / 2
            same = s["num_vo"] == s["num_be"]
            xl = s["kpi_start_s"] + 0.3
            ax.text(xl, s["num_vo"] + (1.0 if same else 0.9), f"VO {s['num_vo']}" + (f" = BE {s['num_be']}" if same else ""),
                    fontsize=5.8, color=INK2, va="bottom", ha="left")
            if not same:
                ax.text(xl, s["num_be"] + 0.9, f"BE {s['num_be']}", fontsize=5.8, color=INK2,
                        va="bottom", ha="left")
        # 결정 시각(0.5 s마다, warm-up 끝부터) — 아래 눈금
        ax.plot(data["decision_times_s"], [-1.9] * len(data["decision_times_s"]), linestyle="none", marker="|",
                markersize=3.0, color=INK, markeredgewidth=0.6, clip_on=False, zorder=3)
        ax.set_ylim(-2.6, 15.5)
        ax.set_yticks([0, 4, 8, 12])
        ax.set_xlim(0, T)
        ax.set_ylabel("Active STAs")
        title = "$S_{VO}$: VO density changes" if name == "S3a" else "$S_{BE}$: BE load changes"
        ax.set_title(title, loc="left", fontsize=7, color=INK)
        _clean_axes(ax, "y")
        ax.text(data["warmup_s"] / 2, 8.0, "warm-up", fontsize=5.6, color=INK2, ha="center", va="center",
                rotation=90)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=VO_COLOR, linestyle="-", linewidth=1.6, marker="o", markersize=3.8,
                      markerfacecolor=VO_COLOR, markeredgecolor=SURFACE, markeredgewidth=0.6, label="VO STAs"),
               Line2D([], [], color=BE_COLOR, linestyle=(0, (3.2, 1.6)), linewidth=1.2, marker="s", markersize=3.8,
                      markerfacecolor=SURFACE, markeredgecolor=BE_COLOR, markeredgewidth=0.9, label="BE STAs")]
    fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.97, 1.0), ncol=2,
               frameon=False, fontsize=6.2, handlelength=2.6)
    axes[1].set_xticks([0, 1, 6, 12, 18])
    axes[1].set_xlabel("Time (s)")
    fig.text(0.97, 0.015, f"| decision instants (every {data['decision_period_s'] * 1e3:.0f} ms)",
                 fontsize=5.6, color=INK2, ha="right", va="bottom")
    return _save(fig, out, "fig_scenarios", data)


def _segment_label(seg: dict, two_lines=True) -> str:
    vo, be = seg["phase"].split("-")[1:]
    t0 = {"p1": "1–6 s", "p2": "6–12 s", "p3": "12–18 s"}[seg["phase"].split("-")[0]]
    sep = "\n" if two_lines else " "
    return f"VO{vo[2:]}-BE{be[2:]}{sep}({t0})"


def draw_capture(data: dict, out: Path, compact: bool = False) -> list[Path]:
    if compact:
        return draw_capture_compact(data, out)
    matplotlib, plt = _mpl()
    fig = plt.figure(figsize=(190 * MM, 72 * MM))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.2, 1.75], wspace=0.2, left=0.09, right=0.99, top=0.88, bottom=0.30)
    series = ("DQN", "TabularQ", "Rule")
    offs = {"DQN": -0.22, "TabularQ": 0.0, "Rule": 0.22}
    segs = data["segments"]
    ratio_segs = [s for s in segs if s["kind"] == "ratio"]
    # (a) 포착률
    ax = fig.add_subplot(gs[0])
    ax.axhline(0, color=INK, linewidth=0.6, zorder=1)
    ax.axhline(100, color=INK, linewidth=0.6, zorder=1)
    for i, seg in enumerate(ratio_segs):
        for name in series:
            c = seg["series"][name]["capture_pct"]
            x = i + offs[name]
            ax.errorbar([x], [c["mean"]], yerr=[[c["mean"] - c["low"]], [c["high"] - c["mean"]]], fmt="none",
                        ecolor=SERIES[name], elinewidth=1.0, capsize=1.8, capthick=0.8, zorder=3)
            ax.plot([x], [c["mean"]], linestyle="none", zorder=4, **_marker_kw(name, 4.4))
            if c["mean"] > 100:
                ax.text(x + 0.05, c["high"] + 6, "†", fontsize=7, color=INK, ha="center", va="bottom")
    ax.set_xticks(range(len(ratio_segs)))
    ax.set_xticklabels([_segment_label(s) + f"\nP1*−P2 {s['denominator_ms']:.2f} ms" for s in ratio_segs],
                       fontsize=6.2)
    ax.set_xlim(-0.55, len(ratio_segs) - 0.45)
    ax.set_ylim(-330, 215)
    ax.set_yticks([-300, -200, -100, 0, 100, 200])
    ax.set_yticklabels(["−300", "−200", "−100", "0 = P1*", "100 = P2", "200"])
    ax.set_ylabel("Capture rate (%), higher is better")
    ax.set_title("(a) Capture rate, $S_{VO}$ (gate met in all segments)", loc="left",
                 fontsize=7.2, color=INK)
    _clean_axes(ax, "y")
    # (b) RL − P2 ms, 여섯 구간
    bx = fig.add_subplot(gs[1])
    bx.axhline(0, color=INK, linewidth=0.6, zorder=1)
    for i, seg in enumerate(segs):
        for name in series:
            d = seg["series"][name]["minus_p2_ms"]
            x = i + offs[name]
            if "note" in d:
                bx.plot([x], [0], linestyle="none", zorder=4, **_marker_kw(name, 4.4))
                continue
            bx.errorbar([x], [d["mean"]], yerr=[[d["mean"] - d["low"]], [d["high"] - d["mean"]]], fmt="none",
                        ecolor=SERIES[name], elinewidth=1.0, capsize=1.8, capthick=0.8, zorder=3)
            bx.plot([x], [d["mean"]], linestyle="none", zorder=4, **_marker_kw(name, 4.4))
    bx.axvline(2.5, color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH)
    bx.set_xticks(range(len(segs)))
    bx.set_xticklabels([_segment_label(s) for s in segs])
    bx.set_xlim(-0.55, len(segs) - 0.45)
    bx.set_ylim(-1.5, 13.5)
    bx.text(0.0, 13.3, "$S_{VO}$", fontsize=6.5, color=INK, ha="center", va="top")
    bx.text(4.0, 13.3, "$S_{BE}$: P1* = P2 = OFF, no capture rate", fontsize=6.5, color=INK, ha="center",
            va="top")
    bx.text(4.0, 11.9, "Rule = P2 in all three segments", fontsize=5.6, color=INK2,
            ha="center", va="top")
    bx.set_ylabel("$L_X - L_{P2}$ (ms), lower is better")
    bx.set_title("(b) Latency gap to the interval oracle P2, all six segments", loc="left", fontsize=7.2, color=INK)
    _clean_axes(bx, "y")
    fig.legend(handles=[_series_handle(n, line=False, size=4.4) for n in series], loc="lower center",
               bbox_to_anchor=(0.5, 0.045), ncol=3, frameon=False, fontsize=6.5, handletextpad=0.4, columnspacing=1.6)
    fig.text(0.5, 0.01, "Bars: 95% CI.  † above 100%.", fontsize=5.6, color=INK2, ha="center")
    return _save(fig, out, "fig_capture", data)


#: 지연–BE 평면 점 표기: (이름, 표식, 채움색, 테두리색, 속 비움 여부)
#: 기준점(P0, 오라클, AGILE)은 진한 회색, RL은 계열 표기(DQN 파랑 속 찬 원, TabularQ 검정 속 빈 네모), Rule은 회색 세모.
#: 모든 점에 이름을 직접 적으므로 흑백에서도 식별은 글자가 맡고, 표식은 보조다.
POINT_STYLE = {
    "P0": ("P0 (default A0)", "o", GREY_DARK, None),
    "P1star|beguard": ("P1*", "s", GREY_DARK, None),
    "P2|beguard": ("P2", "D", GREY_DARK, None),
    "P1star|original": ("P1* (delay-only)", "s", "none", GREY_DARK),
    "P2|original": ("P2 (delay-only)", "D", "none", GREY_DARK),
    "AGILE-LOW": ("AGILE-LOW", "X", GREY_DARK, None),
    "AGILE-HIGH": ("AGILE-HIGH", "X", "none", GREY_DARK),
    "Rule": ("Rule", "^", SERIES["Rule"], None),
    "TabularQ": ("TabularQ", "s", SURFACE, SERIES["TabularQ"]),
    "DQN": ("DQN", "o", SERIES["DQN"], None),
}
#: 패널별 글자 위치(점 기준 오프셋, pt) — 겹침을 눈으로 확인하고 정한 값.
LABEL_OFFSETS = {
    "p1-vo4-be12": {"P0": (-4, 5, "right"), "P1star|beguard": (5, 2, "left"), "P2|beguard": (6, 4, "left"),
                    "P1star|original": (-4, 8, "right"), "P2|original": (0, -9, "center"), "AGILE-LOW": (5, -8, "left"),
                    "AGILE-HIGH": (-5, 2, "right"), "Rule": (5, -7, "left"), "TabularQ": (5, 5, "left"),
                    "DQN": (-9, 6, "right")},
    "p3-vo4-be12": {"P0": (-4, 5, "right"), "P1star|beguard": (5, 2, "left"), "P2|beguard": (-6, 5, "right"),
                    "P1star|original": (5, -8, "left"), "P2|original": (0, -9, "center"), "AGILE-LOW": (5, 6, "left"),
                    "AGILE-HIGH": (-5, 2, "right"), "Rule": (5, 2, "left"), "TabularQ": (-9, 10, "right"),
                    "DQN": (-5, -9, "right")},
    "whole": {"P0": (3, -12, "right"), "P1star|beguard": (5, 2, "left"), "P2|beguard": (5, -7, "left"),
              "P1star|original": (-5, -6, "right"), "P2|original": (0, -9, "center"), "Rule": (5, 3, "left"),
              "TabularQ": (5, 5, "left"), "DQN": (-5, 4, "right")},
}


def draw_delay_be(data: dict, out: Path, compact: bool = False) -> list[Path]:
    if compact:
        return draw_delay_be_compact(data, out)
    matplotlib, plt = _mpl()
    fig, axes = plt.subplots(1, 3, figsize=(190 * MM, 76 * MM))
    fig.subplots_adjust(left=0.065, right=0.99, top=0.86, bottom=0.19, wspace=0.3)
    titles = {"p1-vo4-be12": "(a) $S_{VO}$, first low-density segment (1–6 s)",
              "p3-vo4-be12": "(b) $S_{VO}$, last low-density segment (12–18 s)",
              "whole": "(c) $S_{VO}$, whole measurement (1–18 s)"}
    for ax, panel in zip(axes, data["panels"]):
        pts = panel["points"]
        offs = LABEL_OFFSETS[panel["phase"]]
        same_rule_p2 = (abs(pts["Rule"]["x"] - pts["P2|beguard"]["x"]) < 1e-9
                        and abs(pts["Rule"]["y"] - pts["P2|beguard"]["y"]) < 1e-9)
        for key, p in pts.items():
            label, mk, face, edge = POINT_STYLE[key]
            color = edge if edge else face   # 오차 막대 색 — 속 빈 표식은 테두리 색
            kw = dict(marker=mk, markersize=5.2 if key in SERIES else 4.4, linestyle="none", zorder=4,
                      markerfacecolor=face, markeredgecolor=edge if edge else SURFACE,
                      markeredgewidth=1.0 if edge else 0.6)
            if "x_low" in p:
                ax.errorbar([p["x"]], [p["y"]], xerr=[[p["x"] - p["x_low"]], [p["x_high"] - p["x"]]],
                            yerr=[[p["y"] - p["y_low"]], [p["y_high"] - p["y"]]], fmt="none", ecolor=color,
                            elinewidth=0.9, capsize=1.6, capthick=0.7, zorder=3)
            if key == "Rule" and same_rule_p2:
                kw["markersize"] = 7.0
                kw["zorder"] = 2
            ax.plot([p["x"]], [p["y"]], **kw)
            if key == "Rule" and same_rule_p2:
                continue
            text = label
            if key == "P0" and panel["phase"] == "whole":
                text = "P0\n(default A0)"  # (c)에서 한 줄이면 TabularQ 세로 막대와 겹친다
            if key == "P2|beguard" and same_rule_p2:
                text = "P2 = Rule"
            dx, dy, ha = offs[key]
            ax.annotate(text, (p["x"], p["y"]), xytext=(dx, dy), textcoords="offset points", fontsize=5.8,
                        color=INK, ha=ha, va="center", zorder=5)
        ax.set_title(titles[panel["phase"]], loc="left", fontsize=7, color=INK)
        ax.set_xlabel("BE success bytes vs P0 (%)  →  less BE loss")
        if panel["phase"] == "whole":
            ax.set_ylabel("16kB frame completion p95 (ms)  ↓ better")
        else:
            ax.set_ylabel("Worst VO STA p95 latency $L$ (ms)  ↓ better")
        ax.axvline(0, color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
        _clean_axes(ax, "both")
        xs = [p["x"] for p in pts.values()] + [p.get("x_low", p["x"]) for p in pts.values()]
        ys = [p["y"] for p in pts.values()] + [p.get("y_low", p["y"]) for p in pts.values()] + \
             [p.get("y_high", p["y"]) for p in pts.values()]
        ax.set_xlim(min(xs) - (10 if panel["phase"] == "whole" else 7), max(max(xs) + 4, 3))
        pad = (max(ys) - min(ys)) * 0.12
        ax.set_ylim(min(ys) - pad, max(ys) + pad)
    fig.text(0.065, 0.03, "Filled grey: BE-protected P1*, P2; hollow grey: delay-only selection. "
             "Bars: 95% CI (RL).", fontsize=5.6, color=INK2, ha="left")
    return _save(fig, out, "fig_delay_be", data)


# ======================================================================
# 부록 — 전환 경계 시각별 행동(끔 비율) + 오라클·규칙 일정
# ======================================================================
RL_POLICY_PREFIX = {"TabQ": "TabularQ", "DQN": "DQN"}
TRAIN_SEEDS = tuple(range(1, 11))
EVAL_SEEDS = (19, 20, 21, 22, 23)
#: 경계 표에 남길 결정 시각(s) — 두 S_VO 경계 직후.
BOUNDARY_TIMES = {"vo4_to_vo12": (5.5, 6.0, 6.5, 7.0, 7.5), "vo12_to_vo4": (11.5, 12.0, 12.5, 13.0, 13.5)}
BOOT_REPS = 10000
BOOT_SEED = 20261125


def _decisions(path: Path) -> list[tuple[float, str, bool]]:
    """평가·일정 기록의 `result.decisions`에서 (결정 시각 s, 항목 이름, 끔 여부)."""
    rows = json.loads(Path(path).read_text())["result"]["decisions"]
    out = []
    for r in rows:
        if r["item"] is None or r["off"] is None:
            raise ValueError(f"{path}: 항목 없는 결정 {r['start_us']}")
        if bool(r["off"]) != (r["label"] == OFF_ITEM):
            raise ValueError(f"{path}: off 표시와 항목 {r['label']}가 어긋난다")
        out.append((r["start_us"] / 1e6, r["item"], bool(r["off"])))
    return out


def boot_fraction_ci(per_policy: list[list[float]], reps: int = BOOT_REPS, seed: int = BOOT_SEED) -> list[tuple]:
    """정책 단위 부트스트랩 — 정책(행)을 복원 추출하고 같은 추출을 모든 시각(열)에 쓴다. 정책 안의 평가 seed 결정은
    독립 표본으로 치지 않는다(정책별 비율을 한 값으로). 반환 시각마다 (2.5 %, 97.5 %) 분위수. 평가 seed는 고정 조건."""
    import random
    rng = random.Random(seed)
    n = len(per_policy)
    t = len(per_policy[0])
    sums = [[0.0] * reps for _ in range(t)]
    for b in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        for j in range(t):
            sums[j][b] = sum(per_policy[i][j] for i in idx) / n
    out = []
    for j in range(t):
        s = sorted(sums[j])
        out.append((s[int(0.025 * reps)], s[int(0.975 * reps) - 1]))
    return out


def extract_boundary(root: Path, reps: int = BOOT_REPS) -> dict:
    """6-3 평가 기록(정책 10 × 평가 seed 5, 알고리즘마다)의 결정 시각별 끔 비율과 6-4·6-5의 일정(BE 보호 판)."""
    root = Path(root)
    d63, d64, d65 = root / DIR_6_3 / "tasks", root / DIR_6_4 / "tasks", root / DIR_6_5 / "tasks"
    sources, scen_out = [], {}
    for scen in ("S3a", "S3b"):
        times = None
        algos = {}
        for prefix, label in RL_POLICY_PREFIX.items():
            per_policy, counts, items_at = [], None, {}
            for ts in TRAIN_SEEDS:
                frac = None
                for es in EVAL_SEEDS:
                    path = d63 / f"eval-{prefix}-s{ts}-{scen}-s{es}.json"
                    dec = _decisions(path)
                    sources.append(source_entry(root, path))
                    tt = [d[0] for d in dec]
                    if times is None:
                        times = tt
                    if tt != times:
                        raise ValueError(f"{path}: 결정 시각이 다른 기록과 다르다")
                    if counts is None:
                        counts = [0] * len(times)
                    frac = [0.0] * len(times) if frac is None else frac
                    for j, (t, item, off) in enumerate(dec):
                        counts[j] += off
                        frac[j] += off / len(EVAL_SEEDS)
                        items_at.setdefault(t, {}).setdefault(item, 0)
                        items_at[t][item] += 1
                per_policy.append(frac)
            n = len(TRAIN_SEEDS) * len(EVAL_SEEDS)
            ci = boot_fraction_ci(per_policy, reps=reps)
            algos[label] = {
                "n_per_time": n, "off_count": counts, "off_pct": [100.0 * c / n for c in counts],
                "ci_low_pct": [100.0 * a for a, _ in ci], "ci_high_pct": [100.0 * b for _, b in ci],
                "per_policy_off_frac": per_policy,
                "items_at": {f"{t:.1f}": dict(sorted(v.items(), key=lambda kv: (-kv[1], kv[0])))
                             for t, v in items_at.items()},
            }
        refs = {}
        rule_paths = [d65 / f"rule-beguard-{scen}-s{es}.json" for es in EVAL_SEEDS]
        lag_specs = {"P2": None, "P2 delayed 0.5 s": "d500ms", "P2 delayed 1.0 s": "d1000ms"}
        ref_paths = {"Rule": rule_paths}
        if scen == "S3a":
            for name, tag in lag_specs.items():
                if tag is None:
                    ref_paths[name] = [d64 / "gate-P2lag0-beguard-S3a-s19.json"]
                else:
                    ref_paths[name] = [d64 / f"lag-beguard-{tag}-S3a-s{es}.json" for es in EVAL_SEEDS]
        for name, paths in ref_paths.items():
            seqs = []
            for path in paths:
                dec = _decisions(path)
                sources.append(source_entry(root, path))
                if [d[0] for d in dec] != times:
                    raise ValueError(f"{path}: 결정 시각이 평가 기록과 다르다")
                seqs.append([(d[1], d[2]) for d in dec])
            if any(s != seqs[0] for s in seqs[1:]):
                raise ValueError(f"{scen} {name}: 일정이 평가 seed마다 다르다")
            refs[name] = {"item": [x[0] for x in seqs[0]], "off": [x[1] for x in seqs[0]], "records": len(paths)}
        if scen == "S3b":
            # S_BE의 P2는 세 구간 모두 OFF이고 규칙 실행 기록이 P2 기록과 같다(6-5 요약 보고) — 규칙 일정으로 확인.
            if not all(refs["Rule"]["off"]):
                raise ValueError("S3b 규칙 일정이 내내 끔이 아니다")
            refs["P2"] = dict(refs["Rule"], note="P2 = OFF in all segments; rule records identical to P2")
        scen_out[scen] = {"decision_times_s": times, "algos": algos, "references": refs}
    # 경계 표와 핵심 시각
    s = scen_out["S3a"]
    tix = {round(t, 1): j for j, t in enumerate(s["decision_times_s"])}
    boundary = {}
    for key, ts in BOUNDARY_TIMES.items():
        rows = []
        for t in ts:
            j = tix[t]
            row = {"time_s": t, "references": {k: v["item"][j] for k, v in s["references"].items()}}
            for label, a in s["algos"].items():
                top = list(a["items_at"][f"{t:.1f}"].items())[:4]
                row[label] = {"off": f"{a['off_count'][j]}/{a['n_per_time']}", "top_items": top}
            rows.append(row)
        boundary[key] = rows
    key_times = {}
    for label, a in s["algos"].items():
        n = a["n_per_time"]
        first_off = next((t for t, c in zip(s["decision_times_s"], a["off_count"]) if t >= 6.0 and c * 2 > n), None)
        first_on = next((t for t, c in zip(s["decision_times_s"], a["off_count"]) if t >= 12.0 and c * 2 < n), None)
        key_times[label] = {"vo4_to_vo12_first_off_majority_s": first_off, "vo12_to_vo4_first_on_majority_s": first_on}
    for name, r in s["references"].items():
        tt = s["decision_times_s"]
        key_times[name] = {
            "vo4_to_vo12_first_off_majority_s": next((t for t, o in zip(tt, r["off"]) if t >= 6.0 and o), None),
            "vo12_to_vo4_first_on_majority_s": next((t for t, o in zip(tt, r["off"]) if t >= 12.0 and not o), None)}
    uniq = sorted({(x["path"], x["sha256"]) for x in sources})
    return {"figure": "fig_boundary_actions", "variant": PRIMARY_VARIANT, "scenarios": scen_out,
            "boundary_table_S3a": boundary, "key_times_S3a": key_times,
            "sources": [{"path": p, "sha256": h} for p, h in uniq],
            "interval": f"policy-level bootstrap ({reps} reps, seed {BOOT_SEED}): resample the 10 policies, each "
                        "policy's OFF fraction over eval seeds 19-23 as one value; eval seeds fixed",
            "note": "decision at t holds [t, t+0.5 s); its observation window is [t-1, t) s"}


def draw_boundary(data: dict, out: Path, compact: bool = False) -> list[Path]:
    if compact:
        return (draw_boundary_compact(data, out, one_column=False)
                + draw_boundary_compact(data, out, one_column=True))
    matplotlib, plt = _mpl()
    from matplotlib.patches import Rectangle
    fig = plt.figure(figsize=(190 * MM, 112 * MM))
    gs = fig.add_gridspec(5, 1, height_ratios=[3.0, 0.95, 0.42, 1.6, 0.42], hspace=0.16, left=0.13, right=0.985,
                          top=0.93, bottom=0.12)
    rows = {"S3a": (0, 1), "S3b": (3, 4)}
    titles = {"S3a": "(a) $S_{VO}$: VO4-BE12 → VO12-BE12 → VO4-BE12", "S3b": "(b) $S_{BE}$: VO12-BE12 → VO12-BE0 → VO12-BE12"}
    lane_names = {"S3a": ["P2", "P2 delayed 0.5 s", "Rule"], "S3b": ["P2"]}
    lane_text = {"P2": "Oracle P2", "P2 delayed 0.5 s": "P2 delayed 0.5 s", "Rule": "Rule"}
    offs = {"DQN": -0.06, "TabularQ": 0.06}
    for k, scen in enumerate(("S3a", "S3b")):
        sd = data["scenarios"][scen]
        tt = sd["decision_times_s"]
        ax = fig.add_subplot(gs[rows[scen][0]])
        lx = fig.add_subplot(gs[rows[scen][1]], sharex=ax)
        for a in (ax, lx):
            for b in (6.0, 12.0):
                a.axvline(b, color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
            if scen == "S3a":
                for b in (6.0, 12.0):
                    # 관측 창(직전 1 s)에 앞 구간이 남는 두 결정 T, T + 0.5 s가 다스리는 [T, T + 1 s)
                    a.axvspan(b, b + 1.0, color=GREY_FILL, linewidth=0, zorder=0)
        for label in ("DQN", "TabularQ"):
            a = sd["algos"][label]
            # 결정 t는 [t, t + 0.5 s)를 다스린다 — 점을 그 가운데(t + 0.25 s)에 두어 아래 일정 막대와 맞춘다
            xs = [t + 0.25 + offs[label] for t in tt]
            ax.plot(xs, a["off_pct"], color=SERIES[label], linewidth=1.0, linestyle=LINESTYLES[label],
                    dash_capstyle="butt", zorder=3)
            ax.errorbar(xs, a["off_pct"], yerr=[[m - lo for m, lo in zip(a["off_pct"], a["ci_low_pct"])],
                                                [hi - m for m, hi in zip(a["off_pct"], a["ci_high_pct"])]],
                        fmt="none", ecolor=SERIES[label], elinewidth=0.6, capsize=0, zorder=4)
            ax.plot(xs, a["off_pct"], linestyle="none", zorder=5, **_marker_kw(label, 3.4))
        ax.set_ylim(-5, 105)
        ax.set_yticks([0, 50, 100] if scen == "S3a" else [0, 50, 100])
        ax.set_ylabel("Decisions\nchoosing OFF (%)")
        ax.set_title(titles[scen], loc="left", fontsize=7, color=INK)
        _clean_axes(ax, "y")
        plt.setp(ax.get_xticklabels(), visible=False)
        # 일정 줄: 끔 = 굵은 진회색 막대, P-EDCA 켬 = 가는 파랑 줄(Fig 1–3에서 파랑 = P-EDCA). 흑백에서는 굵기로 갈린다.
        # 결정 t는 [t, t + 0.5 s)를 다스린다.
        names = lane_names[scen]
        for i, name in enumerate(names):
            ref = sd["references"][name]
            y = len(names) - 1 - i
            for t, off in zip(tt, ref["off"]):
                if off:
                    lx.add_patch(Rectangle((t, y - 0.32), 0.5, 0.64, facecolor=GREY_DARK, edgecolor="none", zorder=2))
                else:
                    lx.add_patch(Rectangle((t, y - 0.06), 0.5, 0.12, facecolor=BLUE, edgecolor="none", zorder=2))
        lx.set_ylim(-0.6, len(names) - 0.4)
        lx.set_yticks(range(len(names)))
        label_names = [lane_text[n] for n in reversed(names)]
        if scen == "S3b":
            label_names = ["Oracle P2 = Rule"]
        lx.set_yticklabels(label_names, fontsize=6)
        lx.tick_params(axis="y", length=0)
        for side in ("top", "right", "left"):
            lx.spines[side].set_visible(False)
        lx.set_xlim(0.6, 18.1)
        if k == 0:
            plt.setp(lx.get_xticklabels(), visible=False)
        else:
            lx.set_xticks([1, 3, 6, 9, 12, 15, 18])
            lx.set_xlabel("Time (s)")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    handles = [_series_handle("DQN", size=3.4), _series_handle("TabularQ", size=3.4),
               Patch(facecolor=GREY_DARK, label="Schedule: OFF"),
               Line2D([], [], color=BLUE, linewidth=1.6, solid_capstyle="butt", label="Schedule: P-EDCA on"),
               Patch(facecolor=GREY_FILL, label="Window still covers previous segment")]
    fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.985, 1.0), ncol=5, frameon=False,
               fontsize=6.0, handlelength=2.2, columnspacing=1.2)
    fig.text(0.13, 0.015, "Bars: 95% CI (policy bootstrap).", fontsize=5.6, color=INK2, ha="left")
    return _save(fig, out, "fig_boundary_actions", data)


# ======================================================================
# 6장 끝 — 3GPP AR 영상의 PDB 만족률(결정 223 B1: "PDB 비교(그래프로 보기 좋게 등) 정도로만")
# ======================================================================
DIR_7_2 = "7-2_rl_eval_s3_tr_20261123"
DIR_7_6 = "7-6_rl_eval_s3_trt_20261123"
#: 행(위 → 아래)과 summary JSON 안의 자리. 동결 RL·규칙·P0–P2는 7-2와 7-6 `frames`가 같아야 한다(추출에서 대조).
PDB_ROWS = (
    ("P0", "P0 (default)", ("P0",)),
    ("P1*", "P1* (best fixed)", ("P1star",)),
    ("P2", "P2 (oracle)", ("P2",)),
    ("Rule-3GPP", "Rule, 3GPP items", ("rules", "tr38838")),
    ("Rule-16000", "Rule, 16kB items", ("rules", "spread16000")),
    ("TabularQ-3GPP", "TabularQ, trained on 3GPP", ("retrained", "tabq")),
    ("DQN-3GPP", "DQN, trained on 3GPP", ("retrained", "dqn")),
    ("TabularQ-16000", "TabularQ, trained on 16kB", ("rl", "tabq")),
    ("DQN-16000", "DQN, trained on 16kB", ("rl", "dqn")),
)
PDB_GROUP_BREAKS = (3, 5, 7)          # 이 행 앞에 묶음 구분선(기준 정책 | 규칙 | 3GPP 학습 RL | 16000 B 학습 RL)
PDB_SCENARIOS = (("S3a", "$S_{VO}$"), ("S3b", "$S_{BE}$"))
PDB_METRICS = ("pdb_aux_worst_sta_rate", "pdb_aux_fraction_sta_meeting_target")


def _frame(frames: list[dict], scenario: str, phase: str, variant: str | None) -> dict:
    hits = [f for f in frames if f["scenario"] == scenario and f["phase"] == phase
            and (variant is None or f.get("variant") == variant)]
    if len(hits) != 1:
        raise ValueError(f"frame {scenario}/{phase}/{variant}: {len(hits)}개")
    return hits[0]


def extract_3gpp_pdb(root: Path) -> dict:
    """3GPP AR 영상(Model 1, 10 Mb/s) 전환 시나리오의 PDB 만족률 — 보조 PDB 10 ms의 최악 VO STA 만족률과
    만족률 99 % 이상 VO STA 비율, 전체 측정 [1, 18) s, BE 보호 판. 주 PDB 30 ms는 모든 칸의 최솟값만 남긴다.
    7-2(동결 RL)와 7-6(동결 + 3GPP 학습 RL)의 `frames`가 같은지 먼저 대조한다."""
    p72 = root / DIR_7_2 / "summary" / "generalization.json"
    p76 = root / DIR_7_6 / "summary" / "generalization.json"
    s72 = json.loads(p72.read_text())
    s76 = json.loads(p76.read_text())
    if s72["frames"] != s76["frames"]:
        raise ValueError("7-2와 7-6의 frames가 다르다 — 같은 평가여야 한다")
    pdb = s76["eval_traffic"]["params"]
    rows = []
    for key, label, path in PDB_ROWS:
        row = {"key": key, "label": label, "values": {}}
        for scen, _ in PDB_SCENARIOS:
            if path[0] == "retrained":
                fr = _frame(s76["retrained"]["frames"], scen, "whole", None)
            else:
                fr = _frame(s76["frames"], scen, "whole", PRIMARY_VARIANT)
            node = fr
            for part in path:
                node = node[part]
            row["values"][scen] = {m: 100.0 * node[m] for m in PDB_METRICS}
        rows.append(row)
    # 주 PDB 30 ms — BE 보호 판의 모든 정책·구간 최악 STA 만족률의 최솟값(그림 밖 주석용)
    main_min = math.inf
    for fr in [f for f in s76["frames"] if f.get("variant") == PRIMARY_VARIANT] + s76["retrained"]["frames"]:
        for _, _, path in PDB_ROWS:
            node = fr
            try:
                for part in path:
                    node = node[part]
            except KeyError:
                continue
            main_min = min(main_min, 100.0 * node["pdb_worst_sta_rate"])
    return {"traffic": s76["eval_traffic"]["name"], "pdb_aux_ms": pdb["pdb_aux_us"] / 1000,
            "pdb_main_ms": pdb["pdb_us"] / 1000, "target_pct": 100.0 * pdb["pdb_target"],
            "variant": PRIMARY_VARIANT, "phase": "whole", "rows": rows,
            "main_pdb_worst_sta_min_pct": main_min,
            "sources": [source_entry(root, p72), source_entry(root, p76)]}


def draw_3gpp_pdb(data: dict, out: Path, compact: bool = False) -> list[Path]:
    if compact:
        return draw_3gpp_pdb_compact(data, out)
    matplotlib, plt = _mpl()
    from matplotlib.lines import Line2D
    fig, axes = plt.subplots(1, 2, figsize=(181 * MM, 62 * MM), sharey=True)
    fig.subplots_adjust(left=0.19, right=0.985, top=0.83, bottom=0.2, wspace=0.08)
    rows = data["rows"]
    n = len(rows)
    ys = list(range(n - 1, -1, -1))     # 첫 행이 맨 위
    style = {"S3a": dict(marker="o", markersize=4.6, markerfacecolor=BLUE, markeredgecolor=SURFACE,
                         markeredgewidth=0.5),
             "S3b": dict(marker="s", markersize=4.2, markerfacecolor=SURFACE, markeredgecolor=INK,
                         markeredgewidth=0.9)}
    panels = (("pdb_aux_worst_sta_rate", f"(a) Worst VO STA PDB satisfaction, PDB {data['pdb_aux_ms']:g} ms",
               "Satisfaction of the worst VO STA (%)  → better", (93.8, 100.2)),
              ("pdb_aux_fraction_sta_meeting_target",
               f"(b) VO STAs meeting {data['target_pct']:g}% satisfaction, PDB {data['pdb_aux_ms']:g} ms",
               "VO STAs meeting the target (%)  → better", (-3, 103)))
    for ax, (metric, title, xlabel, xlim) in zip(axes, panels):
        for y, row in zip(ys, rows):
            a, b = (row["values"][s][metric] for s, _ in PDB_SCENARIOS)
            ax.plot([a, b], [y, y], color=GREY_FILL, linewidth=1.6, solid_capstyle="round", zorder=1)
            # 속 빈 네모(S_BE) 위에 원(S_VO)을 그려 두 값이 겹쳐도 네모 안의 점으로 둘 다 보이게 한다.
            for scen, z in (("S3b", 3), ("S3a", 4)):
                ax.plot([row["values"][scen][metric]], [y], linestyle="none", zorder=z, **style[scen])
        for brk in PDB_GROUP_BREAKS:
            ax.axhline(n - brk - 0.5, color=GRID, linewidth=0.6, zorder=0)
        if metric == "pdb_aux_worst_sta_rate":
            ax.axvline(data["target_pct"], color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
            ax.annotate(f"target {data['target_pct']:g}%", (data["target_pct"], n - 0.32), xytext=(2, 0),
                        textcoords="offset points", fontsize=5.8, color=INK2, ha="left", va="center")
        ax.set_xlim(*xlim)
        ax.set_ylim(-0.6, n - 0.05)
        ax.set_title(title, loc="left", fontsize=7, color=INK)
        ax.set_xlabel(xlabel)
        _clean_axes(ax, "x")
        ax.tick_params(axis="y", length=0)
    axes[0].set_yticks(ys)
    axes[0].set_yticklabels([r["label"] for r in rows])
    handles = [Line2D([], [], linestyle="none", label=lab, **style[s]) for s, lab in PDB_SCENARIOS]
    fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.985, 1.0), ncol=2, frameon=False,
               fontsize=6.5, handletextpad=0.3, columnspacing=1.2)
    fig.text(0.19, 0.025, f"3GPP AR video Model 1, 10 Mb/s; whole measurement 1–18 s; BE-protected selection. "
             f"At PDB {data['pdb_main_ms']:g} ms every policy and segment is at or above "
             f"{math.floor(data['main_pdb_worst_sta_min_pct'] * 100) / 100:.2f}% (not shown).",
             fontsize=5.6, color=INK2, ha="left")
    return _save(fig, out, "fig_3gpp_pdb", data)


# ======================================================================
# 줄인 판(--compact) — 논문 A 분량 줄이기(결정 251, 256–258): 그림마다 패널 하나만 남긴다.
# 자료(JSON)는 기본 판과 같다 — 여기서는 그릴 패널만 고르고 자리·글자 크기만 다시 정한다.
# 한 단 폭(88 mm)으로 그려 원고가 \columnwidth로 넣으면 배율이 1에 가깝다 — 글자는 실제 크기 6.5–8 pt.
# ======================================================================
COL_W = 88 * MM            # IEEEtran 2단 원고의 한 단 폭(약 3.46 in)
FULL_W = 190 * MM          # 기본 판의 전체 폭
FS_SMALL = 6.5             # 줄인 판의 가장 작은 글자(눈금, 각주, 칸 안 글자)
COMPACT_FIGURES = ("fig4_best_map", "fig_capture", "fig_boundary_actions", "fig_delay_be", "fig_3gpp_pdb")


def _compact_cell_label(sel: dict) -> str:
    """줄인 판의 칸 글자 — 한 단 폭에서 "A ≈ B"가 칸을 넘지 않게 두 줄로 나눈다(뜻은 `_cell_label`과 같다)."""
    return sel["best_label"] if not sel["hatched"] else f"{sel['best_label']}\n≈ {sel['runner_up_label']}"


def draw_fig4_compact(data: dict, out: Path) -> list[Path]:
    """그림 4 줄인 판 — (b1) BE 보호 선택(정적 9조건 지도)만, 한 단 폭. (a)와 (b2)는 뺀다."""
    matplotlib, plt = _mpl()
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    from matplotlib.patches import Patch
    cmap, norm = _seq_cmap(), Normalize(0.0, GAIN_MAX)
    fig = plt.figure(figsize=(COL_W, 2.75))
    ax = fig.add_axes([0.185, 0.215, 0.625, 0.64])
    comps = [("vo4_be12", "VO4-BE12"), ("vo12_be12", "VO12-BE12"), ("vo12_be0", "VO12-BE0")]
    arrs = [(160, "native", "160B"), (16000, "burst", "16kB\nburst"), (16000, "spread", "16kB\nspread")]
    for row in data["b"]["conditions"]:
        x = [(m, a) for m, a, _ in arrs].index((row["msdu_bytes"], row["arrival"]))
        y = len(comps) - 1 - [c for c, _ in comps].index(row["composition"])
        sel = row["beguard"]
        _tile(ax, x, y, sel["gain_vs_default_pct"], _compact_cell_label(sel), sel["hatched"], cmap, norm,
              fs=FS_SMALL)
    ax.set_xlim(-0.5, 2.5)
    ax.set_ylim(-0.5, 2.5)
    ax.set_xticks(range(3))
    ax.set_xticklabels([t for _, _, t in arrs], fontsize=FS_SMALL)
    ax.set_yticks(range(3))
    ax.set_yticklabels([t for _, t in reversed(comps)], fontsize=FS_SMALL)
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    fig.text(0.02, 0.985, "Static conditions: best of the 13-item action menu (selection set),\n"
             "BE-protected selection (BE5 loss vs. BE3 pair ≤ 10%)", fontsize=7, color=INK, ha="left", va="top",
             linespacing=1.15)
    cax = fig.add_axes([0.835, 0.215, 0.028, 0.64])
    cb = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=cax)
    cb.set_label("Gain of the best item over default A0 (%)", fontsize=FS_SMALL)
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=FS_SMALL, length=2)
    handles = [Patch(facecolor=SEQ_RAMP[0], edgecolor=(0, 0, 0, 0.55), hatch="////", linewidth=0,
                     label="Best not distinguishable from runner-up (paired 95% CI includes 0)")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 0.0), ncol=1, frameon=False,
               fontsize=FS_SMALL, handlelength=1.6, handleheight=1.0, handletextpad=0.5, borderaxespad=0.3)
    return _save(fig, out, "fig4_best_map", data)


def draw_capture_compact(data: dict, out: Path) -> list[Path]:
    """포착률 그림 줄인 판 — (a) 포착률($S_{VO}$ 세 구간)만, 한 단 폭. (b) RL − P2는 뺀다."""
    matplotlib, plt = _mpl()
    fig, ax = plt.subplots(figsize=(COL_W, 2.5))
    fig.subplots_adjust(left=0.19, right=0.985, top=0.855, bottom=0.265)
    series = ("DQN", "TabularQ", "Rule")
    offs = {"DQN": -0.22, "TabularQ": 0.0, "Rule": 0.22}
    ratio_segs = [s for s in data["segments"] if s["kind"] == "ratio"]
    ax.axhline(0, color=INK, linewidth=0.6, zorder=1)
    ax.axhline(100, color=INK, linewidth=0.6, zorder=1)
    for i, seg in enumerate(ratio_segs):
        for name in series:
            c = seg["series"][name]["capture_pct"]
            x = i + offs[name]
            ax.errorbar([x], [c["mean"]], yerr=[[c["mean"] - c["low"]], [c["high"] - c["mean"]]], fmt="none",
                        ecolor=SERIES[name], elinewidth=0.9, capsize=1.6, capthick=0.7, zorder=3)
            ax.plot([x], [c["mean"]], linestyle="none", zorder=4, **_marker_kw(name, 4.0))
            if c["mean"] > 100:
                ax.text(x + 0.05, c["high"] + 6, "†", fontsize=7, color=INK, ha="center", va="bottom")
    ax.set_xticks(range(len(ratio_segs)))
    ax.set_xticklabels([_segment_label(s) + f"\nP1*−P2 {s['denominator_ms']:.2f} ms" for s in ratio_segs],
                       fontsize=FS_SMALL)
    ax.set_xlim(-0.55, len(ratio_segs) - 0.45)
    ax.set_ylim(-330, 215)
    ax.set_yticks([-300, -200, -100, 0, 100, 200])
    ax.set_yticklabels(["−300", "−200", "−100", "0 = P1*", "100 = P2", "200"])
    ax.set_ylabel("Capture rate (%), higher is better")
    _clean_axes(ax, "y")
    fig.text(0.02, 0.985, "Capture rate, $S_{VO}$ (gate met in all segments)", fontsize=7.5, color=INK,
             ha="left", va="top")
    fig.legend(handles=[_series_handle(n, line=False, size=4.0) for n in series], loc="upper left",
               bbox_to_anchor=(0.17, 0.93), ncol=3, frameon=False, fontsize=FS_SMALL, handletextpad=0.4,
               columnspacing=1.4, borderaxespad=0.0)
    fig.text(0.985, 0.012, "Bars: 95% CI.  † above 100%.", fontsize=FS_SMALL, color=INK2, ha="right",
             va="bottom")
    return _save(fig, out, "fig_capture", data)


#: 줄인 판 지연–BE 평면의 글자 위치 — 패널이 커지고 글자가 6.5 pt가 되어 기본 판 값(LABEL_OFFSETS)에서 다시 정한 것.
LABEL_OFFSETS_COMPACT = {
    # P1* (delay-only)는 기본 판 자리(왼쪽 위)면 P2 (delay-only) 마름모 위에 놓여 짝이 헷갈린다 — 글자를 맞바꿔
    # P2 (delay-only)는 마름모 위, P1* (delay-only)는 네모 바로 아래, AGILE-LOW는 X 오른쪽에 둔다.
    "p1-vo4-be12": {"P0": (-4, 5, "right"), "P1star|beguard": (5, 2, "left"), "P2|beguard": (6, 4, "left"),
                    "P1star|original": (0, -10, "center"), "P2|original": (-3, 9, "center"), "AGILE-LOW": (5, -3, "left"),
                    "AGILE-HIGH": (-5, 2, "right"), "Rule": (5, -7, "left"), "TabularQ": (5, 5, "left"),
                    "DQN": (-9, 6, "right")},
}


def draw_delay_be_compact(data: dict, out: Path) -> list[Path]:
    """지연–BE 평면 줄인 판 — (a) 첫 저밀도 구간(1–6 s)만, 한 단 폭. (b)·(c)는 뺀다."""
    matplotlib, plt = _mpl()
    panel = next(p for p in data["panels"] if p["phase"] == "p1-vo4-be12")
    fig, ax = plt.subplots(figsize=(COL_W, 2.7))
    fig.subplots_adjust(left=0.15, right=0.975, top=0.90, bottom=0.25)
    pts = panel["points"]
    offs = LABEL_OFFSETS_COMPACT[panel["phase"]]
    same_rule_p2 = (abs(pts["Rule"]["x"] - pts["P2|beguard"]["x"]) < 1e-9
                    and abs(pts["Rule"]["y"] - pts["P2|beguard"]["y"]) < 1e-9)
    for key, p in pts.items():
        label, mk, face, edge = POINT_STYLE[key]
        color = edge if edge else face
        kw = dict(marker=mk, markersize=5.0 if key in SERIES else 4.2, linestyle="none", zorder=4,
                  markerfacecolor=face, markeredgecolor=edge if edge else SURFACE,
                  markeredgewidth=1.0 if edge else 0.6)
        if "x_low" in p:
            ax.errorbar([p["x"]], [p["y"]], xerr=[[p["x"] - p["x_low"]], [p["x_high"] - p["x"]]],
                        yerr=[[p["y"] - p["y_low"]], [p["y_high"] - p["y"]]], fmt="none", ecolor=color,
                        elinewidth=0.9, capsize=1.6, capthick=0.7, zorder=3)
        if key == "Rule" and same_rule_p2:
            kw["markersize"] = 7.0
            kw["zorder"] = 2
        ax.plot([p["x"]], [p["y"]], **kw)
        if key == "Rule" and same_rule_p2:
            continue
        text = "P2 = Rule" if (key == "P2|beguard" and same_rule_p2) else label
        dx, dy, ha = offs[key]
        ax.annotate(text, (p["x"], p["y"]), xytext=(dx, dy), textcoords="offset points", fontsize=FS_SMALL,
                    color=INK, ha=ha, va="center", zorder=5)
    ax.set_title("$S_{VO}$, first low-density segment (1–6 s)", loc="left", fontsize=7.5, color=INK)
    ax.set_xlabel("BE success bytes vs P0 (%)  →  less BE loss")
    ax.set_ylabel("Worst VO STA p95 latency $L$ (ms)  ↓ better")
    ax.axvline(0, color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
    _clean_axes(ax, "both")
    xs = [p["x"] for p in pts.values()] + [p.get("x_low", p["x"]) for p in pts.values()]
    ys = [p["y"] for p in pts.values()] + [p.get("y_low", p["y"]) for p in pts.values()] + \
         [p.get("y_high", p["y"]) for p in pts.values()]
    ax.set_xlim(min(xs) - 7, max(max(xs) + 4, 3))
    pad = (max(ys) - min(ys)) * 0.12
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    fig.text(0.02, 0.012, "Filled grey: BE-protected P1*, P2; hollow grey: delay-only selection.\n"
             "Bars: 95% CI (RL).", fontsize=FS_SMALL, color=INK2, ha="left", va="bottom", linespacing=1.15)
    return _save(fig, out, "fig_delay_be", data)


def draw_boundary_compact(data: dict, out: Path, one_column: bool) -> list[Path]:
    """경계 행동 그림 줄인 판 — (a) $S_{VO}$(시계열 + 아래 일정 줄 셋)만. (b) $S_{BE}$는 뺀다.
    `one_column`이면 한 단 폭(`fig_boundary_actions_1col`), 아니면 기본 판 폭(`fig_boundary_actions`).
    한 단 폭에서는 결정 시각 35개의 점과 막대가 뭉치지 않게 표식, 선, 막대를 가늘게 하고 범례를 위 두 줄로 둔다."""
    matplotlib, plt = _mpl()
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch, Rectangle
    scen = "S3a"
    sd = data["scenarios"][scen]
    tt = sd["decision_times_s"]
    if one_column:
        fig = plt.figure(figsize=(COL_W, 2.85))
        gs = fig.add_gridspec(2, 1, height_ratios=[3.0, 1.05], hspace=0.12, left=0.245, right=0.975,
                              top=0.825, bottom=0.22)
        mk_size, line_w, err_w = 2.3, 0.75, 0.45
    else:
        fig = plt.figure(figsize=(FULL_W, 68 * MM))
        gs = fig.add_gridspec(2, 1, height_ratios=[3.0, 0.95], hspace=0.12, left=0.11, right=0.985,
                              top=0.86, bottom=0.17)
        mk_size, line_w, err_w = 3.4, 1.0, 0.6
    offs = {"DQN": -0.06, "TabularQ": 0.06}
    names = ["P2", "P2 delayed 0.5 s", "Rule"]
    lane_text = {"P2": "Oracle P2", "P2 delayed 0.5 s": "P2 delayed 0.5 s", "Rule": "Rule"}
    ax = fig.add_subplot(gs[0])
    lx = fig.add_subplot(gs[1], sharex=ax)
    for a in (ax, lx):
        for b in (6.0, 12.0):
            a.axvline(b, color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
            # 관측 창(직전 1 s)에 앞 구간이 남는 두 결정 T, T + 0.5 s가 다스리는 [T, T + 1 s)
            a.axvspan(b, b + 1.0, color=GREY_FILL, linewidth=0, zorder=0)
    for label in ("DQN", "TabularQ"):
        a = sd["algos"][label]
        # 결정 t는 [t, t + 0.5 s)를 다스린다 — 점을 그 가운데(t + 0.25 s)에 두어 아래 일정 막대와 맞춘다
        xs = [t + 0.25 + offs[label] for t in tt]
        ax.plot(xs, a["off_pct"], color=SERIES[label], linewidth=line_w, linestyle=LINESTYLES[label],
                dash_capstyle="butt", zorder=3)
        ax.errorbar(xs, a["off_pct"], yerr=[[m - lo for m, lo in zip(a["off_pct"], a["ci_low_pct"])],
                                            [hi - m for m, hi in zip(a["off_pct"], a["ci_high_pct"])]],
                    fmt="none", ecolor=SERIES[label], elinewidth=err_w, capsize=0, zorder=4)
        mkw = _marker_kw(label, mk_size)
        if one_column and HOLLOW[label]:
            mkw["markeredgewidth"] = 0.7
        ax.plot(xs, a["off_pct"], linestyle="none", zorder=5, **mkw)
    ax.set_ylim(-5, 105)
    ax.set_yticks([0, 50, 100])
    ax.set_ylabel("Decisions\nchoosing OFF (%)")
    _clean_axes(ax, "y")
    plt.setp(ax.get_xticklabels(), visible=False)
    # 일정 줄: 끔 = 굵은 진회색 막대, P-EDCA 켬 = 가는 파랑 줄(기본 판과 같다).
    for i, name in enumerate(names):
        ref = sd["references"][name]
        y = len(names) - 1 - i
        for t, off in zip(tt, ref["off"]):
            if off:
                lx.add_patch(Rectangle((t, y - 0.32), 0.5, 0.64, facecolor=GREY_DARK, edgecolor="none", zorder=2))
            else:
                lx.add_patch(Rectangle((t, y - 0.06), 0.5, 0.12, facecolor=BLUE, edgecolor="none", zorder=2))
    lx.set_ylim(-0.6, len(names) - 0.4)
    lx.set_yticks(range(len(names)))
    lx.set_yticklabels([lane_text[n] for n in reversed(names)], fontsize=FS_SMALL)
    lx.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        lx.spines[side].set_visible(False)
    lx.set_xlim(0.6, 18.1)
    lx.set_xticks([1, 3, 6, 9, 12, 15, 18])
    lx.set_xlabel("Time (s)")
    title = "$S_{VO}$: VO4-BE12 → VO12-BE12 → VO4-BE12"
    sched = [Patch(facecolor=GREY_DARK, label="Schedule: OFF"),
             Line2D([], [], color=BLUE, linewidth=1.6, solid_capstyle="butt", label="Schedule: P-EDCA on")]
    if one_column:
        # 범례 두 줄(열 우선 채움: DQN/TabularQ | OFF/켬). 회색 띠의 뜻은 범례가 넘치므로 각주로 옮긴다.
        fig.text(0.02, 0.988, title, fontsize=7.5, color=INK, ha="left", va="top")
        handles = [_series_handle("DQN", size=mk_size), _series_handle("TabularQ", size=mk_size)] + sched
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.10, 0.93), ncol=2, frameon=False,
                   fontsize=FS_SMALL, handlelength=2.2, columnspacing=1.4, borderaxespad=0.0, labelspacing=0.3)
        fig.text(0.02, 0.012, "Grey band: observation window still covers the previous segment.\n"
                 "Bars: 95% CI (policy bootstrap).", fontsize=FS_SMALL, color=INK2, ha="left", va="bottom",
                 linespacing=1.15)
        name = "fig_boundary_actions_1col"
    else:
        ax.set_title(title, loc="left", fontsize=7.5, color=INK)
        handles = [_series_handle("DQN", size=mk_size), _series_handle("TabularQ", size=mk_size)] + sched + \
                  [Patch(facecolor=GREY_FILL, label="Window still covers previous segment")]
        fig.legend(handles=handles, loc="upper right", bbox_to_anchor=(0.985, 1.0), ncol=5, frameon=False,
                   fontsize=FS_SMALL, handlelength=2.2, columnspacing=1.2)
        fig.text(0.11, 0.015, "Bars: 95% CI (policy bootstrap).", fontsize=FS_SMALL, color=INK2, ha="left")
        name = "fig_boundary_actions"
    return _save(fig, out, name, data)


def draw_3gpp_pdb_compact(data: dict, out: Path) -> list[Path]:
    """3GPP PDB 그림 줄인 판 — (a) 최악 VO STA의 PDB 만족률만, 한 단 폭. (b) 목표 충족 STA 비율은 뺀다."""
    matplotlib, plt = _mpl()
    from matplotlib.lines import Line2D
    fig, ax = plt.subplots(figsize=(COL_W, 2.75))
    fig.subplots_adjust(left=0.37, right=0.975, top=0.865, bottom=0.30)
    rows = data["rows"]
    n = len(rows)
    ys = list(range(n - 1, -1, -1))     # 첫 행이 맨 위
    style = {"S3a": dict(marker="o", markersize=4.4, markerfacecolor=BLUE, markeredgecolor=SURFACE,
                         markeredgewidth=0.5),
             "S3b": dict(marker="s", markersize=4.0, markerfacecolor=SURFACE, markeredgecolor=INK,
                         markeredgewidth=0.9)}
    metric = "pdb_aux_worst_sta_rate"
    for y, row in zip(ys, rows):
        a, b = (row["values"][s][metric] for s, _ in PDB_SCENARIOS)
        ax.plot([a, b], [y, y], color=GREY_FILL, linewidth=1.6, solid_capstyle="round", zorder=1)
        for scen, z in (("S3b", 3), ("S3a", 4)):
            ax.plot([row["values"][scen][metric]], [y], linestyle="none", zorder=z, **style[scen])
    for brk in PDB_GROUP_BREAKS:
        ax.axhline(n - brk - 0.5, color=GRID, linewidth=0.6, zorder=0)
    ax.axvline(data["target_pct"], color=GREY_LINE, linewidth=0.7, linestyle=BOUNDARY_DASH, zorder=1)
    ax.annotate(f"target {data['target_pct']:g}%", (data["target_pct"], n - 0.32), xytext=(-2, 0),
                textcoords="offset points", fontsize=FS_SMALL, color=INK2, ha="right", va="center")
    ax.set_xlim(93.8, 100.2)
    ax.set_ylim(-0.6, n - 0.05)
    ax.set_xlabel("Satisfaction of the worst VO STA (%)  → better")
    _clean_axes(ax, "x")
    ax.tick_params(axis="y", length=0)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in rows], fontsize=FS_SMALL)
    fig.text(0.02, 0.985, f"Worst VO STA PDB satisfaction, PDB {data['pdb_aux_ms']:g} ms", fontsize=7.5,
             color=INK, ha="left", va="top")
    handles = [Line2D([], [], linestyle="none", label=lab, **style[s]) for s, lab in PDB_SCENARIOS]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.35, 0.935), ncol=2, frameon=False,
               fontsize=FS_SMALL, handletextpad=0.3, columnspacing=1.2, borderaxespad=0.0)
    fig.text(0.02, 0.012, "3GPP AR video Model 1, 10 Mb/s; whole measurement 1–18 s;\n"
             f"BE-protected selection. At PDB {data['pdb_main_ms']:g} ms every policy and segment\n"
             f"is at or above {math.floor(data['main_pdb_worst_sta_min_pct'] * 100) / 100:.2f}% (not shown).",
             fontsize=FS_SMALL, color=INK2, ha="left", va="bottom", linespacing=1.15)
    return _save(fig, out, "fig_3gpp_pdb", data)


EXTRACT = {"fig4_best_map": lambda root: extract_fig4(root), "fig_scenarios": lambda root: extract_scenarios(),
           "fig_capture": lambda root: extract_capture(root), "fig_delay_be": lambda root: extract_delay_be(root),
           "fig_boundary_actions": lambda root: extract_boundary(root),
           "fig_3gpp_pdb": lambda root: extract_3gpp_pdb(root)}
DRAW = {"fig4_best_map": draw_fig4, "fig_scenarios": draw_scenarios, "fig_capture": draw_capture,
        "fig_delay_be": draw_delay_be, "fig_boundary_actions": draw_boundary, "fig_3gpp_pdb": draw_3gpp_pdb}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="논문 A의 그림 네 장(std16 결과) — PDF·PNG·JSON")
    ap.add_argument("--fig", default="all", choices=("all",) + FIGURES)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="std16 결과 뿌리")
    ap.add_argument("--out", type=Path, default=None, help="출력 폴더(기본 <root>/_figures)")
    ap.add_argument("--data-only", action="store_true", help="matplotlib 없이 JSON만 쓴다")
    ap.add_argument("--compact", action="store_true",
                    help="줄인 판: " + ", ".join(COMPACT_FIGURES) + "를 패널 하나만 남겨 그린다(JSON은 같다, "
                         "fig_boundary_actions는 한 단 폭 판 _1col도 쓴다). 기본 off")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    out = (args.out or root / "_figures").resolve()
    names = FIGURES if args.fig == "all" else (args.fig,)
    for name in names:
        data = EXTRACT[name](root)
        data.setdefault("figure", name)
        data["generated_by"] = "experiments/paper_a_figures.py"
        if args.data_only:
            _write_json(out / f"{name}.json", data)
            print(out / f"{name}.json")
        else:
            kw = {"compact": True} if (args.compact and name in COMPACT_FIGURES) else {}
            for p in DRAW[name](data, out, **kw):
                print(p)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(REPO))
    sys.exit(main())
