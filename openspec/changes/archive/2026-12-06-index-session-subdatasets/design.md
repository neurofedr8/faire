# Design

## Context

`Indexer._commit` copies an item into `<instance>/<place>` and saves it; `_publish` pushes content to the instance's `collection` remotes (`data="auto-if-wanted"`), then history to `origin`. `state.inside()` lets a rule pattern reach one level of subdataset (the instance in the superdataset). `Project._inventory` clones every platform repository of the group that the plan does not expect. Prior art for archives: q02's `dataladify_dicom_dataset.py` (tar, `dl+archive:` URLs, `setpresentkey` in `archivist`).

## Goals / Non-Goals

**Goals:** a sample is a dataset (one input path, own history, own storage); a sample is one stored object.

**Non-Goals:** migrating already indexed samples; subdatasets for anything but samples; several samples per subdataset; collection remotes other than RIA, S3 and plain; rebuilding an archive.

## Decisions

- **Settings in the instance, flags at run time.** `faire.index.subdatasets` and `faire.index.archive` in the committed `.datalad/config` (from the stream's template) give the defaults; `--[no-]subdataset` and `--[no-]archive` override them. Not in the ma-DMP: they change how a stream instance stores files, not what the plan produces.
- **Subdataset flag must match the place.** A place already holding files cannot become a subdataset, nor the reverse: indexing fails before any change.
- **One subdataset per sample, at the heuristic's place.** Its items go in it; the instance's commit registering it carries the item trailers (entities, heuristic revision, pilot).
- **Platform repository `<instance repository>-samples/<sample label>`**, a subgroup next to the instance, created by index with the platform adapter (token from the environment). It is the subdataset's `origin` and `.gitmodules` URL. `_inventory` skips `*-samples` subgroups, so `faire init` does not clone samples.
- **Or the RIA collection store.** When the instance's origin is not on the platform (a local or test study), the subdataset's history goes with its content to the first RIA collection remote (git and annex, by dataset id), and `.gitmodules` records `ria+<store>#<id>`, which DataLad installs. With neither, indexing fails before any change. Its store alias `<instance>-samples.<label>` (flat: DataLad links `alias/<name>` one level deep) finds the dataset of an interrupted run, as the platform repository does; its history is pushed before its content for that.
- **Own location in each collection remote**, so sample repositories never share an annex UUID: RIA by dataset id (as today); S3 `fileprefix=<instance>-samples/<label>/` in the same bucket; plain `<url>/<instance>-samples/<label>` (not nested in the instance's own location, like the platform subgroup). Other kinds fail before any change.
- **One archive per sample.** A plain tar of the sample's annexed files, members sorted, owner, mode and mtime normalised (fixed epoch, so the same files give the same key and no acquisition date leaks). It is `archives/<label>.tar` in the sample subdataset, or in the instance without subdatasets. Each member key gets `dl+archive:<tar key>#path=<path>&size=<size>` and is marked present in the `archivist` remote (created once, `autoenable=true`, in group `faire-archive`). Indexing more files into an archived sample fails, naming `--no-archive`.
- **Enforced preferred content.** faire sets each remote's `wanted` to `(<ma-DMP wanted>) and not copies=faire-archive:1`; `remotes.status` compares against that. Archived members are never pushed or synced as separate files, at any stage.
- **Publication order:** subdataset content, its history to its `origin`, then the instance's commit. A pushed pointer never references unpublished history. On failure, local commits and `archivist` records are reset.
- **Rules:** inputs may end at the sample folder. `present`, `fingerprint` and `ensure_subdatasets` recurse to any depth; fingerprints stay "blob ids at recorded commits", unaffected by archives (member keys are unchanged).

## Risks / Trade-offs

- [Indexing needs platform access, which it did not] → only with subdatasets, and not with a RIA collection store; fails before any change when neither is available.
- [Many repositories on the platform] → in a subgroup per instance, skipped by the inventory.
- [Reading one member fetches the whole tar into the local annex: twice the sample's size on disk] → fine for whole-sample consumers (heudiconv); leave archives off otherwise.
- [`git-annex-remote-archivist` must be on the PATH of CI images] → documented with `FAIRE_IMAGE`.
- [Subdataset installs in CI cost one clone per sample] → tasks need one sample; `datalad get -n` of that subdataset only.
