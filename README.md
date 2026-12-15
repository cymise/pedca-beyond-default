# pedca-beyond-default

논문 **"기본값을 넘어: 차세대 무선랜 P-EDCA 적응은 언제 이득이 되는가"**
(*Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?*)의
결과를 검증하고 다시 만들기 위한 코드 저장소다.

IEEE 802.11bn(Wi-Fi 8) 초안의 Prioritized EDCA(P-EDCA)를 1 µs 이산 시간 MAC 시뮬레이터로 구현하고,
그 위에서 정적 설정 평가, 시나리오별 상한(headroom) 측정, 규칙 제어기와 강화학습(TabularQ, DQN) 제어기의
평가를 수행한다. 논문의 모든 표와 그림이 어느 스크립트에서 나오는지는 [REPRODUCE.md](REPRODUCE.md)에 정리했다.

## 인용

```bibtex
@article{moon_beyond_default_pedca,
  author  = {Moon, Juseong},
  title   = {Beyond the Default: When Does Adaptive Prioritized EDCA Pay Off in Next-Generation WLANs?},
  journal = {(게재 정보 확정 후 갱신)},
  year    = {(미정)},
  note    = {DOI: (미정)}
}
```

## 들어 있는 것과 없는 것

| 경로 | 내용 |
|---|---|
| `pedca_sim/` | P-EDCA 시뮬레이터 본체(EDCA, P-EDCA, DS-CTS, 트래픽, PHY 시간 모형), 평가 하네스(`harness/`), RL 환경과 학습기(`agent/`) |
| `experiments/` | 논문 실험 러너, 요약과 감사(audit) 스크립트, 그림 스크립트 `paper_a_figures.py` |
| `experiments/plans/` | 사전에 고정해 둔 실행 계획 파일(커밋된 계획과 바이트 단위로 대조된다) |
| `tests/` | 단위 시험과 회귀 시험(시뮬레이터 결과 지문을 고정하는 `tests/test_activity.py` 포함) |
| `pedca_gui/` | 시뮬레이터 결과를 보는 로컬 GUI(표준 라이브러리만 사용, 논문 결과와는 무관) |

**결과 데이터는 들어 있지 않다.** 실험 결과(`experiments/results/` 아래의 CSV, JSON, 학습 체크포인트)는
저장소에 포함하지 않으며, REPRODUCE.md의 명령으로 다시 만든다. seed가 모두 고정되어 있어 같은 명령은
같은 바이트의 결과를 낸다.

## 요구 사항

- Python 3.10 이상(시뮬레이터 본체는 표준 라이브러리만 사용)
- 시험: `pytest` 7 이상, `pytest-xdist` 3 이상
- 대규모 실행: PyPy 3(시뮬레이션 워커용 권장, CPython과 결과가 바이트 단위로 같다)
- DQN 학습과 DQN 체크포인트를 읽는 평가 계획 단계: numpy(학습은 Python 3.11 + numpy 1.26.4, BLAS 단일 스레드로 수행)
- 그림: matplotlib(`--data-only`로 그림 없이 데이터만 만들 때는 필요 없다)
- 실험 러너는 실행 계획에 git 커밋과 소스 해시를 기록하므로 **git 저장소 안에서, 커밋된 깨끗한 작업 트리로** 실행해야 한다.

## 빠른 시작

```bash
git clone <이 저장소 URL> pedca-beyond-default
cd pedca-beyond-default
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 시험(pyproject 설정으로 pytest-xdist가 코어 수만큼 병렬 실행한다)
python3 -m pytest -q

# 시뮬레이터 단독 실행(0.5 s 모의 시간, 몇 초 걸린다)
python3 -m pedca_sim run --sim-time 500000 --num-sta 8 --num-vo 2 --seed 1
```

마지막 명령은 AC별 성공 프레임 수, VO 지연 분위수, DS-CTS 전송 횟수 등을 출력한다. 이것은 CLI 동작 확인용이며
논문의 트래픽 모델과는 다르다. 논문 실험의 실행 순서와 명령, 결과 파일과 논문 표/그림의 대응은
**[REPRODUCE.md](REPRODUCE.md)** 를 본다.

## 코드 주석의 표기

주석과 요약 출력 문자열에 나오는 "결정 N"은 저자의 내부 연구 기록 번호이고, "저자"는 이 논문의 저자를 가리킨다.
주석에 나오는 내부 문서 이름과 절 번호(예: `DESIGN-agent-policy §7.20`, `GLOSSARY`)도 같은 내부 기록을 가리킨다.
이 기록은 저장소에 포함하지 않으며, 결과를 다시 만드는 데에는 필요 없다.

## 라이선스

MIT. [LICENSE](LICENSE)를 본다.
