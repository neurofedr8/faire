"""In-memory platform for tests. Repositories are real bare git repositories on disk."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from datalad.runner.exception import CommandError
from datalad.support.gitrepo import GitRepo

from faire.platform import Platform, PlatformError, PullRequest, Repository, RunnerSpec

logger = logging.getLogger("faire.platform.fake")


@dataclass
class FakeRepo:
    repo: Repository
    protected: set[str] = field(default_factory=set)
    merge_policy: bool = False
    default_branch: str | None = None
    unmergeable: set[str] = field(default_factory=set)  # merged only by faire
    variables: dict[str, str] = field(default_factory=dict)
    pull_requests: list[PullRequest] = field(default_factory=list)
    comments: dict[int, tuple[int, str]] = field(default_factory=dict)  # id -> (number, body)
    merged: set[int] = field(default_factory=set)
    approved: dict[int, list[str]] = field(default_factory=dict)
    opened_empty: dict[int, str] = field(default_factory=dict)  # source head, if in target
    closed: set[int] = field(default_factory=set)


class FakePlatform(Platform):
    name = "fake"
    automation = "faire"  # the user faire acts as; its approvals do not count

    def __init__(self, root: str | Path, group: str = "lab/study", subgroups: bool = True):
        super().__init__(group)
        self.root = Path(root)
        self.subgroups = subgroups
        self.repos: dict[str, FakeRepo] = {}
        self.pipelines: list[tuple[str, str, dict[str, str]]] = []
        self.runners: dict[str, tuple[RunnerSpec, str]] = {}  # id -> spec, token
        self.group_variables: dict[str, str] = {}
        self.runners_allowed = True  # False: the token may not create or reset runners

    def get_repository(self, path: str) -> Repository | None:
        entry = self.repos.get(path)
        return entry.repo if entry else None

    def ensure_repository(self, path: str) -> Repository:
        existing = self.get_repository(path)
        if existing:
            return existing
        where = self.root / f"{path}.git"
        where.parent.mkdir(parents=True, exist_ok=True)
        GitRepo(str(where), create=True, bare=True)
        repo = Repository(path, str(where))
        self.repos[path] = FakeRepo(repo)
        return repo

    def list_repositories(self) -> list[Repository]:
        return [e.repo for p, e in self.repos.items() if p.startswith(self.group + "/")]

    def entry(self, repo: Repository) -> FakeRepo:
        try:
            return self.repos[repo.path]
        except KeyError:
            raise PlatformError(f"unknown repository {repo.path!r}") from None

    def protect_branch(self, repo: Repository, pattern: str, mergeable: bool = True) -> None:
        entry = self.entry(repo)
        entry.protected.add(pattern)
        if mergeable:
            entry.unmergeable.discard(pattern)
        else:
            entry.unmergeable.add(pattern)

    def set_default_branch(self, repo: Repository, branch: str) -> None:
        self.entry(repo).default_branch = branch

    def set_merge_policy(self, repo: Repository) -> None:
        self.entry(repo).merge_policy = True

    def set_variable(self, repo: Repository, key: str, value: str) -> None:
        self.entry(repo).variables[key] = value

    def get_variables(self, repo: Repository) -> dict[str, str]:
        return dict(self.entry(repo).variables)

    def ensure_pull_request(
        self, repo: Repository, source: str, target: str, title: str, description: str,
        draft: bool = False,
    ) -> PullRequest:
        entry = self.entry(repo)
        for pr in self.open_pull_requests(repo):
            if (pr.source, pr.target) == (source, target):
                return pr
        number = len(entry.pull_requests) + 1
        pr = PullRequest(number, source, target, title, description, draft,
                         f"fake://{repo.path}/pr/{number}")
        entry.pull_requests.append(pr)
        if self._contains(repo, target, source):  # nothing to merge yet
            entry.opened_empty[number] = self._head(repo, source)
        return pr

    def open_pull_requests(self, repo: Repository) -> list[PullRequest]:
        entry = self.entry(repo)
        for pr in entry.pull_requests:  # like a forge: merged once the target contains it
            if (pr.number not in entry.merged and pr.number not in entry.closed
                    and entry.opened_empty.get(pr.number) != self._head(repo, pr.source)
                    and self._contains(repo, pr.target, pr.source)):
                entry.merged.add(pr.number)
        return [pr for pr in entry.pull_requests
                if pr.number not in entry.merged and pr.number not in entry.closed]

    @staticmethod
    def _head(repo: Repository, branch: str) -> str | None:
        try:
            return GitRepo(repo.url).call_git(["rev-parse", f"refs/heads/{branch}"]).strip()
        except CommandError as exc:
            logger.debug("no branch %s: %s", branch, exc)
            return None

    @staticmethod
    def _contains(repo: Repository, target: str, source: str) -> bool:
        try:
            git = GitRepo(repo.url)
            git.call_git(["merge-base", "--is-ancestor", f"refs/heads/{source}",
                          f"refs/heads/{target}"])
            return True
        except CommandError as exc:
            logger.debug("%s is not merged into %s: %s", source, target, exc)
            return False

    def close_pull_request(self, repo: Repository, number: int) -> None:
        self.entry(repo).closed.add(number)

    def comment(self, repo: Repository, number: int, body: str) -> int:
        comments = self.entry(repo).comments
        cid = max(comments, default=0) + 1
        comments[cid] = (number, body)
        return cid

    def comments(self, repo: Repository, number: int) -> list[tuple[int, str]]:
        return [(cid, body) for cid, (n, body) in self.entry(repo).comments.items()
                if n == number]

    def edit_comment(self, repo: Repository, number: int, comment_id: int, body: str) -> None:
        comments = self.entry(repo).comments
        if comment_id not in comments:
            raise PlatformError(f"no comment {comment_id}")
        comments[comment_id] = (number, body)

    def delete_comment(self, repo: Repository, number: int, comment_id: int) -> None:
        self.entry(repo).comments.pop(comment_id, None)

    def delete_branch(self, repo: Repository, branch: str) -> None:
        self.open_pull_requests(repo)  # a forge records merges before the branch goes
        GitRepo(self.entry(repo).repo.url).call_git(["update-ref", "-d", f"refs/heads/{branch}"])

    def approvers(self, repo: Repository, number: int) -> list[str]:
        return [u for u in self.entry(repo).approved.get(number, []) if u != self.automation]

    def approve(self, repo: Repository, number: int, user: str) -> None:
        """What a reviewer does on the platform."""
        self.entry(repo).approved.setdefault(number, []).append(user)

    def get_group_variables(self) -> dict[str, str]:
        return dict(self.group_variables)

    def set_group_variable(self, key: str, value: str) -> None:
        if not self.runners_allowed:
            raise PlatformError(f"fake: not allowed to set the variable {key}: needs the Owner "
                                "role on the group")
        self.group_variables[key] = value

    def find_runner(self, description: str) -> str | None:
        return next((i for i, (s, _) in self.runners.items() if s.description == description),
                    None)

    def create_runner(self, spec: RunnerSpec) -> tuple[str, str]:
        if not self.runners_allowed:
            raise PlatformError("fake: not allowed to create a runner: needs the Owner role "
                                "on the group and the `create_runner` token scope")
        ident = str(len(self.runners) + 1)
        self.runners[ident] = (spec, f"glrt-{ident}-1")
        return ident, self.runners[ident][1]

    def reset_runner_token(self, runner_id: str) -> str:
        if not self.runners_allowed:
            raise PlatformError("fake: not allowed to reset the token of a runner: needs the "
                                "`manage_runner` token scope")
        spec, token = self.runners[runner_id]
        number = int(token.rsplit("-", 1)[1]) + 1
        self.runners[runner_id] = (spec, f"glrt-{runner_id}-{number}")
        return self.runners[runner_id][1]

    def start_pipeline(self, repo: Repository, ref: str, variables: dict[str, str]) -> str:
        self.entry(repo)
        self.pipelines.append((repo.path, ref, dict(variables)))
        return str(len(self.pipelines))
