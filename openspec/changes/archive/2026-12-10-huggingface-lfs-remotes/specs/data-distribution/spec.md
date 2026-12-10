# Spec Delta

## ADDED Requirements

### Requirement: Hugging Face remotes
A distribution on Hugging Face SHALL hold, at any stage, the history faire pushes for that stage and the wanted annexed content, retrievable with git-annex. The first push SHALL replace the initial commit Hugging Face creates, and SHALL NOT overwrite any other history.

#### Scenario: Release
- **WHEN** a release is fulfilled to a new Hugging Face dataset repository
- **THEN** a clone of its `access_url` has the released history and `git annex get` retrieves its wanted content

#### Scenario: Unrelated history
- **WHEN** the repository's `main` holds other commits
- **THEN** sync fails and leaves it unchanged

### Requirement: Hugging Face repositories
When faire first sets up a Hugging Face remote (`init` for `collection` and `accepted`, the first release for `release`), it SHALL create a missing dataset repository as private. It SHALL NOT change an existing repository's visibility.

#### Scenario: Collection storage
- **WHEN** `faire init` runs for a dataset with a `collection` distribution on a Hugging Face repository that does not exist
- **THEN** the repository is created, private

#### Scenario: Release only
- **WHEN** `faire init` runs for a dataset with a `release` distribution on Hugging Face
- **THEN** no repository is created until the first release

#### Scenario: Existing repository
- **WHEN** the repository exists and is public
- **THEN** faire uses it and it stays public

### Requirement: LFS references
After every transfer to a Hugging Face remote, each object faire stored there SHALL be referenced by an LFS pointer on a pushed mirror branch `<branch>-lfs`. Re-running SHALL add nothing when nothing changed.

#### Scenario: Mirrored
- **WHEN** content of `main` is sent
- **THEN** `main-lfs` holds LFS pointers for the files sent, and `main` is unchanged

#### Scenario: Content not wanted there
- **WHEN** a file's content is excluded by `wanted`
- **THEN** it stays a git-annex pointer on the mirror branch and the push succeeds

### Requirement: Hugging Face credentials
faire SHALL authenticate with `HF_TOKEN` and SHALL NOT write it to any dataset or git configuration.

#### Scenario: Missing token
- **WHEN** sync needs a Hugging Face remote and `HF_TOKEN` is unset
- **THEN** it fails naming the distribution, before any transfer
