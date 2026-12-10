# dataset-templates Specification

## Purpose

Defines the reference dataset templates faire ships as starting points for a study's own templates.

## Requirements

### Requirement: Base template
faire SHALL ship a `base` dataset template with the fixed CI configuration, `.gitattributes`, a README explaining how to derive a template from it, and no active rule or check. A dataset rendered from it SHALL have nothing planned on a session branch.

#### Scenario: Nothing to run
- **WHEN** a dataset rendered from `base` has a session branch
- **THEN** `faire plan` plans no task and no check

### Requirement: Standard and derivative starters
faire SHALL ship two templates derived from `base`. `standard` SHALL hold a conversion rule from a stream, a rule taking the dataset itself as a source, and a blocking and an advisory check. `derivative` SHALL hold one primary rule on a source dataset and checks. Their images and commands SHALL be placeholders the template author replaces; the sample entities of each rule are left to the author.

#### Scenario: Unedited starter
- **WHEN** init renders a dataset from `standard` with its placeholders left in place
- **THEN** init fails for that dataset, naming the container whose image is missing

### Requirement: Templates declare merge drivers
The `base`, `standard` and `derivative` templates SHALL merge `*.tsv` with `faire-tsv` and `*.json` with `faire-json`, SHALL NOT use `merge=union` for them, and SHALL keep `*.json` files in git.

#### Scenario: Rendered starter
- **WHEN** init renders a dataset from one of these templates
- **THEN** its `.tsv` and `.json` files are assigned faire's merge drivers

### Requirement: Plan metadata in reference READMEs
The READMEs of the `base`, `standard`, `derivative` and `superdataset` templates SHALL show the plan's contact and description, with a `TODO` text in place of a missing description.

#### Scenario: No description
- **WHEN** a dataset is rendered from `standard` and the plan has no description for it
- **THEN** its README names the contact and has a `TODO` line to describe the dataset

### Requirement: Fake dates
A template SHALL enable fake dates by committing `datalad.fake-dates = true` in `.datalad/config`. In a dataset rendered from it, every commit and tag faire makes, from the dataset's first commit, SHALL carry DataLad fake dates. The `base` template SHALL document the setting.

#### Scenario: From creation
- **WHEN** init creates a dataset from a template enabling fake dates
- **THEN** no commit of the dataset, on any branch including `git-annex`, is dated after 2018-01-01, the default reference of `datalad check-dates`
