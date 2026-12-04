# Proposal

## Why

Some checks need configuration learned from pilot data. Protocol compliance with forbids is the motivating case: `forbids init` on accepted pilot sessions writes the expected files and sidecar values per scanner, and `forbids validate` then holds every session to them. faire runs nothing on `pilot`, has no way to propose a change to `base` from data, and plans every check of a template, so a check whose configuration does not exist yet blocks every session.

## What Changes

- A check MAY declare `faire-config` paths: it is planned only when they exist on the branch. A check with `faire-input` patterns is planned on a session only when one of them matches. Checks not planned are reported with the reason.
- A proposal entry (`faire-propose = <paths>`) runs on each push to `pilot`. Its output goes to a generated branch `gen/<entry>`, which is merged into `propose/<entry>` with a draft pull request on `base`. Manual edits on `base` or on the proposal branch survive later runs; conflicting ones fail the job and are resolved in the pull request.
- A session under review MAY be merged into `pilot` without being closed ("use as pilot", a manual job), once its blocking checks other than config-dependent ones pass, so a regular session can provide the configuration for a scanner without a pilot session.
- Checks whose `faire-config` a proposal entry writes are advisory on `convert-pilot/*` sessions.
- `faire plan` on `pilot` plans the proposal jobs (today it plans nothing there; the spec's `accepted` distributions and triggers on `pilot` are dropped, as pilots do not cascade).

## Capabilities

### New Capabilities

### Modified Capabilities
- `processing-rules`: check applicability (`faire-config`, inputs), proposal entries, plan on `pilot`.
- `dataset-lifecycle`: configuration proposals from `pilot`, use as pilot.

## Impact

`rules.py` (new keys), `tasks.py` (applicability in `pipeline` and `run_checks`, `pilot` pipeline, use-as-pilot job in both renderers), `lifecycle.py` (proposal run and branches, merge into `pilot` keeping the session), `cli.py` (`faire propose`, `faire merge --pilot`), `project.py` (protection of `gen/*` and `propose/*`), docs. faire-bids: the forbids check and proposal entry are a later, separate change. Datasets without the new keys are unchanged, apart from checks with `faire-input` no longer planned on sessions lacking their inputs.
