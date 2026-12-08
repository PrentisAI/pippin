"""Reserve, then claim: a run's ready jobs start when what their plan asks for fits where the run runs."""

import asyncio
import time

from aurora.config import AuroraConfig
from aurora.core import engine as engine_mod
from aurora.core.engine import ResearchEngine
from aurora.core.lifecycle import IterationResult
from aurora.models.experiment import ExperimentJob, ExperimentPlan, JobResult
from aurora.planning.dependency_graph import DependencyGraph
from aurora.planning.preflight import PreflightVerifier
from aurora.scheduling import Capacity, Ledger, Need, capacity_note, capacity_of, never_fits, pick
from aurora.scheduling import dispatch
from aurora.skills.registry import SkillRegistry


def job(jid, deps=(), **req):
    return ExperimentJob(job_id=jid, skill_name=jid, dependencies=list(deps), resource_requirements=req)


def test_a_need_is_read_from_what_planners_write():
    assert Need.of({"gpu": "H100", "num_gpus": 2}) == Need(gpus=2, gpu_name="H100")
    assert Need.of({"gpu": "A100"}).gpus == 1
    assert Need.of({"gpu": 2}).gpus == 2
    assert Need.of({"gpus": "4", "memory_gb": "64GB", "cpus": 8, "wall_time_hours": "1.5 h"}) == \
        Need(gpus=4, cpus=8, memory_gb=64, hours=1.5)
    assert Need.of({}) == Need() and Need.of(None) == Need() and Need.of({"num_gpus": True}) == Need()


def test_capacity_comes_from_the_runs_environment():
    mac = capacity_of(AuroraConfig(objective="x", sandbox={"cpus": 8, "memory_mb": 16384}))
    assert (mac.gpus, mac.cpus, mac.memory_gb, mac.where) == (0, 8, 16, "This Mac")
    box = capacity_of(AuroraConfig(objective="x", environment={"kind": "ssh", "name": "Lab box", "host": "gpu-box",
                                                                "gpus": 4}))
    assert box.gpus == 4 and box.where == "Lab box"
    hpc = capacity_of(AuroraConfig(objective="x", environment={"kind": "slurm", "name": "Lab cluster", "host": "hpc"},
                                   compute={"slurm": {"enabled": True, "max_jobs": 3, "max_gpus_per_job": 4,
                                                      "max_time": "12:00:00"}}))
    assert (hpc.gpus, hpc.gpu_jobs, hpc.gpus_per_job, hpc.hours, hpc.cpus) == (None, 3, 4, 12, None)
    assert capacity_of(AuroraConfig(objective="x", mock_mode=True)).unlimited
    assert "no GPU" in capacity_note(mac) and "4 GPUs" in capacity_note(box) and "3 jobs at once" in capacity_note(hpc)


def test_what_could_never_fit_is_named():
    box = Capacity(where="Lab box", gpus=2)
    assert never_fits(Need(gpus=3), box) == "needs 3 GPUs; Lab box has 2"
    assert never_fits(Need(gpus=2), box) == ""
    hpc = Capacity(where="Lab cluster", gpus=None, gpus_per_job=4, hours=12, gpu_jobs=3)
    assert "at most 4" in never_fits(Need(gpus=8), hpc) and "at most 12 h" in never_fits(Need(hours=30), hpc)
    # no GPU here: a GPU-hungry job runs on CPUs, as before (the planner was told there is none)
    assert never_fits(Need(gpus=1), Capacity(where="This Mac", gpus=0)) == ""


def test_reservations_count_gpus_cpus_memory_and_cluster_jobs():
    led = Ledger(Capacity(where="Lab box", gpus=4, cpus=8, memory_gb=32))
    led.reserve("a", Need(gpus=2, cpus=4))
    assert led.why_not(Need(gpus=2)) == ""
    led.reserve("b", Need(gpus=2))
    assert led.why_not(Need(gpus=1)) == "waiting for 1 GPU: 0 of 4 free on Lab box"
    assert led.why_not(Need(cpus=6)).startswith("waiting for 6 CPUs: 4 of 8 free")
    assert led.why_not(Need(cpus=64)).startswith("waiting for 8 CPUs")      # more than there is: the whole box
    led.release("a")
    assert led.why_not(Need(gpus=2, cpus=6)) == ""
    hpc = Ledger(Capacity(where="Lab cluster", gpus=None, gpu_jobs=2))
    hpc.reserve("a", Need(gpus=1))
    hpc.reserve("b", Need(gpus=4))
    assert "at most 2 at once" in hpc.why_not(Need(gpus=1)) and hpc.why_not(Need()) == ""
    # threads: what a job reserved, else an even share of the container
    assert led.threads("b", 2) == 4 and Ledger(Capacity(where="m", cpus=8)).threads("x", 3) == 2


def test_the_longest_remaining_chain_goes_first_then_the_smaller_job():
    #   a -> b -> c      d (alone)      e (alone, smaller than d)
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[
        job("d", num_gpus=2), job("e", num_gpus=1), job("a", num_gpus=1), job("b", ["a"]), job("c", ["b"])])
    dag = DependencyGraph(plan)
    assert dag.remaining_path("a") == 3 and dag.remaining_path("d") == 1
    led = Ledger(Capacity(where="box", gpus=4))
    first, _ = pick(dag.ready_jobs(), led, dag, {})
    assert first.job_id == "a"
    led.reserve("a", Need(gpus=1))
    rest = [j for j in dag.ready_jobs() if j.job_id != "a"]
    assert pick(rest, led, dag, {})[0].job_id == "e"      # same chain length: the smaller one


def test_small_jobs_go_past_a_big_one_only_for_a_while():
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[job("big", num_gpus=4), job("small", num_gpus=1)])
    dag = DependencyGraph(plan)
    led = Ledger(Capacity(where="box", gpus=4))
    led.reserve("running", Need(gpus=2))
    seen: dict[str, float] = {}
    chosen, why = pick(dag.ready_jobs(), led, dag, seen, now=1000.0)
    assert chosen.job_id == "small" and why == {"big": "waiting for 4 GPUs: 2 of 4 free on box"}
    chosen, why = pick(dag.ready_jobs(), led, dag, seen, now=1000.0 + dispatch.STARVE_AFTER_S)
    assert chosen is None and why["small"] == "waiting: big has waited longest and goes first"


def test_a_job_that_needs_none_of_it_still_goes_past_one_waiting_longest():
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[job("big", num_gpus=4), job("cpu", cpus=1)])
    dag = DependencyGraph(plan)
    led = Ledger(Capacity(where="box", gpus=4))
    led.reserve("running", Need(gpus=2))
    seen = {"big": 0.0}
    chosen, why = pick(dag.ready_jobs(), led, dag, seen, now=dispatch.STARVE_AFTER_S + 1)
    assert chosen.job_id == "cpu" and set(why) == {"big"}


def test_preflight_sends_back_a_job_that_could_never_fit():
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[job("train", num_gpus=8)])
    verifier = PreflightVerifier(skill_registry=SkillRegistry(), capacity=Capacity(where="Lab box", gpus=4))
    [result] = asyncio.run(verifier.verify(plan))
    assert not result.checks["resources_satisfiable"]
    assert any("needs 8 GPUs; Lab box has 4" in d for d in result.diagnostics)


# ------------------------------------------------------------------------------------------- in a run

def run_with(tmp_path, monkeypatch, plan, cap, seconds=0.3):
    spans: dict[str, list[float]] = {}

    class FakeIteration:
        def __init__(self, **kwargs):
            pass

        async def run(self, job, plan, n=0, **kwargs):
            spans[job.job_id] = [time.monotonic()]
            await asyncio.sleep(seconds)
            spans[job.job_id].append(time.monotonic())
            return IterationResult(iteration_id=f"i_{job.job_id}", job_id=job.job_id, decision="done",
                                   job_result=JobResult(job_id=job.job_id, success=True))

    monkeypatch.setattr(engine_mod, "ResearchIteration", FakeIteration)
    monkeypatch.setattr(engine_mod, "capacity_of", lambda config: cap)
    cfg = AuroraConfig(objective="x", mock_mode=True, campaign_id="disp", workspace={"root": str(tmp_path)},
                       skip_phases=["ideation", "screening", "writing"], agent={"max_parallel_jobs": 4})
    engine = ResearchEngine(cfg)

    async def planning(proposal, guidance=""):
        return plan

    engine._run_planning = planning
    events: list[tuple[str, dict]] = []

    async def record(event):
        events.append((event.name, dict(event.data)))

    engine.event_bus.subscribe_all(record)
    result = asyncio.run(asyncio.wait_for(engine.run_campaign(), 60))
    return result, spans, events


def overlap(s1, s2):
    return min(s1[1], s2[1]) - max(s1[0], s2[0]) > 0


def test_gpu_jobs_wait_for_gpus_and_say_why(tmp_path, monkeypatch):
    #   a -> {b, c, e}: each of b, c, e asks for 2 of the box's 2 GPUs, so they take turns
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[
        job("a"), job("b", ["a"], num_gpus=2), job("c", ["a"], num_gpus=2), job("e", ["a"], num_gpus=2),
        job("f", ["a"], cpus=1)])
    result, spans, events = run_with(tmp_path, monkeypatch, plan, Capacity(where="Lab box", gpus=2))
    assert result.status == "completed", result.summary
    gpu = [spans[j] for j in ("b", "c", "e")]
    assert not any(overlap(x, y) for i, x in enumerate(gpu) for y in gpu[i + 1:])
    assert overlap(spans["f"], spans["b"]) or overlap(spans["f"], spans["c"]) or overlap(spans["f"], spans["e"])
    waits = [d for n, d in events if n == "job_waiting"]
    assert any(d["reason"] == "waiting for 2 GPUs: 0 of 2 free on Lab box" for d in waits)


def test_a_job_that_cannot_fit_fails_and_the_rest_go_on(tmp_path, monkeypatch):
    plan = ExperimentPlan(plan_id="p", proposal_id="x", jobs=[
        job("huge", num_gpus=3), job("after", ["huge"]), job("fine", num_gpus=1)])
    result, spans, events = run_with(tmp_path, monkeypatch, plan, Capacity(where="Lab box", gpus=2), seconds=0.1)
    assert "fine" in spans and "huge" not in spans and "after" not in spans
    [cannot] = [d for n, d in events if n == "job_cannot_start"]
    assert cannot == {"job_id": "huge", "reason": "needs 3 GPUs; Lab box has 2"}
