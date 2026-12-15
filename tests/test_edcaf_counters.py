"""EDCAF 재시도 카운터 분리 검증 (pedca_sim/edcaf.py).

IEEE P802.11REVmf D2.1 §10.23.2.12.1 ¶0–¶1은 MSDU별 **frame retry count**와
AC별 **QSRC[AC]**를 별개로 규정한다. 폐기는 frame retry count로(¶2),
CW/wrap은 QSRC로(§10.23.2.2 ¶3) 판정한다.

지금의 blocking egress에서는 두 카운터가 동기해 움직이므로 관측 동작은
분리 전과 같다. 아래 테스트는 그 동기 관계와 각 카운터의 역할을 고정한다.
"""

from __future__ import annotations

import random

import pytest

from pedca_sim.edcaf import Edcaf
from pedca_sim.frames import Frame, FrameKind

LIMIT = 7  # dot11ShortRetryLimit 기본값
CWMIN = 3
CWMAX = 63


def _edcaf(seed: int = 0, limit: int = LIMIT) -> Edcaf:
    """난수 스트림까지 주입한 독립 EDCAF 하나."""
    return Edcaf(
        ac="VO",
        aifsn=2,
        cwmin=CWMIN,
        cwmax=CWMAX,
        short_retry_limit=limit,
        rng=random.Random(seed),
    )


def _frame(frame_id: int = 0, enqueue_time: int = 0) -> Frame:
    return Frame(
        kind=FrameKind.DATA,
        tx=1,
        rx=0,
        start_time=0,
        end_time=1,
        ac="VO",
        enqueue_time=enqueue_time,
        frame_id=frame_id,
    )


# ----------------------------------------------------------------------
# 폐기: frame retry count == dot11ShortRetryLimit (§10.23.2.12.1 ¶2)
# ----------------------------------------------------------------------
def test_drop_on_seventh_failure_wraps_qsrc():
    """7회째 실패에서 head 폐기와 QSRC wrap이 동시에 일어난다.

    폐기 판정은 frame retry count(¶2), CW 복귀는 QSRC wrap(§10.23.2.2 ¶3)이라
    근거가 서로 다르지만, head가 계속 같으므로 같은 실패에서 함께 발생한다.
    """
    e = _edcaf()
    e.enqueue(_frame())

    for i in range(1, LIMIT):
        assert e.on_failure(now=100 * i) is False, f"{i}회째에 폐기되면 안 된다"
        assert len(e.queue) == 1

    assert e.on_failure(now=700) is True
    assert not e.queue
    assert e.qsrc == 0  # 한도에서 wrap (드롭이 아니라 wrap이 CW를 되돌린다)
    assert e.cw == CWMIN
    assert len(e.tx_dropped) == 1
    dropped = e.tx_dropped[0]
    assert dropped.end_time == 700
    # 폐기를 유발한 실패도 frame retry count에 반영된다 ("reaches" 판정 기준)
    assert dropped.retry_count == LIMIT


def test_retry_count_and_cw_track_each_failure():
    """1..6회 실패: 폐기 없음, CW는 2(CW+1)-1로 배증하되 CWmax에서 멈춘다."""
    e = _edcaf()
    e.enqueue(_frame())

    expected_cw = [7, 15, 31, 63, 63, 63]  # CWmin=3에서 배증, CWmax=63 상한
    for i, cw in enumerate(expected_cw, start=1):
        assert e.on_failure(now=10 * i) is False
        assert e.head().retry_count == i  # MSDU별 카운터가 실패 횟수와 일치
        assert e.qsrc == i  # AC별 카운터도 아직 한도 미만이라 같이 오른다
        assert e.cw == cw
        assert 0 <= e.backoff <= e.cw


def test_next_head_starts_from_zero_retry_count():
    """폐기 후 이어받는 프레임의 frame retry count는 0에서 시작한다."""
    e = _edcaf()
    e.enqueue(_frame(frame_id=1))
    e.enqueue(_frame(frame_id=2))

    for i in range(1, LIMIT + 1):
        e.on_failure(now=10 * i)

    assert [f.frame_id for f in e.tx_dropped] == [1]
    assert e.head().frame_id == 2
    assert e.head().retry_count == 0
    assert e.qsrc == 0  # 새 head와 QSRC가 다시 0에서 동기한다


# ----------------------------------------------------------------------
# 성공: QSRC = 0, CW = CWmin (§10.23.2.2 ¶3)
# ----------------------------------------------------------------------
def test_success_resets_both_counters():
    e = _edcaf()
    e.enqueue(_frame(frame_id=1, enqueue_time=5))
    e.on_failure(now=10)
    e.on_failure(now=20)
    assert e.qsrc == 2 and e.cw > CWMIN

    e.on_success(now=30)
    assert e.qsrc == 0
    assert e.cw == CWMIN
    assert not e.queue
    assert [f.frame_id for f in e.tx_success] == [1]
    assert e.tx_success[0].end_time == 30
    assert not e.tx_dropped


# ----------------------------------------------------------------------
# 큐 잔류 프레임은 앞 프레임의 실패에 오염되지 않는다
# ----------------------------------------------------------------------
def test_second_frame_untouched_by_first_frames_retries():
    """head만 frame retry count가 오른다 — 뒤 프레임은 MSDU가 다르다."""
    e = _edcaf()
    first, second = _frame(frame_id=1), _frame(frame_id=2)
    e.enqueue(first)
    e.enqueue(second)

    for i in range(1, LIMIT + 1):
        dropped = e.on_failure(now=10 * i)
        if i < LIMIT:
            assert second.retry_count == 0
        else:
            assert dropped is True

    assert first.retry_count == LIMIT
    assert second.retry_count == 0
    assert list(e.queue) == [second]


@pytest.mark.parametrize("limit", [1, 2, 4, 7])
def test_drop_happens_exactly_at_limit(limit):
    """어떤 한도에서도 폐기는 정확히 limit번째 실패에서 한 번만 일어난다."""
    e = _edcaf(limit=limit)
    e.enqueue(_frame())
    results = [e.on_failure(now=10 * i) for i in range(1, limit + 1)]
    assert results == [False] * (limit - 1) + [True]
    assert e.qsrc == 0 and e.cw == CWMIN
