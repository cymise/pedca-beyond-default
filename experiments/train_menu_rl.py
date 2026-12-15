"""메뉴 RL 학습 — 라운드식 병렬 수집 (작업 5, DESIGN-agent-policy §7, experiments/README 실험 7).

## 왜 라운드식인가

결정 간격 1 s(결정 6)에서 RL 한 스텝 = 시뮬레이션 1 s ≈ 벽시계 10~30 s다. 순차 학습은 1만 스텝에
30~45 h가 든다. 그래서 **라운드마다** 현재 정책(ε-greedy)을 워커에 복제해 에피소드를 하나씩 동시에 돌리고,
워커가 모은 전이 (s, a, r, s')를 마스터가 한꺼번에 반영한 뒤 다음 라운드로 간다:

    for r in 1..R:
        ε_r = EpsilonSchedule(r)                         # 라운드 단위 감쇠
        plan = round_plan(seed, r)                       # 에피소드 N개: S2 ⌊N·frac⌉개 + S1(STA 무작위)
        스냅샷 = policy.snapshot()                        # 워커 복제본 (학습하지 않는다 — learn=False)
        결과 = 워커들(하네스 run_episode(시나리오, PolicySpec(스냅샷, ε_r), sim_seed))
        전이 = 결정 로그 → (s, a, r, s')                  # transitions_from_records, 워커 순서 → 창 순서
        policy.learn_batch(전이)                          # TabularQ: 식 (14)를 준 순서로 / DQN: 버퍼 + 경사 스텝
        curve.csv · transitions.csv · episodes.csv 한 줄씩, checkpoints/round_r 저장

## 학습 분포 (PROMPT-next-tasks 작업 5 "열린 점")

- **S1** `s1_intel(N, 160 B, episode 18 s, 창 1 s, warm-up 1)`, N은 {4, 8, 12, 16}에서 균등 무작위.
- **S2** `s2_intel(((8, 6 s), (16, 6 s), (8, 6 s)), 160 B, 창 1 s, warm-up 1)` — 18 s.
- 라운드당 에피소드 `--episodes`(기본 8) 중 S2 = round(N × `--s2-fraction`(기본 0.25)) = 2개, 나머지 S1.
  S4(STA 6·10·14, 16 → 8 → 16)는 **평가 전용**(`eval_menu_rl.py`).
- 에피소드마다 초기 파라미터는 기본값(cold start) — env가 창 0을 기본값으로 돌린다(결정 12(a)). 첫 결정의
  입력 관측이 그 창의 관측이다. 에피소드당 결정 17회 = 전이 17개.
- 보상은 env의 `RewardWeights()` 기본값 그대로(D-4) — 평가 지표(최악 VO STA p95)와 분리.
- 시뮬레이션 seed = 100,000 + 1,000·r + 워커 번호 — 평가 seed(1–5)와 겹치지 않는다.

## 결정성

라운드 r의 계획·워커별 탐색 seed·DQN 미니배치 난수는 전부 (seed, r[, 워커])에서 `rng.derive_seed`로 유도한다.
그래서 결과는 프로세스 수(`--workers`)와 완료 순서에 무관하고(마스터가 워커 번호 순으로 모은다),
`--resume`으로 이어 달린 학습은 한 번에 달린 학습과 같다(테스트). 라운드 수에 의존하는 값도 없다(ε는
라운드 번호만의 함수) — 10라운드 체크포인트에서 `--resume --rounds 30`으로 늘려도 앞 10라운드가 그대로다.

## 실행

    python3 experiments/train_menu_rl.py --dry-run                                   # 계획·예상 시간 (쓰지 않는다)
    nohup python3 experiments/train_menu_rl.py --rounds 30 > experiments/results/menu_rl/tabq.log 2>&1 &
    python3 experiments/train_menu_rl.py --resume --rounds 30                        # 끊긴 곳(또는 10라운드)부터
    python3 experiments/train_menu_rl.py --algo dqn --rounds 30                      # P8
    python3 experiments/train_menu_rl.py --features v2 --out experiments/results/menu_rl/tabq_f2   # 관측 특징 v2
    python3 experiments/train_menu_rl.py --rounds 2 --episodes 2 --workers 2 --episode-s 0.3 --phase-s 0.1 \\
        --window-ms 50 --stas 4,8 --out /tmp/menu_rl_smoke                          # 배선 점검(수십 초)

결과(`--out`, 기본 `experiments/results/menu_rl/{algo}/`): `config.json`(설정·메뉴·보상 가중치),
`curve.csv`(라운드마다 한 줄 — 학습 곡선), `curve.md`(같은 표의 마크다운), `transitions.csv`(전이 전부 —
오프라인 재학습·분석용), `episodes.csv`(에피소드마다 한 줄), `checkpoints/round_NNN.{json|npz}`,
`final.{json|npz}`. CSV·체크포인트는 git 밖(.gitignore의 `experiments/results/`) — seed 고정이라 재생성된다.

## 관측 특징 v2 (`--features v2`, 기본 v1 — DESIGN-agent-policy §7.11, 결정 22 보강 6)

정책 상태에 활성 P-EDCA STA 수와 창의 DS-CTS 수를 더한다(`pedca_sim.agent.menu_rl` 독스트링). 특징 집합은
`config.json`의 `feature_set`과 체크포인트에 기록되고, `--resume`은 다르면 거부한다(이 키가 없는 이전 결과는 v1).
v2면 `transitions.csv`에 `s_active_pedca`·`s_ds`·`s2_active_pedca`·`s2_ds` 열이 붙는다(v1 열은 그대로).

## RL 재학습 선택지 (작업 묶음 1, DESIGN-agent-policy §7.13 — 전부 기본 끔 = 위의 학습 그대로)

    python3 experiments/train_menu_rl.py --menu v2-be --features v3 --reward v2 --window-ms 500 --obs-window-ms 1000 --dry-run

- `--menu {k8, v2, v2-be}`(기본 k8): 결정 14의 `MENU_K8` / 메뉴 v2 `MENU_V2`(K = 7, 결정 45·46·56) / 메뉴 v2 × EDCA BE
  AIFSN {3, 5} `MENU_V2_BE`(K = 14, 결정 60 — STA와 AP 모두에 BE AIFSN을 건다).
- `--features v3`: 관측 특징 v3(결정 34·35·54). env 관측 v3을 자동으로 켜고(`EnvOptions(obs_v3=True)`), 활성 STA 좌표를
  넣는다(결정 34 — `use_active_sta`가 True로 기록된다). 칸 경계·DQN 표준화 상수는 작업 묶음 2에서 실제 분포로 잡은 값
  (`menu_rl.V3_EDGES`·`FEATURE_CENTER_V3`·`FEATURE_SCALE_V3`, DQN 지연은 로그 — DESIGN-agent-policy §7.14)이다.
  `--allow-placeholder-constants`는 작업 묶음 1의 자리표시자 상수를 **고른다**(배선 점검용 — 본 학습에 쓰지 않는다).
- `--reward v2`: 보상 v2(결정 36, `RewardWeightsV2` — 꼬리 항 = 최악 VO STA p95). 기본 v1 = `RewardWeights()`.
- `--reward v3`: 보상 v3(결정 75·77, `RewardWeightsV3`) = v2 + 창 전체 BE 굶주림 지시자 b(같은 관측 창에 활성 BE STA가 있고 그
  STA들의 BE 성공 합계가 0이면 1, 아니면 0, 가중치 1). env가 창마다 b(`be_starvation_indicator`)와 그 셈(`num_active_be_sta`·
  `num_be_success`·`num_be_zero_success_sta`)을 결정 로그 관측에 싣는다.
- `--obs-window-ms`: 관측·보상 미끄럼 창(결정 38). `--window-ms 500 --obs-window-ms 1000` = 500 ms마다 결정, 관측·보상은
  최근 1 s. 첫 결정은 1 s(warm-up 1 s = 2창). 한 스텝이 0.5 s가 되므로 γ = 0.9의 시간 지평이 절반이 된다 — γ는 자동으로
  바꾸지 않는다(필요하면 `--gamma`).
- `--worst-p95-queue-age`: 결정 67 — 최악 VO STA p95에서 표본 0인 활성 VO STA를 창 끝 큐의 가장 오래된 VO 프레임 대기
  시간으로 대체한다(관측 v3·보상 v2가 같은 값을 쓴다, `agent.env.worst_vo_p95_window`). 최악 STA p95를 쓰는 설정
  (`--features v3` 또는 `--reward v2`)에서만 받는다. 기본 끔 = NaN → 16 ms(지금 규칙).

이 선택지는 `config.json`(`menu_name`·`reward`·`obs_window_ms`·`obs_v3`·`allow_placeholder_constants`·`worst_p95_queue_age`)에
남고 `--resume`은 다르면 거부한다(키가 없는 이전 결과 = 기본값). 학습은 이 작업 묶음에서 돌리지 않았다.

## S3 학습 에피소드·PyPy 워커·검증 곡선 (작업 묶음 2, DESIGN-agent-policy §7.14 — 전부 선택, 기본 = 위의 학습 그대로)

    python3 experiments/train_menu_rl.py --scenario s3train --algo tabq --seed 1 --worker-python pypy3 --workers 10 \
        --rounds 40 --validate-every 5 --out experiments/results/menu_rl/pilot_tabq_s1        # 시범 학습 1회 (결정 80)

- `--scenario s3train`(기본 `s1s2` = 작업 5의 S1·S2): 결정 79의 학습 에피소드 — 8 s = warm-up 1 s + 조성 A 3.5 s + 조성 B 3.5 s, A·B는
  S3 조성 셋의 서로 다른 순서쌍(균등 무작위), 16000 B 펼쳐 넣기·BE TXOP U[1500, 5000] µs(`experiments/menu_rl_s3train.py`). 이 시나리오의
  선택지와 기본은 아래 "작업 묶음 3" 절(결정 38·34·35·54·67·75·77·60·81·83). 시뮬레이션 seed = 1,000,000 + 1,000·r + 워커
  (`menu_train.S3T_SIM_SEED_BASE` — 선택 1–3·독립 4–8·9–28·작업 5 학습 seed와 겹치지 않는다). `--s3-phase-s`(기본 3.5)는 배선 점검용 축소.
- `--worker-python PATH`(예: `pypy3`): 에피소드 워커를 그 인터프리터의 별도 프로세스로 돌린다(`experiments/menu_rl_worker.py`,
  결정 43 ④). 워커는 시뮬레이션과 행동 선택만(DQN은 순수 Python 순전파 `menu_pyforward`), 학습자(TabularQ 갱신, DQN 역전파·Adam)는
  이 프로세스(CPython + numpy)다. 작업·결과는 JSON 줄(`pedca_sim.agent.menu_worker`). 결과는 워커 수·인터프리터와 무관하다(시험).
  주지 않으면 지금까지처럼 이 인터프리터의 프로세스 풀(`--workers`)이다.
- `--validate-every N`(s3train, 기본 0 = 끔): N라운드마다(그리고 마지막 라운드) 학습 정책(greedy)을 검증 seed 24–28 × S3a·S3b(18 s,
  평가와 같은 시나리오)에서 돌려 `validation.csv`·`validation.md`에 적는다 — **보고 전용**(결정 80: 조기 종료·체크포인트 선택 없음).
  `--validate-episode-s`·`--validate-seeds`는 배선 점검용 축소(평가 seed 19–23은 거부).
- 라운드마다 `curve.csv`에 행동 정책의 **VO12·BE12 창에서 BE 5 항목을 고른 비율**(`be5_vo12_be12` — 결정 77 후속), 그 상태들에서 갱신 뒤
  greedy가 BE 5를 고르는 비율(`greedy_be5_vo12_be12`), 보상 창의 b 평균(`b_mean`), 학습자 시간(`learn_s`)·검증 시간(`validation_wall_s`)이
  붙는다. `transitions.csv`에는 행동 창의 조성(`composition`)과 보상 창의 b(`b`)가 붙는다.
- 결정 67 대체 기록(보고 전용 — 작업 묶음 1 적대적 검증 2의 남긴 점 ②): `transitions.csv`의 `imputed_sta`·`fallback_sta`·`imputed_max_us`
  (보상 창에서 큐 대기 시간으로 대체한 STA 수·폴백 STA 수·대체 값의 최댓값 us), `validation.csv`의 `imputed_windows`·`imputed_max_us`, 라운드
  로그의 "결정 67 대체 k/N창". 학습 값은 바뀌지 않는다(이미 대체된 최악 STA p95가 특징·보상에 들어간다).

## 메뉴 K = 15·활성 P-EDCA 지원 기준·Q 초기값 −24 (작업 묶음 3, 결정 81·83 — DESIGN-agent-policy §7.16)

    python3 experiments/train_menu_rl.py --scenario s3train --algo tabq --seed 1 --worker-python pypy3 --workers 10 --episodes 10 \
        --rounds 100 --validate-every 5 --menu v2-be-off --q-init -24 --active-pedca capable --alpha-schedule visit \
        --out experiments/results/menu_rl/pilot2_tabq_s1                                     # 시범 2 (결정 81·87·88)

- **`--scenario s3train`의 값**: `--menu v2-be-off`(K = 15 — 메뉴 v2 × BE AIFSN {3, 5} + "P-EDCA 끔 + BE AIFSN 3", 결정 83)·`--features v3`·
  `--reward v3`·`--window-ms 500`·`--obs-window-ms 1000`·`--worst-p95-queue-age`·`--active-pedca capable`(결정 83 ② — 관측의 활성 P-EDCA STA
  수를 P-EDCA 지원 기준으로, env `active_pedca_capable`), Q 초기값 TabularQ **−24**(`menu_rl.V3_Q_INIT_TABQ`, 결정 81 — 시범 1의 후반 행동 보상
  −2.4 ÷ (1 − 0.9)) · DQN 출력 편향 초기값도 −24(결정 86 — 결정 85 ①의 −37 유지를 바꿈: 출력층 가중치가 아주 작게 시작해 고르지 않은
  행동의 Q가 거의 q_init에 머물고, Adam lr 1e-3은 편향을 스텝당 약 lr만 움직인다).
- **명시값은 존중한다**(작업 묶음 2 적대적 검증의 남긴 점 ① — 예전에는 `--q-init -7`·`--window-ms 1000`을 명시해도 기본값과 구별되지 않아
  조용히 바뀌었다). 인자의 기본은 "주지 않음"이고 시나리오가 그 값을 채운다. 명시한 `--q-init`은 그대로 쓴다. 결정 79·38·34·35·54·67·75·77·60과
  모순되는 명시값(`--window-ms 1000`·`--obs-window-ms 2000`·`--features v2`·`--reward v2`·`--menu v2`/`k8`)과, 끔이 있는 메뉴에 멤버 기준
  (`--menu v2-be-off --active-pedca member` — 결정 83 ②)은 거부한다. 끔이 있는 메뉴의 지원 기준은 s1s2에도 같다(주지 않으면 capable, member는
  거부 — 작업 묶음 3 적대적 검증).
- **시범 1 재현**: `--scenario s3train --menu v2-be --q-init -37 --active-pedca member --alpha-schedule const`(나머지는 시범 1 명령 그대로 — 작업 묶음 4 뒤로는 `--alpha-schedule const`까지) — 작업 묶음 2 코드의 시범 1과
  같은 설정·같은 작업 JSON이다(`config.json`의 `active_pedca_capable: false`는 그 키가 없던 시범 1의 값과 같다).
- `config.json`에 `menu`(K = 15 dict)·`active_pedca_capable`·`policy.q_init`이 남고 `--resume`은 다르면 거부한다. 체크포인트에도 지원 기준이면
  `active_pedca: "capable"`이 남고(`menu_rl` 독스트링), 이어 달릴 때 설정과 다르면 거부한다. `curve.csv`는 이어 달리기가 다시 쓰지 않는 파일이라
  머리줄이 지금 열과 다르면 라운드를 돌리기 전에 거부한다(`_append_csv`도 머리줄을 본다 — 남긴 점 ⑤).
- **끔 비율**(결정 83 비고 — 켬·끔 선택 비율을 파라미터 조정과 따로 보고): 끔이 있는 메뉴면 `curve.csv`에 `off_share`(행동 정책)·`greedy_off_share`
  (갱신 뒤 greedy가 그 라운드 상태들에서 끔을 고르는 비율)와 s3train이면 조성별 `off_vo4_be12`·`off_vo12_be12`·`off_vo12_be0`(행동 창의 조성 =
  일정표 기준, BE5 비율과 같은 규칙), `validation.csv`에 `off_share`와 조성별 셋, `validation.md`·라운드 로그에 같은 값. 끔이 없는 메뉴의 열은
  작업 묶음 2와 같다(BE5 비율·결정 67 대체 열 포함).

## 메뉴 v3 기본 (표준 타이밍 재선별, 결정 135 ① — 2026-11-23)

- `--scenario s3train`의 메뉴 기본이 **`v3-be-off`(K = 13 = 메뉴 v3 6항목 × BE AIFSN {3, 5} + 끔)**로 바뀌었다(`agent.menu.MENU_V3_BE_OFF`).
  메뉴 v3은 표준 타이밍에서 다시 돌린 선별(재실행 4-4)의 결과다 — M1 = `a2_cw7-7_ds2_p4_q1`(M8 + CWds 2), M2·M5 빈자리.
- 13 µs 결과(K = 15)를 재현하려면 `--menu v2-be-off`를 명시한다(위 명령들은 그때의 명령 그대로다). `config.json`의 `menu_name`·`menu` dict가
  어느 메뉴인지 남기고, `--resume`·평가 러너는 메뉴가 다르면 거부한다.

## TabularQ 방문 횟수 기반 학습률·시범 2 길이 (작업 묶음 4, 결정 87·88 — DESIGN-agent-policy §7.17)

    python3 experiments/train_menu_rl.py --scenario s3train --algo tabq --seed 1 --worker-python pypy3 --workers 10 --episodes 10 \
        --rounds 100 --validate-every 5 --menu v2-be-off --q-init -24 --active-pedca capable --alpha-schedule visit \
        --out experiments/results/menu_rl/pilot2_tabq_s1                                     # 시범 2 (결정 81·87·88)

- `--alpha-schedule {const,visit}`: TabularQ 학습률 일정(`menu_rl` 독스트링 "학습률 일정"). `const` = α 고정(`--alpha`, 작업 5 그대로), `visit` =
  α_eff = max(1/n, `--alpha`)(n = 그 (상태, 행동)의 이번 갱신을 포함한 갱신 수 — 처음 1/α번은 표본 평균, 그 뒤 α). 주지 않으면 `const`이고,
  **`--scenario s3train --algo tabq`이면 `visit`**(결정 87). 명시값은 그대로 쓴다. DQN은 Adam 학습률(`--dqn-lr`)이라 해당 없다 — `--algo dqn`에
  `visit`를 주면 거부한다(설정에는 `const`가 남는다).
- `config.json`의 `alpha_schedule`(키가 없는 이전 결과 = `const`)과 TabularQ 체크포인트(`visit`일 때만 `"alpha_schedule": "visit"`)에 남고,
  `--resume`은 설정이나 체크포인트의 일정이 다르면 거부한다. 그래서 **시범 1·작업 묶음 3까지의 s3train 결과를 이어 달리거나 재현하려면
  `--alpha-schedule const`를 더한다**(시범 1 재현 = `--menu v2-be --q-init -37 --active-pedca member --alpha-schedule const`).
- 시범 2 길이(결정 88): 100라운드, 검증 5라운드마다(20점). ε 일정은 라운드 번호만의 함수라 100라운드 실행의 첫 k라운드 = k라운드 실행이다.

## 3GPP 학습 (결정 112 — DESIGN-agent-policy §7.23)

    python3 experiments/train_menu_rl.py --scenario s3train --traffic tr38838m1 --algo tabq --seed 1 --episodes 10 --rounds 80 \
        --validate-every 5 --menu v2-be-off --q-init -24 --active-pedca capable --dry-run

- `--traffic {spread16000,tr38838m1}`(기본 spread16000, s3train 전용): 학습 에피소드(결정 79 배치)와 검증(S3a·S3b, seed 24–28)의 VO 트래픽.
  `tr38838m1` = 3GPP TR 38.838 Model 1(지터 끔, 결정 102) — `experiments/menu_rl_s3train_tr.py`(VO 플로우만 바꾸고 BE·활동 일정·결정 시각·env
  선택지·라운드 계획·seed는 16000 B와 같다). 관측 처리 상수는 16000 B 그대로(열린 결정 권고 (나) 전제).
- 기본(spread16000)은 이 선택지 이전과 **바이트 단위로 같다**(config.json·작업 JSON·결과 — 시험 `tests/test_menu_rl_s3train_tr.py`). 3GPP면
  `config.json`의 `s3train` 절이 `traffic`·`arrival = "burst"`·`traffic_params`를 싣고(`vo_msdu_bytes` 없음) 검증 절에 `traffic`이 붙는다.
  `--resume`은 `s3train` 절을 비교하므로 트래픽이 다르면 거부한다.
- 예상 시간(dry-run)은 16000 B 모형에 3GPP 비 상한 0.8을 곱한다(`menu_rl_s3train_tr.COST_RATIO` = 0.6–0.8, §7.21 스모크).

## DQN Huber κ·틱 가속 (2026-11-26 — PREREG-rl-capture-followup §3, 결정 164·166 (마))

    python3 experiments/train_menu_rl.py --scenario s3train --algo dqn --seed 1 --worker-python pypy3 --workers 10 --episodes 10 \
        --rounds 80 --validate-every 5 --menu v3-be-off --q-init -24 --active-pedca capable --huber-delta 1e9 --tick-accel

- `--huber-delta κ`(DQN 전용, 기본 1.0 = `MenuDQNPolicy` 생성자 기본 = 6-2 본 학습): DQN 손실의 Huber κ를 `MenuDQNPolicy(huber_delta=κ)`로
  넘긴다(체크포인트·`final.npz`의 `config.huber_delta`에도 남는다). 양의 유한수만 받고, TabularQ에 주면 거부한다.
- `--tick-accel`(기본 끔): 학습·검증 에피소드마다 `SimConfig.schedule_traffic = skip_stable_rx = jump_mac_events = True`(결정 164 플래그 셋).
  시나리오 설명에 `tick_accel: true`를 실어 마스터와 외부 워커(PyPy)가 같은 함수(`experiments/menu_rl_tick.py`)로 `build(seed)`를 감싼다 —
  `benchmark_tick_cost.py --mode events`와 같은 방식. 시뮬레이터 결과(전이·체크포인트·지문)는 끈 학습과 같아야 한다(결정 131 절차의 2라운드
  대조로 확인 — experiments/README "메뉴 RL 학습 선택지").
- **config.json 기록과 없음의 뜻**: 기본값이면 키를 싣지 않는다 — 기본 설정의 config.json·작업 JSON은 이 선택지 전과 바이트 단위로 같다(결정 112의
  `traffic`과 같은 규칙, 기존 골든 다이제스트 그대로). 기본이 아니면 최상위 `huber_delta`(실수)·`tick_accel`(true)이 남는다. 키가 없는 설정(이 선택지 전
  결과 포함)은 κ 1.0(DQN)·틱 가속 끔으로 읽는다(`CONFIG_DEFAULTS`, `huber_delta_of`·`tick_accel_of`).
- `--resume`은 두 키를 비교해 다르면 거부한다(`RESUME_KEYS` — κ는 없음과 1.0을 같게 본다). DQN 체크포인트의 κ가 설정과 다르면 그것도 거부한다.
  틱 가속도 이어 달릴 때 같은 값이어야 한다(한 학습 기록은 한 가지 실행 경로).
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import math
import multiprocessing as mp
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pedca_sim.agent import (  # noqa: E402
    MENU_K8,
    ActionMenu,
    EpsilonSchedule,
    MenuQPolicy,
    RewardWeights,
    load_menu_policy,
)
from pedca_sim.agent.env import EnvOptions  # noqa: E402
from pedca_sim.agent.menu import MENUS, menu_by_name  # noqa: E402
from pedca_sim.agent.menu_rl import (  # noqa: E402
    ACTIVE_PEDCA_MODES,
    ALPHA_SCHEDULES,
    FEATURE_SETS,
    V3_Q_INIT_TABQ,
    Transition,
)
from pedca_sim.agent.menu_train import (  # noqa: E402
    S2_STAS,
    S3T_SIM_SEED_BASE,
    SIM_SEED_BASE,
    VO_MSDU_BYTES,
    WARMUP_WINDOWS,
    EpisodeTask,
    collect_episode,
    round_plan,
    round_plan_s3,
    scenario_for,
    warmup_windows_for,
)
from experiments import menu_rl_s3train as s3t  # noqa: E402
from experiments import menu_rl_s3train_tr as s3tr  # noqa: E402  (결정 112 — 3GPP 학습 트래픽, 16000 B는 s3t로 그대로 넘긴다)
from experiments import menu_rl_tick as mtick  # noqa: E402  (결정 164 틱 가속 표시 — 없으면 s3tr 그대로)
from pedca_sim.agent.types import REWARD_VERSIONS, reward_weights  # noqa: E402
from pedca_sim.harness import s1_intel  # noqa: E402
from pedca_sim.rng import derive_seed  # noqa: E402

# ======================================================================
# 기본값 (PROMPT-next-tasks 작업 5 · 이 작업의 스펙)
# ======================================================================
ALGOS = ("tabq", "dqn")
ROUNDS = 30
EPISODES_PER_ROUND = 8
#: 다른 에이전트와 14코어를 나눠 쓴다.
WORKERS = 8
STAS: tuple[int, ...] = (4, 8, 12, 16)
S2_FRACTION = 0.25
EPISODE_S = 18.0
PHASE_S = 6.0
WINDOW_MS = 1000.0
# S2_STAS(8 → 16 → 8)·WARMUP_WINDOWS(1)·VO_MSDU_BYTES(160)·SIM_SEED_BASE(100,000)는 `pedca_sim.agent.menu_train`.

#: 시뮬레이션 1 s당 벽시계(s) ≈ A + B × 활성 STA 수 — `s2_oracle.py`·`oracle_grid.py`와 같은 모형(12개 동시
#: 실행 기준). 거친 예상이다(다른 작업이 CPU를 쓰면 길어진다).
_COST_A_S = 5.8
_COST_B_S = 1.375

DEFAULT_OUT_ROOT = Path(__file__).resolve().parent / "results" / "menu_rl"
WORKER_SCRIPT = Path(__file__).resolve().parent / "menu_rl_worker.py"

#: 학습 시나리오 — `s1s2`(작업 5, 기본) / `s3train`(결정 79).
SCENARIOS = ("s1s2", "s3train")
#: 인자의 "주지 않음" 표시 — 시나리오가 값을 채운다(`resolve_scenario_options`). 명시값과 기본값을 가르려고 둔다(작업 묶음 2 적대적
#: 검증의 남긴 점 ①: 예전에는 기본값과 같은 명시값이 프리셋에 조용히 바뀌었다).
_UNSET = None
#: s1s2(작업 5·작업 묶음 1)의 기본값 — 인자를 주지 않으면 이 값.
S1S2_DEFAULTS = {"menu": "k8", "features": "v1", "reward": "v1", "window_ms": WINDOW_MS, "obs_window_ms": None,
                 "worst_p95_queue_age": False, "active_pedca": "member"}
#: `--scenario s3train`의 선택지(모듈 독스트링 "작업 묶음 3") — (인자 이름, 기본값, 명시해도 받는 값들). 다른 값을 명시하면 거부한다.
S3TRAIN_PRESET = (
    # 결정 135 ①(2026-11-23): 기본 = 메뉴 v3 끔 판(K = 13, 표준 타이밍 재선별). v2-be-off(K = 15, 결정 83)·v2-be(시범 1, 결정 60)는
    # 13 µs 결과 재현용, v3-be(K = 12)는 끔 없는 대조.
    ("menu", "v3-be-off", ("v3-be-off", "v3-be", "v2-be-off", "v2-be")),
    ("features", "v3", ("v3",)),                          # 결정 34·35·54
    ("reward", "v3", ("v3",)),                            # 결정 75·77
    ("window_ms", 500.0, (500.0,)),                       # 결정 38
    ("obs_window_ms", 1000.0, (1000.0,)),                 # 결정 38
    ("worst_p95_queue_age", True, (True,)),               # 결정 67
    ("active_pedca", "capable", ("capable", "member")),   # 결정 83 ②; member = 시범 1 재현(끔이 없는 메뉴에서만)
)
#: s1s2의 Q 초기값 기본(작업 5).
Q_INIT_DEFAULT = -7.0
#: s3train의 Q 초기값 기본(`--q-init`을 주지 않으면) — TabularQ·DQN 공통 −24(`V3_Q_INIT_TABQ`, 결정 81·86 — 이름은 결정 81 당시 그대로).
#: DQN은 출력층 편향의 초기값이다(결정 86이 결정 85 ①의 −37 유지를 바꿨다). 명시한 `--q-init`이 언제나 우선한다.
S3TRAIN_Q_INIT = {"tabq": V3_Q_INIT_TABQ, "dqn": V3_Q_INIT_TABQ}
#: 검증에 쓰면 안 되는 seed — 평가 seed(결정 55).
EVAL_SEEDS = frozenset(range(19, 24))
VALIDATION_CSV = "validation.csv"
VALIDATION_MD = "validation.md"
#: s3train 예상 시간 모형 — 시뮬레이션 1 s당 벽시계(s), 16000 B S3 조성, 이 작업 묶음의 측정(DESIGN-agent-policy §7.14 E). 거친 값이다.
S3T_COST_S_PER_SIM_S = {"pypy": 10.0, "cpython": 40.0}
#: 학습 VO 트래픽(결정 112, s3train 전용) — `spread16000`(기본, 결정 32·79) / `tr38838m1`(3GPP Model 1, 결정 102). 모듈 독스트링 "3GPP 학습".
TRAFFICS = s3tr.TRAINING_TRAFFICS
DEFAULT_TRAFFIC = s3tr.TRAFFIC_SPREAD16000

CONFIG_JSON = "config.json"
CURVE_CSV = "curve.csv"
CURVE_MD = "curve.md"
TRANSITIONS_CSV = "transitions.csv"
EPISODES_CSV = "episodes.csv"
CHECKPOINT_DIR = "checkpoints"

#: `--resume` 때 같아야 하는 설정 키 (라운드 수·프로세스 수는 바뀌어도 된다). 뒤의 다섯
#: (`s2_stas`·`warmup_windows`·`vo_msdu_bytes`·`sim_seed_base`·`reward_weights`)은 CLI가 아니라 코드 상수다 —
#: 이어 달리는 쪽의 코드에서 상수가 바뀌었으면 이어 달린 라운드가 config.json에 적힌 것과 다른 seed·시나리오·보상으로
#: 돌면서 config.json은 옛 값을 그대로 싣게 되므로 거부한다.
RESUME_KEYS = (
    "algo", "seed", "episodes_per_round", "stas", "s2_fraction", "episode_s", "phase_s", "window_ms",
    "epsilon", "policy", "sweeps", "dqn_steps", "use_active_sta", "menu", "feature_set",
    "s2_stas", "warmup_windows", "vo_msdu_bytes", "sim_seed_base", "reward_weights",
    "reward", "obs_window_ms", "obs_v3", "allow_placeholder_constants", "worst_p95_queue_age",
    "scenario", "s3train", "active_pedca_capable",
    "alpha_schedule",
    # 2026-11-26 학습 선택지(모듈 독스트링 "DQN Huber κ·틱 가속") — 기본값이면 config.json에 키가 없다(없음 = 기본).
    "huber_delta", "tick_accel",
)
#: 설정 키가 없던 이전 결과의 값 (`--resume` 비교·이어 달리기). `feature_set`은 관측 특징 v2 이전 = v1, RL 재학습
#: 선택지(작업 묶음 1)는 그 이전 = 기본값.
CONFIG_DEFAULTS = {
    "feature_set": "v1", "reward": "v1", "obs_window_ms": None, "obs_v3": False,
    "allow_placeholder_constants": False, "menu_name": "k8", "worst_p95_queue_age": False,
    "scenario": "s1s2", "s3train": None, "validation": None, "active_pedca_capable": False,
    "alpha_schedule": "const",
    # 없음 = 기본: `huber_delta` None = DQN이면 `MenuDQNPolicy` 기본 κ(`DQN_HUBER_DELTA_DEFAULT`), TabularQ면 해당 없음 / `tick_accel` 끔.
    "huber_delta": None, "tick_accel": False,
}
#: DQN Huber κ의 기본 — `MenuDQNPolicy(huber_delta=1.0)` 생성자 기본값 그대로(6-2 본 학습의 값, 결정 166 (마)의 변형 A). 시험이 생성자 기본과
#: 같은지 본다. `--huber-delta`가 이 값이면 config.json에 키를 싣지 않는다(이 선택지 전과 같은 설정 텍스트).
DQN_HUBER_DELTA_DEFAULT = 1.0
#: `--scenario s3train --algo tabq`의 학습률 일정 기본(결정 87 — 모듈 독스트링 "작업 묶음 4"). s1s2·DQN은 "const".
S3TRAIN_ALPHA_SCHEDULE = "visit"


def _cfg_get(cfg: dict, key: str):
    return cfg.get(key, CONFIG_DEFAULTS.get(key))


def huber_delta_of(cfg: dict) -> float | None:
    """설정 → DQN Huber κ. 키가 없으면(기본·이 선택지 전 설정) `DQN_HUBER_DELTA_DEFAULT`, TabularQ는 None(해당 없음)."""
    if cfg.get("algo") != "dqn":
        return None
    value = _cfg_get(cfg, "huber_delta")
    return DQN_HUBER_DELTA_DEFAULT if value is None else float(value)


def tick_accel_of(cfg: dict) -> bool:
    """설정 → 틱 가속(결정 164 플래그 셋) 사용 여부. 키가 없으면 끔."""
    return bool(_cfg_get(cfg, "tick_accel"))


def _resume_value(cfg: dict, key: str):
    """`--resume` 비교값 — `huber_delta`는 없음과 기본 κ를 같게 본다(손으로 1.0을 적은 설정도 같은 학습)."""
    return huber_delta_of(cfg) if key == "huber_delta" else _cfg_get(cfg, key)


def _ext(algo: str) -> str:
    return ".json" if algo == "tabq" else ".npz"


# ======================================================================
# 정책 만들기·체크포인트
# ======================================================================
def env_options_of(cfg: dict) -> EnvOptions | None:
    """설정 → 시나리오의 env 선택지(결정 38·36·34·35·54). 전부 기본값이면 None — 지금까지와 같은 시나리오."""
    obs_ms = _cfg_get(cfg, "obs_window_ms")
    options = EnvOptions(
        obs_window_us=None if obs_ms is None else int(round(obs_ms * 1e3)),
        obs_v3=bool(_cfg_get(cfg, "obs_v3")),
        reward=_cfg_get(cfg, "reward"),
        worst_p95_queue_age=bool(_cfg_get(cfg, "worst_p95_queue_age")),
        active_pedca_capable=bool(_cfg_get(cfg, "active_pedca_capable")),
    )
    return None if options.is_default else options


def active_pedca_of(cfg: dict) -> str:
    """설정 → 정책에 기록할 활성 P-EDCA 기준("member"/"capable", 결정 83 ② — `menu_rl` 독스트링 "활성 P-EDCA 기준")."""
    return "capable" if _cfg_get(cfg, "active_pedca_capable") else "member"


def _placeholder_kwargs(cfg: dict) -> dict:
    """v3이면 자리표시자 허락 여부를 정책에 넘긴다(v1·v2는 인자를 주지 않는다 — 생성 호출이 지금까지와 같다)."""
    if _cfg_get(cfg, "feature_set") != "v3":
        return {}
    return {"allow_placeholder": bool(_cfg_get(cfg, "allow_placeholder_constants"))}


def make_policy(cfg: dict):
    """설정 → 새 정책 (라운드 0의 마스터). 망 초기화 seed는 `derive_seed(seed, "menu-rl-init")`."""
    pol = cfg["policy"]
    init_seed = derive_seed(cfg["seed"], "menu-rl-init")
    if cfg["algo"] == "tabq":
        return MenuQPolicy(
            ActionMenu.from_dict(cfg["menu"]),
            alpha=pol["alpha"],
            gamma=pol["gamma"],
            q_init=pol["q_init"],
            epsilon=cfg["epsilon"]["start"],
            use_active_sta=cfg["use_active_sta"],
            seed=init_seed,
            feature_set=_cfg_get(cfg, "feature_set"),
            active_pedca=active_pedca_of(cfg),
            alpha_schedule=_cfg_get(cfg, "alpha_schedule"),
            **_placeholder_kwargs(cfg),
        )
    from pedca_sim.agent.menu_dqn import MenuDQNPolicy

    return MenuDQNPolicy(
        ActionMenu.from_dict(cfg["menu"]),
        hidden=pol["hidden"],
        lr=pol["lr"],
        gamma=pol["gamma"],
        batch_size=pol["batch_size"],
        buffer_size=pol["buffer_size"],
        target_sync=pol["target_sync"],
        train_steps=cfg["dqn_steps"],
        huber_delta=huber_delta_of(cfg),
        q_init=pol["q_init"],
        epsilon=cfg["epsilon"]["start"],
        use_active_sta=cfg["use_active_sta"],
        seed=init_seed,
        feature_set=_cfg_get(cfg, "feature_set"),
        active_pedca=active_pedca_of(cfg),
        **_placeholder_kwargs(cfg),
    )


def checkpoint_path(out: Path, algo: str, round_number: int) -> Path:
    return out / CHECKPOINT_DIR / f"round_{round_number:03d}{_ext(algo)}"


# ======================================================================
# 계획·시나리오·워커 실행 (작업 묶음 2 — s3train·외부 인터프리터 워커)
# ======================================================================
def plan_round(cfg: dict, round_number: int) -> list[EpisodeTask]:
    """라운드 계획 — s1s2는 작업 5의 `round_plan`, s3train은 결정 79의 `round_plan_s3`."""
    if _cfg_get(cfg, "scenario") == "s3train":
        pairs = [tuple(p) for p in cfg["s3train"]["pairs"]]
        return round_plan_s3(cfg["seed"], round_number, cfg["episodes_per_round"], pairs)
    return round_plan(cfg["seed"], round_number, cfg["episodes_per_round"], cfg["stas"], cfg["s2_fraction"])


def traffic_of(cfg: dict) -> str:
    """설정 → 학습 VO 트래픽(결정 112). s3train 설정 절의 `traffic`(없으면 16000 B — 이 선택지 이전 설정 포함). s1s2는 언제나 16000 B 쪽."""
    if _cfg_get(cfg, "scenario") != "s3train":
        return DEFAULT_TRAFFIC
    return s3tr.training_traffic_of_config(cfg)


def traffic_text(cfg: dict) -> str:
    """로그·표의 학습 VO 트래픽 문구 — 16000 B는 지금까지의 문구 그대로."""
    return "3GPP TR 38.838 Model 1(결정 112)" if traffic_of(cfg) == s3tr.TRAFFIC_TR38838M1 else "16000 B 펼쳐 넣기"


def scenario_params(task: EpisodeTask, cfg: dict) -> dict:
    """과제 → 시나리오 설명 dict (`menu_rl_tick.scenario_from_params`가 `ScenarioSpec`으로 — 마스터와 워커가 같은 함수).

    `--tick-accel`이면 끝에 `tick_accel: true`를 싣는다(결정 164 플래그 셋 — `menu_rl_tick`). 끄면 키가 없어 작업 JSON이 이 선택지 전과 같다.
    """
    params = _scenario_params(task, cfg)
    if tick_accel_of(cfg):
        params[mtick.TICK_ACCEL_KEY] = True
    return params


def _scenario_params(task: EpisodeTask, cfg: dict) -> dict:
    from dataclasses import asdict as _asdict

    episode_us, phase_us, window_us = lengths(cfg)
    env = s3t.env_options_dict(env_options_of(cfg))
    # 결정 112: 3GPP 학습이면 `traffic` 키를 싣는다(워커가 `menu_rl_s3train_tr`의 빌더로). 16000 B(기본)는 키를 싣지 않는다 — 작업 JSON이 그대로.
    tr = {"traffic": s3tr.TRAFFIC_TR38838M1} if traffic_of(cfg) == s3tr.TRAFFIC_TR38838M1 else {}
    if task.kind == "S3T":
        a, b = task.compositions
        return dict(kind="S3T", a=a, b=b, warmup_us=cfg["s3train"]["warmup_us"], phase_us=cfg["s3train"]["phase_us"],
                    window_us=window_us, env_options=env, **tr)
    if task.kind == "S3V":
        v = cfg["validation"]
        if v.get("traffic", s3tr.TRAFFIC_SPREAD16000) != traffic_of(cfg):
            raise ValueError(f"검증 절의 트래픽 {v.get('traffic')!r} ≠ 학습 트래픽 {traffic_of(cfg)!r} (결정 112 — 섞지 않는다)")
        return dict(kind="S3V", name=task.compositions[0], episode_us=v["episode_us"], warmup_us=cfg["s3train"]["warmup_us"],
                    window_us=window_us, env_options=env, **tr)
    data = _asdict(task)
    return dict(kind=task.kind, task=data, episode_us=episode_us, phase_us=phase_us, window_us=window_us, env_options=env)


class EpisodeRunner:
    """에피소드 실행기 — 이 프로세스(`workers` 1), 프로세스 풀(spawn, 이 인터프리터), 또는 외부 인터프리터 워커(`--worker-python`).

    외부 워커는 언제나 순수 Python 경로(`collect_episode(pure=True)` — DQN도 순수 순전파)이고, 결과는 작업 순서로 모은다.
    """

    def __init__(self, workers: int, worker_python: str | None = None) -> None:
        self.worker_python = worker_python
        self.pool = None
        self.external = None
        if worker_python:
            from pedca_sim.agent.menu_worker import ExternalWorkerPool

            self.external = ExternalWorkerPool(worker_python, workers, str(WORKER_SCRIPT), cwd=str(WORKER_SCRIPT.parent.parent))
        elif workers > 1:
            self.pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"))

    def run(self, tasks: Sequence[EpisodeTask], cfg: dict, snapshot: dict, epsilon: float, *, greedy: bool = False) -> list[dict]:
        if self.external is not None:
            from pedca_sim.agent.menu_pyforward import snapshot_to_json
            from pedca_sim.agent.menu_worker import job_json, result_from_json

            snap = snapshot_to_json(snapshot)
            lines = [job_json(i, t, scenario_params(t, cfg), snap, epsilon, greedy=greedy) for i, t in enumerate(tasks)]
            return [result_from_json(r) for r in self.external.map(lines)]
        jobs = [(t, mtick.scenario_from_params(scenario_params(t, cfg)), snapshot, epsilon) for t in tasks]
        fn = functools.partial(collect_episode, greedy=greedy) if greedy else collect_episode
        # map은 입력 순서를 지킨다 — 완료 순서·프로세스 수와 무관하게 워커 번호 순.
        return list(self.pool.map(fn, jobs)) if self.pool else [fn(j) for j in jobs]

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown(wait=True, cancel_futures=True)
        if self.external is not None:
            self.external.close()


def action_compositions(res: dict, cfg: dict) -> list[str | None]:
    """전이마다 행동이 걸린 창의 조성 (S3T·S3V만, 그 밖은 None) — 결정 77 후속의 'VO12·BE12에서 BE 5 비율'용."""
    task = res["task"]
    if task.kind == "S3T":
        a, b = task.compositions
        return [s3t.composition_at(a, b, start, warmup_us=cfg["s3train"]["warmup_us"], phase_us=cfg["s3train"]["phase_us"])
                for start, _ in res["action_windows"]]
    if task.kind == "S3V":
        return [s3t.validation_composition_at(task.compositions[0], start, episode_us=cfg["validation"]["episode_us"])
                for start, _ in res["action_windows"]]
    return [None] * len(res["transitions"])


def be5_share(results: list[dict], cfg: dict, menu: ActionMenu, policy=None, composition: str = "vo12_be12") -> dict:
    """그 조성의 행동 창에서 BE 5 항목을 고른 비율 — 행동 정책(`be5`)과, `policy`를 주면 그 상태들에서의 greedy 선택(`greedy_be5`)."""
    be5 = {i for i, item in enumerate(menu.items) if item.be_aifsn == 5}
    n = hits = greedy_hits = 0
    for res in results:
        for t, comp in zip(res["transitions"], action_compositions(res, cfg)):
            if comp != composition:
                continue
            n += 1
            hits += t.action in be5
            if policy is not None:
                greedy_hits += policy.greedy_index(t.features) in be5
    return dict(n=n, be5=(hits / n) if n else float("nan"), greedy_be5=(greedy_hits / n) if n and policy else float("nan"))


def off_share(results: list[dict], cfg: dict, menu: ActionMenu, policy=None) -> dict:
    """끔 항목(결정 83)을 고른 비율 — 행동 정책 전체(`off`), `policy`를 주면 그 상태들에서 갱신 뒤 greedy가 끔을 고르는 비율(`greedy_off`),
    행동 창의 조성(일정표 — `action_compositions`, S3T·S3V만)별 행동 정책 비율(`by_composition`). 결정 83 비고: 켬·끔 선택 비율을 파라미터 조정과
    따로 보고한다. 조성이 없는 칸(S1·S2)이나 표본이 없는 조성은 NaN."""
    off = set(menu.off_indices)
    n = hits = greedy_hits = 0
    by = {c: [0, 0] for c in s3t.S3T_COMPOSITIONS}
    for res in results:
        for t, comp in zip(res["transitions"], action_compositions(res, cfg)):
            hit = t.action in off
            n += 1
            hits += hit
            if policy is not None:
                greedy_hits += policy.greedy_index(t.features) in off
            if comp in by:
                by[comp][0] += 1
                by[comp][1] += hit
    nan = float("nan")
    return dict(n=n, off=(hits / n) if n else nan,
                greedy_off=(greedy_hits / n) if n and policy is not None else nan,
                by_composition={c: (h / k) if k else nan for c, (k, h) in by.items()})


#: 조성 표기(로그·표) — `vo4_be12` → "VO4·BE12".
_COMP_TEXT = {"vo4_be12": "VO4·BE12", "vo12_be12": "VO12·BE12", "vo12_be0": "VO12·BE0"}


def off_text(share: dict) -> str:
    """끔 비율 한 줄(라운드 로그) — 전체, 조성별, greedy."""
    by = " · ".join(f"{_COMP_TEXT[c]} {v:.2f}" for c, v in share["by_composition"].items())
    greedy = "" if math.isnan(share["greedy_off"]) else f", greedy {share['greedy_off']:.2f}"
    return f"끔 {share['off']:.2f} ({by}{greedy})"


def learn(policy, cfg: dict, transitions: list[Transition], round_number: int) -> dict:
    """마스터 갱신 — TabularQ는 준 순서로 식 (14), DQN은 버퍼 + 경사 스텝(미니배치 난수는 (seed, r)에서)."""
    if cfg["algo"] == "tabq":
        stats = policy.learn_batch(transitions, sweeps=cfg["sweeps"])
        return {"td_abs_mean": stats["td_abs_mean"], "loss_mean": float("nan"),
                "states_visited": stats["states_visited"], "buffer": ""}
    import numpy as np

    rng = np.random.default_rng(derive_seed(cfg["seed"], "menu-rl-dqn-train", round_number))
    stats = policy.learn_batch(transitions, steps=cfg["dqn_steps"], rng=rng)
    return {"td_abs_mean": float("nan"), "loss_mean": stats["loss_mean"],
            "states_visited": "", "buffer": stats["buffer"]}


# ======================================================================
# 행 만들기
# ======================================================================
#: s3train에서 `curve.csv` 뒤에 붙는 열 (모듈 독스트링 "S3 학습 에피소드·PyPy 워커·검증 곡선").
CURVE_COLUMNS_S3T = ["n_vo12_be12", "be5_vo12_be12", "greedy_be5_vo12_be12", "b_mean", "learn_s", "validation_wall_s"]
#: 끔이 있는 메뉴(결정 83)에서 그 뒤에 붙는 열 — 행동 정책·greedy의 끔 비율, s3train이면 행동 창 조성별 끔 비율(모듈 독스트링 "작업 묶음 3").
CURVE_COLUMNS_OFF = ["off_share", "greedy_off_share"]
OFF_COMPOSITION_COLUMNS = [f"off_{c}" for c in s3t.S3T_COMPOSITIONS]


def curve_columns(menu: ActionMenu, scenario: str = "s1s2") -> list[str]:
    """`curve.csv` 열. 끔이 없는 메뉴는 작업 묶음 2와 같다(시범 1 재현·이어 달리기)."""
    return (
        ["round", "epsilon", "episodes", "transitions", "mean_reward", "mean_reward_s1", "mean_reward_s2",
         "explore_frac", "tie_frac"]
        + [f"act_{n}" for n in menu.names]
        + [f"greedy_{n}" for n in menu.names]
        + ["td_abs_mean", "loss_mean", "states_visited", "buffer", "rejections", "scenarios",
           "episode_wall_max_s", "round_wall_s", "elapsed_s"]
        + (CURVE_COLUMNS_S3T if scenario == "s3train" else [])
        + (CURVE_COLUMNS_OFF if menu.has_off else [])
        + (OFF_COMPOSITION_COLUMNS if menu.has_off and scenario == "s3train" else [])
    )


def _scenario_order(key: str) -> tuple:
    """곡선 `scenarios` 열의 순서 — S2, S1(STA 수 순), 그 밖(S3T 순서쌍)은 이름 순."""
    if key == "S2":
        return (0, 0, key)
    if key.startswith("S1-"):
        return (1, int(key.split("-")[1]), key)
    return (2, 0, key)


TRANSITION_COLUMNS = [
    "round", "worker", "scenario", "sim_seed", "step",
    "s_mean_us", "s_tail_us", "s_coll", "s_active",
    "action", "action_name", "reward",
    "s2_mean_us", "s2_tail_us", "s2_coll", "s2_active",
]

#: `--features v2`에서 `TRANSITION_COLUMNS` 뒤에 붙는 열 (s·s′의 활성 P-EDCA STA 수·DS-CTS 수).
TRANSITION_COLUMNS_V2_EXTRA = ["s_active_pedca", "s_ds", "s2_active_pedca", "s2_ds"]

#: `--features v3`의 열 — 특징 이름이 다르다(최악 VO STA p95, DS-CTS 수신 이벤트). `ObsFeaturesV3` 순서.
_V3_FEATURE_COLUMNS = (
    ("mean_latency_us", "mean_us"), ("worst_vo_p95_us", "worst_p95_us"), ("collision_rate", "coll"),
    ("num_active_sta", "active"), ("num_active_pedca", "active_pedca"), ("ds_cts_received_events", "ds_rx"),
)
TRANSITION_COLUMNS_V3 = (
    ["round", "worker", "scenario", "sim_seed", "step"]
    + [f"s_{c}" for _, c in _V3_FEATURE_COLUMNS]
    + ["action", "action_name", "reward"]
    + [f"s2_{c}" for _, c in _V3_FEATURE_COLUMNS]
)


#: s3train `transitions.csv`의 결정 67 대체 열 — 보상 창(s′)에서 큐 대기 시간으로 대체한 STA 수·폴백 STA 수·대체 값의 최댓값(us, 없으면 빈 칸).
#: 보고 전용(`menu_train.queue_age_imputation` — 작업 묶음 1 적대적 검증 2의 남긴 점 ②: 첫 시범에서 대체의 빈도·크기를 보고).
TRANSITION_COLUMNS_S3T_IMPUTED = ["imputed_sta", "fallback_sta", "imputed_max_us"]


def transition_columns(feature_set: str, scenario: str = "s1s2") -> list[str]:
    """특징 집합별 `transitions.csv` 열 — v1은 `TRANSITION_COLUMNS` 그대로, v3은 `TRANSITION_COLUMNS_V3`. s3train이면 행동 창의 조성과
    보상 창의 b, 보상 창의 결정 67 대체 요약(`TRANSITION_COLUMNS_S3T_IMPUTED`)이 붙는다."""
    extra = ["composition", "b"] + TRANSITION_COLUMNS_S3T_IMPUTED if scenario == "s3train" else []
    if feature_set == "v3":
        return list(TRANSITION_COLUMNS_V3) + extra
    return TRANSITION_COLUMNS + (TRANSITION_COLUMNS_V2_EXTRA if feature_set != "v1" else []) + extra


EPISODE_COLUMNS = [
    "round", "worker", "scenario", "kind", "num_sta", "sim_seed", "explore_seed", "epsilon",
    "decisions", "rejections", "transitions", "mean_reward", "explore", "tie", "wall_s",
    "fingerprint", "phase_worst_p95_us",
]


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def curve_row(
    round_number: int,
    epsilon: float,
    results: list[dict],
    policy,
    learn_stats: dict,
    round_wall_s: float,
    elapsed_s: float,
) -> dict:
    menu: ActionMenu = policy.menu
    all_t = [t for res in results for t in res["transitions"]]
    s1_r = [t.reward for res in results if res["task"].kind == "S1" for t in res["transitions"]]
    s2_r = [t.reward for res in results if res["task"].kind == "S2" for t in res["transitions"]]
    modes = [m for res in results for m in res["modes"]]
    acts = [0] * len(menu)
    for t in all_t:
        acts[t.action] += 1
    greedy = [0] * len(menu)
    for t in all_t:
        greedy[policy.greedy_index(t.features)] += 1
    counts: dict[str, int] = {}
    for res in results:
        counts[res["task"].scenario_key] = counts.get(res["task"].scenario_key, 0) + 1
    order = sorted(counts, key=_scenario_order)
    row = {
        "round": round_number,
        "epsilon": round(epsilon, 6),
        "episodes": len(results),
        "transitions": len(all_t),
        "mean_reward": _mean([t.reward for t in all_t]),
        "mean_reward_s1": _mean(s1_r),
        "mean_reward_s2": _mean(s2_r),
        "explore_frac": _mean([1.0 if m == "explore" else 0.0 for m in modes]),
        "tie_frac": _mean([1.0 if m == "greedy-tie" else 0.0 for m in modes]),
        **{f"act_{n}": acts[i] for i, n in enumerate(menu.names)},
        **{f"greedy_{n}": greedy[i] for i, n in enumerate(menu.names)},
        "td_abs_mean": learn_stats["td_abs_mean"],
        "loss_mean": learn_stats["loss_mean"],
        "states_visited": learn_stats["states_visited"],
        "buffer": learn_stats["buffer"],
        "rejections": sum(res["rejections"] for res in results),
        "scenarios": " ".join(f"{k}:{counts[k]}" for k in order),
        "episode_wall_max_s": max(res["wall_s"] for res in results),
        "round_wall_s": round_wall_s,
        "elapsed_s": elapsed_s,
    }
    return row


def transition_rows(res: dict, menu: ActionMenu, cfg: dict | None = None) -> list[dict]:
    task = res["task"]
    rows = []
    s3train = cfg is not None and _cfg_get(cfg, "scenario") == "s3train"
    comps = action_compositions(res, cfg) if s3train else None
    for step, t in enumerate(res["transitions"]):
        if hasattr(t.features, "worst_vo_p95_us"):  # v3 특징 (`ObsFeaturesV3`)
            row = {"round": task.round, "worker": task.worker, "scenario": res["scenario"],
                   "sim_seed": task.sim_seed, "step": step,
                   "action": t.action, "action_name": menu.name_of(t.action), "reward": t.reward}
            for field, col in _V3_FEATURE_COLUMNS:
                row[f"s_{col}"] = getattr(t.features, field)
                row[f"s2_{col}"] = getattr(t.next_features, field)
            if s3train:
                row["composition"] = comps[step]
                row["b"] = res["be_starvation"][step]
                n_imp, n_fb, imp_max = res["queue_age_imputed"][step]
                row.update(imputed_sta=n_imp, fallback_sta=n_fb, imputed_max_us=imp_max)
            rows.append(row)
            continue
        rows.append(
            {
                "round": task.round, "worker": task.worker, "scenario": res["scenario"],
                "sim_seed": task.sim_seed, "step": step,
                "s_mean_us": t.features.mean_latency_us, "s_tail_us": t.features.tail_latency_us,
                "s_coll": t.features.collision_rate, "s_active": t.features.num_active_sta,
                "action": t.action, "action_name": menu.name_of(t.action), "reward": t.reward,
                "s2_mean_us": t.next_features.mean_latency_us,
                "s2_tail_us": t.next_features.tail_latency_us,
                "s2_coll": t.next_features.collision_rate, "s2_active": t.next_features.num_active_sta,
            }
        )
        if hasattr(t.features, "num_active_pedca"):  # v2 특징 (`ObsFeaturesV2`)
            rows[-1].update(
                s_active_pedca=t.features.num_active_pedca, s_ds=t.features.ds_transmitted,
                s2_active_pedca=t.next_features.num_active_pedca, s2_ds=t.next_features.ds_transmitted,
            )
    return rows


def episode_row(res: dict, epsilon: float) -> dict:
    task = res["task"]
    rewards = [t.reward for t in res["transitions"]]
    return {
        "round": task.round, "worker": task.worker, "scenario": res["scenario"], "kind": task.kind,
        "num_sta": "" if task.num_sta is None else task.num_sta, "sim_seed": task.sim_seed,
        "explore_seed": task.explore_seed, "epsilon": round(epsilon, 6),
        "decisions": res["decisions"], "rejections": res["rejections"],
        "transitions": len(res["transitions"]), "mean_reward": _mean(rewards),
        "explore": sum(1 for m in res["modes"] if m == "explore"),
        "tie": sum(1 for m in res["modes"] if m == "greedy-tie"),
        "wall_s": round(res["wall_s"], 3), "fingerprint": res["fingerprint"],
        "phase_worst_p95_us": json.dumps(
            {k: (None if v is None or (isinstance(v, float) and math.isnan(v)) else v)
             for k, v in res["phase_worst_p95_us"].items()}
        ),
    }


def _csv_header(path: Path) -> list[str] | None:
    """CSV 파일의 머리줄(없거나 빈 파일이면 None)."""
    if not path.exists():
        return None
    with path.open(newline="", encoding="utf-8") as f:
        return next(csv.reader(f), None)


def _append_csv(path: Path, columns: Sequence[str], rows: Sequence[dict]) -> None:
    """행을 이어 쓴다. 기존 파일의 머리줄이 `columns`와 다르면 거부한다 — 이어 쓰면 열이 조용히 어긋난다(작업 묶음 2 적대적 검증 남긴 점 ⑤)."""
    header = _csv_header(path)
    if header is not None and header != list(columns):
        raise ValueError(
            f"{path.name}: 기존 머리줄의 열이 지금 열과 다르다(더한 열 {sorted(set(columns) - set(header))}, 빠진 열 "
            f"{sorted(set(header) - set(columns))}) — 이어 쓰면 열이 어긋난다"
        )
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        if header is None:
            writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _drop_partial_tail(path: Path) -> None:
    """끝이 줄바꿈으로 끝나지 않으면 마지막 줄바꿈 뒤(덧붙이는 중에 끊긴 반쯤 쓴 줄)를 잘라 낸다. 정상 파일은 건드리지 않는다.

    반쯤 쓴 줄은 칸 수가 맞아도 마지막 값이 잘렸을 수 있고, "12,…"가 "1"까지만 쓰이면 `round` 칸이 1로 읽힌다(분산 큐 독립 적대적 검증).
    """
    if not path.exists():
        return
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        path.write_bytes(data[: data.rfind(b"\n") + 1])


def _complete_row(row: dict) -> bool:
    """`DictReader` 행이 머리줄과 칸 수가 같고 `round`가 정수인가 — 모자란 칸은 값 None, 남는 칸은 키 None으로 온다."""
    if None in row or None in row.values():
        return False
    try:
        int(row["round"])
    except (KeyError, ValueError):
        return False
    return True


def _truncate_csv(path: Path, columns: Sequence[str], keep_round: int) -> None:
    """`round` ≤ keep_round인 행만 남긴다 (`--resume` — 끊긴 라운드의 반쯤 쓴 행 제거). 끝의 반쯤 쓴 줄과 칸 수가 맞지 않는 행은 버린다."""
    _drop_partial_tail(path)
    rows = [r for r in _read_csv(path) if _complete_row(r) and int(r["round"]) <= keep_round]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


# ======================================================================
# 학습 곡선 표 (마크다운)
# ======================================================================
def curve_table(rows: Sequence[dict], menu: ActionMenu) -> list[str]:
    """라운드·평균 보상·ε·행동 분포(%)·greedy 분포(%)."""
    names = list(menu.names)
    lines = [
        "| 라운드 | ε | 전이 | 평균 보상 | S1 | S2 | 탐색 | " + " | ".join(names)
        + " | greedy 최빈 | 벽시계 s |",
        "|---:|---:|---:|---:|---:|---:|---:|" + "---:|" * len(names) + "---|---:|",
    ]
    for row in rows:
        n = int(row["transitions"]) or 1
        acts = [int(row[f"act_{x}"]) for x in names]
        greedy = [int(row[f"greedy_{x}"]) for x in names]
        top = sorted(range(len(names)), key=lambda i: (-greedy[i], i))[:2]
        gtxt = ", ".join(f"{names[i]} {100 * greedy[i] / n:.0f}%" for i in top if greedy[i])
        lines.append(
            f"| {row['round']} | {float(row['epsilon']):.3f} | {row['transitions']} | "
            f"{float(row['mean_reward']):.3f} | {float(row['mean_reward_s1']):.3f} | "
            f"{float(row['mean_reward_s2']):.3f} | {float(row['explore_frac']):.2f} | "
            + " | ".join(f"{100 * a / n:.0f}" for a in acts)
            + f" | {gtxt} | {float(row['round_wall_s']):.0f} |"
        )
    return lines


def _options_text(cfg: dict) -> str:
    """로그·표의 2026-11-26 학습 선택지 문구 — 기본값이면 빈 문자열(지금까지의 문구 그대로)."""
    kappa = huber_delta_of(cfg)
    return ((f" · DQN Huber κ {kappa:g}" if kappa is not None and kappa != DQN_HUBER_DELTA_DEFAULT else "")
            + (" · 틱 가속(결정 164 플래그 셋)" if tick_accel_of(cfg) else ""))


def write_curve_md(out: Path, menu: ActionMenu, cfg: dict) -> str:
    rows = _read_csv(out / CURVE_CSV)
    text = "\n".join(
        [
            f"# 메뉴 RL 학습 곡선 — {cfg['algo']} (표만, 판정 없음)",
            "",
            f"- 생성: {datetime.now():%Y-%m-%d %H:%M} · `experiments/train_menu_rl.py` · seed {cfg['seed']} · "
            + (f"라운드당 에피소드 {cfg['episodes_per_round']} (S2 비율 {cfg['s2_fraction']}, S1 STA {cfg['stas']})"
               if _cfg_get(cfg, "scenario") == "s1s2" else
               f"라운드당 에피소드 {cfg['episodes_per_round']} — s3train(결정 79: warm-up {cfg['s3train']['warmup_us'] / 1e6:g} s + "
               f"A {cfg['s3train']['phase_us'] / 1e6:g} s + B {cfg['s3train']['phase_us'] / 1e6:g} s, {traffic_text(cfg)}, Q 초기값 "
               f"{cfg['policy']['q_init']:g}, 워커 {cfg.get('worker_python') or 'CPython'})"),
            f"- ε 스케줄: {cfg['epsilon']['start']} × {cfg['epsilon']['decay']}^(r−1), 하한 {cfg['epsilon']['minimum']} · "
            f"보상 {_cfg_get(cfg, 'reward')} · 메뉴 {_cfg_get(cfg, 'menu_name')} "
            f"{' '.join(f'{it.name}={it.label}' for it in menu.items)} · "
            f"관측 특징 {_cfg_get(cfg, 'feature_set')} · 결정 {cfg['window_ms']:g} ms · 관측 창 "
            f"{_cfg_get(cfg, 'obs_window_ms') or cfg['window_ms']:g} ms"
            + (" · 최악 STA p95 결측 = 큐 대기 시간(결정 67)" if _cfg_get(cfg, "worst_p95_queue_age") else "")
            + (" · 활성 P-EDCA = P-EDCA 지원 기준(결정 83 ②)" if _cfg_get(cfg, "active_pedca_capable") else "")
            + (f" · TabularQ α = max(1/n, {cfg['policy'].get('alpha')})(결정 87)"
               if _cfg_get(cfg, "alpha_schedule") == "visit" else "")
            + _options_text(cfg),
            "- 평균 보상 = 그 라운드 전이의 env 보상 평균(행동 정책 = ε-greedy, S1·S2 섞임 — 시나리오 구성이 라운드마다"
            " 달라 잡음이 있다). 행동 열 = 그 라운드에 실제로 고른 비율(%). greedy 최빈 = 갱신 뒤 평가 모드가 그 라운드의"
            " 관측 상태들에서 고르는 항목(상위 2).",
            "",
            *curve_table(rows, menu),
            "",
        ]
    )
    (out / CURVE_MD).write_text(text, encoding="utf-8")
    return text


# ======================================================================
# 설정
# ======================================================================
def _git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True,
            cwd=Path(__file__).resolve().parent.parent,
        ).stdout.strip()
    except Exception:  # git이 없거나 저장소 밖
        return ""


def build_config(args: argparse.Namespace) -> dict:
    """CLI 인자 → 실행 설정 dict (config.json). 재현에 필요한 것을 전부 싣는다."""
    policy: dict = {"gamma": args.gamma, "q_init": args.q_init}
    if args.algo == "tabq":
        policy.update(alpha=args.alpha)
    else:
        policy.update(
            hidden=list(args.dqn_hidden), lr=args.dqn_lr, batch_size=args.dqn_batch,
            buffer_size=args.dqn_buffer, target_sync=args.dqn_target_sync,
        )
    menu = menu_by_name(args.menu)
    obs_v3 = args.features == "v3"
    env_options = EnvOptions(
        obs_window_us=None if args.obs_window_ms is None else int(round(args.obs_window_ms * 1e3)),
        obs_v3=obs_v3,
        reward=args.reward,
        worst_p95_queue_age=args.worst_p95_queue_age,
        active_pedca_capable=args.active_pedca == "capable",
    )
    return {
        "algo": args.algo,
        "seed": args.seed,
        "rounds_requested": args.rounds,
        "episodes_per_round": args.episodes,
        "workers": args.workers,
        "stas": list(args.stas),
        "s2_fraction": args.s2_fraction,
        "s2_stas": list(S2_STAS),
        "episode_s": args.episode_s,
        "phase_s": args.phase_s,
        "window_ms": args.window_ms,
        "obs_window_ms": args.obs_window_ms,
        "warmup_windows": warmup_windows_for(int(round(args.window_ms * 1e3)), env_options),
        "vo_msdu_bytes": VO_MSDU_BYTES,
        "sim_seed_base": SIM_SEED_BASE,
        "epsilon": {"start": args.eps_start, "decay": args.eps_decay, "minimum": args.eps_min},
        "policy": policy,
        "sweeps": args.sweeps if args.algo == "tabq" else None,
        "dqn_steps": args.dqn_steps if args.algo == "dqn" else None,
        # v3은 활성 STA 수가 정의상 좌표(결정 34) — 기록도 True로 남긴다.
        "use_active_sta": args.active_sta or obs_v3,
        "feature_set": args.features,
        "obs_v3": obs_v3,
        "allow_placeholder_constants": args.allow_placeholder_constants,
        "menu_name": args.menu,
        "menu": menu.to_dict(),
        "reward": args.reward,
        "reward_weights": asdict(reward_weights(args.reward)),
        "worst_p95_queue_age": args.worst_p95_queue_age,
        "active_pedca_capable": args.active_pedca == "capable",
        # 결정 87 — TabularQ의 학습률 일정(DQN은 언제나 "const": Adam 학습률, `resolve_alpha_schedule`이 visit을 거부).
        "alpha_schedule": args.alpha_schedule,
        "scenario": args.scenario,
        "s3train": s3train_config(args) if args.scenario == "s3train" else None,
        "validation": validation_config(args) if args.scenario == "s3train" and args.validate_every else None,
        # 2026-11-26 학습 선택지 — 기본값이면 키를 싣지 않는다(기본 설정의 config.json이 이 선택지 전과 바이트 단위로 같다; 없음 = 기본).
        **({"huber_delta": args.huber_delta}
           if args.algo == "dqn" and args.huber_delta != DQN_HUBER_DELTA_DEFAULT else {}),
        **({"tick_accel": True} if args.tick_accel else {}),
        "worker_python": args.worker_python,
        "git_head": _git_head(),
    }


def s3train_config(args: argparse.Namespace) -> dict:
    """s3train의 고정 설정(결정 79) — `config.json`에 남고 `--resume`이 비교한다. 3GPP 학습(결정 112)이면 트래픽 표시를 바꾼 판
    (`menu_rl_s3train_tr.s3train_config_tr` — `vo_msdu_bytes`·`arrival` 대신 `traffic`·`arrival = "burst"`·`traffic_params`)."""
    base = dict(
        pairs=[list(p) for p in s3t.S3T_PAIRS],
        warmup_us=s3t.WARMUP_US,
        phase_us=_us(args.s3_phase_s),
        sim_seed_base=S3T_SIM_SEED_BASE,
        vo_msdu_bytes=s3t.VO_MSDU_BYTES,
        arrival="spread",
        be_txop_us=[1500, 5000],
    )
    return s3tr.s3train_config_tr(base) if args.traffic == s3tr.TRAFFIC_TR38838M1 else base


def validation_config(args: argparse.Namespace) -> dict:
    """검증(보고 전용, 결정 80) 설정. 3GPP 학습(결정 112)이면 `traffic`을 더한다(16000 B는 키 없음 — 지금까지와 같다)."""
    out = dict(every=args.validate_every, seeds=list(args.validate_seeds), scenarios=list(s3t.VALIDATION_SCENARIOS),
               episode_us=_us(args.validate_episode_s))
    if args.traffic == s3tr.TRAFFIC_TR38838M1:
        out["traffic"] = s3tr.TRAFFIC_TR38838M1
    return out


def _us(seconds: float) -> int:
    return int(round(seconds * 1e6))


def lengths(cfg: dict) -> tuple[int, int, int]:
    """(S1 에피소드 us, S2 구간 us, 창 us)."""
    return _us(cfg["episode_s"]), _us(cfg["phase_s"]), int(round(cfg["window_ms"] * 1e3))


def s3train_episode_us(cfg: dict) -> int:
    """s3train 학습 에피소드 길이 = warm-up + 2 × 구간 (결정 79: 8 s)."""
    return cfg["s3train"]["warmup_us"] + 2 * cfg["s3train"]["phase_us"]


# ======================================================================
# 예상 시간·dry-run
# ======================================================================
def _interp_key(cfg: dict) -> str:
    python = cfg.get("worker_python") or sys.executable
    return "pypy" if "pypy" in Path(python).name.lower() else "cpython"


def cost_ratio(cfg: dict) -> float:
    """3GPP 학습(결정 112)의 16000 B 대비 벽시계 비 — 예상에는 상한 0.8(`menu_rl_s3train_tr.COST_RATIO`), 16000 B는 1."""
    return s3tr.COST_RATIO[1] if traffic_of(cfg) == s3tr.TRAFFIC_TR38838M1 else 1.0


def episode_cost_s(task: EpisodeTask, cfg: dict) -> float:
    if task.kind == "S3T":
        return S3T_COST_S_PER_SIM_S[_interp_key(cfg)] * s3train_episode_us(cfg) / 1e6 * cost_ratio(cfg)
    if task.kind == "S1":
        return (_COST_A_S + _COST_B_S * task.num_sta) * cfg["episode_s"]
    return sum((_COST_A_S + _COST_B_S * n) * cfg["phase_s"] for n in S2_STAS)


def round_cost_s(tasks: Sequence[EpisodeTask], cfg: dict, workers: int) -> float:
    """라운드 하나 ≈ max(가장 긴 에피소드, 총합 / 프로세스 수)."""
    costs = [episode_cost_s(t, cfg) for t in tasks]
    return max(max(costs), sum(costs) / max(1, workers))


def dry_run_text(cfg: dict, rounds: Sequence[int], workers: int, out: Path) -> str:
    sched = EpsilonSchedule(**cfg["epsilon"])
    menu = ActionMenu.from_dict(cfg["menu"])
    obs_ms = _cfg_get(cfg, "obs_window_ms")
    s3train = _cfg_get(cfg, "scenario") == "s3train"
    lines = [
        f"dry-run — {cfg['algo']} 라운드 {rounds[0]}..{rounds[-1]} ({len(rounds)}개), 라운드당 에피소드 "
        + (f"{cfg['episodes_per_round']} (s3train)" if s3train else
           f"{cfg['episodes_per_round']} (S2 비율 {cfg['s2_fraction']}, S1 STA {cfg['stas']})")
        + f", workers {workers}, seed {cfg['seed']}",
        ("  " if s3train else f"  S1 {cfg['episode_s']:g} s · S2 {'→'.join(str(n) for n in S2_STAS)} × {cfg['phase_s']:g} s · ")
        + f"창 {cfg['window_ms']:g} ms · 관측 창 {obs_ms or cfg['window_ms']:g} ms · warm-up {cfg['warmup_windows']}창 · "
        + (f"VO {s3t.VO_MSDU_BYTES if s3train else VO_MSDU_BYTES} B" if traffic_of(cfg) == DEFAULT_TRAFFIC else
           f"VO {s3tr.TRAFFIC_TR38838M1}") + f" · 보상 {_cfg_get(cfg, 'reward')}"
        + (" · 최악 STA p95 결측 = 큐 대기 시간(결정 67)" if _cfg_get(cfg, "worst_p95_queue_age") else ""),
        f"  메뉴 {_cfg_get(cfg, 'menu_name')} K={len(menu)}: " + " ".join(f"{it.name}={it.label}" for it in menu.items),
        f"  정책 {cfg['policy']} · use_active_sta {cfg['use_active_sta']} · 관측 특징 {_cfg_get(cfg, 'feature_set')} · "
        f"활성 P-EDCA {active_pedca_of(cfg)}"
        + (" (자리표시자 상수 — 배선 점검용)" if _cfg_get(cfg, "allow_placeholder_constants") else "")
        + (" · α 일정 visit = max(1/n, α)(결정 87)" if _cfg_get(cfg, "alpha_schedule") == "visit" else "")
        + _options_text(cfg),
    ]
    total = 0.0
    if _cfg_get(cfg, "scenario") == "s3train":
        st = cfg["s3train"]
        lines.append(f"  시나리오 s3train(결정 79): warm-up {st['warmup_us'] / 1e6:g} s + A {st['phase_us'] / 1e6:g} s + B "
                     f"{st['phase_us'] / 1e6:g} s, {traffic_text(cfg)}, 순서쌍 {len(st['pairs'])}개, seed 기준 {st['sim_seed_base']:,}, "
                     f"워커 {cfg.get('worker_python') or sys.executable}")
        val = cfg.get("validation")
        if val:
            lines.append(f"  검증(보고 전용): {val['every']}라운드마다 {'·'.join(val['scenarios'])} × seed {val['seeds']} "
                         f"({val['episode_us'] / 1e6:g} s, greedy)")
    total_val = 0.0
    for r in rounds:
        tasks = plan_round(cfg, r)
        cost = round_cost_s(tasks, cfg, workers)
        val = cfg.get("validation")
        if val and (r % val["every"] == 0 or r == rounds[-1]):
            n = len(val["seeds"]) * len(val["scenarios"])
            vcost = S3T_COST_S_PER_SIM_S[_interp_key(cfg)] * val["episode_us"] / 1e6 * cost_ratio(cfg)
            vcost = max(vcost, vcost * n / max(1, workers))
            total_val += vcost
        total += cost
        if r <= rounds[0] + 2 or r == rounds[-1]:
            plan = " ".join(t.scenario_key for t in tasks)
            lines.append(f"  라운드 {r:3d}: ε={sched(r):.3f}  [{plan}]  ≈ {cost / 60:.1f}분")
        elif r == rounds[0] + 3:
            lines.append("  ...")
    if _cfg_get(cfg, "scenario") == "s3train":
        lines.append(f"  예상 벽시계 ≈ {total / 60:.0f}분 + 검증 {total_val / 60:.0f}분 (작업 묶음 2 측정 모형 "
                     f"{S3T_COST_S_PER_SIM_S[_interp_key(cfg)]:g} s/시뮬레이션 s"
                     + (f" × 3GPP 비 상한 {s3tr.COST_RATIO[1]:g}(0.6–0.8, 결정 112 — 하한이면 × {s3tr.COST_RATIO[0] / s3tr.COST_RATIO[1]:.2f})"
                        if traffic_of(cfg) == s3tr.TRAFFIC_TR38838M1 else "")
                     + " — 실측은 부하에 따라 다르다)")
    else:
        lines.append(
            f"  예상 벽시계 ≈ {total / 60:.0f}분 (12개 동시 실행 기준 모형 — 실측은 부하에 따라 다르다)"
        )
    lines.append(f"  결과 디렉터리: {out} (dry-run은 아무것도 쓰지 않는다)")
    return "\n".join(lines)


# ======================================================================
# 학습 루프
# ======================================================================
def _check_resume(cfg: dict, saved: dict) -> None:
    diff = [k for k in RESUME_KEYS if _resume_value(cfg, k) != _resume_value(saved, k)]
    if diff:
        raise ValueError(
            "--resume: 저장된 설정과 다른 키가 있다 — " + ", ".join(
                f"{k}: {_resume_value(saved, k)!r} → {_resume_value(cfg, k)!r}" for k in diff
            )
        )


def train(cfg: dict, out: Path, *, resume: bool = False, overwrite: bool = False,
          log: Callable[[str], None] = print) -> dict:
    """라운드식 학습 실행. 마지막 라운드의 곡선 행과 정책을 돌려준다(`{"policy":..., "rows": [...]}`)."""
    out = Path(out)
    algo = cfg["algo"]
    start_round = 1
    if resume:
        saved = json.loads((out / CONFIG_JSON).read_text(encoding="utf-8"))
        _check_resume(cfg, saved)
        # 곡선 끝의 반쯤 쓴 줄(라운드 완료 표시를 쓰다 끊김)은 완료가 아니다 — 남기면 그 앞부분이 라운드 번호로 읽히고 다음 행이 그 뒤에 붙는다.
        _drop_partial_tail(out / CURVE_CSV)
        done = [r for r in _read_csv(out / CURVE_CSV) if _complete_row(r)]
        last = int(done[-1]["round"]) if done else 0
        if last:
            # 체크포인트의 특징 집합이 설정과 다르면 거부한다(load_menu_policy가 ValueError).
            policy = load_menu_policy(checkpoint_path(out, algo, last), feature_set=_cfg_get(saved, "feature_set"))
            # 활성 P-EDCA 기준(결정 83 ②)이 설정과 다른 체크포인트도 거부한다 — 다른 기준의 관측으로 이어 배우면 끔 상태가 다른 칸으로 간다.
            if policy.active_pedca != active_pedca_of(saved):
                raise ValueError(
                    f"--resume: 체크포인트 {checkpoint_path(out, algo, last).name}의 활성 P-EDCA 기준 {policy.active_pedca!r} ≠ "
                    f"설정 {active_pedca_of(saved)!r} (결정 83 ②)"
                )
            # 학습률 일정(결정 87)도 — 설정은 같아도 체크포인트가 다른 일정으로 배운 것이면 n의 뜻이 다르다(DQN은 언제나 "const").
            if getattr(policy, "alpha_schedule", "const") != _cfg_get(saved, "alpha_schedule"):
                raise ValueError(
                    f"--resume: 체크포인트 {checkpoint_path(out, algo, last).name}의 학습률 일정 "
                    f"{getattr(policy, 'alpha_schedule', 'const')!r} ≠ 설정 {_cfg_get(saved, 'alpha_schedule')!r} (결정 87)"
                )
            # DQN Huber κ도 — 체크포인트(`config.huber_delta`)가 설정과 다른 κ로 배운 것이면 이어 달린 라운드의 손실이 달라진다.
            if algo == "dqn" and float(policy.huber_delta) != huber_delta_of(saved):
                raise ValueError(
                    f"--resume: 체크포인트 {checkpoint_path(out, algo, last).name}의 Huber κ {policy.huber_delta!r} ≠ "
                    f"설정 {huber_delta_of(saved)!r}"
                )
        else:
            policy = make_policy(cfg)
        # curve.csv는 이어 달리기가 다시 쓰지 않는다 — 머리줄이 지금 열과 다르면 라운드를 돌리기 전에 거부한다(남긴 점 ⑤).
        header = _csv_header(out / CURVE_CSV)
        expected = curve_columns(policy.menu, _cfg_get(saved, "scenario"))
        if header is not None and header != expected:
            raise ValueError(
                f"--resume: {CURVE_CSV}의 열이 지금 코드의 열과 다르다(더한 열 {sorted(set(expected) - set(header))}, 빠진 열 "
                f"{sorted(set(header) - set(expected))}) — 이어 달리면 열이 어긋난다. 새 --out으로 다시 시작할 것"
            )
        transition_cols = transition_columns(_cfg_get(saved, "feature_set"), _cfg_get(saved, "scenario"))
        for name, cols in ((TRANSITIONS_CSV, transition_cols), (EPISODES_CSV, EPISODE_COLUMNS),
                           (VALIDATION_CSV, validation_columns(policy.menu))):
            if (out / name).exists():
                _truncate_csv(out / name, cols, last)
        start_round = last + 1
        # 이어 달린 라운드를 돌린 코드의 커밋을 남긴다 — `git_head`는 처음 시작한 커밋 그대로라, 이것이 없으면
        # config.json만으로는 라운드 last+1.. 이 어느 코드로 돌았는지 알 수 없다(재현성 기록).
        resumes = list(saved.get("resumes", [])) + [{"from_round": start_round, "git_head": _git_head(),
                                                     "worker_python": cfg.get("worker_python")}]
        cfg = {**saved, "rounds_requested": cfg["rounds_requested"], "workers": cfg["workers"],
               "worker_python": cfg.get("worker_python"), "validation": cfg.get("validation", saved.get("validation")),
               "resumes": resumes}
        (out / CONFIG_JSON).write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    else:
        if out.exists() and any(out.iterdir()):
            if not overwrite:
                raise FileExistsError(f"{out} 에 이전 결과가 있다 — --overwrite 또는 --resume")
            for name in (CONFIG_JSON, CURVE_CSV, CURVE_MD, TRANSITIONS_CSV, EPISODES_CSV, VALIDATION_CSV, VALIDATION_MD):
                (out / name).unlink(missing_ok=True)
            shutil.rmtree(out / CHECKPOINT_DIR, ignore_errors=True)
            for path in out.glob("final.*"):
                path.unlink()
        out.mkdir(parents=True, exist_ok=True)
        (out / CONFIG_JSON).write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        policy = make_policy(cfg)
    (out / CHECKPOINT_DIR).mkdir(parents=True, exist_ok=True)

    rounds = cfg["rounds_requested"]
    workers = cfg["workers"]
    scenario = _cfg_get(cfg, "scenario")
    transition_cols = transition_columns(_cfg_get(cfg, "feature_set"), scenario)
    sched = EpsilonSchedule(**cfg["epsilon"])
    columns = curve_columns(policy.menu, scenario)
    validation = cfg.get("validation")
    started = time.time()
    rows: list[dict] = []
    log(
        f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 시작 — {algo} 라운드 {start_round}..{rounds}, 라운드당 에피소드 "
        f"{cfg['episodes_per_round']}, workers {workers}"
        + (f" ({cfg['worker_python']} 워커)" if cfg.get("worker_python") else "") + f", 시나리오 {scenario}"
        + (f" · 트래픽 {traffic_of(cfg)}(결정 112)" if traffic_of(cfg) != DEFAULT_TRAFFIC else "")
        + _options_text(cfg) + f", 결과 {out}"
    )
    runner = EpisodeRunner(workers, cfg.get("worker_python"))
    try:
        for r in range(start_round, rounds + 1):
            t0 = time.time()
            eps = sched(r)
            tasks = plan_round(cfg, r)
            results = runner.run(tasks, cfg, policy.snapshot(), eps)
            transitions = [t for res in results for t in res["transitions"]]
            t_learn = time.time()
            stats = learn(policy, cfg, transitions, r)
            learn_s = time.time() - t_learn
            policy.epsilon = eps  # 체크포인트에 이 라운드의 ε를 남긴다
            policy.save(checkpoint_path(out, algo, r))
            round_wall = time.time() - t0
            val_rows: list[dict] = []
            val_wall = 0.0
            if validation and (r % validation["every"] == 0 or r == rounds):
                t_val = time.time()
                val_results = runner.run(validation_tasks(cfg, r), cfg, policy.snapshot(), 0.0, greedy=True)
                val_wall = time.time() - t_val
                val_rows = [validation_row(res, cfg, policy.menu) for res in val_results]
            _append_csv(out / TRANSITIONS_CSV, transition_cols,
                        [row for res in results for row in transition_rows(res, policy.menu, cfg)])
            _append_csv(out / EPISODES_CSV, EPISODE_COLUMNS, [episode_row(res, eps) for res in results])
            if val_rows:
                _append_csv(out / VALIDATION_CSV, validation_columns(policy.menu), val_rows)
            row = curve_row(r, eps, results, policy, stats, round_wall, time.time() - started)
            if scenario == "s3train":
                share = be5_share(results, cfg, policy.menu, policy)
                bs = [b for res in results for b in res["be_starvation"] if b is not None]
                row.update(n_vo12_be12=share["n"], be5_vo12_be12=share["be5"], greedy_be5_vo12_be12=share["greedy_be5"],
                           b_mean=_mean(bs), learn_s=round(learn_s, 3), validation_wall_s=round(val_wall, 1))
            off = off_share(results, cfg, policy.menu, policy) if policy.menu.has_off else None
            if off is not None:
                row.update(off_share=off["off"], greedy_off_share=off["greedy_off"])
                if scenario == "s3train":
                    row.update({f"off_{c}": v for c, v in off["by_composition"].items()})
            _append_csv(out / CURVE_CSV, columns, [row])  # 마지막에 쓴다 — 라운드 완료 표시
            rows.append(row)
            acts = " ".join(f"{n}:{row[f'act_{n}']}" for n in policy.menu.names)
            extra = ""
            if scenario == "s3train":
                imp = imputation_summary(results)
                imp_max = "" if imp["imputed_max_us"] is None else f", 최대 {imp['imputed_max_us'] / 1e3:.1f} ms"
                extra = (f" | VO12·BE12 BE5 {row['be5_vo12_be12']:.2f} (greedy {row['greedy_be5_vo12_be12']:.2f}), b {row['b_mean']:.2f}, "
                         f"결정 67 대체 {imp['imputed_windows']}/{len(transitions)}창{imp_max}, 학습자 {learn_s:.1f} s")
                if off is not None:
                    extra += f" | {off_text(off)}"
                if val_rows:
                    extra += f" | 검증 {validation_text(val_rows)} ({val_wall:.0f} s)"
            if off is not None and scenario != "s3train":
                extra += f" | 끔 {off['off']:.2f} (greedy {off['greedy_off']:.2f})"
            log(
                f"[{datetime.now():%H:%M:%S}] 라운드 {r}/{rounds} ε={eps:.3f} [{row['scenarios']}] "
                f"전이 {row['transitions']} 평균 보상 {row['mean_reward']:.4f} (S1 {row['mean_reward_s1']:.4f}, "
                f"S2 {row['mean_reward_s2']:.4f}) 탐색 {row['explore_frac']:.2f} 거부 {row['rejections']} | {acts} | "
                f"{row['round_wall_s']:.0f} s (최장 에피소드 {row['episode_wall_max_s']:.0f} s){extra}"
            )
    finally:
        runner.close()

    final = out / f"final{_ext(algo)}"
    last_round = int(_read_csv(out / CURVE_CSV)[-1]["round"])
    shutil.copyfile(checkpoint_path(out, algo, last_round), final)
    text = write_curve_md(out, policy.menu, cfg)
    if (out / VALIDATION_CSV).exists():
        write_validation_md(out, cfg)
    log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 끝 — 라운드 {last_round}, 벽시계 {(time.time() - started) / 60:.1f}분, "
        f"최종 체크포인트 {final}")
    return {"policy": policy, "rows": rows, "curve_md": text, "final": final}


# ======================================================================
# 검증 곡선 (s3train, 보고 전용 — 결정 80)
# ======================================================================
VALIDATION_COLUMNS = [
    "round", "scenario", "seed", "decisions", "mean_reward", "b_mean", "phase1_worst_p95_us", "phase2_worst_p95_us",
    "phase3_worst_p95_us", "n_vo12_be12", "be5_vo12_be12", "unseen", "fingerprint", "wall_s",
    "imputed_windows", "imputed_max_us",
]
#: 끔이 있는 메뉴(결정 83)의 `validation.csv` 뒤 열 — greedy 정책의 끔 비율, 행동 창 조성별 끔 비율.
VALIDATION_COLUMNS_OFF = ["off_share"] + OFF_COMPOSITION_COLUMNS


def validation_columns(menu: ActionMenu) -> list[str]:
    """`validation.csv` 열 — 끔이 없는 메뉴는 작업 묶음 2와 같다."""
    return VALIDATION_COLUMNS + (VALIDATION_COLUMNS_OFF if menu.has_off else [])


def validation_tasks(cfg: dict, round_number: int) -> list[EpisodeTask]:
    """검증 에피소드 — S3a·S3b × 검증 seed. `compositions`에 시나리오 이름을 싣는다(`scenario_params`가 읽는다)."""
    v = cfg["validation"]
    tasks = []
    for name in v["scenarios"]:
        for seed in v["seeds"]:
            tasks.append(EpisodeTask(round=round_number, worker=len(tasks), kind="S3V", num_sta=None, sim_seed=seed,
                                     explore_seed=0, compositions=(name, name)))
    return tasks


def validation_row(res: dict, cfg: dict, menu: ActionMenu) -> dict:
    task = res["task"]
    share = be5_share([res], cfg, menu)
    phases = list(res["phase_worst_p95_us"].values())
    bs = [b for b in res["be_starvation"] if b is not None]

    def _p(i):
        v = phases[i] if i < len(phases) else None
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else v

    row = {
        "round": task.round, "scenario": task.compositions[0], "seed": task.sim_seed, "decisions": res["decisions"],
        "mean_reward": _mean([t.reward for t in res["transitions"]]), "b_mean": _mean(bs),
        "phase1_worst_p95_us": _p(0), "phase2_worst_p95_us": _p(1), "phase3_worst_p95_us": _p(2),
        "n_vo12_be12": share["n"], "be5_vo12_be12": share["be5"], "unseen": sum(1 for m in res["modes"] if m == "unseen"),
        "fingerprint": res["fingerprint"], "wall_s": round(res["wall_s"], 1),
        **imputation_summary([res]),
    }
    if menu.has_off:
        off = off_share([res], cfg, menu)
        row.update(off_share=off["off"], **{f"off_{c}": v for c, v in off["by_composition"].items()})
    return row


def imputation_summary(results: list[dict]) -> dict:
    """결과들의 보상 창 중 결정 67 대체(큐 대기 시간 또는 폴백)가 쓰인 창 수와 대체 값의 최댓값(us, 없으면 None) — 보고 전용."""
    rows = [x for res in results for x in res["queue_age_imputed"]]
    values = [x[2] for x in rows if x[2] is not None]
    return {"imputed_windows": sum(1 for n, fb, _ in rows if n or fb), "imputed_max_us": max(values) if values else None}


def validation_text(rows: Sequence[dict]) -> str:
    """로그 한 줄 — 시나리오별 seed 평균 보상·구간 최악 p95(ms)·VO12·BE12 BE5 비율."""
    parts = []
    for name in sorted({r["scenario"] for r in rows}):
        sel = [r for r in rows if r["scenario"] == name]
        p95 = "/".join(f"{_mean([float(r[k]) for r in sel if r[k] not in (None, '')]) / 1e3:.1f}"
                       for k in ("phase1_worst_p95_us", "phase2_worst_p95_us", "phase3_worst_p95_us"))
        be5 = _mean([float(r["be5_vo12_be12"]) for r in sel if r["n_vo12_be12"]])
        off = f" 끔 {_mean([float(r['off_share']) for r in sel]):.2f}" if "off_share" in sel[0] else ""
        parts.append(f"{name} r {_mean([float(r['mean_reward']) for r in sel]):.3f} p95 {p95} ms BE5 {be5:.2f}{off}")
    return "; ".join(parts)


def write_validation_md(out: Path, cfg: dict) -> str:
    rows = _read_csv(out / VALIDATION_CSV)
    v = cfg["validation"]
    has_off = bool(rows) and "off_share" in rows[0]
    lines = [
        f"# 검증 곡선 — {cfg['algo']} seed {cfg['seed']} (보고 전용, 결정 80: 조기 종료·체크포인트 선택 없음)",
        "",
        f"- S3a·S3b {v['episode_us'] / 1e6:g} s × 검증 seed {v['seeds']}, 학습 정책 greedy, {v['every']}라운드마다와 마지막 라운드. "
        "보상 = 보상 v3(결정 75·77) 결정당 평균, 구간 최악 p95 = 하네스 구간 KPI(ms, seed 평균), BE5 = VO12·BE12 행동 창에서 BE AIFSN 5 항목을 "
        "고른 비율(결정 77 후속).",
        "",
        "| 라운드 | 시나리오 | 평균 보상 | 구간1 p95 | 구간2 p95 | 구간3 p95 | BE5 (VO12·BE12) | b 평균 | 미방문 결정 |"
        + (" 끔 비율 | 끔 VO4·BE12 | 끔 VO12·BE12 | 끔 VO12·BE0 |" if has_off else ""),
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|" + ("---:|---:|---:|---:|" if has_off else ""),
    ]
    if has_off:
        lines.insert(3, "- 끔 비율(결정 83) = greedy 정책이 끔(P-EDCA 끔 + BE AIFSN 3)을 고른 결정의 비율, 조성별은 행동 창의 조성(일정표) 기준"
                        "(그 조성 창이 없으면 nan).")
    for r in sorted({int(x["round"]) for x in rows}):
        for name in v["scenarios"]:
            sel = [x for x in rows if int(x["round"]) == r and x["scenario"] == name]
            if not sel:
                continue
            ms = [(_mean([float(x[k]) for x in sel if x[k] not in (None, "")]) / 1e3)
                  for k in ("phase1_worst_p95_us", "phase2_worst_p95_us", "phase3_worst_p95_us")]
            be5 = _mean([float(x["be5_vo12_be12"]) for x in sel if int(x["n_vo12_be12"])])
            off = ""
            if has_off:
                off = "".join(f" {_mean([float(x[k]) for x in sel]):.2f} |"
                              for k in ["off_share"] + OFF_COMPOSITION_COLUMNS)
            lines.append(
                f"| {r} | {name} | {_mean([float(x['mean_reward']) for x in sel]):.3f} | {ms[0]:.1f} | {ms[1]:.1f} | {ms[2]:.1f} | "
                f"{be5:.2f} | {_mean([float(x['b_mean']) for x in sel]):.2f} | {sum(int(x['unseen']) for x in sel)} |{off}"
            )
    text = "\n".join(lines) + "\n"
    (out / VALIDATION_MD).write_text(text, encoding="utf-8")
    return text


# ======================================================================
# CLI
# ======================================================================
def _int_list(text: str) -> list[int]:
    try:
        values = [int(v) for v in text.split(",") if v.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 정수여야 한다: {text!r}") from None
    if not values or len(set(values)) != len(values):
        raise argparse.ArgumentTypeError(f"쉼표로 구분한 중복 없는 정수여야 한다: {text!r}")
    return values


def resolve_scenario_options(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """시나리오마다 **주지 않은** 인자를 채우고, s3train과 모순되는 명시값을 거부한다(모듈 독스트링 "작업 묶음 3").

    인자의 기본은 `_UNSET`(주지 않음)이라 명시값과 구별된다 — 명시한 `--q-init`은 그대로 쓴다(작업 묶음 2 적대적 검증의 남긴 점 ①).
    끔이 있는 메뉴(`--menu v2-be-off`)는 **시나리오와 무관하게** 활성 P-EDCA를 지원 기준으로 센다(결정 83 ② — "끔 메뉴에서 P-EDCA 지원
    기준으로"): 주지 않으면 capable, member를 명시하면 거부한다(작업 묶음 3 적대적 검증 — 예전에는 s1s2에서 멤버 기준이 조용히 들어갔다).
    """
    if args.scenario != "s3train":
        if args.menu is not _UNSET and MENUS[args.menu].has_off:
            if args.active_pedca is _UNSET:
                args.active_pedca = "capable"
            elif args.active_pedca != "capable":
                p.error("끔이 있는 메뉴(--menu v3-be-off·v2-be-off)는 --active-pedca capable이어야 한다 — 멤버 기준이면 끈 VO12·BE12가 "
                        "VO4·BE12와 같은 상태 칸이 된다(결정 83 ②)")
        for name, value in S1S2_DEFAULTS.items():
            if getattr(args, name) is _UNSET:
                setattr(args, name, value)
        if args.q_init is _UNSET:
            args.q_init = Q_INIT_DEFAULT
        return
    apply_s3train_preset(p, args)


def apply_s3train_preset(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """`--scenario s3train`의 선택지를 채운다(모듈 독스트링 "작업 묶음 3"). 주지 않은 인자는 기본값, 명시값은 받는 값들 안이어야 한다."""
    for name, value, allowed in S3TRAIN_PRESET:
        current = getattr(args, name)
        if current is _UNSET:
            setattr(args, name, value)
        elif current not in allowed:
            shown = " / ".join(str(v) for v in allowed)
            p.error(f"--scenario s3train의 --{name.replace('_', '-')}는 {shown}만 받는다 (받은 값 {current!r}) — "
                    "결정 79·38·34·35·54·60·67·75·77·83")
    if MENUS[args.menu].has_off and args.active_pedca != "capable":
        p.error("--scenario s3train: 끔이 있는 메뉴(--menu v3-be-off·v2-be-off)는 --active-pedca capable이어야 한다 — 멤버 기준이면 끈 VO12·BE12가 "
                "VO4·BE12와 같은 상태 칸이 된다(결정 83 ②)")
    if args.q_init is _UNSET:
        args.q_init = S3TRAIN_Q_INIT[args.algo]
    if args.allow_placeholder_constants:
        p.error("--scenario s3train은 실제 상수(§7.14)로만 돈다 — --allow-placeholder-constants와 함께 쓸 수 없다")
    if args.active_sta:
        pass  # v3은 활성 STA를 언제나 넣는다(결정 34) — 같은 뜻이라 받는다
    phase_us = _us(args.s3_phase_s)
    if phase_us <= 0 or phase_us % 500_000:
        p.error("--s3-phase-s는 0.5 s의 양의 배수여야 한다 (500 ms 결정 — 결정 38)")
    val_us = _us(args.validate_episode_s)
    if val_us % 3 or (val_us // 3) % 500_000 or val_us // 3 <= s3t.WARMUP_US:
        p.error("--validate-episode-s는 세 구간이 0.5 s의 배수이고 구간이 warm-up 1 s보다 길어야 한다 (예: 4.5, 18)")


def resolve_alpha_schedule(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """`--alpha-schedule`을 채운다(모듈 독스트링 "작업 묶음 4"). 주지 않으면 s3train TabularQ = visit(결정 87), 그 밖 = const.

    명시값은 그대로 쓴다(작업 묶음 3의 명시값 존중과 같다 — 시범 1 재현은 `--alpha-schedule const`). DQN은 Adam 학습률이라 visit을 거부한다.
    """
    if args.alpha_schedule is _UNSET:
        tabq_s3 = args.scenario == "s3train" and args.algo == "tabq"
        args.alpha_schedule = S3TRAIN_ALPHA_SCHEDULE if tabq_s3 else "const"
    elif args.algo != "tabq" and args.alpha_schedule != "const":
        p.error(f"--alpha-schedule {args.alpha_schedule}는 TabularQ(--algo tabq)에만 있다 — DQN은 Adam 학습률(--dqn-lr, 기본 1e-3)이라 "
                "해당 없다(결정 87)")


def resolve_traffic(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """`--traffic`을 채운다(결정 112). 주지 않으면 16000 B. 3GPP는 s3train에서만(S1·S2 학습에는 3GPP 경로가 없다)."""
    if args.traffic is _UNSET:
        args.traffic = DEFAULT_TRAFFIC
    elif args.traffic != DEFAULT_TRAFFIC and args.scenario != "s3train":
        p.error(f"--traffic {args.traffic}는 --scenario s3train에서만 쓴다 (결정 112 — S1·S2 학습에는 3GPP 경로가 없다)")


def resolve_huber_delta(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """`--huber-delta`를 채운다(모듈 독스트링 "DQN Huber κ·틱 가속"). 주지 않으면 DQN 기본 κ, TabularQ는 None. 양의 유한수만 받는다."""
    if args.huber_delta is _UNSET:
        args.huber_delta = DQN_HUBER_DELTA_DEFAULT if args.algo == "dqn" else None
        return
    if args.algo != "dqn":
        p.error("--huber-delta는 DQN(--algo dqn)에만 있다 — TabularQ 갱신(식 14)에는 Huber 손실이 없다")
    if not (math.isfinite(args.huber_delta) and args.huber_delta > 0):
        p.error(f"--huber-delta는 양의 유한수여야 한다 (받은 값 {args.huber_delta!r})")


def parse_args(argv: list[str] | None = None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--algo", choices=ALGOS, default="tabq", help="tabq = P3′ MenuQPolicy, dqn = P8 MenuDQNPolicy")
    p.add_argument("--rounds", type=int, default=ROUNDS, help=f"마지막 라운드 번호 (기본 {ROUNDS})")
    p.add_argument("--episodes", type=int, default=EPISODES_PER_ROUND, help="라운드당 에피소드 수 (기본 8)")
    p.add_argument("--workers", type=int, default=WORKERS, help=f"프로세스 수 (기본 {WORKERS})")
    p.add_argument("--seed", type=int, default=0, help="마스터 seed (계획·탐색·초기화·미니배치)")
    p.add_argument("--out", default=None, help="결과 디렉터리 (기본 experiments/results/menu_rl/{algo})")
    p.add_argument("--stas", type=_int_list, default=list(STAS), help="S1 STA 수 후보 (기본 4,8,12,16)")
    p.add_argument("--s2-fraction", type=float, default=S2_FRACTION, help="라운드 에피소드 중 S2 비율 (기본 0.25)")
    p.add_argument("--episode-s", type=float, default=EPISODE_S, help="S1 에피소드 길이 s (기본 18)")
    p.add_argument("--phase-s", type=float, default=PHASE_S, help="S2 구간 길이 s (기본 6)")
    p.add_argument("--window-ms", type=float, default=_UNSET,
                   help="결정 간격 ms (기본 1000 — 결정 6; --scenario s3train이면 500 — 결정 38)")
    p.add_argument("--eps-start", type=float, default=0.3)
    p.add_argument("--eps-decay", type=float, default=0.9)
    p.add_argument("--eps-min", type=float, default=0.05)
    p.add_argument("--alpha", type=float, default=0.1, help="TabularQ 학습률 (기본 0.1; --alpha-schedule visit이면 하한)")
    p.add_argument("--alpha-schedule", choices=ALPHA_SCHEDULES, default=_UNSET,
                   help="TabularQ 학습률 일정 — const(기본) = α 고정, visit = max(1/n, α), n = 그 (상태, 행동)의 이번 갱신 포함 갱신 수 "
                        "(결정 87 — --scenario s3train --algo tabq의 기본). DQN은 해당 없음(visit 거부)")
    p.add_argument("--gamma", type=float, default=0.9, help="할인율 (기본 0.9)")
    p.add_argument("--q-init", type=float, default=_UNSET,
                   help="Q 초기값/DQN 출력 편향 (기본 −7; --scenario s3train이면 TabularQ·DQN 모두 −24 = menu_rl.V3_Q_INIT_TABQ"
                        "(결정 81·86)). 명시한 값은 그대로 쓴다")
    p.add_argument("--sweeps", type=int, default=1, help="TabularQ: 라운드 전이를 몇 번 훑나 (기본 1)")
    p.add_argument("--dqn-steps", type=int, default=200, help="DQN: 라운드당 경사 스텝 (기본 200)")
    p.add_argument("--dqn-batch", type=int, default=32)
    p.add_argument("--dqn-lr", type=float, default=1e-3)
    p.add_argument("--dqn-target-sync", type=int, default=50)
    p.add_argument("--dqn-buffer", type=int, default=50_000)
    p.add_argument("--dqn-hidden", type=_int_list, default=[32, 32])
    p.add_argument("--active-sta", action="store_true", help="상태에 활성 STA 수를 넣는다 (기본 끔 — §6.2 쟁점)")
    p.add_argument("--features", choices=FEATURE_SETS, default=_UNSET,
                   help="관측 특징 집합 — v1(기본) = 지연·p95·충돌[·활성 STA], v2 = v1 + 활성 P-EDCA STA 수·DS-CTS 수 "
                        "(DESIGN-agent-policy §7.11), v3 = 평균·최악 VO STA p95·충돌·활성 STA·활성 P-EDCA·DS-CTS 수신 "
                        "이벤트(결정 34·35·54, §7.13 — 상수는 §7.14의 실제 분포 값)")
    p.add_argument("--menu", choices=tuple(MENUS), default=_UNSET,
                   help="행동 메뉴 — k8(기본, 결정 14), v2(K=7, 결정 45·46·56), v2-be(K=14, 결정 60: + EDCA BE AIFSN 3/5), "
                        "v2-be-off(K=15, 결정 83: + P-EDCA 끔·BE AIFSN 3 — 13 µs 재현), v3·v3-be·v3-be-off(K=6·12·13, 표준 타이밍 "
                        "재선별, 결정 135 ① — v3-be-off가 --scenario s3train의 기본)")
    p.add_argument("--active-pedca", choices=ACTIVE_PEDCA_MODES, default=_UNSET,
                   help="관측의 활성 P-EDCA STA 수 기준 — member(기본) = 지금 멤버, capable = P-EDCA 지원(결정 83 ② — "
                        "--scenario s3train의 기본, env active_pedca_capable)")
    p.add_argument("--reward", choices=tuple(REWARD_VERSIONS), default=_UNSET,
                   help="보상 — v1(기본) = 식 15, v2 = 꼬리 항을 최악 VO STA p95로(결정 36), v3 = v2 + BE 굶주림 지시자(결정 75·77)")
    p.add_argument("--obs-window-ms", type=float, default=_UNSET,
                   help="관측·보상 미끄럼 창 ms (기본 = --window-ms; 결정 38은 --window-ms 500 --obs-window-ms 1000)")
    p.add_argument("--worst-p95-queue-age", action="store_true", default=_UNSET,
                   help="결정 67: 최악 VO STA p95에서 표본 0인 활성 VO STA를 창 끝 큐의 가장 오래된 VO 프레임 대기 시간으로 "
                        "대체 (기본 끔 = NaN → 16 ms; --features v3 또는 --reward v2와 함께)")
    p.add_argument("--allow-placeholder-constants", action="store_true",
                   help="v3에 작업 묶음 1의 자리표시자 칸 경계·표준화 상수를 쓴다 (배선 점검 전용 — §7.13·§7.14)")
    p.add_argument("--scenario", choices=SCENARIOS, default="s1s2",
                   help="학습 시나리오 — s1s2(기본, 작업 5의 S1·S2) / s3train(결정 79: 8 s = warm-up 1 s + 조성 A 3.5 s + B 3.5 s, "
                        "16000 B 펼쳐 넣기; 결정 38·34·35·54·67·75·77·60의 선택지를 고정한다 — 모듈 독스트링)")
    p.add_argument("--traffic", choices=TRAFFICS, default=_UNSET,
                   help="s3train 학습·검증의 VO 트래픽 — spread16000(기본, 결정 32·79 16000 B 펼쳐 넣기) / tr38838m1(결정 112: 3GPP TR 38.838 "
                        "Model 1, 지터 끔 — 결정 102; 검증 S3a·S3b도 3GPP). 그 밖의 설정은 그대로")
    p.add_argument("--s3-phase-s", type=float, default=s3t.PHASE_US / 1e6,
                   help="s3train 조성 A·B 구간 길이 s (기본 3.5 — 결정 79; 줄이는 것은 배선 점검용)")
    p.add_argument("--worker-python", default=None,
                   help="에피소드 워커를 이 인터프리터의 별도 프로세스로(예: pypy3 — 결정 43 ④). 학습자는 이 프로세스(CPython + numpy)")
    p.add_argument("--validate-every", type=int, default=0,
                   help="s3train: N라운드마다(그리고 마지막 라운드) 검증 seed에서 greedy 정책의 곡선을 적는다 (기본 0 = 끔, 보고 전용 — 결정 80)")
    p.add_argument("--validate-seeds", type=_int_list, default=list(s3t.VALIDATION_SEEDS),
                   help="검증 seed (기본 24–28 — 결정 61; 평가 seed 19–23은 거부)")
    p.add_argument("--validate-episode-s", type=float, default=s3t.VALIDATION_EPISODE_US / 1e6,
                   help="검증 에피소드(S3a·S3b) 길이 s (기본 18 — 평가와 같다; 줄이는 것은 배선 점검용)")
    p.add_argument("--huber-delta", type=float, default=_UNSET,
                   help=f"DQN 손실의 Huber κ (기본 {DQN_HUBER_DELTA_DEFAULT:g} = MenuDQNPolicy 기본, 6-2 본 학습; 양의 유한수 — "
                        "PREREG-rl-capture-followup §3, 결정 166 (마)). 기본이 아니면 config.json `huber_delta`에 남는다. TabularQ는 거부")
    p.add_argument("--tick-accel", action="store_true",
                   help="학습·검증 에피소드의 SimConfig에 결정 164 플래그 셋(schedule_traffic·skip_stable_rx·jump_mac_events)을 켠다 "
                        "(기본 끔; experiments/menu_rl_tick.py). 켜면 config.json `tick_accel: true`")
    p.add_argument("--resume", action="store_true", help="out의 마지막 완료 라운드부터 이어 달린다")
    p.add_argument("--overwrite", action="store_true", help="이전 결과를 지우고 새로")
    p.add_argument("--dry-run", action="store_true", help="계획·예상 시간만 (아무것도 쓰지 않는다)")
    args = p.parse_args(argv)
    resolve_scenario_options(p, args)
    resolve_alpha_schedule(p, args)
    resolve_traffic(p, args)
    resolve_huber_delta(p, args)
    if args.scenario != "s3train" and args.validate_every:
        p.error("--validate-every는 --scenario s3train에서만 쓴다 (검증 = S3a·S3b × seed 24–28)")
    if args.validate_every < 0:
        p.error("--validate-every는 0 이상")
    if set(args.validate_seeds) & EVAL_SEEDS:
        p.error(f"--validate-seeds에 평가 seed 19–23(결정 55)이 들었다: {sorted(set(args.validate_seeds) & EVAL_SEEDS)}")
    if args.rounds < 1 or args.episodes < 1 or args.workers < 1:
        p.error("--rounds·--episodes·--workers는 1 이상")
    if min(args.episode_s, args.phase_s, args.window_ms) <= 0:
        p.error("--episode-s·--phase-s·--window-ms는 양수")
    if args.obs_window_ms is not None:
        window_us, obs_us = int(round(args.window_ms * 1e3)), int(round(args.obs_window_ms * 1e3))
        if obs_us < window_us or obs_us % window_us:
            p.error("--obs-window-ms는 --window-ms의 배수(1배 이상)여야 한다 (결정 38: 500 ms 결정 + 1000 ms 창)")
    if args.allow_placeholder_constants and args.features != "v3":
        p.error("--allow-placeholder-constants는 --features v3에서만 의미가 있다 (자리표시자 상수는 v3에만 있다)")
    if args.worst_p95_queue_age:
        try:
            EnvOptions(obs_v3=args.features == "v3", reward=args.reward, worst_p95_queue_age=True)
        except ValueError:
            p.error("--worst-p95-queue-age(결정 67)는 최악 VO STA p95를 쓰는 설정(--features v3 또는 --reward v2·v3)에서만 의미가 있다")
    if args.resume and args.overwrite:
        p.error("--resume와 --overwrite는 함께 쓸 수 없다")
    # 마스터 갱신(첫 라운드의 시뮬레이션이 다 끝난 뒤)에서야 터지는 값은 여기서 막는다.
    if args.sweeps < 1:
        p.error("--sweeps는 1 이상")
    if args.dqn_steps < 0:
        p.error("--dqn-steps는 0 이상")
    try:
        EpsilonSchedule(args.eps_start, args.eps_decay, args.eps_min)
    except ValueError as exc:
        p.error(str(exc))
    return p, args


def main(argv: list[str] | None = None, *, log: Callable[[str], None] | None = None) -> int:
    parser, args = parse_args(argv)
    cfg = build_config(args)
    out = Path(args.out) if args.out else DEFAULT_OUT_ROOT / args.algo
    # 인자 오류(창·구간 정합 등)는 실행 전에 — 첫 라운드 계획의 시나리오를 만들어 본다.
    episode_us, phase_us, window_us = lengths(cfg)
    env_options = env_options_of(cfg)
    try:
        for t in plan_round(cfg, 1):
            mtick.scenario_from_params(scenario_params(t, cfg))
        if cfg.get("validation"):
            for t in validation_tasks(cfg, 1):
                mtick.scenario_from_params(scenario_params(t, cfg))
        if _cfg_get(cfg, "scenario") == "s1s2":
            for n in cfg["stas"]:
                s1_intel(n, VO_MSDU_BYTES, episode_us=episode_us, window_us=window_us,
                         warmup_windows=warmup_windows_for(window_us, env_options))
        # 정책 인자(α·γ·q_init·DQN 크기 등)도 실행 전에 — `train`은 config.json을 쓴 뒤 정책을 만들므로, 여기서
        # 막지 않으면 잘못된 인자 하나에 결과 디렉터리가 생겨 다음 실행이 --overwrite를 요구한다.
        make_policy(cfg)
    except ValueError as exc:
        parser.error(str(exc))
    if args.dry_run:
        first = 1
        if args.resume and (out / CURVE_CSV).exists():
            done = _read_csv(out / CURVE_CSV)
            first = int(done[-1]["round"]) + 1 if done else 1
        rounds = list(range(first, args.rounds + 1)) or [args.rounds]
        print(dry_run_text(cfg, rounds, args.workers, out))
        return 0
    if args.resume and not (out / CONFIG_JSON).exists():
        parser.error(f"--resume: {out / CONFIG_JSON} 이 없다")
    if args.worker_python and not shutil.which(args.worker_python) and not Path(args.worker_python).exists():
        parser.error(f"--worker-python {args.worker_python!r} 를 찾을 수 없다")
    try:
        result = train(cfg, out, resume=args.resume, overwrite=args.overwrite,
                       log=log or (lambda m: print(m, file=sys.stderr, flush=True)))
    except FileExistsError as exc:
        parser.error(str(exc))
    except ValueError as exc:
        if str(exc).startswith("--resume"):
            parser.error(str(exc))
        raise
    print(result["curve_md"])
    print("판정은 여기서 하지 않는다 — 표만 싣는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
