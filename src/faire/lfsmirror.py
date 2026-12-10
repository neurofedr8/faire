"""LFS mirror branch of a git-annex branch, referencing what a git-lfs remote stores.

A git-lfs server only knows an object is in use when a git-lfs pointer refers to it, and
git-annex commits none. Every commit is therefore rewritten into a mirror commit in which
the annexed files held by the remote are git-lfs pointers; other files are left as they are.
Adapted from https://gist.github.com/bpinsard/2d520e9aa2113c67bd4d9594daeefe5c
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

from datalad.api import Dataset

TRAILER = "Annex-LFS-Mirror-Of"
ATTRIBUTES = "filter=lfs diff=lfs merge=lfs -text"
ATTRIBUTES_HEADER = "# annexed files stored in git-lfs (written by faire)"
EXTRA = ".faire-lfs"  # pointers to objects no mirrored commit refers to
CHUNK = 200  # entries per git command line
_SHA256_KEY = re.compile(r"SHA256E?-.*?--([0-9a-f]{64})(?:\..*)?")
_SIZE = re.compile(r"-s(\d+)(?=-)")


class MirrorError(RuntimeError):
    pass


def update(ds: Dataset, ref: str, remote: str, mirrored: str) -> str:
    """Bring ``mirrored`` (a full ref name) up to the mirror of ``ref`` for ``remote``;
    return its tip.

    It only moves forward: fetch the remote's mirror branch into it beforehand.
    """
    repo = ds.repo
    repo.call_annex(["merge"])  # commit the location log and the sha256 records
    with tempfile.TemporaryDirectory() as tmp:
        mirror = _Mirror(ds, remote, Path(tmp))
        source = repo.call_git(["rev-parse", "--verify", f"{ref}^{{commit}}"]).strip()
        old = mirror.resolve(mirrored)
        done = mirror.mirrored(old) if old else {}
        for commit in repo.call_git(["rev-list", "--topo-order", "--reverse", source,
                                     *(f"^{c}" for c in done)]).split():
            done[commit] = mirror.convert(commit, done)
        tip = mirror.extend(old, done[source])
    if tip != old:
        repo.call_git(["update-ref", mirrored, tip])
    return tip


class _Mirror:
    def __init__(self, ds: Dataset, remote: str, tmp: Path):
        self.repo, self.remote, self.tmp = ds.repo, remote, tmp
        ds.config.reload()  # git-annex writes the remote's settings itself
        self.uuid = ds.config.get(f"remote.{remote}.annex-uuid")
        if not self.uuid:
            raise MirrorError(f"{remote} is not an enabled git-annex remote")
        self.blobs: dict[str, str] = {}  # key -> pointer blob

    def resolve(self, ref: str) -> str | None:
        return self.repo.call_git(["for-each-ref", "--format=%(objectname)", ref]).strip() or None

    def mirrored(self, tip: str) -> dict[str, str]:
        """source commit -> mirror commit, of the history of ``tip``."""
        out = self.repo.call_git(["log", "--format=%H%x00%B%x01", tip])
        found = {}
        for record in out.split("\x01"):
            commit, _, message = record.strip("\n").partition("\0")
            sources = re.findall(rf"^{TRAILER}: ([0-9a-f]+)$", message, re.M)
            if sources:
                found[sources[-1]] = commit
        return found

    # -- pointers ------------------------------------------------------------------------------

    def _oid(self, key: str) -> str:
        """sha256 of a key's content: from the key, else as the git-lfs remote recorded it."""
        found = _SHA256_KEY.fullmatch(key)
        if found:
            return found.group(1)
        digest = hashlib.md5(key.encode()).hexdigest()
        log = f"git-annex:{digest[:3]}/{digest[3:6]}/{key}.log.rmt"
        records = []
        if self.repo.call_git(["ls-tree", "--name-only", "git-annex", "--",
                               log.split(":", 1)[1]]).strip():
            for line in self.repo.call_git(["cat-file", "blob", log]).splitlines():
                parts = line.split()
                if len(parts) == 3 and parts[1] == self.uuid:
                    records.append((float(parts[0].rstrip("s")), parts[2]))
        if not records:
            raise MirrorError(f"no sha256 recorded for {key} on {self.remote}")
        return max(records)[1]

    def pointers(self, keys: list[str]) -> list[str]:
        """The pointer blobs of ``keys``, written to the object database."""
        new = [k for k in dict.fromkeys(keys) if k not in self.blobs]
        files = []
        for n, key in enumerate(new):
            size = _SIZE.search(key.split("--", 1)[0] + "-")
            if size is None:
                raise MirrorError(f"{key} does not tell its size")
            path = self.tmp / f"pointer{n}"
            path.write_text("version https://git-lfs.github.com/spec/v1\n"
                            f"oid sha256:{self._oid(key)}\nsize {size.group(1)}\n")
            files.append(str(path))
        for i in range(0, len(files), CHUNK):
            shas = self.repo.call_git(["hash-object", "-w", "--no-filters",
                                       *files[i:i + CHUNK]]).split()
            self.blobs.update(zip(new[i:i + CHUNK], shas, strict=True))
        return [self.blobs[k] for k in keys]

    # -- commits -------------------------------------------------------------------------------

    def _held(self, commit: str) -> dict[str, str]:
        """path -> key of the annexed files of ``commit`` the remote holds."""
        out = self.repo.call_annex(["find", f"--branch={commit}", f"--in={self.remote}",
                                    "--format=${key}\\000${file}\\000"])
        fields = out.split("\0")[:-1]
        return dict(zip(fields[1::2], fields[::2], strict=True))

    def _tree(self, base: str, files: dict[str, str]) -> str:
        """The tree of ``base`` with ``files`` (path -> key) replaced by pointers."""
        env = {**os.environ, "GIT_INDEX_FILE": str(self.tmp / "index")}
        self.repo.call_git(["read-tree", base], env=env)
        if files:
            entries = [f"100644,{blob},{path}" for path, blob
                       in zip(files, self.pointers(list(files.values())), strict=True)]
            entries.append(f"100644,{self._attributes(base, list(files))},.gitattributes")
            for i in range(0, len(entries), CHUNK):
                args = [a for e in entries[i:i + CHUNK] for a in ("--cacheinfo", e)]
                self.repo.call_git(["update-index", "--add", *args], env=env)
        return self.repo.call_git(["write-tree"], env=env).strip()

    def _attributes(self, base: str, paths: list[str]) -> str:
        """``.gitattributes`` of ``base`` plus a git-lfs line per converted file."""
        text = ""
        if self.repo.call_git(["ls-tree", "--name-only", base, "--", ".gitattributes"]).strip():
            text = self.repo.call_git(["cat-file", "blob", f"{base}:.gitattributes"])
        lines = [f"{_pattern(p)} {ATTRIBUTES}\n" for p in sorted(paths) if "\n" not in p]
        path = self.tmp / "gitattributes"
        path.write_text(f"{text.rstrip()}\n\n{ATTRIBUTES_HEADER}\n{''.join(lines)}".lstrip())
        return self.repo.call_git(["hash-object", "-w", "--no-filters", str(path)]).strip()

    def _commit(self, tree: str, parents: list[str], message: str, who: dict[str, str]) -> str:
        path = self.tmp / "message"
        path.write_text(message)
        args = [a for p in parents for a in ("-p", p)]
        return self.repo.call_git(["commit-tree", tree, *args, "-F", str(path)],
                                  env={**os.environ, **who}).strip()

    def convert(self, source: str, done: dict[str, str]) -> str:
        """The mirror commit of ``source``: same authors, dates and message, so that two
        clones mirroring the same commit with the same content agree."""
        names = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                 "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE")
        out = self.repo.call_git(["log", "-1", "--date=raw", source,
                                  "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd%x00%P%x00%B"])
        *who, parents, message = out.split("\0", 7)
        message = f"{message.rstrip()}\n\n{TRAILER}: {source}\n"
        return self._commit(self._tree(source, self._held(source)),
                            [done[p] for p in parents.split()], message,
                            dict(zip(names, who, strict=True)))

    def extend(self, old: str | None, new: str) -> str:
        """The branch tip: ``new``, or a commit following both ``old`` and ``new``, which
        also refers to any held object no mirrored commit refers to."""
        if old and self._contains(old, new):
            new = old
        elif old and not self._contains(new, old):
            new = self._commit(self.repo.call_git(["rev-parse", f"{new}^{{tree}}"]).strip(),
                               [old, new], "faire: update the LFS mirror\n", {})
        loose = self._unreferenced(new)
        if not loose:
            return new
        files = {f"{EXTRA}/{self._oid(key)}": key for key in loose}
        return self._commit(self._tree(new, files), [new],
                            "faire: refer to content sent after its commit\n", {})

    def _contains(self, tip: str, commit: str) -> bool:
        return commit in self.repo.call_git(["rev-list", tip]).split()

    def _unreferenced(self, tip: str) -> list[str]:
        held = self.repo.call_annex(["findkeys", f"--in={self.remote}",
                                     "--format=${key}\\n"]).split()
        if not held:
            return []
        referred = set(self.repo.call_git(
            ["log", "--format=", "--raw", "--no-abbrev", "--no-renames", "-m", "--root",
             tip]).split())
        return [k for k, blob in zip(held, self.pointers(held), strict=True)
                if blob not in referred]


def _pattern(path: str) -> str:
    """``path`` as a ``.gitattributes`` pattern matching it alone."""
    return "/" + re.sub(r"([*?\[\\])", r"\\\1", path).replace(" ", "[[:space:]]").replace(
        "\t", "[[:space:]]")
