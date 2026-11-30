# Spec Delta

## ADDED Requirements

### Requirement: Sample subdatasets
A sourcedata stream MAY set `faire.sample_subdatasets: true`; it SHALL NOT be set on other datasets. Its collection distributions SHALL be RIA stores or none.

#### Scenario: Opt-in
- **WHEN** a stream sets `faire.sample_subdatasets: true`
- **THEN** validation succeeds and indexing into its instances creates session subdatasets

#### Scenario: Not a stream
- **WHEN** a dataset without instruments sets it
- **THEN** validation fails and names the dataset
