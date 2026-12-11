# Tasks

## 1. Saved answers (faire)

- [x] 1.1 Save the answers after success, interrupt and rendering error, and pass saved ones as defaults; verify with tests in `tests/test_bootstrap.py` for each scenario of the delta spec
- [x] 1.2 Describe the answers file and resuming in `docs/profile.md`; verify the documented commands run as written

## 2. Release URL (faire-bids)

- [x] 2.1 Replace the release questions with a validated `release_url`; verify in `tests/test_dmp.py`: Hugging Face, AWS, custom host, per-dataset bucket, empty, and rejected without placeholder
- [x] 2.2 Update the faire-bids docs; verify no mention of the removed questions remains

## 3. Integration

- [x] 3.1 Bootstrap through a terminal, interrupt, resume, and run `faire init` on the result; verify the faire and faire-bids bootstrap tests pass
