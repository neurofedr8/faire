# Proposal

## Why

Preprocessing rules can run 12 hours or more, but faire sets no job timeout, so GitLab applies the project default (60 minutes) and the jobs are killed.

## What Changes

- A rule or check entry can set `faire-timeout`; its CI job gets that timeout (GitLab `timeout`, GitHub `timeout-minutes`).
- `runners.yml` entries can set `maximum_timeout`, which `faire runners` gives to the runner it creates. GitLab caps a job's timeout at its runner's maximum, so a rule's timeout needs a runner that allows it.

Non-goals: a site-wide default timeout, a project-level timeout setting, warning when a rule asks for more than its runner allows.

## Capabilities

### New Capabilities

### Modified Capabilities
- `processing-rules`: `faire-timeout` on entries and its rendering in CI.
- `runner-provisioning`: `maximum_timeout` of a runner. This capability is introduced by the in-flight change `runner-provisioning`, which must be archived first.

## Impact

`rules.py`, `tasks.py` (both renderers), `docs/rules.md`, `docs/gitlab.md`; the platform adapter and `faire runners` of `runner-provisioning`. `faire-bids` (separate repository): `maximum_timeout` on its `preproc-runner`.
