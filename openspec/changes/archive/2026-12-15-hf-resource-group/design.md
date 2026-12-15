# Design

## Context

`ensure_hf_repository` creates a missing repository with one `repos/create` call over `urllib`, private, and returns early when it exists. Its only caller is `remotes.create`, which has the distribution. Hugging Face resource groups are a Team & Enterprise feature; a repository belongs to at most one group, and a private repository in a group is visible only to its members.

## Goals / Non-Goals

**Goals:** a repository faire creates lands in the group the plan names, or creation fails. **Non-Goals:** see the proposal.

## Decisions

- **One ID per distribution**, not per plan: the plan states where each location lives, and datasets may use different groups. No site-wide key.
- **Raw REST, no `huggingface_hub`**: faire already makes this one call; the group is one more field of its body. The field name is read from the `huggingface_hub` source (task 1.1).
- **Set at creation only.** An existing repository is not moved: that changes who can see something possibly shared already. faire logs at info level that it left a repository outside the configured group.
- **Fail on refusal**: any non-409 error already raises; an unknown group or a plan without resource groups is not downgraded to a repository outside the group.
- **Format check** (24 hex characters) is taken from the Hugging Face documentation's example IDs; relax it if real IDs differ (task 1.1).
- **Bootstrap**: `faire-bids` gets a `hf_resource_group` question, asked when `release_url` is a Hugging Face URL, empty by default, rendered into each Hugging Face release distribution. faire's bootstrap command is unchanged.

## Risks / Trade-offs

- [An existing repository stays outside the group without notice] → info log, documented.
- [The token's rights in the group are not checked beforehand] → the creation call fails, with Hugging Face's reason.
- [The ID format is inferred from documentation examples] → verified in task 1.1.
