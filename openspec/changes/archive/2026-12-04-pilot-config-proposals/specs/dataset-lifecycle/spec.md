# Spec Delta

## ADDED Requirements

### Requirement: Configuration proposals
For each proposal entry, `faire propose` SHALL commit the entry's output paths onto `gen/<entry>`, started from `base` on the first run, with no other change. When the output differs from the previous `gen/<entry>` commit, it SHALL merge `gen/<entry>` into `propose/<entry>`, started from `base` when absent, push both, and open a draft pull request from `propose/<entry>` into `base` when none is open. When the merge conflicts, it SHALL push `gen/<entry>` only and fail naming the conflicting paths. `propose/<entry>` SHALL accept pushes from people; `gen/<entry>` only from faire.

#### Scenario: First pilot
- **WHEN** the first pilot session is merged into `pilot` and `forbids init` writes `.forbids`
- **THEN** a draft pull request from `propose/forbids-init` into `base` adds `.forbids`

#### Scenario: Manual edit kept
- **WHEN** a tolerance in `.forbids` was edited on `base` and a pilot of another scanner is merged
- **THEN** the new pull request adds that scanner's files and keeps the edit

#### Scenario: Conflicting edit
- **WHEN** a value edited on the proposal branch is also changed by the new output
- **THEN** `gen/forbids-init` is pushed, `propose/forbids-init` is unchanged, and the job fails naming the file

#### Scenario: Output unchanged
- **WHEN** a pilot is merged and the output equals the last `gen/forbids-init` commit
- **THEN** nothing is pushed and no pull request is opened

### Requirement: Use as pilot
`faire merge --pilot` on a `convert/<sample>` branch SHALL merge the session head into `pilot`, recording who ran it, and leave the session branch and its pull request open, once every blocking check passes other than those whose `faire-config` a proposal entry writes. It SHALL NOT require an approval. It SHALL be runnable as a manual CI job and from the command line.

#### Scenario: New scanner without a pilot
- **WHEN** `forbids` fails on `convert/sub-01_ses-1` for an unknown scanner and the other blocking checks pass
- **THEN** use as pilot merges the session into `pilot`, a configuration proposal follows, and once it is merged into `base` the session is re-checked and can be merged into `dev`

#### Scenario: Other check failing
- **WHEN** the bids-validator check fails on the session
- **THEN** use as pilot fails and `pilot` is unchanged
