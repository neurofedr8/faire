# Design

## Context

`Distribution.stage` is one string, from an enum in `faire-profile-1.json`. Remotes are named `<stage>-<title>` by `remotes.specs`. `tasks.publish` finds collection remotes by the `collection-` prefix, pushes content to them, then pushes history and the `git-annex` branch to `origin`, a forge that holds no content. Indexing already fails without a collection remote. Validation compares S3 locations across datasets only.

## Goals / Non-Goals

**Goals:** no pushed commit references content held nowhere; one remote per physical location of a dataset.

**Non-Goals:** checking `wanted` expressions against rule outputs at validation time (outputs are only known at run time); migrating remotes of existing datasets.

## Decisions

- **`stage` is a string or a non-empty list of unique stages.** The schema accepts both, so existing ma-DMPs stay valid. `plan.Distribution` holds `stages: tuple[str, ...]`, and `stage == x` filters become `x in stages`. Alternative: one distribution per stage referencing a shared storage entry. That adds an indirection the base standard doesn't have.
- **A multi-stage remote is named after its earliest stage** (collection, accepted, release order). A `collection`+`accepted` distribution is `collection-<title>`, so `publish` and existing single-stage remote names are unchanged. Alternative: names without a stage. That would rename every existing remote.
- **`release` stays alone.** Release remotes carry history (RIA, S3 deposit, plain siblings); early-stage remotes carry content only, with history on the platform. One remote can't be both.
- **The run check uses git-annex location tracking, after the content push and before the history push.** Annexed files changed between `origin/<branch>` and `HEAD` must be in at least one collection remote (`git annex find --not --in` per remote, through `ds.repo`). With no collection remote, every such file fails. Checking the outcome rather than predicting it covers both missing storage and a narrow `wanted`, and also a failed transfer.
- **Same location within a dataset**: equal `access_url` after stripping a trailing `/`, or equal S3 host, bucket and `fileprefix`. Stream instances derive their locations from the stream's URLs, so checking per dataset covers them. RIA stores keep datasets apart by identifier, so one RIA URL across datasets stays allowed.
- **Collection storage is required for streams and datasets with sources.** The superdataset and source-less datasets get no CI outputs.

## Risks / Trade-offs

- [Existing ma-DMPs without collection storage fail validation] → the message names the dataset; `docs/profile.md` states the rule.
- [A failed run leaves its outputs in the discarded CI clone] → the job fails and the platform is unchanged, so the task stays due and reruns once the plan is fixed.
- [One more git-annex call per run] → one call per collection remote, limited to the changed files.
