# Tasks

## 1. faire

- [x] 1.1 Make `history_mirror` create the `-git` remote for S3 `collection`/`accepted` specs at `<fileprefix>git/` (also under an instance prefix); verify tests with a mocked remote for each kind and that `release` gives none
- [x] 1.2 Verify `sync` warns, prints `(history copy failed)` and still sends content when the S3 copy fails
- [x] 1.3 Document the copy, its full re-upload per sync and its limits in the distribution docs; verify the docs build

## 2. Integration

- [ ] 2.1 Sync to a real or MinIO bucket, clone `datalad-annex::` at `<fileprefix>git/` and get content; verify history and content, and that two stream instances do not collide
