"""결정 166 — 고부하 구간 RL 포착 후속 실험 (라)·(나)·(마)의 계획·관문·요약 (PREREG-rl-capture-followup-2026-11-26 §1·§2·§3).

무엇을 하나
-----------
**(라) 진입 항목 기전 실험** (`plan-mechanism`, 학습 없음, 사전 등록 §1): S3a(BE 보호 판, K13 메뉴, 500 ms 결정)에서 고정 일정 8개 —
`M6-d0`·`M6-d500`·`M6-d1000`([M6, OFF, M6], 전환 지연 d = 0·0.5·1.0 s), `M1-d0`·`M1-d500`·`M1-d1000`([M1, OFF, M1]), `P1star`([M1, M1, M1]),
`P0`(기본 설정, 행동 없음) — 을 새 seed 40–49(확인용)와 평가 seed 19–23(연결용)에서 돌린다(8 × 15 = 120회). 항목 표기는 6-3 계획(RL 본 평가)의
K13 상한 기록에서 읽는다: M6 = BE 보호 판 S3a P2 일정의 첫 원소, OFF = 그 가운데 원소, M1 = BE 보호 판 S3a P1\\* 항목. 전환 지연은 결정 99의
P2-지연과 같은 정의(`eval_menu_rl_s3.schedule_index` — 결정 시각 t의 항목 = 시각 t − d가 속한 구간의 항목, t − d < 0이면 첫 구간)이고
같은 경로(`MenuSchedulePolicy`, 결정마다 메뉴 행동을 다시 냄)로 돈다.

**(나) 검증 선택 체크포인트 보조 평가** (`plan-selected`, 사후 분석, 사전 등록 §2): 6-3 정책 20개마다 `validation.csv`의 라운드
{20, 25, …, 80}에서 검증 seed 24–28 × S3a·S3b 평균 보상(`mean_reward` 열의 10행 평균)이 가장 큰 라운드를 고르고(동률이면 늦은 라운드),
(a) 선택 체크포인트 × seed 19–23 × S3a·S3b(200), (b) 선택 × seed 40–49 × S3a(200), (c) 마지막 정책(6-3과 같은 `final.*`) × seed 40–49 × S3a(200).
선택 표와 `validation.csv` SHA는 계획이 다시 계산해 고정한다.

**(마) 1단계 재학습 평가** (`plan-retrain`·`summarize-retrain`, 사전 등록 §3 "1단계", 결정 168): 재학습 폴더(`--train-root`, 6-9)의
`main_dqn_s{1..10}/final.npz`(결정 80 — 마지막 정책, 선택 없음)를 평가한다. 계획은 학습 한 회마다 80라운드 완료(곡선 마지막 라운드 80,
`final.npz` = `checkpoints/round_080.npz`, 검증 행 라운드 20–80)와 config 차이를 확인한다 — 6-2 `main_dqn_s*/config.json`(6-3 계획의 config SHA와
같은 것)과 `huber_delta`(1e9, 6-2는 없음 또는 1.0)·`tick_accel`(true, 6-2는 없음 또는 false)에서만 다르고, 그 밖에는 실행 기록 키 `git_head`·
`worker_python`·`workers`만 다를 수 있다(차이는 계획 `runs[].config_diff`에 적는다). 아니면 거부. 작업 = 관문 2(6-2 DQN s1 마지막 정책 — 6-3과 같은
스냅샷 — × S3a·S3b × seed 19, 이 계획과 같은 틱 가속 선택의 경로로 돌려 6-3 기록과 500 ms 기록 규칙으로 맞댐) + (ⅰ) 재학습 × 19–23 × S3a·S3b(100)
+ (ⅱ) 재학습 × 40–49 × S3a(100). 요약: **주 가설 하나** — (ⅱ) S3a VO12 포착률(결정 97, 평균끼리의 비; (나)의 seed 40–49 계산과 같은
`capture_block_n`, 기준선 = (라)의 `P1star`·`M6-d0`·`P0`, 알고리즘 t 정책 10개 자유도 9)의 95 % 구간 하한 > 0. 보고만: (ⅰ) 6-3 틀의 표(6-3 DQN과
나란히), 학습 seed별 짝 차이 재학습 − 6-2 마지막((ⅱ)는 (나)의 (c) 기록, (ⅰ)은 6-3 기록 — VO12·저밀도 L과 포착률, BE P0 대비, S3b RL − P2), 행동
(저밀도 OFF 비율, 6.0 s 결정 항목·무리), 검증 곡선 출렁임(RESULTS-std16 §5.1 형식). 머리에 "주 결과(결정 80, 6-3)는 바뀌지 않는다"를 적는다.

**진입에 강한 규칙 실험** (`plan-rule`·`summarize-rule`, 학습 없음, 사전 등록 §4, 결정 170): S3a(BE 보호 판, K13, 500 ms 결정)에서
`rule-M1`(결정 106 규칙 — 결정마다 직전 1 s 창의 `num_active_pedca` ≥ 8이면 OFF `nopedca_be3`, 아니면 낮은 수 항목 — 의 낮은 수 항목만 P1\\*의
M1로 바꾼 것), `rule-M6`(6-5의 결정 106·145 규칙 그대로), `P1star`·`M6-d0`(= P2)·`P0`·`M1-d500`((라) 일정 정의 그대로)을 새 seed 50–59에서
돌린다(60). 연결 `rule-M1` × seed 19–23(5), 관문 `rule-M6` × S3a seed 19 ↔ 6-5 `rule-beguard-S3a-s19` 기록(500 ms 기록끼리 규칙) — 합계 66.
규칙 항목은 6-5 계획(`eval_menu_rl_s3.rule_spec_of`)과 6-3 계획(`mechanism_items`)에서 읽는다. 정책은 6-5와 같은 `MenuRulePolicy` 경로다.
요약: **주 가설 하나** — seed 50–59 `rule-M1` VO12 포착률(결정 97, 평균끼리의 비, P1\\* = `P1star`, P2 = `M6-d0`)의 델타 구간(6-5 규칙 요약과
같은 `rl_capture.capture_eval_interval`, 평가 seed 10개 → 자유도 9) 하한 > 0. 보고만: L_rule-M1 − L_P2(VO12)와 (라) H2 기준, − rule-M6, − M1-d500,
저밀도 두 구간 L과 포착률, BE P0 대비, 결정 시각표(6 s 뒤 첫 OFF·12 s 뒤 첫 켬), seed 19–23 연결(6-3 P1\\*·P2와 6-5 rule-M6 옆, 자유도 4).

**실행 경로**: 네 계획 모두 RL 본 평가 러너(`eval_menu_rl_s3.py`)와 같은 계획 형식(`experiment` eval_menu_rl_s3, `plan_kind`만 다름)이라
작업 하나는 그 러너의 `_task`(= `measure`, 6-3과 같은 시나리오 빌더·env·정책 경로·기록 모양)로 돈다. 이 파일의 `run`은 그 러너의 `run`을 그대로
부른다(재시작·잠금·실패 기록·관문 전 배정 금지). 틱 가속 세 플래그(결정 164 — `schedule_traffic`·`skip_stable_rx`·`jump_mac_events`)는
**기본 끔**(사전 등록 머리)이고, 계획이 실제 시나리오 설정에서 꺼져 있음을 확인해 적는다. `--tick-accel`(2026-11-26 요청 — 사전 등록과
다른 선택이라 그 문서의 변경 기록 대상)이면 모든 작업 dict에 `tick_accel: true`를 더하고, 작업을 이 파일의 `_task`로 돌린다: 그 워커는
`eval_menu_rl_s3.build_scenario`를 이 파일의 `build_scenario`(키가 참이면 시나리오 빌드를 감싸 세 플래그를 켬 — `benchmark_tick_cost.py`와
같은 감쌈)로 바꿔 끼운 뒤 그 러너의 `task_main`을 부른다. `eval_menu_rl_s3.py`는 SHA가 고정된 동결 파일이라 고치지 않는다
(`test_tr38838_traffic.FROZEN_SOURCES`). 끔 계획은 그 러너의 `_task`를 그대로 쓴다. 켬이어도 관문은 그대로다 — seed 19–23 실행이 6-3·6-4 기록과 관문 키에서
같아야 하고, 그 일치가 플래그 사용의 허용 조건이다. 플래그 상태는 계획(`tick_acceleration`)과 결과의 `task`에 남는다(`config_summary`에는 없다).

관문 (`run --subset gate` → `compat` — 이 파일의 `compat`)
-------------------------------------------------------
- (라) seed 19–23의 `M6-d0`·`M6-d500`·`M6-d1000`·`P1star`·`P0`(25회)이 6-3·6-4가 쓴 같은 기록과 같아야 한다. 기준 기록:
  `M6-d0`·`P1star`·`P0` = 6-3 요약의 분모·기준선인 S3 상한 기록(1 s 창 — K13 P2·P1\\*, K14 P0, `baseline_index`), seed 19의 `M6-d0`·`P0`은
  여기에 더해 6-3 관문 기록과 6-4 d = 0 관문 기록(500 ms 창), `M6-d500`·`M6-d1000` = 6-4 P2-지연 기록. 비교는 본 평가 관문 규칙
  (`gate_compare` — `GATE_EXACT_KEYS`·`GATE_PHASE_KEYS`·1 s로 이어 붙인 원표본 SHA·KPI·채널 기록)이고, 500 ms 기록끼리는 같은 함수에 더해
  500 ms 원표본 SHA·창 경계·결정 행·결정 요약·KPI 전부(결정 수 키 포함)까지 같아야 한다.
- (나) DQN s1·TabularQ s1의 `round_080` 체크포인트로 S3a seed 19를 돌린 결과 = 6-3 기록(500 ms 기록끼리 규칙). 그리고 정책 20개 모두
  `round_080` 파일 SHA = `final.*` 파일 SHA, 스냅샷 SHA도 같음(계획이 확인해 적고 `compat`이 파일을 다시 해시한다).
- `compat`이 PASS여야 `run --subset main`이 배정된다(`eval_menu_rl_s3.gate_passed`와 같은 보고 형식 `compat.json`).

요약 (`summarize-mechanism`, `summarize-selected` — 판정 규칙은 사전 등록에 적힌 그대로, 해석은 저자)
-----------------------------------------------------------------------------------------------
- (라): L = 구간 최악 VO STA p95. seed 40–49에서 같은 seed끼리 짝지은 차이의 평균과 t 구간(자유도 9, t = 2.262). h = 평균(L_P1star − L_M6-d0)(VO12).
  H1: 평균(L_M1-d500 − L_M6-d500)(VO12) < 0이고 상한 < 0. H2: 평균(L_M1-d500 − L_M6-d0)(VO12) ≤ 0.25 h이고 상한 ≤ 0.5 h(h ≤ 0이면 규칙 밖 —
  "판정 불가"로 적는다). H3(보고만): 평균(L_M1-d0 − L_M6-d0)(첫 VO4·마지막 VO4). 구간별 표, BE 성공 바이트(P0 대비 %, 평균끼리의 비),
  seed 19–23 연결 표(자유도 4, 판정에 쓰지 않음).
- (나): seed 19–23(a)은 6-3 요약 함수(`rl_capture.capture_tables`·`reference_tables`·`be_tables`·`group_tables`·`action_tables` — 같은 S3 상한
  기준선) 그대로. seed 40–49(b·c)는 같은 양(포착률 = 결정 97 평균끼리의 비, RL − P1\\*·P2·P0, BE 바이트 P0 대비 %)을 (라)의 `P1star`·`M6-d0`·`P0`
  기록을 기준선으로 같은 식(정책별 자유도 9, 알고리즘별 정책 10개 t 자유도 9, 이원 부트스트랩)으로 내고, 짝 차이 "선택 − 마지막"(b − c)을 낸다.
  표에 "검증 seed 안 미리보기를 본 뒤의 사후 분석"을 적는다.

이 파일은 모듈 수준에서 표준 라이브러리와 기존 실험 모듈(`eval_menu_rl_s3`·`rl_capture`·`cwds_screen`)만 import한다. 기존 결과 폴더
(6-2·6-3·6-4·S3 상한)는 읽기만 한다 — 쓰는 곳은 `--out` 폴더뿐이고, 그 폴더가 기존 결과 폴더이거나 그 안이면 거부한다.
"""
from __future__ import annotations

import argparse
import csv
import functools
import json
import math
import os
from pathlib import Path
from statistics import mean, stdev
import subprocess
import sys
import traceback

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import eval_menu_rl_s3 as ev  # noqa: E402
from experiments import rl_capture as rc  # noqa: E402

FORMAT = 1
FOLLOWUP = "rl_capture_followup"
PREREG = "docs/PREREG-rl-capture-followup-2026-11-26.md"
#: 결정 166(저자, 2026-11-26): (나)·(라)·(마)를 모두 한다. 이 값은 (라)·(나) 계획의 것((마)는 `RETRAIN_DECISIONS`).
DECISIONS = ["166"]
#: 맥락: 80(마지막 정책), 97(포착률), 98(BE 보호 판 주 기준), 99(P2-지연 정의), 164(틱 가속 플래그 — 끔).
CONTEXT_DECISIONS = ["80", "97", "98", "99", "164"]
PLAN_KIND_MECH = "capture-followup-mechanism"
PLAN_KIND_SEL = "capture-followup-selected"
#: (마) 1단계 재학습의 평가 계획(사전 등록 §3, 결정 168).
PLAN_KIND_RETRAIN = "capture-followup-retrain"
#: 진입에 강한 규칙 실험의 계획(사전 등록 §4, 결정 170).
PLAN_KIND_RULE = "capture-followup-rule"
PLAN_KINDS = (PLAN_KIND_MECH, PLAN_KIND_SEL, PLAN_KIND_RETRAIN, PLAN_KIND_RULE)
#: 사전 등록 머리: 새 평가 seed 40–49(확인 판정용), 기존 평가 seed 19–23(연결·관문용).
NEW_SEEDS = tuple(range(40, 50))
LINK_SEEDS = tuple(ev.EVAL_SEEDS)
#: 결정 164 틱 가속 플래그 — (나)·(라) 모두 끈다(사전 등록 머리 "시뮬레이터 경로").
TICK_FLAGS = ("schedule_traffic", "skip_stable_rx", "jump_mac_events")
#: 틱 가속 켬 계획(`--tick-accel`)의 작업 dict 키. 끔(기본) 계획의 작업에는 이 키가 없다.
TICK_ACCEL_KEY = "tick_accel"
COMPAT_PARTIAL_JSON = "compat_partial.json"
SUMMARY_DIR = "summary"
MAIN_SUBSET = "main"

# ----------------------------------------------------------------------
# (라) 기전 실험
# ----------------------------------------------------------------------
MECH_SCENARIO = "S3a"
MECH_VARIANT = "beguard"
#: 사전 등록 §1 표의 일정 — (항목 묶음, d µs). 항목 묶음 "M6" = [P2 첫 항목, P2 가운데 항목, P2 첫 항목], "M1" = [P1* 항목, P2 가운데, P1*],
#: "P1star" = [P1*]×3, "P0" = 행동 없음. d는 결정 99의 0.5·1.0 s(`eval_menu_rl_s3.LAG_US`)와 0.
MECH_SCHEDULES = (("M6-d0", "M6", 0), ("M6-d500", "M6", 500_000), ("M6-d1000", "M6", 1_000_000),
                  ("M1-d0", "M1", 0), ("M1-d500", "M1", 500_000), ("M1-d1000", "M1", 1_000_000),
                  ("P1star", "P1star", 0), ("P0", "P0", 0))
MECH_NAMES = tuple(n for n, _, _ in MECH_SCHEDULES)
#: 사전 등록 §1 관문: seed 19–23의 이 다섯 일정이 6-3·6-4의 같은 기록과 같아야 한다.
MECH_GATE_NAMES = ("M6-d0", "M6-d500", "M6-d1000", "P1star", "P0")
#: 사전 등록 §1 표의 메뉴 이름(6-3 계획의 항목이 이 이름이 아니면 계획 이름을 따르고 경고 — 사전 등록 변경 기록 대상).
PREREG_ITEM_NAMES = dict(p2_on="M6", p2_off="OFF", p1star="M1")
VO12_PHASE = "p2-vo12-be12"
FIRST_VO4 = "p1-vo4-be12"
LAST_VO4 = "p3-vo4-be12"
#: 사전 등록 §1 H2: 점추정 ≤ h의 25 %, 95 % 구간 상한 ≤ h의 50 %.
H2_POINT_FRAC = 0.25
H2_UPPER_FRAC = 0.50

# ----------------------------------------------------------------------
# (나) 검증 선택
# ----------------------------------------------------------------------
#: 사전 등록 §2: 라운드 {20, 25, …, 80} 13점, 검증 seed 24–28 × S3a·S3b, 동률이면 늦은 라운드.
SEL_ROUNDS = tuple(range(20, 81, 5))
VALIDATION_SEEDS = (24, 25, 26, 27, 28)
VALIDATION_SCENARIOS = ("S3a", "S3b")
#: 학습 `validation.csv`의 보상 열(`train_menu_rl.VALIDATION_COLUMNS` — 에피소드 하나의 결정당 평균 보상 v3).
REWARD_COLUMN = "mean_reward"
LAST_ROUND = ev.EXPECTED_ROUNDS
#: 사전 등록 §2 관문: DQN s1과 TabularQ s1의 round_080으로 S3a seed 19.
SEL_GATE_POLICIES = (("dqn", 1), ("tabq", 1))
CHECKPOINT_EXT = {"tabq": ".json", "dqn": ".npz"}
SEL_SUBSETS = ("selected-link", "selected-new", "last-new")
POSTHOC_NOTE = "검증 seed 안 미리보기(독립 조언, DQN −3.84 ms)를 본 뒤의 사후 분석 — 보조 표로만 싣는다(사전 등록 §2)."

# ----------------------------------------------------------------------
# (마) 1단계 재학습 평가 (사전 등록 §3 "1단계", 결정 168)
# ----------------------------------------------------------------------
#: 결정 166((마)를 한다)·168(1단계 설계 고정). (라)·(나) 계획의 `DECISIONS`는 그대로 둔다(그 계획 바이트를 바꾸지 않는다).
RETRAIN_DECISIONS = ["166", "168"]
#: 맥락: 80(마지막 정책), 97(포착률), 98(BE 보호 판 주 기준), 164·167(틱 가속 — (마) 학습·평가 모두 켬이 조건부로 허용).
RETRAIN_CONTEXT_DECISIONS = ["80", "97", "98", "164", "167"]
RETRAIN_ALGO = "dqn"
#: 사전 등록 §3 1단계: 학습 seed 1–10(6-2와 같은 초기 신경망·탐험 난수 — 손실 변경만 짝지어 비교).
RETRAIN_SEEDS = tuple(range(1, 11))
#: 재학습 결과 폴더 안 학습 한 회의 폴더 이름(6-2와 같은 규칙 `main_<algo>_s<seed>`).
RETRAIN_RUN_DIR = "main_dqn_s{seed}"
#: 재학습 정책의 계획 이름 — 관문에서 쓰는 6-2 정책 이름(`DQN-s1`)과 겹치지 않게.
RETRAIN_NAME = "DQN-nohuber-s{seed}"
#: 사전 등록 §3: 바꾸는 것 하나(`huber_delta` 1.0 → 1e9)와 틱 가속 표시(결정 167). {키: (재학습 값, 6-2 쪽에 허용하는 값들)} —
#: 6-2 쪽은 키가 없거나(None = `train_menu_rl.CONFIG_DEFAULTS`의 기본) 기본값이어야 한다.
RETRAIN_CHANGED = {"huber_delta": (1e9, (None, 1.0)), "tick_accel": (True, (None, False))}
#: 학습 내용과 무관한 실행 기록 키 — 다르면 적기만 한다. `git_head`(실행 커밋), `worker_python`·`workers`(워커 해석기 경로와 프로세스 수 —
#: `train_menu_rl.RESUME_KEYS` 밖("프로세스 수는 바뀌어도 된다"), 기계 간 대조 `xmachine_check_20261126`에서 학습 산출물 바이트 동일;
#: 6-2 자신도 seed 6–10은 다른 기계의 경로·s6은 워커 6개라 기계마다 다르다).
RETRAIN_RUNTIME_KEYS = ("git_head", "worker_python", "workers")
#: (나)와 같은 생각의 관문: 6-2 DQN s1 마지막 정책을 이 계획의 경로(같은 틱 가속 선택)로 seed 19에서 돌려 6-3 기록과 맞댄다. S3a·S3b 둘 —
#: (ⅰ)이 S3b도 돌므로 두 시나리오 경로를 모두 확인한다.
RETRAIN_GATE_POLICY = ("dqn", 1)
RETRAIN_GATE_SCENARIOS = ("S3a", "S3b")
RETRAIN_SUBSETS = ("retrain-link", "retrain-new")
RETRAIN_HEADER = ("사전 등록된 (마) 1단계 재학습(결정 168 — DQN `huber_delta` 1.0 → 1e9, 나머지는 6-2 그대로)의 평가다. "
                  "주 결과(결정 80의 마지막 정책, 6-3 본 평가)는 바뀌지 않는다.")
#: "6.0 s 결정" = 6.0–6.5 s에 적용되는 결정(REVIEW-rl-capture-2026-11-26 §0) — S3a 밀집 구간(VO12) 첫 결정 창의 시작 시각.
ENTRY_DECISION_US = 6_000_000
#: 6.0 s 항목 무리(사전 등록 §3 0단계의 분류 — 진입에 약한 무리 M6·M3 계열, 덜 다치는 무리 M1·M4 계열과 OFF, 그 밖 M7·M8 계열). -be5 포함.
ITEM_FAMILIES = {"weak": ("M6", "M3"), "robust": ("M1", "M4", "OFF"), "other": ("M7", "M8")}
FAMILY_ORDER = ("weak", "robust", "other", "unclassified")

# ----------------------------------------------------------------------
# 진입에 강한 규칙 실험 (사전 등록 §4, 결정 170)
# ----------------------------------------------------------------------
#: 결정 170(저자, 2026-11-26): 결정 106 단말 수 규칙에서 낮은 수 쪽 항목만 P2의 M6 → P1*의 M1로 바꾼 규칙 하나를 새 seed 50–59로 확인한다.
#: (라)·(나)·(마) 계획의 상수(`DECISIONS`·`RETRAIN_DECISIONS`)는 그대로 둔다(그 계획 바이트를 바꾸지 않는다).
RULE_DECISIONS = ["170"]
#: 맥락: 97(포착률), 98(BE 보호 판), 106·145(단말 수 규칙과 그 낮은 수 항목 M6), 135(메뉴 v3 규칙 항목 다시 읽기), 164·167(틱 가속).
RULE_CONTEXT_DECISIONS = ["97", "98", "106", "135", "145", "164", "167"]
#: 사전 등록 §4: 새 seed 50–59(확인용, 저장소에서 쓰인 적 없음 — 2026-11-26 grep).
RULE_SEEDS = tuple(range(50, 60))
RULE_M1 = "rule-M1"
RULE_M6 = "rule-M6"
#: 비교 대상 중 (라)의 일정 정의를 그대로 쓰는 넷(`mechanism_schedule`).
RULE_FIXED_NAMES = ("P1star", "M6-d0", "P0", "M1-d500")
RULE_NAMES = (RULE_M1, RULE_M6) + RULE_FIXED_NAMES
#: 사전 등록 §4 문구의 항목 표기. 계획은 6-3·6-5 계획에서 읽고, 이것과 다르면 계획의 표기를 따르고 표시한다(변경 기록 대상).
PREREG_RULE_LABELS = dict(m1="a2_cw7-7_ds2_p4_q1", m6="a2_cw3-7_ds0_p4_q1", off="nopedca_be3")
#: 결정 시각별 행동: S3a 구간 경계 6 s(VO4 → VO12) 뒤 첫 OFF 결정, 12 s(VO12 → VO4) 뒤 첫 켬 결정.
RULE_OFF_AFTER_US = 6_000_000
RULE_ON_AFTER_US = 12_000_000
#: 결정 시각표를 낼 일정(행동이 있는 것 — P0은 행동 없음, P1star는 끔이 없다).
RULE_SWITCH_NAMES = (RULE_M1, RULE_M6, "M1-d500", "M6-d0")
RULE_HEADER = ("사전 등록된 진입에 강한 규칙 실험(결정 170, PREREG §4)이다. 학습은 없다. M1은 정적 오라클 그리드로 고른 최선 고정 항목(사전 지식)이고, "
               "규칙 설계는 (라) 결과를 본 뒤라 새 seed 50–59로 확인한다.")


# ======================================================================
# 공통 — 계획 파일·출력 폴더
# ======================================================================
def followup_source_sha() -> dict:
    return {"experiments/rl_capture_followup.py": cs.file_sha(Path(__file__).resolve())}


def followup_dirty() -> list[str]:
    out = ev._git("status", "--porcelain", "--", "experiments/rl_capture_followup.py")
    return [line[3:] for line in out.splitlines() if line.strip()]


def load_followup_plan(path, kind: str | None = None) -> dict:
    plan = ev.load_plan(path)
    if plan.get("plan_kind") not in PLAN_KINDS or (kind is not None and plan["plan_kind"] != kind):
        raise ValueError(f"{path}: 이 파일의 계획({kind or ' 또는 '.join(PLAN_KINDS)})이 아니다")
    return plan


def guard_out(out, protected) -> Path:
    """`out`이 기존 결과 폴더(읽기만 하는 6-2·6-3·6-4·S3 상한)와 같거나 그 안이면 거부한다."""
    o = Path(out).resolve()
    for p in protected:
        q = Path(p).resolve()
        if o == q or q in o.parents or o in q.parents:
            raise ValueError(f"출력 폴더 {out}가 읽기만 하는 기존 결과 폴더 {p}와 겹친다 — 새 폴더를 쓴다")
    return Path(out)


def write_plan(out: Path, plan: dict, *, snaps=None, overwrite=False) -> dict:
    """같은 계획이면 통과, 다른 종류의 계획이면 `--overwrite`로도 거부, 같은 종류의 다른 계획은 `--overwrite`면 옛것을 `superseded/`로."""
    existing = out / ev.PLAN_JSON
    if existing.exists():
        old = cs.read_json(existing)
        if old == json.loads(cs.canonical(plan)):
            return plan
        if old.get("plan_kind") != plan["plan_kind"]:
            raise ValueError(f"{out}에 다른 종류의 계획({old.get('experiment')}/{old.get('plan_kind')})이 있다 — --overwrite로도 "
                             "옮기지 않는다(새 출력 폴더를 쓴다)")
        if not overwrite:
            raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(옛 결과를 옮기려면 --overwrite)")
        moved = ev._supersede(out, ev.RESULT_ENTRIES + (COMPAT_PARTIAL_JSON,))
        print(json.dumps(dict(superseded=str(moved)), ensure_ascii=False), flush=True)
    for name, snap in (snaps or {}).items():
        cs.immutable_json(out / "policies" / f"{name}.json", snap)
    cs.immutable_json(existing, plan)
    return plan


def require_clean_sources() -> None:
    dirty = ev.sources_dirty() + followup_dirty()
    if dirty:
        raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")


def load_eval_plan(eval_dir) -> dict:
    """6-3 RL 본 평가 계획(plan_kind 없음)."""
    plan = ev.load_plan(ev.resolve(eval_dir) / ev.PLAN_JSON)
    if plan.get("plan_kind") is not None:
        raise ValueError(f"{eval_dir}: RL 본 평가 계획이 아니다(plan_kind {plan.get('plan_kind')})")
    return plan


def load_lag_plan(lag_dir, eval_plan) -> dict:
    """6-4 P2-지연 계획 — 본 평가와 같은 S3 상한 폴더여야 한다."""
    plan = ev.load_plan(ev.resolve(lag_dir) / ev.PLAN_JSON)
    if plan.get("plan_kind") != ev.PLAN_KIND_LAGGED:
        raise ValueError(f"{lag_dir}: 결정 99 P2-지연 계획이 아니다")
    if plan["baselines"] != eval_plan["baselines"]:
        raise ValueError(f"P2-지연 계획의 S3 상한 폴더 {plan['baselines']} ≠ 본 평가의 것 {eval_plan['baselines']}")
    return plan


def with_tick_accel(tasks: list[dict]) -> list[dict]:
    """틱 가속 켬(`--tick-accel`): 모든 작업 dict에 `TICK_ACCEL_KEY` = True를 더한다 — 이 파일의 워커(`_task`)가 이 키를 보고 결정 164의
    세 플래그를 켠다. 결과의 `task`에도 남는다(`config_summary`에는 이 플래그가 없다). 끔(기본)이면 키를 더하지 않는다."""
    return [dict(t, **{TICK_ACCEL_KEY: True}) for t in tasks]


def _tick_accel_build(seed, *, inner):
    """결정 164 틱 가속 세 플래그를 켠 설정(`benchmark_tick_cost.py`의 `scenario_factory`와 같은 감쌈)."""
    config = inner(seed)
    for name in TICK_FLAGS:
        setattr(config, name, True)
    return config


def build_scenario(task: dict, *, trace: bool = True, base=None):
    """`eval_menu_rl_s3.build_scenario`(또는 `base`)의 결과 그대로 — 작업의 `TICK_ACCEL_KEY`가 참일 때만 빌드를 감싸 세 플래그를 켠다
    (키가 없거나 거짓이면 같은 객체를 돌려준다)."""
    from dataclasses import replace

    spec, layout = (base or ev.build_scenario)(task, trace=trace)
    if not task.get(TICK_ACCEL_KEY):
        return spec, layout
    spec = replace(spec, build=functools.partial(_tick_accel_build, inner=spec.build))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec, layout


def plan_tick_on(plan: dict) -> bool:
    return bool((plan.get("tick_acceleration") or {}).get("all_on"))


def task_main(plan_path, out, task_id) -> int:
    """이 파일의 `_task`(틱 가속 켬 계획 전용 워커): 계획의 이 파일 SHA를 확인하고, `eval_menu_rl_s3.build_scenario`를 이 파일의
    `build_scenario`로 바꿔 끼운 뒤 그 러너의 `task_main`(= `execute` → `measure`)을 부른다. 실패는 그 러너와 같은 `failures/<id>.json`."""
    try:
        plan = load_followup_plan(plan_path)
        if plan.get("followup_source_sha") != followup_source_sha():
            raise ValueError("rl_capture_followup.py SHA가 계획과 다르다 — 실행 중단(계획을 만든 커밋으로 돌아가거나 새 계획)")
        if not plan_tick_on(plan):
            raise ValueError("틱 가속 끔 계획은 eval_menu_rl_s3.py _task로 돈다(이 워커는 켬 계획 전용)")
    except Exception as exc:  # 기록하고 끝(마스터가 센다)
        cs.atomic_json(Path(out) / "failures" / f"{task_id}.json", dict(
            format=ev.FORMAT, status="failed", task_id=task_id, error=repr(exc),
            traceback="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)), finished_utc=cs.utc_now()))
        print(repr(exc), file=sys.stderr)
        return 1
    ev.build_scenario = functools.partial(build_scenario, base=ev.build_scenario)
    return ev.task_main(plan_path, out, task_id)


def tick_flags_check(tasks: list[dict]) -> dict:
    """시나리오마다 실제 시뮬레이터 설정(`build_scenario` → `build(seed)`)의 틱 가속 플래그가 작업의 선택과 같은가(끔이면 셋 다 False,
    켬이면 셋 다 True — 한 계획 안에서 섞이면 거부). 켬이면 플래그가 실제로 작동하는 위상(BSS 하나·ideal PHY·숨은 단말 0 —
    `Simulator._fast_topology`와 같은 조건)인지도 적고, 아니면 거부한다."""
    modes = {bool(t.get(TICK_ACCEL_KEY)) for t in tasks}
    if len(modes) != 1:
        raise ValueError("한 계획 안에서 틱 가속 켬·끔 작업이 섞였다")
    (on,) = modes
    from pedca_sim.config import PhyModel

    out = {}
    for scenario in sorted({t["scenario"] for t in tasks}):
        t = next(t for t in tasks if t["scenario"] == scenario)
        spec, _ = build_scenario(t)
        cfg = spec.build(t["seed"])
        vals = {f: bool(getattr(cfg, f)) for f in TICK_FLAGS}
        if set(vals.values()) != {on}:
            raise ValueError(f"{scenario}: 틱 가속 플래그 {vals}가 계획의 선택({'켬' if on else '끔'})과 다르다")
        if on:
            fast = len(cfg.bss) == 1 and cfg.phy_model is PhyModel.IDEAL and cfg.num_hidden == 0
            if not fast:
                raise ValueError(f"{scenario}: 틱 가속 플래그가 작동하지 않는 위상이다(BSS 하나·ideal·숨은 단말 0이 아님)")
            vals = dict(vals, fast_topology=True)
        out[scenario] = vals
    if not on:
        return dict(flags=list(TICK_FLAGS), all_off=True, checked=out,
                    note="decision 164 tick-acceleration flags stay off (prereg header) - same simulator path as 6-3")
    return dict(flags=list(TICK_FLAGS), all_off=False, all_on=True, task_key=TICK_ACCEL_KEY, worker="rl_capture_followup.py _task", checked=out,
                note="tick acceleration ON (--tick-accel, decision 164 flags all True, requested by the main session "
                     "2026-11-26 - deviates from the prereg header; the gate against the 6-3/6-4 records is the acceptance "
                     "check that licenses the flags)")


def _rl500_ref(plan: dict, out_dir, task_id: str) -> dict:
    """500 ms RL 평가 형식 기록(6-3·6-4) 하나 — 계보(계획 SHA·task·부가 파일)를 확인하고 고정할 값."""
    rec = ev.load_records(plan, ev.resolve(out_dir), [task_id])[task_id]
    return dict(mode="rl500", path=ev.rel(ev.resolve(out_dir) / "tasks" / f"{task_id}.json"), task_id=task_id,
                plan_sha=ev.plan_sha(plan), result_sha=rec["result_sha"], window_us=rec["result"].get("window_us"))


def _s3_ref(index: dict, key) -> dict:
    """S3 상한 기록(1 s 창) 하나 — `read_baseline_record`로 축·SHA·계보를 확인하고 고정할 값."""
    entry = index[key]
    variant, policy, scenario, seed = key
    rec = ev.read_baseline_record(entry, variant=variant, policy=policy, scenario=scenario, seed=seed)
    return dict(mode="s3", path=ev.rel(entry["path"]), task_id=entry["task_id"], source=entry["source"],
                result_sha=rec["result_sha"], window_us=rec["result"]["window_us"], schedule=entry["schedule"])


# ======================================================================
# (라) 기전 실험 — 계획
# ======================================================================
def mechanism_items(eval_plan: dict) -> dict:
    """6-3 계획의 S3 상한 기록에서 항목 표기를 읽는다: P2 = BE 보호 판 S3a P2 일정(seed 19–23에서 하나, 관문 P2와 같음),
    P1* = BE 보호 판 S3a P1\\* 일정(모든 구간 같은 항목 하나). [켬, 끔, 켬] 모양이 아니거나 메뉴에 없으면 거부."""
    menu = ev.plan_menu(eval_plan)
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    if ev.k15_menu_name(k15) != ev.plan_menu_name(eval_plan):
        raise ValueError("6-3 계획의 메뉴가 K15 상한 계획의 메뉴와 다르다")
    index = ev.baseline_index(k15, k14)
    p2 = {tuple(index[(MECH_VARIANT, "P2", MECH_SCENARIO, s)]["schedule"]) for s in LINK_SEEDS}
    p1 = {tuple(index[(MECH_VARIANT, "P1star", MECH_SCENARIO, s)]["schedule"]) for s in LINK_SEEDS}
    if len(p2) != 1 or len(p1) != 1:
        raise ValueError(f"seed 19–23의 P2·P1* 일정이 하나가 아니다 (P2 {sorted(p2)}, P1* {sorted(p1)})")
    (p2s,), (p1s,) = p2, p1
    if list(p2s) != list(eval_plan["references"]["P2beguard"]["schedule"]):
        raise ValueError("S3 상한 P2 일정이 6-3 관문 P2 일정과 다르다")
    if len(p2s) != 3 or p2s[0] != p2s[2] or p2s[0] == p2s[1] or len(set(p1s)) != 1 or len(p1s) != 3:
        raise ValueError(f"일정 모양이 사전 등록 §1과 다르다: P2 {p2s}, P1* {p1s}")
    on, off, p1item = p2s[0], p2s[1], p1s[0]
    for label in (on, off, p1item):
        if label not in menu.labels:
            raise ValueError(f"항목 {label!r}이 메뉴 {ev.plan_menu_name(eval_plan)}에 없다")
    if menu.labels.index(off) not in menu.off_indices:
        raise ValueError(f"P2 가운데 항목 {off}가 끔이 아니다")
    if p1item in (on, off):
        raise ValueError(f"P1* 항목 {p1item}이 P2 항목과 같다 — 사전 등록 §1의 대비가 성립하지 않는다")
    names = {k: menu.name_of(menu.labels.index(v)) for k, v in dict(p2_on=on, p2_off=off, p1star=p1item).items()}
    return dict(labels=dict(p2_on=on, p2_off=off, p1star=p1item), names=names,
                prereg_names=dict(PREREG_ITEM_NAMES), names_match_prereg=names == PREREG_ITEM_NAMES)


def mechanism_schedule(name: str, items: dict) -> dict:
    """일정 이름 → 작업 필드(`kind`·`schedule`·`lag_us`). P0은 행동 없음."""
    spec = {n: (base, lag) for n, base, lag in MECH_SCHEDULES}
    if name not in spec:
        raise ValueError(f"알 수 없는 일정 {name!r}")
    base, lag = spec[name]
    lab = items["labels"]
    if base == "P0":
        return dict(kind="P0")
    if base == "P1star":
        sched = [lab["p1star"]] * 3
    else:
        on = lab["p2_on"] if base == "M6" else lab["p1star"]
        sched = [on, lab["p2_off"], on]
    return dict(kind="schedule", schedule=sched, lag_us=lag, variant=MECH_VARIANT)


def mech_task_id(name: str, seed: int) -> str:
    return f"mech-{name}-{MECH_SCENARIO}-s{seed}"


def mechanism_gate_references(eval_plan, eval_dir, lag_plan, lag_dir, items) -> dict:
    """관문 작업마다 맞댈 기록 목록 {task_id: [기준 기록, …]}(모듈 독스트링 "관문")."""
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    index = ev.baseline_index(k15, k14)
    eval_tasks = {t["task_id"]: t for t in eval_plan["tasks"]}
    lag_tasks = {t["task_id"]: t for t in lag_plan["tasks"]}
    out = {}
    for name in MECH_GATE_NAMES:
        want = mechanism_schedule(name, items)
        for seed in LINK_SEEDS:
            refs = []
            if name == "P0":
                refs.append(_s3_ref(index, (None, "P0", MECH_SCENARIO, seed)))
            elif name == "P1star":
                r = _s3_ref(index, (MECH_VARIANT, "P1star", MECH_SCENARIO, seed))
                if r["schedule"] != want["schedule"]:
                    raise ValueError(f"P1star 기준 기록의 일정 {r['schedule']} ≠ {want['schedule']}")
                refs.append(r)
            elif name == "M6-d0":
                r = _s3_ref(index, (MECH_VARIANT, "P2", MECH_SCENARIO, seed))
                if r["schedule"] != want["schedule"]:
                    raise ValueError(f"M6-d0 기준 기록의 일정 {r['schedule']} ≠ {want['schedule']}")
                refs.append(r)
            if seed == ev.GATE_SEED and name in ("M6-d0", "P0"):
                tid = "gate-P0-S3a-s19" if name == "P0" else ev.EVAL_GATE_P2_ID
                t = eval_tasks.get(tid)
                if t is None or t["kind"] != want["kind"] or t.get("schedule") != want.get("schedule"):
                    raise ValueError(f"6-3 관문 작업 {tid}의 종류·일정이 {name}과 다르다")
                refs.append(_rl500_ref(eval_plan, eval_dir, tid))
                if name == "M6-d0":
                    t = lag_tasks.get(ev.LAG_GATE_ID)
                    if t is None or t.get("schedule") != want["schedule"] or int(t.get("lag_us", -1)) != 0:
                        raise ValueError(f"6-4 관문 작업 {ev.LAG_GATE_ID}의 일정·d가 M6-d0과 다르다")
                    refs.append(_rl500_ref(lag_plan, lag_dir, ev.LAG_GATE_ID))
            if name in ("M6-d500", "M6-d1000"):
                tid = ev.lag_task_id(MECH_VARIANT, want["lag_us"], MECH_SCENARIO, seed)
                t = lag_tasks.get(tid)
                if t is None or t.get("schedule") != want["schedule"] or int(t.get("lag_us", -1)) != want["lag_us"]:
                    raise ValueError(f"6-4 작업 {tid}의 일정·d가 {name}과 다르다")
                refs.append(_rl500_ref(lag_plan, lag_dir, tid))
            if not refs:
                raise ValueError(f"관문 작업 {name} seed {seed}에 기준 기록이 없다")
            out[mech_task_id(name, seed)] = refs
    return out


def enumerate_mechanism_tasks(items: dict, gate_refs: dict) -> list[dict]:
    """8 일정 × (seed 19–23 + 40–49) = 120. 관문 = seed 19–23의 `MECH_GATE_NAMES`(25), 나머지 = main(95)."""
    tasks = []
    for name in MECH_NAMES:
        fields = mechanism_schedule(name, items)
        for seed in LINK_SEEDS + NEW_SEEDS:
            tid = mech_task_id(name, seed)
            gate = name in MECH_GATE_NAMES and seed in LINK_SEEDS
            extra = {k: v for k, v in fields.items() if k != "kind"}
            extra["schedule_name"] = name
            if gate:
                extra["gate_references"] = gate_refs[tid]
            tasks.append(ev._task(tid, "gate" if gate else MAIN_SUBSET, fields["kind"], name, MECH_SCENARIO, seed, **extra))
    return tasks


def mechanism_design(items: dict) -> dict:
    return dict(
        prereg=PREREG + " §1", decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
        scenario=f"{MECH_SCENARIO} 16000 B spread, BE-guarded variant, menu {{menu}}, 500 ms decisions (same builder/env/path as "
                 "the RL evaluation 6-3: eval_menu_rl_s3.build_scenario + measure)",
        schedules={n: dict(base=b, lag_us=lag) for n, b, lag in MECH_SCHEDULES},
        items=items, lag_rule="decision 99: item at decision time t = item of the phase containing t - d (first phase if t - d < 0); "
                              "re-issued every 500 ms decision as menu actions (MenuSchedulePolicy, warm-up [0, 1 s) undecided)",
        seeds=dict(confirm=list(NEW_SEEDS), link=list(LINK_SEEDS)),
        gate="seed 19-23 runs of " + ", ".join(MECH_GATE_NAMES) + " equal the records 6-3/6-4 used (S3 upper-bound 1 s records via "
             "eval_menu_rl_s3.gate_compare; 500 ms records via gate_compare plus 500 ms samples SHA, window bounds, decision rows, "
             "decision summary and full KPI)",
        statistics="seeds 40-49 paired differences, t df 9 (2.262); h = mean(L_P1star - L_M6-d0)(VO12); H1, H2 (25 %/50 % of h), "
                   "H3 report only; seeds 19-23 linkage only")


def create_mechanism_plan(out, *, eval_dir, lag_dir, overwrite=False, dry_run=False, require_clean=True,
                          tick_accel=False) -> dict:
    """(라) 계획을 만든다(새 출력 폴더). 6-3·6-4·S3 상한 기록은 읽기만 한다."""
    eval_plan = load_eval_plan(eval_dir)
    lag_plan = load_lag_plan(lag_dir, eval_plan)
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    guard_out(out, [ev.resolve(eval_dir), ev.resolve(lag_dir), ev.resolve(k15), ev.resolve(k14)])
    if require_clean and not dry_run:
        require_clean_sources()
    items = mechanism_items(eval_plan)
    gate_refs = mechanism_gate_references(eval_plan, eval_dir, lag_plan, lag_dir, items)
    tasks = enumerate_mechanism_tasks(items, gate_refs)
    if tick_accel:
        tasks = with_tick_accel(tasks)
    menu_name = ev.plan_menu_name(eval_plan)
    design = mechanism_design(items)
    design["scenario"] = design["scenario"].replace("{menu}", menu_name)
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=PLAN_KIND_MECH, followup=FOLLOWUP,
                git_commit=cs.git_head_or_none(), source_sha=ev.source_hashes(), followup_source_sha=followup_source_sha(),
                design=design, **ev.menu_fields(menu_name), baselines=dict(eval_plan["baselines"]),
                linked=dict(eval_dir=ev.rel(ev.resolve(eval_dir)), eval_plan_sha=ev.plan_sha(eval_plan),
                            lag_dir=ev.rel(ev.resolve(lag_dir)), lag_plan_sha=ev.plan_sha(lag_plan)),
                tick_acceleration=tick_flags_check(tasks), items=items, policies=[], tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         MAIN_SUBSET: [t["task_id"] for t in tasks if t["group"] == MAIN_SUBSET],
                         "confirm": [t["task_id"] for t in tasks if t["seed"] in NEW_SEEDS],
                         "link": [t["task_id"] for t in tasks if t["seed"] in LINK_SEEDS],
                         "cpython-crosscheck": []})
    if dry_run:
        return plan
    return write_plan(Path(out), plan, overwrite=overwrite)


# ======================================================================
# (나) 검증 선택 — 선택 규칙과 계획
# ======================================================================
def read_validation(path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def select_round(rows: list[dict], *, rounds=SEL_ROUNDS, seeds=VALIDATION_SEEDS, scenarios=VALIDATION_SCENARIOS,
                 column=REWARD_COLUMN) -> dict:
    """사전 등록 §2 선택 규칙. 라운드마다 (시나리오, 검증 seed) 10행의 `column` 평균(정확한 합 `math.fsum` / 10). 최댓값 라운드, 동률이면
    늦은 라운드. 라운드·행이 빠지거나 겹치거나 값이 유한하지 않으면 거부. `rounds` 밖의 라운드(5–15)는 보지 않는다."""
    want = {(s, e) for s in scenarios for e in seeds}
    by_round: dict = {}
    decisions = set()
    for r in rows:
        rnd = int(r["round"])
        if rnd not in rounds:
            continue
        key = (r["scenario"], int(r["seed"]))
        if key not in want:
            raise ValueError(f"라운드 {rnd}: 검증 칸 밖의 행 {key}")
        cell = by_round.setdefault(rnd, {})
        if key in cell:
            raise ValueError(f"라운드 {rnd}: 행이 겹친다 {key}")
        if column not in r:
            raise ValueError(f"validation.csv에 보상 열 {column!r}가 없다")
        v = float(r[column])
        if not math.isfinite(v):
            raise ValueError(f"라운드 {rnd} {key}: 보상이 유한하지 않다 ({r[column]!r})")
        cell[key] = v
        if r.get("decisions") not in (None, ""):
            decisions.add(int(r["decisions"]))
    for rnd in rounds:
        if set(by_round.get(rnd, {})) != want:
            raise ValueError(f"라운드 {rnd}: 검증 행이 {len(want)}개(시나리오 × seed)가 아니다")
    means = {rnd: math.fsum(by_round[rnd][k] for k in sorted(want)) / len(want) for rnd in rounds}
    best = max(means.values())
    ties = [rnd for rnd in rounds if means[rnd] == best]
    chosen = max(ties)
    return dict(round=chosen, mean_reward=means[chosen], last_round=max(rounds), last_mean_reward=means[max(rounds)],
                ties=ties, means={str(rnd): means[rnd] for rnd in rounds}, decisions_per_episode=sorted(decisions))


def _ext_of(algo: str) -> str:
    if algo not in CHECKPOINT_EXT:
        raise ValueError(f"알 수 없는 알고리즘 {algo!r}")
    return CHECKPOINT_EXT[algo]


def round_checkpoint(run_dir: Path, algo: str, rnd: int) -> Path:
    """`train_menu_rl.checkpoint_path`와 같은 이름(checkpoints/round_NNN.{json|npz})."""
    return run_dir / "checkpoints" / f"round_{rnd:03d}{_ext_of(algo)}"


def run_dirs(eval_plan: dict, checkpoint_root=None) -> dict:
    """6-3 정책 → 학습 결과 폴더. 기본은 6-3 계획의 체크포인트 경로의 부모, `checkpoint_root`를 주면 그 아래 같은 이름의 폴더."""
    out = {}
    for p in eval_plan["policies"]:
        cp = Path(p["checkpoint"])
        if cp.suffix != _ext_of(p["algo"]) or cp.stem != "final":
            raise ValueError(f"{p['name']}: 6-3 체크포인트 {cp}가 final{_ext_of(p['algo'])}이 아니다")
        out[p["name"]] = (ev.resolve(checkpoint_root) / cp.parent.name) if checkpoint_root else ev.resolve(cp.parent)
    return out


def selection_table(eval_plan: dict, checkpoint_root=None) -> list[dict]:
    """정책 20개의 선택 행(체크포인트 없이 — validation.csv와 config.json만 읽는다)."""
    dirs = run_dirs(eval_plan, checkpoint_root)
    rows = []
    for p in sorted(eval_plan["policies"], key=lambda p: (p["algo"], p["train_seed"])):
        d = dirs[p["name"]]
        cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
        val = cfg.get("validation") or {}
        if list(val.get("seeds") or []) != list(VALIDATION_SEEDS) or list(val.get("scenarios") or []) != list(VALIDATION_SCENARIOS):
            raise ValueError(f"{d}: 검증 seed·시나리오 {val.get('seeds')}·{val.get('scenarios')} ≠ 사전 등록 "
                             f"{list(VALIDATION_SEEDS)}·{list(VALIDATION_SCENARIOS)}")
        if (cfg.get("algo"), cfg.get("seed")) != (p["algo"], p["train_seed"]):
            raise ValueError(f"{d}: config의 알고리즘·seed가 6-3 정책 {p['name']}와 다르다")
        path = d / "validation.csv"
        sel = select_round(read_validation(path))
        rows.append(dict(policy=p["name"], algo=p["algo"], train_seed=p["train_seed"], run_dir=ev.rel(d),
                         validation_csv=ev.rel(path), validation_sha256=cs.file_sha(path), **sel))
    return rows


def selection_text(rows: list[dict]) -> str:
    lines = ["| 정책 | 선택 라운드 | 선택 라운드 평균 보상 | 80라운드 평균 보상 | 동률 라운드 |", "|---|---:|---:|---:|---|"]
    for r in rows:
        lines.append(f"| {r['policy']} | {r['round']} | {r['mean_reward']:.4f} | {r['last_mean_reward']:.4f} | "
                     f"{', '.join(map(str, r['ties'])) if len(r['ties']) > 1 else '—'} |")
    return "\n".join(lines)


def sel_task_id(part: str, policy: str, scenario: str, seed: int) -> str:
    return f"{part}-{policy}-{scenario}-s{seed}"


def selected_policies(eval_plan: dict, selection: list[dict], checkpoint_root=None) -> tuple[list[dict], dict, list[dict]]:
    """정책 항목(마지막 20 + 선택 20 + 관문 round_080 2), 스냅샷, round_080 ↔ final 확인(20)."""
    menu_name = ev.plan_menu_name(eval_plan)
    dirs = run_dirs(eval_plan, checkpoint_root)
    by_name = {p["name"]: p for p in eval_plan["policies"]}
    entries, snaps, weights = [], {}, []
    gate_keys = set(SEL_GATE_POLICIES)
    for row in selection:
        p = by_name[row["policy"]]
        d = dirs[p["name"]]
        cfg_path = d / "config.json"
        if cs.file_sha(cfg_path) != p["config_sha256"]:
            raise ValueError(f"{cfg_path}: config SHA가 6-3 계획과 다르다")
        final = d / Path(p["checkpoint"]).name
        last, last_snap = ev.policy_entry(final, name=p["name"], config_path=cfg_path, menu_name=menu_name)
        if (last["checkpoint_sha256"], last["snapshot_sha256"]) != (p["checkpoint_sha256"], p["snapshot_sha256"]):
            raise ValueError(f"{final}: 마지막 정책의 체크포인트·스냅샷 SHA가 6-3 계획과 다르다")
        last.update(round=LAST_ROUND, role="last")
        r80 = round_checkpoint(d, p["algo"], LAST_ROUND)
        r80_entry, r80_snap = ev.policy_entry(r80, name=f"{p['name']}-r{LAST_ROUND:03d}", config_path=cfg_path,
                                              menu_name=menu_name)
        weights.append(dict(policy=p["name"], round_checkpoint=ev.rel(r80), round_sha256=r80_entry["checkpoint_sha256"],
                            final_checkpoint=ev.rel(final), final_sha256=last["checkpoint_sha256"],
                            round_snapshot_sha256=r80_entry["snapshot_sha256"], final_snapshot_sha256=last["snapshot_sha256"],
                            equal=(r80_entry["checkpoint_sha256"] == last["checkpoint_sha256"]
                                   and r80_entry["snapshot_sha256"] == last["snapshot_sha256"])))
        sel_cp = round_checkpoint(d, p["algo"], row["round"])
        sel, sel_snap = ev.policy_entry(sel_cp, name=f"{p['name']}-sel", config_path=cfg_path, menu_name=menu_name)
        sel.update(round=row["round"], role="selected", validation_sha256=row["validation_sha256"])
        entries += [last, sel]
        snaps[last["name"]], snaps[sel["name"]] = last_snap, sel_snap
        if (p["algo"], p["train_seed"]) in gate_keys:
            r80_entry.update(round=LAST_ROUND, role="gate-round080")
            entries.append(r80_entry)
            snaps[r80_entry["name"]] = r80_snap
    if len(snaps) != len(entries):
        raise ValueError("정책 이름이 겹친다")
    return entries, snaps, weights


def enumerate_selected_tasks(entries: list[dict], eval_plan: dict, eval_dir) -> list[dict]:
    """관문 2 + (a) 선택 × 19–23 × S3a·S3b + (b) 선택 × 40–49 × S3a + (c) 마지막 × 40–49 × S3a."""
    tasks = []
    eval_ids = {t["task_id"] for t in eval_plan["tasks"]}
    by_role = {}
    for e in entries:
        by_role.setdefault(e["role"], []).append(e)
    order = lambda e: (e["algo"] != "dqn", e["train_seed"])  # noqa: E731 — DQN 먼저(6-3 관문 순서와 무관, 표시용)
    for e in sorted(by_role.get("gate-round080", []), key=order):
        base = e["name"][: -len(f"-r{LAST_ROUND:03d}")]
        ref_id = f"eval-{base}-{ev.GATE_SCENARIO}-s{ev.GATE_SEED}"
        if ref_id not in eval_ids:
            raise ValueError(f"6-3 계획에 {ref_id}가 없다")
        tasks.append(ev._task(f"gate-{e['name']}-{ev.GATE_SCENARIO}-s{ev.GATE_SEED}", "gate", "rl", e["name"],
                              ev.GATE_SCENARIO, ev.GATE_SEED, algo=e["algo"], train_seed=e["train_seed"], round=e["round"],
                              gate_references=[_rl500_ref(eval_plan, eval_dir, ref_id)]))
    parts = (("selected", "sel", "selected-link", ev.SCENARIOS, LINK_SEEDS),
             ("selected", "sel", "selected-new", (MECH_SCENARIO,), NEW_SEEDS),
             ("last", "last", "last-new", (MECH_SCENARIO,), NEW_SEEDS))
    for role, prefix, group, scenarios, seeds in parts:
        for e in sorted(by_role.get(role, []), key=lambda e: (e["algo"], e["train_seed"])):
            for scenario in scenarios:
                for seed in seeds:
                    tasks.append(ev._task(sel_task_id(prefix, e["name"], scenario, seed), group, "rl", e["name"], scenario,
                                          seed, algo=e["algo"], train_seed=e["train_seed"], round=e["round"]))
    return tasks


def create_selected_plan(out, *, eval_dir, checkpoint_root=None, overwrite=False, dry_run=False, require_clean=True,
                         tick_accel=False) -> dict:
    """(나) 계획(CPython + numpy — DQN 체크포인트를 읽는다). 6-2·6-3 기록은 읽기만 한다."""
    eval_plan = load_eval_plan(eval_dir)
    dirs = run_dirs(eval_plan, checkpoint_root)
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    guard_out(out, [ev.resolve(eval_dir), ev.resolve(k15), ev.resolve(k14), *{d.parent for d in dirs.values()}])
    if require_clean and not dry_run:
        require_clean_sources()
    selection = selection_table(eval_plan, checkpoint_root)
    entries, snaps, weights = selected_policies(eval_plan, selection, checkpoint_root)
    tasks = enumerate_selected_tasks(entries, eval_plan, eval_dir)
    if tick_accel:
        tasks = with_tick_accel(tasks)
    groups = {g: [t["task_id"] for t in tasks if t["group"] == g] for g in SEL_SUBSETS}
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=PLAN_KIND_SEL, followup=FOLLOWUP,
                git_commit=cs.git_head_or_none(), source_sha=ev.source_hashes(), followup_source_sha=followup_source_sha(),
                design=dict(prereg=PREREG + " §2", decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
                            selection_rule=f"per policy: rounds {list(SEL_ROUNDS)} of validation.csv; mean of column "
                                           f"{REWARD_COLUMN!r} over validation seeds {list(VALIDATION_SEEDS)} x "
                                           f"{list(VALIDATION_SCENARIOS)} (10 rows, math.fsum / 10); max, ties -> later round",
                            parts=dict(a="selected x seeds 19-23 x S3a,S3b", b="selected x seeds 40-49 x S3a",
                                       c="last (final.*, same snapshot as 6-3) x seeds 40-49 x S3a"),
                            gate="round_080 of DQN s1 and TabQ s1 on S3a seed 19 equal the 6-3 records (500 ms record rule); "
                                 "round_080 file and snapshot SHA equal final.* for all 20 policies",
                            posthoc=POSTHOC_NOTE),
                **ev.menu_fields(ev.plan_menu_name(eval_plan)), baselines=dict(eval_plan["baselines"]),
                linked=dict(eval_dir=ev.rel(ev.resolve(eval_dir)), eval_plan_sha=ev.plan_sha(eval_plan)),
                tick_acceleration=tick_flags_check(tasks), selection=selection, weights_check=weights,
                policies=entries, tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         MAIN_SUBSET: [tid for g in SEL_SUBSETS for tid in groups[g]], **groups, "cpython-crosscheck": []})
    if not all(w["equal"] for w in weights):
        bad = [w["policy"] for w in weights if not w["equal"]]
        print(f"주의: round_{LAST_ROUND:03d} ≠ final — {bad} (compat이 FAIL로 둔다)", file=sys.stderr)
    if dry_run:
        return plan
    return write_plan(Path(out), plan, snaps=snaps, overwrite=overwrite)


# ======================================================================
# (마) 1단계 재학습 — 학습 폴더 확인과 계획
# ======================================================================
_MISSING = object()


def _flatten(d: dict, prefix: str = "") -> dict:
    """중첩 dict → {"a.b": 값}. 목록은 값 그대로(통째로 비교)."""
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v:
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _same_value(a, b) -> bool:
    """JSON 값 비교 — `True == 1`처럼 불리언과 수가 같게 보이는 것은 다르게 본다(정수 1과 실수 1.0은 같다)."""
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def config_diff(new: dict, ref: dict) -> list[dict]:
    """학습 config 두 개의 차이 — 키(중첩은 점 경로)마다 [{key, new, ref, new_present, ref_present}] (키 순)."""
    fn, fr = _flatten(new), _flatten(ref)
    rows = []
    for key in sorted(set(fn) | set(fr)):
        a, b = fn.get(key, _MISSING), fr.get(key, _MISSING)
        if a is _MISSING or b is _MISSING or not _same_value(a, b):
            rows.append(dict(key=key, new=None if a is _MISSING else a, ref=None if b is _MISSING else b,
                             new_present=a is not _MISSING, ref_present=b is not _MISSING))
    return rows


def check_retrain_config(new: dict, ref: dict) -> dict:
    """사전 등록 §3 1단계: 재학습 config가 6-2 config와 `RETRAIN_CHANGED`(값까지)와 `RETRAIN_RUNTIME_KEYS`(기록만)에서만 다른가.
    `RETRAIN_CHANGED`의 키는 반드시 달라야 한다(재학습 값 = 1e9·true, 6-2 = 없음 또는 기본). 아니면 ValueError(무엇이 다른지)."""
    diffs = config_diff(new, ref)
    by_key = {d["key"]: d for d in diffs}
    bad, changed, runtime = [], [], []
    for key, (want, ref_ok) in RETRAIN_CHANGED.items():
        d = by_key.get(key)
        if d is None or not d["new_present"]:
            bad.append(f"{key}: 재학습 config에 {want!r}가 없다")
            continue
        new_v, ref_v = d["new"], (d["ref"] if d["ref_present"] else None)
        if not _same_value(new_v, want):
            bad.append(f"{key}: 재학습 값 {new_v!r} ≠ {want!r}")
        if not any(_same_value(ref_v, ok) for ok in ref_ok):
            bad.append(f"{key}: 6-2 값 {ref_v!r}가 기본({ref_ok})이 아니다")
        changed.append(d)
    for d in diffs:
        if d["key"] in RETRAIN_CHANGED:
            continue
        if d["key"] in RETRAIN_RUNTIME_KEYS:
            runtime.append(d)
        else:
            bad.append(f"{d['key']}: 재학습 {d['new']!r} ≠ 6-2 {d['ref']!r}"
                       + ("" if d["new_present"] and d["ref_present"] else " (한쪽에만 있음)"))
    if bad:
        raise ValueError("재학습 config가 6-2 config와 사전 등록 밖에서 다르다(거부): " + "; ".join(bad))
    return dict(changed=changed, runtime=runtime, allowed_runtime_keys=list(RETRAIN_RUNTIME_KEYS))


def validation_series(rows: list[dict], *, rounds=SEL_ROUNDS, seeds=VALIDATION_SEEDS) -> dict:
    """`validation.csv` 행 → 라운드별 검증값(µs): S3a VO12 = 가운데 구간 p95의 검증 seed 평균, S3b 최악 = 세 구간 p95(seed 평균) 중
    최댓값(RESULTS-std16-rerun-2026-11-24 §5.1과 같은 정의). 라운드 `rounds`마다 시나리오별 검증 seed 행이 정확히 하나씩이어야 한다."""
    cells: dict = {}
    for r in rows:
        rnd = int(r["round"])
        if rnd not in rounds:
            continue
        key = (r["scenario"], int(r["seed"]))
        cell = cells.setdefault(rnd, {})
        if key in cell:
            raise ValueError(f"validation.csv 라운드 {rnd}: 행이 겹친다 {key}")
        cell[key] = r
    want = {(s, e) for s in VALIDATION_SCENARIOS for e in seeds}
    s3a, s3b = [], []
    for rnd in rounds:
        cell = cells.get(rnd, {})
        if set(cell) != want:
            raise ValueError(f"validation.csv 라운드 {rnd}: 검증 행이 시나리오 × seed {len(want)}개가 아니다")

        def seed_mean(scenario, k):
            return math.fsum(float(cell[(scenario, e)][f"phase{k}_worst_p95_us"]) for e in seeds) / len(seeds)

        s3a.append(seed_mean("S3a", 2))
        s3b.append(max(seed_mean("S3b", k) for k in (1, 2, 3)))
        if not all(math.isfinite(x) for x in (s3a[-1], s3b[-1])):
            raise ValueError(f"validation.csv 라운드 {rnd}: 값이 유한하지 않다")
    return dict(rounds=list(rounds), s3a_vo12_us=s3a, s3b_worst_us=s3b)


def fluctuation(values: list[float]) -> dict:
    """검증 곡선의 출렁임(RESULTS-std16 §5.1): 중앙값·최소·최대, 최대 |Δ|(이웃 점 사이), 마지막 점과 그 순위(1 = 가장 낮음)."""
    from statistics import median

    deltas = [abs(b - a) for a, b in zip(values, values[1:])]
    last = values[-1]
    return dict(median_us=median(values), min_us=min(values), max_us=max(values), range_us=max(values) - min(values),
                max_abs_delta_us=max(deltas) if deltas else None, last_us=last,
                last_rank=1 + sum(1 for v in values if v < last), points=len(values))


def check_retrain_run(run_dir: Path, ref_config: Path, seed: int) -> dict:
    """재학습 한 회가 끝났는가(80라운드)와 6-2와의 config 차이. 끝나지 않았거나 사전 등록 밖 차이가 있으면 ValueError.

    끝남 = config의 알고리즘·seed·`rounds_requested` 80, `curve.csv` 마지막 라운드 80, `final.npz`와 `checkpoints/round_080.npz`가 있고
    파일 SHA가 같음(마지막 정책 = 80라운드, 결정 80), `validation.csv`에 라운드 20–80 검증 행이 모두 있음."""
    run_dir = Path(run_dir)
    cfg_path = run_dir / "config.json"
    if not cfg_path.is_file():
        raise ValueError(f"{run_dir}: config.json이 없다(학습 폴더가 아니거나 시작 전)")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    if (cfg.get("algo"), cfg.get("seed")) != (RETRAIN_ALGO, seed):
        raise ValueError(f"{run_dir}: config의 알고리즘·seed {cfg.get('algo')}·{cfg.get('seed')} ≠ {RETRAIN_ALGO}·{seed}")
    if cfg.get("rounds_requested") != LAST_ROUND:
        raise ValueError(f"{run_dir}: rounds_requested {cfg.get('rounds_requested')} ≠ {LAST_ROUND}")
    last = ev._last_curve_round(run_dir / "curve.csv")
    if last != LAST_ROUND:
        raise ValueError(f"{run_dir}: 학습 곡선 마지막 라운드 {last} ≠ {LAST_ROUND} — 학습이 끝나지 않았다")
    final, r80 = run_dir / "final.npz", round_checkpoint(run_dir, RETRAIN_ALGO, LAST_ROUND)
    for p in (final, r80):
        if not p.is_file():
            raise ValueError(f"{p}가 없다 — 학습이 끝나지 않았다")
    f_sha, r_sha = cs.file_sha(final), cs.file_sha(r80)
    if f_sha != r_sha:
        raise ValueError(f"{run_dir}: final.npz ≠ round_{LAST_ROUND:03d}.npz (마지막 정책이 80라운드 체크포인트가 아니다)")
    val = run_dir / "validation.csv"
    if not val.is_file():
        raise ValueError(f"{val}가 없다")
    validation_series(read_validation(val))
    ref = json.loads(Path(ref_config).read_text(encoding="utf-8"))
    diff = check_retrain_config(cfg, ref)
    return dict(seed=seed, run_dir=ev.rel(run_dir), config=ev.rel(cfg_path), config_sha256=cs.file_sha(cfg_path),
                ref_config=ev.rel(ref_config), ref_config_sha256=cs.file_sha(ref_config), curve_last_round=last,
                final_sha256=f_sha, round_checkpoint_sha256=r_sha, validation_csv=ev.rel(val),
                validation_sha256=cs.file_sha(val), config_diff=diff)


def retrain_policies(eval_plan: dict, train_root, checkpoint_root=None) -> tuple[list[dict], dict, list[dict]]:
    """재학습 정책 10개(`final.npz`, 결정 80) + 관문용 6-2 DQN s1 마지막 정책(6-3과 같은 스냅샷인지 확인)과 스냅샷, 학습 폴더 확인 행."""
    menu_name = ev.plan_menu_name(eval_plan)
    dqn = {p["train_seed"]: p for p in eval_plan["policies"] if p["algo"] == RETRAIN_ALGO}
    if sorted(dqn) != list(RETRAIN_SEEDS):
        raise ValueError(f"6-3 계획의 DQN 학습 seed {sorted(dqn)} ≠ 사전 등록 {list(RETRAIN_SEEDS)}")
    dirs62 = run_dirs(eval_plan, checkpoint_root)
    root = ev.resolve(train_root)
    entries, snaps, runs = [], {}, []
    for seed in RETRAIN_SEEDS:
        p = dqn[seed]
        d62 = dirs62[p["name"]]
        cfg62 = d62 / "config.json"
        if cs.file_sha(cfg62) != p["config_sha256"]:
            raise ValueError(f"{cfg62}: config SHA가 6-3 계획과 다르다")
        run = root / RETRAIN_RUN_DIR.format(seed=seed)
        info = check_retrain_run(run, cfg62, seed)
        name = RETRAIN_NAME.format(seed=seed)
        entry, snap = ev.policy_entry(run / "final.npz", name=name, config_path=run / "config.json", menu_name=menu_name)
        if entry["snapshot_sha256"] == p["snapshot_sha256"]:
            raise ValueError(f"{run}: 재학습 정책의 스냅샷이 6-2 {p['name']}와 같다 — 6-2 폴더를 준 것이 아닌가")
        entry.update(round=LAST_ROUND, role="retrained", pair=p["name"], pair_snapshot_sha256=p["snapshot_sha256"])
        entries.append(entry)
        snaps[name] = snap
        runs.append(dict(info, policy=name, pair=p["name"]))
        if (RETRAIN_ALGO, seed) == RETRAIN_GATE_POLICY:
            g, gsnap = ev.policy_entry(d62 / Path(p["checkpoint"]).name, name=p["name"], config_path=cfg62,
                                       menu_name=menu_name)
            if (g["checkpoint_sha256"], g["snapshot_sha256"]) != (p["checkpoint_sha256"], p["snapshot_sha256"]):
                raise ValueError(f"{p['name']}: 6-2 마지막 정책의 체크포인트·스냅샷 SHA가 6-3 계획과 다르다")
            g.update(round=LAST_ROUND, role="gate-6-2")
            entries.append(g)
            snaps[g["name"]] = gsnap
    if len(snaps) != len(entries):
        raise ValueError("정책 이름이 겹친다")
    return entries, snaps, runs


def enumerate_retrain_tasks(entries: list[dict], eval_plan: dict, eval_dir) -> list[dict]:
    """관문 2(6-2 DQN s1 × S3a·S3b × seed 19 ↔ 6-3 기록) + (ⅰ) 재학습 × 19–23 × S3a·S3b(100) + (ⅱ) 재학습 × 40–49 × S3a(100)."""
    eval_ids = {t["task_id"] for t in eval_plan["tasks"]}
    tasks = []
    for e in [e for e in entries if e["role"] == "gate-6-2"]:
        for scenario in RETRAIN_GATE_SCENARIOS:
            ref_id = f"eval-{e['name']}-{scenario}-s{ev.GATE_SEED}"
            if ref_id not in eval_ids:
                raise ValueError(f"6-3 계획에 {ref_id}가 없다")
            tasks.append(ev._task(f"gate-{e['name']}-{scenario}-s{ev.GATE_SEED}", "gate", "rl", e["name"], scenario,
                                  ev.GATE_SEED, algo=e["algo"], train_seed=e["train_seed"], round=e["round"],
                                  gate_references=[_rl500_ref(eval_plan, eval_dir, ref_id)]))
    retrained = sorted((e for e in entries if e["role"] == "retrained"), key=lambda e: e["train_seed"])
    parts = (("link", "retrain-link", ev.SCENARIOS, LINK_SEEDS), ("new", "retrain-new", (MECH_SCENARIO,), NEW_SEEDS))
    for prefix, group, scenarios, seeds in parts:
        for e in retrained:
            for scenario in scenarios:
                for seed in seeds:
                    tasks.append(ev._task(sel_task_id(prefix, e["name"], scenario, seed), group, "rl", e["name"], scenario,
                                          seed, algo=e["algo"], train_seed=e["train_seed"], round=e["round"]))
    return tasks


def retrain_design() -> dict:
    return dict(
        prereg=PREREG + " §3 stage 1", decisions=RETRAIN_DECISIONS, context_decisions=RETRAIN_CONTEXT_DECISIONS,
        change="DQN huber_delta 1.0 -> 1e9 (squared loss; no TD-error clipping); everything else as the 6-2 main training "
               "(menu v3-be-off K13, s3train, reward v3, q_init -24, 80 rounds x 10 episodes, 500 ms decisions, obs v3, "
               "same network and learning rate, training seeds 1-10)",
        policy="final policy of each run (decision 80: last policy, no selection)",
        config_rule="retrained config.json differs from the 6-2 main_dqn_s*/config.json only in huber_delta (=1e9), tick_accel "
                    "(=true) and the runtime keys " + ", ".join(RETRAIN_RUNTIME_KEYS) + " (recorded)",
        parts=dict(i="final x seeds 19-23 x S3a,S3b (6-3 frame)", ii="final x seeds 40-49 x S3a (P1*, P2, P0 = (라) P1star, M6-d0, P0)"),
        gate="6-2 DQN s1 final (same snapshot as 6-3) x S3a,S3b x seed 19 via this plan's path equals the 6-3 records "
             "(500 ms record rule)",
        primary="seeds 40-49, S3a VO12 capture (decision 97, ratio of means), algorithm t over 10 policies (df 9): "
                "95 % CI lower bound > 0",
        report_only="(i) table next to 6-3; paired retrained - 6-2 last by training seed ((ii): (나) (c) records); low-density "
                    "L and capture; BE vs P0; S3b RL - P2; low-density OFF share and 6.0 s item; validation-curve fluctuation")


def create_retrain_plan(out, *, eval_dir, train_root, checkpoint_root=None, overwrite=False, dry_run=False,
                        require_clean=True, tick_accel=False) -> dict:
    """(마) 1단계 재학습 평가 계획(CPython + numpy — DQN 체크포인트를 읽는다). 6-2·6-3·재학습 폴더는 읽기만 한다."""
    eval_plan = load_eval_plan(eval_dir)
    dirs = run_dirs(eval_plan, checkpoint_root)
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    guard_out(out, [ev.resolve(eval_dir), ev.resolve(k15), ev.resolve(k14), ev.resolve(train_root),
                    *{d.parent for d in dirs.values()}])
    if require_clean and not dry_run:
        require_clean_sources()
    entries, snaps, runs = retrain_policies(eval_plan, train_root, checkpoint_root)
    tasks = enumerate_retrain_tasks(entries, eval_plan, eval_dir)
    if tick_accel:
        tasks = with_tick_accel(tasks)
    groups = {g: [t["task_id"] for t in tasks if t["group"] == g] for g in RETRAIN_SUBSETS}
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=PLAN_KIND_RETRAIN, followup=FOLLOWUP,
                git_commit=cs.git_head_or_none(), source_sha=ev.source_hashes(), followup_source_sha=followup_source_sha(),
                design=retrain_design(), **ev.menu_fields(ev.plan_menu_name(eval_plan)), baselines=dict(eval_plan["baselines"]),
                linked=dict(eval_dir=ev.rel(ev.resolve(eval_dir)), eval_plan_sha=ev.plan_sha(eval_plan),
                            train_root=ev.rel(ev.resolve(train_root))),
                tick_acceleration=tick_flags_check(tasks), runs=runs, policies=entries, tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         MAIN_SUBSET: [tid for g in RETRAIN_SUBSETS for tid in groups[g]], **groups, "cpython-crosscheck": []})
    if dry_run:
        return plan
    return write_plan(Path(out), plan, snaps=snaps, overwrite=overwrite)


# ======================================================================
# 관문 대조
# ======================================================================
def compare_same_window(new: dict, ref: dict) -> list[dict]:
    """500 ms 기록끼리 — 본 평가 관문 규칙(`gate_compare`, 기준의 1 s 이어 붙인 SHA를 기준 SHA 자리에)에 더해 500 ms 원표본 SHA·창 경계·
    창 길이·결정 행·결정 요약·KPI 전부가 같아야 한다."""
    view = dict(ref, window_us=ev.REFERENCE_WINDOW_US, window_vo_samples_sha256=ref.get("window_vo_samples_1s_sha256"))
    diffs = ev.gate_compare(new, view)
    for key in ("window_us", "window_vo_samples_sha256", "window_bounds", "num_windows", "decisions", "decision_summary",
                "kpi", "phase_kpi", "env_options"):
        if new.get(key) != ref.get(key):
            diffs.append(dict(field=f"{key} (500 ms record)", new="…", reference="…"))
    return diffs


def identical_except(new: dict, ref: dict, keys=("task", "policy")) -> bool:
    strip = lambda r: {k: v for k, v in r.items() if k not in keys}  # noqa: E731
    return cs.canonical(strip(new)) == cs.canonical(strip(ref))


def weights_recheck(plan: dict) -> dict:
    """(나): round_080 ↔ final 파일 SHA를 지금 다시 해시해 계획 값과 맞댄다."""
    rows = []
    for w in plan.get("weights_check") or []:
        r_sha = cs.file_sha(ev.resolve(w["round_checkpoint"]))
        f_sha = cs.file_sha(ev.resolve(w["final_checkpoint"]))
        ok = w["equal"] and r_sha == w["round_sha256"] and f_sha == w["final_sha256"] and r_sha == f_sha
        rows.append(dict(policy=w["policy"], equal=ok))
    return dict(status="PASS" if all(r["equal"] for r in rows) else "FAIL", rows=rows)


def compat(plan_path, out, *, task_ids=None, report_path=None) -> tuple[int, dict]:
    """관문 대조. 전체 관문이면 `<out>/compat.json`(`eval_menu_rl_s3.gate_passed` 형식), 일부(`task_ids`)면 `compat_partial.json`
    (status PARTIAL-… — 관문 밖 작업 배정을 열지 않는다). 0 = PASS."""
    plan_path, out = Path(plan_path), Path(out)
    plan = load_followup_plan(plan_path)
    gate = list(plan["subsets"]["gate"])
    ids = gate if task_ids is None else list(task_ids)
    if not set(ids) <= set(gate) or not ids:
        raise ValueError("관문 대조는 관문 작업만 받는다")
    partial = sorted(ids) != sorted(gate)
    records = ev.load_records(plan, out, ids)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    comps = []
    for tid in ids:
        new = records[tid]["result"]
        rows = []
        for ref_info in tasks[tid]["gate_references"]:
            ref = cs.read_json(ev.resolve(ref_info["path"]))
            if ref.get("result_sha") != ref_info["result_sha"] or cs.sha(cs.canonical(ref["result"])) != ref_info["result_sha"]:
                diffs = [dict(field="reference result_sha", new=None, reference=ref_info["result_sha"])]
                same = None
            elif ref_info["mode"] == "s3":
                diffs = ev.gate_compare(new, ref["result"])
                same = None
            else:
                diffs = compare_same_window(new, ref["result"])
                same = identical_except(new, ref["result"])
            rows.append(dict(reference=ref_info["path"], reference_task_id=ref_info["task_id"], mode=ref_info["mode"],
                             reference_result_sha=ref_info["result_sha"], equal=not diffs, differences=diffs,
                             identical_except_task_policy=same))
        comps.append(dict(task_id=tid, equal=bool(rows) and all(r["equal"] for r in rows), references=rows,
                          new_result_sha=records[tid]["result_sha"],
                          new_interpreter=records[tid]["runtime"]["python_implementation"]))
    weights = weights_recheck(plan) if plan["plan_kind"] == PLAN_KIND_SEL else None
    ok = all(c["equal"] for c in comps) and (weights is None or weights["status"] == "PASS")
    status = ("PARTIAL-" if partial else "") + ("PASS" if ok else "FAIL")
    report = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, followup=FOLLOWUP, plan_kind=plan["plan_kind"], status=status,
                  plan_sha=ev.plan_sha(plan),
                  rule="S3 upper-bound 1 s records: eval_menu_rl_s3.gate_compare (GATE_EXACT_KEYS, GATE_PHASE_KEYS, 1 s-merged "
                       "samples SHA, KPI without decision-count keys, trace); 500 ms records (6-3/6-4): the same plus 500 ms "
                       "samples SHA, window bounds, decision rows, decision summary, full KPI",
                  comparisons=comps, weights_check=weights, checked_utc=cs.utc_now())
    default = out / (COMPAT_PARTIAL_JSON if partial else ev.COMPAT_JSON)
    cs.atomic_json(Path(report_path) if report_path else default, report)
    return (0 if ok else 1), report


def run(plan_path, out, **kw) -> dict:
    """`eval_menu_rl_s3.run` 그대로(이 파일의 계획인지만 먼저 확인). 틱 가속 켬 계획이면 워커 명령만 이 파일의 `_task`로 바꾼다
    (`run`의 `runner` 자리 — 배정·재시작·잠금·관문 전 배정 금지·실패 기록은 그 러너 그대로)."""
    plan = load_followup_plan(plan_path)
    if plan_tick_on(plan) and kw.get("runner") is None:
        interp = kw.get("python") or sys.executable
        plan_abs, out_abs = str(Path(plan_path).resolve()), str(Path(out).resolve())

        def runner(tid):
            cmd = [interp, str(Path(__file__).resolve()), "_task", "--plan", plan_abs, "--out", out_abs, "--task-id", tid]
            env = dict(os.environ, PYTHONHASHSEED="0", PYTHONUNBUFFERED="1")
            proc = subprocess.run(cmd, cwd=str(REPO), env=env, capture_output=True, text=True)
            return proc.returncode == 0

        kw["runner"] = runner
    return ev.run(plan_path, out, **kw)


# ======================================================================
# 통계 — 순수 함수
# ======================================================================
def paired(a, b) -> dict:
    """같은 seed끼리 짝지은 차이 a − b의 평균과 t 구간(자유도 n − 1, `rl_capture.t_interval`)."""
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("짝 차이에는 길이가 같은 표본 2개 이상이 필요하다")
    return rc.t_interval([x - y for x, y in zip(a, b)], len(a) - 1)


def h1_verdict(d: dict) -> dict:
    """사전 등록 §1 H1: 평균(L_M1-d500 − L_M6-d500)(VO12) < 0이고 95 % 구간 상한 < 0."""
    holds = d["mean"] < 0 and d["high"] < 0
    return dict(holds=holds, rule="mean < 0 and upper < 0",
                text="성립 — 늦는 동안 쥔 항목이 비용을 좌우한다" if holds
                else "불성립 — 원고의 기전 문장은 '전환 시각'으로 두고 M6 노출은 단서로만(사전 등록 §1)")


def h2_verdict(d: dict, h: float) -> dict:
    """사전 등록 §1 H2: 평균(L_M1-d500 − L_M6-d0)(VO12) ≤ 0.25 h이고 상한 ≤ 0.5 h. h ≤ 0이면 규칙이 다루지 않는다(판정 불가)."""
    if not h > 0:
        return dict(holds=None, rule="h <= 0: outside the rule", point_limit=None, upper_limit=None,
                    text="판정 불가 — 여지 h ≤ 0(사전 등록 규칙 밖, 저자 결정 대기)")
    point, upper = H2_POINT_FRAC * h, H2_UPPER_FRAC * h
    holds = d["mean"] <= point and d["high"] <= upper
    return dict(holds=holds, rule="mean <= 0.25 h and upper <= 0.5 h", point_limit=point, upper_limit=upper,
                text="성립 — 500 ms 반응 일정도 M1을 쥐면 여지 대부분을 잡는다((다) 보류 유지)" if holds
                else "불성립 — 속도도 지렛대((다)를 다시 열지 저자에게 묻는다)")


def gate_met_n(p1, p2) -> dict:
    """결정 28 관문 수치 조건(`rl_capture.gate_met`과 같은 규칙, 자유도만 n − 1): 상대 +10 % 이상이고 짝 차이 하한 > 0."""
    delta = paired(p1, p2)
    base = mean(p2)
    rel = None if base == 0 else 100 * (mean(p1) - base) / base
    return dict(met=rel is not None and rel >= rc.GATE_THRESHOLD_PCT and delta["low"] > 0, relative_pct=rel, paired=delta)


def capture_block_n(rl_by_policy: dict, refs: dict, *, key: str, reps: int, ratio: bool) -> dict:
    """`rl_capture.comparison_block`과 같은 양 — 정책별 구간의 자유도만 평가 seed 수 − 1(seed 40–49 → 9). `refs` = {이름: seed 열}."""
    names = list(rl_by_policy)
    per = {}
    for name in names:
        rl = rl_by_policy[name]
        row = dict(rl_mean_us=mean(rl), rl_us=rl, diffs={r: paired(rl, v) for r, v in refs.items()})
        if ratio:
            row["capture_pct"] = rc.capture_pct(refs["P1star"], refs["P2"], rl)
            row["capture_eval_interval"] = rc.capture_eval_interval(refs["P1star"], refs["P2"], rl)
            row["numerator_us"] = paired(refs["P1star"], rl)
        per[name] = row
    block = dict(policies=per, diffs={r: rc.t_interval([per[n]["diffs"][r]["mean"] for n in names], len(names) - 1)
                                      for r in refs} if len(names) >= 2 else None)
    if ratio:
        caps = [per[n]["capture_pct"] for n in names]
        block["capture"] = rc.t_interval(caps, len(names) - 1) if len(names) >= 2 and None not in caps else None
    block["bootstrap"] = rc.bootstrap_two_way([rl_by_policy[n] for n in names], refs, reps=reps, seed=rc.boot_seed(key),
                                              ratio=("P1star", "P2") if ratio else None) if names and reps > 0 else None
    block["bootstrap_key"] = key
    return block


# ======================================================================
# (라) 요약
# ======================================================================
def _gate_ok(plan, out) -> dict:
    path = Path(out) / ev.COMPAT_JSON
    if not ev.gate_passed(path, plan, out):
        raise ValueError(f"관문 compat PASS가 없다({path}) — 분석하지 않는다(사전 등록: 관문이 다르면 원인을 먼저 찾는다)")
    return dict(status="PASS", report=ev.rel(path), plan_sha=ev.plan_sha(plan))


def load_mechanism(out) -> tuple[dict, dict]:
    """(라) 기록 → (계획, {(일정, seed): 결과}). 관문 PASS·120 기록 검증."""
    plan = load_followup_plan(Path(out) / ev.PLAN_JSON, PLAN_KIND_MECH)
    gate = _gate_ok(plan, out)
    records = ev.load_records(plan, out, [t["task_id"] for t in plan["tasks"]])
    values = {}
    for rec in records.values():
        t = rec["task"]
        values[(t["schedule_name"], t["seed"])] = rec["result"]
    return dict(plan=plan, gate=gate, shas={k: r["result_sha"] for k, r in records.items()}), values


def _col(values, name, seeds, fn, label=None):
    return [fn(values[(name, s)]) if label is None else fn(values[(name, s)])[label] for s in seeds]


def mechanism_stats(values: dict, seeds) -> dict:
    """한 seed 집합의 (라) 양 — 구간별 평균, 짝 차이(대 M6-d0·대 P1star), h, H1·H2·H3 양, BE % (P0 대비)."""
    labels = rc.phase_labels(MECH_SCENARIO)
    L = {n: {lab: _col(values, n, seeds, rc._p95, lab) for lab in labels} for n in MECH_NAMES}
    be = {n: {lab: _col(values, n, seeds, rc._be, lab) for lab in labels + ["whole"]} for n in MECH_NAMES}
    phases = {}
    for lab in labels:
        phases[lab] = dict(
            mean_us={n: mean(L[n][lab]) for n in MECH_NAMES},
            sd_us={n: stdev(L[n][lab]) for n in MECH_NAMES},
            vs_M6_d0={n: paired(L[n][lab], L["M6-d0"][lab]) for n in MECH_NAMES if n != "M6-d0"},
            vs_P1star={n: paired(L[n][lab], L["P1star"][lab]) for n in MECH_NAMES if n != "P1star"})
    be_pct = {lab: {n: rc._pct_vs(be[n][lab], be["P0"][lab]) for n in MECH_NAMES} for lab in labels + ["whole"]}
    be_mean = {lab: {n: mean(be[n][lab]) for n in MECH_NAMES} for lab in labels + ["whole"]}
    h = paired(L["P1star"][VO12_PHASE], L["M6-d0"][VO12_PHASE])
    h1 = paired(L["M1-d500"][VO12_PHASE], L["M6-d500"][VO12_PHASE])
    h2 = paired(L["M1-d500"][VO12_PHASE], L["M6-d0"][VO12_PHASE])
    h3 = {lab: paired(L["M1-d0"][lab], L["M6-d0"][lab]) for lab in (FIRST_VO4, LAST_VO4)}
    item_at_d = {f"d{d // 1000}": paired(L[f"M1-d{d // 1000}"][VO12_PHASE], L[f"M6-d{d // 1000}"][VO12_PHASE])
                 for d in (0, 500_000, 1_000_000)}
    return dict(seeds=list(seeds), df=len(seeds) - 1, t=rc.t975(len(seeds) - 1), L_us=L, phases=phases,
                be_success_bytes_mean=be_mean, be_pct_vs_p0=be_pct,
                h=h, H1=h1, H2=h2, H2_share_of_h=(h2["mean"] / h["mean"] if h["mean"] else None), H3=h3,
                item_effect_vo12=item_at_d)


def build_mechanism_summary(meta: dict, values: dict) -> dict:
    plan = meta["plan"]
    confirm = mechanism_stats(values, NEW_SEEDS)
    link = mechanism_stats(values, LINK_SEEDS)
    return dict(format=FORMAT, followup=FOLLOWUP, plan_kind=PLAN_KIND_MECH, prereg=PREREG + " §1",
                plan_sha=ev.plan_sha(plan), items=plan["items"], gate=meta["gate"], records=meta["shas"],
                tick_acceleration=plan["tick_acceleration"],
                verdicts=dict(H1=h1_verdict(confirm["H1"]), H2=h2_verdict(confirm["H2"], confirm["h"]["mean"]),
                              H3="report only"),
                confirm=confirm, link=dict(link, note="seeds 19-23: linkage only (gate-identical to 6-3/6-4), no verdict"))


def _ms(us, d=2) -> str:
    return "—" if us is None else f"{us / 1e3:.{d}f}"


def _iv(iv, d=2) -> str:
    return "—" if iv is None else f"{iv['mean'] / 1e3:+.{d}f} [{iv['low'] / 1e3:+.{d}f}, {iv['high'] / 1e3:+.{d}f}]"


def _pct(x, d=1) -> str:
    return "—" if x is None else f"{x:+.{d}f} %"


def mechanism_markdown(s: dict) -> str:
    c, ln = s["confirm"], s["link"]
    it = s["items"]
    labels = rc.phase_labels(MECH_SCENARIO)
    out = [f"# (라) 진입 항목 기전 실험 — 요약 ({s['prereg']})", "",
           f"- 계획 SHA `{s['plan_sha'][:12]}…`, 관문 {s['gate']['status']}, 틱 가속 플래그 "
           f"{'모두 끔' if s['tick_acceleration']['all_off'] else '**모두 켬**(관문 일치가 허용 조건)'}.",
           f"- 항목(6-3 계획에서 읽음): M6 = {it['names']['p2_on']} (`{it['labels']['p2_on']}`), OFF = {it['names']['p2_off']} "
           f"(`{it['labels']['p2_off']}`), M1 = {it['names']['p1star']} (`{it['labels']['p1star']}`)"
           + ("" if it["names_match_prereg"] else " — **사전 등록 표의 이름과 다르다(변경 기록 필요)**"),
           f"- L = 구간 최악 VO STA p95(ms). 확인 = seed 40–49 짝 차이 평균 [95 % t 구간, 자유도 {c['df']}, t = {c['t']}].", "",
           "## 판정(사전 등록 규칙)", "",
           f"- 여지 h = 평균(L_P1star − L_M6-d0)(VO12) = {_iv(c['h'])} ms",
           f"- **H1** 평균(L_M1-d500 − L_M6-d500)(VO12) = {_iv(c['H1'])} ms → {s['verdicts']['H1']['text']}",
           f"- **H2** 평균(L_M1-d500 − L_M6-d0)(VO12) = {_iv(c['H2'])} ms (기준: 점추정 ≤ {_ms(s['verdicts']['H2']['point_limit'])}, "
           f"상한 ≤ {_ms(s['verdicts']['H2']['upper_limit'])} ms) → {s['verdicts']['H2']['text']}",
           f"- **H3**(보고만) 평균(L_M1-d0 − L_M6-d0): 첫 VO4 {_iv(c['H3'][FIRST_VO4])} ms, 마지막 VO4 {_iv(c['H3'][LAST_VO4])} ms", "",
           "## 구간별 L 평균(ms) — seed 40–49 (괄호: seed 19–23 연결)", "",
           "| 일정 | " + " | ".join(labels) + " | BE 전체 P0 대비 |", "|---|" + "---:|" * (len(labels) + 1)]
    for n in MECH_NAMES:
        cells = [f"{_ms(c['phases'][lab]['mean_us'][n])} ({_ms(ln['phases'][lab]['mean_us'][n])})" for lab in labels]
        out.append(f"| {n} | " + " | ".join(cells) + f" | {_pct(c['be_pct_vs_p0']['whole'][n])} |")
    out += ["", "## 짝 차이 대 M6-d0 (ms, seed 40–49)", "", "| 일정 | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(labels)]
    for n in MECH_NAMES:
        if n != "M6-d0":
            out.append(f"| {n} − M6-d0 | " + " | ".join(_iv(c["phases"][lab]["vs_M6_d0"][n]) for lab in labels) + " |")
    out += ["", "## 짝 차이 대 P1star (ms, seed 40–49)", "", "| 일정 | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(labels)]
    for n in MECH_NAMES:
        if n != "P1star":
            out.append(f"| {n} − P1star | " + " | ".join(_iv(c["phases"][lab]["vs_P1star"][n]) for lab in labels) + " |")
    out += ["", "## 항목 효과(VO12, M1 − M6, 같은 d)", "",
            "| d | seed 40–49 | seed 19–23 (연결) |", "|---|---:|---:|"]
    for k in c["item_effect_vo12"]:
        out.append(f"| {k} | {_iv(c['item_effect_vo12'][k])} | {_iv(ln['item_effect_vo12'][k])} |")
    out += ["", "## BE 성공 바이트 P0 대비 (%, 평균끼리의 비, seed 40–49)", "", "| 일정 | " + " | ".join(labels + ["whole"]) + " |",
            "|---|" + "---:|" * (len(labels) + 1)]
    for n in MECH_NAMES:
        out.append(f"| {n} | " + " | ".join(_pct(c["be_pct_vs_p0"][lab][n]) for lab in labels + ["whole"]) + " |")
    out += ["", f"## 연결(seed 19–23, 자유도 {ln['df']} — 판정에 쓰지 않음)", "",
            f"- h = {_iv(ln['h'])}, H1 양 = {_iv(ln['H1'])}, H2 양 = {_iv(ln['H2'])}, H3 첫 VO4 = {_iv(ln['H3'][FIRST_VO4])}, "
            f"마지막 VO4 = {_iv(ln['H3'][LAST_VO4])} (ms)", ""]
    return "\n".join(out)


def write_summary(out: Path, summary: dict, md: str, *, overwrite: bool) -> Path:
    d = Path(out) / SUMMARY_DIR
    path = d / "summary.json"
    if path.exists() and not overwrite and cs.read_json(path) != json.loads(cs.canonical(summary)):
        raise ValueError(f"{path}가 이미 있고 내용이 다르다 — 다시 쓰려면 --overwrite")
    cs.atomic_json(path, summary)
    (d / "summary.md").write_text(md, encoding="utf-8")
    return d


def summarize_mechanism(out, *, overwrite=False) -> dict:
    meta, values = load_mechanism(out)
    s = json.loads(cs.canonical(build_mechanism_summary(meta, values)))
    write_summary(Path(out), s, mechanism_markdown(s), overwrite=overwrite)
    return s


# ======================================================================
# (나) 요약
# ======================================================================
def load_selected(out) -> tuple[dict, dict]:
    plan = load_followup_plan(Path(out) / ev.PLAN_JSON, PLAN_KIND_SEL)
    gate = _gate_ok(plan, out)
    records = ev.load_records(plan, out, plan["subsets"][MAIN_SUBSET])
    values = {}
    for rec in records.values():
        t = rec["task"]
        values.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = rec["result"]
    return dict(plan=plan, gate=gate, shas={k: r["result_sha"] for k, r in records.items()}), values


def _role_entries(plan, role) -> list[dict]:
    return sorted((p for p in plan["policies"] if p["role"] == role), key=lambda p: (p["algo"], p["train_seed"]))


def link_tables(plan: dict, values: dict, *, reps: int) -> dict:
    """(a) seed 19–23: 6-3 요약 함수 그대로(선택 정책 20개를 정책 목록으로, 같은 S3 상한 기준선)."""
    sel = _role_entries(plan, "selected")
    pseudo = dict(policies=sel)
    rc.train_seed_count(pseudo)
    rl = dict(values={})
    for p in sel:
        for sc in ev.SCENARIOS:
            v = values.get((p["name"], sc), {})
            if not set(LINK_SEEDS) <= set(v):
                raise ValueError(f"{p['name']} {sc}: seed 19–23 기록이 다 있지 않다")
            rl["values"][(p["name"], sc)] = {s: v[s] for s in LINK_SEEDS}
    base = rc.load_baselines(plan["baselines"]["k15"], plan["baselines"]["k14"])
    items = rc.check_items(base)
    return dict(seeds=list(LINK_SEEDS), items_consistency=items,
                capture=rc.capture_tables(pseudo, rl, base, reps=reps),
                references=rc.reference_tables(pseudo, rl, base, reps=reps),
                be_cost=rc.be_tables(pseudo, rl, base), group_completion=rc.group_tables(pseudo, rl, base),
                actions=rc.action_tables(pseudo, rl))


def new_seed_tables(plan: dict, values: dict, mech_values: dict, *, reps: int) -> dict:
    """(b)·(c) seed 40–49, S3a: 기준선 = (라)의 P1star·M6-d0(P2)·P0. 선택·마지막 각각의 블록과 짝 차이 선택 − 마지막."""
    labels = rc.phase_labels(MECH_SCENARIO)
    sel, last = _role_entries(plan, "selected"), _role_entries(plan, "last")
    base = {"P1star": "P1star", "P2": "M6-d0", "P0": "P0"}
    cells = []
    for lab in labels:
        refs = {k: _col(mech_values, n, NEW_SEEDS, rc._p95, lab) for k, n in base.items()}
        g = gate_met_n(refs["P1star"], refs["P2"])
        den = mean(a - b for a, b in zip(refs["P1star"], refs["P2"]))
        ratio = g["met"] and den > 0
        algos = {}
        for algo in sorted({p["algo"] for p in sel}):
            blocks = {}
            for role, ents in (("selected", sel), ("last", last)):
                rl_by = {p["name"]: [values[(p["name"], MECH_SCENARIO)][s] for s in NEW_SEEDS] for p in ents if p["algo"] == algo}
                rl_by = {n: [rc._p95(r)[lab] for r in rs] for n, rs in rl_by.items()}
                blocks[role] = capture_block_n(rl_by, refs, key=f"166|{role}|{MECH_SCENARIO}|{lab}|{algo}", reps=reps,
                                               ratio=ratio)
            pairs = {}
            for ps in [p for p in sel if p["algo"] == algo]:
                pl = next(p for p in last if p["algo"] == algo and p["train_seed"] == ps["train_seed"])
                a = blocks["selected"]["policies"][ps["name"]]["rl_us"]
                b = blocks["last"]["policies"][pl["name"]]["rl_us"]
                pairs[ps["name"]] = dict(last=pl["name"], round=ps["round"], diff=paired(a, b))
            ms = [v["diff"]["mean"] for v in pairs.values()]
            sel_minus_last = dict(policies=pairs, mean=rc.t_interval(ms, len(ms) - 1) if len(ms) >= 2 else None)
            if ratio:
                cs_ = [blocks["selected"]["policies"][n]["capture_pct"] for n in pairs]
                cl_ = [blocks["last"]["policies"][pairs[n]["last"]]["capture_pct"] for n in pairs]
                sel_minus_last["capture_pct"] = (rc.t_interval([a - b for a, b in zip(cs_, cl_)], len(cs_) - 1)
                                                 if len(cs_) >= 2 and None not in cs_ + cl_ else None)
            algos[algo] = dict(blocks, selected_minus_last=sel_minus_last)
        cells.append(dict(scenario=MECH_SCENARIO, phase=lab, reference_us=refs,
                          reference_mean_us={k: mean(v) for k, v in refs.items()},
                          denominator=dict(mean_us=den, **g), kind="ratio" if ratio else "ms",
                          ms_reason=None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met"),
                          algos=algos))
    be = []
    for lab in labels + ["whole"]:
        p0 = _col(mech_values, "P0", NEW_SEEDS, rc._be, lab)
        refs = {k: rc._pct_vs(_col(mech_values, n, NEW_SEEDS, rc._be, lab), p0) for k, n in base.items() if k != "P0"}
        algos = {}
        for algo in sorted({p["algo"] for p in sel}):
            algos[algo] = {}
            for role, ents in (("selected", sel), ("last", last)):
                per = {}
                for p in ents:
                    if p["algo"] != algo:
                        continue
                    v = [rc._be(values[(p["name"], MECH_SCENARIO)][s])[lab] for s in NEW_SEEDS]
                    pct = rc._pct_vs(v, p0)
                    per[p["name"]] = dict(mean_bytes=mean(v), pct_vs_p0=pct, paired_bytes=paired(v, p0),
                                          flag=pct is not None and pct <= rc.BE_FLAG_PCT)
                pcts = [x["pct_vs_p0"] for x in per.values()]
                agg = rc.t_interval(pcts, len(pcts) - 1) if len(pcts) >= 2 and None not in pcts else None
                algos[algo][role] = dict(policies=per, pct_vs_p0=agg, flag=agg is not None and agg["mean"] <= rc.BE_FLAG_PCT)
        be.append(dict(scenario=MECH_SCENARIO, phase=lab, p0_mean_bytes=mean(p0), reference_pct_vs_p0=refs, algos=algos))
    return dict(seeds=list(NEW_SEEDS), df_policy=len(NEW_SEEDS) - 1, capture=cells, be_cost=be,
                baselines={k: f"(라) {n}" for k, n in base.items()})


def build_selected_summary(meta: dict, values: dict, mech_meta: dict, mech_values: dict, *, reps: int) -> dict:
    plan, mplan = meta["plan"], mech_meta["plan"]
    if plan["linked"]["eval_plan_sha"] != mplan["linked"]["eval_plan_sha"] or plan["baselines"] != mplan["baselines"]:
        raise ValueError("(나)와 (라) 계획이 다른 6-3 계획·S3 상한을 가리킨다")
    n = rc.train_seed_count(dict(policies=_role_entries(plan, "selected")))
    return dict(format=FORMAT, followup=FOLLOWUP, plan_kind=PLAN_KIND_SEL, prereg=PREREG + " §2", posthoc=POSTHOC_NOTE,
                judgement="none — auxiliary tables only; main result sentence unchanged (prereg §2)",
                plan_sha=ev.plan_sha(plan), mechanism_plan_sha=ev.plan_sha(mplan), gate=meta["gate"],
                mechanism_gate=mech_meta["gate"], records=meta["shas"], selection=plan["selection"],
                weights_check=plan["weights_check"], tick_acceleration=plan["tick_acceleration"],
                mechanism_tick_acceleration=mplan["tick_acceleration"],
                statistics=dict(capture="decision 97: 100 * mean(L_P1* - L_RL) / mean(L_P1* - L_P2), ratio of means",
                                algo=f"per algorithm: {n} policies, t df {n - 1}", t=rc.t975(n - 1),
                                bootstrap_reps=reps),
                link=link_tables(plan, values, reps=reps), new=new_seed_tables(plan, values, mech_values, reps=reps))


def selected_markdown(s: dict) -> str:
    out = [f"# (나) 검증 선택 체크포인트 보조 평가 ({s['prereg']})", "", f"> {s['posthoc']}", "",
           f"- 계획 SHA `{s['plan_sha'][:12]}…`, 관문 {s['gate']['status']}, (라) 계획 `{s['mechanism_plan_sha'][:12]}…`",
           f"- 알고리즘 t: {s['statistics']['algo']} (t = {s['statistics']['t']})",
           f"- 틱 가속 플래그: (나) {'끔' if s['tick_acceleration'].get('all_off') else '**켬**'}, (라) "
           f"{'끔' if s['mechanism_tick_acceleration'].get('all_off') else '**켬**'} (켬이면 관문 일치가 허용 조건)", "", "## 선택 표", "",
           selection_text(s["selection"]), "", "## seed 40–49, S3a — 포착률·차이(ms, 알고리즘 평균 [t 구간])", ""]
    for cell in s["new"]["capture"]:
        out.append(f"### {cell['phase']} — 분모 P1* − P2 = {_ms(cell['denominator']['mean_us'])} ms, 칸 {cell['kind']}"
                   + ("" if cell["ms_reason"] is None else f" ({cell['ms_reason']})"))
        out += ["", "| 알고리즘 | 정책 | 포착률 % | RL − P1* | RL − P2 | RL − P0 |", "|---|---|---:|---:|---:|---:|"]
        for algo, a in cell["algos"].items():
            for role in ("selected", "last"):
                b = a[role]
                cap = b.get("capture")
                capt = "—" if not cap else f"{cap['mean']:+.1f} [{cap['low']:+.1f}, {cap['high']:+.1f}]"
                d = b["diffs"] or {}
                out.append(f"| {algo} | {role} | {capt} | {_iv(d.get('P1star'))} | {_iv(d.get('P2'))} | {_iv(d.get('P0'))} |")
            sml = a["selected_minus_last"]
            capd = sml.get("capture_pct")
            out.append(f"| {algo} | 선택 − 마지막 | "
                       + ("—" if not capd else f"{capd['mean']:+.1f} [{capd['low']:+.1f}, {capd['high']:+.1f}]")
                       + f" | {_iv(sml['mean'])} | | |")
        out.append("")
    out += ["## seed 19–23 (a) — 6-3 요약과 같은 표(BE 보호 판, 포착률 칸만)", "", "| 시나리오 | 구간 | 칸 | 알고리즘 | 포착률 % | RL − P1* | RL − P2 |",
            "|---|---|---|---|---:|---:|---:|"]
    for cell in s["link"]["capture"]:
        if cell["variant"] != rc.PRIMARY_VARIANT:
            continue
        for algo, a in cell["algos"].items():
            if a.get("incomplete"):
                continue
            cap = a.get("capture")
            capt = "—" if not cap else f"{cap['mean']:+.1f} [{cap['low']:+.1f}, {cap['high']:+.1f}]"
            d = a["diffs"] or {}
            out.append(f"| {cell['scenario']} | {cell['phase']} | {cell['kind']} | {algo} | {capt} | {_iv(d.get('P1star'))} | "
                       f"{_iv(d.get('P2'))} |")
    out += ["", "## BE 성공 바이트 P0 대비 (%, seed 40–49, 알고리즘 평균)", "", "| 구간 | 알고리즘 | 선택 | 마지막 |", "|---|---|---:|---:|"]
    for cell in s["new"]["be_cost"]:
        for algo, a in cell["algos"].items():
            f = lambda r: "—" if not a[r]["pct_vs_p0"] else f"{a[r]['pct_vs_p0']['mean']:+.1f}"  # noqa: E731
            out.append(f"| {cell['phase']} | {algo} | {f('selected')} | {f('last')} |")
    return "\n".join(out) + "\n"


def summarize_selected(out, *, mechanism, reps=rc.BOOTSTRAP_REPS, overwrite=False) -> dict:
    meta, values = load_selected(out)
    mech_meta, mech_values = load_mechanism(mechanism)
    s = json.loads(cs.canonical(build_selected_summary(meta, values, mech_meta, mech_values, reps=reps)))
    write_summary(Path(out), s, selected_markdown(s), overwrite=overwrite)
    return s


# ======================================================================
# (마) 요약 — 주 가설 하나 + 보고만 하는 표
# ======================================================================
def _values_of(records: dict) -> dict:
    values = {}
    for rec in records.values():
        t = rec["task"]
        values.setdefault((t["policy"], t["scenario"]), {})[t["seed"]] = rec["result"]
    return values


def load_retrain(out) -> tuple[dict, dict]:
    """(마) 기록 → (메타, {(정책, 시나리오): {seed: 결과}}). 관문 PASS·본 200 기록 검증."""
    plan = load_followup_plan(Path(out) / ev.PLAN_JSON, PLAN_KIND_RETRAIN)
    gate = _gate_ok(plan, out)
    records = ev.load_records(plan, out, plan["subsets"][MAIN_SUBSET])
    return dict(plan=plan, gate=gate, shas={k: r["result_sha"] for k, r in records.items()}), _values_of(records)


def load_selected_last(sel_dir) -> tuple[dict, dict]:
    """(나)의 (c) 기록(마지막 정책 × seed 40–49 × S3a)만 — 관문 PASS 확인."""
    plan = load_followup_plan(Path(sel_dir) / ev.PLAN_JSON, PLAN_KIND_SEL)
    gate = _gate_ok(plan, sel_dir)
    records = ev.load_records(plan, sel_dir, plan["subsets"]["last-new"])
    return dict(plan=plan, gate=gate, shas={k: r["result_sha"] for k, r in records.items()}), _values_of(records)


def load_eval_dqn(eval_dir) -> tuple[dict, dict]:
    """6-3 본 평가의 DQN 기록(seed 19–23 × S3a·S3b) — 6-3 관문 PASS 확인."""
    eval_plan = load_eval_plan(eval_dir)
    d = ev.resolve(eval_dir)
    if not ev.gate_passed(d / ev.COMPAT_JSON, eval_plan, d):
        raise ValueError(f"6-3 관문 compat PASS가 없다({d / ev.COMPAT_JSON})")
    ids = [t["task_id"] for t in eval_plan["tasks"] if t["group"] == "evaluation" and t.get("algo") == RETRAIN_ALGO]
    records = ev.load_records(eval_plan, d, ids)
    return dict(plan=eval_plan, shas={k: r["result_sha"] for k, r in records.items()}), _values_of(records)


def retrain_pairs(plan: dict, eval_plan: dict, sel_plan: dict) -> dict:
    """학습 seed → {retrained, last}(이름). 6-3 DQN 정책과 (나)의 마지막 정책이 계획이 짝지은 6-2 스냅샷과 같은지 확인."""
    e63 = {p["train_seed"]: p for p in eval_plan["policies"] if p["algo"] == RETRAIN_ALGO}
    last = {p["train_seed"]: p for p in sel_plan["policies"] if p["role"] == "last" and p["algo"] == RETRAIN_ALGO}
    pairs = {}
    for e in sorted((p for p in plan["policies"] if p["role"] == "retrained"), key=lambda p: p["train_seed"]):
        j = e["train_seed"]
        a, b = e63.get(j), last.get(j)
        if a is None or b is None:
            raise ValueError(f"학습 seed {j}: 6-3 또는 (나)의 DQN 마지막 정책이 없다")
        if not (a["name"] == b["name"] == e["pair"] and a["snapshot_sha256"] == b["snapshot_sha256"] == e["pair_snapshot_sha256"]):
            raise ValueError(f"학습 seed {j}: 6-3·(나)·이 계획의 6-2 짝 정책(이름·스냅샷 SHA)이 다르다")
        pairs[j] = dict(retrained=e["name"], last=a["name"])
    if not pairs:
        raise ValueError("재학습 정책이 없다")
    return pairs


def _t_or_none(xs: list) -> dict | None:
    return rc.t_interval(xs, len(xs) - 1) if len(xs) >= 2 and None not in xs else None


def item_family(name: str) -> str:
    """6.0 s 항목 → 무리(`ITEM_FAMILIES`, -be5 포함). 그 밖의 이름은 unclassified."""
    base = name[: -len("-be5")] if name.endswith("-be5") else name
    for fam, bases in ITEM_FAMILIES.items():
        if base in bases:
            return fam
    return "unclassified"


def entry_item(result: dict) -> str:
    """S3a 6.0 s 결정(6.0–6.5 s에 적용)의 항목 이름. 그 창이 정확히 하나이고 밀집 구간(VO12)의 시작이어야 한다."""
    if result["phases"][1]["start_us"] != ENTRY_DECISION_US:
        raise ValueError(f"S3a 둘째 구간 시작 {result['phases'][1]['start_us']} ≠ {ENTRY_DECISION_US}")
    rows = [r for r in result["decisions"] if r["start_us"] == ENTRY_DECISION_US]
    if len(rows) != 1:
        raise ValueError(f"6.0 s 결정 창이 {len(rows)}개다")
    return rows[0]["item"]


def action_profile(values: dict, names: list[str], seeds) -> dict:
    """S3a 행동: 저밀도 구간(첫·마지막 VO4) OFF 비율(결정 수 기준 — 끔 결정 / 고른 결정)과 6.0 s 항목·무리 분포. 정책별·전체."""
    labels = rc.phase_labels(MECH_SCENARIO)
    low = (labels[0], labels[2])
    per, all_items, all_fams = {}, {}, {f: 0 for f in FAMILY_ORDER}
    tot = {lab: [0, 0] for lab in low}
    for n in names:
        items, fams = {}, {f: 0 for f in FAMILY_ORDER}
        cnt = {lab: [0, 0] for lab in low}
        for s in seeds:
            res = values[(n, MECH_SCENARIO)][s]
            for lab in low:
                ds = res["decision_summary"][lab]
                cnt[lab][0] += ds["off"]
                cnt[lab][1] += ds["chosen"]
            it = entry_item(res)
            items[it] = items.get(it, 0) + 1
            fams[item_family(it)] += 1
        for lab in low:
            tot[lab][0] += cnt[lab][0]
            tot[lab][1] += cnt[lab][1]
        for k, v in items.items():
            all_items[k] = all_items.get(k, 0) + v
        for k, v in fams.items():
            all_fams[k] += v
        off, chosen = sum(c[0] for c in cnt.values()), sum(c[1] for c in cnt.values())
        per[n] = dict(low_off_share=off / chosen if chosen else None,
                      low_off_share_by_phase={lab: (c[0] / c[1] if c[1] else None) for lab, c in cnt.items()},
                      entry_items=dict(sorted(items.items())), entry_families=fams)
    off, chosen = sum(c[0] for c in tot.values()), sum(c[1] for c in tot.values())
    return dict(seeds=list(seeds), runs=len(names) * len(seeds), policies=per,
                all=dict(low_off_share=off / chosen if chosen else None, low_off=off, low_chosen=chosen,
                         low_off_share_by_phase={lab: (c[0] / c[1] if c[1] else None) for lab, c in tot.items()},
                         entry_items=dict(sorted(all_items.items())), entry_families=all_fams))


def _pair_rows(pairs: dict, get_r, get_l) -> dict:
    """학습 seed마다 (재학습 값 − 6-2 값)과 그 t 구간(정책 수 − 1). 어느 쪽이 None이면 그 seed는 None, 구간 None."""
    rows = {}
    for j in sorted(pairs):
        a, b = get_r(pairs[j]["retrained"]), get_l(pairs[j]["last"])
        rows[str(j)] = None if a is None or b is None else a - b
    return dict(by_seed=rows, mean=_t_or_none(list(rows.values())))


def retrain_new_tables(pairs: dict, rvalues: dict, lvalues: dict, mech_values: dict, *, reps: int) -> dict:
    """(ⅱ) seed 40–49, S3a — (나) `new_seed_tables`와 같은 식: 기준선 = (라)의 P1star·M6-d0(P2)·P0, 정책별 자유도 9, 알고리즘 t(정책 수 − 1),
    이원 부트스트랩. 재학습 블록과 6-2 마지막 블록((나) (c) 기록 — 부트스트랩 열쇠도 (나)와 같아 그 값이 그대로 나온다), 짝 차이 재학습 − 6-2."""
    labels = rc.phase_labels(MECH_SCENARIO)
    base = {"P1star": "P1star", "P2": "M6-d0", "P0": "P0"}
    seeds = sorted(pairs)
    cells = []
    for lab in labels:
        refs = {k: _col(mech_values, n, NEW_SEEDS, rc._p95, lab) for k, n in base.items()}
        g = gate_met_n(refs["P1star"], refs["P2"])
        den = mean(a - b for a, b in zip(refs["P1star"], refs["P2"]))
        ratio = g["met"] and den > 0
        blocks = {}
        for role, vals, key in (("retrained", rvalues, f"168|retrained|{MECH_SCENARIO}|{lab}|{RETRAIN_ALGO}"),
                                ("last", lvalues, f"166|last|{MECH_SCENARIO}|{lab}|{RETRAIN_ALGO}")):
            rl_by = {pairs[j][role]: [rc._p95(vals[(pairs[j][role], MECH_SCENARIO)][s])[lab] for s in NEW_SEEDS]
                     for j in seeds}
            blocks[role] = capture_block_n(rl_by, refs, key=key, reps=reps, ratio=ratio)
        rb, lb = blocks["retrained"]["policies"], blocks["last"]["policies"]
        diff = dict(L_us=_pair_rows(pairs, lambda n: mean(rb[n]["rl_us"]), lambda n: mean(lb[n]["rl_us"])))
        diff["L_paired_by_seed"] = {str(j): paired(rb[pairs[j]["retrained"]]["rl_us"], lb[pairs[j]["last"]]["rl_us"])
                                    for j in seeds}
        if ratio:
            diff["capture_pct"] = _pair_rows(pairs, lambda n: rb[n]["capture_pct"], lambda n: lb[n]["capture_pct"])
        cells.append(dict(scenario=MECH_SCENARIO, phase=lab, reference_us=refs,
                          reference_mean_us={k: mean(v) for k, v in refs.items()},
                          denominator=dict(mean_us=den, **g), kind="ratio" if ratio else "ms",
                          ms_reason=None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met"),
                          blocks=blocks, retrained_minus_last=diff))
    be = []
    for lab in labels + ["whole"]:
        p0 = _col(mech_values, "P0", NEW_SEEDS, rc._be, lab)
        sides = {}
        for role, vals in (("retrained", rvalues), ("last", lvalues)):
            per = {}
            for j in seeds:
                n = pairs[j][role]
                v = [rc._be(vals[(n, MECH_SCENARIO)][s])[lab] for s in NEW_SEEDS]
                pct = rc._pct_vs(v, p0)
                per[n] = dict(mean_bytes=mean(v), pct_vs_p0=pct, paired_bytes=paired(v, p0),
                              flag=pct is not None and pct <= rc.BE_FLAG_PCT)
            sides[role] = dict(policies=per, pct_vs_p0=_t_or_none([x["pct_vs_p0"] for x in per.values()]))
        be.append(dict(scenario=MECH_SCENARIO, phase=lab, p0_mean_bytes=mean(p0), **sides,
                       retrained_minus_last_pct=_pair_rows(pairs, lambda n: sides["retrained"]["policies"][n]["pct_vs_p0"],
                                                           lambda n: sides["last"]["policies"][n]["pct_vs_p0"])))
    return dict(seeds=list(NEW_SEEDS), df_policy=len(NEW_SEEDS) - 1, capture=cells, be_cost=be,
                baselines={k: f"(라) {n}" for k, n in base.items()})


def primary_verdict(cells: list[dict], n_prereg: int = len(RETRAIN_SEEDS)) -> dict:
    """사전 등록 §3 주 가설(하나): seed 40–49 S3a VO12 재학습 DQN 포착률의 95 % 구간(정책 n개 t, 자유도 n − 1) 하한 > 0.
    칸이 비율 칸이 아니면(결정 28 관문 미충족 또는 분모 ≤ 0) 규칙 밖 — 판정 불가."""
    cell = next(c for c in cells if c["phase"] == VO12_PHASE)
    cap = cell["blocks"]["retrained"].get("capture")
    rule = "seeds 40-49, S3a VO12 capture (decision 97, ratio of means), algorithm t over policies: 95 % CI lower bound > 0"
    if cell["kind"] != "ratio" or cap is None:
        return dict(holds=None, rule=rule, capture=cap, kind=cell["kind"], ms_reason=cell["ms_reason"],
                    text="판정 불가 — VO12 칸이 비율 칸이 아니다(사전 등록 규칙 밖, 저자 결정 대기)")
    holds = cap["low"] > 0
    out = dict(holds=holds, rule=rule, capture=cap, kind="ratio", n_policies=cap["n"], df=cap["df"],
               n_matches_prereg=cap["n"] == n_prereg,
               text=("성립 — 하한 > 0: 오차 자르기를 풀자 밀집 진입 포착률의 95 % 구간이 0 위에 있다" if holds else
                     "불성립 — 오차 자르기를 풀어도 밀집 진입의 포착을 확인하지 못했다(원인 후보 하나를 배제한 결과로 한계 절에, 사전 등록 §3)"))
    return out


def link_side_tables(policies: list[dict], values: dict, base: dict, *, reps: int) -> dict:
    """(ⅰ) seed 19–23: 6-3 요약 함수(`rl_capture`) 그대로 — 정책 목록만 바꾼다(같은 S3 상한 기준선, 같은 부트스트랩 열쇠)."""
    pseudo = dict(policies=policies)
    rc.train_seed_count(pseudo)
    rl = dict(values={})
    for p in policies:
        for sc in ev.SCENARIOS:
            v = values.get((p["name"], sc), {})
            if not set(LINK_SEEDS) <= set(v):
                raise ValueError(f"{p['name']} {sc}: seed 19–23 기록이 다 있지 않다")
            rl["values"][(p["name"], sc)] = {s: v[s] for s in LINK_SEEDS}
    return dict(capture=rc.capture_tables(pseudo, rl, base, reps=reps), references=rc.reference_tables(pseudo, rl, base, reps=reps),
                be_cost=rc.be_tables(pseudo, rl, base), group_completion=rc.group_tables(pseudo, rl, base),
                actions=rc.action_tables(pseudo, rl))


def link_pair_tables(pairs: dict, r_tab: dict, l_tab: dict) -> dict:
    """(ⅰ) 짝 차이 재학습 − 6-2(6-3 기록), 학습 seed별 — 주 기준 판(BE 보호 판) 칸마다 L(평가 seed 평균)·포착률, BE P0 대비 %, S3b RL − P2."""
    out = dict(capture=[], be_cost=[])
    rc_cells = {(c["variant"], c["scenario"], c["phase"]): c for c in r_tab["capture"]}
    for c in l_tab["capture"]:
        if c["variant"] != rc.PRIMARY_VARIANT:
            continue
        r = rc_cells[(c["variant"], c["scenario"], c["phase"])]
        ra, la = r["algos"].get(RETRAIN_ALGO, {}), c["algos"].get(RETRAIN_ALGO, {})
        if ra.get("incomplete") or la.get("incomplete"):
            out["capture"].append(dict(scenario=c["scenario"], phase=c["phase"], incomplete=True))
            continue
        rp, lp = ra["policies"], la["policies"]
        row = dict(scenario=c["scenario"], phase=c["phase"], kind=c["kind"],
                   L_us=_pair_rows(pairs, lambda n: mean(rp[n]["rl_us"]), lambda n: mean(lp[n]["rl_us"])),
                   rl_minus_p2=dict(retrained=ra["diffs"]["P2"] if ra["diffs"] else None,
                                    last=la["diffs"]["P2"] if la["diffs"] else None))
        if c["kind"] == "ratio":
            row["capture_pct"] = _pair_rows(pairs, lambda n: rp[n]["capture_pct"], lambda n: lp[n]["capture_pct"])
        out["capture"].append(row)
    rb = {(c["scenario"], c["phase"]): c for c in r_tab["be_cost"]}
    for c in l_tab["be_cost"]:
        r = rb[(c["scenario"], c["phase"])]
        rp, lp = r["algos"][RETRAIN_ALGO]["policies"], c["algos"][RETRAIN_ALGO]["policies"]
        out["be_cost"].append(dict(scenario=c["scenario"], phase=c["phase"],
                                   retrained=r["algos"][RETRAIN_ALGO]["pct_vs_p0"], last=c["algos"][RETRAIN_ALGO]["pct_vs_p0"],
                                   retrained_minus_last_pct=_pair_rows(pairs, lambda n: rp[n]["pct_vs_p0"],
                                                                       lambda n: lp[n]["pct_vs_p0"])))
    return out


def validation_table(plan: dict, eval_plan: dict) -> dict:
    """검증 곡선의 출렁임(RESULTS-std16 §5.1 형식) — 재학습 10회(계획이 고정한 `validation.csv` SHA 확인)와, 읽을 수 있으면 6-2 DQN 10회."""
    def one(path: Path, sha=None):
        if not path.is_file():
            return None
        if sha is not None and cs.file_sha(path) != sha:
            raise ValueError(f"{path}: validation.csv SHA가 계획과 다르다")
        ser = validation_series(read_validation(path))
        return dict(path=ev.rel(path), sha256=cs.file_sha(path), s3a_vo12=fluctuation(ser["s3a_vo12_us"]),
                    s3b_worst=fluctuation(ser["s3b_worst_us"]), series=ser)

    rows = []
    for r in sorted(plan["runs"], key=lambda r: r["seed"]):
        new = one(ev.resolve(r["validation_csv"]), r["validation_sha256"])
        if new is None:
            raise ValueError(f"{r['validation_csv']}가 없다(계획이 고정한 재학습 검증 곡선)")
        ref = one(ev.resolve(r["ref_config"]).parent / "validation.csv")
        rows.append(dict(seed=r["seed"], retrained=new, six_two=ref))

    def agg(side):
        got = [r[side] for r in rows if r[side] is not None]
        if not got:
            return None
        from statistics import median

        md = [g["s3a_vo12"]["max_abs_delta_us"] for g in got]
        rg = [g["s3a_vo12"]["range_us"] for g in got]
        ranks = [g["s3a_vo12"]["last_rank"] for g in got]
        return dict(n=len(got), s3a_max_abs_delta_median_us=median(md), s3a_max_abs_delta_min_us=min(md),
                    s3a_max_abs_delta_max_us=max(md), s3a_range_median_us=median(rg), s3a_last_rank_mean=mean(ranks),
                    s3a_last_rank_ge11=sum(1 for x in ranks if x >= 11),
                    s3b_max_abs_delta_median_us=median([g["s3b_worst"]["max_abs_delta_us"] for g in got]))

    return dict(rounds=list(SEL_ROUNDS), seeds=list(VALIDATION_SEEDS), rows=rows, summary=dict(retrained=agg("retrained"),
                                                                                                six_two=agg("six_two")))


def build_retrain_summary(meta: dict, values: dict, mech_meta: dict, mech_values: dict, sel_meta: dict, sel_values: dict,
                          eval_meta: dict, eval_values: dict, *, reps: int) -> dict:
    plan, mplan, splan, eplan = meta["plan"], mech_meta["plan"], sel_meta["plan"], eval_meta["plan"]
    esha = ev.plan_sha(eplan)
    for label, p in (("(마)", plan), ("(라)", mplan), ("(나)", splan)):
        if p["linked"]["eval_plan_sha"] != esha or p["baselines"] != eplan["baselines"]:
            raise ValueError(f"{label} 계획이 다른 6-3 계획·S3 상한을 가리킨다")
    pairs = retrain_pairs(plan, eplan, splan)
    retrained = sorted((p for p in plan["policies"] if p["role"] == "retrained"), key=lambda p: p["train_seed"])
    names_r = [pairs[j]["retrained"] for j in sorted(pairs)]
    names_l = [pairs[j]["last"] for j in sorted(pairs)]
    n = rc.train_seed_count(dict(policies=retrained))
    new = retrain_new_tables(pairs, values, sel_values, mech_values, reps=reps)
    base = rc.load_baselines(plan["baselines"]["k15"], plan["baselines"]["k14"])
    items = rc.check_items(base)
    e63 = sorted((p for p in eplan["policies"] if p["algo"] == RETRAIN_ALGO), key=lambda p: p["train_seed"])
    r_tab = link_side_tables(retrained, values, base, reps=reps)
    l_tab = link_side_tables(e63, eval_values, base, reps=reps)
    link = dict(seeds=list(LINK_SEEDS), items_consistency=items, retrained=r_tab, six_three=l_tab,
                retrained_minus_last=link_pair_tables(pairs, r_tab, l_tab))
    actions = dict(new=dict(retrained=action_profile(values, names_r, NEW_SEEDS), last=action_profile(sel_values, names_l, NEW_SEEDS)),
                   link=dict(retrained=action_profile(values, names_r, LINK_SEEDS),
                             last=action_profile(eval_values, names_l, LINK_SEEDS)),
                   families={k: list(v) for k, v in ITEM_FAMILIES.items()}, entry_decision_us=ENTRY_DECISION_US)
    return dict(format=FORMAT, followup=FOLLOWUP, plan_kind=PLAN_KIND_RETRAIN, prereg=PREREG + " §3 1단계",
                header=RETRAIN_HEADER, decisions=RETRAIN_DECISIONS,
                plan_sha=ev.plan_sha(plan), mechanism_plan_sha=ev.plan_sha(mplan), selected_plan_sha=ev.plan_sha(splan),
                eval_plan_sha=esha, gate=meta["gate"], mechanism_gate=mech_meta["gate"], selected_gate=sel_meta["gate"],
                records=meta["shas"], runs=plan["runs"], tick_acceleration=plan["tick_acceleration"],
                pairs={str(j): v for j, v in pairs.items()},
                statistics=dict(capture="decision 97: 100 * mean(L_P1* - L_RL) / mean(L_P1* - L_P2), ratio of means",
                                algo=f"{n} policies, t df {n - 1}", t=rc.t975(n - 1), bootstrap_reps=reps,
                                paired="per training seed: retrained - 6-2 last (same initial network and exploration seed); "
                                       "t over training seeds"),
                primary=primary_verdict(new["capture"]), new=new, link=link, actions=actions,
                validation=validation_table(plan, eplan))


def _ci(iv, d=1, unit="") -> str:
    return "—" if not iv else f"{iv['mean']:+.{d}f}{unit} [{iv['low']:+.{d}f}, {iv['high']:+.{d}f}]"


def _share(x) -> str:
    return "—" if x is None else f"{100 * x:.1f} %"


def retrain_markdown(s: dict) -> str:
    pv = s["primary"]
    cap = pv.get("capture")
    verdict = {True: "성립", False: "불성립", None: "판정 불가"}[pv["holds"]]
    out = [f"# (마) 1단계 재학습 평가 — 요약 ({s['prereg']})", "", f"> {s['header']}", "",
           f"- 계획 SHA `{s['plan_sha'][:12]}…`, 관문 {s['gate']['status']} (6-2 DQN s1 × S3a·S3b × seed 19 = 6-3 기록), "
           f"(라) `{s['mechanism_plan_sha'][:12]}…`, (나) `{s['selected_plan_sha'][:12]}…`, 6-3 `{s['eval_plan_sha'][:12]}…`",
           f"- 틱 가속 플래그 {'끔' if s['tick_acceleration'].get('all_off') else '**켬**(관문 일치가 허용 조건, 결정 167)'}; "
           f"알고리즘 t: {s['statistics']['algo']} (t = {s['statistics']['t']}); 짝 = 같은 학습 seed의 6-2 DQN 마지막 정책",
           "", "## 주 가설(사전 등록, 하나)", "",
           f"**주 가설 판정: {verdict}** — seed 40–49 S3a VO12 포착률 = "
           + ("—" if not cap else f"{cap['mean']:+.1f} % [95 % 구간 {cap['low']:+.1f}, {cap['high']:+.1f}] (정책 {cap['n']}개, 자유도 {cap['df']})")
           + f"; 규칙: 하한 > 0 → {pv['text']}"
           + ("" if pv.get("n_matches_prereg", True) else " — **정책 수가 사전 등록(10)과 다르다**"), "",
           "## 보고만(판정 없음) — seed 40–49, S3a (기준선 = (라) P1star·M6-d0·P0)", "",
           "| 구간 | 칸 | 분모 P1* − P2 | 재학습 포착률 % | 6-2 마지막 포착률 % | 짝 차이 포착률 %p | 재학습 RL − P2 | 6-2 RL − P2 | 짝 차이 L |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in s["new"]["capture"]:
        rb, lb, d = c["blocks"]["retrained"], c["blocks"]["last"], c["retrained_minus_last"]
        out.append(f"| {c['phase']} | {c['kind']} | {_ms(c['denominator']['mean_us'])} | {_ci(rb.get('capture'))} | "
                   f"{_ci(lb.get('capture'))} | {_ci((d.get('capture_pct') or {}).get('mean'))} | "
                   f"{_iv((rb['diffs'] or {}).get('P2'))} | {_iv((lb['diffs'] or {}).get('P2'))} | {_iv(d['L_us']['mean'])} |")
    out += ["", "BE 성공 바이트 P0 대비 (%, 알고리즘 평균 [t 구간]):", "", "| 구간 | 재학습 | 6-2 마지막 | 짝 차이 %p |", "|---|---:|---:|---:|"]
    for c in s["new"]["be_cost"]:
        out.append(f"| {c['phase']} | {_ci(c['retrained']['pct_vs_p0'])} | {_ci(c['last']['pct_vs_p0'])} | "
                   f"{_ci(c['retrained_minus_last_pct']['mean'])} |")
    out += ["", "## 보고만 — seed 19–23 (ⅰ), 6-3 본 평가 틀(BE 보호 판 = 주 기준), 6-3 DQN과 나란히", "",
            "| 시나리오 | 구간 | 칸 | 재학습 포착률 % | 6-3 DQN 포착률 % | 짝 차이 포착률 %p | 재학습 RL − P1* | 6-3 RL − P1* | 재학습 RL − P2 | 6-3 RL − P2 | 짝 차이 L |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    rcells = {(c["variant"], c["scenario"], c["phase"]): c for c in s["link"]["retrained"]["capture"]}
    pcells = {(c["scenario"], c["phase"]): c for c in s["link"]["retrained_minus_last"]["capture"]}
    for c in s["link"]["six_three"]["capture"]:
        if c["variant"] != rc.PRIMARY_VARIANT:
            continue
        r = rcells[(c["variant"], c["scenario"], c["phase"])]
        ra, la = r["algos"].get(RETRAIN_ALGO, {}), c["algos"].get(RETRAIN_ALGO, {})
        if ra.get("incomplete") or la.get("incomplete"):
            continue
        pc = pcells[(c["scenario"], c["phase"])]
        dr, dl = ra["diffs"] or {}, la["diffs"] or {}
        out.append(f"| {c['scenario']} | {c['phase']} | {c['kind']} | {_ci(ra.get('capture'))} | {_ci(la.get('capture'))} | "
                   f"{_ci((pc.get('capture_pct') or {}).get('mean'))} | {_iv(dr.get('P1star'))} | {_iv(dl.get('P1star'))} | "
                   f"{_iv(dr.get('P2'))} | {_iv(dl.get('P2'))} | {_iv(pc['L_us']['mean'])} |")
    out += ["", "BE 성공 바이트 P0 대비 (%, seed 19–23):", "", "| 시나리오 | 구간 | 재학습 | 6-3 DQN | 짝 차이 %p |", "|---|---|---:|---:|---:|"]
    for c in s["link"]["retrained_minus_last"]["be_cost"]:
        out.append(f"| {c['scenario']} | {c['phase']} | {_ci(c['retrained'])} | {_ci(c['last'])} | "
                   f"{_ci(c['retrained_minus_last_pct']['mean'])} |")
    out += ["", "## 보고만 — 행동(S3a): 저밀도 OFF 비율, 6.0 s 결정(6.0–6.5 s 적용)의 항목", "",
            "무리: 약함 = M6·M3 계열, 덜 다침 = M1·M4 계열과 OFF, 그 밖 = M7·M8 계열(-be5 포함).", "",
            "| seed | 정책 | 실행 수 | 저밀도 OFF 비율 | 6.0 s 무리 (약함/덜 다침/그 밖) | 6.0 s 항목 |", "|---|---|---:|---:|---|---|"]
    for part, label in (("new", "40–49"), ("link", "19–23")):
        for role, rname in (("retrained", "재학습"), ("last", "6-2 마지막")):
            a = s["actions"][part][role]["all"]
            f = a["entry_families"]
            fam = f"{f['weak']}/{f['robust']}/{f['other']}" + (f" (미분류 {f['unclassified']})" if f["unclassified"] else "")
            items = ", ".join(f"{k} {v}" for k, v in sorted(a["entry_items"].items(), key=lambda kv: (-kv[1], kv[0])))
            out.append(f"| {label} | {rname} | {s['actions'][part][role]['runs']} | {_share(a['low_off_share'])} | {fam} | {items} |")
    out += ["", "## 보고만 — 검증 곡선의 출렁임(RESULTS-std16 §5.1 형식: 라운드 20–80 13점, 검증 seed 24–28 평균, ms)", "",
            "| 학습 seed | 재학습 S3a VO12 중앙값 [최소–최대] | 최대 \\|Δ\\| | 80라운드 (순위/13) | 6-2 S3a VO12 중앙값 [최소–최대] | 최대 \\|Δ\\| | 80라운드 (순위/13) |",
            "|---:|---|---:|---|---|---:|---|"]

    def fl(g):
        if g is None:
            return "— | — | —"
        a = g["s3a_vo12"]
        return (f"{a['median_us'] / 1e3:.1f} [{a['min_us'] / 1e3:.1f}–{a['max_us'] / 1e3:.1f}] | {a['max_abs_delta_us'] / 1e3:.1f} | "
                f"{a['last_us'] / 1e3:.1f} ({a['last_rank']})")

    for r in s["validation"]["rows"]:
        out.append(f"| {r['seed']} | {fl(r['retrained'])} | {fl(r['six_two'])} |")
    for side, label in (("retrained", "재학습"), ("six_two", "6-2")):
        a = s["validation"]["summary"][side]
        if a:
            out.append(f"\n- {label}: S3a VO12 최대 |Δ| 중앙값 {a['s3a_max_abs_delta_median_us'] / 1e3:.1f} "
                       f"({a['s3a_max_abs_delta_min_us'] / 1e3:.1f}–{a['s3a_max_abs_delta_max_us'] / 1e3:.1f}) ms, 창 안 최대 − 최소 중앙값 "
                       f"{a['s3a_range_median_us'] / 1e3:.1f} ms, 80라운드 순위 평균 {a['s3a_last_rank_mean']:.1f} · 11위 이하 "
                       f"{a['s3a_last_rank_ge11']}/{a['n']}, S3b 최악 최대 |Δ| 중앙값 {a['s3b_max_abs_delta_median_us'] / 1e3:.1f} ms")
    return "\n".join(out) + "\n"


def summarize_retrain(out, *, mechanism, selected, eval_dir=None, reps=rc.BOOTSTRAP_REPS, overwrite=False) -> dict:
    meta, values = load_retrain(out)
    mech_meta, mech_values = load_mechanism(mechanism)
    sel_meta, sel_values = load_selected_last(selected)
    eval_meta, eval_values = load_eval_dqn(eval_dir or meta["plan"]["linked"]["eval_dir"])
    s = json.loads(cs.canonical(build_retrain_summary(meta, values, mech_meta, mech_values, sel_meta, sel_values, eval_meta,
                                                      eval_values, reps=reps)))
    write_summary(Path(out), s, retrain_markdown(s), overwrite=overwrite)
    return s


# ======================================================================
# 진입에 강한 규칙 실험 — 계획 (사전 등록 §4, 결정 170)
# ======================================================================
def load_rule_ref_plan(rule_dir, eval_plan) -> dict:
    """6-5 규칙 기준선 계획(결정 106·135 ②·145) — 6-3과 같은 S3 상한 폴더·메뉴이고 관문 compat PASS여야 한다."""
    d = ev.resolve(rule_dir)
    plan = ev.load_plan(d / ev.PLAN_JSON)
    if plan.get("plan_kind") != ev.PLAN_KIND_RULE:
        raise ValueError(f"{rule_dir}: 결정 106 규칙 기준선 계획이 아니다(plan_kind {plan.get('plan_kind')})")
    if plan["baselines"] != eval_plan["baselines"]:
        raise ValueError(f"규칙 기준선 계획의 S3 상한 폴더 {plan['baselines']} ≠ 본 평가의 것 {eval_plan['baselines']}")
    if ev.plan_menu_name(plan) != ev.plan_menu_name(eval_plan):
        raise ValueError("규칙 기준선 계획의 메뉴가 6-3 계획의 메뉴와 다르다")
    if not ev.gate_passed(d / ev.COMPAT_JSON, plan, d):
        raise ValueError(f"6-5 관문 compat PASS가 없다({d / ev.COMPAT_JSON})")
    return plan


def rule_items(eval_plan: dict, rule_plan: dict) -> dict:
    """규칙 둘의 작업 dict `rule`(결정 106 모양): `rule-M6` = 6-5 계획의 BE 보호 판 규칙 그대로(`rule_spec_of`), `rule-M1` = 그 규칙에서
    낮은 수 항목만 6-3 계획의 P1\\* 항목(`mechanism_items`의 `p1star`)으로 바꾼 것. 사전 등록 §4가 적은 모양(높은 수 = OFF `nopedca_be3`,
    낮은 수 = 끔이 아닌 항목, 관측 `num_active_pedca`, 문턱 8)이 아니면 거부한다. 표기가 사전 등록 문구와 다르면 계획을 따르고 표시한다."""
    items = mechanism_items(eval_plan)
    menu = ev.plan_menu(eval_plan)
    m6 = ev.rule_spec_of(rule_plan, MECH_VARIANT)
    if (m6["count"], m6["threshold"]) != (ev.RULE_COUNT_KEY, ev.RULE_THRESHOLD):
        raise ValueError(f"6-5 규칙의 관측·문턱 {m6['count']}·{m6['threshold']}가 결정 106과 다르다")
    if m6["on_label"] != items["labels"]["p2_on"]:
        raise ValueError(f"6-5 규칙의 낮은 수 항목 {m6['on_label']} ≠ 6-3 P2 첫 원소 {items['labels']['p2_on']}")
    if m6["off_label"] != ev.RULE_OFF_LABEL or m6["off_label"] != items["labels"]["p2_off"]:
        raise ValueError(f"6-5 규칙의 높은 수 항목 {m6['off_label']}이 OFF({ev.RULE_OFF_LABEL})가 아니다 — 사전 등록 §4 모양 밖")
    if (rule_plan.get("rule_fixed_item") or {}).get(MECH_VARIANT):
        raise ValueError("6-5 규칙이 고정 항목이다 — 사전 등록 §4 모양 밖")
    m1 = dict(m6, on_label=items["labels"]["p1star"])
    for name, r in ((RULE_M6, m6), (RULE_M1, m1)):
        if not ev.is_decision106_rule(r, menu):
            raise ValueError(f"{name}: 결정 106 모양(낮은 수 = 끔이 아닌 항목, 높은 수 = 끔)이 아니다 {r}")
    labels = dict(m1=m1["on_label"], m6=m6["on_label"], off=m6["off_label"])
    names = {k: menu.name_of(menu.labels.index(v)) for k, v in labels.items()}
    return dict(rules={RULE_M1: m1, RULE_M6: m6}, labels=labels, names=names, prereg_labels=dict(PREREG_RULE_LABELS),
                labels_match_prereg=labels == PREREG_RULE_LABELS, mechanism_items=items)


def rule_task_fields(name: str, items: dict) -> dict:
    """일정 이름 → 작업 필드. 규칙 둘은 `kind` rule(6-5와 같은 `rule` dict 모양, `variant` beguard), 나머지는 (라)의 `mechanism_schedule`."""
    if name in (RULE_M1, RULE_M6):
        return dict(kind="rule", rule=dict(items["rules"][name]), variant=MECH_VARIANT)
    if name not in RULE_FIXED_NAMES:
        raise ValueError(f"알 수 없는 일정 {name!r}")
    return mechanism_schedule(name, items["mechanism_items"])


def rule_exp_task_id(name: str, seed: int) -> str:
    return f"entry-{name}-{MECH_SCENARIO}-s{seed}"


def rule_gate_reference(rule_plan: dict, rule_dir, items: dict) -> dict:
    """관문 기준: 6-5의 `rule-beguard-S3a-s19` 기록(500 ms). 그 작업의 규칙·시나리오·seed·에피소드 필드가 `rule-M6`과 같아야 한다."""
    tid = ev.rule_task_id(MECH_VARIANT, MECH_SCENARIO, ev.GATE_SEED)
    t = {x["task_id"]: x for x in rule_plan["tasks"]}.get(tid)
    fields = rule_task_fields(RULE_M6, items)
    want = ev._task("x", "x", fields.pop("kind"), RULE_M6, MECH_SCENARIO, ev.GATE_SEED, **fields)
    keys = ("kind", "scenario", "seed", "payload", "episode_us", "warmup_us", "window_us", "rule", "variant")
    if t is None or any(t.get(k) != want.get(k) for k in keys):
        raise ValueError(f"6-5 작업 {tid}의 규칙·필드가 rule-M6과 다르다")
    return _rl500_ref(rule_plan, rule_dir, tid)


def enumerate_rule_tasks(items: dict, gate_ref: dict) -> list[dict]:
    """관문 1(`rule-M6` × S3a seed 19 ↔ 6-5 기록) + 확인 6 일정 × seed 50–59(60) + 연결 `rule-M1` × seed 19–23(5) = 66."""
    def task(name, seed, group, **more):
        fields = rule_task_fields(name, items)
        extra = {k: v for k, v in fields.items() if k != "kind"}
        extra["schedule_name"] = name
        return ev._task(rule_exp_task_id(name, seed), group, fields["kind"], name, MECH_SCENARIO, seed, **extra, **more)

    tasks = [task(RULE_M6, ev.GATE_SEED, "gate", gate_references=[gate_ref])]
    tasks += [task(name, seed, MAIN_SUBSET) for name in RULE_NAMES for seed in RULE_SEEDS]
    tasks += [task(RULE_M1, seed, MAIN_SUBSET) for seed in LINK_SEEDS]
    return tasks


def rule_design(items: dict, menu_name: str) -> dict:
    return dict(
        prereg=PREREG + " §4", decisions=RULE_DECISIONS, context_decisions=RULE_CONTEXT_DECISIONS, header=RULE_HEADER,
        scenario=f"{MECH_SCENARIO} 16000 B spread, BE-guarded variant, menu {menu_name}, 500 ms decisions (same builder/env/path as "
                 "the RL evaluation 6-3 and the rule baseline 6-5: eval_menu_rl_s3.build_scenario + measure)",
        rule=f"decision 106 rule at every 500 ms decision: obs.{ev.RULE_COUNT_KEY} (active P-EDCA capable STAs in the previous "
             f"1 s window) >= {ev.RULE_THRESHOLD} -> OFF ({items['labels']['off']}), else the low-count item; rule-M1 low = the "
             f"P1* item ({items['labels']['m1']}), rule-M6 low = the 6-5 rule item ({items['labels']['m6']}); MenuRulePolicy via "
             "eval_menu_rl_s3.policy_spec, measure rejects any decision whose item differs from rule(count)",
        rules={k: dict(v) for k, v in items["rules"].items()},
        schedules={n: dict(base=b, lag_us=lag) for n, b, lag in MECH_SCHEDULES if n in RULE_FIXED_NAMES},
        seeds=dict(confirm=list(RULE_SEEDS), link=list(LINK_SEEDS)),
        gate=f"rule-M6 S3a seed {ev.GATE_SEED} equals the 6-5 record rule-beguard-S3a-s{ev.GATE_SEED} (500 ms records: "
             "eval_menu_rl_s3.gate_compare plus 500 ms samples SHA, window bounds, decision rows, decision summary and full KPI)",
        statistics="primary (one test): seeds 50-59 S3a VO12 rule-M1 capture (decision 97, ratio of means, P1* = P1star, "
                   "P2 = M6-d0 of the same seeds), delta (linearised) 95 % interval over 10 eval seeds, df 9 "
                   "(rl_capture.capture_eval_interval, as the 6-5 rule summary), lower bound > 0; report only: paired t df 9")


def create_rule_plan(out, *, eval_dir, rule_dir, lag_dir, overwrite=False, dry_run=False, require_clean=True,
                     tick_accel=False) -> dict:
    """진입에 강한 규칙 실험 계획을 만든다(새 출력 폴더). 6-3·6-4·6-5·S3 상한 기록은 읽기만 한다."""
    eval_plan = load_eval_plan(eval_dir)
    lag_plan = load_lag_plan(lag_dir, eval_plan)
    rule_plan = load_rule_ref_plan(rule_dir, eval_plan)
    k15, k14 = eval_plan["baselines"]["k15"], eval_plan["baselines"]["k14"]
    guard_out(out, [ev.resolve(eval_dir), ev.resolve(lag_dir), ev.resolve(rule_dir), ev.resolve(k15), ev.resolve(k14)])
    if require_clean and not dry_run:
        require_clean_sources()
    items = rule_items(eval_plan, rule_plan)
    tasks = enumerate_rule_tasks(items, rule_gate_reference(rule_plan, rule_dir, items))
    if tick_accel:
        tasks = with_tick_accel(tasks)
    menu_name = ev.plan_menu_name(eval_plan)
    plan = dict(format=ev.FORMAT, experiment=ev.EXPERIMENT, plan_kind=PLAN_KIND_RULE, followup=FOLLOWUP,
                git_commit=cs.git_head_or_none(), source_sha=ev.source_hashes(), followup_source_sha=followup_source_sha(),
                design=rule_design(items, menu_name), **ev.menu_fields(menu_name), baselines=dict(eval_plan["baselines"]),
                linked=dict(eval_dir=ev.rel(ev.resolve(eval_dir)), eval_plan_sha=ev.plan_sha(eval_plan),
                            rule_dir=ev.rel(ev.resolve(rule_dir)), rule_plan_sha=ev.plan_sha(rule_plan),
                            lag_dir=ev.rel(ev.resolve(lag_dir)), lag_plan_sha=ev.plan_sha(lag_plan)),
                tick_acceleration=tick_flags_check(tasks), items=items, policies=[], tasks=tasks,
                subsets={"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
                         MAIN_SUBSET: [t["task_id"] for t in tasks if t["group"] == MAIN_SUBSET],
                         "confirm": [t["task_id"] for t in tasks if t["seed"] in RULE_SEEDS],
                         "link": [t["task_id"] for t in tasks if t["group"] == MAIN_SUBSET and t["seed"] in LINK_SEEDS],
                         "cpython-crosscheck": []})
    if dry_run:
        return plan
    return write_plan(Path(out), plan, overwrite=overwrite)


# ======================================================================
# 진입에 강한 규칙 실험 — 요약
# ======================================================================
def rule_plan_shape_check(plan: dict) -> None:
    """요약 전 계획 모양 확인(손으로 고친 계획 거부): 작업 (일정, seed, 묶음) 집합이 사전 등록 §4의 66과 같고, 작업마다 종류·규칙·일정·d가
    계획의 `items`에서 다시 만든 필드와 같아야 한다. `rule-M1`의 낮은 수 항목 = P1\\* 항목, `rule-M6`과 높은 수·문턱이 같아야 한다."""
    items = plan["items"]
    want = {(RULE_M6, ev.GATE_SEED, "gate")} | {(n, s, MAIN_SUBSET) for n in RULE_NAMES for s in RULE_SEEDS} \
        | {(RULE_M1, s, MAIN_SUBSET) for s in LINK_SEEDS}
    got = [(t["schedule_name"], t["seed"], t["group"]) for t in plan["tasks"]]
    if len(got) != len(set(got)) or set(got) != want:
        raise ValueError("계획의 작업 (일정, seed, 묶음)이 사전 등록 §4의 66과 다르다")
    m1, m6 = items["rules"][RULE_M1], items["rules"][RULE_M6]
    if m1 != dict(m6, on_label=items["mechanism_items"]["labels"]["p1star"]) or m1["on_label"] != items["labels"]["m1"]:
        raise ValueError("계획의 rule-M1이 rule-M6에서 낮은 수 항목만 P1* 항목으로 바꾼 규칙이 아니다")
    for t in plan["tasks"]:
        fields = rule_task_fields(t["schedule_name"], items)
        if t["kind"] != fields["kind"] or t["scenario"] != MECH_SCENARIO or any(t.get(k) != v for k, v in fields.items()):
            raise ValueError(f"{t['task_id']}: 작업 필드가 계획의 항목에서 다시 만든 것과 다르다")


def load_rule(out) -> tuple[dict, dict]:
    """규칙 실험 기록 → (메타, {(일정, seed): 결과} — 본 65회). 관문 PASS·66 기록 검증."""
    plan = load_followup_plan(Path(out) / ev.PLAN_JSON, PLAN_KIND_RULE)
    gate = _gate_ok(plan, out)
    rule_plan_shape_check(plan)
    records = ev.load_records(plan, out, [t["task_id"] for t in plan["tasks"]])
    values = {}
    for rec in records.values():
        t = rec["task"]
        if t["group"] == MAIN_SUBSET:
            values[(t["schedule_name"], t["seed"])] = rec["result"]
    return dict(plan=plan, gate=gate, shas={k: r["result_sha"] for k, r in records.items()}), values


def load_rule_link_refs(plan: dict) -> dict:
    """연결 표의 기준(seed 19–23, 판정 없음): 6-3 요약의 분모인 S3 상한 BE 보호 판 S3a P1\\*·P2 기록(1 s 창)과 6-5 `rule-beguard` 기록.
    계획이 가리킨 6-5 계획 SHA가 지금 파일과 다르면 거부. → {"values": {"P1star"|"P2"|"rule-M6 (6-5)": {seed: 결과}}, "records": …}."""
    index = ev.baseline_index(plan["baselines"]["k15"], plan["baselines"]["k14"])
    out, recs = {}, {}
    for policy in ("P1star", "P2"):
        out[policy] = {}
        for seed in LINK_SEEDS:
            entry = index[(MECH_VARIANT, policy, MECH_SCENARIO, seed)]
            rec = ev.read_baseline_record(entry, variant=MECH_VARIANT, policy=policy, scenario=MECH_SCENARIO, seed=seed)
            out[policy][seed] = rec["result"]
            recs[f"{policy}|{seed}"] = dict(path=ev.rel(entry["path"]), result_sha=rec["result_sha"])
    rdir = ev.resolve(plan["linked"]["rule_dir"])
    rplan = ev.load_plan(rdir / ev.PLAN_JSON)
    if ev.plan_sha(rplan) != plan["linked"]["rule_plan_sha"]:
        raise ValueError(f"{rdir}: 6-5 계획 SHA가 이 계획이 고정한 값과 다르다")
    ids = {seed: ev.rule_task_id(MECH_VARIANT, MECH_SCENARIO, seed) for seed in LINK_SEEDS}
    got = ev.load_records(rplan, rdir, list(ids.values()))
    out[f"{RULE_M6} (6-5)"] = {seed: got[tid]["result"] for seed, tid in ids.items()}
    recs.update({f"{RULE_M6} (6-5)|{seed}": dict(path=ev.rel(rdir / "tasks" / f"{tid}.json"), result_sha=got[tid]["result_sha"])
                 for seed, tid in ids.items()})
    return dict(values=out, records=recs)


def rule_capture_cell(phase: str, p1: list, p2: list, cands: dict) -> dict:
    """한 구간 칸(seed 열 n개, 같은 순서) — 분모 P1\\* − P2, 결정 28 관문(`gate_met_n`, 자유도 n − 1), 칸 종류(결정 97: 관문 충족이고
    분모 > 0일 때만 비율), 후보마다 평균·짝 차이(− P2, − P1\\*, 자유도 n − 1)·포착률(평균끼리의 비)과 델타 구간(`capture_eval_interval`,
    자유도 n − 1 — 6-5 규칙 요약과 같은 계산)."""
    g = gate_met_n(p1, p2)
    den = mean(a - b for a, b in zip(p1, p2))
    ratio = g["met"] and den > 0
    pols = {}
    for name, xs in cands.items():
        row = dict(mean_us=mean(xs), values_us=list(xs), minus_p2=paired(xs, p2), minus_p1star=paired(xs, p1))
        if ratio:
            row.update(capture_pct=rc.capture_pct(p1, p2, xs), capture_eval_interval=rc.capture_eval_interval(p1, p2, xs),
                       numerator_us=paired(p1, xs))
        pols[name] = row
    return dict(phase=phase, n=len(p1), p1star_mean_us=mean(p1), p2_mean_us=mean(p2), denominator=dict(mean_us=den, **g),
                kind="ratio" if ratio else "ms",
                ms_reason=None if ratio else ("denominator <= 0" if not den > 0 else "decision 28 gate not met"), policies=pols)


def rule_primary_verdict(cell: dict, n_prereg: int = len(RULE_SEEDS)) -> dict:
    """사전 등록 §4 주 가설(하나): seed 50–59 S3a VO12 `rule-M1` 포착률의 95 % 델타 구간(자유도 9) 하한 > 0. 칸이 비율 칸이 아니면
    (결정 28 관문 미충족 또는 분모 ≤ 0) 규칙 밖 — 판정 불가."""
    rule = ("seeds 50-59, S3a VO12, rule-M1 capture (decision 97, ratio of means; P1* = P1star, P2 = M6-d0 on the same seeds), "
            "delta (linearised) 95 % interval over the eval seeds, df 9: lower bound > 0")
    if cell["phase"] != VO12_PHASE:
        raise ValueError(f"주 가설 칸은 {VO12_PHASE}이다(받은 {cell['phase']})")
    cap = cell["policies"][RULE_M1].get("capture_eval_interval")
    if cell["kind"] != "ratio" or cap is None:
        return dict(holds=None, rule=rule, capture=cap, kind=cell["kind"], ms_reason=cell["ms_reason"],
                    text="판정 불가 — VO12 칸이 비율 칸이 아니다(사전 등록 규칙 밖, 저자 결정 대기)")
    holds = cap["low"] > 0
    return dict(holds=holds, rule=rule, capture=cap, kind="ratio", df=cap["df"], n_matches_prereg=cap["df"] == n_prereg - 1,
                text=("성립 — 하한 > 0: 저밀도에 M1을 쥐는 단말 수 규칙이 밀집 진입의 여지를 잡는다" if holds else
                      "불성립 — 진입에 강한 항목을 관측 기반 규칙으로 쥐어도 포착을 확인하지 못했다(사전 등록 §4). "
                      "고정 일정 M1-d500과의 차이(관측 지연이나 잡음)를 아래 보고 표에 싣는다"))


def h2_reference(d: dict, h: float) -> dict:
    """보고만: 짝 차이 `d`(L_rule-M1 − L_P2, VO12)를 (라)의 H2 기준(점추정 ≤ h의 25 %, 상한 ≤ h의 50 %)에 비춘다. h ≤ 0이면 기준 없음."""
    if not h > 0:
        return dict(h_us=h, point_limit=None, upper_limit=None, point_within=None, upper_within=None, both=None,
                    note="h <= 0: H2 thresholds undefined")
    point, upper = H2_POINT_FRAC * h, H2_UPPER_FRAC * h
    pw, uw = d["mean"] <= point, d["high"] <= upper
    return dict(h_us=h, point_limit=point, upper_limit=upper, point_within=pw, upper_within=uw, both=pw and uw,
                note="report only (no verdict) - (라) H2 thresholds on these seeds")


def switch_times(result: dict) -> dict:
    """결정 시각별 행동 — 6 s 뒤 첫 OFF 결정과 12 s 뒤 첫 켬 결정의 시작 시각(µs, 없으면 None)과 그 결정이 본 활성 수(규칙 작업만)."""
    rows = result["decisions"]
    off = next((r for r in rows if r["start_us"] >= RULE_OFF_AFTER_US and r["off"] is True), None)
    on = next((r for r in rows if r["start_us"] >= RULE_ON_AFTER_US and r["off"] is False), None)
    return dict(first_off_us=None if off is None else off["start_us"], first_on_us=None if on is None else on["start_us"],
                off_count=None if off is None else off.get("active_pedca"), on_count=None if on is None else on.get("active_pedca"))


def switch_table(values: dict, names, seeds) -> dict:
    """일정 × seed 결정 시각표와 일정별 분포({시각: seed 수}). `rule-M1`과 `rule-M6`이 seed마다 같은 결정에서 바뀌는지도 적는다."""
    per = {n: {str(s): switch_times(values[(n, s)]) for s in seeds} for n in names}
    dist = {}
    for n in names:
        d = dict(first_off_us={}, first_on_us={})
        for row in per[n].values():
            for k in d:
                key = str(row[k])
                d[k][key] = d[k].get(key, 0) + 1
        dist[n] = {k: dict(sorted(v.items())) for k, v in d.items()}
    same = None
    if RULE_M1 in per and RULE_M6 in per:
        same = {s: (per[RULE_M1][s]["first_off_us"], per[RULE_M1][s]["first_on_us"])
                == (per[RULE_M6][s]["first_off_us"], per[RULE_M6][s]["first_on_us"]) for s in per[RULE_M1]}
    return dict(seeds=list(seeds), by_seed=per, distribution=dist, rule_m1_same_as_rule_m6=same,
                rule=f"first decision with start >= {RULE_OFF_AFTER_US} us that is OFF; first decision with start >= "
                     f"{RULE_ON_AFTER_US} us that is not OFF")


def rule_be_table(values: dict, seeds) -> list[dict]:
    """BE 성공 바이트 P0 대비(구간별·전체): 평균끼리의 비 %, 짝 차이(바이트, 자유도 n − 1), ⚑(≤ −10 %, 결정 47)."""
    out = []
    for lab in rc.phase_labels(MECH_SCENARIO) + ["whole"]:
        p0 = _col(values, "P0", seeds, rc._be, lab)
        per = {}
        for n in RULE_NAMES:
            if n == "P0":
                continue
            v = _col(values, n, seeds, rc._be, lab)
            pct = rc._pct_vs(v, p0)
            per[n] = dict(mean_bytes=mean(v), pct_vs_p0=pct, paired_bytes=paired(v, p0),
                          flag=pct is not None and pct <= rc.BE_FLAG_PCT)
        out.append(dict(phase=lab, p0_mean_bytes=mean(p0), policies=per,
                        rule_m1_minus_rule_m6_bytes=paired(_col(values, RULE_M1, seeds, rc._be, lab),
                                                           _col(values, RULE_M6, seeds, rc._be, lab))))
    return out


def rule_confirm_stats(values: dict, seeds=RULE_SEEDS) -> dict:
    """seed 50–59(확인) — 구간 칸(기준 P1\\* = `P1star`, P2 = `M6-d0`, 후보 `rule-M1`·`rule-M6`·`M1-d500`), 주 가설, 보고만 하는 짝 차이
    (t 자유도 9), H2 기준 대조, BE, 결정 시각표."""
    labels = rc.phase_labels(MECH_SCENARIO)
    L = {n: {lab: _col(values, n, seeds, rc._p95, lab) for lab in labels} for n in RULE_NAMES}
    cells = [rule_capture_cell(lab, L["P1star"][lab], L["M6-d0"][lab],
                               {n: L[n][lab] for n in (RULE_M1, RULE_M6, "M1-d500")}) for lab in labels]
    by_phase = {c["phase"]: c for c in cells}
    h = paired(L["P1star"][VO12_PHASE], L["M6-d0"][VO12_PHASE])
    vs = {f"{a} - {b}": {lab: paired(L[a][lab], L[b][lab]) for lab in labels}
          for a, b in ((RULE_M1, "M6-d0"), (RULE_M1, RULE_M6), (RULE_M1, "M1-d500"), (RULE_M1, "P1star"), (RULE_M6, "M6-d0"),
                       (RULE_M6, "P1star"))}
    vs_p2 = vs[f"{RULE_M1} - M6-d0"][VO12_PHASE]
    keep = ("mean_us", "minus_p2", "minus_p1star", "capture_pct", "capture_eval_interval")
    low = {lab: dict(kind=by_phase[lab]["kind"],
                     policies={n: {k: by_phase[lab]["policies"][n].get(k) for k in keep} for n in (RULE_M1, RULE_M6)})
           for lab in (FIRST_VO4, LAST_VO4)}
    return dict(seeds=list(seeds), df=len(seeds) - 1, t=rc.t975(len(seeds) - 1), L_us=L,
                mean_us={n: {lab: mean(L[n][lab]) for lab in labels} for n in RULE_NAMES},
                cells=cells, primary=rule_primary_verdict(by_phase[VO12_PHASE]), h=h,
                report=dict(rule_m1_minus_p2_vo12=dict(paired=vs_p2, h2_reference=h2_reference(vs_p2, h["mean"])),
                            rule_m1_minus_rule_m6_vo12=vs[f"{RULE_M1} - {RULE_M6}"][VO12_PHASE],
                            rule_m1_minus_m1_d500_vo12=vs[f"{RULE_M1} - M1-d500"][VO12_PHASE], low_density=low),
                paired_all=vs, be=rule_be_table(values, seeds), switch=switch_table(values, RULE_SWITCH_NAMES, seeds))


def rule_link_stats(values: dict, refs: dict) -> dict:
    """seed 19–23(연결, 판정 없음): `rule-M1`을 6-3 요약의 P1\\*·P2(S3 상한 기록)와 6-5 `rule-M6` 옆에 — 같은 칸 계산, 자유도 4."""
    labels = rc.phase_labels(MECH_SCENARIO)
    seeds = list(LINK_SEEDS)
    m1 = [rc._p95(values[(RULE_M1, s)]) for s in seeds]
    p1, p2, m6 = ([rc._p95(refs[k][s]) for s in seeds] for k in ("P1star", "P2", f"{RULE_M6} (6-5)"))
    cells = [rule_capture_cell(lab, [x[lab] for x in p1], [x[lab] for x in p2],
                               {RULE_M1: [x[lab] for x in m1], f"{RULE_M6} (6-5)": [x[lab] for x in m6]}) for lab in labels]
    return dict(seeds=seeds, df=len(seeds) - 1, cells=cells,
                rule_m1_minus_rule_m6={lab: paired([x[lab] for x in m1], [x[lab] for x in m6]) for lab in labels},
                note="seeds 19-23: linkage only, no verdict (P1*/P2 = the S3 upper-bound records 6-3 used; rule-M6 = 6-5)")


def build_rule_summary(meta: dict, values: dict, link_refs: dict) -> dict:
    plan = meta["plan"]
    confirm = rule_confirm_stats(values)
    return dict(format=FORMAT, followup=FOLLOWUP, plan_kind=PLAN_KIND_RULE, prereg=PREREG + " §4", header=RULE_HEADER,
                decisions=RULE_DECISIONS, plan_sha=ev.plan_sha(plan), items=plan["items"], gate=meta["gate"],
                records=meta["shas"], link_records=link_refs["records"], tick_acceleration=plan["tick_acceleration"],
                statistics=dict(capture="decision 97: 100 * mean(L_P1* - L_rule) / mean(L_P1* - L_P2), ratio of means",
                                interval="delta (linearised), rl_capture.capture_eval_interval, df = eval seeds - 1",
                                paired="same-seed paired t, df 9 (seeds 50-59), df 4 (seeds 19-23)", t=rc.t975(9)),
                primary=confirm["primary"], confirm=confirm, link=rule_link_stats(values, link_refs["values"]))


def _cap(iv) -> str:
    return "—" if not iv else f"{iv['pct']:+.1f} % [{iv['low']:+.1f}, {iv['high']:+.1f}]"


def _s(us) -> str:
    return "—" if us is None else f"{us / 1e6:g} s"


def rule_markdown(s: dict) -> str:
    c, ln, pv = s["confirm"], s["link"], s["primary"]
    it = s["items"]
    labels = rc.phase_labels(MECH_SCENARIO)
    cells = {x["phase"]: x for x in c["cells"]}
    vo12 = cells[VO12_PHASE]
    rep = c["report"]
    h2 = rep["rule_m1_minus_p2_vo12"]["h2_reference"]
    verdict = {True: "성립", False: "불성립", None: "판정 불가"}[pv["holds"]]
    r1 = it["rules"][RULE_M1]
    out = [f"# 진입에 강한 규칙 실험 — 요약 ({s['prereg']})", "", s["header"], "",
           f"- 계획 SHA `{s['plan_sha'][:12]}…`, 관문 {s['gate']['status']}(rule-M6 seed 19 = 6-5 기록), 틱 가속 플래그 "
           f"{'모두 끔' if s['tick_acceleration'].get('all_off') else '**모두 켬**(관문 일치가 허용 조건)'}.",
           f"- 규칙: `{r1['count']}` ≥ {r1['threshold']} → {it['names']['off']} (`{it['labels']['off']}`), 아니면 rule-M1 = "
           f"{it['names']['m1']} (`{it['labels']['m1']}`), rule-M6 = {it['names']['m6']} (`{it['labels']['m6']}`)"
           + ("" if it["labels_match_prereg"] else " — **사전 등록 문구의 표기와 다르다(변경 기록 필요)**"),
           f"- L = 구간 최악 VO STA p95(ms). 확인 = seed 50–59, 짝 차이 평균 [95 % t 구간, 자유도 {c['df']}, t = {c['t']}].", "",
           "## 주 가설(사전 등록 §4, 하나)", "",
           f"- VO12 칸: P1\\* {_ms(vo12['p1star_mean_us'])} / P2 {_ms(vo12['p2_mean_us'])} / rule-M1 "
           f"{_ms(vo12['policies'][RULE_M1]['mean_us'])} ms, 분모 {_iv(vo12['denominator']['paired'])} ms "
           f"(상대 {_pct(vo12['denominator']['relative_pct'])}, 결정 28 관문 {'충족' if vo12['denominator']['met'] else '미충족'})",
           f"- **rule-M1 VO12 포착률 = {_cap(pv.get('capture'))}** (델타 구간, 자유도 {(pv.get('capture') or {}).get('df', '—')})",
           f"- **주 가설 판정: {verdict}** — {pv['text']}", "",
           "## 보고만(판정 없음, seed 50–59, 짝 t 자유도 9)", "",
           f"- 여지 h = L_P1star − L_P2 (VO12) = {_iv(c['h'])} ms",
           f"- L_rule-M1 − L_P2 (VO12) = {_iv(rep['rule_m1_minus_p2_vo12']['paired'])} ms — (라) H2 기준: 점추정 ≤ "
           f"{_ms(h2['point_limit'])} ms ({h2['point_within']}), 상한 ≤ {_ms(h2['upper_limit'])} ms ({h2['upper_within']})",
           f"- L_rule-M1 − L_rule-M6 (VO12) = {_iv(rep['rule_m1_minus_rule_m6_vo12'])} ms",
           f"- L_rule-M1 − L_M1-d500 (VO12) = {_iv(rep['rule_m1_minus_m1_d500_vo12'])} ms (관측 기반 규칙 − 고정 일정)", "",
           "### 구간별 L 평균(ms)", "", "| 일정 | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(labels)]
    for n in RULE_NAMES:
        out.append(f"| {n} | " + " | ".join(_ms(c["mean_us"][n][lab]) for lab in labels) + " |")
    out += ["", "### 구간 칸 — 포착률(비율 칸만, 저밀도 두 구간 포함)과 짝 차이", "",
            "| 구간 | 칸 | 일정 | L (ms) | 포착률 % [델타, df9] | − P2 (ms) | − P1\\* (ms) |", "|---|---|---|---:|---|---|---|"]
    for cell in c["cells"]:
        for n, p in cell["policies"].items():
            out.append(f"| {cell['phase']} | {cell['kind']} | {n} | {_ms(p['mean_us'])} | {_cap(p.get('capture_eval_interval'))} | "
                       f"{_iv(p['minus_p2'])} | {_iv(p['minus_p1star'])} |")
    out += ["", "### 짝 차이 (ms)", "", "| 차이 | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(labels)]
    for k, row in c["paired_all"].items():
        out.append(f"| {k} | " + " | ".join(_iv(row[lab]) for lab in labels) + " |")
    out += ["", "### BE 성공 바이트 P0 대비 (%, 평균끼리의 비, ⚑ ≤ −10 %)", "",
            "| 일정 | " + " | ".join(labels + ["whole"]) + " |", "|---|" + "---:|" * (len(labels) + 1)]
    be = {r["phase"]: r for r in c["be"]}
    for n in RULE_NAMES:
        if n == "P0":
            continue
        out.append(f"| {n} | " + " | ".join(_pct(be[lab]["policies"][n]["pct_vs_p0"]) + (" ⚑" if be[lab]["policies"][n]["flag"] else "")
                                           for lab in labels + ["whole"]) + " |")
    sw = c["switch"]
    out += ["", "### 결정 시각별 행동 (6 s 뒤 첫 OFF 결정 / 12 s 뒤 첫 켬 결정)", "",
            "| seed | " + " | ".join(RULE_SWITCH_NAMES) + " |", "|---|" + "---|" * len(RULE_SWITCH_NAMES)]
    for seed in sw["seeds"]:
        row = [f"{_s(sw['by_seed'][n][str(seed)]['first_off_us'])} / {_s(sw['by_seed'][n][str(seed)]['first_on_us'])}"
               for n in RULE_SWITCH_NAMES]
        out.append(f"| {seed} | " + " | ".join(row) + " |")
    same = sw["rule_m1_same_as_rule_m6"] or {}
    out.append(f"- rule-M1과 rule-M6이 같은 결정에서 바뀐 seed: {sum(1 for v in same.values() if v)}/{len(same)}")
    out += ["", f"## 연결(seed 19–23, 자유도 {ln['df']} — 판정에 쓰지 않음)", "",
            "| 구간 | P1\\* / P2 (6-3 S3 상한, ms) | rule-M1 (ms) | rule-M1 포착률 % | rule-M6 (6-5, ms) | rule-M6 포착률 % | "
            "rule-M1 − rule-M6 (ms) |", "|---|---|---:|---|---:|---|---|"]
    for cell in ln["cells"]:
        a, b = cell["policies"][RULE_M1], cell["policies"][f"{RULE_M6} (6-5)"]
        out.append(f"| {cell['phase']} | {_ms(cell['p1star_mean_us'])} / {_ms(cell['p2_mean_us'])} | {_ms(a['mean_us'])} | "
                   f"{_cap(a.get('capture_eval_interval'))} | {_ms(b['mean_us'])} | {_cap(b.get('capture_eval_interval'))} | "
                   f"{_iv(ln['rule_m1_minus_rule_m6'][cell['phase']])} |")
    out.append("")
    return "\n".join(out)


def summarize_rule(out, *, overwrite=False) -> dict:
    meta, values = load_rule(out)
    link_refs = load_rule_link_refs(meta["plan"])
    s = json.loads(cs.canonical(build_rule_summary(meta, values, link_refs)))
    write_summary(Path(out), s, rule_markdown(s), overwrite=overwrite)
    return s


# ======================================================================
# 표시·CLI
# ======================================================================
def commands_text(kind: str, out: str, *, eval_dir: str, lag_dir: str | None = None, checkpoint_root: str | None = None,
                  mechanism: str | None = None, workers: int = 10, tick_accel: bool = False) -> str:
    me = "python3 experiments/rl_capture_followup.py"
    flag = " --tick-accel" if tick_accel else ""
    if kind == PLAN_KIND_MECH:
        lines = [f"{me} plan-mechanism --out {out} --eval {eval_dir} --lag {lag_dir}{flag}"]
    else:
        lines = [f"{me} plan-selected --out {out} --eval {eval_dir}"
                 + (f" --checkpoint-root {checkpoint_root}" if checkpoint_root else "") + flag]
    lines += [f"{me} run --out {out} --subset gate --workers {workers} --python pypy3",
              f"{me} compat --out {out}                      # PASS여야 다음",
              f"{me} run --out {out} --subset {MAIN_SUBSET} --workers {workers} --python pypy3"]
    if kind == PLAN_KIND_MECH:
        lines.append(f"{me} summarize-mechanism --out {out}")
    else:
        lines.append(f"{me} summarize-selected --out {out} --mechanism {mechanism or '<(라) 폴더>'}")
    return "\n".join(lines)


def retrain_commands_text(out: str, *, eval_dir: str, train_root: str | None, mechanism: str | None = None,
                          selected: str | None = None, six_two_root: str | None = None, workers: int = 10,
                          tick_accel: bool = False) -> str:
    """(마) 명령 흐름 — 계획(CPython + numpy) → 관문 → compat → 본 200 → 요약."""
    me = "python3 experiments/rl_capture_followup.py"
    return "\n".join([
        f"{me} plan-retrain --out {out} --eval {eval_dir} --train-root {train_root or '<6-9 폴더>'}"
        + (f" --checkpoint-root {six_two_root}" if six_two_root else "") + (" --tick-accel" if tick_accel else ""),
        f"{me} run --out {out} --subset gate --workers {workers} --python pypy3",
        f"{me} compat --out {out}                      # PASS여야 다음",
        f"{me} run --out {out} --subset {MAIN_SUBSET} --workers {workers} --python pypy3",
        f"{me} summarize-retrain --out {out} --mechanism {mechanism or '<(라) 폴더>'} --selected {selected or '<(나) 폴더>'}"])


def rule_commands_text(out: str, *, eval_dir: str, rule_dir: str, lag_dir: str, workers: int = 10,
                       tick_accel: bool = False) -> str:
    """진입에 강한 규칙 실험 명령 흐름 — 계획 → 관문 1 → compat → 본 65 → 요약."""
    me = "python3 experiments/rl_capture_followup.py"
    return "\n".join([
        f"{me} plan-rule --out {out} --eval {eval_dir} --rule-ref {rule_dir} --lag {lag_dir}" + (" --tick-accel" if tick_accel else ""),
        f"{me} run --out {out} --subset gate --workers {workers} --python pypy3",
        f"{me} compat --out {out}                      # PASS여야 다음",
        f"{me} run --out {out} --subset {MAIN_SUBSET} --workers {workers} --python pypy3",
        f"{me} summarize-rule --out {out}"])


def plan_text(plan: dict, workers=10) -> str:
    sub = plan["subsets"]
    lines = [f"계획 {plan['plan_kind']}: 작업 {len(plan['tasks'])}개 (관문 {len(sub['gate'])}, 본 {len(sub[MAIN_SUBSET])}) — "
             f"메뉴 {ev.plan_menu_name(plan)}, 틱 가속 플래그 "
             f"{'끔' if plan['tick_acceleration']['all_off'] else '**켬**'} {plan['tick_acceleration']['checked']}"]
    if plan["plan_kind"] == PLAN_KIND_MECH:
        it = plan["items"]
        lines.append(f"  항목: M6 = {it['names']['p2_on']} ({it['labels']['p2_on']}), OFF = {it['names']['p2_off']}, "
                     f"M1 = {it['names']['p1star']} ({it['labels']['p1star']})"
                     + ("" if it["names_match_prereg"] else "  ※ 사전 등록 표의 이름과 다르다 — 변경 기록 필요"))
        for t in plan["tasks"]:
            if t["seed"] == NEW_SEEDS[0]:
                lines.append(f"  {t['schedule_name']}: {t.get('schedule', '행동 없음')} d = {t.get('lag_us', 0) / 1e6:g} s")
    elif plan["plan_kind"] == PLAN_KIND_RETRAIN:
        for r in plan["runs"]:
            ch = ", ".join(f"{d['key']} {d['ref']!r}→{d['new']!r}" for d in r["config_diff"]["changed"])
            rt = ", ".join(f"{d['key']} {d['ref']!r}→{d['new']!r}" for d in r["config_diff"]["runtime"])
            lines.append(f"  {r['policy']} ↔ {r['pair']}: 80라운드 완료, final = round_080; 바뀐 것 {ch}; 실행 기록 {rt or '없음'}")
    elif plan["plan_kind"] == PLAN_KIND_RULE:
        it = plan["items"]
        lines.append(f"  규칙: {ev.RULE_COUNT_KEY} ≥ {ev.RULE_THRESHOLD} → {it['names']['off']} ({it['labels']['off']}), 아니면 "
                     f"rule-M1 = {it['names']['m1']} ({it['labels']['m1']}), rule-M6 = {it['names']['m6']} ({it['labels']['m6']})"
                     + ("" if it["labels_match_prereg"] else "  ※ 사전 등록 문구의 표기와 다르다 — 변경 기록 필요"))
        for t in plan["tasks"]:
            if t["seed"] == RULE_SEEDS[0]:
                what = (t["rule"] if t["kind"] == "rule" else "행동 없음" if t["kind"] == "P0"
                        else f"{t['schedule']} d = {t.get('lag_us', 0) / 1e6:g} s")
                lines.append(f"  {t['schedule_name']}: {what}")
        g = plan["subsets"]["gate"]
        lines.append(f"  관문 {g} ↔ " + ", ".join(r["path"] for t in plan["tasks"] if t["task_id"] in g for r in t["gate_references"]))
    else:
        lines.append(selection_text(plan["selection"]))
        bad = [w["policy"] for w in plan["weights_check"] if not w["equal"]]
        lines.append(f"  round_{LAST_ROUND:03d} = final: {'전부 같음' if not bad else '다름 ' + str(bad)}")
    lines.append(f"  예상(PyPy {workers} 워커): 관문 {ev.estimate_s(len(sub['gate']), workers) / 60:.0f}분, "
                 f"본 {ev.estimate_s(len(sub[MAIN_SUBSET]), workers) / 60:.0f}분")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan-mechanism", help="(라) 계획 (새 출력 폴더)")
    p.add_argument("--out", required=True)
    p.add_argument("--eval", required=True, help="6-3 RL 본 평가 폴더")
    p.add_argument("--lag", required=True, help="6-4 P2-지연 폴더")
    p.add_argument("--tick-accel", action="store_true", help="결정 164 틱 가속 세 플래그를 켠다(기본 끔 — 관문이 허용 조건)")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("plan-selected", help="(나) 계획 (CPython + numpy)")
    p.add_argument("--out", required=True)
    p.add_argument("--eval", required=True, help="6-3 RL 본 평가 폴더")
    p.add_argument("--checkpoint-root", default=None, help="6-2 학습 폴더(main_*_s*/ 위) — 기본은 6-3 계획의 체크포인트 경로")
    p.add_argument("--mechanism", default=None, help="(라) 폴더 — dry-run 명령 표시용")
    p.add_argument("--tick-accel", action="store_true", help="결정 164 틱 가속 세 플래그를 켠다(기본 끔 — 관문이 허용 조건)")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("plan-retrain", help="(마) 1단계 재학습 평가 계획 (CPython + numpy)")
    p.add_argument("--out", required=True)
    p.add_argument("--eval", required=True, help="6-3 RL 본 평가 폴더")
    p.add_argument("--train-root", required=True, help="(마) 재학습 폴더(main_dqn_s1…s10/ 위, 6-9)")
    p.add_argument("--checkpoint-root", default=None, help="6-2 학습 폴더(main_*_s*/ 위) — 기본은 6-3 계획의 체크포인트 경로")
    p.add_argument("--mechanism", default=None, help="(라) 폴더 — dry-run 명령 표시용")
    p.add_argument("--selected", default=None, help="(나) 폴더 — dry-run 명령 표시용")
    p.add_argument("--tick-accel", action="store_true", help="결정 164 틱 가속 세 플래그를 켠다(결정 167 — 관문이 허용 조건)")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("plan-rule", help="진입에 강한 규칙 실험 계획 (사전 등록 §4, 결정 170, 새 출력 폴더)")
    p.add_argument("--out", required=True)
    p.add_argument("--eval", required=True, help="6-3 RL 본 평가 폴더(항목 표기·S3 상한)")
    p.add_argument("--rule-ref", required=True, help="6-5 규칙 기준선 폴더(rule-M6 규칙·관문 기록)")
    p.add_argument("--lag", required=True, help="6-4 P2-지연 폴더(같은 S3 상한인지 확인)")
    p.add_argument("--tick-accel", action="store_true", help="결정 164 틱 가속 세 플래그를 켠다(사전 등록 §4 — 관문이 허용 조건)")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("select", help="(나) 선택 표만 (체크포인트 불필요)")
    p.add_argument("--eval", required=True)
    p.add_argument("--checkpoint-root", default=None)
    p = sub.add_parser("run", help="작업 실행 (eval_menu_rl_s3.run)")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p.add_argument("--subset", default=None)
    p.add_argument("--task-ids", default=None)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--python", default=None)
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("_task", help="틱 가속 켬 계획의 워커(run이 부른다)")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--task-id", required=True)
    p = sub.add_parser("compat", help="관문 대조")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p.add_argument("--task-ids", default=None, help="일부만(→ compat_partial.json, 배정을 열지 않음)")
    p = sub.add_parser("summarize-mechanism")
    p.add_argument("--out", required=True)
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("summarize-selected")
    p.add_argument("--out", required=True)
    p.add_argument("--mechanism", required=True, help="(라) 결과 폴더")
    p.add_argument("--bootstrap-reps", type=int, default=rc.BOOTSTRAP_REPS)
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("summarize-retrain", help="(마) 요약 — 주 가설 하나 + 보고만 하는 표")
    p.add_argument("--out", required=True)
    p.add_argument("--mechanism", required=True, help="(라) 결과 폴더")
    p.add_argument("--selected", required=True, help="(나) 결과 폴더((c) 마지막 정책 기록)")
    p.add_argument("--eval", default=None, help="6-3 폴더 — 기본은 계획의 linked.eval_dir")
    p.add_argument("--bootstrap-reps", type=int, default=rc.BOOTSTRAP_REPS)
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("summarize-rule", help="규칙 실험 요약 — 주 가설 하나 + 보고만 하는 표")
    p.add_argument("--out", required=True)
    p.add_argument("--overwrite", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "_task":
        return task_main(args.plan, args.out, args.task_id)
    if args.cmd == "plan-rule":
        plan = create_rule_plan(args.out, eval_dir=args.eval, rule_dir=args.rule_ref, lag_dir=args.lag, overwrite=args.overwrite,
                                dry_run=args.dry_run, tick_accel=args.tick_accel)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {ev.plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run:
            dirty = ev.sources_dirty() + followup_dirty()
            if dirty:
                print(f"주의: 커밋되지 않은 소스 {dirty} — 실제 계획은 거부한다")
            print("명령:\n" + rule_commands_text(args.out, eval_dir=args.eval, rule_dir=args.rule_ref, lag_dir=args.lag,
                                                workers=args.workers, tick_accel=args.tick_accel))
        return 0
    if args.cmd == "summarize-rule":
        s = summarize_rule(args.out, overwrite=args.overwrite)
        print(rule_markdown(s))
        return 0
    if args.cmd == "plan-retrain":
        cs.require_cpython("plan-retrain")
        plan = create_retrain_plan(args.out, eval_dir=args.eval, train_root=args.train_root,
                                   checkpoint_root=args.checkpoint_root, overwrite=args.overwrite, dry_run=args.dry_run,
                                   tick_accel=args.tick_accel)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {ev.plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run:
            dirty = ev.sources_dirty() + followup_dirty()
            if dirty:
                print(f"주의: 커밋되지 않은 소스 {dirty} — 실제 계획은 거부한다")
            print("명령:\n" + retrain_commands_text(args.out, eval_dir=args.eval, train_root=args.train_root,
                                                   mechanism=args.mechanism, selected=args.selected,
                                                   six_two_root=args.checkpoint_root, workers=args.workers,
                                                   tick_accel=args.tick_accel))
        return 0
    if args.cmd == "summarize-retrain":
        s = summarize_retrain(args.out, mechanism=args.mechanism, selected=args.selected, eval_dir=args.eval,
                              reps=args.bootstrap_reps, overwrite=args.overwrite)
        print(retrain_markdown(s))
        return 0
    if args.cmd in ("plan-mechanism", "plan-selected"):
        if args.cmd == "plan-mechanism":
            plan = create_mechanism_plan(args.out, eval_dir=args.eval, lag_dir=args.lag, overwrite=args.overwrite,
                                         dry_run=args.dry_run, tick_accel=args.tick_accel)
            cmds = commands_text(PLAN_KIND_MECH, args.out, eval_dir=args.eval, lag_dir=args.lag, workers=args.workers,
                                 tick_accel=args.tick_accel)
        else:
            cs.require_cpython("plan-selected")
            plan = create_selected_plan(args.out, eval_dir=args.eval, checkpoint_root=args.checkpoint_root,
                                        overwrite=args.overwrite, dry_run=args.dry_run, tick_accel=args.tick_accel)
            cmds = commands_text(PLAN_KIND_SEL, args.out, eval_dir=args.eval, checkpoint_root=args.checkpoint_root,
                                 mechanism=args.mechanism, workers=args.workers, tick_accel=args.tick_accel)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {ev.plan_sha(json.loads(cs.canonical(plan)))}")
        if args.dry_run:
            dirty = ev.sources_dirty() + followup_dirty()
            if dirty:
                print(f"주의: 커밋되지 않은 소스 {dirty} — 실제 계획은 거부한다")
            print("명령:\n" + cmds)
        return 0
    if args.cmd == "select":
        print(selection_text(selection_table(load_eval_plan(args.eval), args.checkpoint_root)))
        return 0
    if args.cmd == "run":
        plan_path = args.plan or str(Path(args.out) / ev.PLAN_JSON)
        res = run(plan_path, args.out, subset=args.subset, task_ids=args.task_ids, workers=args.workers, python=args.python,
                  retry_failed=args.retry_failed, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if not res.get("failed") else 1
    if args.cmd == "compat":
        ids = None if args.task_ids is None else [x.strip() for x in args.task_ids.split(",") if x.strip()]
        code, report = compat(args.plan or str(Path(args.out) / ev.PLAN_JSON), args.out, task_ids=ids)
        print(json.dumps(dict(status=report["status"], weights=(report["weights_check"] or {}).get("status"),
                              comparisons=[dict(task_id=c["task_id"], equal=c["equal"],
                                                differences=[d["field"] for r in c["references"] for d in r["differences"]])
                                           for c in report["comparisons"]]), ensure_ascii=False, indent=1))
        return code
    if args.cmd == "summarize-mechanism":
        s = summarize_mechanism(args.out, overwrite=args.overwrite)
        print(mechanism_markdown(s))
        return 0
    if args.cmd == "summarize-selected":
        s = summarize_selected(args.out, mechanism=args.mechanism, reps=args.bootstrap_reps, overwrite=args.overwrite)
        print(selected_markdown(s))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
