"""Hugging Face distributions, against a git and git-lfs server on loopback."""

import hashlib
import shutil
import subprocess

import pytest
from datalad.api import clone, create

from conftest import by_id, make_env, reference_doc, write_doc
from faire import remotes
from faire.distribution import push_history, release_refs, sync
from faire.plan import Plan
from faire.project import Project
from faire.tasks import publish
from lfs_server import create_repository, serve

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not found")

TOKEN = "hf_test_token"
GROUP = "66980ecfc1e12a49c8f0e42d"


@pytest.fixture
def server(tmp_path, monkeypatch):
    (tmp_path / "server").mkdir()
    server, url, cert = serve(tmp_path / "server", token=TOKEN)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))  # the API's
    # urllib keeps the TLS context of its first request
    monkeypatch.setattr("urllib.request._opener", None)
    monkeypatch.setenv("SYSTEM_CERTIFICATE_PATH", str(cert))  # git-annex's trust store
    monkeypatch.setenv("GIT_SSL_CAINFO", str(cert))
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "annex.security.allowed-ip-addresses")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "127.0.0.1 ::1")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    for n in (1, 2):  # restored after the test: authenticate() adds these
        monkeypatch.delenv(f"GIT_CONFIG_KEY_{n}", raising=False)
        monkeypatch.delenv(f"GIT_CONFIG_VALUE_{n}", raising=False)
    monkeypatch.setenv("HF_TOKEN", TOKEN)
    monkeypatch.setattr(remotes, "is_huggingface", lambda u: u.startswith("https://localhost"))
    server.base = url.removesuffix("/repo.git")
    server.url = f"{server.base}/datasets/lab/repo"
    server.bare = server.repos / "datasets" / "lab" / "repo"
    create_repository(server.bare)
    yield server
    server.shutdown()


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def seed(server, tmp_path, message):
    """The commit a new Hugging Face repository starts with."""
    work = tmp_path / "seed"
    git("init", "-q", "-b", "main", str(work))
    (work / ".gitattributes").write_text("*.zip filter=lfs\n")
    git("-C", str(work), "add", ".")
    git("-C", str(work), "commit", "-qm", message)
    git("-C", str(work), "push", "-q", str(server.bare), "main")
    return git("-C", str(work), "rev-parse", "HEAD").strip()


def released(tmp_path):
    ds = create(tmp_path / "ds", result_renderer="disabled")
    (ds.pathobj / ".gitattributes").write_text("*.bin annex.largefiles=anything\n")
    (ds.pathobj / "data.bin").write_text("payload")
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["tag", "-a", "v1", "-m", "v1"])
    return ds


def fulfil(ds, server):
    """What sync does with one target."""
    spec = remotes.RemoteSpec("release-hub", server.url, "anything", "release")
    remotes.create(ds, spec, storage_only=False)
    ds.repo.call_annex(["copy", "--auto", "--to", spec.name, "."])
    refs = release_refs("v1")
    push_history(ds, spec.name, refs, remotes.replaceable(ds, spec.name, refs))
    remotes.push_mirrors(ds, spec.name, refs)
    return spec


def test_release_replaces_the_initial_commit_and_clones(tmp_path, server):
    seed(server, tmp_path, "initial commit")
    ds = released(tmp_path)

    spec = fulfil(ds, server)
    fulfil(ds, server)  # nothing more to do

    head = ds.repo.get_hexsha("main")
    assert git("-C", str(server.bare), "rev-parse", "main").strip() == head
    digest = hashlib.sha256(b"payload").hexdigest()
    assert digest in git("-C", str(server.bare), "cat-file", "blob", "main-lfs:data.bin")
    assert (server.store / digest).read_text() == "payload"
    assert remotes.status(ds, spec) == "ok"
    assert TOKEN not in (ds.pathobj / ".git" / "config").read_text()
    other = clone(source=server.url, path=tmp_path / "clone", result_renderer="disabled")
    other.get("data.bin", result_renderer="disabled")
    assert (other.pathobj / "data.bin").read_text() == "payload"


def test_other_history_is_not_overwritten(tmp_path, server):
    theirs = seed(server, tmp_path, "their work")
    ds = released(tmp_path)

    with pytest.raises(Exception, match="rejected|failed"):
        fulfil(ds, server)

    assert git("-C", str(server.bare), "rev-parse", "main").strip() == theirs


def test_second_clone_enables_the_remote(tmp_path, server):
    ds = released(tmp_path)
    spec = fulfil(ds, server)
    fresh = clone(source=str(ds.pathobj), path=tmp_path / "ci", result_renderer="disabled")

    remotes.create(fresh, spec, storage_only=False)

    assert remotes.status(fresh, spec) == "ok"
    assert fresh.config.get(f"remote.{spec.name}.url") == server.url


def repository(server, name):
    """The URL of a repository of the server that does not exist yet."""
    return f"{server.base}/datasets/lab/{name}"


def test_publication_and_sync_push_the_mirror(tmp_path, server, reference, templates_root):
    env = make_env(tmp_path / "env", templates_root)
    env.root.mkdir()
    doc = reference_doc(env, reference)
    by_id(doc, "bids")["distribution"] = [
        env.dist("Hub", "collection", repository(server, "work")),
        env.dist("Hub accepted", "accepted", repository(server, "accepted")),
        env.dist("Hub release", "release", repository(server, "release")),
    ]
    plan = Plan.from_document(doc)
    project = Project(plan, write_doc(env.root / "dmp.json", doc), env.root / "w")
    project.init()
    # collection and accepted at init; the release repository waits for a release
    assert server.created == [("work", True), ("accepted", True)]
    ds = clone(source=str(project.path("rawdata")), path=str(env.root / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", "session", "refs/remotes/origin/dev"])
    (ds.pathobj / "data.bin").write_bytes(b"\0session")
    ds.save(result_renderer="disabled")

    publish(ds, "session")
    sync(plan, ds, "accepted", ["session:refs/heads/dev"])
    sync(plan, ds, "release", ["session:refs/heads/main"])

    assert server.created == [("work", True), ("accepted", True), ("release", True)]
    digest = hashlib.sha256(b"\0session").hexdigest()
    for name, branch in (("work", "session"), ("accepted", "dev"), ("release", "main")):
        pointer = git("-C", str(server.repos / "datasets" / "lab" / name), "cat-file", "blob",
                      f"{branch}-lfs:data.bin")
        assert digest in pointer
    assert "session-lfs" not in ds.repo.get_branches()


def test_existing_repository_is_not_created_again(server):
    remotes.ensure_hf_repository(server.url)

    assert server.created == []


def test_repository_created_in_the_resource_group(server):
    server.groups = {GROUP}

    remotes.ensure_hf_repository(f"{server.base}/datasets/lab/new", GROUP)

    assert server.created == [("new", True)]
    assert server.group_of == {"new": GROUP}


def test_existing_repository_stays_outside_the_group(server, caplog):
    server.groups = {GROUP}

    with caplog.at_level("INFO", logger="faire.remotes"):
        remotes.ensure_hf_repository(server.url, GROUP)

    assert server.created == []
    assert "left as it is" in caplog.text


def test_refused_group_fails_and_creates_nothing(server):
    with pytest.raises(remotes.RemoteError, match="refused.*400"):
        remotes.ensure_hf_repository(f"{server.base}/datasets/lab/new", GROUP)

    assert server.created == []
    assert not (server.repos / "datasets" / "lab" / "new").exists()


def test_missing_token(server, monkeypatch):
    monkeypatch.delenv("HF_TOKEN")

    with pytest.raises(remotes.RemoteError, match="HF_TOKEN"):
        remotes.ensure_hf_repository(f"{server.base}/datasets/lab/new")
    assert server.created == []
