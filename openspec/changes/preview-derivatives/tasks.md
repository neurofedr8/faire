# Tasks

## 1. Profile

- [x] 1.1 `faire.preview` in the profile schema, `Plan` dataset field, validation (derived datasets only); verify with tests for both `madmp-profile` scenarios
- [x] 1.2 Document it in `docs/profile.md`

## 2. Triggers

- [x] 2.1 `cli.plan` passes preview targets; `tasks.pipeline` adds their triggers on a settled session branch (both renderers); verify with the "Settled session" scenario (preview triggered, other derivatives not)

## 3. Update of a preview dataset

- [x] 3.1 List open sessions on the source's origin; open the missing preview sessions with a draft pull request; verify "Session under review"
- [x] 3.2 Pointer rule on each preview session (`bump_source` to the source session head), pushed with CI; verify "Source session reworked" (pointer moves, changed tasks due)
- [x] 3.3 Resolve source gitlink conflicts in the base merge to the required pointer; other conflicts still fail; verify "Source session merged unchanged" (pointer at `dev`, no task due)
- [x] 3.4 Close abandoned preview sessions (`close_pull_request` in the platform adapter and the fake platform); verify "Source session abandoned"

## 4. Merge gate

- [x] 4.1 Completeness fails on a preview session while a source pointer is not on the source's `dev` (`pilot`); verify "Source not merged" and that the merge succeeds afterwards

## 5. Docs

- [x] 5.1 `docs/lifecycle.md`: preview sessions, trigger, pointer rule, gate
