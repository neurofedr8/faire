# Design

## Context

Jobs of entries with `faire-artifact` already run `faire report` in `after_script`. Checks run in a GitLab child pipeline (`strategy: depend`) on session branches only. `render_github` emits job data, and no GitHub workflow ships with the templates.

## Goals / Non-Goals

**Goals:** convert in faire, so any entry and CI can use it.

**Non-Goals:** see the proposal.

## Decisions

- **Convert in `faire report`**, not in a wrapper around the validator: the container command stays what the run record shows, and the step already runs after failures.
- **JUnit, not `codequality`:** the child pipeline's Tests tab works on every GitLab tier without a baseline. The merge request view of child-pipeline reports needs GitLab 18.6 or later.
- **One converter per format, to a common list of (severity, code, message, file).** The two renderers know nothing of BIDS. A format-neutral file written by the tool would need a wrapper for the validator.
- **Standard library** (`json`, `xml.etree`) for both outputs.
- **Issues files under `.faire/reports/`**: the validator skips hidden directories, so a later pass does not flag the earlier one's output.
- **Completeness has no issues file**: `completeness()` returns its per-stream states (received, pending, declared absent, awaiting merge of a source) and the text is rendered from them; the JUnit file is built from the same data, so the two cannot differ. It has no entry, hence no `faire-artifact`: its job runs the report step itself.
- **Cases per stream**: pending and awaiting-merge fail, declared absent is skipped, received passes.
- **`when: always` on the report**: GitLab uploads `reports:` artifacts on success only by default, and the failing run is the one to show.
- The rendered job declares `artifacts:reports:junit` for a fixed file name that `faire report` writes.

## Risks / Trade-offs

- [The validator's JSON fields are assumed (`issues.issues[]` with `code`, `subCode`, `severity`, `location`, `issueMessage`), not checked against the 3.0.1 image] → task 1.1 captures real output first.
- [On GitHub, a workflow must call `faire report` itself] → documented.
