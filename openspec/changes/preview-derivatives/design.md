# Design

**Opt-in per dataset.** `faire.preview: true` on the derived dataset (the `Dataset` of the plan gains `preview`). A QC dataset wants every session under review; fMRIPrep does not need it. The option applies to all sources of the dataset.

**Trigger on a settled session.** A source session pipeline that has no task due (the one rendering checks and the manual merge) adds trigger jobs for the `base` of its preview datasets, as `dev` does for all derived datasets. Triggering on every task push would run QC on half-converted sessions. `cli.plan` computes the preview targets from the plan, like `downstream` today. `update` is idempotent, so a settled pipeline re-run (after a `faire mark`) only re-checks pointers.

**What a preview sees.** Settling is the only cross-dataset ordering: a source session settles after every due task ran, in-place rules such as defacing included, so a preview never reads a half-processed session and names no rule of its source (`faire-after` stays within a dataset). Each later settle (a late stream converted, a rule fixed during review) triggers again; preview tasks are due only when their own inputs' content changed, so a late physio stream does not re-run MRIQC. Previews do not wait for pending streams. A finer, per-rule trigger (`faire-after = bids:deface`) is left out: it ties a dataset to its source's rule names, and settling costs only the remaining tasks' time.

**Open sessions of a source.** `update` lists `convert/*` and `convert-pilot/*` on the source subdataset's `origin` (the source's repository). The preview dataset opens a session for each one it lacks, from `base`, with the same name; existing session opening from samples on `dev` is unchanged.

**Pointer of a preview session.** For each source and each own session branch:
- source session open: the source's session head (`bump_source` with `ref="convert/<label>"`);
- otherwise, if the last pointer is an ancestor of the source's `dev` (`pilot`): the pointer `base` records, which arrives by the base merge;
- otherwise: the session was abandoned; delete the branch and close the pull request (platform adapter gains `close_pull_request`).

The commit is `faire: preview sources`, pushed without CI skip so the session's tasks run.

**Base merge conflicts.** `base` moves source pointers to `dev`; a preview session moved the same gitlinks. The merge conflicts on gitlinks only; `_merge_base_into` resolves each conflicting source gitlink to the pointer the rule above requires (`update-index --cacheinfo 160000`) and commits. A conflict on any other path still fails as today.

**Results kept after the source merge.** Tasks are due on the fingerprint of their inputs' content. When the source session merges unchanged, the sample's files at `dev` equal those at the session head, so nothing is due and the QC results committed during review remain. Changes made during review make the touched tasks due again.

**Merge gate.** Completeness of a preview session also fails while a source pointer is not an ancestor of the source's `dev` (`pilot`), reporting `awaiting merge of <source>`. Human approval of the preview session is still required.

**Not cascading.** Preview sessions trigger nothing; datasets derived from a preview dataset are updated from its `dev` as today.

## Complexity

Medium. The data model does not change: a preview session is an ordinary session whose source pointer is on another branch, and due-task detection already works on content.

| Part | Size | Risk |
|---|---|---|
| Profile option, schema, validation, `Plan` field | small | low |
| Triggers from settled sessions (`tasks.pipeline`, `cli.plan`, both renderers) | small | low |
| Opening from source sessions, pointer rule, closing abandoned sessions (`lifecycle.update`, platform `close_pull_request`) | medium | medium: ordering when the source merges between two updates |
| Gitlink conflict resolution in the base merge | small code | medium: the one place where a merge is resolved automatically |
| Merge gate in completeness | small | low |
| Tests with the fake platform: two datasets, source session open, reworked, merged, abandoned | largest part | |

Roughly 250 to 350 lines of code and a similar amount of tests. CI cost grows: QC runs once per settled state of each session under review.

## Open questions

- Should a preview session merge itself once its source session merged and nothing is due, without a second human approval? The current rule requires approval for every merge; QC results may not need a separate review.
- Should the source session wait for its preview results (a check reading the preview session's status), or stay informational? This change keeps it informational.
