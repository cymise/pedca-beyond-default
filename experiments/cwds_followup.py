"""결정 47–51 — CWds 선별 후속 러너: AGILE LOW 분해(B)와 메뉴 v2 새 항목의 독립 seed 확인(C).

무엇을 하나
-----------
- **B(결정 48)**: M4에 AGILE LOW의 두 요소를 하나씩만 바꾼 두 항목 × 조건 9 × seed 1–3 = 54회.
  - `B-BE5`: 일반 EDCA BE AIFSN 3 → 5(STA·AP, AGILE이 거는 방식 그대로). 나머지는 M4.
  - `B-PA3`: P-EDCA AIFSN 3 + DS-CTS 슬롯 3 + DSr(호환 플래그 `legacy_ds_slot_aifsn`) — AGILE LOW의 P-EDCA 요소
    그대로. EDCA AIFSN은 VO 2/BE 3.
- **C(결정 49, 결정 47 보탬)**: seed 4–8, 최선을 다시 고르지 않는다(결정 20 방식). 사전 등록 비교쌍 다섯
  (M1 − M4 × 2조건, M2 − 그 조건 기준 최선 × 3조건) 50회 + VO12·BE12 펼쳐 넣기 QSRC 3 5회 = 55회.
- **관문(`gate`) 8회** — 계획 순서 맨 앞, `compat`가 PASS여야 나머지를 돌린다:
  - 재조합 6: B와 **같은 기전**으로 두 요소를 다 남긴 `B-BE5-PA3` × 조건 2 × seed 1–3. 선별의 AGILE-LOW 기록과
    지문·주 지표·궤적에서 나온 모든 값이 정확히 같아야 한다.
  - 선별 재실행 2: 선별 작업(M1 16000 B·M2 160 B, seed 1)을 이 러너로 다시 돌려 선별 기록과 정확히 같아야 한다
    (C의 적용 경로 = 선별 경로, 그 사이 시뮬레이터·측정이 바뀌지 않았음).
- **워밍업 대조 묶음 `warmup-control` 27회(결정 50: 돌린다 — 인자 없는 `run` 밖의 이름 붙은 묶음, 기본 실행 바로 뒤
  `run --subset warmup-control`)**: `B-0` = 워밍업만 AGILE LOW이고 측정 구간은 M4 값. B 항목 − M4 비교에 섞인 워밍업
  차이의 크기를 잰다(아래 "워밍업"). 관문 밖 작업이라 `compat` PASS 뒤에만 배정된다(B·C와 같다).

B의 적용 기전 — 왜 이렇게 했나
-------------------------------
AGILE은 설정 단계에서 켠다(F7: t = 0부터). 같은 방식으로 B 항목을 켜는 길은 하네스가 막는다.
1. `BssConfig.__post_init__` → `apply_agile_mode()`가 그 BSS의 `agile_mode` 표(OFF·HIGH·LOW) 값으로 EDCA AIFSN
   (`ap_edca` 포함)·P-EDCA AIFSN·DS-CTS 호환 플래그를 다시 밀고, env.reset이 BSS 사본을 뜰 때 또 민다. 그래서 표 밖
   조합(BE 5 + P-EDCA 2, BE 3 + P-EDCA 3)은 설정 단계에 넣을 수 없고, 설정 뒤 주입은 `ScenarioSpec.check_config`(D1)가
   거부한다(env가 되돌리므로).
2. 호환 플래그 `legacy_ds_slot_aifsn`은 `ParamAction`으로 바꿀 수 없다(`PEDCA_ACTION_KEYS` 밖). 켜는 경로는 AGILE LOW
   둘뿐이다 — 설정 단계 `BssConfig(agile_mode=LOW)`, 또는 실행 중 enum 행동 `Action.LOW`(`Simulator.apply_agile_mode`).
   enum 행동은 BE AIFSN 5까지 함께 걸고 한 결정에 행동은 하나뿐이라(BE만 되돌리려면 다음 창의 두 번째 행동이 필요),
   측정 구간 처음부터 B-PA3 값이 되는 길은 설정 단계 AGILE LOW에서 출발하는 것뿐이다.

그래서 **B 계열 전부(B-BE5·B-PA3·재조합 B-BE5-PA3·선택 B-0)를 같은 기전**에 둔다.
- 설정 = 선별 AGILE-LOW와 같은 빌더(`cwds_screen.build_scenario`, 명시형 `BssConfig(agile_mode=LOW)`, t = 0부터).
- 1 s 첫 결정에 **범위 지정 행동 하나**: BSS 범위 `ParamAction(pedca=M4 여섯 필드(aifsn만 항목 값), edca={"aifsn":
  {VO, BE}})` + AP STA 범위 `ParamAction(edca={"aifsn": {VO, BE}})`. AP는 `ap_edca`(1144r1 AP CW 15/63)를 써서 BSS
  EDCA 행동이 닿지 않으므로(GUIDE §5d 우선순위 규칙) STA 범위로 따로 준다. 네 항목은 값 두 개(P-EDCA AIFSN, EDCA BE
  AIFSN)만 다르고 행동 모양이 같다.
- 결과: 항목에 남는 AGILE LOW 요소는 AGILE과 똑같이 설정 단계(t = 0)에 걸리고, 떼는 요소만 1 s에 M4 값으로 돌아간다.
  측정 구간 [1 s, 18 s)의 실효 파라미터는 정의 그대로이고 창마다 확인한다(STA = BSS 뷰, AP = 자기 뷰).
- 재조합(B-BE5-PA3)은 같은 행동으로 이미 걸린 값을 다시 넣는다. 선별 AGILE-LOW와 지문까지 같으면 "행동을 적용하는
  것 자체는 궤적을 바꾸지 않는다(난수를 뽑지 않고 백오프·CW를 건드리지 않는다 — `Simulator.apply_params` 규칙 3)"가
  실측으로 확인되고, 따라서 B-BE5·B-PA3의 차이는 바뀐 값에서만 온다.

버린 대안: (가) 기본 설정 + 1 s `ParamAction`(BE 5 / P-EDCA AIFSN 3) — B-PA3의 DS-CTS 슬롯이 표준 2 + DSr로 남아 AGILE
LOW의 P-EDCA 요소가 아니고, 워밍업이 달라 재조합이 정확히 맞을 수 없다. (나) `BssConfig`를 상속해 `apply_agile_mode`를
바꾼 설정 — 시뮬레이터 설정의 의미를 실험 코드에서 바꾸는 것이라(사실상 시뮬레이터 변경) 쓰지 않았다. (다) 설정 뒤 주입
(`oracle_grid.inject_pedca` 방식) — env가 되돌리고 하네스가 거부한다.

워밍업 [0, 1 s)과 측정 구간 [1 s, 18 s)의 값
---------------------------------------------
| 항목 | 워밍업 | 측정 구간 |
|---|---|---|
| B-BE5 | AGILE LOW | EDCA VO 2/BE 5(STA·AP), P-EDCA = M4(AIFSN 2), DS-CTS 2 + DSr |
| B-PA3 | AGILE LOW | EDCA VO 2/BE 3(STA·AP), P-EDCA AIFSN 3 + 나머지 M4, DS-CTS 3 + DSr |
| B-BE5-PA3 | AGILE LOW | AGILE LOW(같은 값 재적용) |
| B-0(선택) | AGILE LOW | M4(EDCA VO 2/BE 3, P-EDCA AIFSN 2, DS-CTS 2 + DSr) |
| C 항목·선별 비AGILE 항목 | 기본값(= M4 값) | 항목 값(1 s `ParamAction`, 선별과 같음) |
| 선별 AGILE-LOW | AGILE LOW | AGILE LOW |

- B 계열의 호환 플래그는 설정 단계에서 켜진 채 끝까지 간다(행동으로 못 바꾼다). P-EDCA AIFSN이 2인 B-BE5·B-0에서는
  DS-CTS 슬롯 base = AIFSN = 2라 표준(2 + DSr)과 동작이 같다(`STA._pedca_aifsn_effective`). 실행마다 실효 base를 확인한다.
- **B 항목 − AGILE-LOW는 워밍업이 같다.** B 항목 − M4는 선별의 AGILE-LOW − M4와 같은 워밍업 차이(F7)를 안고 있다.
  그 크기는 워밍업 대조 묶음 `B-0` − M4로 잰다(결정 50).
- 1 s 경계에 진행 중인 경쟁 상태: `apply_params`는 백오프·CW를 건드리지 않고 다음 추첨부터 반영하며, 1 s에 short
  contention 중인 AC_VO는 그 경쟁이 끝날 때까지 이전 P-EDCA AIFSN으로 돈다(`STA.reload_edca_params`의 백업 규칙). 선별의
  모든 1 s `ParamAction` 항목과 같은 규칙이다.

측정 — 선별과 같다
------------------
에피소드 18 s, 워밍업 1 s(창 하나), 측정 17 s. 주 지표 = 최악 VO STA 조각 p95(16000 B는 실험 E·F 코호트, 160 B는 하네스
구간 KPI), BE 성공 모델 바이트(결정 44), BE TXOP 시도 수(보고만), DS-CTS 수신 이벤트(결정 35), `rl_series` 부가 파일.
C 항목은 `cwds_screen.measure`를 그대로 부른다. B 계열은 `cwds_screen.measure`의 **코드 객체를 그대로** 쓰되 전역 이름
넷(`build_scenario`·`_policy_spec`·`_check_params`·`is_standard_item`)만 이 모듈의 함수로 묶어 다시 만든다(`_MEASURE_B`) —
측정 코드를 복사하지 않아 선별과 갈라질 수 없다. 선별 러너 파일은 바꾸지 않는다(그 계획이 SHA를 고정한다).

통계(CPython만, 결정 42)
------------------------
- B: seed 1–3 같은 seed 짝 차이, CI95는 `cwds_screen.paired_ci`(Student t df = 2).
- C: seed 4–8 짝 차이, CI95는 Student t df = 4(`T95_DF4`). 분류(결정 49·51, 결과 전 고정, 네 칸이 모든 경우를 덮는다):
  선택 단계(seed 1–3 평균 차이)와 같은 방향이고 CI95가 0 밖 = '재현', 같은 방향이나 0 포함 = '방향만', 반대 방향이고
  0 밖 = '반대', 반대 방향이고 0 포함 또는 평균 차이가 정확히 0 = '불확정'(결정 51). 선택 단계 평균 차이가 정확히 0이면
  견줄 방향이 없으므로 이것도 '불확정'으로 둔다(결정 51의 "평균 차이 정확히 0"을 두 단계 모두에 읽음).
- BE: 비 = 항목 BE 성공 바이트 평균 / 기준 평균, seed별 비, 그리고 같은 seed 짝 BE 바이트 차이의 CI95("BE 비의 짝 CI"를
  바이트 차이 CI로 읽음 — 결정 47 행의 표기 "BE −3.2 MB (−8.7, +2.3)"와 같은 형식).
- 결정 47 맞바꿈 표(VO12·BE12 펼쳐 넣기의 M4·M1·QSRC 3): 항목별 p95·BE 바이트(CI95)·BE Mbps와 쌍별 짝 차이 CI95. 크기
  보고라 결정 49 분류는 붙이지 않는다(선택 단계 seed 1–3 값은 참고로 싣는다).

명령
----
`plan` → `run --subset gate` → `compat` → `run`(B·C) → `run --subset warmup-control`(결정 50) →
`run --subset cpython-crosscheck`(CPython, 다른 폴더) → `crosscheck` → `summarize` → `audit`. 정확한 명령은 experiments/README.md "CWds 후속 — AGILE LOW 분해·독립 seed (결정
47–49)". `run`은 PyPy에서도 돈다. `compat`·`crosscheck`·`summarize`·`audit`는 CPython에서만 돈다. 선별 기록(계획·결과
폴더·`summary45/summary.json`)은 CLI 인자로 받고 **읽기만** 한다.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`(역시 표준 라이브러리만)만 import한다.

메뉴 v3 (결정 135 ①, 2026-11-23): 위의 M1·M2·C1–C5·선별 재실행은 메뉴 v2(13 µs) 판이다. 새 계획의 기본은 `plan --menu v3` — 표준 타이밍 재선별(재실행 4-4)의
메뉴(M1 = M8 + CWds 2, M2 없음)에 결정 49 규칙을 글자 그대로 적용한 비교쌍 셋(`PAIRS_V3`: C1·C2 = M1 − M4, C3 = 160 B VO12·BE0 M1 − M7 — 해석),
선별 재실행 = M1의 16000 B·160 B 두 조건, QSRC 3은 그대로. 계획 설계의 `menu`가 판을 고정하고(없으면 v2), summarize·audit·묶음 완료가 그 판을 따른다.
"""
from __future__ import annotations

import argparse
import csv
import functools
import hashlib
import io
import json
import math
import os
from pathlib import Path
import socket
from statistics import mean, stdev
import subprocess
import sys
import time
import traceback
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만, 파일은 바꾸지 않는다)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

#: 완료 기록 형식 — `cwds_screen.validate_completion`·`load_records`를 그대로 쓰므로 같은 값이어야 한다.
FORMAT = cs.FORMAT
EXPERIMENT = "cwds_followup"
#: 이 러너가 구현하는 저자 결정(DECISIONS.md 47·48·49·50·51, 2026-11-05). 맥락: 35·41·42·44·45·46.
#: 50 = 워밍업 대조 묶음 `warmup-control`을 돌린다, 51 = 결정 49 분류에 '불확정'을 더해 네 칸.
DECISIONS = ["47", "48", "49", "50", "51"]
CONTEXT_DECISIONS = ["35", "41", "42", "44", "45", "46"]
#: 결정 48: 선별과 같은 seed(분해 결과를 선별 AGILE-LOW·M4 기록과 같은 seed 짝으로 비교).
SEEDS_B = cs.SEEDS
#: 결정 49: 독립 seed 4–8(결정 20 방식).
SEEDS_C = (4, 5, 6, 7, 8)
EPISODE_US = cs.EPISODE_US
WARMUP_US = cs.WARMUP_US
#: 측정 구간 길이 [1 s, 18 s) — BE 처리율(Mbps) 환산용.
MEASURE_US = EPISODE_US - WARMUP_US
#: Student t 0.975 분위, df = 4(seed 5개 짝 차이). scipy.stats.t.ppf(0.975, 4)와 같은 값이고 닫힌 꼴
#: F(t) = 1/2 + x(3 − x²)/4, x = t/√(t² + 4)로 1e-14 안에서 확인했다. 예전 n = 5 스크립트(s3_stage1·density_seed48)는
#: 반올림한 2.776을 썼다(CI 반폭 상대 차 1.6e-4).
T95_DF4 = 2.7764451051977987
T95 = {3: cs.T95_DF2, 5: T95_DF4}
#: 단일 BSS의 AP 노드 id(로컬 0, BSS 0). 실행마다 `captured["ap_ids"] == [AP_ID]`를 확인한다.
AP_ID = 0
HEX64 = cs.HEX64

M1 = cs.variant_label(cs.M4, "ds2")   # a2_cw7-7_ds2_p1_q2 — 메뉴 v2 M1(결정 45·46)
M2 = cs.variant_label(cs.M6, "ds2")   # a2_cw3-7_ds2_p4_q1 — 메뉴 v2 M2
M8 = cs.BUNDLE
AGILE_LOW = "AGILE-LOW"
AGILE_LOW_TABLE = cs.AGILE_EXPECTED[AGILE_LOW]
#: M4 = D2.0 Table 37-1 기본값(AC_VO 행) = 표기 a2_cw7-7_ds0_p1_q2. `parse_combo_label(cs.M4)`와 같음을 시험이 고정한다.
M4_PEDCA = dict(aifsn=2, cwmin=7, cwmax=7, cwds=0, psrc_threshold=1, qsrc_threshold=2)
#: AGILE OFF 표(`BssConfig.apply_agile_mode`) = M4 실행의 EDCA AIFSN(STA·AP).
EDCA_OFF_AIFSN = {"VO": 2, "BE": 3}
#: 표준 DS-CTS 슬롯 AIFSN base(§37.2.2 ¶2, `pedca_sim.config.PEDCA_DS_SLOT_AIFSN`).
DS_SLOT_BASE_STANDARD = 2


def _b_item(be_aifsn, pedca_aifsn, *, components, role, standard_measured):
    """B 계열 항목 하나의 측정 구간 값. 워밍업은 전부 AGILE LOW(`B_WARMUP`)."""
    return dict(
        components=list(components), role=role,
        edca_aifsn={"VO": EDCA_OFF_AIFSN["VO"], "BE": be_aifsn},
        pedca={**M4_PEDCA, "aifsn": pedca_aifsn},
        legacy_ds_slot_aifsn=True,  # 설정 단계 AGILE LOW가 켜고 행동으로는 바뀌지 않는다
        ds_cts_slot_base_aifsn=pedca_aifsn,  # 플래그가 켜져 있으면 base = P-EDCA AIFSN
        standard_measured=standard_measured,
    )


#: B 계열(결정 48). 값의 근거: BE 5·P-EDCA 3·DS-CTS 3 + DSr = AGILE LOW 표(`AgileMode`, AGILE 논문 Table 2),
#: 나머지 = M4(Table 37-1). `standard_measured` = 측정 구간 값이 §9.4.2.27·§9.4.2.360.3 인코딩 안인가(P-EDCA AIFSN 3은
#: reserved). 워밍업(AGILE LOW)은 모두 표준 밖이다.
B_ITEMS = {
    "B-BE5": _b_item(5, 2, components=["BE5"], role="decomposition", standard_measured=True),
    "B-PA3": _b_item(3, 3, components=["PA3"], role="decomposition", standard_measured=False),
    "B-BE5-PA3": _b_item(5, 3, components=["BE5", "PA3"], role="recomposition", standard_measured=False),
    "B-0": _b_item(3, 2, components=[], role="warmup_control", standard_measured=True),
}
B_DECOMP = ("B-BE5", "B-PA3")
B_RECOMP = "B-BE5-PA3"
B_CONTROL = "B-0"
B_WARMUP = dict(edca_aifsn=dict(AGILE_LOW_TABLE["edca_aifsn"]), pedca_aifsn=AGILE_LOW_TABLE["pedca_aifsn"],
                legacy_ds_slot_aifsn=AGILE_LOW_TABLE["legacy_ds_slot_aifsn"])
#: 재조합 점검 조건 — 16000 B·160 B 측정 경로를 하나씩, 둘 다 BE가 있고 선별에서 AGILE LOW가 메뉴 v2 최선보다
#: 좋았던 조건(RESULTS-cwds-screen §4: +16.0 %·+15.2 %).
RECOMP_CONDITIONS = ("16000B-vo12_be12-burst", "160B-vo4_be12-native")
#: 선별 재실행 — 선별 작업을 이 러너로 다시 돌린다(16000 B·160 B 경로 하나씩, C의 항목, seed 1).
REPLAY_SPECS = (
    dict(condition="16000B-vo12_be12-spread", item=M1, seed=1),
    dict(condition="160B-vo12_be12-native", item=M2, seed=1),
)
#: 결정 49 사전 등록 비교쌍(item − reference). reference = 그 조건의 기준 최선(결정 41 ①) — summarize가 선별
#: `summary45`의 `rule45.baseline`·`final_menu_best`와 같은지 확인한다.
PAIRS = (
    dict(pair="C1", condition="16000B-vo12_be12-spread", item=M1, reference=cs.M4),
    dict(pair="C2", condition="16000B-vo12_be0-spread", item=M1, reference=cs.M4),
    dict(pair="C3", condition="16000B-vo4_be12-spread", item=M2, reference=cs.M6),
    dict(pair="C4", condition="16000B-vo12_be12-burst", item=M2, reference=M8),
    dict(pair="C5", condition="160B-vo12_be12-native", item=M2, reference=M8),
)
#: 결정 47: VO12·BE12 펼쳐 넣기의 지연·BE 맞바꿈 표(M4·M1·QSRC 3) — QSRC 3 seed 4–8을 C에 보탠다.
TRADEOFF = dict(condition="16000B-vo12_be12-spread", items=[cs.M4, M1, cs.QSRC3],
                pairs=[[M1, cs.M4], [cs.QSRC3, cs.M4], [M1, cs.QSRC3]])
#: CPython 교차 확인 3개(결정 42 방식) — B-BE5 하나, B-PA3 하나, C 하나.
CROSSCHECK_SPECS = (
    dict(condition="16000B-vo4_be12-spread", item="B-BE5", seed=2),
    dict(condition="160B-vo12_be12-native", item="B-PA3", seed=3),
    dict(condition="16000B-vo12_be12-spread", item=M1, seed=4),
)

# ----------------------------------------------------------------------
# 메뉴 v3(표준 타이밍 재선별, 결정 135 ①, 2026-11-23) — 위의 M1·M2·REPLAY_SPECS·PAIRS·TRADEOFF·CROSSCHECK_SPECS는 메뉴 v2(13 µs) 판이다.
# ----------------------------------------------------------------------
#: 메뉴 v3 M1 = 재시도 묶음(M8) + CWds 2 — 표준 타이밍 재선별(재실행 4-4)의 유일한 편입 항목. 메뉴 v3에는 M2가 없다.
M1_V3 = cs.variant_label(M8, "ds2")   # a2_cw7-7_ds2_p4_q1
#: 선별 재실행(메뉴 v3) — 16000 B·160 B 경로 하나씩, C의 항목(M1), seed 1. 160 B 조건은 M1이 메뉴 최선인 유일한 160 B 조건(C3).
REPLAY_SPECS_V3 = (
    dict(condition="16000B-vo12_be12-spread", item=M1_V3, seed=1),
    dict(condition="160B-vo12_be0-native", item=M1_V3, seed=1),
)
#: 결정 49 규칙("새 항목이 최종 메뉴 최선인 조건에서 그 조건의 기준 최선과 비교")을 재실행 4-4 `rule45`에 글자 그대로 적용한 비교쌍
#: (해석 — 결정 135 ①이 맡긴 "비교쌍을 함께 바꾼다"): M1이 최종 메뉴 최선인 조건 셋. C3(160 B VO12·BE0)은 선별 이득이 약 0 %
#: (596.72 대 596.83 µs)이지만 규칙에 해당해 넣었다. M2가 없어 메뉴 v2의 M2 쌍 셋은 없다.
PAIRS_V3 = (
    dict(pair="C1", condition="16000B-vo12_be12-spread", item=M1_V3, reference=cs.M4),
    dict(pair="C2", condition="16000B-vo12_be0-spread", item=M1_V3, reference=cs.M4),
    dict(pair="C3", condition="160B-vo12_be0-native", item=M1_V3, reference=cs.M7),
)
#: 결정 47 맞바꿈 표(메뉴 v3) — QSRC 3은 그대로 16000 B VO12·BE12 펼쳐 넣기에 보탠다.
TRADEOFF_V3 = dict(condition="16000B-vo12_be12-spread", items=[cs.M4, M1_V3, cs.QSRC3],
                   pairs=[[M1_V3, cs.M4], [cs.QSRC3, cs.M4], [M1_V3, cs.QSRC3]])
CROSSCHECK_SPECS_V3 = (
    dict(condition="16000B-vo4_be12-spread", item="B-BE5", seed=2),
    dict(condition="160B-vo12_be12-native", item="B-PA3", seed=3),
    dict(condition="16000B-vo12_be12-spread", item=M1_V3, seed=4),
)
#: 메뉴 판 → C·관문 사양. 계획 설계의 `menu`(없으면 "v2" — 결정 135 전 계획). 새 계획의 기본은 "v3"(`plan --menu`).
MENU_SPECS = {
    "v2": dict(replay=REPLAY_SPECS, pairs=PAIRS, tradeoff=TRADEOFF, crosscheck=CROSSCHECK_SPECS),
    "v3": dict(replay=REPLAY_SPECS_V3, pairs=PAIRS_V3, tradeoff=TRADEOFF_V3, crosscheck=CROSSCHECK_SPECS_V3),
}
DEFAULT_MENU = "v3"


def menu_specs(menu: str) -> dict:
    if menu not in MENU_SPECS:
        raise ValueError(f"메뉴 판 {menu!r}는 {sorted(MENU_SPECS)} 중 하나여야 한다")
    return MENU_SPECS[menu]


def plan_menu(plan) -> str:
    """계획의 메뉴 판 — 설계에 `menu`가 없으면 "v2"(결정 135 전 계획)."""
    menu = (plan.get("design") or {}).get("menu", "v2")
    menu_specs(menu)
    return menu
#: B 분해 칸(같은 seed마다 더하는 항목 − 빼는 항목). 인과가 아니라 차이의 정의다. 워밍업: AGILE-LOW·B 계열은
#: AGILE LOW, M4는 기본값 — "same_warmup" 칸만 워밍업이 같다.
DECOMP_TERMS = {
    "total_agile_low_minus_m4": [[AGILE_LOW], [cs.M4]],
    "be5_alone_vs_m4": [["B-BE5"], [cs.M4]],
    "pa3_alone_vs_m4": [["B-PA3"], [cs.M4]],
    "be5_given_pa3_same_warmup": [[AGILE_LOW], ["B-PA3"]],
    "pa3_given_be5_same_warmup": [[AGILE_LOW], ["B-BE5"]],
    "interaction_vs_m4": [[AGILE_LOW, cs.M4], ["B-BE5", "B-PA3"]],
}
#: 워밍업 대조 묶음 `warmup-control`(B-0, 결정 50)이 있을 때만 더하는 칸 — 워밍업이 같은 2×2.
DECOMP_TERMS_CONTROL = {
    "warmup_offset_b0_minus_m4": [["B-0"], [cs.M4]],
    "be5_alone_same_warmup": [["B-BE5"], ["B-0"]],
    "pa3_alone_same_warmup": [["B-PA3"], ["B-0"]],
    "interaction_same_warmup": [[AGILE_LOW, "B-0"], ["B-BE5", "B-PA3"]],
}
#: 결정 49·51 분류(결과 전 고정) — 네 칸이 모든 경우를 덮는다.
CLASS_REPRODUCED = "재현"
CLASS_DIRECTION_ONLY = "방향만"
CLASS_OPPOSITE = "반대"
CLASS_UNDETERMINED = "불확정"
CLASSES = (CLASS_REPRODUCED, CLASS_DIRECTION_ONLY, CLASS_UNDETERMINED, CLASS_OPPOSITE)
#: 재조합 비교에서 빼는 KPI — 행동 수(재조합 1, AGILE-LOW 0)만 다르고 궤적과 무관하다.
ACTION_KPI_KEYS = ("actions_applied",)
#: 재조합 비교에서 궤적·설정 단계 값으로 대조하는 결과 필드(`cwds_screen.measure` 결과 키).
RECOMP_FIELDS = ("fingerprint", "primary", "secondary", "be", "mechanism", "measurement", "event_summary",
                 "input_sha256", "epoch_payload_sha256", "trace", "active", "final_pedca_params", "config_summary",
                 "scenario", "seed", "episode_us", "window_us", "num_windows", "phase_label", "condition")
#: RL 부가 파일에서 실행 식별만 다른 키.
RL_IDENTITY_KEYS = ("task_id", "task_key")
SUMMARY_DIR = "summary"
#: audit가 확인하는 메뉴 판별 작업 수(관문 check, 본실험 production, 워밍업 대조 control) — `enumerate_tasks`와 같음을 시험이 고정.
AUDIT_TASK_COUNTS = {"v2": (8, 109, 27), "v3": (8, 89, 27)}
NAMES = {cs.M3: "M3", cs.M4: "M4", cs.M6: "M6", cs.M7: "M7", M8: "M8", M1: "M1", M2: "M2", cs.QSRC3: "QSRC 3",
         M1_V3: "M1"}  # 두 메뉴의 M1은 다른 조합(표기가 겹치지 않는다)
#: `cwds_screen.measure`에서 B 계열용으로 바꿔 묶는 전역 이름(시험이 그 코드가 이 이름을 실제로 부르는지 고정한다).
REBOUND_NAMES = ("build_scenario", "_policy_spec", "_check_params", "is_standard_item")


def name_of(label) -> str:
    return NAMES.get(label, label)


def warmup_of(label) -> str:
    """워밍업 [0, 1 s)의 설정: B 계열·AGILE-LOW = AGILE LOW, 나머지(1 s ParamAction 항목) = 기본값(= M4 값)."""
    return "AGILE-LOW" if label in B_ITEMS or label == AGILE_LOW else "default"


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이 만든다
# ======================================================================
def _conditions() -> dict:
    return {cs.condition_key(c): c for c in cs.conditions()}


def _task(kind, group, part, cond, item, seed) -> dict:
    mode = "b_family" if item in B_ITEMS else "param"
    if mode == "param":
        cs.label_ds(item)  # 표기 확인(메뉴 표기만 1 s ParamAction으로 돈다)
    return dict(kind=kind, group=group, part=part, size=cond["size"], composition=cond["composition"],
                arrival=cond["arrival"], be_mode=cond["be_mode"], condition=cs.condition_key(cond), item=item,
                mode=mode, seed=seed, episode_us=EPISODE_US, warmup_us=WARMUP_US)


def enumerate_tasks(menu: str = DEFAULT_MENU) -> list[dict]:
    """관문 8(선별 재실행 2 → 재조합 6) → B 54 → C(메뉴 v2 55, 메뉴 v3 35) → 워밍업 대조 B-0 27(결정 50). 순서가 곧 배정 순서다."""
    spec_set = menu_specs(menu)
    conds = _conditions()
    tasks = []
    for spec in spec_set["replay"]:
        tasks.append(_task("check", "replay", "check", conds[spec["condition"]], spec["item"], spec["seed"]))
    for c in RECOMP_CONDITIONS:
        for seed in SEEDS_B:
            tasks.append(_task("check", "recomp", "check", conds[c], B_RECOMP, seed))
    for cond in conds.values():
        for item in B_DECOMP:
            for seed in SEEDS_B:
                tasks.append(_task("production", "decomp", "B", cond, item, seed))
    for pair in spec_set["pairs"]:
        for item in (pair["item"], pair["reference"]):
            for seed in SEEDS_C:
                tasks.append(_task("production", "indep", "C", conds[pair["condition"]], item, seed))
    for seed in SEEDS_C:
        tasks.append(_task("production", "indep", "C", conds[spec_set["tradeoff"]["condition"]], cs.QSRC3, seed))
    for cond in conds.values():
        for seed in SEEDS_B:
            tasks.append(_task("control", "warmup_control", "B", cond, B_CONTROL, seed))
    keys = [(t["kind"], t["condition"], t["item"], t["seed"]) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("작업 목록에 같은 (종류, 조건, 항목, seed)가 둘 있다")
    for index, task in enumerate(tasks):
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"task-{index:03d}"
    return tasks


def subsets(tasks, menu: str = DEFAULT_MENU) -> dict:
    """이름 붙은 작업 묶음. `default`(인자 없는 `run`) = 관문 8 + B 54 + C. `warmup-control`(B-0 27)은 결정 50으로
    돌리지만 인자 없는 `run` 밖의 이름 붙은 묶음으로 둔다(기본 실행 바로 뒤 `--subset warmup-control`)."""
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    cross = []
    for spec in menu_specs(menu)["crosscheck"]:
        match = ids(lambda t: t["kind"] == "production"
                    and (t["condition"], t["item"], t["seed"]) == (spec["condition"], spec["item"], spec["seed"]))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    return {"gate": ids(lambda t: t["kind"] == "check"),
            "default": ids(lambda t: t["kind"] in ("check", "production")),
            "part-b": ids(lambda t: t["group"] == "decomp"),
            "part-c": ids(lambda t: t["group"] == "indep"),
            "cpython-crosscheck": cross,
            "warmup-control": ids(lambda t: t["group"] == "warmup_control")}


def design(menu: str = DEFAULT_MENU) -> dict:
    """계획에 고정하는 정의·규칙(결과 전 등록). summarize·audit가 이 값과 모듈 상수를 대조한다. 메뉴 v2 판은 결정 135 전 계획과
    글자 그대로 같은 값, 메뉴 v3 판은 `menu`·`pair_rule`이 더해지고 사양이 메뉴 v3 것이다."""
    spec_set = menu_specs(menu)
    extra = {} if menu == "v2" else dict(
        menu=menu, menu_v3=dict(M1=M1_V3, M2=None, M3=cs.M3, M4=cs.M4, M5=None, M6=cs.M6, M7=cs.M7, M8=M8),
        pair_rule=("decision 49 applied literally to the standard-timing re-screen (rerun 4-4 summary45 rule45): the new "
                   "item M1 vs the condition's baseline best in every condition where M1 is the final-menu best "
                   "(interpretation, decision 135 (1)); decision 47 QSRC 3 kept in 16000 B VO12-BE12 spread"))
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS), **extra,
        conditions=[cs.condition_key(c) for c in cs.conditions()],
        seeds_b=list(SEEDS_B), seeds_c=list(SEEDS_C), episode_us=EPISODE_US, warmup_us=WARMUP_US,
        measure_us=MEASURE_US, rl_bin_us=cs.BIN_US,
        b_items=B_ITEMS, b_warmup=B_WARMUP,
        b_mechanism=("config-time explicit BssConfig(agile_mode=LOW) via cwds_screen.build_scenario (as the screen "
                     "AGILE-LOW, from t=0) + one scoped action at the first decision (1 s): bss {0: ParamAction(pedca="
                     "M4 six fields with the item's aifsn, edca={'aifsn': {VO, BE}})}, sta {AP: ParamAction(edca={'aifsn': "
                     "{VO, BE}})}; legacy_ds_slot_aifsn stays True (not an action key)"),
        recomposition=dict(item=B_RECOMP, conditions=list(RECOMP_CONDITIONS), seeds=list(SEEDS_B),
                           target="screen AGILE-LOW record of the same condition and seed",
                           rule=("exact (sum-derived floats rel 1e-12): " + ", ".join(RECOMP_FIELDS)
                                 + "; kpi and phase_kpi except " + ", ".join(ACTION_KPI_KEYS)
                                 + "; rl_series except " + ", ".join(RL_IDENTITY_KEYS + ("item", "mode")))),
        replay=dict(specs=list(spec_set["replay"]), rule=("screen task re-run through this runner: result except 'task' "
                                                    "and rl_series except task_id/task_key exact (sum-derived floats "
                                                    "rel 1e-12)")),
        b_comparisons=("per condition: each B item and AGILE-LOW vs M4; AGILE-LOW vs B-PA3 and vs B-BE5 (same "
                       "warmup); with warmup-control also B-BE5 and B-PA3 vs B-0; each of B items, AGILE-LOW, M4 vs the "
                       "menu v2 best of the condition (duplicates dropped)"),
        decomposition=dict(terms=DECOMP_TERMS, control_terms=DECOMP_TERMS_CONTROL,
                           note="per-seed sum(plus) - sum(minus); differences and CI95 only, no causal claim"),
        pairs=list(spec_set["pairs"]), tradeoff=spec_set["tradeoff"],
        tradeoff_note=("decision 47 table: seeds 4-8 p95 and BE bytes per item with CI95, pairwise paired CI95, BE Mbps "
                       "= bytes * 8 / measure_us; seed 1-3 values for reference; no decision 49 classification"),
        classification=dict(
            selection_direction="sign of the seed 1-3 mean paired difference (item - reference) from the screen records",
            reproduced=f"{CLASS_REPRODUCED}: same direction as selection AND seed 4-8 paired CI95 excludes 0",
            direction_only=f"{CLASS_DIRECTION_ONLY}: same direction AND CI95 includes 0",
            opposite=f"{CLASS_OPPOSITE}: opposite direction AND CI95 excludes 0",
            undetermined=(f"{CLASS_UNDETERMINED} (decision 51): opposite direction AND CI95 includes 0, OR a mean "
                          "difference of exactly 0 (seed 4-8, or the selection stage: no direction to compare)"),
            labels=list(CLASSES), exhaustive="every case gets exactly one of the four labels (decision 51)",
            threshold_note="decision 49: the 10 % gate is an inclusion rule; gain % is reported as size only"),
        gain_pct="(reference_mean - item_mean) / reference_mean * 100 (positive = item lower p95)",
        delta="paired seed difference item - reference (us); CI95 Student t: df=2 (seeds 1-3, cwds_screen.paired_ci), "
              "df=4 (seeds 4-8)",
        t95_df2=cs.T95_DF2, t95_df4=T95_DF4,
        be_metric="BE success model bytes (STA+AP) in [warmup, episode) (decision 44, same as the screen)",
        be_ratio="mean(item BE bytes) / mean(reference BE bytes); per-seed ratios; paired CI95 of the BE byte "
                 "difference item - reference",
        be_attempts_metric="harness phase be_txops = TXOP attempts (reported only)",
        primary={"16000": "worst VO STA fragment p95, E/F cohort (burst_spread_measure.reconstruct)",
                 "160": "harness phase worst_vo_p95_us"},
        menu_v2_best="screen summary45/summary.json rule45.final_menu_best[c] (decisions 45, 46)",
        ds_cts_event="decision 35 (cwds_screen.ds_cts_events)",
    )


SOURCE_FILES = ("experiments/cwds_followup.py", "experiments/cwds_screen.py",
                "experiments/burst_spread_inputs.py", "experiments/burst_spread_measure.py")


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + 선별 러너(측정 본체) + 측정 부품 둘."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in SOURCE_FILES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def plan_value(git_commit: str, sources: dict, menu: str = DEFAULT_MENU) -> dict:
    tasks = enumerate_tasks(menu)
    groups, kinds = {}, {}
    for t in tasks:
        groups[t["group"]] = groups.get(t["group"], 0) + 1
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), by_kind=kinds, by_group=groups),
                subsets=subsets(tasks, menu), design=design(menu), tasks=tasks)


def create_plan(path, menu: str = DEFAULT_MENU) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        data = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO,
                              check=True, capture_output=True).stdout
        if cs.sha(data) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, menu)
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("cwds_followup 계획이 아니다")
    menu = plan_menu(plan)
    tasks = enumerate_tasks(menu)
    if plan.get("tasks") != tasks or plan.get("design") != design(menu) or plan.get("subsets") != subsets(tasks, menu):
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
# B 계열 실행 — 시뮬레이터 import는 함수 안에서만
# ======================================================================
def b_action(item) -> dict:
    """B 항목의 1 s 행동(범위 지정형 ④). BSS 범위 = P-EDCA 여섯 필드 + EDCA AIFSN, AP STA 범위 = EDCA AIFSN."""
    from pedca_sim.agent.types import ParamAction

    spec = B_ITEMS[item]
    return {"bss": {0: ParamAction(pedca=dict(spec["pedca"]), edca={"aifsn": dict(spec["edca_aifsn"])})},
            "sta": {AP_ID: ParamAction(edca={"aifsn": dict(spec["edca_aifsn"])})}}


class FixedScopedPolicy:
    """첫 결정(워밍업 창 끝 = 1 s)에 B 항목의 범위 지정 행동을 한 번 내고 그 뒤로는 None.

    하네스 `FixedParamsPolicy`(P1)의 범위 지정판이다 — 그 정책은 ParamAction만 받아 AP에 닿는 STA 범위를 실을 수 없다.
    행동은 에피소드마다 새로 만든다(정책 인스턴스는 `PolicySpec.make`가 에피소드마다 만든다).
    """

    def __init__(self, item) -> None:
        self.item = item
        self.action = b_action(item)
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs):
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        self.last_rationale = f"{self.item}: 첫 결정에 한 번 적용(BSS P-EDCA·EDCA AIFSN + AP EDCA AIFSN)"
        return self.action


def build_scenario_b(task: dict, *, trace: bool = True):
    """B 계열의 시나리오 = 선별 AGILE-LOW와 같은 빌더(설정 단계 AGILE LOW, t = 0부터)."""
    if task["mode"] != "b_family" or task["item"] not in B_ITEMS:
        raise ValueError(f"B 계열 작업이 아니다: {task['item']!r}")
    return cs.build_scenario(dict(task, mode="agile_low"), trace=trace)


def policy_spec_b(task):
    from pedca_sim.harness import PolicySpec

    return b_action(task["item"]), PolicySpec(task["item"], functools.partial(FixedScopedPolicy, task["item"]),
                                              enforce_standard_actions=False)


def standard_b(item) -> bool:
    return B_ITEMS[item]["standard_measured"]


def check_params_b(task, scenario, ep, captured, action) -> dict:
    """B 계열: 거부 0, 1 s에 계획한 행동 하나, 측정 구간 모든 창·끝 시점에 STA·AP의 실효 값이 항목 정의와 같은가.

    창마다(행동 뒤 env info): BSS EDCA AIFSN VO·BE, BSS P-EDCA 여섯 필드(dsr_min 키 없음 = 0), AP의 EDCA AIFSN(AP는
    자기 뷰), 그리고 AP 말고는 자기 뷰를 가진 STA가 없음(= 모든 non-AP STA가 BSS 값). 설정 단계(첫 창 끝, 행동 전 =
    워밍업) = AGILE LOW 표. 끝 시점: 모든 노드의 EDCA AIFSN, non-AP STA의 P-EDCA·호환 플래그·실효 DS-CTS 슬롯 base.
    호환 플래그는 창마다 info에 없지만 행동으로 바뀌지 않으므로(`PEDCA_ACTION_KEYS` 밖, 행동은 1 s 하나뿐) 설정 단계 값과
    끝 값이 같으면 측정 구간 내내 그 값이다.
    """
    from pedca_sim.agent.types import PEDCA_ACTION_KEYS
    from pedca_sim.harness.runner import describe_action

    spec = B_ITEMS[task["item"]]
    if "legacy_ds_slot_aifsn" in PEDCA_ACTION_KEYS:
        raise ValueError("호환 플래그가 행동 키가 됐다 — 창마다 확인 방식을 다시 짤 것")
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    if scenario.window_us != task["warmup_us"]:
        raise ValueError("워밍업이 첫 창 하나가 아니다")
    applied = [d for d in decisions if d["applied"]]
    if len(applied) != 1 or applied[0]["start_us"] != scenario.window_us:
        raise ValueError("첫 창 직후 단 한 번 행동을 적용해야 함")
    if applied[0]["action"] != describe_action(action):
        raise ValueError("적용한 행동이 계획한 행동과 다르다")
    measured = [d for d in decisions if d["decided"]]
    ap_ids = captured["ap_ids"]
    if ap_ids != [AP_ID]:
        raise ValueError(f"AP id가 {AP_ID}가 아니다: {ap_ids}")
    for d in measured:
        info = d["info"]
        if {ac: info["aifsn"][ac] for ac in ("VO", "BE")} != spec["edca_aifsn"]:
            raise ValueError(f"창 {d['window']}: BSS EDCA AIFSN 불일치")
        if info["pedca_aifsn"] != spec["pedca"]["aifsn"] or info["bss_params"][0]["pedca"] != spec["pedca"]:
            raise ValueError(f"창 {d['window']}: BSS P-EDCA 불일치 {info['bss_params'][0]['pedca']}")
        entries = info["sta_params"]
        ap = [e for e in entries if e["sta_id"] in ap_ids]
        if any(e["sta_id"] not in ap_ids for e in entries):
            raise ValueError(f"창 {d['window']}: AP 말고 자기 뷰를 가진 STA가 있다")
        if len(ap) != 1 or "edca" not in ap[0] or \
                {ac: ap[0]["edca"]["aifsn"][ac] for ac in ("VO", "BE")} != spec["edca_aifsn"]:
            raise ValueError(f"창 {d['window']}: AP EDCA AIFSN 불일치")
    summary = ep.config_summary
    warm = {ac: summary["aifsn"][0][ac] for ac in ("VO", "BE")}
    warm_ap = {ac: summary["ap_edca_params"][0]["aifsn"][ac] for ac in ("VO", "BE")}
    if (warm != B_WARMUP["edca_aifsn"] or warm_ap != B_WARMUP["edca_aifsn"]
            or summary["pedca_aifsn"] != [B_WARMUP["pedca_aifsn"]]
            or summary["legacy_ds_slot_aifsn"] != [B_WARMUP["legacy_ds_slot_aifsn"]]):
        raise ValueError("설정 단계(워밍업) 값이 AGILE LOW가 아니다")
    stations = captured["stations"]
    num_vo, _ = cs.COMPOSITIONS[task["composition"]]
    active_vo = [s for s in stations if not s["is_ap"] and s["vo_enabled"] and 1 <= s["id"] <= num_vo]
    if len(active_vo) != num_vo:
        raise ValueError("활성 VO STA 수 불일치")
    bases = set()
    for s in stations:
        if s["edca_aifsn"] != spec["edca_aifsn"]:
            raise ValueError(f"노드 {s['id']}: 최종 EDCA AIFSN 불일치 {s['edca_aifsn']}")
        if s["is_ap"]:
            continue
        if {k: s["pedca"][k] for k in spec["pedca"]} != spec["pedca"] or s["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {s['id']}: 최종 P-EDCA 불일치 {s['pedca']}")
        if s["legacy_ds_slot_aifsn"] is not spec["legacy_ds_slot_aifsn"]:
            raise ValueError(f"STA {s['id']}: DS-CTS 호환 플래그 불일치")
        bases.add(s["pedca"]["aifsn"] if s["legacy_ds_slot_aifsn"] else DS_SLOT_BASE_STANDARD)
    if bases != {spec["ds_cts_slot_base_aifsn"]}:
        raise ValueError(f"실효 DS-CTS 슬롯 base {bases} != {spec['ds_cts_slot_base_aifsn']}")
    for s in active_vo:
        if not s["pedca_member"]:
            raise ValueError(f"STA {s['id']}: P-EDCA 멤버가 아님")
    ap = [s for s in stations if s["is_ap"]]
    return dict(mode="b_family", expected=spec, warmup=B_WARMUP, windows_checked=len(measured),
                sta_edca_aifsn=active_vo[0]["edca_aifsn"], ap_edca_aifsn=ap[0]["edca_aifsn"],
                sta_pedca_aifsn=active_vo[0]["pedca"]["aifsn"], legacy_ds_slot_aifsn=spec["legacy_ds_slot_aifsn"],
                ds_cts_slot_base_aifsn=spec["ds_cts_slot_base_aifsn"],
                final_pedca_params={str(s["id"]): {k: s["pedca"][k] for k in M4_PEDCA} for s in active_vo})


def _rebind_measure():
    """`cwds_screen.measure`의 코드 객체를 그대로 쓰고 전역 이름 넷만 B 계열 함수로 묶는다(선별 파일은 그대로)."""
    namespace = dict(vars(cs))
    namespace.update(build_scenario=build_scenario_b, _policy_spec=policy_spec_b, _check_params=check_params_b,
                     is_standard_item=standard_b)
    fn = types.FunctionType(cs.measure.__code__, namespace, "measure_b", cs.measure.__defaults__,
                            cs.measure.__closure__)
    fn.__kwdefaults__ = dict(cs.measure.__kwdefaults__ or {})
    fn.__doc__ = "B 계열 측정 — cwds_screen.measure와 같은 코드, 시나리오·정책·확인만 B 계열."
    return fn


_MEASURE_B = _rebind_measure()


def measure(task: dict, *, trace: bool = True) -> tuple[dict, dict | None, dict]:
    """작업 하나. C·선별 재실행 = `cwds_screen.measure` 그대로, B 계열 = 같은 코드에 B 함수를 묶은 것."""
    if task["mode"] == "param":
        return cs.measure(task, trace=trace)
    if task["mode"] == "b_family":
        return _MEASURE_B(task, trace=trace)
    raise ValueError(f"알 수 없는 방식 {task['mode']!r}")


# ======================================================================
# 실행기 — 선별 러너와 같은 규칙(계획 SHA·소스 SHA·재개·실패 기록·RL 부가 파일)
# ======================================================================
def execute_task(task, plan_sha_value, plan_sources, output, *, renice=True, measure_fn=None):
    """작업자 본체. 소스 SHA를 앞뒤로 확인하고, RL 부가 파일을 먼저 쓴 뒤 결과를 돌려준다."""
    nice = cs._renice() if renice else None
    started, began = cs.utc_now(), time.monotonic()
    before = source_hashes()
    if before != plan_sources:
        raise ValueError("작업자 소스 SHA가 계획과 다르다")
    result, rl, timing = (measure_fn or measure)(task)
    if source_hashes() != before:
        raise ValueError("실행 중 소스 변경")
    rl_info = cs.immutable_gzip_json(Path(output) / "rl_series" / f"{task['task_id']}.json.gz", rl)
    runtime = dict(host=socket.gethostname(), pid=os.getpid(), nice=nice, started_utc=started,
                   finished_utc=cs.utc_now(), wall_s=time.monotonic() - began, git_head=cs.git_head_or_none(),
                   source_sha=before, plan_sha=plan_sha_value, **cs.interpreter(), **timing)
    return result, runtime, rl_info


def _worker(args):
    task, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(관문 작업 전부 비교·일치).

    `output`을 주면 그 폴더에 있는 관문 기록이 보고가 비교한 기록(`new_result_sha`)과 같아야 한다 — 다른 폴더에서
    만든 보고를 `--compat`으로 넘겨 이 폴더의 다른 관문 기록을 건너뛰지 못하게. 관문 기록이 없는 폴더(CPython 교차
    확인 폴더)는 본실행 폴더의 보고를 그대로 쓴다."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    report = cs.read_json(path)
    comparisons = report.get("comparisons", [])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and sorted(c["task_id"] for c in comparisons if c.get("equal")) == sorted(plan["subsets"]["gate"])):
        return False
    if output is not None:
        for c in comparisons:
            record_path = Path(output) / "tasks" / f"{c['task_id']}.json"
            if record_path.exists() and cs.read_json(record_path).get("result_sha") != c.get("new_result_sha"):
                return False
    return True


def run_tasks(plan_path, output, *, workers=10, stop_file=None, task_ids=None, subset=None, retry_failed=False,
              max_failures=5, measure_fn=None, compat_path=None, require_gate=True) -> dict:
    """계획의 작업을 돌린다(선별 러너 `run_tasks`와 같은 규칙). 하나 더: 관문 밖 작업은 관문 `compat` PASS 뒤에만
    배정한다(선별 깨뜨리기 검증 F6을 운영 대신 코드로) — `compat_path` 기본은 `<output>/compat.json`.
    `require_gate=False`는 시험 전용이다(CLI에는 없다).
    """
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

    if workers < 0:
        raise ValueError("workers는 0 이상")
    plan = load_plan(plan_path)
    verify_sources(plan)
    psha = plan_sha(plan)
    sources = plan["source_sha"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    ids = cs.parse_task_ids(task_ids, plan, subset)
    output = Path(output)
    gate = set(plan["subsets"]["gate"])
    if require_gate and any(tid not in gate for tid in ids):
        report = Path(compat_path) if compat_path else output / "compat.json"
        if not gate_passed(report, plan, output):
            raise ValueError(f"관문 compat PASS 전에는 관문 밖 작업을 돌리지 않는다 — `run --subset gate` → `compat` "
                             f"(보고 {report})")
    output.mkdir(parents=True, exist_ok=True)
    cs.immutable_json(output / "manifest.json", dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha,
                                                     git_commit=plan["git_commit"], source_sha=sources))
    lock = output / "run.lock"
    try:
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError as exc:
        raise ValueError(f"실행 잠금 존재(PID 확인 뒤 제거): {lock}") from exc
    os.write(fd, f"{os.getpid()} {socket.gethostname()} {cs.utc_now()}\n".encode())
    os.close(fd)
    status = dict(format=FORMAT, plan_sha=psha, pid=os.getpid(), host=socket.gethostname(),
                  workers=workers, started_utc=cs.utc_now(), assigned=len(ids), **cs.interpreter())
    try:
        pending, done, failed_before = [], 0, []
        for tid in ids:
            path = output / "tasks" / f"{tid}.json"
            fail = output / "failures" / f"{tid}.json"
            if path.exists():
                record = cs.read_json(path)
                cs.validate_completion(record, tasks[tid], psha, sources)
                if not cs._rl_ok(output, record):
                    raise ValueError(f"RL 부가 파일 누락·불일치: {tid}")
                done += 1
            elif fail.exists() and not retry_failed:
                failed_before.append(tid)
            else:
                if fail.exists():
                    archive = output / "failures" / "retried" / f"{tid}.{time.time_ns()}.json"
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(fail, archive)
                pending.append(tasks[tid])
        failed, stopped, active_ids = [], False, []
        t0 = time.monotonic()

        def write_status(final=False):
            elapsed = time.monotonic() - t0
            new = done - status.get("done_at_start", done)
            remaining = len(pending) - new - len(failed)
            cs.atomic_json(output / "status.json", dict(
                status, updated_utc=cs.utc_now(), done=done, failed_this_run=failed,
                failed_earlier_not_retried=failed_before, active=sorted(active_ids),
                remaining_not_started=max(remaining - len(active_ids), 0), stopped=stopped, final=final,
                elapsed_s=elapsed, eta_s=(elapsed / new * remaining if new else None)))

        def accept(task, payload):
            nonlocal done
            result, runtime, rl_info = payload
            verify_sources(plan)
            record = dict(format=FORMAT, status="complete", task=task, plan_sha=psha, result=result,
                          result_sha=cs.sha(cs.canonical(result)), runtime=runtime, rl_series=rl_info)
            cs.validate_completion(record, task, psha, sources)
            cs.immutable_json(output / "tasks" / f"{task['task_id']}.json", record)
            done += 1
            print(json.dumps(dict(done=done, assigned=len(ids), task_id=task["task_id"], item=task["item"],
                                  condition=task["condition"], seed=task["seed"],
                                  wall_s=round(runtime["wall_s"], 1)), ensure_ascii=False), flush=True)

        def reject(task, exc):
            failed.append(task["task_id"])
            cs.atomic_json(output / "failures" / f"{task['task_id']}.json", dict(
                format=FORMAT, status="failed", task=task, plan_sha=psha, error=repr(exc),
                traceback="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
                host=socket.gethostname(), finished_utc=cs.utc_now(), **cs.interpreter()))
            print(json.dumps(dict(failed=task["task_id"], error=repr(exc)), ensure_ascii=False), flush=True)

        status["done_at_start"] = done
        write_status()
        if workers == 0:
            for task in pending:
                if stop_file and Path(stop_file).exists():
                    stopped = True
                    break
                if len(failed) >= max_failures:
                    break
                verify_sources(plan)
                try:
                    accept(task, execute_task(task, psha, sources, output, renice=False, measure_fn=measure_fn))
                except Exception as exc:  # 실패는 기록하고 다음으로
                    reject(task, exc)
                write_status()
        else:
            iterator = iter(pending)
            with ProcessPoolExecutor(max_workers=workers) as pool:
                active, exhausted = {}, False
                while active or not exhausted:
                    while len(active) < workers and not exhausted:
                        if stop_file and Path(stop_file).exists():
                            stopped = exhausted = True
                            break
                        if len(failed) >= max_failures:
                            exhausted = True
                            break
                        verify_sources(plan)
                        task = next(iterator, None)
                        if task is None:
                            exhausted = True
                            break
                        active[pool.submit(_worker, (task, psha, sources, str(output), measure_fn))] = task
                        active_ids.append(task["task_id"])
                    write_status()
                    if not active:
                        break
                    finished, _ = wait(active, return_when=FIRST_COMPLETED)
                    for future in finished:
                        task = active.pop(future)
                        active_ids.remove(task["task_id"])
                        try:
                            accept(task, future.result())
                        except Exception as exc:
                            reject(task, exc)
                            if type(exc).__name__ == "BrokenProcessPool":
                                for other in list(active.values()):
                                    reject(other, exc)
                                active.clear()
                                active_ids.clear()
                                exhausted = True
                    write_status()
        write_status(final=True)
        return dict(done=done, assigned=len(ids), failed_this_run=failed, failed_earlier=failed_before,
                    stopped=stopped)
    finally:
        lock.unlink(missing_ok=True)


# ======================================================================
# 선별 기록 읽기 (compat·summarize 공통) — 경로는 CLI 인자, 읽기만
# ======================================================================
class Screen:
    """선별 계획·결과 폴더. 기록은 (조건, 항목, seed)로 찾는다(본실험·보충 기록 — 재사용 호환 기록은 뺀다)."""

    def __init__(self, plan_path, output) -> None:
        self.plan = cs.load_plan(plan_path)
        self.plan_sha = cs.plan_sha(self.plan)
        self.output = Path(output)
        self.index = {}
        for t in self.plan["tasks"]:
            if t["kind"] not in ("production", "supplement"):
                continue
            key = (t["condition"], t["item"], t["seed"])
            if key in self.index:
                raise ValueError(f"선별 계획에 같은 기록이 둘: {key}")
            self.index[key] = t
        self._cache = {}

    def task(self, condition, item, seed) -> dict:
        task = self.index.get((condition, item, seed))
        if task is None:
            raise ValueError(f"선별 새 기록이 없다(재사용 예전 기록은 읽지 않는다): {condition} {item} seed {seed}")
        return task

    def record(self, condition, item, seed) -> dict:
        task = self.task(condition, item, seed)
        tid = task["task_id"]
        if tid not in self._cache:
            self._cache[tid] = cs.load_records(self.plan, self.output, [tid])[tid]
        return self._cache[tid]

    def rl(self, condition, item, seed):
        record = self.record(condition, item, seed)
        if not cs._rl_ok(self.output, record):
            raise ValueError(f"선별 RL 부가 파일 누락·불일치: {record['task']['task_id']}")
        return cs.read_gzip_json(self.output / record["rl_series"]["path"])

    def used(self) -> dict:
        """읽은 선별 기록 {task_id: result_sha}."""
        return {tid: r["result_sha"] for tid, r in sorted(self._cache.items())}

    def reused(self, condition, item, seeds) -> bool:
        """선별이 새로 돌리지 않고 실험 E·F 요약 기록을 재사용한 값인가(`cwds_screen.build_table`: 16000 B M3).
        선별 새 기록이 seed 하나라도 있으면 False — 그때는 원래 경로(`record`)가 읽거나 없음을 알린다."""
        if item != cs.M3 or _conditions()[condition]["size"] != 16000:
            return False
        return not any((condition, item, s) in self.index for s in seeds)


# ======================================================================
# 선별이 재사용한 예전 기록 — 16000 B M3(실험 E·F 요약). 표준 타이밍 재선별(메뉴 v3)에서는 기준 항목 M3가 메뉴 최선인
# 조건이 생겨(16000B-vo4_be12-burst) B의 메뉴 최선 값 열이 이 출처를 읽어야 한다. 13 µs 선별에서는 메뉴 최선이 늘 선별
# 새 기록이라 이 길을 타지 않았다(그 출력에는 아래 표시가 없다).
# ======================================================================
#: 값 열의 출처 표시 — 선별 새 기록이 아닌 열에만 `source` 키로 붙는다.
SOURCE_EF_REUSE = "ef_reuse"
#: E·F 압축 기록에 없는 칸(결정 35 DS-CTS 이벤트 계측 이전 기록) — 값 열에 None으로 싣고 평균을 내지 않는다.
EF_UNAVAILABLE = ("ds_cts_events", "ds_cts_received_events")


class ScreenReuse:
    """선별이 재사용한 E·F 요약 기록 읽기 — summarize에 `--ef-summary`(선별 compat·summarize가 쓴 그 파일)를 줄 때만 만든다.

    선별과 같은 함수(`cwds_screen.load_ef_summary`·`ef_be_success_bytes`·`ef_be_txops`)로 읽고(4-6 `cwds_be5.ef_m3_series`와
    같은 방식), 세 곳과 정확히 맞댄다: 선별 compat 보고의 재사용 출처(E·F 파일 SHA·기록 결과 SHA), summary45
    `item_sources`(종류·task id·지문), summary45 `table`의 seed 값(주 지표·BE 바이트·BE 시도). 하나라도 다르면 ValueError.
    """

    def __init__(self, screen: Screen, s45, ef_summary, screen_compat_path=None) -> None:
        self.records, self.meta = cs.load_ef_summary(ef_summary)
        self.compat_path = Path(screen_compat_path or Path(screen.output) / "compat.json")
        compat = cs.read_json(self.compat_path)
        if compat.get("status") != "PASS" or compat.get("plan_sha") != screen.plan_sha:
            raise ValueError("선별 compat 보고가 PASS가 아니거나 다른 선별 계획의 보고다 — 재사용 E·F 기록을 쓰지 않는다")
        reuse = compat.get("reuse_sources") or {}
        if (reuse.get("ef_summary") or {}).get("sha256") != self.meta["sha256"]:
            raise ValueError("E·F summary.json SHA가 선별 compat의 재사용 출처와 다르다")
        self.reuse_sha = reuse.get("ef_records_result_sha") or {}
        self.s45 = s45
        self.used = {}

    def series(self, condition, item, seeds) -> dict:
        cond = _conditions()[condition]
        if item != cs.M3 or cond["size"] != 16000:
            raise ValueError(f"선별이 E·F 기록을 재사용한 항목은 16000 B M3뿐이다: {condition} {item}")
        if list(seeds) != list(SEEDS_B):
            raise ValueError(f"E·F 재사용 기록은 seed {list(SEEDS_B)}뿐이다: {condition} {item} seed {list(seeds)}")
        sources = ((self.s45.get("item_sources") or {}).get(condition) or {}).get(item) or []
        if len(sources) != len(seeds):
            raise ValueError(f"summary45 item_sources에 {condition} {item} seed {len(seeds)}개가 없다")
        results, used = [], {}
        for src, seed in zip(sources, seeds):
            key = (cond["composition"], cond["arrival"], item, seed)
            record = self.records.get(key)
            if record is None:
                raise ValueError(f"E·F 기록 없음: {key}")
            name = f"{condition}|{item}|{seed}"
            if self.reuse_sha.get(name) != record["result_sha"]:
                raise ValueError(f"E·F 기록 SHA가 선별 compat의 재사용 출처와 다르다: {condition} {item} seed {seed}")
            if (src.get("kind") != "reused_ef" or src.get("task_id") != record["task"]["task_id"]
                    or src.get("fingerprint") != record["result"]["fingerprint"]):
                raise ValueError(f"summary45 item_sources와 E·F 기록이 다르다: {condition} {item} seed {seed}")
            results.append(record["result"])
            used[name] = record["result_sha"]
        series = dict(seeds=list(seeds),
                      primary=[r["measurement"]["worst_sta_fragment_p95_us"] for r in results],
                      be_bytes=[cs.ef_be_success_bytes(r) for r in results],
                      be_txops=[cs.ef_be_txops(r) for r in results],
                      **{k: None for k in EF_UNAVAILABLE}, source=SOURCE_EF_REUSE)
        cell = ((self.s45.get("table") or {}).get(condition) or {}).get(item)
        if cell is None or any(cell.get(k) != series[k] for k in ("primary", "be_bytes", "be_txops")):
            raise ValueError(f"summary45 표와 E·F 기록의 seed 값이 다르다: {condition} {item}")
        self.used.update(used)
        return series

    def provenance(self) -> dict:
        return dict(ef_summary=self.meta["path"], ef_summary_sha256=self.meta["sha256"],
                    screen_compat=str(self.compat_path.resolve()), screen_compat_sha256=cs.file_sha(self.compat_path))


def _without(value: dict, keys) -> dict:
    return {k: v for k, v in value.items() if k not in keys}


def compare_replay(new_result, new_rl, old_result, old_rl) -> list[dict]:
    """선별 재실행: 결과 전체(`task` 빼고)와 RL 부가 파일(실행 식별 빼고)을 잎마다 정확히(합 유래 실수만 1e-12)."""
    rows = cs.compare_fields("result", _without(new_result, ("task",)), _without(old_result, ("task",)))
    physical = ("size", "composition", "arrival", "be_mode", "condition", "item", "mode", "seed", "episode_us",
                "warmup_us")
    rows += cs.compare_fields("task", {k: new_result["task"][k] for k in physical},
                              {k: old_result["task"][k] for k in physical})
    rows += cs.compare_fields("rl_series", _without(new_rl, RL_IDENTITY_KEYS), _without(old_rl, RL_IDENTITY_KEYS))
    return rows


def compare_recomposition(new_result, new_rl, old_result, old_rl) -> list[dict]:
    """재조합: 궤적에서 나온 값과 설정 단계 값(`RECOMP_FIELDS`), 행동 수 말고의 KPI, RL 부가 파일."""
    rows = []
    for key in RECOMP_FIELDS:
        rows += cs.compare_fields(key, new_result[key], old_result[key])
    for key in ("kpi", "phase_kpi"):
        rows += cs.compare_fields(key, _without(new_result[key], ACTION_KPI_KEYS),
                                  _without(old_result[key], ACTION_KPI_KEYS))
    skip = RL_IDENTITY_KEYS + ("item", "mode")
    rows += cs.compare_fields("rl_series", _without(new_rl, skip), _without(old_rl, skip))
    # 다를 수밖에 없는 값(정보용): 행동 수 1 대 0
    expected = (new_result["kpi"]["actions_applied"], old_result["kpi"]["actions_applied"]) == (1, 0) \
        and len(new_result["applied_actions"]) == 1 and old_result["applied_actions"] == []
    rows.append(dict(field="expected_difference.actions_applied(new 1, screen 0)", mode="exact", equal=expected,
                     new=new_result["kpi"]["actions_applied"], old=old_result["kpi"]["actions_applied"]))
    return rows


def compat_one(task, record, output, screen: Screen) -> dict:
    result = record["result"]
    if not cs._rl_ok(output, record):
        raise ValueError(f"RL 부가 파일 누락·불일치: {task['task_id']}")
    new_rl = cs.read_gzip_json(Path(output) / record["rl_series"]["path"])
    if task["group"] == "replay":
        target_item = task["item"]
        old = screen.record(task["condition"], target_item, task["seed"])
        rows = compare_replay(result, new_rl, old["result"], screen.rl(task["condition"], target_item, task["seed"]))
    elif task["group"] == "recomp":
        target_item = AGILE_LOW
        old = screen.record(task["condition"], target_item, task["seed"])
        rows = compare_recomposition(result, new_rl, old["result"],
                                     screen.rl(task["condition"], target_item, task["seed"]))
    else:
        raise ValueError(f"관문 작업이 아니다: {task['task_id']}")
    mismatches = [r for r in rows if not r["equal"]]
    modes = {}
    for r in rows:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
    return dict(task_id=task["task_id"], group=task["group"], condition=task["condition"], item=task["item"],
                seed=task["seed"], screen_item=target_item, screen_task_id=old["task"]["task_id"],
                screen_result_sha=old["result_sha"], new_result_sha=record["result_sha"],
                fingerprint_equal=result["fingerprint"] == old["result"]["fingerprint"],
                primary_equal=result["primary"] == old["result"]["primary"],
                compared_fields_by_mode=modes, equal=not mismatches, mismatches=mismatches,
                sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
                new_interpreter=record["runtime"].get("python_implementation"),
                screen_interpreter=old["runtime"].get("python_implementation"))


def run_compat(plan_path, output, screen_plan, screen_output, report=None) -> tuple[int, dict]:
    """관문 비교. 반환 (종료 코드, 보고): 0 = PASS, 1 = 불일치·오류, 3 = 아직 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    targets = [t for t in plan["tasks"] if t["kind"] == "check"]
    records = cs.load_records(plan, output, [t["task_id"] for t in targets], require_all=False)
    screen = Screen(screen_plan, screen_output)
    comparisons, errors = [], []
    for task in targets:
        if task["task_id"] not in records:
            continue
        try:
            comparisons.append(compat_one(task, records[task["task_id"]], output, screen))
        except Exception as exc:
            errors.append(dict(task_id=task["task_id"], error=repr(exc)))
    missing = [t["task_id"] for t in targets if t["task_id"] not in records]
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), targets=len(targets), compared=len(comparisons), missing=missing,
                 mismatched=mismatched, errors=errors,
                 screen=dict(plan_sha=screen.plan_sha, output=str(screen.output.resolve()), records=screen.used()),
                 rule=dict(replay=design()["replay"]["rule"], recomposition=design()["recomposition"]["rule"]),
                 comparisons=comparisons, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# crosscheck — 같은 계획의 두 결과 폴더(PyPy 본실행 a 대 CPython b)
# ======================================================================
def crosscheck(plan_path, dir_a, dir_b, report=None, subset="cpython-crosscheck") -> tuple[int, dict]:
    """묶음의 작업을 두 폴더에서 비교한다. 선별 러너와 같은 규칙(결과 전체·RL 부가 파일 정확히, 합 유래 실수만
    1e-12)에 하나를 더한다: 묶음의 작업이 **두 폴더에 다 있어야** PASS다(선별 F5 — 일부 증거로 통과하지 않게).
    a = 본실행 폴더(summarize가 a 쪽 결과 SHA를 지금 기록과 맞댄다). 0 = PASS, 1 = FAIL."""
    cs.require_cpython("crosscheck")
    plan = load_plan(plan_path)
    ids = cs.parse_task_ids(None, plan, subset)
    a = cs.load_records(plan, dir_a, ids, require_all=False)
    b = cs.load_records(plan, dir_b, ids, require_all=False)
    shared = [tid for tid in ids if tid in a and tid in b]
    comparisons = []
    for tid in shared:
        rows = cs.compare_fields("result", a[tid]["result"], b[tid]["result"])
        rl_a, rl_b = (cs.read_gzip_json(Path(d) / r[tid]["rl_series"]["path"]) for d, r in ((dir_a, a), (dir_b, b)))
        rows += cs.compare_fields("rl_series", rl_a, rl_b)
        modes = {}
        for row in rows:
            modes[row["mode"]] = modes.get(row["mode"], 0) + 1
        mismatches = [row for row in rows if not row["equal"]]
        comparisons.append(dict(
            task_id=tid, item=a[tid]["task"]["item"], condition=a[tid]["task"]["condition"],
            seed=a[tid]["task"]["seed"], equal=not mismatches, mismatches=mismatches,
            compared_fields_by_mode=modes, result_sha_a=a[tid]["result_sha"], result_sha_b=b[tid]["result_sha"],
            sum_derived_differences=[row["field"] for row in rows
                                     if row["mode"] != "exact" and row["new"] != row["old"]],
            interpreter_a={k: a[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            interpreter_b={k: b[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            wall_s_a=a[tid]["runtime"]["wall_s"], wall_s_b=b[tid]["runtime"]["wall_s"]))
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    missing = [tid for tid in ids if tid not in shared]
    status = "PASS" if shared and not mismatched and not missing else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status,
                 checked_utc=cs.utc_now(), dir_a=str(Path(dir_a).resolve()), dir_b=str(Path(dir_b).resolve()),
                 subset=subset, expected=ids, shared=shared, missing=missing, mismatched=mismatched,
                 rule=("all subset tasks present in both; exact for everything except sum_derived_rel_1e-12: "
                       + ", ".join(sorted(cs.SUM_DERIVED_FLOAT_KEYS))),
                 comparisons=comparisons, interpreter=cs.interpreter())
    if report is not None:
        cs.atomic_json(report, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# summarize — 통계(CPython)
# ======================================================================
def estimate(values) -> dict:
    """seed 평균·CI95. seed 3개는 `cwds_screen.seed_estimate`(t df = 2), 5개는 t df = 4."""
    values = list(values)
    if any(v is None for v in values):
        raise ValueError(f"값이 비었다: {values}")
    if len(values) == len(SEEDS_B):
        return cs.seed_estimate(values)
    if len(values) != len(SEEDS_C):
        raise ValueError(f"seed 3개 또는 5개 값이 필요: {values}")
    m = mean(values)
    half = T95_DF4 * stdev(values) / math.sqrt(len(values))
    return dict(n=len(values), mean=m, ci95=[m - half, m + half], values=values)


def paired(a, b) -> dict:
    """같은 seed 짝 차이 a − b. seed 3개는 `cwds_screen.paired_ci` 그대로."""
    if len(a) != len(b):
        raise ValueError("짝 수가 다르다")
    if len(a) == len(SEEDS_B):
        return cs.paired_ci(a, b)
    return estimate([x - y for x, y in zip(a, b)])


def excludes_zero(est) -> bool:
    return not cs.ci_includes_zero(est)


def classify(selection_delta_mean, new_delta) -> str:
    """결정 49·51 분류(네 칸, 모든 경우를 덮는다). 방향 = 짝 차이(항목 − 기준) 평균의 부호.

    평균 차이가 정확히 0이면(seed 4–8 또는 선택 단계) 방향이 없으므로 '불확정'(결정 51)."""
    sel = (selection_delta_mean > 0) - (selection_delta_mean < 0)
    new = (new_delta["mean"] > 0) - (new_delta["mean"] < 0)
    if sel == 0 or new == 0:
        return CLASS_UNDETERMINED
    outside = excludes_zero(new_delta)
    if new == sel:
        return CLASS_REPRODUCED if outside else CLASS_DIRECTION_ONLY
    return CLASS_OPPOSITE if outside else CLASS_UNDETERMINED


def _series(results, seeds) -> dict:
    """seed 순 결과 목록 → 값 열."""
    return dict(seeds=list(seeds),
                primary=[r["primary"]["value_us"] for r in results],
                be_bytes=[r["be"]["model_success_bytes"] for r in results],
                be_txops=[r["be"]["txops_total"] for r in results],
                ds_cts_events=[r["mechanism"]["ds_cts"]["events"] for r in results],
                ds_cts_received_events=[r["mechanism"]["ds_cts"]["received_events"] for r in results])


def _mean_or_none(values):
    """값 열의 평균. 칸이 없는 출처(E·F 재사용 기록의 DS-CTS 이벤트, `EF_UNAVAILABLE`)는 None 그대로 — 0으로 채우지 않는다."""
    return None if values is None else mean(values)


def comparison_row(part, condition, item, reference, vi, vr, has_be, *, selection=None) -> dict:
    """비교 한 줄(항목 − 기준). vi·vr = `_series` 값 열(같은 seed)."""
    if vi["seeds"] != vr["seeds"]:
        raise ValueError("seed가 다르다")
    ei, er = estimate(vi["primary"]), estimate(vr["primary"])
    row = dict(part=part, condition=condition, item=item, reference=reference, item_name=name_of(item),
               reference_name=name_of(reference), seeds=list(vi["seeds"]), warmup_item=warmup_of(item),
               warmup_reference=warmup_of(reference), has_be=has_be, item_estimate=ei, reference_estimate=er,
               delta=paired(vi["primary"], vr["primary"]), gain_pct=(er["mean"] - ei["mean"]) / er["mean"] * 100,
               be_item_mean=mean(vi["be_bytes"]), be_reference_mean=mean(vr["be_bytes"]),
               be_ratio=None, be_seed_ratios=None, be_delta=None,
               be_txops_item_mean=mean(vi["be_txops"]), be_txops_reference_mean=mean(vr["be_txops"]),
               ds_cts_events_item_mean=_mean_or_none(vi["ds_cts_events"]),
               ds_cts_received_events_item_mean=_mean_or_none(vi["ds_cts_received_events"]),
               selection=None, selection_direction=None, classification=None)
    if has_be:
        # 기준 바이트가 0이면 그 비만 정의되지 않는다(None) — 짝 차이 CI는 그대로 낸다.
        row["be_ratio"] = row["be_item_mean"] / row["be_reference_mean"] if row["be_reference_mean"] else None
        row["be_seed_ratios"] = [x / y if y else None for x, y in zip(vi["be_bytes"], vr["be_bytes"])]
        row["be_delta"] = paired(vi["be_bytes"], vr["be_bytes"])
    if selection is not None:
        si, sr = selection
        sel = dict(seeds=list(si["seeds"]), delta=paired(si["primary"], sr["primary"]),
                   gain_pct=(mean(sr["primary"]) - mean(si["primary"])) / mean(sr["primary"]) * 100,
                   be_ratio=(mean(si["be_bytes"]) / mean(sr["be_bytes"]) if has_be and mean(sr["be_bytes"]) else None))
        row["selection"] = sel
        d = sel["delta"]["mean"]
        row["selection_direction"] = "item_lower" if d < 0 else ("item_higher" if d > 0 else "zero")
        row["classification"] = classify(d, row["delta"])
    return row


def _check_s45(s45, screen: Screen) -> None:
    if s45.get("plan_sha") != screen.plan_sha:
        raise ValueError("summary45의 계획 SHA가 선별 계획과 다르다")
    rule = s45.get("rule45") or {}
    for key in ("final_menu_best", "baseline"):
        if set(rule.get(key, {})) != set(design()["conditions"]):
            raise ValueError(f"summary45 rule45.{key}의 조건이 9개가 아니다")


def _screen_series(screen: Screen, s45, condition, item, seeds, reuse: ScreenReuse | None = None) -> dict:
    """선별 기록에서 값 열. summary45 표에 같은 항목이 있으면 seed 값이 정확히 같아야 한다.

    선별이 E·F 요약 기록을 재사용한 값(16000 B M3, `Screen.reused`)은 `reuse`(summarize `--ef-summary`)에서 읽는다 — 없으면
    멈춘다(선별 새 기록이 아니므로 이 함수의 원래 경로로는 읽을 수 없다)."""
    if screen.reused(condition, item, seeds):
        if reuse is None:
            raise ValueError(f"선별 새 기록이 없다 — 선별이 실험 E·F 요약 기록을 재사용한 값이다: {condition} {item}. "
                             "summarize·audit에 --ef-summary(선별 compat·summarize가 쓴 E·F summary.json)를 준다")
        return reuse.series(condition, item, seeds)
    results = [screen.record(condition, item, s)["result"] for s in seeds]
    series = _series(results, seeds)
    cell = (s45.get("table") or {}).get(condition, {}).get(item)
    if cell is not None and list(seeds) == list(SEEDS_B):
        if cell["primary"] != series["primary"]:
            raise ValueError(f"summary45 표와 선별 기록의 주 지표가 다르다: {condition} {item}")
        if cell.get("be_bytes") is not None and cell["be_bytes"] != series["be_bytes"]:
            raise ValueError(f"summary45 표와 선별 기록의 BE 바이트가 다르다: {condition} {item}")
    return series


def _check_gate_report(compat, plan, records, screen: Screen) -> None:
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan):
        raise ValueError("관문 compat가 PASS가 아니거나 다른 계획의 보고다")
    gate = plan["subsets"]["gate"]
    seen = {c["task_id"]: c for c in compat["comparisons"]}
    if sorted(seen) != sorted(gate) or not all(c["equal"] for c in seen.values()):
        raise ValueError("compat가 관문 작업 전부를 같다고 확인하지 않았다")
    for tid, c in seen.items():
        if records[tid]["result_sha"] != c["new_result_sha"]:
            raise ValueError(f"compat 뒤 관문 기록이 바뀜: {tid}")
    if compat["screen"]["plan_sha"] != screen.plan_sha:
        raise ValueError("compat의 선별 계획이 지금 선별 계획과 다르다")
    for c in seen.values():
        now = screen.record(c["condition"], c["screen_item"], c["seed"])
        if now["result_sha"] != c["screen_result_sha"]:
            raise ValueError(f"compat 뒤 선별 기록이 바뀜: {c['screen_task_id']}")


def _check_crosscheck_report(cross, plan, records) -> dict:
    # 표준 타이밍 재실행(결정 129 D4 (나)): `rerun_chain.py skip-crosscheck`가 만든 이 계획의 생략 기록이면 이유·근거를
    # 요약에 싣는다(인터프리터 쌍 없음). 다른 계획의 생략 기록·형식 오류는 ValueError.
    skipped = rc.crosscheck_skip(cross, plan_sha(plan))
    if skipped is not None:
        return dict(skipped, interpreters=[], cross_interpreter=False)
    ids = plan["subsets"]["cpython-crosscheck"]
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != plan_sha(plan)
            or cross.get("subset") != "cpython-crosscheck" or sorted(cross.get("shared", [])) != sorted(ids)):
        raise ValueError("CPython 교차 확인이 이 계획·묶음 전부에서 PASS가 아니다")
    for c in cross["comparisons"]:
        if records[c["task_id"]]["result_sha"] != c["result_sha_a"]:
            raise ValueError(f"교차 확인 a 쪽 결과가 지금 본실행 기록과 다르다: {c['task_id']} (a = 본실행 폴더)")
    impl = sorted({(c["interpreter_a"]["python_implementation"], c["interpreter_b"]["python_implementation"])
                   for c in cross["comparisons"]})
    return dict(status=cross["status"], checked_utc=cross["checked_utc"], interpreters=impl,
                cross_interpreter=all(a != b for a, b in impl))


def has_be_condition(condition) -> bool:
    """조건 키 `{size}B-{조성}-{도착}`의 조성에 BE STA가 있는가."""
    return cs.COMPOSITIONS[condition.split("-")[1]][1] > 0


def b_pairs(labels, menu_best) -> list[tuple[str, str]]:
    """B 비교쌍(항목, 기준) — design()["b_comparisons"]의 순서, 겹치는 쌍은 한 번만(메뉴 최선이 M4인 조건)."""
    pairs = [(x, cs.M4) for x in labels + [AGILE_LOW]]
    pairs += [(AGILE_LOW, "B-PA3"), (AGILE_LOW, "B-BE5")]
    if B_CONTROL in labels:
        pairs += [("B-BE5", B_CONTROL), ("B-PA3", B_CONTROL)]
    pairs += [(x, menu_best) for x in labels + [AGILE_LOW, cs.M4] if x != menu_best]
    out = []
    for pair in pairs:
        if pair not in out:
            out.append(pair)
    return out


def decompose(primary: dict, terms: dict) -> dict:
    """분해 칸: seed마다 Σ(더하는 항목) − Σ(빼는 항목)의 평균·CI95."""
    n = len(next(iter(primary.values())))
    return {name: estimate([sum(primary[x][i] for x in plus) - sum(primary[y][i] for y in minus)
                            for i in range(n)])
            for name, (plus, minus) in terms.items()}


def build_part_b(new, screen: Screen, s45, include_control, reuse: ScreenReuse | None = None) -> tuple[dict, list]:
    labels = list(B_DECOMP) + ([B_CONTROL] if include_control else [])
    part, rows = {}, []
    for c in design()["conditions"]:
        has_be = has_be_condition(c)
        menu_best = s45["rule45"]["final_menu_best"][c]["item"]
        values = {label: _series([new[(c, label, s)] for s in SEEDS_B], SEEDS_B) for label in labels}
        for label in (AGILE_LOW, cs.M4, menu_best):
            if label not in values:
                values[label] = _screen_series(screen, s45, c, label, SEEDS_B, reuse)
        order = list(values)
        for item, ref in b_pairs(labels, menu_best):
            rows.append(comparison_row("B", c, item, ref, values[item], values[ref], has_be))
        primary = {label: values[label]["primary"] for label in values}
        terms = dict(DECOMP_TERMS, **(DECOMP_TERMS_CONTROL if include_control else {}))
        decomposition = decompose(primary, terms)
        part[c] = dict(has_be=has_be, menu_best=dict(item=menu_best, name=name_of(menu_best)),
                       order=order, values=values, estimates={k: estimate(values[k]["primary"]) for k in order},
                       decomposition=decomposition,
                       decomposition_excludes_zero=[k for k, v in decomposition.items() if excludes_zero(v)])
    return part, rows


def build_part_c(new, screen: Screen, s45, menu: str = "v2", reuse: ScreenReuse | None = None) -> tuple[dict, list]:
    rows, pairs = [], []
    spec_set = menu_specs(menu)
    for spec in spec_set["pairs"]:
        c = spec["condition"]
        rule = s45["rule45"]
        if rule["final_menu_best"][c]["item"] != spec["item"] or rule["baseline"][c]["item"] != spec["reference"]:
            raise ValueError(f"사전 등록 비교쌍 {spec['pair']}가 선별 결과(메뉴 {menu} 최선·기준 최선)와 맞지 않는다")
        has_be = has_be_condition(c)
        vi = _series([new[(c, spec["item"], s)] for s in SEEDS_C], SEEDS_C)
        vr = _series([new[(c, spec["reference"], s)] for s in SEEDS_C], SEEDS_C)
        si = _screen_series(screen, s45, c, spec["item"], SEEDS_B, reuse)
        sr = _screen_series(screen, s45, c, spec["reference"], SEEDS_B, reuse)
        row = comparison_row("C", c, spec["item"], spec["reference"], vi, vr, has_be, selection=(si, sr))
        row["pair"] = spec["pair"]
        rows.append(row)
        pairs.append(dict(pair=spec["pair"], condition=c, item=spec["item"], reference=spec["reference"],
                          values_item=vi, values_reference=vr, selection_item=si, selection_reference=sr))
    tradeoff = spec_set["tradeoff"]
    c = tradeoff["condition"]
    items = {}
    for label in tradeoff["items"]:
        v = _series([new[(c, label, s)] for s in SEEDS_C], SEEDS_C)
        sv = _screen_series(screen, s45, c, label, SEEDS_B, reuse)
        items[label] = dict(name=name_of(label), values=v, selection_values=sv,
                            primary=estimate(v["primary"]), be_bytes=estimate(v["be_bytes"]),
                            be_mbps_mean=mean(v["be_bytes"]) * 8 / MEASURE_US,
                            selection_primary=estimate(sv["primary"]), selection_be_bytes=estimate(sv["be_bytes"]),
                            selection_be_mbps_mean=mean(sv["be_bytes"]) * 8 / MEASURE_US)
    for item, ref in tradeoff["pairs"]:
        sel = (items[item]["selection_values"], items[ref]["selection_values"])
        row = comparison_row("C-tradeoff", c, item, ref, items[item]["values"], items[ref]["values"], True,
                             selection=sel)
        # 맞바꿈 표(결정 47)는 크기 보고다 — 결정 49 분류는 사전 등록 비교쌍(C1–C5)에만 붙인다.
        row.update(pair=None, classification=None)
        rows.append(row)
    return dict(pairs=pairs, tradeoff=dict(condition=c, items=items, pairs=tradeoff["pairs"])), rows


CSV_COLUMNS = (
    "part", "pair", "condition", "item", "item_name", "reference", "reference_name", "warmup_item",
    "warmup_reference", "seeds", "item_mean_us", "item_ci95_low_us", "item_ci95_high_us", "item_values_us",
    "reference_mean_us", "delta_mean_us", "delta_ci95_low_us", "delta_ci95_high_us", "gain_pct",
    "be_item_bytes_mean", "be_reference_bytes_mean", "be_ratio", "be_seed_ratios", "be_delta_mean_bytes",
    "be_delta_ci95_low_bytes", "be_delta_ci95_high_bytes", "be_txops_item_mean", "be_txops_reference_mean",
    "ds_cts_events_item_mean", "ds_cts_received_events_item_mean", "selection_delta_mean_us",
    "selection_delta_ci95_low_us", "selection_delta_ci95_high_us", "selection_gain_pct", "classification")


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, list):
        return " ".join(repr(v) for v in x)
    if isinstance(x, float):
        return repr(x)
    return x


def csv_text(rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        sel = r["selection"] or {}
        be_delta = r["be_delta"] or {"mean": None, "ci95": [None, None]}
        sd = sel.get("delta") or {"mean": None, "ci95": [None, None]}
        writer.writerow({k: _cell(v) for k, v in dict(
            part=r["part"], pair=r.get("pair"), condition=r["condition"], item=r["item"], item_name=r["item_name"],
            reference=r["reference"], reference_name=r["reference_name"], warmup_item=r["warmup_item"],
            warmup_reference=r["warmup_reference"], seeds=r["seeds"], item_mean_us=r["item_estimate"]["mean"],
            item_ci95_low_us=r["item_estimate"]["ci95"][0], item_ci95_high_us=r["item_estimate"]["ci95"][1],
            item_values_us=r["item_estimate"]["values"], reference_mean_us=r["reference_estimate"]["mean"],
            delta_mean_us=r["delta"]["mean"], delta_ci95_low_us=r["delta"]["ci95"][0],
            delta_ci95_high_us=r["delta"]["ci95"][1], gain_pct=r["gain_pct"],
            be_item_bytes_mean=r["be_item_mean"] if r["has_be"] else None,
            be_reference_bytes_mean=r["be_reference_mean"] if r["has_be"] else None,
            be_ratio=r["be_ratio"], be_seed_ratios=r["be_seed_ratios"], be_delta_mean_bytes=be_delta["mean"],
            be_delta_ci95_low_bytes=be_delta["ci95"][0], be_delta_ci95_high_bytes=be_delta["ci95"][1],
            be_txops_item_mean=r["be_txops_item_mean"], be_txops_reference_mean=r["be_txops_reference_mean"],
            ds_cts_events_item_mean=r["ds_cts_events_item_mean"],
            ds_cts_received_events_item_mean=r["ds_cts_received_events_item_mean"],
            selection_delta_mean_us=sd["mean"], selection_delta_ci95_low_us=sd["ci95"][0],
            selection_delta_ci95_high_us=sd["ci95"][1], selection_gain_pct=sel.get("gain_pct"),
            classification=r["classification"]).items()})
    return buffer.getvalue()


def _ms(us):
    return "—" if us is None else f"{us / 1000:.3f}"


def _pct(x):
    return "—" if x is None else f"{x:+.1f}"


def _num(x, digits=3):
    return "—" if x is None else f"{x:.{digits}f}"


def _dci(est, scale=1000.0, digits=3):
    """'Δ (낮음, 높음)' — 기본 ms."""
    if est is None:
        return "—"
    return (f"{est['mean'] / scale:+.{digits}f} ({est['ci95'][0] / scale:+.{digits}f}, "
            f"{est['ci95'][1] / scale:+.{digits}f})")


def _mb(est):
    return _dci(est, scale=1e6, digits=2)


def markdown(value) -> str:
    """사람이 읽는 표(한국어). `summary.json`만으로 다시 만들 수 있다(audit가 바이트를 맞댄다)."""
    prov = value["provenance"]
    cross = prov["crosscheck"]
    cross_text = rc.crosscheck_text(cross, f"{cross['status']}({', '.join('/'.join(x) for x in cross['interpreters'])}"
                                           f"{'' if cross['cross_interpreter'] else ' — **같은 인터프리터끼리의 비교**'})")
    lines = [
        "# CWds 후속 — AGILE LOW 분해·독립 seed (결정 47–51) — 요약 초안 (저자 검토 전)", "",
        f"계획 SHA `{value['plan_sha']}` · 관문 compat {prov['compat']['status']} · CPython 교차 확인 {cross_text} · 계산 "
        f"{value['interpreter']['python_implementation']} {value['interpreter']['python_version']} · 선별 계획 SHA "
        f"`{prov['screen_plan_sha']}` · summary45 SHA `{prov['screen_summary45_sha256']}`", "",
        "주 지표 = 최악 VO STA 조각 p95(ms, 16000 B는 E·F 코호트, 160 B는 하네스 구간 KPI). Δ = 항목 − 기준(같은 seed 짝, "
        "CI95 Student t — seed 1–3은 df 2, seed 4–8은 df 4). 이득 % = (기준 − 항목) / 기준 × 100. BE 비 = BE 성공 바이트 "
        "평균 비(STA·AP, 결정 44). 인과를 말하지 않는다 — 차이와 CI만 적는다.", "",
        "**워밍업 [0, 1 s)**: B 계열(B-BE5·B-PA3·B-0)과 선별 AGILE-LOW = AGILE LOW 설정, M4·메뉴 v2 항목·C 항목 = 기본값. "
        "B 항목 − AGILE-LOW는 워밍업이 같고, B 항목 − M4는 선별의 AGILE-LOW − M4와 같은 워밍업 차이를 안는다. "
        "B 항목의 측정 구간 값은 1 s 행동으로 걸고 창마다 확인했다(러너 독스트링).", "",
        "## B — AGILE LOW 분해 (결정 48, seed 1–3)", "",
        "| 조건 | 항목 | 워밍업 | p95 ms (CI95) | 대 M4: Δ ms (CI95) | 이득 % | BE 비 | 대 메뉴 v2 최선: Δ ms (CI95) | 이득 % | BE 비 |",
        "|---|---|---|---|---|---|---|---|---|---|"]
    rows = value["rows"]

    def find(part, c, item, ref):
        for r in rows:
            if (r["part"], r["condition"], r["item"], r["reference"]) == (part, c, item, ref):
                return r
        return None

    part_b = value["part_b"]
    # 순서는 계획 설계에서 — JSON 왕복(키 정렬) 뒤에도 같은 바이트가 나오게(audit가 다시 만들어 맞댄다).
    conds = value["design"]["conditions"]
    for c, block in ((c, part_b[c]) for c in conds):
        best = block["menu_best"]["item"]
        for label in block["order"]:
            est = block["estimates"][label]
            vs_m4 = find("B", c, label, cs.M4)
            vs_best = find("B", c, label, best)
            lines.append(
                f"| {c} | {name_of(label)}{' (메뉴 v2 최선)' if label == best else ''} | {warmup_of(label)} | "
                f"{_ms(est['mean'])} ({_ms(est['ci95'][0])}, {_ms(est['ci95'][1])}) | "
                f"{_dci(vs_m4['delta']) if vs_m4 else '—'} | {_pct(vs_m4['gain_pct']) if vs_m4 else '—'} | "
                f"{_num(vs_m4['be_ratio']) if vs_m4 else '—'} | {_dci(vs_best['delta']) if vs_best else '—'} | "
                f"{_pct(vs_best['gain_pct']) if vs_best else '—'} | {_num(vs_best['be_ratio']) if vs_best else '—'} |")
    lines += ["", "### 분해 — AGILE-LOW − M4 차이와 두 요소 항목의 차이 칸 (Δ ms, CI95; 차이의 정의일 뿐 인과 단정 없음)", "",
              "가로 칸: 전체 = AGILE-LOW − M4(워밍업 다름) · BE5 단독 = B-BE5 − M4(워밍업 다름) · "
              "PA3 단독 = B-PA3 − M4(워밍업 다름) · "
              "PA3 위의 BE5 = AGILE-LOW − B-PA3(워밍업 같음) · BE5 위의 PA3 = AGILE-LOW − B-BE5(워밍업 같음) · "
              "상호작용 = AGILE-LOW − B-BE5 − B-PA3 + M4(워밍업 차이 포함). 마지막 칸은 CI95가 0 밖인 칸.", "",
              "| 조건 | BE | 전체 | BE5 단독 | PA3 단독 | PA3 위의 BE5 | BE5 위의 PA3 | 상호작용 | CI95 0 밖 |",
              "|---|---|---|---|---|---|---|---|---|"]
    short = {"total_agile_low_minus_m4": "전체", "be5_alone_vs_m4": "BE5 단독", "pa3_alone_vs_m4": "PA3 단독",
             "be5_given_pa3_same_warmup": "PA3 위의 BE5", "pa3_given_be5_same_warmup": "BE5 위의 PA3",
             "interaction_vs_m4": "상호작용", "warmup_offset_b0_minus_m4": "워밍업 차이(B-0 − M4)",
             "be5_alone_same_warmup": "BE5 단독(B-BE5 − B-0)", "pa3_alone_same_warmup": "PA3 단독(B-PA3 − B-0)",
             "interaction_same_warmup": "상호작용(워밍업 같음)"}
    for c, block in ((c, part_b[c]) for c in conds):
        d = block["decomposition"]
        lines.append(f"| {c} | {'있음' if block['has_be'] else '없음'} | " + " | ".join(
            _dci(d[k]) for k in ("total_agile_low_minus_m4", "be5_alone_vs_m4", "pa3_alone_vs_m4",
                                 "be5_given_pa3_same_warmup", "pa3_given_be5_same_warmup", "interaction_vs_m4"))
                     + f" | {', '.join(short[k] for k in block['decomposition_excludes_zero']) or '—'} |")
    if value["warmup_control_included"]:
        lines += ["", "워밍업 대조 묶음 `warmup-control`(B-0, 결정 50) 포함 — 워밍업이 같은 2×2:", "",
                  "| 조건 | 워밍업 차이 B-0 − M4 | BE5 단독(B-BE5 − B-0) | PA3 단독(B-PA3 − B-0) | 상호작용(워밍업 같음) |",
                  "|---|---|---|---|---|"]
        for c, block in ((c, part_b[c]) for c in conds):
            d = block["decomposition"]
            lines.append(f"| {c} | " + " | ".join(_dci(d[k]) for k in (
                "warmup_offset_b0_minus_m4", "be5_alone_same_warmup", "pa3_alone_same_warmup",
                "interaction_same_warmup")) + " |")
    else:
        lines += ["", "**워밍업 대조 묶음 `warmup-control`(B-0, 워밍업만 AGILE LOW) 기록 없음** — 결정 50은 이 묶음을 "
                      "돌리기로 했다(`run --subset warmup-control` 뒤 summarize를 다시). 그 전까지 B 항목 − M4에 섞인 "
                      "워밍업 차이는 따로 재지 않은 상태다."]
    lines += ["", "## C — 메뉴 v2 새 항목의 독립 seed 확인 (결정 49, seed 4–8, 다시 고르지 않음)", "",
              "분류(결정 49·51, 결과 전 고정, 네 칸): 재현 = 선택 단계(seed 1–3)와 같은 방향이고 CI95가 0 밖 · 방향만 = "
              "같은 방향, 0 포함 · 불확정 = 반대 방향이고 0 포함, 또는 평균 차이가 정확히 0 · 반대 = 반대 방향, 0 밖. "
              "10 % 문턱은 편입 기준이라 여기서는 크기만 적는다.", "",
              "| 쌍 | 조건 | 비교 | 선택 단계 Δ ms (CI95, seed 1–3) | Δ ms (CI95, seed 4–8) | 이득 % | BE 비 (seed별) | BE Δ MB (CI95) | 분류 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["part"] != "C":
            continue
        seed_ratios = "—" if r["be_seed_ratios"] is None else ", ".join(f"{x:.2f}" for x in r["be_seed_ratios"])
        lines.append(
            f"| {r['pair']} | {r['condition']} | {r['item_name']} − {r['reference_name']} | "
            f"{_dci(r['selection']['delta'])} | {_dci(r['delta'])} | {_pct(r['gain_pct'])} | "
            f"{_num(r['be_ratio'])} ({seed_ratios}) | {_mb(r['be_delta'])} | **{r['classification']}** |")
    trade = value["part_c"]["tradeoff"]
    lines += ["", f"### 지연·BE 맞바꿈 — {trade['condition']} (결정 47)", "",
              "| 항목 | p95 ms seed 4–8 (CI95) | BE MB seed 4–8 (CI95) | BE Mbps | p95 ms seed 1–3 | BE Mbps seed 1–3 |",
              "|---|---|---|---|---|---|"]
    for label, it in ((x, trade["items"][x]) for x in value["design"]["tradeoff"]["items"]):
        p, b = it["primary"], it["be_bytes"]
        lines.append(f"| {it['name']} | {_ms(p['mean'])} ({_ms(p['ci95'][0])}, {_ms(p['ci95'][1])}) | "
                     f"{b['mean'] / 1e6:.2f} ({b['ci95'][0] / 1e6:.2f}, {b['ci95'][1] / 1e6:.2f}) | "
                     f"{it['be_mbps_mean']:.2f} | {_ms(it['selection_primary']['mean'])} | "
                     f"{it['selection_be_mbps_mean']:.2f} |")
    lines += ["", "| 비교 | p95 Δ ms (CI95, seed 4–8) | BE Δ MB (CI95, seed 4–8) | BE 비 | 선택 단계 p95 Δ ms (CI95, seed 1–3) |",
              "|---|---|---|---|---|"]
    for r in rows:
        if r["part"] == "C-tradeoff":
            lines.append(f"| {r['item_name']} − {r['reference_name']} | {_dci(r['delta'])} | {_mb(r['be_delta'])} | "
                         f"{_num(r['be_ratio'])} | {_dci(r['selection']['delta'])} |")
    counts = {label: sum(r["classification"] == label for r in rows if r["part"] == "C") for label in CLASSES}
    lines += ["", "## 메모", "",
              f"- BE Mbps = BE 성공 바이트 × 8 / 측정 구간 {MEASURE_US / 1e6:.0f} s.",
              "- BE 비의 짝 CI는 같은 seed 짝 BE 바이트 차이의 CI95로 적었다(결정 47 행의 표기 형식).",
              "- 분류 수(C1–C5): " + " · ".join(f"{label} {counts[label]}" for label in CLASSES) + ".",
              "- 수치 정본은 `summary.json`, 표 원본은 `items.csv`. `audit`가 원자료에서 다시 계산해 맞댄다."]
    reused = reused_series(value)
    if reused:  # 재사용 값이 없는 요약(13 µs 체인)은 이 줄이 없어 예전과 같은 바이트다
        lines.append("- 선별이 실험 E·F 요약 기록을 재사용한 값(선별 새 기록이 아님, 선별과 같은 출처·같은 seed 값): "
                     + "; ".join(f"{where} {c} {name_of(item)}" for where, c, item in reused)
                     + ". 그 기록에는 DS-CTS 이벤트(결정 35) 계측이 없어 그 칸은 비운다(값 None, 평균을 내지 않는다).")
    lines.append("")
    return "\n".join(lines)


def reused_series(value) -> list[tuple[str, str, str]]:
    """요약에서 선별 재사용 출처(`source`)가 붙은 값 열 — (어디, 조건, 항목), 계획 설계 순서."""
    out = []
    for c in value["design"]["conditions"]:
        block = value["part_b"][c]
        out += [("B", c, label) for label in block["order"] if block["values"][label].get("source")]
    for pair in value["part_c"]["pairs"]:
        for side in ("item", "reference"):
            if pair[f"selection_{side}"].get("source"):
                out.append((f"{pair['pair']} 선택 단계", pair["condition"], pair[side]))
    trade = value["part_c"]["tradeoff"]
    out += [("맞바꿈 선택 단계", trade["condition"], label) for label in value["design"]["tradeoff"]["items"]
            if trade["items"][label]["selection_values"].get("source")]
    return out


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_summary_set(out: Path, value: dict) -> dict:
    """세 파일을 한 벌로 쓴다. 내용을 다 만든 뒤 CSV·MD를 쓰고, 두 파일의 SHA를 실은 JSON을 **마지막에** 쓴다 —
    JSON이 한 벌의 확정 표시다. 중간에 멈추면 옛 JSON이 남아 새 CSV·MD의 SHA와 맞지 않으므로 audit가 FAIL을 낸다."""
    csv_body = csv_text(value["rows"]).encode("utf-8")
    md_body = markdown(value).encode("utf-8")
    value = dict(value, companion_sha256={"items.csv": cs.sha(csv_body), "summary.md": cs.sha(md_body)})
    cs.canonical(value)  # 정규화 실패면 아무것도 쓰지 않는다
    _write_bytes_atomic(out / "items.csv", csv_body)
    _write_bytes_atomic(out / "summary.md", md_body)
    cs.atomic_json(out / "summary.json", value)
    return value


def summarize(plan_path, output, screen_plan, screen_output, screen_summary45, *, crosscheck_path,
              compat_path=None, summary_dir=None, ef_summary=None, screen_compat_path=None) -> dict:
    """`ef_summary`(선택): 선별이 재사용한 E·F summary.json — 메뉴 최선(또는 C의 선별 값)이 16000 B M3인 조건이 있으면
    필요하다(`ScreenReuse`). 주면 요약 `provenance`에 그 파일·선별 compat SHA를, `ef_records`에 실제로 읽은 기록을 싣는다.
    주지 않으면 출력은 이 인자가 생기기 전과 같다(13 µs 재현)."""
    cs.require_cpython("summarize")
    plan = load_plan(plan_path)
    psha = plan_sha(plan)
    records = cs.load_records(plan, output, plan["subsets"]["default"])
    control_ids = plan["subsets"]["warmup-control"]
    control = cs.load_records(plan, output, control_ids, require_all=False)
    if control and len(control) != len(control_ids):
        raise ValueError(f"warmup-control 기록이 일부만 있다({len(control)}/{len(control_ids)}) — 전부 돌린 뒤 summarize")
    include_control = bool(control)
    screen = Screen(screen_plan, screen_output)
    compat = cs.read_json(compat_path or Path(output) / "compat.json")
    _check_gate_report(compat, plan, records, screen)
    cross = _check_crosscheck_report(cs.read_json(crosscheck_path), plan, records)
    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = cs.read_json(screen_summary45)
    _check_s45(s45, screen)
    reuse = None if ef_summary is None else ScreenReuse(screen, s45, ef_summary, screen_compat_path)
    new = {}
    for record in list(records.values()) + list(control.values()):
        t = record["task"]
        if t["kind"] in ("production", "control"):
            new[(t["condition"], t["item"], t["seed"])] = record["result"]
    part_b, rows_b = build_part_b(new, screen, s45, include_control, reuse)
    part_c, rows_c = build_part_c(new, screen, s45, plan_menu(plan), reuse)
    value = dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, draft=True,
        note="저자 검토 전 초안. 결정 47–51의 사전 등록 비교 그대로 계산.",
        decisions=list(DECISIONS), interpreter=cs.interpreter(), design=plan["design"],
        provenance=dict(compat=dict(status=compat["status"], checked_utc=compat["checked_utc"]), crosscheck=cross,
                        screen_plan_sha=screen.plan_sha, screen_output=str(screen.output.resolve()),
                        screen_summary45=str(Path(screen_summary45).resolve()),
                        screen_summary45_sha256=cs.sha(s45_bytes),
                        module_sha=cs.file_sha(Path(__file__).resolve())),
        warmup_control_included=include_control,
        records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(records.items())],
        control_records=[dict(task_id=tid, result_sha=r["result_sha"]) for tid, r in sorted(control.items())],
        screen_records=[dict(task_id=tid, result_sha=s) for tid, s in screen.used().items()],
        part_b=part_b, part_c=part_c, rows=rows_b + rows_c)
    if reuse is not None:
        # 재사용 출처는 인자를 줄 때만 싣는다 — 주지 않은 요약(13 µs 체인)은 예전과 같은 바이트다.
        value["provenance"].update(reuse.provenance())
        value["ef_records"] = [dict(key=k, result_sha=v) for k, v in sorted(reuse.used.items())]
    out = Path(summary_dir or Path(output) / SUMMARY_DIR)
    return write_summary_set(out, value)


# ======================================================================
# audit — 원자료(JSON)에서 다시 계산(시뮬레이터·summarize 계산 코드를 쓰지 않는다)
# ======================================================================
_A_T = {3: 4.302652729911275, 5: 2.7764451051977987}


def _a_dumps(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def _a_ci(xs):
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    h = _A_T[n] * math.sqrt(var) / math.sqrt(n)
    return m, m - h, m + h


def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def _a_class(sel_mean, lo, mid, hi):
    """결정 49·51 네 칸 — `classify`와 따로 짠 것."""
    if sel_mean == 0 or mid == 0:
        return CLASS_UNDETERMINED
    same = (sel_mean < 0) == (mid < 0)
    outside = lo > 0 or hi < 0
    if same:
        return CLASS_REPRODUCED if outside else CLASS_DIRECTION_ONLY
    return CLASS_OPPOSITE if outside else CLASS_UNDETERMINED


def _a_params_findings(t, res, b_items, windows) -> list[str]:
    """기록의 실효 파라미터 확인 요약을 계획 설계와 따로 맞댄다(측정 구간 창 수 포함)."""
    pc = res.get("params_check") or {}
    out = []
    if pc.get("windows_checked") != windows:
        out.append(f"창 확인 수 {pc.get('windows_checked')} ≠ {windows}")
    if t["mode"] == "b_family":
        spec = b_items[t["item"]]
        got = (pc.get("mode"), pc.get("sta_edca_aifsn"), pc.get("ap_edca_aifsn"), pc.get("sta_pedca_aifsn"),
               pc.get("legacy_ds_slot_aifsn"), pc.get("ds_cts_slot_base_aifsn"))
        want = ("b_family", spec["edca_aifsn"], spec["edca_aifsn"], spec["pedca"]["aifsn"],
                spec["legacy_ds_slot_aifsn"], spec["ds_cts_slot_base_aifsn"])
        if got != want:
            out.append(f"B 실효 파라미터 {got} ≠ 설계 {want}")
        if any(v != spec["pedca"] for v in (res.get("final_pedca_params") or {"-": None}).values()):
            out.append("B 최종 P-EDCA ≠ 설계")
        if res.get("standard") is not spec["standard_measured"]:
            out.append("B 표준 표시 ≠ 설계")
    else:
        expected = pc.get("expected") or {}
        if pc.get("mode") != "param" or not expected or any(
                {k: v.get(k) for k in expected} != expected
                for v in (res.get("final_pedca_params") or {"-": {}}).values()):
            out.append("C 최종 P-EDCA ≠ 계획한 행동")
    return out


def audit(plan_path, output, screen_plan, screen_output, screen_summary45, summary_path=None,
          report=None, *, ef_summary=None) -> tuple[int, dict]:
    """summary.json·items.csv·summary.md를 원자료에서 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL.

    CSV·MD에 찍히는 수치 칸(추정·CI·seed 값·BE 바이트·BE 시도·DS-CTS 이벤트·선택 단계 값·분류)을 모두 다시 계산하고,
    같은 (부분, 조건, 항목, 기준) 행이 둘 이상이면 FAIL이다(MD는 첫 행을, 대조는 한 행만 볼 수 있으므로).
    `ef_summary`(선택): 선별이 재사용한 16000 B M3 값(E·F 요약 기록)을 요약이 쓴 경우 그 파일 — 직접 읽어 다시 계산하고
    summary45 표·item_sources와 맞댄다(DS-CTS 이벤트 칸은 그 기록에 없어 None이어야 한다)."""
    cs.require_cpython("audit")
    findings = []

    def note(kind, detail):
        findings.append(dict(kind=kind, detail=detail))

    plan = json.loads(Path(plan_path).read_bytes())
    psha = hashlib.sha256(_a_dumps(plan)).hexdigest()
    kinds = [t["kind"] for t in plan["tasks"]]
    # 메뉴 판별 작업 수(B 54 + C) — v2: C 50 + QSRC 3 5 = 55, v3: C 30(비교쌍 셋) + 5 = 35(결정 135 ①)
    want_counts = AUDIT_TASK_COUNTS.get((plan.get("design") or {}).get("menu", "v2"))
    if (kinds.count("check"), kinds.count("production"), kinds.count("control")) != want_counts:
        note("plan", f"작업 수(관문, 본실험, 워밍업 대조)가 메뉴 판의 {want_counts}가 아니다")
    summary_file = Path(summary_path or Path(output) / SUMMARY_DIR / "summary.json")
    summary = json.loads(summary_file.read_bytes())
    b_items = plan["design"]["b_items"]
    design_ = plan["design"]
    windows = (design_["episode_us"] - design_["warmup_us"]) // design_["warmup_us"]
    vals, shas, control_shas = {}, {}, {}
    for t in plan["tasks"]:
        path = Path(output) / "tasks" / f"{t['task_id']}.json"
        if not path.exists():
            if t["kind"] != "control" or summary.get("warmup_control_included"):
                note("missing", t["task_id"])
            continue
        rec = json.loads(path.read_bytes())
        if (hashlib.sha256(_a_dumps(rec["result"])).hexdigest() != rec["result_sha"] or rec["plan_sha"] != psha
                or rec["task"] != t or rec["runtime"].get("source_sha") != plan["source_sha"]):
            note("record", f"{t['task_id']}: SHA·계획·task·소스 불일치")
        res = rec["result"]
        if res["checks"]["rejections"] != 0 or res["kpi"]["rejections"] != 0 or \
                res["checks"]["params_active"] is not True:
            note("record", f"{t['task_id']}: 거부 또는 파라미터 확인 실패")
        if (res["be"]["txops_sta"], res["be"]["txops_ap"]) != (res["be"]["rts_events_sta"], res["be"]["rts_events_ap"]):
            note("record", f"{t['task_id']}: BE TXOP ≠ BE RTS")
        if t["kind"] == "control":
            control_shas[t["task_id"]] = rec["result_sha"]
        else:
            shas[t["task_id"]] = rec["result_sha"]
        if t["kind"] in ("production", "control"):
            try:
                for problem in _a_params_findings(t, res, b_items, windows):
                    note("params", f"{t['task_id']}: {problem}")
            except (KeyError, TypeError, AttributeError) as exc:
                note("params", f"{t['task_id']}: {exc!r}")
            ds = res["mechanism"]["ds_cts"]
            vals[(t["condition"], t["item"], t["seed"])] = (
                res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                ds["events"], ds["received_events"])
    if summary.get("plan_sha") != psha:
        note("summary", "요약의 계획 SHA가 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("records", [])} != shas:
        note("summary", "요약이 가리키는 기록 SHA가 지금 기록과 다르다")
    if {r["task_id"]: r["result_sha"] for r in summary.get("control_records", [])} != control_shas:
        note("summary", "요약이 가리키는 워밍업 대조 기록 SHA가 지금 기록과 다르다")
    # 선별 기록 — 계획을 훑어 (조건, 항목, seed) → task id, 기록 SHA를 직접 확인
    splan = json.loads(Path(screen_plan).read_bytes())
    spsha = hashlib.sha256(_a_dumps(splan)).hexdigest()
    sindex = {(t["condition"], t["item"], t["seed"]): t["task_id"] for t in splan["tasks"]
              if t["kind"] in ("production", "supplement")}
    sread = {}
    # 선별이 재사용한 E·F 요약 기록(16000 B M3) — 인자를 줄 때만 읽는다. 값 다섯 칸 중 DS-CTS 둘은 그 기록에 없다(None).
    efvals, efsrc, efshas, efread, ef_sha = None, {}, {}, {}, None
    if ef_summary is not None:
        ef_bytes = Path(ef_summary).read_bytes()
        ef_sha = hashlib.sha256(ef_bytes).hexdigest()
        efvals = {}
        for rec in json.loads(ef_bytes)["records"]:
            task = rec["task"]
            if task.get("legacy") or task.get("be_mode") != "random" or task.get("candidate") != cs.M3:
                continue
            if hashlib.sha256(_a_dumps(rec["result"])).hexdigest() != rec["result_sha"]:
                note("ef_record", f"{task.get('task_id')}: SHA 불일치")
            c = f"16000B-{task['composition']}-{task['arrival']}"
            if (c, task["seed"]) in efvals:
                note("ef_record", f"{c} M3 seed {task['seed']}: E·F 기록이 둘 이상")
            res = rec["result"]
            be_bytes = (res["event_summary"]["be"]["sta"]["model_success_bytes"]
                        + res["event_summary"]["be"]["ap"]["model_success_bytes"])
            txops = sum(res["event_summary"]["sources"][f"BE_{role}_pedca{p}"]["rts_attempts"]
                        for role in ("sta", "ap") for p in (0, 1))
            efvals[(c, task["seed"])] = (res["measurement"]["worst_sta_fragment_p95_us"], be_bytes, txops, None, None)
            efsrc[(c, task["seed"])] = ("reused_ef", task.get("task_id"), res.get("fingerprint"))
            efshas[f"{c}|{cs.M3}|{task['seed']}"] = rec["result_sha"]

    def ef_reused(c, item, seeds):
        """선별 새 기록이 없고 선별이 E·F 기록을 재사용한 값인가(16000 B M3)."""
        return (item == cs.M3 and c.startswith("16000B-")
                and not any((c, item, s) in sindex for s in seeds))

    def sval(c, item, seed):
        if ef_reused(c, item, (seed,)):
            if efvals is None:
                raise KeyError(f"{c} {item} seed {seed}: 선별이 재사용한 E·F 기록 값 — audit에 --ef-summary가 필요하다")
            efread[f"{c}|{item}|{seed}"] = efshas[f"{c}|{item}|{seed}"]
            return efvals[(c, seed)]
        tid = sindex[(c, item, seed)]
        rec = json.loads((Path(screen_output) / "tasks" / f"{tid}.json").read_bytes())
        if hashlib.sha256(_a_dumps(rec["result"])).hexdigest() != rec["result_sha"] or rec["plan_sha"] != spsha:
            note("screen_record", f"{tid}: SHA·계획 불일치")
        sread[tid] = rec["result_sha"]
        res = rec["result"]
        ds = res["mechanism"]["ds_cts"]
        return (res["primary"]["value_us"], res["be"]["model_success_bytes"], res["be"]["txops_total"],
                ds["events"], ds["received_events"])

    s45_bytes = Path(screen_summary45).read_bytes()
    s45 = json.loads(s45_bytes)
    if s45.get("plan_sha") != spsha:
        note("summary45", "summary45의 계획 SHA가 선별 계획과 다르다")
    prov = summary.get("provenance", {})
    if prov.get("screen_plan_sha") != spsha or prov.get("screen_summary45_sha256") != \
            hashlib.sha256(s45_bytes).hexdigest():
        note("provenance", "요약의 선별 계획·summary45 SHA가 지금 입력과 다르다")
    if (prov.get("ef_summary_sha256") != ef_sha) or (("ef_records" in summary) != (ef_summary is not None)):
        note("provenance", "요약의 E·F 요약 출처(ef_summary_sha256·ef_records)가 감사 입력(--ef-summary)과 다르다")
    cond_names = plan["design"]["conditions"]
    expect = {}  # (part, cond, item, ref) -> 재계산

    def series(c, item, seeds, screen_side):
        """seed 순 (주 지표, BE 바이트, BE 시도, DS-CTS 이벤트, 그중 수신) 다섯 열. 없는 칸(E·F 재사용)은 열째 None."""
        rows_ = [sval(c, item, s) if screen_side else vals[(c, item, s)] for s in seeds]
        cols = [[r[k] for r in rows_] for k in range(5)]
        return tuple(None if any(x is None for x in col) else col for col in cols)

    def source_of(c, item, seeds, screen_side):
        return SOURCE_EF_REUSE if screen_side and ef_reused(c, item, seeds) else None

    def mean_(xs):
        return sum(xs) / len(xs)

    def add(part, c, item, ref, xi, xr, has_be, sel=None):
        pi, bi, ti, ei, ri = xi
        pr, br, tr = xr[0], xr[1], xr[2]
        mi, mr = mean_(pi), mean_(pr)
        d = _a_ci([a - b for a, b in zip(pi, pr)])
        e = dict(item_est=_a_ci(pi), ref_est=_a_ci(pr), item_values=pi, ref_values=pr, delta=d,
                 gain=(mr - mi) * 100.0 / mr,
                 be_item_mean=mean_(bi), be_ref_mean=mean_(br),
                 be_ratio=(sum(bi) / sum(br) if has_be and sum(br) else None),
                 be_seed_ratios=([a / b if b else None for a, b in zip(bi, br)] if has_be else None),
                 be_delta=(_a_ci([a - b for a, b in zip(bi, br)]) if has_be else None),
                 txops_item=mean_(ti), txops_ref=mean_(tr), ds_item=None if ei is None else mean_(ei),
                 ds_rcv_item=None if ri is None else mean_(ri),
                 sel=None, sel_gain=None, sel_be_ratio=None, cls=None, direction=None, has_be=has_be,
                 seeds=None)
        if sel is not None:
            spi, sbi = sel[0][0], sel[0][1]
            spr, sbr = sel[1][0], sel[1][1]
            sd = _a_ci([a - b for a, b in zip(spi, spr)])
            e["sel"] = sd
            e["sel_gain"] = (mean_(spr) - mean_(spi)) * 100.0 / mean_(spr)
            e["sel_be_ratio"] = sum(sbi) / sum(sbr) if has_be and sum(sbr) else None
            e["direction"] = "item_lower" if sd[0] < 0 else ("item_higher" if sd[0] > 0 else "zero")
            if part == "C":  # 결정 49·51 분류는 사전 등록 비교쌍에만
                e["cls"] = _a_class(sd[0], d[1], d[0], d[2])
        expect[(part, c, item, ref)] = e

    def same_values(where, got_series, data, source=None):
        names = ("primary", "be_bytes", "be_txops", "ds_cts_events", "ds_cts_received_events")
        if any(got_series.get(name) != data[k] for k, name in enumerate(names)):
            note("values", where)
        if got_series.get("source") != source:
            note("values", f"{where}: 출처 표시 {got_series.get('source')!r} 대 감사 {source!r}")

    def close3(got_est, mine):
        return got_est is not None and all(_a_close(x, y) for x, y in zip(
            (got_est["mean"], *got_est["ci95"]), mine))

    try:
        rule = s45["rule45"]
        control = bool(summary.get("warmup_control_included"))
        b_labels = ["B-BE5", "B-PA3"] + (["B-0"] if control else [])
        terms = dict(plan["design"]["decomposition"]["terms"])
        if control:
            terms.update(plan["design"]["decomposition"]["control_terms"])
        for c in cond_names:
            has_be = int(c.split("-")[1].split("_be")[1]) > 0
            best = rule["final_menu_best"][c]["item"]
            block = summary["part_b"][c]
            if block["menu_best"]["item"] != best:
                note("menu_best", f"{c}: 요약 {block['menu_best']['item']} 대 summary45 {best}")
            if block.get("has_be") is not has_be:
                note("values", f"{c}: has_be")
            data = {lab: series(c, lab, (1, 2, 3), False) for lab in b_labels}
            for lab in (AGILE_LOW, cs.M4, best):
                if lab not in data:
                    data[lab] = series(c, lab, (1, 2, 3), True)
            if set(block["values"]) != set(data) or sorted(block.get("order", [])) != sorted(data):
                note("values", f"{c}: 항목 집합·순서 목록")
            for lab, d in data.items():
                same_values(f"{c} {lab}", block["values"].get(lab, {}), d,
                            source_of(c, lab, (1, 2, 3), lab not in b_labels))
                if not close3(block["estimates"].get(lab), _a_ci(d[0])):
                    note("estimate", f"{c} {lab}")
            pairs = [(x, cs.M4) for x in b_labels + [AGILE_LOW]] + [(AGILE_LOW, "B-PA3"), (AGILE_LOW, "B-BE5")]
            if control:
                pairs += [("B-BE5", "B-0"), ("B-PA3", "B-0")]
            pairs += [(x, best) for x in b_labels + [AGILE_LOW, cs.M4] if x != best]
            for item, ref in dict.fromkeys(pairs):
                add("B", c, item, ref, data[item], data[ref], has_be)
                expect[("B", c, item, ref)]["seeds"] = [1, 2, 3]
            p = {k: v[0] for k, v in data.items()}
            if set(block["decomposition"]) != set(terms):
                note("decomposition", f"{c}: 칸 집합")
            outside = []
            for name, (plus, minus) in terms.items():
                mine = _a_ci([sum(p[x][i] for x in plus) - sum(p[y][i] for y in minus) for i in range(3)])
                if not close3(block["decomposition"].get(name), mine):
                    note("decomposition", f"{c} {name}")
                if mine[1] > 0 or mine[2] < 0:
                    outside.append(name)
            if sorted(block["decomposition_excludes_zero"]) != sorted(outside):
                note("decomposition", f"{c}: CI95 0 밖 목록 {block['decomposition_excludes_zero']} 대 {outside}")
        audit_specs = menu_specs(plan_menu(plan))
        for k, spec in enumerate(audit_specs["pairs"]):
            c = spec["condition"]
            if rule["final_menu_best"][c]["item"] != spec["item"] or rule["baseline"][c]["item"] != spec["reference"]:
                note("pair", f"{spec['pair']}: 선별 결과와 맞지 않는다")
            has_be = int(c.split("-")[1].split("_be")[1]) > 0
            xi, xr = series(c, spec["item"], SEEDS_C, False), series(c, spec["reference"], SEEDS_C, False)
            si, sr = series(c, spec["item"], (1, 2, 3), True), series(c, spec["reference"], (1, 2, 3), True)
            got_pair = summary["part_c"]["pairs"][k]
            if (got_pair["pair"], got_pair["condition"], got_pair["item"], got_pair["reference"]) != (
                    spec["pair"], c, spec["item"], spec["reference"]):
                note("pair", f"{spec['pair']}: 요약 part_c.pairs[{k}]의 이름·조건·항목·기준")
            for where, d, lab, side in (("values_item", xi, spec["item"], False),
                                        ("values_reference", xr, spec["reference"], False),
                                        ("selection_item", si, spec["item"], True),
                                        ("selection_reference", sr, spec["reference"], True)):
                same_values(f"{spec['pair']} {where}", got_pair[where], d, source_of(c, lab, (1, 2, 3), side))
            add("C", c, spec["item"], spec["reference"], xi, xr, has_be, sel=(si, sr))
            expect[("C", c, spec["item"], spec["reference"])].update(seeds=list(SEEDS_C), pair=spec["pair"])
        tc = audit_specs["tradeoff"]["condition"]
        measure_us = plan["design"]["measure_us"]
        for item in audit_specs["tradeoff"]["items"]:
            xi = series(tc, item, SEEDS_C, False)
            si = series(tc, item, (1, 2, 3), True)
            pi, bi = xi[0], xi[1]
            got_t = summary["part_c"]["tradeoff"]["items"].get(item) or {}
            same_values(f"tradeoff {item}", got_t.get("values", {}), xi)
            same_values(f"tradeoff {item} selection", got_t.get("selection_values", {}), si,
                        source_of(tc, item, (1, 2, 3), True))
            if not (close3(got_t.get("primary"), _a_ci(pi)) and close3(got_t.get("be_bytes"), _a_ci(bi))
                    and _a_close(got_t.get("be_mbps_mean"), mean_(bi) * 8 / measure_us)
                    and close3(got_t.get("selection_primary"), _a_ci(si[0]))
                    and close3(got_t.get("selection_be_bytes"), _a_ci(si[1]))
                    and _a_close(got_t.get("selection_be_mbps_mean"), mean_(si[1]) * 8 / measure_us)):
                note("tradeoff", item)
        for item, ref in audit_specs["tradeoff"]["pairs"]:
            add("C-tradeoff", tc, item, ref, series(tc, item, SEEDS_C, False), series(tc, ref, SEEDS_C, False), True,
                sel=(series(tc, item, (1, 2, 3), True), series(tc, ref, (1, 2, 3), True)))
            expect[("C-tradeoff", tc, item, ref)]["seeds"] = list(SEEDS_C)
        # 행 대조 — 같은 열쇠가 둘 이상인 행이 있으면 그것부터 FAIL(MD의 `find`는 첫 행, 대조는 마지막 행을 본다)
        got = {(r["part"], r["condition"], r["item"], r["reference"]): r for r in summary["rows"]}
        if len(got) != len(summary["rows"]):
            note("rows", f"같은 (부분, 조건, 항목, 기준) 행이 둘 이상: 행 {len(summary['rows'])} 대 열쇠 {len(got)}")
        if set(got) != set(expect):
            note("rows", f"행 집합 불일치: 요약에만 {sorted(set(got) - set(expect))[:3]}, 감사에만 "
                         f"{sorted(set(expect) - set(got))[:3]}")
        for key, e in expect.items():
            r = got.get(key)
            if r is None:
                continue
            part, _c, item, ref = key
            checks = [("item_mean", r["item_estimate"]["mean"], e["item_est"][0]),
                      ("item_ci95_low", r["item_estimate"]["ci95"][0], e["item_est"][1]),
                      ("item_ci95_high", r["item_estimate"]["ci95"][1], e["item_est"][2]),
                      ("reference_mean", r["reference_estimate"]["mean"], e["ref_est"][0]),
                      ("reference_ci95_low", r["reference_estimate"]["ci95"][0], e["ref_est"][1]),
                      ("reference_ci95_high", r["reference_estimate"]["ci95"][1], e["ref_est"][2]),
                      ("delta_mean", r["delta"]["mean"], e["delta"][0]),
                      ("delta_low", r["delta"]["ci95"][0], e["delta"][1]),
                      ("delta_high", r["delta"]["ci95"][1], e["delta"][2]),
                      ("gain_pct", r["gain_pct"], e["gain"]), ("be_ratio", r["be_ratio"], e["be_ratio"]),
                      ("be_item_mean", r["be_item_mean"], e["be_item_mean"]),
                      ("be_reference_mean", r["be_reference_mean"], e["be_ref_mean"]),
                      ("be_txops_item_mean", r["be_txops_item_mean"], e["txops_item"]),
                      ("be_txops_reference_mean", r["be_txops_reference_mean"], e["txops_ref"]),
                      ("ds_cts_events_item_mean", r["ds_cts_events_item_mean"], e["ds_item"]),
                      ("ds_cts_received_events_item_mean", r["ds_cts_received_events_item_mean"], e["ds_rcv_item"])]
            if e["be_delta"] is not None or r["be_delta"] is not None:
                rb = r["be_delta"] or {"mean": None, "ci95": [None, None]}
                eb = e["be_delta"] or (None, None, None)
                checks += [("be_delta_mean", rb["mean"], eb[0]), ("be_delta_low", rb["ci95"][0], eb[1]),
                           ("be_delta_high", rb["ci95"][1], eb[2])]
            if e["sel"] is not None or r.get("selection") is not None:
                sel = r.get("selection") or {}
                sd = sel.get("delta") or {"mean": None, "ci95": [None, None]}
                es = e["sel"] or (None, None, None)
                checks += [("selection_delta_mean", sd["mean"], es[0]),
                           ("selection_delta_low", sd["ci95"][0], es[1]),
                           ("selection_delta_high", sd["ci95"][1], es[2]),
                           ("selection_gain_pct", sel.get("gain_pct"), e["sel_gain"]),
                           ("selection_be_ratio", sel.get("be_ratio"), e["sel_be_ratio"])]
            labels = dict(item_name=name_of(item), reference_name=name_of(ref), warmup_item=warmup_of(item),
                          warmup_reference=warmup_of(ref), has_be=e["has_be"], seeds=e["seeds"],
                          pair=e.get("pair") if part == "C" else None)
            for name, want in labels.items():
                if r.get(name) != want:
                    note("row", f"{key} {name}: 요약 {r.get(name)!r} 대 감사 {want!r}")
            if r["item_estimate"].get("values") != e["item_values"] or \
                    r["reference_estimate"].get("values") != e["ref_values"]:
                note("row", f"{key} seed 값")
            if r.get("classification") != e["cls"]:
                note("classification", f"{key}: 요약 {r.get('classification')} 대 감사 {e['cls']}")
            if part == "C" and r.get("classification") not in CLASSES:
                note("classification", f"{key}: 네 칸(결정 51) 밖의 분류 {r.get('classification')!r}")
            if r.get("selection_direction") != e["direction"]:
                note("row", f"{key} selection_direction: 요약 {r.get('selection_direction')} 대 감사 {e['direction']}")
            got_ratios, want_ratios = r.get("be_seed_ratios"), e["be_seed_ratios"]
            if (got_ratios is None) != (want_ratios is None) or (want_ratios is not None and (
                    len(got_ratios) != len(want_ratios)
                    or not all(_a_close(a, b) for a, b in zip(got_ratios, want_ratios)))):
                note("row", f"{key} be_seed_ratios")
            for name, a, b in checks:
                if not _a_close(a, b):
                    note("row", f"{key} {name}: 요약 {a} 대 감사 {b}")
    except (KeyError, TypeError, ZeroDivisionError, IndexError, AttributeError) as exc:
        note("missing_value", repr(exc))
    # 재사용 E·F 기록: 요약 목록 = 감사가 읽은 것, 그 값·출처 = 선별 계획에 묶인 summary45의 표·item_sources
    if ef_summary is not None:
        if {r.get("key"): r.get("result_sha") for r in summary.get("ef_records", [])} != efread:
            note("ef_record", "요약의 ef_records가 감사가 읽은 E·F 기록과 다르다")
        for c in sorted({k.split("|")[0] for k in efread}):
            try:
                got = [efvals[(c, s)] for s in (1, 2, 3)]
                cell = s45["table"][c][cs.M3]
                if [cell["primary"], cell.get("be_bytes"), cell.get("be_txops")] != \
                        [[g[k] for g in got] for k in range(3)]:
                    note("ef_record", f"{c} M3: E·F 기록 값이 summary45 표와 다르다")
                if [(x.get("kind"), x.get("task_id"), x.get("fingerprint")) for x in s45["item_sources"][c][cs.M3]] \
                        != [efsrc[(c, s)] for s in (1, 2, 3)]:
                    note("ef_record", f"{c} M3: E·F 기록이 summary45 item_sources(task id·지문)와 다르다")
            except (KeyError, TypeError, AttributeError) as exc:
                note("ef_record", f"{c} M3: {exc!r}")
    # 요약이 가리키는 선별 기록: 감사가 읽은 것을 모두 담고, 각 SHA가 지금 파일과 같아야 한다.
    listed = {r["task_id"]: r["result_sha"] for r in summary.get("screen_records", [])}
    if not set(sread) <= set(listed):
        note("summary", "요약의 선별 기록 목록에 감사가 쓴 기록이 빠졌다")
    for tid, digest in listed.items():
        try:
            rec = json.loads((Path(screen_output) / "tasks" / f"{tid}.json").read_bytes())
            if rec["result_sha"] != digest or hashlib.sha256(_a_dumps(rec["result"])).hexdigest() != digest:
                note("summary", f"선별 기록 {tid}의 SHA가 요약과 다르다")
        except (OSError, KeyError, ValueError) as exc:
            note("summary", f"선별 기록 {tid}: {exc!r}")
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
    except (KeyError, TypeError, OSError) as exc:
        note("companion", repr(exc))
    status = "PASS" if not findings else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, status=status, audited_utc=cs.utc_now(),
                 interpreter=cs.interpreter(), findings=findings, recomputed_rows=len(expect))
    cs.atomic_json(report or out / "audit.json", value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# CLI
# ======================================================================
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="결정 47–51 CWds 후속 러너(AGILE LOW 분해·독립 seed)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 고정(소스 커밋 필요)")
    p.add_argument("--plan", required=True, type=Path)
    p.add_argument("--menu", choices=sorted(MENU_SPECS), default=DEFAULT_MENU,
                   help="비교쌍·선별 재실행의 메뉴 판 — v3(기본, 표준 타이밍 재선별, 결정 135 ①) 또는 v2(13 µs 재현)")
    r = sub.add_parser("run", help="작업 실행·재개")
    r.add_argument("--plan", required=True, type=Path)
    r.add_argument("--output", required=True, type=Path)
    r.add_argument("--workers", type=int, default=10)
    r.add_argument("--stop-file", type=Path)
    picked = r.add_mutually_exclusive_group()
    picked.add_argument("--task-ids", help="쉼표로 구분한 task ID(기본: default 묶음, 계획 순서)")
    picked.add_argument("--subset", help="계획의 묶음(gate, default, part-b, part-c, cpython-crosscheck, warmup-control)")
    r.add_argument("--compat", type=Path, help="관문 compat 보고(기본 <output>/compat.json) — 관문 밖 작업의 전제")
    r.add_argument("--retry-failed", action="store_true", help="실패 기록을 보관하고 그 작업을 다시 돌린다")
    r.add_argument("--max-failures", type=int, default=5, help="이번 실행에서 실패가 이만큼이면 새 배정 중단")
    for name in ("compat", "summarize", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True, type=Path)
        s.add_argument("--output", required=True, type=Path)
        s.add_argument("--screen-plan", required=True, type=Path, help="선별 plan.json (읽기만)")
        s.add_argument("--screen-output", required=True, type=Path, help="선별 결과 폴더(tasks/ 가 있는 곳, 읽기만)")
        if name == "compat":
            s.add_argument("--report", type=Path)
        else:
            s.add_argument("--screen-summary45", required=True, type=Path,
                           help="선별 summary45/summary.json (읽기만)")
        if name in ("summarize", "audit"):
            s.add_argument("--ef-summary", type=Path,
                           help="선별이 재사용한 실험 E·F summary.json(읽기만) — 메뉴 최선이 16000 B M3인 조건이 있으면 필요")
        if name == "summarize":
            s.add_argument("--crosscheck", required=True, type=Path, help="crosscheck 보고(PASS여야 함)")
            s.add_argument("--compat", type=Path)
            s.add_argument("--screen-compat", type=Path,
                           help="선별 compat 보고(기본 <screen-output>/compat.json) — --ef-summary 출처 대조용")
            s.add_argument("--summary-dir", type=Path)
        if name == "audit":
            s.add_argument("--summary", type=Path)
            s.add_argument("--report", type=Path)
    x = sub.add_parser("crosscheck", help="본실행(a)과 CPython(b) 폴더의 교차 확인 묶음 비교")
    x.add_argument("--plan", required=True, type=Path)
    x.add_argument("--a", required=True, type=Path, help="본실행(PyPy) 폴더")
    x.add_argument("--b", required=True, type=Path, help="CPython 폴더")
    x.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        value = create_plan(args.plan, args.menu)
        print(json.dumps(dict(plan_sha=plan_sha(value), counts=value["counts"]), ensure_ascii=False))
        return 0
    if args.command == "run":
        print(json.dumps(run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file,
                                   task_ids=args.task_ids, subset=args.subset, retry_failed=args.retry_failed,
                                   max_failures=args.max_failures, compat_path=args.compat), ensure_ascii=False))
        return 0
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.screen_plan, args.screen_output, args.report)
        print(json.dumps(dict(status=value["status"], compared=value["compared"], missing=len(value["missing"]),
                              mismatched=value["mismatched"], errors=value["errors"]), ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.a, args.b, args.report)
        print(json.dumps(dict(status=value["status"], shared=len(value["shared"]), missing=value["missing"],
                              mismatched=value["mismatched"]), ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                          crosscheck_path=args.crosscheck, compat_path=args.compat, summary_dir=args.summary_dir,
                          ef_summary=args.ef_summary, screen_compat_path=args.screen_compat)
        print(json.dumps(dict(rows=len(value["rows"]), classifications={
            r["pair"]: r["classification"] for r in value["rows"] if r["part"] == "C"}), ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, args.screen_plan, args.screen_output, args.screen_summary45,
                        args.summary, args.report, ef_summary=args.ef_summary)
    print(json.dumps(dict(status=value["status"], findings=len(value["findings"])), ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
