# Tasks

## 1. Profile

- [x] 1.1 Validate `faire.session_sets` and default it to every stream; verify with a test for each scenario of the `madmp-profile` delta
- [x] 1.2 Document it in `docs/profile.md`; add the sets to the example `madmp.json` and verify it validates

## 2. Lifecycle

- [x] 2.1 `compute` and status columns for the session's streams only; `mark` accepts a stream of a set that contains the session's streams; verify with the scenarios of the `dataset-lifecycle` delta
- [x] 2.2 `completeness` matches the session's streams to a set and reports the candidates; verify with a missing stream, a stray stream and a waived stream
- [x] 2.3 Document in `docs/lifecycle.md`

## 3. faire-bids

- [x] 3.1 `study_dmp` restricts the sets to the streams under test; the two-session run of `tests/test_conversion.py` (`dicoms,ephys`) passes `completeness`; verify it, and the same-session run once `STREAM_SESSION["ephys"]` is `01`
