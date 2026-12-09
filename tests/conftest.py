import os
import tempfile

import httpx
import pytest

# Before anything imports pippin: a data folder of its own, so no test touches (or moves
# an old ~/.aurora into) the real one; each test then gets its own (isolated_home)
os.environ["PIPPIN_HOME"] = tempfile.mkdtemp(prefix="pippin-tests-")


def _offline() -> httpx.AsyncClient:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network in tests", request=request)
    return httpx.AsyncClient(transport=httpx.MockTransport(refuse))


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own PIPPIN_HOME and working directory, and no API keys."""
    monkeypatch.setenv("PIPPIN_HOME", str(tmp_path / "pippin_home"))
    monkeypatch.chdir(tmp_path)
    for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "PIPPIN_SERVER_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    # Agent Reach as if not installed, whatever this machine has; its tests bring a fake one
    monkeypatch.setenv("PIPPIN_AGENT_REACH", str(tmp_path / "no-agent-reach"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    # no network in tests: model IDs are not checked against OpenRouter unless a test says so
    from pippin.core import requirements
    monkeypatch.setattr(requirements, "available_models", lambda *a, **k: None)
    from pippin.api.routes import campaigns, skills
    from pippin.auth.store import auth_store
    from pippin.auth.writes import write_log
    from pippin.brainstorm.store import bs_store
    from pippin.feed import sources as feed_sources
    from pippin.feed.store import feed_store
    from pippin.literature import indexes
    from pippin.literature.annotations import annotations
    from pippin.literature.library import library
    from pippin.literature.zotero import zotero_store
    from pippin.memory.store import mem_store
    from pippin.figures import figures
    from pippin.notebook.store import nb_store
    from pippin.review.store import review_store
    bs_store.reset()
    feed_store.reset()
    auth_store.reset()
    library.reset()
    zotero_store.reset()
    annotations.reset()
    review_store.reset()
    write_log.reset()
    mem_store.reset()
    nb_store.reset()
    from pippin.memory import onpage
    onpage.reset()
    figures.reset()
    indexes.clear_cache()
    # no network for the feed either: tests that need sources bring their own
    monkeypatch.setattr(feed_sources, "_shared", feed_sources.Sources(client=_offline()))
    # no network: the scholarly indexes are asked only by tests that bring their own
    monkeypatch.setattr(indexes, "_shared", indexes.Indexes(use=()))
    campaigns.store.reset()
    campaigns._campaigns.clear()
    skills._store = None
    yield tmp_path
    feed_store.reset()
    bs_store.reset()
    auth_store.reset()
    library.reset()
    zotero_store.reset()
    annotations.reset()
    review_store.reset()
    write_log.reset()
    mem_store.reset()
    figures.reset()
    campaigns.store.reset()
    skills._store = None


@pytest.fixture(autouse=True)
def no_conductor(monkeypatch):
    """No agent joins a brainstorm unasked, unless a test turns the conductor on (its own tests do)."""
    from pippin.brainstorm import conductor
    monkeypatch.setattr(conductor, "ENABLED", False)
