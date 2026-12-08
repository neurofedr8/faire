# Tasks

## 1. Profile

- [x] 1.1 Schema: `stage` as a stage or a non-empty list of unique stages; `plan.Distribution.stages` and `x in stages` filters in `plan`, `distribution`, `project`, `release`, `indexing` and `cli`; verify that existing tests pass unchanged and that a list parses
- [x] 1.2 Validate: no `release` combined with another stage; collection storage for streams and datasets with sources; no two distributions of one dataset at the same location; verify with a test per scenario of the `madmp-profile` delta
- [x] 1.3 Add collection distributions to test plans and templates' example plans that now fail validation; verify the full suite passes
- [x] 1.4 `docs/profile.md`: stage lists, the collection rule and the location rule; verify its examples validate with `faire validate`

## 2. Remotes and runs

- [x] 2.1 `remotes.specs` names a multi-stage remote after its earliest stage; verify with a unit test of a `collection`+`accepted` distribution
- [x] 2.2 `faire sync` fulfils a multi-stage distribution at each of its stages; verify the "One storage for two stages" scenario (one remote, content sent at `accepted`)
- [x] 2.3 `tasks.publish` fails, before pushing history, when an annexed file changed since `origin/<branch>` is in no collection remote, naming the files; verify the "Output not wanted by collection storage" scenario, including that the platform branch is unchanged
