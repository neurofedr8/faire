# Tasks

## 1. Log level

- [x] 1.1 Add the level setup to `logs.py` and `-v` to `cli.main`; verify tests cover each scenario of "Selectable log level" and "Logs apart from results"
- [x] 1.2 Document `-v`, `FAIRE_LOG_LEVEL`, `DATALAD_LOG_LEVEL` and `GIT_TRACE` in `docs/`, including as a CI variable; verify the documented commands run as written

## 2. Messages

- [x] 2.1 Log the cause at each place that catches an error and continues (`containers.py`, `indexing.py`, `lifecycle.py`, `distribution.py`, `branches.py`, and any other found); verify a test shows the error of a failed image lookup
- [x] 2.2 Test that a token is absent from the output of an authenticated command at level 8; verify the test passes
