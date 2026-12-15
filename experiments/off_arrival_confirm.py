"""결정 125 — 기본 P-EDCA(M4) 대 P-EDCA 끔의 우열이 투입 방식에 따라 뒤집히는가: 독립 seed 4–8 확인 러너.

무엇을 하나
-----------
결정 72 대조(`experiments/cwds_be_nopedca.py`, seed 1–3)에서 같은 VO 12대 조성의 기본 P-EDCA(M4 = `a2_cw7-7_ds0_p1_q2`)와
P-EDCA 끔(`nopedca_be3`)의 순서가 16000 B VO 묶음의 투입 방식(묶음 도착 `burst` 대 펼쳐 넣기 `spread`)에 따라 갈렸다(최악 VO STA
조각 p95 평균, ms): VO12·BE12 묶음 M4 9.70 대 끔 12.90, 펼쳐 28.31 대 19.43, VO12·BE0 묶음 1.01 대 0.99, 펼쳐 28.17 대 18.35
(본실행 기록 `cwds_be_nopedca_20261105/main/summary/summary.md` §1). 결정 125(2026-11-20, DECISIONS.md 행 125)는 이것을 독립 seed
4–8로 확인한다. 차이·CI·결정 49·51 분류만 내고 판정 문장은 쓰지 않는다(해석은 저자).

- **조건 4**(`cwds_screen` 시나리오 이름): `16000B-vo12_be12-burst`·`16000B-vo12_be12-spread`·`16000B-vo12_be0-burst`·
  `16000B-vo12_be0-spread`.
- **항목 2**:
  - `M4`(표기 `a2_cw7-7_ds0_p1_q2`, 방식 `param`): P-EDCA 켬, 기본값. 선별·CWds 후속의 M4 경로 **그대로**(`cwds_followup.measure`
    → `cwds_screen.measure`) — 워밍업은 기본 설정이고 1 s 첫 결정에 M4 여섯 필드의 `ParamAction` 하나(값이 설정 기본값과 같아
    파라미터는 바뀌지 않는다)를 낸다. 관문이 후속 기록과 정확히 같기를 요구하므로 이 행동까지 그대로 둔다.
  - `OFF`(표기 `nopedca_be3`, 방식 `pedca_off_t0`): P-EDCA 끔 + 일반 EDCA BE AIFSN 3. **t = 0**(시뮬레이터 생성 직후, 첫 창 전)에
    건다 — 결정 72의 1 s 행동이 아니다(결정 125: "끄는 시점은 제안대로 처음부터(t = 0, 결정 124 측정과 같은 경로)").
- **seed 4–8**(결정 20·49와 같은 독립 seed). 실행 4 × 2 × 5 = **40회**.

OFF를 t = 0에 거는 방식 — 결정 124 경로 재사용
---------------------------------------------
- 행동 값과 적용 순서는 결정 124 러너의 `default_inefficiency.apply_off`(메뉴 K = 15 `MENU_V2_BE_OFF`의 `OFF`, 결정 83: 전 BSS
  `apply_params(EDCA BE 3)` → AP마다 STA 범위 `apply_params(EDCA BE 3)` → non-AP STA 전원 `_set_pedca_membership(False)`)를
  그대로 부른다. 결정 124는 `Simulator`를 만든 직후 `run()` 전에 불렀다.
- 이 러너는 하네스(`run_episode` → `PedcaEnv.reset`) 위에서 돈다(결정 72·후속과 같은 측정). `PedcaEnv.reset`은 `Simulator(cfg)`를
  만든 다음 바로 첫 창(워밍업)을 돌리므로 그 사이에 끼울 자리가 없다. 그래서 (1) `PedcaEnv.reset`의 **코드 객체를 그대로** 쓰고
  전역 이름 `Simulator`만 "만들고 곧바로 `apply_off`를 거는 함수"로 묶은 env 하위 클래스를 만들고, (2) 하네스 `run_episode`의 코드
  객체를 그대로 쓰고 `PedcaEnv`만 그 하위 클래스로 묶는다(`cwds_be5._rebind`, 결정 72·BE5 러너와 같은 재묶기). 시뮬레이터·하네스
  파일은 고치지 않는다. `apply_off`가 만드는 상태는 `reset`이 원래 멤버(`original_pedca_members`)를 세기 전이므로 env가 보는
  "시나리오의 원래 멤버십"도 0이다 — 설정 단계 끔(`s3_static_intel(pedca=False)` = `intel_1144_config(pedca=False)`)과 같다.
- **설정 단계 끔과 같음**: 시험(`tests/test_off_arrival_confirm.py`)이 짧은 에피소드에서 t = 0 경로와 설정 단계 끔 경로(같은 빌더에
  `pedca=False`)의 지문·KPI·창 관측이 같음을 고정한다. 다른 것은 `config_summary`(설정의 기록 — t = 0 경로는 설정이 P-EDCA 켬이고
  행동으로 끈다)뿐이고 지문은 그것을 넣지 않는다(`harness.kpi.result_fingerprint`).

측정 — 결정 72·CWds 후속과 같다
------------------------------
에피소드 18 s, 워밍업 1 s, 측정 17 s(`cwds_screen.EPISODE_US`·`WARMUP_US`). 주 지표 = 최악 VO STA 조각 p95(16000 B 실험 E·F 코호트,
`burst_spread_measure.reconstruct`), BE 성공 모델 바이트(결정 44), 16000 B 묶음 완료 p95(결정 73 보조 지표,
`secondary.group_completion_p95_us`), DS-CTS 수신 이벤트(결정 35), `rl_series` 부가 파일.

OFF의 측정 함수는 결정 72 러너의 파생 measure 원문(`cwds_be_nopedca.derived_measure_source`: `cwds_screen.measure` 원문에서 끝 관측
활성 확인 한 줄만 `_expected_active`로 바꾼 것 — 끔이면 활성 P-EDCA 0을 요구)에서 **한 줄을 더** 바꾼다: 하네스 `run_episode`를
가져오는 줄(`RUN_EPISODE_IMPORT_LINE`)을 t = 0 끔 `run_episode`로. 두 줄 모두 원문에 정확히 한 번 있어야 하고(아니면 import에서
멈춘다) 시험이 선별 원문과의 차이가 그 두 줄뿐임을 고정한다. 전역 이름 다섯(`_policy_spec`·`_check_params`·`is_standard_item`·
`_expected_active`·`_capture`)과 바꾼 줄이 부르는 `_run_episode_t0`만 이 모듈 것으로 묶는다.

실행마다 끔 확인(어기면 그 실행은 실패) — 결정 72 확인을 t = 0부터로 옮긴 것
-----------------------------------------------------------------------
거부 0, 하네스 행동 0(정책 = 아무것도 안 함), t = 0 적용 기록(시각 0, 적용 전 멤버 = 활성 VO STA 전원, 적용 뒤 멤버 0, STA·AP BE
AIFSN 3), 설정 = 기본값(P-EDCA 스위치 켬·M4·EDCA VO 2/BE 3), **워밍업 창을 포함한 모든 창**의 창 끝 관측 P-EDCA 멤버·활성 멤버 0과
창 DS-CTS 송신 0, 측정 창마다 BSS EDCA AIFSN 전체 = 설정 값, BSS P-EDCA 여섯 필드 = 설정 기본(M4, dsr_min 0), BSS CW·TXOP·수명 =
설정 값, AP 자기 뷰 AIFSN 전체 = `ap_edca`, AP CW·TXOP·수명 = `ap_edca`, AP 말고 자기 뷰를 가진 STA 없음, 채널 기록 전체(0 s부터)의
DS-CTS 프레임 0·P-EDCA 경로 프레임 0, 끝 시점 모든 노드 EDCA AIFSN VO 2/BE 3·non-AP P-EDCA 여섯 필드·호환 플래그 꺼짐·멤버 0. 측정
뒤에 결정 72 점검 계수(DS-CTS 이벤트·송신, P-EDCA TXOP, 구간 DS-CTS, RL 칸의 DS-CTS 송신자·P-EDCA TXOP 완료)를 **0 s부터** 세어 모두
0이어야 한다(`off_activity_t0`).

관문(본실험 전) — CWds 후속 기록과 정확히
----------------------------------------
M4의 펼쳐 넣기 두 조건(`16000B-vo12_be12-spread`·`16000B-vo12_be0-spread`) seed 4–8 = 10회를 계획 순서 맨 앞(`gate` 묶음)에 두고,
CWds 후속(결정 49·51) 같은 작업의 기록(`task-067..071`, `task-077..081`)과 정확히 같아야 한다(`compat`, CPython). 비교 규칙 =
후속 러너의 선별 재실행 비교(`cwds_followup.compare_replay`): 결과 전체(`task` 빼고)를 잎마다 정확히(합 유래 실수만 상대 1e-12),
작업의 물리 축, RL 부가 파일. 참조 폴더는 후속 기록 JSON만 담았을 수 있으므로 RL 부가 파일은 **압축 바이트로** 맞댄다 — 새 RL
부가 내용의 실행 식별(`task_id`·`task_key`)을 참조 작업 것으로 바꿔 같은 규칙(`cwds_screen.gzip_json_bytes`, mtime 0·level 6)으로
압축한 바이트가 참조 기록의 `rl_series.sha256`·`bytes`와 같아야 한다. gzip 머리의 OS 바이트(RFC 1952 §2.3.1, 오프셋 9)는
인터프리터마다 다르게 쓰여(PyPy 0x13, CPython 3.14 0xff — 2026-11-20 확인, 압축 본문은 같음) 내용과 무관하므로 그 한 바이트만
뺀다. 참조 폴더에 RL 부가 파일 자체가 있으면 잎 비교도 더한다. `run`은 이 관문의 PASS 보고 없이는 관문 밖 작업을 배정하지 않는다.

사전 등록 비교(통계 — CPython만, 결정 42)
-----------------------------------------
조건마다 `OFF − M4`(seed 4–8 짝, Student t df 4 CI95 — `cwds_followup.paired`·`T95_DF4` = 2.7764…, 반올림 2.776): 짝 차이, 이득 %
= (M4 평균 − OFF 평균) / M4 평균 × 100(양수 = OFF가 낮음), BE 바이트 비(OFF / M4)·seed별 비·BE 바이트 짝 차이, 16000 B 묶음 완료
p95 짝 차이·이득 %. 같은 줄에 결정 72 seed 1–3 값(그 요약의 M4 = 선별 기록, OFF+BE3 = 1 s 끔)을 싣고, 결정 49·51 분류(후속 러너
`classify` 그대로: 선택 단계 = 결정 72 seed 1–3 평균 짝 차이의 부호)를 붙인다. 판정 문장은 쓰지 않는다. 다중 비교 보정 없음.

안전장치
--------
계획 `experiments/plans/off_arrival_confirm/plan.json`은 `make_plan()`의 바이트(`plan_bytes`)와 같아야 하고(`load_plan`), 실제 실행
(`run`) 전에 계획과 실행 소스(`pedca_sim/**/*.py` + `SOURCE_FILES`)가 **HEAD에 커밋돼** 있어야 한다(`committed_plan`·
`committed_sources`). 실행기·교차 확인은 후속 러너의 코드 객체를 그대로 쓰고(`cwds_followup.run_tasks`·`execute_task`·
`crosscheck`) 계획·관문·측정 이름만 이 모듈 것으로 묶는다 — 계획 SHA·소스 SHA 고정, 작업자 앞뒤 소스 확인, 재개, 실패 기록,
`STOP` 파일, `status.json`, 실행 잠금(`run.lock`), RL 부가 파일, 관문 강제. `summarize`는 세 파일(`summary.json`·`items.csv`·
`summary.md`)을 한 벌로 쓴다(JSON이 마지막 — 동반 SHA).

명령: `plan` → (`run --dry-run`) → `run --subset gate` → `compat` → `run` → (PyPy 본실행이면 `run --subset cpython-crosscheck`
(CPython, 다른 폴더) → `crosscheck`) → `summarize`. 정확한 명령은 experiments/README.md "기본 P-EDCA 대 끔 — 투입 방식 확인
(결정 125)". `run`은 PyPy에서도 돈다. `compat`·`crosscheck`·`summarize`는 CPython에서만 돈다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`cwds_followup`·`cwds_be5`·`cwds_be_nopedca`(모두 표준 라이브러리만)만
import한다. 시뮬레이터와 결정 124 러너는 함수 안에서만 import한다.
"""
from __future__ import annotations

import __future__ as future_flags
import argparse
import csv
import functools
import io
import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_be5 as cb  # noqa: E402  (재묶기 도구 — 읽기·호출만)
from experiments import cwds_be_nopedca as cn  # noqa: E402  (결정 72 러너 — 파생 measure·확인 부품, 읽기·호출만)
from experiments import cwds_followup as cf  # noqa: E402  (후속 러너 — 실행기·통계·분류, 읽기·호출만)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 측정 본체, 읽기·호출만)

#: 완료 기록 형식 — `cwds_screen.validate_completion`·`load_records`를 그대로 쓰므로 같은 값이어야 한다.
FORMAT = cs.FORMAT
EXPERIMENT = "off_arrival_confirm"
DECISION = "DECISIONS.md 결정 125 (2026-11-20)"
#: 맥락 결정: 20(독립 seed 4–8 방식), 35(DS-CTS 수신 이벤트), 42(통계는 CPython), 44(BE 바이트), 49·51(분류), 72(seed 1–3 대조),
#: 73(묶음 완료 보조 지표), 83(메뉴 끔 항목), 124(t = 0 끔 경로).
CONTEXT_DECISIONS = ["20", "35", "42", "44", "49", "51", "72", "73", "83", "124"]
DEFAULT_PLAN = REPO / "experiments" / "plans" / EXPERIMENT / "plan.json"
DEFAULT_OUT = REPO / "experiments" / "results" / EXPERIMENT
SEEDS = cf.SEEDS_C
EPISODE_US = cs.EPISODE_US
WARMUP_US = cs.WARMUP_US
MEASURE_US = EPISODE_US - WARMUP_US
#: 측정 창 수(1 s 창, [1, 18) s).
WINDOWS = MEASURE_US // 1_000_000
AP_ID = cf.AP_ID
CONDITIONS = ("16000B-vo12_be12-burst", "16000B-vo12_be12-spread", "16000B-vo12_be0-burst", "16000B-vo12_be0-spread")
M4 = cs.M4
#: 메뉴 K = 15 끔 항목의 표기(`MENU_V2_BE_OFF.labels[OFF]`, 결정 83) = 결정 72 `OFF+BE3` = 결정 124 `nopedca_be3`(시험이 고정).
OFF = cn.OFF_BE3
M4_MODE = "param"
OFF_MODE = "pedca_off_t0"
ITEMS = (M4, OFF)
ITEM_MODES = {M4: M4_MODE, OFF: OFF_MODE}
NAMES = {M4: "M4", OFF: "OFF"}
#: 기본 EDCA AIFSN(AGILE OFF 표, STA·AP) — OFF의 BE AIFSN 3은 이 값 그대로다(`menu.BE_AIFSN_DEFAULT`).
EDCA_DEFAULT_AIFSN = dict(cn.EDCA_DEFAULT_AIFSN)
BE_AIFSN = cn.BE_AIFSN_DEFAULT
FIXED_EDCA_FIELDS = cn.FIXED_EDCA_FIELDS
#: 관문 — M4 펼쳐 넣기 두 조건 × seed 4–8 = CWds 후속 C1·C2의 기준 작업(결정 49).
GATE_CONDITIONS = ("16000B-vo12_be12-spread", "16000B-vo12_be0-spread")
#: CPython 교차 확인(결정 42 방식) — 새 경로(OFF t = 0)만, BE가 있는 조건·없는 조건 하나씩.
CROSSCHECK_SPECS = (
    dict(condition="16000B-vo12_be12-spread", item=OFF, seed=4),
    dict(condition="16000B-vo12_be0-burst", item=OFF, seed=5),
)
#: 관문 비교에서 같아야 하는 작업의 물리 축(`cwds_followup.compare_replay`와 같은 목록).
PHYSICAL_AXES = ("size", "composition", "arrival", "be_mode", "condition", "item", "mode", "seed", "episode_us", "warmup_us")
RL_IDENTITY_KEYS = cf.RL_IDENTITY_KEYS
#: gzip 머리의 OS 바이트 위치(RFC 1952 §2.3.1: ID1 ID2 CM FLG MTIME(4) XFL OS).
GZIP_OS_BYTE = 9
#: 결정 72 요약에서 읽는 칸 이름(그 러너의 표기).
D72_M4, D72_OFF = cn.M4, cn.OFF_BE3
D72_SEEDS = tuple(cs.SEEDS)
#: `cwds_screen.measure` 원문에서 OFF용으로 바꾸는 둘째 줄(첫째는 결정 72의 `cn.ACTIVE_CHECK_LINE`).
RUN_EPISODE_IMPORT_LINE = "    from pedca_sim.harness import run_episode\n"
RUN_EPISODE_REPLACEMENT = "    run_episode = _run_episode_t0()\n"
#: 파생 measure에서 이 모듈 함수로 묶는 전역 이름(선별 measure가 실제로 부른다 — 시험이 고정).
REBOUND_MEASURE_NAMES = ("_policy_spec", "_check_params", "is_standard_item", "_capture")
#: 벽시계 추정용 실행 1회 비용(s) — 본실행 기계 PyPy 실측 최대값(7–10 작업자 동시). 출처(본실행 기록 사본
#: `experiments/results/mini_copy_20261105/`, git 밖): M4 = 선별 `cwds_screen_20261104`(seed 1–3, 묶음 두 조건)·후속
#: `cwds_followup_20261105`(seed 4–8, 펼쳐 두 조건, 관문 참조와 같은 작업), OFF = 결정 72 `cwds_be_nopedca_20261105`의
#: `nopedca_be3`(seed 1–3, 1 s 끔). t = 0 끔은 워밍업 1 s도 끈 채라 같은 크기로 본다(실측 아님 — 추정).
RUN_COST_S = {
    ("16000B-vo12_be12-burst", M4): 197, ("16000B-vo12_be12-spread", M4): 224,
    ("16000B-vo12_be0-burst", M4): 123, ("16000B-vo12_be0-spread", M4): 181,
    ("16000B-vo12_be12-burst", OFF): 202, ("16000B-vo12_be12-spread", OFF): 291,
    ("16000B-vo12_be0-burst", OFF): 202, ("16000B-vo12_be0-spread", OFF): 159,
}
SUMMARY_DIR = "summary"


def name_of(label: str) -> str:
    return NAMES[label]


# ======================================================================
# 작업 목록·계획 — 시뮬레이터 import 없이 만든다
# ======================================================================
def _task(cond: dict, item: str, seed: int) -> dict:
    return dict(kind="production", group="m4" if item == M4 else "off", size=cond["size"],
                composition=cond["composition"], arrival=cond["arrival"], be_mode=cond["be_mode"],
                condition=cs.condition_key(cond), item=item, mode=ITEM_MODES[item], seed=seed, episode_us=EPISODE_US,
                warmup_us=WARMUP_US)


def enumerate_tasks() -> list[dict]:
    """관문 10(M4 펼쳐 넣기 두 조건 × seed 4–8) → 나머지 30(조건 순, M4 → OFF, seed 순). 순서가 곧 배정 순서다."""
    conds = cf._conditions()
    tasks = [_task(conds[c], M4, s) for c in GATE_CONDITIONS for s in SEEDS]
    gate = {(t["condition"], t["item"], t["seed"]) for t in tasks}
    for c in CONDITIONS:
        for item in ITEMS:
            for s in SEEDS:
                if (c, item, s) not in gate:
                    tasks.append(_task(conds[c], item, s))
    keys = [(t["condition"], t["item"], t["seed"]) for t in tasks]
    if len(set(keys)) != len(keys) or len(tasks) != len(CONDITIONS) * len(ITEMS) * len(SEEDS):
        raise ValueError("작업 목록이 조건 4 × 항목 2 × seed 5 = 40이 아니다")
    for index, task in enumerate(tasks):
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def subsets(tasks) -> dict:
    """`gate` = 관문 10(계획 맨 앞), `production` = 나머지 30, `default` = 전부 40(인자 없는 `run`),
    `cpython-crosscheck` = 교차 확인 2."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    gate = ids(lambda t: t["item"] == M4 and t["condition"] in GATE_CONDITIONS)
    cross = []
    for spec in CROSSCHECK_SPECS:
        match = ids(lambda t: (t["condition"], t["item"], t["seed"]) == (spec["condition"], spec["item"], spec["seed"]))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    return {"gate": gate, "production": ids(lambda t: t["task_id"] not in gate), "default": ids(lambda t: True),
            "cpython-crosscheck": cross}


def make_plan() -> dict:
    """호스트·결과 경로·커밋과 무관한 사전 고정 설계(결정 125). 계획 파일은 이 값의 `plan_bytes`와 바이트가 같아야 한다."""
    tasks = enumerate_tasks()
    return dict(
        format=FORMAT, experiment=EXPERIMENT, decision=DECISION, context_decisions=list(CONTEXT_DECISIONS),
        question=("기본 P-EDCA(M4)와 P-EDCA 끔(OFF)의 최악 VO STA 조각 p95 순서가 16000 B VO 묶음의 투입 방식(묶음 도착 대 "
                  "펼쳐 넣기)에 따라 뒤집히는 것이 독립 seed 4–8에서도 나타나는가"),
        conditions=list(CONDITIONS), seeds=list(SEEDS), episode_us=EPISODE_US, warmup_us=WARMUP_US,
        measure_us=MEASURE_US, windows=WINDOWS, rl_bin_us=cs.BIN_US,
        items={
            M4: dict(name="M4", mode=M4_MODE, pedca="D2.0 Table 37-1 default (a2_cw7-7_ds0_p1_q2)",
                     application=("cwds_followup.measure -> cwds_screen.measure unchanged: default config, one "
                                  "ParamAction(pedca=M4 six fields) at the first decision (1 s), values equal to the "
                                  "config default")),
            OFF: dict(name="OFF", mode=OFF_MODE, edca_be_aifsn=BE_AIFSN,
                      same_as="agent.menu.MENU_V2_BE_OFF OFF (decision 83) = cwds_be_nopedca OFF+BE3 (decision 72) = "
                              "default_inefficiency nopedca_be3 (decision 124)",
                      application=("t = 0: Simulator created inside PedcaEnv.reset, then default_inefficiency.apply_off "
                                   "(all-BSS apply_params(EDCA BE 3) -> AP STA-scope apply_params(EDCA BE 3) -> "
                                   "_set_pedca_membership(False) for every non-AP STA) before the first window; "
                                   "PedcaEnv.reset and harness run_episode code objects reused with Simulator / "
                                   "PedcaEnv rebound; no harness action afterwards (DefaultPolicy)"))},
        run_count=len(tasks), tasks=tasks, subsets=subsets(tasks),
        measure=("M4: cwds_screen.measure as is. OFF: cwds_be_nopedca.derived_measure_source() (active check -> "
                 "_expected_active, 0 P-EDCA members when off) with one more line replaced ("
                 + RUN_EPISODE_IMPORT_LINE.strip() + " -> t = 0 off run_episode); _policy_spec/_check_params/"
                 "is_standard_item/_capture rebound to this runner"),
        params_check_off=("no rejection, no harness action, t = 0 record (clock 0, members before = active VO STAs, "
                          "members after 0, STA/AP BE AIFSN 3), config = default (P-EDCA switch on, M4, EDCA VO 2/BE 3); "
                          "every window from window 0: end-of-window num_pedca = num_active_pedca = 0 and window "
                          "ds_transmitted = 0; every measured window: BSS EDCA AIFSN (all ACs) = config, BSS P-EDCA six "
                          "fields = M4 (dsr_min 0), BSS " + "/".join(FIXED_EDCA_FIELDS) + " = config, AP own view "
                          "AIFSN (all ACs) and " + "/".join(FIXED_EDCA_FIELDS) + " = ap_edca, no non-AP STA with its own "
                          "view; channel trace from 0 s: no DS-CTS frame, no P-EDCA path frame; end state of all nodes "
                          "(EDCA AIFSN VO 2/BE 3, P-EDCA six fields M4, compat flag off, membership 0); after measure, "
                          "decision 72 sanity counts from 0 s all 0 (off_activity_t0)"),
        config_off_equivalence=("t = 0 path == config-stage off (s3_static_intel(pedca=False), same builder) in "
                                "fingerprint, KPI and window observations (tests/test_off_arrival_confirm.py, short "
                                "episode); config_summary differs by design"),
        gate=dict(
            subset="gate", conditions=list(GATE_CONDITIONS), item=M4, seeds=list(SEEDS),
            reference=("cwds_followup production records (part C, group indep, item M4) of the same condition and seed: "
                       "task-067..071 (16000B-vo12_be12-spread seeds 4-8), task-077..081 (16000B-vo12_be0-spread "
                       "seeds 4-8); reference folder and its followup_plan.json are CLI arguments, read only"),
            rule=("result except 'task' exact leaf by leaf (sum-derived floats rel 1e-12, cwds_screen.compare_fields); "
                  "task physical axes " + ", ".join(PHYSICAL_AXES) + " equal; rl_series: identity keys "
                  + ", ".join(RL_IDENTITY_KEYS) + " set to the reference task's, gzip bytes (cwds_screen."
                  "gzip_json_bytes) equal to the reference rl_series sha256 and bytes with the gzip header OS byte "
                  "(offset 9, RFC 1952 2.3.1) ignored; when the reference folder holds the rl_series file, also leaf "
                  "by leaf except identity keys"),
            enforcement="run refuses tasks outside the gate subset without a PASS compat report of this plan"),
        comparisons=dict(
            pair="per condition: OFF - M4 (item OFF, reference M4)",
            paired="same seed 4-8 differences, mean and Student t CI95 df 4 (cwds_followup.paired)",
            t95_df4=cf.T95_DF4, t95_df4_rounded=2.776,
            gain_pct="(M4_mean - OFF_mean) / M4_mean * 100 (positive = OFF lower p95)",
            be=("mean(OFF BE bytes) / mean(M4 BE bytes); per-seed ratios; paired CI95 of the BE byte difference OFF - "
                "M4 (conditions with BE STAs)"),
            group_completion="16000 B worst VO STA group completion p95: paired difference OFF - M4, CI95, gain %",
            decision72=("seed 1-3 values side by side from cwds_be_nopedca summary.json conditions[c].values (M4 = "
                        "screen records, nopedca_be3 = OFF+BE3 switched off at 1 s): estimates CI95 df 2, paired "
                        "difference OFF - M4, gain %, BE ratio, group completion difference"),
            multiplicity="4 pre-registered comparisons, no adjustment, individual CI95"),
        classification=dict(
            rule="cwds_followup.classify (decisions 49, 51) applied as in cwds_followup.comparison_row",
            selection_direction="sign of the decision 72 seed 1-3 mean paired difference OFF - M4",
            reproduced=f"{cf.CLASS_REPRODUCED}: same direction AND seed 4-8 paired CI95 excludes 0",
            direction_only=f"{cf.CLASS_DIRECTION_ONLY}: same direction AND CI95 includes 0",
            opposite=f"{cf.CLASS_OPPOSITE}: opposite direction AND CI95 excludes 0",
            undetermined=(f"{cf.CLASS_UNDETERMINED}: opposite direction AND CI95 includes 0, OR a mean difference of "
                          "exactly 0 (seed 4-8 or seed 1-3)"),
            labels=list(cf.CLASSES),
            note=("selection stage OFF was switched off at 1 s (decision 72), this run switches off at t = 0 "
                  "(decision 125); the classification compares directions only")),
        primary="worst VO STA fragment p95, E/F cohort (burst_spread_measure.reconstruct)",
        be_metric="BE success model bytes (STA+AP) in [warmup, episode) (decision 44)",
        secondary="worst VO STA group completion p95 (secondary.group_completion_p95_us; decision 73)",
        ds_cts_event="decision 35 (cwds_screen.ds_cts_events)",
        selection="no re-selection on new seeds; only the pre-registered pairs",
        wording="differences, CI95 and the mechanical classification only; no verdict text (interpretation = author)",
    )


def plan_bytes(value=None) -> bytes:
    """계획 파일의 바이트(정렬된 들여쓰기 JSON + 줄바꿈). 사람이 diff로 읽을 수 있게 들여쓴다."""
    return (json.dumps(make_plan() if value is None else value, ensure_ascii=False, indent=2, sort_keys=True,
                       allow_nan=False) + "\n").encode("utf-8")


def write_plan(path=DEFAULT_PLAN) -> dict:
    """계획 파일을 쓴다. 이미 있으면 바이트가 같아야 한다(덮어쓰지 않는다)."""
    path = Path(path)
    data = plan_bytes()
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"기존 계획이 make_plan()과 다르다(덮어쓰지 않는다): {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        cf._write_bytes_atomic(path, data)
    return json.loads(data)


def load_plan(path) -> dict:
    """계획 파일 = `make_plan()`의 바이트. 한 바이트라도 다르면 거부한다."""
    data = Path(path).read_bytes()
    if data != plan_bytes():
        raise ValueError("plan.json이 결정 125의 사전 고정 설계(make_plan)와 바이트가 다르다")
    return json.loads(data)


def plan_sha(plan) -> str:
    """실행 계획(사전 고정 설계 + 계보 `git_commit`·`source_sha`)의 SHA — 선별·후속 러너와 같은 정의(`cs.plan_sha`). 계보의
    커밋은 계획·소스를 마지막으로 바꾼 커밋이라 문서만 바꾼 커밋이 뒤에 생겨도 같다(재개 가능)."""
    return cs.plan_sha(plan)


def plan_file_sha(plan_path=None) -> str:
    """계획 파일(사전 고정 설계) 바이트의 SHA256."""
    return cs.sha(Path(plan_path).read_bytes() if plan_path else plan_bytes())


SOURCE_FILES = (
    "experiments/off_arrival_confirm.py", "experiments/cwds_be_nopedca.py", "experiments/cwds_be5.py",
    "experiments/cwds_followup.py", "experiments/cwds_screen.py", "experiments/burst_spread_inputs.py",
    "experiments/burst_spread_measure.py", "experiments/default_inefficiency.py", "experiments/oracle_grid.py",
    "experiments/density_judgment.py", "experiments/density_crosscheck.py", "experiments/density_seed48.py",
)


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + 결정 72 러너(파생 measure 원문·확인 부품) + BE5 러너(재묶기) +
    후속 러너(실행기) + 선별 러너(측정 본체) + 측정 부품 둘 + 결정 124 러너(`apply_off`)와 그것이 import하는 넷."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def git(*args) -> bytes:
    return subprocess.run(("git", *args), cwd=REPO, check=True, capture_output=True).stdout


def committed_sources(sources) -> None:
    """실행 소스가 HEAD에 그대로 커밋돼 있어야 한다(약화 금지)."""
    for name, digest in sources.items():
        try:
            data = git("show", f"HEAD:{name}")
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"실행 소스가 HEAD에 없다: {name}; 먼저 커밋해야 한다") from exc
        if cs.sha(data) != digest:
            raise ValueError(f"실행 소스가 HEAD와 다르다: {name}; 먼저 커밋해야 한다")


def committed_plan(path, sources) -> str:
    """계획 바이트가 HEAD에 커밋돼 있어야 실제로 돌린다. 반환 = 계획·실행 소스를 마지막으로 바꾼 커밋(그 커밋의 트리가 지금
    계획·소스와 같다 — 문서만 바꾼 뒤 커밋이 생겨도 재개 때 같은 값)."""
    path = Path(path).resolve()
    try:
        relative = path.relative_to(REPO).as_posix()
    except ValueError as exc:
        raise ValueError(f"계획이 저장소 밖에 있다: {path}") from exc
    try:
        committed = git("show", f"HEAD:{relative}")
    except subprocess.CalledProcessError as exc:
        raise ValueError("plan.json을 실행 전에 커밋해야 한다(HEAD에 없음)") from exc
    if committed != path.read_bytes():
        raise ValueError("plan.json을 실행 전에 커밋해야 한다(HEAD와 다름)")
    commit = git("log", "-1", "--format=%H", "--", relative, *sorted(sources)).decode().strip()
    if len(commit) != 40 or any(ch not in "0123456789abcdef" for ch in commit):
        raise ValueError("계획·소스의 커밋을 찾지 못했다")
    return commit


def runtime_plan(path) -> dict:
    """실제 실행용 계획 = 사전 고정 설계 + 계보(커밋·소스 SHA). 계획과 소스가 HEAD에 커밋돼 있어야 한다."""
    plan = load_plan(path)
    sources = source_hashes()
    committed_sources(sources)
    return dict(plan, git_commit=committed_plan(path, sources), source_sha=sources)


def output_plan(path, output) -> dict:
    """분석용 계획 = 사전 고정 설계 + 그 결과 폴더 매니페스트의 계보(실행 때 고정한 커밋·소스 SHA). 매니페스트의 계획 SHA가
    그 계보로 다시 만든 실행 계획의 SHA와 같아야 한다."""
    manifest = cs.read_json(Path(output) / "manifest.json")
    if (manifest.get("experiment"), manifest.get("format")) != (EXPERIMENT, FORMAT):
        raise ValueError("결과 폴더 매니페스트가 이 실험의 것이 아니다")
    plan = dict(load_plan(path), git_commit=manifest["git_commit"], source_sha=manifest["source_sha"])
    if manifest.get("plan_sha") != plan_sha(plan):
        raise ValueError("결과 폴더 매니페스트가 이 계획의 것이 아니다")
    return plan


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


def estimate(plan, ids, workers) -> dict:
    """벽시계 추정(s, 실행 없음). `ideal_s` = 실행 비용 합 / 작업자, `rounds_s` = 계획 순서로 작업자 수만큼씩 묶은 라운드마다
    가장 긴 실행의 합(꼬리 포함 상한). 비용은 `RUN_COST_S`(본실행 기계 PyPy 실측 최대값 — 상수 주석)."""
    if workers < 1:
        raise ValueError("workers는 1 이상")
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    costs = [RUN_COST_S[(tasks[i]["condition"], tasks[i]["item"])] for i in ids]
    rounds = sum(max(costs[k:k + workers]) for k in range(0, len(costs), workers))
    total = sum(costs)
    return dict(model="RUN_COST_S: main run machine PyPy measured maxima per (condition, item) at 7-10 concurrent workers",
                tasks=len(ids), workers=workers, cpu_s=total, ideal_s=total / workers, rounds_s=rounds,
                ideal_min=total / workers / 60, rounds_min=rounds / 60)


# ======================================================================
# OFF t = 0 실행 — 시뮬레이터 import는 함수 안에서만
# ======================================================================
def _check_off_task(task) -> None:
    if task.get("item") != OFF or task.get("mode") != OFF_MODE:
        raise ValueError(f"OFF t = 0 작업이 아니다: {task.get('item')!r} {task.get('mode')!r}")


def simulator_off_at_start(cfg):
    """`Simulator(cfg)`를 만들고 곧바로(t = 0, 첫 창 전) 결정 124의 `apply_off`를 건 뒤 돌려준다. 적용 기록을
    `sim.off_at_start`에 남긴다(확인용 — 시뮬레이터 상태·RNG에 닿지 않는다)."""
    from experiments import default_inefficiency as di
    from pedca_sim.simulator import Simulator

    sim = Simulator(cfg)
    before = sorted(s.id for s in sim.stations if not s.is_ap and s.pedca_enabled)
    di.apply_off(sim)
    be_sta, be_ap = di.be_aifsn_views(sim)
    sim.off_at_start = dict(clock_us=sim.clock, members_before=before,
                            members_after=sorted(s.id for s in sim.stations if s.pedca_enabled),
                            be_aifsn_sta=be_sta, be_aifsn_ap=be_ap, menu_label=di.OFF)
    return sim


_T0_CACHE: dict = {}


def _rebind(fn, name, **names):
    """`cwds_be5._rebind`(코드 객체 그대로, 실제로 부르는 전역 이름만 바꿈) + 모듈 표시만 이 모듈로."""
    new = cb._rebind(fn, name, **names)
    new.__module__ = __name__
    return new


def t0_env_class():
    """`PedcaEnv` 하위 클래스: `reset`은 `PedcaEnv.reset`의 코드 객체 그대로, 전역 `Simulator`만 `simulator_off_at_start`."""
    if "env" not in _T0_CACHE:
        from pedca_sim.agent.env import PedcaEnv

        reset = _rebind(PedcaEnv.reset, "reset", Simulator=simulator_off_at_start)
        reset.__qualname__ = "PedcaEnvOffAtStart.reset"
        _T0_CACHE["env"] = type("PedcaEnvOffAtStart", (PedcaEnv,), dict(
            reset=reset, __module__=__name__,
            __doc__="P-EDCA 끔을 t = 0에 건 env — reset의 시뮬레이터 생성 직후 apply_off(결정 124 경로)."))
    return _T0_CACHE["env"]


def _run_episode_t0():
    """하네스 `run_episode`의 코드 객체 그대로, 전역 `PedcaEnv`만 `t0_env_class()`."""
    if "run_episode" not in _T0_CACHE:
        from pedca_sim.harness import runner

        _T0_CACHE["run_episode"] = _rebind(runner.run_episode, "run_episode_t0", PedcaEnv=t0_env_class())
    return _T0_CACHE["run_episode"]


def policy_spec_off(task):
    """OFF는 하네스 행동이 없다(끔은 t = 0에 이미 걸렸다) — 아무것도 안 하는 P0 정책, 이름 = 항목 표기."""
    from pedca_sim.harness import DefaultPolicy, PolicySpec

    _check_off_task(task)
    return None, PolicySpec(task["item"], DefaultPolicy, enforce_standard_actions=False)


def standard_off(label: str) -> bool:
    """측정 구간 값이 표준 인코딩 안인가 — 결정 72 러너의 `OFF+BE3` 판단 그대로(EDCA BE AIFSN 3, P-EDCA 여섯 필드 = M4)."""
    if label != OFF:
        raise ValueError(f"OFF가 아니다: {label!r}")
    return cn.standard_control(label)


def expected_active_off(task, num_vo, num_be) -> dict:
    """끝 관측 확인 기대값 — 끔이면 활성 P-EDCA 0(결정 72 `expected_active`의 끔 쪽)."""
    _check_off_task(task)
    return dict(num_active_sta=num_vo + num_be, num_active_pedca=0)


def capture_off(env, num_vo) -> dict:
    """선별 `_capture` + t = 0 적용 기록과 env가 본 원래 멤버."""
    out = cs._capture(env, num_vo)
    out["off_at_start"] = getattr(env.sim, "off_at_start", None)
    out["original_pedca_members"] = sorted(env.original_pedca_members)
    return out


def check_params_off(task, scenario, ep, captured, action) -> dict:
    """결정 72 러너 `check_params_control`의 끔 확인을 t = 0부터로 옮긴 것(모듈 독스트링). 어기면 ValueError."""
    from pedca_sim.agent.menu import parse_combo_label

    _check_off_task(task)
    if action is not None:
        raise ValueError("OFF t = 0에는 하네스 행동이 없어야 한다")
    combo = parse_combo_label(cn.PEDCA_DEFAULT_ITEM)
    warmup = task["warmup_us"]
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    if any(d["applied"] for d in decisions) or ep.kpi["actions_applied"] != 0:
        raise ValueError("OFF t = 0에 하네스 행동이 적용됐다")
    if scenario.window_us != warmup:
        raise ValueError("워밍업이 첫 창 하나가 아니다")
    if captured["ap_ids"] != [AP_ID]:
        raise ValueError(f"AP id가 {AP_ID}가 아니다: {captured['ap_ids']}")
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    stations = captured["stations"]
    active_vo = [s for s in stations if not s["is_ap"] and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active_vo) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    # ---- t = 0 적용 기록 ----
    t0 = captured.get("off_at_start")
    if not isinstance(t0, dict):
        raise ValueError("t = 0 적용 기록이 없다(끔이 env 생성 경로에 닿지 않았다)")
    if (t0["clock_us"] != 0 or t0["members_after"] != [] or t0["members_before"] != [s["id"] for s in active_vo]
            or (t0["be_aifsn_sta"], t0["be_aifsn_ap"]) != (BE_AIFSN, BE_AIFSN) or t0["menu_label"] != OFF):
        raise ValueError(f"t = 0 적용 기록이 기대와 다르다: {t0}")
    if captured["original_pedca_members"] != []:
        raise ValueError("env가 본 원래 P-EDCA 멤버가 0이 아니다(끔이 reset의 원래 멤버 셈보다 늦었다)")
    # ---- 설정(= 끄기 전) ----
    (bss_cfg,) = scenario.build(task["seed"]).bss
    if bss_cfg.ap_edca is None:
        raise ValueError("AP가 자기 EDCA(ap_edca)를 쓰지 않는 설정이다")
    config_aifsn, config_ap_aifsn = cn._view(bss_cfg.edca.aifsn), cn._view(bss_cfg.ap_edca.aifsn)
    if {ac: config_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN or \
            {ac: config_ap_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN:
        raise ValueError("설정의 EDCA AIFSN VO·BE가 기본값(VO 2/BE 3)이 아니다")
    want_bss, want_ap = dict(config_aifsn, BE=BE_AIFSN), dict(config_ap_aifsn, BE=BE_AIFSN)
    fixed_bss = {k: cn._view(getattr(bss_cfg.edca, k)) for k in FIXED_EDCA_FIELDS}
    fixed_ap = {k: cn._view(getattr(bss_cfg.ap_edca, k)) for k in FIXED_EDCA_FIELDS}
    summary = ep.config_summary
    if ({ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN
            or {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN
            or summary["pedca_aifsn"] != [combo["aifsn"]] or summary["legacy_ds_slot_aifsn"] != [False]
            or summary["agile_mode"] != "off" or summary["pedca_enabled"] != [True]
            or summary["num_pedca"] != [num_vo]
            or {k: getattr(bss_cfg.pedca, k) for k in combo} != combo or bss_cfg.pedca.dsr_min != 0):
        raise ValueError("설정 값이 기본값(P-EDCA 스위치 켬·M4·EDCA VO 2/BE 3·VO 전원 P-EDCA)이 아니다")
    # ---- 창마다(워밍업 창 포함) ----
    post = cn._post_window_observations(ep)
    first = next(d for d in decisions if d["decided"])
    window_members = [(first["obs"]["num_pedca"], first["obs"]["num_active_pedca"])]
    window_ds = [decisions[0]["window_kpi"]["ds_transmitted"]]
    measured = [d for d in decisions if d["decided"]]
    for d in measured:
        w = d["window"]
        obs = post[w]
        window_members.append((obs["num_pedca"], obs["num_active_pedca"]))
        window_ds.append(d["window_kpi"]["ds_transmitted"])
        info = d["info"]
        view = info["bss_params"][0]
        if info["aifsn"] != want_bss or view["aifsn"] != want_bss:
            raise ValueError(f"창 {w}: BSS EDCA AIFSN 불일치 {info['aifsn']}")
        if info["pedca_aifsn"] != combo["aifsn"] or view["pedca"] != combo:
            raise ValueError(f"창 {w}: BSS P-EDCA 불일치 {view['pedca']}")
        for key in FIXED_EDCA_FIELDS:
            if view[key] != fixed_bss[key]:
                raise ValueError(f"창 {w}: BSS EDCA {key}가 설정 값과 다르다")
        entries = info["sta_params"]
        if any(e["sta_id"] != AP_ID for e in entries):
            raise ValueError(f"창 {w}: AP 말고 자기 뷰를 가진 STA가 있다")
        if len(entries) != 1 or "edca" not in entries[0] or "pedca" in entries[0] or \
                entries[0]["edca"]["aifsn"] != want_ap:
            raise ValueError(f"창 {w}: AP EDCA AIFSN 불일치")
        for key in FIXED_EDCA_FIELDS:
            if entries[0]["edca"][key] != fixed_ap[key]:
                raise ValueError(f"창 {w}: AP EDCA {key}가 ap_edca와 다르다")
    if len(window_members) != len(decisions) or any(m != (0, 0) for m in window_members):
        raise ValueError(f"창 끝 P-EDCA 멤버(전체, 활성)가 0이 아닌 창이 있다: {window_members}")
    if any(x != 0 for x in window_ds):
        raise ValueError(f"DS-CTS 송신이 있는 창: {window_ds}")
    # ---- 채널 기록(0 s부터) ----
    trace = captured.get("trace")
    ds_frames = pedca_frames = None
    if trace is not None:
        ds_times = sorted(f.start_time for f in trace.frames if f.kind == "ds_cts")
        pedca_times = sorted(f.start_time for f in trace.frames if f.via_pedca)
        if ds_times or pedca_times:
            raise ValueError(f"P-EDCA를 t = 0에 껐는데 DS-CTS {len(ds_times)}·P-EDCA 경로 {len(pedca_times)} 프레임"
                             f"(첫 시각 {(ds_times + pedca_times)[:5]} us)")
        ds_frames, pedca_frames = len(ds_times), len(pedca_times)
    # ---- 끝 시점 ----
    for s in stations:
        if s["edca_aifsn"] != EDCA_DEFAULT_AIFSN:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN 불일치 {s['edca_aifsn']}")
        if s["pedca_member"]:
            raise ValueError(f"노드 {s['id']}: P-EDCA를 껐는데 끝에 멤버다")
        if s["is_ap"]:
            continue
        if {k: s["pedca"][k] for k in combo} != combo or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA 파라미터가 설정 기본값과 다르다 {s['pedca']}")
        if s["legacy_ds_slot_aifsn"] is not False:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그가 켜져 있다")
    ap_station = [s for s in stations if s["is_ap"]]
    return dict(mode=OFF_MODE, item=task["item"], pedca_off=True, be_aifsn=BE_AIFSN, applied_at_us=0,
                t0=dict(t0), expected=dict(bss_edca_aifsn=want_bss, ap_edca_aifsn=want_ap, pedca=combo,
                                           membership="off from t = 0"),
                config=dict(edca_aifsn=dict(EDCA_DEFAULT_AIFSN), pedca=combo, legacy_ds_slot_aifsn=False,
                            num_pedca=num_vo, pedca_enabled=True),
                windows_checked=len(measured), windows_with_warmup=len(window_members),
                fixed_fields_checked=list(FIXED_EDCA_FIELDS),
                window_num_pedca=[m[0] for m in window_members],
                window_num_active_pedca=[m[1] for m in window_members], window_ds_transmitted=window_ds,
                ds_cts_frames_from_t0=ds_frames, pedca_path_frames_from_t0=pedca_frames,
                pedca_members_final=sum(1 for s in stations if s["pedca_member"]),
                sta_edca_aifsn=active_vo[0]["edca_aifsn"], ap_edca_aifsn=ap_station[0]["edca_aifsn"],
                sta_pedca_aifsn=active_vo[0]["pedca"]["aifsn"], legacy_ds_slot_aifsn=False,
                final_pedca_params={str(s["id"]): {k: s["pedca"][k] for k in combo} for s in active_vo})


def derived_measure_source() -> tuple[str, int]:
    """결정 72 파생 원문(`cn.derived_measure_source`, 활성 확인 한 줄 바꿈)에서 `run_episode` import 줄을 더 바꾼 원문과 첫 줄
    번호. 그 줄이 정확히 한 번이 아니면 멈춘다."""
    text, first = cn.derived_measure_source()
    if text.count(RUN_EPISODE_IMPORT_LINE) != 1:
        raise RuntimeError("cwds_screen.measure 원문에 run_episode import 줄이 정확히 한 번 있지 않다 — 선별 measure가 바뀌었다")
    return text.replace(RUN_EPISODE_IMPORT_LINE, RUN_EPISODE_REPLACEMENT), first


def _derive_measure():
    """원문(두 줄 바꿈)을 선별 파일 이름·줄 번호 그대로 컴파일하고, 선별 모듈 전역 사본에 이 러너의 함수를 묶는다."""
    text, first = derived_measure_source()
    code = compile("\n" * (first - 1) + text, cs.__file__, "exec",
                   flags=future_flags.annotations.compiler_flag, dont_inherit=True)
    namespace = dict(vars(cs))
    namespace.update(_policy_spec=policy_spec_off, _check_params=check_params_off, is_standard_item=standard_off,
                     _capture=capture_off, _expected_active=expected_active_off, _run_episode_t0=_run_episode_t0)
    exec(code, namespace)  # noqa: S102 — 선별 파일 원문(계획이 SHA를 고정)만 실행한다
    fn = namespace["measure"]
    fn.__name__ = fn.__qualname__ = "measure_off_t0"
    fn.__module__ = __name__
    fn.__doc__ = ("OFF t = 0 측정 — cwds_screen.measure 원문에서 활성 확인 줄(결정 72)과 run_episode import 줄만 바꾼 것, "
                  "정책·확인·표준 표시·포착은 이 러너의 것.")
    return fn


_MEASURE_OFF = _derive_measure()


def off_activity_counts(result, rl) -> dict:
    """결정 72 점검 계수(`cwds_be_nopedca.sanity_counts`)를 0 s부터 센 것 — 모두 0이어야 한다."""
    pc, mech, bins = result["params_check"], result["mechanism"], rl["bins"]
    return dict(
        params_ds_cts_frames=pc["ds_cts_frames_from_t0"], params_pedca_path_frames=pc["pedca_path_frames_from_t0"],
        window_num_pedca_max=max(pc["window_num_pedca"]), window_num_active_pedca_max=max(pc["window_num_active_pedca"]),
        window_ds_transmitted_sum=sum(pc["window_ds_transmitted"]),
        ds_cts_events=mech["ds_cts"]["events"], ds_cts_transmissions=mech["ds_cts_transmissions"],
        pedca_txops=mech["pedca_txop_successes"] + mech["pedca_txop_failures"],
        phase_ds_transmitted=result["phase_kpi"]["ds_transmitted"], episode_ds_transmitted=result["kpi"]["ds_transmitted"],
        final_num_active_pedca=result["active"]["num_active_pedca"], rl_num_active_pedca=rl["num_active_pedca"],
        rl_ds_cts_senders=sum(bins["ds_cts_senders"]), rl_ds_cts_events=sum(bins["ds_cts_events"]),
        rl_pedca_txop_completions=sum(bins["vo_txop_success_pedca"]) + sum(bins["vo_txop_failure_pedca"]))


def measure(task: dict, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """작업 하나. M4 = CWds 후속 measure 그대로(→ 선별 measure), OFF = t = 0 파생 measure + 0 s부터 점검 계수."""
    if task["mode"] == M4_MODE:
        if task["item"] != M4:
            raise ValueError(f"M4 작업이 아니다: {task['item']!r}")
        return cf.measure(task, trace=trace)
    if task["mode"] != OFF_MODE:
        raise ValueError(f"알 수 없는 방식 {task['mode']!r}")
    result, rl, timing = _MEASURE_OFF(task, trace=trace)
    if rl is not None:
        counts = off_activity_counts(result, rl)
        if any(v != 0 for v in counts.values()):
            raise ValueError(f"P-EDCA를 t = 0에 껐는데 활동 계수가 0이 아니다: {counts}")
        result["off_activity_t0"] = counts
    return result, rl, timing


def _worker(args):
    task, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


# ======================================================================
# 관문 — CWds 후속 기록과 정확히
# ======================================================================
class Reference:
    """CWds 후속 계획(`followup_plan.json`)과 M4 seed 4–8 기록 폴더(읽기만). 기록은 `<dir>/<task_id>.json`(복사본) 또는
    `<dir>/tasks/<task_id>.json`(결과 폴더 그대로). RL 부가 파일은 있으면 `<dir>/rl_series/<task_id>.json.gz`."""

    def __init__(self, directory, plan_path=None) -> None:
        self.dir = Path(directory)
        self.plan_path = Path(plan_path) if plan_path else self.dir / "followup_plan.json"
        self.plan = cf.load_plan(self.plan_path)
        self.plan_sha = cf.plan_sha(self.plan)
        self.index = {}
        for t in self.plan["tasks"]:
            if t["kind"] == "production" and t["group"] == "indep" and t["item"] == M4:
                self.index[(t["condition"], t["seed"])] = t

    def task(self, condition, seed) -> dict:
        task = self.index.get((condition, seed))
        if task is None:
            raise ValueError(f"후속 계획에 M4 독립 seed 작업이 없다: {condition} seed {seed}")
        return task

    def path(self, task_id) -> Path:
        for candidate in (self.dir / f"{task_id}.json", self.dir / "tasks" / f"{task_id}.json"):
            if candidate.is_file():
                return candidate
        raise ValueError(f"참조 기록 파일이 없다: {task_id} ({self.dir})")

    def record(self, condition, seed) -> tuple[dict, str]:
        """(검증한 기록, 파일 SHA256). 기록은 후속 계획의 같은 작업·계획 SHA·결과 SHA·실행 계보여야 한다."""
        task = self.task(condition, seed)
        path = self.path(task["task_id"])
        record = cs.read_json(path)
        cs.validate_completion(record, task, self.plan_sha, self.plan["source_sha"])
        return record, cs.file_sha(path)

    def rl(self, record):
        """참조 폴더에 RL 부가 파일이 있고 기록의 SHA와 같으면 그 내용, 없으면 None(압축 바이트 비교만)."""
        path = self.dir / record["rl_series"]["path"]
        if path.is_file() and cs.file_sha(path) == record["rl_series"]["sha256"]:
            return cs.read_gzip_json(path)
        return None


def rl_gzip_matches(new_rl, ref_task, ref_info) -> dict:
    """새 RL 부가 내용의 실행 식별을 참조 작업 것으로 바꿔 같은 규칙으로 압축한 바이트가 참조 기록의 SHA·크기와 같은가.
    gzip 머리 OS 바이트(오프셋 `GZIP_OS_BYTE`)만 뺀다(인터프리터마다 다르게 쓰고 내용과 무관)."""
    data = bytearray(cs.gzip_json_bytes(dict(new_rl, task_id=ref_task["task_id"], task_key=ref_task["task_key"])))
    own_os = data[GZIP_OS_BYTE]
    matched = None
    if len(data) == ref_info["bytes"]:
        for os_byte in [own_os] + [b for b in range(256) if b != own_os]:
            data[GZIP_OS_BYTE] = os_byte
            if cs.sha(bytes(data)) == ref_info["sha256"]:
                matched = os_byte
                break
    return dict(equal=matched is not None, bytes=len(data), reference_bytes=ref_info["bytes"], own_os_byte=own_os,
                reference_os_byte=matched)


def compare_reference(new_result, new_rl, ref_record, ref_rl=None) -> list[dict]:
    """관문 비교 행(`cwds_followup.compare_replay`와 같은 규칙 + RL 압축 바이트). 모든 행의 `equal`이 참이어야 한다."""
    old_result = ref_record["result"]
    rows = cs.compare_fields("result", cf._without(new_result, ("task",)), cf._without(old_result, ("task",)))
    rows += cs.compare_fields("task", {k: new_result["task"][k] for k in PHYSICAL_AXES},
                              {k: old_result["task"][k] for k in PHYSICAL_AXES})
    gz = rl_gzip_matches(new_rl, ref_record["task"], ref_record["rl_series"])
    rows.append(dict(field="rl_series.gzip_sha256(identity keys = reference, gzip OS byte ignored)", mode="exact",
                     equal=gz["equal"], new=gz, old=dict(ref_record["rl_series"])))
    if ref_rl is not None:
        rows += cs.compare_fields("rl_series", cf._without(new_rl, RL_IDENTITY_KEYS),
                                  cf._without(ref_rl, RL_IDENTITY_KEYS))
    return rows


def compat_one(task, record, output, reference: Reference) -> dict:
    if not cs._rl_ok(output, record):
        raise ValueError(f"RL 부가 파일 누락·불일치: {task['task_id']}")
    new_rl = cs.read_gzip_json(Path(output) / record["rl_series"]["path"])
    ref, ref_file_sha = reference.record(task["condition"], task["seed"])
    ref_rl = reference.rl(ref)
    rows = compare_reference(record["result"], new_rl, ref, ref_rl)
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], condition=task["condition"], item=task["item"], seed=task["seed"],
                reference_task_id=ref["task"]["task_id"], reference_result_sha=ref["result_sha"],
                reference_file_sha256=ref_file_sha, reference_rl_content_compared=ref_rl is not None,
                new_result_sha=record["result_sha"],
                fingerprint_equal=record["result"]["fingerprint"] == ref["result"]["fingerprint"],
                primary_equal=record["result"]["primary"] == ref["result"]["primary"],
                compared_fields_by_mode=modes, equal=not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=record["runtime"].get("python_implementation"),
                reference_interpreter=ref["runtime"].get("python_implementation"))


def run_compat(plan_path, output, reference_dir, report=None, reference_plan=None) -> tuple[int, dict]:
    """관문 비교. 반환 (종료 코드, 보고): 0 = PASS, 1 = 불일치·오류, 3 = 아직 관문 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = output_plan(plan_path, output)
    gate = plan["subsets"]["gate"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    records = cs.load_records(plan, output, gate, require_all=False)
    reference = Reference(reference_dir, reference_plan)
    comparisons, errors = [], []
    for tid in gate:
        if tid not in records:
            continue
        try:
            comparisons.append(compat_one(tasks[tid], records[tid], output, reference))
        except Exception as exc:
            errors.append(dict(task_id=tid, error=repr(exc)))
    missing = [tid for tid in gate if tid not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status, checked_utc=cs.utc_now(),
                 targets=len(gate), compared=len(comparisons), missing=missing, mismatched=mismatched, errors=errors,
                 reference=dict(dir=str(reference.dir.resolve()), plan=str(reference.plan_path.resolve()),
                                plan_sha=reference.plan_sha, plan_file_sha256=cs.file_sha(reference.plan_path)),
                 rule=plan["gate"]["rule"], comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(관문 10 전부 비교·일치). `output`을 주면 그 폴더의 관문 기록이 보고가 비교한 기록과
    같아야 한다(다른 폴더의 보고로 건너뛰지 못하게)."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comparisons = report.get("comparisons", [])
    if not (report.get("status") == "PASS" and report.get("experiment") == EXPERIMENT
            and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comparisons if c.get("equal")) == sorted(plan["subsets"]["gate"])
            and len(comparisons) == len(plan["subsets"]["gate"])):
        return False
    if output is not None:
        for c in comparisons:
            record_path = Path(output) / "tasks" / f"{c['task_id']}.json"
            if record_path.exists() and cs.read_json(record_path).get("result_sha") != c.get("new_result_sha"):
                return False
    return True


def _check_gate_report(compat, plan, records) -> dict:
    """summarize 전: compat가 이 계획의 PASS이고 그 뒤 관문 기록이 바뀌지 않았다."""
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan) or \
            compat.get("experiment") != EXPERIMENT:
        raise ValueError("관문 compat가 PASS가 아니거나 다른 계획의 보고다")
    seen = {c["task_id"]: c for c in compat["comparisons"]}
    if sorted(seen) != sorted(plan["subsets"]["gate"]) or not all(c["equal"] for c in seen.values()):
        raise ValueError("compat가 관문 작업 전부를 같다고 확인하지 않았다")
    for tid, c in seen.items():
        if records[tid]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {tid}")
    return dict(status="PASS", checked_utc=compat["checked_utc"], reference=compat["reference"],
                compared=[dict(task_id=c["task_id"], condition=c["condition"], seed=c["seed"],
                               reference_task_id=c["reference_task_id"], reference_result_sha=c["reference_result_sha"],
                               fingerprint_equal=c["fingerprint_equal"], primary_equal=c["primary_equal"],
                               reference_rl_content_compared=c["reference_rl_content_compared"],
                               compared_fields_by_mode=c["compared_fields_by_mode"])
                          for c in sorted(seen.values(), key=lambda c: c["task_id"])])


# ======================================================================
# summarize — 통계(CPython)
# ======================================================================
def series(results, seeds) -> dict:
    """seed 순 결과 → 값 열(`cwds_followup._series` + 묶음 완료 p95). seed는 각 결과가 스스로 적은 값이어야 한다."""
    if [r["seed"] for r in results] != list(seeds):
        raise ValueError("결과의 seed가 기대 순서와 다르다")
    out = cf._series(results, seeds)
    out["group_completion"] = [r["secondary"]["group_completion_p95_us"] for r in results]
    return out


def d72_series(summary, condition, label) -> dict:
    """결정 72 요약 `conditions[c].values[label]` → 값 열(seed 1–3)."""
    values = summary["conditions"][condition]["values"][label]
    if list(values["seeds"]) != list(D72_SEEDS):
        raise ValueError(f"결정 72 요약의 seed가 1–3이 아니다: {condition} {label}")
    return dict(seeds=list(values["seeds"]), primary=list(values["primary"]), be_bytes=list(values["be_bytes"]),
                group_completion=list(values["group_completion"]))


def load_d72(path) -> tuple[dict, str]:
    """결정 72 요약(읽기만) — 실험 이름·조건·두 칸이 있어야 한다. 반환 (요약, 파일 SHA256)."""
    data = Path(path).read_bytes()
    summary = json.loads(data)
    if summary.get("experiment") != cn.EXPERIMENT:
        raise ValueError("결정 72(cwds_be_nopedca) 요약이 아니다")
    for c in CONDITIONS:
        values = summary.get("conditions", {}).get(c, {}).get("values", {})
        if D72_M4 not in values or D72_OFF not in values:
            raise ValueError(f"결정 72 요약에 {c}의 M4·OFF+BE3 칸이 없다")
    return summary, cs.sha(data)


def _group(off, m4) -> dict:
    """묶음 완료 p95 — 둘 다 값이 있으면 추정·짝 차이·이득 %(아니면 None 칸)."""
    if any(v is None for v in off + m4):
        return dict(off=None, m4=None, delta=None, gain_pct=None)
    eo, em = cf.estimate(off), cf.estimate(m4)
    return dict(off=eo, m4=em, delta=cf.paired(off, m4), gain_pct=(em["mean"] - eo["mean"]) / em["mean"] * 100)


def comparison_row(condition, v_off, v_m4, d_off, d_m4) -> dict:
    """조건 하나의 사전 등록 비교 줄: seed 4–8 OFF − M4(`cwds_followup.comparison_row`, 선택 단계 = 결정 72 seed 1–3) +
    묶음 완료 p95 + 결정 72 seed 1–3 같은 통계(나란히)."""
    if v_off["seeds"] != v_m4["seeds"] or list(v_off["seeds"]) != list(SEEDS):
        raise ValueError("OFF·M4의 seed가 4–8 짝이 아니다")
    if d_off["seeds"] != d_m4["seeds"]:
        raise ValueError("결정 72 OFF·M4의 seed가 짝이 아니다")
    has_be = cf.has_be_condition(condition)
    row = cf.comparison_row("confirm", condition, OFF, M4, v_off, v_m4, has_be, selection=(d_off, d_m4))
    row.update(item_name=name_of(OFF), reference_name=name_of(M4), warmup_item="pedca_off_from_t0",
               warmup_reference="default", group=_group(v_off["group_completion"], v_m4["group_completion"]))
    d72 = cf.comparison_row("decision72", condition, OFF, M4, dict(d_off, be_txops=[0] * 3, ds_cts_events=[0] * 3,
                                                                   ds_cts_received_events=[0] * 3),
                            dict(d_m4, be_txops=[0] * 3, ds_cts_events=[0] * 3, ds_cts_received_events=[0] * 3), has_be)
    row["decision72"] = dict(seeds=d72["seeds"], off_estimate=d72["item_estimate"], m4_estimate=d72["reference_estimate"],
                             delta=d72["delta"], gain_pct=d72["gain_pct"], be_off_mean=d72["be_item_mean"],
                             be_m4_mean=d72["be_reference_mean"], be_ratio=d72["be_ratio"],
                             be_seed_ratios=d72["be_seed_ratios"], be_delta=d72["be_delta"],
                             group=_group(d_off["group_completion"], d_m4["group_completion"]),
                             off_application="1 s scoped action (decision 72), warmup with P-EDCA on")
    return row


def build_rows(records, d72) -> tuple[list, dict]:
    by = {}
    for r in records.values():
        t = r["task"]
        by[(t["condition"], t["item"], t["seed"])] = r["result"]
    rows, values = [], {}
    for c in CONDITIONS:
        v_m4 = series([by[(c, M4, s)] for s in SEEDS], SEEDS)
        v_off = series([by[(c, OFF, s)] for s in SEEDS], SEEDS)
        d_m4, d_off = d72_series(d72, c, D72_M4), d72_series(d72, c, D72_OFF)
        rows.append(comparison_row(c, v_off, v_m4, d_off, d_m4))
        values[c] = {"M4": v_m4, "OFF": v_off, "decision72_M4": d_m4, "decision72_OFF": d_off}
    return rows, values


def off_checks(records) -> dict:
    """OFF 기록의 끔 확인 집계(서술 — 실행마다 이미 확인했다)."""
    rows = [r["result"] for r in records.values() if r["task"]["item"] == OFF]
    pcs = [r["params_check"] for r in rows]
    return dict(runs=len(rows), windows_checked=sorted({pc["windows_checked"] for pc in pcs}),
                windows_with_warmup=sorted({pc["windows_with_warmup"] for pc in pcs}),
                t0_members_before=sorted({len(pc["t0"]["members_before"]) for pc in pcs}),
                activity_nonzero=sum(1 for r in rows if any(v != 0 for v in r["off_activity_t0"].values())))


def summarize(plan_path, output, d72_summary, *, compat_path=None, crosscheck_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = output_plan(plan_path, output)
    records = cs.load_records(plan, output, plan["subsets"]["default"])
    compat_file = Path(compat_path or Path(output) / "compat.json")
    gate = _check_gate_report(cs.read_json(compat_file), plan, records)
    interpreters = sorted({r["runtime"]["python_implementation"] for r in records.values()})
    if crosscheck_path is not None:
        cross = _check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    elif interpreters != ["CPython"]:
        raise ValueError(f"CPython 밖 기록({interpreters})이 있으면 CPython 교차 확인 보고(--crosscheck)가 필요하다")
    else:
        cross = None
    d72, d72_sha = load_d72(d72_summary)
    rows, values = build_rows(records, d72)
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), draft=True, decision=DECISION,
        note="저자 검토 전 초안. 결정 125 확인 실험 — 사전 등록 비교 그대로 계산, 판정 문장 없음(분류는 결정 49·51 규칙의 기계적 적용).",
        interpreter=cs.interpreter(), run_interpreters=interpreters,
        provenance=dict(compat_sha256=cs.file_sha(compat_file), gate=gate, crosscheck=cross,
                        decision72_summary=str(Path(d72_summary).resolve()), decision72_summary_sha256=d72_sha,
                        decision72_plan_sha=d72.get("plan_sha"), source_sha=plan["source_sha"],
                        git_commit=plan["git_commit"], module_sha=cs.file_sha(Path(__file__).resolve())),
        off_checks=off_checks(records),
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
        values=values, rows=rows)
    return write_summary_set(Path(summary_dir or Path(output) / SUMMARY_DIR), value)


CSV_COLUMNS = (
    "condition", "has_be", "seeds", "m4_mean_us", "m4_ci95_low_us", "m4_ci95_high_us", "m4_values_us",
    "off_mean_us", "off_ci95_low_us", "off_ci95_high_us", "off_values_us", "delta_mean_us", "delta_ci95_low_us",
    "delta_ci95_high_us", "gain_pct", "be_off_bytes_mean", "be_m4_bytes_mean", "be_ratio", "be_seed_ratios",
    "be_delta_mean_bytes", "be_delta_ci95_low_bytes", "be_delta_ci95_high_bytes", "group_m4_mean_us",
    "group_off_mean_us", "group_delta_mean_us", "group_delta_ci95_low_us", "group_delta_ci95_high_us",
    "group_gain_pct", "d72_m4_mean_us", "d72_off_mean_us", "d72_delta_mean_us", "d72_delta_ci95_low_us",
    "d72_delta_ci95_high_us", "d72_gain_pct", "d72_be_ratio", "d72_group_delta_mean_us", "selection_direction",
    "classification")


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    none = {"mean": None, "ci95": [None, None]}
    for r in rows:
        em, eo, d, d72 = r["reference_estimate"], r["item_estimate"], r["delta"], r["decision72"]
        bd, g, g72 = r["be_delta"] or none, r["group"], d72["group"]
        gd = g["delta"] or none
        writer.writerow({k: cf._cell(v) for k, v in dict(
            condition=r["condition"], has_be=r["has_be"], seeds=r["seeds"], m4_mean_us=em["mean"],
            m4_ci95_low_us=em["ci95"][0], m4_ci95_high_us=em["ci95"][1], m4_values_us=em["values"],
            off_mean_us=eo["mean"], off_ci95_low_us=eo["ci95"][0], off_ci95_high_us=eo["ci95"][1],
            off_values_us=eo["values"], delta_mean_us=d["mean"], delta_ci95_low_us=d["ci95"][0],
            delta_ci95_high_us=d["ci95"][1], gain_pct=r["gain_pct"], be_off_bytes_mean=r["be_item_mean"],
            be_m4_bytes_mean=r["be_reference_mean"], be_ratio=r["be_ratio"], be_seed_ratios=r["be_seed_ratios"],
            be_delta_mean_bytes=bd["mean"], be_delta_ci95_low_bytes=bd["ci95"][0], be_delta_ci95_high_bytes=bd["ci95"][1],
            group_m4_mean_us=(g["m4"] or {}).get("mean"), group_off_mean_us=(g["off"] or {}).get("mean"),
            group_delta_mean_us=gd["mean"], group_delta_ci95_low_us=gd["ci95"][0], group_delta_ci95_high_us=gd["ci95"][1],
            group_gain_pct=g["gain_pct"], d72_m4_mean_us=d72["m4_estimate"]["mean"],
            d72_off_mean_us=d72["off_estimate"]["mean"], d72_delta_mean_us=d72["delta"]["mean"],
            d72_delta_ci95_low_us=d72["delta"]["ci95"][0], d72_delta_ci95_high_us=d72["delta"]["ci95"][1],
            d72_gain_pct=d72["gain_pct"], d72_be_ratio=d72["be_ratio"],
            d72_group_delta_mean_us=(g72["delta"] or {}).get("mean"), selection_direction=r["selection_direction"],
            classification=r["classification"]).items()})
    return buffer.getvalue()


def _est(est) -> str:
    return "—" if est is None else f"{cf._ms(est['mean'])} ({cf._ms(est['ci95'][0])}, {cf._ms(est['ci95'][1])})"


def markdown(value) -> str:
    """사람이 읽는 표(한국어). `summary.json`만으로 다시 만들 수 있다. 판정 문장 없음."""
    lines = [f"# 기본 P-EDCA(M4) 대 끔(OFF) — 투입 방식 확인 (결정 125) — 초안", "",
             f"- 계획 SHA `{value['plan_sha']}`, 실행 인터프리터 {', '.join(value['run_interpreters'])}, "
             f"통계 {value['interpreter']['python_implementation']} {value['interpreter']['python_version']}",
             f"- 관문: M4 펼쳐 넣기 두 조건 seed 4–8 = CWds 후속 기록과 정확히 같음 "
             f"({len(value['provenance']['gate']['compared'])}건 PASS)",
             f"- OFF = P-EDCA 끔 + BE AIFSN 3, t = 0 적용(결정 124 경로). 결정 72 seed 1–3의 OFF+BE3는 1 s 적용이다.",
             f"- 지표: 최악 VO STA 조각 p95(ms). 차이 = OFF − M4(seed 짝), CI95 Student t(seed 4–8 df 4, seed 1–3 df 2). "
             f"이득 % = (M4 − OFF) / M4 × 100(양수 = OFF가 낮음).", "",
             "## 1. 주 지표 (seed 4–8, 결정 72 seed 1–3 나란히)", "",
             "| 조건 | M4 4–8 | OFF 4–8 | OFF − M4 4–8 | 이득 % | M4 1–3 | OFF 1–3 | OFF − M4 1–3 | 분류(결정 49·51) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in value["rows"]:
        d72 = r["decision72"]
        lines.append(f"| {r['condition']} | {_est(r['reference_estimate'])} | {_est(r['item_estimate'])} | "
                     f"{cf._dci(r['delta'])} | {cf._pct(r['gain_pct'])} | {_est(d72['m4_estimate'])} | "
                     f"{_est(d72['off_estimate'])} | {cf._dci(d72['delta'])} | {r['classification']} |")
    lines += ["", "## 2. BE 성공 바이트 (결정 44, BE STA가 있는 조건)", "",
              "| 조건 | BE 비 OFF/M4 4–8 | seed별 비 | BE 차이 MB (CI95) | BE 비 1–3 |", "|---|---|---|---|---|"]
    for r in value["rows"]:
        if not r["has_be"]:
            continue
        ratios = ", ".join(cf._num(x) for x in r["be_seed_ratios"])
        lines.append(f"| {r['condition']} | {cf._num(r['be_ratio'])} | {ratios} | {cf._mb(r['be_delta'])} | "
                     f"{cf._num(r['decision72']['be_ratio'])} |")
    lines += ["", "## 3. 16000 B 묶음 완료 p95 (결정 73 보조 지표)", "",
              "| 조건 | M4 4–8 | OFF 4–8 | OFF − M4 4–8 | 이득 % | OFF − M4 1–3 |", "|---|---|---|---|---|---|"]
    for r in value["rows"]:
        g, g72 = r["group"], r["decision72"]["group"]
        lines.append(f"| {r['condition']} | {_est(g['m4'])} | {_est(g['off'])} | "
                     f"{cf._dci(g['delta']) if g['delta'] else '—'} | {cf._pct(g['gain_pct'])} | "
                     f"{cf._dci(g72['delta']) if g72['delta'] else '—'} |")
    oc = value["off_checks"]
    lines += ["", "## 4. 끔 확인 집계", "",
              f"- OFF 실행 {oc['runs']}회, 측정 창 {oc['windows_checked']}, 워밍업 포함 창 {oc['windows_with_warmup']}, "
              f"t = 0 끄기 전 멤버 수 {oc['t0_members_before']}, 0 s부터 P-EDCA 활동 계수가 0이 아닌 실행 {oc['activity_nonzero']}회", "",
              "## 주석", "",
              "- 분류는 결정 49·51 규칙(`cwds_followup.classify`)을 기계적으로 적용한 것이다. 선택 단계 방향 = 결정 72 seed 1–3 평균 짝 "
              "차이(OFF − M4)의 부호.",
              "- 결정 72의 OFF+BE3는 워밍업 1 s를 P-EDCA 켬으로 돌고 1 s에 껐다. 이 실험의 OFF는 t = 0부터 끔이다.",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`.", ""]
    return "\n".join(lines)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일 한 벌 — CSV·MD를 먼저, 두 파일의 SHA를 실은 JSON을 마지막에 쓴다(JSON이 한 벌의 확정 표시)."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    cf._write_bytes_atomic(out / "items.csv", csv_body)
    cf._write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


# ======================================================================
# 실행기·교차 확인 — 후속 러너의 코드 객체 그대로, 계획·관문·측정 이름만 이 모듈 것으로
# ======================================================================
execute_task = _rebind(cf.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
run_tasks = _rebind(cf.run_tasks, "run_tasks", load_plan=runtime_plan, verify_sources=verify_sources,
                    plan_sha=plan_sha, gate_passed=gate_passed, _worker=_worker, execute_task=execute_task,
                    EXPERIMENT=EXPERIMENT, FORMAT=FORMAT)


def crosscheck(plan_path, dir_a, dir_b, report=None, subset="cpython-crosscheck") -> tuple[int, dict]:
    """본실행 폴더(a)와 CPython 폴더(b)의 교차 확인 — 후속 러너 `crosscheck` 코드 그대로, 계획은 a의 매니페스트 계보로.
    두 폴더의 매니페스트(계획 SHA·커밋·소스)가 같아야 한다(다른 소스로 돈 기록끼리 맞대지 않는다)."""
    cs.require_cpython("crosscheck")
    keys = ("experiment", "format", "plan_sha", "git_commit", "source_sha")
    a, b = (cs.read_json(Path(d) / "manifest.json") for d in (dir_a, dir_b))
    if {k: a.get(k) for k in keys} != {k: b.get(k) for k in keys}:
        raise ValueError("두 폴더의 매니페스트(계획·커밋·소스)가 다르다")
    fn = _rebind(cf.crosscheck, "crosscheck", load_plan=functools.partial(output_plan, output=dir_a),
                 plan_sha=plan_sha, EXPERIMENT=EXPERIMENT, FORMAT=FORMAT)
    return fn(plan_path, dir_a, dir_b, report, subset)


_check_crosscheck_report = cf._check_crosscheck_report
#: 이 모듈이 후속 러너에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "run_tasks": ("load_plan", "verify_sources", "plan_sha", "gate_passed", "_worker", "execute_task", "EXPERIMENT",
                  "FORMAT"),
}
#: `crosscheck`가 부를 때마다 다시 묶는 이름(계획 = a 폴더 매니페스트 계보).
REBOUND_CROSSCHECK = ("load_plan", "plan_sha", "EXPERIMENT", "FORMAT")


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 125 기본 P-EDCA 대 끔 — 투입 방식 확인 러너(seed 4–8)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 파일 쓰기(있으면 make_plan()과 바이트 대조)")
    p.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    r = sub.add_parser("run", help="작업 실행·재개(계획·소스가 HEAD에 커밋돼 있어야 함)")
    r.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    r.add_argument("--output", type=Path, default=DEFAULT_OUT)
    r.add_argument("--workers", type=int, default=12)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group()
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID(기본: default 묶음 = 전부, 계획 순서)")
    picked.add_argument("--subset", help="계획의 묶음(gate, production, default, cpython-crosscheck)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json) — gate 밖 작업의 전제")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    r.add_argument("--dry-run", action="store_true", help="실행 없이 벽시계 추정만")
    c = sub.add_parser("compat", help="관문: M4 펼쳐 넣기 seed 4–8 대 CWds 후속 기록(정확히)")
    c.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    c.add_argument("--output", type=Path, default=DEFAULT_OUT)
    c.add_argument("--reference", required=True, type=Path,
                   help="후속 M4 seed 4–8 기록 폴더(task-067..071·077..081, followup_plan.json; 읽기만)")
    c.add_argument("--reference-plan", type=Path, help="후속 plan.json(기본 <reference>/followup_plan.json)")
    c.add_argument("--report", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    x.add_argument("--a", required=True, type=Path, help="본실행 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    s = sub.add_parser("summarize", help="사전 등록 비교(CPython)")
    s.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    s.add_argument("--output", type=Path, default=DEFAULT_OUT)
    s.add_argument("--d72-summary", required=True, type=Path,
                   help="결정 72 cwds_be_nopedca summary.json(seed 1–3, 읽기만)")
    s.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
    s.add_argument("--crosscheck", type=Path, help="crosscheck 보고(PyPy 기록이 있으면 필수)")
    s.add_argument("--summary-dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = write_plan(args.plan)
        print(json.dumps(dict(plan=str(args.plan), plan_file_sha256=plan_file_sha(args.plan), run_count=value["run_count"]),
                         ensure_ascii=False))
        return 0
    if args.command == "run":
        if args.dry_run:
            plan = load_plan(args.plan)
            ids = cs.parse_task_ids(args.task_ids, plan, args.subset)
            print(json.dumps(dict(estimate(plan, ids, max(1, args.workers)), plan_file_sha256=plan_file_sha(args.plan)),
                             ensure_ascii=False))
            return 0
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.reference, args.report, args.reference_plan)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    value = summarize(args.plan, args.output, args.d72_summary, compat_path=args.compat,
                      crosscheck_path=args.crosscheck, summary_dir=args.summary_dir)
    print(json.dumps({r["condition"]: dict(delta_ms=r["delta"]["mean"] / 1000, classification=r["classification"])
                      for r in value["rows"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
