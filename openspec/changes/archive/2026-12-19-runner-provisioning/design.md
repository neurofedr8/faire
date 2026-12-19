# Design

## Context

`faire bootstrap` already renders a collection's `dmp` kind with copier. GitLab creates a group runner with `POST /user/runners` (group Owner, `create_runner` scope), sets tags and protection there, returns the token once, and can reset it (`manage_runner` scope).

## Goals / Non-Goals

**Goals:** one command per host; faire knows nothing of the roles.

**Non-Goals:** see the proposal.

## Decisions

- **A separate command, not `init`:** runners belong to a group and a host, and are often set up by someone else.
- **Create through the API**, not printed `gitlab-runner register` commands: with the current workflow `register` cannot set tags or protection.
- **Text placeholders** `@TOKEN:<name>@` and `@ENV:<NAME>@` in rendered files, so faire writes no TOML. `<name>` is the entry's key in `runners.yml`.
- **Tokens recorded in `.faire-runners.json`** (mode 0600) in the directory. Reading them back from `config.toml` would need a TOML parser on Python 3.10.
- **Runner identity is its description**, which the template makes unique per host.
- **GitLab only**, through the platform adapter.

| Role (`faire-bids`) | Protected | Docker | Mounts |
|---|---|---|---|
| `sensitive-runner` | yes | privileged | sensitive and open stores |
| `preproc-runner` | yes | privileged | open store |
| `cache-runner` | yes | one job at a time | cache store, read-write |
| `faire-runner` | yes | unprivileged | both stores (it verifies streams) |
| `git-only-runner` | no | privileged | none |

## Risks / Trade-offs

- [A privileged job can reach its whole host] → docs: `sensitive-runner` on its own host.
- [A protected `git-only-runner` would leave pipelines of unprotected branches stuck] → not protected.
- [The collection-cache job fills only the cache of its own host] → documented; other hosts download as without a cache.
- [`api` scope may not allow creating runners] → confirmed by task 1.1: the group Owner role and a token with the `create_runner` scope create a runner, and `manage_runner` resets its token.
- [Editing a rendered file is lost on the next run] → change the answers instead.
- [Docker socket and tokens give root on the host to whoever reads or controls them] → documented.
