"""Gathering a person's feed, ranking it against their projects, and the daily digest.

:func:`refresh` asks every source the person follows (in their name, with their key for the
model), keeps the new items, gathers the discussions around their projects' papers and ranks
what is new.  :func:`loop` does this every few hours for everyone who uses the feed, and sends
each person's digest at the time they chose.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import Any

from pippin.feed import interests
from pippin.feed import rank as rk
from pippin.feed.sources import SourceError, Sources, article_links, clip, first_line, paper_ids_in, sources
from pippin.feed.store import feed_store
from pippin.literature.records import Paper, family_name, fold

logger = logging.getLogger(__name__)

EVERY_HOURS = 3                  # how often each person's sources are asked
SHOW_DAYS = 3                    # the feed shows what came in over the last days
KEEP_DAYS = 30                   # items nobody saved are forgotten after this
OLD_DAYS = 14                    # older than this when first seen: only on the person's page, not in the feed
RANK_CALLS_PER_DAY = 12          # model calls for ranking, per person
BATCH = 15                       # items per ranking call
DISCUSSIONS_PER_REFRESH = 5

DEFAULTS: dict[str, Any] = {
    "topics": [],                 # arXiv categories
    "keywords": [],               # searched in arXiv and OpenAlex
    "from_objectives": True,      # topics from my projects' objectives
    "hf": True,                   # HF Daily Papers
    "discussions": True,          # discussions around papers in my projects
    "rss": [],                    # [{url, title, state, last_ok, error}]
    # where new things come from: arxiv, hf, x (the core); scholar (OpenAlex, Semantic Scholar), social (Bluesky,
    # Mastodon), blogs, code (GitHub), video (YouTube), discussions (around your projects' papers)
    "sources": ["arxiv", "hf", "x"],
    "x_pages": ["https://x.com/home"],   # X pages the browser extension reads as you (timeline, lists, people)
    "x_search": True,             # and searches on X that Pippin works out from what you care about
    "x_max_searches": 12,         # searches on X at most each time it is read (Pippin decides the next from the results)
    # forums, read through Agent Reach when it is installed: [{channel: reddit|v2ex|xiaohongshu, what: search|
    # subreddit|node|hot, value}]
    "reach": [],
    # what you are into lately, in your own words, each with the searches Pip made from it (pippin.feed.interests)
    "interests": [],
    # your accounts read through Agent Reach, and what Pip reads on each: {bilibili: {on, search, hot}, ...}; and
    # on X (read by the browser extension) whether it reads your pages: {x: {feed}}
    "accounts": {},
    "digest": {"to": "console", "at": "08:30", "at2": "20:30", "top": 5, "skip": True, "chat": True, "lang": "en",
               "model": ""},       # empty: brief.MODEL
}
SOURCES = ("arxiv", "hf", "x", "scholar", "social", "blogs", "code", "video", "discussions", "forums")
X_EVERY_MIN = 60                 # the extension reads the X pages at most this often
ARXIV_DAILY = 300                # newest submissions read per category and refresh
# Agent Reach (pippin.feed.reach)
REACH_FOLLOWS = {"reddit": ("search", "subreddit"), "v2ex": ("hot", "node"), "xiaohongshu": ("search",)}
REACH_X_SEARCHES = 3             # X searches through Agent Reach, when the browser extension has not read X lately
REACH_X_AFTER_MIN = 2 * X_EVERY_MIN
TRANSCRIPTS_PER_REFRESH = 3      # picked videos and episodes whose words are fetched each refresh
# the accounts on the Sources page that Pip reads through Agent Reach, and what it can read on each (Agent Reach
# 1.6.1 searches these sites; it has no command for a home feed or the people you follow there)
ACCOUNT_READS = {"x": ("feed", "search"), "bilibili": ("search", "hot"), "xiaohongshu": ("search",),
                 "youtube": ("search",), "reddit": ("search",)}
ACCOUNT_OFF = {"hot"}            # reads that start switched off
ZH_SITES = ("bilibili", "xiaohongshu")
SEARCHES_PER_SITE = 2            # interest searches per account and refresh (a different few each time)
ROUND_ROWS = 40                  # what one refresh did, kept for the Sources page ("What Pip did lately")


_running: dict[str, asyncio.Task] = {}


# ---------------------------------------------------------------------------- settings

def settings(user_id: str) -> dict[str, Any]:
    from pippin.auth.store import auth_store
    saved = auth_store.get_pref(user_id, "feed") or {}
    out = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    out["digest"] = {**DEFAULTS["digest"], **(saved.get("digest") or {})}
    return out


def account(cfg: dict[str, Any], site: str) -> dict[str, Any]:
    """One account's settings: {on, <read>: bool...}.  X is on when it is a source; the others once connected."""
    saved = (cfg.get("accounts") or {}).get(site) or {}
    on = "x" in (cfg.get("sources") or []) if site == "x" else bool(saved.get("on"))
    reads = {r: bool(saved.get(r, r not in ACCOUNT_OFF)) for r in ACCOUNT_READS.get(site, ())}
    if site == "x":
        reads["search"] = bool(cfg.get("x_search", True))
    return {"on": on, **reads}


def save_settings(user_id: str, value: dict[str, Any]) -> dict[str, Any]:
    from pippin.auth.store import auth_store
    auth_store.set_pref(user_id, "feed", value)
    return settings(user_id)


def status(user_id: str) -> dict[str, Any]:
    from pippin.auth.store import auth_store
    return auth_store.get_pref(user_id, "feed_status") or {}


def _set_status(user_id: str, **fields: Any) -> None:
    from pippin.auth.store import auth_store
    auth_store.set_pref(user_id, "feed_status", {**status(user_id), **fields})


def x_key(user_id: str) -> str:
    from pippin.auth.secrets import get_key
    return get_key(user_id, "x") or ""


def running(user_id: str) -> bool:
    t = _running.get(user_id)
    return t is not None and not t.done()


# ---------------------------------------------------------------------------- projects

def _scripted_demo(camp: Any) -> bool:
    try:
        from pippin.api.routes.setup import DEMO_OBJECTIVE
    except ImportError:
        return False
    return (camp.objective or "").strip() == DEMO_OBJECTIVE.strip()


def project_profiles(user: Any) -> list[dict[str, Any]]:
    """The projects a person can see, each described by its objective, papers and findings."""
    from pippin.api.routes.campaigns import _ensure_campaign, _report_path, _run_findings, store
    from pippin.auth.guard import visible
    from pippin.literature.library import library
    from pippin.examples import is_example
    out = []
    for cid in visible(user, [r["campaign_id"] for r in store.list_campaigns()]):
        try:
            camp = _ensure_campaign(cid)
        except Exception:
            continue
        if is_example(cid) or _scripted_demo(camp):     # not what the person works on
            continue
        parts = [f"Objective: {camp.objective or camp.name}"]
        titles = []
        for it in library.items(cid)[-15:]:
            entry = library.paper(it["paper_id"])
            if entry:
                titles.append(entry["paper"].title)
        if titles:
            parts.append("Papers in its literature: " + "; ".join(titles))
        runs = sorted(camp.experiments.values(), key=lambda r: r.started_at)[-2:]
        for r in runs:
            lines = _run_findings(r.campaign_dir)[:6]
            if lines:
                parts.append(f"Run {r.run_id} ({r.task_name}) found:\n" + "\n".join(lines))
            elif _report_path(r):
                parts.append(f"Run {r.run_id} ({r.task_name}) has a report.")
        out.append({"campaign_id": cid, "name": camp.name, "objective": camp.objective, "text": "\n".join(parts),
                    "papers": titles})
    return out


def _access_for(user: Any) -> Any:
    from pippin.api.routes.brainstorm import _access
    from pippin.auth.guard import CURRENT
    token = CURRENT.set(user)
    try:
        return _access()
    finally:
        CURRENT.reset(token)


# ---------------------------------------------------------------------------- refresh

def is_old(it: dict[str, Any]) -> bool:
    """Published long before it was first seen (an old post of someone just followed)."""
    when = it.get("published_at") or 0
    return bool(when) and when < (it.get("fetched_at") or time.time()) - OLD_DAYS * 86400


def same_author(a: str, b: str) -> bool:
    """The same person by name: the same family name and the same given names ("Maya Okafor", "M. Okafor", "Maya
    J. Okafor"; not "Chidi Okafor", and not "Yulin Su" for "Yu Su"). An initial only stands for a name it begins."""
    if not a or not b or family_name(a) != family_name(b):
        return False

    def given(name: str) -> list[str]:
        g = name.split(",", 1)[1] if "," in name else " ".join(name.split()[:-1])
        return [w for w in fold(g.replace(".", " ").replace("-", " ")).split() if w]
    ga, gb = given(a), given(b)
    if not ga or not gb:
        return False
    full_a, full_b = [w for w in ga if len(w) > 1], [w for w in gb if len(w) > 1]
    if full_a and full_b:                     # both spelled out: the first given names agree
        return full_a[0] == full_b[0]
    return ga[0][0] == gb[0][0]               # one is an initial: it must begin the other


def _mark_people(item: dict[str, Any], people: list[dict[str, Any]]) -> dict[str, Any]:
    """Tie an item to the followed people among its authors."""
    names = [n for n, _ in item.get("people") or []]
    pids = set(item.get("person_ids") or [])
    marked = []
    for n, pid in item.get("people") or []:
        match = next((p for p in people if same_author(p["name"], n)), None) if not pid else None
        if match and (item["kind"] != "paper" or match["wants"].get("papers", True)):
            pid = match["person_id"]
            pids.add(pid)
        marked.append([n, pid])
    item["people"] = marked
    item["person_ids"] = sorted(pids)
    if item["kind"] == "paper" and pids and names:
        first = next((p for p in people if p["person_id"] in pids), None)
        if first and not item.get("extra"):
            item["extra"] = f"{first['name']} is an author"
    return item


def _source_of(kind: str) -> str:
    """Which switch in ``sources`` an identity of a followed person belongs to."""
    return {"openalex": "scholar", "s2": "scholar", "bluesky": "social", "mastodon": "social", "x": "x",
            "arxiv": "arxiv", "github": "code", "youtube": "video", "blog": "blogs"}.get(kind, kind)


async def _gather(user_id: str, src: Sources, cfg: dict[str, Any], derived: dict[str, list[str]],
                  people: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, str]]:
    """Ask every source; (items, counts per source, problems per source)."""
    jobs: list[tuple[str, Any, dict[str, Any]]] = []      # (source key, coroutine, what to tie the items to)
    on = set(cfg.get("sources") or [])
    cats = list(dict.fromkeys(cfg["topics"] or derived.get("categories", [])))
    kws = list(dict.fromkeys([*interests.terms(cfg)[0], *cfg["keywords"], *derived.get("keywords", [])]))[:12]
    if "arxiv" in on:
        if cats:          # every new paper of the categories: the ranking, not the query, picks
            jobs.append(("arxiv", src.arxiv_recent(cats, [], days=2, limit=ARXIV_DAILY), {}))
        if kws:
            jobs.append(("arxiv", src.arxiv_recent([], kws, limit=40), {}))
    if kws and "scholar" in on:
        jobs.append(("openalex", src.openalex_recent(kws), {}))
    if cfg["hf"] and "hf" in on:
        jobs.append(("hf", src.hf_daily(), {}))
    xk = x_key(user_id)
    for p in people:
        w = p["wants"]
        for ident in p["ids"]:
            if not ident.get("follow"):
                continue
            k, h = ident["kind"], ident.get("handle", "")
            tie = {"person": p}
            if _source_of(k) not in on:
                continue
            if k == "openalex" and w.get("papers", True):
                jobs.append(("openalex", src.openalex_author(h), tie))
            elif k == "s2" and w.get("papers", True):
                jobs.append(("s2", src.s2_author(h), tie))
            elif k == "bluesky" and w.get("posts", True):
                jobs.append(("bluesky", src.bluesky_author(h), tie))
            elif k == "mastodon" and w.get("posts", True):
                jobs.append(("mastodon", src.mastodon_account(h), tie))
            elif k == "x" and w.get("posts", True) and xk:
                jobs.append(("x", src.x_user(h, xk), tie))
            elif k == "arxiv" and w.get("papers", True) and h:
                jobs.append(("arxiv", src.arxiv_author(h), tie))
            elif k == "github" and w.get("code", True) and h:
                jobs.append(("github", src.github_repos(h), tie))
            elif k == "youtube" and w.get("videos", True) and h:
                jobs.append(("youtube", src.youtube(h), tie))
            elif k == "blog" and w.get("blog", True) and ident.get("url"):
                jobs.append(("rss", src.rss(ident["url"]), {**tie, "rss": None}))
    for i, feed in enumerate(cfg["rss"] if "blogs" in on else []):
        jobs.append(("rss", src.rss(feed["url"]), {"rss": i}))
    results = await asyncio.gather(*(j[1] for j in jobs), return_exceptions=True)
    items: list[dict[str, Any]] = []
    counts: dict[str, Any] = {}
    problems: dict[str, str] = {}
    for (key, _, tie), res in zip(jobs, results, strict=True):
        if isinstance(res, BaseException):
            msg = str(res) if isinstance(res, SourceError) else f"{type(res).__name__}"
            if not isinstance(res, SourceError):
                logger.warning("feed: %s failed", key, exc_info=res)
            problems.setdefault(key, msg)
            if tie.get("rss") is not None:
                cfg["rss"][tie["rss"]].update(state="error", error=msg)
            continue
        if key in ("rss", "youtube"):
            title, res = res
            if tie.get("rss") is not None:
                cfg["rss"][tie["rss"]].update(state="ok", error="", last_ok=time.time(),
                                             title=cfg["rss"][tie["rss"]].get("title") or title)
        counts[key] = counts.get(key, 0) + len(res)
        person = tie.get("person")
        for it in res:
            if person is not None and it["kind"] == "paper" and it.get("people") and not any(
                    same_author(person["name"], n) for n, _ in it["people"]):
                continue          # a profile found by name that mixes people up: not theirs
            if person is not None:
                it["person_ids"] = sorted({*(it.get("person_ids") or []), person["person_id"]})
                if it["kind"] != "paper":
                    it["people"] = [[person["name"], person["person_id"]]]
            items.append(it)
    if "x" not in counts and not xk:
        counts["x"] = "off"
    return items, counts, problems


async def _discussions(user: Any, src: Sources, profiles: list[dict[str, Any]], new_papers: list[dict[str, Any]],
                       access: Any) -> list[dict[str, Any]]:
    """What people say about the papers in the projects, and about followed people's new papers."""
    from pippin.auth.store import auth_store
    from pippin.literature.library import library
    done: dict[str, float] = auth_store.get_pref(user.user_id, "feed_disc_done") or {}
    now = time.time()
    done = {k: v for k, v in done.items() if now - v < 7 * 86400}
    wanted: list[tuple[Paper, str, str]] = []      # (paper, its project, the followed person it is by)
    for p in profiles:
        for it in library.items(p["campaign_id"])[-8:]:
            entry = library.paper(it["paper_id"])
            if entry and (entry["paper"].arxiv_id or entry["paper"].doi):
                wanted.append((entry["paper"], p["campaign_id"], ""))
    for it in new_papers:
        if it.get("person_ids") and it.get("paper"):
            wanted.append((Paper.from_dict(it["paper"]), "", it["person_ids"][0]))
    out = []
    for paper, cid, about in wanted:
        key = paper.arxiv_id or paper.doi
        if not key or key in done or len(out) >= DISCUSSIONS_PER_REFRESH:
            continue
        done[key] = now
        link = f"arxiv.org/abs/{paper.arxiv_id}" if paper.arxiv_id else f"doi.org/{paper.doi}"
        posts, threads, forum = await asyncio.gather(src.bluesky_search(link), src.hn_threads(key),
                                                     src.openreview_forum(paper.title), return_exceptions=True)
        posts = [] if isinstance(posts, BaseException) else posts
        threads = [] if isinstance(threads, BaseException) else threads
        forum = "" if isinstance(forum, BaseException) else forum
        replies = sum(1 + p["replies"] for p in posts)
        comments = sum(t["comments"] for t in threads)
        if replies + comments < 4:
            continue
        places: list[list[str]] = []
        labels: list[list[str]] = []
        if posts:
            top = max(posts, key=lambda p: p["replies"] + p["likes"])
            places.append([f"{replies} posts and replies on Bluesky", f"https://bsky.app/search?q={link}"])
            labels.append([f"{replies} posts and replies on Bluesky", ""])
            places.append(["the most discussed post", top["url"]])
        for t in threads:
            places.append([f"a Hacker News thread ({t['comments']} comments)", t["url"]])
            labels.append([f"a Hacker News thread ({t['comments']} comments)", ""])
        if forum:
            places.append(["an OpenReview thread", forum])
            labels.append(["an OpenReview thread", ""])
        texts = [p["text"] for p in sorted(posts, key=lambda p: -(p["replies"] + p["likes"]))]
        texts += [c for t in threads for c in t["texts"]]
        summary, points = await rk.summarize_discussion(paper.title, texts, len(labels), access)
        ident = f"arXiv:{paper.arxiv_id}" if paper.arxiv_id else f"DOI {paper.doi}"
        out.append({"ukey": f"disc:{key}:{datetime.now().strftime('%G-%V')}", "kind": "discussion", "src": "discussion",
                    "source": f"Around {ident}", "url": places[0][1] if places else "", "title":
                    f"What people are saying about “{clip(paper.title, 110)}”", "summary": summary, "points": points,
                    "places": places, "people": labels, "about": about, "extra": f"gathered from {len(labels)} places",
                    "published_at": now, "for_project": cid})
    auth_store.set_pref(user.user_id, "feed_disc_done", done)
    return out


def _calls_left(user_id: str, spend: int = 0) -> int:
    from pippin.auth.store import auth_store
    day = datetime.now().strftime("%Y-%m-%d")
    used = auth_store.get_pref(user_id, "feed_calls") or {}
    n = used.get("n", 0) if used.get("day") == day else 0
    if spend:
        auth_store.set_pref(user_id, "feed_calls", {"day": day, "n": n + spend})
    return RANK_CALLS_PER_DAY - n - spend


async def rank_new(user: Any, profiles: list[dict[str, Any]], access: Any, forced: dict[str, str] | None = None) -> int:
    """Rank the items not ranked yet; returns how many."""
    items = feed_store.unranked(user.user_id)
    if not items:
        return 0
    for it in [x for x in items if is_old(x)]:          # not for the feed: no ranking needed
        feed_store.set_ranks(it["item_id"], [])
    items = [x for x in items if not is_old(x)]
    if not items:
        return 0
    if not profiles:
        for it in items:
            feed_store.set_ranks(it["item_id"], [])
        return len(items)
    dislikes = [d for d in feed_store.items(user.user_id, time.time() - 60 * 86400, hidden=True)][:30]
    lex = rk.Lexical(profiles, items, dislikes)
    scored = []
    for it in items:
        boost = 1.0 if it.get("person_ids") or it.get("about") else 0.0
        best = max(s for s, _ in lex.score(it)) + boost
        scored.append((best, boost, it))
    scored.sort(key=lambda x: -x[0])
    by_model: dict[str, list[tuple[str, int, str]]] = {}
    # a confidential project is described to the model only if its provider keeps no data
    from pippin.auth.providers import model_problem
    shared = [p for p in profiles if access is None or not model_problem(access.model, p["campaign_id"])]
    withheld = {p["campaign_id"] for p in profiles} - {p["campaign_id"] for p in shared}
    if access is not None and access.api_key and shared:
        top = [it for _, _, it in scored[: BATCH * 3]]
        for i in range(0, len(top), BATCH):
            if _calls_left(user.user_id) <= 0:
                break
            _calls_left(user.user_id, spend=1)
            by_model.update(await rk.model_ranks(top[i:i + BATCH], shared, access, dislikes))
    forced = forced or {}
    names = {p["campaign_id"]: p["name"] for p in profiles}
    for _, boost, it in scored:
        ranks = by_model.get(it["item_id"])
        if ranks is None:
            ranks = rk.lexical_ranks(lex, it, boost)
        elif withheld:
            ranks = sorted([*ranks, *(r for r in rk.lexical_ranks(lex, it, boost) if r[0] in withheld)],
                           key=lambda r: -r[1])[:2]
        cid = forced.get(it["item_id"])
        if cid and not any(r[0] == cid for r in ranks):      # a discussion of the project's own paper
            ranks = [(cid, 3, f"About a paper in {names.get(cid, 'this project')}’s literature."), *ranks][:2]
        feed_store.set_ranks(it["item_id"], ranks)
    return len(items)


async def refresh(user: Any, *, src: Sources | None = None) -> dict[str, Any]:
    """Ask every source, keep and rank what is new.  Returns what happened."""
    from pippin.auth.guard import CURRENT
    token = CURRENT.set(user)
    try:
        return await _refresh(user, src or sources())
    finally:
        CURRENT.reset(token)


async def _refresh(user: Any, src: Sources) -> dict[str, Any]:
    from pippin.auth.store import auth_store
    uid = user.user_id
    cfg = settings(uid)
    profiles = project_profiles(user)
    access = _access_for(user)
    derived: dict[str, list[str]] = {"keywords": [], "categories": []}
    if cfg["from_objectives"]:
        cache: dict[str, Any] = auth_store.get_pref(uid, "feed_topics") or {}
        for p in profiles:
            obj = p["objective"] or p["name"]
            key = rk.topics_key(obj)
            got = cache.get(p["campaign_id"])
            if not got or got.get("key") != key:
                from pippin.auth.providers import model_problem
                ok = access.api_key and not model_problem(access.model, p["campaign_id"])
                got = {"key": key, **await rk.objective_topics(obj, access if ok else None)}
                cache[p["campaign_id"]] = got
            derived["keywords"] += got.get("keywords", [])
            derived["categories"] += got.get("categories", [])
        auth_store.set_pref(uid, "feed_topics", cache)
    people = feed_store.people(uid)
    items, counts, problems = await _gather(uid, src, cfg, derived, people)
    round_rows: list[dict[str, Any]] = []
    r_items, r_counts, r_problems = await _reach_gather(user, src, cfg, round_rows)
    items += r_items
    for k, v in r_counts.items():
        counts[k] = (counts[k] if isinstance(counts.get(k), int) else 0) + v
    problems.update({k: v for k, v in r_problems.items() if k not in problems})
    save_settings(uid, {**(auth_store.get_pref(uid, "feed") or {}), "rss": cfg["rss"]})
    added = 0
    new_papers = []
    new_media = []
    fresh: set[str] = set()
    for it in items:
        _mark_people(it, people)
        row, new = feed_store.add_item(uid, it)
        if new:
            added += 1
            fresh.add(it.get("ukey", ""))
            if row["kind"] == "video":
                new_media.append(row)
            if row["kind"] == "paper":
                new_papers.append(row)
            if row["kind"] == "post" and it.get("links"):
                aid, doi = paper_ids_in(it["links"])
                if aid or doi:
                    feed_store.update_item(row["item_id"], extra=(row["extra"] + " · " if row["extra"] else "")
                                           + f"links to {'arXiv:' + aid if aid else 'DOI ' + doi}")
    forced: dict[str, str] = {}
    added += await _papers_in_posts(uid, src, items)
    if cfg["discussions"] and "discussions" in (cfg.get("sources") or []):
        try:
            for d in await _discussions(user, src, profiles, new_papers, access):
                cid = d.pop("for_project", "")
                row, new = feed_store.add_item(uid, d)
                if new:
                    added += 1
                    counts["discussion"] = counts.get("discussion", 0) + 1
                    if cid:
                        forced[row["item_id"]] = cid
        except Exception:
            logger.warning("feed: gathering discussions failed", exc_info=True)
    ranked = await rank_new(user, profiles, access, forced)
    try:
        await _transcripts(uid, src, new_media, access)
    except Exception:
        logger.warning("feed: fetching transcripts failed", exc_info=True)
    feed_store.prune(uid, time.time() - KEEP_DAYS * 86400)
    day = datetime.now().strftime("%Y-%m-%d")
    old = status(uid)
    today = old.get("counts", {}) if old.get("date") == day else {}
    merged = {k: (today.get(k, 0) if isinstance(today.get(k), int) else 0) + v if isinstance(v, int) else v
              for k, v in counts.items()}
    merged = {**{k: v for k, v in today.items() if k not in merged}, **merged}
    _set_status(uid, date=day, counts=merged, problems=problems, last=time.time())
    _save_round(uid, cfg, counts, problems, round_rows, fresh)
    return {"added": added, "ranked": ranked, "counts": counts, "problems": problems}


def _save_round(uid: str, cfg: dict[str, Any], counts: dict[str, Any], problems: dict[str, str],
                rows: list[dict[str, Any]], fresh: set[str]) -> None:
    """What this refresh read and searched, and what each brought (new: not seen before), for the Sources page.
    X is not here: the browser extension reads it on its own clock (``xsearch.last_round``)."""
    from pippin.auth.store import auth_store
    on = set(cfg.get("sources") or [])
    out: list[dict[str, Any]] = []
    for key, site in (("arxiv", "arxiv"), ("hf", "hf"), ("openalex", "scholar"), ("s2", "scholar")):
        if site in on and (key in counts or key in problems):
            n = counts.get(key, 0)
            out.append({"site": site, "what": "new", "q": "", "found": n if isinstance(n, int) else 0, "new": None,
                        "error": problems.get(key, "")})
    for r in rows:
        out.append({"site": r["site"], "what": r["what"], "q": r["q"], "found": r["found"],
                    "new": sum(1 for k in r["ukeys"] if k in fresh), "error": r["error"]})
    auth_store.set_pref(uid, "feed_round", {"at": time.time(), "rows": out[:ROUND_ROWS]})


def last_round(uid: str) -> dict[str, Any]:
    from pippin.auth.store import auth_store
    return auth_store.get_pref(uid, "feed_round") or {}


def _mention(post: dict[str, Any]) -> dict[str, Any]:
    who = (post.get("people") or [[""]])[0][0] or post.get("source", "").removeprefix("X · ")
    return {"who": who, "url": post.get("url", ""), "text": clip(post.get("summary") or post.get("title") or "", 280),
            "at": post.get("published_at") or time.time()}


async def _papers_in_posts(uid: str, src: Sources, items: list[dict[str, Any]]) -> int:
    """X posts that link a paper (arXiv, HF papers, alphaXiv; through t.co) make that paper an item, or add to
    it, with who posted and what they said: being talked about is a signal of its own.  Returns how many are new."""
    return (await _papers_named(uid, src, items))[0]


async def _papers_named(uid: str, src: Sources, items: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    """(how many papers are new to the feed, [{arxiv, title, who, new}] for each paper the posts name)."""
    posts = [it for it in items if it.get("src") == "x" and it.get("kind") == "post"]
    named: dict[str, list[dict[str, Any]]] = {}
    linking: dict[str, list[dict[str, Any]]] = {}       # an article's link -> the posts that share it
    for post in posts:
        links = await src.resolve(list(post.get("links") or []))
        links += re.findall(r"https?://\S+", post.get("summary") or "")
        aid, _ = paper_ids_in(links)
        if aid:
            named.setdefault(aid, []).append(_mention(post))
        else:
            for u in article_links(links)[:1]:
                linking.setdefault(u, []).append(_mention(post))
    added, found = await _blogs_named(uid, src, linking)
    if not named:
        return added, found
    known = {r["ukey"][6:]: r for r in feed_store.items(uid, 0, hidden=None) if r["ukey"].startswith("arxiv:")}
    try:
        fetched = await src.arxiv_ids([a for a in named if a not in known])
    except Exception:
        logger.info("feed: papers named on X could not be looked up", exc_info=True)
        fetched = []
    for it in fetched:
        aid = it["ukey"][6:]
        it["signals"] = {**it.get("signals", {}), "x": named.get(aid, [])}
        if feed_store.add_item(uid, it)[1]:
            added += 1
        found.append({"kind": "paper", "arxiv": aid, "title": it["title"], "who": [m["who"] for m in named[aid]], "new": True})
    for aid, row in known.items():
        if aid in named:
            feed_store.add_item(uid, {"ukey": row["ukey"], "signals": {"x": named[aid]}})
            found.append({"kind": "paper", "arxiv": aid, "title": row["title"], "who": [m["who"] for m in named[aid]], "new": False})
    return added, found


ARTICLES_PER_PAGE = 12
LONG_POST = 400                  # characters: a post that says something at length (a thread, a write-up); X also
                                 # marks one it shortened ("Show more"), which the extension passes on


async def _blogs_named(uid: str, src: Sources, linking: dict[str, list[dict[str, Any]]]) -> tuple[int, list[dict[str, Any]]]:
    """Blog posts and articles that posts share (what is not a paper): each an item with who shared it on X."""
    if not linking:
        return 0, []
    known = {r["url"]: r for r in feed_store.items(uid, 0, hidden=None) if r["kind"] == "blog" and r["src"] == "web"}
    added, found = 0, []
    todo = [u for u in linking if u not in known][:ARTICLES_PER_PAGE]
    got = await asyncio.gather(*(src.article(u) for u in todo), return_exceptions=True)
    for u, it in zip(todo, got, strict=True):
        if not isinstance(it, dict):
            continue
        it["signals"] = {"x": linking[u], "site": it["source"]}
        row, new = feed_store.add_item(uid, it)
        added += int(new)
        known[u] = row
        found.append({"kind": "blog", "title": it["title"], "site": it["source"], "who": [m["who"] for m in linking[u]], "new": new})
    for u, row in known.items():
        if u in linking and u not in todo:
            feed_store.add_item(uid, {"ukey": row["ukey"], "signals": {"x": linking[u]}})
            found.append({"kind": "blog", "title": row["title"], "site": row["source"], "who": [m["who"] for m in linking[u]], "new": False})
    return added, found


async def _reach_gather(user: Any, src: Sources, cfg: dict[str, Any], rows: list[dict[str, Any]] | None = None,
                        ) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, str]]:
    """What Agent Reach reads, when it is installed: the searches of what you are into on the accounts you connected
    (a different few each refresh; Chinese ones on Bilibili and Xiaohongshu), Bilibili's trending when asked, the
    forums followed (Reddit, V2EX, Xiaohongshu), and X searches when there is no X key and the browser extension has
    not read X lately (the extension comes first).  The channels that act as a logged-in person (X, Reddit,
    Xiaohongshu) are asked at most once per refresh period.  *rows* gets one row per thing asked, for the Sources
    page: {site, what, q, found, ukeys, error}."""
    from pippin.feed import reach
    from pippin.feed.sources import REACH_SRC
    if not reach.installed():
        return [], {}, {}
    from pippin.auth.store import auth_store
    uid = user.user_id
    on = set(cfg.get("sources") or [])
    wanted: list[tuple[str, str, str]] = []
    if "forums" in on:
        for f in cfg.get("reach") or []:
            ch, what, value = str(f.get("channel") or ""), str(f.get("what") or ""), " ".join(str(f.get("value") or "").split())
            if what in REACH_FOLLOWS.get(ch, ()) and (value or what == "hot"):
                wanted.append((ch, what, value))
    plain, zh = interests.terms(cfg)
    turn = int(time.time() // (EVERY_HOURS * 3600))
    for site in ACCOUNT_READS:
        a = account(cfg, site)
        if site == "x" or not a["on"]:
            continue
        if a.get("search"):
            if site in ZH_SITES:          # Chinese searches first there, English ones to fill up
                qs = interests.rotate(zh, SEARCHES_PER_SITE, turn)
                qs += interests.rotate(plain, SEARCHES_PER_SITE - len(qs), turn) if len(qs) < SEARCHES_PER_SITE else []
            else:
                qs = interests.rotate(plain or zh, SEARCHES_PER_SITE, turn)
            wanted += [(site, "search", q) for q in qs]
        if a.get("hot"):
            wanted.append((site, "hot", ""))
    wanted = list(dict.fromkeys(wanted))
    if "x" in on and cfg.get("x_search", True) and not x_key(uid):
        read = auth_store.get_pref(uid, "feed_x_read") or {}
        if time.time() - read.get("at", 0) > REACH_X_AFTER_MIN * 60 or (read.get("error") and not read.get("posts")):
            from pippin.feed import brief
            try:
                searches = await brief.x_searches(user, cfg)
            except Exception:
                searches = []
            wanted += [("twitter", "search", x["q"]) for x in searches[:REACH_X_SEARCHES] if x.get("q")]
    every = EVERY_HOURS * 3600 * 0.9
    allowed = {ch for ch, _, _ in wanted if reach.may_call(uid, ch, every)}
    wanted = [w for w in wanted if w[0] in allowed]
    if not wanted:
        return [], {}, {}
    for ch in allowed:                    # counted when asked, so a failing login channel is not asked again at once
        reach.called(uid, ch)
    results = await asyncio.gather(*(src.reach_posts(ch, what, value, limit=10) for ch, what, value in wanted),
                                   return_exceptions=True)
    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    problems: dict[str, str] = {}
    for (ch, what, value), res in zip(wanted, results, strict=True):
        key = REACH_SRC.get(ch, ch)
        if isinstance(res, BaseException):
            if not isinstance(res, SourceError):
                logger.warning("feed: Agent Reach %s failed", ch, exc_info=res)
            problems.setdefault(key, str(res) if isinstance(res, SourceError) else type(res).__name__)
            if rows is not None:
                rows.append({"site": ch, "what": what, "q": value, "found": 0, "ukeys": [],
                             "error": clip(str(res) if isinstance(res, SourceError) else "it failed", 160)})
            continue
        if rows is not None:
            rows.append({"site": ch, "what": what, "q": value, "found": len(res), "ukeys": [it["ukey"] for it in res], "error": ""})
        counts[key] = counts.get(key, 0) + len(res)
        items += res
    return items, counts, problems


async def _transcripts(uid: str, src: Sources, rows: list[dict[str, Any]], access: Any) -> int:
    """The words of the new videos and episodes the feed picked (ranked worth a look), through Agent Reach, so the
    briefing summarises what is said rather than a title.  A few per refresh; with a model key, a gist of them."""
    from pippin.feed import reach
    if not rows or not reach.installed():
        return 0
    ranks = feed_store.ranks([r["item_id"] for r in rows])
    best = sorted(((max((int(x.get("rel") or 0) for x in ranks.get(r["item_id"]) or []), default=0), r) for r in rows),
                  key=lambda x: -x[0])
    picked = [r for rel, r in best if rel >= 3][:TRANSCRIPTS_PER_REFRESH]
    done = 0
    for r in picked:
        try:
            words = await src.transcript(r.get("url") or "")
        except SourceError as exc:
            logger.info("feed: no transcript for %s: %s", r.get("url"), exc)
            continue
        if len(words) < 200:
            continue
        gist = await _gist(uid, r.get("title") or "", words, access)
        feed_store.update_item(r["item_id"], summary=gist or clip(words, 1600),
                               extra=(r.get("extra") + " · " if r.get("extra") else "") + "from its transcript")
        done += 1
    return done


async def _gist(uid: str, title: str, words: str, access: Any) -> str:
    """What a video or episode says, in a few sentences, from its transcript; '' without a model or calls left."""
    if access is None or not getattr(access, "api_key", "") or _calls_left(uid) <= 0:
        return ""
    _calls_left(uid, spend=1)
    from pippin.brainstorm.agents import _client
    try:
        r = await _client(access).chat.completions.create(
            model=access.model, temperature=0.2, max_tokens=500,
            messages=[{"role": "user", "content": (
                "Below is the transcript of a video or podcast episode titled " + json.dumps(title, ensure_ascii=False) + ". In 4 to 6 plain "
                "sentences, say what it actually covers: the claims, results, methods or papers it discusses. No "
                "preamble, no praise; write in the transcript's language.\n\n" + words[:24000])}])
        return clip(r.choices[0].message.content or "", 1600)
    except Exception:
        logger.info("feed: the gist of a transcript could not be written", exc_info=True)
        return ""


async def take_x(user: Any, posts: list[dict[str, Any]], page: str = "") -> dict[str, Any]:
    """What the browser extension read on an X page, as you: the posts, and the papers they link."""
    items = []
    for p in posts[:100]:
        pid, url = str(p.get("id") or ""), str(p.get("url") or "")
        text = str(p.get("text") or "")
        if not (pid or url) or len(text) < 20:
            continue
        who = str(p.get("author") or "").strip()
        items.append({"ukey": f"x:{pid or url}", "kind": "post", "src": "x", "source": f"X · {who}" if who else "X",
                      "url": url, "title": first_line(text), "summary": clip(text, 2400), "people": [[who, ""]],
                      "links": [str(u) for u in p.get("links") or []][:20], "published_at": time.time(),
                      "signals": {"long": True} if len(text) >= LONG_POST or p.get("title") == "long" else {}})
    taken = 0
    for it in items:
        if feed_store.add_item(user.user_id, it)[1]:
            taken += 1
    added, found = await _papers_named(user.user_id, sources(), items)
    note_x_read(user.user_id, page, posts=len(items), papers=len(found))
    return {"posts": taken, "posts_read": len(items), "papers": added, "named": found,
            "handles": [m.group(1) for it in items if (m := re.match(r"https://(?:x|twitter)\.com/([^/]+)/status/", it["url"]))]}


def note_x_read(user_id: str, page: str, *, posts: int = 0, papers: int = 0, error: str = "") -> None:
    """How reading X went: per page, and in all for the last round (pages read within a few minutes)."""
    from pippin.auth.store import auth_store
    now = time.time()
    r = auth_store.get_pref(user_id, "feed_x_read") or {}
    if now - r.get("at", 0) > 15 * 60:
        r = {"pages": {}}
    r.setdefault("pages", {})[page] = {"posts": posts, "papers": papers, "error": error[:300]}
    r["at"] = now
    r["posts"] = sum(p["posts"] for p in r["pages"].values())
    r["papers"] = sum(p.get("papers", 0) for p in r["pages"].values())
    errors = [p["error"] for p in r["pages"].values() if p.get("error")]
    r["error"] = errors[0] if errors and not r["posts"] else ""
    auth_store.set_pref(user_id, "feed_x_read", r)


def start_refresh(user: Any) -> bool:
    """Refresh in the background; False if one is already running."""
    if running(user.user_id):
        return False

    async def go() -> None:
        try:
            await refresh(user)
        except Exception:
            logger.warning("feed refresh failed", exc_info=True)

    _running[user.user_id] = asyncio.create_task(go())
    return True


# ---------------------------------------------------------------------------- the view

def visible_rank(ranks: list[dict[str, Any]], projects: dict[str, str]) -> list[dict[str, Any]]:
    return [{**r, "project": projects[r["campaign_id"]]} for r in ranks if r["campaign_id"] in projects]


def activity(user_id: str, person: dict[str, Any]) -> tuple[str, int]:
    """("new paper · 2 posts", how many new) since their page was last opened."""
    rows = [r for r in feed_store.of_person(person["person_id"])
            if r["fetched_at"] > max(person["seen_at"], time.time() - 7 * 86400) and not is_old(r)]
    count: dict[str, int] = {}
    for r in rows:
        k = "about" if r["about"] == person["person_id"] else r["kind"]
        count[k] = count.get(k, 0) + 1
    words = {"paper": ("new paper", "new papers"), "post": ("post", "posts"), "blog": ("blog post", "blog posts"),
             "code": ("new repository", "new repositories"), "video": ("video", "videos"),
             "about": ("discussion of their work", "discussions of their work"), "discussion": ("discussion", "discussions")}
    parts = [(f"{n} " if n > 1 else "") + words[k][n > 1] for k, n in count.items() if k in words]
    return " · ".join(parts) or "nothing new this week", len(rows)


# ---------------------------------------------------------------------------- the digest
#
# Twice a day by default (``at`` and ``at2``): what came in since the last one, numbered.  It goes to a
# notification channel, to the person's linked chat apps (``chat``), or both.  In a chat app, "read 2" (读 2)
# keeps item 2 in the project it fits and has Pippin read it, with a link to open it in the reader.

READ_WORD = re.compile(r"^(?:读|看|存|保存|打开|read|open|save|keep)\s*(?:第\s*)?(\d{1,2})\s*(?:个|篇|条)?$", re.I)


BRIEFS_KEPT = 14


def _keep_brief(user_id: str, got: dict[str, Any], *, sent: bool) -> dict[str, Any]:
    """Keep a briefing for the console (the latest first, the last two weeks of them)."""
    import uuid as _uuid

    from pippin.auth.store import auth_store
    rec = {"id": _uuid.uuid4().hex[:10], "at": time.time(), "sent": sent,
           **{k: got[k] for k in ("title", "headline", "sections", "lang")}}
    briefs = [rec, *(auth_store.get_pref(user_id, "feed_briefs") or [])][:BRIEFS_KEPT]
    auth_store.set_pref(user_id, "feed_briefs", briefs)
    return rec


async def write_briefing(user: Any, hours: int = 24) -> dict[str, Any] | None:
    """A briefing of the last *hours*, written now and kept for the console, sent nowhere."""
    from pippin.feed import brief
    got = await brief.write(user, settings(user.user_id), time.time() - hours * 3600, chat=False, base=_console())
    return _keep_brief(user.user_id, got, sent=False) if got else None


async def digest_note(user: Any, *, since: float | None = None, chat: bool = False) -> tuple[str, str] | None:
    """(title, text) of the briefing: what came in since the last one, chosen and written up by a model, each item
    with its links; None when nothing is worth sending.  The items are numbered and remembered, for "read 2"."""
    from pippin.auth.store import auth_store
    from pippin.feed import brief
    cfg = settings(user.user_id)
    if since is None:
        last = float(auth_store.get_pref(user.user_id, "feed_digest_at") or 0)
        since = max(last, time.time() - 86400) if last else time.time() - 86400
    got = await brief.write(user, cfg, since, chat=chat, base=_console())
    try:                          # what came into the person's notebook goes along
        from pippin.memory.relate import digest_text as memory_part
        memory = memory_part(user.user_id)
    except Exception:
        memory = ""
    if got is None and not memory:
        return None
    lang = cfg["digest"].get("lang", "en")
    title = got["title"] if got else brief.WORDS[lang]["title"].format(day=brief._day(lang), half=brief._half(lang))
    text = got["text"] if got else ""
    numbered = got["numbered"] if got else []
    if memory:
        text = f"{text}\n\n{memory}".strip()
    auth_store.set_pref(user.user_id, "feed_digest_items", numbered)
    auth_store.set_pref(user.user_id, "feed_brief", {"title": title, "text": text, "at": time.time(), "items": numbered})
    if got:
        _keep_brief(user.user_id, got, sent=True)
    return title, text


def _console() -> str:
    try:
        from pippin.api.routes.campaigns import console_url
        return console_url()
    except Exception:
        return ""


def _chat_linked(user_id: str) -> bool:
    try:
        from pippin import im
        return any(im.ready(link["app"]) for link in im.links(user_id))
    except Exception:
        return False


async def send_digest(user: Any) -> str:
    """Send the digest to the chosen channel and the linked chat apps; returns '' or why it was not sent."""
    from pippin.api.routes.campaigns import live_notifications
    from pippin.auth.store import auth_store
    from pippin.notify import deliver
    cfg = settings(user.user_id)["digest"]
    to_chat = bool(cfg.get("chat", True)) and _chat_linked(user.user_id)
    channel = None
    if cfg.get("to", "console") != "console":
        channel = next((c for c in live_notifications(user.user_id).channels if c.id == cfg["to"] or c.name == cfg["to"]), None)
        if channel is None and not to_chat:
            return "The chosen channel no longer exists"
    if channel is None and not to_chat:
        return "The digest goes only to the console"
    note = await digest_note(user, chat=to_chat)
    if note is None:
        return "Nothing worth sending since the last briefing"
    errors = []
    if channel is not None:
        error = await deliver(channel, "daily_digest", note[0], note[1])
        if error:
            errors.append(error)
    if to_chat:
        from pippin import im
        if not await im.push(user.user_id, note[0], note[1]):
            errors.append("no chat app took it")
    auth_store.set_pref(user.user_id, "feed_digest_at", time.time())
    return "; ".join(errors)


def _slots(cfg: dict[str, Any]) -> list[tuple[int, int]]:
    out = []
    for t in (cfg.get("at", "08:30"), cfg.get("at2", "")):
        try:
            h, m = (int(x) for x in str(t).split(":"))
            out.append((h, m))
        except ValueError:
            continue
    return sorted(out)


def _due(user_id: str, now: datetime) -> str:
    """The slot (``YYYY-MM-DD HH:MM``) whose digest is due now; '' when none is."""
    from pippin.auth.store import auth_store
    cfg = settings(user_id)["digest"]
    if cfg.get("to", "console") == "console" and not (cfg.get("chat", True) and _chat_linked(user_id)):
        return ""
    passed = [s for s in _slots(cfg) if (now.hour, now.minute) >= s]
    if not passed:
        return ""
    slot = f"{now.strftime('%Y-%m-%d')} {passed[-1][0]:02d}:{passed[-1][1]:02d}"
    return "" if auth_store.get_pref(user_id, "feed_digest_sent") == slot else slot


async def digest_word(user_id: str, text: str) -> str | None:
    """A reply to the digest in a chat app: "read 2" keeps item 2 and has Pippin read it; None when the words are
    something else (they go to Pippin as usual)."""
    m = READ_WORD.match(text.strip().rstrip("。.!！"))
    if not m:
        return None
    from pippin.auth.store import auth_store
    numbered = auth_store.get_pref(user_id, "feed_digest_items") or []
    zh = bool(re.search(r"[\u4e00-\u9fff]", text))
    n = int(m.group(1))
    if not numbered:
        return None
    if not 1 <= n <= len(numbered):
        return (f"摘要里只有 {len(numbered)} 条。" if zh else f"The digest had {len(numbered)} items.")
    from pippin.api.routes.feed import keep_and_read
    try:
        r = await keep_and_read(numbered[n - 1])
    except Exception as exc:
        logger.warning("keeping digest item %s failed", numbered[n - 1], exc_info=True)
        return (f"没能保存：{getattr(exc, 'detail', exc)}" if zh else f"Could not keep it: {getattr(exc, 'detail', exc)}")
    where = r["project"] or ("你的资料库" if zh else "your library")
    base = _console()
    link = f"\n{base}/?read={r['paper_id']}" if base and r["paper_id"] else ""
    reading = r.get("reading")
    if zh:
        return f"已保存「{r['title']}」到{where}。" + ("Pippin 正在读它，会在页边留下笔记。" if reading else "") + \
            (f"用 Pippin 打开：{link}" if link else "")
    return f"Kept “{r['title']}” in {where}." + (" Pippin is reading it and will leave notes in its margin." if reading else "") + \
        (f" Open it with Pippin:{link}" if link else "")


# ---------------------------------------------------------------------------- the loop

def _users() -> list[Any]:
    from pippin.auth.permissions import LOCAL_USER
    from pippin.auth.store import auth_store
    rows = auth_store.list_users()
    if not rows:
        return [LOCAL_USER]
    return [auth_store.as_user(r) for r in rows]


def _has_memory(user_id: str) -> bool:
    try:
        from pippin.memory.store import mem_store
        return bool(mem_store.sources(user_id, 1))
    except Exception:
        return False


async def tick() -> None:
    from pippin.auth.store import auth_store
    now = datetime.now()
    for user in _users():
        uid = user.user_id
        used = bool(auth_store.get_pref(uid, "feed_used"))
        if not used and not _has_memory(uid):
            continue
        last = float(status(uid).get("last") or 0)
        if used and time.time() - last > EVERY_HOURS * 3600 and not running(uid):
            try:
                await refresh(user)
            except Exception:
                logger.warning("feed refresh for %s failed", uid, exc_info=True)
        slot = _due(uid, now)
        if slot:
            auth_store.set_pref(uid, "feed_digest_sent", slot)
            error = await send_digest(user)
            if error:
                logger.info("feed digest for %s not sent: %s", uid, error)


async def loop() -> None:
    """Started with the web console."""
    while True:
        await asyncio.sleep(300)
        try:
            await tick()
        except Exception:
            logger.warning("feed loop failed", exc_info=True)
