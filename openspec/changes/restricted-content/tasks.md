# Tasks

## 1. faire

- [x] 1.1 Add tests of the three spec scenarios with two directory stores; verify they pass, and correct design.md if faire needs code
- [x] 1.2 Document tagging by rule commands, and the order of add and tag, in `docs/rules.md`; verify the documented commands in a scratch dataset

## 2. Tools (container collection)

- [x] 2.1 Make the heudiconv conversion tag anatomical images and fail if it cannot; verify in its container that git-annex runs and the tags are set
- [ ] 2.2 Make the defacing remove the tag only from images it defaced, after adding them; verify an undefaced input keeps its tag, and that its reports show no face or are not published

## 3. faire-bids (separate repository)

- [ ] 3.1 Add the sensitive store question and distributions per the design table to the DMP template and example plans; verify the plans validate and, on a test session, that the open store holds no undefaced image
- [x] 3.2 Describe the two stores and their access in `docs/setup.md` and `docs/bootstrap.md`; verify the docs build
