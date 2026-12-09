# Tasks

## 1. Reading from the cache

- [ ] 1.1 Install a collection from `FAIRE_COLLECTION_CACHE` by dataset id at the recorded commit, with `.git/annex/objects` linked to the store's objects; verify with a test on a local RIA store made non-writable (`chmod -R a-w`) that an image resolves through the link and the store is unchanged
- [ ] 1.2 Check the needed paths after cloning; on a missing commit, collection or file, warn, remove the clone and install online; verify the "Stale cache" scenario with a test
- [ ] 1.3 Before a task or check runs, install through the cache each uninstalled collection holding its image or an expanded input; verify the "Image from the cache" and "Input inside a collection" scenarios with tests, including an unchanged run record

## 2. Filling the cache

- [ ] 2.1 `faire cache`: render each dataset's template at the version `dmp.json` pins, collect collections, images and inputs without placeholders inside them; verify with a unit test on a toy template
- [ ] 2.2 Mirror each collection's branches and tags into the store and copy the listed files at each pinned revision; verify the "Template bump", "Nothing new" and "Shared by studies" scenarios with tests on a local store

## 3. Pipeline

- [ ] 3.1 Plan a `cache` job tagged `FAIRE_CACHE_RUNNER` on the superdataset's `dev`, none without the variable; verify both scenarios of "Cache job" with plan/render tests
- [ ] 3.2 Make init's push of a changed `dmp.json` to the superdataset start a pipeline (all its other pushes still skip CI); verify with a test on the fake platform

## 4. Docs

- [ ] 4.1 Document the deployment in `docs/gitlab.md`: store volume read-only on regular runners and read-write on the cache runner, `FAIRE_COLLECTION_CACHE` in the runners' `environment`, `FAIRE_CACHE_RUNNER`, `limit = 1` on the cache runner, and rules listing collection files (e.g. TemplateFlow) as `faire-input`; verify with `mkdocs build --strict`
