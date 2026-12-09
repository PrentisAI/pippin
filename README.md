# Pippin

**A research partner for long, open-ended questions: AI agents run the experiments, auditors check the work, and
you keep the thinking.**

You talk to **Pip**, Pippin's assistant, the way you would talk to a colleague. Work out a question in a chat and
step into side chats when something comes up. Read papers with Pip's notes in the margin. When the question is
ready, Pip drafts an experiment. Agents then plan it, try it small, run it where you choose (this Mac, a GPU
machine, your lab's cluster), analyse it and write it up. Every number in the report links to the script that
computed it. Two auditors check the work as it goes, the run asks you only when a decision should be yours, and
you can talk to it at any time without stopping it.

Pippin is described in *MatHarness: Towards Long-Horizon Open-ended AutoResearch for Computational Materials Science*
([arXiv:2611.28324](https://arxiv.org/abs/2611.28324)).

![A project in the Pippin console: the bundled Citi Bike example, its question as the title and a board of what its runs found, sorted into supported, tentative and refuted](docs/assets/console-project.png)

## Contents

- [How you work with it](#how-you-work-with-it)
- [What happens in a run](#what-happens-in-a-run)
- [Where runs run](#where-runs-run)
- [Results you can trace](#results-you-can-trace)
- [Connected to your tools](#connected-to-your-tools)
- [Quick start](#quick-start) · [Your first real run](#your-first-real-run) · [Commands](#commands)
- [Documentation](#documentation) · [For AI agents working with this repository](#for-ai-agents-working-with-this-repository)
- [Repository](#repository) · [Reproducing the evaluations](#reproducing-the-evaluations) · [Citation](#citation) · [License](#license)

## How you work with it

The left bar has four groups: **Chat**, **Feed**, **Knowledge** and **Projects**. **⌘K** asks Pip about whatever
is on screen, or jumps to any page, project or run.

- **Chat with Pip.** It is an ordinary chat that can branch. **↳ Side chat** on any message opens a side
  conversation while the main one stays put. Later you can bring back what helped (one message, a summary Pip
  drafts and you edit, or everything) or nothing at all. Every change has a five-second **Undo** instead of a
  dialog, and **Overview** shows the whole conversation as a map. In a chat you can lead while Pip questions and
  challenges you, or let Pip lead while you steer.
- **Projects.** A project opens as a document. Its question is the title, a board below sorts what its runs found
  into *Supported*, *Tentative* and *Refuted or in doubt*, and every claim links to its run. The other tabs are
  **Runs** (with **Compare** and **New run**), **Thinking** (its chats and brainstorm), **Reading**, **Notes** and
  **Chat**. A new run can build on earlier ones: their reports and findings are handed to its agents.
- **The feed.** A **Briefing** is your front page: what waits on you, the paper to read first, the news worth your
  time, and where each project stands. The **Paper daily** and **News daily** come from arXiv, Hugging Face Daily
  Papers, X, blogs and the people you follow, ranked against your projects, with a line on why each fits. Tell Pip
  in your own words what you want from a daily.
- **Reading with Pip.** Any paper or web page opens in one reader, with highlights on the words and notes in the
  margin. Pip writes a few notes per paper against your work: what to read a section for, a question for you, where
  it meets your project, what to doubt. Where trying something beats reading about it, Pip draws a small interactive
  figure from the paper's own numbers. You can open a gap under any line to write in, and clip passages into your
  notes.
- **Notes.** Every run gets a page written from the run: its idea, its hypothesis, and what it expected set against
  what it found. Your clips and long-form notes sit there too. Everything you save from the web is kept by claim:
  the same claim from several sources, in any language, is one idea, and opposite claims are flagged.
- **Brainstorm and the Mentor.** Argue an idea with a *Skeptic*, *Methods* and a *Librarian* agent, or let the
  *Mentor* help you find your own question by asking. **Zoom out** maps a field as a chain of needs and attempts;
  **zoom in** deep-reads a paper in twelve questions.

See [Chat with Pip](docs/guide/chat.md), [Web console](docs/guide/web-console.md),
[The feed](docs/guide/feed.md), [Literature](docs/concepts/literature.md), [Notebook](docs/concepts/memory.md)
and [Brainstorm](docs/concepts/brainstorm.md).

## What happens in a run

![Pippin's architecture: the research cycle under the milestone audits and the live auditor, the front desk through which you take part, and the persistent state every stage shares](docs/assets/architecture.png)

You describe what you want to find out. The project's front desk asks what is unclear and shows a **proposal card**
with the instruction, the phases, the models, the budget and an estimate of cost and time. Confirming it starts the
run.

| Phase | What happens |
|---|---|
| **Ideation** | Several models each propose a direction, alone or at a round table where they question each other. A chair picks one and says why the others were set aside. |
| **Screening** | The direction is scored for novelty, feasibility and significance against the closest prior work found. |
| **Planning** | The direction becomes a dependency graph of jobs, each saying what it must produce and what it needs (GPUs, CPUs, memory). |
| **Pre-flight** | Small trial runs and checks of data, software, parameters and capacity before anything expensive starts. |
| **Research** | Each job is a Claude Code session in the run's container. Jobs whose inputs are ready start together when what they need fits where the run runs, and a job that can't fit says why it waits. |
| **Analysis** | The results are checked against the objective. If more work is needed, the run goes back for another round. |
| **Writing** | A report with figures, checked references and a result ID after every number. |

A concrete task skips ideation and screening, and you can skip any other phase. The run saves a checkpoint after
every phase, so a stopped or failed run resumes where it was, and its agents' sessions continue where they left off.
You can also fork a run from after any phase or job, with new guidance, another direction, other models or another
budget.

**Oversight**

- **Milestone auditor**: reviews each phase's output before the next phase builds on it. It can *pass* the output,
  *reject* it with what to fix, or *escalate* to you.
- **Live auditor**: watches the research agents as they work. It can let them *continue*, *advise* them,
  *interrupt* the current step or *escalate*.
- **You**: the run stops for you only where it matters, such as an escalation, a direction to confirm, or pre-flight
  problems. In *autonomous* mode it records the decision and goes on. The run's front desk answers questions about
  it and passes your instructions to the agent mid-turn, without stopping it.
- **Progress without asking**: a word at each new phase and a summary every three hours, in your chat app.
  Decisions can be answered from your phone.
- **Budgets**: an estimate before the run starts, hard limits on cost and time, and a warning when a run passes its
  estimate.

See [How a campaign runs](docs/concepts/pipeline.md), [The auditors](docs/concepts/auditors.md) and
[Working with the human](docs/concepts/human-in-the-loop.md).

## Where runs run

**Environments** (in the left bar) lists the places runs can run, and each project picks one by default.

- **This Mac**: every command runs in the run's own Docker container. The agents can't touch anything else on the
  machine, and you can change the container's CPUs and memory while the run is going.
- **A GPU machine over SSH**: the run's commands and files go there, in Docker or a conda environment.
- **Your lab's SLURM cluster**: light commands run on the login node, and real computing goes through `sbatch`.

You set an environment up by telling Pip where you want to run. Pip finds what it can (Docker, the hosts in
`~/.ssh/config`, `sbatch`), asks for the rest, then tests it for real: it connects, submits a one-minute job, checks
the GPU and copies files back. If a step fails, Pip says which one and how to fix it. Pippin never asks for a
password: SSH uses your keys.

Agents can also send long jobs to a cluster or GPU machine with `pippin job`. While a job runs, the agent pauses: no
model calls and no cost until the job ends, and then it picks up in the same session. GPUs are reserved for a job
when it starts and taken only when its GPU work actually runs.

See [Environments](docs/guide/environments.md), [GPU jobs](docs/guide/cluster-jobs.md) and
[Sandbox and security](docs/guide/sandbox.md).

## Results you can trace

- **Every number is recorded** when an agent computes it (`pippin results record`), with a copy of the script as it
  was then, the command, the files it read and wrote, and the job. The report cites results as `{R3}`, and the
  console shows all of this behind each one.
- **Real papers only**: agents search OpenAlex, Crossref, arXiv and Semantic Scholar (`pippin papers`), and every
  reference they cite is checked against those indexes. A reference that can't be found is flagged.
- **Downloads**: the report as Markdown and LaTeX with figures, bibliography and a results table; the whole run
  directory; and `reproduce.sh`, which replays the commands that produced the results.
- **Compare** runs side by side, and put a report into your Overleaf project in one click.
- **Skills**: procedures you write, and ones learned from earlier runs and from your corrections, are given to every
  agent.

See [Results, reports and runs](docs/guide/results.md) and [Skills](docs/concepts/skills.md).

## Connected to your tools

Everything Pippin connects to is set up on one page, **Connectors**:

- Zotero (two-way sync, including PDFs and annotations), Obsidian, Notion and Overleaf.
- The accounts Pip reads through (X, Xiaohongshu, Bilibili, YouTube, Reddit).
- Chat apps: Feishu/Lark, WeCom, Slack and WhatsApp. Talk to Pip there, typed or by voice, and get decisions and run
  updates in the same chat.
- The browser extension (Chrome, Safari) and the macOS desktop orb, which save pages and posts and let you ask Pip
  where you read.
- Your OpenRouter key, Claude Code and Docker.

Reading needs no permission, but **every kind of write is off** until you turn it on, and every write is logged and
can be undone.

Out of the box the console is for one person. Turn on accounts and each person signs in, uses their own API key, and
shares projects with fine-grained rights. A confidential project stays hidden from the rest of the team and uses only
model providers that keep no data.

See [Connectors](docs/guide/connectors.md), [Zotero](docs/guide/zotero.md),
[Extension and desktop app](docs/guide/extension-and-desktop.md), [Notifications](docs/guide/notifications.md),
[Voice](docs/guide/voice.md) and [Accounts and sharing](docs/guide/accounts.md).

## Quick start

Pippin needs Python 3.11 or newer and, for the web console, Node.js 18 or newer.

```bash
git clone https://github.com/PrentisAI/pippin && cd pippin
pip install -e .
(cd frontend && npm ci && npm run build)      # the web console, once
pippin quickstart
```

`pippin quickstart` checks this machine, asks for your OpenRouter key, plays the offline demo (scripted models: no
key, no Docker, no cost) and opens the web console. Its start page asks what you would like to do (start an
experiment, work out your question, or look at a finished run with a guided tour) and sets up only what that needs.
**Help (?)** keeps a getting-started checklist, the tours, and the documentation.

Your data stays on your machine, in `~/.pippin` (or `$PIPPIN_HOME`).

## Your first real run

Real runs need [Claude Code](https://docs.claude.com/en/docs/claude-code) (the agents run in it), Docker for runs on
this Mac, and an [OpenRouter](https://openrouter.ai) key (one key for every model: Claude, GPT, Gemini, Kimi,
DeepSeek and more):

```bash
npm install -g @anthropic-ai/claude-code
mkdir -p ~/.pippin && echo "OPENROUTER_API_KEY=sk-or-..." > ~/.pippin/.env
pippin doctor                   # checks all of it
```

**From the browser:** type what you want to find out on the start page, answer the front desk's questions, and
confirm the proposal card.

**From the command line:**

```bash
pippin run examples/quickstart/pippin.yaml      # a few minutes, a few dollars
pippin init                                     # a commented config for your own question
```

```yaml
objective: >
  When does gradient boosting beat a random forest on small tabular data,
  and when is the difference just noise?
inputs: [./data]
budget: {max_cost_usd: 30}
```

`pippin status <run>` shows where a run is, and `pippin resume <run>` continues one that stopped. See
[Your first campaign](docs/getting-started/first-campaign.md).

### Commands

| Command | |
|---|---|
| `pippin quickstart` | set this machine up, play the demo, open the console |
| `pippin serve` | the web console |
| `pippin run <config>` | run a campaign from a config file |
| `pippin demo` | the offline demo |
| `pippin init` | write a commented starter config |
| `pippin doctor` | check Claude Code, Docker, the key and the config |
| `pippin status` / `pippin resume` | where a campaign is / continue it |
| `pippin skills` | the skill library shared by all campaigns |
| `pippin users` | accounts of the web console |
| `pippin job`, `pippin papers`, `pippin results` | used by a running experiment's agents (GPU jobs, literature, results) |

## Documentation

The documentation is in [`docs/`](docs/) and reads directly on GitHub:

| | |
|---|---|
| Overview | [Everything Pippin does](docs/features.md): every feature in one place |
| Getting started | [Installation](docs/getting-started/installation.md) · [Your first campaign](docs/getting-started/first-campaign.md) |
| Concepts | [How a campaign runs](docs/concepts/pipeline.md) · [Ideation](docs/concepts/ideation.md) · [Auditors](docs/concepts/auditors.md) · [Working with the human](docs/concepts/human-in-the-loop.md) · [Literature](docs/concepts/literature.md) · [Brainstorm](docs/concepts/brainstorm.md) · [Zoom out and zoom in](docs/concepts/zoom-out-zoom-in.md) · [Notebook](docs/concepts/memory.md) · [Skills](docs/concepts/skills.md) |
| Guides | [Web console](docs/guide/web-console.md) · [Chat with Pip](docs/guide/chat.md) · [Command line](docs/guide/cli.md) · [Environments](docs/guide/environments.md) · [GPU jobs](docs/guide/cluster-jobs.md) · [Connectors](docs/guide/connectors.md) · [Results, reports and runs](docs/guide/results.md) · [The feed](docs/guide/feed.md) · [Zotero](docs/guide/zotero.md) · [Extension and desktop app](docs/guide/extension-and-desktop.md) · [Obsidian](docs/guide/obsidian.md) · [Voice](docs/guide/voice.md) · [Notifications](docs/guide/notifications.md) · [Accounts and sharing](docs/guide/accounts.md) · [Models and costs](docs/guide/models-and-costs.md) · [Sandbox and security](docs/guide/sandbox.md) · [Troubleshooting](docs/guide/troubleshooting.md) |
| Reference | [Configuration](docs/reference/configuration.md) · [Campaign files](docs/reference/workspace.md) · [Events](docs/reference/events.md) |

## For AI agents working with this repository

If you are an agent asked to use or change Pippin:

- **To run it**, use the CLI: `pippin --help`, `pippin doctor`, `pippin demo` (offline), `pippin run <config>`. Every
  configuration key, with its default and meaning, is in [the configuration reference](docs/reference/configuration.md)
  (generated from `pippin/config.py`); `pippin init` writes a commented example.
- **To read a run**, look in its directory (layout in [Campaign files](docs/reference/workspace.md)):
  `checkpoint.json` (where it is), `results.jsonl` (every recorded result and its provenance),
  `phases/writing/draft_N.md` (the report), `audit_records/` (the milestone auditor's verdicts) and
  `trajectory.jsonl` (all events, described in [Events](docs/reference/events.md)).
- **To change it**, start from the files below. The test suite runs offline with mock models:
  `pip install -e ".[dev]" && pytest`. The frontend is checked with `cd frontend && npx tsc -b && npx oxlint src`.

| Where | What |
|---|---|
| `pippin/core/engine.py` | the campaign: phases, checkpoints, budgets, the research loop, the services agents use |
| `pippin/scheduling/` | which ready jobs start, from what they need and what the environment has |
| `pippin/agents/`, `pippin/screening/`, `pippin/planning/` | ideation seats and chair, screening, planning, analysis, writing |
| `pippin/core/supervisor.py`, `pippin/hooks/audit_hooks.py` | the live auditor and the milestone audits |
| `pippin/core/terminal_iteration.py` | one research job (a Claude Code session, retries, waiting for GPU jobs) |
| `pippin/environments/` | where runs run, and setting one up by conversation |
| `pippin/brainstorm/chat.py` | Chat with Pip: side chats and bringing them back |
| `pippin/human/` | the front desk and decision links |
| `pippin/results/`, `pippin/literature/`, `pippin/compute/` | `pippin results`, `pippin papers`, `pippin job` (SLURM and SSH) |
| `pippin/api/` | the web console's API (FastAPI); `pippin/auth/guard.py` holds the access rule of every route |
| `frontend/src/` | the web console (React, TypeScript) |
| `pippin/config.py` | every configuration option |

## Repository

| Path | Contents |
|---|---|
| `pippin/` | the Python package (engine, agents, auditors, web API) |
| `frontend/` | the web console (React) |
| `extension/` | the browser extension (Chrome; Safari through `extension/safari/build.sh`) |
| `desktop/` | the macOS desktop app (Tauri): the orb, the notebook panel and voice |
| `zotero-plugin/` | the Zotero 7 plugin |
| `obsidian-plugin/` | the Obsidian plugin |
| `examples/` | quickstart, an open-ended campaign, the materials case study |
| `experiments/` | scripts and released data to reproduce the component-wise evaluations |
| `docs/` | documentation (MkDocs) |
| `tests/` | offline test suite (`pytest`) |

## Reproducing the evaluations

`experiments/` contains the component-wise evaluation of the auditors, of auditor interventions and of multi-agent ideation, with
the released data and the commands that recompute every reported number offline. See
[experiments/README.md](experiments/README.md).

## Citation

```bibtex
@misc{fei2026matharness,
  title         = {MatHarness: Towards Long-Horizon Open-ended AutoResearch for Computational Materials Science},
  author        = {Yanlin Fei and Lei Li and Shaolong Chen and Nazhou Liu and Xinmiao Yu and
                   Madalina Ciobanu and Navan Preet Singh and Qingqing Mao and Ritankar Das},
  year          = {2026},
  eprint        = {2611.28324},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2611.28324}
}
```

## License

MIT, see [LICENSE](LICENSE). The released experiment data is CC-BY-4.0.

`pippin/third_party/ars/` holds unmodified files from
[Academic Research Skills](https://github.com/Imbad0202/academic-research-skills) by Cheng-I Wu, under
CC BY-NC 4.0 (not for commercial use; see the [README](pippin/third_party/ars/README.md) there). The paper search of
a field map and the brainstorm's Mentor read them at run time as their protocol.
