"""P-EDCA-SIM V2: IEEE 802.11bn (Wi-Fi 8) P-EDCA 이산시간 채널 접근 시뮬레이터.

표준 근거:
  - IEEE Std 802.11-2020 : EDCA (10.23.2), IFS (10.3.2.3), 백오프 (10.23.2.2/10.23.2.4)
  - IEEE P802.11bn/D2.0 §37.2.2 : Prioritized EDCA (P-EDCA)
  - IEEE P802.11bn/D2.0 §9.4.2.360.3 : P-EDCA Operation Parameters field

모든 출처와 코드 사용처, 검증 상태는 docs/REFERENCES.md 에 정리되어 있다.
"""

from .config import (
    AC_LIST,
    MSDU_LIFETIME_DEFAULT_US,
    AgileMode,
    BssConfig,
    EdcaConfig,
    IcrMode,
    PedcaConfig,
    PhyConfig,
    PhyModel,
    SimConfig,
    TimingConfig,
    TrafficConfig,
    apply_paper_timing,
    paper_compat_pedca,
    paper_timing,
)
from .metrics import RunResult, StaStats, jains_fairness, latency_fairness, percentile
from .rng import RngStreams
from .runner import run_many
from .topology import Node, PathLossModel, Position, Topology
from .trace import FrameRecord, ReceptionRecord, Trace
from .simulator import Simulator
from .traffic import CbrFlow, FlowSource, UniformPeriodFlow

__version__ = "2.0.0"

__all__ = [
    "AC_LIST",
    "MSDU_LIFETIME_DEFAULT_US",
    "AgileMode",
    "BssConfig",
    "CbrFlow",
    "EdcaConfig",
    "FlowSource",
    "IcrMode",
    "PedcaConfig",
    "Node",
    "PathLossModel",
    "PhyConfig",
    "Position",
    "PhyModel",
    "RngStreams",
    "RunResult",
    "SimConfig",
    "Simulator",
    "StaStats",
    "TimingConfig",
    "FrameRecord",
    "ReceptionRecord",
    "Topology",
    "Trace",
    "TrafficConfig",
    "UniformPeriodFlow",
    "jains_fairness",
    "run_many",
    "latency_fairness",
    "apply_paper_timing",
    "paper_compat_pedca",
    "paper_timing",
    "percentile",
]
