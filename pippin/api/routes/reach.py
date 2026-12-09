"""Agent Reach on the Sources page: which of its channels work, adding and removing them, logging in (the person
does it, in Agent Reach's own browser), and handing it a transcription key Pippin already has.

Installing it is on the setup checklist (``POST /api/setup/agent-reach``). Everything that changes Agent Reach runs
only on a console without accounts, on the machine it is installed on. Keys go to it on stdin; none is returned,
shown or logged.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pippin.auth.guard import current_user
from pippin.feed import reach

router = APIRouter(prefix="/api/reach", tags=["feed"])

# channel -> {"state": "adding" | "removing" | "failed", "error": str}; adding installs its tools (minutes)
_jobs: dict[str, dict[str, Any]] = {}
_tasks: set[asyncio.Task] = set()


def _local() -> None:
    if not current_user().is_local:
        raise HTTPException(403, "Agent Reach is managed on the machine it runs on, by whoever runs the console")


def _channel(name: str) -> str:
    if name not in reach.CHANNEL_NAMES:
        raise HTTPException(400, f"Pippin does not use the channel {name!r}")
    return name


def _view() -> dict[str, Any]:
    from pippin.api.routes.setup import _install_state
    local = current_user().is_local
    installed = reach.installed()
    version = reach.version() if installed else ""
    state, error = _install_state("agent-reach")
    chans = reach.channels() if version else []
    for c in chans:
        job = _jobs.get(c["channel"])
        if job:
            c["job"], c["job_error"] = job["state"], job.get("error", "")
    return {"installed": bool(version), "version": version, "pinned": reach.PINNED, "homepage": reach.HOMEPAGE,
            "local": local, "install": state, "install_error": error, "channels": chans,
            "login_channels": list(reach.LOGIN_CHANNELS),
            "keys": reach.reusable_keys() if local else [],
            "skills": reach.skill_places() if version and local else [], "note": reach.DISCLOSURE}


@router.get("")
async def get_reach() -> dict[str, Any]:
    return await asyncio.to_thread(_view)


class ChannelBody(BaseModel):
    channel: str
    on: bool = True


@router.post("/channel")
async def set_channel(body: ChannelBody) -> dict[str, Any]:
    """Add a channel (Agent Reach installs what it needs, in the background) or remove it."""
    _local()
    ch = _channel(body.channel)
    if not reach.installed():
        raise HTTPException(400, "Install Agent Reach first (Settings → Setup)")
    if _jobs.get(ch, {}).get("state") in ("adding", "removing"):
        return await get_reach()
    _jobs[ch] = {"state": "adding" if body.on else "removing"}

    async def go() -> None:
        try:
            await reach.run(["add" if body.on else "remove", ch], 900)
            _jobs.pop(ch, None)
        except (reach.ReachMissing, reach.ReachFailed) as exc:
            _jobs[ch] = {"state": "failed", "error": str(exc)}

    task = asyncio.create_task(go())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    await asyncio.sleep(0.3)
    return await get_reach()


@router.post("/login")
async def login(body: ChannelBody) -> dict[str, Any]:
    """Open the site's login page in Agent Reach's own browser window; the person logs in there, themselves.
    ``on: false`` asks it to pick up a login just made (``login <channel> --sync``), for channels that need it."""
    _local()
    ch = _channel(body.channel)
    if ch not in reach.LOGIN_CHANNELS:
        raise HTTPException(400, f"{reach.CHANNEL_NAMES[ch]} needs no login")
    try:
        data = await asyncio.to_thread(reach.run_sync, ["login", ch] + ([] if body.on else ["--sync"]), 120)
    except (reach.ReachMissing, reach.ReachFailed) as exc:
        raise HTTPException(400, str(exc)) from None
    first = (data.get("items") or [{}])[0] if isinstance(data.get("items"), list) else {}
    nxt = str(first.get("next") or "")
    return {"next": nxt, "sync": "--sync" in nxt, "reach": await get_reach()}


def _masked(text: str) -> str:
    """An error message with no key in it, whatever Agent Reach said."""
    import os
    for env in ("GROQ_API_KEY", "OPENAI_API_KEY"):
        if os.environ.get(env):
            text = text.replace(os.environ[env], "…")
    return text


class KeyBody(BaseModel):
    which: str          # groq | openai


@router.post("/key")
async def give_key(body: KeyBody) -> dict[str, Any]:
    """Give Agent Reach a transcription key Pippin already has (on stdin; the key is never returned or logged)."""
    _local()
    if body.which not in reach.reusable_keys():
        raise HTTPException(400, "Pippin has no such key; in your own terminal, run: agent-reach configure groq-key")
    try:
        await asyncio.to_thread(reach.give_key, body.which)
    except (reach.ReachMissing, reach.ReachFailed) as exc:
        raise HTTPException(400, _masked(str(exc))) from None
    return await get_reach()
