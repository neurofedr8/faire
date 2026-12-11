# Tasks

## 1. faire

- [x] 1.1 On a real GitLab, run a job with `tags: [$VAR]`, `VAR` set to `git-only-runner` in `.gitlab-ci.yml` and overridden by an empty group variable; verify it runs on an untagged-capable runner, and if it does not, agree on another way for `faire-plan` before 2.2
- [x] 1.2 Tag faire's own jobs from `FAIRE_GIT_RUNNER` and `FAIRE_DATA_RUNNER` in `tasks.py` and `cli.py`; verify tests cover each spec scenario and the golden pipelines are unchanged without the variables
- [x] 1.3 Document both variables, and storage secrets set on runners, in `docs/gitlab.md`; verify the `config.toml` example is valid TOML

## 2. faire-bids (separate repository)

- [x] 2.1 Remove the `runner` question and set literal `faire-runner` values per the design table, including the derivative validators; drop `runner` from the DMP template and example plans; verify its tests and that no `runner` answer or `qc-runner` is left
- [x] 2.2 Set both variables in `shared/gitlab-ci.yml` and tag `faire-plan`; verify a rendered dataset of each kind has them
- [x] 2.3 Describe the four runners, shared tags, secrets and the risks of the design in `docs/setup.md` and the READMEs; verify the docs build

## 3. Integration

- [ ] 3.1 Run a session on a real GitLab with one runner per tag; verify each job lands on the runner of the design table
