# Design

## Context

RIA remotes get a git-only `<name>-git` sibling (`remotes.history_mirror`), pushed by `push_history` after the content. S3 has no RIA store: the only way to hold git there is the `datalad-annex::` remote helper, which stores a bundle of the repository as keys of a git-annex special remote. `release` already uses it at the `access_url`, with content under `annex/` because git-annex allows one special remote per prefix.

## Goals / Non-Goals

**Goals:** the same redundancy as RIA, with the same failure behaviour.
**Non-Goals:** see the proposal.

## Decisions

- **Prefix `<fileprefix>git/`**, built with `s3_subprefix(url, "git")`: the content remote keeps the `fileprefix` and the history is a separate prefix, hence its own special remote. For stream instances it follows the instance prefix. Alternative: history at the `fileprefix` and content under `annex/`, as for release; rejected, it would move existing content.
- **Reuse `history_mirror`**: for an S3 URL it adds a `<name>-git` remote with that URL, `annex-ignore=true` and no encryption (as the content remote), and `push_history` pushes to it unchanged. Alternative: a new push path; rejected, one flow is simpler.
- **Credentials** are the same as for S3 content (`EVERY_TRANSFER`), so no new check is needed.

## Risks / Trade-offs

- Every push uploads the full bundle: cost grows with history, so this is a backup, not a collaboration remote.
- No locking: two simultaneous syncs to one dataset can overwrite each other. Syncs of a dataset are already serialised per branch by the CI, to be confirmed in the integration task.
- Bucket policies that deny listing or overwrite can make the copy fail; this only warns.
