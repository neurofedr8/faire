# Tasks

## 1. Conversion collection and rules

- [ ] 1.1 Check `bids-containers@dev` for real images at the paths the `bids` rules use (`heudiconv.sif`, `phys2bids.sif`, `mieeg2bids.sif`, `beh2bids.sif`, `skullduggery.sif`) and `scripts/singularity_cmd`; get the missing ones built in that repository (verify: `datalad get` of each image succeeds from a fresh clone)
- [ ] 1.2 Make the production rules fit faire's rule contract (one session per call from `{inputs}`, outputs only within the rule's output patterns, no commits of their own): heudiconv wrapper (`src/heudiconv/convert.py`, takes one `--input-path` and commits through heudiconv/DataLad), phys2bids heuristic path (`src/phys2bids/heuristics.py` does not exist), `mieeg2bids --regex` against the input paths, the `\d` that makes the rendered `.datalad/config` unparsable (verify: `faire init` of the test ma-DMP succeeds, and group 3's test gets past each rule)
- [ ] 1.3 Add the default behavioral script `src/beh2bids/beh_to_bids.py` to the collection (session logs to `func/*_events.tsv` next to a BOLD run of the same task, else `beh/*_beh.tsv`), and make it the `beh_script` default in faire-bids (verify: it converts the generated logs by hand)

## 2. Sample data and test ma-DMP (faire-bids `tests/`)

- [x] 2.1 Fixtures generating one session (`sub-01_ses-01`) per stream: DICOM T1w and short BOLD with the instrument header fields, phys2bids text recording, BrainVision EEG, csv task log (verify: a unit test checks the shared heuristic returns the expected instrument, entities and place for each)
- [x] 2.2 Fixture rewriting `madmp.json` as in design.md (templates at the checkout's HEAD, covered streams only, `file://` storage, test answers for heuristics and scripts, matching instrument ids) (verify: `faire validate` passes on it)
- [ ] 2.3 Reshape the sample data for the production heuristics: a committed Siemens phantom session (T1w, short rest BOLD; `PatientName` `sub-01_ses-01`; instrument headers set to the test instrument id) replacing the generated DICOMs, BOLD and physio as task `rest`, EEG as FIF laid out for the `mieeg2bids` regex; the test ma-DMP sets only `beh_script` and the emptied streams (verify: `test_heuristic.py` passes on the new data)

## 3. Conversion test

- [ ] 3.1 Test: `faire init` on the fake platform, `faire index` per stream into its instance, `faire run --task update` on `rawbids` `base` (verify: branch `convert/subject-01_session-01` exists)
- [ ] 3.2 Test continues: on the session branch, planned tasks wave after wave in `after` order, `faire status`, then `faire test --stage collection`; assert heudiconv ran first, the expected `anat`, `func` (bold, physio, events), `eeg` and `beh` files, and that every check passes; a failing task names its rule (verify: the test passes locally with Apptainer, and fails naming `phys2bids` when its output glob is broken by hand)
- [ ] 3.3 Skip the test when Apptainer is not available (verify: `pytest` without Apptainer reports it skipped)

## 4. CI and docs

- [ ] 4.1 CI job in faire-bids on an Apptainer runner, caching the collection's annexed images (verify: the job passes on a pushed branch)
- [ ] 4.2 faire-bids `README.md`: a Testing section (what runs, Apptainer and network requirements, how to run locally) (verify: the documented command runs as written)
