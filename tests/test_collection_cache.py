"""Collections read from a local RIA store (FAIRE_COLLECTION_CACHE)."""

import logging
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest
from datalad.api import Dataset, clone, create

from conftest import collection
from faire.containers import CACHE_ENV, Collection, install, install_cached

IMAGE = "code/containers/images/tool-1.0.sif"


def fill(store: Path, source: str, tmp: Path, data: bool = True) -> str:
    """Push ``source`` (a collection) to the RIA store ``store``; return its dataset id."""
    work = clone(source=source, path=str(tmp / "fill"), result_renderer="disabled")
    if data:
        work.get(".", result_renderer="disabled")
    work.create_sibling_ria(f"ria+file://{store}", name="cache", new_store_ok=True,
                            result_renderer="disabled")
    work.push(to="cache", data="anything" if data else "nothing", result_renderer="disabled")
    return work.id


@contextmanager
def read_only(store: Path):
    subprocess.run(["chmod", "-R", "a-w", str(store)], check=True)
    try:
        yield
    finally:
        subprocess.run(["chmod", "-R", "u+w", str(store)], check=True)


def snapshot(store: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.lstat().st_size, p.lstat().st_mtime_ns) for p in store.rglob("*")}


def consumer(tmp: Path, col: str, revision: str = "v1") -> Dataset:
    """A clone of a dataset using collection ``col``, the collection not installed."""
    ds = create(path=str(tmp / "ds"), result_renderer="disabled")
    for key, value in (("url", col), ("path", "code/containers"), ("revision", revision)):
        ds.config.set(f"faire.collection.tools.{key}", value, scope="branch")
    install(ds, Collection("tools", col, "code/containers", revision))
    ds.save(result_renderer="disabled")
    return clone(source=ds.path, path=str(tmp / "consumer"), result_renderer="disabled")


@pytest.fixture
def cache(tmp_path, monkeypatch):
    store = tmp_path / "store"
    monkeypatch.setenv(CACHE_ENV, f"ria+file://{store}")
    return store


def test_image_from_read_only_cache(tmp_path, cache):
    col = collection(tmp_path / "col")
    dataset_id = fill(cache, col, tmp_path)
    ds = consumer(tmp_path, col)
    before = snapshot(cache)
    with read_only(cache):
        install_cached(ds, [IMAGE])
        assert (Path(ds.path) / IMAGE).read_bytes() == b"\0image"
        objects = Path(ds.path) / "code/containers/.git/annex/objects"
        assert objects.is_symlink()
        assert str(objects.resolve()).startswith(str(cache / dataset_id[:3]))
        statuses = [r["status"] for r in ds.get(IMAGE, result_renderer="disabled")]
        assert set(statuses) == {"notneeded"}
    assert snapshot(cache) == before
    assert ds.repo.call_git(["status", "--porcelain"]).strip() == ""


def test_input_inside_collection(tmp_path, cache):
    col = collection(tmp_path / "col")
    fill(cache, col, tmp_path)
    ds = consumer(tmp_path, col)
    with read_only(cache):
        install_cached(ds, ["code/containers/images/**"])
    assert (Path(ds.path) / IMAGE).read_bytes() == b"\0image"


def test_stale_cache_falls_back(tmp_path, cache, caplog):
    col = collection(tmp_path / "col")
    fill(cache, col, tmp_path)
    newer = Dataset(col)
    (Path(col) / "images" / "tool-2.0.sif").write_bytes(b"\0image2")
    newer.save(result_renderer="disabled")
    newer.repo.call_git(["tag", "v2"])
    ds = consumer(tmp_path, col, "v2")  # records a commit the store lacks
    with read_only(cache), caplog.at_level(logging.WARNING, logger="faire.containers"):
        install_cached(ds, [IMAGE])
    assert "not in the store" in caplog.text and "tools" in caplog.text
    assert not (Path(ds.path) / "code/containers/.git").exists()
    # the usual retrieval installs it online
    ds.get(IMAGE, result_renderer="disabled")
    assert (Path(ds.path) / IMAGE).read_bytes() == b"\0image"


def test_content_missing_falls_back(tmp_path, cache, caplog):
    col = collection(tmp_path / "col")
    fill(cache, col, tmp_path, data=False)
    ds = consumer(tmp_path, col)
    with caplog.at_level(logging.WARNING, logger="faire.containers"):
        install_cached(ds, [IMAGE])
    assert f"files not in the store: {IMAGE}" in caplog.text
    assert not (Path(ds.path) / "code/containers/.git").exists()


def test_no_cache_does_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv(CACHE_ENV, raising=False)
    col = collection(tmp_path / "col")
    ds = consumer(tmp_path, col)
    install_cached(ds, [IMAGE])
    assert not (Path(ds.path) / "code/containers/.git").exists()
    assert os.environ.get(CACHE_ENV) is None


def test_task_runs_from_cache(tmp_path_factory, reference, templates_root, monkeypatch):
    from conftest import make_env, reference_doc, write_doc
    from faire import tasks as T
    from faire.plan import Plan
    from faire.project import Project
    from test_tasks import session

    tmp = tmp_path_factory.mktemp("cachetask")
    env = make_env(tmp, templates_root)
    doc = reference_doc(env, reference)
    project = Project(Plan.from_document(doc), write_doc(tmp / "dmp.json", doc), tmp / "w")
    project.init()

    store = tmp / "store"
    fill(store, reference.collection, tmp)
    monkeypatch.setenv(CACHE_ENV, f"ria+file://{store}")
    ds = session(project, tmp, "01")
    task = "convert:subject-01_session-a"
    with read_only(store):
        assert T.run_task(ds, task, push=False) == "ran"
    assert (Path(ds.path) / "code/containers/.git/annex/objects").is_symlink()
    # the run record and the recorded collection commit are as without a cache
    assert "code/containers" not in ds.repo.call_git(["diff", "--name-only", "HEAD~1", "HEAD"])
    assert '"cmd"' in ds.repo.call_git(["log", "-1", "--format=%B"])
    assert ds.repo.call_git(["status", "--porcelain"]).strip() == ""


# -- filling ---------------------------------------------------------------------------------

CACHED_TEMPLATE = {
    "copier.yml": ("collection_url:\n  type: str\n  default: ''\n"
                   "revision:\n  type: str\n  default: v1\n"
                   "image:\n  type: str\n  default: tool-1.0.sif\n"
                   "_answers_file: .copier-answers.yml\n"),
    "{{ _copier_conf.answers_file }}.jinja": "{{ _copier_answers|to_nice_yaml }}",
    ".datalad/config.jinja": (
        '[faire "collection.tools"]\n'
        "\turl = {{ collection_url }}\n"
        "\tpath = code/containers\n"
        "\trevision = {{ revision }}\n"
        '[datalad "containers.tool"]\n'
        "\timage = code/containers/images/{{ image }}\n"
        "\tcmdexec = {img} {cmd}\n"
        "\tfaire-sourcedata = .\n"
        "\tfaire-input = code/containers/tpl/**\n"
        "\tfaire-input = code/containers/{subject}/x\n"
        "\tfaire-input = sub-{subject}/**\n"
    ),
}


@pytest.fixture
def tools(tmp_path):
    """A collection with an image and a template file at v1, a second image at v2."""
    path = tmp_path / "tools"
    collection(path)
    ds = Dataset(path)
    (path / "tpl").mkdir()
    (path / "tpl" / "space.nii").write_bytes(b"\0space")
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["tag", "-f", "v1"])
    (path / "images" / "tool-2.0.sif").write_bytes(b"\0image2")
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["tag", "v2"])
    return str(path)


def study(env, tools, tpl, **data):
    from conftest import by_id
    from faire.plan import Plan

    doc = env.doc()
    for ident in ("bids", "fmriprep"):
        by_id(doc, ident)["faire"]["template"] = {
            "repository": tpl, "version": "v0.1.0",
            "data": {"collection_url": tools, **data}}
    return Plan.from_document(doc)


@pytest.fixture
def cached_tpl(tmp_path):
    from conftest import git_template

    return git_template(tmp_path / "cached-tpl", CACHED_TEMPLATE)


def test_needs_from_rendered_templates(env, tools, cached_tpl):
    from faire.cache import needs

    assert needs(study(env, tools, cached_tpl)) == {
        tools: {"v1": {"images/tool-1.0.sif", "tpl/**"}}}


def objects(store: Path) -> set[str]:
    return {p.name for p in store.rglob("annex/objects/**/*") if p.is_file()}


def test_fill_bump_and_nothing_new(env, tools, cached_tpl, tmp_path):
    from faire.cache import fill

    store = tmp_path / "store"
    url = f"ria+file://{store}"
    assert fill(study(env, tools, cached_tpl), url) == [
        f"{tools} v1: 2 of 2 files added"]
    first = objects(store)
    assert len(first) == 2
    # unchanged ma-DMP: no transfer, store unchanged
    before = snapshot(store)
    assert fill(study(env, tools, cached_tpl), url) == [f"{tools} v1: 0 of 2 files added"]
    assert {k: v for k, v in snapshot(store).items() if "annex/objects" in k} == {
        k: v for k, v in before.items() if "annex/objects" in k}
    # a newer pinned revision: its image is added, the previous ones stay
    lines = fill(study(env, tools, cached_tpl, revision="v2", image="tool-2.0.sif"), url)
    assert lines == [f"{tools} v2: 1 of 2 files added"]
    assert first < objects(store)
    tags = Dataset(tools).repo.call_git(["tag"]).split()
    entry = next(p for p in store.glob("*/*") if (p / "annex").is_dir())
    assert subprocess.run(["git", "-C", str(entry), "tag"], capture_output=True,
                          text=True).stdout.split() == tags


def test_fill_after_an_interrupted_fill(env, tools, cached_tpl, tmp_path, monkeypatch):
    from faire.cache import fill

    store = tmp_path / "store"
    monkeypatch.setenv(CACHE_ENV, f"ria+file://{store}")
    fill(study(env, tools, cached_tpl))
    entry = next(p for p in store.glob("*/*") if (p / "annex").is_dir())
    # a fill that stopped before pushing the git-annex branch
    subprocess.run(["git", "-C", str(entry), "branch", "-D", "git-annex"], check=True)
    assert fill(study(env, tools, cached_tpl)) == [f"{tools} v1: 2 of 2 files added"]
    assert subprocess.run(["git", "-C", str(entry), "rev-parse", "-q", "--verify", "git-annex"],
                          capture_output=True).returncode == 0


def test_fill_shared_by_studies(env, tools, cached_tpl, tmp_path, monkeypatch):
    from faire.cache import fill

    store = tmp_path / "store"
    monkeypatch.setenv(CACHE_ENV, f"ria+file://{store}")
    fill(study(env, tools, cached_tpl))
    fill(study(env, tools, cached_tpl, revision="v2", image="tool-2.0.sif"))
    assert len([p for p in store.glob("*/*") if (p / "annex").is_dir()]) == 1
    assert len(objects(store)) == 3  # tool-1.0, space, tool-2.0
    # a job pinned at v2 reads the new image from the store
    ds = consumer(tmp_path, tools, "v2")
    with read_only(store):
        install_cached(ds, ["code/containers/images/tool-2.0.sif"])
    assert (Path(ds.path) / "code/containers/images/tool-2.0.sif").read_bytes() == b"\0image2"


def test_cli_cache(env, tools, cached_tpl, tmp_path, monkeypatch):
    import json

    from click.testing import CliRunner

    from conftest import by_id
    from faire.cli import main

    doc = env.doc()
    by_id(doc, "bids")["faire"]["template"] = {
        "repository": cached_tpl, "version": "v0.1.0", "data": {"collection_url": tools}}
    sup = tmp_path / "sup"
    sup.mkdir()
    (sup / "dmp.json").write_text(json.dumps(doc))
    monkeypatch.delenv(CACHE_ENV, raising=False)
    result = CliRunner().invoke(main, ["cache", "--dataset", str(sup)])
    assert result.exit_code != 0 and CACHE_ENV in result.output
    monkeypatch.setenv(CACHE_ENV, f"ria+file://{tmp_path / 'store'}")
    result = CliRunner().invoke(main, ["cache", "--dataset", str(sup)])
    assert result.exit_code == 0, result.output
    assert "v1: 2 of 2 files added" in result.output


def test_cache_job_planned_on_superdataset_dev():
    import yaml

    from faire import tasks as T

    pipe = T.pipeline(None, "dev", superdataset=True, cache_runner="cache-rw")
    assert ("collection-cache", "faire cache") in pipe.jobs
    rendered = yaml.safe_load(T.render_gitlab(pipe))
    assert rendered["collection-cache"]["script"] == ["faire cache"]
    assert rendered["collection-cache"]["tags"] == ["cache-rw"]
    # no cache runner, or another dataset: no collection-cache job
    assert T.pipeline(None, "dev", superdataset=True).jobs == []
    assert T.pipeline(None, "dev", cache_runner="cache-rw").jobs == []


def test_scheduled_cache_fill_runs_only_the_cache_job(monkeypatch):
    from faire import tasks as T

    monkeypatch.setenv("FAIRE_CACHE", "1")
    pipe = T.pipeline(None, "dev", superdataset=True, sync=True, cache_runner="cache-rw")
    assert pipe.jobs == [("collection-cache", "faire cache")]  # not the sync of a push to dev
    assert pipe.job_runners == {"collection-cache": "cache-rw"}
    # nothing without a cache runner, nor on a dataset that is not the superdataset
    assert T.pipeline(None, "dev", superdataset=True, sync=True).jobs == []
    assert T.pipeline(None, "dev", sync=True, cache_runner="cache-rw").jobs == []
    monkeypatch.delenv("FAIRE_CACHE")
    assert ("sync-accepted", "faire sync --stage accepted") in T.pipeline(
        None, "dev", superdataset=True, sync=True, cache_runner="cache-rw").jobs
