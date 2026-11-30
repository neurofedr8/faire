# Design

## Context

`Indexer._commit` copies an item into `<instance>/<place>` and saves it; `_publish` pushes content to the instance's `collection` remotes, then history to `origin`. `state.inside()` lets a rule pattern reach one level of subdataset (the instance in the superdataset).

## Goals / Non-Goals

**Goals:** a session is a dataset: one input path for a rule, own history, own storage.

**Non-Goals:** changing streams that do not opt in; migrating already indexed sessions; subdatasets for anything but samples; several sessions per subdataset.

## Decisions

- **Opt-in in the ma-DMP**, `faire.sample_subdatasets: true` on a stream. Indexing reads it from the instance's `.faire/dmp.json` copy, like the rest of its plan.
- **One subdataset per sample, at the heuristic's place.** The sample's items (one per `faire index` call and directory item) go in the same subdataset; indexing the same sample again adds to it. The instance's commit that registers it carries the existing trailers (entities, heuristic revision, pilot).
- **Platform repository `<instance repository>.<sample label>`** (e.g. `a_TrioTim35390.subject-01_session-01` next to the instance), created by index with the platform client already used by `faire init` and CI pushes (token from the environment). It becomes the subdataset's `origin`, and `.gitmodules` URL in the instance.
- **RIA:** when the stream's `collection` distribution is a RIA store, the subdataset gets a sibling in that same store (storage part, as for the instance), found by `content_target()`. Other distribution kinds are not supported for now: indexing fails before any change.
- **Publication order:** content of the subdataset to its collection remote, then its history to its `origin`, then the instance's commit. A pushed pointer never references unpublished history.
- **Rules:** inputs end at the session folder. `present`, `fingerprint` and `ensure_subdatasets` recurse so a pattern reaches any depth of subdatasets; fingerprints stay "blob ids at recorded commits", so a session pointer changes only for its own sample.

## Risks / Trade-offs

- [Indexing needs platform access, which it did not] → required only for opted-in streams; fails before any change when absent.
- [Many repositories on the platform] → what the opt-in is for; the stream chooses.
- [Subdataset installs in CI cost one clone per session] → tasks need one session; `datalad get -n` of that subdataset only.
