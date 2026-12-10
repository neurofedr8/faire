from conftest import by_id
from faire.plan import Plan
from faire.validate import validate


def meta(doc, ident="bids"):
    assert validate(doc) == []
    return Plan.from_document(doc).datasets[ident].meta


def person(name, **extra):
    ident = {"identifier": name, "type": "other"}
    return {"name": name, **extra, **{k: ident for k in ("creator_id", "contributor_id")
                                      if (k == "contributor_id") == ("role" in extra)}}


def test_empty_plan_values(env):
    assert meta(env.doc()) == {
        "contact": {"name": "x", "mbox": "x@example.org"}, "description": "", "authors": [],
        "license": "", "funding": [], "external_sources": [],
    }


def test_full_plan(env):
    doc = env.doc()
    dmp = doc["dmp"]
    dmp["description"] = "study"
    dmp["contributor"] = [person("Bo", role=["data manager"]), person("Cy", role=["PI"])]
    dmp["project"] = [{"title": "p", "funding": [
        {"funder_id": {"identifier": "https://funder.example", "type": "url"},
         "grant_id": {"identifier": "G1", "type": "other"}}]}]
    bids = by_id(doc, "bids")
    bids["description"] = "raw data"
    bids["creator"] = [person("Ann"), person("Bo")]
    bids["related_identifier"].append(
        {"identifier": "10.1234/x", "type": "doi", "relation_type": "IsDerivedFrom"})
    release = env.dist("Public", "release", "ria+file:///public")
    release["license"] = [{"license_ref": "https://spdx.org/licenses/CC0-1.0",
                           "start_date": "2027-01-01"}]
    bids["distribution"].append(release)
    assert meta(doc) == {
        "contact": {"name": "x", "mbox": "x@example.org"},
        "description": "raw data",
        "authors": ["Ann", "Bo", "Cy"],
        "license": "https://spdx.org/licenses/CC0-1.0",
        "funding": ["https://funder.example, G1"],
        "external_sources": ["10.1234/x"],
    }
    assert meta(doc, "fmriprep")["description"] == "study"
