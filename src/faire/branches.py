"""Session branches and source pointers of a dataset clone."""

from __future__ import annotations

import logging

from datalad.api import Dataset
from datalad.runner.exception import CommandError
from datalad.support.exceptions import IncompleteResultsError

from faire.state import BASE, branch_for, tree

logger = logging.getLogger("faire.branches")


class SourceReplaced(RuntimeError):
    """A source's origin is another dataset than the one registered."""


def _install(ds: Dataset, sub: str) -> Dataset:
    """Install subdataset ``sub``; its recorded commit may be missing from origin.

    DataLad keeps the clone when only the checkout of the recorded commit fails, which is
    enough to read origin's branches."""
    path = ds.pathobj / sub
    if not (path / ".git").exists():
        try:
            ds.get(sub, get_data=False, result_renderer="disabled")
        except IncompleteResultsError:
            if not (path / ".git").exists():
                raise
            logger.warning("%s installed without its recorded commit", sub)
    return Dataset(path)


def _config_value(ds: Dataset, *args: str) -> str | None:
    try:
        return ds.repo.call_git(["config", *args]).strip() or None
    except CommandError:  # no such key
        return None


def bump_source(ds: Dataset, sub: str, ref: str = "dev", save: bool = True,
                adopt: bool = False) -> bool:
    """Point subdataset ``sub`` at its origin's ``ref``; True when the recorded pointer moves.

    The subdataset is checked out at the target either way, so a following save records it.

    When origin holds another dataset (another DataLad id) than the one registered in
    ``.gitmodules``, the source was recreated and its recorded commits do not exist there:
    ``SourceReplaced`` is raised, unless ``adopt`` registers the id origin has.
    """
    source = _install(ds, sub)
    source.repo.call_git(["fetch", "-q", "origin"])
    target = source.repo.call_git(["rev-parse", f"refs/remotes/origin/{ref}"]).strip()
    registered = _config_value(ds, "-f", ".gitmodules", f"submodule.{sub}.datalad-id")
    found = _config_value(source, "--blob", f"refs/remotes/origin/{ref}:.datalad/config",
                          "datalad.dataset.id")
    if registered and found and registered != found:
        if not adopt:
            raise SourceReplaced(
                f"{sub} is registered as dataset {registered} but its origin holds {found}: "
                f"the source was recreated. If that is the intended repository, adopt it with "
                f"`faire run --task update --adopt-source {sub}`")
        logger.warning("%s: adopting dataset %s (registered: %s)", sub, found, registered)
        ds.repo.call_git(["config", "-f", ".gitmodules", f"submodule.{sub}.datalad-id", found])
    if source.repo.get_hexsha() != target:
        source.repo.call_git(["checkout", "-q", "--detach", target])
    recorded = tree(ds, "HEAD").get(sub, ("", ""))[1]
    if recorded == target:
        return False
    if save:
        ds.save([sub, ".gitmodules"], message=f"faire: update {sub} to {ref}",
                result_renderer="disabled")
    return True


def start_session(ds: Dataset, label: str, pilot: bool = False) -> str:
    """Create and check out the session branch from ``base`` on origin."""
    branch = branch_for(label, pilot)
    ds.repo.call_git(["fetch", "-q", "origin"])
    ds.repo.call_git(["checkout", "-q", "-b", branch, f"refs/remotes/origin/{BASE}"])
    return branch


def checkout_sources(ds: Dataset, missing_ok: bool = False) -> None:
    """Check installed subdatasets out at the commits recorded in HEAD.

    Git leaves subdatasets where they are when the branch changes; commands that read their
    files must see the branch's versions. With ``missing_ok``, a commit origin does not have
    is warned about and the subdataset left where it is.
    """
    for path, (kind, oid) in tree(ds, "HEAD").items():
        sub = ds.pathobj / path
        if kind != "commit" or not (sub / ".git").exists():
            continue
        source = Dataset(sub)
        if source.repo.get_hexsha() == oid:
            continue
        try:
            source.repo.call_git(["cat-file", "-e", f"{oid}^{{commit}}"])
        except Exception as exc:
            logger.debug("%s not found, fetching origin: %s", oid, exc)
            source.repo.call_git(["fetch", "-q", "origin"])
        try:
            source.repo.call_git(["checkout", "-q", "--detach", oid])
        except CommandError as exc:
            if not missing_ok:
                raise
            logger.warning("%s: cannot check out %s, left at %s: %s", path, oid,
                           source.repo.get_hexsha(), exc)
