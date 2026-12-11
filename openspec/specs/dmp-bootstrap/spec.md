# dmp-bootstrap Specification

## Purpose

Lets a user create a first ma-DMP by answering a template repository's questions instead of writing the document by hand.

## Requirements

### Requirement: Bootstrap command
`faire bootstrap <template-repo> [file]` SHALL ask the questions of the repository's `dmp` template and write the resulting ma-DMP to `file` (default `dmp.json`), adding only the saved answers besides it. It SHALL NOT overwrite an existing plan. A ref option SHALL select the template version.

#### Scenario: Interactive run
- **WHEN** a user answers every question
- **THEN** `dmp.json` holds the plan and `dmp.answers.yml` the answers

#### Scenario: Existing file
- **WHEN** `file` exists
- **THEN** the command fails before asking anything and leaves it unchanged

#### Scenario: No dmp template
- **WHEN** the repository offers no `dmp` template
- **THEN** the command fails, says so and writes nothing

#### Scenario: Interrupted
- **WHEN** the user interrupts the questions
- **THEN** no plan is written and the command exits non-zero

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

### Requirement: Answers are saved
The command SHALL save the answers to `<file stem>.answers.yml` beside `file`, in the format of the answers-file option, when the run succeeds, is interrupted or fails after questions were answered. Saved answers not reached again SHALL be kept.

#### Scenario: Interrupted midway
- **WHEN** the user interrupts after some questions
- **THEN** those answers are saved and the command says to run it again to resume

#### Scenario: Rendering fails
- **WHEN** the plan cannot be rendered from the answers
- **THEN** the answers are saved and the error is reported

### Requirement: Saved answers pre-fill the questions
When the saved answers exist, the command SHALL offer them as editable defaults, and with the defaults option use them without asking. Answers given in advance SHALL take precedence. A saved answer the template no longer accepts SHALL NOT make the run fail.

#### Scenario: Resume
- **WHEN** the command is run again after an interruption
- **THEN** each saved answer is shown as the default of its question and can be changed

#### Scenario: Regenerate
- **WHEN** the plan is removed and the command is run with the defaults option
- **THEN** the same plan is written, apart from its dates
