# job-reports Specification

## Purpose

Defines how rules and checks publish files of their CI jobs as artifacts and link reports from the session's pull request.

## Requirements

### Requirement: Artifact keys
A container entry MAY declare `faire-artifact` and `faire-report` patterns with sample entities, and `faire-artifact-when` (`on_success`, the default, `on_failure` or `always`). Every `faire-report` pattern SHALL be covered by a `faire-artifact` pattern; otherwise loading the entries SHALL fail naming it.

#### Scenario: Report outside the artifacts
- **WHEN** an entry declares a `faire-report` pattern no `faire-artifact` pattern covers
- **THEN** `faire plan` fails naming the entry and the pattern

### Requirement: Job artifacts
A rendered task or check job of an entry with `faire-artifact` SHALL collect, as job artifacts, the files its patterns match for the job's sample, when the job's outcome fits `faire-artifact-when`, accessible to project developers only. Annexed files SHALL be collected with their content, after the task's results are pushed. A check's files matching its `faire-artifact` patterns SHALL NOT count as modifying the dataset.

#### Scenario: Annexed report
- **WHEN** a task's report is an annexed file
- **THEN** the job's artifacts hold its content, and the pushed commit still has it annexed

#### Scenario: Failed check with `always`
- **WHEN** a check declaring `faire-artifact-when = always` fails
- **THEN** its matched files are collected

#### Scenario: Check writing its report
- **WHEN** a check writes an HTML report matching its `faire-artifact` pattern
- **THEN** the check passes if its command succeeds

### Requirement: Report links
A job whose files match its `faire-report` patterns SHALL record links to them in a single faire comment on the session's pull request: one line per rule or check, with the job outcome, replacing that entry's earlier line. Concurrent jobs SHALL NOT lose each other's lines.

#### Scenario: Re-run
- **WHEN** a rule runs again on the session
- **THEN** its line links the new run's reports and the other lines are kept

#### Scenario: Parallel jobs
- **WHEN** two jobs of a wave update the comment at the same time
- **THEN** the comment holds both lines
