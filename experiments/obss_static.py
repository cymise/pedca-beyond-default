"""결정 117 — 전원 가청 2 BSS 정적 셀 실험(이웃 BSS가 조용함·legacy·P-EDCA, 단독·공동 조정). 판정하지 않는다.

무엇을 하나
-----------
같은 채널에서 서로 다 들리는(ideal PHY) BSS 둘을 16000 B 펼쳐 넣기 정적 셀로 돌려, 측정 BSS의 최선 항목(메뉴 K = 15)이 이웃의 상태에
따라 어떻게 달라지는지 표와 관찰 재료만 낸다(결정 117 ⑤ — 판정 문장·새 문턱 없음). 기호는 docs/GLOSSARY.md §16.

- **BSS A(측정, bss 0)** = 기존 S3 정적 셀 VO4·BE12(`burst_spread_inputs.make_scenario(4, 12, "spread", "random")` — K = 15 정적 셀
  `16000B vo4_be12`가 쓰는 빌더(`cwds_screen.build_scenario`)와 같은 호출, 노드 id AP 0·STA 1–24, VO 1–12 중 1–4 활성, BE 13–24).
- **BSS B(이웃, bss 1)** = AP 100 + VO STA 101–108, BE 없음. `intel_1144_config(8, 16000, num_vo=8)`의 BSS를 받아 VO 플로우만 같은
  `BurstSpreadFlow("spread")`로 바꾼다(A의 `_build_scenario`가 하는 일과 같다) — EDCA·P-EDCA·AP EDCA·트래픽 설정이 A와 같은 값의 사본.
- **이웃 상태**(결정 117 ③): `quiet` = B의 VO 8대가 P-EDCA 지원이지만 활성 구간이 비어 트래픽이 없다(S3 정적 셀의 비활성 STA와 같은
  `activity_windows` 빈 구간), `legacy` = `intel_1144_config(pedca=False)`(VO 곡선 = 전원 미지원: `num_pedca = 0`, P-EDCA 스위치 끔),
  `pedca` = P-EDCA 지원(기본 M4).
- **통제**: `solo` = A만 항목(BSS 0 범위 + AP 0, 끔은 BSS 0 범위 `pedca_enabled=False` — A의 non-AP STA만), `joint` = 두 BSS·두 AP에
  같은 항목. 조건 넷 = quiet·legacy(단독 행동)·pedca-solo·pedca-joint. 15항목 × seed 1–3 × 4 = 180회, 18 s, 워밍업·창 1 s.
- **행동**: 첫 결정(워밍업 창 끝 = 1 s)에 한 번 — 기존 정적 셀과 같은 시각·같은 방식(`FixedParamsPolicy`·`FixedActionPolicy`처럼 한 번
  내고 그 뒤 None). 단일 BSS 관문 작업은 K = 15 정적 셀의 행동을 글자 그대로 쓴다(`s3_menu_v2.static_policy_spec`·
  `s3_menu_v2_off.static_policy_spec`).

관문(실행 전 점검 — `run --subset gate` → `compat`)
---------------------------------------------------
같은 항목·seed 1에서 ① 기존 단일 BSS 정적 경로(같은 빌더·같은 행동·같은 계측)와 ② 2 BSS `quiet` 셀을 돌려 **A의 STA별 결과**를 맞댄다.
항목 = M4(P0)·M4+BE5·끔. 비교 = A 노드(0–24)의 `StaStats` 전부(AC별 지연 표본·성공·폐기·DS-CTS·TXOP·수신 계수)의 SHA, A가 보낸 프레임의
다중집합(시작·끝·종류·송수신·AC·경로·MPDU 수 — 겹침 플래그 제외), A의 블록(VO 조각 지연·묶음 완료·BE 성공 바이트·DS-CTS·P-EDCA TXOP·
A-MPDU 분포), RL 부가 파일의 A 조각 기록. 그리고 quiet B가 아무것도 보내지 않았는가. **망 전체 지문·채널 충돌 계수는 비교에서 뺀다** —
STA 처리 순서 셔플(`Simulator.run_until`, 전용 `order` 스트림)이 노드 수(25 → 34)에 따라 다른 순열을 내어, 같은 틱에 시작한 프레임의
채널 기록 순서와 송신 시점 비대칭 겹침 플래그(`Channel.collision_events`)가 달라질 수 있다(측정: 2 s 짧은 실행에서 STA별 결과·프레임
다중집합은 같고 충돌 계수만 1300 대 1299). 그 차이는 compat 보고에 수치로 남긴다(`collision_events_single`·`collision_events_quiet`).
**PASS 전에는 관문 밖 작업을 배정하지 않는다**(`s3_menu_v2.run_tasks` 규칙 그대로).

기록(작업 하나 = JSON 하나, 기존 러너 형식 — `tasks/<id>.json` + `rl_series/<id>.json.gz`)
---------------------------------------------------------------------------------------
- `bss.A`·`bss.B`: L(활성 VO STA 가운데 최악 STA의 조각 지연 p95 — `burst_spread_measure.reconstruct`의
  `worst_sta_fragment_p95_us`, 결정 73과 같은 모집단 `warmup ≤ epoch < episode − 9090`), 묶음 완료 p95(결정 73 필수 보조), BE 성공 모델
  바이트(STA·AP — 결정 44·47, `summarize_events`), DS-CTS 송신 수, P-EDCA·EDCA VO TXOP 성공·실패, VO RTS 시도, VO A-MPDU 크기 분포.
  BSS 소속은 노드 id // 100(`config.BSS_ID_STRIDE`). `quiet`의 B는 L·묶음 완료가 None이다(활성 VO 없음).
- `area`: 영역 전체 `summarize_events`(RTS 시도·TXOP 실패·DS-CTS·VO A-MPDU), 하네스 구간 KPI(충돌률 = 채널 충돌 / 전송 — 위 처리 순서의
  영향을 받는 기존 정의 그대로), 채널 전송·충돌 수.
- `params_check`: 거부 0, 1 s에 계획한 행동 하나, 측정 구간 창마다 BSS별 P-EDCA 여섯 필드·EDCA AIFSN VO·BE, 자기 뷰를 가진 노드 = AP
  전부(AP는 언제나 자기 EDCA 뷰 `ap_edca`를 쓴다 — non-AP STA는 없어야 한다)와 그 AIFSN(행동을 받은 AP = 항목의 BE AIFSN, 받지 않은
  AP = 기본 3), 창 끝 관측의 망 전체 멤버·활성 멤버 수 = BSS별 기대값의 합, 채널 기록의 BSS별 DS-CTS(꺼진 BSS = 0),
  끝 상태의 노드마다 EDCA AIFSN·P-EDCA·멤버십. B의 기대값: solo = 기본 M4·BE AIFSN 3, joint = 같은 항목, legacy = 멤버 0. 틀리면 작업 실패.

요약(`summarize`, CPython — md + json, 판정 없음)과 `audit`
--------------------------------------------------------
조건 × 항목 표(seed 1–3 L_A·L_B·묶음 완료·BE·채널), 조건별 순위·최선(원래 판, BE 보호 판 = `s3_menu_v2_beguard.be_guard`를 A의 BE 바이트에
그대로), 교차 비용(quiet 최선 항목을 켜진 조건에 쓴 L_A − 그 조건 최선의 L_A, seed 짝 차이·t CI95 자유도 2 = `cwds_screen.seed_estimate`),
끔 항목의 자리, 항목별 짝 차이(pedca-solo − pedca-joint, legacy − pedca-solo, 켜진 조건 − quiet), 내부 일치(M4 단독 = M4 공동인가).
`audit`는 시뮬레이터·요약 코드를 쓰지 않고 기록과 RL 부가 파일의 조각 기록에서 L·묶음 완료부터 다시 계산해 요약 전체를 맞댄다.

명령: `plan`(CPython, 소스 커밋 필요) → `run --subset gate`(PyPy) → `compat`(CPython) → `run --subset main`(PyPy) →
`run --subset cpython-crosscheck`(CPython, 다른 폴더, `--compat <본 폴더>/compat.json`) → `crosscheck` → `summarize` → `audit`.

이 파일은 모듈 수준에서 표준 라이브러리와 기존 실험 모듈(`cwds_screen`·`s3_menu_v2`·`s3_menu_v2_beguard`·`s3_menu_v2_off` — 모두 모듈
수준에서 표준 라이브러리만)만 import한다. 시뮬레이터와 기존 측정 부품은 함수 안에서 부른다. 기존 파일은 읽고 부르기만 한다.
"""
from __future__ import annotations

import argparse
import functools
import json
import math
from pathlib import Path
from statistics import mean, stdev
import subprocess
import sys
import types

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from experiments import cwds_screen as cs  # noqa: E402  (선별 러너 — 읽기·호출만)
from experiments import s3_menu_v2 as m  # noqa: E402  (S3 상한 러너 — 읽기·호출만)
from experiments import s3_menu_v2_beguard as bg  # noqa: E402  (BE 보호 판 — 읽기·호출만)
from experiments import s3_menu_v2_off as off  # noqa: E402  (K = 15 끔 항목 — 읽기·호출만)
from experiments import rerun_chain as rc  # noqa: E402  (표준 타이밍 재실행 — 교차 확인 생략 기록, 결정 129 D4 (나))

FORMAT = m.FORMAT
EXPERIMENT = "obss_static"
#: 이 러너가 구현하는 저자 결정. 117 = 전원 가청 2 BSS 정적 실험. 맥락: 10(1 BSS·ideal 범위 — 기하 배치는 하지 않는다), 32(16000 B 펼쳐
#: 넣기), 42·78(PyPy·CPython 검증), 44·47(BE 성공 바이트), 60(BE AIFSN 5), 72(끔 대조의 BSS 범위 끔 행동), 73(조각 p95·묶음 완료),
#: 74(BE 보호 판), 83(K = 15 끔 항목).
DECISIONS = ["117"]
CONTEXT_DECISIONS = ["10", "32", "42", "44", "47", "60", "72", "73", "74", "78", "83"]

# ----------------------------------------------------------------------
# 축 — 숫자마다 근거
# ----------------------------------------------------------------------
#: 메뉴 K = 15(결정 83) — 14항목 + 끔(맨 뒤 = 동률 순서). 13 µs 바탕(`menu_v2_be`)의 항목이다 — 계획의 바탕은 설계 `base_item_set`(없으면
#: 13 µs)이고 계산 함수는 계획의 항목을 쓴다. 결정 135 ①: 새 계획의 기본 바탕은 메뉴 v3(`menu_v3_be`, K = 13) — `plan --base-item-set`.
ITEMS = tuple(off.items15())
DEFAULT_BASE = "menu_v3_be"


def items_of(base: str = off.BASE_ITEM_SET) -> tuple:
    return tuple(off.items15(base))


def plan_base(plan) -> str:
    """계획의 바탕 항목 집합 — 설계에 `base_item_set`이 없으면 13 µs(`menu_v2_be`)."""
    base = (plan.get("design") or {}).get("base_item_set", off.BASE_ITEM_SET)
    off.base_items(base)
    return base
OFF = off.OFF
#: 결정 117 ④: 16000 B 펼쳐 넣기(결정 32). 도착·BE TXOP 방식은 S3 16000 B 정적 셀 그대로(`s3_menu_v2.ARRIVAL`·`BE_MODE`).
PAYLOAD = 16000
ARRIVAL = m.ARRIVAL[PAYLOAD]
BE_MODE = m.BE_MODE[PAYLOAD]
#: 결정 117 ②: A = 기존 S3 정적 셀 VO4·BE12.
COMPOSITION = "vo4_be12"
A_NUM_VO, A_NUM_BE = m.COMPOSITIONS[COMPOSITION]
#: S3 설정은 조성과 무관하게 언제나 24 STA(VO 1–12, BE 13–24 — `harness.spec.s3_phase_plan` 독스트링).
A_NUM_STA = 24
#: S3 설정(`s3_density_intel` → `intel_1144_config(24, num_vo=12, pedca=True)`)의 원래 P-EDCA 멤버 = VO STA 1–12(`s3_menu_v2_off`).
A_MEMBERS = tuple(off.ORIGINAL_MEMBERS)
#: 노드 id 블록 크기 = `pedca_sim.config.BSS_ID_STRIDE`(100). 노드 id = bss_id × 100 + local(local 0 = AP). 시험이 같은 값을 고정한다.
BSS_ID_STRIDE = 100
A_BSS, B_BSS = 0, 1
A_AP_ID = m.AP_ID
B_AP_ID = B_BSS * BSS_ID_STRIDE
#: 결정 117 ②: B = AP + VO 8대, BE 없음.
B_NUM_VO = 8
B_STA_IDS = tuple(range(B_AP_ID + 1, B_AP_ID + 1 + B_NUM_VO))
A_VO_IDS = tuple(range(1, A_NUM_VO + 1))
#: GLOSSARY §16 — 이웃 상태 셋과 통제 둘, 조건 넷(quiet·legacy는 B에 조정할 P-EDCA가 없어 단독 행동만).
NEIGHBOURS = ("quiet", "legacy", "pedca")
CONTROLS = ("solo", "joint")
CONDITIONS = {"quiet": ("quiet", "solo"), "legacy": ("legacy", "solo"),
              "pedca-solo": ("pedca", "solo"), "pedca-joint": ("pedca", "joint")}
ACTIVE_CONDITIONS = ("legacy", "pedca-solo", "pedca-joint")
#: 결정 117 ④: 선택 seed 1–3(`s3_menu_v2.SELECTION_SEEDS`), 18 s·워밍업 1 s·창 1 s(S3 정적 셀).
SEEDS = m.SELECTION_SEEDS
EPISODE_US, WARMUP_US, WINDOW_US = m.EPISODE_US, m.WARMUP_US, m.WINDOW_US
#: 관문: M4(P0 = 기본 P-EDCA), BE AIFSN 5 항목 하나(M4+BE5), 끔. seed 1.
GATE_ITEMS = (m.P0_ITEM, m.P0_ITEM + m.BE5_SUFFIX, OFF)
GATE_SEED = 1
#: CPython 교차 확인 2회(결정 42·78 — 새 경로마다 하나): 단독 끔(BSS 0 범위 멤버십 끔 + 이웃 켜짐), 공동 BE AIFSN 5(두 BSS·두 AP 범위 행동).
CROSSCHECK = (dict(condition="pedca-solo", item=OFF, seed=2), dict(condition="pedca-joint", item=m.M2 + m.BE5_SUFFIX, seed=3))
#: 바탕마다 교차 확인 — 메뉴 v3에는 M2가 없어 공동 BE AIFSN 5 칸은 CWds 2를 쓰는 BE5 항목 M1+BE5(`s3_menu_v2.CROSSCHECK_FIXED_ITEM`과 같은 선택).
CROSSCHECK_BY_BASE = {off.BASE_ITEM_SET: CROSSCHECK,
                      "menu_v3_be": (dict(condition="pedca-solo", item=OFF, seed=2),
                                     dict(condition="pedca-joint", item=m.M1_V3 + m.BE5_SUFFIX, seed=3))}
#: t(0.975, 자유도 2) — `cwds_screen.T95_DF2`(seed 3개의 짝 차이 CI95).
T95_DF2 = cs.T95_DF2
#: 원래 판·BE 보호 판(결정 74)의 이름 — `s3_menu_v2_beguard.VARIANTS`.
VARIANTS = bg.VARIANTS
#: 결정 117 ④의 순서로 비교하는 짝(항목별 짝 차이). (이름, 앞 조건, 뒤 조건, 지표).
PAIRS = (("pedca-solo - pedca-joint", "pedca-solo", "pedca-joint", ("L_A", "L_B")),
         ("legacy - pedca-solo", "legacy", "pedca-solo", ("L_A", "L_B")),
         ("legacy - quiet", "legacy", "quiet", ("L_A",)),
         ("pedca-solo - quiet", "pedca-solo", "quiet", ("L_A",)),
         ("pedca-joint - quiet", "pedca-joint", "quiet", ("L_A",)))
#: 예상 시간 모형(보고용, 판정과 무관 — `plan` 출력에만 쓴다): 2026-11-11 개발 기계 PyPy 3.12의 2 s 짧은 실행(워밍업 1 s) 벽시계 — 단일 BSS
#: 4.9–5.9 s, quiet 6.5–6.6 s, legacy 10.7–11.9 s, pedca 10.7–11.1 s — 를 18 s로 시뮬레이션 시간 비례(× 9) 외삽한 1회 초. 다른 기계의 속도는 모른다.
PYPY_S_PER_RUN = {"single": 50.0, "quiet": 60.0, "legacy": 105.0, "pedca": 100.0}
SUMMARY_DIR = "summary"
TASK_PREFIX = "obss-"
SOURCE_FILE = "experiments/obss_static.py"
#: 결과에 닿는 기존 실험 파일 — S3 상한·끔 모듈이 고정한 소스 전부(그 모듈이 import하는 파일과 재묶기 원문 포함).
EXTRA_SOURCES = tuple(dict.fromkeys(m.SOURCE_FILES + (off.SOURCE_FILE, bg.SOURCE_FILE) + off.EXTRA_SOURCES))


def _jl(value):
    """정규 JSON으로 왕복한 값(계획·기록 파일에서 읽은 값과 같은 모양)."""
    return json.loads(cs.canonical(value))


def is_off(label) -> bool:
    return label == OFF


def item_name(label: str) -> str:
    return off.item_name(label)


def item_be(label: str) -> int:
    """항목의 일반 EDCA BE AIFSN(끔 = 3)."""
    return off.item_parts(label)[1]


# ======================================================================
# 작업 목록 — 시뮬레이터 import 없이
# ======================================================================
def _base_task(item, seed, episode_us, warmup_us) -> dict:
    if item not in ITEMS and item not in items_of("menu_v3_be"):
        raise ValueError(f"메뉴 K = 15·K = 13 밖의 항목: {item!r}")
    # `cwds_screen.build_scenario`가 읽는 키(size·composition·arrival·be_mode·episode_us·warmup_us·mode·seed) + 이 러너의 키.
    return dict(payload=PAYLOAD, size=PAYLOAD, composition=COMPOSITION, arrival=ARRIVAL, be_mode=BE_MODE, mode="param",
                item=item, name=item_name(item), seed=seed, episode_us=episode_us, warmup_us=warmup_us)


def cell_task(condition, item, seed, *, episode_us=EPISODE_US, warmup_us=WARMUP_US) -> dict:
    """2 BSS 정적 셀 하나."""
    if condition not in CONDITIONS:
        raise ValueError(f"알 수 없는 조건 {condition!r} (있는 것: {list(CONDITIONS)})")
    neighbour, control = CONDITIONS[condition]
    return dict(_base_task(item, seed, episode_us, warmup_us), kind="cell", stage="static", group="main", layout="two",
                condition=condition, neighbour=neighbour, control=control, b_num_vo=B_NUM_VO)


def single_task(item, seed, *, episode_us=EPISODE_US, warmup_us=WARMUP_US) -> dict:
    """관문의 단일 BSS 기준 실행 — 기존 K = 15 정적 셀(16000 B VO4·BE12)과 같은 빌더·행동."""
    return dict(_base_task(item, seed, episode_us, warmup_us), kind="single", stage="gate", group="gate", layout="single",
                condition="single", neighbour=None, control=None, b_num_vo=0)


def _key(t) -> tuple:
    return (t["kind"], t["condition"], t["item"], t["seed"])


def enumerate_tasks(episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US, base: str = off.BASE_ITEM_SET) -> list[dict]:
    """관문(단일 BSS 3 + quiet 3) → 나머지 정적 셀. 순서가 곧 배정 순서다. 시간 축 인자는 시험 전용(CLI는 18 s·1 s)."""
    kw = dict(episode_us=episode_us, warmup_us=warmup_us)
    gate = [single_task(i, GATE_SEED, **kw) for i in GATE_ITEMS] + [cell_task("quiet", i, GATE_SEED, **kw) for i in GATE_ITEMS]
    cells = [cell_task(c, i, s, **kw) for c in CONDITIONS for i in items_of(base) for s in SEEDS]
    gate_keys = {_key(t) for t in gate}
    tasks = gate + [t for t in cells if _key(t) not in gate_keys]
    keys = [_key(t) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("작업 목록에 같은 작업이 둘 있다")
    out = []
    for index, task in enumerate(tasks):
        task = dict(task)
        task["task_key"] = cs.sha(cs.canonical(task))
        task["task_id"] = f"{TASK_PREFIX}{index:03d}"
        out.append(task)
    return out


def subsets(tasks, base: str = off.BASE_ITEM_SET) -> dict:
    """이름 붙은 묶음. `gate` = 관문 6(계획 순서 맨 앞), `main` = 2 BSS 셀 180(메뉴 v3 바탕 156, 관문 quiet 3 포함),
    `cpython-crosscheck` = 2, 조건별 묶음(`main-<조건>`)."""
    CROSSCHECK = CROSSCHECK_BY_BASE[base]  # noqa: N806
    def ids(pred):
        return [t["task_id"] for t in tasks if pred(t)]

    n_gate = 2 * len(GATE_ITEMS)
    out = {"gate": [t["task_id"] for t in tasks[:n_gate]], "main": ids(lambda t: t["kind"] == "cell")}
    for c in CONDITIONS:
        out[f"main-{c}"] = ids(lambda t, c=c: t["kind"] == "cell" and t["condition"] == c)
    cross = []
    for spec in CROSSCHECK:
        match = ids(lambda t: t["kind"] == "cell" and all(t[k] == v for k, v in spec.items()))
        if len(match) != 1:
            raise ValueError(f"교차 확인 작업을 하나로 못 찾음: {spec}")
        cross += match
    out["cpython-crosscheck"] = cross
    return out


def gate_pairs(tasks) -> list[dict]:
    """관문 짝(항목마다 단일 BSS 작업 ↔ quiet 작업)."""
    by_key = {_key(t): t["task_id"] for t in tasks}
    return [dict(item=i, single=by_key[("single", "single", i, GATE_SEED)], quiet=by_key[("cell", "quiet", i, GATE_SEED)])
            for i in GATE_ITEMS]


def design(episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US, base: str = off.BASE_ITEM_SET) -> dict:
    """계획에 고정하는 정의·규칙(결과 전 등록). summarize·audit가 이 값과 모듈 상수를 대조한다. 13 µs 바탕이면 결정 135 전과 같은 값,
    메뉴 v3 바탕이면 `base_item_set`이 더해지고 항목·교차 확인이 그 바탕의 것이다."""
    ITEMS = items_of(base)  # noqa: N806
    CROSSCHECK = CROSSCHECK_BY_BASE[base]  # noqa: N806
    extra = {} if base == off.BASE_ITEM_SET else dict(base_item_set=base)
    return dict(
        decisions=list(DECISIONS), context_decisions=list(CONTEXT_DECISIONS), **extra,
        items=list(ITEMS), item_names={i: item_name(i) for i in ITEMS},
        payload=PAYLOAD, arrival=ARRIVAL, be_mode=BE_MODE, composition=COMPOSITION,
        bss_a=dict(bss_id=A_BSS, ap_id=A_AP_ID, sta_ids=[1, A_NUM_STA], active_vo=list(A_VO_IDS),
                   be_stas=[13, A_NUM_STA], pedca_members=list(A_MEMBERS),
                   builder="burst_spread_inputs.make_scenario(4, 12, 'spread', 'random') via cwds_screen.build_scenario"),
        bss_b=dict(bss_id=B_BSS, ap_id=B_AP_ID, sta_ids=list(B_STA_IDS), num_vo=B_NUM_VO, be_stas=[],
                   builder=("intel_1144_config(8, 16000, num_vo=8, pedca=neighbour != 'legacy') BSS with vo_flows = "
                            "(BurstSpreadFlow('spread'),); quiet: activity_windows {1..8: []}")),
        phy="ideal (all nodes mutually audible, same channel)",
        neighbours=list(NEIGHBOURS), controls=list(CONTROLS), conditions={k: list(v) for k, v in CONDITIONS.items()},
        seeds=list(SEEDS), episode_us=episode_us, warmup_us=warmup_us, window_us=math.gcd(1_000_000, episode_us, warmup_us),
        action=("one action at the first decision (= warm-up end). single layout (gate): K = 15 static-cell action verbatim "
                "(s3_menu_v2.static_policy_spec / s3_menu_v2_off.static_policy_spec). two layout: BE AIFSN 3 item -> bss "
                "{b: ParamAction(pedca=<item>)}; BE AIFSN 5 item -> bss {b: ParamAction(pedca=<item>, edca BE 5)} + sta {AP_b: "
                "ParamAction(edca BE 5)}; OFF -> bss {b: ParamAction(edca BE 3, pedca_enabled=False)} + sta {AP_b: ParamAction"
                "(edca BE 3)} (decision 72 action per BSS); b = {0} solo, {0, 1} joint; AP_b = {0} solo, {0, 100} joint"),
        effective_check=("rejections 0; one action at the first decision equal to the planned one; every decided window: per-BSS "
                         "P-EDCA six fields and EDCA AIFSN VO/BE, nodes with own views = all APs and no non-AP STA (AP AIFSN "
                         "= item BE AIFSN if that AP received an action, else 3), window-end network members and active members = sum of per-BSS expectations; trace: DS-CTS "
                         "frames after warm-up = 0 for BSSs with P-EDCA off; final: every node EDCA AIFSN, P-EDCA six fields, "
                         "membership; quiet B sent no frame and carried no VO traffic"),
        metrics=dict(
            L=("worst active-VO STA fragment p95 (burst_spread_measure.reconstruct worst_sta_fragment_p95_us), cohort "
               "warmup <= epoch < episode - 9090 (decision 73); per BSS by node id // 100; quiet B -> None"),
            group_completion="worst STA group-completion p95 (decision 73 required auxiliary), same reconstruct",
            be="BE success model bytes STA + AP per BSS (summarize_events on that BSS's nodes; decisions 44, 47)",
            channel=("per BSS: DS-CTS transmissions, P-EDCA/EDCA VO TXOP successes and failures, VO RTS attempts, VO A-MPDU "
                     "distribution; area: summarize_events on all nodes, harness phase collision_rate (channel collisions / "
                     "transmissions, order-sensitive asymmetric flag), channel transmissions and collisions")),
        gate=dict(items=list(GATE_ITEMS), seed=GATE_SEED,
                  rule=("single-BSS K = 15 static path vs two-BSS quiet, same item and seed: BSS A StaStats SHA, A-sent frame "
                        "multiset SHA (start, end, kind, tx, rx, ac, via_pedca, mpdu_count; overlap flag excluded), result "
                        "block bss.A (exact), rl fragments of A (exact), quiet B sent 0 frames; network fingerprint and channel "
                        "collision count are reported, not compared (same-tick processing order permutes with node count)")),
        crosscheck=[dict(c) for c in CROSSCHECK],
        summary=dict(
            ranking="per condition: items by (seed 1-3 mean L_A, item order); best = first",
            be_guard=("decision 74 rule verbatim (s3_menu_v2_beguard.be_guard, ratio 9/10, exact rational) on BSS A BE "
                      "success bytes of that condition; guarded ranking = ranking over items not excluded"),
            cross_cost=("per variant: q = quiet best; for each active condition c: per seed L_A(c, q) - L_A(c, best_c); "
                        "mean and t CI95 df 2 (cwds_screen.seed_estimate)"),
            off_place="per variant and condition: rank of OFF, paired L_A(OFF) - L_A(best) mean and CI95",
            paired=[dict(name=n, a=a, b=b, metrics=list(k)) for n, a, b, k in PAIRS],
            consistency="M4 pedca-solo vs pedca-joint per seed: network fingerprint and L_A equality (reported)",
            no_verdict="no verdict sentence and no new threshold (decision 117 ⑤)"),
    )


def source_hashes(repo: Path = REPO) -> dict:
    """실행 결과에 닿는 소스: 시뮬레이터 전체 + 이 러너 + 기존 실험 파일."""
    files = sorted((repo / "pedca_sim").rglob("*.py")) + [repo / p for p in (SOURCE_FILE,) + EXTRA_SOURCES]
    return {p.relative_to(repo).as_posix(): cs.file_sha(p) for p in files}


def plan_value(git_commit: str, sources: dict, *, episode_us: int = EPISODE_US, warmup_us: int = WARMUP_US,
               base: str = off.BASE_ITEM_SET) -> dict:
    tasks = enumerate_tasks(episode_us, warmup_us, base)
    subs = subsets(tasks, base)
    return dict(format=FORMAT, experiment=EXPERIMENT, git_commit=git_commit, source_sha=sources,
                counts=dict(total=len(tasks), **{k: len(v) for k, v in subs.items()}),
                subsets=subs, gate_pairs=gate_pairs(tasks), design=design(episode_us, warmup_us, base), tasks=tasks)


def create_plan(path, base: str = DEFAULT_BASE) -> dict:
    """소스가 HEAD에 커밋돼 있어야 계획을 만든다(계획의 커밋에서 같은 소스를 꺼낼 수 있게)."""
    sources = source_hashes()
    commit = cs.git("rev-parse", "HEAD")
    for name, digest in sources.items():
        shown = subprocess.run(("git", "show", f"{commit}:{name}"), cwd=REPO, capture_output=True)
        if shown.returncode != 0 or cs.sha(shown.stdout) != digest:
            raise ValueError(f"계획 전 소스 커밋 필요: {name}")
    value = plan_value(commit, sources, base=base)
    cs.immutable_json(path, value)
    return value


def load_plan(path) -> dict:
    plan = cs.read_json(path)
    if plan.get("format") != FORMAT or plan.get("experiment") != EXPERIMENT:
        raise ValueError("obss_static 계획이 아니다")
    d = plan.get("design") or {}
    episode_us, warmup_us = d.get("episode_us"), d.get("warmup_us")
    if not (isinstance(episode_us, int) and isinstance(warmup_us, int)):
        raise ValueError("계획의 시간 축이 없다")
    want = plan_value(plan.get("git_commit"), plan.get("source_sha"), episode_us=episode_us, warmup_us=warmup_us,
                      base=plan_base(plan))
    for key in ("tasks", "subsets", "design", "gate_pairs", "counts"):
        if plan.get(key) != _jl(want[key]):
            raise ValueError(f"계획의 {key}가 이 러너의 고정 설계와 다르다")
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
# 시나리오 (시뮬레이터 import는 함수 안에서만)
# ======================================================================
def _check_task(task) -> None:
    if task.get("kind") not in ("cell", "single") or (task.get("item") not in ITEMS
                                                        and task.get("item") not in items_of("menu_v3_be")):
        raise ValueError(f"이 러너의 작업이 아니다: {task.get('kind')!r} {task.get('item')!r}")
    if task["kind"] == "cell" and CONDITIONS.get(task.get("condition")) != (task.get("neighbour"), task.get("control")):
        raise ValueError(f"조건·이웃·통제가 맞지 않다: {task.get('condition')!r}")
    if (task["payload"], task["composition"], task["arrival"], task["be_mode"]) != (PAYLOAD, COMPOSITION, ARRIVAL, BE_MODE):
        raise ValueError("A의 물리 축이 결정 117 ②와 다르다")
    window = math.gcd(1_000_000, task["episode_us"], task["warmup_us"])
    if task["warmup_us"] != window:
        raise ValueError("워밍업이 첫 창 하나가 아니다(행동은 첫 결정 = 워밍업 끝)")


def _build_two(seed, *, inner, neighbour, episode_us):
    """A(기존 빌더의 설정, 채널 기록 켬) 뒤에 이웃 BSS B를 붙인 명시형 설정. 모듈 수준 partial이라 pickle된다.

    B = `intel_1144_config(8, 16000, num_vo=8)`의 BSS(A와 같은 EDCA·P-EDCA·AP EDCA·트래픽 설정 함수의 새 사본) + VO 플로우를 A와 같은
    `BurstSpreadFlow`로. legacy = `pedca=False`(VO 곡선 — 멤버 0, P-EDCA 스위치 끔), quiet = 8대 모두 빈 활성 구간(트래픽 없음, 센싱·NAV·
    응답은 함). `dataclasses.replace(SimConfig, bss=[A, B])`가 `__post_init__`으로 bss_id(0, 1)를 다시 매기고 검증한다.
    """
    from dataclasses import replace
    from experiments.burst_spread_inputs import BurstSpreadFlow
    from pedca_sim.scenarios import intel_1144_config

    if neighbour not in NEIGHBOURS:
        raise ValueError(f"알 수 없는 이웃 상태 {neighbour!r}")
    config = inner(seed)
    (a,) = config.bss
    windows = {local: [] for local in range(1, B_NUM_VO + 1)} if neighbour == "quiet" else None
    b = intel_1144_config(B_NUM_VO, PAYLOAD, pedca=neighbour != "legacy", seed=seed, sim_time_us=episode_us,
                          num_vo=B_NUM_VO, activity_windows=windows).bss[0]
    b = replace(b, vo_flows=(BurstSpreadFlow(ARRIVAL, episode_us),))
    return replace(config, bss=[a, b])


def build_scenario(task: dict):
    """작업의 ScenarioSpec. 단일 BSS = `cwds_screen.build_scenario`(K = 15 정적 셀의 빌더, 채널 기록 켬) 그대로, 2 BSS = 그 설정에 B를
    붙인다. 구간: A(기존 이름·모집단 = 활성 VO 1–4, 창 KPI 모집단도 이 구간)와 B(101–108)."""
    import functools as _functools
    from pedca_sim.harness.spec import PhaseSpec, ScenarioSpec

    _check_task(task)
    single = cs.build_scenario(task, trace=True)
    if task["layout"] == "single":
        return single
    (phase_a,) = single.phases
    phase_b = PhaseSpec("bss-b", phase_a.start_us, phase_a.end_us, kpi_sta_ids=B_STA_IDS)
    spec = ScenarioSpec(name=f"obss-{task['neighbour']}-{single.name}", window_us=single.window_us,
                        phases=(phase_a, phase_b),
                        build=_functools.partial(_build_two, inner=single.build, neighbour=task["neighbour"],
                                                 episode_us=task["episode_us"]))
    spec.check_config(spec.build(task["seed"]), task["seed"])
    return spec


# ======================================================================
# 행동·정책
# ======================================================================
def cell_action(control: str, label: str) -> dict:
    """2 BSS 셀의 행동(범위 지정형). 단독 = BSS 0 + AP 0, 공동 = BSS 0·1 + AP 0·100. ParamAction은 서로 dict를 공유하지 않는다."""
    from pedca_sim.agent.menu import parse_combo_label
    from pedca_sim.agent.types import ParamAction

    if control not in CONTROLS:
        raise ValueError(f"알 수 없는 통제 {control!r}")
    bss_ids = (A_BSS,) if control == "solo" else (A_BSS, B_BSS)
    ap_ids = (A_AP_ID,) if control == "solo" else (A_AP_ID, B_AP_ID)
    be = item_be(label)
    if is_off(label):
        # 결정 72 대조(`cwds_be_nopedca.control_action(3, True)`)의 행동을 BSS마다 — BSS 범위 멤버십 끔은 그 BSS의 non-AP STA만 뺀다.
        return {"bss": {b: ParamAction(edca={"aifsn": {"BE": be}}, pedca_enabled=False) for b in bss_ids},
                "sta": {ap: ParamAction(edca={"aifsn": {"BE": be}}) for ap in ap_ids}}
    pedca_label = off.item_parts(label)[0]
    if be == m.DEFAULT_EDCA_AIFSN["BE"]:
        return {"bss": {b: ParamAction(pedca=parse_combo_label(pedca_label)) for b in bss_ids}}
    return {"bss": {b: ParamAction(pedca=parse_combo_label(pedca_label), edca={"aifsn": {"BE": be}}) for b in bss_ids},
            "sta": {ap: ParamAction(edca={"aifsn": {"BE": be}}) for ap in ap_ids}}


class CellPolicy:
    """첫 결정(워밍업 창 끝)에 셀 행동 하나를 내고 그 뒤로는 None(`s3_menu_v2.FixedActionPolicy`와 같은 동작). 에피소드마다 새로."""

    def __init__(self, control: str, label: str) -> None:
        self.label = label
        self.action = cell_action(control, label)
        self._issued = False
        self.last_rationale: str | None = None

    def select(self, obs):
        if self._issued:
            self.last_rationale = None
            return None
        self._issued = True
        self.last_rationale = f"{self.label}: 첫 결정에 한 번 적용"
        return self.action


def policy_spec(task):
    """(행동, PolicySpec). 단일 BSS = K = 15 정적 셀의 정책 그대로, 2 BSS = `CellPolicy`. 표준 강제 켬(K = 15 정적 셀과 같다)."""
    from pedca_sim.harness import PolicySpec

    if task["layout"] == "single":
        if is_off(task["item"]):
            return off.static_policy_spec(task)
        return m.static_policy_spec(task)
    name = f"{task['condition']}-{task['name']}".replace("+", "-")
    return cell_action(task["control"], task["item"]), PolicySpec(name, functools.partial(CellPolicy, task["control"],
                                                                                          task["item"]))


def expected_state(task) -> dict:
    """BSS마다 측정 구간에 걸려 있어야 할 값: P-EDCA 여섯 필드, EDCA BE AIFSN, 멤버 여부, AP 자기 뷰 여부, 설정 멤버 수, 활성 VO 수."""
    from pedca_sim.agent.menu import parse_combo_label

    label = task["item"]
    off_item = is_off(label)
    pedca = dict(m.M4_PEDCA) if off_item else parse_combo_label(off.item_parts(label)[0])
    be = item_be(label)
    ap_view = off_item or be != m.DEFAULT_EDCA_AIFSN["BE"]
    out = {A_BSS: dict(pedca=pedca, be=be, member=not off_item, ap_view=ap_view, config_members=len(A_MEMBERS),
                       active_vo=A_NUM_VO)}
    if task["layout"] == "single":
        return out
    neighbour = task["neighbour"]
    config_members = 0 if neighbour == "legacy" else B_NUM_VO
    active_vo = 0 if neighbour == "quiet" else B_NUM_VO
    if task["control"] == "joint":
        out[B_BSS] = dict(out[A_BSS], config_members=config_members, active_vo=active_vo)
    else:
        out[B_BSS] = dict(pedca=dict(m.M4_PEDCA), be=m.DEFAULT_EDCA_AIFSN["BE"], member=neighbour != "legacy",
                          ap_view=False, config_members=config_members, active_vo=active_vo)
    if config_members == 0:
        out[B_BSS]["member"] = False
    return out


def bss_of(node_id: int) -> int:
    return node_id // BSS_ID_STRIDE


# ======================================================================
# 측정
# ======================================================================
def _capture(env) -> dict:
    """에피소드가 끝난 시점의 노드 상태·VO 큐·BSS별 `StaStats` SHA·채널 기록."""
    import hashlib
    from dataclasses import asdict
    from pedca_sim.agent.types import PEDCA_PARAM_KEYS

    sim = env.sim
    rr = sim.collect()
    stations, vo = [], {}
    for sta in sim.stations:
        stations.append(dict(
            id=sta.id, bss=sta.bss_id, is_ap=sta.is_ap, vo_enabled=sta.vo_enabled, pedca_member=bool(sta.pedca_enabled),
            edca_aifsn={ac: sta.edca_params.aifsn[ac] for ac in ("VO", "BE")},
            pedca={**{k: getattr(sta.pedca_params, k) for k in PEDCA_PARAM_KEYS}, "dsr_min": sta.pedca_params.dsr_min},
            legacy_ds_slot_aifsn=bool(sta.pedca_params.legacy_ds_slot_aifsn),
            activity=sta.bss.activity_of(sta.id)))
        if sta.is_ap or not sta.vo_enabled:
            continue
        edcaf = sta.edcafs["VO"]
        vo[sta.id] = dict(
            bss=sta.bss_id,
            success=[(f.enqueue_time, f.payload_bytes, f.end_time) for f in edcaf.tx_success],
            queue=[(f.enqueue_time, f.payload_bytes) for f in edcaf.queue],
            drops=dict(retry=len(edcaf.tx_dropped), lifetime=len(edcaf.tx_lifetime_dropped)))
    sta_sha = {}
    for b in sorted({s.bss_id for s in rr.sta_stats}):
        # `harness.kpi.result_fingerprint`와 같은 직렬화(정렬 키·구분자), 망 전체 계수(전송·충돌)는 뺀 그 BSS 노드의 통계만.
        payload = {"sim_time": rr.sim_time, "sta": [asdict(s) for s in rr.sta_stats if s.bss_id == b]}
        sta_sha[str(b)] = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(stations=stations, vo=vo, sta_stats_sha=sta_sha, trace=sim.trace,
                ap_ids=[s.id for s in sim.stations if s.is_ap],
                transmissions=sim.channel.transmission_count, collision_events=sim.channel.collision_events)


def neighbour_input_records(seed, sta_ids, *, episode_us) -> tuple:
    """`burst_spread_inputs.input_records`와 같은 규칙(같은 플로우·같은 STA별 트래픽 스트림)을 임의의 노드 id에. ids 1..n이면 원래
    함수와 같은 값(시험)."""
    from experiments.burst_spread_inputs import BurstSpreadFlow
    from pedca_sim.rng import RngStreams

    flow = BurstSpreadFlow(ARRIVAL, episode_us)
    streams = RngStreams(seed)
    records = []
    for sta_id in sta_ids:
        rng = streams.traffic(sta_id)
        now, group_id = 0, 0
        while True:
            arrivals = flow.next_arrivals(now, rng)
            if not arrivals:
                break
            epoch = arrivals[0][0]
            for fragment_id, (enqueue_us, size_bytes) in enumerate(arrivals):
                records.append(dict(sta_id=sta_id, group_id=group_id, fragment_id=fragment_id, size_bytes=size_bytes,
                                    epoch_us=epoch, enqueue_us=enqueue_us))
            now = arrivals[-1][0] + 1
            group_id += 1
    return tuple(records)


def _frame_row(f) -> tuple:
    return (f.start_time, f.end_time, str(f.kind), f.tx, f.rx, f.ac, bool(f.via_pedca), f.mpdu_count)


def _frames_sha(frames) -> str:
    """프레임 다중집합의 SHA — 같은 틱 안의 기록 순서와 송신 시점 겹침 플래그를 뺀 값(모듈 독스트링 "관문")."""
    rows = sorted(_frame_row(f) for f in frames)
    return cs.sha(cs.canonical([list(r) for r in rows]))


def _fragment_columns(records, success) -> dict:
    """RL 부가 파일의 조각 기록(입력 순 — STA → 묶음 → 조각): 성공 시각, 미완료 −1."""
    cols = dict(sta_id=[], group_id=[], fragment_id=[], epoch_us=[], enqueue_us=[], success_us=[])
    index = {}
    for r in records:
        i = index.get(r["sta_id"], 0)
        done = success.get(r["sta_id"], [])
        end = done[i]["success_us"] if i < len(done) else -1
        index[r["sta_id"]] = i + 1
        for k in ("sta_id", "group_id", "fragment_id", "epoch_us", "enqueue_us"):
            cols[k].append(r[k])
        cols["success_us"].append(end)
    return cols


def _bss_block(bss_id, events, frames, records, success, episode_us, warmup_us, active) -> dict:
    """BSS 하나의 지표(그 BSS 노드의 계측 사건·프레임·조각)."""
    from experiments.burst_spread_measure import digest, reconstruct, summarize_events

    ev = [e for e in events if bss_of(e["sta_id"]) == bss_id]
    summary = summarize_events(ev, warmup_us, episode_us)
    sources = summary["sources"]
    histogram = summary["vo_data_mpdu_count_distribution"]
    ppdus = sum(histogram.values())
    be = {role: summary["be"][role] for role in ("sta", "ap")}
    out = dict(
        be=dict(model_success_bytes=sum(be[r]["model_success_bytes"] for r in be),
                model_success_bytes_sta=be["sta"]["model_success_bytes"], model_success_bytes_ap=be["ap"]["model_success_bytes"],
                model_transmitted_bytes=sum(be[r]["model_transmitted_bytes"] for r in be),
                data_attempts=sum(be[r]["data_attempts"] for r in be),
                rts_attempts_sta=sum(sources[f"BE_sta_pedca{p}"]["rts_attempts"] for p in (0, 1)),
                rts_attempts_ap=sum(sources[f"BE_ap_pedca{p}"]["rts_attempts"] for p in (0, 1))),
        ds_cts_transmissions=summary["ds_cts_transmissions"],
        ds_cts_frames=sum(1 for f in frames if f.kind == "ds_cts" and warmup_us <= f.start_time < episode_us),
        pedca_txop_successes=sources["VO_sta_pedca1"]["txop_successes"],
        pedca_txop_failures=sources["VO_sta_pedca1"]["txop_failures"],
        edca_vo_txop_successes=sources["VO_sta_pedca0"]["txop_successes"],
        edca_vo_txop_failures=sources["VO_sta_pedca0"]["txop_failures"],
        vo_rts_attempts=sum(v["rts_attempts"] for k, v in sources.items() if k.startswith("VO_sta_")),
        rts_attempts=summary["rts_attempts"], txop_failures=summary["txop_failures"],
        txop_successes=summary["txop_successes"],
        vo_data_mpdu_count_distribution=histogram,
        vo_data_mpdu_mean_per_ppdu=(sum(int(k) * v for k, v in histogram.items()) / ppdus if ppdus else None),
        frames_sent=len(frames), frames_multiset_sha256=_frames_sha(frames),
        active_vo=list(active))
    if not active:
        out.update(L_us=None, group_completion_p95_us=None, measurement=None, input_sha256=None, epoch_payload_sha256=None)
        return out
    measured = reconstruct(list(records), success, episode_us, warmup_us)
    if measured["missing_fragment_sta"] or measured["missing_group_sta"]:
        raise ValueError(f"BSS {bss_id}: 표본 없는 활성 VO STA {measured['missing_fragment_sta']}")
    out.update(
        L_us=measured["worst_sta_fragment_p95_us"],
        group_completion_p95_us=measured["worst_sta_group_completion_p95_us"],
        measurement={k: v for k, v in measured.items() if not isinstance(v, list)},
        input_sha256=digest(list(records)),
        epoch_payload_sha256=digest([{k: r[k] for k in ("sta_id", "group_id", "fragment_id", "size_bytes", "epoch_us")}
                                     for r in records]))
    return out


def check_params(task, scenario, ep, captured, action) -> dict:
    """거부 0, 1 s에 계획한 행동 하나, 측정 구간 모든 창·끝 시점에 BSS별 실효 값이 기대값(`expected_state`)과 같은가. 아니면 ValueError."""
    from pedca_sim.harness.runner import describe_action

    want = expected_state(task)
    layout_bss = sorted(want)
    decisions = ep.decisions
    if any(d["rejection"] is not None for d in decisions) or ep.kpi["rejections"] != 0:
        raise ValueError("정책 적용 거부")
    applied = [d for d in decisions if d["applied"]]
    if len(applied) != 1 or applied[0]["start_us"] != scenario.window_us:
        raise ValueError("첫 창 직후 단 한 번 행동을 적용해야 함")
    if applied[0]["action"] != describe_action(action):
        raise ValueError("적용한 행동이 계획한 행동과 다르다")
    ap_ids = captured["ap_ids"]
    if ap_ids != [b * BSS_ID_STRIDE for b in layout_bss]:
        raise ValueError(f"AP id가 계획과 다르다: {ap_ids}")
    default = dict(m.DEFAULT_EDCA_AIFSN)
    # ---- 설정 단계(첫 창 끝, 행동 전 = 워밍업) ----
    s = ep.config_summary
    want_warm = dict(num_bss=len(layout_bss), num_pedca=[want[b]["config_members"] for b in layout_bss],
                     pedca_enabled=[want[b]["config_members"] > 0 for b in layout_bss],
                     aifsn=[default] * len(layout_bss), ap_aifsn=[default] * len(layout_bss),
                     pedca_aifsn=[m.M4_PEDCA["aifsn"]] * len(layout_bss), legacy_ds_slot_aifsn=[False] * len(layout_bss),
                     agile_mode="off")
    got_warm = dict(num_bss=s["num_bss"], num_pedca=s["num_pedca"], pedca_enabled=s["pedca_enabled"],
                    aifsn=[{ac: a[ac] for ac in ("VO", "BE")} for a in s["aifsn"]],
                    ap_aifsn=[{ac: a["aifsn"][ac] for ac in ("VO", "BE")} for a in s["ap_edca_params"]],
                    pedca_aifsn=s["pedca_aifsn"], legacy_ds_slot_aifsn=s["legacy_ds_slot_aifsn"], agile_mode=s["agile_mode"])
    if got_warm != want_warm:
        raise ValueError(f"설정 단계(워밍업) 값이 기본값이 아니다: {got_warm} != {want_warm}")
    # ---- 측정 구간 창마다 ----
    post = {}
    for i, d in enumerate(decisions):
        if d["decided"]:
            post[d["window"]] = decisions[i + 1]["obs"] if i + 1 < len(decisions) else ep.final_obs
    want_members = sum(w["config_members"] for w in want.values() if w["member"])
    want_active = sum(w["active_vo"] for w in want.values() if w["member"])
    # AP는 언제나 자기 EDCA 뷰(`BssConfig.ap_edca`, 1144r1 AP CW 15/63)를 쓴다 — 그래서 창마다 AP 둘(단일 BSS는 하나)만 실리고, 그 AIFSN이
    # 그 BSS의 기대값이어야 한다(행동을 받은 AP = BE5·끔 항목, 받지 않은 AP = 기본 BE 3). non-AP STA는 자기 뷰가 없어야 한다.
    want_views = sorted(b * BSS_ID_STRIDE for b in layout_bss)
    measured = [d for d in decisions if d["decided"]]
    members_by_window = []
    for d in measured:
        w = d["window"]
        obs = post[w]
        members = (obs["num_pedca"], obs["num_active_pedca"])
        members_by_window.append(list(members))
        if members != (want_members, want_active):
            raise ValueError(f"창 {w}: 망 전체 P-EDCA 멤버(전체, 활성) {members} != {(want_members, want_active)}")
        info = d["info"]
        views = info["bss_params"]
        if [v["bss_id"] for v in views] != layout_bss:
            raise ValueError(f"창 {w}: BSS 목록 불일치")
        for b in layout_bss:
            v = views[b]
            if {k: v["pedca"].get(k) for k in m.PEDCA_KEYS} != want[b]["pedca"] or v["pedca"].get("dsr_min", 0) != 0:
                raise ValueError(f"창 {w}: BSS {b} P-EDCA {v['pedca']} != {want[b]['pedca']}")
            if {ac: v["aifsn"][ac] for ac in ("VO", "BE")} != dict(default, BE=want[b]["be"]):
                raise ValueError(f"창 {w}: BSS {b} EDCA AIFSN {v['aifsn']}")
        entries = info["sta_params"]
        if sorted(e["sta_id"] for e in entries) != want_views:
            raise ValueError(f"창 {w}: 자기 뷰를 가진 노드 {[e['sta_id'] for e in entries]} != {want_views}")
        for e in entries:
            b = bss_of(e["sta_id"])
            if "pedca" in e or {ac: e["edca"]["aifsn"][ac] for ac in ("VO", "BE")} != dict(default, BE=want[b]["be"]):
                raise ValueError(f"창 {w}: AP {e['sta_id']}의 뷰 불일치")
    # ---- 채널 기록: P-EDCA가 꺼진 BSS는 워밍업 뒤 DS-CTS 0 ----
    trace = captured["trace"]
    warmup = task["warmup_us"]
    ds_after = {str(b): sum(1 for f in trace.frames if f.kind == "ds_cts" and f.start_time >= warmup and bss_of(f.tx) == b)
                for b in layout_bss}
    for b in layout_bss:
        if not want[b]["member"] and ds_after[str(b)]:
            raise ValueError(f"BSS {b}: P-EDCA가 꺼졌는데 워밍업 뒤 DS-CTS 프레임 {ds_after[str(b)]}개")
    # ---- 끝 시점 ----
    final_members = {}
    for st in captured["stations"]:
        b = st["bss"]
        if st["edca_aifsn"] != dict(default, BE=want[b]["be"]):
            raise ValueError(f"노드 {st['id']}: 최종 EDCA AIFSN {st['edca_aifsn']}")
        if st["is_ap"]:
            if st["pedca_member"]:
                raise ValueError(f"AP {st['id']}가 P-EDCA 멤버다")
            continue
        if {k: st["pedca"][k] for k in m.PEDCA_KEYS} != want[b]["pedca"] or st["pedca"]["dsr_min"] != 0:
            raise ValueError(f"STA {st['id']}: 최종 P-EDCA {st['pedca']}")
        if st["legacy_ds_slot_aifsn"]:
            raise ValueError(f"STA {st['id']}: DS-CTS 호환 플래그가 켜져 있다")
        local = st["id"] - b * BSS_ID_STRIDE
        original = local <= want[b]["config_members"]
        if st["pedca_member"] != (want[b]["member"] and original):
            raise ValueError(f"STA {st['id']}: 최종 멤버십 {st['pedca_member']}")
        if st["pedca_member"]:
            final_members.setdefault(str(b), []).append(st["id"])
    return dict(layout=task["layout"], expected={str(b): want[b] for b in layout_bss}, windows_checked=len(measured),
                window_members=members_by_window, ds_cts_frames_after_warmup=ds_after,
                own_view_nodes=want_views, ap_actions=[b * BSS_ID_STRIDE for b in layout_bss if want[b]["ap_view"]],
                final_members={str(b): sorted(final_members.get(str(b), [])) for b in layout_bss})


def run_cell(task: dict) -> dict:
    """에피소드 하나를 계측과 함께 돌리고 날 재료를 돌려준다(확인·집계 전 — 시험이 `check_params`를 다른 기대값으로 부를 수 있게)."""
    from experiments.burst_spread_measure import instrument_events
    from pedca_sim.harness import run_episode

    _check_task(task)
    scenario = build_scenario(task)
    action, policy = policy_spec(task)
    captured = {}
    with instrument_events(True) as events:
        ep = run_episode(scenario, policy, task["seed"], inspect=lambda env, _policy: captured.update(_capture(env)))
    return dict(scenario=scenario, action=action, ep=ep, captured=captured, events=events)


def measure(task: dict, schedule=None):
    """작업 하나를 돌린다. 반환: (결정적 결과, RL 부가 내용, 벽시계 정보)."""
    from experiments.burst_spread_inputs import TAIL_US, input_records
    from experiments.burst_spread_measure import summarize_events
    from pedca_sim.harness.result import jsonable

    if schedule is not None:
        raise ValueError("정적 작업에는 일정이 없다")
    seed, episode_us, warmup_us = task["seed"], task["episode_us"], task["warmup_us"]
    raw = run_cell(task)
    scenario, action, ep, captured, events = (raw[k] for k in ("scenario", "action", "ep", "captured", "events"))
    params = check_params(task, scenario, ep, captured, action)
    two = task["layout"] == "two"
    phase_a = scenario.phases[0]
    if (phase_a.start_us, phase_a.end_us) != (warmup_us, episode_us):
        raise ValueError("측정 구간이 [warm-up, 끝)이 아님")
    # ---- 활성 VO(설정의 활성 구간에서 — 계획 상수와 맞댄다) ----
    active = {}
    for st in captured["stations"]:
        if st["is_ap"] or not st["vo_enabled"]:
            continue
        spans = st["activity"]
        if spans is None:
            active.setdefault(st["bss"], []).append(st["id"])
        elif list(spans):
            raise ValueError(f"STA {st['id']}: 정적 셀에 부분 활성 구간이 있다 {spans}")
    want_active = {A_BSS: list(A_VO_IDS)}
    if two:
        want_active[B_BSS] = [] if task["neighbour"] == "quiet" else list(B_STA_IDS)
    if {b: active.get(b, []) for b in want_active} != want_active:
        raise ValueError(f"활성 VO STA 불일치 {active}")
    # ---- VO 입력·성공·큐(FIFO 복원 — 기존 정적 measure와 같은 확인) ----
    vo = captured["vo"]
    records = {A_BSS: list(input_records(seed, A_NUM_VO, ARRIVAL, episode_us=episode_us, warmup_us=0))}
    if two:
        records[B_BSS] = list(neighbour_input_records(seed, want_active[B_BSS], episode_us=episode_us))
    success = {}
    for sid, v in vo.items():
        b = v["bss"]
        if sid not in want_active.get(b, []):
            if v["success"] or v["queue"] or v["drops"]["retry"] or v["drops"]["lifetime"]:
                raise ValueError(f"비활성 VO STA {sid}에 트래픽")
            continue
        if v["drops"]["retry"] or v["drops"]["lifetime"]:
            raise ValueError(f"STA {sid}: VO 폐기가 있어 FIFO 복원 불가")
        done = [dict(enqueue_us=e, size_bytes=n, success_us=t) for e, n, t in v["success"]]
        rest = [r for r in records[b] if r["sta_id"] == sid][len(done):]
        if [(r["enqueue_us"], r["size_bytes"]) for r in rest] != [tuple(q) for q in v["queue"]]:
            raise ValueError(f"STA {sid}: 미완료 입력과 실제 큐 불일치")
        success.setdefault(b, {})[sid] = done
    # ---- 채널 기록 ----
    trace = captured["trace"]
    if trace is None or trace.truncated:
        raise ValueError("채널 기록이 없거나 잘렸다")
    frames = trace.frames
    if len(frames) != captured["transmissions"]:
        raise ValueError("채널 기록 수 ≠ 채널 전송 수")
    if sum(f.overlapped for f in frames) != captured["collision_events"]:
        raise ValueError("기록의 겹침 플래그 수 ≠ 채널 충돌 수")
    layout_bss = [A_BSS, B_BSS] if two else [A_BSS]
    blocks = {}
    for b in layout_bss:
        blocks["A" if b == A_BSS else "B"] = _bss_block(
            b, events, [f for f in frames if bss_of(f.tx) == b], records.get(b, []), success.get(b, {}),
            episode_us, warmup_us, want_active[b])
    if two and task["neighbour"] == "quiet" and blocks["B"]["frames_sent"]:
        raise ValueError(f"조용한 이웃이 프레임 {blocks['B']['frames_sent']}개를 보냈다")
    # ---- 영역 전체 ----
    area = summarize_events(events, warmup_us, episode_us)
    histogram = area["vo_data_mpdu_count_distribution"]
    ppdus = sum(histogram.values())
    area["vo_data_mpdu_mean_per_ppdu"] = sum(int(k) * v for k, v in histogram.items()) / ppdus if ppdus else None
    phase = ep.phase_kpi[phase_a.label]
    ds_frames = sum(1 for f in frames if f.kind == "ds_cts" and warmup_us <= f.start_time < episode_us)
    if not ds_frames == area["ds_cts_transmissions"] == phase["ds_transmitted"]:
        raise ValueError("DS-CTS 송신 수 불일치(기록·계측·하네스)")
    if sum(blocks[k]["ds_cts_frames"] for k in blocks) != ds_frames:
        raise ValueError("BSS별 DS-CTS 합 ≠ 영역 DS-CTS")
    rts = {role: sum(area["sources"][f"BE_{role}_pedca{p}"]["rts_attempts"] for p in (0, 1)) for role in ("sta", "ap")}
    if (phase["be_txops_sta"], phase["be_txops_ap"]) != (rts["sta"], rts["ap"]):
        raise ValueError("BE TXOP(하네스) ≠ 계측 BE RTS")
    # ---- RL 부가 파일(조각 원기록) ----
    frags = {("A" if b == A_BSS else "B"): _fragment_columns(records.get(b, []), success.get(b, {})) for b in layout_bss}
    rl = dict(format=1, task_id=task.get("task_id"), task_key=task.get("task_key"), condition=task["condition"],
              item=task["item"], seed=seed, episode_us=episode_us, warmup_us=warmup_us, tail_us=TAIL_US, fragments=frags,
              definitions=dict(fragments=("per BSS active VO STA fragment records in input order (STA, group, fragment); "
                                          "success_us = ACK/BlockAck time, -1 = still queued at episode end")))
    phase_kpi = {label: cs._strip_timing(v) for label, v in ep.phase_kpi.items()}
    result = jsonable(dict(
        format=FORMAT, task=task, layout=task["layout"], condition=task["condition"], item=task["item"],
        name=task["name"], seed=seed, scenario=ep.scenario, policy=ep.policy, episode_us=ep.episode_us,
        window_us=ep.window_us, num_windows=ep.num_windows, fingerprint=ep.fingerprint,
        sta_stats_sha256=captured["sta_stats_sha"],
        L_A_us=blocks["A"]["L_us"], L_B_us=blocks["B"]["L_us"] if two else None,
        bss=blocks,
        area=dict(event_summary=area, phase_kpi=phase_kpi, collision_rate=phase["collision_rate"],
                  channel_transmissions=captured["transmissions"], channel_collision_events=captured["collision_events"],
                  frames_multiset_sha256=_frames_sha(frames), ds_cts_frames=ds_frames),
        final_pedca_params={str(st["id"]): {k: st["pedca"][k] for k in m.PEDCA_KEYS}
                            for st in captured["stations"] if not st["is_ap"] and st["vo_enabled"]},
        final_nodes={str(st["id"]): dict(bss=st["bss"], is_ap=st["is_ap"], member=st["pedca_member"],
                                         be_aifsn=st["edca_aifsn"]["BE"], vo_aifsn=st["edca_aifsn"]["VO"])
                     for st in captured["stations"]},
        params_check=params,
        applied_actions=[dict(window=d["window"], action=d["action"]) for d in ep.decisions if d["applied"]],
        config_summary=ep.config_summary,
        checks=dict(rejections=0, params_active=True, be_txops_equals_be_rts=True, trace_complete=True,
                    ds_cts_counts_consistent=True, fifo_inputs_match=True, no_vo_drops=True,
                    neighbour_silent=(blocks["B"]["frames_sent"] == 0) if two and task["neighbour"] == "quiet" else None),
    ))
    timing = dict(episode_wall_s=ep.wall_s, decision_ms_mean=ep.kpi.get("decision_ms_mean"),
                  decision_ms_max=ep.kpi.get("decision_ms_max"))
    return result, jsonable(rl), jsonable(timing)


# ======================================================================
# 실행기 — `s3_menu_v2`의 실행기 코드를 이름만 바꿔 묶는다(계획 SHA·소스 SHA·재개·실패 기록·RL 부가 파일·관문 강제)
# ======================================================================
def task_schedule(task, bindings=None):
    """정적 셀뿐이라 일정이 없다."""
    return None


def expected_binding(task, eval_plan, eval_sha):
    """평가 단계가 없어 고정(binding)이 없다."""
    return None


def _positive(v) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v > 0


def validate_completion(record, task, plan_sha_value, plan_sources, binding) -> None:
    """완료 기록 하나를 검증한다(재개·요약 공통). 어긋나면 ValueError."""
    tid = task["task_id"]
    if (record.get("format") != FORMAT or record.get("status") != "complete" or record.get("task") != task
            or record.get("plan_sha") != plan_sha_value or not isinstance(record.get("result"), dict)
            or record.get("result_sha") != cs.sha(cs.canonical(record["result"]))):
        raise ValueError(f"완료 기록 구조·SHA 불일치: {tid}")
    if record.get("binding") is not None or binding is not None:
        raise ValueError(f"이 러너의 기록에는 고정(binding)이 없다: {tid}")
    result = record["result"]
    if result.get("task") != task or not cs.HEX64.fullmatch(str(result.get("fingerprint", ""))):
        raise ValueError(f"결과 task·지문 불일치: {tid}")
    checks = result.get("checks", {})
    for key in ("params_active", "be_txops_equals_be_rts", "trace_complete", "ds_cts_counts_consistent",
                "fifo_inputs_match", "no_vo_drops"):
        if checks.get(key) is not True:
            raise ValueError(f"실행 확인 항목 실패({key}): {tid}")
    if checks.get("rejections") != 0:
        raise ValueError(f"거부가 있다: {tid}")
    quiet_two = task["kind"] == "cell" and task["neighbour"] == "quiet"
    if checks.get("neighbour_silent") is not (True if quiet_two else None):
        raise ValueError(f"조용한 이웃 확인 불일치: {tid}")
    if not _positive(result.get("L_A_us")):
        raise ValueError(f"L_A 누락: {tid}")
    has_b = task["kind"] == "cell" and task["neighbour"] != "quiet"
    if has_b != _positive(result.get("L_B_us")) or (not has_b and result.get("L_B_us") is not None):
        raise ValueError(f"L_B 값이 조건과 맞지 않다: {tid}")
    runtime = record.get("runtime", {})
    if runtime.get("source_sha") != plan_sources or not runtime.get("host") or not runtime.get("python_implementation"):
        raise ValueError(f"실행 계보(소스·호스트·인터프리터) 누락: {tid}")


def _rebind(fn, name, **names):
    """`fn`의 코드 객체를 그대로 쓰고 전역 이름 몇 개만 바꿔 묶은 새 함수(`s3_menu_v2_beguard._rebind`와 같은 규칙 — 바꿀 이름은
    그 코드가 실제로 부르는 이름이어야 한다)."""
    missing = set(names) - bg.global_names(fn.__code__)
    if missing:
        raise ValueError(f"{fn.__qualname__}가 부르지 않는 이름: {sorted(missing)}")
    namespace = dict(fn.__globals__)
    namespace.update(names)
    new = types.FunctionType(fn.__code__, namespace, name, fn.__defaults__, fn.__closure__)
    new.__kwdefaults__ = dict(fn.__kwdefaults__ or {})
    new.__doc__ = fn.__doc__
    new.__qualname__ = name
    new.__module__ = __name__
    return new


def gate_passed(compat_path, plan, output=None) -> bool:
    """관문 보고가 이 계획의 PASS인가(관문 짝 전부 비교·일치). `output`의 관문 기록이 있으면 보고가 비교한 기록과 같아야 한다."""
    path = Path(compat_path)
    if not path.is_file():
        return False
    try:
        report = cs.read_json(path)
    except (ValueError, OSError):
        return False
    pairs = report.get("pairs", [])
    seen = sorted([p.get("single") for p in pairs if p.get("equal")] + [p.get("quiet") for p in pairs if p.get("equal")])
    if not (report.get("status") == "PASS" and report.get("plan_sha") == plan_sha(plan)
            and seen == sorted(plan["subsets"]["gate"])):
        return False
    if output is not None:
        for p in pairs:
            for role in ("single", "quiet"):
                record_path = Path(output) / "tasks" / f"{p[role]}.json"
                if record_path.exists() and cs.read_json(record_path).get("result_sha") != p.get(f"{role}_result_sha"):
                    return False
    return True


execute_task = _rebind(m.execute_task, "execute_task", source_hashes=source_hashes, measure=measure)


def _worker(args):
    task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn = args
    return execute_task(task, schedule, binding, plan_sha_value, plan_sources, output, measure_fn=measure_fn)


load_records = _rebind(m.load_records, "load_records", validate_completion=validate_completion,
                       expected_binding=expected_binding)
run_tasks = _rebind(m.run_tasks, "run_tasks", load_plan=load_plan, verify_sources=verify_sources, gate_passed=gate_passed,
                    expected_binding=expected_binding, validate_completion=validate_completion, task_schedule=task_schedule,
                    execute_task=execute_task, _worker=_worker, EXPERIMENT=EXPERIMENT)
#: `s3_menu_v2`에서 다시 묶어 쓰는 함수와 바꾼 이름(시험이 고정한다).
REBOUND_RUNNER = {
    "execute_task": ("source_hashes", "measure"),
    "load_records": ("validate_completion", "expected_binding"),
    "run_tasks": ("load_plan", "verify_sources", "gate_passed", "expected_binding", "validate_completion", "task_schedule",
                  "execute_task", "_worker", "EXPERIMENT"),
}


# ======================================================================
# compat — 관문(단일 BSS 대 2 BSS quiet의 A)
# ======================================================================
GATE_RL_IDENTITY_KEYS = ("task_id", "task_key", "condition")


def compare_gate(single_record, quiet_record, single_rl, quiet_rl) -> tuple[list[dict], dict]:
    """관문 짝 하나. 반환 (비교 행, 보고만 하는 값)."""
    rs, rq = single_record["result"], quiet_record["result"]
    rows = cs.compare_fields("sta_stats_sha256.A", {"x": rs["sta_stats_sha256"]["0"]}, {"x": rq["sta_stats_sha256"]["0"]})
    rows += cs.compare_fields("bss.A", rs["bss"]["A"], rq["bss"]["A"])
    rows += cs.compare_fields("L_A_us", {"x": rs["L_A_us"]}, {"x": rq["L_A_us"]})
    rows += cs.compare_fields("rl.fragments.A", single_rl["fragments"]["A"], quiet_rl["fragments"]["A"])
    rows += cs.compare_fields("rl.meta", {k: v for k, v in single_rl.items() if k not in GATE_RL_IDENTITY_KEYS + ("fragments",)},
                              {k: v for k, v in quiet_rl.items() if k not in GATE_RL_IDENTITY_KEYS + ("fragments",)})
    rows += cs.compare_fields("task", {k: single_record["task"][k] for k in ("item", "seed", "episode_us", "warmup_us")},
                              {k: quiet_record["task"][k] for k in ("item", "seed", "episode_us", "warmup_us")})
    rows += cs.compare_fields("quiet.B.frames_sent", {"x": 0}, {"x": rq["bss"]["B"]["frames_sent"]})
    rows += cs.compare_fields("area.channel_transmissions", {"x": rs["area"]["channel_transmissions"]},
                              {"x": rq["area"]["channel_transmissions"]})
    rows += cs.compare_fields("applied_action", {"x": len(rs["applied_actions"])}, {"x": len(rq["applied_actions"])})
    reported = dict(
        fingerprint_single=rs["fingerprint"], fingerprint_quiet=rq["fingerprint"],
        network_fingerprint_equal=rs["fingerprint"] == rq["fingerprint"],
        collision_events_single=rs["area"]["channel_collision_events"],
        collision_events_quiet=rq["area"]["channel_collision_events"],
        area_frames_multiset_equal=rs["area"]["frames_multiset_sha256"] == rq["area"]["frames_multiset_sha256"],
        L_A_us=rq["L_A_us"])
    return rows, reported


def run_compat(plan_path, output, report=None) -> tuple[int, dict]:
    """관문 비교. 0 = PASS, 1 = 불일치·오류, 3 = 관문 기록이 다 없음."""
    cs.require_cpython("compat")
    plan = load_plan(plan_path)
    records = load_records(plan, output, plan["subsets"]["gate"], require_all=False)
    pairs, errors, missing = [], [], []
    for pair in plan["gate_pairs"]:
        if pair["single"] not in records or pair["quiet"] not in records:
            missing += [t for t in (pair["single"], pair["quiet"]) if t not in records]
            continue
        try:
            rs, rq = records[pair["single"]], records[pair["quiet"]]
            rl_s, rl_q = (cs.read_gzip_json(Path(output) / r["rl_series"]["path"]) for r in (rs, rq))
            rows, reported = compare_gate(rs, rq, rl_s, rl_q)
            mismatches = [r for r in rows if not r["equal"]]
            pairs.append(dict(item=pair["item"], single=pair["single"], quiet=pair["quiet"],
                              single_result_sha=rs["result_sha"], quiet_result_sha=rq["result_sha"],
                              compared_fields=len(rows), equal=bool(rows) and not mismatches, mismatches=mismatches,
                              reported=reported,
                              interpreters=[r["runtime"].get("python_implementation") for r in (rs, rq)]))
        except Exception as exc:
            errors.append(dict(pair=pair, error=repr(exc)))
    mismatched = [p["item"] for p in pairs if not p["equal"]]
    status = "FAIL" if (mismatched or errors) else ("INCOMPLETE" if missing else "PASS")
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status, checked_utc=cs.utc_now(),
                 targets=len(plan["gate_pairs"]), compared=len(pairs), missing=missing, mismatched=mismatched, errors=errors,
                 rule=plan["design"]["gate"]["rule"], pairs=pairs, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "compat.json", value)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[status], value


# ======================================================================
# crosscheck — PyPy 기록 = CPython 기록
# ======================================================================
def crosscheck(plan_path, dir_a, dir_b, report=None) -> tuple[int, dict]:
    """교차 확인 묶음의 두 폴더 기록을 맞댄다. 결과 전체·RL 부가 파일 정확히(합 유래 실수 `cwds_screen.SUM_DERIVED_FLOAT_KEYS`만
    상대 1e-12). 0 = PASS, 1 = FAIL."""
    cs.require_cpython("crosscheck")
    plan = load_plan(plan_path)
    ids = list(plan["subsets"]["cpython-crosscheck"])
    a = load_records(plan, dir_a, ids, require_all=False)
    b = load_records(plan, dir_b, ids, require_all=False)
    shared = [tid for tid in ids if tid in a and tid in b]
    comparisons = []
    for tid in shared:
        rows = cs.compare_fields("result", a[tid]["result"], b[tid]["result"])
        rl_a, rl_b = (cs.read_gzip_json(Path(d) / r[tid]["rl_series"]["path"]) for d, r in ((dir_a, a), (dir_b, b)))
        rows += cs.compare_fields("rl_series", rl_a, rl_b)
        mismatches = [r for r in rows if not r["equal"]]
        comparisons.append(dict(
            task_id=tid, condition=a[tid]["task"]["condition"], item=a[tid]["task"]["item"], seed=a[tid]["task"]["seed"],
            equal=not mismatches, mismatches=mismatches, compared_fields=len(rows),
            result_sha_identical=a[tid]["result_sha"] == b[tid]["result_sha"],
            sum_derived_differences=[r["field"] for r in rows if r["mode"] != "exact" and r["new"] != r["old"]],
            interpreter_a={k: a[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")},
            interpreter_b={k: b[tid]["runtime"].get(k) for k in ("python_implementation", "python_version", "host")}))
    mismatched = [c["task_id"] for c in comparisons if not c["equal"]]
    impls = {c["interpreter_a"]["python_implementation"] for c in comparisons} | \
        {c["interpreter_b"]["python_implementation"] for c in comparisons}
    status = "PASS" if shared == ids and not mismatched else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), status=status, checked_utc=cs.utc_now(),
                 dir_a=str(Path(dir_a).resolve()), dir_b=str(Path(dir_b).resolve()), targets=ids, shared=shared,
                 mismatched=mismatched, interpreters=sorted(impls),
                 rule="exact except sum-derived floats " + ", ".join(sorted(cs.SUM_DERIVED_FLOAT_KEYS)) + " (rel 1e-12)",
                 comparisons=comparisons, interpreter=cs.interpreter())
    if report is not None:
        cs.atomic_json(report, value)
    return (0 if status == "PASS" else 1), value


# ======================================================================
# summarize — 표와 관찰 재료(판정 없음)
# ======================================================================
def estimate(values) -> dict:
    """seed 1–3 값의 평균·t CI95(자유도 2) — `cwds_screen.seed_estimate`."""
    return cs.seed_estimate(values)


def cell_values(records_by_cell, items=ITEMS) -> dict:
    """{조건: {항목: dict(seed별 값)}} — 요약 표의 원재료. records_by_cell[(조건, 항목, seed)] = 결과. 항목 순서 = `items`(계획 항목)."""
    ITEMS = tuple(items)  # noqa: N806
    out = {}
    for c in CONDITIONS:
        out[c] = {}
        for i in ITEMS:
            rows = [records_by_cell[(c, i, s)] for s in SEEDS]
            A = [r["bss"]["A"] for r in rows]
            B = [r["bss"]["B"] for r in rows]
            out[c][i] = dict(
                L_A_us=[r["L_A_us"] for r in rows], L_B_us=[r["L_B_us"] for r in rows],
                group_A_us=[a["group_completion_p95_us"] for a in A], group_B_us=[b["group_completion_p95_us"] for b in B],
                be_A_bytes=[a["be"]["model_success_bytes"] for a in A],
                ds_cts_A=[a["ds_cts_transmissions"] for a in A], ds_cts_B=[b["ds_cts_transmissions"] for b in B],
                pedca_txops_A=[a["pedca_txop_successes"] + a["pedca_txop_failures"] for a in A],
                pedca_txops_B=[b["pedca_txop_successes"] + b["pedca_txop_failures"] for b in B],
                collision_rate=[r["area"]["collision_rate"] for r in rows],
                rts_attempts=[r["area"]["event_summary"]["rts_attempts"] for r in rows],
                txop_failures=[r["area"]["event_summary"]["txop_failures"] for r in rows],
                vo_ampdu_mean=[r["area"]["event_summary"]["vo_data_mpdu_mean_per_ppdu"] for r in rows],
                fingerprint=[r["fingerprint"] for r in rows])
    return out


def _mean_or_none(xs):
    return None if any(x is None for x in xs) else mean(xs)


def ranking(values, condition, allowed=None) -> list[str]:
    """(seed 평균 L_A, 항목 순서)로 정렬한 항목. `allowed`가 있으면 그 항목만. 항목 순서 = `cell_values`가 만든 순서(계획 항목)."""
    ITEMS = list(values[condition])  # noqa: N806
    cand = [i for i in ITEMS if allowed is None or i in allowed]
    return sorted(cand, key=lambda i: (mean(values[condition][i]["L_A_us"]), ITEMS.index(i)))


def guard_of(values, condition) -> dict:
    """결정 74 BE 보호 — `s3_menu_v2_beguard.be_guard` 그대로를 A의 BE 바이트에 부른다(그 함수는 조성마다 돌므로 VO4·BE12 칸 하나만
    읽는다; 다른 조성 칸은 같은 값을 넣고 버린다)."""
    ITEMS = list(values[condition])  # noqa: N806
    be = {i: values[condition][i]["be_A_bytes"] for i in ITEMS}
    g = bg.be_guard(list(ITEMS), {c: be for c in m.COMPOSITIONS})[COMPOSITION]
    return _jl(g)


def summary_value(plan, records, compat, cross) -> dict:
    """요약 본체(순수 — 기록 dict에서)."""
    ITEMS = tuple(plan["design"]["items"])  # noqa: N806  (계획의 항목 — 13 µs K = 15 또는 메뉴 v3 K = 13)
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    by_cell = {}
    for tid in plan["subsets"]["main"]:
        t = tasks[tid]
        by_cell[(t["condition"], t["item"], t["seed"])] = records[tid]["result"]
    values = cell_values(by_cell, ITEMS)
    cells = {}
    for c in CONDITIONS:
        cells[c] = {}
        for i in ITEMS:
            v = values[c][i]
            cells[c][i] = dict(
                {k: v[k] for k in v if k != "fingerprint"},
                L_A_mean_us=mean(v["L_A_us"]), L_B_mean_us=_mean_or_none(v["L_B_us"]),
                group_A_mean_us=mean(v["group_A_us"]), group_B_mean_us=_mean_or_none(v["group_B_us"]),
                be_A_mean_bytes=mean(v["be_A_bytes"]), collision_rate_mean=mean(v["collision_rate"]),
                ds_cts_A_mean=mean(v["ds_cts_A"]), ds_cts_B_mean=mean(v["ds_cts_B"]),
                pedca_txops_A_mean=mean(v["pedca_txops_A"]), pedca_txops_B_mean=mean(v["pedca_txops_B"]),
                rts_attempts_mean=mean(v["rts_attempts"]), txop_failures_mean=mean(v["txop_failures"]),
                vo_ampdu_mean=_mean_or_none(v["vo_ampdu_mean"]))
    guard = {c: guard_of(values, c) for c in CONDITIONS}
    rank = {}
    for variant in VARIANTS:
        rank[variant] = {}
        for c in CONDITIONS:
            allowed = None if variant == "original" else [i for i in ITEMS if i not in guard[c]["excluded"]]
            order = ranking(values, c, allowed)
            rank[variant][c] = dict(order=order, best=order[0], excluded=[] if allowed is None else guard[c]["excluded"],
                                    rank={i: k + 1 for k, i in enumerate(order)})
    cross_cost = {}
    off_place = {}
    for variant in VARIANTS:
        q = rank[variant]["quiet"]["best"]
        cross_cost[variant] = dict(quiet_best=q, conditions={})
        for c in ACTIVE_CONDITIONS:
            best = rank[variant][c]["best"]
            diffs = [x - y for x, y in zip(values[c][q]["L_A_us"], values[c][best]["L_A_us"])]
            cross_cost[variant]["conditions"][c] = dict(best=best, quiet_best_rank=rank[variant][c]["rank"].get(q),
                                                        diffs_us=diffs, estimate=estimate(diffs))
        off_place[variant] = {}
        for c in CONDITIONS:
            best = rank[variant][c]["best"]
            diffs = [x - y for x, y in zip(values[c][OFF]["L_A_us"], values[c][best]["L_A_us"])]
            off_place[variant][c] = dict(rank=rank[variant][c]["rank"].get(OFF), of=len(rank[variant][c]["order"]),
                                         best=best, diffs_us=diffs, estimate=estimate(diffs))
    paired = {}
    for i in ITEMS:
        paired[i] = {}
        for name, a, b, metrics in PAIRS:
            paired[i][name] = {}
            for metric in metrics:
                key = f"{metric}_us"
                diffs = [x - y for x, y in zip(values[a][i][key], values[b][i][key])]
                paired[i][name][metric] = dict(diffs_us=diffs, estimate=estimate(diffs))
    m4 = m.P0_ITEM
    consistency = dict(item=m4, seeds=[dict(
        seed=s, fingerprint_equal=values["pedca-solo"][m4]["fingerprint"][k] == values["pedca-joint"][m4]["fingerprint"][k],
        L_A_equal=values["pedca-solo"][m4]["L_A_us"][k] == values["pedca-joint"][m4]["L_A_us"][k],
        L_B_equal=values["pedca-solo"][m4]["L_B_us"][k] == values["pedca-joint"][m4]["L_B_us"][k])
        for k, s in enumerate(SEEDS)])
    consistency["all_equal"] = all(r["fingerprint_equal"] for r in consistency["seeds"])
    return _jl(dict(
        format=FORMAT, experiment=EXPERIMENT, plan_sha=plan_sha(plan), git_commit=plan["git_commit"],
        decisions=list(DECISIONS), items=list(ITEMS), item_names={i: item_name(i) for i in ITEMS},
        conditions={k: list(v) for k, v in CONDITIONS.items()}, seeds=list(SEEDS),
        time_axis=dict(episode_us=plan["design"]["episode_us"], warmup_us=plan["design"]["warmup_us"]),
        gate=dict(status=compat["status"], pairs=[dict(item=p["item"], equal=p["equal"], **p["reported"])
                                                   for p in compat["pairs"]]),
        crosscheck=dict(status=cross["status"], shared=cross["shared"], interpreters=cross["interpreters"],
                        **({k: cross[k] for k in ("reason", "decision", "representative")} if cross["status"] == "SKIPPED"
                           else {})),
        cells=cells, be_guard=guard, ranking=rank, cross_cost=cross_cost, off_place=off_place, paired=paired,
        consistency=consistency,
        records={tid: records[tid]["result_sha"] for tid in plan["subsets"]["main"]}))


def _ms(us):
    return "—" if us is None else f"{us / 1000:.3f}"


def _ci_ms(est):
    lo, hi = est["ci95"]
    return f"{est['mean'] / 1000:+.3f} [{lo / 1000:+.3f}, {hi / 1000:+.3f}]"


def markdown(value) -> str:
    """요약 md — 표만(판정 문장 없음)."""
    names = value["item_names"]
    lines = ["# 전원 가청 2 BSS 정적 셀 요약 (결정 117)", "",
             f"계획 SHA `{value['plan_sha']}` · 커밋 `{value['git_commit']}` · 시간 축 {value['time_axis']['episode_us'] / 1e6:g} s"
             f" (워밍업 {value['time_axis']['warmup_us'] / 1e6:g} s) · seed {value['seeds']}", "",
             "판정 없음 — 표와 관찰 재료만(결정 117 ⑤). L = 활성 VO STA 가운데 최악 STA의 조각 지연 p95(ms, 결정 73). 기호는 GLOSSARY §16.",
             "", f"관문 {value['gate']['status']} · CPython 교차 확인 {value['crosscheck']['status']}", ""]
    lines += ["| 관문 항목 | A 같음 | 망 지문 같음 | 충돌 수(단일 / quiet) |", "|---|---|---|---|"]
    for p in value["gate"]["pairs"]:
        lines.append(f"| {names[p['item']]} | {p['equal']} | {p['network_fingerprint_equal']} | "
                     f"{p['collision_events_single']} / {p['collision_events_quiet']} |")
    lines.append("")
    for c in CONDITIONS:
        lines += [f"## 조건 {c}", "", "| 순위 | 항목 | L_A 평균 | L_A seed 1–3 | L_B 평균 | 묶음 완료 A | BE A (MB) | 충돌률 | DS-CTS A / B |"
                  " BE 보호 |", "|---|---|---|---|---|---|---|---|---|---|"]
        r = value["ranking"]["original"][c]
        for i in r["order"]:
            x = value["cells"][c][i]
            lines.append(
                f"| {r['rank'][i]} | {names[i]} | {_ms(x['L_A_mean_us'])} | {' / '.join(_ms(v) for v in x['L_A_us'])} | "
                f"{_ms(x['L_B_mean_us'])} | {_ms(x['group_A_mean_us'])} | {x['be_A_mean_bytes'] / 1e6:.3f} | "
                f"{x['collision_rate_mean']:.4f} | {x['ds_cts_A_mean']:.0f} / {x['ds_cts_B_mean']:.0f} | "
                f"{'빠짐' if i in value['ranking']['beguard'][c]['excluded'] else ''} |")
        lines.append("")
        lines.append(f"최선(원래 판) {names[r['best']]} · 최선(BE 보호 판) {names[value['ranking']['beguard'][c]['best']]}")
        lines.append("")
    lines += ["## 교차 비용 — quiet 최선 항목을 켜진 조건에 썼을 때 L_A − 그 조건 최선 (ms, seed 짝, t CI95 자유도 2)", "",
              "| 판 | quiet 최선 | 조건 | 그 조건 최선 | quiet 최선의 순위 | 차이 평균 [CI95] |", "|---|---|---|---|---|---|"]
    for variant in VARIANTS:
        cc = value["cross_cost"][variant]
        for c in ACTIVE_CONDITIONS:
            x = cc["conditions"][c]
            lines.append(f"| {variant} | {names[cc['quiet_best']]} | {c} | {names[x['best']]} | {x['quiet_best_rank']} | "
                         f"{_ci_ms(x['estimate'])} |")
    lines += ["", "## 끔 항목의 자리", "", "| 판 | 조건 | 순위 | 최선 | L_A(끔) − L_A(최선) 평균 [CI95] |", "|---|---|---|---|---|"]
    for variant in VARIANTS:
        for c in CONDITIONS:
            x = value["off_place"][variant][c]
            rank_text = "빠짐" if x["rank"] is None else f"{x['rank']}/{x['of']}"
            lines.append(f"| {variant} | {c} | {rank_text} | {names[x['best']]} | {_ci_ms(x['estimate'])} |")
    lines += ["", "## 항목별 짝 차이 (같은 seed, ms, 평균 [CI95])", ""]
    header = [n for n, _, _, _ in PAIRS]
    lines += ["| 항목 | " + " | ".join(f"{n} L_A" for n in header) + " | " +
              " | ".join(f"{n} L_B" for n, _, _, k in PAIRS if "L_B" in k) + " |",
              "|---|" + "---|" * (len(header) + sum(1 for p in PAIRS if "L_B" in p[3]))]
    for i in value["items"]:
        p = value["paired"][i]
        row = [_ci_ms(p[n]["L_A"]["estimate"]) for n in header]
        row += [_ci_ms(p[n]["L_B"]["estimate"]) for n, _, _, k in PAIRS if "L_B" in k]
        lines.append(f"| {names[i]} | " + " | ".join(row) + " |")
    cons = value["consistency"]
    lines += ["", "## 내부 일치 — M4 pedca-solo 대 pedca-joint", "",
              "| seed | 망 지문 같음 | L_A 같음 | L_B 같음 |", "|---|---|---|---|"]
    for r in cons["seeds"]:
        lines.append(f"| {r['seed']} | {r['fingerprint_equal']} | {r['L_A_equal']} | {r['L_B_equal']} |")
    lines.append("")
    return "\n".join(lines)


def _check_reports(plan, output, compat_path, crosscheck_path) -> tuple[dict, dict]:
    compat = cs.read_json(Path(compat_path) if compat_path else Path(output) / "compat.json")
    if compat.get("status") != "PASS" or compat.get("plan_sha") != plan_sha(plan) or not gate_passed(
            Path(compat_path) if compat_path else Path(output) / "compat.json", plan, output):
        raise ValueError("관문 compat PASS 보고가 없다")
    cross = cs.read_json(crosscheck_path)
    # 표준 타이밍 재실행(결정 129 D4 (나)): `rerun_chain.py skip-crosscheck`가 만든 이 계획의 생략 기록이면 이유·근거를
    # 요약에 싣는다. 다른 계획의 생략 기록·형식 오류는 ValueError.
    skipped = rc.crosscheck_skip(cross, plan_sha(plan))
    if skipped is not None:
        return compat, dict(skipped, shared=[], interpreters=[])
    if (cross.get("status") != "PASS" or cross.get("plan_sha") != plan_sha(plan)
            or cross.get("shared") != plan["subsets"]["cpython-crosscheck"]
            or "CPython" not in cross.get("interpreters", [])):
        raise ValueError("CPython 교차 확인 PASS 보고가 없다")
    records = load_records(plan, output, plan["subsets"]["cpython-crosscheck"])
    for c in cross["comparisons"]:
        tid = c["task_id"]
        side = "a" if Path(cross["dir_a"]) == Path(output).resolve() else ("b" if Path(cross["dir_b"]) == Path(output).resolve()
                                                                           else None)
        if side is None:
            raise ValueError("교차 확인 보고가 이 폴더를 비교하지 않았다")
        if records[tid]["runtime"]["python_implementation"] != c[f"interpreter_{side}"]["python_implementation"]:
            raise ValueError(f"교차 확인 보고와 이 폴더의 기록이 다르다: {tid}")
    return compat, cross


def summarize(plan_path, output, *, crosscheck_path, compat_path=None, summary_dir=None) -> dict:
    cs.require_cpython("summarize")
    plan = load_plan(plan_path)
    compat, cross = _check_reports(plan, output, compat_path, crosscheck_path)
    records = load_records(plan, output, plan["subsets"]["main"])
    value = summary_value(plan, records, compat, cross)
    out = Path(summary_dir) if summary_dir else Path(output) / SUMMARY_DIR
    out.mkdir(parents=True, exist_ok=True)
    cs.atomic_json(out / "obss_static_summary.json", value)
    (out / "obss_static_summary.md").write_text(markdown(value), encoding="utf-8")
    return value


# ======================================================================
# audit — 기록·RL 부가 파일에서 독립적으로 다시 계산(시뮬레이터·요약 함수를 쓰지 않는다)
# ======================================================================
def _a_close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) or isinstance(b, str) or isinstance(a, bool) or isinstance(b, bool):
        return a == b
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _a_worst(columns, warmup_us, episode_us, tail_us) -> tuple:
    """조각 기록 → (최악 STA 조각 p95, 최악 STA 묶음 완료 p95). 모집단 = warmup ≤ epoch < episode − tail. 미완료는 뺀다."""
    frag, groups = {}, {}
    for sid, g, _f, epoch, enq, end in zip(columns["sta_id"], columns["group_id"], columns["fragment_id"],
                                          columns["epoch_us"], columns["enqueue_us"], columns["success_us"]):
        if not warmup_us <= epoch < episode_us - tail_us:
            continue
        if end >= 0:
            frag.setdefault(sid, []).append(end - enq)
        groups.setdefault((sid, g), []).append((epoch, end))
    gdelay = {}
    for (sid, _g), rows in groups.items():
        if len(rows) != 11:
            raise ValueError(f"조각이 11개가 아님: {sid}")
        if all(e >= 0 for _, e in rows):
            gdelay.setdefault(sid, []).append(max(e for _, e in rows) - rows[0][0])
    stas = sorted({sid for sid, _ in groups})
    if not stas or any(s not in frag for s in stas) or any(s not in gdelay for s in stas):
        return None, None
    return max(m._a_pct(frag[s]) for s in stas), max(m._a_pct(gdelay[s]) for s in stas)


def _a_est(xs) -> dict:
    mu = sum(xs) / len(xs)
    half = T95_DF2 * stdev(xs) / math.sqrt(len(xs))
    return dict(mean=mu, ci95=[mu - half, mu + half])


def audit(plan_path, output, *, crosscheck_path, compat_path=None, summary_path=None, report=None) -> tuple[int, dict]:
    """요약을 기록에서 독립적으로 다시 계산해 맞댄다. 0 = PASS, 1 = FAIL(어긋남 또는 다시 계산 중 예외 — 빠진 칸·깨진 파일)."""
    cs.require_cpython("audit")
    problems = []
    psha, n = None, 0
    try:
        psha, n = _audit_body(plan_path, output, crosscheck_path, compat_path, summary_path, problems)
    except Exception as exc:  # 변조로 칸이 빠지거나 파일이 깨진 것도 FAIL로 남긴다(멈추지 않는다)
        problems.append(f"다시 계산 중 예외: {exc!r}")
    status = "PASS" if not problems else "FAIL"
    value = dict(format=FORMAT, experiment=EXPERIMENT, plan_sha=psha, status=status, checked_utc=cs.utc_now(),
                 records=n, problems=problems, interpreter=cs.interpreter())
    cs.atomic_json(report or Path(output) / "audit.json", value)
    return (0 if status == "PASS" else 1), value


def _audit_body(plan_path, output, crosscheck_path, compat_path, summary_path, problems) -> tuple:
    from experiments.burst_spread_inputs import TAIL_US

    def check(cond, what):
        if not cond:
            problems.append(what)

    plan = cs.read_json(plan_path)
    check(plan == load_plan(plan_path), "계획 다시 읽기 불일치")
    ITEMS = tuple(plan["design"]["items"])  # noqa: N806  (계획의 항목 — load_plan이 바탕에서 다시 만든 것과 같다)
    psha = cs.sha(cs.canonical(plan))
    summary = cs.read_json(summary_path or Path(output) / SUMMARY_DIR / "obss_static_summary.json")
    check(summary.get("plan_sha") == psha, "요약의 계획 SHA")
    tasks = {t["task_id"]: t for t in plan["tasks"]}
    values = {}
    for tid in plan["subsets"]["main"]:
        path = Path(output) / "tasks" / f"{tid}.json"
        rec = json.loads(path.read_bytes())
        t = tasks[tid]
        check(rec.get("plan_sha") == psha and rec.get("task") == t, f"{tid}: 계획·작업")
        check(cs.sha(cs.canonical(rec["result"])) == rec.get("result_sha"), f"{tid}: 결과 SHA")
        check(summary["records"].get(tid) == rec.get("result_sha"), f"{tid}: 요약이 고정한 결과 SHA")
        rl_path = Path(output) / rec["rl_series"]["path"]
        check(cs.file_sha(rl_path) == rec["rl_series"]["sha256"], f"{tid}: RL 부가 파일 SHA")
        rl = cs.read_gzip_json(rl_path)
        r = rec["result"]
        check(rl.get("tail_us") == TAIL_US and rl.get("task_id") == tid, f"{tid}: RL 부가 파일 머리")
        la, ga = _a_worst(rl["fragments"]["A"], t["warmup_us"], t["episode_us"], TAIL_US)
        lb = gb = None
        if t["neighbour"] != "quiet":
            lb, gb = _a_worst(rl["fragments"]["B"], t["warmup_us"], t["episode_us"], TAIL_US)
        else:
            check(not rl["fragments"]["B"]["sta_id"], f"{tid}: quiet B 조각")
        check(_a_close(la, r["L_A_us"]) and _a_close(la, r["bss"]["A"]["L_us"]), f"{tid}: L_A 재계산")
        check(_a_close(lb, r["L_B_us"]), f"{tid}: L_B 재계산")
        check(_a_close(ga, r["bss"]["A"]["group_completion_p95_us"]), f"{tid}: 묶음 완료 A")
        check(_a_close(gb, r["bss"]["B"]["group_completion_p95_us"]), f"{tid}: 묶음 완료 B")
        values[(t["condition"], t["item"], t["seed"])] = dict(
            L_A=la, L_B=lb, gA=ga, gB=gb, be=r["bss"]["A"]["be"]["model_success_bytes"], fp=r["fingerprint"])
    for c in CONDITIONS:
        for i in ITEMS:
            cell = summary["cells"][c][i]
            v = [values[(c, i, s)] for s in SEEDS]
            # seed 칸 수를 먼저 본다 — zip은 짧은 쪽에서 멈추므로 칸이 빠진 요약을 조용히 통과시킨다.
            check(all(len(cell[k]) == len(SEEDS) for k in ("L_A_us", "L_B_us", "group_A_us", "group_B_us", "be_A_bytes")),
                  f"{c}/{i}: seed 칸 수")
            check(all(_a_close(x["L_A"], y) for x, y in zip(v, cell["L_A_us"])), f"{c}/{i}: L_A 칸")
            check(_a_close(sum(x["L_A"] for x in v) / 3, cell["L_A_mean_us"]), f"{c}/{i}: L_A 평균")
            check(all(_a_close(x["L_B"], y) for x, y in zip(v, cell["L_B_us"])), f"{c}/{i}: L_B 칸")
            check(all(_a_close(x["gA"], y) for x, y in zip(v, cell["group_A_us"])), f"{c}/{i}: 묶음 완료 칸")
            check(all(_a_close(x["gB"], y) for x, y in zip(v, cell["group_B_us"])), f"{c}/{i}: 묶음 완료 B 칸")
            lb_mean = None if c == "quiet" else sum(x["L_B"] for x in v) / 3
            check(_a_close(lb_mean, cell["L_B_mean_us"]), f"{c}/{i}: L_B 평균")
            check([x["be"] for x in v] == cell["be_A_bytes"], f"{c}/{i}: BE 바이트 칸")
            check(_a_close(sum(x["be"] for x in v) / 3, cell["be_A_mean_bytes"]), f"{c}/{i}: BE 평균")
    # 순위·BE 보호(정확한 유리수 — 결정 74 규칙을 여기서 다시 쓴다)
    from fractions import Fraction
    best, ranks = {}, {}
    for c in CONDITIONS:
        excluded = []
        for i in ITEMS:
            if is_off(i) or not m.is_be5(i):
                continue
            base = m.item_label(m.item_parts(i)[0], m.DEFAULT_EDCA_AIFSN["BE"])
            b5 = sum(Fraction(values[(c, i, s)]["be"]) for s in SEEDS) / 3
            b3 = sum(Fraction(values[(c, base, s)]["be"]) for s in SEEDS) / 3
            if b5 < Fraction(9, 10) * b3:
                excluded.append(i)
        check(summary["be_guard"][c]["excluded"] == excluded, f"{c}: BE 보호 제외 목록")
        for variant in VARIANTS:
            cand = [i for i in ITEMS if variant == "original" or i not in excluded]
            order = sorted(cand, key=lambda i: (sum(values[(c, i, s)]["L_A"] for s in SEEDS), ITEMS.index(i)))
            got_rank = summary["ranking"][variant][c]
            check(got_rank["order"] == order, f"{variant}/{c}: 순위")
            check(got_rank["best"] == order[0] and got_rank["rank"] == {i: k + 1 for k, i in enumerate(order)},
                  f"{variant}/{c}: 최선·순위 번호")
            best[(variant, c)] = order[0]
            ranks[(variant, c)] = {i: k + 1 for k, i in enumerate(order)}
    for variant in VARIANTS:
        q = best[(variant, "quiet")]
        check(summary["cross_cost"][variant]["quiet_best"] == q, f"{variant}: quiet 최선")
        for c in ACTIVE_CONDITIONS:
            cc = summary["cross_cost"][variant]["conditions"][c]
            check(cc["best"] == best[(variant, c)], f"{variant}/{c}: 조건 최선")
            check(cc["quiet_best_rank"] == ranks[(variant, c)].get(q), f"{variant}/{c}: quiet 최선의 순위")
            diffs = [values[(c, q, s)]["L_A"] - values[(c, best[(variant, c)], s)]["L_A"] for s in SEEDS]
            got = cc["estimate"]
            want = _a_est(diffs)
            check(len(got["ci95"]) == 2 and _a_close(got["mean"], want["mean"])
                  and all(_a_close(x, y) for x, y in zip(got["ci95"], want["ci95"])), f"{variant}/{c}: 교차 비용")
        for c in CONDITIONS:
            diffs = [values[(c, OFF, s)]["L_A"] - values[(c, best[(variant, c)], s)]["L_A"] for s in SEEDS]
            place = summary["off_place"][variant][c]
            got, want = place["estimate"], _a_est(diffs)
            check(len(got["ci95"]) == 2 and _a_close(got["mean"], want["mean"])
                  and all(_a_close(x, y) for x, y in zip(got["ci95"], want["ci95"])), f"{variant}/{c}: 끔 자리")
            check(place["best"] == best[(variant, c)] and place["rank"] == ranks[(variant, c)].get(OFF)
                  and place["of"] == len(ranks[(variant, c)]), f"{variant}/{c}: 끔 순위")
    for i in ITEMS:
        for name, a, b, metrics in PAIRS:
            for metric in metrics:
                diffs = [values[(a, i, s)][metric] - values[(b, i, s)][metric] for s in SEEDS]
                got = summary["paired"][i][name][metric]["estimate"]
                want = _a_est(diffs)
                check(len(got["ci95"]) == 2 and _a_close(got["mean"], want["mean"])
                      and all(_a_close(x, y) for x, y in zip(got["ci95"], want["ci95"])), f"{i}/{name}/{metric}: 짝 차이")
    m4 = m.P0_ITEM
    for k, s in enumerate(SEEDS):
        same = values[("pedca-solo", m4, s)]["fp"] == values[("pedca-joint", m4, s)]["fp"]
        check(summary["consistency"]["seeds"][k]["fingerprint_equal"] == same, f"내부 일치 seed {s}")
    compat = cs.read_json(Path(compat_path) if compat_path else Path(output) / "compat.json")
    check(compat.get("status") == "PASS" and compat.get("plan_sha") == psha, "관문 보고")
    check(summary["gate"]["status"] == compat.get("status"), "요약의 관문 상태")
    cross = cs.read_json(crosscheck_path)
    check((cross.get("status") == "PASS" and cross.get("plan_sha") == psha
           and cross.get("shared") == plan["subsets"]["cpython-crosscheck"]) or rc.is_crosscheck_skip(cross, psha),
          "교차 확인 보고(PASS 또는 이 계획의 생략 기록)")
    check(summary["crosscheck"]["status"] == cross.get("status"), "요약의 교차 확인 상태")
    return psha, len(values)


# ======================================================================
# CLI
# ======================================================================
def plan_text(plan) -> str:
    counts = plan["counts"]
    tasks = {t["task_id"]: t for t in plan["tasks"]}

    def cost(tid):
        t = tasks[tid]
        return PYPY_S_PER_RUN["single" if t["kind"] == "single" else t["neighbour"]]

    main = sum(cost(t) for t in plan["subsets"]["main"])
    gate = sum(cost(t) for t in plan["subsets"]["gate"])
    return (f"obss_static 계획: 작업 {counts['total']} (관문 {counts['gate']}, 본 셀 {counts['main']}, "
            f"CPython 교차 확인 {counts['cpython-crosscheck']}) · 예상 PyPy CPU 시간 관문 {gate / 60:.0f}분, 본 셀 "
            f"{main / 3600:.1f}시간(작업자 수로 나눈다; 개발 기계 PyPy 2 s 실행에서 외삽)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="계획 만들기(CPython, 소스 커밋 필요)")
    p.add_argument("--base-item-set", choices=list(off.BASE_ITEM_SETS), default=DEFAULT_BASE,
                   help="끔을 더할 바탕 — menu_v3_be(기본, K = 13, 결정 135 ①) 또는 menu_v2_be(13 µs K = 15 재현)")
    p.add_argument("--plan", required=True)
    p = sub.add_parser("run", help="작업 실행(PyPy·CPython)")
    p.add_argument("--plan", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--subset")
    p.add_argument("--task-ids")
    p.add_argument("--stop-file")
    p.add_argument("--compat", help="관문 보고(기본 <output>/compat.json)")
    p.add_argument("--retry-failed", action="store_true")
    p = sub.add_parser("compat", help="관문 비교(CPython)")
    p.add_argument("--plan", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--report")
    p = sub.add_parser("crosscheck", help="PyPy 기록 = CPython 기록(CPython)")
    p.add_argument("--plan", required=True)
    p.add_argument("--dir-a", required=True)
    p.add_argument("--dir-b", required=True)
    p.add_argument("--report", required=True)
    for name in ("summarize", "audit"):
        p = sub.add_parser(name, help=f"{name}(CPython)")
        p.add_argument("--plan", required=True)
        p.add_argument("--output", required=True)
        p.add_argument("--crosscheck", required=True)
        p.add_argument("--compat")
        if name == "summarize":
            p.add_argument("--summary-dir")
        else:
            p.add_argument("--summary")
            p.add_argument("--report")
    args = parser.parse_args(argv)
    if args.command == "plan":
        cs.require_cpython("plan")
        plan = create_plan(args.plan, args.base_item_set)
        print(plan_text(plan))
        return 0
    if args.command == "run":
        out = run_tasks(args.plan, args.output, workers=args.workers, stop_file=args.stop_file, task_ids=args.task_ids,
                        subset=args.subset, retry_failed=args.retry_failed, compat_path=args.compat)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if not out["failed_this_run"] else 1
    if args.command == "compat":
        code, value = run_compat(args.plan, args.output, args.report)
        print(json.dumps({k: value[k] for k in ("status", "compared", "missing", "mismatched", "errors")}, ensure_ascii=False))
        return code
    if args.command == "crosscheck":
        code, value = crosscheck(args.plan, args.dir_a, args.dir_b, args.report)
        print(json.dumps({k: value[k] for k in ("status", "shared", "mismatched")}, ensure_ascii=False))
        return code
    if args.command == "summarize":
        value = summarize(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                          summary_dir=args.summary_dir)
        print(json.dumps(dict(gate=value["gate"]["status"], best={c: value["ranking"]["original"][c]["best"]
                                                                   for c in CONDITIONS}), ensure_ascii=False))
        return 0
    code, value = audit(args.plan, args.output, crosscheck_path=args.crosscheck, compat_path=args.compat,
                        summary_path=args.summary, report=args.report)
    print(json.dumps({k: value[k] for k in ("status", "records", "problems")}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
