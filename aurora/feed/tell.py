"""Tell Pip what you want from the dailies, in your own words: a one-shot change card (``propose``), or a short
conversation that keeps a draft (``talk``, below); either is applied only when the person says so.

"X is too noisy", "more on MLIP benchmarks", "only in the morning" become a short list of changes to what is followed
(``feed`` settings): a topic to look for or drop, a source on or off, when the briefing is written, whether quiet days
are skipped. Nothing is changed here; the console shows the list, the person ticks what they want, and applies it with
``PUT /api/feed/settings`` (and can undo it). With a model the sentence is read by it; without one, by a few rules.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from aurora.feed import rank as rk
from aurora.feed.service import SOURCES

logger = logging.getLogger(__name__)

NAMES = {"arxiv": "arXiv", "hf": "Hugging Face Daily Papers", "x": "X", "scholar": "OpenAlex and Semantic Scholar",
         "social": "Bluesky and Mastodon", "blogs": "Blogs (RSS)", "code": "GitHub", "video": "YouTube",
         "discussions": "Discussions around your projects' papers",
         "forums": "Forums through Agent Reach (Reddit, V2EX, Xiaohongshu)"}
PAPERS = ("arxiv", "hf", "scholar")
NEWS = ("x", "social", "blogs", "code", "video", "discussions", "forums")

# words that name a source
_SOURCE_WORDS = [
    (r"\barxiv\b", "arxiv"), (r"hugging ?face|\bhf\b", "hf"), (r"(^|[^a-z])(x|twitter)([^a-z]|$)|推特", "x"),
    (r"openalex|semantic scholar|scholar", "scholar"), (r"bluesky|mastodon", "social"), (r"\bblogs?\b|\brss\b|博客", "blogs"),
    (r"github|代码", "code"), (r"youtube|videos?|视频", "video"), (r"discussions?|hacker news|讨论", "discussions"),
]
_NEG = re.compile(r"\b(less|fewer|skip|stop|don't|dont|no more|not|without|drop|pause|too noisy|noisy|enough)\b|少|不要|不看|别|停", re.I)

PROMPT = """\
A researcher is telling their assistant what they want from two daily digests (a news daily and a paper daily), \
in their own words. Turn what they said into changes to the settings below. Only these changes exist:

- {{"op": "look", "value": "<a short topic, 2 to 8 words>"}}: look for this topic
- {{"op": "unlook", "value": "<one of the topics below, exactly>"}}: stop looking for it
- {{"op": "on", "value": "<source>"}} / {{"op": "off", "value": "<source>"}}: sources are {sources}
- {{"op": "times", "at": "HH:MM", "at2": "HH:MM or empty"}}: when the briefing is written (at2 empty: once a day)
- {{"op": "skip", "value": true or false}}: skip a day when nothing is worth their time

Each change also has "label": one plain sentence in the researcher's language saying what changes. If they ask for \
something these changes cannot do (weekly digests, leaving a subject out), say so in "note", briefly, and offer the \
nearest change if there is one. Answer with JSON only: {{"changes": [...], "note": ""}}.

They are talking about the {daily}.
Now: topics {topics}; sources on {on}; written at {at}{at2}; quiet days {skip}.

They said: {text}"""


def _label_source(op: str, s: str) -> str:
    return f"{'Follow' if op == 'on' else 'Stop following'} {NAMES.get(s, s)}"


def check(changes: list[Any], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Only changes that exist and would change something, each with a label."""
    topics = [t.lower() for t in cfg.get("topics", []) + cfg.get("keywords", [])]
    on = set(cfg.get("sources", []))
    out: list[dict[str, Any]] = []
    for c in changes:
        if not isinstance(c, dict):
            continue
        op, label = c.get("op"), str(c.get("label") or "").strip()
        if op == "look":
            v = str(c.get("value") or "").strip()[:80]
            if v and v.lower() not in topics:
                out.append({"op": op, "value": v, "label": label or f"Look for: “{v}”"})
        elif op == "unlook":
            v = str(c.get("value") or "").strip()
            if v.lower() in topics:
                out.append({"op": op, "value": v, "label": label or f"Stop looking for “{v}”"})
        elif op in ("on", "off"):
            v = str(c.get("value") or "").strip().lower()
            if v in SOURCES and (v in on) != (op == "on"):
                out.append({"op": op, "value": v, "label": label or _label_source(op, v)})
        elif op == "times":
            at, at2 = str(c.get("at") or "").strip(), str(c.get("at2") or "").strip()
            if re.fullmatch(r"\d{1,2}:\d{2}", at) and (not at2 or re.fullmatch(r"\d{1,2}:\d{2}", at2)):
                d = cfg.get("digest") or {}
                if (at, at2) != (d.get("at"), d.get("at2")):
                    out.append({"op": op, "at": at, "at2": at2, "label": label or (f"Write it at {at} and {at2}" if at2 else f"Write it once a day, at {at}")})
        elif op == "skip":
            v = bool(c.get("value"))
            if v != bool((cfg.get("digest") or {}).get("skip", True)):
                out.append({"op": op, "value": v, "label": label or ("Skip a day when nothing is worth your time" if v else "Write it every day, even on quiet days")})
    seen, unique = set(), []
    for c in out:
        k = (c["op"], str(c.get("value", "")).lower(), c.get("at"), c.get("at2"))
        if k not in seen:
            seen.add(k)
            unique.append(c)
    return unique[:8]


def by_rules(text: str, daily: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """What a few rules make of it, without a model."""
    changes: list[dict[str, Any]] = []
    note = ""
    d = cfg.get("digest") or {}
    topics = cfg.get("topics", []) + cfg.get("keywords", [])
    for clause in [x.strip() for x in re.split(r"[，,;；。]\s*|\.\s+|\band\b", text) if x and x.strip()]:
        low = clause.lower()
        neg = bool(_NEG.search(low))
        hit = [s for pat, s in _SOURCE_WORDS if re.search(pat, low)]
        if re.search(r"week|monday|每周|一周|周一", low):
            note = "The dailies are written every day; a weekly one is not possible yet. Pip can write it once a day instead."
            if d.get("at2"):
                changes.append({"op": "times", "at": d.get("at", "08:30"), "at2": ""})
            continue
        if re.search(r"once a day|only in the morning|morning only|只要早上|每天一次", low):
            changes.append({"op": "times", "at": d.get("at", "08:30"), "at2": ""})
            continue
        if re.search(r"twice|morning and evening|evening too|早晚", low):
            changes.append({"op": "times", "at": d.get("at", "08:30"), "at2": d.get("at2") or "19:00"})
            continue
        if re.search(r"quiet day|nothing (is )?worth|没东西", low):
            changes.append({"op": "skip", "value": not neg})
            continue
        if hit:
            changes += [{"op": "off" if neg else "on", "value": s} for s in hit]
            continue
        topic = re.sub(r"^(please\s+)?(show me\s+|tell me about\s+|i want\s+)?(less|fewer|more|skip|stop showing|no more)\s+((of|on|about)\s+)?", "",
                       clause, flags=re.I)
        topic = re.sub(r"^(少看|多看|不要看|不看|别给我看|重点看|多关注|少点|多点|我想看|想看)", "", topic).strip(" .!?")
        if not topic:
            continue
        if neg:
            match = next((t for t in topics if t.lower() in topic.lower() or topic.lower() in t.lower()), None)
            if match:
                changes.append({"op": "unlook", "value": match})
            else:
                note = (f"Pip cannot leave “{topic}” out yet. Mark such items Not for me and similar ones rank lower.")
        else:
            changes.append({"op": "look", "value": topic[:80]})
    return {"changes": check(changes, cfg), "note": note}


async def propose(user: Any, cfg: dict[str, Any], text: str, daily: str) -> dict[str, Any]:
    """The change card for what they said: {changes: [{op, value|at/at2, label}], note}."""
    from aurora.feed.service import _access_for
    access = _access_for(user)
    if not getattr(access, "api_key", ""):
        return by_rules(text, daily, cfg)
    from aurora.brainstorm.agents import _client
    d = cfg.get("digest") or {}
    prompt = PROMPT.format(
        sources=", ".join(f"{s} ({NAMES[s]})" for s in SOURCES), daily="news daily" if daily == "news" else "paper daily",
        topics=cfg.get("topics", []) + cfg.get("keywords", []) or "none", on=cfg.get("sources", []),
        at=d.get("at", ""), at2=f" and {d['at2']}" if d.get("at2") else " only", skip="skipped" if d.get("skip", True) else "written anyway",
        text=text)
    try:
        r = await _client(access).chat.completions.create(
            model=access.model, messages=[{"role": "user", "content": prompt}], max_tokens=800, temperature=0.2)
        data = rk.parse_json(r.choices[0].message.content or "")
    except Exception:
        logger.warning("tell: the model call failed; using the rules", exc_info=True)
        return by_rules(text, daily, cfg)
    if not isinstance(data, dict):
        return by_rules(text, daily, cfg)
    return {"changes": check(data.get("changes") or [], cfg), "note": str(data.get("note") or "").strip()[:400]}


# ---------------------------------------------------------------------------- talking it over

# The same, as a short conversation: Pip asks what it needs to know, offers a few quick replies, and keeps a draft of
# the changes that updates every turn. Nothing changes until the person applies the draft (PUT /api/feed/settings).
# The console keeps the conversation, per daily, and sends it each turn with the draft (a change may be unticked:
# "on" false).

TALK_PROMPT = """\
You are Pip, a research assistant, talking with a researcher about what they want from their {daily}. You keep a \
draft of changes to its settings; nothing changes until they apply it. Only these changes exist:

- {{"op": "look", "value": "<a short topic, 2 to 8 words>"}}: look for this topic
- {{"op": "unlook", "value": "<one of the topics below, exactly>"}}: stop looking for it
- {{"op": "on", "value": "<source>"}} / {{"op": "off", "value": "<source>"}}: sources are {sources}
- {{"op": "times", "at": "HH:MM", "at2": "HH:MM or empty"}}: when the briefing is written (at2 empty: once a day)
- {{"op": "skip", "value": true or false}}: skip a day when nothing is worth their time

Each change has "label" (one plain sentence in their language saying what changes) and "on" (false when they \
unticked it: keep it unticked unless they ask for it again).

Now: topics {topics}; sources on {on}; written at {at}{at2}; quiet days {skip}.

How to answer:
- Do not settle everything in one go. When what they want is open (which sources, how broad a topic, how often), \
ask ONE short question and offer 2 or 3 quick replies they can click (each under 8 words).
- Update the draft every turn: the whole draft, with what they just said taken in.
- When they ask for something these changes cannot do (a weekly digest, one account on its own schedule, leaving a \
subject out), say so plainly in the reply and offer the nearest change if there is one. Never invent a change.
- When the draft looks right, say so in a sentence and that nothing changes until they apply it; no quick replies then.
- Reply in their language, in at most three sentences.

Answer with JSON only: {{"reply": "...", "chips": ["..."], "draft": [...]}}

The draft so far: {draft}

The conversation (oldest first):
{conversation}"""

_DONE = re.compile(r"^(that'?s (all|it)|done|apply( it)?|leave it( as it is)?|no,? thanks?|nothing else|ok(ay)?|就这样|没了|好的?|可以了|应用)[.!。]?$", re.I)


def _key(c: dict[str, Any]) -> tuple[Any, ...]:
    return (c.get("op"), str(c.get("value", "")).lower(), c.get("at"), c.get("at2"))


def _with_on(raw: list[Any], checked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checked draft, each change ticked unless it came in unticked."""
    off = {_key(c) for c in raw if isinstance(c, dict) and c.get("on") is False}
    return [{**c, "on": _key(c) not in off} for c in checked]


def _merge(draft: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The draft with new changes in: one change per setting (a newer time replaces an older one)."""
    def slot(c: dict[str, Any]) -> tuple[Any, ...]:
        return (c["op"],) if c["op"] in ("times", "skip") else ("src", str(c.get("value", "")).lower()) \
            if c["op"] in ("on", "off") else ("topic", str(c.get("value", "")).lower())
    out = {slot(c): c for c in draft}
    for c in new:
        out[slot(c)] = {**c, "on": True}
    return list(out.values())


def _clean_msgs(msgs: list[Any]) -> list[dict[str, str]]:
    out = []
    for m in msgs[-12:]:
        if isinstance(m, dict) and str(m.get("text") or "").strip():
            out.append({"who": "pip" if m.get("who") == "pip" else "me", "text": str(m["text"]).strip()[:600]})
    return out


EXAMPLES = {"news": ["Only in the morning", "Less from Bluesky and Mastodon", "Skip quiet days"],
            "papers": ["More on benchmarks of ML potentials", "Turn off Hugging Face", "Morning and evening"]}


def talk_by_rules(msgs: list[dict[str, str]], draft: list[dict[str, Any]], daily: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """A turn without a model: what a few rules make of the last thing said, added to the draft."""
    said = next((m["text"] for m in reversed(msgs) if m["who"] == "me"), "")
    first = sum(1 for m in msgs if m["who"] == "me") == 1
    live = [c for c in draft if c.get("on", True)]
    if _DONE.match(said.strip()):
        reply = ("Then apply it when it looks right. Nothing changes until you do." if live
                 else "Nothing to change, then. Say what you want any time.")
        return {"reply": reply, "chips": [], "draft": draft}
    r = by_rules(said, daily, cfg)
    new = _merge(draft, r["changes"])
    parts = []
    if r["note"]:
        parts.append(r["note"])
    if r["changes"]:
        parts.append("My first go at it is in the draft below." if first else "I’ve put that in the draft.")
    elif not r["note"]:
        parts.append("I couldn’t turn that into a change I can make here. I can look for a topic or stop looking for "
                     "one, turn a source on or off, change when it is written, or skip quiet days.")
    chips: list[str] = []
    if r["note"] and "weekly" in r["note"]:
        chips = ["Once a day, then", "Leave it as it is"]
    elif any(c.get("on", True) for c in new):
        parts.append("Anything else, or apply it?")
        chips = ["That’s all"]
    else:
        chips = EXAMPLES["papers" if daily == "papers" else "news"]
    return {"reply": " ".join(parts), "chips": chips, "draft": new}


async def talk(user: Any, cfg: dict[str, Any], daily: str, msgs: list[Any], draft: list[Any]) -> dict[str, Any]:
    """One turn: {reply, chips, draft}. The draft holds only changes that exist and would change something."""
    from aurora.feed.service import _access_for
    convo = _clean_msgs(msgs)
    current = _with_on(draft, check(draft, cfg)) if isinstance(draft, list) else []
    if not convo or convo[-1]["who"] != "me":
        raise ValueError("Say something to Pip first")
    access = _access_for(user)
    if not getattr(access, "api_key", ""):
        return talk_by_rules(convo, current, daily, cfg)
    from aurora.brainstorm.agents import _client
    d = cfg.get("digest") or {}
    prompt = TALK_PROMPT.format(
        sources=", ".join(f"{s} ({NAMES[s]})" for s in SOURCES), daily="news daily" if daily == "news" else "paper daily",
        topics=cfg.get("topics", []) + cfg.get("keywords", []) or "none", on=cfg.get("sources", []),
        at=d.get("at", ""), at2=f" and {d['at2']}" if d.get("at2") else " only", skip="skipped" if d.get("skip", True) else "written anyway",
        draft=json.dumps(current, ensure_ascii=False) if current else "empty",
        conversation="\n".join(f"{'Pip' if m['who'] == 'pip' else 'Researcher'}: {m['text']}" for m in convo))
    try:
        r = await _client(access).chat.completions.create(
            model=access.model, messages=[{"role": "user", "content": prompt}], max_tokens=900, temperature=0.3)
        data = rk.parse_json(r.choices[0].message.content or "")
    except Exception:
        logger.warning("tell: the model call failed; using the rules", exc_info=True)
        return talk_by_rules(convo, current, daily, cfg)
    if not isinstance(data, dict) or not str(data.get("reply") or "").strip():
        return talk_by_rules(convo, current, daily, cfg)
    raw = data.get("draft") if isinstance(data.get("draft"), list) else current
    chips = [str(c).strip()[:60] for c in (data.get("chips") or []) if str(c).strip()][:3]
    return {"reply": str(data["reply"]).strip()[:700], "chips": chips, "draft": _with_on(raw, check(raw, cfg))}
