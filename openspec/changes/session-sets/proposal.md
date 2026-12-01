# Proposal

## Why

`completeness` expects every stream in every session. A session recorded on one modality, such as an EEG session apart from the MRI session, or a behavioral-only session, always has the other streams pending, so it can only be merged after a manual `faire mark` per stream.

## What Changes

- The ma-DMP declares the valid sets of streams of a session (`faire.session_sets`), for example MRI with physio and behavior, EEG with physio and behavior, EEG and MRI together, behavior alone.
- A session is complete when its streams equal one of the sets and none is pending. Its streams are those indexed for the sample, plus those a reviewer declared `partial` or `missing`.
- Session names stay free: nothing is read from the label, and which stream opens a session is unchanged.

## Capabilities

### New Capabilities

### Modified Capabilities
- `madmp-profile`: the sets of a plan.
- `dataset-lifecycle`: the completeness check, the reviewer waiver and the status columns.

## Impact

`lifecycle.py` (`compute`, `completeness`, `mark`), the validator, `docs/profile.md` and `docs/lifecycle.md`, the example `madmp.json`, and `study_dmp` of the faire-bids tests (sets restricted to the streams under test). Plans without `session_sets` behave as today: one set of every stream.
