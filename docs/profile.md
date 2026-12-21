# The faire profile of the RDA DMP Common Standard

A faire ma-DMP is a valid [RDA DMP Common Standard v1.3](https://github.com/RDA-DMP-Common/RDA-DMP-Common-Standard)
document. faire adds a `faire` property to a few objects and otherwise reads standard fields.
Remove every `faire` property and the document still validates against v1.3.

Check a plan with:

```
faire validate dmp.json
```

Full example: [`examples/madmp/single_site.json`](https://github.com/neurofedr8/faire/blob/main/examples/madmp/single_site.json).

## Starting a plan

A template repository can offer a questionnaire that writes a first plan:

```
faire bootstrap https://github.com/neurofedr8/faire-bids.git dmp.json
```

faire asks the questions in the terminal, writes `dmp.json` (never over an existing file),
and checks it as `faire validate` does. An invalid plan is kept, to be corrected by hand.
`--vcs-ref` selects the template version (default: its latest tag). `--data NAME=VALUE` and
`--data-file answers.yml` answer questions in advance, and `--defaults` asks nothing.
Afterwards the plan is yours to edit: bootstrap does not update it.

The answers are saved beside the plan, in `dmp.answers.yml` for `dmp.json`, also when you
interrupt with Ctrl-C or the rendering fails. Run the same command again to resume: each
saved answer pre-fills its question, and you keep or change it. With `--defaults` they are
used as they are. To regenerate a plan with other answers, remove or rename it and run
again. The file holds what you typed, including the contact's name and address.

**Offering a `dmp` kind** in a template repository: give its `kind` question the choice `dmp`,
rendering a `dmp.json` (e.g. `_subdirectory: "{{ kind }}"` and `dmp/dmp.json.jinja`) and no
answers file. The template sees `created`, the current time. It pins the datasets to itself:

```
{% set ref = _copier_answers._commit %}
{% set hash = _copier_conf.vcs_ref_hash %}
"repository": {{ _copier_answers._src_path|tojson }},
"version": "{{ hash if hash.startswith(ref.split('-g')[-1]) else ref }}"
```

`version` is then the tag rendered, or the commit hash. Give bootstrap a URL: a local path is
written into the plan as is, and its uncommitted changes are rendered but cannot be pinned.

## `dmp.faire`

| Key | Required | Meaning |
|---|---|---|
| `sample_entities` | yes | Ordered entity names identifying a sample, e.g. `["subject", "session"]` |
| `session_sets` | no | Valid combinations of streams in one session, e.g. `[["dicoms", "physio"], ["ephys", "physio"], ["beh"]]`. The streams of a session (those indexed for it, plus those a reviewer marked) must equal one set, or be contained in only one set, whose other streams are then pending. Default: one set of every stream |

## `dataset`

Standard fields faire reads:

- `dataset_id.identifier`: unique in the plan; letters, digits, `_`, `-`. Used in paths and repository names.
- `related_identifier` with `relation_type: IsDerivedFrom`: the dataset's sources. An identifier that
  matches a plan dataset is a source. One that matches nothing is an error if it uses the same
  identifier `type` as the plan's datasets, and is ignored otherwise (e.g. the DOI of a public atlas).
  Sources must not form a cycle.
- `technical_resource`: an entry with a `faire` property is an instrument (below).

`dataset.faire`:

| Key | Required | Meaning |
|---|---|---|
| `template` | yes | Copier template of the dataset |
| `path` | no | Relative path in the study superdataset, e.g. `derivatives/fmriprep`. No segment may contain `.`, and no path may equal or contain another. Without a path the dataset is not registered in the superdataset. Path `.` makes the dataset the study superdataset (see below). |
| `preview` | no | `true` on a dataset derived from datasets of the plan (not the superdataset): it also processes each session of its sources while that session is under review, e.g. quality control informing the review. See [preview sessions](lifecycle.md#preview-sessions). |

### The study superdataset

The superdataset is the dataset declaring `path: "."`: at most one, without sources or instruments,
required as soon as another dataset declares a path. It has a template and distributions like any
dataset, so it may also hold annexed files; a RIA `access_url` hosts both its history and its
content. faire registers every dataset with a path in it and tracks the ma-DMP there.

### Template

```json
{"repository": "https://github.com/lab/faire-template-bids", "version": "v1.2.0", "data": {"task": "rest"}}
```

`version` is a pinned tag or commit; `data` holds copier answers.

## Instruments and streams

An instrument (scanner, physiological recorder, electronic notebook...) is a `technical_resource`
of the dataset it feeds:

```json
{"name": "Siemens Prisma Fit", "faire": {"instrument_id": "PrismaFit16001", "site": "a"}}
```

A dataset declaring instruments is a **sourcedata stream**. It has no sources and no path, and it
is realised as one dataset per instrument, named `<site>_<instrument_id>` (here `a_PrismaFit16001`).

## `distribution`

Standard `access_url` holds the DataLad URL of the remote: `ria+ssh://…`, `ria+file://…`, `ssh://…`,
a local path, a `datalad-annex::` URL, or a Hugging Face dataset URL. It must not contain credentials. `host.url` stays the
human landing page of the service.

`distribution.faire`:

| Key | Required | Meaning |
|---|---|---|
| `stage` | yes | `collection`, `accepted` or `release`, or a list of them, e.g. `["collection", "accepted"]`; `release` cannot be combined with another stage |
| `wanted` | yes | git-annex preferred-content expression selecting the content this remote receives, e.g. `not metadata=distribution-restrictions=*` |
| `resource_group` | no | Hugging Face distributions only: ID of the resource group a repository faire creates is put in, see [Hugging Face](#hugging-face) |

Each dataset lists its own distributions in full, even when several datasets push to the same host.

- **Collection storage is required** for every stream and every dataset with sources. CI writes
  to these datasets and pushes their content only to `collection` remotes; the platform holds
  history only, so content no `collection` remote received would be lost. A task run fails
  rather than push such history.
- **One distribution per location within a dataset.** Two distributions of one dataset with the
  same `access_url` (or the same S3 host, bucket and `fileprefix`) would be two remotes over one
  copy, which git-annex counts twice. When one storage serves several stages, list them in one
  distribution's `stage`; its remote is named after the earliest stage (`collection-<title>`).

### S3

An S3 bucket is addressed with a `datalad-annex::` URL whose query holds the parameters of a
git-annex [S3 special remote](https://git-annex.branchable.com/special_remotes/S3/):

```json
"access_url": "datalad-annex::?type=S3&encryption=none&bucket=studyx&fileprefix=rawbids/&host=s3.example.org&protocol=https&port=443"
```

- `bucket` and `encryption` are required; the bucket must exist. `host` defaults to AWS; use
  `host`, `port`, `protocol`, `requeststyle=path` or `signature=v4` for other stores.
- Each dataset needs its own location: two datasets may not share host, bucket and
  `fileprefix`. A stream's instances share its URL; each stores under
  `<fileprefix><site>_<instrument_id>/`.
- `collection` and `accepted` remotes hold annexed content only (history stays on the
  platform), and `faire sync` also keeps a copy of the history under `<fileprefix>git/`
  (`datalad clone 'datalad-annex::?type=S3&…&fileprefix=<fileprefix>git/'`), for when the
  platform is down. It is a bundle that every sync uploads again in full, so it grows with the
  history; it is a backup, not a collaboration remote, concurrent syncs of one dataset can
  overwrite each other, and a failed copy only warns. A `release` remote holds history at `fileprefix` and content under
  `<fileprefix>annex/` (git-annex allows one special remote per prefix), and
  `datalad clone <access_url>` installs the dataset from it (with
  [datalad-next](https://github.com/datalad/datalad-next)).
  Recent git-annex asks a clone to confirm the bucket once before getting content:
  `git annex verifyremote <name>-storage` (faire does this for its own remotes).
- Credentials come from the environment, per distribution: `<TITLE>_ACCESS_KEY_ID` and
  `<TITLE>_SECRET_ACCESS_KEY`, `<TITLE>` being the distribution's title in upper case with
  other characters as `_` (`Sensitive BIDS` reads `SENSITIVE_BIDS_ACCESS_KEY_ID`). When neither
  is set, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` are used; a half-set pair is an
  error. Renaming a title renames its variables. The pair is given to git-annex only while
  that distribution is transferred, and is never written to the dataset; `embedcreds=yes`
  is refused. `faire validate` rejects titles that give the same variables, and `AWS`.

### Hugging Face

A [Hugging Face](https://huggingface.co) dataset repository is addressed by its web URL, at any
stage:

```json
"access_url": "https://huggingface.co/datasets/lab/studyx-bids"
```

- **One repository per dataset.** Streams cannot be distributed there.
- **A missing repository is created, private**, when faire first sets up its remote: by
  `faire init` for `collection` and `accepted` distributions, by the first release for `release`
  ones. faire never changes the visibility of a repository: make it public yourself.
- **Resource group.** In an organisation with resource groups (Team & Enterprise plans), a new
  private repository is visible to every member. Set `faire.resource_group` on the distribution
  to the group's ID (24 hexadecimal characters, in the URL of the group's page on the Hub) and
  faire creates the repository in that group; if Hugging Face refuses (unknown group, plan without
  resource groups, token without rights in the group), the release fails and nothing is created.
  An existing repository is never moved: faire logs that it left it as it is.
- faire needs a token with write access in `HF_TOKEN` (with the right to create repositories
  in the namespace, unless they exist); it is not stored.
- The repository holds the dataset's history and, with git-lfs, its wanted content. Early
  stages publish history there too (file names and commit messages included), so choose the
  repository's visibility with that in mind.
- **Access is through git-annex**: `datalad clone <access_url>`, then `datalad get`. The
  dataset viewer and `hf download` see git-annex pointers, not the data.
- Next to each pushed branch, `<branch>-lfs` holds git-lfs pointers to the files stored, so
  that Hugging Face counts them as used. faire maintains it; do not edit it.
- **Files over 5 GB** are refused by Hugging Face: the copy fails. Exclude them in `wanted`
  (`smallerthan=5GB`) and distribute them elsewhere.
- **Content cannot be deleted** through git-lfs: `git annex drop` does not remove it. Consider
  this before sending data about people.
- The first release replaces the `initial commit` Hugging Face creates a repository with. A
  repository holding anything else is not overwritten.
