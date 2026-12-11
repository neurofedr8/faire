# Design

## Context

Copier asks nothing for a question given as `data`, but pre-fills the prompt with a previous answer. On Ctrl-C it raises an interrupt carrying the answers so far.

## Goals / Non-Goals

**Goals:** resume and regenerate with the same command; one release question.

**Non-Goals:** keeping the temporary directory (it holds only the rendered plan); updating an existing plan; non-HTTPS S3 endpoints; creating buckets in faire.

## Decisions

**Saved answers are copier's previous answers**, written into the temporary directory before the run: they pre-fill the prompts, and copier drops those the template no longer accepts. `user_defaults` was rejected, as an invalid one fails the run. `--data` and `--data-file` keep meaning "do not ask". A resume option was rejected: the file's name follows from the plan's, so running the same command is enough.

**Run copier through its `Worker`** rather than `run_copy`, so the answers are available after a rendering error as well as after an interrupt. `Worker` is internal to copier and its public alias is deprecated; only `copier._main` offers this, and the tests would catch its removal. Only the template's questions are saved, not `kind` or `created`.

**One `release_url`, empty meaning no release.** It must be one of the two forms below and contain `{dataset_id}`, so that no two datasets share a location. Every released dataset, the study included, substitutes its identifier.

- `https://huggingface.co/datasets/<org>/<name>`; a trailing `/` is dropped.
- `s3://<host>/<bucket>[/<prefix>]`. The first part is always the host; AWS is `s3.amazonaws.com`.

The plan keeps its current distribution forms (`datalad-annex::?type=S3&…` for S3), so faire itself does not change for the URL.

**Buckets may differ per dataset.** git-annex creates a missing bucket when the credentials allow it; otherwise they are created beforehand.

## Risks / Trade-offs

- `s3://` differs from the AWS CLI, where the bucket comes first → the question's help shows the AWS form.
- The answers file holds the contact's name and email → they are in the plan already; the docs mention the file.
