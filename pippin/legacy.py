"""Compatibility with installs made before the rename to Pippin.

The project was called "aurora" until 2026-12: its data folder was ``~/.aurora``
(database ``aurora.db``), its settings were ``AURORA_*`` environment variables
and its command was ``aurora``.  This module is the one place that still knows
the old name, so that an existing install keeps working after an upgrade:

* the old data folder is moved to the new one on first start (:func:`migrate_home`);
* ``AURORA_*`` variables are still read when the ``PIPPIN_*`` one is not set
  (:func:`mirror_env`);
* the ``aurora`` command still runs, with a one-line note (:func:`aurora_main`);
* runs saved before the move keep their job records, remote folders and Claude
  Code sessions (:func:`stable_path`, :func:`current_path`, :func:`adopt_claude_session`).

Other modules keep a few old literal values where data outside Pippin still
carries them (Zotero tags, Docker labels, a cookie); each is marked "compat".
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

OLD = "aurora"                       # compat: the project's name before the rename
OLD_ENV_PREFIX = "AURORA_"           # compat: its environment variables
NEW_ENV_PREFIX = "PIPPIN_"
OLD_DB = "aurora.db"                 # compat: its database file
NEW_DB = "pippin.db"
MOVED_FROM = ".moved_from"           # in the data folder: where it was moved from (an old ~/.aurora)
PRIVATE = ("secret.key", ".env")     # files only their owner may read


# --------------------------------------------------------------------------- environment

def mirror_env(environ: dict[str, str] | os._Environ[str] | None = None) -> None:
    """Set each ``PIPPIN_X`` that is not set from an old ``AURORA_X`` (compat), in this process.

    Child processes inherit the result, so everything downstream reads only ``PIPPIN_*``.
    """
    env = os.environ if environ is None else environ
    for key, value in list(env.items()):
        if key.startswith(OLD_ENV_PREFIX):
            env.setdefault(NEW_ENV_PREFIX + key[len(OLD_ENV_PREFIX):], value)


def env_key(key: str) -> str:
    """The current name of a ``.env`` key: ``AURORA_X`` becomes ``PIPPIN_X`` (compat)."""
    return NEW_ENV_PREFIX + key[len(OLD_ENV_PREFIX):] if key.startswith(OLD_ENV_PREFIX) else key


# --------------------------------------------------------------------------- data folder

def old_home() -> Path | None:
    """Where an install made before the rename kept its data, to move from (compat).

    ``~/.aurora`` when ``PIPPIN_HOME`` is not set; with ``PIPPIN_HOME`` set, only an
    ``AURORA_HOME`` that is also set (and names another folder) is moved from.
    """
    old_env = os.environ.get(OLD_ENV_PREFIX + "HOME")
    if os.environ.get(NEW_ENV_PREFIX + "HOME"):
        return Path(old_env).expanduser() if old_env else None
    return Path.home() / f".{OLD}"


_migrated: set[str] = set()


def migrate_home(home: Path) -> None:
    """Bring an install made before the rename over to *home*, once per process.

    * If *home* does not exist (or is empty) and the old folder does, the old
      folder is moved to *home* and *home*/``.moved_from`` records where it was.
    * ``aurora.db`` (with its ``-wal`` and ``-shm`` files) becomes ``pippin.db``.
    * ``.env`` keys ``AURORA_X`` become ``PIPPIN_X``, and paths in it into the old
      folder point into *home*.
    * ``secret.key`` and ``.env`` stay readable only by their owner.
    """
    home = Path(home).expanduser().absolute()
    if str(home) in _migrated:
        return
    _migrated.add(str(home))
    source = old_home()
    old = source.absolute() if source is not None else home
    moved = False
    if old != home and old.is_dir() and not old.is_symlink() and _empty_or_missing(home):
        try:
            if home.exists():
                home.rmdir()
            home.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(home))
            (home / MOVED_FROM).write_text(str(old) + "\n")
            moved = True
            logger.warning("Moved Pippin's data from %s to %s (the project's old name)", old, home)
        except OSError as exc:
            logger.error("Could not move %s to %s: %s", old, home, exc)
            return
    elif old != home and old.is_dir() and not old.is_symlink() and not (home / MOVED_FROM).exists():
        logger.warning("Both %s and %s exist; Pippin uses %s and leaves %s alone", old, home, home, old)
    if not home.is_dir():
        return
    _rename_db(home)
    if moved:
        _rewrite_env(home / ".env", old, home)
    for name in PRIVATE:
        path = home / name
        if path.is_file() and path.stat().st_mode & 0o077:
            os.chmod(path, 0o600)


def _empty_or_missing(path: Path) -> bool:
    if not path.exists():
        return True
    return path.is_dir() and not any(path.iterdir())


def _rename_db(home: Path) -> None:
    old_db, new_db = home / OLD_DB, home / NEW_DB
    if not old_db.exists():
        return
    if new_db.exists():
        logger.warning("Both %s and %s exist; Pippin uses %s", old_db, new_db, new_db)
        return
    # the WAL holds writes not yet in the database file: it must move with it
    for suffix in ("-wal", "-shm"):
        side = home / (OLD_DB + suffix)
        if side.exists():
            side.rename(home / (NEW_DB + suffix))
    old_db.rename(new_db)


def _rewrite_env(path: Path, old: Path, home: Path) -> None:
    if not path.is_file():
        return
    lines = []
    for line in path.read_text().splitlines():
        head = "export " if line.startswith("export ") else ""
        body = line[len(head):]
        if "=" in body and not body.lstrip().startswith("#"):
            key, _, value = body.partition("=")
            body = f"{env_key(key.strip())}={value.replace(str(old), str(home))}"
        lines.append(head + body)
    tmp = path.with_name(".env.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    tmp.replace(path)


def _moved_from(home: Path) -> Path | None:
    try:
        text = (home / MOVED_FROM).read_text().strip()
    except OSError:
        return None
    return Path(text) if text else None


def stable_path(path: str | Path, home: Path) -> str:
    """*path* as it was named before the data folder moved, for keys derived from it.

    Job records (``compute/runs/<tag>``), remote run folders and socket folders are
    named after a hash of the run's folder; hashing the old name keeps them the same
    for runs saved before the move (and is just as unique for new ones).
    """
    resolved = Path(path).resolve()
    old = _moved_from(home)
    if old is None:
        return str(resolved)
    try:
        rel = resolved.relative_to(Path(home).resolve())
    except ValueError:
        return str(resolved)
    return str(old / rel)


def current_path(path: str, home: Path) -> str:
    """A path recorded before the data folder moved, under the folder it moved to."""
    old = _moved_from(home)
    if old is None or not path:
        return path
    if path == str(old) or path.startswith(str(old) + "/"):
        return str(home) + path[len(str(old)):]
    return path


def run_files(workspace: str | Path) -> Path:
    """A run's own folder in its workspace (``.pippin``: environment.txt, jobs/), or ``.aurora`` in a run from before the rename."""
    new, old = Path(workspace) / ".pippin", Path(workspace) / f".{OLD}"
    return old if not new.exists() and old.exists() else new


def current_text(text: str, home: Path) -> str:
    """Text saved before the rename (a session's system prompt), with today's paths and commands."""
    old = _moved_from(home)
    if old is not None:
        text = text.replace(str(old), str(home))
    for command in ("job", "papers", "results"):
        text = text.replace(f"{OLD} {command}", f"pippin {command}")
    return text


# --------------------------------------------------------------------------- Claude Code sessions

def _claude_projects() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base).expanduser() / "projects"


def claude_project_dir(cwd: str | Path) -> Path:
    """Where Claude Code keeps the sessions it ran in *cwd* (every non-alphanumeric character becomes '-')."""
    name = "".join(c if c.isalnum() else "-" for c in str(Path(cwd).resolve()))
    return _claude_projects() / name


def adopt_claude_session(session_id: str, cwd: str | Path) -> bool:
    """Make session *session_id* resumable from *cwd* after its run's folder moved.

    Claude Code finds a session by the folder it ran in; a run saved under the old
    data folder ran in another folder.  The session's file (and its folder of tool
    results, if any) is copied next to the sessions of *cwd*; nothing is removed.
    Returns whether the session can now be found from *cwd*.
    """
    if not session_id or "/" in session_id:
        return False
    target = claude_project_dir(cwd)
    if (target / f"{session_id}.jsonl").exists():
        return True
    for found in _claude_projects().glob(f"*/{session_id}.jsonl"):
        try:
            target.mkdir(parents=True, exist_ok=True)
            shutil.copy2(found, target / found.name)
            extra = found.with_suffix("")
            if extra.is_dir() and not (target / extra.name).exists():
                shutil.copytree(extra, target / extra.name)
            logger.info("Session %s found under %s; copied for %s", session_id, found.parent.name, cwd)
            return True
        except OSError as exc:
            logger.warning("Could not copy session %s for %s: %s", session_id, cwd, exc)
            return False
    return False


# --------------------------------------------------------------------------- the old command

def aurora_main() -> None:
    """The ``aurora`` command (compat): a note, then the same as ``pippin``."""
    print(f"note: `{OLD}` is now `pippin`; the old name will go away in a later release.", file=sys.stderr)
    from pippin.cli import main
    main()
