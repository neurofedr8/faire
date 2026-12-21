"""GitLab implementation of the platform interface, on python-gitlab."""

from __future__ import annotations

import logging
import time
from typing import Any

import gitlab
from gitlab import exceptions as gle

from faire.platform import (
    Platform,
    PlatformError,
    PullRequest,
    Repository,
    RunnerSpec,
    credentials,
)

logger = logging.getLogger("faire.platform.gitlab")

MAINTAINER = 40  # GitLab access levels
NO_ACCESS = 0


class GitLabPlatform(Platform):
    name = "gitlab"

    def __init__(self, url: str, token: str, group: str, session: Any = None):
        super().__init__(group)
        self.url, self._token = url, token
        self.gl = gitlab.Gitlab(url, private_token=token, session=session)

    def git_auth(self):
        return credentials.git_auth(self.url, self._token)

    @staticmethod
    def _wrap(exc: Exception) -> PlatformError:
        return PlatformError(f"GitLab: {exc}")

    def _get(self, manager: Any, path: str) -> Any:
        try:
            return manager.get(path)
        except gle.GitlabGetError as exc:
            logger.debug("GitLab lookup of %s failed: %s", path, exc)
            if exc.response_code == 404:
                return None
            raise self._wrap(exc) from exc

    def _ensure_group(self, path: str) -> Any:
        # Deepest first, and never above the root group: a group access token cannot see
        # the root's parents, so the root must exist and only subgroups are created.
        group = self._get(self.gl.groups, path)
        if group is not None:
            return group
        if path == self.group:
            raise self._no_group(path)
        parent_path, _, name = path.rpartition("/")
        parent = self._ensure_group(parent_path)
        try:
            return self.gl.groups.create({"name": name, "path": name, "parent_id": parent.id})
        except gle.GitlabError as exc:
            if "already been taken" in str(exc):  # by a group hidden from this token
                raise self._no_group(path) from exc
            raise self._wrap(exc) from exc

    @staticmethod
    def _no_group(path: str) -> PlatformError:
        return PlatformError(
            f"GitLab: group {path!r} does not exist or this token has no access to it; "
            "create it and give the token Maintainer access (`api` scope)")

    def get_repository(self, path: str) -> Repository | None:
        project = self._get(self.gl.projects, path)
        return Repository(path, project.http_url_to_repo) if project else None

    def ensure_repository(self, path: str) -> Repository:
        existing = self.get_repository(path)
        if existing:
            return existing
        group_path, name = path.rsplit("/", 1)
        group = self._ensure_group(group_path)
        try:
            project = self.gl.projects.create(
                {"name": name, "path": name, "namespace_id": group.id}
            )
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return Repository(path, project.http_url_to_repo)

    def list_repositories(self) -> list[Repository]:
        group = self._get(self.gl.groups, self.group)
        if group is None:
            return []
        try:
            found = group.projects.list(include_subgroups=True, get_all=True)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return [Repository(p.path_with_namespace, p.http_url_to_repo) for p in found]

    def _project(self, repo: Repository) -> Any:
        project = self._get(self.gl.projects, repo.path)
        if project is None:
            raise PlatformError(f"unknown repository {repo.path!r}")
        return project

    def protect_branch(self, repo: Repository, pattern: str, mergeable: bool = True) -> None:
        project = self._project(repo)
        payload = {"name": pattern, "push_access_level": MAINTAINER,
                   "merge_access_level": MAINTAINER if mergeable else NO_ACCESS,
                   "allow_force_push": False}
        for attempt in range(5):  # GitLab protects the first pushed branch itself, shortly after
            try:
                project.protectedbranches.create(payload)
                return
            except gle.GitlabCreateError as exc:
                logger.debug("GitLab did not protect %r, replacing the protection: %s",
                             pattern, exc)
                if exc.response_code != 409 and "already" not in str(exc.error_message):
                    raise self._wrap(exc) from exc
            try:
                project.protectedbranches.get(pattern).delete()
            except gle.GitlabGetError as exc:
                logger.debug("no protection of %r to delete yet: %s", pattern, exc)
                time.sleep(1)
            if attempt == 4:
                raise PlatformError(f"GitLab: cannot protect {pattern!r} on {repo.path}")

    def set_default_branch(self, repo: Repository, branch: str) -> None:
        project = self._project(repo)
        project.default_branch = branch
        try:
            project.save()
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def set_merge_policy(self, repo: Repository) -> None:
        project = self._project(repo)
        project.only_allow_merge_if_pipeline_succeeds = True
        project.allow_merge_on_skipped_pipeline = False
        project.merge_method = "merge"
        project.squash_option = "never"
        try:
            project.save()
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def set_variable(self, repo: Repository, key: str, value: str) -> None:
        project = self._project(repo)
        try:
            var = self._get(project.variables, key)
            if var is None:
                project.variables.create({"key": key, "value": value})
            else:
                var.value = value
                var.save()
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def get_variables(self, repo: Repository) -> dict[str, str]:
        try:
            return {v.key: v.value for v in self._project(repo).variables.list(get_all=True)}
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def _pr(self, mr: Any) -> PullRequest:
        return PullRequest(mr.iid, mr.source_branch, mr.target_branch, mr.title,
                           mr.description or "", bool(getattr(mr, "draft", False)),
                           getattr(mr, "web_url", ""))

    def ensure_pull_request(
        self, repo: Repository, source: str, target: str, title: str, description: str,
        draft: bool = False,
    ) -> PullRequest:
        project = self._project(repo)
        try:
            found = project.mergerequests.list(state="opened", source_branch=source,
                                               target_branch=target, get_all=True)
            if found:
                return self._pr(found[0])
            title = f"Draft: {title}" if draft else title
            for attempt in range(6):  # a branch pushed a moment ago may not be visible yet
                try:
                    mr = project.mergerequests.create({"source_branch": source,
                                                       "target_branch": target,
                                                       "title": title,
                                                       "description": description})
                    return self._pr(mr)
                except gle.GitlabCreateError as exc:
                    logger.debug("GitLab did not open the merge request, attempt %d: %s",
                                 attempt + 1, exc)
                    if "does not exist" not in str(exc) or attempt == 5:
                        raise
                    time.sleep(2)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        raise PlatformError("unreachable")

    def open_pull_requests(self, repo: Repository) -> list[PullRequest]:
        try:
            found = self._project(repo).mergerequests.list(state="opened", get_all=True)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return [self._pr(mr) for mr in found]

    def close_pull_request(self, repo: Repository, number: int) -> None:
        try:
            mr = self._project(repo).mergerequests.get(number)
            mr.state_event = "close"
            mr.save()
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def comment(self, repo: Repository, number: int, body: str) -> int:
        try:
            note = self._project(repo).mergerequests.get(number).notes.create({"body": body})
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return note.id

    def _me(self) -> str:
        if self.gl.user is None:
            self.gl.auth()
        return self.gl.user.username

    def comments(self, repo: Repository, number: int) -> list[tuple[int, str]]:
        try:
            me = self._me()
            notes = self._project(repo).mergerequests.get(number).notes.list(get_all=True)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return [(n.id, n.body) for n in notes
                if not getattr(n, "system", False) and n.author["username"] == me]

    def edit_comment(self, repo: Repository, number: int, comment_id: int, body: str) -> None:
        try:
            mr = self._project(repo).mergerequests.get(number)
            mr.notes.update(comment_id, {"body": body})
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def delete_comment(self, repo: Repository, number: int, comment_id: int) -> None:
        try:
            self._project(repo).mergerequests.get(number).notes.delete(comment_id)
        except gle.GitlabError as exc:
            logger.debug("deleting comment %s failed: %s", comment_id, exc)
            if getattr(exc, "response_code", None) == 404:  # deleted by a concurrent job
                return
            raise self._wrap(exc) from exc

    def delete_branch(self, repo: Repository, branch: str) -> None:
        try:
            self._project(repo).branches.delete(branch)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def approvers(self, repo: Repository, number: int) -> list[str]:
        try:
            state = self._project(repo).mergerequests.get(number).approvals.get()
            if self.gl.user is None:
                self.gl.auth()
            me = self.gl.user.username
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        names = [a["user"]["username"] for a in getattr(state, "approved_by", [])]
        return [n for n in names if n != me]

    def get_group_variables(self) -> dict[str, str]:
        try:
            group = self.gl.groups.get(self.group)
            return {v.key: v.value for v in group.variables.list(get_all=True)}
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc

    def set_group_variable(self, key: str, value: str) -> None:
        try:
            group = self.gl.groups.get(self.group)
            group.variables.create({"key": key, "value": value})
        except gle.GitlabError as exc:
            if getattr(exc, "response_code", None) in (401, 403):
                raise PlatformError(
                    f"GitLab: not allowed to set the variable {key} of {self.group}: this needs "
                    f"the Owner role on the group and a token with the `api` scope ({exc})"
                ) from exc
            raise self._wrap(exc) from exc

    def find_runner(self, description: str) -> str | None:
        try:
            group = self.gl.groups.get(self.group)
            runners = group.runners.list(get_all=True)
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        found = [str(r.id) for r in runners if r.description == description]
        if len(found) > 1:
            raise PlatformError(f"GitLab: {len(found)} runners of {self.group} are described "
                                f"{description!r}")
        return found[0] if found else None

    def create_runner(self, spec: RunnerSpec) -> tuple[str, str]:
        try:
            group = self.gl.groups.get(self.group)
            data = {"runner_type": "group_type", "group_id": group.id,
                    "description": spec.description, "tag_list": list(spec.tags),
                    "run_untagged": spec.run_untagged,
                    "access_level": "ref_protected" if spec.protected else "not_protected"}
            if spec.maximum_timeout is not None:
                data["maximum_timeout"] = spec.maximum_timeout
            made = self.gl.http_post("/user/runners", post_data=data)
        except gle.GitlabAuthenticationError as exc:
            raise self._denied("create", exc) from exc
        except gle.GitlabError as exc:
            if getattr(exc, "response_code", None) in (401, 403):
                raise self._denied("create", exc) from exc
            raise self._wrap(exc) from exc
        return str(made["id"]), made["token"]

    def reset_runner_token(self, runner_id: str) -> str:
        try:
            made = self.gl.http_post(f"/runners/{runner_id}/reset_authentication_token")
        except gle.GitlabError as exc:
            if getattr(exc, "response_code", None) in (401, 403):
                raise self._denied("reset the token of", exc) from exc
            raise self._wrap(exc) from exc
        return made["token"]

    def _denied(self, action: str, exc: Exception) -> PlatformError:
        return PlatformError(
            f"GitLab: not allowed to {action} a runner of {self.group}: this needs the Owner "
            f"role on the group and a token with the `create_runner` (creating) or "
            f"`manage_runner` (resetting a token) scope ({exc})")

    def start_pipeline(self, repo: Repository, ref: str, variables: dict[str, str]) -> str:
        try:
            pipeline = self._project(repo).pipelines.create(
                {"ref": ref, "variables": [{"key": k, "value": v} for k, v in variables.items()]}
            )
        except gle.GitlabError as exc:
            raise self._wrap(exc) from exc
        return str(pipeline.id)
