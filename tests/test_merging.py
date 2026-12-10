"""The TSV and JSON merge drivers."""

from __future__ import annotations

import json
import shutil

import pytest
from datalad.api import create
from datalad.runner.exception import CommandError
from datalad.support.gitrepo import GitRepo

from conftest import REFERENCE
from faire.merging import Conflict, drivers, merge_json, merge_table


def tsv(*rows: str) -> str:
    return "".join(r.replace(" ", "\t") + "\n" for r in rows)


HEAD = "participant_id age sex"


def test_same_row_added_twice():
    merged = merge_table(tsv(HEAD), tsv(HEAD, "sub-01 25 n/a"), tsv(HEAD, "sub-01 25 F"))
    assert merged == tsv(HEAD, "sub-01 25 F")


def test_both_create_the_table():
    merged = merge_table("", tsv("session_id mri", "ses-02 present"),
                         tsv("session_id mri physio", "ses-01 present pending"))
    assert merged == tsv("session_id mri physio", "ses-01 present pending",
                         "ses-02 present n/a")


def test_independent_changes():
    base = tsv(HEAD, "sub-01 n/a F", "sub-02 n/a M", "sub-03 9 M")
    ours = tsv(HEAD, "sub-01 25 F", "sub-02 n/a M", "sub-03 9 M")
    theirs = tsv(HEAD, "sub-01 n/a F", "sub-02 30 M")  # sub-03 deleted
    assert merge_table(base, ours, theirs) == tsv(HEAD, "sub-01 25 F", "sub-02 30 M")


def test_removed_column():
    base = tsv("id a b", "1 x y")
    assert merge_table(base, tsv("id a", "1 x"), tsv("id a b", "1 z y")) == tsv("id a", "1 z")


def test_composite_key():
    base = tsv("name type unit")
    ours, theirs = tsv("name type unit", "a eeg uV"), tsv("name type unit", "a eog mV")
    assert merge_table(base, ours, theirs, ["name", "type"]) == tsv(
        "name type unit", "a eeg uV", "a eog mV")
    with pytest.raises(Conflict, match="type of a"):
        merge_table(base, ours, theirs)


@pytest.mark.parametrize("ours,theirs,message", [
    (tsv(HEAD, "sub-01 25 F"), tsv(HEAD, "sub-01 26 F"), "age of sub-01"),
    (tsv(HEAD, "sub-01 25 F", "sub-01 26 F"), tsv(HEAD, "sub-02 1 F"), "repeats the key"),
    (tsv(HEAD, "sub-01 25"), tsv(HEAD, "sub-02 1 F"), "cells"),
    (tsv("age sex", "25 F"), tsv(HEAD, "sub-02 1 F"), "first column"),
    ("/annex/objects/SHA256E-s1--a\n", "/annex/objects/SHA256E-s1--b\n", "annexed"),
])
def test_table_conflicts(ours, theirs, message):
    with pytest.raises(Conflict, match=message):
        merge_table("", ours, theirs)


def test_deleted_and_changed():
    base = tsv(HEAD, "sub-01 25 F")
    with pytest.raises(Conflict, match="deleted"):
        merge_table(base, tsv(HEAD), tsv(HEAD, "sub-01 26 F"), keep="ours")


@pytest.mark.parametrize("keep,age", [("ours", "25"), ("theirs", "26")])
def test_table_keep(keep, age):
    merged = merge_table(tsv(HEAD), tsv(HEAD, "sub-01 25 n/a"), tsv(HEAD, "sub-01 26 F"),
                         keep=keep)
    assert merged == tsv(HEAD, f"sub-01 {age} F")


def dumps(value) -> str:
    return json.dumps(value)


def test_json_recursion_and_deletion():
    base = {"a": {"x": 1}, "gone": 1}
    merged = merge_json(dumps(base), dumps({"a": {"x": 1, "y": 2}, "gone": 1}),
                        dumps({"a": {"x": 1, "z": 3}}))
    assert json.loads(merged) == {"a": {"x": 1, "y": 2, "z": 3}}


@pytest.mark.parametrize("ours,theirs,message", [
    ({"a": [1, 2]}, {"a": [1, 3]}, "changed a"),
    ({"a": {"b": 1}}, {"a": {"b": True}}, "a.b"),
])
def test_json_conflicts(ours, theirs, message):
    with pytest.raises(Conflict, match=message):
        merge_json("", dumps(ours), dumps(theirs))


@pytest.mark.parametrize("text", ["{", '{"a": 1, "a": 2}'])
def test_json_unparseable(text):
    with pytest.raises(Conflict, match="cannot be parsed"):
        merge_json("{}", text, '{"b": 1}')


def test_json_keep():
    assert json.loads(merge_json("{}", '{"a": 1}', '{"a": 2}', keep="theirs")) == {"a": 2}


@pytest.fixture
def repo(tmp_path):
    ds = create(path=str(tmp_path / "ds"), annex=False, result_renderer="disabled")
    # a module in the dataset must not shadow what the driver imports
    (ds.pathobj / "click.py").write_text("raise SystemExit('shadowed')\n")
    (ds.pathobj / ".gitattributes").write_text(
        "*.tsv merge=faire-tsv\n*.json merge=faire-json\n"
        "/participants.tsv faire-conflict=keep\n")
    ds.save(message="attributes", result_renderer="disabled")
    return ds


def two_branches(ds, files: dict[str, tuple[str, str]]):
    """Commit each file's two versions on two branches; check out the first."""
    start = ds.repo.get_hexsha()
    for number, branch in enumerate(("one", "two")):
        ds.repo.call_git(["checkout", "-q", "-B", branch, start])
        for name, versions in files.items():
            (ds.pathobj / name).write_text(versions[number])
        ds.save(message=branch, result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "one"])


@pytest.mark.parametrize("keep,age", [("ours", "25"), ("theirs", "26")])
def test_git_merge(repo, keep, age):
    two_branches(repo, {
        "participants.tsv": (tsv(HEAD, "sub-01 25 F"), tsv(HEAD, "sub-01 26 F")),
        "a b.json": ('{"x": 1}', '{"y": 2}'),
    })
    with drivers(repo, keep):
        repo.repo.call_git(["merge", "-q", "--no-edit", "two"])
    assert (repo.pathobj / "participants.tsv").read_text() == tsv(HEAD, f"sub-01 {age} F")
    assert json.loads((repo.pathobj / "a b.json").read_text()) == {"x": 1, "y": 2}


@pytest.mark.parametrize("name", ["participants.tsv", "other.tsv"])
def test_git_merge_conflict(repo, name):
    two_branches(repo, {name: (tsv(HEAD, "sub-01 25 F"), tsv(HEAD, "sub-01 26 F"))})
    with drivers(repo), pytest.raises(CommandError):
        repo.repo.call_git(["merge", "-q", "--no-edit", "two"])
    assert "<<<<<<< ours" in (repo.pathobj / name).read_text()


@pytest.mark.parametrize("template", ["base", "standard", "derivative", "toy-standard",
                                      "faire-bids/shared"])
def test_template_attributes(tmp_path, template):
    repo = GitRepo(str(tmp_path), create=True)
    name = "gitattributes" if "/" in template else ".gitattributes"
    if not (REFERENCE / template / name).exists():
        pytest.skip(f"{template} is a separate repository, not checked out here")
    shutil.copy(REFERENCE / template / name, tmp_path / ".gitattributes")

    def attr(attribute, path):
        return repo.call_git(["check-attr", attribute, "--", path]).split(": ")[-1].strip()

    assert attr("merge", "sub-01/sub-01_sessions.tsv") == "faire-tsv"
    assert attr("merge", "participants.tsv") == "faire-tsv"
    assert attr("merge", "sessions.json") == "faire-json"
    assert attr("annex.largefiles", "sessions.json") == "nothing"
    keep = "keep" if template.startswith("faire-bids") else "unspecified"
    assert attr("faire-conflict", "participants.tsv") == keep
