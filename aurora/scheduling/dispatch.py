"""Reserve, then claim: admitting a run's research jobs against the capacity of its environment.

* :class:`Need` is what a job's plan says it needs (``resource_requirements``, written by the planner).
* :class:`Capacity` is what the run's environment can give at once, from the run's config (which the Environments
  page filled in): this Mac's container, a GPU machine over SSH, or a cluster that queues GPU work itself.
* :class:`Ledger` holds the reservations of the research jobs running now; :func:`pick` chooses the next job that
  fits, the one on the longest remaining chain first.

A reservation is soft: it keeps agents from starting work that could only wait in a queue.  The GPUs themselves are
handed out (claimed) only when a compute job runs, by :mod:`aurora.compute`.  CPUs and memory are counted only when
the work runs in the run's own container or machine; GPUs only where the environment has some.  An environment with
no GPUs runs GPU-hungry jobs anyway (on CPUs, as before): the planner is told there are none.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import Any

_NUM = re.compile(r"[-+]?\d*\.?\d+")
STARVE_AFTER_S = 30 * 60   # a job first in line this long stops smaller ones from going past it


def _num(value: Any) -> float:
    """A number from a plan's field: 2, "2", "16GB", "1.5 h" (0 when there is none)."""
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) and value > 0 else 0.0
    m = _NUM.search(str(value or ""))
    return max(0.0, float(m.group())) if m else 0.0


def _hours(text: str) -> float | None:
    try:
        from aurora.compute.slurm import parse_time
        return parse_time(text) / 3600
    except (ValueError, ImportError):
        return None


@dataclass(frozen=True)
class Need:
    gpus: int = 0
    gpu_name: str = ""
    cpus: float = 0.0          # 0: the plan did not say
    memory_gb: float = 0.0
    hours: float = 0.0

    @classmethod
    def of(cls, req: dict[str, Any] | None) -> Need:
        r = req if isinstance(req, dict) else {}
        gpu = r.get("gpu")
        gpus = next((_num(r[k]) for k in ("num_gpus", "gpus", "n_gpus", "gpu_count") if k in r), 0.0)
        if not gpus and isinstance(gpu, (int, float)) and not isinstance(gpu, bool):
            gpus = _num(gpu)            # {"gpu": 2}
        name = next((str(r[k]) for k in ("gpu_name", "gpu_type") if r.get(k)), "")
        if not name and isinstance(gpu, str) and not _NUM.fullmatch(gpu.strip()):
            name = gpu.strip()          # {"gpu": "H100"}
            gpus = gpus or 1.0
        cpus = next((_num(r[k]) for k in ("cpus", "num_cpus", "cpu", "cores") if k in r), 0.0)
        mem = next((_num(r[k]) for k in ("memory_gb", "mem_gb", "memory", "ram_gb") if k in r), 0.0)
        hours = next((_num(r[k]) for k in ("wall_time_hours", "hours", "time_hours") if k in r), 0.0)
        return cls(gpus=int(math.ceil(gpus)), gpu_name=name[:40], cpus=cpus, memory_gb=mem, hours=hours)

    @property
    def size(self) -> float:
        """For ordering: GPUs weigh most, then CPUs, then memory."""
        return self.gpus * 1000 + self.cpus + self.memory_gb / 8

    def words(self) -> str:
        parts = []
        if self.gpus:
            parts.append(f"{self.gpus} {self.gpu_name + ' ' if self.gpu_name else ''}GPU{'s' if self.gpus != 1 else ''}")
        if self.cpus:
            parts.append(f"{self.cpus:g} CPUs")
        if self.memory_gb:
            parts.append(f"{self.memory_gb:g} GB")
        if self.hours:
            parts.append(f"{self.hours:g} h")
        return ", ".join(parts) or "nothing in particular"


@dataclass(frozen=True)
class Capacity:
    where: str                       # in plain words: "This Mac", "Lab cluster"
    gpus: int | None = 0             # None: something else queues GPU work (a cluster), or it is not known
    cpus: float | None = None        # None: not counted (the work runs elsewhere)
    memory_gb: float | None = None
    gpus_per_job: int | None = None  # most GPUs one compute job may ask for
    hours: float | None = None       # longest a compute job may run
    gpu_jobs: int | None = None      # GPU jobs of the run at once (a cluster's or GPU machine's max_jobs)
    unlimited: bool = False          # scripted runs: everything fits

    @classmethod
    def everything(cls, where: str = "the scripted run") -> Capacity:
        return cls(where=where, gpus=None, unlimited=True)


def capacity_of(config: Any) -> Capacity:
    """What the run's environment can give at once, from the run's config."""
    if getattr(config, "mock_mode", False):
        return Capacity.everything()
    env, sb, compute = config.environment, config.sandbox, config.compute
    name = env.name or ("This Mac" if not env.remote else env.host)
    cpus = float(sb.cpus) if sb.cpus else None
    mem = round(sb.memory_mb / 1024, 1) if sb.memory_mb else None
    if env.kind == "slurm" or (not env.remote and compute.slurm.enabled):
        s = compute.slurm
        # the cluster queues GPU work; the run's own container (if any) is where the agents' commands run
        return Capacity(where=name if env.kind == "slurm" else "the cluster", gpus=None,
                        gpus_per_job=s.max_gpus_per_job, hours=_hours(s.max_time), gpu_jobs=s.max_jobs)
    if env.kind == "ssh":
        return Capacity(where=name, gpus=int(env.gpus or 0), cpus=cpus, memory_gb=mem)
    if compute.ssh.enabled:
        s = compute.ssh
        return Capacity(where=s.host or "the GPU machine", gpus=len(s.gpus) or None, gpus_per_job=s.max_gpus_per_job,
                        hours=_hours(s.max_time), gpu_jobs=s.max_jobs)
    return Capacity(where=name, gpus=0, cpus=cpus, memory_gb=mem)


def capacity_note(cap: Capacity) -> str:
    """For the planner: what the run can use, so the plan asks for what there is."""
    if cap.unlimited:
        return ""
    if cap.gpus is None and cap.gpu_jobs is not None:
        gpu = (f"GPU work goes to {cap.where} as queued jobs: at most {cap.gpus_per_job} GPUs and "
               f"{cap.hours:g} h per job, {cap.gpu_jobs} jobs at once." if cap.hours else
               f"GPU work goes to {cap.where} as queued jobs: at most {cap.gpus_per_job} GPUs per job, "
               f"{cap.gpu_jobs} jobs at once.")
    elif cap.gpus:
        gpu = f"{cap.where} has {cap.gpus} GPU{'s' if cap.gpus != 1 else ''}, shared by the jobs running at once."
    else:
        gpu = f"{cap.where} has no GPU: plan CPU-sized work (num_gpus 0)."
    box = (f" The jobs' own commands share {cap.cpus:g} CPUs and {cap.memory_gb:g} GB of memory."
           if cap.cpus and cap.memory_gb else "")
    return ("## Where this run runs\n\n" + gpu + box + " Give each job's resource_requirements as "
            "{\"num_gpus\": n, \"cpus\": n, \"memory_gb\": n, \"wall_time_hours\": n}, sized to fit; jobs that "
            "fit together run at the same time.")


def never_fits(need: Need, cap: Capacity) -> str:
    """Why *need* could not run in this environment even alone ('' when it could)."""
    if cap.unlimited:
        return ""
    if cap.gpus and need.gpus > cap.gpus:
        return f"needs {need.gpus} GPUs; {cap.where} has {cap.gpus}"
    if cap.gpus_per_job is not None and need.gpus > cap.gpus_per_job:
        return f"needs {need.gpus} GPUs in one job; {cap.where} allows at most {cap.gpus_per_job}"
    if cap.hours and need.hours > cap.hours:
        return f"needs {need.hours:g} h; a job on {cap.where} may run at most {cap.hours:g} h"
    return ""


class Ledger:
    """The reservations of the research jobs running now, against the run's capacity."""

    def __init__(self, cap: Capacity) -> None:
        self.cap = cap
        self.held: dict[str, Need] = {}

    def _cpus(self, n: Need) -> float:
        return min(n.cpus, self.cap.cpus) if self.cap.cpus else 0.0

    def _mem(self, n: Need) -> float:
        return min(n.memory_gb, self.cap.memory_gb) if self.cap.memory_gb else 0.0

    def why_not(self, need: Need) -> str:
        """'' when *need* fits next to what is held now; else why it waits, in plain words."""
        cap = self.cap
        if cap.unlimited:
            return ""
        if need.gpus and cap.gpus:
            used = sum(n.gpus for n in self.held.values())
            if used + need.gpus > cap.gpus:
                return (f"waiting for {need.gpus} GPU{'s' if need.gpus != 1 else ''}: "
                        f"{max(0, cap.gpus - used)} of {cap.gpus} free on {cap.where}")
        if need.gpus and cap.gpus is None and cap.gpu_jobs is not None:
            busy = sum(1 for n in self.held.values() if n.gpus)
            if busy >= cap.gpu_jobs:
                return f"waiting: {busy} GPU jobs already use {cap.where} (at most {cap.gpu_jobs} at once)"
        if cap.cpus and need.cpus:
            used = sum(self._cpus(n) for n in self.held.values())
            if used + self._cpus(need) > cap.cpus + 1e-9:
                return f"waiting for {self._cpus(need):g} CPUs: {max(0.0, cap.cpus - used):g} of {cap.cpus:g} free"
        if cap.memory_gb and need.memory_gb:
            used = sum(self._mem(n) for n in self.held.values())
            if used + self._mem(need) > cap.memory_gb + 1e-9:
                return (f"waiting for {self._mem(need):g} GB of memory: "
                        f"{max(0.0, cap.memory_gb - used):g} of {cap.memory_gb:g} GB free")
        return ""

    def reserve(self, job_id: str, need: Need) -> None:
        self.held[job_id] = need

    def release(self, job_id: str) -> None:
        self.held.pop(job_id, None)

    def threads(self, job_id: str, running: int) -> int:
        """CPU threads for *job_id*'s commands: what it reserved, else an even share of the container."""
        if not self.cap.cpus:
            return 0
        n = self.held.get(job_id)
        share = self._cpus(n) if n and n.cpus else self.cap.cpus / max(1, running)
        return max(1, int(share))


def pick(ready: list[Any], ledger: Ledger, dag: Any, waiting_since: dict[str, float],
         now: float | None = None) -> tuple[Any | None, dict[str, str]]:
    """The next job to start, and why each ready job that cannot start now waits.

    The job on the longest chain of unfinished jobs goes first, then the smaller one, then plan order.  Smaller jobs
    may start past a bigger one that does not fit; but once a job has waited :data:`STARVE_AFTER_S`, room is kept
    for it: the others start only if they would fit beside it.  *waiting_since* remembers since when each job has
    not fitted (the caller keeps it between calls).
    """
    now = time.time() if now is None else now
    needs = {j.job_id: Need.of(j.resource_requirements) for j in ready}
    order = sorted(ready, key=lambda j: (-dag.remaining_path(j.job_id), needs[j.job_id].size, dag.order(j.job_id)))
    why = {jid: ledger.why_not(n) for jid, n in needs.items()}
    for jid in list(waiting_since):
        if not why.get(jid):             # started, gone, or fits now
            waiting_since.pop(jid)
    for jid, w in why.items():
        if w:
            waiting_since.setdefault(jid, now)
    starving = min((jid for jid, t in waiting_since.items() if now - t >= STARVE_AFTER_S),
                   key=lambda jid: waiting_since[jid], default=None)
    guard = None
    if starving is not None:
        guard = Ledger(ledger.cap)
        guard.held = {**ledger.held, f"room for {starving}": needs[starving]}
    chosen = None
    reasons: dict[str, str] = {}
    for j in order:
        jid = j.job_id
        if why[jid]:
            reasons[jid] = why[jid]
        elif guard is not None and guard.why_not(needs[jid]):
            reasons[jid] = f"waiting: {starving} has waited longest and goes first"
        elif chosen is None:
            chosen = j
    return chosen, reasons
