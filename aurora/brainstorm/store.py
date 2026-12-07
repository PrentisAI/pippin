"""Brainstorm spaces: conversations, idea cards and how they relate, with who may see what.

A **space** is a project (its ID) or a person's own global space (``user:<id>``). In it:

* **chats** (brainstorms): a conversation of a person with the Skeptic, Methods and the Librarian,
  private to its owner until they share it with the project;
* **cards**: ideas, questions, evidence (a paper or a run's result) and notes, each private to its
  author or shared with the project;
* **links** between cards: evidence *supports* or *challenges* an idea, a question asks about it,
  an idea *builds on* another;
* **messages**, some of them meant for one person only (an agent asking before it uses their
  private material in a shared conversation);
* a conversation's **guide**: where the Mentor's guided questioning stands (see ``mentor.py``), and the
  **insights** of the research plan it builds, each from the researcher's own words or marked as the AI's.

Nobody else sees a private chat or card, project owners and admins included.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

CARD_TYPES = ("idea", "question", "material", "note")
RELATIONS = ("supports", "challenges", "builds on", "asks about", "related")
VISIBILITY = ("private", "project")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bs_chats (
    chat_id    TEXT PRIMARY KEY,
    space      TEXT NOT NULL,
    owner      TEXT NOT NULL,
    title      TEXT NOT NULL,
    vis        TEXT NOT NULL DEFAULT 'private',
    run_id     TEXT NOT NULL DEFAULT '',          -- a live round table's run
    focus      TEXT NOT NULL DEFAULT '',          -- the idea the conversation is about
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_chats_space ON bs_chats(space, updated_at);
CREATE TABLE IF NOT EXISTS bs_messages (
    msg_id     TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL,
    who        TEXT NOT NULL,                     -- a user ID, or Skeptic | Methods | Librarian | a seat
    kind       TEXT NOT NULL DEFAULT 'text',      -- text | consent | system
    text       TEXT NOT NULL DEFAULT '',
    steps      TEXT NOT NULL DEFAULT '[]',
    effects    TEXT NOT NULL DEFAULT '[]',        -- [[what, card_id], ...]
    only_for   TEXT NOT NULL DEFAULT '',          -- shown to this user only
    consent    TEXT NOT NULL DEFAULT '',          -- the card a consent message asks about
    decided    TEXT NOT NULL DEFAULT '',
    pending    INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_messages_chat ON bs_messages(chat_id, created_at);
CREATE TABLE IF NOT EXISTS bs_cards (
    card_id     TEXT PRIMARY KEY,
    space       TEXT NOT NULL,
    owner       TEXT NOT NULL,
    type        TEXT NOT NULL,
    text        TEXT NOT NULL,
    stand       TEXT NOT NULL DEFAULT '',          -- one sentence: where the idea stands
    by          TEXT NOT NULL DEFAULT '',          -- who made it (a user ID or an agent)
    vis         TEXT NOT NULL DEFAULT 'private',
    answer      TEXT NOT NULL DEFAULT '',
    answered_by TEXT NOT NULL DEFAULT '',
    paper_id    TEXT NOT NULL DEFAULT '',
    run_id      TEXT NOT NULL DEFAULT '',
    chat_id     TEXT NOT NULL DEFAULT '',
    live        INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_cards_space ON bs_cards(space);
CREATE TABLE IF NOT EXISTS bs_suggestions (   -- what an agent brings up on its own ("What's new")
    sug_id     TEXT PRIMARY KEY,
    space      TEXT NOT NULL,
    owner      TEXT NOT NULL,                     -- the person it is for
    by         TEXT NOT NULL,
    kind       TEXT NOT NULL,                     -- open | evidence | combine | caveat
    short      TEXT NOT NULL,
    act        TEXT NOT NULL,
    cards      TEXT NOT NULL DEFAULT '[]',
    paper_id   TEXT NOT NULL DEFAULT '',
    rel        TEXT NOT NULL DEFAULT '',
    state      TEXT NOT NULL DEFAULT '',          -- '' | done | dismissed
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_suggestions_space ON bs_suggestions(space, owner, created_at);
CREATE TABLE IF NOT EXISTS bs_insights (     -- the research plan a guided conversation builds
    insight_id TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL,
    space      TEXT NOT NULL,
    owner      TEXT NOT NULL,
    section    TEXT NOT NULL,                     -- question | method | evidence | limits | contribution
    text       TEXT NOT NULL,
    quote      TEXT NOT NULL DEFAULT '',          -- the researcher's words it came from
    msg_id     TEXT NOT NULL DEFAULT '',          -- their message
    origin     TEXT NOT NULL DEFAULT 'you',       -- you | ai (an AI-generated starting point the researcher took)
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_insights_chat ON bs_insights(chat_id, created_at);
CREATE TABLE IF NOT EXISTS bs_versions (     -- an idea's versions: who wrote each, and how much of it is the researcher's
    version_id TEXT PRIMARY KEY,
    card_id    TEXT NOT NULL,
    n          INTEGER NOT NULL,
    text       TEXT NOT NULL,
    origin     TEXT NOT NULL,                     -- you | ai | edited (an AI draft the researcher changed)
    share      REAL NOT NULL DEFAULT 1,           -- how much of the text is the researcher's own (0 to 1)
    by         TEXT NOT NULL DEFAULT '',          -- the researcher, or the agent whose draft it was
    chat_id    TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_versions_card ON bs_versions(card_id, n);
CREATE TABLE IF NOT EXISTS bs_moves (         -- what happened in ideation, kept for evaluation (not shown)
    move_id    TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL,
    space      TEXT NOT NULL,
    kind       TEXT NOT NULL,                     -- stimulus | drafts | taken | versions | chosen | edited | depth
    data       TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_moves_chat ON bs_moves(chat_id, created_at);
CREATE TABLE IF NOT EXISTS bs_merges (        -- what was brought back from a side chat, and where (a merge, in git words)
    merge_id   TEXT PRIMARY KEY,
    branch     TEXT NOT NULL,                     -- the side chat it came from
    into_chat  TEXT NOT NULL,                     -- the chat it went to
    upto       TEXT NOT NULL,                     -- the side chat's last message it covers
    mode       TEXT NOT NULL,                     -- summary | whole | pick (one message: a cherry-pick)
    items      TEXT NOT NULL DEFAULT '[]',        -- the side chat's messages it carries (whole, pick)
    card       TEXT NOT NULL,                     -- the message in the target that shows it
    followup   TEXT NOT NULL DEFAULT '',          -- Pip picking the earlier question back up, after it
    removed    INTEGER NOT NULL DEFAULT 0,        -- taken out again (Remove); kept so Undo can put it back
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS bs_merges_branch ON bs_merges(branch, created_at);
CREATE INDEX IF NOT EXISTS bs_merges_into ON bs_merges(into_chat, created_at);
CREATE TABLE IF NOT EXISTS bs_links (
    from_card TEXT NOT NULL,
    to_card   TEXT NOT NULL,
    rel       TEXT NOT NULL,
    PRIMARY KEY (from_card, to_card, rel)
);
"""


def _new(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class BrainstormStore:
    def __init__(self, data_dir: str | Path | None = None) -> None:
        if data_dir is None:
            from aurora.paths import aurora_home
            data_dir = aurora_home()
        self._conn = sqlite3.connect(str(Path(data_dir) / "aurora.db"), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(bs_messages)")}
        if "attachments" not in cols:        # papers and files given with a message
            self._conn.execute("ALTER TABLE bs_messages ADD COLUMN attachments TEXT NOT NULL DEFAULT '[]'")
        if "widget" not in cols:             # something to act on in the message: a proposal, a step of a map, options
            self._conn.execute("ALTER TABLE bs_messages ADD COLUMN widget TEXT NOT NULL DEFAULT ''")
        chat_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(bs_chats)")}
        if "status" not in chat_cols:
            self._conn.execute("ALTER TABLE bs_chats ADD COLUMN status TEXT NOT NULL DEFAULT ''")   # a live meeting's
        if "guide" not in chat_cols:        # the Mentor's guided questioning in this conversation
            self._conn.execute("ALTER TABLE bs_chats ADD COLUMN guide TEXT NOT NULL DEFAULT '{}'")
        # who leads (me: the researcher | pippin: the agents), a tangent's parent and the message it branched at,
        # and how much the agents question the researcher unasked (see lead.py)
        # the Chat module's conversations (kind ``chat``): the project one is linked to (or none), a side chat hidden
        # from the lists, and where its things are brought back to when not where it started
        for col, default in (("lead", "'me'"), ("parent", "''"), ("branch_at", "''"), ("friction", "'{}'"),
                             ("kind", "''"), ("project", "''"), ("hidden", "''"), ("bring_to", "''")):
            if col not in chat_cols:
                self._conn.execute(f"ALTER TABLE bs_chats ADD COLUMN {col} TEXT NOT NULL DEFAULT {default}")
        card_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(bs_cards)")}
        # material from the feed that is not a paper (a post, a blog); a claim from the researcher's memory
        for col in ("source", "url", "unit_id"):
            if col not in card_cols:
                self._conn.execute(f"ALTER TABLE bs_cards ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        self._conn.commit()
        self._lock = threading.RLock()
        self._presence: dict[str, dict[str, float]] = {}      # chat -> {user: last seen}

    def close(self) -> None:
        self._conn.close()

    def _x(self, sql: str, args: tuple = ()) -> None:
        with self._lock:
            self._conn.execute(sql, args)
            self._conn.commit()

    def _all(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    # ------------------------------------------------------------------ chats

    def new_chat(self, space: str, owner: str, title: str, vis: str = "private", run_id: str = "",
                 kind: str = "") -> dict[str, Any]:
        now = time.time()
        cid = _new("b")
        self._x("INSERT INTO bs_chats (chat_id, space, owner, title, vis, run_id, kind, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (cid, space, owner, title[:200], vis, run_id, kind, now, now))
        return self.chat(cid)  # type: ignore[return-value]

    @staticmethod
    def _chat(r: dict[str, Any]) -> dict[str, Any]:
        r["guide"] = json.loads(r.get("guide") or "{}")
        r["friction"] = json.loads(r.get("friction") or "{}")
        r["lead"] = r.get("lead") or "me"
        r["hidden"] = bool(r.get("hidden"))
        return r

    def chat(self, chat_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_chats WHERE chat_id=?", (chat_id,))
        return self._chat(rows[0]) if rows else None

    def chats(self, space: str) -> list[dict[str, Any]]:
        return [self._chat(r) for r in self._all("SELECT * FROM bs_chats WHERE space=? ORDER BY updated_at DESC", (space,))]

    def chat_for_run(self, run_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_chats WHERE run_id=?", (run_id,))
        return self._chat(rows[0]) if rows else None

    def set_guide(self, chat_id: str, guide: dict[str, Any]) -> None:
        self._x("UPDATE bs_chats SET guide=? WHERE chat_id=?", (json.dumps(guide), chat_id))

    def set_friction(self, chat_id: str, friction: dict[str, Any]) -> None:
        self._x("UPDATE bs_chats SET friction=? WHERE chat_id=?", (json.dumps(friction), chat_id))

    def branches(self, chat_id: str) -> list[dict[str, Any]]:
        """The tangents opened from a conversation."""
        return [self._chat(r) for r in self._all("SELECT * FROM bs_chats WHERE parent=? ORDER BY created_at", (chat_id,))]

    def context(self, chat_id: str, limit: int = 500) -> list[dict[str, Any]]:
        """The conversation as the agents see it: a tangent's own messages after its parent's, up to the message it
        branched at (and so on up, for a tangent of a tangent). What was brought back from a side chat reads as text;
        what was taken out again is left out."""
        return [self._readable(m) for m in self.inherited(chat_id, limit) + self.shown(chat_id, limit=limit)][-limit:]

    def inherited(self, chat_id: str, limit: int = 500) -> list[dict[str, Any]]:
        """The conversation a side chat grew from: every chat above it up to the message it started from (that message
        included), the main chat first. Each message carries ``_chat`` (the chat it is in)."""
        ch = self.chat(chat_id)
        seen = {chat_id}
        before: list[dict[str, Any]] = []
        while ch is not None and ch.get("parent") and ch["parent"] not in seen:
            seen.add(ch["parent"])
            msgs = self.shown(ch["parent"], limit=limit)
            k = next((i for i, m in enumerate(msgs) if m["msg_id"] == ch.get("branch_at")), None)
            if k is None:       # the message is gone: by time, as before
                at = self.message(ch.get("branch_at") or "")
                upto = at["created_at"] if at else float("inf")
                part = [m for m in msgs if m["created_at"] <= upto]
            else:
                part = msgs[:k + 1]
            before = [{**m, "_chat": ch["parent"]} for m in part] + before
            ch = self.chat(ch["parent"])
        return before

    def shown(self, chat_id: str, viewer: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        """A chat's messages without the brought-back cards that were taken out again."""
        return [m for m in self.messages(chat_id, viewer=viewer, limit=limit)
                if not (m["kind"] == "merge" and (m.get("widget") or {}).get("removed"))]

    def _readable(self, m: dict[str, Any]) -> dict[str, Any]:
        """A brought-back card as the agents read it: what came back, from where."""
        if m["kind"] != "merge":
            return m
        w = m.get("widget") or {}
        title = w.get("title") or "a side chat"
        if w.get("mode") == "summary":
            body = m["text"]
        else:
            parts = []
            for mid in w.get("items") or []:
                x = self.message(mid)
                if x is not None and x["kind"] == "merge":
                    parts.append(self._readable(x)["text"])
                elif x is not None and x["text"]:
                    who = "Pip" if x["who"] == "Pip" else "The researcher"
                    parts.append(f"{who}: {x['text']}")
            body = "\n".join(parts)
        return {**m, "kind": "text", "text": f"(Brought back from the side chat “{title}”)\n{body}"}

    def update_chat(self, chat_id: str, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("title", "vis", "focus", "status", "lead", "parent", "branch_at",
                                                             "kind", "project", "hidden", "bring_to")}
        if "hidden" in allowed:
            allowed["hidden"] = "1" if allowed["hidden"] else ""
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self._x(f"UPDATE bs_chats SET {sets}, updated_at=? WHERE chat_id=?", (*allowed.values(), time.time(), chat_id))

    # ------------------------------------------------------------------ side chats: the tree, and bringing back

    def root_of(self, chat_id: str) -> str:
        ch, seen = self.chat(chat_id), {chat_id}
        while ch is not None and ch.get("parent") and ch["parent"] not in seen:
            seen.add(ch["parent"])
            nxt = self.chat(ch["parent"])
            if nxt is None:
                break
            ch = nxt
        return ch["chat_id"] if ch else chat_id

    def tree(self, root: str) -> list[dict[str, Any]]:
        """A chat and every side chat under it, at any depth (the root first)."""
        out, todo, seen = [], [root], set()
        while todo:
            cid = todo.pop(0)
            if cid in seen:
                continue
            seen.add(cid)
            ch = self.chat(cid)
            if ch is None:
                continue
            out.append(ch)
            todo += [b["chat_id"] for b in self.branches(cid)]
        return out

    def add_merge(self, branch: str, into: str, upto: str, mode: str, card: str, items: list[str] | None = None,
                  followup: str = "") -> dict[str, Any]:
        mid = _new("g")
        self._x("INSERT INTO bs_merges (merge_id, branch, into_chat, upto, mode, items, card, followup, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (mid, branch, into, upto, mode, json.dumps(items or []), card, followup,
                                               time.time()))
        return self.merge(mid)  # type: ignore[return-value]

    @staticmethod
    def _merge(r: dict[str, Any]) -> dict[str, Any]:
        r["items"] = json.loads(r["items"])
        r["removed"] = bool(r["removed"])
        r["into"] = r.pop("into_chat")
        return r

    def merge(self, merge_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_merges WHERE merge_id=?", (merge_id,))
        return self._merge(rows[0]) if rows else None

    def merges(self, branch: str = "", *, card: str = "", into: str = "", active: bool = True) -> list[dict[str, Any]]:
        where, args = [], []
        for col, v in (("branch", branch), ("card", card), ("into_chat", into)):
            if v:
                where.append(f"{col}=?")
                args.append(v)
        if active:
            where.append("removed=0")
        sql = "SELECT * FROM bs_merges" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY created_at"
        return [self._merge(r) for r in self._all(sql, tuple(args))]

    def set_merge(self, merge_id: str, **fields: Any) -> None:
        cols = {}
        for k, v in fields.items():
            if k == "items":
                cols["items"] = json.dumps(v)
            elif k == "removed":
                cols["removed"] = int(bool(v))
            elif k in ("upto", "followup"):
                cols[k] = v
        if cols:
            self._x(f"UPDATE bs_merges SET {', '.join(f'{k}=?' for k in cols)} WHERE merge_id=?", (*cols.values(), merge_id))

    def drop_merge(self, merge_id: str) -> None:
        self._x("DELETE FROM bs_merges WHERE merge_id=?", (merge_id,))

    def delete_message(self, msg_id: str) -> None:
        self._x("DELETE FROM bs_messages WHERE msg_id=?", (msg_id,))

    def delete_chat(self, chat_id: str) -> None:
        with self._lock:
            self._x("DELETE FROM bs_messages WHERE chat_id=?", (chat_id,))
            self._x("DELETE FROM bs_insights WHERE chat_id=?", (chat_id,))
            self._x("DELETE FROM bs_chats WHERE chat_id=?", (chat_id,))
            # its tangents stay, as conversations of their own
            self._x("UPDATE bs_chats SET parent='', branch_at='' WHERE parent=?", (chat_id,))

    # ------------------------------------------------------------------ messages

    def add_message(self, chat_id: str, who: str, text: str = "", *, kind: str = "text", steps: list[str] | None = None,
                    effects: list[list[str]] | None = None, only_for: str = "", consent: str = "",
                    pending: bool = False, attachments: list[dict[str, Any]] | None = None,
                    widget: dict[str, Any] | None = None) -> dict[str, Any]:
        mid = _new("m")
        now = time.time()
        with self._lock:
            self._x("INSERT INTO bs_messages (msg_id, chat_id, who, kind, text, steps, effects, only_for, consent, "
                    "pending, created_at, attachments, widget) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, chat_id, who, kind, text, json.dumps(steps or []), json.dumps(effects or []), only_for,
                     consent, int(pending), now, json.dumps(attachments or []), json.dumps(widget) if widget else ""))
            self._x("UPDATE bs_chats SET updated_at=? WHERE chat_id=?", (now, chat_id))
        return self.message(mid)  # type: ignore[return-value]

    def message(self, msg_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_messages WHERE msg_id=?", (msg_id,))
        return self._msg(rows[0]) if rows else None

    @staticmethod
    def _msg(r: dict[str, Any]) -> dict[str, Any]:
        r["steps"], r["effects"], r["pending"] = json.loads(r["steps"]), json.loads(r["effects"]), bool(r["pending"])
        r["attachments"] = json.loads(r.get("attachments") or "[]")
        r["widget"] = json.loads(r["widget"]) if r.get("widget") else None
        return r

    def update_message(self, msg_id: str, **fields: Any) -> None:
        cols = {}
        for k, v in fields.items():
            if k in ("steps", "effects"):
                cols[k] = json.dumps(v)
            elif k == "widget":
                cols[k] = json.dumps(v) if v else ""
            elif k == "pending":
                cols[k] = int(v)
            elif k in ("text", "decided"):
                cols[k] = v
        if cols:
            self._x(f"UPDATE bs_messages SET {', '.join(f'{k}=?' for k in cols)} WHERE msg_id=?", (*cols.values(), msg_id))

    def messages(self, chat_id: str, viewer: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM bs_messages WHERE chat_id=? ORDER BY created_at LIMIT ?", (chat_id, limit))
        return [self._msg(r) for r in rows if viewer is None or not r["only_for"] or r["only_for"] == viewer]

    # ------------------------------------------------------------------ cards

    def add_card(self, space: str, owner: str, type_: str, text: str, *, by: str = "", vis: str = "private",
                 stand: str = "", paper_id: str = "", run_id: str = "", chat_id: str = "", live: bool = False,
                 source: str = "", url: str = "", unit_id: str = "") -> dict[str, Any]:
        if type_ not in CARD_TYPES:
            raise ValueError(f"type must be one of {CARD_TYPES}")
        cid = _new("c")
        now = time.time()
        self._x("INSERT INTO bs_cards (card_id, space, owner, type, text, stand, by, vis, paper_id, run_id, chat_id, "
                "live, source, url, unit_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, space, owner, type_, text.strip()[:4000], stand[:600], by or owner, vis, paper_id, run_id,
                 chat_id, int(live), source[:200], url[:1000], unit_id, now, now))
        return self.card(cid)  # type: ignore[return-value]

    def card(self, card_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_cards WHERE card_id=?", (card_id,))
        return rows[0] if rows else None

    def cards(self, space: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM bs_cards WHERE space=? ORDER BY created_at", (space,))

    def update_card(self, card_id: str, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("text", "stand", "vis", "answer", "answered_by")}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self._x(f"UPDATE bs_cards SET {sets}, updated_at=? WHERE card_id=?", (*allowed.values(), time.time(), card_id))

    def delete_card(self, card_id: str) -> None:
        with self._lock:
            self._x("DELETE FROM bs_versions WHERE card_id=?", (card_id,))
            self._x("DELETE FROM bs_links WHERE from_card=? OR to_card=?", (card_id, card_id))
            self._x("DELETE FROM bs_cards WHERE card_id=?", (card_id,))

    def link(self, from_card: str, to_card: str, rel: str) -> None:
        if rel not in RELATIONS:
            raise ValueError(f"rel must be one of {RELATIONS}")
        self._x("INSERT OR IGNORE INTO bs_links (from_card, to_card, rel) VALUES (?,?,?)", (from_card, to_card, rel))

    def links(self, card_ids: set[str]) -> list[dict[str, Any]]:
        if not card_ids:
            return []
        rows = self._all("SELECT * FROM bs_links")
        return [r for r in rows if r["from_card"] in card_ids and r["to_card"] in card_ids]

    def unlink(self, from_card: str, to_card: str, rel: str | None = None) -> None:
        if rel:
            self._x("DELETE FROM bs_links WHERE from_card=? AND to_card=? AND rel=?", (from_card, to_card, rel))
        else:
            self._x("DELETE FROM bs_links WHERE from_card=? AND to_card=?", (from_card, to_card))

    def move_card(self, card_id: str, space: str, vis: str) -> list[str]:
        """Move a card (and the cards that hang only on it: evidence, questions) to another space."""
        moved = [card_id]
        with self._lock:
            for lk in self._all("SELECT * FROM bs_links WHERE to_card=?", (card_id,)):
                src = self.card(lk["from_card"])
                if src and src["type"] in ("material", "question", "note") and \
                        not self._all("SELECT 1 FROM bs_links WHERE from_card=? AND to_card!=?", (src["card_id"], card_id)):
                    moved.append(src["card_id"])
            # links to cards that stay behind are dropped
            for cid in moved:
                for lk in self._all("SELECT * FROM bs_links WHERE from_card=? OR to_card=?", (cid, cid)):
                    if lk["from_card"] not in moved or lk["to_card"] not in moved:
                        self.unlink(lk["from_card"], lk["to_card"], lk["rel"])
            for cid in moved:
                self._x("UPDATE bs_cards SET space=?, vis=?, updated_at=? WHERE card_id=?", (space, vis, time.time(), cid))
        return moved

    def thread_counts(self, card_ids: set[str]) -> dict[str, int]:
        rows = self._all("SELECT chat_id, COUNT(*) AS n FROM bs_messages WHERE chat_id LIKE 'card:%' GROUP BY chat_id")
        return {r["chat_id"][5:]: r["n"] for r in rows if r["chat_id"][5:] in card_ids}

    # ------------------------------------------------------------------ an idea's versions, and the moves

    def add_version(self, card_id: str, text: str, origin: str, *, share: float = 1.0, by: str = "",
                    chat_id: str = "") -> dict[str, Any]:
        vid = _new("v")
        with self._lock:
            n = (self._all("SELECT MAX(n) AS n FROM bs_versions WHERE card_id=?", (card_id,))[0]["n"] or 0) + 1
            self._x("INSERT INTO bs_versions (version_id, card_id, n, text, origin, share, by, chat_id, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (vid, card_id, n, text.strip()[:4000], origin,
                                                   max(0.0, min(1.0, share)), by, chat_id, time.time()))
        return self._all("SELECT * FROM bs_versions WHERE version_id=?", (vid,))[0]

    def versions(self, card_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM bs_versions WHERE card_id=? ORDER BY n", (card_id,))

    def add_move(self, chat_id: str, space: str, kind: str, data: dict[str, Any] | None = None) -> None:
        self._x("INSERT INTO bs_moves (move_id, chat_id, space, kind, data, created_at) VALUES (?,?,?,?,?,?)",
                (_new("mv"), chat_id, space, kind, json.dumps(data or {}), time.time()))

    def moves(self, *, chat_id: str = "", space: str = "") -> list[dict[str, Any]]:
        if chat_id:
            rows = self._all("SELECT * FROM bs_moves WHERE chat_id=? ORDER BY created_at", (chat_id,))
        else:
            rows = self._all("SELECT * FROM bs_moves WHERE space=? ORDER BY created_at", (space,))
        return [{**r, "data": json.loads(r["data"])} for r in rows]

    # ------------------------------------------------------------------ the research plan's insights

    def add_insight(self, chat_id: str, space: str, owner: str, section: str, text: str, *, quote: str = "",
                    msg_id: str = "", origin: str = "you") -> dict[str, Any]:
        iid = _new("i")
        now = time.time()
        self._x("INSERT INTO bs_insights (insight_id, chat_id, space, owner, section, text, quote, msg_id, origin, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (iid, chat_id, space, owner, section, text.strip()[:1500], quote.strip()[:1500], msg_id, origin, now, now))
        return self.insight(iid)  # type: ignore[return-value]

    def insight(self, insight_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_insights WHERE insight_id=?", (insight_id,))
        return rows[0] if rows else None

    def insights(self, chat_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM bs_insights WHERE chat_id=? ORDER BY created_at", (chat_id,))

    def update_insight(self, insight_id: str, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("text", "section") and v is not None}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self._x(f"UPDATE bs_insights SET {sets}, updated_at=? WHERE insight_id=?", (*allowed.values(), time.time(), insight_id))

    def delete_insight(self, insight_id: str) -> None:
        self._x("DELETE FROM bs_insights WHERE insight_id=?", (insight_id,))

    # ------------------------------------------------------------------ suggestions ("What's new")

    def add_suggestion(self, space: str, owner: str, by: str, kind: str, short: str, act: str, *,
                       cards: list[str] | None = None, paper_id: str = "", rel: str = "") -> dict[str, Any]:
        sid = _new("s")
        self._x("INSERT INTO bs_suggestions (sug_id, space, owner, by, kind, short, act, cards, paper_id, rel, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (sid, space, owner, by, kind, short[:400], act[:60],
                                                   json.dumps(cards or []), paper_id, rel, time.time()))
        return self.suggestion(sid)  # type: ignore[return-value]

    def suggestion(self, sug_id: str) -> dict[str, Any] | None:
        rows = self._all("SELECT * FROM bs_suggestions WHERE sug_id=?", (sug_id,))
        if not rows:
            return None
        rows[0]["cards"] = json.loads(rows[0]["cards"])
        return rows[0]

    def suggestions(self, space: str, owner: str, *, open_only: bool = True) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM bs_suggestions WHERE space=? AND owner=? ORDER BY created_at DESC", (space, owner))
        for r in rows:
            r["cards"] = json.loads(r["cards"])
        return [r for r in rows if not open_only or not r["state"]]

    def set_suggestion(self, sug_id: str, state: str) -> None:
        self._x("UPDATE bs_suggestions SET state=? WHERE sug_id=?", (state, sug_id))

    def recent_suggestion(self, space: str, owner: str, kind: str, key: str) -> bool:
        """Whether this was suggested already (so it is not brought up twice)."""
        rows = self._all("SELECT cards, paper_id FROM bs_suggestions WHERE space=? AND owner=? AND kind=?", (space, owner, kind))
        return any(key in (r["cards"] + r["paper_id"]) for r in rows)

    def spaces_of(self, owner: str, since: float) -> list[str]:
        """Spaces a person was active in lately."""
        rows = self._all("SELECT DISTINCT c.space FROM bs_messages m JOIN bs_chats c ON c.chat_id = m.chat_id "
                         "WHERE m.who=? AND m.created_at>?", (owner, since))
        return [r["space"] for r in rows]

    # ------------------------------------------------------------------ who is here

    def seen(self, chat_id: str, user_id: str) -> None:
        self._presence.setdefault(chat_id, {})[user_id] = time.time()

    def here(self, chat_id: str, within: float = 45.0) -> list[str]:
        now = time.time()
        return [u for u, t in self._presence.get(chat_id, {}).items() if now - t < within]

    def drop_space(self, space: str) -> None:
        """Forget a deleted project's brainstorms."""
        with self._lock:
            for c in self.cards(space):
                self._x("DELETE FROM bs_links WHERE from_card=? OR to_card=?", (c["card_id"], c["card_id"]))
                self._x("DELETE FROM bs_versions WHERE card_id=?", (c["card_id"],))
            self._x("DELETE FROM bs_moves WHERE space=?", (space,))
            self._x("DELETE FROM bs_cards WHERE space=?", (space,))
            for ch in self.chats(space):
                self._x("DELETE FROM bs_messages WHERE chat_id=?", (ch["chat_id"],))
                self._x("DELETE FROM bs_insights WHERE chat_id=?", (ch["chat_id"],))
            self._x("DELETE FROM bs_chats WHERE space=?", (space,))
            self._x("DELETE FROM bs_suggestions WHERE space=?", (space,))


class _Lazy:
    def __init__(self) -> None:
        self._store: BrainstormStore | None = None

    def reset(self) -> None:
        if self._store is not None:
            self._store.close()
        self._store = None

    def __getattr__(self, name: str) -> Any:
        if self._store is None:
            self._store = BrainstormStore()
        return getattr(self._store, name)


bs_store = _Lazy()
