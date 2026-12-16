"""Job reports: a task's or check's artifacts given content, its reports linked from the
session's pull request.

Run after a CI job's script, whatever its outcome (``faire report``). Annexed files matching the
entry's ``faire-artifact`` patterns are unlocked in place, so the runner collects their content
(the clone is thrown away). The pull request has one faire comment holding one line per entry:
its latest outcome and links to its ``faire-report`` files among the job's artifacts.
"""

from __future__ import annotations

import glob
import logging
import os
import random
import re
import time
from pathlib import Path
from urllib.parse import quote

from datalad.api import Dataset

from faire.platform import Platform, Repository
from faire.rules import Artifacts, expand, load
from faire.state import parse_label, sample_of

logger = logging.getLogger(__name__)

MARKER = "<!-- faire:reports -->"
HEADER = f"{MARKER}\n**Reports** (latest run of each rule and check)\n"
LINE = re.compile(r"^- \*\*(?P<entry>[^*]+)\*\*")
RETRIES = 6


class ReportError(RuntimeError):
    pass


def artifacts_of(ds: Dataset, kind: str, name: str) -> Artifacts:
    rules, checks = load(ds)
    found = (rules if kind == "task" else checks).get(name)
    if found is None:
        raise ReportError(f"no {'rule' if kind == 'task' else 'check'} {name!r}")
    return found.artifacts


def matches(ds: Dataset, patterns: tuple[str, ...]) -> list[str]:
    """Files under the dataset matching ``patterns`` (directories: the files under them),
    relative and sorted."""
    root = Path(ds.path)
    out: set[str] = set()
    for pattern in patterns:
        for hit in glob.glob(str(root / pattern), recursive=True):
            path = Path(hit)
            files = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
            out.update(p.relative_to(root).as_posix() for p in files if ".git" not in p.parts)
    return sorted(out)


def unlock(ds: Dataset, artifacts: Artifacts) -> None:
    """Replace annexed files among the artifacts by their content (the worktree gets dirty)."""
    paths = [p for p in matches(ds, artifacts.paths) if (Path(ds.path) / p).is_symlink()]
    if paths:
        ds.unlock(paths, on_failure="ignore", result_renderer="disabled")


def artifacts_base(job_url: str) -> str:
    """Where the job's artifacts are served: on GitLab Pages when the runner provides its
    domain (``<protocol>://<CI_PAGES_DOMAIN>/<group>/-/<rest of the project path>/-/jobs/<id>/
    artifacts``, the root group set apart by a ``-``), else
    from the job page (``<job url>/artifacts/file``)."""
    domain, path, job = (os.environ.get(k) for k in
                         ("CI_PAGES_DOMAIN", "CI_PROJECT_PATH", "CI_JOB_ID"))
    if domain and path and job:
        protocol = os.environ.get("CI_SERVER_PROTOCOL", "https")
        group, _, rest = path.partition("/")
        return f"{protocol}://{domain}/{group}/-/{rest}/-/jobs/{job}/artifacts"
    return f"{job_url}/artifacts/file"


def line(entry: str, outcome: str, job_url: str, reports: list[str]) -> str:
    base = artifacts_base(job_url)
    links = ", ".join(f"[{p}]({base}/{quote(p)})" for p in reports)
    return f"- **{entry}**: {outcome}" + (f": {links}" if links else ": no report")


def _lines(body: str) -> dict[str, str]:
    out = {}
    for text in body.splitlines():
        m = LINE.match(text)
        if m:
            out[m.group("entry")] = text
    return out


def _body(lines: dict[str, str]) -> str:
    return HEADER + "\n" + "\n".join(lines[k] for k in sorted(lines)) + "\n"


def _ours(platform: Platform, repo: Repository, number: int) -> list[tuple[int, str]]:
    return sorted((cid, body) for cid, body in platform.comments(repo, number)
                  if body.startswith(MARKER))


def record(platform: Platform, repo: Repository, number: int, entry: str, text: str,
           wait: float = 1.0) -> None:
    """Set ``entry``'s line in the faire comment of pull request ``number``. Jobs of a wave
    write concurrently and the platform has no conditional update: write, read back, retry.
    Comments created concurrently are merged into the oldest."""
    for attempt in range(RETRIES):
        ours = _ours(platform, repo, number)
        if not ours:
            platform.comment(repo, number, _body({entry: text}))
        else:
            (cid, body), extra = ours[0], ours[1:]
            lines = _lines(body)
            for _, other in extra:
                for key, value in _lines(other).items():
                    lines.setdefault(key, value)
            lines[entry] = text
            platform.edit_comment(repo, number, cid, _body(lines))
            for other_id, _ in extra:
                platform.delete_comment(repo, number, other_id)
        ours = _ours(platform, repo, number)
        if len(ours) == 1 and _lines(ours[0][1]).get(entry) == text:
            return
        time.sleep(random.uniform(0.5, 1.5) * wait * (attempt + 1))
    raise ReportError(f"could not record the {entry} report line on pull request {number}")


def source_pull_requests(ds: Dataset, branch: str, platform: Platform,
                         repo: Repository) -> list[tuple[Repository, int]]:
    """For a preview session, the open pull requests of the source sessions it follows: the
    source's branch of the same name, whose head the preview's pointer is at. Best effort: what
    cannot be found or reached is left out."""
    from faire import layout
    from faire.lifecycle import _source, is_preview, sources, tree
    from faire.project import dataset_plan
    from faire.tasks import downstream_paths

    try:
        if not is_preview(ds):
            return []
        plan, unit = dataset_plan(ds)
        pointers = tree(ds, "HEAD")
        found = []
        for ident, paths in sources(ds).items():
            source = plan.datasets.get(ident)
            if source is None or source.instruments:  # streams have no session pull requests
                continue
            for path in paths:
                head = _source(ds, path, fetch=True).repo.call_git(
                    ["for-each-ref", "--format=%(objectname)",
                     f"refs/remotes/origin/{branch}"]).strip()
                if not head or head != pointers.get(path, ("", ""))[1]:
                    continue
                [where] = downstream_paths(repo.path, unit.logical,
                                           [layout.logical_path(source)])
                target = platform.get_repository(where)
                if target:
                    found += [(target, pr.number)
                              for pr in platform.open_pull_requests(target)
                              if pr.source == branch]
        return found
    except Exception as exc:  # reports must not fail a job for want of a source's pull request
        logger.warning("source session of %s not found: %s", branch, exc)
        return []


def report(ds: Dataset, kind: str, ident: str, outcome: str, job_url: str,
           platform: Platform | None, repo: Repository | None) -> list[str]:
    """After a task (``rule:sample``) or check job: unlock its artifacts and record its line."""
    branch = ds.repo.get_active_branch() or ""
    label = sample_of(branch)
    name = ident.partition(":")[0] if kind == "task" else ident
    if kind == "task":
        label = ident.partition(":")[2] or label
    entities = parse_label(label) if label else {}
    a = artifacts_of(ds, kind, name)
    expanded = Artifacts(tuple(expand(p, entities) for p in a.paths), a.when,
                         tuple(expand(p, entities) for p in a.reports))
    unlock(ds, expanded)
    out = [f"artifacts: {len(matches(ds, expanded.paths))} files"]
    if not expanded.reports:
        return out
    if platform is None or repo is None:
        return out + ["no platform: reports not linked"]
    prs = [pr for pr in platform.open_pull_requests(repo) if pr.source == branch]
    reports = matches(ds, expanded.reports)
    if prs:
        record(platform, repo, prs[0].number, name, line(name, outcome, job_url, reports))
        out.append(f"linked {len(reports)} reports on pull request {prs[0].number}")
    else:
        out.append(f"no open pull request for {branch}: reports not linked")
    from faire.project import DATASET_ID

    for target, number in source_pull_requests(ds, branch, platform, repo):
        entry = f"preview {ds.config.get(DATASET_ID)}: {name}"
        try:
            record(platform, target, number, entry, line(entry, outcome, job_url, reports))
            out.append(f"linked {len(reports)} reports on pull request {number} of {target.path}")
        except Exception as exc:  # the source's pull request is a courtesy
            logger.warning("could not report on %s!%s: %s", target.path, number, exc)
    return out
