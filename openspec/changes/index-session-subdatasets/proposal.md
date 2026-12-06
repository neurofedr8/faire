# Proposal

## Why

Tools such as heudiconv take a session's DICOMs as one input, and `faire index` copies a session as loose files into the stream instance, where a rule's `{inputs}` can only expand to files. A stream instance holding thousands of sessions also grows one history for all of them. A session of its own dataset is a single input, with its own history and storage.

Thousands of small files per session are also thousands of objects (inodes) in every storage remote. A session packed in one archive is one object, while its files stay addressable through datalad-next's `archivist` special remote.

## What Changes

- `faire index --[no-]subdataset`: one subdataset per sample (a session) at the heuristic's place, with its own platform repository and its own location in each collection remote.
- `faire index --[no-]archive`: one deterministic tar per sample; its files are registered as members of the tar (`archivist`), and only the tar is pushed.
- Defaults of both come from the instance's committed `.datalad/config` (`faire.index.subdatasets`, `faire.index.archive`), set by the stream's template.
- faire enforces the preferred content of a stream's remotes so archived files are never stored separately.
- Rule inputs may end at the session folder (`sourcedata/dicoms/*/sub-{subject}/ses-{session}`), so `{inputs}` is one path. Tasks look through the instance into its session subdatasets.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-indexing`: session subdatasets, sample archives, their publication.
- `processing-rules`: inputs and fingerprints through two levels of subdatasets.

## Impact

`indexing.py` (create, archive, save, publish), `cli.py`, `remotes.py` (per-session locations, enforced `wanted`), `project.py` (inventory skips session repositories), `state.py` (`present`, `fingerprint`, `ensure_subdatasets` recursion), `docs/lifecycle.md`. CI images need `git-annex-remote-archivist` (datalad-next, already a dependency). faire-bids: the `dicom-stream` template turns both on, the heudiconv rule input as above. Instances without the settings are unchanged.
