"""A person's environments, each project's default, and which runs used which.

Kept as the person's preferences (``auth_store``): environments are theirs (their SSH keys, their accounts), and so
is the choice of where their runs of a project go.

* ``environments``: the environments they saved (``This Mac`` is built in, with their changes in ``env_mac``);
* ``env_defaults``: ``{"projects": {project_id: env_id}, "new": env_id}``;
* ``env_used``: ``{env_id: [{project_id, project, run_id, run, at}, ...]}``, newest first.

Removing an environment never touches the machine: it only goes from this list, and whatever used it as a default
runs on This Mac again.
"""

from __future__ import annotations

import copy
import re
import time
import uuid
from typing import Any

PREF_ENVS = "environments"
PREF_MAC = "env_mac"
PREF_DEFAULTS = "env_defaults"
PREF_USED = "env_used"
MAC = "mac"
KINDS = ("local-docker", "local-host", "ssh", "slurm")
MAX_USED = 40
# what a person may change on an environment (by talking to Pip), and what it must look like
EDITABLE = {"name", "short", "cpus", "memory_gb", "gpus", "gpu_name", "hours", "notes", "docker_image",
            "conda_env", "modules", "apptainer_image", "software", "partition", "account", "qos", "remote_dir",
            "python", "made_for"}
_NAME_RE = re.compile(r"^[\w .,'’()+\-–—/:&@]{1,60}$")


def _prefs() -> Any:
    from aurora.auth.store import auth_store
    return auth_store


def _sandbox() -> dict[str, Any]:
    try:
        from aurora.api.routes.campaigns import base_config
        return dict(base_config().get("sandbox") or {})
    except Exception:
        return {}


def mac(owner: str) -> dict[str, Any]:
    """This Mac: the console's own sandbox settings, with the person's changes over them."""
    sb = _sandbox()
    docker = sb.get("docker", True) is not False
    base = {
        "id": MAC, "builtin": True, "kind": "local-docker" if docker else "local-host", "name": "This Mac",
        "short": "This Mac", "host": "", "software": "docker" if docker else "none",
        "docker_image": str(sb.get("image") or "python:3.11-slim"),
        "cpus": float(sb.get("cpus") or 4), "memory_gb": round(int(sb.get("memory_mb") or 8192) / 1024, 1),
        "gpus": 0, "gpu_name": "", "hours": None, "notes": "", "created_at": 0,
        "tested": None,
    }
    mine = _prefs().get_pref(owner, PREF_MAC) or {}
    base.update({k: v for k, v in mine.items() if k in EDITABLE | {"tested"}})
    return base


def saved(owner: str) -> list[dict[str, Any]]:
    return [e for e in (_prefs().get_pref(owner, PREF_ENVS) or []) if isinstance(e, dict) and e.get("id")]


def all_envs(owner: str) -> list[dict[str, Any]]:
    return [mac(owner), *saved(owner)]


def get(owner: str, env_id: str) -> dict[str, Any] | None:
    if not env_id or env_id == MAC:
        return mac(owner)
    return next((e for e in saved(owner) if e["id"] == env_id), None)


def _clean(card: dict[str, Any]) -> dict[str, Any]:
    """What a saved environment keeps of a card from the conversation."""
    keep = ("kind", "name", "short", "host", "ssh_options", "remote_dir", "software", "conda_env", "modules",
            "apptainer_image", "docker_image", "python", "cpus", "memory_gb", "gpus", "gpu_name", "hours",
            "partition", "partitions", "account", "qos", "notes", "made_for", "tested", "detected")
    out = {k: copy.deepcopy(card[k]) for k in keep if k in card}
    if out.get("kind") not in KINDS:
        raise ValueError("an environment needs a kind: local-docker, local-host, ssh or slurm")
    name = str(out.get("name") or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError("give it a short name (letters, digits and a few signs, at most 60)")
    out["name"] = name
    out["short"] = str(out.get("short") or name)[:30]
    if out["kind"] in ("ssh", "slurm") and not re.match(r"^[\w.@\-]{1,100}$", str(out.get("host") or "")):
        raise ValueError("an SSH or cluster environment needs the host ssh reaches")
    return out


def add(owner: str, card: dict[str, Any]) -> dict[str, Any]:
    env = _clean(card)
    env["id"] = "e" + uuid.uuid4().hex[:8]
    env["created_at"] = time.time()
    envs = saved(owner)
    if any(e["name"].lower() == env["name"].lower() for e in envs) or env["name"].lower() == mac(owner)["name"].lower():
        env["name"] = env["short"] = f"{env['name']} ({len(envs) + 2})"
    envs.append(env)
    _prefs().set_pref(owner, PREF_ENVS, envs)
    return env


def change(owner: str, env_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Apply a change the person agreed to (only the fields people may change)."""
    bad = set(fields) - EDITABLE - {"tested"}
    if bad:
        raise ValueError(f"{', '.join(sorted(bad))} cannot be changed")
    if "name" in fields and not _NAME_RE.match(str(fields["name"]).strip()):
        raise ValueError("give it a short name (letters, digits and a few signs, at most 60)")
    if env_id == MAC:
        mine = _prefs().get_pref(owner, PREF_MAC) or {}
        mine.update(fields)
        _prefs().set_pref(owner, PREF_MAC, mine)
        return mac(owner)
    envs = saved(owner)
    for e in envs:
        if e["id"] == env_id:
            e.update(copy.deepcopy(fields))
            _prefs().set_pref(owner, PREF_ENVS, envs)
            return e
    raise KeyError(env_id)


def remove(owner: str, env_id: str) -> dict[str, Any]:
    """Forget an environment (nothing on the machine is touched); its defaults go back to This Mac."""
    if env_id == MAC:
        raise ValueError("This Mac is always there; change it instead")
    envs = saved(owner)
    gone = next((e for e in envs if e["id"] == env_id), None)
    if gone is None:
        raise KeyError(env_id)
    _prefs().set_pref(owner, PREF_ENVS, [e for e in envs if e["id"] != env_id])
    d = defaults(owner)
    d["projects"] = {p: x for p, x in d["projects"].items() if x != env_id}
    if d.get("new") == env_id:
        d["new"] = MAC
    _prefs().set_pref(owner, PREF_DEFAULTS, d)
    return gone


# ----------------------------------------------------------------------------------------------- defaults and uses

def defaults(owner: str) -> dict[str, Any]:
    d = _prefs().get_pref(owner, PREF_DEFAULTS) or {}
    return {"projects": dict(d.get("projects") or {}), "new": d.get("new") or MAC}


def project_default(owner: str, project_id: str) -> str:
    d = defaults(owner)
    env_id = d["projects"].get(project_id) or d["new"]
    return env_id if get(owner, env_id) is not None else MAC


def set_project_default(owner: str, project_id: str, env_id: str) -> None:
    if get(owner, env_id) is None:
        raise KeyError(env_id)
    d = defaults(owner)
    d["projects"][project_id] = env_id
    _prefs().set_pref(owner, PREF_DEFAULTS, d)


def set_new_default(owner: str, env_id: str) -> None:
    if get(owner, env_id) is None:
        raise KeyError(env_id)
    d = defaults(owner)
    d["new"] = env_id
    _prefs().set_pref(owner, PREF_DEFAULTS, d)


def record_use(owner: str, env_id: str, project_id: str, project: str, run_id: str, run: str) -> None:
    used = _prefs().get_pref(owner, PREF_USED) or {}
    rows = [r for r in used.get(env_id) or [] if r.get("run_id") != run_id]
    rows.insert(0, {"project_id": project_id, "project": project, "run_id": run_id, "run": run, "at": time.time()})
    used[env_id] = rows[:MAX_USED]
    _prefs().set_pref(owner, PREF_USED, used)


def used(owner: str) -> dict[str, list[dict[str, Any]]]:
    return _prefs().get_pref(owner, PREF_USED) or {}


# ----------------------------------------------------------------------------------------------- how it reads

def where(env: dict[str, Any]) -> str:
    k = env.get("kind")
    if k == "local-docker":
        return "This Mac, in a container (Docker)"
    if k == "local-host":
        return "This Mac, directly"
    if k == "ssh":
        return f"{env.get('host')}, over SSH"
    part = env.get("partition")
    return f"{env.get('host')} · SLURM" + (f", partition {part}" if part else "")


def software(env: dict[str, Any]) -> str:
    s = env.get("software")
    if env.get("kind") == "local-docker":
        return f"A fresh container for each run ({env.get('docker_image') or 'python:3.11-slim'}), plus what the run installs"
    if s == "docker":
        return f"Docker there ({env.get('docker_image') or 'python:3.11-slim'})"
    if s == "conda":
        return f"conda env {env.get('conda_env')}"
    if s == "modules":
        return f"module load {env.get('modules')}"
    if s == "apptainer":
        return f"Apptainer image {env.get('apptainer_image')}"
    if s == "venv":
        return "A fresh Python environment for each run"
    return "What is on the machine"


def resources(env: dict[str, Any]) -> str:
    gpus = int(env.get("gpus") or 0)
    gpu = f"{gpus} × {env['gpu_name']}" if gpus and env.get("gpu_name") else (f"{gpus} GPU{'s' if gpus != 1 else ''}"
                                                                           if gpus else "no GPU")
    parts = [gpu]
    if env.get("cpus"):
        parts.append(f"{env['cpus']:g} CPUs" if isinstance(env["cpus"], (int, float)) else f"{env['cpus']} CPUs")
    if env.get("memory_gb"):
        parts.append(f"{env['memory_gb']:g} GB")
    if env.get("hours"):
        parts.append(f"up to {env['hours']:g} h")
    if env.get("kind") == "slurm" and env.get("account"):
        parts.append(f"account {env['account']}")
    return " · ".join(parts)


def how(env: dict[str, Any]) -> str:
    k, host = env.get("kind"), env.get("host")
    if k == "local-docker":
        return "Pip’s coding agent runs here and works inside the run’s container."
    if k == "local-host":
        return ("Pip’s coding agent runs commands on this Mac directly, starting in the run’s folder. Nothing walls "
                "them in the way a container does, so use it for work you trust.")
    if k == "ssh":
        inside = "inside Docker there" if env.get("software") == "docker" else software(env)
        return (f"The run’s files live on {host}, in {env.get('remote_dir') or '~/pippin-runs'}. Pip’s coding agent "
                f"stays on this Mac; its commands and files go to {host} ({inside}).")
    return (f"The run’s files live on the cluster, in {env.get('remote_dir') or '~/pippin-runs'}. Quick commands "
            f"(reading files, editing code, small checks) run on {host}; real computing goes to SLURM with sbatch, "
            "and you see each job queue and run on the run’s page. Nothing heavy runs on the login node.")


def uses_docker(env: dict[str, Any]) -> bool:
    return env.get("kind") == "local-docker"


def view(owner: str, project_names: dict[str, str] | None = None) -> dict[str, Any]:
    names = project_names or {}
    d, u = defaults(owner), used(owner)
    rows = []
    for e in all_envs(owner):
        rows.append({**e, "where": where(e), "software_text": software(e), "resources": resources(e), "how": how(e),
                     "default_for": [{"project_id": p, "project": names.get(p, p)}
                                     for p, x in d["projects"].items() if x == e["id"] and p in names],
                     "default_new": d["new"] == e["id"], "used": u.get(e["id"], [])[:8],
                     "uses_docker": uses_docker(e)})
    return {"environments": rows, "new": d["new"]}


# ----------------------------------------------------------------------------------------------- into a run

def _hhmmss(hours: float) -> str:
    total = int(round(float(hours) * 3600))
    d, rest = divmod(total, 86400)
    h, rest = divmod(rest, 3600)
    m = rest // 60
    return f"{d}-{h:02d}:{m:02d}:00" if d else f"{h:02d}:{m:02d}:00"


def snapshot(env: dict[str, Any]) -> dict[str, Any]:
    """What a run keeps of its environment (shown on its page, used again on resume)."""
    return {"id": env.get("id"), "name": env.get("name"), "kind": env.get("kind"), "where": where(env),
            "software": software(env), "resources": resources(env), "host": env.get("host") or "",
            "record": {k: v for k, v in env.items() if k not in ("used", "tested", "detected")}}


def apply(raw: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    """Put *env* into a run's raw config: which backend, its limits, and the cluster's jobs."""
    k = env.get("kind")
    sb = raw.setdefault("sandbox", {})
    rec = {"id": env.get("id") or "", "name": env.get("name") or "", "kind": k}
    compute = raw.setdefault("compute", {})
    if k == "local-docker":
        sb["docker"] = True
        if env.get("docker_image"):
            sb["image"] = env["docker_image"]
    if k in ("local-docker", "local-host") and env.get("cpus"):
        sb["cpus"] = float(env["cpus"])
    if k in ("local-docker", "local-host") and env.get("memory_gb"):
        sb["memory_mb"] = int(float(env["memory_gb"]) * 1024)
    if env.get("builtin"):
        raw["environment"] = {**rec, "kind": ""}   # This Mac: the console's sandbox and compute, as before
        return raw
    if k == "local-docker":
        pass
    elif k == "local-host":
        sb["docker"] = False
        sb["allow_host_bash"] = True
        rec.update(software=env.get("software") or "none", conda_env=env.get("conda_env") or "",
                   python=env.get("python") or "")
    else:
        sb["docker"] = False
        sb["allow_host_bash"] = False
        rec.update(host=env.get("host") or "", ssh_options=list(env.get("ssh_options") or []),
                   remote_dir=env.get("remote_dir") or "~/pippin-runs", software=env.get("software") or "none",
                   conda_env=env.get("conda_env") or "", modules=env.get("modules") or "",
                   apptainer_image=env.get("apptainer_image") or "", docker_image=env.get("docker_image") or "",
                   gpus=int(env.get("gpus") or 0))
        if env.get("cpus"):
            sb["cpus"] = float(env["cpus"])
        if env.get("memory_gb"):
            sb["memory_mb"] = int(float(env["memory_gb"]) * 1024)
    compute["ssh"] = {**(compute.get("ssh") or {}), "enabled": False}
    if k == "slurm":
        hours = float(env.get("hours") or 24)
        parts = [p for p in env.get("partitions") or [] if p and p != env.get("partition")]
        gpus = int(env.get("gpus") or 0)
        compute["slurm"] = {
            **(compute.get("slurm") or {}), "enabled": True, "submit_via": [],
            "partition": env.get("partition") or "", "partitions": parts, "account": env.get("account") or "",
            "qos": env.get("qos") or "", "max_time": _hhmmss(hours), "default_time": _hhmmss(min(hours, 4)),
            "max_gpus_per_job": max(gpus, 1) if gpus else 8,
            "cpus_per_gpu": max(1, int(float(env.get("cpus") or 8) / max(gpus, 1))),
            "mem_per_gpu_gb": max(1, int(float(env.get("memory_gb") or 64) / max(gpus, 1))),
        }
    else:
        compute["slurm"] = {**(compute.get("slurm") or {}), "enabled": False}
    raw["environment"] = rec
    return raw
