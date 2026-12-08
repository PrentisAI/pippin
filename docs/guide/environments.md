# Environments: where your experiments run

An environment is a place a run runs: this Mac, a GPU machine you SSH into, or your lab's SLURM cluster. Each one
is a row on the **Environments** page (left bar, just above Connectors): where it runs, how its software is set up,
what each run gets, which projects use it by default, and which runs used it.

**This Mac** is there from the start. With Docker, each run gets its own container; without it, commands run
directly on this Mac, so use that only for work you trust.

## Setting one up: tell Pip

Type where you run experiments, in your own words ("our lab cluster, I log in as `lab-login`"), or pick an example.

1. **Pip looks first.** It checks for Docker, the `Host` entries in your `~/.ssh/config`, and `sbatch` on this Mac,
   then asks only what it could not find out: the host, the conda env, modules or Apptainer image, the account,
   the partition, the time limit.
2. **It tests for real**, and shows each step as it goes: connect, find the scheduler, list the partitions, check the
   software, submit a 1-minute job, get the GPU, copy the output back. On a GPU machine: connect, find the GPUs,
   check Docker or the conda env, run a short test and copy it back.
3. **When a step fails**, Pip says which one in plain words and how to fix it. For example, if the `gpu` partition
   caps jobs at 12 hours, Pip says so and offers "12 h on gpu" or the partition that allows longer jobs.
4. **It ends with a summary card.** Change anything in words ("call it 4090 box", "one GPU per run", "allow 24
   hours"). Nothing is saved until you press **Save**.

**Change** on a row is the same conversation: Pip proposes the change, and it is applied only when you press
**Apply**. **Remove** forgets the environment; nothing on the machine is touched, and runs that used it keep their
files. Projects that used it by default run on This Mac again.

### No passwords

Pip never types a password or a one-time code. It connects with your SSH key, in batch mode (`BatchMode=yes`), so
SSH fails instead of prompting. If the key isn't set up, Pip shows the command to run in your own Terminal:

```bash
ssh-copy-id lab-login
```

Then tell Pip it's done, and it carries on.

With accounts, only whoever runs this Pippin (or an admin) can set up machines over SSH, because Pip uses the
console's own SSH keys.

## Which environment a run uses

- **Each project has a default**, shown on the project page as "Runs on <environment> by default" and changeable
  there. **Somewhere else… tell Pip** opens Environments with Pip ready to set one up for that project.
- **New run** has a **Runs on** field: your saved environments, the project's default picked, and **+ New
  environment**, which opens the same conversation right there. Saving offers "use it for this run" or "make it the
  project's default"; either way it is kept in Environments. If you pick one that isn't the default, **Make it the
  default for <project>** is one click.
- **The run page** says where the run runs ("Runs on Lab cluster · SLURM on lab-login"), and the Environments page
  lists the runs that used each environment.

Docker is only required when an environment you use runs in Docker. The first-run setup and the Docker and
GPU machines rows in [Connectors](connectors.md) follow from your environments.

## How a run works there

**On a cluster**, the run's files live on the cluster, in `~/pippin-runs/<run>`. Light commands (editing, listing,
a quick test) run on the login node over SSH; real computing goes through `sbatch`, and each job's queue and run
state shows on the run page, as with [GPU jobs](cluster-jobs.md). Nothing heavy runs on the login node: commands
there are cut off after the environment's time limit for the login node.

**On a GPU machine over SSH**, commands and files go to that machine, inside a Docker container there or with a
conda env.

The run's folder is copied back to this Mac every few minutes, after each job, and when the run ends, so the run
page, the report and the auditors read it here. Files larger than the environment's limit (200 MB by default),
checkpoints and caches stay on the machine.

### What still runs on this Mac

- The agents themselves (Claude Code sessions) run here; only their commands and files go to the machine.
- Phases that only read files (analysis, the auditors, the report) read the copy on this Mac.
- The acceptance tests of a task (`tests_dir`) are not run on the remote machine.
- On a GPU machine with Docker, the container runs as root, so files it writes there are owned by root.

## Settings

An environment is stored per person. A run's settings record the one it used, in the `environment` section of its
config (`kind`, `host`, `remote_dir`, `software`, `conda_env`, `modules`, `apptainer_image`, `docker_image`, `gpus`,
`login_timeout_s`, `sync_max_mb`); on a cluster the partition, account and limits go into `compute.slurm`.
