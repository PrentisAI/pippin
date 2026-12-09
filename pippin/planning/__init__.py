"""Experiment planning subsystem (Phase 6).

Provides the :class:`ExperimentPlanner` (LLM-driven decomposition of a
proposal into a DAG of computational jobs), a :class:`DependencyGraph` for
scheduling, and a :class:`PreflightVerifier` for pre-execution checks.
"""

from pippin.planning.dependency_graph import DependencyGraph
from pippin.planning.planner import ExperimentPlanner
from pippin.planning.preflight import PreflightVerifier

__all__ = [
    "DependencyGraph",
    "ExperimentPlanner",
    "PreflightVerifier",
]
