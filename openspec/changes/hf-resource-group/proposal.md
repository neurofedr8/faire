# Proposal

## Why

faire creates Hugging Face dataset repositories private, but in an organisation with resource groups (Team & Enterprise plans) a new repository is visible to every member until someone moves it into a group by hand.

## What Changes

- `distribution.faire` takes an optional `resource_group`: the ID of a Hugging Face resource group, allowed on Hugging Face distributions only.
- When faire creates a missing repository for such a distribution, it creates it in that group. If Hugging Face refuses, faire fails. An existing repository is never moved.
- The `faire-bids` DMP template asks an optional question, only when `release_url` is a Hugging Face URL, and sets `resource_group` on each Hugging Face distribution it renders. `faire bootstrap` needs no change: the answer comes through its existing answers options.

Non-goals: moving or unassigning existing repositories, creating or managing groups, other Hugging Face features, checking the token's rights beforehand.

## Capabilities

### New Capabilities

### Modified Capabilities
- `madmp-profile`: the `resource_group` key of a distribution and its validation.
- `data-distribution`: repository creation in a resource group.

## Impact

faire: profile schema, `faire validate`, repository creation in `src/faire/remotes.py`, `docs/profile.md`. `faire-bids`: DMP template question and rendering, tests. No new dependency.
