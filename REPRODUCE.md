# Reproducing the results of the paper

**English** | [한국어](REPRODUCE.ko.md)

This guide explains how to regenerate, from this repository, every table and figure and the numbers quoted in the
text of the paper **"Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?"**.
Run all commands **from the repository root**.

Contents

1. [Environment and determinism](#1-environment-and-determinism)
2. [Seed sets](#2-seed-sets)
3. [Names in the paper and in the code](#3-names-in-the-paper-and-in-the-code)
4. [Result folders and shared variables](#4-result-folders-and-shared-variables)
5. [Computational cost](#5-computational-cost)
6. [Master mapping of paper items](#6-master-mapping-of-paper-items)
7. [Step-by-step execution in dependency order](#7-step-by-step-execution-in-dependency-order)
8. [Regenerating the figures](#8-regenerating-the-figures)
9. [Additional experiments not reported in the paper](#9-additional-experiments-not-reported-in-the-paper)
10. [Running the tests](#10-running-the-tests)
11. [Items to be confirmed](#11-items-to-be-confirmed)

Appendix: [differences between the original runs and this guide](#appendix-differences-between-the-original-runs-and-this-guide)

> **About step names.** Names such as `P-1`, `4-1` and `6-3` in this guide are names of execution steps and the
> first part of the result folder names. They are not section numbers of the paper (for example, step `4-1` produces
> Table 3 in Section 4.1, whereas step `6-3` feeds both Section 6.3 and Section 6.4).

---

## 1. Environment and determinism

### 1.1 Installation

```bash
git clone <repository URL> pedca-beyond-default
cd pedca-beyond-default
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # pytest, pytest-xdist
pip install matplotlib           # figures only (Section 8); not needed with --data-only
```

| Use | Interpreter | Notes |
|---|---|---|
| Planning (plan), gate checks (compat, check), summaries (summarize), audits (audit) | CPython 3.10 or later (`python3`) | Standard library only |
| Simulation workers (`run`, episode workers during training) | **PyPy 3 recommended** (`pypy3`) | Results are byte-identical to CPython and several times faster |
| DQN learner, and evaluation-plan steps that read DQN checkpoints (`.npz`) | CPython + numpy | The paper results were produced with Python 3.11 + numpy 1.26.4 (OpenBLAS), with single-threaded BLAS |

Before DQN training, fix BLAS to a single thread.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
```

### 1.2 A git repository is required

The `plan` stage of each runner uses `git rev-parse HEAD` and `git show HEAD:<path>` to check that **the plan file and
the simulator sources are committed**, and records that commit and the SHA-256 of the sources in the plan. The later
`run`, `summarize` and `audit` stages check again that the sources are unchanged. Therefore:

- Run inside a repository obtained with `git clone`. If you obtained an archive, run `git init && git add -A && git commit -m snapshot` first.
- Do not modify tracked files during a run (`git status --porcelain --untracked-files=no` must be empty).
- The result folder `experiments/results/` is outside git (`.gitignore`). Do not commit results.
- Some steps check that **the run records of an earlier step come from a commit in the same git history** (for
  example, when step 5-4 reads the manifest of step P-3). Running the steps in order in the same clone satisfies this.

### 1.3 Determinism

- The simulator draws random numbers from separate streams for each purpose (traffic arrival, backoff, DSr, TXOP
  length and so on) and for each STA. The same seed and configuration give the same result. Results **do not depend
  on the number of workers** (each run is an independent task).
- **PyPy and CPython results are byte-identical.** Each runner has a `cpython-crosscheck` subset that reruns some
  tasks with CPython, and a `crosscheck` subcommand that compares them (see each step in Section 7).
- The `--tick-accel` option used for training and the follow-up evaluations (traffic schedule reservation, skipping
  stable receptions, skipping time between MAC events) does not change the results and is about 2.3–3 times faster.
  It was enabled for steps 6-8 to 6-11, and DQN training results were confirmed to be byte-identical with and without it.
- DQN training depends on the order of floating-point operations in numpy and BLAS. In the fixed environment above
  (same numpy, single-threaded BLAS), `final.npz`, the checkpoints and `transitions.csv` were byte-identical across
  different machines. **Run each DQN training from start to end in the environment where it started** (do not
  continue it with `--resume` in a different environment).
- The default behavior of the simulator is pinned by the golden fingerprints (result hashes) in
  `tests/test_activity.py`. If the tests in Section 10 pass, the simulator behaves as it did for the paper.

### 1.4 Common execution pattern

Most runners follow the same flow.

1. `plan`: write the run plan `plan.json` (design, task list, git commit, source SHA). Some runners compare it byte
   for byte with a committed plan under `experiments/plans/`.
2. `run --subset gate`: run the **gate tasks** first. Gate tasks are a few tasks with the same configuration as an earlier step.
3. `rerun_chain.py check`: confirm that the **simulator timing configuration** of the new results equals that of the earlier step.
4. `compat`: confirm that the gate results are **byte-identical to the records of the earlier step**. Do not continue if they differ.
5. `run` (main run), then `summarize` (summary tables and JSON), then `audit` (recompute the summary from the raw records and compare).
6. `rerun_chain.py stamp`: write `simulator_timing.json` (the timing configuration used) into the result folder.

If `run` is interrupted, running the same command again skips finished tasks (with `--resume` or automatically,
depending on the runner).

**CPython cross-check.** Give the `--crosscheck` option of the summary stage one of the following.

- (a) A report (PASS) from running the runner's `cpython-crosscheck` subset with `python3` and comparing it with `crosscheck`.
- (b) A file that records the omission, based on a representative cross-check report:
  `python3 experiments/rerun_chain.py skip-crosscheck --plan <plan.json of the runner> --representative <representative report> --reason "<reason>" --out <file>`.
  For the paper results, the cross-check of step 4-4 (5 runs) was actually performed as the representative for static
  runs, that of step 5-1 (3 runs) for switching-scenario runs, and that of step 6-3 for RL evaluation. The other steps
  were recorded with (b).

The `--reason` value is free text of at least 10 characters stored in the skip record. The commands below keep the
Korean text used for the published results; it states that the CPython cross-check was performed with the
representative run of the named step. Any equivalent English text is accepted.

---

## 2. Seed sets

These are the seed rows of Table 1 of the paper.

| Set | Seeds | Use | Code location |
|---|---|---|---|
| Selection set | 1–3 | Best items per STA composition, interval-oracle (P2) and rule items, best fixed policy (P1*), menu screening, RL observation constants | `experiments/cwds_screen.py` `SEEDS`, the selection subset of each runner |
| Re-measurement set | 4–8 | Re-measurement of selection-set candidates without re-selection (Table 3, Section 4.2) | `experiments/density_seed48.py` `SEEDS`, `experiments/cwds_followup.py` `SEEDS_C` |
| Evaluation set | 19–23 | Switching runs with the menu (K = 13), all policies on the same seeds (Tables 4 and 6) | `experiments/eval_menu_rl_s3.py` `EVAL_SEEDS` |
| Validation set | 24–28 | Validation curve during RL training (every 5 rounds); post hoc checkpoint selection (Section 6.6) | `experiments/rl_capture_followup.py` `VALIDATION_SEEDS` |
| Follow-up diagnostic evaluation set 1 | 40–49 | Pre-specified fixed schedules (Table 7) and retraining, post hoc validation-based selection (Section 6.6) | `rl_capture_followup.py` `NEW_SEEDS` |
| Follow-up diagnostic evaluation set 2 | 50–59 | Pre-specified evaluation of the STA-count-based rule (Table 8) | `rl_capture_followup.py` `RULE_SEEDS` |
| Training seed set | 1–10 | Ten RL policies per algorithm (1–3 for the additional 3GPP training, Section 9) | `rl_capture_followup.py` `RETRAIN_SEEDS` |

- The simulation seeds of RL training episodes start at 1,000,000 (`pedca_sim/agent/menu_train.py` `S3T_SIM_SEED_BASE`) and do not overlap the sets above.
- The evaluation and validation seeds 19–28 are blocked from training (`experiments/menu_rl_constants.py` `FORBIDDEN_SEEDS`).
- The auxiliary step 5-4, which the paper does not report, uses evaluation seeds 9–13; step P-5 uses 14–18.

---

## 3. Names in the paper and in the code

### 3.1 Configuration names

Code labels have the form `a{P-EDCA AIFSN}_cw{CWmin}-{CWmax}_ds{CWds}_p{PSRC threshold}_q{QSRC threshold}`.
Menu item names (M1 and so on) follow the definitions in `pedca_sim/agent/menu.py`.

| Paper | Menu name | Code label | Meaning |
|---|---|---|---|
| A0 | M4 | `a2_cw7-7_ds0_p1_q2` | Draft default (policy P0) |
| A1 | M8 | `a2_cw7-7_ds0_p4_q1` | |
| A2 | M6 | `a2_cw3-7_ds0_p4_q1` | |
| A3 | M3 | `a2_cw1-3_ds0_p4_q1` | |
| A4 | M7 | `a2_cw1-3_ds0_p4_q2` | |
| A5 | M1 | `a2_cw7-7_ds2_p4_q1` | |
| OFF | OFF | `nopedca_be3` | P-EDCA disabled, BE AIFSN 3 |
| (item)+BE5 | suffix `-be5` (e.g., `M6-be5`) | | The same item with BE AIFSN 5 (e.g., A2+BE5) |
| QSRC only | | `a2_cw7-7_ds0_p1_q1` | Default-evaluation candidate only (Tables 2 and 3) |
| PSRC only | | `a2_cw7-7_ds0_p4_q2` | Default-evaluation candidate only (Tables 2 and 3) |
| AIFSN 1 candidate | | `a1_cw3-7_ds0_p4_q1` | Default-evaluation candidate only (Tables 2 and 3) |
| AGILE HIGH, AGILE LOW | | policies `AGILE-HIGH`, `AGILE-LOW` | Off-menu baselines of Section 6.4 (`experiments/s3_menu_v2.py` `AGILE_POLICIES`; modes `AgileMode` in `pedca_sim/config.py`) |

The A2 family is `M6` and `M6-be5`; the A3 family is `M3` and `M3-be5` (Section 6.6).

### 3.2 Scenarios, intervals, policies and menus

| Paper | Code |
|---|---|
| SVO (VO4-BE12 → VO12-BE12 → VO4-BE12) | `S3a` (`pedca_sim/harness/spec.py` `S3A_DEFAULT_PHASES`) |
| SBE (VO12-BE12 → VO12-BE0 → VO12-BE12) | `S3b` (`S3B_DEFAULT_PHASES`) |
| SVO intervals: first low-density, density-increase, last low-density | `p1-vo4-be12`, `p2-vo12-be12`, `p3-vo4-be12` |
| SBE intervals 1, 2, 3 | `p1-vo12-be12`, `p2-vo12-be0`, `p3-vo12-be12` |
| Whole scenario (1–18 s, used for BE successful bytes) | row `whole` (or `[1 s, 끝)`) in the summaries |
| STA composition VO4-BE12 | `vo4_be12` (likewise `vo12_be12`, `vo12_be0`) |
| Static condition, e.g., VO12-BE12-16kB under spread arrival | `16000B-vo12_be12-spread` (160 B: `160B-vo4_be12-native`) |
| Default-evaluation condition, e.g., VO4-BE12-16kB | cell folder `n16_vo4_msdu16000` (STAs, VO STAs, MSDU bytes) |
| Selection by VO delay alone | variant `original` |
| BE-protected selection | variant `beguard` |
| Menu K = 13 (with OFF) | `MENU_V3_BE_OFF`, training argument `--menu v3-be-off` |
| Menu K = 12 (without OFF) | `MENU_V3_BE` |
| P0 (default) | `P0` |
| P1* (best fixed) | `P1star` |
| P2 (interval oracle) | the schedule that uses the best selection-set item of each interval (`P2` in the summaries) |
| P2 delayed by 0.5 s or 1 s | `lag_us` 500000 or 1000000 in `lag_capture.csv` (step 6-4) |
| Rule (Section 6.1) | rule baseline of step 6-5 (rows `rule` in `rule_capture.csv`); `rule-M6` in step 6-11 |
| Density-increase-aware rule (Section 6.7) | `rule-M1` (step 6-11) |
| Fixed schedules of Table 7: A2 delay 0 (= P2), A2 delay 0.5 s, A5 delay 0, A5 delay 0.5 s | `M6-d0`, `M6-d500`, `M1-d0`, `M1-d500` (also `M6-d1000`, `M1-d1000` for a 1 s delay) |
| TabularQ, DQN | `tabq` or `TabQ`, `dqn` or `DQN`; single policies `TabQ-s<n>`, `DQN-s<n>` (training seed n) |

The evaluation runner arguments `--k15` and `--k14` take their names from earlier menu sizes but are now role names:
`--k15` = **the 13-item headroom results with OFF (step 5-3 folder)**, `--k14` = **the 12-item headroom results (step 5-1 folder)**.

---

## 4. Result folders and shared variables

The figure script (Section 8) reads fixed result folder names, so **use the names below as they are**. The commands
of Sections 7 and 9 assume these variables (bash or zsh).

```bash
export R=experiments/results/std16
export D=20261123        # suffix of the main-run folders
export D2=20261126       # suffix of the follow-up folders
export W=8               # concurrent workers (match the core count; results do not depend on it)
export PY=pypy3          # simulation workers
export CPY=python3       # plan, summarize, audit, DQN learner (steps that need numpy)

# preliminary steps (inputs and calibration)
export P1=$R/P-1_oracle_grid_$D        P2=$R/P-2_oracle_grid_density_$D
export P3=$R/P-3_density_seed48_$D     P4=$R/P-4_burst_spread_$D
export P5=$R/P-5_s3_spread_$D          P6=$R/P-6_main_1144_$D
export P7=$R/P-7_validation_0932_$D
# Section 4: static evaluation
export R41=$R/4-1_default_inefficiency_$D  R42=$R/4-2_off_arrival_confirm_$D
export R43=$R/4-3_cwds_be_nopedca_$D       R44=$R/4-4_cwds_screen_$D
export R45=$R/4-5_cwds_followup_$D         GC=$R/4-5_group_completion_$D
export R46=$R/4-6_cwds_be5_$D
# Section 5: headroom
export R51=$R/5-1_s3_menu_v2_$D  R52=$R/5-2_beguard_$D  R53=$R/5-3_s3_menu_v2_off_$D
export S54=$R/5-4_s3_stage1_$D
# Section 6: controllers
export C0=$R/6-0_v3_constants_$D  C=$R/6-2_main_rl_$D
export E=$R/6-3_rl_eval_s3_$D     L=$R/6-4_rl_lag_$D   RR=$R/6-5_rl_rule_$D
export S2=$R/6-7_s2_rl_$D
export M=$R/6-8_capture_mech_$D2  S=$R/6-8_capture_sel_$D2  C69=$R/6-9_dqn_nohuber_$D2
export P610=$R/6-10_retrain_eval_$D2  U=$R/6-11_rule_m1_$D2  OF=$R/offline_dqn_loss_fit_$D2
# not reported in the paper (Section 9 of this guide): 3GPP traffic, two BSSs
export T=$R/7-1_s3_tr38838_$D        F72=$R/7-2_rl_eval_s3_tr_$D
export TJ=$R/7-3_s3_tr38838_jitter_$D  TR=$R/7-4_s3_tr38838_r20_$D
export C75=$R/7-5_main_tr_rl_$D      RT=$R/7-6_rl_eval_s3_trt_$D
export O=$R/8-1_obss_static_$D
# frequently used inputs
export EF=$P4/summary.json            # summary of step P-4
export S3SEL=$S54/msdu160/selection   # 160 B selection records of step 5-4
```

The main output files are located as follows.

```
experiments/results/std16/
  P-6_main_1144_20261123/main_1144_calibrate_psrc_unlimited.csv   Section 3.1 calibration
  4-1_default_inefficiency_20261123/{comparisons.csv, interactions.csv, summary.md, n16_vo4_msdu16000/runs.csv, ...}
  4-2_off_arrival_confirm_20261123/main/summary/{summary.md, summary.json, items.csv}
  4-3_cwds_be_nopedca_20261123/main/summary/...       4-4_cwds_screen_20261123/main/{summary, summary45}/...
  4-5_cwds_followup_20261123/main/summary/...         4-5_group_completion_20261123/summary.md
  4-6_cwds_be5_20261123/main/summary/...
  5-1_s3_menu_v2_20261123/main/summary/...   5-2_beguard_20261123/main/summary/...
  5-3_s3_menu_v2_off_20261123/main/summary/{summary.md, summary.json, items.csv}
  6-0_v3_constants_20261123/{derivation.md, derivation.json}
  6-2_main_rl_20261123/main_{tabq,dqn}_s{1..10}/{config.json, final.json|final.npz, per-round checkpoint folder, validation.csv, curve.csv, ...}
  6-3_rl_eval_s3_20261123/summary/{summary.md, summary.json, capture.csv, rl_items.csv}
  6-4_rl_lag_20261123/summary/lag_capture.csv         6-5_rl_rule_20261123/summary/rule_capture.csv
  6-8_capture_mech_20261126/summary/summary.md        6-8_capture_sel_20261126/summary/summary.md
  6-10_retrain_eval_20261126/summary/summary.md       6-11_rule_m1_20261126/summary/summary.md
  offline_dqn_loss_fit_20261126/{summary.md, per_policy.csv}
  7-2_rl_eval_s3_tr_20261123/summary/generalization.{md,json,csv}
  7-6_rl_eval_s3_trt_20261123/summary/generalization.json
  _figures/   figures (Section 8)
```

The summary files that the runners write (`summary.md`, and the text inside some JSON files) are in Korean. This
guide locates their parts by section number (for example "section 2 of `summary.md`") or, where the headings are not
numbered, by the first words of the heading as they appear in the file (for example `## C —`). The column headers of
the CSV files and the JSON field names are in English.

---

## 5. Computational cost

Wall-clock times measured in the original runs (number of workers in parentheses). The measuring machine differed
between steps, so use the values only as an order of magnitude. More workers reduce the time almost proportionally.
"(est.)" marks values estimated from the number of runs and the throughput of similar steps.

| Step | Runs | Wall clock (workers) | Paper item |
|---|---:|---|---|
| P-6 calibration | 72 | about 2 min | Section 3.1 |
| P-7 0932 configuration check | 60 | about 5 min | Not reported (Section 9) |
| P-1 static grid | 864 | 18 min (PyPy 5) | Input |
| P-2 density grid | grids for four VO counts + cross-check | about 34 min (6) | Input |
| P-3 independent seeds | 375 | about 13 min | Reproduction check of 4-1 |
| 4-1 default re-evaluation | 720 | 21 min (6) | Table 3 |
| P-4 burst and spread arrival | 153 | about 25 min (est.) | Input |
| 5-4 S3 stage 1 | 600 | 1.5–2 h (est., PyPy) | Input (gate of 4-4) |
| P-5 spread-arrival S3 | selection + evaluation | about 12 min (est., 8 or fewer) | Input (gate of 5-1) |
| 4-4 CWds screening | 524 | 53 min (11) | Table 2, Fig. 3, Sections 4.2 and 4.3 |
| 4-5 CWds follow-up | 124 | 15 min | Section 4.2 |
| 4-5b frame completion | recomputation | 1 min | Not reported (Section 9) |
| 4-6 BE AIFSN 5 | 164 | 18 min | Section 4.2, Fig. 3 |
| 4-3 BE AIFSN with P-EDCA disabled | 55 | 7 min | Section 4.2, Fig. 3 |
| 4-2 arrival pattern | 40 | 5 min (11) | Section 4.1 |
| 5-1 headroom, K = 12 | 460 | 1.3–1.6 h (est.) | Section 5.3 |
| 5-2 BE-protected variant | 16 | a few minutes | Sections 5.1 and 5.3 |
| 5-3 headroom, K = 13 | 28 | a few minutes | Table 4 |
| 6-0 observation constants | recomputation | under 1 min | Table 5 |
| 6-2 RL training | 20 (TabQ 10, DQN 10) | DQN 77–92 min each (10 PyPy workers), TabQ about 1.3 h each (est.) | Tables 5 to 8, Sections 6.5 and 6.6 |
| 6-3 RL evaluation | 202 | 1,459 s (10) | Table 6, Sections 6.3 and 6.4 |
| 6-4 delayed oracle | 20 | 130 s | Section 6.3 |
| 6-5 rule baseline | 20 | 155 s | Table 6, Section 6.3 |
| 7-1 3GPP headroom | 273 | 35–50 min (est.) | Not reported (Section 9) |
| 7-3 3GPP jitter | 117 | 35 min (4) | Not reported (Section 9) |
| 7-4 3GPP 20 Mb/s | about 275 | 50–60 min (est.) | Not reported (Section 9) |
| 7-2 3GPP evaluation | 244 | about 30 min (est., 246 s for the rule part) | Not reported (Section 9) |
| 7-5 3GPP training | 6 | DQN about 2 h each, TabQ about 1.75 h each | Not reported (Section 9) |
| 7-6 3GPP evaluation of trained policies | 64 | 375 s | Not reported (Section 9) |
| 8-1 two BSSs | 159 | about 1 h 45 min (10) | Not reported (Section 9) |
| 6-7 earlier two-phase S2 RL | 2 trainings + evaluation | evaluation 197 min (8), oracle 2.3 min | Not reported (Section 9) |
| 6-8 entry mechanism | 120 | about 4 min | Table 7 |
| 6-8 validation-selected policies | 602 | about 65 min | Section 6.6 |
| Offline DQN loss fit | no simulation | 235 s (CPython) | Section 6.6 |
| 6-9 DQN retraining | 10 | 20–53 min each (`--tick-accel`) | Section 6.6 |
| 6-10 retraining evaluation | 202 | about 8 min | Sections 6.5 and 6.6 |
| 6-11 count-based rule | 66 | about 4 min | Table 8 |

In total, runs other than training take about 12–16 h, and RL training (6-2, 7-5, 6-9) about 45 job-hours. The
training runs are independent and can be split across several machines or processes (but each DQN run stays in one
environment from start to end).

---

## 6. Master mapping of paper items

Paths in the "Where to read" columns use the variables of Section 4. Definition rows point to code constants.

### 6.1 Tables

| Paper item | Step | Script | Output file | Where to read |
|---|---|---|---|---|
| Table 1 Simulation setup: parameters, modeling assumptions, traffic, and seed sets | Definition | — | — | Timing, PHY, EDCA: `pedca_sim/config.py` `TimingConfig` (slot 9, SIFS 16, PIFS 25 µs, aRxPHYStartDelay `non_ht_rx_phy_start_delay` 20 µs), `PhyConfig` (MCS 7, 80 MHz, 2 SS, GI 0.8, `ppdu_model="uhr_mu"`; the 720.6 Mb/s rate and the UHR MU start delay come from `pedca_sim/phy.py`), `EdcaConfig` (`a_cwmin` 15, `a_cwmax` 1023, retry limit 7, BA 256). P-EDCA: `PedcaConfig` `ds_duration` (81 µs), `ds_cts_time` (44 µs). Model: `vo_mac_header_bytes` (30 B) in `pedca_sim/config.py`. BE TXOP, AP CWmax, VO interval: `pedca_sim/scenarios.py` `intel_1144_config` and `_VO_PERIOD_MIN_US`, `_VO_PERIOD_MAX_US`, `_BE_TXOP_SPAN_US`, `_AP_BE_CWMAX`. VO split and spread arrival: `experiments/burst_spread_inputs.py` `FRAGMENT_BYTES`, `SPREAD_OFFSETS_US`. Seed rows: the code constants in the table of Section 2 |
| Table 2 Configuration menu (K = 13) and candidates compared in the default evaluation | Definition (screening in 4-4) | `pedca_sim/agent/menu.py`, `experiments/default_inefficiency.py` | — | Menu: `MENU_V3`, `MENU_V3_BE`, `MENU_V3_BE_OFF`. Candidates of the lower block: `experiments/default_inefficiency.py` `CANDIDATES`. Screening evidence for A5: `$R44/main/summary45/summary.md` |
| Table 3 Worst VO STA p95 of the default and gains of the fixed candidates over the default in the 18 default-evaluation conditions | 4-1 | `default_inefficiency.py` | `$R41/comparisons.csv`, `$R41/interactions.csv` | Conditions: `experiments/default_inefficiency.py` `STANDARD_CELLS`, committed plan `experiments/plans/default_inefficiency/plan.json`. Rows of `comparisons.csv` whose `reference` is the default `a2_cw7-7_ds0_p1_q2`: `reference_p95_us_mean` (A0 p95), `default_gain_pct` (gain %), `delta_reference_us_ci95_low` and `delta_reference_us_ci95_high` (asterisk when the interval excludes 0). Threshold interaction column: `interactions.csv` `p95_interaction_us_mean`, `p95_interaction_us_ci95_low`, `p95_interaction_us_ci95_high`, `p95_interaction_ci_excludes_zero`. Bold best candidate: `best_label` of panel `a` in `$R/_figures/fig4_best_map.json` |
| Table 4 Headroom in the switching scenarios | 5-3 (+5-1, 5-2) | `s3_menu_v2_off.py` | `$R53/main/summary/summary.json`, `summary.md`, `items.csv` | `variants.beguard.k15.comparison` in `summary.json`; section 6 of `summary.md` (subsection `### BE 보호 판`, columns K13). P0 values: rows `P0` of `items.csv` (`p95_mean_us`). Rk: `relative_regret_vs_p2_pct` of the `P1star` rows |
| Table 5 Parameters of the RL controllers | Definition + 6-0 | `train_menu_rl.py`, `menu_rl_constants.py` | `$C0/derivation.md`, `$C/main_*_s*/config.json` | `pedca_sim/agent/menu_rl.py` `V3_EDGES`, `FEATURE_CENTER_V3`, `FEATURE_SCALE_V3`, `V3_Q_INIT_TABQ`; defaults shown by `train_menu_rl.py --help` (`--gamma`, `--eps-*`, `--dqn-*`, `--huber-delta`); training arguments in Section 7.18 |
| Table 6 Delay, capture rate, and BE successful bytes by policy in SVO | 6-3, 6-5 | `rl_capture.py`, `rl_rule_capture.py` | `$E/summary/{summary.json, summary.md, capture.csv}`, `$RR/summary/{summary.md, rule_capture.csv}` | RL: rows `beguard`, `S3a` of `capture.csv` (`rl_mean_us`, `capture_pct`, `capture_low`, `capture_high`; `p1star_mean_us`, `p2_mean_us`). Rule: `rule_capture.csv` (`rule_mean_us`, `rule_capture_pct` and its interval). P0: P0 column of the section `## RL − P0` of `$E/summary/summary.md`. BE column: row `whole` of the section `## BE 비용` of `$E/summary/summary.md` (P1*, P2 and RL) and of `$RR/summary/summary.md` (rule) |
| Table 7 Interval delay by low-density item and switching delay | 6-8 mechanism | `rl_capture_followup.py` | `$M/summary/summary.md` | Table under `## 구간별 L 평균` (schedules `M6-d0`, `M6-d500`, `M1-d0`, `M1-d500`, `P1star`, `P0`; BE column on the right). Headroom on this set (+3.28 ms): `## 판정` |
| Table 8 Interval delay and BE successful bytes of the density-increase-aware rule | 6-11 | `rl_capture_followup.py` | `$U/summary/summary.md` | Table under `### 구간별 L 평균` (`rule-M1`, `rule-M6`, `P1star`, `M6-d0` = P2, `P0`, `M1-d500`); BE column: column `whole` under `### BE 성공 바이트` |

### 6.2 Figures

| Paper item | Step | Script | Output file | Data source |
|---|---|---|---|---|
| Fig. 1 Example of channel access with P-EDCA | — | Concept diagram (not in this repository) | — | No data |
| Fig. 2 Active STAs in SVO and SBE | Definition | `paper_a_figures.py --fig fig_scenarios` | `fig_scenarios.pdf` | Code only (interval definitions in `spec.py`; `EPISODE_US`, `WARMUP_US`, `DECISION_US`, `OBS_WINDOW_US`, `PHASE_COMPOSITIONS` in `eval_menu_rl_s3.py`) |
| Fig. 3 Best fixed configuration in the nine static conditions | 4-4, 4-6, 4-3 (checked against 5-3) | `--fig fig4_best_map --compact` | `fig4_best_map.pdf` | `$R44/main/summary45/items.csv`, `$R46/main/summary/items.csv`, `$R43/main/summary/items.csv`, checked against `$R53/main/summary/summary.json`. The compact figure draws `b.conditions[].beguard` of `fig4_best_map.json`. Panel `a` of the same JSON (from `$R41/<cell>/runs.csv`) is not drawn but supplies two statements of Section 4.2 (Section 6.3 below) |

### 6.3 In-text numbers

Numbers of the abstract and the conclusion are listed with the section where they are derived.

| Location | Number | Step | Where to read |
|---|---|---|---|
| Abstract, 1, 4.1, 4.2, 8 | Default not distinguishable from OFF in 12 of 14 mixed conditions; significantly lower than OFF only in VO4-BE12-16kB and VO8-BE8-160B | 4-1 | `$R41/comparisons.csv`, rows with `candidate` `nopedca_be3` and `reference` `a2_cw7-7_ds0_p1_q2`: `delta_reference_us_ci95_low`, `delta_reference_us_ci95_high` (OFF column of Table 3) |
| Abstract, 1, 4.1, 8 | Two configurations (A2 and A3) reduce the worst VO STA p95 by 7–24% in all 14 mixed conditions; A2 7.0–24.1% | 4-1 | `$R41/comparisons.csv` `default_gain_pct` and the CI of the rows `a2_cw3-7_ds0_p4_q1` (A2) and `a2_cw1-3_ds0_p4_q1` (A3) against the default |
| Abstract, 6.7, 8 | Count-based rule: 3.20 ms below P1*, capture +84.9 [+73.8, +96.1]% | 6-11 | `$U/summary/summary.md`, `## 주 가설` and `### 짝 차이 (ms)` (row `rule-M1 - P1star`) |
| 2.1, Table 1 | Defaults and encoding ranges of P-EDCA; 81 µs | Definition | `pedca_sim/config.py` `PedcaConfig` (docstring ranges; defaults `aifsn=2`, `cwmin=cwmax=7`, `cwds=0`, `psrc_threshold=1`, `qsrc_threshold=2`, `ds_duration`, `ds_cts_time`) |
| 2.2, 6.2 | Preceding 1 s window; ten training seeds | Definition | `OBS_WINDOW_US` (`experiments/eval_menu_rl_s3.py`, `experiments/menu_rl_constants.py`); Section 2 |
| 3.1 | Calibration: P-EDCA p99 1.8–2.0 times the value reported in [22] | P-6 | `$P6/main_1144_calibrate_psrc_unlimited.csv`: seed mean of `vo_pooled_p99_us` for `mode=ds` per `num_sta`, divided by the P-EDCA p99 reported for one BSS with 160 B frames in reference [22] of the paper (slide 7: 4.67, 4.85, 4.95, 5.13, 5.32, 5.49 ms for 5, 8, 9, 12, 13, 16 STAs). The ratios are 1.80–1.98. Commands: Sections 7.1 and 7.25 |
| 3.2 | 18 conditions of 5 s; 909 µs spread interval; 96 Mb/s for 12 VO STAs | Definition | `STANDARD_CELLS` and `EPISODE_US` in `experiments/default_inefficiency.py`; `SPREAD_OFFSETS_US`; 12 × 8 Mb/s (Table 1) |
| 3.3, Fig. 2 | 18 s scenarios, 1 s warm-up, 6 s intervals, 500 ms decisions, up to 24 STAs | Definition | `EPISODE_US`, `WARMUP_US`, `DECISION_US`, `PHASE_COMPOSITIONS` in `experiments/eval_menu_rl_s3.py`; `S3A_DEFAULT_PHASES`, `S3B_DEFAULT_PHASES` |
| 3.4 | MSDU selection window [1 s, 18 s − 9,090 µs) for 16,000 B static comparisons | Definition | `experiments/burst_spread_measure.py` (cohort `warmup_us <= epoch_us < episode_us - 9090`) |
| 3.5 | t values 2.776 (five seeds) and 4.303 (three seeds) | Definition | `T95` in `experiments/paper_a_figures.py`; the same values are printed in each summary |
| 4.1 | Eight candidates, 720 runs | 4-1 | `experiments/default_inefficiency.py` `CANDIDATES`; first lines of `$R41/summary.md` |
| 4.1 | Threshold interaction significantly negative in seven mixed conditions | 4-1 | `$R41/interactions.csv`: rows with `p95_interaction_ci_excludes_zero` true and negative `p95_interaction_us_mean` among the conditions with BE STAs |
| 4.1 | Rank reversal in VO12-BE12-16kB: burst 9.54 vs. 8.88 ms, spread 15.65 vs. 24.17 ms (35.2% gain), BE ratio 0.976; OFF faster under both patterns without BE STAs | 4-2 | `$R42/main/summary/summary.md`, section 1 (seed 4–8 columns; rows `16000B-vo12_be12-*` and `16000B-vo12_be0-*`) and section 2 (BE ratio) |
| 4.2 | A5 improved on A0 in VO12-BE12-16kB and VO12-BE0-16kB (spread); both reproduced on the re-measurement set | 4-4, 4-5 | `$R44/main/summary45/summary.md` (`## 조건별 메뉴 최선`); `$R45/main/summary/summary.md`, section `## C —`, rows C1 and C2 (classification `재현` = reproduced) |
| 4.2 | In the other seven conditions A5 did not beat the best of A0–A4 | 4-4 | `$R44/main/summary45/summary.md`, `## 조건별 메뉴 최선` |
| 4.2 | BE AIFSN 5: p95 lower by 14.5–40.6% in five of six mixed conditions, BE bytes 0.74–1.03 times | 4-6 | `$R46/main/summary/summary.md`, section 1 (gain % and BE ratio columns) |
| 4.2 | VO12-BE12-16kB spread: BE TXOP attempts 50–273 → 0.3–1.0, BE bytes 0.00–0.06 times | 4-6 | `$R46/main/summary/summary.md`, section 1, rows `16000B-vo12_be12-spread` |
| 4.2 | 0.019 with P-EDCA disabled | 4-3 | `$R43/main/summary/summary.md`, section 2 (BE ratio of OFF+BE5 to OFF+BE3) |
| 4.2 | In the other five BE conditions BE AIFSN 5 reduced tail delay similarly with and without P-EDCA | 4-3 | `$R43/main/summary/summary.md`, section 3 (interaction Δ_on − Δ_off) |
| 4.2 | OFF lowest in VO12-BE12-16kB and VO12-BE0-16kB (spread), distinguishable from the second-ranked item | 4-3, 4-4, 4-6 | `$R/_figures/fig4_best_map.json`, `b.conditions[]` of the two conditions (`beguard` and `delay`, `hatched` false) |
| 4.2 | With 12 BE STAs, OFF, A5 and A0: 15.31, 18.45, 25.71 ms | 4-3, 4-4 | `$R43/main/summary/summary.md` section 1 (OFF+BE3 and M4 columns); `$R44/main/summary45/items.csv` (`a2_cw7-7_ds2_p4_q1`, `mean_us`) |
| 4.2 | A2 lower than OFF by 1.65–2.09 ms in the other five conditions with BE and BE AIFSN 3 | 4-3, 4-4 | Same-seed differences of `$R44/main/summary45/items.csv` (A2) and `$R43/main/summary/items.csv` (OFF+BE3); command in Section 7.25 |
| 4.2 | Default evaluation: reduced-CW candidate (A2, A3 or the AIFSN 1 candidate) first in all 14 mixed conditions; the two leading candidates not distinguishable in any of the 18 conditions | 4-1 | `$R/_figures/fig4_best_map.json`, panel `a`, `cells[]`: `best_label` and `hatched` (true in all 18) |
| 4.3 | 13 items; screening rule (10% delay cut, 90% of BE bytes); A5 qualified | 4-4 | `$R44/main/summary45/summary.md`, `## 규칙` and `## 결과` |
| 5.1 | BE protection threshold 0.9 | 5-2 | `$R52/main/summary/summary.md`, section 2 (items marked ✗ are excluded) |
| 5.3 | Only the three intervals of 16,000 B SVO met the criterion (Table 4) | 5-3 | `$R53/main/summary/summary.md`, section 6, subsection `### BE 보호 판`, column K13 |
| 5.3 | Reselecting without OFF left the density-increase interval below the criterion | 5-2, 5-3 | Same table, column K12 (or `$R52/main/summary/summary.md`, section 5) |
| 5.3 | A2 best for VO4-BE12-16kB in the BE-protected static selection | 5-3 | `$R53/main/summary/summary.md`, section 2 |
| 5.3 | Cross costs +91.28 ms (A2 vs. OFF, VO12-BE12-16kB), +0.86 ms (A5 vs. A2, low density), +3.15 ms (A5 vs. OFF, high density) | 5-3 | `$R53/main/summary/summary.json`, `selection.beguard.16000.static_mean_us`; command in Section 7.25 |
| 5.3 | BE successful bytes lower than P0 by 5.78% (P1*) and 23.14% (P2) | 5-3 | `$R53/main/summary/summary.md`, section 7, BE-protected 16000 B `S3a` row `[1 s, 끝)` |
| 5.3 | 160 B: Rk below 10% in all six intervals (at most 6.0%) | 5-3 | `$R53/main/summary/items.csv`, `P1star` rows with `variant` `beguard`, `menu` `k15`, `payload` 160: `relative_regret_vs_p2_pct` |
| 6.1 | Rule threshold 8; rule items A2 and OFF | 6-5 | `experiments/eval_menu_rl_s3.py` `RULE_THRESHOLD`, `RULE_COUNT_KEY`; items read by `plan-rule` (Section 7.20) |
| 6.2, Table 5 | 0.5 s decisions, 8 s episodes, five evaluation runs per policy, ten training seeds | Definition | `config.json` of each training run; `EVAL_SEEDS` |
| 6.3 | Density-increase capture −71.1% (DQN), −76.3% (TabularQ) with CIs | 6-3 | `$E/summary/capture.csv`, rows `ALL` of `p2-vo12-be12` (`beguard`) |
| 6.3 | Delay differences from P0: −3.27 and −3.09 ms (CIs include 0) | 6-3 | `$E/summary/summary.md`, section `## RL − P0`, rows `p2-vo12-be12` |
| 6.3 | Positive capture for 4 of 10 DQN and 7 of 10 TabularQ policies | 6-3 | `$E/summary/capture.csv`, per-policy rows of `p2-vo12-be12` (`capture_pct` > 0) |
| 6.3 | P2 delayed by 0.5 s or 1 s: 24.10 ms (+7.97 ms vs. P2) or 51.28 ms; neither RL controller distinguishable from P2 delayed by 0.5 s | 6-4 | `$L/summary/summary.md`, rows `p2-vo12-be12` (0.5 s and 1 s); `$L/summary/lag_capture.csv` (`p2lag_mean_us`, `switch_delay_effect_*`, and `rl_minus_delayed_*` of the `ALL` rows) |
| 6.3 | Rule: switch to OFF at 6.5 s, capture −132.1%, +4.54 [+0.72, +8.35] ms vs. P1* | 6-5 | `$RR/summary/rule_capture.csv` (`rule_capture_pct`, `rule_minus_p1star_*`); switching instants: section `## S3a 행동 순서` of `$RR/summary/summary.md` |
| 6.3 | Reaction timing: majority of RL decisions choose OFF first at 7.0 s and re-enable P-EDCA first at 12.5 s; the rule at 6.5 s and 13.0 s | 6-3, 6-4, 6-5 | `$R/_figures/fig_boundary_actions.json`, `key_times_S3a` (`vo4_to_vo12_first_off_majority_s`, `vo12_to_vo4_first_on_majority_s`); the figure itself is not in the paper (Section 8) |
| 6.3 | Low density: DQN −0.44 [−0.69, −0.19] ms vs. P2 in the first interval and not distinguishable in the last; TabularQ +0.59 and +0.79 ms above P2; rule +63.9% in the last interval | 6-3, 6-5 | `$E/summary/capture.csv` (`diff_p2_mean_us`, `diff_p2_low_us`, `diff_p2_high_us`); `$RR/summary/rule_capture.csv` |
| 6.4 | P1* 5.8% fewer BE bytes than P0; P2, rule and DQN more than 20% fewer | 6-3, 6-5 | Row `whole` of the section `## BE 비용` of `$E/summary/summary.md` and `$RR/summary/summary.md` |
| 6.4 | AGILE LOW L 4.48 and 4.52 ms; BE 26.7% (AGILE LOW) and 2.5% (AGILE HIGH) fewer than P0 | 6-3 (from 5-1) | `$E/summary/summary.md`: column `P0 / AGILE-LOW / AGILE-HIGH` of the section `## RL − P0` and the `LOW/HIGH` values of row `whole` in `## BE 비용`. AGILE modes: `AgileMode` (`pedca_sim/config.py`), `AGILE_EXPECTED` (`experiments/cwds_screen.py`) |
| 6.5 | Validation every five rounds from round 20 to 80 (13 points) | 6-2 | `--validate-every 5`; `$C/main_*_s*/validation.csv` |
| 6.5 | Median largest change between consecutive validation values: 20.8 ms (TabularQ), 10.2 ms (DQN); about six and three times +3.44 ms | 6-2 | `$C/main_*_s*/validation.csv` (`phase2_worst_p95_us`, scenario `S3a`, seed mean per round); command in Section 7.25. The DQN values also appear in the 6-2 columns of the table under `## 보고만 — 검증 곡선` in `$P610/summary/summary.md` |
| 6.5 | Spearman correlations +0.88 (TabularQ) and +0.89 (DQN) between round-80 validation delay and final-policy evaluation delay | 6-2, 6-3 | `$C/main_*_s*/validation.csv` (round 80) and `$E/summary/rl_items.csv` (`worst_vo_p95_us`, `S3a`, `p2-vo12-be12`); command in Section 7.25 |
| 6.6 | Set-1 headroom +3.28 ms; −9.25 [−11.33, −7.18] ms (A5 vs. A2, both 0.5 s late); −0.04 [−0.55, +0.47] ms (A5 late vs. P2) and +9.21 ms (A2 late vs. P2); the two pre-specified limits; 0.75–0.80 ms at low density | 6-8 mechanism | `$M/summary/summary.md`, `## 판정` (h, H1, H2 with its limits, H3) and `## 짝 차이 대 M6-d0` |
| 6.6 | 133 training episodes from VO4-BE12 to VO12-BE12 (first DQN seed); 4 capable STAs and 4.8 ms at the switch, 12 and 39.5 ms at the next decision | 6-2 | `$C/main_dqn_s1/episodes.csv` (`scenario`) and `transitions.csv` (`composition`, `s2_active_pedca`, `s2_worst_p95_us`); command in Section 7.25 |
| 6.6 | Rewards of the five BE AIFSN 5 items at steady low density; discounted returns by family at the density increase | 6-2 | One-off analysis without a script (Section 11) |
| 6.6 | Item held at the density-increase instant: A2 or A3 family in 19 of 50 DQN runs (38%) and 5 of 50 TabularQ runs (one A3, four A3+BE5) | 6-3 | `$E/tasks/eval-*-S3a-*.json`, `result.decisions` entry with `start_us` 6000000; command in Section 7.25. The DQN count also appears in the row `19–23`, `6-2 마지막` of the table under `## 보고만 — 행동` in `$P610/summary/summary.md` |
| 6.6 | Minimum reward −30.5 | 6-2 | `$C/main_dqn_s*/transitions.csv` (`reward`); command in Section 7.25 |
| 6.6 | Offline refit: share of low-density states ranking an A2- or A3-family item first, 30.0% → 0.0% | Offline fit | `$OF/summary.md`, `## 탐침 전체(step 3–7)`, rows `replay` `A` and `B`, column `약함 %` (weak = A2 and A3 families) |
| 6.6 | Retrained DQN: no A2 or A3 family at the increase, sometimes A4 or A1 family; capture CI includes 0; paired change +79.7 [−8.8, +168.2] percentage points | 6-9, 6-10 | `$P610/summary/summary.md`: `## 주 가설`; row `p2-vo12-be12` of the seed 40–49 table (column `짝 차이 포착률 %p`); table under `## 보고만 — 행동` (`0/74/26`: weak, less vulnerable, other = A4 and A1 families) |
| 6.6 | Post hoc validation-based selection: DQN +125 [+40, +210] percentage points; no positive capture for TabularQ | 6-8 selection | `$S/summary/summary.md`, `### p2-vo12-be12`, rows `dqn` and `tabq` `선택 − 마지막` (selected − last) and `selected` |
| 6.7 | Set-2 headroom +3.76 ms; −3.20 [−4.14, −2.25] ms vs. P1*, −13.04 [−24.50, −1.58] ms vs. the original rule, +0.57 [+0.13, +1.00] ms vs. P2 | 6-11 | `$U/summary/summary.md`, `## 주 가설`, the list under `## 보고만` and `### 짝 차이 (ms)` |
| 6.7 | Switch to OFF at 6.5 s on all ten seeds, matching the A5 schedule delayed by 0.5 s | 6-11 | `$U/summary/summary.md`, `### 결정 시각별 행동` and row `rule-M1 - M1-d500` |
| 6.7 | Low-density delay 0.9–1.1 ms above P2; BE 6.1% (rule) and 6.8% (P1*) fewer than P0 | 6-11 | `$U/summary/summary.md`, row `rule-M1 - M6-d0` of `### 짝 차이 (ms)`; column `whole` of `### BE 성공 바이트` |

The steps P-1, P-2, P-3 (reproduction check of 4-1), P-4, P-5 and 5-4 are inputs or gates only; no number of the paper
is read from them directly.

---

## 7. Step-by-step execution in dependency order

Set the variables of Section 4 first. Each step lists its **inputs**, its **gate** (what to check before moving on),
its **outputs** and the **paper items** it feeds. All flags of every command were checked against the `--help` of
the script. Steps that produce only results not reported in the paper are in Section 9.

Dependency summary (all steps, including those of Section 9):

```
P-6, P-7, 6-7                 (independent)
P-1 → P-2
P-3 → 4-1
P-4 → P-5
P-3 → 5-4
P-4, 5-4 → 4-4 → 4-5 → 4-5b
4-4, 4-5 → 4-6 → 4-3 → 4-2
P-5, 5-4 → 5-1 → 5-2 → 5-3 (also needs 4-3)
5-1 → 6-0 → 6-2 → 6-3 → 6-4, 6-5
5-1, 5-3 → 7-1 → 7-3, 7-4 ; 6-2, 6-3, 6-5, 7-1 → 7-2 ; 6-0 → 7-5 → 7-6
5-x → 8-1
6-3, 6-4 → 6-8 mechanism → 6-8 selection ; 6-2 → offline fit ; 6-0 → 6-9 → 6-10 ; 6-3, 6-4, 6-5 → 6-11
```

Steps P-7, 6-7, 7-1 to 7-6 and 8-1 feed no item of the paper; their commands are in Section 9.

### 7.1 Step P-6: simulator calibration (Section 3.1)

- Inputs: none.
- Gate: none (independent calibration runs).

```bash
mkdir -p $P6
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --out $P6/main_1144_calibrate.csv
$PY experiments/main_1144.py --mode calibrate --sim-time-s 5 --seeds 1,2,3 --jobs $W --psrc-unlimited \
    --out $P6/main_1144_calibrate_psrc_unlimited.csv
# calibration values of Section 3.1 (ms): mode=ds is P-EDCA, mode=vo is EDCA
$CPY -c "import csv,collections as c; d=c.defaultdict(list)
for r in csv.DictReader(open('$P6/main_1144_calibrate_psrc_unlimited.csv')): d[(r['mode'],int(r['num_sta']))].append(float(r['vo_pooled_p99_us']))
print({k: round(sum(v)/len(v)/1000, 2) for k, v in sorted(d.items())})"
```

- Outputs: two CSV files. The paper uses only the file without a PSRC limit.
- Paper item: the calibration paragraph of Section 3.1. The ratio to the reported values (1.8–2.0) is computed in Section 7.25.
  The values printed by the one-line command above are listed in Section 9.10.

### 7.2 Step P-1: static grid (input)

```bash
$PY experiments/oracle_grid.py --coarse --workers $W --out $P1
$CPY experiments/rerun_chain.py stamp --step P-1 --output $P1
```

- Outputs: grid run records. They are the source data for re-selecting the menu candidates from scratch (the
  preliminary selection-set runs mentioned in Section 4.3).

### 7.3 Step P-2: density grid (input)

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

- Gate: `check` confirms the same simulator timing as P-1.

### 7.4 Step P-3: independent-seed re-measurement (for the reproduction check of 4-1)

```bash
$CPY experiments/density_seed48.py plan
$PY  experiments/density_seed48.py run --out $P3 --workers $W
$CPY experiments/rerun_chain.py stamp --step P-3 --output $P3 --probe --bind-manifest $P3/run_manifest.json
```

- Outputs: 15 cells × 25 rows (375 rows) and `run_manifest.json`.

### 7.5 Step 4-1: re-evaluation of the default (Table 3)

- Input: P-3.
- Gate: `reproduce` confirms that the 375 rows of 4-1 that match P-3 are **exactly identical**.

```bash
$CPY experiments/default_inefficiency.py plan
$PY  experiments/default_inefficiency.py run --out $R41 --workers $W
$CPY experiments/default_inefficiency.py summarize --out $R41
$CPY experiments/rerun_chain.py stamp --step 4-1 --output $R41 --probe --bind-manifest $R41/run_manifest.json
$CPY experiments/rerun_chain.py check --step 4-1 --new $R41 --reference $P3
$CPY experiments/default_inefficiency.py reproduce --out $R41 --reference $P3
```

- Outputs: `comparisons.csv`, `interactions.csv`, `summary.md`, `reproduction.json`, cell folders (`n16_vo4_msdu16000/runs.csv` and so on, 720 runs).
- Paper items: Table 3, Sections 4.1 and 4.2 (via panel `a` of `fig4_best_map.json`, Section 8).

### 7.6 Step P-4: burst and spread arrival (input)

- The output subfolder must be named `mini-main` (later steps look up the raw records by this name).

```bash
$CPY experiments/burst_spread.py plan --plan $P4/plan.json
IDS=$(for i in $(seq 0 152); do printf 'task-%03d,' $i; done); IDS=${IDS%,}
$PY  experiments/burst_spread.py run --plan $P4/plan.json --output $P4/mini-main --host-id mini-main --task-ids "$IDS" --workers $W
$CPY experiments/burst_spread.py summarize --plan $P4/plan.json --inputs $P4/mini-main --output $P4/summary.json
$CPY experiments/rerun_chain.py burst-spread-seal --root $P4
$CPY experiments/rerun_chain.py stamp --step P-4 --output $P4
```

- Output: `summary.json` (later `$EF`). Gate input of 4-4 and P-5.

### 7.7 Step 5-4: S3 stage 1 (input)

- Inputs: `run_manifest.json` of P-3, and `$S54/approval.json`, which records the selection fixed in advance.
- `approval.json` was created with a tool outside this repository (**to be confirmed**, Section 11). Its format is
  defined by `verify_approval` in `experiments/s3_stage1.py`. It is canonical JSON (write it with `s3_stage1.atomic_json`) containing:
  - `plan_sha256`: the SHA-256 of the committed `experiments/plans/s3_stage1/plan.json`
  - the selection fixed in advance: scenarios `["S3a", "S3b"]`, primary metric `"maximum phase relative regret"`,
    P1* normalization reference `"selected composition three-seed mean p95"`, gate threshold `gate_threshold_pct` = 10
  - `gate_scope` = `[160]`, `absolute_ms_threshold` = `null`
  - `evidence`: the `path` (absolute) and `sha256` of the evidence file that records the selection above
  - `task_a_manifest`, `task_a_manifest_sha256`: the absolute path and SHA-256 of `$P3/run_manifest.json`

  The file is valid when `s3_stage1.verify_approval(<file>, s3_stage1.committed(s3_stage1.PLAN))` finishes without
  an exception. Paths are recorded as absolute paths, so the file is valid only on the machine where it was created.
  Run P-3 first in the same clone so that the lineage check passes.

- Gate: the evaluation plan written by `freeze-eval` must equal the committed `experiments/plans/std16/5-4_s3_stage1/msdu<N>/eval_plan.json`.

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

- Outputs: `$S54/msdu<N>/{selection, selection.json, summary.json}`. `$S3SEL` (the 160 B selection records) is a gate input of 4-4 and 5-1.

### 7.8 Step P-5: spread-arrival S3 (input)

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

- Gate: `prepare-static` checks the 150 static raw records of P-4 by SHA. `check` confirms the same timing.
- Eight or fewer workers are recommended (the condition of the original run).

### 7.9 Step 4-4: CWds screening and menu items (Table 2, Fig. 3, Sections 4.2 and 4.3)

- Inputs: `$EF` (P-4), `$S3SEL` (5-4).
- Gate: `--gate-first` runs only the gate tasks first, and `compat` confirms that they are byte-identical to the records with the same configuration in P-4 and 5-4.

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
# CPython cross-check (representative for static runs, 5 runs)
$CPY experiments/cwds_screen.py run --plan $R44/plan.json --output $R44/cpython --subset cpython-crosscheck --workers 5
$CPY experiments/cwds_screen.py crosscheck --plan $R44/plan.json --a $R44/main --b $R44/cpython \
     --subset cpython-crosscheck --report $R44/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 4-4 --output $R44/main --also $R44/main/summary --also $R44/main/summary45
```

- Outputs: `main/summary/`, `main/summary45/` (menu item decisions), `crosscheck.json` (the representative cross-check report used by later steps).
- Paper items: the screening of A5 (Section 4.3), the A5 and A0 values of Section 4.2, and the static data of Fig. 3.

### 7.10 Step 4-5: CWds follow-up, and step 4-5b: frame completion (Section 4.2)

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
# 4-5b (no new simulation)
$CPY experiments/group_completion.py summarize "${SCR[@]}" --followup-plan $R45/plan.json --followup-output $R45/main --summary-dir $GC
$CPY experiments/group_completion.py audit     "${SCR[@]}" --followup-plan $R45/plan.json --followup-output $R45/main --summary-dir $GC
```

- Gate: the gate tasks are byte-identical to the same tasks of 4-4.
- Paper item: Section 4.2, reproduction of the A5 effect on the re-measurement set (section `## C —` of `$R45/main/summary/summary.md`, rows C1 and C2).
- The last two commands (step 4-5b) and section `## B —` of the same summary produce results not reported in the paper (Section 9.9).

### 7.11 Step 4-6: menu items with BE AIFSN 5 (Section 4.2, Fig. 3)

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

- Paper items: the BE AIFSN 5 effects of Section 4.2 (section 1 of `$R46/main/summary/summary.md`) and the BE AIFSN 5 items of Fig. 3.

### 7.12 Step 4-3: BE AIFSN with P-EDCA disabled (Section 4.2)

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

- Outputs: `main/summary/{summary.md, items.csv}`. This step is also the source of the OFF static reference of 5-3.
- Paper items: the OFF values of Section 4.2 (15.31 ms, the BE ratio 0.019, the comparison with and without P-EDCA) and the OFF cells of Fig. 3. The full tables of this summary are described in Section 9.9.

### 7.13 Step 4-2: arrival pattern of the default and OFF (Section 4.1)

- The plan is the committed `experiments/plans/off_arrival_confirm/plan.json`.
- Gate: the gate tasks are byte-identical to the records of the same tasks in 4-5.

```bash
$CPY experiments/off_arrival_confirm.py plan
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W --subset gate
$CPY experiments/rerun_chain.py check --step 4-2 --new $R42/main --reference $R45/main
$CPY experiments/off_arrival_confirm.py compat --output $R42/main --reference $R45/main --reference-plan $R45/plan.json
$PY  experiments/off_arrival_confirm.py run --output $R42/main --workers $W
# CPython cross-check (small)
$CPY experiments/off_arrival_confirm.py run --output $R42/cpython --subset cpython-crosscheck --compat $R42/main/compat.json
$CPY experiments/off_arrival_confirm.py crosscheck --a $R42/main --b $R42/cpython --report $R42/crosscheck.json
$CPY experiments/off_arrival_confirm.py summarize --output $R42/main --d72-summary $R43/main/summary/summary.json \
     --crosscheck $R42/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 4-2 --output $R42/main --also $R42/main/summary
```

- Note: for the paper results the cross-check was recorded as omitted, based on the representative report of 4-4.
  The plan of this runner differs from the committed plan (it adds the lineage of the result folder), so to record
  an omission, write `off_arrival_confirm.output_plan(DEFAULT_PLAN, <results>/main)` as canonical JSON and pass it to
  `skip-crosscheck --plan`. With the actual cross-check above, this is not needed.
- Paper item: the rank reversal by arrival pattern in Section 4.1 (sections 1 and 2 of `$R42/main/summary/summary.md`, seed 4–8 columns).

### 7.14 Step 5-1: scenario headroom, menu K = 12 (Section 5.3)

- Inputs: P-5 (`static_reference.json`, `selection`), `$S3SEL`.
- Gate: the gate tasks are byte-identical to the records with the same configuration in P-5 and 5-4.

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
# CPython cross-check (representative for switching-scenario runs, 3 runs)
$CPY experiments/s3_menu_v2.py run --plan $R51/plan.json --output $R51/cpython --subset cpython-crosscheck --workers 3 \
     --compat $R51/main/compat.json --eval-plan $R51/main/eval_plan.json
$CPY experiments/s3_menu_v2.py crosscheck --plan $R51/plan.json --a $R51/main --b $R51/cpython --report $R51/crosscheck.json
$CPY experiments/s3_menu_v2.py summarize --plan $R51/plan.json --output $R51/main --crosscheck $R51/crosscheck.json
$CPY experiments/s3_menu_v2.py audit     --plan $R51/plan.json --output $R51/main --crosscheck $R51/crosscheck.json
$CPY experiments/rerun_chain.py stamp --step 5-1 --output $R51/main --also $R51/main/summary
```

- Paper items: the selection without OFF (Section 5.3), the static selection means used for the cross costs, and the AGILE HIGH and AGILE LOW runs used in Section 6.4.

### 7.15 Step 5-2: BE-protected variant (Sections 5.1 and 5.3)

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

### 7.16 Step 5-3: scenario headroom, menu K = 13 (Table 4)

- Inputs: 5-1, 5-2, 4-3 (OFF static reference).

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

- `--static-source decision72` is the name of the option "take the OFF static reference from the records of 4-3".
- Paper items: Table 4, Section 5.3, and the source of the headroom (P2) and rule items of Section 6.

### 7.17 Step 6-0: re-derivation of the observation constants (Table 5)

- Gate: exit code 0 means that the values re-derived from the 5-1 records equal the code constants (`V3_EDGES`,
  `FEATURE_CENTER_V3`, `FEATURE_SCALE_V3`). Exit code 1 means they differ (do not continue to training).

```bash
$CPY experiments/menu_rl_constants.py derive --check --source $R51 --out $C0
```

### 7.18 Step 6-2: main RL training (Section 6)

- Input: 6-0 passed. Run DQN in the fixed environment of Section 1.1 (numpy, single-threaded BLAS).
- The 20 runs are independent.

```bash
ARGS=(--scenario s3train --episodes 10 --rounds 80 --validate-every 5 --menu v3-be-off --q-init -24 --active-pedca capable)
for s in $(seq 1 10); do
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo tabq --seed $s --worker-python $PY --workers $W --out $C/main_tabq_s$s
  $CPY experiments/train_menu_rl.py "${ARGS[@]}" --algo dqn  --seed $s --worker-python $PY --workers $W --out $C/main_dqn_s$s
done
# if interrupted, rerun the same command with --resume
```

- Outputs: `config.json`, `final.json` (TabQ) or `final.npz` (DQN), per-round checkpoints (`round_*.json` or `round_*.npz`), `validation.csv`, `curve.csv`, `episodes.csv`, `transitions.csv`.
- Values of Table 5: `config.json` and the defaults of `train_menu_rl.py --help`. The policy of the last round (80)
  is evaluated (it is not selected by validation values).
- Paper items: all policies of Tables 6 to 8; Section 6.5 (validation records) and Section 6.6 (training records).

### 7.19 Step 6-3: RL evaluation (Table 6, Sections 6.3 and 6.4)

- Inputs: the 20 final policies of 6-2, 5-3 (`--k15`), 5-1 (`--k14`).
- `plan` reads the DQN `.npz` files, so run it with CPython with numpy.
- Gate: the gate tasks (P0 and P2 with seed 19) are byte-identical to the same records of 5-1 and 5-3.

```bash
CP=()
for s in $(seq 1 10); do CP+=(--checkpoint $C/main_tabq_s$s/final.json); done
for s in $(seq 1 10); do CP+=(--checkpoint $C/main_dqn_s$s/final.npz); done
$CPY experiments/eval_menu_rl_s3.py plan --out $E "${CP[@]}" --k15 $R53 --k14 $R51
$CPY experiments/eval_menu_rl_s3.py run --out $E --subset gate --workers 2 --python $PY
$CPY experiments/rerun_chain.py check --step 6-3 --new $E --reference $R53/main --reference $R51/main
$CPY experiments/eval_menu_rl_s3.py compat --out $E
$CPY experiments/eval_menu_rl_s3.py run --out $E --subset evaluation --workers $W --python $PY
# CPython cross-check (representative for RL evaluation)
$CPY experiments/eval_menu_rl_s3.py run --plan $E/plan.json --out $E-cpython --subset cpython-crosscheck --workers 2 \
     --python $CPY --compat $E/compat.json
$CPY experiments/eval_menu_rl_s3.py crosscheck --plan $E/plan.json --a $E --b $E-cpython
$CPY experiments/rl_capture.py summarize --out $E
$CPY experiments/rl_capture.py audit --out $E
$CPY experiments/rerun_chain.py stamp --step 6-3 --output $E --also $E/summary
```

- `--checkpoint` passes one policy file to evaluate (TabularQ `final.json`, DQN `final.npz`). The same applies in Sections 9.5, 9.6 and 9.8.
- `rl_capture.py summarize` reads `$E/crosscheck.json`. To omit the cross-check, give `--skip-crosscheck "<reason>"`.

### 7.20 Step 6-4: delayed oracle, and step 6-5: rule baseline (Table 6, Section 6.3)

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

- The rule items (the items to use at low and at high density) are read by `plan-rule` from the P2 schedule of the
  BE-protected variant of 5-3. To check them before measuring, call `eval_menu_rl_s3.rule_references(k15, k14)` and print the result.

### 7.21 Step 6-8: entry mechanism and validation-selected policies (Table 7, Section 6.6)

- Inputs: 6-3 (`--eval`), 6-4 (`--lag`), 6-2 (policy folders, `--checkpoint-root`). Uses follow-up diagnostic evaluation set 1 (seeds 40–49).
- Gate: the gate tasks are byte-identical to the same records of 6-3 and 6-4 (`compat`).

```bash
# entry mechanism (Table 7)
$CPY experiments/rl_capture_followup.py plan-mechanism --out $M --eval $E --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $M --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $M
$CPY experiments/rl_capture_followup.py run --out $M --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-mechanism --out $M
# validation-selected policies (Section 6.6)
$CPY experiments/rl_capture_followup.py select --eval $E --checkpoint-root $C
$CPY experiments/rl_capture_followup.py plan-selected --out $S --eval $E --checkpoint-root $C --tick-accel
$CPY experiments/rl_capture_followup.py run --out $S --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $S
$CPY experiments/rl_capture_followup.py run --out $S --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-selected --out $S --mechanism $M
```

- Giving `--dry-run` to each `plan-*` only reports the number of tasks.

### 7.22 Offline DQN loss fit (Section 6.6)

```bash
$CPY experiments/offline_dqn_loss_fit.py --runs-root $C --out $OF
```

- Refits only the loss function on the DQN transition records of 6-2, without simulation. Outputs `summary.md`, `summary.json`, `per_policy.csv`.

### 7.23 Step 6-9: DQN retraining without error clipping, and step 6-10: its evaluation (Section 6.6)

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

- `--huber-delta 1e9` effectively disables the gradient clipping of the Huber loss (default 1).

### 7.24 Step 6-11: count-based rule aware of the density increase (Table 8, Section 6.7)

- Evaluates the rule fixed in advance on follow-up diagnostic evaluation set 2 (seeds 50–59).

```bash
$CPY experiments/rl_capture_followup.py plan-rule --out $U --eval $E --rule-ref $RR --lag $L --tick-accel
$CPY experiments/rl_capture_followup.py run --out $U --subset gate --workers $W --python $PY
$CPY experiments/rl_capture_followup.py compat --out $U
$CPY experiments/rl_capture_followup.py run --out $U --subset main --workers $W --python $PY
$CPY experiments/rl_capture_followup.py summarize-rule --out $U
```

### 7.25 In-text numbers computed directly from the records

Some numbers of the paper have no dedicated summary script. The commands below reproduce them from the outputs of
the steps above (standard library only; run them after the steps they read).

Section 3.1, calibration ratio. The reported values are the P-EDCA p99 values for one BSS with 160 B frames in reference [22] of the paper (IEEE 802.11-24/0467r1, slide 7). The printed ratios are 1.80–1.98.

```bash
# Section 3.1: ratio of the P-EDCA p99 (mode=ds, no PSRC limit) to the value reported in [22]
$CPY - <<EOF
import csv, collections as c
reported = {5: 4.67, 8: 4.85, 9: 4.95, 12: 5.13, 13: 5.32, 16: 5.49}   # ms, P-EDCA p99 for one BSS, 160 B
d = c.defaultdict(list)
for r in csv.DictReader(open('$P6/main_1144_calibrate_psrc_unlimited.csv')):
    if r['mode'] == 'ds':
        d[int(r['num_sta'])].append(float(r['vo_pooled_p99_us']))
for n in sorted(d):
    ours = sum(d[n]) / len(d[n]) / 1000
    print(n, round(ours, 2), reported[n], round(ours / reported[n], 2))
EOF
```

Section 4.2, A2 minus OFF (both with BE AIFSN 3). The five conditions with BE STAs other than `16000B-vo12_be12-spread` give −1.65 to −2.09 ms, all with intervals that exclude 0.

```bash
# Section 4.2: A2 minus OFF (both BE AIFSN 3), same-seed pairs on the selection set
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

Section 5.3, cross costs (+91.28, +0.86 and +3.15 ms).

```bash
# Section 5.3: cross costs from the static selection-set means (BE-protected selection, 16,000 B)
$CPY - <<EOF
import json
s = json.load(open('$R53/main/summary/summary.json'))['selection']['beguard']['16000']['static_mean_us']
A2, A5, OFF = 'a2_cw3-7_ds0_p4_q1', 'a2_cw7-7_ds2_p4_q1', 'nopedca_be3'
print('A2 - OFF in VO12-BE12:', round((s['vo12_be12'][A2] - s['vo12_be12'][OFF]) / 1000, 2))
print('A5 - A2 in VO4-BE12:', round((s['vo4_be12'][A5] - s['vo4_be12'][A2]) / 1000, 2))
print('A5 - OFF in VO12-BE12:', round((s['vo12_be12'][A5] - s['vo12_be12'][OFF]) / 1000, 2))
EOF
```

Section 6.5, validation fluctuation (20.8 and 10.2 ms) and Spearman correlations (+0.88 and +0.89).

```bash
# Section 6.5: validation fluctuation and rank correlation in the density-increase interval of SVO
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

Section 6.6, state aliasing in the first DQN training history (133 episodes; 4 STAs and 4.8 ms, then 12 STAs and 39.5 ms).

```bash
# Section 6.6: first DQN training seed, episodes from VO4-BE12 to VO12-BE12 and observations around the switch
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

Section 6.6, item held at the density-increase instant (19 of 50 DQN runs, 5 of 50 TabularQ runs).

```bash
# Section 6.6: item held at the density-increase instant (decision starting at 6.0 s), evaluation set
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

Section 6.6, smallest reward in the DQN training records (−30.5).

```bash
# Section 6.6: smallest per-decision reward in the DQN training records
$CPY - <<EOF
import csv
print(min(float(r['reward']) for s in range(1, 11)
          for r in csv.DictReader(open('$C/main_dqn_s' + str(s) + '/transitions.csv'))))
EOF
```

---

## 8. Regenerating the figures

`experiments/paper_a_figures.py` draws Figs. 2 and 3 of the paper (Fig. 1 is a concept diagram outside this
repository), and four further figures described in Section 9.9. Each figure is written as `.pdf`, `.png` (300 dpi)
and `.json` (the numbers drawn in the figure, with source files and SHA-256).

```bash
# all figures, in the compact layout used for the paper
$CPY experiments/paper_a_figures.py --fig all --compact --root $R --out $R/_figures
# a single figure
$CPY experiments/paper_a_figures.py --fig fig_capture --compact --root $R --out $R/_figures
# JSON data only, without matplotlib
$CPY experiments/paper_a_figures.py --fig all --data-only --root $R --out $R/_figures
```

| Paper figure | `--fig` value | File |
|---|---|---|
| Fig. 2 | `fig_scenarios` | `fig_scenarios.pdf` |
| Fig. 3 | `fig4_best_map` | `fig4_best_map.pdf` |

- `--compact` applies to `fig4_best_map`, `fig_capture`, `fig_boundary_actions`, `fig_delay_be` and `fig_3gpp_pdb`.
  The compact `fig4_best_map` keeps only the BE-protected panel (Fig. 3). The JSON is the same with and without `--compact`.
- Section 6.3 of the paper uses numbers from `fig_boundary_actions.json` (`key_times_S3a`), although the figure itself
  is not in the paper. `--fig fig_boundary_actions --data-only` writes this JSON without matplotlib.
- The script reads fixed folder names (`4-1_default_inefficiency_20261123` and so on). If they differ from the names in Section 4, the figures fail.
- Some default paths shown by `--help` are paths of the original environment, so always give `--root` and `--out`.

---

## 9. Additional experiments not reported in the paper

The steps and outputs in this section are not reported in the paper. They are kept for completeness and for further
work. None of them is needed for the tables, figures or numbers of the paper. They use the variables of Section 4
and, where noted, arrays defined in Section 7.

### 9.1 Overview

| Content | Steps | Main outputs |
|---|---|---|
| 3GPP TR 38.838 application traffic scenarios (AR video): headroom, and PDB satisfaction of frozen and retrained policies | 7-1, 7-2, 7-5, 7-6 | `$T/main/summary/`, `$F72/summary/generalization.{md,json,csv}`, `$RT/summary/generalization.json`, figure `fig_3gpp_pdb` |
| 3GPP traffic variants: frame-size jitter and 20 Mb/s | 7-3, 7-4 | `$TJ/compare`, `$TR/compare`, `$TR/main/summary` |
| Two BSSs in mutual range, static configurations | 8-1 | `$O/run/summary/obss_static_summary.{md,json}` |
| Check against the evaluation setup of the TGbn contribution IEEE 802.11-26/0932 | P-7 | `$P7/validation_0932.csv` |
| Earlier two-phase STA-count scenario with RL | 6-7 | `$S2/eval`, `$S2/s2_oracle` |
| Outputs of main steps not reported in the paper (frame completion delay, AGILE LOW decomposition, full BE AIFSN tables, further figures) | 4-2, 4-3, 4-5, 4-5b, 5-3, 6-3, 6-10, figures | Section 9.9 |

The 3GPP traffic model is defined in `experiments/tr38838_inputs.py` (`RATE_BPS`, `FPS`, `SIZE_STD_FRACTION`,
`PDB_US`, `PDB_AUX_US`, `PDB_TARGET`, `SPLIT_BYTES`).

### 9.2 Step P-7: configuration check against the TGbn 0932 setup

```bash
mkdir -p $P7
$PY experiments/validation_0932.py --scenario both --sim-time-s 10 --seeds 1,2,3 --jobs $W --out $P7/validation_0932.csv
```

- Output: `validation_0932.csv`.

### 9.3 Step 7-1: 3GPP application scenario headroom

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

- Gate: the gate tasks are byte-identical to the 16,000 B static records of 5-1 and 5-3.

### 9.4 Steps 7-3 (jitter on) and 7-4 (20 Mb/s)

These follow the same order as 7-1, with `--jitter` (7-3) or `--rate-mbps 20` (7-4) added to `plan`. Step 7-3 runs only the static subset.

```bash
# 7-4
$CPY experiments/s3_tr38838.py plan --plan $TR/plan.json --k15 $R53 --k14 $R51 --rate-mbps 20
#   ... then gate, check (--step 7-4), compat, selection, freeze, evaluation, skip-crosscheck, summarize, audit as in 7-1 ...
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

- For 7-4, add `rerun_chain.py stamp --step 7-4 --output $TR/main --also $TR/main/summary` at the end.

### 9.5 Step 7-2: 3GPP evaluation of the frozen policies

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

- The `CP` array is the one defined in Section 7.19.
- Outputs: `$F72/summary/generalization.{md,json,csv}` (headroom and PDB satisfaction of the frozen RL policies and the rule).

### 9.6 Step 7-5: training with 3GPP traffic, and step 7-6: its evaluation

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

- `ARGS` is the array of Section 7.18; `T3` and `G3` are those of Section 9.5.
- Output: `$RT/summary/generalization.json` (PDB satisfaction of the retrained policies).

### 9.7 Step 8-1: two BSSs in mutual range

- Gate: gate tasks with a quiet neighboring BSS are byte-identical to the single-BSS static records.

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

- Output: `run/summary/obss_static_summary.{md,json}`.

### 9.8 Step 6-7: earlier two-phase scenario with RL

```bash
TRAIN=(experiments/train_menu_rl.py --seed 0 --rounds 30 --episodes 8 --workers $W --q-init -6 --worker-python $PY)
$CPY "${TRAIN[@]}" --algo tabq --out $S2/tabq
$CPY "${TRAIN[@]}" --algo dqn  --out $S2/dqn
$PY  experiments/s2_oracle.py --workers $W --out $S2/s2_oracle
$CPY experiments/eval_menu_rl.py --checkpoint $S2/tabq/final.json --checkpoint $S2/dqn/final.npz --workers $W --out $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/eval
$CPY experiments/rerun_chain.py stamp --step 6-7 --output $S2/s2_oracle
```

### 9.9 Outputs of main-section steps not reported in the paper

| Content | Step | Where to read |
|---|---|---|
| 16,000 B frame (group) completion delay p95 in static runs | 4-5b | `$GC/summary.md` |
| 16,000 B frame completion delay in the arrival-pattern comparison, the BE AIFSN comparison with P-EDCA disabled, and the switching scenarios | 4-2, 4-3, 5-3, 6-3 | Section 3 of `$R42/main/summary/summary.md`; section 4 of `$R43/main/summary/summary.md`; section 8 of `$R53/main/summary/summary.md`; section `## 16000 B 묶음 완료` of `$E/summary/summary.md` |
| Decomposition of AGILE LOW into its two parameter changes (static, selection set) | 4-5 | `$R45/main/summary/summary.md`, section `## B —` |
| Full comparison of BE AIFSN 3 and 5 with P-EDCA disabled, and its interaction with P-EDCA | 4-3 | Sections 1 to 3 of `$R43/main/summary/summary.md` |
| Arrival-pattern comparison on the selection set | 4-2 | Section 1 of `$R42/main/summary/summary.md`, seed 1–3 columns |
| Capture rate by interval (figure) | 6-3, 6-5 | `--fig fig_capture`: `$E/summary/capture.csv`, `$RR/summary/rule_capture.csv` |
| VO delay against BE successful bytes (figure) | 6-3, 6-5 | `--fig fig_delay_be`: `$E/summary/summary.json`, `$RR/summary/summary.json`, `$E/summary/capture.csv` |
| Share of OFF decisions around the interval boundaries of SVO (figure) | 6-3, 6-4, 6-5 | `--fig fig_boundary_actions`, file `fig_boundary_actions_1col.pdf` with `--compact`: the per-decision action records in `$E/tasks/eval-*.json`, `$L/tasks`, `$RR/tasks/rule-beguard-*` (bootstrap seed 20261125) |
| PDB satisfaction in the 3GPP scenario (figure) | 7-2, 7-6 | `--fig fig_3gpp_pdb`: `$F72/summary/generalization.json`, `$RT/summary/generalization.json` |
| Validation fluctuation of the retrained DQN | 6-10 | Table under `## 보고만 — 검증 곡선` of `$P610/summary/summary.md` |

### 9.10 Additional numbers

These results are produced by the steps of Section 7 but are not stated in the paper.

| Content | Value | Step | Where to read |
|---|---|---|---|
| Calibration: P-EDCA p99 without a PSRC limit for 5–16 STAs | 8.6–10.0 ms; +17% from 5 to 16 STAs (reported: +18%); 10.0 ms at 12 STAs and 9.6 ms at 13 STAs | P-6 | Output of the one-line command in Section 7.1 (`mode=ds`) |
| Calibration: EDCA p99 without P-EDCA for 9–16 STAs | 9.8–11.3 ms | P-6 | Same command (`mode=vo`) |
| BE ratio of A5 to A0 in VO12-BE12-16kB (spread), re-measurement set | 0.409 | 4-5 | `$R45/main/summary/summary.md`, section `## C —`, row C1 |
| The default with only the QSRC threshold raised to 3 (`a2_cw7-7_ds0_p1_q3`) against A5 in VO12-BE12-16kB (spread), re-measurement set | delay lower than A5 by 0.24 [0.04, 0.43] ms, about 3.7 times the BE successful bytes | 4-5 | `$R45/main/summary/summary.md`, the subsection that starts `### 지연`, row `M1 − QSRC 3` (BE ratio 0.272) |
| Best item in VO4-BE12-16kB (spread) under BE-protected selection and under selection by delay alone | A2 +21.0% and A2+BE5 +32.6% over the default | 4-4, 4-6 | `$R/_figures/fig4_best_map.json`, `b.conditions[]` (`beguard` and `delay`, `gain_vs_default_pct`) |
| Arrival pattern, OFF − A0 on the selection set | +0.62 (burst, 12 BE), −10.41 (spread, 12 BE), −0.043 (burst, no BE), −9.21 (spread, no BE) ms | 4-2 | Section 1 of `$R42/main/summary/summary.md`, seed 1–3 columns |
| 16,000 B frame completion p95 in SVO | DQN 29.85 ms, −5.11 ms vs. P0; P1* 28.99 ms | 6-3, 5-3 | Section `## 16000 B 묶음 완료` of `$E/summary/summary.md`; section 8 of `$R53/main/summary/summary.md` |
| Median largest validation change of the retrained DQN | 5.9 ms | 6-10 | Table under `## 보고만 — 검증 곡선` of `$P610/summary/summary.md` |
| Offline refit with rewards divided by 32 (variant C) | 12.0% of low-density states rank an A2- or A3-family item first | Offline fit | `$OF/summary.md`, `## 탐침 전체(step 3–7)`, row `replay` `C` |

---

## 10. Running the tests

```bash
python3 -m pytest -q                        # parallel (-n auto, pytest-xdist) from the pyproject settings
python3 -m pytest -q -n 4                   # set the number of workers
python3 -m pytest -q -n 0 tests/test_activity.py   # golden fingerprints only, serial (for debugging)
```

- There are about 3,850 tests, which may take tens of minutes depending on the number of cores.
- `tests/test_activity.py` pins the result hashes (golden fingerprints) of simulations with the default configuration.
  If this test fails, the simulator behaves differently from the paper.
- Some tests are skipped without numpy. Some assume a git repository, so run them in a git clone as in Section 1.2.

---

## 11. Items to be confirmed

These are items whose number or input cannot be fixed with the scripts of this repository alone.

| Item | Status | Proposed way to reproduce |
|---|---|---|
| `approval.json` of step 5-4 | In the original run it was created with a tool outside this repository. Section 7.7 lists its fields, but it has not been recreated from scratch with the procedure of this guide | The field list of Section 7.7 and `verify_approval`. Run P-3 first in the same clone so that the lineage check passes |
| Section 6.6: across the 20 training histories, the five BE AIFSN 5 items had similar per-decision rewards at steady low density, and discounted returns at the density increase were lower for the A2 and A3 families than for the A5 and A0 families and OFF | One-off analysis outside this repository; no summary file contains these values | From `$C/main_*_s*/transitions.csv` (`scenario`, `round`, `worker`, `step`, `composition`, `action_name`, `reward`): mean `reward` per item over the low-density decisions that are not adjacent to a composition change, and the discounted return (γ = 0.9, Table 5) from the first decision after the change from `vo4_be12` to `vo12_be12`, grouped by family (an item and its `-be5` variant) |

---

## Appendix: differences between the original runs and this guide

- The original runs were split across several machines, and training was distributed with a job queue. This guide
  rewrites them as commands that call the same runners in order on one machine. The results do not depend on the
  machine or the number of workers.
- In the original runs, steps 4-2, 4-3, 4-5, 4-6, 5-2, 5-3, 7-1, 7-2, 7-3, 7-4, 7-6 and 8-1 recorded the CPython
  cross-check as omitted, based on a representative report. In this guide, step 4-2 performs the actual cross-check
  (the resulting numbers are the same).
- The one-off tool that printed the rule items of 6-5 before measuring is not in the repository. The call to
  `rule_references` in Section 7.20 replaces it.
- Some in-text numbers were computed by one-off analyses in the original work. Section 7.25 gives commands that
  reproduce them from the stored records; one remaining item is listed in Section 11.
