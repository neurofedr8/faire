"""Validation of a ma-DMP against the base standard and the faire profile."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from jsonschema import Draft202012Validator

from faire.plan import (
    AWS_HOST,
    DERIVED_FROM,
    HF_RESOURCE_GROUP,
    HF_URL,
    ROOT,
    is_huggingface,
    s3_parameters,
    source_ids,
)

SECRET_QUERY_KEYS = re.compile(r"(token|password|passwd|secret|api[_-]?key|access[_-]?key)", re.I)


@dataclass(frozen=True)
class Violation:
    location: str
    message: str

    def __str__(self) -> str:
        return f"{self.location}: {self.message}"


@cache
def _validator(name: str) -> Draft202012Validator:
    text = resources.files("faire.schema").joinpath(name).read_text(encoding="utf-8")
    return Draft202012Validator(json.loads(text))


def _location(path) -> str:
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "(document)"


def validate(doc: Any) -> list[Violation]:
    """Return every violation; an empty list means the document is a conformant ma-DMP."""
    violations = []
    for schema in ("maDMP-schema-1.3.json", "faire-profile-1.json"):
        for err in sorted(_validator(schema).iter_errors(doc), key=lambda e: list(e.path)):
            violations.append(Violation(_location(err.path), err.message))
    if violations:
        return violations  # cross-field rules assume the schemas hold
    datasets = doc["dmp"]["dataset"]
    violations += _identity(datasets)
    violations += _paths(datasets)
    violations += _superdataset(datasets)
    violations += _sources(datasets)
    violations += _instruments(datasets)
    violations += _urls(datasets)
    violations += _s3(datasets)
    violations += _huggingface(datasets)
    violations += _stages(datasets)
    violations += _locations(datasets)
    violations += _session_sets(doc)
    violations += _preview(datasets)
    return violations


def _where(i: int, d: dict) -> str:
    return f"dmp.dataset[{i}] ({d['dataset_id']['identifier']})"


def _identity(datasets: list[dict]) -> list[Violation]:
    seen: dict[str, int] = {}
    out = []
    for i, d in enumerate(datasets):
        ident = d["dataset_id"]["identifier"]
        if ident in seen:
            out.append(Violation(_where(i, d), f"duplicate dataset identifier {ident!r}"))
        seen.setdefault(ident, i)
    return out


def _paths(datasets: list[dict]) -> list[Violation]:
    out = []
    owners: dict[tuple[str, ...], str] = {}
    for i, d in enumerate(datasets):
        path = d["faire"].get("path")
        if path is None or path == ROOT:
            continue
        where = _where(i, d)
        if any("faire" in t for t in d.get("technical_resource", [])):
            out.append(Violation(where, "a dataset declaring instruments must not declare a path"))
            continue
        parts = tuple(path.split("/"))
        if path.startswith("/") or any(p == "" for p in parts):
            out.append(Violation(where, f"path {path!r} must be relative without empty segments"))
            continue
        if any("." in p for p in parts):
            out.append(Violation(where, f"path {path!r} has a segment containing '.'"))
            continue
        for other, owner in owners.items():
            shorter = min(len(other), len(parts))
            if other[:shorter] == parts[:shorter]:
                out.append(
                    Violation(where, f"path {path!r} equals or nests with the path of {owner!r}")
                )
        owners[parts] = d["dataset_id"]["identifier"]
    return out


def _superdataset(datasets: list[dict]) -> list[Violation]:
    roots = [(i, d) for i, d in enumerate(datasets) if d["faire"].get("path") == ROOT]
    out = [Violation(_where(i, d), f"another dataset already declares path {ROOT!r}")
           for i, d in roots[1:]]
    for i, d in roots:
        if any(link["relation_type"] == DERIVED_FROM for link in d.get("related_identifier", [])):
            out.append(Violation(_where(i, d), "the superdataset must not have sources"))
        if any("faire" in t for t in d.get("technical_resource", [])):
            out.append(Violation(_where(i, d), "the superdataset must not declare instruments"))
    if not roots and any(d["faire"].get("path") for d in datasets):
        out.append(Violation("dmp.dataset",
                             f"datasets declare paths but none declares {ROOT!r} (superdataset)"))
    return out


def _sources(datasets: list[dict]) -> list[Violation]:
    out = []
    ids = {d["dataset_id"]["identifier"] for d in datasets}
    plan_types = {d["dataset_id"]["type"] for d in datasets}
    graph: dict[str, list[str]] = {}
    for i, d in enumerate(datasets):
        deps = []
        for link in d.get("related_identifier", []):
            if link["relation_type"] != DERIVED_FROM:
                continue
            if link["identifier"] in ids:
                deps.append(link["identifier"])
            elif link["type"] in plan_types:
                out.append(
                    Violation(_where(i, d), f"source {link['identifier']!r} is not in the plan")
                )
        graph[d["dataset_id"]["identifier"]] = deps
    cycle = _find_cycle(graph)
    if cycle:
        out.append(Violation("dmp.dataset", "sources form a cycle: " + " -> ".join(cycle)))
    return out


def _find_cycle(graph: dict[str, list[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if node not in state:
            found = visit(node)
            if found:
                return found
    return None


def _instruments(datasets: list[dict]) -> list[Violation]:
    out = []
    ids = {d["dataset_id"]["identifier"] for d in datasets}
    for i, d in enumerate(datasets):
        instruments = [t["faire"] for t in d.get("technical_resource", []) if "faire" in t]
        if not instruments:
            continue
        where = _where(i, d)
        if any(
            link["relation_type"] == DERIVED_FROM and link["identifier"] in ids
            for link in d.get("related_identifier", [])
        ):
            out.append(Violation(where, "a dataset declaring instruments must have no sources"))
        seen = set()
        for inst in instruments:
            name = f"{inst['site']}_{inst['instrument_id']}"
            if name in seen:
                out.append(Violation(where, f"instrument instance {name!r} declared twice"))
            seen.add(name)
    return out


def _session_sets(doc: dict) -> list[Violation]:
    streams = {d["dataset_id"]["identifier"] for d in doc["dmp"]["dataset"]
               if any("faire" in t for t in d.get("technical_resource", []))}
    out, seen = [], []
    for i, names in enumerate(doc["dmp"]["faire"].get("session_sets", [])):
        where = f"dmp.faire.session_sets[{i}]"
        out += [Violation(where, f"{n!r} is not a stream of the plan")
                for n in names if n not in streams]
        if set(names) in seen:
            first = seen.index(set(names))
            out.append(Violation(where, f"repeats the set of session_sets[{first}]"))
        seen.append(set(names))
    return out


def _preview(datasets: list[dict]) -> list[Violation]:
    ids = {d["dataset_id"]["identifier"] for d in datasets}
    out = []
    for i, d in enumerate(datasets):
        if not d["faire"].get("preview"):
            continue
        derived = any(link["relation_type"] == DERIVED_FROM and link["identifier"] in ids
                      for link in d.get("related_identifier", []))
        if not derived or d["faire"].get("path") == ROOT:
            out.append(Violation(_where(i, d), "preview is only for datasets derived from "
                                 "datasets of the plan, other than the superdataset"))
    return out


def _urls(datasets: list[dict]) -> list[Violation]:
    out = []
    for i, d in enumerate(datasets):
        for j, dist in enumerate(d.get("distribution", [])):
            if _has_credentials(dist["access_url"]):
                out.append(
                    Violation(
                        f"{_where(i, d)}.distribution[{j}] ({dist['title']})",
                        "access_url must not carry credentials",
                    )
                )
    return out


def _s3(datasets: list[dict]) -> list[Violation]:
    """S3 locations: required parameters, no embedded credentials, one dataset per location,
    unambiguous credential variables."""
    from faire.remotes import CREDENTIALS, credential_names

    out = []
    named: dict[tuple[str, str], dict[str, str]] = {}  # variables -> title -> where
    owners: dict[tuple[str, str, str], list[tuple[str, str]]] = {}
    for i, d in enumerate(datasets):
        for j, dist in enumerate(d.get("distribution", [])):
            params = s3_parameters(dist["access_url"])
            if params is None:
                continue
            where = f"{_where(i, d)}.distribution[{j}] ({dist['title']})"
            for required in ("bucket", "encryption"):
                if not params.get(required):
                    out.append(Violation(where, f"S3 access_url must name {required!r}"))
            if params.get("embedcreds", "").lower() == "yes":
                out.append(Violation(where, "S3 access_url must not set embedcreds=yes"))
            names = credential_names(dist["title"])
            if names == CREDENTIALS["s3"]:
                out.append(Violation(where, "title gives the default credential variables "
                                     f"{names[0]}: retitle it"))
            named.setdefault(names, {}).setdefault(dist["title"], where)
            location = (params.get("host") or AWS_HOST, params.get("bucket", ""),
                        params.get("fileprefix", ""))
            owners.setdefault(location, []).append((d["dataset_id"]["identifier"], where))
    for names, titles in named.items():
        if len(titles) > 1:
            first, *rest = titles.values()
            out.append(Violation(first, f"title gives the same credential variables {names[0]} "
                                 "as " + ", ".join(rest)))
    for (host, bucket, prefix), found in owners.items():
        if len({ident for ident, _ in found}) > 1:
            out.append(Violation(
                found[0][1],
                f"S3 location {host}/{bucket}/{prefix} is shared with "
                + ", ".join(where for _, where in found[1:])))
    return out


def _huggingface(datasets: list[dict]) -> list[Violation]:
    """Hugging Face locations: one dataset repository per dataset, none for streams."""
    out = []
    owners: dict[str, dict[str, str]] = {}  # url -> dataset -> where
    for i, d in enumerate(datasets):
        stream = any("faire" in t for t in d.get("technical_resource", []))
        for j, dist in enumerate(d.get("distribution", [])):
            url = dist["access_url"]
            where = f"{_where(i, d)}.distribution[{j}] ({dist['title']})"
            group = dist["faire"].get("resource_group")
            if group is not None:
                if not is_huggingface(url):
                    out.append(Violation(where, "resource_group applies to Hugging Face "
                                         "distributions only"))
                elif not HF_RESOURCE_GROUP.fullmatch(group):
                    out.append(Violation(where, "resource_group must be 24 lowercase "
                                         "hexadecimal characters"))
            if not is_huggingface(url):
                continue
            if not HF_URL.fullmatch(url):
                out.append(Violation(where, "Hugging Face access_url must be "
                                     "https://huggingface.co/datasets/<org>/<name>"))
            if stream:
                out.append(Violation(where, "a stream cannot be distributed to Hugging Face: "
                                     "its instances cannot share a repository"))
            # repository names are case-insensitive
            found = owners.setdefault(url.lower().rstrip("/").removesuffix(".git"), {})
            found[d["dataset_id"]["identifier"]] = where
    for url, found in owners.items():
        if len(found) > 1:
            first, *others = found.values()
            out.append(Violation(first, f"{url} is shared with {', '.join(others)}"))
    return out


def _stage_list(dist: dict) -> list[str]:
    stage = dist["faire"]["stage"]
    return [stage] if isinstance(stage, str) else stage


def _stages(datasets: list[dict]) -> list[Violation]:
    """``release`` alone; collection storage where CI writes (streams, datasets with sources)."""
    out = []
    ids = {d["dataset_id"]["identifier"] for d in datasets}
    for i, d in enumerate(datasets):
        stages = set()
        for j, dist in enumerate(d.get("distribution", [])):
            listed = _stage_list(dist)
            stages.update(listed)
            if "release" in listed and len(listed) > 1:
                out.append(Violation(f"{_where(i, d)}.distribution[{j}] ({dist['title']})",
                                     "release cannot be combined with another stage"))
        writes = source_ids(d, ids) or any("faire" in t for t in d.get("technical_resource", []))
        if writes and "collection" not in stages:
            out.append(Violation(_where(i, d), "needs a collection distribution: CI writes "
                                 "to it, and content held nowhere would be lost"))
    return out


def _locations(datasets: list[dict]) -> list[Violation]:
    """One distribution per location within a dataset: one remote per physical copy."""
    out = []
    for i, d in enumerate(datasets):
        seen: dict[object, str] = {}
        for j, dist in enumerate(d.get("distribution", [])):
            where = f"{_where(i, d)}.distribution[{j}] ({dist['title']})"
            params = s3_parameters(dist["access_url"])
            key = ((params.get("host") or AWS_HOST, params.get("bucket", ""),
                    params.get("fileprefix", "")) if params is not None
                   else dist["access_url"].rstrip("/"))
            if key in seen:
                out.append(Violation(where, f"same location as {seen[key]}; list both "
                                     "stages in one distribution instead"))
            else:
                seen[key] = where
    return out


def _has_credentials(url: str) -> bool:
    for prefix in ("datalad-annex::", "ria+"):
        if url.startswith(prefix):
            url = url[len(prefix):]
    parts = urlsplit(url)
    if parts.password:
        return True
    return any(SECRET_QUERY_KEYS.search(key) for key, _ in parse_qsl(parts.query))
