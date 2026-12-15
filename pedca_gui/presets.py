"""시나리오 프리셋 — 무엇을 보고 싶은지에서 출발한다.

기본 명세 하나만 주면 "히든 노드를 보려면 무엇을 만져야 하는가"를 매번 다시
알아내야 한다. 각 프리셋은 **그 현상이 실제로 나타나는 설정**이다.
`why`는 UI에 그대로 뜬다.
"""

from __future__ import annotations

PRESETS: list[dict] = [
    {
        "id": "hidden",
        "name": "히든 노드",
        "why": "셀 반경 30 m면 같은 AP에 닿으면서 서로를 못 듣는 STA 쌍이 생긴다. "
               "STA 송신 도달은 39 m뿐인데 셀 지름은 60 m다. "
               "(링크 예산 미달 STA도 함께 뜬다 — simple에서는 정보일 뿐이다)",
        "spec": {
            "phy_model": "simple", "sim_time": 300_000, "seed": 1,
            "topology": {"layout": "single"},
            "bss": [{"num_sta": 10, "num_vo": 5, "num_pedca": 2,
                     "cell_radius_m": 30.0, "measured": True}],
        },
    },
    {
        "id": "obss30",
        "name": "OBSS 30 m (최악 구간)",
        "why": "AP 간격 30~40 m가 가장 나쁘다 — 부분적으로만 들려서 CS 협조도 "
               "공간 분리도 얻지 못한다 (README 측정표).",
        "spec": {
            "phy_model": "simple", "sim_time": 400_000, "seed": 1,
            "topology": {"layout": "grid", "columns": 2, "ap_spacing_m": 30.0},
            "bss": [
                {"num_sta": 6, "num_vo": 3, "num_pedca": 2, "cell_radius_m": 5.0,
                 "measured": True},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 0, "pedca_enabled": False,
                 "cell_radius_m": 5.0, "measured": False},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 0, "pedca_enabled": False,
                 "cell_radius_m": 5.0, "measured": False},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 0, "pedca_enabled": False,
                 "cell_radius_m": 5.0, "measured": False},
            ],
        },
    },
    {
        "id": "pedca_vs_legacy",
        "name": "BSS 0만 P-EDCA",
        "why": "이 시뮬레이터의 주 용도. BSS 0은 P-EDCA + AGILE high, 이웃 BSS는 "
               "legacy EDCA다. 통계는 BSS 0에서만 뽑는다 (measured).",
        "spec": {
            "phy_model": "simple", "sim_time": 500_000, "seed": 1,
            "topology": {"layout": "grid", "columns": 2, "ap_spacing_m": 40.0},
            "bss": [
                {"num_sta": 8, "num_vo": 4, "num_pedca": 4, "agile_mode": "high",
                 "pedca_enabled": True, "cell_radius_m": 6.0, "measured": True},
                {"num_sta": 8, "num_vo": 4, "num_pedca": 0, "agile_mode": "off",
                 "pedca_enabled": False, "cell_radius_m": 6.0, "measured": False},
            ],
        },
    },
    {
        "id": "walls",
        "name": "벽 있는 격자",
        "why": "사무실 경계마다 7 dB. 도달 거리가 0.63배로 줄어 DS-CTS가 "
               "이웃 BSS에 닿지 않게 된다.",
        "spec": {
            "phy_model": "simple", "sim_time": 400_000, "seed": 1,
            "topology": {"layout": "grid", "columns": 2, "ap_spacing_m": 25.0,
                         "walls_between_bss": True},
            "bss": [
                {"num_sta": 6, "num_vo": 3, "num_pedca": 2, "cell_radius_m": 6.0,
                 "measured": True},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 2, "cell_radius_m": 6.0,
                 "measured": False},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 2, "cell_radius_m": 6.0,
                 "measured": False},
                {"num_sta": 6, "num_vo": 3, "num_pedca": 2, "cell_radius_m": 6.0,
                 "measured": False},
            ],
        },
    },
    {
        "id": "precise",
        "name": "precise (SINR 판정)",
        "why": "capture effect와 저 SNR FCS 실패가 생긴다. **결과를 읽기 전에 "
               "링크 예산부터 볼 것** — 미달 STA는 매체만 점유하고 아무것도 "
               "전달하지 못한다 (rate adaptation 미구현의 결과다).",
        "spec": {
            "phy_model": "precise", "sim_time": 300_000, "seed": 1,
            "topology": {"layout": "single"},
            "bss": [{"num_sta": 8, "num_vo": 4, "num_pedca": 2,
                     "cell_radius_m": 12.0, "measured": True}],
        },
    },
    {
        "id": "paper_ideal",
        "name": "논문 재현 (ideal)",
        "why": "발표된 두 논문의 가정 — 전원 상호 가청, 기하 배치 없음. "
               "**배치 뷰는 비어 있다** (그런 모델이다). 타이밍도 두 논문 Table 1"
               "(aSIFSTime 13 µs 등, `paper_timing()`)과 HE SU 옛 PPDU 식이다 — "
               "기본은 2026-11-23부터 표준 타이밍이다(결정 126, 127).",
        "spec": {
            "phy_model": "ideal", "sim_time": 2_000_000, "seed": 1,
            # `apply_paper_timing`과 같은 값 — 논문 재현은 타이밍까지 옛 것이어야 수치가 나온다.
            "timing": {"sifs_time": 13, "pifs_time": 22, "eifs_ack_tx_time": 32,
                       "block_ack_tx_time": 32, "legacy_response_timeout": True,
                       "non_ht_rx_phy_start_delay": 24},
            "phy": {"ppdu_model": "he_su_legacy_v2"},
            "trace": {"frames": False, "receptions": False, "max_frames": 200_000},
            "bss": [{"num_sta": 10, "num_vo": 4, "num_pedca": 2,
                     "paper_model": True, "agile_mode": "high", "measured": True}],
        },
    },
]
