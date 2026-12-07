# Proposal

## Why

Reviewers of a session judge it from tool reports (conversion, defacing, check results), but a task job only commits and pushes: its reports reach no one without cloning the dataset and getting annexed content.

## What Changes

- Container entries (rules and checks) MAY declare `faire-artifact` patterns (with sample entities), `faire-artifact-when` (`on_success`, `on_failure` or `always`) and `faire-report` patterns, a subset of the artifacts.
- Rendered CI jobs collect the matched files as job artifacts, accessible to project developers only; annexed files are collected with their content.
- Each job records links to its reports in one faire comment on the session's pull request, one line per rule or check, replaced by its latest run.

## Capabilities

### New Capabilities
- `job-reports`: job artifacts and report links declared by container entries.

### Modified Capabilities

## Impact

`rules.py` (keys), `tasks.py` (rendering, run and test steps), platform adapter (artifact URL, find and edit own comment; GitLab and fake), `docs/rules.md`, `docs/gitlab.md`. Templates opt in per entry; entries without the keys are unchanged. GitHub rendering is out of scope.
