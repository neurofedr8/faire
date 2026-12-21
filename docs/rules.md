# Rules and checks

A dataset's computations are DataLad container entries in its `.datalad/config`, shipped by
its template. faire reads `faire-*` keys on those entries; everything else is plain
datalad-container configuration (`image`, `cmdexec`).

## Rules

```ini
[datalad "containers.convert"]
    image = code/containers/images/toy-1.0.sh
    cmdexec = sh {img} {cmd}
    faire-sourcedata = dicoms                       ; multi-valued; "." is this dataset
    faire-input = sourcedata/dicoms/*/sub-{subject}/ses-{session}/*.dat   ; multi-valued
    faire-output = sub-{subject}/ses-{session}/anat                       ; multi-valued
    faire-cmd = copy sub-{subject}/ses-{session}/anat {inputs}
    faire-after = unwarp                            ; optional, multi-valued
    faire-runner = gpu                              ; optional runner tag
    faire-remotes = collection-sensitive-*          ; optional, special remotes the job enables
    faire-timeout = 14h                             ; optional, timeout of the CI job
    faire-sbatch = --partition gpu --cpus-per-task 8 --mem 32G   ; optional, Slurm options of the CI job
```

| Key | Meaning |
|---|---|
| `faire-sourcedata` | Sources the rule reads. Without `.` the rule is **primary**: it runs first on a new session branch. With `.` it is **secondary**: it works on the converted data of the branch. |
| `faire-input` | Files the rule reads. All patterns must match before the rule runs. |
| `faire-output` | Files or directories the rule writes; passed to `datalad containers-run --output`. |
| `faire-cmd` | Arguments substituted for `{cmd}` in `cmdexec`. May use DataLad's `{inputs}` and `{outputs}`. |
| `faire-after` | Rules this one runs after when both are planned. Changes made by later rules never make an earlier rule due again. |
| `faire-runner` | Runner tag of the CI job running this rule. |
| `faire-timeout` | Timeout of the CI job, in hours and minutes: `14h`, `90m`, `1h30m`. Checks take it too. Unset, the job keeps the platform's default (60 minutes on GitLab). GitLab ends a job at the maximum job timeout of its runner at the latest: see `maximum_timeout` in [GitLab](gitlab.md#setting-up-a-hosts-runners). |
| `faire-sbatch` | Slurm options of the CI job, as one `sbatch` command line string. Rendered on GitLab as the `COMMAND_OPTIONS_SBATCH` variable read by the [Slurm custom executor](https://github.com/NeuroFedR8/gitlab-ci-custom-executor-slurm-enroot_apptainer), with `-t <minutes>` added from `faire-timeout` unless the options hold `-t`/`--time`; `JOB_TIME_SEC` is set from `faire-timeout` so the executor can reuse an allocation. Checks take it too. Ignored on GitHub and by runners that do not use that executor. |
| `faire-remotes` | Special remotes, as names or patterns separated by spaces or commas, that the CI job enables (its `FAIRE_ENABLE_REMOTES`, see [GitLab](gitlab.md#ci-variables-and-jobs)). Checks take it too. Unset, the job keeps the CI/CD variable of the same name. |

Patterns and commands use `{entity}` placeholders, filled from the session's sample (the entity
names of the ma-DMP), and glob wildcards: `*` within a path segment, `**` across segments.
Patterns may reach into `sourcedata/` subdatasets. A pattern naming a directory (with or without a
trailing `/`) matches the files under it.

A rule is **due** on a session branch when its inputs exist and either it has not run on the
branch, or its inputs (file contents and source subdataset commits) differ from what they were
right after its last run. A run is a commit carrying DataLad's run record and the trailers
`faire-rule` and `faire-sample`; `datalad rerun` re-executes it.

Rules of one session run in parallel. The template must ensure that rules write different
files; files every rule might touch (e.g. `dataset_description.json`) must stay out of rule
outputs. Two rules modifying the same file in place must be ordered with `faire-after`;
otherwise `faire plan` stops with a message naming them once one of them ran twice without the
sample's source data changing.

## Checks

```ini
[datalad "containers.validate"]
    image = code/containers/images/toy-1.0.sh
    cmdexec = sh {img} {cmd}
    faire-check = blocking          ; or advisory
    faire-stage = collection        ; multi-valued: collection, accepted, release
    faire-cmd = check .
    faire-input = sub-{subject}/ses-{session}/**   ; optional: content to retrieve first
    faire-config = .forbids         ; optional, multi-valued: paths the check needs
    faire-after = other-check       ; optional, multi-valued: checks that must pass first
```

A check applies only when every `faire-config` path exists on the branch and, on a session,
when one of its `faire-input` patterns matches a file of the sample. `faire plan` plans no job
for a check that does not apply and reports it with the reason on stderr; `faire test` lists it
as `not applicable`. A template can thus ship a check that stays dormant until its
configuration is added, or that runs only on sessions with the data it reads. A check for a
modality the study never acquires is better left out of the template by its copier conditions.

A check with `faire-after` runs only once the checks it names passed: in CI its job `needs`
them, and `faire test` skips it (as `not applicable`) when one failed. A named check that does
not apply on the branch is ignored. `completeness`, faire's own check, may be named too: the
check then waits until every stream of the session has arrived or been marked missing. Use it to run a costlier check, which fetches more
content, only after a cheap one passed.

A check runs its `cmdexec` directly (no run record) and must leave the dataset unchanged; a
check that modifies a file fails. A failing blocking check makes `faire test` exit non-zero;
an advisory one only warns. Checks see the environment variables `FAIRE_STAGE`,
`FAIRE_SAMPLE` and `FAIRE_WAIVED` (output patterns of streams a reviewer declared missing or
partial, one per line).

## Restricted content

A rule's command may tag outputs with git-annex metadata, and the distributions' `wanted`
expressions then decide which storage receives them. Two `collection` distributions at different
locations, with exactly opposite expressions, keep restricted content apart:

| Distribution | `wanted` |
|---|---|
| restricted storage | `metadata=distribution-restrictions=*` |
| other storage | `not metadata=distribution-restrictions=*` |

faire sets and removes nothing: the command does, and faire pushes what each storage wants once
the command has run. A tag belongs to a file's content, so add the file to the annex first:

```sh
git annex add sub-01/anat/T1w.nii.gz
git annex metadata -s distribution-restrictions=sensitive sub-01/anat/T1w.nii.gz
```

git-annex copies the tags to the new content of a file that is modified and added again, so a
rewritten file stays restricted. To lift the restriction, add the new content first:

```sh
git annex add sub-01/anat/T1w.nii.gz
git annex metadata --remove distribution-restrictions sub-01/anat/T1w.nii.gz
```

Removing the tag before adding would lift it from the earlier content instead. A command must
fail when it cannot tag: an untagged file goes to the other storage. Only annexed files can be
restricted; a file kept in git reaches the platform.

## Reports

Rules and checks may publish files of their job as CI artifacts, and link some of them from the
session's pull request:

```ini
[datalad "containers.mriqc"]
    faire-artifact = sub-{subject}_ses-{session}_*.html   ; multi-valued
    faire-artifact = sub-{subject}/figures
    faire-artifact-when = always                          ; on_success (default), on_failure
    faire-report = sub-{subject}_ses-{session}_*.html     ; multi-valued, among the artifacts
```

The job collects the files `faire-artifact` matches for its sample, when its outcome fits
`faire-artifact-when` (`always` suits a test whose detailed report matters most when it
fails). After the job's script, `faire report` replaces annexed files among them by their
content (the commit keeps them annexed) and sets the entry's line in faire's comment on the
pull request: the job's outcome and links to the `faire-report` files. A rerun replaces the
line. A `faire-report` pattern no `faire-artifact` pattern covers is refused. A check may write
its artifacts: they do not count as modifying the dataset.

## Proposal entries

```ini
[datalad "containers.forbids-init"]
    image = code/containers/images/forbids.sif
    cmdexec = {img} {cmd}
    faire-propose = .forbids        ; multi-valued: the only paths it may write
    faire-cmd = init . --scanner-specific
```

A proposal entry derives configuration from the accepted pilots: `faire propose` runs it on
`pilot` after each pilot merge and proposes its output to `base` (see "Configuration from
pilots" in `docs/lifecycle.md`). It fails when the command writes outside its declared paths.
Two entries may not declare overlapping paths. A check whose `faire-config` lies under a
proposal entry's path is *configured by pilots*: advisory on pilot sessions, and outside the
gate of using a session as pilot.

## Branches

- `base`: template content, rules, checks and `sourcedata/` pointers. Upstream
  changes land here only.
- `convert/<sample>` and `convert-pilot/<sample>`: one per session, started from `base`, merged
  into `dev` or `pilot` after review. Their diff is the sample's outputs and status only.
- `dev` and `pilot`: accepted data; faire merges `base` into them without review.

## Commands and CI

Each template ships a fixed `.gitlab-ci.yml` that runs `faire plan --ci-render gitlab` and
executes the child pipeline it renders. The branch decides:

| Branch | Pipeline |
|---|---|
| `base` | `faire run --task update`: sources to their `dev` heads on `base`, `base` merged into `dev`, `pilot` and every open session, sessions opened (with draft pull requests) for new samples |
| `dev` | `faire sync --stage accepted` when the dataset has accepted distributions; trigger the `base` pipeline of each dataset derived from this one (from the ma-DMP the dataset tracks in `.faire/dmp.json`) |
| `pilot` | `faire propose` when the dataset has proposal entries; pilots are not distributed and do not cascade to derived datasets |
| session, tasks due | `faire run --task <id>` per task (parallel, ordered by `faire-after`), then `faire status --next-wave` |
| session, nothing due | `faire test` per applicable check, including `completeness`, a manual `faire mark <stream>=missing` job per pending stream, the manual `faire merge`, and, with proposal entries, a manual `faire merge --pilot` on `convert/*` |

```
faire plan                       # due tasks of the session as JSON
faire plan --ci-render gitlab    # the GitLab child pipeline of the current branch
faire plan --ci-render github    # inputs for GitHub Actions: jobs, task matrices, checks
faire run --task convert:subject-01_session-a
faire run --all                  # every wave in one process (works on any CI)
faire test --stage collection
```

`faire run --task` commits, pushes content to the dataset's `collection-*` remotes, then
merges the remote branch and pushes, retrying when other tasks pushed first. On GitLab its
pushes skip CI (`-o ci.skip`). `faire status --next-wave` ends the wave: its push starts the
next pipeline, or, when the status did not change but the branch moved, it starts one through
the platform. Pipelines on a settled branch run the checks.
