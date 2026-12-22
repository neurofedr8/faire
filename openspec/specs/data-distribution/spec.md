# data-distribution Specification

## Purpose

Fulfils the distributions the ma-DMP binds to each lifecycle stage by pushing history and selected content with DataLad and git-annex.

## Requirements

### Requirement: Sync per stage
`faire sync --stage <stage>` SHALL push, for each dataset concerned, the stage's branch or tags and the annexed content matching each distribution's `wanted` expression to that distribution's remote. A distribution listing several stages SHALL have one remote, fulfilled at each of them. `--distribution` SHALL restrict it to one distribution.

#### Scenario: Accepted
- **WHEN** a session is merged into `dev` of `bids` with an `accepted` distribution
- **THEN** `dev` and its wanted content are on that remote

#### Scenario: One storage for two stages
- **WHEN** `bids` has one distribution with stages `collection` and `accepted`, and a session is merged into `dev`
- **THEN** `faire sync --stage accepted` sends to that distribution's remote, which git-annex counts as one copy

### Requirement: Content selected by `wanted`
Each remote SHALL carry its distribution's `wanted` expression as preferred content, so that any later push honours it.

#### Scenario: Excluded content
- **WHEN** a file's content does not match a remote's `wanted` expression
- **THEN** sync does not send it and a plain `datalad push` does not either

### Requirement: Release remotes on first use
A `release` remote SHALL be created at its first fulfilment, by a method inferred from the `access_url` (RIA store, plain sibling, `datalad-annex` URL, or known forge API); a URL matching none of these SHALL be required to exist already.

#### Scenario: First release to GIN
- **WHEN** a release distribution's URL points at GIN and the repository does not exist
- **THEN** sync creates it and pushes

### Requirement: Credentials from the environment
Credentials SHALL come from the CI environment or the user's configuration and SHALL NOT be written to the ma-DMP or any dataset.

#### Scenario: Missing credential
- **WHEN** a remote needs a credential that is not provided
- **THEN** sync fails naming the distribution, before any transfer

### Requirement: Resumable
Re-running sync after an interruption SHALL transfer only what is missing.

#### Scenario: Interrupted release
- **WHEN** a release push is interrupted and sync runs again
- **THEN** content already on the remote is not sent again

### Requirement: Resolvable without the platform
A released tree SHALL be installable from the release remotes alone, its subdataset references resolving there.

#### Scenario: Platform gone
- **WHEN** a user clones the released superdataset from its release remote with the platform unreachable
- **THEN** its subdatasets install from the release remotes

### Requirement: S3 remotes
A `collection` or `accepted` distribution at an S3 location SHALL get a remote holding annexed content only. A `release` distribution at an S3 location SHALL get both history and content there, so that the dataset can be cloned from its `access_url` alone.

#### Scenario: Accepted on S3
- **WHEN** `faire sync --stage accepted` runs for `bids`, which has an `accepted` S3 distribution
- **THEN** its wanted content is in the bucket under the `fileprefix`, and its history stays on the platform only

#### Scenario: Release on S3
- **WHEN** a release is fulfilled to an S3 distribution of `bids`
- **THEN** `datalad clone` of its `access_url` gets the released history and can get its wanted content

### Requirement: S3 stream instances
Each instance of a stream SHALL use the stream's S3 location with `<instance>/` appended to its `fileprefix`.

#### Scenario: Two scanners
- **WHEN** stream `dicoms` with `fileprefix=dicoms/` has instances `a_PrismaFit16001` and `a_Skyra45012`
- **THEN** their content is stored under `dicoms/a_PrismaFit16001/` and `dicoms/a_Skyra45012/`

### Requirement: S3 credentials per distribution
An S3 distribution SHALL use the variables `<TITLE>_ACCESS_KEY_ID` and `<TITLE>_SECRET_ACCESS_KEY`, `<TITLE>` being its title in upper case with each run of characters other than letters and digits replaced by `_`. When neither is set it SHALL fall back to `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. The credentials of one distribution SHALL NOT be used for another.

#### Scenario: Two buckets
- **WHEN** `bids` has S3 distributions titled `Sensitive` and `Open`, and `SENSITIVE_*` and `OPEN_*` are set to different pairs
- **THEN** one `faire sync` sends each distribution's content with its own pair

#### Scenario: Fallback
- **WHEN** only `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` are set
- **THEN** every S3 distribution uses them

#### Scenario: Half a pair
- **WHEN** `SENSITIVE_ACCESS_KEY_ID` is set without `SENSITIVE_SECRET_ACCESS_KEY`
- **THEN** sync fails naming the missing variable, without falling back to the default pair

#### Scenario: Nothing on disk
- **WHEN** a sync of an S3 distribution has finished
- **THEN** no credential is in the dataset, its remote configuration or its `.git/annex`

### Requirement: S3 credential names are unambiguous
`faire validate` SHALL report two S3 distributions with different titles that give the same variable names, and an S3 distribution whose names equal the default pair.

#### Scenario: Same names
- **WHEN** S3 distributions titled `Raw data` and `raw-data` are in one plan
- **THEN** validation fails naming both, as both derive `RAW_DATA_*`

#### Scenario: Title `aws`
- **WHEN** an S3 distribution is titled `AWS`
- **THEN** validation fails, as its names would be the default pair

### Requirement: Storage verification
`faire verify` SHALL check, for each distribution of the dataset with a remote, that the remote holds the annexed content of the given refs (default: the checked-out branch) that its `wanted` expression selects, asking the remote for each key without downloading it. It SHALL only report, and SHALL exit non-zero when a remote lacks content it wants. `--distribution` SHALL restrict it to one distribution, and `--fast` SHALL skip asking the remotes, checking git-annex's location records only.

#### Scenario: Content deleted from storage
- **WHEN** a file's content was removed from a collection bucket behind git-annex's back and `faire verify` runs
- **THEN** it reports that file as missing on that distribution, exits non-zero, records the loss in the dataset's location log on the platform, and a later `faire sync` sends it again

#### Scenario: Wanted but never sent
- **WHEN** the remote wants a file it is not recorded as holding
- **THEN** `faire verify` reports it as not sent and exits non-zero

#### Scenario: Everything held
- **WHEN** every remote holds all the content it wants
- **THEN** `faire verify` prints one line per distribution with the number of files checked and exits zero

#### Scenario: Remote not created yet
- **WHEN** a distribution has no remote yet (a release never made)
- **THEN** `faire verify` reports it as not created and does not fail on it

#### Scenario: Fast
- **WHEN** `faire verify --fast` runs on a dataset whose bucket lost a file's content behind git-annex's back
- **THEN** no request reaches the storage and that file is not reported

### Requirement: Number of copies
When the dataset sets a number of copies for some files (git-annex `numcopies`), `faire verify` SHALL report the files of the given refs that have fewer recorded copies, and SHALL exit non-zero if any. faire SHALL NOT set this number itself.

#### Scenario: Two copies required
- **WHEN** `numcopies` is 2 and a file's content is recorded in one remote only
- **THEN** `faire verify` reports that file as lacking a copy and exits non-zero

#### Scenario: Not set
- **WHEN** the dataset does not set `numcopies`
- **THEN** `faire verify` reports nothing about copy counts

### Requirement: Verification pipeline
A pipeline started with the variable `FAIRE_VERIFY` set (by a schedule or by hand) SHALL run only a `verify` job on its branch, keeping its report as a job artifact.

#### Scenario: Weekly schedule
- **WHEN** a GitLab schedule runs the pipeline of `dev` with `FAIRE_VERIFY=1`
- **THEN** the child pipeline holds a single `verify` job and no sync, update or task job

### Requirement: Hugging Face remotes
A distribution on Hugging Face SHALL hold, at any stage, the history faire pushes for that stage and the wanted annexed content, retrievable with git-annex. The first push SHALL replace the initial commit Hugging Face creates, and SHALL NOT overwrite any other history.

#### Scenario: Release
- **WHEN** a release is fulfilled to a new Hugging Face dataset repository
- **THEN** a clone of its `access_url` has the released history and `git annex get` retrieves its wanted content

#### Scenario: Unrelated history
- **WHEN** the repository's `main` holds other commits
- **THEN** sync fails and leaves it unchanged

### Requirement: Hugging Face repositories
When faire first sets up a Hugging Face remote (`init` for `collection` and `accepted`, the first release for `release`), it SHALL create a missing dataset repository as private, in the distribution's `resource_group` when it sets one. It SHALL fail when Hugging Face refuses the creation, without creating the repository outside the group. It SHALL NOT change an existing repository's visibility or resource group.

#### Scenario: Collection storage
- **WHEN** `faire init` runs for a dataset with a `collection` distribution on a Hugging Face repository that does not exist
- **THEN** the repository is created, private

#### Scenario: Release only
- **WHEN** `faire init` runs for a dataset with a `release` distribution on Hugging Face
- **THEN** no repository is created until the first release

#### Scenario: Existing repository
- **WHEN** the repository exists and is public
- **THEN** faire uses it and it stays public

#### Scenario: Resource group
- **WHEN** the first release runs for a distribution with a `resource_group` and the repository does not exist
- **THEN** the repository is created, private, in that group

#### Scenario: Existing repository outside the group
- **WHEN** the repository exists and the distribution sets a `resource_group`
- **THEN** faire uses it and leaves its group unchanged

#### Scenario: Group refused
- **WHEN** Hugging Face refuses the creation, for an unknown group, a plan without resource groups or a token without rights in the group
- **THEN** the release fails with Hugging Face's reason and no repository is created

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

### Requirement: Metadata set by rules selects storage
git-annex metadata that a rule's command sets or removes on its outputs SHALL apply when `faire run` pushes content and SHALL reach the platform with the history, so that later jobs select the same content.

#### Scenario: Restricted output
- **WHEN** a command tags one of two outputs and the dataset's two `collection` distributions want tagged and untagged content respectively
- **THEN** each store receives only its file, and a fresh clone shows the tag

#### Scenario: Tag lifted
- **WHEN** a later rule rewrites the tagged file and then removes the tag from the new content
- **THEN** the new content goes to the untagged store only, and the earlier content is never sent there

#### Scenario: Rewritten and still tagged
- **WHEN** a later rule rewrites the tagged file and leaves the tag
- **THEN** the new content goes to the tagged store only
