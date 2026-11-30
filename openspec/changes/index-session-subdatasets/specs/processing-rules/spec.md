# Spec Delta

## MODIFIED Requirements

### Requirement: Due tasks
A task is a rule applied to one sample. It SHALL be due when its inputs exist at HEAD and either no run record of the rule for that sample exists since the branch left its base, or the fingerprint of its inputs (contents of the files its patterns match, inside source subdatasets and their own subdatasets as well) at HEAD differs from that at its last record commit. A pattern naming a directory SHALL match the files under it. Differences introduced only by commits of rules ordered after it SHALL be ignored.

#### Scenario: In-place rule
- **WHEN** a defacing rule rewrote the file it reads and nothing else changed
- **THEN** it is not due

#### Scenario: Source moved
- **WHEN** the `sourcedata/physio` pointer moves after `bidsphysio` ran and the sample's physio files changed
- **THEN** `bidsphysio` is due

#### Scenario: Other samples arrived
- **WHEN** the `sourcedata/dicoms` pointer moves only because another session was indexed
- **THEN** no rule of this session is due

#### Scenario: Session subdataset as input
- **WHEN** a rule's input is `sourcedata/dicoms/*/sub-{subject}/ses-{session}`, a subdataset of the instance
- **THEN** the rule is due once it exists, and `{inputs}` is that one folder
