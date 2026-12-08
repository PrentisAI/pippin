"""Environments: where a person's experiments run.

Each environment is one place: this Mac in a container (``local-docker``, there from the start as "This Mac"),
this Mac without a container (``local-host``), a machine reached over SSH (``ssh``), or a SLURM cluster's login
node (``slurm``).  A person sets one up by talking to Pip (:mod:`aurora.environments.talk`): Pip finds out what it
can (:mod:`aurora.environments.detect`), asks the rest, tests it for real, and nothing is kept until the person
saves it (:mod:`aurora.environments.store`).

Each project has a default environment; a run may use another.  When a run starts, its environment is copied into
its config (``environment``, ``sandbox``, ``compute.slurm``) and the engine picks the backend from it: a container
here, this machine directly, or :class:`aurora.environments.remote.RemoteBackend`, where the run's files live on the
remote machine and the agents' commands go there over SSH (on a cluster, real computing goes to SLURM).
"""
