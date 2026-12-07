"""Chat with Pip: a normal conversation that can branch out into side chats and bring back what helped.

Underneath it is gitchat, on the brainstorm's conversations (``store.py``): a **side chat** is a conversation with a
``parent`` and the message it started from (``branch_at``); **bringing back** is a merge, kept as a record in
``bs_merges`` (where it went, how far into the side chat it reaches, how: a summary, everything, or one message at a
time) together with a card in the target conversation. Nothing is lost: a card can be removed and put back, a side
chat hidden and shown again. On the surface there are no git words: Side chat, Bring back, Remove, Undo, Hide.

Pip sees exactly what the person sees above the side chat (the conversation it grew from, across every level) and the
side chat itself (``bs_store.context``).
"""

from __future__ import annotations

import re
from typing import Any

from aurora.brainstorm.store import bs_store

PIP = "Pip"
NEW_CHAT = "New chat"
MODES = ("summary", "whole", "pick")

SYSTEM = """\
You are Pip, the research assistant in Pippin, talking with a researcher in an ordinary chat.

{lead}

How to answer:
- Briefly: 2 to 5 sentences of plain prose, specific to what they said. No headings, no lists unless asked.
- Speak in the researcher's language.
- Cite papers only from searches you ran or the project's literature, by their key in square brackets. Never invent one.
- {where}
- The conversation may contain side chats: a side chat continues from a message of the main chat (or of another side \
chat), and you see everything above the point it started from. What the researcher brought back from a side chat \
shows as "(Brought back from the side chat …)"."""

LEAD_YOU = ("The researcher leads. Ask one sharp question at a time and challenge what they take for granted; do not "
            "run ahead with your own plan.")
LEAD_PIP = ("You lead. Push the idea ahead: say what follows from it and propose the next concrete step. When a "
            "tangent is worth following without losing the main thread, end with one line of the form\n"
            "SIDE CHAT: <a short title, under 8 words> | <the first question to ask there>")

SUMMARY_PROMPT = """\
A researcher stepped aside from a conversation into a side chat. Write what to bring back into the conversation it \
came from: 1 to 3 sentences, the conclusion or what is still open, in the researcher's language, concrete, without \
preamble ("In the side chat…"). The researcher will edit it before adding it.

The side chat started from: {at}

The side chat{newer}:
{talk}"""

_SUGGEST = re.compile(r"\n?\s*SIDE CHAT:\s*(.+?)\s*\|\s*(.+?)\s*$", re.S)


def system_prompt(chat: dict[str, Any], project: dict[str, Any]) -> str:
    where = (f"The chat is linked to the project “{project.get('name', '')}”; use its runs and literature when they "
             "bear on the question." if project else "The chat is not linked to a project.")
    return SYSTEM.format(lead=LEAD_PIP if chat.get("lead") == "pippin" else LEAD_YOU, where=where)


def take_suggestion(text: str) -> tuple[str, dict[str, str] | None]:
    """Pip's answer without its suggested side chat line, and the suggestion (title, first question)."""
    m = _SUGGEST.search(text or "")
    if not m:
        return text, None
    title, ask = m.group(1).strip().strip("“”\"'"), m.group(2).strip()
    return text[:m.start()].rstrip(), {"title": title[:80], "next": ask[:400]}


def plain(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", text or "").split())


def short_name(text: str) -> str:
    """What Pip calls a chat after its first message: the message itself when short, else its first words."""
    whole = re.sub(r"[.!]+$", "", re.sub(r"^side question:\s*", "", plain(text), flags=re.I)).strip()
    if len(whole) <= 48:
        return whole[:1].upper() + whole[1:]
    w = re.sub(r"^(side question:|what if|maybe|i think|i wonder( if| whether)?|could|why does|why do|why)\s+", "",
               plain(text), flags=re.I)
    words = re.sub(r"[?.!,;:]+$", "", w).split()[:7]
    stop = re.compile(r"^(than|the|a|an|of|to|and|or|with|for|in|on|at|is|are|be|just|more|like|that|which|what|who|how|when|where|not)$", re.I)
    while len(words) > 2 and stop.match(words[-1]):
        words.pop()
    out = re.sub(r"[,;:]$", "", " ".join(words))
    return out[:1].upper() + out[1:]


def last_question(msgs: list[dict[str, Any]]) -> str | None:
    """The question Pip asked last, to pick it back up after something was brought back."""
    p = next((m for m in reversed(msgs) if m["who"] == PIP and m["kind"] == "text" and m["text"]), None)
    if p is None:
        return None
    qs = re.findall(r"[^.?!]*\?", plain(p["text"]))
    if not qs:
        return None
    q = qs[-1].strip()
    while (k := q.find(": ")) > -1 and k < 32:
        q = q[k + 2:]
    return q[:1].upper() + q[1:]


def draft(msgs: list[dict[str, Any]]) -> str:
    """A summary without a model: Pip's last statement, or what was asked and is still open."""
    you = next((m for m in msgs if m["who"] not in (PIP, "system") and m["kind"] == "text"), None)
    p = next((m for m in reversed(msgs) if m["who"] == PIP and m["kind"] == "text" and m["text"]), None)
    if p is not None and not plain(p["text"]).endswith("?"):
        first = re.match(r"[^.!?]*[.!]", plain(p["text"]))
        return (first.group(0) if first else plain(p["text"])).strip()
    ask = re.sub(r"^side question:\s*", "", plain(you["text"]) if you else "", flags=re.I)
    if re.match(r"^[A-Z][a-z]", ask):
        ask = ask[:1].lower() + ask[1:]
    return f"Still open from the side: {ask}" if ask else ""


def talk(msgs: list[dict[str, Any]]) -> str:
    return "\n".join(f"{'Pip' if m['who'] == PIP else 'Researcher'}: {plain(m['text'])}"
                     for m in msgs if m["kind"] == "text" and m["text"])[-12000:]


# ---------------------------------------------------------------------------- where a side chat stands

def own(chat_id: str) -> list[dict[str, Any]]:
    """A chat's conversation: what was said and brought back (not system lines, not answers still being written)."""
    return [m for m in bs_store.shown(chat_id) if m["kind"] in ("text", "merge") and not m["pending"]]


def last_upto(chat_id: str, msgs: list[dict[str, Any]] | None = None) -> int:
    msgs = own(chat_id) if msgs is None else msgs
    ids = [m["msg_id"] for m in msgs]
    k = -1
    for r in bs_store.merges(chat_id):
        if r["upto"] in ids:
            k = max(k, ids.index(r["upto"]))
    return k


def new_since(chat_id: str) -> list[dict[str, Any]]:
    msgs = own(chat_id)
    return msgs[last_upto(chat_id, msgs) + 1:]


def status(ch: dict[str, Any]) -> dict[str, Any]:
    """How a side chat stands, in plain words: "3 messages", "brought back ✓", "brought back · 2 more since"."""
    msgs = own(ch["chat_id"])
    fresh = msgs[last_upto(ch["chat_id"], msgs) + 1:]
    merged = bool(bs_store.merges(ch["chat_id"]))
    n = len(msgs)
    if ch.get("hidden"):
        word = "hidden"
    elif not n:
        word = "empty"
    elif not merged:
        word = f"{n} message{'s' if n != 1 else ''}"
    else:
        word = f"brought back · {len(fresh)} more since" if fresh else "brought back ✓"
    return {"word": word, "messages": n, "new": len(fresh), "brought": merged, "done": merged and not fresh}


def below(tree: dict[str, dict[str, Any]], chat_id: str, under: str) -> bool:
    """Whether ``chat_id`` is ``under`` or one of its side chats (at any depth)."""
    x = tree.get(chat_id)
    while x is not None:
        if x["chat_id"] == under:
            return True
        x = tree.get(x.get("parent") or "")
    return False


def target(ch: dict[str, Any], tree: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Where a side chat's things go: the chat chosen for it, else the one it started from (else the main chat)."""
    chosen = tree.get(ch.get("bring_to") or "")
    if chosen is not None and not chosen.get("hidden") and not below(tree, chosen["chat_id"], ch["chat_id"]):
        return chosen
    par = tree.get(ch.get("parent") or "")
    if par is not None and not par.get("hidden"):
        return par
    return next(x for x in tree.values() if not x.get("parent"))
