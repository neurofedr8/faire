# Tasks

## 1. Check applicability

- [x] 1.1 `faire-config` and check `faire-input` in `rules.py`; applicability in `tasks.pipeline` and `run_checks`, reported with the reason; verify "Configuration absent" and "Inputs absent"

## 2. Proposal entries

- [x] 2.1 `faire-propose` entries in `rules.py`; overlapping paths refused
- [x] 2.2 `faire propose`: run on `pilot`, refuse writes outside the declared paths; verify "Out of bounds"
- [x] 2.3 `gen/<entry>` commit, merge into `propose/<entry>`, draft pull request on `base`; verify "First pilot", "Output unchanged", "Manual edit kept", "Conflicting edit"
- [x] 2.4 `pipeline` on `pilot` plans `faire propose` (both renderers); verify "Pilot push"
- [x] 2.5 Protection of `gen/*` in `project.py`

## 3. Use as pilot

- [x] 3.1 Config-dependent checks advisory on `convert-pilot/*`; verify "Pilot session"
- [x] 3.2 `faire merge --pilot` (no approval, branch kept, trailer); manual job needing the other blocking checks (both renderers); verify "Other check failing"
- [x] 3.3 End to end on the fake platform; verify "New scanner without a pilot"

## 4. Docs

- [x] 4.1 `docs/lifecycle.md` (proposals, use as pilot) and the rules documentation (`faire-config`, `faire-input` on checks, `faire-propose`)
