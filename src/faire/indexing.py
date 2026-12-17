"""`faire index`: add received files to a sourcedata stream instance, guided by its heuristic.

Everything comes from the instance's own clone: the ma-DMP copy, the heuristic
(``.faire/heuristic.py``) and the ``collection`` remotes. Each top-level entry of the received
directory is one item (with ``single``, the directory itself is the only item); the heuristic
says which instrument produced it (it must be the instance's), its sample entities, where it
goes and whether it is a pilot. Streams have a single
``dev`` branch; a pilot item is committed there with a ``faire-pilot`` trailer.

Two settings, defaults in the instance's committed ``.datalad/config`` (from its template),
overridable per run:

- ``faire.index.subdatasets``: each sample is its own dataset at its place, with a platform
  repository ``<instance>-samples/<label>`` (or, without the platform, its history in the
  first RIA collection store) and its own location in each collection remote;
- ``faire.index.archive``: a sample's files are packed into one reproducible tar
  (``archives/<label>.tar``), from which datalad-next's ``archivist`` special remote serves
  them; remotes' preferred content excludes archived files, so only the tar is stored.
"""

from __future__ import annotations

import filecmp
import importlib.util
import logging
import os
import re
import shutil
import stat
import tarfile
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from datalad.api import Dataset, clone, create
from datalad.runner.exception import CommandError

from faire import remotes
from faire.plan import sample_label
from faire.platform import Platform
from faire.project import dataset_plan, set_submodule_url
from faire.state import TRAILER_PILOT

logger = logging.getLogger("faire.indexing")

HEURISTIC = ".faire/heuristic.py"
BRANCH = "dev"
VALUE = re.compile(r"^[A-Za-z0-9-]+$")
SUBDATASETS = "faire.index.subdatasets"
ARCHIVE = "faire.index.archive"
ARCHIVES = "archives"
ARCHIVIST = "archivist"


class IndexingError(RuntimeError):
    pass


@dataclass(frozen=True)
class Item:
    source: Path
    instance: str
    entities: dict[str, str]
    place: str
    pilot: bool


def load_heuristic(ds: Dataset) -> ModuleType:
    path = Path(ds.path) / HEURISTIC
    if not path.is_file():
        raise IndexingError(f"{ds.path} has no {HEURISTIC}")
    spec = importlib.util.spec_from_file_location("faire_heuristic", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("instrument", "entities", "place"):
        if not callable(getattr(module, name, None)):
            raise IndexingError(f"{HEURISTIC} lacks a function {name!r}")
    return module


class Indexer:
    """Indexes into the stream instance ``ds``, after bringing its ``dev`` up to date."""

    def __init__(self, ds: Dataset, subdatasets: bool | None = None,
                 archive: bool | None = None, platform: Platform | None = None):
        self.ds = ds
        self.platform = platform
        repo = ds.repo
        if repo is None:
            raise IndexingError(f"{ds.path} is not a dataset")
        if BRANCH not in repo.get_branches():
            raise IndexingError(f"{ds.path} has no {BRANCH!r} branch: not a stream instance")
        if repo.get_active_branch() != BRANCH:
            repo.call_git(["checkout", "-q", BRANCH])
        self._update()
        self.plan, self.unit = dataset_plan(ds)
        if self.plan is None:
            raise IndexingError(f"{ds.path} has no ma-DMP copy: not a faire dataset")
        if self.unit is None or not self.unit.dataset.is_stream or not self.unit.instrument:
            raise IndexingError(f"{ds.path} is not a stream instance of its ma-DMP")
        self.stream = self.unit.dataset
        self.subdatasets = _setting(ds, SUBDATASETS, subdatasets)
        self.archive = _setting(ds, ARCHIVE, archive)

    def _update(self) -> None:
        """Fast-forward ``dev`` to ``origin`` (no origin: the clone is the repository)."""
        repo = self.ds.repo
        if "origin" not in repo.get_remotes():
            return
        try:
            repo.call_git(["fetch", "-q", "origin"])
            repo.call_git(["merge", "-q", "--ff-only", f"origin/{BRANCH}"])
        except CommandError as exc:
            raise IndexingError(f"cannot bring {BRANCH} up to date with origin, nothing "
                                f"indexed: {exc.stderr or exc}") from exc

    def items(self, directory: Path, single: bool = False) -> list[Item]:
        """The heuristic's decision for every item; fails before any change on a bad one.

        Items are the top-level entries of ``directory``, or ``directory`` itself if ``single``.
        """
        heuristic = load_heuristic(self.ds)
        order = self.plan.sample_entities
        own = self.unit.instrument.instrument_id
        declared = {i.instrument_id for i in self.stream.instruments}
        out = []
        sources = [Path(directory)] if single else sorted(Path(directory).iterdir())
        for source in sources:
            instrument = heuristic.instrument(source)
            if instrument not in declared:
                raise IndexingError(
                    f"{source.name}: instrument {instrument!r} is not declared for stream "
                    f"{self.stream.id!r} in the ma-DMP; nothing was indexed"
                )
            if instrument != own:
                raise IndexingError(
                    f"{source.name}: instrument {instrument!r} belongs to another instance "
                    f"than {self.unit.label}; nothing was indexed"
                )
            entities = dict(heuristic.entities(source))
            if set(entities) != set(order):
                raise IndexingError(f"{source.name}: entities {sorted(entities)} differ from "
                                    f"the ma-DMP's {list(order)}")
            bad = [v for v in entities.values() if not VALUE.match(str(v))]
            if bad:
                raise IndexingError(
                    f"{source.name}: entity values {bad} must match {VALUE.pattern}"
                )
            place = str(heuristic.place(source, entities)).strip("/")
            if not place or ".." in Path(place).parts:
                raise IndexingError(f"{source.name}: invalid place {place!r}")
            pilot = hasattr(heuristic, "pilot") and bool(heuristic.pilot(source, entities))
            out.append(Item(source, self.unit.instrument.instance, entities, place, pilot))
        return out

    def describe(self, item: Item) -> str:
        label = sample_label(item.entities, self.plan.sample_entities)
        return (f"{item.source.name}: {self.unit.label} {label} -> "
                f"{item.place}{' (pilot)' if item.pilot else ''}")

    def index(self, directory: Path, dry_run: bool = False, single: bool = False) -> list[str]:
        """Index every item; return one line per item and per commit."""
        items = self.items(directory, single)
        lines = [self.describe(i) for i in items]
        if dry_run or not items:
            return lines
        samples: dict[str, list[Item]] = {}
        for item in items:
            samples.setdefault(sample_label(item.entities, self.plan.sample_entities),
                               []).append(item)
        self._check(samples)
        return lines + self._commit(samples)

    # -- before any change ---------------------------------------------------------------------

    def _check(self, samples: dict[str, list[Item]]) -> None:
        """Refuse, before any change, what indexing could not complete."""
        if not self._specs():
            raise IndexingError(f"{self.unit.label} has no collection distribution; "
                                "nothing indexed")
        if self.subdatasets:
            if self.platform is None and self._ria_host() is None:
                raise IndexingError("sample subdatasets need the platform (an HTTPS origin "
                                    "and FAIRE_GITLAB_TOKEN) or a RIA collection remote; "
                                    "nothing indexed")
            for spec in self._specs():
                if remotes.kind(spec.url) not in remotes.PER_DATASET_KINDS:
                    raise IndexingError(
                        f"sample subdatasets need RIA, S3 or plain collection remotes, not "
                        f"{spec.url}; nothing indexed")
        for label, items in samples.items():
            places = {i.place for i in items}
            if self.subdatasets and len(places) > 1:
                raise IndexingError(f"{label}: items go to several places {sorted(places)}, "
                                    "a sample subdataset has one; nothing indexed")
            for place in places:
                self._check_layout(label, place)
            if self.archive:
                bad = [f for i in items for f in _files(i.source) if "&" in f]
                if bad:
                    raise IndexingError(f"{label}: archived file names cannot hold '&': "
                                        f"{bad[0]}; nothing indexed")
            if self._archived(label, items) and any(
                    _pending(i.source, self._dest(i)) for i in items):
                raise IndexingError(f"{label} is archived: its new files need --no-archive; "
                                    "nothing indexed")

    def _check_layout(self, label: str, place: str) -> None:
        parts = place.split("/")
        for n in range(1, len(parts)):
            if _gitlink(self.ds, "/".join(parts[:n])):
                raise IndexingError(f"{label}: {'/'.join(parts[:n])} is a subdataset; "
                                    "nothing indexed")
        is_sub = _gitlink(self.ds, place)
        if self.subdatasets and not is_sub and self.ds.repo.call_git(
                ["ls-tree", "-r", "--name-only", "HEAD", "--", place], read_only=True).strip():
            raise IndexingError(f"{label}: {place} holds files indexed without subdatasets; "
                                "use --no-subdataset; nothing indexed")
        if not self.subdatasets and is_sub:
            raise IndexingError(f"{label}: {place} is a sample subdataset; use --subdataset; "
                                "nothing indexed")

    def _archived(self, label: str, items: list[Item]) -> bool:
        tar = f"{ARCHIVES}/{label}.tar"
        if not self.subdatasets:
            return bool(self.ds.repo.call_git(["ls-tree", "HEAD", "--", tar], read_only=True))
        place = items[0].place
        if not _gitlink(self.ds, place):
            return False
        sub = self._install(place)
        return bool(sub.repo.call_git(["ls-tree", "HEAD", "--", tar], read_only=True))

    # -- commits -------------------------------------------------------------------------------

    def _dest(self, item: Item) -> Path:
        """Where an item's content goes: a directory's to the place, a file into it."""
        dest = Path(self.ds.path) / item.place
        return dest if item.source.is_dir() else dest / item.source.name

    def _message(self, label: str, items: list[Item], rev: str) -> str:
        order = self.plan.sample_entities
        entities = ",".join(f"{k}={items[0].entities[k]}" for k in order)
        pilot = f"\n{TRAILER_PILOT}: true" if any(i.pilot for i in items) else ""
        return (f"faire index: {label}\n\nfaire-entities: {entities}\n"
                f"faire-heuristic: {rev}{pilot}")

    def _commit(self, samples: dict[str, list[Item]]) -> list[str]:
        ds, repo = self.ds, self.ds.repo
        before, annex_before = repo.get_hexsha(), _annex_ref(ds)
        rev = repo.call_git(["log", "-1", "--format=%H", "--", HEURISTIC]).strip()
        lines: list[str] = []
        self._subs: list[tuple[Dataset, str, str, str | None]] = []  # ds, label, sha, annex
        self._created: list[Path] = []
        try:
            for label, items in samples.items():
                target = self._sample(label, items[0].place) if self.subdatasets else ds
                copied: list[Path] = []
                for item in items:
                    new = _copy(item.source, self._dest(item))
                    if new:
                        copied += new
                        target.save(path=[str(p) for p in new],
                                    message=self._message(label, [item], rev),
                                    result_renderer="disabled")
                        lines.append(f"committed {label}{' (pilot)' if item.pilot else ''} "
                                     f"to {self.unit.label}")
                if copied and self.archive:
                    self._archive(target, label, copied, self._message(label, items, rev))
                if self.subdatasets:
                    self._register(target, label, items, rev)
        except Exception as exc:
            self._rollback(before, annex_before)
            if isinstance(exc, IndexingError):
                raise
            raise IndexingError(f"{exc}; nothing indexed") from exc
        if repo.get_hexsha() != before:
            self._publish(before, annex_before)
        return lines

    # -- sample subdatasets -------------------------------------------------------------------

    def _sample_logical(self, label: str) -> str:
        return f"{self.unit.logical}-samples/{label}"

    def _alias(self, label: str) -> str:
        """The sample's alias in a RIA store (flat: DataLad links ``alias/<name>``)."""
        return self._sample_logical(label).replace("/", ".")

    def _ria_host(self) -> remotes.RemoteSpec | None:
        """Without the platform, the collection remote hosting sample subdatasets' history."""
        if self.platform is not None:
            return None
        return next((s for s in self._specs() if remotes.kind(s.url) == "ria"), None)

    def _install(self, place: str) -> Dataset:
        """The registered sample subdataset at ``place``, installed, on ``dev``, including
        history its repository holds beyond the recorded commit (from an interrupted run)."""
        path = Path(self.ds.path) / place
        if not (path / ".git").exists():
            self.ds.get(place, get_data=False, result_renderer="disabled")
        sub = Dataset(path)
        head = sub.repo.get_hexsha()
        start = head
        if "origin" in sub.repo.get_remotes():
            sub.repo.call_git(["fetch", "-q", "origin"])
            remote = _rev(sub, f"refs/remotes/origin/{BRANCH}")
            if remote and _ancestor(sub, head, remote):
                start = remote
        if sub.repo.get_active_branch() != BRANCH or sub.repo.get_hexsha() != start:
            sub.repo.call_git(["checkout", "-q", "-B", BRANCH, start])
        return sub

    def _sample(self, label: str, place: str) -> Dataset:
        """The sample's subdataset: the registered one, else its platform repository's
        history (left by an interrupted run), else a new dataset."""
        path = Path(self.ds.path) / place
        if _gitlink(self.ds, place):
            sub = self._install(place)
        else:
            host = self._ria_host()
            if host is not None:  # by its alias in the store
                sub = _clone_existing(f"{host.url}#~{self._alias(label)}", path)
            else:
                repo = self.platform.get_repository(self.platform.location(
                    self._sample_logical(label)))
                with self.platform.git_auth():
                    sub = repo and _clone_existing(repo.url, path)
            found = sub is not None
            if not found:
                sub = create(path=str(path), result_renderer="disabled",
                             fake_dates=bool(self.ds.config.getbool(
                                 "datalad", "fake-dates", default=False)))
                attributes = Path(self.ds.path) / ".gitattributes"
                if attributes.is_file():
                    shutil.copyfile(attributes, path / ".gitattributes")
                sub.repo.call_git(["checkout", "-q", "-B", BRANCH])
                sub.save(message=f"faire index: sample dataset {label}",
                         result_renderer="disabled")
            else:
                sub.repo.call_git(["checkout", "-q", "-B", BRANCH])
            self._created.append(path)
        self._subs.append((sub, label, sub.repo.get_hexsha(), _annex_ref(sub)))
        return sub

    def _register(self, sub: Dataset, label: str, items: list[Item], rev: str) -> None:
        """Point the instance at the subdataset's commit, in one commit with the trailers."""
        place = items[0].place
        ds = self.ds
        if not ds.repo.call_git(["status", "--porcelain", "--", place], read_only=True).strip():
            return
        ds.save(path=place, message=self._message(label, items, rev),
                result_renderer="disabled")
        host = self._ria_host()
        url = (f"{host.url}#{sub.id}" if host else
               self.platform.relative_url(self.unit.logical, self._sample_logical(label)))
        if ds.repo.call_git(["config", "-f", ".gitmodules", f"submodule.{place}.url"],
                            read_only=True).strip() != url:
            set_submodule_url(ds, place, url)
            ds.save(path=".gitmodules", amend=True, result_renderer="disabled")

    # -- archives ------------------------------------------------------------------------------

    def _archive(self, target: Dataset, label: str, copied: list[Path], message: str) -> None:
        """Pack the sample's new annexed files into ``archives/<label>.tar`` and register
        each as a member of it in the ``archivist`` special remote."""
        root = target.repo.pathobj
        wanted = {Path(p).relative_to(target.path).as_posix() for p in copied}
        info = target.repo.get_content_annexinfo(paths=copied, init=None, ref="HEAD")
        members = sorted((rel, i["key"], int(i["bytesize"]))
                         for rel, i in ((p.relative_to(root).as_posix(), i)
                                        for p, i in info.items())
                         if rel in wanted and i.get("key"))
        if not members:
            return
        tar = root / ARCHIVES / f"{label}.tar"
        tar.parent.mkdir(exist_ok=True)
        _tar(tar, root, [m[0] for m in members])
        target.save(path=str(tar), to_git=False, message=message, result_renderer="disabled")
        tar_key = target.repo.get_file_annexinfo(str(tar))["key"]
        repo = target.repo
        if ARCHIVIST in remotes.special_names(target):
            if ARCHIVIST not in repo.get_remotes():
                repo.enable_remote(ARCHIVIST)
        else:
            repo.call_annex(["initremote", ARCHIVIST, "type=external", "externaltype=archivist",
                             "encryption=none", "autoenable=true"])
        repo.call_annex(["group", ARCHIVIST, remotes.ARCHIVE_GROUP])
        urls = "".join(f"{key} dl+archive:{tar_key}#path={path}&size={size}\n"
                       for path, key, size in members)
        # a URL claimed by archivist also records the key as present there
        repo._call_annex(["registerurl", "--batch"], stdin=urls.encode())

    # -- publication ---------------------------------------------------------------------------

    def _specs(self, instance: str | None = None) -> list[remotes.RemoteSpec]:
        return remotes.specs(self.stream.distributions_at("collection"),
                             instance or self.unit.instrument.instance)

    def _push_content(self, ds: Dataset, specs: list[remotes.RemoteSpec]) -> None:
        for spec in specs:
            target = remotes.content_target(ds, spec.name)
            if target not in ds.repo.get_remotes():
                if target not in remotes.special_names(ds):
                    raise IndexingError(f"remote {spec.name} is missing; run `faire init`")
                ds.repo.enable_remote(target)
            remotes.verify(ds, target)  # enabling leaves it unverified
            remotes.enforce_wanted(ds, spec)
            try:
                res = ds.push(to=target, data="auto-if-wanted", on_failure="ignore",
                              result_renderer="disabled")
                failed = [r.get("message") for r in res
                          if r.get("status") in ("error", "impossible")]
                if failed:
                    raise RuntimeError(failed[0])
            except Exception as exc:
                raise IndexingError(f"content push to {target} failed: {exc}") from exc

    def _publish(self, before: str, annex_before: str | None) -> None:
        """Sample subdatasets' content then history, the instance's content, then its
        history to origin: a pushed commit never references unavailable content or history."""
        ds = self.ds
        try:
            for sub, label, _, _ in self._subs:
                specs = self._specs(f"{self.unit.instrument.instance}-samples/{label}")
                host = self._ria_host()
                for spec in specs:
                    hosting = host is not None and spec.name == host.name
                    remotes.create(sub, spec, storage_only=not hosting,
                                   alias=self._alias(label) if hosting else None)
                remotes.verify_all(sub)
                if host is not None:
                    # history first, so its alias finds it if the content push fails;
                    # again after it, for the content locations
                    _push_history(sub, host.name)
                    self._push_content(sub, specs)
                    _push_history(sub, host.name)
                    continue
                self._push_content(sub, specs)
                repo = self.platform.ensure_repository(
                    self.platform.location(self._sample_logical(label)))
                if "origin" not in sub.repo.get_remotes():
                    sub.repo.call_git(["remote", "add", "origin", repo.url])
                with self.platform.git_auth():
                    _push_history(sub)
                self.platform.set_default_branch(repo, BRANCH)
            remotes.verify_all(ds)
            self._push_content(ds, self._specs())
        except Exception as exc:
            self._rollback(before, annex_before)
            raise IndexingError(f"{exc}; nothing indexed") from exc
        if "origin" in ds.repo.get_remotes():
            _push_history(ds)

    def _rollback(self, before: str, annex_before: str | None) -> None:
        """Back to the state before indexing: commits, annex records, new subdatasets."""
        _reset(self.ds, before, annex_before)
        for sub, _, sha, annex in getattr(self, "_subs", []):
            if Path(sub.path) not in self._created:
                _reset(sub, sha, annex)
        for path in getattr(self, "_created", []):
            _remove(path)
            parent = path.parent
            while parent != Path(self.ds.path) and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent


def _clone_existing(url: str, path: Path) -> Dataset | None:
    """A clone of the sample's repository left by an earlier run, when it has ``dev``."""
    try:
        sub = clone(source=url, path=str(path), result_renderer="disabled")
    except Exception as exc:
        logger.debug("no earlier clone of %s: %s", url, exc)
        return None
    if _rev(sub, f"refs/remotes/origin/{BRANCH}") is None:
        _remove(path)
        return None
    return sub


def _push_history(ds: Dataset, remote: str = "origin") -> None:
    """Push ``dev`` and the git-annex branch to ``remote``, merging its git-annex branch
    first: content pushes may have recorded locations there meanwhile."""
    ds.repo.call_git(["fetch", "-q", remote])
    ds.repo.call_annex(["merge"])
    remotes.verify_all(ds)  # a merge may bring a changed remote configuration
    ds.repo.call_git(["push", "-q", remote, BRANCH, "git-annex"])


def _setting(ds: Dataset, name: str, override: bool | None) -> bool:
    if override is not None:
        return override
    section, _, key = name.rpartition(".")
    return bool(ds.config.getbool(section, key, default=False))


def _rev(ds: Dataset, name: str) -> str | None:
    try:
        return ds.repo.call_git(["rev-parse", "--verify", "-q", name], read_only=True).strip()
    except CommandError as exc:
        logger.debug("no revision %s in %s: %s", name, ds.path, exc)
        return None


def _annex_ref(ds: Dataset) -> str | None:
    return _rev(ds, "refs/heads/git-annex")


def _ancestor(ds: Dataset, a: str, b: str) -> bool:
    try:
        ds.repo.call_git(["merge-base", "--is-ancestor", a, b], read_only=True)
        return True
    except CommandError as exc:
        logger.debug("%s is not shown to be an ancestor of %s: %s", a, b, exc)
        return False


def _reset(ds: Dataset, sha: str, annex: str | None) -> None:
    ds.repo.call_git(["reset", "-q", "--hard", sha])
    if annex:
        ds.repo.call_git(["update-ref", "refs/heads/git-annex", annex])


def _remove(path: Path) -> None:
    """Remove a directory, including git-annex's write-protected objects."""
    if not path.exists():
        return
    for root, dirs, _ in os.walk(path):
        for d in dirs:
            os.chmod(Path(root) / d, stat.S_IRWXU)
    shutil.rmtree(path)


def _gitlink(ds: Dataset, path: str) -> bool:
    out = ds.repo.call_git(["ls-tree", "HEAD", "--", path], read_only=True)
    return out.startswith("160000 ")


def _files(source: Path) -> list[str]:
    """Paths of the files of an item, relative to its destination."""
    if source.is_dir():
        return sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file())
    return [source.name]


def _tar(tar: Path, root: Path, members: list[str]) -> None:
    """A tar of ``members`` (paths under ``root``) identical for identical files: members
    sorted, ownership, mode and dates normalised."""
    with tarfile.open(tar, "w", format=tarfile.PAX_FORMAT) as out:
        for name in members:
            path = root / name
            info = tarfile.TarInfo(name)
            info.size = path.stat().st_size  # follows the annex symlink
            info.mode, info.mtime, info.uid, info.gid = 0o644, 0, 0, 0
            info.uname = info.gname = ""
            with open(path, "rb") as fh:
                out.addfile(info, fh)


def _same(source: Path, dest: Path) -> bool:
    """Whether ``dest`` holds ``source``'s content; an annexed file whose content is not
    here is compared by its key."""
    if dest.exists():
        return filecmp.cmp(source, dest, shallow=False)
    if not dest.is_symlink():
        return False
    key = Path(os.readlink(dest)).name
    backend = key.split("-", 1)[0]
    try:
        found = Dataset(dest.parent).repo.call_annex(
            ["calckey", f"--backend={backend}", str(source)]).strip()
    except Exception as exc:
        logger.debug("cannot compare %s with key %s: %s", source, key, exc)
        return False
    return found == key


def _pending(source: Path, dest: Path) -> list[Path]:
    """Files ``_copy`` would add; fails on a file already indexed with different content."""
    if source.is_dir():
        return [p for child in sorted(source.iterdir())
                for p in _pending(child, dest / child.name)]
    if dest.exists() or dest.is_symlink():
        if _same(source, dest):
            return []
        raise IndexingError(f"{dest} is already indexed with different content")
    return [dest]


def _copy(source: Path, dest: Path) -> list[Path]:
    """Copy ``source`` (file or directory) to ``dest``; the files added (none when already
    identical there)."""
    added = _pending(source, dest)
    for path in added:
        origin = source / path.relative_to(dest) if source.is_dir() else source
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, path)
    return added
