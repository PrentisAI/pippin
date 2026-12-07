"""Tell Pip what you want from the dailies: a change card (nothing changes until it is applied)."""

from types import SimpleNamespace

from aurora.feed import tell
from tests.test_feed import client, sources  # noqa: F401  (fixtures)

CFG = {"topics": ["agent memory"], "keywords": [], "sources": ["arxiv", "hf", "x"],
       "digest": {"at": "08:30", "at2": "20:30", "skip": True}}


def test_the_rules_read_sources_times_and_topics():
    r = tell.by_rules("X is too noisy, more on MLIP benchmarks for surfaces", "news", CFG)
    assert [(c["op"], c.get("value")) for c in r["changes"]] == [("off", "x"), ("look", "MLIP benchmarks for surfaces")]
    assert all(c["label"] for c in r["changes"])
    r = tell.by_rules("Papers once a week, on Monday", "papers", CFG)
    assert r["changes"] == [{"op": "times", "at": "08:30", "at2": "", "label": "Write it once a day, at 08:30"}]
    assert "weekly" in r["note"]
    r = tell.by_rules("less agent memory", "papers", CFG)
    assert r["changes"][0]["op"] == "unlook" and r["changes"][0]["value"] == "agent memory"
    r = tell.by_rules("no more leaderboards", "news", CFG)
    assert r["changes"] == [] and "Not for me" in r["note"]


def test_only_changes_that_exist_and_change_something_pass():
    out = tell.check([{"op": "on", "value": "arxiv"}, {"op": "on", "value": "blogs"}, {"op": "off", "value": "nope"},
                      {"op": "look", "value": "agent memory"}, {"op": "times", "at": "8:30pm"}, {"op": "rm -rf"},
                      {"op": "skip", "value": False}, "junk"], CFG)
    assert [(c["op"], c.get("value")) for c in out] == [("on", "blogs"), ("skip", False)]


def test_the_endpoint_proposes_and_changes_nothing(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr("aurora.feed.service._access_for", lambda user: SimpleNamespace(api_key=""))
    before = client.get("/api/feed/following").json()
    r = client.post("/api/feed/tell", json={"text": "Bluesky please, and only in the morning", "daily": "news"})
    assert r.status_code == 200
    ops = [c["op"] for c in r.json()["changes"]]
    assert "times" in ops
    assert client.get("/api/feed/following").json()["sources"] == before["sources"]
    assert client.post("/api/feed/tell", json={"text": "  "}).status_code == 400


# ---------------------------------------------------------------------------- talking it over

def test_a_conversation_builds_a_draft_turn_by_turn_without_a_model():
    msgs = [{"who": "me", "text": "Bluesky please"}]
    r = tell.talk_by_rules(msgs, [], "news", CFG)
    assert [(c["op"], c["value"], c["on"]) for c in r["draft"]] == [("on", "social", True)]
    assert r["chips"] == ["That’s all"] and "draft" in r["reply"]
    # the next turn adds to the draft; an unticked change stays unticked
    draft = [{**r["draft"][0], "on": False}]
    msgs += [{"who": "pip", "text": r["reply"]}, {"who": "me", "text": "and only in the morning"}]
    r = tell.talk_by_rules(msgs, draft, "news", CFG)
    assert [(c["op"], c["on"]) for c in r["draft"]] == [("on", False), ("times", True)]
    # a newer time replaces the older one
    msgs += [{"who": "pip", "text": r["reply"]}, {"who": "me", "text": "morning and evening"}]
    r = tell.talk_by_rules(msgs, r["draft"], "news", CFG)
    assert [c["op"] for c in r["draft"]].count("times") == 1
    # "that's all" closes it, without changing the draft
    msgs += [{"who": "pip", "text": r["reply"]}, {"who": "me", "text": "That's all"}]
    end = tell.talk_by_rules(msgs, r["draft"], "news", CFG)
    assert end["draft"] == r["draft"] and end["chips"] == [] and "apply" in end["reply"].lower()


def test_pip_says_what_it_cannot_change_rather_than_inventing_it():
    r = tell.talk_by_rules([{"who": "me", "text": "X once a week is enough"}], [], "news", CFG)
    assert "weekly" in r["reply"] and r["chips"] == ["Once a day, then", "Leave it as it is"]
    assert all(c["op"] == "times" for c in r["draft"])
    r = tell.talk_by_rules([{"who": "me", "text": "hmm"}], [], "papers", CFG)
    assert r["draft"] == [] or all(c["op"] == "look" for c in r["draft"])


def test_the_model_draft_is_checked_and_keeps_what_was_unticked(client, monkeypatch):  # noqa: F811
    import asyncio

    from aurora.feed import service

    class Reply:
        def __init__(self, text):
            self.choices = [SimpleNamespace(message=SimpleNamespace(content=text))]

    class Fake:
        def __init__(self):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def create(self, **kw):
            assert "unticked" in kw["messages"][0]["content"]
            return Reply('{"reply": "Which ones: all of them, or only Bluesky?", "chips": ["All of them", "Only Bluesky", "x", "y"], '
                         '"draft": [{"op": "on", "value": "social", "label": "Follow Bluesky", "on": false}, '
                         '{"op": "on", "value": "nowhere", "label": "made up"}, {"op": "weekly", "label": "made up too"}]}')
    monkeypatch.setattr(service, "_access_for", lambda user: SimpleNamespace(api_key="k", model="m"))
    monkeypatch.setattr("aurora.brainstorm.agents._client", lambda access: Fake())
    r = asyncio.run(tell.talk(None, CFG, "news", [{"who": "me", "text": "more posts"}],
                              [{"op": "on", "value": "social", "label": "Follow Bluesky", "on": False}]))
    assert r["reply"].startswith("Which ones") and len(r["chips"]) == 3
    assert [(c["op"], c["value"], c["on"]) for c in r["draft"]] == [("on", "social", False)]


def test_the_talk_endpoint_changes_nothing(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr("aurora.feed.service._access_for", lambda user: SimpleNamespace(api_key=""))
    before = client.get("/api/feed/following").json()
    r = client.post("/api/feed/talk", json={"daily": "news", "msgs": [{"who": "me", "text": "only in the morning"}], "draft": []})
    assert r.status_code == 200 and r.json()["reply"]
    assert client.get("/api/feed/following").json()["digest"] == before["digest"]
    assert client.post("/api/feed/talk", json={"daily": "news", "msgs": [], "draft": []}).status_code == 400
