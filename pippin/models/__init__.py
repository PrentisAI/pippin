"""Pydantic data models for Pippin.

Every persisted record carries a ``schema_version`` field so that future
migrations can be handled gracefully.
"""

from __future__ import annotations

from pippin.models.artifacts import (
    ExperimentRecord,
    Observation,
    ResearchArtifacts,
)
from pippin.models.audit import (
    AuditOutcome,
    AuditRecord,
    AuditTrigger,
    ConsistencyCategory,
)
from pippin.models.claims import ScientificClaim
from pippin.models.experiment import (
    DependencyEdge,
    ExperimentJob,
    ExperimentPlan,
    JobResult,
    PreflightResult,
)
from pippin.models.human import (
    HumanIntervention,
    InterventionCategory,
    InterventionType,
)
from pippin.models.mental_model import (
    CausalRelationship,
    Hypothesis,
    ScientificMentalModel,
)
from pippin.models.roundtable import (
    ConvergenceJudgment,
    IdeaScore,
    RoundtableProposal,
    SeatContribution,
)

__all__ = [
    # artifacts
    "ExperimentRecord",
    "Observation",
    "ResearchArtifacts",
    # audit
    "AuditOutcome",
    "AuditRecord",
    "AuditTrigger",
    "ConsistencyCategory",
    # claims
    "ScientificClaim",
    # experiment
    "DependencyEdge",
    "ExperimentJob",
    "ExperimentPlan",
    "JobResult",
    "PreflightResult",
    # human
    "HumanIntervention",
    "InterventionCategory",
    "InterventionType",
    # mental_model
    "CausalRelationship",
    "Hypothesis",
    "ScientificMentalModel",
    # roundtable
    "ConvergenceJudgment",
    "IdeaScore",
    "RoundtableProposal",
    "SeatContribution",
]
