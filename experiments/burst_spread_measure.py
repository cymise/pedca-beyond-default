"""버스트·분산 실험 측정. 계측 메서드는 예외 시에도 원상복구한다."""
from collections import Counter, defaultdict
from contextlib import contextmanager
import functools
import hashlib
from itertools import islice
import json

from experiments.burst_spread_inputs import make_scenario, input_records
from pedca_sim.agent.menu import parse_combo_label
from pedca_sim.agent.types import ParamAction
from pedca_sim.frames import FrameKind
from pedca_sim.harness import DefaultPolicy, FixedParamsPolicy, PolicySpec, run_episode
from pedca_sim.harness.result import jsonable
from pedca_sim.metrics import percentile
from pedca_sim.phy import bytes_for_duration
from pedca_sim.sta import STA

COMPOSITIONS = {'vo4_be12': (4, 12), 'vo12_be12': (12, 12), 'vo12_be0': (12, 0)}
DEFAULT_COMBO = 'a2_cw7-7_ds0_p1_q2'


def digest(value):
    """레코드 순서를 보존하는 정규 JSON 해시."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


@contextmanager
def instrument_events(enabled=True):
    """송신과 TXOP 종료만 기록한다. 프로세스 단위로 사용하며 스레드 안전하지 않다."""
    events = []
    pending = {}
    if not enabled:
        yield events
        return
    emit, complete, start = STA._emit, STA._complete_txop, STA._start_txop
    starts = {}
    def wrapped_start(sta, now, ac, channel, via_pedca):
        starts[sta.id] = via_pedca
        try:
            return start(sta, now, ac, channel, via_pedca)
        finally:
            starts.pop(sta.id, None)
    def wrapped_emit(sta, frame, channel):
        result = emit(sta, frame, channel)
        if frame.kind in (FrameKind.DATA, FrameKind.RTS, FrameKind.DS_CTS):
            e = dict(kind=frame.kind.value, sta_id=sta.id, is_ap=sta.is_ap, ac=frame.ac,
                     start_us=frame.start_time, end_us=frame.end_time,
                     via_pedca=starts.get(sta.id, frame.via_pedca) if frame.kind == FrameKind.RTS else frame.via_pedca, mpdu_count=frame.mpdu_count)
            if frame.kind == FrameKind.DATA:
                if frame.payload_bytes is not None:
                    q = islice(sta.edcafs[frame.ac].queue, frame.mpdu_count)
                    e['model_bytes'] = sum(sta._mpdu_bytes(frame.ac, f) for f in q)
                elif frame.ac == 'VO':
                    e['model_bytes'] = sta.bss.traffic.vo_payload_bytes + sta.bss.traffic.vo_mac_header_bytes
                else:
                    t = sta.cfg.timing
                    budget = sta._txop_limit_for(frame.ac) - t.rts_time - t.cts_time - t.ack_tx_time - 3*t.sifs_time
                    e['model_bytes'] = max(bytes_for_duration(budget, sta.cfg.phy), 1)
            events.append(e)
            if frame.kind == FrameKind.DATA:
                if sta.txop is None or sta.txop.multi or sta.id in pending:
                    raise ValueError('단일 교환 TXOP만 계측 가능')
                e['success'] = None
                pending[sta.id] = e
        return result
    def wrapped_complete(sta, now, success):
        txop = sta.txop
        e = dict(kind='txop_complete', sta_id=sta.id, is_ap=sta.is_ap, ac=txop.ac,
                 end_us=now, success=success, via_pedca=txop.via_pedca)
        result = complete(sta, now, success)
        if sta.id in pending:
            pending.pop(sta.id)['success'] = success
        events.append(e)
        return result
    STA._emit, STA._complete_txop, STA._start_txop = wrapped_emit, wrapped_complete, wrapped_start
    try:
        yield events
    finally:
        STA._emit, STA._complete_txop, STA._start_txop = emit, complete, start


def reconstruct(records, successes, episode_us, warmup_us):
    """STA별 FIFO 성공과 전체 입력을 대조하고 코호트의 지연을 계산한다."""
    by_sta, fragments, groups = defaultdict(list), [], defaultdict(list)
    for row in records:
        by_sta[row['sta_id']].append(row)
    if set(successes) - set(by_sta):
        raise ValueError('입력 없는 STA 성공')
    for sta_id, rows in by_sta.items():
        done = successes.get(sta_id, [])
        if len(done) > len(rows):
            raise ValueError('성공이 입력보다 많음')
        for i, row in enumerate(rows):
            end = None
            if i < len(done):
                sample = done[i]
                if sample['enqueue_us'] != row['enqueue_us'] or sample['size_bytes'] != row['size_bytes']:
                    raise ValueError(f'STA {sta_id}: FIFO 성공과 입력 불일치 {i}')
                end = sample['success_us']
                if not row['enqueue_us'] <= end <= episode_us:
                    raise ValueError('성공 시각 범위 오류')
            item = dict(row, success_us=end, age_us=(episode_us-row['enqueue_us'] if end is None else None))
            if warmup_us <= row['epoch_us'] < episode_us-9090:
                fragments.append(item)
                groups[(sta_id, row['group_id'])].append(item)
    fdelay, gdelay, group_rows = defaultdict(list), defaultdict(list), []
    for (sta, group), items in sorted(groups.items()):
        if len(items) != 11 or sorted(x['fragment_id'] for x in items) != list(range(11)):
            raise ValueError(f'조각이 11개가 아님: {sta}/{group}')
        ends = [x['success_us'] for x in items]
        end = max(ends) if all(x is not None for x in ends) else None
        epoch = items[0]['epoch_us']
        group_rows.append(dict(sta_id=sta, group_id=group, epoch_us=epoch, success_us=end,
                               age_us=(episode_us-epoch if end is None else None)))
        if end is not None:
            gdelay[sta].append(end-epoch)
    for f in fragments:
        if f['success_us'] is not None:
            fdelay[f['sta_id']].append(f['success_us']-f['enqueue_us'])
    def per_sta(values):
        return {str(k): percentile(v, 95) for k, v in sorted(values.items()) if v}
    fp, gp = per_sta(fdelay), per_sta(gdelay)
    cohort_ids = {str(f['sta_id']) for f in fragments}
    missing_f, missing_g = sorted(cohort_ids-set(fp)), sorted(cohort_ids-set(gp))
    return dict(missing_fragment_sta=missing_f, missing_group_sta=missing_g, fragments=fragments, groups=group_rows, fragment_p95_by_sta_us=fp,
                group_completion_p95_by_sta_us=gp, worst_sta_fragment_p95_us=None if missing_f else max(fp.values(), default=None),
                worst_sta_group_completion_p95_us=None if missing_g else max(gp.values(), default=None),
                completed_fragments=sum(x['success_us'] is not None for x in fragments),
                unfinished_fragments=sum(x['success_us'] is None for x in fragments),
                completed_groups=sum(x['success_us'] is not None for x in group_rows),
                unfinished_groups=sum(x['success_us'] is None for x in group_rows))


def summarize_events(events, warmup_us, episode_us):
    """시도별 시간 합은 중첩과 재전송을 포함하며 채널 점유율이 아니다."""
    selected = [e for e in events if warmup_us <= e.get('start_us', e.get('end_us', -1)) < episode_us]
    ampdu = Counter(str(e['mpdu_count']) for e in selected if e['kind'] == 'data' and e['ac'] == 'VO')
    traffic = {}
    for role in ('ap', 'sta'):
        rows = [e for e in events if e['kind'] == 'data' and e['ac'] == 'BE' and e['is_ap'] == (role == 'ap') and e['start_us'] < episode_us and e['end_us'] > warmup_us]
        started = [e for e in rows if warmup_us <= e['start_us'] < episode_us]
        traffic[role] = dict(data_attempts=len(started),
            data_attempt_airtime_us=sum(min(e['end_us'],episode_us)-max(e['start_us'],warmup_us) for e in rows),
            data_attempt_airtime_start_window_us=sum(e['end_us']-e['start_us'] for e in started),
            model_transmitted_bytes=sum(e['model_bytes'] for e in started),
            model_success_bytes=sum(e['model_bytes'] for e in started if e['success'] is True),
            model_failed_bytes=sum(e['model_bytes'] for e in started if e['success'] is False),
            model_inflight_bytes=sum(e['model_bytes'] for e in started if e['success'] is None))
    sources = {}
    for ac in ('VO', 'BE'):
        for role in ('ap', 'sta'):
            for pedca in (False, True):
                rs = [e for e in selected if e['ac'] == ac and e['is_ap'] == (role == 'ap') and e['via_pedca'] == pedca]
                sources[f'{ac}_{role}_pedca{int(pedca)}'] = dict(
                    rts_attempts=sum(e['kind'] == 'rts' for e in rs),
                    txop_failures=sum(e['kind'] == 'txop_complete' and not e['success'] for e in rs),
                    txop_successes=sum(e['kind'] == 'txop_complete' and e['success'] for e in rs))
    return dict(vo_data_mpdu_count_distribution=dict(sorted(ampdu.items())), be=traffic, sources=sources,
                rts_attempts=sum(e['kind'] == 'rts' for e in selected),
                ds_cts_transmissions=sum(e['kind'] == 'ds_cts' for e in selected),
                txop_failures=sum(e['kind'] == 'txop_complete' and not e['success'] for e in selected),
                txop_successes=sum(e['kind'] == 'txop_complete' and e['success'] for e in selected))


def run_one(task):
    """원래 하네스를 실행하고 감사 가능한 JSON 결과를 반환한다."""
    num_vo, num_be = COMPOSITIONS[task['composition']]
    seed, arrival, candidate = task['seed'], task['arrival'], task['candidate']
    episode_us, warmup_us = task.get('episode_us', 18_000_000), task.get('warmup_us', 1_000_000)
    legacy = task.get('legacy', False)
    scenario = make_scenario(num_vo, num_be, arrival, task['be_mode'], episode_us=episode_us, warmup_us=warmup_us, legacy=legacy)
    records = list(input_records(seed, num_vo, arrival, episode_us=episode_us, warmup_us=0, legacy=legacy))
    action = ParamAction(pedca=parse_combo_label(candidate))
    policy = PolicySpec(candidate, functools.partial(FixedParamsPolicy, action))
    success, drops, queues, actual_params = {}, {}, {}, {}
    def inspect(env, _policy):
        for sta in env.sim.stations:
            if sta.vo_enabled and not sta.is_ap and 1 <= sta.id <= num_vo:
                edcaf = sta.edcafs['VO']
                actual_params[sta.id] = {key: getattr(sta.pedca_params, key) for key in action.pedca}
                success[sta.id] = [dict(enqueue_us=f.enqueue_time, size_bytes=f.payload_bytes, success_us=f.end_time) for f in edcaf.tx_success]
                drops[sta.id] = dict(retry=len(edcaf.tx_dropped), lifetime=len(edcaf.tx_lifetime_dropped))
                queues[sta.id] = [dict(enqueue_us=f.enqueue_time, size_bytes=f.payload_bytes) for f in edcaf.queue]
        if any(v['retry'] or v['lifetime'] for v in drops.values()):
            raise ValueError('VO 폐기가 있어 FIFO 복원 불가')
    with instrument_events(task.get('instrument', True)) as events:
        ep = run_episode(scenario, policy, seed, inspect=inspect)
    if any(record['rejection'] is not None for record in ep.decisions):
        raise ValueError('정책 적용 거부')
    applied = [record for record in ep.decisions if record['applied']]
    if len(applied) != 1 or applied[0]['start_us'] != scenario.window_us:
        raise ValueError('첫 창 직후 단 한 번 정책을 적용해야 함')
    if len(actual_params) != num_vo or any(value != action.pedca for value in actual_params.values()):
        raise ValueError('최종 STA P-EDCA 파라미터 불일치')
    for sta in success:
        expected = [r for r in records if r['sta_id'] == sta]
        remaining = expected[len(success[sta]):]
        if [dict(enqueue_us=r['enqueue_us'], size_bytes=r['size_bytes']) for r in remaining] != queues[sta]:
            raise ValueError(f'STA {sta}: 미완료 입력과 실제 큐 불일치')
    measured = reconstruct(records, success, episode_us, warmup_us)
    summary = summarize_events(events, warmup_us, episode_us)
    count = len(measured['fragments'])
    vo_rts = sum(v['rts_attempts'] for key, v in summary['sources'].items() if key.startswith('VO_sta_'))
    histogram = summary['vo_data_mpdu_count_distribution']
    ppdus = sum(histogram.values())
    summary['vo_rts_per_1000_cohort_fragments'] = 1000*vo_rts/count if count and task.get('instrument', True) else None
    summary['vo_data_mpdu_mean_per_ppdu'] = (sum(int(k)*v for k,v in histogram.items())/ppdus if ppdus else None)
    return jsonable(dict(task=task, fingerprint=ep.fingerprint, kpi=ep.kpi,
        config_summary=ep.config_summary, decisions=ep.decisions, wall_s=ep.wall_s,
        final_pedca_params=actual_params,
        input_sha256=digest(records), epoch_payload_sha256=digest([{'sta_id': r['sta_id'], 'group_id': r['group_id'], 'fragment_id': r['fragment_id'], 'size_bytes': r['size_bytes'], 'epoch_us': r['epoch_us']} for r in records]), input_records=records, success_records=success, queue_records=queues, drops=drops,
        measurement=measured, event_summary=summary, events=events,
        definitions={'cohort': 'warmup_us <= epoch_us < episode_us - 9090',
                     'event_window': 'warmup_us <= event start (completion end for TXOP) < episode_us',
                     'be_airtime': 'DATA attempts clipped to measurement window, including retransmissions; overlap counted multiply, not channel busy time',
                     'model_bytes': 'model MPDU bytes including MAC header for explicit payload; legacy full-buffer model bytes; excludes delimiter and PHY overhead',
                     'group_completion': 'epoch to last of 11 successful fragments; incomplete excluded from p95',
                     'fragment_delay': 'enqueue to successful acknowledgement; unfinished excluded from p95',
                     'normalized_rts': 'VO STA RTS starts in measurement window per 1000 generated cohort fragments; not same packet cohort',
                     'aggregation_mean': 'arithmetic mean MPDUs per transmitted VO DATA PPDU in measurement window including retries'}))
