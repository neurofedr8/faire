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
