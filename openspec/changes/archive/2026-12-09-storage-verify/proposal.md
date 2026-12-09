# Proposal

## Why

Nothing checks that a distribution's storage still holds what it should. `faire sync` copies
and moves on, and `publish` trusts git-annex's location log; content deleted from a bucket or
lost in a RIA store goes unnoticed until someone fails to get it.

## What Changes

- New `faire verify` command: for each distribution of the dataset, lists the annexed files on
  the given refs that the remote wants but is not recorded as holding, then asks the remote
  whether it actually holds each recorded key (`git annex fsck --fast --from`, no download).
  Prints one summary line per distribution, writes a JSON report, exits non-zero on any gap.
- It only reports: no copy is sent, none dropped. A key found missing is corrected in the
  location log, pushed to the platform, so the next `faire sync` sends it again.
- `--fast` skips asking the remotes and checks the location log only, for large datasets.
- When the dataset sets `numcopies` (by hand, faire never sets it), verify also reports files
  with fewer copies than required.
- A pipeline started with `FAIRE_VERIFY` set (a GitLab schedule, or by hand) renders a single
  `verify` job instead of the branch's usual jobs.

Repair (re-copying missing content from another copy) is left for a later change; see
design.md, Future steps.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-distribution`: adds storage verification and its CI job.

## Impact

- `src/faire/distribution.py` (verification), `src/faire/cli.py` (`verify` command),
  `src/faire/tasks.py` and `faire plan` (the verify pipeline).
- Docs: `docs/profile.md` or `docs/lifecycle.md` (how to schedule it on GitLab).
- No new dependency; the remote's credentials must be available to the job, as for sync.
