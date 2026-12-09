# Proposal

## Why

Every job that runs a container downloads its image from the collection's online sources, and some images are several GB. On a site that runs many jobs, a shared local store of the collections the study uses avoids these downloads without copying anything, while each dataset still records exactly which collection commit it used. The same applies to other DataLad datasets a rule reads, such as TemplateFlow.

## What Changes

- A runner can have a local collection cache: a RIA store on the runner host, given by `FAIRE_COLLECTION_CACHE`. Regular runners mount it read-only.
- When a job needs a collection that isn't installed yet (for a container image or for a rule's inputs), faire clones it from the cache at its pinned commit and links its annex objects to the store, so nothing is downloaded or copied. If the cache lacks the commit or a needed file, faire warns and uses the online sources as it does today.
- A `cache` job on the superdataset's `dev` pipeline fills the store. It runs on a dedicated runner (`FAIRE_CACHE_RUNNER`) that mounts the store read-write. It renders each dataset's template at the version pinned in the ma-DMP, mirrors the history of each collection into the store, and adds the files the template's entries use: images, and inputs that lie inside a collection. The store only grows and can serve several studies.
- When init changes the ma-DMP in the superdataset, that push starts a pipeline, so the cache gets updated.

Non-goals: removing content from the store, putting the cache in the ma-DMP, and caching study data.

## Capabilities

### New Capabilities
- `collection-cache`: reading collections from a local RIA store, filling that store from the ma-DMP, and the superdataset job that does it.

### Modified Capabilities

## Impact

`containers.py` (installing collections through the cache), `tasks.py` (inputs inside collections, the superdataset's `dev` pipeline), a new `faire cache` command, init's push of the ma-DMP to the superdataset, `docs/gitlab.md` (runner volumes, variables, `limit = 1` on the cache runner). No new dependency.
