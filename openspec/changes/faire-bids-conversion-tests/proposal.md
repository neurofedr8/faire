# Proposal

## Why

The faire-bids templates call real conversion tools (heudiconv, phys2bids, MNE-BIDS, a behavioral script) with command lines, input patterns and output globs that nothing exercises before a study uses them. A wrong flag or glob is only found on real data in a study's CI.

## What Changes

- A pytest suite in the faire-bids repository that initialises a study from a rewritten copy of the example `madmp.json`, indexes small sample data into each stream, runs the `bids` rules in the order faire plans them, and requires the collection checks (completeness, bids-validator) to pass.
- Conversion runs with the production rules unchanged: the real images, heuristics and scripts of the `bids-containers` collection. The sample data is shaped for them.
- First scope: the dicoms, physio, ephys and beh streams, one subject and session. Eye-tracking, MRS and the derivatives are left out (their answers empty / datasets dropped in the test ma-DMP).
- A CI job of faire-bids running the suite on an Apptainer runner.

## Capabilities

### New Capabilities

### Modified Capabilities
- `dataset-templates`: the BIDS template collection is tested end to end, from index to a valid raw BIDS session.

## Impact

- faire-bids repository: `tests/`, sample data, CI configuration; template fixes the test finds.
- `bids-containers` repository: real images at the paths the `bids` template uses, and production heuristics and scripts that fit faire's rule contract (one session per call, outputs only in the rule's output patterns, no commits of their own).
- No change to the faire package.
