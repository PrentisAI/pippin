"""Environments: where a person's runs run (``pippin.environments``).

The list, each project's default, and the conversation with Pip that sets one up or changes one.  Pip's tests use
this machine's own SSH keys, so setting up a machine over SSH or a cluster (and this Mac without a container) is for
whoever runs the console (or an admin), as the console's compute settings were.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pippin.auth.guard import current_user
from pippin.environments import store as env_store
from pippin.environments import talk as env_talk

router = APIRouter(prefix="/api/environments", tags=["environments"])


def _me() -> str:
    return current_user().user_id


def _may_reach_machines() -> bool:
    u = current_user()
    return bool(u.is_local or u.is_admin)


def _names() -> dict[str, str]:
    from pippin.api.routes.campaigns import store
    from pippin.auth.guard import can_see
    u = current_user()
    out = {}
    for row in store.list_campaigns():
        try:
            if can_see(u, row["campaign_id"]):
                out[row["campaign_id"]] = row.get("name") or row["campaign_id"]
        except Exception:
            continue
    return out


async def _state(env: dict[str, Any]) -> dict[str, Any]:
    """Works or needs you: This Mac asks Docker (kept for a minute); the others say how their last test went."""
    if env.get("kind") == "local-docker" and env.get("builtin"):
        from pippin.connectors import _cached
        from pippin.core.requirements import _docker_ok
        ok, why = await asyncio.to_thread(_cached, "docker", _docker_ok, 60)
        return {"ok": ok, "text": "Docker is running" if ok else f"Docker isn’t answering: {why}"}
    t = env.get("tested") or {}
    if not t:
        return {"ok": True, "text": "Not tested yet"} if env.get("builtin") else {"ok": False, "text": "Not tested yet"}
    return {"ok": bool(t.get("ok")), "text": t.get("text") or ""}


@router.get("")
async def list_environments() -> dict[str, Any]:
    out = await asyncio.to_thread(env_store.view, _me(), _names())
    for e in out["environments"]:
        e["state"] = await _state(e)
    out["may_add_machines"] = _may_reach_machines()
    return out


@router.get("/project/{project_id}")
async def project_environment(project_id: str) -> dict[str, Any]:
    """The project's default environment for the person asking, and every environment they can pick."""
    env_id = env_store.project_default(_me(), project_id)
    envs = env_store.all_envs(_me())
    return {"default": env_id, "project": _names().get(project_id, ""), "environments": [{"id": e["id"], "name": e["name"], "short": e.get("short") or e["name"],
                                                 "kind": e["kind"], "where": env_store.where(e),
                                                 "resources": env_store.resources(e)} for e in envs]}


class Default(BaseModel):
    env_id: str
    project_id: str = ""
    new: bool = False


@router.put("/defaults")
async def set_default(body: Default) -> dict[str, Any]:
    from pippin.auth.guard import can_see
    try:
        if body.project_id:
            if not can_see(current_user(), body.project_id):
                raise HTTPException(404, "Project not found")
            env_store.set_project_default(_me(), body.project_id, body.env_id)
        if body.new:
            env_store.set_new_default(_me(), body.env_id)
    except KeyError:
        raise HTTPException(404, "No such environment") from None
    return await list_environments()


@router.delete("/{env_id}")
async def remove_environment(env_id: str) -> dict[str, Any]:
    """Forget it. Nothing on the machine is touched; what used it as a default runs on This Mac again."""
    try:
        gone = env_store.remove(_me(), env_id)
    except KeyError:
        raise HTTPException(404, "No such environment") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {**await list_environments(), "removed": gone["name"]}


# ----------------------------------------------------------------------------------------------- talking to Pip

class Start(BaseModel):
    text: str = ""
    where: str = "page"           # page | new-run
    project_id: str = ""


class Reply(BaseModel):
    text: str


class Save(BaseModel):
    mode: str = "save"            # save | run (this run) | proj (the project's default) | new (new projects)


def _talk(talk_id: str) -> env_talk.Talk:
    try:
        return env_talk.get(_me(), talk_id)
    except KeyError:
        raise HTTPException(404, "That conversation has ended; start again") from None


@router.post("/talk")
async def start_talk(body: Start) -> dict[str, Any]:
    """Pip looks around, then asks where runs should go (or reads it from *text*)."""
    if not _may_reach_machines():
        raise HTTPException(403, "Setting up machines uses the console’s own SSH keys: ask whoever runs it")
    project = ""
    if body.project_id:
        project = _names().get(body.project_id, "")
        if not project:
            raise HTTPException(404, "Project not found")
    t = await env_talk.start(_me(), body.text.strip()[:600], "new-run" if body.where == "new-run" else "page",
                             body.project_id, project)
    return t.view()


@router.get("/talk/{talk_id}")
async def get_talk(talk_id: str) -> dict[str, Any]:
    return _talk(talk_id).view()


@router.post("/talk/{talk_id}/reply")
async def reply_talk(talk_id: str, body: Reply) -> dict[str, Any]:
    t = _talk(talk_id)
    if t.busy:
        raise HTTPException(409, "Pip is testing; wait for it")
    await t.reply(body.text.strip()[:600])
    return t.view()


@router.post("/talk/{talk_id}/save")
async def save_talk(talk_id: str, body: Save) -> dict[str, Any]:
    t = _talk(talk_id)
    try:
        env = t.save(body.mode)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"saved": {**env, "where": env_store.where(env)}, **await list_environments()}


@router.delete("/talk/{talk_id}")
async def close_talk(talk_id: str) -> dict[str, Any]:
    env_talk.close(_me(), talk_id)
    return {"ok": True}


@router.post("/{env_id}/change")
async def change_environment(env_id: str) -> dict[str, Any]:
    """Pip asks what should change; the change applies only on Apply."""
    e = env_store.get(_me(), env_id)
    if e is None:
        raise HTTPException(404, "No such environment")
    if e["kind"] in ("ssh", "slurm", "local-host") and not _may_reach_machines():
        raise HTTPException(403, "Only whoever runs the console can change this one")
    return env_talk.start_edit(_me(), env_id).view()


@router.post("/talk/{talk_id}/apply")
async def apply_change(talk_id: str) -> dict[str, Any]:
    t = _talk(talk_id)
    try:
        t.apply()
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc)) from None
    return t.view()


@router.post("/talk/{talk_id}/skip")
async def skip_change(talk_id: str) -> dict[str, Any]:
    t = _talk(talk_id)
    t.skip()
    return t.view()
