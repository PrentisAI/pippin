# Development

```bash
git clone https://github.com/PrentisAI/pippin && cd pippin
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,docs]"
pytest                                   # offline, about half a minute
ruff check pippin tests
python scripts/gen_config_reference.py   # after changing pippin/config.py
mkdocs serve -a localhost:8001           # docs at http://localhost:8001
cd frontend && npm ci && npm run dev     # console at :3000, proxies /api to `pippin serve` on :8000
```

The tests run entirely in mock mode and need no API key, Docker or Claude
Code.

## Code map

| Module | What it does |
|---|---|
| `pippin/config.py` | the configuration schema (`PippinConfig`) and `load_config` |
| `pippin/core/engine.py` | `ResearchEngine`: the phase loop, milestone audits, budgets, checkpoints, wiring of the live auditor and the front desk |
| `pippin/core/terminal_iteration.py` | the research phase: one Claude Code session per job, acceptance tests |
| `pippin/core/agent_session.py` | a Claude Code session for one phase |
| `pippin/llm/agent_loops.py` | `ClaudeCodeLoop` (stream-json subprocess, message injection, interrupt) and the sandbox permission flags |
| `pippin/core/supervisor.py` | the live auditor |
| `pippin/core/human_gate.py` | human gates |
| `pippin/human/frontdesk.py` | the front desk agent |
| `pippin/agents/roundtable/` | multi-agent ideation (seats, chair, meeting) |
| `pippin/core/docker_backend.py`, `execution_backend.py` | the container per campaign / the host fallback |
| `pippin/core/requirements.py` | start-up checks |
| `pippin/state/` | campaign directory layout, artifact store |
| `pippin/skills/` | skill library (`store.py`), writing skills for Claude Code (`materializer.py`); `materials/` are the simulated skills of mock mode |
| `pippin/api/` | the web console's API |
| `pippin/llm/router.py`, providers | direct LLM calls (ideation, front desk, mock mode) |
| `pippin/core/lifecycle.py`, `planning/`, `screening/`, `agents/analyzer.py`, `agents/writer.py`, `tools/`, `hooks/` | the scripted pipeline of mock mode |
| `frontend/` | the web console (React + Vite) |

## Conventions

- Real runs go through Claude Code sessions; direct API calls are used only
  where no tools are needed (ideation, the front desk, skill distillation).
- Fail loudly: a missing output or a failed call should be visible to the user
  (an error, an event, or a human gate), never silently replaced by a default.
- Every configuration field has a description; it ends up in the reference.

See `CONTRIBUTING.md` for how to propose changes.
