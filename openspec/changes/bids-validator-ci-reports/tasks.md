# Tasks

## 1. faire

- [ ] 1.1 Capture the JSON output of the `bids-validator` 3.0.1 image on a small invalid dataset as a test fixture; verify it holds an error and a warning, and correct design.md if its fields differ
- [ ] 1.1b Return the per-stream states from `completeness()` and render its text from them; verify the text is unchanged in existing tests
- [ ] 1.2 Load and check `faire-issues` and `faire-issues-format` in `rules.py`; verify tests cover the unknown, missing and uncovered cases
- [ ] 1.3 Convert in `reports.py` and `faire report` (JUnit file, step summary, log), before the pull request comment; verify tests cover each scenario of the three report requirements
- [ ] 1.4 Declare the JUnit report, with `when: always`, on rendered GitLab jobs and on `check-completeness` in `tasks.py`; verify the golden pipelines
- [ ] 1.5 Document both keys, where the reports show and the GitHub limitation in `docs/rules.md`; verify the example entry loads

## 2. faire-bids (separate repository)

- [ ] 2.1 Make both validator entries write JSON to `.faire/reports/` and declare it, with `faire-artifact-when = always`; verify its tests, and that a second pass does not report the first one's file

## 3. Integration

- [ ] 3.1 Run a session with a validation error on a real GitLab; verify the failure, and a pending stream, show in the child pipeline's Tests tab
