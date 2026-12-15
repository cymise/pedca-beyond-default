"""결정 32의 S3 전환 입력과 측정. 기존 하네스와 계측을 그대로 사용한다."""

from collections import defaultdict
from dataclasses import replace
from functools import partial
import math

from experiments.burst_spread import CANDIDATES
from experiments.burst_spread_inputs import BurstSpreadFlow, FRAGMENT_BYTES
from experiments.burst_spread_measure import digest, instrument_events, summarize_events
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.agent.types import ParamAction
from pedca_sim.harness import FixedParamsPolicy, PolicySpec, ScheduledParamsPolicy, run_episode
from pedca_sim.harness.kpi import worst_sta_percentile
from pedca_sim.harness.result import jsonable
from pedca_sim.harness.runner import describe_action
from pedca_sim.harness.spec import (
    S3A_DEFAULT_PHASES, S3B_DEFAULT_PHASES, s3_activity_windows, s3_density_intel, s3_phase_plan,
)
from pedca_sim.metrics import percentile
from pedca_sim.rng import RngStreams

EPISODE_US = 18_000_000
WARMUP_US = WINDOW_US = 1_000_000
VO_IDS = tuple(range(1, 13))
SCENARIOS = {"S3a": S3A_DEFAULT_PHASES, "S3b": S3B_DEFAULT_PHASES}
BE_TXOP_RANGE_US = (1500, 5000)


def _phase_layout(scenario, episode_us, warmup_us, window_us):
    """원 S3의 같은 길이 세 구간과 첫 준비 구간을 만든다."""
    if scenario not in SCENARIOS:
        raise ValueError(f"지원하지 않는 S3 시나리오: {scenario}")
    if any(type(value) is not int for value in (episode_us, warmup_us, window_us)):
        raise ValueError("실행·준비·창 길이는 정수여야 한다")
    phase_us = episode_us // 3
    if (window_us <= 0 or episode_us != 3 * phase_us or phase_us % window_us
            or not 0 <= warmup_us < phase_us or warmup_us % window_us):
        raise ValueError("세 구간과 준비 구간은 창 경계와 일치해야 한다")
    return tuple((vo, be, phase_us) for vo, be, _ in SCENARIOS[scenario])


def _build_spread(seed, *, build, episode_us):
    config = build(seed)
    config.bss[0].vo_flows = (BurstSpreadFlow("spread", episode_us),)
    return config


def make_scenario(scenario, *, episode_us=EPISODE_US, warmup_us=WARMUP_US, window_us=WINDOW_US):
    """원 S3의 활성 구간·기본 설정을 유지하고 VO 플로우만 분산으로 바꾼다."""
    layout = _phase_layout(scenario, episode_us, warmup_us, window_us)
    base = s3_density_intel(
        layout, vo_msdu_bytes=sum(FRAGMENT_BYTES), window_us=window_us,
        warmup_windows=warmup_us // window_us, name=scenario,
    )
    return replace(base, build=partial(_build_spread, build=base.build, episode_us=episode_us))


def _input_data(seed, layout, episode_us):
    """STA별 활성 원점과 반열린 종료 경계로 예상 큐 투입을 재구성한다."""
    spans_by_sta = s3_activity_windows(s3_phase_plan(layout))
    flow = BurstSpreadFlow("spread", episode_us)
    streams = RngStreams(seed)
    records, partial_groups = [], []
    for sta_id in VO_IDS:
        rng = streams.traffic(sta_id)
        group_id = 0
        for origin, stop in spans_by_sta.get(sta_id, [(0, episode_us)]):
            floor = 0
            while arrivals := flow.next_arrivals(floor, rng):
                epoch_us = origin + arrivals[0][0]
                if epoch_us >= stop:
                    break
                admitted = [(origin + at, size) for at, size in arrivals if origin + at < stop]
                records.extend(
                    dict(sta_id=sta_id, group_id=group_id, fragment_id=fragment_id,
                         size_bytes=size, epoch_us=epoch_us, enqueue_us=at)
                    for fragment_id, (at, size) in enumerate(admitted)
                )
                if len(admitted) < len(FRAGMENT_BYTES):
                    partial_groups.append(dict(
                        sta_id=sta_id, group_id=group_id, epoch_us=epoch_us, active_end_us=stop,
                        enqueued_fragments=len(admitted), unenqueued_fragments=len(FRAGMENT_BYTES) - len(admitted),
                    ))
                    group_id += 1
                    break
                group_id += 1
                floor = arrivals[-1][0] + 1
    return records, partial_groups


def input_records_s3(seed, scenario, *, episode_us=EPISODE_US, warmup_us=WARMUP_US, window_us=WINDOW_US):
    """준비 구간을 포함해 STA, 그룹, 조각 순으로 실제 예상 VO 도착을 반환한다."""
    layout = _phase_layout(scenario, episode_us, warmup_us, window_us)
    return tuple(_input_data(seed, layout, episode_us)[0])


def _policy(task, phase_us):
    stage, name, schedule = task["stage"], task["policy"], task["schedule"]
    if (not isinstance(schedule, (list, tuple)) or len(schedule) != 3
            or any(label not in CANDIDATES for label in schedule)):
        raise ValueError("승인된 후보로 세 구간의 설정을 명시해야 한다")
    actions = tuple(ParamAction(pedca=parse_combo_label(label)) for label in schedule)
    if stage == "evaluation" and name == "P2":
        schedule = tuple(zip((0, phase_us, 2 * phase_us), actions))
        return PolicySpec(name, partial(ScheduledParamsPolicy, schedule)), actions
    if not (stage == "selection" and name == schedule[0] or stage == "evaluation" and name == "P1star"):
        raise ValueError("선택 또는 평가 단계의 정책과 후보가 일치해야 한다")
    if any(label != schedule[0] for label in schedule):
        raise ValueError("고정 정책은 모든 구간에 같은 후보를 써야 한다")
    return PolicySpec(name, partial(FixedParamsPolicy, actions[0])), actions


def _check_policy(ep, actions, phase_us, final_params):
    """예정된 행동과 각 결정 창의 실효 설정을 비교한다."""
    expected = {ep.window_us: actions[0]}
    if ep.policy == "P2":
        expected.update({phase_us: actions[1], 2 * phase_us: actions[2]})
    applied = [row["start_us"] for row in ep.decisions if row["applied"]]
    if applied != list(expected) or any(row["rejection"] is not None for row in ep.decisions):
        raise ValueError("정책 적용 시각 불일치 또는 적용 거부")
    effective = None
    for row in ep.decisions:
        action = expected.get(row["start_us"])
        if row["action"] != describe_action(action):
            raise ValueError("실제 적용 행동과 계획 불일치")
        if action is not None:
            effective = action.pedca
        if effective is not None:
            actual = row["info"]["bss_params"][0]["pedca"]
            if any(actual.get(key) != value for key, value in effective.items()):
                raise ValueError("창별 실효 P-EDCA 파라미터 불일치")
    if set(final_params) != set(VO_IDS) or any(params != actions[-1].pedca for params in final_params.values()):
        raise ValueError("최종 VO STA 파라미터 불일치")


def _check_phases(ep, scenario):
    """구간의 활성 모집단과 시각, 원표본 보존을 검사한다."""
    if ep.num_windows != ep.episode_us // ep.window_us:
        raise ValueError("하네스 창 수 불일치")
    expected = [(p.label, p.start_us, p.end_us, p.kpi_sta_ids) for p in scenario.phases]
    actual = [(p["label"], p["start_us"], p["end_us"], tuple(p["kpi_sta_ids"])) for p in ep.phases]
    if actual != expected:
        raise ValueError("구간 또는 활성 VO 모집단 불일치")
    for label, start, end, population in actual:
        windows = ep.window_vo_samples[start // ep.window_us:end // ep.window_us]
        by_sta = {sta: [delay for window in windows for delay in window.get(sta, ())] for sta in population}
        p95, _ = worst_sta_percentile(by_sta, 95)
        if not math.isfinite(p95) or p95 <= 0 or p95 != ep.phase_kpi[label]["worst_vo_p95_us"]:
            raise ValueError(f"{label}: 활성 VO 성공 표본 누락 또는 구간 p95 불일치")


def _check_fifo(records, successes, queues, drops, episode_us, window_us, window_samples):
    """예상 도착, 성공한 FIFO 선두, 미완료 큐와 창별 표본을 대조한다."""
    if any(set(values) != set(VO_IDS) for values in (successes, queues, drops)):
        raise ValueError("전체 VO STA의 FIFO 기록이 필요하다")
    if any(item["retry"] or item["lifetime"] for item in drops.values()):
        raise ValueError("VO 폐기가 있어 FIFO 복원 불가")
    by_sta = {sta: [] for sta in VO_IDS}
    for row in records:
        by_sta[row["sta_id"]].append(row)
    actual_windows = [{} for _ in window_samples]
    for sta_id, rows in by_sta.items():
        expected = [(r["enqueue_us"], r["size_bytes"]) for r in rows]
        success = successes[sta_id]
        observed = [(r["enqueue_us"], r["size_bytes"]) for r in (*success, *queues[sta_id])]
        if observed != expected:
            raise ValueError(f"STA {sta_id}: 성공 FIFO와 종료 큐가 예상 투입과 불일치")
        last_success = -1
        for row in success:
            enqueue, done = row["enqueue_us"], row["success_us"]
            if not enqueue <= done < episode_us or done < last_success:
                raise ValueError(f"STA {sta_id}: 성공 기록 시각 범위 또는 순서 오류")
            last_success = done
            actual_windows[done // window_us].setdefault(sta_id, []).append(done - enqueue)
    if actual_windows != window_samples:
        raise ValueError("VO 성공 시각과 창별 원 지연 표본 불일치")
    return by_sta


def _group_diagnostics(by_sta, successes, partial_groups, warmup_us):
    """전체 조각이 투입된 그룹의 완료 지연과 부분 투입을 별도로 집계한다."""
    complete, unfinished, unfinished_fragments = 0, 0, 0
    per_sta = {}
    for sta_id, records in by_sta.items():
        groups = defaultdict(list)
        for index, row in enumerate(records):
            if row["epoch_us"] >= warmup_us:
                groups[row["group_id"]].append((index, row["epoch_us"]))
        per_sta[sta_id] = delays = []
        for group in groups.values():
            if len(group) != len(FRAGMENT_BYTES):
                continue
            end_index, epoch = group[-1]
            missing = min(len(FRAGMENT_BYTES), end_index + 1 - len(successes[sta_id]))
            if missing > 0:
                unfinished += 1
                unfinished_fragments += missing
            else:
                complete += 1
                delays.append(successes[sta_id][end_index]["success_us"] - epoch)
    worst, _ = worst_sta_percentile(per_sta, 95)
    return dict(
        partial_groups=len(partial_groups),
        partial_unenqueued_fragments=sum(r["unenqueued_fragments"] for r in partial_groups),
        partial_group_records=partial_groups, cohort_full_groups=complete + unfinished,
        completed_groups=complete, unfinished_groups=unfinished, unfinished_fragments=unfinished_fragments,
        group_completion_p95_by_sta_us={sta: percentile(delays, 95) for sta, delays in per_sta.items()},
        worst_sta_group_completion_p95_us=worst,
    )


def run_one(task, *, window_us=WINDOW_US, instrument=True):
    """한 과제를 실행하고 독립 감사에 필요한 원자료와 보조 지표를 반환한다."""
    name, seed = task["scenario"], task["seed"]
    episode_us, warmup_us = task["episode_us"], task["warmup_us"]
    layout = _phase_layout(name, episode_us, warmup_us, window_us)
    scenario = make_scenario(name, episode_us=episode_us, warmup_us=warmup_us, window_us=window_us)
    policy, actions = _policy(task, episode_us // 3)
    records, partial_groups = _input_data(seed, layout, episode_us)
    successes, queues, drops, final_params, vo_flow = {}, {}, {}, {}, {}

    def inspect(env, _policy):
        bss, = env.sim.cfg.bss
        flow, = bss.vo_flows
        if flow != BurstSpreadFlow("spread", episode_us):
            raise ValueError("실제 VO 플로우가 계획과 다름")
        for edca in (bss.edca, bss.ap_edca):
            if edca is None or edca.txop_limit_random.get("BE") != BE_TXOP_RANGE_US:
                raise ValueError("STA/AP의 BE 무작위 TXOP 범위 불일치")
        vo_flow.update(arrival=flow.arrival, episode_us=flow.episode_us, fragment_bytes=FRAGMENT_BYTES,
                       offsets_us=flow.offsets_us, msdu_bytes=sum(FRAGMENT_BYTES))
        for sta in env.sim.stations:
            if sta.is_ap or not sta.vo_enabled:
                continue
            vo = sta.edcafs["VO"]
            final_params[sta.id] = {key: getattr(sta.pedca_params, key) for key in actions[-1].pedca}
            successes[sta.id] = [dict(enqueue_us=f.enqueue_time, size_bytes=f.payload_bytes, success_us=f.end_time)
                                 for f in vo.tx_success]
            queues[sta.id] = [dict(enqueue_us=f.enqueue_time, size_bytes=f.payload_bytes) for f in vo.queue]
            drops[sta.id] = dict(retry=len(vo.tx_dropped), lifetime=len(vo.tx_lifetime_dropped))

    with instrument_events(instrument) as events:
        ep = run_episode(scenario, policy, seed, inspect=inspect)
    _check_policy(ep, actions, episode_us // 3, final_params)
    by_sta = _check_fifo(records, successes, queues, drops, episode_us, window_us, ep.window_vo_samples)
    _check_phases(ep, scenario)
    return jsonable(dict(
        task=task, scenario=ep.scenario, policy=ep.policy, seed=ep.seed, episode_us=ep.episode_us,
        window_us=ep.window_us, num_windows=ep.num_windows, wall_s=ep.wall_s, fingerprint=ep.fingerprint,
        kpi=ep.kpi, phase_kpi=ep.phase_kpi, phases=ep.phases, window_vo_samples=ep.window_vo_samples,
        decisions=ep.decisions, config_summary=ep.config_summary, final_pedca_params=final_params, vo_flow=vo_flow,
        input_records=records, success_records=successes, queue_records=queues, drops=drops,
        input_sha256=digest(records), epoch_payload_sha256=digest([
            {key: value for key, value in row.items() if key != "enqueue_us"} for row in records
        ]),
        events=events, event_summary=summarize_events(events, warmup_us, episode_us),
        phase_events={p.label: summarize_events(events, p.start_us, p.end_us) for p in scenario.phases},
        group_diagnostics=_group_diagnostics(by_sta, successes, partial_groups, warmup_us),
        definitions=dict(
            phase_latency="VO 조각 성공 시각으로 창에 배정, 구간 활성 STA별 p95의 최댓값",
            group_cohort="준비 종료 이후 발생한 전체 11조각 투입 그룹, 완료 그룹만 지연 p95에 포함",
            partial_groups="활성 종료 때 11조각 중 일부가 아직 투입되지 않은 그룹, 전체 실행 범위",
            be_airtime="DATA 시도 구간을 측정 경계에 잘라 합산, 재전송 및 중첩 포함",
        ),
    ))
