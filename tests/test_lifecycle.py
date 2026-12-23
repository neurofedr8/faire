import json
import shutil
from pathlib import Path

import pytest
from datalad.api import Dataset, clone, create

from conftest import make_env, reference_doc, write_doc
from faire import lifecycle as L
from faire import tasks as T
from faire.branches import SourceReplaced
from faire.indexing import Indexer
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.project import Project
from faire.state import tree
from test_tasks import received


@pytest.fixture(scope="module")
def project(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("life"), templates_root)
    doc = reference_doc(env, reference)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    return proj


@pytest.fixture
def platform(tmp_path):
    p = FakePlatform(tmp_path / "platform")
    return p, p.ensure_repository("lab/study/rawdata")


def mri(project, tmp, subject, pilot=False):
    name = f"sub-{subject}_ses-a" + ("_pilot" if pilot else "")
    Indexer(Dataset(project.path("sourcedata/dicoms/a_PrismaFit16001"))).index(
        received(tmp / f"mri{subject}", name, "PrismaFit16001", {"scan.dat": b"mri"}))


def physio(project, tmp, subject):
    Indexer(Dataset(project.path("sourcedata/physio/a_Biopac01"))).index(
        received(tmp / f"phys{subject}", f"sub-{subject}_ses-a", "Biopac01",
                 {"rec.log": b"physio"}))


def bids(project, tmp, name="bids"):
    return clone(source=str(project.path("rawdata")), path=str(tmp / name),
                 result_renderer="disabled")


def on(ds, branch):
    ds.repo.call_git(["fetch", "-q", "origin"])
    ds.repo.call_git(["checkout", "-q", "-B", branch, f"refs/remotes/origin/{branch}"])
    return ds


def files_vs_dev(ds, branch):
    ds.repo.call_git(["fetch", "-q", "origin"])
    out = ds.repo.call_git(["diff", "--name-only", "refs/remotes/origin/dev...refs/remotes/"
                            f"origin/{branch}"])
    return out.split()


def test_new_session_opens_branch_and_draft(project, tmp_path, platform):
    fake, repo = platform
    mri(project, tmp_path, "01")
    ds = bids(project, tmp_path)
    lines = L.update(ds, fake, repo)
    assert "updated sourcedata/dicoms/a_PrismaFit16001 on base" in lines
    assert "merged base into dev" in lines and "merged base into pilot" in lines
    assert "opened convert/subject-01_session-a" in lines
    [pr] = fake.open_pull_requests(repo)
    assert (pr.source, pr.target, pr.draft) == ("convert/subject-01_session-a", "dev", True)
    origin = Dataset(project.path("rawdata"))
    assert origin.repo.get_hexsha("convert/subject-01_session-a") == origin.repo.get_hexsha("base")
    assert not any("opened" in line for line in L.update(ds, fake, repo))


def test_status_pending_completeness_and_late_streams(project, tmp_path):
    for subject in ("02", "03"):
        mri(project, tmp_path, subject)
    ds = bids(project, tmp_path)
    L.update(ds)
    on(ds, "convert/subject-02_session-a")
    T.run_all(ds)
    assert L.record_status(ds)
    assert L.current(ds, "subject-02_session-a") == {"dicoms": "present", "physio": "pending"}
    table = Path(ds.path) / "sub-02" / "sub-02_sessions.tsv"
    assert table.read_text() == "session_id\tdicoms\tphysio\nses-a\tpresent\tpending\n"
    sidecar = json.loads((Path(ds.path) / "sessions.json").read_text())
    assert sidecar["physio"]["Levels"]["pending"] == "expected, not yet converted"
    message = ds.repo.call_git(["log", "-1", "--format=%B"])
    assert "faire-status: subject-02_session-a" in message and "faire status --write" in message
    ok, text = L.completeness(ds, "subject-02_session-a")
    assert not ok and "pending: physio" in text
    # physio arrives: base moves and is merged into both waiting branches
    for subject in ("02", "03"):
        physio(project, tmp_path, subject)
    other = bids(project, tmp_path, "other")
    lines = L.update(other)
    assert "updated sourcedata/physio/a_Biopac01 on base" in lines
    assert "merged base into convert/subject-02_session-a" in lines
    assert "merged base into convert/subject-03_session-a" in lines
    on(ds, "convert/subject-02_session-a")
    assert [t.id for t in T.plan(ds)] == ["merge-physio:subject-02_session-a"]
    T.run_all(ds)
    L.record_status(ds)
    assert L.current(ds, "subject-02_session-a")["physio"] == "present"
    assert L.completeness(ds, "subject-02_session-a")[0]
    # the pull request shows only this sample's changes
    changed = files_vs_dev(ds, "convert/subject-02_session-a")
    assert changed and all(f.startswith("sub-02/") or f == "sessions.json" for f in changed)


def test_mark_partial_and_missing(project, tmp_path):
    mri(project, tmp_path, "04")
    physio(project, tmp_path, "04")
    mri(project, tmp_path, "05")
    ds = bids(project, tmp_path)
    L.update(ds)
    on(ds, "convert/subject-04_session-a")
    T.run_all(ds)
    assert L.mark(ds, "physio", "reviewer") == "partial"
    assert L.current(ds, "subject-04_session-a")["physio"] == "partial"
    assert "faire-marked-by: reviewer" in ds.repo.call_git(["log", "-1", "--format=%B"])
    ok, text = L.completeness(ds, "subject-04_session-a")
    assert ok and "physio (partial)" in text
    assert L.waived_patterns(ds, "subject-04_session-a") == ("sub-04/ses-a/func",)
    L.record_status(ds)  # the waiver survives recomputation
    assert L.current(ds, "subject-04_session-a")["physio"] == "partial"
    on(ds, "convert/subject-05_session-a")
    T.run_all(ds)
    assert L.mark(ds, "physio", "reviewer") == "missing"


def test_rule_fixed_and_merged_session(project, tmp_path):
    mri(project, tmp_path, "06")
    ds = bids(project, tmp_path)
    L.update(ds)
    on(ds, "convert/subject-06_session-a")
    T.run_all(ds)
    # a configuration change on base reaches the open session
    on(ds, "base")
    (Path(ds.path) / "CHANGES").write_text("rule fixed\n")
    ds.save(path="CHANGES", to_git=True, message="fix a rule", result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "base"])
    assert "merged base into convert/subject-06_session-a" in L.update(ds)
    on(ds, "convert/subject-06_session-a")
    assert (Path(ds.path) / "CHANGES").exists()
    # once merged into dev, the session is not opened again
    on(ds, "dev")
    ds.repo.call_git(["merge", "-q", "--no-edit",
                      "refs/remotes/origin/convert/subject-06_session-a"])
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "dev",
                      ":convert/subject-06_session-a"])
    assert not any("subject-06" in line for line in L.update(ds) if line.startswith("opened"))


def test_conflicting_base_names_the_files(project, tmp_path):
    # heudiconv writes a .bidsignore on the session; base later adds its own
    mri(project, tmp_path, "07")
    ds = bids(project, tmp_path)
    L.update(ds)
    branch = "convert/subject-07_session-a"
    for ref, text in ((branch, ".duecredit.p\n"), ("base", "*_dup-*\n")):
        on(ds, ref)
        (Path(ds.path) / ".bidsignore").write_text(text)
        ds.save(path=".bidsignore", to_git=True, result_renderer="disabled")
        ds.repo.call_git(["push", "-q", "--no-verify", "origin", ref])
    with pytest.raises(L.LifecycleError,
                       match=f"merging base into {branch} conflicts on .bidsignore: "
                             "merge base into .* by hand"):
        L.update(ds)
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", f":{branch}"])


def test_pilot_isolation(project, tmp_path, platform):
    fake, repo = platform
    origin = Dataset(project.path("rawdata"))
    mri(project, tmp_path, "09", pilot=True)
    ds = bids(project, tmp_path)
    lines = L.update(ds, fake, repo)
    assert "opened convert-pilot/subject-09_session-a" in lines
    pr = next(p for p in fake.open_pull_requests(repo) if "subject-09" in p.source)
    assert pr.target == "pilot"
    dev_before = origin.repo.get_hexsha("dev")
    on(ds, "convert-pilot/subject-09_session-a")
    assert ds.repo.get_hexsha() == origin.repo.get_hexsha("base")
    T.run_all(ds)
    assert origin.repo.get_hexsha("dev") == dev_before


def session_ready(project, tmp_path, subject):
    """A platform whose repository is the dataset's origin, and a converted session."""
    from faire.platform import Repository
    from faire.platform.fake import FakeRepo

    fake = FakePlatform(tmp_path / "platform")
    repo = Repository("lab/study/rawdata", str(project.path("rawdata")))
    fake.repos[repo.path] = FakeRepo(repo)
    mri(project, tmp_path, subject)
    physio(project, tmp_path, subject)
    ds = bids(project, tmp_path)
    L.update(ds, fake, repo)
    branch = f"convert/subject-{subject}_session-a"
    on(ds, branch)
    T.run_all(ds)
    on(ds, branch)
    [pr] = [p for p in fake.open_pull_requests(repo) if p.source == branch]
    return fake, repo, ds, pr


def test_merge_refusals(project, tmp_path):
    fake, repo, ds, pr = session_ready(project, tmp_path, "11")
    origin = Dataset(project.path("rawdata"))
    dev = origin.repo.get_hexsha("dev")
    head = ds.repo.get_hexsha()
    with pytest.raises(L.LifecycleError, match="no human approval"):
        L.merge_session(ds, fake, repo, head)
    fake.approve(repo, pr.number, fake.automation)  # faire's own approval does not count
    with pytest.raises(L.LifecycleError, match="no human approval"):
        L.merge_session(ds, fake, repo, head)
    fake.approve(repo, pr.number, "reviewer")
    with pytest.raises(L.LifecycleError, match="moved past the checked commit"):
        L.merge_session(ds, fake, repo, ds.repo.get_hexsha("HEAD~1"))
    with pytest.raises(L.LifecycleError, match="blocking checks fail"):
        L.merge_session(ds, fake, repo, None, lambda: False)
    assert origin.repo.get_hexsha("dev") == dev
    assert pr in fake.open_pull_requests(repo)


def test_merge_approved_session(project, tmp_path):
    fake, repo, ds, pr = session_ready(project, tmp_path, "12")
    fake.approve(repo, pr.number, "reviewer")
    head = ds.repo.get_hexsha()
    assert L.merge_session(ds, fake, repo, head) == "dev"
    origin = Dataset(project.path("rawdata"))
    parents = origin.repo.call_git(["rev-list", "--parents", "-n1", "dev"]).split()[1:]
    assert head in parents and len(parents) == 2  # a merge commit, never a fast-forward
    assert "faire-approved-by: reviewer" in origin.repo.call_git(["log", "-1", "dev"])
    assert pr not in fake.open_pull_requests(repo)
    assert "convert/subject-12_session-a" not in origin.repo.get_branches()
    # outside CI, passing checks are enough besides the approval
    fake2, repo2, ds2, pr2 = session_ready(project, tmp_path / "b", "13")
    fake2.approve(repo2, pr2.number, "reviewer")
    assert L.merge_session(ds2, fake2, repo2, None, lambda: True) == "dev"


def test_merge_session_moves_source_pointers(project, tmp_path):
    # dev and the session point a stream at different commits, one descending from the other,
    # and the merging clone has neither installed
    from faire.branches import bump_source

    fake, repo, ds, pr = session_ready(project, tmp_path, "14")
    fake.approve(repo, pr.number, "reviewer")
    path = "sourcedata/physio/a_Biopac01"
    source = Dataset(project.path(path))
    branch = "convert/subject-14_session-a"
    for ref in ("dev", branch):
        source.repo.call_git(["commit", "-q", "--allow-empty", "-m", f"more for {ref}"])
        on(ds, ref)
        assert bump_source(ds, path, source.repo.get_active_branch())
        ds.repo.call_git(["push", "-q", "--no-verify", "origin", ref])
    fresh = clone(source=str(project.path("rawdata")), path=str(tmp_path / "fresh"),
                  result_renderer="disabled")
    on(fresh, branch)
    head = fresh.repo.get_hexsha()
    assert L.merge_session(fresh, fake, repo, head) == "dev"
    assert tree(fresh, "origin/dev")[path][1] == source.repo.get_hexsha()


MERGE_ATTRIBUTES = "/subjects.tsv faire-conflict=keep\n"


def test_two_sessions_write_the_same_table(project, tmp_path):
    ready = {n: session_ready(project, tmp_path / n, n) for n in ("17", "18")}
    sessions = []
    for subject, age in (("17", "25"), ("18", "26")):
        fake, repo, ds, pr = ready[subject]
        fake.approve(repo, pr.number, "reviewer")
        on(ds, pr.source)  # opening the later session moved base into the earlier one
        attributes = Path(ds.path) / ".gitattributes"
        attributes.write_text(attributes.read_text() + MERGE_ATTRIBUTES)
        (Path(ds.path) / "subjects.tsv").write_text(f"participant_id\tage\nsub-x\t{age}\n")
        (Path(ds.path) / "subjects.json").write_text(json.dumps({subject: 1}, indent=2) + "\n")
        ds.save(path=[".gitattributes", "subjects.tsv", "subjects.json"], message="shared files",
                result_renderer="disabled")
        ds.repo.call_git(["push", "-q", "--no-verify", "origin", ds.repo.get_active_branch()])
        sessions.append((fake, repo, ds))
    for fake, repo, ds in sessions:
        assert L.merge_session(ds, fake, repo, ds.repo.get_hexsha()) == "dev"
    ds = sessions[-1][2]
    assert (Path(ds.path) / "subjects.tsv").read_text() == "participant_id\tage\nsub-x\t25\n"
    assert json.loads((Path(ds.path) / "subjects.json").read_text()) == {"17": 1, "18": 1}


def test_merge_session_diverged_sources(project, tmp_path):
    from faire.branches import bump_source

    fake, repo, ds, pr = session_ready(project, tmp_path, "16")
    fake.approve(repo, pr.number, "reviewer")
    path = "sourcedata/physio/a_Biopac01"
    source = Dataset(project.path(path))
    main = source.repo.get_active_branch()
    source.repo.call_git(["branch", "-f", "alt", main])
    branch = "convert/subject-16_session-a"
    for ref, name in (("dev", main), (branch, "alt")):
        source.repo.call_git(["checkout", "-q", name])
        source.repo.call_git(["commit", "-q", "--allow-empty", "-m", f"more for {ref}"])
        on(ds, ref)
        assert bump_source(ds, path, name)
        ds.repo.call_git(["push", "-q", "--no-verify", "origin", ref])
    source.repo.call_git(["checkout", "-q", main])
    fresh = clone(source=str(project.path("rawdata")), path=str(tmp_path / "fresh"),
                  result_renderer="disabled")
    on(fresh, branch)
    with pytest.raises(L.LifecycleError, match=f"{path} .*do not descend|do not descend.*{path}"):
        L.merge_session(fresh, fake, repo, fresh.repo.get_hexsha())
    assert fresh.repo.get_active_branch() == "dev"  # merge aborted, clone usable
    assert not fresh.repo.call_git(["status", "--porcelain", "--untracked-files=no"]).strip()


# -- sources recreated or pruned on their origin -------------------------------------------


@pytest.fixture
def registered(tmp_path):
    """A dataset registering one source, which origin then loses: (super, source, new clone)."""
    src = create(str(tmp_path / "src"), result_renderer="disabled")
    src.repo.call_git(["branch", "-M", "dev"])
    sup = create(str(tmp_path / "sup"), result_renderer="disabled")
    sup.repo.call_git(["branch", "-M", "base"])
    sup.config.set("receive.denyCurrentBranch", "updateInstead", scope="local")
    clone(source=src.path, path=str(sup.pathobj / SOURCE), dataset=sup, result_renderer="disabled")
    sup.repo.call_git(["config", "-f", ".gitmodules", f"submodule.{SOURCE}.url", src.path])
    sup.save(message="register", result_renderer="disabled")
    return sup, src


SOURCE = "sourcedata/s/x"


def worktree(sup, tmp_path):
    return clone(source=sup.path, path=str(tmp_path / "work"), result_renderer="disabled")


def test_update_stops_at_a_recreated_source_until_adopted(registered, tmp_path):
    sup, src = registered
    old_id = src.id
    shutil.rmtree(src.path)
    new = create(src.path, result_renderer="disabled")
    new.repo.call_git(["branch", "-M", "dev"])
    work = worktree(sup, tmp_path)
    with pytest.raises(SourceReplaced, match=rf"--adopt-source {SOURCE}"):
        L._update_base(work)
    assert tree(sup, "base")[SOURCE][1] != new.repo.get_hexsha()  # nothing pushed
    other = worktree(sup, tmp_path / "other")
    with pytest.raises(L.LifecycleError, match="not sources"):
        L.update(other, adopt=("sourcedata/s/y",))
    assert L._update_base(other, frozenset({SOURCE})) == [f"updated {SOURCE} on base"]
    assert tree(sup, "base")[SOURCE][1] == new.repo.get_hexsha()
    ids = sup.repo.call_git(["config", "-f", ".gitmodules", f"submodule.{SOURCE}.datalad-id"])
    assert ids.strip() == new.id != old_id
    assert L._update_base(worktree(sup, tmp_path / "again")) == []  # consistent now


def test_update_replaces_a_pointer_to_a_pruned_commit(registered, tmp_path):
    sup, src = registered
    src.repo.call_git(["commit", "-q", "--allow-empty", "--amend", "-m", "rewritten"])
    src.repo.call_git(["reflog", "expire", "--expire=now", "--all"])
    src.repo.call_git(["gc", "-q", "--prune=now"])
    work = worktree(sup, tmp_path)
    assert L._update_base(work) == [f"updated {SOURCE} on base"]
    assert tree(sup, "base")[SOURCE][1] == src.repo.get_hexsha()
