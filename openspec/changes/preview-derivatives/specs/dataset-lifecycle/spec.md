# Spec Delta

## ADDED Requirements

### Requirement: Preview sessions
For a preview dataset, `update` SHALL also open `convert/<sample>` (or `convert-pilot/<sample>`) for each open session branch of a source, and on each of its session branches SHALL point the source at the source's session head while that session is open, else at the source's `dev` head as `base` records it. When a source's session is closed without its sample reaching the source's `dev` or `pilot`, `update` SHALL delete the preview session branch and close its pull request.

#### Scenario: Session under review
- **WHEN** `bids` branch `convert/sub-01_ses-01` settles and `mriqc` is a preview dataset
- **THEN** `mriqc` has `convert/sub-01_ses-01` with a draft pull request, its `sourcedata/bids` at that `bids` branch head, and its tasks run

#### Scenario: Source session reworked
- **WHEN** the `bids` session gets new commits and settles again
- **THEN** the `mriqc` pointer moves to the new head and the tasks whose inputs changed are due

#### Scenario: Source session merged unchanged
- **WHEN** the `bids` session is merged into `dev`
- **THEN** the `mriqc` session points at `bids` `dev`, no task is due, and it can be merged

#### Scenario: Source session abandoned
- **WHEN** the `bids` session branch is deleted unmerged
- **THEN** the `mriqc` session branch is deleted and its pull request closed

### Requirement: Preview merge gate
A preview session SHALL NOT be merged while a source pointer is not an ancestor of the source's `dev` (or `pilot` for a pilot session); the completeness check SHALL fail and name the source.

#### Scenario: Source not merged
- **WHEN** `faire merge` runs on the `mriqc` session before the `bids` session is merged
- **THEN** it fails, naming `bids` as awaiting merge

## MODIFIED Requirements

### Requirement: Downstream update
A push to `dev` of a stream or a session merge into `dev` SHALL start `update` on `base` of every dataset derived from it; a push to `base` SHALL start its own; a session branch with no task due SHALL start `update` of its preview datasets. `update` SHALL commit the source pointers at their sources' `dev` heads on `base`, recomputing them on the latest `base` when another update pushed first, then merge `base` into `dev`, `pilot` and every open session branch, and open sessions. On a preview session branch, a conflict on a source pointer SHALL be resolved to the pointer the session's source state requires.

#### Scenario: New session
- **WHEN** session `sub-01 ses-001` is indexed in `dicoms`
- **THEN** `bids` `base` points at the new `dicoms` commit, and `bids` has branch `convert/sub-01_ses-001` and a draft pull request

#### Scenario: Late stream
- **WHEN** physio is indexed while two `bids` branches have `physio` pending
- **THEN** `base` is merged into both, which then see the new physio files

#### Scenario: Rule fixed
- **WHEN** a rule's command is changed on `base`
- **THEN** `update` merges the change into every open session branch

#### Scenario: Settled session
- **WHEN** a `bids` session branch has no task due
- **THEN** its pipeline triggers `update` of `mriqc` (preview) and not of `fmriprep`
