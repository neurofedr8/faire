# Spec Delta

## ADDED Requirements

### Requirement: Runner job timeout
An entry of `runners.yml` MAY set `maximum_timeout` in seconds. The command SHALL create the runner with that maximum job timeout, and without the key leave the platform's default.

#### Scenario: Long jobs allowed
- **WHEN** a listed runner has `maximum_timeout: 86400`
- **THEN** the runner created in the group has a maximum job timeout of 24 hours
