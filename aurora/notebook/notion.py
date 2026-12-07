"""Notes and Notion, both ways.

Reading: the pages people share with their Notion integration (a lab notebook, meeting notes, a reading list) show up
in Notes as "From Notion" cards: the title, the start of the page, where it sits in Notion, and a link to open it
there. They are read only here; you edit them in Notion. Pages are looked up with Notion's search, at most every
``EVERY`` seconds (in the background, by the memory loop, or when Notes asks and the copy is old) and when you press
Check now. A page with enough text is read into memory, like an Obsidian note, so Chat and the Reader can use it; when
it changes, its old version is retired.

Writing, as far as ``notion.write`` allows: a note of yours goes under the page you chose, made the first time and
replaced after. "When I do it" sends a note when you press Send to Notion; "Also on its own" sends it a little after
you change it. Pages Pippin made are not shown back as "From Notion".

The integration secret stays in ``auth/secrets`` (``kb.connect_notion``), like everything else Pippin keeps for you.
"""

from __future__ import annotations

import asyncio
import hashlib
import html as htmlmod
import json
import logging
import re
import time
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

from aurora.literature import kb

logger = logging.getLogger(__name__)

PREF_PAGES = "notion_pages"      # {"at", "pages": [...], "error"}: the shared pages, as last read
PREF_NOTES = "notion_notes"      # {note_id: {"at", "ref"}}: where each note went
PREF_READ = "notion_read"        # False: don't read shared pages (Connectors › Notion › Pages you shared)
EVERY = 2 * 3600                 # how often the shared pages are looked up again
MAX_PAGES = 50                   # pages kept (the last edited first)
BLOCKS = 60                      # blocks read from each page (its start: enough for a card and for memory)
EXCERPT = 320
MIN_CHARS = 200                  # shorter pages are not read into memory
WRITE_KEY = "notion.write"


# ---------------------------------------------------------------------------
# State


def _prefs() -> Any:
    from aurora.auth.store import auth_store
    return auth_store


def _token(owner: str) -> str:
    from aurora.auth.secrets import get_key
    return get_key(owner, "notion") or ""


def connected(owner: str) -> bool:
    s = kb.notion_settings(owner)
    return bool(s["token"] and s["page"])


def reading(owner: str) -> bool:
    return _prefs().get_pref(owner, PREF_READ, True) is not False


def set_reading(owner: str, on: bool) -> None:
    _prefs().set_pref(owner, PREF_READ, bool(on))
    if not on:
        forget(owner)


def cached(owner: str) -> dict[str, Any]:
    c = _prefs().get_pref(owner, PREF_PAGES, None) or {}
    return {"at": float(c.get("at") or 0), "pages": list(c.get("pages") or []), "error": str(c.get("error") or "")}


def _keep(owner: str, at: float, pages: list[dict[str, Any]], error: str = "") -> None:
    _prefs().set_pref(owner, PREF_PAGES, {"at": at, "pages": pages, "error": error})


def forget(owner: str) -> None:
    """Disconnected, or reading turned off: the pages go from Notes, and what memory read from them is retired."""
    from aurora.memory.store import mem_store
    for p in cached(owner)["pages"]:
        if p.get("source_id"):
            try:
                mem_store.retire_source(p["source_id"])
            except Exception:
                logger.info("retiring %s failed", p.get("source_id"), exc_info=True)
    _prefs().set_pref(owner, PREF_PAGES, None)


def sent(owner: str) -> dict[str, dict[str, Any]]:
    return dict(_prefs().get_pref(owner, PREF_NOTES, None) or {})


def _remember(owner: str, note_id: str, ref: str) -> None:
    s = sent(owner)
    s[note_id] = {"at": time.time(), "ref": ref}
    _prefs().set_pref(owner, PREF_NOTES, s)


def ours(owner: str) -> set[str]:
    """Pages Pippin made (notes and papers sent) and the page they go under: not shown back as "From Notion"."""
    out = {kb.notion_settings(owner)["page"]}
    out |= {v.get("ref", "") for v in sent(owner).values()}
    out |= {v.get("ref", "") for v in (kb._sent(owner).get("notion") or {}).values()}
    return {x.replace("-", "") for x in out if x}


def owners() -> list[str]:
    """Everyone with Notion connected who lets Pip read it."""
    rows = _prefs()._conn.execute("SELECT user_id FROM user_prefs WHERE key=?", (kb.PREF_NOTION,)).fetchall()
    return [r[0] for r in rows if connected(r[0]) and reading(r[0])]


def stale(owner: str) -> bool:
    return time.time() - cached(owner)["at"] >= EVERY


# ---------------------------------------------------------------------------
# Reading


def _plain(rich: list[dict[str, Any]] | None) -> str:
    return "".join(t.get("plain_text") or (t.get("text") or {}).get("content", "") for t in rich or [])


def _epoch(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def block_text(b: dict[str, Any]) -> str:
    """A block as a line of plain text ("" for blocks without text: images, dividers, child pages)."""
    kind = b.get("type", "")
    body = b.get(kind) or {}
    text = _plain(body.get("rich_text"))
    if kind == "to_do":
        return ("☑ " if body.get("checked") else "☐ ") + text
    if kind in ("bulleted_list_item", "numbered_list_item"):
        return "• " + text if text else ""
    if kind == "child_page":
        return ""
    return text


def _parent_of(p: dict[str, Any]) -> str:
    par = p.get("parent") or {}
    return str(par.get("page_id") or "").replace("-", "")


async def _search(c: Any, h: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cursor = None
    while len(out) < MAX_PAGES * 2:
        body: dict[str, Any] = {"filter": {"property": "object", "value": "page"}, "page_size": 100,
                                "sort": {"direction": "descending", "timestamp": "last_edited_time"}}
        if cursor:
            body["start_cursor"] = cursor
        r = await c.post(f"{kb.NOTION_API}/search", headers=h, json=body)
        kb._raise(r)
        d = r.json()
        out += [x for x in d.get("results", []) if x.get("object") == "page"]
        if not d.get("has_more"):
            break
        cursor = d.get("next_cursor")
    return out


async def _text_of(c: Any, h: dict[str, str], pid: str) -> str:
    r = await c.get(f"{kb.NOTION_API}/blocks/{pid}/children", headers=h, params={"page_size": BLOCKS})
    kb._raise(r)
    return "\n".join(t for t in (block_text(b) for b in r.json().get("results", [])) if t.strip())


async def fetch(owner: str) -> list[dict[str, Any]]:
    """The pages shared with the integration, the last edited first: what a card needs, and the text for memory.
    A page whose edit time has not changed keeps its text from last time."""
    import httpx
    token = _token(owner)
    if not token:
        raise ValueError("Connect Notion first")
    h = kb._headers(token)
    skip = ours(owner)
    before = {p["id"]: p for p in cached(owner)["pages"]}
    async with httpx.AsyncClient(timeout=30) as c:
        found = await _search(c, h)
        titles = {x["id"].replace("-", ""): kb._title_of(x) for x in found}
        parents = {x["id"].replace("-", ""): _parent_of(x) for x in found}
        pages: list[dict[str, Any]] = []
        for x in found:
            pid = x["id"].replace("-", "")
            if pid in skip or x.get("archived") or x.get("in_trash") or _parent_of(x) in skip:
                continue
            edited = x.get("last_edited_time", "")
            old = before.get(pid)
            if old and old.get("edited") == edited and "text" in old:
                text = old["text"]
            else:
                try:
                    text = await _text_of(c, h, pid)
                except Exception:
                    logger.info("reading Notion page %s failed", pid, exc_info=True)
                    text = (old or {}).get("text", "")
            path, up, seen = [], parents.get(pid, ""), {pid}
            while up and up in titles and up not in seen and len(path) < 4:
                path.insert(0, titles[up] or "Untitled")
                seen.add(up)
                up = parents.get(up, "")
            title = titles[pid] or "Untitled"
            pages.append({"id": pid, "title": title, "url": x.get("url") or f"https://www.notion.so/{pid}",
                          "edited": edited, "at": _epoch(edited), "path": " / ".join([*path, title]),
                          "excerpt": _excerpt(text), "text": text[:20_000],
                          "digest": (old or {}).get("digest", ""), "source_id": (old or {}).get("source_id", "")})
            if len(pages) >= MAX_PAGES:
                break
    return pages


def _excerpt(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return t if len(t) <= EXCERPT else t[:EXCERPT].rsplit(" ", 1)[0] + "…"


def _into_memory(access: Any, models: dict[str, str], owner: str, pages: list[dict[str, Any]],
                 gone: list[dict[str, Any]]) -> int:
    """New and changed pages with enough text are read into memory (the old version retired); pages no longer
    shared are retired. Returns how many were read."""
    from aurora.memory import ingest
    from aurora.memory.store import mem_store
    read = 0
    for p in pages:
        digest = hashlib.sha256(p["text"].encode()).hexdigest()
        if digest == p.get("digest"):
            continue
        if p.get("source_id"):
            mem_store.retire_source(p["source_id"])
            p["source_id"] = ""
        if len(p["text"].strip()) >= MIN_CHARS:
            p["source_id"] = ingest.start(access, models, owner, url=p["url"], text=p["text"], title=p["title"],
                                          via="notion")["source_id"]
            read += 1
        p["digest"] = digest
    for p in gone:
        if p.get("source_id"):
            mem_store.retire_source(p["source_id"])
    return read


_running: set[str] = set()


async def refresh(owner: str, *, access: Any = None, models: dict[str, str] | None = None) -> dict[str, Any]:
    """Look the shared pages up again now. Memory reads them when *access* is given (a model to read with)."""
    if owner in _running:
        return cached(owner)
    _running.add(owner)
    try:
        before = cached(owner)
        try:
            pages = await fetch(owner)
        except Exception as exc:
            logger.info("reading Notion for %s failed", owner, exc_info=True)
            _keep(owner, time.time(), before["pages"], str(exc)[:300] or "Notion did not answer")
            return cached(owner)
        if access is None:
            try:
                from aurora.memory.follow import _access_of
                access, models = _access_of(owner)
            except Exception:
                access = None          # no model key: the pages show, memory reads them later
        if access is not None:
            ids = {p["id"] for p in pages}
            try:
                _into_memory(access, models or {}, owner, pages, [p for p in before["pages"] if p["id"] not in ids])
            except Exception:
                logger.info("reading Notion pages into memory for %s failed", owner, exc_info=True)
        _keep(owner, time.time(), pages)
        return cached(owner)
    finally:
        _running.discard(owner)


_bg: set[asyncio.Task] = set()


def refresh_soon(owner: str) -> bool:
    """When Notes asks and the copy is old: look again in the background (the old copy shows meanwhile)."""
    if owner in _running or not connected(owner) or not reading(owner) or not stale(owner):
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    task = loop.create_task(refresh(owner))
    _bg.add(task)
    task.add_done_callback(_bg.discard)
    return True


async def tick() -> None:
    """From the memory loop: everyone whose copy is old."""
    for owner in owners():
        if stale(owner):
            await refresh(owner)


# ---------------------------------------------------------------------------
# Links: to projects and runs by name, to papers in the Library by arXiv ID or DOI

ARXIV = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:\s*)(\d{4}\.\d{4,5})", re.I)
DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)])")


def _has(text: str, name: str) -> bool:
    name = name.strip().lower()
    return len(name) >= 4 and re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text) is not None


def links(page: dict[str, Any], projects: list[dict[str, Any]]) -> dict[str, Any]:
    """What a page is about, as far as its title and text name it: a project, a run of it, papers in the Library."""
    text = f"{page.get('title', '')}\n{page.get('path', '')}\n{page.get('text', '')}".lower()
    cid, run = "", None
    for p in projects:
        if p.get("example"):
            continue
        for r in p.get("runs") or []:
            if _has(text, r.get("name") or ""):
                cid, run = p["campaign_id"], {"campaign_id": p["campaign_id"], "run_id": r["run_id"], "name": r["name"]}
                break
        if run:
            break
        if not cid and _has(text, p.get("name") or ""):
            cid = p["campaign_id"]
    papers = []
    raw = f"{page.get('text', '')}"
    ids = {("arxiv", m) for m in ARXIV.findall(raw)} | {("doi", m.lower()) for m in DOI.findall(raw)}
    if ids:
        try:
            from aurora.literature.library import library
            for kind, v in sorted(ids)[:20]:
                col = "arxiv_id" if kind == "arxiv" else "lower(doi)"
                for row in library._all(f"SELECT paper_id, data FROM lit_papers WHERE {col}=?", (v,))[:1]:
                    papers.append({"paper_id": row["paper_id"], "title": (json.loads(row["data"]).get("title") or v)[:200]})
        except Exception:
            logger.info("linking Notion page to papers failed", exc_info=True)
    return {"campaign_id": cid, "run": run, "papers": papers[:5]}


def view(owner: str, projects: list[dict[str, Any]]) -> dict[str, Any]:
    """For Notes: the state, the pages (without their full text), and which notes went where."""
    s = kb.notion_settings(owner)
    from aurora.auth.writes import level
    c = cached(owner) if reading(owner) else {"at": 0, "pages": [], "error": ""}
    pages = [{k: p[k] for k in ("id", "title", "url", "at", "path", "excerpt")} | links(p, projects) for p in c["pages"]]
    return {"connected": connected(owner), "reading": reading(owner), "level": level(owner, WRITE_KEY),
            "where": s["page_title"], "pages": pages, "at": c["at"], "error": c["error"],
            "checking": owner in _running, "sent": {k: v["at"] for k, v in sent(owner).items()}}


# ---------------------------------------------------------------------------
# Writing: a note as a page under the chosen page


class _Blocks(HTMLParser):
    """The note editor's HTML as Notion blocks: headings, paragraphs, list items, quotes, code; bold, italic, code
    and links inside them."""

    KIND = {"h1": "heading_2", "h2": "heading_2", "h3": "heading_3", "h4": "heading_3", "p": "paragraph",
            "li": "bulleted_list_item", "blockquote": "quote", "pre": "code"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[dict[str, Any]] = []
        self.kind = ""
        self.rich: list[dict[str, Any]] = []
        self.marks: list[str] = []
        self.href = ""
        self.lists: list[str] = []
        self.todo: bool | None = None

    def _flush(self) -> None:
        rich = [r for r in self.rich if r["text"]["content"]]
        while rich and not rich[-1]["text"]["content"].strip():
            rich.pop()
        if rich and any(r["text"]["content"].strip() for r in rich):
            kind = self.kind or "paragraph"
            if kind == "bulleted_list_item" and self.lists and self.lists[-1] == "ol":
                kind = "numbered_list_item"
            body: dict[str, Any] = {"rich_text": rich[:100]}
            if self.todo is not None:
                kind, body["checked"] = "to_do", self.todo
            if kind == "code":
                body["language"] = "plain text"
            self.out.append({"object": "block", "type": kind, kind: body})
        self.rich, self.todo = [], None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag in ("ul", "ol"):
            self._flush()
            self.lists.append(tag)
        elif tag in self.KIND:
            if not (tag == "p" and self.kind in ("bulleted_list_item", "quote")):
                self._flush()
                self.kind = self.KIND[tag]
        elif tag == "input" and a.get("type") == "checkbox":
            self.todo = "checked" in a
        elif tag == "br":
            self._text("\n")
        elif tag in ("b", "strong", "i", "em", "code", "s", "u"):
            self.marks.append(tag)
        elif tag == "a":
            self.href = a.get("href") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
            self.kind = ""
        elif tag in self.KIND:
            if tag == "p" and self.kind in ("bulleted_list_item", "quote"):
                if self.kind == "quote":
                    self._text("\n")
                return
            self._flush()
            self.kind = ""
        elif tag in ("b", "strong", "i", "em", "code", "s", "u") and tag in self.marks:
            self.marks.remove(tag)
        elif tag == "a":
            self.href = ""

    def _text(self, data: str) -> None:
        ann = {}
        if {"b", "strong"} & set(self.marks):
            ann["bold"] = True
        if {"i", "em"} & set(self.marks):
            ann["italic"] = True
        if "code" in self.marks and self.kind != "code":
            ann["code"] = True
        if "s" in self.marks:
            ann["strikethrough"] = True
        if "u" in self.marks:
            ann["underline"] = True
        for i in range(0, len(data), 2000):
            piece: dict[str, Any] = {"type": "text", "text": {"content": data[i:i + 2000]}}
            if self.href.startswith("http"):
                piece["text"]["link"] = {"url": self.href}
            if ann:
                piece["annotations"] = ann
            self.rich.append(piece)

    def handle_data(self, data: str) -> None:
        if not self.kind and not data.strip():
            return
        if self.kind != "code":
            data = re.sub(r"\s+", " ", data)
        self._text(data)

    def close(self) -> None:
        super().close()
        self._flush()


def html_blocks(html: str, text: str = "") -> list[dict[str, Any]]:
    """A note's body as Notion blocks (its plain text, one paragraph a line, when it has no HTML)."""
    if html.strip():
        p = _Blocks()
        p.feed(html)
        p.close()
        if p.out:
            return p.out
    return [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": kb._rich(line)}}
            for line in (text or htmlmod.unescape(re.sub(r"<[^>]+>", "\n", html))).splitlines() if line.strip()]


async def send_note(owner: str, note_id: str) -> dict[str, Any]:
    """Send a note to Notion now: made under the chosen page the first time, replaced after."""
    from aurora.auth.writes import write_log
    from aurora.notebook.store import nb_store
    s = kb.notion_settings(owner)
    token = _token(owner)
    if not token or not s["page"]:
        raise ValueError("Connect Notion first")
    n = nb_store.note(note_id)
    if n is None or n["owner"] != owner:
        raise LookupError("no such note")
    ref = (sent(owner).get(note_id) or {}).get("ref", "")
    page, created = await kb.put_page(token, s["page"], ref, n["title"] or "Untitled", html_blocks(n["html"], n["text"]), "📝")
    _remember(owner, note_id, page)
    write_log.record(owner, WRITE_KEY, {"note_id": note_id, "page": page, "created": created})
    return {"note_id": note_id, "page": page, "where": f"https://www.notion.so/{page}", "created": created,
            "under": s["page_title"]}


_pending: dict[tuple[str, str], asyncio.TimerHandle] = {}
_tasks: set[asyncio.Task] = set()
DELAY = 20.0


def soon(owner: str, note_id: str) -> bool:
    """After a note changes, when Notion is set to write on its own: send it a little later (once, however many
    saves come in between)."""
    from aurora.auth.writes import allowed
    if not allowed(owner, WRITE_KEY, background=True) or not connected(owner):
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    key = (owner, note_id)
    if key in _pending:
        _pending[key].cancel()

    def fire() -> None:
        _pending.pop(key, None)

        async def go() -> None:
            try:
                await send_note(owner, note_id)
            except Exception:
                logger.warning("sending note %s to Notion failed", note_id, exc_info=True)
        task = loop.create_task(go())
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)

    _pending[key] = loop.call_later(DELAY, fire)
    return True
