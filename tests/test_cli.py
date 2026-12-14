import pytest
from click.testing import CliRunner

from faire.cli import main


@pytest.fixture(autouse=True)
def restore_environment():
    """`main` gives git an identity in the environment of the process, in a CI job."""
    import os

    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


def test_help():
    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "DMP" in result.output


@pytest.mark.parametrize("args", [
    ["run", "--task", "update"],
    ["run", "--task", "update", "--no-push"],
    ["run", "--all"],
    ["status"],
    ["mark", "dicoms=missing"],
    ["propose"],
])
def test_ci_job_without_token_fails_at_once(monkeypatch, tmp_path, args):
    """The job's setup removes the job token from origin: without FAIRE_GITLAB_TOKEN git would
    fail later with "unable to get password from user"."""
    monkeypatch.setenv("GITLAB_CI", "true")
    monkeypatch.delenv("FAIRE_GITLAB_TOKEN", raising=False)
    result = CliRunner().invoke(main, [*args, "--dataset", str(tmp_path)])
    assert result.exit_code != 0
    assert "FAIRE_GITLAB_TOKEN is not set in this job" in result.output


@pytest.mark.parametrize("args", [["run", "--all", "--no-push"], ["status", "--no-push"]])
def test_no_push_needs_no_token(monkeypatch, tmp_path, args):
    monkeypatch.setenv("GITLAB_CI", "true")
    monkeypatch.delenv("FAIRE_GITLAB_TOKEN", raising=False)
    result = CliRunner().invoke(main, [*args, "--dataset", str(tmp_path)])
    assert "FAIRE_GITLAB_TOKEN is not set" not in result.output


def test_outside_ci_no_token_is_fine(monkeypatch, tmp_path):
    monkeypatch.delenv("GITLAB_CI", raising=False)
    monkeypatch.delenv("FAIRE_GITLAB_TOKEN", raising=False)
    result = CliRunner().invoke(main, ["run", "--all", "--dataset", str(tmp_path)])
    assert "FAIRE_GITLAB_TOKEN is not set" not in result.output


def _bare_git(monkeypatch, tmp_path):
    """No identity in any configuration, none in the environment."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "none"))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(tmp_path / "none"))
    for role in ("AUTHOR", "COMMITTER"):
        for setting in ("NAME", "EMAIL"):
            monkeypatch.delenv(f"GIT_{role}_{setting}", raising=False)


def test_ci_identity_when_git_has_none(monkeypatch, tmp_path):
    from faire.cli import _ci_identity

    _bare_git(monkeypatch, tmp_path)
    monkeypatch.setenv("CI_SERVER_URL", "https://gitlab.example.org")
    _ci_identity()
    import os
    import subprocess

    assert os.environ["GIT_AUTHOR_NAME"] == os.environ["GIT_COMMITTER_NAME"] == "faire"
    assert os.environ["GIT_AUTHOR_EMAIL"] == "faire@gitlab.example.org"
    # git itself, which `git annex init` and commits use, finds an identity now
    assert subprocess.run(["git", "var", "GIT_COMMITTER_IDENT"], capture_output=True,
                          check=False).returncode == 0


def test_ci_identity_keeps_the_sites(monkeypatch, tmp_path):
    from faire.cli import _ci_identity

    _bare_git(monkeypatch, tmp_path)
    (tmp_path / "gitconfig").write_text("[user]\n\tname = Site\n\temail = ci@site.org\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    _ci_identity()
    import os

    assert "GIT_AUTHOR_NAME" not in os.environ and "GIT_COMMITTER_EMAIL" not in os.environ
