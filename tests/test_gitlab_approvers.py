"""Approvers of a merge request, faire's own token user excluded (offline)."""

from types import SimpleNamespace

from faire.platform import Repository
from faire.platform.gitlab import GitLabPlatform


def test_token_user_approval_excluded():
    approvals = SimpleNamespace(approved_by=[{"user": {"username": "faire-bot"}},
                                             {"user": {"username": "reviewer"}}])
    mr = SimpleNamespace(approvals=SimpleNamespace(get=lambda: approvals))
    project = SimpleNamespace(mergerequests=SimpleNamespace(get=lambda number: mr))
    gl = GitLabPlatform("https://gitlab.example.org", "token", "lab/study")
    gl.gl = SimpleNamespace(user=SimpleNamespace(username="faire-bot"))
    gl._project = lambda repo: project
    assert gl.approvers(Repository("lab/study/rawdata", ""), 1) == ["reviewer"]
