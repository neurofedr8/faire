## MODIFIED Requirements

### Requirement: S3 remotes
A `collection` or `accepted` distribution at an S3 location SHALL get a remote holding annexed content only, and `faire sync` SHALL also keep a copy of the history in the same bucket, under `<fileprefix>git/`, that `datalad clone` can restore the history from. A failure to write that copy SHALL warn and SHALL NOT fail the sync. A `release` distribution at an S3 location SHALL get both history and content there, so that the dataset can be cloned from its `access_url` alone.

#### Scenario: Accepted on S3
- **WHEN** `faire sync --stage accepted` runs for `bids`, which has an `accepted` S3 distribution
- **THEN** its wanted content is in the bucket under the `fileprefix`, its history is copied under `<fileprefix>git/`, and the platform remains the source of truth

#### Scenario: Platform gone
- **WHEN** the platform is unreachable and a user clones the history copy of an `accepted` S3 distribution
- **THEN** the clone has the pushed branches and tags and can get the content from the bucket

#### Scenario: Copy fails
- **WHEN** writing the history copy fails during sync
- **THEN** the content is still sent, and the sync reports `(history copy failed)` for that distribution

#### Scenario: Release on S3
- **WHEN** a release is fulfilled to an S3 distribution of `bids`
- **THEN** `datalad clone` of its `access_url` gets the released history and can get its wanted content
