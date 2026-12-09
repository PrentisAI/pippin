# Changelog

## Unreleased

- The project is now called Pippin everywhere (it was "aurora"): the package is `pippin`, the
  command `pippin`, the data folder `~/.pippin` (database `pippin.db`), settings `PIPPIN_*`.
  An existing install keeps working: on first start the old data folder is moved over, old
  `AURORA_*` settings are still read when the new one is not set, and the `aurora` command
  still runs (with a note) for now. Stop a running console before upgrading.

## 0.1.0

First public release.

- Campaign pipeline: multi-agent ideation (roundtable or independent selection),
  screening, planning, research, analysis with follow-up rounds, writing.
- Milestone auditor (pass / reject / escalate) and live auditor
  (continue / advise / interrupt / escalate).
- Human gates, supervised and autonomous modes, front desk agent for duplex
  interaction.
- One Docker container per campaign; Claude Code sessions confined to the
  campaign directory.
- Skill library with human-written and distilled skills.
- Budgets, checkpoints and resume.
- `pippin` CLI and web console; offline mock mode and demo.
- Scripts and data to reproduce the paper's evaluations.
