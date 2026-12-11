# Proposal

## Why

`heudiconv` writes real acquisition dates to `scans.tsv` and tags the file restricted, so derivative rules cannot get it (`restricted-content`). With dates shifted to be relative to the participant's first scan, the file can reach the open store.

## What Changes

- New tool in the container collection: it rewrites a session's `scans.tsv` so that the participant's first scan is on `1800-01-01`, later scans keep their intervals and every time of day is kept, then lifts the restriction from the new content.
- `faire-bids` runs it as an `anonymize` rule after `heudiconv`, on `sensitive-runner`.
- A session acquired before the first one anonymized gets dates before `1800-01-01`.

Non-goals: dates in other files (sidecars are checked in task 1.1), time-of-day shifting, correcting sessions already anonymized, DICOM headers.

## Capabilities

### New Capabilities

### Modified Capabilities

No faire requirement changes: the tool and the rule live in the container collection and `faire-bids`.

## Impact

Container collection (`src/anonymize/`, tests), `faire-bids` (rule, README, setup docs), and the `restricted-content` design risk about `scans.tsv`. Depends on `restricted-content` and on `runner-roles`.
