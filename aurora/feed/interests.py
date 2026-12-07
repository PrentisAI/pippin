"""What the person is into lately, in their own words, and the searches Pip makes from each.

The Sources page keeps a list of interests: each a word, a topic or a few sentences, in any language, which can be
paused, edited or removed.  Pip reads each one into a few short searches (``read``): the words papers and posts would
use, plus a Chinese phrase or two for the Chinese sites.  The person sees those searches and can drop any or add their
own.  The searches of the interests that are not paused are what Pip looks for: arXiv and OpenAlex (the ones without
Chinese), X (through ``brief.interests``), and the accounts read through Agent Reach.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

logger = logging.getLogger(__name__)

MAX_INTERESTS = 20
MAX_TERMS = 8
MAX_TEXT = 600
MAX_TERM = 80

_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")

_PROMPT = """A researcher wrote what they are into lately:

{text}

Turn it into the searches that would find new papers, posts and videos about it: 2 to 4 short search phrases
(2 to 5 words each), in the words paper titles and posts would actually use, most specific first. Then add one or
two Chinese phrases for searching Chinese sites (Bilibili, Xiaohongshu); if the text is already in Chinese, add
English phrases for the others instead. No hashtags, no operators, nothing generic like "research" or "AI" alone.

Answer with JSON only: {{"searches": ["...", "..."]}}"""


def has_cjk(s: str) -> bool:
    return bool(_CJK.search(s))


def _term(s: Any) -> str:
    return " ".join(str(s or "").split()).strip(" .,;:，。；：、")[:MAX_TERM]


def clean(raw: list[Any]) -> list[dict[str, Any]]:
    """The interests as saved: each {id, text, on, terms: [{k, mine}], at, paused_at}; empty ones and repeats dropped."""
    out: list[dict[str, Any]] = []
    now = time.time()
    for x in raw or []:
        if not isinstance(x, dict):
            continue
        text = " ".join(str(x.get("text") or "").split())[:MAX_TEXT]
        if not text:
            continue
        terms: list[dict[str, Any]] = []
        for t in x.get("terms") or []:
            k = _term(t.get("k") if isinstance(t, dict) else t)
            if k and k.lower() not in {y["k"].lower() for y in terms}:
                terms.append({"k": k, "mine": bool(isinstance(t, dict) and t.get("mine"))})
        on = x.get("on", True) is not False
        iid = re.sub(r"[^a-z0-9]", "", str(x.get("id") or "").lower())[:12] or uuid.uuid4().hex[:8]
        if iid in {y["id"] for y in out}:
            iid = uuid.uuid4().hex[:8]
        at = float(x.get("at") or now)
        out.append({"id": iid, "text": text, "on": on, "terms": terms[:MAX_TERMS], "at": at,
                    "paused_at": 0.0 if on else float(x.get("paused_at") or now)})
    return out[:MAX_INTERESTS]


def terms(cfg: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The searches of the interests that are not paused: (without Chinese, with Chinese), each in order, no repeats."""
    plain: list[str] = []
    zh: list[str] = []
    for x in cfg.get("interests") or []:
        if not x.get("on", True):
            continue
        for t in x.get("terms") or []:
            k = t.get("k", "")
            if k:
                (zh if has_cjk(k) else plain).append(k)
    return list(dict.fromkeys(plain)), list(dict.fromkeys(zh))


def lines(cfg: dict[str, Any]) -> list[str]:
    """The interests as the model reads them (``brief.interests``)."""
    on = [x for x in cfg.get("interests") or [] if x.get("on", True)]
    if not on:
        return []
    return ["What they are into lately, in their words:"] + [
        f"- {x['text'][:400]}" + (f" (searches: {', '.join(t['k'] for t in x.get('terms') or [])})" if x.get("terms") else "")
        for x in on[:12]]


def rotate(pool: list[str], n: int, turn: int) -> list[str]:
    """*n* of *pool*, a different few each turn, so every search comes up in time."""
    if n <= 0:
        return []
    if len(pool) <= n:
        return list(pool)
    start = (turn * n) % len(pool)
    return [pool[(start + i) % len(pool)] for i in range(n)]


def _fallback(text: str) -> list[str]:
    """Without a model: the person's own words, cut at commas and "and"."""
    parts = [_term(p) for p in re.split(r"[,;，；、\n]|\band\b|和|以及", text)]
    parts = [p for p in parts if 2 <= len(p) <= 60]
    if not parts:
        parts = [_term(" ".join(text.split()[:6]))] if not has_cjk(text) else [_term(text[:20])]
    return list(dict.fromkeys(parts))[:4]


async def read(user: Any, text: str) -> dict[str, Any]:
    """The searches Pip would make from *text*: {terms: [...], note}.  Without a model, the text's own pieces."""
    from aurora.feed import rank as rk
    from aurora.feed.service import _access_for
    text = " ".join(str(text or "").split())[:MAX_TEXT]
    if not text:
        return {"terms": [], "note": ""}
    access = _access_for(user)
    if getattr(access, "api_key", ""):
        from aurora.brainstorm.agents import _client
        try:
            r = await _client(access).chat.completions.create(
                model=access.model, temperature=0.2, max_tokens=400,
                messages=[{"role": "user", "content": _PROMPT.format(text=text)}])
            data = rk.parse_json(r.choices[0].message.content or "") or {}
            got = [k for k in (_term(x) for x in data.get("searches") or []) if len(k) >= 2]
            if got:
                return {"terms": list(dict.fromkeys(got))[:6], "note": ""}
        except Exception:
            logger.info("interests: the searches could not be worked out", exc_info=True)
    return {"terms": _fallback(text), "note": "No model to read it with, so these are your own words. Change them as you like."}
