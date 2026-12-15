"""결정 71·102 1단계 — TR 38.838 Model 1 트래픽 플로우·입력 기록·빌더·프레임 지표를 고정한다.

시험 범위는 결정 65 (가)(`experiments/`·`tests/`만). 시뮬레이션이 드는 시험은 짧은 에피소드(수백 ms)로 한다.
고정한 다이제스트는 TR 상수 블록(`tr38838_inputs` 머리)이 바뀌면 같이 바뀐다 — 원문 대조로 상수를 고치면 여기 값을 다시 적는다.
"""

from __future__ import annotations

import hashlib
import math
import pickle
import random
from collections import defaultdict
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from experiments import burst_spread_inputs as bsi
from experiments import s3_spread_measure as sm
from experiments import tr38838_inputs as tri
from experiments import tr38838_metrics as trm
from experiments.burst_spread_measure import digest
from pedca_sim import Simulator
from pedca_sim.rng import RngStreams
from pedca_sim.traffic import UniformPeriodFlow

REPO = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------------
# 도우미
# ----------------------------------------------------------------------
def _actual_arrivals(config):
    """MAC 없이 실제 TrafficGenerator·ActivityGate로 도착만 얻는다 — segment마다 첫 틱과 마지막 틱에 step.

    도착 추첨은 첫 step과 방출 순간에만 일어나므로(`_flow_one`) 틱마다 부르지 않아도 같은 난수 순서·같은 큐가 된다.
    """
    sim = Simulator(config)
    gate = sim._activity
    edges = sorted({0, config.sim_time} | (set(gate._edges) if gate is not None else set()))
    for start, stop in zip(edges, edges[1:]):
        if start >= config.sim_time:
            break
        targets = gate.segment(start, config.sim_time)[0] if gate is not None else sim.stations
        for now in (start, stop - 1):
            for sta in targets:
                sim.traffic.step(sta, now)
    queues = {sta.id: [(f.enqueue_time, f.payload_bytes) for f in sta.edcafs["VO"].queue]
              for sta in sim.non_ap_stations if sta.vo_enabled}
    return queues, sim


class _ScriptedRng:
    """randint·normalvariate의 값을 정해 주는 대역(경계 시험용). 범위 검사는 randint만."""

    def __init__(self, ints=(), normals=()):
        self.ints, self.normals = list(ints), list(normals)

    def randint(self, lo, hi):
        value = self.ints.pop(0)
        assert lo <= value <= hi
        return value

    def normalvariate(self, mu, sigma):
        return self.normals.pop(0)


SHORT = dict(episode_us=300_000, warmup_us=50_000, window_us=50_000)


# ----------------------------------------------------------------------
# 플로우 — 크기·격자·묶음·난수
# ----------------------------------------------------------------------
def test_constants_and_derived_values():
    assert tri.MEAN_FRAME_BYTES == pytest.approx(10e6 / 60 / 8)
    assert tri.SIZE_STD_BYTES == pytest.approx(0.105 * 20_833.333333)
    assert (tri.SIZE_MIN_BYTES, tri.SIZE_MAX_BYTES) == pytest.approx((10_416.666667, 31_250.0))
    assert (tri.PERIOD_FLOOR_US, tri.PERIOD_CEIL_US, tri.PHASE_MAX_US) == (16_666, 16_667, 16_666)
    assert (tri.JITTER_STD_US, tri.JITTER_MAX_US, tri.PDB_US, tri.PDB_TARGET) == (2_000, 4_000, 30_000, 0.99)
    assert tri.NOMINAL_FRAME_BYTES == 20_833
    flow = tri.Tr38838Model1Flow()
    assert flow.ac == "VO" and flow.jitter is False and flow.grid_shift_us == 0
    assert tri.Tr38838Model1Flow(True).grid_shift_us == 4_000
    with pytest.raises(FrozenInstanceError):
        flow.jitter = True
    with pytest.raises(ValueError):
        tri.Tr38838Model1Flow(ac="BE")
    with pytest.raises(ValueError):
        tri.Tr38838Model1Flow(jitter=1)
    assert pickle.loads(pickle.dumps(flow)) == flow


def test_mean_rate_over_long_sample():
    """긴 표본에서 평균 프레임 크기와 STA당 제공 부하가 10 Mbps에 맞는다(허용 오차는 표준오차의 수 배)."""
    rng = random.Random(12345)
    sizes = [tri.draw_frame_bytes(rng) for _ in range(60_000)]
    mean = sum(sizes) / len(sizes)
    # 표준오차 ≈ 2187.5 / √60000 ≈ 8.9 B → 0.3 %(≈ 62 B)는 약 7 표준오차.
    assert abs(mean - tri.MEAN_FRAME_BYTES) < 0.003 * tri.MEAN_FRAME_BYTES
    sd = math.sqrt(sum((s - mean) ** 2 for s in sizes) / (len(sizes) - 1))
    # 절단 범위 ±50 %는 ±4.76σ(σ = 10.5 %)라 절단이 표준편차를 거의 줄이지 않는다(표준편차의 표준오차 ≈ 0.3 %).
    assert 0.98 * tri.SIZE_STD_BYTES < sd < 1.02 * tri.SIZE_STD_BYTES
    _, frames = tri.input_data(1, tri.static_layout(12, 12, 18_000_000))
    bits = 8 * sum(f["frame_bytes"] for f in frames)
    mbps = bits / (len(frames) / tri.FPS) / 1e6
    assert abs(mbps - 10.0) < 0.05
    assert len({f["sta_id"] for f in frames}) == 12


def test_truncation_range_and_rejection():
    rng = random.Random(7)
    sizes = [tri.draw_frame_bytes(rng) for _ in range(30_000)]
    assert min(sizes) >= math.ceil(tri.SIZE_MIN_BYTES) and max(sizes) <= math.floor(tri.SIZE_MAX_BYTES)
    assert all(type(s) is int for s in sizes)
    # 범위 밖이면 다시 뽑고(5000·40000 버림), 연속값으로 범위를 본 뒤 0.5는 올림한다.
    scripted = _ScriptedRng(normals=[5_000.0, 40_000.0, 20_000.5])
    assert tri.draw_frame_bytes(scripted) == 20_001 and not scripted.normals
    edge = _ScriptedRng(normals=[tri.SIZE_MAX_BYTES + 1e-6, tri.SIZE_MAX_BYTES])
    assert tri.draw_frame_bytes(edge) == 31_250
    jit = _ScriptedRng(normals=[-4_000.4, 4_000.6, -4_000.0])
    assert tri.draw_jitter_us(jit) == -4_000 and not jit.normals
    jit_rng = random.Random(3)
    jitters = [tri.draw_jitter_us(jit_rng) for _ in range(20_000)]
    assert min(jitters) >= -4_000 and max(jitters) <= 4_000
    assert abs(sum(jitters) / len(jitters)) < 60


def test_nominal_grid_has_no_drift():
    for n in range(0, 3_600):
        assert tri.nominal_arrival_us(60 * n) == 1_000_000 * n
    gaps = set()
    for k in range(100_000):
        assert abs(tri.nominal_arrival_us(k) - k * 1_000_000 / 60) <= 0.5
        if k:
            gaps.add(tri.nominal_arrival_us(k) - tri.nominal_arrival_us(k - 1))
    assert gaps == {16_666, 16_667}
    # 입력 기록: 지터 끔이면 epoch − (원점 + 위상) = 공칭 격자 그대로(18 s 동안 누적 오차 0).
    records, frames = tri.input_data(5, tri.static_layout(12, 12, 18_000_000))
    by_sta = defaultdict(list)
    for f in frames:
        by_sta[f["sta_id"]].append(f)
    for sta, rows in by_sta.items():
        phase = rows[0]["epoch_us"]
        assert 0 <= phase <= tri.PHASE_MAX_US
        for k, f in enumerate(rows):
            assert f["grid_index"] == k and f["epoch_us"] == phase + tri.nominal_arrival_us(k)
        assert rows[-1]["epoch_us"] < 18_000_000 <= phase + tri.nominal_arrival_us(len(rows))


@pytest.mark.parametrize("size", (1, 1_499, 1_500, 1_501, 3_000, 15_000, 16_000, 20_833, 31_250))
def test_fragment_split_matches_uniform_period_flow(size):
    flow = UniformPeriodFlow(ac="VO", period_min_us=10_000, period_max_us=22_000, msdu_bytes=size)
    assert [(0, b) for b in tri.fragment_sizes(size)] == flow._burst(0)
    assert sum(tri.fragment_sizes(size)) == size


def test_same_tick_bundle_and_fragment_bytes():
    records, frames = tri.input_data(2, tri.s3_layout("S3a", **SHORT), jitter=True)
    by_frame = defaultdict(list)
    for r in records:
        by_frame[(r["sta_id"], r["frame_id"])].append(r)
    assert len(by_frame) == len(frames)
    for f in frames:
        rows = by_frame[(f["sta_id"], f["frame_id"])]
        assert [r["fragment_id"] for r in rows] == list(range(f["n_fragments"]))
        assert {r["enqueue_us"] for r in rows} == {r["epoch_us"] for r in rows} == {f["epoch_us"]}
        assert sum(r["size_bytes"] for r in rows) == f["frame_bytes"]
        assert all(r["size_bytes"] == 1_500 for r in rows[:-1]) and 0 < rows[-1]["size_bytes"] <= 1_500
        assert f["n_fragments"] == -(-f["frame_bytes"] // 1_500)
    # 같은 STA의 프레임은 서로 다른 틱(프레임 → 투입 시각 짝짓기가 유일).
    seen = defaultdict(set)
    for f in frames:
        assert f["epoch_us"] not in seen[f["sta_id"]]
        seen[f["sta_id"]].add(f["epoch_us"])


def test_jitter_off_consumes_no_jitter_random(monkeypatch):
    flow = tri.Tr38838Model1Flow(False)
    a, b = random.Random(11), random.Random(11)
    out = flow.next_arrivals(0, a)
    size = tri.draw_frame_bytes(b)
    assert a.getstate() == b.getstate() and sum(s for _, s in out) == size and out[0][0] == 0

    def boom(_rng):
        raise AssertionError("지터 끔인데 지터 난수를 뽑았다")

    monkeypatch.setattr(tri, "draw_jitter_us", boom)
    records = tri.input_records_s3(3, "S3a", **SHORT)
    assert records
    monkeypatch.undo()
    # 켬이면 프레임마다 지터를 더 뽑는다 — 같은 seed에서 크기 순서가 갈라진다.
    on = tri.Tr38838Model1Flow(True)
    c, d = random.Random(11), random.Random(11)
    on.next_arrivals(0, c)
    flow.next_arrivals(0, d)
    assert c.getstate() != d.getstate()


def test_same_seed_is_deterministic_and_digest_pinned():
    first = tri.input_records_s3(1, "S3a")
    assert first == tri.input_records_s3(1, "S3a")
    # CPython 3.14·PyPy 3.12(개발 기계, 2026-11-09)에서 같은 값 — `normalvariate`가 순수 Python 본문이라 인터프리터와 무관해야 한다.
    assert digest(list(first)) == "59277f463b31eaffd7db67daa8189b36c3127b32a29463b4e3c6d46e1e91ead4"
    assert digest(list(tri.input_records_s3(1, "S3a", jitter=True))) == (
        "295a0c16065fa35d18a4dab70806d7b751640d96792601164af5a586438a4b69")
    assert digest(list(tri.input_records(2, 12))) == (
        "25e276681d25fb69e550b5fb2bc672a5f643454c6f4613af87beefd1f3a30c09")
    assert tri.input_records_s3(2, "S3a") != first


def test_sta_streams_are_independent():
    four = tri.input_records(4, 4, episode_us=2_000_000, warmup_us=0)
    twelve = tri.input_records(4, 12, episode_us=2_000_000, warmup_us=0)
    assert four == tuple(r for r in twelve if r["sta_id"] <= 4)
    # S3a·S3b의 STA 1–4는 둘 다 처음부터 끝까지 활성이라 같은 도착이다.
    s3a = tri.input_records_s3(4, "S3a", **SHORT)
    s3b = tri.input_records_s3(4, "S3b", **SHORT)
    assert tuple(r for r in s3a if r["sta_id"] <= 4) == tuple(r for r in s3b if r["sta_id"] <= 4)
    first = {r["sta_id"]: r["epoch_us"] for r in reversed(twelve)}
    assert len(set(first.values())) == 12


def test_jitter_on_monotone_nonnegative_and_index_recovery():
    for seed in range(1, 6):
        for scenario in ("S3a", "S3b"):
            _, frames = tri.input_data(seed, tri.s3_layout(scenario, episode_us=3_000_000, warmup_us=100_000,
                                                           window_us=100_000), jitter=True)
            last = {}
            for f in frames:
                assert f["epoch_us"] >= f["span_start_us"] >= 0
                assert f["epoch_us"] > last.get(f["sta_id"], -1)
                last[f["sta_id"]] = f["epoch_us"]
    flow = tri.Tr38838Model1Flow(True)
    # 위상 0·첫 프레임 지터 −4 ms → 격자 시각 0(원점과 같은 틱, 음수 없음). 다음 프레임 지터 −4 ms·그다음 +4 ms도 순서 유지.
    rng = _ScriptedRng(normals=[20_000.0, -4_000.0, 20_000.0, -4_000.0, 20_000.0, 4_000.0])
    f0 = flow.next_arrivals(0, rng)
    assert f0[0][0] == 0
    f1 = flow.next_arrivals(f0[-1][0] + 1, rng)
    assert f1[0][0] == 4_000 + 16_667 - 4_000
    f2 = flow.next_arrivals(f1[-1][0] + 1, rng)
    assert f2[0][0] == 4_000 + 33_333 + 4_000 and f0[0][0] < f1[0][0] < f2[0][0]
    for t, k in ((0, 0), (16_667, 1), (41_333, 2)):
        assert flow.frame_index(t) == k


def test_frame_index_rejects_contract_violation():
    off = tri.Tr38838Model1Flow(False)
    assert off.frame_index(16_667) == 1
    with pytest.raises(ValueError):
        off.frame_index(16_668)  # 지터 끔이면 격자점 바로 그 시각만
    on = tri.Tr38838Model1Flow(True)
    with pytest.raises(ValueError):
        on.frame_index(-1)
    with pytest.raises(ValueError):
        on.frame_index(4_000 + 16_667 + 4_001 + 8_000)  # 가장 가까운 격자점에서 4 ms 넘게 떨어짐


# ----------------------------------------------------------------------
# 입력 기록 = 실제 enqueue
# ----------------------------------------------------------------------
@pytest.mark.parametrize("jitter", (False, True))
@pytest.mark.parametrize("seed", (1, 2, 3))
@pytest.mark.parametrize("kind", ("vo4_be12", "vo12_be12", "vo12_be0", "S3a", "S3b"))
def test_records_equal_actual_traffic_generator(kind, seed, jitter):
    """generator + ActivityGate(활성 구간 재시작 포함)의 실제 큐와 입력 기록이 하나하나 같고, 끝난 뒤 난수 상태까지 같다."""
    episode, warmup, window = 3_000_000, 100_000, 100_000
    if kind.startswith("S3"):
        spec = tri.make_s3_scenario(kind, traffic=tri.TRAFFIC_TR38838M1, episode_us=episode, warmup_us=warmup,
                                    window_us=window, jitter=jitter)
        layout = tri.s3_layout(kind, episode_us=episode, warmup_us=warmup, window_us=window)
    else:
        num_vo, num_be = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}[kind]
        spec = tri.make_static_scenario(num_vo, num_be, traffic=tri.TRAFFIC_TR38838M1, episode_us=episode,
                                        warmup_us=warmup, jitter=jitter)
        layout = tri.static_layout(num_vo, num_be, episode)
    actual, sim = _actual_arrivals(spec.build(seed))
    streams = RngStreams(seed)
    records, _ = tri.input_data(seed, layout, jitter=jitter, streams=streams)
    for sta_id in tri.VO_IDS:
        own = [(r["enqueue_us"], r["size_bytes"]) for r in records if r["sta_id"] == sta_id]
        assert actual[sta_id] == own
        # 다음 미도착 프레임의 선독(버린 추첨)까지 같은 난수를 소비했다.
        assert sim.streams.traffic(sta_id).getstate() == streams.traffic(sta_id).getstate()
    if kind == "S3a":
        assert any(r["sta_id"] == 5 for r in records)
        assert all(episode // 3 <= r["epoch_us"] < 2 * episode // 3 for r in records if r["sta_id"] >= 5)


@pytest.mark.parametrize("kind,jitter", (("S3a", False), ("vo4_be12", True)))
def test_short_episode_records_equal_simulator_queue(kind, jitter):
    """실제 짧은 에피소드(P0, 채널 기록·계측 켬): 성공 + 종료 큐 = 입력 기록(FIFO 순서·창별 원표본까지 `_check_fifo`)."""
    from experiments.tr38838_smoke import run_smoke

    out = run_smoke(kind, 7, jitter=jitter, **SHORT)
    assert out["fifo_checked"] is True
    assert out["vo_flow"]["jitter"] is jitter and out["vo_flow"]["traffic"] == "tr38838m1"
    fm = out["frame_metrics"]
    assert fm["counts"]["dropped_fragments"] == 0
    assert fm["frame_completion"]["completed_groups"] > 0
    assert fm["pdb_whole"]["cohort_frames"] > 0
    assert set(fm["pdb_by_phase"]) == set(fm["frame_completion_by_phase"])


# ----------------------------------------------------------------------
# 빌더 — 기본 경로 바이트 불변, BE 쪽은 16000 B S3와 같다
# ----------------------------------------------------------------------
def test_default_builders_are_the_existing_builders():
    static = tri.make_static_scenario(12, 12)
    old = bsi.make_scenario(12, 12, "spread", "random")
    assert (static.name, static.window_us, static.phases) == (old.name, old.window_us, old.phases)
    assert static.build(19) == old.build(19)
    for name in ("S3a", "S3b"):
        new, base = tri.make_s3_scenario(name), sm.make_scenario(name)
        assert (new.name, new.window_us, new.phases, new.env_options) == (
            base.name, base.window_us, base.phases, base.env_options)
        assert new.build(19) == base.build(19)
    short = tri.make_s3_scenario("S3a", **SHORT)
    assert short.build(3) == sm.make_scenario("S3a", **SHORT).build(3)
    with pytest.raises(ValueError):
        tri.make_s3_scenario("S3a", jitter=True)
    with pytest.raises(ValueError):
        tri.make_static_scenario(4, 12, traffic="16000")


def test_existing_input_digests_unchanged():
    """기존 16000 B 입력의 다이제스트 — K15 S3 상한 기록(`s3_menu_v2_off` off-000·off-060, S3a seed 19)의 `input_sha256`과 같은 값."""
    assert digest(list(sm.input_records_s3(19, "S3a"))) == (
        "af40e34495d55842ae92fd08d91aed16826ef25cfd7b90cdafde257c51a89951")
    assert digest(list(sm.input_records_s3(19, "S3b"))) == (
        "f1a6fa1ff735599162622bb8457b6664a7189b66b4c7563e79783034d02a0a4b")
    assert digest(list(bsi.input_records(1, 12, "spread", episode_us=18_000_000, warmup_us=0))) == (
        "79d16b8e216820ac9e75950e5eb691cb954649e31b043defed97dc7ad6af5931")


#: 끝난 계획(K15 S3 상한 `s3_menu_v2_off`·RL 평가·P2-지연·규칙 기준선)이 소스 SHA로 고정한 실험 파일. 값은 K15 계획
#: `plan.json`의 `source_sha`(앞 아홉)와 이 브랜치의 기준 커밋(8af10ef)의 파일. 바뀌면 그 계획으로 `run`을 다시 할 수 없다 —
#: 의도한 변경이면 이 표를 고치고 커밋 본문에 적는다.
#: 2026-11-23 의도한 변경: s3_menu_v2·s3_menu_v2_beguard·s3_menu_v2_off — 교차 확인 생략 기록 수용(결정 129 D4 (나),
#: `rerun_chain.crosscheck_skip`). cwds_screen — 표준 값 전용 후보 계획(결정 129, `plan --standard-only`). 시뮬레이터 경로는 그대로다.
#: 2026-11-23 의도한 변경(결정 135 ①②): s3_menu_v2(항목 집합 `menu_v3*`·기본 `menu_v3_be`), s3_menu_v2_off(바탕 항목 집합 `base_item_set`),
#: eval_menu_rl_s3(계획의 메뉴 이름·규칙 항목 다시 읽기) — 메뉴 v2 판의 설계·작업 목록·측정 경로는 그대로(`measure` 원문의 메뉴 줄만 계획 메뉴로).
#: 2026-11-24 의도한 변경: eval_menu_rl_s3 — K13 평가 계획의 `beguard` 기록 출처 읽기(`beguard_source`·`beguard_entry`), K15 계획 없는
#: 폴더 거부, 메뉴 v3 규칙 설계의 높은 수 항목 키(적대적 검토 N4·N5). 13 µs 계획·측정 경로는 그대로(이 파일로 만든 표준 타이밍 계획은 아직 없다).
#: 2026-12-15 공개용 정리: cwds_screen·s3_menu_v2·s3_menu_v2_beguard·s3_menu_v2_off·s3_stage1·eval_menu_rl_s3 — 주석·독스트링·보고 문자열에서
#: 작성 도구·기계 이름만 지웠다(s3_stage1은 계획 `basis` 문자열도). 실행·측정 경로와 시뮬레이터 동작은 그대로다.
FROZEN_SOURCES = {
    "burst_spread.py": "b4885bd49bc5ec9e74c2e4925bddacce5421a275812547cc8de23a95be2aecdc",
    "burst_spread_inputs.py": "3b05e860909cb4d38537fed652e5f692f43b6e4bcf7439b62728157fb0e54ff2",
    "burst_spread_measure.py": "31d046aef8eb2c302d7868684e791ca233d6751be965e90030a7e341de100f48",
    "cwds_screen.py": "230334d463a4198fd0035420591ec5872b569e11c7439a1933de1c6346dbd7f2",
    "s3_menu_v2.py": "1d9db84d8639db231c117023c58937045518e59fa8768fbc0daf78ae4e1113e6",
    "s3_menu_v2_beguard.py": "66a8df6d8c2ff72007bc73aedf1c9f47d58d089813e0de09a75fa3f614db42c1",
    "s3_menu_v2_off.py": "88928a1d84fe65b6f8fc60194353ca5fae4719c9ba147f7870618ebd481a4a1a",
    "s3_spread_measure.py": "7014be595f933e5bba37f00b578424375bc1792c5757b5dc5f76444d3d0ccbae",
    "s3_stage1.py": "037dffe5ef3595dbe0b072a302f6ec3d511dabef712e69d059a04ae007f76916",
    "eval_menu_rl_s3.py": "6933f76e0ddd8712e97760ed20fff7f43bf1a4588211f6b75f749eb4df760936",
    "menu_rl_s3train.py": "266a5a465e0107ae2aac460a92980a8bee6ed25f430cf2f896684f805e85224e",
}


def test_frozen_runner_sources_unchanged():
    for name, sha in FROZEN_SOURCES.items():
        assert hashlib.sha256((REPO / "experiments" / name).read_bytes()).hexdigest() == sha, name


@pytest.mark.parametrize("name", ("S3a", "S3b"))
def test_tr38838_builder_replaces_only_the_vo_flow(name):
    spread, tr = sm.make_scenario(name), tri.make_s3_scenario(name, traffic=tri.TRAFFIC_TR38838M1)
    assert tr.name == f"{name}-tr38838m1" and (tr.window_us, tr.phases) == (spread.window_us, spread.phases)
    a, b = spread.build(19), tr.build(19)
    assert b.bss[0].vo_flows == (tri.Tr38838Model1Flow(False),)
    assert b.bss[0].edca.txop_limit_random["BE"] == sm.BE_TXOP_RANGE_US
    assert replace(b.bss[0], vo_flows=a.bss[0].vo_flows) == a.bss[0]
    assert replace(b, bss=a.bss) == a
    static = tri.make_static_scenario(4, 12, traffic=tri.TRAFFIC_TR38838M1, jitter=True)
    old = bsi.make_scenario(4, 12, "spread", "random")
    c, d = old.build(2), static.build(2)
    assert d.bss[0].vo_flows == (tri.Tr38838Model1Flow(True),) and static.phases == old.phases
    assert replace(d.bss[0], vo_flows=c.bss[0].vo_flows) == c.bss[0]
    assert pickle.loads(pickle.dumps(tr.build)).func is tr.build.func


# ----------------------------------------------------------------------
# 프레임 지표
# ----------------------------------------------------------------------
def _synthetic_16000(seed):
    """실제 16000 B 펼쳐 넣기 입력(S3a 짧은 배치)에 합성 성공 시각 — FIFO 앞부분이 성공, 나머지는 큐(종료 미완료)."""
    layout = sm._phase_layout("S3a", 600_000, 100_000, 100_000)
    records, partial = sm._input_data(seed, layout, 600_000)
    rng = random.Random(seed)
    by_sta = {sta: [] for sta in sm.VO_IDS}
    for r in records:
        by_sta[r["sta_id"]].append(r)
    successes = {}
    for sta, rows in by_sta.items():
        done = rng.randint(max(0, len(rows) - 30), len(rows))
        t, out = 0, []
        for r in rows[:done]:
            t = max(t, r["enqueue_us"]) + rng.randint(0, 3_000)
            out.append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=t))
        successes[sta] = out
    return records, by_sta, successes, partial


@pytest.mark.parametrize("seed", range(1, 9))
def test_frame_diagnostics_equals_group_diagnostics_on_16000(seed):
    records, by_sta, successes, partial = _synthetic_16000(seed)
    old = sm._group_diagnostics(by_sta, successes, partial, 100_000)
    new = trm.frame_diagnostics(by_sta, successes, partial, 100_000)
    assert new == old
    per_frame = {(r["sta_id"], r["group_id"]): 11 for r in records}
    assert trm.frame_diagnostics(by_sta, successes, partial, 100_000, expected_fragments=per_frame) == old
    assert old["completed_groups"] > 0


def test_frame_diagnostics_equals_group_diagnostics_on_real_16000_episode():
    """실제 짧은 16000 B 펼쳐 넣기 S3a 에피소드(`run_one`, 결정 32 측정) — 기록된 `group_diagnostics`와 정확히 같다."""
    from pedca_sim.harness.result import jsonable

    from experiments.burst_spread import CANDIDATES

    task = dict(task_id="t", stage="evaluation", scenario="S3a", policy="P1star", seed=14,
                schedule=[CANDIDATES[0]] * 3, episode_us=600_000, warmup_us=100_000)
    out = sm.run_one(task, window_us=100_000, instrument=False)
    records = out["input_records"]
    by_sta = {sta: [r for r in records if r["sta_id"] == sta] for sta in sm.VO_IDS}
    successes = {sta: out["success_records"][str(sta)] for sta in sm.VO_IDS}
    partial = out["group_diagnostics"]["partial_group_records"]
    new = trm.frame_diagnostics(by_sta, successes, partial, 100_000)
    assert jsonable(new) == out["group_diagnostics"]
    assert new["completed_groups"] > 0


def test_frame_outcomes_completion_matches_fifo_definition():
    """폐기 없는 자료에서 (STA, 투입, 바이트) 짝짓기로 본 프레임 완료가 FIFO 색인 정의와 같다(두 짝짓기의 일치)."""
    from pedca_sim.metrics import percentile

    records, frames = tri.input_data(9, tri.s3_layout("S3b", **SHORT))
    rng = random.Random(9)
    by_sta = defaultdict(list)
    for r in records:
        by_sta[r["sta_id"]].append(r)
    successes, queued = {}, {}
    for sta, rows in by_sta.items():
        done = len(rows) - rng.randint(0, 20)
        t, out = 0, []
        for r in rows[:done]:
            t = max(t, r["enqueue_us"]) + rng.randint(0, 4_000)
            out.append(dict(enqueue_us=r["enqueue_us"], size_bytes=r["size_bytes"], success_us=t))
        successes[sta] = out
        queued[sta] = [(r["enqueue_us"], r["size_bytes"]) for r in rows[done:]]
    expected = trm.expected_fragments_of(frames)
    diag = trm.frame_diagnostics(dict(by_sta), successes, [], 50_000, expected_fragments=expected, id_key="frame_id")
    outcomes = trm.frame_outcomes(records, successes, {}, queued)
    delays = defaultdict(list)
    for f in frames:
        o = outcomes[(f["sta_id"], f["frame_id"])]
        if f["epoch_us"] >= 50_000 and len(o["success_us"]) == o["n"]:
            delays[f["sta_id"]].append(max(o["success_us"]) - f["epoch_us"])
    assert {sta: percentile(v, 95) for sta, v in delays.items()} == {
        sta: v for sta, v in diag["group_completion_p95_by_sta_us"].items() if delays.get(sta)}
    assert diag["unfinished_groups"] > 0


def test_frame_metrics_definitions_on_hand_made_data():
    """손으로 만든 자료: 완료·종료 미완료·PDB 만족(경계 포함)·늦음·폐기·미전달·코호트 끝 경계·구간별."""
    pdb, episode, warmup = 30_000, 200_000, 10_000
    # STA 1: 프레임 0(epoch 0, 워밍업 전), 1(epoch 20000, 2조각, 마지막 50000 = 정확히 PDB → 만족),
    #        2(epoch 60000, 1조각, 100000 → 늦음), 3(epoch 170000 = 끝 − PDB → PDB 코호트 밖, 미완료).
    # STA 2: 프레임 0(epoch 30000, 2조각 중 하나 폐기), 1(epoch 100000, 1조각, 120000 → 만족),
    #        2(epoch 150000, 1조각, 끝까지 큐 → 미전달).
    records, frames = [], []

    def add(sta, fid, epoch, n):
        frames.append(dict(sta_id=sta, frame_id=fid, epoch_us=epoch, n_fragments=n, frame_bytes=1_500 * n))
        records.extend(dict(sta_id=sta, frame_id=fid, fragment_id=i, size_bytes=1_500, epoch_us=epoch,
                            enqueue_us=epoch) for i in range(n))

    add(1, 0, 0, 1)
    add(1, 1, 20_000, 2)
    add(1, 2, 60_000, 1)
    add(1, 3, 170_000, 1)
    add(2, 0, 30_000, 2)
    add(2, 1, 100_000, 1)
    add(2, 2, 150_000, 1)
    s = lambda e, t: dict(enqueue_us=e, size_bytes=1_500, success_us=t)  # noqa: E731
    successes = {1: [s(0, 5_000), s(20_000, 40_000), s(20_000, 50_000), s(60_000, 100_000)],
                 2: [s(30_000, 35_000), s(100_000, 120_000)]}
    queued = {1: [(170_000, 1_500)], 2: [(150_000, 1_500)]}
    dropped = {1: [], 2: [(30_000, 1_500)]}
    phases = [dict(label="a", start_us=warmup, end_us=100_000, sta_ids=[1, 2]),
              dict(label="b", start_us=100_000, end_us=episode, sta_ids=[1, 2])]
    out = trm.frame_metrics(records, frames, successes, queued, dropped, phases=phases, warmup_us=warmup,
                            episode_us=episode, pdb_us=pdb, target=0.99)
    assert out["frame_completion"] is None and "drops" in out["frame_completion_note"]
    whole = out["pdb_whole"]
    assert (whole["start_us"], whole["end_us"]) == (warmup, episode - pdb)
    assert whole["per_sta"][1] == dict(cohort=2, satisfied=1, late=1, dropped=0, undelivered=0, rate=0.5)
    assert whole["per_sta"][2] == dict(cohort=3, satisfied=1, late=0, dropped=1, undelivered=1, rate=1 / 3)
    assert whole["worst_sta"] == 2 and whole["worst_sta_rate"] == 1 / 3
    assert whole["fraction_sta_meeting_target"] == 0 and whole["pooled_rate"] == 2 / 5
    assert whole["unsatisfied"] == dict(late=1, dropped=1, undelivered=1)
    assert out["pdb_by_phase"]["a"]["cohort_frames"] == 3 and out["pdb_by_phase"]["b"]["cohort_frames"] == 2
    assert out["pdb_by_phase"]["b"]["end_us"] == episode - pdb

    # 폐기를 없애면 FIFO 프레임 완료가 정의된다: STA 2 프레임 0의 두 조각이 35000·36000에 성공.
    successes[2] = [s(30_000, 35_000), s(30_000, 36_000), s(100_000, 120_000)]
    dropped[2] = []
    out = trm.frame_metrics(records, frames, successes, queued, dropped, phases=phases, warmup_us=warmup,
                            episode_us=episode, pdb_us=pdb, target=0.99)
    fc = out["frame_completion"]
    assert fc["group_completion_p95_by_sta_us"] == {1: pytest.approx(30_000 + 0.95 * (40_000 - 30_000)),
                                                    2: pytest.approx(6_000 + 0.95 * (20_000 - 6_000))}
    assert (fc["completed_groups"], fc["unfinished_groups"], fc["unfinished_fragments"]) == (4, 2, 2)
    assert fc["unfinished_max_age_us"] == episode - 150_000
    assert out["frame_completion_by_phase"]["b"]["completed_frames"] == 1
    assert out["pdb_whole"]["per_sta"][2]["satisfied"] == 2


def test_frame_outcomes_rejects_mismatch():
    records = [dict(sta_id=1, frame_id=0, fragment_id=0, size_bytes=1_500, epoch_us=0, enqueue_us=0)]
    with pytest.raises(ValueError, match="다중집합"):
        trm.frame_outcomes(records, {1: []}, {}, {})
    with pytest.raises(ValueError, match="입력에 없는"):
        trm.frame_outcomes(records, {1: [dict(enqueue_us=5, size_bytes=1_500, success_us=9)]}, {}, {1: [(0, 1_500)]})
    twin = records + [dict(sta_id=1, frame_id=1, fragment_id=0, size_bytes=1_500, epoch_us=0, enqueue_us=0)]
    with pytest.raises(ValueError, match="모호"):
        trm.frame_outcomes(twin, {}, {}, {1: [(0, 1_500), (0, 1_500)]})


# ----------------------------------------------------------------------
# 깨뜨리기(적대적 패스)에서 더한 경계
# ----------------------------------------------------------------------
@pytest.mark.parametrize("jitter", (False, True))
def test_frame_exactly_at_activity_end_is_not_enqueued(jitter):
    """활성 구간 끝은 반열린 경계: epoch가 정확히 끝인 프레임은 큐에 들지 않는다(그 난수는 소비된다) — 실제 generator와 같다."""
    seed, k = 6, 3
    rng = RngStreams(seed).traffic(5)          # STA 5는 S3a 가운데 구간에만 활성 — 그 스트림의 첫 추첨이 위상이다
    phase = rng.randint(0, tri.PHASE_MAX_US)
    flow = tri.Tr38838Model1Flow(jitter)
    grid = [flow.frame_arrivals(i, rng)[0][0] for i in range(k + 1)]
    phase_us = phase + grid[k]                 # 가운데 구간 길이 = 위상 + k번째 격자 시각 → k번째 프레임 epoch = 구간 끝
    layout = tri.s3_layout("S3a", episode_us=3 * phase_us, warmup_us=0, window_us=1)
    records, frames = tri.input_data(seed, layout, jitter=jitter)
    sta5 = [f for f in frames if f["sta_id"] == 5]
    assert [f["grid_index"] for f in sta5] == list(range(k))
    assert sta5[-1]["epoch_us"] < 2 * phase_us == phase_us + phase + grid[k]
    spec = tri.make_s3_scenario("S3a", traffic=tri.TRAFFIC_TR38838M1, episode_us=3 * phase_us, warmup_us=0,
                                window_us=1, jitter=jitter)
    actual, sim = _actual_arrivals(spec.build(seed))
    assert actual[5] == [(r["enqueue_us"], r["size_bytes"]) for r in records if r["sta_id"] == 5]


def test_pdb_target_boundary_and_exact_budget():
    """만족률 = 목표(99/100)이면 목표 충족으로 센다. 성공 = epoch + PDB 정확히 같으면 만족, 1 µs 넘으면 늦음."""
    frames = [dict(sta_id=1, frame_id=i, epoch_us=1_000 * i, n_fragments=1) for i in range(100)]
    outcomes = {(1, i): dict(n=1, success_us=[1_000 * i + (30_000 if i else 30_001)], dropped=0, queued=0)
                for i in range(100)}
    out = trm.pdb_satisfaction(frames, outcomes, [dict(label="w", start_us=0, end_us=10**9, sta_ids=[1])],
                               episode_us=10**9, pdb_us=30_000, target=0.99)["w"]
    assert out["per_sta"][1]["late"] == 1 and out["worst_sta_rate"] == 0.99
    assert out["fraction_sta_meeting_target"] == 1.0


# ----------------------------------------------------------------------
# 결정 109 — 보조 PDB 10 ms(같은 정의, 같은 실행)
# ----------------------------------------------------------------------
def _aux_case(delays, *, episode=1_000_000, warmup=0, aux=10_000):
    """STA 1 하나, 프레임마다 2조각(첫 조각 1 ms, 둘째 조각 = 그 프레임의 지연) — {epoch: 지연}. 지연 None = 끝까지 큐(그 뒤도 큐)."""
    records, frames, succ, queued = [], [], [], []
    for fid, (epoch, delay) in enumerate(sorted(delays.items())):
        frames.append(dict(sta_id=1, frame_id=fid, epoch_us=epoch, n_fragments=2))
        for i in range(2):
            records.append(dict(sta_id=1, frame_id=fid, fragment_id=i, size_bytes=1500, epoch_us=epoch, enqueue_us=epoch))
        for t in (epoch + 1_000, None if delay is None else epoch + delay):
            if t is None or queued:
                queued.append((epoch, 1500))
            else:
                succ.append(dict(enqueue_us=epoch, size_bytes=1500, success_us=t))
    phases = [dict(label="a", start_us=warmup, end_us=episode // 2, sta_ids=[1]),
              dict(label="b", start_us=episode // 2, end_us=episode, sta_ids=[1])]
    return trm.frame_metrics(records, frames, {1: succ}, {1: queued}, {1: []}, phases=phases, warmup_us=warmup,
                             episode_us=episode, pdb_us=30_000, target=0.99, aux_pdb_us=aux)


def test_aux_pdb_exact_budget_boundary():
    """정확히 10 ms = 보조 만족, 10 ms + 1 µs = 보조 늦음(주 30 ms는 둘 다 만족). 30 ms 정확히 = 주 만족·보조 늦음, +1 µs = 둘 다 늦음."""
    out = _aux_case({100_000: 10_000, 200_000: 10_001, 300_000: 30_000, 400_000: 30_001})
    p, a = out["pdb_whole"]["per_sta"][1], out["pdb_aux_whole"]["per_sta"][1]
    assert (p["cohort"], p["satisfied"], p["late"]) == (4, 3, 1)
    assert (a["cohort"], a["satisfied"], a["late"]) == (4, 1, 3)
    assert out["pdb_whole"]["pdb_us"] == 30_000 and out["pdb_aux_whole"]["pdb_us"] == 10_000
    assert out["pdb_aux_whole"]["target"] == out["pdb_whole"]["target"] == 0.99


def test_aux_pdb_uses_its_own_cohort_horizon():
    """코호트 상한 = 끝 − 각자의 PDB: epoch ∈ [끝 − 30 ms, 끝 − 10 ms)는 보조 코호트에만, 끝 − 10 ms 이상은 둘 다 밖(구간별도 같은 상한)."""
    end = 1_000_000
    out = _aux_case({100_000: 5_000, end - 30_001: 5_000, end - 30_000: 5_000, end - 10_001: 5_000, end - 10_000: None},
                    episode=end)
    assert (out["pdb_whole"]["start_us"], out["pdb_whole"]["end_us"]) == (0, end - 30_000)
    assert (out["pdb_aux_whole"]["start_us"], out["pdb_aux_whole"]["end_us"]) == (0, end - 10_000)
    assert out["pdb_whole"]["cohort_frames"] == 2 and out["pdb_aux_whole"]["cohort_frames"] == 4
    assert out["pdb_whole"]["pooled_rate"] == out["pdb_aux_whole"]["pooled_rate"] == 1.0
    assert out["pdb_by_phase"]["b"]["end_us"] == end - 30_000 and out["pdb_aux_by_phase"]["b"]["end_us"] == end - 10_000
    assert out["pdb_by_phase"]["b"]["cohort_frames"] == 1 and out["pdb_aux_by_phase"]["b"]["cohort_frames"] == 3
    assert out["pdb_by_phase"]["a"] == {**out["pdb_aux_by_phase"]["a"], "pdb_us": 30_000}


def test_aux_pdb_is_the_same_definition_and_optional():
    """보조를 끄면 보조 키가 없고 주 PDB 키는 바뀌지 않는다. 미전달(프레임 45부터 FIFO로 끝까지 큐)은 두 PDB에서 같은 불만족 원인이다.
    잘못된 보조 값은 거부."""
    delays = {50_000 + 16_667 * k: (3_000 + 997 * k) % 41_000 for k in range(50)}
    delays[50_000 + 16_667 * 45] = None
    on = _aux_case(delays, warmup=40_000)
    off = _aux_case(delays, warmup=40_000, aux=None)
    assert "pdb_aux_whole" not in off and "pdb_aux_by_phase" not in off
    assert {k: v for k, v in on.items() if not k.startswith("pdb_aux_")} == off
    assert on["pdb_aux_whole"]["unsatisfied"]["undelivered"] == on["pdb_whole"]["unsatisfied"]["undelivered"] == 5
    assert on["pdb_aux_whole"]["unsatisfied"]["late"] > on["pdb_whole"]["unsatisfied"]["late"]
    for bad in (0, -10_000, True, 10_000.0, "10000"):
        with pytest.raises(ValueError, match="보조 PDB"):
            _aux_case(delays, aux=bad)


def test_aux_pdb_constant_and_flow_params():
    """보조 PDB 상수 = 10 ms(TR Table 5.5.2.1-1 선택 값, 결정 109), 주 PDB 30 ms 그대로. 플로우 기록 파라미터에 함께 실린다."""
    assert (tri.PDB_US, tri.PDB_AUX_US, tri.PDB_TARGET) == (30_000, 10_000, 0.99)
    for jitter in (False, True):
        p = tri.Tr38838Model1Flow(jitter).params()
        assert (p["pdb_us"], p["pdb_aux_us"], p["pdb_target"]) == (30_000, 10_000, 0.99)
