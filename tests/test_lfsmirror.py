"""The LFS mirror branch, against a git-lfs remote served on loopback."""

import hashlib
import shutil

import pytest
from datalad.api import create

from faire import lfsmirror
from lfs_server import serve

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not found")


@pytest.fixture
def server(tmp_path):
    (tmp_path / "server").mkdir()
    server, url, cert = serve(tmp_path / "server")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SYSTEM_CERTIFICATE_PATH", str(cert))  # git-annex's trust store
        mp.setenv("GIT_CONFIG_KEY_0", "annex.security.allowed-ip-addresses")
        mp.setenv("GIT_CONFIG_VALUE_0", "127.0.0.1 ::1")
        mp.setenv("GIT_CONFIG_COUNT", "1")
        yield url
    server.shutdown()


def make(path, url, backend):
    ds = create(path, result_renderer="disabled")
    (ds.pathobj / ".gitattributes").write_text(f"* annex.backend={backend}\n"
                                               "*.bin annex.largefiles=anything\n")
    ds.save(result_renderer="disabled")
    ds.repo.call_annex(["initremote", "hub", "type=git-lfs", f"url={url}", "encryption=none"])
    return ds


def add(ds, name, content):
    (ds.pathobj / name).write_text(content)
    ds.save(message=f"add {name}", result_renderer="disabled")


def send(ds, *names):
    ds.repo.call_annex(["copy", "--to", "hub", *names])


def show(ds, spec):
    return ds.repo.call_git(["cat-file", "blob", spec])


def pointer(content):
    return ("version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{hashlib.sha256(content.encode()).hexdigest()}\n"
            f"size {len(content)}\n")


def head(ds):
    return ds.repo.get_hexsha("main")


@pytest.mark.parametrize("backend", ["SHA256E", "MD5E"])
def test_held_files_become_pointers(tmp_path, server, backend):
    ds = make(tmp_path / "ds", server, backend)
    add(ds, "a b.bin", "alpha")
    add(ds, "kept.bin", "never sent")
    send(ds, "a b.bin")
    before = head(ds)

    lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")

    assert show(ds, "main-lfs:a b.bin") == pointer("alpha")
    assert "annex" in show(ds, "main-lfs:kept.bin")
    assert "/a[[:space:]]b.bin filter=lfs" in show(ds, "main-lfs:.gitattributes")
    assert head(ds) == before
    trailer = ds.repo.call_git(["log", "-1", "--format=%B", "main-lfs"])
    assert f"Annex-LFS-Mirror-Of: {before}" in trailer


def test_incremental_and_idempotent(tmp_path, server):
    ds = make(tmp_path / "ds", server, "MD5E")
    add(ds, "a.bin", "alpha")
    send(ds, "a.bin")
    first = lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")
    assert lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs") == first

    add(ds, "b.bin", "beta")
    send(ds, "b.bin")
    second = lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")

    assert ds.repo.call_git(["rev-parse", f"{second}^"]).strip() == first
    assert show(ds, "main-lfs:b.bin") == pointer("beta")


def test_content_sent_after_its_commit_was_mirrored(tmp_path, server):
    ds = make(tmp_path / "ds", server, "MD5E")
    add(ds, "late.bin", "late")
    first = lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")
    send(ds, "late.bin")

    second = lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")

    digest = hashlib.sha256(b"late").hexdigest()
    assert show(ds, f"main-lfs:.faire-lfs/{digest}") == pointer("late")
    assert ds.repo.call_git(["rev-parse", f"{second}^"]).strip() == first
    assert lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs") == second

    add(ds, "next.bin", "next")  # the mirror only moves forward
    third = lfsmirror.update(ds, "main", "hub", "refs/heads/main-lfs")
    assert second in ds.repo.call_git(["rev-list", third]).split()
