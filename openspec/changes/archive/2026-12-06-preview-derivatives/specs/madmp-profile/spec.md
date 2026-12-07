# Spec Delta

## ADDED Requirements

### Requirement: Preview datasets
A dataset with sources in the plan MAY set `faire.preview: true`; it SHALL NOT be set on a stream or on the superdataset.

#### Scenario: QC derivative
- **WHEN** `mriqc`, derived from `bids`, sets `faire.preview: true`
- **THEN** validation succeeds

#### Scenario: Not derived
- **WHEN** a stream sets it
- **THEN** validation fails and names the dataset
