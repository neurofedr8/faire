"""Provision the CI runners of a host: render the deployment files of a template and fill in the
tokens of runners created on the platform.

faire knows nothing of the roles: the template lists its runners in ``runners.yml`` (name ->
description, tags, protected, run_untagged, maximum_timeout) and its files hold two
placeholders, filled in here (it may also list CI variables to give the root group a default
for, in ``group-variables.yml``):
``@TOKEN:<name>@`` (the token of that runner) and ``@ENV:<NAME>@`` (an environment variable).
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from faire.platform import Platform, PlatformError, RunnerSpec

SPECS_FILE = "runners.yml"
VARIABLES_FILE = "group-variables.yml"  # optional: CI variable -> default value of the group
STATE_FILE = ".faire-runners.json"  # name -> description and token, readable by its owner only
PLACEHOLDER = re.compile(r"@(TOKEN|ENV):([A-Za-z0-9_-]+)@")


class RunnersError(RuntimeError):
    pass


def token_variable(name: str) -> str:
    """The variable giving the token of runner ``name``, made by hand."""
    return "FAIRE_RUNNER_TOKEN_" + re.sub(r"[^A-Za-z0-9]", "_", name).upper()


def load_specs(path: Path) -> dict[str, RunnerSpec]:
    if not path.is_file():
        raise RunnersError(f"the template renders no {SPECS_FILE}")
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict):
            raise ValueError("not a mapping of runner names")
        specs = {}
        for name, item in doc.items():
            tags = item.get("tags", [])
            if not isinstance(tags, list) or not item.get("description"):
                raise ValueError(f"{name}: needs a description and a list of tags")
            limit = item.get("maximum_timeout")
            if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)
                                      or limit < 1):
                raise ValueError(f"{name}: maximum_timeout is a number of seconds")
            specs[str(name)] = RunnerSpec(
                str(item["description"]), tuple(map(str, tags)),
                bool(item.get("protected", False)), bool(item.get("run_untagged", False)), limit)
    except (OSError, ValueError, AttributeError, yaml.YAMLError) as exc:
        raise RunnersError(f"cannot read {SPECS_FILE}: {exc}") from exc
    return specs


def load_group_variables(path: Path) -> dict[str, str]:
    """The group CI variables the template gives a default for; none without the file."""
    if not path.is_file():
        return {}
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict) or not all(isinstance(v, str) for v in doc.values()):
            raise ValueError("not a mapping of variable names to text")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise RunnersError(f"cannot read {VARIABLES_FILE}: {exc}") from exc
    return {str(k): v for k, v in doc.items()}


def _read_state(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RunnersError(f"cannot read {path}: {exc}") from exc


def _write_private(path: Path, text: str) -> None:
    """Write ``text`` to a file only its owner can read, from the first byte."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    path.chmod(0o600)  # a file that existed keeps its mode through O_CREAT


@dataclass
class _Step:
    name: str
    spec: RunnerSpec
    action: str  # given, recorded, create, reset
    runner_id: str | None = None


def provision(rendered: Path, directory: Path, platform: Callable[[], Platform | None], *,
              reset_token: bool = False, dry_run: bool = False,
              environ: Mapping[str, str] | None = None) -> list[str]:
    """Create the runners listed in ``rendered`` and write its files to ``directory``, the
    placeholders filled in. Return what was done, or would be done with ``dry_run``.

    ``platform`` is called only if a runner has to be looked up, created or reset."""
    env = os.environ if environ is None else environ
    specs = load_specs(rendered / SPECS_FILE)
    files = {p.relative_to(rendered): p for p in sorted(rendered.rglob("*")) if p.is_file()}
    texts: dict[Path, str] = {}
    for rel, path in files.items():
        try:
            texts[rel] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # copied as it is
    used = {m.groups() for t in texts.values() for m in PLACEHOLDER.finditer(t)}
    unset = sorted(n for kind, n in used if kind == "ENV" and n not in env)
    if unset:
        raise RunnersError(f"set {', '.join(unset)}: the rendered files refer to "
                           f"{'it' if len(unset) == 1 else 'them'}")
    unknown = sorted(n for kind, n in used if kind == "TOKEN" and n not in specs)
    if unknown:
        raise RunnersError(f"the files refer to the tokens of {', '.join(unknown)}, "
                           f"which {SPECS_FILE} does not list")

    state = _read_state(directory / STATE_FILE)
    steps, conflicts, backend = [], [], None
    for name, spec in specs.items():
        if token_variable(name) in env:
            steps.append(_Step(name, spec, "given"))
        elif state.get(name, {}).get("description") == spec.description:
            steps.append(_Step(name, spec, "recorded"))
        else:
            backend = backend or platform()
            if backend is None and dry_run:  # nothing to look up: as for a new group
                steps.append(_Step(name, spec, "create"))
                continue
            if backend is None:
                raise RunnersError(
                    f"no platform to create {name}: use --platform, or set {token_variable(name)}")
            found = backend.find_runner(spec.description)
            if found is None:
                steps.append(_Step(name, spec, "create"))
            elif reset_token:
                steps.append(_Step(name, spec, "reset", found))
            else:
                conflicts.append(name)
                steps.append(_Step(name, spec, "exists", found))
    if conflicts:
        raise RunnersError(
            f"the group has a runner for {', '.join(conflicts)} but no token is recorded in "
            f"{directory / STATE_FILE}: use --reset-token to replace its token, or give it in "
            f"{', '.join(token_variable(n) for n in conflicts)}")

    wanted = load_group_variables(rendered / VARIABLES_FILE)
    existing: dict[str, str] = {}
    if wanted:
        backend = backend or platform()
        if backend is not None:
            try:
                existing = backend.get_group_variables()
            except PlatformError as exc:
                raise RunnersError(str(exc)) from exc
    missing = {k: v for k, v in wanted.items() if k not in existing}
    can_set = bool(wanted) and (backend is not None or dry_run)

    verbs = {"given": "uses the given token of", "recorded": "keeps the token of",
             "create": "creates" if not dry_run else "would create",
             "reset": "resets the token of" if not dry_run else "would reset the token of"}
    report = [f"{verbs[s.action]} runner {s.name} ({s.spec.description})" for s in steps]
    for key, value in wanted.items():
        if key in missing:
            if can_set:
                report.append(f"{'would set' if dry_run else 'sets'} group variable {key}")
            else:
                report.append(f"no platform: set the group variable {key} to {value!r} by hand")
        else:
            note = "" if existing[key] == value else " (differs from the template's, left as is)"
            report.append(f"keeps group variable {key}{note}")
    if dry_run:
        return report

    tokens: dict[str, str] = {}
    for step in steps:
        if step.action == "given":
            tokens[step.name] = env[token_variable(step.name)]
        elif step.action == "recorded":
            tokens[step.name] = state[step.name]["token"]
        else:
            assert backend is not None
            try:
                if step.action == "create":
                    _, tokens[step.name] = backend.create_runner(step.spec)
                else:
                    assert step.runner_id is not None
                    tokens[step.name] = backend.reset_runner_token(step.runner_id)
            except PlatformError as exc:
                raise RunnersError(str(exc)) from exc
            state[step.name] = {"description": step.spec.description,
                                "token": tokens[step.name]}
            _write_private(directory / STATE_FILE, json.dumps(state, indent=1))  # kept at once

    def fill(match: re.Match) -> str:
        kind, name = match.groups()
        return tokens[name] if kind == "TOKEN" else env[name]

    directory.mkdir(parents=True, exist_ok=True)
    for rel, path in files.items():
        target = directory / rel
        text = texts.get(rel)
        filled = PLACEHOLDER.sub(fill, text) if text is not None else None
        if filled is not None and filled != text:
            _write_private(target, filled)  # holds a secret
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target.chmod(target.stat().st_mode | 0o600)
            shutil.copyfile(path, target)

    if backend is not None:
        for key, value in missing.items():
            try:
                backend.set_group_variable(key, value)
            except PlatformError as exc:
                raise RunnersError(str(exc)) from exc
    return report
