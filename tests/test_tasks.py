import json
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from datalad.api import Dataset, clone

from conftest import make_env, reference_doc, write_doc
from faire import remotes
from faire import tasks as T
from faire.branches import bump_source, start_session
from faire.cli import main
from faire.indexing import Indexer
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.project import Project
from faire.rules import Check, load

GOLDEN = Path(__file__).parent / "golden"


def received(root: Path, name: str, instrument: str, files: dict[str, bytes]) -> Path:
    (root / name).mkdir(parents=True)
    (root / name / "instrument.txt").write_text(instrument)
    for fname, data in files.items():
        (root / name / fname).write_bytes(data)
    return root


@pytest.fixture(scope="module")
def project(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("tasks"), templates_root)
    doc = reference_doc(env, reference)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    return proj


MRI, PHYSIO = "sourcedata/dicoms/a_PrismaFit16001", "sourcedata/physio/a_Biopac01"


def stream(project, instance) -> Indexer:
    return Indexer(Dataset(project.path(instance)))


def index(project, tmp, subject, physio=b"physio"):
    stream(project, MRI).index(received(tmp / "mri", f"sub-{subject}_ses-a", "PrismaFit16001",
                                        {"scan.dat": b"mri " + physio}))
    stream(project, PHYSIO).index(received(tmp / "phys", f"sub-{subject}_ses-a", "Biopac01",
                                           {"rec.log": physio}))


def session(project, tmp: Path, subject: str, name="clone") -> Dataset:
    """A clone of the standard dataset on the session branch, sources bumped."""
    index(project, tmp, subject)
    return checkout(project, tmp, subject, name, new=True)


def checkout(project, tmp, subject, name, new=False) -> Dataset:
    ds = clone(source=str(project.path("rawdata")), path=str(tmp / name),
               result_renderer="disabled")
    label = f"subject-{subject}_session-a"
    if new:
        start_session(ds, label)
        for sub in ("sourcedata/dicoms/a_PrismaFit16001", "sourcedata/physio/a_Biopac01"):
            bump_source(ds, sub)
    else:
        ds.repo.call_git(["checkout", "-q", "-b", f"convert/{label}",
                          f"refs/remotes/origin/convert/{label}"])
    return ds


def ids(tasks):
    return [t.id for t in tasks]


def test_rules_classified(project, tmp_path):
    ds = clone(source=str(project.path("rawdata")), path=str(tmp_path / "c"),
               result_renderer="disabled")
    rules, checks = load(ds)
    assert {n for n, r in rules.items() if r.primary} == {"convert"}
    assert {n for n, r in rules.items() if not r.primary} == {"merge-physio", "deface"}
    assert checks["validate"].blocking and not checks["summary"].blocking


def test_waves_in_place_and_rerun(project, tmp_path):
    ds = session(project, tmp_path, "01")
    assert ids(T.plan(ds)) == ["convert:subject-01_session-a"]
    assert T.run_task(ds, "convert:subject-01_session-a") == "ran"
    assert ids(T.plan(ds)) == ["deface:subject-01_session-a", "merge-physio:subject-01_session-a"]
    assert T.run_task(ds, "deface:subject-01_session-a") == "ran"
    anat = Path(ds.path) / "sub-01" / "ses-a" / "anat" / "scan.dat"
    assert anat.read_text().endswith("marked\n")
    # in-place: deface rewrote its own input and is not due again
    assert ids(T.plan(ds)) == ["merge-physio:subject-01_session-a"]
    assert T.run_task(ds, "merge-physio:subject-01_session-a") == "ran"
    assert T.plan(ds) == []
    assert (Path(ds.path) / "sub-01/ses-a/func/rec.log").read_bytes() == b"physio"
    message = ds.repo.call_git(["log", "-1", "--format=%B"])
    assert "faire-rule: merge-physio" in message and "faire-sample: subject-01_session-a" in message
    # results re-execute from their record in a fresh clone
    fresh = clone(source=str(project.path("rawdata")), path=str(tmp_path / "fresh"),
                  result_renderer="disabled")
    fresh.repo.call_git(["checkout", "-q", "-b", "x", "refs/remotes/origin/convert/"
                         "subject-01_session-a"])
    fresh.rerun(revision="HEAD", result_renderer="disabled")
    assert fresh.repo.call_git(["status", "--porcelain"]).strip() == ""


def test_run_changing_nothing_is_recorded(project, tmp_path):
    """A rule with nothing to rewrite (no date to shift) is not due again."""
    ds = session(project, tmp_path, "83")
    ds.config.set("datalad.containers.deface.faire-cmd", "check .", scope="branch")
    ds.save(message="deface does nothing", result_renderer="disabled")
    T.run_task(ds, "convert:subject-83_session-a")
    before = ds.repo.get_hexsha()
    assert T.run_task(ds, "deface:subject-83_session-a") == "ran"
    assert ds.repo.get_hexsha("HEAD~1") == before
    assert "faire-rule: deface" in ds.repo.call_git(["log", "-1", "--format=%B"])
    assert ds.repo.call_git(["diff", "--name-only", before, "HEAD"]) == ""
    assert "deface:subject-83_session-a" not in ids(T.plan(ds))
    assert T.run_task(ds, "deface:subject-83_session-a") == "up-to-date"


def test_output_not_wanted_by_collection_storage(project, tmp_path):
    index(project, tmp_path, "41", physio=b"\0binary")  # binary: annexed outputs
    ds = checkout(project, tmp_path, "41", "clone", new=True)
    ds.repo.set_preferred_content("wanted", "include=*.nii.gz", remote="collection-site-storage")
    origin = Dataset(project.path("rawdata"))

    def head():
        return origin.repo.call_git(["for-each-ref", "--format=%(objectname)",
                                     "refs/heads/convert/subject-41_session-a"])

    before = head()
    with pytest.raises(T.TaskError, match=r"in no collection remote.*sub-41/ses-a/.*scan\.dat"):
        T.run_task(ds, "convert:subject-41_session-a")
    assert head() == before


def test_source_moved(project, tmp_path):
    ds = session(project, tmp_path, "02")
    T.run_all(ds)
    assert T.plan(ds) == []
    # other samples arriving move the pointers but leave this session's inputs alone
    index(project, tmp_path / "other", "92")
    assert bump_source(ds, "sourcedata/dicoms/a_PrismaFit16001")
    assert bump_source(ds, "sourcedata/physio/a_Biopac01")
    ds.save(message="bump", result_renderer="disabled")
    assert T.plan(ds) == []
    stream(project, PHYSIO).index(received(tmp_path / "late", "sub-02_ses-a", "Biopac01",
                                           {"rec2.log": b"more"}))
    assert bump_source(ds, "sourcedata/physio/a_Biopac01")
    assert ids(T.plan(ds)) == ["merge-physio:subject-02_session-a"]


def test_concurrent_pushes_and_no_longer_due(project, tmp_path):
    ds = session(project, tmp_path, "03")
    T.run_task(ds, "convert:subject-03_session-a")
    a = checkout(project, tmp_path, "03", "a")
    b = checkout(project, tmp_path, "03", "b")
    assert T.run_task(a, "deface:subject-03_session-a") == "ran"
    assert T.run_task(b, "merge-physio:subject-03_session-a") == "ran"  # merges a's commit
    origin = Dataset(project.path("rawdata"))
    log = origin.repo.call_git(["log", "--format=%B", "convert/subject-03_session-a"])
    assert "faire-rule: deface" in log and "faire-rule: merge-physio" in log
    before = a.repo.get_hexsha()
    assert T.run_task(a, "deface:subject-03_session-a") == "up-to-date"
    assert a.repo.get_hexsha() == before


def test_rejected_push_keeps_what_was_pushed(project, tmp_path):
    first = session(project, tmp_path, "07")
    T.run_task(first, "convert:subject-07_session-a")  # pushes the session branch
    a = checkout(project, tmp_path, "07", "a")
    b = checkout(project, tmp_path, "07", "b")
    for ds, age in ((a, "25"), (b, "26")):
        (ds.pathobj / ".gitattributes").write_text(
            (ds.pathobj / ".gitattributes").read_text()
            + "*.tsv merge=faire-tsv\n/subjects.tsv faire-conflict=keep\n")
        (ds.pathobj / "subjects.tsv").write_text(f"participant_id\tage\nsub-x\t{age}\n")
        ds.save(path=[".gitattributes", "subjects.tsv"], message=age, result_renderer="disabled")
    T.publish(a, "convert/subject-07_session-a")
    T.publish(b, "convert/subject-07_session-a")
    assert (b.pathobj / "subjects.tsv").read_text() == "participant_id\tage\nsub-x\t25\n"


def test_checks(project, tmp_path):
    ds = session(project, tmp_path, "04")
    results = {r.name: r for r in T.run_checks(ds, "collection", "subject-04_session-a")}
    assert results["validate"].passed and results["validate"].blocking
    assert results["summary"].passed and not results["summary"].blocking
    image = ds.config.get("datalad.containers.validate.image")
    for key, value in [("image", image), ("cmdexec", "sh {img} {cmd}"),
                       ("faire-check", "blocking"), ("faire-stage", "collection"),
                       ("faire-cmd", "copy newdir README.md")]:
        ds.config.set(f"datalad.containers.toucher.{key}", value, scope="local")
    [r] = T.run_checks(ds, "collection", only="toucher")
    assert not r.passed and r.modified == ["?? newdir/README.md"]


def test_check_after(project, tmp_path):
    ds = session(project, tmp_path, "04")
    for name, cmd, after in [("first", "check .", None), ("second", "check .", "first"),
                             ("bad", "nope", None), ("third", "check .", "bad"),
                             ("fourth", "check .", "third")]:
        image = ds.config.get("datalad.containers.validate.image")
        for key, value in [("image", image), ("cmdexec", "sh {img} {cmd}"),
                           ("faire-check", "blocking"), ("faire-stage", "release"),
                           ("faire-cmd", cmd)] + ([("faire-after", after)] if after else []):
            ds.config.set(f"datalad.containers.{name}.{key}", value, scope="local")
    got = {r.name: r for r in T.run_checks(ds, "release")}
    assert got["second"].passed and got["second"].applies
    assert not got["bad"].passed
    assert not got["third"].applies and "bad did not pass" in got["third"].output
    assert not got["fourth"].applies  # the skip carries over
    [r] = T.run_checks(ds, "release", only="third")  # alone: ordered by the CI job's needs
    assert r.applies
    checks = [Check("first", True, ("release",), ""), Check("second", True, ("release",), "",
                                                           after=("first", "gone"))]
    jobs = yaml.safe_load(T.render_gitlab(T.Pipeline(checks=checks)))
    assert jobs["check-first"]["needs"] == [] and jobs["check-second"]["needs"] == ["check-first"]


def test_check_after_completeness(project, tmp_path):
    ds = session(project, tmp_path, "04")
    image = ds.config.get("datalad.containers.validate.image")
    for key, value in [("image", image), ("cmdexec", "sh {img} {cmd}"),
                       ("faire-check", "blocking"), ("faire-stage", "collection"),
                       ("faire-cmd", "check ."), ("faire-after", "completeness")]:
        ds.config.set(f"datalad.containers.late.{key}", value, scope="local")
    sample = "subject-04_session-a"
    got = {r.name: r for r in T.run_checks(ds, "collection", sample)}
    assert got["late"].passed and got["late"].applies
    got = {r.name: r for r in T.run_checks(ds, "collection", sample, failed=("completeness",))}
    assert not got["late"].applies and "completeness did not pass" in got["late"].output
    checks = [Check("completeness", True, ("collection",), ""),
              Check("late", True, ("collection",), "", after=("completeness",))]
    jobs = yaml.safe_load(T.render_gitlab(T.Pipeline(checks=checks)))
    assert jobs["check-late"]["needs"] == ["check-completeness"]


def test_render_golden():
    tasks = [T.Task("unwarp:s", "unwarp", "s"), T.Task("physio:s", "physio", "s"),
             T.Task("deface:s", "deface", "s", ("unwarp:s",), "gpu")]
    checks = [Check("validate", True, ("collection",), "check ."),
              Check("summary", False, ("collection",), "summary .")]
    wave = T.Pipeline(tasks=tasks)
    settled = T.Pipeline(checks=checks, pending=("physio",), merge=True)
    for name, pipe in [("wave", wave), ("settled", settled)]:
        assert T.render_gitlab(pipe) == (GOLDEN / f"gitlab-{name}.yml").read_text()
        assert T.render_github(pipe) + "\n" == (GOLDEN / f"github-{name}.json").read_text()


def test_render_wave_and_settled():
    tasks = [T.Task("unwarp:s", "unwarp", "s"), T.Task("deface:s", "deface", "s", ("unwarp:s",))]
    text = T.render_gitlab(T.Pipeline(tasks=tasks))
    assert "faire status --next-wave" in text and "faire test" not in text
    text = T.render_gitlab(T.Pipeline(checks=[Check("validate", True, ("collection",), "")],
                                      pending=("physio",)))
    assert "faire test --stage collection --check 'validate'" in text
    assert "faire mark 'physio=missing'" in text and "when: manual" in text
    assert "faire run" not in text and "faire merge" not in text
    settled = T.render_gitlab(T.Pipeline(checks=[Check("validate", True, ("collection",), ""),
                                                 Check("summary", False, ("collection",), "")],
                                         merge=True))
    merge = yaml.safe_load(settled)["merge"]
    assert merge["script"] == ["faire merge"] and merge["when"] == "manual"
    assert merge["needs"] == ["check-validate"]  # blocking checks only


def test_branch_decides(project, tmp_path):
    ds = clone(source=str(project.path("rawdata")), path=str(tmp_path / "c"),
               result_renderer="disabled")
    assert T.pipeline(ds, "base").jobs == [("update", "faire run --task update")]
    dev = T.pipeline(ds, "dev", downstream=("lab/study/derivatives/x",), sync=True)
    assert dev.jobs == [("sync-accepted", "faire sync --stage accepted")]
    assert dev.downstream == ("lab/study/derivatives/x",)
    assert T.pipeline(ds, "pilot", downstream=("lab/study/derivatives/x",)).downstream == ()
    assert T.pipeline(ds, "dev", previews=("lab/study/derivatives/qc",)).downstream == ()
    text = T.render_gitlab(dev)
    assert "trigger:\n    project: lab/study/derivatives/x\n    branch: base" in text
    assert T.downstream_paths("lab/study/sourcedata/dicoms/a_X", "sourcedata/dicoms/a_X",
                              ["rawdata"]) == ("lab/study/rawdata",)


def test_next_wave_and_loop_guard(project, tmp_path):
    ds = session(project, tmp_path, "05")
    platform = FakePlatform(tmp_path / "platform")
    repo = platform.ensure_repository("lab/study/rawdata")
    T.publish(ds, "convert/subject-05_session-a")
    since = ds.repo.get_hexsha()
    assert T.next_wave(ds, since, platform, repo) == "settled"
    T.run_task(ds, "convert:subject-05_session-a")
    assert T.next_wave(ds, since, platform, repo) == "started pipeline 1"
    assert platform.pipelines == [("lab/study/rawdata", "convert/subject-05_session-a", {})]
    # nothing due: the session pipeline runs the checks
    T.run_all(ds)
    settled = T.pipeline(ds, "convert/subject-05_session-a")
    assert not settled.tasks and "completeness" in [c.name for c in settled.checks]
    assert settled.merge and settled.downstream == ()
    # a settled session triggers its preview datasets only
    settled = T.pipeline(ds, "convert/subject-05_session-a",
                         downstream=("lab/study/derivatives/x",),
                         previews=("lab/study/derivatives/qc",))
    assert settled.downstream == ("lab/study/derivatives/qc",)
    assert "project: lab/study/derivatives/qc" in T.render_gitlab(settled)
    assert json.loads(T.render_github(settled))["downstream"] == ["lab/study/derivatives/qc"]
    for _ in range(2):
        ds.repo.call_git(["commit", "-q", "--allow-empty", "-m",
                          "faire: deface x\n\nfaire-rule: deface\n"
                          "faire-sample: subject-05_session-a"])
    with pytest.raises(T.TaskError, match="deface ran twice"):
        T.plan(ds)


def test_cli_plan(project, tmp_path):
    ds = session(project, tmp_path, "06")
    result = CliRunner().invoke(main, ["plan", "--dataset", ds.path])
    assert result.exit_code == 0, result.output
    assert [t["id"] for t in json.loads(result.output)] == ["convert:subject-06_session-a"]


def tags(pipe: T.Pipeline) -> dict:
    return {name: job["tags"] for name, job in yaml.safe_load(T.render_gitlab(pipe)).items()
            if isinstance(job, dict) and "tags" in job}


def test_runner_tags_by_branch(project, tmp_path):
    ds = clone(source=str(project.path("rawdata")), path=str(tmp_path / "c"),
               result_renderer="disabled")
    runners = dict(git_runner="git", data_runner="data")
    dev = T.pipeline(ds, "dev", sync=True, **runners)
    assert tags(dev) == {"sync-accepted": ["data"]}
    assert tags(T.pipeline(ds, "base", **runners)) == {"update": ["git"]}
    assert tags(T.pipeline(ds, "rel/1.0", superdataset=True, **runners)) == {"release": ["data"]}
    assert tags(T.pipeline(ds, "main", superdataset=True, **runners)) == {"tag": ["data"]}
    assert tags(T.pipeline(ds, "other", **runners)) == {"nothing": ["git"]}


def test_runner_tags_of_rendered_jobs(monkeypatch):
    checks = [Check("validate", True, ("collection",), "check ."),
              Check("own", True, ("collection",), "", runner="gpu")]
    settled = T.Pipeline(checks=checks, pending=("physio",), merge=True,
                         pilot_gate_excludes=(), git_runner="git")
    assert tags(settled) == {"check-own": ["gpu"], "mark-missing-physio": ["git"],
                             "merge": ["git"], "use-as-pilot": ["git"]}
    done = [Check("completeness", True, ("collection",), ""), *checks]
    assert tags(T.Pipeline(checks=done, git_runner="git"))["check-completeness"] == ["git"]
    assert "check-completeness" not in tags(T.Pipeline(checks=done))
    # a rule without a runner stays untagged
    wave = T.Pipeline(tasks=[T.Task("physio:s", "physio", "s")], git_runner="git")
    assert tags(wave) == {"status": ["git"]}


def test_runner_variables_reach_plan(project, tmp_path, monkeypatch):
    ds = clone(source=str(project.path("rawdata")), path=str(tmp_path / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "dev"])

    def jobs():
        args = ["plan", "--dataset", ds.path, "--ci-render", "gitlab"]
        result = CliRunner().invoke(main, args)
        assert result.exit_code == 0, result.output
        return yaml.safe_load(result.stdout)

    monkeypatch.setenv("FAIRE_VERIFY", "1")
    monkeypatch.setenv("FAIRE_DATA_RUNNER", "data")
    assert jobs()["verify"]["tags"] == ["data"]
    monkeypatch.setenv("FAIRE_DATA_RUNNER", "")
    assert "tags" not in jobs()["verify"]
    monkeypatch.delenv("FAIRE_VERIFY")
    monkeypatch.setenv("FAIRE_GIT_RUNNER", "")
    assert not any("tags" in j for j in jobs().values() if isinstance(j, dict))


def test_remotes_of_rendered_jobs():
    jobs = yaml.safe_load(T.render_gitlab(T.Pipeline(
        tasks=[T.Task("a:s", "a", "s", remotes="collection-sensitive-*"),
               T.Task("b:s", "b", "s", remotes=""), T.Task("c:s", "c", "s")],
        checks=[Check("v", True, ("collection",), "", remotes="collection-x"),
                Check("w", True, ("collection",), "")])))
    variable = {name: job["variables"][remotes.ENABLE_ENV]
                for name, job in jobs.items() if isinstance(job, dict) and "variables" in job}
    # an empty list is a choice (no store); no entry leaves the CI/CD variable of the group
    assert variable == {"task-a-s": "collection-sensitive-*", "task-b-s": "",
                        "check-v": "collection-x"}


def test_entry_names_its_remotes(monkeypatch):
    from faire import rules

    monkeypatch.setattr(rules, "entries", lambda ds: {
        "r": {"faire-sourcedata": ("src",), "faire-cmd": "x",
              "faire-remotes": ("collection-a, collection-b", "accepted-*")},
        "plain": {"faire-sourcedata": ("src",), "faire-cmd": "x"}})
    found, _ = rules.load(None)
    assert found["r"].remotes == "collection-a collection-b accepted-*"
    assert found["plain"].remotes is None


def test_timeout_of_rendered_jobs():
    pipe = T.Pipeline(tasks=[T.Task("a:s", "a", "s", timeout="14h"), T.Task("b:s", "b", "s")],
                      checks=[Check("v", True, ("collection",), "", timeout="90m"),
                              Check("w", True, ("collection",), "")])
    jobs = yaml.safe_load(T.render_gitlab(pipe))
    assert {n: j["timeout"] for n, j in jobs.items() if isinstance(j, dict) and "timeout" in j} \
        == {"task-a-s": "14h", "check-v": "90m"}
    inputs = json.loads(T.render_github(pipe))
    assert inputs["levels"][0]["include"][0]["timeout_minutes"] == 840
    assert "timeout_minutes" not in inputs["levels"][0]["include"][1]
    assert inputs["checks"]["include"][0]["timeout_minutes"] == 90


def test_entry_timeout(monkeypatch):
    from faire import rules

    entry = {"faire-sourcedata": ("src",), "faire-cmd": "x"}
    monkeypatch.setattr(rules, "entries", lambda ds: {
        "slow": {**entry, "faire-timeout": ("1h30m",)}, "plain": entry})
    found, _ = rules.load(None)
    assert found["slow"].timeout == "1h30m" and found["plain"].timeout is None
    monkeypatch.setattr(rules, "entries", lambda ds: {"bad": {**entry, "faire-timeout": ("soon",)}})
    with pytest.raises(rules.RuleError, match="bad: faire-timeout: 'soon'"):
        rules.load(None)


def test_sbatch_of_rendered_jobs():
    pipe = T.Pipeline(
        tasks=[T.Task("a:s", "a", "s", timeout="2h", sbatch="--mem 8G", remotes="x"),
               T.Task("b:s", "b", "s", timeout="2h", sbatch="--time=30 --mem 8G"),
               T.Task("c:s", "c", "s", timeout="2h")],
        checks=[Check("v", True, ("collection",), "", sbatch="-c 4")])
    jobs = yaml.safe_load(T.render_gitlab(pipe))
    a = jobs["task-a-s"]["variables"]
    assert a["COMMAND_OPTIONS_SBATCH"] == "--mem 8G -t 120" and a["JOB_TIME_SEC"] == "7200"
    assert a[remotes.ENABLE_ENV] == "x"
    assert jobs["task-b-s"]["variables"]["COMMAND_OPTIONS_SBATCH"] == "--time=30 --mem 8G"
    assert "variables" not in jobs["task-c-s"]
    assert jobs["check-v"]["variables"] == {"COMMAND_OPTIONS_SBATCH": "-c 4"}


def test_entry_sbatch(monkeypatch):
    from faire import rules

    entry = {"faire-sourcedata": ("src",), "faire-cmd": "x"}
    monkeypatch.setattr(rules, "entries", lambda ds: {
        "big": {**entry, "faire-sbatch": ("--mem 8G",)}, "plain": entry})
    found, _ = rules.load(None)
    assert found["big"].sbatch == "--mem 8G" and found["plain"].sbatch is None
