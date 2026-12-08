## MODIFIED Requirements

### Requirement: Sync per stage
`faire sync --stage <stage>` SHALL push, for each dataset concerned, the stage's branch or tags and the annexed content matching each distribution's `wanted` expression to that distribution's remote. A distribution listing several stages SHALL have one remote, fulfilled at each of them. `--distribution` SHALL restrict it to one distribution.

#### Scenario: Accepted
- **WHEN** a session is merged into `dev` of `bids` with an `accepted` distribution
- **THEN** `dev` and its wanted content are on that remote

#### Scenario: One storage for two stages
- **WHEN** `bids` has one distribution with stages `collection` and `accepted`, and a session is merged into `dev`
- **THEN** `faire sync --stage accepted` sends to that distribution's remote, which git-annex counts as one copy
