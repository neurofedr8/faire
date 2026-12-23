"""Command-line entry point."""

import json
import logging
import sys
from pathlib import Path

import click

from faire import __version__
from faire.logs import log_level
from faire.plan import load_document
from faire.validate import validate

logger = logging.getLogger("faire.cli")


@click.group()
@click.version_option(__version__)
@click.option("-v", "--verbose", count=True,
              help="Log what faire does (-v), and every git command (-vv).")
@click.pass_context
def main(ctx, verbose: int) -> None:
    """Act on a machine-actionable DMP: create, index, process, distribute, release."""
    import os

    level = log_level(verbose)
    try:
        ctx.with_resource(level)
    except ValueError as exc:
        raise click.UsageError(str(exc)) from exc

    _annex_allowed_ips()

    # In GitLab CI the job token cannot push: git authenticates with FAIRE_GITLAB_TOKEN
    # through an in-process credential helper (never written to disk or to remote URLs).
    url, token = os.environ.get("CI_SERVER_URL"), os.environ.get("FAIRE_GITLAB_TOKEN")
    if os.environ.get("GITLAB_CI") and url and token:
        from faire.platform import credentials

        ctx.with_resource(credentials.git_auth(url, token))
    if os.environ.get("GITLAB_CI") or os.environ.get("GITHUB_ACTIONS"):
        _ci_identity()


def _annex_allowed_ips() -> None:
    """Let git-annex reach the addresses listed in ``FAIRE_ANNEX_ALLOWED_IPS`` (annex.security.
    allowed-ip-addresses): by default it refuses private addresses, such as an internal S3
    server. Set through the environment of this process and of the git processes it starts,
    after any entries already there, so a CI/CD variable of a group or instance is enough."""
    import os

    value = " ".join(os.environ.get("FAIRE_ANNEX_ALLOWED_IPS", "").split())
    if not value:
        return
    if "/" in value:  # git-annex matches exact addresses; a range would silently never match
        raise click.UsageError(
            "FAIRE_ANNEX_ALLOWED_IPS takes exact IP addresses separated by spaces, not ranges")
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    os.environ[f"GIT_CONFIG_KEY_{count}"] = "annex.security.allowed-ip-addresses"
    os.environ[f"GIT_CONFIG_VALUE_{count}"] = value
    os.environ["GIT_CONFIG_COUNT"] = str(count + 1)


def _ci_identity() -> None:
    """Give git an identity in a CI job when it has none: ``git annex init`` and every commit
    faire makes need one, and runner containers have none. Only the environment of this process
    and of the git processes it starts is set, so nothing is written to disk and an identity
    configured by the site wins."""
    import os
    import subprocess
    from urllib.parse import urlsplit

    host = urlsplit(os.environ.get("CI_SERVER_URL", "")).hostname or "localhost"
    for setting, value in (("NAME", "faire"), ("EMAIL", f"faire@{host}")):
        found = subprocess.run(["git", "config", "--get", f"user.{setting.lower()}"],
                               capture_output=True, check=False)
        if found.returncode == 0 and found.stdout.strip():
            continue
        for role in ("AUTHOR", "COMMITTER"):
            os.environ.setdefault(f"GIT_{role}_{setting}", value)


@main.command("validate")
@click.argument("dmp_file", type=click.Path(exists=True, dir_okay=False))
def validate_cmd(dmp_file: str) -> None:
    """Check DMP_FILE against RDA DMP v1.3 and the faire profile."""
    _validate_file(dmp_file)


def _validate_file(dmp_file) -> None:
    """Report every violation of DMP_FILE and exit non-zero on any."""
    try:
        doc = load_document(dmp_file)
    except json.JSONDecodeError as e:
        click.echo(f"{dmp_file}: not valid JSON: {e}", err=True)
        sys.exit(1)
    violations = validate(doc)
    for v in violations:
        click.echo(str(v), err=True)
    if violations:
        sys.exit(1)
    click.echo(f"{dmp_file}: valid")


@main.command("bootstrap")
@click.argument("repository")
@click.argument("dmp_file", type=click.Path(dir_okay=False, path_type=Path),
                default="dmp.json")
@click.option("--vcs-ref", help="Template tag, branch or commit (default: the latest tag).")
@click.option("--data", "data", multiple=True, metavar="NAME=VALUE",
              help="Answer a question in advance; may be repeated.")
@click.option("--data-file", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="YAML file of answers given in advance.")
@click.option("--defaults", is_flag=True, help="Ask nothing: unanswered questions take "
              "their default.")
def bootstrap_cmd(repository, dmp_file, vcs_ref, data, data_file, defaults) -> None:
    """Write a first ma-DMP to DMP_FILE from the questions of REPOSITORY's `dmp` template."""
    from faire.templates import TemplateError, render_dmp

    if dmp_file.exists():
        raise click.ClickException(f"{dmp_file} exists: not overwritten")
    if not dmp_file.parent.is_dir():
        raise click.ClickException(f"no directory {dmp_file.parent}")
    answers = _answers(data, data_file)
    saved = dmp_file.with_name(f"{dmp_file.stem}.answers.yml")
    try:
        text = render_dmp(repository, vcs_ref, answers, defaults, answers_file=saved)
    except TemplateError as exc:
        note = f"\nanswers are in {saved}" if saved.exists() else ""
        raise click.ClickException(f"{exc}{note}") from exc
    except KeyboardInterrupt:
        if saved.exists():
            click.echo(f"\nanswers saved to {saved}; run the same command again to resume",
                       err=True)
        raise click.Abort from None
    with open(dmp_file, "x", encoding="utf-8") as f:  # kept even if invalid, to be edited
        f.write(text)
    click.echo(f"wrote {dmp_file}")
    _validate_file(dmp_file)


def _answers(data: tuple[str, ...], data_file: Path | None) -> dict:
    """Answers given in advance: the file's, then ``NAME=VALUE`` items over them."""
    import yaml

    answers = {}
    if data_file:
        answers = yaml.safe_load(data_file.read_text(encoding="utf-8")) or {}
        if not isinstance(answers, dict):
            raise click.UsageError("--data-file must map question names to answers")
    for item in data:
        name, sep, value = item.partition("=")
        if not sep:
            raise click.UsageError(f"--data {item!r} is not NAME=VALUE")
        answers[name] = value
    return answers


@main.command("runners")
@click.argument("repository")
@click.argument("directory", type=click.Path(file_okay=False, path_type=Path))
@click.option("--vcs-ref", help="Template tag, branch or commit (default: the latest tag).")
@click.option("--data", "data", multiple=True, metavar="NAME=VALUE",
              help="Answer a question in advance; may be repeated.")
@click.option("--data-file", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="YAML file of answers given in advance.")
@click.option("--defaults", is_flag=True, help="Ask nothing: unanswered questions take "
              "their default.")
@click.option("--platform", "platform_kind", type=click.Choice(["none", "gitlab"]),
              default="none", help="Where to create the runners; without one, tokens made by "
              "hand are given in FAIRE_RUNNER_TOKEN_<NAME>.")
@click.option("--group", help="Root group on the platform.")
@click.option("--platform-url", help="Platform URL, e.g. https://gitlab.example.org.")
@click.option("--reset-token", is_flag=True,
              help="Replace the token of a runner the group has but this directory lacks.")
@click.option("--dry-run", is_flag=True, help="Report what would change, change nothing.")
def runners_cmd(repository, directory, vcs_ref, data, data_file, defaults, platform_kind, group,
                platform_url, reset_token, dry_run) -> None:
    """Set up the runners of this host: render the `runners` template of REPOSITORY into
    DIRECTORY and create the runners it lists, with their tokens filled in."""
    import tempfile

    from faire.runners import RunnersError, provision
    from faire.templates import TemplateError, render_kind

    answers = _answers(data, data_file)
    if platform_url:  # the template's question about the server is answered by the option
        answers.setdefault("gitlab_url", platform_url)
    # bad platform options fail now, not after the questions have been answered
    platform = _platform(platform_kind, group, platform_url) if platform_kind != "none" else None
    with tempfile.TemporaryDirectory() as tmp:
        rendered = Path(tmp) / "out"
        try:
            render_kind(repository, "runners", rendered, directory, vcs_ref, answers, defaults)
            report = provision(rendered, directory,
                               lambda: platform,
                               reset_token=reset_token, dry_run=dry_run)
        except (TemplateError, RunnersError) as exc:
            raise click.ClickException(str(exc)) from exc
    for line in report:
        click.echo(line)
    if not dry_run:
        click.echo(f"wrote {directory}")


def _platform(kind: str, group: str | None, url: str | None):
    if kind == "none":
        return None
    if not group:
        raise click.UsageError("--group is required with a platform")
    if kind == "gitlab":
        import os

        from faire.platform.gitlab import GitLabPlatform

        token = os.environ.get("FAIRE_GITLAB_TOKEN")
        if not url or not token:
            raise click.UsageError("GitLab needs --platform-url and FAIRE_GITLAB_TOKEN")
        return GitLabPlatform(url, token, group)
    raise click.UsageError(f"unknown platform {kind!r}")


@main.command("init")
@click.argument("dmp_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--workdir", type=click.Path(file_okay=False), default=".",
              help="Working directory holding one clone per repository.")
@click.option("--platform", "platform_kind", type=click.Choice(["none", "gitlab"]),
              default="none", help="Without a platform the working directory is the project.")
@click.option("--group", help="Root group on the platform.")
@click.option("--platform-url", help="Platform URL, e.g. https://gitlab.example.org.")
@click.option("--dry-run", is_flag=True, help="Report what would change, change nothing.")
def init_cmd(dmp_file, workdir, platform_kind, group, platform_url, dry_run) -> None:
    """Create the project described by DMP_FILE, or reconcile it after an edit."""
    from faire.plan import Plan
    from faire.project import Project

    doc = load_document(dmp_file)
    violations = validate(doc)
    if violations:
        for v in violations:
            click.echo(str(v), err=True)
        click.echo("nothing created: the ma-DMP is not valid", err=True)
        sys.exit(1)
    project = Project(Plan.from_document(doc), dmp_file, workdir,
                      _platform(platform_kind, group, platform_url))
    report = project.init(dry_run=dry_run)
    prefix = "would " if dry_run else ""
    for action in report.actions:
        click.echo(f"{prefix}{action}")
    for setup in report.local:
        click.echo(f"{prefix}{setup} (this working directory only)")
    for diff in report.differences:
        click.echo(f"not applied: {diff}", err=True)
    if not report.actions and not report.differences:
        click.echo("no change")
    if report.differences:
        sys.exit(1)


@main.command("index")
@click.argument("dataset")
@click.argument("directory", type=click.Path(exists=True, file_okay=False))
@click.option("--clone", "clone_path", type=click.Path(file_okay=False),
              help="Where a DATASET URL is cloned (default: ./<repository name>).")
@click.option("--item", "single", is_flag=True,
              help="DIRECTORY itself is the only item (e.g. the session folder a DICOM "
                   "receiver just wrote), instead of each of its top-level entries.")
@click.option("--subdataset/--no-subdataset", "subdatasets", default=None,
              help="Each sample is its own dataset with its own platform repository "
                   "(default: faire.index.subdatasets of the instance).")
@click.option("--archive/--no-archive", default=None,
              help="Store each sample as one tar, its files served by datalad-next's "
                   "archivist (default: faire.index.archive of the instance).")
@click.option("--dry-run", is_flag=True, help="Show the heuristic's decisions only.")
def index_cmd(dataset, directory, clone_path, single, subdatasets, archive, dry_run) -> None:
    """Add the received files in DIRECTORY to the stream instance DATASET.

    DATASET is a local clone or the URL of the instance's repository. Pushing over HTTPS
    authenticates with FAIRE_GITLAB_TOKEN when set, else with git's own credentials."""
    import os
    from contextlib import nullcontext
    from pathlib import Path

    from faire.indexing import Indexer, IndexingError
    from faire.platform import credentials

    local = Path(dataset).exists()
    url = None if local else dataset
    path = Path(dataset) if local else Path(clone_path or _repository_name(dataset))
    if local and clone_path:
        raise click.UsageError("--clone applies to a DATASET URL only")
    if url is None and path.is_dir():
        from datalad.api import Dataset

        repo = Dataset(path).repo
        url = repo.config.get("remote.origin.url") if repo else None
    token = os.environ.get("FAIRE_GITLAB_TOKEN")
    auth = (credentials.git_auth(url, token) if token and url and url.startswith("http")
            else nullcontext())
    try:
        with auth:
            ds = _dataset(str(path)) if local else _clone(url, path)
            indexer = Indexer(ds, subdatasets=subdatasets, archive=archive)
            if indexer.subdatasets and not dry_run:
                indexer.platform = _instance_platform(url, token, indexer.unit.logical)
            for line in indexer.index(Path(directory), dry_run=dry_run, single=single):
                click.echo(line)
    except IndexingError as exc:
        raise click.ClickException(str(exc)) from exc


def _instance_platform(url: str | None, token: str | None, logical: str):
    """The GitLab platform hosting the instance at ``url``, its group found from the
    instance's logical path; None without an HTTPS origin or a token."""
    from urllib.parse import urlsplit

    from faire.platform.gitlab import GitLabPlatform
    from faire.remotes import repo_path

    if not (url and token and url.startswith("http")):
        return None
    path = repo_path(url)
    if not path.endswith("/" + logical):
        raise click.ClickException(f"{url} is not at the plan's location of {logical}")
    parts = urlsplit(url)
    port = f":{parts.port}" if parts.port else ""
    return GitLabPlatform(f"{parts.scheme}://{parts.hostname}{port}", token,
                          path[: -len(logical) - 1])


def _repository_name(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")


def _same_url(url: str) -> str:
    """Comparable form of a clone source: DataLad records ``file://`` URLs as paths."""
    from urllib.parse import unquote, urlsplit

    return unquote(urlsplit(url).path) if url.startswith("file://") else url


def _clone(url: str, path):
    """A clone of ``url`` at ``path``: reused when it is one, cloned when absent."""
    from datalad.api import Dataset, clone

    if path.exists() and any(path.iterdir()):
        ds = Dataset(path)
        origin = ds.repo.config.get("remote.origin.url") if ds.repo else None
        if origin is None or _same_url(origin) != _same_url(url):
            raise click.ClickException(f"{path} exists and is not a clone of {url}")
        return ds
    return clone(source=url, path=str(path), result_renderer="disabled")


def _dataset(path: str):
    """The dataset at ``path``. A CI checkout is a plain git clone: git-annex is initialized
    there when origin has a git-annex branch."""
    from datalad.api import Dataset
    from datalad.runner.exception import CommandError
    from datalad.support.annexrepo import AnnexRepo

    ds = Dataset(path)
    if ds.repo is None or isinstance(ds.repo, AnnexRepo):
        return ds
    try:
        ds.repo.call_git(["fetch", "-q", "origin",
                          "+refs/heads/git-annex:refs/remotes/origin/git-annex"])
    except CommandError as exc:
        logger.debug("%s is not an annex dataset: %s", path, exc)
        return ds  # not an annex dataset
    AnnexRepo(ds.path, create=False, init=True)
    return Dataset(path)


def _dataset_plan(ds):
    from faire.project import dataset_plan

    return dataset_plan(ds)


@main.command("plan")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--ci-render", type=click.Choice(["gitlab", "github"]),
              help="Emit a CI-native pipeline instead of the neutral task list.")
@click.option("--stage", default="collection", help="Stage whose checks a session runs.")
@click.option("--project-path", envvar="CI_PROJECT_PATH",
              help="Platform path of this repository (default: CI_PROJECT_PATH).")
def plan_cmd(dataset_path, ci_render, stage, project_path) -> None:
    """Say what a pipeline does on the current branch (tasks of a session by default)."""
    import os

    from faire import layout
    from faire import tasks as T

    ds = _dataset(dataset_path)
    branch = ds.repo.get_active_branch() or os.environ.get("CI_COMMIT_REF_NAME", "")
    plan, unit = _dataset_plan(ds)
    downstream: tuple[str, ...] = ()
    previews: tuple[str, ...] = ()
    sync = superdataset = False
    if plan and unit:
        superdataset = unit.is_superdataset

        def paths(datasets) -> tuple[str, ...]:
            targets = [layout.logical_path(d) for d in datasets]
            return (T.downstream_paths(project_path, unit.logical, targets)
                    if project_path else tuple(targets))

        downstream = paths(plan.derived_from(unit.dataset.id))
        previews = paths(plan.previews_of(unit.dataset.id))
        sync = bool(unit.dataset.distributions_at("accepted"))
    from faire.rules import RuleError

    try:
        pipe = T.pipeline(ds, branch, stage, downstream, sync, superdataset, previews,
                          cache_runner=os.environ.get("FAIRE_CACHE_RUNNER") or None,
                          git_runner=os.environ.get("FAIRE_GIT_RUNNER") or None,
                          data_runner=os.environ.get("FAIRE_DATA_RUNNER") or None)
    except (T.TaskError, RuleError) as exc:
        raise click.ClickException(str(exc)) from exc
    for name, reason in pipe.skipped:
        click.echo(f"check {name} not applicable: {reason}", err=True)
    if ci_render == "gitlab":
        click.echo(T.render_gitlab(pipe), nl=False)
    elif ci_render == "github":
        click.echo(T.render_github(pipe))
    else:
        click.echo(T.as_json(pipe.tasks))


@main.command("run")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--task", "task_id", help="Task id from `faire plan`.")
@click.option("--all", "run_all", is_flag=True, help="Run every due task, wave after wave.")
@click.option("--no-push", is_flag=True, help="Commit locally only.")
@click.option("--adopt-source", "adopt", multiple=True, metavar="PATH",
              help="With --task update: register the dataset a source's origin now holds, when "
                   "it was recreated (another DataLad id than the registered one).")
def run_cmd(dataset_path, task_id, run_all, no_push, adopt) -> None:
    """Run one task, or all due tasks, of the current session branch.

    Task ``update`` (planned on ``base``) moves source pointers, merges ``base`` into ``dev``,
    ``pilot`` and open sessions, and opens sessions for new samples. It stops at a source whose
    origin was recreated, until ``--adopt-source`` names it."""
    from faire import lifecycle as L
    from faire import tasks as T
    from faire.branches import SourceReplaced

    if bool(task_id) == bool(run_all):
        raise click.UsageError("give either --task or --all")
    if adopt and task_id != "update":
        raise click.UsageError("--adopt-source goes with --task update")
    if task_id == "update" or not no_push:  # update fetches origin whatever --no-push says
        _require_ci_token()
    ds = _dataset(dataset_path)
    try:
        if task_id == "update":
            try:
                platform, repo = _platform_from_env()
            except click.ClickException as exc:
                logger.debug("continuing without a platform: %s", exc)
                platform = repo = None
            for line in L.update(ds, platform, repo, adopt) or ["nothing to update"]:
                click.echo(line)
        elif task_id:
            click.echo(f"{task_id}: {T.run_task(ds, task_id, push=not no_push)}")
        else:
            for line in T.run_all(ds, push=not no_push):
                click.echo(line)
    except (T.TaskError, L.LifecycleError, SourceReplaced) as exc:
        raise click.ClickException(str(exc)) from exc


@main.command("test")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--stage", required=True, type=click.Choice(["collection", "accepted", "release"]))
@click.option("--check", "only", help="Run only this check.")
def test_cmd(dataset_path, stage, only) -> None:
    """Run the checks of STAGE; exit non-zero when a blocking check fails."""

    ds = _dataset(dataset_path)
    if not _run_checks(ds, stage, only):
        sys.exit(1)


def _run_checks(ds, stage: str, only: str | None = None, pilot_gate: bool = False) -> bool:
    """Run and report the checks of ``stage``; False when a blocking one fails (with
    ``pilot_gate``, one not configured by a proposal entry)."""
    from faire import lifecycle as L
    from faire import tasks as T
    from faire.rules import COMPLETENESS, configured, load, proposals
    from faire.state import sample_of

    sample = sample_of(ds.repo.get_active_branch() or "")
    waived = _waived(ds, sample)
    results = []
    incomplete: tuple[str, ...] = ()
    if sample and stage == "collection" and only in (None, COMPLETENESS):
        ok, text = L.completeness(ds, sample)
        results.append(T.CheckResult(COMPLETENESS, True, ok, text, []))
        incomplete = () if ok else (COMPLETENESS,)
    if only != COMPLETENESS:
        results += T.run_checks(ds, stage, sample, only, waived, incomplete)
    found = proposals(ds) if pilot_gate else {}
    exempt = {c.name for c in load(ds)[1].values() if configured(c, found)}
    failed = False
    for r in results:
        verdict = ("not applicable" if not r.applies
                   else "ok" if r.passed else "FAILED" if r.blocking else "warning")
        click.echo(f"{r.name}: {verdict}")
        if r.output:
            click.echo("  " + r.output.replace("\n", "\n  "))
        for m in r.modified:
            click.echo(f"  modified the dataset: {m}")
        failed |= r.blocking and not r.passed and r.name not in exempt
    return not failed


def _waived(ds, sample) -> tuple[str, ...]:
    from faire.lifecycle import waived_patterns

    return waived_patterns(ds, sample) if sample else ()


def _require_ci_token() -> None:
    """In a GitLab CI job, stop at once without FAIRE_GITLAB_TOKEN: the job token is removed
    from ``origin`` by the job's setup, so git has no other credentials and would fail later
    with an unrelated "unable to get password from user"."""
    import os

    if os.environ.get("GITLAB_CI") and not os.environ.get("FAIRE_GITLAB_TOKEN"):
        raise click.ClickException(
            "FAIRE_GITLAB_TOKEN is not set in this job, so git cannot authenticate: set it as "
            "a CI/CD variable of the root group (a protected variable reaches protected "
            "branches only)")


def _platform_from_env():
    """The platform of the running CI job (GitLab), with a token from FAIRE_GITLAB_TOKEN."""
    import os

    from faire.platform.gitlab import GitLabPlatform

    url, token = os.environ.get("CI_SERVER_URL"), os.environ.get("FAIRE_GITLAB_TOKEN")
    path = os.environ.get("CI_PROJECT_PATH")
    if not (url and token and path):
        raise click.ClickException("needs CI_SERVER_URL, CI_PROJECT_PATH and FAIRE_GITLAB_TOKEN")
    platform = GitLabPlatform(url, token, path.rsplit("/", 1)[0])
    return platform, platform.get_repository(path)


@main.command("report")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--task", "task_id", help="Task id whose job ended.")
@click.option("--check", "check", help="Check whose job ended.")
def report_cmd(dataset_path, task_id, check) -> None:
    """After a task or check job (CI ``after_script``): give annexed artifacts their content
    and link the reports in the faire comment of the session's pull request.

    Reads CI_JOB_STATUS and CI_JOB_URL; links need CI_SERVER_URL, CI_PROJECT_PATH and
    FAIRE_GITLAB_TOKEN."""
    import os

    from faire import reports as R

    if bool(task_id) == bool(check):
        raise click.UsageError("give either --task or --check")
    ds = _dataset(dataset_path)
    try:
        platform, repo = _platform_from_env()
    except click.ClickException as exc:
        logger.debug("continuing without a platform: %s", exc)
        platform = repo = None
    kind, ident = ("task", task_id) if task_id else ("check", check)
    try:
        for line in R.report(ds, kind, ident, os.environ.get("CI_JOB_STATUS", "unknown"),
                             os.environ.get("CI_JOB_URL", ""), platform, repo):
            click.echo(line)
    except R.ReportError as exc:
        raise click.ClickException(str(exc)) from exc


@main.command("status")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--write", is_flag=True,
              help="Only write the table (the recorded step run by plain `faire status`).")
@click.option("--no-push", is_flag=True)
@click.option("--next-wave", is_flag=True,
              help="End a CI wave: start the next pipeline if the branch moved since "
                   "CI_COMMIT_SHA and recording the status did not.")
def status_cmd(dataset_path, write, no_push, next_wave) -> None:
    """Update the source-stream status of the current session's sample."""
    from faire import lifecycle as L
    from faire.state import sample_of

    if not (write or no_push):
        _require_ci_token()
    ds = _dataset(dataset_path)
    branch = ds.repo.get_active_branch() or ""
    label = sample_of(branch)
    if label is None:
        raise click.ClickException(f"{branch!r} is not a session branch")
    if write:
        L.write_status(ds, label, L.compute(ds, label, branch))
        return
    changed = L.record_status(ds, push=not no_push)
    for stream, value in sorted(L.current(ds, label).items()):
        click.echo(f"{stream}: {value}")
    if not changed:
        click.echo("no change")
        if next_wave and not no_push:
            import os

            from faire import tasks as T

            platform, repo = _platform_from_env()
            click.echo(T.next_wave(ds, os.environ.get("CI_COMMIT_SHA", ""), platform, repo))


@main.command("mark")
@click.argument("assignment", metavar="STREAM=missing")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--by", help="Who declares it (default: the CI user).")
@click.option("--no-push", is_flag=True)
def mark_cmd(assignment, dataset_path, by, no_push) -> None:
    """Declare a source stream absent for the current session (missing or partial)."""
    if not no_push:
        _require_ci_token()
    from faire import lifecycle as L

    stream, _, value = assignment.partition("=")
    if value != "missing":
        raise click.UsageError("use STREAM=missing")
    try:
        result = L.mark(_dataset(dataset_path), stream, by or L.reviewer(), push=not no_push)
    except L.LifecycleError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"{stream}: {result}")


@main.command("merge")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--pilot", is_flag=True,
              help="Use the session as pilot: merge it into `pilot` and keep it open.")
def merge_cmd(dataset_path, pilot) -> None:
    """Merge the current session into its target once its pull request is approved.

    With --pilot, merge a regular session into `pilot` without approval, once the blocking
    checks other than those a proposal entry configures passed; the session stays open.

    In CI, the job runs after the blocking checks of CI_COMMIT_SHA passed; elsewhere the
    checks run first. Needs CI_SERVER_URL, CI_PROJECT_PATH and FAIRE_GITLAB_TOKEN."""
    import os

    from faire import lifecycle as L

    ds = _dataset(dataset_path)
    platform, repo = _platform_from_env()
    checked = os.environ.get("CI_COMMIT_SHA") or None
    try:
        target = L.merge_session(ds, platform, repo, checked,
                                 lambda: _run_checks(ds, "collection", pilot_gate=pilot),
                                 pilot=pilot)
    except L.LifecycleError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"merged into {target}")


@main.command("merge-driver", hidden=True)
@click.argument("kind", type=click.Choice(["tsv", "json"]))
@click.argument("base")
@click.argument("ours")
@click.argument("theirs")
@click.argument("path")
def merge_driver_cmd(kind, base, ours, theirs, path) -> None:
    """git merge driver: `faire merge-driver KIND %O %A %B %P`."""
    from faire.merging import Conflict, run_driver

    try:
        run_driver(kind, base, ours, theirs, path)
    except Conflict as exc:
        click.echo(f"faire: {path}: {exc}", err=True)
        sys.exit(1)


@main.command("propose")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
def propose_cmd(dataset_path) -> None:
    """Run the proposal entries on `pilot` and propose their output to `base`.

    Needs CI_SERVER_URL, CI_PROJECT_PATH and FAIRE_GITLAB_TOKEN to open pull requests;
    without them the branches are pushed only."""
    from faire import lifecycle as L

    _require_ci_token()
    ds = _dataset(dataset_path)
    try:
        platform, repo = _platform_from_env()
    except click.ClickException as exc:
        logger.debug("continuing without a platform: %s", exc)
        platform = repo = None
    try:
        lines = L.propose(ds, platform, repo)
    except L.LifecycleError as exc:
        raise click.ClickException(str(exc)) from exc
    for line in lines or ["no proposal entries"]:
        click.echo(line)


@main.command("cache")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False),
              help="The superdataset, holding the ma-DMP.")
def cache_cmd(dataset_path) -> None:
    """Fill the local collection cache (FAIRE_COLLECTION_CACHE) with what the study uses."""
    from pathlib import Path

    from faire.cache import fill
    from faire.containers import ContainerError
    from faire.plan import Plan, load_document
    from faire.project import DMP_FILE

    dmp = Path(dataset_path) / DMP_FILE
    if not dmp.is_file():
        raise click.ClickException(f"no {DMP_FILE} in {dataset_path}")
    try:
        lines = fill(Plan.from_document(load_document(dmp)))
    except ContainerError as exc:
        raise click.ClickException(str(exc)) from exc
    for line in lines:
        click.echo(line)


@main.command("sync")
@click.option("--stage", required=True, type=click.Choice(["collection", "accepted", "release"]))
@click.option("--dmp", "dmp_file", type=click.Path(exists=True, dir_okay=False),
              help="ma-DMP (default: the one the dataset tracks).")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--distribution", "only", help="Only the distribution with this title.")
@click.option("--ref", "refs", multiple=True,
              help="Branches or tags to push (default: the checked-out branch).")
def sync_cmd(stage, dmp_file, dataset_path, only, refs) -> None:
    """Push to the dataset's distributions bound to STAGE."""
    from faire.distribution import SyncError, sync

    ds = _dataset(dataset_path)
    plan = _distribution_plan(ds, dmp_file)
    refs = list(refs) or [ds.repo.get_active_branch()]
    try:
        for line in sync(plan, ds, stage, refs, only):
            click.echo(line)
    except SyncError as exc:
        raise click.ClickException(str(exc)) from exc


def _distribution_plan(ds, dmp_file):
    from faire.plan import Plan

    if dmp_file:
        doc = load_document(dmp_file)
        if validate(doc):
            raise click.ClickException("the ma-DMP is not valid")
        return Plan.from_document(doc)
    plan, _ = _dataset_plan(ds)
    if plan is None:
        raise click.ClickException("the dataset tracks no ma-DMP; give --dmp")
    return plan


@main.command("verify")
@click.option("--dmp", "dmp_file", type=click.Path(exists=True, dir_okay=False),
              help="ma-DMP (default: the one the dataset tracks).")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--distribution", "only", help="Only the distribution with this title.")
@click.option("--ref", "refs", multiple=True,
              help="Branches or tags whose files to check (default: the checked-out branch).")
@click.option("--fast", is_flag=True,
              help="Read git-annex's location records only; ask no remote.")
@click.option("--report", "report_path", default="faire-verify.json",
              type=click.Path(dir_okay=False), help="JSON report of every gap.")
@click.option("--no-push", is_flag=True,
              help="Keep location log corrections local instead of pushing them to origin.")
def verify_cmd(dmp_file, dataset_path, only, refs, fast, report_path, no_push) -> None:
    """Check each distribution's storage holds the content it wants; exit 1 on any gap.

    Reports only: nothing is sent or dropped. Content found missing is recorded as such
    (and pushed to origin), so the next `faire sync` sends it again."""
    import json

    from faire.distribution import SyncError, verify

    ds = _dataset(dataset_path)
    plan = _distribution_plan(ds, dmp_file)
    refs = list(refs) or [ds.repo.get_active_branch() or "HEAD"]
    try:
        result = verify(plan, ds, refs, only, fast=fast, push=not no_push)
    except SyncError as exc:
        raise click.ClickException(str(exc)) from exc
    for line in result.lines():
        click.echo(line)
    with open(report_path, "w", encoding="utf-8") as fd:
        json.dump(result.as_dict(), fd, indent=2)
    if not result.ok:
        sys.exit(1)


@main.command("release")
@click.option("--dataset", "dataset_path", default=".", type=click.Path(file_okay=False))
@click.option("--tag", "do_tag", is_flag=True,
              help="On main after the release merge: tag and push the tags.")
@click.option("--allow-real-dates", is_flag=True, envvar="FAIRE_ALLOW_REAL_DATES",
              help="Release even if a fake-dated dataset holds real dates (reported as "
                   "warnings). Real dates may disclose acquisition dates.")
def release_cmd(dataset_path, do_tag, allow_real_dates) -> None:
    """Release the study from the superdataset's rel/<version> branch."""
    from faire import release as R

    ds = _dataset(dataset_path)
    plan, unit = _dataset_plan(ds)
    if plan is None or unit is None or not unit.is_superdataset:
        raise click.ClickException("run release in a clone of the superdataset")
    try:
        if do_tag:
            lines = R.tag(ds, plan)
        else:
            try:
                platform, repo = _platform_from_env()
            except click.ClickException as exc:
                logger.debug("continuing without a platform: %s", exc)
                platform = repo = None
            lines = R.release(ds, plan, platform, repo, allow_real_dates)
    except R.ReleaseError as exc:
        raise click.ClickException(str(exc)) from exc
    for line in lines:
        click.echo(line)
