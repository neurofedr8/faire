"""Hugging Face distributions against huggingface.co (opt-in).

Set HF_TOKEN (write access) and FAIRE_TEST_HF_NAMESPACE (a user or organisation). Each run
has faire create a private dataset repository there, and deletes it afterwards.
"""

import json
import os
import urllib.request
import uuid

import pytest
from datalad.api import clone, create

from faire import remotes
from faire.distribution import push_history, release_refs

NAMESPACE = os.environ.get("FAIRE_TEST_HF_NAMESPACE")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not (NAMESPACE and os.environ.get("HF_TOKEN")),
                       reason="no Hugging Face account configured"),
]


@pytest.fixture
def repository():
    """The URL of a repository that does not exist yet."""
    name = f"faire-live-{uuid.uuid4().hex[:8]}"
    yield f"https://huggingface.co/datasets/{NAMESPACE}/{name}"
    request = urllib.request.Request(
        "https://huggingface.co/api/repos/delete", method="DELETE",
        data=json.dumps({"type": "dataset", "name": name, "organization": NAMESPACE}).encode(),
        headers={"Authorization": f"Bearer {os.environ['HF_TOKEN']}",
                 "Content-Type": "application/json", "User-Agent": "faire-tests"})
    urllib.request.urlopen(request).close()


def test_release_clones_from_hugging_face(tmp_path, repository):
    ds = create(tmp_path / "ds", result_renderer="disabled")
    (ds.pathobj / "data.bin").write_bytes(os.urandom(2048))
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["tag", "-a", "v1", "-m", "v1"])
    spec = remotes.RemoteSpec("release-hub", repository, "anything", "release")

    remotes.create(ds, spec, storage_only=False)
    ds.repo.call_annex(["copy", "--auto", "--to", spec.name, "."])
    refs = release_refs("v1")
    push_history(ds, spec.name, refs, remotes.replaceable(ds, spec.name, refs))
    remotes.push_mirrors(ds, spec.name, refs)

    copy = clone(source=repository, path=tmp_path / "clone", result_renderer="disabled")
    copy.get("data.bin", result_renderer="disabled")
    assert (copy.pathobj / "data.bin").read_bytes() == (ds.pathobj / "data.bin").read_bytes()
