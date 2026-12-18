"""`faire index` with sample subdatasets and sample archives."""

import os
import stat
from pathlib import Path

import pytest
from datalad.api import Dataset, clone, create

from conftest import make_env, reference_doc, write_doc
from faire import remotes
from faire.indexing import Indexer, IndexingError
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.project import Project
from faire.state import ensure_subdatasets, fingerprint, present
from test_indexing import received

GROUP = "lab/study"
INSTANCE = "sourcedata/dicoms/a_PrismaFit16001"
SAMPLES = f"{GROUP}/{INSTANCE}-samples"


@pytest.fixture(scope="module")
def study(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("samples"), templates_root)
    doc = reference_doc(env, reference)
    platform = FakePlatform(env.root / "platform", group=GROUP)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc),
                   env.root / "work", platform)
    assert proj.init().differences == []
    return proj, platform


def instance(study) -> Dataset:
    return Dataset(study[0].path(INSTANCE))


def indexer(study, ds=None, **settings) -> Indexer:
    return Indexer(ds or instance(study), platform=study[1], **settings)


def platform_head(platform, path) -> str | None:
    repo = platform.get_repository(path)
    if repo is None:
        return None
    out = Dataset(repo.url).repo.call_git(["for-each-ref", "--format=%(objectname)",
                                           "refs/heads/dev"])
    return out.strip() or None


def storage_uuid(ds: Dataset) -> str:
    return ds.config.get("remote.collection-site-storage.annex-uuid")


def platform_repo(platform) -> str:
    return platform.get_repository(f"{GROUP}/{INSTANCE}").url


def fresh_clone(source: str, path: Path) -> Dataset:
    """A clone getting annexed content only from its special remotes."""
    ds = clone(source=source, path=str(path), result_renderer="disabled")
    ds.config.set("remote.origin.annex-ignore", "true", scope="local")
    for name in sorted(remotes.special_names(ds) - set(ds.repo.get_remotes())):
        if name and name.startswith(remotes.STAGE_PREFIXES):
            ds.repo.enable_remote(name)
    remotes.verify_all(ds)
    return ds


# -- settings ------------------------------------------------------------------------------


def test_settings_from_the_instance(study, tmp_path):
    ds = clone(source=str(instance(study).path), path=str(tmp_path / "c"),
               result_renderer="disabled")
    assert not Indexer(ds).archive and not Indexer(ds).subdatasets
    ds.config.set("faire.index.archive", "true", scope="branch")
    ds.save(message="archive by default", result_renderer="disabled")
    assert Indexer(ds).archive  # template default
    assert not Indexer(ds, archive=False).archive  # flag overrides


# -- sample subdatasets -------------------------------------------------------------------


def test_new_sample(study, tmp_path):
    proj, platform = study
    src = received(tmp_path / "in", ("sub-01_ses-a", "PrismaFit16001"))
    lines = indexer(study, subdatasets=True).index(src)
    assert "committed subject-01_session-a to dicoms/a_PrismaFit16001" in lines
    ds = instance(study)
    entry = ds.repo.call_git(["ls-tree", "HEAD", "sub-01/ses-a"])
    assert entry.startswith("160000 ")
    sub = Dataset(Path(ds.path) / "sub-01" / "ses-a")
    assert (Path(sub.path) / "scan.dat").read_bytes() == b"data of sub-01_ses-a"
    message = ds.repo.call_git(["log", "-1", "--format=%B"])
    assert "faire-entities: subject=01,session=a" in message
    # its own repository, holding the recorded commit, relative URL in .gitmodules
    recorded = entry.split()[2]
    assert platform_head(platform, f"{SAMPLES}/subject-01_session-a") == recorded
    url = ds.repo.call_git(["config", "-f", ".gitmodules", "submodule.sub-01/ses-a.url"])
    assert url.strip() == "../a_PrismaFit16001-samples/subject-01_session-a"
    # content in the collection remote, under the sample's own location
    assert storage_uuid(sub) in sub.repo.whereis("scan.dat")
    assert storage_uuid(sub) != storage_uuid(ds)
    # history pushed: the instance's origin points at the sample
    assert platform_head(platform, f"{GROUP}/{INSTANCE}") == ds.repo.get_hexsha()
    # the plan's inventory ignores sample repositories
    assert proj.init().differences == []


def test_same_sample_again(study, tmp_path):
    _, platform = study
    indexer(study, subdatasets=True).index(
        received(tmp_path / "in1", ("sub-02_ses-a", "PrismaFit16001")))
    # from a fresh clone of the instance, which installs the subdataset
    ds = clone(source=platform.get_repository(f"{GROUP}/{INSTANCE}").url,
               path=str(tmp_path / "c"), result_renderer="disabled")
    src = tmp_path / "in2" / "sub-02_ses-a"
    src.mkdir(parents=True)
    (src / "instrument.txt").write_text("PrismaFit16001\n")
    (src / "more.dat").write_bytes(b"more")
    indexer(study, ds, subdatasets=True).index(src.parent)
    sub = Dataset(Path(ds.path) / "sub-02" / "ses-a")
    files = sub.repo.call_git(["ls-files"]).split()
    assert "scan.dat" in files and "more.dat" in files
    assert platform_head(platform, f"{SAMPLES}/subject-02_session-a") == sub.repo.get_hexsha()


def test_layout_mismatch(study, tmp_path):
    indexer(study, subdatasets=True).index(  # a sample in a subdataset
        received(tmp_path / "in0", ("sub-09_ses-a", "PrismaFit16001")))
    src = received(tmp_path / "in", ("sub-03_ses-a", "PrismaFit16001"))
    indexer(study).index(src)  # files in the instance
    before = instance(study).repo.get_hexsha()
    (src / "sub-03_ses-a" / "new.dat").write_bytes(b"new")
    with pytest.raises(IndexingError, match="without subdatasets"):
        indexer(study, subdatasets=True).index(src)
    with pytest.raises(IndexingError, match="sample subdataset"):
        indexer(study, subdatasets=False).index(
            received(tmp_path / "in2", ("sub-09_ses-a", "PrismaFit16001")))
    assert instance(study).repo.get_hexsha() == before


def test_hosted_in_the_ria_store(study, tmp_path):
    """Without the platform, the RIA collection store hosts the subdataset's history."""
    proj, platform = study
    ds = instance(study)
    Indexer(ds, subdatasets=True).index(
        received(tmp_path / "in", ("sub-04_ses-a", "PrismaFit16001")))
    sub = Dataset(Path(ds.path) / "sub-04" / "ses-a")
    url = ds.repo.call_git(["config", "-f", ".gitmodules", "submodule.sub-04/ses-a.url"])
    assert url.strip() == f"ria+file://{proj.workdir.parent / 'ria'}#{sub.id}"
    assert platform.get_repository(f"{SAMPLES}/subject-04_session-a") is None
    c = fresh_clone(platform_repo(platform), tmp_path / "c")
    c.get("sub-04/ses-a", get_data=False, result_renderer="disabled")
    csub = Dataset(Path(c.path) / "sub-04" / "ses-a")
    assert csub.repo.get_hexsha() == sub.repo.get_hexsha()
    remotes.verify_all(csub)
    assert csub.get("scan.dat", result_renderer="disabled")[0]["status"] in ("ok", "notneeded")


def test_interrupted_run_found_by_alias(study, tmp_path, monkeypatch):
    """A RIA-hosted sample whose instance push failed is found again through its alias."""
    ds = instance(study)
    src = received(tmp_path / "in", ("sub-08_ses-a", "PrismaFit16001"))
    push = Indexer._push_content

    def failing(self, target, specs):
        if target.path == ds.path:
            raise IndexingError("instance storage down")
        return push(self, target, specs)

    monkeypatch.setattr(Indexer, "_push_content", failing)
    before = ds.repo.get_hexsha()
    with pytest.raises(IndexingError, match="instance storage down"):
        Indexer(ds, subdatasets=True).index(src)
    assert ds.repo.get_hexsha() == before
    assert not (Path(ds.path) / "sub-08").exists()
    monkeypatch.undo()
    store = study[0].workdir.parent / "ria"
    alias = store / "alias" / f"{INSTANCE.replace('/', '.')}-samples.subject-08_session-a"
    first = Dataset(alias.resolve()).repo.get_hexsha("dev")
    Indexer(ds, subdatasets=True).index(src)
    sub = Dataset(Path(ds.path) / "sub-08" / "ses-a")
    assert sub.repo.get_hexsha() == first  # the same dataset, nothing new to commit
    assert sub.id in ds.repo.call_git(["config", "-f", ".gitmodules",
                                       "submodule.sub-08/ses-a.url"])


def test_storage_failure_leaves_the_instance(study, tmp_path):
    proj, platform = study
    src = received(tmp_path / "in", ("sub-05_ses-a", "PrismaFit16001"))
    store = proj.workdir.parent / "ria"
    before = instance(study).repo.get_hexsha()
    modes = {}
    for root, _, _ in os.walk(store):  # make the store unwritable, new datasets included
        p = Path(root)
        modes[p] = p.stat().st_mode
    for p in modes:
        p.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with pytest.raises(IndexingError):
            indexer(study, subdatasets=True).index(src)
    finally:
        for p, mode in modes.items():
            p.chmod(mode)
    assert instance(study).repo.get_hexsha() == before
    assert not (Path(instance(study).path) / "sub-05").exists()
    assert platform_head(platform, f"{SAMPLES}/subject-05_session-a") is None


# -- sample archives -----------------------------------------------------------------------


def test_archived_sample(study, tmp_path):
    proj, _ = study
    src = received(tmp_path / "in", ("sub-06_ses-a", "PrismaFit16001"))
    (src / "sub-06_ses-a" / "anat").mkdir()
    (src / "sub-06_ses-a" / "anat" / "t1.dat").write_bytes(b"t1")
    indexer(study, archive=True).index(src)
    ds = instance(study)
    tar = "archives/subject-06_session-a.tar"
    archivist = ds.config.get("remote.archivist.annex-uuid")
    assert storage_uuid(ds) in ds.repo.whereis(tar)
    for member in ("sub-06/ses-a/scan.dat", "sub-06/ses-a/anat/t1.dat"):
        where = ds.repo.whereis(member)
        assert archivist in where and storage_uuid(ds) not in where
    # a fresh clone gets a member out of the tar from the store
    c = fresh_clone(ds.path, tmp_path / "c")
    c.get("sub-06/ses-a/anat/t1.dat", result_renderer="disabled")
    assert (tmp_path / "c" / "sub-06" / "ses-a" / "anat" / "t1.dat").read_bytes() == b"t1"
    # the same files again change nothing
    before = ds.repo.get_hexsha()
    assert not any(line.startswith("committed")
                   for line in indexer(study, archive=True).index(src))
    assert ds.repo.get_hexsha() == before
    # new files of an archived sample are refused
    (src / "sub-06_ses-a" / "late.dat").write_bytes(b"late")
    with pytest.raises(IndexingError, match="--no-archive"):
        indexer(study, archive=True).index(src)
    assert ds.repo.get_hexsha() == before


def test_archived_sample_subdataset(study, tmp_path):
    src = received(tmp_path / "in", ("sub-07_ses-a", "PrismaFit16001"))
    indexer(study, subdatasets=True, archive=True).index(src)
    sub = Dataset(Path(instance(study).path) / "sub-07" / "ses-a")
    tar = "archives/subject-07_session-a.tar"
    assert storage_uuid(sub) in sub.repo.whereis(tar)
    assert storage_uuid(sub) not in sub.repo.whereis("scan.dat")


def test_enforced_wanted_at_another_stage(study, tmp_path):
    ds = instance(study)
    spec = remotes.RemoteSpec("accepted-shared", str(tmp_path / "shared"), "anything",
                              "accepted")
    remotes.create(ds, spec)
    assert remotes.status(ds, spec) == "ok"
    ds.push(to="accepted-shared", data="auto-if-wanted", result_renderer="disabled")
    uuid = ds.config.get("remote.accepted-shared.annex-uuid")
    assert uuid in ds.repo.whereis("archives/subject-06_session-a.tar")
    assert uuid not in ds.repo.whereis("sub-06/ses-a/scan.dat")
    assert uuid in ds.repo.whereis("sub-03/ses-a/scan.dat")  # not archived


# -- rule state through nested subdatasets -------------------------------------------------


def test_state_through_sample_subdatasets(tmp_path):
    top = create(tmp_path / "top", result_renderer="disabled")
    inst = top.create("sourcedata/dicoms/a", result_renderer="disabled")
    for session in ("sub-01/ses-01", "sub-02/ses-01"):
        sess = inst.create(session, result_renderer="disabled")
        (Path(sess.path) / "f.dcm").write_text(session)
    top.save(recursive=True, result_renderer="disabled")
    pattern = ["sourcedata/dicoms/*/sub-01/ses-01"]
    assert present(top, pattern)
    assert not present(top, ["sourcedata/dicoms/*/sub-03/ses-01"])
    first = fingerprint(top, pattern, "HEAD")
    assert "sourcedata/dicoms/a/sub-01/ses-01/f.dcm" in first
    assert all(k.startswith("sourcedata/dicoms/a/sub-01/ses-01/") for k in first)
    # another sample changes nothing for this one
    (Path(inst.path) / "sub-02" / "ses-01" / "g.dcm").write_text("x")
    top.save(recursive=True, result_renderer="disabled")
    assert fingerprint(top, pattern, "HEAD") == first
    # a fresh clone installs both levels
    c = clone(source=top.path, path=str(tmp_path / "c"), result_renderer="disabled")
    ensure_subdatasets(c, pattern)
    assert (tmp_path / "c" / "sourcedata" / "dicoms" / "a" / "sub-01" / "ses-01" / ".git").exists()
    assert not (tmp_path / "c" / "sourcedata" / "dicoms" / "a" / "sub-02" / "ses-01"
                / ".git").exists()
    assert fingerprint(c, pattern, "HEAD") == first


def test_sample_on_a_plain_store(tmp_path, reference, templates_root):
    (tmp_path / "plain-study").mkdir()
    env = make_env(tmp_path / "plain-study", templates_root)
    doc = reference_doc(env, reference)
    store = env.root / "plain"
    dicoms = next(d for d in doc["dmp"]["dataset"] if d["title"] == "scanner")
    dicoms["distribution"] = [env.dist("Site storage", "collection", str(store))]
    platform = FakePlatform(env.root / "platform", group=GROUP)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc),
                   env.root / "work", platform)
    assert proj.init().differences == []
    ds = Dataset(proj.path(INSTANCE))
    src = received(tmp_path / "in", ("sub-01_ses-a", "PrismaFit16001"))
    before = ds.repo.get_hexsha()
    with pytest.raises(IndexingError, match="need the platform"):  # no RIA store to host it
        Indexer(ds, subdatasets=True).index(src)
    assert ds.repo.get_hexsha() == before
    Indexer(ds, subdatasets=True, platform=platform).index(src)
    sub = Dataset(Path(ds.path) / "sub-01" / "ses-a")
    where = store / "a_PrismaFit16001-samples" / "subject-01_session-a"
    assert Dataset(where).repo is not None
    uuid = storage_uuid(sub)
    assert uuid in sub.repo.whereis("scan.dat")
    assert Dataset(where).repo.get_hexsha("dev") == sub.repo.get_hexsha()
