# Proposal

## Why

CI jobs push their outputs' content only to `collection` remotes, and their history to the platform, which holds no annexed content. Without a `collection` distribution, or with a `wanted` that does not select an output, the platform gets a commit whose content existed only in the job's discarded clone. Nothing reports it. A storage also cannot serve several stages: the workaround of two distributions at one location gives two remotes over one copy, which git-annex counts twice, and S3 refuses it outright.

## What Changes

- Validation requires a `collection` distribution for every stream and every dataset with sources, the datasets CI writes to. **BREAKING** for ma-DMPs without one.
- `faire run` fails before pushing history when an annexed output is in no `collection` remote.
- A distribution's `stage` may list several stages. It gives one remote with one `wanted`, fulfilled at each listed stage. `release` cannot be combined with another stage, since only release remotes hold history.
- Validation refuses two distributions of one dataset at the same location: the same `access_url`, or the same S3 host, bucket and `fileprefix`.

## Capabilities

### New Capabilities

### Modified Capabilities
- `madmp-profile`: stage lists, required collection storage, one distribution per location within a dataset.
- `processing-rules`: `faire run` refuses to push outputs that no collection remote holds.
- `data-distribution`: sync fulfils a distribution at each of its stages.

## Impact

Profile schema and `validate.py`, `plan.py` (`Distribution.stage` becomes a tuple), `remotes.specs` naming, `distribution.py`, `project.py` and `release.py` stage filters, `tasks.publish`, `docs/profile.md`. Test plans without a `collection` distribution for such datasets need one.
