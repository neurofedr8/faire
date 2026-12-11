"""git-annex metadata set by a rule's command decides which collection store gets a file."""

from pathlib import Path

import pytest
from datalad.api import Dataset, clone

from conftest import by_id, make_env, reference_doc, write_doc
from faire import tasks as T
from faire.branches import bump_source, start_session
from faire.indexing import Indexer
from faire.plan import Plan
from faire.project import Project

TAG = "distribution-restrictions"
STREAM = "sourcedata/dicoms/a_PrismaFit16001"
OPEN, SENSITIVE = "collection-site-storage", "collection-sensitive-storage"

# the files are binary (a NUL byte), so annexed; a command adds a file before it tags it
TOOL = """#!/bin/sh
set -e
op=$1; dir=$2
case "$op" in
  split) mkdir -p "$dir"
         printf '\\0%s face' "$dir" > "$dir/face.bin"
         printf '\\0%s rest' "$dir" > "$dir/rest.bin"
         git annex add "$dir"
         git annex metadata -s distribution-restrictions=sensitive "$dir/face.bin" ;;
  lift|keep) printf ' defaced' >> "$dir/face.bin"
         git annex add "$dir/face.bin"
         if [ "$op" = lift ]; then
           git annex metadata --remove distribution-restrictions "$dir/face.bin"
         fi ;;
esac
"""

ENTRIES = """
[datalad "containers.split"]
	image = code/tool.sh
	cmdexec = sh {img} {cmd}
	faire-sourcedata = dicoms
	faire-input = sourcedata/dicoms/*/sub-{subject}/ses-{session}/*.dat
	faire-output = out/sub-{subject}
	faire-cmd = split out/sub-{subject}
""" + "".join(f"""
[datalad "containers.{name}"]
	image = code/tool.sh
	cmdexec = sh {{img}} {{cmd}}
	faire-sourcedata = .
	faire-input = out/sub-{{subject}}/face.bin
	faire-output = out/sub-{{subject}}/face.bin
	faire-cmd = {name} out/sub-{{subject}}
""" for name in ("lift", "keep"))


@pytest.fixture(scope="module")
def project(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("restricted"), templates_root)
    doc = reference_doc(env, reference)
    by_id(doc, "bids")["distribution"] = [
        env.dist("Site storage", "collection", f"ria+file://{env.root / 'ria'}",
                 f"not metadata={TAG}=*"),
        env.dist("Sensitive storage", "collection", f"ria+file://{env.root / 'sensitive'}",
                 f"metadata={TAG}=*"),
    ]
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    return proj


def split_session(project, tmp: Path, subject: str) -> tuple[Dataset, str]:
    """A session of the dataset, with the test rules, on which ``split`` has run."""
    label = f"subject-{subject}_session-a"
    item = tmp / "in" / f"sub-{subject}_ses-a"
    item.mkdir(parents=True)
    (item / "instrument.txt").write_text("PrismaFit16001")
    (item / "scan.dat").write_bytes(subject.encode())
    Indexer(Dataset(project.path(STREAM))).index(tmp / "in")
    ds = clone(source=str(project.path("rawdata")), path=str(tmp / "clone"),
               result_renderer="disabled")
    start_session(ds, label)
    bump_source(ds, STREAM)
    (Path(ds.path) / "code").mkdir(exist_ok=True)
    (Path(ds.path) / "code" / "tool.sh").write_text(TOOL)
    with (Path(ds.path) / ".datalad" / "config").open("a") as config:
        config.write(ENTRIES)
    ds.save(path=["code/tool.sh", ".datalad/config"], to_git=True, result_renderer="disabled")
    ds.config.reload(force=True)
    assert T.run_task(ds, f"split:{label}") == "ran"
    return ds, label


def key(ds: Dataset, path: str) -> str:
    return ds.repo.call_annex(["lookupkey", path]).strip()


def stores(ds: Dataset, content: str) -> set[str]:
    """The collection stores recorded as holding the key ``content``."""
    names = {ds.config.get(f"remote.{n}.annex-uuid"): n for n in (OPEN, SENSITIVE)}
    [record] = ds.repo.call_annex_records(["whereis", f"--key={content}"])
    return {names[w["uuid"]] for w in record["whereis"] if w["uuid"] in names}


def test_restricted_output(project, tmp_path):
    ds, label = split_session(project, tmp_path, "01")
    face, rest = "out/sub-01/face.bin", "out/sub-01/rest.bin"
    assert stores(ds, key(ds, face)) == {SENSITIVE}
    assert stores(ds, key(ds, rest)) == {OPEN}
    fresh = clone(source=str(project.path("rawdata")), path=str(tmp_path / "fresh"),
                  result_renderer="disabled")
    fresh.repo.call_git(["checkout", "-q", "-b", "x", f"refs/remotes/origin/convert/{label}"])
    assert f"{TAG}=sensitive" in fresh.repo.call_annex(["metadata", face])


def test_tag_lifted(project, tmp_path):
    ds, label = split_session(project, tmp_path, "02")
    face = "out/sub-02/face.bin"
    before = key(ds, face)
    assert T.run_task(ds, f"lift:{label}") == "ran"
    assert key(ds, face) != before
    assert stores(ds, key(ds, face)) == {OPEN}
    assert stores(ds, before) == {SENSITIVE}


def test_rewritten_and_still_tagged(project, tmp_path):
    ds, label = split_session(project, tmp_path, "03")
    face = "out/sub-03/face.bin"
    before = key(ds, face)
    assert T.run_task(ds, f"keep:{label}") == "ran"
    assert key(ds, face) != before
    assert stores(ds, key(ds, face)) == {SENSITIVE}
