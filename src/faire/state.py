"""What a rule has already done on a branch, read from git history only.

A rule's run is a commit with ``faire-rule`` and ``faire-sample`` trailers (and DataLad's run
record). The commit's tree is the state right after the run, so comparing a rule's inputs at
HEAD with its inputs at its last record tells whether it is due again.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from datalad.api import Dataset
from datalad.runner.exception import CommandError

from faire import remotes
from faire.rules import Rule, expand, later

logger = logging.getLogger("faire.state")

TRAILER_RULE = "faire-rule"
TRAILER_SAMPLE = "faire-sample"
TRAILER_PILOT = "faire-pilot"
BASE = "base"  # source pointers and configuration; sessions start here
BRANCH_PREFIXES = {"convert/": "dev", "convert-pilot/": "pilot"}  # session prefix -> target


# -- samples and branches ------------------------------------------------------------------


def sample_of(branch: str) -> str | None:
    for prefix in BRANCH_PREFIXES:
        if branch.startswith(prefix):
            return branch[len(prefix):]
    return None


def base_of(branch: str) -> str:
    for prefix, base in BRANCH_PREFIXES.items():
        if branch.startswith(prefix):
            return base
    return "dev"


def branch_for(label: str, pilot: bool = False) -> str:
    return f"{'convert-pilot' if pilot else 'convert'}/{label}"


def parse_label(label: str) -> dict[str, str]:
    """``subject-01_session-a`` -> ``{"subject": "01", "session": "a"}``."""
    try:
        return dict(part.split("-", 1) for part in label.split("_"))
    except ValueError:
        raise ValueError(
            f"{label!r} is not a sample label (name-value pairs joined by _)"
        ) from None


# -- patterns ------------------------------------------------------------------------------


def match(pattern: str, path: str) -> bool:
    """Segment-wise glob: ``*`` stays within a segment, ``**`` spans segments. A pattern naming
    a directory matches the files under it; a trailing ``/`` is ignored."""
    return _match(pattern.rstrip("/").split("/"), path.split("/"))


def _match(p: list[str], s: list[str]) -> bool:
    if not p:
        return True
    if p[0] == "**":
        return any(_match(p[1:], s[i:]) for i in range(len(s) + 1))
    return bool(s) and fnmatchcase(s[0], p[0]) and _match(p[1:], s[1:])


def inside(pattern: str, sub: str) -> str | None:
    """Remainder of ``pattern`` inside subdataset path ``sub`` when it reaches into it."""
    p, s = pattern.rstrip("/").split("/"), sub.split("/")
    if len(p) <= len(s) or "**" in p[: len(s)]:
        return None
    if all(fnmatchcase(a, b) for a, b in zip(s, p[: len(s)], strict=True)):
        return "/".join(p[len(s):])
    return None


# -- git helpers ---------------------------------------------------------------------------


def git(ds: Dataset, *args: str) -> str:
    return ds.repo.call_git(list(args), read_only=True)


def tree(ds: Dataset, commit: str) -> dict[str, tuple[str, str]]:
    """path -> (object type, object id) of every blob and gitlink at ``commit``."""
    out = {}
    for line in git(ds, "ls-tree", "-r", "-z", "--full-tree", commit).split("\0"):
        if line:
            meta, path = line.split("\t", 1)
            _, kind, oid = meta.split()
            out[path] = (kind, oid)
    return out


def ref(ds: Dataset, name: str) -> str | None:
    for candidate in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
        try:
            return git(ds, "rev-parse", "--verify", "-q", candidate).strip()
        except CommandError as exc:
            logger.debug("%s does not exist: %s", candidate, exc)
            continue
    return None


def branch_base(ds: Dataset, branch: str, head: str = "HEAD") -> str | None:
    base = ref(ds, base_of(branch))
    if base is None:
        return None
    return git(ds, "merge-base", head, base).strip()


def trailers(message: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in message.splitlines():
        key, sep, value = line.partition(": ")
        if sep and key.startswith("faire-"):
            out.setdefault(key, []).append(value.strip())
    return out


def log(ds: Dataset, revs: str, *paths: str,
        merges: bool = False) -> list[tuple[str, dict[str, list[str]]]]:
    """(commit, faire trailers) newest first; merges excluded unless ``merges``."""
    args = ["log", "--format=%H%x1f%B%x1e", revs]
    if not merges:
        args.insert(1, "--no-merges")
    if paths:
        args += ["--", *paths]
    out = []
    for chunk in git(ds, *args).split("\x1e"):
        chunk = chunk.strip()
        if chunk:
            commit, _, message = chunk.partition("\x1f")
            out.append((commit, trailers(message)))
    return out


# -- state of a rule -----------------------------------------------------------------------


@dataclass
class RuleState:
    present: bool
    record: str | None
    changed: list[str]

    @property
    def due(self) -> bool:
        return self.present and (self.record is None or bool(self.changed))


def records(ds: Dataset, rule: str, label: str, base: str | None, head: str = "HEAD") -> list[str]:
    revs = f"{base}..{head}" if base else head
    # a rule committing by itself is recorded by DataLad as a merge commit: keep merges
    return [c for c, t in log(ds, revs, merges=True)
            if t.get(TRAILER_RULE) == [rule] and t.get(TRAILER_SAMPLE) == [label]]


def reach(patterns: list[str], sub: str) -> list[str]:
    """Remainders of ``patterns`` inside subdataset path ``sub``: ``**`` for a pattern naming
    it (or a directory above it), as a directory pattern matches the files under it."""
    out = []
    for p in patterns:
        rest = inside(p, sub)
        if rest is None and "**" not in p and match(p, sub):
            rest = "**"
        if rest is not None:
            out.append(rest)
    return out


def ensure_subdatasets(ds: Dataset, patterns: list[str], commit: str = "HEAD") -> None:
    """Install (without content) every subdataset the patterns reach, at any depth."""
    for path, (kind, oid) in tree(ds, commit).items():
        rests = reach(patterns, path) if kind == "commit" else []
        if not rests:
            continue
        installed = (Path(ds.path) / path / ".git").exists()
        if not installed:
            ds.get(path, get_data=False, result_renderer="disabled")
        sub = Dataset(Path(ds.path) / path)
        if not installed:
            remotes.enable_wanted(sub)  # the stores this job reaches, before it needs content
        if _subtree(sub, oid) is not None:
            ensure_subdatasets(sub, rests, oid)


def fingerprint(ds: Dataset, patterns: list[str], commit: str) -> dict[str, str]:
    """Blob ids of the files the patterns match at ``commit``, inside subdatasets too (at
    their recorded commits, at any depth), so moving a source pointer for other samples
    changes nothing."""
    return _fingerprint(ds, patterns, tree(ds, commit))


def _fingerprint(ds: Dataset, patterns: list[str],
                 entries: dict[str, tuple[str, str]]) -> dict[str, str]:
    out = {}
    for path, (kind, oid) in entries.items():
        if kind != "commit":
            if any(match(p, path) for p in patterns):
                out[path] = oid
            continue
        rests = reach(patterns, path)
        if not rests:
            continue
        sub = Dataset(Path(ds.path) / path)
        files = _subtree(sub, oid)
        if files is None:
            out[path] = oid  # not installed or commit unknown: fall back to the pointer
            continue
        for sub_path, sub_oid in _fingerprint(sub, rests, files).items():
            out[f"{path}/{sub_path}"] = sub_oid
    return out


def _subtree(sub: Dataset, commit: str) -> dict[str, tuple[str, str]] | None:
    if not (Path(sub.path) / ".git").exists():
        return None
    try:
        return tree(sub, commit)
    except CommandError as exc:
        logger.debug("cannot read the tree of %s, fetching origin: %s", commit, exc)
        try:
            sub.repo.call_git(["fetch", "-q", "origin"])
            return tree(sub, commit)
        except CommandError as exc:
            logger.debug("cannot read the tree of %s: %s", commit, exc)
            return None


def owner(entries: dict[str, tuple[str, str]], path: str) -> str:
    """``path`` itself, or the subdataset holding it."""
    for p, (kind, _) in entries.items():
        if kind == "commit" and path.startswith(p + "/"):
            return p
    return path


def present(ds: Dataset, patterns: list[str], commit: str = "HEAD") -> bool:
    """Every pattern matches a committed file, looking into subdatasets at their commit (at
    any depth)."""
    entries = tree(ds, commit)
    return all(_present(ds, p, entries) for p in patterns)


def _present(ds: Dataset, pattern: str, entries: dict[str, tuple[str, str]]) -> bool:
    for path, (kind, oid) in entries.items():
        if kind != "commit":
            if match(pattern, path):
                return True
            continue
        rests = reach([pattern], path)
        if rests:
            sub = Dataset(Path(ds.path) / path)
            files = _subtree(sub, oid)
            if files is not None and _present(sub, rests[0], files):
                return True
    return False


def rule_state(ds: Dataset, rules: dict[str, Rule], rule: Rule, label: str, branch: str,
               head: str = "HEAD") -> RuleState:
    entities = parse_label(label)
    patterns = [expand(p, entities) for p in rule.inputs]
    ensure_subdatasets(ds, patterns, head)
    is_present = present(ds, patterns, head)
    found = records(ds, rule.name, label, branch_base(ds, branch, head), head)
    if not found:
        return RuleState(is_present, None, [])
    record = found[0]
    now, then = fingerprint(ds, patterns, head), fingerprint(ds, patterns, record)
    differing = sorted(k for k in set(now) | set(then) if now.get(k) != then.get(k))
    after = later(rules, rule.name)
    changed = []
    entries = tree(ds, head)
    for path in differing:
        touching = log(ds, f"{record}..{head}", owner(entries, path))
        by_later = touching and all(t.get(TRAILER_RULE, [None])[0] in after for _, t in touching)
        if not by_later:
            changed.append(path)
    return RuleState(is_present, record, changed)
