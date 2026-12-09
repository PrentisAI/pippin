# Command line

```text
pippin quickstart              the first minutes: check, key, demo, the console
pippin demo                    run the offline demo (no API key, no Docker)
pippin init [PATH]             write a commented starter config (default pippin.yaml)
pippin doctor [CONFIG]         check Claude Code, Docker, the API key and the config
pippin run CONFIG              run a campaign
pippin run -o "objective"      run a campaign with the default settings
pippin status CAMPAIGN_DIR     show where a campaign is
pippin resume CAMPAIGN_DIR     continue a campaign from its last checkpoint
pippin serve                   start the web console
pippin skills list|add|remove  manage the skill library
pippin users add|list|passwd|role|remove  manage accounts (see Accounts and sharing)
```

## `pippin run`

```bash
pippin run pippin.yaml
pippin run pippin.yaml -o "A different objective" --name my-run
pippin run -o "Is the effect in data/x.csv robust to outliers?"
pippin run pippin.yaml --mock          # same config, offline
```

| Option | Meaning |
|---|---|
| `-o, --objective` | objective (overrides the config's) |
| `--name` | campaign directory name (default: from the objective and the time) |
| `--mock` | mock mode |
| `-v` | debug logging |

Exit codes: `0` completed or stopped, `1` failed, `2` requirements missing,
`130` interrupted (Ctrl-C; resume later).

In an interactive terminal, human gates ask at the prompt. When stdin is not a
terminal (a batch job), set `human.autonomy: autonomous` or the gates wait
until `human.gate_timeout_minutes` passes.

## `pippin resume`

```bash
pippin resume workspace/my-run
```

Uses the configuration saved in the campaign directory (`config.yaml`, without
secrets) and continues from `checkpoint.json`. To change limits before resuming
(say, a larger budget), edit that `config.yaml`.

## `pippin serve`

```bash
pippin serve                               # http://localhost:8000
pippin serve --port 9000 --config base.yaml
```

`--config` is the base configuration for experiments started from the console
(models, sandbox image, budgets, autonomy); its objective is ignored. Without
accounts the console has no login, so by default it listens on 127.0.0.1 only.
On a remote machine, use an SSH tunnel: `ssh -L 8000:localhost:8000 server`.

## `pippin users`

```bash
pippin users add you@lab.org --name "Your Name" --admin   # the first account must be an admin
pippin users add sara@lab.org --name "Sara Novak"
pippin users list
pippin users role sara@lab.org guest                      # admin | member | guest
pippin users passwd sara@lab.org
pippin users remove sara@lab.org
```

The first account turns sign-in on and becomes the owner of existing projects.
See [Accounts and sharing](accounts.md).

## `pippin skills`

```bash
pippin skills add our-plotting-style "Label axes with units; use SI units; ..." --description "Figure conventions"
pippin skills add dft-protocol @protocol.md
pippin skills list
pippin skills remove our-plotting-style
```

Skills added here are global: every new campaign can use them.

## `pippin job` and `pippin papers`

These two are for the agents of a running experiment, not for you: `pippin job`
submits and follows cluster jobs (see [GPU jobs](cluster-jobs.md)), and
`pippin papers` searches the literature, checks references, shows a paper and
downloads its PDF (see [Literature](../concepts/literature.md#during-a-run)).
They talk to the experiment over a socket that only its agents are given.
