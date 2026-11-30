# Design

## Context

The `bids` template's rules read from the `bids-containers` collection (`collection.tools`, revision `dev`): images under `code/containers/images/`, and production heuristics and scripts under `code/containers/src/<tool>/`, written into the rule commands (only `beh_script` is still an answer). faire2's `test_e2e.py` drives faire's own toy templates; nothing drives faire-bids.

## Goals / Non-Goals

**Goals:** real tool calls checked on tiny data; the same commands a study's CI runs; runtime dominated by the cached image download.

**Non-Goals:** testing faire itself (faire2 does); MRS, eye-tracking and derivatives; several sessions, pilots or waivers.

## Decisions

- **Production rules as they are.** The test sets no heuristic or script answer except `beh_script` (there is no production behavioral script yet; its default becomes one in the collection, `src/beh2bids/beh_to_bids.py`). The test therefore checks exactly what a study runs, including the collection URL, revision, image paths and commands. Alternative: a `test/` profile of heuristics written for synthetic data, rejected: it would not check the production heuristics.
- **Commands, not a CI emulator.** In order: `faire init` on the fake platform; `faire index <instance clone> <dir>` per stream; on `rawbids`, `faire run --task update` on `base`, then on `convert/subject-01_session-01` the planned tasks wave after wave (`faire plan`, `faire run --task` in `after` order, `faire status`) and `faire test --stage collection`. A failing task names its rule. Alternative: reuse the `CI` class of faire2's tests, which is not part of the package; deferred until downstream pipelines are tested.
- **Test ma-DMP from the example.** A fixture loads `madmp.json` and: points every template at the checkout under test (local path, HEAD); keeps `study`, `dicoms`, `physio`, `ephys`, `beh`, `bids`; empties `eyetrack_stream` and `mrs_stream` and drops their sources; sets storage to `ria+file://` under the test's temporary directory; sets instrument ids to what the sample data yields. `faire validate` runs on it first, so the example stays valid.
- **Sample data.** One subject, one session, shaped for the production heuristics. DICOM: a real Siemens phantom session (T1w and a short BOLD run; the production heuristic reads Siemens private headers, so DICOMs cannot be generated), committed to faire-bids with `PatientName` set to `sub-01_ses-01` (subject and session come from it) and `ManufacturerModelName`/`DeviceSerialNumber` as the ma-DMP's instrument id. Physio: a generated text recording (the production heuristic names any recording `task-rest_run-1`, so the BOLD run is a rest run). Ephys: a generated FIF recording laid out for the `mieeg2bids` `--regex`. Beh: a generated CSV log.
- **CI.** One faire-bids job on an Apptainer runner, caching the collection's annexed images between runs; marked so it is skipped where Apptainer is absent.

## Risks / Trade-offs

- [Images in `bids-containers@dev` are still placeholders] → the first task checks them; filling them in is done in that repository before the test can pass.
- [Production scripts do not fit faire's rule contract yet: the heudiconv wrapper takes one input path and commits itself, the phys2bids heuristic path does not exist, the `mieeg2bids` regex does not match the input paths, a `\d` in the config breaks git config parsing] → fixed in the template and collection before the test can pass; the test is what shows each is fixed.
- [Phantom DICOMs make the repository heavy] → a phantom with few slices and volumes, a few MB, committed once.
- [Network dependency on `git.cpipstudy.org`] → the job needs read access; the image cache limits traffic.
