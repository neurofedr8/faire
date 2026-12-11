# Design

## Context

A dataset may have two `collection` distributions at different locations; `faire run` pushes what each wants and requires every output to be in one of them. The DMP template's release distribution already excludes tagged content. git-annex copies metadata to the new content when a tagged file is modified and added again.

## Goals / Non-Goals

**Goals:** undefaced images never reach the open store.

**Non-Goals:** see the proposal.

## Decisions

- **The tools manage the tag**, not faire: they know which files show a face.
- **Order inside each tool:** conversion adds the file to the annex, then tags it. Defacing adds the defaced file, then removes the tag. Removing it before adding would untag the undefaced content.
- **A tool fails when it cannot tag**, so the run publishes nothing.
- **Exact opposite `wanted` expressions**, so every file has one store.

| Dataset | Sensitive store | Open store |
|---|---|---|
| streams | `anything` | - |
| `rawbids` | `metadata=distribution-restrictions=*` (`collection`) | `not metadata=distribution-restrictions=*` (`collection`, `accepted`) |
| derivatives | - | `anything` |

## Risks / Trade-offs

- [An untagged undefaced image goes to the open store] → the conversion tags every output that can show a face (anat; check fmap); task 3.1 checks the open store.
- [An image the defacing skips stays tagged] → it stays out of the open store; jobs needing it fail visibly.
- [Defacing reports may show faces and are uploaded as CI artifacts] → task 2.2 checks them.
- [`scans.tsv` is tagged by `heudiconv` and stays restricted, so derivative rules that read the whole session folder cannot get it] → until its dates are anonymized and the tag lifted (a separate change), narrow their inputs.
- [Existing studies keep undefaced content in their only store] → documented; not migrated.
