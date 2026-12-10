# Design

## Context

`faire` already renders pinned copier templates (`templates.py`), and `faire-bids` selects one by `kind`. copier (>=9.19.1) offers checkbox questions, choices computed from earlier answers, conditions and validators, and exposes the template's source and commit to the template.

## Goals / Non-Goals

**Goals:** one short questionnaire producing a plan `faire init` accepts; faire stays domain-agnostic.

**Non-Goals:** see the proposal. Per-dataset overrides are edits of the JSON.

## Decisions

- **The plan is a rendered template, not built in Python.** `bootstrap` renders `kind=dmp` into a temporary directory and keeps only `dmp.json`. A builder in faire would need BIDS knowledge. The template has no answers file.
- **Why a command, not just `copier copy`:** it validates, supplies the creation time (copier templates have no clock without an unsafe extension) and leaves one file.
- **The template pins itself.** Every dataset gets the repository as given on the command line, and as version the tag copier resolved, else the commit hash.
- **An invalid result is still written**, with the violations reported and a non-zero exit, so the answers are not lost.
- **copier's inline prompts**, not ncurses: no new code or dependency; no going back to an earlier answer.

### `faire-bids` questions

| Question | Notes |
|---|---|
| title, contact name, e-mail, ORCID | |
| streams | checkbox of the six stream kinds, with their usual identifiers |
| instruments, one question per chosen stream | `id@site, ...` |
| MRI data (with DICOMs) | anat, func, dwi |
| session sets | checkbox of stream combinations; preselected: each stream with `beh` and `beh` alone, or each stream alone without `beh`; every stream must be in a set |
| derivatives | checkbox, only those supported, all preselected (below) |
| local storage | one RIA URL shared by all datasets (RIA separates them by dataset id) |
| public release | none, Hugging Face (organisation, name prefix) or S3 (host, bucket) |

| MRI data | Derivatives offered |
|---|---|
| anat | smriprep, mriqc |
| anat + func | also fmriprep |
| anat + dwi | also qsiprep, qsirecon |
| func or dwi without anat | mriqc |

Always included: `bids`, its sources and `*_stream` answers matching the chosen streams, and the study dataset. `mriqc` is a preview dataset; qsirecon needs qsiprep and smriprep (its FreeSurfer outputs).

Distributions: streams get local storage for `collection`; `bids` and derivatives for `collection` and `accepted`. With a public release, `bids`, derivatives and the study dataset also get a `release` distribution at their own location (`<org>/<prefix>.<id>`, the study dataset `<org>/<prefix>`; S3 `fileprefix=<prefix>/<id>/`), with `wanted` excluding restricted files. Streams never do.

## Risks / Trade-offs

- [Combinations grow fast: 63 for six streams] → real studies use few streams; edit the JSON otherwise.
- [A template given as a local path is pinned to a path others cannot reach, and uncommitted changes are rendered] → document: use the repository URL.
- [`bids` assumed DICOMs] → its heudiconv and defacing rules are rendered only with a DICOM stream.
