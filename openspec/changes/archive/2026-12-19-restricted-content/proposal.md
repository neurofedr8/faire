# Proposal

## Why

Undefaced images reach the same collection storage as everything else, where runners processing derivatives can read them. Two stores, split by git-annex metadata, keep them apart.

## What Changes

- The conversion tool tags anatomical images `distribution-restrictions`; the defacing tool removes the tag from the images it defaced. faire sets and removes nothing.
- The `faire-bids` DMP template gets a second store: streams use the sensitive one, raw BIDS both, derivatives the open one. Sensitive `wanted`: `metadata=distribution-restrictions=*`; open: `not metadata=distribution-restrictions=*`.
- faire guarantees and tests that tags set by a rule's command decide which store receives a file.

Non-goals: rule keys for tagging, moving content already stored in existing studies, other kinds of restriction.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-distribution`: content split by metadata a rule's command sets.

## Impact

faire: tests and `docs/rules.md`; no code change expected. Separate repositories: the conversion and defacing tools of the container collection; `faire-bids` DMP template, example plans and docs. Store mounts per runner: `runner-provisioning`.
