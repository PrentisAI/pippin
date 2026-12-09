"""Where Pippin keeps its state on disk.

Everything the web console stores (project database, event logs, experiment
workspaces) lives under one directory, ``$PIPPIN_HOME`` (default ``~/.pippin``).
"""

from __future__ import annotations

import os
from pathlib import Path


def pippin_home() -> Path:
    from pippin.legacy import migrate_home
    home = Path(os.environ.get("PIPPIN_HOME") or Path.home() / ".pippin").expanduser()
    migrate_home(home)          # an install from before the rename: its data folder comes over once
    home.mkdir(parents=True, exist_ok=True)
    return home
