"""The briefing: arXiv, HF and X as one pool, a paper seen in several places as one item, chosen and written up."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from pippin.brainstorm import agents as ag
from pippin.feed import brief
from pippin.feed import service as svc
from pippin.feed.sources import paper_ids_in
from pippin.feed.store import feed_store, merge_signals
from tests.test_feed import _project, client, sources  # noqa: F401  (fixtures)


def _paper(aid, title, **signals):
    return {"ukey": f"arxiv:{aid}", "kind": "paper", "src": "arxiv", "title": title, "url": f"https://arxiv.org/abs/{aid}",
            "summary": f"{title}. We study it carefully and find something.", "signals": signals}


def test_one_paper_seen_in_three_places_is_one_item_with_its_signals():
    a, new = feed_store.add_item("u_sig", _paper("2611.00001", "Agents that plan", arxiv="cs.AI"))
    assert new
    _, new = feed_store.add_item("u_sig", _paper("2611.00001", "Agents that plan", hf=40))
    assert not new
    feed_store.add_item("u_sig", {"ukey": "arxiv:2611.00001", "signals": {"x": [{"who": "Ada", "url": "https://x.com/a/status/1"}]}})
    feed_store.add_item("u_sig", {"ukey": "arxiv:2611.00001", "signals": {"x": [{"who": "Ada", "url": "https://x.com/a/status/1"},
                                                                              {"who": "Ben", "url": "https://x.com/b/status/2"}]}})
    row = feed_store.item(a["item_id"])
    assert row["signals"]["arxiv"] == "cs.AI" and row["signals"]["hf"] == 40
    assert [m["who"] for m in row["signals"]["x"]] == ["Ada", "Ben"]
    assert row["touched_at"] > 0 and row in feed_store.news("u_sig", time.time() - 5)
    assert merge_signals({"hf": 50}, {"hf": 3}) == {"hf": 50}
    assert brief.signals_line(row, "zh") == "arXiv cs.AI · HF 40 赞 · X 上：Ada、Ben"


def test_paper_links_in_posts():
    assert paper_ids_in(["https://huggingface.co/papers/2611.09124"]) == ("2611.09124", "")
    assert paper_ids_in(["https://www.alphaxiv.org/abs/2611.05791v2"]) == ("2611.05791", "")
    assert paper_ids_in(["https://arxiv.org/pdf/2611.10404v1"]) == ("2611.10404", "")
    assert paper_ids_in(["https://example.com/blog"]) == ("", "")


def test_names_match_strictly():
    assert svc.same_author("Maya Okafor", "M. Okafor") and svc.same_author("Maya J. Okafor", "Maya Okafor")
    assert not svc.same_author("Yu Su", "Yulin Su") and not svc.same_author("Chidi Okafor", "Maya Okafor")
    assert not svc.same_author("Yu Su", "Tongming Su") and svc.same_author("Yu Su", "Y. Su")


def test_x_posts_read_by_the_extension_become_paper_mentions(client, monkeypatch):  # noqa: F811
    src = svc.sources()

    async def resolve(urls):
        return ["https://arxiv.org/abs/2611.11929" if u.startswith("https://t.co/") else u for u in urls]

    async def arxiv_ids(ids):
        return [_paper(i, "Can LLM Agents Organize Their Own Memory?", arxiv="arXiv") for i in ids]
    monkeypatch.setattr(src, "resolve", resolve)
    monkeypatch.setattr(src, "arxiv_ids", arxiv_ids)
    due = client.get("/api/feed/x/due").json()
    assert due[0] == {"url": "https://x.com/home", "platform": "x", "scrolls": 5, "tab": "Following|正在关注|關注中|フォロー中"}
    assert due[1]["search"] == "url:arxiv.org filter:follows" and due[1]["url"].startswith("https://x.com/search?q=url%3Aarxiv.org")
    posts = [{"id": "1", "url": "https://x.com/ada/status/1", "author": "Ada Lovelace",
              "text": "Agents that write their own memory as plain documents. Worth a read.", "links": ["https://t.co/abc"]},
             {"id": "2", "url": "https://x.com/ben/status/2", "author": "Ben", "text": "Lunch was great today, honestly the best",
              "links": []}]
    r = client.post("/api/feed/x/items", json={"page": "https://x.com/home", "items": posts}).json()
    assert r == {"posts": 2, "papers": 1}                              # no "next": the extension still had pages
    paper = next(i for i in feed_store.items("local", 0) if i["ukey"] == "arxiv:2611.11929")
    assert paper["signals"]["x"][0]["who"] == "Ada Lovelace" and "plain documents" in paper["signals"]["x"][0]["text"]
    assert client.get("/api/feed/x/due").json() == []                 # read just now
    assert len(client.get("/api/feed/x/due?now=1").json()) == 2       # unless you ask
    assert client.get("/api/feed/following").json()["x_read"]["posts"] == 2
    client.post("/api/feed/x/items", json={"page": "https://x.com/search?q=a", "items": [], "error": "not signed in"})
    read = client.get("/api/feed/following").json()["x_read"]
    assert read["posts"] == 2 and read["error"] == "" and read["pages"]["https://x.com/search?q=a"]["error"] == "not signed in"
    # the same paper named again by someone else: one item, two voices
    posts[1] = {**posts[1], "id": "3", "url": "https://x.com/cy/status/3", "author": "Cy", "text": "see https://arxiv.org/abs/2611.11929 !!!"}
    asyncio.run(svc.take_x(svc_user(), posts))
    paper = feed_store.item(paper["item_id"])
    assert {m["who"] for m in paper["signals"]["x"]} == {"Ada Lovelace", "Cy"}


def svc_user():
    from pippin.auth.permissions import LOCAL_USER
    return LOCAL_USER


def test_settings_for_sources_x_pages_and_language(client):  # noqa: F811
    assert client.put("/api/feed/settings", json={"sources": ["arxiv", "tiktok"]}).status_code == 400
    assert client.put("/api/feed/settings", json={"x_pages": ["https://example.com/feed"]}).status_code == 400
    assert client.put("/api/feed/settings", json={"digest": {"lang": "fr"}}).status_code == 400
    f = client.put("/api/feed/settings", json={"sources": ["x", "arxiv"], "x_pages": ["https://x.com/i/lists/123"],
                                               "digest": {"lang": "zh"}}).json()
    assert f["sources"] == ["arxiv", "x"] and f["x_pages"] == ["https://x.com/i/lists/123"] and f["digest"]["lang"] == "zh"
    assert svc.DEFAULTS["sources"] == ["arxiv", "hf", "x"]


def test_examples_and_the_scripted_demo_are_not_what_you_work_on(client, monkeypatch):  # noqa: F811
    from pippin.api.routes.setup import DEMO_OBJECTIVE
    mine = _project(client)
    demo = client.post("/api/campaigns", json={"name": "Demo", "objective": DEMO_OBJECTIVE})
    ids = {p["campaign_id"] for p in svc.project_profiles(svc_user())}
    assert mine in ids and (demo.status_code >= 400 or demo.json().get("campaign_id") not in ids)
    assert not any(i.startswith("ex_") for i in ids)


class Writer:
    def __init__(self, answer):
        self.answer, self.prompts, self.models = answer, [], []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, *, model, messages, **kw):
        self.prompts.append(messages[0]["content"])
        self.models.append(model)
        body = self.answer(messages[0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(body, ensure_ascii=False)))])


@pytest.fixture()
def pool_of_three():
    uid = "local"
    ids = []
    for aid, title, sig in (("2611.10001", "Agents organise their own memory", {"arxiv": "cs.AI", "x": [{"who": "Ada", "url": "https://x.com/a/status/9", "text": "great"}]}),
                            ("2611.10002", "A world model infrastructure", {"hf": 34}),
                            ("2611.10003", "Gaussian splats for rooms", {"arxiv": "cs.CV"})):
        row, _ = feed_store.add_item(uid, _paper(aid, title, **sig))
        ids.append(row["item_id"])
    return ids


def test_the_model_chooses_groups_and_writes_each_with_its_links(client, monkeypatch, pool_of_three):  # noqa: F811
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")
    a, b, c = pool_of_three

    def answer(prompt):
        return {"headline": "两篇值得看。", "sections": [
            {"title": "Agent 记忆", "items": [{"id": a, "gist": "让 agent 用普通文档组织自己的记忆。", "why": "和你保存的记忆基准直接相关。"}]},
            {"title": "热门", "items": [{"id": b, "gist": "占位", "why": "HF 34 赞，近期讨论点。"},
                                       {"id": "f_made_up", "gist": "x", "why": "y"}]}]}
    w = Writer(answer)
    monkeypatch.setattr(ag, "client_factory", lambda access: w)
    client.put("/api/feed/settings", json={"topics": ["cs.AI"], "keywords": ["agent memory"], "digest": {"lang": "zh"}})
    got = asyncio.run(brief.compose(svc_user(), svc.settings("local"), time.time() - 600, chat=True, base="https://pippin.example"))
    title, text, numbered = got
    assert title.startswith("Pippin 简报 · ") and numbered == [a, b]
    assert "【Agent 记忆】" in text and "1. Agents organise their own memory" in text and "和你保存的记忆基准直接相关。" in text
    assert "X 上：Ada" in text and "https://x.com/a/status/9" in text and f"https://pippin.example/?feed={a}" in text
    assert "https://huggingface.co/papers/2611.10002" in text and "占位" not in text      # a garbled gist: the abstract
    assert "回复「读 2」" in text and "Gaussian splats" not in text
    assert w.models == [brief.MODEL] and "agent memory" in w.prompts[0] and "Simplified Chinese" in w.prompts[0]


def test_nothing_worth_it_means_no_briefing_and_no_model_means_the_most_talked_about(client, monkeypatch, pool_of_three):  # noqa: F811
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")
    monkeypatch.setattr(ag, "client_factory", lambda access: Writer(lambda p: {"headline": "", "sections": []}))
    assert asyncio.run(brief.compose(svc_user(), svc.settings("local"), time.time() - 600, chat=False, base="")) is None
    monkeypatch.delenv("OPENROUTER_API_KEY")
    title, text, numbered = asyncio.run(brief.compose(svc_user(), svc.settings("local"), time.time() - 600, chat=False, base=""))
    assert title.startswith("Pippin briefing · ") and numbered[-1] == pool_of_three[2]   # seen nowhere else: last


def test_pippin_works_out_what_to_search_x_for(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")

    def answer(prompt):
        return {"searches": [{"q": "url:arxiv.org filter:follows", "why": "who you follow"},
                             {"q": '("agent memory" OR "episodic memory") (url:arxiv.org OR url:huggingface.co/papers)', "why": "memory"},
                             {"q": "see https://evil.example", "why": "a link"}, {"q": "x" * 300}]}
    w = Writer(answer)
    monkeypatch.setattr(ag, "client_factory", lambda access: w)
    client.put("/api/feed/settings", json={"keywords": ["agent memory"]})
    got = asyncio.run(brief.x_searches(svc_user(), svc.settings("local")))
    assert [g["q"] for g in got] == ["url:arxiv.org filter:follows",
                                     '("agent memory" OR "episodic memory") (url:arxiv.org OR url:huggingface.co/papers)']
    assert "agent memory" in w.prompts[0]
    asyncio.run(brief.x_searches(svc_user(), svc.settings("local")))
    assert len(w.prompts) == 1                                   # kept until the interests change
    client.put("/api/feed/settings", json={"keywords": ["agent memory", "AI scientist"]})
    asyncio.run(brief.x_searches(svc_user(), svc.settings("local")))
    assert len(w.prompts) == 2
    f = client.get("/api/feed/following").json()
    assert f["x_search"] is True and f["x_searches"][1]["url"].startswith("https://x.com/search?q=%28%22agent")
    client.put("/api/feed/settings", json={"x_search": False})
    from pippin.auth.store import auth_store
    auth_store.set_pref("local", "feed_x_read", {})
    assert [p["url"] for p in client.get("/api/feed/x/due").json()] == ["https://x.com/home"]


def test_a_round_of_x_searches_decides_the_next_from_what_came_up(client, monkeypatch):  # noqa: F811
    """Pippin starts from what you care about, looks at what each search found, and sends the next searches when
    the extension has read everything; at most x_max_searches a round."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")
    src = svc.sources()

    async def resolve(urls):
        return urls

    async def arxiv_ids(ids):
        return [_paper(i, f"Paper {i}", arxiv="arXiv") for i in ids]
    monkeypatch.setattr(src, "resolve", resolve)
    monkeypatch.setattr(src, "arxiv_ids", arxiv_ids)
    plans = []

    def answer(prompt):
        if "decide what to search next" in prompt:
            plans.append(prompt)
            if len(plans) == 1:
                return {"searches": [{"q": "from:jcniebles url:arxiv.org", "why": "keeps posting video agents"},
                                     {"q": "url:arxiv.org filter:follows", "why": "again"},     # already run
                                     {"q": '"working memory" url:arxiv.org', "why": "a term that came up"}]}
            return {"searches": [{"q": f"more {len(plans)}", "why": "more"}]}
        return {"searches": [{"q": "url:arxiv.org filter:follows", "why": "who you follow"},
                             {"q": '"video agents" url:arxiv.org', "why": "video"}]}
    monkeypatch.setattr(ag, "client_factory", lambda access: Writer(answer))
    client.put("/api/feed/settings", json={"keywords": ["video agents"], "x_max_searches": 4, "x_pages": ["https://x.com/home"]})
    queue = client.get("/api/feed/x/due?now=1").json()
    assert [p.get("search", "") for p in queue] == ["", "url:arxiv.org filter:follows", '"video agents" url:arxiv.org']

    def post(page, n):
        return {"id": f"{page['url'][-6:]}{n}", "url": f"https://x.com/jcniebles/status/{abs(hash(page['url'])) % 10**8}{n}",
                "author": "Juan Carlos Niebles", "text": f"Our new work on long video agents https://arxiv.org/abs/2611.2{n:04d}",
                "links": []}
    read = []
    n = 0
    while queue and n < 20:
        page = queue.pop(0)
        n += 1
        read.append(page.get("search", ""))
        r = client.post("/api/feed/x/items", json={"page": page["url"], "search": page.get("search", ""),
                                                  "items": [post(page, n)], "pending": len(queue)}).json()
        queue += r.get("next", [])
    assert read == ["", "url:arxiv.org filter:follows", '"video agents" url:arxiv.org',
                    "from:jcniebles url:arxiv.org", '"working memory" url:arxiv.org']     # 4 searches: the cap
    first = plans[0]
    assert "Paper 2611.20002 (new)" in first and "@jcniebles" in first and "2 more searches" in first
    rnd = client.get("/api/feed/following").json()["x_round"]
    assert rnd["finished"] and [x["q"] for x in rnd["searches"]][-1] == '"working memory" url:arxiv.org'
    assert rnd["searches"][0]["papers"] == 1 and rnd["searches"][2]["why"] == "keeps posting video agents"


def test_briefings_are_kept_and_one_can_be_written_here(client, monkeypatch, pool_of_three):  # noqa: F811
    """The Library's Briefing tab: the briefings of the last two weeks, and one written now, sent nowhere."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")
    a, b, _ = pool_of_three
    monkeypatch.setattr(ag, "client_factory", lambda access: Writer(lambda p: {"headline": "Two to read.", "sections": [
        {"title": "Memory", "items": [{"id": a, "gist": "Agents write their own memory as documents.", "why": "Close to your benchmark."}]},
        {"title": "Trending", "items": [{"id": b, "gist": "One stack for world models.", "why": "HF 34 upvotes today."}]}]}))
    assert client.get("/api/feed/briefings").json()["briefings"] == []
    r = client.post("/api/feed/briefings", json={"hours": 2})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["sent"] is False and got["headline"] == "Two to read." and [s["title"] for s in got["sections"]] == ["Memory", "Trending"]
    first = got["sections"][0]["items"][0]
    assert first["item_id"] == a and first["why"] == "Close to your benchmark." and first["is_paper"]
    assert {"label": "X · Ada", "url": "https://x.com/a/status/9"} in first["links"] and first["links"][0]["url"].startswith("https://arxiv.org/abs/")
    assert got["sections"][1]["items"][0]["links"][1] == {"label": "HF 34 upvotes", "url": "https://huggingface.co/papers/2611.10002"}
    from pippin.auth.store import auth_store
    assert not auth_store.get_pref("local", "feed_digest_items")              # "read 2" still means the last one sent
    client.post(f"/api/feed/items/{a}/save", json={"campaign_id": ""})
    listed = client.get("/api/feed/briefings").json()["briefings"]
    assert len(listed) == 1 and listed[0]["sections"][0]["items"][0]["saved"] is True
    # the one sent at its time is kept too, the latest first
    asyncio.run(svc.digest_note(svc_user(), since=time.time() - 600))
    listed = client.get("/api/feed/briefings").json()["briefings"]
    assert [x["sent"] for x in listed] == [True, False]
    monkeypatch.setattr(ag, "client_factory", lambda access: Writer(lambda p: {"headline": "", "sections": []}))
    assert client.post("/api/feed/briefings", json={"hours": 2}).status_code == 404


def test_blog_posts_shared_on_x_and_long_posts(client, monkeypatch):  # noqa: F811
    """A post sharing a blog post (not a paper) makes the post an item with who shared it; a long post is marked."""
    from pippin.feed.sources import article_links
    assert article_links(["https://x.com/a/status/1", "https://lilianweng.github.io/posts/agents/", "https://arxiv.org/abs/2611.1",
                          "https://youtu.be/x", "https://foo.substack.com/p/bar", "https://github.com/a/b",
                          "https://huggingface.co/papers?date=2026-11-10", "https://huggingface.co/blog/smolagents"]) == \
        ["https://lilianweng.github.io/posts/agents/", "https://foo.substack.com/p/bar", "https://huggingface.co/blog/smolagents"]
    src = svc.sources()
    fetched = []

    async def resolve(urls):
        return ["https://foo.substack.com/p/memory-is-search" if u.startswith("https://t.co/") else u for u in urls]

    async def article(url):
        fetched.append(url)
        return {"ukey": "url:" + url, "kind": "blog", "src": "web", "source": "foo.substack.com", "url": url,
                "title": "Memory is just search", "summary": "Why agent memory systems lose to a good search tool.",
                "people": [], "published_at": 0}
    monkeypatch.setattr(src, "resolve", resolve)
    monkeypatch.setattr(src, "article", article)
    posts = [{"id": "1", "url": "https://x.com/ada/status/1", "author": "Ada", "text": "Wrote up why memory is search",
              "links": ["https://t.co/q"]},
             {"id": "2", "url": "https://x.com/ben/status/2", "author": "Ben", "text": "Agreed with Ada's post: memory is search",
              "links": ["https://foo.substack.com/p/memory-is-search"]},
             {"id": "3", "url": "https://x.com/cy/status/3", "author": "Cy", "text": "A long thread. " + "Here is what I learned. " * 30,
              "links": []},
             {"id": "4", "url": "https://x.com/di/status/4", "author": "Di", "title": "long", "text": "Shortened by X, with Show more",
              "links": []}]
    r = asyncio.run(svc.take_x(svc_user(), posts))
    assert r["posts"] == 4 and [n["kind"] for n in r["named"]] == ["blog"] and fetched == ["https://foo.substack.com/p/memory-is-search"]
    blog = next(i for i in feed_store.items("local", 0) if i["kind"] == "blog")
    assert {m["who"] for m in blog["signals"]["x"]} == {"Ada", "Ben"} and blog["signals"]["site"] == "foo.substack.com"
    assert brief.signals_line(blog, "zh") == "博客 · foo.substack.com · X 上：Ada、Ben"
    long = next(i for i in feed_store.items("local", 0) if i["url"] == "https://x.com/cy/status/3")
    assert long["signals"] == {"long": True} and brief.signals_line(long, "en") == "X thread · Cy"
    assert next(i for i in feed_store.items("local", 0) if i["url"] == "https://x.com/di/status/4")["signals"] == {"long": True}
    assert brief.link_list(blog)[0] == {"label": "foo.substack.com", "url": "https://foo.substack.com/p/memory-is-search"}
    # the briefing sees them, marked
    items = brief.pool(svc_user(), svc.settings("local"), time.time() - 600)
    lines = "\n".join(brief._item_line(i, "en") for i in items)
    assert "[blog] Memory is just search" in lines and "[post long]" in lines
