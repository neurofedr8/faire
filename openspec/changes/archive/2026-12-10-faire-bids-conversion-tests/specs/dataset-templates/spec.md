# Spec Delta

## ADDED Requirements

### Requirement: BIDS collection conversion test
The faire-bids template collection SHALL have a test that initialises a study from its example ma-DMP (rewritten for local storage), indexes small sample data into the dicoms, physio, ephys and beh streams, and runs the `bids` rules of one session with the real images of the conversion collection, in the order faire plans them. The session SHALL pass the collection checks.

#### Scenario: One session converted
- **WHEN** one session of each covered stream is indexed and the session branch of `bids` runs all due tasks
- **THEN** the session holds the outputs of heudiconv, phys2bids, the ephys and beh scripts and defacing, and completeness and bids-validator pass

#### Scenario: Broken tool call
- **WHEN** a `bids` rule's command, input pattern or output pattern does not match what its tool reads or writes
- **THEN** the test fails, naming the rule
