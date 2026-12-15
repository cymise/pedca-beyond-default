"""FIFO 복원·계측 격리 회귀 검사."""
import pytest
from experiments.burst_spread_measure import reconstruct, instrument_events, run_one
from pedca_sim.sta import STA


def rows():
    return [dict(sta_id=1, group_id=0, fragment_id=i, size_bytes=100,
                 epoch_us=10000, enqueue_us=10000+i) for i in range(11)]


def test_fifo_group_and_unfinished():
    rs = rows()
    successes = {1: [dict(enqueue_us=r['enqueue_us'], size_bytes=100, success_us=20000+i)
                     for i, r in enumerate(rs)]}
    m = reconstruct(rs, successes, 100000, 0)
    assert m['completed_groups'] == 1
    assert m['worst_sta_group_completion_p95_us'] == 10010
    assert m['worst_sta_fragment_p95_us'] == 10000
    m = reconstruct(rs, {1: successes[1][:-1]}, 100000, 0)
    assert m['unfinished_groups'] == 1 and m['unfinished_fragments'] == 1
    assert m['groups'][0]['age_us'] == 90000
    successes[1][0]['enqueue_us'] += 1
    with pytest.raises(ValueError, match='FIFO'):
        reconstruct(rs, successes, 100000, 0)


def test_instrument_restores_on_exception():
    emit, complete = STA._emit, STA._complete_txop
    with pytest.raises(RuntimeError):
        with instrument_events():
            raise RuntimeError('test')
    assert STA._emit is emit and STA._complete_txop is complete


def test_short_instrumentation_fingerprint_unchanged():
    task = dict(composition='vo4_be12', arrival='burst', be_mode='fixed',
                candidate='a2_cw7-7_ds0_p1_q2', seed=1, legacy=False,
                episode_us=200_000, warmup_us=100_000)
    off = run_one(dict(task, instrument=False))
    on = run_one(dict(task, instrument=True))
    assert off['fingerprint'] == on['fingerprint']
    assert off['measurement'] == on['measurement']
    assert on['events'] and not off['events']
    assert sum(record['applied'] for record in on['decisions']) == 1
    assert all(record['rejection'] is None for record in on['decisions'])
    assert on['decisions'][1]['start_us'] == 100_000
    assert all(params['psrc_threshold'] == 1 for params in on['final_pedca_params'].values())
    assert on['config_summary'] and on['wall_s'] > 0
    assert on['event_summary']['vo_data_mpdu_mean_per_ppdu'] is not None


def test_event_time_clipping_and_byte_outcomes():
    from experiments.burst_spread_measure import summarize_events
    def event(start, end, success, size):
        return dict(kind='data', sta_id=2, is_ap=False, ac='BE', start_us=start,
                    end_us=end, via_pedca=False, mpdu_count=1, success=success, model_bytes=size)
    result = summarize_events([event(5, 15, True, 100), event(18, 23, False, 200),
                               event(19, 24, None, 300)], 10, 20)['be']['sta']
    assert result['data_attempt_airtime_us'] == 8
    assert result['data_attempt_airtime_start_window_us'] == 10
    assert result['model_success_bytes'] == 0
    assert result['model_failed_bytes'] == 200
    assert result['model_inflight_bytes'] == 300


def test_no_partial_worst_sta_when_one_has_no_success():
    first = rows()
    other = [dict(r, sta_id=2) for r in first]
    done = {1: [dict(enqueue_us=r['enqueue_us'], size_bytes=100, success_us=20000) for r in first]}
    measured = reconstruct(first+other, done, 100000, 0)
    assert measured['worst_sta_fragment_p95_us'] is None
    assert measured['worst_sta_group_completion_p95_us'] is None
    assert measured['missing_fragment_sta'] == ['2']
