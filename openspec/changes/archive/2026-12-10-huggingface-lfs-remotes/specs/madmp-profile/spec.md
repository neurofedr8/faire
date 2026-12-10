# Spec Delta

## ADDED Requirements

### Requirement: Hugging Face locations
A Hugging Face `access_url` SHALL have the form `https://huggingface.co/datasets/<org>/<name>`. A stream SHALL NOT declare one, and two datasets SHALL NOT share one.

#### Scenario: Valid
- **WHEN** `bids` has a `release` distribution at `https://huggingface.co/datasets/lab/studyx-bids`
- **THEN** validation succeeds

#### Scenario: Stream
- **WHEN** stream `dicoms` declares a Hugging Face distribution
- **THEN** validation fails and names it

#### Scenario: Shared repository
- **WHEN** two datasets declare the same Hugging Face URL
- **THEN** validation fails and names both
