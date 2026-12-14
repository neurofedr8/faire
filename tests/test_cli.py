import pytest
from click.testing import CliRunner

from faire.cli import main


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
