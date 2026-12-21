# Tasks

## 1. faire

- [x] 1.1 Add `credential_names(title)` and `s3_credentials(spec)` (scoped, restoring the environment, fallback, half-pair error) in `remotes.py`; verify tests for each scenario, and that the environment is restored after an exception
- [x] 1.2 Use them in `missing_credentials`, `sync` and `verify`, so each transfer runs inside its distribution's scope and errors name the title-derived variables; verify a two-distribution sync with two pairs, using mocked transfers that record the variables they see
- [x] 1.3 Report colliding names and an `aws` title in `validate._s3`; verify tests for both scenarios
- [x] 1.4 Replace the credentials bullet in `docs/profile.md`, and the runner example in `docs/gitlab.md` with one pair per bucket; verify the docs build
- [x] 1.5 If `s3-history-copy` is applied, run the history remote inside the same scope; verify a test that its push sees the distribution's pair

## 2. Integration

- [ ] 2.1 Sync a dataset to two buckets with different keys (MinIO is enough); verify both receive their content, and that `grep -r` for the secrets in the dataset and `.git` finds nothing
