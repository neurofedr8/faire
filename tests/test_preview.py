"""Preview datasets on a fake platform, driven the way CI drives faire (see test_e2e): a QC
derivative follows the sessions of `rawdata` while they are under review."""

import pytest
from datalad.api import Dataset

from conftest import git_template, make_env, reference_doc, write_doc
from faire.indexing import Indexer
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.project import Project
from test_e2e import CI, DERIVED, GROUP
from test_tasks import received

QC = "derivatives/qc"
S1, S2 = "subject-01_session-a", "subject-02_session-a"


@pytest.fixture
def study(tmp_path, reference, templates_root, monkeypatch):
    env = make_env(tmp_path, templates_root)
    doc = reference_doc(env, reference)
    ria = f"ria+file://{env.root / 'ria'}"
    derived = git_template(env.root / "tpl-derived", DERIVED)
    qc = env.dataset("qc", "QC", derived, path=QC, sources=["bids"],
                     data={"collection_url": reference.collection},
                     distributions=[env.dist("Site storage", "collection", ria)])
    qc["faire"]["preview"] = True
    doc["dmp"]["dataset"].append(qc)
    platform = FakePlatform(env.root / "platform", group=GROUP)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc),
                   env.root / "work", platform)
    assert proj.init().differences == []
    return proj, platform, CI(platform, env.root / "ci", monkeypatch)


def head(platform, path, branch) -> str | None:
    repo = Dataset(platform.get_repository(f"{GROUP}/{path}").url).repo
    out = repo.call_git(["for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}"])
    return out.strip() or None


def pointer(platform, branch) -> str:
    repo = Dataset(platform.get_repository(f"{GROUP}/{QC}").url).repo
    return repo.call_git(["rev-parse", f"{branch}:sourcedata/bids"]).strip()


def qc_file(platform, branch, subject) -> str:
    repo = Dataset(platform.get_repository(f"{GROUP}/{QC}").url).repo
    return repo.call_git(["ls-tree", "-r", "--name-only", branch,
                          f"sub-{subject}/ses-a/derived"]).strip()


def scan(proj, ci, subject, files):
    """DICOMs of a session indexed (again), then the stream's dev pipeline."""
    instance = f"sourcedata/dicoms/{proj.plan.datasets['dicoms'].instruments[0].instance}"
    ci.count += 1
    Indexer(Dataset(proj.path(instance))).index(received(
        ci.root / f"in{ci.count}", f"sub-{subject}_ses-a", "PrismaFit16001", files))
    ci.pipeline(instance, "dev")


def test_preview_follows_source_sessions(study):
    proj, platform, ci = study
    qc_repo = platform.get_repository(f"{GROUP}/{QC}")
    branch = f"convert/{S1}"

    # a settled rawdata session opens its preview, at the session head, and QC runs
    scan(proj, ci, "01", {"scan.dat": b"mri 01"})
    assert head(platform, "rawdata", branch)
    assert pointer(platform, branch) == head(platform, "rawdata", branch)
    assert qc_file(platform, branch, "01")
    [pr] = [p for p in platform.open_pull_requests(qc_repo) if p.source == branch]
    assert pr.draft and pr.target == "dev"
    # the gate: rawdata is not merged yet
    assert "check-completeness" in ci.failed_checks[(QC, branch)], "\n".join(ci.log)

    # the session is reworked: the preview follows and QC runs again
    first = qc_file(platform, branch, "01")
    scan(proj, ci, "01", {"scan2.dat": b"mri 01 again"})
    assert pointer(platform, branch) == head(platform, "rawdata", branch)
    assert qc_file(platform, branch, "01") != first

    # rawdata merges (physio declared missing): the preview points at dev, nothing re-runs,
    # and it can merge
    ci.mark_missing("rawdata", branch, "physio")
    before = qc_file(platform, branch, "01")
    ci.merge("rawdata", branch, "dev")
    assert pointer(platform, branch) == pointer(platform, "base")
    assert qc_file(platform, branch, "01") == before
    assert ci.failed_checks[(QC, branch)] == [], "\n".join(ci.log)
    ci.merge(QC, branch, "dev")
    assert head(platform, QC, branch) is None


def test_report_reaches_the_source_session(study, tmp_path):
    from datalad.api import clone

    from faire import reports as R

    proj, platform, ci = study
    qc_repo = platform.get_repository(f"{GROUP}/{QC}")
    branch = f"convert/{S1}"
    scan(proj, ci, "01", {"scan.dat": b"mri 01"})
    [source_pr] = [p for p in platform.open_pull_requests(
        platform.get_repository(f"{GROUP}/rawdata")) if p.source == branch]
    ds = clone(source=qc_repo.url, path=str(tmp_path / "qc"), result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", branch])
    found = R.source_pull_requests(ds, branch, platform, qc_repo)
    assert [(r.path, n) for r, n in found] == [(f"{GROUP}/rawdata", source_pr.number)]
    # after the source session merged and went, there is none: the report stays on the preview
    ci.mark_missing("rawdata", branch, "physio")
    ci.merge("rawdata", branch, "dev")
    assert R.source_pull_requests(ds, branch, platform, qc_repo) == []
    # a platform that refuses is not an error
    class Refusing(type(platform)):
        def get_repository(self, path):
            raise RuntimeError("403")
    refusing = Refusing.__new__(Refusing)
    refusing.__dict__.update(platform.__dict__)
    assert R.source_pull_requests(ds, branch, refusing, qc_repo) == []


def test_preview_kept_while_dev_moves_then_abandoned(study):
    proj, platform, ci = study
    qc_repo = platform.get_repository(f"{GROUP}/{QC}")
    s3 = "subject-03_session-a"
    kept, dropped = f"convert/{S2}", f"convert/{s3}"
    scan(proj, ci, "02", {"scan.dat": b"mri 02"})
    scan(proj, ci, "03", {"scan.dat": b"mri 03"})
    assert head(platform, QC, kept) and head(platform, QC, dropped)

    # another rawdata session merges: qc base moves its pointer to rawdata dev; merging base
    # into the open preview conflicts on the pointer, which stays at the source session
    ci.mark_missing("rawdata", kept, "physio")
    ci.merge("rawdata", kept, "dev")
    assert pointer(platform, "base") == head(platform, "rawdata", "dev")
    assert pointer(platform, dropped) == head(platform, "rawdata", dropped)
    qc = Dataset(platform.get_repository(f"{GROUP}/{QC}").url).repo
    assert "faire: merge base into" in qc.call_git(["log", "-1", "--format=%s", dropped])

    # the rawdata session is abandoned: its preview is closed
    platform.delete_branch(platform.get_repository(f"{GROUP}/rawdata"), dropped)
    ci.pipeline(QC, "base")
    assert head(platform, QC, dropped) is None
    assert not [p for p in platform.open_pull_requests(qc_repo) if p.source == dropped]
