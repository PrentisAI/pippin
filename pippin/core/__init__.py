"""Core engine — orchestrates the full ideation-to-paper pipeline.

The :class:`ResearchEngine` drives the complete Pippin lifecycle:
roundtable → screening → planning → research loop → analysis → writing.
Analysis may loop back to research if more data is needed.
"""

from __future__ import annotations

from pippin.core.engine import CampaignResult, ResearchEngine
from pippin.core.events import Event, EventBus, EventHandler
from pippin.core.lifecycle import IterationResult, ResearchIteration
from pippin.core.registry import ComponentRegistry

__all__ = [
    "EventBus",
    "Event",
    "EventHandler",
    "ComponentRegistry",
    "ResearchEngine",
    "CampaignResult",
    "ResearchIteration",
    "IterationResult",
]
