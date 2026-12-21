"""`faire sync`: fulfil a dataset's distributions bound to a lifecycle stage.

Works on a clone of one dataset (or of the superdataset, for each registered dataset), using
the ma-DMP for the distributions. Content goes first, then history, so a pushed commit never
references unavailable content; re-running transfers only what is missing.
"""

from __future__ import annotations

import json
import logging
import os
import re
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field

from datalad.api import Dataset
from datalad.runner.exception import CommandError

from faire import remotes
from faire.plan import STAGES, Plan
from faire.project import DATASET_ID, INSTANCE

logger = logging.getLogger("faire.distribution")


class SyncError(RuntimeError):
    pass


@dataclass(frozen=True)
class Target:
    title: str
    spec: remotes.RemoteSpec


def targets(plan: Plan, ds: Dataset, stage: str, only: str | None = None) -> list[Target]:
    ident, instance = ds.config.get(DATASET_ID), ds.config.get(INSTANCE)
    if ident not in plan.datasets:
        raise SyncError(f"{ds.path} realises no dataset of the plan ({ident!r})")
    dists = [d for d in plan.datasets[ident].distributions if stage in d.stages]
    specs = remotes.specs(dists, instance)
    out = [Target(d.title, s) for d, s in zip(dists, specs, strict=True)]
    if only is not None:
        out = [t for t in out if t.title == only]
        if not out:
            raise SyncError(f"{ident} has no {stage} distribution titled {only!r}")
    return out


def missing_credentials(ds: Dataset, target: Target, platform=None) -> str | None:
    """First absent environment variable the remote needs: to be created, or for every
    transfer when its credentials are not stored with it (S3)."""
    host = remotes.host_of(platform.url) if platform and hasattr(platform, "url") else None
    k = remotes.kind(target.spec.url, host)
    if k not in remotes.EVERY_TRANSFER and remotes.status(ds, target.spec) != "missing":
        return None
    if k == "s3":
        return remotes.s3_pair(target.title)[1]
    return next((v for v in remotes.CREDENTIALS.get(k, ()) if not os.environ.get(v)), None)


def _credentials(t: Target, platform=None):
    """The scope in which ``t``'s remote is transferred to: S3 gets its distribution's pair."""
    host = remotes.host_of(platform.url) if platform and hasattr(platform, "url") else None
    if remotes.kind(t.spec.url, host) == "s3":
        return remotes.s3_credentials(t.title)
    return nullcontext()


def sync(plan: Plan, ds: Dataset, stage: str, refs: list[str], only: str | None = None,
         platform=None) -> list[str]:
    """Push ``refs`` and wanted content to every distribution of ``stage``."""
    found = targets(plan, ds, stage, only)
    for t in found:  # fail before any transfer
        variable = missing_credentials(ds, t, platform)
        if variable:
            raise SyncError(f"distribution {t.title!r} needs {variable} for its remote")
    lines = []
    remotes.verify_all(ds)
    for t in found:
        spec = t.spec
        with _credentials(t, platform):
            hf = remotes.kind(spec.url) == "hf"
            if hf:
                remotes.authenticate(spec.url)
            state = remotes.status(ds, spec)
            if state != "ok":
                remotes.create(ds, spec, storage_only=stage != "release", platform=platform)
            target = remotes.content_target(ds, spec.name)
            if target in remotes.special_names(ds):
                remotes.verify(ds, target)
            copied = 0
            if ds.config.get(f"remote.{target}.annex-ignore") != "true":
                # from anywhere: a CI clone holds no content; copies go through it
                out = ds.repo.call_annex(["copy", "--auto", "--from-anywhere", "--to", target, "."])
                copied = sum(1 for line in out.splitlines()  # "(to x...)": a real transfer
                             if line.startswith("copy ") and "(to " in line)
            if ds.config.get(f"remote.{spec.name}.url"):  # a git remote, not storage only
                push_history(ds, spec.name, refs, remotes.replaceable(ds, spec.name, refs)
                             if hf else [])
                if hf:
                    remotes.push_mirrors(ds, spec.name, refs)
            mirror = ""
            try:  # a copy of the history in the RIA store; the platform remains the source
                name = remotes.history_mirror(ds, spec)
                if name:
                    push_history(ds, name, refs)
            except Exception as exc:
                logger.warning("history copy of %s not pushed: %s", spec.name, exc)
                mirror = " (history copy failed)"
            lines.append(f"{ds.config.get(DATASET_ID)}: {t.title} ({spec.name}): "
                         f"{copied} files sent{mirror}")
    return lines


def push_history(ds: Dataset, remote: str, refs: list[str],
                 options: list[str] | None = None) -> None:
    """Push ``refs`` and the git-annex branch, merging the remote's git-annex branch first
    (copying content into a git remote updates its location records)."""
    try:
        ds.repo.call_git(["fetch", "-q", remote,
                          f"+refs/heads/git-annex:refs/remotes/{remote}/git-annex"])
        ds.repo.call_annex(["merge"])
    except Exception as exc:
        logger.debug("cannot fetch the git-annex branch of %s: %s", remote, exc)
        pass  # new remote without a git-annex branch yet
    url = ds.config.get(f"remote.{remote}.url") or ""
    server = os.environ.get("CI_SERVER_URL")
    # a release repository on the CI's own GitLab must not run the dataset's pipeline
    skip = ["-o", "ci.skip"] if server and url.startswith(server) else []
    ds.repo.call_git(["push", "-q", "--no-verify", *skip, *(options or []), remote, *refs,
                      "git-annex"])


def release_refs(tag: str) -> list[str]:
    """Refs pushed to release remotes: the tag, and ``main`` at the tagged commit so that a
    plain clone of the release remote gets the latest release."""
    return [f"refs/tags/{tag}", f"refs/tags/{tag}^{{commit}}:refs/heads/main"]


# -- verification -------------------------------------------------------------------------

SHOWN = 10  # gap paths printed per remote; the report lists them all


@dataclass
class Verified:
    """What one distribution's remote lacks of the content it wants on the checked refs."""
    title: str
    remote: str
    state: str = "ok"  # ok, gaps, not created, history only, error
    checked: int = 0
    not_sent: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    error: str = ""

    def line(self) -> str:
        if self.state in ("not created", "history only", "error"):
            detail = f": {self.error}" if self.error else ""
            return f"{self.title} ({self.remote}): {self.state}{detail}"
        return (f"{self.title} ({self.remote}): {self.checked} checked, "
                f"{len(self.not_sent)} not sent, {len(self.missing)} missing")


@dataclass
class Verification:
    remotes: list[Verified]
    lacking_copies: list[str] | None = None  # None: numcopies not set
    numcopies: int | None = None

    @property
    def ok(self) -> bool:
        return (all(v.state in ("ok", "not created", "history only") for v in self.remotes)
                and not self.lacking_copies)

    def lines(self) -> list[str]:
        out = []
        for v in self.remotes:
            out.append(v.line())
            for label, paths in (("not sent", v.not_sent), ("missing", v.missing)):
                out += [f"  {label}: {p}" for p in paths[:SHOWN]]
                if len(paths) > SHOWN:
                    out.append(f"  ... and {len(paths) - SHOWN} more {label}")
        if self.lacking_copies is not None:
            out.append(f"numcopies {self.numcopies}: {len(self.lacking_copies)} files lacking "
                       "copies")
            out += [f"  lacking copies: {p}" for p in self.lacking_copies[:SHOWN]]
            if len(self.lacking_copies) > SHOWN:
                out.append(f"  ... and {len(self.lacking_copies) - SHOWN} more lacking copies")
        return out

    def as_dict(self) -> dict:
        return {"ok": self.ok, "numcopies": self.numcopies,
                "lacking_copies": self.lacking_copies,
                "remotes": [asdict(v) for v in self.remotes]}


def _records(ds: Dataset, args: list[str]) -> list[dict]:
    """JSON records of a git-annex command, also when it reports failures."""
    try:
        out = ds.repo.call_annex([*args, "--json", "--json-error-messages"])
    except CommandError as exc:
        logger.debug("git annex %s reports failures: %s", args[0], exc)
        out = exc.stdout or ""
        if not out.strip():
            raise
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def _files(ds: Dataset, refs: list[str], match: list[str]) -> dict[str, str]:
    """key -> first path, of the annexed files of ``refs`` matching ``match``."""
    found: dict[str, str] = {}
    for ref in refs:
        for r in _records(ds, ["find", f"--branch={ref}", *match]):
            found.setdefault(r["key"], r["file"])
    return found


def _numcopies(ds: Dataset, refs: list[str]) -> int | None:
    """The number of copies set by hand: globally, or in a ``.gitattributes`` of ``refs``."""
    out = ds.repo.call_annex(["numcopies"]).strip()
    if out.isdigit():
        return int(out)
    for ref in refs:
        try:
            hit = ds.repo.call_git(["grep", "-h", "annex.numcopies", ref, "--",
                                    ":(glob)**/.gitattributes"], read_only=True)
        except CommandError as exc:  # no match
            logger.debug("no annex.numcopies at %s: %s", ref, exc)
            continue
        found = re.search(r"annex\.numcopies=(\d+)", hit)
        if found:
            return int(found.group(1))
    return None


def _remote(ds: Dataset, t: Target) -> tuple[str, str]:
    """(content remote, state) of a distribution: a known special remote is enabled, an
    existing git repository added; nothing is created."""
    target = remotes.content_target(ds, t.spec.name)
    if target not in ds.repo.get_remotes():
        if target in remotes.special_names(ds):
            ds.repo.enable_remote(target)
        elif remotes.kind(t.spec.url) in ("plain", "existing"):  # a git repository: add it
            url = remotes.plain_target(t.spec.url)
            try:
                ds.repo.call_git(["ls-remote", "-q", url, "HEAD"], read_only=True)
            except CommandError as exc:
                logger.debug("%s is not reachable at %s: %s", target, url, exc)
                return target, "not created"
            ds.repo.add_remote(target, url)
        else:
            return target, "not created"
    if ds.config.get(f"remote.{target}.annex-ignore") == "true":
        return target, "history only"
    return target, "ok"


def verify(plan: Plan, ds: Dataset, refs: list[str], only: str | None = None,
           fast: bool = False, push: bool = True) -> Verification:
    """Check each distribution's remote holds what it wants of ``refs``: recorded there
    (location log) and, unless ``fast``, present when asked (``fsck --fast --from``, which
    downloads nothing and corrects the location log, pushed to origin unless not ``push``)."""
    found: dict[str, Target] = {}
    for stage in STAGES:
        try:
            for t in targets(plan, ds, stage, only):
                found.setdefault(t.spec.name, t)
        except SyncError as exc:  # no distribution titled ``only`` at this stage
            logger.debug("no target at stage %s: %s", stage, exc)
            continue
    if only is not None and not found:
        raise SyncError(f"{ds.config.get(DATASET_ID)} has no distribution titled {only!r}")
    remotes.verify_all(ds)
    results, probed = [], False
    for t in found.values():
        target, state = _remote(ds, t)
        v = Verified(t.title, target, state)
        results.append(v)
        if state != "ok":
            continue
        k = remotes.kind(t.spec.url)
        if k == "hf":
            remotes.authenticate(t.spec.url)
        if fast or k not in remotes.EVERY_TRANSFER:
            variable = None
        elif k == "s3":
            variable = remotes.s3_pair(t.title)[1]
        else:
            variable = next((e for e in remotes.CREDENTIALS[k] if not os.environ.get(e)), None)
        if variable:
            v.state, v.error = "error", f"needs {variable}"
            continue
        if target in remotes.special_names(ds):
            remotes.verify(ds, target)
        v.not_sent = sorted(_files(ds, refs, [f"--want-get-by={target}",
                                              "--not", f"--in={target}"]).values())
        held = _files(ds, refs, [f"--in={target}"])
        v.checked = len(held)
        if not fast and held:
            probed = True
            with _credentials(t):
                for ref in refs:
                    for r in _records(ds, ["fsck", "--fast", f"--from={target}",
                                           f"--in={target}", f"--branch={ref}"]):
                        if not r.get("success", True) and r.get("key") in held:
                            v.missing.append(held[r["key"]])
            v.missing = sorted(set(v.missing))
        if v.not_sent or v.missing:
            v.state = "gaps"
    result = Verification(results)
    result.numcopies = _numcopies(ds, refs)
    if result.numcopies is not None:
        result.lacking_copies = sorted(_files(ds, refs, ["--lackingcopies=1"]).values())
    if probed and push:
        skip = ["-o", "ci.skip"] if os.environ.get("GITLAB_CI") else []
        for attempt in range(3):  # another job may have pushed git-annex meanwhile
            ds.repo.call_git(["fetch", "-q", "origin",
                              "+refs/heads/git-annex:refs/remotes/origin/git-annex"])
            ds.repo.call_annex(["merge"])
            try:
                ds.repo.call_git(["push", "-q", "--no-verify", *skip, "origin", "git-annex"])
                break
            except CommandError as exc:
                logger.debug("push of the git-annex branch refused, attempt %d: %s",
                             attempt + 1, exc)
                if attempt == 2:
                    raise
    return result
