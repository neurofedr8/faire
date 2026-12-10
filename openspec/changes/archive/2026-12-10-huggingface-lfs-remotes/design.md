# Design

## Context

`remotes.kind()` treats a Hugging Face URL as an existing git remote: no content is stored. S3 `release` already uses a pair of remotes (history `<name>`, content `<name>-storage`).

## Decisions

- **Kind `hf`, recognised by host.** Plain `https` URL in the DMP; no `datalad-annex::` form, which means history stored by datalad-next.
- **One remote.** `git annex initremote <name> type=git-lfs url=<access_url>` also creates the git remote `<name>`, which carries history and content. Checked against a loopback server (git-annex 10.20261113): HTTPS is required, `.log.rmt` holds `<time> <uuid> <sha256>` for MD5E keys (also after a failed upload, so presence comes from the location log), and a clone's `origin` at the same URL is used as the LFS remote. Confirmed on Hugging Face (2026-12-10, private repository): release push over the `initial commit` (which holds only `.gitattributes`), both key backends, clone and `git annex get`.
- **Repository creation** in `remotes.create`, where a remote is first set up, with the Hub's HTTP API through the standard library: no `huggingface_hub` dependency. Always private.
- **History at every stage.** Unlike S3, early stages also push history: LFS objects need a git reference.
- **Mirror in `lfsmirror.py`**, ported from the gist: deterministic, incremental, per-file `.gitattributes`. Differences:
  - git plumbing and `git annex find` through `ds.repo`, no subprocess; built under `refs/faire/lfs/`, so no local branches appear;
  - only keys recorded in `<name>-storage` become pointers, since Hugging Face rejects pushes with pointers to absent objects (confirmed);
  - recorded keys that no mirror commit references (sent after their commit was mirrored) get a follow-up commit with pointers under `.faire-lfs/`.
- **One publish step** (copy, mirror, push) used by sync, release and task publication, so no path skips the mirror.
- **Credentials**: a per-command git credential helper reading `HF_TOKEN`.
- **Image**: `git-lfs` from Alpine; `git-xet` built from a pinned tag in a builder stage, as no musl binary was found. git-annex speaks the LFS API itself and uses neither: they serve `git lfs` run in jobs or by hand.

## Risks / Trade-offs

- [`git annex find` reads the whole tree of each new commit] → only the first mirroring of a long history is slow.
- [Hugging Face refuses files over 5 GB unless the repository enables a transfer agent git-annex cannot use] → documented; the copy fails naming the file.
- [Hugging Face's garbage collection rules are not documented in the pages read] → the mirror follows the gist's assumption that referenced objects are kept.
- [Content cannot be deleted through git-lfs] → document for human-subject data.
- [Early stages publish history, including file names and messages, to Hugging Face] → document; repository visibility is the user's.

## Future work

- A git-annex special remote for Hugging Face that uploads with Xet, if Xet uploads turn out to matter (chunk deduplication, possibly files over 5 GB). git-annex's `git-lfs` remote cannot use transfer agents. Until then uploads are plain LFS; Hugging Face's documentation says they are moved to Xet in the background (not observed on the test repository).

