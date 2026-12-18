"""`faire runners`: a host's runner deployment from a template, and its runners on the platform."""

import stat
from types import SimpleNamespace

import pytest
import yaml
from click.testing import CliRunner
from gitlab import exceptions as gle

from conftest import git_template
from faire import cli
from faire.cli import main
from faire.platform import PlatformError, RunnerSpec
from faire.platform.fake import FakePlatform
from faire.platform.gitlab import GitLabPlatform

COPIER = """\
_subdirectory: "{{ kind }}"
kind:
  type: str
  choices: [runners]
host:
  type: str
  default: h1
gitlab_url:
  type: str
  default: https://gitlab.example.org
roles:
  type: str
  default: "git+data"
  choices: ["git", "data", "git+data"]
"""
SPECS = """\
{%- set roles = roles.split('+') %}
{%- if 'git' in roles %}
git:
  description: git@{{ host }}
  tags: [git-only-runner]
{%- endif %}
{%- if 'data' in roles %}
data:
  description: data@{{ host }}
  tags: [faire-runner, extra]
  protected: true
  run_untagged: false
{%- endif %}
"""
CONFIG = """\
{%- for r in roles.split('+') %}
[[runners]]
  name = "{{ r }}"
  url = "{{ gitlab_url }}"
  token = "@TOKEN:{{ r }}@"
  environment = ["AWS_SECRET_ACCESS_KEY=@ENV:FAIRE_TEST_SECRET@"]
{%- endfor %}
"""
COMPOSE = "services:\n  runner:\n    image: gitlab/gitlab-runner\n"


@pytest.fixture
def template(tmp_path):
    return git_template(tmp_path / "tpl", {
        "copier.yml": COPIER, "runners/runners.yml.jinja": SPECS,
        "runners/config.toml.jinja": CONFIG, "runners/compose.yml": COMPOSE})


@pytest.fixture
def platform(tmp_path, monkeypatch):
    fake = FakePlatform(tmp_path / "platform")
    monkeypatch.setattr(cli, "_platform", lambda *args: fake)
    return fake


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("FAIRE_TEST_SECRET", "s3cret")
    for name in ("GIT", "DATA"):
        monkeypatch.delenv(f"FAIRE_RUNNER_TOKEN_{name}", raising=False)


def run(template, directory, *args):
    return CliRunner().invoke(main, ["runners", template, str(directory), "--defaults",
                                     "--platform", "gitlab", *args])


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_selected_role(tmp_path, template, platform):
    out = tmp_path / "host"
    result = run(template, out, "--data", "roles=data")
    assert result.exit_code == 0, result.output
    assert list(yaml.safe_load((out / "runners.yml").read_text())) == ["data"]
    assert (out / "compose.yml").read_text() == COMPOSE
    assert 'token = "@' not in (out / "config.toml").read_text()
    [(spec, _)] = platform.runners.values()
    assert spec == RunnerSpec("data@h1", ("faire-runner", "extra"), True, False)


def test_platform_url_answers_the_question(tmp_path, template, platform):
    out = tmp_path / "host"
    assert run(template, out, "--platform-url", "https://git.lab.org").exit_code == 0
    assert 'url = "https://git.lab.org"' in (out / "config.toml").read_text()
    other = tmp_path / "other"
    assert run(template, other, "--platform-url", "https://git.lab.org",
               "--data", "gitlab_url=https://other.org", "--reset-token").exit_code == 0
    assert 'url = "https://other.org"' in (other / "config.toml").read_text()


def test_first_run_then_second(tmp_path, template, platform):
    out = tmp_path / "host"
    assert run(template, out).exit_code == 0
    assert sorted(s.description for s, _ in platform.runners.values()) == ["data@h1", "git@h1"]
    config = (out / "config.toml").read_text()
    tokens = {t for _, t in platform.runners.values()}
    assert all(t in config for t in tokens) and "s3cret" in config
    assert mode(out / "config.toml") == 0o600 and mode(out / ".faire-runners.json") == 0o600
    assert mode(out / "compose.yml") != 0o600
    assert (out / "runners.yml").is_file() and "roles: git+data" in (
        out / ".copier-answers.yml").read_text()
    assert "s3cret" not in (out / ".copier-answers.yml").read_text()
    # a second run: the same runners and tokens, the rendered files rewritten
    (out / "compose.yml").write_text("edited")
    result = run(template, out)
    assert result.exit_code == 0, result.output
    assert len(platform.runners) == 2 and {t for _, t in platform.runners.values()} == tokens
    assert (out / "config.toml").read_text() == config
    assert (out / "compose.yml").read_text() == COMPOSE
    assert not any(t in result.output for t in tokens) and "s3cret" not in result.output


def test_answers_reused(tmp_path, template, platform):
    out = tmp_path / "host"
    assert run(template, out, "--data", "roles=git", "--data", "host=h2").exit_code == 0
    assert run(template, out).exit_code == 0  # no answers given: those of the first run
    assert [s.description for s, _ in platform.runners.values()] == ["git@h2"]


def test_not_allowed(tmp_path, template, platform):
    platform.runners_allowed = False
    out = tmp_path / "host"
    result = run(template, out)
    assert result.exit_code != 0
    assert "Owner" in result.output and "create_runner" in result.output
    assert not (out / "config.toml").exists()


def test_lost_directory(tmp_path, template, platform):
    assert run(template, tmp_path / "host").exit_code == 0
    old = {i: t for i, (_, t) in platform.runners.items()}
    lost = tmp_path / "other"
    result = run(template, lost)
    assert result.exit_code != 0 and "--reset-token" in result.output
    assert not lost.exists() or not (lost / "config.toml").exists()
    assert len(platform.runners) == 2
    result = run(template, lost, "--reset-token")
    assert result.exit_code == 0, result.output
    assert len(platform.runners) == 2
    assert all(platform.runners[i][1] != t for i, t in old.items())
    config = (lost / "config.toml").read_text()
    assert all(t in config for _, t in platform.runners.values())


def test_given_tokens(tmp_path, template, monkeypatch):
    monkeypatch.setenv("FAIRE_RUNNER_TOKEN_GIT", "glrt-by-hand-1")
    monkeypatch.setenv("FAIRE_RUNNER_TOKEN_DATA", "glrt-by-hand-2")
    monkeypatch.setattr(cli, "_platform", lambda *a: pytest.fail("platform called"))
    out = tmp_path / "host"
    result = CliRunner().invoke(main, ["runners", template, str(out), "--defaults"])
    assert result.exit_code == 0, result.output
    config = (out / "config.toml").read_text()
    assert "glrt-by-hand-1" in config and "glrt-by-hand-2" in config


def test_without_platform_or_tokens(tmp_path, template):
    result = CliRunner().invoke(main, ["runners", template, str(tmp_path / "h"), "--defaults"])
    assert result.exit_code != 0 and "FAIRE_RUNNER_TOKEN_" in result.output


def test_unset_variable(tmp_path, template, platform, monkeypatch):
    monkeypatch.delenv("FAIRE_TEST_SECRET")
    result = run(template, tmp_path / "host")
    assert result.exit_code != 0 and "FAIRE_TEST_SECRET" in result.output
    assert not platform.runners


def test_dry_run(tmp_path, template, platform):
    out = tmp_path / "host"
    result = run(template, out, "--dry-run")
    assert result.exit_code == 0, result.output
    assert "would create runner git" in result.output
    assert "would create runner data" in result.output
    assert not platform.runners and not out.exists()
    run(template, out)
    result = run(template, out, "--dry-run")
    assert "keeps the token of runner git" in result.output and not result.output.count("would")


VARIABLES = "COMMAND_OPTIONS_SBATCH: {{ '--mem 2G' | tojson }}\n"


def test_group_variable_created_not_overwritten(tmp_path, platform):
    tpl = git_template(tmp_path / "tpl", {
        "copier.yml": COPIER, "runners/runners.yml.jinja": SPECS,
        "runners/config.toml.jinja": CONFIG, "runners/group-variables.yml.jinja": VARIABLES})
    dry = run(tpl, tmp_path / "a", "--dry-run")
    assert "would set group variable COMMAND_OPTIONS_SBATCH" in dry.output
    assert not platform.group_variables
    result = run(tpl, tmp_path / "a")
    assert result.exit_code == 0, result.output
    assert platform.group_variables == {"COMMAND_OPTIONS_SBATCH": "--mem 2G"}
    platform.group_variables["COMMAND_OPTIONS_SBATCH"] = "--partition x"
    again = run(tpl, tmp_path / "a")
    assert "keeps group variable COMMAND_OPTIONS_SBATCH (differs" in again.output
    assert platform.group_variables["COMMAND_OPTIONS_SBATCH"] == "--partition x"


def test_group_variable_without_platform(tmp_path, monkeypatch):
    tpl = git_template(tmp_path / "tpl", {
        "copier.yml": COPIER, "runners/runners.yml.jinja": SPECS,
        "runners/config.toml.jinja": CONFIG, "runners/group-variables.yml.jinja": VARIABLES})
    monkeypatch.setenv("FAIRE_RUNNER_TOKEN_GIT", "t1")
    monkeypatch.setenv("FAIRE_RUNNER_TOKEN_DATA", "t2")
    result = CliRunner().invoke(main, ["runners", tpl, str(tmp_path / "o"), "--defaults"])
    assert result.exit_code == 0, result.output
    assert "no platform: set the group variable COMMAND_OPTIONS_SBATCH" in result.output


def test_platform_adapter_fake(tmp_path):
    fake = FakePlatform(tmp_path)
    spec = RunnerSpec("d", ("t",))
    ident, token = fake.create_runner(spec)
    assert fake.find_runner("d") == ident and fake.find_runner("x") is None
    assert fake.reset_runner_token(ident) != token
    fake.runners_allowed = False
    with pytest.raises(PlatformError):
        fake.create_runner(spec)


class Http:
    """Fake `gl`: records the runner calls; `fail` is the status the server answers."""

    def __init__(self, runners=(), fail=None):
        self.calls, self.fail = [], fail
        group = SimpleNamespace(id=7, runners=SimpleNamespace(list=lambda **kw: list(runners)))
        self.groups = SimpleNamespace(get=lambda path: group)

    def http_post(self, path, post_data=None):
        self.calls.append((path, post_data))
        if self.fail:
            raise gle.GitlabHttpError("denied", response_code=self.fail)
        return {"id": 42, "token": "glrt-new"}


def gitlab(http):
    gl = GitLabPlatform("https://gitlab.example.org", "token", "lab/studyx")
    gl.gl = http
    return gl


def test_gitlab_runner_calls():
    http = Http([SimpleNamespace(id=3, description="a"), SimpleNamespace(id=4, description="b")])
    gl = gitlab(http)
    assert gl.find_runner("b") == "4" and gl.find_runner("c") is None
    assert gl.create_runner(RunnerSpec("a", ("x", "y"), True, False)) == ("42", "glrt-new")
    assert http.calls == [("/user/runners", {
        "runner_type": "group_type", "group_id": 7, "description": "a", "tag_list": ["x", "y"],
        "run_untagged": False, "access_level": "ref_protected"})]
    assert gl.reset_runner_token("4") == "glrt-new"
    assert http.calls[-1][0] == "/runners/4/reset_authentication_token"


def test_gitlab_group_variables():
    created = []
    group = SimpleNamespace(variables=SimpleNamespace(
        list=lambda **kw: [SimpleNamespace(key="A", value="1")],
        create=created.append))
    http = SimpleNamespace(groups=SimpleNamespace(get=lambda path: group))
    gl = gitlab(http)
    assert gl.get_group_variables() == {"A": "1"}
    gl.set_group_variable("B", "2")
    assert created == [{"key": "B", "value": "2"}]


def test_gitlab_runner_maximum_timeout():
    http = Http([])
    gitlab(http).create_runner(RunnerSpec("a", ("x",), maximum_timeout=86400))
    assert http.calls[0][1]["maximum_timeout"] == 86400


def test_runners_yml_maximum_timeout(tmp_path):
    from faire.runners import RunnersError, load_specs

    path = tmp_path / "runners.yml"
    path.write_text("a: {description: a@h, tags: [x], maximum_timeout: 86400}\n"
                    "b: {description: b@h, tags: [y]}\n")
    specs = load_specs(path)
    assert specs["a"].maximum_timeout == 86400 and specs["b"].maximum_timeout is None
    path.write_text("a: {description: a@h, tags: [x], maximum_timeout: 14h}\n")
    with pytest.raises(RunnersError, match="maximum_timeout"):
        load_specs(path)


@pytest.mark.parametrize("call", ["create", "reset"])
def test_gitlab_runner_denied(call):
    gl = gitlab(Http(fail=403))
    with pytest.raises(PlatformError, match="Owner.*create_runner.*manage_runner"):
        if call == "create":
            gl.create_runner(RunnerSpec("a"))
        else:
            gl.reset_runner_token("4")


def test_gitlab_duplicate_description():
    http = Http([SimpleNamespace(id=1, description="a"), SimpleNamespace(id=2, description="a")])
    with pytest.raises(PlatformError, match="2 runners"):
        gitlab(http).find_runner("a")
