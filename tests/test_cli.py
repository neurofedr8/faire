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


def _git_config_env():
    import os

    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    return [(os.environ[f"GIT_CONFIG_KEY_{n}"], os.environ[f"GIT_CONFIG_VALUE_{n}"])
            for n in range(count)]


def test_annex_allowed_ips_reach_git(monkeypatch):
    import subprocess

    monkeypatch.setenv("FAIRE_ANNEX_ALLOWED_IPS", " 10.1.2.3   10.1.2.4 ")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.name")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "kept")
    assert CliRunner().invoke(main, ["status", "--help"]).exit_code == 0
    assert _git_config_env() == [("user.name", "kept"),
                                 ("annex.security.allowed-ip-addresses", "10.1.2.3 10.1.2.4")]
    got = subprocess.run(["git", "config", "--get", "annex.security.allowed-ip-addresses"],
                         capture_output=True, text=True, check=True)
    assert got.stdout.strip() == "10.1.2.3 10.1.2.4"


def test_annex_allowed_ips_unset_changes_nothing(monkeypatch):
    import os

    monkeypatch.delenv("FAIRE_ANNEX_ALLOWED_IPS", raising=False)
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    assert CliRunner().invoke(main, ["status", "--help"]).exit_code == 0
    assert "GIT_CONFIG_COUNT" not in os.environ


def test_annex_allowed_ips_rejects_ranges(monkeypatch):
    monkeypatch.setenv("FAIRE_ANNEX_ALLOWED_IPS", "10.0.0.0/8")
    result = CliRunner().invoke(main, ["status", "--help"])
    assert result.exit_code != 0
    assert "exact IP addresses" in result.output


def test_adopt_source_goes_with_update(tmp_path):
    result = CliRunner().invoke(main, ["run", "--all", "--adopt-source", "sourcedata/a/b",
                                       "--dataset", str(tmp_path)])
    assert result.exit_code != 0
    assert "--adopt-source goes with --task update" in result.output
