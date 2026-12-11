# Proposal

## Why

A study needs several runners with fixed tags, mounts and protection settings (`runner-roles`). Creating them by hand is slow and easy to get wrong.

## What Changes

- New command `faire runners <template repository> <directory>`: renders the `runners` kind of the collection (compose file and runner configuration), creates the group runners it lists on GitLab and fills in their tokens. Run once per host.
- A token made by hand can be given instead, for users without Owner on the group.
- `faire-bids` gains the `runners` kind with the roles `sensitive-runner`, `preproc-runner`, `cache-runner`, `faire-runner` and `git-only-runner`.

Non-goals: starting or updating containers, deleting runners, GitHub, a `faire init` option, keeping undefaced images off collection storage.

## Capabilities

### New Capabilities
- `runner-provisioning`: render a host's runner deployment and register its runners on the platform.

### Modified Capabilities

## Impact

`cli.py`, `templates.py`, the GitLab platform adapter, `docs/gitlab.md`. `faire-bids` (separate repository): `runners` kind and `docs/setup.md`. Depends on `runner-roles`. No new dependency.
