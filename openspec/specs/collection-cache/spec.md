# collection-cache Specification

## Purpose

Lets jobs read container images and other collection files from a RIA store on the runner host, without downloading or copying them, while each dataset records the exact collection commit it used.

## Requirements

### Requirement: Collections read from the cache
When `FAIRE_COLLECTION_CACHE` names a RIA store and a task or check needs a collection that isn't installed, either for its image or for its inputs, faire SHALL clone the collection from the store by dataset id at the commit the dataset records, and use the store's annex objects in place. It SHALL NOT write to the store.

#### Scenario: Image from the cache
- **WHEN** a task runs on a runner whose read-only store holds the collection at its pinned commit and the task's image
- **THEN** the task runs with that image, nothing is downloaded, and the run record names the same collection commit as without a cache

#### Scenario: Input inside a collection
- **WHEN** a rule lists inputs inside a TemplateFlow collection that the store holds
- **THEN** those inputs are read from the store

### Requirement: Fallback to online sources
If the store lacks the collection, its recorded commit, or a needed file, faire SHALL warn, naming the collection and what is missing, and install the collection from its online sources as it does without a cache.

#### Scenario: Stale cache
- **WHEN** a dataset pins a collection revision that the store doesn't have yet
- **THEN** the job warns and gets the image online

### Requirement: Cache fill from the ma-DMP
`faire cache` SHALL render every dataset's template at the version the ma-DMP pins. For each collection the templates declare, it SHALL mirror the collection's branches and tags into the store under its dataset id. It SHALL then add to the store the files that the template's container entries use inside that collection at its pinned revision: images, and inputs without placeholders. It SHALL NOT remove anything from the store.

#### Scenario: Template bump
- **WHEN** the ma-DMP moves a dataset to a template version that pins a newer collection revision and `faire cache` runs
- **THEN** the store holds the new revision and its images, and still holds the previous ones

#### Scenario: Nothing new
- **WHEN** `faire cache` runs again with an unchanged ma-DMP
- **THEN** it transfers no content and changes nothing in the store

#### Scenario: Shared by studies
- **WHEN** two studies use the same collection and each runs `faire cache`
- **THEN** the store holds one copy of that collection, with the files of both studies

### Requirement: Cache job
When the site sets `FAIRE_CACHE_RUNNER`, the superdataset's `dev` pipeline SHALL run `faire cache` on a runner with that tag. A push by init that changes the ma-DMP in the superdataset SHALL start that pipeline.

#### Scenario: ma-DMP updated
- **WHEN** init pushes a changed ma-DMP to the superdataset of a site with a cache runner
- **THEN** a `collection-cache` job runs on that runner

#### Scenario: No cache runner
- **WHEN** `FAIRE_CACHE_RUNNER` is not set
- **THEN** no `collection-cache` job is planned

### Requirement: Remotes of a collection
`faire cache` SHALL confirm to git-annex as safe the special remotes a collection declares, so that it can send files to the store. It SHALL confirm the store's own storage remote only if its configuration points to the store the runner mounts.

#### Scenario: Collection with an autoenabled special remote
- **WHEN** a collection declares an autoenabled special remote and `faire cache` runs
- **THEN** the files are added to the store, and the declared remote is confirmed without comparison

Future work: pin the expected configuration of each collection remote in the ma-DMP and compare it before confirming, so that a compromised collection cannot retarget a remote at private storage.
