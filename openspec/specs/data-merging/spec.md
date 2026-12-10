# data-merging Specification

## Purpose

Defines how faire merges tables and JSON files changed on two branches, so that concurrent sessions neither corrupt nor silently lose metadata.

## Requirements

### Requirement: Tables merge by key
A file with `merge=faire-tsv` SHALL be merged row by row on its primary key and cell by cell, with the columns of both sides. The key SHALL be the first column, or the columns named by its `faire-key` attribute. A column a side lacks counts as `n/a`.

#### Scenario: Same row added twice
- **WHEN** two branches add a row for `sub-01`, one with age `25` and sex `n/a`, the other with age `25` and sex `F`
- **THEN** the merge has one `sub-01` row, with `25` and `F`

#### Scenario: Both create the table
- **WHEN** two branches create the table with different columns and different keys
- **THEN** the merge has one header, both rows, and `n/a` where a side had no column

#### Scenario: Composite key
- **WHEN** a file declares `faire-key=name,type`
- **THEN** rows are the same row only when both columns match

### Requirement: JSON merges by object key
A file with `merge=faire-json` SHALL be merged by object key, recursively; any other value, arrays included, SHALL be merged as a whole.

#### Scenario: Different keys
- **WHEN** two branches add different columns' descriptions to a sidecar
- **THEN** the merge holds both

### Requirement: Disagreements stop the merge
When both sides change the same value differently, or one deletes what the other changed, the merge SHALL conflict and name the key and column. An `n/a` cell SHALL give way to a value. A file that cannot be parsed, or whose key is missing or repeated, SHALL conflict.

#### Scenario: Different values
- **WHEN** two branches give `sub-01` ages `25` and `26`
- **THEN** the merge conflicts, naming `sub-01` and `age`

#### Scenario: Repeated key
- **WHEN** both sides changed a table whose first column repeats and that declares no `faire-key`
- **THEN** the merge conflicts

### Requirement: Keeping the first merged value
For a file with `faire-conflict=keep`, a faire merge SHALL resolve a disagreement between two values with the one already on the branch being merged into, or already pushed. A merge run outside faire SHALL conflict.

#### Scenario: Later session
- **WHEN** a session with age `26` for `sub-01` is merged into `dev`, which has `25`
- **THEN** `dev` keeps `25` and gains any value it had as `n/a`

#### Scenario: Concurrent task pushes
- **WHEN** a task's push is rejected because the remote branch gained another value
- **THEN** the merged result keeps the remote's value

### Requirement: Drivers set up by faire
faire SHALL set up its merge drivers in a clone before it merges there, and its container image SHALL provide them to any merge run inside it.

#### Scenario: Fresh CI clone
- **WHEN** `faire merge` runs in a new clone
- **THEN** the declared drivers are used without any manual setup
