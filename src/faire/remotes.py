"""Remotes of a dataset, created from a distribution's DataLad URL (its ``access_url``).

How a remote is created follows from the URL:

- ``ria+…``: a RIA store; for ``collection``/``accepted`` only its storage part is created,
  git history lives on the platform, and ``faire sync`` also pushes a copy to a git-only
  ``<name>-git`` sibling in the store (:func:`history_mirror`), as it does under ``git/`` in an
  S3 bucket.
  Repositories are located in the store by dataset id.
- a local path, ``file://``, ``ssh://`` or ``host:path``: a plain sibling. A stream's URL is
  shared by its instances, so each instance gets ``<url>/<instance>``.
- ``datalad-annex::?type=S3&…``: an S3 bucket (git-annex S3 parameters). Early stages get a
  content-only special remote; ``release`` stores history there (datalad-next) and content
  under ``<fileprefix>annex/``. A stream's instances each store under
  ``<fileprefix><instance>/``.
- other ``datalad-annex::`` URLs: not supported yet.
- ``https://huggingface.co/datasets/<org>/<name>``: one git-lfs special remote carrying
  history and content, with an LFS mirror of each pushed branch (:mod:`faire.lfsmirror`).
- anything else must already exist and is added as is.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import re
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from datalad.api import Dataset
from datalad.runner.exception import CommandError

from faire import lfsmirror
from faire.plan import (
    DATALAD_ANNEX,
    Distribution,
    annex_parameters,
    is_huggingface,
    s3_parameters,
)

logger = logging.getLogger("faire.remotes")

# the special remotes a job enables (names or patterns, space separated); see enable_wanted
ENABLE_ENV = "FAIRE_ENABLE_REMOTES"
# what is tried, leniently, when the variable is not set
ENABLE_DEFAULT = ("collection-*", "accepted-*")
# the git-annex group of the remotes serving files from archives (datalad-next's archivist)
ARCHIVE_GROUP = "faire-archive"
# remote kinds giving each dataset its own location from the instance's URL
PER_DATASET_KINDS = ("ria", "s3", "plain")
MIRRORS = "refs/faire/lfs/"  # local LFS mirror refs, pushed as <branch>-lfs
# what the commit Hugging Face creates a repository with may hold
HF_INITIAL = {".gitattributes", "README.md"}
# reads the token from the environment at each use: it is never written anywhere
HF_HELPER = ('!f() { test "$1" = get && echo username=faire && '
             'echo "password=$HF_TOKEN"; }; f')


class RemoteError(RuntimeError):
    pass


@dataclass(frozen=True)
class RemoteSpec:
    name: str
    url: str
    wanted: str
    stage: str
    resource_group: str | None = None  # Hugging Face only


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "remote"


def specs(distributions: Iterable[Distribution], instance: str | None = None) -> list[RemoteSpec]:
    """One remote per distribution, named ``<stage>-<title>`` after its earliest stage
    (deduplicated)."""
    out, used = [], set()
    for dist in distributions:
        name = base = f"{dist.stages[0]}-{slug(dist.title)}"
        n = 1
        while name in used:
            n += 1
            name = f"{base}-{n}"
        used.add(name)
        url = dist.access_url
        if instance and kind(url) == "plain":
            url = f"{url.rstrip('/')}/{instance}"
        elif instance and kind(url) == "s3":
            url = s3_url_for_instance(url, instance)
        out.append(RemoteSpec(name, url, dist.wanted, dist.stages[0], dist.resource_group))
    return out


FORGES = {"gin.g-node.org": "gin"}
CREDENTIALS = {
    "gin": ("DATALAD_CREDENTIAL_GIN_TOKEN",),
    "platform": ("FAIRE_GITLAB_TOKEN",),
    "s3": ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
    "hf": ("HF_TOKEN",),
}
# kinds whose credentials are not stored with the remote: needed for every transfer
EVERY_TRANSFER = {"s3", "hf"}


def credential_names(title: str) -> tuple[str, str]:
    """The variables an S3 distribution titled ``title`` reads its key id and secret from."""
    base = slug(title).upper().replace("-", "_")
    return f"{base}_ACCESS_KEY_ID", f"{base}_SECRET_ACCESS_KEY"


def s3_pair(title: str) -> tuple[tuple[str, str] | None, str | None]:
    """The variables to take the S3 credentials of distribution ``title`` from, and the first
    one missing. The title's own pair, else (when neither is set) the default ``AWS_*`` pair;
    a half-set pair is never completed from the other."""
    own, default = credential_names(title), CREDENTIALS["s3"]
    for pair in (own, default):
        missing = next((v for v in pair if not os.environ.get(v)), None)
        if missing is None:
            return pair, None
        if missing != pair[0] or os.environ.get(pair[1]):  # half set: no fallback
            return None, missing
    return None, f"{own[0]} (or {default[0]})"


@contextmanager
def s3_credentials(title: str):
    """Expose the credentials of S3 distribution ``title`` as the ``AWS_*`` variables git-annex
    reads, for the duration of its transfers only; the previous values are restored."""
    pair, missing = s3_pair(title)
    if pair is None:
        raise RemoteError(f"distribution {title!r} needs {missing}")
    saved = {k: os.environ.get(k) for k in CREDENTIALS["s3"]}
    values = [os.environ[v] for v in pair]
    os.environ.update(dict(zip(CREDENTIALS["s3"], values, strict=True)))
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def s3_subprefix(url: str, sub: str) -> str:
    """The S3 URL with ``<sub>/`` appended to its ``fileprefix``."""
    params = s3_parameters(url)
    params["fileprefix"] = f"{params.get('fileprefix', '')}{sub}/"
    return DATALAD_ANNEX + "?" + urlencode(params, safe="/:")


def s3_url_for_instance(url: str, instance: str) -> str:
    """The S3 URL of a stream instance: ``<instance>/`` appended to the ``fileprefix``."""
    return s3_subprefix(url, instance)


def s3_release_storage_url(url: str) -> str:
    """Where a release's content goes: ``annex/`` under its ``fileprefix``. The history (the
    remote helper's own special remote) is at ``url`` itself, and git-annex allows one special
    remote per prefix (its ``annex-uuid`` file)."""
    return s3_subprefix(url, "annex")


def s3_initremote(name: str, url: str) -> list[str]:
    """``git annex initremote`` arguments of a content-only S3 remote at ``url``."""
    params = annex_parameters(url)
    return ["initremote", name, *(f"{k}={v}" for k, v in params.items()), "autoenable=true"]


def kind(url: str, platform_host: str | None = None) -> str:
    """How a remote at ``url`` is created: ria, s3, hf, plain, gin, platform, datalad-annex,
    existing."""
    if url.startswith("ria+"):
        return "ria"
    if s3_parameters(url) is not None:
        return "s3"
    if url.startswith("datalad-annex::"):
        return "datalad-annex"
    if is_huggingface(url):
        return "hf"
    host = host_of(url)
    if host in FORGES:
        return FORGES[host]
    if platform_host and host == platform_host:
        return "platform"
    scheme = urlsplit(url).scheme
    if scheme in ("", "file", "ssh") or re.match(r"^[\w.-]+@?[\w.-]*:[^/]", url):
        return "plain"
    return "existing"


def host_of(url: str) -> str | None:
    if "://" in url:
        return urlsplit(url).hostname
    found = re.match(r"^(?:[\w.-]+@)?([\w.-]+):", url)  # scp-like user@host:path
    return found.group(1) if found else None


def repo_path(url: str) -> str:
    """``org/name`` of a repository URL (scheme or scp-like), without ``.git``."""
    path = urlsplit(url).path if "://" in url else url.split(":", 1)[1]
    return path.strip("/").removesuffix(".git")


def plain_target(url: str) -> str:
    """Form accepted by ``create_sibling``: ``file://`` URLs become paths."""
    return urlsplit(url).path if url.startswith("file://") else url


def special_names(ds: Dataset) -> set[str]:
    """Special remotes recorded in the git-annex branch, enabled here or not."""
    if not hasattr(ds.repo, "get_special_remotes"):  # git-annex is not initialized here
        return set()
    return {r.get("name") for r in ds.repo.get_special_remotes().values()}


def content_target(ds: Dataset, name: str) -> str:
    """Remote receiving annexed content: a RIA sibling's storage part, else the remote."""
    storage = f"{name}-storage"
    if storage in ds.repo.get_remotes() or storage in special_names(ds):
        return storage
    return name


def status(ds: Dataset, spec: RemoteSpec) -> str:
    """``missing``, ``disabled`` (known to git-annex, not enabled here), ``wanted-differs``
    or ``ok``."""
    if spec.name not in ds.repo.get_remotes():
        return "disabled" if spec.name in special_names(ds) else "missing"
    target = content_target(ds, spec.name)
    if _git_only(ds, target):
        return "ok"
    if not hasattr(ds.repo, "get_preferred_content"):  # no git-annex yet: nothing is set
        return "wanted-differs"
    if ds.repo.get_preferred_content("wanted", target) != enforced(spec.wanted):
        return "wanted-differs"
    return "ok"


def _git_only(ds: Dataset, name: str) -> bool:
    """A remote holding no annexed content (a forge repository)."""
    return ds.config.get(f"remote.{name}.annex-ignore") == "true"


def _autoenable(spec: RemoteSpec) -> bool:
    """Whether clones enable the RIA store of ``spec`` by themselves. Stores of the project are
    not enabled by clones, which may not reach them (a path of some hosts, an ssh host asking
    for a password): the jobs that need them list them in ``FAIRE_ENABLE_REMOTES``. A release
    is for clones made anywhere, unless its store is reached over ssh."""
    return spec.stage == "release" and not spec.url.startswith("ria+ssh:")


def wanted_remotes() -> tuple[tuple[str, ...], bool]:
    """The remote names or patterns to enable here, and whether failing to is an error: it is
    when ``FAIRE_ENABLE_REMOTES`` lists them. Unset, the stores of the project are tried and
    the unreachable ones left alone."""
    value = os.environ.get(ENABLE_ENV)
    if value is None:
        return ENABLE_DEFAULT, False
    return tuple(value.replace(",", " ").split()), True


@contextmanager
def _no_prompt():
    """Fail at once, instead of asking, when a host or its credentials are not there."""
    changes = {"GIT_TERMINAL_PROMPT": "0"}
    if "GIT_SSH_COMMAND" not in os.environ and "GIT_SSH" not in os.environ:
        changes["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o ConnectTimeout=20"
    saved = {k: os.environ.get(k) for k in changes}
    os.environ.update(changes)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def enable_wanted(ds: Dataset) -> dict[str, str]:
    """Enable the special remotes of ``ds`` that this job wants (``wanted_remotes``), when it
    has them and they are not enabled yet. Returns the reason for each one that cannot be
    enabled here; raises :class:`RemoteError` for those listed in ``FAIRE_ENABLE_REMOTES``."""
    patterns, strict = wanted_remotes()
    wanted = [n for n in sorted(special_names(ds))
              if n and any(fnmatch.fnmatchcase(n, pat) for pat in patterns)]
    enabled = set(ds.repo.get_remotes())
    names = [n for n in wanted if n not in enabled]
    failed = {}
    with _no_prompt():
        for name in wanted:
            if name in enabled:
                verify(ds, name)  # auto-enabled by a clone: git-annex leaves it unverified
        for name in names:
            try:
                ds.repo.enable_remote(name)
            except CommandError as exc:
                failed[name] = str(exc).rsplit("[err:", 1)[-1].strip(" ]'\n")
                logger.debug("%s cannot be enabled in %s: %s", name, ds.path, failed[name])
                continue
            verify(ds, name)
    if failed and strict:
        raise RemoteError(
            "cannot enable the remotes of FAIRE_ENABLE_REMOTES in {}: {}".format(
                ds.path, "; ".join(f"{n}: {r}" for n, r in failed.items())))
    return failed


HISTORY_SUFFIX = "-git"
HISTORY_PREFIX = "git"  # under the ``fileprefix`` of an S3 location


def history_mirror(ds: Dataset, spec: RemoteSpec, alias: str | None = None) -> str | None:
    """Name of the git-only sibling keeping a copy of the history in the RIA store or S3 bucket
    of ``spec`` (under ``<fileprefix>git/``), created if missing. The platform stays the source
    of truth: this is redundancy for when it is down. Stores that already receive history
    (``release``) and other kinds give ``None``."""
    k = kind(spec.url)
    if k not in ("ria", "s3") or spec.name not in {*ds.repo.get_remotes(), *special_names(ds)}:
        return None
    if spec.stage == "release" or f"{spec.name}-storage" in ds.repo.get_remotes():
        return None  # its git sibling already is the history
    name = spec.name + HISTORY_SUFFIX
    if name not in ds.repo.get_remotes():
        if k == "s3":  # through datalad-next's remote helper: a bundle in the bucket
            ds.repo.add_remote(name, s3_subprefix(spec.url, HISTORY_PREFIX))
        else:
            ds.create_sibling_ria(spec.url, name=name, new_store_ok=True, existing="reconfigure",
                                  storage_sibling=False, alias=alias, result_renderer="disabled")
        ds.config.set(f"remote.{name}.annex-ignore", "true", scope="local")  # no content
    return name


def create(ds: Dataset, spec: RemoteSpec, storage_only: bool = True, platform=None,
           alias: str | None = None) -> None:
    """Create (or enable) the remote if missing and set its wanted expression.

    ``storage_only`` applies to RIA stores and S3: early stages keep git history on the
    platform. ``alias`` names the dataset in a RIA store.
    """
    if kind(spec.url) == "hf":
        authenticate(spec.url)
    if spec.name not in ds.repo.get_remotes() and spec.name in special_names(ds):
        ds.repo.enable_remote(spec.name)
        if kind(spec.url) == "hf":
            _fetch_branches(ds, spec.name)
    elif spec.name not in ds.repo.get_remotes():
        platform_host = host_of(platform.url) if platform and hasattr(platform, "url") else None
        k = kind(spec.url, platform_host)
        try:
            if k == "ria":
                ds.create_sibling_ria(
                    # reconfigure: a fresh clone must get the remote of an existing entry
                    spec.url, name=spec.name, new_store_ok=True, existing="reconfigure",
                    storage_sibling="only" if storage_only else True, alias=alias,
                    result_renderer="disabled",
                )
                if not _autoenable(spec):
                    storage = spec.name if storage_only else f"{spec.name}-storage"
                    ds.repo.call_annex(["enableremote", storage, "autoenable=false"])
            elif k == "plain":
                ds.create_sibling(plain_target(spec.url), name=spec.name,
                                  existing="reconfigure", result_renderer="disabled")
            elif k == "gin":
                ds.create_sibling_gin(repo_path(spec.url), name=spec.name, existing="skip",
                                      access_protocol="ssh", result_renderer="disabled")
            elif k == "platform":
                platform.ensure_repository(repo_path(spec.url))
                ds.siblings("add", name=spec.name, url=spec.url, result_renderer="disabled")
                # forges carry git only: annexed content needs a storage distribution
                ds.config.set(f"remote.{spec.name}.annex-ignore", "true", scope="local")
            elif k == "s3":
                # a release always has its history at the URL itself: a storage-only remote
                # created there at init would own that prefix (its ``annex-uuid``) and make
                # datalad-next's remote helper fail to initialise its own
                storage_only = storage_only and spec.stage != "release"
                if storage_only:
                    storage, storage_url = spec.name, spec.url
                else:
                    storage, storage_url = f"{spec.name}-storage", s3_release_storage_url(spec.url)
                _s3_storage(ds, storage, storage_url)
                if not storage_only:  # history too, through datalad-next's remote helper
                    ds.repo.add_remote(spec.name, spec.url)
                    ds.config.set(f"remote.{spec.name}.annex-ignore", "true", scope="local")
                    ds.config.set(f"remote.{spec.name}.datalad-publish-depends", storage,
                                  scope="local")
            elif k == "hf":
                ensure_hf_repository(spec.url, spec.resource_group)
                ds.repo.call_annex(["initremote", spec.name, "type=git-lfs", f"url={spec.url}",
                                    "encryption=none", "autoenable=true"])
                _fetch_branches(ds, spec.name)
            elif k == "datalad-annex":
                raise RemoteError(
                    f"{spec.name}: datalad-annex:: URLs need the datalad-next extension"
                )
            else:
                ds.siblings("add", name=spec.name, url=spec.url, result_renderer="disabled")
        except RemoteError:
            raise
        except Exception as exc:
            raise RemoteError(f"cannot create remote {spec.name} at {spec.url}: {exc}") from exc
    enforce_wanted(ds, spec)


def authenticate(url: str) -> None:
    """Have git and git-annex use ``HF_TOKEN`` for ``url``, for this process only."""
    parts = urlsplit(url)
    key = f"credential.{parts.scheme}://{parts.netloc}.helper"
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    if any(os.environ.get(f"GIT_CONFIG_KEY_{n}") == key for n in range(count)):
        return
    for value in ("", HF_HELPER):  # the empty value drops any other helper
        os.environ[f"GIT_CONFIG_KEY_{count}"] = key
        os.environ[f"GIT_CONFIG_VALUE_{count}"] = value
        count += 1
    os.environ["GIT_CONFIG_COUNT"] = str(count)


def ensure_hf_repository(url: str, resource_group: str | None = None) -> None:
    """Create the dataset repository at ``url``, private and in ``resource_group`` if given,
    unless it exists already; an existing repository is left as it is."""
    parts = urlsplit(url)
    api = f"{parts.scheme}://{parts.netloc}/api"
    namespace, name = parts.path.strip("/").split("/")[-2:]
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise RemoteError(f"{url} needs HF_TOKEN")

    def call(path: str, body: dict | None = None) -> int:
        request = Request(
            f"{api}/{path}", data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "User-Agent": "faire"})
        try:
            with urlopen(request, timeout=60) as response:
                return response.status
        except HTTPError as exc:
            logger.debug("Hugging Face answered %s for %s: %s", exc.code, url, exc)
            if exc.code in (404, 409):
                return exc.code
            raise RemoteError(f"Hugging Face refused {url}: {exc.code} {exc.reason}") from exc
        except URLError as exc:
            raise RemoteError(f"cannot reach {url}: {exc.reason}") from exc

    if call(f"datasets/{namespace}/{name}") == 404:
        body = {"type": "dataset", "organization": namespace, "name": name, "private": True}
        if resource_group:
            body["resourceGroupId"] = resource_group
        call("repos/create", body)  # 409: created meanwhile
    elif resource_group:
        logger.info("%s exists: left as it is, not moved to resource group %s",
                    url, resource_group)


def _fetch_branches(ds: Dataset, name: str) -> None:
    ds.config.set(f"remote.{name}.fetch", f"+refs/heads/*:refs/remotes/{name}/*",
                  scope="local")


def replaceable(ds: Dataset, name: str, refs: list[str]) -> list[str]:
    """Push options replacing ``main`` where it only holds the commit Hugging Face created
    the repository with; other histories are never overwritten."""
    if not any(r.split(":")[-1] in ("main", "refs/heads/main") for r in refs):
        return []
    if not ds.repo.call_git(["ls-remote", name, "refs/heads/main"]).strip():
        return []
    ds.repo.call_git(["fetch", "-q", name, "refs/heads/main"])
    head = ds.repo.call_git(["rev-parse", "FETCH_HEAD"]).strip()
    message = ds.repo.call_git(["log", "--format=%s%x00%P", head]).strip("\n").split("\0")
    files = ds.repo.call_git(["ls-tree", "-r", "--name-only", head]).splitlines()
    if message != ["initial commit", ""] or not set(files) <= HF_INITIAL:
        return []
    return [f"--force-with-lease=refs/heads/main:{head}"]


def push_mirrors(ds: Dataset, name: str, refs: list[str]) -> None:
    """Push the LFS mirror of each branch among the pushed ``refs``."""
    for ref in refs:
        source, _, target = ref.partition(":")
        target = target or source
        if target.startswith("refs/tags/"):
            continue
        branch = f"{target.removeprefix('refs/heads/')}-lfs"
        local, remote = MIRRORS + branch, f"refs/heads/{branch}"
        if ds.repo.call_git(["ls-remote", name, remote]).strip():
            ds.repo.call_git(["fetch", "-q", name, f"+{remote}:{local}"])
        lfsmirror.update(ds, source, name, local)
        ds.repo.call_git(["push", "-q", "--no-verify", name, f"{local}:{remote}"])


def enforced(wanted: str) -> str:
    """A distribution's ``wanted``, never matching files stored inside an archive."""
    return f"({wanted}) and not copies={ARCHIVE_GROUP}:1"


def enforce_wanted(ds: Dataset, spec: RemoteSpec) -> None:
    """Set the remote's preferred content to the enforced ``wanted`` of its distribution."""
    target = content_target(ds, spec.name)
    if _git_only(ds, target):
        return
    wanted = enforced(spec.wanted)
    if ds.repo.get_preferred_content("wanted", target) != wanted:
        ds.repo.set_preferred_content("wanted", wanted, remote=target)


def _s3_storage(ds: Dataset, name: str, url: str) -> None:
    """Content-only S3 special remote: enabled if known to git-annex, else initialised."""
    if name in special_names(ds):
        if name not in ds.repo.get_remotes():
            ds.repo.enable_remote(name)
    else:
        ds.repo.call_annex(s3_initremote(name, url))


def verify(ds: Dataset, name: str) -> None:
    """Confirm a special remote's configuration as safe to git-annex.

    Recent git-annex refuses to write to a special remote enabled in a fresh clone until it is
    verified. faire does this only for the remotes it created from the ma-DMP, whose
    configuration comes from the dataset's (protected) git-annex branch.
    """
    try:
        out = ds.repo.call_annex(["verifyremote", name])
    except Exception as exc:  # unknown command (older git-annex): nothing to verify
        logger.debug("verifyremote %s failed: %s", name, exc)
        out = str(exc)
    found = re.search(r"--safe (\S+)", out)
    if found:
        ds.repo.call_annex(["verifyremote", name, "--safe", found.group(1)])


STAGE_PREFIXES = ("collection-", "accepted-", "release-")


def verify_all(ds: Dataset) -> None:
    """Verify every special remote faire created (named after its stage).

    git-annex refuses writes in a repository where any auto-enabled special remote is
    unverified, so this is needed before any transfer from a fresh clone.
    """
    for name in sorted(special_names(ds)):
        if name and name.startswith(STAGE_PREFIXES):
            verify(ds, name)
