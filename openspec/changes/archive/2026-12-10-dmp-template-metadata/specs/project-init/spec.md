## ADDED Requirements

### Requirement: Plan metadata in templates
Templates SHALL be rendered with `meta`, holding `contact` (`name`, `mbox`), `description`, `authors`, `license`, `funding` and `external_sources`, as taken from the ma-DMP. `authors` SHALL list the names of the dataset's creators, then of the plan's contributors, each name once. Every key SHALL be present, with an empty text or list when the plan has no value. `meta` SHALL NOT be recorded as template data.

#### Scenario: Full plan
- **WHEN** a plan gives a contact, and dataset `bids` has a description and two creators
- **THEN** `bids` renders with that contact and description, and both names in `authors`

#### Scenario: Missing values
- **WHEN** neither the plan nor the dataset has a description, and there is no creator or contributor
- **THEN** `description` is empty, `authors` is an empty list and rendering succeeds

#### Scenario: Creators and contributors
- **WHEN** a dataset has creators `Ann` and `Bo`, and the plan has contributors `Bo` and `Cy`
- **THEN** `authors` is `Ann`, `Bo`, `Cy`

#### Scenario: Description fallback
- **WHEN** the dataset has no description and the plan has one
- **THEN** `description` is the plan's

#### Scenario: License and external sources
- **WHEN** a dataset's `release` distribution declares a license, and the dataset is `IsDerivedFrom` a DOI
- **THEN** `license` is the license reference and `external_sources` holds the DOI, and no source of the plan

### Requirement: Plan metadata applied at creation
Values from `meta` SHALL be written when a dataset is created. Changing them in the ma-DMP afterwards SHALL NOT change rendered files, and init SHALL NOT report it as a non-additive edit.

#### Scenario: Contact changed
- **WHEN** the contact changes in the ma-DMP and init runs again
- **THEN** the tracked ma-DMP is refreshed, the README keeps the old contact and init reports no difference
