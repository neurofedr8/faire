"""`faire bootstrap`: a first ma-DMP from a template repository's questions."""

import json

import pytest
from click.testing import CliRunner
from copier.errors import CopierAnswersInterrupt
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
    assert list(out.parent.iterdir()) == [out]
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


def test_interrupted(tmp_path, repository, monkeypatch):
    def interrupt(*args, **kwargs):
        raise CopierAnswersInterrupt(None, None, None)

    monkeypatch.setattr("copier._main.unsafe_prompt", interrupt)
    out = tmp_path / "dmp.json"
    result = bootstrap(repository, out)
    assert result.exit_code != 0 and not out.exists()


def test_invalid_plan_is_kept(tmp_path, repository):
    out = tmp_path / "dmp.json"
    result = bootstrap(repository, out, "--data", "broken=true", "--defaults")
    assert result.exit_code == 1 and "dmp.dataset" in result.output
    assert out.exists()
