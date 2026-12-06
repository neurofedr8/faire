# Tasks

## 1. Keys

- [ ] 1.1 Read `faire-artifact`, `faire-artifact-when`, `faire-report` on rules and checks; fail on an uncovered report pattern; verify with the `Artifact keys` scenario

## 2. Artifacts

- [ ] 2.1 Render `artifacts:` (expanded paths, `when`, `access: developer`, `expire_in`) on task and check jobs; verify on the rendered YAML
- [ ] 2.2 Unlock matched files after publishing a task; verify the `Annexed report` scenario (content in the worktree, commit unchanged)

## 3. Report links

- [ ] 3.1 Adapter: find and edit own comment (GitLab, fake)
- [ ] 3.2 Replace the entry's line after a task or check job, read back and retry; verify `Re-run` and `Parallel jobs` with the fake platform
- [ ] 3.3 Document the keys in `docs/rules.md`, inline report types and expiry in `docs/gitlab.md`
