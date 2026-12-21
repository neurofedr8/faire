# Proposal

## Why

A preview session's reports (e.g. MRIQC) are linked on the preview dataset's own draft pull request, which the reviewers of the source session never see. They review the source session's pull request and have no link to the preview's results.

## What Changes

- When a job of a preview session reports, `faire report` also records the line on the open pull request of the source session it follows, in the source's repository. Nothing is passed through CI variables: the source session is the branch of the same name whose head the preview points at.
- A source session that cannot be found or reached leaves the report on the preview's pull request only.

Non-goals: removing the lines when the preview or source session ends, linking from non-preview datasets, a new setting.

## Capabilities

### New Capabilities

### Modified Capabilities
- `job-reports`: report links of a preview session are also recorded on its source session's pull request.

## Impact

`reports.py`, `cli.py` (`report`), the platform adapter only through existing calls. `docs/lifecycle.md` (preview sessions). Needs `FAIRE_GITLAB_TOKEN` to reach the source repository, which a group token already does.
