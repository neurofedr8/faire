# Spec Delta

## MODIFIED Requirements

### Requirement: Session status
faire SHALL maintain per-subject `sessions.tsv` and `participants.tsv` columns, one per stream of the session, with values `present`, `pending`, `partial` or `missing`, described with their levels in the JSON sidecar, and record each update as a re-executable step. The streams of a session are those of the session set equal to, or the only one containing, the streams with an item indexed for its sample and those a reviewer marked; while several sets contain them, only those streams. A column is `pending` until a rule consuming that stream produced output for the sample.

#### Scenario: Status after conversion
- **WHEN** `heudiconv` produced output and `bidsphysio` has not
- **THEN** the row shows `dicoms` present and `physio` pending

#### Scenario: Stream outside the session
- **WHEN** a session has only `ephys` indexed
- **THEN** the row has no `dicoms` column value

### Requirement: Completeness blocks merging
A built-in blocking check SHALL fail while any stream of the session is `pending`, and while the streams of the session, with those marked, do not equal one of the plan's session sets. The failure SHALL name the pending streams, or the sets containing the session's streams with what each lacks, or state that none contains them.

#### Scenario: Pending stream
- **WHEN** a session has `physio` pending
- **THEN** the check fails and names the stream

#### Scenario: Session of its own set
- **WHEN** the sets are `[dicoms, physio]` and `[ephys, physio]`, and a session has `ephys` and `physio` converted
- **THEN** the check passes

#### Scenario: Forgotten stream
- **WHEN** a session has `dicoms` converted and the only sets are `[dicoms, physio]` and `[ephys, physio]`
- **THEN** `physio` is pending and the check fails and names it

#### Scenario: Several candidate sets
- **WHEN** a session has only `physio` and the sets are `[dicoms, physio]` and `[ephys, physio]`
- **THEN** the check fails and reports what each set lacks

#### Scenario: Stray stream
- **WHEN** a session has `dicoms` and `ephys` and no set contains both
- **THEN** the check fails and states that no set contains them

### Requirement: Reviewer waiver
`faire mark --sample <entities> <stream>=missing` SHALL set `partial` when converted output for the stream exists and `missing` otherwise, commit it to the session branch recording who marked it, and SHALL pass the output patterns of waived streams to checks so they treat those files as optional. A waived stream counts among the streams of the session. It SHALL be runnable as a manual CI job, by a comment command where the platform supports it, and from the command line.

#### Scenario: Partial physio
- **WHEN** physio exists for two of three runs and the reviewer marks it missing
- **THEN** the status becomes `partial` and completeness passes with a warning

#### Scenario: Marking completes a set
- **WHEN** a session has `dicoms` converted, `[dicoms, physio]` is a set, and the reviewer marks `physio` missing
- **THEN** the session matches the set and completeness passes with a warning
