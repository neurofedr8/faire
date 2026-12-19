# Spec Delta

## ADDED Requirements

### Requirement: Issues file
An entry MAY name the issues file its job writes (`faire-issues`) and its format (`faire-issues-format`; `bids-validator` is the only one). Loading SHALL fail, naming the entry, when the format is missing or unknown, or no `faire-artifact` pattern covers the file.

#### Scenario: Unknown format
- **WHEN** an entry names a format faire does not know
- **THEN** `faire plan` fails naming the entry and the format

### Requirement: JUnit report
A rendered GitLab job of an entry with an issues file SHALL publish a JUnit report, whatever the job's outcome: one failed test per error code, listing its messages and files, and one skipped test per warning code. Ignored issues SHALL be left out. With no issue, the report SHALL hold one passed test.

#### Scenario: Failed validation
- **WHEN** the validator reports one error code on three files and one warning
- **THEN** the pipeline's tests show one failure listing the three files and one skipped test

#### Scenario: Two validation passes
- **WHEN** two checks of a pipeline report the same code
- **THEN** each appears under its own check name

### Requirement: Step summary
Where the CI provides `GITHUB_STEP_SUMMARY`, `faire report` SHALL append the entry's name and its issues grouped by severity and code, with counts and at most 20 files per code, within the platform's size limit. The same groups SHALL be printed in the job log.

#### Scenario: Many files
- **WHEN** a code affects 500 files
- **THEN** the summary shows the count, 20 files and that others are omitted

### Requirement: Unreadable issues file
When the issues file is missing or cannot be read in its format, `faire report` SHALL say so in the job log, still collect artifacts and link reports, and publish no passed test.

#### Scenario: Validator crashed
- **WHEN** the job fails before writing the file
- **THEN** the log names the missing file and no test is reported as passed

### Requirement: Completeness report
The rendered `completeness` check job SHALL publish a JUnit report, whatever its outcome, with one test per stream of the session: passed when received, failed when pending, skipped when declared absent. A source session not yet merged SHALL appear as a failed test naming it.

#### Scenario: Pending stream
- **WHEN** a session of streams `a` and `b` has `b` pending
- **THEN** the pipeline's tests show `a` passed and `b` failed

#### Scenario: Declared absent
- **WHEN** a stream is declared missing
- **THEN** its test is skipped and the check passes

#### Scenario: Awaiting merge
- **WHEN** a preview session's source is not merged yet
- **THEN** a failed test names the source

#### Scenario: All received
- **WHEN** every stream is received and nothing is awaited
- **THEN** every test passed
