"""`faire bootstrap`: a first ma-DMP from a template repository's questions."""

import json

import pytest
import yaml
from click.testing import CliRunner
from datalad.support.gitrepo import GitRepo

from conftest import git_template
from faire.cli import main

COPIER = """\
_subdirectory: "{{ kind }}"
kind:
  type: str
  choices: [dmp]
study:
  type: str
  default: Untitled
broken:
  type: bool
  default: false
"""
DMP = """\
{"dmp": {
  "title": {{ study|tojson }}, "language": "eng",
  "created": "{{ created }}", "modified": "{{ created }}",
  "ethical_issues_exist": "no",
  "dmp_id": {"identifier": "https://example.org/dmp", "type": "url"},
  "contact": {"name": "Ann", "mbox": "ann@example.org",
              "contact_id": {"identifier": "https://example.org/ann", "type": "url"}},
  "faire": {"sample_entities": ["subject"]},
  "dataset": [{
    "title": "Notes", "dataset_id": {"identifier": "notes", "type": "other"},
    "personal_data": "no", "sensitive_data": "no",
    "faire": {"template": {"repository": {{ _copier_answers._src_path|tojson }},
                           "version": "{{ _copier_answers._commit }}"}{% if broken %},
              "path": "no.superdataset"{% endif %}}
  }]
}}
"""


@pytest.fixture
def repository(tmp_path):
    return git_template(tmp_path / "tpl", {"copier.yml": COPIER, "dmp/dmp.json.jinja": DMP})


def bootstrap(*args, **kwargs):
    return CliRunner().invoke(main, ["bootstrap", *map(str, args)], **kwargs)


def test_scripted_run(tmp_path, repository):
    out = tmp_path / "work" / "dmp.json"
    out.parent.mkdir()
    answers = tmp_path / "answers.yml"
    answers.write_text("study: From the file\n")
    result = bootstrap(repository, out, "--data-file", answers, "--defaults")
    assert result.exit_code == 0, result.output
    assert sorted(f.name for f in out.parent.iterdir()) == ["dmp.answers.yml", "dmp.json"]
    dmp = json.loads(out.read_text())["dmp"]
    assert dmp["title"] == "From the file"
    assert dmp["dataset"][0]["faire"]["template"] == {"repository": repository,
                                                    "version": "v0.1.0"}


def test_interactive_run_and_default_file(tmp_path, repository, monkeypatch):
    asked = []

    def prompt(questions, **kwargs):
        name = questions[0]["name"]
        asked.append(name)
        return {name: "Typed" if name == "study" else False}

    monkeypatch.setattr("copier._main.unsafe_prompt", prompt)
    monkeypatch.chdir(tmp_path)
    result = bootstrap(repository)
    assert result.exit_code == 0, result.output
    assert asked == ["study", "broken"]
    assert json.loads((tmp_path / "dmp.json").read_text())["dmp"]["title"] == "Typed"


def test_option_overrides_file_and_ref_selects_version(tmp_path, repository):
    repo = GitRepo(repository)
    (tmp_path / "tpl" / "dmp" / "dmp.json.jinja").write_text(DMP.replace("eng", "fra"))
    repo.call_git(["add", "-A"])
    repo.call_git(["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fra"])
    repo.call_git(["tag", "v0.2.0"])
    answers = tmp_path / "answers.yml"
    answers.write_text("study: From the file\n")
    out = tmp_path / "dmp.json"
    result = bootstrap(repository, out, "--vcs-ref", "v0.1.0", "--data-file", answers,
                       "--data", "study=From the option", "--defaults")
    assert result.exit_code == 0, result.output
    dmp = json.loads(out.read_text())["dmp"]
    assert (dmp["title"], dmp["language"]) == ("From the option", "eng")


def test_existing_file(tmp_path, repository):
    out = tmp_path / "dmp.json"
    out.write_text("mine")
    result = bootstrap(repository, out)
    assert result.exit_code == 1 and "not overwritten" in result.output
    assert out.read_text() == "mine"


@pytest.mark.parametrize("files", [
    {"copier.yml": "kind:\n  type: str\n  choices: [other]\n"},
    {"copier.yml": "_subdirectory: other\n", "other/README.md": "no plan"},
])
def test_no_dmp_template(tmp_path, files):
    out = tmp_path / "dmp.json"
    result = bootstrap(git_template(tmp_path / "tpl", files), out, "--defaults")
    assert result.exit_code == 1 and "'dmp' template" in result.output
    assert not out.exists()


def prompts(monkeypatch, typed):
    """Answer each question from ``typed``, else keep its default; an exception is raised.

    Returns the defaults shown, by question.
    """
    shown = {}

    def prompt(questions, answers=None):
        name = questions[0]["name"]
        shown[name] = questions[0].get("default")
        value = typed.get(name, answers[name])
        if value is KeyboardInterrupt:
            raise KeyboardInterrupt
        return {name: value}

    monkeypatch.setattr("copier._main.unsafe_prompt", prompt)
    return shown


def saved_answers(path):
    return yaml.safe_load(path.with_name("dmp.answers.yml").read_text())


def test_interrupted_and_resumed(tmp_path, repository, monkeypatch):
    out = tmp_path / "dmp.json"
    prompts(monkeypatch, {"study": "Typed", "broken": KeyboardInterrupt})
    result = bootstrap(repository, out)
    assert result.exit_code != 0 and not out.exists()
    assert "run the same command again" in result.output
    assert saved_answers(out) == {"study": "Typed"}

    shown = prompts(monkeypatch, {})
    result = bootstrap(repository, out)
    assert result.exit_code == 0, result.output
    assert shown["study"] == "Typed"
    assert json.loads(out.read_text())["dmp"]["title"] == "Typed"


def test_regenerate_and_change(tmp_path, repository, monkeypatch):
    out = tmp_path / "dmp.json"
    assert bootstrap(repository, out, "--data", "study=First", "--defaults").exit_code == 0
    for extra, title in (((), "First"), (("--data", "study=Given"), "Given")):
        out.unlink()
        assert bootstrap(repository, out, *extra, "--defaults").exit_code == 0
        assert json.loads(out.read_text())["dmp"]["title"] == title
    out.unlink()
    prompts(monkeypatch, {"study": "Edited"})
    assert bootstrap(repository, out).exit_code == 0
    assert saved_answers(out)["study"] == "Edited"


def test_saved_answers_survive_early_interrupt(tmp_path, repository, monkeypatch):
    out = tmp_path / "dmp.json"
    out.with_name("dmp.answers.yml").write_text("study: Kept\nbroken: true\n")
    prompts(monkeypatch, {"study": KeyboardInterrupt})
    assert bootstrap(repository, out).exit_code != 0
    assert saved_answers(out) == {"study": "Kept", "broken": True}


def test_answers_saved_when_rendering_fails(tmp_path):
    repository = git_template(tmp_path / "tpl", {
        "copier.yml": COPIER, "dmp/dmp.json.jinja": "{{ study.missing.attribute }}"})
    out = tmp_path / "dmp.json"
    result = bootstrap(repository, out, "--data", "study=Kept", "--defaults")
    assert result.exit_code == 1 and "answers are in" in result.output
    assert not out.exists() and saved_answers(out)["study"] == "Kept"


def test_saved_answer_no_longer_valid(tmp_path):
    copier_yml = COPIER + """\
size:
  type: str
  choices: [small, large]
  default: small
name:
  type: str
  default: ok
  validator: "{% if name == 'bad' %}refused{% endif %}"
"""
    repository = git_template(tmp_path / "tpl", {"copier.yml": copier_yml,
                                                 "dmp/dmp.json.jinja": DMP})
    out = tmp_path / "dmp.json"
    out.with_name("dmp.answers.yml").write_text("name: bad\nsize: huge\ngone: 1\n")
    result = bootstrap(repository, out, "--defaults")
    assert result.exit_code == 0, result.output
    assert (saved_answers(out)["name"], saved_answers(out)["size"]) == ("ok", "small")


def test_invalid_plan_is_kept(tmp_path, repository):
    out = tmp_path / "dmp.json"
    result = bootstrap(repository, out, "--data", "broken=true", "--defaults")
    assert result.exit_code == 1 and "dmp.dataset" in result.output
    assert out.exists()
