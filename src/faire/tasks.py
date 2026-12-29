"""Planning and running a dataset's work, decided by the branch.

Rules and checks act on one dataset clone (a CI checkout or a person's clone) on a session
branch; the sample is read from the branch name (``convert/<label>``). :func:`pipeline` says
what a CI pipeline does on any branch.
"""

from __future__ import annotations

import glob
import json
import logging
import os
import posixpath
import re
import subprocess
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from pathlib import Path

import yaml
from datalad.api import Dataset
from datalad.runner.exception import CommandError

from faire import remotes
from faire.branches import checkout_sources
from faire.containers import entries, get_image, install_cached
from faire.merging import drivers
from faire.rules import (
    COMPLETENESS,
    Artifacts,
    Check,
    configured,
    expand,
    load,
    proposals,
    timeout_minutes,
)
from faire.state import (
    BASE,
    TRAILER_RULE,
    TRAILER_SAMPLE,
    branch_base,
    ensure_subdatasets,
    fingerprint,
    git,
    inside,
    log,
    match,
    parse_label,
    records,
    rule_state,
    sample_of,
    tree,
)

logger = logging.getLogger("faire.tasks")

PUSH_RETRIES = 5
ARTIFACTS_EXPIRE = "30 days"  # default of FAIRE_ARTIFACTS_EXPIRE
COLLECTION_PREFIX = "collection-"


class TaskError(RuntimeError):
    pass


@dataclass(frozen=True)
class Task:
    id: str
    rule: str
    sample: str
    after: tuple[str, ...] = ()
    runner: str | None = None
    remotes: str | None = None
    timeout: str | None = None
    sbatch: str | None = None


def active_branch(ds: Dataset) -> str:
    branch = ds.repo.get_active_branch()
    if not branch:
        raise TaskError("not on a branch")
    return branch


def _sample(ds: Dataset, branch: str) -> str:
    label = sample_of(branch)
    if label is None:
        raise TaskError(f"{branch!r} is not a session branch")
    return label


# -- plan ----------------------------------------------------------------------------------


def plan(ds: Dataset, branch: str | None = None) -> list[Task]:
    """Due tasks of the branch's sample, plus tasks ordered after them, in run order.

    Refuses when a rule ran twice without the sample's source data changing (a loop)."""
    branch = branch or active_branch(ds)
    label = sample_of(branch)
    if label is None:
        return []
    loop = guard(ds, branch)
    if loop:
        raise TaskError(loop)
    rules, _ = load(ds)
    planned = {n for n, r in rules.items() if rule_state(ds, rules, r, label, branch).due}
    grew = True
    while grew:
        extra = {r.name for r in rules.values() if set(r.after) & planned} - planned
        planned |= extra
        grew = bool(extra)
    tasks, done = [], set()
    while len(done) < len(planned):  # topological order on faire-after
        ready = sorted(n for n in planned - done if not (set(rules[n].after) & planned) - done)
        for name in ready:
            rule = rules[name]
            tasks.append(Task(f"{name}:{label}", name, label,
                              tuple(f"{a}:{label}" for a in rule.after if a in planned),
                              rule.runner, rule.remotes, rule.timeout, rule.sbatch))
        done |= set(ready)
    return tasks


def levels(tasks: list[Task]) -> list[list[Task]]:
    depth: dict[str, int] = {}
    for t in tasks:  # tasks are in topological order
        depth[t.id] = 1 + max((depth[a] for a in t.after), default=-1)
    out: list[list[Task]] = [[] for _ in range(max(depth.values(), default=-1) + 1)]
    for t in tasks:
        out[depth[t.id]].append(t)
    return out


# -- run -----------------------------------------------------------------------------------


def enable_remotes(ds: Dataset) -> dict[str, str]:
    """Enable the special remotes this job wants (``FAIRE_ENABLE_REMOTES``) in ``ds``; the
    subdatasets get theirs as they are installed."""
    try:
        return remotes.enable_wanted(ds)
    except remotes.RemoteError as exc:
        raise TaskError(str(exc)) from exc


def run_task(ds: Dataset, task_id: str, push: bool = True) -> str:
    """Run one task if it is still due; return ``ran``, ``up-to-date`` or ``no-inputs``."""
    name, _, label = task_id.partition(":")
    rules, _ = load(ds)
    if name not in rules:
        raise TaskError(f"no rule {name!r} in this dataset")
    rule = rules[name]
    branch = active_branch(ds)
    enable_remotes(ds)
    checkout_sources(ds)
    entities = parse_label(label)
    install_cached(ds, _needs(ds, name, rule.inputs, entities))
    state = rule_state(ds, rules, rule, label, branch)
    if not state.present:
        return "no-inputs"
    if not state.due:
        return "up-to-date"
    message = f"faire: {name} {label}\n\n{TRAILER_RULE}: {name}\n{TRAILER_SAMPLE}: {label}"
    if os.environ.get("GITHUB_ACTIONS"):
        message += "\n\n[skip ci]"
    get_image(ds, name)
    head = ds.repo.get_hexsha()
    ds.containers_run(
        expand(rule.cmd, entities), container_name=name,
        inputs=[expand(p, entities) for p in rule.inputs],
        outputs=[expand(p, entities) for p in rule.outputs],
        message=message, result_renderer="disabled",
    )
    if ds.repo.get_hexsha() == head:
        # DataLad commits nothing when nothing changed: record the run, or the rule stays due
        ds.repo.call_git(["commit", "-q", "--allow-empty", "-m", message])
    if push:
        publish(ds, branch)
    return "ran"


def run_all(ds: Dataset, push: bool = True, max_waves: int = 20) -> list[str]:
    """Run waves of due tasks in this process until nothing is due (fallback for any CI)."""
    branch = active_branch(ds)
    lines: list[str] = []
    for _ in range(max_waves):
        ran = 0
        for task in plan(ds, branch):
            status = run_task(ds, task.id, push=False)
            lines.append(f"{task.id}: {status}")
            ran += status == "ran"
        if not ran:
            break
        loop = guard(ds, branch)
        if loop:
            raise TaskError(loop)
    if push and lines:
        publish(ds, branch)
    return lines


def _unheld(ds: Dataset, branch: str, collection: list[str]) -> list[str]:
    """Annexed files present here, changed since ``origin/<branch>`` (all files without it),
    that none of the ``collection`` remotes holds."""
    base = f"refs/remotes/origin/{branch}"
    if _ref_exists(ds, base):
        raw = ds.repo.call_git(["diff", "--raw", "-z", "--no-renames", "--diff-filter=AMT",
                                base, "HEAD"], read_only=True).split("\0")
        # pairs of ":<modes> <shas> <status>" and path; gitlinks (subdatasets) are not files
        files = [path for meta, path in zip(raw[::2], raw[1::2], strict=False)
                 if meta and meta.split()[1] != "160000"]
        if not files:
            return []
    else:
        files = None
    match = [arg for name in collection for arg in ("--and", "--not", "--in", name)][1:]
    out = ds.repo.call_annex(["find", *match], files=files)
    return [line for line in out.splitlines() if line]


def _ref_exists(ds: Dataset, ref: str) -> bool:
    try:
        ds.repo.call_git(["rev-parse", "-q", "--verify", ref], read_only=True)
        return True
    except CommandError as exc:
        logger.debug("%s does not exist: %s", ref, exc)
        return False


def publish(ds: Dataset, branch: str, ci: bool = False) -> None:
    """Content to the collection remotes, then merge the remote branch and push, with retries.

    Fails before pushing history when an annexed file changed on ``branch`` is then in no
    collection remote: the platform holds no content, so it would be lost with this clone.
    The push starts a pipeline only with ``ci`` (the end of a wave)."""
    remotes.verify_all(ds)
    for name, reason in enable_remotes(ds).items():
        # reachable from some runners only: content wanted there is caught by the check below,
        # unless another collection remote holds it
        logger.warning("%s cannot be enabled here, so nothing is sent to it: %s", name, reason)
    collection = []
    for name in sorted(ds.repo.get_remotes()):
        if not name.startswith(COLLECTION_PREFIX):
            continue
        url = ds.config.get(f"remote.{name}.url") or ""
        hf = remotes.kind(url) == "hf"
        if hf:
            remotes.authenticate(url)
        ds.push(to=name, data="auto-if-wanted", result_renderer="disabled")
        if hf:
            remotes.push_mirrors(ds, name, [branch])
        collection.append(name)
    unheld = _unheld(ds, branch, collection)
    if unheld:
        shown = ", ".join(unheld[:5]) + (f" and {len(unheld) - 5} more" if len(unheld) > 5 else "")
        raise TaskError(
            f"{len(unheld)} annexed files are in no collection remote "
            f"({', '.join(collection) or 'none configured'}): {shown}; nothing pushed. "
            "Add a collection distribution, or widen its wanted expression.")
    options = ["-o", "ci.skip"] if os.environ.get("GITLAB_CI") and not ci else []
    for attempt in range(PUSH_RETRIES):
        try:
            # --no-verify: git-annex's hook refuses pushes from clones with unverified remotes
            ds.repo.call_git(["push", "-q", "--no-verify", *options, "origin",
                              f"HEAD:refs/heads/{branch}", "git-annex"])
            return
        except CommandError as exc:
            logger.debug("push of %s refused, attempt %d: %s", branch, attempt + 1, exc)
            if attempt == PUSH_RETRIES - 1:
                raise
            ds.repo.call_git(["fetch", "-q", "origin",
                              f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
                              "+refs/heads/git-annex:refs/remotes/origin/git-annex"])
            with drivers(ds, keep="theirs"):  # what is already pushed stays
                ds.repo.call_git(["merge", "-q", "--no-edit", f"refs/remotes/origin/{branch}"])
            ds.repo.call_annex(["merge"])


# -- loop guard and next wave ---------------------------------------------------------------


def _source_state(ds: Dataset, rules: dict, label: str, commit: str) -> dict[str, str]:
    """The sample's files in source subdatasets at ``commit``, for every rule's inputs."""
    entities = parse_label(label)
    entries = tree(ds, commit)
    subs = [p for p, (kind, _) in entries.items() if kind == "commit"]
    patterns = [expand(p, entities) for r in rules.values() for p in r.inputs]
    reaching = [p for p in patterns if any(inside(p, s) is not None for s in subs)]
    return fingerprint(ds, reaching, commit)


def guard(ds: Dataset, branch: str) -> str | None:
    """A message when a rule ran twice on the branch without the sample's sources changing."""
    label = sample_of(branch)
    if label is None:
        return None
    rules, _ = load(ds)
    base = branch_base(ds, branch)
    for name in rules:
        found = records(ds, name, label, base)
        if len(found) >= 2 and (_source_state(ds, rules, label, found[1])
                                == _source_state(ds, rules, label, found[0])):
            between = {t.get(TRAILER_RULE, ["?"])[0] for _, t in log(ds, f"{found[1]}..{found[0]}")}
            involved = ", ".join(sorted(between | {name}))
            return (f"{name} ran twice on {branch} without its sources changing; rules "
                    f"{involved} modify each other's inputs: declare their order with "
                    f"faire-after")
    return None


def next_wave(ds: Dataset, since: str, platform, repository) -> str:
    """Start a pipeline when the branch moved since ``since`` (the pipeline's commit) and the
    wave's last push did not start one."""
    branch = active_branch(ds)
    ds.repo.call_git(["fetch", "-q", "origin",
                      f"+refs/heads/{branch}:refs/remotes/origin/{branch}"])
    head = git(ds, "rev-parse", f"refs/remotes/origin/{branch}").strip()
    if head == since:
        return "settled"
    return f"started pipeline {platform.start_pipeline(repository, branch, {})}"


# -- checks --------------------------------------------------------------------------------


@dataclass
class CheckResult:
    name: str
    blocking: bool
    passed: bool
    output: str
    modified: list[str]
    applies: bool = True


def _status(ds: Dataset) -> set[str]:
    out = ds.repo.call_git(["status", "--porcelain", "--untracked-files=all"], read_only=True)
    return set(filter(None, out.splitlines()))


def command(ds: Dataset, name: str, cmd: str, entities: dict[str, str]) -> str:
    """The shell command of container entry ``name`` running ``cmd`` (no run record)."""
    props = entries(ds)[name]
    image = props["image"]
    cmdexec = props.get("cmdexec", "{cmd}")
    image_ds = Path(ds.path)
    values = {"img": image, "cmd": expand(cmd, entities),
              "img_dspath": str(image_ds), "img_dirpath": str(Path(image).parent),
              "python": "python3"}
    return re.sub(r"\{(img|cmd|img_dspath|img_dirpath|python)\}",
                  lambda m: values[m.group(1)], cmdexec)


def _matches(ds: Dataset, patterns: list[str]) -> list[str]:
    ensure_subdatasets(ds, patterns)
    return [p for pat in patterns
            for p in glob.glob(str(Path(ds.path) / pat), recursive=True)]


def not_applicable(ds: Dataset, check: Check, entities: dict[str, str]) -> str | None:
    """Why ``check`` does not apply on the checked-out branch (None when it applies): a
    ``faire-config`` path is absent, or, for a sample, none of its inputs match."""
    for path in check.config:
        if not _matches(ds, [expand(path, entities)]):
            return f"{path} absent"
    if check.inputs and entities and not _matches(ds, [expand(p, entities)
                                                       for p in check.inputs]):
        return "no input of the sample"
    return None


def run_checks(ds: Dataset, stage: str, sample: str | None = None, only: str | None = None,
               waived: tuple[str, ...] = (), failed: tuple[str, ...] = ()
               ) -> list[CheckResult]:
    """Run the checks of ``stage`` that apply; a check must leave the worktree unchanged.
    ``failed`` names checks run elsewhere (``completeness``) that did not pass: the checks
    following them are skipped."""
    _, checks = load(ds)
    enable_remotes(ds)
    checkout_sources(ds)
    selected = [c for c in checks.values() if stage in c.stages and (only in (None, c.name))]
    if only and not selected:
        raise TaskError(f"no check {only!r} for stage {stage!r}")
    entities = parse_label(sample) if sample else {}
    results = []
    failed = set(failed)  # checks that failed, or were skipped after one that did
    for check in _check_order(selected, only is not None):
        blocker = next((a for a in check.after if a in failed), None)
        if blocker:
            failed.add(check.name)
            results.append(CheckResult(check.name, check.blocking, True,
                                       f"{blocker} did not pass", [], applies=False))
            continue
        install_cached(ds, _needs(ds, check.name, check.inputs, entities))
        reason = not_applicable(ds, check, entities)
        if reason:
            results.append(CheckResult(check.name, check.blocking, True,
                                       reason, [], applies=False))
            continue
        get_image(ds, check.name)
        if check.inputs and sample:
            paths = _matches(ds, [expand(p, entities) for p in check.inputs])
            if paths:
                ds.get(paths, result_renderer="disabled")
        before = _status(ds)
        env = {**os.environ, "FAIRE_WAIVED": "\n".join(waived), "FAIRE_SAMPLE": sample or "",
               "FAIRE_STAGE": stage}
        proc = subprocess.run(command(ds, check.name, check.cmd, entities), shell=True,
                              cwd=ds.path, env=env, capture_output=True, text=True)
        produced = [expand(a, entities) for a in check.artifacts.paths]
        # its artifacts (a report) are expected output, not a modification of the dataset
        modified = sorted(m for m in _status(ds) - before
                          if not any(match(a, m[3:]) for a in produced))
        results.append(CheckResult(check.name, check.blocking,
                                   proc.returncode == 0 and not modified,
                                   (proc.stdout + proc.stderr).strip(), modified))
        if not results[-1].passed:
            failed.add(check.name)
    return results


def _needs(ds: Dataset, name: str, inputs, entities: dict[str, str]) -> list[str]:
    """Image and expanded inputs of container entry ``name``, relative to the dataset."""
    image = entries(ds)[name].get("image")
    return ([image] if isinstance(image, str) else []) + [expand(p, entities) for p in inputs]


def _check_order(checks: list[Check], alone: bool) -> list[Check]:
    """``checks`` with each one after those it follows (``faire-after``). A single check run
    on its own (a CI job, ordered by the pipeline) is not ordered."""
    if alone:
        return checks
    names = {c.name for c in checks}
    out: list[Check] = []
    while len(out) < len(checks):
        ready = [c for c in checks if c not in out
                 and not ({a for a in c.after if a in names} - {o.name for o in out})]
        if not ready:
            raise TaskError("checks follow each other in a cycle: "
                            + ", ".join(c.name for c in checks if c not in out))
        out += ready
    return out


def check_list(ds: Dataset, stage: str, sample: str | None = None
               ) -> tuple[list[Check], list[tuple[str, str]]]:
    """Checks of ``stage`` that apply on the branch, and (name, reason) of those that do not."""
    _, checks = load(ds)
    entities = parse_label(sample) if sample else {}
    out, skipped = [], []
    for check in (c for c in checks.values() if stage in c.stages):
        reason = not_applicable(ds, check, entities)
        if reason:
            skipped.append((check.name, reason))
        else:
            out.append(check)
    return out, skipped


# -- CI rendering --------------------------------------------------------------------------


def _job(prefix: str, name: str) -> str:
    return prefix + re.sub(r"[^A-Za-z0-9_.-]+", "-", name)


# Every job: optional site setup (e.g. installing faire on a stock image); the branch's latest
# head checked out, tracking origin (CI checks out the pipeline's commit, detached; DataLad
# resolves relative subdataset URLs against the branch's remote); origin and every URL of the
# server without the job token (the runner rewrites them to it), which can neither push nor
# read the project's other repositories. faire authenticates with FAIRE_GITLAB_TOKEN instead.
BEFORE_SCRIPT = [
    'sh -c "${FAIRE_SETUP:-true}"',
    # the branch's latest head: jobs of a wave push one after the other
    'git fetch -q origin "+refs/heads/$CI_COMMIT_REF_NAME:refs/remotes/origin/$CI_COMMIT_REF_NAME"',
    'git checkout -B "$CI_COMMIT_REF_NAME" "refs/remotes/origin/$CI_COMMIT_REF_NAME"',
    'git remote set-url origin "$CI_SERVER_URL/$CI_PROJECT_PATH.git"',
    # wherever the rule is (system, global, local or an included file): remove it there
    "git config --show-origin --name-only --get-regexp '^url\\..*\\.insteadof$' | "
    'while read -r where key; do git config --file "${where#file:}" --unset-all "$key"; '
    "done || true",  # get-regexp fails when nothing matches; CI shells use pipefail
]


@dataclass
class Pipeline:
    """What a CI pipeline does on one branch."""

    jobs: list[tuple[str, str]] = field(default_factory=list)  # (name, command), run first
    job_runners: dict[str, str] = field(default_factory=dict)  # job name -> runner tag
    git_runner: str | None = None  # tag of status, merge, completeness and other jobs
    tasks: list[Task] = field(default_factory=list)  # then tasks, followed by status
    checks: list[Check] = field(default_factory=list)  # only on a settled session branch
    stage: str = "collection"
    pending: tuple[str, ...] = ()  # streams a reviewer may declare absent
    downstream: tuple[str, ...] = ()  # repositories whose base is triggered
    merge: bool = False  # a manual `faire merge` once the blocking checks passed
    # a manual `faire merge --pilot` once the blocking checks but these passed
    pilot_gate_excludes: tuple[str, ...] | None = None
    skipped: tuple[tuple[str, str], ...] = ()  # checks that do not apply, with the reason
    # job name -> what it collects, patterns expanded for the session's sample
    artifacts: dict[str, Artifacts] = field(default_factory=dict)


def pipeline(ds: Dataset, branch: str, stage: str = "collection",
             downstream: tuple[str, ...] = (), sync: bool = False,
             superdataset: bool = False, previews: tuple[str, ...] = (),
             cache_runner: str | None = None, git_runner: str | None = None,
             data_runner: str | None = None) -> Pipeline:
    """The pipeline of ``branch``: only ``verify`` when ``FAIRE_VERIFY`` is set; ``update`` on
    ``base``; sync and downstream triggers on
    ``dev`` (pilots do not cascade); ``faire propose`` on ``pilot`` when the dataset has
    proposal entries; tasks then status, or the applicable checks, a manual merge (and use as
    pilot) and the ``previews`` triggers when nothing is due, on a session branch; release on the
    superdataset's ``rel/*`` and tagging on its ``main``, and on its ``dev`` the collection
    cache fill on ``cache_runner`` (a runner tag) when given; nothing elsewhere.

    faire's own jobs are tagged ``data_runner`` when they move or check annexed content and
    ``git_runner`` otherwise; jobs of rules, checks and proposals only by their entry."""
    from faire import lifecycle as L

    rendered = partial(Pipeline, git_runner=git_runner)

    def tagged(runner: str | None, *names: str) -> dict[str, str]:
        return {n: runner for n in names} if runner else {}

    if os.environ.get("FAIRE_VERIFY"):  # a schedule (or a manual run) checking storage
        return rendered(jobs=[("verify", "faire verify")],
                        job_runners=tagged(data_runner, "verify"), artifacts={
            "verify": Artifacts(("faire-verify.json",), "always")})
    if os.environ.get("FAIRE_CACHE") and branch == "dev":
        # a schedule refilling the collection cache; without a cache runner it does nothing
        # (the pipeline of a push to dev would sync, which no schedule asked for)
        if superdataset and cache_runner:
            return rendered(jobs=[("collection-cache", "faire cache")],
                            job_runners={"collection-cache": cache_runner})
        return rendered()
    if superdataset and branch.startswith("rel/"):
        return rendered(jobs=[("release", "faire release")],
                        job_runners=tagged(data_runner, "release"))
    if superdataset and branch == "main":
        return rendered(jobs=[("tag", "faire release --tag")],
                        job_runners=tagged(data_runner, "tag"))

    if branch == BASE:
        return rendered(jobs=[("update", "faire run --task update")],
                        job_runners=tagged(git_runner, "update"))
    if branch == "dev":
        jobs = [("sync-accepted", "faire sync --stage accepted")] if sync else []
        runners = tagged(data_runner, "sync-accepted") if sync else {}
        if superdataset and cache_runner:
            jobs.append(("collection-cache", "faire cache"))
            runners["collection-cache"] = cache_runner
        return rendered(jobs=jobs, job_runners=runners, downstream=downstream)
    if branch == "pilot":
        found = proposals(ds)
        runners = [e.runner for e in found.values() if e.runner]
        return rendered(jobs=[("propose", "faire propose")] if found else [],
                        job_runners={"propose": runners[0]} if runners else {})
    label = sample_of(branch)
    if label is None:
        return rendered()
    found = plan(ds, branch)
    entities = parse_label(label)
    if found:
        rules = load(ds)[0]
        return rendered(tasks=found, artifacts={
            _job("task-", t.id): _expanded(rules[t.rule].artifacts, entities)
            for t in found if rules[t.rule].artifacts.paths})
    checks, skipped = check_list(ds, stage, label)
    pending: tuple[str, ...] = ()
    gate: tuple[str, ...] | None = None
    if stage == "collection":
        checks = [Check(COMPLETENESS, True, ("collection",), ""), *checks]
        pending = tuple(s for s, v in L.compute(ds, label, branch).items() if v == L.PENDING)
        entries_ = proposals(ds)
        if entries_:
            # checks configured by pilots: advisory on a pilot session, which brings a new
            # protocol; outside the gate of using a regular session as pilot
            own = tuple(c.name for c in checks if configured(c, entries_))
            if branch.startswith("convert-pilot/"):
                checks = [replace(c, blocking=False) if c.name in own else c for c in checks]
            else:
                gate = own
    return rendered(checks=checks, stage=stage, pending=pending, merge=True,
                    downstream=previews, pilot_gate_excludes=gate, skipped=tuple(skipped),
                    artifacts={_job("check-", c.name): _expanded(c.artifacts, entities)
                               for c in checks if c.artifacts.paths})


def _expanded(a: Artifacts, entities: dict[str, str]) -> Artifacts:
    return Artifacts(tuple(expand(p, entities) for p in a.paths), a.when,
                     tuple(expand(p, entities) for p in a.reports))


def downstream_paths(project_path: str, own: str, targets: list[str]) -> tuple[str, ...]:
    """Platform paths of ``targets`` (logical paths) seen from the repository at
    ``project_path`` whose logical path is ``own``; assumes nested groups."""
    return tuple(posixpath.normpath(posixpath.join(project_path, posixpath.relpath(t, own)))
                 for t in targets)


def _job_env(remotes_: str | None, sbatch: str | None, timeout: str | None) -> dict[str, str]:
    """CI variables of a GitLab job: its remotes and the Slurm options read by the custom
    executor (``COMMAND_OPTIONS_SBATCH``, with ``-t`` from the timeout unless given, and
    ``JOB_TIME_SEC``, which the executor needs to reuse an allocation)."""
    env = {} if remotes_ is None else {remotes.ENABLE_ENV: remotes_}
    if sbatch:
        options = sbatch.strip()
        if timeout:
            minutes = timeout_minutes(timeout)
            if not re.search(r"(?:^|\s)(?:-t|--time)(?:[\s=]|\d|$)", options):
                options += f" -t {minutes}"
            env["JOB_TIME_SEC"] = str(minutes * 60)
        env["COMMAND_OPTIONS_SBATCH"] = options
    return env


def render_gitlab(p: Pipeline) -> str:
    """A GitLab child pipeline. Task pushes skip CI; ``status`` ends the wave and starts the
    next one when the branch moved. Checks and manual waiver jobs run on a settled branch."""
    jobs: dict[str, dict] = {
        "stages": ["jobs", "tasks", "status", "checks", "merge", "downstream"],
        # CI checks out a detached commit; faire reads the session from the branch
        "default": {"image": {"name": "$FAIRE_IMAGE", "entrypoint": [""]},
                    "before_script": BEFORE_SCRIPT},
    }
    for name, command in p.jobs:
        jobs[_job("", name)] = {"stage": "jobs", "script": [command]}
        if name in p.job_runners:
            jobs[_job("", name)]["tags"] = [p.job_runners[name]]
        a = p.artifacts.get(_job("", name))
        if a is not None:
            jobs[_job("", name)]["artifacts"] = {
                "paths": list(a.paths), "when": a.when, "access": "developer",
                "expire_in": os.environ.get("FAIRE_ARTIFACTS_EXPIRE", ARTIFACTS_EXPIRE)}
    for t in p.tasks:
        job: dict = {"stage": "tasks", "script": [f"faire run --task '{t.id}'"],
                     "needs": [_job("task-", a) for a in t.after]}
        if t.runner:
            job["tags"] = [t.runner]
        env = _job_env(t.remotes, t.sbatch, t.timeout)
        if env:
            job["variables"] = env
        if t.timeout:
            job["timeout"] = t.timeout
        jobs[_job("task-", t.id)] = job
    if p.tasks:
        jobs["status"] = {"stage": "status", "script": ["faire status --next-wave"],
                          "needs": [_job("task-", t.id) for t in p.tasks]}
    planned = {c.name for c in p.checks}
    for c in p.checks:
        # a check follows the checks it names: skipped when one of them fails
        job = {"stage": "checks", "script": [f"faire test --stage {p.stage} --check '{c.name}'"],
               "needs": [_job("check-", a) for a in c.after if a in planned],
               "allow_failure": not c.blocking}
        env = _job_env(c.remotes, c.sbatch, c.timeout)
        if env:
            job["variables"] = env
        if c.timeout:
            job["timeout"] = c.timeout
        if c.runner:
            job["tags"] = [c.runner]
        elif c.name == COMPLETENESS and p.git_runner:  # faire's own check: reads git only
            job["tags"] = [p.git_runner]
        jobs[_job("check-", c.name)] = job
    for stream in p.pending:
        jobs[_job("mark-missing-", stream)] = {
            "stage": "checks", "script": [f"faire mark '{stream}=missing'"], "needs": [],
            "when": "manual", "allow_failure": True,
        }
    if p.merge:  # runs only once every blocking check of this commit passed
        jobs["merge"] = {
            "stage": "merge", "script": ["faire merge"],
            "needs": [_job("check-", c.name) for c in p.checks if c.blocking],
            "when": "manual", "allow_failure": True,
        }
    if p.pilot_gate_excludes is not None:  # same condition, but configured checks
        jobs["use-as-pilot"] = {
            "stage": "merge", "script": ["faire merge --pilot"],
            "needs": [_job("check-", c.name) for c in p.checks
                      if c.blocking and c.name not in p.pilot_gate_excludes],
            "when": "manual", "allow_failure": True,
        }
    for path in p.downstream:
        jobs[_job("trigger-", path)] = {"stage": "downstream", "inherit": {"default": False},
                                        "trigger": {"project": path, "branch": BASE}}
    collected = [(_job("task-", t.id), "task", t.id) for t in p.tasks]
    collected += [(_job("check-", c.name), "check", c.name) for c in p.checks]
    for job_name, kind, ident in collected:
        a = p.artifacts.get(job_name)
        if a is None or job_name not in jobs:
            continue
        jobs[job_name]["artifacts"] = {
            "paths": list(a.paths), "when": a.when, "access": "developer",
            "expire_in": os.environ.get("FAIRE_ARTIFACTS_EXPIRE", ARTIFACTS_EXPIRE)}
        # runs whatever the outcome: annexed files get their content, reports are linked
        jobs[job_name]["after_script"] = [f"faire report --{kind} '{ident}'"]
    if len(jobs) == 2:
        jobs["nothing"] = {"stage": "jobs", "script": ["echo nothing to do"]}
    if p.git_runner:
        own = ["status", "merge", "use-as-pilot", "nothing"]
        own += [_job("mark-missing-", stream) for stream in p.pending]
        for name in own:
            if name in jobs:
                jobs[name]["tags"] = [p.git_runner]
    return yaml.safe_dump(jobs, sort_keys=False)


def render_github(p: Pipeline) -> str:
    """Inputs for a GitHub Actions workflow: plain jobs, one task matrix per dependency level,
    a check matrix, pending streams, the checks gating use as pilot (None: not offered) and
    downstream repositories."""
    return json.dumps({
        "jobs": [{"name": n, "run": c,
                  **({"runner": p.job_runners[n]} if n in p.job_runners else {}),
                  **({"artifacts": list(p.artifacts[_job("", n)].paths)}
                     if _job("", n) in p.artifacts else {})} for n, c in p.jobs],
        "levels": [{"include": [{"task": t.id, "runner": t.runner or "ubuntu-latest",
                                 **({"timeout_minutes": timeout_minutes(t.timeout)}
                                    if t.timeout else {})}
                                for t in level]} for level in levels(p.tasks)],
        "status": bool(p.tasks),
        "checks": {"include": [{"check": c.name, "blocking": c.blocking,
                                **({"after": list(c.after)} if c.after else {}),
                                **({"timeout_minutes": timeout_minutes(c.timeout)}
                                   if c.timeout else {})}
                               for c in p.checks]},
        "pending": list(p.pending),
        "merge": p.merge,
        "use_as_pilot": None if p.pilot_gate_excludes is None else [
            c.name for c in p.checks if c.blocking and c.name not in p.pilot_gate_excludes],
        "downstream": list(p.downstream),
    }, indent=1)


def as_json(tasks: list[Task]) -> str:
    return json.dumps([asdict(t) for t in tasks], indent=1)
