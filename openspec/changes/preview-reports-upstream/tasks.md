# Tasks

## 1. faire

- [x] 1.1 In `faire report`, find the source session's open pull request for a preview session (same branch name, head equals the pointer), in the source repository named by the plan; verify with the fake platform
- [x] 1.2 Record the line there under the preview dataset's entry name, falling back silently to the preview's own pull request on any failure; verify both scenarios of "Reports on the source session"
- [x] 1.3 Document it in `docs/lifecycle.md` (preview sessions) and the token requirement in `docs/gitlab.md`

## 2. Integration

- [ ] 2.1 On a real GitLab, run a preview session while its source session is open; verify the line appears on the source's pull request
