# Proposal

## Why

Starting a study means writing a long ma-DMP by hand, with the same storage and template blocks repeated on every dataset. That is the first thing a new user meets, and it overwhelms.

## What Changes

- `faire bootstrap <template-repo> [dmp.json]` asks the template's questions in the terminal, writes a first ma-DMP and validates it.
- A template repository opts in with a `dmp` kind. The questions and the domain knowledge stay in the template.
- `faire-bids` gains that kind: streams and instruments, MRI data types, session sets, derivatives, local storage and public release.

Non-goals: editing or updating an existing plan, a full-screen interface, a YAML plan format, defaults inherited inside the plan, listing the git platform as a distribution.

## Capabilities

### New Capabilities
- `dmp-bootstrap`: creating a first ma-DMP from a template repository's questions.

### Modified Capabilities

## Impact

`cli.py` and `templates.py`, user docs. `faire-bids` (separate repository) gains the `dmp` kind and its tests. No new dependency (copier).
