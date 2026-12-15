"""P-EDCA-SIM V2 시뮬레이션 GUI.

**`pedca_sim`의 소비자다.** 시뮬레이터 코드는 건드리지 않는다 — 300개 테스트와
동작 지문으로 고정되어 있고 발표된 논문 두 편의 재현성이 걸려 있다.
필요한 훅(프레임 타임라인)은 `pedca_sim/trace.py`에 이미 있다.

    python -m pedca_gui            # http://127.0.0.1:8765

의존성은 **표준 라이브러리뿐**이다. `import pedca_sim`이 이 패키지를 요구하지
않으며 그 반대 방향으로만 의존한다.

기술 선택의 이유는 docs/GUI.md 1절에 적어 두었다.
"""

from .scenario import DEFAULT_SPEC, SpecError, build_config
from .figures import build_preview, placement_figure, preview_payload
from .render_pdf import render_pdf
from .render_svg import render_svg
from .results import results_payload
from .session import Session, SessionStore

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_SPEC",
    "Session",
    "SessionStore",
    "SpecError",
    "build_config",
    "build_preview",
    "placement_figure",
    "preview_payload",
    "render_pdf",
    "render_svg",
    "results_payload",
]
