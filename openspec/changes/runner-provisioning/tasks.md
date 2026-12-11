# Tasks

## 1. faire

- [x] 1.1 On a real GitLab, create and reset a group runner with a group access token; record in design.md the role and scopes needed
- [x] 1.2 Add runner creation, lookup and token reset to the platform adapter (GitLab and fake); verify unit tests
- [x] 1.3 Add `faire runners` (rendering, placeholders, recorded and given tokens, dry run); verify tests cover each spec scenario with a local template
- [x] 1.4 Document the command and the `runners.yml` format in `docs/gitlab.md`; verify the documented command runs against the test template

## 2. faire-bids (separate repository)

- [x] 2.1 Add the `runners` kind (compose file, `config.toml`, `runners.yml`) per the design table; verify its tests render each role and that the files parse as YAML and TOML
- [x] 2.2 Document host layout and risks in `docs/setup.md`; verify the docs build

## 3. Integration

- [ ] 3.1 Deploy the rendered compose file with all roles on a test host and run a session; verify each job lands on its runner
