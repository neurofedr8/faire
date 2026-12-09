## ADDED Requirements

### Requirement: Plan metadata in reference READMEs
The READMEs of the `base`, `standard`, `derivative` and `superdataset` templates SHALL show the plan's contact and description, with a `TODO` text in place of a missing description.

#### Scenario: No description
- **WHEN** a dataset is rendered from `standard` and the plan has no description for it
- **THEN** its README names the contact and has a `TODO` line to describe the dataset
