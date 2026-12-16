"""The project plan: the parts of a profile-conformant ma-DMP that faire acts on.

Build a :class:`Plan` only from a document that passed :func:`faire.validate.validate`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

DERIVED_FROM = "IsDerivedFrom"
STAGES = ("collection", "accepted", "release")
ROOT = "."  # path of the study superdataset
DATALAD_ANNEX = "datalad-annex::"
AWS_HOST = "s3.amazonaws.com"  # git-annex's default S3 host
HF_URL = re.compile(r"https://huggingface\.co/datasets/[\w.-]+/[\w.-]+(?<!\.git)")
HF_RESOURCE_GROUP = re.compile(r"[0-9a-f]{24}")


def annex_parameters(url: str) -> dict[str, str] | None:
    """Special-remote parameters of a ``datalad-annex::?<parameters>`` URL, in their order;
    None for any other URL."""
    if not url.startswith(DATALAD_ANNEX + "?"):
        return None
    return dict(parse_qsl(url[len(DATALAD_ANNEX) + 1:], keep_blank_values=True))


def s3_parameters(url: str) -> dict[str, str] | None:
    """Parameters of a ``datalad-annex::?type=S3&...`` URL; None for any other URL."""
    params = annex_parameters(url)
    return params if params and params.get("type", "").lower() == "s3" else None


def is_huggingface(url: str) -> bool:
    """Whether ``url`` (any scheme, or scp-like) points at Hugging Face."""
    return re.match(r"(?:[a-z+]+://)?(?:[^/@]+@)?(?:huggingface\.co|hf\.co)[:/]", url,
                    re.IGNORECASE) is not None


@dataclass(frozen=True)
class Template:
    repository: str
    version: str
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_json(cls, obj: dict[str, Any]) -> Template:
        return cls(obj["repository"], obj["version"], dict(obj.get("data", {})))


@dataclass(frozen=True)
class Instrument:
    name: str
    instrument_id: str
    site: str

    @property
    def instance(self) -> str:
        """Name of the stream instance this instrument feeds."""
        return f"{self.site}_{self.instrument_id}"


STAGES = ("collection", "accepted", "release")


@dataclass(frozen=True)
class Distribution:
    title: str
    stages: tuple[str, ...]  # one stage or several, kept in lifecycle order
    wanted: str
    access_url: str
    resource_group: str | None = None  # Hugging Face only

    def __post_init__(self) -> None:
        given = (self.stages,) if isinstance(self.stages, str) else self.stages
        object.__setattr__(self, "stages", tuple(s for s in STAGES if s in given))


@dataclass(frozen=True)
class Dataset:
    id: str
    title: str
    template: Template
    path: str | None
    sources: tuple[str, ...]
    instruments: tuple[Instrument, ...]
    distributions: tuple[Distribution, ...]
    preview: bool = False  # also follows its sources' open sessions
    meta: dict[str, Any] = field(default_factory=dict)  # for templates, see dataset_meta

    @property
    def is_stream(self) -> bool:
        return bool(self.instruments)

    @property
    def is_superdataset(self) -> bool:
        return self.path == ROOT

    @property
    def instances(self) -> tuple[str, ...]:
        return tuple(i.instance for i in self.instruments)

    def distributions_at(self, stage: str) -> tuple[Distribution, ...]:
        return tuple(d for d in self.distributions if stage in d.stages)


@dataclass(frozen=True)
class Plan:
    sample_entities: tuple[str, ...]
    datasets: dict[str, Dataset]
    session_sets: tuple[tuple[str, ...], ...] = ()  # empty: the only set holds every stream

    @classmethod
    def from_document(cls, doc: dict[str, Any]) -> Plan:
        dmp = doc["dmp"]
        ext = dmp["faire"]
        raw = dmp["dataset"]
        ids = {d["dataset_id"]["identifier"] for d in raw}
        datasets = {}
        for d in raw:
            dext = d["faire"]
            ds = Dataset(
                id=d["dataset_id"]["identifier"],
                title=d["title"],
                template=Template.from_json(dext["template"]),
                path=dext.get("path"),
                sources=tuple(source_ids(d, ids)),
                instruments=tuple(
                    Instrument(t["name"], t["faire"]["instrument_id"], t["faire"]["site"])
                    for t in d.get("technical_resource", [])
                    if "faire" in t
                ),
                distributions=tuple(
                    Distribution(
                        dist["title"], dist["faire"]["stage"], dist["faire"]["wanted"],
                        dist["access_url"], dist["faire"].get("resource_group"),
                    )
                    for dist in d.get("distribution", [])
                ),
                preview=bool(dext.get("preview", False)),
                meta=dataset_meta(dmp, d, ids),
            )
            datasets[ds.id] = ds
        return cls(
            sample_entities=tuple(ext["sample_entities"]),
            datasets=datasets,
            session_sets=tuple(tuple(x) for x in ext.get("session_sets", ())),
        )

    @property
    def superdataset(self) -> Dataset | None:
        return next((d for d in self.datasets.values() if d.is_superdataset), None)

    def provenance_order(self) -> list[Dataset]:
        """Datasets ordered so that every source comes before the datasets derived from it."""
        graph = {ds.id: set(ds.sources) for ds in self.datasets.values()}
        return [self.datasets[i] for i in TopologicalSorter(graph).static_order()]

    def derived_from(self, dataset_id: str) -> list[Dataset]:
        """Datasets listing ``dataset_id`` as a source."""
        return [ds for ds in self.datasets.values() if dataset_id in ds.sources]

    def previews_of(self, dataset_id: str) -> list[Dataset]:
        """Preview datasets listing ``dataset_id`` as a source."""
        return [ds for ds in self.derived_from(dataset_id) if ds.preview]


def sample_label(entities: dict[str, str], order: tuple[str, ...]) -> str:
    """Stable text form of a sample, e.g. ``subject-01_session-a``."""
    return "_".join(f"{name}-{entities[name]}" for name in order)


def dataset_meta(dmp: dict[str, Any], dataset: dict[str, Any],
                 plan_ids: set[str]) -> dict[str, Any]:
    """What templates see of the ma-DMP as ``meta``. Every key is always present, empty when
    the plan has no value, so that each template chooses its own fallback."""
    contact = dmp.get("contact", {})
    people = [*dataset.get("creator", []), *dmp.get("contributor", [])]
    licenses = [
        entry["license_ref"]
        for dist in dataset.get("distribution", [])
        if "release" in dist["faire"]["stage"]  # one stage or a list of them
        for entry in dist.get("license", [])
    ]
    funding = [
        ", ".join(f[key]["identifier"] for key in ("funder_id", "grant_id") if key in f)
        for project in dmp.get("project", [])
        for f in project.get("funding", [])
    ]
    external = [
        link["identifier"]
        for link in dataset.get("related_identifier", [])
        if link.get("relation_type") == DERIVED_FROM and link.get("type") != "other"
        and link.get("identifier") not in plan_ids
    ]
    return {
        "contact": {"name": contact.get("name", ""), "mbox": contact.get("mbox", "")},
        "description": dataset.get("description") or dmp.get("description") or "",
        "authors": list(dict.fromkeys(person["name"] for person in people)),
        "license": licenses[0] if licenses else "",
        "funding": funding,
        "external_sources": external,
    }


def source_ids(dataset: dict[str, Any], plan_ids: set[str]) -> list[str]:
    """Identifiers of the plan datasets this dataset is derived from, in declaration order."""
    return [
        link["identifier"]
        for link in dataset.get("related_identifier", [])
        if link.get("relation_type") == DERIVED_FROM and link.get("identifier") in plan_ids
    ]


def load_document(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
