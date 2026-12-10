# Design

## Context

git runs a custom merge driver only when both sides changed a file, and only where its `merge.<name>.driver` setting exists; the setting is not committed. faire merges in `merge_session` (session into target), `_merge_base_into` (`base` into a branch), `publish` (remote head into a task's commit) and `_propose_branch`. Platform UI merges never run custom drivers.

## Goals / Non-Goals

**Goals:** no silent corruption; generic, with all file and column choices in `.gitattributes`.

**Non-Goals:** merging annexed content; platform UI merges; domain rules in faire.

## Decisions

- **Own merge code, no dependency.** `daff` 1.4.2 was tried: its three-way merger ignores primary keys, duplicating rows added on both sides, and scrambles tables created on both sides with different columns.
- **Key = first column**, overridden by `faire-key`. Not in the JSON sidecar: its keys describe columns, and it may be mid-merge itself.
- **Blanket `*.tsv` and `*.json` rules** in templates, so new files are covered. A table whose key repeats conflicts instead of being guessed at.
- **JSON in git.** git runs no driver on annexed files, and the templates' `largefiles` rule annexes JSON, so they add `*.json annex.largefiles=nothing`, as faire-bids does.
- **Driver command** `faire merge-driver tsv|json %O %A %B %P`. It reads `faire-key` and `faire-conflict` with `git check-attr` through the DataLad API. faire writes the setting to the clone's config before each of its merges (running its own interpreter); the image also sets it in `/etc/gitconfig` for hand merges.
- **Established side from the caller.** The driver cannot tell which side was merged first, so faire passes it in the `FAIRE_MERGE_KEEP` environment variable: `ours` for `merge_session` and `_merge_base_into`, `theirs` for `publish`, unset for proposals and hand merges. Unset means `faire-conflict=keep` files conflict on disagreement.
- **On conflict** the driver leaves git's usual line-level conflict markers and names the key and column on stderr.
- **Age per session in faire-bids:** the heudiconv script copies the subject's age from `participants.tsv` into the session's row of `sessions.tsv`.

## Risks / Trade-offs

- [JSON content enters git history, where it is hard to remove] -> a template annexes sensitive JSON by a later, narrower rule; such files are not merged.
- [JSON files already annexed stay annexed] -> they conflict until added to git.
- [The platform's pull request page may report conflicts that `faire merge` resolves] -> documented.
- ["First" is the first merged, not the first converted] -> accepted.
- [A first column that is unique but not a real key is merged by it] -> declare `faire-key`.
- [A clone without the driver setting falls back to git's text merge] -> conflicts visibly.

## Migration Plan

Existing datasets get the new `.gitattributes` lines by template update on `base`, which `update` merges into the other branches.

## Future work

- Age per session from converters other than heudiconv.
- Server-side drivers for self-managed platforms.
