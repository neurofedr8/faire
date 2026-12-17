# Design

## Context

`heudiconv` commits a session's `scans.tsv` with real `acq_time` values, annexed and tagged `distribution-restrictions`; the tag keeps that content in the sensitive store. Sessions of one participant are converted on separate `convert/*` branches, merged into `dev` after review. Commit dates are fake, so they do not order commits across branches. See `restricted-content` for how a tag lifted after adding the new content sends it to the open store only.

## Goals / Non-Goals

**Goals:** every session of a participant dated relative to the same origin, whatever the order of arrival, without storing the real date anywhere new.

**Non-Goals:** see the proposal.

## Decisions

- **Origin: the earliest `acq_time` of the first anonymized session's original `scans.tsv`**, found in git history. The earlier, tagged version stays in the sensitive store and is read from there.
- **Finding the first anonymized session:** the tool fetches all branches of the participant's sessions (unshallow), reads each session's anonymized `scans.tsv` and takes the one whose earliest date is `1800-01-01`. Commit order is not used. When none exists, the session in hand is the first and its own earliest date is the origin.
- **Shift by days, keep the time of day**: `1800-01-01 + (date - origin date)`. `n/a` entries stay. A session before the origin yields dates before 1800.
- **The rule is a secondary rule** (`faire-sourcedata = .`) after `heudiconv`, like the defacing; rewrite in place, `git annex add` the file, then remove the tag.
- **Other rules that add rows to `scans.tsv` run before it** (`faire-after`).
- **Idempotent**: a file whose dates are all before 1900 counts as anonymized (real scans are later); the tool then takes the latest version in history that holds real dates, so a rerun gives the same dates and rows added by other rules are kept.
- **Fields holding a date** (read on a real converted session, task 1.1): only `acq_time` in `scans.tsv` (`YYYY-MM-DDThh:mm:ss.ffffff`). The sidecars hold the time of day only (`AcquisitionTime`, `hh:mm:ss.ffffff`), no date, so the scope stays `scans.tsv`. `sessions.tsv` holds the session id and the age, `participants.tsv` no date. Sidecars written by other scanners or converter versions (`AcquisitionDateTime`) are not covered by this check.

## Risks / Trade-offs

- [Two sessions of a new participant anonymized at the same time both take their own origin] → documented; the dates of one are then unrelated to the other's.
- [A session acquired the same day as the origin session also has an earliest date of `1800-01-01`] → harmless: the same origin date.
- [Time of day and intervals between sessions remain] → intended: relative dates are the goal.
- [The tool fetches every branch of the repository] → only the participant's session files are read.
- [Sidecars may hold dates] → task 1.1 checks real sidecars before the tool's scope is final.
