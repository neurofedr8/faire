# Spec Delta

## ADDED Requirements

### Requirement: Hugging Face resource group
A distribution MAY set `faire.resource_group`, the identifier of a Hugging Face resource group. It SHALL be set only on a Hugging Face distribution, and SHALL be a 24-character lowercase hexadecimal string.

#### Scenario: Valid
- **WHEN** a Hugging Face distribution sets `resource_group` to `66980ecfc1e12a49c8f0e42d`
- **THEN** validation succeeds

#### Scenario: Not Hugging Face
- **WHEN** an S3 distribution sets `resource_group`
- **THEN** validation fails and names the distribution

#### Scenario: Malformed
- **WHEN** a Hugging Face distribution sets `resource_group` to `my-group`
- **THEN** validation fails and names the distribution
