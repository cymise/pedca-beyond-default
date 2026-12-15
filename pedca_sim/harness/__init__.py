"""평가 하네스 — (시나리오 × 정책 × seed) 행렬, paired seed, 최악 VO STA p95.

후속 연구(LLM 기반 P-EDCA 제어)의 모든 비교 실험이 지나가는 한 통로다. 설계 문서는
`docs/DESIGN-harness.md`, 결정의 근거는 `docs/DECISIONS.md`(결정 3·6)와
`docs/DESIGN-agent-policy.md` §6.

    import functools
    from pedca_sim.agent import ParamAction
    from pedca_sim.harness import (
        DefaultPolicy, FixedParamsPolicy, PolicySpec, paired, run_matrix,
        s1_intel, summarize, summary_table,
    )

    # 5 s 에피소드, 1 s 창, warm-up 1창 (첫 창은 어떤 정책이든 기본값 — 결정 12(a))
    scenarios = [s1_intel(8, warmup_windows=1), s1_intel(16, warmup_windows=1)]
    policies = [
        PolicySpec("P0", DefaultPolicy),
        PolicySpec("P1-psrc4", functools.partial(
            FixedParamsPolicy, ParamAction(pedca={"psrc_threshold": 4}))),
    ]
    if __name__ == "__main__":
        results = run_matrix(scenarios, policies, seeds=[1, 2, 3],
                             out_dir="experiments/results/demo")
        print(summary_table(summarize(results, "worst_vo_p95_us", phase="steady", scale=1e-3)))
        print(summary_table(paired(results, "worst_vo_p95_us", "P0", phase="steady",
                                   scale=1e-3)))

비정상 시나리오 S2(STA 수 8 → 16 → 8, 결정 2)는 `s2_intel()` — 16대 설정 + 트래픽 활성
구간, 구간마다 `kpi_sta_ids` = 활성 VO, warm-up 1창 기본(요약은 `phase="p1-n8"` 등 구간별).

**시뮬레이터 동작을 바꾸지 않는다.** 하네스는 `PedcaEnv`를 그대로 쓰고 표본·카운터를
읽기만 한다 — P0 에피소드는 `Simulator.run()`과 비트 동일하다. 전제: env가 설정을 다시
쓰지 않을 것(축약형 `SimConfig`는 agile OFF만, 명시형은 만든 뒤 AIFSN을 고치지 않은 것) —
`ScenarioSpec.check_config`가 어기는 설정을 ValueError로 거부한다.
"""

from .kpi import (
    KPI_KEYS,
    TIMING_KPI_KEYS,
    compute_kpi,
    pooled_percentile,
    result_fingerprint,
    worst_sta_percentile,
)
from .policies import (
    DefaultPolicy,
    FixedParamsPolicy,
    ScheduledParamsPolicy,
    merge_param_actions,
)
from .report import (
    T_CRIT_95,
    mean_ci95,
    paired,
    summarize,
    summary_table,
    t_critical_95,
    to_csv,
)
from .result import EpisodeResult, observation_from_log
from .runner import describe_action, run_episode, run_matrix
from .spec import (
    S2_DEFAULT_PHASES,
    EnvOptions,
    PhaseSpec,
    PolicySpec,
    S2Phase,
    ScenarioSpec,
    s1_intel,
    s2_activity_windows,
    s2_intel,
    s2_phase_plan,
)

__all__ = [
    "KPI_KEYS",
    "EnvOptions",
    "TIMING_KPI_KEYS",
    "T_CRIT_95",
    "DefaultPolicy",
    "EpisodeResult",
    "FixedParamsPolicy",
    "PhaseSpec",
    "PolicySpec",
    "S2_DEFAULT_PHASES",
    "S2Phase",
    "ScenarioSpec",
    "ScheduledParamsPolicy",
    "compute_kpi",
    "describe_action",
    "mean_ci95",
    "merge_param_actions",
    "observation_from_log",
    "paired",
    "pooled_percentile",
    "result_fingerprint",
    "run_episode",
    "run_matrix",
    "s1_intel",
    "s2_activity_windows",
    "s2_intel",
    "s2_phase_plan",
    "summarize",
    "summary_table",
    "t_critical_95",
    "to_csv",
    "worst_sta_percentile",
]
