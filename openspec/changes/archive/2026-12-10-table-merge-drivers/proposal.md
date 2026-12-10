# Proposal

## Why

Sessions convert on separate branches and write the same tables and sidecars. `merge=union` silently produces duplicate keys, repeated header lines and old and new versions of a row, and JSON files conflict. faire now makes the session merges itself, so it can merge these files by structure.

## What Changes

- faire ships two git merge drivers: TSV (three-way, by primary key) and JSON (three-way, by object key).
- Datasets opt files in with `.gitattributes`: `merge=faire-tsv`, `merge=faire-json`, optionally `faire-key=<columns>` and `faire-conflict=keep` (the first merged value stays).
- **BREAKING** shipped templates replace `*.tsv merge=union` with the drivers, so real disagreements now stop the merge.
- faire-bids keeps `participants.tsv` values from the first merged session and records age per session in `sessions.tsv`. Its `./participants.tsv` rule, which matches nothing, is removed.

## Capabilities

### New Capabilities
- `data-merging`: how faire merges tables and JSON files changed on two branches.

### Modified Capabilities
- `dataset-templates`: shipped templates declare the merge drivers.

## Impact

New merge module and `faire merge-driver` command; the merges in `lifecycle.py` and `tasks.py`; `Dockerfile` (system git config); template `.gitattributes`; faire-bids heudiconv conversion script; docs. No new dependency.
