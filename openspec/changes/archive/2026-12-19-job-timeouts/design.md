# Design

## Context

GitLab ends a job at its `timeout`, defaulting to the project's setting (60 minutes), and never lets it exceed the maximum job timeout of the runner that runs it. A rule's entry already declares what its job needs (`faire-runner`, `faire-remotes`).

## Decisions

- **`faire-timeout` on the entry**, not a site variable: how long a tool runs belongs to its template, as its runner tag does. Only task and check jobs take it; `status`, `merge` and faire's own jobs keep the default, so a hung one still ends early.
- **Duration strings**, not a number: `14h` reads unambiguously. Rendered as GitLab's `timeout` as given, and as `timeout-minutes` for GitHub.
- **`maximum_timeout` in `runners.yml`**, in seconds as the GitLab API takes it, set when `faire runners` creates the runner. A reset of the token leaves it alone.

## Risks

- [A rule asks for more than its runner allows] → it ends at the runner's maximum without a message from faire; documented, a plan-time warning is future work.
- [`faire report` runs in `after_script`, which GitLab limits separately] → to check on a long job with large outputs before relying on it.
