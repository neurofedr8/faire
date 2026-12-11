import base64
import logging
import os
import shutil
import subprocess
import sys

import pytest
from click.testing import CliRunner
from datalad.api import clone, create
from datalad.log import log_progress

import faire  # noqa: F401  (installs the filters)
from conftest import by_id, make_env, reference_doc, write_doc
from faire import containers
from faire.cli import main
from faire.logs import log_level
from faire.merging import drivers
from faire.plan import Plan
from faire.project import Project
from faire.tasks import publish
from test_huggingface import TOKEN, repository, server  # noqa: F401  (a fixture)
from test_tasks import project, session  # noqa: F401  (a fixture)


@pytest.fixture(autouse=True)
def no_levels(monkeypatch):
    monkeypatch.delenv("FAIRE_LOG_LEVEL", raising=False)
    monkeypatch.delenv("DATALAD_LOG_LEVEL", raising=False)


def levels():
    return tuple(logging.getLogger(n).getEffectiveLevel() for n in ("faire", "datalad"))


def faire_process(*args, **env):
    """``faire`` in a process of its own: DataLad's handler writes to the real stderr."""
    return subprocess.run([sys.executable, "-m", "faire", *args], capture_output=True, text=True,
                          env={**os.environ, **env})


def test_progress_updates_dropped(caplog):
    logger = logging.getLogger("datalad.gitrepo")
    with caplog.at_level(logging.INFO, logger="datalad.gitrepo"):
        log_progress(logger.info, "p", "Start receiving objects", total=10, label="x", unit="")
        log_progress(logger.info, "p", "Receiving objects: 50%", update=5)
        log_progress(logger.info, "p", "Finished receiving objects")
        logger.info("other information")
    assert [r.getMessage() for r in caplog.records] == [
        "Start receiving objects", "Finished receiving objects", "other information"]


@pytest.mark.parametrize("verbosity,env,expected", [
    (1, None, logging.INFO),
    (2, None, logging.DEBUG),
    (0, "debug", logging.DEBUG),
    (0, "8", 8),
    (1, "debug", logging.INFO),  # the flag wins
])
def test_level_of_faire_and_datalad(monkeypatch, verbosity, env, expected):
    if env:
        monkeypatch.setenv("FAIRE_LOG_LEVEL", env)
    before = levels()

    with log_level(verbosity):
        assert levels() == (expected, expected)
        # the processes started inside use the same level
        assert logging.getLevelName(expected) in (os.environ["FAIRE_LOG_LEVEL"].upper(),
                                                  f"Level {os.environ['FAIRE_LOG_LEVEL']}")

    assert levels() == before
    assert os.environ.get("FAIRE_LOG_LEVEL") == env


def test_explicit_datalad_level(monkeypatch):
    monkeypatch.setenv("DATALAD_LOG_LEVEL", "warning")
    datalad = logging.getLogger("datalad")
    monkeypatch.setattr(datalad, "level", logging.WARNING)  # as DataLad sets it at import

    with log_level(2):
        assert levels() == (logging.DEBUG, logging.WARNING)


def test_nothing_set():
    loggers = [logging.getLogger(n) for n in ("faire", "datalad")]
    before = [(lg.level, list(lg.handlers)) for lg in loggers]

    with log_level():
        assert [(lg.level, list(lg.handlers)) for lg in loggers] == before
        assert "FAIRE_LOG_LEVEL" not in os.environ


@pytest.mark.parametrize("value", ["loud", "-1"])
def test_invalid_level(monkeypatch, tmp_path, value):
    monkeypatch.setenv("FAIRE_LOG_LEVEL", value)
    target = tmp_path / "dmp.json"

    result = CliRunner().invoke(main, ["bootstrap", "nowhere", str(target)])

    assert result.exit_code == 2
    assert repr(value) in result.output
    assert not target.exists()


def test_merge_driver_logs_at_the_same_level(tmp_path):
    ds = create(tmp_path / "ds", annex=False, result_renderer="disabled")
    table = ds.pathobj / "t.tsv"
    (ds.pathobj / ".gitattributes").write_text("*.tsv merge=faire-tsv\n")
    table.write_text("id\ta\n")
    ds.save(result_renderer="disabled")
    main_branch = ds.repo.get_active_branch()
    ds.repo.call_git(["checkout", "-q", "-b", "other"])
    table.write_text("id\ta\n1\tx\n")
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", main_branch])
    table.write_text("id\ta\n2\ty\n")
    ds.save(result_renderer="disabled")

    with drivers(ds), log_level(2):
        merge = subprocess.run(["git", "merge", "--no-edit", "other"], cwd=ds.path,
                               capture_output=True, text=True)

    assert merge.returncode == 0, merge.stderr
    assert "[DEBUG]" in merge.stderr


def test_rendered_pipeline_is_unchanged(project, tmp_path):  # noqa: F811
    ds = session(project, tmp_path, "07")
    args = ["plan", "--dataset", ds.path, "--ci-render", "gitlab"]

    quiet, verbose = faire_process(*args), faire_process("-vv", *args)

    assert quiet.returncode == verbose.returncode == 0, verbose.stderr
    assert verbose.stdout == quiet.stdout
    assert "[DEBUG]" in verbose.stderr
    assert "[DEBUG]" not in quiet.stderr


def test_discarded_error_is_logged(tmp_path, caplog):
    ds = create(tmp_path / "ds", result_renderer="disabled")
    col = containers.Collection("tools", "nowhere", "code/containers", "v1")

    with caplog.at_level(logging.DEBUG, logger="faire"):
        found = containers._from_cache(ds, col, "ria+file:///nowhere", tmp_path, [])

    assert found == "not registered in the dataset"
    (message,) = [r.getMessage() for r in caplog.records if r.name == "faire.containers"]
    assert message.startswith("no commit recorded for code/containers: ")
    assert "index out of range" in message


# faire, taking the loopback server for Hugging Face
HF_FAIRE = ("from faire import remotes; from faire.cli import main; "
            "remotes.is_huggingface = lambda u: u.startswith('https://localhost'); main()")


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not found")
def test_token_absent_from_a_debug_run(tmp_path, server, reference, templates_root):  # noqa: F811
    env = make_env(tmp_path / "env", templates_root)
    env.root.mkdir()
    doc = reference_doc(env, reference)
    by_id(doc, "bids")["distribution"] = [
        env.dist("Hub", "collection", repository(server, "work")),
        env.dist("Hub accepted", "accepted", repository(server, "accepted")),
    ]
    dmp = write_doc(env.root / "dmp.json", doc)
    project_ = Project(Plan.from_document(doc), dmp, env.root / "w")
    project_.init()
    ds = clone(source=str(project_.path("rawdata")), path=str(env.root / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", "session", "refs/remotes/origin/dev"])
    (ds.pathobj / "data.bin").write_bytes(b"\0session")
    ds.save(result_renderer="disabled")
    publish(ds, "session")

    run = subprocess.run(
        [sys.executable, "-c", HF_FAIRE, "sync", "--stage", "accepted", "--dmp", str(dmp),
         "--dataset", ds.path, "--ref", "session:refs/heads/dev"],
        capture_output=True, text=True,
        env={**os.environ, "FAIRE_LOG_LEVEL": "8", "GIT_TRACE": "1", "GIT_TRACE_CURL": "1"})

    output = run.stdout + run.stderr
    assert run.returncode == 0, output[-3000:].replace(TOKEN, "<TOKEN>")
    assert "--debug" in output and "Authorization" in output  # git-annex and HTTP were traced
    for secret in (TOKEN, base64.b64encode(f"faire:{TOKEN}".encode()).decode()):
        assert secret not in output
