"""What you are into (a list, each with the searches Pip made from it) and your accounts on the Sources page.

What is checked: interests are cleaned when saved (empty ones dropped, searches without repeats, an id each); without a
model, Pip's reading of one is your own words; the searches of interests that are not paused go to arXiv (those
without Chinese), to the model that writes X searches, and to the accounts connected through Agent Reach (Chinese
ones first on Bilibili and Xiaohongshu, a few each refresh); X's pages can be left unread; each refresh is recorded
for "What Pip did lately".
"""

import asyncio

from tests.test_agent_reach import POST, fake_reach, ok  # noqa: F401  (fixture)
from tests.test_api import client  # noqa: F401

INTERESTS = [
    {"id": "a1", "text": "Catalysts whose selectivity changes with the gas around them", "on": True,
     "terms": [{"k": "gas-dependent selectivity"}, {"k": "operando spectroscopy"}, {"k": "单原子催化"}, {"k": "Operando spectroscopy"}]},
    {"id": "a2", "text": "Bike-share demand", "on": False, "terms": [{"k": "bike-share demand forecasting"}]},
    {"text": "   "},
]


def test_interests_are_cleaned_and_saved(client):  # noqa: F811
    f = client.put("/api/feed/settings", json={"interests": INTERESTS}).json()
    got = f["interests"]
    assert [x["id"] for x in got] == ["a1", "a2"]
    assert [t["k"] for t in got[0]["terms"]] == ["gas-dependent selectivity", "operando spectroscopy", "单原子催化"]
    assert got[1]["on"] is False and got[1]["paused_at"] > 0 and got[0]["paused_at"] == 0
    # accounts: X's searches are x_search; the others are off until connected
    assert f["accounts"]["bilibili"] == {"on": False, "search": True, "hot": False}
    f = client.put("/api/feed/settings", json={"accounts": {"x": {"search": False, "feed": False},
                                                            "bilibili": {"on": True, "hot": True}}}).json()
    assert f["x_search"] is False and f["accounts"]["x"]["feed"] is False
    assert f["accounts"]["bilibili"] == {"on": True, "search": True, "hot": True}
    assert client.put("/api/feed/settings", json={"accounts": {"weibo": {"on": True}}}).status_code == 400


def test_reading_an_interest_without_a_model(client, monkeypatch):  # noqa: F811
    from pippin.feed import service
    monkeypatch.setattr(service, "_access_for", lambda user: type("A", (), {"api_key": "", "model": ""})())
    r = client.post("/api/feed/interests/read", json={"text": "solid-state electrolytes, battery degradation and 固态电池"}).json()
    assert r["terms"] == ["solid-state electrolytes", "battery degradation", "固态电池"] and r["note"]
    assert client.post("/api/feed/interests/read", json={"text": " "}).status_code == 400


def test_where_the_searches_go(monkeypatch):
    from pippin.auth.permissions import LOCAL_USER
    from pippin.feed import brief, interests, service
    cfg = {**service.DEFAULTS, "interests": interests.clean(INTERESTS)}
    assert interests.terms(cfg) == (["gas-dependent selectivity", "operando spectroscopy"], ["单原子催化"])
    monkeypatch.setattr(service, "project_profiles", lambda user: [])
    text = brief.interests(LOCAL_USER, cfg)
    assert "Catalysts whose selectivity" in text and "Bike-share" not in text      # paused: not looked for
    assert interests.rotate(["a", "b", "c"], 2, 0) == ["a", "b"] and interests.rotate(["a", "b", "c"], 2, 1) == ["c", "a"]


def test_connected_accounts_are_searched_for_what_you_are_into(fake_reach):  # noqa: F811
    from pippin.auth.permissions import LOCAL_USER
    from pippin.feed import interests, service
    from pippin.feed.sources import Sources
    set_plan, calls = fake_reach
    set_plan({"bilibili search": ok("bilibili", "search", [{**POST, "url": "https://www.bilibili.com/video/BV1x"}]),
              "bilibili hot": ok("bilibili", "hot", []), "reddit search": ok("reddit", "search", [])})
    cfg = {**service.DEFAULTS, "sources": ["arxiv"], "interests": interests.clean(INTERESTS),
           "accounts": {"bilibili": {"on": True, "hot": True}, "reddit": {"on": True}, "youtube": {"on": False}}}
    rows: list = []
    items, counts, problems = asyncio.run(service._reach_gather(LOCAL_USER, Sources(), cfg, rows))
    asked = [c["args"][:3] for c in calls()]
    assert ["bilibili", "search", "单原子催化"] in asked          # Chinese first on Bilibili
    assert ["bilibili", "hot"] == next(a[:2] for a in asked if a[1] == "hot")
    assert ["reddit", "search", "单原子催化"] not in asked        # English elsewhere
    assert not any(a[0] == "youtube" for a in asked)             # not connected
    assert counts["bilibili"] == 2 and items[0]["src"] == "bilibili"     # a Chinese search, then an English one
    assert {(r["site"], r["what"]) for r in rows} >= {("bilibili", "search"), ("bilibili", "hot"), ("reddit", "search")}


def test_x_pages_can_be_left_unread(monkeypatch):
    from pippin.auth.permissions import LOCAL_USER
    from pippin.feed import brief, service, xsearch

    async def searches(user, cfg):
        return [{"q": "operando spectroscopy", "why": ""}]
    monkeypatch.setattr(brief, "x_searches", searches)
    cfg = {**service.DEFAULTS}
    assert any("x.com/home" in p["url"] for p in asyncio.run(xsearch.start(LOCAL_USER, cfg)))
    cfg = {**service.DEFAULTS, "accounts": {"x": {"feed": False}}}
    pages = asyncio.run(xsearch.start(LOCAL_USER, cfg))
    assert pages and not any("x.com/home" in p["url"] for p in pages)


def test_a_refresh_is_recorded(client):  # noqa: F811
    from pippin.feed import service
    service._save_round("local", {**service.DEFAULTS, "sources": ["arxiv", "hf"]}, {"arxiv": 41, "hf": "off"}, {},
                        [{"site": "bilibili", "what": "search", "q": "单原子催化", "found": 2, "ukeys": ["bilibili:a", "bilibili:b"], "error": ""}],
                        {"bilibili:a"})
    r = service.last_round("local")
    assert r["rows"][0] == {"site": "arxiv", "what": "new", "q": "", "found": 41, "new": None, "error": ""}
    assert r["rows"][-1]["new"] == 1
