## ADDED Requirements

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
