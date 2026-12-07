# Proposal

## Why

Quality control such as MRIQC is a derivative of raw BIDS, but its results matter most while a session is under review: a reviewer approving a conversion wants the QC report of that session. Today a derivative only sees a session after it is merged into its source's `dev`, so QC arrives after the decision it should inform.

## What Changes

- A derived dataset may opt in to preview (`faire.preview: true` in the ma-DMP).
- A session branch of a source that settled (no task due, checks running) starts `update` of its preview datasets.
- `update` of a preview dataset opens `convert/<sample>` for each open session of its sources, and points the source on that branch at the source's session head. Once the source session is merged, the pointer follows the source's `dev`; if it is closed unmerged, the preview session is closed too.
- A preview session cannot be merged while a source pointer is not on that source's `dev`. When the source session merged unchanged, the preview results stay valid (the inputs' fingerprint is the same) and the preview session merges without re-running.

## Capabilities

### New Capabilities

### Modified Capabilities
- `madmp-profile`: the `preview` option.
- `dataset-lifecycle`: preview sessions, their trigger, pointers, closing and merge gate.

## Impact

`validate.py` and the profile schema, `lifecycle.py` (`update`, session opening and closing, merge gate in completeness), `branches.py` (pointing at a branch of the source's origin), `tasks.py` and `cli.py` (triggers from a settled session), `docs/lifecycle.md`, `docs/profile.md`. faire-bids: an `mriqc` template is a later, separate change. Datasets without the option are unchanged.
