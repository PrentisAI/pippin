"""Chat with Pip: side chats see what they grew from, bringing back (any way, to any chat), undo, remove, hide."""

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pippin.brainstorm import agents as ag
from pippin.brainstorm import chat as pip


def _reply(content=""):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=[]))])


class FakePip:
    """Pip answers with a question (so there is one to pick back up), and records what it was shown."""

    def __init__(self):
        self.seen = []
        self.answer = "Fine. What would you expect to see if that were wrong?"
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, *, model, messages, tools=None, **kw):
        if tools is None and len(messages) == 1:        # a summary to bring back
            return _reply("The potential orders; DFT decides.")
        self.seen.append(messages)
        return _reply(self.answer)


@pytest.fixture()
def model(monkeypatch):
    fake = FakePip()
    monkeypatch.setattr(ag, "client_factory", lambda access: fake)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-123456")
    return fake


@pytest.fixture()
def client(model):
    from pippin.api.app import create_app
    return TestClient(create_app())


def settle(c, chat_id, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/api/chat/chats/{chat_id}").json()
        if not r["pending"]:
            return r
        time.sleep(0.05)
    raise AssertionError("Pip did not finish")


def say(c, chat_id, text):
    r = c.post(f"/api/chat/chats/{chat_id}/messages", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def thread(view, chat_id):
    return next(x for x in view["chats"] if x["chat_id"] == chat_id)


def texts(view, chat_id):
    return [m["text"] for m in thread(view, chat_id)["messages"]]


def test_a_new_chat_is_named_after_its_first_message_and_pip_answers(client, model):
    chat = client.post("/api/chat/chats", json={}).json()
    assert chat["title"] == pip.NEW_CHAT and not chat["named"] and chat["project"] == ""
    # an empty chat is reused rather than piling up
    assert client.post("/api/chat/chats", json={}).json()["chat_id"] == chat["chat_id"]
    r = say(client, chat["chat_id"], "What if adsorbates steer which element comes to the surface?")
    assert r["named"] == "Adsorbates steer which element comes"
    view = settle(client, chat["chat_id"])
    assert view["named"] and [m["who"] for m in thread(view, chat["chat_id"])["messages"]] == ["you", "pip"]
    assert "You are Pip" in model.seen[0][0]["content"]
    # it does not show up among the brainstorms of your own space
    assert client.get("/api/brainstorm/spaces/global").json()["chats"] == []
    listed = client.get("/api/chat/chats").json()
    assert [c["chat_id"] for c in listed] == [chat["chat_id"]] and listed[0]["sides"] == []


def _main_with(client, n=3):
    cid = client.post("/api/chat/chats", json={}).json()["chat_id"]
    for i in range(n):
        say(client, cid, f"Main point {i + 1}.")
        settle(client, cid)
    return cid, settle(client, cid)


def test_a_side_chat_sees_exactly_what_it_grew_from(client, model):
    cid, view = _main_with(client, 3)
    main = thread(view, cid)["messages"]          # you, pip, you, pip, you, pip
    at = main[2]                                   # "Main point 2."
    side = client.post(f"/api/chat/chats/{cid}/side", json={"msg_id": at["msg_id"]}).json()["chat_id"]
    say(client, side, "Side question: does it hold for five elements?")
    view = settle(client, cid)
    s = thread(view, side)
    assert s["title"] == "Does it hold for five elements?" and s["parent"] == cid and s["from"] == at["msg_id"]
    # what it inherited: the main chat up to (and with) the message it started from, marked as the start
    assert [m["text"] for m in s["base"]] == [m["text"] for m in main[:3]]
    assert s["base"][-1]["hop"] == side and not any(m["hop"] for m in s["base"][:-1])
    # Pip saw exactly that, and the side chat itself; nothing said later in the main chat
    ctx = client.get(f"/api/chat/chats/{side}/context").json()
    assert [m["text"] for m in ctx] == [m["text"] for m in main[:3]] + [m["text"] for m in s["messages"]]
    seen = [m["content"] for m in model.seen[-1] if m["role"] in ("user", "assistant")]
    assert any("Main point 2." in x for x in seen) and not any("Main point 3." in x for x in seen)
    # a side chat of the side chat inherits the whole chain, across both levels
    first = s["messages"][0]
    nested = client.post(f"/api/chat/chats/{side}/side", json={"msg_id": first["msg_id"], "title": "Deeper"}).json()["chat_id"]
    view = settle(client, cid)
    n = thread(view, nested)
    assert [m["chat_id"] for m in n["base"]] == [cid] * 3 + [side]
    assert [m["hop"] for m in n["base"]] == ["", "", side, nested]
    listed = client.get("/api/chat/chats").json()[0]["sides"]
    assert [(x["chat_id"], x["depth"]) for x in listed] == [(side, 0), (nested, 1)]


def _side_with(client, n=2):
    cid, view = _main_with(client, 2)
    at = thread(view, cid)["messages"][-1]
    side = client.post(f"/api/chat/chats/{cid}/side", json={"msg_id": at["msg_id"]}).json()["chat_id"]
    for i in range(n):
        say(client, side, f"Side point {i + 1}.")
        settle(client, cid)
    return cid, side, settle(client, cid)


def test_bring_back_a_summary_then_pip_picks_the_question_back_up(client, model):
    cid, side, view = _side_with(client)
    assert thread(view, side)["status"]["word"] == "4 messages" and thread(view, side)["target"] == cid
    draft = client.post(f"/api/chat/chats/{side}/summary").json()["text"]
    assert draft == "The potential orders; DFT decides."
    r = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "summary", "text": draft + " (edited)"}).json()
    assert r["into"] == cid and r["into_title"] == "Main chat" and r["followup"]
    view = settle(client, cid)
    card = next(m for m in thread(view, cid)["messages"] if m["kind"] == "merge")
    assert card["text"] == draft + " (edited)" and card["merge"]["mode"] == "summary"
    assert texts(view, cid)[-1] == "Noted. Picking up where we were: what would you expect to see if that were wrong?"
    assert thread(view, side)["status"]["word"] == "brought back ✓"
    # Pip reads it in the main chat from now on
    ctx = client.get(f"/api/chat/chats/{cid}/context").json()
    assert any("Brought back from the side chat" in m["text"] and "(edited)" in m["text"] for m in ctx)
    # more talk on the side: brought back · N more since, and only the newer messages go next time
    say(client, side, "One more thing.")
    view = settle(client, cid)
    assert thread(view, side)["status"]["word"] == "brought back · 2 more since"
    r = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "whole"}).json()
    view = settle(client, cid)
    card = next(m for m in thread(view, cid)["messages"] if m["msg_id"] == r["card"])
    assert [i["text"] for i in card["merge"]["items"]] == ["One more thing.", model.answer]
    # Undo takes the card and Pip's pick-up out again
    assert client.post(f"/api/chat/merges/{r['merge_id']}/undo").json()["ok"]
    view = settle(client, cid)
    assert r["card"] not in [m["msg_id"] for m in thread(view, cid)["messages"]]
    assert thread(view, side)["status"]["word"] == "brought back · 2 more since"


def test_bring_back_everything_and_nothing_twice(client, model):
    cid, side, view = _side_with(client)
    r = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "whole"}).json()
    view = settle(client, cid)
    side_msgs = thread(view, side)["messages"]
    assert all(m["brought"] == cid for m in side_msgs)
    card = next(m for m in thread(view, cid)["messages"] if m["msg_id"] == r["card"])
    assert len(card["merge"]["items"]) == 4
    assert client.post(f"/api/chat/chats/{side}/bring", json={"mode": "whole"}).status_code == 400
    assert client.post(f"/api/chat/chats/{side}/bring", json={"mode": "summary", "text": ""}).status_code == 400


def test_one_message_at_a_time_joins_one_card(client, model):
    cid, side, view = _side_with(client)
    ms = thread(view, side)["messages"]
    a = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "pick", "msg_id": ms[1]["msg_id"]}).json()
    b = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "pick", "msg_id": ms[3]["msg_id"]}).json()
    assert a["card"] == b["card"] and not a["followup"]
    assert client.post(f"/api/chat/chats/{side}/bring", json={"mode": "pick", "msg_id": ms[1]["msg_id"]}).status_code == 409
    view = settle(client, cid)
    card = next(m for m in thread(view, cid)["messages"] if m["msg_id"] == a["card"])
    assert [i["msg_id"] for i in card["merge"]["items"]] == [ms[1]["msg_id"], ms[3]["msg_id"]]
    assert [m["brought"] for m in thread(view, side)["messages"]] == ["", cid, "", cid]
    assert thread(view, side)["status"]["word"] == "brought back ✓"
    # undoing the second leaves the first on the card
    client.post(f"/api/chat/merges/{b['merge_id']}/undo")
    view = settle(client, cid)
    card = next(m for m in thread(view, cid)["messages"] if m["msg_id"] == a["card"])
    assert [i["msg_id"] for i in card["merge"]["items"]] == [ms[1]["msg_id"]]
    assert thread(view, side)["status"]["word"] == "brought back · 2 more since"


def test_bring_to_any_other_chat_of_the_tree(client, model):
    cid, side, view = _side_with(client)
    other = client.post(f"/api/chat/chats/{cid}/side", json={"msg_id": thread(view, cid)["messages"][0]["msg_id"],
                                                             "title": "Another"}).json()["chat_id"]
    nested = client.post(f"/api/chat/chats/{side}/side",
                         json={"msg_id": thread(view, side)["messages"][0]["msg_id"]}).json()["chat_id"]
    view = client.get(f"/api/chat/chats/{cid}").json()
    # not into itself or what grew from it
    assert set(thread(view, side)["targets"]) == {cid, other}
    assert client.patch(f"/api/chat/chats/{side}", json={"bring_to": nested}).status_code == 400
    client.patch(f"/api/chat/chats/{side}", json={"bring_to": other})
    r = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "pick",
                                                           "msg_id": thread(view, side)["messages"][0]["msg_id"]}).json()
    assert r["into"] == other and r["into_title"] == "Another"
    view = client.get(f"/api/chat/chats/{cid}").json()
    assert [m["kind"] for m in thread(view, other)["messages"]] == ["merge"]
    # a hidden target is not used: back to where it started
    client.patch(f"/api/chat/chats/{other}", json={"hidden": True})
    assert thread(client.get(f"/api/chat/chats/{cid}").json(), side)["target"] == cid


def test_remove_a_card_and_put_it_back(client, model):
    cid, side, view = _side_with(client)
    r = client.post(f"/api/chat/chats/{side}/bring", json={"mode": "whole"}).json()
    out = client.post(f"/api/chat/cards/{r['card']}/remove").json()
    assert out["merges"] == [r["merge_id"]]
    view = client.get(f"/api/chat/chats/{cid}").json()
    assert r["card"] not in [m["msg_id"] for m in thread(view, cid)["messages"]]
    # the side chat is untouched, and counts as not brought back
    assert len(thread(view, side)["messages"]) == 4 and thread(view, side)["status"]["word"] == "4 messages"
    assert not any("Brought back" in m["text"] for m in client.get(f"/api/chat/chats/{cid}/context").json())
    client.post(f"/api/chat/cards/{r['card']}/restore")
    view = client.get(f"/api/chat/chats/{cid}").json()
    assert r["card"] in [m["msg_id"] for m in thread(view, cid)["messages"]]
    assert thread(view, side)["status"]["word"] == "brought back ✓"


def test_hide_and_show_a_side_chat(client, model):
    cid, side, view = _side_with(client)
    client.patch(f"/api/chat/chats/{side}", json={"hidden": True})
    view = client.get(f"/api/chat/chats/{cid}").json()
    assert thread(view, side)["hidden"] and thread(view, side)["status"]["word"] == "hidden"
    assert client.get("/api/chat/chats").json()[0]["sides"] == []          # not listed, but still there
    assert client.patch(f"/api/chat/chats/{cid}", json={"hidden": True}).status_code == 400
    client.patch(f"/api/chat/chats/{side}", json={"hidden": False})
    assert [x["chat_id"] for x in client.get("/api/chat/chats").json()[0]["sides"]] == [side]


def test_link_lead_and_a_suggested_side_chat(client, model):
    cid = client.post("/api/campaigns/quick", json={"prompt": "Methanol on Cu"}).json()["campaign_id"]
    chat = client.post("/api/chat/chats", json={"project": cid}).json()
    assert chat["project"] == cid and chat["project_name"]
    assert client.patch(f"/api/chat/chats/{chat['chat_id']}", json={"project": "nope"}).status_code == 404
    client.patch(f"/api/chat/chats/{chat['chat_id']}", json={"project": "", "lead": "pippin"})
    model.answer = "That holds on Cu.\nSIDE CHAT: Try three elements first | Which three would you start with?"
    say(client, chat["chat_id"], "Let's go.")
    view = settle(client, chat["chat_id"])
    assert view["project"] == "" and view["lead"] == "pippin"
    p = thread(view, chat["chat_id"])["messages"][-1]
    assert p["text"] == "That holds on Cu." and p["widget"] == {"type": "suggest", "title": "Try three elements first",
                                                                 "next": "Which three would you start with?"}
    assert "You lead" in model.seen[-1][0]["content"]
    side = client.post(f"/api/chat/chats/{chat['chat_id']}/side",
                       json={"msg_id": p["msg_id"], "title": "Try three elements first", "first": "Which three?"}).json()
    view = side["chat"]
    assert texts(view, side["chat_id"]) == ["Which three?"]
    assert thread(view, chat["chat_id"])["messages"][-1]["widget"] is None


def test_someone_elses_chat_is_not_there(client, model):
    from pippin.brainstorm.store import bs_store
    other = bs_store.new_chat("user:someone", "someone", "Theirs", kind="chat")
    assert client.get(f"/api/chat/chats/{other['chat_id']}").status_code == 404
    brainstorm = bs_store.new_chat("user:local", "local", "A brainstorm")
    assert client.get(f"/api/chat/chats/{brainstorm['chat_id']}").status_code == 404
