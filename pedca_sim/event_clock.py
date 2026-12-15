"""단일 ideal BSS용 다음 MAC 갱신 시각. 시각 t의 모든 단말을 처리한 직후 호출한다.

도착·활성 구간·호출 경계는 호출자가 상한으로 준다. 이후에 생길 송신을 미리
예측하지 않고, 새 송신의 원인이 될 수 있는 가장 이른 시각에 기존 엔진을 다시 부른다.
"""

from __future__ import annotations

from .channel import Channel
from .sta import STA


def _next_station_tick(sta: STA, now: int, stop: int) -> int:
    """수신·매체 전이는 채널 경계와 로컬 NAV/자기 송신 끝에서, 경쟁은 로컬 슬롯에서 본다."""
    for response in sta._scheduled_responses:
        if response.start_time > now:
            stop = min(stop, response.start_time)
    if sta.nav_until > now:
        stop = min(stop, sta.nav_until)
    if sta._tx_busy_until > now:
        stop = min(stop, sta._tx_busy_until)

    txop = sta.txop
    if txop is not None:
        if txop.next_tx_at is not None and txop.next_tx_at > now:
            stop = min(stop, txop.next_tx_at)
        if txop.awaiting is not None:
            timeout = txop.rx_wait_until
            if timeout is None:
                # 옛 타임아웃은 >, 표준은 >= 에서 실패한다.
                timeout = txop.timeout_at + int(sta.cfg.timing.legacy_response_timeout)
            stop = min(stop, max(now + 1, timeout))
        return stop
    if sta._tx_busy_until > now:
        return stop

    # 수명 만료는 매체 busy 중에도 검사하지만 자기 TX·TXOP 동안에는 보류한다.
    for ac in sta._lifetime_acs:
        edcaf = sta.edcafs[ac]
        if edcaf.queue:
            expiry = edcaf.queue[0].enqueue_time + edcaf.lifetime_us
            stop = min(stop, max(now + 1, expiry))

    medium = sta.medium
    pedca = sta.pedca
    if medium.busy:
        if pedca.contending:
            stop = min(stop, max(now + 1, pedca.contention_active_since + 1))
        return stop

    if pedca.suppressed_until > now:
        stop = min(stop, pedca.suppressed_until)
    # short contention 해제 직후처럼, 다음 틱의 접근에서 슬롯 경계 전에도
    # 초기 백오프나 DS 슬롯을 뽑아야 하는 상태를 건너뛰지 않는다.
    for edcaf in sta.edcafs.values():
        if edcaf.queue and not edcaf.suspended and edcaf.backoff is None:
            return now + 1
    if sta.pedca_enabled and not pedca.contending:
        if sta._pedca_conditions_met(now) != (pedca.ds_slot is not None):
            return now + 1
    # EDCA와 P-EDCA의 모든 AIFS는 같은 기준점에서 정수 슬롯 수만큼 떨어져 있다.
    # 가장 짧은 AIFS 이전의 격자점도 방문하므로 백오프 일괄 감산이 필요 없다.
    timing = sta.cfg.timing
    origin = medium.idle_since + timing.sifs_time
    if medium.use_eifs:
        origin += timing.eifs_minus_difs()
    boundary = now + 1 + (origin - now - 1) % timing.slot_time
    return min(stop, boundary)


def next_mac_tick(stations: list[STA], channel: Channel, now: int, stop: int) -> int:
    """채널·단말의 다음 처리 후보와 상한 중 최솟값. stop은 현재 시각보다 크다."""
    reference = stations[0]  # 단일 BSS에서 전 단말이 PHY 형식별 지연을 공유한다.
    for frame in channel:
        for boundary in (frame.start_time, frame.start_time + reference.cfg.timing.cca_time,
                         frame.start_time + reference._rx_start_delay(frame), frame.end_time):
            if boundary > now:
                stop = min(stop, boundary)
    for sta in stations:
        if stop == now + 1:
            break
        stop = _next_station_tick(sta, now, stop)
    return stop
