# Tasks

## 1. Settings

- [x] 1.1 Read `faire.index.subdatasets` / `faire.index.archive` from the instance's `.datalad/config`, `--[no-]subdataset` / `--[no-]archive` override; verify with the `Index settings` scenarios
- [x] 1.2 Document both in `docs/lifecycle.md` (and `git-annex-remote-archivist` in `FAIRE_IMAGE`)

## 2. State through nested subdatasets

- [x] 2.1 `present`, `fingerprint`, `ensure_subdatasets` recurse into subdatasets of subdatasets; verify with a test on a sample subdataset inside an instance

## 3. Sample subdatasets

- [x] 3.1 Create the sample subdataset, save files in it, register it with the item trailers; add to an existing one; fail on a layout mismatch; verify with the `Sample subdatasets` scenarios
- [x] 3.2 Platform repository in `<instance>-samples/`, skipped by `Project._inventory`; verify with the fake platform
- [x] 3.3 Own location per collection remote (RIA, S3 prefix, plain subfolder; others fail), publication order; verify with `ria+file://` and plain stores (subdataset content and history present before the instance's push; failure leaves the instance unchanged)

## 4. Sample archives

- [x] 4.1 Reproducible tar per sample, `archivist` remote (group `faire-archive`), member URLs and presence; refuse extending an archived sample; verify with the `Sample archives` scenarios, with and without subdatasets
- [x] 4.2 Enforced `wanted` in `remotes` (creation and `status`), used by index and sync; verify only tars reach a collection and a later-stage remote

## 5. faire-bids

- [x] 5.1 `dicom-stream` template sets both settings, heudiconv rule input ends at the session folder; verify with `FAIRE_BIDS_TEST_STREAMS=dicoms` in `tests/test_conversion.py`
