# Tasks

## 1. faire

- [x] 1.1 Read the `huggingface_hub` source for the `repos/create` field naming the resource group and the ID format; adjust the design if they differ
- [x] 1.2 Add `resource_group` to `distribution.faire` in the profile schema and validate it as the spec says; verify in the validation tests: valid, non-Hugging Face, malformed
- [x] 1.3 Pass the distribution's group from `remotes.create` to `ensure_hf_repository` and set it in the create body, with the info log for an existing repository; verify with a stubbed Hugging Face API: created in the group, existing left alone, refusal fails and creates nothing
- [x] 1.4 Document the key in `docs/profile.md` (Hugging Face section: plan requirement, no move of existing repositories); verify the docs build

## 2. faire-bids

- [x] 2.1 Add the `hf_resource_group` question to `copier.yml` (asked only for a Hugging Face `release_url`, validated like the key) and render it in `dmp/dmp.json.jinja`; verify in `tests/test_dmp.py`: empty, set, and refused with an S3 `release_url`
- [x] 2.2 Describe the question in the setup docs; verify the docs build

## 3. Integration

- [ ] 3.1 On a Hugging Face organisation with resource groups, run a release for a new dataset; verify the repository is private and in the group, then with a wrong ID verify the release fails
