"""Pippin: An agent harness for long-horizon open-ended AutoResearch
in computational materials science.

Pippin spans the complete research lifecycle from initial ideation to
manuscript writing, coupling three mechanisms:
  1. Execution Robustness — pre-flight verification, expert-distilled skills,
     and just-in-time auditing.
  2. Epistemic Adaptability — persistent research artifacts and an evolving
     scientific mental model.
  3. Collective Intelligence — a heterogeneous multi-agent round table with
     targeted human oversight.
"""

from __future__ import annotations

from pippin.legacy import mirror_env

__version__ = "0.1.0"
__all__ = ["__version__"]

mirror_env()    # settings from before the rename still count (see pippin.legacy)
