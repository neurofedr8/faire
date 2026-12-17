import shutil
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from datalad.api import Dataset, clone
from datalad.support.annexrepo import AnnexRepo
from datalad.support.gitrepo import GitRepo

from conftest import (
    DERIVED_TEMPLATE,
    by_id,
    commits,
    git_template,
    make_env,
    write_doc,
)
from faire import project as P
from faire.cli import main
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.remotes import enforced
from faire.templates import TemplateError
from faire.validate import validate

UNITS = ["sourcedata/dicoms/a_PrismaFit16001", "sourcedata/physio/a_Biopac01", "rawdata",
         "derivatives/fmriprep", "study"]


def run(env, doc, workdir=None, platform=None, dry_run=False):
    assert validate(doc) == []
    dmp = write_doc(env.root / "dmp.json", doc)
    proj = P.Project(Plan.from_document(doc), dmp, workdir or env.root / "work", platform)
    return proj, proj.init(dry_run=dry_run)


@pytest.fixture(scope="module")
def shared(tmp_path_factory, templates_root):
    """One project for tests that only read it."""
    env = make_env(tmp_path_factory.mktemp("shared"), templates_root)
    doc = env.doc()
    by_id(doc, "dicoms")["technical_resource"].append(
        {"name": "Skyra", "faire": {"instrument_id": "Skyra45012", "site": "a"}})
    proj, report = run(env, doc)
    return env, doc, proj, report


@pytest.fixture
def created(env):
    doc = env.doc()
    proj, report = run(env, doc)
    return doc, proj, report


def test_fresh_project(shared):
    _, _, proj, report = shared
    assert report.differences == []
    created_order = [a.split(" at ")[1] for a in report.actions]
    # sources before derived datasets, superdataset last
    assert created_order == [UNITS[0], "sourcedata/dicoms/a_Skyra45012", *UNITS[1:]]
    for logical, ident in [("rawdata", "bids"), ("derivatives/fmriprep", "fmriprep")]:
        ds = Dataset(proj.path(logical))
        assert ds.config.get(P.DATASET_ID) == ident
        assert ds.repo.get_active_branch() == "base"  # default branch
        assert set(ds.repo.get_branches()) - {"git-annex"} == {"base", "dev", "pilot"}
        assert ds.repo.get_hexsha("dev") == ds.repo.get_hexsha("base")
    stream = Dataset(proj.path("sourcedata/dicoms/a_PrismaFit16001"))
    assert stream.config.get(P.DATASET_ID) == "dicoms"
    assert set(stream.repo.get_branches()) - {"git-annex"} == {"dev"}


def test_recorded_template(shared):
    env, _, proj, _ = shared
    ds = Dataset(proj.path("rawdata"))
    answers = yaml.safe_load((Path(ds.path) / ".copier-answers.yml").read_text())
    assert answers["_src_path"] == env.derived_tpl
    assert answers["_commit"] == "v0.1.0"
    assert answers["collection_url"] == env.collection
    assert (Path(ds.path) / "README.md").read_text() == "# BIDS\n"
    assert ds.config.get(P.TEMPLATE_VERSION) == "v0.1.0"


def test_container_available(shared):
    _, _, proj, _ = shared
    ds = Dataset(proj.path("rawdata"))
    names = [r["name"] for r in ds.containers_list(result_renderer="disabled")]
    assert names == ["tool"]
    sub = Dataset(proj.path("rawdata") / "code" / "containers")
    assert sub.repo.call_git(["describe", "--tags"]).strip() == "v1"


def test_missing_image(env):
    doc = env.doc()
    by_id(doc, "fmriprep")["faire"]["template"]["data"]["image"] = "images/tool-9.sif"
    with pytest.raises(P.InitError, match=r"tool \(code/containers/images/tool-9.sif in "
                                          r"collection tools\)"):
        run(env, doc)
    assert not (env.root / "work" / "derivatives" / "fmriprep").exists()


def test_unreachable_template(env):
    doc = env.doc()
    by_id(doc, "fmriprep")["faire"]["template"]["version"] = "v9"
    with pytest.raises(TemplateError, match="v9"):
        run(env, doc)
    assert not (env.root / "work" / "derivatives" / "fmriprep").exists()


def test_sources_and_stream_instances(shared):
    _, _, proj2, _ = shared
    bids = Dataset(proj2.path("rawdata"))
    subs = {Path(r["path"]).relative_to(bids.path).as_posix()
            for r in bids.subdatasets(result_renderer="disabled")}
    assert {"sourcedata/dicoms/a_PrismaFit16001", "sourcedata/dicoms/a_Skyra45012",
            "sourcedata/physio/a_Biopac01"} <= subs
    assert not (Path(bids.path) / "sourcedata" / "dicoms" / ".datalad").exists()
    gitmodules = (Path(bids.path) / ".gitmodules").read_text()
    assert "url = ../sourcedata/dicoms/a_Skyra45012" in gitmodules
    assert "datalad-url" not in gitmodules  # no path of the working directory travels
    fmriprep = (proj2.path("derivatives/fmriprep") / ".gitmodules").read_text()
    assert "url = ../../rawdata" in fmriprep


def test_early_stage_remotes(shared):
    _, _, proj, _ = shared
    bids = Dataset(proj.path("rawdata"))
    assert (bids.repo.get_preferred_content("wanted", "collection-site-storage")
            == enforced("anything"))
    assert (bids.repo.get_preferred_content("wanted", "accepted-shared")
            == enforced("not metadata=distribution-restrictions=*"))
    fmriprep = Dataset(proj.path("derivatives/fmriprep"))
    assert "accepted-shared" in fmriprep.repo.get_remotes()  # from a file:// URL
    assert (proj.workdir.parent / "shared" / "fmriprep").is_dir()


def test_release_distribution_gets_no_remote(env):
    doc = env.doc()
    by_id(doc, "bids")["distribution"].append(
        env.dist("GIN", "release", str(env.root / "gin" / "bids")))
    proj, _ = run(env, doc)
    names = Dataset(proj.path("rawdata")).repo.get_remotes()
    assert not any(r.startswith("release") for r in names)


def test_superdataset_clone(shared, tmp_path):
    env, _, proj, _ = shared
    sup = clone(source=str(proj.path("study")), path=str(tmp_path / "user"),
                result_renderer="disabled")
    sup.get(".", recursive=True, recursion_limit=1, get_data=False, result_renderer="disabled")
    for path, ident in [("rawdata", "bids"), ("derivatives/fmriprep", "fmriprep")]:
        assert Dataset(Path(sup.path) / path).config.get(P.DATASET_ID) == ident
    assert not (Path(sup.path) / "sourcedata").exists()
    assert (Path(sup.path) / "dmp.json").read_text() == (env.root / "dmp.json").read_text()
    assert "url = ../derivatives/fmriprep" in (Path(sup.path) / ".gitmodules").read_text()


def test_platform_repositories(env):
    doc = env.doc()
    platform = FakePlatform(env.root / "platform", group="lab/study")
    run(env, doc, platform=platform)
    paths = {r.path for r in platform.list_repositories()}
    assert paths == {f"lab/study/{u}" for u in UNITS}
    bids = platform.get_repository("lab/study/rawdata")
    entry = platform.entry(bids)
    assert entry.protected == {"base", "dev", "pilot", "convert/*", "convert-pilot/*", "gen/*",
                               "git-annex"}
    assert entry.merge_policy and entry.unmergeable == {"dev", "pilot", "gen/*", "git-annex"}
    assert entry.variables == {}  # downstream comes from the tracked ma-DMP
    assert all(platform.entry(r).default_branch == "dev" for r in platform.list_repositories())
    sup = clone(source=platform.get_repository("lab/study/study").url,
                path=str(env.root / "user"), result_renderer="disabled")
    sup.get("derivatives/fmriprep", get_data=False, result_renderer="disabled")
    assert Dataset(Path(sup.path) / "derivatives/fmriprep").config.get(P.DATASET_ID) == "fmriprep"


def test_flat_platform(env):
    platform = FakePlatform(env.root / "platform", group="lab", subgroups=False)
    proj, _ = run(env, env.doc(), platform=platform)
    assert platform.get_repository("lab/derivatives.fmriprep") is not None
    assert "url = ../rawdata" in (proj.path("derivatives/fmriprep") / ".gitmodules").read_text()


def test_second_run_no_change(created, env):
    doc, proj, _ = created
    before = {u: commits(proj.path(u)) for u in UNITS}
    _, report = run(env, doc)
    assert report.actions == [] and report.differences == []
    assert {u: commits(proj.path(u)) for u in UNITS} == before


def test_second_run_no_change_with_platform(env):
    platform = FakePlatform(env.root / "platform")
    doc = env.doc()
    run(env, doc, platform=platform)
    _, report = run(env, doc, workdir=env.root / "fresh", platform=platform)
    assert report.actions == [] and report.differences == []
    assert "enable remote accepted-shared of bids" in report.local
    _, again = run(env, doc, workdir=env.root / "fresh", platform=platform)
    assert again.actions == again.local == again.differences == []


def test_dry_run(created, env):
    doc, proj, _ = created
    doc["dmp"]["dataset"].append(env.dataset(
        "mriqc", "MRIQC", env.derived_tpl, path="derivatives/mriqc", sources=["bids"],
        distributions=[env.dist("Site storage", "collection", f"ria+file://{env.root / 'ria'}")]))
    _, report = run(env, doc, dry_run=True)
    assert "create mriqc at derivatives/mriqc" in report.actions
    assert not proj.path("derivatives/mriqc").exists()


def test_new_derivative(created, env):
    doc, proj, _ = created
    before = {u: Dataset(proj.path(u)).repo.get_hexsha() for u in UNITS
              if u != "study"}
    doc["dmp"]["dataset"].append(env.dataset(
        "mriqc", "MRIQC", env.derived_tpl, path="derivatives/mriqc", sources=["bids"],
        distributions=[env.dist("Site storage", "collection", f"ria+file://{env.root / 'ria'}")]))
    _, report = run(env, doc)
    assert report.differences == []
    assert "create mriqc at derivatives/mriqc" in report.actions
    assert "register mriqc at derivatives/mriqc in the superdataset" in report.actions
    for u, sha in before.items():  # existing datasets only get the new ma-DMP copy
        ds = Dataset(proj.path(u))
        changed = ds.repo.call_git(["diff", "--name-only", sha, "HEAD"]).split()
        assert changed == [P.DMP_COPY]
    assert proj.path("derivatives/mriqc/sourcedata/bids").is_dir()


def test_new_instrument(env):
    platform = FakePlatform(env.root / "platform")
    doc = env.doc()
    proj, _ = run(env, doc, platform=platform)
    by_id(doc, "dicoms")["technical_resource"].append(
        {"name": "Skyra", "faire": {"instrument_id": "Skyra45012", "site": "a"}})
    _, report = run(env, doc, platform=platform)
    assert report.differences == []
    assert "create dicoms/a_Skyra45012 at sourcedata/dicoms/a_Skyra45012" in report.actions
    bids = platform.get_repository("lab/study/rawdata")
    [pr] = platform.open_pull_requests(bids)
    assert (pr.source, pr.target) == ("faire/register-dicoms-a_Skyra45012", "base")
    ds = Dataset(proj.path("rawdata"))
    assert ds.repo.get_active_branch() == "base"
    assert not proj.path("rawdata/sourcedata/dicoms/a_Skyra45012").exists()
    _, again = run(env, doc, platform=platform)
    assert again.actions == []


def test_new_distribution_and_changed_wanted(created, env):
    doc, proj, _ = created
    by_id(doc, "fmriprep")["distribution"].append(
        env.dist("Backup", "collection", f"ria+file://{env.root / 'backup-ria'}"))
    by_id(doc, "bids")["distribution"][1]["faire"]["wanted"] = "include=*.json"
    _, report = run(env, doc)
    assert "create remote collection-backup of fmriprep" in report.actions
    assert "set wanted on accepted-shared of bids" in report.actions
    bids = Dataset(proj.path("rawdata"))
    assert bids.repo.get_preferred_content("wanted", "accepted-shared") == enforced(
        "include=*.json")


def test_non_additive_edits(created, env):
    doc, proj, _ = created
    by_id(doc, "fmriprep")["faire"]["template"]["version"] = "v0.2.0"
    by_id(doc, "bids")["related_identifier"].pop()  # drop physio
    doc["dmp"]["dataset"] = [d for d in doc["dmp"]["dataset"]
                             if d["dataset_id"]["identifier"] != "physio"]
    before = commits(proj.path("rawdata"))
    _, report = run(env, doc)
    text = "\n".join(report.differences)
    assert "fmriprep: template is" in text and "v0.2.0" in text
    assert "bids: source sourcedata/physio/a_Biopac01 is not in the plan" in text
    assert "sourcedata/physio/a_Biopac01: exists but is not in the plan" in text
    assert commits(proj.path("rawdata")) == before
    assert proj.path("sourcedata/physio/a_Biopac01").is_dir()


def test_moved_path(created, env):
    doc, _, _ = created
    by_id(doc, "fmriprep")["faire"]["path"] = "derivatives/fmriprep-24"
    _, report = run(env, doc)
    assert any("fmriprep is at derivatives/fmriprep, plan says derivatives/fmriprep-24" in d
               for d in report.differences)


def test_cli_invalid_plan(env):
    doc = env.doc()
    del doc["dmp"]["faire"]["sample_entities"]
    dmp = write_doc(env.root / "bad.json", doc)
    result = CliRunner().invoke(main, ["init", str(dmp), "--workdir", str(env.root / "w")])
    assert result.exit_code == 1
    assert "nothing created" in result.output
    assert not (env.root / "w").exists()


def test_cli_local(env):
    dmp = write_doc(env.root / "dmp.json", env.doc())
    runner = CliRunner()
    first = runner.invoke(main, ["init", str(dmp), "--workdir", str(env.root / "w")])
    assert first.exit_code == 0, first.output
    second = runner.invoke(main, ["init", str(dmp), "--workdir", str(env.root / "w")])
    assert second.exit_code == 0 and "no change" in second.output


def test_dmp_pushes_start_superdataset_pipeline(env, monkeypatch):
    from faire import layout

    plan = Plan.from_document(env.doc())
    sup = layout.superdataset(plan)
    bids = next(u for u in layout.units(plan) if u.logical == "rawdata")
    # creation starts nothing, but the superdataset's dev (its pipeline fills the cache)
    assert P.creation_pushes(sup, ("dev", "main"), "gitlab") == [
        (["-o", "ci.skip"], ["main", "git-annex"]), ([], ["dev"])]
    assert P.creation_pushes(bids, ("base", "dev", "pilot"), "gitlab") == [
        (["-o", "ci.skip"], ["base", "dev", "pilot", "git-annex"])]
    # an updated ma-DMP reaches the superdataset's dev with a push that starts a pipeline
    from datalad.support.gitrepo import GitRepo

    platform = FakePlatform(env.root / "platform")
    doc = env.doc()
    proj, _ = run(env, doc, platform=platform)
    pushes = []
    call_git = GitRepo.call_git

    def recording(self, args, *a, **k):
        if args[:1] == ["push"]:
            pushes.append((self.path, args))
        return call_git(self, args, *a, **k)

    monkeypatch.setattr(GitRepo, "call_git", recording)
    doc["dmp"]["title"] = "renamed study"
    run(env, doc, platform=platform)
    to_sup = [args for path, args in pushes if path == str(proj.path(sup))]
    assert to_sup and all("ci.skip" not in args for args in to_sup)
    assert any("HEAD:refs/heads/dev" in args for args in to_sup)


def test_plan_metadata_applied_at_creation(env):
    readme = {"README.md.jinja": "Contact: {{ meta.contact.name }}\n"}
    tpl = git_template(env.root / "meta", DERIVED_TEMPLATE | readme)
    doc = env.doc()
    by_id(doc, "bids")["faire"]["template"]["repository"] = tpl
    proj, _ = run(env, doc)
    root = proj.path("rawdata")
    assert (root / "README.md").read_text() == "Contact: x\n"
    assert "meta" not in yaml.safe_load((root / ".copier-answers.yml").read_text())
    doc["dmp"]["contact"]["name"] = "y"
    proj, report = run(env, doc)
    assert report.differences == []
    assert (root / "README.md").read_text() == "Contact: x\n"
    assert (root / ".faire" / "dmp.json").read_bytes() == proj.dmp_file.read_bytes()


def test_dataset_without_annex(created, env):
    doc, proj, _ = created
    path = proj.path("rawdata")
    # a datalad dataset that never had git-annex: no annex directory, no git-annex branch
    repo = Dataset(path).repo
    for ref in repo.call_git(["for-each-ref", "--format=%(refname)"]).split():
        if ref.endswith("/git-annex"):
            repo.call_git(["update-ref", "-d", ref])
    shutil.rmtree(path / ".git" / "annex")
    GitRepo._unique_instances.clear()  # datalad caches the repository class by path
    AnnexRepo._unique_instances.clear()
    assert not hasattr(Dataset(path).repo, "get_special_remotes")
    _, report = run(env, doc, dry_run=True)
    assert report.actions[0] == "initialize git-annex in bids"  # before the remotes' settings
    assert report.differences == ["bids: git-annex is not initialized"]
    assert not hasattr(Dataset(path).repo, "get_special_remotes")  # a dry run changes nothing
    _, report = run(env, doc)
    assert hasattr(Dataset(path).repo, "get_special_remotes")
    _, again = run(env, doc)
    assert again.actions == again.differences == []


def test_failed_creation_removes_what_it_created(env, monkeypatch):
    def fail(self, unit, ds):
        raise RuntimeError("boom")

    monkeypatch.setattr(P.Project, "_write_dmp", fail)
    with pytest.raises(RuntimeError, match="boom"):
        run(env, env.doc())
    assert not (env.root / "work" / UNITS[0]).exists()
    monkeypatch.undo()
    _, report = run(env, env.doc())  # the next run starts clean
    assert report.differences == []


def test_failed_creation_keeps_existing_directory(env, monkeypatch):
    first = env.root / "work" / UNITS[0]
    first.mkdir(parents=True)  # empty: init may create the dataset in it, but must not delete it

    def fail(self, unit, ds):
        raise RuntimeError("boom")

    monkeypatch.setattr(P.Project, "_write_dmp", fail)
    with pytest.raises(RuntimeError, match="boom"):
        run(env, env.doc())
    assert first.is_dir()
