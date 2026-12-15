"""그림 안의 글자 — 한/영 두 벌.

**PDF는 표준 14폰트(WinAnsi)라 한글을 담을 수 없다** (`render_pdf.py`).
그래서 화면은 한국어로 보고 논문 그림은 영어로 내보내는 것을 기본으로 한다.
어차피 투고는 영문이므로 그림 라벨이 영어인 편이 맞다.

키는 코드에서만 쓰는 이름이고, 값은 (ko, en) 순서다.
"""

from __future__ import annotations

_L: dict[str, tuple[str, str]] = {
    "x_axis": ("x (m)", "x (m)"),
    "y_axis": ("y (m)", "y (m)"),
    "ap": ("AP", "AP"),
    "sta": ("STA", "STA"),
    "bss": ("BSS", "BSS"),
    "cell_radius": ("셀 반경", "cell radius"),
    "wall": ("벽", "wall"),
    "hidden_pair": ("히든 쌍 (서로 못 들음)", "hidden pair (mutually unheard)"),
    "asymmetric_pair": ("비대칭 (한쪽만 들림)", "asymmetric (one-way)"),
    "hears": ("선택 노드가 듣는다", "selected hears"),
    "heard_by": ("선택 노드를 듣는다", "hears selected"),
    "mutual": ("상호 가청", "mutually audible"),
    "one_way": ("한쪽만 들림 (비대칭)", "one-way (asymmetric)"),
    "below_mcs": ("링크 예산 미달", "below configured MCS"),
    "selected": ("선택", "selected"),
    "reach_pd": ("CCA-PD 도달", "CCA-PD reach"),
    "reach_ed": ("CCA-ED 도달", "CCA-ED reach"),
    "reach_data": ("데이터 도달", "data reach"),
    "no_topology": (
        "phy_model=ideal 에는 기하 배치가 없다 — simple/precise를 고를 것",
        "phy_model=ideal has no geometry - choose simple or precise",
    ),
    "timeline_time": ("시각 (ms)", "time (ms)"),
    "timeline_tx": ("송신자", "transmitter"),
    "overlapped": ("다른 파형과 겹침", "overlapped with other waveform"),
    "not_decoded": ("수신자가 복조 실패", "receiver failed to decode"),
    # **"못 받았다"고 단정하지 않는다.** BUG-14/15/16 이후 블라인드 프레임에는
    # ReceptionRecord가 아예 생기지 않으므로, 기록이 없다는 것과 프레임이 도달하지
    # 않았다는 것을 trace로 구분할 수 없다 (docs/PROMPT-gui.md 부록 3).
    "no_record": (
        "기록 없음(이 STA는 이 프레임을 못 들었거나 도달하지 않음)",
        "no record (this STA did not hear it, or it never arrived)",
    ),
    "receptions_off": (
        "수신 기록이 꺼져 있다 — 수신 성공/실패를 표시하지 않는다",
        "reception trace is off - no per-receiver outcome is drawn",
    ),
    "ampdu": ("A-MPDU (MPDU 수)", "A-MPDU (MPDU count)"),
    "txop": ("TXOP 묶음 (SIFS 휴리스틱)", "TXOP burst (SIFS heuristic)"),
    "truncated": ("기록이 잘렸다", "trace truncated"),
    "latency": ("지연 (ms)", "latency (ms)"),
    "cdf": ("누적 분포", "CDF"),
    "occupancy": ("채널 점유", "occupancy"),
}


def label(key: str, lang: str = "ko") -> str:
    ko, en = _L[key]
    return ko if lang == "ko" else en
