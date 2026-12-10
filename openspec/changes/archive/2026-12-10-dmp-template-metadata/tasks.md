# Tasks

## 1. Render context

- [x] 1.1 Parse `meta` per dataset in `plan.py` and add it to `templates.context` (design mapping); verify unit tests cover a full plan, an empty one, merged authors without duplicates, the description fallback and external sources
- [x] 1.2 Verify an init test: `meta` is absent from the answers file, and a changed contact leaves the README as is with no reported difference
- [x] 1.3 Document the `meta` keys and the fallback idiom in `templates/base/TEMPLATE.md`; verify its examples render in a test with an empty `meta`

## 2. Reference templates

- [x] 2.1 Fill contact and description in the `base`, `standard`, `derivative` and `superdataset` READMEs (`superdataset/README.md` becomes `.jinja`); verify `tests/test_reference_templates.py` checks the contact and the TODO line

## 3. faire-bids (separate repository)

- [x] 3.1 Use `meta` in the `bids` and `bids-study` `dataset_description.json` (`Authors`, `License`, `Funding`, `SourceDatasets`, omitted when empty except `Authors`) and READMEs (contact, description); verify rendered JSON parses with full and empty `meta`
- [x] 3.2 Escape `title` with `tojson` in those JSON files and pass `meta` in the repository's test renders; verify a title containing quotes renders valid JSON and its tests pass
