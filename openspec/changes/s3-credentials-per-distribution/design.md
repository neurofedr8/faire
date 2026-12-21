# Design

## Context

`remotes.CREDENTIALS["s3"]` names one fixed pair, checked by `distribution.missing_credentials` and `verify`, and read by git-annex from the process environment. `S3` is in `EVERY_TRANSFER`: nothing is stored with the remote, and `embedcreds=yes` is refused. Hugging Face already limits its token to a URL with an in-process helper, and `remotes` already swaps environment variables around a call.

## Goals / Non-Goals

**Goals:** per-bucket credentials in one run, none on disk, existing setups unchanged.
**Non-Goals:** see the proposal.

## Decisions

- **Name from the title**, via a helper `credential_names(title)` that upper-cases `slug(title)` and maps `-` to `_`: no new ma-DMP field, and the title already identifies the distribution. Alternative: an `access_url` parameter or a field; rejected, the URL must not carry credentials and a field needs a profile change. A rename breaks the name, so validation and the missing-credential error both print the expected variables.
- **Scoped environment** (`with remotes.s3_credentials(spec)`): set `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from the title's pair for the duration of that remote's transfers, then restore the previous values. git-annex then needs no change. Alternative: `.git/annex/creds`; rejected, clear text in the clone.
- **Fallback only when both are unset**: a half set pair is an error, so a typo does not silently send sensitive data with the default pair.
- **Sequential transfers**: sync handles one distribution at a time, so the swap is safe. Anything running distributions in parallel must use a subprocess environment instead; none does today.
- **History copy** (`s3-history-copy`): its remote belongs to the same distribution, so it runs inside the same scope; the task below applies only if that change is applied first.

## Risks / Trade-offs

- A title with only non-ASCII characters slugs to `remote`, so every such title collides; validation rejects it, and the user retitles.
- Variable names depend on the title, which also names the remote: a title edit must be paired with a CI variable rename.
- A restored environment relies on every transfer running inside the scope; a call outside it silently uses the default pair or none.
