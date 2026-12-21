import copy
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from faire.cli import main
from faire.plan import Plan
from faire.validate import _validator, validate

EXAMPLE = Path(__file__).parents[1] / "examples" / "madmp" / "single_site.json"
SCHEMA_DIR = Path(__file__).parents[1] / "src" / "faire" / "schema"


@pytest.fixture
def doc():
    return json.loads(EXAMPLE.read_text())


def ds(doc, ident):
    return next(d for d in doc["dmp"]["dataset"] if d["dataset_id"]["identifier"] == ident)


def messages(doc):
    return [str(v) for v in validate(doc)]


def strip_faire(obj):
    if isinstance(obj, dict):
        return {k: strip_faire(v) for k, v in obj.items() if k != "faire"}
    if isinstance(obj, list):
        return [strip_faire(v) for v in obj]
    return obj


def test_example_is_valid(doc):
    assert validate(doc) == []


@pytest.mark.parametrize("name", ["ex9-dmp-long.json", "ex7-dataset-many.json"])
def test_official_examples_pass_base_schema(name):
    official = json.loads((SCHEMA_DIR / name).read_text())
    assert list(_validator("maDMP-schema-1.3.json").iter_errors(official)) == []


def test_extension_removed_is_base_valid(doc):
    assert list(_validator("maDMP-schema-1.3.json").iter_errors(strip_faire(doc))) == []


def test_duplicate_identifier(doc):
    doc["dmp"]["dataset"].append(copy.deepcopy(ds(doc, "fmriprep")))
    ds(doc, "fmriprep")["faire"]["path"] = "derivatives/other"  # keep paths unique
    assert any("duplicate dataset identifier 'fmriprep'" in m for m in messages(doc))


def test_unpinned_template(doc):
    del ds(doc, "bids")["faire"]["template"]["version"]
    assert any("'version' is a required property" in m for m in messages(doc))


def test_superdataset_with_release(doc):
    plan = Plan.from_document(doc)
    assert plan.superdataset.id == "studyx"
    assert [d.stages for d in plan.superdataset.distributions] == [("release",)]


def test_paths_without_superdataset(doc):
    doc["dmp"]["dataset"].remove(ds(doc, "studyx"))
    assert any("none declares '.'" in m for m in messages(doc))


def test_two_superdatasets(doc):
    ds(doc, "fmriprep")["faire"]["path"] = "."
    assert any("already declares path '.'" in m for m in messages(doc))


def test_superdataset_without_sources(doc):
    ds(doc, "studyx")["related_identifier"] = [
        {"identifier": "bids", "type": "other", "relation_type": "IsDerivedFrom"}]
    assert any("must not have sources" in m for m in messages(doc))


def test_derivative_path_valid(doc):
    assert Plan.from_document(doc).datasets["fmriprep"].path == "derivatives/fmriprep"


def test_dot_in_path_segment(doc):
    ds(doc, "fmriprep")["faire"]["path"] = "derivatives/fmri.prep"
    assert any("(fmriprep)" in m and "'.'" in m for m in messages(doc))


def test_nested_paths(doc):
    ds(doc, "fmriprep")["faire"]["path"] = "rawdata/derivatives"
    assert any("nests with the path of 'bids'" in m for m in messages(doc))


def test_stream_with_path(doc):
    ds(doc, "dicoms")["faire"]["path"] = "sourcedata/dicoms"
    assert any("(dicoms)" in m and "must not declare a path" in m for m in messages(doc))


def test_several_sources(doc):
    assert Plan.from_document(doc).datasets["bids"].sources == ("dicoms", "physio", "notes")


def test_unresolved_source(doc):
    ds(doc, "fmriprep")["related_identifier"].append(
        {"identifier": "bidz", "type": "other", "relation_type": "IsDerivedFrom"}
    )
    assert any("source 'bidz' is not in the plan" in m for m in messages(doc))


def test_external_source_ignored(doc):
    ds(doc, "fmriprep")["related_identifier"].append(
        {"identifier": "10.1234/atlas", "type": "doi", "relation_type": "IsDerivedFrom"}
    )
    assert validate(doc) == []
    assert Plan.from_document(doc).datasets["fmriprep"].sources == ("bids",)


def test_cycle(doc):
    ds(doc, "bids")["related_identifier"].append(
        {"identifier": "fmriprep", "type": "other", "relation_type": "IsDerivedFrom"}
    )
    assert any("cycle" in m and "bids" in m and "fmriprep" in m for m in messages(doc))


def test_two_instruments(doc):
    ds(doc, "dicoms")["technical_resource"].append(
        {"name": "Siemens Skyra", "faire": {"instrument_id": "Skyra45012", "site": "a"}}
    )
    assert validate(doc) == []
    assert Plan.from_document(doc).datasets["dicoms"].instances == (
        "a_PrismaFit16001",
        "a_Skyra45012",
    )


def test_instrument_without_site(doc):
    del ds(doc, "dicoms")["technical_resource"][0]["faire"]["site"]
    assert any("'site' is a required property" in m for m in messages(doc))


def test_stream_with_sources(doc):
    ds(doc, "physio")["related_identifier"] = [
        {"identifier": "dicoms", "type": "other", "relation_type": "IsDerivedFrom"}
    ]
    assert any("(physio)" in m and "must have no sources" in m for m in messages(doc))


def test_no_sample_entities(doc):
    del doc["dmp"]["faire"]["sample_entities"]
    assert any("'sample_entities' is a required property" in m for m in messages(doc))


def test_unknown_stage(doc):
    ds(doc, "bids")["distribution"][0]["faire"]["stage"] = "archival"
    assert any(
        "dmp.dataset[3].distribution[0].faire.stage" in m and "'archival'" in m
        for m in messages(doc)
    )


@pytest.mark.parametrize(
    "url",
    [
        "ssh://user:secret@host/path",
        "https://host/repo?access_token=abc",
        "datalad-annex::?type=webdav&url=https://x&password=abc",
    ],
)
def test_credentials_in_url(doc, url):
    ds(doc, "bids")["distribution"][1]["access_url"] = url
    assert any("(GIN)" in m and "credentials" in m for m in messages(doc))


def test_ssh_user_without_password_is_fine(doc):
    assert ds(doc, "bids")["distribution"][1]["access_url"].startswith("ssh://git@")
    assert validate(doc) == []


def test_provenance_order(doc):
    order = [d.id for d in Plan.from_document(doc).provenance_order()]
    assert order.index("dicoms") < order.index("bids") < order.index("fmriprep")


def test_cli_valid():
    result = CliRunner().invoke(main, ["validate", str(EXAMPLE)])
    assert result.exit_code == 0
    assert "valid" in result.output


def test_cli_invalid(tmp_path, doc):
    del doc["dmp"]["faire"]["sample_entities"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(doc))
    result = CliRunner().invoke(main, ["validate", str(bad)])
    assert result.exit_code == 1
    assert "sample_entities" in result.output


S3 = "datalad-annex::?type=S3&encryption=none&bucket=studyx&fileprefix={}&host=s3.example.org"


def test_s3_location_valid(doc):
    ds(doc, "bids")["distribution"][1]["access_url"] = S3.format("rawbids/")
    assert validate(doc) == []


@pytest.mark.parametrize("missing", ["bucket", "encryption"])
def test_s3_location_missing_parameter(doc, missing):
    url = S3.format("rawbids/").replace(f"&{missing}=", "&x=")
    ds(doc, "bids")["distribution"][1]["access_url"] = url
    assert any("(GIN)" in m and repr(missing) in m for m in messages(doc))


def test_s3_location_shared(doc):
    ds(doc, "bids")["distribution"][1]["access_url"] = S3.format("study/")
    ds(doc, "fmriprep")["distribution"][1]["access_url"] = S3.format("study/")
    found = [m for m in messages(doc) if "is shared with" in m]
    assert len(found) == 1 and "(bids)" in found[0] and "(fmriprep)" in found[0]


HF = "https://huggingface.co/datasets/lab/studyx-bids"


def test_huggingface_location_valid(doc):
    ds(doc, "bids")["distribution"][1]["access_url"] = HF
    assert validate(doc) == []


@pytest.mark.parametrize("url", [
    "https://huggingface.co/lab/studyx-bids",  # a model repository
    "https://huggingface.co/datasets/lab/studyx-bids.git",
    "git@hf.co:datasets/lab/studyx-bids",
])
def test_huggingface_location_form(doc, url):
    ds(doc, "bids")["distribution"][1]["access_url"] = url
    assert any("(GIN)" in m and "Hugging Face access_url must be" in m for m in messages(doc))


GROUP = "66980ecfc1e12a49c8f0e42d"


def test_resource_group_valid(doc):
    dist = ds(doc, "bids")["distribution"][1]
    dist["access_url"] = HF
    dist["faire"]["resource_group"] = GROUP
    assert validate(doc) == []
    assert Plan.from_document(doc).datasets["bids"].distributions[1].resource_group == GROUP


def test_resource_group_not_huggingface(doc):
    ds(doc, "bids")["distribution"][1]["faire"]["resource_group"] = GROUP
    assert any("(GIN)" in m and "resource_group" in m for m in messages(doc))


@pytest.mark.parametrize("group", ["my-group", GROUP.upper(), GROUP[:-1]])
def test_resource_group_malformed(doc, group):
    dist = ds(doc, "bids")["distribution"][1]
    dist["access_url"] = HF
    dist["faire"]["resource_group"] = group
    assert any("(GIN)" in m and "resource_group" in m for m in messages(doc))


def test_huggingface_stream(doc):
    ds(doc, "dicoms")["distribution"][0]["access_url"] = HF
    assert any("(dicoms)" in m and "stream" in m for m in messages(doc))


def test_huggingface_location_shared(doc):
    ds(doc, "bids")["distribution"][1]["access_url"] = HF
    ds(doc, "fmriprep")["distribution"][1]["access_url"] = HF.upper().replace(
        "HTTPS://HUGGINGFACE.CO/DATASETS", "https://huggingface.co/datasets")
    found = [m for m in messages(doc) if "is shared with" in m]
    assert len(found) == 1 and "(bids)" in found[0] and "(fmriprep)" in found[0]


def test_several_stages(doc):
    assert ds(doc, "bids")["distribution"][0]["faire"]["stage"] == ["collection", "accepted"]
    assert validate(doc) == []
    plan = Plan.from_document(doc)
    assert plan.datasets["bids"].distributions[0].stages == ("collection", "accepted")


def test_release_with_another_stage(doc):
    ds(doc, "bids")["distribution"][1]["faire"]["stage"] = ["accepted", "release"]
    assert any("(bids).distribution[1] (GIN)" in m and "release cannot be combined" in m
               for m in messages(doc))


def test_derived_dataset_without_collection_storage(doc):
    fmriprep = ds(doc, "fmriprep")
    fmriprep["distribution"] = [d for d in fmriprep["distribution"]
                                if d["faire"]["stage"] == "release"]
    assert any("(fmriprep)" in m and "collection distribution" in m for m in messages(doc))


def test_same_storage_for_two_stages(doc):
    dists = ds(doc, "bids")["distribution"]
    dists[1]["access_url"] = dists[0]["access_url"]  # release at the collection store
    found = [m for m in messages(doc) if "same location" in m]
    assert len(found) == 1 and "(GIN)" in found[0] and "(Site storage)" in found[0]


def test_s3_same_location_within_a_dataset(doc):
    for dist in ds(doc, "bids")["distribution"]:
        dist["access_url"] = S3.format("rawbids/")
    assert any("same location" in m for m in messages(doc))


def test_s3_embedded_credentials(doc):
    ds(doc, "bids")["distribution"][1]["access_url"] = S3.format("rawbids/") + "&embedcreds=yes"
    assert any("(GIN)" in m and "embedcreds" in m for m in messages(doc))


def test_s3_titles_with_the_same_credential_variables(doc):
    dists = ds(doc, "bids")["distribution"]
    dists[0]["access_url"], dists[1]["access_url"] = S3.format("a/"), S3.format("b/")
    dists[0]["title"], dists[1]["title"] = "Raw data", "raw-data"
    assert any("RAW_DATA_ACCESS_KEY_ID" in m and "same credential" in m for m in messages(doc))
    dists[1]["title"] = "Raw data"  # the same title: the same credentials, as intended
    assert not any("credential variables" in m for m in messages(doc))


def test_s3_title_giving_the_default_credentials(doc):
    dist = ds(doc, "bids")["distribution"][1]
    dist["access_url"], dist["title"] = S3.format("rawbids/"), "AWS"
    assert any("default credential variables" in m for m in messages(doc))


def test_superdataset_named_after_its_identifier(doc):
    from faire import layout

    plan = Plan.from_document(doc)
    assert layout.superdataset(plan).logical == "studyx"
    assert layout.units(plan)[-1].logical == "studyx"


def test_session_sets(doc):
    doc["dmp"]["faire"]["session_sets"] = [["dicoms", "physio"], ["physio"]]
    assert validate(doc) == []
    assert Plan.from_document(doc).session_sets == (("dicoms", "physio"), ("physio",))


def test_session_set_unknown_stream(doc):
    doc["dmp"]["faire"]["session_sets"] = [["dicoms", "eyetrack"]]
    assert any("session_sets[0]" in m and "eyetrack" in m for m in messages(doc))


def test_session_set_not_a_stream(doc):
    doc["dmp"]["faire"]["session_sets"] = [["dicoms", "bids"]]
    assert any("'bids' is not a stream" in m for m in messages(doc))


def test_session_set_repeated(doc):
    doc["dmp"]["faire"]["session_sets"] = [["dicoms", "physio"], ["physio", "dicoms"]]
    assert any("session_sets[1]" in m and "repeats" in m for m in messages(doc))


def test_preview_on_derived(doc):
    ds(doc, "fmriprep")["faire"]["preview"] = True
    assert messages(doc) == []
    plan = Plan.from_document(doc)
    assert plan.datasets["fmriprep"].preview
    assert [d.id for d in plan.previews_of("bids")] == ["fmriprep"]


def test_preview_on_stream(doc):
    ds(doc, "dicoms")["faire"]["preview"] = True
    assert any("(dicoms)" in m and "preview is only for datasets derived" in m
               for m in messages(doc))
