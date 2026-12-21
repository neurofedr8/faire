import copy
import os
from pathlib import Path

import pytest
from datalad.api import Dataset, clone

from conftest import by_id, make_env, reference_doc, write_doc
from faire.distribution import SyncError, release_refs, sync, targets
from faire.plan import Plan
from faire.project import Project
from faire.remotes import RemoteError

RESTRICTED = "not metadata=distribution-restrictions=*"


@pytest.fixture(scope="module")
def setup(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("dist"), templates_root)
    doc = reference_doc(env, reference)
    by_id(doc, "bids")["distribution"] += [
        env.dist("Shared", "accepted", str(env.root / "shared" / "bids"), RESTRICTED),
        env.dist("Archive", "release", f"ria+file://{env.root / 'release-ria'}", RESTRICTED),
        env.dist("Mirror", "release", str(env.root / "mirror" / "rawdata"), RESTRICTED),
    ]
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    # accepted data on dev: one shareable file, one restricted
    ds = clone(source=str(proj.path("rawdata")), path=str(env.root / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", "dev", "refs/remotes/origin/dev"])
    (Path(ds.path) / "data.bin").write_bytes(b"\0shared")
    (Path(ds.path) / "secret.bin").write_bytes(b"\0secret")
    ds.save(result_renderer="disabled")
    ds.repo.call_annex(["metadata", "-s", "distribution-restrictions=sensitive", "secret.bin"])
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "dev", "git-annex"])
    return env, doc, proj, ds


def where(ds: Dataset, path: str) -> set[str]:
    return set(ds.repo.whereis(path))


def uuid(ds: Dataset, remote: str) -> str:
    return ds.config.get(f"remote.{remote}.annex-uuid")


def test_accepted_wanted_and_resumable(setup):
    env, doc, _, ds = setup
    plan = Plan.from_document(doc)
    first = sync(plan, ds, "accepted", ["dev"])
    assert first == ["bids: Shared (accepted-shared): 1 files sent"]
    shared = uuid(ds, "accepted-shared")
    assert shared in where(ds, "data.bin") and shared not in where(ds, "secret.bin")
    # a plain push afterwards honours the wanted expression too
    ds.push(to="accepted-shared", result_renderer="disabled")
    assert shared not in where(ds, "secret.bin")
    assert Dataset(env.root / "shared" / "bids").repo.get_hexsha("dev") == ds.repo.get_hexsha()
    assert sync(plan, ds, "accepted", ["dev"]) == ["bids: Shared (accepted-shared): 0 files sent"]


def test_one_storage_for_two_stages(setup):
    _, doc, _, ds = setup
    doc = copy.deepcopy(doc)
    site = by_id(doc, "bids")["distribution"][0]
    site["faire"] = {"stage": ["collection", "accepted"], "wanted": RESTRICTED}
    by_id(doc, "bids")["distribution"] = [site]
    plan = Plan.from_document(doc)
    assert [t.spec.name for t in targets(plan, ds, "accepted")] == ["collection-site-storage"]
    assert sync(plan, ds, "accepted", ["dev"])[0].startswith(
        "bids: Site storage (collection-site-storage):")
    storage = uuid(ds, "collection-site-storage")
    assert storage in where(ds, "data.bin") and storage not in where(ds, "secret.bin")


def test_release_remotes_created_on_first_use(setup, tmp_path):
    env, doc, _, ds = setup
    plan = Plan.from_document(doc)
    ds.repo.call_git(["tag", "v1.0"])
    lines = sync(plan, ds, "release", release_refs("v1.0"))
    assert lines == ["bids: Archive (release-archive): 1 files sent",
                     "bids: Mirror (release-mirror): 1 files sent"]
    got = clone(source=f"ria+file://{env.root / 'release-ria'}#{ds.id}", path=str(tmp_path / "r"),
                result_renderer="disabled")
    got.get("data.bin", result_renderer="disabled")
    assert (Path(got.path) / "data.bin").read_bytes() == b"\0shared"
    res = got.get("secret.bin", on_failure="ignore", result_renderer="disabled")
    assert [r["status"] for r in res] == ["error"]
    mirror = Dataset(env.root / "mirror" / "rawdata")
    assert "v1.0" in mirror.repo.get_tags()[0]["name"]


def test_missing_credential(setup, monkeypatch):
    env, doc, _, ds = setup
    doc = {**doc}
    by_id(doc, "bids")["distribution"].append(
        env.dist("GIN", "release", "ssh://git@gin.g-node.org/lab/studyx.rawdata.git", RESTRICTED))
    monkeypatch.delenv("DATALAD_CREDENTIAL_GIN_TOKEN", raising=False)
    remotes_before = set(ds.repo.get_remotes())
    with pytest.raises(SyncError, match="'GIN' needs DATALAD_CREDENTIAL_GIN_TOKEN"):
        sync(Plan.from_document(doc), ds, "release", ["dev"], only=None)
    assert set(ds.repo.get_remotes()) == remotes_before
    by_id(doc, "bids")["distribution"].pop()


@pytest.mark.parametrize("absent", ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"])
def test_missing_s3_credential(setup, monkeypatch, absent):
    env, doc, _, ds = setup
    url = "datalad-annex::?type=S3&encryption=none&bucket=studyx&fileprefix=rawbids/"
    by_id(doc, "bids")["distribution"].append(env.dist("Lab S3", "release", url, RESTRICTED))
    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(variable, "x")
    monkeypatch.delenv(absent)
    remotes_before = set(ds.repo.get_remotes())
    try:
        with pytest.raises(SyncError, match=f"'Lab S3' needs {absent}"):
            sync(Plan.from_document(doc), ds, "release", ["dev"], only="Lab S3")
        assert set(ds.repo.get_remotes()) == remotes_before
    finally:
        by_id(doc, "bids")["distribution"].pop()


def test_s3_credentials_per_distribution(monkeypatch):
    from faire import remotes

    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("SENSITIVE_ACCESS_KEY_ID", "sk")
    monkeypatch.setenv("SENSITIVE_SECRET_ACCESS_KEY", "ss")
    monkeypatch.setenv("OPEN_ACCESS_KEY_ID", "ok")
    monkeypatch.setenv("OPEN_SECRET_ACCESS_KEY", "os")
    seen = []
    for title in ("Sensitive", "Open"):
        with remotes.s3_credentials(title):
            seen.append((os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"]))
        assert "AWS_ACCESS_KEY_ID" not in os.environ  # restored
    assert seen == [("sk", "ss"), ("ok", "os")]


def test_s3_credentials_fallback_and_half_pair(monkeypatch):
    from faire import remotes

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "dk")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "ds")
    monkeypatch.delenv("SENSITIVE_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("SENSITIVE_ACCESS_KEY_ID", raising=False)
    with remotes.s3_credentials("Sensitive"):
        assert os.environ["AWS_ACCESS_KEY_ID"] == "dk"
    monkeypatch.setenv("SENSITIVE_ACCESS_KEY_ID", "sk")  # half a pair: no fallback
    with pytest.raises(remotes.RemoteError, match="SENSITIVE_SECRET_ACCESS_KEY"):
        with remotes.s3_credentials("Sensitive"):
            pass
    assert os.environ["AWS_ACCESS_KEY_ID"] == "dk"  # restored after the failure


def test_s3_credentials_missing_names_the_title_variable(monkeypatch):
    from faire import remotes

    for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "LAB_S3_ACCESS_KEY_ID",
                     "LAB_S3_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(variable, raising=False)
    assert remotes.s3_pair("Lab S3")[1].startswith("LAB_S3_ACCESS_KEY_ID")


def test_sync_scopes_each_s3_distribution_credentials(monkeypatch):
    from types import SimpleNamespace

    from faire import distribution, remotes

    for title in ("Sensitive", "Open"):
        base = remotes.credential_names(title)
        monkeypatch.setenv(base[0], title[0] + "k")
        monkeypatch.setenv(base[1], title[0] + "s")
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    url = "datalad-annex::?type=S3&encryption=none&bucket=b&fileprefix={}/"
    found = [distribution.Target(t, remotes.RemoteSpec(f"accepted-{t.lower()}", url.format(t),
                                                       "anything", "accepted"))
             for t in ("Sensitive", "Open")]
    seen = []

    class Repo:
        def call_annex(self, args):
            seen.append(os.environ["AWS_ACCESS_KEY_ID"])
            return ""

    ds = SimpleNamespace(repo=Repo(), config=SimpleNamespace(get=lambda key, *a: None))
    monkeypatch.setattr(distribution, "targets", lambda *a, **k: found)
    for name, value in (("verify_all", lambda ds: None), ("status", lambda ds, spec: "ok"),
                        ("content_target", lambda ds, name: name),
                        ("special_names", lambda ds: set()),
                        ("history_mirror", lambda ds, spec: None)):
        monkeypatch.setattr(remotes, name, value)
    distribution.sync(None, ds, "accepted", ["dev"])
    assert seen == ["Sk", "Ok"] and "AWS_ACCESS_KEY_ID" not in os.environ


def test_history_copy_push_uses_the_distribution_credentials(monkeypatch):
    from types import SimpleNamespace

    from faire import distribution, remotes

    base = remotes.credential_names("Open")
    monkeypatch.setenv(base[0], "ok")
    monkeypatch.setenv(base[1], "os")
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    url = "datalad-annex::?type=S3&encryption=none&bucket=b&fileprefix=raw/"
    found = [distribution.Target("Open", remotes.RemoteSpec("accepted-open", url, "x",
                                                            "accepted"))]
    seen = []
    ds = SimpleNamespace(repo=SimpleNamespace(call_annex=lambda args: ""),
                         config=SimpleNamespace(get=lambda key, *a: None))
    monkeypatch.setattr(distribution, "targets", lambda *a, **k: found)
    monkeypatch.setattr(distribution, "push_history",
                        lambda ds, name, refs: seen.append((name, os.environ["AWS_ACCESS_KEY_ID"])))
    for name, value in (("verify_all", lambda ds: None), ("status", lambda ds, spec: "ok"),
                        ("content_target", lambda ds, name: name),
                        ("special_names", lambda ds: set()),
                        ("history_mirror", lambda ds, spec: "accepted-open-git")):
        monkeypatch.setattr(remotes, name, value)
    distribution.sync(None, ds, "accepted", ["dev"])
    assert seen == [("accepted-open-git", "ok")]


def test_failed_history_copy_only_warns(monkeypatch):
    from types import SimpleNamespace

    from faire import distribution, remotes

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "k")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "s")
    url = "datalad-annex::?type=S3&encryption=none&bucket=b&fileprefix=raw/"
    found = [distribution.Target("Open", remotes.RemoteSpec("accepted-open", url, "x",
                                                            "accepted"))]
    sent = []

    class Repo:
        def call_annex(self, args):
            sent.append(args)
            return "copy f (to accepted-open...) ok"

    ds = SimpleNamespace(repo=Repo(), config=SimpleNamespace(get=lambda key, *a: None))

    def refuse(ds, spec):
        raise RemoteError("bucket denies writes")

    monkeypatch.setattr(distribution, "targets", lambda *a, **k: found)
    for name, value in (("verify_all", lambda ds: None), ("status", lambda ds, spec: "ok"),
                        ("content_target", lambda ds, name: name),
                        ("special_names", lambda ds: set()),
                        ("history_mirror", refuse)):
        monkeypatch.setattr(remotes, name, value)
    assert distribution.sync(None, ds, "accepted", ["dev"]) == [
        "None: Open (accepted-open): 1 files sent (history copy failed)"]
    assert sent


def test_unknown_distribution(setup):
    _, doc, _, ds = setup
    with pytest.raises(SyncError, match="no accepted distribution titled 'Nope'"):
        sync(Plan.from_document(doc), ds, "accepted", ["dev"], only="Nope")
