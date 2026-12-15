"""하네스 후속 수정 (작업 1b) — 적대적 검증 결함과 문서 오류의 회귀 테스트.

결함 번호는 docs/PROMPT-next-tasks.md "작업 1b" 표, 결함 재현은 tests/test_harness_adversarial.py.

  D1  env가 설정을 다시 쓰는 시나리오는 거부 — 축약형 AGILE HIGH/LOW(스펙), 그리고 만든 뒤
      AGILE 표 값(AIFSN)을 고친 명시형(같은 원인, 검사를 넓힘). 받는 형태는 P0 = Simulator.run().
  D2  overwrite=True는 decisions/의 옛 *.jsonl을 지운다 (스모크 스크립트 재실행 포함)
  D3  대소문자만 다른 이름은 같은 이름; 결정 로그 이름은 유일하지만 split("__") 복원은 보장 안 됨
  D6  make()가 같은 정책 객체를 돌려주면 workers 수와 무관하게 시작 전에 거부 + 실행 중 등록부
  D7  프로세스 풀에서 한 에피소드가 실패해도 이미 돌던 에피소드는 끝까지 기록된다
  D8  summarize는 같은 에피소드(시나리오, 정책, seed)의 중복을 거부
  D9  warm-up 시나리오에 phase=None으로 요약하면 경고; GUIDE §5e 예시는 phase="steady"
  문서 §3 `vo_drops_*`만 구간 모집단을 따른다 · §10 결정 로그의 관측 → `Observation` 재구성
"""

from __future__ import annotations

import csv
import functools
import gc
import importlib.util
import json
import warnings
from pathlib import Path

import pytest

from pedca_sim import SimConfig, Simulator, TrafficConfig, paper_compat_pedca
from pedca_sim.agent import Action, ParamAction, PedcaEnv, StaticPolicy
from pedca_sim.config import AgileMode, BssConfig, EdcaConfig
from pedca_sim.harness import (
    KPI_KEYS,
    DefaultPolicy,
    EpisodeResult,
    FixedParamsPolicy,
    PhaseSpec,
    PolicySpec,
    ScenarioSpec,
    observation_from_log,
    paired,
    result_fingerprint,
    run_episode,
    run_matrix,
    s1_intel,
    summarize,
)
from pedca_sim.harness.result import decision_log_name
from pedca_sim.harness.runner import _check_fresh_policies, _register_policy
from pedca_sim.scenarios import intel_1144_config

ROOT = Path(__file__).resolve().parent.parent
SMOKE_PATH = ROOT / "experiments" / "harness_smoke.py"
GUIDE_PATH = ROOT / "docs" / "GUIDE.md"

P0 = PolicySpec("P0", DefaultPolicy)
#: 100 ms 창 × 2 — 에피소드를 여러 번 도는 테스트용 (test_harness_runner의 TINY와 같은 설정).
TINY = s1_intel(4, episode_us=200_000, window_us=100_000, name="tiny")
#: 100 ms 창 × 5 — 첫 결정에서 터지는 정책보다 확실히 오래 돈다 (D7).
LONGER = s1_intel(4, episode_us=500_000, window_us=100_000, name="longer")


# ======================================================================
# D1 — env가 설정을 다시 쓰는 시나리오
# ======================================================================
def _shorthand(seed: int, agile_mode: AgileMode = AgileMode.OFF) -> SimConfig:
    """축약형(bss=None) — BSS가 SimConfig의 edca/pedca를 공유한다."""
    return SimConfig(sim_time=200_000, num_sta=6, num_vo=3, num_pedca=2, seed=seed,
                     strict_standard=False, agile_mode=agile_mode)


def _agile_for_seed_two(seed: int) -> SimConfig:
    """seed 2에서만 AGILE HIGH — 시작 전 검사(첫 seed)를 지나 에피소드에서 걸린다."""
    return _shorthand(seed, AgileMode.HIGH if seed == 2 else AgileMode.OFF)


def _explicit_agile_high(seed: int) -> SimConfig:
    """명시형 AGILE HIGH — env는 BssConfig.agile_mode를 건드리지 않는다."""
    return SimConfig(sim_time=200_000, seed=seed, strict_standard=False,
                     bss=[BssConfig(num_sta=6, num_vo=3, num_pedca=2,
                                    agile_mode=AgileMode.HIGH)])


def _intel_edited(seed: int, *, part: str, table: str, ac: str, value: int) -> SimConfig:
    """1144r1 설정을 만든 **뒤에** EDCA 표 한 칸을 고친다 (오라클 그리드식으로 값을 박는 형태)."""
    cfg = intel_1144_config(4, 160, pedca=True, seed=seed, sim_time_us=200_000)
    getattr(getattr(cfg.bss[0], part), table)[ac] = value
    return cfg


def _intel_pedca_aifsn_edited(seed: int) -> SimConfig:
    cfg = intel_1144_config(4, 160, pedca=True, seed=seed, sim_time_us=200_000)
    cfg.bss[0].pedca.aifsn = 1
    return cfg


def _scenario(build, name: str = "d1") -> ScenarioSpec:
    return ScenarioSpec(name, build, 100_000, (PhaseSpec("all", 0, 200_000),))


@pytest.mark.parametrize("mode", [AgileMode.HIGH, AgileMode.LOW])
def test_d1_shorthand_agile_configs_are_refused(mode):
    sc = _scenario(functools.partial(_shorthand, agile_mode=mode))
    with pytest.raises(ValueError, match="하네스는 명시형 bss 설정 또는 agile OFF만"):
        run_episode(sc, P0, 1)


def test_d1_run_matrix_refuses_before_writing_anything(tmp_path):
    sc = _scenario(functools.partial(_shorthand, agile_mode=AgileMode.HIGH))
    with pytest.raises(ValueError, match="agile OFF만"):
        run_matrix([TINY, sc], [P0], [1, 2], workers=2, out_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()  # 풀도 파일도 만들기 전에 멈췄다


def test_d1_every_episode_is_checked_not_only_the_first_seed(tmp_path):
    """시작 전 검사는 첫 seed로만 한다 — 그 뒤 seed의 설정은 run_episode가 본다."""
    sc = _scenario(_agile_for_seed_two, "per-seed")
    with pytest.raises(ValueError, match="agile OFF만"):
        run_matrix([sc], [P0], [1, 2], workers=1, out_dir=tmp_path)
    with (tmp_path / "episodes.csv").open() as f:
        assert [r["seed"] for r in csv.DictReader(f)] == ["1"]  # seed 1은 돌고 기록됐다


@pytest.mark.parametrize(
    "build,where",
    [
        (functools.partial(_intel_edited, part="edca", table="aifsn", ac="BE", value=7),
         "edca.aifsn"),
        (functools.partial(_intel_edited, part="ap_edca", table="aifsn", ac="VO", value=3),
         "ap_edca.aifsn"),
        (_intel_pedca_aifsn_edited, "pedca.aifsn"),
    ],
    ids=["bss-be", "ap-vo", "pedca"],
)
def test_d1_an_agile_table_value_edited_after_construction_is_refused(build, where):
    """스펙(축약형 AGILE)보다 넓힌 부분 — 원인이 같다: env.reset()이 BSS 사본을 뜨며
    `__post_init__` → `apply_agile_mode()`로 AIFSN을 그 BSS의 AGILE 표 값으로 되돌린다."""
    with pytest.raises(ValueError, match=rf"BSS 0 {where}"):
        run_episode(_scenario(build), P0, 1)


def test_d1_the_env_really_rewrites_an_edited_aifsn():
    """위 거부의 근거 — 그대로 두면 하네스는 조용히 다른 설정(BE AIFSN 3)을 돌린다."""
    build = functools.partial(_intel_edited, part="edca", table="aifsn", ac="BE", value=7)
    env = PedcaEnv(build(1), window_us=100_000)
    env.reset(1)
    assert env.sim.bss[0].edca.aifsn["BE"] == 3
    assert Simulator(build(1)).bss[0].edca.aifsn["BE"] == 7


def test_d1_the_check_leaves_the_config_untouched():
    cfg = _intel_edited(1, part="ap_edca", table="aifsn", ac="VO", value=3)
    bss = cfg.bss[0]
    before = (dict(bss.edca.aifsn), dict(bss.ap_edca.aifsn), bss.pedca.aifsn)
    with pytest.raises(ValueError):
        _scenario(lambda seed: cfg).check_config(cfg)
    assert (dict(bss.edca.aifsn), dict(bss.ap_edca.aifsn), bss.pedca.aifsn) == before


@pytest.mark.parametrize(
    "build",
    [
        _shorthand,
        functools.partial(_intel_edited, part="edca", table="cwmin", ac="BE", value=31),
    ],
    ids=["shorthand-off", "explicit-cwmin-edit"],
)
def test_d1_accepted_forms_keep_p0_equal_to_a_plain_run(build):
    """거부하지 않는 형태 — 축약형 OFF, AGILE 표와 무관한 필드(CWmin)를 만든 뒤 고친 명시형
    (env가 그 값을 그대로 둔다) — 는 P0 = Simulator.run()이다. 검사가 넓지 않다는 대조."""
    ep = run_episode(_scenario(build, "ok"), P0, 2)
    assert ep.fingerprint == result_fingerprint(Simulator(build(2)).run())


def test_d1_a_static_agile_baseline_runs_through_the_explicit_form():
    """거부 메시지가 권하는 길 — 명시형 BssConfig(agile_mode=HIGH)는 HIGH 그대로 돈다."""
    seen = {}
    ep = run_episode(
        _scenario(_explicit_agile_high, "explicit-high"), P0, 2,
        inspect=lambda env, policy: seen.update(vo=env.sim.bss[0].edca.aifsn["VO"]),
    )
    assert seen["vo"] == 4  # HIGH (OFF면 2)
    assert ep.fingerprint == result_fingerprint(Simulator(_explicit_agile_high(2)).run())


# ======================================================================
# D2 — overwrite가 옛 결정 로그를 지운다
# ======================================================================
def test_d2_overwrite_deletes_only_the_old_decision_logs(tmp_path):
    run_matrix([TINY], [P0], [1, 2], workers=1, out_dir=tmp_path)
    note = tmp_path / "decisions" / "README.txt"
    note.write_text("사용자 메모")
    run_matrix([TINY], [P0], [3], workers=1, out_dir=tmp_path, overwrite=True)
    assert sorted(p.name for p in (tmp_path / "decisions").iterdir()) == [
        "README.txt", "tiny__P0__3.jsonl"]  # *.jsonl만 지운다
    with (tmp_path / "episodes.csv").open() as f:
        assert [r["seed"] for r in csv.DictReader(f)] == ["3"]
    records = [json.loads(line) for line in
               (tmp_path / "episodes.jsonl").read_text().splitlines()]
    assert [(tmp_path / r["decision_log"]).is_file() for r in records] == [True]


def test_d2_old_logs_alone_still_block_and_survive_without_overwrite(tmp_path):
    old = tmp_path / "decisions" / "x__P0__1.jsonl"
    old.parent.mkdir(parents=True)
    old.write_text("{}\n")
    with pytest.raises(FileExistsError, match="decisions"):
        run_matrix([TINY], [P0], [1], workers=1, out_dir=tmp_path)
    assert old.read_text() == "{}\n"  # 거부는 아무것도 지우지 않는다


def _smoke_module():
    spec = importlib.util.spec_from_file_location("harness_smoke_1b", SMOKE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_d2_rerunning_the_smoke_script_leaves_only_the_new_logs(tmp_path, capsys):
    """스모크 스크립트는 overwrite=True로 같은 디렉터리에 다시 쓴다 — seed를 바꿔 다시 돌리면
    지난 실행의 결정 로그가 남지 않아야 한다."""
    smoke = _smoke_module()
    common = ["--workers", "1", "--episode-s", "0.2", "--window-ms", "100", "--stas", "4",
              "--out", str(tmp_path)]
    smoke.main(common + ["--seeds", "1,2"])
    assert len(list((tmp_path / "decisions").iterdir())) == 4
    smoke.main(common + ["--seeds", "3"])
    capsys.readouterr()
    # 작업 2부터 스모크는 warm-up 1창 시나리오를 돌린다(결정 12(a)) — 이름 꼬리 `-wu1`.
    name = s1_intel(4, episode_us=200_000, window_us=100_000,
                    warmup_windows=smoke.WARMUP_WINDOWS).name
    assert sorted(p.name for p in (tmp_path / "decisions").iterdir()) == [
        f"{name}__P0__3.jsonl", f"{name}__P1-psrc4__3.jsonl"]


# ======================================================================
# D3 — 대소문자만 다른 이름
# ======================================================================
def test_d3_case_only_differences_are_refused_on_both_axes(tmp_path):
    a = s1_intel(4, episode_us=100_000, window_us=50_000, name="Sc-a")
    b = s1_intel(4, episode_us=100_000, window_us=50_000, name="sc-A")
    with pytest.raises(ValueError, match="대소문자"):
        run_matrix([a, b], [P0], [1], workers=1, out_dir=tmp_path / "s")
    with pytest.raises(ValueError, match="대소문자"):
        run_matrix([a], [P0, PolicySpec("p0", DefaultPolicy)], [1], workers=1,
                   out_dir=tmp_path / "p")
    assert not (tmp_path / "s").exists() and not (tmp_path / "p").exists()


def _log_name(scenario: str, policy: str, seed: int) -> str:
    return decision_log_name(EpisodeResult(scenario=scenario, policy=policy, seed=seed,
                                           window_us=1, episode_us=1, kpi={}))


def test_d3_log_names_are_unique_but_a_trailing_underscore_breaks_split():
    """`decision_log_name` 독스트링의 정정 — 유일성은 성립하고, split("__") 복원은 아니다."""
    assert _log_name("a_", "P0", 1) == "a___P0__1.jsonl"
    assert _log_name("a_", "P0", 1).removesuffix(".jsonl").split("__") == ["a", "_P0", "1"]
    keys = [("a_", "P0", 1), ("a", "P0", 1), ("a", "P0_", 1), ("a", "P0", -1),
            ("a.b", "c-d", 10), ("a", "P0", 11)]
    assert len({_log_name(*key).casefold() for key in keys}) == len(keys)


# ======================================================================
# D6 — make()가 같은 정책 객체를 돌려준다
# ======================================================================
_SHARED_P1 = FixedParamsPolicy(ParamAction(pedca={"cwds": 2}))


def _same_instance():
    return _SHARED_P1


@pytest.mark.parametrize("workers", [1, 2])
def test_d6_a_shared_instance_is_refused_before_any_episode(tmp_path, workers):
    with pytest.raises(ValueError, match="같은 객체"):
        run_matrix([TINY], [P0, PolicySpec("shared", _same_instance)], [1, 2],
                   workers=workers, out_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()
    assert _SHARED_P1._issued is False  # 어떤 에피소드도 그 객체를 쓰지 않았다


_ALTERNATING = [DefaultPolicy(), DefaultPolicy()]
_ALT_CALLS = [0]


def _alternating_make():
    """두 인스턴스를 번갈아 준다 — 연달아 두 번 부르면 다른 객체라 시작 전 검사를 지나간다."""
    policy = _ALTERNATING[_ALT_CALLS[0] % 2]
    _ALT_CALLS[0] += 1
    return policy


def test_d6_the_registry_catches_reuse_that_the_preflight_misses():
    _ALT_CALLS[0] = 0
    with pytest.raises(ValueError, match="이미 쓴 정책 객체"):
        run_matrix([TINY], [PolicySpec("alt", _alternating_make)], [1, 2, 3], workers=1)
    assert _ALT_CALLS[0] == 5  # 시작 전 검사 2번 + 에피소드 3번째의 make()에서 멈췄다


class _Plain:
    def select(self, obs):
        return None


class _Slotted:
    __slots__ = ()

    def select(self, obs):
        return None


def test_d6_a_dead_policy_whose_id_is_reused_is_not_a_shared_one():
    """CPython은 죽은 객체의 id를 새 객체에 물려준다 — 그것을 공유로 보면 정상 행렬이 멈춘다."""
    seen: dict = {}
    first = _Plain()
    _register_policy(seen, first, "x")
    stale = seen[id(first)]
    del first
    gc.collect()
    assert stale() is None
    newcomer = _Plain()
    seen[id(newcomer)] = stale  # 같은 id를 물려받은 상황을 강제로 만든다
    _register_policy(seen, newcomer, "x")  # 공유가 아니다
    with pytest.raises(ValueError, match="이미 쓴 정책 객체"):
        _register_policy(seen, newcomer, "x")


def test_d6_objects_without_weakref_support_are_held_strongly():
    seen: dict = {}
    a, b = _Slotted(), _Slotted()
    _register_policy(seen, a, "s")
    _register_policy(seen, b, "s")
    assert seen[id(a)] is a
    with pytest.raises(ValueError, match="이미 쓴 정책 객체"):
        _register_policy(seen, a, "s")


class _Heavy:
    """살아 있는 인스턴스 수를 센다 — 모델 가중치를 든 정책의 대역."""

    alive = 0
    max_alive = 0

    def __init__(self):
        _Heavy.alive += 1
        _Heavy.max_alive = max(_Heavy.max_alive, _Heavy.alive)

    def __del__(self):
        _Heavy.alive -= 1

    def select(self, obs):
        return None


def test_d6_the_preflight_never_holds_two_instances_at_once():
    """시작 전 검사는 첫 인스턴스를 약한 참조로만 본다 — 무거운 정책을 두 벌 동시에 들지 않는다."""
    _Heavy.alive = _Heavy.max_alive = 0
    _check_fresh_policies([PolicySpec("heavy", _Heavy)])
    assert _Heavy.max_alive == 1 and _Heavy.alive == 0


def test_d6_fresh_instances_pass_in_process():
    """정상 형태(클래스·partial)는 몇 에피소드를 돌아도 걸리지 않는다 (id 재사용 포함)."""
    spec = PolicySpec("P1", functools.partial(FixedParamsPolicy, ParamAction(pedca={"cwds": 2})))
    results = run_matrix([TINY], [P0, spec], [1, 2, 3], workers=1)
    assert [ep.kpi["actions_applied"] for ep in results[3:]] == [1, 1, 1]


# ======================================================================
# D7 — 프로세스 풀의 첫 오류 뒤에도 끝난 에피소드는 남는다
# ======================================================================
class _FailsAtFirstDecision:
    """첫 결정에서 터지는 정책 — 정책 버그의 대역 (워커가 pickle로 받도록 모듈 최상위)."""

    def select(self, obs):
        raise RuntimeError("의도한 정책 실패")


def test_d7_a_running_episode_is_recorded_when_another_fails_in_the_pool(tmp_path):
    """실패하는 작업이 먼저 제출·시작되고 창 0 뒤에 터진다 — 그동안 돌던 P0(창 5개)은 예전에는
    결과가 버려졌다. 이제는 끝까지 기다려 파일·on_result에 기록한 뒤 첫 오류를 올린다."""
    seen = []
    with pytest.raises(RuntimeError, match="의도한 정책 실패"):
        run_matrix(
            [LONGER], [PolicySpec("boom", _FailsAtFirstDecision), P0], [1], workers=2,
            out_dir=tmp_path, on_result=lambda done, total, ep: seen.append(ep.key),
        )
    assert seen == [("longer", "P0", 1)]
    with (tmp_path / "episodes.csv").open() as f:
        assert [(r["policy"], r["seed"]) for r in csv.DictReader(f)] == [("P0", "1")]
    assert sorted(p.name for p in (tmp_path / "decisions").iterdir()) == ["longer__P0__1.jsonl"]


def test_d7_in_process_rows_before_the_failure_are_kept(tmp_path):
    """대조: 같은 프로세스(workers=1)에서는 실패 전에 끝난 행이 원래부터 남는다."""
    with pytest.raises(RuntimeError, match="의도한 정책 실패"):
        run_matrix([TINY], [P0, PolicySpec("boom", _FailsAtFirstDecision)], [1], workers=1,
                   out_dir=tmp_path)
    with (tmp_path / "episodes.csv").open() as f:
        assert [r["policy"] for r in csv.DictReader(f)] == ["P0"]


# ======================================================================
# D8·D9 — summarize 중복, warm-up 경고
# ======================================================================
def _fake(policy: str, seed: int, value: float, scenario: str = "S", start_us: int = 0):
    kpi = {key: 0 for key in KPI_KEYS}
    kpi["worst_vo_p95_us"] = value
    return EpisodeResult(
        scenario=scenario, policy=policy, seed=seed, window_us=1_000_000,
        episode_us=5_000_000, num_windows=5, kpi=kpi, phase_kpi={"steady": dict(kpi)},
        phases=[{"label": "steady", "start_us": start_us, "end_us": 5_000_000,
                 "kpi_sta_ids": None, "num_windows": 5 - start_us // 1_000_000}],
    )


def test_d8_summarize_refuses_a_repeated_episode_key():
    run1 = [_fake("P0", s, float(s)) for s in (1, 2, 3)]
    run2 = [_fake("P0", 3, 99.0)]  # 다른 실행의 같은 에피소드
    with pytest.raises(ValueError, match="두 번"):
        summarize(run1 + run2, "worst_vo_p95_us")
    with pytest.raises(ValueError, match="두 번"):
        summarize(iter(run1 + run2), "worst_vo_p95_us", by=("policy",))  # 묶음과 무관, 반복자도
    (row,) = summarize(run1, "worst_vo_p95_us")
    assert row["n"] == 3


def test_d8_pooling_different_scenarios_is_not_a_duplicate():
    results = [_fake("P0", s, float(s), scenario=sc) for sc in ("A", "B") for s in (1, 2, 3)]
    (row,) = summarize(results, "worst_vo_p95_us", by=("policy",))
    assert row["n"] == 6


def test_d9_whole_episode_summaries_of_warmup_scenarios_warn():
    results = [_fake(p, s, 10.0 + s, start_us=1_000_000) for p in ("P0", "P1") for s in (1, 2, 3)]
    with pytest.warns(UserWarning, match="warm-up") as record:
        summarize(results, "worst_vo_p95_us")
    assert "'steady'" in str(record[0].message) and "1000000 us" in str(record[0].message)
    assert record[0].filename == __file__  # 경고가 summarize를 부른 줄을 가리킨다
    with pytest.warns(UserWarning, match="warm-up") as record:
        paired(results, "worst_vo_p95_us", "P0")
    assert record[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # 구간을 주면 경고가 없다
        summarize(results, "worst_vo_p95_us", phase="steady")
        paired(results, "worst_vo_p95_us", "P0", phase="steady")


def test_d9_no_warning_without_warmup():
    results = [_fake(p, s, 10.0 + s) for p in ("P0", "P1") for s in (1, 2, 3)]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        summarize(results, "worst_vo_p95_us")
        paired(results, "worst_vo_p95_us", "P0")


@pytest.mark.skipif(not GUIDE_PATH.exists(), reason="docs/GUIDE.md가 없다(문서 대조만 건너뛴다)")
def test_d9_the_guide_example_compares_policies_on_the_steady_phase():
    section = GUIDE_PATH.read_text(encoding="utf-8").split("## 5e.", 1)[1].split("\n## ", 1)[0]
    code = section.split("```python", 1)[1].split("```", 1)[0]
    assert "warmup_windows=1" in code
    calls = [line for line in code.splitlines() if "summarize(" in line or "paired(" in line]
    assert len(calls) >= 2 and all('phase="steady"' in line for line in calls)


# ======================================================================
# 문서 §3 — 구간 모집단을 따르는 카운터는 vo_drops_*뿐
# ======================================================================
def _lossy(seed: int) -> SimConfig:
    """짧은 VO lifetime + 고부하 — VO STA 여럿이 lifetime 폐기를 낸다 (축약형, agile OFF)."""
    return SimConfig(
        sim_time=200_000, num_sta=10, num_vo=6, num_pedca=3, seed=seed,
        strict_standard=False, pedca=paper_compat_pedca(),
        edca=EdcaConfig(msdu_lifetime_us={"VO": 3_072}),
        traffic=TrafficConfig(vo_arrival_min=200, vo_arrival_max=300),
    )


def test_doc3_only_vo_drops_follow_the_phase_population():
    probe = Simulator(_lossy(1))
    vo_ids = sorted(s.id for s in probe.stations if s.vo_enabled and not s.is_ap)
    one = vo_ids[0]
    sc = ScenarioSpec("lossy", _lossy, 40_000, (
        PhaseSpec("all", 0, 200_000), PhaseSpec("one", 0, 200_000, kpi_sta_ids=(one,))))
    ep = run_episode(sc, P0, 1, keep_run_result=True)
    stats = {s.sta_id: s for s in ep.run_result.sta_stats}
    everyone, single = ep.phase_kpi["all"], ep.phase_kpi["one"]
    assert 0 < single["vo_drops_lifetime"] == stats[one].lifetime_dropped["VO"]
    assert single["vo_drops_lifetime"] < everyone["vo_drops_lifetime"]
    assert single["vo_samples"] == len(stats[one].latencies["VO"])
    for key in ("drops_retry", "drops_lifetime", "ds_transmitted", "pedca_txops",
                "be_success_ap", "be_success_sta", "collision_rate"):
        assert single[key] == everyone[key], key  # BSS 전체


# ======================================================================
# 문서 §10 — 결정 로그의 관측으로 `Observation`을 다시 만든다
# ======================================================================
def test_doc10_observations_are_rebuilt_from_the_result_files(tmp_path):
    sc = s1_intel(4, episode_us=60_000, window_us=5_000, name="tinyw")  # 빈 창(NaN 관측)이 섞인다
    spec = PolicySpec("static", functools.partial(StaticPolicy, Action.EDCA))
    run_matrix([sc], [spec], [1], workers=1, out_dir=tmp_path)
    (meta,) = [json.loads(line) for line in
               (tmp_path / "episodes.jsonl").read_text().splitlines()]
    records = [json.loads(line) for line in
               (tmp_path / meta["decision_log"]).read_text().splitlines()]
    nulls = 0
    for record in records[1:]:
        nulls += sum(value is None for value in record["obs"].values())
        assert observation_from_log(record["obs"]).window_index == record["obs"]["window_index"]
    assert nulls > 0  # null → NaN 경로가 실제로 돌았다
    assert observation_from_log(meta["final_obs"]).window_index == len(records) - 1
    with pytest.raises(TypeError, match="창 0"):
        observation_from_log(records[0]["obs"])
