"""Runs whose files live on another machine: a GPU machine over SSH, or a SLURM cluster.

The run's folder is on that machine (``<remote_dir>/<run>``, e.g. ``~/pippin-runs/<run>``).  Pip's coding agents
stay on this Mac (Claude Code runs here); their commands go there with ``pip-run``, a small command that runs one
command in that folder over SSH, with the environment's software set up (a conda env, modules, an Apptainer image, or
inside a Docker container on that machine).  ``pip-run`` lives outside every folder the agents may edit, and it can
reach only that one host and that one folder.

On a cluster, ``pip-run`` runs on the login node and is for light work (reading files, editing code, small checks;
each command is stopped after ``environment.login_timeout_s``).  Real computing goes to SLURM through ``pippin job``
(:class:`RemoteSlurmCompute`): batch scripts are written in the run's folder there and submitted with sbatch, and
every job's queue and run state is followed and shown on the run's page.

The run's folder is copied back to ``<campaign>/workspace`` on this Mac every few minutes, after every research job
and when the run ends (files larger than ``environment.sync_max_mb`` stay there), so the console shows its files,
figures and report as for any run.  SSH always runs with ``BatchMode=yes``: nothing ever asks for a password.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import shlex
import sys
import time
from pathlib import Path
from typing import Any

from pippin.compute.slurm import ClusterJob, SlurmCompute
from pippin.config import RunEnvironmentConfig, SlurmConfig
from pippin.environments import detect
from pippin.environments.detect import rpath
from pippin.legacy import stable_path
from pippin.paths import pippin_home

logger = logging.getLogger(__name__)

SYNC_EVERY_S = 180.0
SYNC_EXCLUDE = [".git", "__pycache__", ".ipynb_checkpoints", ".venv", "venv", "wandb", ".cache", "*.ckpt", "*.pt",
                "*.pth", "*.safetensors"]


def rsync_path(path: str) -> str:
    """The same path for rsync's host:path (relative paths are in the home directory)."""
    return path[2:] if path.startswith("~/") else path


def _tag(campaign_dir: Path) -> str:
    # named as before the data folder moved, if it did: a saved run keeps its records and folders
    return hashlib.sha1(stable_path(campaign_dir, pippin_home()).encode()).hexdigest()[:8]


_WRAPPER = r'''#!{python}
"""pip-run: run one command in this run's folder on {host} ({what}). Written by Pippin; do not edit."""
import json, os, shlex, subprocess, sys
CFG = json.loads({cfg!r})
USAGE = """usage:
  pip-run '<command>'        run it in the run's folder on {host}
  pip-run --pull <path>...   copy files or folders from there to this Mac (into {local})
  pip-run --push <path>...   copy files or folders from {local} there"""


def ssh():
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30",
            *CFG["options"], CFG["host"]]


def safe(p):
    p = p.strip()
    while p.startswith("./"):
        p = p[2:]
    p = p or "."
    if p.startswith("/") or ".." in p.split("/") or p.startswith("~"):
        sys.exit("pip-run: give paths relative to the run's folder (no /, ~ or ..): " + p)
    return p


def copy(up, paths):
    shell = shlex.join(["ssh", "-o", "BatchMode=yes", *CFG["options"]])
    code = 0
    for p in [safe(x) for x in (paths or ["."])]:
        parent = os.path.dirname(p.rstrip("/"))
        if p == ".":
            src = (CFG["local"] + "/") if up else (CFG["host"] + ":" + CFG["rsync_dir"] + "/")
            dst = (CFG["host"] + ":" + CFG["rsync_dir"] + "/") if up else (CFG["local"] + "/")
        elif up:
            subprocess.run(ssh() + ["mkdir -p " + CFG["dir"] + "/" + shlex.quote(parent or ".")])
            src = os.path.join(CFG["local"], p.rstrip("/"))
            dst = CFG["host"] + ":" + CFG["rsync_dir"] + "/" + (parent + "/" if parent else "")
        else:
            os.makedirs(os.path.join(CFG["local"], parent), exist_ok=True)
            src = CFG["host"] + ":" + CFG["rsync_dir"] + "/" + p.rstrip("/")
            dst = os.path.join(CFG["local"], parent) + "/"
        r = subprocess.run(["rsync", "-a", "-u", "-e", shell, src, dst])
        code = code or r.returncode
        if r.returncode == 0:
            print(("copied there: " if up else "copied here: ") + (p if up else os.path.join(CFG["local"], p)))
    return code


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if args[0] in ("--pull", "--push"):
        return copy(args[0] == "--push", args[1:])
    command = args[0] if len(args) == 1 else shlex.join(args)
    if CFG["container"]:
        inner = "docker exec -i -w /app " + CFG["container"] + " bash -lc " + shlex.quote(command)
    else:
        inner = CFG["wrap"].replace("@@CMD@@", shlex.quote(command))
    script = "mkdir -p " + CFG["dir"] + " && cd " + CFG["dir"] + " && " + inner
    if CFG["limit"]:
        q = shlex.quote(script)
        script = ("if command -v timeout >/dev/null 2>&1; then timeout " + str(CFG["limit"]) + " bash -lc " + q +
                  "; else bash -lc " + q + "; fi; c=$?; [ $c = 124 ] && echo 'pip-run: stopped after " +
                  str(CFG["limit"] // 60) + " min; real computing goes to SLURM (pippin job submit)' >&2; exit $c")
    os.execvp("ssh", ssh() + ["bash -lc " + shlex.quote(script)])


sys.exit(main())
'''


class RemoteShell:
    """What the agents get: ``pip-run`` on PATH, the permission to run it, and where they work."""

    def __init__(self, backend: RemoteBackend) -> None:
        self.b = backend

    allowed_tools = ["Bash(pip-run *)", "Bash(pip-run)"]

    def agent_env(self, in_container: bool = False) -> dict[str, str]:
        return {"PATH": os.pathsep.join([str(self.b.bin_dir), str(Path(sys.executable).parent),
                                         os.environ.get("PATH", "/usr/bin:/bin")])}

    def agent_prompt(self, in_container: bool = False) -> str:
        return ""

    def where_prompt(self, root: str) -> str:
        b, e = self.b, self.b.env
        how = {"docker": f", inside a Docker container there ({b.image})",
               "conda": f", with conda env {e.conda_env} active", "modules": f", after module load {e.modules}",
               "apptainer": f", inside the Apptainer image {e.apptainer_image}"}.get(e.software, "")
        text = (
            "\n## Where you work\n"
            f"This run's files live on {e.host}, in {b.rdir} (the run's folder). Run every command there with "
            f"pip-run, which runs it in that folder{how}:\n"
            "  pip-run 'python prepare.py --small 2>&1 | tail -20'\n"
            "Put pipes, redirects and multi-step commands inside the quotes; there is no other shell. To write a file "
            "there, use a heredoc inside the quotes, or pip-run 'cat > code.py' < file-on-this-mac.\n"
            f"To look at a file the run made (a figure, a table), copy it to this Mac with pip-run --pull <path> (the "
            f"path relative to the run's folder); it lands in {b.local}/<path>, where you can open it with Read. "
            f"pip-run --push <path> copies a file you wrote under {b.local} to the same place there.\n"
            f"The run's folder is copied back to this Mac every few minutes and when the run ends; files over "
            f"{e.sync_max_mb} MB stay on {e.host}. You can read and edit files on this Mac only under {root}.\n")
        if e.kind == "slurm":
            text += (
                f"{e.host} is the cluster's login node, shared with everyone: use pip-run only for light work (reading "
                "files, editing code, installing packages, quick checks on small inputs). Each pip-run command is "
                f"stopped after {e.login_timeout_s // 60} minutes. Never train or run long computations with "
                "pip-run: real computing goes to SLURM with `pippin job submit` (see Cluster jobs).\n")
        return text


class RemoteBackend:
    """The run's folder on a remote machine, and the agents' commands there (see the module's description)."""

    container_id: str | None = None
    mounted = False
    remote = True

    def __init__(self, env: RunEnvironmentConfig, *, campaign_dir: Path, run_id: str,
                 image: str = "python:3.11-slim", gpus: int = 0) -> None:
        self.env = env
        self.campaign_dir = Path(campaign_dir)
        self.local = self.campaign_dir / "workspace"
        base = (env.remote_dir or "~/pippin-runs").rstrip("/") or "~/pippin-runs"
        self.rdir = f"{base}/{run_id}"
        self.tag = _tag(self.campaign_dir)
        self.bin_dir = pippin_home() / "environments" / "bin" / self.tag
        self.image = env.docker_image or image
        self.gpus = gpus
        self.container = f"pippin-{self.tag}" if env.software == "docker" else ""
        self.shell = RemoteShell(self)
        self._syncer: asyncio.Task | None = None
        self._sync_lock = asyncio.Lock()
        self.last_sync: dict[str, Any] = {}

    # ------------------------------------------------------------------ talking to the machine

    def _wrap_template(self) -> str:
        e = self.env.model_dump()
        if e.get("software") == "apptainer" and e.get("apptainer_image"):
            return ("$(command -v apptainer || command -v singularity) exec --nv "
                    f"{shlex.quote(str(e['apptainer_image']))} bash -c @@CMD@@")
        setup = detect.setup_cmd(e)
        return f"{setup} && eval @@CMD@@" if setup else "eval @@CMD@@"

    async def sh(self, script: str, timeout: float = 60.0) -> tuple[int, str, str]:
        """*script* in a login shell on the machine (not in the run's folder)."""
        return await detect.RUN(detect.ssh_argv(self.env.host, script, self.env.ssh_options, 15), timeout=timeout)

    async def exec_command(self, command: str, *, timeout: float = 120.0,
                           workdir: str | None = None) -> tuple[int, str, str]:
        """*command* in the run's folder, with the software set up (as ``pip-run`` runs it)."""
        if self.container:
            inner = f"docker exec -w /app {self.container} bash -lc {shlex.quote(command)}"
        else:
            inner = self._wrap_template().replace("@@CMD@@", shlex.quote(command))
        return await self.sh(f"mkdir -p {rpath(self.rdir)} && cd {rpath(self.rdir)} && {inner}", timeout)

    # ------------------------------------------------------------------ lifecycle

    async def setup(self) -> None:
        ok, said, _ = await detect.connect(self.env.host, self.env.ssh_options)
        if not ok:
            raise RuntimeError(f"{self.env.name or self.env.host}: {said}. Test it again in Environments.")
        code, _, err = await self.sh(f"mkdir -p {rpath(self.rdir)}", 30)
        if code != 0:
            raise RuntimeError(f"could not make the run's folder on {self.env.host}: {err.strip()[-300:]}")
        if self.container:
            await self._start_container()
        self._write_wrapper()
        self.local.mkdir(parents=True, exist_ok=True)
        if any(self.local.iterdir()):
            await self.push()
        self._syncer = asyncio.create_task(self._sync_loop())

    async def _start_container(self) -> None:
        q = shlex.quote
        image = q(self.image)
        code, _, _ = await self.sh(f"docker image inspect {image} >/dev/null 2>&1 || docker pull {image}", 1800)
        if code != 0:
            raise RuntimeError(f"{self.env.host} could not get the image {self.image} (docker pull failed)")
        gpus = "--gpus all " if self.gpus else ""
        script = (f"docker rm -f {self.container} >/dev/null 2>&1; docker run -d --name {self.container} {gpus}"
                  f"-v {rpath(self.rdir)}:/app -w /app {image} sleep infinity")
        code, out, err = await self.sh(script, 120)
        if code != 0:
            raise RuntimeError(f"could not start the run's container on {self.env.host}: {(err or out).strip()[-300:]}")

    def _write_wrapper(self) -> None:
        self.bin_dir.mkdir(parents=True, exist_ok=True)
        limit = int(self.env.login_timeout_s) if self.env.kind == "slurm" else 0
        cfg = {"host": self.env.host, "options": list(self.env.ssh_options), "dir": rpath(self.rdir),
               "rsync_dir": rsync_path(self.rdir), "local": str(self.local), "container": self.container,
               "wrap": self._wrap_template(), "limit": limit}
        what = {"docker": "in Docker there", "conda": f"conda env {self.env.conda_env}",
                "modules": f"module load {self.env.modules}", "apptainer": "in an Apptainer image"}.get(
            self.env.software, "as it is set up there")
        text = _WRAPPER.format(python=sys.executable, host=self.env.host, what=what, cfg=json.dumps(cfg),
                               local=str(self.local))
        path = self.bin_dir / "pip-run"
        path.write_text(text)
        path.chmod(0o755)

    async def teardown(self) -> None:
        if self._syncer is not None:
            self._syncer.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._syncer
            self._syncer = None
        if self.container:
            with contextlib.suppress(Exception):
                await self.sh(f"docker rm -f {self.container} >/dev/null 2>&1", 60)

    async def run_verifier(self, *, timeout: float = 600.0) -> tuple[bool, float, str]:
        logger.warning("Acceptance tests (sandbox.tests_dir) are not run on a remote environment")
        return True, 1.0, "acceptance tests not run (remote environment)"

    # ------------------------------------------------------------------ the run's files

    def _rsync_shell(self) -> list[str]:
        return ["-e", shlex.join(["ssh", "-o", "BatchMode=yes", *self.env.ssh_options])]

    async def push(self) -> None:
        """This Mac's copy of the run's folder (inputs) there; a newer file there is kept."""
        args = ["rsync", "-a", "-z", "-u", *self._rsync_shell(), f"{self.local}/",
                f"{self.env.host}:{rsync_path(self.rdir)}/"]
        code, _, err = await detect.RUN(args, timeout=3600)
        if code not in (0, 24):
            raise RuntimeError(f"copying the run's files to {self.env.host} failed: {err.strip()[-300:]}")

    async def sync_down(self, dest: Path | None = None) -> bool:
        """The run's folder there, copied to this Mac (large files stay there)."""
        dest = Path(dest or self.local)
        dest.mkdir(parents=True, exist_ok=True)
        args = ["rsync", "-a", "-z", "-u", f"--max-size={self.env.sync_max_mb}m",
                *[f"--exclude={p}" for p in SYNC_EXCLUDE], *self._rsync_shell(),
                f"{self.env.host}:{rsync_path(self.rdir)}/", f"{dest}/"]
        async with self._sync_lock:
            code, _, err = await detect.RUN(args, timeout=3600)
        self.last_sync = {"at": time.time(), "ok": code in (0, 24), "error": "" if code in (0, 24) else err.strip()[-300:]}
        if code not in (0, 24):
            logger.warning("Copying the run's folder back from %s failed: %s", self.env.host, err.strip()[-300:])
            return False
        return True

    async def extract_workspace(self, dest: Path) -> bool:
        return await self.sync_down(dest)

    async def _sync_loop(self) -> None:
        while True:
            await asyncio.sleep(SYNC_EVERY_S)
            with contextlib.suppress(Exception):
                await self.sync_down()


class RemoteSlurmCompute(SlurmCompute):
    """Cluster jobs of a run whose folder is on the cluster: sbatch there, from the run's folder."""

    kind = "SLURM"

    def __init__(self, config: SlurmConfig, *, remote: RemoteBackend, campaign_dir: Path,
                 publish: Any = None) -> None:
        super().__init__(config, campaign_dir=campaign_dir, workspace_dir=Path(campaign_dir) / "workspace",
                         image="", backend=None, publish=publish)
        self.remote = remote

    async def start(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(FileNotFoundError):
            self.socket_path.unlink()
        self._server = await asyncio.start_unix_server(self._handle, path=str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        self._poller = asyncio.create_task(self._poll_loop())

    async def _image(self) -> str:
        return ""

    async def _prepare_image(self) -> str:
        return ""

    async def _make_writable(self, job: ClusterJob) -> None:
        return None

    async def _slurm(self, *args: str, timeout: float = 60.0) -> tuple[int, str, str]:
        return await self.remote.sh(f"cd {rpath(self.remote.rdir)} 2>/dev/null; " + shlex.join(args), timeout)

    def _script(self, job: ClusterJob, image: str) -> str:
        c = self.config
        lines = ["#!/bin/bash", f"#SBATCH --job-name={job.job_name}", f"#SBATCH --output={job.dir}/slurm.out",
                 f"#SBATCH --time={job.time_limit}", f"#SBATCH --cpus-per-task={job.cpus}",
                 f"#SBATCH --mem={job.mem_gb}G", "#SBATCH --nodes=1", "#SBATCH --ntasks=1"]
        if job.partition:
            lines.append(f"#SBATCH --partition={job.partition}")
        if job.gpus:
            lines.append(f"#SBATCH --gres=gpu:{job.gpus}")
        if c.account:
            lines.append(f"#SBATCH --account={c.account}")
        if c.qos:
            lines.append(f"#SBATCH --qos={c.qos}")
        lines += [f"#SBATCH {a}" for a in c.extra_args]
        run = detect.wrap(self.remote.env.model_dump(), f"bash {shlex.quote(job.dir + '/run.sh')}")
        lines += ['cd "$SLURM_SUBMIT_DIR"', run, "code=$?", f"echo $code > {shlex.quote(job.dir + '/exit_code')}",
                  "exit $code"]
        return "\n".join(lines) + "\n"

    async def _sbatch(self, job: ClusterJob, image: str) -> str:
        run = base64.b64encode(f"#!/bin/bash\n# job {job.id} ({job.name})\n{job.command}\n".encode()).decode()
        script = base64.b64encode(self._script(job, image).encode()).decode()
        d = shlex.quote(job.dir)
        cmd = (f"mkdir -p {rpath(self.remote.rdir)}/{d} && cd {rpath(self.remote.rdir)} && "
               f"echo {run} | base64 -d > {d}/run.sh && echo {script} | base64 -d > {d}/job.sbatch && "
               f"sbatch --parsable {d}/job.sbatch")
        code, out, err = await self.remote.sh(cmd, 60)
        slurm_id = out.strip().split(";")[0].strip()
        if code != 0 or not slurm_id.isdigit():
            raise RuntimeError((err or out).strip()[-500:] or f"sbatch exited with {code}")
        return slurm_id

    async def _finished(self, job: ClusterJob) -> None:
        # the job's folder (output, exit code) to this Mac first: the base class reads it there
        shell = shlex.join(["ssh", "-o", "BatchMode=yes", *self.remote.env.ssh_options])
        local = self.workspace_dir / job.dir
        local.mkdir(parents=True, exist_ok=True)
        await detect.RUN(["rsync", "-a", "-e", shell,
                          f"{self.remote.env.host}:{rsync_path(self.remote.rdir)}/{job.dir}/", f"{local}/"], timeout=300)
        await super()._finished(job)

    async def logs(self, job: Any, tail: int = 200) -> dict[str, Any]:
        j = self._job(job)
        if not (j.active and j.slurm_id):
            return await super().logs(job, tail)
        tail = max(1, min(int(tail), 2000))
        code, out, err = await self.remote.sh(
            f"tail -n {tail} {rpath(self.remote.rdir)}/{shlex.quote(j.dir + '/' + j.out)}", 30)
        if code != 0:
            return {"job": j.view(), "text": "", "message": (err or out).strip()[-300:] or "no output yet"}
        return {"job": j.view(), "text": out.rstrip("\n"), "lines": None}

    def agent_prompt(self, in_container: bool = False) -> str:
        c = self.config
        parts = [p for p in [c.partition, *c.partitions] if p]
        limits = [f"at most {c.max_gpus_per_job} GPUs and {c.max_time} per job", f"{c.max_jobs} jobs at a time"]
        if c.max_gpu_hours:
            limits.append(f"{c.max_gpu_hours:g} GPU hours for the whole experiment")
        sw = {"conda": f"conda env {self.remote.env.conda_env}", "modules": f"module load {self.remote.env.modules}",
              "apptainer": f"the Apptainer image {self.remote.env.apptainer_image}"}.get(self.remote.env.software,
                                                                                        "the cluster's software")
        return (
            "\n## Cluster jobs (SLURM)\n"
            "All real computing (training, simulations, anything that takes more than a minute or needs a GPU) goes "
            "to SLURM as a job:\n"
            "  pippin job submit --name train --gpus 1 --time 2:00:00 -- python train.py --epochs 20\n"
            f"The job runs on a compute node, in the run's folder ({self.remote.rdir}), with {sw} set up, so it "
            "sees the files you made there with pip-run. Its output goes to .pippin/jobs/<id>-<name>/slurm.out in "
            "that folder.\n"
            "  pippin job status [<id>]            the jobs and their states\n"
            "  pippin job logs <id> [--tail 200]   its output\n"
            "  pippin job cancel <id>\n"
            "  pippin job await <id> [<id> ...]    then END YOUR TURN: you are resumed when they end\n"
            "  pippin job wait <id> [--minutes N]   wait in place for a short job\n"
            "To wait for a job that takes longer than a few minutes, run `pippin job await <ids>` and end your turn "
            "with a short note of what you are waiting for. You are resumed when the jobs end, and in between "
            f"(after {c.check_in_minutes[0]:g} minutes at first, later every {c.check_in_minutes[-1]:g} minutes) with "
            "their state; if a job is still pending, its reason says why. Do not poll with sleep.\n"
            "Run `pippin job` directly on this Mac, not inside pip-run. Options: --gpus, --time (HH:MM:SS), --cpus, "
            f"--mem (GB), --partition ({', '.join(parts) or 'the default'}). Limits: {'; '.join(limits)}. Name the "
            "job IDs and their output in your report.\n")
