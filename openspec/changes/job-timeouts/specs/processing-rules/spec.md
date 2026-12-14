# Spec Delta

## ADDED Requirements

### Requirement: Job timeout
A rule or check entry MAY carry `faire-timeout`, a duration in hours, minutes or both (`14h`, `90m`, `1h30m`). The CI job of that entry SHALL get that timeout in the rendered pipeline. An entry without it SHALL leave the job on the platform's default. A value that is not a duration SHALL make the plan fail, naming the entry.

#### Scenario: Long rule
- **WHEN** a due rule has `faire-timeout = 14h` and a pipeline is rendered for GitLab and for GitHub
- **THEN** its job has a timeout of 14 hours in both, and the jobs of rules without the key have none

#### Scenario: Invalid value
- **WHEN** an entry has `faire-timeout = soon`
- **THEN** `faire plan` fails, naming the entry and the value
