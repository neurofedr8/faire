"""Completeness against the plan's session sets (`faire.session_sets`)."""

import pytest
from datalad.api import Dataset

from conftest import make_env, reference_doc, write_doc
from faire import lifecycle as L
from faire import tasks as T
from faire.plan import Plan
from faire.project import Project
from test_lifecycle import bids, mri, on, physio


def make_project(tmp_path_factory, reference, templates_root, sets):
    env = make_env(tmp_path_factory.mktemp("sets"), templates_root)
    doc = reference_doc(env, reference)
    doc["dmp"]["faire"]["session_sets"] = sets
    proj = Project(Plan.from_document(doc), write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    return proj


@pytest.fixture(scope="module")
def alone(tmp_path_factory, reference, templates_root):
    """A session holds the MRI stream or the physio stream, not both."""
    return make_project(tmp_path_factory, reference, templates_root, [["dicoms"], ["physio"]])


@pytest.fixture(scope="module")
def together(tmp_path_factory, reference, templates_root):
    """A session holds both streams, or physio alone."""
    return make_project(tmp_path_factory, reference, templates_root,
                        [["dicoms", "physio"], ["physio"]])


def converted(project, tmp_path, subject):
    ds = bids(project, tmp_path, f"bids{subject}")
    L.update(ds)
    on(ds, f"convert/subject-{subject}_session-a")
    T.run_all(ds)
    L.record_status(ds)
    return ds, f"subject-{subject}_session-a"


def test_session_of_its_own_set(alone, tmp_path):
    mri(alone, tmp_path, "06")
    ds, label = converted(alone, tmp_path, "06")
    assert L.current(ds, label) == {"dicoms": "present"}  # no column for the other stream
    assert L.completeness(ds, label)[0]


def test_stray_stream(alone, tmp_path):
    mri(alone, tmp_path, "07")
    physio(alone, tmp_path, "07")
    ds, label = converted(alone, tmp_path, "07")
    ok, text = L.completeness(ds, label)
    assert not ok and "no session set holds dicoms, physio" in text
    with pytest.raises(L.LifecycleError):
        L.mark(ds, "physio", "reviewer", push=False)


def test_forgotten_stream_and_waiver(together, tmp_path):
    mri(together, tmp_path, "08")
    ds, label = converted(together, tmp_path, "08")
    ok, text = L.completeness(ds, label)
    assert not ok and "pending: physio" in text
    assert L.mark(ds, "physio", "reviewer", push=False) == "missing"
    ok, text = L.completeness(ds, label)
    assert ok and "physio (missing)" in text


def test_physio_alone_matches_its_set(together, tmp_path):
    physio(together, tmp_path, "09")
    ds = bids(together, tmp_path, "bids09")
    L.update(ds)
    assert L.session_streams(ds, "subject-09_session-a") == (frozenset({"physio"}), {"physio"})
