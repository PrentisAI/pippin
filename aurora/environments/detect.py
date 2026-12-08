"""What Pip can find out by itself, and the real tests of an environment.

Every command goes through :data:`RUN` (tests put a fake shell there).  SSH always runs with ``BatchMode=yes``:
Pip never types a password or a one-time code; when the key does not work, the person lets it in with
``ssh-copy-id`` in their own Terminal.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

Runner = Callable[..., Awaitable[tuple[int, str, str]]]
SSH_CONFIG = Path.home() / ".ssh" / "config"
QUEUE_WAIT_S = 600.0          # how long the test job may wait in the queue before Pip says so
POLL_S = 5.0
TEST_DIR = ".pippin-test"


async def _run(argv: list[str], timeout: float = 30.0, stdin: bytes | None = None) -> tuple[int, str, str]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        return 127, "", f"{argv[0]} is not installed here"
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except TimeoutError:
        proc.kill()
        return 124, "", f"no answer in {timeout:g} s"
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


RUN: Runner = _run
SLEEP: Callable[[float], Awaitable[None]] = asyncio.sleep


def rpath(path: str) -> str:
    """A path on the remote machine for its shell: ~ expanded there (also after --opt=), the rest quoted."""
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        return '"$HOME"/' + shlex.quote(path[2:])
    return shlex.quote(path)


def ssh_argv(host: str, script: str, options: list[str] | None = None, timeout: int = 10) -> list[str]:
    """ssh that never asks for anything, running *script* in a login shell (conda, modules and SLURM on PATH)."""
    return ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={timeout}", "-o", "ServerAliveInterval=30",
            *(options or []), host, "bash -lc " + shlex.quote(script)]


async def remote(host: str, script: str, timeout: float = 60.0, options: list[str] | None = None) -> tuple[int, str, str]:
    return await RUN(ssh_argv(host, script, options), timeout=timeout)


# ----------------------------------------------------------------------------------------------- this machine

def ssh_hosts(path: Path | None = None) -> list[str]:
    """The Host entries of ~/.ssh/config (not the patterns)."""
    p = path or SSH_CONFIG
    try:
        text = p.read_text(errors="replace")
    except OSError:
        return []
    out: list[str] = []
    for line in text.splitlines():
        m = re.match(r"\s*Host\s+(.+)$", line, re.I)
        if not m:
            continue
        for h in m.group(1).split():
            if not any(c in h for c in "*?!") and h not in out:
                out.append(h)
    return out[:20]


def _conda() -> str:
    found = shutil.which("conda")
    if found:
        return found
    for base in ("miniconda3", "miniforge3", "anaconda3", "mambaforge"):
        p = Path.home() / base / "bin" / "conda"
        if p.exists():
            return str(p)
    return ""


async def local_conda_envs() -> list[dict[str, str]]:
    """conda envs on this machine: name and bin directory."""
    conda = _conda()
    if not conda:
        return []
    code, out, _ = await RUN([conda, "env", "list", "--json"], timeout=30)
    if code != 0:
        return []
    try:
        prefixes = json.loads(out).get("envs") or []
    except ValueError:
        return []
    envs = []
    for p in prefixes:
        name = Path(p).name if "/envs/" in p else "base"
        envs.append({"name": name, "bin": str(Path(p) / "bin")})
    return envs[:12]


async def here() -> dict[str, Any]:
    """What this machine has: Docker answering, the SSH hosts it knows, SLURM, conda."""
    from aurora.core.requirements import _docker_ok
    ok, why = await asyncio.to_thread(_docker_ok)
    return {"docker": ok, "docker_why": why, "hosts": ssh_hosts(), "sbatch": bool(shutil.which("sbatch")),
            "conda": await local_conda_envs(), "cpus": os.cpu_count() or 0}


async def local_python(env: dict[str, Any]) -> tuple[bool, str]:
    """Run Python the way a run on this Mac without a container would."""
    if env.get("software") == "conda" and env.get("python"):
        py = str(Path(env["python"]) / "python")
    else:
        py = shutil.which("python3") or "python3"
    code, out, err = await RUN([py, "-c", "import sys; print(sys.version.split()[0])"], timeout=30)
    if code != 0:
        return False, (err or out).strip()[-300:] or "Python did not start"
    return True, out.strip()


# ----------------------------------------------------------------------------------------------- a remote machine

def why_ssh_failed(host: str, err: str, code: int) -> tuple[str, bool]:
    """In plain words, and whether the key is the problem (the person can fix that with ssh-copy-id)."""
    e = err.lower()
    if any(x in e for x in ("permission denied", "publickey", "keyboard-interactive", "password", "authentication")):
        return f"{host} did not take your SSH key", True
    if "could not resolve" in e or "name or service not known" in e or "nodename nor servname" in e:
        return f"This Mac cannot find a machine called {host}. Check the name, or the Host entry in ~/.ssh/config", False
    if code == 124 or "timed out" in e or "no answer" in e:
        return f"{host} did not answer. Are you on the network (or VPN) it needs?", False
    if "host key verification failed" in e:
        return (f"{host}’s host key is not known on this Mac yet. Run ssh {host} once in Terminal and accept it", False)
    if "connection refused" in e:
        return f"{host} refused the connection: SSH may not run there, or on another port", False
    return f"Could not connect to {host}: {(err.strip().splitlines() or ['no answer'])[-1][:200]}", False


_PROBE = r"""
echo "@@user $(whoami)"
command -v sbatch >/dev/null 2>&1 && echo "@@sbatch yes"
sinfo --version 2>/dev/null | head -1 | sed 's/^/@@version /'
sinfo -h -o '%P|%l|%G|%a' 2>/dev/null | sed 's/^/@@part /'
for t in docker apptainer singularity conda; do command -v $t >/dev/null 2>&1 && echo "@@has $t"; done
type module >/dev/null 2>&1 && echo "@@has module"
conda env list 2>/dev/null | grep -v '^#' | awk 'NF{print "@@conda "$1}'
sacctmgr -nP show assoc user=$(whoami) format=account 2>/dev/null | sort -u | head -8 | sed 's/^/@@account /'
nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader,nounits 2>/dev/null | sed 's/^/@@gpu /'
docker info --format '{{.ServerVersion}}' 2>/dev/null | sed 's/^/@@docker /'
nproc 2>/dev/null | sed 's/^/@@cpus /'
free -g 2>/dev/null | awk '/Mem:/{print "@@mem "$2}'
true
"""


def _limit_hours(text: str) -> float | None:
    t = text.strip()
    if not t or t in ("infinite", "UNLIMITED", "n/a"):
        return None
    days = 0
    if "-" in t:
        d, t = t.split("-", 1)
        days = int(d) if d.isdigit() else 0
    parts = [int(x) for x in t.split(":") if x.isdigit()]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, _ = parts[-3:]
    return days * 24 + h + m / 60


def _gres(text: str) -> tuple[int, str]:
    """gpu:a100:4(S:0-1) -> (4, a100)."""
    m = re.search(r"gpu(?::([\w.-]+))?:(\d+)", text or "")
    if not m:
        return 0, ""
    return int(m.group(2)), m.group(1) or ""


def parse_probe(out: str) -> dict[str, Any]:
    info: dict[str, Any] = {"user": "", "sbatch": False, "version": "", "partitions": [], "has": [], "conda": [],
                            "accounts": [], "gpus": [], "docker": "", "cpus": 0, "mem_gb": 0}
    for line in out.splitlines():
        if not line.startswith("@@"):
            continue
        key, _, val = line[2:].partition(" ")
        val = val.strip()
        if key == "user":
            info["user"] = val
        elif key == "sbatch":
            info["sbatch"] = True
        elif key == "version":
            info["version"] = val
        elif key == "part":
            bits = val.split("|")
            if len(bits) >= 4 and bits[3].strip() in ("up", ""):
                name = bits[0].strip()
                n, kind = _gres(bits[2])
                info["partitions"].append({"name": name.rstrip("*"), "default": name.endswith("*"),
                                           "hours": _limit_hours(bits[1]), "gpus": n, "gpu": kind})
        elif key == "has" and val not in info["has"]:
            info["has"].append(val)
        elif key == "conda" and val not in info["conda"]:
            info["conda"].append(val)
        elif key == "account" and val and val not in info["accounts"]:
            info["accounts"].append(val)
        elif key == "gpu":
            bits = [b.strip() for b in val.split(",")]
            if len(bits) >= 3:
                try:
                    info["gpus"].append({"name": bits[0], "mem_gb": round(float(bits[1]) / 1024),
                                         "used_mb": float(bits[2])})
                except ValueError:
                    pass
        elif key == "docker":
            info["docker"] = val
        elif key == "cpus" and val.isdigit():
            info["cpus"] = int(val)
        elif key == "mem" and val.isdigit():
            info["mem_gb"] = int(val)
    # one partition per name (sinfo lists a partition once per node state)
    seen: dict[str, dict[str, Any]] = {}
    for p in info["partitions"]:
        q = seen.setdefault(p["name"], p)
        q["gpus"] = max(q["gpus"], p["gpus"])
        q["default"] = q["default"] or p["default"]
    info["partitions"] = list(seen.values())
    return info


async def connect(host: str, options: list[str] | None = None) -> tuple[bool, str, bool]:
    """(ok, what happened in plain words, the key is the problem)."""
    code, out, err = await remote(host, "echo pippin-ok", timeout=25, options=options)
    if code == 0 and "pippin-ok" in out:
        return True, f"Connected to {host} with your SSH key", False
    why, key = why_ssh_failed(host, err or out, code)
    return False, why, key


async def probe(host: str, options: list[str] | None = None) -> dict[str, Any]:
    code, out, err = await remote(host, _PROBE, timeout=60, options=options)
    if code != 0 and "@@user" not in out:
        raise RuntimeError(why_ssh_failed(host, err or out, code)[0])
    return parse_probe(out)


def setup_cmd(env: dict[str, Any]) -> str:
    """The shell that sets up the environment's software (in a login shell on the machine)."""
    s = env.get("software")
    if s == "conda" and env.get("conda_env"):
        name = shlex.quote(str(env["conda_env"]))
        return ('{ source "$(conda info --base)/etc/profile.d/conda.sh" 2>/dev/null || true; } && '
                f"conda activate {name}")
    if s == "modules" and env.get("modules"):
        return "module load " + " ".join(shlex.quote(m) for m in str(env["modules"]).split())
    return ""


def wrap(env: dict[str, Any], command: str) -> str:
    """*command* with the software set up: after the setup, or inside the Apptainer image."""
    if env.get("software") == "apptainer" and env.get("apptainer_image"):
        tool = "$(command -v apptainer || command -v singularity)"
        return f"{tool} exec --nv {shlex.quote(str(env['apptainer_image']))} bash -c {shlex.quote(command)}"
    setup = setup_cmd(env)
    return f"{setup} && {command}" if setup else command


_PY_CHECK = ("python -c 'import sys; print(\"@@py\", sys.version.split()[0])' && "
             "(python -c 'import torch; print(\"@@torch\", torch.__version__, torch.version.cuda or \"\")' "
             "2>/dev/null || true)")


async def software(host: str, env: dict[str, Any], options: list[str] | None = None) -> tuple[bool, str]:
    """Check the software works on the machine: Python (and PyTorch, if it is there)."""
    if env.get("software") == "docker":
        image = env.get("docker_image") or "python:3.11-slim"
        code, out, err = await remote(host, f"docker image inspect {shlex.quote(image)} >/dev/null 2>&1 && echo @@have "
                                            f"|| echo @@missing", timeout=40, options=options)
        if code != 0:
            return False, (err or out).strip()[-200:] or "Docker did not answer there"
        if "@@have" in out:
            return True, f"Docker on {host} has {image}"
        return True, f"Docker on {host} answers; {image} is pulled there at the first run"
    code, out, err = await remote(host, wrap(env, _PY_CHECK), timeout=90, options=options)
    py = re.search(r"@@py (\S+)", out)
    if code != 0 or not py:
        last = (err or out).strip().splitlines()
        return False, last[-1][:240] if last else "Python did not start"
    torch = re.search(r"@@torch (\S+) ?(\S*)", out)
    what = f"Python {py.group(1)}"
    if torch:
        what += f", PyTorch {torch.group(1).split('+')[0]}" + (f", CUDA {torch.group(2)}" if torch.group(2) else "")
    return True, what


def _sbatch_opts(part: str, account: str, qos: str, time_limit: str, gpus: int) -> str:
    opts = [f"--time={time_limit}"]
    if part:
        opts.append(f"--partition={part}")
    if account:
        opts.append(f"--account={account}")
    if qos:
        opts.append(f"--qos={qos}")
    if gpus:
        opts.append(f"--gres=gpu:{gpus}")
    return " ".join(shlex.quote(o) for o in opts)


def hhmmss(hours: float) -> str:
    total = int(round(hours * 3600))
    d, rest = divmod(total, 86400)
    h, rest = divmod(rest, 3600)
    return f"{d}-{h:02d}:{rest // 60:02d}:00" if d else f"{h:02d}:{rest // 60:02d}:00"


def why_sbatch_refused(err: str) -> str:
    e = err.lower()
    if "time limit" in e:
        return "time"
    if "account" in e or "association" in e:
        return "account"
    if "partition" in e:
        return "partition"
    if "qos" in e:
        return "qos"
    if "gres" in e or "generic resource" in e:
        return "gpus"
    return "other"


async def check_limits(host: str, env: dict[str, Any], options: list[str] | None = None) -> tuple[bool, str, str]:
    """sbatch --test-only with the hours the person wants: SLURM says whether it would take such a job."""
    hours = float(env.get("hours") or 1)
    opts = _sbatch_opts(env.get("partition") or "", env.get("account") or "", env.get("qos") or "", hhmmss(hours),
                        1 if env.get("gpus") else 0)
    code, out, err = await remote(host, f"sbatch --test-only {opts} --wrap true", timeout=40, options=options)
    text = (err + "\n" + out).strip()
    if code == 0 and "error" not in text.lower():
        return True, "", ""
    return False, why_sbatch_refused(text), (text.splitlines() or [""])[-1][:240]


async def test_job(host: str, env: dict[str, Any], options: list[str] | None = None,
                   step: Callable[[str], Awaitable[None]] | None = None) -> dict[str, Any]:
    """Submit a 1-minute job, wait for it, look at what it saw, copy its output back.

    Returns {ok, id, waited_s, gpu, error, copied} and reports each step through *step*.
    """
    async def say(t: str) -> None:
        if step is not None:
            await step(t)
    base = (env.get("remote_dir") or "~/pippin-runs").rstrip("/")
    tdir = rpath(f"{base}/{TEST_DIR}")
    gpus = 1 if env.get("gpus") else 0
    opts = _sbatch_opts(env.get("partition") or "", env.get("account") or "", env.get("qos") or "", "00:02:00", gpus)
    inner = wrap(env, "nvidia-smi -L 2>/dev/null; " + _PY_CHECK + "; echo @@done")
    script = (f"mkdir -p {tdir} && cd {tdir} && sbatch --parsable --job-name=pippin-test {opts} "
              f"--output={tdir}/test-%j.out --wrap {shlex.quote(inner)}")
    code, out, err = await remote(host, script, timeout=60, options=options)
    job = out.strip().split(";")[0].strip()
    if code != 0 or not job.isdigit():
        return {"ok": False, "error": (err or out).strip().splitlines()[-1][:240] if (err or out).strip() else
                "sbatch did not answer", "why": why_sbatch_refused(err or out)}
    await say(f"Submitted test job {job} to {env.get('partition') or 'the default partition'}")
    t0 = time.monotonic()
    state, reason = "PENDING", ""
    while True:
        code, out, _ = await remote(host, f"squeue -h -j {job} -o '%T|%r'", timeout=30, options=options)
        line = out.strip().splitlines()[0] if out.strip() else ""
        if not line:
            break
        state, _, reason = line.partition("|")
        if time.monotonic() - t0 > QUEUE_WAIT_S:
            return {"ok": False, "id": job, "pending": True, "reason": reason,
                    "waited_s": time.monotonic() - t0,
                    "error": f"still {state.lower()} after {int(QUEUE_WAIT_S // 60)} min ({reason or 'no reason given'})"}
        await SLEEP(POLL_S)
    waited = time.monotonic() - t0
    await say(f"Waited in the queue {_dur(waited)}")
    code, out, err = await remote(host, f"cat {tdir}/test-{job}.out", timeout=30, options=options)
    gpu = re.search(r"GPU \d+: ([^(\n]+)", out)
    torch_cuda = re.search(r"@@torch \S+ (\S+)", out)
    if "@@done" not in out:
        return {"ok": False, "id": job, "waited_s": waited,
                "error": (out.strip().splitlines() or ["the job left no output"])[-1][:240]}
    result: dict[str, Any] = {"ok": True, "id": job, "waited_s": waited, "gpu": gpu.group(1).strip() if gpu else "",
                              "cuda": bool(torch_cuda)}
    if gpus and not gpu:
        result.update(ok=False, error="The job ran, but it saw no GPU")
        return result
    # copy its output back, as the run's results will be
    local = Path(os.environ.get("TMPDIR", "/tmp")) / f"pippin-test-{job}.out"
    rel = f"{base}/{TEST_DIR}"
    rel = rel[2:] if rel.startswith("~/") else rel
    rs = await RUN(["rsync", "-a", "-e", shlex.join(["ssh", "-o", "BatchMode=yes", *(options or [])]),
                    f"{host}:{rel}/test-{job}.out", str(local)], timeout=60)
    result["copied"] = rs[0] == 0
    await remote(host, f"rm -rf {tdir}", timeout=30, options=options)
    return result


def _dur(s: float) -> str:
    return f"{int(s)} s" if s < 90 else f"{round(s / 60)} min"


async def sync_test(host: str, env: dict[str, Any], options: list[str] | None = None) -> tuple[bool, str]:
    """Copy a small folder there and back, as a run's files will be."""
    base = (env.get("remote_dir") or "~/pippin-runs").rstrip("/")
    tmp = Path(os.environ.get("TMPDIR", "/tmp")) / f"pippin-sync-{os.getpid()}"
    (tmp / "up").mkdir(parents=True, exist_ok=True)
    (tmp / "up" / "hello.txt").write_text("pippin\n")
    shell = shlex.join(["ssh", "-o", "BatchMode=yes", *(options or [])])
    there = rpath(f"{base}/{TEST_DIR}")
    rel = f"{base}/{TEST_DIR}"
    rel = rel[2:] if rel.startswith("~/") else rel
    code, _, err = await remote(host, f"mkdir -p {there}", timeout=30, options=options)
    up = await RUN(["rsync", "-a", "-e", shell, f"{tmp}/up/", f"{host}:{rel}/"], timeout=60)
    down = await RUN(["rsync", "-a", "-e", shell, f"{host}:{rel}/", f"{tmp}/down/"], timeout=60)
    await remote(host, f"rm -rf {there}", timeout=30, options=options)
    if up[0] != 0 or down[0] != 0:
        return False, ((up[2] or down[2]).strip().splitlines() or ["rsync failed"])[-1][:200]
    return True, "Copied a test folder there and back"
