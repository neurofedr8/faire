# Design

**Applicability at plan time.** `faire plan` already reads the branch's checks; it now drops those that do not apply and lists them with the reason on stderr (the JSON task list on stdout is unchanged). The rendered pipeline then shows exactly what gated the merge: no green job stands for a check that did not run. `faire test` applies the same rule, so local runs match CI. Input patterns are globbed after installing the subdatasets they reach, as `run_checks` does for retrieval; a check without `faire-input` always applies. Studies that never use a modality should rather not render its check: templates keep their copier conditions for that.

**Generated branch.** Regenerating in place would erase manual edits. `gen/<entry>` holds only the entry's output, one commit per changed run, each on top of the previous; the first starts from `base`, so the histories are related. Merging it into `propose/<entry>` is a three-way merge whose base is the previous generated commit once a proposal reached `base`: only what the new pilot changed is applied, and edits on `base` or on the proposal branch survive unless they touch the same lines. The proposal branch is never force-pushed, so the pull request keeps its edits and discussion; after it is merged and deleted, the next run starts it again from `base`. This needs a deterministic tool (stable key order and formatting); forbids is to be checked for that. Outputs are expected to be small text files kept in git: annexed content is not pushed with the generated commit.

**Which checks a proposal configures.** A check is config-dependent when one of its `faire-config` paths is, or is under, a `faire-propose` path of an entry of the same dataset. Those checks are advisory on `convert-pilot/*` (a pilot is what brings a new protocol) and are left out of the use-as-pilot gate.

**Use as pilot.** Offered only in datasets with proposal entries. A manual job in the settled session pipeline, next to the waiver jobs; it needs the jobs of the other blocking checks. It reuses `merge_session` towards `pilot` without approval and without deleting the branch, with a `faire-pilot-by` trailer. The session's data then reaches both `pilot` and later `dev`; `pilot` is still never merged into `dev`. The sample has run records on `pilot`, but sessions of non-pilot samples are opened against `dev`, so none is opened again. Running it again after rework merges the new head, and the proposal follows.

**Protection.** `gen/*` is protected with push for maintainers (faire's identity), no merge. `propose/*` is not protected, so reviewers push edits; it reaches `base` only through its pull request, like template updates.

**Pilot pipeline.** The code plans nothing on `pilot` while the spec lists distributions and triggers; pilots do not cascade, so the spec is aligned with the code and the proposal job added.

## Open questions

- Should a proposal entry run with an image (a container entry, as written) or any command? Entries are container entries elsewhere; kept so.
- Several proposal entries writing overlapping paths are refused by validation of the dataset config, not handled.
