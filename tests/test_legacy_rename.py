"""An install from before the rename keeps working (pippin.legacy): its data folder, settings, command and saved runs."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys

from pippin import legacy

OLD = "aur" + "ora"          # the old name, spelled so that a search for it finds only the shims


def _old_install(root):
    old = root / f".{OLD}"
    (old / "projects" / "p1" / "run1").mkdir(parents=True)
    (old / "projects" / "p1" / "run1" / "sessions.json").write_text("{}")
    for suffix in ("", "-wal", "-shm"):
        (old / f"{OLD}.db{suffix}").write_text(f"db{suffix}")
    (old / "secret.key").write_text("k")
    os.chmod(old / "secret.key", 0o644)
    (old / ".env").write_text(f"OPENROUTER_API_KEY=x\n{OLD.upper()}_WHISPER={old}/models/whisper -m {old}/models/m.bin\n"
                              f"export {OLD.upper()}_DOCKER_DIR=/usr/local/bin\n# a comment\n")
    return old


def test_old_folder_moves_to_the_new_one(tmp_path, monkeypatch):
    old = _old_install(tmp_path)
    new = tmp_path / ".pippin"
    monkeypatch.setenv("PIPPIN_HOME", str(new))
    monkeypatch.setenv(f"{OLD.upper()}_HOME", str(old))
    legacy.migrate_home(new)
    assert not old.exists()
    assert (new / "projects" / "p1" / "run1" / "sessions.json").exists()
    assert (new / legacy.MOVED_FROM).read_text().strip() == str(old)
    assert [(new / f"pippin.db{s}").read_text() for s in ("", "-wal", "-shm")] == ["db", "db-wal", "db-shm"]
    assert not list(new.glob(f"{OLD}.db*"))
    env = (new / ".env").read_text()
    assert f"PIPPIN_WHISPER={new}/models/whisper -m {new}/models/m.bin" in env
    assert "export PIPPIN_DOCKER_DIR=/usr/local/bin" in env and "OPENROUTER_API_KEY=x" in env
    assert OLD not in env.lower().replace(str(tmp_path).lower(), "")
    for name in ("secret.key", ".env"):
        assert stat.S_IMODE((new / name).stat().st_mode) == 0o600


def test_nothing_moves_without_an_old_folder_named(tmp_path, monkeypatch):
    """With PIPPIN_HOME set, ~/.aurora is never moved (tests, and people who chose another folder)."""
    fake_home = tmp_path / "home"
    old = _old_install(fake_home)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("PIPPIN_HOME", str(tmp_path / "elsewhere"))
    monkeypatch.delenv(f"{OLD.upper()}_HOME", raising=False)
    legacy.migrate_home(tmp_path / "elsewhere")
    assert old.exists() and not (tmp_path / "elsewhere").exists()


def test_the_default_folder_moves_when_nothing_is_set(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    old = _old_install(fake_home)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.delenv("PIPPIN_HOME", raising=False)
    monkeypatch.delenv(f"{OLD.upper()}_HOME", raising=False)
    legacy.migrate_home(fake_home / ".pippin")
    assert not old.exists() and (fake_home / ".pippin" / "pippin.db").exists()


def test_both_folders_existing_leaves_the_old_one(tmp_path, monkeypatch):
    old = _old_install(tmp_path)
    new = tmp_path / ".pippin"
    (new / "x").mkdir(parents=True)
    monkeypatch.setenv("PIPPIN_HOME", str(new))
    monkeypatch.setenv(f"{OLD.upper()}_HOME", str(old))
    legacy.migrate_home(new)
    assert old.exists() and (old / f"{OLD}.db").exists() and not (new / "pippin.db").exists()


def test_only_the_old_variable_set_uses_that_folder(tmp_path, monkeypatch):
    old = _old_install(tmp_path)
    environ = {f"{OLD.upper()}_HOME": str(old), f"{OLD.upper()}_WHISPER": "w", "PIPPIN_TTS_MODEL": "new"}
    environ[f"{OLD.upper()}_TTS_MODEL"] = "old"
    legacy.mirror_env(environ)
    assert environ["PIPPIN_HOME"] == str(old) and environ["PIPPIN_WHISPER"] == "w"
    assert environ["PIPPIN_TTS_MODEL"] == "new"           # the new name wins
    monkeypatch.setenv("PIPPIN_HOME", str(old))
    monkeypatch.setenv(f"{OLD.upper()}_HOME", str(old))
    legacy.migrate_home(old)
    assert old.exists() and (old / "pippin.db").exists()   # used where it is; only the database is renamed


def test_dotenv_keys_with_the_old_name_are_read(tmp_path, monkeypatch):
    from pippin.env import load_dotenv
    f = tmp_path / "x.env"
    f.write_text(f"{OLD.upper()}_TTS_VOICE=nova\n")
    monkeypatch.delenv("PIPPIN_TTS_VOICE", raising=False)
    load_dotenv(f)
    assert os.environ["PIPPIN_TTS_VOICE"] == "nova"
    monkeypatch.delenv("PIPPIN_TTS_VOICE")


def test_saved_runs_keep_their_job_records_after_the_move(tmp_path, monkeypatch):
    from pippin.compute import slurm
    old = _old_install(tmp_path)
    run = old / "projects" / "p1" / "run1"
    tag_before = hashlib.sha1(str(run.resolve()).encode()).hexdigest()[:8]
    new = tmp_path / ".pippin"
    monkeypatch.setenv("PIPPIN_HOME", str(new))
    monkeypatch.setenv(f"{OLD.upper()}_HOME", str(old))
    legacy.migrate_home(new)
    assert slurm._tag(new / "projects" / "p1" / "run1") == tag_before
    assert legacy.current_path(str(run), new) == str(new / "projects" / "p1" / "run1")
    assert legacy.current_path("/somewhere/else", new) == "/somewhere/else"
    prompt = f"Files are at {run}. Use `{OLD} job submit`."
    assert legacy.current_text(prompt, new) == f"Files are at {new}/projects/p1/run1. Use `pippin job submit`."


def test_run_files_of_an_old_run(tmp_path):
    ws = tmp_path / "workspace"
    (ws / f".{OLD}").mkdir(parents=True)
    assert legacy.run_files(ws).name == f".{OLD}"
    (ws / ".pippin").mkdir()
    assert legacy.run_files(ws).name == ".pippin"
    assert legacy.run_files(tmp_path / "fresh").name == ".pippin"


def test_a_claude_session_follows_its_run(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    old_cwd, new_cwd = tmp_path / f".{OLD}" / "run" / "workspace", tmp_path / ".pippin" / "run" / "workspace"
    new_cwd.mkdir(parents=True)
    was = legacy.claude_project_dir(old_cwd)
    was.mkdir(parents=True)
    (was / "s1.jsonl").write_text('{"x": 1}\n')
    (was / "s1").mkdir()
    (was / "s1" / "tool.txt").write_text("t")
    assert legacy.adopt_claude_session("s1", new_cwd)
    now = legacy.claude_project_dir(new_cwd)
    assert (now / "s1.jsonl").read_text() == '{"x": 1}\n' and (now / "s1" / "tool.txt").exists()
    assert (was / "s1.jsonl").exists()                      # copied, not moved
    assert not legacy.adopt_claude_session("missing", new_cwd)
    assert not legacy.adopt_claude_session("../x", new_cwd)


def test_the_old_command_still_runs(tmp_path):
    env = {**os.environ, "PIPPIN_HOME": str(tmp_path / "h")}
    out = subprocess.run([sys.executable, "-c", "import sys; sys.argv = ['x', '--version']; "
                          "from pippin.legacy import aurora_main; aurora_main()"],
                         capture_output=True, text=True, env=env)
    assert "is now `pippin`" in out.stderr
    assert "0.1.0" in out.stdout + out.stderr


def test_old_session_cookie_is_still_accepted():
    from pippin.auth.guard import COOKIE, LEGACY_COOKIE
    assert COOKIE == "pippin_session" and LEGACY_COOKIE.startswith(OLD)
