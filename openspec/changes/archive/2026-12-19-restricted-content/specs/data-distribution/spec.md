# Spec Delta

## ADDED Requirements

### Requirement: Metadata set by rules selects storage
git-annex metadata that a rule's command sets or removes on its outputs SHALL apply when `faire run` pushes content and SHALL reach the platform with the history, so that later jobs select the same content.

#### Scenario: Restricted output
- **WHEN** a command tags one of two outputs and the dataset's two `collection` distributions want tagged and untagged content respectively
- **THEN** each store receives only its file, and a fresh clone shows the tag

#### Scenario: Tag lifted
- **WHEN** a later rule rewrites the tagged file and then removes the tag from the new content
- **THEN** the new content goes to the untagged store only, and the earlier content is never sent there

#### Scenario: Rewritten and still tagged
- **WHEN** a later rule rewrites the tagged file and leaves the tag
- **THEN** the new content goes to the tagged store only
