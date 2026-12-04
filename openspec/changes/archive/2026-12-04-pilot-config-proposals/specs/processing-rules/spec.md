# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Plan
`faire plan` SHALL decide from the branch: on `base`, the `update` task; on `dev`, `accepted` distributions and triggers of downstream datasets' `base`; on `pilot`, `faire propose` when the dataset has proposal entries; on a session branch, the due tasks (id, rule, sample, order constraints, runner) followed by `faire status`, or, when no task is due, the applicable checks, a manual waiver job per pending stream, and on a `convert/*` branch of a dataset with proposal entries a manual use-as-pilot job; on the superdataset's `rel/*` and `main`, the release steps. On a `convert-pilot/*` branch, checks whose `faire-config` a proposal entry writes SHALL be advisory.

#### Scenario: Branch decides
- **WHEN** plan runs on `base`
- **THEN** it plans only `update`

#### Scenario: Pilot push
- **WHEN** plan runs on `pilot` of a dataset with the proposal entry `forbids-init`
- **THEN** it plans only `faire propose`

#### Scenario: Pilot session
- **WHEN** plan runs on a settled `convert-pilot/*` branch and `.forbids` exists
- **THEN** the `forbids` check is planned as advisory
