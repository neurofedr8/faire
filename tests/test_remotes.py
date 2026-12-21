import pytest
from datalad.api import clone, create

from faire import remotes
from faire.distribution import push_history
from faire.plan import Distribution, s3_parameters

S3 = "datalad-annex::?type=S3&encryption=none&bucket=studyx{}&host=s3.example.org"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (S3.format(""), "s3"),
        ("datalad-annex::?type=s3&bucket=b&encryption=none", "s3"),
        ("datalad-annex::?type=webdav&url=https://x", "datalad-annex"),
        ("ria+ssh://host/store", "ria"),
        ("ssh://host/path", "plain"),
    ],
)
def test_kind(url, expected):
    assert remotes.kind(url) == expected


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [("", "a_PrismaFit16001/"), ("&fileprefix=dicoms/", "dicoms/a_PrismaFit16001/")],
)
def test_stream_instance_prefix(prefix, expected):
    dist = Distribution("Lab S3", "collection", "anything", S3.format(prefix))
    (spec,) = remotes.specs([dist], instance="a_PrismaFit16001")
    params = s3_parameters(spec.url)
    assert params["fileprefix"] == expected
    assert params["bucket"] == "studyx" and params["host"] == "s3.example.org"


def test_no_instance_keeps_url():
    url = S3.format("&fileprefix=rawbids/")
    (spec,) = remotes.specs([Distribution("Lab S3", "accepted", "anything", url)])
    assert spec.url == url


def test_initremote_arguments():
    args = remotes.s3_initremote("accepted-lab-s3", S3.format("&fileprefix=rawbids/"))
    assert args == ["initremote", "accepted-lab-s3", "type=S3", "encryption=none",
                    "bucket=studyx", "fileprefix=rawbids/", "host=s3.example.org",
                    "autoenable=true"]


def test_multi_stage_remote_named_after_its_earliest_stage():
    dist = Distribution("Site storage", ["accepted", "collection"], "anything", "/srv/store")
    (spec,) = remotes.specs([dist])
    assert spec.name == "collection-site-storage" and spec.stage == "collection"


def test_release_content_beside_history():
    """git-annex allows one special remote per S3 prefix; a release has two (its storage and
    the remote helper's)."""
    url = S3.format("&fileprefix=rawbids/")
    storage = s3_parameters(remotes.s3_release_storage_url(url))
    assert storage["fileprefix"] == "rawbids/annex/"
    assert {k: v for k, v in storage.items() if k != "fileprefix"} == {
        k: v for k, v in s3_parameters(url).items() if k != "fileprefix"}


# A git-annex directory special remote stands in for a bucket: creation, pushes and clones run
# the real code paths, only the S3 transport is not exercised (see the opt-in Silo test).
@pytest.fixture
def bucket(tmp_path, monkeypatch):
    real = remotes.kind
    monkeypatch.setattr(remotes, "kind", lambda url, platform_host=None: (
        "s3" if "type=directory" in url else real(url, platform_host)))
    # a release's content beside its history: a subdirectory, as `annex/` under an S3 prefix
    monkeypatch.setattr(remotes, "s3_release_storage_url", lambda url: (
        url.replace("/bucket&", "/bucket/annex&")))
    path = tmp_path / "bucket"
    (path / "annex").mkdir(parents=True)
    return f"datalad-annex::?type=directory&directory={path}&encryption=none", path


@pytest.fixture
def dataset(tmp_path):
    ds = create(str(tmp_path / "ds"), result_renderer="disabled")
    (tmp_path / "ds" / "data.bin").write_bytes(b"\0" * 1024)
    ds.save(message="data", result_renderer="disabled")
    return ds


def stored(path):
    return [p for p in path.rglob("*") if p.is_file()]


def test_early_stage_s3_is_content_only(dataset, bucket):
    url, path = bucket
    spec = remotes.RemoteSpec("accepted-lab-s3", url, "anything", "accepted")
    remotes.create(dataset, spec, storage_only=True)
    assert "accepted-lab-s3" in remotes.special_names(dataset)
    assert not dataset.config.get("remote.accepted-lab-s3.url")  # history stays elsewhere
    assert remotes.content_target(dataset, spec.name) == spec.name
    assert remotes.status(dataset, spec) == "ok"  # wanted set
    dataset.repo.call_annex(["copy", "--auto", "--to", spec.name, "."])
    assert len(stored(path)) == 1


def test_release_s3_holds_history_and_content(dataset, bucket, tmp_path):
    url, path = bucket
    spec = remotes.RemoteSpec("release-lab-s3", url, "anything", "release")
    remotes.create(dataset, spec, storage_only=False)
    assert remotes.content_target(dataset, spec.name) == "release-lab-s3-storage"
    assert dataset.config.get("remote.release-lab-s3.datalad-publish-depends") == (
        "release-lab-s3-storage")
    dataset.repo.call_annex(["copy", "--auto", "--to", "release-lab-s3-storage", "."])
    assert len(stored(path / "annex")) == 1
    branch = dataset.repo.get_active_branch()
    push_history(dataset, spec.name, [f"refs/heads/{branch}"])

    copy = clone(source=url, path=str(tmp_path / "copy"), result_renderer="disabled")
    assert copy.repo.get_hexsha() == dataset.repo.get_hexsha()
    # unlike S3's bucket and host, a directory remote's path is not recorded in git-annex
    copy.repo.call_annex(["enableremote", "release-lab-s3-storage",
                          f"directory={path / 'annex'}"])
    remotes.verify(copy, "release-lab-s3-storage")  # git-annex asks to confirm in a clone
    copy.get("data.bin", result_renderer="disabled")
    assert (tmp_path / "copy" / "data.bin").read_bytes() == b"\0" * 1024
    # a fresh clone gets the same remotes back without initialising them again
    remotes.create(copy, spec, storage_only=False)
    assert remotes.status(copy, spec) == "ok"


def test_publish_skips_a_store_not_reachable_here(dataset, tmp_path, caplog):
    from faire import tasks

    (tmp_path / "gone").mkdir()
    dataset.repo.call_annex(["initremote", "collection-gone", "type=directory",
                             f"directory={tmp_path / 'gone'}", "encryption=none",
                             "autoenable=false"])
    clone_ = clone(source=dataset.path, path=str(tmp_path / "clone"), result_renderer="disabled")
    (tmp_path / "gone").rmdir()
    assert "collection-gone" in remotes.special_names(clone_)  # known, but not enabled here
    clone_.repo.call_git(["checkout", "-q", "-b", "work"])
    # a directory remote's path is not recorded in git-annex: enabling it needs the path
    with caplog.at_level("WARNING", logger="faire.tasks"):
        tasks.publish(clone_, "work")  # no annexed file changed: nothing is lost
    assert "collection-gone cannot be enabled here" in caplog.text
    (tmp_path / "clone" / "new.bin").write_bytes(b"\1" * 1024)
    clone_.save(message="new", result_renderer="disabled")
    with pytest.raises(tasks.TaskError, match="in no collection remote"):
        tasks.publish(clone_, "work")  # the content would be left in this clone only


def _autoenable(ds, storage):
    (config,) = (c for c in ds.repo.get_special_remotes().values() if c["name"] == storage)
    return config["autoenable"]


def test_stores_of_the_project_are_not_autoenabled(dataset, tmp_path):
    """A store may be a path of some hosts only: clones must not try to enable it."""
    url = f"ria+file://{tmp_path / 'store'}"
    remotes.create(dataset, remotes.RemoteSpec("collection-a", url, "anything", "collection"),
                   storage_only=True)
    remotes.create(dataset, remotes.RemoteSpec("accepted-b", url, "anything", "accepted"),
                   storage_only=False)
    remotes.create(dataset, remotes.RemoteSpec("release-c", url, "anything", "release"),
                   storage_only=True)
    assert _autoenable(dataset, "collection-a") == "false"
    assert _autoenable(dataset, "accepted-b-storage") == "false"
    assert _autoenable(dataset, "release-c") == "true"  # for clones made anywhere
    assert not remotes._autoenable(remotes.RemoteSpec("r", "ria+ssh://h/s", "x", "release"))


@pytest.fixture
def two_stores(dataset, tmp_path):
    """A clone knowing two directory stores, enabled in neither. A directory remote's path is
    not recorded in git-annex, so enabling either in a clone fails without ``directory=``."""
    for name in ("collection-here", "collection-gone"):
        (tmp_path / name).mkdir()
        dataset.repo.call_annex(["initremote", name, "type=directory", "encryption=none",
                                 f"directory={tmp_path / name}", "autoenable=false"])
    clone_ = clone(source=dataset.path, path=str(tmp_path / "clone"), result_renderer="disabled")
    (tmp_path / "collection-gone").rmdir()
    # the path of a directory remote is not recorded in git-annex: enabling needs it
    clone_.config.set("annex.directory-here", "x", scope="local")
    return clone_


def test_enable_wanted_lists(two_stores, monkeypatch, tmp_path):
    ds = two_stores
    monkeypatch.setenv(remotes.ENABLE_ENV, "")
    assert remotes.enable_wanted(ds) == {}  # nothing listed, nothing enabled
    assert ds.repo.get_remotes() == ["origin"]
    monkeypatch.setenv(remotes.ENABLE_ENV, "collection-nothing-like-it other-*")
    assert remotes.enable_wanted(ds) == {}  # a name the dataset lacks is no error
    monkeypatch.setenv(remotes.ENABLE_ENV, "collection-gone")
    with pytest.raises(remotes.RemoteError, match="collection-gone"):
        remotes.enable_wanted(ds)
    monkeypatch.delenv(remotes.ENABLE_ENV)
    failed = remotes.enable_wanted(ds)  # unset: the project's stores, leniently
    assert set(failed) == {"collection-gone", "collection-here"}


def test_enable_wanted_enables_reachable_store(dataset, tmp_path, monkeypatch):
    (tmp_path / "store").mkdir()
    url = f"ria+file://{tmp_path / 'store'}"
    remotes.create(dataset, remotes.RemoteSpec("collection-x", url, "anything", "collection"),
                   storage_only=True)
    clone_ = clone(source=dataset.path, path=str(tmp_path / "c"), result_renderer="disabled")
    assert "collection-x" not in clone_.repo.get_remotes()  # not auto-enabled
    monkeypatch.setenv(remotes.ENABLE_ENV, "collection-*")
    assert remotes.enable_wanted(clone_) == {}
    assert "collection-x" in clone_.repo.get_remotes()


def test_history_copy_in_a_storage_only_store(dataset, tmp_path):
    """A storage-only RIA remote gets a git-only sibling with the history, for when the
    platform is down; none for a release, whose sibling already holds it."""
    from datalad.api import Dataset

    from faire.distribution import push_history

    url = f"ria+file://{tmp_path / 'store'}"
    spec = remotes.RemoteSpec("collection-a", url, "anything", "collection")
    assert remotes.history_mirror(dataset, spec) is None  # no remote yet
    remotes.create(dataset, spec, storage_only=True)
    name = remotes.history_mirror(dataset, spec)
    assert name == "collection-a-git"
    assert remotes.history_mirror(dataset, spec) == name  # idempotent
    assert dataset.config.get(f"remote.{name}.annex-ignore") == "true"
    push_history(dataset, name, [dataset.repo.get_active_branch()])
    stored = next((tmp_path / "store").glob("*/*"))
    assert Dataset(stored).repo.get_hexsha(dataset.repo.get_active_branch()) \
        == dataset.repo.get_hexsha()
    release = remotes.RemoteSpec("release-c", url, "anything", "release")
    remotes.create(dataset, release, storage_only=False)
    assert remotes.history_mirror(dataset, release) is None


def test_history_copy_in_an_s3_bucket(dataset, monkeypatch):
    """A storage-only S3 remote gets a datalad-annex sibling under ``git/`` (below the
    instance's prefix for a stream); none for a release, whose remote holds the history."""
    from faire.plan import s3_parameters

    url = "datalad-annex::?type=S3&encryption=none&bucket=b&fileprefix=raw/"
    spec = remotes.RemoteSpec("accepted-a", url, "anything", "accepted")
    monkeypatch.setattr(remotes, "special_names", lambda ds: set())
    assert remotes.history_mirror(dataset, spec) is None  # no remote yet
    monkeypatch.setattr(remotes, "special_names", lambda ds: {"accepted-a"})
    name = remotes.history_mirror(dataset, spec)
    assert name == "accepted-a-git"
    assert remotes.history_mirror(dataset, spec) == name  # idempotent
    copy = s3_parameters(dataset.config.get(f"remote.{name}.url"))
    assert copy["fileprefix"] == "raw/git/" and copy["bucket"] == "b"
    assert dataset.config.get(f"remote.{name}.annex-ignore") == "true"
    instance = remotes.RemoteSpec("accepted-b", remotes.s3_url_for_instance(url, "scanner"),
                                  "anything", "accepted")
    monkeypatch.setattr(remotes, "special_names", lambda ds: {"accepted-a", "accepted-b"})
    other = remotes.history_mirror(dataset, instance)
    assert s3_parameters(dataset.config.get(f"remote.{other}.url"))["fileprefix"] \
        == "raw/scanner/git/"
    release = remotes.RemoteSpec("release-c", url, "anything", "release")
    monkeypatch.setattr(remotes, "special_names", lambda ds: {"release-c"})
    assert remotes.history_mirror(dataset, release) is None
