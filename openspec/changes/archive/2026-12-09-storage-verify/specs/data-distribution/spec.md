## ADDED Requirements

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
