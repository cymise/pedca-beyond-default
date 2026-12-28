# 논문 결과 재현 안내

[English](REPRODUCE.md) | **한국어**

이 안내는 논문 **"Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?"** 의
모든 표와 그림, 본문에 인용한 수치를 이 저장소에서 다시 만드는 방법을 설명한다.
명령은 모두 **저장소 루트에서** 실행한다.

목차

1. [환경과 결정성](#1-환경과-결정성)
2. [seed 세트](#2-seed-세트)
3. [논문 이름과 코드 이름](#3-논문-이름과-코드-이름)
4. [결과 폴더와 공통 변수](#4-결과-폴더와-공통-변수)
5. [계산 비용](#5-계산-비용)
6. [논문 항목 대응표](#6-논문-항목-대응표)
7. [의존 순서에 따른 단계별 실행](#7-의존-순서에-따른-단계별-실행)
8. [그림 다시 만들기](#8-그림-다시-만들기)
9. [논문에 보고하지 않은 추가 실험](#9-논문에-보고하지-않은-추가-실험)
10. [시험 실행](#10-시험-실행)
11. [확인 필요 항목](#11-확인-필요-항목)

부록: [원 실행과 이 안내의 차이](#부록-원-실행과-이-안내의-차이)

> **단계 이름에 대해.** 이 안내의 `P-1`, `4-1`, `6-3` 같은 이름은 실행 단계의 이름이고 결과 폴더 이름의 앞부분이다.
> 논문의 절 번호가 아니다(예: 단계 `4-1`은 4.1절의 표 3을 만들지만, 단계 `6-3`은 6.3절과 6.4절에 함께 쓰인다).

---

## 1. 환경과 결정성

### 1.1 설치

```bash
git clone <repository URL> pedca-beyond-default
cd pedca-beyond-default
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # pytest, pytest-xdist
pip install matplotlib           # 그림(8절)만, --data-only면 불필요
```

| 용도 | 인터프리터 | 비고 |
|---|---|---|
| 계획(plan), 관문 대조(compat, check), 요약(summarize), 감사(audit) | CPython 3.10 이상 (`python3`) | 표준 라이브러리만 |
| 시뮬레이션 워커(`run`, 학습 중의 에피소드 워커) | **PyPy 3 권장** (`pypy3`) | CPython과 결과가 바이트 단위로 같고 몇 배 빠르다 |
| DQN 학습자, DQN 체크포인트(`.npz`)를 읽는 평가 계획 단계 | CPython + numpy | 논문 결과는 Python 3.11 + numpy 1.26.4(OpenBLAS), BLAS 단일 스레드로 만들었다 |

DQN 학습 전에는 BLAS를 단일 스레드로 고정한다.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
```

### 1.2 git 저장소가 필요하다

각 러너의 `plan` 단계는 `git rev-parse HEAD`와 `git show HEAD:<path>`로 **계획 파일과 시뮬레이터 소스가 커밋되어
있는지** 확인하고, 그 커밋과 소스의 SHA-256을 계획에 기록한다. 이후의 `run`, `summarize`, `audit` 단계는 소스가
그대로인지 다시 대조한다. 따라서 다음을 지킨다.

- `git clone`으로 받은 저장소에서 실행한다. 압축 파일로 받았다면 `git init && git add -A && git commit -m snapshot`을 먼저 한다.
- 실행 도중에는 추적 파일을 고치지 않는다(`git status --porcelain --untracked-files=no`가 비어 있어야 한다).
- 결과 폴더 `experiments/results/`는 git 밖이다(`.gitignore`). 결과를 커밋하지 않는다.
- 일부 단계는 **앞 단계의 실행 기록이 같은 git 이력 안의 커밋에서 나왔는지** 확인한다(예: 단계 5-4가 단계 P-3의
  매니페스트를 읽을 때). 같은 클론에서 단계를 차례로 실행하면 이 조건을 만족한다.

### 1.3 결정성

- 시뮬레이터의 난수는 용도(트래픽 도착, 백오프, DSr, TXOP 길이 등)와 STA마다 분리된 스트림에서 뽑는다. 같은 seed와
  설정은 같은 결과를 낸다. 결과는 **워커 수와 무관**하다(각 실행이 독립된 작업이다).
- **PyPy와 CPython의 결과는 바이트 단위로 같다.** 각 러너에는 일부 작업을 CPython으로 다시 돌리는
  `cpython-crosscheck` 묶음과, 그 결과를 대조하는 `crosscheck` 하위 명령이 있다(7절의 각 단계 참조).
- 학습과 후속 평가에 쓰는 `--tick-accel` 옵션(트래픽 일정 예약, 안정 수신 건너뛰기, MAC 사건 사이 시간 건너뛰기)은
  결과를 바꾸지 않고 약 2.3–3배 빠르다. 단계 6-8부터 6-11까지 이 옵션을 켰고, 켬과 끔의 DQN 학습 결과가 바이트 단위로
  같음을 확인했다.
- DQN 학습은 numpy와 BLAS의 부동소수 연산 순서에 의존한다. 위의 고정 환경(같은 numpy, BLAS 단일 스레드)에서는 서로
  다른 기계에서도 `final.npz`, 체크포인트, `transitions.csv`가 바이트 단위로 같았다. **DQN 학습 하나는 시작한 환경에서
  끝까지** 돌린다(`--resume`으로 다른 환경에서 이어 돌리지 않는다).
- 시뮬레이터의 기본 동작은 `tests/test_activity.py`의 골든 지문(결과 해시)으로 고정되어 있다. 10절의 시험이 통과하면
  시뮬레이터는 논문 때와 같이 동작한다.

### 1.4 공통 실행 패턴

대부분의 러너는 같은 흐름을 따른다.

1. `plan`: 실행 계획 `plan.json`(설계, 작업 목록, git 커밋, 소스 SHA)을 쓴다. 일부 러너는 이를 `experiments/plans/`
   아래의 커밋된 계획과 바이트 단위로 대조한다.
2. `run --subset gate`: **관문 작업**을 먼저 돌린다. 관문 작업은 앞 단계와 같은 설정의 작업 몇 개다.
3. `rerun_chain.py check`: 새 결과의 **시뮬레이터 타이밍 설정**이 앞 단계와 같은지 확인한다.
4. `compat`: 관문 작업의 결과가 **앞 단계의 기록과 바이트 단위로 같은지** 확인한다. 다르면 다음으로 넘어가지 않는다.
5. `run`(본 실행), 이어서 `summarize`(요약 표와 JSON), `audit`(요약을 원기록에서 다시 계산해 대조).
6. `rerun_chain.py stamp`: 결과 폴더에 `simulator_timing.json`(사용한 타이밍 설정)을 남긴다.

`run`이 중단되면 같은 명령을 다시 실행해 끝난 작업을 건너뛴다(러너에 따라 `--resume` 또는 자동).

**CPython 교차 확인.** 요약 단계의 `--crosscheck` 옵션에는 다음 중 하나를 준다.

- (가) 그 러너의 `cpython-crosscheck` 묶음을 `python3`로 돌린 뒤 `crosscheck`로 대조한 보고(PASS).
- (나) 대표 교차 확인 보고를 근거로 생략을 기록한 파일:
  `python3 experiments/rerun_chain.py skip-crosscheck --plan <plan.json of the runner> --representative <representative report> --reason "<reason>" --out <file>`.
  논문 결과는 정적 실행의 대표로 단계 4-4의 교차 확인(5회), 전환 시나리오 실행의 대표로 단계 5-1의 교차 확인(3회),
  RL 평가의 대표로 단계 6-3의 교차 확인을 실제로 수행했고, 나머지 단계는 (나)로 기록했다.

`--reason` 값은 생략 기록에 저장되는 10자 이상의 자유 글이다. 아래 명령은 발표 결과에 쓴 글을 그대로 두었으며, 그
글은 지정한 단계의 대표 실행으로 CPython 교차 확인을 수행했다는 뜻이다. 같은 뜻의 다른 글을 써도 된다.

---

## 2. seed 세트

논문 표 1의 seed 행과 같다.

| 세트 | seed | 용도 | 코드 위치 |
|---|---|---|---|
| 선택 세트 | 1–3 | STA 구성별 최선 항목, 구간 오라클(P2)과 규칙의 항목, 최선 고정 정책(P1*), 메뉴 선별, RL 관측 상수 | `experiments/cwds_screen.py` `SEEDS`, 각 러너의 선택(selection) 묶음 |
| 재측정 세트 | 4–8 | 선택 세트로 정한 후보를 다시 고르지 않고 재측정(표 3, 4.2절) | `experiments/density_seed48.py` `SEEDS`, `experiments/cwds_followup.py` `SEEDS_C` |
| 평가 세트 | 19–23 | 메뉴(K = 13)를 쓴 전환 실행, 모든 정책을 같은 seed로 평가(표 4, 표 6) | `experiments/eval_menu_rl_s3.py` `EVAL_SEEDS` |
| 검증 세트 | 24–28 | RL 학습 중의 검증 곡선(5라운드마다); 사후 체크포인트 선택(6.6절) | `experiments/rl_capture_followup.py` `VALIDATION_SEEDS` |
| 후속 진단 평가 세트 1 | 40–49 | 사전 정의한 고정 일정(표 7)과 재학습, 사후 검증 기반 선택(6.6절) | `rl_capture_followup.py` `NEW_SEEDS` |
| 후속 진단 평가 세트 2 | 50–59 | STA 수 기반 규칙의 사전 정의 평가(표 8) | `rl_capture_followup.py` `RULE_SEEDS` |
| 학습 seed 세트 | 1–10 | 알고리즘마다 RL 정책 10개(추가 3GPP 학습은 1–3, 9절) | `rl_capture_followup.py` `RETRAIN_SEEDS` |

- RL 학습 에피소드의 시뮬레이션 seed는 1,000,000부터 시작하며(`pedca_sim/agent/menu_train.py` `S3T_SIM_SEED_BASE`) 위 세트와 겹치지 않는다.
- 평가와 검증 seed 19–28은 학습에 쓰지 못하도록 막혀 있다(`experiments/menu_rl_constants.py` `FORBIDDEN_SEEDS`).
- 논문에 보고하지 않은 보조 단계 5-4는 평가 seed 9–13을, 단계 P-5는 14–18을 쓴다.

---

## 3. 논문 이름과 코드 이름

### 3.1 설정 이름

코드 라벨의 형식은 `a{P-EDCA AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC 문턱}_q{QSRC 문턱}`이다.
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
| (항목)+BE5 | 접미사 `-be5` (예: `M6-be5`) | | 같은 항목에 BE AIFSN 5 (예: A2+BE5) |
| QSRC만 | | `a2_cw7-7_ds0_p1_q1` | 기본값 평가 전용 후보(표 2, 표 3) |
| PSRC만 | | `a2_cw7-7_ds0_p4_q2` | 기본값 평가 전용 후보(표 2, 표 3) |
| AIFSN 1 후보 | | `a1_cw3-7_ds0_p4_q1` | 기본값 평가 전용 후보(표 2, 표 3) |
| AGILE HIGH, AGILE LOW | | 정책 `AGILE-HIGH`, `AGILE-LOW` | 6.4절의 메뉴 밖 기준선(`experiments/s3_menu_v2.py` `AGILE_POLICIES`; 모드는 `pedca_sim/config.py`의 `AgileMode`) |

A2 계열은 `M6`과 `M6-be5`, A3 계열은 `M3`과 `M3-be5`이다(6.6절).

### 3.2 시나리오, 구간, 정책, 메뉴

| 논문 | 코드 |
|---|---|
| SVO (VO4-BE12 → VO12-BE12 → VO4-BE12) | `S3a` (`pedca_sim/harness/spec.py` `S3A_DEFAULT_PHASES`) |
| SBE (VO12-BE12 → VO12-BE0 → VO12-BE12) | `S3b` (`S3B_DEFAULT_PHASES`) |
| SVO 구간: 첫 저밀도 구간, 밀도 증가 구간, 마지막 저밀도 구간 | `p1-vo4-be12`, `p2-vo12-be12`, `p3-vo4-be12` |
| SBE 구간 1, 2, 3 | `p1-vo12-be12`, `p2-vo12-be0`, `p3-vo12-be12` |
| 시나리오 전체(1–18 s, BE 성공 바이트에 사용) | 요약의 `whole` 행(또는 `[1 s, 끝)`) |
| STA 구성 VO4-BE12 | `vo4_be12` (`vo12_be12`, `vo12_be0`도 같은 방식) |
| 정적 조건, 예: 분산 도착의 VO12-BE12-16kB | `16000B-vo12_be12-spread` (160 B: `160B-vo4_be12-native`) |
| 기본값 평가 조건, 예: VO4-BE12-16kB | 셀 폴더 `n16_vo4_msdu16000` (STA 수, VO STA 수, MSDU 바이트) |
| 지연 기준 선택(VO 지연만으로 선택) | 판(variant) `original` |
| BE 보호 선택 | 판 `beguard` |
| 메뉴 K = 13 (OFF 포함) | `MENU_V3_BE_OFF`, 학습 인자 `--menu v3-be-off` |
| 메뉴 K = 12 (OFF 없음) | `MENU_V3_BE` |
| P0 (기본값) | `P0` |
| P1* (최선 고정) | `P1star` |
| P2 (구간 오라클) | 구간마다 선택 세트의 최선 항목을 쓰는 일정(요약의 `P2`) |
| 전환을 0.5 s 또는 1 s 늦춘 P2 | `lag_capture.csv`의 `lag_us` 500000 또는 1000000 (단계 6-4) |
| 규칙(6.1절) | 단계 6-5의 규칙 기준선(`rule_capture.csv`의 `rule` 행); 단계 6-11의 `rule-M6` |
| 밀도 증가를 고려한 규칙(6.7절) | `rule-M1` (단계 6-11) |
| 표 7의 고정 일정: A2 지연 0(= P2), A2 지연 0.5 s, A5 지연 0, A5 지연 0.5 s | `M6-d0`, `M6-d500`, `M1-d0`, `M1-d500` (1 s 지연은 `M6-d1000`, `M1-d1000`) |
| TabularQ, DQN | `tabq` 또는 `TabQ`, `dqn` 또는 `DQN`; 개별 정책 `TabQ-s<n>`, `DQN-s<n>` (학습 seed n) |

평가 러너의 인자 `--k15`와 `--k14`는 이름이 옛 메뉴 크기에서 왔지만 지금은 역할 이름이다.
`--k15` = **OFF를 포함한 13항목 헤드룸 결과(단계 5-3 폴더)**, `--k14` = **12항목 헤드룸 결과(단계 5-1 폴더)**.

---

## 4. 결과 폴더와 공통 변수

그림 스크립트(8절)는 고정된 결과 폴더 이름을 읽으므로 **아래 이름을 그대로** 쓴다. 7절과 9절의 명령은 이 변수를
전제로 한다(bash 또는 zsh).

```bash
export R=experiments/results/std16
export D=20261123        # 본 실행 폴더 접미사
export D2=20261126       # 후속 분석 폴더 접미사
export W=8               # 동시 워커 수(코어 수에 맞춘다, 결과와 무관)
export PY=pypy3          # 시뮬레이션 워커
export CPY=python3       # 계획, 요약, 감사, DQN 학습자(numpy가 필요한 단계)

# 앞 단계(입력과 교정)
export P1=$R/P-1_oracle_grid_$D        P2=$R/P-2_oracle_grid_density_$D
export P3=$R/P-3_density_seed48_$D     P4=$R/P-4_burst_spread_$D
export P5=$R/P-5_s3_spread_$D          P6=$R/P-6_main_1144_$D
export P7=$R/P-7_validation_0932_$D
# 4장: 정적 평가
export R41=$R/4-1_default_inefficiency_$D  R42=$R/4-2_off_arrival_confirm_$D
export R43=$R/4-3_cwds_be_nopedca_$D       R44=$R/4-4_cwds_screen_$D
export R45=$R/4-5_cwds_followup_$D         GC=$R/4-5_group_completion_$D
export R46=$R/4-6_cwds_be5_$D
# 5장: 헤드룸
export R51=$R/5-1_s3_menu_v2_$D  R52=$R/5-2_beguard_$D  R53=$R/5-3_s3_menu_v2_off_$D
export S54=$R/5-4_s3_stage1_$D
# 6장: 제어기
export C0=$R/6-0_v3_constants_$D  C=$R/6-2_main_rl_$D
export E=$R/6-3_rl_eval_s3_$D     L=$R/6-4_rl_lag_$D   RR=$R/6-5_rl_rule_$D
export S2=$R/6-7_s2_rl_$D
export M=$R/6-8_capture_mech_$D2  S=$R/6-8_capture_sel_$D2  C69=$R/6-9_dqn_nohuber_$D2
export P610=$R/6-10_retrain_eval_$D2  U=$R/6-11_rule_m1_$D2  OF=$R/offline_dqn_loss_fit_$D2
# 논문에 보고하지 않음(이 안내의 9절): 3GPP 트래픽, 두 BSS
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
  6-2_main_rl_20261123/main_{tabq,dqn}_s{1..10}/{config.json, final.json|final.npz, 라운드별 체크포인트 폴더, validation.csv, curve.csv, ...}
  6-3_rl_eval_s3_20261123/summary/{summary.md, summary.json, capture.csv, rl_items.csv}
  6-4_rl_lag_20261123/summary/lag_capture.csv         6-5_rl_rule_20261123/summary/rule_capture.csv
  6-8_capture_mech_20261126/summary/summary.md        6-8_capture_sel_20261126/summary/summary.md
  6-10_retrain_eval_20261126/summary/summary.md       6-11_rule_m1_20261126/summary/summary.md
  offline_dqn_loss_fit_20261126/{summary.md, per_policy.csv}
  7-2_rl_eval_s3_tr_20261123/summary/generalization.{md,json,csv}
  7-6_rl_eval_s3_trt_20261123/summary/generalization.json
  _figures/   그림(8절)
```

러너가 쓰는 요약 파일(`summary.md`, 그리고 일부 JSON 파일 안의 글)은 한국어로 쓰여 있다. 이 안내는 그 부분을 절
번호(예: "`summary.md`의 2절")로 가리키고, 번호가 없는 제목은 파일에 적힌 제목의 첫 낱말(예: `## C —`)로 가리킨다.
CSV 파일의 열 이름과 JSON 필드 이름은 영어다.

---

## 5. 계산 비용

원 실행에서 측정한 벽시계 시간이다(괄호는 워커 수). 측정 기계가 단계마다 달랐으므로 규모만 참고한다. 워커 수를 늘리면
거의 비례해 줄어든다. "(추정)"은 실행 수와 비슷한 단계의 처리량으로 어림한 값이다.

| 단계 | 실행 수 | 벽시계(워커 수) | 논문 항목 |
|---|---:|---|---|
| P-6 교정 | 72 | 약 2분 | 3.1절 |
| P-7 0932 설정 대조 | 60 | 약 5분 | 보고하지 않음(9절) |
| P-1 정적 격자 | 864 | 18분 (PyPy 5) | 입력 |
| P-2 밀도 격자 | VO 수 4가지의 격자 + 교차 확인 | 약 34분 (6) | 입력 |
| P-3 독립 seed | 375 | 약 13분 | 4-1의 재현 대조 |
| 4-1 기본값 재평가 | 720 | 21분 (6) | 표 3 |
| P-4 버스트 도착과 분산 도착 | 153 | 약 25분 (추정) | 입력 |
| 5-4 S3 1단계 | 600 | 1.5–2시간 (추정, PyPy) | 입력(4-4의 관문) |
| P-5 분산 도착 S3 | 선택 + 평가 | 약 12분 (추정, 8 이하) | 입력(5-1의 관문) |
| 4-4 CWds 선별 | 524 | 53분 (11) | 표 2, 그림 3, 4.2절과 4.3절 |
| 4-5 CWds 후속 | 124 | 15분 | 4.2절 |
| 4-5b 프레임 완료 | 재계산 | 1분 | 보고하지 않음(9절) |
| 4-6 BE AIFSN 5 | 164 | 18분 | 4.2절, 그림 3 |
| 4-3 P-EDCA 끔에서 BE AIFSN | 55 | 7분 | 4.2절, 그림 3 |
| 4-2 도착 패턴 | 40 | 5분 (11) | 4.1절 |
| 5-1 헤드룸, K = 12 | 460 | 1.3–1.6시간 (추정) | 5.3절 |
| 5-2 BE 보호 판 | 16 | 수 분 | 5.1절과 5.3절 |
| 5-3 헤드룸, K = 13 | 28 | 수 분 | 표 4 |
| 6-0 관측 상수 | 재계산 | 1분 미만 | 표 5 |
| 6-2 RL 학습 | 20 (TabQ 10, DQN 10) | DQN 1회 77–92분 (PyPy 워커 10), TabQ 1회 약 1.3시간 (추정) | 표 5–표 8, 6.5절과 6.6절 |
| 6-3 RL 평가 | 202 | 1,459초 (10) | 표 6, 6.3절과 6.4절 |
| 6-4 전환을 늦춘 오라클 | 20 | 130초 | 6.3절 |
| 6-5 규칙 기준선 | 20 | 155초 | 표 6, 6.3절 |
| 7-1 3GPP 헤드룸 | 273 | 35–50분 (추정) | 보고하지 않음(9절) |
| 7-3 3GPP 지터 | 117 | 35분 (4) | 보고하지 않음(9절) |
| 7-4 3GPP 20 Mb/s | 약 275 | 50–60분 (추정) | 보고하지 않음(9절) |
| 7-2 3GPP 평가 | 244 | 약 30분 (추정, 규칙 부분 246초) | 보고하지 않음(9절) |
| 7-5 3GPP 학습 | 6 | DQN 1회 약 2시간, TabQ 1회 약 1.75시간 | 보고하지 않음(9절) |
| 7-6 학습 정책의 3GPP 평가 | 64 | 375초 | 보고하지 않음(9절) |
| 8-1 두 BSS | 159 | 약 1시간 45분 (10) | 보고하지 않음(9절) |
| 6-7 옛 두 단계 S2 RL | 학습 2회 + 평가 | 평가 197분 (8), 오라클 2.3분 | 보고하지 않음(9절) |
| 6-8 진입 메커니즘 | 120 | 약 4분 | 표 7 |
| 6-8 검증 기반 선택 정책 | 602 | 약 65분 | 6.6절 |
| 오프라인 DQN 손실 적합 | 시뮬레이션 없음 | 235초 (CPython) | 6.6절 |
| 6-9 DQN 재학습 | 10 | 1회 20–53분 (`--tick-accel`) | 6.6절 |
| 6-10 재학습 평가 | 202 | 약 8분 | 6.5절과 6.6절 |
| 6-11 STA 수 기반 규칙 | 66 | 약 4분 | 표 8 |

합계는 학습을 뺀 실행이 약 12–16시간, RL 학습(6-2, 7-5, 6-9)이 약 45 작업-시간이다. 학습 실행은 서로 독립이라 여러
기계나 프로세스로 나눠 돌릴 수 있다(단, DQN 실행 하나는 한 환경에서 끝까지 돌린다).

---

## 6. 논문 항목 대응표

"수치 읽는 곳" 열의 경로는 4절의 변수를 쓴다. 정의 행은 코드 상수를 가리킨다.

### 6.1 표

| 논문 항목 | 단계 | 스크립트 | 출력 파일 | 수치 읽는 곳 |
|---|---|---|---|---|
| 표 1 시뮬레이션 설정: 파라미터, 모델링 가정, 트래픽, seed 세트 | 정의 | — | — | 타이밍, PHY, EDCA: `pedca_sim/config.py` `TimingConfig` (slot 9, SIFS 16, PIFS 25 µs, aRxPHYStartDelay `non_ht_rx_phy_start_delay` 20 µs), `PhyConfig` (MCS 7, 80 MHz, 2 SS, GI 0.8, `ppdu_model="uhr_mu"`; 720.6 Mb/s 전송률과 UHR MU 시작 지연은 `pedca_sim/phy.py`에서 온다), `EdcaConfig` (`a_cwmin` 15, `a_cwmax` 1023, 재시도 한도 7, BA 256). P-EDCA: `PedcaConfig` `ds_duration` (81 µs), `ds_cts_time` (44 µs). 모델: `pedca_sim/config.py`의 `vo_mac_header_bytes` (30 B). BE TXOP, AP CWmax, VO 도착 간격: `pedca_sim/scenarios.py` `intel_1144_config`와 `_VO_PERIOD_MIN_US`, `_VO_PERIOD_MAX_US`, `_BE_TXOP_SPAN_US`, `_AP_BE_CWMAX`. VO 분할과 분산 도착: `experiments/burst_spread_inputs.py` `FRAGMENT_BYTES`, `SPREAD_OFFSETS_US`. seed 행: 2절 표의 코드 상수 |
| 표 2 설정 메뉴(K = 13)와 기본값 평가의 비교 후보 | 정의(선별은 4-4) | `pedca_sim/agent/menu.py`, `experiments/default_inefficiency.py` | — | 메뉴: `MENU_V3`, `MENU_V3_BE`, `MENU_V3_BE_OFF`. 표 아래 부분의 후보: `experiments/default_inefficiency.py` `CANDIDATES`. A5의 선별 근거: `$R44/main/summary45/summary.md` |
| 표 3 기본값 평가 조건 18개에서 기본값의 최악 VO STA p95와 고정 후보의 기본값 대비 이득 | 4-1 | `default_inefficiency.py` | `$R41/comparisons.csv`, `$R41/interactions.csv` | 조건: `experiments/default_inefficiency.py` `STANDARD_CELLS`, 커밋된 계획 `experiments/plans/default_inefficiency/plan.json`. `comparisons.csv`에서 `reference`가 기본값 `a2_cw7-7_ds0_p1_q2`인 행: `reference_p95_us_mean`(A0 p95), `default_gain_pct`(이득 %), `delta_reference_us_ci95_low`와 `delta_reference_us_ci95_high`(구간이 0을 포함하지 않으면 별표). 문턱 상호작용 열: `interactions.csv` `p95_interaction_us_mean`, `p95_interaction_us_ci95_low`, `p95_interaction_us_ci95_high`, `p95_interaction_ci_excludes_zero`. 굵게 표시한 최선 후보: `$R/_figures/fig4_best_map.json` 패널 `a`의 `best_label` |
| 표 4 전환 시나리오의 헤드룸 | 5-3 (+5-1, 5-2) | `s3_menu_v2_off.py` | `$R53/main/summary/summary.json`, `summary.md`, `items.csv` | `summary.json`의 `variants.beguard.k15.comparison`; `summary.md`의 6절(하위 절 `### BE 보호 판`, K13 열). P0 값: `items.csv`의 `P0` 행(`p95_mean_us`). Rk: `P1star` 행의 `relative_regret_vs_p2_pct` |
| 표 5 강화학습 제어기의 파라미터 | 정의 + 6-0 | `train_menu_rl.py`, `menu_rl_constants.py` | `$C0/derivation.md`, `$C/main_*_s*/config.json` | `pedca_sim/agent/menu_rl.py` `V3_EDGES`, `FEATURE_CENTER_V3`, `FEATURE_SCALE_V3`, `V3_Q_INIT_TABQ`; `train_menu_rl.py --help`가 보여 주는 기본값(`--gamma`, `--eps-*`, `--dqn-*`, `--huber-delta`); 학습 인자는 7.18절 |
| 표 6 SVO에서 정책별 지연, 확보율, BE 성공 바이트 | 6-3, 6-5 | `rl_capture.py`, `rl_rule_capture.py` | `$E/summary/{summary.json, summary.md, capture.csv}`, `$RR/summary/{summary.md, rule_capture.csv}` | RL: `capture.csv`의 `beguard`, `S3a` 행(`rl_mean_us`, `capture_pct`, `capture_low`, `capture_high`; `p1star_mean_us`, `p2_mean_us`). 규칙: `rule_capture.csv`(`rule_mean_us`, `rule_capture_pct`와 그 구간). P0: `$E/summary/summary.md`의 `## RL − P0` 절의 P0 열. BE 열: `$E/summary/summary.md`(P1*, P2, RL)와 `$RR/summary/summary.md`(규칙)의 `## BE 비용` 절 `whole` 행 |
| 표 7 저밀도 구간 항목과 전환 지연에 따른 구간 지연 | 6-8 메커니즘 | `rl_capture_followup.py` | `$M/summary/summary.md` | `## 구간별 L 평균` 아래의 표(일정 `M6-d0`, `M6-d500`, `M1-d0`, `M1-d500`, `P1star`, `P0`; 오른쪽의 BE 열). 이 세트의 헤드룸(+3.28 ms): `## 판정` |
| 표 8 밀도 증가를 고려한 규칙의 구간별 지연과 BE 성공 바이트 | 6-11 | `rl_capture_followup.py` | `$U/summary/summary.md` | `### 구간별 L 평균` 아래의 표(`rule-M1`, `rule-M6`, `P1star`, `M6-d0` = P2, `P0`, `M1-d500`); BE 열: `### BE 성공 바이트` 아래의 `whole` 열 |

### 6.2 그림

| 논문 항목 | 단계 | 스크립트 | 출력 파일 | 데이터 출처 |
|---|---|---|---|---|
| 그림 1 P-EDCA를 사용한 채널 접근 절차 예시 | — | 개념도(이 저장소에 없음) | — | 데이터 없음 |
| 그림 2 SVO와 SBE의 활성 STA 수 | 정의 | `paper_a_figures.py --fig fig_scenarios` | `fig_scenarios.pdf` | 코드만(`spec.py`의 구간 정의; `eval_menu_rl_s3.py`의 `EPISODE_US`, `WARMUP_US`, `DECISION_US`, `OBS_WINDOW_US`, `PHASE_COMPOSITIONS`) |
| 그림 3 정적 9개 조건의 최선 고정 설정 | 4-4, 4-6, 4-3 (5-3과 대조) | `--fig fig4_best_map --compact` | `fig4_best_map.pdf` | `$R44/main/summary45/items.csv`, `$R46/main/summary/items.csv`, `$R43/main/summary/items.csv`, `$R53/main/summary/summary.json`과 대조. compact 그림은 `fig4_best_map.json`의 `b.conditions[].beguard`를 그린다. 같은 JSON의 패널 `a`(`$R41/<cell>/runs.csv`에서 옴)는 그리지 않지만 4.2절의 두 문장을 뒷받침한다(아래 6.3절) |

### 6.3 본문 수치

초록과 결론의 수치는 그 수치를 도출한 절과 함께 적었다.

| 위치 | 수치 | 단계 | 읽는 곳 |
|---|---|---|---|
| 초록, 1장, 4.1절, 4.2절, 8장 | 혼합 조건 14개 중 12개에서 기본값이 OFF와 구별되지 않음; OFF보다 유의하게 낮은 것은 VO4-BE12-16kB와 VO8-BE8-160B뿐 | 4-1 | `$R41/comparisons.csv`에서 `candidate`가 `nopedca_be3`이고 `reference`가 `a2_cw7-7_ds0_p1_q2`인 행: `delta_reference_us_ci95_low`, `delta_reference_us_ci95_high`(표 3의 OFF 열) |
| 초록, 1장, 4.1절, 8장 | 두 설정(A2와 A3)이 혼합 조건 14개 모두에서 최악 VO STA p95를 7–24% 줄임; A2는 7.0–24.1% | 4-1 | `$R41/comparisons.csv`에서 기본값 대비 `a2_cw3-7_ds0_p4_q1`(A2)과 `a2_cw1-3_ds0_p4_q1`(A3) 행의 `default_gain_pct`와 CI |
| 초록, 6.7절, 8장 | STA 수 기반 규칙: P1*보다 3.20 ms 낮음, 확보율 +84.9 [+73.8, +96.1]% | 6-11 | `$U/summary/summary.md`, `## 주 가설`과 `### 짝 차이 (ms)` (`rule-M1 - P1star` 행) |
| 2.1절, 표 1 | P-EDCA의 기본값과 인코딩 범위; 81 µs | 정의 | `pedca_sim/config.py` `PedcaConfig`(독스트링의 범위; 기본값 `aifsn=2`, `cwmin=cwmax=7`, `cwds=0`, `psrc_threshold=1`, `qsrc_threshold=2`, `ds_duration`, `ds_cts_time`) |
| 2.2절, 6.2절 | 직전 1 s 창; 학습 seed 10개 | 정의 | `OBS_WINDOW_US` (`experiments/eval_menu_rl_s3.py`, `experiments/menu_rl_constants.py`); 2절 |
| 3.1절 | 교정: P-EDCA p99가 [22]의 보고값의 1.8–2.0배 | P-6 | `$P6/main_1144_calibrate_psrc_unlimited.csv`: `mode=ds`의 `vo_pooled_p99_us`를 `num_sta`별로 seed 평균한 값을, 논문 참고문헌 [22]가 160 B 프레임의 단일 BSS에 대해 보고한 P-EDCA p99(슬라이드 7: STA 5, 8, 9, 12, 13, 16대에서 4.67, 4.85, 4.95, 5.13, 5.32, 5.49 ms)로 나눈다. 비율은 1.80–1.98이다. 명령: 7.1절과 7.25절 |
| 3.2절 | 5 s 조건 18개; 분산 간격 909 µs; VO STA 12대에서 96 Mb/s | 정의 | `experiments/default_inefficiency.py`의 `STANDARD_CELLS`와 `EPISODE_US`; `SPREAD_OFFSETS_US`; 12 × 8 Mb/s(표 1) |
| 3.3절, 그림 2 | 18 s 시나리오, 1 s 준비 구간, 6 s 구간, 500 ms 결정, 최대 24 STA | 정의 | `experiments/eval_menu_rl_s3.py`의 `EPISODE_US`, `WARMUP_US`, `DECISION_US`, `PHASE_COMPOSITIONS`; `S3A_DEFAULT_PHASES`, `S3B_DEFAULT_PHASES` |
| 3.4절 | 16,000 B 정적 비교의 MSDU 선택 창 [1 s, 18 s − 9,090 µs) | 정의 | `experiments/burst_spread_measure.py` (코호트 조건 `warmup_us <= epoch_us < episode_us - 9090`) |
| 3.5절 | t 값 2.776(seed 5개)과 4.303(seed 3개) | 정의 | `experiments/paper_a_figures.py`의 `T95`; 각 요약에도 같은 값이 출력된다 |
| 4.1절 | 후보 8개, 720회 실행 | 4-1 | `experiments/default_inefficiency.py` `CANDIDATES`; `$R41/summary.md`의 첫 줄들 |
| 4.1절 | 혼합 조건 7개에서 문턱 상호작용이 유의하게 음 | 4-1 | `$R41/interactions.csv`: BE STA가 있는 조건 중 `p95_interaction_ci_excludes_zero`가 true이고 `p95_interaction_us_mean`이 음수인 행 |
| 4.1절 | VO12-BE12-16kB의 순위 역전: 버스트 9.54 대 8.88 ms, 분산 15.65 대 24.17 ms(이득 35.2%), BE 비율 0.976; BE STA가 없으면 두 패턴 모두에서 OFF가 더 빠름 | 4-2 | `$R42/main/summary/summary.md`의 1절(seed 4–8 열; `16000B-vo12_be12-*`와 `16000B-vo12_be0-*` 행)과 2절(BE 비율) |
| 4.2절 | VO12-BE12-16kB와 VO12-BE0-16kB(분산)에서 A5가 A0보다 개선; 둘 다 재측정 세트에서 재현 | 4-4, 4-5 | `$R44/main/summary45/summary.md` (`## 조건별 메뉴 최선`); `$R45/main/summary/summary.md`의 `## C —` 절, C1과 C2 행(분류 `재현`) |
| 4.2절 | 나머지 7개 조건에서 A5는 A0–A4의 최선을 넘지 못함 | 4-4 | `$R44/main/summary45/summary.md`, `## 조건별 메뉴 최선` |
| 4.2절 | BE AIFSN 5: 혼합 조건 6개 중 5개에서 p95가 14.5–40.6% 낮고, BE 바이트는 0.74–1.03배 | 4-6 | `$R46/main/summary/summary.md`의 1절(이득 %와 BE 비율 열) |
| 4.2절 | VO12-BE12-16kB 분산: BE TXOP 시도 50–273 → 0.3–1.0, BE 바이트 0.00–0.06배 | 4-6 | `$R46/main/summary/summary.md`의 1절, `16000B-vo12_be12-spread` 행 |
| 4.2절 | P-EDCA 끔에서 0.019 | 4-3 | `$R43/main/summary/summary.md`의 2절(OFF+BE3 대비 OFF+BE5의 BE 비율) |
| 4.2절 | 나머지 BE 조건 5개에서 BE AIFSN 5는 P-EDCA 유무와 관계없이 꼬리 지연을 비슷하게 줄임 | 4-3 | `$R43/main/summary/summary.md`의 3절(상호작용 Δ_on − Δ_off) |
| 4.2절 | VO12-BE12-16kB와 VO12-BE0-16kB(분산)에서 OFF가 가장 낮고 2위 항목과 구별됨 | 4-3, 4-4, 4-6 | `$R/_figures/fig4_best_map.json`, 두 조건의 `b.conditions[]` (`beguard`와 `delay`, `hatched` false) |
| 4.2절 | BE STA 12대에서 OFF, A5, A0: 15.31, 18.45, 25.71 ms | 4-3, 4-4 | `$R43/main/summary/summary.md`의 1절(OFF+BE3과 M4 열); `$R44/main/summary45/items.csv` (`a2_cw7-7_ds2_p4_q1`, `mean_us`) |
| 4.2절 | BE가 있고 BE AIFSN 3인 나머지 5개 조건에서 A2가 OFF보다 1.65–2.09 ms 낮음 | 4-3, 4-4 | `$R44/main/summary45/items.csv`(A2)와 `$R43/main/summary/items.csv`(OFF+BE3)의 같은 seed 차이; 명령은 7.25절 |
| 4.2절 | 기본값 평가: CW를 줄인 후보(A2, A3 또는 AIFSN 1 후보)가 혼합 조건 14개 모두에서 1위; 상위 두 후보는 18개 조건 어디에서도 구별되지 않음 | 4-1 | `$R/_figures/fig4_best_map.json` 패널 `a`, `cells[]`: `best_label`과 `hatched`(18개 모두 true) |
| 4.3절 | 13개 항목; 선별 규칙(지연 10% 감소, BE 바이트의 90%); A5 통과 | 4-4 | `$R44/main/summary45/summary.md`, `## 규칙`과 `## 결과` |
| 5.1절 | BE 보호 문턱 0.9 | 5-2 | `$R52/main/summary/summary.md`의 2절(✗ 표시 항목은 제외) |
| 5.3절 | 16,000 B SVO의 세 구간만 기준을 충족(표 4) | 5-3 | `$R53/main/summary/summary.md`의 6절, 하위 절 `### BE 보호 판`, K13 열 |
| 5.3절 | OFF 없이 다시 고르면 밀도 증가 구간이 기준에 못 미침 | 5-2, 5-3 | 같은 표의 K12 열(또는 `$R52/main/summary/summary.md`의 5절) |
| 5.3절 | BE 보호 정적 선택에서 VO4-BE12-16kB의 최선은 A2 | 5-3 | `$R53/main/summary/summary.md`의 2절 |
| 5.3절 | 교차 비용 +91.28 ms(A2 대 OFF, VO12-BE12-16kB), +0.86 ms(A5 대 A2, 저밀도), +3.15 ms(A5 대 OFF, 고밀도) | 5-3 | `$R53/main/summary/summary.json`, `selection.beguard.16000.static_mean_us`; 명령은 7.25절 |
| 5.3절 | BE 성공 바이트가 P0보다 5.78%(P1*), 23.14%(P2) 적음 | 5-3 | `$R53/main/summary/summary.md`의 7절, BE 보호 16000 B `S3a`의 `[1 s, 끝)` 행 |
| 5.3절 | 160 B: 여섯 구간 모두에서 Rk가 10% 미만(최대 6.0%) | 5-3 | `$R53/main/summary/items.csv`에서 `variant`가 `beguard`, `menu`가 `k15`, `payload`가 160인 `P1star` 행: `relative_regret_vs_p2_pct` |
| 6.1절 | 규칙 문턱 8; 규칙 항목 A2와 OFF | 6-5 | `experiments/eval_menu_rl_s3.py` `RULE_THRESHOLD`, `RULE_COUNT_KEY`; 항목은 `plan-rule`이 읽는다(7.20절) |
| 6.2절, 표 5 | 0.5 s 결정, 8 s 에피소드, 정책마다 평가 실행 5회, 학습 seed 10개 | 정의 | 각 학습 실행의 `config.json`; `EVAL_SEEDS` |
| 6.3절 | 밀도 증가 구간 확보율 −71.1%(DQN), −76.3%(TabularQ)와 CI | 6-3 | `$E/summary/capture.csv`, `p2-vo12-be12`의 `ALL` 행(`beguard`) |
| 6.3절 | P0와의 지연 차이: −3.27 ms와 −3.09 ms(CI가 0을 포함) | 6-3 | `$E/summary/summary.md`, `## RL − P0` 절, `p2-vo12-be12` 행 |
| 6.3절 | 확보율이 양인 정책: DQN 10개 중 4개, TabularQ 10개 중 7개 | 6-3 | `$E/summary/capture.csv`, `p2-vo12-be12`의 정책별 행(`capture_pct` > 0) |
| 6.3절 | 전환을 0.5 s 또는 1 s 늦춘 P2: 24.10 ms(P2 대비 +7.97 ms) 또는 51.28 ms; 두 RL 제어기 모두 0.5 s 늦춘 P2와 구별되지 않음 | 6-4 | `$L/summary/summary.md`, `p2-vo12-be12` 행(0.5 s와 1 s); `$L/summary/lag_capture.csv` (`ALL` 행의 `p2lag_mean_us`, `switch_delay_effect_*`, `rl_minus_delayed_*`) |
| 6.3절 | 규칙: 6.5 s에 OFF로 전환, 확보율 −132.1%, P1* 대비 +4.54 [+0.72, +8.35] ms | 6-5 | `$RR/summary/rule_capture.csv` (`rule_capture_pct`, `rule_minus_p1star_*`); 전환 시각: `$RR/summary/summary.md`의 `## S3a 행동 순서` 절 |
| 6.3절 | 반응 시점: RL 결정의 다수가 7.0 s에 처음 OFF를 고르고 12.5 s에 처음 P-EDCA를 다시 켬; 규칙은 6.5 s와 13.0 s | 6-3, 6-4, 6-5 | `$R/_figures/fig_boundary_actions.json`, `key_times_S3a` (`vo4_to_vo12_first_off_majority_s`, `vo12_to_vo4_first_on_majority_s`); 그림 자체는 논문에 없다(8절) |
| 6.3절 | 저밀도: DQN은 첫 구간에서 P2 대비 −0.44 [−0.69, −0.19] ms, 마지막 구간에서는 구별되지 않음; TabularQ는 P2보다 +0.59 ms와 +0.79 ms 높음; 규칙은 마지막 구간에서 +63.9% | 6-3, 6-5 | `$E/summary/capture.csv` (`diff_p2_mean_us`, `diff_p2_low_us`, `diff_p2_high_us`); `$RR/summary/rule_capture.csv` |
| 6.4절 | P1*는 P0보다 BE 바이트가 5.8% 적음; P2, 규칙, DQN은 20% 넘게 적음 | 6-3, 6-5 | `$E/summary/summary.md`와 `$RR/summary/summary.md`의 `## BE 비용` 절 `whole` 행 |
| 6.4절 | AGILE LOW의 L 4.48 ms와 4.52 ms; BE는 P0보다 26.7%(AGILE LOW), 2.5%(AGILE HIGH) 적음 | 6-3 (5-1에서) | `$E/summary/summary.md`: `## RL − P0` 절의 `P0 / AGILE-LOW / AGILE-HIGH` 열과 `## BE 비용`의 `whole` 행의 `LOW/HIGH` 값. AGILE 모드: `AgileMode` (`pedca_sim/config.py`), `AGILE_EXPECTED` (`experiments/cwds_screen.py`) |
| 6.5절 | 20라운드부터 80라운드까지 5라운드마다 검증(검증점 13개) | 6-2 | `--validate-every 5`; `$C/main_*_s*/validation.csv` |
| 6.5절 | 인접 검증값 사이 최대 변화의 중앙값: 20.8 ms(TabularQ), 10.2 ms(DQN); +3.44 ms의 약 6배와 3배 | 6-2 | `$C/main_*_s*/validation.csv` (`phase2_worst_p95_us`, 시나리오 `S3a`, 라운드별 seed 평균); 명령은 7.25절. DQN 값은 `$P610/summary/summary.md`의 `## 보고만 — 검증 곡선` 아래 표의 6-2 열에도 나온다 |
| 6.5절 | 80라운드 검증 지연과 최종 정책 평가 지연의 Spearman 상관 +0.88(TabularQ), +0.89(DQN) | 6-2, 6-3 | `$C/main_*_s*/validation.csv`(80라운드)와 `$E/summary/rl_items.csv` (`worst_vo_p95_us`, `S3a`, `p2-vo12-be12`); 명령은 7.25절 |
| 6.6절 | 세트 1의 헤드룸 +3.28 ms; −9.25 [−11.33, −7.18] ms(A5 대 A2, 둘 다 0.5 s 늦음); −0.04 [−0.55, +0.47] ms(늦은 A5 대 P2)와 +9.21 ms(늦은 A2 대 P2); 사전 정의한 두 한계; 저밀도에서 0.75–0.80 ms | 6-8 메커니즘 | `$M/summary/summary.md`, `## 판정`(h, H1, 한계를 포함한 H2, H3)과 `## 짝 차이 대 M6-d0` |
| 6.6절 | VO4-BE12에서 VO12-BE12로 가는 학습 에피소드 133개(첫 DQN seed); 전환 시점에 P-EDCA 가능 STA 4대와 4.8 ms, 다음 결정에서 12대와 39.5 ms | 6-2 | `$C/main_dqn_s1/episodes.csv` (`scenario`)와 `transitions.csv` (`composition`, `s2_active_pedca`, `s2_worst_p95_us`); 명령은 7.25절 |
| 6.6절 | 안정된 저밀도에서 BE AIFSN 5 항목 다섯 개의 보상; 밀도 증가 시점의 계열별 할인 누적 보상 | 6-2 | 스크립트 없는 일회성 분석(11절) |
| 6.6절 | 밀도 증가 시점에 유지한 항목: A2 또는 A3 계열이 DQN 50회 중 19회(38%), TabularQ 50회 중 5회(A3 1회, A3+BE5 4회) | 6-3 | `$E/tasks/eval-*-S3a-*.json`, `start_us`가 6000000인 `result.decisions` 항목; 명령은 7.25절. DQN 횟수는 `$P610/summary/summary.md`의 `## 보고만 — 행동` 아래 표의 `19–23`, `6-2 마지막` 행에도 나온다 |
| 6.6절 | 최소 보상 −30.5 | 6-2 | `$C/main_dqn_s*/transitions.csv` (`reward`); 명령은 7.25절 |
| 6.6절 | 오프라인 재적합: 저밀도 상태 중 A2 또는 A3 계열 항목을 1순위로 두는 비율 30.0% → 0.0% | 오프라인 적합 | `$OF/summary.md`, `## 탐침 전체(step 3–7)`, `replay` `A`와 `B` 행, `약함 %` 열(약함 = A2와 A3 계열) |
| 6.6절 | 재학습 DQN: 밀도 증가 시점에 A2와 A3 계열 없음, 때로 A4 또는 A1 계열; 확보율 CI가 0을 포함; 짝 변화 +79.7 [−8.8, +168.2]%p | 6-9, 6-10 | `$P610/summary/summary.md`: `## 주 가설`; seed 40–49 표의 `p2-vo12-be12` 행(`짝 차이 포착률 %p` 열); `## 보고만 — 행동` 아래 표(`0/74/26`: 약함, 덜 취약, 기타 = A4와 A1 계열) |
| 6.6절 | 사후 검증 기반 선택: DQN +125 [+40, +210]%p; TabularQ는 양의 확보율 없음 | 6-8 선택 | `$S/summary/summary.md`, `### p2-vo12-be12`, `dqn`과 `tabq`의 `선택 − 마지막` 행과 `selected` |
| 6.7절 | 세트 2의 헤드룸 +3.76 ms; P1* 대비 −3.20 [−4.14, −2.25] ms, 원래 규칙 대비 −13.04 [−24.50, −1.58] ms, P2 대비 +0.57 [+0.13, +1.00] ms | 6-11 | `$U/summary/summary.md`, `## 주 가설`, `## 보고만` 아래의 목록, `### 짝 차이 (ms)` |
| 6.7절 | seed 10개 모두에서 6.5 s에 OFF로 전환, 0.5 s 늦춘 A5 일정과 일치 | 6-11 | `$U/summary/summary.md`, `### 결정 시각별 행동`과 `rule-M1 - M1-d500` 행 |
| 6.7절 | 저밀도 지연이 P2보다 0.9–1.1 ms 높음; BE는 P0보다 6.1%(규칙), 6.8%(P1*) 적음 | 6-11 | `$U/summary/summary.md`, `### 짝 차이 (ms)`의 `rule-M1 - M6-d0` 행; `### BE 성공 바이트`의 `whole` 열 |

단계 P-1, P-2, P-3(4-1의 재현 대조), P-4, P-5, 5-4는 입력이나 관문으로만 쓰이며, 논문의 수치를 이들에서 직접 읽지
않는다.

---

## 7. 의존 순서에 따른 단계별 실행

4절의 변수를 먼저 설정한다. 각 단계에는 **입력**, **관문**(다음으로 넘어가기 전에 확인하는 것), **출력**, 그 단계가
뒷받침하는 **논문 항목**을 적었다. 모든 명령의 모든 플래그는 해당 스크립트의 `--help`와 대조했다. 논문에 보고하지
않은 결과만 내는 단계는 9절에 있다.

의존 관계 요약(9절의 단계를 포함한 전체):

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
6-3, 6-4 → 6-8 메커니즘 → 6-8 선택 ; 6-2 → 오프라인 적합 ; 6-0 → 6-9 → 6-10 ; 6-3, 6-4, 6-5 → 6-11
```

단계 P-7, 6-7, 7-1–7-6, 8-1은 논문의 어떤 항목에도 쓰이지 않으며, 그 명령은 9절에 있다.

### 7.1 단계 P-6: 시뮬레이터 교정(3.1절)

- 입력: 없음.
- 관문: 없음(독립된 교정 실행).

```bash
mkdir -p $P6
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --out $P6/main_1144_calibrate.csv
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --psrc-unlimited \
    --out $P6/main_1144_calibrate_psrc_unlimited.csv
# 3.1절 교정 값(ms): mode=ds는 P-EDCA, mode=vo는 EDCA
$CPY -c "import csv,collections as c; d=c.defaultdict(list)
for r in csv.DictReader(open('$P6/main_1144_calibrate_psrc_unlimited.csv')): d[(r['mode'],int(r['num_sta']))].append(float(r['vo_pooled_p99_us']))
print({k: round(sum(v)/len(v)/1000, 2) for k, v in sorted(d.items())})"
```

- 출력: CSV 파일 두 개. 논문은 PSRC 상한이 없는 파일만 쓴다.
- 논문 항목: 3.1절의 교정 문단. 보고값과의 비율(1.8–2.0)은 7.25절에서 계산한다.
  위 한 줄 명령이 출력하는 값은 9.10절에 적었다.

### 7.2 단계 P-1: 정적 격자(입력)

```bash
$PY experiments/oracle_grid.py --coarse --workers $W --out $P1
$CPY experiments/rerun_chain.py stamp --step P-1 --output $P1
```

- 출력: 격자 실행 기록. 메뉴 후보를 처음부터 다시 고를 때의 근원 자료다(4.3절에 언급한 선택 세트의 예비 실행).

### 7.3 단계 P-2: 밀도 격자(입력)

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

### 7.4 단계 P-3: 독립 seed 재측정(4-1의 재현 대조용)

```bash
$CPY experiments/density_seed48.py plan
$PY  experiments/density_seed48.py run --out $P3 --workers $W
$CPY experiments/rerun_chain.py stamp --step P-3 --output $P3 --probe --bind-manifest $P3/run_manifest.json
```

- 출력: 15셀 × 25행(375행)과 `run_manifest.json`.

### 7.5 단계 4-1: 기본값 재평가(표 3)

- 입력: P-3.
- 관문: `reproduce`가 4-1의 결과 중 P-3과 대응하는 375행이 **정확히 같음**을 확인한다.

```bash
$CPY experiments/default_inefficiency.py plan
$PY  experiments/default_inefficiency.py run --out $R41 --workers $W
$CPY experiments/default_inefficiency.py summarize --out $R41
$CPY experiments/rerun_chain.py stamp --step 4-1 --output $R41 --probe --bind-manifest $R41/run_manifest.json
$CPY experiments/rerun_chain.py check --step 4-1 --new $R41 --reference $P3
$CPY experiments/default_inefficiency.py reproduce --out $R41 --reference $P3
```

- 출력: `comparisons.csv`, `interactions.csv`, `summary.md`, `reproduction.json`, 셀 폴더(`n16_vo4_msdu16000/runs.csv` 등, 720회).
- 논문 항목: 표 3, 4.1절과 4.2절(8절의 `fig4_best_map.json` 패널 `a`를 거쳐).

### 7.6 단계 P-4: 버스트 도착과 분산 도착(입력)

- 출력 하위 폴더 이름은 `mini-main`이어야 한다(뒤 단계가 이 이름으로 원기록을 찾는다).

```bash
$CPY experiments/burst_spread.py plan --plan $P4/plan.json
IDS=$(for i in $(seq 0 152); do printf 'task-%03d,' $i; done); IDS=${IDS%,}
$PY  experiments/burst_spread.py run --plan $P4/plan.json --output $P4/mini-main --host-id mini-main --task-ids "$IDS" --workers $W
$CPY experiments/burst_spread.py summarize --plan $P4/plan.json --inputs $P4/mini-main --output $P4/summary.json
$CPY experiments/rerun_chain.py burst-spread-seal --root $P4
$CPY experiments/rerun_chain.py stamp --step P-4 --output $P4
```

- 출력: `summary.json`(이후 `$EF`). 4-4와 P-5의 관문 입력.

### 7.7 단계 5-4: S3 1단계(입력)

- 입력: P-3의 `run_manifest.json`, 그리고 미리 고정한 선택을 적은 `$S54/approval.json`.
- `approval.json`은 이 저장소 밖의 도구로 만들었다(**확인 필요**, 11절). 형식은 `experiments/s3_stage1.py`의
  `verify_approval`이 정한다. 정규 JSON(`s3_stage1.atomic_json`으로 쓴다)이며 다음을 담는다.
  - `plan_sha256`: 커밋된 `experiments/plans/s3_stage1/plan.json`의 SHA-256
  - 미리 고정한 선택: 시나리오 `["S3a", "S3b"]`, 주 지표 `"maximum phase relative regret"`,
    P1* 정규화 기준 `"selected composition three-seed mean p95"`, 관문 문턱 `gate_threshold_pct` = 10
  - `gate_scope` = `[160]`, `absolute_ms_threshold` = `null`
  - `evidence`: 위 선택을 적은 근거 파일의 `path`(절대 경로)와 `sha256`
  - `task_a_manifest`, `task_a_manifest_sha256`: `$P3/run_manifest.json`의 절대 경로와 SHA-256

  `s3_stage1.verify_approval(<file>, s3_stage1.committed(s3_stage1.PLAN))`가 예외 없이 끝나면 유효한 파일이다.
  경로가 절대 경로로 기록되므로 이 파일은 만든 기계에서만 유효하다. 계보 대조를 통과하도록 같은 클론에서 P-3을 먼저
  돌린다.

- 관문: `freeze-eval`이 쓴 평가 계획이 커밋된 `experiments/plans/std16/5-4_s3_stage1/msdu<N>/eval_plan.json`과 같아야 한다.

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

- 출력: `$S54/msdu<N>/{selection, selection.json, summary.json}`. `$S3SEL`(160 B 선택 기록)은 4-4와 5-1의 관문 입력이다.

### 7.8 단계 P-5: 분산 도착 S3(입력)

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

- 관문: `prepare-static`이 P-4의 정적 원기록 150개를 SHA로 대조한다. `check`가 같은 타이밍임을 확인한다.
- 워커는 8 이하를 권장한다(원 실행의 조건).

### 7.9 단계 4-4: CWds 선별과 메뉴 항목(표 2, 그림 3, 4.2절과 4.3절)

- 입력: `$EF`(P-4), `$S3SEL`(5-4).
- 관문: `--gate-first`가 관문 작업만 먼저 돌리고, `compat`이 그 결과가 P-4와 5-4의 같은 설정 기록과 바이트 단위로 같음을 확인한다.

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

- 출력: `main/summary/`, `main/summary45/`(메뉴 항목 판정), `crosscheck.json`(뒤 단계가 쓰는 대표 교차 확인 보고).
- 논문 항목: A5의 선별(4.3절), 4.2절의 A5와 A0 값, 그림 3의 정적 데이터.

### 7.10 단계 4-5: CWds 후속, 단계 4-5b: 프레임 완료(4.2절)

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

- 관문: 관문 작업이 4-4의 같은 작업과 바이트 단위로 같다.
- 논문 항목: 4.2절, 재측정 세트에서 A5 효과의 재현(`$R45/main/summary/summary.md`의 `## C —` 절, C1과 C2 행).
- 마지막 두 명령(단계 4-5b)과 같은 요약의 `## B —` 절은 논문에 보고하지 않은 결과를 낸다(9.9절).

### 7.11 단계 4-6: BE AIFSN 5를 쓴 메뉴 항목(4.2절, 그림 3)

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

- 논문 항목: 4.2절의 BE AIFSN 5 효과(`$R46/main/summary/summary.md`의 1절)와 그림 3의 BE AIFSN 5 항목.

### 7.12 단계 4-3: P-EDCA 끔에서 BE AIFSN(4.2절)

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

- 출력: `main/summary/{summary.md, items.csv}`. 5-3의 OFF 정적 기준의 출처이기도 하다.
- 논문 항목: 4.2절의 OFF 값(15.31 ms, BE 비율 0.019, P-EDCA 유무 비교)과 그림 3의 OFF 칸. 이 요약의 전체 표는 9.9절에 설명했다.

### 7.13 단계 4-2: 기본값과 OFF의 도착 패턴(4.1절)

- 계획은 커밋된 `experiments/plans/off_arrival_confirm/plan.json`이다.
- 관문: 관문 작업이 4-5의 같은 작업 기록과 바이트 단위로 같다.

```bash
$CPY experiments/off_arrival_confirm.py plan
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-2 --new $R42/main --reference $R45/main
$CPY experiments/off_arrival_confirm.py compat --output $R42/main --reference $R45/main --reference-plan $R45/plan.json
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W
# CPython 교차 확인(소규모)
$CPY experiments/off_arrival_confirm.py run --output $R42/cpython --subset cpython-crosscheck --compat $R42/main/compat.json
$CPY experiments/off_arrival_confirm.py crosscheck --a $R42/main --b $R42/cpython --report $R42/crosscheck.json
$CPY experiments/off_arrival_confirm.py summarize --output $R42/main --d72-summary $R43/main/summary/summary.json \
     --crosscheck $R42/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 4-2 --output $R42/main --also $R42/main/summary
```

- 참고: 논문 결과는 4-4의 대표 보고를 근거로 교차 확인을 생략 기록했다. 이 러너의 계획은 커밋된 계획과
  다르므로(결과 폴더의 계보를 더한다), 생략을 기록하려면 `off_arrival_confirm.output_plan(DEFAULT_PLAN, <results>/main)`을
  정규 JSON으로 써서 `skip-crosscheck --plan`에 넘긴다. 위처럼 실제 교차 확인을 하면 이 과정이 필요 없다.
- 논문 항목: 4.1절의 도착 패턴에 따른 순위 역전(`$R42/main/summary/summary.md`의 1절과 2절, seed 4–8 열).

### 7.14 단계 5-1: 시나리오 헤드룸, 메뉴 K = 12(5.3절)

- 입력: P-5(`static_reference.json`, `selection`), `$S3SEL`.
- 관문: 관문 작업이 P-5와 5-4의 같은 설정 기록과 바이트 단위로 같다.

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

- 논문 항목: OFF 없는 선택(5.3절), 교차 비용에 쓰는 정적 선택 평균, 6.4절에 쓰는 AGILE HIGH와 AGILE LOW 실행.

### 7.15 단계 5-2: BE 보호 판(5.1절과 5.3절)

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

### 7.16 단계 5-3: 시나리오 헤드룸, 메뉴 K = 13(표 4)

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

- `--static-source decision72`는 "OFF 정적 기준을 4-3의 기록에서 가져온다"는 뜻의 선택지 이름이다.
- 논문 항목: 표 4, 5.3절, 그리고 6장의 헤드룸(P2)과 규칙 항목의 원천.

### 7.17 단계 6-0: 관측 상수 재도출(표 5)

- 관문: 종료 코드 0이면 5-1 기록에서 다시 도출한 값이 코드 상수(`V3_EDGES`, `FEATURE_CENTER_V3`,
  `FEATURE_SCALE_V3`)와 같다는 뜻이다. 종료 코드 1이면 다르다는 뜻이다(학습으로 넘어가지 않는다).

```bash
$CPY experiments/menu_rl_constants.py derive --check --source $R51 --out $C0
```

### 7.18 단계 6-2: RL 본 학습(6장)

- 입력: 6-0 통과. DQN은 1.1절의 고정 환경(numpy, BLAS 단일 스레드)에서 실행한다.
- 실행 20개는 서로 독립이다.

```bash
ARGS=(--scenario s3train --episodes 10 --rounds 80 --validate-every 5 --menu v3-be-off --q-init -24 --active-pedca capable)
for s in $(seq 1 10); do
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo tabq --seed $s --worker-python $PY --workers $W --out $C/main_tabq_s$s
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo dqn  --seed $s --worker-python $PY --workers $W --out $C/main_dqn_s$s
done
# 중단되면 같은 명령에 --resume을 붙여 다시 실행
```

- 출력: `config.json`, `final.json`(TabQ) 또는 `final.npz`(DQN), 라운드별 체크포인트(`round_*.json` 또는 `round_*.npz`), `validation.csv`, `curve.csv`, `episodes.csv`, `transitions.csv`.
- 표 5의 값: `config.json`과 `train_menu_rl.py --help`의 기본값. 마지막 라운드(80)의 정책을 평가한다(검증값으로
  고르지 않는다).
- 논문 항목: 표 6–표 8의 모든 정책; 6.5절(검증 기록)과 6.6절(학습 기록).

### 7.19 단계 6-3: RL 평가(표 6, 6.3절과 6.4절)

- 입력: 6-2의 최종 정책 20개, 5-3(`--k15`), 5-1(`--k14`).
- `plan`은 DQN `.npz` 파일을 읽으므로 numpy가 있는 CPython으로 실행한다.
- 관문: 관문 작업(seed 19의 P0와 P2)이 5-1과 5-3의 같은 기록과 바이트 단위로 같다.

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

- `--checkpoint`는 평가할 정책 파일(TabularQ `final.json`, DQN `final.npz`)을 하나씩 넘긴다. 9.5절, 9.6절, 9.8절도 같다.
- `rl_capture.py summarize`는 `$E/crosscheck.json`을 읽는다. 교차 확인을 생략하려면 `--skip-crosscheck "<reason>"`을 준다.

### 7.20 단계 6-4: 전환을 늦춘 오라클, 단계 6-5: 규칙 기준선(표 6, 6.3절)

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

- 규칙 항목(저밀도와 고밀도에서 쓸 항목)은 `plan-rule`이 5-3의 BE 보호 판 P2 일정에서 읽는다. 측정 전에 확인하려면
  `eval_menu_rl_s3.rule_references(k15, k14)`를 호출해 결과를 출력한다.

### 7.21 단계 6-8: 진입 메커니즘과 검증 기반 선택 정책(표 7, 6.6절)

- 입력: 6-3(`--eval`), 6-4(`--lag`), 6-2(정책 폴더, `--checkpoint-root`). 후속 진단 평가 세트 1(seed 40–49)을 쓴다.
- 관문: 관문 작업이 6-3과 6-4의 같은 기록과 바이트 단위로 같다(`compat`).

```bash
# 진입 메커니즘(표 7)
$CPY experiments/rl_capture_followup.py plan-mechanism --out $M --eval $E --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $M --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $M
$CPY experiments/rl_capture_followup.py run --out $M --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-mechanism --out $M
# 검증 기반 선택 정책(6.6절)
$CPY experiments/rl_capture_followup.py select --eval $E --checkpoint-root $C
$CPY experiments/rl_capture_followup.py plan-selected --out $S --eval $E --checkpoint-root $C --tick-accel
$CPY experiments/rl_capture_followup.py run --out $S --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $S
$CPY experiments/rl_capture_followup.py run --out $S --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-selected --out $S --mechanism $M
```

- 각 `plan-*`에 `--dry-run`을 주면 작업 수만 보고한다.

### 7.22 오프라인 DQN 손실 적합(6.6절)

```bash
$CPY experiments/offline_dqn_loss_fit.py --runs-root $C --out $OF
```

- 시뮬레이션 없이 6-2의 DQN 전이 기록에 손실 함수만 바꿔 다시 적합한다. 출력은 `summary.md`, `summary.json`, `per_policy.csv`이다.

### 7.23 단계 6-9: error clipping을 해제한 DQN 재학습, 단계 6-10: 그 평가(6.6절)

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

### 7.24 단계 6-11: 밀도 증가를 고려한 STA 수 기반 규칙(표 8, 6.7절)

- 미리 고정한 규칙을 후속 진단 평가 세트 2(seed 50–59)에서 평가한다.

```bash
$CPY experiments/rl_capture_followup.py plan-rule --out $U --eval $E --rule-ref $RR --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $U --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $U
$CPY experiments/rl_capture_followup.py run --out $U --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-rule --out $U
```

### 7.25 기록에서 직접 계산하는 본문 수치

논문의 일부 수치에는 전용 요약 스크립트가 없다. 아래 명령은 앞 단계들의 출력에서 그 수치를 다시 만든다(표준
라이브러리만 쓰며, 읽는 단계가 끝난 뒤 실행한다).

3.1절, 교정 비율. 보고값은 논문 참고문헌 [22]에 실린 160 B 프레임 단일 BSS의 P-EDCA p99 값이다(IEEE 802.11-24/0467r1, 슬라이드 7). 출력되는 비율은 1.80–1.98이다.

```bash
# 3.1절: P-EDCA p99(mode=ds, PSRC 상한 없음)와 [22]의 보고값의 비율
$CPY - <<EOF
import csv, collections as c
reported = {5: 4.67, 8: 4.85, 9: 4.95, 12: 5.13, 13: 5.32, 16: 5.49}   # ms, 단일 BSS의 P-EDCA p99, 160 B
d = c.defaultdict(list)
for r in csv.DictReader(open('$P6/main_1144_calibrate_psrc_unlimited.csv')):
    if r['mode'] == 'ds':
        d[int(r['num_sta'])].append(float(r['vo_pooled_p99_us']))
for n in sorted(d):
    ours = sum(d[n]) / len(d[n]) / 1000
    print(n, round(ours, 2), reported[n], round(ours / reported[n], 2))
EOF
```

4.2절, A2 − OFF(둘 다 BE AIFSN 3). `16000B-vo12_be12-spread`를 뺀, BE STA가 있는 다섯 조건에서 −1.65에서 −2.09 ms이며, 모두 구간이 0을 포함하지 않는다.

```bash
# 4.2절: A2 − OFF(둘 다 BE AIFSN 3), 선택 세트의 같은 seed 짝
$CPY - <<EOF
import csv, statistics as st
off = {r['condition']: [float(x) for x in r['reference_values_us'].split()]
       for r in csv.DictReader(open('$R43/main/summary/items.csv')) if r['part'] == 'be5_minus_be3_pedca_off'}
a2 = {r['condition']: [float(r['seed1_us']), float(r['seed2_us']), float(r['seed3_us'])]
      for r in csv.DictReader(open('$R44/main/summary45/items.csv')) if r['item'] == 'a2_cw3-7_ds0_p4_q1'}
for c in sorted(off):
    d = [x - y for x, y in zip(a2[c], off[c])]
    h = 4.303 * st.stdev(d) / 3 ** 0.5
    print(c, round(st.mean(d) / 1000, 2), [round((st.mean(d) - h) / 1000, 2), round((st.mean(d) + h) / 1000, 2)])
EOF
```

5.3절, 교차 비용(+91.28, +0.86, +3.15 ms).

```bash
# 5.3절: 선택 세트 정적 평균으로 구한 교차 비용(BE 보호 선택, 16,000 B)
$CPY - <<EOF
import json
s = json.load(open('$R53/main/summary/summary.json'))['selection']['beguard']['16000']['static_mean_us']
A2, A5, OFF = 'a2_cw3-7_ds0_p4_q1', 'a2_cw7-7_ds2_p4_q1', 'nopedca_be3'
print('A2 - OFF in VO12-BE12:', round((s['vo12_be12'][A2] - s['vo12_be12'][OFF]) / 1000, 2))
print('A5 - A2 in VO4-BE12:', round((s['vo4_be12'][A5] - s['vo4_be12'][A2]) / 1000, 2))
print('A5 - OFF in VO12-BE12:', round((s['vo12_be12'][A5] - s['vo12_be12'][OFF]) / 1000, 2))
EOF
```

6.5절, 검증 변동(20.8 ms와 10.2 ms)과 Spearman 상관(+0.88과 +0.89).

```bash
# 6.5절: SVO 밀도 증가 구간의 검증 변동과 순위 상관
$CPY - <<EOF
import csv, statistics as st, collections as c
def ranks(x):
    order = sorted(range(len(x)), key=lambda i: x[i])
    r = [0] * len(x)
    for k, i in enumerate(order):
        r[i] = k + 1
    return r
ev = c.defaultdict(list)
for r in csv.DictReader(open('$E/summary/rl_items.csv')):
    if r['scenario'] == 'S3a' and r['phase'] == 'p2-vo12-be12':
        ev[(r['algo'], int(r['train_seed']))].append(float(r['worst_vo_p95_us']))
for algo in ('tabq', 'dqn'):
    jumps, last, final = [], [], []
    for s in range(1, 11):
        v = c.defaultdict(list)
        for r in csv.DictReader(open('$C/main_' + algo + '_s' + str(s) + '/validation.csv')):
            if r['scenario'] == 'S3a' and int(r['round']) >= 20:
                v[int(r['round'])].append(float(r['phase2_worst_p95_us']))
        m = [st.mean(v[k]) / 1000 for k in sorted(v)]
        jumps.append(max(abs(a - b) for a, b in zip(m, m[1:])))
        last.append(m[-1])
        final.append(st.mean(ev[(algo, s)]))
    ra, rb = ranks(last), ranks(final)
    rho = 1 - 6 * sum((a - b) ** 2 for a, b in zip(ra, rb)) / (10 * (10 ** 2 - 1))
    print(algo, 'median of the largest change (ms):', round(st.median(jumps), 1), 'Spearman:', round(rho, 2))
EOF
```

6.6절, 첫 DQN 학습 이력의 state aliasing(에피소드 133개; STA 4대와 4.8 ms, 이어서 STA 12대와 39.5 ms).

```bash
# 6.6절: 첫 DQN 학습 seed, VO4-BE12에서 VO12-BE12로 가는 에피소드와 전환 전후의 관측
$CPY - <<EOF
import csv, statistics as st, collections as c
run = '$C/main_dqn_s1'
print('episodes:', sum(r['scenario'] == 'S3T-vo4_be12-vo12_be12' for r in csv.DictReader(open(run + '/episodes.csv'))))
eps = c.defaultdict(list)
for r in csv.DictReader(open(run + '/transitions.csv')):
    if r['scenario'] == 'S3T-vo4_be12-vo12_be12':
        eps[(r['round'], r['worker'])].append(r)
at, nxt = [], []
for rows in eps.values():
    rows.sort(key=lambda r: int(r['step']))
    for a, b in zip(rows, rows[1:]):
        if a['composition'] == 'vo4_be12' and b['composition'] == 'vo12_be12':
            at.append((float(a['s2_active_pedca']), float(a['s2_worst_p95_us'])))
            nxt.append((float(b['s2_active_pedca']), float(b['s2_worst_p95_us'])))
for name, x in (('at the switch', at), ('next decision', nxt)):
    print(name, st.median([v[0] for v in x]), round(st.median([v[1] for v in x]) / 1000, 1))
EOF
```

6.6절, 밀도 증가 시점에 유지한 항목(DQN 50회 중 19회, TabularQ 50회 중 5회).

```bash
# 6.6절: 밀도 증가 시점(6.0 s에 시작하는 결정)에 유지한 항목, 평가 세트
$CPY - <<EOF
import json, glob, collections as c
for algo in ('DQN', 'TabQ'):
    held = c.Counter()
    for f in glob.glob('$E/tasks/eval-' + algo + '-s*-S3a-s*.json'):
        d = json.load(open(f))['result']['decisions']
        held[[x for x in d if x['start_us'] == 6000000][0]['item']] += 1
    weak = sum(v for k, v in held.items() if k.split('-')[0] in ('M6', 'M3'))
    print(algo, 'runs:', sum(held.values()), 'A2 or A3 family:', weak, dict(held))
EOF
```

6.6절, DQN 학습 기록의 최소 보상(−30.5).

```bash
# 6.6절: DQN 학습 기록의 결정당 최소 보상
$CPY - <<EOF
import csv
print(min(float(r['reward']) for s in range(1, 11)
          for r in csv.DictReader(open('$C/main_dqn_s' + str(s) + '/transitions.csv'))))
EOF
```

---

## 8. 그림 다시 만들기

`experiments/paper_a_figures.py`는 논문의 그림 2와 그림 3(그림 1은 이 저장소 밖의 개념도다), 그리고 9.9절에 설명한
그림 네 개를 더 그린다. 각 그림은 `.pdf`, `.png`(300 dpi), `.json`(그림에 그린 수치와 원천 파일, SHA-256)으로 나온다.

```bash
# 모든 그림, 논문에 쓴 compact 판형
$CPY experiments/paper_a_figures.py --fig all --compact --root $R --out $R/_figures
# 그림 하나만
$CPY experiments/paper_a_figures.py --fig fig_capture --compact --root $R --out $R/_figures
# matplotlib 없이 JSON 데이터만
$CPY experiments/paper_a_figures.py --fig all --data-only --root $R --out $R/_figures
```

| 논문 그림 | `--fig` 값 | 파일 |
|---|---|---|
| 그림 2 | `fig_scenarios` | `fig_scenarios.pdf` |
| 그림 3 | `fig4_best_map` | `fig4_best_map.pdf` |

- `--compact`는 `fig4_best_map`, `fig_capture`, `fig_boundary_actions`, `fig_delay_be`, `fig_3gpp_pdb`에 적용된다.
  compact `fig4_best_map`은 BE 보호 패널(그림 3)만 남긴다. JSON은 `--compact` 유무와 관계없이 같다.
- 논문 6.3절은 `fig_boundary_actions.json`(`key_times_S3a`)의 수치를 쓰지만, 그림 자체는 논문에 없다.
  `--fig fig_boundary_actions --data-only`는 matplotlib 없이 이 JSON을 쓴다.
- 스크립트는 고정된 폴더 이름(`4-1_default_inefficiency_20261123` 등)을 읽는다. 4절의 이름과 다르면 그림이 실패한다.
- `--help`에 나오는 기본 경로 일부는 원 환경의 경로이므로 `--root`와 `--out`을 항상 준다.

---

## 9. 논문에 보고하지 않은 추가 실험

이 절의 단계와 출력은 논문에 보고하지 않았다. 완결성과 후속 연구를 위해 남겨 둔다. 논문의 표, 그림, 수치에는 어느
것도 필요하지 않다. 4절의 변수를 쓰며, 적힌 곳에서는 7절에서 정의한 배열도 쓴다.

### 9.1 개요

| 내용 | 단계 | 주요 출력 |
|---|---|---|
| 3GPP TR 38.838 응용 트래픽 시나리오(AR 영상): 헤드룸, 동결 정책과 재학습 정책의 PDB 만족률 | 7-1, 7-2, 7-5, 7-6 | `$T/main/summary/`, `$F72/summary/generalization.{md,json,csv}`, `$RT/summary/generalization.json`, 그림 `fig_3gpp_pdb` |
| 3GPP 트래픽 변형: 프레임 크기 지터와 20 Mb/s | 7-3, 7-4 | `$TJ/compare`, `$TR/compare`, `$TR/main/summary` |
| 서로 들리는 두 BSS, 정적 설정 | 8-1 | `$O/run/summary/obss_static_summary.{md,json}` |
| TGbn 기고문 IEEE 802.11-26/0932의 평가 설정과 대조 | P-7 | `$P7/validation_0932.csv` |
| 옛 두 단계 STA 수 시나리오와 RL | 6-7 | `$S2/eval`, `$S2/s2_oracle` |
| 논문에 보고하지 않은 본 단계의 출력(프레임 완료 지연, AGILE LOW 분해, BE AIFSN 전체 표, 추가 그림) | 4-2, 4-3, 4-5, 4-5b, 5-3, 6-3, 6-10, 그림 | 9.9절 |

3GPP 트래픽 모델은 `experiments/tr38838_inputs.py`(`RATE_BPS`, `FPS`, `SIZE_STD_FRACTION`, `PDB_US`, `PDB_AUX_US`,
`PDB_TARGET`, `SPLIT_BYTES`)에 정의되어 있다.

### 9.2 단계 P-7: TGbn 0932 설정과의 대조

```bash
mkdir -p $P7
$PY experiments/validation_0932.py --scenario both --sim-time-s 10 --seeds 1,2,3 --jobs $W --out $P7/validation_0932.csv
```

- 출력: `validation_0932.csv`.

### 9.3 단계 7-1: 3GPP 응용 시나리오 헤드룸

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

- 관문: 관문 작업이 5-1과 5-3의 16,000 B 정적 기록과 바이트 단위로 같다.

### 9.4 단계 7-3(지터 켬)과 7-4(20 Mb/s)

7-1과 같은 순서이며, `plan`에 `--jitter`(7-3) 또는 `--rate-mbps 20`(7-4)을 더한다. 단계 7-3은 정적 묶음만 돌린다.

```bash
# 7-4
$CPY experiments/s3_tr38838.py plan --plan $TR/plan.json --k15 $R53 --k14 $R51 --rate-mbps 20
#   ... 이어서 7-1과 같이 gate, check(--step 7-4), compat, selection, freeze, evaluation, skip-crosscheck, summarize, audit ...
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

### 9.5 단계 7-2: 동결 정책의 3GPP 평가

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

- `CP` 배열은 7.19절에서 정의한 것이다.
- 출력: `$F72/summary/generalization.{md,json,csv}`(동결 RL 정책과 규칙의 헤드룸과 PDB 만족률).

### 9.6 단계 7-5: 3GPP 트래픽 학습, 단계 7-6: 그 평가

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

- `ARGS`는 7.18절의 배열이고, `T3`과 `G3`은 9.5절의 배열이다.
- 출력: `$RT/summary/generalization.json`(재학습 정책의 PDB 만족률).

### 9.7 단계 8-1: 서로 들리는 두 BSS

- 관문: 이웃 BSS가 조용한 관문 작업이 단일 BSS 정적 기록과 바이트 단위로 같다.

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

- 출력: `run/summary/obss_static_summary.{md,json}`.

### 9.8 단계 6-7: 옛 두 단계 시나리오와 RL

```bash
TRAIN=(experiments/train_menu_rl.py --seed 0 --rounds 30 --episodes 8 --workers $W --q-init -6 --worker-python $PY)
$CPY "${TRAIN[@]}" --algo tabq --out $S2/tabq
$CPY "${TRAIN[@]}" --algo dqn  --out $S2/dqn
$PY  experiments/s2_oracle.py --workers $W --out $S2/s2_oracle
$CPY experiments/eval_menu_rl.py --checkpoint $S2/tabq/final.json --checkpoint $S2/dqn/final.npz --workers $W --out $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/s2_oracle
```

### 9.9 논문에 보고하지 않은 본 단계 출력

| 내용 | 단계 | 읽는 곳 |
|---|---|---|
| 정적 실행의 16,000 B 프레임(묶음) 완료 지연 p95 | 4-5b | `$GC/summary.md` |
| 도착 패턴 비교, P-EDCA 끔에서 BE AIFSN 비교, 전환 시나리오의 16,000 B 프레임 완료 지연 | 4-2, 4-3, 5-3, 6-3 | `$R42/main/summary/summary.md`의 3절; `$R43/main/summary/summary.md`의 4절; `$R53/main/summary/summary.md`의 8절; `$E/summary/summary.md`의 `## 16000 B 묶음 완료` 절 |
| AGILE LOW를 두 파라미터 변화로 분해(정적, 선택 세트) | 4-5 | `$R45/main/summary/summary.md`, `## B —` 절 |
| P-EDCA 끔에서 BE AIFSN 3과 5의 전체 비교와 P-EDCA와의 상호작용 | 4-3 | `$R43/main/summary/summary.md`의 1–3절 |
| 선택 세트의 도착 패턴 비교 | 4-2 | `$R42/main/summary/summary.md`의 1절, seed 1–3 열 |
| 구간별 확보율(그림) | 6-3, 6-5 | `--fig fig_capture`: `$E/summary/capture.csv`, `$RR/summary/rule_capture.csv` |
| VO 지연 대 BE 성공 바이트(그림) | 6-3, 6-5 | `--fig fig_delay_be`: `$E/summary/summary.json`, `$RR/summary/summary.json`, `$E/summary/capture.csv` |
| SVO 구간 경계 전후의 OFF 결정 비율(그림) | 6-3, 6-4, 6-5 | `--fig fig_boundary_actions`, `--compact`이면 파일 `fig_boundary_actions_1col.pdf`: `$E/tasks/eval-*.json`의 결정별 행동 기록, `$L/tasks`, `$RR/tasks/rule-beguard-*` (부트스트랩 seed 20261125) |
| 3GPP 시나리오의 PDB 만족률(그림) | 7-2, 7-6 | `--fig fig_3gpp_pdb`: `$F72/summary/generalization.json`, `$RT/summary/generalization.json` |
| 재학습 DQN의 검증 변동 | 6-10 | `$P610/summary/summary.md`의 `## 보고만 — 검증 곡선` 아래 표 |

### 9.10 추가 수치

7절의 단계가 내는 결과이지만 논문에는 적지 않은 수치다.

| 내용 | 값 | 단계 | 읽는 곳 |
|---|---|---|---|
| 교정: STA 5–16대에서 PSRC 상한 없는 P-EDCA p99 | 8.6–10.0 ms; STA 5대에서 16대로 +17%(보고값 +18%); STA 12대에서 10.0 ms, 13대에서 9.6 ms | P-6 | 7.1절 한 줄 명령의 출력(`mode=ds`) |
| 교정: STA 9–16대에서 P-EDCA 없는 EDCA p99 | 9.8–11.3 ms | P-6 | 같은 명령(`mode=vo`) |
| 재측정 세트, VO12-BE12-16kB(분산)에서 A0 대비 A5의 BE 비율 | 0.409 | 4-5 | `$R45/main/summary/summary.md`, `## C —` 절, C1 행 |
| 재측정 세트, VO12-BE12-16kB(분산)에서 QSRC 문턱만 3으로 올린 기본값(`a2_cw7-7_ds0_p1_q3`) 대 A5 | 지연은 A5보다 0.24 [0.04, 0.43] ms 낮고, BE 성공 바이트는 약 3.7배 | 4-5 | `$R45/main/summary/summary.md`에서 `### 지연`으로 시작하는 하위 절, `M1 − QSRC 3` 행(BE 비율 0.272) |
| VO4-BE12-16kB(분산)에서 BE 보호 선택과 지연 기준 선택의 최선 항목 | 기본값 대비 A2 +21.0%, A2+BE5 +32.6% | 4-4, 4-6 | `$R/_figures/fig4_best_map.json`, `b.conditions[]` (`beguard`와 `delay`, `gain_vs_default_pct`) |
| 도착 패턴, 선택 세트의 OFF − A0 | +0.62(버스트, BE 12), −10.41(분산, BE 12), −0.043(버스트, BE 없음), −9.21(분산, BE 없음) ms | 4-2 | `$R42/main/summary/summary.md`의 1절, seed 1–3 열 |
| SVO의 16,000 B 프레임 완료 p95 | DQN 29.85 ms, P0 대비 −5.11 ms; P1* 28.99 ms | 6-3, 5-3 | `$E/summary/summary.md`의 `## 16000 B 묶음 완료` 절; `$R53/main/summary/summary.md`의 8절 |
| 재학습 DQN의 인접 검증값 사이 최대 변화의 중앙값 | 5.9 ms | 6-10 | `$P610/summary/summary.md`의 `## 보고만 — 검증 곡선` 아래 표 |
| 보상을 32로 나눈 오프라인 재적합(변형 C) | 저밀도 상태의 12.0%가 A2 또는 A3 계열 항목을 1순위로 둠 | 오프라인 적합 | `$OF/summary.md`, `## 탐침 전체(step 3–7)`, `replay` `C` 행 |

---

## 10. 시험 실행

```bash
python3 -m pytest -q                        # pyproject 설정으로 병렬(-n auto, pytest-xdist)
python3 -m pytest -q -n 4                   # 워커 수 지정
python3 -m pytest -q -n 0 tests/test_activity.py   # 골든 지문만, 직렬(디버깅용)
```

- 시험은 약 3,850개이며, 코어 수에 따라 수십 분이 걸릴 수 있다.
- `tests/test_activity.py`는 기본 설정 시뮬레이션의 결과 해시(골든 지문)를 고정한다. 이 시험이 실패하면
  시뮬레이터가 논문 때와 다르게 동작한다는 뜻이다.
- 일부 시험은 numpy가 없으면 건너뛴다. 일부는 git 저장소를 전제로 하므로 1.2절처럼 git 클론에서 돌린다.

---

## 11. 확인 필요 항목

이 저장소의 스크립트만으로는 수치나 입력을 확정할 수 없는 항목이다.

| 항목 | 상태 | 재현 방법(제안) |
|---|---|---|
| 단계 5-4의 `approval.json` | 원 실행에서는 이 저장소 밖의 도구로 만들었다. 7.7절에 필드를 적었지만, 이 안내의 절차로 처음부터 다시 만들어 보지는 않았다 | 7.7절의 필드 목록과 `verify_approval`. 계보 대조를 통과하도록 같은 클론에서 P-3을 먼저 돌린다 |
| 6.6절: 학습 이력 20개에서 BE AIFSN 5 항목 다섯 개는 안정된 저밀도에서 결정당 보상이 비슷했고, 밀도 증가 시점의 할인 누적 보상은 A2와 A3 계열이 A5와 A0 계열 및 OFF보다 낮았다 | 이 저장소 밖의 일회성 분석이며, 어떤 요약 파일에도 이 값이 없다 | `$C/main_*_s*/transitions.csv` (`scenario`, `round`, `worker`, `step`, `composition`, `action_name`, `reward`)에서 계산한다. 구성 변화에 인접하지 않은 저밀도 결정에 대해 항목별 `reward` 평균을 구하고, `vo4_be12`에서 `vo12_be12`로 바뀐 뒤 첫 결정부터의 할인 누적 보상(γ = 0.9, 표 5)을 계열(항목과 그 `-be5` 변형)별로 묶는다 |

---

## 부록: 원 실행과 이 안내의 차이

- 원 실행은 단계를 여러 기계에 나눠 돌렸고, 학습은 작업 대기열로 분배했다. 이 안내는 같은 러너를 한 기계에서 차례로
  부르는 명령으로 바꿔 적었다. 결과는 기계와 워커 수에 무관하다.
- 원 실행의 단계 4-2, 4-3, 4-5, 4-6, 5-2, 5-3, 7-1, 7-2, 7-3, 7-4, 7-6, 8-1은 대표 보고를 근거로 CPython 교차
  확인을 생략 기록했다. 이 안내의 단계 4-2는 실제 교차 확인을 한다(결과 수치는 같다).
- 6-5의 규칙 항목을 측정 전에 출력하던 일회성 도구는 저장소에 없다. 7.20절의 `rule_references` 호출로 대신한다.
- 원 작업에서 일부 본문 수치는 일회성 분석으로 계산했다. 7.25절은 저장된 기록에서 그 수치를 다시 만드는 명령을
  주며, 남은 항목 하나는 11절에 적었다.
