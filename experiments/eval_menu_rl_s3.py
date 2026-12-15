"""RL 작업 묶음 5 — 학습된 메뉴 정책의 S3 평가 러너 (결정 97·98, 결정 61·55, DESIGN-agent-policy §7.18).

무엇을 하나
-----------
본 학습(결정 61·94: TabularQ·DQN × 학습 seed 1–3, 80라운드 마지막 정책)의 정책 6개를 **greedy(학습 안 함)**로
**S3a·S3b 16000 B 펼쳐 넣기 × 평가 seed 19–23**에서 돌린다(6 × 2 × 5 = 60회). 포착률·표는 `rl_capture.py`가 만든다
(이 러너는 판정하지 않는다).

- **시나리오** = 학습 검증과 같은 빌더 `menu_rl_s3train.validation_scenario`(= `s3_spread_measure.make_scenario`, 결정 32 —
  S3 상한 평가 기록과 같은 시나리오 빌더)에 채널 기록만 켠 것(`cwds_screen._screen_build(trace=True)` — S3 상한 기록과 같은 감쌈,
  궤적은 바뀌지 않는다). 같은 seed = 같은 트래픽(CRN 짝): 시나리오 빌더·seed 규칙이 S3 상한 기록과 같다 — **관문**이 실제로 확인한다.
- **env 선택지** = 학습과 같다(결정 38 500 ms 결정·1 s 미끄럼 관측 창, 관측 v3, 보상 v3(결정 75·77), 결정 67 대체,
  결정 83 ② 활성 P-EDCA 지원 기준). 체크포인트와 학습 `config.json`에서 읽어 `EXPECTED_ENV`·`EXPECTED_TRAINING`과 다르면 거부한다.
- **정책** = 체크포인트 → 스냅샷 JSON(계획 폴더 `policies/`) → `policy_from_snapshot(greedy=True, pure=True)`. 학습 검증·PyPy 워커와
  같은 순수 Python 경로라 PyPy·CPython 어느 워커에서나 돈다(DQN은 `menu_pyforward` 순전파). 계획(`plan`)만 numpy가 필요하다(.npz 읽기).
- **기록**(실행마다 `tasks/<id>.json` + `samples/<id>.json.gz`): 구간 3개의 최악 VO STA p95(하네스 구간 KPI — S3 상한 기록과 같은 양),
  BE 성공 바이트(STA·AP — `burst_spread_measure.summarize_events`의 `model_success_bytes`, S3 상한 요약과 같은 정의), 16000 B 묶음 완료
  지연(`s3_spread_measure._group_diagnostics`, 결정 73), DS-CTS 이벤트, 결정 로그 요약(구간별 행동 분포·끔 비율·BE5 비율·b·결정 67
  대체·미방문 상태), 지문·입력 SHA·창별 VO 원표본(부가 파일 — audit가 구간 p95를 다시 계산한다)·소스 SHA·벽시계.

관문 (`run --subset gate` → `compat`)
------------------------------------
RL 평가 경로(같은 시나리오 빌더·env·500 ms 결정 창·메뉴 행동 형태)로 **P0**(기본 설정, 행동 없음)와 **K = 15 BE 보호 판 S3a P2 일정**
(M6+BE5 → OFF → M6+BE5 — 끔 전환 포함)을 seed 19에서 돌려 S3 상한 기록(P0 = K14 S3 평가 기록, P2 = K15 기록 `s3_menu_v2_off`)과
**정확히** 대조한다. P2 일정은 RL 정책처럼 **결정마다(500 ms) 메뉴 행동을 다시 낸다**(`menu[label]` = `{"all", "ap", "pedca_members"}`) —
S3 기록은 구간 경계에서만 `{"bss", "sta", "pedca_members"}`를 냈으므로, 같으면 (1) 시나리오·seed·KPI 정의가 같고 (2) 1 s ↔ 500 ms 결정 창,
관측 v3·보상 v3 env, 결정 67 대체가 궤적을 바꾸지 않으며 (3) 같은 항목을 다시 내는 행동이 무연산이고 (4) 메뉴 행동 형태가 S3 기록의
행동과 같은 효과임을 함께 보인다. 대조하는 것: 지문, 입력 SHA, 창별 VO 원표본(500 ms 창 둘을 1 s 창 하나로 이어 붙인 SHA), 구간 값
전부(p95·BE 바이트·BE TXOP·DS-CTS·VO 폐기), 측정 구간 전체, 묶음 진단, 이벤트 요약, 채널 기록 다이제스트, 구간·에피소드 KPI(결정 수·적용
수·거부 수 — 결정 창 개수에 따라 달라지는 키 — 는 빼고), 워밍업 설정 요약, VO 플로우. **`run`은 관문 `compat` PASS 없이 관문 밖 작업을
배정하지 않는다.**

명령 (실행 순서 — experiments/README "S3 RL 평가 (결정 97·98)")
---------------------------------------------------------------
`plan`(CPython + numpy) → `run --subset gate`(PyPy 가능) → `compat` → `run --subset evaluation` → `run --subset cpython-crosscheck`
(CPython 워커, 다른 폴더 — 결정 78: 관측 v3·보상 v3·500 ms 결정·끔이 든 RL 평가는 새 경로) → `crosscheck` → `rl_capture.py summarize`
→ `rl_capture.py audit`. `--dry-run`은 쓰지 않고 계획·배정·예상 시간만 보인다. 결과 폴더는 덮어쓰지 않는다 — 다른 계획이 이미 있으면
`plan`이 거부하고, `--overwrite`면 옛 내용을 `superseded/<시각>/`로 옮긴다(지우지 않는다). 끝난 실행(검증 통과 기록)은 다시 돌리지 않는다.

결정 99 — 늦게 따라가는 오라클 P2-지연 (`plan-lagged` → `run --subset gate` → `compat` → `run --subset lagged`)
-----------------------------------------------------------------------------------------------------------
K = 15 P2와 같은 항목, 구간 경계에서 바꾸는 시각만 d(0.5·1.0 s) 늦춘 일정(`schedule_index`)을 관문 P2와 **같은 경로**(`MenuSchedulePolicy`,
500 ms마다 다시 냄)로 S3a × 판 2 × d 2 × 평가 seed 19–23(20회) 돌린다. 별도 계획 파일·새 출력 폴더(본 평가 계획·기록은 그대로). S3b는 P2가 전 구간
끔이라 "해당 없음"으로 계획에 적는다. 관문 = d = 0 실행을 K15 `off-060`과 정확히 맞댐(본 평가 관문과 같은 규칙). 요약은 `rl_lag_capture.py`.

결정 106 — 규칙 기준선 P-rule (`plan-rule` → `run --subset gate` → `compat` → `run --subset rule`)
---------------------------------------------------------------------------------------------
결정마다(500 ms) RL과 같은 관측(직전 1 s 창, 결정 38)의 `num_active_pedca`(활성 P-EDCA **지원** STA 수, 결정 83 ② — env 선택지
`active_pedca_capable=True`)가 8 이상이면 끔(`nopedca_be3`), 아니면 VO4·BE12 조성의 K = 15 P2 항목(BE 보호 판 M6+BE5, 원래 판 M2+BE5 —
계획이 K15 P2 기록의 일정에서 읽고 결정 106 문구와 같은지 확인)을 내는 규칙(`MenuRulePolicy`)을 RL 평가와 같은 경로로 S3a·S3b × 판 2 ×
평가 seed 19–23(20회) 돌린다. 관문 = 본 평가와 같은 P0·BE 보호 판 P2 관문 2개(같은 작업 dict). 측정은 결정마다 쓴 활성 수를 결정 행에
`active_pedca`로 남기고(규칙 작업만 — 다른 종류의 기록 모양은 그대로) 낸 항목 = 규칙(활성 수)을 확인한다. 요약은 `rl_rule_capture.py`.

메뉴 v3 (결정 135 ①②, 2026-11-23)
---------------------------------
RL 메뉴는 `--k15` 계획의 바탕 항목 집합이 정한다(`k15_menu_name`: `menu_v2_be` → `v2-be-off` K = 15, `menu_v3_be` → `v3-be-off` K = 13). 계획은 메뉴 v3이면
`menu_name`·`menu`를 싣고(13 µs 계획은 바이트 그대로), 학습 config·체크포인트의 메뉴가 다르면 `plan`이 거부한다. 일정·규칙 정책은 계획의 메뉴로 낸다.
규칙 기준선은 결정 135 ②: 메뉴 v3 기록이면 항목을 기대 이름 없이 다시 읽는다(`rule_items_from_schedules` — 낮은 수 = VO4·BE12, 높은 수 = VO12 두 조성,
다르면 VO12·BE12, 같으면 "규칙 = 고정 항목"). `RULE_EXPECTED_ON_ITEM`은 13 µs 기록에만 쓴다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`(표준 라이브러리만)만 import한다. 시뮬레이터는 함수 안에서 부른다.
기존 파일(`pedca_sim/`·다른 러너)은 읽고 부르기만 한다.
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import traceback
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (정규 JSON·원자 기록·인터프리터 기록 — 읽기·호출만)

FORMAT = 1
EXPERIMENT = "eval_menu_rl_s3"
#: 이 러너가 구현하는 저자 결정. 97 = 포착률·통계(평가 기록의 짝·구간), 98 = BE 보호 판 주 기준(관문의 P2가 BE 보호 판).
DECISIONS = ["97", "98"]
#: 맥락: 28(관문), 32(16000 B 펼쳐 넣기), 38(500 ms 결정·1 s 창), 47(BE 비용), 55(평가 seed 19–23), 61(학습 3회), 67(대체),
#: 73(묶음 완료), 74(BE 보호 판), 75·77(보상 v3), 78(CPython 대조), 79·80(학습 에피소드·예산), 83(끔·K = 15), 86·87, 94·95·96(본 학습).
CONTEXT_DECISIONS = ["28", "32", "38", "47", "55", "61", "67", "73", "74", "75", "77", "78", "79", "80", "83", "86", "87",
                     "94", "95", "96"]

# ----------------------------------------------------------------------
# 축
# ----------------------------------------------------------------------
SCENARIOS = ("S3a", "S3b")
#: 결정 55·61: 평가 seed 19–23(정책 선택·조정에 쓰지 않는다 — 결정 97 비고).
EVAL_SEEDS = (19, 20, 21, 22, 23)
PAYLOAD = 16000
EPISODE_US = 18_000_000
WARMUP_US = 1_000_000
#: 결정 38: 500 ms 결정, 1 s 미끄럼 관측·보상 창.
DECISION_US = 500_000
OBS_WINDOW_US = 1_000_000
#: S3 상한 기록의 창(1 s, `s3_menu_v2.WINDOW_US`) — 관문이 500 ms 창의 원표본을 이 창으로 이어 붙여 맞댄다.
REFERENCE_WINDOW_US = 1_000_000
PHASE_US = EPISODE_US // 3
#: S3 시나리오의 구간 조성(`s3_menu_v2.PHASE_COMPOSITIONS`·`rl_series.S3_SCENARIO_COMPOSITIONS`와 같다 — 시험).
PHASE_COMPOSITIONS = {"S3a": ("vo4_be12", "vo12_be12", "vo4_be12"),
                      "S3b": ("vo12_be12", "vo12_be0", "vo12_be12")}
COMPOSITIONS = {"vo4_be12": (4, 12), "vo12_be12": (12, 12), "vo12_be0": (12, 0)}
VO_IDS = tuple(range(1, 13))
#: 학습과 같은 env 선택지(`train_menu_rl.env_options_of` + 학습 config — 결정 38·34·35·54·67·75·77·83 ②).
EXPECTED_ENV = dict(obs_window_us=OBS_WINDOW_US, obs_v3=True, reward="v3", worst_p95_queue_age=True,
                    active_pedca_capable=True)
#: 학습 config.json에서 확인하는 값(본 학습 `main_*`의 설정 — s3train 프리셋, 결정 79·94). 메뉴 이름(`menu_name`)은 여기 두지 않고
#: `OFF_MENU_NAMES` 안이어야 하며, 계획을 만들 때 K15 상한 계획의 메뉴(`k15_menu_name`)와 같아야 한다(결정 135 ①).
EXPECTED_TRAINING = dict(scenario="s3train", window_ms=500.0, obs_window_ms=1000.0, warmup_windows=2, obs_v3=True,
                         feature_set="v3", reward="v3", worst_p95_queue_age=True, active_pedca_capable=True,
                         use_active_sta=True)
#: RL 메뉴 — 끔 판 S3 상한 계획(`s3_menu_v2_off`)의 바탕 항목 집합(`s3.item_set`)이 정한다. 13 µs = 메뉴 v2 K = 15(`v2-be-off`, 결정 83),
#: 표준 타이밍 재실행 = 메뉴 v3 K = 13(`v3-be-off`, 결정 135 ①). 계획·체크포인트·학습 설정의 메뉴가 다르면 거부한다.
LEGACY_MENU_NAME = "v2-be-off"
OFF_MENU_BY_BASE = {"menu_v2_be": LEGACY_MENU_NAME, "menu_v3_be": "v3-be-off"}
OFF_MENU_NAMES = tuple(OFF_MENU_BY_BASE.values())
EXPECTED_S3TRAIN = dict(warmup_us=WARMUP_US, vo_msdu_bytes=PAYLOAD, arrival="spread", be_txop_us=[1500, 5000])
#: 결정 94: 본 학습 예산 80라운드(고정 예산, 마지막 정책 — 결정 80).
EXPECTED_ROUNDS = 80
ALGO_LABEL = {"tabq": "TabQ", "dqn": "DQN"}
ALGOS = ("tabq", "dqn")

# ----------------------------------------------------------------------
# 관문·교차 확인
# ----------------------------------------------------------------------
GATE_SEED = 19
GATE_SCENARIO = "S3a"
#: 관문 P2 = BE 보호 판(결정 74·98 주 기준) K = 15 S3a 일정. 계획이 K15 평가 계획에서 이 일정을 읽어 확인한다.
GATE_VARIANT = "beguard"
#: 결정 창 개수에 따라 달라지는 KPI 키 — 관문 대조에서 뺀다(그 밖은 정확히 같아야 한다).
DECISION_KPI_KEYS = frozenset({"decisions", "actions_applied", "rejections"})
#: 관문이 S3 기록과 정확히 맞대는 결과 키(모듈 독스트링 "관문").
GATE_EXACT_KEYS = ("fingerprint", "input_sha256", "epoch_payload_sha256", "whole", "group_diagnostics", "event_summary",
                   "phase_events", "config_summary", "vo_flow")
GATE_PHASE_KEYS = ("label", "composition", "vo", "be", "be_active", "start_us", "end_us", "kpi_sta_ids", "worst_vo_p95_us",
                   "be_success_bytes", "be_txop_attempts", "ds_cts", "vo_drops")
GATE_TRACE_KEYS = ("frames", "by_kind", "flag_overlapped_frames", "digest_sha256")
#: CPython 교차 확인(결정 78) — 학습 seed가 가장 작은 TabularQ·DQN 정책 하나씩, 시나리오·seed를 달리해 둘.
CROSSCHECK_CELLS = (("tabq", "S3a", 21), ("dqn", "S3b", 22))
#: 합에서 나온 실수(CPython 3.12+ 보정 합 ↔ PyPy) — 교차 확인은 실수를 상대 1e-12로 맞댄다(`cs.SUM_DERIVED_FLOAT_KEYS`의 규칙과 같다).
CROSSCHECK_REL_TOL = 1e-12

#: 예상 시간 모형 — 시뮬레이션 1 s당 벽시계(s), 16000 B S3 조성(DESIGN-agent-policy §7.14 E, `train_menu_rl.S3T_COST_S_PER_SIM_S`).
COST_S_PER_SIM_S = {"pypy": 10.0, "cpython": 40.0}

SOURCE_FILES = ("experiments/eval_menu_rl_s3.py", "experiments/menu_rl_s3train.py", "experiments/s3_spread_measure.py",
                "experiments/burst_spread_measure.py", "experiments/burst_spread_inputs.py", "experiments/burst_spread.py",
                "experiments/cwds_screen.py")
PLAN_JSON = "plan.json"
COMPAT_JSON = "compat.json"
CROSSCHECK_JSON = "crosscheck.json"


# ======================================================================
# 소스·계획 파일
# ======================================================================
def source_hashes(repo: Path = REPO) -> dict:
    """결과에 닿는 소스의 SHA — `pedca_sim/` 전부 + 이 러너가 부르는 실험 파일."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / f for f in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def _git(*args) -> str:
    # 앞 공백을 지우지 않는다 — `status --porcelain`의 첫 줄 " M 경로"가 "M 경로"가 되면 `line[3:]`이 파일명 첫 글자를 자른다(표시 버그,
    # 결정 99 적대적 검증 2026-11-09).
    return subprocess.run(("git", *args), cwd=REPO, check=True, capture_output=True).stdout.decode()


def sources_dirty() -> list[str]:
    """계획이 고정할 소스 중 커밋되지 않은 변경이 있는 파일(없으면 빈 목록)."""
    out = _git("status", "--porcelain", "--", "pedca_sim", *SOURCE_FILES)
    return [line[3:] for line in out.splitlines() if line.strip()]


def resolve(path) -> Path:
    """기록 경로 — 절대 경로는 그대로, 상대 경로는 저장소 뿌리 기준(다른 기계의 clone에서도 같은 상대 경로)."""
    p = Path(path)
    return p if p.is_absolute() else REPO / p


def rel(path) -> str:
    """저장소 안이면 상대 경로 문자열, 밖이면 절대 경로 문자열."""
    p = Path(path).resolve()
    try:
        return p.relative_to(REPO).as_posix()
    except ValueError:
        return str(p)


def plan_sha(plan) -> str:
    return cs.sha(cs.canonical(plan))


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError(f"이 러너의 계획이 아니다: {path}")
    return plan


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단(계획을 만든 커밋으로 돌아가거나 새 계획)")


# ======================================================================
# 학습 결과 확인과 스냅샷 (CPython + numpy — plan)
# ======================================================================
def check_training_config(cfg: dict, *, expect_rounds: int | None = EXPECTED_ROUNDS) -> None:
    """학습 config.json이 이 평가의 env·시나리오와 같은 설정으로 학습한 것인가. 아니면 ValueError(무엇이 다른지)."""
    bad = []
    for key, want in EXPECTED_TRAINING.items():
        if cfg.get(key) != want:
            bad.append(f"{key}={cfg.get(key)!r} (기대 {want!r})")
    s3 = cfg.get("s3train") or {}
    for key, want in EXPECTED_S3TRAIN.items():
        if s3.get(key) != want:
            bad.append(f"s3train.{key}={s3.get(key)!r} (기대 {want!r})")
    val = cfg.get("validation") or {}
    if val.get("episode_us") != EPISODE_US:
        bad.append(f"validation.episode_us={val.get('episode_us')!r} (기대 {EPISODE_US})")
    if set(val.get("seeds") or ()) & set(EVAL_SEEDS):
        bad.append(f"검증 seed {val.get('seeds')}가 평가 seed {list(EVAL_SEEDS)}와 겹친다(결정 61)")
    if expect_rounds is not None and cfg.get("rounds_requested") != expect_rounds:
        bad.append(f"rounds_requested={cfg.get('rounds_requested')!r} (기대 {expect_rounds} — 결정 94)")
    if cfg.get("algo") not in ALGOS:
        bad.append(f"algo={cfg.get('algo')!r}")
    if cfg.get("menu_name") not in OFF_MENU_NAMES:
        bad.append(f"menu_name={cfg.get('menu_name')!r} (기대 {' 또는 '.join(OFF_MENU_NAMES)} — 결정 83·135)")
    if bad:
        raise ValueError("학습 설정이 이 평가의 env·시나리오와 다르다(거부): " + "; ".join(bad))


def env_options_from_config(cfg: dict) -> dict:
    """학습 config → env 선택지 dict(`train_menu_rl.env_options_of`와 같은 규칙, 그 함수를 import하지 않고 다시 쓴다)."""
    obs_ms = cfg.get("obs_window_ms")
    return dict(obs_window_us=None if obs_ms is None else int(round(obs_ms * 1e3)), obs_v3=bool(cfg.get("obs_v3")),
                reward=cfg.get("reward", "v1"), worst_p95_queue_age=bool(cfg.get("worst_p95_queue_age")),
                active_pedca_capable=bool(cfg.get("active_pedca_capable")))


def _last_curve_round(path: Path) -> int | None:
    if not path.is_file():
        return None
    import csv

    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    return int(rows[-1]["round"]) if rows else None


def k15_menu_name(k15_dir) -> str:
    """K15 상한 결과 폴더 → RL 메뉴 이름(`OFF_MENU_BY_BASE`). 계획에 바탕 항목 집합(`s3.item_set`)이 없으면 13 µs 메뉴(결정 135 전
    계획·합성 시험 폴더). `plan.json`이 없으면 거부한다 — 폴더를 잘못 주었을 때 13 µs 메뉴로 조용히 넘어가지 않는다(적대적 검토 N5)."""
    path = k15_paths(k15_dir)["plan"]
    if not path.is_file():
        raise ValueError(f"K15 상한 계획이 없다: {path} — --k15에 K15(끔 판 S3 상한) 결과 폴더를 준다")
    plan = cs.read_json(path)
    base = (plan.get("s3") or {}).get("item_set", "menu_v2_be")
    if base not in OFF_MENU_BY_BASE:
        raise ValueError(f"K15 상한 계획의 바탕 항목 집합을 모른다: {base!r}")
    return OFF_MENU_BY_BASE[base]


def plan_menu_name(plan) -> str:
    """계획의 RL 메뉴 이름 — 키가 없으면 13 µs 메뉴(`v2-be-off`, 결정 135 전 계획). 계획에 메뉴 dict가 있으면 상수와 같아야 한다."""
    from pedca_sim.agent.menu import menu_by_name

    name = plan.get("menu_name", LEGACY_MENU_NAME)
    if name not in OFF_MENU_NAMES:
        raise ValueError(f"계획의 메뉴 이름 {name!r}는 {OFF_MENU_NAMES} 중 하나여야 한다")
    if "menu" in plan and plan["menu"] != json.loads(cs.canonical(menu_by_name(name).to_dict())):
        raise ValueError(f"계획의 메뉴 dict가 메뉴 상수 {name!r}와 다르다")
    return name


def plan_menu(plan):
    """계획의 RL 메뉴(`ActionMenu`)."""
    from pedca_sim.agent.menu import menu_by_name

    return menu_by_name(plan_menu_name(plan))


def menu_fields(menu_name: str) -> dict:
    """계획에 싣는 메뉴 표시 — 13 µs 메뉴는 싣지 않는다(옛 계획과 같은 바이트), 그 밖은 이름과 dict(결정 135 ①)."""
    from pedca_sim.agent.menu import menu_by_name

    if menu_name not in OFF_MENU_NAMES:
        raise ValueError(f"메뉴 이름 {menu_name!r}는 {OFF_MENU_NAMES} 중 하나여야 한다")
    if menu_name == LEGACY_MENU_NAME:
        return {}
    return dict(menu_name=menu_name, menu=json.loads(cs.canonical(menu_by_name(menu_name).to_dict())))


def policy_entry(checkpoint, *, name: str | None = None, config_path=None,
                 expect_rounds: int | None = EXPECTED_ROUNDS, menu_name: str | None = None) -> tuple[dict, dict]:
    """체크포인트 → (계획의 정책 항목, JSON 스냅샷). 학습 config·체크포인트의 메뉴·특징·활성 P-EDCA 기준·env가 다르면 거부.

    `menu_name`(계획을 만드는 쪽이 K15 상한 계획에서 읽은 메뉴, `k15_menu_name`)을 주면 학습 config의 `menu_name`이 그것이어야 한다.
    주지 않으면 config의 메뉴 이름(`OFF_MENU_NAMES` 안)을 쓴다. 체크포인트·config의 메뉴 dict는 그 이름의 메뉴 상수와 같아야 한다."""
    from pedca_sim.agent import load_menu_policy
    from pedca_sim.agent.menu import ActionMenu, menu_by_name
    from pedca_sim.agent.menu_pyforward import snapshot_to_json

    cp = Path(checkpoint)
    cfg_path = Path(config_path) if config_path else cp.parent / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    check_training_config(cfg, expect_rounds=expect_rounds)
    env = env_options_from_config(cfg)
    if env != EXPECTED_ENV:
        raise ValueError(f"{cfg_path}: 학습 env 선택지 {env} ≠ 평가 env {EXPECTED_ENV}")
    policy = load_menu_policy(cp, greedy=True, feature_set="v3", active_pedca="capable")
    if policy.algo != cfg["algo"]:
        raise ValueError(f"{cp}: 체크포인트 알고리즘 {policy.algo} ≠ config {cfg['algo']}")
    want_name = menu_name or cfg.get("menu_name")
    if want_name not in OFF_MENU_NAMES or cfg.get("menu_name") != want_name:
        raise ValueError(f"{cp}: 학습 메뉴 {cfg.get('menu_name')!r} ≠ 평가 메뉴 {want_name!r}(K15 상한 계획의 메뉴, 결정 135 ①)")
    want_menu = menu_by_name(want_name)
    if policy.menu != want_menu or ActionMenu.from_dict(cfg["menu"]) != want_menu:
        raise ValueError(f"{cp}: 메뉴가 K = {len(want_menu)}(`{want_name}`, 결정 83·135)가 아니다")
    last = _last_curve_round(cp.parent / "curve.csv")
    if expect_rounds is not None and last is not None and last != expect_rounds:
        raise ValueError(f"{cp}: 학습 곡선의 마지막 라운드 {last} ≠ {expect_rounds}(결정 94 — 마지막 정책이 아니다)")
    snap = json.loads(cs.canonical(snapshot_to_json(policy.snapshot())))
    name = name or f"{ALGO_LABEL[policy.algo]}-s{cfg['seed']}"
    entry = dict(name=name, algo=policy.algo, train_seed=cfg["seed"], checkpoint=rel(cp),
                 checkpoint_sha256=cs.file_sha(cp), config=rel(cfg_path), config_sha256=cs.file_sha(cfg_path),
                 rounds_requested=cfg.get("rounds_requested"), curve_last_round=last,
                 training_git_head=cfg.get("git_head"), feature_set=policy.feature_set,
                 active_pedca=policy.active_pedca, snapshot_file=f"policies/{name}.json",
                 snapshot_sha256=cs.sha(cs.canonical(snap)))
    if want_name != LEGACY_MENU_NAME:
        entry["menu_name"] = want_name
    return entry, snap


# ======================================================================
# S3 상한 기록 찾기 (관문 기준·rl_capture 분모) — 읽기만
# ======================================================================
def k15_paths(k15_dir) -> dict:
    d = resolve(k15_dir)
    return dict(plan=d / "plan.json", eval_plan=d / "main" / "eval_plan.json", items=d / "main" / "summary" / "items.csv",
                summary=d / "main" / "summary" / "summary.json", tasks=d / "main" / "tasks")


def k14_paths(k14_dir) -> dict:
    d = resolve(k14_dir)
    return dict(plan=d / "plan.json", tasks=d / "main" / "tasks", items=d / "main" / "summary" / "items.csv")


#: K15 평가 계획 `bindings`의 기록 출처(`source[0]`): `off` = K15 자기 기록, `s3` = K14 S3 기록, `beguard` = K15 계획이 고정한 BE 보호 판
#: (`s3_menu_v2_beguard`) 기록. 13 µs 사슬의 K15에는 `beguard` 출처가 없었다 — 표준 타이밍 재실행 5-3에서 처음 생겼다(5-2 보호 판에서
#: 일정이 바뀐 칸이 있어 보호 판 P1\* 일부를 5-2 기록으로 재사용).
BEGUARD_SOURCE = "beguard"
BEGUARD_EXPERIMENT = "s3_menu_v2_beguard"


def beguard_source(k15_dir) -> dict:
    """K15 계획이 고정한 BE 보호 판 결과 폴더를 찾아 확인한다(읽기만). 반환 dict(dir, tasks_dir, plan_sha, tasks={task_id: 작업}).

    K15 계획(`plan.json`의 `beguard`)은 보호 판의 실험 이름·계획 SHA·커밋만 싣고 경로는 싣지 않는다(`s3_menu_v2_off.py plan`의
    `--bg-plan`·`--bg-output`은 계획에 남지 않는다). 그래서 K15 폴더와 **같은 부모** 아래의 폴더 중 `plan.json`이 그 실험이고 계획 SHA가
    K15 계획의 것과 같은 폴더를 **하나** 찾는다(재실행 사슬은 5-1·5-2·5-3을 한 폴더에 두고, 개발 기계 HC1도 같은 상대 경로로 옮긴다).
    커밋·S3 계획 SHA(= K15 계획의 `s3.plan_sha`)도 같아야 한다. 없거나 둘 이상이면 ValueError — 5-2 폴더를 K15 폴더 옆에 하나만 둔다.
    기록 폴더는 `<폴더>/main/tasks`(5-x 관행 — `--bg-output <폴더>/main`)."""
    p15 = k15_paths(k15_dir)
    plan15 = cs.read_json(p15["plan"])
    want = plan15.get("beguard") or {}
    if want.get("experiment") != BEGUARD_EXPERIMENT or not cs.HEX64.fullmatch(str(want.get("plan_sha", ""))):
        raise ValueError(f"K15 계획 {p15['plan']}에 BE 보호 판 출처(beguard.experiment·plan_sha)가 없다 — "
                         f"'{BEGUARD_SOURCE}' 기록 출처를 풀 수 없다")
    parent = resolve(k15_dir).resolve().parent
    found = []
    for cand in sorted(parent.iterdir()):
        path = cand / PLAN_JSON
        if not cand.is_dir() or not path.is_file():
            continue
        raw = path.read_bytes()
        if f'"{BEGUARD_EXPERIMENT}"'.encode() not in raw:
            continue
        plan = json.loads(raw)
        if plan.get("experiment") == BEGUARD_EXPERIMENT and cs.plan_sha(plan) == want["plan_sha"]:
            found.append((cand, plan))
    if len(found) != 1:
        shown = [str(c) for c, _ in found]
        raise ValueError(f"K15 계획이 BE 보호 판 기록(계획 SHA {want['plan_sha'][:12]}…)을 재사용하는데 그 결과 폴더를 K15 폴더 옆"
                         f"({parent})에서 {'찾지 못했다' if not found else f'하나로 정하지 못했다 {shown}'} — 5-2 폴더를 K15 폴더와 같은 "
                         "부모 아래에 하나만 둔다")
    bg_dir, plan = found[0]
    if plan.get("git_commit") != want.get("git_commit"):
        raise ValueError(f"{bg_dir}: BE 보호 판 계획의 커밋 {plan.get('git_commit')} ≠ K15 계획이 적은 {want.get('git_commit')}")
    if (plan.get("s3") or {}).get("plan_sha") != (plan15.get("s3") or {}).get("plan_sha"):
        raise ValueError(f"{bg_dir}: BE 보호 판 계획의 S3 계획 SHA가 K15 계획의 S3(K14) 계획 SHA와 다르다")
    return dict(dir=bg_dir, tasks_dir=bg_dir / "main" / "tasks", plan_sha=want["plan_sha"],
                tasks={t["task_id"]: t for t in plan["tasks"]})


def beguard_entry(bgsrc: dict, source_id: str, binding: dict, task15: dict) -> dict:
    """K15 평가 칸(`binding`·K15 작업 `task15`)이 가리키는 BE 보호 판 작업 `source_id` → 기록 위치와 기록이 맞아야 할 계보.

    보호 판 계획의 작업이 그 칸의 축(판·정책·시나리오·seed·크기)과 일정이 같아야 한다. 반환의 `record_plan_sha`·`record_task`는
    `read_baseline_record`가 기록의 `plan_sha`·`task`와 정확히 맞댄다(보호 판 감사 `s3_menu_v2_beguard.audit`의 기록 확인과 같은 몫)."""
    bt = bgsrc["tasks"].get(source_id)
    if bt is None:
        raise ValueError(f"BE 보호 판 계획에 작업 {source_id}가 없다 ({task15['task_id']})")
    want = dict(stage=BEGUARD_SOURCE, variant=binding["variant"], policy=binding["policy"], scenario=task15["scenario"],
                seed=task15["seed"], payload=task15["payload"], schedule=list(binding["schedule"]))
    got = {k: bt.get(k) for k in want}
    if got != want:
        raise ValueError(f"BE 보호 판 작업 {source_id}의 축·일정 {got} ≠ K15 평가 칸 {task15['task_id']}의 것 {want}")
    return dict(path=bgsrc["tasks_dir"] / f"{source_id}.json", record_plan_sha=bgsrc["plan_sha"], record_task=bt)


def baseline_index(k15_dir, k14_dir) -> dict:
    """16000 B 평가 기록 위치. 반환 {(판 또는 None, 정책, 시나리오, seed): 기록 경로}.

    - P1\\*·P2(판 'original'·'beguard'): K15 평가 계획 `bindings`(실행 'run' = K15 기록, 'reuse' = 출처 기록 — `s3` = K14 S3 기록,
      `off` = K15 기록, `beguard` = K15 계획이 고정한 BE 보호 판 기록(`beguard_source` — K15 폴더 옆에서 계획 SHA로 찾는다)).
      K15 계획 작업의 축(크기·시나리오·seed·정책·판)으로 찾는다. `beguard` 칸은 `record_plan_sha`·`record_task`(기록 계보)를 더 싣는다.
    - P0·AGILE-HIGH·AGILE-LOW(판 None): K14 S3 계획의 평가 작업(K15 요약도 P0을 이 기록에서 가져왔다 — RESULTS-s3-k15 §5).
    """
    p15, p14 = k15_paths(k15_dir), k14_paths(k14_dir)
    plan15, ev15 = cs.read_json(p15["plan"]), cs.read_json(p15["eval_plan"])
    plan14 = cs.read_json(p14["plan"])
    tasks15 = {t["task_id"]: t for t in plan15["tasks"]}
    out = {}
    bgsrc = None
    for tid, b in ev15["bindings"].items():
        t = tasks15[tid]
        if t["payload"] != PAYLOAD:
            continue
        source, source_id = b["source"]
        extra = {}
        if source == "off":
            path = p15["tasks"] / f"{source_id}.json"
        elif source == "s3":
            path = p14["tasks"] / f"{source_id}.json"
        elif source == BEGUARD_SOURCE:
            bgsrc = bgsrc or beguard_source(k15_dir)
            extra = beguard_entry(bgsrc, source_id, b, t)
            path = extra.pop("path")
        else:
            raise ValueError(f"알 수 없는 기록 출처 {b['source']} ({tid})")
        key = (b["variant"], b["policy"], t["scenario"], t["seed"])
        if key in out:
            raise ValueError(f"평가 칸이 겹친다: {key}")
        out[key] = dict(path=path, schedule=list(b["schedule"]), task_id=tid, source=[source, source_id], **extra)
    for t in plan14["tasks"]:
        if t.get("stage") == "evaluation" and t["payload"] == PAYLOAD and t["policy"] in ("P0", "AGILE-HIGH", "AGILE-LOW"):
            out[(None, t["policy"], t["scenario"], t["seed"])] = dict(path=p14["tasks"] / f"{t['task_id']}.json",
                                                                      schedule=None, task_id=t["task_id"],
                                                                      source=["s3", t["task_id"]])
    return out


def read_baseline_record(entry: dict, *, variant, policy, scenario, seed) -> dict:
    """기록 하나를 읽고 축이 맞는지 확인한다(완료·SHA·크기·시나리오·seed·정책·일정)."""
    record = cs.read_json(entry["path"])
    result = record.get("result") or {}
    if record.get("status") != "complete" or record.get("result_sha") != cs.sha(cs.canonical(result)):
        raise ValueError(f"S3 기록이 완료·SHA 검증에 실패: {entry['path']}")
    # 시나리오는 작업 축으로 본다 — AGILE 기록의 결과 `scenario`는 스펙 이름("S3a-agile-high")이다.
    if (result.get("payload"), record.get("task", {}).get("scenario"), result.get("seed")) != (PAYLOAD, scenario, seed):
        raise ValueError(f"S3 기록의 축 불일치: {entry['path']}")
    want = policy if policy in ("P0", "AGILE-HIGH", "AGILE-LOW") else None
    if want is not None and record["task"]["policy"] != want:
        raise ValueError(f"S3 기록의 정책 불일치: {entry['path']}")
    if entry.get("schedule") is not None and result.get("schedule") != entry["schedule"]:
        raise ValueError(f"S3 기록의 일정이 평가 계획과 다르다: {entry['path']}")
    # BE 보호 판 출처(`beguard_entry`): 기록이 K15 계획이 고정한 보호 판 계획의 그 작업인가(계보).
    if "record_plan_sha" in entry and record.get("plan_sha") != entry["record_plan_sha"]:
        raise ValueError(f"BE 보호 판 기록의 계획 SHA가 K15 계획이 고정한 것과 다르다: {entry['path']}")
    if "record_task" in entry and record.get("task") != entry["record_task"]:
        raise ValueError(f"BE 보호 판 기록의 작업이 보호 판 계획의 작업과 다르다: {entry['path']}")
    return record


def gate_references(k15_dir, k14_dir) -> dict:
    """관문 기준 기록 둘 — P0(K14 S3) · BE 보호 판 P2(K15) S3a seed 19."""
    index = baseline_index(k15_dir, k14_dir)
    out = {}
    for key, policy, variant in (("P0", "P0", None), ("P2beguard", "P2", GATE_VARIANT)):
        entry = index[(variant, policy, GATE_SCENARIO, GATE_SEED)]
        record = read_baseline_record(entry, variant=variant, policy=policy, scenario=GATE_SCENARIO, seed=GATE_SEED)
        out[key] = dict(path=rel(entry["path"]), task_id=entry["task_id"], source=entry["source"],
                        result_sha=record["result_sha"], schedule=entry["schedule"],
                        window_us=record["result"]["window_us"])
    return out


# ======================================================================
# 작업 목록·계획
# ======================================================================
def _task(task_id, group, kind, policy, scenario, seed, **extra) -> dict:
    return dict(task_id=task_id, group=group, kind=kind, policy=policy, scenario=scenario, seed=seed, payload=PAYLOAD,
                episode_us=EPISODE_US, warmup_us=WARMUP_US, window_us=DECISION_US, **extra)


def enumerate_tasks(policies: list[dict], references: dict) -> list[dict]:
    """관문 2 + 평가(정책 × 시나리오 × 평가 seed)."""
    tasks = [
        _task("gate-P0-S3a-s19", "gate", "P0", "P0", GATE_SCENARIO, GATE_SEED, reference=references["P0"]),
        _task("gate-P2beguard-S3a-s19", "gate", "schedule", "P2-beguard", GATE_SCENARIO, GATE_SEED,
              schedule=references["P2beguard"]["schedule"], variant=GATE_VARIANT, reference=references["P2beguard"]),
    ]
    for p in policies:
        for scenario in SCENARIOS:
            for seed in EVAL_SEEDS:
                tasks.append(_task(f"eval-{p['name']}-{scenario}-s{seed}", "evaluation", "rl", p["name"], scenario, seed,
                                   algo=p["algo"], train_seed=p["train_seed"]))
    return tasks


def crosscheck_ids(policies: list[dict], tasks: list[dict]) -> list[str]:
    ids = []
    for algo, scenario, seed in CROSSCHECK_CELLS:
        cands = sorted((p for p in policies if p["algo"] == algo), key=lambda p: (p["train_seed"], p["name"]))
        if not cands:
            continue
        tid = f"eval-{cands[0]['name']}-{scenario}-s{seed}"
        if tid in {t["task_id"] for t in tasks}:
            ids.append(tid)
    return ids


def design() -> dict:
    return dict(
        decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
        scenario="S3a/S3b 16000 B spread (menu_rl_s3train.validation_scenario = s3_spread_measure.make_scenario, decision 32) "
                 "+ channel trace (cwds_screen._screen_build), 18 s, warm-up 1 s, phases [1,6)/[6,12)/[12,18) s",
        env=EXPECTED_ENV, decision_us=DECISION_US, eval_seeds=list(EVAL_SEEDS),
        policy="policy_from_snapshot(greedy=True, pure=True) on the checkpoint snapshot (JSON); no learning",
        kpi="harness phase KPI worst_vo_p95_us (same as S3 upper-bound records); BE success bytes = summarize_events "
            "model_success_bytes (STA+AP) per phase and [1, 18) s; group completion = s3_spread_measure._group_diagnostics",
        gate="P0 and K15 BE-guarded S3a P2 schedule at seed 19, schedule re-issued every 500 ms decision as menu actions; "
             "exact match with the S3 records on fingerprint, input SHA, 1 s-merged window samples SHA, phases, whole, "
             "group diagnostics, event summaries, trace digest, phase/episode KPI except decision-count keys",
        crosscheck=f"CPython workers re-run {len(CROSSCHECK_CELLS)} evaluation tasks (decision 78 — new path); results equal "
                   f"except floats within rel {CROSSCHECK_REL_TOL}",
    )


def plan_value(policies: list[dict], references: dict, *, k15_dir, k14_dir, git_commit, sources) -> dict:
    menu_name = k15_menu_name(k15_dir)
    for p in policies:
        if p.get("menu_name", LEGACY_MENU_NAME) != menu_name:
            raise ValueError(f"{p['name']}: 정책 메뉴 {p.get('menu_name', LEGACY_MENU_NAME)!r} ≠ K15 상한 메뉴 {menu_name!r}(결정 135 ①)")
    tasks = enumerate_tasks(policies, references)
    subsets = dict(gate=[t["task_id"] for t in tasks if t["group"] == "gate"],
                   evaluation=[t["task_id"] for t in tasks if t["group"] == "evaluation"],
                   **{"cpython-crosscheck": crosscheck_ids(policies, tasks)})
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources, design=design(),
                **menu_fields(menu_name),
                baselines=dict(k15=rel(resolve(k15_dir)), k14=rel(resolve(k14_dir))), references=references,
                policies=policies, tasks=tasks, subsets=subsets)


def _supersede(out: Path, names) -> Path | None:
    """옛 결과를 지우지 않고 `superseded/<시각>/`로 옮긴다."""
    present = [out / n for n in names if (out / n).exists()]
    if not present:
        return None
    dest = out / "superseded" / time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    dest.mkdir(parents=True, exist_ok=False)
    for p in present:
        shutil.move(str(p), str(dest / p.name))
    return dest


RESULT_ENTRIES = (PLAN_JSON, "policies", "tasks", "samples", "failures", COMPAT_JSON, CROSSCHECK_JSON, "status.json",
                  "summary")


def create_plan(out, checkpoints, *, k15_dir, k14_dir, names=None, overwrite=False, dry_run=False,
                require_clean=True, expect_rounds: int | None = EXPECTED_ROUNDS) -> dict:
    """계획을 만든다(CPython + numpy). 같은 계획이 이미 있으면 그대로 통과, 다른 계획이 있으면 `overwrite` 없이는 거부."""
    out = Path(out)
    if names is not None and len(names) != len(checkpoints):
        raise ValueError(f"--names {len(names)}개 ≠ --checkpoint {len(checkpoints)}개")
    if require_clean and not dry_run:
        dirty = sources_dirty()
        if dirty:
            raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")
    entries, snaps = [], {}
    menu_name = k15_menu_name(k15_dir)
    for i, cp in enumerate(checkpoints):
        entry, snap = policy_entry(cp, name=None if names is None else names[i], expect_rounds=expect_rounds,
                                   menu_name=menu_name)
        if entry["name"] in snaps:
            raise ValueError(f"정책 이름이 겹친다: {entry['name']}")
        entries.append(entry)
        snaps[entry["name"]] = snap
    seeds = {}
    for e in entries:
        seeds.setdefault(e["algo"], []).append(e["train_seed"])
    for algo, ss in seeds.items():
        if len(set(ss)) != len(ss):
            raise ValueError(f"{algo}: 같은 학습 seed의 정책이 둘 이상이다 {ss}")
    references = gate_references(k15_dir, k14_dir)
    plan = plan_value(entries, references, k15_dir=k15_dir, k14_dir=k14_dir,
                      git_commit=cs.git_head_or_none(), sources=source_hashes())
    if dry_run:
        return plan
    existing = out / PLAN_JSON
    if existing.exists():
        if cs.read_json(existing) == json.loads(cs.canonical(plan)):
            return plan
        if not overwrite:
            raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(옛 결과를 옮기려면 --overwrite)")
        moved = _supersede(out, RESULT_ENTRIES)
        print(json.dumps(dict(superseded=str(moved)), ensure_ascii=False), flush=True)
    for name, snap in snaps.items():
        cs.immutable_json(out / "policies" / f"{name}.json", snap)
    cs.immutable_json(existing, plan)
    return plan


def estimate_s(n_tasks: int, workers: int, interp: str = "pypy") -> float:
    """예상 벽시계(s) — 실행 하나 = 18 s × 시뮬레이션 1 s당 비용, 워커 수만큼 동시."""
    per = EPISODE_US / 1e6 * COST_S_PER_SIM_S[interp]
    return math.ceil(n_tasks / max(workers, 1)) * per


def plan_text(plan, workers=10) -> str:
    sub = plan["subsets"]
    lines = [f"계획 {EXPERIMENT}: 정책 {len(plan['policies'])}개, 작업 {len(plan['tasks'])}개 "
             f"(관문 {len(sub['gate'])}, 평가 {len(sub['evaluation'])}, CPython 교차 확인 {len(sub['cpython-crosscheck'])})"]
    for p in plan["policies"]:
        lines.append(f"  {p['name']}: {p['algo']} 학습 seed {p['train_seed']} — {p['checkpoint']} "
                     f"(sha {p['checkpoint_sha256'][:12]}, {p['rounds_requested']}라운드)")
    for k, r in plan["references"].items():
        lines.append(f"  관문 기준 {k}: {r['path']} ({r['task_id']}, 창 {r['window_us'] / 1e6:g} s"
                     + (f", 일정 {r['schedule']}" if r["schedule"] else "") + ")")
    lines.append(f"  예상(PyPy {workers} 워커): 관문 {estimate_s(len(sub['gate']), workers) / 60:.0f}분, "
                 f"평가 {estimate_s(len(sub['evaluation']), workers) / 60:.0f}분, "
                 f"CPython 교차 확인 {estimate_s(len(sub['cpython-crosscheck']), workers, 'cpython') / 60:.0f}분(동시 실행)")
    return "\n".join(lines)


# ======================================================================
# 결정 99 — 늦게 따라가는 오라클(P2-지연) 계획 (별도 계획 파일·별도 출력 폴더)
# ======================================================================
#: 결정 99: K = 15 P2와 같은 항목, 구간 경계에서 바꾸는 시각만 d 늦춘다. d = 0.5 s·1.0 s.
LAG_DECISIONS = ["99"]
LAG_CONTEXT_DECISIONS = ["28", "32", "38", "55", "74", "83", "97", "98"]
LAG_US = (500_000, 1_000_000)
#: 결정 98: BE 보호 판(주)·원래 판(보조) 둘 다.
LAG_VARIANTS = ("beguard", "original")
LAG_SUBSET = "lagged"
PLAN_KIND_LAGGED = "lagged-oracle"
#: d = 0 일관성 관문 — 관문 P2와 같은 실행(BE 보호 판 S3a seed 19, 기준 K15 `off-060`). 정책 이름도 관문 P2와 같게 두어
#: 결과가 task 밖에서 본 평가 관문 기록과 바이트 동일해야 한다(`rl_lag_capture`가 확인).
LAG_GATE_ID = "gate-P2lag0-beguard-S3a-s19"
LAG_GATE_POLICY = "P2-beguard"
#: 본 평가 계획의 관문 P2 작업 id(d = 0 바이트 동등성의 맞상대).
EVAL_GATE_P2_ID = "gate-P2beguard-S3a-s19"


def lag_task_id(variant: str, lag_us: int, scenario: str, seed: int) -> str:
    return f"lag-{variant}-d{lag_us // 1000}ms-{scenario}-s{seed}"


def lagged_references(k15_dir, k14_dir) -> dict:
    """K15 P2 기록(판 × 시나리오 × seed) → {"records": {"판|시나리오|seed": 기록 정보}, "applicable": {"판|시나리오": bool}}.

    적용 여부 = 그 판·시나리오의 P2 일정이 구간 사이에 바뀌는가(바뀌지 않으면 늦춰도 같다 — S3b의 P2는 전 구간 끔). seed마다 판정이
    갈리면 거부한다(K15 일정은 판·시나리오마다 하나 — RESULTS-s3-k15 §3)."""
    index = baseline_index(k15_dir, k14_dir)
    records, applicable = {}, {}
    for variant in LAG_VARIANTS:
        for scenario in SCENARIOS:
            changes = set()
            for seed in EVAL_SEEDS:
                entry = index[(variant, "P2", scenario, seed)]
                record = read_baseline_record(entry, variant=variant, policy="P2", scenario=scenario, seed=seed)
                sched = list(entry["schedule"])
                if len(sched) != len(PHASE_COMPOSITIONS[scenario]):
                    raise ValueError(f"P2 일정 길이가 구간 수와 다르다: {variant} {scenario} {seed}")
                changes.add(len(set(sched)) > 1)
                records[f"{variant}|{scenario}|{seed}"] = dict(
                    path=rel(entry["path"]), task_id=entry["task_id"], source=entry["source"],
                    result_sha=record["result_sha"], schedule=sched, window_us=record["result"]["window_us"])
            if len(changes) != 1:
                raise ValueError(f"{variant} {scenario}: seed마다 P2 일정의 바뀜 여부가 다르다")
            applicable[f"{variant}|{scenario}"] = changes.pop()
    return dict(records=records, applicable=applicable)


def enumerate_lagged_tasks(refs: dict) -> list[dict]:
    """d = 0 일관성 관문 1 + P2-지연(적용되는 판·시나리오 × d 2 × 평가 seed 5)."""
    g = refs["records"][f"beguard|{GATE_SCENARIO}|{GATE_SEED}"]
    gate_ref = {k: g[k] for k in ("path", "task_id", "source", "result_sha", "schedule", "window_us")}
    tasks = [_task(LAG_GATE_ID, "gate", "schedule", LAG_GATE_POLICY, GATE_SCENARIO, GATE_SEED, schedule=list(g["schedule"]),
                   variant="beguard", lag_us=0, reference=gate_ref)]
    for variant in LAG_VARIANTS:
        for scenario in SCENARIOS:
            if not refs["applicable"][f"{variant}|{scenario}"]:
                continue
            for lag in LAG_US:
                for seed in EVAL_SEEDS:
                    r = refs["records"][f"{variant}|{scenario}|{seed}"]
                    tasks.append(_task(lag_task_id(variant, lag, scenario, seed), LAG_SUBSET, "schedule", f"P2lag-{variant}",
                                       scenario, seed, schedule=list(r["schedule"]), variant=variant, lag_us=lag,
                                       p2_record=dict(path=r["path"], task_id=r["task_id"], result_sha=r["result_sha"])))
    return tasks


def lagged_design(refs: dict) -> dict:
    na = [dict(variant=k.split("|")[0], scenario=k.split("|")[1],
               reason="K15 P2 schedule is the same item in every phase (OFF) - lagging the switch time changes nothing")
          for k, ok in sorted(refs["applicable"].items()) if not ok]
    return dict(
        decisions=LAG_DECISIONS, context_decisions=LAG_CONTEXT_DECISIONS,
        oracle="P2-lag d: same items as the K15 P2 schedule of the same variant/scenario/seed; item at decision time t = "
               "P2 item of the phase containing t - d (first phase if t - d < 0); re-issued every 500 ms decision as menu "
               "actions (same MenuSchedulePolicy path as the RL-evaluation gate P2, warm-up window [0, 1 s) undecided)",
        lags_us=list(LAG_US), variants=list(LAG_VARIANTS), eval_seeds=list(EVAL_SEEDS),
        scenario=design()["scenario"], env=EXPECTED_ENV, decision_us=DECISION_US,
        gate="d = 0 run (BE-guarded S3a seed 19, policy name as the RL-evaluation gate P2) exact match with K15 off-060 "
             "(compat rule of the RL evaluation); rl_lag_capture also requires byte identity (result minus task, window "
             "samples) with the RL-evaluation gate record gate-P2beguard-S3a-s19",
        not_applicable=na,
        caveat="forced delay of the switch time of the same schedule; not an upper bound for every reactive policy "
               "(sign and order not guaranteed: half-window samples, carry-over, p95 non-linearity)")


def lagged_plan_value(refs: dict, *, k15_dir, k14_dir, git_commit, sources) -> dict:
    tasks = enumerate_lagged_tasks(refs)
    subsets = {"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
               LAG_SUBSET: [t["task_id"] for t in tasks if t["group"] == LAG_SUBSET], "cpython-crosscheck": []}
    design_ = lagged_design(refs)
    return dict(format=FORMAT, experiment=EXPERIMENT, plan_kind=PLAN_KIND_LAGGED, git_commit=git_commit,
                source_sha=sources, design=design_, **menu_fields(k15_menu_name(k15_dir)),
                baselines=dict(k15=rel(resolve(k15_dir)), k14=rel(resolve(k14_dir))),
                references=dict(P2beguard=tasks[0]["reference"]), p2_records=refs["records"],
                applicable=refs["applicable"], not_applicable=design_["not_applicable"], policies=[], tasks=tasks,
                subsets=subsets)


def create_lagged_plan(out, *, k15_dir, k14_dir, overwrite=False, dry_run=False, require_clean=True) -> dict:
    """결정 99 계획을 만든다(새 출력 폴더 — 본 평가 계획·기록은 건드리지 않는다). 같은 계획이면 통과, 다른 계획이면 거부."""
    out = Path(out)
    if require_clean and not dry_run:
        dirty = sources_dirty()
        if dirty:
            raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")
    refs = lagged_references(k15_dir, k14_dir)
    plan = lagged_plan_value(refs, k15_dir=k15_dir, k14_dir=k14_dir, git_commit=cs.git_head_or_none(),
                             sources=source_hashes())
    if dry_run:
        return plan
    existing = out / PLAN_JSON
    if existing.exists():
        old = cs.read_json(existing)
        if old == json.loads(cs.canonical(plan)):
            return plan
        if old.get("plan_kind") != PLAN_KIND_LAGGED:
            # 본 평가(또는 다른 러너) 폴더를 --overwrite로 옮겨 버리지 않는다 — P2-지연은 늘 새 폴더에(결정 99 적대적 검증).
            raise ValueError(f"{out}에 P2-지연이 아닌 계획이 있다 — --overwrite로도 옮기지 않는다(새 출력 폴더를 쓴다)")
        if not overwrite:
            raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(옛 결과를 옮기려면 --overwrite)")
        moved = _supersede(out, RESULT_ENTRIES)
        print(json.dumps(dict(superseded=str(moved)), ensure_ascii=False), flush=True)
    cs.immutable_json(existing, plan)
    return plan


def lagged_plan_text(plan, workers=10) -> str:
    sub = plan["subsets"]
    lines = [f"계획 {EXPERIMENT} / {PLAN_KIND_LAGGED}(결정 99): 작업 {len(plan['tasks'])}개 "
             f"(d = 0 관문 {len(sub['gate'])}, P2-지연 {len(sub[LAG_SUBSET])})"]
    for k, ok in sorted(plan["applicable"].items()):
        sched = plan["p2_records"][f"{k}|{EVAL_SEEDS[0]}"]["schedule"]
        lines.append(f"  {k}: {'적용' if ok else '해당 없음(일정이 바뀌지 않음)'} — P2 일정 {sched}")
    r = plan["references"]["P2beguard"]
    lines.append(f"  d = 0 관문 기준: {r['path']} ({r['task_id']})")
    lines.append(f"  예상(PyPy {workers} 워커): 관문 {estimate_s(len(sub['gate']), workers) / 60:.0f}분, "
                 f"P2-지연 {estimate_s(len(sub[LAG_SUBSET]), workers) / 60:.0f}분")
    return "\n".join(lines)


# ======================================================================
# 결정 106 — 규칙 기준선(P-rule) 계획 (별도 계획 파일·별도 출력 폴더)
# ======================================================================
RULE_DECISIONS = ["106"]
RULE_CONTEXT_DECISIONS = ["22", "28", "32", "38", "47", "55", "73", "74", "83", "97", "98", "99"]
#: 결정 106: 활성 P-EDCA 지원 STA 수가 이 값 **이상**이면 끔. S3 조성의 VO 수 4·12의 가운데 — S3에서 활성 지원 수는 4 또는 12뿐이라
#: (4, 12] 안 어느 값이든 행동이 같다(조정하는 파라미터가 아님).
RULE_THRESHOLD = 8
#: 결정 106: 끔 항목 = K = 15 메뉴의 끔(`nopedca_be3` — 두 판 모두 VO12 조성의 K = 15 P2 항목).
RULE_OFF_LABEL = "nopedca_be3"
#: 결정 98: BE 보호 판(주)·원래 판(보조) 둘 다.
RULE_VARIANTS = ("beguard", "original")
#: 결정 106 문구의 VO4·BE12 조성 P2 항목(메뉴 이름) — **13 µs 메뉴(K = 15) 기록에만** 쓴다. 계획은 이 값을 쓰지 않고 K15 P2 기록의
#: 일정에서 읽는다 — 읽은 값이 이것과 다르면 거부한다(선택 seed 1–3으로 고른 항목, RESULTS-s3-k15 §2·§3). 메뉴 v3(K = 13, 결정 135 ②)
#: 기록에는 기대 이름이 없다 — 규칙의 모양만 지키고 항목은 기록에서 다시 읽는다(`rule_references`).
RULE_EXPECTED_ON_ITEM = {"beguard": "M6-be5", "original": "M2-be5"}
#: 결정 135 ②(결정 111과 같은 읽기): 낮은 수 항목 = VO4·BE12 조성의 P2 항목, 높은 수 항목 = VO12 두 조성의 P2 항목(다르면 VO12·BE12의 것).
RULE_LOW_COMPOSITION = "vo4_be12"
RULE_HIGH_COMPOSITION = "vo12_be12"
RULE_OTHER_HIGH_COMPOSITION = "vo12_be0"
#: 규칙이 읽는 관측 키(결정 83 ② 활성 P-EDCA 지원 기준 — `EXPECTED_ENV["active_pedca_capable"]`).
RULE_COUNT_KEY = "num_active_pedca"
RULE_SUBSET = "rule"
PLAN_KIND_RULE = "rule-baseline"
#: 결정 106 비고의 예상(검토에서 확인한 활성 수 시각 — 4 → 12 경계 뒤 6.5 s 결정에 12, 12 → 4 경계 뒤 13.0 s 결정에 4): S3a에서
#: 끔 = [6.5 s, 13.0 s) 결정. 보고용 대조만 한다(요약이 거부하지 않는다).
RULE_PREDICTED_OFF_US = (6_500_000, 13_000_000)
#: 에피소드당 결정 수 — warm-up 창 [0, 1 s) 뒤 500 ms마다(1.0–17.5 s).
DECISIONS_PER_EPISODE = (EPISODE_US - OBS_WINDOW_US) // DECISION_US


def rule_choice(count, on_label: str, off_label: str = RULE_OFF_LABEL, threshold: int = RULE_THRESHOLD) -> str:
    """결정 106 규칙 — 활성 P-EDCA 지원 STA 수 `count`가 `threshold` 이상이면 `off_label`, 아니면 `on_label`. 정수가 아니면 ValueError."""
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError(f"규칙 기준선: 활성 P-EDCA 수가 정수가 아니다 ({count!r})")
    return off_label if count >= threshold else on_label


def rule_task_id(variant: str, scenario: str, seed: int) -> str:
    return f"rule-{variant}-{scenario}-s{seed}"


def is_decision106_rule(rule: dict, menu) -> bool:
    """결정 106 모양(낮은 수 = 끔이 아닌 항목, 높은 수 = 끔)인가 — 그러면 `MenuRulePolicy`, 아니면 `RuleItemsPolicy`."""
    off = {menu.labels[i] for i in menu.off_indices}
    return rule["off_label"] in off and rule["on_label"] not in off


def rule_spec_of(plan, variant: str) -> dict:
    """계획의 판 규칙(작업 dict의 `rule`과 같은 모양). 결정 135 ② 계획은 높은 수 항목(`rule_high_items`)을 싣고, 옛 계획은 끔."""
    high = (plan.get("rule_high_items") or {}).get(variant, RULE_OFF_LABEL)
    return dict(count=RULE_COUNT_KEY, threshold=RULE_THRESHOLD, on_label=plan["rule_items"][variant], off_label=high)


def rule_items_from_schedules(schedules: dict, menu) -> dict:
    """결정 135 ② — 판마다 {시나리오: P2 일정 목록} → 규칙 항목(결정 111과 같은 읽기). 반환 dict(on_label, off_label, fixed_item,
    vo12_items, vo12_items_differ). 한 조성의 P2 항목이 일정마다 다르거나 메뉴에 없는 표기면 거부한다(자료 모순 — 결정 대기)."""
    by_comp = {}
    for scenario, scheds in schedules.items():
        for sched in scheds:
            if len(sched) != len(PHASE_COMPOSITIONS[scenario]):
                raise ValueError(f"{scenario}: P2 일정 길이 {len(sched)} ≠ 구간 수")
            for comp, label in zip(PHASE_COMPOSITIONS[scenario], sched):
                by_comp.setdefault(comp, set()).add(label)
    items = {}
    for comp in (RULE_LOW_COMPOSITION, RULE_HIGH_COMPOSITION, RULE_OTHER_HIGH_COMPOSITION):
        got = by_comp.get(comp, set())
        if len(got) != 1:
            raise ValueError(f"P2 일정에서 조성 {comp}의 항목이 하나가 아니다 {sorted(got)} — 결정 135 ②가 다루지 않는 경우(결정 대기)")
        (items[comp],) = got
        if items[comp] not in menu.labels:
            raise ValueError(f"P2 일정의 조성 {comp} 항목 {items[comp]!r}가 K = {len(menu)} 메뉴에 없다 — 메뉴와 K15 기록이 "
                             "다르다")
    low, high, other = items[RULE_LOW_COMPOSITION], items[RULE_HIGH_COMPOSITION], items[RULE_OTHER_HIGH_COMPOSITION]
    return dict(on_label=low, off_label=high, fixed_item=low == high,
                vo12_items={RULE_HIGH_COMPOSITION: high, RULE_OTHER_HIGH_COMPOSITION: other}, vo12_items_differ=high != other)


def rule_references(k15_dir, k14_dir) -> dict:
    """K15 P2 기록(판 × 시나리오 × seed — 결정 99 계획과 같은 읽기 `lagged_references`) → {"records": …, "items": {판: 켬 항목 표기}}.

    **13 µs 메뉴(K = 15, `v2-be-off`)**: 조성별로 P2 항목을 모은다: VO4·BE12 조성은 판마다 끔이 아닌 항목 **하나**(S3a 일정의 첫 원소),
    VO12 조성(`vo12_be12`·`vo12_be0`)은 전부 끔이어야 한다. 읽은 켬 항목의 메뉴 이름이 결정 106 문구(`RULE_EXPECTED_ON_ITEM`)와 다르거나,
    끔 표기가 메뉴의 유일한 끔 항목이 아니면 거부한다.

    **메뉴 v3(K = 13, `v3-be-off` — 결정 135 ②)**: 규칙의 모양(활성 수 ≥ 8 → 높은 수 항목, 아니면 낮은 수 항목)은 지키고 항목은 기록에서
    다시 읽는다(`rule_items_from_schedules`): 낮은 수 = VO4·BE12 조성의 P2 항목(끔이어도 그대로), 높은 수 = VO12 두 조성의 P2 항목(다르면
    결정 111처럼 VO12·BE12의 것). 기대 이름 대조는 하지 않는다. 두 항목이 같으면 규칙은 고정 항목 하나 — 거부하지 않고 `fixed_item`으로
    표시한다("규칙 = 고정 항목"). 반환에 `high_items`·`fixed_item`·`vo12_items`·`menu_name`이 더해진다."""
    from pedca_sim.agent.menu import menu_by_name

    menu_name = k15_menu_name(k15_dir)
    menu = menu_by_name(menu_name)
    if len(menu.off_indices) != 1 or menu.labels[menu.off_indices[0]] != RULE_OFF_LABEL:
        raise ValueError(f"K = {len(menu)} 메뉴의 끔 항목이 {RULE_OFF_LABEL!r} 하나가 아니다")
    if tuple(LAG_VARIANTS) != tuple(RULE_VARIANTS):
        raise ValueError("규칙 기준선의 판이 결정 99 읽기와 다르다")
    refs = lagged_references(k15_dir, k14_dir)
    if menu_name != LEGACY_MENU_NAME:
        out = dict(records=refs["records"], items={}, high_items={}, fixed_item={}, vo12_items={}, menu_name=menu_name)
        for variant in RULE_VARIANTS:
            scheds = {sc: [refs["records"][f"{variant}|{sc}|{seed}"]["schedule"] for seed in EVAL_SEEDS] for sc in SCENARIOS}
            try:
                r = rule_items_from_schedules(scheds, menu)
            except ValueError as exc:
                raise ValueError(f"{variant}: {exc}") from None
            for seed in EVAL_SEEDS:  # S3a 일정의 첫 원소가 낮은 수 항목이다(첫 구간 = VO4·BE12)
                if refs["records"][f"{variant}|S3a|{seed}"]["schedule"][0] != r["on_label"]:
                    raise ValueError(f"{variant}: S3a P2 일정의 첫 원소가 VO4 항목이 아니다 (seed {seed})")
            out["items"][variant], out["high_items"][variant] = r["on_label"], r["off_label"]
            out["fixed_item"][variant], out["vo12_items"][variant] = r["fixed_item"], r["vo12_items"]
        return out
    items = {}
    for variant in RULE_VARIANTS:
        by_comp = {}
        for scenario in SCENARIOS:
            for seed in EVAL_SEEDS:
                sched = refs["records"][f"{variant}|{scenario}|{seed}"]["schedule"]
                for comp, label in zip(PHASE_COMPOSITIONS[scenario], sched):
                    by_comp.setdefault(comp, set()).add(label)
        on = by_comp.get("vo4_be12", set())
        if len(on) != 1 or RULE_OFF_LABEL in on:
            raise ValueError(f"{variant}: VO4·BE12 조성의 K15 P2 항목이 끔이 아닌 하나가 아니다 {sorted(on)}")
        for comp, labels in by_comp.items():
            if comp.startswith("vo12") and labels != {RULE_OFF_LABEL}:
                raise ValueError(f"{variant}: VO12 조성 {comp}의 K15 P2 항목이 끔이 아니다 {sorted(labels)}")
        (label,) = on
        name = menu.names[menu.labels.index(label)]
        if name != RULE_EXPECTED_ON_ITEM[variant]:
            raise ValueError(f"{variant}: K15 P2 VO4 항목 {name}({label}) ≠ 결정 106 문구 {RULE_EXPECTED_ON_ITEM[variant]}")
        for seed in EVAL_SEEDS:  # S3a 일정의 첫 원소가 그 항목이다
            if refs["records"][f"{variant}|S3a|{seed}"]["schedule"][0] != label:
                raise ValueError(f"{variant}: S3a P2 일정의 첫 원소가 VO4 항목이 아니다 (seed {seed})")
        items[variant] = label
    return dict(records=refs["records"], items=items)


def enumerate_rule_tasks(gate_refs: dict, refs: dict) -> list[dict]:
    """관문 2(본 평가 관문과 같은 작업 dict — P0·BE 보호 판 P2, seed 19) + 규칙(판 × 시나리오 × 평가 seed). 높은 수 항목 = 끔(결정 106)
    또는 기록에서 다시 읽은 항목(결정 135 ②, `refs["high_items"]`)."""
    tasks = enumerate_tasks([], gate_refs)
    high_items = refs.get("high_items") or {}
    for variant in RULE_VARIANTS:
        for scenario in SCENARIOS:
            for seed in EVAL_SEEDS:
                r = refs["records"][f"{variant}|{scenario}|{seed}"]
                tasks.append(_task(rule_task_id(variant, scenario, seed), RULE_SUBSET, "rule", f"P-rule-{variant}",
                                   scenario, seed, variant=variant,
                                   rule=dict(count=RULE_COUNT_KEY, threshold=RULE_THRESHOLD,
                                             on_label=refs["items"][variant],
                                             off_label=high_items.get(variant, RULE_OFF_LABEL)),
                                   p2_record=dict(path=r["path"], task_id=r["task_id"], result_sha=r["result_sha"],
                                                  schedule=list(r["schedule"]))))
    return tasks


def rule_design(refs: dict) -> dict:
    """규칙 계획의 설계. 13 µs 메뉴 계획은 결정 135 전과 같은 값, 메뉴 v3 계획은 결정 135 ②의 읽기를 더한다."""
    if "high_items" not in refs:
        return _rule_design_legacy(refs)
    return dict(
        decisions=RULE_DECISIONS + ["135"], context_decisions=RULE_CONTEXT_DECISIONS + ["111"],
        rule=f"at every 500 ms decision: obs.{RULE_COUNT_KEY} (active P-EDCA capable STAs in the previous 1 s window, "
             f"decision 83 (2)) >= {RULE_THRESHOLD} -> the high-count item, else the low-count item; decision 135 (2): the "
             "decision-106 shape is kept and the items are re-read from the K13 P2 schedules of the variant: low = the "
             "VO4-BE12 composition item (OFF allowed), high = the VO12 compositions' item (the VO12-BE12 item if VO12-BE12 "
             "and VO12-BE0 differ, as decision 111); no expected names; a rule whose two items are equal is still run and "
             "labelled 'rule = fixed item'",
        items=dict(refs["items"]), high_items=dict(refs["high_items"]), fixed_item=dict(refs["fixed_item"]),
        vo12_items={v: dict(x) for v, x in refs["vo12_items"].items()}, menu_name=refs["menu_name"],
        threshold=RULE_THRESHOLD, menu_off_label=RULE_OFF_LABEL, variants=list(RULE_VARIANTS),
        eval_seeds=list(EVAL_SEEDS), scenario=design()["scenario"], env=EXPECTED_ENV, decision_us=DECISION_US,
        path="MenuRulePolicy (decision-106 shape: high item = OFF, low item not OFF) or RuleItemsPolicy (other shapes, "
             "same rule_choice) via policy_spec (same PolicySpec defaults as the gate P2 schedule and RL: enforce standard "
             "actions, no learning); measure records the count used at every decision (decision row key active_pedca) "
             "and rejects any decision whose item differs from rule(count)",
        gate="P0 and K13 BE-guarded S3a P2 schedule at seed 19 (same task dicts as the RL-evaluation gate); compat with "
             "the S3 records as in the RL evaluation",
        predicted_high_item_us=list(RULE_PREDICTED_OFF_US),
        predicted="S3a decisions in [6.5 s, 13.0 s) take the high-count item, all others the low-count item (decision-106 "
                  "note on the active-count timing; the high-count item is OFF only when high_items says so; report only)",
        statistics="rl_rule_capture.py (decision 97 structure; no verdict)")


def _rule_design_legacy(refs: dict) -> dict:
    return dict(
        decisions=RULE_DECISIONS, context_decisions=RULE_CONTEXT_DECISIONS,
        rule=f"at every 500 ms decision: obs.{RULE_COUNT_KEY} (active P-EDCA capable STAs in the previous 1 s window, "
             f"decision 83 (2)) >= {RULE_THRESHOLD} -> {RULE_OFF_LABEL} (OFF), else the K15 P2 item of the VO4-BE12 "
             "composition of the variant (read from the K15 P2 schedules; VO12 compositions must be OFF)",
        items=dict(refs["items"]), threshold=RULE_THRESHOLD, off_label=RULE_OFF_LABEL, variants=list(RULE_VARIANTS),
        eval_seeds=list(EVAL_SEEDS), scenario=design()["scenario"], env=EXPECTED_ENV, decision_us=DECISION_US,
        path="MenuRulePolicy via policy_spec (same PolicySpec defaults as the gate P2 schedule and RL: enforce standard "
             "actions, no learning); measure records the count used at every decision (decision row key active_pedca) "
             "and rejects any decision whose item differs from rule(count)",
        gate="P0 and K15 BE-guarded S3a P2 schedule at seed 19 (same task dicts as the RL-evaluation gate); compat with "
             "the S3 records as in the RL evaluation",
        predicted_off_us=list(RULE_PREDICTED_OFF_US),
        statistics="rl_rule_capture.py (decision 97 structure; no verdict)")


def rule_plan_value(gate_refs: dict, refs: dict, *, k15_dir, k14_dir, git_commit, sources) -> dict:
    tasks = enumerate_rule_tasks(gate_refs, refs)
    subsets = {"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
               RULE_SUBSET: [t["task_id"] for t in tasks if t["group"] == RULE_SUBSET], "cpython-crosscheck": []}
    extra = {} if "high_items" not in refs else dict(rule_high_items=dict(refs["high_items"]),
                                                       rule_fixed_item=dict(refs["fixed_item"]))
    return dict(format=FORMAT, experiment=EXPERIMENT, plan_kind=PLAN_KIND_RULE, git_commit=git_commit, source_sha=sources,
                design=rule_design(refs), **menu_fields(k15_menu_name(k15_dir)),
                baselines=dict(k15=rel(resolve(k15_dir)), k14=rel(resolve(k14_dir))),
                references=gate_refs, p2_records=refs["records"], rule_items=dict(refs["items"]), **extra, policies=[],
                tasks=tasks, subsets=subsets)


def create_rule_plan(out, *, k15_dir, k14_dir, overwrite=False, dry_run=False, require_clean=True) -> dict:
    """결정 106 계획을 만든다(새 출력 폴더 — 본 평가·P2-지연 계획과 기록은 건드리지 않는다). 같은 계획이면 통과, 다른 계획이면 거부."""
    out = Path(out)
    if require_clean and not dry_run:
        dirty = sources_dirty()
        if dirty:
            raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")
    refs = rule_references(k15_dir, k14_dir)
    gate_refs = gate_references(k15_dir, k14_dir)
    plan = rule_plan_value(gate_refs, refs, k15_dir=k15_dir, k14_dir=k14_dir, git_commit=cs.git_head_or_none(),
                           sources=source_hashes())
    if dry_run:
        return plan
    existing = out / PLAN_JSON
    if existing.exists():
        old = cs.read_json(existing)
        if old == json.loads(cs.canonical(plan)):
            return plan
        if old.get("plan_kind") != PLAN_KIND_RULE:
            # 본 평가·P2-지연 폴더를 --overwrite로 옮겨 버리지 않는다 — 규칙 기준선은 늘 새 폴더에(결정 99 적대적 검증과 같은 보호).
            raise ValueError(f"{out}에 규칙 기준선이 아닌 계획이 있다 — --overwrite로도 옮기지 않는다(새 출력 폴더를 쓴다)")
        if not overwrite:
            raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(옛 결과를 옮기려면 --overwrite)")
        moved = _supersede(out, RESULT_ENTRIES)
        print(json.dumps(dict(superseded=str(moved)), ensure_ascii=False), flush=True)
    cs.immutable_json(existing, plan)
    return plan


def rule_plan_text(plan, workers=10) -> str:
    menu = plan_menu(plan)
    sub = plan["subsets"]
    lines = [f"계획 {EXPERIMENT} / {PLAN_KIND_RULE}(결정 106): 작업 {len(plan['tasks'])}개 "
             f"(관문 {len(sub['gate'])}, 규칙 {len(sub[RULE_SUBSET])}) — 메뉴 {plan_menu_name(plan)}(K = {len(menu)})"]
    if "rule_high_items" not in plan:
        lines.append(f"  규칙: {RULE_COUNT_KEY} ≥ {RULE_THRESHOLD} → {RULE_OFF_LABEL}(끔), 아니면 판의 VO4 항목")
    else:
        lines.append(f"  규칙(결정 135 ②): {RULE_COUNT_KEY} ≥ {RULE_THRESHOLD} → 판의 VO12 항목, 아니면 판의 VO4 항목(K13 P2 기록에서 다시 읽음)")
    for v, label in plan["rule_items"].items():
        spec = rule_spec_of(plan, v)
        high = spec["off_label"]
        fixed = " — **규칙 = 고정 항목**" if label == high else ""
        lines.append(f"  {v}: VO4 항목 {menu.names[menu.labels.index(label)]} ({label}), VO12 항목 "
                     f"{menu.names[menu.labels.index(high)]} ({high}){fixed} — K15 P2 S3a 일정 "
                     f"{plan['p2_records'][f'{v}|S3a|{EVAL_SEEDS[0]}']['schedule']}")
    for k, r in plan["references"].items():
        lines.append(f"  관문 기준 {k}: {r['path']} ({r['task_id']})")
    lines.append(f"  예상(PyPy {workers} 워커): 관문 {estimate_s(len(sub['gate']), workers) / 60:.0f}분, "
                 f"규칙 {estimate_s(len(sub[RULE_SUBSET]), workers) / 60:.0f}분")
    return "\n".join(lines)


# ======================================================================
# 정책 (워커 — 시뮬레이터 import는 함수 안에서만)
# ======================================================================
def schedule_index(time_us: int, phase_us: int, n: int, lag_us: int = 0) -> int:
    """일정의 몇 번째 항목을 낼까 — 시각 `time_us − lag_us`가 속한 구간(0보다 작으면 첫 구간, 마지막 구간 뒤는 마지막 항목).

    결정 99(P2-지연): 결정 시각 t의 항목 = 시각 t − d가 속한 구간의 P2 항목, 첫 구간은 0부터. `lag_us` = 0이면 관문 P2의 식
    `min(n − 1, time_us // phase_us)`와 같다(time_us ≥ 0 — 시험이 격자 전체에서 확인)."""
    return min(n - 1, max(0, time_us - lag_us) // phase_us)


class MenuSchedulePolicy:
    """관문 P2: 구간마다 메뉴 항목(일정 표기 셋)을 **결정마다** 낸다 — RL 정책이 내는 것과 같은 형태(`menu[label]`)와 빈도.

    구간 = `obs.time_us // phase_us`(창 경계 시각 — 하네스 `ScheduledParamsPolicy`의 at_us ≤ obs.time_us 규칙과 같은 경계).
    `lag_us` > 0이면 결정 99의 P2-지연: 구간 경계에서 항목을 바꾸는 시각만 `lag_us` 늦춘다(`schedule_index`). 기본 0 = 관문 P2 그대로."""

    def __init__(self, schedule, phase_us: int, lag_us: int = 0, menu_name: str = LEGACY_MENU_NAME) -> None:
        from pedca_sim.agent.menu import menu_by_name

        if menu_name not in OFF_MENU_NAMES:
            raise ValueError(f"메뉴 이름 {menu_name!r}는 {OFF_MENU_NAMES} 중 하나여야 한다")
        self.menu = menu_by_name(menu_name)
        self.schedule = [self.menu.index_of(label) if isinstance(label, int) else self.menu.labels.index(label)
                         for label in schedule]
        self.phase_us = int(phase_us)
        self.lag_us = int(lag_us)
        if self.lag_us < 0:
            raise ValueError("lag_us는 0 이상")
        self.last_rationale: str | None = None

    def select(self, obs):
        index = self.schedule[schedule_index(obs.time_us, self.phase_us, len(self.schedule), self.lag_us)]
        self.last_rationale = f"{self.menu.name_of(index)} schedule"
        return self.menu[index]


class MenuRulePolicy:
    """결정 106 규칙 기준선: 결정마다 관측 `num_active_pedca`(활성 P-EDCA 지원 STA 수 — env `active_pedca_capable=True`)로
    `rule_choice`를 불러 메뉴 항목을 낸다 — 관문 P2·RL 정책과 같은 형태(`menu[label]`)와 빈도. 학습·상태 없음."""

    def __init__(self, on_label: str, off_label: str = RULE_OFF_LABEL, threshold: int = RULE_THRESHOLD,
                 menu_name: str = LEGACY_MENU_NAME) -> None:
        from pedca_sim.agent.menu import menu_by_name

        if menu_name not in OFF_MENU_NAMES:
            raise ValueError(f"메뉴 이름 {menu_name!r}는 {OFF_MENU_NAMES} 중 하나여야 한다")
        self.menu = menu_by_name(menu_name)
        self.on_label, self.off_label, self.threshold = on_label, off_label, int(threshold)
        on, off = self.menu.labels.index(on_label), self.menu.labels.index(off_label)
        if off not in self.menu.off_indices or on in self.menu.off_indices:
            raise ValueError(f"규칙 기준선: 끔 항목 {off_label!r}·켬 항목 {on_label!r}이 메뉴의 끔/켬과 맞지 않는다")
        self.last_rationale: str | None = None

    def select(self, obs):
        label = rule_choice(getattr(obs, RULE_COUNT_KEY), self.on_label, self.off_label, self.threshold)
        index = self.menu.labels.index(label)
        self.last_rationale = f"{self.menu.name_of(index)} rule"
        return self.menu[index]


class RuleItemsPolicy(MenuRulePolicy):
    """결정 106 모양의 규칙 중 끔/켬 배치가 아닌 것(결정 111·135 ②) — 높은 수 항목이 끔이 아니거나, 낮은 수 항목이 끔이거나, 두 항목이
    같아 고정 항목 하나인 경우. 행동 규칙은 `rule_choice` 그대로(활성 수 ≥ 문턱 → `off_label` 자리의 항목 = 높은 수 항목). 메뉴의 끔/켬
    확인만 없다(두 표기가 메뉴에 있으면 된다)."""

    def __init__(self, on_label: str, off_label: str, threshold: int = RULE_THRESHOLD,
                 menu_name: str = LEGACY_MENU_NAME) -> None:
        from pedca_sim.agent.menu import menu_by_name

        if menu_name not in OFF_MENU_NAMES:
            raise ValueError(f"메뉴 이름 {menu_name!r}는 {OFF_MENU_NAMES} 중 하나여야 한다")
        self.menu = menu_by_name(menu_name)
        self.on_label, self.off_label, self.threshold = on_label, off_label, int(threshold)
        self.menu.labels.index(on_label), self.menu.labels.index(off_label)  # 메뉴에 없는 표기면 ValueError
        self.fixed_item = on_label == off_label
        self.last_rationale = None


def load_snapshot(plan_dir: Path, entry: dict) -> dict:
    snap = cs.read_json(plan_dir / entry["snapshot_file"])
    if cs.sha(cs.canonical(snap)) != entry["snapshot_sha256"]:
        raise ValueError(f"정책 스냅샷 SHA가 계획과 다르다: {entry['snapshot_file']}")
    return snap


def policy_spec(task, plan, plan_dir: Path):
    from pedca_sim.agent import policy_from_snapshot
    from pedca_sim.harness import DefaultPolicy, PolicySpec

    if task["kind"] == "P0":
        return PolicySpec("P0", DefaultPolicy)
    if task["kind"] == "schedule":
        # 관문 P2(lag 키 없음)와 결정 99 P2-지연(`lag_us`)이 같은 클래스·같은 경로 — d = 0이면 관문 P2와 같은 호출이다.
        return PolicySpec(task["policy"], functools.partial(MenuSchedulePolicy, tuple(task["schedule"]),
                                                            task["episode_us"] // 3, lag_us=int(task.get("lag_us", 0)),
                                                            menu_name=plan_menu_name(plan)),
                          learn=False)
    if task["kind"] == "rule":
        # 결정 106: 관문 P2 일정과 같은 PolicySpec 기본값(표준 행동 검증, 학습 없음) — 행동만 관측에서 고른다.
        r = task["rule"]
        if r.get("count") != RULE_COUNT_KEY:
            raise ValueError(f"규칙 기준선: 관측 키 {r.get('count')!r} ≠ {RULE_COUNT_KEY!r}")
        cls = MenuRulePolicy if is_decision106_rule(r, plan_menu(plan)) else RuleItemsPolicy
        return PolicySpec(task["policy"], functools.partial(cls, r["on_label"], r["off_label"], r["threshold"],
                                                            menu_name=plan_menu_name(plan)),
                          learn=False)
    if task["kind"] == "rl":
        entry = {p["name"]: p for p in plan["policies"]}[task["policy"]]
        snap = load_snapshot(plan_dir, entry)
        return PolicySpec(task["policy"], functools.partial(policy_from_snapshot, snap, greedy=True, pure=True),
                          enforce_standard_actions=True, learn=False)
    raise ValueError(f"알 수 없는 작업 종류 {task['kind']!r}")


def build_scenario(task: dict, *, trace: bool = True):
    """학습 검증과 같은 S3 시나리오(`menu_rl_s3train.validation_scenario`) + 채널 기록(S3 상한 기록과 같은 감쌈)."""
    from dataclasses import replace

    from experiments import menu_rl_s3train as s3t
    from experiments import s3_spread_measure as sm
    from pedca_sim.agent.env import EnvOptions

    base = s3t.validation_scenario(task["scenario"], episode_us=task["episode_us"], warmup_us=task["warmup_us"],
                                   window_us=task["window_us"], env_options=EnvOptions(**EXPECTED_ENV))
    spec = replace(base, build=functools.partial(cs._screen_build, inner=base.build, agile_mode=None, trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    layout = sm._phase_layout(task["scenario"], task["episode_us"], task["warmup_us"], task["window_us"])
    return spec, layout


# ======================================================================
# 측정
# ======================================================================
def window_bounds(ep) -> list[tuple[int, int]]:
    """창마다 [시작, 끝) — 결정 로그에서. 관측 창이 결정 간격보다 길면 첫 창은 관측 창 길이다(결정 38: [0, 1 s) 다음 500 ms 창들)."""
    bounds = [(r["start_us"], r["end_us"]) for r in ep.decisions]
    if [r["window"] for r in ep.decisions] != list(range(len(bounds))) or len(bounds) != len(ep.window_vo_samples):
        raise ValueError("결정 로그의 창과 창별 원표본 수가 다르다")
    if bounds[0][0] != 0 or any(a[1] != b[0] for a, b in zip(bounds, bounds[1:])) or bounds[-1][1] != ep.episode_us:
        raise ValueError("창 경계가 [0, 에피소드 끝)을 빈틈없이 덮지 않는다")
    return bounds


def merge_windows(window_samples, bounds, ref_us: int) -> list[dict]:
    """창별 VO 원표본을 길이 `ref_us`의 기준 창(S3 기록의 1 s 창)으로 이어 붙인다 — 창마다 그 창이 든 기준 창에.

    STA별 리스트는 성공 순서(시간 순서)라 이어 붙이면 기준 창 하나로 잰 리스트와 같다. 창이 기준 창 경계를 넘으면 ValueError."""
    if not bounds or bounds[-1][1] % ref_us:
        raise ValueError("에피소드 길이가 기준 창의 배수가 아니다")
    out = [dict() for _ in range(bounds[-1][1] // ref_us)]
    for w, (start, end) in zip(window_samples, bounds):
        k = start // ref_us
        if end > (k + 1) * ref_us:
            raise ValueError(f"창 [{start}, {end})이 기준 창 경계를 넘는다")
        for sta, xs in w.items():
            out[k].setdefault(str(sta), []).extend(xs)
    return out


def samples_sha(window_samples) -> str:
    """창별 VO 원표본 다이제스트 — `s3_menu_v2.window_samples_sha`와 같은 정의(키를 문자열로 바꾼 정규 JSON)."""
    return cs.sha(cs.canonical([{str(k): list(v) for k, v in w.items()} for w in window_samples]))


def phase_of(scenario, start_us: int, end_us: int) -> str | None:
    for p in scenario.phases:
        if p.covers(start_us, end_us):
            return p.label
    return None


def decision_rows(ep, scenario, menu, *, active_pedca: bool = False) -> list[dict]:
    """결정마다 한 줄 — 고른 항목·모드·끔·BE AIFSN, 그 행동이 다스린 창 끝 관측의 b(결정 77)와 결정 67 대체 요약.

    고른 항목이 그 창에 실제로 걸렸는지(`ActionMenu.applied_problems` — 학습 워커 `collect_episode`와 같은 확인)를 본다.
    `active_pedca`(결정 106 규칙 작업만)면 그 결정이 본 관측의 `num_active_pedca`를 `active_pedca` 키로 더한다 — 기본 False라
    다른 작업 종류의 기록 모양(관문 바이트 동일 대조 포함)은 그대로다."""
    from pedca_sim.agent.menu_train import queue_age_imputation, rationale_mode

    decided = [r for r in ep.decisions if r.get("decided")]
    rows = []
    for i, r in enumerate(decided):
        if r["rejection"] is not None:
            raise ValueError(f"창 {r['window']}: 행동 거부 {r['rejection']}")
        after = decided[i + 1]["obs"] if i + 1 < len(decided) else ep.final_obs
        index = None
        if r["action"] is not None:
            index = menu.index_of(r["action"])
            problems = menu.applied_problems(index, r["info"])
            if problems:
                raise ValueError(f"창 {r['window']}: 고른 메뉴 항목이 걸리지 않았다 — " + "; ".join(problems))
        item = None if index is None else menu.items[index]
        rows.append(dict(window=r["window"], start_us=r["start_us"], end_us=r["end_us"],
                         phase=phase_of(scenario, r["start_us"], r["end_us"]),
                         index=index, item=None if item is None else item.name,
                         label=None if item is None else item.label, mode=rationale_mode(r.get("rationale")),
                         off=None if item is None else bool(item.is_off),
                         be_aifsn=None if item is None else item.be_aifsn,
                         b_after=(after or {}).get("be_starvation_indicator"),
                         imputed_after=queue_age_imputation(after)))
        if active_pedca:
            rows[-1]["active_pedca"] = (r["obs"] or {}).get(RULE_COUNT_KEY)
    return rows


def rule_row_problems(rows: list[dict], rule: dict) -> list[str]:
    """결정 106: 결정 행마다 낸 항목 = 규칙(그 결정이 본 활성 수)인가. 어긋난 것의 설명 목록(같으면 빈 목록)."""
    problems = []
    for r in rows:
        count = r.get("active_pedca")
        try:
            want = rule_choice(count, rule["on_label"], rule["off_label"], rule["threshold"])
        except ValueError as exc:
            problems.append(f"창 {r.get('window')}: {exc}")
            continue
        if r.get("label") != want:
            problems.append(f"창 {r.get('window')} (t = {r.get('start_us')} µs): 활성 수 {count} → 규칙 {want}, 낸 항목 "
                            f"{r.get('label')}")
    return problems


def check_decision_rows(task: dict, rows: list[dict]) -> None:
    """측정의 결정 행 확인(작업 종류별) — 어긋나면 ValueError. P0 = 행동 없음, 그 밖 = 결정마다 행동, 일정 = 일정(·늦춘 일정)의 항목,
    규칙(결정 106) = 규칙(활성 수)의 항목이고 결정 수가 에피소드당 결정 수와 같다."""
    if task["kind"] == "P0" and any(r["index"] is not None for r in rows):
        raise ValueError("P0이 행동을 냈다")
    if task["kind"] != "P0" and any(r["index"] is None for r in rows):
        raise ValueError("메뉴 정책이 행동을 내지 않은 결정이 있다")
    if task["kind"] == "schedule":
        lag = int(task.get("lag_us", 0))
        want = [task["schedule"][schedule_index(r["start_us"], task["episode_us"] // 3, len(task["schedule"]), lag)]
                for r in rows]
        if [r["label"] for r in rows] != want:
            raise ValueError("일정 정책(관문 P2·P2-지연): 결정마다 낸 항목이 일정과 다르다")
    if task["kind"] == "rule":
        problems = rule_row_problems(rows, task["rule"])
        n_want = (task["episode_us"] - OBS_WINDOW_US) // task["window_us"]
        if len(rows) != n_want:
            problems.insert(0, f"결정 수 {len(rows)} ≠ {n_want}")
        if problems:
            raise ValueError("규칙 기준선(결정 106): 결정마다 낸 항목이 규칙과 다르다 — " + "; ".join(problems[:5]))


def decision_summary(rows: list[dict], labels, item_names) -> dict:
    """구간별(+ 측정 구간 전체 `whole`) 결정 요약 — 항목 분포(수), 끔·BE5·미방문·동률 수, b 평균, 결정 67 대체 창 수·최댓값."""
    out = {}
    for label in list(labels) + ["whole"]:
        sel = [r for r in rows if label == "whole" and r["phase"] is not None or r["phase"] == label]
        chosen = [r for r in sel if r["index"] is not None]
        counts = {name: sum(1 for r in chosen if r["item"] == name) for name in item_names}
        bs = [r["b_after"] for r in sel if r["b_after"] is not None]
        imputed = [r["imputed_after"] for r in sel]
        values = [x[2] for x in imputed if x[2] is not None]
        out[label] = dict(
            decisions=len(sel), chosen=len(chosen), items=counts,
            off=sum(1 for r in chosen if r["off"]), be5=sum(1 for r in chosen if r["be_aifsn"] == 5),
            unseen=sum(1 for r in sel if r["mode"] == "unseen"), tie=sum(1 for r in sel if r["mode"] == "greedy-tie"),
            switches=sum(1 for a, b in zip(chosen, chosen[1:]) if a["index"] != b["index"]),
            b_sum=sum(bs), b_n=len(bs),
            imputed_windows=sum(1 for n, fb, _ in imputed if n or fb),
            imputed_max_us=max(values) if values else None)
    return out


def measure(task: dict, plan: dict, plan_dir: Path, *, trace: bool = True) -> tuple[dict, list, dict]:
    """실행 하나 → (결정적 결과, 창별 VO 원표본, 벽시계 정보). 측정 정의는 `s3_menu_v2.measure_transition`과 같다(관문이 확인)."""
    from experiments import s3_spread_measure as sm
    from experiments.burst_spread_inputs import BurstSpreadFlow
    from experiments.burst_spread_measure import digest, instrument_events, summarize_events
    from pedca_sim.harness import run_episode
    from pedca_sim.harness.result import jsonable

    menu = plan_menu(plan)
    name, seed = task["scenario"], task["seed"]
    episode_us, warmup_us, window_us = task["episode_us"], task["warmup_us"], task["window_us"]
    if (task["payload"], window_us) != (PAYLOAD, DECISION_US):
        raise ValueError("이 러너는 16000 B·500 ms 결정만 돈다")
    scenario, layout = build_scenario(task, trace=trace)
    spec = policy_spec(task, plan, plan_dir)
    captured, flow_info = {}, {}

    def inspect(env, _policy):
        (bss,) = env.sim.cfg.bss
        for edca in (bss.edca, bss.ap_edca):
            if edca is None or edca.txop_limit_random.get("BE") != sm.BE_TXOP_RANGE_US:
                raise ValueError("STA/AP의 BE 무작위 TXOP 범위 불일치")
        (flow,) = bss.vo_flows
        if flow != BurstSpreadFlow("spread", episode_us):
            raise ValueError("실제 VO 플로우가 계획과 다름")
        flow_info.update(arrival=flow.arrival, offsets_us=list(flow.offsets_us), msdu_bytes=PAYLOAD)
        captured.update(cs._capture(env, len(sm.VO_IDS)))

    with instrument_events(True) as events:
        ep = run_episode(scenario, spec, seed, inspect=inspect)
    if not flow_info:
        raise ValueError("VO 흐름 확인 누락")
    if ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    # 창 경계: 첫 창 [0, 1 s)(관측 창) 다음 500 ms 창들 — 기존 확인 함수(1 s 창 가정)에는 1 s 기준 창으로 이어 붙인 원표본을 준다.
    bounds = window_bounds(ep)
    ref_windows = merge_windows(ep.window_vo_samples, bounds, REFERENCE_WINDOW_US)
    ref_view = types.SimpleNamespace(num_windows=len(ref_windows), episode_us=ep.episode_us, window_us=REFERENCE_WINDOW_US,
                                     phases=ep.phases, window_vo_samples=[{int(k): v for k, v in w.items()}
                                                                          for w in ref_windows],
                                     phase_kpi=ep.phase_kpi)
    sm._check_phases(ref_view, scenario)
    rows = decision_rows(ep, scenario, menu, active_pedca=task["kind"] == "rule")
    check_decision_rows(task, rows)

    vo = captured["vo"]
    successes = {sid: [dict(enqueue_us=e, size_bytes=b, success_us=t) for e, b, t in v["success"]] for sid, v in vo.items()}
    queues = {sid: [dict(enqueue_us=e, size_bytes=b) for e, b in v["queue"]] for sid, v in vo.items()}
    drops = {sid: dict(v["drops"]) for sid, v in vo.items()}
    records, partial_groups = sm._input_data(seed, layout, episode_us)
    input_sha = digest(records)
    epoch_sha = digest([{k: v for k, v in row.items() if k != "enqueue_us"} for row in records])
    groups, group_note = None, None
    if any(d["retry"] or d["lifetime"] for d in drops.values()):
        # VO 폐기가 있으면 FIFO 복원이 안 된다(`_check_fifo`) — 묶음 완료는 비우고 이유를 남긴다(구간 p95·BE는 그대로 유효).
        group_note = "VO drops present: FIFO reconstruction (group completion) not possible"
    else:
        by_sta = sm._check_fifo(records, successes, queues, drops, episode_us, REFERENCE_WINDOW_US,
                                ref_view.window_vo_samples)
        groups = sm._group_diagnostics(by_sta, successes, partial_groups, warmup_us)

    trace_info = events_ds = None
    if trace:
        import hashlib

        tr = captured["trace"]
        if tr is None or tr.truncated:
            raise ValueError("채널 기록이 없거나 잘렸다")
        frames = tr.frames
        if len(frames) != captured["transmissions"]:
            raise ValueError("채널 기록 수 ≠ 채널 전송 수")
        h = hashlib.sha256()
        by_kind = {}
        for f in frames:
            h.update(f"{f.frame_id},{f.kind},{f.tx},{f.rx},{f.start_time},{f.end_time},{f.ac},"
                     f"{f.ppdu_format},{int(f.via_pedca)},{int(f.overlapped)},{f.mpdu_count}\n".encode())
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        flagged = sum(f.overlapped for f in frames)
        if flagged != captured["collision_events"]:
            raise ValueError("기록의 겹침 플래그 수 ≠ 채널 충돌 수")
        events_ds = cs.ds_cts_events(frames, captured["ap_ids"])
        trace_info = dict(frames=len(frames), by_kind=dict(sorted(by_kind.items())), flag_overlapped_frames=flagged,
                          digest_sha256=h.hexdigest())

    phases, phase_events = [], {}
    for p, comp in zip(scenario.phases, PHASE_COMPOSITIONS[name]):
        num_vo, num_be = COMPOSITIONS[comp]
        ev = summarize_events(events, p.start_us, p.end_us)
        phase_events[p.label] = ev
        kpi = ep.phase_kpi[p.label]
        rts = {role: sum(ev["sources"][f"BE_{role}_pedca{q}"]["rts_attempts"] for q in (0, 1)) for role in ("sta", "ap")}
        if (kpi["be_txops_sta"], kpi["be_txops_ap"]) != (rts["sta"], rts["ap"]):
            raise ValueError(f"{p.label}: BE TXOP(하네스) ≠ 계측 BE RTS")
        ds = None
        if trace:
            ds = cs.summarize_ds_cts(events_ds, p.start_us, p.end_us)
            if not ds["ds_cts_frames"] == ev["ds_cts_transmissions"] == kpi["ds_transmitted"]:
                raise ValueError(f"{p.label}: DS-CTS 송신 수 불일치(기록·계측·하네스)")
        phases.append(dict(
            label=p.label, composition=comp, vo=num_vo, be=num_be, be_active=num_be > 0, start_us=p.start_us,
            end_us=p.end_us, kpi_sta_ids=list(p.kpi_sta_ids), worst_vo_p95_us=kpi["worst_vo_p95_us"],
            be_success_bytes=dict(sta=ev["be"]["sta"]["model_success_bytes"], ap=ev["be"]["ap"]["model_success_bytes"],
                                  total=ev["be"]["sta"]["model_success_bytes"] + ev["be"]["ap"]["model_success_bytes"]),
            be_txop_attempts=dict(total=kpi["be_txops"], sta=kpi["be_txops_sta"], ap=kpi["be_txops_ap"]),
            ds_cts=ds, vo_drops=dict(retry=kpi["vo_drops_retry"], lifetime=kpi["vo_drops_lifetime"])))
    event_summary = summarize_events(events, warmup_us, episode_us)
    whole = dict(start_us=warmup_us, end_us=episode_us,
                 be_success_bytes={k: sum(p["be_success_bytes"][k] for p in phases) for k in ("sta", "ap", "total")},
                 be_txop_attempts={k: sum(p["be_txop_attempts"][k] for p in phases) for k in ("sta", "ap", "total")},
                 ds_cts=cs.summarize_ds_cts(events_ds, warmup_us, episode_us) if trace else None)
    if whole["be_success_bytes"]["total"] != sum(event_summary["be"][r]["model_success_bytes"] for r in ("sta", "ap")):
        raise ValueError("구간 BE 성공 바이트 합 ≠ 측정 구간 전체")

    labels = [p.label for p in scenario.phases]
    window_samples = jsonable(ep.window_vo_samples)
    result = jsonable(dict(
        format=FORMAT, task=task, scenario=ep.scenario, policy=ep.policy, seed=ep.seed, episode_us=ep.episode_us,
        window_us=ep.window_us, num_windows=ep.num_windows, env_options=ep.env_options, fingerprint=ep.fingerprint,
        phases=phases, whole=whole, group_diagnostics=groups, group_note=group_note,
        phase_kpi={k: cs._strip_timing(v) for k, v in ep.phase_kpi.items()}, kpi=cs._strip_timing(ep.kpi),
        event_summary=event_summary, phase_events=phase_events, trace=trace_info, config_summary=ep.config_summary,
        vo_flow=flow_info, input_sha256=input_sha, epoch_payload_sha256=epoch_sha,
        window_vo_samples_sha256=samples_sha(window_samples),
        window_bounds=[list(b) for b in bounds],
        window_vo_samples_1s_sha256=samples_sha(ref_windows),
        decisions=rows, decision_summary=decision_summary(rows, labels, menu.names),
        item_names=list(menu.names), off_items=[menu.name_of(i) for i in menu.off_indices],
        be5_items=[it.name for it in menu.items if it.be_aifsn == 5],
        checks=dict(rejections=0, be_txops_equals_be_rts=True, ds_cts_counts_consistent=bool(trace),
                    trace_complete=bool(trace), phases_recomputed=True, applied_items_effective=True,
                    fifo_checked=groups is not None,
                    # 결정 106 규칙 작업만 — 다른 종류의 결과 모양은 그대로(관문 바이트 동일 대조).
                    **({"rule_actions_match": True} if task["kind"] == "rule" else {})),
    ))
    timing = dict(episode_wall_s=ep.wall_s, decision_ms_mean=ep.kpi.get("decision_ms_mean"),
                  decision_ms_max=ep.kpi.get("decision_ms_max"))
    return result, dict(bounds=[list(b) for b in bounds], windows=window_samples), jsonable(timing)


# ======================================================================
# 기록
# ======================================================================
def _write_gzip_new(path: Path, value) -> dict:
    data = cs.gzip_json_bytes(value)
    if path.exists() or not cs._write_new(path, data):
        if cs.read_gzip_json(path) != json.loads(cs.canonical(value)):
            raise ValueError(f"기존 부가 파일과 불일치: {path}")
    return dict(path=f"samples/{path.name}", sha256=cs.file_sha(path), bytes=path.stat().st_size)


def validate_record(record, task, psha, out: Path) -> None:
    """완료 기록 하나를 검증한다(재개·요약 공통). 어긋나면 ValueError."""
    tid = task["task_id"]
    if (record.get("format") != FORMAT or record.get("status") != "complete" or record.get("task") != task
            or record.get("plan_sha") != psha or not isinstance(record.get("result"), dict)
            or record.get("result_sha") != cs.sha(cs.canonical(record["result"]))):
        raise ValueError(f"완료 기록 구조·SHA 불일치: {tid}")
    result = record["result"]
    if result.get("task") != task or result.get("checks", {}).get("rejections") != 0:
        raise ValueError(f"결과 task·확인 불일치: {tid}")
    if [p["label"] for p in result["phases"]] != [f"p{i + 1}-{c.replace('_', '-')}"
                                                 for i, c in enumerate(PHASE_COMPOSITIONS[task["scenario"]])]:
        raise ValueError(f"구간 이름 불일치: {tid}")
    samples = record.get("samples") or {}
    path = out / samples.get("path", "")
    if not path.is_file() or cs.file_sha(path) != samples.get("sha256"):
        raise ValueError(f"창별 원표본 부가 파일 누락·불일치: {tid}")
    runtime = record.get("runtime", {})
    if not runtime.get("host") or not runtime.get("python_implementation") or not runtime.get("source_sha"):
        raise ValueError(f"실행 계보(호스트·인터프리터·소스) 누락: {tid}")


def load_records(plan, out, ids, *, require_all=True) -> dict:
    out = Path(out)
    psha = plan_sha(plan)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    records = {}
    for tid in ids:
        path = out / "tasks" / f"{tid}.json"
        if not path.exists():
            if require_all:
                raise ValueError(f"완료 기록 없음: {tid} ({out})")
            continue
        record = cs.read_json(path)
        validate_record(record, tasks[tid], psha, out)
        records[tid] = record
    return records


def execute(plan_path, out, task_id, *, measure_fn=None, renice=True) -> dict:
    """작업자 본체(`_task` 하위 명령) — 소스 SHA를 앞뒤로 확인하고 원표본 부가 파일과 기록을 쓴다."""
    plan_path, out = Path(plan_path), Path(out)
    plan = load_plan(plan_path)
    psha = plan_sha(plan)
    task = {t["task_id"]: t for t in plan["tasks"]}[task_id]
    nice = cs._renice() if renice else None
    started, began = cs.utc_now(), time.monotonic()
    before = source_hashes()
    if before != plan["source_sha"]:
        raise ValueError("작업자 소스 SHA가 계획과 다르다")
    result, samples, timing = (measure_fn or measure)(task, plan, plan_path.parent)
    if source_hashes() != before:
        raise ValueError("실행 중 소스 변경")
    samples_info = _write_gzip_new(out / "samples" / f"{task_id}.json.gz", samples)
    runtime = dict(host=socket.gethostname(), pid=os.getpid(), nice=nice, started_utc=started, finished_utc=cs.utc_now(),
                   wall_s=time.monotonic() - began, git_head=cs.git_head_or_none(), source_sha=before, plan_sha=psha,
                   **cs.interpreter(), **timing)
    record = dict(format=FORMAT, status="complete", task=task, plan_sha=psha, result=result,
                  result_sha=cs.sha(cs.canonical(result)), samples=samples_info, runtime=runtime)
    validate_record(json.loads(cs.canonical(record)), task, psha, out)
    cs.immutable_json(out / "tasks" / f"{task_id}.json", record)
    return record


def gate_passed(compat_path, plan, out=None) -> bool:
    """관문 보고가 이 계획의 PASS인가. `out`의 관문 기록이 있으면 보고가 비교한 기록과 같아야 한다."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comps = report.get("comparisons", [])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comps if c.get("equal")) == sorted(plan["subsets"]["gate"])):
        return False
    if out is not None:
        for c in comps:
            p = Path(out) / "tasks" / f"{c['task_id']}.json"
            if p.exists() and cs.read_json(p).get("result_sha") != c.get("new_result_sha"):
                return False
    return True


def select_ids(plan, subset=None, task_ids=None) -> list[str]:
    known = [t["task_id"] for t in plan["tasks"]]
    if (subset is None) == (task_ids is None):
        raise ValueError("--subset 또는 --task-ids 하나를 준다")
    if subset is not None:
        if subset not in plan["subsets"]:
            raise ValueError(f"계획에 없는 묶음 {subset!r} (있는 것: {sorted(plan['subsets'])})")
        ids = list(plan["subsets"][subset])
    else:
        ids = [x.strip() for x in task_ids.split(",") if x.strip()]
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(known):
        raise ValueError("task ID 중복·없음·알 수 없는 ID")
    order = {tid: i for i, tid in enumerate(known)}
    return sorted(ids, key=order.__getitem__)


def run(plan_path, out, *, subset=None, task_ids=None, workers=10, python=None, compat_path=None, retry_failed=False,
        overwrite=False, dry_run=False, runner=None) -> dict:
    """계획의 작업을 돌린다. 끝난 실행은 건너뛰고(검증), 관문 밖 작업은 관문 compat PASS 뒤에만 배정한다.

    워커 = `python`(기본 이 인터프리터) 하위 프로세스 하나가 실행 하나(`_task`). `runner`는 시험 전용(작업 id → 기록 쓰기).
    """
    plan_path, out = Path(plan_path), Path(out)
    plan = load_plan(plan_path)
    verify_sources(plan)
    psha = plan_sha(plan)
    ids = select_ids(plan, subset, task_ids)
    gate = set(plan["subsets"]["gate"])
    if any(tid not in gate for tid in ids):
        report = Path(compat_path) if compat_path else out / COMPAT_JSON
        if not gate_passed(report, plan, out):
            raise ValueError(f"관문 compat PASS 전에는 관문 밖 작업을 돌리지 않는다 — `run --subset gate` → `compat` "
                             f"(보고 {report})")
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    pending, done, failed_before = [], [], []
    for tid in ids:
        path = out / "tasks" / f"{tid}.json"
        fail = out / "failures" / f"{tid}.json"
        if path.exists():
            record = cs.read_json(path)
            validate_record(record, tasks[tid], psha, out)
            if overwrite:
                pending.append(tid)
            else:
                done.append(tid)
        elif fail.exists() and not retry_failed:
            failed_before.append(tid)
        else:
            pending.append(tid)
    interp = (python or sys.executable)
    summary = dict(assigned=len(ids), done_before=len(done), pending=pending, failed_earlier_not_retried=failed_before,
                   python=interp, workers=workers,
                   estimate_s=estimate_s(len(pending), workers, "pypy" if "pypy" in Path(interp).name else "cpython"))
    if dry_run:
        return summary
    out.mkdir(parents=True, exist_ok=True)
    if overwrite:
        for tid in pending:
            moved = [n for n in (f"tasks/{tid}.json", f"samples/{tid}.json.gz") if (out / n).exists()]
            if moved:
                dest = out / "superseded" / time.strftime("%Y%m%dT%H%M%S", time.gmtime())
                for n in moved:
                    (dest / Path(n).parent).mkdir(parents=True, exist_ok=True)
                    shutil.move(str(out / n), str(dest / n))
    lock = out / "run.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise ValueError(f"실행 잠금 존재(PID 확인 뒤 제거): {lock}") from exc
    os.write(fd, f"{os.getpid()} {socket.gethostname()} {cs.utc_now()}\n".encode())
    os.close(fd)
    failed, finished = [], []
    try:
        for tid in pending:
            fail = out / "failures" / f"{tid}.json"
            if fail.exists():
                archive = out / "failures" / "retried" / f"{tid}.{time.time_ns()}.json"
                archive.parent.mkdir(parents=True, exist_ok=True)
                os.replace(fail, archive)

        def one(tid):
            if runner is not None:
                return tid, runner(tid)
            cmd = [interp, str(Path(__file__).resolve()), "_task", "--plan", str(plan_path.resolve()),
                   "--out", str(out.resolve()), "--task-id", tid]
            env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUNBUFFERED="1")
            proc = subprocess.run(cmd, cwd=str(REPO), env=env, capture_output=True, text=True)
            return tid, (proc.returncode, proc.stdout[-4000:], proc.stderr[-4000:])

        from concurrent.futures import ThreadPoolExecutor, as_completed

        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(one, tid) for tid in pending]
            for fut in as_completed(futures):
                tid, outcome = fut.result()
                ok = (out / "tasks" / f"{tid}.json").exists() and (runner is not None or outcome[0] == 0)
                if ok:
                    finished.append(tid)
                else:
                    failed.append(tid)
                    if not (out / "failures" / f"{tid}.json").exists():
                        cs.atomic_json(out / "failures" / f"{tid}.json",
                                       dict(format=FORMAT, status="failed", task_id=tid, plan_sha=psha,
                                            outcome=None if runner is not None else list(outcome),
                                            finished_utc=cs.utc_now(), host=socket.gethostname()))
                print(json.dumps(dict(done=len(done) + len(finished), assigned=len(ids), task_id=tid,
                                      ok=ok, elapsed_s=round(time.monotonic() - t0, 1)), ensure_ascii=False), flush=True)
                cs.atomic_json(out / "status.json", dict(
                    format=FORMAT, plan_sha=psha, host=socket.gethostname(), updated_utc=cs.utc_now(), assigned=len(ids),
                    done=len(done) + len(finished), failed_this_run=sorted(failed), failed_earlier=failed_before,
                    python=interp, workers=workers, elapsed_s=time.monotonic() - t0))
    finally:
        lock.unlink(missing_ok=True)
    return dict(summary, finished=sorted(finished), failed=sorted(failed))


def task_main(plan_path, out, task_id) -> int:
    """`_task` 하위 명령 — 실패하면 `failures/<id>.json`에 traceback을 남기고 1."""
    out = Path(out)
    try:
        execute(plan_path, out, task_id)
        return 0
    except Exception as exc:  # 실패는 기록하고 다음 작업으로(마스터가 센다)
        cs.atomic_json(out / "failures" / f"{task_id}.json", dict(
            format=FORMAT, status="failed", task_id=task_id, error=repr(exc),
            traceback="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            host=socket.gethostname(), finished_utc=cs.utc_now(), **cs.interpreter()))
        print(repr(exc), file=sys.stderr)
        return 1


# ======================================================================
# 관문 대조·CPython 교차 확인
# ======================================================================
def _strip_keys(kpi: dict) -> dict:
    return {k: v for k, v in kpi.items() if k not in DECISION_KPI_KEYS and k not in cs.TIMING_KPI_KEYS}


def gate_compare(new: dict, ref: dict) -> list[dict]:
    """관문 대조 — 어긋난 항목 목록(같으면 빈 목록). `new`·`ref`는 결과 dict(JSON 왕복 값)."""
    diffs = []
    for section in ("phases", "phase_kpi", "kpi", "trace"):
        if not isinstance(ref.get(section), (dict, list)) or not isinstance(new.get(section), (dict, list)):
            diffs.append(dict(field=f"{section} (missing)", new=section in new, reference=section in ref))
    if diffs:
        return diffs

    def check(name, a, b):
        if a != b:
            diffs.append(dict(field=name, new=a if len(cs.canonical(a)) < 400 else "…",
                              reference=b if len(cs.canonical(b)) < 400 else "…"))

    for key in GATE_EXACT_KEYS:
        check(key, new.get(key), ref.get(key))
    if ref["window_us"] != REFERENCE_WINDOW_US:
        diffs.append(dict(field="reference window_us", new=REFERENCE_WINDOW_US, reference=ref["window_us"]))
    check("window_vo_samples_sha256(merged to 1 s reference windows)", new.get("window_vo_samples_1s_sha256"),
          ref.get("window_vo_samples_sha256"))
    check("phases[*].label", [p["label"] for p in new["phases"]], [p["label"] for p in ref["phases"]])
    for a, b in zip(new["phases"], ref["phases"]):
        for key in GATE_PHASE_KEYS:
            check(f"phases[{b['label']}].{key}", a.get(key), b.get(key))
    for label, kpi in ref["phase_kpi"].items():
        check(f"phase_kpi[{label}]", _strip_keys(new["phase_kpi"].get(label, {})), _strip_keys(kpi))
    check("kpi", _strip_keys(new["kpi"]), _strip_keys(ref["kpi"]))
    for key in GATE_TRACE_KEYS:
        check(f"trace.{key}", (new.get("trace") or {}).get(key), (ref.get("trace") or {}).get(key))
    return diffs


def compat(plan_path, out, *, report_path=None) -> tuple[int, dict]:
    """관문 기록을 S3 상한 기록과 맞댄다. 0 = PASS, 1 = FAIL. 보고는 `out/compat.json`."""
    plan_path, out = Path(plan_path), Path(out)
    plan = load_plan(plan_path)
    records = load_records(plan, out, plan["subsets"]["gate"])
    comps = []
    for tid in plan["subsets"]["gate"]:
        task = {t["task_id"]: t for t in plan["tasks"]}[tid]
        ref_info = task["reference"]
        ref = cs.read_json(resolve(ref_info["path"]))
        if ref.get("result_sha") != ref_info["result_sha"] or cs.sha(cs.canonical(ref["result"])) != ref_info["result_sha"]:
            diffs = [dict(field="reference result_sha", new=None, reference=ref_info["result_sha"])]
        else:
            diffs = gate_compare(records[tid]["result"], ref["result"])
        comps.append(dict(task_id=tid, reference=ref_info["path"], reference_task_id=ref_info["task_id"],
                          reference_result_sha=ref_info["result_sha"], new_result_sha=records[tid]["result_sha"],
                          equal=not diffs, differences=diffs,
                          new_interpreter=records[tid]["runtime"]["python_implementation"]))
    status = "PASS" if all(c["equal"] for c in comps) else "FAIL"
    report = dict(format=FORMAT, experiment=EXPERIMENT, status=status, plan_sha=plan_sha(plan),
                  rule="exact equality on fingerprint, input SHA, 1 s-merged window samples SHA, phases, whole, group "
                       "diagnostics, event summaries, trace digest, config summary, VO flow, phase/episode KPI except "
                       f"{sorted(DECISION_KPI_KEYS)}",
                  comparisons=comps, checked_utc=cs.utc_now())
    cs.atomic_json(Path(report_path) if report_path else out / COMPAT_JSON, report)
    return (0 if status == "PASS" else 1), report


def _close_diff(a, b, path="") -> list[str]:
    """두 JSON 값의 차이 — 실수는 상대 `CROSSCHECK_REL_TOL`까지 같다고 본다."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str) or isinstance(b, str):
        return [] if a == b else [path]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a == b or (isinstance(a, float) or isinstance(b, float)) and math.isclose(a, b, rel_tol=CROSSCHECK_REL_TOL,
                                                                                   abs_tol=0.0):
            return []
        return [path]
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return [path + ".{keys}"]
        return [d for k in sorted(a) for d in _close_diff(a[k], b[k], f"{path}.{k}")]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [path + ".[len]"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _close_diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [path]


def crosscheck(plan_path, dir_a, dir_b, *, report_path=None) -> tuple[int, dict]:
    """PyPy 폴더(dir_a)와 CPython 폴더(dir_b)의 `cpython-crosscheck` 실행을 맞댄다(결정 78). 0 = PASS."""
    plan = load_plan(plan_path)
    ids = plan["subsets"]["cpython-crosscheck"]
    a = load_records(plan, dir_a, ids)
    b = load_records(plan, dir_b, ids)
    rows = []
    for tid in ids:
        ra, rb = a[tid], b[tid]
        diffs = _close_diff(ra["result"], rb["result"])
        # 압축 바이트는 인터프리터의 zlib에 따라 다를 수 있다(개발 기계 PyPy·CPython에서 확인) — 풀어 낸 내용을 맞댄다.
        samples_equal = (cs.read_gzip_json(Path(dir_a) / ra["samples"]["path"])
                         == cs.read_gzip_json(Path(dir_b) / rb["samples"]["path"]))
        rows.append(dict(task_id=tid, interpreters=[ra["runtime"]["python_implementation"],
                                                    rb["runtime"]["python_implementation"]],
                         exact_equal=ra["result_sha"] == rb["result_sha"], within_tolerance=not diffs,
                         differences=diffs[:50], samples_equal=samples_equal,
                         fingerprint_equal=ra["result"]["fingerprint"] == rb["result"]["fingerprint"]))
    ok = bool(rows) and all(r["within_tolerance"] and r["samples_equal"] and r["fingerprint_equal"] for r in rows)
    interp_ok = all(r["interpreters"][1] == "CPython" for r in rows)
    status = "PASS" if ok and interp_ok else "FAIL"
    report = dict(format=FORMAT, experiment=EXPERIMENT, status=status, plan_sha=plan_sha(plan), dir_a=rel(dir_a),
                  dir_b=rel(dir_b), rule=f"results equal except floats within rel {CROSSCHECK_REL_TOL}; window samples "
                                         "(decompressed content) and fingerprint exactly equal; dir_b must be CPython",
                  rows=rows, checked_utc=cs.utc_now())
    cs.atomic_json(Path(report_path) if report_path else Path(dir_a) / CROSSCHECK_JSON, report)
    return (0 if status == "PASS" else 1), report


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="계획 만들기 (CPython + numpy)")
    p.add_argument("--out", required=True)
    p.add_argument("--checkpoint", action="append", required=True, help="final.json / final.npz (같은 폴더의 config.json)")
    p.add_argument("--names", default=None, help="쉼표 목록 (기본 TabQ-s<seed>/DQN-s<seed>)")
    p.add_argument("--k15", required=True, help="K = 15 S3 상한 기록 폴더 (s3_menu_v2_off_…)")
    p.add_argument("--k14", required=True, help="K = 14 S3 상한 기록 폴더 (s3_menu_v2_… — P0·AGILE)")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10, help="예상 시간 표시용")

    p = sub.add_parser("plan-lagged", help="결정 99 P2-지연 계획 (새 출력 폴더, 체크포인트 불필요)")
    p.add_argument("--out", required=True)
    p.add_argument("--k15", required=True)
    p.add_argument("--k14", required=True)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10, help="예상 시간 표시용")

    p = sub.add_parser("plan-rule", help="결정 106 규칙 기준선 계획 (새 출력 폴더, 체크포인트 불필요)")
    p.add_argument("--out", required=True)
    p.add_argument("--k15", required=True)
    p.add_argument("--k14", required=True)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10, help="예상 시간 표시용")

    p = sub.add_parser("run", help="작업 실행 (PyPy 가능)")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None, help="기본 <out>/plan.json")
    p.add_argument("--subset", default=None)
    p.add_argument("--task-ids", default=None)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--python", default=None, help="워커 인터프리터 (예: pypy3, python3) — 기본 이 인터프리터")
    p.add_argument("--compat", default=None, help="관문 보고 (기본 <out>/compat.json — 교차 확인 폴더는 주 폴더의 것)")
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--overwrite", action="store_true", help="끝난 실행도 다시(옛 기록은 superseded/로)")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("compat", help="관문 대조")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)

    p = sub.add_parser("crosscheck", help="CPython 교차 확인 대조 (결정 78)")
    p.add_argument("--plan", required=True)
    p.add_argument("--a", required=True, help="PyPy 폴더")
    p.add_argument("--b", required=True, help="CPython 폴더")

    p = sub.add_parser("_task")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--task-id", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "_task":
        return task_main(args.plan, args.out, args.task_id)
    if args.cmd == "plan":
        cs.require_cpython("plan")
        names = None if args.names is None else [x.strip() for x in args.names.split(",")]
        plan = create_plan(args.out, args.checkpoint, k15_dir=args.k15, k14_dir=args.k14, names=names,
                           overwrite=args.overwrite, dry_run=args.dry_run)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run and sources_dirty():
            print(f"주의: 커밋되지 않은 소스 {sources_dirty()} — 실제 plan은 거부한다")
        return 0
    if args.cmd == "plan-lagged":
        plan = create_lagged_plan(args.out, k15_dir=args.k15, k14_dir=args.k14, overwrite=args.overwrite,
                                  dry_run=args.dry_run)
        print(lagged_plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run and sources_dirty():
            print(f"주의: 커밋되지 않은 소스 {sources_dirty()} — 실제 plan-lagged는 거부한다")
        return 0
    if args.cmd == "plan-rule":
        plan = create_rule_plan(args.out, k15_dir=args.k15, k14_dir=args.k14, overwrite=args.overwrite,
                                dry_run=args.dry_run)
        print(rule_plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run and sources_dirty():
            print(f"주의: 커밋되지 않은 소스 {sources_dirty()} — 실제 plan-rule은 거부한다")
        return 0
    if args.cmd == "run":
        plan_path = args.plan or str(Path(args.out) / PLAN_JSON)
        res = run(plan_path, args.out, subset=args.subset, task_ids=args.task_ids, workers=args.workers,
                  python=args.python, compat_path=args.compat, retry_failed=args.retry_failed, overwrite=args.overwrite,
                  dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if not res.get("failed") else 1
    if args.cmd == "compat":
        code, report = compat(args.plan or str(Path(args.out) / PLAN_JSON), args.out)
        print(json.dumps(dict(status=report["status"], comparisons=[
            dict(task_id=c["task_id"], equal=c["equal"], differences=[d["field"] for d in c["differences"]])
            for c in report["comparisons"]]), ensure_ascii=False, indent=1))
        return code
    if args.cmd == "crosscheck":
        code, report = crosscheck(args.plan, args.a, args.b)
        print(json.dumps(dict(status=report["status"], rows=[{k: r[k] for k in ("task_id", "exact_equal",
                                                                                 "within_tolerance", "differences")}
                                                             for r in report["rows"]]), ensure_ascii=False, indent=1))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
