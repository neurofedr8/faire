"""Rules and checks, read from the dataset's datalad-container entries.

A container entry with ``faire-sourcedata`` is a rule; one with ``faire-check`` is a check; one
with ``faire-propose`` is a proposal entry (run on ``pilot``, its output proposed to ``base``);
other entries are plain containers. Values may use ``{entity}`` placeholders (entity names of
the ma-DMP) and glob wildcards; ``faire-cmd`` may also use DataLad's ``{inputs}``/``{outputs}``.

Rules and checks may declare ``faire-artifact`` patterns, collected by CI as job artifacts when
the job's outcome fits ``faire-artifact-when``, and ``faire-report`` patterns among them, linked
from the session's pull request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from datalad.api import Dataset

from faire.containers import entries

SELF = "."
COMPLETENESS = "completeness"  # faire's own check, which other checks may follow
ARTIFACT_WHEN = ("on_success", "on_failure", "always")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


class RuleError(ValueError):
    pass


def _all(props: dict, key: str) -> tuple[str, ...]:
    value = props.get(key, ())
    return (value,) if isinstance(value, str) else tuple(value)


def _one(props: dict, key: str, default: str | None = None) -> str | None:
    values = _all(props, key)
    return values[-1] if values else default


@dataclass(frozen=True)
class Artifacts:
    paths: tuple[str, ...] = ()
    when: str = "on_success"
    reports: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rule:
    name: str
    sources: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    cmd: str
    after: tuple[str, ...] = ()
    runner: str | None = None
    artifacts: Artifacts = Artifacts()
    remotes: str | None = None  # FAIRE_ENABLE_REMOTES of its job
    timeout: str | None = None  # CI timeout of its job, as ``14h``
    sbatch: str | None = None  # Slurm options of its job (GitLab custom executor)

    @property
    def primary(self) -> bool:
        """A primary rule creates the session branch; a secondary one commits to it."""
        return SELF not in self.sources


@dataclass(frozen=True)
class Check:
    name: str
    blocking: bool
    stages: tuple[str, ...]
    cmd: str
    inputs: tuple[str, ...] = ()
    runner: str | None = None
    config: tuple[str, ...] = ()  # paths that must exist for the check to apply
    artifacts: Artifacts = Artifacts()
    after: tuple[str, ...] = ()  # checks that must pass first, else this one does not run
    remotes: str | None = None  # FAIRE_ENABLE_REMOTES of its job
    timeout: str | None = None  # CI timeout of its job, as ``14h``
    sbatch: str | None = None  # Slurm options of its job (GitLab custom executor)


@dataclass(frozen=True)
class Proposal:
    name: str
    paths: tuple[str, ...]  # the only paths it may write
    cmd: str
    runner: str | None = None


def load(ds: Dataset) -> tuple[dict[str, Rule], dict[str, Check]]:
    rules, checks = {}, {}
    for name, props in sorted(entries(ds).items()):
        if "faire-check" in props:
            kind = _one(props, "faire-check")
            if kind not in ("blocking", "advisory"):
                raise RuleError(f"check {name}: faire-check must be blocking or advisory")
            checks[name] = Check(name, kind == "blocking", _all(props, "faire-stage"),
                                 _one(props, "faire-cmd", ""), _all(props, "faire-input"),
                                 _one(props, "faire-runner"), _all(props, "faire-config"),
                                 _artifacts(name, props), _all(props, "faire-after"),
                                 _remotes(props), _timeout(name, props),
                                 _one(props, "faire-sbatch"))
        elif "faire-sourcedata" in props:
            rules[name] = Rule(name, _all(props, "faire-sourcedata"), _all(props, "faire-input"),
                               _all(props, "faire-output"), _one(props, "faire-cmd", ""),
                               _all(props, "faire-after"), _one(props, "faire-runner"),
                               _artifacts(name, props), _remotes(props),
                               _timeout(name, props), _one(props, "faire-sbatch"))
    for rule in rules.values():
        unknown = [a for a in rule.after if a not in rules]
        if unknown:
            raise RuleError(f"rule {rule.name}: faire-after names unknown rules {unknown}")
    for check in checks.values():
        # completeness is faire's own check of a session's streams: not an entry
        unknown = [a for a in check.after if a not in checks and a != COMPLETENESS]
        if unknown:
            raise RuleError(f"check {check.name}: faire-after names unknown checks {unknown}")
    return rules, checks


def _remotes(props: dict) -> str | None:
    """The special remotes the job of an entry enables (``faire-remotes``, names or patterns)."""
    found = _all(props, "faire-remotes")
    return " ".join(w for v in found for w in v.replace(",", " ").split()) if found else None


def timeout_minutes(value: str) -> int:
    """Minutes of a duration written in hours and minutes (``14h``, ``90m``, ``1h30m``)."""
    found = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", value.strip())
    minutes = 60 * int(found.group(1) or 0) + int(found.group(2) or 0) if found else 0
    if not minutes:
        raise ValueError(f"{value!r} is not a duration like 14h, 90m or 1h30m")
    return minutes


def _timeout(name: str, props: dict) -> str | None:
    value = _one(props, "faire-timeout")
    if value is None:
        return None
    try:
        timeout_minutes(value)
    except ValueError as exc:
        raise RuleError(f"{name}: faire-timeout: {exc}") from exc
    return value.strip()


def _artifacts(name: str, props: dict) -> Artifacts:
    from faire.state import match

    out = Artifacts(_all(props, "faire-artifact"), _one(props, "faire-artifact-when", "on_success"),
                    _all(props, "faire-report"))
    if out.when not in ARTIFACT_WHEN:
        raise RuleError(f"{name}: faire-artifact-when must be one of {', '.join(ARTIFACT_WHEN)}")
    for report in out.reports:
        # the report pattern read as a path: an artifact pattern must match it
        if not any(a == report or match(a, report) for a in out.paths):
            raise RuleError(f"{name}: faire-report {report} is not among its faire-artifact")
    return out


def _under(path: str, root: str) -> bool:
    path, root = path.strip("/"), root.strip("/")
    return path == root or path.startswith(root + "/")


def proposals(ds: Dataset) -> dict[str, Proposal]:
    out = {name: Proposal(name, tuple(p.strip("/") for p in _all(props, "faire-propose")),
                          _one(props, "faire-cmd", ""), _one(props, "faire-runner"))
           for name, props in sorted(entries(ds).items()) if "faire-propose" in props}
    owned = [(p, e.name) for e in out.values() for p in e.paths]
    for i, (a, x) in enumerate(owned):
        for b, y in owned[i + 1:]:
            if x != y and (_under(a, b) or _under(b, a)):
                raise RuleError(f"proposal entries {x} and {y} both write {min(a, b, key=len)}")
    return out


def configured(check: Check, found: dict[str, Proposal]) -> bool:
    """Whether a proposal entry writes the configuration of ``check``."""
    return any(_under(c, p) for c in check.config for e in found.values() for p in e.paths)


def later(rules: dict[str, Rule], name: str) -> set[str]:
    """Rules ordered (transitively) after ``name``."""
    out: set[str] = set()
    frontier = {name}
    while frontier:
        nxt = {r.name for r in rules.values() if set(r.after) & frontier} - out
        out |= nxt
        frontier = nxt
    return out


def expand(text: str, entities: dict[str, str]) -> str:
    """Substitute entity placeholders, leaving others (``{inputs}``...) untouched."""
    return PLACEHOLDER.sub(lambda m: entities.get(m.group(1), m.group(0)), text)
