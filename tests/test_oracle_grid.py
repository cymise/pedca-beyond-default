"""정적 오라클 그리드 (`experiments/oracle_grid.py`) — 학습 사다리 0단, 작업 3.

고정하는 성질 여섯 묶음:

  1. 조합 열거 — 거친 72 / 전수 720, CWmin ≤ CWmax, 축 값, 기본값(D2.0 Table 37-1) 포함,
     거친 ⊂ 전수, 전수 = 표준 검사(`PedcaConfig.validate`)를 통과하는 조합 전부(AIFSN 1–2).
  2. 주입 — STA 뷰·`config_summary()`에 닿는다, AP(`ap_edca` 뷰)는 무관, 표준 밖 거부,
     pickle·`Simulator` 생성에서 살아남는다. `dataclasses.replace`는 AIFSN을 되돌린다
     (그래서 env를 거치지 않는다 — 스크립트 독스트링).
  3. KPI — 같은 설정·seed의 하네스 P0 에피소드(창 1 s, warm-up 0)의 **전체 KPI와 같다**
     (기본값, 그리고 AIFSN 2의 비기본 조합을 build에 실은 경우). 지문까지 같다.
  4. runs.csv — 열·정확한 왕복·resume(건너뜀, 설정 불일치·헤더 불일치 거부, 잘린 줄 정리)·
     덮어쓰기 보호·프로세스 풀 = 순차.
  5. 요약 — 메뉴 후보 중복 제거, 이득·paired CI 산술, 동률 규칙·같은 궤적, 히트맵 단면,
     summary 형식, dry-run.
  6. `--bandwidth`(작업 4b) — 기본 80 = `intel_1144_config` 기본, 인자가 run_grid·설정·runs.csv·
     요약 머리까지 간다(`config_summary()`에는 대역폭이 없다), 20 MHz에서도 하네스 P0와 KPI·지문이
     같다, resume는 다른 대역폭을 거부한다, 기본이면 dry-run 출력이 예전과 같다.

**시뮬레이터·하네스는 읽기·호출만 한다.** 실행 길이는 배선 점검용으로 짧다(숫자는 의미 없음).
"""

from __future__ import annotations

import csv
import functools
import importlib.util
import inspect
import itertools
import json
import math
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from pedca_sim import PedcaConfig, SimConfig, Simulator
from pedca_sim.agent import ParamAction
from pedca_sim.harness import (
    DefaultPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    run_episode,
    s1_intel,
)
from pedca_sim.harness.kpi import KPI_KEYS
from pedca_sim.harness.report import mean_ci95
from pedca_sim.scenarios import intel_1144_config, intel_num_vo

EXPERIMENTS = Path(__file__).resolve().parent.parent / "experiments"
SCRIPT = EXPERIMENTS / "oracle_grid.py"


def _load():
    """`experiments/`는 패키지가 아니다 — 파일에서 적재하고 이름으로 등록한다.

    등록하는 이유: 프로세스 풀이 `run_task`·`Task`를 **이름으로** pickle한다
    (`oracle_grid.run_task`). 자식은 `experiments/`가 sys.path에 있어야 그 이름을 찾는다
    (풀 테스트가 `monkeypatch.syspath_prepend`로 넣는다).
    """
    name = "oracle_grid"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


og = _load()
Combo = og.Combo
DEFAULT = og.DEFAULT_COMBO

#: 비기본 조합 — 여섯 필드 중 다섯이 기본값과 다르다 (AIFSN 1 포함).
ODD = Combo(aifsn=1, cwmin=1, cwmax=3, cwds=2, psrc_threshold=4, qsrc_threshold=1)
#: AIFSN만 기본값(2)이고 나머지가 다른 조합 — env 경로가 다시 쓰지 않는 비기본 조합.
ODD_A2 = Combo(aifsn=2, cwmin=3, cwmax=7, cwds=0, psrc_threshold=4, qsrc_threshold=1)

#: KPI 비교 실행 — 1 s 창 2개(두 번째는 0.1 s에서 잘린다), 4 STA(VO 1, 비-VO 3, AP 다운링크).
KPI_EPISODE_US = 1_100_000
KPI_SEED = 2
#: 배선 점검용 짧은 실행 (us).
TINY_US = 20_000


def _same(a, b) -> bool:
    """NaN끼리도 같다고 보는 동등."""
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


def _quiet(_msg: str) -> None:
    pass


# ======================================================================
# 1. 조합 열거
# ======================================================================
def test_coarse_grid_is_the_72_combos_of_the_spec_axes():
    combos = og.coarse_grid()
    assert len(combos) == 72 == len(set(combos))
    assert {c.aifsn for c in combos} == {1, 2}
    assert {(c.cwmin, c.cwmax) for c in combos} == {(1, 3), (3, 7), (7, 7)}
    assert {c.cwds for c in combos} == {0}
    assert {c.psrc_threshold for c in combos} == {1, 2, 3, 4}
    assert {c.qsrc_threshold for c in combos} == {1, 2, 3}


def test_full_grid_is_720_with_every_cw_pair_cwmin_le_cwmax():
    combos = og.full_grid()
    assert len(combos) == 720 == len(set(combos))
    pairs = {(c.cwmin, c.cwmax) for c in combos}
    assert pairs == {(lo, hi) for lo in (0, 1, 3, 7) for hi in (0, 1, 3, 7) if lo <= hi}
    assert len(pairs) == 10
    assert {c.aifsn for c in combos} == {1, 2}
    assert {c.cwds for c in combos} == {0, 1, 2}
    assert {c.psrc_threshold for c in combos} == {1, 2, 3, 4}
    assert {c.qsrc_threshold for c in combos} == {1, 2, 3}


@pytest.mark.parametrize("grid", ["coarse", "full"])
def test_every_combo_has_cwmin_le_cwmax_and_passes_the_standard_check(grid):
    for combo in og.GRIDS[grid]():
        assert combo.cwmin <= combo.cwmax
        PedcaConfig(**combo.pedca_fields()).validate(strict=True)  # §9.4.2.360.3


def test_the_full_grid_is_every_standard_encodable_combo_with_aifsn_1_or_2():
    """상위 집합을 시뮬레이터 자신의 표준 검사로 걸러 낸 것 = 전수 그리드 (AIFSN은 스펙대로 1–2)."""
    passing = set()
    for aifsn, cwmin, cwmax, cwds, psrc, qsrc in itertools.product(
        (1, 2), range(8), range(8), range(4), range(6), range(5)
    ):
        fields = dict(aifsn=aifsn, cwmin=cwmin, cwmax=cwmax, cwds=cwds,
                      psrc_threshold=psrc, qsrc_threshold=qsrc)
        if cwmin <= cwmax and not PedcaConfig(**fields).validate(strict=False):
            passing.add(Combo(**fields))
    assert passing == set(og.full_grid())


def test_the_coarse_grid_is_a_subset_of_the_full_grid():
    assert set(og.coarse_grid()) <= set(og.full_grid())


def test_the_default_is_table_37_1_and_in_both_grids():
    # D2.0 Table 37-1 AC_VO 행 (docs/REFERENCES.md) — 리터럴로 한 번 더 고정한다.
    assert DEFAULT == Combo(aifsn=2, cwmin=7, cwmax=7, cwds=0, psrc_threshold=1, qsrc_threshold=2)
    assert DEFAULT == Combo.from_pedca(PedcaConfig())
    assert DEFAULT in og.coarse_grid() and DEFAULT in og.full_grid()


def test_labels_are_unique_and_name_every_field():
    labels = [c.label for c in og.full_grid()]
    assert len(set(labels)) == len(labels)
    assert DEFAULT.label == "a2_cw7-7_ds0_p1_q2"
    assert "," not in "".join(labels)  # CSV 칸에 그대로 쓴다


# ======================================================================
# 2. 주입
# ======================================================================
def test_injection_reaches_every_sta_view_and_the_config_summary():
    num_sta = 8
    cfg = og.build_config(ODD, num_sta, 1, episode_us=10_000)
    sim = Simulator(cfg)
    bss = cfg.bss[0]
    for sta in sim.stations:
        assert sta.pedca_params is bss.pedca  # 뷰 = BSS 객체 그 자체
        assert Combo.from_pedca(sta.pedca_params) == ODD
    num_vo = intel_num_vo(num_sta)
    assert [s.id for s in sim.stations if s.pedca_enabled] == list(range(1, num_vo + 1))
    summary = sim.config_summary()
    assert summary["pedca_aifsn"] == [ODD.aifsn]
    assert summary["pedca_enabled"] == [True]
    assert summary["num_pedca"] == [num_vo]
    assert og.read_sta_views(sim) == (ODD, num_vo)
    # 최상위 cfg.pedca도 같은 값 (설정 객체가 스스로 모순되지 않게).
    assert Combo.from_pedca(cfg.pedca) == ODD


def test_injection_leaves_the_ap_edca_view_alone():
    """AP의 EDCA 뷰는 `ap_edca`(CW 15/63) — 주입 전후 `config_summary`의 차이는 P-EDCA AIFSN뿐."""
    base = Simulator(intel_1144_config(8, 160, pedca=True, seed=1, sim_time_us=10_000))
    injected = Simulator(og.build_config(ODD, 8, 1, episode_us=10_000))
    ap = injected.stations[0]
    assert ap.is_ap and not ap.pedca_enabled
    assert ap.edca_params is injected.cfg.bss[0].ap_edca
    before, after = base.config_summary(), injected.config_summary()
    assert after["ap_edca_params"] == before["ap_edca_params"]
    assert after["ap_edca_params"][0]["cwmax"]["BE"] == 63
    assert {k for k in before if before[k] != after[k]} == {"pedca_aifsn"}
    # AIFSN이 기본값인 조합은 config_summary에 흔적이 없다 — 그래서 runs.csv가 STA 뷰를
    # 직접 되읽어 `cfg_sta_view`로 싣는다.
    same_aifsn = Simulator(og.build_config(ODD_A2, 8, 1, episode_us=10_000)).config_summary()
    assert same_aifsn == before


@pytest.mark.parametrize(
    "bad",
    [
        Combo(3, 7, 7, 0, 1, 2),   # AIFSN 3: reserved
        Combo(2, 5, 7, 0, 1, 2),   # CWmin 5: 2^ECW-1 아님
        Combo(2, 7, 15, 0, 1, 2),  # CWmax 15: ECW > 3
        Combo(2, 7, 7, 3, 1, 2),   # CWds 3: reserved
        Combo(2, 7, 7, 0, 5, 2),   # PSRC 5
        Combo(2, 7, 7, 0, 1, 0),   # QSRC 0: reserved
    ],
)
def test_out_of_standard_values_are_rejected_and_leave_the_config_untouched(bad):
    cfg = intel_1144_config(4, 160, pedca=True, seed=1, sim_time_us=10_000)
    with pytest.raises(ValueError):
        og.inject_pedca(cfg, bad)
    assert Combo.from_pedca(cfg.bss[0].pedca) == DEFAULT
    assert Combo.from_pedca(cfg.pedca) == DEFAULT


def test_the_abbreviated_config_is_refused():
    with pytest.raises(ValueError, match="명시형"):
        og.inject_pedca(SimConfig(), ODD)


def test_injected_aifsn_survives_pickling_and_simulator_construction():
    """프로세스 풀은 설정이 아니라 Task를 넘기지만, 설정을 pickle해도 AIFSN 1이 남는다."""
    cfg = pickle.loads(pickle.dumps(og.build_config(ODD, 4, 1, episode_us=10_000)))
    sim = Simulator(cfg)
    assert og.read_sta_views(sim)[0] == ODD
    assert sim.config_summary()["pedca_aifsn"] == [1]


def test_dataclass_replace_would_undo_an_injected_aifsn():
    """`replace`는 `__post_init__` → `apply_agile_mode()`로 P-EDCA AIFSN을 2로 민다 —
    얕은 복사라 원본 BSS 객체까지. env.reset()이 이 복사를 하므로 스크립트는 env를 쓰지 않는다."""
    cfg = og.build_config(ODD, 4, 1, episode_us=10_000)
    copy = replace(cfg)
    assert copy.bss[0].pedca.aifsn == 2
    assert cfg.bss[0].pedca.aifsn == 2  # 원본도 되돌아갔다
    assert copy.bss[0].pedca.psrc_threshold == ODD.psrc_threshold  # AIFSN 외 필드는 남는다


def test_a_divergent_sta_view_is_caught_by_the_readback():
    sim = Simulator(og.build_config(DEFAULT, 4, 1, episode_us=10_000))
    sim.apply_params(ParamAction(pedca={"psrc_threshold": 3}), sta_id=2)
    with pytest.raises(RuntimeError, match="P-EDCA 뷰"):
        og.read_sta_views(sim)


# ======================================================================
# 3. KPI — 하네스 P0 에피소드의 전체 KPI와 같다
# ======================================================================
@pytest.fixture(scope="module")
def default_pair():
    row = og.run_task(og.Task(DEFAULT, 4, KPI_SEED, KPI_EPISODE_US, 160, "coarse"))
    scenario = s1_intel(4, 160, episode_us=KPI_EPISODE_US, window_us=1_000_000, warmup_windows=0)
    ep = run_episode(scenario, PolicySpec("P0", DefaultPolicy), KPI_SEED)
    return row, ep


def test_kpi_columns_are_the_harness_keys_minus_the_decision_keys():
    decision = {"decisions", "actions_applied", "rejections", "decision_ms_mean", "decision_ms_max"}
    assert og.ORACLE_KPI_KEYS == tuple(k for k in KPI_KEYS if k not in decision)
    assert set(og.ORACLE_KPI_KEYS) <= set(og.RUN_COLUMNS)
    assert og.RUN_COLUMNS[:3] == ("combo", "num_sta", "seed")
    assert {"wall_s", "fingerprint", *og.PARAM_COLUMNS} <= set(og.RUN_COLUMNS)


def test_kpi_equals_the_harness_p0_episode_kpi(default_pair):
    row, ep = default_pair
    assert ep.num_windows == 2 and ep.window_us == 1_000_000
    mismatched = [k for k in og.ORACLE_KPI_KEYS if not _same(row[k], ep.kpi[k])]
    assert mismatched == []
    assert row["fingerprint"] == ep.fingerprint  # 같은 궤적
    # 빈 실행이 아니다 — P-EDCA까지 돌았다.
    assert row["vo_samples"] > 0 and row["be_txops"] > 0 and row["ds_transmitted"] > 0


def test_the_row_records_the_readback(default_pair):
    row, _ = default_pair
    assert tuple(row) == og.RUN_COLUMNS
    assert row["combo"] == row["cfg_sta_view"] == DEFAULT.label
    assert row["is_default"] is True
    assert (row["cfg_pedca_aifsn"], row["cfg_num_pedca"], row["cfg_ap_edca_cwmax_be"]) == (2, 1, 63)
    assert (row["num_vo"], row["bandwidth_mhz"], row["episode_us"]) == (1, 80, KPI_EPISODE_US)
    assert row["wall_s"] > 0


def test_kpi_equals_the_harness_for_an_injected_non_default_combo(default_pair):
    """AIFSN 2의 비기본 조합을 build에 실으면 하네스 P0도 같은 조합으로 돈다 — KPI·지문이 같다."""
    row = og.run_task(og.Task(ODD_A2, 4, KPI_SEED, KPI_EPISODE_US, 160, "coarse"))
    scenario = ScenarioSpec(
        name="og-odd-a2",
        build=functools.partial(og.build_config, ODD_A2, 4, episode_us=KPI_EPISODE_US),
        window_us=1_000_000,
        phases=(PhaseSpec("steady", 0, KPI_EPISODE_US),),
    )
    ep = run_episode(scenario, PolicySpec("P0", DefaultPolicy), KPI_SEED)
    assert [k for k in og.ORACLE_KPI_KEYS if not _same(row[k], ep.kpi[k])] == []
    assert row["fingerprint"] == ep.fingerprint
    assert row["fingerprint"] != default_pair[0]["fingerprint"]  # 주입이 궤적을 움직였다


def test_oracle_kpi_reads_only_the_run_result(default_pair):
    """`oracle_kpi`는 RunResult만으로 같은 값을 낸다 (역할을 StaStats에서 읽는다)."""
    result = Simulator(og.build_config(DEFAULT, 4, KPI_SEED, episode_us=KPI_EPISODE_US)).run()
    kpi = og.oracle_kpi(result)
    row, _ = default_pair
    assert all(_same(kpi[k], row[k]) for k in og.ORACLE_KPI_KEYS)
    roles = og.roles_from_result(result)
    assert (roles.ap_ids, roles.vo_ids, roles.non_vo_ids) == ((0,), (1,), (2, 3, 4))


# ======================================================================
# 4. runs.csv — 왕복·resume·보호·풀
# ======================================================================
def _tiny_grid(out_dir, combos, *, seeds=(1,), workers=1, episode_us=TINY_US, **kw):
    return og.run_grid(
        combos, grid="coarse", stas=[4], seeds=list(seeds), episode_us=episode_us,
        vo_msdu_bytes=160, workers=workers, out_dir=out_dir, log=_quiet, **kw,
    )


def _rows_by_key(path):
    rows, bad = og.load_runs(path)
    assert bad == 0
    return {(r["combo"], r["num_sta"], r["seed"]): r for r in rows}


def test_the_csv_round_trip_is_exact(tmp_path, default_pair):
    row = dict(default_pair[0])
    odd = dict(row, combo=ODD.label, **ODD.pedca_fields(), is_default=False,
               cfg_sta_view=ODD.label, worst_vo_p95_us=float("nan"), worst_vo_sta=None)
    path = tmp_path / og.RUNS_CSV
    og.write_runs(path, [row, odd])
    back, bad = og.load_runs(path)
    assert bad == 0 and len(back) == 2
    for original, loaded in zip([row, odd], back):
        assert all(_same(original[c], loaded[c]) for c in og.RUN_COLUMNS), original["combo"]
        assert all(type(original[c]) is type(loaded[c]) for c in og.RUN_COLUMNS
                   if original[c] is not None)


def test_resume_skips_rows_that_are_already_there(tmp_path):
    p4 = DEFAULT.with_(psrc_threshold=4)
    _, first, _ = _tiny_grid(tmp_path, [DEFAULT, p4])
    assert first == 2
    before = _rows_by_key(tmp_path / og.RUNS_CSV)
    q1 = DEFAULT.with_(qsrc_threshold=1)
    _, second, _ = _tiny_grid(tmp_path, [DEFAULT, p4, q1], resume=True)
    assert second == 1  # q1만 돌았다
    after = _rows_by_key(tmp_path / og.RUNS_CSV)
    assert set(after) == set(before) | {(q1.label, 4, 1)}
    for key, row in before.items():  # 다시 돌지 않았다 — wall_s까지 같다
        assert after[key]["wall_s"] == row["wall_s"]
    # 남은 게 없으면 요약만 다시 쓴다.
    _, third, _ = _tiny_grid(tmp_path, [DEFAULT, p4, q1], resume=True)
    assert third == 0
    assert (tmp_path / og.SUMMARY_MD).exists()


def test_an_existing_runs_csv_needs_resume_or_overwrite(tmp_path):
    _tiny_grid(tmp_path, [DEFAULT])
    with pytest.raises(FileExistsError, match="--resume"):
        _tiny_grid(tmp_path, [DEFAULT])
    _, executed, _ = _tiny_grid(tmp_path, [DEFAULT], overwrite=True)
    assert executed == 1


def test_resume_refuses_rows_from_a_different_setting(tmp_path):
    _tiny_grid(tmp_path, [DEFAULT])
    with pytest.raises(ValueError, match="섞지 않는다"):
        _tiny_grid(tmp_path, [DEFAULT], resume=True, episode_us=TINY_US + 10_000)


def test_resume_refuses_a_file_with_other_columns(tmp_path):
    (tmp_path / og.RUNS_CSV).write_text("combo,num_sta,seed\nx,4,1\n", encoding="utf-8")
    # 타이밍 관문(`check_resume_timing`, 결정 127)이 열 검사보다 먼저 돈다. config.json이 없으면 '타이밍 키 없는 옛 실행'으로
    # 보아 거기서 먼저 거부한다 — 표준 타이밍 시뮬레이터(키 13개)와 합친 트리에서 드러났다(적대적 검증 2026-11-23).
    with pytest.raises(ValueError, match="시뮬레이터 타이밍"):
        _tiny_grid(tmp_path, [DEFAULT], resume=True)
    # 타이밍이 지금 코드와 같은 폴더라면 열 검사가 거부한다(이 시험의 본래 대상).
    (tmp_path / og.CONFIG_JSON).write_text(
        json.dumps({"simulator_timing": og.rerun_chain.probe_identity()}), encoding="utf-8")
    with pytest.raises(ValueError, match="RUN_COLUMNS"):
        _tiny_grid(tmp_path, [DEFAULT], resume=True)


def test_resume_drops_a_truncated_last_line(tmp_path):
    _tiny_grid(tmp_path, [DEFAULT])
    path = tmp_path / og.RUNS_CSV
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{DEFAULT.with_(psrc_threshold=2).label},4,1,2,7")  # 중단으로 잘린 줄
    assert og.load_runs(path)[1] == 1
    messages = []
    kept = og.prepare_out(tmp_path, resume=True, overwrite=False, episode_us=TINY_US,
                          vo_msdu_bytes=160, log=messages.append)
    assert [r["combo"] for r in kept] == [DEFAULT.label]
    assert og.load_runs(path) == (kept, 0)  # 다시 써서 깨진 줄이 없다
    assert any("깨진 행 1개" in m for m in messages)


def test_the_process_pool_writes_the_same_rows_as_in_process(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(EXPERIMENTS))  # 자식이 `oracle_grid`를 이름으로 찾게
    combos = [DEFAULT, ODD]
    _tiny_grid(tmp_path / "one", combos, seeds=(1, 2), workers=1)
    _tiny_grid(tmp_path / "pool", combos, seeds=(1, 2), workers=2)
    one = og.load_runs(tmp_path / "one" / og.RUNS_CSV)[0]
    pool = og.load_runs(tmp_path / "pool" / og.RUNS_CSV)[0]
    strip = lambda rows: [{k: v for k, v in r.items() if k != "wall_s"} for r in rows]  # noqa: E731
    assert len(one) == 4
    assert all(
        all(_same(a[k], b[k]) for k in a) for a, b in zip(strip(one), strip(pool))
    )  # 완료 순서와 무관하게 결정적 순서로 다시 쓴다


def test_the_plan_runs_long_jobs_first_and_skips_done_keys():
    combos = og.coarse_grid()
    tasks = og.plan_tasks(combos, [4, 16, 8], [1, 2], episode_us=TINY_US,
                          vo_msdu_bytes=160, grid="coarse")
    assert len(tasks) == 72 * 3 * 2
    assert [t.num_sta for t in tasks] == sorted((t.num_sta for t in tasks), reverse=True)
    done = [(DEFAULT.label, 16, 1), (DEFAULT.label, 4, 2)]
    rest = og.plan_tasks(combos, [4, 16, 8], [1, 2], episode_us=TINY_US,
                         vo_msdu_bytes=160, grid="coarse", done=done)
    assert len(rest) == len(tasks) - 2
    assert not {t.key for t in rest} & set(done)


# ======================================================================
# 5. 요약 — 합성 행으로 산술·형식을 고정한다
# ======================================================================
def _synthetic(combo, num_sta, seed, worst, *, fingerprint=None, episode_us=5_000_000):
    """runs.csv 한 행의 모양을 갖춘 가짜 행 (요약 산술 검사용)."""
    num_vo = intel_num_vo(num_sta)
    row = {c: 1.0 for c in og.ORACLE_KPI_KEYS}
    row.update(
        combo=combo.label, num_sta=num_sta, seed=seed, **combo.pedca_fields(),
        is_default=combo == DEFAULT, grid="coarse", num_vo=num_vo, episode_us=episode_us,
        vo_msdu_bytes=160, bandwidth_mhz=80, cfg_sta_view=combo.label,
        cfg_pedca_aifsn=combo.aifsn, cfg_num_pedca=num_vo, cfg_ap_edca_cwmax_be=63,
        worst_vo_p95_us=float(worst), worst_vo_sta=1,
        fingerprint=fingerprint or f"fp-{combo.label}-{num_sta}-{seed}", wall_s=2.5,
    )
    return {c: row[c] for c in og.RUN_COLUMNS}


def _value(combo: Combo, num_sta: int, seed: int) -> float:
    """조합마다 다른 결정적 값 — 기본값이 최선이 아니도록."""
    return (
        10_000.0 + 50 * num_sta + 37 * combo.psrc_threshold - 23 * combo.qsrc_threshold
        + 11 * combo.cwmin + 300 * (combo.aifsn - 1) + 7 * seed
    )


def _grid_rows(combos, stas, seeds):
    return [_synthetic(c, n, s, _value(c, n, s)) for n in stas for c in combos for s in seeds]


def test_gain_and_paired_ci_arithmetic():
    seeds = [1, 2, 3]
    better = DEFAULT.with_(psrc_threshold=3)
    rows = [_synthetic(DEFAULT, 8, s, w) for s, w in zip(seeds, (10_000, 11_000, 12_000))]
    rows += [_synthetic(better, 8, s, w) for s, w in zip(seeds, (9_000, 9_900, 11_100))]
    stats = og.combo_stats(rows, [DEFAULT, better], [8], seeds)[8]
    stat = stats[better.label]
    assert stat.gain_pct == pytest.approx((11_000 - 10_000) / 11_000 * 100)
    expected = mean_ci95([-1_000, -1_100, -900])
    assert stat.paired == expected
    assert stat.paired["ci95_half"] == pytest.approx(4.303 * 100 / math.sqrt(3))
    assert og.best_of(stats).combo == better
    assert stats[DEFAULT.label].gain_pct == 0.0


def test_ties_prefer_the_default_and_equal_trajectories_are_counted():
    seeds = [1, 2]
    twin_a, twin_b = DEFAULT.with_(psrc_threshold=2), DEFAULT.with_(psrc_threshold=3)
    other = DEFAULT.with_(qsrc_threshold=1)
    rows = []
    for s in seeds:
        for combo in (twin_a, DEFAULT, twin_b):  # 기본값이 그리드 순서상 첫째가 아니어도
            rows.append(_synthetic(combo, 4, s, 5_000, fingerprint=f"same-{s}"))
        rows.append(_synthetic(other, 4, s, 6_000))
    combos = [twin_a, DEFAULT, twin_b, other]
    table = og.combo_stats(rows, combos, [4], seeds)[4]
    assert og.best_of(table).combo == DEFAULT
    assert [table[c.label].equiv for c in combos] == [3, 3, 3, 1]
    assert og.trajectory_classes(table, seeds) == 2


def test_incomplete_and_nan_cells_are_not_ranked():
    seeds = [1, 2]
    missing = DEFAULT.with_(psrc_threshold=2)
    nan = DEFAULT.with_(psrc_threshold=3)
    rows = [_synthetic(DEFAULT, 4, s, 9_000) for s in seeds]
    rows.append(_synthetic(missing, 4, 1, 1_000))                   # seed 2가 없다
    rows += [_synthetic(nan, 4, s, w) for s, w in ((1, 500), (2, float("nan")))]
    table = og.combo_stats(rows, [DEFAULT, missing, nan], [4], seeds)[4]
    assert not table[missing.label].complete and not table[nan.label].complete
    assert [s.combo for s in og.ranked(table)] == [DEFAULT]
    assert table[missing.label].equiv == 0


def test_menu_candidates_are_deduplicated_with_merged_sources():
    seeds = [1]
    shared_best = Combo(1, 1, 3, 0, 2, 1)  # STA 4와 8의 최선이 같다
    p3 = DEFAULT.with_(psrc_threshold=3)   # STA 12의 최선 = PSRC 변형 하나
    combos = [DEFAULT, shared_best, p3, DEFAULT.with_(psrc_threshold=2),
              DEFAULT.with_(psrc_threshold=4)]
    rows = []
    for n, winner in ((4, shared_best), (8, shared_best), (12, p3)):
        for combo in combos:
            rows.append(_synthetic(combo, n, 1, 1_000 if combo == winner else 9_000))
    stats = og.combo_stats(rows, combos, [4, 8, 12], seeds)
    menu = og.menu_candidates(stats, combos)
    assert [m["menu_id"] for m in menu] == [f"M{i}" for i in range(1, len(menu) + 1)]
    assert {m["menu"] for m in menu} == {"spec"}
    by_combo = {m["combo"]: m for m in menu}
    assert len(menu) == 5 == len(by_combo)  # best 3개 + default + 변형 3개 → 중복 제거 뒤 5
    assert by_combo[shared_best.label]["sources"] == "best@4;best@8"
    assert by_combo[p3.label]["sources"] == "best@12;default-psrc3"
    assert by_combo[DEFAULT.label]["sources"] == "default"
    assert by_combo[DEFAULT.with_(psrc_threshold=2).label]["sources"] == "default-psrc2"
    assert by_combo[shared_best.label]["gain_vs_default_pct_n4"] == pytest.approx(
        (9_000 - 1_000) / 9_000 * 100
    )


def test_menu_keeps_default_and_psrc_variants_when_every_best_is_the_default():
    seeds = [1]
    combos = [DEFAULT] + [DEFAULT.with_(psrc_threshold=p) for p in og.PSRC_VARIANTS]
    rows = [_synthetic(c, n, 1, 1_000 if c == DEFAULT else 2_000)
            for n in (4, 8) for c in combos]
    menu = og.menu_candidates(og.combo_stats(rows, combos, [4, 8], seeds), combos)
    assert [m["combo"] for m in menu] == [c.label for c in combos]
    assert menu[0]["sources"] == "best@4;best@8;default"


def test_the_aifsn2_only_best_and_menu_skip_aifsn1_combos():
    """DS-CTS 슬롯이 표준 2+DSr인 조합(AIFSN 2)만으로 고른 참고 최선·메뉴."""
    seeds = [1]
    a1 = Combo(1, 1, 3, 0, 3, 1)
    a2 = Combo(2, 1, 3, 0, 4, 1)
    combos = [DEFAULT, a1, a2]
    rows = [_synthetic(c, 8, 1, w) for c, w in ((DEFAULT, 9_000), (a1, 5_000), (a2, 6_000))]
    stats = og.combo_stats(rows, combos, [8], seeds)
    assert og.best_of(stats[8]).combo == a1
    assert og.best_of(stats[8], og.standard_ds_slot).combo == a2
    menu = og.menu_candidates(stats, combos, where=og.standard_ds_slot, menu="aifsn2-only",
                              prefix="A")
    assert menu[0]["combo"] == a2.label and menu[0]["sources"] == "best@8"
    assert [m["menu_id"] for m in menu][:2] == ["A1", "A2"]
    assert {m["menu"] for m in menu} == {"aifsn2-only"}
    assert og._counts_vs_default(stats[8], og.standard_ds_slot) == (1, 0, 1)


def test_heatmap_rows_cover_psrc_by_qsrc_in_two_slices():
    combos = og.coarse_grid()
    seeds = [1, 2]
    stats = og.combo_stats(_grid_rows(combos, [4, 8], seeds), combos, [4, 8], seeds)
    rows = og.heatmap_rows(stats, combos)
    assert len(rows) == 2 * 2 * 4 * 3  # STA 2 × 단면 2 × PSRC 4 × QSRC 3
    for n in (4, 8):
        best = og.best_of(stats[n]).combo
        best_slice = [r for r in rows if r["num_sta"] == n and r["slice"] == "best"]
        assert {(r["aifsn"], r["cwmin"], r["cwmax"], r["cwds"]) for r in best_slice} == {
            (best.aifsn, best.cwmin, best.cwmax, best.cwds)
        }
        assert sum(r["is_best"] for r in best_slice) == 1
        default_slice = [r for r in rows if r["num_sta"] == n and r["slice"] == "default"]
        assert sum(r["is_default"] for r in default_slice) == 1
        assert all(r["n"] == 2 for r in best_slice + default_slice)


def test_summary_has_every_required_section(tmp_path):
    combos = og.coarse_grid()
    stas, seeds = [4, 8], [1, 2, 3]
    og.write_runs(tmp_path / og.RUNS_CSV, _grid_rows(combos, stas, seeds))
    text = og.summarize_dir(tmp_path, combos, grid="coarse", stas=stas, seeds=seeds,
                            episode_us=5_000_000, vo_msdu_bytes=160)
    assert (tmp_path / og.SUMMARY_MD).read_text(encoding="utf-8") == text
    for heading in ("## 기본값 vs 최선 — STA 수별", "## STA 4 (VO 1)", "## STA 8 (VO 2)",
                    "### 상위 8", "### PSRC × QSRC — 최선 단면", "### PSRC × QSRC — D2.0 기본값 단면",
                    "## 메뉴 후보", "## 벽시계", "**판정 없음**"):
        assert heading in text, heading
    assert "432 / 432회" in text
    top8 = text.split("### 상위 8")[1].split("###")[0]
    assert sum(1 for line in top8.splitlines() if line.startswith("| ") and line[2].isdigit()) == 8
    # 표의 열 수가 머리와 같다 (마크다운 표가 깨지지 않는다).
    for block in text.split("\n\n"):
        table = [line for line in block.splitlines() if line.startswith("|")]
        if table:
            assert len({line.count("|") for line in table}) == 1, table[0]
    with (tmp_path / og.MENU_CSV).open(newline="", encoding="utf-8") as f:
        menu = list(csv.DictReader(f))
    spec = [m for m in menu if m["menu"] == "spec"]
    aifsn2 = [m for m in menu if m["menu"] == "aifsn2-only"]
    assert spec and aifsn2 and len(spec) + len(aifsn2) == len(menu)
    assert f"중복 제거 뒤 K = {len(spec)}" in text
    assert f"AIFSN 2 한정 메뉴 후보 (STA 수별 최선을 AIFSN 2 안에서), K = {len(aifsn2)}" in text
    assert "### AIFSN 2 한정 최선" in text
    assert all(m["aifsn"] == "2" for m in aifsn2)
    with (tmp_path / og.HEATMAP_CSV).open(newline="", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 2 * 2 * 12


def test_the_summary_ignores_rows_outside_the_requested_axes(tmp_path):
    combos = [DEFAULT, DEFAULT.with_(psrc_threshold=4)]
    rows = _grid_rows(combos, [4], [1, 2])
    rows.append(_synthetic(DEFAULT, 8, 1, 1.0))                    # 요청 밖 STA
    rows.append(_synthetic(Combo(1, 0, 0, 2, 1, 1), 4, 1, 1.0))    # 요청 밖 조합
    og.write_runs(tmp_path / og.RUNS_CSV, rows)
    text = og.summarize_dir(tmp_path, combos, grid="coarse", stas=[4], seeds=[1, 2],
                            episode_us=5_000_000, vo_msdu_bytes=160)
    assert "4 / 4회" in text and "## STA 8" not in text


# ======================================================================
# CLI — dry-run·인자 검사
# ======================================================================
def test_dry_run_prints_counts_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "never"
    assert og.main(["--dry-run", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "72조합" in text and "전체 864회" in text and "남은 864회" in text
    assert "예상 벽시계" in text and "기본값 a2_cw7-7_ds0_p1_q2 포함: True" in text
    assert og.main(["--dry-run", "--full", "--out", str(out)]) == 0
    assert "720조합" in capsys.readouterr().out
    assert not out.exists()


def test_dry_run_with_resume_counts_only_the_remaining_runs(tmp_path, capsys):
    rows = [_synthetic(DEFAULT, 4, s, 1.0) for s in (1, 2, 3)]
    og.write_runs(tmp_path / og.RUNS_CSV, rows)
    og.main(["--dry-run", "--resume", "--out", str(tmp_path)])
    assert "이미 3회, 남은 861회" in capsys.readouterr().out
    og.main(["--dry-run", "--out", str(tmp_path)])
    assert "--resume 또는 --overwrite" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        ["--stas", "3", "--dry-run"],                 # 0467r1 표에 없는 STA 수
        ["--resume", "--overwrite", "--dry-run"],
        ["--coarse", "--full", "--dry-run"],
        ["--workers", "0", "--dry-run"],
        ["--seeds", "1,1", "--dry-run"],
    ],
)
def test_bad_arguments_are_refused(argv, capsys):
    with pytest.raises(SystemExit):
        og.main(argv)


# ======================================================================
# --combos — 열거 뒤 필터 (작업 4a 재seed 검사)
# ======================================================================
#: 재seed 검사의 메뉴 후보 8개 (작업 4a 스펙의 순서 그대로 — 그리드 순서와 다르다).
RESEED_MENU = (
    "a2_cw1-3_ds0_p2_q1", "a2_cw1-3_ds0_p3_q1", "a2_cw1-3_ds0_p4_q1", "a2_cw7-7_ds0_p1_q2",
    "a2_cw7-7_ds0_p1_q1", "a2_cw3-7_ds0_p4_q1", "a2_cw1-3_ds0_p4_q2", "a2_cw1-3_ds0_p1_q1",
)


def test_select_combos_filters_after_enumeration_in_grid_order():
    coarse = og.coarse_grid()
    picked = og.select_combos(coarse, list(reversed(RESEED_MENU)))
    assert [c.label for c in picked] == [c.label for c in coarse if c.label in RESEED_MENU]
    assert len(picked) == 8 and DEFAULT in picked
    assert set(og.select_combos(og.full_grid(), RESEED_MENU)) == set(picked)  # 거친 ⊂ 전수


@pytest.mark.parametrize(
    "names,pattern",
    [
        (["a2_cw1-3_ds0_p2_q9"], "없는 이름"),          # QSRC 9: 표준 밖 — 어느 그리드에도 없다
        ([DEFAULT.label, DEFAULT.label], "두 번"),
        ([], "하나도 없다"),
        (["a2_cw1-3_ds1_p2_q1"], "--full"),              # CWds 1: 전수 그리드에만 있다
    ],
)
def test_select_combos_refuses_unknown_duplicate_and_empty_names(names, pattern):
    with pytest.raises(ValueError, match=pattern):
        og.select_combos(og.coarse_grid(), names)
    assert [c.label for c in og.select_combos(og.full_grid(), ["a2_cw1-3_ds1_p2_q1"])] == [
        "a2_cw1-3_ds1_p2_q1"]


def test_dry_run_with_combos_counts_only_the_selected(tmp_path, capsys):
    out = tmp_path / "never"
    argv = ["--dry-run", "--combos", ",".join(RESEED_MENU), "--seeds", "4,5,6", "--out", str(out)]
    assert og.main(argv) == 0
    text = capsys.readouterr().out
    assert "grid=coarse: 8조합" in text and "전체 96회" in text and "남은 96회" in text
    assert "조합 선택: `--combos` 8 / 72조합" in text
    assert not out.exists()
    assert og.main(["--dry-run", "--out", str(out)]) == 0  # --combos가 없으면 예전 출력 그대로
    plain = capsys.readouterr().out
    assert "조합 선택" not in plain and "72조합" in plain and "전체 864회" in plain


@pytest.mark.parametrize(
    "value", ["a2_cw1-3_ds0_p2_q9", f"{DEFAULT.label},{DEFAULT.label}", ",", ""],
    ids=["unknown", "duplicate", "comma-only", "empty"],
)
def test_bad_combos_are_refused_by_the_cli(value, tmp_path):
    with pytest.raises(SystemExit):
        og.main(["--dry-run", "--combos", value, "--out", str(tmp_path / "never")])
    assert not (tmp_path / "never").exists()


def test_a_combos_run_writes_only_the_selected_rows_and_notes_it(tmp_path):
    p4q1 = "a2_cw1-3_ds0_p4_q1"
    argv = ["--combos", f"{DEFAULT.label},{p4q1}", "--stas", "4", "--seeds", "1",
            "--episode-s", str(TINY_US / 1e6), "--workers", "1", "--out", str(tmp_path)]
    assert og.main(argv) == 0
    rows = _rows_by_key(tmp_path / og.RUNS_CSV)
    assert set(rows) == {(DEFAULT.label, 4, 1), (p4q1, 4, 1)}
    assert {r["grid"] for r in rows.values()} == {"coarse"}  # 열거한 그리드 이름 그대로
    summary = (tmp_path / og.SUMMARY_MD).read_text(encoding="utf-8")
    assert "그리드: **coarse** (2조합)" in summary
    # 그리드 순서(AIFSN → CW → …)로 적는다 — CW 1/3이 7/7보다 먼저
    assert f"조합 선택: `--combos` 2 / 72조합 (`{p4q1}`, `{DEFAULT.label}`)" in summary
    for block in summary.split("\n\n"):  # 고른 조합 밖의 칸(nan·—)이 있어도 표가 깨지지 않는다
        table = [line for line in block.splitlines() if line.startswith("|")]
        if table:
            assert len({line.count("|") for line in table}) == 1, table[0]


# ======================================================================
# 6. --bandwidth — 채널 대역폭 인자 (작업 4b: 20 MHz = 0467r1 원문 설정)
# ======================================================================
#: 작업 4b의 대역폭 (11-24/0467r1 원문 설정).
BW20 = 20
#: 대역폭 말고는 같아야 하는 runs.csv 설정 열 (20 MHz 행 vs 80 MHz 행).
_SAME_SETTING = (
    "combo", "num_sta", "seed", "is_default", "grid", "num_vo", "episode_us", "vo_msdu_bytes",
    "cfg_sta_view", "cfg_pedca_aifsn", "cfg_num_pedca", "cfg_ap_edca_cwmax_be",
)


def test_the_default_bandwidth_is_the_intel_preset_default():
    """기본 80 MHz = `intel_1144_config`의 기본 — 둘이 갈라지면 "기본이면 예전과 같다"가 깨진다."""
    preset = inspect.signature(intel_1144_config).parameters["bandwidth_mhz"].default
    assert og.BANDWIDTH_MHZ == preset == 80
    # Task의 새 필드는 맨 뒤 + 기본값 — 예전 위치 인자 호출이 그대로 80 MHz다.
    assert og.Task(DEFAULT, 4, 1, TINY_US, 160, "coarse").bandwidth_mhz == 80
    assert og.Task(DEFAULT, 4, 1, TINY_US, 160, "coarse", BW20).bandwidth_mhz == BW20
    assert og.bandwidth_note(80) == "" and og.bandwidth_note(BW20) == ", 20 MHz"


def test_the_bandwidth_argument_reaches_run_grid(tmp_path, monkeypatch, capsys):
    """`--bandwidth`가 파싱되어 run_grid까지 간다 — 생략하면 80."""
    seen = []

    def fake_run_grid(combos, **kw):
        seen.append(kw["bandwidth_mhz"])
        return "", 0, 0.0

    monkeypatch.setattr(og, "run_grid", fake_run_grid)
    for argv in (["--bandwidth", "20"], [], ["--bandwidth", "40"], ["--bandwidth", "160"]):
        assert og.main([*argv, "--out", str(tmp_path)]) == 0
    assert seen == [20, 80, 40, 160]


@pytest.mark.parametrize("value", ["30", "0", "-20", "20.5", "abc"])
def test_bad_bandwidths_are_refused(value, tmp_path):
    """시뮬레이터 PHY가 모르는 대역폭(`phy.data_tones`)·정수가 아닌 값은 거부 — 아무것도 쓰지 않는다."""
    with pytest.raises(SystemExit):
        og.main(["--dry-run", "--bandwidth", value, "--out", str(tmp_path / "never")])
    assert not (tmp_path / "never").exists()


def test_the_bandwidth_reaches_the_config_but_not_the_config_summary():
    """대역폭은 `cfg.phy`에만 닿는다. `config_summary()`에는 대역폭 키가 없어 20·80 MHz의 요약이
    **같다** — 그래서 runs.csv의 `bandwidth_mhz` 열은 시뮬레이터가 쥔 설정(`sim.cfg.phy`)에서 되읽는다."""
    cfg20 = og.build_config(DEFAULT, 8, 1, episode_us=10_000, bandwidth_mhz=BW20)
    cfg80 = og.build_config(DEFAULT, 8, 1, episode_us=10_000)
    assert (cfg20.phy.bandwidth_mhz, cfg80.phy.bandwidth_mhz) == (BW20, 80)
    assert replace(cfg20.phy, bandwidth_mhz=80) == cfg80.phy  # PHY에서 다른 것은 대역폭뿐
    sim20, sim80 = Simulator(cfg20), Simulator(cfg80)
    assert sim20.cfg.phy.bandwidth_mhz == BW20
    summary20, summary80 = sim20.config_summary(), sim80.config_summary()
    assert not [k for k in summary20 if "bandwidth" in k]
    assert summary20 == summary80
    # 주입은 대역폭과 무관하다.
    assert og.read_sta_views(sim20) == og.read_sta_views(sim80) == (DEFAULT, intel_num_vo(8))


#: 대역폭이 궤적을 반드시 움직이는 MSDU. 160 B는 그렇지 않다 — BE full buffer는 TXOP 예산을
#: 심볼 단위로 채워 어느 대역폭에서나 같은 길이이고(`bytes_for_duration`), VO MPDU 190 B 하나는
#: 20·80 MHz 모두 OFDM 심볼 1개(58 us)라 VO A-MPDU에 MSDU가 둘 이상 쌓일 때만 길이가 갈린다
#: (이 파일의 4대 × 1.1 s 실행은 160 B에서 두 대역폭의 지문이 같다). 16 kB A-MPDU는 20 MHz 793 us /
#: 80 MHz 221 us.
BW_MSDU = 16_000


def test_kpi_equals_the_harness_p0_episode_at_20_mhz():
    """20 MHz에서도 하네스 P0 에피소드(`s1_intel(..., bandwidth_mhz=20)`)의 전체 KPI·지문과 같고,
    같은 조합·STA·seed·길이의 80 MHz 실행과는 궤적이 다르다 (16 kB)."""
    row = og.run_task(og.Task(DEFAULT, 4, KPI_SEED, KPI_EPISODE_US, BW_MSDU, "coarse", BW20))
    scenario = s1_intel(4, BW_MSDU, episode_us=KPI_EPISODE_US, window_us=1_000_000,
                        warmup_windows=0, bandwidth_mhz=BW20, name="og-s1-n4-16kB-20MHz")
    ep = run_episode(scenario, PolicySpec("P0", DefaultPolicy), KPI_SEED)
    assert [k for k in og.ORACLE_KPI_KEYS if not _same(row[k], ep.kpi[k])] == []
    assert row["fingerprint"] == ep.fingerprint
    assert row["bandwidth_mhz"] == BW20 and tuple(row) == og.RUN_COLUMNS
    row80 = og.run_task(og.Task(DEFAULT, 4, KPI_SEED, KPI_EPISODE_US, BW_MSDU, "coarse"))
    assert row80["bandwidth_mhz"] == 80
    assert row["fingerprint"] != row80["fingerprint"]  # 대역폭이 궤적을 움직였다
    assert {c: row[c] for c in _SAME_SETTING} == {c: row80[c] for c in _SAME_SETTING}
    assert row["vo_samples"] > 0 and row["be_txops"] > 0


def test_a_20_mhz_grid_writes_the_bandwidth_column_and_the_summary_head(tmp_path, monkeypatch):
    """프로세스 풀로 돌려도(Task가 pickle로 건너간다) runs.csv `bandwidth_mhz` = 20, 요약 머리 = 20 MHz.

    궤적 차이는 보지 않는다 — 20 ms·160 B에서는 두 대역폭의 궤적이 같을 수 있다(`BW_MSDU` 주석).
    """
    monkeypatch.syspath_prepend(str(EXPERIMENTS))  # 자식이 `oracle_grid`를 이름으로 찾게
    combos = [DEFAULT, ODD_A2]
    _, executed, _ = _tiny_grid(tmp_path / "bw20", combos, seeds=(1, 2), workers=2, bandwidth_mhz=BW20)
    assert executed == 4
    _tiny_grid(tmp_path / "bw80", combos, seeds=(1, 2), workers=1)
    rows20 = _rows_by_key(tmp_path / "bw20" / og.RUNS_CSV)
    rows80 = _rows_by_key(tmp_path / "bw80" / og.RUNS_CSV)
    assert set(rows20) == set(rows80) and len(rows20) == 4
    assert {r["bandwidth_mhz"] for r in rows20.values()} == {BW20}
    assert {r["bandwidth_mhz"] for r in rows80.values()} == {80}
    for key, row in rows20.items():
        assert {c: row[c] for c in _SAME_SETTING} == {c: rows80[key][c] for c in _SAME_SETTING}
    head = "× {:g} s · {} MHz · VO MSDU 160 B"
    summary20 = (tmp_path / "bw20" / og.SUMMARY_MD).read_text(encoding="utf-8")
    summary80 = (tmp_path / "bw80" / og.SUMMARY_MD).read_text(encoding="utf-8")
    assert head.format(TINY_US / 1e6, BW20) in summary20 and "· 80 MHz ·" not in summary20
    assert head.format(TINY_US / 1e6, 80) in summary80


def test_resume_refuses_rows_from_another_bandwidth(tmp_path):
    """80 MHz 파일을 20으로, 20 MHz 파일을 기본(80)으로 잇는 것을 둘 다 거부하고 파일을 건드리지 않는다."""
    _tiny_grid(tmp_path / "bw80", [DEFAULT])
    path80 = tmp_path / "bw80" / og.RUNS_CSV
    before = path80.read_bytes()
    with pytest.raises(ValueError, match=r"섞지 않는다"):
        _tiny_grid(tmp_path / "bw80", [DEFAULT, ODD_A2], resume=True, bandwidth_mhz=BW20)
    with pytest.raises(SystemExit):  # CLI도 같은 거부 (parser.error)
        og.main(["--resume", "--bandwidth", "20", "--combos", DEFAULT.label, "--stas", "4",
                 "--seeds", "1", "--episode-s", str(TINY_US / 1e6), "--workers", "1",
                 "--out", str(tmp_path / "bw80")])
    assert path80.read_bytes() == before

    _tiny_grid(tmp_path / "bw20", [DEFAULT], bandwidth_mhz=BW20)
    with pytest.raises(ValueError, match=rf"\[\({TINY_US}, 160, 20\)\], 지금은 \({TINY_US}, 160, 80\)"):
        og.prepare_out(tmp_path / "bw20", resume=True, overwrite=False, episode_us=TINY_US,
                       vo_msdu_bytes=160, log=_quiet)  # bandwidth_mhz 생략 = 기본 80
    # 같은 대역폭이면 잇는다 — 남은 조합만 돈다.
    _, executed, _ = _tiny_grid(tmp_path / "bw20", [DEFAULT, ODD_A2], resume=True, bandwidth_mhz=BW20)
    assert executed == 1
    assert {r["bandwidth_mhz"] for r in _rows_by_key(tmp_path / "bw20" / og.RUNS_CSV).values()} == {BW20}


def test_dry_run_names_a_non_default_bandwidth_and_is_unchanged_at_80(tmp_path, capsys):
    out = tmp_path / "never"
    argv = ["--dry-run", "--bandwidth", "20", "--msdu", "16000", "--stas", "8,12,16", "--out", str(out)]
    assert og.main(argv) == 0
    text = capsys.readouterr().out
    assert "MSDU 16000 B, 20 MHz" in text and "전체 648회" in text and "남은 648회" in text
    assert "주의: 예상 시간 모형은 80 MHz 실측에서 맞춘 것이다 — 20 MHz(--bandwidth)의 단가는" in text
    assert not out.exists()
    # 기본(생략·명시 80)이면 대역폭을 싣지 않는다 — `--bandwidth` 이전 출력과 같다.
    assert og.main(["--dry-run", "--out", str(out)]) == 0
    implicit = capsys.readouterr().out
    assert og.main(["--dry-run", "--bandwidth", "80", "--out", str(out)]) == 0
    assert capsys.readouterr().out == implicit
    assert "MHz" not in implicit.replace(str(out), "") and "MSDU 160 B\n" in implicit


def test_dry_run_with_resume_counts_only_rows_of_the_same_bandwidth(tmp_path, capsys):
    rows = [_synthetic(DEFAULT, 8, s, 1.0) for s in (1, 2, 3)]                          # 80 MHz
    rows += [dict(_synthetic(ODD_A2, 8, s, 1.0), bandwidth_mhz=BW20) for s in (1, 2)]   # 20 MHz
    og.write_runs(tmp_path / og.RUNS_CSV, rows)
    og.main(["--dry-run", "--resume", "--stas", "8", "--out", str(tmp_path)])
    assert "이미 3회, 남은 213회" in capsys.readouterr().out
    og.main(["--dry-run", "--resume", "--stas", "8", "--bandwidth", "20", "--out", str(tmp_path)])
    assert "이미 2회, 남은 214회" in capsys.readouterr().out


def test_the_summary_counts_only_rows_of_the_requested_bandwidth(tmp_path):
    combos = [DEFAULT, DEFAULT.with_(psrc_threshold=4)]
    rows = _grid_rows(combos, [4], [1, 2])                                             # 80 MHz
    rows += [dict(r, bandwidth_mhz=BW20, worst_vo_p95_us=2 * r["worst_vo_p95_us"])     # 20 MHz, seed 1만
             for r in _grid_rows(combos, [4], [1])]
    og.write_runs(tmp_path / og.RUNS_CSV, rows)
    common = dict(grid="coarse", stas=[4], seeds=[1, 2], episode_us=5_000_000, vo_msdu_bytes=160)
    text80 = og.summarize_dir(tmp_path, combos, **common)
    text20 = og.summarize_dir(tmp_path, combos, bandwidth_mhz=BW20, **common)
    assert "4 / 4회" in text80 and "· 80 MHz ·" in text80
    assert "2 / 4회" in text20 and "· 20 MHz ·" in text20
    doubled = f"{2 * _value(DEFAULT, 4, 1) / 1e3:.2f}"  # 20 MHz 기본값 행 (seed 1 하나)
    assert doubled in text20 and doubled not in text80


# ======================================================================
# 7. --num-vo — 밀도 축 (결정 15)
# ======================================================================
def test_num_vo_option_reaches_run_grid_with_none_default(tmp_path, monkeypatch):
    seen = []
    def fake_run(*args, **kw):
        seen.append(kw['num_vo'])
        return '', 0, 0.0
    monkeypatch.setattr(og, 'run_grid', fake_run)
    for extra in ([], ['--num-vo', '4'], ['--num-vo', '0']):
        assert og.main(['--stas', '4,16', '--out', str(tmp_path), *extra]) == 0
    assert seen == [None, 4, 0]


@pytest.mark.parametrize('value', ['-1', '5', '1.5'])
def test_num_vo_rejects_invalid_values_for_any_sta_count(value, tmp_path):
    with pytest.raises(SystemExit):
        og.main(['--dry-run', '--stas', '4,16', '--num-vo', value, '--out', str(tmp_path / 'absent')])
    assert not (tmp_path / 'absent').exists()


def test_num_vo_worker_roundtrip_and_config_metadata(tmp_path):
    """실제 워커·CSV·config·요약을 관통한다. 짧은 에피소드는 배선 검사 전용이다."""
    import json
    text, executed, _ = _tiny_grid(tmp_path, [DEFAULT], num_vo=3)
    rows, bad = og.load_runs(tmp_path / og.RUNS_CSV)
    assert not bad and executed == 1
    assert (rows[0]['num_vo'], rows[0]['cfg_num_pedca']) == (3, 3)
    metadata = json.loads((tmp_path / og.CONFIG_JSON).read_text())
    assert metadata['num_vo'] == 3 and metadata['resolved_num_vo'] == {'4': 3}
    assert 'num_vo: 3' in text and 'STA 4 (VO 3)' in text and '| 4 (3) |' in text
    _, executed, _ = _tiny_grid(tmp_path, [DEFAULT], num_vo=3, resume=True)
    assert executed == 0


@pytest.mark.parametrize('existing_vo,requested', [(3, None), (1, 3), (3, 4)])
def test_num_vo_resume_refuses_mixing_without_touching_files(tmp_path, existing_vo, requested):
    row = dict(_synthetic(DEFAULT, 4, 1, 10.0), num_vo=existing_vo, cfg_num_pedca=existing_vo)
    path = tmp_path / og.RUNS_CSV
    og.write_runs(path, [row])
    before = path.read_bytes()
    with pytest.raises(ValueError, match='num_vo'):
        og.prepare_out(tmp_path, resume=True, overwrite=False, episode_us=5_000_000,
                       vo_msdu_bytes=160, num_vo=requested)
    assert path.read_bytes() == before


def test_num_vo_readback_catches_a_builder_that_ignores_the_option(monkeypatch):
    original = og.build_config
    def ignores_density(*args, **kw):
        kw['num_vo'] = None
        return original(*args, **kw)
    monkeypatch.setattr(og, 'build_config', ignores_density)
    with pytest.raises(RuntimeError, match='cfg_num_pedca'):
        og.run_task(og.Task(DEFAULT, 4, 1, TINY_US, 160, 'coarse', num_vo=3))


def test_num_vo_dry_run_and_resume_are_read_only(tmp_path, capsys):
    out = tmp_path / 'new'
    assert og.main(['--dry-run', '--stas', '16', '--num-vo', '12', '--out', str(out)]) == 0
    text = capsys.readouterr().out
    assert 'STA 16 (VO 12)' in text and 'num_vo=12' in text and '보정은 없다' in text
    assert not out.exists()
    og.write_runs(tmp_path / og.RUNS_CSV, [_synthetic(DEFAULT, 16, 1, 10.0)])
    with pytest.raises(SystemExit):
        og.main(['--dry-run', '--resume', '--stas', '16', '--num-vo', '12', '--out', str(tmp_path)])
    assert not (tmp_path / og.CONFIG_JSON).exists()


def test_num_vo_explicit_count_allows_non_table_sta_and_preserves_default_fingerprint():
    cfg = og.build_config(DEFAULT, 3, 1, episode_us=TINY_US, num_vo=2)
    sim = Simulator(cfg)
    assert og.read_sta_views(sim)[1] == 2
    implicit = og.run_task(og.Task(DEFAULT, 4, 1, TINY_US, 160, 'coarse'))
    explicit = og.run_task(og.Task(DEFAULT, 4, 1, TINY_US, 160, 'coarse', num_vo=1))
    assert {k: v for k, v in implicit.items() if k != 'wall_s'} == {
        k: v for k, v in explicit.items() if k != 'wall_s'}


# ----------------------------------------------------------------------
# 표준 타이밍 재실행(결정 126·127) — config.json의 타이밍 식별 정보와 resume 거부
# ----------------------------------------------------------------------
def test_config_json_records_the_simulator_timing(tmp_path):
    _tiny_grid(tmp_path, [DEFAULT])
    config = json.loads((tmp_path / og.CONFIG_JSON).read_text(encoding="utf-8"))
    assert config["simulator_timing"] == og.rerun_chain.probe_identity()


def test_resume_refuses_rows_from_another_simulator_timing(tmp_path, monkeypatch):
    _tiny_grid(tmp_path, [DEFAULT])
    # 타이밍 값 자체에 기대지 않는다 — 기존 실행과 다른 식별 정보를 지금 코드의 것으로 주입한다.
    monkeypatch.setattr(og.rerun_chain, "probe_identity", lambda: {"timing_sifs_us": -1})
    with pytest.raises(ValueError, match="시뮬레이터 타이밍"):
        _tiny_grid(tmp_path, [DEFAULT], resume=True)
    _, executed, _ = _tiny_grid(tmp_path, [DEFAULT], overwrite=True)  # 처음부터는 된다
    assert executed == 1
