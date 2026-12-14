# Tasks

## 1. faire

- [x] 1.1 Read `faire-timeout` into rules and checks, reject invalid values; verify with the "Invalid value" scenario
- [x] 1.2 Render it as `timeout` (GitLab) and `timeout-minutes` (GitHub) on task and check jobs; verify with the "Long rule" scenario
- [x] 1.3 Pass `maximum_timeout` of `runners.yml` to runner creation (GitLab and fake adapter); verify with the "Long jobs allowed" scenario
- [x] 1.4 Document both keys in `docs/rules.md` and `docs/gitlab.md`, including the cap by the runner's maximum

## 2. faire-bids (separate repository)

- [ ] 2.1 Set `maximum_timeout` on `preproc-runner`; verify its template tests

## 3. Integration

- [ ] 3.1 On a real GitLab, run a job with a timeout above the project default on a runner with a matching maximum; verify it is not killed at 60 minutes, and check whether `faire report` in `after_script` survives it
