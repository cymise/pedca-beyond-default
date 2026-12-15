# 논문 결과 재현 안내

이 문서는 논문 **"기본값을 넘어: 차세대 무선랜 P-EDCA 적응은 언제 이득이 되는가"** 의 모든 표와 그림을
이 저장소에서 다시 만드는 방법을 정리한다. 명령은 모두 **저장소 루트에서** 실행한다.

목차

1. [환경과 결정성](#1-환경과-결정성)
2. [seed 세트](#2-seed-세트)
3. [이름 대응표(논문 이름과 코드 이름)](#3-이름-대응표논문-이름과-코드-이름)
4. [결과 폴더 구조와 공통 변수](#4-결과-폴더-구조와-공통-변수)
5. [계산 비용](#5-계산-비용)
6. [논문 항목 대응표(마스터 표)](#6-논문-항목-대응표마스터-표)
7. [단계별 실행(의존 순서)](#7-단계별-실행의존-순서)
8. [그림 다시 만들기](#8-그림-다시-만들기)
9. [시험 실행](#9-시험-실행)
10. [확인 필요 항목 모음](#10-확인-필요-항목-모음)

> **단계 이름에 대해.** 이 문서의 `P-1`, `4-1`, `6-3` 같은 이름은 실행 단계의 이름이고 결과 폴더 이름의 앞부분이다.
> 논문의 절 번호와는 관계가 없다(예: 단계 `4-1`은 논문 4.1절의 표 VII을 만들지만, 단계 `6-3`은 논문 6.3절과 6.5절에 함께 쓰인다).

---

## 1. 환경과 결정성

### 1.1 설치

```bash
git clone <이 저장소 URL> pedca-beyond-default
cd pedca-beyond-default
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # pytest, pytest-xdist
pip install matplotlib           # 그림(8절)만, --data-only면 불필요
```

| 용도 | 인터프리터 | 비고 |
|---|---|---|
| 계획(plan), 관문 대조(compat, check), 요약(summarize), 감사(audit) | CPython 3.10 이상 (`python3`) | 표준 라이브러리만 |
| 시뮬레이션 워커(`run`, 학습의 에피소드 워커) | **PyPy 3 권장** (`pypy3`) | CPython과 결과가 바이트 단위로 같고 몇 배 빠르다 |
| DQN 학습자, DQN 체크포인트(`.npz`)를 읽는 평가 계획 단계 | CPython + numpy | 논문 결과는 Python 3.11 + numpy 1.26.4(OpenBLAS), BLAS 단일 스레드로 만들었다 |

DQN 학습 전에는 BLAS를 단일 스레드로 고정한다.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
```

### 1.2 git 저장소가 필요하다

실험 러너의 `plan` 단계는 `git rev-parse HEAD`와 `git show HEAD:<경로>`로 **계획 파일과 시뮬레이터 소스가 커밋되어 있는지**
확인하고, 그 커밋과 소스 SHA-256을 계획에 기록한다. 이후 `run`, `summarize`, `audit`은 소스가 그대로인지 다시 대조한다.
따라서 다음을 지킨다.

- `git clone`으로 받은 저장소에서 실행한다. 압축 파일로 받았다면 `git init && git add -A && git commit -m snapshot`을 먼저 한다.
- 실행 도중에는 추적 파일을 고치지 않는다(`git status --porcelain --untracked-files=no`가 비어 있어야 한다).
- 결과 폴더 `experiments/results/`는 git 밖이다(`.gitignore`). 결과를 커밋하지 않는다.
- 일부 단계는 **앞 단계의 실행 기록이 같은 git 이력 안의 커밋에서 나왔는지** 확인한다(예: 단계 5-4가 단계 P-3의 매니페스트를 읽을 때).
  앞 단계부터 같은 클론에서 차례로 실행하면 문제가 없다.

### 1.3 결정성

- 시뮬레이터의 난수는 용도(트래픽 도착, 백오프, DSr, TXOP 길이 등)와 STA마다 분리된 스트림에서 뽑는다. 같은 seed와 설정은
  같은 결과를 낸다. 결과는 **워커 수와 무관**하다(각 실행이 독립된 작업이다).
- **PyPy와 CPython의 결과는 바이트 단위로 같다.** 각 러너에는 일부 작업을 CPython으로 다시 돌려 대조하는
  `cpython-crosscheck` 묶음과 `crosscheck` 하위 명령이 있다(7절의 각 단계 참조).
- 학습과 후속 평가에 쓰는 `--tick-accel`(트래픽 일정 예약, 안정 수신 건너뛰기, MAC 사건 사이 시간 건너뛰기)은 결과를 바꾸지 않고
  약 2.3–3배 빠르다. 단계 6-8부터 6-11까지 이 옵션을 켰고, 켬과 끔의 DQN 학습 결과가 바이트 단위로 같음을 확인했다.
- DQN 학습은 numpy와 BLAS의 부동소수 연산 순서에 의존한다. 위의 고정 환경(같은 numpy, BLAS 단일 스레드)에서는 서로 다른 기계에서도
  `final.npz`, 체크포인트, `transitions.csv`가 바이트 단위로 같았다. **DQN 실행 하나는 시작한 환경에서 끝까지** 돌린다
  (`--resume`으로 다른 환경에서 이어 돌리지 않는다).
- 시뮬레이터의 기본 동작은 `tests/test_activity.py`의 골든 지문(결과 해시)으로 고정되어 있다. 9절의 시험이 통과하면
  논문과 같은 시뮬레이터 동작이다.

### 1.4 공통 실행 패턴

대부분의 러너는 같은 흐름을 따른다.

1. `plan` — 실행 계획 `plan.json`을 만든다(설계, 작업 목록, git 커밋, 소스 SHA). 일부는 `experiments/plans/`의 커밋된 계획과 바이트 대조한다.
2. `run --subset gate` — **관문 작업**을 먼저 돌린다. 관문은 앞 단계와 같은 설정의 작업 몇 개다.
3. `rerun_chain.py check` — 새 결과와 앞 단계 결과의 **시뮬레이터 타이밍 설정이 같은지** 확인한다.
4. `compat` — 관문 작업의 결과가 **앞 단계의 기록과 바이트 단위로 같은지** 확인한다. 다르면 다음으로 넘어가지 않는다.
5. `run` (본 실행) → `summarize`(요약 표와 JSON) → `audit`(요약을 원기록에서 다시 계산해 대조).
6. `rerun_chain.py stamp` — 결과 폴더에 `simulator_timing.json`(어떤 타이밍 설정으로 돌았는지)을 남긴다.

`run`은 중단 후 같은 명령으로 다시 실행하면 끝난 작업을 건너뛴다(러너에 따라 `--resume` 또는 자동).

**CPython 교차 확인.** 요약 단계의 `--crosscheck`에는 둘 중 하나를 준다.

- (가) 그 러너의 `cpython-crosscheck` 묶음을 `python3`로 돌린 뒤 `crosscheck`로 대조한 보고(PASS).
- (나) 대표 교차 확인 보고를 근거로 생략을 기록한 파일:
  `python3 experiments/rerun_chain.py skip-crosscheck --plan <그 러너의 plan.json> --representative <대표 보고> --reason "<이유>" --out <파일>`.
  논문 결과는 정적 실행의 대표로 단계 4-4의 교차 확인(5회), 전환 시나리오 실행의 대표로 단계 5-1의 교차 확인(3회),
  RL 평가의 대표로 단계 6-3의 교차 확인을 실제로 수행하고, 나머지 단계는 (나)로 기록했다.

---

## 2. seed 세트

논문 표 II와 같다.

| 세트 | seed | 용도 | 코드 위치 |
|---|---|---|---|
| 선택 세트 | 1–3 | 정적 후보 선별, 메뉴 항목 선별, 시나리오 상한의 구간별 최선 설정 선택 | `experiments/cwds_screen.py` `SEEDS`, 각 러너의 선택(selection) 묶음 |
| 재측정 세트 | 4–8 | 정적 기본값 평가의 독립 재측정(표 VII) | `experiments/density_seed48.py` `SEEDS`, `experiments/cwds_followup.py` `SEEDS_C` |
| 평가 세트 | 19–23 | 시나리오 상한과 제어기 평가 | `experiments/eval_menu_rl_s3.py` `EVAL_SEEDS` |
| 검증 세트 | 24–28 | RL 학습 중 검증(체크포인트 선택 없음, 곡선 기록용) | `experiments/rl_capture_followup.py` `VALIDATION_SEEDS` |
| 추가 세트 A | 40–49 | 후속 분석(진입 기전, 선택 정책, 재학습 평가) | `rl_capture_followup.py` `NEW_SEEDS` |
| 추가 세트 B | 50–59 | 개수 기반 규칙의 사전 고정 평가(표 XV) | `rl_capture_followup.py` `RULE_SEEDS` |
| 학습 seed | 1–10 | RL 정책 10개(3GPP 학습은 1–3) | `rl_capture_followup.py` `RETRAIN_SEEDS` |

- RL 학습 에피소드의 시뮬레이션 seed는 1,000,000부터 시작하며(`pedca_sim/agent/menu_train.py` `S3T_SIM_SEED_BASE`) 위 세트와 겹치지 않는다.
- 평가와 검증 seed 19–28은 학습에 쓰지 못하도록 막혀 있다(`experiments/menu_rl_constants.py` `FORBIDDEN_SEEDS`).
- 논문에 나오지 않는 보조 단계 5-4는 평가 seed 9–13, 단계 P-5는 14–18을 쓴다.

---

## 3. 이름 대응표(논문 이름과 코드 이름)

### 3.1 설정 이름

코드 라벨 형식은 `a{P-EDCA AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC 문턱}_q{QSRC 문턱}`이다.
메뉴 항목 이름(M1 등)은 `pedca_sim/agent/menu.py`의 정의를 따른다.

| 논문 | 메뉴 이름 | 코드 라벨 | 뜻 |
|---|---|---|---|
| A0 | M4 | `a2_cw7-7_ds0_p1_q2` | 표준 초안 기본값(정책 P0) |
| A1 | M8 | `a2_cw7-7_ds0_p4_q1` | |
| A2 | M6 | `a2_cw3-7_ds0_p4_q1` | |
| A3 | M3 | `a2_cw1-3_ds0_p4_q1` | |
| A4 | M7 | `a2_cw1-3_ds0_p4_q2` | |
| A5 | M1 | `a2_cw7-7_ds2_p4_q1` | |
| OFF | OFF | `nopedca_be3` | P-EDCA 끔, BE AIFSN 3 |
| (항목)+BE5 | 접미사 `-be5` (예: `M6-be5`) | | 같은 항목에 BE AIFSN 5 |
| QSRC만 | | `a2_cw7-7_ds0_p1_q1` | 표 VII 전용 후보 |
| PSRC만 | | `a2_cw7-7_ds0_p4_q2` | 표 VII 전용 후보 |
| AIFSN 1 후보 | | `a1_cw3-7_ds0_p4_q1` | 표 VII 전용 후보 |

### 3.2 시나리오, 정책, 메뉴

| 논문 | 코드 |
|---|---|
| S_VO (VO4-BE12 → VO12-BE12 → VO4-BE12) | `S3a` (`pedca_sim/harness/spec.py` `S3A_DEFAULT_PHASES`) |
| S_BE (VO12-BE12 → VO12-BE0 → VO12-BE12) | `S3b` (`S3B_DEFAULT_PHASES`) |
| 지연 기준 선택 | 판(variant) `original` |
| BE 보호 선택 | 판 `beguard` |
| 메뉴 K = 13 (OFF 포함) | `MENU_V3_BE_OFF`, 학습 인자 `--menu v3-be-off` |
| 메뉴 K = 12 (OFF 없음) | `MENU_V3_BE` |
| P1* (고정 최선) | `P1star` |
| P2 (구간별 최선) | 구간마다 선택 세트의 최선 항목을 쓰는 일정(요약 파일의 `P2`) |

평가 러너의 인자 `--k15`와 `--k14`는 이름이 옛 메뉴 크기에서 왔지만 지금은 역할 이름이다.
`--k15` = **OFF를 포함한 13항목 상한 결과(단계 5-3 폴더)**, `--k14` = **12항목 상한 결과(단계 5-1 폴더)**.

---

## 4. 결과 폴더 구조와 공통 변수

그림 스크립트(8절)는 결과 폴더 이름을 고정해서 읽으므로 **아래 이름을 그대로** 쓴다. 7절의 명령은 이 변수를 전제로 한다
(bash 또는 zsh).

```bash
export R=experiments/results/std16
export D=20261123        # 본 실행 폴더 접미사
export D2=20261126       # 후속 분석 폴더 접미사
export W=8               # 동시 워커 수(코어 수에 맞춘다, 결과와 무관)
export PY=pypy3          # 시뮬레이션 워커
export CPY=python3       # 계획, 요약, 감사, DQN 학습자(numpy 필요한 단계)

# 앞 단계(입력과 교정)
export P1=$R/P-1_oracle_grid_$D        P2=$R/P-2_oracle_grid_density_$D
export P3=$R/P-3_density_seed48_$D     P4=$R/P-4_burst_spread_$D
export P5=$R/P-5_s3_spread_$D          P6=$R/P-6_main_1144_$D
export P7=$R/P-7_validation_0932_$D
# 4장 정적 평가
export R41=$R/4-1_default_inefficiency_$D  R42=$R/4-2_off_arrival_confirm_$D
export R43=$R/4-3_cwds_be_nopedca_$D       R44=$R/4-4_cwds_screen_$D
export R45=$R/4-5_cwds_followup_$D         GC=$R/4-5_group_completion_$D
export R46=$R/4-6_cwds_be5_$D
# 5장 상한
export R51=$R/5-1_s3_menu_v2_$D  R52=$R/5-2_beguard_$D  R53=$R/5-3_s3_menu_v2_off_$D
export S54=$R/5-4_s3_stage1_$D
# 6장 제어기
export C0=$R/6-0_v3_constants_$D  C=$R/6-2_main_rl_$D
export E=$R/6-3_rl_eval_s3_$D     L=$R/6-4_rl_lag_$D   RR=$R/6-5_rl_rule_$D
export S2=$R/6-7_s2_rl_$D
export M=$R/6-8_capture_mech_$D2  S=$R/6-8_capture_sel_$D2  C69=$R/6-9_dqn_nohuber_$D2
export P610=$R/6-10_retrain_eval_$D2  U=$R/6-11_rule_m1_$D2  OF=$R/offline_dqn_loss_fit_$D2
# 6.9절 3GPP, 두 BSS
export T=$R/7-1_s3_tr38838_$D        F72=$R/7-2_rl_eval_s3_tr_$D
export TJ=$R/7-3_s3_tr38838_jitter_$D  TR=$R/7-4_s3_tr38838_r20_$D
export C75=$R/7-5_main_tr_rl_$D      RT=$R/7-6_rl_eval_s3_trt_$D
export O=$R/8-1_obss_static_$D
# 자주 쓰는 입력
export EF=$P4/summary.json            # 단계 P-4 요약
export S3SEL=$S54/msdu160/selection   # 단계 5-4의 160 B 선택 기록
```

주요 출력 파일의 위치는 다음과 같다.

```
experiments/results/std16/
  P-6_main_1144_20261123/main_1144_calibrate_psrc_unlimited.csv   3.1절 교정
  4-1_default_inefficiency_20261123/{comparisons.csv, interactions.csv, summary.md, n16_vo4_msdu16000/runs.csv, ...}
  4-2_off_arrival_confirm_20261123/main/summary/{summary.md, summary.json, items.csv}
  4-3_cwds_be_nopedca_20261123/main/summary/...       4-4_cwds_screen_20261123/main/{summary, summary45}/...
  4-5_cwds_followup_20261123/main/summary/...         4-5_group_completion_20261123/summary.md
  4-6_cwds_be5_20261123/main/summary/...
  5-1_s3_menu_v2_20261123/main/summary/...   5-2_beguard_20261123/main/summary/...
  5-3_s3_menu_v2_off_20261123/main/summary/{summary.md, summary.json, items.csv}
  6-0_v3_constants_20261123/{derivation.md, derivation.json}
  6-2_main_rl_20261123/main_{tabq,dqn}_s{1..10}/{config.json, final.json|final.npz, 라운드별 저장본 폴더, validation.csv, curve.csv, ...}
  6-3_rl_eval_s3_20261123/summary/{summary.md, summary.json, capture.csv, rl_items.csv}
  6-4_rl_lag_20261123/summary/lag_capture.csv         6-5_rl_rule_20261123/summary/rule_capture.csv
  6-8_capture_mech_20261126/summary/summary.md        6-8_capture_sel_20261126/summary/summary.md
  6-10_retrain_eval_20261126/summary/summary.md       6-11_rule_m1_20261126/summary/summary.md
  offline_dqn_loss_fit_20261126/{summary.md, per_policy.csv}
  7-2_rl_eval_s3_tr_20261123/summary/generalization.{md,json,csv}
  7-6_rl_eval_s3_trt_20261123/summary/generalization.json
  _figures/   그림(8절)
```

---

## 5. 계산 비용

원 실행에서 측정한 벽시계 시간이다(괄호는 워커 수). 측정 기계가 단계마다 달랐으므로 규모만 참고한다. 워커 수를 늘리면 거의 비례해
줄어든다. "(추정)"은 실행 수와 비슷한 단계의 처리량으로 어림한 값이다.

| 단계 | 실행 수 | 벽시계(워커 수) | 논문 필요 |
|---|---:|---|---|
| P-6 교정 | 72 | 약 2분 | 3.1절 |
| P-7 0932 대조 | 60 | 약 5분 | 보조 |
| P-1 정적 격자 | 864 | 18분 (PyPy 5) | 입력 |
| P-2 밀도 격자 | VO 수 4개 격자 + 교차 확인 | 약 34분 (6) | 입력 |
| P-3 독립 seed | 375 | 약 13분 | 4-1의 재현 대조 |
| 4-1 기본값 재평가 | 720 | 21분 (6) | 표 VII |
| P-4 묶음과 펼침 | 153 | 약 25분 (추정) | 입력 |
| 5-4 S3 1단계 | 600 | 1.5–2시간 (추정, PyPy) | 입력(4-4 관문) |
| P-5 펼침 S3 | 선택 + 평가 | 약 12분 (추정, 8 이하) | 입력(5-1 관문) |
| 4-4 CWds 선별 | 524 | 53분 (11) | 표 VI, 그림 3, 4.3절 |
| 4-5 CWds 후속 | 124 | 15분 | 4.2절 |
| 4-5b 묶음 완료 | 재계산 | 1분 | 4.2절 |
| 4-6 BE AIFSN 5 | 164 | 18분 | 4.2절, 그림 3 |
| 4-3 OFF의 BE AIFSN | 55 | 7분 | 표 IX |
| 4-2 투입 방식 | 40 | 5분 (11) | 표 VIII |
| 5-1 상한 K = 12 | 460 | 1.3–1.6시간 (추정) | 5장 |
| 5-2 BE 보호 판 | 16 | 수 분 | 5장 |
| 5-3 상한 K = 13 | 28 | 수 분 | 표 X |
| 6-0 관측 상수 | 재계산 | 1분 미만 | 표 XI |
| 6-2 RL 학습 | 20 (TabQ 10, DQN 10) | DQN 1회 77–92분 (PyPy 워커 10), TabQ 1회 약 1.3시간 (추정) | 6장 전체 |
| 6-3 RL 평가 | 202 | 1,459초 (10) | 표 XII, 그림 4–6 |
| 6-4 지연 오라클 | 20 | 130초 | 표 XII |
| 6-5 규칙 기준선 | 20 | 155초 | 표 XII, 그림 4–6 |
| 7-1 3GPP 상한 | 273 | 35–50분 (추정) | 6.9절 |
| 7-3 3GPP 지터 | 117 | 35분 (4) | 보조 |
| 7-4 3GPP 20 Mb/s | 약 275 | 50–60분 (추정) | 보조 |
| 7-2 3GPP 평가 | 244 | 약 30분 (추정, 규칙 부분 246초) | 6.9절, 그림 7 |
| 7-5 3GPP 학습 | 6 | DQN 1회 약 2시간, TabQ 1회 약 1.75시간 | 6.9절, 그림 7 |
| 7-6 3GPP 학습 정책 평가 | 64 | 375초 | 그림 7 |
| 8-1 두 BSS | 159 | 약 1시간 45분 (10) | 보조 |
| 6-7 옛 S2 RL | 학습 2 + 평가 | 평가 197분 (8), 오라클 2.3분 | 보조 |
| 6-8 진입 기전 | 120 | 약 4분 | 표 XIII |
| 6-8 선택 정책 | 602 | 약 65분 | 표 XIV |
| 오프라인 DQN 손실 적합 | 시뮬레이션 없음 | 235초 (CPython) | 6.7절 |
| 6-9 DQN 재학습 | 10 | 1회 20–53분 (`--tick-accel`) | 표 XIV |
| 6-10 재학습 평가 | 202 | 약 8분 | 표 XIV, 6.6절 |
| 6-11 개수 기반 규칙 | 66 | 약 4분 | 표 XV |

합계는 학습을 뺀 실행이 약 12–16시간, RL 학습(6-2, 7-5, 6-9)이 약 45 작업-시간이다. 학습 실행들은 서로 독립이라
여러 기계나 프로세스로 나눠 돌릴 수 있다(단, DQN 하나는 한 환경에서 끝까지).

---

## 6. 논문 항목 대응표(마스터 표)

"수치 읽는 곳"의 경로는 4절 변수 기준이다. 정의 표는 코드 상수를 가리킨다.

### 6.1 표

| 논문 항목 | 단계 | 스크립트 | 출력 파일 | 수치 읽는 곳 |
|---|---|---|---|---|
| 표 I P-EDCA 기본값과 부호화 범위 | 정의 | — | — | `pedca_sim/config.py` `PedcaConfig`(독스트링의 범위, 기본값 `aifsn=2`, `cwmin=cwmax=7`, `cwds=0`, `psrc_threshold=1`, `qsrc_threshold=2`, `ds_duration`, `ds_cts_time`) |
| 표 II seed 세트 | 정의 | — | — | 2절 표의 코드 상수 |
| 표 III 시뮬레이션 파라미터 | 정의 | — | — | `pedca_sim/config.py` `TimingConfig`(slot 9, SIFS 16, PIFS 25 µs 등), `PhyConfig`(MCS 7, 80 MHz, 2 SS, GI 0.8, `ppdu_model="uhr_mu"`), `EdcaConfig`(`a_cwmin` 15, `a_cwmax` 1023, 재전송 한도 7, BA 256); `pedca_sim/scenarios.py` `intel_1144_config`와 `_VO_PERIOD_MIN_US`, `_VO_PERIOD_MAX_US`, `_BE_TXOP_SPAN_US`, `_AP_BE_CWMAX` |
| 표 IV 트래픽 | 정의 | — | — | `experiments/burst_spread_inputs.py` `FRAGMENT_BYTES`, `SPREAD_OFFSETS_US`; `experiments/tr38838_inputs.py` `RATE_BPS`, `FPS`, `SIZE_STD_FRACTION`, `PDB_US`, `PDB_AUX_US`, `PDB_TARGET`, `SPLIT_BYTES`; `pedca_sim/scenarios.py` |
| 표 V 기본값 평가 18조건 | 정의 + 4-1 | `default_inefficiency.py` | `$R41/plan` 사본 | `experiments/default_inefficiency.py` `CANDIDATES`, `STANDARD_CELLS`; 커밋된 계획 `experiments/plans/default_inefficiency/plan.json` |
| 표 VI 메뉴 항목 | 정의 (선별 근거 4-4) | `pedca_sim/agent/menu.py` | — | `MENU_V3`, `MENU_V3_BE`, `MENU_V3_BE_OFF`; 선별 근거는 `$R44/main/summary45/summary.md` |
| 표 VII 기본값과 고정 후보 비교 | 4-1 | `default_inefficiency.py` | `$R41/comparisons.csv`, `$R41/interactions.csv` | 기준이 기본값인 후보 행: `reference_p95_us_mean`(A0 p95), `default_gain_pct`(이득 %), `delta_reference_us_ci95_low/high`(별표), `be_txops_change_pct`(BE TXOP); 문턱 상호작용은 `interactions.csv`의 `p95_interaction_us_mean`, `..._ci95_low/high`, `ci_excludes_zero` |
| 표 VIII 투입 방식 | 4-2 | `off_arrival_confirm.py` | `$R42/main/summary/summary.md` | 1–3절. 본문의 선택 세트 값(+0.62, −10.41, −0.043, −9.21)은 같은 파일 1절의 기준 열 |
| 표 IX BE AIFSN(OFF) | 4-3 | `cwds_be_nopedca.py` | `$R43/main/summary/summary.md` | 1–3절 |
| 표 X 상한 | 5-3 (+5-1, 5-2) | `s3_menu_v2_off.py` | `$R53/main/summary/summary.json`, `summary.md` | `variants.<original/beguard>.k15.comparison`; `summary.md` 6절(관문), 7절(BE 비용), 8절(16000 B 묶음 완료). "OFF를 빼면 미충족"은 `$R51/main/summary/summary.md`, `$R52/main/summary/summary.md` |
| 표 XI RL 파라미터 | 정의 + 6-0 | `train_menu_rl.py`, `menu_rl_constants.py` | `$C0/derivation.md`, `$C/main_*_s*/config.json` | `pedca_sim/agent/menu_rl.py` `V3_EDGES`, `FEATURE_CENTER_V3`, `FEATURE_SCALE_V3`, `V3_Q_INIT_TABQ`; `train_menu_rl.py --help`의 기본값(`--gamma`, `--eps-*`, `--dqn-*`, `--huber-delta`); 학습 인자는 7.19절 |
| 표 XII 포착량 | 6-3, 6-4, 6-5 | `rl_capture.py`, `rl_lag_capture.py`, `rl_rule_capture.py` | `$E/summary/{summary.json, summary.md, capture.csv}`, `$L/summary/lag_capture.csv`, `$RR/summary/rule_capture.csv` | `capture.csv`(RL), `rule_capture.csv`(규칙), `lag_capture.csv`(지연 오라클); AGILE LOW 비교와 BE 비용은 `$E/summary/summary.md`의 해당 절 |
| 표 XIII 진입 기전 | 6-8 기전 | `rl_capture_followup.py` | `$M/summary/summary.md` | 전체 표(이 세트의 상한은 +3.28 ms) |
| 표 XIV RL 후속 | 6-8 선택, 6-10 | `rl_capture_followup.py` | `$S/summary/summary.md`, `$P610/summary/summary.md` | 각 요약의 주 표 |
| 표 XV 개수 기반 규칙 | 6-11 | `rl_capture_followup.py` | `$U/summary/summary.md` | 주 표, 6.8절 본문 수치 |

### 6.2 그림

| 논문 항목 | 단계 | 스크립트 | 출력 파일 | 데이터 출처 |
|---|---|---|---|---|
| 그림 1 P-EDCA 시간 흐름 | — | 원고 저장소의 개념도(이 저장소 밖) | — | 데이터 없음 |
| 그림 2 시나리오 | 정의 | `paper_a_figures.py --fig fig_scenarios` | `fig_scenarios.pdf` | 코드만(`spec.py`의 구간 정의, `eval_menu_rl_s3.py`의 `EPISODE_US`, `WARMUP_US`, `DECISION_US`, `OBS_WINDOW_US`, `PHASE_COMPOSITIONS`) |
| 그림 3 조건별 최선 설정 지도 | 4-1, 4-3, 4-4, 4-6 (5-3 대조) | `--fig fig4_best_map --compact` | `fig4_best_map.pdf` | (a) `$R41/<셀>/runs.csv`; (b) `$R44/main/summary45/items.csv`, `$R46/main/summary/items.csv`, `$R43/main/summary/items.csv`; `$R53/main/summary/summary.json`과 대조. 본문의 +21.0 %, +32.6 %는 `fig4_best_map.json` |
| 그림 4 포착량 | 6-3, 6-5 | `--fig fig_capture --compact` | `fig_capture.pdf` | `$E/summary/capture.csv`, `$RR/summary/rule_capture.csv` |
| 그림 5 경계 행동 | 6-3, 6-4, 6-5 | `--fig fig_boundary_actions --compact` | `fig_boundary_actions_1col.pdf` | `$E/tasks/eval-*.json`의 결정 구간별 행동 기록, `$L/tasks`, `$RR/tasks/rule-beguard-*` (부트스트랩 seed 20261125) |
| 그림 6 VO 지연과 BE | 6-3, 6-5 | `--fig fig_delay_be --compact` | `fig_delay_be.pdf` | `$E/summary/summary.json`, `$RR/summary/summary.json`, `$E/summary/capture.csv` |
| 그림 7 3GPP PDB | 7-2, 7-6 | `--fig fig_3gpp_pdb --compact` | `fig_3gpp_pdb.pdf` | `$F72/summary/generalization.json`, `$RT/summary/generalization.json` |

### 6.3 본문 수치

| 위치 | 수치 | 단계 | 읽는 곳 |
|---|---|---|---|
| 3.1절 교정 | P-EDCA p99 8.6–10.0 ms, 17 % 증가, 12대 10.0 → 13대 9.6 ms, EDCA 9.8–11.3 ms | P-6 | `$P6/main_1144_calibrate_psrc_unlimited.csv`의 `vo_pooled_p99_us`를 (`mode`, `num_sta`)별 seed 평균(`mode=ds`가 P-EDCA, `mode=vo`가 EDCA). 7.1절의 한 줄 명령 |
| 4.1절 | 표 VII 주변 문장 | 4-1 | 표 VII과 같은 파일, `$R41/summary.md` |
| 4.2절 A5 효과 | C1, C2, BE 비율 0.409 등 | 4-5 | `$R45/main/summary/summary.md` "C" 절 |
| 4.2절 묶음 완료 | | 4-5b | `$GC/summary.md` 1절 |
| 4.2절 BE AIFSN 5 | 162회 실행 결과 | 4-6 | `$R46/main/summary/summary.md` |
| 4.2절 OFF 15.31, A5 18.45, A5+BE5 18.18 ms | | 4-3, 4-4, 4-6 | `$R43/.../summary.md` 1절, `$R44/main/summary45`, `$R46/main/summary` |
| 4.2절 "A2가 OFF보다 1.65–2.09 ms 낮음" | | 4-3, 4-4 | **확인 필요**(10절) |
| 4.3절 | 메뉴 선별, QSRC 3의 득실(−0.24, 3.7배) | 4-4, 4-5 | `$R44/main/summary45/summary.md`, `$R45/main/summary/summary.md` |
| 5.4절 교차 비용 | +91.28, +100.40, +0.86, +3.15 | 5-1, 4-3 | **확인 필요**(10절) |
| 6.5절 | AGILE LOW 4.48, BE −26.7 % | 6-3 | `$E/summary/summary.md` AGILE 비교와 BE 비용 절 |
| 6.5절 | 16000 B 묶음 완료 29.85, −5.11 (P1* 28.99) | 6-3, 5-3 | `$E/summary/summary.md` 묶음 완료 절, `$R53/main/summary/summary.md` 8절 |
| 6.6절 안정성 | DQN 10.2 → 5.9 ms | 6-10 | `$P610/summary/summary.md` |
| 6.6절 안정성 | TabularQ 20.8 ms, 순위 상관, 상위 3 횟수 | 6-2 | **확인 필요**(10절) |
| 6.7절 | 오프라인 적합 30.0 % → 0.0 %(B), 12.0 %(C) | 오프라인 적합 | `$OF/summary.md`의 `replay` 일정 행 |
| 6.7절 | 에피소드 133개, 할인 이득, 전이 112,000개 등 | 6-2 | **확인 필요**(10절) |
| 6.9절 | 3GPP 상한, RL과 규칙의 PDB 충족 | 7-1, 7-2, 7-6 | `$F72/summary/generalization.md`, `$RT/summary/generalization.json` |

논문에 수치가 직접 나오지 않는 단계(입력이나 관문으로만 쓰임): P-1, P-2, P-3(4-1의 재현 대조), P-4, P-5, 5-4, P-7, 7-3, 7-4, 8-1, 6-7.

---

## 7. 단계별 실행(의존 순서)

4절의 변수를 먼저 설정한다. 각 단계는 **입력**, **관문**(넘어가기 전에 확인하는 것), **출력**, **논문 항목**을 적었다.
각 명령의 모든 플래그는 해당 스크립트의 `--help`와 대조했다.

의존 관계 요약:

```
P-6, P-7, 6-7                 (독립)
P-1 → P-2
P-3 → 4-1
P-4 → P-5
P-3 → 5-4
P-4, 5-4 → 4-4 → 4-5 → 4-5b
4-4, 4-5 → 4-6 → 4-3 → 4-2
P-5, 5-4 → 5-1 → 5-2 → 5-3 (4-3도 필요)
5-1 → 6-0 → 6-2 → 6-3 → 6-4, 6-5
5-1, 5-3 → 7-1 → 7-3, 7-4 ; 6-2, 6-3, 6-5, 7-1 → 7-2 ; 6-0 → 7-5 → 7-6
5-x → 8-1
6-3, 6-4 → 6-8 기전 → 6-8 선택 ; 6-2 → 오프라인 적합 ; 6-0 → 6-9 → 6-10 ; 6-3, 6-4, 6-5 → 6-11
```

### 7.1 P-6 시뮬레이터 교정(3.1절)

- 입력: 없음.
- 관문: 없음(교정용 독립 실행).

```bash
mkdir -p $P6
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --out $P6/main_1144_calibrate.csv
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --psrc-unlimited \
    --out $P6/main_1144_calibrate_psrc_unlimited.csv
# 논문 3.1절 수치(ms): mode=ds는 P-EDCA, mode=vo는 EDCA
$CPY -c "import csv,collections as c; d=c.defaultdict(list)
for r in csv.DictReader(open('$P6/main_1144_calibrate_psrc_unlimited.csv')): d[(r['mode'],int(r['num_sta']))].append(float(r['vo_pooled_p99_us']))
print({k: round(sum(v)/len(v)/1000, 2) for k, v in sorted(d.items())})"
```

- 출력: 두 CSV. 논문은 PSRC 상한 없음 파일만 쓴다.
- 논문 항목: 3.1절 "시뮬레이터 교정" 문단.

### 7.2 P-7 TGbn 0932 설정 대조(보조)

```bash
mkdir -p $P7
$PY experiments/validation_0932.py --scenario both --sim-time-s 10 --seeds 1,2,3 --jobs $W --out $P7/validation_0932.csv
```

- 출력: `validation_0932.csv`. 논문에 수치 인용 없음.

### 7.3 P-1 정적 격자(입력)

```bash
$PY experiments/oracle_grid.py --coarse --workers $W --out $P1
$CPY experiments/rerun_chain.py stamp --step P-1 --output $P1
```

- 출력: 격자 실행 기록. 메뉴 후보를 뿌리부터 다시 고를 때의 근원 자료다.

### 7.4 P-2 밀도 격자(입력)

```bash
for v in 4 8 12 16; do
  $PY experiments/oracle_grid.py --coarse --stas 16 --num-vo $v --seeds 1,2,3 --workers $W --out $P2/oracle_grid_density_vo$v
done
$CPY experiments/density_judgment.py --root $P2 --out $P2/oracle_grid_density_analysis
$CPY experiments/density_crosscheck.py plan --root $P2 --out $P2/oracle_grid_density_crosscheck
$PY  experiments/density_crosscheck.py run --plan $P2/oracle_grid_density_crosscheck/plan.json --workers $W
$CPY experiments/density_crosscheck.py summarize --plan $P2/oracle_grid_density_crosscheck/plan.json
$CPY experiments/rerun_chain.py stamp --step P-2 --output $P2
$CPY experiments/rerun_chain.py check --step P-2 --new $P2 --reference $P1
```

- 관문: `check`가 P-1과 같은 시뮬레이터 타이밍임을 확인한다.

### 7.5 P-3 독립 seed 재측정(4-1의 재현 대조용)

```bash
$CPY experiments/density_seed48.py plan
$PY  experiments/density_seed48.py run --out $P3 --workers $W
$CPY experiments/rerun_chain.py stamp --step P-3 --output $P3 --probe --bind-manifest $P3/run_manifest.json
```

- 출력: 15셀 × 25행(375행)과 `run_manifest.json`.

### 7.6 4-1 기본값 재평가(표 V, 표 VII)

- 입력: P-3.
- 관문: `reproduce`가 4-1의 결과 중 P-3과 같은 375행이 **정확히 같음**을 확인한다.

```bash
$CPY experiments/default_inefficiency.py plan
$PY  experiments/default_inefficiency.py run --out $R41 --workers $W
$CPY experiments/default_inefficiency.py summarize --out $R41
$CPY experiments/rerun_chain.py stamp --step 4-1 --output $R41 --probe --bind-manifest $R41/run_manifest.json
$CPY experiments/rerun_chain.py check --step 4-1 --new $R41 --reference $P3
$CPY experiments/default_inefficiency.py reproduce --out $R41 --reference $P3
```

- 출력: `comparisons.csv`, `interactions.csv`, `summary.md`, `reproduction.json`, 셀 폴더(`n16_vo4_msdu16000/runs.csv` 등, 720회).
- 논문 항목: 표 VII, 그림 3(a).

### 7.7 P-4 묶음 도착과 펼침 도착(입력)

- 출력 하위 폴더 이름은 `mini-main`이어야 한다(뒤 단계가 이 이름으로 원기록을 찾는다).

```bash
$CPY experiments/burst_spread.py plan --plan $P4/plan.json
IDS=$(for i in $(seq 0 152); do printf 'task-%03d,' $i; done); IDS=${IDS%,}
$PY  experiments/burst_spread.py run --plan $P4/plan.json --output $P4/mini-main --host-id mini-main --task-ids "$IDS" --workers $W
$CPY experiments/burst_spread.py summarize --plan $P4/plan.json --inputs $P4/mini-main --output $P4/summary.json
$CPY experiments/rerun_chain.py burst-spread-seal --root $P4
$CPY experiments/rerun_chain.py stamp --step P-4 --output $P4
```

- 출력: `summary.json`(이후 `$EF`). 4-4, P-5의 관문 입력.

### 7.8 5-4 S3 1단계(입력)

- 입력: P-3의 `run_manifest.json`, 그리고 사전 고정 선택을 적은 `$S54/approval.json`.
- `approval.json`은 저장소 밖 도구로 만들었다(**확인 필요**, 10절). 형식은 `experiments/s3_stage1.py`의 `verify_approval`이
  정하며, 정규 JSON(`s3_stage1.atomic_json`으로 쓰기)으로 다음을 담는다.
  - `plan_sha256`: 커밋된 `experiments/plans/s3_stage1/plan.json`의 SHA-256
  - 사전 고정한 선택 묶음: 시나리오 `["S3a", "S3b"]`, 주 지표 `"maximum phase relative regret"`,
    P1* 정규화 기준 `"selected composition three-seed mean p95"`, 관문 문턱 `gate_threshold_pct` = 10
  - `gate_scope` = `[160]`, `absolute_ms_threshold` = `null`
  - `evidence`: 위 선택을 적은 근거 파일의 `path`(절대 경로)와 `sha256`
  - `task_a_manifest`, `task_a_manifest_sha256`: `$P3/run_manifest.json`의 절대 경로와 SHA-256
  
  만든 뒤 `s3_stage1.verify_approval(<파일>, s3_stage1.committed(s3_stage1.PLAN))`가 예외 없이 끝나면 된다.
  경로가 절대 경로로 기록되므로 이 파일은 만든 기계에서만 유효하다. P-3을 같은 클론에서 먼저 돌려야 계보 대조를 통과한다.

- 관문: `freeze-eval`이 만든 평가 계획이 커밋된 `experiments/plans/std16/5-4_s3_stage1/msdu<N>/eval_plan.json`과 같아야 한다.

```bash
for N in 160 16000 1600; do
  EP=experiments/plans/std16/5-4_s3_stage1/msdu$N/eval_plan.json
  $PY  experiments/s3_stage1.py select      --vo-msdu-bytes $N --out $S54 --workers $W
  $CPY experiments/s3_stage1.py freeze-eval --vo-msdu-bytes $N --out $S54 --eval-plan $EP
  $PY  experiments/s3_stage1.py evaluate    --vo-msdu-bytes $N --out $S54 --eval-plan $EP --workers $W
  $CPY experiments/s3_stage1.py summarize   --vo-msdu-bytes $N --out $S54 --eval-plan $EP
  $CPY experiments/rerun_chain.py stamp --step 5-4 --output $S54/msdu$N
done
```

- 출력: `$S54/msdu<N>/{selection, selection.json, summary.json}`. `$S3SEL`(160 B 선택 기록)이 4-4와 5-1의 관문 입력.

### 7.9 P-5 펼침 도착 S3(입력)

```bash
PSHA=$(shasum -a 256 $P4/plan.json | cut -d' ' -f1)
PCOMMIT=$($CPY -c "import json; print(json.load(open('$P4/plan.json'))['git_commit'])")
$CPY experiments/s3_spread.py prepare-static --prior-root $P4 --prior-plan-sha $PSHA --prior-commit $PCOMMIT \
     --output $P5/static_reference.json
$CPY experiments/s3_spread.py plan --static-reference $P5/static_reference.json --output $P5/plan.json
$PY  experiments/s3_spread.py run --stage selection --plan $P5/plan.json --output $P5/selection --workers $W
$CPY experiments/s3_spread.py freeze-eval --plan $P5/plan.json --selection-dir $P5/selection --output $P5/eval_plan.json
$CPY experiments/s3_spread_audit.py --plan $P5/plan.json --static-root $P4 --eval-plan $P5/eval_plan.json \
     --selection-dir $P5/selection --output $P5/selection_audit.json
$PY  experiments/s3_spread.py run --stage evaluation --plan $P5/plan.json --eval-plan $P5/eval_plan.json \
     --output $P5/evaluation --workers $W
$CPY experiments/s3_spread.py summarize --plan $P5/plan.json --eval-plan $P5/eval_plan.json \
     --evaluation-dir $P5/evaluation --output $P5/summary.json
$CPY experiments/s3_spread_audit.py --plan $P5/plan.json --static-root $P4 --eval-plan $P5/eval_plan.json \
     --selection-dir $P5/selection --evaluation-dir $P5/evaluation --summary $P5/summary.json --output $P5/independent_audit.json
$CPY experiments/rerun_chain.py check --step P-5 --new $P5/selection --reference $P4/summary.json
$CPY experiments/rerun_chain.py stamp --step P-5 --output $P5
```

- 관문: `prepare-static`이 P-4의 정적 원기록 150개를 SHA로 대조한다. `check`가 타이밍 동일을 확인한다.
- 워커는 8 이하를 권장한다(원 실행 조건).

### 7.10 4-4 CWds 선별과 메뉴 항목(표 VI, 그림 3, 4.3절)

- 입력: `$EF`(P-4), `$S3SEL`(5-4).
- 관문: `--gate-first`로 관문 작업만 먼저 돌리고, `compat`이 P-4와 5-4의 같은 설정 기록과 바이트 동일을 확인한다.

```bash
$CPY experiments/cwds_screen.py plan --plan $R44/plan.json --standard-only
$PY  experiments/cwds_screen.py run --plan $R44/plan.json --output $R44/main --workers $W --gate-first
$CPY experiments/rerun_chain.py check --step 4-4 --new $R44/main --reference $EF --reference $S3SEL
$CPY experiments/cwds_screen.py compat --plan $R44/plan.json --output $R44/main --ef-summary $EF --s3-selection $S3SEL
$PY  experiments/cwds_screen.py run --plan $R44/plan.json --output $R44/main --workers $W
$PY  experiments/cwds_screen.py run --plan $R44/plan.json --output $R44/main --workers $W --subset be-bytes-160
$CPY experiments/cwds_screen.py summarize --plan $R44/plan.json --output $R44/main --ef-summary $EF --s3-selection $S3SEL
$CPY experiments/cwds_screen.py audit     --plan $R44/plan.json --output $R44/main --ef-summary $EF --s3-selection $S3SEL
$CPY experiments/cwds_screen_menu45.py summarize --plan $R44/plan.json --output $R44/main --ef-summary $EF --s3-selection $S3SEL
$CPY experiments/cwds_screen_menu45.py audit     --plan $R44/plan.json --output $R44/main --ef-summary $EF --s3-selection $S3SEL
# CPython 교차 확인(정적 실행의 대표, 5회)
$CPY experiments/cwds_screen.py run --plan $R44/plan.json --output $R44/cpython --subset cpython-crosscheck --workers 5
$CPY experiments/cwds_screen.py crosscheck --plan $R44/plan.json --a $R44/main --b $R44/cpython \
     --subset cpython-crosscheck --report $R44/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 4-4 --output $R44/main --also $R44/main/summary --also $R44/main/summary45
```

- 출력: `main/summary/`, `main/summary45/`(메뉴 항목 판정), `crosscheck.json`(이후 단계의 대표 교차 확인 보고).

### 7.11 4-5 CWds 후속과 4-5b 묶음 완료(4.2절)

```bash
SCR=(--screen-plan $R44/plan.json --screen-output $R44/main)
S45=(--screen-summary45 $R44/main/summary45/summary.json)
$CPY experiments/cwds_followup.py plan --plan $R45/plan.json
$PY  experiments/cwds_followup.py run --plan $R45/plan.json --output $R45/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-5 --new $R45/main --reference $R44/main
$CPY experiments/cwds_followup.py compat --plan $R45/plan.json --output $R45/main "${SCR[@]}"
$PY  experiments/cwds_followup.py run --plan $R45/plan.json --output $R45/main --workers $W
$PY  experiments/cwds_followup.py run --plan $R45/plan.json --output $R45/main --workers $W --subset warmup-control
$CPY experiments/rerun_chain.py skip-crosscheck --plan $R45/plan.json --representative $R44/crosscheck.json \
     --reason "정적 실행의 CPython 대조는 4-4 대표 실행으로 수행" --out $R45/crosscheck_skip.json
$CPY experiments/cwds_followup.py summarize --plan $R45/plan.json --output $R45/main "${SCR[@]}" "${S45[@]}" \
     --ef-summary $EF --crosscheck $R45/crosscheck_skip.json
$CPY experiments/cwds_followup.py audit --plan $R45/plan.json --output $R45/main "${SCR[@]}" "${S45[@]}" --ef-summary $EF
$CPY experiments/rerun_chain.py stamp --step 4-5 --output $R45/main --also $R45/main/summary
# 4-5b(새 시뮬레이션 없음)
$CPY experiments/group_completion.py summarize "${SCR[@]}" --followup-plan $R45/plan.json --followup-output $R45/main --summary-dir $GC
$CPY experiments/group_completion.py audit     "${SCR[@]}" --followup-plan $R45/plan.json --followup-output $R45/main --summary-dir $GC
```

- 관문: 관문 작업이 4-4의 같은 작업과 바이트 동일.
- 논문 항목: 4.2절의 A5 효과(`summary.md` "C" 절), 묶음 완료(`$GC/summary.md`), 4.3절 QSRC 3의 득실.

### 7.12 4-6 메뉴 항목과 BE AIFSN 5(4.2절, 그림 3)

```bash
$CPY experiments/cwds_be5.py plan --plan $R46/plan.json
$PY  experiments/cwds_be5.py run --plan $R46/plan.json --output $R46/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-6 --new $R46/main --reference $R44/main --reference $R45/main
$CPY experiments/cwds_be5.py compat --plan $R46/plan.json --output $R46/main "${SCR[@]}" \
     --followup-plan $R45/plan.json --followup-output $R45/main
$PY  experiments/cwds_be5.py run --plan $R46/plan.json --output $R46/main --workers $W
$CPY experiments/rerun_chain.py skip-crosscheck --plan $R46/plan.json --representative $R44/crosscheck.json \
     --reason "정적 실행의 CPython 대조는 4-4 대표 실행으로 수행" --out $R46/crosscheck_skip.json
$CPY experiments/cwds_be5.py summarize --plan $R46/plan.json --output $R46/main "${SCR[@]}" "${S45[@]}" \
     --ef-summary $EF --crosscheck $R46/crosscheck_skip.json
$CPY experiments/cwds_be5.py audit --plan $R46/plan.json --output $R46/main "${SCR[@]}" "${S45[@]}" --ef-summary $EF
$CPY experiments/rerun_chain.py stamp --step 4-6 --output $R46/main --also $R46/main/summary
```

### 7.13 4-3 P-EDCA 끔에서 BE AIFSN(표 IX)

```bash
B5=(--be5-plan $R46/plan.json --be5-output $R46/main)
$CPY experiments/cwds_be_nopedca.py plan --plan $R43/plan.json
$PY  experiments/cwds_be_nopedca.py run --plan $R43/plan.json --output $R43/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-3 --new $R43/main --reference $R44/main
$CPY experiments/cwds_be_nopedca.py compat --plan $R43/plan.json --output $R43/main "${SCR[@]}"
$PY  experiments/cwds_be_nopedca.py run --plan $R43/plan.json --output $R43/main --workers $W
$CPY experiments/rerun_chain.py skip-crosscheck --plan $R43/plan.json --representative $R44/crosscheck.json \
     --reason "정적 실행의 CPython 대조는 4-4 대표 실행으로 수행" --out $R43/crosscheck_skip.json
$CPY experiments/cwds_be_nopedca.py summarize --plan $R43/plan.json --output $R43/main "${SCR[@]}" "${S45[@]}" "${B5[@]}" \
     --crosscheck $R43/crosscheck_skip.json
$CPY experiments/cwds_be_nopedca.py audit --plan $R43/plan.json --output $R43/main "${SCR[@]}" "${S45[@]}" "${B5[@]}"
$CPY experiments/rerun_chain.py stamp --step 4-3 --output $R43/main --also $R43/main/summary
```

- 출력: `main/summary/{summary.md, items.csv}`. 5-3의 OFF 정적 기준 출처이기도 하다.

### 7.14 4-2 기본값과 OFF의 투입 방식 비교(표 VIII)

- 계획은 커밋된 `experiments/plans/off_arrival_confirm/plan.json`이다.
- 관문: 관문 작업이 4-5의 같은 작업 기록과 바이트 동일.

```bash
$CPY experiments/off_arrival_confirm.py plan
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-2 --new $R42/main --reference $R45/main
$CPY experiments/off_arrival_confirm.py compat --output $R42/main --reference $R45/main --reference-plan $R45/plan.json
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W
# CPython 교차 확인(작다)
$CPY experiments/off_arrival_confirm.py run --output $R42/cpython --subset cpython-crosscheck --compat $R42/main/compat.json
$CPY experiments/off_arrival_confirm.py crosscheck --a $R42/main --b $R42/cpython --report $R42/crosscheck.json
$CPY experiments/off_arrival_confirm.py summarize --output $R42/main --d72-summary $R43/main/summary/summary.json \
     --crosscheck $R42/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 4-2 --output $R42/main --also $R42/main/summary
```

- 참고: 논문 결과는 교차 확인을 4-4 대표 보고로 생략 기록했다. 이 러너는 커밋된 계획과 실행 계획(계획 + 결과 폴더 계보)이
  달라서, 생략 기록을 쓰려면 `off_arrival_confirm.output_plan(DEFAULT_PLAN, <결과>/main)`을 정규 JSON으로 써서
  `skip-crosscheck --plan`에 넘겨야 한다. 위처럼 실제 교차 확인을 하면 이 과정이 필요 없다.

### 7.15 5-1 시나리오 상한, 메뉴 K = 12(5장)

- 입력: P-5(`static_reference.json`, `selection`), `$S3SEL`.
- 관문: 관문 작업이 P-5와 5-4의 같은 설정 기록과 바이트 동일.

```bash
$CPY experiments/s3_menu_v2.py plan --plan $R51/plan.json --item-set menu_v3_be
$PY  experiments/s3_menu_v2.py run --plan $R51/plan.json --output $R51/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 5-1 --new $R51/main --reference $P5/static_reference.json \
     --reference $P5/selection --reference $S3SEL
$CPY experiments/s3_menu_v2.py compat --plan $R51/plan.json --output $R51/main \
     --d32-static $P5/static_reference.json --d32-selection $P5/selection --s1-selection $S3SEL
$PY  experiments/s3_menu_v2.py run --plan $R51/plan.json --output $R51/main --workers $W --subset selection
$CPY experiments/s3_menu_v2.py freeze --plan $R51/plan.json --output $R51/main
$PY  experiments/s3_menu_v2.py run --plan $R51/plan.json --output $R51/main --workers $W --subset evaluation
# CPython 교차 확인(전환 시나리오 실행의 대표, 3회)
$CPY experiments/s3_menu_v2.py run --plan $R51/plan.json --output $R51/cpython --subset cpython-crosscheck --workers 3 \
     --compat $R51/main/compat.json --eval-plan $R51/main/eval_plan.json
$CPY experiments/s3_menu_v2.py crosscheck --plan $R51/plan.json --a $R51/main --b $R51/cpython --report $R51/crosscheck.json
$CPY experiments/s3_menu_v2.py summarize --plan $R51/plan.json --output $R51/main --crosscheck $R51/crosscheck.json
$CPY experiments/s3_menu_v2.py audit     --plan $R51/plan.json --output $R51/main --crosscheck $R51/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 5-1 --output $R51/main --also $R51/main/summary
```

### 7.16 5-2 BE 보호 판(5장)

```bash
S3REF=(--s3-plan $R51/plan.json --s3-output $R51/main)
$CPY experiments/s3_menu_v2_beguard.py plan --plan $R52/plan.json "${S3REF[@]}"
$PY  experiments/s3_menu_v2_beguard.py run --plan $R52/plan.json --output $R52/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 5-2 --new $R52/main --reference $R51/main
$CPY experiments/s3_menu_v2_beguard.py compat --plan $R52/plan.json --output $R52/main "${S3REF[@]}"
$PY  experiments/s3_menu_v2_beguard.py run --plan $R52/plan.json --output $R52/main --workers $W --subset guarded
$CPY experiments/rerun_chain.py skip-crosscheck --plan $R52/plan.json --representative $R51/crosscheck.json \
     --reason "전환 시나리오 실행의 CPython 대조는 5-1 대표 실행으로 수행" --out $R52/crosscheck_skip.json
$CPY experiments/s3_menu_v2_beguard.py summarize --plan $R52/plan.json --output $R52/main "${S3REF[@]}" \
     --crosscheck $R52/crosscheck_skip.json --s3-crosscheck $R51/crosscheck.json
$CPY experiments/s3_menu_v2_beguard.py audit --plan $R52/plan.json --output $R52/main "${S3REF[@]}" \
     --crosscheck $R52/crosscheck_skip.json --s3-crosscheck $R51/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 5-2 --output $R52/main --also $R52/main/summary
```

### 7.17 5-3 시나리오 상한, 메뉴 K = 13(표 X)

- 입력: 5-1, 5-2, 4-3(OFF 정적 기준).

```bash
BGREF=(--bg-plan $R52/plan.json --bg-output $R52/main)
D72=(--d72-plan $R43/plan.json --d72-output $R43/main)
$CPY experiments/s3_menu_v2_off.py plan --plan $R53/plan.json --static-source decision72 "${S3REF[@]}" "${BGREF[@]}" "${D72[@]}"
$PY  experiments/s3_menu_v2_off.py run --plan $R53/plan.json --output $R53/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 5-3 --new $R53/main --reference $R51/main --reference $R43/main
$CPY experiments/s3_menu_v2_off.py compat --plan $R53/plan.json --output $R53/main "${S3REF[@]}" "${D72[@]}"
$PY  experiments/s3_menu_v2_off.py run --plan $R53/plan.json --output $R53/main --workers $W --subset selection
$CPY experiments/s3_menu_v2_off.py freeze --plan $R53/plan.json --output $R53/main "${D72[@]}"
$PY  experiments/s3_menu_v2_off.py run --plan $R53/plan.json --output $R53/main --workers $W --subset evaluation
$CPY experiments/rerun_chain.py skip-crosscheck --plan $R53/plan.json --representative $R51/crosscheck.json \
     --reason "전환 시나리오 실행의 CPython 대조는 5-1 대표 실행으로 수행" --out $R53/crosscheck_skip.json
$CPY experiments/s3_menu_v2_off.py summarize --plan $R53/plan.json --output $R53/main "${S3REF[@]}" "${BGREF[@]}" "${D72[@]}" \
     --crosscheck $R53/crosscheck_skip.json
$CPY experiments/s3_menu_v2_off.py audit --plan $R53/plan.json --output $R53/main "${S3REF[@]}" "${BGREF[@]}" "${D72[@]}" \
     --crosscheck $R53/crosscheck_skip.json
$CPY experiments/rerun_chain.py stamp --step 5-3 --output $R53/main --also $R53/main/summary
```

- `--static-source decision72`는 "OFF의 정적 기준을 4-3의 기록에서 가져온다"는 뜻의 선택지 이름이다.
- 논문 항목: 표 X, 5장 본문, 6장의 상한(P2)과 규칙 항목의 원천.

### 7.18 6-0 관측 상수 재도출(표 XI)

- 관문: 종료 코드 0이면 5-1 기록에서 다시 도출한 값이 코드 상수(`V3_EDGES`, `FEATURE_CENTER_V3`, `FEATURE_SCALE_V3`)와 같다. 1이면 다르다(학습으로 넘어가지 않는다).

```bash
$CPY experiments/menu_rl_constants.py derive --check --source $R51 --out $C0
```

### 7.19 6-2 RL 본 학습(6장 전체)

- 입력: 6-0 통과. DQN은 1.1절의 고정 환경(numpy, BLAS 단일 스레드)에서 실행한다.
- 실행 20개는 서로 독립이다.

```bash
ARGS=(--scenario s3train --episodes 10 --rounds 80 --validate-every 5 --menu v3-be-off --q-init -24 --active-pedca capable)
for s in $(seq 1 10); do
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo tabq --seed $s --worker-python $PY --workers $W --out $C/main_tabq_s$s
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo dqn  --seed $s --worker-python $PY --workers $W --out $C/main_dqn_s$s
done
# 중단되면 같은 명령에 --resume
```

- 출력: `config.json`, `final.json`(TabQ) 또는 `final.npz`(DQN), 라운드별 저장본(`round_*.json` 또는 `round_*.npz`), `validation.csv`, `curve.csv`, `episodes.csv`, `transitions.csv`.
- 표 XI의 값: `config.json`과 `train_menu_rl.py --help`의 기본값. 마지막 라운드(80)의 정책을 평가에 쓴다(검증값으로 고르지 않는다).

### 7.20 6-3 RL 평가(표 XII, 그림 4–6)

- 입력: 6-2의 최종 정책 20개, 5-3(`--k15`), 5-1(`--k14`).
- `plan`은 DQN `.npz`를 읽으므로 numpy가 있는 CPython으로 실행한다.
- 관문: 관문 작업(P0와 P2의 seed 19)이 5-1, 5-3의 같은 기록과 바이트 동일.

```bash
CP=()
for s in $(seq 1 10); do CP+=(--checkpoint $C/main_tabq_s$s/final.json); done
for s in $(seq 1 10); do CP+=(--checkpoint $C/main_dqn_s$s/final.npz); done
$CPY experiments/eval_menu_rl_s3.py plan --out $E "${CP[@]}" --k15 $R53 --k14 $R51
$CPY experiments/eval_menu_rl_s3.py run --out $E --subset gate --workers 2 --python $PY
$CPY experiments/rerun_chain.py check --step 6-3 --new $E --reference $R53/main --reference $R51/main
$CPY experiments/eval_menu_rl_s3.py compat --out $E
$CPY experiments/eval_menu_rl_s3.py run --out $E --subset evaluation --workers $W --python $PY
# CPython 교차 확인(RL 평가의 대표)
$CPY experiments/eval_menu_rl_s3.py run --plan $E/plan.json --out $E-cpython --subset cpython-crosscheck --workers 2 \
     --python $CPY --compat $E/compat.json
$CPY experiments/eval_menu_rl_s3.py crosscheck --plan $E/plan.json --a $E --b $E-cpython
$CPY experiments/rl_capture.py summarize --out $E
$CPY experiments/rl_capture.py audit --out $E
$CPY experiments/rerun_chain.py stamp --step 6-3 --output $E --also $E/summary
```

- `--checkpoint`는 평가할 정책 파일(TabularQ `final.json`, DQN `final.npz`)을 하나씩 넘긴다. 7.24, 7.25, 7.27절도 같다.
- `rl_capture.py summarize`는 `$E/crosscheck.json`을 읽는다. 교차 확인을 생략하려면 `--skip-crosscheck "<이유>"`를 준다.

### 7.21 6-4 지연 오라클과 6-5 규칙 기준선(표 XII, 그림 4–6)

```bash
# 6-4
$CPY experiments/eval_menu_rl_s3.py plan-lagged --out $L --k15 $R53 --k14 $R51
$CPY experiments/eval_menu_rl_s3.py run --out $L --subset gate --workers 1 --python $PY
$CPY experiments/eval_menu_rl_s3.py compat --out $L
$CPY experiments/eval_menu_rl_s3.py run --out $L --subset lagged --workers $W --python $PY
$CPY experiments/rl_lag_capture.py summarize --out $L --eval $E
$CPY experiments/rl_lag_capture.py audit --out $L --eval $E
# 6-5
$CPY experiments/eval_menu_rl_s3.py plan-rule --out $RR --k15 $R53 --k14 $R51
$CPY experiments/eval_menu_rl_s3.py run --out $RR --subset gate --workers 2 --python $PY
$CPY experiments/eval_menu_rl_s3.py compat --out $RR
$CPY experiments/eval_menu_rl_s3.py run --out $RR --subset rule --workers $W --python $PY
$CPY experiments/rl_rule_capture.py summarize --out $RR --eval $E
$CPY experiments/rl_rule_capture.py audit --out $RR --eval $E
for d in $L $RR; do $CPY experiments/rerun_chain.py stamp --step $(basename $d | cut -d_ -f1) --output $d --also $d/summary; done
```

- 규칙 항목(밀도가 낮을 때와 높을 때 쓸 항목)은 `plan-rule`이 5-3의 BE 보호 판 P2 일정에서 읽는다.
  측정 전에 확인하려면 `eval_menu_rl_s3.rule_references(k15, k14)`를 호출해 출력한다.

### 7.22 7-1 3GPP 응용 시나리오 상한(6.9절)

```bash
REP=(--representative $R44/crosscheck.json --representative $R51/crosscheck.json)
WHY="CPython 대조는 대표 실행(정적 4-4, 전환 5-1)으로 수행"
$CPY experiments/s3_tr38838.py plan --plan $T/plan.json --k15 $R53 --k14 $R51
$PY  experiments/s3_tr38838.py run --plan $T/plan.json --output $T/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 7-1 --new $T/main --reference $R51/main --reference $R53/main
$CPY experiments/s3_tr38838.py compat --plan $T/plan.json --output $T/main
$PY  experiments/s3_tr38838.py run --plan $T/plan.json --output $T/main --workers $W --subset selection
$CPY experiments/s3_tr38838.py freeze --plan $T/plan.json --output $T/main
$PY  experiments/s3_tr38838.py run --plan $T/plan.json --output $T/main --workers $W --subset evaluation
$CPY experiments/rerun_chain.py skip-crosscheck --plan $T/plan.json "${REP[@]}" --reason "$WHY" --out $T/crosscheck_skip.json
$CPY experiments/s3_tr38838.py summarize --plan $T/plan.json --output $T/main --crosscheck $T/crosscheck_skip.json
$CPY experiments/s3_tr38838.py audit     --plan $T/plan.json --output $T/main --crosscheck $T/crosscheck_skip.json
$CPY experiments/rerun_chain.py stamp --step 7-1 --output $T/main --also $T/main/summary
```

- 관문: 관문 작업이 5-1, 5-3의 16000 B 정적 기록과 바이트 동일.

### 7.23 7-3 지터 켬, 7-4 20 Mb/s(보조)

7-1과 같은 순서이며 `plan`에 `--jitter`(7-3) 또는 `--rate-mbps 20`(7-4)을 더한다. 7-3은 정적 묶음만 돌린다.

```bash
# 7-4
$CPY experiments/s3_tr38838.py plan --plan $TR/plan.json --k15 $R53 --k14 $R51 --rate-mbps 20
#   ... 7-1과 같은 gate, check(--step 7-4), compat, selection, freeze, evaluation, skip-crosscheck, summarize, audit ...
$CPY experiments/tr38838_static_compare.py --out $TR/compare \
     --source r10="$T/main:group=static,kind=static" \
     --source r20="$TR/main:group=static,kind=static,rate_mbps=20" \
     --source k14="$R51/main:kind=static,arrival=spread,payload=16000" --pair r10,r20
# 7-3
$CPY experiments/s3_tr38838.py plan --plan $TJ/plan.json --k15 $R53 --k14 $R51 --jitter
$PY  experiments/s3_tr38838.py run --plan $TJ/plan.json --output $TJ/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 7-3 --new $TJ/main --reference $R51/main --reference $R53/main
$CPY experiments/s3_tr38838.py compat --plan $TJ/plan.json --output $TJ/main
$PY  experiments/s3_tr38838.py run --plan $TJ/plan.json --output $TJ/main --workers $W --subset selection-static
$CPY experiments/tr38838_static_compare.py --out $TJ/compare \
     --source nojitter="$T/main:group=static,kind=static" --source jitter="$TJ/main:group=static,kind=static" \
     --source k14="$R51/main:kind=static,arrival=spread,payload=16000" --pair nojitter,jitter
$CPY experiments/rerun_chain.py stamp --step 7-3 --output $TJ/main
```

- 7-4는 끝에 `rerun_chain.py stamp --step 7-4 --output $TR/main --also $TR/main/summary`를 더한다.

### 7.24 7-2 동결 정책의 3GPP 평가(6.9절, 그림 7)

```bash
T3=(--k15 $R53 --k14 $R51 --s3tr-plan $T/plan.json --s3tr-output $T/main)
$CPY experiments/eval_menu_rl_s3_tr.py plan --out $F72 "${CP[@]}" "${T3[@]}" --rule-items tr38838,spread16000
$CPY experiments/eval_menu_rl_s3_tr.py run --out $F72 --subset gate --workers 4 --python $PY
$CPY experiments/rerun_chain.py check --step 7-2 --new $F72 --reference $T/main --reference $R53/main
$CPY experiments/eval_menu_rl_s3_tr.py compat --out $F72
$CPY experiments/eval_menu_rl_s3_tr.py run --out $F72 --subset evaluation --workers $W --python $PY
$CPY experiments/eval_menu_rl_s3_tr.py run --out $F72 --subset rule --workers $W --python $PY
G3=(--s3tr-plan $T/plan.json --s3tr-output $T/main --eval $F72)
$CPY experiments/tr38838_capture.py summarize "${G3[@]}" --k15 $R53 --rl16 $E/summary/summary.json \
     --rule16 $RR/summary/summary.json --skip-crosscheck "RL 평가의 CPython 대조는 6-3 대표 실행으로 수행"
$CPY experiments/tr38838_capture.py audit "${G3[@]}"
```

- `CP` 배열은 7.20절의 것이다.

### 7.25 7-5 3GPP 트래픽 학습과 7-6 평가(6.9절, 그림 7)

```bash
for s in 1 2 3; do
  for a in tabq dqn; do
    $CPY experiments/train_menu_rl.py "${ARGS[@]}" --traffic tr38838m1 --algo $a --seed $s \
         --worker-python $PY --workers $W --out $C75/main_tr_${a}_s$s
  done
done
CK=(); for a in tabq dqn; do for s in 1 2 3; do x=json; [ $a = dqn ] && x=npz; CK+=(--checkpoint $C75/main_tr_${a}_s$s/final.$x); done; done
$CPY experiments/eval_menu_rl_s3_trt.py plan --out $RT "${CK[@]}" "${T3[@]}"
$CPY experiments/eval_menu_rl_s3_trt.py run --out $RT --subset gate --workers 4 --python $PY
$CPY experiments/rerun_chain.py check --step 7-6 --new $RT --reference $T/main --reference $R53/main
$CPY experiments/eval_menu_rl_s3_trt.py compat --out $RT
$CPY experiments/eval_menu_rl_s3_trt.py run --out $RT --subset evaluation --workers $W --python $PY
WHY6="RL 평가의 CPython 대조는 6-3 대표 실행으로 수행"
$CPY experiments/tr38838_capture.py summarize "${G3[@]}" --k15 $R53 --rl16 $E/summary/summary.json \
     --rule16 $RR/summary/summary.json --skip-crosscheck "$WHY6" \
     --eval-retrained $RT --skip-retrained-crosscheck "$WHY6" --summary-dir $RT/summary
$CPY experiments/tr38838_capture.py audit "${G3[@]}" --eval-retrained $RT \
     --summary $RT/summary/generalization.json --report $RT/summary/generalization_audit.json
```

### 7.26 8-1 두 BSS, 서로 모두 들림(보조)

- 관문: 이웃 BSS가 조용한 관문 작업이 단일 BSS 정적 기록과 바이트 동일.

```bash
$CPY experiments/obss_static.py plan --plan $O/plan.json
$PY  experiments/obss_static.py run --plan $O/plan.json --output $O/run --subset gate --workers 6
$CPY experiments/obss_static.py compat --plan $O/plan.json --output $O/run
$PY  experiments/obss_static.py run --plan $O/plan.json --output $O/run --subset main --workers $W
$CPY experiments/rerun_chain.py skip-crosscheck --plan $O/plan.json --representative $R44/crosscheck.json \
     --reason "정적 실행의 CPython 대조는 4-4 대표 실행으로 수행" --out $O/crosscheck_skip.json
$CPY experiments/obss_static.py summarize --plan $O/plan.json --output $O/run --crosscheck $O/crosscheck_skip.json
$CPY experiments/obss_static.py audit     --plan $O/plan.json --output $O/run --crosscheck $O/crosscheck_skip.json
$CPY experiments/rerun_chain.py stamp --step 8-1 --output $O/run --also $O/run/summary
```

- 출력: `run/summary/obss_static_summary.{md,json}`. 논문에 수치 인용 없음.

### 7.27 6-7 옛 두 단계 시나리오 RL(보조)

```bash
TRAIN=(experiments/train_menu_rl.py --seed 0 --rounds 30 --episodes 8 --workers $W --q-init -6 --worker-python $PY)
$CPY "${TRAIN[@]}" --algo tabq --out $S2/tabq
$CPY "${TRAIN[@]}" --algo dqn  --out $S2/dqn
$PY  experiments/s2_oracle.py --workers $W --out $S2/s2_oracle
$CPY experiments/eval_menu_rl.py --checkpoint $S2/tabq/final.json --checkpoint $S2/dqn/final.npz --workers $W --out $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/s2_oracle
```

### 7.28 6-8 진입 기전과 선택 정책(표 XIII, 표 XIV)

- 입력: 6-3(`--eval`), 6-4(`--lag`), 6-2(정책 폴더, `--checkpoint-root`). 추가 세트 A(seed 40–49)를 쓴다.
- 관문: 관문 작업이 6-3, 6-4의 같은 기록과 바이트 동일(`compat`).

```bash
# 진입 기전(표 XIII)
$CPY experiments/rl_capture_followup.py plan-mechanism --out $M --eval $E --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $M --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $M
$CPY experiments/rl_capture_followup.py run --out $M --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-mechanism --out $M
# 선택 정책(표 XIV)
$CPY experiments/rl_capture_followup.py select --eval $E --checkpoint-root $C
$CPY experiments/rl_capture_followup.py plan-selected --out $S --eval $E --checkpoint-root $C --tick-accel
$CPY experiments/rl_capture_followup.py run --out $S --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $S
$CPY experiments/rl_capture_followup.py run --out $S --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-selected --out $S --mechanism $M
```

- 각 `plan-*`에 `--dry-run`을 주면 작업 수만 확인한다.

### 7.29 오프라인 DQN 손실 적합(6.7절)

```bash
$CPY experiments/offline_dqn_loss_fit.py --runs-root $C --out $OF
```

- 시뮬레이션 없이 6-2의 DQN 전이 기록으로 손실 함수만 바꿔 다시 적합한다. 출력 `summary.md`, `summary.json`, `per_policy.csv`.

### 7.30 6-9 오차 자르기 해제 DQN 재학습과 6-10 평가(표 XIV, 6.6절)

```bash
for s in $(seq 1 10); do
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo dqn --seed $s --huber-delta 1e9 --tick-accel \
       --worker-python $PY --workers $W --out $C69/main_dqn_s$s
done
$CPY experiments/rl_capture_followup.py plan-retrain --out $P610 --eval $E --train-root $C69 --tick-accel
$CPY experiments/rl_capture_followup.py run --out $P610 --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $P610
$CPY experiments/rl_capture_followup.py run --out $P610 --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-retrain --out $P610 --mechanism $M --selected $S
```

- `--huber-delta 1e9`는 Huber 손실의 기울기 자르기를 사실상 끈다(기본 1).

### 7.31 6-11 밀도 증가를 아는 개수 기반 규칙(표 XV)

- 사전에 고정한 규칙을 추가 세트 B(seed 50–59)에서 평가한다.

```bash
$CPY experiments/rl_capture_followup.py plan-rule --out $U --eval $E --rule-ref $RR --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $U --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $U
$CPY experiments/rl_capture_followup.py run --out $U --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-rule --out $U
```

---

## 8. 그림 다시 만들기

`experiments/paper_a_figures.py`가 그림 2–7을 만든다(그림 1은 원고 저장소의 개념도라 여기 없다).
각 그림은 `.pdf`, `.png`(300 dpi), `.json`(그림에 쓴 수치)으로 나온다.

```bash
# 논문과 같은 판형(2단 논문의 한 단 폭)으로 전부
$CPY experiments/paper_a_figures.py --fig all --compact --root $R --out $R/_figures
# 그림 하나만
$CPY experiments/paper_a_figures.py --fig fig_capture --compact --root $R --out $R/_figures
# matplotlib 없이 수치 JSON만
$CPY experiments/paper_a_figures.py --fig all --data-only --root $R --out $R/_figures
```

| 논문 그림 | `--fig` 값 | 파일 |
|---|---|---|
| 그림 2 | `fig_scenarios` | `fig_scenarios.pdf` |
| 그림 3 | `fig4_best_map` | `fig4_best_map.pdf` |
| 그림 4 | `fig_capture` | `fig_capture.pdf` |
| 그림 5 | `fig_boundary_actions` | `fig_boundary_actions_1col.pdf`(논문에 쓴 판) |
| 그림 6 | `fig_delay_be` | `fig_delay_be.pdf` |
| 그림 7 | `fig_3gpp_pdb` | `fig_3gpp_pdb.pdf` |

- `--compact`는 그림 3–7에 적용된다. 그림 3의 compact 판은 패널 (b)만 남긴다.
- 스크립트는 폴더 이름(`4-1_default_inefficiency_20261123` 등)을 고정해서 읽는다. 4절의 이름과 다르면 그림이 실패한다.
- `--help`에 나오는 기본 경로 일부는 원 작성 환경의 경로이므로 `--root`와 `--out`을 항상 명시한다.

---

## 9. 시험 실행

```bash
python3 -m pytest -q                        # pyproject 설정으로 -n auto(pytest-xdist) 병렬
python3 -m pytest -q -n 4                   # 병렬 수 지정
python3 -m pytest -q -n 0 tests/test_activity.py   # 골든 지문만, 직렬(디버깅용)
```

- 시험은 약 3,850개이며, 코어 수에 따라 수십 분이 걸릴 수 있다.
- `tests/test_activity.py`는 기본 설정의 시뮬레이션 결과 해시(골든 지문)를 고정한다. 이 시험이 실패하면 시뮬레이터 동작이
  논문과 다르다는 뜻이다.
- 일부 시험은 numpy가 없으면 건너뛴다. 일부는 git 저장소를 전제로 하므로 1.2절처럼 git 클론에서 돌린다.

---

## 10. 확인 필요 항목 모음

다음은 저장소 안의 스크립트만으로 수치나 입력을 확정하지 못한 항목이다.

| 항목 | 상태 | 재현 방법(제안) |
|---|---|---|
| 5-4의 `approval.json` | 원 실행은 저장소 밖 도구로 만들었다. 7.8절에 필드를 적었지만 이 문서의 절차로 처음부터 다시 만들어 본 것은 아니다 | 7.8절의 필드 목록과 `verify_approval`. P-3을 같은 클론에서 먼저 돌려야 계보 대조를 통과한다 |
| 4.2절 "A2가 OFF보다 1.65–2.09 ms 낮음, 다섯 조건 모두 CI가 0 제외" | 전용 요약이 없다. 선택 세트(seed 1–3)의 대응 차이를 따로 계산했다 | `$R43/main/summary/items.csv`(OFF, BE AIFSN 3)와 `$R44/main/summary45/items.csv`(A2 = `a2_cw3-7_ds0_p4_q1`)의 같은 조건, 같은 seed 기록으로 차이와 95 % CI를 계산 |
| 5.4절 교차 비용(+91.28, +100.40, +0.86, +3.15) | 저장소 밖의 일회성 계산이다 | 5-1 정적 작업 기록의 `result.secondary.harness_worst_vo_p95_us`와 4-3의 OFF 기록을 대조해 계산 |
| 6.6절 TabularQ 20.8 ms, 검증값과 평가값의 순위 상관, 상위 3 횟수 | 저장소 밖의 일회성 분석이다(DQN 10.2 → 5.9 ms는 6-10 요약에 있다) | 6-2의 `main_*_s*/validation.csv`(라운드별 검증값)와 6-3 평가값으로 계산. 6-10 `summary.md`의 "검증 곡선의 출렁임" 표가 같은 형식의 비교다 |
| 6.7절 상태 겹침 분석(에피소드 133개, 할인 이득 범위, 전이 112,000개, 중앙값 −1.89, 50회 중 19회, TabularQ 4회 53.3 ms) | 저장소 밖의 일회성 분석이다 | 6-2의 `transitions.csv`, `episodes.csv`, 6-3의 `tasks/eval-*.json`에서 계산. 133은 6-3 `summary.md` 행동 분포 표의 S_BE DQN "바꿈" 열과 일치한다 |

---

## 부록: 원 실행과 이 문서의 차이

- 원 실행은 여러 기계에 단계를 나눠 돌리고 작업 대기열 도구로 학습을 분배했다. 이 문서는 같은 러너를 한 기계에서 차례로 부르는 명령으로 바꿔 적었다. 결과는 기계와 워커 수에 무관하다.
- 원 실행의 4-2, 4-3, 4-5, 4-6, 5-2, 5-3, 7-1, 7-2, 7-3, 7-4, 7-6, 8-1은 CPython 교차 확인을 대표 보고로 생략 기록했다. 이 문서의 4-2는 실제 교차 확인을 하도록 적었다(결과 수치는 같다).
- 6-5의 규칙 항목을 측정 전에 출력해 확인하는 일회성 도구는 저장소에 없다. 7.21절의 `rule_references` 호출로 대신한다.
