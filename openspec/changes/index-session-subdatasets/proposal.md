# Proposal

## Why

Tools such as heudiconv take a session's DICOMs as one input, and `faire index` copies a session as loose files into the stream instance, where a rule's `{inputs}` can only expand to files. A stream instance holding thousands of sessions also grows one history for all of them. A session of its own dataset is a single input, with its own history and storage.

## What Changes

- A stream may opt in (`faire.sample_subdatasets` in the ma-DMP). Its `faire index` then creates one subdataset per sample (a session), saves the item's files in it, and registers it in the stream instance at the heuristic's place.
- The session subdataset gets its own repository on the platform (next to the instance's) and, when the stream's collection distribution is a RIA store, a sibling in the same store.
- Rule inputs end at the session folder (`sourcedata/dicoms/*/sub-{subject}/ses-{session}`), which is the subdataset root, so `{inputs}` is one path. Tasks look through the instance into its session subdatasets.

## Capabilities

### New Capabilities

### Modified Capabilities
- `madmp-profile`: the opt-in on a stream.
- `data-indexing`: session subdatasets, their publication.
- `processing-rules`: inputs and fingerprints through two levels of subdatasets.

## Impact

`indexing.py` (create, save, publish), `state.py` (`present`, `fingerprint`, `ensure_subdatasets` recursion), platform repository creation at index time, `docs/profile.md`. faire-bids: the `dicom-stream` opts in, the heudiconv rule input as above. Existing streams are unchanged.
