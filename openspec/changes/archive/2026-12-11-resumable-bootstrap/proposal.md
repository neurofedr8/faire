# Proposal

## Why

An interrupted or mistaken `faire bootstrap` loses every answer, and changing one means retyping them all. In faire-bids, a public release takes six questions where one URL would do.

## What Changes

- Bootstrap saves the answers next to the plan, also after Ctrl-C or a failure, and a later run pre-fills the questions with them.
- faire-bids: `release`, `hf_organisation`, `hf_prefix`, `s3_host`, `s3_bucket` and `s3_prefix` are replaced by one `release_url` with a `{dataset_id}` placeholder. **BREAKING** for answer files using the old names, and the study dataset moves from the root of the location to `{dataset_id}` = `study`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dmp-bootstrap`: the answers are kept and reused; an interrupted run writes them.

## Impact

- faire: `src/faire/templates.py`, `src/faire/cli.py`, `tests/test_bootstrap.py`, `docs/profile.md`.
- faire-bids: `copier.yml`, `dmp/dmp.json.jinja`, `tests/test_dmp.py`, docs.
