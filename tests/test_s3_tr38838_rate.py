"""3GPP TR 38.838 Model 1 전송률 선택(결정 118 (나) — `tr38838_inputs` `rate_mbps`, `s3_tr38838 plan --rate-mbps 20`, 기본 10)의 회귀 검사.

1. 기본(10 Mbps)은 바뀌지 않는다 — 입력 기록·`params()`·크기 표본 다이제스트(전송률 인자 전 코드 4b048cd에서 잰 값), 계획·설계 SHA(결정 116
   이전 값 그대로), 시나리오 이름·플로우 객체. 명시한 `rate_mbps=10` = 인자 없음.
2. 20 Mbps 프레임 크기: 평균·표준편차·범위 [50 %, 150 %]·조각 수(평균 ≈ 28, 최대 42), 같은 seed면 10 Mbps와 같은 도착·같은 난수 소비(크기만
   약 2배), 다른 전송률 거부.
3. 20 Mbps 계획 모양(3GPP 작업 전부 `rate_mbps = 20`, 관문 그대로, 설계 결정 118, SHA 다름)과 지터 + 전송률 계획, CLI `plan --dry-run --rate-mbps 20`.
4. `load_plan`·기록 검증은 전송률이 하나라도 어긋나면 거부(계획 ↔ 작업 ↔ 기록 ↔ 실제 플로우). 빌더는 20 Mbps 플로우(시뮬레이션 없이).
5. 짧은 실제 실행(정적·전환 0.2–0.3 s) — 입력 기록 = 실제 큐 투입, 비교 스크립트(`tr38838_static_compare.py`)가 20 Mbps 기록을 읽는다.
6. 합성 전 과정(짧은 시간 축): 20 Mbps 계획으로 관문 → compat → 정적 선택 → (전환 → freeze → 평가 → 교차 확인 → summarize → audit PASS),
   기본 계획과 섞이지 않음, 요약 표시 "20 Mbps". 하류 RL·규칙 평가 러너는 20 Mbps 계획을 거부한다.
"""
from __future__ import annotations

import copy
import json
import math
import random
import shutil
from dataclasses import replace

import pytest

import test_eval_tr38838 as TE
import test_menu_rl_s3train_tr as TT
import test_s3_tr38838 as T
import test_s3_tr38838_jitter as J
import test_tr38838_adversarial as TA
from experiments import cwds_screen as cs
from experiments import tr38838_capture as tc
from experiments import eval_menu_rl_s3_tr as et
from experiments import eval_menu_rl_s3_trt as trt
from experiments import s3_tr38838 as st
from experiments import tr38838_inputs as tri
from experiments import tr38838_static_compare as sc

R20 = 20

#: 전송률 인자 전 코드(4b048cd)에서 잰 기본 경로 다이제스트 — `cs.sha(cs.canonical([조각 레코드, 프레임 레코드]))`.
#: (seed, 구간 배치, 지터) → 다이제스트. 바뀌면 기본 10 Mbps 입력 기록이 바뀐 것이다.
PRE118_INPUTS = {
    (1, ((12, 0, 3_000_000),), False): "c54fa531e576469301eb463e60158d533c4ca896034286f3d86b7d27e9f8c909",
    (2, ((4, 12, 3_000_000),), False): "10ab6fa00e39d164da13b27bf413b519f2cee079e7ffe318fbb5c731926878a2",
    (3, ((12, 12, 1_000_000), (12, 0, 1_000_000), (12, 12, 1_000_000)), False):
        "2965bd286e9c0eea55be1a319c406ad7edcbb5d8e4c253727e65165464c0603f",
    (2, ((12, 12, 3_000_000),), True): "beaa74be4ced240ebe8c48058271e79085a80cd7fe9a9f15ea9827ab9151a2d9",
}
PRE118_PARAMS = {False: "780c588af55e53873730081a4f4a7b09ad33e1a93565b9c924353da16b26734f",
                 True: "3306e17ef26a9a0571ea5bcd748b064ce24997e621ba0327c62823f548d31f18"}
#: `random.Random(7)`에서 `draw_frame_bytes` 2,000번(기본 전송률).
PRE118_DRAWS = "d03c7fe1b618c2c812696188310a8a9092d621f32ab84b00b4f5939510519c5f"


def _sha(value) -> str:
    return cs.sha(cs.canonical(value))


# ----------------------------------------------------------------------
# 1. 기본(10 Mbps)은 그대로
# ----------------------------------------------------------------------
def test_default_inputs_params_and_draws_are_byte_identical_to_pre118():
    assert (tri.DEFAULT_RATE_MBPS, tri.OPTIONAL_RATE_MBPS, tri.RATES_MBPS) == (10, 20, (10, 20)) and tri.RATE_BPS == 10_000_000
    for (seed, layout, jitter), digest in PRE118_INPUTS.items():
        recs, frames = tri.input_data(seed, layout, jitter=jitter)
        assert _sha([recs, frames]) == digest
        assert tri.input_data(seed, layout, jitter=jitter, rate_mbps=10) == (recs, frames)
    for jitter, digest in PRE118_PARAMS.items():
        assert _sha(tri.Tr38838Model1Flow(jitter).params()) == digest
        assert tri.Tr38838Model1Flow(jitter) == tri.Tr38838Model1Flow(jitter, rate_mbps=10)
    rng = random.Random(7)
    assert _sha([tri.draw_frame_bytes(rng) for _ in range(2000)]) == PRE118_DRAWS
    rng = random.Random(7)
    assert _sha([tri.draw_frame_bytes(rng, 10) for _ in range(2000)]) == PRE118_DRAWS
    assert tri.frame_size_params() == (tri.MEAN_FRAME_BYTES, tri.SIZE_STD_BYTES, tri.SIZE_MIN_BYTES, tri.SIZE_MAX_BYTES)
    assert tri.nominal_frame_bytes() == tri.NOMINAL_FRAME_BYTES == 20_833 and tri.rate_tag() == "" and tri.rate_tag(10) == ""
    assert tri.traffic_suffix(False) == "-tr38838m1" and tri.traffic_suffix(True) == "-tr38838m1-jitter"


def test_default_plan_is_byte_identical_and_rate_10_equals_no_argument():
    assert st.RATE_MBPS == 10 and st.RATES_MBPS == (10, 20) and st.RATE_DECISIONS == ["118"]
    assert _sha(st.plan_value("a" * 40, {"x": "y"}, None)) == J.PRE116_PLAN_SHA_NO_REFS
    assert _sha(st.plan_value("a" * 40, {"x": "y"}, T.fake_refs())) == J.PRE116_PLAN_SHA_FAKE_REFS
    assert _sha(st.design()) == J.PRE116_DESIGN_SHA
    refs = T.fake_refs()
    base = st.plan_value("a" * 40, {"x": "y"}, refs)
    assert st.plan_value("a" * 40, {"x": "y"}, refs, rate_mbps=10) == base
    assert st.enumerate_tasks(refs, False, 10) == st.enumerate_tasks(refs) and st.design(False, 10) == st.design()
    assert st.traffic_spec(st.TRAFFIC, False, 10) == st.traffic_spec() and set(st.traffic_spec()) == {"name", "jitter", "params"}
    assert st.create_plan(None, dry_run=True, rate_mbps=10) == st.create_plan(None, dry_run=True)
    assert all("rate_mbps" not in t for t in base["tasks"]) and st.plan_rate_mbps(base) == 10


def test_default_scenario_names_and_flows_are_unchanged():
    spec = tri.make_static_scenario(4, 12, traffic=tri.TRAFFIC_TR38838M1, episode_us=200_000, warmup_us=100_000)
    assert spec.name == "tr38838m1-vo4be12-random-t200000-wu100000"
    assert spec.build(1).bss[0].vo_flows == (tri.Tr38838Model1Flow(False),)
    s3 = tri.make_s3_scenario("S3a", traffic=tri.TRAFFIC_TR38838M1)
    assert s3.name == "S3a-tr38838m1"
    assert tri.make_s3_scenario("S3b", traffic=tri.TRAFFIC_TR38838M1, jitter=True).name == "S3b-tr38838m1-jitter"


# ----------------------------------------------------------------------
# 2. 20 Mbps 프레임 크기
# ----------------------------------------------------------------------
def test_20mbps_frame_size_rule():
    mean, std, low, high = tri.frame_size_params(R20)
    assert mean == 20_000_000 / 60 / 8 == 2 * tri.MEAN_FRAME_BYTES
    assert (std, low, high) == (0.105 * mean, 0.5 * mean, 1.5 * mean) and high == 62_500.0
    assert math.isclose(mean, 41_666.666666, rel_tol=1e-9) and tri.nominal_frame_bytes(R20) == 41_667
    rng = random.Random(118)
    sizes = [tri.draw_frame_bytes(rng, R20) for _ in range(20_000)]
    m = sum(sizes) / len(sizes)
    sd = math.sqrt(sum((x - m) ** 2 for x in sizes) / (len(sizes) - 1))
    # 대칭 절단(±4.76σ)이라 절단 뒤 평균 = 평균, 표준편차는 절단 전 값과 거의 같다(표준오차 ≈ 31 B → 허용 150 B, 표준편차 ±3 %).
    assert abs(m - mean) < 150 and abs(sd - std) / std < 0.03
    assert min(sizes) >= math.floor(low + 0.5) and max(sizes) <= high and type(sizes[0]) is int
    frags = [len(tri.fragment_sizes(x)) for x in sizes]
    assert 27.5 < sum(frags) / len(frags) < 29.2 and max(frags) <= 42 and min(frags) >= 14
    # 가장 큰 프레임(62,500 B) = 1500 B × 41 + 1000 B = 조각 42개
    assert tri.fragment_sizes(62_500) == [1500] * 41 + [1000]


def test_20mbps_same_seed_same_arrivals_and_random_consumption():
    """표준화한 절단 범위가 두 전송률에서 같아(±0.5/0.105σ) 같은 seed면 기각 횟수·난수 소비가 같다 → 도착 시각·프레임 수가 같고 크기만 약 2배
    (연속값은 정확히 2배, 정수 반올림 차 ±1 B). 10·20 Mbps 짝 비교가 같은 도착 위에 있다는 뜻(CRN)."""
    for layout, jitter in (((12, 0, 3_000_000),), False), (tri.s3_layout("S3b", episode_us=3_000_000, warmup_us=500_000,
                                                                        window_us=500_000), True):
        _, f10 = tri.input_data(2, layout, jitter=jitter)
        _, f20 = tri.input_data(2, layout, jitter=jitter, rate_mbps=R20)
        assert [(f["sta_id"], f["frame_id"], f["epoch_us"], f["grid_index"]) for f in f10] == \
            [(f["sta_id"], f["frame_id"], f["epoch_us"], f["grid_index"]) for f in f20]
        assert all(abs(b["frame_bytes"] - 2 * a["frame_bytes"]) <= 1 for a, b in zip(f10, f20))
        assert sum(f["n_fragments"] for f in f20) > 1.8 * sum(f["n_fragments"] for f in f10)
    recs, frames = tri.input_data(5, tri.static_layout(4, 12, 1_000_000), rate_mbps=R20)
    by = {}
    for r in recs:
        by.setdefault((r["sta_id"], r["frame_id"]), []).append(r)
    for f in frames:
        rows = by[(f["sta_id"], f["frame_id"])]
        assert len(rows) == f["n_fragments"] and sum(r["size_bytes"] for r in rows) == f["frame_bytes"]
        assert {r["enqueue_us"] for r in rows} == {f["epoch_us"]}  # 묶음 도착(20 Mbps에서도 조각 전부 같은 틱)


def _independent20(seed, layout, jitter):
    """스펙 문장에서 다시 쓴 20 Mbps 생성기(`tr38838_inputs`를 쓰지 않는다 — `test_tr38838_adversarial._independent`의 평균만 20e6/60/8)
    → {STA: ([(투입, 바이트)], 끝 난수 상태)}."""
    from pedca_sim.harness.spec import s3_activity_windows, s3_phase_plan
    from pedca_sim.rng import RngStreams

    mean = 20e6 / 60 / 8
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


@pytest.mark.parametrize("jitter", (False, True))
@pytest.mark.parametrize("seed", (0, 97))
@pytest.mark.parametrize("which", ("multi", "S3b"))
def test_20mbps_records_equal_generator_and_two_independent_specs(which, seed, jitter):
    """20 Mbps 입력 기록 = 실제 TrafficGenerator 큐(활성 구간 재시작 포함) = 스펙에서 다시 쓴 생성기 = 감사용 독립 구현
    (`tr38838_capture.regenerate_inputs` — 계획에 실린 `params`만으로), 끝 난수 상태까지."""
    layout = TA.MULTI if which == "multi" else tri.s3_layout("S3b", episode_us=2_400_000, warmup_us=100_000, window_us=100_000)
    from pedca_sim.harness.spec import s3_density_intel
    from pedca_sim.rng import RngStreams
    import functools

    base = s3_density_intel(layout, vo_msdu_bytes=tri.nominal_frame_bytes(R20), window_us=100_000, warmup_windows=1, name="adv20")
    spec = replace(base, build=functools.partial(tri._build_tr38838, build=base.build, jitter=jitter, rate_mbps=R20))
    actual, sim = TA._generator_queues(spec.build(seed), 4_999)
    streams = RngStreams(seed)
    records, frames = tri.input_data(seed, layout, jitter=jitter, rate_mbps=R20, streams=streams)
    indep = _independent20(seed, layout, jitter)
    regen, rframes = tc.regenerate_inputs(tri.Tr38838Model1Flow(jitter, rate_mbps=R20).params(), seed, tri._spans_by_sta(layout))
    assert regen == records and [(f["sta_id"], f["frame_id"], f["epoch_us"], f["n"], f["bytes"]) for f in rframes] == \
        [(f["sta_id"], f["frame_id"], f["epoch_us"], f["n_fragments"], f["frame_bytes"]) for f in frames]
    for sid in tri.VO_IDS:
        mine = [(r["enqueue_us"], r["size_bytes"]) for r in records if r["sta_id"] == sid]
        assert actual.get(sid, []) == mine == indep[sid][0], sid
        assert sim.streams.traffic(sid).getstate() == streams.traffic(sid).getstate() == indep[sid][1], sid
    assert max(f["n_fragments"] for f in frames) > 30  # 20 Mbps 조각 수 영역(10 Mbps 최대는 21)


def test_20mbps_input_digest_is_the_same_on_pypy():
    if TA.PYPY is None:
        pytest.skip("pypy3이 없다")
    import subprocess
    import sys

    code = ("import sys, hashlib, json; sys.path.insert(0, %r); from experiments import tr38838_inputs as tri; h = hashlib.sha256()\n"
            "for seed in (0, 55):\n"
            "    for j in (False, True):\n"
            "        r, f = tri.input_data(seed, tri.s3_layout('S3b'), jitter=j, rate_mbps=20)\n"
            "        h.update(json.dumps([r, f], sort_keys=True).encode())\n"
            "        r, f = tri.input_data(seed, tri.static_layout(12, 0, tri.EPISODE_US), jitter=j, rate_mbps=20)\n"
            "        h.update(json.dumps([r, f], sort_keys=True).encode())\n"
            "print(h.hexdigest())") % str(TA.REPO)
    a = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    b = subprocess.run([TA.PYPY, "-c", code], capture_output=True, text=True, check=True, timeout=600).stdout.strip()
    assert a == b and len(a) == 64


@pytest.mark.parametrize("bad", [15, 0, 20.0, "20", True, None, 100])
def test_other_rates_are_refused(bad):
    with pytest.raises(ValueError, match="rate_mbps"):
        tri.Tr38838Model1Flow(False, rate_mbps=bad)
    with pytest.raises(ValueError, match="rate_mbps"):
        tri.draw_frame_bytes(random.Random(1), bad)
    with pytest.raises(ValueError, match="rate_mbps"):
        tri.input_data(1, tri.static_layout(4, 12, 1_000_000), rate_mbps=bad)
    with pytest.raises(ValueError, match="rate_mbps"):
        st.plan_value("a" * 40, {}, None, rate_mbps=bad)
    with pytest.raises(ValueError, match="rate_mbps"):
        st.create_plan(None, dry_run=True, rate_mbps=bad)


def test_rate_is_3gpp_only_and_combines_with_jitter():
    with pytest.raises(ValueError, match="tr38838m1 경로에만"):
        tri.check_traffic(tri.TRAFFIC_SPREAD16000, False, R20)
    with pytest.raises(ValueError):
        st.traffic_spec(st.SPREAD, False, R20)
    with pytest.raises(ValueError, match="tr38838m1 경로에만"):
        tri.make_static_scenario(4, 12, rate_mbps=R20)  # 기본 traffic = spread16000
    flow = tri.Tr38838Model1Flow(True, rate_mbps=R20)
    p = flow.params()
    assert p["rate_bps"] == 20_000_000 and p["mean_frame_bytes"] == tri.frame_size_params(R20)[0] and p["jitter"] is True
    assert p["grid_shift_us"] == tri.JITTER_MAX_US and set(p) == set(tri.Tr38838Model1Flow().params())
    assert tri.traffic_suffix(True, R20) == "-tr38838m1-r20-jitter" and tri.traffic_suffix(False, R20) == "-tr38838m1-r20"


# ----------------------------------------------------------------------
# 3. 20 Mbps 계획 모양·CLI
# ----------------------------------------------------------------------
def test_20mbps_plan_shape():
    refs = T.fake_refs()
    base = st.plan_value("a" * 40, {"x": "y"}, refs)
    r20 = st.plan_value("a" * 40, {"x": "y"}, refs, rate_mbps=R20)
    spec = st.traffic_spec(st.TRAFFIC, False, R20)
    assert r20["traffic"] == spec == r20["design"]["traffic"] and spec["jitter"] is False
    assert spec["params"]["rate_bps"] == 20_000_000 and st.plan_rate_mbps(r20) == R20 and st.traffic_rate_mbps(spec) == R20
    assert r20["design"]["decisions"] == ["71", "102", "118"]
    assert {k: v for k, v in r20["design"].items() if k not in ("decisions", "traffic")} == \
        {k: v for k, v in base["design"].items() if k not in ("decisions", "traffic")}
    assert r20["counts"] == base["counts"] and r20["subsets"] == base["subsets"]
    for a, b in zip(base["tasks"], r20["tasks"]):
        assert a["task_id"] == b["task_id"]
        if a["group"] == "gate":
            assert b == a and "rate_mbps" not in b  # 관문은 그대로(task_key까지)
        else:
            assert b["rate_mbps"] == R20 and b["jitter"] is False and b["task_key"] != a["task_key"]
            assert {k: v for k, v in b.items() if k not in ("rate_mbps", "task_key")} == \
                {k: v for k, v in a.items() if k != "task_key"}
    assert sum("rate_mbps" in t for t in r20["tasks"]) == 135 + 90 + 70
    jit = st.plan_value("a" * 40, {"x": "y"}, refs, jitter=True)
    assert len({st.plan_sha(base), st.plan_sha(r20), st.plan_sha(jit)}) == 3


def test_jitter_and_rate_plan_is_consistent():
    refs = T.fake_refs()
    both = st.plan_value("a" * 40, {"x": "y"}, refs, jitter=True, rate_mbps=R20)
    assert both["design"]["decisions"] == ["71", "102", "116", "118"]
    assert both["traffic"] == st.traffic_spec(st.TRAFFIC, True, R20) and both["traffic"]["jitter"] is True
    for t in both["tasks"]:
        if t["group"] == "gate":
            assert t["jitter"] is False and "rate_mbps" not in t
        else:
            assert t["jitter"] is True and t["rate_mbps"] == R20
            assert st.task_plan_traffic(t) == both["traffic"]
    jit = st.plan_value("a" * 40, {"x": "y"}, refs, jitter=True)
    r20 = st.plan_value("a" * 40, {"x": "y"}, refs, rate_mbps=R20)
    assert len({st.plan_sha(both), st.plan_sha(jit), st.plan_sha(r20)}) == 3


def test_cli_dry_run_rate_20_prints_counts_and_estimate(tmp_path, capsys):
    path = tmp_path / "plan.json"
    assert st.main(["plan", "--plan", str(path), "--dry-run", "--rate-mbps", "20"]) == 0
    out = capsys.readouterr().out
    assert "(지터 끔, 20 Mbps)" in out and "작업 303개" in out and "정적 선택 135" in out and "결정 118 (나) 20 Mbps" in out
    assert "selection-static 135" in out and "실행 수 283–303" in out and "실측 없음" in out and "최대 42개" in out
    assert "41,666.67 B" in out and "rate_bps 20000000" in out and "결정 116" not in out
    assert not path.exists()
    assert st.main(["plan", "--plan", str(path), "--dry-run", "--rate-mbps", "20", "--jitter"]) == 0
    out = capsys.readouterr().out
    assert "(지터 켬, 20 Mbps)" in out and "결정 116 지터 켬" in out and "결정 118 (나)" in out and not path.exists()
    assert st.main(["plan", "--plan", str(path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "(지터 끔)," in out and "Mbps" not in out and "결정 118" not in out
    with pytest.raises(SystemExit):
        st.main(["plan", "--plan", str(path), "--dry-run", "--rate-mbps", "15"])
    capsys.readouterr()


# ----------------------------------------------------------------------
# 4. load_plan·기록 검증·빌더
# ----------------------------------------------------------------------
def test_load_plan_accepts_rate_20_and_refuses_any_mismatch(tmp_path):
    plan = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs(), rate_mbps=R20)
    loaded = st.load_plan(T._write_plan(tmp_path / "ok.json", plan))
    assert loaded == plan and st.plan_rate_mbps(loaded) == R20
    both = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs(), jitter=True, rate_mbps=R20)
    assert st.load_plan(T._write_plan(tmp_path / "both.json", both)) == both
    base = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs())
    cases = []

    def case(src, mutate, msg):
        bad = copy.deepcopy(src)
        mutate(bad)
        cases.append((bad, msg))

    case(plan, lambda p: p["tasks"][20].pop("rate_mbps"), "작업 목록")                    # 작업 하나만 10 Mbps
    case(plan, lambda p: p["tasks"][20].update(rate_mbps=10), "작업 목록")                # 작업 하나만 10 명시
    case(plan, lambda p: p.update(traffic=st.traffic_spec()), "설계")                      # 계획 트래픽만 10 Mbps
    case(plan, lambda p: p["traffic"]["params"].update(rate_bps=15_000_000), "선택지")      # 선택지 밖 전송률
    case(plan, lambda p: p["traffic"]["params"].update(rate_bps=20_500_000), "정수 Mbps")
    case(plan, lambda p: p["traffic"]["params"].update(rate_bps=20.0e6), "정수 Mbps")
    case(plan, lambda p: p["traffic"]["params"].pop("rate_bps"), "전송률")
    case(plan, lambda p: p["traffic"]["params"].update(mean_frame_bytes=tri.MEAN_FRAME_BYTES), "트래픽")  # 평균만 10 Mbps
    case(plan, lambda p: p["design"].update(decisions=["71", "102"]), "설계")             # 결정 118 표시를 지움
    case(plan, lambda p: p["design"]["traffic"]["params"].update(rate_bps=10_000_000), "설계")
    case(base, lambda p: p["design"].update(decisions=["71", "102", "118"]), "설계")     # 기본 계획에 118을 붙임
    case(base, lambda p: [t.update(rate_mbps=R20) for t in p["tasks"] if t["group"] != "gate"], "작업 목록")
    case(plan, lambda p: next(t for t in p["tasks"] if t["group"] == "gate").update(rate_mbps=R20), "작업 목록")
    case(both, lambda p: p["tasks"][30].update(jitter=False), "작업 목록")                # 둘 다 켬 계획에서 지터만 끔
    case(both, lambda p: p["tasks"][30].pop("rate_mbps"), "작업 목록")                    # 둘 다 켬 계획에서 전송률만 10
    for i, (value, msg) in enumerate(cases):
        with pytest.raises(ValueError, match=msg):
            st.load_plan(T._write_plan(tmp_path / f"bad{i}.json", value))


def _rrecord(task, jitter, rate):
    params = st.traffic_spec(st.TRAFFIC, jitter, rate)["params"]
    block = dict(traffic=st.TRAFFIC)
    if task["kind"] == "static":
        return dict(result=dict(measurement=dict(block, vo_flow=params), input_sha256="a" * 64))
    return dict(result=dict(vo_flow=params, group_diagnostics=block, input_sha256="a" * 64))


def test_task_rate_reading():
    t = st.tr_static_task("vo4_be12", T.M4, 1)
    assert "rate_mbps" not in t and st.task_rate_mbps(t) == 10
    t20 = st.tr_static_task("vo4_be12", T.M4, 1, rate_mbps=R20)
    assert t20["rate_mbps"] == R20 and st.task_rate_mbps(t20) == R20
    with pytest.raises(ValueError, match="키를 싣지 않는다"):
        st.task_rate_mbps(dict(t, rate_mbps=10))
    for bad in (15, "20", 20.0, True):
        with pytest.raises(ValueError, match="rate_mbps"):
            st.task_rate_mbps(dict(t, rate_mbps=bad))
    gate = st.gate_tasks(None)[0]
    with pytest.raises(ValueError, match="3GPP 작업에만"):
        st.task_rate_mbps(dict(gate, rate_mbps=R20))
    with pytest.raises(ValueError, match="전송률 선택 없음"):
        st.check_record_traffic(dict(result={}), dict(gate, rate_mbps=R20), st.traffic_spec())


def test_record_traffic_with_rate_20():
    plan = st.plan_value("a" * 40, {}, T.fake_refs(), rate_mbps=R20)
    static = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "static")
    trans = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "transition")
    gate = next(t for t in plan["tasks"] if t["group"] == "gate")
    assert st.task_plan_traffic(static) == plan["traffic"] == st.task_plan_traffic(trans)
    assert st.task_plan_traffic(gate) == st.traffic_spec()
    no_rate = {k: v for k, v in static.items() if k != "rate_mbps"}
    assert st.task_plan_traffic(no_rate) == st.traffic_spec()
    for task in (static, trans):
        task10 = {k: v for k, v in task.items() if k != "rate_mbps"}
        st.check_record_traffic(_rrecord(task, False, R20), task, plan["traffic"])            # 맞으면 통과
        with pytest.raises(ValueError, match="플로우"):
            st.check_record_traffic(_rrecord(task, False, 10), task, plan["traffic"])         # 10 Mbps로 돈 기록
        with pytest.raises(ValueError, match="전송률"):
            st.check_record_traffic(_rrecord(task, False, R20), task, st.traffic_spec())      # 계획 10 ↔ 작업 20
        with pytest.raises(ValueError, match="전송률"):
            st.check_record_traffic(_rrecord(task10, False, 10), task10, plan["traffic"])     # 계획 20 ↔ 작업 10
        with pytest.raises(ValueError, match="플로우"):
            st.check_record_traffic(_rrecord(task, True, R20), task, plan["traffic"])         # 지터만 다른 플로우


def test_validate_completion_rejects_a_record_from_the_other_rate():
    plan = st.plan_value("a" * 40, {"x": "y"}, T.fake_refs(), rate_mbps=R20)
    task = next(t for t in plan["tasks"] if t["stage"] == "selection" and t["kind"] == "static")
    with pytest.MonkeyPatch.context() as mp:
        T.patch_small(mp)
        result, _, _ = fake_measure_rate(task)
    rec = dict(format=st.FORMAT, status="complete", task=task, plan_sha="p" * 64, binding=None, result=result,
               result_sha=cs.sha(cs.canonical(result)), runtime=dict(source_sha={"x": "y"}, host="h", python_implementation="CPython"))
    st.validate_completion(rec, task, "p" * 64, {"x": "y"}, None)
    task10 = {k: v for k, v in task.items() if k != "rate_mbps"}
    with pytest.raises(ValueError, match="구조"):
        st.validate_completion(rec, task10, "p" * 64, {"x": "y"}, None)  # 계획(10) 작업 ↔ 기록(20) task
    r2 = copy.deepcopy(result)
    r2["measurement"]["vo_flow"] = st.traffic_spec()["params"]
    rec2 = dict(rec, result=r2, result_sha=cs.sha(cs.canonical(r2)))
    with pytest.raises(ValueError, match="플로우"):
        st.validate_completion(rec2, task, "p" * 64, {"x": "y"}, None)


def test_rate_20_tasks_build_a_rate_20_flow_without_simulating():
    task = dict(T._ids(st.tr_static_task("vo12_be0", T.M4, 2, rate_mbps=R20)), **T.STATIC_G)
    spec = st.build_scenario(task, trace=False)
    config = spec.build(task["seed"])
    assert config.bss[0].vo_flows == (tri.Tr38838Model1Flow(False, rate_mbps=R20),) and spec.name.startswith("tr38838m1-r20-")
    st._traffic_flow_info(task, tri.Tr38838Model1Flow(False, rate_mbps=R20))
    with pytest.raises(ValueError, match="3GPP 트래픽과 다르다"):
        st._traffic_flow_info(task, tri.Tr38838Model1Flow(False))
    # 플로우 밖 설정은 10 Mbps 셀과 같다(기반 빌더의 `vo_msdu_bytes`는 교체되는 플로우에만 닿는다)
    base10 = st.build_scenario({k: v for k, v in task.items() if k != "rate_mbps"}, trace=False).build(task["seed"])
    assert replace(config.bss[0], vo_flows=base10.bss[0].vo_flows) == base10.bss[0]
    assert replace(config, bss=base10.bss) == base10
    tt = dict(T._ids(st.tr_transition_task("selection", "S3b", 1, item=T.OFF, rate_mbps=R20, jitter=True)), **T.TRANS_G)
    tspec, _ = st.build_transition_scenario(tt, trace=False)
    assert tspec.build(1).bss[0].vo_flows == (tri.Tr38838Model1Flow(True, rate_mbps=R20),)
    assert tspec.name.endswith("-tr38838m1-r20-jitter")


# ----------------------------------------------------------------------
# 5. 짧은 실제 실행·비교 스크립트
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def real_static():
    """VO12·BE0(가장 바쁜 VO 조성 — 조각이 가장 많다)과 VO4·BE12, 0.2 s 실제 정적 실행(10·20 Mbps)."""
    out = {}
    for comp, item in (("vo12_be0", T.M4), ("vo4_be12", T.M4)):
        for rate in (10, R20):
            task = dict(T._ids(st.tr_static_task(comp, item, 2, rate_mbps=rate)), **T.STATIC_G)
            out[(comp, rate)] = (task, *st.measure(task, trace=False))
    return out


def test_real_short_static_run_at_20mbps(real_static):
    for comp in ("vo12_be0", "vo4_be12"):
        task, result, rl, _ = real_static[(comp, R20)]
        st.check_record_traffic(dict(result=st._jl(result)), task, st.traffic_spec(st.TRAFFIC, False, R20))
        meas = result["measurement"]
        n_vo, n_be = st.COMPOSITIONS[comp]
        records, frames = tri.input_data(2, tri.static_layout(n_vo, n_be, T.STATIC_G["episode_us"]), rate_mbps=R20)
        assert result["input_sha256"] == st._digests(records)[0]
        assert meas["vo_flow"] == tri.Tr38838Model1Flow(False, rate_mbps=R20).params() and meas["counts"]["frames"] == len(frames)
        assert meas["counts"]["fragments"] == len(records) and max(f["n_fragments"] for f in frames) <= 42
        assert result["primary"]["value_us"] == result["secondary"]["harness_worst_vo_p95_us"] > 0
        task10, result10, _, _ = real_static[(comp, 10)]
        assert result10["input_sha256"] != result["input_sha256"] and meas["counts"]["fragments"] > meas["counts"]["frames"]
        assert result10["measurement"]["counts"]["frames"] == meas["counts"]["frames"]  # 같은 도착 격자(CRN)


def test_real_short_transition_run_at_20mbps():
    t = dict(T._ids(st.tr_transition_task("selection", "S3b", 3, item=T.OFF, rate_mbps=R20)), **T.TRANS_G)
    result, rl, _ = st.measure(t, [T.OFF] * 3)
    st.check_record_traffic(dict(result=st._jl(result)), t, st.traffic_spec(st.TRAFFIC, False, R20))
    g = result["group_diagnostics"]
    layout = tri.s3_layout("S3b", **T.TRANS_G)
    records, frames = tri.input_data(3, layout, rate_mbps=R20)
    assert result["vo_flow"] == tri.Tr38838Model1Flow(False, rate_mbps=R20).params() and g["traffic"] == st.TRAFFIC
    assert result["input_sha256"] == st._digests(records)[0] and g["counts"]["frames"] == len(frames)
    assert set(g["pdb_by_phase"]) == set(T.m.phase_labels("S3b")) and result["checks"]["windows_match_successes"] is True


def test_static_compare_reads_real_20mbps_records(real_static, tmp_path):
    roots = {}
    for rate in (10, R20):
        root = tmp_path / f"r{rate}"
        (root / "tasks").mkdir(parents=True)
        for comp in ("vo12_be0", "vo4_be12"):
            task, result, _, _ = real_static[(comp, rate)]
            rec = dict(format=st.FORMAT, status="complete", task=task, result=st._jl(result))
            (root / "tasks" / f"{comp}.json").write_bytes(cs.canonical(rec))
        roots[rate] = root

    def spec(label, root, filt):
        return dict(label=label, path=str(root), filter=filt)

    v = sc.compare([spec("r10", roots[10], dict(group="static", kind="static")),
                    spec("r20", roots[R20], dict(group="static", kind="static", rate_mbps="20"))], [("r10", "r20")])
    for label in ("r10", "r20"):
        for comp, name in (("vo12_be0", "M4"), ("vo4_be12", "M4")):
            cell = v["sources"][label]["compositions"][comp]["items"][name]
            assert cell["l_ms"]["mean"] > 0 and cell["ampdu_mean_mpdus"]["mean"] >= 1 and cell["rts_attempts"]["mean"] >= 0
            assert cell["frame_completion_p95_ms"]["n_none"] in (0, 1) and cell["pdb_worst_sta_rate"]["n_none"] == 0
    assert v["inputs"][1]["filter"]["rate_mbps"] == "20" and len(v["pairs"][0]["rows"]) == 2
    with pytest.raises(ValueError, match="고른 기록이 없다"):
        sc.load_source(spec("x", roots[10], dict(rate_mbps="20")))   # 10 Mbps 기록은 rate_mbps=20 필터에 걸리지 않는다
    with pytest.raises(ValueError, match="고른 기록이 없다"):
        sc.load_source(spec("y", roots[R20], dict(rate_mbps="null")))  # 20 Mbps 기록은 키가 있다


# ----------------------------------------------------------------------
# 6. 합성 전 과정(짧은 시간 축) — 20 Mbps 계획
# ----------------------------------------------------------------------
_RATE_INPUTS = {}


def _tr_inputs_rate(task):
    """`test_s3_tr38838._tr_inputs`의 전송률 판 — 합성 측정이 작업의 전송률·지터 입력 위에서 돌게."""
    key = (task["seed"], task["scenario"], task["episode_us"], task["warmup_us"], task["window_us"], task["jitter"],
           st.task_rate_mbps(task))
    if key not in _RATE_INPUTS:
        layout = tri.s3_layout(task["scenario"], episode_us=task["episode_us"], warmup_us=task["warmup_us"],
                               window_us=task["window_us"])
        _RATE_INPUTS[key] = (layout, *tri.input_data(task["seed"], layout, jitter=task["jitter"],
                                                     rate_mbps=st.task_rate_mbps(task)))
    return _RATE_INPUTS[key]


def fake_measure_rate(task, schedule=None, *, trace=True):
    """`test_s3_tr38838.fake_measure` + 실린 VO 플로우를 작업의 지터·전송률로(실제 측정은 그 `params()`를 싣는다)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(T, "_tr_inputs", _tr_inputs_rate)
        result, rl, timing = T.fake_measure(task, schedule, trace=trace)
    if task.get("traffic") == st.TRAFFIC:
        params = st.traffic_spec(st.TRAFFIC, task["jitter"], st.task_rate_mbps(task))["params"]
        if task["kind"] == "static":
            result["measurement"]["vo_flow"] = params
        else:
            result["vo_flow"] = params
    return st._jl(result), rl, timing


def build_rate_world(root):
    refs = T.make_references(root / "refs")
    plan = st.plan_value("a" * 40, st.source_hashes(), refs, rate_mbps=R20)
    path = T._write_plan(root / "plan.json", plan)
    base_path = T._write_plan(root / "plan-default.json", st.plan_value("a" * 40, st.source_hashes(), refs))
    out = root / "main"
    kw = dict(workers=0, measure_fn=fake_measure_rate)
    w = dict(root=root, path=path, base_path=base_path, out=out, plan=plan)
    with pytest.raises(ValueError, match="관문 compat PASS"):
        st.run(path, out, subset="selection-static", **kw)  # 관문 전에는 3GPP 작업을 배정하지 않는다
    st.run(path, out, subset="gate", **kw)
    w["compat_code"], w["compat"] = st.run_compat(path, out)
    st.run(path, out, subset="selection-static", **kw)
    w["static_records"] = st.load_records(plan, out, plan["subsets"]["selection-static"])
    # 결정 118 (나)는 여기까지. 나머지는 20 Mbps 계획을 읽는 단계가 조용히 잘못 표시하지 않는지 본다.
    st.run(path, out, subset="selection-transition", **kw)
    w["eval_plan"] = st.freeze(path, out)
    st.run(path, out, subset="evaluation", **kw)
    cpy = root / "cpython"
    st.run_tasks(path, cpy, subset="cpython-crosscheck", compat_path=out / "compat.json", **kw)
    w["cross_code"], _ = st.crosscheck(path, out, cpy, root / "crosscheck.json")
    w["summary"] = st.summarize(path, out, crosscheck_path=root / "crosscheck.json")
    w["audit_code"], w["audit"] = st.audit(path, out, crosscheck_path=root / "crosscheck.json")
    return w


@pytest.fixture(scope="module")
def rworld(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        T.patch_small(mp)
        yield build_rate_world(tmp_path_factory.mktemp("s3trr"))


@pytest.fixture
def small(monkeypatch):
    T.patch_small(monkeypatch)


def test_rate_world_gate_compat_and_static_cells(rworld, small):
    assert rworld["compat_code"] == 0 and rworld["compat"]["status"] == "PASS" and rworld["compat"]["compared"] == 8
    recs = rworld["static_records"]
    assert len(recs) == 135
    for r in recs.values():
        assert r["task"]["rate_mbps"] == R20 and r["task"]["jitter"] is False and r["task"]["kind"] == "static"
        assert r["result"]["measurement"]["vo_flow"] == st.traffic_spec(st.TRAFFIC, False, R20)["params"]
    gate = st.load_records(rworld["plan"], rworld["out"], rworld["plan"]["subsets"]["gate"])
    assert all(r["task"]["traffic"] == st.SPREAD and "rate_mbps" not in r["task"] for r in gate.values())


def test_rate_world_downstream_labels_20mbps(rworld, small):
    assert rworld["cross_code"] == 0 and rworld["audit_code"] == 0, rworld["audit"]["findings"][:3]
    assert rworld["eval_plan"]["traffic"] == rworld["plan"]["traffic"] and st.traffic_rate_mbps(rworld["eval_plan"]["traffic"]) == R20
    s = rworld["summary"]
    assert s["traffic"] == st.traffic_spec(st.TRAFFIC, False, R20)
    md = (rworld["out"] / "summary" / "summary.md").read_text(encoding="utf-8")
    first = md.splitlines()[0]
    assert "결정 118 (나) 20 Mbps" in first and "결정 116" not in first and "(지터 끔, 20 Mbps)" in md


def test_rate_world_does_not_mix_with_the_default_plan(rworld, small, tmp_path):
    base = cs.read_json(rworld["base_path"])
    assert st.gate_passed(rworld["out"] / "compat.json", st.load_plan(rworld["base_path"])) is False
    with pytest.raises(ValueError, match="기존 기록과 불일치"):
        st.run_tasks(rworld["base_path"], rworld["out"], subset="gate", workers=0, measure_fn=fake_measure_rate)
    with pytest.raises(ValueError):
        st.load_records(base, rworld["out"], base["subsets"]["selection-static"][:1])
    out = tmp_path / "x"
    shutil.copytree(rworld["out"] / "tasks", out / "tasks")
    shutil.copytree(rworld["out"] / "rl_series", out / "rl_series")
    tid = rworld["plan"]["subsets"]["selection-static"][0]
    rec = cs.read_json(out / "tasks" / f"{tid}.json")
    rec["result"]["measurement"]["vo_flow"] = st.traffic_spec()["params"]   # 10 Mbps로 돈 것처럼(결과 SHA까지 맞춰도)
    rec["result_sha"] = cs.sha(cs.canonical(rec["result"]))
    (out / "tasks" / f"{tid}.json").write_bytes(cs.canonical(rec))
    with pytest.raises(ValueError, match="플로우"):
        st.load_records(rworld["plan"], out, [tid])


def test_rate_world_audit_flags_a_record_task_with_another_rate(rworld, small, tmp_path):
    root = tmp_path / "w"
    shutil.copytree(rworld["root"], root)
    out = root / "main"
    tid = rworld["plan"]["subsets"]["selection-static"][3]
    path = out / "tasks" / f"{tid}.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    del rec["task"]["rate_mbps"]
    path.write_bytes(cs.canonical(rec))
    code, value = st.audit(root / "plan.json", out, crosscheck_path=root / "crosscheck.json")
    assert code == 1 and any(f["check"] == f"record traffic {tid}" for f in value["findings"])
    assert st._a_rate_equal(rec["task"], rworld["plan"]["design"]["traffic"]) is False
    assert st._a_rate_equal(dict(rec["task"], rate_mbps="x"), rworld["plan"]["design"]["traffic"]) is False


def test_downstream_rl_runners_refuse_a_20mbps_plan(rworld, small, tmp_path):
    """하류 RL·규칙 평가(동결 `eval_menu_rl_s3_tr`, 3GPP 학습 `eval_menu_rl_s3_trt`)는 넓히지 않았다 — 평가 트래픽이 10 Mbps라 20 Mbps
    3GPP S3 상한 기록으로 계획을 만들지 않고(`create_plan`), 20 Mbps 평가 트래픽이 실린 계획을 읽지 않는다(`load_plan`)."""
    index = et.tr_index(rworld["path"], rworld["out"])
    assert index["traffic"] == st.traffic_spec(st.TRAFFIC, False, R20) != st.traffic_spec()
    kw = dict(k15_dir="k15", k14_dir="k14", s3tr_plan=rworld["path"], s3tr_output=rworld["out"], dry_run=True,
              require_clean=False)
    with TE.synthetic_k15(), pytest.raises(ValueError, match="평가 트래픽과 다르다"):
        et.create_plan(tmp_path / "e", [], rule_items="none", **kw)
    with TE.synthetic_k15(), pytest.raises(ValueError, match="평가 트래픽과 다르다"):
        trt.create_plan(tmp_path / "t", [], **kw)
    r20 = st.traffic_spec(st.TRAFFIC, False, R20)
    for runner, plan in ((et, TE.fake_plan()), (trt, TT.fake_plan_trt())):
        bad = dict(copy.deepcopy(plan), eval_traffic=r20)
        (tmp_path / "bad.json").write_bytes(cs.canonical(bad))
        with pytest.raises(ValueError, match="평가 트래픽"):
            runner.load_plan(tmp_path / "bad.json")
