# Spec Delta

## MODIFIED Requirements

### Requirement: Hugging Face repositories
When faire first sets up a Hugging Face remote (`init` for `collection` and `accepted`, the first release for `release`), it SHALL create a missing dataset repository as private, in the distribution's `resource_group` when it sets one. It SHALL fail when Hugging Face refuses the creation, without creating the repository outside the group. It SHALL NOT change an existing repository's visibility or resource group.

#### Scenario: Collection storage
- **WHEN** `faire init` runs for a dataset with a `collection` distribution on a Hugging Face repository that does not exist
- **THEN** the repository is created, private

#### Scenario: Release only
- **WHEN** `faire init` runs for a dataset with a `release` distribution on Hugging Face
- **THEN** no repository is created until the first release

#### Scenario: Existing repository
- **WHEN** the repository exists and is public
- **THEN** faire uses it and it stays public

#### Scenario: Resource group
- **WHEN** the first release runs for a distribution with a `resource_group` and the repository does not exist
- **THEN** the repository is created, private, in that group

#### Scenario: Existing repository outside the group
- **WHEN** the repository exists and the distribution sets a `resource_group`
- **THEN** faire uses it and leaves its group unchanged

#### Scenario: Group refused
- **WHEN** Hugging Face refuses the creation, for an unknown group, a plan without resource groups or a token without rights in the group
- **THEN** the release fails with Hugging Face's reason and no repository is created
