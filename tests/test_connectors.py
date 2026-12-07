"""Connectors: everything Pippin connects to, on one page, each with its state.

What is checked: the list has the groups and every registered connector once, and nothing that does not work yet; a
site read through Agent Reach is off until connected, needs you when Agent Reach is missing or its login ran out, and
is on when Agent Reach has it ready; X follows Sources; the Overleaf token is kept, shown only as a hint, and removed;
the browser extension counts as connected once it has checked in; a missing model key needs you, and the count of
what needs you is the sidebar's red number.
"""

import pytest

from tests.test_api import client  # noqa: F401


@pytest.fixture(autouse=True)
def quiet_tools(monkeypatch):
    """Docker and Claude Code as if present, whatever this machine has (their checks are their own tests')."""
    from aurora import connectors
    from aurora.core import requirements
    monkeypatch.setattr(requirements, "_docker_ok", lambda *a, **k: (True, ""))
    monkeypatch.setattr(connectors.shutil, "which", lambda name, *a, **k: f"/usr/bin/{name}")
    connectors.forget()
    yield
    connectors.forget()


def rows(client):  # noqa: F811
    v = client.get("/api/connectors?fresh=1").json()
    return v, {c["id"]: c for c in v["connectors"]}


def test_the_list_has_every_connector_once_in_its_group(client):  # noqa: F811
    from aurora.connectors import REGISTRY
    v, by = rows(client)
    assert [g["id"] for g in v["groups"]] == ["read", "know", "write", "talk", "run"]
    assert list(by) == [c.id for c in REGISTRY]
    assert {c["group"] for c in v["connectors"]} <= {g["id"] for g in v["groups"]}
    for c in v["connectors"]:
        assert c["state"] in ("on", "need", "off") and c["name"] and c["what"] and c["used"]
        assert c["need"] if c["state"] == "need" else True
    # nothing that does not work yet
    assert not {"github", "bluesky", "mcp", "slurm"} & set(by)
    # the writes a connector carries are real kinds of write
    from aurora.auth.writes import WRITES
    assert {w for c in v["connectors"] for w in c["writes"]} <= set(WRITES)
    assert v["needs"] == sum(1 for c in v["connectors"] if c["state"] == "need")


def test_a_missing_model_key_needs_you(client, monkeypatch):  # noqa: F811
    _, by = rows(client)
    assert by["openrouter"]["state"] == "need"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-not-a-real-key-000000")
    _, by = rows(client)
    assert by["openrouter"]["state"] == "on"


def test_a_site_is_off_until_connected_and_needs_agent_reach(client, monkeypatch):  # noqa: F811
    _, by = rows(client)
    assert by["bilibili"]["state"] == "off" and by["agent_reach"]["state"] == "off"
    assert [r["key"] for r in by["bilibili"]["reads"]] == ["search", "hot"]
    assert by["xiaohongshu"]["login"] is True and by["bilibili"]["login"] is False
    client.put("/api/feed/settings", json={"accounts": {"bilibili": {"on": True}, "xiaohongshu": {"on": True}}})
    v, by = rows(client)
    assert by["bilibili"]["state"] == "need" and "Agent Reach" in by["bilibili"]["need"]
    assert v["needs"] >= 2

    # Agent Reach there: ready is on, a login that ran out needs you
    from aurora import connectors
    from aurora.feed import reach
    monkeypatch.setattr(reach, "installed", lambda: True)
    monkeypatch.setattr(reach, "version", lambda: reach.PINNED)
    monkeypatch.setattr(reach, "channels", lambda: [{"channel": "bilibili", "status": "ready"},
                                                     {"channel": "xiaohongshu", "status": "needs_login"}])
    connectors.forget()
    _, by = rows(client)
    assert by["bilibili"]["state"] == "on" and by["agent_reach"]["state"] == "on"
    assert by["xiaohongshu"]["state"] == "need" and "log in" in by["xiaohongshu"]["need"].lower()
    # reading choices are switches on the account, here and in Sources alike
    client.put("/api/feed/settings", json={"accounts": {"bilibili": {"hot": True}}})
    _, by = rows(client)
    assert {r["key"]: r["on"] for r in by["bilibili"]["reads"]} == {"search": True, "hot": True}


def test_x_follows_sources(client):  # noqa: F811
    f = client.get("/api/feed/following").json()
    client.put("/api/feed/settings", json={"sources": [s for s in f["sources"] if s != "x"]})
    _, by = rows(client)
    assert by["x"]["state"] == "off"
    client.put("/api/feed/settings", json={"sources": [*f["sources"], "x"]})
    _, by = rows(client)
    assert by["x"]["state"] == "on" and [r["key"] for r in by["x"]["reads"]] == ["feed", "search"]


def test_the_overleaf_token_is_kept_shown_as_a_hint_and_removed(client):  # noqa: F811
    _, by = rows(client)
    assert by["overleaf"]["state"] == "off"
    assert client.put("/api/connectors/overleaf/token", json={"token": "short"}).status_code == 400
    token = "olp_" + "x" * 30
    v = client.put("/api/connectors/overleaf/token", json={"token": token}).json()
    assert [c["id"] for c in v["connectors"]] == ["overleaf"] and v["connectors"][0]["state"] == "on"
    assert token not in client.get("/api/connectors").text
    from aurora.auth import LOCAL_USER
    from aurora.auth.secrets import get_key
    assert get_key(LOCAL_USER.user_id, "overleaf") == token
    v = client.delete("/api/connectors/overleaf/token").json()
    assert v["connectors"][0]["state"] == "off"


def test_the_extension_is_connected_once_it_checks_in(client):  # noqa: F811
    _, by = rows(client)
    assert by["extension"]["state"] == "off"
    client.get("/api/memory/follows/due?via=extension")
    _, by = rows(client)
    assert by["extension"]["state"] == "on" and by["extension"]["at"] > 0
