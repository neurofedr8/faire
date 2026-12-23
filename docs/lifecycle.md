# Stages, branches and release

## Branches

| Repository | Branches |
|---|---|
| sourcedata stream instance | `dev`: everything indexed; pilot items carry a `faire-pilot: true` trailer |
| standard or derived dataset | `base`: template content, rules, checks and `sourcedata/` pointers; `dev`: accepted data; `pilot`: pilot data, never merged into `dev`; `convert/<sample>` and `convert-pilot/<sample>`: one session under review each; `gen/<entry>` and `propose/<entry>`: configuration proposed from pilots |
| superdataset (path `.`) | `dev`: registered datasets and the ma-DMP; `rel/<version>`: a release in preparation; `main`: released versions, tagged |

Upstream changes land on `base` only. The `update` task (`faire run --task update`, planned
on `base`) points the sources at their `dev` heads, merges `base` into `dev`, `pilot` and every
open session, and opens a session branch with a draft pull request for each new sample of a
primary source. A session branch therefore differs from `dev` by its sample's outputs and
status only. Sessions are merged by faire, never through the platform: once the blocking
checks (including `completeness`) passed, the session pipeline offers a manual `merge` job.

If a source's repository was recreated (for instance after a failed `faire init` was redone), its
origin holds another dataset than the one registered, and the commits `base` records do not exist
there. `update` stops with the source's path instead of failing in a clone. Once you checked that the
repository is the intended one, run `faire run --task update --adopt-source <path>` (repeatable): `base`
registers the new dataset id and points at its `dev`. `dev`, `pilot` and sessions that did not move that
pointer take it with the merge; a session that did conflicts and has to be redone.

`completeness` fails while a stream of the session is pending. A session's streams are those of the
plan's `session_sets` (see `docs/profile.md`) equal to, or the only one containing, the streams indexed
for its sample and those a reviewer marked with `faire mark`. A session whose streams fit no set, or
several, fails and the message lists what each candidate set lacks.
`faire merge` refuses unless the pull request has a human approval and the branch is still at
the checked commit; it then merges with a merge commit (never squashed, so run records
survive), pushes the target and deletes the session branch. Because faire makes the merge
commit, datasets whose template sets `datalad.fake-dates = true` keep fake dates throughout,
and `faire release` refuses to publish one whose history holds a real date, unless given
`--allow-real-dates` (or `FAIRE_ALLOW_REAL_DATES` as a CI/CD variable of the release pipeline), which turns
the refusal into warnings: real dates may disclose acquisition dates.

A merge into `dev` syncs the `accepted` distributions and triggers the `base` pipeline of the
datasets derived from this one. Pilots do not cascade; a merge into `pilot` runs the proposal
entries (see below).

## Tables and JSON files changed by several sessions

Sessions run on separate branches and write the same files. faire merges them by structure with
two git merge drivers, which a dataset's `.gitattributes` assigns:

```
*.tsv  merge=faire-tsv
*.json merge=faire-json
/participants.tsv faire-conflict=keep
channels.tsv      faire-key=name,type
```

- Tables are merged row by row on their key, the first column unless `faire-key` names others,
  and cell by cell. A column or value one side lacks is `n/a`, and gives way to a value.
- JSON files are merged by object key; any other value, arrays included, merges as a whole.
- When both sides change the same value differently, one deletes what the other changed, a
  file cannot be parsed, or a key is missing or repeated, the merge conflicts.
- With `faire-conflict=keep`, faire instead keeps the value already on the branch merged into,
  or already pushed: the first merged session's value stays, not the first converted one.
- Annexed files are not merged this way, so the shipped templates keep JSON files in git. A
  JSON file already annexed in a dataset stays annexed.

faire sets the drivers up in a clone before it merges there, and the container image has them
for merges by hand, where `faire-conflict=keep` has no effect: a disagreement conflicts.
A clone without them falls back to git's text merge.

!!! note
    The platform does not run these drivers: a pull request page may report conflicts that
    `faire merge` resolves. Pull requests merged through the platform (proposals, releases)
    do conflict there.

## Preview sessions

A derived dataset with `preview: true` in the ma-DMP (for example quality control) also
processes its sources' sessions while they are under review. A source session pipeline with
no task due (every rule ran, in-place ones such as defacing included) triggers the `base`
pipeline of its preview datasets. Their `update` then:

- opens `convert/<sample>` (or `convert-pilot/<sample>`) with a draft pull request for each
  open session of a source;
- points the source of each preview session at the source session's head while that session is
  open, and otherwise at the source's `dev` as `base` records it. When merging `base` conflicts
  on such a pointer, the pointer wins;
- deletes a preview session, and closes its pull request, once its source session is gone
  without reaching the source's `dev` (or `pilot`).

Tasks are due when their inputs' content changes, so a preview re-runs only what a reworked
session changed, and keeps its results when the source session merges unchanged. Its
`completeness` fails with `awaiting merge of <source>` until the source session is merged;
merging the preview still needs a human approval. Preview sessions trigger nothing
downstream; datasets derived from a preview dataset follow its `dev`.

While a source session is open, the reports of its preview (`faire-report`) are also linked on that
session's pull request, in the same faire comment, as `preview <dataset>: <rule>` lines. The
preview finds it as the source's open pull request of the same branch name whose head its pointer
is at; when none is found or reachable, the reports stay on the preview's own pull request.

## Configuration from pilots

Some checks need configuration learned from pilot data, such as the expected files and sidecar
values of a protocol. A proposal entry (`faire-propose`, see `docs/rules.md`) runs on `pilot`
after each pilot merge, and `faire propose`:

- commits its output onto `gen/<entry>`, a branch holding nothing but successive outputs
  (started from `base`, pushed by faire only);
- merges `gen/<entry>` into `propose/<entry>` (started from `base` when absent) and opens a draft
  pull request into `base`. Nothing is pushed when the output did not change.

The merge applies only what changed since the last generated output, so manual edits made on
`base` or on the proposal branch are kept. When an edit and the new output change the same
lines, the job fails naming the files and leaves `propose/<entry>` unchanged: merge
`gen/<entry>` into it by hand and resolve in the pull request. The tool must write stable
output (key order, formatting) for edits to survive.

Once the proposal is merged, `update` brings the configuration to every open session, whose
checks run again. Checks configured by pilots (`faire-config` under a proposal path) do not
apply while their configuration is absent, and are advisory on `convert-pilot/*`.

**Use as pilot.** When there is no pilot session for a new scanner, a regular session can
provide it: its settled pipeline offers a manual `use-as-pilot` job (`faire merge --pilot`),
available once every blocking check passed except those configured by pilots. It merges the
session into `pilot` without approval, recording who ran it in a `faire-pilot-by` trailer, and
leaves the session and its pull request open. The proposal follows; once merged into `base`,
the session is checked again and merged into `dev` as usual. `pilot` is still never merged
into `dev`.

## Stages

| Stage | Covers | Fulfilled by |
|---|---|---|
| `collection` | stream `dev`, session branches | `faire index` and `faire run`, to `collection-*` remotes |
| `accepted` | `dev` of standard, derived and superdataset | `faire sync --stage accepted` on `dev` |
| `release` | `rel/*` of the superdataset | `faire release` |

A distribution's `wanted` expression is set as the remote's preferred content, so later plain
`datalad push` calls honour it too.

## Indexing

`faire index <instance> <directory>` adds received items to one stream instance, given as a
local clone or a repository URL (cloned once into `--clone`, default `./<repository name>`, and
reused). Each top-level entry of `<directory>` is one item; with `--item`, `<directory>` itself
is the only item, e.g. the session folder a DICOM receiver such as `storescp` just wrote, indexed
from its end-of-study trigger. It needs nothing else: the ma-DMP copy, the heuristic and the `collection` remotes come
from the instance, whose `dev` is first fast-forwarded to `origin`. Items the heuristic
attributes to another instrument than the instance's are refused. Content goes to the existing
`collection` remotes (created by `faire init`) before history is pushed to `origin`, over HTTPS
with `FAIRE_GITLAB_TOKEN` when set.

Two options change how a sample is stored. Their defaults are the instance's committed
`.datalad/config` keys, set by its template; the flags override them for one run:

| key | flag | effect |
|---|---|---|
| `faire.index.subdatasets` | `--[no-]subdataset` | each sample is a subdataset at its place, with its own repository `<instance>-samples/<sample>` on the platform (created by index: needs an HTTPS origin and `FAIRE_GITLAB_TOKEN`), or else in the first RIA collection store, and its own location in each collection remote: RIA by dataset id, S3 prefix and plain path `<instance>-samples/<sample>`. Other remote kinds are refused. |
| `faire.index.archive` | `--[no-]archive` | a sample's files are packed into one reproducible `archives/<sample>.tar` (in its subdataset, or in the instance); each file is registered as a member of it in the `archivist` special remote (datalad-next), so only the tar is stored. New files of an archived sample are refused. |

```ini
[faire "index"]
	subdatasets = true
	archive = true
```

A sample indexed one way cannot be extended the other way (files versus subdataset). faire sets
every remote's preferred content to its distribution's `wanted` and `not copies=faire-archive:1`,
so archived files are never stored separately, at any stage. Getting an archived file fetches
its whole tar: `FAIRE_IMAGE` needs `git-annex-remote-archivist` (installed with datalad-next). A
rule input may end at a sample subdataset (`sourcedata/dicoms/*/sub-{subject}/ses-{session}`):
`{inputs}` is then that one folder.

## Release

1. Create `rel/<version>` from the superdataset's `dev`. Its pipeline runs `faire release`:
   - every registered dataset is pointed at its `dev` head (once per version), and its first
     `release` distribution is recorded as `datalad-url` in `.gitmodules`, so the released tree
     installs without the platform;
   - each `sourcedata/` pointer to a registered dataset must be an ancestor of that dataset's
     released commit, otherwise the release stops before any push;
   - derived datasets lacking samples of their sources are reported (not blocking);
   - blocking checks of stage `release` (for instance a sensitivity or security check) must
     pass, otherwise nothing is pushed;
   - each dataset's commit is pushed as `rel/<version>` with its wanted content to every
     `release` distribution, creating the remote on first use;
   - every commit and its wanted content must then be on every release remote;
   - `rel/<version>` is pushed and a pull request to `main` opened.
2. A person reviews and merges the pull request. The `main` pipeline runs
   `faire release --tag`: it refuses if `main` differs from the released branch, checks
   reachability again, tags the superdataset and every dataset `<version>` at the released
   commits, and pushes the tags (and `main` at the tag) to origin and release remotes.

No tag exists before the data is reachable. Re-running `faire release` transfers only what is
missing.

Raw sourcedata streams are not released: they are not registered in the superdataset, and a
released tree's `sourcedata/` subdatasets are not expected to install.
