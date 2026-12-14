"""Filling a local collection cache (see :mod:`faire.containers`) from a ma-DMP.

Every dataset's template is rendered at the version the ma-DMP pins; its collections and the
files its container entries use inside them (images, inputs without placeholders) are what
jobs need. Each collection is mirrored into the RIA store under its DataLad id, branches and
tags, and those files are added at each pinned revision. Nothing is removed from the store.
"""

from __future__ import annotations

import glob
import os
import re
import subprocess
import tempfile
from pathlib import Path

from datalad.api import clone

from faire import layout, templates
from faire.containers import (
    CACHE_ENV,
    ContainerError,
    collections,
    entries,
    resolve_commit,
    store_entry,
    store_path,
    values,
)
from faire.plan import Plan

SIBLING = "faire-cache"
STORAGE = f"{SIBLING}-storage"

# collection URL -> revision -> files (patterns relative to the collection)
Needs = dict[str, dict[str, set[str]]]


def needs(plan: Plan) -> Needs:
    """What the jobs of ``plan`` read from collections, from its templates as rendered."""
    out: Needs = {}
    with tempfile.TemporaryDirectory() as tmp:
        for i, unit in enumerate(layout.units(plan)):
            rendered = Path(tmp) / str(i)
            templates.render(unit.dataset.template, rendered, templates.context(unit))
            config_file = rendered / ".datalad" / "config"
            if not config_file.is_file():
                continue
            config = templates.read_config(config_file)
            used = [p for props in entries(config).values()
                    for key in ("image", "faire-input") for p in values(props.get(key))
                    if "{" not in p]
            for col in collections(config):
                prefix = col.path.rstrip("/") + "/"
                files = out.setdefault(col.url, {}).setdefault(col.revision, set())
                files.update(p[len(prefix):] for p in used if p.startswith(prefix))
    return out


def fill(plan: Plan, url: str | None = None) -> list[str]:
    """Bring the store at ``url`` (default: ``FAIRE_COLLECTION_CACHE``) up to ``plan``;
    return one line per collection revision."""
    url = url or os.environ.get(CACHE_ENV)
    if not url:
        raise ContainerError(f"{CACHE_ENV} is not set")
    store_path(url)  # a local RIA store
    lines = []
    for col_url, revisions in sorted(needs(plan).items()):
        with tempfile.TemporaryDirectory() as tmp:
            lines += _fill_one(col_url, revisions, url, Path(tmp) / "c")
    return lines


def _verify(repo, url: str) -> None:
    """Tell git-annex the storage remote, recorded in the store's git-annex branch, is safe:
    only once it is seen to point to the store this runner mounts."""
    out = repo.call_annex(["verifyremote", STORAGE])
    match = re.search(r"--safe (\S+)", out)
    if match is None:
        return  # already verified
    if f"url={url}" not in out.split():
        raise ContainerError(f"{STORAGE} of {repo.path} does not point to {url}:\n{out}")
    repo.call_annex(["verifyremote", STORAGE, "--safe", match.group(1)])


def _trust_collection_remotes(repo) -> None:
    """Confirm as safe the special remotes the collection declares (e.g. ``ach-public``).

    Recent git-annex refuses to send content anywhere while an autoenabled special remote is
    unverified. Collections are trusted and hold public content only (private data lives in
    other repositories), and faire pushes with explicit ``copy --to``, never ``sync --content``,
    so this runner's store cannot be used to exfiltrate. Future work: pin the expected
    configuration of each remote in the ma-DMP and compare, as for ``STORAGE``.
    """
    enabled = set(repo.get_remotes())
    for remote in repo.get_special_remotes().values():
        name = remote.get("name")
        if name in enabled and name != STORAGE:
            found = re.search(r"--safe (\S+)", repo.call_annex(["verifyremote", name]))
            if found:
                repo.call_annex(["verifyremote", name, "--safe", found.group(1)])


def _has_annex_branch(entry: Path) -> bool:
    return subprocess.run(["git", "-C", str(entry), "rev-parse", "-q", "--verify",
                           "refs/heads/git-annex"], capture_output=True).returncode == 0


def _fill_one(col_url: str, revisions: dict[str, set[str]], url: str, path: Path) -> list[str]:
    work = clone(source=col_url, path=str(path), result_renderer="disabled")
    if not work.id:
        raise ContainerError(f"collection {col_url} is not a DataLad dataset")
    repo = work.repo
    _trust_collection_remotes(repo)
    entry = store_entry(store_path(url), work.id)
    # filled before, by this study or another: reuse its storage remote. An entry without a
    # git-annex branch is what a fill that stopped early leaves (that branch is pushed last).
    if entry.is_dir() and _has_annex_branch(entry):
        repo.call_git(["remote", "add", SIBLING, str(entry)])
        repo.call_git(["fetch", "-q", SIBLING, f"+git-annex:refs/remotes/{SIBLING}/git-annex"])
        repo.call_annex(["merge"])
        repo.enable_remote(STORAGE)
        _verify(repo, url)
    else:
        work.create_sibling_ria(url, name=SIBLING, new_store_ok=True,
                                existing="reconfigure" if entry.is_dir() else "error",
                                result_renderer="disabled")
    # every branch and tag of the collection; never forced, so the store keeps its history.
    # The git-annex branch is pushed last, merged with the store's.
    prefix = "refs/remotes/origin/"
    branches = [r[len(prefix):] for r in repo.call_git(
        ["for-each-ref", "--format=%(refname)", prefix]).split()
        if r[len(prefix):] not in ("HEAD", "git-annex")]
    # --no-verify: git-annex refuses pushes from clones with unverified special remotes
    refspecs = [f"{prefix}{b}:refs/heads/{b}" for b in branches] + ["refs/tags/*:refs/tags/*"]
    repo.call_git(["push", "-q", "--no-verify", SIBLING, *refspecs])
    lines = []
    for revision, patterns in sorted(revisions.items()):
        repo.call_git(["checkout", "-q", "--detach", resolve_commit(repo, revision)])
        files = sorted({str(Path(m).relative_to(path)) for p in patterns
                        for m in glob.glob(str(path / p), recursive=True)
                        if os.path.islink(m)})  # annexed files
        found = repo.call_annex(["find", "--print0", "--not", f"--in={STORAGE}"],
                                files=files) if files else ""
        missing = [f for f in found.split("\0") if f]
        if missing:
            work.get(missing, result_renderer="disabled")
            repo.call_annex(["copy", f"--to={STORAGE}"], files=missing)
        lines.append(f"{col_url} {revision}: {len(missing)} of {len(files)} files added")
    repo.call_git(["push", "-q", "--no-verify", SIBLING, "git-annex"])
    return lines
