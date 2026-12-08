## ADDED Requirements

### Requirement: Outputs held by collection storage
After pushing content to the `collection` remotes, `faire run` SHALL fail without pushing history when an annexed output is in none of them, naming the outputs.

#### Scenario: Output not wanted by collection storage
- **WHEN** a task writes `sub-01/ses-a/report.html` as annexed content and the `collection` distribution's `wanted` is `include=*.nii.gz`
- **THEN** the run fails naming the file, and the branch on the platform is unchanged
