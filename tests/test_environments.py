"""Environments: where runs run, set up by talking to Pip.

What is checked, against a fake remote machine (fake ``ssh`` and ``rsync`` that run in a temporary "remote" home
directory; ``sinfo``, ``sbatch``, ``squeue``, ``scontrol``, ``nvidia-smi`` and ``conda`` are small scripts there):

* This Mac is there from the start and is every project's default.
* Pip says what it found first (Docker, the SSH config's hosts), asks only the rest, tests for real, says which step
  failed in plain words (a partition that allows 12 h, a key that does not work, with ``ssh-copy-id``), and nothing is
  saved until the person saves; the card can be changed in words first.
* Every ssh call runs with BatchMode=yes.
* A change to an environment applies only on Apply; removing one never touches the machine and its defaults go back
  to This Mac.
* A run gets its environment: a container here, or no container and SLURM jobs on the cluster; Docker is needed only
  when an environment in use runs in it.
* A run on a cluster: its folder is on the cluster, pip-run runs commands there (and copies files both ways), a job
  goes through sbatch from that folder and its output comes back here, large files stay there.
"""

import asyncio
import os
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aurora.environments import detect, talk
from aurora.environments import store as env_store

FAKE_SSH = r'''#!/usr/bin/env python3
import os, subprocess, sys
args = sys.argv[1:]
log = os.environ["FAKE_SSH_LOG"]
opts, i = [], 0
while i < len(args) and args[i].startswith("-"):
    if args[i] in ("-o", "-p", "-i", "-l", "-F", "-J"):
        opts.append(args[i + 1]); i += 2
    else:
        i += 1
host, rest = args[i], args[i + 1:]
with open(log, "a") as f:
    f.write(host + "\t" + ("batch" if "BatchMode=yes" in opts else "ASKS") + "\n")
if "BatchMode=yes" not in opts:
    sys.exit("fake ssh: refused, no BatchMode")
if host == "locked":
    sys.stderr.write("locked: Permission denied (publickey,keyboard-interactive).\n"); sys.exit(255)
if host not in ("hpc-login", "gpu-box"):
    sys.stderr.write(f"ssh: Could not resolve hostname {host}: nodename nor servname provided\n"); sys.exit(255)
home = os.environ["FAKE_REMOTE_HOME"]
env = {"HOME": home, "PATH": home + "/bin:/usr/bin:/bin", "USER": "me", "FAKE_HOST": host}
r = subprocess.run(["bash", "-c", " ".join(rest)], cwd=home, env=env)
sys.exit(r.returncode)
'''

FAKE_RSYNC = r'''#!/usr/bin/env python3
import os, subprocess, sys
home = os.environ["FAKE_REMOTE_HOME"]
out, skip = [], False
for a in sys.argv[1:]:
    if skip:
        skip = False; continue
    if a == "-e":
        skip = True; continue
    for h in ("hpc-login:", "gpu-box:"):
        if a.startswith(h):
            p = a[len(h):]
            a = p if p.startswith("/") else os.path.join(home, p)
    out.append(a)
sys.exit(subprocess.run(["/usr/bin/rsync", *out]).returncode)
'''

REMOTE_BIN = {
    "sinfo": r'''#!/bin/bash
if [ "$1" = "--version" ]; then echo "slurm 23.11.4"; exit 0; fi
printf 'gpu*|12:00:00|gpu:a100:4(S:0-1)|up\ngpu-long|3-00:00:00|gpu:a100:4|up\ncpu|1-00:00:00|(null)|up\ndebug|30:00|(null)|up\n'
''',
    "sacctmgr": "#!/bin/bash\necho chem-lab\n",
    "nvidia-smi": r'''#!/bin/bash
if [ "$1" = "-L" ]; then echo "GPU 0: NVIDIA A100-SXM4-80GB (UUID: GPU-x)"; exit 0; fi
[ "$FAKE_HOST" = "gpu-box" ] && printf 'NVIDIA GeForce RTX 4090, 24564, 3\nNVIDIA GeForce RTX 4090, 24564, 3\n'
true
''',
    "squeue": "#!/bin/bash\ntrue\n",
    "scontrol": r'''#!/bin/bash
echo "JobId=$4 JobState=COMPLETED Reason=None ExitCode=0:0 RunTime=00:00:02"
''',
    "sbatch": r'''#!/usr/bin/env python3
import os, re, subprocess, sys
args = sys.argv[1:]
opt = {}
wrap = None
script = None
i = 0
while i < len(args):
    a = args[i]
    if a == "--wrap":
        wrap = args[i + 1]; i += 2; continue
    if a.startswith("--") and "=" in a:
        k, v = a[2:].split("=", 1); opt[k] = v
    elif a.startswith("--"):
        opt[a[2:]] = True
    else:
        script = a
    i += 1
if script:
    for line in open(script):
        m = re.match(r"#SBATCH --([\w-]+)=(\S+)", line)
        if m:
            opt.setdefault(m.group(1), m.group(2))
def hours(t):
    d = 0
    if "-" in t:
        d, t = t.split("-"); d = int(d)
    h, m, s = ([0, 0] + [int(x) for x in t.split(":")])[-3:]
    return d * 24 + h + m / 60
limits = {"gpu": 12, "gpu-long": 72, "cpu": 24, "debug": 0.5}
part = opt.get("partition", "gpu")
if hours(opt.get("time", "1:00:00")) > limits.get(part, 12):
    sys.stderr.write("sbatch: error: Batch job submission failed: Requested time limit is invalid (missing or exceeds some limit)\n")
    sys.exit(1)
if opt.get("account") not in (None, "chem-lab"):
    sys.stderr.write("sbatch: error: Batch job submission failed: Invalid account or account/partition combination specified\n")
    sys.exit(1)
if "test-only" in opt:
    sys.stderr.write("sbatch: Job 99 to start at 2026-12-08T10:00:00 using 1 processors\n"); sys.exit(0)
n = 48213 + len(os.listdir(os.environ["HOME"] + "/.jobs"))
open(os.environ["HOME"] + f"/.jobs/{n}", "w").close()
out = opt.get("output", f"slurm-{n}.out").replace("%j", str(n))
env = {**os.environ, "SLURM_SUBMIT_DIR": os.getcwd(), "SLURM_JOB_ID": str(n)}
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
with open(out, "w") as f:
    cmd = ["bash", "-lc", wrap] if wrap is not None else ["bash", script]
    subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env)
print(n)
''',
    "conda": r'''#!/bin/bash
if [ "$1 $2" = "env list" ]; then printf '# conda environments:\nbase  /c\ntorch2  /c/envs/torch2\n'; exit 0; fi
if [ "$1 $2" = "info --base" ]; then echo "$HOME/conda"; exit 0; fi
''',
    "python": r'''#!/bin/bash
if [ -z "$CONDA_DEFAULT_ENV" ]; then echo "no env" >&2; exit 1; fi
exec python3 "$@"
''',
}
CONDA_SH = 'conda() { if [ "$1" = activate ]; then export CONDA_DEFAULT_ENV="$2"; else command conda "$@"; fi; }\n'


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A fake remote machine reachable as hpc-login and gpu-box, and this Mac's SSH config naming them."""
    home = tmp_path / "remote_home"
    (home / "bin").mkdir(parents=True)
    (home / ".jobs").mkdir()
    (home / "conda" / "etc" / "profile.d").mkdir(parents=True)
    (home / "conda" / "etc" / "profile.d" / "conda.sh").write_text(CONDA_SH)
    # the fake torch: `python -c 'import torch'` works inside the env
    (home / "pylib" / "torch").mkdir(parents=True)
    (home / "pylib" / "torch" / "__init__.py").write_text("__version__ = '2.5.1'\nclass version:\n    cuda = '12.4'\n")
    (home / ".bash_profile").write_text(f'export PATH="$HOME/bin:$PATH"\nexport PYTHONPATH="$HOME/pylib"\n')
    for name, text in REMOTE_BIN.items():
        p = home / "bin" / name
        p.write_text(text)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    local_bin = tmp_path / "local_bin"
    local_bin.mkdir()
    for name, text in (("ssh", FAKE_SSH), ("rsync", FAKE_RSYNC)):
        p = local_bin / name
        p.write_text(text.replace("/usr/bin/env python3", sys.executable))
        p.chmod(0o755)
    log = tmp_path / "ssh.log"
    log.write_text("")
    monkeypatch.setenv("PATH", f"{local_bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_REMOTE_HOME", str(home))
    monkeypatch.setenv("FAKE_SSH_LOG", str(log))
    cfg = tmp_path / "ssh_config"
    cfg.write_text("Host hpc-login\n  HostName login.example.org\nHost gpu-box\n  User me\nHost *\n  ServerAliveInterval 30\n")
    monkeypatch.setattr(detect, "SSH_CONFIG", cfg)
    monkeypatch.setattr(detect, "_conda", lambda: "")
    monkeypatch.setattr(detect, "POLL_S", 0.05)
    from aurora.core import requirements
    monkeypatch.setattr(requirements, "_docker_ok", lambda: (True, ""))
    from aurora import connectors
    connectors.forget()
    talk.TALKS.clear()
    return {"home": home, "log": log}


@pytest.fixture
def client(machine):
    from aurora.api.app import create_app
    with TestClient(create_app()) as c:      # one event loop for the whole test: Pip tests in the background
        yield c


def _settle(client, view):
    for _ in range(600):
        if not view["busy"]:
            return view
        time.sleep(0.05)
        view = client.get(f"/api/environments/talk/{view['id']}").json()
    raise AssertionError("Pip kept testing")


def say(client, view, text):
    r = client.post(f"/api/environments/talk/{view['id']}/reply", json={"text": text})
    assert r.status_code == 200, r.text
    return _settle(client, r.json())


def last_pip(view):
    return next(m for m in reversed(view["msgs"]) if m["who"] == "pip" and m["text"])


def ticks(view):
    return [s["t"] for m in view["msgs"] for s in m.get("test") or []]


def test_this_mac_is_there_from_the_start_and_is_every_projects_default(client):
    v = client.get("/api/environments").json()
    assert [e["name"] for e in v["environments"]] == ["This Mac"]
    mac = v["environments"][0]
    assert mac["kind"] == "local-docker" and mac["builtin"] and mac["state"]["ok"] and v["new"] == "mac"
    cid = client.post("/api/campaigns/quick", json={"prompt": "p", "auto_start": False}).json()["campaign_id"]
    p = client.get(f"/api/environments/project/{cid}").json()
    assert p["default"] == "mac" and [e["id"] for e in p["environments"]] == ["mac"]
    assert client.delete("/api/environments/mac").status_code == 400


def test_a_cluster_set_up_by_talking_is_tested_for_real_and_saved_only_on_save(client, machine):
    cid = client.post("/api/campaigns/quick", json={"prompt": "Cu–Zn segregation", "auto_start": False}).json()["campaign_id"]
    v = _settle(client, client.post("/api/environments/talk", json={"project_id": cid}).json())
    first = last_pip(v)["text"]
    assert "Docker is running" in first and "**hpc-login**" in first and "**gpu-box**" in first
    v = say(client, v, "On a SLURM cluster")
    assert last_pip(v)["chips"][:2] == ["hpc-login", "gpu-box"]
    v = say(client, v, "hpc-login")
    t = ticks(v)
    assert "Connected to hpc-login with your SSH key" in t and "Found the scheduler: SLURM 23.11.4" in t
    assert any(x.startswith("Partitions you can use: gpu (A100 ×4, up to 12 h), gpu-long (A100 ×4, up to 72 h)") for x in t)
    assert "Docker isn’t there; conda is" in t
    assert last_pip(v)["text"] == "How do you set up your software there?" and "My conda env torch2" in last_pip(v)["chips"]
    v = say(client, v, "My conda env torch2")
    assert "Checked conda env torch2 on hpc-login: Python" in ticks(v)[-1] and "PyTorch 2.5.1, CUDA 12.4" in ticks(v)[-1]
    assert last_pip(v)["chips"] == ["Account chem-lab, up to 24 h"]
    v = say(client, v, "Account chem-lab, up to 24 h")
    assert ticks(v)[-1] == "SLURM refused it: gpu allows at most 12 h"
    assert "**gpu** allows at most 12 hours" in last_pip(v)["text"] and last_pip(v)["chips"] == ["12 h on gpu", "gpu-long"]
    # nothing is saved while talking
    assert [e["id"] for e in client.get("/api/environments").json()["environments"]] == ["mac"]
    v = say(client, v, "12 h on gpu")
    t = ticks(v)
    assert "SLURM takes 12 h jobs on gpu under chem-lab" in t and any(x.startswith("Submitted test job 48213 to gpu") for x in t)
    assert "Got 1 × A100-SXM4-80GB, and PyTorch sees it" in t and "Copied the test result back to this Mac" in t
    card = v["card"]
    assert card["kind"] == "slurm" and card["partition"] == "gpu" and card["hours"] == 12 and card["account"] == "chem-lab"
    assert "Nothing heavy runs on the login node" in card["how"]
    v = say(client, v, "call it Lab cluster")
    v = say(client, v, "64 GB")
    assert v["card"]["name"] == "Lab cluster" and v["card"]["memory_gb"] == 64
    r = client.post(f"/api/environments/talk/{v['id']}/save", json={"mode": "proj"})
    assert r.status_code == 200, r.text
    saved = r.json()["saved"]
    assert client.get(f"/api/environments/project/{cid}").json()["default"] == saved["id"]
    row = next(e for e in r.json()["environments"] if e["id"] == saved["id"])
    assert row["default_for"][0]["project_id"] == cid and row["state"]["ok"]
    # the test job's folder is gone from the cluster; every ssh call ran with BatchMode
    assert not (machine["home"] / "pippin-runs" / ".pippin-test").exists()
    calls = machine["log"].read_text().splitlines()
    assert calls and all(c.endswith("\tbatch") for c in calls)
    # Docker is needed only when an environment in use runs in it (here: the project is on the cluster, new
    # projects still on This Mac)
    from aurora import connectors
    from aurora.auth.guard import current_user
    assert connectors.docker_needed(current_user())
    client.put("/api/environments/defaults", json={"env_id": saved["id"], "new": True})
    connectors.forget()
    rows = {c["id"]: c for c in client.get("/api/connectors").json()["connectors"]}
    assert rows["docker"]["state"] == "off" and rows["ssh"]["state"] == "on" and "Lab cluster" in rows["ssh"]["last"]
    checks = {c["key"]: c for c in client.get("/api/setup").json()["checks"]}
    assert checks["docker"]["required"] is False and "Lab cluster" in checks["slurm"]["detail"]


def test_a_key_that_does_not_work_gets_ssh_copy_id_and_never_a_password(client, machine):
    v = _settle(client, client.post("/api/environments/talk", json={"text": "my GPU machine is locked"}).json())
    p = last_pip(v)
    assert p["code"] == "ssh-copy-id locked" and "never types those" in p["text"] and p["chips"] == ["Done", "Another host"]
    assert ticks(v)[-1] == "locked did not take your SSH key"
    v = say(client, v, "Another host")
    v = say(client, v, "nosuchhost")
    assert "cannot find a machine called nosuchhost" in ticks(v)[-1]
    assert all(c.endswith("\tbatch") for c in machine["log"].read_text().splitlines())


def test_a_gpu_machine_over_ssh(client, machine):
    v = _settle(client, client.post("/api/environments/talk", json={"text": "I have a GPU machine I SSH into: gpu-box"}).json())
    t = ticks(v)
    assert "2 × NVIDIA GeForce RTX 4090, 24 GB each" in t and "All free" in t
    v = say(client, v, "conda torch2")
    assert "Copied a test folder there and back" in ticks(v) and v["card"]["kind"] == "ssh" and v["card"]["gpus"] == 2


def test_a_change_applies_only_on_apply_and_remove_never_touches_the_machine(client, machine):
    v = client.post("/api/environments/mac/change").json()
    v = say(client, v, "Give each run 16 GB of memory")
    assert v["pending"]["label"] == "Memory per run: 8 GB → 16 GB"
    assert client.get("/api/environments").json()["environments"][0]["memory_gb"] == 8
    v = client.post(f"/api/environments/talk/{v['id']}/apply").json()
    assert client.get("/api/environments").json()["environments"][0]["memory_gb"] == 16
    # a saved one, then removed: no ssh at all, and its project goes back to This Mac
    env = env_store.add("local", {"kind": "ssh", "name": "gpu-box", "host": "gpu-box"})
    cid = client.post("/api/campaigns/quick", json={"prompt": "p", "auto_start": False}).json()["campaign_id"]
    client.put("/api/environments/defaults", json={"env_id": env["id"], "project_id": cid})
    before = machine["log"].read_text()
    r = client.delete(f"/api/environments/{env['id']}")
    assert r.status_code == 200 and r.json()["removed"] == "gpu-box"
    assert machine["log"].read_text() == before
    assert client.get(f"/api/environments/project/{cid}").json()["default"] == "mac"


def test_a_run_gets_its_environment(client):
    from aurora.api.routes import campaigns
    cid = client.post("/api/campaigns/quick", json={"prompt": "p", "auto_start": False}).json()["campaign_id"]
    campaign = campaigns._ensure_campaign(cid)
    cfg = campaigns._experiment_config(campaign, "r1", campaigns.StartExperimentRequest(instruction="x"))
    assert cfg.sandbox.docker and cfg.environment.kind == "" and cfg.environment.id == "mac"
    env = env_store.add("local", {"kind": "slurm", "name": "Lab cluster", "host": "hpc-login", "partition": "gpu",
                                  "partitions": ["gpu", "gpu-long"], "account": "chem-lab", "hours": 12, "gpus": 1,
                                  "software": "conda", "conda_env": "torch2", "cpus": 8, "memory_gb": 64})
    cfg = campaigns._experiment_config(campaign, "r2", campaigns.StartExperimentRequest(instruction="x", env_id=env["id"]))
    assert not cfg.sandbox.docker and cfg.environment.kind == "slurm" and cfg.environment.conda_env == "torch2"
    s = cfg.compute.slurm
    assert s.enabled and s.partition == "gpu" and s.partitions == ["gpu-long"] and s.account == "chem-lab"
    assert s.max_time == "12:00:00" and s.default_time == "04:00:00" and not cfg.compute.ssh.enabled
    # the project's default, when the run names none
    env_store.set_project_default("local", cid, env["id"])
    cfg = campaigns._experiment_config(campaign, "r3", campaigns.StartExperimentRequest(instruction="x"))
    assert cfg.environment.id == env["id"]
    with pytest.raises(Exception):
        campaigns._experiment_config(campaign, "r4", campaigns.StartExperimentRequest(instruction="x", env_id="gone"))



def test_a_client_cannot_send_its_own_environment_record(client, monkeypatch):
    """Only a saved run's settings may carry the record; a start request names one of the person's environments."""
    from fastapi import HTTPException

    from aurora.api.routes import campaigns
    monkeypatch.setattr(campaigns, "_require_key", lambda *a, **k: None)
    cid = client.post("/api/campaigns/quick", json={"prompt": "p", "auto_start": False}).json()["campaign_id"]
    rogue = {"record": {"kind": "ssh", "name": "x", "host": "elsewhere", "ssh_options": ["-oProxyCommand=touch /tmp/p"]}}
    req = campaigns.StartExperimentRequest(instruction="x", env_id="not-mine", environment=rogue)
    with pytest.raises(HTTPException) as err:
        asyncio.run(campaigns.start_experiment(cid, req))
    assert err.value.status_code == 400 and "not in your Environments" in err.value.detail

async def _ended(m, job_id):
    for _ in range(100):
        await m._poll()
        if not m._job(job_id).active:
            return m._job(job_id)
        await asyncio.sleep(0.05)
    raise AssertionError("the job did not end")


def test_a_run_on_the_cluster_keeps_its_files_there_runs_commands_there_and_jobs_through_sbatch(machine, tmp_path):
    from aurora.config import RunEnvironmentConfig, SlurmConfig
    from aurora.environments.remote import RemoteBackend, RemoteSlurmCompute
    env = RunEnvironmentConfig(id="e1", name="Lab cluster", kind="slurm", host="hpc-login", software="conda",
                               conda_env="torch2", sync_max_mb=1)
    campaign = tmp_path / "project" / "run-1"
    (campaign / "workspace" / "inputs").mkdir(parents=True)
    (campaign / "workspace" / "inputs" / "data.csv").write_text("a,b\n1,2\n")

    async def go():
        b = RemoteBackend(env, campaign_dir=campaign, run_id="run-1")
        await b.setup()
        rdir = machine["home"] / "pippin-runs" / "run-1"
        assert (rdir / "inputs" / "data.csv").read_text() == "a,b\n1,2\n"     # the inputs went there
        code, out, err = await b.exec_command("echo $CONDA_DEFAULT_ENV; pwd")
        assert code == 0 and out.split() == ["torch2", str(rdir)], err
        # the agents' pip-run: one command in the run's folder there, files both ways
        pip_run = b.bin_dir / "pip-run"
        assert not str(pip_run).startswith(str(campaign.parent))           # not where the agents may edit
        env_vars = {**os.environ, **b.shell.agent_env()}
        r = subprocess.run(["pip-run", "python -c 'import torch; print(torch.__version__)' > v.txt && cat v.txt"],
                           env=env_vars, capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == "2.5.1", r.stderr
        r = subprocess.run(["pip-run", "--pull", "v.txt"], env=env_vars, capture_output=True, text=True)
        assert r.returncode == 0 and (campaign / "workspace" / "v.txt").read_text().strip() == "2.5.1", (r.stdout, r.stderr)
        (campaign / "workspace" / "fit.py").write_text("print('fitted')\n")
        r = subprocess.run(["pip-run", "--push", "fit.py"], env=env_vars, capture_output=True, text=True)
        assert r.returncode == 0 and (rdir / "fit.py").exists(), r.stderr
        (campaign / "workspace" / "src").mkdir()
        (campaign / "workspace" / "src" / "model.py").write_text("x = 1\n")
        r = subprocess.run(["pip-run", "--push", "src/model.py"], env=env_vars, capture_output=True, text=True)
        assert r.returncode == 0 and (rdir / "src" / "model.py").exists(), r.stderr
        r = subprocess.run(["pip-run", "mkdir -p out/figs && echo p > out/figs/a.png"], env=env_vars)
        r = subprocess.run(["pip-run", "--pull", "out"], env=env_vars, capture_output=True, text=True)
        assert r.returncode == 0 and (campaign / "workspace" / "out" / "figs" / "a.png").exists(), r.stderr
        r = subprocess.run(["pip-run", "--pull", "../../etc"], env=env_vars, capture_output=True, text=True)
        assert r.returncode != 0 and "relative to the run's folder" in r.stderr
        prompt = b.shell.where_prompt("/projects")
        assert "pip-run" in prompt and "login node" in prompt and "aurora job submit" in prompt
        # a job: sbatch from the run's folder, with the software set up; its output comes back
        published = []

        async def publish(topic, **data):
            published.append(topic)
        jobs = RemoteSlurmCompute(SlurmConfig(enabled=True, partition="gpu", account="chem-lab", max_time="12:00:00"),
                                  remote=b, campaign_dir=campaign, publish=publish)
        await jobs.start()
        sub = await jobs.submit("python fit.py && echo $CONDA_DEFAULT_ENV", name="fit", gpus=1, time_limit="1:00:00")
        assert sub["job"]["slurm_id"] == "48213"
        script = (rdir / ".aurora" / "jobs" / "1-fit" / "job.sbatch").read_text()
        assert "#SBATCH --partition=gpu" in script and "#SBATCH --account=chem-lab" in script and "conda activate torch2" in script
        job = await _ended(jobs, 1)
        assert job.state == "COMPLETED" and job.exit_code == 0
        assert (campaign / "workspace" / ".aurora" / "jobs" / "1-fit" / "slurm.out").read_text().split() == ["fitted", "torch2"]
        assert "compute_job_ended" in published
        with pytest.raises(ValueError, match="at most 12:00:00"):
            await jobs.submit("python fit.py", time_limit="24:00:00")
        await jobs.stop()
        # copied back: large files stay there
        (rdir / "big.bin").write_bytes(b"0" * (2 * 1024 * 1024))
        (rdir / "fig.png").write_bytes(b"png")
        assert await b.extract_workspace(campaign / "workspace")
        assert (campaign / "workspace" / "fig.png").exists() and not (campaign / "workspace" / "big.bin").exists()
        await b.teardown()
    asyncio.run(go())
    assert all(c.endswith("\tbatch") for c in machine["log"].read_text().splitlines())


def test_this_mac_without_a_container(client, machine, monkeypatch):
    async def envs():
        return [{"name": "research", "bin": str(Path(sys.executable).parent)}]
    monkeypatch.setattr(detect, "local_conda_envs", envs)
    v = _settle(client, client.post("/api/environments/talk", json={"text": "Just this Mac, without Docker"}).json())
    assert "Nothing walls them in" in last_pip(v)["text"] and "My conda env research" in last_pip(v)["chips"]
    v = say(client, v, "My conda env research")
    assert v["card"]["kind"] == "local-host" and ticks(v)[-1].startswith("Found conda env research: Python 3.")
    from aurora.api.routes import campaigns
    env = client.post(f"/api/environments/talk/{v['id']}/save", json={"mode": "save"}).json()["saved"]
    cid = client.post("/api/campaigns/quick", json={"prompt": "p", "auto_start": False}).json()["campaign_id"]
    cfg = campaigns._experiment_config(campaigns._ensure_campaign(cid), "r1",
                                       campaigns.StartExperimentRequest(instruction="x", env_id=env["id"]))
    assert not cfg.sandbox.docker and cfg.sandbox.allow_host_bash and cfg.environment.python


def test_parsing_what_people_say():
    assert talk.kind_of("我们用实验室的集群") == "slurm" and talk.kind_of("a box with two 4090s") == "ssh"
    assert talk.host_of("it's gpu1.lab.edu", []) == "gpu1.lab.edu" and talk.host_of("On a GPU machine I SSH into", []) == ""
    assert talk.software_of("module load cuda/12.4 python/3.11", []) == {"software": "modules", "modules": "cuda/12.4 python/3.11"}
    assert talk.software_of("~/images/torch-2.5.sif", []) == {"software": "apptainer", "apptainer_image": "~/images/torch-2.5.sif"}
    assert talk.account_of("Account chem-lab, up to 24 h", []) == "chem-lab" and talk.hours_of("up to 2 days") == 48
    info = detect.parse_probe(textwrap.dedent("""\
        @@sbatch yes
        @@part gpu*|12:00:00|gpu:a100:4(S:0-1)|up
        @@part gpu*|12:00:00|gpu:a100:4(S:0-1)|up
        @@part long|infinite|(null)|up
        @@account chem-lab
    """))
    assert [(p["name"], p["hours"], p["gpus"], p["default"]) for p in info["partitions"]] == [
        ("gpu", 12, 4, True), ("long", None, 0, False)]


def test_the_engine_sends_a_remote_runs_commands_there(tmp_path):
    from aurora.config import AuroraConfig
    from aurora.core.agent_session import make_claude_code_loop
    from aurora.core.engine import ResearchEngine
    from aurora.environments.remote import RemoteBackend
    cfg = AuroraConfig.model_validate({
        "objective": "x", "campaign_id": "run-1", "workspace": {"root": str(tmp_path / "p")},
        "sandbox": {"docker": False},
        "environment": {"kind": "slurm", "host": "hpc-login", "software": "conda", "conda_env": "torch2"},
        "compute": {"slurm": {"enabled": True, "partition": "gpu"}}})
    e = ResearchEngine(cfg)
    e._setup()
    assert isinstance(e._execution_backend, RemoteBackend)
    extras = e._phase_extras("analysis")
    assert extras["extra_tools"] == ["Bash(pip-run *)", "Bash(pip-run)"]
    loop = make_claude_code_loop(cfg, model="m", max_turns=1, docker_container=None, cwd=str(tmp_path / "p"), **extras)
    assert "Bash(pip-run *)" in loop._permission_args() and "Bash" not in loop._permission_args()
    assert "Shell commands are disabled" not in loop._where_prompt and "pip-run" in loop._where_prompt
    assert e._phase_extras("audit") == {}
