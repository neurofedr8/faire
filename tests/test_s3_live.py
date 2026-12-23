"""S3 distributions against a real object store (opt-in; Silo in the tool's CI).

Set FAIRE_TEST_S3_HOST (e.g. `localhost`), AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY, and
optionally FAIRE_TEST_S3_PORT (default 9000), FAIRE_TEST_S3_PROTOCOL (default `http`) and
FAIRE_TEST_S3_BUCKET (default `faire-test`). Each run stores under a new prefix of the bucket.
"""

import os
import uuid
from pathlib import Path

import pytest
from datalad.api import clone
from datalad.runner.exception import CommandError

from conftest import by_id, make_env, reference_doc, write_doc
from faire import layout, remotes
from faire.distribution import sync
from faire.plan import Plan, s3_parameters
from faire.project import Project

HOST = os.environ.get("FAIRE_TEST_S3_HOST")
PORT = os.environ.get("FAIRE_TEST_S3_PORT", "9000")
PROTOCOL = os.environ.get("FAIRE_TEST_S3_PROTOCOL", "http")
BUCKET = os.environ.get("FAIRE_TEST_S3_BUCKET", "faire-test")
RUN = uuid.uuid4().hex[:8]
INSTANCES = ("a_PrismaFit16001", "a_Skyra45012")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (HOST and os.environ.get("AWS_ACCESS_KEY_ID")
             and os.environ.get("AWS_SECRET_ACCESS_KEY")),
        reason="no S3 store configured"),
]


@pytest.fixture(scope="module", autouse=True)
def loopback_allowed():
    """git-annex refuses loopback addresses unless allowed; `localhost` may be IPv4 or IPv6."""
    with pytest.MonkeyPatch.context() as mp:
        n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
        mp.setenv(f"GIT_CONFIG_KEY_{n}", "annex.security.allowed-ip-addresses")
        mp.setenv(f"GIT_CONFIG_VALUE_{n}", "127.0.0.1 ::1")
        mp.setenv("GIT_CONFIG_COUNT", str(n + 1))
        yield


def s3(prefix: str) -> str:
    return ("datalad-annex::?type=S3&encryption=none"
            f"&bucket={BUCKET}&fileprefix={RUN}/{prefix}&host={HOST}&port={PORT}"
            f"&protocol={PROTOCOL}&requeststyle=path&signature=v4")


@pytest.fixture(scope="module")
def setup(tmp_path_factory, reference, templates_root):
    env = make_env(tmp_path_factory.mktemp("s3"), templates_root)
    doc = reference_doc(env, reference)
    dicoms = by_id(doc, "dicoms")
    dicoms["technical_resource"].append(
        {"name": "Skyra45012", "faire": {"instrument_id": "Skyra45012", "site": "a"}})
    dicoms["distribution"].append(env.dist("Lab S3", "collection", s3("dicoms/")))
    by_id(doc, "bids")["distribution"] += [
        env.dist("Lab S3", "accepted", s3("rawbids/")),
        env.dist("Open S3", "accepted", s3("open/")),
        env.dist("Lab S3 release", "release", s3("rawbids-release/")),
    ]
    plan = Plan.from_document(doc)
    proj = Project(plan, write_doc(env.root / "dmp.json", doc), env.root / "w")
    proj.init()
    ds = clone(source=str(proj.path("rawdata")), path=str(env.root / "c"),
               result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-b", "dev", "refs/remotes/origin/dev"])
    (Path(ds.path) / "data.bin").write_bytes(b"\0accepted")
    ds.save(result_renderer="disabled")
    ds.repo.call_git(["push", "-q", "--no-verify", "origin", "dev", "git-annex"])
    return env, plan, proj, ds


def test_stream_instances_under_their_prefix(setup):
    _, _, proj, _ = setup
    for instance in INSTANCES:
        unit = next(u for u in layout.units(proj.plan) if u.label == f"dicoms/{instance}")
        ds = proj.dataset(unit)
        config = next(c for c in ds.repo.get_special_remotes().values()
                      if c.get("name") == "collection-lab-s3")
        assert config["fileprefix"] == f"{RUN}/dicoms/{instance}/"
        (Path(ds.path) / f"{instance}.dcm").write_bytes(instance.encode())
        ds.save(result_renderer="disabled")
        remotes.verify(ds, "collection-lab-s3")
        ds.repo.call_annex(["copy", "--to", "collection-lab-s3", f"{instance}.dcm"])
        assert "collection-lab-s3" in ds.repo.call_annex(["whereis", f"{instance}.dcm"])


def test_accepted_is_content_only(setup):
    _, plan, _, ds = setup
    sync(plan, ds, "accepted", ["dev"], only="Lab S3")
    assert "accepted-lab-s3" in ds.repo.call_annex(["whereis", "data.bin"])
    assert not ds.config.get("remote.accepted-lab-s3.url")


WRONG = "not-a-credential"


def add_file(ds, name: str) -> None:
    (Path(ds.path) / name).write_bytes(f"{RUN}{name}".encode())
    ds.save(result_renderer="disabled")


def test_a_distribution_uses_its_own_pair_over_the_default(setup, monkeypatch):
    """``OPEN_S3_*`` is the only pair that works here: the default one is wrong."""
    _, plan, _, ds = setup
    real = {k: os.environ[k] for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")}
    monkeypatch.setenv("OPEN_S3_ACCESS_KEY_ID", real["AWS_ACCESS_KEY_ID"])
    monkeypatch.setenv("OPEN_S3_SECRET_ACCESS_KEY", real["AWS_SECRET_ACCESS_KEY"])
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", WRONG)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", WRONG)
    sync(plan, ds, "accepted", ["dev"], only="Open S3")
    assert "accepted-open-s3" in ds.repo.call_annex(["whereis", "data.bin"])
    assert os.environ["AWS_ACCESS_KEY_ID"] == WRONG  # the default pair is back


def test_a_wrong_own_pair_is_not_replaced_by_the_default(setup, monkeypatch):
    """The default pair is right, but ``LAB_S3_*`` is set and wrong: the transfer must fail."""
    _, plan, _, ds = setup
    add_file(ds, "late.bin")
    monkeypatch.setenv("LAB_S3_ACCESS_KEY_ID", WRONG)
    monkeypatch.setenv("LAB_S3_SECRET_ACCESS_KEY", WRONG)
    with pytest.raises(Exception):  # noqa: B017 - git-annex's refusal, however it is raised
        sync(plan, ds, "accepted", ["dev"], only="Lab S3")
    assert "accepted-lab-s3" not in ds.repo.call_annex(["whereis", "late.bin"])
    assert os.environ["AWS_ACCESS_KEY_ID"] != WRONG


def test_no_credential_is_left_in_the_dataset(setup):
    _, _, _, ds = setup
    secret = os.environ["AWS_SECRET_ACCESS_KEY"].encode()
    git = Path(ds.path) / ".git"
    for path in git.rglob("*"):
        if path.is_file() and "objects" not in path.relative_to(git).parts:
            assert secret not in path.read_bytes(), path
    for ref in ("git-annex", "dev"):  # committed history, packed or not
        with pytest.raises(CommandError):  # exit 1: no match
            ds.repo.call_git(["grep", "-F", "-q", secret.decode(), ref])


HISTORY_XFAIL = pytest.mark.xfail(strict=False, reason=(
    "the history copy goes through the same datalad-annex:: remote helper as the release "
    "below, which git-annex refuses on a prefix it has used before (see its skip reason)"))


def restore(url: str, path: Path, branch: str, storage: str):
    """Clone a history copy, check out ``branch`` and enable its content remote."""
    copy = clone(source=url, path=str(path), result_renderer="disabled")
    copy.repo.call_git(["checkout", "-q", "-B", branch, f"refs/remotes/origin/{branch}"])
    copy.repo.enable_remote(storage)  # clones do not enable the project's stores themselves
    remotes.verify(copy, storage)
    return copy


@HISTORY_XFAIL
def test_history_copy_restores_the_dataset(setup, tmp_path):
    _, plan, _, ds = setup
    for _ in range(2):  # the second push goes to a prefix that holds the first
        lines = sync(plan, ds, "accepted", ["dev"], only="Lab S3")
        assert "history copy failed" not in lines[0]
    copy = restore(s3("rawbids/git/"), tmp_path / "copy", "dev", "accepted-lab-s3")
    assert copy.repo.get_hexsha("dev") == ds.repo.get_hexsha("dev")
    copy.get("data.bin", result_renderer="disabled")
    assert (tmp_path / "copy" / "data.bin").read_bytes() == b"\0accepted"


@HISTORY_XFAIL
def test_stream_instances_keep_separate_history_copies(setup, tmp_path):
    """Each instance's history is under its own prefix, and restores its own content."""
    _, plan, proj, _ = setup
    prefixes = set()
    for instance in INSTANCES:
        unit = next(u for u in layout.units(plan) if u.label == f"dicoms/{instance}")
        ds = proj.dataset(unit)
        branch = ds.repo.get_active_branch()
        lines = sync(plan, ds, "collection", [branch], only="Lab S3")
        assert "history copy failed" not in lines[0]
        prefix = s3_parameters(ds.config.get("remote.collection-lab-s3-git.url"))["fileprefix"]
        assert prefix == f"{RUN}/dicoms/{instance}/git/"
        prefixes.add(prefix)
        copy = restore(s3(f"dicoms/{instance}/git/"), tmp_path / instance, branch,
                       "collection-lab-s3")
        assert copy.repo.get_hexsha(branch) == ds.repo.get_hexsha(branch)
        copy.get(f"{instance}.dcm", result_renderer="disabled")
        assert (tmp_path / instance / f"{instance}.dcm").read_bytes() == instance.encode()
    assert len(prefixes) == len(INSTANCES)


@pytest.mark.skip(reason=(
    "datalad-next's datalad-annex:: remote helper runs a fresh `git annex initremote origin` "
    "in every session; git-annex 10.20261113 refuses it on a prefix whose annex-uuid is "
    "another's, so a second push or a clone fails with 'Cannot reuse this bucket'"))
def test_release_clones_from_s3_alone(setup, tmp_path):
    _, plan, _, ds = setup
    sync(plan, ds, "release", ["dev:refs/heads/main"])
    url = s3("rawbids-release/")
    copy = clone(source=url, path=str(tmp_path / "copy"), result_renderer="disabled")
    assert copy.repo.get_hexsha() == ds.repo.get_hexsha("dev")
    remotes.verify(copy, "release-lab-s3-release-storage")
    copy.get("data.bin", result_renderer="disabled")
    assert (tmp_path / "copy" / "data.bin").read_bytes() == b"\0accepted"
    assert s3_parameters(copy.config.get("remote.origin.url"))["bucket"] == BUCKET
