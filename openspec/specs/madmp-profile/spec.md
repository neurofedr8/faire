# madmp-profile Specification

## Purpose

Defines the minimal extension of the RDA DMP Common Standard v1.3 that makes a data management plan executable by faire, and how a plan is validated against it.

## Requirements

### Requirement: Conformance to the base standard
A profile-conformant ma-DMP SHALL be a valid RDA DMP Common Standard v1.3 document. All profile additions SHALL be carried under a property named `faire` on the objects they extend.

#### Scenario: Extension removed
- **WHEN** every `faire` property is removed from a conformant ma-DMP
- **THEN** the result validates against the v1.3 schema

### Requirement: Dataset identity
Each dataset SHALL have a `dataset_id` unique within the document. That identifier SHALL be used for every reference between datasets.

#### Scenario: Duplicate identifier
- **WHEN** two datasets carry the same identifier
- **THEN** validation fails and names it

### Requirement: Dataset template
Each dataset SHALL declare its template: a git repository, a pinned version, and optional template data.

#### Scenario: Unpinned template
- **WHEN** a dataset's template has no version
- **THEN** validation fails and names the dataset

### Requirement: Path in the study superdataset
A dataset MAY declare a relative path in the study superdataset. Path segments SHALL NOT contain `.` and paths SHALL be unique. A dataset declaring instruments SHALL NOT declare a path.

#### Scenario: Derivative path
- **WHEN** a dataset declares path `derivatives/fmriprep`
- **THEN** validation succeeds

#### Scenario: Dot in a segment
- **WHEN** a dataset declares path `derivatives/fmri.prep`
- **THEN** validation fails and names the dataset

### Requirement: Study superdataset
The study superdataset SHALL be a dataset of the plan declaring path `.`. At most one dataset SHALL declare it; it SHALL have no sources and no instruments, and it SHALL exist when any other dataset declares a path. Its distributions follow the same rules as any dataset's.

#### Scenario: Superdataset with annexed content
- **WHEN** the dataset with path `.` declares a `release` distribution with a RIA URL
- **THEN** validation succeeds and the superdataset's history and wanted content go to that store

#### Scenario: Paths without a superdataset
- **WHEN** datasets declare paths and none declares `.`
- **THEN** validation fails

### Requirement: Sources
A dataset derived from datasets of the plan SHALL declare each source with the standard's `related_identifier`, relation type `IsDerivedFrom`, and the source's `dataset_id`. These links SHALL form a directed acyclic graph. Links whose identifier matches no dataset of the plan and uses an external identifier type (for example a DOI) are not sources.

#### Scenario: Several sources
- **WHEN** `bids` is derived from `dicoms`, `physio` and `notes`
- **THEN** validation succeeds and reports three sources

#### Scenario: Cycle
- **WHEN** the links form a cycle
- **THEN** validation fails and lists the datasets in it

### Requirement: Preview datasets
A dataset with sources in the plan MAY set `faire.preview: true`; it SHALL NOT be set on a stream or on the superdataset.

#### Scenario: QC derivative
- **WHEN** `mriqc`, derived from `bids`, sets `faire.preview: true`
- **THEN** validation succeeds

#### Scenario: Not derived
- **WHEN** a stream sets it
- **THEN** validation fails and names the dataset

### Requirement: Instruments
An instrument or data-capture system producing collected data SHALL be declared with the standard's `technical_resource` on the dataset it feeds, with an instrument identifier and a site in the extension. A dataset declaring instruments is a sourcedata stream, realised as one instance named `<site>_<instrument>` per instrument. A stream SHALL have no sources.

#### Scenario: Two instruments
- **WHEN** stream `dicoms` declares `PrismaFit16001` at site `a` and `Skyra45012` at site `a`
- **THEN** tooling reports instances `a_PrismaFit16001` and `a_Skyra45012`

#### Scenario: Missing site
- **WHEN** an instrument has no site
- **THEN** validation fails and names it

### Requirement: Sample entities
The `dmp` SHALL declare the ordered entity names identifying a sample (for example `subject`, `session`).

#### Scenario: No entities
- **WHEN** the `dmp` declares no sample entities
- **THEN** validation fails

### Requirement: Session sets
The `dmp` MAY declare `faire.session_sets`: a list of non-empty lists of stream identifiers, each a valid combination of streams for one session. Identifiers SHALL name sourcedata streams and sets SHALL NOT repeat. Without it, the only set holds every stream.

#### Scenario: Valid sets
- **WHEN** the sets are `[dicoms, physio]`, `[ephys, physio]` and `[beh]` and all are streams
- **THEN** validation succeeds

#### Scenario: Unknown stream
- **WHEN** a set names `eyetrack` and the plan has no such stream
- **THEN** validation fails and names the set

#### Scenario: Repeated set
- **WHEN** two sets hold the same streams in any order
- **THEN** validation fails and names them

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

### Requirement: Distribution location
Each distribution SHALL give a DataLad-resolvable URL in the standard's `access_url`. The URL SHALL NOT carry credentials.

#### Scenario: Credentials in the URL
- **WHEN** an `access_url` contains a password or token
- **THEN** validation fails and names the distribution

### Requirement: S3 locations
An S3 `access_url` SHALL have the form `datalad-annex::?type=S3&<parameters>`, the parameters being those of a git-annex S3 special remote. It SHALL name `bucket` and `encryption`, and SHALL NOT set `embedcreds=yes`. Distributions of two different datasets SHALL NOT share host, bucket and `fileprefix`.

#### Scenario: Valid S3 location
- **WHEN** a distribution's `access_url` is `datalad-annex::?type=S3&encryption=none&bucket=studyx&fileprefix=rawbids/&host=s3.example.org`
- **THEN** validation succeeds

#### Scenario: Missing bucket
- **WHEN** an S3 `access_url` has no `bucket`
- **THEN** validation fails and names the distribution

#### Scenario: Shared location
- **WHEN** `bids` and `fmriprep` each have a distribution with the same host, bucket and `fileprefix`
- **THEN** validation fails and names both distributions

#### Scenario: Embedded credentials
- **WHEN** an S3 `access_url` sets `embedcreds=yes`
- **THEN** validation fails and names the distribution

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

### Requirement: Validation command
`faire validate <file>` SHALL check the base schema, the profile and the rules above, report every violation with its location, and exit non-zero on any violation.

#### Scenario: Valid plan
- **WHEN** a conformant ma-DMP is validated
- **THEN** the command exits with status zero

### Requirement: Hugging Face locations
A Hugging Face `access_url` SHALL have the form `https://huggingface.co/datasets/<org>/<name>`. A stream SHALL NOT declare one, and two datasets SHALL NOT share one.

#### Scenario: Valid
- **WHEN** `bids` has a `release` distribution at `https://huggingface.co/datasets/lab/studyx-bids`
- **THEN** validation succeeds

#### Scenario: Stream
- **WHEN** stream `dicoms` declares a Hugging Face distribution
- **THEN** validation fails and names it

#### Scenario: Shared repository
- **WHEN** two datasets declare the same Hugging Face URL
- **THEN** validation fails and names both

### Requirement: Hugging Face resource group
A distribution MAY set `faire.resource_group`, the identifier of a Hugging Face resource group. It SHALL be set only on a Hugging Face distribution, and SHALL be a 24-character lowercase hexadecimal string.

#### Scenario: Valid
- **WHEN** a Hugging Face distribution sets `resource_group` to `66980ecfc1e12a49c8f0e42d`
- **THEN** validation succeeds

#### Scenario: Not Hugging Face
- **WHEN** an S3 distribution sets `resource_group`
- **THEN** validation fails and names the distribution

#### Scenario: Malformed
- **WHEN** a Hugging Face distribution sets `resource_group` to `my-group`
- **THEN** validation fails and names the distribution
