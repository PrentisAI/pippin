"""Setting up an environment by talking to Pip.

Pip first looks around (:func:`pippin.environments.detect.here`), asks only what it could not find out, tests each
step for real and says in plain words which step failed and how to fix it.  The conversation ends with a card the
person can keep changing in words; nothing is saved until they save it.  Changing an existing environment is a
conversation too: Pip proposes the change, and it applies only when the person clicks Apply.

The steps are a small fixed flow (where → host → connect → what is there → software → limits → a real test job), so
it works without a model key, and the person's own words are read for what matters (a host, a conda env, modules,
an image, an account, hours, a partition, a name, memory).  Tests run in the background; the page asks again while
``busy`` and sees each step tick.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from typing import Any

from pippin.environments import detect
from pippin.environments import store as env_store

logger = logging.getLogger(__name__)

TALKS: dict[str, Talk] = {}
KEEP_S = 6 * 3600
START_CHIPS = ["On a SLURM cluster", "On a GPU machine I SSH into", "Just this Mac, without Docker"]
DONE_PIP = "It works. Here is what I would save. Change anything by saying it, or save it."


def _esc(t: str) -> str:
    return t.replace("*", "").strip()


def _list(names: list[str], most: int = 4) -> str:
    names = [f"**{n}**" for n in names]
    if len(names) > most:
        names = names[:most] + [f"{len(names) - most} more"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def kind_of(text: str) -> str:
    t = text.lower()
    if re.search(r"slurm|cluster|hpc|sbatch|集群|超算|login node", t):
        return "slurm"
    if re.search(r"without docker|no docker|no container|directly|不用容器|不要docker", t):
        return "local-host"
    if re.search(r"ssh|gpu|server|box|workstation|服务器|显卡|remote", t):
        return "ssh"
    if re.search(r"this mac|laptop|local|本地|笔记本|这台", t):
        return "local-host" if "docker" not in t else "mac"
    return ""


def hours_of(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hours?|小时)\b", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:d|days?|天)\b", text, re.I)
    if m:
        return float(m.group(1)) * 24
    return None


_NOT_HOSTS = {"a", "the", "another", "it", "one", "into", "to", "in", "on", "there", "here", "box", "machine", "server",
              "cluster", "done", "yes", "no", "ok", "again", "mac", "slurm", "docker"}


def host_of(text: str, known: list[str]) -> str:
    for h in sorted(known, key=len, reverse=True):
        if re.search(rf"(?<![\w.-]){re.escape(h)}(?![\w.-])", text):
            return h
    m = re.search(r"\b([\w.-]+@[\w.-]+)\b", text)
    if m:
        return m.group(1)
    m = re.search(r"(?:host|called|named|machine|is|it's|ssh)\s+([\w][\w.-]{1,80})\s*$", text.strip(), re.I)
    if m and m.group(1).lower() not in _NOT_HOSTS:
        return m.group(1)
    t = text.strip().strip("`'\"")
    if re.fullmatch(r"[\w][\w.-]{1,80}", t) and t.lower() not in _NOT_HOSTS:
        return t
    return ""


def software_of(text: str, conda: list[str]) -> dict[str, str]:
    t = text.strip()
    m = re.search(r"([~/\w.-]+\.sif)\b", t)
    if m:
        return {"software": "apptainer", "apptainer_image": m.group(1)}
    m = re.search(r"module(?:s)?(?:\s+load)?\s*[:：]?\s*([\w./+-]+(?:[ ,]+[\w./+-]+)*)\s*$", t, re.I)
    if m and m.group(1).lower() not in ("load", "modules"):
        return {"software": "modules", "modules": " ".join(x for x in re.split(r"[ ,]+", m.group(1)) if x)}
    if re.search(r"\bmodule", t, re.I):
        return {"software": "modules"}
    if re.search(r"apptainer|singularity|\.sif", t, re.I):
        return {"software": "apptainer"}
    m = re.search(r"conda(?:\s+env(?:ironment)?)?\s+([\w.-]+)", t, re.I)
    if m and m.group(1).lower() not in ("env", "environment"):
        return {"software": "conda", "conda_env": m.group(1)}
    for c in sorted(conda, key=len, reverse=True):
        if re.search(rf"(?<![\w.-]){re.escape(c)}(?![\w.-])", t):
            return {"software": "conda", "conda_env": c}
    if re.search(r"docker", t, re.I):
        return {"software": "docker"}
    if re.search(r"what is (?:on|there)|system python|plain python|nothing|the python", t, re.I):
        return {"software": "none"}
    return {}


def account_of(text: str, known: list[str]) -> str | None:
    if re.search(r"no account|without (?:an )?account|不需要账户|没有账户", text, re.I):
        return ""
    m = re.search(r"(?:account|under|账户|账号)\s*[:：]?\s*([\w.-]+)", text, re.I)
    if m and m.group(1).lower() not in ("up", "to", "and"):
        return m.group(1)
    for a in known:
        if re.search(rf"(?<![\w.-]){re.escape(a)}(?![\w.-])", text):
            return a
    return None


def partition_of(text: str, parts: list[dict[str, Any]]) -> str:
    for p in sorted(parts, key=lambda p: len(p["name"]), reverse=True):
        if re.search(rf"(?<![\w.-]){re.escape(p['name'])}(?![\w.-])", text):
            return p["name"]
    return ""


def card_edits(text: str, card: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """What the person's words change on a card: (fields, what Pip says it did)."""
    f: dict[str, Any] = {}
    did: list[str] = []
    m = re.search(r"(?:call it|name it|rename it to|rename to|叫它?|改名为?)\s*[“\"']?([^”\"']+?)[”\"']?\s*$", text, re.I)
    if m:
        f["name"] = f["short"] = m.group(1).strip()[:60]
        did.append(f"named it “{f['name']}”")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:G|GB|GiB)\b", text, re.I)
    if m:
        f["memory_gb"] = float(m.group(1))
        did.append(f"{f['memory_gb']:g} GB of memory per run")
    m = re.search(r"(\d+)\s*(?:CPUs?|cores|核)", text, re.I)
    if m:
        f["cpus"] = int(m.group(1))
        did.append(f"{f['cpus']} CPUs")
    m = re.search(r"(\d+)\s*(?:×\s*)?GPUs?\b", text, re.I)
    if m:
        f["gpus"] = int(m.group(1))
        did.append(f"{f['gpus']} GPU{'s' if f['gpus'] != 1 else ''} per job")
    h = hours_of(text)
    if h and card.get("kind") == "slurm":
        f["hours"] = h
        did.append(f"up to {h:g} h")
    m = re.search(r"(?:image)\s+([\w./:@-]+)", text, re.I)
    if m and (card.get("software") == "docker" or card.get("kind") == "local-docker"):
        f["docker_image"] = m.group(1)
        did.append(f"image {m.group(1)}")
    return f, did


class Talk:
    def __init__(self, owner: str, where: str = "page", project_id: str = "", project: str = "",
                 edit: str = "") -> None:
        self.id = uuid.uuid4().hex[:12]
        self.owner = owner
        self.where = where
        self.project_id = project_id
        self.project = project
        self.edit = edit
        self.msgs: list[dict[str, Any]] = []
        self.ctx: dict[str, Any] = {}
        self.step = ""
        self.busy = False
        self.card: dict[str, Any] | None = None
        self.pending: dict[str, Any] | None = None
        self.here: dict[str, Any] = {}
        self.info: dict[str, Any] = {}
        self.task: asyncio.Task | None = None
        self.updated = time.time()

    # ------------------------------------------------------------------------------------------ what the page sees

    def view(self) -> dict[str, Any]:
        last_card = max((i for i, m in enumerate(self.msgs) if m.get("card")), default=-1)
        last_change = max((i for i, m in enumerate(self.msgs) if m.get("change")), default=-1)
        msgs = []
        for i, m in enumerate(self.msgs):
            x = {k: v for k, v in m.items() if k not in ("card", "change")}
            x["card"] = bool(m.get("card")) and i == last_card and self.card is not None
            x["change"] = bool(m.get("change")) and i == last_change and self.pending is not None
            msgs.append(x)
        card = None
        if self.card is not None:
            c = self.card
            card = {**c, "where": env_store.where(c), "software_text": env_store.software(c),
                    "resources": env_store.resources(c), "how": env_store.how(c)}
        head = "A new place to run"
        if self.edit:
            e = env_store.get(self.owner, self.edit)
            head = f"Changing {e['name']}" if e else "Changing an environment"
        return {"id": self.id, "where": self.where, "edit": self.edit, "head": head, "msgs": msgs, "busy": self.busy,
                "card": card, "pending": self.pending, "project_id": self.project_id, "project": self.project}

    def pip(self, text: str, chips: list[str] | None = None, **extra: Any) -> dict[str, Any]:
        m = {"who": "pip", "text": text, "chips": list(chips or []), **extra}
        self.msgs.append(m)
        self.updated = time.time()
        return m

    def me(self, text: str) -> None:
        for m in self.msgs:
            m["chips"] = []
        self.msgs.append({"who": "me", "text": _esc(text)[:600], "chips": []})

    def _chips(self) -> list[str]:
        for m in reversed(self.msgs):
            if m["who"] == "pip":
                return m.get("chips") or []
        return []

    # ------------------------------------------------------------------------------------------ tests, live

    def tests(self) -> _Tests:
        m = self.pip("", test=[])
        return _Tests(self, m)

    def background(self, coro: Any) -> None:
        self.busy = True

        async def go() -> None:
            try:
                await coro
            except Exception as exc:
                logger.warning("environment test failed", exc_info=True)
                self.pip(f"Something went wrong while I tested it ({type(exc).__name__}: {str(exc)[:200]}). "
                         "Try again, or say it another way.", ["Try again"])
            finally:
                self.busy = False
                self.updated = time.time()
        self.task = asyncio.create_task(go())

    async def settle(self) -> None:
        """Wait for the test running now (tests and the API use this)."""
        while self.task is not None and not self.task.done():
            await asyncio.wait({self.task})

    # ------------------------------------------------------------------------------------------ the start

    async def begin(self, text: str = "") -> None:
        self.here = await detect.here()
        h = self.here
        said = ["On this Mac, Docker is running." if h["docker"] else "On this Mac, Docker isn’t answering."]
        if h["hosts"]:
            said.append(f"Your SSH config lists {_list(h['hosts'])}.")
        else:
            said.append("Your SSH config lists no machines yet.")
        if h["sbatch"]:
            said.append("SLURM’s sbatch is on this Mac too.")
        if not text:
            self.step = "start"
            self.pip("I looked around first. " + " ".join(said) + " Where do your experiments usually run? "
                     "Say it your own way, or pick one.", START_CHIPS)
            return
        self.me(text)
        if said:       # only the first sentence follows the colon: lower its first letter, keep the others
            said[0] = said[0][0].lower() + said[0][1:]
        self.pip("I checked first: " + " ".join(said))
        await self._where(text)

    async def _where(self, text: str) -> None:
        kind = kind_of(text)
        chip = text in START_CHIPS
        if chip:
            kind = ["slurm", "ssh", "local-host"][START_CHIPS.index(text)]
        if kind == "mac":
            self.step = "start"
            self.pip("This Mac already runs each run in its own container. To give it another image or more memory, "
                     "close this and use Change on This Mac. Or set up somewhere else:", START_CHIPS[:2])
            return
        if not kind:
            self.step = "start"
            self.pip("I didn’t follow that one. Pick one of these, or say it another way.", START_CHIPS)
            return
        self.ctx = {"kind": kind, "remote_dir": "~/pippin-runs"}
        if kind == "local-host":
            await self._local()
            return
        host = "" if chip else host_of(text, self.here.get("hosts") or [])
        if host:
            self.ctx["host"] = host
            self._connect()
            return
        self._ask_host()

    def _ask_host(self) -> None:
        hosts = self.here.get("hosts") or []
        what = "the cluster’s login node" if self.ctx["kind"] == "slurm" else "the machine"
        self.step = "host"
        if len(hosts) == 1:
            self.pip(f"Is that **{hosts[0]}**?", [f"Yes, {hosts[0]}", "No, another host"])
        elif hosts:
            self.pip(f"Which one is {what}?", [*hosts[:5], "Another host"])
        else:
            self.pip(f"Which host is {what}? Its name or address is enough, as you’d type it after ssh.")

    # ------------------------------------------------------------------------------------------ connecting

    def _connect(self) -> None:
        self.background(self._connect_and_look())

    async def _connect_and_look(self) -> None:
        host = self.ctx["host"]
        t = self.tests()
        i = t.start(f"Connecting to {host}")
        ok, said, key = await detect.connect(host)
        if not ok:
            t.fail(i, said)
            self.step = "key"
            if key:
                self.pip(f"**{host}** asks for a password or a one-time code, or doesn’t know your key yet. Pippin "
                         "never types those. In Terminal, log in once and let your SSH key in:",
                         ["Done", "Another host"], code=f"ssh-copy-id {host}",
                         after="Then tell me, and I’ll carry on.")
            else:
                self.pip(f"The test stopped there: {said}.", ["Try again", "Another host"])
            return
        t.ok(i, said)
        i = t.start("Looking at what is there")
        try:
            info = await detect.probe(host)
        except RuntimeError as exc:
            t.fail(i, str(exc))
            self.step = "key"
            self.pip(f"The test stopped there: {exc}.", ["Try again", "Another host"])
            return
        self.info = info
        t.drop(i)
        if self.ctx["kind"] == "slurm":
            self._slurm_found(t, info)
        else:
            self._ssh_found(t, info)

    def _tools(self, info: dict[str, Any]) -> str:
        has = info.get("has") or []
        tools = [label for key, label in (("apptainer", "Apptainer"), ("singularity", "Singularity"),
                                          ("conda", "conda"), ("module", "modules")) if key in has]
        if "Apptainer" in tools and "Singularity" in tools:
            tools.remove("Singularity")
        d = "Docker is there" if info.get("docker") else "Docker isn’t there"
        if not tools:
            return d
        joined = tools[0] if len(tools) == 1 else ", ".join(tools[:-1]) + " and " + tools[-1]
        return f"{d}; {joined} {'are' if len(tools) > 1 else 'is'}"

    def _sw_chips(self, info: dict[str, Any], docker: bool) -> list[str]:
        chips = [f"My conda env {c}" for c in (info.get("conda") or []) if c != "base"][:3]
        has = info.get("has") or []
        if docker:
            chips.insert(0, "Docker there")
        if "module" in has:
            chips.append("module load")
        if "apptainer" in has or "singularity" in has:
            chips.append("An Apptainer image")
        if not chips:
            chips.append("What is on the machine")
        return chips

    def _slurm_found(self, t: _Tests, info: dict[str, Any]) -> None:
        if not info.get("sbatch"):
            t.add_fail("No SLURM there: sbatch is not on its PATH")
            self.step = "noslurm"
            self.pip(f"**{self.ctx['host']}** has no SLURM that I can reach. Set it up as a GPU machine over SSH "
                     "instead, or is the cluster another host?", ["Yes, as a GPU machine", "Another host"])
            return
        t.add_ok("Found the scheduler: " + (info.get("version") or "SLURM").replace("slurm", "SLURM"))
        parts = info.get("partitions") or []
        if parts:
            def p(x: dict[str, Any]) -> str:
                bits = []
                if x["gpus"]:
                    bits.append(f"{x['gpu'].upper() or 'GPU'}" + (f" ×{x['gpus']}" if x["gpus"] > 1 else ""))
                if x["hours"]:
                    bits.append(f"up to {x['hours']:g} h")
                return x["name"] + (f" ({', '.join(bits)})" if bits else "")
            t.add_ok("Partitions you can use: " + ", ".join(p(x) for x in parts[:6]))
        t.add_ok(self._tools(info))
        self.step = "sw"
        self.pip("How do you set up your software there?", self._sw_chips(info, docker=False))

    def _ssh_found(self, t: _Tests, info: dict[str, Any]) -> None:
        gpus = info.get("gpus") or []
        if gpus:
            free = sum(1 for g in gpus if g["used_mb"] < 2000)
            names = {g["name"] for g in gpus}
            same = len(names) == 1
            t.add_ok(f"{len(gpus)} × {gpus[0]['name']}, {gpus[0]['mem_gb']} GB each" if same else
                     f"{len(gpus)} GPUs: " + ", ".join(sorted(names)))
            t.add_ok(("all free" if free == len(gpus) else f"{free} of them free right now").capitalize())
        else:
            t.add_ok("No GPU there (nvidia-smi found none)")
        docker = bool(info.get("docker"))
        t.add_ok("Docker is running there too" if docker else self._tools(info))
        self.ctx.update(gpus=len(gpus), gpu_name=gpus[0]["name"] if gpus else "", cpus=info.get("cpus") or None,
                        memory_gb=info.get("mem_gb") or None)
        self.step = "sw"
        if docker:
            self.pip(f"Run inside Docker on **{self.ctx['host']}**, the same way as on this Mac, or directly with a "
                     "conda env?", self._sw_chips(info, docker=True))
        else:
            self.pip("How do you set up your software there?", self._sw_chips(info, docker=False))

    # ------------------------------------------------------------------------------------------ software

    async def _software(self, text: str) -> None:
        sw = software_of(text, self.info.get("conda") or [])
        if not sw:
            self.pip("I didn’t follow that one. Name a conda env, the modules you load, or the path of an "
                     "Apptainer image.", self._chips())
            return
        if sw["software"] == "modules" and not sw.get("modules"):
            self.step = "sw_mod"
            self.pip("Which modules do you load?")
            return
        if sw["software"] == "apptainer" and not sw.get("apptainer_image"):
            self.step = "sw_img"
            self.pip("Where is the image on the cluster?" if self.ctx["kind"] == "slurm" else "Where is the image there?")
            return
        if sw["software"] == "docker" and self.ctx["kind"] == "slurm":
            self.pip("Clusters seldom let jobs run Docker. Apptainer can run the same image: where is its .sif file?")
            self.step = "sw_img"
            return
        self.ctx.update(sw)
        if sw["software"] == "docker":
            self.ctx.setdefault("docker_image", env_store.mac(self.owner).get("docker_image") or "python:3.11-slim")
        self.background(self._check_software())

    async def _check_software(self) -> None:
        host = self.ctx["host"]
        t = self.tests()
        what = env_store.software(self.ctx)
        i = t.start(f"Checking {what} on {host}")
        ok, said = await detect.software(host, self.ctx)
        if not ok:
            t.fail(i, f"{what} did not work: {said}")
            self.step = "sw"
            self.pip("That didn’t work there. Which env, modules or image should it be?",
                     self._sw_chips(self.info, docker=bool(self.info.get("docker")) and self.ctx["kind"] == "ssh"))
            return
        t.ok(i, f"Checked {what} on {host}: {said}" if self.ctx.get("software") != "docker" else said)
        if self.ctx["kind"] == "slurm":
            self.step = "acct"
            accts = self.info.get("accounts") or []
            chips = [f"Account {a}, up to 24 h" for a in accts[:2]] or ["No account, up to 24 h"]
            self.pip("Which account do you submit under, and how long do your jobs usually run?", chips)
            return
        i = t.start("Copying a test folder there and back")
        ok, said = await detect.sync_test(host, self.ctx)
        if not ok:
            t.fail(i, f"Copying files did not work: {said}")
            self.step = "sw"
            self.pip("Files couldn’t be copied there and back (rsync). Is rsync installed on the machine?",
                     ["Try again"])
            return
        t.ok(i, said)
        gpus = self.ctx.get("gpus") or 0
        self._card({"name": self.ctx["host"], "short": self.ctx["host"],
                    "tested": {"at": time.time(), "ok": True,
                               "text": f"Just now: {'GPUs visible' if gpus else 'connected'}, files copied both ways"}})

    # ------------------------------------------------------------------------------------------ the cluster's limits

    def _pick_partition(self, text: str) -> str:
        parts = self.info.get("partitions") or []
        named = partition_of(text, parts)
        if named:
            return named
        if self.ctx.get("partition"):
            return self.ctx["partition"]
        gpu = [p for p in parts if p["gpus"]]
        pick = next((p for p in gpu if p["default"]), None) or (gpu[0] if gpu else None) \
            or next((p for p in parts if p["default"]), None) or (parts[0] if parts else None)
        return pick["name"] if pick else ""

    async def _limits(self, text: str) -> None:
        acct = account_of(text, self.info.get("accounts") or [])
        if acct is not None:
            self.ctx["account"] = acct
        h = hours_of(text)
        if h:
            self.ctx["hours"] = h
        self.ctx.setdefault("hours", 24.0)
        if "account" not in self.ctx:
            accts = self.info.get("accounts") or []
            self.ctx["account"] = accts[0] if len(accts) == 1 else ""   # empty: SLURM's default account
        self.ctx["partition"] = self._pick_partition(text)
        part = next((p for p in self.info.get("partitions") or [] if p["name"] == self.ctx["partition"]), None)
        self.ctx["gpus"] = 1 if part and part["gpus"] else 0
        self.ctx["gpu_name"] = (part or {}).get("gpu", "").upper()
        self.ctx["partitions"] = [p["name"] for p in self.info.get("partitions") or []]
        self.background(self._slurm_test())

    async def _slurm_test(self) -> None:
        host, c = self.ctx["host"], self.ctx
        part = c.get("partition") or "the default partition"
        t = self.tests()
        under = f" under {c['account']}" if c.get("account") else ""
        i = t.start(f"Asking SLURM whether {part} takes {c['hours']:g} h jobs{under}")
        ok, why, said = await detect.check_limits(host, c)
        if not ok:
            self._refused(t, i, why, said)
            return
        t.ok(i, f"SLURM takes {c['hours']:g} h jobs on {part}{under}")
        i = t.start("Submitting a 1-minute test job")

        async def step(text: str) -> None:
            nonlocal i
            t.ok(i, text)
            i = t.start("Waiting in the queue" if text.startswith("Submitted") else "Looking at what it saw")
        r = await detect.test_job(host, c, step=step)
        if not r["ok"]:
            if r.get("pending"):
                t.fail(i, f"Still waiting in the queue after {int(detect.QUEUE_WAIT_S // 60)} min "
                          f"({r.get('reason') or 'no reason given'})")
                self.step = "pending"
                self.ctx["_pending_job"] = r.get("id")
                self.pip(f"The test job is still waiting in the queue ({r.get('reason') or 'no reason given'}). The "
                         "cluster may just be busy. Save it anyway, or wait longer?", ["Save it anyway", "Wait longer"])
                return
            if r.get("why") and r["why"] != "other":
                self._refused(t, i, r["why"], r.get("error", ""))
                return
            t.fail(i, f"The test job failed: {r.get('error')}")
            self.step = "acct"
            self.pip("The test job didn’t work. Check the software or the partition, and tell me what to change.",
                     ["Try again"])
            return
        gpu = r.get("gpu") or ""
        if gpu:
            c["gpu_name"] = gpu.replace("NVIDIA ", "")
            t.ok(i, f"Got 1 × {c['gpu_name']}" + (", and PyTorch sees it" if r.get("cuda") else ""))
        else:
            t.ok(i, "Ran on a node, as it should")
        if r.get("copied"):
            t.add_ok("Copied the test result back to this Mac")
        waited = detect._dur(float(r.get("waited_s") or 0))
        self._card({"name": f"Cluster {host}", "short": host, "cpus": 8, "memory_gb": 64,
                    "tested": {"at": time.time(), "ok": True,
                               "text": f"Just now: {('a ' + c['gpu_name']) if gpu else 'a node'} after {waited} in the queue"}})

    def _refused(self, t: _Tests, i: int, why: str, said: str) -> None:
        c = self.ctx
        parts = self.info.get("partitions") or []
        part = next((p for p in parts if p["name"] == c.get("partition")), None)
        self.step = "limit"
        if why == "time" and part and part.get("hours"):
            t.fail(i, f"SLURM refused it: {part['name']} allows at most {part['hours']:g} h")
            longer = [p for p in parts if p["hours"] is None or p["hours"] > part["hours"]]
            longer = [p for p in longer if bool(p["gpus"]) == bool(part["gpus"])] or longer
            chips = [f"{part['hours']:g} h on {part['name']}"]
            alt = ""
            if longer:
                q = longer[0]
                chips.append(q["name"])
                alt = (f", or **{q['name']}**, which allows {q['hours']:g} hours" if q["hours"] else
                       f", or **{q['name']}**, which has no limit") + " but usually means a longer wait in the queue"
            self.pip(f"The test stopped there: **{part['name']}** allows at most {part['hours']:g} hours. Use "
                     f"{part['hours']:g} hours on {part['name']}{alt}?", chips)
            return
        if why == "time":
            t.fail(i, f"SLURM refused the time limit: {said}")
            self.pip("SLURM won’t take jobs that long there. How many hours should jobs ask for?", ["12 h", "4 h"])
            return
        if why == "account":
            t.fail(i, f"SLURM refused the account: {said}")
            accts = self.info.get("accounts") or []
            self.pip(f"SLURM doesn’t take jobs under **{c.get('account') or 'no account'}** there. Which account "
                     "should it be?", [f"Account {a}" for a in accts[:3]] or ["No account"])
            return
        if why == "partition":
            t.fail(i, f"SLURM refused the partition: {said}")
            self.pip("You can’t submit to that partition. Which one should it be?", [p["name"] for p in parts[:4]])
            return
        t.fail(i, f"SLURM refused it: {said}")
        self.pip("SLURM refused the test job, for the reason above. Tell me what to change (partition, account, "
                 "hours, GPUs).", ["Try again"])

    # ------------------------------------------------------------------------------------------ this Mac, no container

    async def _local(self) -> None:
        self.step = "lpy"
        envs = [e["name"] for e in self.here.get("conda") or [] if e["name"] != "base"][:3]
        self.pip("Then the agents’ commands run on this Mac directly, starting in the run’s folder. Nothing walls them "
                 "in the way a container does, so use it for work you trust. Which Python should runs use?",
                 [*(f"My conda env {e}" for e in envs), "The Python on this Mac"])

    async def _local_python(self, text: str) -> None:
        sw = software_of(text, [e["name"] for e in self.here.get("conda") or []])
        if sw.get("software") == "conda":
            env = next((e for e in self.here.get("conda") or [] if e["name"] == sw["conda_env"]), None)
            if env is None:
                self.pip(f"I don’t see a conda env called **{sw['conda_env']}** on this Mac. Which one?",
                         [f"My conda env {e['name']}" for e in self.here.get("conda") or []][:4] + ["The Python on this Mac"])
                return
            self.ctx.update(software="conda", conda_env=env["name"], python=env["bin"])
        else:
            self.ctx.update(software="none", python="")
        self.background(self._local_test())

    async def _local_test(self) -> None:
        t = self.tests()
        what = f"conda env {self.ctx['conda_env']}" if self.ctx.get("software") == "conda" else "the Python on this Mac"
        i = t.start(f"Looking for {what}")
        ok, said = await detect.local_python(self.ctx)
        if not ok:
            t.fail(i, f"{what} did not start: {said}")
            self.step = "lpy"
            self.pip("That Python didn’t start. Which one should runs use?", ["The Python on this Mac"])
            return
        t.ok(i, f"Found {what}: Python {said}")
        import os
        self._card({"name": "This Mac, no container", "short": "No container", "cpus": os.cpu_count() or 4,
                    "memory_gb": None, "gpus": 0,
                    "tested": {"at": time.time(), "ok": True, "text": f"Just now: Python {said}"}})

    # ------------------------------------------------------------------------------------------ the card

    def _card(self, extra: dict[str, Any]) -> None:
        card = {k: v for k, v in self.ctx.items() if not k.startswith("_")}
        card.update({k: v for k, v in extra.items() if v is not None or k not in card})
        if self.where == "new-run" and self.project:
            card.setdefault("made_for", f"{self.project}, while planning a run")
        card["detected"] = {"partitions": self.info.get("partitions") or [], "accounts": self.info.get("accounts") or []}
        self.card = card
        self.step = "card"
        self.pip(DONE_PIP, card=True)

    def _edit_card(self, text: str) -> None:
        assert self.card is not None
        f, did = card_edits(text, self.card)
        part = partition_of(text, self.info.get("partitions") or [])
        if part and self.card.get("kind") == "slurm":
            f["partition"] = part
            did.append(f"partition {part}")
        if not did:
            note = _esc(text)[:300]
            f["notes"] = (self.card.get("notes") + "; " if self.card.get("notes") else "") + note
            did.append("kept what you said as a note on it")
        self.card.update(f)
        self.pip(f"Changed: {', '.join(did)}. Anything else, or save it?", card=True)

    # ------------------------------------------------------------------------------------------ the person's replies

    async def reply(self, text: str) -> None:
        text = text.strip()
        if not text or self.busy:
            return
        self.me(text)
        self.updated = time.time()
        if self.edit:
            await self._edit_reply(text)
            return
        s = self.step
        if s == "start":
            await self._where(text)
        elif s in ("host",):
            if re.match(r"^(no|another)\b", text, re.I):
                self.pip("Which host? Its name or address is enough, as you’d type it after ssh.")
                return
            m = re.match(r"^yes,?\s*(.+)$", text, re.I)
            host = m.group(1).strip() if m else host_of(text, self.here.get("hosts") or [])
            if not host:
                self.pip("Which host? Its name or address is enough, as you’d type it after ssh.")
                return
            self.ctx["host"] = host
            self._connect()
        elif s == "key":
            if re.match(r"^(another|no)\b", text, re.I):
                self.step = "host"
                self.pip("Which host? Its name or address is enough, as you’d type it after ssh.")
                return
            host = host_of(text, self.here.get("hosts") or [])
            if host and host != self.ctx.get("host") and not re.match(r"^(done|try|ok|yes)", text, re.I):
                self.ctx["host"] = host
            self._connect()
        elif s == "noslurm":
            if re.search(r"gpu|ssh|yes", text, re.I):
                self.ctx["kind"] = "ssh"
                t = self.tests()
                self._ssh_found(t, self.info)
            else:
                self.step = "host"
                self.pip("Which host is the cluster’s login node?")
        elif s == "sw":
            if text == "Try again" and self.ctx.get("software"):
                self.background(self._check_software())
                return
            await self._software(text)
        elif s == "sw_mod":
            self.ctx.update(software="modules", modules=" ".join(re.split(r"[ ,]+", re.sub(r"^module\s+load\s+", "", text))))
            self.background(self._check_software())
        elif s == "sw_img":
            path = re.search(r"([~/\w.-]+\.sif)", text)
            self.ctx.update(software="apptainer", apptainer_image=path.group(1) if path else text.split()[0])
            self.background(self._check_software())
        elif s in ("acct", "limit"):
            await self._limits(text)
        elif s == "pending":
            if re.search(r"save", text, re.I):
                self._card({"name": f"Cluster {self.ctx['host']}", "short": self.ctx["host"], "cpus": 8, "memory_gb": 64,
                            "tested": {"at": time.time(), "ok": False,
                                       "text": "Connected and SLURM takes the jobs; the test job had not started yet"}})
            else:
                self.background(self._slurm_test())
        elif s == "lpy":
            await self._local_python(text)
        elif s == "card":
            self._edit_card(text)
        else:
            self.pip("I didn’t follow that one. Pick one of these, or say it another way.", self._chips())

    # ------------------------------------------------------------------------------------------ changing one

    def begin_edit(self) -> None:
        e = env_store.get(self.owner, self.edit)
        if e is None:
            raise KeyError(self.edit)
        chips = ["Test it again"]
        if e["kind"] == "local-docker":
            chips.insert(0, "Give each run 16 GB of memory")
        if e["kind"] == "slurm":
            chips.insert(0, "Up to 12 h per job")
        if env_store.defaults(self.owner)["new"] != e["id"]:
            chips.append("Use it for new projects by default")
        self.step = "edit"
        self.pip(f"What should change about **{e['name']}**? Say it your own way.", chips)

    async def _edit_reply(self, text: str) -> None:
        e = env_store.get(self.owner, self.edit)
        if e is None:
            self.pip("That environment is gone.")
            return
        if re.search(r"test", text, re.I):
            self.background(self._retest(e))
            return
        if re.search(r"new projects|by default|默认", text, re.I):
            self.pending = {"label": f"New projects run on {e['name']} unless you choose otherwise",
                            "default_new": True}
        else:
            f, did = card_edits(text, e)
            part = partition_of(text, (e.get("detected") or {}).get("partitions") or [])
            if part and e.get("kind") == "slurm":
                f["partition"] = part
            sw = software_of(text, []) if re.search(r"conda|module|\.sif|apptainer", text, re.I) else {}
            if sw.get("software") and e["kind"] in ("ssh", "slurm"):
                f.update(sw)
            if not f:
                f = {"notes": _esc(text)[:300]}
            labels = {"name": "Name", "memory_gb": "Memory per run", "cpus": "CPUs", "gpus": "GPUs per job",
                      "hours": "Time per job", "partition": "Partition", "docker_image": "Image", "notes": "Note",
                      "software": "Software", "conda_env": "conda env", "modules": "Modules",
                      "apptainer_image": "Apptainer image"}
            unit = {"memory_gb": " GB", "hours": " h"}

            def val(k: str, v: Any) -> str:
                return "none" if v in (None, "") else f"{v:g}{unit.get(k, '')}" if isinstance(v, float) else f"{v}{unit.get(k, '')}"
            rows = [f"{labels.get(k, k)}: {val(k, e.get(k))} → {val(k, v)}" for k, v in f.items() if k != "short"]
            self.pending = {"label": "; ".join(rows), "fields": {**f, **({"short": f["name"]} if "name" in f else {})}}
        self.pip("Here is the change:", change=True, after="Apply it?")

    async def _retest(self, e: dict[str, Any]) -> None:
        t = self.tests()
        k = e["kind"]
        if k == "local-docker":
            i = t.start("Asking Docker")
            ok = self.here.get("docker") if self.here else (await detect.here())["docker"]
            (t.ok if ok else t.fail)(i, "Docker is running" if ok else "Docker isn’t answering")
            text = "Docker is running" if ok else "Docker isn’t answering"
        elif k == "local-host":
            i = t.start("Running Python")
            ok, said = await detect.local_python(e)
            (t.ok if ok else t.fail)(i, f"Python {said}" if ok else said)
            text = f"Python {said}" if ok else said
        else:
            host = e["host"]
            i = t.start(f"Connecting to {host}")
            ok, said, key = await detect.connect(host, e.get("ssh_options"))
            if not ok:
                t.fail(i, said)
                text = said
                if key:
                    self.pip(f"**{host}** didn’t take your SSH key. Pippin never types a password. In Terminal:",
                             ["Test it again"], code=f"ssh-copy-id {host}", after="Then tell me, and I’ll test again.")
            else:
                t.ok(i, said)
                i = t.start(f"Checking {env_store.software(e)}")
                ok, said = await detect.software(host, e, e.get("ssh_options"))
                (t.ok if ok else t.fail)(i, said)
                text = said
                if ok and k == "slurm":
                    i = t.start(f"Asking SLURM about {e.get('partition') or 'the partition'}")
                    ok2, why, s2 = await detect.check_limits(host, e, e.get("ssh_options"))
                    (t.ok if ok2 else t.fail)(i, f"SLURM takes {float(e.get('hours') or 24):g} h jobs there" if ok2 else s2)
                    ok = ok and ok2
                    text = text if ok2 else s2
        env_store.change(self.owner, e["id"], {"tested": {"at": time.time(), "ok": bool(ok),
                                                         "text": ("Just now: still works" if ok else f"Just now: {text}")}})
        if ok:
            self.pip("Still works. Nothing changed.", [])

    def apply(self) -> dict[str, Any]:
        if not self.pending or not self.edit:
            raise ValueError("nothing to apply")
        p, self.pending = self.pending, None
        if p.get("default_new"):
            env_store.set_new_default(self.owner, self.edit)
            e = env_store.get(self.owner, self.edit)
        else:
            e = env_store.change(self.owner, self.edit, p.get("fields") or {})
        self.pip("Done.", [])
        return e or {}

    def skip(self) -> None:
        self.pending = None
        self.pip("Left it as it was.", [])

    # ------------------------------------------------------------------------------------------ saving

    def save(self, mode: str) -> dict[str, Any]:
        if self.card is None or self.busy:
            raise ValueError("nothing to save yet")
        env = env_store.add(self.owner, self.card)
        if mode == "proj" and self.project_id:
            env_store.set_project_default(self.owner, self.project_id, env["id"])
        elif mode == "new":
            env_store.set_new_default(self.owner, env["id"])
        TALKS.pop(self.id, None)
        return env


class _Tests:
    """The steps of one test, as they tick."""

    def __init__(self, talk: Talk, msg: dict[str, Any]) -> None:
        self.talk, self.msg = talk, msg

    def _touch(self) -> None:
        self.talk.updated = time.time()

    def start(self, text: str) -> int:
        self.msg["test"].append({"t": text, "st": "run"})
        self._touch()
        return len(self.msg["test"]) - 1

    def ok(self, i: int, text: str) -> None:
        self.msg["test"][i] = {"t": text, "st": "ok"}
        self._touch()

    def fail(self, i: int, text: str) -> None:
        self.msg["test"][i] = {"t": text, "st": "fail"}
        self._touch()

    def drop(self, i: int) -> None:
        self.msg["test"].pop(i)

    def add_ok(self, text: str) -> None:
        self.msg["test"].append({"t": text, "st": "ok"})

    def add_fail(self, text: str) -> None:
        self.msg["test"].append({"t": text, "st": "fail"})


# ----------------------------------------------------------------------------------------------- the registry

def _tidy() -> None:
    now = time.time()
    for k in [k for k, t in TALKS.items() if now - t.updated > KEEP_S and not t.busy]:
        TALKS.pop(k, None)


async def start(owner: str, text: str = "", where: str = "page", project_id: str = "", project: str = "") -> Talk:
    _tidy()
    t = Talk(owner, where, project_id, project)
    TALKS[t.id] = t
    await t.begin(text)
    return t


def start_edit(owner: str, env_id: str, where: str = "page") -> Talk:
    _tidy()
    t = Talk(owner, where, edit=env_id)
    t.begin_edit()
    TALKS[t.id] = t
    return t


def get(owner: str, talk_id: str) -> Talk:
    t = TALKS.get(talk_id)
    if t is None or t.owner != owner:
        raise KeyError(talk_id)
    return t


def close(owner: str, talk_id: str) -> None:
    t = TALKS.get(talk_id)
    if t is not None and t.owner == owner:
        if t.task is not None and not t.task.done():
            t.task.cancel()
        TALKS.pop(talk_id, None)

