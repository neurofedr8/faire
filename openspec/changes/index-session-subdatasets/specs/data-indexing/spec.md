# Spec Delta

## ADDED Requirements

### Requirement: Session subdatasets
For a stream with `sample_subdatasets`, indexing SHALL save an item's files in a subdataset at the item's place, creating it when the sample has none, and SHALL register it in the instance in one commit carrying the item trailers. The subdataset SHALL have its own platform repository as `origin`, and a sibling in the stream's RIA store.

#### Scenario: New session
- **WHEN** a directory of one session is indexed into an opted-in instance
- **THEN** the instance holds a subdataset at `sub-01/ses-01` with the files, its repository exists on the platform, and its content is in the RIA store

#### Scenario: Same sample again
- **WHEN** another directory of the same sample is indexed
- **THEN** its files are added to the existing subdataset

#### Scenario: Stream not opted in
- **WHEN** a stream without the option is indexed
- **THEN** files are saved in the instance as before

## MODIFIED Requirements

### Requirement: Content before history
Annexed content SHALL be pushed to the stream's `collection` remotes before its history is pushed, so a pushed commit never references unavailable content. With session subdatasets, the subdataset's content and history SHALL be pushed before the instance's commit registering it.

#### Scenario: Storage failure
- **WHEN** the content push fails
- **THEN** the history is not pushed and the error is reported

#### Scenario: Subdataset first
- **WHEN** a session subdataset is indexed
- **THEN** its repository holds the history before the instance's pointer to it is pushed
