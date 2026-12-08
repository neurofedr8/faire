## MODIFIED Requirements

### Requirement: Distribution stage and content
Each distribution SHALL declare a stage, one of `collection`, `accepted`, `release`, or a list of them, and a git-annex preferred-content expression (`wanted`) selecting the content it receives. A list SHALL NOT combine `release` with another stage.

#### Scenario: Unknown stage
- **WHEN** a distribution declares stage `archival`
- **THEN** validation fails and names the distribution

#### Scenario: Several stages
- **WHEN** a distribution declares stages `collection` and `accepted`
- **THEN** validation succeeds

#### Scenario: Release with another stage
- **WHEN** a distribution declares stages `accepted` and `release`
- **THEN** validation fails and names the distribution

## ADDED Requirements

### Requirement: Collection storage
Every stream and every dataset with sources SHALL have a distribution whose stages include `collection`.

#### Scenario: Derived dataset without collection storage
- **WHEN** `fmriprep` has sources and only `release` distributions
- **THEN** validation fails and names `fmriprep`

### Requirement: One distribution per location
Two distributions of one dataset SHALL NOT have the same `access_url`, nor S3 URLs with the same host, bucket and `fileprefix`.

#### Scenario: Same storage for two stages
- **WHEN** `bids` has an `accepted` and a `release` distribution with the same `access_url`
- **THEN** validation fails and names both distributions
