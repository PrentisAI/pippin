"""Chat with Pip in the console: conversations, side chats, and bringing back what helped (``/api/chat``).

A chat lives in its owner's own brainstorm space (``user:<id>``) as a conversation of kind ``chat``; it can be linked
to a project (Pip then reads that project's runs and literature) or stand on its own. Side chats are its tangents
(brainstorm branches); bringing back is recorded as merges (see ``aurora/brainstorm/chat.py``). Every bring-back,
removal and hiding can be undone: the console offers Undo for a few seconds, and nothing is deleted for good except an
undone bring-back's card.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from aurora.api.routes import brainstorm as bs
from aurora.auth.guard import require
from aurora.brainstorm import agents as ag
from aurora.brainstorm import chat as pip
from aurora.brainstorm.store import bs_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


# ---------------------------------------------------------------------------- helpers

def _mine(chat_id: str) -> dict[str, Any]:
    """A chat of the Chat module the asking person owns (or a side chat of one)."""
    ch, _ = bs._chat(chat_id)
    if ch.get("kind") != "chat" or ch["owner"] != bs._uid():
        raise HTTPException(404, "No such chat")
    return ch


def _root(ch: dict[str, Any]) -> dict[str, Any]:
    return bs_store.chat(bs_store.root_of(ch["chat_id"])) or ch


def _tree(root_id: str) -> dict[str, dict[str, Any]]:
    return {c["chat_id"]: c for c in bs_store.tree(root_id) if c.get("kind") == "chat"}


def _project_name(cid: str) -> str:
    if not cid:
        return ""
    try:
        from aurora.api.routes.campaigns import _ensure_campaign
        return _ensure_campaign(cid).name
    except HTTPException:
        return ""


def _linkable(cid: str) -> None:
    """A project the asking person may link a chat to: one that exists and they can see."""
    require(cid, "view")
    from aurora.api.routes.campaigns import _ensure_campaign
    _ensure_campaign(cid)


def _title(ch: dict[str, Any]) -> str:
    if not ch.get("parent"):
        return "Main chat"
    return ch["title"] or "New side chat"


def _brought(tree: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Which messages were brought where (message ID → the chat it is in now)."""
    out: dict[str, str] = {}
    for cid in tree:
        for r in bs_store.merges(cid):
            for mid in r["items"]:
                out[mid] = r["into"]
    return out


def _msg(m: dict[str, Any], tree: dict[str, dict[str, Any]], brought: dict[str, str]) -> dict[str, Any]:
    uid = bs._uid()
    who = "pip" if m["who"] == pip.PIP else "you" if m["who"] == uid else "system" if m["who"] == "system" else m["who"]
    out = {"msg_id": m["msg_id"], "chat_id": m["chat_id"], "who": who, "kind": m["kind"], "text": m["text"],
           "pending": m["pending"], "created_at": m["created_at"], "widget": m.get("widget"),
           "brought": brought.get(m["msg_id"], "")}
    w = m.get("widget") or {}
    if m["kind"] == "merge":
        b = tree.get(w.get("branch", ""))
        items = []
        for mid in w.get("items") or []:
            x = bs_store.message(mid)
            if x is not None:
                xw = x.get("widget") or {}
                items.append({"msg_id": mid, "who": "pip" if x["who"] == pip.PIP else "merge" if x["kind"] == "merge" else "you",
                              "text": x["text"] if x["kind"] != "merge" else
                              f"From “{_title(tree[xw['branch']]) if xw.get('branch') in tree else xw.get('title', '')}”"})
        out["merge"] = {"branch": w.get("branch", ""), "title": _title(b) if b else w.get("title", ""),
                        "mode": w.get("mode", ""), "items": items}
    return out


def _side(ch: dict[str, Any], tree: dict[str, dict[str, Any]], brought: dict[str, str]) -> dict[str, Any]:
    msgs = bs_store.shown(ch["chat_id"], viewer=bs._uid())
    view = {"chat_id": ch["chat_id"], "parent": ch.get("parent") or "", "from": ch.get("branch_at") or "",
            "title": _title(ch), "named": bool(ch["title"]) or not ch.get("parent"), "hidden": ch["hidden"],
            "created_at": ch["created_at"], "messages": [_msg(m, tree, brought) for m in msgs],
            "merges": [{k: r[k] for k in ("merge_id", "into", "upto", "mode", "items", "card")}
                       for r in bs_store.merges(ch["chat_id"])]}
    if ch.get("parent"):
        tgt = pip.target(ch, tree)
        st = pip.status(ch)
        view.update(status=st, target=tgt["chat_id"], bring_to=ch.get("bring_to") or "",
                    targets=[c["chat_id"] for c in tree.values()
                             if not c["hidden"] and not pip.below(tree, c["chat_id"], ch["chat_id"])],
                    base=_base(ch, tree, brought))
    return view


def _base(ch: dict[str, Any], tree: dict[str, dict[str, Any]], brought: dict[str, str]) -> list[dict[str, Any]]:
    """What a side chat grew from, as Pip sees it: every message above where it started, across each level, with the
    message each level's side chat started from marked (``hop``)."""
    path = set()
    x: dict[str, Any] | None = ch
    while x is not None:
        path.add(x["chat_id"])
        x = tree.get(x.get("parent") or "")
    out = []
    for m in bs_store.inherited(ch["chat_id"]):
        if m["pending"] or m["kind"] not in ("text", "merge"):
            continue
        v = _msg(m, tree, brought)
        # the message the next level (or this side chat) started from
        v["hop"] = next((c["chat_id"] for c in tree.values() if c.get("branch_at") == m["msg_id"] and c["chat_id"] in path), "")
        out.append(v)
    return out


def _view(root: dict[str, Any]) -> dict[str, Any]:
    tree = _tree(root["chat_id"])
    brought = _brought(tree)
    chats = [_side(c, tree, brought) for c in tree.values()]
    return {"chat_id": root["chat_id"], "title": root["title"], "named": root["title"] != pip.NEW_CHAT,
            "project": root.get("project") or "", "project_name": _project_name(root.get("project") or ""),
            "lead": root["lead"], "created_at": root["created_at"], "updated_at": root["updated_at"],
            "chats": chats, "pending": any(m["pending"] for c in chats for m in c["messages"])}


def _listing(root: dict[str, Any]) -> dict[str, Any]:
    """A chat in the sidebar: its visible side chats, nested in the order they branch off."""
    tree = _tree(root["chat_id"])
    order = {}
    for c in tree.values():
        order[c["chat_id"]] = [m["msg_id"] for m in bs_store.shown(c["chat_id"])]
    sides: list[dict[str, Any]] = []

    def walk(cid: str, depth: int) -> None:
        kids = [b for b in tree.values() if b.get("parent") == cid and not b["hidden"]]
        ids = order.get(cid, [])
        kids.sort(key=lambda b: (ids.index(b["branch_at"]) if b["branch_at"] in ids else 1e9, b["created_at"]))
        for b in kids:
            st = pip.status(b)
            sides.append({"chat_id": b["chat_id"], "title": _title(b), "depth": depth, "done": st["done"]})
            walk(b["chat_id"], depth + 1)
    walk(root["chat_id"], 0)
    return {"chat_id": root["chat_id"], "title": root["title"], "named": root["title"] != pip.NEW_CHAT,
            "project": root.get("project") or "", "project_name": _project_name(root.get("project") or ""),
            "updated_at": max(c["updated_at"] for c in tree.values()), "sides": sides}


def _reply(ch: dict[str, Any], question: str) -> None:
    """Pip answers in the background; a suggested side chat (when Pip leads) becomes something to open or not."""
    root = _root(ch)
    project = root.get("project") or ""
    access = bs._access()

    async def go() -> None:
        try:
            chat = bs_store.chat(ch["chat_id"]) or ch
            chat = {**chat, "lead": root["lead"]}
            board = bs._board(chat, project)
            said = await ag.answer(pip.PIP, board, bs_store.context(ch["chat_id"]), question, access)
            text, sug = pip.take_suggestion(said["text"])
            if sug is not None:
                bs_store.update_message(said["msg_id"], text=text, widget={"type": "suggest", **sug})
        except Exception:
            logger.warning("Pip could not answer in %s", ch["chat_id"], exc_info=True)

    task = asyncio.create_task(go())
    bs._tasks.add(task)
    task.add_done_callback(bs._tasks.discard)


# ---------------------------------------------------------------------------- chats

@router.get("/chats")
async def list_chats() -> list[dict[str, Any]]:
    uid = bs._uid()
    roots = [c for c in bs_store.chats(f"user:{uid}") if c.get("kind") == "chat" and not c.get("parent")
             and c["owner"] == uid]
    out = [_listing(c) for c in roots]
    return sorted(out, key=lambda c: -c["updated_at"])


class NewChat(BaseModel):
    project: str = ""


@router.post("/chats")
async def new_chat(body: NewChat) -> dict[str, Any]:
    """An empty chat; one still empty is reused rather than piling up."""
    uid = bs._uid()
    if body.project:
        _linkable(body.project)
    empty = next((c for c in bs_store.chats(f"user:{uid}") if c.get("kind") == "chat" and not c.get("parent")
                  and c["owner"] == uid and not bs_store.messages(c["chat_id"], limit=1)), None)
    if empty is None:
        empty = bs_store.new_chat(f"user:{uid}", uid, pip.NEW_CHAT, kind="chat")
    if body.project:
        bs_store.update_chat(empty["chat_id"], project=body.project)
    return _view(bs_store.chat(empty["chat_id"]))  # type: ignore[arg-type]


@router.get("/chats/{chat_id}")
async def get_chat(chat_id: str) -> dict[str, Any]:
    """The whole chat: the main chat and every side chat under it, with what each grew from and how it stands."""
    return _view(_root(_mine(chat_id)))


class ChatChange(BaseModel):
    title: str | None = None
    project: str | None = None       # '' unlinks
    lead: str | None = None          # me | pippin
    hidden: bool | None = None       # a side chat: Hide / Show
    bring_to: str | None = None      # a side chat: where its things go ('' where it started)


@router.patch("/chats/{chat_id}")
async def change_chat(chat_id: str, body: ChatChange) -> dict[str, Any]:
    ch = _mine(chat_id)
    root = _root(ch)
    tree = _tree(root["chat_id"])
    if body.title is not None and body.title.strip():
        bs_store.update_chat(chat_id, title=body.title.strip()[:200])
    if body.project is not None:
        if body.project:
            _linkable(body.project)
        bs_store.update_chat(root["chat_id"], project=body.project)
    if body.lead is not None:
        if body.lead not in ("me", "pippin"):
            raise HTTPException(400, "lead is me or pippin")
        for c in tree.values():
            bs_store.update_chat(c["chat_id"], lead=body.lead)
    if body.hidden is not None:
        if not ch.get("parent"):
            raise HTTPException(400, "Only a side chat can be hidden")
        bs_store.update_chat(chat_id, hidden=body.hidden)
    if body.bring_to is not None:
        if not ch.get("parent"):
            raise HTTPException(400, "Only a side chat brings things back")
        if body.bring_to and (body.bring_to not in tree or pip.below(tree, body.bring_to, chat_id)):
            raise HTTPException(400, "Things can only be brought to another chat of this conversation, not into "
                                     "this side chat or one of its own")
        bs_store.update_chat(chat_id, bring_to=body.bring_to)
    return _view(bs_store.chat(root["chat_id"]))  # type: ignore[arg-type]


class Say(BaseModel):
    text: str


@router.post("/chats/{chat_id}/messages")
async def say(chat_id: str, body: Say) -> dict[str, Any]:
    """Write in the main chat or a side chat; Pip answers in the background. Pip names a new chat (and a new side
    chat) after its first message."""
    ch = _mine(chat_id)
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "The message is empty")
    msg = bs_store.add_message(chat_id, bs._uid(), text[:8000])
    named = ""
    if not ch.get("parent") and ch["title"] == pip.NEW_CHAT:
        named = pip.short_name(text) or pip.NEW_CHAT
        bs_store.update_chat(chat_id, title=named)
    elif ch.get("parent") and not ch["title"]:
        bs_store.update_chat(chat_id, title=pip.short_name(text))
    _reply(ch, text)
    return {"msg_id": msg["msg_id"], "named": named}


class Side(BaseModel):
    msg_id: str
    title: str = ""
    first: str = ""         # Pip's first message there (opening a side chat Pip suggested)


@router.post("/chats/{chat_id}/side")
async def side_chat(chat_id: str, body: Side) -> dict[str, Any]:
    """A side chat from a message: its own conversation, where Pip also sees everything above that message."""
    ch = _mine(chat_id)
    m = bs_store.message(body.msg_id)
    if m is None or m["chat_id"] != chat_id or m["pending"]:
        raise HTTPException(404, "No such message here")
    b = bs_store.new_chat(ch["space"], bs._uid(), body.title.strip()[:200], kind="chat")
    bs_store.update_chat(b["chat_id"], parent=chat_id, branch_at=m["msg_id"], lead=ch["lead"])
    bs_store.add_move(chat_id, ch["space"], "branch", {"branch": b["chat_id"], "at": m["msg_id"]})
    w = m.get("widget") or {}
    if w.get("type") == "suggest":        # taken up: the suggestion is done
        bs_store.update_message(m["msg_id"], widget=None)
    if body.first.strip():
        bs_store.add_message(b["chat_id"], pip.PIP, body.first.strip()[:4000])
    return {"chat_id": b["chat_id"], "chat": get_view(b["chat_id"])}


def get_view(chat_id: str) -> dict[str, Any]:
    ch = bs_store.chat(chat_id)
    return _view(_root(ch)) if ch else {}


@router.post("/messages/{msg_id}/not-now")
async def drop_suggestion(msg_id: str) -> dict[str, Any]:
    """Pip's suggested side chat, declined."""
    m = bs_store.message(msg_id)
    if m is None:
        raise HTTPException(404, "No such message")
    _mine(m["chat_id"])
    if (m.get("widget") or {}).get("type") == "suggest":
        bs_store.update_message(msg_id, widget=None)
    return {"ok": True}


@router.get("/chats/{chat_id}/context")
async def context(chat_id: str) -> list[dict[str, Any]]:
    """What Pip sees when it answers here: everything above where a side chat started, then the side chat."""
    _mine(chat_id)
    return [{"msg_id": m["msg_id"], "who": "pip" if m["who"] == pip.PIP else "you", "text": m["text"]}
            for m in bs_store.context(chat_id) if m["kind"] == "text" and not m["pending"] and m["text"]]


# ---------------------------------------------------------------------------- bringing back

@router.post("/chats/{chat_id}/summary")
async def summary(chat_id: str) -> dict[str, Any]:
    """Pip's draft of what to bring back (what is new since the last time), for the person to edit first."""
    ch = _mine(chat_id)
    if not ch.get("parent"):
        raise HTTPException(400, "Only a side chat brings things back")
    fresh = pip.new_since(chat_id)
    fallback = pip.draft(fresh)
    access = bs._access()
    if not access.api_key or not fresh:
        return {"text": fallback}
    at = bs_store.message(ch["branch_at"]) if ch["branch_at"] else None
    prompt = pip.SUMMARY_PROMPT.format(at=pip.plain((at or {}).get("text", ""))[:500],
                                       newer=" (what is new since the last time something was brought back)"
                                       if bs_store.merges(chat_id) else "", talk=pip.talk(fresh))
    try:
        resp = await ag._client(access).chat.completions.create(model=access.model, temperature=0.2, max_tokens=900,
                                                                 messages=[{"role": "user", "content": prompt}])
        text = (resp.choices[0].message.content or "").strip()
    except Exception:
        logger.warning("Pip could not draft a summary of %s", chat_id, exc_info=True)
        text = ""
    return {"text": text or fallback}


class Bring(BaseModel):
    mode: str                       # summary | whole | pick
    text: str = ""                  # summary: the (edited) text
    msg_id: str = ""                # pick: the message


@router.post("/chats/{chat_id}/bring")
async def bring(chat_id: str, body: Bring) -> dict[str, Any]:
    """Bring something back from a side chat to where its things go: a summary, everything new, or one message (which
    joins the card of the messages just brought before it)."""
    ch = _mine(chat_id)
    if not ch.get("parent"):
        raise HTTPException(400, "Only a side chat brings things back")
    if body.mode not in pip.MODES:
        raise HTTPException(400, f"mode is one of {list(pip.MODES)}")
    tree = _tree(_root(ch)["chat_id"])
    into = pip.target(ch, tree)
    uid = bs._uid()
    widget = {"type": "merge", "branch": chat_id, "title": _title(ch), "mode": body.mode, "items": []}
    followup = ""
    if body.mode == "pick":
        msgs = pip.own(chat_id)
        ids = [m["msg_id"] for m in msgs]
        if body.msg_id not in ids:
            raise HTTPException(404, "No such message in this side chat")
        if body.msg_id in _brought(tree):
            raise HTTPException(409, "That message was brought back already")
        last = (pip.own(into["chat_id"]) or [None])[-1]
        lw = (last or {}).get("widget") or {}
        if last is not None and last["kind"] == "merge" and lw.get("branch") == chat_id and lw.get("mode") == "pick":
            card = last
            bs_store.update_message(card["msg_id"], widget={**lw, "items": lw.get("items", []) + [body.msg_id]})
        else:
            card = bs_store.add_message(into["chat_id"], uid, "", kind="merge", widget={**widget, "items": [body.msg_id]})
        prev = pip.last_upto(chat_id, msgs)
        i = ids.index(body.msg_id)
        upto = body.msg_id if i > prev else ids[prev]
        rec = bs_store.add_merge(chat_id, into["chat_id"], upto, "pick", card["msg_id"], [body.msg_id])
    else:
        fresh = pip.new_since(chat_id)
        if not fresh:
            raise HTTPException(400, "Nothing new to bring back")
        before = pip.own(into["chat_id"])
        items = [m["msg_id"] for m in fresh] if body.mode == "whole" else []
        if body.mode == "summary":
            text = body.text.strip()
            if not text:
                raise HTTPException(400, "Write something to bring back")
            card = bs_store.add_message(into["chat_id"], uid, text[:4000], kind="merge", widget=widget)
        else:
            card = bs_store.add_message(into["chat_id"], uid, "", kind="merge", widget={**widget, "items": items})
        # Pip picks the earlier question back up, where one was waiting
        q = pip.last_question(before)
        if before and before[-1]["who"] == pip.PIP and q:
            followup = bs_store.add_message(into["chat_id"], pip.PIP,
                                            f"Noted. Picking up where we were: {q[:1].lower() + q[1:]}")["msg_id"]
        rec = bs_store.add_merge(chat_id, into["chat_id"], fresh[-1]["msg_id"], body.mode, card["msg_id"], items,
                                 followup=followup)
    bs_store.add_move(into["chat_id"], ch["space"], "brought", {"branch": chat_id, "mode": body.mode,
                                                                 "merge": rec["merge_id"]})
    return {"merge_id": rec["merge_id"], "card": card["msg_id"], "into": into["chat_id"], "into_title": _title(into),
            "followup": followup}


def _merge_of(merge_id: str) -> dict[str, Any]:
    r = bs_store.merge(merge_id)
    if r is None:
        raise HTTPException(404, "Nothing to undo")
    _mine(r["branch"])
    return r


@router.post("/merges/{merge_id}/undo")
async def undo_bring(merge_id: str) -> dict[str, Any]:
    """Undo a bring-back: its card (or its message on a card) goes, and the side chat counts it as not brought back."""
    r = _merge_of(merge_id)
    card = bs_store.message(r["card"])
    if card is not None:
        w = card.get("widget") or {}
        left = [x for x in w.get("items") or [] if x not in r["items"]] if r["mode"] == "pick" else []
        if left:
            bs_store.update_message(card["msg_id"], widget={**w, "items": left})
        else:
            bs_store.delete_message(card["msg_id"])
    if r["followup"]:
        bs_store.delete_message(r["followup"])
    bs_store.drop_merge(merge_id)
    return {"ok": True}


def _card(msg_id: str) -> dict[str, Any]:
    m = bs_store.message(msg_id)
    if m is None or m["kind"] != "merge":
        raise HTTPException(404, "No such brought-back card")
    _mine(m["chat_id"])
    return m


@router.post("/cards/{msg_id}/remove")
async def remove_card(msg_id: str) -> dict[str, Any]:
    """Take a brought-back card out again. The side chat is untouched; what it carried counts as not brought back."""
    m = _card(msg_id)
    bs_store.update_message(msg_id, widget={**(m.get("widget") or {}), "removed": True})
    recs = bs_store.merges(card=msg_id)
    for r in recs:
        bs_store.set_merge(r["merge_id"], removed=True)
    return {"ok": True, "into": m["chat_id"], "merges": [r["merge_id"] for r in recs]}


@router.post("/cards/{msg_id}/restore")
async def restore_card(msg_id: str) -> dict[str, Any]:
    """Undo a removal: the card is back where it was, and so are its records."""
    m = _card(msg_id)
    w = {k: v for k, v in (m.get("widget") or {}).items() if k != "removed"}
    bs_store.update_message(msg_id, widget=w)
    for r in bs_store.merges(card=msg_id, active=False):
        bs_store.set_merge(r["merge_id"], removed=False)
    return {"ok": True}
