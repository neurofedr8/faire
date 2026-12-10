"""Container collections and container entries of a dataset.

A template declares collections in `.datalad/config`::

    [faire "collection.<name>"]
        url = <clone URL>
        path = <path in the dataset>
        revision = <tag or commit>

and ships complete datalad-container entries whose image lies inside a collection.

A runner may have a local cache of collections: a RIA store named by
``FAIRE_COLLECTION_CACHE`` (``ria+file:///<path>``), possibly mounted read-only. A collection
is then cloned from it and its annex objects are those of the store, linked in place.
"""

from __future__ import annotations

import glob
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from datalad.api import Dataset, clone

CONTAINER_PREFIX = "datalad.containers."
COLLECTION_PREFIX = "faire.collection."
CACHE_ENV = "FAIRE_COLLECTION_CACHE"
RIA_FILE = "ria+file://"

log = logging.getLogger("faire.containers")


class ContainerError(RuntimeError):
    pass


@dataclass(frozen=True)
class Collection:
    name: str
    url: str
    path: str
    revision: str


def _grouped(config: dict[str, str | tuple[str, ...]],
             prefix: str) -> dict[str, dict[str, str | tuple[str, ...]]]:
    """``config``: key -> value, or tuple of values for a multi-valued key."""
    out: dict[str, dict] = {}
    for key, value in config.items():
        if key.startswith(prefix):
            name, _, prop = key[len(prefix):].rpartition(".")
            if name:
                out.setdefault(name, {})[prop] = value
    return out


def _config(ds: Dataset) -> dict[str, str | tuple[str, ...]]:
    return {k: ds.config.get(k, get_all=True) for k in ds.config.keys()}


def entries(ds: Dataset | dict) -> dict[str, dict[str, str | tuple[str, ...]]]:
    """Container entries: name -> {property: value or tuple of values}. ``ds`` may also be a
    configuration mapping (key -> value or tuple of values)."""
    return _grouped(ds if isinstance(ds, dict) else _config(ds), CONTAINER_PREFIX)


def collections(ds: Dataset | dict) -> list[Collection]:
    out = []
    config = ds if isinstance(ds, dict) else _config(ds)
    for name, props in sorted(_grouped(config, COLLECTION_PREFIX).items()):
        try:
            out.append(Collection(name, props["url"], props["path"], props["revision"]))
        except KeyError as exc:
            raise ContainerError(f"collection {name!r} lacks {exc.args[0]!r}") from None
    return out


def resolve_commit(repo, revision: str) -> str:
    """Resolve a tag, commit or branch to a commit. A branch that only exists as
    `origin/<name>` in a fresh clone is resolved through its remote-tracking name, because
    `git checkout <name>` would create a local branch, which `--detach` rejects."""
    for candidate in (revision, f"origin/{revision}"):
        try:
            return repo.call_git(["rev-parse", "--verify", "-q", f"{candidate}^{{commit}}"]).strip()
        except Exception as exc:
            log.debug("%s is not a revision: %s", candidate, exc)
            continue
    raise ContainerError(f"revision {revision!r} not found")


def install(ds: Dataset, col: Collection) -> None:
    """Install a collection as a subdataset at its pinned revision (not saved)."""
    try:
        sub = clone(source=col.url, path=str(Path(ds.path) / col.path), dataset=ds,
                    result_renderer="disabled")
        sub.repo.call_git(["checkout", "-q", "--detach", resolve_commit(sub.repo, col.revision)])
    except Exception as exc:
        raise ContainerError(
            f"cannot install collection {col.name!r} from {col.url}: {exc}"
        ) from exc


def missing_images(ds: Dataset) -> list[tuple[str, str]]:
    """(container, image path) for every container entry whose image is not in the tree."""
    out = []
    for name, props in sorted(entries(ds).items()):
        image = props.get("image")
        if not isinstance(image, str) or not os.path.lexists(Path(ds.path) / image):
            out.append((name, str(image)))
    return out


def collection_of(image: str, cols: list[Collection]) -> str:
    for col in cols:
        if image.startswith(col.path.rstrip("/") + "/"):
            return col.name
    return "(no collection)"


def get_image(ds: Dataset, name: str) -> str:
    """Retrieve the image of container ``name``; return its path.

    A collection subdataset installed through an intermediate clone may not know where its
    content is; then the collection's own URL (from `.gitmodules`) is added as a remote.
    """
    image = entries(ds)[name]["image"]
    try:
        ds.get(image, result_renderer="disabled")
        return image
    except Exception as exc:
        log.debug("cannot get %s from the dataset, looking in its collections: %s", image, exc)
        pass
    for col in collections(ds):
        if image.startswith(col.path.rstrip("/") + "/"):
            sub = Dataset(Path(ds.path) / col.path)
            if "faire-collection" not in sub.repo.get_remotes():
                sub.repo.call_git(["remote", "add", "faire-collection", col.url])
            sub.repo.call_git(["fetch", "-q", "faire-collection"])
            sub.repo.call_annex(["merge"])
            break
    ds.get(image, result_renderer="disabled")
    return image


# -- local cache ---------------------------------------------------------------------------


def values(value: str | tuple[str, ...] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def store_path(url: str) -> Path:
    """Directory of a local RIA store given as ``ria+file:///<path>``."""
    if not url.startswith(RIA_FILE + "/"):
        raise ContainerError(f"{CACHE_ENV} must be ria+file:///<path>, not {url!r}")
    return Path(url[len(RIA_FILE):])


def store_entry(store: Path, dataset_id: str) -> Path:
    """Directory of a dataset in a RIA store (layout by dataset id)."""
    return store / dataset_id[:3] / dataset_id[3:]


def install_cached(ds: Dataset, paths: list[str]) -> None:
    """Install from the cache each uninstalled collection holding one of ``paths`` (paths or
    glob patterns relative to the dataset). Without a cache, or when the cache lacks what is
    needed, the collection is left uninstalled with a warning: the usual retrieval installs
    it from its online sources. Nothing is written to the store."""
    url = os.environ.get(CACHE_ENV)
    if not url:
        return
    store = store_path(url)
    for col in collections(ds):
        prefix = col.path.rstrip("/") + "/"
        needed = sorted({p for p in paths if p.startswith(prefix)})
        if not needed or (Path(ds.path) / col.path / ".git").exists():
            continue
        missing = _from_cache(ds, col, url, store, needed)
        if missing:
            log.warning("collection %s not used from the cache %s: %s; using its online "
                        "sources", col.name, url, missing)


def _from_cache(ds: Dataset, col: Collection, url: str, store: Path,
                needed: list[str]) -> str | None:
    """Clone ``col`` from the store at the commit ``ds`` records and link its annex objects
    to the store's; None when every needed file is there, else what is missing (and the
    clone is removed)."""
    dest = Path(ds.path) / col.path
    try:
        commit = ds.repo.call_git(["ls-tree", "HEAD", "--", col.path]).split()[2]
    except Exception as exc:  # also IndexError: no such path at HEAD
        log.debug("no commit recorded for %s: %s", col.path, exc)
        return "not registered in the dataset"
    sub = next(iter(ds.subdatasets(path=col.path, state="any", result_renderer="disabled")),
               {})
    dataset_id = sub.get("gitmodule_datalad-id")
    if not dataset_id:
        return "no DataLad id in .gitmodules"
    entry = store_entry(store, dataset_id)
    if not entry.is_dir():
        return f"dataset {dataset_id} not in the store"
    try:
        # no hardlinks: the clone must share no file with the store
        clone(source=f"{url}#{dataset_id}", path=str(dest), git_clone_opts=["--no-hardlinks"],
              result_renderer="disabled")
    except Exception as exc:
        log.debug("cannot clone %s from the cache %s: %s", col.name, url, exc)
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        return f"cannot clone: {exc}"
    missing = None
    repo = Dataset(dest).repo
    try:
        repo.call_git(["checkout", "-q", "--detach", commit])
    except Exception as exc:
        log.debug("cannot check out %s in %s: %s", commit, dest, exc)
        missing = f"commit {commit} not in the store"
    if missing is None:
        objects = dest / ".git" / "annex" / "objects"
        shutil.rmtree(objects, ignore_errors=True)
        objects.parent.mkdir(parents=True, exist_ok=True)
        objects.symlink_to(entry / "annex" / "objects")
        absent = [str(Path(m).relative_to(ds.path)) for p in needed
                  for m in glob.glob(str(Path(ds.path) / p), recursive=True)
                  if os.path.islink(m) and not os.path.exists(m)]
        if absent:
            missing = "files not in the store: " + ", ".join(sorted(absent))
    if missing:
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)  # as an uninstalled subdataset
    return missing
