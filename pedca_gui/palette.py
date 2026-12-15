"""색 팔레트 — **색각 이상 대응이 요구사항이다** (docs/PROMPT-gui.md A절).

Okabe-Ito 8색을 쓴다. 1형/2형/3형 색각 모두에서 서로 구분되도록 설계된 팔레트이고,
흑백 인쇄에서도 명도가 갈리도록 순서를 잡았다.

  M. Okabe, K. Ito, "Color Universal Design (CUD)", 2008.
  https://jfly.uni-koeln.de/color/

노란색(#F0E442)은 흰 배경에서 대비가 나빠 BSS 색 순환의 **끝**에 둔다.
관계선(히든/비대칭) 색은 BSS 색과 겹치지 않도록 고정하고, BSS가 6개를 넘으면
순환이 그 색까지 닿으므로 그때는 범례에서 마커 모양으로 구분한다.
"""

from __future__ import annotations

# --- Okabe-Ito 원색 ---
BLACK = "#000000"
ORANGE = "#E69F00"
SKY_BLUE = "#56B4E9"
BLUISH_GREEN = "#009E73"
YELLOW = "#F0E442"
BLUE = "#0072B2"
VERMILLION = "#D55E00"
REDDISH_PURPLE = "#CC79A7"

#: BSS 색 순환. 대비가 좋은 것부터 쓴다.
BSS_CYCLE = (BLUE, BLUISH_GREEN, ORANGE, SKY_BLUE, REDDISH_PURPLE, VERMILLION, BLACK, YELLOW)

# --- 의미 고정색 ---
#: 히든 노드 쌍 (양쪽 모두 서로를 못 듣는다)
HIDDEN = VERMILLION
#: 비대칭 센싱 쌍 (한쪽만 들린다)
ASYMMETRIC = REDDISH_PURPLE
#: 선택 노드가 **듣는** 상대
HEARS = BLUISH_GREEN
#: 선택 노드를 **듣는** 상대
HEARD_BY = BLUE
#: 링크 예산 미달 (설정된 MCS를 감당하지 못하는 STA)
BELOW_MCS = VERMILLION

# --- 무채색 ---
AXIS = "#333333"
GRID = "#d9d9d9"
MUTED = "#767676"
FAINT = "#ebebeb"
PAPER = "#ffffff"

# --- 프레임 종류별 색 (타임라인) ---
FRAME_KIND = {
    "rts": SKY_BLUE,
    "cts": BLUE,
    "ds_cts": VERMILLION,   # P-EDCA의 주인공이므로 가장 눈에 띄는 색
    "data": BLUISH_GREEN,
    "ack": ORANGE,
    # **ACK과 구분해 그린다** (docs/PROMPT-gui.md 부록 1) — BA를 켜면 DATA 응답이
    # ACK이 아니라 BlockAck이고, 그 둘이 같은 색이면 집성이 켜졌는지 그림에서 알 수 없다.
    "blockack": REDDISH_PURPLE,
}
FRAME_KIND_FALLBACK = MUTED


def bss_color(bss_id: int) -> str:
    return BSS_CYCLE[bss_id % len(BSS_CYCLE)]


def frame_color(kind: str) -> str:
    return FRAME_KIND.get(kind, FRAME_KIND_FALLBACK)
