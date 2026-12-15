"""에피소드 결과(`EpisodeResult`)와 그 직렬화 — CSV 행, 결정 로그 JSONL.

`runner`가 만들고 `report`가 읽는다. 직렬화 규칙을 한 곳에 두어 `run_matrix`의 실시간
기록과 `report.to_csv`의 사후 기록이 같은 열을 쓰게 한다.

## JSON 규칙

JSON에는 NaN이 없다. 결정 로그와 `final_obs`의 NaN·inf는 **null**로 쓴다(빈 창의 평균
지연 등). dict 키는 문자열이 된다(BSS·STA id 포함). 메모리의 `EpisodeResult.decisions`도
**이미 이 규칙으로 정리된 것**이라, JSONL을 다시 읽으면 메모리와 같은 값이 나온다.
관측(`obs`·`final_obs`)을 `Observation`으로 되돌리는 역변환은 `observation_from_log`다.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from enum import Enum
from pathlib import Path

from ..agent.types import Action, Observation
from ..metrics import RunResult
from .kpi import KPI_KEYS

__all__ = [
    "EPISODE_COLUMNS",
    "PHASE_COLUMNS",
    "EpisodeResult",
    "decision_log_name",
    "episode_record",
    "episode_row",
    "jsonable",
    "observation_from_log",
    "phase_rows",
    "write_decision_log",
]


@dataclass
class EpisodeResult:
    """에피소드 하나 = (시나리오, 정책, seed) 한 점의 결과.

    Attributes:
        scenario, policy, seed: 결과 키 (`key`).
        window_us, episode_us, num_windows: 창 간격·에피소드 길이·창 수.
        kpi: 에피소드 **전체**의 KPI (`kpi.KPI_KEYS`). 시뮬레이터의 `collect()` 결과에서
            계산한다 — 구간 KPI와 같은 함수(`compute_kpi`)다.
        phase_kpi: `{구간 label: KPI}`. 창별로 포착한 표본·카운터에서 계산한다.
        decisions: 결정 로그 — 창마다 레코드 하나 (스키마는 `runner` 독스트링).
        config_summary: 첫 창이 끝난 시점(= 어떤 행동도 적용되기 전)의
            `Simulator.config_summary()` 사본.
        wall_s: 에피소드 벽시계 (설정 생성부터 KPI 계산까지, 초).
        fingerprint: 최종 실행 결과의 지문 (`kpi.result_fingerprint`). 같은 궤적이면 같다.
        phases: 구간 정의 (`PhaseSpec.to_dict()` + 그 구간의 창 수).
        policy_meta: 정책 스펙의 스위치와 정책 클래스 이름, 프롬프트 버전.
        window_vo_samples: 창별 `{sta_id: [AC_VO 지연 us]}` — 구간 KPI의 원재료.
            표본 없는 STA는 싣지 않는다. 사후에 다른 구간으로 다시 자를 때 쓴다.
        final_obs: 마지막 창의 관측 (어느 결정의 입력도 되지 않은 관측).
        run_result: `run_episode(keep_run_result=True)`일 때만 최종 `RunResult`.
            BE 지연 리스트까지 들어 있어 무거우므로 기본은 None이다.
    """

    scenario: str
    policy: str
    seed: int
    window_us: int
    episode_us: int
    kpi: dict
    phase_kpi: dict = field(default_factory=dict)
    decisions: list = field(default_factory=list)
    config_summary: dict = field(default_factory=dict)
    wall_s: float = 0.0
    num_windows: int = 0
    fingerprint: str = ""
    phases: list = field(default_factory=list)
    policy_meta: dict = field(default_factory=dict)
    window_vo_samples: list = field(default_factory=list)
    final_obs: dict | None = None
    run_result: RunResult | None = None
    #: 시나리오의 env 선택지(`EnvOptions.to_dict()` — 결정 38 미끄럼 창·관측 v3·보상 v2). 기본 env면 None이고
    #: `episodes.jsonl`에 키를 싣지 않는다(결과 모양 불변).
    env_options: dict | None = None

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.scenario, self.policy, self.seed)


# ======================================================================
# JSON 정리
# ======================================================================
def jsonable(value):
    """JSON으로 쓸 수 있는 값으로 바꾼다 (모듈 독스트링의 규칙). 절대 예외를 던지지 않는다."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Enum):
        return jsonable(value.value)
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((jsonable(item) for item in value), key=repr)
    if isinstance(value, range):
        return f"range({value.start}, {value.stop}, {value.step})"
    if is_dataclass(value) and not isinstance(value, type):
        try:
            return jsonable(asdict(value))
        except Exception:  # asdict가 못 다루는 필드 — 표기만 남긴다
            return repr(value)
    return repr(value)


#: `Observation`의 float 필드 — JSON의 null을 NaN으로 되돌릴 대상. 관측 v3의 최악 VO STA p95는 "없음"(None — 키를
#: 싣지 않는다)과 "측정 없음"(NaN — 키가 있고 null)을 가르므로, 키가 있으면 null을 NaN으로 되돌린다.
_OBS_FLOAT_FIELDS = frozenset(
    f.name for f in fields(Observation) if f.type in (float, "float")
) | {"worst_vo_p95_us"}


def observation_from_log(obs: dict) -> Observation:
    """결정 로그의 `obs`(또는 `final_obs`)를 `Observation`으로 되돌린다 — JSON 규칙의 역.

    `Observation.to_dict()` → `jsonable` → JSON을 거치며 두 가지가 바뀐다: NaN·inf가
    **null**이 되고(빈 창의 평균 지연 등), `current_action`이 문자열("edca")이 된다. 이 함수가
    float 필드의 null을 NaN으로, `current_action`을 `Action`으로 되돌린다(inf도 NaN으로
    돌아온다 — 관측에 inf는 나오지 않는다). 모르는 키는 `Observation`이 TypeError로 거부한다.

    결정 로그의 관측을 정책 입력으로 다시 쓰는 법 (DESIGN-harness §10):

        obs = observation_from_log(record["obs"])
        action = policy.select(obs)

    창 0의 `obs`는 null이다(결정이 없다) — 넘기면 TypeError.
    """
    if not isinstance(obs, dict):
        raise TypeError(
            f"관측 dict가 아니다 (받은 값 {obs!r}) — 창 0의 obs는 null이다(결정 없음)"
        )
    values = {
        key: (float("nan") if value is None and key in _OBS_FLOAT_FIELDS else value)
        for key, value in obs.items()
    }
    if "current_action" in values and not isinstance(values["current_action"], Action):
        values["current_action"] = Action(values["current_action"])
    return Observation(**values)


# ======================================================================
# CSV 행
# ======================================================================
#: `episodes.csv` 열. 키 → 설정 요약 → 벽시계·지문 → 전체 KPI.
EPISODE_COLUMNS: tuple[str, ...] = (
    "scenario",
    "policy",
    "seed",
    "window_us",
    "episode_us",
    "num_windows",
    "num_sta",
    "num_vo",
    "num_pedca",
    "enforce_standard_actions",
    "wall_s",
    "fingerprint",
) + KPI_KEYS

#: `phases.csv` 열 (긴 형식 — 에피소드 × 구간마다 한 행).
PHASE_COLUMNS: tuple[str, ...] = (
    "scenario",
    "policy",
    "seed",
    "phase",
    "start_us",
    "end_us",
    "num_windows",
) + KPI_KEYS


def _summary_total(summary: dict, total_key: str, list_key: str):
    """config_summary에서 STA 수 합계를 꺼낸다 (없으면 빈칸)."""
    if total_key in summary:
        return summary[total_key]
    values = summary.get(list_key)
    return sum(values) if isinstance(values, list) else ""


def episode_row(ep: EpisodeResult) -> dict:
    """`episodes.csv`의 한 행."""
    summary = ep.config_summary or {}
    row = {
        "scenario": ep.scenario,
        "policy": ep.policy,
        "seed": ep.seed,
        "window_us": ep.window_us,
        "episode_us": ep.episode_us,
        "num_windows": ep.num_windows,
        "num_sta": _summary_total(summary, "num_sta_total", "num_sta"),
        "num_vo": _summary_total(summary, "num_vo_total", "num_vo"),
        "num_pedca": _summary_total(summary, "num_pedca_total", "num_pedca"),
        "enforce_standard_actions": ep.policy_meta.get("enforce_standard_actions", ""),
        "wall_s": ep.wall_s,
        "fingerprint": ep.fingerprint,
    }
    row.update({key: ep.kpi.get(key, "") for key in KPI_KEYS})
    return row


def phase_rows(ep: EpisodeResult) -> list[dict]:
    """`phases.csv`의 행들 (구간 순서)."""
    rows = []
    for phase in ep.phases:
        label = phase["label"]
        kpi = ep.phase_kpi.get(label, {})
        row = {
            "scenario": ep.scenario,
            "policy": ep.policy,
            "seed": ep.seed,
            "phase": label,
            "start_us": phase["start_us"],
            "end_us": phase["end_us"],
            "num_windows": phase.get("num_windows", ""),
        }
        row.update({key: kpi.get(key, "") for key in KPI_KEYS})
        rows.append(row)
    return rows


def episode_record(ep: EpisodeResult) -> dict:
    """`episodes.jsonl`의 한 줄 — CSV가 담지 못하는 중첩 정보까지 에피소드 전부.

    전체·구간 KPI, 구간 정의, 정책 메타(LLM이면 모델·시스템 프롬프트), `config_summary`,
    마지막 관측, 결정 로그 파일 이름. 결정 로그 자체와 창별 표본은 싣지 않는다(크다 —
    앞의 것은 `decisions/`에, 뒤의 것은 메모리의 `EpisodeResult`에 있다).
    """
    return jsonable(
        {
            "scenario": ep.scenario,
            "policy": ep.policy,
            "seed": ep.seed,
            "window_us": ep.window_us,
            "episode_us": ep.episode_us,
            "num_windows": ep.num_windows,
            "wall_s": ep.wall_s,
            "fingerprint": ep.fingerprint,
            "kpi": ep.kpi,
            "phase_kpi": ep.phase_kpi,
            "phases": ep.phases,
            "policy_meta": ep.policy_meta,
            "config_summary": ep.config_summary,
            "final_obs": ep.final_obs,
            "decision_log": f"decisions/{decision_log_name(ep)}",
            # env 선택지는 기본 env가 아닐 때만 싣는다 (EpisodeResult.env_options).
            **({"env_options": ep.env_options} if ep.env_options is not None else {}),
        }
    )


# ======================================================================
# 결정 로그
# ======================================================================
def decision_log_name(ep: EpisodeResult) -> str:
    """결정 로그 파일 이름 `{scenario}__{policy}__{seed}.jsonl`.

    이름 규칙(`spec._check_name`: 첫 글자 영숫자, `__` 금지)이 (시나리오, 정책, seed)마다
    **유일한** 이름을 보장하고, `run_matrix`가 대소문자만 다른 이름을 막아 대소문자를 무시하는
    파일 시스템에서도 유일하다. 다만 **`split("__")`로 되돌릴 수 있다는 보장은 없다** —
    이름이 `_`로 끝나면 구분자 앞에 `_`가 하나 더 붙는다(`a_` → `a___P0__1.jsonl`이
    `["a", "_P0", "1"]`로 갈린다). 키는 레코드나 `episodes.jsonl`에서 읽을 것.
    """
    return f"{ep.scenario}__{ep.policy}__{ep.seed}.jsonl"


def write_decision_log(ep: EpisodeResult, path: Path) -> None:
    """결정 로그를 JSONL로 쓴다 (창마다 한 줄). 같은 경로가 있으면 덮어쓴다.

    `allow_nan=False`로 쓴다 — 레코드는 만들 때 이미 정리되므로, 여기서 NaN이 걸리면
    정리를 거치지 않은 값이 섞였다는 뜻이다 (조용히 `NaN` 토큰을 쓰지 않는다).
    """
    with Path(path).open("w", encoding="utf-8") as f:
        for record in ep.decisions:
            f.write(json.dumps(record, ensure_ascii=False, allow_nan=False))
            f.write("\n")
