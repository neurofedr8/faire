"""Job artifacts and report links (`faire-artifact`, `faire-report`)."""

import threading
import time
from pathlib import Path

import pytest
import yaml
from datalad.api import Dataset

from faire import reports as R
from faire import tasks as T
from faire.platform.fake import FakePlatform
from faire.rules import Artifacts, Check, RuleError, load
from test_tasks import checkout, index, project  # noqa: F401 (fixture)

LABEL = "subject-{}_session-a"


def entry(ds: Dataset, name: str, **keys) -> None:
    """Set (replace) faire keys of container entry ``name`` in the clone's local config."""
    for key, value in keys.items():
        option = f"datalad.containers.{name}.faire-{key.replace('_', '-')}"
        if ds.config.get(option) is not None:
            ds.config.unset(option, scope="local")
        for v in value if isinstance(value, list) else [value]:
            ds.config.add(option, v, scope="local")


def annexed_session(project, tmp, subject) -> Dataset:  # noqa: F811
    """A session whose converted scan is annexed (binary)."""
    index(project, tmp, subject, physio=b"\x00\x01\x02 binary")
    return checkout(project, tmp, subject, "clone", new=True)


# -- keys -----------------------------------------------------------------------------------


def test_report_outside_the_artifacts(project, tmp_path):  # noqa: F811
    ds = annexed_session(project, tmp_path, "41")
    entry(ds, "convert", artifact="sub-{subject}/ses-{session}/anat/*.html",
          report="sub-{subject}/ses-{session}/report.html")
    with pytest.raises(RuleError, match="convert: faire-report .*report.html"):
        load(ds)
    with pytest.raises(RuleError):
        T.pipeline(ds, f"convert/{LABEL.format('41')}")
    entry(ds, "convert", artifact_when="sometimes", report=[])
    with pytest.raises(RuleError, match="faire-artifact-when"):
        load(ds)


# -- artifacts ------------------------------------------------------------------------------


def test_rendered_artifacts(project, tmp_path):  # noqa: F811
    ds = annexed_session(project, tmp_path, "42")
    entry(ds, "convert", artifact=["sub-{subject}/ses-{session}/anat", "logs/{subject}.html"],
          artifact_when="always", report="logs/{subject}.html")
    pipe = T.pipeline(ds, f"convert/{LABEL.format('42')}")
    job = yaml.safe_load(T.render_gitlab(pipe))["task-convert-subject-42_session-a"]
    assert job["artifacts"] == {"paths": ["sub-42/ses-a/anat", "logs/42.html"],
                                "when": "always", "access": "developer",
                                "expire_in": T.ARTIFACTS_EXPIRE}
    assert job["after_script"] == ["faire report --task 'convert:subject-42_session-a'"]
    # checks too; entries without artifacts are unchanged
    settled = T.Pipeline(checks=[Check("validate", True, ("collection",), ""),
                                 Check("summary", False, ("collection",), "")],
                         artifacts={"check-validate": Artifacts(("v.html",), "on_failure")})
    jobs = yaml.safe_load(T.render_gitlab(settled))
    assert jobs["check-validate"]["artifacts"]["when"] == "on_failure"
    assert jobs["check-validate"]["after_script"] == ["faire report --check 'validate'"]
    assert "artifacts" not in jobs["check-summary"]


def test_annexed_report(project, tmp_path):  # noqa: F811
    ds = annexed_session(project, tmp_path, "43")
    entry(ds, "convert", artifact="sub-{subject}/ses-{session}/anat")
    assert T.run_task(ds, "convert:subject-43_session-a") == "ran"
    scan = Path(ds.path) / "sub-43" / "ses-a" / "anat" / "scan.dat"
    assert scan.is_symlink()
    lines = R.report(ds, "task", "convert:subject-43_session-a", "success", "", None, None)
    assert lines == ["artifacts: 1 files"]
    assert not scan.is_symlink() and scan.read_bytes().startswith(b"mri ")
    # the pushed commit still has it annexed
    mode = ds.repo.call_git(["ls-tree", "HEAD", "sub-43/ses-a/anat/scan.dat"]).split()[0]
    assert mode == "120000"


def test_check_artifacts_are_not_modifications(project, tmp_path):  # noqa: F811
    ds = annexed_session(project, tmp_path, "44")
    image = ds.config.get("datalad.containers.validate.image")
    for key, value in [("image", image), ("cmdexec", "sh {img} {cmd}"),
                       ("faire-check", "blocking"), ("faire-stage", "collection"),
                       ("faire-cmd", "copy report README.md")]:
        ds.config.set(f"datalad.containers.reporter.{key}", value, scope="local")
    [r] = T.run_checks(ds, "collection", only="reporter")
    assert not r.passed and r.modified == ["?? report/README.md"]
    ds.config.set("datalad.containers.reporter.faire-artifact", "report", scope="local")
    (Path(ds.path) / "report" / "README.md").unlink()
    [r] = T.run_checks(ds, "collection", only="reporter")
    assert r.passed and r.modified == []


# -- report links ---------------------------------------------------------------------------


def pull_request(tmp_path, branch="convert/subject-01_session-a"):
    platform = FakePlatform(tmp_path / "platform")
    repo = platform.ensure_repository("lab/study/rawdata")
    pr = platform.ensure_pull_request(repo, branch, "dev", "Session", "")
    return platform, repo, pr.number


def test_linked_and_rerun(project, tmp_path):  # noqa: F811
    ds = annexed_session(project, tmp_path, "45")
    entry(ds, "convert", artifact=["sub-{subject}/ses-{session}/anat"],
          report="sub-{subject}/ses-{session}/anat/*.dat", artifact_when="always")
    T.run_task(ds, "convert:subject-45_session-a")
    platform, repo, number = pull_request(tmp_path, f"convert/{LABEL.format('45')}")
    platform.comment(repo, number, "a reviewer's comment")
    R.record(platform, repo, number, "validate", "- **validate**: success: no report")
    R.report(ds, "task", "convert:subject-45_session-a", "failed",
             "https://git/x/-/jobs/1", platform, repo)
    ours = [b for _, b in platform.comments(repo, number) if b.startswith(R.MARKER)]
    assert len(ours) == 1
    assert ("- **convert**: failed: [sub-45/ses-a/anat/scan.dat]"
            "(https://git/x/-/jobs/1/artifacts/file/sub-45/ses-a/anat/scan.dat)") in ours[0]
    R.report(ds, "task", "convert:subject-45_session-a", "success",
             "https://git/x/-/jobs/2", platform, repo)
    [body] = [b for _, b in platform.comments(repo, number) if b.startswith(R.MARKER)]
    assert "jobs/2/" in body and "jobs/1/" not in body
    assert "- **validate**: success" in body  # other lines kept
    assert "a reviewer's comment" in [b for _, b in platform.comments(repo, number)]


class SlowPlatform(FakePlatform):
    """Reads return a snapshot, then let other jobs run: concurrent read-modify-write."""

    def comments(self, repo, number):
        out = super().comments(repo, number)
        time.sleep(0.02)
        return out


def test_parallel_jobs(tmp_path):
    platform = SlowPlatform(tmp_path / "platform")
    repo = platform.ensure_repository("lab/study/rawdata")
    number = platform.ensure_pull_request(repo, "convert/s", "dev", "Session", "").number
    names = [f"rule{i}" for i in range(5)]
    jobs = [threading.Thread(target=R.record, args=(platform, repo, number, n,
                                                    f"- **{n}**: success: no report"),
                             kwargs={"wait": 0.05}) for n in names]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join()
    ours = [b for _, b in platform.comments(repo, number) if b.startswith(R.MARKER)]
    assert len(ours) == 1
    assert all(f"- **{n}**: success" in ours[0] for n in names)


def test_links_on_gitlab_pages(monkeypatch):
    for key, value in (("CI_PAGES_DOMAIN", "pages.example.org"), ("CI_JOB_ID", "336"),
                       ("CI_PROJECT_PATH", "lab/study/rawbids"), ("CI_SERVER_PROTOCOL", "https")):
        monkeypatch.setenv(key, value)
    assert R.line("mriqc", "success", "https://git/x/-/jobs/336", ["reports/a b.html"]) == (
        "- **mriqc**: success: [reports/a b.html](https://pages.example.org/lab/-/study/rawbids"
        "/-/jobs/336/artifacts/reports/a%20b.html)")
