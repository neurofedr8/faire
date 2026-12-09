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
