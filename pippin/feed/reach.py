"""Agent Reach: an optional local CLI that lets the feed read what Pippin cannot reach itself.

`Agent Reach <https://github.com/Panniantong/Agent-Reach>`_ (MIT) reads YouTube, Bilibili and Xiaoyuzhou transcripts,
Reddit, Xiaohongshu and V2EX, and searches X without an API key. Pippin calls it as a subprocess: every command
prints one JSON object, ``{ok, items | result, error: {code, message, hint}}``. When it is not installed, nothing
here is called and the feed works as before.

It is installed only when the person clicks Install on the setup checklist (``POST /api/setup/agent-reach``):
``uv`` if missing, then the pinned release (never PyPI: the ``agent-reach`` package there is another project), then
``agent-reach setup``. Logins happen in its own browser, by the person; Pippin never sees a password or a cookie.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PINNED = "1.6.1"
RELEASE_URL = f"https://github.com/Panniantong/Agent-Reach/releases/download/v{PINNED}/agent-reach.zip"
HOMEPAGE = "https://github.com/Panniantong/Agent-Reach"
SKILL_NAME = "agent-reach"

# channels that act as a logged-in person (in Agent Reach's own browser): asked at the feed's cadence, never more
LOGIN_CHANNELS = ("twitter", "reddit", "xiaohongshu")
# what the feed uses, with plain names
CHANNEL_NAMES = {"youtube": "YouTube", "bilibili": "Bilibili", "xiaoyuzhou": "Xiaoyuzhou (podcasts)", "reddit": "Reddit",
                 "xiaohongshu": "Xiaohongshu", "v2ex": "V2EX", "twitter": "X"}
DEFAULT_TIMEOUT = 90.0


class ReachMissing(Exception):
    """Agent Reach is not installed."""


class ReachFailed(Exception):
    """A command answered ``ok: false``, timed out or printed something unreadable."""

    def __init__(self, message: str, code: str = "") -> None:
        super().__init__(message)
        self.code = code


def binary() -> str:
    """The ``agent-reach`` command, or '' when it is not installed.

    ``PIPPIN_AGENT_REACH`` points at another one (tests); else the PATH, else where ``uv tool`` puts commands.
    """
    override = os.environ.get("PIPPIN_AGENT_REACH", "")
    if override:
        return override if os.path.exists(override) else ""
    found = shutil.which("agent-reach")
    if found:
        return found
    for d in (os.environ.get("UV_TOOL_BIN_DIR", ""), os.environ.get("XDG_BIN_HOME", ""), str(Path.home() / ".local" / "bin")):
        p = os.path.join(d, "agent-reach") if d else ""
        if p and os.path.exists(p):
            return p
    return ""


def installed() -> bool:
    return bool(binary())


def _parse(out: str, what: str) -> dict[str, Any]:
    """The one JSON object a command prints (its last JSON line: anything before it is not ours to read)."""
    for line in reversed((out or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                break
            if isinstance(data, dict):
                return data
    raise ReachFailed(f"Agent Reach ({what}) printed no JSON")


def _check(data: dict[str, Any], what: str) -> dict[str, Any]:
    if data.get("ok"):
        return data
    err = data.get("error") or {}
    hint = str(err.get("hint") or err.get("message") or "it did not say why").strip()
    raise ReachFailed(f"Agent Reach ({what}): {hint[:400]}", str(err.get("code") or ""))


async def run(args: list[str], timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """Run ``agent-reach <args>``; the JSON it printed when ``ok`` is true. Raises ReachMissing or ReachFailed."""
    exe = binary()
    if not exe:
        raise ReachMissing("Agent Reach is not installed")
    what = " ".join(args[:2])
    try:
        proc = await asyncio.create_subprocess_exec(exe, *args, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as exc:
        raise ReachMissing(f"Agent Reach could not start: {exc}") from exc
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ReachFailed(f"Agent Reach ({what}) did not answer within {int(timeout)} s", "TIMEOUT") from None
    return _check(_parse(out.decode("utf-8", "replace"), what), what)


def run_sync(args: list[str], timeout: float = 30.0, stdin: str | None = None) -> dict[str, Any]:
    """The same, for code that is not async (the setup checklist). ``stdin`` carries a key, never the arguments."""
    exe = binary()
    if not exe:
        raise ReachMissing("Agent Reach is not installed")
    what = " ".join(args[:2])
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout,
                           input=stdin if stdin is not None else "")
    except subprocess.TimeoutExpired:
        raise ReachFailed(f"Agent Reach ({what}) did not answer within {int(timeout)} s", "TIMEOUT") from None
    except OSError as exc:
        raise ReachMissing(f"Agent Reach could not start: {exc}") from exc
    return _check(_parse(p.stdout, what), what)


def version() -> str:
    """The installed version ('' when not installed or too old to print JSON: 1.5 and earlier)."""
    try:
        return str((run_sync(["version"], 15).get("result") or {}).get("version") or "")
    except (ReachMissing, ReachFailed):
        return ""


async def items(channel: str, action: str, *params: str, limit: int | None = None,
                timeout: float = DEFAULT_TIMEOUT) -> list[dict[str, Any]]:
    """``agent-reach <channel> <action> <params…>``: its items, each {title, url, author, published_at, text, raw}."""
    args = [channel, action, *params]
    if limit is not None:
        args += ["--limit", str(limit)]
    # its own timeout answers first, with a TIMEOUT in its JSON; ours, a little later, stops it if it does not
    data = await run([*args, "--timeout", f"{timeout:g}"], timeout + min(15.0, timeout))
    return [x for x in data.get("items") or [] if isinstance(x, dict)]


# ---------------------------------------------------------------------------- status, for the Sources page

def doctor() -> dict[str, Any]:
    """Each channel's state from Agent Reach's own records (no network): ready, needs_login, broken, not_added…"""
    return run_sync(["doctor"], 30).get("result") or {}


def channels() -> list[dict[str, Any]]:
    """The channels the feed uses, with their state; [] when not installed."""
    if not installed():
        return []
    try:
        got = {c.get("channel"): c for c in doctor().get("channels") or []}
    except (ReachMissing, ReachFailed) as exc:
        return [{"channel": "", "name": "Agent Reach", "status": "broken", "problems": [str(exc)]}]
    out = []
    for ch, name in CHANNEL_NAMES.items():
        c = got.get(ch)
        if c is None:
            continue
        out.append({"channel": ch, "name": name, "status": c.get("status", ""), "problems": c.get("problems") or [],
                    "hint": c.get("hint", ""), "login": ch in LOGIN_CHANNELS, "level": c.get("level", "")})
    return out


# ---------------------------------------------------------------------------- cadence of the login channels

def may_call(user_id: str, channel: str, every_s: float) -> bool:
    """A login channel is asked at most once per feed refresh period; others whenever the feed asks."""
    if channel not in LOGIN_CHANNELS:
        return True
    from pippin.auth.store import auth_store
    last = (auth_store.get_pref(user_id, "feed_reach_calls") or {}).get(channel, 0)
    return time.time() - last >= every_s


def called(user_id: str, channel: str) -> None:
    if channel not in LOGIN_CHANNELS:
        return
    from pippin.auth.store import auth_store
    calls = auth_store.get_pref(user_id, "feed_reach_calls") or {}
    auth_store.set_pref(user_id, "feed_reach_calls", {**calls, channel: time.time()})


# ---------------------------------------------------------------------------- installing

INSTALL_MARK = f"releases/download/v{PINNED}/agent-reach.zip"   # how a running install is recognised (pgrep -f)
DISCLOSURE = ("Installing creates ~/.agent-reach/ for its settings; copies a site's login from Chrome only when you turn "
              "that site's login channel on; and puts its skill into other AI tools' skills folders (Claude Code, Cursor, "
              "Gemini…), which you can take out again.")

def install_script() -> str:
    """The background install: uv if missing (no admin password), the pinned release, then its setup.

    Fixed text, nothing from a request goes in. Never PyPI: the ``agent-reach`` package there is another project.
    """
    return "\n".join([
        "set -e",
        'export PATH="$HOME/.local/bin:$PATH"',
        "if ! command -v uv >/dev/null 2>&1; then",
        '  echo "Installing uv (a small installer for command-line tools; no admin password)…"',
        "  curl -LsSf https://astral.sh/uv/install.sh | sh",
        '  export PATH="$HOME/.local/bin:$PATH"',
        "fi",
        f'echo "Installing Agent Reach {PINNED}…"',
        f"uv tool install --force {RELEASE_URL}",
        'BIN="$(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")"',
        'echo "Setting it up…"',
        '"$BIN/agent-reach" setup',
    ])


# ---------------------------------------------------------------------------- its skill in other AI tools

def skill_places() -> list[dict[str, str]]:
    """Where its setup put its skill for other AI tools: [{folder, path, kind}] (kind: link | copy)."""
    if not installed():
        return []
    try:
        r = run_sync(["skill"], 15).get("result") or {}
    except (ReachMissing, ReachFailed):
        return []
    out = []
    for kind in ("links", "copies"):
        for p in r.get(kind) or []:
            out.append({"folder": str(Path(p).parent), "path": str(p), "kind": "link" if kind == "links" else "copy"})
    return out


def _real_skill() -> Path:
    return Path.home() / ".agents" / "skills" / SKILL_NAME


def _is_ours(target: Path) -> bool:
    """A link to Agent Reach's own skill, or a folder holding its SKILL.md (``name: agent-reach``)."""
    if target.is_symlink():
        try:
            return Path(os.path.realpath(target)) == Path(os.path.realpath(_real_skill()))
        except OSError:
            return False
    if not target.is_dir():
        return False
    try:
        lines = (target / "SKILL.md").read_text("utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        k, _, v = line.partition(":")
        if k.strip() == "name":
            return v.strip().strip("'\"") == SKILL_NAME
    return False


def unlink_skill(folder: str) -> dict[str, Any]:
    """Take its skill out of one AI tool's skills folder.

    With ``agent-reach skill unlink`` (newer than 1.6.1) its own command does it and remembers it. Otherwise only
    ``<folder>/agent-reach`` is removed, and only if it is Agent Reach's link or copy; an ``agent-reach update``
    may put it back then.
    """
    target = Path(folder).expanduser() / SKILL_NAME
    known = {p["folder"] for p in skill_places()}
    if str(Path(folder).expanduser()) not in known:
        raise ReachFailed("That folder has no Agent Reach skill that its setup put there")
    try:
        run_sync(["skill", "unlink", str(Path(folder).expanduser())], 20)
        return {"removed": str(target), "remembered": True}
    except ReachFailed as exc:
        if exc.code != "BAD_INPUT":
            raise
    if not _is_ours(target):
        raise ReachFailed(f"{target} is not Agent Reach's link or copy; left it untouched")
    if target.is_symlink():
        target.unlink()
    else:
        shutil.rmtree(target)
    return {"removed": str(target), "remembered": False}


# ---------------------------------------------------------------------------- transcription keys

def reusable_keys() -> list[str]:
    """Which of Pippin's own keys Agent Reach could use for transcription (groq, openai): names only."""
    return [k for k, env in (("groq", "GROQ_API_KEY"), ("openai", "OPENAI_API_KEY")) if os.environ.get(env)]


def give_key(which: str) -> None:
    """Hand one of Pippin's keys to ``agent-reach configure <which>-key --stdin``: on stdin, never in the arguments,
    never logged."""
    env = {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY"}.get(which)
    value = os.environ.get(env or "", "")
    if not env or not value:
        raise ReachFailed(f"Pippin has no {which} key to give")
    run_sync(["configure", f"{which}-key", "--stdin"], 20, stdin=value)
