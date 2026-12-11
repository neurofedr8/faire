# dmp-bootstrap Specification

## Purpose

Lets a user create a first ma-DMP by answering a template repository's questions instead of writing the document by hand.

## Requirements

### Requirement: Bootstrap command
`faire bootstrap <template-repo> [file]` SHALL ask the questions of the repository's `dmp` template and write the resulting ma-DMP, and nothing else, to `file` (default `dmp.json`). It SHALL NOT overwrite an existing file. A ref option SHALL select the template version.

#### Scenario: Interactive run
- **WHEN** a user answers every question
- **THEN** `dmp.json` holds the plan and no other file is added

#### Scenario: Existing file
- **WHEN** `file` exists
- **THEN** the command fails before asking anything and leaves it unchanged

#### Scenario: No dmp template
- **WHEN** the repository offers no `dmp` template
- **THEN** the command fails, says so and writes nothing

#### Scenario: Interrupted
- **WHEN** the user interrupts the questions
- **THEN** nothing is written

### Requirement: Answers given in advance
The command SHALL accept answers from a file and from options, ask only the remaining questions, and with a defaults option ask none.

#### Scenario: Scripted run
- **WHEN** an answers file and the defaults option are given
- **THEN** the plan is written without prompting

### Requirement: Bootstrapped plan is checked
The command SHALL validate the written plan as `faire validate` does.

#### Scenario: Invalid result
- **WHEN** the plan has violations
- **THEN** the file is kept, each violation is reported and the command exits non-zero
