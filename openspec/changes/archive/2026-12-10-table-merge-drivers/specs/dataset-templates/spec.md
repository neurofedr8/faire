# Spec Delta

## ADDED Requirements

### Requirement: Templates declare merge drivers
The `base`, `standard` and `derivative` templates SHALL merge `*.tsv` with `faire-tsv` and `*.json` with `faire-json`, SHALL NOT use `merge=union` for them, and SHALL keep `*.json` files in git.

#### Scenario: Rendered starter
- **WHEN** init renders a dataset from one of these templates
- **THEN** its `.tsv` and `.json` files are assigned faire's merge drivers
