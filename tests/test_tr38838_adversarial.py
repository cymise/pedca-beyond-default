"""결정 71·102 1·2단계 — 적대적 검증(별도 검증 패스)에서 고정한 시험.

구현 쪽 시험과 **다른 seed·조성·시나리오·코드**로 같은 주장을 다시 본다(DESIGN-agent-policy §7.22 "적대적 검증"):

1. 입력 기록 = 실제 generator 큐 = 이 파일의 독립 구현(스펙 문장에서 다시 씀) — 활성 구간이 두 번 다시 시작되는 배치, 극단 seed, 지터 켬/끔,
   불규칙한 step 간격, 끝난 뒤 난수 상태까지.
2. 프레임 지표 세 구현(`tr38838_metrics.frame_metrics`·`tr38838_capture.audit_frames`·이 파일의 단순 구현)이 무작위 합성 결과(늦음·PDB 경계·
   폐기·종료 큐·구간별 모집단)에서 같은 답을 낸다.
3. 감사가 요약 쪽 정의의 흔한 실수(PDB 경계 포함 여부, 코호트 상한 누락)를 잡을 만큼 자료가 경계를 지나는지.
4. 관문 compat-16000의 짧은 시간 축 판을 구현 쪽 시험이 지나지 않은 경로(K14 정적 VO4 M6, K14 전환 BE5 항목, AGILE, K15 정적 끔 VO4)로 —
   PyPy 하위 프로세스(없으면 건너뜀).
5. 입력 기록 다이제스트가 CPython·PyPy에서 같다(PyPy 없으면 건너뜀).
6. 발견 고정: (가) 규칙 항목 (가) 읽기의 거부 경우, (나) 요약이 RL·규칙 계획의 3GPP 일정·규칙 항목을 3GPP S3 상한 평가 계획에서 다시 유도해
   맞대는지.

시험 범위 결정 65 (가). `pedca_sim/`·기존 실험 파일은 읽기만 한다.
"""

from __future__ import annotations

import functools
import json
import math
import random
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from experiments import tr38838_capture as tc
from experiments import tr38838_inputs as tri
from experiments import tr38838_metrics as trm
from pedca_sim import Simulator
from pedca_sim.harness.spec import s3_activity_windows, s3_density_intel, s3_phase_plan
from pedca_sim.rng import RngStreams

REPO = Path(__file__).resolve().parents[1]
PYPY = shutil.which("pypy3")

#: 활성 구간이 STA마다 두 번 다시 시작되고(5–12), 이어진 두 구간이 합쳐지는(5–8: [2.1, 3.5) s) 배치.
MULTI = ((4, 12, 700_000), (12, 12, 700_000), (4, 0, 700_000), (12, 12, 700_000), (8, 12, 700_000))


# ----------------------------------------------------------------------
# 1. 입력 기록 — 독립 구현·실제 generator
# ----------------------------------------------------------------------
def _independent(seed, layout, jitter):
    """스펙 문장에서 다시 쓴 생성기(`tr38838_inputs`·`tr38838_capture`를 쓰지 않는다) → {STA: ([(투입, 바이트)], 끝 난수 상태)}.

    STA마다 활성 구간마다: 위상 = randint(0, 16666) → 프레임 k마다 크기 = normalvariate(10e6/60/8, 10.5 %)를 [50 %, 150 %]에서 기각,
    floor(x + 0.5) → 지터 켬이면 normalvariate(0, 2000)을 [−4000, 4000]에서 기각·floor(x + 0.5) → 도착 = 원점 + 위상 + 4000(켬) +
    (k × 10⁶ + 30) // 60 (+ 지터) — 구간 끝 이상이면 뽑은 뒤 버리고 다음 구간. 조각 1500 B씩, 마지막만 나머지."""
    mean = 10e6 / 60 / 8
    sd = 0.105 * mean
    plan = s3_phase_plan(layout)
    windows = s3_activity_windows(plan)
    whole = [(plan[0].start_us, plan[-1].end_us)]
    streams = RngStreams(seed)
    out = {}
    for sid in range(1, 13):
        rng = streams.traffic(sid)
        rows = []
        for a, b in windows.get(sid, whole):
            phase = rng.randint(0, 16666)
            k = 0
            while True:
                while True:
                    x = rng.normalvariate(mean, sd)
                    if 0.5 * mean <= x <= 1.5 * mean:
                        size = math.floor(x + 0.5)
                        break
                t = (4000 if jitter else 0) + (k * 1_000_000 + 30) // 60
                if jitter:
                    while True:
                        j = rng.normalvariate(0.0, 2000)
                        if -4000 <= j <= 4000:
                            t += math.floor(j + 0.5)
                            break
                at = a + phase + t
                if at >= b:
                    break
                full, rest = divmod(size, 1500)
                rows += [(at, 1500)] * full + ([(at, rest)] if rest else [])
                k += 1
        out[sid] = (rows, rng.getstate())
    return out


def _generator_queues(config, step_us):
    """실제 TrafficGenerator·ActivityGate — segment마다 첫 틱, `step_us` 간격, 마지막 틱에 step(구현 쪽 시험의 '처음·끝'과 다른 간격)."""
    sim = Simulator(config)
    gate = sim._activity
    edges = sorted({0, config.sim_time} | (set(gate._edges) if gate is not None else set()))
    for start, stop in zip(edges, edges[1:]):
        targets = gate.segment(start, config.sim_time)[0] if gate is not None else sim.stations
        for now in sorted(set(range(start, stop, step_us)) | {start, stop - 1}):
            for sta in targets:
                sim.traffic.step(sta, now)
    return {sta.id: [(f.enqueue_time, f.payload_bytes) for f in sta.edcafs["VO"].queue]
            for sta in sim.non_ap_stations if sta.vo_enabled}, sim


def _spec(layout, jitter):
    base = s3_density_intel(layout, vo_msdu_bytes=tri.NOMINAL_FRAME_BYTES, window_us=100_000, warmup_windows=1, name="adv")
    return replace(base, build=functools.partial(tri._build_tr38838, build=base.build, jitter=jitter))


@pytest.mark.parametrize("jitter", (False, True))
@pytest.mark.parametrize("seed", (0, 97, 2**31 - 1))
@pytest.mark.parametrize("which", ("multi", "S3b"))
def test_records_equal_generator_and_independent_spec(which, seed, jitter):
    layout = MULTI if which == "multi" else tri.s3_layout("S3b", episode_us=2_400_000, warmup_us=100_000,
                                                            window_us=100_000)
    actual, sim = _generator_queues(_spec(layout, jitter).build(seed), 4_999)
    streams = RngStreams(seed)
    records, frames = tri.input_data(seed, layout, jitter=jitter, streams=streams)
    indep = _independent(seed, layout, jitter)
    for sid in tri.VO_IDS:
        mine = [(r["enqueue_us"], r["size_bytes"]) for r in records if r["sta_id"] == sid]
        assert actual.get(sid, []) == mine == indep[sid][0], sid
        assert sim.streams.traffic(sid).getstate() == streams.traffic(sid).getstate() == indep[sid][1], sid
    # 프레임 레코드의 구간 원점·격자 번호가 실제 재시작과 맞다(두 번째 활성 구간은 k = 0부터).
    if which == "multi":
        f5 = [f for f in frames if f["sta_id"] == 5]
        assert sorted({f["span_start_us"] for f in f5}) == [700_000, 2_100_000]
        assert min(f["grid_index"] for f in f5 if f["span_start_us"] == 2_100_000) == 0


def test_input_digest_is_the_same_on_pypy():
    if PYPY is None:
        pytest.skip("pypy3이 없다")
    code = ("import sys, hashlib, json; sys.path.insert(0, %r); from experiments import tr38838_inputs as tri; h = hashlib.sha256()\n"
            "for seed in (0, 55, 99991):\n"
            "    for sc in ('S3a', 'S3b'):\n"
            "        for j in (False, True):\n"
            "            r, f = tri.input_data(seed, tri.s3_layout(sc), jitter=j)\n"
            "            h.update(json.dumps([r, f], sort_keys=True).encode())\n"
            "print(h.hexdigest())") % str(REPO)
    import sys

    a = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    b = subprocess.run([PYPY, "-c", code], capture_output=True, text=True, check=True, timeout=600).stdout.strip()
    assert a == b and len(a) == 64


# ----------------------------------------------------------------------
# 2·3. 프레임 지표 — 세 구현
# ----------------------------------------------------------------------
SHORT = dict(episode_us=600_000, warmup_us=100_000, window_us=100_000)
PDB, TARGET = tri.PDB_US, tri.PDB_TARGET


def _synthetic(seed, drops):
    """S3a 짧은 축의 실제 입력 + 무작위 결과(FIFO·성공 시각 단조, 경계 지연 PDB−1·PDB·PDB+1 포함, 끝 이후는 종료 큐, 선택적 폐기)."""
    layout = tri.s3_layout("S3a", **SHORT)
    records, frames = tri.input_data(seed, layout)
    spec = tri.make_s3_scenario("S3a", traffic=tri.TRAFFIC_TR38838M1, **SHORT)
    phases = [dict(label=p.label, start_us=p.start_us, end_us=p.end_us, sta_ids=list(p.kpi_sta_ids)) for p in spec.phases]
    rng = random.Random(1000 + seed)
    succ = {s: [] for s in tri.VO_IDS}
    queued = {s: [] for s in tri.VO_IDS}
    dropped = {s: [] for s in tri.VO_IDS}
    last, frame_delay = {}, {}
    n_of = {(f["sta_id"], f["frame_id"]): f["n_fragments"] for f in frames}
    for r in records:  # 레코드는 STA별 FIFO 순서
        s, key = r["sta_id"], (r["sta_id"], r["frame_id"])
        if queued[s]:
            queued[s].append((r["enqueue_us"], r["size_bytes"]))
            continue
        if drops and rng.random() < 0.004:
            dropped[s].append((r["enqueue_us"], r["size_bytes"]))
            continue
        # 프레임마다 지연 하나(대부분 작고, 가끔 PDB 경계 PDB − 1·PDB·PDB + 1과 큰 지연) — 마지막 조각이 epoch + 그 지연에 끝난다.
        # 성공 시각은 STA 안에서 단조(앞 조각보다 이르지 않다).
        if key not in frame_delay:
            frame_delay[key] = rng.choices((300, 2_000, 9_000, PDB - 1, PDB, PDB + 1, 41_000, 70_000),
                                           weights=(30, 30, 20, 4, 4, 4, 2, 1))[0]
            end = SHORT["episode_us"]
            if end - PDB - 40_000 <= r["epoch_us"] < end - PDB and r["sta_id"] % 3 == 0:
                frame_delay[key] = 70_000  # 코호트 안에서 끝까지 미전달(불만족 — 미전달)
            elif r["epoch_us"] >= end - PDB:
                frame_delay[key] = 41_000  # 코호트 밖(끝 − PDB 이후) 종료 큐
        done = max(r["epoch_us"] + frame_delay[key] - 10 * (n_of[key] - 1 - r["fragment_id"]), last.get(s, 0))
        if done >= SHORT["episode_us"]:
            queued[s].append((r["enqueue_us"], r["size_bytes"]))
            continue
        succ[s].append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=done))
        last[s] = done
    return records, frames, phases, succ, queued, dropped


def _p95(xs):
    xs = sorted(xs)
    if not xs:
        return None
    rank = 0.95 * (len(xs) - 1)
    lo, hi = math.floor(rank), math.ceil(rank)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (rank - lo))


def _naive(records, frames, phases, succ, queued, dropped):
    """정의 문장 그대로의 단순 구현 — {구간: (완료 최악 p95 | None, PDB 최악, 목표 충족 비율, 합산, 늦음, 폐기, 미전달)}."""
    outcome = {}
    for s, rows in succ.items():
        for x in rows:
            outcome.setdefault((s, x["enqueue_us"]), []).append(x["success_us"])
    for table, tag in ((dropped, "drop"), (queued, "queue")):
        for s, rows in table.items():
            for e, _ in rows:
                outcome.setdefault((s, e), []).append(tag)
    any_drop = any(dropped.values())
    pop = sorted({s for p in phases for s in p["sta_ids"]})
    ranges = [("whole", SHORT["warmup_us"], SHORT["episode_us"], pop)] + \
        [(p["label"], p["start_us"], p["end_us"], p["sta_ids"]) for p in phases]
    out = {}
    for label, a, b, stas in ranges:
        per_c = {s: [] for s in stas}
        per_p = {s: [0, 0] for s in stas}
        late = drop = undel = 0
        for f in frames:
            s, e = f["sta_id"], f["epoch_us"]
            if s not in per_c:
                continue
            o = outcome[(s, e)]
            assert len(o) == f["n_fragments"]
            ok = all(isinstance(x, int) for x in o)
            if a <= e < b and ok:
                per_c[s].append(max(o) - e)
            if a <= e < min(b, SHORT["episode_us"] - PDB):
                per_p[s][0] += 1
                if "drop" in o:
                    drop += 1
                elif not ok:
                    undel += 1
                elif max(o) - e > PDB:
                    late += 1
                else:
                    per_p[s][1] += 1
        vals = [_p95(v) for v in per_c.values()]
        fc = None if any_drop or None in vals else max(vals)
        rates = [y / x for x, y in per_p.values() if x]
        cohort = sum(x for x, _ in per_p.values())
        out[label] = (fc, min(rates) if rates else None, sum(r >= TARGET for r in rates) / len(rates) if rates else None,
                      sum(y for _, y in per_p.values()) / cohort if cohort else None, late, drop, undel)
    return out


def _nan_none(x):
    return None if isinstance(x, float) and math.isnan(x) else x


@pytest.mark.parametrize("drops", (False, True))
@pytest.mark.parametrize("seed", range(1, 9))
def test_frame_metrics_three_implementations_agree(seed, drops):
    records, frames, phases, succ, queued, dropped = _synthetic(seed, drops)
    fm = trm.frame_metrics(records, frames, succ, queued, dropped, phases=phases, warmup_us=SHORT["warmup_us"],
                           episode_us=SHORT["episode_us"], pdb_us=PDB, target=TARGET)
    frags = dict(sta_id=[], enqueue_us=[], success_us=[])
    for s in tri.VO_IDS:
        rows = [(x["enqueue_us"], x["success_us"]) for x in succ[s]] + [(e, -2) for e, _ in dropped[s]] + \
            [(e, -1) for e, _ in queued[s]]
        for e, t in rows:
            frags["sta_id"].append(s)
            frags["enqueue_us"].append(e)
            frags["success_us"].append(t)
    regen = [dict(sta_id=f["sta_id"], frame_id=f["frame_id"], epoch_us=f["epoch_us"], n=f["n_fragments"]) for f in frames]
    au = tc.audit_frames(regen, frags, warmup_us=SHORT["warmup_us"], episode_us=SHORT["episode_us"], phases=phases,
                         pdb_us=PDB, target=TARGET)
    nv = _naive(records, frames, phases, succ, queued, dropped)
    assert not au["problems"] and au["any_drop"] is drops
    for label in ["whole"] + [p["label"] for p in phases]:
        pdb = fm["pdb_whole"] if label == "whole" else fm["pdb_by_phase"][label]
        if drops:
            fc = None
        elif label == "whole":
            fc = _nan_none(fm["frame_completion"]["worst_sta_group_completion_p95_us"])
        else:
            fc = _nan_none(fm["frame_completion_by_phase"][label]["worst_sta_frame_completion_p95_us"])
        got = (fc, pdb["worst_sta_rate"], pdb["fraction_sta_meeting_target"], pdb["pooled_rate"],
               pdb["unsatisfied"]["late"], pdb["unsatisfied"]["dropped"], pdb["unsatisfied"]["undelivered"])
        a = au["values"][label]
        assert got == nv[label], label
        assert (a["fc"], a["worst"], a["frac"], a["pooled"]) == nv[label][:4], label
    # 자료가 경계를 실제로 지난다(감사가 경계 실수를 잡을 수 있으려면): 정확히 PDB인 만족·PDB+1인 늦음·끝 − PDB 이후 프레임·종료 큐.
    on_budget = sum(1 for s in tri.VO_IDS for x in succ[s] for f in frames
                    if f["sta_id"] == s and f["epoch_us"] == x["enqueue_us"] and x["success_us"] - f["epoch_us"] == PDB)
    assert on_budget > 0 and nv["whole"][4] > 0 and nv["whole"][6] > 0 and any(queued.values())
    assert any(f["epoch_us"] >= SHORT["episode_us"] - PDB for f in frames)


def test_audit_definition_differs_from_common_mistakes():
    """감사의 PDB가 '경계 제외(< PDB)'·'코호트 상한 없음' 두 흔한 실수와 다른 답을 낸다 — 요약 쪽이 그렇게 틀리면 audit FAIL."""
    records, frames, phases, succ, queued, dropped = _synthetic(3, False)
    pooled = trm.frame_metrics(records, frames, succ, queued, dropped, phases=phases, warmup_us=SHORT["warmup_us"],
                               episode_us=SHORT["episode_us"], pdb_us=PDB, target=TARGET)["pdb_whole"]["pooled_rate"]
    strict = trm.frame_metrics(records, frames, succ, queued, dropped, phases=phases, warmup_us=SHORT["warmup_us"],
                               episode_us=SHORT["episode_us"], pdb_us=PDB - 1, target=TARGET)["pdb_whole"]
    no_horizon = trm.pdb_satisfaction(frames, trm.frame_outcomes(records, succ, dropped, queued),
                                      [dict(label="w", start_us=SHORT["warmup_us"], end_us=SHORT["episode_us"] + PDB,
                                            sta_ids=list(tri.VO_IDS))],
                                      episode_us=SHORT["episode_us"] + PDB, pdb_us=PDB, target=TARGET)["w"]
    assert strict["pooled_rate"] != pooled and no_horizon["pooled_rate"] != pooled


# ----------------------------------------------------------------------
# 4. 관문 compat-16000 — 구현 쪽 시험이 지나지 않은 경로(PyPy)
# ----------------------------------------------------------------------
COMPAT_SCRIPT = r"""
import json, sys
sys.path.insert(0, %(repo)r)
from experiments import cwds_screen as cs, s3_menu_v2 as m, s3_menu_v2_off as off, s3_tr38838 as st
SG = dict(episode_us=300_000, warmup_us=100_000)
TG = dict(episode_us=600_000, warmup_us=100_000, window_us=100_000)
gate = dict(traffic=st.SPREAD, jitter=False, stage="gate", group="gate")
ids = lambda t: dict(t, task_id="x-901", task_key="k2")
strip = lambda r: st._jl({k: v for k, v in r.items() if k != "task"})
out = {}
t = ids(dict(m._static_task(16000, "vo4_be12", cs.M6, 3), **SG))
a, b = m.measure(t), st.measure(dict(t, **gate))
out["k14-static-vo4-M6"] = strip(a[0]) == strip(b[0]) and st._jl(a[1]) == st._jl(b[1])
t = ids(dict(m._transition_task("selection", 16000, "S3b", 2, item=cs.M4 + m.BE5_SUFFIX), **TG))
s = [cs.M4 + m.BE5_SUFFIX] * 3
a, b = m.measure(t, s), st.measure(dict(t, schedule=s, **gate), s)
out["k14-trans-S3b-M4be5"] = strip(a[0]) == strip(b[0]) and st._jl(a[1]) == st._jl(b[1])
t = ids(dict(m._transition_task("evaluation", 16000, "S3a", 20, policy="AGILE-HIGH"), **TG))
a, b = off.measure(t, None), st.measure(dict(t, **gate), None)
out["k15-eval-agile-high"] = strip(a[0]) == strip(b[0]) and st._jl(a[1]) == st._jl(b[1])
t = ids(dict(off.static_off_task(16000, "vo4_be12", 2, stage="replay"), **SG))
a, b = off.measure(t), st.measure(dict(t, **gate))
out["k15-static-off-vo4"] = strip(a[0]) == strip(b[0]) and st._jl(a[1]) == st._jl(b[1])
print(json.dumps(out))
"""


def test_compat16000_other_paths_on_pypy():
    """사본의 16000 B 경로 = 원래 경로 — K14 정적 VO4 M6(켬 사본·VO4 모집단), K14 전환 S3b M4+BE5(끔을 아는 이름 여섯이 K14 항목에서
    같음), K15 AGILE-HIGH 평가(AGILE 경로), K15 정적 끔 VO4(결정 72 파생 원문). 결과(`task` 빼고)·RL 부가 파일이 바이트 단위로 같다."""
    if PYPY is None:
        pytest.skip("pypy3이 없다")
    proc = subprocess.run([PYPY, "-c", COMPAT_SCRIPT % dict(repo=str(REPO))], capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-3000:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out and all(out.values()), out


# ----------------------------------------------------------------------
# 6. 발견 고정 — 응용 모델 일반화 audit의 규칙 확인(16000 B `rl_rule_capture` audit에는 있고 3GPP audit에 빠져 있던 것)
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def gen_world(tmp_path_factory):
    """`test_eval_tr38838`의 합성 전 과정(3GPP S3 상한 → RL·규칙 → 요약 → audit)을 그대로 만든다."""
    import importlib

    tev = importlib.import_module("test_eval_tr38838")
    with pytest.MonkeyPatch.context() as mp:
        tev.patch_all(mp)
        root = tmp_path_factory.mktemp("advgen")
        s3 = tev.s3t.build_world(root / "s3")
        yield dict(tev=tev, s3=s3, eval=tev.build_eval_world(root, s3))


def _resign(out: Path, tid: str, mutate) -> None:
    """기록 하나를 바꾸고 SHA·요약의 기록 SHA를 맞춘다(audit의 SHA 확인을 지나 내용 확인까지 가게)."""
    from experiments import cwds_screen as cs

    path = out / "tasks" / f"{tid}.json"
    rec = cs.read_json(path)
    mutate(rec["result"])
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    path.write_bytes(cs.canonical(rec))
    summary = json.loads((out / "summary" / tc.SUMMARY_JSON).read_text())
    summary["eval"]["records"][tid] = rec["result_sha"]
    cs.atomic_json(out / "summary" / tc.SUMMARY_JSON, summary)


def test_generalization_audit_checks_rule_decisions(gen_world, tmp_path):
    """규칙 기록의 결정 행이 규칙(본 활성 수)과 다르거나 결정 수가 다르면 audit FAIL — 16000 B 규칙 audit(결정 106)와 같은 확인."""
    with pytest.MonkeyPatch.context() as mp:
        gen_world["tev"].patch_all(mp)
        e = gen_world["eval"]
        assert e["audit_code"] == 0, e["audit"]["findings"][:5]
        tid = e["plan"]["subsets"]["rule"][0]
        out = tmp_path / "eval"
        shutil.copytree(e["out"], out)

        def flip(res):
            row = res["decisions"][0]
            row["label"] = next(t["rule"] for t in e["plan"]["tasks"] if t["task_id"] == tid)["off_label"] \
                if row["label"] != next(t["rule"] for t in e["plan"]["tasks"] if t["task_id"] == tid)["off_label"] \
                else "x"

        _resign(out, tid, flip)
        code, value = tc.audit(gen_world["s3"]["path"], gen_world["s3"]["out"], out)
        assert code == 1 and any(f["check"] == f"rule decisions {tid}" for f in value["findings"]), value["findings"][:5]
        out2 = tmp_path / "eval2"
        shutil.copytree(e["out"], out2)
        _resign(out2, tid, lambda res: res["decisions"].pop())
        code, value = tc.audit(gen_world["s3"]["path"], gen_world["s3"]["out"], out2)
        assert code == 1 and any(f["check"] == f"rule decisions {tid}" for f in value["findings"])


def test_generalization_audit_rederives_tr38838_rule_items(gen_world, tmp_path):
    """규칙 (가) 항목 = 3GPP S3 상한 평가 계획의 P2 일정에서 audit가 따로 읽은 항목(활성 수 문턱으로 조성을 가른다). 계획의 항목이 다르면 FAIL."""
    from experiments import cwds_screen as cs

    with pytest.MonkeyPatch.context() as mp:
        gen_world["tev"].patch_all(mp)
        e = gen_world["eval"]
        out = tmp_path / "eval"
        shutil.copytree(e["out"], out)
        plan = cs.read_json(out / "plan.json")
        item = plan["rule_items"]["tr38838"]["beguard"]
        other = next(x for x in tc_items() if x not in (item["on_label"], item["off_label"]))
        item["on_label"] = other
        for t in plan["tasks"]:
            if t.get("rule_item_source") == "tr38838" and t["variant"] == "beguard":
                t["rule"]["on_label"] = other
        (out / "plan.json").unlink()
        (out / "plan.json").write_bytes(cs.canonical(plan))
        # 계획이 처음부터 그 항목으로 만들어진 경우를 흉내 낸다 — 기록의 작업·결정 행도 그 항목대로(작업 대조·결정 확인은 지난다).
        tasks = {t["task_id"]: t for t in plan["tasks"]}
        for tid in plan["subsets"]["rule"]:
            if tasks[tid]["rule_item_source"] != "tr38838" or tasks[tid]["variant"] != "beguard":
                continue
            path = out / "tasks" / f"{tid}.json"
            rec = cs.read_json(path)
            rec["task"] = tasks[tid]

            def relabel(res, task=tasks[tid]):
                res["task"] = task
                r = task["rule"]
                for row in res["decisions"]:
                    row["label"] = r["off_label"] if row["active_pedca"] >= r["threshold"] else r["on_label"]

            path.write_bytes(cs.canonical(rec))
            _resign(out, tid, relabel)
        code, value = tc.audit(gen_world["s3"]["path"], gen_world["s3"]["out"], out)
        checks = {f["check"] for f in value["findings"]}
        assert code == 1 and "rule items tr38838 beguard" in checks, value["findings"][:5]
        assert not any(c.startswith(("task ", "rule decisions ", "rule item rule-")) for c in checks), sorted(checks)[:5]


def tc_items():
    from experiments import s3_tr38838 as st

    return list(st.ITEMS)
