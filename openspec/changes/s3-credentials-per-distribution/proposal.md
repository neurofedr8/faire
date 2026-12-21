# Proposal

## Why

Faire reads one S3 credential pair (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) for every bucket, so a dataset distributed to a sensitive and a non-sensitive bucket with different credentials cannot be synced in one run. Writing credentials into the clone (`.git/annex/creds`) would break the rule that none are stored in a dataset.

## What Changes

- An S3 distribution reads its credentials from `<TITLE>_ACCESS_KEY_ID` and `<TITLE>_SECRET_ACCESS_KEY`, `<TITLE>` being its title in upper case with each run of other characters replaced by `_`. When they are absent it falls back to `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, so existing setups are unchanged.
- The pair is exposed to git-annex only during that remote's transfers, in-process; nothing is written to disk.
- `faire validate` rejects S3 distributions whose derived names collide, or equal the default pair (a title `aws`).
- A sync or verify that finds neither pair names the title-derived variable.

Non-goals: a field in the ma-DMP for the variable names, credentials stored in a dataset or remote, other stores (Hugging Face keeps `HF_TOKEN`), secret managers.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-distribution`: credentials per S3 distribution.

## Impact

`remotes.py` (`CREDENTIALS`, a scoped credential environment next to the existing one), `distribution.py` (`missing_credentials`, `sync`, `verify`), `validate.py` (`_s3`), `docs/profile.md`, `docs/gitlab.md`. No new dependency. The change `s3-history-copy`, if applied, uses the same pair for its history remote.
