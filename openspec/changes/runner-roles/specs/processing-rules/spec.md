# Spec Delta

## ADDED Requirements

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
