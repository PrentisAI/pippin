"""Agent implementations for Pippin pipeline stages.

Re-exports all agent classes and the base abstractions.
"""

from pippin.agents.analyzer import AnalyzerAgent
from pippin.agents.base import (
    Agent,
    AgentAction,
    AgentActionType,
    AgentContext,
    AgentRole,
)
from pippin.agents.roundtable import Roundtable, RoundtableChair, RoundtableSeat
from pippin.agents.writer import WriterAgent

__all__ = [
    # Base
    "Agent",
    "AgentAction",
    "AgentActionType",
    "AgentContext",
    "AgentRole",
    # Agents
    "AnalyzerAgent",
    "WriterAgent",
    # Roundtable
    "Roundtable",
    "RoundtableChair",
    "RoundtableSeat",
]
