"""Agent Reach, an optional local CLI the feed reads through: a fake ``agent-reach`` stands in for it here.

What is checked: its JSON is mapped to feed items; ``ok: false`` becomes a SourceError with its hint; a command
that hangs is stopped; nothing happens when it is not installed; the setup checklist offers to install it (the
pinned release, never PyPI) and says what installing does; keys go on stdin, never in the arguments; its skill is
taken out only of the folder chosen, and only if it is its own; the login channels are asked at the feed's cadence.
"""

import asyncio
import json
import os
import sys
import time

import pytest

from tests.test_api import client  # noqa: F401

FAKE = '''#!{python}
import json, os, sys, time
plan = json.load(open(os.environ["FAKE_REACH_PLAN"]))
args = sys.argv[1:]
data = sys.stdin.read() if not sys.stdin.isatty() else ""
with open(os.environ["FAKE_REACH_PLAN"] + ".log", "a") as f:
    f.write(json.dumps({{"args": args, "stdin": data}}) + "\\n")
for prefix, answer in plan.items():
    if " ".join(args).startswith(prefix):
        time.sleep(answer.get("sleep", 0))
        print("some upstream chatter")
        print(json.dumps(answer["out"]))
        sys.exit(0 if answer["out"].get("ok") else 1)
print(json.dumps({{"schema_version": 1, "ok": False, "error": {{"code": "BAD_INPUT", "message": "unknown", "hint": "no such command"}}}}))
sys.exit(1)
'''


def ok(channel, action, items):
    return {"out": {"schema_version": 1, "ok": True, "channel": channel, "action": action, "backend": "x",
                    "items": items, "meta": {}, "error": None}}


def result(action, res):
    return {"out": {"schema_version": 1, "ok": True, "action": action, "result": res, "error": None}}


def failed(code, hint):
    return {"out": {"schema_version": 1, "ok": False, "error": {"code": code, "message": "upstream said no", "hint": hint}}}


@pytest.fixture
def fake_reach(tmp_path, monkeypatch):
    """An ``agent-reach`` that answers from a plan ({argv prefix: answer}); returns (set_plan, calls)."""
    exe = tmp_path / "bin" / "agent-reach"
    exe.parent.mkdir()
    exe.write_text(FAKE.format(python=sys.executable))
    exe.chmod(0o755)
    plan_file = tmp_path / "plan.json"
    plan_file.write_text("{}")
    monkeypatch.setenv("AURORA_AGENT_REACH", str(exe))
    monkeypatch.setenv("FAKE_REACH_PLAN", str(plan_file))

    def set_plan(plan):
        plan_file.write_text(json.dumps(plan))

    def calls():
        log = tmp_path / "plan.json.log"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    return set_plan, calls


POST = {"title": "Diffusion models for crystal structures, a thread", "url": "https://www.reddit.com/r/ml/comments/abc/x/",
        "author": "sample_user", "published_at": "2026-12-01T08:00:00Z", "text": "A long post about it https://arxiv.org/abs/2501.00001",
        "raw": {"num_comments": 12}}


def test_its_json_becomes_feed_items(fake_reach):
    from aurora.feed.sources import Sources
    set_plan, calls = fake_reach
    set_plan({"reddit subreddit": ok("reddit", "subreddit", [POST]),
              "twitter search": ok("twitter", "search", [{"title": "", "url": "https://x.com/someone/status/42",
                                                          "author": "someone", "published_at": None, "text": "New paper out", "raw": {}}])})
    src = Sources()
    items = asyncio.run(src.reach_posts("reddit", "subreddit", "ml", limit=5))
    assert len(items) == 1
    it = items[0]
    assert it["kind"] == "discussion" and it["src"] == "reddit" and it["source"] == "Reddit · r/ml"
    assert it["ukey"] == "reddit:" + POST["url"] and it["extra"] == "12 replies" and it["people"] == [["sample_user", ""]]
    assert it["links"] == ["https://arxiv.org/abs/2501.00001"] and it["published_at"] > 0
    assert calls()[0]["args"][:5] == ["reddit", "subreddit", "ml", "--limit", "5"]
    x = asyncio.run(src.reach_posts("twitter", "search", "crystal diffusion"))
    # the same post as the browser extension's, so it is not kept twice
    assert x[0]["ukey"] == "x:42" and x[0]["src"] == "x" and x[0]["title"] == "New paper out"


def test_ok_false_is_a_source_error_with_its_hint(fake_reach):
    from aurora.feed.sources import ReachMissing, SourceError, Sources
    set_plan, _ = fake_reach
    set_plan({"xiaohongshu search": failed("NEED_LOGIN", "Log in to Xiaohongshu in the Agent Reach browser")})
    with pytest.raises(SourceError) as e:
        asyncio.run(Sources().reach_posts("xiaohongshu", "search", "materials"))
    assert "Log in to Xiaohongshu in the Agent Reach browser" in str(e.value) and not isinstance(e.value, ReachMissing)


def test_a_command_that_hangs_is_stopped(fake_reach):
    from aurora.feed import reach
    from aurora.feed.sources import SourceError, Sources
    set_plan, _ = fake_reach
    set_plan({"v2ex hot": {**ok("v2ex", "hot", []), "sleep": 5}})
    t = time.time()
    with pytest.raises(SourceError, match="did not answer"):
        asyncio.run(Sources().reach("v2ex", "hot", timeout=0.5))
    assert time.time() - t < 4
    with pytest.raises(reach.ReachFailed, match="did not answer"):
        reach.run_sync(["v2ex", "hot"], timeout=0.5)


def test_not_installed_the_feed_goes_on_as_before(monkeypatch, tmp_path):
    from aurora.auth.permissions import LOCAL_USER
    from aurora.feed import reach, service
    from aurora.feed.sources import ReachMissing, Sources
    assert not reach.installed() and reach.channels() == [] and reach.version() == ""
    with pytest.raises(ReachMissing):
        asyncio.run(Sources().reach_posts("v2ex", "hot"))
    cfg = {**service.DEFAULTS, "sources": ["x", "forums"], "reach": [{"channel": "v2ex", "what": "hot", "value": ""}]}
    assert asyncio.run(service._reach_gather(LOCAL_USER, Sources(), cfg)) == ([], {}, {})
    assert asyncio.run(service._transcripts("u", Sources(), [{"item_id": "1", "kind": "video"}], None)) == 0


def test_forums_and_x_through_it_at_the_feeds_cadence(fake_reach, monkeypatch):
    from aurora.auth.store import auth_store
    from aurora.auth.permissions import LOCAL_USER
    from aurora.feed import brief, service
    from aurora.feed.sources import Sources
    set_plan, calls = fake_reach
    set_plan({"reddit search": ok("reddit", "search", [POST]), "v2ex node": ok("v2ex", "node", []),
              "twitter search": ok("twitter", "search", [])})

    async def searches(user, cfg):
        return [{"q": "crystal diffusion", "why": ""}]
    monkeypatch.setattr(brief, "x_searches", searches)
    cfg = {**service.DEFAULTS, "sources": ["x", "forums"], "reach": [
        {"channel": "reddit", "what": "search", "value": "crystal diffusion"}, {"channel": "v2ex", "what": "node", "value": "python"}]}
    items, counts, problems = asyncio.run(service._reach_gather(LOCAL_USER, Sources(), cfg))
    assert counts == {"reddit": 1, "v2ex": 0, "x": 0} and not problems and items[0]["src"] == "reddit"
    asked = [c["args"][:2] for c in calls()]
    assert ["twitter", "search"] in asked   # the extension has not read X lately
    # a refresh soon after: V2EX (no login) is asked again; Reddit and X (as a logged-in person) are not
    n = len(calls())
    asyncio.run(service._reach_gather(LOCAL_USER, Sources(), cfg))
    assert [c["args"][:2] for c in calls()[n:]] == [["v2ex", "node"]]
    # the extension read X a moment ago: X is left to it
    auth_store.set_pref(LOCAL_USER.user_id, "feed_reach_calls", {})
    auth_store.set_pref(LOCAL_USER.user_id, "feed_x_read", {"at": time.time(), "posts": 30, "pages": {}})
    n = len(calls())
    asyncio.run(service._reach_gather(LOCAL_USER, Sources(), cfg))
    assert ["twitter", "search"] not in [c["args"][:2] for c in calls()[n:]]


def test_transcripts_for_the_picked_videos(fake_reach):
    from aurora.feed import service
    from aurora.feed.sources import Sources
    from aurora.feed.store import feed_store
    set_plan, calls = fake_reach
    words = "In this talk we show that the model recovers known crystal structures. " * 10
    set_plan({"youtube subtitle": ok("youtube", "subtitle", [{"title": "t", "url": "u", "author": "", "published_at": None,
                                                              "text": words, "raw": {}}])})
    rows = []
    for i, rel in enumerate((4, 1)):
        row, _ = feed_store.add_item("u", {"ukey": f"youtube:{i}", "kind": "video", "src": "youtube", "source": "YouTube · Lab",
                                          "url": f"https://www.youtube.com/watch?v=vid{i}", "title": f"Talk {i}", "summary": "",
                                          "people": [], "extra": "", "published_at": time.time()})
        feed_store.set_ranks(row["item_id"], [("c1", rel, "why")])
        rows.append(row)
    assert asyncio.run(service._transcripts("u", Sources(), rows, None)) == 1
    picked, other = feed_store.item(rows[0]["item_id"]), feed_store.item(rows[1]["item_id"])
    assert picked["summary"].startswith("In this talk") and "from its transcript" in picked["extra"]
    assert other["summary"] == "" and [c["args"][:2] for c in calls()] == [["youtube", "subtitle"]]


def test_the_setup_checklist_offers_it_and_says_what_installing_does(client, monkeypatch):  # noqa: F811
    from aurora.api.routes import setup
    from aurora.feed import reach
    item = next(c for c in client.get("/api/setup").json()["checks"] if c["key"] == "agent_reach")
    assert not item["ok"] and not item["required"] and item["action"] == "install"
    assert "~/.agent-reach/" in item["note"] and "Chrome" in item["note"] and "skills folders" in item["note"]
    started = []

    class Proc:
        def __init__(self, cmd, **kw):
            started.append(cmd)

        def poll(self):
            return None
    monkeypatch.setattr(setup, "_run", lambda cmd, timeout=15: (1, ""))
    from aurora.core import requirements
    monkeypatch.setattr(requirements, "_docker_ok", lambda: (False, "not here"))
    monkeypatch.setattr(setup.subprocess, "Popen", Proc)
    monkeypatch.setattr(setup, "_installs", {})
    r = client.post("/api/setup/agent-reach")
    assert r.status_code == 200, r.text
    script = started[0][-1]
    assert started[0][:2] == ["bash", "-c"]
    assert "uv tool install --force https://github.com/Panniantong/Agent-Reach/releases/download/v1.6.1/agent-reach.zip" in script
    assert "latest" not in script and "pypi" not in script.lower() and "pip install" not in script
    assert script.index("astral.sh/uv/install.sh") < script.index("uv tool install") < script.index("agent-reach\" setup")
    assert next(c for c in r.json()["checks"] if c["key"] == "agent_reach")["action"] == "installing"
    client.post("/api/setup/agent-reach")
    assert len(started) == 1
    assert reach.INSTALL_MARK in script         # recognised after a restart, so not started twice


def test_installed_it_is_ok_when_its_version_prints_json(client, fake_reach):  # noqa: F811
    set_plan, _ = fake_reach
    set_plan({"version": result("version", {"version": "1.6.1", "install_method": "uv"}),
              "skill": result("skill", {"links": [], "copies": []})})
    item = next(c for c in client.get("/api/setup").json()["checks"] if c["key"] == "agent_reach")
    assert item["ok"] and item["detail"] == "version 1.6.1" and item["action"] == ""
    set_plan({})
    item = next(c for c in client.get("/api/setup").json()["checks"] if c["key"] == "agent_reach")
    assert not item["ok"] and "does not answer" in item["detail"]


def test_a_key_goes_on_stdin_never_in_the_arguments(client, fake_reach, monkeypatch):  # noqa: F811
    set_plan, calls = fake_reach
    secret = "gsk_" + "s" * 40
    monkeypatch.setenv("GROQ_API_KEY", secret)
    set_plan({"configure groq-key": result("configure", {"key": "groq-key"}), "version": result("version", {"version": "1.6.1"}),
              "doctor": result("doctor", {"channels": []}), "skill": result("skill", {"links": [], "copies": []})})
    r = client.post("/api/reach/key", json={"which": "groq"})
    assert r.status_code == 200, r.text and secret not in r.text
    call = next(c for c in calls() if c["args"][0] == "configure")
    assert call["args"] == ["configure", "groq-key", "--stdin"] and call["stdin"] == secret
    assert client.post("/api/reach/key", json={"which": "openai"}).status_code == 400   # Pippin has none


def test_the_sources_page_sees_its_channels(client, fake_reach):  # noqa: F811
    set_plan, _ = fake_reach
    set_plan({"version": result("version", {"version": "1.6.1"}), "skill": result("skill", {"links": [], "copies": []}),
              "doctor": result("doctor", {"channels": [
                  {"channel": "reddit", "level": "optional", "status": "needs_login", "problems": ["not logged in"]},
                  {"channel": "v2ex", "level": "default", "status": "ready", "problems": []},
                  {"channel": "github", "level": "default", "status": "ready", "problems": []}]})})
    r = client.get("/api/reach").json()
    assert r["installed"] and [c["channel"] for c in r["channels"]] == ["reddit", "v2ex"]
    assert r["channels"][0]["login"] and r["channels"][0]["status"] == "needs_login"
    assert client.post("/api/reach/channel", json={"channel": "github"}).status_code == 400
    assert client.put("/api/feed/settings", json={"reach": [{"channel": "reddit", "what": "node", "value": "x"}]}).status_code == 400
    r = client.put("/api/feed/settings", json={"reach": [{"channel": "reddit", "what": "subreddit", "value": " MachineLearning "}]})
    assert r.status_code == 200 and r.json()["reach"] == [{"channel": "reddit", "what": "subreddit", "value": "MachineLearning"}]


def test_its_skill_is_taken_out_only_where_chosen_and_only_if_its_own(fake_reach, tmp_path, monkeypatch):
    from aurora.feed import reach
    set_plan, _ = fake_reach
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    real = tmp_path / "home" / ".agents" / "skills" / "agent-reach"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_text("---\nname: agent-reach\n---\n")
    claude, cursor, other = (tmp_path / "home" / d / "skills" for d in (".claude", ".cursor", ".gemini"))
    for d in (claude, cursor, other):
        d.mkdir(parents=True)
    os.symlink(real, claude / "agent-reach")
    (cursor / "agent-reach").mkdir()
    (cursor / "agent-reach" / "SKILL.md").write_text("---\nname: agent-reach\n---\n")
    (other / "agent-reach").mkdir()
    (other / "agent-reach" / "SKILL.md").write_text("---\nname: something-else\n---\n")
    set_plan({"skill unlink": failed("BAD_INPUT", "unknown command"),   # 1.6.1 has no `skill unlink`
              "skill": result("skill", {"links": [str(claude / "agent-reach")],
                                        "copies": [str(cursor / "agent-reach"), str(other / "agent-reach")]})})
    assert reach.unlink_skill(str(claude)) == {"removed": str(claude / "agent-reach"), "remembered": False}
    assert not os.path.lexists(claude / "agent-reach") and real.exists()
    reach.unlink_skill(str(cursor))
    assert not (cursor / "agent-reach").exists()
    with pytest.raises(reach.ReachFailed, match="not Agent Reach's"):
        reach.unlink_skill(str(other))
    assert (other / "agent-reach" / "SKILL.md").exists()
    with pytest.raises(reach.ReachFailed, match="no Agent Reach skill"):
        reach.unlink_skill(str(tmp_path / "home"))
