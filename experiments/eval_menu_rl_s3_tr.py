"""결정 71·102 2단계 — 학습된 메뉴 정책(RL)·규칙 기준선(결정 106)의 3GPP TR 38.838 Model 1 S3 평가 러너(재학습 없음).

무엇을 하나
-----------
16000 B 펼쳐 넣기 S3로 학습한 정책 6개(결정 61·94: TabularQ·DQN × 학습 seed 1–3, 80라운드 마지막, greedy)를 **재학습 없이** 3GPP Model 1
트래픽(`tr38838m1`)의 S3a·S3b × 평가 seed 19–23(60회)에서 돌리고, 결정 106 규칙 기준선을 같은 경로로 돌린다. 판정하지 않는다 —
"응용 모델 일반화" 표는 `tr38838_capture.py`가 만든다(DESIGN-agent-policy §7.21 "2단계 설계", §7.22).

- `eval_menu_rl_s3`의 계획 부품(`policy_entry` — 학습 config·체크포인트·env 확인, `EXPECTED_S3TRAIN`은 **학습 트래픽** 확인으로 그대로),
  정책(`policy_from_snapshot(greedy, pure)`·`MenuSchedulePolicy`·`MenuRulePolicy`), 결정 행(`decision_rows`·`check_decision_rows`·
  `rule_choice`), 관문 대조(`gate_compare`), 실행기(`run`·`execute`·`compat`·`crosscheck`)를 **그대로** 쓴다(실행기는 코드 객체에 이 모듈의
  이름만 묶는다). `measure`만 트래픽을 아는 **사본**이다 — `eval_menu_rl_s3.measure` 원문에서 정확히 한 번씩 나오는 줄 묶음 다섯(범위 확인,
  플로우 확인, 입력 기록·프레임 진단 둘, 원표본 부가 파일에 조각 원기록 더하기)만 바꾸고, 빌더는 이름을 다시 묶는다. 바꾼 줄은 3GPP 작업에서만
  다른 문장을 실행한다(16000 B 관문이 기존 기록과 같음을 보인다).
- **계획에 두 트래픽**: `training_traffic`(체크포인트 config의 `s3train` — 16000 B 펼쳐 넣기, `EXPECTED_S3TRAIN`으로 확인)과
  `eval_traffic`(3GPP — `s3_tr38838.traffic_spec()`). 작업·기록마다 트래픽, 기록마다 실제 VO 플로우(`vo_flow`) — 섞이면 거부.
- **RL 관측 상수**(칸 경계 `V3_EDGES`, DQN 표준화, 지연 대체값 16,000 µs, 보상 `latency_scale`)는 체크포인트에 저장된 값 그대로 쓴다(결정 71
  "재학습 없이"의 문자 그대로). 3GPP 분포로 다시 잡는 경로는 **만들지 않았다** — 결정 110(2026-11-10)이 "그대로"로 정했다.

관문 (`run --subset gate` → `compat`)
------------------------------------
1. **16000 B**(`traffic = spread16000`): `eval_menu_rl_s3`의 관문 두 작업 그대로(P0·K15 보호 판 S3a P2, seed 19) → K14·K15 기록과 같은 규칙
   (`gate_compare`). 사본 measure의 16000 B 경로가 원래 RL 평가 경로와 같다는 증거.
2. **3GPP**: 같은 RL 경로로 3GPP P0·3GPP 보호 판 S3a P2(seed 19, 일정은 3GPP S3 상한의 고정 평가 계획에서) → 3GPP S3 상한 기록
   (`s3_tr38838`)과 같은 규칙으로 정확히 대조. 같으면 3GPP 시나리오·seed·500 ms 결정 창·메뉴 행동 형태가 S3 상한과 같은 궤적을 낸다.
**PASS 전에는 RL·규칙 작업을 배정하지 않는다.**

규칙 기준선 (결정 106 모양) — 항목 출처 둘 다(결정 108), 높은 수 항목은 결정 111
---------------------------------------------------------------------------------
결정마다 관측 `num_active_pedca`(활성 P-EDCA 지원 STA 수)가 8 이상이면 높은 수 항목, 아니면 낮은 수 항목(VO4·BE12 조성의 P2 항목).
항목 출처 `--rule-items`는 **기본값이 없다**(명시) — 본 측정은 결정 108대로 `--rule-items tr38838,spread16000`(둘 다):
- `tr38838` = 3GPP S3 상한의 P2 일정에서 조성별로 다시 읽은 항목. 낮은 수 = VO4·BE12 조성의 항목(끔이어도 그대로), 높은 수 =
  **VO12·BE12 조성의 항목**(결정 111 — VO12·BE12와 VO12·BE0의 항목이 다르면 VO12·BE12의 것, 같으면 그 항목). 두 항목이 같으면 규칙은
  고정 항목 하나가 되는데 거부하지 않고 돌리고 요약에 "규칙 = 고정 항목"으로 표시한다(결정 111). VO4·BE12 항목이 끔이면 낮은 수 → 끔,
  높은 수 → VO12·BE12 항목(결정 111 비고의 해석 — 결정 106 모양 그대로). 결정 106 모양(낮은 수 = 켬, 높은 수 = 끔)이면
  `eval_menu_rl_s3.MenuRulePolicy`, 아니면 `RuleItemsPolicy`(같은 `rule_choice`).
- `spread16000` = 16000 B K15 P2 항목 그대로(`eval_menu_rl_s3.rule_references` — 보호 판 M6+BE5·원래 판 M2+BE5, VO12 끔). 결정 111과 무관.
- 둘 다(쉼표) 또는 `none`(RL만).

명령 (experiments/README "3GPP TR 38.838 RL·규칙 평가")
------------------------------------------------------
`plan`(CPython + numpy, 3GPP S3 상한이 summarize까지 끝난 뒤) → `run --subset gate` → `compat` → `run --subset evaluation` →
`run --subset rule` → `run --subset cpython-crosscheck`(CPython 워커, 다른 폴더) → `crosscheck` → `tr38838_capture.py summarize·audit`.

이 파일은 모듈 수준에서 표준 라이브러리와 `cwds_screen`·`eval_menu_rl_s3`·`s3_tr38838`만 import한다. 기존 파일은 읽고 부르기만 한다.
"""
from __future__ import annotations

import __future__ as future_flags
import argparse
from dataclasses import replace
import functools
import inspect as _inspect
import json
from pathlib import Path
import sys
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402
from experiments import eval_menu_rl_s3 as ev  # noqa: E402  (RL S3 평가 러너 — 읽기·호출만)
from experiments import s3_tr38838 as st  # noqa: E402  (3GPP S3 상한 러너 — 트래픽 기술·측정 부품·기록 읽기)
from experiments import tr38838_inputs as tri  # noqa: E402

FORMAT = ev.FORMAT
EXPERIMENT = "eval_menu_rl_s3_tr"
PLAN_KIND = "tr38838-generalization"
#: 이 러너가 구현하는 저자 결정: 71(3GPP 응용 모델 검증 — RL은 재학습 없이), 102(Model 1 기본값), 106(규칙 기준선의 모양).
DECISIONS = ["71", "102", "106"]
CONTEXT_DECISIONS = ["28", "38", "47", "55", "61", "73", "74", "78", "83", "94", "97", "98"]
TRAFFIC = st.TRAFFIC
SPREAD = st.SPREAD
#: 규칙 항목 출처(계획 때 명시, 기본값 없음 — 본 측정은 결정 108대로 둘 다). `none` = 규칙 작업 없음.
RULE_ITEM_SOURCES = ("tr38838", "spread16000")
#: 결정 111: 3GPP 출처 규칙의 조성 — 낮은 수 항목 = VO4·BE12, 높은 수 항목 = VO12·BE12(VO12·BE0 항목과 달라도), 함께 읽어 싣는 VO12·BE0.
RULE_LOW_COMPOSITION = "vo4_be12"
RULE_HIGH_COMPOSITION = "vo12_be12"
RULE_OTHER_HIGH_COMPOSITION = "vo12_be0"
SOURCE_FILE = "experiments/eval_menu_rl_s3_tr.py"
GATE_TR_IDS = ("gate-tr-P0-S3a-s19", "gate-tr-P2beguard-S3a-s19")


def _jl(value):
    return json.loads(cs.canonical(value))


def source_hashes(repo: Path = REPO) -> dict:
    """결과에 닿는 소스: RL 평가 러너가 고정한 것 + 3GPP S3 상한 러너가 고정한 것(측정 부품) + 이 러너."""
    out = dict(ev.source_hashes(repo))
    out.update(st.source_hashes(repo))
    out[SOURCE_FILE] = cs.file_sha(repo / SOURCE_FILE)
    return out


def sources_dirty() -> list[str]:
    files = sorted({k for k in source_hashes() if not k.startswith("pedca_sim/")})
    out = ev._git("status", "--porcelain", "--", "pedca_sim", *files)
    return [line[3:] for line in out.splitlines() if line.strip()]


# ======================================================================
# 3GPP S3 상한 기록(관문 기준·규칙 (가) 항목) — 읽기만
# ======================================================================
def tr_index(s3tr_plan, s3tr_output) -> dict:
    """3GPP S3 상한 → dict(plan_sha, eval_plan_sha, output, schedules, records={"판|정책|시나리오|seed": 기록 정보}).
    `s3_tr38838.load_all`로 읽는다(관문 PASS·평가 계획 = 지금 선택 기록에서 다시 계산한 것·기록 검증)."""
    plan, eplan, _, evals = st.load_all(s3tr_plan, s3tr_output)
    out = Path(s3tr_output)
    records = {}
    for t in plan["tasks"]:
        if t["stage"] != "evaluation":
            continue
        b = eplan["bindings"][t["task_id"]]
        rec = evals[b["source"]]
        key = f"{t['variant'] or '-'}|{t['policy']}|{t['scenario']}|{t['seed']}"
        records[key] = dict(path=ev.rel(out / "tasks" / f"{b['source']}.json"), task_id=b["source"],
                            result_sha=rec["result_sha"], schedule=b["schedule"], window_us=rec["result"]["window_us"],
                            source=["s3_tr38838", b["source"]])
    return _jl(dict(plan_sha=st.plan_sha(plan), eval_plan_sha=st.eval_plan_sha(eplan), output=ev.rel(out),
                    traffic=plan["traffic"], schedules=st.schedules_by_variant(eplan["selection"]), records=records,
                    items=list(plan["design"]["items"])))


def tr_gate_references(index: dict) -> dict:
    out = {}
    for key, rkey in (("P0", f"-|P0|{ev.GATE_SCENARIO}|{ev.GATE_SEED}"),
                      ("P2beguard", f"{ev.GATE_VARIANT}|P2|{ev.GATE_SCENARIO}|{ev.GATE_SEED}")):
        r = index["records"][rkey]
        out[key] = {k: r[k] for k in ("path", "task_id", "source", "result_sha", "schedule", "window_us")}
    return out


def tr_rule_items(index: dict, menu_name: str = ev.LEGACY_MENU_NAME) -> dict:
    """규칙 (가) — 3GPP P2 일정에서 조성별 항목(`eval_menu_rl_s3.rule_references`와 같은 읽기: S3a·S3b 일정을 조성마다 모은다).

    결정 111(2026-11-10): 낮은 수 항목(`on_label`) = VO4·BE12 조성의 P2 항목(끔이어도 그대로), 높은 수 항목(`off_label` — 결정 106의
    키 이름을 그대로 쓴다, 끔이 아닐 수 있다) = **VO12·BE12 조성의 P2 항목**(VO12·BE0 조성의 항목과 다르면 VO12·BE12의 것). 두 항목이
    같으면 규칙이 고정 항목 하나가 되지만 거부하지 않는다(`fixed_item = True` — 요약이 "규칙 = 고정 항목"으로 표시).

    반환 {판: dict(on_label, off_label, high_is_off, low_is_off, fixed_item, high_composition, vo12_items, vo12_items_differ)}.
    거부하는 것은 자료 모순뿐이다 — 한 조성의 P2 항목이 시나리오마다 다르거나(P2 일정이 조성별 정적 최선이 아님) 조성이 일정에 없을 때.
    `menu_name` = 계획의 RL 메뉴(K15 상한 계획의 메뉴, 결정 135 ①) — 항목 표기가 그 메뉴에 있어야 한다."""
    from pedca_sim.agent.menu import menu_by_name

    menu = menu_by_name(menu_name)

    off_labels = {menu.labels[i] for i in menu.off_indices}
    out = {}
    for variant in ev.RULE_VARIANTS:
        by_comp = {}
        for scenario in ev.SCENARIOS:
            sched = index["schedules"][variant][scenario]["P2"]
            if len(sched) != len(ev.PHASE_COMPOSITIONS[scenario]):
                raise ValueError(f"{variant} {scenario}: P2 일정 길이 {len(sched)} ≠ 구간 수")
            for comp, label in zip(ev.PHASE_COMPOSITIONS[scenario], sched):
                by_comp.setdefault(comp, set()).add(label)
        items = {}
        for comp in (RULE_LOW_COMPOSITION, RULE_HIGH_COMPOSITION, RULE_OTHER_HIGH_COMPOSITION):
            got = by_comp.get(comp, set())
            if len(got) != 1:
                raise ValueError(f"{variant}: 3GPP P2 일정에서 조성 {comp}의 항목이 하나가 아니다 {sorted(got)} — 자료 모순")
            (items[comp],) = got
        for label in items.values():
            menu.labels.index(label)  # 메뉴에 없는 표기면 ValueError
        low, high = items[RULE_LOW_COMPOSITION], items[RULE_HIGH_COMPOSITION]
        other = items[RULE_OTHER_HIGH_COMPOSITION]
        out[variant] = dict(on_label=low, off_label=high, high_is_off=high in off_labels, low_is_off=low in off_labels,
                            fixed_item=low == high, high_composition=RULE_HIGH_COMPOSITION,
                            vo12_items={RULE_HIGH_COMPOSITION: high, RULE_OTHER_HIGH_COMPOSITION: other},
                            vo12_items_differ=high != other)
    return out


def rule_is_fixed(item: dict) -> bool:
    """규칙이 고정 항목 하나인가(낮은 수 항목 = 높은 수 항목 — 결정 111의 퇴화). 출처와 무관하게 표기에서 판정한다."""
    return item["on_label"] == item["off_label"]


def is_decision106_shape(item: dict, menu_name: str = ev.LEGACY_MENU_NAME) -> bool:
    """결정 106 모양(낮은 수 = 끔이 아닌 항목, 높은 수 = 끔)인가 — 그러면 `eval_menu_rl_s3.MenuRulePolicy`를 그대로 쓴다
    (`eval_menu_rl_s3.is_decision106_rule`과 같은 판정 — 두 메뉴의 끔 표기는 같다)."""
    from pedca_sim.agent.menu import menu_by_name

    return ev.is_decision106_rule(item, menu_by_name(menu_name))


def spread_rule_items(k15_dir, k14_dir) -> dict:
    """규칙 (나) — 16000 B K15 P2 항목 그대로(`eval_menu_rl_s3.rule_references`: 13 µs 메뉴는 결정 106 문구와 같은지·VO12 끔 확인,
    메뉴 v3은 결정 135 ②의 다시 읽기 — 높은 수 항목이 끔이 아닐 수 있다)."""
    refs = ev.rule_references(k15_dir, k14_dir)
    high = refs.get("high_items") or {}
    if not high:  # 13 µs 메뉴 — 옛 계획과 같은 모양(키 셋 그대로, 바이트 동일)
        return {v: dict(on_label=refs["items"][v], off_label=ev.RULE_OFF_LABEL, high_is_off=True) for v in ev.RULE_VARIANTS}
    # 결정 135 ②: `rule_references`가 다시 읽은 표시(고정 항목·VO12 두 조성 항목)를 규칙 (가)와 같은 키로 싣는다 — 요약의
    # `vo12_items_differ`·고정 항목 표시가 이 출처에서도 계획 값에서 나오게(적대적 검토 N3).
    from pedca_sim.agent.menu import menu_by_name

    menu = menu_by_name(refs["menu_name"])
    off_labels = {menu.labels[i] for i in menu.off_indices}
    out = {}
    for v in ev.RULE_VARIANTS:
        low, hi, vo12 = refs["items"][v], high[v], dict(refs["vo12_items"][v])
        out[v] = dict(on_label=low, off_label=hi, high_is_off=hi in off_labels, low_is_off=low in off_labels,
                      fixed_item=bool(refs["fixed_item"][v]), high_composition=RULE_HIGH_COMPOSITION, vo12_items=vo12,
                      vo12_items_differ=vo12[RULE_HIGH_COMPOSITION] != vo12[RULE_OTHER_HIGH_COMPOSITION])
    return out


def rule_sources_of(rule_items) -> list[str]:
    """규칙 항목 출처의 정해진 순서(`RULE_ITEM_SOURCES` 순) — 계획 JSON의 키 순서(정렬)에 기대지 않는다."""
    unknown = set(rule_items) - set(RULE_ITEM_SOURCES)
    if unknown:
        raise ValueError(f"알 수 없는 규칙 항목 출처 {sorted(unknown)}")
    return [s for s in RULE_ITEM_SOURCES if s in rule_items]


def parse_rule_items(value: str) -> list[str]:
    """`--rule-items` 값 → 출처 목록(빈 목록 = `none`). 기본값이 없다 — 값이 없거나 모르는 이름이면 ValueError."""
    if value is None or not str(value).strip():
        raise ValueError("--rule-items를 명시한다(tr38838, spread16000, 둘 다 쉼표, 또는 none) — 기본값 없음(본 측정은 결정 108: "
                         "tr38838,spread16000)")
    names = [x.strip() for x in str(value).split(",") if x.strip()]
    if names == ["none"]:
        return []
    if "none" in names or not names or len(set(names)) != len(names) or not set(names) <= set(RULE_ITEM_SOURCES):
        raise ValueError(f"--rule-items는 {RULE_ITEM_SOURCES}의 부분집합(쉼표) 또는 none: {value!r}")
    return [s for s in RULE_ITEM_SOURCES if s in names]


# ======================================================================
# 작업 목록·계획
# ======================================================================
def _task(task_id, group, kind, policy, scenario, seed, *, traffic, **extra) -> dict:
    payload = TRAFFIC if traffic == TRAFFIC else ev.PAYLOAD
    return dict(task_id=task_id, group=group, kind=kind, policy=policy, scenario=scenario, seed=seed, payload=payload,
                traffic=traffic, jitter=False, episode_us=ev.EPISODE_US, warmup_us=ev.WARMUP_US, window_us=ev.DECISION_US,
                **extra)


def rule_task_id(source: str, variant: str, scenario: str, seed: int) -> str:
    return f"rule-{source}-{variant}-{scenario}-s{seed}"


def enumerate_tasks(policies, refs16, refs_tr, rule_items: dict) -> list[dict]:
    """관문 4(16000 B 2 = `eval_menu_rl_s3` 관문 작업 + 트래픽 표시, 3GPP 2) + RL(정책 × 시나리오 × 평가 seed) + 규칙(출처 × 판 × 시나리오 ×
    평가 seed)."""
    tasks = [dict(t, traffic=SPREAD, jitter=False) for t in ev.enumerate_tasks([], refs16)]
    tasks.append(_task(GATE_TR_IDS[0], "gate", "P0", "P0", ev.GATE_SCENARIO, ev.GATE_SEED, traffic=TRAFFIC,
                       reference=refs_tr["P0"]))
    tasks.append(_task(GATE_TR_IDS[1], "gate", "schedule", "P2-beguard", ev.GATE_SCENARIO, ev.GATE_SEED, traffic=TRAFFIC,
                       schedule=refs_tr["P2beguard"]["schedule"], variant=ev.GATE_VARIANT, reference=refs_tr["P2beguard"]))
    for p in policies:
        for scenario in ev.SCENARIOS:
            for seed in ev.EVAL_SEEDS:
                tasks.append(_task(f"eval-{p['name']}-{scenario}-s{seed}", "evaluation", "rl", p["name"], scenario, seed,
                                   traffic=TRAFFIC, algo=p["algo"], train_seed=p["train_seed"]))
    for source in rule_sources_of(rule_items):
        for variant in ev.RULE_VARIANTS:
            it = rule_items[source][variant]
            for scenario in ev.SCENARIOS:
                for seed in ev.EVAL_SEEDS:
                    tasks.append(_task(rule_task_id(source, variant, scenario, seed), "rule", "rule",
                                       f"P-rule-{source}-{variant}", scenario, seed, traffic=TRAFFIC, variant=variant,
                                       rule_item_source=source,
                                       rule=dict(count=ev.RULE_COUNT_KEY, threshold=ev.RULE_THRESHOLD,
                                                 on_label=it["on_label"], off_label=it["off_label"])))
    return _jl(tasks)


def subsets_of(policies, tasks) -> dict:
    return {"gate": [t["task_id"] for t in tasks if t["group"] == "gate"],
            "evaluation": [t["task_id"] for t in tasks if t["group"] == "evaluation"],
            "rule": [t["task_id"] for t in tasks if t["group"] == "rule"],
            "cpython-crosscheck": ev.crosscheck_ids(policies, tasks)}


def design(rule_sources) -> dict:
    return dict(
        decisions=DECISIONS, context_decisions=CONTEXT_DECISIONS,
        scenario=("S3a/S3b tr38838m1 (tr38838_inputs.make_s3_scenario, window 500 ms, env options = training) + channel trace "
                  "(cwds_screen._screen_build); 18 s, warm-up 1 s, phases [1,6)/[6,12)/[12,18) s; 16000 B gate tasks: "
                  "eval_menu_rl_s3.build_scenario unchanged"),
        env=ev.EXPECTED_ENV, decision_us=ev.DECISION_US, eval_seeds=list(ev.EVAL_SEEDS),
        policy="policy_from_snapshot(greedy=True, pure=True) on the 16000 B-trained checkpoint snapshot; no retraining (decision 71)",
        observation_constants=("as stored in the checkpoints (V3 edges, DQN feature scaling, latency saturation 16000 us, "
                               "reward latency_scale) — no path to re-derive them for 3GPP (decision 110: as stored)"),
        measure=("copy of eval_menu_rl_s3.measure with exactly-once line replacements (MEASURE_REPLACEMENTS) and rebound "
                 "build_scenario/policy_spec; tr38838m1: s3_tr38838._traffic_transition (input records, frame completion, PDB "
                 "satisfaction decision 109 at 30 ms and auxiliary 10 ms) on the 1 s-merged windows, samples sidecar also "
                 "carries VO fragment records"),
        gate=("16000 B: eval_menu_rl_s3 gate tasks vs K14/K15 records; 3GPP: P0 and 3GPP BE-guarded S3a P2 at seed 19 vs the "
              "3GPP S3 upper-bound records; eval_menu_rl_s3.gate_compare (exact)"),
        rule=dict(shape="obs.num_active_pedca >= 8 -> high-count item, else low-count item = VO4-BE12 P2 item (decision 106 shape)",
                  item_sources=list(rule_sources),
                  sources_text={"tr38838": ("3GPP S3 upper-bound P2 schedules (read per composition); high-count item = the "
                                            "VO12-BE12 P2 item even if the VO12-BE0 item differs; low == high runs as a fixed "
                                            "item and is marked in the summary; an OFF VO4-BE12 item is used as is "
                                            "(decision 111)"),
                                "spread16000": "16000 B K15 P2 items (eval_menu_rl_s3.rule_references)"}),
        crosscheck=f"CPython workers re-run {len(ev.CROSSCHECK_CELLS)} RL tasks (decision 78); eval_menu_rl_s3.crosscheck")


def plan_value(policies, refs16, refs_tr, index, rule_items, *, k15_dir, k14_dir, s3tr_plan, git_commit, sources,
               training_traffic) -> dict:
    tasks = enumerate_tasks(policies, refs16, refs_tr, rule_items)
    menu_name = ev.k15_menu_name(k15_dir)
    for p in policies:
        if p.get("menu_name", ev.LEGACY_MENU_NAME) != menu_name:
            raise ValueError(f"{p['name']}: 정책 메뉴 {p.get('menu_name', ev.LEGACY_MENU_NAME)!r} ≠ K15 상한 메뉴 {menu_name!r}(결정 135 ①)")
    if index.get("items") is not None and index["items"] != list(_menu_labels(menu_name)):
        raise ValueError(f"3GPP S3 상한 계획의 항목이 K15 상한 메뉴 {menu_name!r}의 항목과 다르다(결정 135 ①)")
    return _jl(dict(format=FORMAT, experiment=EXPERIMENT, plan_kind=PLAN_KIND, git_commit=git_commit, source_sha=sources,
                    design=design(rule_sources_of(rule_items)), **ev.menu_fields(menu_name),
                    training_traffic=training_traffic, eval_traffic=st.traffic_spec(),
                    baselines=dict(k15=ev.rel(ev.resolve(k15_dir)), k14=ev.rel(ev.resolve(k14_dir)),
                                   s3_tr38838=dict(plan=ev.rel(ev.resolve(s3tr_plan)), output=index["output"],
                                                   plan_sha=index["plan_sha"], eval_plan_sha=index["eval_plan_sha"])),
                    references=refs16, tr_references=refs_tr, tr_schedules=index["schedules"],
                    rule_items=rule_items, policies=policies, tasks=tasks, subsets=subsets_of(policies, tasks)))


def _menu_labels(menu_name: str) -> tuple:
    """메뉴의 항목 표기(순서 그대로) — 3GPP S3 상한 계획의 항목(`s3_tr38838` 설계 `items`)과 맞댄다."""
    from pedca_sim.agent.menu import menu_by_name

    return menu_by_name(menu_name).labels


def training_traffic_of(entries) -> dict:
    """학습 트래픽 — 체크포인트 config의 `s3train`(`eval_menu_rl_s3.policy_entry`가 `EXPECTED_S3TRAIN`과 같은지 이미 확인)."""
    return dict(name=SPREAD, s3train=dict(ev.EXPECTED_S3TRAIN), checked_by="eval_menu_rl_s3.check_training_config",
                configs=[e["config_sha256"] for e in entries])


def create_plan(out, checkpoints, *, k15_dir, k14_dir, s3tr_plan, s3tr_output, rule_items: str, names=None,
                dry_run=False, require_clean=True, expect_rounds=ev.EXPECTED_ROUNDS) -> dict:
    """계획을 만든다(CPython + numpy). 같은 계획이 이미 있으면 통과, 다른 계획이 있으면 거부(새 폴더를 쓴다)."""
    out = Path(out)
    sources_list = parse_rule_items(rule_items)
    if require_clean and not dry_run:
        dirty = sources_dirty()
        if dirty:
            raise ValueError(f"계획이 고정할 소스에 커밋되지 않은 변경이 있다: {dirty}")
    if names is not None and len(names) != len(checkpoints):
        raise ValueError(f"--names {len(names)}개 ≠ --checkpoint {len(checkpoints)}개")
    entries, snaps = [], {}
    menu_name = ev.k15_menu_name(k15_dir)
    for i, cp in enumerate(checkpoints):
        entry, snap = ev.policy_entry(cp, name=None if names is None else names[i], expect_rounds=expect_rounds,
                                      menu_name=menu_name)
        if entry["name"] in snaps:
            raise ValueError(f"정책 이름이 겹친다: {entry['name']}")
        entries.append(entry)
        snaps[entry["name"]] = snap
    index = tr_index(s3tr_plan, s3tr_output)
    if index["traffic"] != st.traffic_spec():
        raise ValueError("3GPP S3 상한 기록의 트래픽이 이 러너의 평가 트래픽과 다르다")
    rule_items_value = {}
    for s in sources_list:
        rule_items_value[s] = tr_rule_items(index, menu_name) if s == "tr38838" else spread_rule_items(k15_dir, k14_dir)
    plan = plan_value(entries, ev.gate_references(k15_dir, k14_dir), tr_gate_references(index), index, rule_items_value,
                      k15_dir=k15_dir, k14_dir=k14_dir, s3tr_plan=s3tr_plan, git_commit=cs.git_head_or_none(),
                      sources=source_hashes(), training_traffic=training_traffic_of(entries))
    if dry_run:
        return plan
    existing = out / ev.PLAN_JSON
    if existing.exists():
        if cs.read_json(existing) == plan:
            return plan
        raise ValueError(f"{out}에 다른 계획이 있다 — 덮어쓰지 않는다(새 출력 폴더를 쓴다)")
    for name, snap in snaps.items():
        cs.immutable_json(out / "policies" / f"{name}.json", snap)
    cs.immutable_json(existing, plan)
    return plan


def load_plan(path) -> dict:
    """계획을 읽고 맞댄다: 형식·평가 트래픽(지금 코드의 TR 상수 = 계획의 것)·설계·작업 목록(실린 기준·항목에서 다시 만든 것)·묶음."""
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT or plan.get("plan_kind") != PLAN_KIND:
        raise ValueError(f"이 러너의 계획이 아니다: {path}")
    if plan.get("eval_traffic") != st.traffic_spec():
        raise ValueError("계획의 평가 트래픽이 지금 코드의 트래픽(TR 상수 블록)과 다르다 — 상수가 바뀌었으면 새 계획")
    if (plan.get("training_traffic") or {}).get("name") != SPREAD or \
            plan["training_traffic"].get("s3train") != _jl(ev.EXPECTED_S3TRAIN):
        raise ValueError("계획의 학습 트래픽이 16000 B 펼쳐 넣기(EXPECTED_S3TRAIN)가 아니다")
    rule_sources = rule_sources_of(plan.get("rule_items") or {})
    if plan.get("design") != _jl(design(rule_sources)):
        raise ValueError("계획의 설계가 이 러너의 고정 설계와 다르다")
    tasks = enumerate_tasks(plan["policies"], plan["references"], plan["tr_references"], plan["rule_items"])
    if plan.get("tasks") != tasks or plan.get("subsets") != subsets_of(plan["policies"], tasks):
        raise ValueError("계획의 작업 목록·묶음이 실린 기준·항목에서 만든 것과 다르다")
    return plan


def plan_sha(plan) -> str:
    return ev.plan_sha(plan)


def verify_sources(plan) -> None:
    if source_hashes() != plan["source_sha"]:
        raise ValueError("소스 SHA가 계획과 다르다: 실행/재개 중단(계획을 만든 커밋으로 돌아가거나 새 계획)")


# ======================================================================
# 정책·빌더 (워커)
# ======================================================================
#: 결정 106 모양의 규칙 중 결정 106의 끔/켬 배치가 아닌 것(규칙 (가), 결정 111) — 높은 수 항목이 끔이 아니거나, 낮은 수 항목이 끔이거나,
#: 두 항목이 같아 고정 항목 하나인 경우. 결정 135 ②가 16000 B 규칙에도 같은 경우를 허용해 `eval_menu_rl_s3.RuleItemsPolicy`로 옮겼다(같은 클래스).
RuleItemsPolicy = ev.RuleItemsPolicy


def policy_spec(task, plan, plan_dir: Path):
    """`eval_menu_rl_s3.policy_spec` 그대로. 규칙 작업이 결정 106의 끔/켬 배치가 아니면(규칙 (가)의 결정 111 경우들 — 높은 수 항목이
    끔이 아님, 낮은 수 항목이 끔, 고정 항목) 같은 PolicySpec 기본값으로 `RuleItemsPolicy`."""
    from pedca_sim.harness import PolicySpec

    if task["kind"] == "rule" and not is_decision106_shape(task["rule"], ev.plan_menu_name(plan)):
        r = task["rule"]
        if r.get("count") != ev.RULE_COUNT_KEY:
            raise ValueError(f"규칙 기준선: 관측 키 {r.get('count')!r} ≠ {ev.RULE_COUNT_KEY!r}")
        return PolicySpec(task["policy"], functools.partial(RuleItemsPolicy, r["on_label"], r["off_label"], r["threshold"],
                                                            menu_name=ev.plan_menu_name(plan)),
                          learn=False)
    return ev.policy_spec(task, plan, plan_dir)


def build_scenario(task: dict, *, trace: bool = True):
    """16000 B = `eval_menu_rl_s3.build_scenario` 그대로. 3GPP = `tr38838_inputs.make_s3_scenario`(500 ms 창) + 학습 env 선택지 +
    채널 기록(같은 감쌈)."""
    from pedca_sim.agent.env import EnvOptions

    if task.get("traffic") == SPREAD:
        return ev.build_scenario(task, trace=trace)
    if task.get("traffic") != TRAFFIC:
        raise ValueError(f"작업의 트래픽이 이 러너의 것이 아니다: {task.get('traffic')!r}")
    base = tri.make_s3_scenario(task["scenario"], traffic=TRAFFIC, episode_us=task["episode_us"],
                                warmup_us=task["warmup_us"], window_us=task["window_us"], jitter=task["jitter"])
    base = replace(base, env_options=EnvOptions(**ev.EXPECTED_ENV))
    spec = replace(base, build=functools.partial(cs._screen_build, inner=base.build, agile_mode=None, trace=trace))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    layout = tri.s3_layout(task["scenario"], episode_us=task["episode_us"], warmup_us=task["warmup_us"],
                           window_us=task["window_us"])
    return spec, layout


def _traffic_samples(task, captured) -> dict:
    """원표본 부가 파일에 더할 것 — 3GPP만 VO 조각 원기록(`cwds_screen._vo_fragments` — audit가 프레임 지표를 다시 계산한다)."""
    return dict(fragments=cs._vo_fragments(task, captured)) if task.get("traffic") == TRAFFIC else {}


#: `eval_menu_rl_s3.measure` 원문에서 바꾸는 줄 묶음 — (원래, 바꾼 것). 각각 정확히 한 번 나와야 한다.
MEASURE_REPLACEMENTS = (
    ("    if (task[\"payload\"], window_us) != (PAYLOAD, DECISION_US):\n"
     "        raise ValueError(\"이 러너는 16000 B·500 ms 결정만 돈다\")\n",
     "    if ((task[\"payload\"], window_us) not in ((PAYLOAD, DECISION_US), (TRAFFIC_TR38838M1, DECISION_US))\n"
     "            or (task[\"payload\"] == TRAFFIC_TR38838M1) != (task.get(\"traffic\") == TRAFFIC_TR38838M1)):\n"
     "        raise ValueError(\"이 러너는 16000 B 펼쳐 넣기·3GPP Model 1과 500 ms 결정만 돈다\")\n"),
    ("        (flow,) = bss.vo_flows\n"
     "        if flow != BurstSpreadFlow(\"spread\", episode_us):\n"
     "            raise ValueError(\"실제 VO 플로우가 계획과 다름\")\n"
     "        flow_info.update(arrival=flow.arrival, offsets_us=list(flow.offsets_us), msdu_bytes=PAYLOAD)\n",
     "        (flow,) = bss.vo_flows\n"
     "        if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "            flow_info.update(_traffic_flow_info(task, flow))\n"
     "        elif flow != BurstSpreadFlow(\"spread\", episode_us):\n"
     "            raise ValueError(\"실제 VO 플로우가 계획과 다름\")\n"
     "        else:\n"
     "            flow_info.update(arrival=flow.arrival, offsets_us=list(flow.offsets_us), msdu_bytes=PAYLOAD)\n"),
    ("    records, partial_groups = sm._input_data(seed, layout, episode_us)\n"
     "    input_sha = digest(records)\n"
     "    epoch_sha = digest([{k: v for k, v in row.items() if k != \"enqueue_us\"} for row in records])\n"
     "    groups, group_note = None, None\n"
     "    if any(d[\"retry\"] or d[\"lifetime\"] for d in drops.values()):\n",
     "    groups, group_note = None, None\n"
     "    if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "        input_sha, epoch_sha, groups = _traffic_transition(task, layout, vo, ref_view.window_vo_samples,\n"
     "                                                           REFERENCE_WINDOW_US, scenario)\n"
     "        group_note = groups[\"frame_completion_note\"]\n"
     "    else:\n"
     "        records, partial_groups = sm._input_data(seed, layout, episode_us)\n"
     "        input_sha = digest(records)\n"
     "        epoch_sha = digest([{k: v for k, v in row.items() if k != \"enqueue_us\"} for row in records])\n"
     "    if task.get(\"traffic\") == TRAFFIC_TR38838M1:\n"
     "        pass\n"
     "    elif any(d[\"retry\"] or d[\"lifetime\"] for d in drops.values()):\n"),
    ("                    fifo_checked=groups is not None,\n",
     "                    fifo_checked=(groups is not None) if task.get(\"traffic\") != TRAFFIC_TR38838M1\n"
     "                    else groups[\"fifo_checked\"],\n"),
    ("    return result, dict(bounds=[list(b) for b in bounds], windows=window_samples), jsonable(timing)\n",
     "    return result, dict(bounds=[list(b) for b in bounds], windows=window_samples,\n"
     "                        **_traffic_samples(task, captured)), jsonable(timing)\n"),
)


def measure_source() -> tuple[str, int]:
    lines, first = _inspect.getsourcelines(ev.measure)
    return st.derive_source("".join(lines), MEASURE_REPLACEMENTS), first


def _derive_measure():
    text, first = measure_source()
    namespace = dict(vars(ev))
    namespace.update(build_scenario=build_scenario, policy_spec=policy_spec, TRAFFIC_TR38838M1=TRAFFIC,
                     _traffic_flow_info=st._traffic_flow_info, _traffic_transition=st._traffic_transition,
                     _traffic_samples=_traffic_samples)
    return st._compile_derived(text, first, ev.__file__, namespace, "measure", "measure",
                               "RL 평가 측정 사본 — 원문은 eval_menu_rl_s3.measure, 바꾼 곳은 MEASURE_REPLACEMENTS·빌더·정책 스펙.")


measure = _derive_measure()


# ======================================================================
# 기록 검증·실행기 — `eval_menu_rl_s3`의 코드 객체에 이 모듈의 이름만 묶는다
# ======================================================================
def check_record_traffic(record, task, plan) -> None:
    """작업·계획·기록의 트래픽이 같은가(트래픽 혼합 거부)."""
    tid, result = task["task_id"], record["result"]
    want = plan["eval_traffic"]
    if task["traffic"] == SPREAD:
        if task["group"] != "gate" or task["task_id"] in GATE_TR_IDS:
            raise ValueError(f"{tid}: 16000 B 작업은 16000 B 관문뿐이다")
        if (result.get("vo_flow") or {}).get("arrival") != "spread" or (result.get("group_diagnostics") or {}).get("traffic"):
            raise ValueError(f"{tid}: 16000 B 관문 기록의 플로우가 펼쳐 넣기가 아니다")
        return
    if (task["traffic"], task["jitter"]) != (want["name"], want["jitter"]):
        raise ValueError(f"{tid}: 작업 트래픽 ≠ 계획 평가 트래픽")
    if result.get("vo_flow") != want["params"] or (result.get("group_diagnostics") or {}).get("traffic") != TRAFFIC:
        raise ValueError(f"{tid}: 기록의 실제 VO 플로우·프레임 진단이 3GPP가 아니다")


def validate_record(record, task, psha, out: Path) -> None:
    """`eval_menu_rl_s3.validate_record` + 트래픽(계획은 같은 폴더의 plan.json — 실행기·요약이 그 경로로 부른다)."""
    ev.validate_record(record, task, psha, out)
    plan_path = Path(out) / ev.PLAN_JSON
    plan = cs.read_json(plan_path) if plan_path.is_file() else None
    if plan is None or plan_sha(plan) != psha:
        # 교차 확인 폴더처럼 plan.json이 다른 곳에 있으면 작업 쪽 표시만 본다(실행기가 같은 계획 SHA를 이미 맞댔다).
        plan = dict(eval_traffic=st.traffic_spec())
    check_record_traffic(record, task, plan)


def _rebind(fn, name, **names):
    return st._rebind(fn, name, **names)


load_records = _rebind(ev.load_records, "load_records", validate_record=validate_record, plan_sha=plan_sha)
execute = _rebind(ev.execute, "execute", load_plan=load_plan, source_hashes=source_hashes, measure=measure,
                  validate_record=validate_record)
task_main = _rebind(ev.task_main, "task_main", execute=execute)
run = _rebind(ev.run, "run", load_plan=load_plan, verify_sources=verify_sources, validate_record=validate_record,
              __file__=str(Path(__file__).resolve()))
compat = _rebind(ev.compat, "compat", load_plan=load_plan, load_records=load_records, EXPERIMENT=EXPERIMENT)
crosscheck = _rebind(ev.crosscheck, "crosscheck", load_plan=load_plan, load_records=load_records, EXPERIMENT=EXPERIMENT)
#: `eval_menu_rl_s3`에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "load_records": ("validate_record", "plan_sha"),
    "execute": ("load_plan", "source_hashes", "measure", "validate_record"),
    "task_main": ("execute",),
    "run": ("load_plan", "verify_sources", "validate_record", "__file__"),
    "compat": ("load_plan", "load_records", "EXPERIMENT"),
    "crosscheck": ("load_plan", "load_records", "EXPERIMENT"),
}


def plan_text(plan, workers=10) -> str:
    menu = ev.plan_menu(plan)
    sub = plan["subsets"]
    per_run = st.PYPY_S_PER_RUN_16000

    def span(n, ratio=st.TR_RATIO):
        b = -(-n // max(workers, 1))
        return f"{b * per_run * ratio[0] / 60:.0f}–{b * per_run * ratio[1] / 60:.0f}분"

    lines = [f"계획 {EXPERIMENT}: 정책 {len(plan['policies'])}개, 작업 {len(plan['tasks'])}개 (관문 {len(sub['gate'])}, RL "
             f"{len(sub['evaluation'])}, 규칙 {len(sub['rule'])} — 출처 {rule_sources_of(plan['rule_items']) or 'none'}, CPython 교차 확인 "
             f"{len(sub['cpython-crosscheck'])})",
             f"  학습 트래픽 {plan['training_traffic']['name']} → 평가 트래픽 {plan['eval_traffic']['name']}(재학습 없음)"]
    for p in plan["policies"]:
        lines.append(f"  {p['name']}: {p['algo']} 학습 seed {p['train_seed']} — {p['checkpoint']}")
    for src in rule_sources_of(plan["rule_items"]):
        for v, it in plan["rule_items"][src].items():
            notes = []
            if rule_is_fixed(it):
                notes.append("규칙 = 고정 항목(결정 111)")
            elif not is_decision106_shape(it, ev.plan_menu_name(plan)):
                notes.append("결정 106의 끔/켬 배치가 아님(결정 111)")
            if it.get("vo12_items_differ"):
                notes.append(f"VO12 두 조성 항목이 다름 → VO12·BE12 항목(결정 111; VO12·BE0 = "
                             f"{menu.name_of(menu.labels.index(it['vo12_items'][RULE_OTHER_HIGH_COMPOSITION]))})")
            lines.append(f"  규칙 {src}/{v}: 활성 < {ev.RULE_THRESHOLD} → {menu.name_of(menu.labels.index(it['on_label']))}, "
                         f"≥ {ev.RULE_THRESHOLD} → {menu.name_of(menu.labels.index(it['off_label']))}"
                         + (f" ({'; '.join(notes)})" if notes else ""))
    lines.append(f"  예상(PyPy {workers} 워커, 3GPP 1회 = 16000 B 3분 × 0.6–0.8): 관문 {span(len(sub['gate']), (1.0, 4 / 3))}, "
                 f"RL {span(len(sub['evaluation']))}, 규칙 {span(len(sub['rule']))}, CPython 교차 확인 "
                 f"{per_run * st.TR_RATIO[0] * st.CPYTHON_OVER_PYPY / 60:.0f}–{per_run * st.TR_RATIO[1] * st.CPYTHON_OVER_PYPY / 60:.0f}분(병렬)")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="계획 만들기 (CPython + numpy)")
    p.add_argument("--out", required=True)
    p.add_argument("--checkpoint", action="append", required=True)
    p.add_argument("--names", default=None)
    p.add_argument("--k15", required=True, help="16000 B K15 S3 상한 폴더(관문 16000 B·규칙 spread16000)")
    p.add_argument("--k14", required=True)
    p.add_argument("--s3tr-plan", required=True, help="3GPP S3 상한 계획(s3_tr38838)")
    p.add_argument("--s3tr-output", required=True, help="3GPP S3 상한 결과 폴더(main)")
    p.add_argument("--rule-items", required=True,
                   help="규칙 항목 출처: tr38838, spread16000, 둘 다(쉼표), none — 기본값 없음(본 측정은 결정 108: tr38838,spread16000)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--workers", type=int, default=10)
    p = sub.add_parser("run", help="작업 실행 (PyPy 가능)")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p.add_argument("--subset", default=None)
    p.add_argument("--task-ids", default=None)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--python", default=None)
    p.add_argument("--compat", default=None)
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("compat", help="관문 대조")
    p.add_argument("--out", required=True)
    p.add_argument("--plan", default=None)
    p = sub.add_parser("crosscheck", help="CPython 교차 확인 대조 (결정 78)")
    p.add_argument("--plan", required=True)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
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
        plan = create_plan(args.out, args.checkpoint, k15_dir=args.k15, k14_dir=args.k14, s3tr_plan=args.s3tr_plan,
                           s3tr_output=args.s3tr_output, rule_items=args.rule_items, names=names, dry_run=args.dry_run)
        print(plan_text(plan, args.workers))
        print(("(dry-run — 쓰지 않음) " if args.dry_run else "") + f"계획 SHA {plan_sha(plan)}")
        return 0
    if args.cmd == "run":
        plan_path = args.plan or str(Path(args.out) / ev.PLAN_JSON)
        res = run(plan_path, args.out, subset=args.subset, task_ids=args.task_ids, workers=args.workers,
                  python=args.python, compat_path=args.compat, retry_failed=args.retry_failed, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if not res.get("failed") else 1
    if args.cmd == "compat":
        code, report = compat(args.plan or str(Path(args.out) / ev.PLAN_JSON), args.out)
        print(json.dumps(dict(status=report["status"], comparisons=[
            dict(task_id=c["task_id"], equal=c["equal"], differences=[d["field"] for d in c["differences"]])
            for c in report["comparisons"]]), ensure_ascii=False, indent=1))
        return code
    if args.cmd == "crosscheck":
        code, report = crosscheck(args.plan, args.a, args.b)
        print(json.dumps(dict(status=report["status"]), ensure_ascii=False))
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main())
