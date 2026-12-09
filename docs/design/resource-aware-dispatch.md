# Resource-aware dispatch of a run's jobs

Status, 2026-12-08: decided: reserve, then claim (section 3). Step 1 (within one run) is built: `pippin/scheduling/`, the research loop in `pippin/core/engine.py`, preflight and the planner. Step 2 (sharing across runs) was dropped on 2026-12-09; step 3 is not built. It builds on Environments (`pippin/environments/`, `RunEnvironmentConfig`).

## What we want

A run's plan is a DAG of research jobs. Pippin should start every job whose dependencies are done, **as many at once as the run's environment can really take**, and say in plain words why a job is waiting. The person shouldn't have to tune any numbers to get this.

## What exists today

The work is done at two layers that don't talk to each other.

**Layer A: research jobs, each run by an agent** ([engine.py, `_run_research_loop`](../../pippin/core/engine.py))

- `DependencyGraph(plan)` ([dependency_graph.py](../../pippin/planning/dependency_graph.py)) gives `ready_jobs()`, `mark_running/complete/failed`, `get_critical_path()`, `is_blocked()`, and checks for cycles.
- The loop starts `ready[0]` while `len(running) < agent.max_parallel_jobs`, then waits for any job to finish (`FIRST_COMPLETED`). The default is **1**, so in practice jobs run one after another.
- Running agents split the remaining budget between them.
- All agents share one execution backend: the same container (CPUs, memory, `/app`), or the same remote folder.
- `ExperimentJob.resource_requirements` (e.g. `{"gpu": "H100", "num_gpus": 2}`) is filled in by the planner. It is only checked in preflight, against a fixed cap (`_MAX_GPUS`), and never when deciding what to start.

**Layer B: compute jobs that an agent submits with `pippin job`** ([pippin/compute/](../../pippin/compute/))

- SLURM (`SlurmCompute`, `RemoteSlurmCompute`): each job is checked against `max_jobs` (default 4 per experiment), `max_gpus_per_job`, `max_time` and `max_gpu_hours`, then goes to `sbatch`, and SLURM queues it. `squeue` follows its state.
- An SSH GPU machine (`SSHCompute`) already does real allocation. A job gets GPUs that no job of this console holds (`_CLAIMED`, per host, for the whole process) and that `nvidia-smi` says aren't busy. Otherwise it waits, with a reason ("waiting for 2 free GPU(s) (1 free now of 4)").
- An agent can wait for its job in two ways. `pippin job wait` blocks for at most 9 minutes per call. `pippin job await` is better: the agent ends its turn, spends nothing, and is resumed when the jobs end or at a check-in (`check_in_minutes`, longer each time). While it is parked, though, its research job still counts as running in layer A, so the parked agent keeps its slot.

**The gaps**

1. Layer A ignores resources. Three ready jobs that each want 2 GPUs on a 2-GPU machine would all start (if the cap allowed it), and two of them would sit in layer B's queue while their agents spend tokens waiting.
2. Layer A's limit is only a count, and its default of 1 throws away the parallelism the DAG gives.
3. When several agents run in one container, their commands compete for its CPUs and memory with no shares.
4. Limits are per experiment (`max_jobs`) or per process (`_CLAIMED`). They are not per environment: two projects on the same lab GPU machine or the same cluster account don't see each other's reservations.
5. The next job is always `ready[0]`: plan order, not the critical path, and no backfilling of small jobs into free capacity.

## Design

### 1. Capacity comes from the Environment

Each saved environment already records what Pip detected and the person confirmed (`cpus`, `memory_gb`, `gpus`, `gpu_name`, `hours`, `partition`, ...). This becomes the run's **capacity**:

| kind | fixed capacity | live check before starting |
|---|---|---|
| `local-docker` | the container's `cpus`, `memory_gb`; GPUs 0 on a Mac | none |
| `local-host` | the machine's CPUs and memory, GPUs if any | `nvidia-smi` when there are GPUs |
| `ssh` | the machine's GPUs (only those the environment allows), CPUs, memory | `nvidia-smi` (as `SSHCompute` does) |
| `slurm` | no fixed size: the cluster queues. Capacity = jobs in flight (`max_jobs`), GPUs per job, time per job, GPU-hours | `squeue` for our jobs; `sinfo` only to explain waits |

### 2. Each job's need

`resource_requirements` is normalized into a `Need`:

```python
@dataclass(frozen=True)
class Need:
    gpus: int = 0
    gpu_name: str = ""        # "" = any
    cpus: float = 1.0         # for the agent's own commands in the shared container
    memory_gb: float = 2.0
    hours: float | None = None
```

- The planner is told the environment's capacity in its prompt, so it asks for what can actually be had ("this run's environment: Lab A100 box, 4 × A100 80 GB, 32 CPUs").
- Preflight checks each need against **the environment's** capacity, not `_MAX_GPUS`. A job that can never fit (3 GPUs on a 2-GPU machine, 30 h on a 12 h partition) fails preflight in plain words, and the plan is redone, as other preflight problems are today.

### 3. Admit on declared need, claim on real use

There are two kinds of resource, and they're treated differently:

- **Agent slots** are what layer A spends: the LLM agent, its budget share, and its commands' CPU and memory in the shared container.
- **Compute** (mostly GPUs) is what layer B spends while a submitted job runs.

**Decided (2026-12-08): reserve, then claim. A soft reservation when a research job starts, and a hard claim when its compute job starts.**

- When layer A starts a research job, it *reserves* the job's declared need in the environment's ledger. It starts the job only if the reservations of the running research jobs, plus this one, fit the capacity. On a 4-GPU machine, two 2-GPU research jobs run together, and the third waits for one of them to finish.
- Layer B still *claims* exact GPUs only while a compute job runs (as `SSHCompute` does now). Other processes using the GPUs (`busy_memory_mb`) are still respected.
- So agents don't start work that would only sit in a queue, and GPUs are never handed out twice.

The other choice was to hold the declared GPUs for the agent's whole life. That is simpler, but it wastes them while the agent writes code, so it was not chosen. Admission on reservations gives the same safety without that waste.

On SLURM the cluster does the real allocation. There, a reservation counts against `max_jobs` and against GPU-hours left, so we don't start agents whose jobs the account limits would refuse.

### 4. Choosing the next job

`ready[0]` is replaced with a pick function:

```python
def pick(ready: list[ExperimentJob], free: Capacity, dag: DependencyGraph) -> ExperimentJob | None:
    fits = [j for j in ready if need(j).fits(free)]
    # longest remaining path first (the run's end depends on it), then the smaller need (backfill), then plan order
    return min(fits, key=lambda j: (-dag.remaining_path(j.job_id), need(j).size, dag.order(j.job_id)), default=None)
```

- `remaining_path` is the length of the longest chain of not-yet-done jobs from this one (from the same walk as `get_critical_path`).
- A big job isn't starved by smaller ones forever. Once it has been the first choice for `starve_after` (e.g. 30 min) and doesn't fit, smaller jobs stop being backfilled until it starts.

The loop no longer waits only for a research job to end. It waits on `capacity_changed`, an `asyncio.Event` that is set when a research job ends, when a compute job ends or is cancelled, and on a slow timer (60 s, for GPUs that other processes freed).

If nothing fits and nothing is running, no job can ever start. The run then says so and waits on the person: "Job *ablate-depth* needs 2 GPUs; Lab box has 1 free, held by another run (*Cu–Zn segregation*)." It offers: wait, use another environment for this job, or let Pip shrink the job.

### 5. One ledger per environment, across runs (dropped)

Decided 2026-12-09: not needed. Each run keeps its own ledger. What already exists stays: `SSHCompute` won't give a GPU that another job of this console holds, and SLURM queues the rest.


`CapacityLedger` lives in the console process, keyed by environment id. It replaces the per-process `_CLAIMED` and the per-experiment `max_jobs` count:

```python
class CapacityLedger:
    def reserve(self, env_id: str, run_id: str, job_id: str, need: Need) -> bool: ...
    def claim_gpus(self, env_id: str, run_id: str, job_id: str, n: int, free: list[int]) -> list[int] | None: ...
    def release(self, env_id: str, run_id: str, job_id: str) -> None: ...
    def held(self, env_id: str) -> list[Holding]:   # for the Environments page: what is using it now
```

- Runs of different projects on the same GPU machine or cluster account see each other. The order is first come, first served. Per-project priority can come later if someone needs it.
- On restart the ledger is rebuilt from the live state: running runs' checkpoints, `nvidia-smi`, `squeue`. It isn't written to disk, so stale holds can't build up.

### 6. Sharing the container

With several agents in one container, each gets a share:

- `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `TORCH_NUM_THREADS` and `NUMEXPR_MAX_THREADS` are set to its `cpus` need in the agent's environment.
- The admission check counts declared CPU and memory against the container's limits.

This is advisory, not a cgroup per job. It stops the common case, every job's numpy taking all cores.

### 7. How many agents at once

`agent.max_parallel_jobs` becomes a ceiling, with a new default of `"auto"`:

```
auto = min(width of the DAG right now, capacity fit (above), budget fit, 4)
```

- **Budget fit**: no new agent starts when the remaining budget split one more way would fall below what a job has needed so far (median spend of finished jobs, or the plan's estimate before any finish).
- A number set by the person still caps it, as today.
- The fixed 4 keeps cost and API rate limits sane. The environment can raise it (`max_agents`).

### 8. What the person sees

- New events: `job_waiting` (with reason: dependencies, resources with numbers, budget, ceiling) and `capacity` (the environment's free and held resources). They are recorded like the others ([events.md](../reference/events.md)).
- **Run page**: the plan's jobs as a small DAG, each with a state (waiting for *X*, ready, running, done, failed) and the reason in plain words. Only a job that waits on the person is red.
- **Environments page**: for each environment, what is using it now ("2 of 4 GPUs: *Cu–Zn segregation* job 3"), from `ledger.held`.
- The person never sets a number to get parallelism. They can ask Pip "why isn't job 4 running?" and Pip answers from the same reasons.

## What changes, by file

| file | change |
|---|---|
| `pippin/planning/dependency_graph.py` | `remaining_path(job_id)`, `order(job_id)` |
| `pippin/scheduling/` (new) | `Need`, `Capacity`, `CapacityLedger`, `pick()` |
| `pippin/core/engine.py` `_run_research_loop` | the pick function, reservations, the `capacity_changed` wait, `job_waiting` events, thread shares |
| `pippin/planning/preflight.py` | needs vs the environment's capacity |
| `pippin/planning/planner.py` prompt | the environment's capacity |
| `pippin/compute/ssh.py`, `slurm.py` | claims and job counts through the ledger; set `capacity_changed` when a job ends |
| `pippin/config.py` | `max_parallel_jobs: int \| "auto"` (default auto), `max_agents` on the environment |
| frontend | DAG with waiting reasons on the run page; "in use now" on Environments |

## In what order

1. **Within one run** (built): pick by need and critical path, admission against the environment's capacity, preflight against it, waiting reasons, thread shares. The `auto` default became a plain ceiling of 4 (`agent.max_parallel_jobs`), with the budget check, so no type change was needed. On an SSH environment, where agents run commands on the machine directly with no `pippin job` step, nothing claims specific GPUs yet: the reservation alone keeps jobs from asking for more than the machine has, but each job still sees every GPU.
2. ~~**Across runs**: `CapacityLedger` keyed by environment, replacing `_CLAIMED` and per-experiment `max_jobs`. Layer B sets `capacity_changed`. Environments shows what is held.~~ Dropped (2026-12-09): not needed.
3. **Parked agents give back their slot**: an agent parked with `pippin job await` already spends nothing. This step also stops it from counting against the agent ceiling, so another ready research job can start in its place while the cluster works. Its compute reservation stays, and when its jobs end it is resumed ahead of new starts. The agent prompt also steers it from `wait` to `await` whenever a job is queued. On busy clusters this is the biggest gain in wall-clock time.

## Tests

- `pick()` and admission, on hand-made DAGs and capacities: a wide DAG on 2 GPUs, a diamond, a big job with small ones (no starvation), a job that can never fit (the run asks the person).
- Mock-mode runs with fake capacity and timed fake jobs: check the order of starts and that held resources never exceed capacity at any moment.
- Ledger: two runs on one environment; a restart rebuilds it from live state; a cancelled compute job releases its GPUs.

## Open questions

1. ~~Soft reservation at start + hard claim at use, or hold declared GPUs for the agent's whole life?~~ Decided: reserve, then claim.
2. ~~Across runs on one environment: first come, first served, or does the person set an order between projects?~~ Moot: runs don't share a ledger.
3. The `auto` ceiling of 4 agents: right for cost, or should it come from the budget alone?
4. Step 3 lets more research jobs be in flight than agents running. Is that the behaviour we want, or should a parked job keep its slot (simpler, slower)?
