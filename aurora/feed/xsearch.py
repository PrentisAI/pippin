"""Searching X as a researcher would: start somewhere, look at what came up, decide where to look next.

Each time the browser extension reads X (every hour, or when asked) is a round.  It starts with the person's own
pages (their timeline, lists) and a few searches worked out from what they care about (``brief.x_searches``).
Whenever the extension has read everything it was given, it reports what each page brought (the papers named, who
posted them) and asks for more: a model looks at the searches so far and what each found, and proposes the next
ones (narrow a productive search, follow a researcher who keeps posting relevant papers, try a term the results
brought up, drop what found nothing), or says the round is done.  ``x_max_searches`` (12 by default) caps the
searches of a round, and a round ends after half an hour whatever happens.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from aurora.feed import brief
from aurora.feed.brief import _searches_in
from aurora.feed import rank as rk

logger = logging.getLogger(__name__)

ROUND_MINUTES = 30
NEXT_AT_ONCE = 3

_PLAN_PROMPT = """You are searching X (Twitter) for a researcher, to find what they would want to read: posts sharing
NEW research papers, blog posts and write-ups (a lab's or researcher's blog, a Substack, a technical post), and
researchers' own threads explaining an idea or a result. You have run some searches; decide what to search next.

What they work on and care about:
{interests}

Searches so far and what each found (papers and blog posts named in the posts; "new" = not seen before):
{done}

You may run {left} more searches in this round. Propose at most {at_once} next searches, each likely to find
relevant things the searches so far did not: narrow or vary a search that found good ones, follow a researcher who
keeps posting relevant work or writes good threads (from:handle), try a term or method the results brought up, look
for blog posts and write-ups on a topic ((url:substack.com OR url:github.io OR "blog post") with min_faves:N), or cover
an interest no search has touched yet. Drop directions that found nothing relevant. If more searching is unlikely to
find anything worth it, propose none.

Use only X's operators: "quoted phrase", OR, parentheses, url:, from:, filter:follows, min_faves:N,
-filter:replies, lang:en. Under 150 characters each. Do not repeat a search already run.

Answer with JSON only: {{"searches": [{{"q": "...", "why": "a few words"}}], "done": true|false}}"""


def _state(user_id: str) -> dict[str, Any]:
    from aurora.auth.store import auth_store
    return auth_store.get_pref(user_id, "feed_x_round") or {}


def _save(user_id: str, st: dict[str, Any]) -> None:
    from aurora.auth.store import auth_store
    auth_store.set_pref(user_id, "feed_x_round", st)


def _search_page(q: str, why: str = "") -> dict[str, Any]:
    return {"url": brief.x_search_url(q), "platform": "x", "scrolls": 4, "search": q, "why": why}


def budget(cfg: dict[str, Any]) -> int:
    try:
        return max(1, min(40, int(cfg.get("x_max_searches") or 12)))
    except (TypeError, ValueError):
        return 12


async def start(user: Any, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """A new round: the person's pages, then the first searches."""
    pages = []
    reads_pages = ((cfg.get("accounts") or {}).get("x") or {}).get("feed", True)
    for u in cfg["x_pages"] if reads_pages else []:
        home = re.match(r"https://(www\.)?x\.com/home/?$", u) is not None
        pages.append({"url": u, "platform": "x", "scrolls": 5, **({"tab": "Following|正在关注|關注中|フォロー中"} if home else {})})
    first: list[dict[str, str]] = []
    if cfg.get("x_search", True):
        first = (await brief.x_searches(user, cfg))[:budget(cfg)]
        pages += [_search_page(s["q"], s.get("why", "")) for s in first]
    _save(user.user_id, {"id": uuid.uuid4().hex[:8], "at": time.time(), "budget": budget(cfg),
                         "asked": [s["q"] for s in first], "done": [], "finished": False})
    return pages


def record(user_id: str, page: str, search: str, result: dict[str, Any], error: str = "") -> None:
    """What one page brought, kept for deciding the next searches."""
    st = _state(user_id)
    if not st:
        return
    st.setdefault("done", []).append({
        "q": search, "page": "" if search else page, "posts": int(result.get("posts_read") or 0),
        "papers": [{"title": p["title"][:140], "new": p.get("new", False), "who": p.get("who", [])[:3],
                    "kind": p.get("kind", "paper"), "site": p.get("site", "")}
                   for p in result.get("named") or []][:12],
        "handles": sorted(set(result.get("handles") or []))[:12], "error": error[:200]})
    _save(user_id, st)


def _done_text(st: dict[str, Any]) -> str:
    lines = []
    for d in st.get("done") or []:
        head = f'search: {d["q"]}' if d["q"] else f'page: {d["page"]}'
        if d.get("error"):
            lines.append(f"- {head} → could not be read ({d['error']})")
            continue
        papers = "; ".join(f'{"blog " + p["site"] + ": " if p.get("kind") == "blog" else ""}{p["title"]}'
                           f'{" (new)" if p["new"] else ""} [by {", ".join(p["who"])}]' for p in d["papers"])
        blogs = sum(1 for p in d["papers"] if p.get("kind") == "blog")
        lines.append(f"- {head} → {d['posts']} posts, {len(d['papers']) - blogs} papers, {blogs} blog posts"
                     + (f": {papers}" if papers else "")
                     + (f"\n  posted by: {', '.join('@' + h for h in d['handles'])}" if d.get("handles") else ""))
    return "\n".join(lines) or "(none yet)"


async def next_pages(user: Any, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """The extension read everything it had: the next searches, or [] when the round is done."""
    st = _state(user.user_id)
    if not st or st.get("finished") or not cfg.get("x_search", True):
        return []
    left = st.get("budget", budget(cfg)) - len(st.get("asked") or [])
    if left <= 0 or time.time() - st.get("at", 0) > ROUND_MINUTES * 60:
        st["finished"] = True
        _save(user.user_id, st)
        return []
    from aurora.feed.service import _access_for
    access = _access_for(user)
    if not getattr(access, "api_key", ""):
        st["finished"] = True
        _save(user.user_id, st)
        return []
    from aurora.brainstorm.agents import _client
    prompt = _PLAN_PROMPT.format(interests=brief.interests(user, cfg), done=_done_text(st), left=left,
                                 at_once=min(NEXT_AT_ONCE, left))
    try:
        r = await _client(access).chat.completions.create(
            model=access.model, temperature=0.3, max_tokens=1600, messages=[{"role": "user", "content": prompt}])
        data = rk.parse_json(r.choices[0].message.content or "") or _searches_in(r.choices[0].message.content or "")
    except Exception:
        logger.info("X search: the next searches could not be worked out", exc_info=True)
        data = {}
    asked = set(st.get("asked") or [])
    nxt = []
    for x in data.get("searches") or []:
        q = " ".join(str(x.get("q") or "").split())
        if 3 < len(q) <= 180 and q not in asked and not re.search(r"https?://", q):
            nxt.append({"q": q, "why": " ".join(str(x.get("why") or "").split())[:80]})
            asked.add(q)
        if len(nxt) >= min(NEXT_AT_ONCE, left):
            break
    st["asked"] = list(st.get("asked") or []) + [x["q"] for x in nxt]
    if not nxt:
        st["finished"] = True
    st.setdefault("why", {}).update({x["q"]: x["why"] for x in nxt})
    _save(user.user_id, st)
    return [_search_page(x["q"], x["why"]) for x in nxt]


def last_round(user_id: str) -> dict[str, Any]:
    """The last round, for the console: when, and each search with what it found."""
    st = _state(user_id)
    if not st:
        return {}
    return {"at": st.get("at", 0), "finished": st.get("finished", False), "budget": st.get("budget", 12),
            "searches": [{"q": d["q"], "url": brief.x_search_url(d["q"]), "why": (st.get("why") or {}).get(d["q"], ""),
                          "posts": d["posts"], "papers": len(d["papers"]), "new": sum(1 for p in d["papers"] if p["new"]),
                          "error": d.get("error", "")}
                         for d in st.get("done") or [] if d["q"]]}
