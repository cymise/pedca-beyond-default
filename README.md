# pedca-beyond-default

**English** | [한국어](README.ko.md)

Code for verifying and reproducing the results of the paper
**"Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?"**

The repository implements Prioritized EDCA (P-EDCA) from the IEEE 802.11bn (Wi-Fi 8) draft in a discrete-time MAC
simulator with a 1 µs time step. On top of the simulator, it evaluates static configurations, measures the headroom
(the upper bound on the gain) of each scenario, and evaluates a rule-based controller and reinforcement learning
(TabularQ, DQN) controllers. [REPRODUCE.md](REPRODUCE.md) lists the script that produces each table, figure and
in-text number of the paper.

## Citation

```bibtex
@article{moon_beyond_default_pedca,
  author  = {Moon, Juseong and Kim, Ronny Yongho},
  title   = {Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?},
  journal = {(to be updated after publication)},
  year    = {(TBD)},
  note    = {DOI: (TBD)}
}
```

## What is included and what is not

| Path | Contents |
|---|---|
| `pedca_sim/` | The P-EDCA simulator core (EDCA, P-EDCA, DS-CTS, traffic, PHY timing model), the evaluation harness (`harness/`), and the RL environment and learners (`agent/`) |
| `experiments/` | Experiment runners for the paper, summary and audit scripts, and the figure script `paper_a_figures.py` |
| `experiments/plans/` | Run plans fixed in advance (checked byte for byte against the committed plans) |
| `tests/` | Unit and regression tests, including `tests/test_activity.py`, which pins the fingerprints of the simulator results |
| `pedca_gui/` | A local GUI for viewing simulator results (standard library only, not used for the paper results) |

**Result data are not included.** The experiment results (CSV and JSON files and training checkpoints under
`experiments/results/`) are not part of the repository. Regenerate them with the commands in REPRODUCE.md. All seeds
are fixed, so the same command produces byte-identical results.

## Requirements

- Python 3.10 or later (the simulator core uses only the standard library)
- Tests: `pytest` 7 or later and `pytest-xdist` 3 or later
- Large runs: PyPy 3 (recommended for the simulation workers; its results are byte-identical to those of CPython)
- DQN training and the evaluation-plan steps that read DQN checkpoints: numpy (training used Python 3.11, numpy 1.26.4,
  and single-threaded BLAS)
- Figures: matplotlib (not needed with `--data-only`, which produces the data without the figures)
- The experiment runners record the git commit and source hashes in each run plan, so run them **inside a git
  repository, from a clean, committed working tree**.

## Quick start

```bash
git clone https://github.com/cymise/pedca-beyond-default.git
cd pedca-beyond-default
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Tests (the pyproject settings make pytest-xdist run in parallel on all cores)
python3 -m pytest -q

# Run the simulator alone (0.5 s of simulated time, a few seconds of wall time)
python3 -m pedca_sim run --sim-time 500000 --num-sta 8 --num-vo 2 --seed 1
```

The last command prints the number of successful frames per AC, the VO delay quantiles, the number of DS-CTS
transmissions, and similar counts. It only checks that the CLI works, and its traffic differs from the traffic model
of the paper. For the order of the paper experiments, their commands, and how the result files map to the tables and
figures of the paper, see **[REPRODUCE.md](REPRODUCE.md)**.

## Notes on the code comments

The code comments and docstrings are written in Korean. "결정 N" (decision N) in the comments and in the summary
output strings is an entry number in the first author's internal research log, and "저자" (author) refers to the
first author of this paper. Internal document names and section numbers in the comments (for example
`DESIGN-agent-policy §7.20` and `GLOSSARY`) refer to the same internal log. The log is not part of this repository and
is not needed to reproduce the results.

## License

MIT. See [LICENSE](LICENSE).
