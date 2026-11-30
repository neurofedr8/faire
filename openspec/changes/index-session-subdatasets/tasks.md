# Tasks

## 1. Profile

- [ ] 1.1 Validate `faire.sample_subdatasets` (streams only, RIA or no collection distribution); verify with tests for each scenario of the `madmp-profile` delta
- [ ] 1.2 Document it in `docs/profile.md`; verify the example validates

## 2. State through nested subdatasets

- [ ] 2.1 `match` accepts a directory pattern (already in `state.py`, with tests); `present`, `fingerprint`, `ensure_subdatasets` recurse into subdatasets of subdatasets; verify with a test on a session subdataset inside an instance

## 3. Indexing

- [ ] 3.1 Create the session subdataset, save files in it, register it in the instance with the item trailers; adding to an existing sample; verify with the first two scenarios of `data-indexing`
- [ ] 3.2 Platform repository and RIA sibling of the subdataset, publication in the order of the delta; verify with the fake platform and a `ria+file://` store (subdataset content and history present before the instance's push; failure leaves the instance unchanged)

## 4. faire-bids

- [ ] 4.1 `dicom-stream` opts in (madmp example), heudiconv rule input ends at the session folder; verify with `FAIRE_BIDS_TEST_STREAMS=dicoms` in `tests/test_conversion.py`
