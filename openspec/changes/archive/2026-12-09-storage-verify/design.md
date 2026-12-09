# Design

## Context

`faire sync` (src/faire/distribution.py) resolves a dataset's distributions to remotes with
`targets()`, checks credentials with `missing_credentials()`, enables special remotes known to
git-annex (`remotes.verify_all`, `remotes.status`) and copies with `copy --auto`. CI clones hold
no content and know special remotes only through the git-annex branch. `faire plan` renders
the child pipeline from the branch (`tasks.pipeline`).

## Goals / Non-Goals

**Goals:**
- One command that tells, per distribution, whether its storage holds what it wants, cheaply
  enough to run weekly on every dataset.
- Runnable outside the normal flow, from a fresh clone.

**Non-Goals:**
- Repairing: verify sends and drops nothing (see Future steps).
- Checksumming remote content (a full `fsck --from` downloads everything).
- Setting `numcopies`; and verifying every release tag by default (pass `--ref` for them).

## Decisions

- **Two checks per remote, both on the refs' files.**
  1. Not sent: `git annex find --branch <ref> --want-get-by=<remote> --not --in=<remote>`,
     from the location log only.
  2. Missing: `git annex fsck --fast --from=<remote> --in=<remote> --branch <ref> --json
     --json-error-messages`. With `--from` and `--fast`, git-annex asks the remote whether the
     key is present (an HTTP HEAD on S3, a stat on RIA) and fixes the location log when it is
     not. Keys found missing are reported from the JSON failures.
- **`--fast`:** skips check 2. Check 1 and the copy count read the location log only, so a
  run costs no request to the storage.
- **Copy count:** only when the dataset sets `numcopies` (`git annex numcopies`, or
  `annex.numcopies` in `.gitattributes`), set by hand: `git annex find --branch <ref>
  --lackingcopies=1` lists files with fewer copies than required, one dataset-wide line
  (copies are not per remote). Run after fsck, so the counts include its corrections. Copies on
  remotes not trusted by git-annex do not count, as git-annex decides.
- **Which remotes:** every distribution of the dataset (all stages), through `targets()` per
  stage, deduplicated by remote name. A distribution whose remote does not exist (status
  `missing`) is reported "not created" and does not fail; a git-only remote (forge) is skipped.
  Disabled special remotes are enabled as sync does; nothing is created.
- **Credentials:** a missing one fails that distribution ("needs AWS_ACCESS_KEY_ID") and the run.
- **Location log fixes are kept:** after fsck, verify pushes the `git-annex` branch to
  `origin` (skipped with `--no-push`), so the next sync resends what was lost. This writes
  metadata only, consistent with "report, do not repair".
- **Output:** one line per distribution (`collection-lab-s3: 1234 checked, 2 not sent,
  1 missing`), the paths of the first gaps, and a JSON report (`faire-verify.json`, or
  `--report PATH`) listing every gap per remote.
- **CI:** `faire plan` returns `Pipeline(jobs=[("verify", "faire verify")])` when
  `FAIRE_VERIFY` is set, whatever the branch, with the report as an artifact
  (`when: always`). Users create a GitLab schedule on `dev` with `FAIRE_VERIFY=1`. The
  variable is read by `faire plan` in the parent pipeline's `faire-plan` job, so the child
  needs no forwarding (GitLab does not forward schedule variables to it by default).

## Risks / Trade-offs

- One request per key: large datasets on S3 take time and request cost. → Restrict with
  `--distribution`; schedule rarely.
- `--want-get-by` evaluates the wanted expression now: a changed expression reports gaps for
  content sent before. → This is intended; the remote no longer matches its distribution.
- The location log can only be fixed for keys recorded in the remote; content wanted but never
  recorded is reported, not probed.

## Future steps

- **Repair:** `faire verify --repair` (or a `faire repair`) re-copying content found missing
  to the remote that wants it, from another remote holding it, then reporting what could not
  be restored. Until then, a `faire sync` of the right stage resends what verify uncovered,
  provided another copy exists and the job can reach it.
