# Spec Delta

## ADDED Requirements

### Requirement: Single item
With `--item`, `faire index` SHALL index `<directory>` itself as the only item, and leave other entries of its parent untouched.

#### Scenario: Receiver trigger
- **WHEN** `storescp` ends a study written to `incoming/sub-15_ses-a`, next to earlier sessions, and runs `faire index --item <dataset> incoming/sub-15_ses-a`
- **THEN** only that session is committed, with its files at the heuristic's place
