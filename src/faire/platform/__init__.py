"""Everything faire asks of a DevOps platform, and nothing else.

Supporting another platform means implementing :class:`Platform`.
"""

from __future__ import annotations

import posixpath
from abc import ABC, abstractmethod
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass


class PlatformError(RuntimeError):
    pass


@dataclass(frozen=True)
class Repository:
    path: str  # full path on the platform, e.g. `lab/studyx/derivatives/fmriprep`
    url: str  # where git clones and pushes


@dataclass(frozen=True)
class PullRequest:
    number: int
    source: str
    target: str
    title: str
    description: str
    draft: bool = False
    url: str = ""


@dataclass(frozen=True)
class RunnerSpec:
    """A CI runner of the root group, as the platform keeps it."""

    description: str  # identifies the runner in the group
    tags: tuple[str, ...] = ()
    protected: bool = False  # runs only jobs of protected branches and tags
    run_untagged: bool = False
    maximum_timeout: int | None = None  # longest job it runs, in seconds; None: the default


class Platform(ABC):
    name = "platform"
    #: True when the platform nests groups; otherwise `a/b` is stored as `a.b` under the root group
    subgroups = True

    def __init__(self, group: str):
        self.group = group.strip("/")

    def location(self, logical: str) -> str:
        """Full platform path of the repository at logical path ``logical`` (slash-separated)."""
        if self.subgroups:
            return f"{self.group}/{logical}"
        return f"{self.group}/{logical.replace('/', '.')}"

    def relative_url(self, own: str, target: str) -> str:
        """URL of ``target`` relative to the URL of ``own`` (both logical paths)."""
        return relative_url(self.location(own), self.location(target))

    def git_auth(self) -> AbstractContextManager[None]:
        """Within the block, git authenticates to this platform."""
        return nullcontext()

    @abstractmethod
    def ensure_repository(self, path: str) -> Repository:
        """Create the repository and its parent groups if missing; return it."""

    @abstractmethod
    def get_repository(self, path: str) -> Repository | None: ...

    @abstractmethod
    def list_repositories(self) -> list[Repository]:
        """Every repository under the root group, at any depth."""

    @abstractmethod
    def protect_branch(self, repo: Repository, pattern: str, mergeable: bool = True) -> None:
        """Only maintainers (and the automation identity) may push to branches matching
        ``pattern``, and merge pull requests into them unless not ``mergeable`` (faire merges
        those itself); their pipelines see protected CI variables."""

    @abstractmethod
    def set_default_branch(self, repo: Repository, branch: str) -> None:
        """Make ``branch`` (already pushed) the default branch of the repository."""

    @abstractmethod
    def set_merge_policy(self, repo: Repository) -> None:
        """Require a passing pipeline to merge, and allow only merge commits (never squash):
        run records in commits must survive."""

    @abstractmethod
    def set_variable(self, repo: Repository, key: str, value: str) -> None: ...

    @abstractmethod
    def get_variables(self, repo: Repository) -> dict[str, str]: ...

    @abstractmethod
    def ensure_pull_request(
        self, repo: Repository, source: str, target: str, title: str, description: str,
        draft: bool = False,
    ) -> PullRequest:
        """Open a pull request, or return the open one for the same branches."""

    @abstractmethod
    def open_pull_requests(self, repo: Repository) -> list[PullRequest]: ...

    @abstractmethod
    def close_pull_request(self, repo: Repository, number: int) -> None:
        """Close pull request ``number`` without merging it."""

    @abstractmethod
    def comment(self, repo: Repository, number: int, body: str) -> int:
        """Comment on pull request ``number``; return the comment's id."""

    @abstractmethod
    def comments(self, repo: Repository, number: int) -> list[tuple[int, str]]:
        """(id, body) of the automation identity's comments on pull request ``number``."""

    @abstractmethod
    def edit_comment(self, repo: Repository, number: int, comment_id: int, body: str) -> None: ...

    @abstractmethod
    def delete_comment(self, repo: Repository, number: int, comment_id: int) -> None: ...

    @abstractmethod
    def delete_branch(self, repo: Repository, branch: str) -> None:
        """Delete ``branch``, protected or not (git cannot delete protected branches)."""

    @abstractmethod
    def approvers(self, repo: Repository, number: int) -> list[str]:
        """Users who approved pull request ``number``, the automation identity excluded."""

    def find_runner(self, description: str) -> str | None:
        """Identifier of the root group's runner with this description, if any."""
        raise PlatformError(f"{self.name} does not provision runners")

    def create_runner(self, spec: RunnerSpec) -> tuple[str, str]:
        """Create a runner of the root group; return its identifier and authentication token."""
        raise PlatformError(f"{self.name} does not provision runners")

    def reset_runner_token(self, runner_id: str) -> str:
        """Replace the runner's authentication token; return the new one."""
        raise PlatformError(f"{self.name} does not provision runners")

    def get_group_variables(self) -> dict[str, str]:
        """CI variables of the root group."""
        raise PlatformError(f"{self.name} does not manage group variables")

    def set_group_variable(self, key: str, value: str) -> None:
        """Create the CI variable ``key`` of the root group (unprotected, not masked)."""
        raise PlatformError(f"{self.name} does not manage group variables")

    @abstractmethod
    def start_pipeline(self, repo: Repository, ref: str, variables: dict[str, str]) -> str:
        """Start a pipeline on ``ref``; return its identifier."""


def relative_url(own: str, target: str) -> str:
    """Relative submodule URL from repository path ``own`` to repository path ``target``.

    Git resolves a relative submodule URL against the superproject's remote URL taken as a
    directory, so ``../x`` from ``g/a`` is ``g/x``.
    """
    rel = posixpath.relpath(target, own)
    return rel if rel.startswith("..") else f"./{rel}"
