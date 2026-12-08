"""Which of a run's ready research jobs may start now, given where the run runs.

See ``docs/design/resource-aware-dispatch.md``: a research job *reserves* what its plan says it needs when it
starts, against the capacity of the run's environment; the GPUs themselves are *claimed* only when a compute job
runs (``aurora.compute``).
"""

from aurora.scheduling.dispatch import Capacity, Ledger, Need, capacity_of, capacity_note, never_fits, pick

__all__ = ["Capacity", "Ledger", "Need", "capacity_of", "capacity_note", "never_fits", "pick"]
