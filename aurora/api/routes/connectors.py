"""Connectors: everything Pippin connects to, with its state (``aurora.connectors``).

Setting each one up goes through its own routes (Zotero, chat apps, Agent Reach, keys, settings); here are the list
and the Overleaf token, which had no place of its own outside a run's "Put into Overleaf".
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from aurora import connectors
from aurora.auth.guard import current_user

router = APIRouter(prefix="/api/connectors", tags=["connectors"])


@router.get("")
async def list_connectors(fresh: bool = False) -> dict[str, Any]:
    """Every connector and its state; *fresh*: ask again what is kept for a short while (after a login, an install)."""
    if fresh:
        connectors.forget()
    return await asyncio.to_thread(connectors.view, current_user())


class Token(BaseModel):
    token: str


@router.put("/overleaf/token")
async def put_overleaf_token(body: Token) -> dict[str, Any]:
    """Overleaf's git token (Account settings → Git integration), kept encrypted on this machine."""
    from aurora.auth.secrets import put_key
    token = body.token.strip()
    if len(token) < 10:
        raise HTTPException(400, "Paste the git token from Overleaf (Account settings → Git integration)")
    put_key(current_user().user_id, "overleaf", token)
    return await asyncio.to_thread(connectors.view, current_user(), "overleaf")


@router.delete("/overleaf/token")
async def delete_overleaf_token() -> dict[str, Any]:
    from aurora.auth.store import auth_store
    auth_store.delete_secret(current_user().user_id, "overleaf")
    return await asyncio.to_thread(connectors.view, current_user(), "overleaf")


class Reads(BaseModel):
    pages: bool


@router.put("/notion/reads")
async def notion_reads(body: Reads) -> dict[str, Any]:
    """Whether Pip reads the pages you shared with Notion (off: they go from Notes and from what Pip remembers)."""
    from aurora.notebook import notion
    uid = current_user().user_id
    await asyncio.to_thread(notion.set_reading, uid, body.pages)
    if body.pages:
        notion.refresh_soon(uid)
    return await asyncio.to_thread(connectors.view, current_user(), "notion")
