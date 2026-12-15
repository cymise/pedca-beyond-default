"""결정 118 (라) — 3GPP 일반화 요약(`tr38838_capture`)의 학습 seed n개 일반화와 결정 114 짝("3GPP 학습 − 동결") 시험.

- 동결 n = 5(학습 seed 1–5), 3GPP 학습 n = 3(1–3): 동결 열(칸의 동결 평균·BE·프레임·행동)은 동결 정책 5개 전부, 짝은 두 쪽에 다 있는 seed 1–3만
  (손 계산 — 짝 평균 3개의 t 자유도 2), `retrained.pairing`·md 머리·statistics에 그 사실이 적힌다, 동결 칸의 알고리즘 구간은 자유도 4, audit PASS·
  짝 표시를 지우면 FAIL.
- 동결 n = 3 = 3GPP 학습 n = 3: `pairing` 없음, statistics·md 문구가 이 일반화 전 그대로(자유도 2·"정책 3 × seed 5").
- 거부: 3GPP 학습 seed ⊄ 동결 seed, 동결 계획의 섞인 n.
합성 세계는 `test_eval_tr38838`·`test_menu_rl_s3train_tr`의 것을 그대로 쓴다(정책 수만 바꾼다). n = 3 출력의 바이트 동일은 이 일반화 전 코드와 맞댄
세션 기록으로 확인했다(CHANGELOG 규약상 커밋 본문) — 여기서는 문구를 고정한다.
"""
from __future__ import annotations

import importlib
import math
from pathlib import Path
import shutil
from statistics import mean, stdev

import pytest

from experiments import cwds_screen as cs
from experiments import eval_menu_rl_s3 as ev
from experiments import eval_menu_rl_s3_tr as et
from experiments import eval_menu_rl_s3_trt as trt
from experiments import tr38838_capture as tc

tet = importlib.import_module("test_eval_tr38838")
s3w = importlib.import_module("test_s3_tr38838")
trt_t = importlib.import_module("test_menu_rl_s3train_tr")


def build_eval(root: Path, s3: dict, *, retrained: bool, n: int) -> dict:
    """`test_menu_rl_s3train_tr.build_eval`과 같은 합성 평가 — 정책 수만 알고리즘마다 n개."""
    index = et.tr_index(s3["path"], s3["out"])
    refs_tr = et.tr_gate_references(index)
    pols = tet.fake_policies(n)
    if retrained:
        pols = [dict(p, **trt_t.training_dir(root / "train", p["algo"], p["train_seed"])) for p in pols]
        with tet.synthetic_k15():
            plan = trt.plan_value(pols, tet.fake_refs16(), refs_tr, index, k15_dir="k15", k14_dir="k14", s3tr_plan=s3["path"],
                                  git_commit="a" * 40, sources=trt.source_hashes(), training_traffic=trt.training_traffic_of(pols))
        runner, out = trt, root / "eval_trt"
    else:
        with tet.synthetic_k15():
            plan = et.plan_value(pols, tet.fake_refs16(), refs_tr, index, {}, k15_dir="k15", k14_dir="k14", s3tr_plan=s3["path"],
                                 git_commit="a" * 40, sources=et.source_hashes(), training_traffic=et.training_traffic_of(pols))
        runner, out = et, root / "eval"
    out.mkdir(parents=True)
    (out / ev.PLAN_JSON).write_bytes(cs.canonical(plan))
    cs.atomic_json(out / ev.COMPAT_JSON, dict(status="PASS", plan_sha=runner.plan_sha(plan), comparisons=[
        dict(task_id=t, equal=True, new_result_sha=None) for t in plan["subsets"]["gate"]]))
    for tid in plan["subsets"]["evaluation"]:
        runner.execute(out / ev.PLAN_JSON, out, tid, measure_fn=trt_t.measure_with(1 if retrained else 0), renice=False)
    return dict(out=out, plan=plan)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        tet.patch_all(mp)
        root = tmp_path_factory.mktemp("trn")
        s3 = s3w.build_world(root / "s3")
        f5 = build_eval(root / "f5", s3, retrained=False, n=5)
        f3 = build_eval(root / "f3", s3, retrained=False, n=3)
        r3 = build_eval(root / "r3", s3, retrained=True, n=3)
        kw = dict(skip_crosscheck="합성", reps=200)
        a = tc.summarize(s3["path"], s3["out"], f5["out"], summary_dir=root / "A", eval_retrained=r3["out"],
                         skip_retrained_crosscheck="합성", **kw)
        b = tc.summarize(s3["path"], s3["out"], f3["out"], summary_dir=root / "B", eval_retrained=r3["out"],
                         skip_retrained_crosscheck="합성", **kw)
        code_a, aud_a = tc.audit(s3["path"], s3["out"], f5["out"], summary_path=root / "A" / tc.SUMMARY_JSON,
                                 report=root / "A" / "audit.json", eval_retrained=r3["out"])
        yield dict(root=root, s3=s3, f5=f5, f3=f3, r3=r3, A=a, B=b, code_a=code_a, aud_a=aud_a)


@pytest.fixture
def small(monkeypatch):
    tet.patch_all(monkeypatch)


def _cell(s, variant, scenario, phase):
    return next(c for c in s if (c["variant"], c["scenario"], c["phase"]) == (variant, scenario, phase))


def test_frozen5_retrained3_pairs_only_the_shared_seeds_by_hand(world, small):
    assert world["code_a"] == 0, world["aud_a"]["findings"][:5]
    s = world["A"]
    r = s["retrained"]
    assert r["pairing"]["shared_train_seeds"] == {"dqn": [1, 2, 3], "tabq": [1, 2, 3]}
    assert r["pairing"]["frozen_only_train_seeds"] == {"dqn": [4, 5], "tabq": [4, 5]}
    assert r["pairing"]["frozen_train_seeds"] == {"dqn": [1, 2, 3, 4, 5], "tabq": [1, 2, 3, 4, 5]}
    assert r["statistics"]["minus_frozen"].endswith("frozen-only seeds excluded")
    assert "per algorithm t df 2 over the 3 pair means" in r["statistics"]["minus_frozen"]
    assert "per algorithm df 2," in r["statistics"]["cells"]
    for m in r["minus_frozen"]:
        for algo, b in m["algos"].items():
            if b.get("incomplete"):
                continue
            assert b["train_seeds"] == [1, 2, 3] and set(b["pairs"]) == {"s1", "s2", "s3"} and b["diff"]["df"] == 2
            # 손 계산: 같은 칸의 정책별 값(평가 seed 5개) — 3GPP 학습 칸의 정책 j − 동결 칸의 정책 j, j = 1..3
            ratio_cell = _cell(r["cells"], "beguard", m["scenario"], m["phase"])["algos"][algo]["policies"]
            frozen_cell = _cell(s["cells"], "beguard", m["scenario"], m["phase"])["algos"][algo]["policies"]
            lab = ev.ALGO_LABEL[algo]
            pm = [mean(a - c for a, c in zip(ratio_cell[f"{lab}-s{j}"]["rl_us"], frozen_cell[f"{lab}-s{j}"]["rl_us"]))
                  for j in (1, 2, 3)]
            assert b["diff"]["mean"] == pytest.approx(mean(pm))
            assert b["diff"]["half"] == pytest.approx(4.303 * stdev(pm) / math.sqrt(3))
            assert [b["pairs"][f"s{j}"]["mean"] for j in (1, 2, 3)] == pytest.approx(pm)
            assert b["frozen_mean_us"] == pytest.approx(mean(mean(frozen_cell[f"{lab}-s{j}"]["rl_us"]) for j in (1, 2, 3)))


def test_frozen_columns_use_all_five_policies(world, small):
    s = world["A"]
    assert s["statistics"]["rl"] == ("rl_capture.comparison_block (per policy df 4, per algorithm df 4, two-way bootstrap with "
                                     "common columns)")
    r = s["retrained"]
    for c in r["cells"]:
        f = _cell(s["cells"], c["variant"], c["scenario"], c["phase"])
        for algo, b in c["algos"].items():
            if b.get("incomplete"):
                continue
            assert set(f["algos"][algo]["policies"]) == {f"{ev.ALGO_LABEL[algo]}-s{j}" for j in range(1, 6)}
            assert b["frozen_mean_us"] == pytest.approx(f["algos"][algo]["rl_mean_us"])     # 동결 5개 평균
            assert all(d["df"] == 4 for d in f["algos"][algo]["diffs"].values())             # 동결 알고리즘 구간 자유도 4
            assert all(d["df"] == 2 for d in b["diffs"].values())                            # 3GPP 학습 자유도 2
    a = next(x for x in r["actions"] if x["phase"] == "whole")
    assert a["frozen"]["tabq"]["decisions"] * 3 == a["retrained"]["tabq"]["decisions"] * 5   # 정책 5 대 3 × seed 5
    md = (world["root"] / "A" / tc.SUMMARY_MD).read_text(encoding="utf-8")
    assert ("**짝은 두 쪽에 다 있는 학습 seed 1, 2, 3만**(동결에만 있는 학습 seed 4, 5은 짝에서 뺀다 — 동결 열은 동결 정책 전부)" in md)
    assert "괄호 = 알고리즘 t 구간(학습 seed 3, 자유도 2)." in md and "짝 평균 [t 자유도 2]" in md
    assert "### 행동 분포 (정책 동결 5·3GPP 학습 3 × seed 5의 결정 합" in md


def test_n3_strings_are_the_old_ones_and_no_pairing_note(world, small):
    s = world["B"]
    r = s["retrained"]
    assert "pairing" not in r
    assert s["statistics"]["rl"] == ("rl_capture.comparison_block (per policy df 4, per algorithm df 2, two-way bootstrap with "
                                     "common columns)")
    assert r["statistics"]["cells"] == ("same cell kinds as the frozen columns (decision 97); rl_capture.comparison_block per "
                                        "algorithm (per policy df 4, per algorithm df 2, two-way bootstrap with common columns), "
                                        "boot prefix 71trt")
    assert r["statistics"]["minus_frozen"] == (
        "same algorithm, 3GPP-trained minus frozen (ms): paired by training seed number (same round plan, exploration and "
        "simulation seeds; only the traffic differs), eval seeds common columns; per pair t df 4, per algorithm t df 2 over the "
        "3 pair means, two-way bootstrap of the paired differences (rows = pairs, common columns), boot prefix 71trt-frozen")
    md = (world["root"] / "B" / tc.SUMMARY_MD).read_text(encoding="utf-8")
    assert ("괄호 = 알고리즘 t 구간(학습 seed 3, 자유도 2). 3GPP 학습 − 동결은 같은 알고리즘끼리 학습 seed 번호로 짝(평가 seed 공통 열). "
            "교차 확인 SKIPPED.") in md
    assert "### 3GPP 학습 − 동결 (같은 알고리즘, ms — 짝 평균 [t 자유도 2] · 부트스트랩 2.5–97.5 %)" in md
    assert "### 행동 분포 (정책 3 × seed 5의 결정 합 — 끔 비율 · 상위 항목)" in md and "짝은 두 쪽" not in md
    code, value = tc.audit(world["s3"]["path"], world["s3"]["out"], world["f3"]["out"], summary_path=world["root"] / "B" / tc.SUMMARY_JSON,
                           report=world["root"] / "B" / "audit.json", eval_retrained=world["r3"]["out"])
    assert code == 0, value["findings"][:5]


def test_audit_catches_a_wrong_or_missing_pairing_note(world, small, tmp_path):
    src = world["root"] / "A"
    for mutate, check in ((lambda r: r.pop("pairing"), "retrained pairing note"),
                          (lambda r: r["pairing"]["shared_train_seeds"].update(tabq=[1, 2, 3, 4]), "retrained pairing note"),
                          (lambda r: r["minus_frozen"][0]["algos"]["dqn"]["diff"].update(high=9e9), "minus frozen dqn")):
        d = tmp_path / check.replace(" ", "_") / str(id(mutate))
        shutil.copytree(src, d)
        s = cs.read_json(d / tc.SUMMARY_JSON)
        mutate(s["retrained"])
        cs.atomic_json(d / tc.SUMMARY_JSON, s)
        code, value = tc.audit(world["s3"]["path"], world["s3"]["out"], world["f5"]["out"], summary_path=d / tc.SUMMARY_JSON,
                               report=d / "audit.json", eval_retrained=world["r3"]["out"])
        assert code == 1 and any(f["check"].startswith(check) for f in value["findings"]), (check, value["findings"][:3])
    # 동결 n = 3 요약에 짝 표시를 꾸며 넣어도 FAIL
    d = tmp_path / "B"
    shutil.copytree(world["root"] / "B", d)
    s = cs.read_json(d / tc.SUMMARY_JSON)
    s["retrained"]["pairing"] = dict(world["A"]["retrained"]["pairing"])
    cs.atomic_json(d / tc.SUMMARY_JSON, s)
    code, value = tc.audit(world["s3"]["path"], world["s3"]["out"], world["f3"]["out"], summary_path=d / tc.SUMMARY_JSON,
                           report=d / "audit.json", eval_retrained=world["r3"]["out"])
    assert code == 1 and any(f["check"] == "retrained pairing note" for f in value["findings"])


def test_retrained_seed_outside_the_frozen_set_is_refused(world, small, monkeypatch):
    x = dict(plan=world["f3"]["plan"], splan=cs.read_json(world["s3"]["path"]),
             eplan=cs.read_json(world["s3"]["out"] / "eval_plan.json"))
    plan = cs.read_json(world["r3"]["out"] / ev.PLAN_JSON)
    for p in plan["policies"]:
        if p["train_seed"] == 3:
            p["train_seed"] = 4                                     # 동결 {1, 2, 3}에 없는 4
    monkeypatch.setattr(trt, "load_plan", lambda path: plan)
    with pytest.raises(ValueError, match="부분집합"):
        tc.load_retrained(x, world["r3"]["out"], skip_crosscheck="x")
    # 동결 n = 5 쪽에서는 {1, 2, 4} ⊂ {1..5}라 짝은 받되(짝 = 1, 2, 4), 3GPP 학습 쪽 알고리즘마다 같은 n·같은 집합 확인은 그대로
    x5 = dict(x, plan=world["f5"]["plan"])
    assert tc.pairing_info(world["f5"]["plan"], plan)["shared_train_seeds"] == {"dqn": [1, 2, 4], "tabq": [1, 2, 4]}
    plan["policies"] = [p for p in plan["policies"] if not (p["algo"] == "dqn" and p["train_seed"] == 4)]
    with pytest.raises(ValueError, match="섞인 n"):
        tc.load_retrained(x5, world["r3"]["out"], skip_crosscheck="x")


def test_compare_tool_on_3gpp_folders(world, small):
    """3GPP 동결 6정책 폴더 ↔ 10정책 폴더: 평가 seed 1–3 작업 60개가 같다(합성 세계는 관문 기록을 쓰지 않아 `evaluation` 묶음으로 좁힌다)."""
    from experiments import compare_eval_records as cer

    rep = cer.compare(world["f3"]["out"], world["f5"]["out"], subset="evaluation")
    assert rep["status"] == "PASS" and rep["counts"] == {"identical": 60} and rep["new_only_tasks"] == 40, rep["findings"][:3]
    rep = cer.compare(world["f3"]["out"], world["f5"]["out"])
    assert rep["status"] == "FAIL" and rep["counts"]["record-problem"] == 4            # 관문 기록 없음(합성) — 숨기지 않는다


def test_frozen_plan_with_mixed_n_is_refused(world, small, monkeypatch):
    plan = cs.read_json(world["f5"]["out"] / ev.PLAN_JSON)
    plan["policies"] = [p for p in plan["policies"] if not (p["algo"] == "tabq" and p["train_seed"] == 5)]
    monkeypatch.setattr(et, "load_plan", lambda path: plan)
    with pytest.raises(ValueError, match="섞인 n"):
        tc.load_inputs(world["s3"]["path"], world["s3"]["out"], world["f5"]["out"], skip_crosscheck="x")
