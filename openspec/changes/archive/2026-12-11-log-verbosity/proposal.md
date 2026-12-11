# Proposal

## Why

faire has no verbosity option. `DATALAD_LOG_LEVEL` shows the git and git-annex commands, but not why faire took a decision or discarded an error, which makes troubleshooting hard, especially in CI jobs.

## What Changes

- `FAIRE_LOG_LEVEL` and `faire -v` / `-vv` set the log level of faire and DataLad together.
- faire logs the cause when it falls back after an error.
- Default output is unchanged.

Non-goals: log files, structured logs, redaction of DataLad or git-annex output.

## Capabilities

### New Capabilities
- `diagnostics`: what faire reports about its own work, for troubleshooting.

### Modified Capabilities

## Impact

`cli.py`, `logs.py`, the modules that catch and discard errors, user docs. No new dependency.
