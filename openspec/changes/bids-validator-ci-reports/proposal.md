# Proposal

## Why

A failed `bids-validator` or `completeness` check says why only in the job log. A reviewer should see the issues in the CI platform's own report views.

## What Changes

- A rule or check may name an issues file it writes, and its format. The first format is the BIDS-validator JSON output.
- After the job, `faire report` turns that file into a JUnit report (GitLab) and a step summary (GitHub).
- Rendered GitLab jobs of such entries declare the JUnit report.
- `faire-bids` validator entries write their JSON output and name it.
- The built-in `completeness` check publishes the same JUnit report: one test per stream of the session, so the merge request shows what is pending.

Non-goals: GitLab `codequality` (needs a baseline on `dev`, where no check runs), GitHub annotations (capped at 10 per step), a GitHub workflow template.

## Capabilities

### New Capabilities

### Modified Capabilities
- `job-reports`: issue files published as CI test reports and summaries.

## Impact

`rules.py`, `reports.py`, `tasks.py`, `lifecycle.py` (a structured `completeness()` result), `cli.py`, `docs/rules.md`. `faire-bids` (separate repository) validator entries and `.faire/` configs. No new dependency. With a JSON output file the validator's job log no longer lists the issues; `faire report` prints them grouped.
