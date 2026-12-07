# data-indexing Specification

## Purpose

Adds received raw files to a sourcedata stream instance, guided by a heuristic versioned in that stream, and hands them to the pipeline.

## Requirements

### Requirement: Index command
`faire index <dataset> <directory>` SHALL add the files of a local directory to the stream instance `<dataset>`, given as a local clone or a URL, save them with DataLad, and push them to its `origin`. It SHALL NOT require the ma-DMP file or project options. Fetching files from external systems is not part of indexing.

#### Scenario: New session
- **WHEN** a directory of files from one session is indexed into a clone of the `dicoms` instance
- **THEN** the instance's `dev` holds them in a new commit and it is pushed

#### Scenario: From a URL
- **WHEN** `<dataset>` is the URL of an instance not yet cloned
- **THEN** it is cloned into `--clone` (default `./<repository name>`) and the files are indexed there

#### Scenario: Not an instance
- **WHEN** `<dataset>` has no `.faire/dmp.json` or is not a stream instance of it
- **THEN** indexing fails and nothing is committed

### Requirement: Heuristic from the stream
The heuristic SHALL be a Python module loaded from the stream's own versioned content. It SHALL provide `instrument`, `entities` and `place`, and MAY provide `pilot`. The commit SHALL record the sample entities and the heuristic's revision.

#### Scenario: Placement
- **WHEN** the heuristic returns subject `01`, session `a` and a relative path
- **THEN** the files are saved at that path and the commit message carries the entities and heuristic revision

### Requirement: Declared instruments only
Files attributed to an instrument other than the instance's own SHALL NOT be indexed; the command SHALL fail, name the instrument, and leave the directory untouched.

#### Scenario: Unknown scanner
- **WHEN** the heuristic returns an instrument absent from the plan
- **THEN** indexing fails naming it and nothing is committed

#### Scenario: Other instance's instrument
- **WHEN** the heuristic returns an instrument declared for another instance of the stream
- **THEN** indexing fails naming it and nothing is committed

### Requirement: Pilot marking
Streams SHALL have a single `dev` branch. An item the heuristic marks as pilot SHALL be committed there like any other, with a trailer marking its sample as pilot.

#### Scenario: Pilot session
- **WHEN** `pilot` returns true for an item
- **THEN** it is committed to `dev` and the commit marks its sample as pilot

### Requirement: Content before history
Annexed content SHALL be pushed to the stream's `collection` remotes before the instance's history is pushed, so a pushed commit never references unavailable content. With sample subdatasets, the subdataset's content and history SHALL be pushed before the instance's commit registering it.

#### Scenario: Storage failure
- **WHEN** the content push fails
- **THEN** the history is not pushed and the error is reported

#### Scenario: Subdataset first
- **WHEN** a sample subdataset is indexed
- **THEN** its repository holds the history before the instance's pointer to it is pushed

### Requirement: Repeatable indexing
Indexing the same files again SHALL create no commit.

#### Scenario: Re-run
- **WHEN** an already indexed directory is indexed again
- **THEN** no commit is created

### Requirement: Dry run
`--dry-run` SHALL report, per item, the heuristic's decisions without changing anything.

#### Scenario: Preview
- **WHEN** index runs with `--dry-run`
- **THEN** instrument, entities, placement and pilot status are listed and nothing is written

### Requirement: Single item
With `--item`, `faire index` SHALL index `<directory>` itself as the only item, and leave other entries of its parent untouched.

#### Scenario: Receiver trigger
- **WHEN** `storescp` ends a study written to `incoming/sub-15_ses-a`, next to earlier sessions, and runs `faire index --item <dataset> incoming/sub-15_ses-a`
- **THEN** only that session is committed, with its files at the heuristic's place

### Requirement: Plan from the instance
Sample entities and declared instruments SHALL be read from the instance's own ma-DMP copy on `dev`.

#### Scenario: Entities checked
- **WHEN** the heuristic returns entities other than those of the instance's ma-DMP copy
- **THEN** indexing fails and nothing is committed

### Requirement: Up to date before indexing
Before indexing, the clone's `dev` SHALL be fast-forwarded to `origin`; if it cannot be, indexing SHALL fail without committing.

#### Scenario: Reused clone
- **WHEN** `origin/dev` moved since the clone was last used
- **THEN** the clone is fast-forwarded, the heuristic and ma-DMP copy are read from the new revision, and the new commit is pushed on top

### Requirement: Existing collection remotes
Indexing SHALL push content to the `collection` remotes already configured for the instance and SHALL NOT create remotes; if none is available, it SHALL fail before pushing history.

#### Scenario: No collection remote
- **WHEN** the instance has no usable `collection` remote
- **THEN** indexing fails naming the missing remote and no history is pushed

### Requirement: Index settings
`faire index` SHALL read the defaults `faire.index.subdatasets` and `faire.index.archive` from the instance's committed `.datalad/config`; `--[no-]subdataset` and `--[no-]archive` SHALL override them.

#### Scenario: Template default
- **WHEN** the instance's `.datalad/config` sets `faire.index.archive = true` and no flag is given
- **THEN** indexed samples are archived

#### Scenario: Flag overrides
- **WHEN** `--no-archive` is given for that instance
- **THEN** files are stored separately

### Requirement: Sample subdatasets
With subdatasets, indexing SHALL save an item's files in a subdataset at the item's place, creating it when the sample has none, and SHALL register it in the instance in one commit carrying the item trailers. The subdataset SHALL have its own location in each collection remote (RIA, S3 or plain; other kinds SHALL fail before any change).

#### Scenario: New sample
- **WHEN** a directory of one sample is indexed with subdatasets
- **THEN** the instance holds a subdataset at `sub-01/ses-01` with the files, its repository exists on the platform, and its content is in the collection remotes under its own location

#### Scenario: Same sample again
- **WHEN** another directory of the same sample is indexed
- **THEN** its files are added to the existing subdataset

#### Scenario: Layout mismatch
- **WHEN** a sample indexed as files in the instance is indexed again with subdatasets
- **THEN** indexing fails before any change

### Requirement: Sample repository
A sample subdataset's history SHALL be hosted in its own platform repository `<instance repository>-samples/<sample label>` when the instance's origin is on the platform, otherwise in the instance's first RIA collection remote; with neither, indexing SHALL fail before any change.

#### Scenario: Hosted in the RIA store
- **WHEN** the instance's origin is not on the platform and a collection remote is a RIA store
- **THEN** the subdataset's history and content are in that store, and a fresh clone of the instance installs it from there

### Requirement: Sample archives
With archives, indexing SHALL pack a sample's annexed files into one reproducible tar, register each file as a member of it in the `archivist` special remote, and push only the tar. Indexing more files into an archived sample SHALL fail.

#### Scenario: Archived sample
- **WHEN** a sample is indexed with archives
- **THEN** the collection remotes hold its tar and none of its files separately, and a fresh clone gets any file through `archivist`

#### Scenario: Same files again
- **WHEN** the same sample is indexed again
- **THEN** nothing changes

#### Scenario: Archived sample extended
- **WHEN** new files of an archived sample are indexed with archives
- **THEN** indexing fails before any change, naming `--no-archive`

### Requirement: Enforced preferred content
faire SHALL set the preferred content of a stream's remotes to the ma-DMP's `wanted` excluding archived files.

#### Scenario: Later stage
- **WHEN** an instance with archived samples is synced to another stage
- **THEN** only the tars are transferred
