# Tasks

## 1. Feasibility, against a private test repository (needs a token)

- [x] 1.1 Push by hand with git-annex and confirm the remote layout, the `.log.rmt` format for MD5E keys, and that clone plus `git annex get` works; record results in design.md
- [x] 1.2 Confirm a mirror branch is accepted, a pointer to an absent object is refused, and find the upload size limit; record results in design.md

## 2. Remotes

- [x] 2.1 Validate Hugging Face locations; verify with tests of the three `madmp-profile` scenarios
- [x] 2.2 Add kind `hf` to `remotes.py` with `HF_TOKEN` handling and the initial-commit replacement; verify with tests that the token is in no config and other history is kept
- [x] 2.3 Create missing repositories, private; verify with tests of the three `Hugging Face repositories` scenarios, and document

## 3. Mirror

- [x] 3.1 Add `lfsmirror.py`; verify with tests: SHA256E and MD5E keys, absent keys, idempotence, follow-up commit
- [x] 3.2 Route sync, release and task publication through it; verify with tests that each pushes the mirror branch
- [x] 3.3 Document in `docs/profile.md` (URL, `HF_TOKEN`, git-annex only, size limit, no deletion, history visibility); verify `mkdocs build --strict`

## 4. Image and end to end

- [ ] 4.1 Add `git-lfs` and `git-xet` to the Dockerfile; verify `git lfs version` and `git xet --version` in the built image
- [x] 4.2 Add an opt-in live test like `test_s3_live.py` covering release, clone and `git annex get`; verify it passes
