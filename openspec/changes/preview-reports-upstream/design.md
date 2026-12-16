# Design

## Context

`faire report` runs in each task and check job and records one line in the faire comment of the pull request whose source is the current branch. A preview session `convert/<sample>` follows the source session of the same name: `update` points the preview's `sourcedata/` pointers at that session's head while it is open (`source_sessions`, `_wanted`).

## Decisions

- **Derive the source session, do not pass it.** A trigger can carry CI variables, but they reach only the `base` pipeline it starts. The session pipelines are started by `update`'s pushes and never see them, and one trigger serves several sessions.
- **Match on name and head:** the source's open pull request whose source branch equals the preview's branch and whose head equals the preview's pointer, so a re-created branch of the same name is not mistaken for it.
- **Source repository path** from the plan, as downstream triggers compute theirs (`downstream_paths`, the other way round).
- **One comment, entry named by dataset** (e.g. `preview fmriprep: mriqc`), recorded with the existing `record`, so concurrent writers keep each other's lines.
- **Best effort:** any failure to find or reach the source is logged and the report stays on the preview's pull request.

## Risks

- [Lines stay on the source's pull request after the preview session ends] → accepted; the latest run is still the one linked.
- [The token lacks access to the source repository] → falls back as above; documented with the group token it already needs.
