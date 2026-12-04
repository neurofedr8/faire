"""Configuration learned from pilots, on a fake platform driven the way CI drives faire (see
test_e2e): a proposal entry lists the file names of `pilot` into `.proto/names`, a check
configured by it fails on names it does not list, and a regular session is used as pilot."""

import pytest
import yaml
from datalad.api import Dataset

from conftest import make_env, reference_doc, write_doc
from faire import tasks as T
from faire.indexing import Indexer
from faire.plan import Plan
from faire.platform.fake import FakePlatform
from faire.project import Project
from test_e2e import CI, GROUP
from test_tasks import received

RAW = "rawdata"
NAMES = ".proto/names"
IMAGE = "code/containers/images/toy-1.0.sh"
ENTRIES = {
    "protocol": {"faire-propose": ".proto", "faire-cmd": f"list {NAMES} sub-*",
                 "faire-runner": "apptainer"},
    "conform": {"faire-check": "blocking", "faire-stage": "collection",
                "faire-config": ".proto",
                "faire-input": "sub-{subject}/ses-{session}/anat/*.dat",
                "faire-cmd": f"conform {NAMES} sub-{{subject}}/ses-{{session}}"},
}


def label(subject: str) -> str:
    return f"subject-{subject}_session-a"


@pytest.fixture
def study(tmp_path, reference, templates_root, monkeypatch):
    env = make_env(tmp_path, templates_root)
    doc = reference_doc(env, reference)
    platform = FakePlatform(env.root / "platform", group=GROUP)
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc),
                   env.root / "work", platform)
    assert proj.init().differences == []
    ci = CI(platform, env.root / "ci", monkeypatch)
    ds = ci.clone(RAW, "base")
    for name, props in ENTRIES.items():
        for key, value in {"image": IMAGE, "cmdexec": "sh {img} {cmd}", **props}.items():
            ds.repo.call_git(["config", "-f", ".datalad/config",
                              f"datalad.containers.{name}.{key}", value])
    ds.save(message="protocol entries", result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "base"])
    ci.pipeline(RAW, "base")
    return proj, platform, ci


def scan(proj, ci, subject, files):
    instance = f"sourcedata/dicoms/{proj.plan.datasets['dicoms'].instruments[0].instance}"
    ci.count += 1
    Indexer(Dataset(proj.path(instance))).index(received(
        ci.root / f"in{ci.count}", f"sub-{subject}_ses-a", "PrismaFit16001", files))
    ci.pipeline(instance, "dev")


def jobs(ci, branch):
    ds = ci.clone(RAW, branch)
    code, out = ci.faire(ds, "faire plan --ci-render gitlab")
    assert code == 0, out
    return yaml.safe_load(out)


def use_as_pilot(ci, subject) -> tuple[int, str]:
    """The manual use-as-pilot job of the session's settled pipeline, then `pilot`'s."""
    ds = ci.clone(RAW, f"convert/{label(subject)}")
    ci.current = f"{GROUP}/{RAW}"
    ci.mp.setenv("CI_COMMIT_SHA", ds.repo.get_hexsha())
    code, out = ci.faire(ds, "faire merge --pilot")
    if code == 0:
        ci.pipeline(RAW, "pilot")
    return code, out


def show(platform, ref, path=NAMES) -> list[str]:
    repo = Dataset(platform.get_repository(f"{GROUP}/{RAW}").url).repo
    return repo.call_git(["show", f"{ref}:{path}"]).split()


def heads(platform) -> dict[str, str]:
    repo = Dataset(platform.get_repository(f"{GROUP}/{RAW}").url).repo
    out = repo.call_git(["for-each-ref", "--format=%(refname:strip=2) %(objectname)"])
    return dict(line.split() for line in out.splitlines())


def proposals(platform):
    repo = platform.get_repository(f"{GROUP}/{RAW}")
    return [pr for pr in platform.open_pull_requests(repo) if pr.source == "propose/protocol"]


def test_configuration_from_pilots(study):
    proj, platform, ci = study
    s1 = f"convert/{label('01')}"

    # no configuration yet: the configured check is not planned, the session can merge
    scan(proj, ci, "01", {"t1.dat": b"mri 01"})
    ci.mark_missing(RAW, s1, "physio")
    planned = jobs(ci, s1)
    assert "check-conform" not in planned and "check-validate" in planned
    assert planned["use-as-pilot"]["needs"] == ["check-completeness", "check-validate"]
    assert planned["merge"]["needs"] == ["check-completeness", "check-validate"]
    ds = ci.clone(RAW, s1)
    code, out = ci.faire(ds, "faire test --stage collection")
    assert code == 0 and "conform: not applicable" in out and ".proto absent" in out

    # first pilot: the regular session is used as pilot, and stays open
    assert use_as_pilot(ci, "01")[0] == 0
    assert s1 in heads(platform)
    [pr] = proposals(platform)
    assert pr.draft and pr.target == "base"
    assert show(platform, "propose/protocol") == ["t1.dat"]

    # output unchanged: nothing pushed
    before = heads(platform)
    code, out = ci.faire(ci.clone(RAW, "pilot"), "faire propose")
    assert code == 0 and "protocol: unchanged" in out
    assert heads(platform) == before

    # the proposal is merged, with a manual edit on base; the session is re-checked
    ci.platform_merge(RAW, "propose/protocol", "base")
    assert ci.failed_checks[(RAW, s1)] == [], "\n".join(ci.log)
    ci.merge(RAW, s1, "dev")
    ds = ci.clone(RAW, "base")
    (ds.pathobj / NAMES).write_text("extra.dat\nt1.dat\n")
    ds.save(message="allow extra", result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "base"])
    ci.pipeline(RAW, "base")

    # a session with an unknown file fails the configured check only
    s2 = f"convert/{label('02')}"
    scan(proj, ci, "02", {"t1.dat": b"mri 02", "t2.dat": b"t2 02"})
    ci.mark_missing(RAW, s2, "physio")
    assert ci.failed_checks[(RAW, s2)] == ["check-conform"]

    # used as pilot: the new name is proposed, the edit on base is kept
    assert use_as_pilot(ci, "02")[0] == 0
    assert show(platform, "propose/protocol") == ["extra.dat", "t1.dat", "t2.dat"]
    assert show(platform, "gen/protocol") == ["t1.dat", "t2.dat"]

    # conflicting edit: a reviewer changes a line of the proposal the next output changes too
    ds = ci.clone(RAW, "propose/protocol")
    (ds.pathobj / NAMES).write_text("extra.dat\nt1.dat\nt2w.dat\n")
    ds.save(message="rename", result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "propose/protocol"])
    edited = heads(platform)["propose/protocol"]
    scan(proj, ci, "03", {"t1.dat": b"mri 03", "t2.dat": b"t2 03", "t3.dat": b"t3 03"})
    ci.mark_missing(RAW, f"convert/{label('03')}", "physio")
    ds = ci.clone(RAW, f"convert/{label('03')}")
    ci.mp.setenv("CI_COMMIT_SHA", ds.repo.get_hexsha())
    assert ci.faire(ds, "faire merge --pilot")[0] == 0
    code, out = ci.faire(ci.clone(RAW, "pilot"), "faire propose")
    assert code != 0 and NAMES in out
    assert show(platform, "gen/protocol") == ["t1.dat", "t2.dat", "t3.dat"]
    assert heads(platform)["propose/protocol"] == edited

    # the session settles again once the conflict is resolved: the configuration applies
    ds = ci.clone(RAW, "propose/protocol")
    ds.repo.call_git(["merge", "-q", "-X", "ours", "--no-edit", "refs/remotes/origin/gen/protocol"])
    (ds.pathobj / NAMES).write_text("extra.dat\nt1.dat\nt2.dat\nt3.dat\n")
    ds.save(message="resolve", result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "propose/protocol"])
    ci.platform_merge(RAW, "propose/protocol", "base")
    assert ci.failed_checks[(RAW, s2)] == [], "\n".join(ci.log)


def test_pilot_gate_and_pilot_sessions(study):
    proj, platform, ci = study
    s4 = f"convert/{label('04')}"
    scan(proj, ci, "04", {"bad.dat": b"mri 04"})
    ci.mark_missing(RAW, s4, "physio")
    assert ci.failed_checks[(RAW, s4)] == ["check-validate"]

    # another blocking check fails: use as pilot fails (outside CI, the checks run first)
    ds = ci.clone(RAW, s4)
    ci.current = f"{GROUP}/{RAW}"
    ci.mp.delenv("CI_COMMIT_SHA", raising=False)
    before = heads(platform)["pilot"]
    code, out = ci.faire(ds, "faire merge --pilot")
    assert code != 0 and "blocking checks fail" in out
    assert heads(platform)["pilot"] == before

    # configuration present: on a pilot session, the configured check is advisory
    ds = ci.clone(RAW, s4)
    (ds.pathobj / NAMES).parent.mkdir()
    (ds.pathobj / NAMES).write_text("t1.dat\n")
    ds.save(message="config", result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", f"convert-pilot/{label('04')}"])
    pipe = T.pipeline(ds, f"convert-pilot/{label('04')}")
    blocking = {c.name: c.blocking for c in pipe.checks}
    assert blocking["conform"] is False and blocking["validate"] is True
    assert pipe.pilot_gate_excludes is None
    pipe = T.pipeline(ds, s4)
    assert pipe.pilot_gate_excludes == ("conform",)
    pilot = T.pipeline(ci.clone(RAW, "pilot"), "pilot")
    assert pilot.jobs == [("propose", "faire propose")]
    assert yaml.safe_load(T.render_gitlab(pilot))["propose"]["tags"] == ["apptainer"]

    # out of bounds: a proposal entry writing elsewhere fails and pushes nothing
    ds = ci.clone(RAW, "pilot")
    for key, value in {"image": IMAGE, "cmdexec": "sh {img} {cmd}", "faire-propose": ".early",
                       "faire-cmd": "list .early/names sub-* && touch x"}.items():
        ds.config.set(f"datalad.containers.early.{key}", value, scope="local")
    code, out = ci.faire(ds, "faire propose")  # `early` runs first, and fails
    assert code != 0 and "early wrote outside .early: x" in out
    assert not [b for b in heads(platform) if b.startswith("gen/")]


def test_inputs_absent(study):
    proj, platform, ci = study
    s5 = f"convert/{label('05')}"
    scan(proj, ci, "05", {"t1.dat": b"mri 05"})
    ds = ci.clone(RAW, s5)
    for key, value in {"image": IMAGE, "cmdexec": "sh {img} {cmd}",
                       "faire-check": "blocking", "faire-stage": "collection",
                       "faire-input": "sub-{subject}/ses-{session}/func/*.log",
                       "faire-cmd": "summary ."}.items():
        ds.config.set(f"datalad.containers.physio-check.{key}", value, scope="local")
    checks, skipped = T.check_list(ds, "collection", label("05"))
    assert "physio-check" not in [c.name for c in checks]
    assert ("physio-check", "no input of the sample") in skipped
