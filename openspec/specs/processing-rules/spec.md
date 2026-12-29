# processing-rules Specification

## Purpose

Defines how a dataset declares its computations and checks as container entries, how faire decides what is due, and how tasks are planned, rendered for CI and run.

## Requirements

### Requirement: Rules are container entries
A rule SHALL be a datalad-container entry of the dataset carrying faire keys: one or more `faire-sourcedata` (source ids, or `.` for the dataset itself), `faire-input` and `faire-output` patterns using sample entities, and `faire-cmd`. A rule without `.` among its sources is primary; a rule with `.` is secondary.

#### Scenario: Primary and secondary
- **WHEN** `heudiconv` lists `dicoms` and `bidsphysio` lists `.` and `physio`
- **THEN** `heudiconv` is reported primary and `bidsphysio` secondary

### Requirement: Checks are container entries
A check SHALL be a container entry with `faire-check` set to `blocking` or `advisory` and one or more `faire-stage`. `faire test` SHALL execute checks for a stage with the entry's call format, without recording a run, and SHALL fail a check that modifies the worktree. A failing blocking check SHALL make `faire test` exit non-zero; a failing advisory check SHALL only warn.

#### Scenario: Check modifies files
- **WHEN** a check writes a file in the dataset
- **THEN** the check fails and the change is reported

### Requirement: Check applicability
A check MAY declare `faire-config` paths and `faire-input` patterns. A check SHALL apply on a branch only when every `faire-config` path exists there and, on a session branch, when at least one `faire-input` pattern expanded with the sample's entities matches. `faire plan` SHALL NOT plan a check that does not apply, and `faire plan` and `faire test` SHALL report it with the reason.

#### Scenario: Configuration absent
- **WHEN** `forbids` declares `faire-config = .forbids` and `.forbids` does not exist on the session branch
- **THEN** no `forbids` job is planned, the pipeline can merge, and the plan reports `forbids` not applicable: `.forbids` absent

#### Scenario: Inputs absent
- **WHEN** a physio check declares `faire-input = sub-{subject}/ses-{session}/func/*_physio.tsv.gz` and the session has no physio
- **THEN** the check is not planned on that session

### Requirement: Proposal entries
A container entry with `faire-propose` paths and `faire-cmd` SHALL be a proposal entry. `faire propose` SHALL run each proposal entry on a checkout of `pilot` and fail if it modifies paths outside its declared ones. Its CI job SHALL run on the entries' `faire-runner`.

#### Scenario: Out of bounds
- **WHEN** a proposal entry declaring `.forbids` also writes `README`
- **THEN** `faire propose` fails naming `README` and nothing is pushed

### Requirement: Due tasks
A task is a rule applied to one sample. It SHALL be due when its inputs exist at HEAD and either no run record of the rule for that sample exists since the branch left its base, or the fingerprint of its inputs (contents of the files its patterns match, inside source subdatasets and their own subdatasets as well) at HEAD differs from that at its last record commit. A pattern naming a directory SHALL match the files under it. Differences introduced only by commits of rules ordered after it SHALL be ignored.

#### Scenario: In-place rule
- **WHEN** a defacing rule rewrote the file it reads and nothing else changed
- **THEN** it is not due

#### Scenario: Source moved
- **WHEN** the `sourcedata/physio` pointer moves after `bidsphysio` ran and the sample's physio files changed
- **THEN** `bidsphysio` is due

#### Scenario: Other samples arrived
- **WHEN** the `sourcedata/dicoms` pointer moves only because another sample was indexed
- **THEN** no rule of this sample is due

#### Scenario: Sample subdataset as input
- **WHEN** a rule's input is `sourcedata/dicoms/*/sub-{subject}/ses-{session}`, a subdataset of the instance
- **THEN** the rule is due once it exists, and `{inputs}` is that one folder

### Requirement: Optional ordering
`faire-after` MAY name rules a rule runs after. It SHALL only order rules; a rule SHALL NOT be forced to run by it.

#### Scenario: Ordered chain
- **WHEN** `pydeface` declares `faire-after = unwarp` and both are due
- **THEN** `pydeface` runs after `unwarp` finishes

### Requirement: Plan
`faire plan` SHALL decide from the branch: on `base`, the `update` task; on `dev`, `accepted` distributions and triggers of downstream datasets' `base`; on `pilot`, `faire propose` when the dataset has proposal entries; on a session branch, the due tasks (id, rule, sample, order constraints, runner) followed by `faire status`, or, when no task is due, the applicable checks, a manual waiver job per pending stream, a manual `faire merge` job, and on a `convert/*` branch of a dataset with proposal entries a manual use-as-pilot job; on the superdataset's `rel/*` and `main`, the release steps. On a `convert-pilot/*` branch, checks whose `faire-config` a proposal entry writes SHALL be advisory.

#### Scenario: Branch decides
- **WHEN** plan runs on `base`
- **THEN** it plans only `update`

#### Scenario: Settled session
- **WHEN** plan runs on a session branch with no task due
- **THEN** it plans the checks and a manual merge job

#### Scenario: Pilot push
- **WHEN** plan runs on `pilot` of a dataset with the proposal entry `forbids-init`
- **THEN** it plans only `faire propose`

#### Scenario: Pilot session
- **WHEN** plan runs on a settled `convert-pilot/*` branch and `.forbids` exists
- **THEN** the `forbids` check is planned as advisory

### Requirement: CI rendering
`--ci-render gitlab` SHALL produce a GitLab child pipeline and `--ci-render github` a GitHub Actions matrix definition, each running `faire run --task <id>` per task. Each dataset template SHALL ship a fixed CI configuration that only calls `faire plan --ci-render` and executes its output.

#### Scenario: Render
- **WHEN** two independent tasks and one ordered after the first are due
- **THEN** the rendered pipeline runs the first two in parallel and the third after the first, then status, and no checks

#### Scenario: Nothing due
- **WHEN** no task is due on a session branch
- **THEN** the rendered pipeline runs the checks

### Requirement: Run
`faire run --task <id>` SHALL re-check that the task is due, retrieve only its inputs, execute it with `datalad containers-run` with declared inputs and outputs, commit (an empty commit with the rule and sample trailers when the run changed nothing), merge the branch's remote head, and push with retries; it SHALL push content to the dataset's `collection` remotes. A task whose inputs are absent SHALL exit with status zero and no commit. `faire run --all` SHALL run all due tasks in order in one process. Behaviour SHALL be the same in and out of CI.

#### Scenario: Concurrent pushes
- **WHEN** two tasks on one branch push at the same time
- **THEN** the second merges the first's commit and its push succeeds

#### Scenario: Nothing to change
- **WHEN** a task's command leaves the dataset as it was
- **THEN** its run is recorded and the task is not due again

#### Scenario: No longer due
- **WHEN** a task is run after another job already ran it
- **THEN** it exits with status zero and no commit

### Requirement: Outputs held by collection storage
After pushing content to the `collection` remotes, `faire run` SHALL fail without pushing history when an annexed output is in none of them, naming the outputs.

#### Scenario: Output not wanted by collection storage
- **WHEN** a task writes `sub-01/ses-a/report.html` as annexed content and the `collection` distribution's `wanted` is `include=*.nii.gz`
- **THEN** the run fails naming the file, and the branch on the platform is unchanged

### Requirement: Loop guard
`faire plan` SHALL refuse when a task ran twice on the branch without its inputs changing, naming the rules involved.

#### Scenario: Loop
- **WHEN** two in-place rules without `faire-after` keep rewriting each other's input
- **THEN** plan fails naming both

### Requirement: Waves
Task pushes SHALL NOT start pipelines. `faire status`, ending a wave, SHALL start the next pipeline on the branch when its head moved during the pipeline, through its own push or the platform.

#### Scenario: Next wave
- **WHEN** `heudiconv` committed converted files in a pipeline
- **THEN** a new pipeline plans the rules now finding their inputs

### Requirement: Re-executable results
Every committed result SHALL carry a DataLad run record sufficient for `datalad rerun` in a fresh clone.

#### Scenario: Rerun
- **WHEN** a result commit is rerun in a fresh clone
- **THEN** the same outputs are produced from the recorded inputs and container

### Requirement: Job timeout
A rule or check entry MAY carry `faire-timeout`, a duration in hours, minutes or both (`14h`, `90m`, `1h30m`). The CI job of that entry SHALL get that timeout in the rendered pipeline. An entry without it SHALL leave the job on the platform's default. A value that is not a duration SHALL make the plan fail, naming the entry.

#### Scenario: Long rule
- **WHEN** a due rule has `faire-timeout = 14h` and a pipeline is rendered for GitLab and for GitHub
- **THEN** its job has a timeout of 14 hours in both, and the jobs of rules without the key have none

#### Scenario: Invalid value
- **WHEN** an entry has `faire-timeout = soon`
- **THEN** `faire plan` fails, naming the entry and the value

### Requirement: Runners of faire's own jobs
A rendered pipeline SHALL tag `sync`, `release`, tag and `verify` jobs with `FAIRE_DATA_RUNNER`, and the `update`, `status`, completeness check, merge, use-as-pilot, mark-missing and empty-pipeline jobs with `FAIRE_GIT_RUNNER`. When the variable is unset or empty, the job SHALL have no tag. Jobs of rules, checks and proposals SHALL take their entry's `faire-runner` only.

#### Scenario: Variables set
- **WHEN** both variables are set and the superdataset's `dev` and a settled session branch are planned
- **THEN** the sync job carries the data runner's tag and the merge job the git runner's tag

#### Scenario: Variables empty
- **WHEN** a variable is unset or set to an empty value
- **THEN** the jobs it covers are rendered without a tag

#### Scenario: Entry without a runner
- **WHEN** a due rule names no `faire-runner` and `FAIRE_GIT_RUNNER` is set
- **THEN** its job has no tag
