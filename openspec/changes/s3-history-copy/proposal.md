# Proposal

## Why

A `collection` or `accepted` distribution at an S3 location holds annexed content only, so when the platform is down the history is gone, although RIA stores already keep a git copy for that case.

## What Changes

- `faire sync` also pushes the refs and the git-annex branch of such a distribution to a git-only copy in the same bucket, through `datalad-annex`, under `<fileprefix>git/`.
- The platform remains the source of truth; a failed copy only warns, as for RIA.

Non-goals: S3 as a collaboration remote, incremental pushes, a copy for `release` distributions (they already hold history), a copy on Hugging Face or plain remotes.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-distribution`: S3 distributions keep a history copy.

## Impact

`remotes.py` (`history_mirror` also accepts S3), `distribution.py` (unchanged flow), `docs`. No new dependency. Each sync re-uploads the whole history bundle, so the cost grows with the history size; S3 credentials are needed for it as for any S3 transfer.
