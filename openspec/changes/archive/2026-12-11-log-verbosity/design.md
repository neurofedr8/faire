# Design

## Context

See proposal.md. `logs.py` only filters DataLad's progress updates. faire has one logger call (`faire.containers`) and no handler, so its info and debug records are dropped. DataLad has its own handler and reads its level from `DATALAD_LOG_LEVEL` at import.

## Goals / Non-Goals

**Goals:** one setting for both layers, using only `logging`.

**Non-Goals:** configuring logging when faire is imported as a library.

## Decisions

- **Configure in the click group** (`cli.main`), with the helper in `logs.py`: a stderr handler on the `faire` logger, and `setLevel` on the `datalad` logger.
- **Environment variable first, flags on top.** CI jobs can only be changed conveniently through variables. A flag writes `FAIRE_LOG_LEVEL` into the process environment, so child processes (merge driver, `datalad run` commands) inherit it.
- **Not only documenting `DATALAD_LOG_LEVEL`:** it shows none of faire's own messages.
- **No redaction layer.** The GitLab token is already kept off command lines, and git and git-annex hide credentials in their own traces. A test guards this.

## Risks / Trade-offs

- [A tool prints a token at high verbosity, in a CI log others can read] -> the token test runs at level 8 against the local test server; if it fails, fix before release.
- [Debug output is very long] -> opt-in only; progress updates stay filtered.
