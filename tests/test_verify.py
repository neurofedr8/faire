"""`faire verify`: each distribution's storage holds what it wants (RIA, plain sibling)."""

import os
from pathlib import Path

import pytest
from datalad.api import Dataset, clone

from conftest import by_id, make_env, reference_doc, write_doc
from faire import tasks as T
from faire.distribution import sync, verify
from faire.plan import Plan
from faire.project import Project


@pytest.fixture(scope="module")
def setup(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("verify"), templates_root)
    doc = reference_doc(env, reference)
    by_id(doc, "bids")["distribution"] += [
        env.dist("Shared", "accepted", str(env.root / "shared" / "bids")),
        env.dist("Archive", "release", f"ria+file://{env.root / 'release-ria'}"),
    ]
    plan = Plan.from_document(doc)
    proj = Project(plan, write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    ds = clone(source=str(proj.path("rawdata")), path=str(env.root / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", "dev", "refs/remotes/origin/dev"])
    for name in ("a.bin", "b.bin"):
        (Path(ds.path) / name).write_bytes(b"\0" + name.encode())
    ds.save(result_renderer="disabled")
    sync(plan, ds, "collection", ["dev"])
    sync(plan, ds, "accepted", ["dev"])
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "dev", "git-annex"])
    return env, plan, proj, ds


def push(ds, *refs):
    """Push after merging the git-annex branch other clones pushed."""
    ds.repo.call_git(["fetch", "-q", "origin"])
    ds.repo.call_annex(["merge"])
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", *refs, "git-annex"])


def fresh(setup, path):
    """A CI-like clone of dev, holding no content."""
    _, _, proj, _ = setup
    ds = clone(source=str(proj.path("rawdata")), path=str(path), result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-B", "dev", "refs/remotes/origin/dev"])
    return ds


def by_title(result):
    return {v.title: v for v in result.remotes}


def lose(store: Path, ds: Dataset, path: str) -> None:
    """Delete a file's content from a store behind git-annex's back."""
    key = ds.repo.call_annex(["lookupkey", path]).strip()
    for root, dirs, files in os.walk(store):
        for d in dirs:
            os.chmod(os.path.join(root, d), 0o755)
        if key in files:
            os.remove(os.path.join(root, key))


def test_everything_held(setup, tmp_path):
    _, plan, _, _ = setup
    result = verify(plan, fresh(setup, tmp_path / "v"), ["dev"])
    assert result.ok
    remotes = by_title(result)
    assert remotes["Site storage"].line().endswith(": 2 checked, 0 not sent, 0 missing")
    assert remotes["Shared"].checked == 2
    assert remotes["Archive"].state == "not created"
    assert result.lacking_copies is None


def test_lost_content_reported_and_resent(setup, tmp_path):
    env, plan, _, ds = setup
    lose(env.root / "ria", ds, "a.bin")
    # fast: the location log only, so the loss goes unnoticed
    assert verify(plan, fresh(setup, tmp_path / "fast"), ["dev"], fast=True).ok
    result = verify(plan, fresh(setup, tmp_path / "v"), ["dev"])
    assert not result.ok
    site = by_title(result)["Site storage"]
    assert (site.state, site.missing) == ("gaps", ["a.bin"])
    # the correction reached origin: the next sync sends the content again
    ds.repo.call_git(["fetch", "-q", "origin"])
    ds.repo.call_annex(["merge"])
    assert sync(plan, ds, "collection", ["dev"])[0].endswith("1 files sent")
    push(ds)
    assert verify(plan, fresh(setup, tmp_path / "again"), ["dev"]).ok


def test_wanted_but_never_sent(setup, tmp_path):
    _, plan, _, ds = setup
    (Path(ds.path) / "c.bin").write_bytes(b"\0c")
    ds.save(result_renderer="disabled")
    push(ds, "dev")
    result = verify(plan, fresh(setup, tmp_path / "v"), ["dev"], fast=True)
    assert not result.ok
    assert by_title(result)["Shared"].not_sent == ["c.bin"]
    assert any(line == "  not sent: c.bin" for line in result.lines())
    sync(plan, ds, "collection", ["dev"])
    sync(plan, ds, "accepted", ["dev"])
    push(ds, "dev")


def test_numcopies_set_by_hand(setup, tmp_path):
    _, plan, _, ds = setup
    ds.repo.call_annex(["numcopies", "4"])  # this clone, Site storage, Shared: 3
    push(ds)
    result = verify(plan, fresh(setup, tmp_path / "v"), ["dev"], fast=True)
    assert not result.ok and result.numcopies == 4
    assert result.lacking_copies == ["a.bin", "b.bin", "c.bin"]


def test_verify_pipeline(setup, monkeypatch):
    _, _, _, ds = setup
    monkeypatch.setenv("FAIRE_VERIFY", "1")
    pipe = T.pipeline(ds, "dev", sync=True)
    assert pipe.jobs == [("verify", "faire verify")] and not pipe.tasks
    rendered = T.render_gitlab(pipe)
    assert "faire verify" in rendered and "faire-verify.json" in rendered
    assert "sync" not in rendered


def test_cli_exit_and_report(setup, tmp_path):
    import json

    from click.testing import CliRunner

    from faire.cli import main

    env, _, _, _ = setup
    ds = fresh(setup, tmp_path / "v")  # numcopies 4 is still set: files lack copies
    report = tmp_path / "report.json"
    out = CliRunner().invoke(main, ["verify", "--dataset", ds.path, "--fast",
                                    "--dmp", str(env.root / "dmp.json"),
                                    "--report", str(report)])
    assert out.exit_code == 1, out.output
    assert "Site storage (collection-site-storage): 3 checked" in out.output
    assert "numcopies 4: 3 files lacking copies" in out.output
    data = json.loads(report.read_text())
    assert not data["ok"] and data["lacking_copies"] == ["a.bin", "b.bin", "c.bin"]
