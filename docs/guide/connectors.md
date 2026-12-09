# Connectors

Everything Pippin connects to is set up on one page: **Connectors**, at the bottom of the left bar, above your
account. Elsewhere you only use what is connected. What to read is chosen in Sources, the Library imports from
Zotero, and a run's report goes to Overleaf from the report. When something there is not connected, it links to
its row here.

**Pip only reads, unless you say otherwise.** Writing is off or asks first, per connector. You log in on each site's
own page; Pippin never sees your passwords. Keys and tokens stay on the machine Pippin runs on.

## The page

Each row says what the connector lets Pip do, which parts of Pippin use it (*Used by*), and its state:

- **Connected.** **Manage** opens the row. It shows the last thing the connector did, what Pip may read there (each a
  checkbox), what Pip may write there, and **Disconnect**. Write levels are *Off*, *When I do it* and *Also on its
  own*. Disconnecting asks once and deletes nothing that is already in Pippin.
- **Needs you**, in red. A login ran out, a key is missing, or a sync failed. These rows are also pinned to a
  **Needs you** section at the top, and the left bar shows how many there are.
- **Not connected.** **Connect** opens a few steps, with fields where they are needed.

**All / Connected / Not connected** at the top filters the list.

## What is there

| Group | Connectors |
|---|---|
| Where Pip reads | X (through the browser extension), Xiaohongshu, Bilibili, YouTube and Reddit (through Agent Reach) |
| Your papers and notes | Zotero, Obsidian, Notion, the browser extension |
| Writing | Overleaf |
| Talk to Pip elsewhere | Feishu / Lark, WeCom, Slack, WhatsApp |
| Models, compute and tools | OpenRouter, GPU machines and clusters, Agent Reach, Claude Code, Docker |

arXiv, Hugging Face, OpenAlex, blogs and GitHub releases need nothing set up, so they are not listed.

- **X** is read by Pippin's browser extension in your own Chrome, where you are already logged in.
- **Xiaohongshu, Bilibili, YouTube and Reddit** are read through [Agent Reach](feed.md#sources-and-people). **Connect** adds
  the site to it. Where the site needs a login (Xiaohongshu, Reddit), Connect opens the site's login page in Agent
  Reach's own window, and you log in there yourself. **Log in again** does the same when a login runs out.
- **Agent Reach** is installed only when you click **Install Agent Reach**, pinned to a version Pippin has tested.
  **Manage** shows its sites and their state, the speech key for podcast transcripts, and its skill in other AI
  tools.
- **Zotero and Obsidian**: the same settings as before, now in one place: the account or local app, and the vault
  folder.
- **Notion**: see [below](#notion).
- **The browser extension**: how to load it in Chrome, and, with accounts, the tokens for it and the desktop app.
  It counts as connected once it has checked in within two days.
- **Overleaf**: the Git token, kept encrypted on this machine. A report's **Put into Overleaf…** then asks only for
  the project's address.
- **Chat apps**: each app's settings and your own link, as they were under Settings.
- **OpenRouter**: the model key. With accounts, it is your own key, and nobody can read it back.
- **GPU machines and clusters**: set up in [Environments](environments.md), by talking to Pip. The row shows the
  ones you have and whether their last test passed.
- **Claude Code and Docker**: installing or starting them, as in the first-run setup. Docker is needed only when an
  environment your projects use runs in Docker; otherwise the row says so.

## Notion

Notion connects your notes both ways. **Connect** has three steps:

1. At [notion.so/my-integrations](https://www.notion.so/my-integrations), make an internal integration and paste its
   secret. It is kept encrypted on the machine Pippin runs on.
2. Share the pages Pip may read: on each page in Notion, **⋯ › Connections**, then add the integration. Pip sees
   nothing you did not share.
3. Paste the link of the page that notes from Pippin go under (shared the same way).

Then:

- **Reading** (*Pages you shared*, a checkbox under Manage). The shared pages show up in Notes as **From Notion**
  cards, read only. Pip looks them up with Notion's search every two hours, when Notes is opened and its copy is
  older than that, and when you press **Check now** in Notes. Pages with enough text are read into the notebook, so
  Chat and the Reader can use them; a changed page is read again. Turning reading off takes them out of Notes.
- **Writing** (*Write your notes, and what you keep from a paper, as Notion pages*). *Off*: nothing is sent. *When I
  do it*: **Send to Notion** on each of your notes, and **Send to Notion** in the Reader. *Also on its own*: a note
  goes there a little after you change it. A note becomes a page under your chosen page the first time and is
  replaced after; pages Pippin made are not shown back as From Notion. Deleting a note here leaves its page in
  Notion.
- **Disconnect** forgets the secret and the page and takes the shared pages out of Notes. Nothing in Notion is
  touched.

## Coming back

When you press **Connect** somewhere else (**Connect Notion** in Notes, say), Connectors opens at that row, and once
it is connected you are taken back to where you were.

## Adding a connector

A connector is one entry in `pippin/connectors.py` (`REGISTRY`), plus one entry in `PANELS` in
`frontend/src/components/connectors/ConnectorsPage.tsx`:

- The `REGISTRY` entry gives the group, name, what it does, *Used by*, a function that says its state, and the
  kinds of write it carries.
- The `PANELS` entry gives what **Connect** opens, what **Manage** adds, and how **Disconnect** works.

A connector that does not work yet is not listed.
