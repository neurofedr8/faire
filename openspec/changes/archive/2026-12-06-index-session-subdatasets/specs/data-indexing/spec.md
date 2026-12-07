# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Content before history
Annexed content SHALL be pushed to the stream's `collection` remotes before the instance's history is pushed, so a pushed commit never references unavailable content. With sample subdatasets, the subdataset's content and history SHALL be pushed before the instance's commit registering it.

#### Scenario: Storage failure
- **WHEN** the content push fails
- **THEN** the history is not pushed and the error is reported

#### Scenario: Subdataset first
- **WHEN** a sample subdataset is indexed
- **THEN** its repository holds the history before the instance's pointer to it is pushed
