# Tasks

## 1. Merge drivers

- [x] 1.1 TSV three-way merge in a new module (key, columns, `n/a`, deletions, repeated or missing key, keep side); unit tests cover the `data-merging` table scenarios.
- [x] 1.2 JSON three-way merge in the same module; unit tests cover recursion, atomic arrays, unparseable input and keep side.
- [x] 1.3 `faire merge-driver` command reading attributes and `FAIRE_MERGE_KEEP`, leaving conflict markers on failure; a test runs a real `git merge` with it.

## 2. faire merges

- [x] 2.1 Set the driver config and keep side before the merges in `lifecycle.py` and `tasks.py`; tests show two sessions merged into `dev` and a rejected task push keeping the established value.
- [ ] 2.2 Add the drivers to the image's `/etc/gitconfig`; verify with `git config --system --get-regexp '^merge\.faire'` in the built image.

## 3. Templates and docs

- [x] 3.1 Replace `*.tsv merge=union` in `base`, `standard`, `derivative` and `toy-standard` with the driver rules; template tests check the attributes with `git check-attr`.
- [x] 3.2 faire-bids: driver rules and `/participants.tsv faire-conflict=keep` in `shared/gitattributes`, replacing the `./participants.tsv` rule; a test checks them with `git check-attr`.
- [ ] 3.3 faire-bids heudiconv script writes the session's age into `sessions.tsv`; a conversion test shows the column.
- [x] 3.4 Document the drivers, attributes and platform conflict notice in `docs/`; `mkdocs build` and `ruff` pass.
