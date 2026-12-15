"""결정 72 — P-EDCA를 끈 상태의 일반 EDCA BE AIFSN 3 대 5 정적 대조 러너.

무엇을 하나
-----------
결정 72(2026-11-05, BE AIFSN을 기여로 넣되 "P-EDCA를 끈 상태에서 BE AIFSN 3 대 5를 정적으로 잰다")의 대조 실험이다.
BE AIFSN 3 → 5의 VO 지연 차이가 P-EDCA와 상관없이도 나타나는지, P-EDCA가 켜진 상태의 차이(M4+BE5 − M4, 결정 60 러너)와
얼마나 다른지를 같은 seed 짝으로 잰다. 차이의 크기와 CI만 적고 기전·인과는 말하지 않는다.

- **항목 둘**: `nopedca_be3`(보고 이름 `OFF+BE3`)·`nopedca_be5`(`OFF+BE5`). 둘 다 모든 non-AP STA의 P-EDCA 멤버십을 끄고(일반
  EDCA만), EDCA는 기본값에서 BE AIFSN만 3 또는 5다. BE AIFSN은 BE5 러너(`cwds_be5.py`)와 똑같이 STA(BSS 범위)와 AP(`ap_edca`,
  STA 범위)에 건다. P-EDCA 여섯 파라미터는 건드리지 않는다(설정 기본값 = M4 표기 그대로 — 멤버가 없으니 쓰이지 않는다).
- **본실험 54회** = 항목 2 × 선별 조건 9 × seed 1–3(결정 72 행의 "9조건 × 2 × seed 1–3 = 54회").
- **관문 `gate` 2회**(계획 순서 맨 앞, `compat` 전에 돌릴 수 있는 것 전부):
  - **재실행 1(판정, 묶음 `replay`)**: 선별 작업 M4(`a2_cw7-7_ds0_p1_q2`) 16000B-vo12_be12-spread seed 1을 **이 러너의 경로**(아래
    파생 measure + 이 러너의 정책·확인, 같은 범위 지정 행동에서 멤버십만 그대로 두고 BE AIFSN 3)로 다시 돌린다(표기
    `pedca_on_be3`, 보고 이름 `ON+BE3`, 관문 전용). 선별 기록과 결과·RL 부가 파일이 정확히 같아야 한다 — 실행 식별·행동 기술·확인
    요약만 다르고 행동 기술은 모양을 따로 본다. 같으면 (1) 파생 measure가 P-EDCA가 켜진 실행에서 선별 measure와 같고 (2) 범위 지정
    행동으로 BE AIFSN 3을 다시 거는 것은 궤적을 바꾸지 않으며 (3) 선별 뒤 시뮬레이터·측정이 바뀌지 않았다. 그러면 본실험 항목과
    이 관문 작업의 차이는 행동의 멤버십 칸(`pedca_enabled=False`)과 BE AIFSN 값뿐이다.
  - **점검 1(판정, 묶음 `sanity`)**: 본실험 작업 `nopedca_be3` 160B-vo12_be12-native seed 1을 앞당긴 것. 1 s 뒤 P-EDCA 활동이 전혀
    없어야 한다(DS-CTS 송신·이벤트 0, 측정 구간 P-EDCA TXOP 0, P-EDCA 경로 프레임 0, 1 s 뒤 칸의 P-EDCA TXOP 완료 0, 창마다
    멤버 0). **이 조건은 P-EDCA를 켜면 DS-CTS가 160 B 조성 중 가장 많다** — 선별 M4 같은 조건 seed 1의 측정 구간 값이 DS-CTS 송신
    4,315·이벤트 3,339·P-EDCA TXOP 1,664다(VO4·BE12는 621·557·347, VO12·BE0은 25·13·15). 그래서 점검의 0이 실제로 가르는 대조가
    된다. P-EDCA 끔의 주된 보장은 여전히 모든 실행의 확인(창 끝 멤버 0, 창 KPI·채널 기록의 1 s 뒤 DS-CTS 0 — 어기면 실패)이다.
    (깨뜨리기 검증 2026-11-05 발견 1에 따라 계획 전에 VO12·BE0 → VO12·BE12로 바꿨다. 검증자가 이 작업을 18 s로 돌려
    점검 계수가 모두 0임을 확인했다.)
- `run`은 관문 `compat` PASS 보고(재실행 일치 + 점검 통과) 없이는 `gate` 밖 작업을 배정하지 않는다(후속·BE5 러너와 같은 규칙).

P-EDCA를 끄는 방식 — 1 s 범위 지정 행동의 멤버십 칸(AS-2)
------------------------------------------------------
- 워밍업 [0, 1 s): 기본 설정(= 선별의 비AGILE 항목·M4·BE5 러너와 같음, P-EDCA 켜짐). 설정 단계에는 아무것도 넣지 않는다
  (`cwds_screen.build_scenario` 그대로).
- 1 s 첫 결정에 **범위 지정 행동 하나**: BSS 범위 `ParamAction(edca={"aifsn": {"BE": b}}, pedca_enabled=False)` + AP STA 범위
  `ParamAction(edca={"aifsn": {"BE": b}})`. 멤버십 칸은 `ParamAction.pedca_enabled`(행동 공간 확장 AS-2)이고, 시뮬레이터는 BSS 범위
  멤버십을 **non-AP STA에만** 적용한다(`Simulator.apply_params`, §37.2.2는 P-EDCA를 non-AP STA의 기능으로 둔다). 끄는 순간 short
  contention 중이던 STA는 `_exit_short_contention`으로 정식 종료되고 뽑아 둔 DS 슬롯은 지워진다(`Simulator._set_pedca_membership`)
  — 진행 중이던 TXOP은 끝까지 간다. 그래서 워밍업이 선별·BE5 러너와 같고 시뮬레이터를 고칠 필요가 없다.
- 설정 단계 경로(`num_pedca=0`)는 쓰지 않는다. 그 경로는 워밍업부터 P-EDCA가 꺼져 워밍업이 비교 대상(M4·M4+BE5)과 달라진다.
- 값의 근거: BE AIFSN 5 = AGILE 논문 Table 2(`cwds_be5.BE_AIFSN_ALT`), 기본 BE 3·VO 2 = AGILE OFF 표(`cwds_be5.EDCA_DEFAULT_AIFSN`).
  둘 다 §9.4.2.27 인코딩 안이다(non-AP STA AIFSN ≥ 2 — §10.23.2.4). 표준의 EDCA 갱신은 즉시 적용이 아니므로(REVmf §10.2.3.2) 결정
  38의 즉시 적용 학술 가정을 BE AIFSN에도 확장한다(결정 60 행). 멤버십은 인코딩되는 값이 아니라 부하 구성이다(`ParamAction` 독스트링).
- 실행마다 확인(아니면 그 실행은 실패로 기록): 거부 0, 1 s에 계획한 행동 하나, 워밍업 끝(1 s 관측)의 활성 P-EDCA STA = 활성 VO 수,
  측정 구간 **모든 창**에서 창 끝 관측의 P-EDCA 멤버 수·활성 멤버 수 = 0, 창의 DS-CTS 송신 = 0, BSS EDCA AIFSN 전체(VO·VI·BE·BK) =
  설정 값에서 BE만 바뀐 값, BSS P-EDCA 여섯 필드 = 설정 기본(M4, dsr_min 0), BSS CW·TXOP·수명 = 설정 값, AP 자기 뷰의 AIFSN 전체 =
  `ap_edca`에서 BE만 바뀐 값, AP CW·TXOP·수명 = `ap_edca`, AP 말고 자기 뷰를 가진 STA 없음. 채널 기록에서 1 s 뒤 시작한 DS-CTS
  프레임 = 0(있으면 그 시각과 함께 실패). 1 s 뒤 시작한 P-EDCA 경로 프레임(워밍업에 시작한 TXOP의 꼬리일 수 있다)은 수와 마지막
  시각을 기록하고 집계가 보고한다. 끝 시점: 모든 노드 EDCA AIFSN VO·BE, non-AP STA P-EDCA 여섯 필드·호환 플래그 꺼짐, P-EDCA 멤버
  0(AP 포함). 관문 재실행은 멤버십을 두므로 창마다 활성 멤버 = 활성 VO 수를 본다.

측정 — 선별과 같다(파생 measure, 한 줄만 다름)
-------------------------------------------
에피소드 18 s, 워밍업 1 s, 측정 17 s. 주 지표 = 최악 VO STA 조각 p95(16000 B는 실험 E·F 코호트, 160 B는 하네스 구간 KPI),
BE 성공 모델 바이트(결정 44), BE TXOP **시도** 수(보고만), 16000 B 묶음 완료 p95(결정 73의 필수 보조 지표 — 선별 경로의
`secondary.group_completion_p95_us`), DS-CTS 수신 이벤트(결정 35), `rl_series` 부가 파일.

`cwds_screen.measure`는 끝 관측의 활성 P-EDCA STA 수가 활성 VO 수와 같은지를 **식으로 고정해** 확인한다
(`num_active_pedca=num_vo`). P-EDCA를 끈 실행은 끝에 0이라 그 확인에 걸린다 — 1 s 행동이든 설정 단계든 같다. 그래서 이 러너는
`cwds_screen.measure`의 **원문**(`inspect.getsource`)에서 그 한 줄(`ACTIVE_CHECK_LINE`)만 `_expected_active(task, num_vo, num_be)`
호출로 바꿔 컴파일하고, 전역 이름 셋(`_policy_spec`·`_check_params`·`is_standard_item`)은 BE5 러너처럼 이 모듈 함수로 묶는다.
기대값은 P-EDCA 켬 = 선별과 같은 식(활성 VO 수), 끔 = 0이다(확인은 약해지지 않고 끈 실행에서 0을 요구한다). 원문에 그 줄이
정확히 한 번 있어야 하고(아니면 import에서 멈춘다), 시험이 두 원문의 차이가 그 한 줄뿐임을 고정한다. 관문 재실행이 P-EDCA 켬
실행에서 파생 measure = 선별 기록임을 보인다. `cwds_screen.py`는 고치지 않는다(선별·후속·BE5·S3 상한 계획이 그 SHA를 고정한다).
실행기(`run_tasks`·`execute_task`)와 `crosscheck`는 후속 러너의 코드 객체를 그대로 쓰고 계획·관문·측정 이름만 이 모듈 것으로
묶는다(BE5 러너와 같은 방식 — 계획 SHA·소스 SHA 고정, 재개, 실패 기록, `STOP`, `status.json`, 잠금, RL 부가 파일, 관문 강제).

P-EDCA 켬 쪽 기록(읽기만)
-------------------------
- **M4**(P-EDCA 켬, BE AIFSN 3) = 선별 기록(`cwds_followup.Screen`, summary45 `table`의 seed 값과 같아야 한다).
- **M4+BE5**(P-EDCA 켬, BE AIFSN 5) = BE5 러너 기록(`cwds_be5` 계획·결과 폴더, 그 폴더의 관문 compat PASS가 있어야 한다).
- 네 칸(M4·M4+BE5·OFF+BE3·OFF+BE5)의 워밍업은 모두 기본 설정이고, 1 s 행동만 다르다.

통계·보고(CPython만, 결정 42) — 인과를 말하지 않는다
---------------------------------------------------
조건마다(같은 seed 1–3 짝, `cwds_screen.paired_ci` = Student t df 2):
- **Δ_off = OFF+BE5 − OFF+BE3**: 짝 차이·CI95, 이득 % = (기준 − 항목) / 기준 × 100, BE 성공 바이트 비(평균 비, seed별 비)와 BE 바이트
  짝 차이 CI95, BE TXOP 시도(보고만), 16000 B 묶음 완료 p95의 짝 차이·CI95·이득 %.
- **Δ_on = M4+BE5 − M4**: 같은 통계.
- **상호작용 = Δ_on − Δ_off**: seed마다 (M4+BE5 − M4) − (OFF+BE5 − OFF+BE3)의 평균·CI95(주 지표, BE 바이트, 16000 B 묶음 완료).
- 네 칸의 p95 추정, BE 없는 조건의 OFF+BE3·OFF+BE5 지문 동일성(서술), P-EDCA 끔 확인 집계, 세 계획의 시뮬레이터 소스 SHA 비교(서술).

명령
----
`plan` → `run --subset gate` → `compat` → `run`(나머지) → `run --subset cpython-crosscheck`(CPython, 다른 폴더) → `crosscheck` →
`summarize` → `audit`. 정확한 명령은 experiments/README.md "P-EDCA 끈 BE AIFSN 대조 (결정 72)". `run`은 PyPy에서도 돈다.
`compat`·`crosscheck`·`summarize`·`audit`는 CPython에서만 돈다. 선별·BE5 기록은 CLI 인자로 받고 **읽기만** 한다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`cwds_followup`·`cwds_be5`(셋 다 표준 라이브러리만)만 import한다.
"""
from __future__ import annotations

import __future__ as future_flags
import argparse
import csv
import functools
import gzip
import hashlib
import inspect
import io
import json
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_be5 as cb  # noqa: E402  (BE5 러너 — 읽기·호출만)
from experiments import cwds_followup as cf  # noqa: E402  (후속 러너 — 읽기·호출만)
from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

#: 완료 기록 형식 — `cwds_screen.validate_completion`·`load_records`를 그대로 쓰므로 같은 값이어야 한다.
FORMAT = cs.FORMAT
EXPERIMENT = "cwds_be_nopedca"
#: 이 러너가 구현하는 저자 결정(DECISIONS.md 72, 2026-11-05). 맥락: 측정·지표·BE AIFSN 손잡이·실행 규칙.
DECISIONS = ["72"]
CONTEXT_DECISIONS = ["35", "42", "44", "60", "65", "70", "73"]
SEEDS = cs.SEEDS
EPISODE_US = cs.EPISODE_US
WARMUP_US = cs.WARMUP_US
#: 측정 구간 길이 [1 s, 18 s) — BE 처리율(Mbps) 환산용.
MEASURE_US = EPISODE_US - WARMUP_US
BSS_ID = cb.BSS_ID
AP_ID = cb.AP_ID
#: AGILE OFF 표 = 기본 설정의 EDCA AIFSN(STA·AP): VO 2, BE 3.
EDCA_DEFAULT_AIFSN = dict(cb.EDCA_DEFAULT_AIFSN)
BE_AIFSN_DEFAULT = cb.BE_AIFSN_DEFAULT
#: 결정 60·72의 BE AIFSN 5 — AGILE 논문 Table 2(HIGH·LOW 모두 BE 5).
BE_AIFSN_ALT = cb.BE_AIFSN_ALT
#: 설정 기본 P-EDCA 여섯 필드의 표기(= M4, BE5 러너의 워밍업 확인과 같다). P-EDCA를 끈 항목도 이 값은 그대로 둔다.
PEDCA_DEFAULT_ITEM = cs.M4
MODE = "be_control"
OFF_BE3 = "nopedca_be3"
OFF_BE5 = "nopedca_be5"
#: 관문 재실행 전용: 같은 행동 경로에서 멤버십은 그대로(P-EDCA 켬), BE AIFSN 3.
ON_BE3 = "pedca_on_be3"
ITEM_SPECS = {
    OFF_BE3: dict(pedca_off=True, be_aifsn=BE_AIFSN_DEFAULT),
    OFF_BE5: dict(pedca_off=True, be_aifsn=BE_AIFSN_ALT),
    ON_BE3: dict(pedca_off=False, be_aifsn=BE_AIFSN_DEFAULT),
}
#: 본실험 항목(보고 순서).
ITEMS = (OFF_BE3, OFF_BE5)
#: P-EDCA 켬 쪽 두 칸 — M4는 선별 기록, M4+BE5는 BE5 러너 기록.
M4 = cs.M4
M4_BE5 = cb.be_label(cs.M4, BE_AIFSN_ALT)
NAMES = {OFF_BE3: "OFF+BE3", OFF_BE5: "OFF+BE5", ON_BE3: "ON+BE3", M4: "M4", M4_BE5: "M4+BE5"}
#: 2×2 칸 순서(보고): (P-EDCA 켬, BE 3) · (켬, 5) · (끔, 3) · (끔, 5).
CELLS = (M4, M4_BE5, OFF_BE3, OFF_BE5)
CONDITIONS = [cs.condition_key(c) for c in cs.conditions()]
#: 관문 재실행(작업 지정) — 선별 작업 M4 하나를 이 러너 경로로.
REPLAY_SPEC = dict(condition="16000B-vo12_be12-spread", item=ON_BE3, screen_item=cs.M4, seed=1)
#: 관문 점검(작업 지정) — 본실험 작업 하나를 앞당긴다. P-EDCA를 켜면 DS-CTS가 가장 많은 160 B 조성(VO12·BE12,
#: 선별 M4 seed 1의 17 s에 DS-CTS 송신 4,315·이벤트 3,339·P-EDCA TXOP 1,664)을 골라, 끔에서 "1 s 뒤 0"이 실제로 가르는
#: 점검이 되게 한다(2026-11-05 판단 — 깨뜨리기 검증 발견 1: 처음의 VO12·BE0은 켜도 DS-CTS 25건뿐).
SANITY_SPEC = dict(condition="160B-vo12_be12-native", item=OFF_BE3, seed=1)
#: CPython 교차 확인 2개(결정 42 방식) — 16000 B·160 B 경로와 BE AIFSN 5·3 하나씩.
CROSSCHECK_SPECS = (
    dict(condition="16000B-vo12_be12-spread", item=OFF_BE5, seed=2),
    dict(condition="160B-vo4_be12-native", item=OFF_BE3, seed=3),
)
#: 행동이 건드리면 안 되는 EDCA 필드(AIFSN 말고).
FIXED_EDCA_FIELDS = cb.FIXED_EDCA_FIELDS
#: 관문 재실행 비교에서 빼는 결과 키 — 실행 식별·행동 기술·확인 요약(모양은 따로 확인).
REPLAY_EXCLUDED_KEYS = cb.REPLAY_EXCLUDED_KEYS
#: 재실행 비교에서 `task`의 물리 축(같아야 한다).
REPLAY_TASK_AXES = cb.REPLAY_TASK_AXES
#: RL 부가 파일에서 실행 식별만 다른 키.
RL_IDENTITY_KEYS = cb.RL_IDENTITY_KEYS
#: 파생 measure에서 이 러너 함수로 묶는 전역 이름(선별 measure가 이 이름들을 실제로 부른다 — 시험이 고정).
REBOUND_MEASURE_NAMES = ("_policy_spec", "_check_params", "is_standard_item")
#: `cwds_screen.measure` 원문에서 바꾸는 단 한 줄(끝 관측의 활성 STA 수 확인)과 바꾼 줄.
ACTIVE_CHECK_LINE = "    if active != dict(num_active_sta=num_vo + num_be, num_active_pedca=num_vo):\n"
ACTIVE_CHECK_REPLACEMENT = "    if active != _expected_active(task, num_vo, num_be):\n"
#: 측정 구간 창 수(1 s 창, [1, 18) s) — 실효 파라미터 확인 요약이 이 수여야 한다.
WINDOWS = (EPISODE_US - WARMUP_US) // 1_000_000
SUMMARY_DIR = "summary"
PART_OFF = "be5_minus_be3_pedca_off"
PART_ON = "be5_minus_be3_pedca_on"
PART_INTERACTION = "interaction_on_minus_off"
PARTS = (PART_OFF, PART_ON, PART_INTERACTION)


def name_of(label: str) -> str:
    return NAMES[label]


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이 만든다
# ======================================================================
def _task(kind, group, cond, item, seed, **extra) -> dict:
    spec = ITEM_SPECS[item]
    return dict(kind=kind, group=group, size=cond["size"], composition=cond["composition"], arrival=cond["arrival"],
                be_mode=cond["be_mode"], condition=cs.condition_key(cond), item=item, pedca_off=spec["pedca_off"],
                be_aifsn=spec["be_aifsn"], mode=MODE, seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US, **extra)


def enumerate_tasks() -> list[dict]:
    """관문 재실행 1 → 점검 1(본실험 작업을 앞당김) → 나머지 본실험 53. 순서가 곧 배정 순서다."""
    conds = cf._conditions()
    spec = REPLAY_SPEC
    tasks = [_task("check", "replay", conds[spec["condition"]], spec["item"], spec["seed"],
                   screen_item=spec["screen_item"])]
    sanity = (SANITY_SPEC["condition"], SANITY_SPEC["item"], SANITY_SPEC["seed"])
    tasks.append(_task("production", "control", conds[sanity[0]], sanity[1], sanity[2]))
    for c, cond in conds.items():
        for item in ITEMS:
            for seed in SEEDS:
                if (c, item, seed) != sanity:
                    tasks.append(_task("production", "control", cond, item, seed))
    keys = [(t["kind"], t["condition"], t["item"], t["seed"]) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("작업 목록에 같은 (종류, 조건, 항목, seed)가 둘 있다")
    for index, task in enumerate(tasks):
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def subsets(tasks) -> dict:
    """이름 붙은 작업 묶음. `gate` = compat 전에 돌릴 수 있는 것(재실행 1 + 점검 1, 계획 순서 맨 앞),
    `replay`·`sanity` = 관문 판정, `default` = 전부(인자 없는 `run`), `cpython-crosscheck` = 교차 확인 2."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    cross = []
    for spec in CROSSCHECK_SPECS:
        match = ids(lambda t: t["kind"] == "production"
                    and (t["condition"], t["item"], t["seed"]) == (spec["condition"], spec["item"], spec["seed"]))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    replay = ids(lambda t: t["group"] == "replay")
    sanity = ids(lambda t: t["kind"] == "production" and (t["condition"], t["item"], t["seed"]) == (
        SANITY_SPEC["condition"], SANITY_SPEC["item"], SANITY_SPEC["seed"]))
    return {"gate": replay + sanity, "replay": replay, "sanity": sanity, "default": ids(lambda t: True),
            "cpython-crosscheck": cross}


def design() -> dict:
    """계획에 고정하는 정의·규칙(결과 전 등록). summarize·audit가 이 값과 모듈 상수를 대조한다."""
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS),
        conditions=list(CONDITIONS), seeds=list(SEEDS), episode_us=EPISODE_US, warmup_us=WARMUP_US,
        measure_us=MEASURE_US, windows=WINDOWS, rl_bin_us=cs.BIN_US,
        items={k: dict(v) for k, v in ITEM_SPECS.items()}, production_items=list(ITEMS), names=dict(NAMES),
        cells=list(CELLS), pedca_default_item=PEDCA_DEFAULT_ITEM,
        be_aifsn=dict(default=BE_AIFSN_DEFAULT, alternative=BE_AIFSN_ALT,
                      source="AGILE paper Table 2 (AgileMode HIGH/LOW BE AIFSN 5); default = AGILE OFF table "
                             "(VO 2, BE 3)"),
        edca_default_aifsn=dict(EDCA_DEFAULT_AIFSN),
        application=("warmup [0, 1 s) = default config with P-EDCA on (as the screen's non-AGILE items, M4 and the BE5 "
                     "runner); one scoped action at the first decision (1 s): bss {0: ParamAction(edca={'aifsn': {'BE': "
                     "be_aifsn}}, pedca_enabled=False)}, sta {AP: ParamAction(edca={'aifsn': {'BE': be_aifsn}})}; "
                     "membership off for every non-AP STA (AS-2, Simulator.apply_params), P-EDCA six fields and every "
                     "other EDCA field unchanged; gate replay = same action without the membership field"),
        params_check=("every measured window: end-of-window observation num_pedca = num_active_pedca = 0, window "
                      "ds_transmitted = 0, BSS EDCA AIFSN (all ACs) = config with BE replaced, BSS P-EDCA six fields = "
                      "config default (M4, dsr_min 0), BSS " + "/".join(FIXED_EDCA_FIELDS) + " = config, AP own view "
                      "AIFSN (all ACs) = ap_edca with BE replaced, AP " + "/".join(FIXED_EDCA_FIELDS) + " = ap_edca, no "
                      "non-AP STA with its own view; channel trace: no DS-CTS frame starting at or after 1 s; P-EDCA "
                      "path frames starting at or after 1 s counted and reported; warmup end observation "
                      "num_active_pedca = active VO count; config time = default; end state of all nodes "
                      "(membership 0)"),
        measure=("cwds_screen.measure source with one line replaced (ACTIVE_CHECK_LINE -> _expected_active: "
                 "num_active_pedca = active VO count when P-EDCA is on, 0 when off); _policy_spec/_check_params/"
                 "is_standard_item rebound to this runner"),
        replay=dict(spec=dict(REPLAY_SPEC),
                    rule=("screen task (M4) re-run through this runner's path (derived measure, scoped action with BE "
                          "AIFSN 3 and no membership field): result except " + ", ".join(REPLAY_EXCLUDED_KEYS)
                          + " and rl_series except " + ", ".join(RL_IDENTITY_KEYS) + " exact (sum-derived floats rel "
                          "1e-12); task axes " + ", ".join(REPLAY_TASK_AXES) + " and screen item equal; applied "
                          "action shape checked (new: one scoped action at window 1 with BE AIFSN 3 for BSS and AP; "
                          "screen: one ParamAction at window 1 with the M4 P-EDCA fields)")),
        sanity=dict(spec=dict(SANITY_SPEC),
                    rule=("no P-EDCA activity at or after 1 s: params_check DS-CTS frames 0, P-EDCA path frames 0, "
                          "window num_pedca/num_active_pedca/ds_transmitted all 0; mechanism ds_cts events 0, "
                          "ds_cts_transmissions 0, P-EDCA TXOP successes/failures 0; phase_kpi ds_transmitted 0; final "
                          "num_active_pedca 0; rl_series ds_cts_senders and vo_txop_*_pedca bins from 1 s all 0")),
        reference_values=("M4 (P-EDCA on, BE AIFSN 3) = screen records via cwds_followup.Screen, equal to summary45 "
                          "table seed values; M4+BE5 (P-EDCA on, BE AIFSN 5) = cwds_be5 records (production, item "
                          + M4_BE5 + ") with the BE5 gate compat PASS"),
        comparisons=dict(
            pedca_off="per condition: OFF+BE5 - OFF+BE3",
            pedca_on="per condition: M4+BE5 - M4",
            interaction="per condition and seed: (M4+BE5 - M4) - (OFF+BE5 - OFF+BE3); mean and CI95 over seeds"),
        gain_pct="(reference_mean - item_mean) / reference_mean * 100 (positive = item lower p95)",
        delta="paired seed difference item - reference (us), CI95 Student t df=2 (cwds_screen.paired_ci)",
        t95_df2=cs.T95_DF2,
        be_metric="BE success model bytes (STA+AP) in [warmup, episode) (decision 44, same as the screen)",
        be_ratio=("mean(item BE bytes) / mean(reference BE bytes); per-seed ratios; paired CI95 of the BE byte "
                  "difference item - reference"),
        be_attempts_metric="harness phase be_txops = TXOP attempts (reported only)",
        primary={"16000": "worst VO STA fragment p95, E/F cohort (burst_spread_measure.reconstruct)",
                 "160": "harness phase worst_vo_p95_us"},
        secondary_16000="worst VO STA group completion p95 (secondary.group_completion_p95_us; decision 73)",
        ds_cts_event="decision 35 (cwds_screen.ds_cts_events)",
        wording="differences and CI95 only, no causal claim",
    )


SOURCE_FILES = ("experiments/cwds_be_nopedca.py", "experiments/cwds_be5.py", "experiments/cwds_followup.py",
                "experiments/cwds_screen.py", "experiments/burst_spread_inputs.py",
                "experiments/burst_spread_measure.py")


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + BE5 러너(재묶기 도구·상수) + 후속 러너(실행기) + 선별 러너(측정
    원문) + 측정 부품 둘."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def plan_value(git_commit: str, sources: dict) -> dict:
    tasks = enumerate_tasks()
    groups, kinds = {}, {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), by_kind=kinds, by_group=groups),
                subsets=subsets(tasks), design=design(), tasks=tasks)


def create_plan(path) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        if cs.sha(data) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources)
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("cwds_be_nopedca 계획이 아니다")
    tasks = enumerate_tasks()
    if plan.get("tasks") != tasks or plan.get("design") != design() or plan.get("subsets") != subsets(tasks):
        raise ValueError("계획의 작업 목록·묶음·설계가 이 러너의 고정 설계와 다르다")
    if not isinstance(plan.get("git_commit"), str) or len(plan["git_commit"]) != 40:
        raise ValueError("계획에 git commit 누락")
    if not plan.get("source_sha"):
        raise ValueError("계획에 source SHA 누락")
    return plan


def plan_sha(plan) -> str:
    return cs.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단")


# ======================================================================
# 실행 — 시뮬레이터 import는 함수 안에서만
# ======================================================================
def control_action(be_aifsn: int, pedca_off: bool) -> dict:
    """1 s 행동(범위 지정형 ④). BSS = EDCA BE AIFSN (+ 멤버십 끔), AP STA 범위 = EDCA BE AIFSN.

    P-EDCA 여섯 필드는 넣지 않는다(설정 기본값 그대로). 관문 재실행(`pedca_off=False`)은 멤버십 칸을 비운다(None = 무변경) —
    `pedca_enabled=True`를 주면 BSS 범위가 BE STA까지 멤버로 만들어 관측이 바뀐다. 두 ParamAction은 dict를 공유하지 않는다."""
    from pedca_sim.agent.types import ParamAction

    return {"bss": {BSS_ID: ParamAction(edca={"aifsn": {"BE": be_aifsn}},
                                        pedca_enabled=False if pedca_off else None)},
            "sta": {AP_ID: ParamAction(edca={"aifsn": {"BE": be_aifsn}})}}


class FixedControlPolicy:
    """첫 결정(워밍업 창 끝 = 1 s)에 항목의 범위 지정 행동을 한 번 내고 그 뒤로는 None(BE5 러너 정책과 같은 동작)."""

    def __init__(self, label: str, be_aifsn: int, pedca_off: bool) -> None:
        self.label = label
        self.action = control_action(be_aifsn, pedca_off)
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs):
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        what = "P-EDCA 멤버십 끔 + " if self.action["bss"][BSS_ID].pedca_enabled is False else ""
        self.last_rationale = f"{self.label}: 첫 결정에 한 번 적용({what}BSS·AP EDCA BE AIFSN)"
        return self.action


def _check_task(task) -> None:
    spec = ITEM_SPECS.get(task.get("item"))
    if task.get("mode") != MODE or spec is None or (task.get("pedca_off"), task.get("be_aifsn")) != (
            spec["pedca_off"], spec["be_aifsn"]):
        raise ValueError(f"이 러너의 작업이 아니다: {task.get('item')!r}")


def policy_spec_control(task):
    from pedca_sim.harness import PolicySpec

    _check_task(task)
    policy = PolicySpec(task["item"], functools.partial(FixedControlPolicy, task["item"], task["be_aifsn"],
                                                        task["pedca_off"]), enforce_standard_actions=False)
    return control_action(task["be_aifsn"], task["pedca_off"]), policy


def standard_control(label: str) -> bool:
    """측정 구간 값이 표준 인코딩 안인가: EDCA BE AIFSN(§9.4.2.27, §10.23.2.4: 2–15), P-EDCA 여섯 필드는 설정 기본값(M4) 그대로.
    멤버십은 인코딩되는 값이 아니다(`ParamAction` 독스트링)."""
    spec = ITEM_SPECS[label]
    return cs.is_standard_item(PEDCA_DEFAULT_ITEM) and 2 <= spec["be_aifsn"] <= 15


def expected_active(task, num_vo, num_be) -> dict:
    """파생 measure의 끝 관측 확인 기대값. P-EDCA 켬 = 선별과 같은 식(활성 VO 수), 끔 = 0."""
    return dict(num_active_sta=num_vo + num_be, num_active_pedca=0 if task["pedca_off"] else num_vo)


def _view(value):
    from pedca_sim.harness.result import jsonable

    return jsonable(dict(value))


def _post_window_observations(ep) -> dict:
    """측정 창 번호 → 그 창이 끝난 시점의 관측(다음 결정 기록의 `obs`, 마지막 창은 `final_obs`)."""
    decisions = ep.decisions
    out = {}
    for i, d in enumerate(decisions):
        if d["decided"]:
            out[d["window"]] = decisions[i + 1]["obs"] if i + 1 < len(decisions) else ep.final_obs
    return out


def check_params_control(task, scenario, ep, captured, action) -> dict:
    """거부 0, 1 s에 계획한 행동 하나, 측정 구간 모든 창·끝 시점에 멤버십·STA·AP 실효 값이 항목 정의와 같은가. 아니면 ValueError.

    창마다(행동 뒤 env info·창 끝 관측·창 KPI): 멤버 수·활성 멤버 수(끔 = 0, 켬 = 설정 멤버 수·활성 VO 수), 창 DS-CTS 송신(끔 = 0),
    BSS EDCA AIFSN 전체 = 설정 값에서 BE만 바뀐 값, BSS P-EDCA = 설정 기본(M4, dsr_min 키 없음 = 0), BSS CW·TXOP·수명 = 설정 값,
    AP 자기 뷰의 AIFSN 전체 = `ap_edca`에서 BE만 바뀐 값, AP CW·TXOP·수명 = `ap_edca`, AP 말고 자기 뷰를 가진 STA 없음. 채널
    기록(있으면): 끔이면 1 s 뒤 시작한 DS-CTS 프레임 0. 설정 단계(첫 창 끝, 행동 전 = 워밍업) = 기본값, 워밍업 끝 활성 멤버 = 활성
    VO 수. 끝 시점: 모든 노드의 EDCA AIFSN VO·BE, non-AP STA P-EDCA·호환 플래그, 멤버십(끔 = 모든 노드 0, 켬 = 활성 VO STA 멤버).
    """
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.harness.runner import describe_action

    _check_task(task)
    combo = parse_combo_label(PEDCA_DEFAULT_ITEM)
    be, off = task["be_aifsn"], task["pedca_off"]
    warmup = task["warmup_us"]
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    if scenario.window_us != warmup:
        raise ValueError("워밍업이 첫 창 하나가 아니다")
    applied = [d for d in decisions if d["applied"]]
    if len(applied) != 1 or applied[0]["start_us"] != scenario.window_us:
        raise ValueError("첫 창 직후 단 한 번 행동을 적용해야 함")
    if applied[0]["action"] != describe_action(action):
        raise ValueError("적용한 행동이 계획한 행동과 다르다")
    ap_ids = captured["ap_ids"]
    if ap_ids != [AP_ID]:
        raise ValueError(f"AP id가 {AP_ID}가 아니다: {ap_ids}")
    (bss_cfg,) = scenario.build(task["seed"]).bss
    if bss_cfg.ap_edca is None:
        raise ValueError("AP가 자기 EDCA(ap_edca)를 쓰지 않는 설정이다")
    config_aifsn, config_ap_aifsn = _view(bss_cfg.edca.aifsn), _view(bss_cfg.ap_edca.aifsn)
    if {ac: config_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN or \
            {ac: config_ap_aifsn[ac] for ac in ("VO", "BE")} != EDCA_DEFAULT_AIFSN:
        raise ValueError("설정의 EDCA AIFSN VO·BE가 기본값(VO 2/BE 3)이 아니다")
    want_bss = dict(config_aifsn, BE=be)
    want_ap = dict(config_ap_aifsn, BE=be)
    fixed_bss = {k: _view(getattr(bss_cfg.edca, k)) for k in FIXED_EDCA_FIELDS}
    fixed_ap = {k: _view(getattr(bss_cfg.ap_edca, k)) for k in FIXED_EDCA_FIELDS}
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    summary = ep.config_summary
    config_members = summary["num_pedca"][0]
    # ---- 설정 단계(= 워밍업) ----
    warm = {ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")}
    warm_ap = {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")}
    if (warm != EDCA_DEFAULT_AIFSN or warm_ap != EDCA_DEFAULT_AIFSN or summary["pedca_aifsn"] != [combo["aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [False] or summary["agile_mode"] != "off"
            or summary["pedca_enabled"] != [True]
            or {k: getattr(bss_cfg.pedca, k) for k in combo} != combo or bss_cfg.pedca.dsr_min != 0):
        raise ValueError("설정 단계(워밍업) 값이 기본값(P-EDCA 켬·M4·EDCA VO 2/BE 3)이 아니다")
    first = next(d for d in decisions if d["decided"])
    if first["obs"]["num_active_pedca"] != num_vo or first["obs"]["num_pedca"] != config_members:
        raise ValueError("워밍업 끝(1 s) 관측의 P-EDCA 멤버가 설정과 다르다")
    # ---- 측정 구간 창마다 ----
    post = _post_window_observations(ep)
    want_members = (0, 0) if off else (config_members, num_vo)
    measured = [d for d in decisions if d["decided"]]
    window_members, window_active_members, window_ds = [], [], []
    for d in measured:
        w = d["window"]
        obs = post[w]
        members = (obs["num_pedca"], obs["num_active_pedca"])
        window_members.append(members[0])
        window_active_members.append(members[1])
        window_ds.append(d["window_kpi"]["ds_transmitted"])
        if members != want_members:
            raise ValueError(f"창 {w}: P-EDCA 멤버(전체, 활성) {members} ≠ {want_members}")
        if off and d["window_kpi"]["ds_transmitted"] != 0:
            raise ValueError(f"창 {w}: P-EDCA를 껐는데 DS-CTS 송신 {d['window_kpi']['ds_transmitted']}")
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
        if any(e["sta_id"] not in ap_ids for e in entries):
            raise ValueError(f"창 {w}: AP 말고 자기 뷰를 가진 STA가 있다")
        ap = [e for e in entries if e["sta_id"] in ap_ids]
        if len(ap) != 1 or "edca" not in ap[0] or "pedca" in ap[0] or ap[0]["edca"]["aifsn"] != want_ap:
            raise ValueError(f"창 {w}: AP EDCA AIFSN 불일치")
        for key in FIXED_EDCA_FIELDS:
            if ap[0]["edca"][key] != fixed_ap[key]:
                raise ValueError(f"창 {w}: AP EDCA {key}가 ap_edca와 다르다")
    # ---- 채널 기록: 1 s 뒤 DS-CTS·P-EDCA 경로 프레임 ----
    trace = captured.get("trace")
    ds_after = pedca_after = None
    last_pedca = None
    if trace is not None:
        ds_times = sorted(f.start_time for f in trace.frames if f.kind == "ds_cts" and f.start_time >= warmup)
        pedca_times = sorted(f.start_time for f in trace.frames if f.via_pedca and f.start_time >= warmup)
        if off and ds_times:
            raise ValueError(f"P-EDCA를 껐는데 1 s 뒤 DS-CTS 프레임 {len(ds_times)}개(첫 시각 {ds_times[:5]} us)")
        ds_after, pedca_after = len(ds_times), len(pedca_times)
        last_pedca = pedca_times[-1] if pedca_times else None
    # ---- 끝 시점 ----
    stations = captured["stations"]
    active_vo = [s for s in stations if not s["is_ap"] and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active_vo) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    want_final = {"VO": EDCA_DEFAULT_AIFSN["VO"], "BE": be}
    for s in stations:
        if s["edca_aifsn"] != want_final:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN 불일치 {s['edca_aifsn']}")
        if s["is_ap"]:
            if s["pedca_member"]:
                raise ValueError("AP가 P-EDCA 멤버다")
            continue
        if {k: s["pedca"][k] for k in combo} != combo or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA 파라미터가 설정 기본값과 다르다 {s['pedca']}")
        if s["legacy_ds_slot_aifsn"] is not False:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그가 켜져 있다")
        if off and s["pedca_member"]:
            raise ValueError(f"STA {s['id']}: P-EDCA를 껐는데 끝에 멤버다")
    if not off and not all(s["pedca_member"] for s in active_vo):
        raise ValueError("관문 재실행(P-EDCA 켬)인데 활성 VO STA 중 멤버가 아닌 것이 있다")
    ap_station = [s for s in stations if s["is_ap"]]
    return dict(mode=MODE, item=task["item"], pedca_off=off, be_aifsn=be,
                expected=dict(bss_edca_aifsn=want_bss, ap_edca_aifsn=want_ap, pedca=combo,
                              membership="off" if off else "unchanged"),
                warmup=dict(edca_aifsn=dict(EDCA_DEFAULT_AIFSN), pedca=combo, legacy_ds_slot_aifsn=False,
                            num_pedca=config_members, num_active_pedca=num_vo),
                windows_checked=len(measured), fixed_fields_checked=list(FIXED_EDCA_FIELDS),
                window_num_pedca=window_members, window_num_active_pedca=window_active_members,
                window_ds_transmitted=window_ds,
                ds_cts_frames_after_warmup=ds_after, pedca_path_frames_after_warmup=pedca_after,
                last_pedca_path_frame_start_us=last_pedca,
                pedca_members_final=sum(1 for s in stations if s["pedca_member"]),
                sta_edca_aifsn=active_vo[0]["edca_aifsn"], ap_edca_aifsn=ap_station[0]["edca_aifsn"],
                sta_pedca_aifsn=active_vo[0]["pedca"]["aifsn"], legacy_ds_slot_aifsn=False,
                final_pedca_params={str(s["id"]): {k: s["pedca"][k] for k in combo} for s in active_vo})


def derived_measure_source() -> tuple[str, int]:
    """`cwds_screen.measure` 원문에서 `ACTIVE_CHECK_LINE` 한 줄만 바꾼 원문과 첫 줄 번호. 그 줄이 정확히 한 번이 아니면 멈춘다."""
    lines, first = inspect.getsourcelines(cs.measure)
    text = "".join(lines)
    if text.count(ACTIVE_CHECK_LINE) != 1:
        raise RuntimeError("cwds_screen.measure 원문에 바꿀 활성 STA 확인 줄이 정확히 한 번 있지 않다 — 선별 measure가 바뀌었다")
    return text.replace(ACTIVE_CHECK_LINE, ACTIVE_CHECK_REPLACEMENT), first


def _derive_measure():
    """선별 measure의 원문(한 줄 바꿈)을 선별 파일 이름·줄 번호 그대로 컴파일하고, 선별 모듈 전역의 사본에 이 러너의 함수 넷을
    묶어 정의한다(선별 모듈은 그대로)."""
    text, first = derived_measure_source()
    code = compile("\n" * (first - 1) + text, cs.__file__, "exec",
                   flags=future_flags.annotations.compiler_flag, dont_inherit=True)
    namespace = dict(vars(cs))
    namespace.update(_policy_spec=policy_spec_control, _check_params=check_params_control,
                     is_standard_item=standard_control, _expected_active=expected_active)
    exec(code, namespace)  # noqa: S102 — 선별 파일 원문(계획이 SHA를 고정)만 실행한다
    fn = namespace["measure"]
    fn.__name__ = fn.__qualname__ = "measure_control"
    fn.__module__ = __name__
    fn.__doc__ = ("P-EDCA 끈 대조 측정 — cwds_screen.measure 원문에서 끝 관측 활성 STA 확인 한 줄만 바꾼 것, 정책·확인·표준 "
                  "표시는 이 러너의 것.")
    return fn


_MEASURE_CONTROL = _derive_measure()


def measure(task: dict, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """작업 하나(관문 재실행·본실험 모두 같은 경로) = 파생 measure."""
    if task["mode"] != MODE:
        raise ValueError(f"알 수 없는 방식 {task['mode']!r}")
    return _MEASURE_CONTROL(task, trace=trace)


def _worker(args):
    task, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(재실행 일치 + 점검 통과, 둘 다 계획의 묶음 전부).

    `output`을 주면 그 폴더에 있는 관문 기록이 보고가 본 기록(`new_result_sha`·`result_sha`)과 같아야 한다 — 다른 폴더에서 만든
    보고로 이 폴더의 다른 관문 기록을 건너뛰지 못하게. 관문 기록이 없는 폴더(CPython 교차 확인 폴더)는 본실행 보고를 쓴다."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comparisons = report.get("comparisons", [])
    sanity = report.get("sanity", [])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comparisons if c.get("equal")) == sorted(plan["subsets"]["replay"])
            and sorted(s["task_id"] for s in sanity if s.get("ok")) == sorted(plan["subsets"]["sanity"])):
        return False
    if output is not None:
        for tid, digest in [(c["task_id"], c.get("new_result_sha")) for c in comparisons] + \
                [(s["task_id"], s.get("result_sha")) for s in sanity]:
            record_path = Path(output) / "tasks" / f"{tid}.json"
            if record_path.exists() and cs.read_json(record_path).get("result_sha") != digest:
                return False
    return True


# ======================================================================
# compat — 관문 재실행(선별 기록과 정확히)과 점검(1 s 뒤 P-EDCA 활동 없음)
# ======================================================================
def compare_replay(new_result, new_rl, old_result, old_rl) -> list[dict]:
    """관문 재실행: 결과(실행 식별·행동 기술·확인 요약 빼고)와 RL 부가 파일(실행 식별 빼고)을 잎마다 정확히(합 유래 실수만
    1e-12), 작업 물리 축과 선별 항목, 그리고 두 행동 기술의 모양(새 = 범위 지정 BE 3·멤버십 칸 없음, 선별 = M4 ParamAction)."""
    from pedca_sim.agent.menu import parse_combo_label

    rows = cs.compare_fields("result", cf._without(new_result, REPLAY_EXCLUDED_KEYS),
                             cf._without(old_result, REPLAY_EXCLUDED_KEYS))
    new_task, old_task = new_result["task"], old_result["task"]
    rows += cs.compare_fields("task", dict({k: new_task[k] for k in REPLAY_TASK_AXES}, item=new_task.get("screen_item")),
                              dict({k: old_task[k] for k in REPLAY_TASK_AXES}, item=old_task["item"]))
    rows += cs.compare_fields("rl_series", cf._without(new_rl, RL_IDENTITY_KEYS), cf._without(old_rl, RL_IDENTITY_KEYS))
    new_actions, old_actions = new_result["applied_actions"], old_result["applied_actions"]
    shape = False
    if len(new_actions) == 1 and len(old_actions) == 1 and new_actions[0]["window"] == old_actions[0]["window"] == 1:
        a, b = new_actions[0]["action"], old_actions[0]["action"]
        edca = {"aifsn": {"BE": BE_AIFSN_DEFAULT}}
        shape = (a.get("kind") == "scoped" and set(a) == {"kind", "bss", "sta"}
                 and a["bss"] == {str(BSS_ID): {"edca": edca}} and a["sta"] == {str(AP_ID): {"edca": edca}}
                 and b == {"kind": "param", "pedca": parse_combo_label(cs.M4)}
                 and new_task["pedca_off"] is False and new_task["be_aifsn"] == BE_AIFSN_DEFAULT)
    rows.append(dict(field="expected_difference.applied_actions(new scoped BE 3 without membership, screen M4 "
                           "ParamAction)", mode="exact", equal=shape, new=new_actions, old=old_actions))
    return rows


def compat_one(task, record, output, screen) -> dict:
    result = record["result"]
    if not cs._rl_ok(output, record):
        raise ValueError(f"RL 부가 파일 누락·불일치: {task['task_id']}")
    new_rl = cs.read_gzip_json(Path(output) / record["rl_series"]["path"])
    old = screen.record(task["condition"], task["screen_item"], task["seed"])
    rows = compare_replay(result, new_rl, old["result"], screen.rl(task["condition"], task["screen_item"], task["seed"]))
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], group=task["group"], condition=task["condition"], item=task["item"],
                seed=task["seed"], screen_item=task["screen_item"], screen_task_id=old["task"]["task_id"],
                screen_result_sha=old["result_sha"], new_result_sha=record["result_sha"],
                fingerprint_equal=result["fingerprint"] == old["result"]["fingerprint"],
                primary_equal=result["primary"] == old["result"]["primary"],
                compared_fields_by_mode=modes, equal=not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=record["runtime"].get("python_implementation"),
                screen_interpreter=old["runtime"].get("python_implementation"))


def sanity_counts(result, rl, warmup_us, bin_us) -> dict:
    """1 s 뒤 P-EDCA 활동 계수(점검·감사 공통 정의 — 모두 0이어야 한다). 칸은 [warmup, 끝)."""
    pc = result["params_check"]
    mech = result["mechanism"]
    first_bin = warmup_us // bin_us
    bins = rl["bins"]
    # 창 DS-CTS 송신 열이 없거나 비었으면 합을 0으로 두지 않고 None(= 통과 아님)으로 둔다 — 다른 창 계수(max)와 같이
    # 닫힌 쪽으로 실패한다(깨뜨리기 검증 2026-11-05: 예전 `or [0]`은 열이 빠진 기록을 0으로 통과시켰다).
    window_ds = pc.get("window_ds_transmitted")
    return dict(
        pedca_off=pc.get("pedca_off"),
        params_ds_cts_frames_after_warmup=pc.get("ds_cts_frames_after_warmup"),
        params_pedca_path_frames_after_warmup=pc.get("pedca_path_frames_after_warmup"),
        window_num_pedca_max=max(pc.get("window_num_pedca") or [None]),
        window_num_active_pedca_max=max(pc.get("window_num_active_pedca") or [None]),
        window_ds_transmitted_sum=sum(window_ds) if window_ds else None,
        windows_checked=pc.get("windows_checked"),
        ds_cts_events=mech["ds_cts"]["events"], ds_cts_transmissions=mech["ds_cts_transmissions"],
        pedca_txops=mech["pedca_txop_successes"] + mech["pedca_txop_failures"],
        phase_ds_transmitted=result["phase_kpi"]["ds_transmitted"],
        final_num_active_pedca=result["active"]["num_active_pedca"],
        rl_ds_cts_senders_after_warmup=sum(bins["ds_cts_senders"][first_bin:]),
        rl_pedca_txop_completions_after_warmup=sum(bins["vo_txop_success_pedca"][first_bin:])
        + sum(bins["vo_txop_failure_pedca"][first_bin:]))


def sanity_ok(counts, windows) -> bool:
    want = dict(pedca_off=True, windows_checked=windows)
    return all(counts[k] == v for k, v in want.items()) and all(
        counts[k] == 0 for k in counts if k not in want)


def sanity_one(task, record, output) -> dict:
    if not cs._rl_ok(output, record):
        raise ValueError(f"RL 부가 파일 누락·불일치: {task['task_id']}")
    rl = cs.read_gzip_json(Path(output) / record["rl_series"]["path"])
    counts = sanity_counts(record["result"], rl, task["warmup_us"], cs.BIN_US)
    return dict(task_id=task["task_id"], condition=task["condition"], item=task["item"], seed=task["seed"],
                result_sha=record["result_sha"], counts=counts, ok=sanity_ok(counts, WINDOWS),
                interpreter=record["runtime"].get("python_implementation"))


def run_compat(plan_path, output, screen_plan, screen_output, report=None) -> tuple[int, dict]:
    """관문 비교. 반환 (종료 코드, 보고): 0 = PASS, 1 = 재실행 불일치·점검 실패·오류, 3 = 아직 관문 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    replay_ids, sanity_ids = plan["subsets"]["replay"], plan["subsets"]["sanity"]
    records = cs.load_records(plan, output, replay_ids + sanity_ids, require_all=False)
    screen = cf.Screen(screen_plan, screen_output)
    comparisons, sanity, errors = [], [], []
    for tid in replay_ids + sanity_ids:
        if tid not in records:
            continue
        try:
            if tid in replay_ids:
                comparisons.append(compat_one(tasks[tid], records[tid], output, screen))
            else:
                sanity.append(sanity_one(tasks[tid], records[tid], output))
        except Exception as exc:
            errors.append(dict(task_id=tid, error=repr(exc)))
    missing = [tid for tid in replay_ids + sanity_ids if tid not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    failed = [s["task_id"] for s in sanity if not s["ok"]]
    status = "FAIL" if (mismatched or failed or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), targets=len(replay_ids) + len(sanity_ids), compared=len(comparisons),
                 sanity_checked=len(sanity), missing=missing, mismatched=mismatched, sanity_failed=failed,
                 errors=errors,
                 screen=dict(plan_sha=screen.plan_sha, output=str(screen.output.resolve()), records=screen.used()),
                 rule=dict(replay=design()["replay"]["rule"], sanity=design()["sanity"]["rule"]),
                 comparisons=comparisons, sanity=sanity, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# summarize — 통계(CPython)
# ======================================================================
def series(results) -> dict:
    """seed 순 결과 목록 → 값 열. 묶음 완료 p95는 16000 B만 있다(160 B는 None 열).

    `seeds`는 각 결과가 스스로 적은 seed다(상수 SEEDS를 그대로 붙이지 않는다) — 그래야 비교 행의 seed 짝 확인이 세 기록 출처
    (선별·BE5·이 러너)의 실제 seed를 맞댄다(깨뜨리기 검증 2026-11-05: 예전에는 늘 SEEDS라 그 확인이 항상 참이었다)."""
    return dict(seeds=[r["seed"] for r in results],
                primary=[r["primary"]["value_us"] for r in results],
                be_bytes=[r["be"]["model_success_bytes"] for r in results],
                be_txops=[r["be"]["txops_total"] for r in results],
                group_completion=[r["secondary"]["group_completion_p95_us"] for r in results],
                ds_cts_events=[r["mechanism"]["ds_cts"]["events"] for r in results],
                fingerprints=[r["fingerprint"] for r in results])


def _group_ok(*values) -> bool:
    return all(v is not None for s in values for v in s["group_completion"])


def _gain(item_mean, reference_mean):
    return (reference_mean - item_mean) / reference_mean * 100


def comparison_row(part, condition, item, reference, vi, vr, has_be, size, group) -> dict:
    """비교 한 줄(항목 − 기준, 같은 seed 1–3). `group` = 그 조건의 네 칸 모두에 16000 B 묶음 완료 p95가 있는가."""
    if vi["seeds"] != vr["seeds"] or list(vi["seeds"]) != list(SEEDS):
        raise ValueError("seed가 다르다")
    ei, er = cs.seed_estimate(vi["primary"]), cs.seed_estimate(vr["primary"])
    row = dict(part=part, condition=condition, item=item, item_name=name_of(item), reference=reference,
               reference_name=name_of(reference), seeds=list(vi["seeds"]), has_be=has_be, size=size,
               item_estimate=ei, reference_estimate=er, delta=cs.paired_ci(vi["primary"], vr["primary"]),
               gain_pct=_gain(ei["mean"], er["mean"]),
               be_item_mean=None, be_reference_mean=None, be_ratio=None, be_seed_ratios=None, be_delta=None,
               be_txops_item_mean=mean(vi["be_txops"]), be_txops_reference_mean=mean(vr["be_txops"]),
               group_item_estimate=None, group_reference_estimate=None, group_delta=None, group_gain_pct=None,
               ds_cts_events_item_mean=mean(vi["ds_cts_events"]),
               ds_cts_events_reference_mean=mean(vr["ds_cts_events"]))
    if has_be:
        # 기준 바이트가 0이면 그 비만 정의되지 않는다(None) — 짝 차이 CI는 그대로 낸다.
        row["be_item_mean"], row["be_reference_mean"] = mean(vi["be_bytes"]), mean(vr["be_bytes"])
        row["be_ratio"] = row["be_item_mean"] / row["be_reference_mean"] if row["be_reference_mean"] else None
        row["be_seed_ratios"] = [x / y if y else None for x, y in zip(vi["be_bytes"], vr["be_bytes"])]
        row["be_delta"] = cs.paired_ci(vi["be_bytes"], vr["be_bytes"])
    if group:
        gi, gr = cs.seed_estimate(vi["group_completion"]), cs.seed_estimate(vr["group_completion"])
        row.update(group_item_estimate=gi, group_reference_estimate=gr,
                   group_delta=cs.paired_ci(vi["group_completion"], vr["group_completion"]),
                   group_gain_pct=_gain(gi["mean"], gr["mean"]))
    return row


def _diffs(a, b):
    return [x - y for x, y in zip(a, b)]


def interaction_row(condition, values, has_be, size, group) -> dict:
    """상호작용 한 줄: seed마다 Δ_on = (M4+BE5 − M4), Δ_off = (OFF+BE5 − OFF+BE3), 그 짝 차이 Δ_on − Δ_off의 평균·CI95."""
    on5, on3, off5, off3 = (values[k] for k in (M4_BE5, M4, OFF_BE5, OFF_BE3))
    if any(list(v["seeds"]) != list(SEEDS) for v in (on5, on3, off5, off3)):
        raise ValueError("상호작용의 네 칸 seed가 1–3 순서로 같지 않다")
    d_on, d_off = _diffs(on5["primary"], on3["primary"]), _diffs(off5["primary"], off3["primary"])
    row = dict(part=PART_INTERACTION, condition=condition, item="delta_on", item_name="Δ_on (M4+BE5 − M4)",
               reference="delta_off", reference_name="Δ_off (OFF+BE5 − OFF+BE3)", seeds=list(SEEDS), has_be=has_be,
               size=size, item_estimate=cs.seed_estimate(d_on), reference_estimate=cs.seed_estimate(d_off),
               delta=cs.paired_ci(d_on, d_off), gain_pct=None,
               be_item_mean=None, be_reference_mean=None, be_ratio=None, be_seed_ratios=None, be_delta=None,
               be_txops_item_mean=None, be_txops_reference_mean=None,
               group_item_estimate=None, group_reference_estimate=None, group_delta=None, group_gain_pct=None,
               ds_cts_events_item_mean=None, ds_cts_events_reference_mean=None)
    if has_be:
        row["be_delta"] = cs.paired_ci(_diffs(on5["be_bytes"], on3["be_bytes"]),
                                       _diffs(off5["be_bytes"], off3["be_bytes"]))
    if group:
        g_on = _diffs(on5["group_completion"], on3["group_completion"])
        g_off = _diffs(off5["group_completion"], off3["group_completion"])
        row.update(group_item_estimate=cs.seed_estimate(g_on), group_reference_estimate=cs.seed_estimate(g_off),
                   group_delta=cs.paired_ci(g_on, g_off))
    return row


class Be5Records:
    """BE5 러너 계획·결과 폴더에서 M4+BE5(본실험) 기록을 (조건, seed)로 읽는다. 그 폴더의 관문 compat PASS가 있어야 한다."""

    def __init__(self, plan_path, output, compat_path=None) -> None:
        self.plan = cb.load_plan(plan_path)
        self.plan_sha = cb.plan_sha(self.plan)
        self.output = Path(output)
        self.compat_path = Path(compat_path or self.output / "compat.json")
        if not cb.gate_passed(self.compat_path, self.plan, self.output):
            raise ValueError("BE5 러너 결과 폴더의 관문 compat가 이 계획의 PASS가 아니다")
        self.compat_sha = cs.file_sha(self.compat_path)
        self.index = {(t["condition"], t["seed"]): t for t in self.plan["tasks"]
                      if t["kind"] == "production" and t["item"] == M4_BE5}
        if sorted(self.index) != sorted((c, s) for c in CONDITIONS for s in SEEDS):
            raise ValueError("BE5 계획에 M4+BE5 본실험 작업이 조건 9 × seed 3이 아니다")
        self._cache = {}

    def record(self, condition, seed) -> dict:
        tid = self.index[(condition, seed)]["task_id"]
        if tid not in self._cache:
            self._cache[tid] = cs.load_records(self.plan, self.output, [tid])[tid]
        return self._cache[tid]

    def used(self) -> dict:
        return {tid: r["result_sha"] for tid, r in sorted(self._cache.items())}


def _check_gate_report(compat, plan, records, screen) -> dict:
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan):
        raise ValueError("관문 compat가 PASS가 아니거나 다른 계획의 보고다")
    replay, sanity_ids = plan["subsets"]["replay"], plan["subsets"]["sanity"]
    seen = {c["task_id"]: c for c in compat["comparisons"]}
    if sorted(seen) != sorted(replay) or not all(c["equal"] for c in seen.values()):
        raise ValueError("compat가 관문 재실행 전부를 같다고 확인하지 않았다")
    checked = {s["task_id"]: s for s in compat.get("sanity", [])}
    if sorted(checked) != sorted(sanity_ids) or not all(s["ok"] for s in checked.values()):
        raise ValueError("compat가 관문 점검 전부를 통과로 확인하지 않았다")
    for tid, c in seen.items():
        if records[tid]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {tid}")
    for tid, s in checked.items():
        if records[tid]["result_sha"] != s["result_sha"]:
            raise ValueError(f"compat 뒤 점검 기록이 바뀜: {tid}")
    if compat["screen"]["plan_sha"] != screen.plan_sha:
        raise ValueError("compat의 선별 계획이 지금 선별 계획과 다르다")
    for c in seen.values():
        now = screen.record(c["condition"], c["screen_item"], c["seed"])
        if now["result_sha"] != c["screen_result_sha"]:
            raise ValueError(f"compat 뒤 선별 기록이 바뀜: {c['screen_task_id']}")
    replay_summary = [dict(task_id=c["task_id"], condition=c["condition"], item=c["item"],
                           screen_item=c["screen_item"], seed=c["seed"], equal=c["equal"],
                           fingerprint_equal=c["fingerprint_equal"], primary_equal=c["primary_equal"],
                           compared_fields_by_mode=c["compared_fields_by_mode"],
                           sum_derived_differences=c["sum_derived_differences"],
                           screen_task_id=c["screen_task_id"], screen_result_sha=c["screen_result_sha"])
                      for c in sorted(seen.values(), key=lambda c: c["task_id"])]
    sanity_summary = [dict(task_id=s["task_id"], condition=s["condition"], item=s["item"], seed=s["seed"],
                           ok=s["ok"], counts=s["counts"], result_sha=s["result_sha"])
                      for s in sorted(checked.values(), key=lambda s: s["task_id"])]
    return dict(replay=replay_summary, sanity=sanity_summary)


def _simulator_sources(mine, screen_plan, be5_plan) -> dict:
    """세 계획(이 러너·선별·BE5)이 고정한 `pedca_sim/` 소스 SHA 비교(서술 — 관문 재실행이 동작 동일성을 따로 본다)."""
    def sim(sources):
        return {k: v for k, v in sources.items() if k.startswith("pedca_sim/")}

    a = sim(mine)
    out = {}
    for name, other in (("screen", screen_plan["source_sha"]), ("be5", be5_plan["source_sha"])):
        b = sim(other)
        out[name] = dict(equal=a == b, differing=sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)))
    return out


def pedca_off_checks(records, plan) -> dict:
    """본실험 기록의 P-EDCA 끔 확인 집계(서술 — 실행마다 이미 확인했다)."""
    rows = [records[t["task_id"]]["result"] for t in plan["tasks"] if t["kind"] == "production"]
    pcs = [r["params_check"] for r in rows]
    frames = [pc["pedca_path_frames_after_warmup"] for pc in pcs]
    lasts = [pc["last_pedca_path_frame_start_us"] for pc in pcs if pc["last_pedca_path_frame_start_us"] is not None]
    return dict(runs=len(rows), windows_checked=sorted({pc["windows_checked"] for pc in pcs}),
                window_num_pedca_max=max(max(pc["window_num_pedca"]) for pc in pcs),
                window_num_active_pedca_max=max(max(pc["window_num_active_pedca"]) for pc in pcs),
                window_ds_transmitted_total=sum(sum(pc["window_ds_transmitted"]) for pc in pcs),
                ds_cts_frames_after_warmup_total=sum(pc["ds_cts_frames_after_warmup"] for pc in pcs),
                ds_cts_events_total=sum(r["mechanism"]["ds_cts"]["events"] for r in rows),
                pedca_txops_total=sum(r["mechanism"]["pedca_txop_successes"] + r["mechanism"]["pedca_txop_failures"]
                                      for r in rows),
                pedca_members_final_max=max(pc["pedca_members_final"] for pc in pcs),
                pedca_path_frames_after_warmup_total=sum(frames),
                runs_with_pedca_path_frames_after_warmup=sum(1 for x in frames if x),
                last_pedca_path_frame_start_us_max=max(lasts) if lasts else None)


def build_conditions(new, screen, s45, be5) -> tuple[dict, list]:
    blocks, rows = {}, []
    conds = cf._conditions()
    for c in CONDITIONS:
        has_be = cf.has_be_condition(c)
        size = conds[c]["size"]
        cf._screen_series(screen, s45, c, M4, SEEDS)  # 선별 기록의 seed 값 = summary45 표(아니면 멈춘다)
        values = {M4: series([screen.record(c, M4, s)["result"] for s in SEEDS])}
        values[M4_BE5] = series([be5.record(c, s)["result"] for s in SEEDS])
        for item in ITEMS:
            values[item] = series([new[(c, item, s)] for s in SEEDS])
        group = size == 16000 and _group_ok(*values.values())
        off = comparison_row(PART_OFF, c, OFF_BE5, OFF_BE3, values[OFF_BE5], values[OFF_BE3], has_be, size, group)
        on = comparison_row(PART_ON, c, M4_BE5, M4, values[M4_BE5], values[M4], has_be, size, group)
        inter = interaction_row(c, values, has_be, size, group)
        rows += [off, on, inter]
        identity = None
        if not has_be:
            identity = [a == b for a, b in zip(values[OFF_BE3]["fingerprints"], values[OFF_BE5]["fingerprints"])]
        blocks[c] = dict(has_be=has_be, size=size, values={k: values[k] for k in CELLS},
                         cells={k: cs.seed_estimate(values[k]["primary"]) for k in CELLS},
                         group_cells=({k: cs.seed_estimate(values[k]["group_completion"]) for k in CELLS}
                                      if group else None),
                         off_be_identity=identity)
    return blocks, rows


def summarize(plan_path, output, screen_plan, screen_output, screen_summary45, be5_plan, be5_output, *,
              crosscheck_path, compat_path=None, be5_compat_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path)
    psha = plan_sha(plan)
    records = cs.load_records(plan, output, plan["subsets"]["default"])
    screen = cf.Screen(screen_plan, screen_output)
    compat = cs.read_json(compat_path or Path(output) / "compat.json")
    gate = _check_gate_report(compat, plan, records, screen)
    cross = cf._check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = cs.read_json(screen_summary45)
    cf._check_s45(s45, screen)
    be5 = Be5Records(be5_plan, be5_output, be5_compat_path)
    new = {}
    for record in records.values():
        t = record["task"]
        if t["kind"] == "production":
            new[(t["condition"], t["item"], t["seed"])] = record["result"]
    blocks, rows = build_conditions(new, screen, s45, be5)
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, draft=True,
        note="저자 검토 전 초안. 결정 72의 P-EDCA 끈 대조 — 사전 등록 비교 그대로 계산, 인과 판정 없음.",
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS), interpreter=cs.interpreter(),
        design=plan["design"],
        provenance=dict(compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]), crosscheck=cross,
                        screen_plan_sha=screen.plan_sha, screen_output=str(screen.output.resolve()),
                        screen_summary45=str(Path(screen_summary45).resolve()), screen_summary45_sha256=cs.sha(s45_bytes),
                        be5_plan_sha=be5.plan_sha, be5_output=str(be5.output.resolve()),
                        be5_compat=str(be5.compat_path.resolve()), be5_compat_sha256=be5.compat_sha,
                        simulator_sources=_simulator_sources(plan["source_sha"], screen.plan, be5.plan),
                        module_sha=cs.file_sha(Path(__file__).resolve())),
        gate=gate, pedca_off_checks=pedca_off_checks(records, plan),
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
        screen_records=[dict(task_id=tid, result_sha=s) for tid, s in screen.used().items()],
        be5_records=[dict(task_id=tid, result_sha=s) for tid, s in be5.used().items()],
        conditions=blocks, rows=rows)
    out = Path(summary_dir or Path(output) / SUMMARY_DIR)
    return write_summary_set(out, value)


CSV_COLUMNS = (
    "part", "condition", "item", "item_name", "reference", "reference_name", "seeds", "has_be", "size",
    "item_mean_us", "item_ci95_low_us", "item_ci95_high_us", "item_values_us", "reference_mean_us",
    "reference_ci95_low_us", "reference_ci95_high_us", "reference_values_us", "delta_mean_us", "delta_ci95_low_us",
    "delta_ci95_high_us", "gain_pct", "be_item_bytes_mean", "be_reference_bytes_mean", "be_ratio", "be_seed_ratios",
    "be_delta_mean_bytes", "be_delta_ci95_low_bytes", "be_delta_ci95_high_bytes", "be_txops_item_mean",
    "be_txops_reference_mean", "group_item_mean_us", "group_reference_mean_us", "group_delta_mean_us",
    "group_delta_ci95_low_us", "group_delta_ci95_high_us", "group_gain_pct", "ds_cts_events_item_mean",
    "ds_cts_events_reference_mean")


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    none3 = {"mean": None, "ci95": [None, None]}
    for r in rows:
        be_delta = r["be_delta"] or none3
        g_delta = r["group_delta"] or none3
        ei, er = r["item_estimate"], r["reference_estimate"]
        writer.writerow({k: cf._cell(v) for k, v in dict(
            part=r["part"], condition=r["condition"], item=r["item"], item_name=r["item_name"],
            reference=r["reference"], reference_name=r["reference_name"], seeds=r["seeds"], has_be=r["has_be"],
            size=r["size"], item_mean_us=ei["mean"], item_ci95_low_us=ei["ci95"][0], item_ci95_high_us=ei["ci95"][1],
            item_values_us=ei["values"], reference_mean_us=er["mean"], reference_ci95_low_us=er["ci95"][0],
            reference_ci95_high_us=er["ci95"][1], reference_values_us=er["values"], delta_mean_us=r["delta"]["mean"],
            delta_ci95_low_us=r["delta"]["ci95"][0], delta_ci95_high_us=r["delta"]["ci95"][1], gain_pct=r["gain_pct"],
            be_item_bytes_mean=r["be_item_mean"], be_reference_bytes_mean=r["be_reference_mean"],
            be_ratio=r["be_ratio"], be_seed_ratios=r["be_seed_ratios"], be_delta_mean_bytes=be_delta["mean"],
            be_delta_ci95_low_bytes=be_delta["ci95"][0], be_delta_ci95_high_bytes=be_delta["ci95"][1],
            be_txops_item_mean=r["be_txops_item_mean"], be_txops_reference_mean=r["be_txops_reference_mean"],
            group_item_mean_us=(r["group_item_estimate"] or {}).get("mean"),
            group_reference_mean_us=(r["group_reference_estimate"] or {}).get("mean"),
            group_delta_mean_us=g_delta["mean"], group_delta_ci95_low_us=g_delta["ci95"][0],
            group_delta_ci95_high_us=g_delta["ci95"][1], group_gain_pct=r["group_gain_pct"],
            ds_cts_events_item_mean=r["ds_cts_events_item_mean"],
            ds_cts_events_reference_mean=r["ds_cts_events_reference_mean"]).items()})
    return buffer.getvalue()


def _est(est) -> str:
    """p95 추정 'm (낮음, 높음)' ms."""
    return "—" if est is None else f"{cf._ms(est['mean'])} ({cf._ms(est['ci95'][0])}, {cf._ms(est['ci95'][1])})"


def _arrow(a, b, digits=1) -> str:
    return f"{cf._num(a, digits)} → {cf._num(b, digits)}"


def _seconds(us) -> str:
    return "—" if us is None else f"{us / 1e6:.6f}"


def markdown(value) -> str:
    """사람이 읽는 표(한국어). `summary.json`만으로 다시 만들 수 있다(audit가 바이트를 맞댄다) — 순서는 계획 설계에서."""
    prov = value["provenance"]
    cross = prov["crosscheck"]
    cross_text = rc.crosscheck_text(cross, f"{cross['status']}({', '.join('/'.join(x) for x in cross['interpreters'])}"
                                           f"{'' if cross['cross_interpreter'] else ' — **같은 인터프리터끼리의 비교**'})")
    design_ = value["design"]
    conds = design_["conditions"]
    names = design_["names"]
    cells = design_["cells"]
    sim = prov["simulator_sources"]
    lines = [
        "# P-EDCA 끈 BE AIFSN 3 대 5 대조 (결정 72) — 요약 초안 (저자 검토 전)", "",
        f"계획 SHA `{value['plan_sha']}` · 관문 compat {prov['compat']['status']} · CPython 교차 확인 {cross_text} · 계산 "
        f"{value['interpreter']['python_implementation']} {value['interpreter']['python_version']} · 선별 계획 SHA "
        f"`{prov['screen_plan_sha']}` · summary45 SHA `{prov['screen_summary45_sha256']}` · BE5 계획 SHA "
        f"`{prov['be5_plan_sha']}`", "",
        "**적용**: 네 칸 모두 워밍업 [0, 1 s)은 기본 설정(P-EDCA 켬)이고 1 s 첫 결정의 행동만 다르다. "
        f"`{names['nopedca_be3']}`·`{names['nopedca_be5']}` = 모든 non-AP STA의 P-EDCA 멤버십을 끄고(ParamAction "
        "`pedca_enabled=False`, BSS 범위) 일반 EDCA BE AIFSN을 3·5로 STA(BSS)와 AP(`ap_edca`, STA 범위)에 건다. "
        "`M4` = 선별 기록(P-EDCA 켬, BE AIFSN 3), `M4+BE5` = BE5 러너 기록(P-EDCA 켬, BE AIFSN 5). 실행마다 측정 구간 모든 창에서 "
        "P-EDCA 멤버 0·DS-CTS 송신 0과 STA·AP 실효 값을 확인했다.", "",
        "주 지표 = 최악 VO STA 조각 p95(ms; 16000 B는 E·F 코호트, 160 B는 하네스 구간 KPI). Δ = 항목 − 기준(같은 seed 1–3 짝 "
        "차이, CI95 Student t df 2). 이득 % = (기준 − 항목) / 기준 × 100. BE 비 = BE 성공 바이트 평균 비(STA·AP, 결정 44), "
        "BE Δ = 같은 seed 짝 BE 바이트 차이(MB, CI95). BE 시도 = BE TXOP 시도 수(보고만). 상호작용 = seed마다 Δ_on − Δ_off의 "
        "평균·CI95. 인과를 말하지 않는다 — 차이와 CI만 적는다.", "",
        "## 1. 네 칸의 주 지표 p95 ms (CI95)", "",
        "| 조건 | BE | " + " | ".join(names[k] for k in cells) + " |",
        "|---|---|" + "---|" * len(cells)]
    blocks = value["conditions"]
    rows = value["rows"]

    def find(part, c):
        for r in rows:
            if (r["part"], r["condition"]) == (part, c):
                return r
        return None

    def be_text(has_be):
        return "있음" if has_be else "없음"

    for c in conds:
        block = blocks[c]
        lines.append(f"| {c} | {be_text(block['has_be'])} | " + " | ".join(_est(block["cells"][k]) for k in cells) + " |")
    lines += ["", f"## 2. P-EDCA 끔: Δ_off = {names['nopedca_be5']} − {names['nopedca_be3']}", "",
              "| 조건 | BE | Δ ms (CI95) | 이득 % | BE 비 | BE Δ MB (CI95) | BE 시도 3 → 5 | DS-CTS 이벤트 3 → 5 |",
              "|---|---|---|---|---|---|---|---|"]
    for c in conds:
        r = find(PART_OFF, c)
        lines.append(
            f"| {c} | {be_text(r['has_be'])} | {cf._dci(r['delta'])} | {cf._pct(r['gain_pct'])} | "
            f"{cf._num(r['be_ratio'])} | {cf._mb(r['be_delta'])} | "
            f"{_arrow(r['be_txops_reference_mean'], r['be_txops_item_mean'])} | "
            f"{_arrow(r['ds_cts_events_reference_mean'], r['ds_cts_events_item_mean'])} |")
    lines += ["", "## 3. P-EDCA 켬과 견줌: Δ_on = M4+BE5 − M4, 상호작용 = Δ_on − Δ_off (seed 짝)", "",
              "| 조건 | BE | Δ_on ms (CI95) | 이득 % | BE 비 | Δ_off ms (CI95) | 이득 % | 상호작용 ms (CI95) | "
              "상호작용 BE MB (CI95) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for c in conds:
        on, off, inter = find(PART_ON, c), find(PART_OFF, c), find(PART_INTERACTION, c)
        lines.append(
            f"| {c} | {be_text(on['has_be'])} | {cf._dci(on['delta'])} | {cf._pct(on['gain_pct'])} | "
            f"{cf._num(on['be_ratio'])} | {cf._dci(off['delta'])} | {cf._pct(off['gain_pct'])} | "
            f"{cf._dci(inter['delta'])} | {cf._mb(inter['be_delta'])} |")
    lines += ["", "## 4. 16000 B 묶음 완료 p95 (결정 73 필수 보조 지표)", "",
              "| 조건 | " + " | ".join(f"{names[k]} ms (CI95)" for k in cells) + " | Δ_off ms (CI95) | 이득 % | "
              "Δ_on ms (CI95) | 이득 % | 상호작용 ms (CI95) |",
              "|---|" + "---|" * (len(cells) + 5)]
    for c in conds:
        block = blocks[c]
        if block["size"] != 16000:
            continue
        on, off, inter = find(PART_ON, c), find(PART_OFF, c), find(PART_INTERACTION, c)
        group = block["group_cells"] or {}
        lines.append(
            f"| {c} | " + " | ".join(_est(group.get(k)) for k in cells) + f" | {cf._dci(off['group_delta'])} | "
            f"{cf._pct(off['group_gain_pct'])} | {cf._dci(on['group_delta'])} | {cf._pct(on['group_gain_pct'])} | "
            f"{cf._dci(inter['group_delta'])} |")
    checks = value["pedca_off_checks"]
    lines += ["", "## 5. P-EDCA 끔 확인 (본실험 기록 집계)", "",
              f"- 실행 {checks['runs']}회, 실행마다 창 {', '.join(str(x) for x in checks['windows_checked'])}개 확인. 창 끝 P-EDCA "
              f"멤버 최대 {checks['window_num_pedca_max']}, 활성 멤버 최대 {checks['window_num_active_pedca_max']}, 끝 시점 멤버 최대 "
              f"{checks['pedca_members_final_max']}.",
              f"- 1 s 뒤 DS-CTS: 창 KPI 송신 합 {checks['window_ds_transmitted_total']}, 채널 기록 프레임 합 "
              f"{checks['ds_cts_frames_after_warmup_total']}, 수신 이벤트 합 {checks['ds_cts_events_total']}. 측정 구간 P-EDCA TXOP 합 "
              f"{checks['pedca_txops_total']}.",
              f"- 1 s 뒤 시작한 P-EDCA 경로 프레임(워밍업에 시작한 TXOP의 꼬리일 수 있다): 합 "
              f"{checks['pedca_path_frames_after_warmup_total']}, 그런 실행 {checks['runs_with_pedca_path_frames_after_warmup']}회, "
              f"마지막 시작 시각 {_seconds(checks['last_pedca_path_frame_start_us_max'])} s."]
    identity = [(c, blocks[c]["off_be_identity"]) for c in conds if blocks[c]["off_be_identity"] is not None]
    if identity:
        lines.append("- BE 없는 조건의 OFF+BE3·OFF+BE5 지문 동일성(seed 1–3, 서술): " + " · ".join(
            f"{c} {'/'.join('같음' if x else '다름' for x in same)}" for c, same in identity) + ".")
    gate = value["gate"]
    lines += ["", "## 6. 관문", "",
              "재실행(판정) — 선별 M4 작업을 이 러너의 경로(파생 measure, 범위 지정 행동 BE AIFSN 3, 멤버십 그대로)로 다시 돌린 것:", "",
              "| 작업 | 조건 | 선별 항목 | seed | 결과·RL 부가 파일 일치 | 지문 같음 | 합 유래 실수 차이 |", "|---|---|---|---|---|---|---|"]
    for g in gate["replay"]:
        lines.append(f"| {g['task_id']} | {g['condition']} | {names.get(g['screen_item'], g['screen_item'])} | {g['seed']} | "
                     f"{'예' if g['equal'] else '아니오'} | {'예' if g['fingerprint_equal'] else '아니오'} | "
                     f"{', '.join(g['sum_derived_differences']) or '없음'} |")
    lines += ["", "점검(판정) — 1 s 뒤 P-EDCA 활동 계수(모두 0이어야 통과):", "",
              "| 작업 | 조건 | 항목 | seed | 통과 | 0이 아닌 계수 |", "|---|---|---|---|---|---|"]
    for s in gate["sanity"]:
        nonzero = [k for k, v in s["counts"].items() if k not in ("pedca_off", "windows_checked") and v != 0]
        lines.append(f"| {s['task_id']} | {s['condition']} | {names[s['item']]} | {s['seed']} | "
                     f"{'예' if s['ok'] else '아니오'} | {', '.join(nonzero) or '없음'} |")
    lines += ["", "## 메모", "",
              f"- 시뮬레이터 소스(`pedca_sim/`) SHA: 선별 계획과 {'같음' if sim['screen']['equal'] else '다름 — ' + ', '.join(sim['screen']['differing'])}, "
              f"BE5 계획과 {'같음' if sim['be5']['equal'] else '다름 — ' + ', '.join(sim['be5']['differing'])}"
              " (동작 동일성은 관문 재실행이 따로 본다).",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료(이 러너·선별·BE5 기록)에서 다시 계산해 맞댄다.",
              "- BE 비의 짝 CI는 같은 seed 짝 BE 바이트 차이의 CI95로 적었다(결정 47 행의 표기 형식).",
              "- 상호작용 칸은 2×2(P-EDCA 켬·끔 × BE AIFSN 3·5)의 차이의 차이다. 정의된 차이일 뿐 기전을 말하지 않는다.", ""]
    return "\n".join(lines)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다. CSV·MD를 먼저 쓰고 두 파일의 SHA를 실은 JSON을 **마지막에** 쓴다 — JSON이 한 벌의 확정
    표시다(중간에 멈추면 옛 JSON의 동반 SHA가 새 CSV·MD와 맞지 않아 audit가 FAIL)."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    cf._write_bytes_atomic(out / "items.csv", csv_body)
    cf._write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


# ======================================================================
# audit — 원자료(JSON)에서 다시 계산(시뮬레이터·summarize 계산 코드를 쓰지 않는다)
# ======================================================================
def _a_mean(xs):
    return sum(xs) / len(xs)


def _a_close3(got_est, mine) -> bool:
    if got_est is None or mine is None:
        return got_est is None and mine is None
    return all(cf._a_close(x, y) for x, y in zip((got_est["mean"], *got_est["ci95"]), mine))


def _a_record(path):
    """완료 기록 하나(JSON) — 결과 SHA가 맞는지와 함께."""
    rec = json.loads(Path(path).read_bytes())
    return rec, hashlib.sha256(cf._a_dumps(rec["result"])).hexdigest() == rec.get("result_sha")


def audit(plan_path, output, screen_plan, screen_output, screen_summary45, be5_plan, be5_output, summary_path=None,
          report=None, compat_path=None, be5_compat_path=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md를 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL.

    이 러너 기록마다 SHA·계획·소스·확인 항목·P-EDCA 끔 확인 요약(계획 설계 값)·적용 행동 모양, 선별 기록에서 M4 값(summary45 표와
    맞댐), BE5 기록에서 M4+BE5 값을 다른 코드로 읽어 네 칸·모든 비교 행·상호작용·묶음 완료·지문 동일성·P-EDCA 끔 집계·시뮬레이터
    소스 비교·관문 블록을 다시 계산한다. BE5 관문 compat는 요약이 적은 경로가 아니라 인자(기본 `<be5_output>/compat.json`)로
    찾는다 — 요약이 가리키는 파일을 그대로 믿지 않고, 상태·계획 SHA와 함께 BE5 재실행 전부가 같다고 적혔는지도 본다. 같은
    (부분, 조건) 행이 둘 이상이면 FAIL. `items.csv`·`summary.md`의 동반 SHA와 JSON에서 다시 만든 바이트를 본다. 요약의 design = 계획 설계(MD 표의 조건·이름이 여기서 나온다), 계산 인터프리터 = CPython."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    plan = json.loads(Path(plan_path).read_bytes())
    psha = hashlib.sha256(cf._a_dumps(plan)).hexdigest()
    kinds = [t["kind"] for t in plan["tasks"]]
    if (kinds.count("check"), kinds.count("production"), len(kinds)) != (1, 54, 55):
        note("plan", "작업 수가 관문 재실행 1 + 본실험 54가 아니다")
    summary_file = Path(summary_path or Path(output) / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    design_ = plan["design"]
    if summary.get("design") != design_:
        note("summary", "요약의 design이 계획의 설계와 다르다(summary.md의 표가 이 값으로 만들어진다)")
    if (summary.get("interpreter") or {}).get("python_implementation") != "CPython":
        note("summary", "요약을 CPython이 계산하지 않았다(결정 42)")
    windows = (design_["episode_us"] - design_["warmup_us"]) // 1_000_000
    default_aifsn = design_["edca_default_aifsn"]
    m = re.fullmatch(r"a(\d+)_cw(\d+)-(\d+)_ds(\d+)_p(\d+)_q(\d+)", design_["pedca_default_item"])
    combo = dict(zip(("aifsn", "cwmin", "cwmax", "cwds", "psrc_threshold", "qsrc_threshold"),
                     (int(x) for x in m.groups())))
    vals, shas, impls, checks_rows = {}, {}, {}, []
    for t in plan["tasks"]:
        path = Path(output) / "tasks" / f"{t['task_id']}.json"
        if not path.exists():
            note("missing", t["task_id"])
            continue
        rec, sha_ok = _a_record(path)
        if not sha_ok or rec["plan_sha"] != psha or rec["task"] != t or \
                rec["runtime"].get("source_sha") != plan["source_sha"]:
            note("record", f"{t['task_id']}: SHA·계획·task·소스 불일치")
        shas[t["task_id"]] = rec["result_sha"]
        impls[t["task_id"]] = (rec.get("runtime") or {}).get("python_implementation")
        res = rec["result"]
        try:
            if res["checks"]["rejections"] != 0 or res["kpi"]["rejections"] != 0 or \
                    res["checks"]["params_active"] is not True:
                note("record", f"{t['task_id']}: 거부 또는 파라미터 확인 실패")
            pc = res["params_check"]
            want_aifsn = {"VO": default_aifsn["VO"], "BE": t["be_aifsn"]}
            off = t["pedca_off"]
            got = (pc.get("mode"), pc.get("item"), pc.get("pedca_off"), pc.get("be_aifsn"), pc.get("windows_checked"),
                   pc.get("sta_edca_aifsn"), pc.get("ap_edca_aifsn"), pc.get("sta_pedca_aifsn"),
                   pc.get("legacy_ds_slot_aifsn"), len(pc.get("window_num_pedca") or []))
            want = (MODE, t["item"], off, t["be_aifsn"], windows, want_aifsn, want_aifsn, combo["aifsn"], False,
                    windows)
            if got != want:
                note("params", f"{t['task_id']}: 실효 파라미터 요약 {got} ≠ 설계 {want}")
            if off and (any(pc["window_num_pedca"]) or any(pc["window_num_active_pedca"])
                        or any(pc["window_ds_transmitted"]) or pc["ds_cts_frames_after_warmup"] != 0
                        or pc["pedca_members_final"] != 0):
                note("params", f"{t['task_id']}: P-EDCA 끔 확인 요약에 0이 아닌 값")
            if any(v != combo for v in (res.get("final_pedca_params") or {"-": None}).values()):
                note("params", f"{t['task_id']}: 최종 P-EDCA ≠ 설정 기본값")
            if res.get("standard") is not True:
                note("params", f"{t['task_id']}: 표준 표시가 참이 아니다")
            acts = res.get("applied_actions") or []
            edca = {"aifsn": {"BE": t["be_aifsn"]}}
            bss = dict(edca=edca, **({"pedca_enabled": False} if off else {}))
            if len(acts) != 1 or acts[0].get("window") != 1 or acts[0]["action"] != dict(
                    kind="scoped", bss={str(BSS_ID): bss}, sta={str(AP_ID): {"edca": edca}}):
                note("params", f"{t['task_id']}: 적용 행동이 설계(1 s 범위 지정 하나)와 다르다")
            if t["kind"] == "production":
                vals[(t["condition"], t["item"], t["seed"])] = (
                    res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                    res["secondary"]["group_completion_p95_us"], res["mechanism"]["ds_cts"]["events"],
                    res["fingerprint"])
                checks_rows.append((pc, res["mechanism"]))
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            note("record", f"{t['task_id']}: {exc!r}")
    if summary.get("plan_sha") != psha:
        note("summary", "요약의 계획 SHA가 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("records", [])} != shas:
        note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
    # 선별 M4 — 계획을 훑어 (조건, 항목, seed) → task id, 기록 SHA·계획 SHA를 직접 확인
    splan = json.loads(Path(screen_plan).read_bytes())
    spsha = hashlib.sha256(cf._a_dumps(splan)).hexdigest()
    sindex = {(t["condition"], t["item"], t["seed"]): t["task_id"] for t in splan["tasks"]
              if t["kind"] in ("production", "supplement")}
    sread = {}

    def value_of(res):
        return (res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                res["secondary"]["group_completion_p95_us"], res["mechanism"]["ds_cts"]["events"], res["fingerprint"])

    def sval(c, seed):
        tid = sindex[(c, M4, seed)]
        rec, sha_ok = _a_record(Path(screen_output) / "tasks" / f"{tid}.json")
        if not sha_ok or rec["plan_sha"] != spsha:
            note("screen_record", f"{tid}: SHA·계획 불일치")
        sread[tid] = rec["result_sha"]
        return value_of(rec["result"])

    bplan = json.loads(Path(be5_plan).read_bytes())
    bpsha = hashlib.sha256(cf._a_dumps(bplan)).hexdigest()
    bindex = {(t["condition"], t["seed"]): t["task_id"] for t in bplan["tasks"]
              if t["kind"] == "production" and t.get("base_item") == M4 and t.get("be_aifsn") == BE_AIFSN_ALT}
    bread = {}

    def bval(c, seed):
        tid = bindex[(c, seed)]
        rec, sha_ok = _a_record(Path(be5_output) / "tasks" / f"{tid}.json")
        if not sha_ok or rec["plan_sha"] != bpsha or rec["task"]["item"] != M4_BE5:
            note("be5_record", f"{tid}: SHA·계획·항목 불일치")
        bread[tid] = rec["result_sha"]
        return value_of(rec["result"])

    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = json.loads(s45_bytes)
    if s45.get("plan_sha") != spsha:
        note("summary45", "summary45의 계획 SHA가 선별 계획과 다르다")
    prov = summary.get("provenance", {})
    if (prov.get("screen_plan_sha") != spsha or prov.get("screen_summary45_sha256") != hashlib.sha256(s45_bytes).hexdigest()
            or prov.get("be5_plan_sha") != bpsha):
        note("provenance", "요약의 선별 계획·summary45·BE5 계획 SHA가 지금 입력과 다르다")
    be5_compat_path = Path(be5_compat_path or Path(be5_output) / "compat.json")
    try:
        be5_compat = json.loads(be5_compat_path.read_bytes())
        if be5_compat.get("status") != "PASS" or be5_compat.get("plan_sha") != bpsha or \
                prov.get("be5_compat_sha256") != hashlib.sha256(be5_compat_path.read_bytes()).hexdigest():
            note("provenance", "BE5 관문 compat가 BE5 계획의 PASS가 아니거나 요약의 SHA와 다르다")
        # summarize의 `cb.gate_passed`와 같은 판정을 감사가 따로 한다 — 상태·계획만 맞고 재실행 비교가 빠진 보고를 막는다
        # (깨뜨리기 검증 2026-11-05).
        if sorted(c["task_id"] for c in be5_compat.get("comparisons", []) if c.get("equal") is True) != \
                sorted(bplan["subsets"]["replay"]):
            note("provenance", "BE5 관문 compat가 BE5 재실행 전부를 같다고 확인하지 않았다")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        note("provenance", f"BE5 관문 compat: {exc!r}")
    if not rc.summary_crosscheck_ok(prov.get("crosscheck")) or (prov.get("compat") or {}).get("status") != "PASS":
        note("provenance", "요약의 CPython 교차 확인(PASS 또는 이유 있는 생략)·관문 compat 상태가 아니다")
    # 교차 확인을 생략한 요약(결정 129 D4 (나))에는 인터프리터 쌍이 없다 — 쌍 대조는 PASS일 때만.
    skipped = (prov.get("crosscheck") or {}).get("status") == "SKIPPED"
    pairs = (prov.get("crosscheck") or {}).get("interpreters") or []
    try:
        a_side = sorted({impls.get(tid) for tid in plan["subsets"]["cpython-crosscheck"]})
        if not skipped and (not pairs or sorted({p[0] for p in pairs}) != a_side or
                            (prov.get("crosscheck") or {}).get("cross_interpreter") is not all(p[0] != p[1] for p in pairs)):
            note("provenance", f"요약의 교차 확인 인터프리터 쌍 {pairs}이 기록(a 쪽 {a_side})·표시와 맞지 않다")
    except (KeyError, TypeError, IndexError) as exc:
        note("provenance", repr(exc))
    # 시뮬레이터 소스 비교(서술 칸) — 세 계획 파일에서 다시
    mine_sim = {k: v for k, v in plan["source_sha"].items() if k.startswith("pedca_sim/")}
    want_sim = {}
    for key, other in (("screen", splan), ("be5", bplan)):
        theirs = {k: v for k, v in other["source_sha"].items() if k.startswith("pedca_sim/")}
        want_sim[key] = dict(equal=mine_sim == theirs, differing=sorted(
            k for k in set(mine_sim) | set(theirs) if mine_sim.get(k) != theirs.get(k)))
    if prov.get("simulator_sources") != want_sim:
        note("provenance", "요약의 시뮬레이터 소스 비교가 세 계획과 다르다")
    names = design_["names"]

    def ci(xs):
        return cf._a_ci(list(xs))

    def est_or_none(xs, ok):
        return ci(xs) if ok else None

    expect, cells_want = {}, {}
    try:
        for c in design_["conditions"]:
            has_be = int(c.split("-")[1].split("_be")[1]) > 0
            size = 16000 if c.startswith("16000B-") else 160
            data = {M4: [sval(c, s) for s in (1, 2, 3)], M4_BE5: [bval(c, s) for s in (1, 2, 3)]}
            for item in design_["production_items"]:
                data[item] = [vals[(c, item, s)] for s in (1, 2, 3)]
            col = {k: tuple([row[i] for row in v] for i in range(6)) for k, v in data.items()}
            cell = s45["table"][c][M4]
            if cell["primary"] != col[M4][0] or (cell.get("be_bytes") is not None and cell["be_bytes"] != col[M4][1]):
                note("summary45", f"{c} M4: 선별 기록 값이 summary45 표와 다르다")
            group_ok = size == 16000 and all(v is not None for k in col for v in col[k][3])
            block = summary["conditions"][c]
            if (block.get("has_be"), block.get("size")) != (has_be, size):
                note("values", f"{c}: has_be·size")
            for k in design_["cells"]:
                got = (block.get("values") or {}).get(k) or {}
                p, b, tx, g, ds, fp = col[k]
                if (got.get("primary"), got.get("be_bytes"), got.get("be_txops"), got.get("group_completion"),
                        got.get("ds_cts_events"), got.get("fingerprints")) != (p, b, tx, g, ds, fp):
                    note("values", f"{c} {k}")
                if not _a_close3((block.get("cells") or {}).get(k), ci(p)):
                    note("estimate", f"{c} {k}")
                if not _a_close3((block.get("group_cells") or {}).get(k), est_or_none(g, group_ok)):
                    note("estimate", f"{c} {k} 묶음 완료")
            if set(block.get("values") or {}) != set(design_["cells"]):
                note("values", f"{c}: 칸 집합이 네 칸과 다르다")
            want_identity = None if has_be else [a == b for a, b in zip(col["nopedca_be3"][5], col["nopedca_be5"][5])]
            if block.get("off_be_identity") != want_identity:
                note("values", f"{c}: BE 없는 조건 지문 동일성")
            cells_want[c] = col
            for part, item, ref in ((PART_OFF, "nopedca_be5", "nopedca_be3"), (PART_ON, M4_BE5, M4)):
                pi, bi, ti, gi, di, _ = col[item]
                pr, br, tr, gr, dr, _ = col[ref]
                expect[(part, c)] = dict(
                    item=item, ref=ref, names=(names[item], names[ref]), has_be=has_be, size=size,
                    item_est=ci(pi), ref_est=ci(pr), item_values=pi, ref_values=pr, delta=ci([a - b for a, b in zip(pi, pr)]),
                    gain=(_a_mean(pr) - _a_mean(pi)) * 100.0 / _a_mean(pr),
                    be_item=_a_mean(bi) if has_be else None, be_ref=_a_mean(br) if has_be else None,
                    be_ratio=(sum(bi) / sum(br) if has_be and sum(br) else None),
                    be_seed_ratios=([a / b if b else None for a, b in zip(bi, br)] if has_be else None),
                    be_delta=(ci([a - b for a, b in zip(bi, br)]) if has_be else None),
                    txops_item=_a_mean(ti), txops_ref=_a_mean(tr),
                    g_item=est_or_none(gi, group_ok), g_ref=est_or_none(gr, group_ok),
                    g_delta=est_or_none([a - b for a, b in zip(gi, gr)] if group_ok else None, group_ok),
                    g_gain=((_a_mean(gr) - _a_mean(gi)) * 100.0 / _a_mean(gr) if group_ok else None),
                    ds_item=_a_mean(di), ds_ref=_a_mean(dr))
            on = [a - b for a, b in zip(col[M4_BE5][0], col[M4][0])]
            off = [a - b for a, b in zip(col["nopedca_be5"][0], col["nopedca_be3"][0])]
            be_on = [a - b for a, b in zip(col[M4_BE5][1], col[M4][1])]
            be_off = [a - b for a, b in zip(col["nopedca_be5"][1], col["nopedca_be3"][1])]
            g_on = [a - b for a, b in zip(col[M4_BE5][3], col[M4][3])] if group_ok else None
            g_off = [a - b for a, b in zip(col["nopedca_be5"][3], col["nopedca_be3"][3])] if group_ok else None
            expect[(PART_INTERACTION, c)] = dict(
                item="delta_on", ref="delta_off", names=("Δ_on (M4+BE5 − M4)", "Δ_off (OFF+BE5 − OFF+BE3)"),
                has_be=has_be, size=size, item_est=ci(on), ref_est=ci(off), item_values=on, ref_values=off,
                delta=ci([a - b for a, b in zip(on, off)]), gain=None, be_item=None, be_ref=None, be_ratio=None,
                be_seed_ratios=None, be_delta=(ci([a - b for a, b in zip(be_on, be_off)]) if has_be else None),
                txops_item=None, txops_ref=None, g_item=est_or_none(g_on, group_ok), g_ref=est_or_none(g_off, group_ok),
                g_delta=est_or_none([a - b for a, b in zip(g_on, g_off)] if group_ok else None, group_ok), g_gain=None,
                ds_item=None, ds_ref=None)
        got = {(r["part"], r["condition"]): r for r in summary["rows"]}
        if len(got) != len(summary["rows"]):
            note("rows", f"같은 (부분, 조건) 행이 둘 이상: 행 {len(summary['rows'])} 대 열쇠 {len(got)}")
        if set(got) != set(expect):
            note("rows", f"행 집합 불일치: 요약에만 {sorted(set(got) - set(expect))[:3]}, 감사에만 "
                         f"{sorted(set(expect) - set(got))[:3]}")
        for key, e in expect.items():
            r = got.get(key)
            if r is None:
                continue
            labels = dict(item=e["item"], reference=e["ref"], item_name=e["names"][0], reference_name=e["names"][1],
                          has_be=e["has_be"], size=e["size"], seeds=[1, 2, 3])
            for name, want_value in labels.items():
                if r.get(name) != want_value:
                    note("row", f"{key} {name}: 요약 {r.get(name)!r} 대 감사 {want_value!r}")
            if r["item_estimate"].get("values") != e["item_values"] or \
                    r["reference_estimate"].get("values") != e["ref_values"]:
                note("row", f"{key} seed 값")
            pairs_ = [("item_estimate", r["item_estimate"], e["item_est"]),
                      ("reference_estimate", r["reference_estimate"], e["ref_est"]), ("delta", r["delta"], e["delta"]),
                      ("be_delta", r["be_delta"], e["be_delta"]),
                      ("group_item_estimate", r["group_item_estimate"], e["g_item"]),
                      ("group_reference_estimate", r["group_reference_estimate"], e["g_ref"]),
                      ("group_delta", r["group_delta"], e["g_delta"])]
            for name, a, b in pairs_:
                if not _a_close3(a, b):
                    note("row", f"{key} {name}")
            scalars = [("gain_pct", r["gain_pct"], e["gain"]), ("be_ratio", r["be_ratio"], e["be_ratio"]),
                       ("be_item_mean", r["be_item_mean"], e["be_item"]),
                       ("be_reference_mean", r["be_reference_mean"], e["be_ref"]),
                       ("be_txops_item_mean", r["be_txops_item_mean"], e["txops_item"]),
                       ("be_txops_reference_mean", r["be_txops_reference_mean"], e["txops_ref"]),
                       ("group_gain_pct", r["group_gain_pct"], e["g_gain"]),
                       ("ds_cts_events_item_mean", r["ds_cts_events_item_mean"], e["ds_item"]),
                       ("ds_cts_events_reference_mean", r["ds_cts_events_reference_mean"], e["ds_ref"])]
            for name, a, b in scalars:
                if not cf._a_close(a, b):
                    note("row", f"{key} {name}: 요약 {a} 대 감사 {b}")
            got_ratios, want_ratios = r.get("be_seed_ratios"), e["be_seed_ratios"]
            if (got_ratios is None) != (want_ratios is None) or (want_ratios is not None and (
                    len(got_ratios) != len(want_ratios)
                    or not all(cf._a_close(a, b) for a, b in zip(got_ratios, want_ratios)))):
                note("row", f"{key} be_seed_ratios")
    except (KeyError, TypeError, ZeroDivisionError, IndexError, AttributeError, ValueError) as exc:
        note("missing_value", repr(exc))
    # P-EDCA 끔 확인 집계 — 기록에서 다시
    try:
        pcs = [pc for pc, _m in checks_rows]
        frames = [pc["pedca_path_frames_after_warmup"] for pc in pcs]
        lasts = [pc["last_pedca_path_frame_start_us"] for pc in pcs if pc["last_pedca_path_frame_start_us"] is not None]
        want_checks = dict(
            runs=len(pcs), windows_checked=sorted({pc["windows_checked"] for pc in pcs}),
            window_num_pedca_max=max(max(pc["window_num_pedca"]) for pc in pcs),
            window_num_active_pedca_max=max(max(pc["window_num_active_pedca"]) for pc in pcs),
            window_ds_transmitted_total=sum(sum(pc["window_ds_transmitted"]) for pc in pcs),
            ds_cts_frames_after_warmup_total=sum(pc["ds_cts_frames_after_warmup"] for pc in pcs),
            ds_cts_events_total=sum(mm["ds_cts"]["events"] for _pc, mm in checks_rows),
            pedca_txops_total=sum(mm["pedca_txop_successes"] + mm["pedca_txop_failures"] for _pc, mm in checks_rows),
            pedca_members_final_max=max(pc["pedca_members_final"] for pc in pcs),
            pedca_path_frames_after_warmup_total=sum(frames),
            runs_with_pedca_path_frames_after_warmup=sum(1 for x in frames if x),
            last_pedca_path_frame_start_us_max=max(lasts) if lasts else None)
        if summary.get("pedca_off_checks") != want_checks:
            note("checks", "요약의 P-EDCA 끔 확인 집계가 기록과 다르다")
    except (KeyError, TypeError, ValueError) as exc:
        note("checks", repr(exc))
    # 요약이 가리키는 선별·BE5 기록: 감사가 읽은 것과 같아야 한다.
    if {r["task_id"]: r["result_sha"] for r in summary.get("screen_records", [])} != sread:
        note("summary", "요약이 가리키는 선별 기록이 감사가 쓴 기록과 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("be5_records", [])} != bread:
        note("summary", "요약이 가리키는 BE5 기록이 감사가 쓴 기록과 다르다")
    # 관문 블록: compat 보고와 같아야 하고, 점검 계수를 기록에서 다시 계산한다.
    try:
        compat = json.loads(Path(compat_path or Path(output) / "compat.json").read_bytes())
        gate = summary.get("gate", {})
        if compat.get("status") != "PASS" or compat.get("plan_sha") != psha:
            note("gate", "compat 보고가 이 계획의 PASS가 아니다")
        if sorted(c["task_id"] for c in compat.get("comparisons", []) if c.get("equal")) != \
                sorted(plan["subsets"]["replay"]):
            note("gate", "compat가 재실행 전부를 같다고 확인하지 않았다")
        if (prov.get("compat") or {}).get("checked_utc") != compat.get("checked_utc"):
            note("gate", "요약의 compat 시각이 compat 보고와 다르다")
        tasks_by_id = {x["task_id"]: x for x in plan["tasks"]}
        want_replay = []
        for c in sorted(compat.get("comparisons", []), key=lambda x: x["task_id"]):
            t = tasks_by_id[c["task_id"]]
            if shas.get(c["task_id"]) != c.get("new_result_sha"):
                note("gate", f"compat 뒤 관문 기록이 바뀜: {c['task_id']}")
            if (c["condition"], c["item"], c["screen_item"], c["seed"]) != \
                    (t["condition"], t["item"], t["screen_item"], t["seed"]):
                note("gate", f"compat 비교 {c['task_id']}의 작업 축이 계획과 다르다")
            if c.get("equal") is True and not (c.get("fingerprint_equal") is True and c.get("primary_equal") is True
                                               and c.get("mismatches") == []):
                note("gate", f"compat 비교 {c['task_id']}: 일치인데 지문·주 지표·불일치 목록이 맞지 않다")
            stid = sindex.get((t["condition"], t["screen_item"], t["seed"]))
            if stid is None or c["screen_task_id"] != stid or json.loads(
                    (Path(screen_output) / "tasks" / f"{stid}.json").read_bytes())["result_sha"] != \
                    c["screen_result_sha"]:
                note("gate", f"compat 비교 {c['task_id']}의 선별 기록이 지금 선별 기록과 다르다")
            want_replay.append({k: c.get(k) for k in (
                "task_id", "condition", "item", "screen_item", "seed", "equal", "fingerprint_equal", "primary_equal",
                "compared_fields_by_mode", "sum_derived_differences", "screen_task_id", "screen_result_sha")})
        if gate.get("replay") != want_replay:
            note("gate", "요약의 재실행 행이 compat 비교와 다르다")
        want_sanity = []
        if sorted(s["task_id"] for s in compat.get("sanity", [])) != sorted(plan["subsets"]["sanity"]):
            note("gate", "compat 점검 목록이 계획과 다르다")
        for s in sorted(compat.get("sanity", []), key=lambda x: x["task_id"]):
            t = tasks_by_id[s["task_id"]]
            rec, _ok = _a_record(Path(output) / "tasks" / f"{s['task_id']}.json")
            rl = json.loads(gzip.decompress((Path(output) / rec["rl_series"]["path"]).read_bytes()))
            res, pc = rec["result"], rec["result"]["params_check"]
            first = t["warmup_us"] // design_["rl_bin_us"]
            mine = dict(
                pedca_off=pc.get("pedca_off"), params_ds_cts_frames_after_warmup=pc.get("ds_cts_frames_after_warmup"),
                params_pedca_path_frames_after_warmup=pc.get("pedca_path_frames_after_warmup"),
                window_num_pedca_max=max(pc["window_num_pedca"]),
                window_num_active_pedca_max=max(pc["window_num_active_pedca"]),
                window_ds_transmitted_sum=sum(pc["window_ds_transmitted"]), windows_checked=pc["windows_checked"],
                ds_cts_events=res["mechanism"]["ds_cts"]["events"],
                ds_cts_transmissions=res["mechanism"]["ds_cts_transmissions"],
                pedca_txops=res["mechanism"]["pedca_txop_successes"] + res["mechanism"]["pedca_txop_failures"],
                phase_ds_transmitted=res["phase_kpi"]["ds_transmitted"],
                final_num_active_pedca=res["active"]["num_active_pedca"],
                rl_ds_cts_senders_after_warmup=sum(rl["bins"]["ds_cts_senders"][first:]),
                rl_pedca_txop_completions_after_warmup=sum(rl["bins"]["vo_txop_success_pedca"][first:])
                + sum(rl["bins"]["vo_txop_failure_pedca"][first:]))
            ok = mine["pedca_off"] is True and mine["windows_checked"] == windows and all(
                v == 0 for k, v in mine.items() if k not in ("pedca_off", "windows_checked"))
            if s.get("counts") != mine or s.get("ok") is not ok or not ok or shas.get(s["task_id"]) != s.get("result_sha"):
                note("gate", f"점검 {s['task_id']}: compat 계수·통과가 기록에서 다시 낸 것과 다르다")
            want_sanity.append(dict(task_id=s["task_id"], condition=t["condition"], item=t["item"], seed=t["seed"],
                                    ok=ok, counts=mine, result_sha=shas.get(s["task_id"])))
        if gate.get("sanity") != want_sanity:
            note("gate", "요약의 점검 행이 기록에서 다시 낸 것과 다르다")
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        note("gate", repr(exc))
    # 한 벌: 동반 파일 SHA와 다시 만든 바이트
    out = summary_file.parent
    companions = summary.get("companion_sha256", {})
    try:
        body = dict(summary)
        body.pop("companion_sha256", None)
        regenerated = {"items.csv": csv_text(body["rows"]).encode("utf-8"),
                       "summary.md": markdown(body).encode("utf-8")}
        for name, data in regenerated.items():
            on_disk = (out / name).read_bytes()
            if hashlib.sha256(on_disk).hexdigest() != companions.get(name):
                note("companion", f"{name}: SHA가 summary.json의 동반 SHA와 다르다(한 벌이 아님)")
            if on_disk != data:
                note("companion", f"{name}: summary.json에서 다시 만든 것과 바이트가 다르다")
    except (KeyError, TypeError, OSError, ValueError) as exc:
        note("companion", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, status=status, audited_utc=cs.utc_now(),
                 interpreter=cs.interpreter(), findings=findings, recomputed_rows=len(expect))
    cs.atomic_json(report or out / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# 실행기·교차 확인 — 후속 러너의 코드 객체를 그대로, 계획·관문·측정 이름만 이 모듈 것으로
# ======================================================================
execute_task = cb._rebind(cf.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)
run_tasks = cb._rebind(cf.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources,
                       plan_sha=plan_sha, gate_passed=gate_passed, _worker=_worker, execute_task=execute_task,
                       EXPERIMENT=EXPERIMENT, FORMAT=FORMAT)
crosscheck = cb._rebind(cf.crosscheck, "crosscheck", load_plan=load_plan, plan_sha=plan_sha, EXPERIMENT=EXPERIMENT,
                        FORMAT=FORMAT)
for _fn in (execute_task, run_tasks, crosscheck):
    _fn.__module__ = __name__
#: 이 모듈이 후속 러너에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "run_tasks": ("load_plan", "verify_sources", "plan_sha", "gate_passed", "_worker", "execute_task", "EXPERIMENT",
                  "FORMAT"),
    "crosscheck": ("load_plan", "plan_sha", "EXPERIMENT", "FORMAT"),
}


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 72 P-EDCA 끈 BE AIFSN 3 대 5 정적 대조 러너")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group()
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID(기본: default 묶음 = 전부, 계획 순서)")
    picked.add_argument("--subset", help="계획의 묶음(gate, replay, sanity, default, cpython-crosscheck)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json) — gate 밖 작업의 전제")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    c = sub.add_parser("compat", help="관문: 재실행 1 대 선별 기록 + 점검 1(1 s 뒤 P-EDCA 활동 없음)")
    c.add_argument("--plan", required=True, type=Path)
    c.add_argument("--output", required=True, type=Path)
    c.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
    c.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(tasks/ 가 있는 곳, 읽기만)")
    c.add_argument("--report", type=Path)
    for name in ("summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
        s.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(읽기만)")
        s.add_argument("--screen-summary45", required=True, type=Path, help="선별 summary45/summary.json (읽기만)")
        s.add_argument("--be5-plan", required=True, type=Path, help="BE5 러너 plan.json (읽기만, M4+BE5)")
        s.add_argument("--be5-output", required=True, type=Path, help="BE5 러너 결과 폴더(읽기만)")
        s.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json)")
        s.add_argument("--be5-compat", type=Path, help="BE5 관문 compat 보고(기본 <be5-output>/compat.json)")
        if name == "summarize":
            s.add_argument("--crosscheck", required=True, type=Path, help="crosscheck 보고(PASS여야 함)")
            s.add_argument("--summary-dir", type=Path)
        else:
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path, help="본실행(PyPy) 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.screen_plan, args.screen_output, args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], sanity=value["sanity_checked"],
                              missing=len(value["missing"]), mismatched=value["mismatched"],
                              sanity_failed=value["sanity_failed"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                          args.be5_plan, args.be5_output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                          be5_compat_path=args.be5_compat, summary_dir=args.summary_dir)
        print(json.dumps(dict(rows=len(value["rows"]), interaction={
            r["condition"]: r["delta"]["mean"] for r in value["rows"] if r["part"] == PART_INTERACTION}),
            ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                        args.be5_plan, args.be5_output, args.summary, args.report, args.compat, args.be5_compat)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
