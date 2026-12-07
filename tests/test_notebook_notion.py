"""Notes and Notion, both ways.

What is checked: the pages shared with the integration show up in Notes with their title, the start of their text,
where they sit in Notion and a link, while the page notes go under and pages Pippin made do not; a note goes to Notion
only as far as ``notion.write`` allows, is made once and replaced after, and is logged; set to write on its own, a
saved note is sent a little later; a page is linked to the project and run it names; the Notion connector says what
it read and has a switch for reading, and turning it off or disconnecting takes the pages out of Notes.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from aurora.auth.writes import set_levels
from aurora.notebook import notion

PARENT, BOOK, WEEK, MADE = "a" * 32, "d" * 32, "e" * 32, "b" * 32
TOKEN = "secret_test_token"


def _page(pid, title, parent=None, edited="2026-12-06T09:00:00.000Z"):
    return {"object": "page", "id": pid, "url": f"https://www.notion.so/{pid}", "last_edited_time": edited,
            "parent": {"type": "page_id", "page_id": parent} if parent else {"type": "workspace", "workspace": True},
            "properties": {"title": {"type": "title", "title": [{"plain_text": title}]}}}


def _para(text):
    return {"id": "x", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": text}]}}


class FakeNotion:
    """Notion as the integration sees it: the page notes go under, a lab notebook with a week in it, and (once a note
    is sent) the page Pippin made."""

    def __init__(self):
        self.made: dict[str, list] = {}
        self.calls: list[str] = []
        self.week = "Ran mace-small on the slab set. Energies within 3 meV/atom; see arXiv:2401.00001 for the baseline."

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == f"Bearer {TOKEN}"
        path, m = req.url.path, req.method
        self.calls.append(f"{m} {path}")
        if m == "GET" and path == f"/v1/pages/{PARENT}":
            return httpx.Response(200, json=_page(PARENT, "Pippin notes"))
        if m == "POST" and path == "/v1/search":
            body = json.loads(req.content)
            assert body["filter"] == {"property": "object", "value": "page"}
            results = [_page(WEEK, "Week 49", BOOK), _page(BOOK, "Lab notebook"), _page(PARENT, "Pippin notes")]
            results += [_page(MADE, "My note", PARENT)] if MADE in self.made else []
            return httpx.Response(200, json={"results": results, "has_more": False})
        if m == "GET" and path == f"/v1/blocks/{WEEK}/children":
            return httpx.Response(200, json={"results": [_para(self.week)], "has_more": False})
        if m == "GET" and path == f"/v1/blocks/{BOOK}/children":
            return httpx.Response(200, json={"results": [{"id": "c", "type": "child_page", "child_page": {"title": "Week 49"}}],
                                             "has_more": False})
        if m == "POST" and path == "/v1/pages":
            body = json.loads(req.content)
            assert body["parent"] == {"page_id": PARENT}
            self.made[MADE] = body["children"]
            return httpx.Response(200, json={"id": MADE})
        if m == "GET" and path == f"/v1/pages/{MADE}":
            return httpx.Response(200, json={"id": MADE, "archived": False})
        if m == "GET" and path == f"/v1/blocks/{MADE}/children":
            return httpx.Response(200, json={"results": [{"id": f"blk{i}"} for i in range(len(self.made[MADE]))], "has_more": False})
        if m == "DELETE":
            self.made[MADE].pop()
            return httpx.Response(200, json={})
        if m == "PATCH" and path == f"/v1/blocks/{MADE}/children":
            self.made[MADE] += json.loads(req.content)["children"]
            return httpx.Response(200, json={})
        if m == "PATCH":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"message": "not found"})


@pytest.fixture()
def fake(monkeypatch):
    f = FakeNotion()
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(f)))
    # no model to read with here: the pages show, memory reads them where there is a key
    from aurora.memory import follow

    def no_key(owner):
        raise ValueError("no key")
    monkeypatch.setattr(follow, "_access_of", no_key)
    monkeypatch.setattr(notion, "refresh_soon", lambda owner: False)     # tests look when they say so
    return f


@pytest.fixture()
def client(fake):
    from aurora.api.app import create_app
    c = TestClient(create_app())
    r = c.put("/api/reader/kb/notion", json={"token": TOKEN, "page": f"https://www.notion.so/Pippin-notes-{PARENT}"})
    assert r.status_code == 200, r.text
    yield c
    c.delete("/api/reader/kb/notion")
    set_levels("local", {"notion.write": "off"})


def test_shared_pages_show_up_in_notes_but_not_the_ones_pippin_made(client, fake):
    v = client.get("/api/notebook/notion").json()
    assert v["connected"] and v["where"] == "Pippin notes" and v["pages"] == [] and v["level"] == "off"
    v = client.post("/api/notebook/notion/refresh").json()
    by = {p["title"]: p for p in v["pages"]}
    assert set(by) == {"Week 49", "Lab notebook"}                         # not the page notes go under
    week = by["Week 49"]
    assert week["path"] == "Lab notebook / Week 49" and week["url"].startswith("https://www.notion.so/")
    assert week["excerpt"].startswith("Ran mace-small") and "text" not in week
    assert v["at"] > 0 and not v["error"]
    # unchanged pages are not read again
    n = sum(c == f"GET /v1/blocks/{WEEK}/children" for c in fake.calls)
    client.post("/api/notebook/notion/refresh")
    assert sum(c == f"GET /v1/blocks/{WEEK}/children" for c in fake.calls) == n
    assert TOKEN not in client.get("/api/notebook/notion").text


def test_a_note_goes_to_notion_only_as_far_as_allowed(client, fake):
    note = client.post("/api/notebook/notes", json={"title": "My note", "html": "<h2>Slabs</h2><p>Looks <b>fine</b>.</p><ul><li>one</li></ul>",
                                                     "text": "Slabs Looks fine. one"}).json()
    nid = note["note_id"]
    r = client.post(f"/api/notebook/notes/{nid}/notion")
    assert r.status_code == 400 and "off" in r.json()["detail"]
    assert MADE not in fake.made
    set_levels("local", {"notion.write": "ask"})
    r = client.post(f"/api/notebook/notes/{nid}/notion")
    assert r.status_code == 200, r.text
    assert r.json()["created"] and r.json()["under"] == "Pippin notes"
    assert [b["type"] for b in fake.made[MADE]] == ["heading_2", "paragraph", "bulleted_list_item"]
    client.put(f"/api/notebook/notes/{nid}", json={"html": "<p>Changed.</p>", "text": "Changed."})
    r = client.post(f"/api/notebook/notes/{nid}/notion")
    assert not r.json()["created"] and sum(c == "POST /v1/pages" for c in fake.calls) == 1
    assert [b["paragraph"]["rich_text"][0]["text"]["content"] for b in fake.made[MADE]] == ["Changed."]
    v = client.get("/api/notebook/notion").json()
    assert nid in v["sent"]
    from aurora.auth.writes import write_log
    assert any(w["write"] == "notion.write" and w["detail"].get("note_id") == nid for w in write_log.entries("local"))
    # what Pippin made is not shown back as "From Notion"
    v = client.post("/api/notebook/notion/refresh").json()
    assert "My note" not in {p["title"] for p in v["pages"]}


def test_on_its_own_a_saved_note_is_sent_a_little_later(client, fake):
    nid = client.post("/api/notebook/notes", json={"title": "Later"}).json()["note_id"]
    set_levels("local", {"notion.write": "ask"})
    client.put(f"/api/notebook/notes/{nid}", json={"html": "<p>x</p>", "text": "x"})
    assert ("local", nid) not in notion._pending
    set_levels("local", {"notion.write": "auto"})
    client.put(f"/api/notebook/notes/{nid}", json={"html": "<p>y</p>", "text": "y"})
    assert ("local", nid) in notion._pending
    notion._pending.pop(("local", nid)).cancel()


def test_a_page_links_to_the_project_and_run_it_names():
    projects = [{"campaign_id": "c1", "name": "Surface energies", "example": False,
                 "runs": [{"run_id": "r1", "name": "mace-small"}, {"run_id": "r2", "name": "mace"}]},
                {"campaign_id": "c2", "name": "Example", "example": True, "runs": [{"run_id": "r3", "name": "slab set"}]}]
    got = notion.links({"title": "Week 49", "text": "Ran mace-small on the slab set."}, projects)
    assert got["campaign_id"] == "c1" and got["run"]["run_id"] == "r1"
    got = notion.links({"title": "Reading list", "text": "Surface energies, what to read"}, projects)
    assert got["campaign_id"] == "c1" and got["run"] is None
    assert notion.links({"title": "Groceries", "text": "eggs"}, projects) == {"campaign_id": "", "run": None, "papers": []}


def test_the_connector_says_what_it_read_and_reading_can_be_turned_off(client, fake):
    client.post("/api/notebook/notion/refresh")
    c = {x["id"]: x for x in client.get("/api/connectors?fresh=1").json()["connectors"]}["notion"]
    assert c["state"] == "on" and c["used"] == ["Notes", "Chat", "Reader"]
    assert c["reads"] == [{"key": "pages", "label": "Pages you shared", "on": True}]
    assert c["last"].startswith("Read 2 pages you shared") and "Pippin notes" in c["last"]
    r = client.put("/api/connectors/notion/reads", json={"pages": False}).json()
    assert r["connectors"][0]["reads"][0]["on"] is False
    v = client.get("/api/notebook/notion").json()
    assert not v["reading"] and v["pages"] == []
    assert client.post("/api/notebook/notion/refresh").status_code == 400
    client.put("/api/connectors/notion/reads", json={"pages": True})
    client.post("/api/notebook/notion/refresh")
    assert len(client.get("/api/notebook/notion").json()["pages"]) == 2
    # disconnecting takes them out of Notes too
    client.delete("/api/reader/kb/notion")
    v = client.get("/api/notebook/notion").json()
    assert not v["connected"] and v["pages"] == [] and notion.cached("local")["pages"] == []
