# Spec Delta

## ADDED Requirements

### Requirement: Session sets
The `dmp` MAY declare `faire.session_sets`: a list of non-empty lists of stream identifiers, each a valid combination of streams for one session. Identifiers SHALL name sourcedata streams and sets SHALL NOT repeat. Without it, the only set holds every stream.

#### Scenario: Valid sets
- **WHEN** the sets are `[dicoms, physio]`, `[ephys, physio]` and `[beh]` and all are streams
- **THEN** validation succeeds

#### Scenario: Unknown stream
- **WHEN** a set names `eyetrack` and the plan has no such stream
- **THEN** validation fails and names the set

#### Scenario: Repeated set
- **WHEN** two sets hold the same streams in any order
- **THEN** validation fails and names them
