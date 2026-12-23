"""Session lifecycle: the ``update`` task on ``base``, status of each source stream and
reviewer waivers.

The status table is a TSV with one row per sample and one column per source of the dataset.
Its location comes from the dataset's configuration (defaults are BIDS-like)::

    faire.status-file    = sub-{subject}/sub-{subject}_sessions.tsv
    faire.status-key     = session_id
    faire.status-value   = ses-{session}
    faire.status-sidecar = sessions.json
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from datalad.api import Dataset
from datalad.runner.exception import CommandError

from faire.branches import bump_source, checkout_sources
from faire.merging import drivers
from faire.project import DMP_COPY
from faire.rules import expand, load, proposals
from faire.state import (
    BASE,
    TRAILER_PILOT,
    TRAILER_SAMPLE,
    base_of,
    branch_base,
    branch_for,
    git,
    log,
    parse_label,
    records,
    sample_of,
    tree,
)
from faire.tasks import _status, active_branch, command, publish

logger = logging.getLogger("faire.lifecycle")

PRESENT, PENDING, PARTIAL, MISSING = "present", "pending", "partial", "missing"
WAIVED = (PARTIAL, MISSING)
LEVELS = {
    PRESENT: "converted",
    PENDING: "expected, not yet converted",
    PARTIAL: "converted in part; a reviewer declared the rest absent",
    MISSING: "declared absent by a reviewer",
}
DEFAULTS = {
    "faire.status-file": "sub-{subject}/sub-{subject}_sessions.tsv",
    "faire.status-key": "session_id",
    "faire.status-value": "ses-{session}",
    "faire.status-sidecar": "sessions.json",
}
TRAILER_STATUS = "faire-status"
TARGETS = ("dev", "pilot")
UPDATE_RETRIES = 5


class LifecycleError(RuntimeError):
    pass


# -- sources -------------------------------------------------------------------------------


def sources(ds: Dataset, commit: str = "HEAD") -> dict[str, list[str]]:
    """Source id -> subdataset paths (one per instance for a stream)."""
    out: dict[str, list[str]] = {}
    for path, (kind, _) in tree(ds, commit).items():
        parts = path.split("/")
        if kind == "commit" and parts[0] == "sourcedata" and len(parts) >= 2:
            out.setdefault(parts[1], []).append(path)
    return out


def primary_sources(ds: Dataset) -> set[str]:
    rules, _ = load(ds)
    return {s for r in rules.values() if r.primary for s in r.sources}


# -- session sets --------------------------------------------------------------------------


def session_sets(ds: Dataset) -> list[frozenset[str]]:
    """Valid sets of this dataset's source streams in one session, from the plan's ma-DMP copy;
    one set of every source when the plan declares none."""
    available = set(sources(ds))
    file = Path(ds.path) / DMP_COPY
    declared = []
    if file.is_file():
        declared = json.loads(file.read_text())["dmp"]["faire"].get("session_sets", [])
    sets = {frozenset(s) & available for s in declared} - {frozenset()}
    return sorted(sets, key=sorted) or [frozenset(available)]


def indexed(ds: Dataset, label: str) -> set[str]:
    """Streams with an item indexed for the sample, as of the sources recorded at HEAD."""
    return {stream for stream, paths in sources(ds).items()
            if any(label in upstream_samples(ds, p, "HEAD") for p in paths)}


def session_streams(ds: Dataset, label: str) -> tuple[frozenset[str] | None, set[str]]:
    """The streams expected in the session and the streams it has so far (indexed or marked).
    They are the set equal to the latter, else the only set containing it; ``None`` when no
    set or several sets contain it."""
    row = current(ds, label)
    have = indexed(ds, label) | {s for s, v in row.items() if v in WAIVED}
    sets = session_sets(ds)
    exact = [s for s in sets if s == have]
    candidates = exact or [s for s in sets if have <= s]
    return (candidates[0] if len(candidates) == 1 else None), have


# -- status table --------------------------------------------------------------------------


@dataclass
class Table:
    path: str
    sidecar: str
    key: str
    value: str


def table_spec(ds: Dataset, label: str) -> Table:
    entities = parse_label(label)
    get = {k: ds.config.get(k) or v for k, v in DEFAULTS.items()}
    spec = Table(expand(get["faire.status-file"], entities), get["faire.status-sidecar"],
                 get["faire.status-key"], expand(get["faire.status-value"], entities))
    if "{" in spec.path + spec.value:
        raise LifecycleError(f"configure faire.status-file and faire.status-value for the "
                             f"entities of {label!r}")
    return spec


def read_rows(ds: Dataset, path: str, commit: str | None = None) -> list[dict[str, str]]:
    if commit:
        try:
            text = git(ds, "show", f"{commit}:{path}")
        except Exception as exc:
            logger.debug("cannot read %s at %s: %s", path, commit, exc)
            return []
    else:
        file = Path(ds.path) / path
        if not file.exists():
            return []
        text = file.read_text()
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def write_rows(ds: Dataset, path: str, rows: list[dict[str, str]], key: str) -> None:
    columns = [key] + sorted({c for r in rows for c in r} - {key})
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, delimiter="\t", lineterminator="\n", restval="n/a")
    writer.writeheader()
    for row in sorted(rows, key=lambda r: r[key]):
        writer.writerow(row)
    file = Path(ds.path) / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(out.getvalue())


def produced(ds: Dataset, stream: str, label: str, branch: str) -> bool:
    """A rule consuming ``stream`` committed output for the sample on the branch."""
    rules, _ = load(ds)
    base = branch_base(ds, branch)
    for rule in rules.values():
        if stream in rule.sources:
            for commit in records(ds, rule.name, label, base):
                if git(ds, "diff-tree", "--no-commit-id", "-r", "-m", "--first-parent",
                       commit).strip():
                    return True
    return False


def current(ds: Dataset, label: str) -> dict[str, str]:
    """The sample's row as committed, without the key column."""
    spec = table_spec(ds, label)
    for row in read_rows(ds, spec.path, "HEAD"):
        if row.get(spec.key) == spec.value:
            return {k: v for k, v in row.items() if k != spec.key}
    return {}


def compute(ds: Dataset, label: str, branch: str) -> dict[str, str]:
    """Status of every stream of the sample's session."""
    row = current(ds, label)
    chosen, have = session_streams(ds, label)
    out = {}
    for stream in sorted(chosen or have):
        made = produced(ds, stream, label, branch)
        recorded = row.get(stream)
        if recorded == PARTIAL or (recorded == MISSING and not made):
            out[stream] = recorded
        else:
            out[stream] = PRESENT if made else PENDING
    return out


def write_status(ds: Dataset, label: str, values: dict[str, str]) -> list[str]:
    """Write the sample's row and the sidecar; return the paths written."""
    spec = table_spec(ds, label)
    for path in (spec.path, spec.sidecar):  # annexed by the template: get, then replace
        if (Path(ds.path) / path).is_symlink():
            ds.get(path, result_renderer="disabled")
            text = (Path(ds.path) / path).read_bytes()
            (Path(ds.path) / path).unlink()
            (Path(ds.path) / path).write_bytes(text)
    rows = [r for r in read_rows(ds, spec.path) if r.get(spec.key) != spec.value]
    previous = current(ds, label)
    rows.append({spec.key: spec.value, **previous, **values})
    write_rows(ds, spec.path, rows, spec.key)
    sidecar = Path(ds.path) / spec.sidecar
    meta = json.loads(sidecar.read_text()) if sidecar.exists() else {}
    for stream in values:
        meta[stream] = {"Description": f"Conversion status of the {stream} stream",
                        "Levels": LEVELS}
    sidecar.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    return [spec.path, spec.sidecar]


def record_status(ds: Dataset, push: bool = True) -> bool:
    """Update the status of the branch's sample as a recorded, re-executable step; its push
    ends a wave and starts the next pipeline."""
    branch = active_branch(ds)
    label = sample_of(branch)
    if label is None:
        raise LifecycleError(f"{branch!r} is not a session branch")
    spec = table_spec(ds, label)
    before = ds.repo.get_hexsha()
    ds.run("faire status --write", outputs=[spec.path, spec.sidecar], explicit=True,
           message=f"faire: status {label}\n\n{TRAILER_STATUS}: {label}",
           result_renderer="disabled")
    changed = ds.repo.get_hexsha() != before
    if changed and push:
        publish(ds, branch, ci=True)
    return changed


def mark(ds: Dataset, stream: str, by: str, push: bool = True) -> str:
    """A reviewer declares ``stream`` absent for the branch's sample: partial or missing."""
    branch = active_branch(ds)
    label = sample_of(branch)
    if label is None:
        raise LifecycleError(f"{branch!r} is not a session branch")
    if stream not in sources(ds):
        raise LifecycleError(f"{stream!r} is not a source of this dataset")
    have = session_streams(ds, label)[1]
    if not any(have | {stream} <= s for s in session_sets(ds)):
        raise LifecycleError(f"no session set holds {sorted(have | {stream})}")
    value = PARTIAL if produced(ds, stream, label, branch) else MISSING
    paths = write_status(ds, label, {**compute(ds, label, branch), stream: value})
    ds.save(path=paths, message=(f"faire: {stream} {value} for {label}\n\n"
                                 f"faire-marked: {stream}={value}\nfaire-marked-by: {by}"),
            result_renderer="disabled")
    if push:
        publish(ds, branch, ci=True)  # the pipeline of the new head runs the checks
    return value


def waived_patterns(ds: Dataset, label: str) -> tuple[str, ...]:
    """Output patterns of rules consuming streams declared missing or partial."""
    row = current(ds, label)
    waived = {s for s, v in row.items() if v in WAIVED}
    rules, _ = load(ds)
    entities = parse_label(label)
    return tuple(sorted({expand(o, entities) for r in rules.values()
                         if waived & set(r.sources) for o in r.outputs}))


def completeness(ds: Dataset, label: str) -> tuple[bool, str]:
    """Built-in blocking check: the streams of the session equal a session set, none pending."""
    row = current(ds, label)
    chosen, have = session_streams(ds, label)
    if chosen is None:
        sets = [s for s in session_sets(ds) if have <= s]
        if not sets:
            return False, f"no session set holds {', '.join(sorted(have))}"
        lack = "; ".join(f"[{', '.join(sorted(s))}] lacks {', '.join(sorted(s - have))}"
                         for s in sets)
        return False, f"session streams {', '.join(sorted(have))} match no set: {lack}"
    expected = sorted(chosen)
    pending = [s for s in expected if row.get(s, PENDING) == PENDING]
    waived = [f"{s} ({row[s]})" for s in expected if row.get(s) in WAIVED]
    lines = []
    if pending:
        lines.append("pending: " + ", ".join(pending))
    if waived:
        lines.append("declared absent: " + ", ".join(waived))
    waiting = awaiting(ds) if is_preview(ds) else []
    if waiting:
        lines.append("awaiting merge of " + ", ".join(waiting))
    return not pending and not waiting, "\n".join(lines)


def awaiting(ds: Dataset) -> list[str]:
    """Sources of the preview session whose pointer is not yet in their target branch."""
    branch = active_branch(ds)
    recorded = tree(ds, "HEAD")
    out = []
    for source, paths in sorted(sources(ds).items()):
        for path in paths:
            _source(ds, path, fetch=True)
            if not accepted(ds, path, recorded[path][1], branch):
                out.append(source)
                break
    return out


# -- sessions from upstream ----------------------------------------------------------------


def _fetch(ds: Dataset) -> None:
    ds.repo.call_git(["fetch", "-q", "origin"])


def _fetch_sources(ds: Dataset, ref: str) -> None:
    """Make the commits that ``HEAD`` and ``ref`` record for a subdataset available locally.

    git merges a subdataset pointer only when it can read both commits and one descends from
    the other; it conflicts when the subdataset is not installed or lacks a commit."""
    ours, theirs = tree(ds, "HEAD"), tree(ds, ref)
    for path, (kind, oid) in theirs.items():
        mine = ours.get(path, (None, None))[1]
        if kind != "commit" or mine in (None, oid):
            continue
        sub = ds.pathobj / path
        if not (sub / ".git").exists():
            ds.get(path, get_data=False, result_renderer="disabled")
        repo = Dataset(sub).repo
        for commit in (mine, oid):
            try:
                repo.call_git(["cat-file", "-e", f"{commit}^{{commit}}"])
            except CommandError as exc:
                logger.debug("%s not found, fetching origin: %s", commit, exc)
                repo.call_git(["fetch", "-q", "origin"])


def _diverged_sources(ds: Dataset) -> str:
    """The subdatasets of a conflicted merge whose two commits do not descend from one
    another, with those commits."""
    out = []
    for path in git(ds, "diff", "--name-only", "--diff-filter=U").split():
        stages = {line.split()[2]: line.split()[1] for line in
                  git(ds, "ls-files", "-u", "--", path).splitlines() if line.startswith("160000")}
        if "2" in stages and "3" in stages:
            out.append(f"{path} ({stages['2'][:8]} and {stages['3'][:8]})")
    return ", ".join(out)


def _remote_branches(ds: Dataset) -> set[str]:
    out = git(ds, "for-each-ref", "--format=%(refname:strip=3)", "refs/remotes/origin/")
    return set(out.split())


def upstream_samples(ds: Dataset, path: str, commit: str) -> dict[str, bool]:
    """Samples of the source at ``path`` as recorded at ``commit`` -> whether it is a pilot."""
    oid = tree(ds, commit).get(path, ("", ""))[1]
    sub = ds.pathobj / path
    if not oid:
        return {}
    if not (sub / ".git").exists():
        ds.get(path, get_data=False, result_renderer="disabled")
    source = Dataset(sub)
    try:
        git(source, "cat-file", "-e", oid)
    except Exception as exc:
        logger.debug("%s not found in %s, fetching: %s", oid, sub, exc)
        _fetch(source)
    out: dict[str, bool] = {}
    for _, trailers in log(source, oid):
        if "faire-entities" in trailers:
            pairs = [p.split("=", 1) for p in trailers["faire-entities"][0].split(",")]
            label = "_".join(f"{k}-{v}" for k, v in pairs)
            out[label] = out.get(label, False) or TRAILER_PILOT in trailers
        for label in trailers.get(TRAILER_SAMPLE, []):
            out.setdefault(label, False)
    return out


def processed(ds: Dataset, target: str) -> set[str]:
    """Samples whose primary rules have run records on ``target`` (on origin)."""
    if target not in _remote_branches(ds):
        return set()
    rules, _ = load(ds)
    primary = {r.name for r in rules.values() if r.primary}
    out = set()
    for _, t in log(ds, f"refs/remotes/origin/{target}"):
        if t.get("faire-rule", [None])[0] in primary:
            out.update(t.get(TRAILER_SAMPLE, []))
    return out


def open_sessions(ds: Dataset) -> list[str]:
    """The dataset's session branches on origin."""
    return sorted(b for b in _remote_branches(ds) if sample_of(b) is not None)


def _push(ds: Dataset, branch: str, ci: bool) -> None:
    options = [] if ci or not os.environ.get("GITLAB_CI") else ["-o", "ci.skip"]
    ds.repo.call_git(["push", "-q", "--no-verify", *options, "origin",
                      f"HEAD:refs/heads/{branch}"])


def _update_base(ds: Dataset, adopt: frozenset[str] = frozenset()) -> list[str]:
    """Point every source at its ``dev`` head on ``base``; recompute when another update
    pushed first, so the pointer history stays linear. A source in ``adopt`` whose origin
    holds another dataset than the registered one is registered anew."""
    for attempt in range(UPDATE_RETRIES):
        _fetch(ds)
        ds.repo.call_git(["checkout", "-q", "-B", BASE, f"refs/remotes/origin/{BASE}"])
        checkout_sources(ds, missing_ok=True)  # a pointer to a commit origin lost is replaced
        paths = [p for ps in sources(ds).values() for p in ps]
        moved = [p for p in paths if bump_source(ds, p, "dev", save=False, adopt=p in adopt)]
        if not moved:
            return []
        ds.save(path=[*moved, ".gitmodules"], message="faire: update sources\n\n"
                + "\n".join(moved), result_renderer="disabled")
        try:
            _push(ds, BASE, ci=False)
            return [f"updated {p} on {BASE}" for p in moved]
        except CommandError as exc:
            logger.debug("push of %s refused, attempt %d: %s", BASE, attempt + 1, exc)
            if attempt == UPDATE_RETRIES - 1:
                raise
    return []


def _merge_base_into(ds: Dataset, branch: str, ci: bool, resolve=None) -> bool:
    """Merge ``base`` into ``branch`` on origin; False when it already contains it.

    ``resolve(path)`` gives the commit a conflicting source pointer takes (preview sessions);
    any other conflict fails."""
    head = f"refs/remotes/origin/{branch}"
    try:
        git(ds, "merge-base", "--is-ancestor", BASE, head)
        return False
    except CommandError as exc:
        logger.debug("%s does not contain %s: %s", head, BASE, exc)
        pass
    ds.repo.call_git(["checkout", "-q", "-B", branch, head])
    _fetch_sources(ds, BASE)
    try:
        with drivers(ds, keep="ours"):
            ds.repo.call_git(["merge", "-q", "--no-edit", "-m",
                              f"faire: merge {BASE} into {branch}", BASE])
    except CommandError as exc:
        logger.debug("merging %s into %s stopped: %s", BASE, branch, exc)
        conflicted = git(ds, "diff", "--name-only", "--diff-filter=U").split()
        fixes = {p: resolve(p) for p in conflicted} if resolve else {}
        if not conflicted or not all(fixes.values()):
            ds.repo.call_git(["merge", "--abort"])
            if not conflicted:
                detail = (exc.stderr or exc.stdout or str(exc)).strip()
                raise LifecycleError(f"merging {BASE} into {branch} failed: {detail}") from exc
            unresolved = ", ".join(p for p in conflicted if not fixes.get(p))
            raise LifecycleError(
                f"merging {BASE} into {branch} conflicts on {unresolved}: merge {BASE} into "
                f"{branch} by hand, resolve and push, then run update again") from exc
        for path, commit in fixes.items():
            ds.repo.call_git(["update-index", "--cacheinfo", f"160000,{commit},{path}"])
        ds.repo.call_git(["commit", "-q", "--no-edit"])
    _push(ds, branch, ci)
    return True


# -- preview sessions ----------------------------------------------------------------------


def is_preview(ds: Dataset) -> bool:
    """The plan marks this dataset as following its sources' open sessions."""
    from faire.project import dataset_plan

    _, unit = dataset_plan(ds)
    return bool(unit and unit.dataset.preview)


def _source(ds: Dataset, path: str, fetch: bool = False) -> Dataset:
    sub = ds.pathobj / path
    if not (sub / ".git").exists():
        ds.get(path, get_data=False, result_renderer="disabled")
    source = Dataset(sub)
    if fetch:  # pruned: a deleted session branch must not look open
        source.repo.call_git(["fetch", "-q", "--prune", "origin"])
    return source


def source_sessions(ds: Dataset) -> dict[str, dict[str, str]]:
    """Open session branches of the sources -> {source path: head}."""
    out: dict[str, dict[str, str]] = {}
    for paths in sources(ds, BASE).values():
        for path in paths:
            source = _source(ds, path, fetch=True)
            for branch in _remote_branches(source):
                if sample_of(branch) is not None:
                    out.setdefault(branch, {})[path] = git(
                        source, "rev-parse", f"refs/remotes/origin/{branch}").strip()
    return out


def accepted(ds: Dataset, path: str, commit: str, branch: str) -> bool:
    """``commit`` of the source at ``path`` is in the source's target of ``branch``."""
    try:
        git(_source(ds, path), "merge-base", "--is-ancestor", commit,
            f"refs/remotes/origin/{base_of(branch)}")
        return True
    except CommandError as exc:
        logger.debug("%s is not merged into the base of %s: %s", commit, branch, exc)
        return False


def _source_paths(ds: Dataset) -> list[str]:
    return [p for ps in sources(ds, BASE).values() for p in ps]


def _wanted(ds: Dataset, branch: str, upstream: dict[str, dict[str, str]]) -> dict[str, str]:
    """Pointers of a preview session: the source's session head while it is open, else the
    pointer ``base`` records (the source's ``dev``)."""
    on_base = tree(ds, BASE)
    return {p: upstream.get(branch, {}).get(p) or on_base[p][1] for p in _source_paths(ds)}


def _abandoned(ds: Dataset, branch: str, upstream: dict[str, dict[str, str]]) -> bool:
    """No source session is open for ``branch`` and a pointer is on a source commit its target
    never received."""
    if branch in upstream:
        return False
    on_base, recorded = tree(ds, BASE), tree(ds, f"refs/remotes/origin/{branch}")
    return any(recorded.get(p, ("", ""))[1] not in ("", on_base[p][1])
               and not accepted(ds, p, recorded[p][1], branch) for p in _source_paths(ds))


def _close(ds: Dataset, branch: str, platform, repository) -> None:
    if platform:
        for pr in platform.open_pull_requests(repository):
            if pr.source == branch:
                platform.close_pull_request(repository, pr.number)
        platform.delete_branch(repository, branch)
    else:
        ds.repo.call_git(["push", "-q", "--no-verify", "origin", f":refs/heads/{branch}"])


def _point(ds: Dataset, branch: str, pointers: dict[str, str]) -> bool:
    """Commit ``pointers`` on ``branch`` (checked out) when they differ; True when committed."""
    recorded = tree(ds, "HEAD")
    moved = {p: c for p, c in pointers.items() if recorded.get(p, ("", ""))[1] != c}
    if not moved:
        return False
    for path, commit in moved.items():
        ds.repo.call_git(["update-index", "--cacheinfo", f"160000,{commit},{path}"])
    ds.repo.call_git(["commit", "-q", "-m", "faire: preview sources\n\n"
                      + "\n".join(f"{p}: {c}" for p, c in sorted(moved.items()))])
    return True


def update(ds: Dataset, platform=None, repository=None,
           adopt: tuple[str, ...] = ()) -> list[str]:
    """The ``update`` task on ``base``: sources to their ``dev`` heads, ``base`` merged into
    ``dev``, ``pilot`` and every open session, and sessions opened for new samples. A preview
    dataset also follows its sources' open sessions: it opens one for each, points it at the
    source session's head, and closes it when the source session was abandoned.

    A source whose origin was recreated (another DataLad id than the registered one) stops
    the update, unless its path is in ``adopt``: ``base`` then registers the new dataset and
    points at its ``dev``. Branches that did not move that pointer take it with the merge."""
    unknown = sorted(set(adopt) - set(_source_paths(ds)))
    if unknown:
        raise LifecycleError(f"not sources of this dataset: {', '.join(unknown)}")
    original = ds.repo.get_active_branch()
    lines = _update_base(ds, frozenset(adopt))
    for target in TARGETS:
        if target in _remote_branches(ds) and _merge_base_into(ds, target, ci=False):
            lines.append(f"merged {BASE} into {target}")
    sessions = set(open_sessions(ds))
    preview = is_preview(ds)
    upstream = source_sessions(ds) if preview else {}
    for branch in sorted(sessions):
        if preview and _abandoned(ds, branch, upstream):
            _close(ds, branch, platform, repository)
            sessions.discard(branch)
            lines.append(f"closed {branch}: its source session was closed unmerged")
    for branch in sorted(sessions):
        wanted = _wanted(ds, branch, upstream) if preview else {}
        if _merge_base_into(ds, branch, ci=True, resolve=wanted.get):
            lines.append(f"merged {BASE} into {branch}")
        if preview:
            # the push of the base merge moved the remote-tracking ref too
            ds.repo.call_git(["checkout", "-q", "-B", branch, f"refs/remotes/origin/{branch}"])
            if _point(ds, branch, wanted):
                _push(ds, branch, ci=True)
                lines.append(f"pointed {branch} at its sources' session")
    srcs = sources(ds, BASE)
    samples: dict[str, bool] = {}
    for stream in sorted(primary_sources(ds) & set(srcs)):
        for path in srcs[stream]:
            for label, pilot in upstream_samples(ds, path, BASE).items():
                samples[label] = samples.get(label, False) or pilot
    done = {target: processed(ds, target) for target in TARGETS}
    for branch in sorted(set(upstream) - sessions):
        label = sample_of(branch)
        if label in done[base_of(branch)]:
            continue
        ds.repo.call_git(["checkout", "-q", "-B", branch, BASE])
        _point(ds, branch, _wanted(ds, branch, upstream))
        _push(ds, branch, ci=True)
        if platform:
            platform.ensure_pull_request(repository, branch, base_of(branch), f"Session {label}",
                                         f"Preview of {label}, under review in its source.",
                                         draft=True)
        sessions.add(branch)
        lines.append(f"opened {branch} (preview)")
    for label, pilot in sorted(samples.items()):
        branch = branch_for(label, pilot)
        target = "pilot" if pilot else "dev"
        if branch in sessions or label in done[target]:
            continue
        ds.repo.call_git(["checkout", "-q", "-B", branch, BASE])
        _push(ds, branch, ci=True)
        if platform:
            platform.ensure_pull_request(repository, branch, target, f"Session {label}",
                                         f"Conversion of {label}.", draft=True)
        lines.append(f"opened {branch}")
    ds.repo.call_git(["checkout", "-q", original or BASE])
    checkout_sources(ds, missing_ok=True)
    return lines


def merge_session(ds: Dataset, platform, repository, checked: str | None = None,
                  checks_pass=None, pilot: bool = False) -> str:
    """Merge the session branch into its target once its pull request is approved.

    ``checked`` is the commit whose blocking checks passed (the CI pipeline's commit); the
    session branch on origin must still be there. Without it (outside CI), the local branch
    must match origin and ``checks_pass()`` runs the blocking checks. faire makes the merge
    commit, so it follows the dataset's date settings. The session branch is then deleted;
    the clone is left on the target.

    With ``pilot``, a ``convert/*`` session is used as pilot: merged into ``pilot`` without
    approval, recording who ran it, and left open (the checks gating it exclude those a
    proposal entry configures)."""
    branch = active_branch(ds)
    if sample_of(branch) is None:
        raise LifecycleError(f"{branch!r} is not a session branch")
    target = base_of(branch)
    found = [pr for pr in platform.open_pull_requests(repository)
             if (pr.source, pr.target) == (branch, target)]
    if not found:
        raise LifecycleError(f"no open pull request from {branch} into {target}")
    if pilot:
        if target != "dev":
            raise LifecycleError(f"{branch} is already a pilot session")
        target, trailers = "pilot", [f"faire-pilot-by: {reviewer()}"]
    else:
        approvers = platform.approvers(repository, found[0].number)
        if not approvers:
            raise LifecycleError(f"pull request {found[0].number} has no human approval")
        trailers = [f"faire-approved-by: {a}" for a in approvers]
    _fetch(ds)
    head = git(ds, "rev-parse", f"refs/remotes/origin/{branch}").strip()
    if checked is None:
        if ds.repo.get_hexsha() != head:
            raise LifecycleError(f"local {branch} differs from origin; pull or push first")
        if not checks_pass():
            raise LifecycleError("blocking checks fail")
    elif head != checked:
        raise LifecycleError(f"{branch} moved past the checked commit {checked[:8]}")
    message = f"faire: merge {branch} into {target}\n\n" + "\n".join(trailers)
    for attempt in range(UPDATE_RETRIES):
        ds.repo.call_git(["checkout", "-q", "-B", target, f"refs/remotes/origin/{target}"])
        _fetch_sources(ds, head)
        try:
            with drivers(ds, keep="ours"):
                ds.repo.call_git(["merge", "-q", "--no-ff", "-m", message, head])
        except CommandError as exc:
            diverged = _diverged_sources(ds)
            ds.repo.call_git(["merge", "--abort"])
            detail = (f"sources pointing at commits that do not descend from one another: "
                      f"{diverged}; merge them in the source by hand" if diverged else str(exc))
            raise LifecycleError(f"merging {branch} into {target} conflicts: {detail}") from exc
        try:
            _push(ds, target, ci=True)  # the target's pipeline syncs and triggers downstream
            break
        except CommandError as exc:
            logger.debug("push of %s refused, attempt %d: %s", target, attempt + 1, exc)
            if attempt == UPDATE_RETRIES - 1:
                raise
            _fetch(ds)  # another session was merged first
    if not pilot:
        platform.delete_branch(repository, branch)  # the session is closed
    return target


# -- configuration proposals ---------------------------------------------------------------


GENERATED, PROPOSED = "gen/", "propose/"


def propose(ds: Dataset, platform, repository) -> list[str]:
    """Run each proposal entry on ``pilot`` and propose its output to ``base``.

    The output is committed onto ``gen/<entry>`` (from ``base`` at first, then on top of its
    previous commit, with no other change), which is merged into ``propose/<entry>`` (from
    ``base`` when absent) with a draft pull request into ``base``. The merge applies only what
    changed since the last generated commit, keeping manual edits made on ``base`` or on the
    proposal branch; when it conflicts, ``gen/<entry>`` alone is pushed and this fails."""
    from faire.containers import get_image

    _fetch(ds)
    remote = _remote_branches(ds)
    lines: list[str] = []
    for entry in proposals(ds).values():
        ds.repo.call_git(["checkout", "-q", "-f", "-B", "pilot", "refs/remotes/origin/pilot"])
        get_image(ds, entry.name)
        before = _status(ds)
        proc = subprocess.run(command(ds, entry.name, entry.cmd, {}), shell=True, cwd=ds.path,
                              capture_output=True, text=True)
        outside = sorted(line[3:] for line in _status(ds) - before
                         if not any(_inside(line[3:].strip('"'), p) for p in entry.paths))
        if proc.returncode or outside:
            _discard(ds)
            raise LifecycleError(
                f"proposal {entry.name} failed: {(proc.stdout + proc.stderr).strip()}"
                if proc.returncode else f"proposal {entry.name} wrote outside "
                f"{', '.join(entry.paths)}: {', '.join(outside)}")
        with tempfile.TemporaryDirectory() as tmp:
            for path in entry.paths:  # the output, set aside while switching branches
                src = ds.pathobj / path
                if src.is_dir():
                    shutil.copytree(src, Path(tmp) / path, symlinks=True)
                elif src.exists():
                    (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, Path(tmp) / path)
            _discard(ds)
            gen = GENERATED + entry.name
            start = f"refs/remotes/origin/{gen if gen in remote else BASE}"
            ds.repo.call_git(["checkout", "-q", "-B", gen, start])
            for path in entry.paths:  # the output replaces these paths, nothing else changes
                dest, out = ds.pathobj / path, Path(tmp) / path
                if dest.is_dir() and not dest.is_symlink():
                    shutil.rmtree(dest)
                elif dest.exists() or dest.is_symlink():
                    dest.unlink()
                if out.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    (shutil.copytree if out.is_dir() else shutil.copy2)(out, dest)
        ds.repo.call_git(["add", "-A", "--", *entry.paths])
        if not ds.repo.call_git(["diff", "--cached", "--name-only"]).strip():
            lines.append(f"{entry.name}: unchanged")
            continue
        pilot = git(ds, "rev-parse", "refs/remotes/origin/pilot").strip()
        ds.repo.commit(f"faire: {entry.name} from pilot {pilot[:8]}\n\n"
                       f"faire-proposal: {entry.name}")
        _push(ds, gen, ci=False)
        lines.append(f"{entry.name}: generated {gen}")
        lines += _propose_branch(ds, platform, repository, entry.name, remote)
    return lines


def _inside(path: str, root: str) -> bool:
    path, root = path.rstrip("/"), root.rstrip("/")
    return path == root or path.startswith(root + "/")


def _discard(ds: Dataset) -> None:
    ds.repo.call_git(["reset", "-q", "--hard"])
    ds.repo.call_git(["clean", "-q", "-fd"])


def _propose_branch(ds: Dataset, platform, repository, name: str, remote: set[str]
                    ) -> list[str]:
    gen, branch = GENERATED + name, PROPOSED + name
    start = f"refs/remotes/origin/{branch if branch in remote else BASE}"
    ds.repo.call_git(["checkout", "-q", "-B", branch, start])
    before = ds.repo.get_hexsha()
    try:
        with drivers(ds):
            ds.repo.call_git(["merge", "-q", "--no-ff", "-m", f"faire: merge {gen}", gen])
    except CommandError as exc:
        conflicts = ds.repo.call_git(["diff", "--name-only", "--diff-filter=U"]).split()
        ds.repo.call_git(["merge", "--abort"])
        raise LifecycleError(
            f"{gen} conflicts with {branch} on {', '.join(conflicts) or exc}: merge it into "
            f"{branch} and resolve in the pull request") from exc
    if ds.repo.get_hexsha() == before:
        return [f"{name}: {branch} already has {gen}"]
    _push(ds, branch, ci=False)
    if platform is not None:
        platform.ensure_pull_request(
            repository, branch, BASE, f"Configuration from pilots: {name}",
            f"Output of `{name}` on `pilot`; edit here before merging if needed.", draft=True)
    return [f"{name}: proposed on {branch}"]


def reviewer() -> str:
    return (os.environ.get("GITLAB_USER_LOGIN") or os.environ.get("GITHUB_ACTOR")
            or os.environ.get("USER") or "unknown")
