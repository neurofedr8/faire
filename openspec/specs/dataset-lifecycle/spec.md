# dataset-lifecycle Specification

## Purpose

Defines how data moves through branches and stages: one reviewed pull request per session, completeness tracked per stream, cascade to derived datasets, and study-wide release.

## Requirements

### Requirement: Branches and stages
Streams SHALL have a single `dev` branch. Standard and derived datasets SHALL use `base` for source pointers and configuration (template content, rules, checks), `dev` for accepted data, `pilot` for pilot data (never merged into `dev`), and `convert/<sample>` or `convert-pilot/<sample>`, started from `base`, for sessions under review. The superdataset SHALL use `dev`, `rel/<version>` and `main`.

#### Scenario: Pilot isolation
- **WHEN** a sample marked pilot is converted
- **THEN** its branch `convert-pilot/<sample>` starts from `base` and targets `pilot`, and `dev` is unchanged

#### Scenario: Session diff
- **WHEN** a session pull request is opened
- **THEN** its changes against `dev` are only that sample's outputs and status

### Requirement: Stages
Stage `collection` SHALL cover stream `dev` and session branches, `accepted` the `dev` branches of standard, derived and superdataset, and `release` the `rel/*` branches of the superdataset.

#### Scenario: Accepted superdataset
- **WHEN** the superdataset declares an `accepted` distribution
- **THEN** its `dev` is synced there

### Requirement: Downstream update
A push to `dev` of a stream or a session merge into `dev` SHALL start `update` on `base` of every dataset derived from it; a push to `base` SHALL start its own; a session branch with no task due SHALL start `update` of its preview datasets. `update` SHALL commit the source pointers at their sources' `dev` heads on `base`, recomputing them on the latest `base` when another update pushed first, then merge `base` into `dev`, `pilot` and every open session branch, and open sessions. On a preview session branch, a conflict on a source pointer SHALL be resolved to the pointer the session's source state requires.

A source whose origin holds another dataset than the one registered in `.gitmodules` (another DataLad id) SHALL stop `update` with an error naming it, whatever commit `base` records. `update --adopt-source <path>` SHALL instead register the id origin holds and point `base` at its `dev`. A recorded commit that origin lacks for the same dataset SHALL not stop `update`: its pointer is replaced by `dev`.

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

### Requirement: Session opening
`update` SHALL open `convert/<sample>`, or `convert-pilot/<sample>` for a sample indexed as pilot, with a draft pull request, for each sample of a primary source having no run record on its target branch and no open branch.

#### Scenario: Already converted
- **WHEN** a sample's session was merged into `dev`
- **THEN** no branch is opened for it again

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

### Requirement: Preview merge gate
A preview session SHALL NOT be merged while a source pointer is not an ancestor of the source's `dev` (or `pilot` for a pilot session); the completeness check SHALL fail and name the source.

#### Scenario: Source not merged
- **WHEN** `faire merge` runs on the `mriqc` session before the `bids` session is merged
- **THEN** it fails, naming `bids` as awaiting merge

### Requirement: Reviewer waiver
`faire mark --sample <entities> <stream>=missing` SHALL set `partial` when converted output for the stream exists and `missing` otherwise, commit it to the session branch recording who marked it, and SHALL pass the output patterns of waived streams to checks so they treat those files as optional. A waived stream counts among the streams of the session. It SHALL be runnable as a manual CI job, by a comment command where the platform supports it, and from the command line.

#### Scenario: Partial physio
- **WHEN** physio exists for two of three runs and the reviewer marks it missing
- **THEN** the status becomes `partial` and completeness passes with a warning

#### Scenario: Marking completes a set
- **WHEN** a session has `dicoms` converted, `[dicoms, physio]` is a set, and the reviewer marks `physio` missing
- **THEN** the session matches the set and completeness passes with a warning

### Requirement: Human approval
Sessions SHALL be merged only by `faire merge`, never through the platform. On a session branch, `faire merge` without `--pilot` SHALL refuse unless the session pull request has one human approval and the blocking checks passed on the commit being merged, which SHALL still be the head of the session branch; otherwise it SHALL merge the branch into its target with a merge commit, following the dataset's date settings, push it and delete the session branch. The pull request is then reported merged by the platform.

#### Scenario: Checks pass
- **WHEN** all blocking checks pass and nobody approved
- **THEN** `faire merge` fails and the target branch is unchanged

#### Scenario: Approved
- **WHEN** the pull request is approved and its blocking checks passed
- **THEN** the target branch has a merge commit of the session and the pull request is reported merged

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

### Requirement: Release branch
`faire release` on `rel/<version>` of the superdataset SHALL bump every subdataset pointer to its dataset's `dev` head, then fail if any `sourcedata/` pointer is not an ancestor of the commit referenced for its source, and report derived datasets missing sessions of their sources.

#### Scenario: Lagging derivative
- **WHEN** `fmriprep` points at an older `bids` commit that is an ancestor of the released one
- **THEN** the release proceeds and reports the sessions `fmriprep` lacks

#### Scenario: Diverged pointer
- **WHEN** a `sourcedata/` pointer is not an ancestor of its source's released commit
- **THEN** the release fails before any push, naming the dataset

### Requirement: Release checks before publication
After the consistency checks, the release SHALL run checks of stage `release`, then fulfil `release` distributions, then fail unless every referenced commit and its wanted content is present on every release remote. Nothing SHALL be pushed to release remotes before the release checks pass.

#### Scenario: Security check fails
- **WHEN** a blocking release-stage check fails
- **THEN** no content is pushed to any release remote

### Requirement: Tag when reachable
Merging `rel/<version>` into `main` with human approval SHALL tag the superdataset and each dataset at its referenced commit with the version and push the tags. No tag SHALL exist before the reachability check passed.

#### Scenario: Release complete
- **WHEN** the release pull request is merged
- **THEN** tag `<version>` exists on the superdataset and on every dataset it references

### Requirement: Date check before release
For each dataset of the release whose configuration enables fake dates, the superdataset included, `faire release` SHALL run `datalad check-dates` on the released commit and fail before any push if it reports a date.

#### Scenario: Real-dated commit
- **WHEN** a fake-dated dataset contains a commit made with the real date
- **THEN** the release fails before any push, naming the dataset and the commit

#### Scenario: Real dates allowed
- **WHEN** a fake-dated dataset contains a commit made with the real date and `faire release` runs with `--allow-real-dates` (or `FAIRE_ALLOW_REAL_DATES` set)
- **THEN** the release proceeds and reports each date as a warning
