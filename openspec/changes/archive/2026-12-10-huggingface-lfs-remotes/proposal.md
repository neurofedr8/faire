# Proposal

## Why

Datasets cannot be distributed to Hugging Face: faire has no git-lfs remote, so a Hugging Face `access_url` receives history without annexed content. Content pushed by git-annex alone is also unreferenced by any LFS pointer, and so open to garbage collection.

## What Changes

- A `https://huggingface.co/datasets/<org>/<name>` `access_url`, at any stage, holds the dataset's history and wanted content (git-lfs).
- faire pushes an LFS mirror branch referencing every object it stored there, following the [git-annex-lfs-mirror gist](https://gist.github.com/bpinsard/2d520e9aa2113c67bd4d9594daeefe5c).
- A missing repository is created, private, when its remote is first set up.
- Authentication with `HF_TOKEN`.
- The Docker image gets `git-lfs` and `git-xet`.

Non-goals: use without git-annex (`hf download`, dataset viewer), making a repository public, stream datasets, other LFS hosts, deleting content.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-distribution`: Hugging Face remotes and their LFS mirror.
- `madmp-profile`: Hugging Face locations.

## Impact

`remotes.py`, `distribution.py`, `tasks.py`, `release.py`, `validate.py`, a new `lfsmirror.py`, `Dockerfile`, `docs/profile.md`. No new Python dependency.
