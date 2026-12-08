"""Connectors: everything Pippin connects to, set up in one place.

Each connector is one entry in ``REGISTRY``: what it lets Pip do, which parts of Pippin use it, which kinds of write
it carries (``aurora.auth.writes``), and a function that says its state for a person:

* ``on``: connected;
* ``need``: connected or required, but something waits on the person (a login ran out, a key is missing);
* ``off``: not connected.

Adding a connector (Obsidian, Notion and GitHub are examples) is one more ``Connector`` here and, in the console, one
more panel for its Connect and Manage steps.  Only connectors that work are listed: nothing is shown that cannot be
connected yet.

The page asks for all of them at once (``view``); a few states cost a command (``agent-reach doctor``, ``docker info``),
so those are kept for a short while.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

GROUPS = [
    ("read", "Where Pip reads", "What the News and Paper dailies are written from. arXiv, Hugging Face, OpenAlex, "
                                "blogs and GitHub releases need nothing set up; what to read is in Sources."),
    ("know", "Your papers and notes", "Where your reading and notes already live."),
    ("write", "Writing", "Where finished work goes."),
    ("talk", "Talk to Pip elsewhere", "Answer what waits on you and hear progress without opening Pippin."),
    ("run", "Models, compute and tools", "What Pip thinks with and runs on. Where runs run is in Environments."),
]
READ_LABELS = {"feed": "Your timeline and lists", "search": "Searches", "hot": "Trending"}
EXTENSION_FRESH_S = 2 * 86400            # the extension counts as there when it checked in within two days
CACHE_S = 120.0


@dataclass
class Connector:
    id: str
    group: str
    mark: str
    name: str
    via: str
    what: str
    used: list[str]
    state: Callable[[Any], dict[str, Any]]
    writes: list[str] = field(default_factory=list)    # write kinds (aurora.auth.writes.WRITES) it carries


_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str, fn: Callable[[], Any], ttl: float = CACHE_S) -> Any:
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (time.time(), value)
    return value


def forget(key: str = "") -> None:
    """Ask again next time (after a change the page made: a login, an install)."""
    if key:
        _cache.pop(key, None)
    else:
        _cache.clear()


def _st(state: str, *, need: str = "", last: str = "", at: float = 0, **more: Any) -> dict[str, Any]:
    return {"state": state, "need": need, "last": last, "at": at, **more}


# ---------------------------------------------------------------------------- where Pip reads

def _x(user: Any) -> dict[str, Any]:
    from aurora.auth.store import auth_store
    from aurora.feed import service as svc
    cfg = svc.settings(user.user_id)
    a = svc.account(cfg, "x")
    read = auth_store.get_pref(user.user_id, "feed_x_read") or {}
    reads = [{"key": r, "label": READ_LABELS[r], "on": bool(a.get(r))} for r in svc.ACCOUNT_READS["x"]]
    if not a["on"]:
        return _st("off", reads=reads)
    if read.get("error") and not read.get("posts"):
        return _st("need", need=f"Pip could not read X last time ({read['error'][:160]}). Open X in Chrome and check "
                                "you are logged in.", at=read.get("at", 0), reads=reads)
    last = f"{read.get('posts', 0)} posts read" if read.get("at") else "Not read yet: the extension reads X every hour " \
                                                                       "while Chrome is open and logged in to X."
    return _st("on", last=last, at=read.get("at", 0), reads=reads)


def _reach_channels() -> dict[str, dict[str, Any]]:
    from aurora.feed import reach
    return _cached("reach", lambda: {c["channel"]: c for c in reach.channels()})


def _site(site: str) -> Callable[[Any], dict[str, Any]]:
    def state(user: Any) -> dict[str, Any]:
        from aurora.feed import reach
        from aurora.feed import service as svc
        cfg = svc.settings(user.user_id)
        a = svc.account(cfg, site)
        reads = [{"key": r, "label": READ_LABELS[r], "on": bool(a.get(r))} for r in svc.ACCOUNT_READS[site]]
        rows = [r for r in svc.last_round(user.user_id).get("rows") or [] if r.get("site") == site]
        at = svc.last_round(user.user_id).get("at", 0) if rows else 0
        last = (f"{len(rows)} {'search' if len(rows) == 1 else 'searches'}, {sum(r['found'] for r in rows)} found"
                if rows else "")
        login = site in reach.LOGIN_CHANNELS
        if not a["on"]:
            return _st("off", reads=reads, login=login)
        if not reach.installed():
            return _st("need", need="Agent Reach is not installed, so nothing is read here. Install it below, under "
                                    "Models, compute and tools.", reads=reads, login=login)
        c = _reach_channels().get(site) or {}
        status = c.get("status", "")
        if status in ("needs_login", "needs_user_action"):
            return _st("need", need="Your login ran out, so the last searches came back empty. Log in again in the "
                                    "window Pip opens.", reads=reads, login=login, at=at, last=last)
        if status in ("not_added", ""):
            return _st("need", need="Agent Reach no longer has this site. Connect it again.", reads=reads, login=login)
        if status == "broken":
            return _st("need", need=(c.get("problems") or ["Agent Reach says it is not working."])[0], reads=reads,
                       login=login)
        return _st("on", reads=reads, login=login, at=at, last=last or "Read from the next round.")
    return state


def _extension(user: Any) -> dict[str, Any]:
    from pathlib import Path

    from aurora.auth.store import auth_store
    seen = max(float(auth_store.get_pref(user.user_id, "ext_seen") or 0),
               float((auth_store.get_pref(user.user_id, "feed_x_read") or {}).get("at") or 0))
    folder = Path(__file__).resolve().parent.parent / "extension"
    more = {"folder": str(folder) if folder.is_dir() and user.is_local else ""}
    if seen and time.time() - seen < EXTENSION_FRESH_S:
        return _st("on", last="Checked in", at=seen, **more)
    return _st("off", last="Last checked in" if seen else "", at=seen, **more)


# ---------------------------------------------------------------------------- your papers and notes

def _zotero(user: Any) -> dict[str, Any]:
    from aurora.api.routes.zotero import _status
    s = _status(user.user_id)
    if not s.get("connected"):
        return _st("off")
    who = "Zotero on this computer" if s.get("method") == "local" else f"the Zotero account {s.get('username') or ''}"
    if s.get("last_error"):
        return _st("need", need=f"The last sync failed: {s['last_error'][:200]}", at=s.get("last_sync") or 0)
    return _st("on", last=f"Synced with {who}".strip(), at=s.get("last_sync") or 0)


def _obsidian(user: Any) -> dict[str, Any]:
    from pathlib import Path

    from aurora.memory import vault
    v = vault.settings(user.user_id)
    if not v["path"] or not v["on"]:
        return _st("off")
    if not Path(v["path"]).expanduser().is_dir():
        return _st("need", need=f"The vault folder is not there any more ({v['path']}). Choose it again.")
    n = len([x for x in vault.notes(user.user_id) if x.get("source_id")])
    return _st("on", last=f"Reading {v['path']} · {n} notes")


def _notion(user: Any) -> dict[str, Any]:
    from aurora.literature import kb
    from aurora.notebook import notion
    uid = user.user_id
    n = kb.notion_settings(uid)
    on = notion.reading(uid)
    reads = [{"key": "pages", "label": "Pages you shared", "on": on}]
    if not n["token"]:
        return _st("off", reads=reads)
    if not n["page"]:
        return _st("need", need="Choose the page your notes go under.", reads=reads)
    c = notion.cached(uid)
    if on and c["error"]:
        return _st("need", need=f"Pip could not read Notion: {c['error']}", reads=reads, at=c["at"])
    sent = len(notion.sent(uid)) + len((kb._sent(uid).get("notion") or {}))
    bits = []
    if on:
        k = len(c["pages"])
        bits.append((f"Read {k} page{'' if k == 1 else 's'} you shared" if c["at"] else "Reading the pages you shared"))
    if sent:
        bits.append(f"{sent} note{'' if sent == 1 else 's'} sent")
    bits.append(f"notes go under “{n['page_title'] or 'your page'}”")
    last = " · ".join(bits)
    return _st("on", last=last[0].upper() + last[1:], at=c["at"], reads=reads)


# ---------------------------------------------------------------------------- writing

def _overleaf(user: Any) -> dict[str, Any]:
    from aurora.auth.secrets import key_status
    k = key_status(user.user_id, "overleaf")
    if not k["set"]:
        return _st("off")
    return _st("on", last=f"Git token kept on this machine ({k['hint']})", at=k.get("updated_at") or 0)


# ---------------------------------------------------------------------------- talk to Pip elsewhere

def _chat(app: str) -> Callable[[Any], dict[str, Any]]:
    def state(user: Any) -> dict[str, Any]:
        from aurora import im
        v = im.view(app)
        mine = [x for x in im.links(user.user_id) if x["app"] == app]
        linked = {"linked": bool(mine), "linked_as": mine[0]["name"] if mine else ""}
        if v["ready"]:
            return _st("on", last=f"Linked to you{' as ' + mine[0]['name'] if mine and mine[0]['name'] else ''}"
                       if mine else "Set up for the team; your own account is not linked yet", **linked)
        if v["enabled"]:
            return _st("need", need="It is on, but some of its settings are missing.", **linked)
        return _st("off", **linked)
    return state


# ---------------------------------------------------------------------------- models, compute and tools

def _openrouter(user: Any) -> dict[str, Any]:
    from aurora.auth.secrets import key_for
    key, where = key_for(user)
    if not key:
        return _st("need", need="Pip and the agents cannot think without a model key. Paste an OpenRouter key.",
                   where=where)
    return _st("on", last={"server": "This console’s key", "own": "Your own key", "team": "The team’s key"}
               .get(where, "A key is set"), where=where)


def _ssh(user: Any) -> dict[str, Any]:
    """GPU machines and clusters: set up in Environments, by talking to Pip; this row only says which there are."""
    from aurora.environments import store as env_store
    remote = [e for e in env_store.saved(user.user_id) if e.get("kind") in ("ssh", "slurm")]
    if not remote:
        return _st("off", envs=[])
    bad = [e for e in remote if (e.get("tested") or {}).get("ok") is False]
    names = ", ".join(e["name"] for e in remote[:3]) + (f" and {len(remote) - 3} more" if len(remote) > 3 else "")
    if bad:
        return _st("need", need=f"{bad[0]['name']}: {(bad[0].get('tested') or {}).get('text') or 'its last test failed'}. "
                                "Test it again in Environments.", envs=[e["id"] for e in remote])
    return _st("on", last=f"{names} · in Environments", envs=[e["id"] for e in remote])


def docker_needed(user: Any) -> bool:
    """Docker is needed only when an environment the person uses (a project's default, or new projects') runs in it."""
    from aurora.environments import store as env_store
    uid = user.user_id
    d = env_store.defaults(uid)
    used = {d["new"], *d["projects"].values()}
    return any(env_store.uses_docker(e) for e in env_store.all_envs(uid) if e["id"] in used)


def _agent_reach(user: Any) -> dict[str, Any]:
    from aurora.api.routes.setup import _install_state
    from aurora.feed import reach
    job, error = _install_state("agent-reach")
    if not reach.installed():
        return _st("off", job=job, error=error)
    version = _cached("reach-version", reach.version)
    if not version:
        return _st("need", need="It is installed but does not answer as expected. Install it again.", job=job)
    ch = _reach_channels()
    n = len([c for c in ch.values() if c.get("status") not in ("not_added", "")])
    return _st("on", last=f"Version {version}" + ("" if version == reach.PINNED else f" (Pippin is tested with "
                                                                                     f"{reach.PINNED})")
               + f" · {n} site{'s' if n != 1 else ''} set up", job=job)


def _claude(user: Any) -> dict[str, Any]:
    from aurora.api.routes.setup import _install_state
    job, error = _install_state("claude")
    if not shutil.which("claude"):
        return _st("need", need="The agents run in Claude Code, and it is not installed.", job=job, error=error)
    return _st("on", last="Installed", job=job)


def _docker(user: Any) -> dict[str, Any]:
    from aurora.api.routes.campaigns import base_config
    from aurora.core.requirements import _docker_ok
    if not ((base_config().get("sandbox") or {}).get("docker", True)):
        return _st("off", last="Off in the console’s settings: the agents can only read and write files")
    if not docker_needed(user):
        return _st("off", last="None of the environments your projects use runs in Docker")
    ok, why = _cached("docker", _docker_ok, 60)
    if not ok:
        return _st("need", need=f"Each run gets its own container, and Docker does not answer: {why}.")
    return _st("on", last="The daemon answers")


REGISTRY: list[Connector] = [
    Connector("x", "read", "𝕏", "X", "through Pippin’s browser extension, in your own Chrome",
              "Reads your timeline and lists, and searches for what you’re into.", ["News daily"], _x),
    Connector("xiaohongshu", "read", "小", "Xiaohongshu", "through Agent Reach",
              "Searches notes for what you’re into. Xiaohongshu shows search only to someone logged in.", ["News daily"],
              _site("xiaohongshu")),
    Connector("bilibili", "read", "B", "Bilibili", "through Agent Reach, no login",
              "Searches videos for what you’re into and reads what they say.", ["News daily"], _site("bilibili")),
    Connector("youtube", "read", "▶", "YouTube", "through Agent Reach, no login",
              "Searches talks and paper reviews, and reads what the videos say, not only the title.", ["News daily"],
              _site("youtube")),
    Connector("reddit", "read", "r/", "Reddit", "through Agent Reach",
              "Searches the threads people argue in, and reads the subreddits you name in Sources.", ["News daily"],
              _site("reddit")),
    Connector("zotero", "know", "Z", "Zotero", "your Zotero account, or the Zotero app on this computer",
              "Brings your collections into the Library and projects, and files the papers you keep back into Zotero.",
              ["Library", "Projects", "Reader"], _zotero,
              ["zotero.save", "zotero.note", "zotero.annotate", "zotero.toread"]),
    Connector("obsidian", "know", "◆", "Obsidian", "a vault folder on this machine",
              "Reads the notes in your vault next to Pippin’s notes. They stay plain Markdown files where they are.",
              ["Notebook", "Reader"], _obsidian, ["obsidian.create", "obsidian.append"]),
    Connector("notion", "know", "N", "Notion", "an integration you make, and only the pages you share with it",
              "Your notes, both ways: the pages you share (a lab notebook, meeting notes, a reading list) show up in "
              "Notes, and notes you write in Pippin can go to a Notion page you choose.", ["Notes", "Chat", "Reader"],
              _notion, ["notion.write"]),
    Connector("extension", "know", "⧉", "Browser extension", "Chrome, on this computer",
              "Saves a page or a paper to the Library in one click, and lets Pip read X as you.",
              ["Library", "News daily"], _extension),
    Connector("overleaf", "write", "O", "Overleaf", "Overleaf’s Git integration",
              "Puts a run’s report, figures and bibliography into an Overleaf project.", ["Reports"], _overleaf,
              ["overleaf.cite", "overleaf.bib"]),
    Connector("feishu", "talk", "飞", "Feishu / Lark", "your team’s Feishu app",
              "Asks you what waits on you, sends progress, and takes typed or spoken replies.",
              ["Needs you", "Progress"], _chat("feishu")),
    Connector("wecom", "talk", "企", "WeCom", "a self-built WeCom app",
              "Decisions, progress and replies in WeCom.", ["Needs you", "Progress"], _chat("wecom")),
    Connector("slack", "talk", "#", "Slack", "a Slack app in your workspace",
              "Decisions, progress and replies in Slack.", ["Needs you", "Progress"], _chat("slack")),
    Connector("whatsapp", "talk", "W", "WhatsApp", "a WhatsApp Business number",
              "Decisions, progress and replies in WhatsApp.", ["Needs you", "Progress"], _chat("whatsapp")),
    Connector("openrouter", "run", "◎", "OpenRouter", "one key for Claude, GPT, Gemini and the rest",
              "The models Pip and the agents think with.", ["Everything"], _openrouter),
    Connector("ssh", "run", "⌁", "GPU machines and clusters", "set up in Environments, by talking to Pip",
              "Where runs can go besides this Mac: a GPU machine you reach with ssh, or your lab’s SLURM cluster.",
              ["Runs"], _ssh),
    Connector("agent_reach", "run", "AR", "Agent Reach", "an open-source tool on this computer, pinned to a tested version",
              "The tool behind Xiaohongshu, Bilibili, YouTube and Reddit. It runs here, in its own browser, and only "
              "reads.", ["Where Pip reads"], _agent_reach),
    Connector("claude", "run", "CC", "Claude Code", "installed on this computer",
              "Writes and runs the code in each run.", ["Runs"], _claude),
    Connector("docker", "run", "D", "Docker", "on this computer, for the environments that use it",
              "Gives each run on This Mac its own container. Needed only when a project runs in Docker.", ["Runs"],
              _docker),
]
BY_ID = {c.id: c for c in REGISTRY}


def state_of(user: Any, c: Connector) -> dict[str, Any]:
    try:
        return c.state(user)
    except Exception as exc:              # one connector failing to say its state never hides the others
        logger.warning("connectors: %s could not say its state", c.id, exc_info=True)
        return _st("need", need=f"Pippin could not check it ({type(exc).__name__}).")


def view(user: Any, only: str = "") -> dict[str, Any]:
    """Every connector with its state, the groups, and how many need the person."""
    rows = []
    for c in REGISTRY:
        if only and c.id != only:
            continue
        rows.append({"id": c.id, "group": c.group, "mark": c.mark, "name": c.name, "via": c.via, "what": c.what,
                     "used": c.used, "writes": c.writes, **state_of(user, c)})
    return {"groups": [{"id": g, "title": t, "note": n} for g, t, n in GROUPS], "connectors": rows,
            "needs": sum(1 for r in rows if r["state"] == "need"), "local": bool(getattr(user, "is_local", False)),
            "env_key": bool(os.environ.get("OPENROUTER_API_KEY"))}
