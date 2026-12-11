# Proposal

## Why

faire's own CI jobs run untagged, so a site cannot keep them off the runners that hold data. `faire-bids` asks for one runner tag per dataset, which does not say which jobs need storage or sensitive data.

## What Changes

- Two optional CI variables tag faire's own jobs: `FAIRE_GIT_RUNNER` (no annexed content) and `FAIRE_DATA_RUNNER` (moves or checks it). Unset or empty leaves them untagged, as today.
- **BREAKING** (`faire-bids`): the `runner` question is removed. Entries name fixed tags: `sensitive-runner`, `preproc-runner`, `git-only-runner`. `qc-runner` goes away. A plan that still gives `runner` must drop it.
- `faire-bids` CI configuration sets the two variables to `git-only-runner` and `faire-runner`, and tags `faire-plan`. Group variables override them.
- Docs: the four runners, where they run and what they reach, one runner holding several tags, and storage secrets kept on the runners instead of in GitLab variables.

Non-goals: isolating CI variables per runner (GitLab cannot), hiding `FAIRE_GITLAB_TOKEN` from runners, per-study tag questions.

## Capabilities

### New Capabilities

### Modified Capabilities
- `processing-rules`: runner tags of faire's own CI jobs.

## Impact

`tasks.py`, `cli.py`, `docs/gitlab.md`. `faire-bids` (separate repository): `copier.yml`, entry configs, `shared/gitlab-ci.yml`, DMP template, example plans, READMEs, `docs/setup.md`. No new dependency.
