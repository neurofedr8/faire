## 1. Verification

- [x] 1.1 `distribution.verify(plan, ds, refs, only)`: remotes of all the dataset's distributions (deduplicated, git-only skipped, missing reported as not created), credentials checked, disabled ones enabled
- [x] 1.2 Per remote: not-sent files (`find --want-get-by --not --in`) and missing keys (`fsck --fast --from --in --json`) over each ref; result per remote with counts and paths
- [x] 1.3 `--fast`: skip the fsck step
- [x] 1.4 When `numcopies` is set in the dataset: files of the refs lacking copies (`find --lackingcopies=1`), after fsck
- [x] 1.5 Push the `git-annex` branch to origin after fsck unless `--no-push`

## 2. CLI and CI

- [x] 2.1 `faire verify [--dataset] [--dmp] [--distribution] [--ref ...] [--fast] [--report PATH] [--no-push]`: one line per distribution, gaps listed, JSON report, exit 1 on any gap
- [x] 2.2 `tasks.pipeline`/`faire plan`: a single `verify` job when `FAIRE_VERIFY` is set, report kept as artifact (GitLab and GitHub renderers)

## 3. Tests and docs

- [x] 3.1 Tests with a directory special remote: all held → exit 0; content removed from the remote → reported missing and location log fixed; wanted but never sent → reported; release remote not created → not a failure; `--fast` sends no request (a deleted copy goes unreported); `numcopies` 2 with one copy → reported, unset → nothing
- [x] 3.2 Test that `FAIRE_VERIFY` renders only the verify job
- [x] 3.3 Docs: `faire verify` and a GitLab schedule with `FAIRE_VERIFY=1` (docs/gitlab.md), `--fast`, setting `numcopies` by hand
