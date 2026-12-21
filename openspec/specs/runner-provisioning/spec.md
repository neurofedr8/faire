# runner-provisioning Specification

## Purpose

Sets up the CI runners of a study on a host: their deployment files from a template collection and their registration on the platform.

## Requirements

### Requirement: Runner job timeout
An entry of `runners.yml` MAY set `maximum_timeout` in seconds. The command SHALL create the runner with that maximum job timeout, and without the key leave the platform's default.

#### Scenario: Long jobs allowed
- **WHEN** a listed runner has `maximum_timeout: 86400`
- **THEN** the runner created in the group has a maximum job timeout of 24 hours

### Requirement: Rendering a host's runners
`faire runners <repository> <directory>` SHALL render the `runners` template of the repository into the directory, keep the answers there and re-use them on a later run. The template lists its runners in `runners.yml` (description, tags, protected, run untagged). Rendered files SHALL be overwritten by a later run.

#### Scenario: Selected roles
- **WHEN** a user selects one role of the template
- **THEN** the directory holds deployment files and a `runners.yml` for that role only

### Requirement: Runner creation
For each listed runner without a recorded token, the command SHALL create a runner of the group with the listed tags and settings, and record its token in the directory.

#### Scenario: First run
- **WHEN** the command runs with a group Owner's token
- **THEN** the group holds the listed runners and the runner configuration holds their tokens

#### Scenario: Not allowed
- **WHEN** the platform refuses to create a runner
- **THEN** the command fails, naming the required role and token scope

### Requirement: Repeated runs
A later run SHALL re-use recorded tokens and create no runner for them. When the group already has a runner of a listed description and no token is recorded, the command SHALL fail unless asked to reset that runner's token.

#### Scenario: Second run
- **WHEN** the command runs twice in one directory
- **THEN** the second run creates no runner and keeps the same tokens

#### Scenario: Lost directory
- **WHEN** the command runs in an empty directory and the runner exists
- **THEN** it fails, and with `--reset-token` it records a new token for that runner

### Requirement: Given tokens
When `FAIRE_RUNNER_TOKEN_<NAME>` is set for a listed runner, the command SHALL use it and SHALL NOT call the platform for that runner.

#### Scenario: Runner made by hand
- **WHEN** every listed runner has its variable set and no platform token is available
- **THEN** the command writes the runner configuration

### Requirement: Secrets
Template files MAY refer to environment variables of the command; it SHALL fill them in and fail on an unset one. Files holding a token or such a value SHALL be readable by their owner only, and neither SHALL be printed or recorded in the answers.

#### Scenario: Unset variable
- **WHEN** a rendered file refers to a variable that is not set
- **THEN** the command fails, naming it, and creates no runner

### Requirement: Dry run
With `--dry-run`, the command SHALL report the runners it would create or reset and SHALL change nothing.

#### Scenario: Preview
- **WHEN** a first run uses `--dry-run`
- **THEN** it lists the runners, and neither the group nor the directory changes
