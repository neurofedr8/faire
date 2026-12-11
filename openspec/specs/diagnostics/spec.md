# diagnostics Specification

## Purpose

Lets users and operators see what faire does and why, to troubleshoot a command run locally or in a CI job.

## Requirements

### Requirement: Selectable log level
The `faire` command SHALL set the log level of faire and DataLad from `-v` (info), `-vv` (debug) or `FAIRE_LOG_LEVEL` (a level name or number). A flag takes precedence over `FAIRE_LOG_LEVEL`, and `DATALAD_LOG_LEVEL`, when set, takes precedence over both for DataLad. faire processes started by the command SHALL use the same level.

#### Scenario: Level from the environment
- **WHEN** a command runs with `FAIRE_LOG_LEVEL=debug`
- **THEN** faire's debug messages and DataLad's git and git-annex commands are logged

#### Scenario: Explicit DataLad level
- **WHEN** a command runs with `-vv` and `DATALAD_LOG_LEVEL=warning`
- **THEN** faire logs at debug level and DataLad at warning level

#### Scenario: Merge driver
- **WHEN** a command run with `-vv` makes git call the faire merge driver
- **THEN** the driver logs at debug level

#### Scenario: Invalid level
- **WHEN** `FAIRE_LOG_LEVEL` is not a level name or number
- **THEN** the command fails with a usage error naming the value, before doing anything

#### Scenario: Nothing set
- **WHEN** neither a flag nor a variable is set
- **THEN** the output is the same as before this change

### Requirement: Logs apart from results
Log messages SHALL go to standard error, so that standard output holds only the command's result.

#### Scenario: Rendered pipeline
- **WHEN** `faire -vv plan --ci-render gitlab` runs
- **THEN** standard output is the same pipeline as without `-vv`

### Requirement: Causes of fallbacks are logged
When faire catches an error and continues with a fallback, it SHALL log at debug level what it was doing and the error.

#### Scenario: Discarded error
- **WHEN** looking up a container image in a collection fails and faire reports it as not registered
- **THEN** the debug log holds the underlying error

### Requirement: No tokens in logs
Log output SHALL NOT contain the value of a platform or storage token, at any level.

#### Scenario: Debug run with a token
- **WHEN** a command that authenticates with a token runs at level 8
- **THEN** the token's value appears nowhere in its output
