# The feed: what to read today

The feed is what is new: papers, posts, blogs and discussions from the people and sources you follow, each ranked
against every project you can see, and shown under the ones it fits with one sentence on why. The left bar's
**Feed** group reads it as five pages (below); the Library's **All new items** tab lists every item, with filters.
That tab's first line says what it follows (people, Its first line says what it follows (people,
topics, your projects' objectives, other sources) and that what comes in is picked from them, with one box to follow
someone (searched at once), a topic or a blog's feed.

## The Feed pages

The left bar's **Feed** group reads the same feed as five pages, written like a morning paper:

- **Briefing**: the front page. Three ways in with how much each holds, what waits on you, the paper to read first,
  the news most worth your time, and each project's last steps and next one. **Past editions** lists the briefings
  that were written.
- **Project updates** (*The Orchard*): what needs you (answered right there), what is working now (phase, cost
  against its limit, how long it has run), and what changed in each project since yesterday.
- **News daily** (*Over the Fence*): three sentences *In short*, each with a number that jumps to its item; the one
  or two items worth your time, opened up; the rest one line each, opened with a click.
- **Paper daily** (*Fresh Picks*): the paper to read first, with what it finds and why it bears on your work; then
  the others under the project they fit, and what is worth reading beyond them. Every paper's identity is checked
  before it shows.
- **Sources**: what Pip reads for you, and how (see [Sources](#sources) below). Every change shows a note with
  **Undo** for a few seconds. **Tell Pip**, on Sources or at the end of a daily (*X is too noisy, only in the
  morning*), is a short conversation, one per daily. Pip asks what it needs to know and offers a few quick replies;
  answer with one or in your own words. A draft of the changes sits under the conversation and updates every turn,
  and each change can be unticked. When Pip cannot do something (a weekly digest, say), it says so and offers the
  nearest change. Nothing changes until **Apply**. Pip then says what it changed and when you will see it, with
  **Undo** on that message. **New conversation** starts over.

### Sources

Sources holds only what to read. The accounts Pip reads through, their logins and Agent Reach are in
[Connectors](connectors.md); one line at the top says which connections Pip reads through, and a connection that
needs you (a login that ran out) is flagged there with a link to its row.

- **What you're into lately.** A list: add as many things as you like, each a word, a topic or a few sentences, in
  any language. Pip turns each into a few searches you can see: drop one with ×, or add your own. A Chinese search
  is marked *for Bilibili and Xiaohongshu*, where Chinese ones go first. **Pause** one when it is not this week's
  thing; **Edit** has Pip read it again (the searches you added stay). Below, one switch takes the topics from your
  projects too. The searches go to arXiv and OpenAlex (those without Chinese), to the searches Pip runs on X, and to
  your connected accounts, a few each round so every search comes up in time.
- **What Pip did lately.** The last round: each read and search, and what it found (and how much was new).
- **Papers.** arXiv (every new paper in your areas), Hugging Face Daily Papers, and the people you follow, each a
  switch. **When Pip writes**: once a day or morning and evening, and whether quiet days are skipped.
- **More places Pip can read** (Bluesky and Mastodon, blogs, GitHub, YouTube channels, discussions, forums you name)
  and **All settings** (people, X pages and searches, blogs, where the briefing goes) are folded at the bottom. The
  forums you name (subreddits, V2EX nodes, Xiaohongshu searches) are chosen there too. Adding one on a site that is
  not connected reads *Connect Reddit, then follow*: it opens that row in Connectors, and once connected, follows it
  and brings you back.

Every item can be saved, read with Pip, or marked *Not for me* (which ranks similar items lower); both can be undone
for a few seconds. When nothing new came in since yesterday, a daily shows the last few days and says so.

## One paper at a time

**Go through N new papers, one at a time** shows the feed's papers one by one: why it was picked, what it says, and
four ways on. **Skip** (J or ←) passes it by; **Less like this** (X) hides it and ranks similar ones lower; **Into
notebook** (S or ↓) keeps what it says among your saves; **Read with me** (R or →) puts it in the project it fits
and opens it in the [reader](../concepts/literature.md#reading-with-pippin). U undoes the last one. On a trackpad or
a phone, swipe: left to skip, right to read, down to keep.

## A card

Each card says what it is (*Paper*, *Post*, *Blog*, *Code*, *Video*, *Discussion*), where it
comes from, when, and for a paper its checked identity (`✓ arXiv:2610.08812`).
Below the title and the people (those you follow are links to their page) and a
summary, **Why for &lt;project&gt;** says what it means for that project: its
data, a planned step, a finding it supports or contradicts. The five dots show
how well it fits.

| Button | What it does |
|---|---|
| **Save to project ▾** | Keeps it under a project, or *for later*. A paper joins that project's literature (marked *from the feed*) and its Literature page. *Remove* takes it back. |
| **Bring to brainstorm ▾** | Puts it on a brainstorm board as material: a project's, or your own ideas. The Librarian notes why it was brought (unless the agents are set to *Only when asked*). |
| **Ask the front desk** | Opens the project's chat with the item attached; write your question, or just send. The front desk reads its summary, abstract and why it was picked. A paper also joins the project's literature, marked as a *seed*. |
| **Read with Pippin** | Keeps it (in the project it fits, or where you saved it) and opens it in Pippin's [reader](../concepts/literature.md#reading-with-pippin): a paper from its PDF, a post, blog, thread or README from a snapshot of its page. Not for videos. |
| **PDF / Open thread / Read** | The item itself. |
| **Not interested** | Hides it, and similar items rank lower from now on (*Undo* brings it back). |

Filter by kind (papers, posts, blogs, discussions) and by project. Items that fit
no project well are folded away: **Show N less relevant items**.

A **discussion** gathers what people say about a paper in one of your projects
(or a new paper of someone you follow): Bluesky posts that link it, Hacker
News threads, its OpenReview forum. **Show the points** lists the main points
raised, with links to each place.

The right column lists the people you follow, with what is new from each since
you last opened their page; your daily digest; and how many items each source
brought today (and any source that did not answer, with why).

## Sources and people

**Sources and people** (top of the Library) is where you choose what the feed
follows.

**People.** Type a name, a profile link (OpenAlex, Semantic Scholar, ORCID, a homepage), an ORCID, or a handle
(`@someone.bsky.social`, `@user@mastodon.social`, `x.com/someone`). When several authors share the name, you pick the
right one by affiliation, number of papers, latest paper and co-authors. Pippin then looks for their places, and each
step shows on the page as it happens (the web search, who it found, each place as it is checked):

- with a model that can search the web, one search lists their homepage, blog, X, Bluesky, Mastodon and OpenAlex
  profile; a blog must have a feed, an account must exist and the OpenAlex author must carry their name, or the place
  is left out. Without one, the links in their ORCID record and on their homepage are followed;
- once the person is certain: their arXiv papers by name, their GitHub and their own YouTube channel (new
  repositories and videos come into the feed as *Code* and *Videos*), and talks or videos with them or about their
  papers, each checked to exist;
- links to open, not followed: their homepage, Google Scholar, Semantic Scholar, LinkedIn, ORCID.

What it is sure of is ticked; what it only found by name is offered unticked, with a note. For each person you choose
what to follow: papers, posts, blog, code, videos and discussions about their work; click a place to stop or start
following it there. A person's page lists what came from them by kind.

**Topics.** arXiv categories (`cs.AI`, `cs.LG`) and keywords. Every new paper in your categories is read (up to
300 a refresh), and the briefing, not the query, picks among them; keywords also find papers outside the categories
and tell the briefing what you care about. *Topics from my projects' objectives* adds search phrases and categories
worked out from each project's objective. The examples and the scripted demo project are not counted as your work.

**Sources.** By default three: **arXiv** (your categories), **HF Daily Papers** (the community's picks, with their
upvotes) and **X**. *More sources…* turns on the others: scholarly indexes (OpenAlex, Semantic Scholar), Bluesky and
Mastodon, blogs and newsletters (paste a page's address: its RSS or Atom feed is found), GitHub, YouTube, and
discussions around the papers in your projects.

**X** is read by the browser extension as you, every hour while the browser is open and signed in to X, each page
scrolled a few screens down:

- the pages under *Sources*: by default your timeline, `x.com/home`, on its *Following* tab (not *For you*); a list
  or a person's page works too;
- searches, the way a researcher would search: Pippin starts with a few worked out from what you care about (your
  topics, keywords, projects and notebook; the first finds papers posted by the people you follow,
  `url:arxiv.org filter:follows`, the others your topics in posts that link a paper), looks at what each brought
  (the papers, who posted them, which were new), and decides the next ones: narrow a search that found good papers,
  follow a researcher who keeps posting relevant ones (`from:handle url:arxiv.org`), try a term the papers brought
  up, drop what found nothing. It stops when more searching is unlikely to help, after *At most … searches each
  time* (12 by default), or after half an hour. *Sources* lists the last round's searches, each a link to it on X,
  with what it found; untick *And searches* to read only your pages.

The posts come into the feed. A post that links a paper (arXiv, HF papers, alphaXiv, through X's short links) adds
to that paper who posted it and what they said. A post that links a blog post or an article (a lab's or researcher's
blog, a Substack, a technical write-up) makes that article an item of its own, read from its page (its title and
what it says), with everyone who shared it. A long post (a thread, a write-up on X itself) is marked as such. The
searches look for blog posts and threads too, not only papers. Without the extension, an X API key (a bearer token; X's API is paid) reads the X
accounts of the people you follow. LinkedIn cannot be followed (it has no open API).

**More sources, through Agent Reach.** [Agent Reach](https://github.com/Panniantong/Agent-Reach) is an optional
open-source tool on your machine. When it is installed (Connectors → Agent Reach → **Install Agent Reach**; see
[Installation](../getting-started/installation.md#optional-agent-reach-for-more-feed-sources)), the feed also reads:

- **Your accounts**: once you connect Bilibili, Xiaohongshu, YouTube or Reddit on Sources, the searches of what you
  are into, a few each refresh (Chinese ones first on Bilibili and Xiaohongshu), and Bilibili's trending if you ask.
- **Forums**: Reddit (a subreddit or a search), V2EX (a node, or today's hot topics) and Xiaohongshu (a search).
  Add them under *Forums the News daily reads*; adding the first one also follows **Forums**. Their posts come in as
  discussions and posts, and can go into the briefing.
- **X without a key**: when there is no X API key and the browser extension has not read X for two hours, up to three
  of Pip's X searches go through Agent Reach. The extension comes first.
- **What videos and podcasts say**: for up to three new videos or episodes a refresh that the ranking picked (rated
  *worth a look* or better), Pip fetches the subtitles (YouTube, Bilibili) or a transcription (Xiaoyuzhou). With a
  model key, it writes a few sentences on what is said, so the briefing summarises the content, not the title. The
  card says *from its transcript*.

In Connectors, **Agent Reach → Manage** shows each Agent Reach site and its state, from `agent-reach doctor`: *Ready*, *Needs you to log in*,
*Not added*, *Not working* with its reason. **Add** and **Remove** change which sites it has. Adding a site installs
what it needs, in the background.

X, Reddit and Xiaohongshu read as a logged-in person. **Log in** opens the site in Agent Reach's own browser window,
and you log in there yourself. Pippin never sees or stores a password. Consider a secondary account, because automated
reading can get an account limited. These three sites are asked at most once per refresh period (every few hours),
however often you refresh.

Transcribing Xiaoyuzhou episodes needs a speech key. If Pippin already has a Groq or OpenAI key (`GROQ_API_KEY`,
`OPENAI_API_KEY`), **Use Pippin's key** hands it to Agent Reach on its standard input, never in a command line, a
log or the page. Otherwise, run `agent-reach configure groq-key` in your own terminal; it asks for the key without
showing it. YouTube and Bilibili subtitles need no key.

If Agent Reach is not installed, or a command fails or times out, the feed goes on as before. A failure shows under
the source's name with Agent Reach's own hint.

**One paper, one item.** A paper seen in several places is one item with all its signals: its arXiv category, its HF
upvotes, and everyone who posted about it on X.

## The briefing

Twice a day by default (08:30 and 20:30; clear the second time for once a day), Pippin writes a short briefing of
what came in since the last one. A model (`anthropic/claude-sonnet-5.5`, a few cents a briefing; `digest.model` to
change it) reads the new items against what you work on and care about (your topics and keywords, your projects,
what you saved in the notebook and the feed, what you marked *Not interested*) and picks what is worth your time
today: what bears on your work, what your field is clearly talking about (many HF upvotes, several people on X)
even when it is not about your projects, and blog posts and threads that teach something or argue a point worth
your time. There is no fixed number: a quiet day gives a short briefing, or none.

The picks come under a few headings the model chooses (a project, *Trending*, *What people are discussing*), after
one sentence on what the day comes down to. Each item has a plain sentence on what it does, one on why it is worth
your time, where it was seen (`arXiv cs.AI · HF 34 upvotes · on X: …`) and its links: the paper, its HF page, the
posts on X, and the item in the console. *Written in* chooses English or 中文. Without a model, the most talked-about
items are listed as they are.

**In the console**, **Past editions** on the Briefing page shows the briefings of the last two weeks, the latest first
(each marked *sent* or *here only*): the headline, the headings, and for each item what it does, why it is worth
your time, where it was seen and its links, with **Read with Pippin**, **Save** and **Not interested**. **Write one
now** writes a briefing of the last day to read there; it is sent nowhere, and "read 2" in a chat app still means
the last one sent.

It goes to the chat apps you linked (Feishu, WeCom, Slack, WhatsApp; see
[Talking to Pippin in a chat app](notifications.md#talking-to-pippin-in-a-chat-app)),
to one of your notification channels (set them up under **Settings → Notifications**), or both. **Send one now**
shows what it looks like; *The last one* shows the last briefing in the console.

The console link of an item keeps it in the project it fits best (or your own library) and opens it in the reader,
where Pippin has started reading it with you. In a chat app, reply **read 2** (「读 2」) to do the same from there:
Pippin keeps item 2, starts writing its notes in the margin, and answers with the link.

## How it works

Your sources are asked every three hours (and when you press **Look again
now**); the feed shows what came in over the last three days. Each new item is
first scored by the words it shares with each project's objective, the papers in
its literature and what its runs found; the most promising are then ranked by a
model (`models.brainstorm`, by default the front desk's), with your *Not
interested* items as examples of what you do not want. At most 12 ranking calls
a day per person; without a key, the word scores alone rank the feed.

A confidential project is described to the model only if the model's provider
keeps no data; otherwise its items are ranked by the word scores.

| Source | Needs |
|---|---|
| arXiv, HF Daily Papers, Bluesky, Mastodon, RSS, Hacker News, OpenReview | nothing |
| X, read as you | the Pippin browser extension, signed in to X in that browser |
| OpenAlex | works without a key, but set `OPENALEX_API_KEY` (free): the keyless daily budget is shared by everyone on your IP address |
| Semantic Scholar | works without a key, rate-limited; `SEMANTIC_SCHOLAR_API_KEY` to use it fully |
| X, without the extension | an X API key, per person (paid) |

Everything in the feed is your own: nobody else sees what you follow, save or
hide. What you save to a project or bring to a shared brainstorm is seen there
like anything else added to it.
