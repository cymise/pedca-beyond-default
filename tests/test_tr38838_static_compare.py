"""experiments/tr38838_static_compare.py — 결정 116 정적 셀 채널 접근 비교(RESULTS-3gpp-tr38838 §10 재현 판)의 회귀 검사.

합성 기록 폴더(`tasks/*.json`, 키 `task`·`result`)로: seed 평균·A-MPDU 평균 크기·순위(동률)·교차 비용·짝 차이와 t CI95·필터(형 맞춤)·
중복·빠짐·형식 오류의 큰 소리 실패, 출력 세 파일, 감사 SHA, 판정 낱말이 없음.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path

import pytest

from experiments import s3_menu_v2 as m
from experiments import s3_menu_v2_off as off
from experiments import tr38838_static_compare as sc

COMPS = ("vo4_be12", "vo12_be12", "vo12_be0")


def l_us(comp, item, seed, shift=0.0):
    """합성 L(µs) — VO4는 A가 최선, VO12·BE12는 B가 최선, VO12·BE0는 셋 다 같음(동률)."""
    base = {"vo4_be12": {"A": 5000, "B": 6000, "OFF": 9000},
            "vo12_be12": {"A": 8000, "B": 7000, "OFF": 7500},
            "vo12_be0": {"A": 880, "B": 880, "OFF": 880}}[comp][item]
    return base + (0 if comp == "vo12_be0" else 10 * seed) + shift


def record(comp, item, seed, *, shift=0.0, extra_task=None, pdb=True, dist=None, **over):
    task = dict(kind="static", group="static", stage="selection", composition=comp, item=f"label-{item}", name=item,
                seed=seed, payload="tr38838m1", arrival="burst", jitter=False)
    task.update(extra_task or {})
    result = dict(primary=dict(metric="worst_vo_p95_us", value_us=l_us(comp, item, seed, shift)),
                  kpi=dict(collision_rate=0.1 * seed, be_txops=100 * seed, pedca_txops=7, worst_vo_p95_us=None),
                  event_summary=dict(rts_attempts=1000 + seed, txop_failures=10 * seed,
                                     vo_data_mpdu_count_distribution=dist or {"14": 3, "15": 1}),
                  secondary=dict(group_completion_p95_us=20000.0 + seed))
    if pdb:
        result["measurement"] = dict(pdb_whole=dict(worst_sta_rate=0.99, pooled_rate=0.995),
                                     pdb_aux_whole=dict(worst_sta_rate=0.5 + 0.1 * seed, pooled_rate=0.7))
    out = dict(format=1, status="complete", task=task, result=result)
    out.update(over)
    return out


def write_folder(root: Path, records) -> Path:
    tasks = root / "tasks"
    tasks.mkdir(parents=True, exist_ok=True)
    for i, r in enumerate(records):
        (tasks / f"t-{i:03d}.json").write_text(json.dumps(r), encoding="utf-8")
    return root


def full_grid(shift=0.0, seeds=(1, 2, 3), items=("A", "B", "OFF"), **kw):
    return [record(c, i, s, shift=shift, **kw) for c in COMPS for i in items for s in seeds]


def spec(label, path, filt=None):
    return dict(label=label, path=str(path), filter=dict(filt or {}))


@pytest.fixture
def two(tmp_path):
    a = write_folder(tmp_path / "a", full_grid())
    # b: 같은 칸에 seed마다 다른 이동(짝 차이 CI가 0이 아니게)
    recs = [record(c, i, s, shift=100.0 * s) for c in COMPS for i in ("A", "B", "OFF") for s in (1, 2, 3)]
    b = write_folder(tmp_path / "b", recs)
    return a, b


def test_constants_match_the_repo():
    # 조성 이름·끔 표시·t 분위가 저장소 정본과 같다
    assert set(sc.COMPOSITION_ORDER) == set(m.COMPOSITIONS)
    assert sc.OFF_NAME == off.OFF_NAME
    from experiments import cwds_followup as cf
    from experiments import cwds_screen as cs
    assert sc.T975[2] == cs.T95_DF2 and sc.T975[4] == cf.T95_DF4
    # 표 값은 t 분포 CDF 0.975(수치 적분 — 독립 확인)
    for df, t in sc.T975.items():
        pdf = lambda x: math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi) \
            * (1 + x * x / df) ** (-(df + 1) / 2)  # noqa: E731
        n = 20000
        h = t / n
        s = pdf(0) + pdf(t) + sum((4 if k % 2 else 2) * pdf(k * h) for k in range(1, n))
        assert abs(0.5 + s * h / 3 - 0.975) < 1e-9, df


def test_means_ampdu_ranking_best_and_crossover(two):
    a, b = two
    v = sc.compare([spec("a", a), spec("b", b)], [("a", "b")])
    t = v["sources"]["a"]["compositions"]
    cell = t["vo4_be12"]["items"]["A"]
    assert cell["l_ms"]["mean"] == pytest.approx((5010 + 5020 + 5030) / 3 / 1000) and cell["l_ms"]["n"] == 3
    assert cell["collision_rate"]["mean"] == pytest.approx(0.2) and cell["rts_attempts"]["mean"] == pytest.approx(1002)
    assert cell["ampdu_mean_mpdus"]["mean"] == pytest.approx((14 * 3 + 15) / 4)
    assert cell["frame_completion_p95_ms"]["mean"] == pytest.approx(20.002)
    assert cell["pdb_aux_worst_sta_rate"]["mean"] == pytest.approx(0.7) and cell["seeds"] == [1, 2, 3]
    assert [r["item"] for r in t["vo4_be12"]["ranking"]] == ["A", "B", "OFF"]
    assert t["vo4_be12"]["best"] == ["A"] and t["vo12_be12"]["best"] == ["B"]
    # 동률: 같은 순위, 최선 = 전부(이름순)
    assert [r["rank"] for r in t["vo12_be0"]["ranking"]] == [1, 1, 1] and t["vo12_be0"]["best"] == ["A", "B", "OFF"]
    assert t["vo12_be12"]["l_ms_range_without_off"] == [pytest.approx(7.02), pytest.approx(8.02)]
    # 교차 비용: VO4 최선 A를 VO12·BE12에 → 8.02 − 7.02 = 1.0 ms, 반대(B를 VO4에) → 6.02 − 5.02
    cross = {(x["from_composition"], x["to_composition"], x["item"]): x for x in v["sources"]["a"]["crossover"]}
    assert cross[("vo4_be12", "vo12_be12", "A")]["cost_ms"] == pytest.approx(1.0)
    assert cross[("vo12_be12", "vo4_be12", "B")]["cost_ms"] == pytest.approx(1.0)
    assert cross[("vo4_be12", "vo12_be0", "A")]["cost_ms"] == 0.0
    # VO12·BE0 최선이 셋 동률 → 동률 항목마다 한 행
    assert {k[2] for k in cross if k[:2] == ("vo12_be0", "vo4_be12")} == {"A", "B", "OFF"}
    assert cross[("vo12_be0", "vo4_be12", "OFF")]["cost_ms"] == pytest.approx(4.0)
    assert len(v["sources"]["a"]["crossover"]) == 2 + 2 + 3 + 3  # 순서쌍 6개, 동률 출발은 항목마다


def test_paired_difference_and_ci(two):
    a, b = two
    v = sc.compare([spec("a", a), spec("b", b)], [("a", "b")])
    (p,) = v["pairs"]
    row = next(r for r in p["rows"] if (r["composition"], r["item"]) == ("vo4_be12", "A"))
    assert row["seeds"] == [1, 2, 3] and row["diffs_ms"] == pytest.approx([0.1, 0.2, 0.3])
    e = row["estimate"]
    assert e["mean"] == pytest.approx(0.2) and e["n"] == 3 and e["t"] == sc.T975[2]
    half = sc.T975[2] * 0.1 / math.sqrt(3)
    assert e["ci95"] == [pytest.approx(0.2 - half), pytest.approx(0.2 + half)]
    assert len(p["rows"]) == 9 and p["only_in_a"] == p["only_in_b"] == [] and p["definition"].startswith("L_b - L_a")
    # 짝이 반대면 부호가 반대
    v2 = sc.compare([spec("a", a), spec("b", b)], [("b", "a")])
    row2 = next(r for r in v2["pairs"][0]["rows"] if (r["composition"], r["item"]) == ("vo4_be12", "A"))
    assert row2["estimate"]["mean"] == pytest.approx(-0.2)


def test_pairing_uses_only_shared_items_and_seeds(tmp_path):
    a = write_folder(tmp_path / "a", full_grid(items=("A", "B", "OFF")))
    b = write_folder(tmp_path / "b", full_grid(items=("A", "B"), seeds=(2, 3, 4), shift=50.0))
    v = sc.compare([spec("a", a), spec("b", b)], [("a", "b")])
    (p,) = v["pairs"]
    assert p["only_in_a"] == ["OFF"] and p["only_in_b"] == [] and p["seeds_only_in_a"] == [1] and p["seeds_only_in_b"] == [4]
    assert {r["item"] for r in p["rows"]} == {"A", "B"} and all(r["seeds"] == [2, 3] for r in p["rows"])
    assert all(r["diffs_ms"] == pytest.approx([0.05, 0.05]) for r in p["rows"] if r["composition"] != "vo12_be0")
    assert "한쪽에만 있는 seed" in sc.markdown(v)


def test_n1_has_no_ci():
    e = sc.t_ci95([0.5])
    assert e["mean"] == 0.5 and e["ci95"] is None and e["sd"] is None
    with pytest.raises(ValueError, match="표 밖"):
        sc.t_ci95([0.0] * 12)


def test_filters_select_by_typed_task_values(tmp_path):
    # 16000 B 폴더처럼 섞인 기록: 정적·전환, 펼쳐 넣기·네이티브, 16000·160
    recs = full_grid(extra_task=dict(payload=16000, arrival="spread"), pdb=False)
    recs += full_grid(extra_task=dict(payload=160, arrival="native"), shift=1.0)
    recs.insert(0, dict(status="complete", task=dict(kind="transition", payload=16000, arrival="spread"), result={}))
    root = write_folder(tmp_path / "k14", recs)
    src = sc.load_source(sc.parse_source(f"k14={root}:kind=static,arrival=spread,payload=16000"))
    assert src["records"] == 27 and src["files_scanned"] == len(recs)
    cell = sc.cell_summary(src["cells"][("vo4_be12", "A")])
    assert cell["l_ms"]["mean"] == pytest.approx(5.02)
    assert cell["pdb_worst_sta_rate"]["mean"] is None and cell["pdb_worst_sta_rate"]["n_none"] == 3  # PDB 없음 → None
    # 형 맞춤: 문자열 "16000"은 정수 16000과 같고, 값이 다르면 고르지 않는다
    assert sc.matches(16000, "16000") and not sc.matches(16000, "1600") and not sc.matches("16000", "16000.0")
    assert sc.matches(True, "true") and not sc.matches(True, "1") and sc.matches(None, "null") and sc.matches(0.5, "0.50")
    assert not sc.matches(16000, "spread")
    # 필터 없이 섞인 폴더 → 정적이 아닌 기록에서 멈춘다(조용히 섞지 않는다)
    with pytest.raises(ValueError, match="정적 작업이 아니다"):
        sc.load_source(sc.parse_source(f"k14={root}"))
    # payload만 빼면 160·16000 같은 칸이 겹쳐 중복으로 멈춘다
    with pytest.raises(ValueError, match="중복 기록"):
        sc.load_source(sc.parse_source(f"k14={root}:kind=static"))
    with pytest.raises(ValueError, match="고른 기록이 없다"):
        sc.load_source(sc.parse_source(f"k14={root}:kind=static,payload=999"))


def test_parse_source_syntax():
    assert sc.parse_source("x=/a/b") == dict(label="x", path="/a/b", filter={})
    assert sc.parse_source("x=/a/b:group=static,kind=static") == dict(label="x", path="/a/b",
                                                                       filter=dict(group="static", kind="static"))
    assert sc.parse_source("x=/a:b/c:kind=static")["path"] == "/a:b/c"  # 마지막 ':'만 필터 구분
    for bad in ("/a/b", "x y=/a", "x=:kind=static", "x=/a:kind", "x=/a:=1", "x=/a:k=1,k=2", "x=/a:b/c"):
        with pytest.raises(ValueError):
            sc.parse_source(bad)


def test_loud_errors_missing_duplicate_and_bad_records(tmp_path):
    grid = full_grid()
    # 빠진 seed 하나
    root = write_folder(tmp_path / "miss", [r for r in grid if not (r["task"]["name"] == "B" and r["task"]["seed"] == 2
                                                                    and r["task"]["composition"] == "vo12_be12")])
    with pytest.raises(ValueError, match=r"칸 빠짐 1개.*vo12_be12, B, seed \[2\]"):
        sc.load_source(spec("m", root))
    # 한 조성에만 없는 항목도 빠짐
    root = write_folder(tmp_path / "miss2", [r for r in grid if not (r["task"]["name"] == "OFF"
                                                                     and r["task"]["composition"] == "vo12_be0")])
    with pytest.raises(ValueError, match=r"칸 빠짐 1개.*vo12_be0, OFF, seed \[1, 2, 3\]"):
        sc.load_source(spec("m", root))
    # 중복(같은 조성·항목·seed 두 파일)
    root = write_folder(tmp_path / "dup", grid + [grid[0]])
    with pytest.raises(ValueError, match="중복 기록.*t-000.json.*t-027.json"):
        sc.load_source(spec("d", root))
    # 같은 이름에 다른 표식
    bad = json.loads(json.dumps(grid))
    bad[5]["task"]["item"] = "other"
    with pytest.raises(ValueError, match="다른 표식"):
        sc.load_source(spec("x", write_folder(tmp_path / "lab", bad)))
    # 필수 키 없음·값 이상·완료 아님·JSON 아님
    for name, mutate, msg in (
            ("nokey", lambda r: r["result"]["event_summary"].pop("txop_failures"), "필수 키 없음 event_summary.txop_failures"),
            ("nokpi", lambda r: r["result"].pop("kpi"), "필수 키 없음 kpi.collision_rate"),
            ("zero", lambda r: r["result"]["primary"].update(value_us=0), "양수가 아니다"),
            ("str", lambda r: r["result"]["kpi"].update(be_txops="12"), "유한한 수가 아니다"),
            ("nan", lambda r: r["result"]["kpi"].update(collision_rate=float("nan")), "유한한 수가 아니다"),
            ("dist", lambda r: r["result"]["event_summary"].update(vo_data_mpdu_count_distribution={"0": 1}), "A-MPDU"),
            ("status", lambda r: r.update(status="failed"), "완료 기록이 아니다")):
        recs = json.loads(json.dumps(grid))
        mutate(recs[4])
        with pytest.raises(ValueError, match=msg):
            sc.load_source(spec(name, write_folder(tmp_path / name, recs)))
    root = write_folder(tmp_path / "json", grid)
    (root / "tasks" / "zz.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON이 아니다"):
        sc.load_source(spec("j", root))
    with pytest.raises(ValueError, match="폴더가 없다"):
        sc.load_source(spec("n", tmp_path / "nothing"))


def test_none_values_give_none_means(tmp_path):
    recs = full_grid()
    recs[0]["result"]["kpi"]["be_txops"] = None  # NaN이 JSON에서 None으로 실린 경우
    recs[1]["result"]["event_summary"]["vo_data_mpdu_count_distribution"] = {}
    src = sc.load_source(spec("a", write_folder(tmp_path / "a", recs)))
    cell = sc.cell_summary(src["cells"][("vo4_be12", "A")])
    assert cell["be_txops"]["mean"] is None and cell["be_txops"]["n_none"] == 1
    assert cell["ampdu_mean_mpdus"]["mean"] is None and cell["l_ms"]["mean"] is not None
    t = sc.source_tables(src)
    assert t["compositions"]["vo4_be12"]["ranges"]["be_txops"] is None


def test_compare_argument_errors(two):
    a, b = two
    with pytest.raises(ValueError, match="둘 이상"):
        sc.compare([spec("a", a)])
    with pytest.raises(ValueError, match="겹친다"):
        sc.compare([spec("a", a), spec("a", b)])
    for bad in (("a", "c"), ("a", "a"), ("a",)):
        with pytest.raises(ValueError, match="짝"):
            sc.compare([spec("a", a), spec("b", b)], [bad])


def test_pair_refuses_same_name_different_item_label(tmp_path):
    a = write_folder(tmp_path / "a", full_grid())
    recs = full_grid()
    for r in recs:
        if r["task"]["name"] == "A":
            r["task"]["item"] = "label-A-other"
    b = write_folder(tmp_path / "b", recs)
    sc.compare([spec("a", a), spec("b", b)])  # 짝이 없으면 문제없음
    with pytest.raises(ValueError, match="표식이 다르다"):
        sc.compare([spec("a", a), spec("b", b)], [("a", "b")])


def test_cli_outputs_audit_sha_and_no_verdict(two, tmp_path, capsys):
    a, b = two
    out = tmp_path / "out"
    assert sc.main(["--source", f"a={a}:group=static,kind=static", "--source", f"b={b}", "--pair", "a,b",
                    "--out", str(out)]) == 0
    assert "a: 최선" in capsys.readouterr().out
    v = json.loads((out / "compare.json").read_text(encoding="utf-8"))
    ia = v["inputs"][0]
    assert ia["label"] == "a" and ia["filter"] == dict(group="static", kind="static") and ia["records"] == 27
    assert ia["files_scanned"] == 27 and len(ia["files"]) == 27 and ia["seeds"] == [1, 2, 3]
    h = hashlib.sha256()
    for name in sorted(p.name for p in (a / "tasks").glob("*.json")):
        h.update(f"{name}\n{hashlib.sha256((a / 'tasks' / name).read_bytes()).hexdigest()}\n".encode())
    assert ia["sha256"] == h.hexdigest()
    assert v["judgement"].startswith("none")
    rows = list(csv.DictReader(io.StringIO((out / "compare.csv").read_text(encoding="utf-8"))))
    assert len(rows) == 2 * 9 and tuple(rows[0]) == sc.CSV_COLUMNS
    first = next(r for r in rows if (r["source"], r["composition"], r["item"]) == ("a", "vo4_be12", "A"))
    assert first["rank"] == "1" and first["is_best"] == "1" and float(first["l_ms_mean"]) == pytest.approx(5.02)
    md = (out / "compare.md").read_text(encoding="utf-8")
    assert "판정 없음" in md and "교차 비용" in md and "짝 차이 b − a" in md and "VO4·BE12 → VO12·BE12" in md
    for word in ("PASS", "FAIL", "충족", "합격", "통과"):
        assert word not in md, word
    # 같은 입력 = 같은 출력(결정적)
    out2 = tmp_path / "out2"
    sc.main(["--source", f"a={a}:group=static,kind=static", "--source", f"b={b}", "--pair", "a,b", "--out", str(out2)])
    for name in ("compare.json", "compare.csv", "compare.md"):
        assert (out / name).read_bytes() == (out2 / name).read_bytes(), name


def test_ampdu_distribution_checks(tmp_path):
    # 키가 정수가 아님 → 이유를 단 실패, 측정이 실은 평균과 다름 → 실패, 같으면 통과
    with pytest.raises(ValueError, match="정수가 아니다"):
        sc.ampdu_mean({"x": 1}, "w")
    recs = full_grid()
    recs[2]["result"]["event_summary"]["vo_data_mpdu_mean_per_ppdu"] = (14 * 3 + 15) / 4
    sc.load_source(spec("ok", write_folder(tmp_path / "ok", recs)))
    recs[2]["result"]["event_summary"]["vo_data_mpdu_mean_per_ppdu"] = 14.0
    with pytest.raises(ValueError, match="vo_data_mpdu_mean_per_ppdu"):
        sc.load_source(spec("bad", write_folder(tmp_path / "bad", recs)))


def test_real_short_static_records_have_the_keys_the_compare_reads(tmp_path):
    """실제 측정 기록 모양(짧은 시간 축 0.2 s)으로 — 지터 끔·켬 3GPP 정적 하나씩. 필수 키·PDB·프레임 완료·A-MPDU 평균 대조가 실제 키 이름과 맞는다."""
    from experiments import cwds_screen as cs
    from experiments import s3_tr38838 as st

    roots = {}
    for jitter in (False, True):
        task = dict(st.tr_static_task("vo4_be12", m.M2 + m.BE5_SUFFIX, 2, jitter), task_id="x-900", task_key="k",
                    episode_us=200_000, warmup_us=100_000)
        result, _, _ = st.measure(task, trace=False)
        rec = dict(format=st.FORMAT, status="complete", task=task, result=st._jl(result))
        root = tmp_path / ("j" if jitter else "n")
        (root / "tasks").mkdir(parents=True)
        (root / "tasks" / "x-900.json").write_bytes(cs.canonical(rec))
        roots[jitter] = root
    v = sc.compare([spec("n", roots[False], dict(group="static", kind="static")),
                    spec("j", roots[True], dict(group="static", kind="static", jitter="true"))], [("n", "j")])
    for label in ("n", "j"):
        cell = v["sources"][label]["compositions"]["vo4_be12"]["items"]["M2+BE5"]
        assert cell["l_ms"]["mean"] > 0 and cell["ampdu_mean_mpdus"]["mean"] > 1 and cell["rts_attempts"]["mean"] >= 0
        assert cell["frame_completion_p95_ms"]["mean"] is not None and cell["pdb_worst_sta_rate"]["n_none"] == 0
    assert v["inputs"][1]["filter"]["jitter"] == "true" and v["pairs"][0]["rows"][0]["seeds"] == [2]
    # 지터 끔 기록은 jitter=true 필터에 걸리지 않는다
    with pytest.raises(ValueError, match="고른 기록이 없다"):
        sc.load_source(spec("x", roots[False], dict(jitter="true")))
