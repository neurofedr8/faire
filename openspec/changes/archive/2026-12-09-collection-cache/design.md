# Design

## Context

Collections are declared by templates (`faire.collection.<name>`: `url`, `path`, `revision`) and installed by init as subdatasets with a DataLad id. In jobs, `get_image` installs and gets an image through `ds.get`. Rule inputs are fetched by `containers_run`, and check inputs by `ds.get`. The PoC used `datalad get --reckless ephemeral` with a `subdataset-source-candidate` set to the store, so the clone's whole `.git/annex` became a symlink into the store.

## Decisions

**Only `annex/objects` is linked.** faire clones the collection from `ria+file://<store>#<id>` (git only), checks out the recorded commit, and replaces the clone's `.git/annex/objects` with a symlink to the store's `annex/objects` for that dataset. The rest of `.git/annex` (locks, journal, tmp) stays local. So the store can be mounted read-only, and concurrent jobs share no mutable state. *Alternative:* `reckless=ephemeral` links all of `.git/annex`. That is fine read-write, but there git-annex's bookkeeping writes land in the shared store.

**All or nothing per collection.** Right after cloning, faire checks that the needed paths (the image, and inputs inside the collection) resolve. If any don't, it removes the clone and goes the normal online way with a warning. A clone whose objects point to a read-only store can't receive content, so mixing sources inside one clone is not possible. This also keeps `get_image`'s `faire-collection` fallback away from the store.

**Install before the run.** Before a task or check runs, faire installs through the cache each not-yet-installed collection holding its image or one of its expanded inputs. `containers_run` and `ds.get` then find the content present. No DataLad config override is needed.

**Store keyed by dataset id.** The store is a RIA store, so one entry per collection id serves every study and every revision.

**Fill from rendered templates.** `faire cache` reads the superdataset's `dmp.json` and renders each dataset's template at its pinned version into a temporary directory, the same way init renders. From the rendered `.datalad/config` it takes the collections and the container entries. For each collection it clones from `url`, creates or reconfigures the RIA sibling in the store (`create_sibling_ria`, `existing="reconfigure"`), pushes all branches and tags, and for each pinned revision gets the listed files and copies them to the store's storage remote. It never reads the datasets' own repositories, so the cache is ready before the template bump is merged on `base`. Inputs with `{placeholders}` are skipped: they are sample data, not collection files.

**Site configuration through the runner, not the ma-DMP.** `FAIRE_COLLECTION_CACHE` is set in each runner's `config.toml` `environment`, next to the volume bind. So only runners that have the store know of it, and any job may run anywhere. `FAIRE_CACHE_RUNNER` is a group CI variable read by `faire plan` on the superdataset's `dev`.

**init's push of a changed `dmp.json` to the superdataset doesn't skip CI.** This is the one exception to "init's pushes skip CI". The `dev` pipeline it starts also carries the existing downstream triggers. These are harmless (an `update` with nothing to do), but the implementation will confirm that.

## Risks / Trade-offs

- [The layout of the store's `annex/objects` might not match the clone's object paths, so links in the worktree don't resolve] → The PoC worked with ephemeral clones from the same kind of store. A test asserts that an image resolves through a cache clone.
- [Two cache jobs writing the same collection at the same time] → The cache runner runs with `limit = 1` (deployment docs).
- [A tool fetches undeclared files at run time, e.g. TemplateFlow's client] → Undeclared files are neither cached nor fetched in a cache clone. Rules must list such files as `faire-input`, which they should do anyway for the run record.
- [The store grows without bound] → It's accepted. Pruning is out of scope.
