"""`experiments/offline_dqn_loss_fit.py` — DQN 손실 척도 오프라인 맞춤(PREREG-rl-capture-followup-2026-11-26 §3).

git 밖 결과 파일에 기대지 않는다 — 합성 전이만 쓴다.
- 장난감: 한 관측에서 "약함" 항목(M6-be5)은 8번에 1번 큰 벌점(−30), "덜 다침" 항목(M1-be5)은 늘 −1. 평균은 덜 다침이 낫다
  (−1 > −4.19)지만 Huber κ 1의 위치 추정은 약함 쪽(≈ −0.64)이다 → A는 약함을, B·C는 덜 다침을 위로 둔다.
- 합성 학습 폴더(config.json·transitions.csv·final.npz)로 읽기·버퍼 대조·replay 재현·출력 형식·결정성을 본다.
"""

from __future__ import annotations

import csv
import json
import math

import pytest

np = pytest.importorskip("numpy")

from experiments import offline_dqn_loss_fit as m  # noqa: E402
from pedca_sim.agent.menu import MENU_V3_BE_OFF  # noqa: E402

NAMES = [it["name"] for it in MENU_V3_BE_OFF.to_dict()["items"]]
I_ROBUST = NAMES.index("M1-be5")
I_SENS = NAMES.index("M6-be5")
OBS_LOW = (4000.0, 5000.0, 0.2, 16.0, 4.0, 800.0)
OBS_HIGH = (12000.0, 40000.0, 0.3, 24.0, 12.0, 1300.0)


def _cfg(seed: int, dqn_steps: int = 50, q_init: float = -2.0) -> dict:
    return dict(
        algo="dqn", seed=seed, menu=MENU_V3_BE_OFF.to_dict(), feature_set="v3", use_active_sta=True,
        active_pedca_capable=True, allow_placeholder_constants=False, dqn_steps=dqn_steps, epsilon={"start": 0.3},
        policy=dict(gamma=0.9, q_init=q_init, hidden=[32, 32], lr=1e-3, batch_size=32, buffer_size=50000, target_sync=50),
    )


def _toy_run(seed: int = 0, n: int = 64) -> m.RunData:
    """별칭 관측 장난감 — 모듈 독스트링. 높은 밀도 관측(OBS_HIGH)은 보상 0의 자기 고리라 Q ≈ 0으로 두 항목에 같다."""
    s, a, r, s2 = [], [], [], []
    for k in range(n):
        s += [OBS_LOW, OBS_LOW, OBS_HIGH]
        a += [I_SENS, I_ROBUST, I_ROBUST]
        r += [-30.0 if k % 8 == 7 else -0.5, -1.0, 0.0]
        s2 += [OBS_HIGH, OBS_HIGH, OBS_HIGH]
    N = len(a)
    return m.RunData("toy", _cfg(seed), np.array(s), np.array(a, dtype=np.int64), np.array(r), np.array(s2),
                     np.ones(N, dtype=np.int64), np.full(N, 3, dtype=np.int64),
                     np.array(["vo4_be12"] * N), np.array(["vo12_be12"] * N))


# ----------------------------------------------------------------------
def test_item_family_k13():
    fam = {nm: m.item_family(nm) for nm in NAMES}
    assert {nm for nm, f in fam.items() if f == "sensitive"} == {"M3", "M6", "M3-be5", "M6-be5"}
    assert {nm for nm, f in fam.items() if f == "robust"} == {"M1", "M4", "M1-be5", "M4-be5", "OFF"}
    assert {nm for nm, f in fam.items() if f == "other"} == {"M7", "M8", "M7-be5", "M8-be5"}


def test_compositions_parse():
    assert m.compositions("S3T-vo4_be12-vo12_be0") == ("vo4_be12", "vo12_be0")
    with pytest.raises(ValueError):
        m.compositions("S3a")


def test_variants_definition():
    assert m.REWARD_DIVISOR == 32.0 and 2 ** 4 < 30.46 <= m.REWARD_DIVISOR  # 30.46 이상인 가장 작은 2의 거듭제곱
    assert (m.VARIANTS["A"].reward_divisor, m.VARIANTS["A"].huber_delta) == (1.0, 1.0)
    assert m.VARIANTS["B"].huber_delta == m.UNCLIPPED_DELTA and m.VARIANTS["B"].reward_divisor == 1.0
    assert m.VARIANTS["C"].reward_divisor == 32.0 and m.VARIANTS["C"].q_init_divisor == 32.0
    assert m.VARIANTS["C_q24"].q_init_divisor == 1.0
    pol = m.build_policy(_cfg(1, q_init=-24.0), m.VARIANTS["C"])
    assert pol.q_init == pytest.approx(-0.75) and pol.huber_delta == 1.0


@pytest.mark.parametrize("seed", [0, 1])
def test_toy_huber_ties_squared_and_scaled_separate(seed):
    """A: Huber 위치 추정 → 약함 항목이 위(간격 < 0). B·C: 평균 → 덜 다침 항목이 위(간격 > 0)."""
    run = _toy_run(seed)
    probe = np.array([OBS_LOW])
    out = {}
    for v in ("A", "B", "C"):
        pol = m.fit(run, m.VARIANTS[v], "uniform", steps=2000)
        q = m.q_matrix(pol, probe)[0] * m.VARIANTS[v].reward_divisor
        out[v] = (q[I_ROBUST], q[I_SENS])
    # 이론값: Huber κ 1 위치 ≈ −0.643, 평균 −4.19(= 7/8·−0.5 + 1/8·−30), 덜 다침 −1.
    assert out["A"][1] == pytest.approx(-0.643, abs=0.25)
    assert out["A"][0] - out["A"][1] < -0.1
    assert out["B"][1] == pytest.approx(-4.19, abs=0.8)
    assert out["B"][0] - out["B"][1] > 1.5
    assert out["C"][1] == pytest.approx(-4.19, abs=1.2)
    assert out["C"][0] - out["C"][1] > 1.5


def test_fit_deterministic_and_variants_share_init():
    run = _toy_run(3, n=16)
    p1 = m.fit(run, m.VARIANTS["B"], "uniform", steps=100)
    p2 = m.fit(run, m.VARIANTS["B"], "uniform", steps=100)
    for x, y in zip(p1.online.params(), p2.online.params()):
        assert np.array_equal(x, y)
    a = m.build_policy(run.cfg, m.VARIANTS["A"])
    b = m.build_policy(run.cfg, m.VARIANTS["B"])
    for x, y in zip(a.online.params(), b.online.params()):
        assert np.array_equal(x, y)  # 같은 초기화 seed — q_init이 같은 변형끼리 망이 같다


def test_fit_rejects_bad_schedule():
    run = _toy_run(0, n=4)
    with pytest.raises(ValueError):
        m.fit(run, m.VARIANTS["A"], "nope")
    with pytest.raises(ValueError):
        m.fit(run, m.VARIANTS["A"], "replay", steps=5)


def test_choice_stats_counts_and_gap():
    q = np.zeros((3, len(NAMES)))
    q[0, I_SENS] = 1.0
    q[1, I_ROBUST] = 1.0
    q[2, NAMES.index("M7")] = 1.0
    st = m.choice_stats(q, NAMES, gap_scale=32.0)
    assert st["n"] == 3
    assert (st["frac_sensitive"], st["frac_robust"], st["frac_other"]) == pytest.approx((1 / 3, 1 / 3, 1 / 3))
    assert st["q_gap_mean"] == pytest.approx(0.0)
    assert st["counts"]["M6-be5"] == 1 and st["top_item"] == "M7"  # 개수 동률이면 앞 인덱스(M7 4 < M1-be5 6)
    q2 = np.zeros((2, len(NAMES)))  # 전부 동률 → argmax 0(M1)
    st2 = m.choice_stats(q2, NAMES)
    assert st2["top_item"] == "M1" and st2["frac_robust"] == 1.0


# ----------------------------------------------------------------------
# 합성 학습 폴더 — 학습 절차를 그대로 흉내 내(replay A) final.npz를 만든다
# ----------------------------------------------------------------------
def _write_run(tmp_path, seed: int = 7, rounds: int = 3, episodes: int = 4):
    rng = np.random.default_rng(seed)
    cfg = _cfg(seed, dqn_steps=20, q_init=-5.0)
    rows = []
    pairs = (("vo4_be12", "vo12_be12"), ("vo4_be12", "vo12_be0"), ("vo12_be12", "vo4_be12"))
    for rnd in range(1, rounds + 1):
        for ep in range(episodes):
            first, second = pairs[(rnd + ep) % len(pairs)]
            obs = [float(v) for v in (rng.uniform(2000, 9000), rng.uniform(3000, 60000), rng.uniform(0.1, 0.4),
                                      24.0, 4.0 if first == "vo4_be12" else 12.0, rng.uniform(200, 1500))]
            for step in range(14):
                nxt = [obs[0] * rng.uniform(0.8, 1.2), obs[1] * rng.uniform(0.8, 1.2), obs[2], 24.0,
                       4.0 if (first == "vo4_be12" and step < 7) else 12.0, obs[5]]
                act = int(rng.integers(0, len(NAMES)))
                rows.append({
                    "round": rnd, "worker": ep, "scenario": f"S3T-{first}-{second}", "sim_seed": 1000 + ep, "step": step,
                    **dict(zip(m.S_COLUMNS, obs)), "action": act, "action_name": NAMES[act],
                    "reward": float(-rng.gamma(2.0, 1.0)), **dict(zip(m.S2_COLUMNS, nxt)),
                })
                obs = nxt
    d = tmp_path / f"main_dqn_s{seed}"
    d.mkdir()
    (d / "config.json").write_text(json.dumps(cfg))
    with open(d / "transitions.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    run = m.load_run(d)
    m.fit(run, m.VARIANTS["A"], "replay").save(d / "final.npz")
    return d


def test_load_run_and_checkpoint_match(tmp_path):
    d = _write_run(tmp_path)
    run = m.load_run(d)
    assert len(run.r) == 3 * 4 * 14 and m.total_steps(run) == 3 * 20
    ck = m.check_against_checkpoint(run, d / "final.npz")
    assert ck["buffer_matches_transitions"] and ck["train_steps_done"] == 60 and ck["huber_delta"] == 1.0
    mask = m.probe_mask(run)
    assert np.all(run.first_comp[mask] == "vo4_be12") and set(run.steps[mask].tolist()) == {3, 4, 5, 6, 7}
    assert m.probe_mask(run, "steady").sum() + m.probe_mask(run, "boundary").sum() == mask.sum()


def test_load_run_rejects_non_dqn(tmp_path):
    d = _write_run(tmp_path)
    cfg = json.loads((d / "config.json").read_text())
    cfg["algo"] = "tabq"
    (d / "config.json").write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        m.load_run(d)


def test_main_outputs_and_replay_reproduces(tmp_path):
    root = tmp_path / "runs"
    root.mkdir()
    _write_run(root, seed=7)
    _write_run(root, seed=8)
    out = tmp_path / "out"
    res = m.main(["--runs-root", str(root), "--out", str(out), "--seeds", "7-8", "--variants", "A,B,C"])
    for f in ("summary.json", "summary.md", "per_policy.csv"):
        assert (out / f).exists()
    pooled = {(r["schedule"], r["variant"], r["group"]): r for r in res["pooled"]}
    rep = pooled[("replay", "A", "all")]
    assert rep["agree_trained"] == 1.0 and rep["max_weight_diff_vs_final"] < 1e-9  # 학습 절차 그대로면 같은 망
    assert pooled[("trained", "final.npz", "all")]["n"] == rep["n"] > 0
    c = pooled[("uniform", "C", "all")]
    assert c["q_gap_mean_rescaled"] == pytest.approx(32.0 * c["q_gap_mean"])
    with open(out / "per_policy.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    # 정책 2 × (학습 정책 + 일정 2 × 변형 3) × 탐침 묶음 3
    assert len(rows) == 2 * (1 + 2 * 3) * 3
    assert all(int(r["n"]) == sum(int(r[f"n_{nm}"]) for nm in NAMES) for r in rows)
    js = json.loads((out / "summary.json").read_text())
    assert js["meta"]["reward_divisor"] == 32.0 and js["meta"]["seeds"] == [7, 8]
    # 결정성 — 같은 입력이면 같은 값
    res2 = m.main(["--runs-root", str(root), "--out", str(tmp_path / "out2"), "--seeds", "7-8", "--variants", "A,B,C"])
    for r1, r2 in zip(res["pooled"], res2["pooled"]):
        for key in ("frac_sensitive", "q_gap_mean", "agree_trained", "counts"):
            v1, v2 = r1[key], r2[key]
            assert v1 == v2 or (isinstance(v1, float) and math.isnan(v1) and math.isnan(v2))
