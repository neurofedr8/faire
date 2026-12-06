# Design

## Context

`render_gitlab` writes one job per task (one sample) and per check; `faire run --task` commits with `containers_run` then publishes; check jobs commit nothing. The platform adapter can comment on a pull request but neither find nor edit a comment. Annexed files are symlinks into `.git/annex/objects`, which the runner archives as symlinks.

## Goals / Non-Goals

**Goals:** reports viewable from the pull request, per job, private to the project.

**Non-Goals:** GitHub artifacts; keeping reports beyond the artifact expiry; artifacts for jobs other than tasks and checks (`update`, `propose`, ...).

## Decisions

- **Paths expanded at render time.** A task or check job is for one sample, so `faire plan --ci-render gitlab` expands entities into `artifacts:paths`; GitLab's globs match faire's (`*` in a segment, `**` across). No staging directory. `faire-artifact-when` maps to `artifacts:when`; `access: developer`; `expire_in` from a site variable with a default.
- **`faire report` in `after_script`.** Rendered for every job with artifacts; GitLab runs it whatever the script's outcome (`CI_JOB_STATUS`), before collecting artifacts. It unlocks (DataLad) the annexed files matching the artifact patterns, so the runner archives content (the ephemeral clone stays dirty; the task already pushed), then records the report line. A failed task leaves its outputs as plain uncommitted files, collected as they are. Check outputs are plain files already.
- **One faire comment, edited.** The comment carries a marker; each line is `<entry>: <outcome>` with links `$CI_JOB_URL/artifacts/file/<path>` (known before upload). A job replaces its own line, then reads the comment back and retries after a random wait if its line is missing: the platform has no conditional update. A comment over the description: it belongs to faire alone. Rejected: GitLab `expose_as` (no globs, at most 10 per merge request, likely not shown from child pipelines); serialising jobs with `resource_group` (blocks whole jobs).
- **Adapter:** `comment` returns the comment id; `comments` (the automation identity's own), `edit_comment`, `delete_comment`; GitLab and fake. Links are built from `CI_JOB_URL`. Comments created concurrently are merged into the oldest and the others deleted.
- **Checks may write their artifacts:** files matching a check's `faire-artifact` patterns are not modifications of the dataset.
- **Template only.** Reports follow the project's access: the platform is for curation, its members are cleared for them. The ma-DMP does not govern them.

## Risks / Trade-offs

- [HTML opened as a download] → the site serves report types inline (documented in `docs/gitlab.md`).
- [Reports hold sensitive images] → developer access, expiry; only projects whose members are cleared.
- [Links break after expiry] → the line names the job; re-running regenerates.
