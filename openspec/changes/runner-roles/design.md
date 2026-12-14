# Design

## Context

`pipeline()` already tags the `collection-cache` job from `FAIRE_CACHE_RUNNER`. Variables of a template's `.gitlab-ci.yml` reach `faire plan`, and group variables override them. `faire init` renders a dataset once; a later run only reports differences with the plan.

## Goals / Non-Goals

**Goals:** let a site keep jobs that need no data off its data runners.

**Non-Goals:** see the proposal.

## Decisions

- **Variables, not fixed names in faire:** tag names belong to the template collection; faire's reference templates stay untagged.
- **Fixed names for entries in `faire-bids`**, written as literal `faire-runner` values. A site gives one runner several tags to merge roles. To change one study's tag, edit `.datalad/config` on the dataset's `base`; `update` carries it to the sessions, and re-running init does not overwrite it.
- **No default tag for entries without `faire-runner`:** faire cannot tell whether an entry needs data.

| Tag | Jobs in `faire-bids` | Reaches |
|---|---|---|
| `git-only-runner` | `faire-plan`, faire's git jobs, `forbids-init`, `forbids`, every `bids-validator` first pass | git only; needs Apptainer |
| `faire-runner` | sync, release, tag, verify | every storage it copies or checks |
| `sensitive-runner` | `bids` conversions, defacing, `bids-validator-full` | sensitive sourcedata |
| `preproc-runner` | derivative rules, MRIQC included | `rawbids` and derivatives |

## Risks / Trade-offs

- [GitLab does not document an empty variable in `tags:`, as in `faire-plan`] → task 1.1 checks it first.
- [Every runner receives `FAIRE_GITLAB_TOKEN`, which can push to protected branches and so reach any CI variable] → documented: every runner must be trusted.
- [Tags are not access control: anyone editing the CI configuration picks any tag] → documented: limit storage access by mounts and credentials on each runner.
- [One RIA store for all datasets lets any runner mounting it read the sourcedata] → documented.
- [`faire-runner` syncs and verifies streams too, so it can reach sensitive data] → documented: host it like `sensitive-runner`.
- [A plan still giving `runner` makes a second init report a difference] → remove it from the example plans; note it in the README.
