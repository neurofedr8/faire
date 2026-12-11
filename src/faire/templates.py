"""Rendering copier templates into DataLad datasets."""

from __future__ import annotations

import logging
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import copier
import yaml

# internal to copier, but only a Worker keeps the answers when rendering fails
from copier._main import Worker
from datalad.api import Dataset
from datalad.runner.coreprotocols import StdOutCapture
from datalad.runner.exception import CommandError
from datalad.runner.gitrunner import GitWitlessRunner

from faire.layout import Unit
from faire.plan import Template

logger = logging.getLogger("faire.templates")

ANSWERS_FILE = ".copier-answers.yml"
FAKE_DATES = "datalad.fake-dates"
DMP_KIND = "dmp"  # the `kind` a repository offers to bootstrap a ma-DMP


class TemplateError(RuntimeError):
    pass


def render(template: Template, dest: Path, context: dict[str, Any]) -> None:
    """Render ``template`` at its pinned version into the new directory ``dest``.

    ``context`` is available to the template besides its own answers (``template.data``),
    but only answers are recorded in the answers file.
    """
    try:
        copier.run_copy(
            template.repository, str(dest), data={**context, **template.data},
            vcs_ref=template.version, defaults=True, quiet=True, unsafe=False,
        )
    except Exception as exc:  # copier raises many types for fetch and render failures
        shutil.rmtree(dest, ignore_errors=True)
        raise TemplateError(
            f"cannot render {template.repository} at {template.version}: {exc}"
        ) from exc


def render_dmp(repository: str, vcs_ref: str | None = None,
               answers: dict[str, Any] | None = None, defaults: bool = False,
               answers_file: Path | None = None) -> str:
    """The ma-DMP written by the ``dmp`` template of ``repository``.

    Questions without a given answer are asked in the terminal, or take their default with
    ``defaults``. The template sees ``created``, the current time. With ``answers_file``,
    the answers it holds pre-fill the questions, and it is updated with the new ones, also
    when the questions are interrupted or the rendering fails.
    """
    created = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    saved = _read_answers(answers_file) if answers_file else {}
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "out"
        written = dest / "dmp.json"
        if saved:
            # as the previous answers of `dest`: copier drops those no longer valid
            dest.mkdir()
            (dest / ANSWERS_FILE).write_text(yaml.safe_dump(saved), encoding="utf-8")
        worker = Worker(
            src_path=repository, dst_path=dest,
            data={"created": created, **(answers or {}), "kind": DMP_KIND},
            answers_file=ANSWERS_FILE, vcs_ref=vcs_ref, defaults=defaults,
            overwrite=True, quiet=True, unsafe=False,
        )
        try:
            with worker:
                worker.run_copy()
                if written.is_file():
                    text = written.read_text(encoding="utf-8")
                    if answers_file:
                        _save_answers(answers_file, saved, worker)
                    return text
        except BaseException as exc:
            if answers_file:
                _save_answers(answers_file, saved, worker)
            # copier's interrupt is also an Exception
            if isinstance(exc, KeyboardInterrupt) or not isinstance(exc, Exception):
                raise
            # copier raises many types for fetch and render failures
            raise TemplateError(
                f"cannot render the {DMP_KIND!r} template of {repository}: {exc}"
            ) from exc
    raise TemplateError(f"{repository} has no {DMP_KIND!r} template: no dmp.json")


def _read_answers(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        answers = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise TemplateError(f"cannot read the saved answers {path}: {exc}") from exc
    if not isinstance(answers, dict):
        raise TemplateError(f"{path} does not map question names to answers")
    return answers


def _save_answers(path: Path, saved: dict[str, Any], worker: Worker) -> None:
    """Write ``saved`` updated with what ``worker`` has been answered, secrets excepted."""
    given = {k: v for k, v in worker.answers.user.items()
             if k != "kind" and k not in worker.answers.hidden}
    if not given:
        return
    secrets = worker.template.secret_questions
    answers = saved | {k: v for k, v in given.items()
                       if k in worker.template.questions_data and k not in secrets}
    path.write_text(yaml.safe_dump(answers, sort_keys=False, allow_unicode=True),
                    encoding="utf-8")


def context(unit: Unit) -> dict[str, Any]:
    """What a template sees of the repository it renders, besides its answers."""
    ctx = {"dataset_id": unit.dataset.id, "title": unit.dataset.title,
           "meta": unit.dataset.meta}
    if unit.instrument:
        ctx |= {"site": unit.instrument.site, "instrument_id": unit.instrument.instrument_id,
                "instance": unit.instrument.instance}
    return ctx


def read_config(config_file: Path) -> dict[str, str | tuple[str, ...]]:
    """A git-config file: key -> value, or tuple of values for a multi-valued key."""
    out = GitWitlessRunner().run(["git", "config", "-f", str(config_file), "--list", "-z"],
                                 protocol=StdOutCapture)["stdout"]
    config: dict[str, list[str]] = {}
    for item in filter(None, out.split("\0")):
        key, _, value = item.partition("\n")
        config.setdefault(key, []).append(value)
    return {k: v[0] if len(v) == 1 else tuple(v) for k, v in config.items()}


def fake_dates(rendered: Path) -> bool:
    """Whether the rendered template's `.datalad/config` enables DataLad fake dates."""
    config = rendered / ".datalad" / "config"
    if not config.is_file():
        return False
    try:
        out = GitWitlessRunner().run(
            ["git", "config", "-f", str(config), "--bool", "--get", FAKE_DATES],
            protocol=StdOutCapture)
    except CommandError as exc:  # unset
        logger.debug("fake dates not set in %s: %s", config, exc)
        return False
    return out["stdout"].strip() == "true"


def config_entries(ds: Dataset, config_file: Path) -> list[tuple[str, str]]:
    """Entries of a git-config file, in order, multi-valued keys repeated."""
    out = ds.repo.call_git(["config", "-f", str(config_file), "--list", "-z"])
    entries = []
    for item in filter(None, out.split("\0")):
        key, _, value = item.partition("\n")
        entries.append((key, value))
    return entries


def merge(ds: Dataset, rendered: Path) -> None:
    """Merge a rendered template into the (freshly created) dataset ``ds``; nothing is saved.

    The dataset's own `.datalad/config` and `.gitattributes` are extended, not replaced, so
    the dataset identifier and DataLad's defaults survive. The answers file is kept in git.
    """
    root = Path(ds.path)
    for src in sorted(rendered.rglob("*")):
        rel = src.relative_to(rendered)
        if rel.parts[0] == ".git" or src.is_dir():
            continue
        dest = root / rel
        if rel == Path(".datalad/config"):
            present = set(config_entries(ds, dest)) if dest.exists() else set()
            for key, value in config_entries(ds, src):
                if (key, value) not in present:  # e.g. fake dates, already set by create
                    ds.config.add(key, value, scope="branch", reload=False)
            ds.config.reload()
        elif rel == Path(".gitattributes") and dest.exists():
            dest.write_text(dest.read_text().rstrip("\n") + "\n" + src.read_text())
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    # last rules win: keep git's own files and the answers file out of the annex whatever
    # the template says
    attrs = root / ".gitattributes"
    text = attrs.read_text() if attrs.exists() else ""
    for rule in ("**/.git* annex.largefiles=nothing", f"{ANSWERS_FILE} annex.largefiles=nothing",
                 ".faire/** annex.largefiles=nothing"):
        text = text.rstrip("\n") + ("\n" if text else "") + rule + "\n"
    attrs.write_text(text)


def render_kind(repository: str, kind: str, dest: Path, directory: Path,
                vcs_ref: str | None = None, answers: dict[str, Any] | None = None,
                defaults: bool = False) -> None:
    """Render the ``kind`` template of ``repository`` into the new directory ``dest``.

    The answers recorded in ``directory`` by an earlier rendering pre-fill the questions
    (``answers`` and ``defaults`` as for :func:`render_dmp`); ``dest`` holds the new ones."""
    previous = {k: v for k, v in _read_answers(directory / ANSWERS_FILE).items()
                if not k.startswith("_")}
    dest.mkdir(parents=True, exist_ok=True)
    if previous:
        (dest / ANSWERS_FILE).write_text(yaml.safe_dump(previous), encoding="utf-8")
    try:
        with Worker(src_path=repository, dst_path=dest, data={**(answers or {}), "kind": kind},
                    answers_file=ANSWERS_FILE, vcs_ref=vcs_ref, defaults=defaults,
                    overwrite=True, quiet=True, unsafe=False) as worker:
            worker.run_copy()
            _save_answers(dest / ANSWERS_FILE, previous, worker)
    except Exception as exc:  # copier raises many types for fetch and render failures
        if isinstance(exc, KeyboardInterrupt):
            raise
        raise TemplateError(f"cannot render the {kind!r} template of {repository}: {exc}") from exc
