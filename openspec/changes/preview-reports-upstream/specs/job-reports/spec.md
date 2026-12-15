# Spec Delta

## ADDED Requirements

### Requirement: Reports on the source session
A job of a preview session SHALL also record its report line, under an entry name that identifies the preview dataset, in the faire comment of the open pull request of the source session in the source's repository, when the preview's source pointer is that session's head. The line SHALL be recorded as on the session's own pull request. When no such pull request is found or the platform refuses access, the job SHALL still report on its own pull request and SHALL NOT fail.

#### Scenario: Preview report
- **WHEN** a rule of a preview session reports reports while its source session is open
- **THEN** the source session's pull request shows a line for that rule naming the preview dataset, next to the source's own lines

#### Scenario: Source session gone
- **WHEN** the source session was merged and its branch deleted
- **THEN** the report is linked on the preview's own pull request only, and the job succeeds
