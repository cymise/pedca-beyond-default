"""난수 스트림 분리.

## 왜 필요한가

단일 `random.Random` 하나로 토폴로지 · 트래픽 · 백오프 · 처리 순서를 모두 뽑으면,
**어느 한 구성요소의 난수 소비량이 바뀌는 순간 나머지 전부의 실현(realization)이
밀린다.** 시뮬레이션 실험은 대부분 "한 가지만 바꾸고 나머지는 고정"이므로 이건
치명적이다. 실제로 legacy와 V2 초기 구현 모두에서 다음이 관측됐다.

    P-EDCA on/off 비교 (seed 1, 10 STA):
      AC_VO 도착 시각이 6번째 도착(t=28 ms)부터 갈라짐
      seed 3에서는 전체 도착 **개수**까지 달라짐 (76 vs 77)

즉 "같은 seed"로 비교한 두 조건이 **서로 다른 트래픽을 받고 있었다.** 관측된
차이에 P-EDCA의 효과와 난수 발산이 섞이므로, 특히 표본이 적은 꼬리 지표(p99)에서
잡음이 신호를 덮는다.

## 어떻게 푸는가

용도별로 독립 스트림을 만들고, 각 스트림 seed를 master seed로부터 SHA-256으로
유도한다. 그러면 다음이 성립한다.

  - **트래픽 도착은 (master seed, STA id)만의 함수다.** MAC 동작·P-EDCA 활성 여부·
    STA 수·AGILE 모드와 무관하게 동일하다. → common random numbers (CRN).
  - STA를 추가해도 기존 STA의 백오프 난수열이 밀리지 않는다.
  - 배치(topology) 난수를 뽑아도 MAC/트래픽이 영향받지 않는다.
    (`simple`/`precise` 배치 모델을 넣을 때의 전제조건)

스트림 세분화는 (STA, AC)까지 내려간다. `num_vo`를 바꿔 AC_VO를 켜고 꺼도
같은 STA의 AC_BE 백오프 난수열은 그대로다.

## 유도 방식의 한계

Mersenne Twister는 jumpahead가 없어서, 서로 다른 seed로 만든 스트림들이
*증명 가능하게* 독립이지는 않다. numpy `SeedSequence`가 이 문제를 정면으로
다루지만 의존성이 늘어난다(본 패키지는 표준 라이브러리만 쓴다). SHA-256으로
master seed를 64비트 seed들로 흩뿌리는 방식은 같은 아이디어의 경량판이고,
본 시뮬레이션 규모(스트림 수 ~1e2, 스트림당 draw ~1e6)에서 중첩 확률은 무시할
수 있다. 이 한계는 결과 해석이 아니라 재현성 논의에만 관계된다.
"""

from __future__ import annotations

import hashlib
import random
import secrets

__all__ = ["RngStreams", "derive_seed"]


def derive_seed(master: int, label: str, *parts: object) -> int:
    """master seed와 스트림 이름으로부터 64비트 seed를 유도한다.

    파이썬 내장 `hash()`는 문자열에 대해 프로세스마다 salt가 달라지므로
    (PYTHONHASHSEED) 재현성이 깨진다. 반드시 hashlib을 쓸 것.
    """
    key = "|".join([str(master), label, *(str(p) for p in parts)]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


class RngStreams:
    """용도별 독립 난수 스트림 묶음.

    seed=None이면 난수 master seed를 하나 뽑아 `master`에 보관한다.
    이 값이 결과 요약에 실리므로, seed 없이 돌린 실행도 사후 재현할 수 있다.
    (기존에는 seed=None이면 재현 불가능한 실행이 되고 기록도 남지 않았다.)
    """

    def __init__(self, seed: int | None = None) -> None:
        self.master: int = secrets.randbits(63) if seed is None else int(seed)
        self.seed_was_given: bool = seed is not None
        self._streams: dict[tuple, random.Random] = {}

    # ------------------------------------------------------------------
    def stream(self, label: str, *parts: object) -> random.Random:
        """이름으로 스트림을 얻는다. 같은 이름은 항상 같은 객체를 돌려준다."""
        key = (label, parts)
        rng = self._streams.get(key)
        if rng is None:
            rng = random.Random(derive_seed(self.master, label, *parts))
            self._streams[key] = rng
        return rng

    # ------------------------------------------------------------------
    # 용도별 접근자 — 호출부가 스트림 이름을 문자열로 적지 않게 한다.
    # ------------------------------------------------------------------
    @property
    def topology(self) -> random.Random:
        """배치 / 히든 노드 설정. 초기화 때만 소비된다."""
        return self.stream("topology")

    @property
    def order(self) -> random.Random:
        """매 틱 STA 처리 순서 셔플. 동시 이벤트의 tie-break 전용."""
        return self.stream("order")

    def traffic(self, sta_id: int) -> random.Random:
        """STA별 트래픽 도착. MAC 동작과 완전히 분리된다 (CRN의 핵심)."""
        return self.stream("traffic", sta_id)

    def traffic_dl(self, sta_id: int) -> random.Random:
        """**다운링크** 트래픽 도착 (AP -> sta_id). 추첨은 AP가 하지만 키는 목적지다.

        AP 하나로 키를 잡으면 (a) 목적지 수를 바꿀 때 남은 목적지의 도착 시각이
        전부 밀리고, (b) 한 목적지의 플로우를 끄면 나머지가 갈라진다. 목적지별로
        나누면 `traffic`과 같은 성질이 다운링크에도 성립한다 — 도착이
        (master seed, 목적지 id)만의 함수다.

        업링크 `traffic`과 **다른 라벨**이어야 한다. 같은 스트림을 쓰면 STA k의
        업링크 도착과 AP가 k에게 보내는 도착이 서로의 난수를 밀어낸다.
        """
        return self.stream("traffic_dl", sta_id)

    def txop(self, sta_id: int) -> random.Random:
        """STA별 TXOP limit 무작위화 (`EdcaConfig.txop_limit_random`).

        **전용 스트림인 것이 요점이다** (§10.2 결정 7). 백오프(`mac`)에서 뽑으면
        TXOP limit을 무작위화하는 순간 그 STA의 백오프 난수열이 통째로 밀려서,
        P-EDCA on/off 비교에서 백오프 CRN이 깨진다.
        """
        return self.stream("txop", sta_id)

    def mac(self, sta_id: int, ac: str) -> random.Random:
        """(STA, AC)별 백오프."""
        return self.stream("mac", sta_id, ac)

    def pedca(self, sta_id: int) -> random.Random:
        """STA별 P-EDCA 전용 (DSr 슬롯 랜덤화)."""
        return self.stream("pedca", sta_id)

    @property
    def shadowing(self) -> random.Random:
        """링크별 log-normal shadowing. 배치와 **별도 스트림**이다 —
        섀도잉을 켜고 끄는 것이 STA 좌표를 움직이면 두 효과를 분리할 수 없다."""
        return self.stream("shadowing")

    def placement(self, bss_id: int) -> random.Random:
        """**BSS별** 배치 난수.

        BSS 단위로 나누는 이유는 `traffic`과 같다 — BSS 1의 STA 수를 바꿨을 때
        BSS 0의 STA 좌표가 따라 움직이면 배치를 통제 변수로 쓸 수 없다.
        """
        return self.stream("placement", bss_id)

    # ------------------------------------------------------------------
    def summary(self) -> dict:
        return {
            "master_seed": self.master,
            "seed_was_given": self.seed_was_given,
            "streams_used": len(self._streams),
        }
