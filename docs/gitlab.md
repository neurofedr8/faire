# Using faire with GitLab

`faire init` creates one GitLab project per repository of the study under a root group:

| Repository | GitLab project |
|---|---|
| dataset with `path: derivatives/fmriprep` | `<group>/derivatives/fmriprep` (subgroup `derivatives`) |
| dataset without a path | `<group>/<dataset_id>` |
| stream instance `a_PrismaFit16001` of `dicoms` | `<group>/sourcedata/dicoms/a_PrismaFit16001` |
| study superdataset | `<group>/<dataset_id>` |

Subdatasets refer to each other with relative URLs (`../../rawdata`), so the whole tree also
resolves from any mirror with the same layout.

## Running init

```
export FAIRE_GITLAB_TOKEN=<token>      # never written to disk or to remote URLs
faire init dmp.json --platform gitlab --platform-url https://gitlab.example.org \
    --group lab/studyx --workdir ./studyx
```

The token needs the `api` scope and the right to create projects and subgroups in the group
(Maintainer or Owner). The group must already exist, e.g. created by hand to hold a group
access token: init only creates the subgroups it lacks and never looks above the group. Git authenticates with the same token through an in-process credential
helper.

`--workdir` holds one working clone per repository. It is disposable: a later run in an empty
directory clones what exists and reports only real differences. Use `--dry-run` to see what a
run would do.

## Token permissions

The commands that run outside the pipelines take a GitLab token, as `FAIRE_GITLAB_TOKEN`. A
group access token on the root group works for each; the role and scopes each needs:

| Command | Role on the group | Scopes | Used for |
|---|---|---|---|
| `faire init` | Maintainer | `api` | creating subgroups and projects, settings, pushing |
| `faire runners` | Owner | `create_runner`, plus `manage_runner` with `--reset-token` | creating runners and resetting their tokens |
| `faire index` | Developer or more, as allowed to push to `dev` | `write_repository`; `api` too with `--subdataset` | pushing the instance; creating `<instance>-samples/<sample>` repositories |

`faire index` runs on receiving hosts, so give it a token of its own,
rather than the Owner token of `faire runners`. The `index` row is read from the
code and not yet checked against a GitLab instance. Without `FAIRE_GITLAB_TOKEN`, `index`
falls back to git's own credentials, for pushing only.

The token of the CI jobs is the same variable, set on the root group (see below): a group
access token with the Maintainer role and the `api` scope.

- **Maintainer:** init protects `base`, `dev`, `pilot` and the session branches with push access
  for Maintainers, and the jobs push to them (updates, conversions, status, `faire merge`).
- **`api`:** git read and write access to the repositories over HTTPS, which includes the
  group's other repositories (subdatasets, collections) that the job token cannot reach, and the
  API calls of the jobs: opening, commenting on and closing merge requests, reading approvals,
  deleting session branches and starting pipelines downstream. `read_repository` and
  `write_repository` alone are not enough, as they give git access only.
- **Not Owner:** nothing in the jobs creates runners or changes group settings.
- A preview session's job also comments on its source session's pull request, in another
  project of the group, which the same token reaches.
- Approvals must come from someone other than the token's user (the group access token's bot),
  so reviewers are normal group members.
- Without it, a job stops at once with `FAIRE_GITLAB_TOKEN is not set in this job`. A
  protected variable is only exposed to protected branches and tags.

## What init configures on each project

- Default branch `base` for standard and derived datasets, `dev` for streams and the
  superdataset.
- Protected branches: `base`, `dev`, `pilot`, `convert/*` and `convert-pilot/*` for datasets;
  `dev` for streams; `dev`, `main` and `rel/*` for the superdataset. `git-annex` in every
  project: it records where content is and the special remotes git-annex trusts, so nobody
  may force-push it, and nobody merges into it. Protection also exposes
  protected CI variables to session branches. Nobody may merge into `dev` and `pilot`
  through GitLab: sessions reach them through the manual `merge` job (`faire merge`), which
  checks for an approval by someone other than faire's token user, so approvals work on every
  tier.
- Merge policy: merge commits only (no squash, no rebase, so run records survive) and a
  passing pipeline.
- GitLab Free cannot restrict pushes to one user, so maintainers can still push to `dev`. For
  datasets with fake dates, a server hook on self-managed instances can reject commits dated
  after 2018; otherwise `faire release` catches them before publication.
- A copy of the ma-DMP in `.faire/dmp.json` (`dmp.json` in the superdataset), from which
  pipelines derive distributions and the downstream projects to trigger. Re-running init
  updates it after an edit.

## CI variables and jobs

Set on the root group:

| Variable | Purpose |
|---|---|
| `FAIRE_GITLAB_TOKEN` | masked; faire pushes, opens merge requests and starts pipelines with it (the job token can do none of these across projects) |
| `FAIRE_IMAGE` | image running every job, whose entrypoint faire resets (`entrypoint: [""]`, so the `faire` entrypoint of faire's own image does not run `faire sh`): one with faire, DataLad, datalad-container, datalad-next (its `git-annex-remote-archivist` on the `PATH`, for archived samples) and git-annex, or a stock image plus `FAIRE_SETUP` |
| `FAIRE_ANNEX_ALLOWED_IPS` | optional; exact IP addresses separated by spaces (no ranges) that git-annex may reach although they are private, such as an internal S3 server: it sets `annex.security.allowed-ip-addresses` for the job. Without it git-annex refuses them with `does not allow accessing address` |
| `FAIRE_ENABLE_REMOTES` | optional: the special remotes of the dataset and its subdatasets that a job enables, as names or patterns separated by spaces (`collection-sensitive-*`). The RIA stores of the collection and accepted stages are created with `autoenable=false` (so a clone on a host that does not reach one does not fail, nor wait for an ssh password), and a job enables the ones it lists, failing when a listed one cannot be enabled. A listed name a dataset lacks is ignored. Unset, a job tries `collection-*` and `accepted-*` and leaves the unreachable ones alone; empty, it enables none. A release store keeps `autoenable=true` for clones made anywhere, unless it is an `ria+ssh` one. A rule or check overrides it for its job with `faire-remotes` ([rules](rules.md)). Datasets created before this keep `autoenable=true` until `git annex enableremote <name> autoenable=false` |
| `FAIRE_SETUP` | optional shell commands run first in every job, e.g. installing faire on `alpine:3` |
| `FAIRE_ARTIFACTS_EXPIRE` | optional: how long report artifacts are kept (`expire_in`, default `30 days`) |
| `FAIRE_CACHE_RUNNER` | optional: tag of the runner filling the local collection cache (see below); without it no `collection-cache` job runs |
| `FAIRE_GIT_RUNNER` | optional: tag of faire's jobs needing no annexed content (see Runners); unset or empty leaves them untagged |
| `FAIRE_DATA_RUNNER` | optional: tag of faire's jobs moving or checking annexed content; unset or empty leaves them untagged |

Every job checks out the latest head of its branch (jobs of a wave push one after the other),
resets `origin` to the project URL and removes the runner's `insteadOf` rules that rewrite
server URLs to the job token, so subdatasets and pushes authenticate with
`FAIRE_GITLAB_TOKEN` through an in-process credential helper. The templates' fixed
`.gitlab-ci.yml` and the rendered child pipelines share these steps
(`faire.tasks.BEFORE_SCRIPT`).

Runner containers have no git identity, which `git annex init` and every commit need: in a CI
job faire commits as `faire <faire@<server host>>`, through the environment of its own git
processes, unless git is configured with a `user.name` and `user.email`.

Pushes that must not start work skip CI: init's pushes (except those bringing the ma-DMP to
the superdataset's `dev`, whose pipeline fills the collection cache), task pushes within a wave, `update`'s
pushes to `base`, `dev` and `pilot`, tags, and pushes to release repositories on the same
server. Pushes that end a wave, open or update a session, or record a release start one.

A downstream trigger job runs as the user who started the pipeline, who needs the Developer
role on the downstream project. faire sets no GitLab approval rules (a paid feature): `faire
merge` checks the approval itself, so it is required on every tier.

Report artifacts (`faire-artifact`, see `docs/rules.md`) are readable by project members with
the Developer role or above (`artifacts:access: developer`). The links faire posts on merge
requests open the job's artifacts on GitLab Pages when the runner provides `CI_PAGES_DOMAIN`:
`<protocol>://<CI_PAGES_DOMAIN>/<root group>/-/<rest of the project path>/-/jobs/<id>/artifacts/<path>`, so HTML reports
display and their relative links to other artifact files resolve. Without Pages, they open
`.../-/jobs/<id>/artifacts/file/<path>`, which the instance must serve inline (a web server
rule) for HTML to display rather than download.

Release distributions may be GitLab projects (`https://<server>/<path>.git`): faire creates
them on first use. They carry git only, so their `wanted` content must live in git.

## Runners

Two variables keep the jobs that need no data off the runners holding it. A template's
`.gitlab-ci.yml` can set them, and a group variable overrides it.

| Variable | Tags the jobs |
|---|---|
| `FAIRE_GIT_RUNNER` | `update`, `status`, `check-completeness`, `merge`, `use-as-pilot`, `mark-missing-*` and the empty pipeline's `nothing` |
| `FAIRE_DATA_RUNNER` | `sync-accepted`, `release`, `tag` and `verify` |

Jobs of rules, checks and proposals take only their entry's `faire-runner`, and have no tag
without one. One runner can hold several tags.

Give a runner the storage secrets it needs in its `config.toml` rather than in GitLab
variables, which reach the jobs of every runner:

```toml
[[runners]]
  environment = ["AWS_ACCESS_KEY_ID=<key id>", "AWS_SECRET_ACCESS_KEY=<secret key>"]
```

With several S3 buckets and different credentials, give one pair per distribution title
instead (`SENSITIVE_ACCESS_KEY_ID`, `SENSITIVE_SECRET_ACCESS_KEY`, …, see
[the S3 section of the profile](profile.md)); the `AWS_*` pair stays the default.

Tags are not access control: whoever edits the CI configuration can pick any tag. Limit what
a job can reach with the mounts and credentials of each runner. Every runner also receives
`FAIRE_GITLAB_TOKEN`, which can push to protected branches and so reach any CI variable:
trust every runner you register.

### Setting up a host's runners

`faire runners` renders the `runners` template of a collection into a directory (typically
the deployment files of one host) and creates the group runners it lists:

```
export FAIRE_GITLAB_TOKEN=<group access token>
faire runners https://github.com/neurofedr8/faire-bids.git /srv/faire-runners \
    --platform gitlab --platform-url https://gitlab.example.org --group lab/study
```

The token needs the Owner role on the group and the `create_runner` scope, plus
`manage_runner` to replace the token of an existing runner. faire does not start the
containers: do that from the directory afterwards. The questions of the template (which roles
the host serves, its name, paths) are asked as for `faire bootstrap`, with the same
`--vcs-ref`, `--data`, `--data-file` and `--defaults`; the answers are kept in the directory
and used again by the next run, which overwrites the rendered files, so change the answers
rather than editing them.

The template lists its runners in `runners.yml`, one entry per runner:

```yaml
sensitive:                       # the name: it names the token below
  description: sensitive@host1   # identifies the runner in the group: unique per host
  tags: [sensitive-runner]
  protected: true                # only jobs of protected branches and tags
  run_untagged: false
  maximum_timeout: 86400         # optional: longest job it runs, in seconds
```

A job ends at its `faire-timeout` ([rules](rules.md)) or, if sooner, at the maximum job timeout of
its runner: give the runners of long rules a `maximum_timeout` at least as long. Without it the
runner keeps GitLab's default, and so does a job without `faire-timeout` (60 minutes unless the
project says otherwise). `faire report` runs in the job's `after_script`, which GitLab limits
separately.

The other files of the template hold two placeholders that faire fills in: `@TOKEN:<name>@`
is the token of the runner `<name>`, and `@ENV:<NAME>@` the value of an environment variable
of the command, which must be set. A file holding either is readable by its owner only, and
neither is printed nor kept in the answers.

- The tokens are recorded in `.faire-runners.json` of the directory. A run creates no runner
  that has one, so run it again after changing the template.
- A group that has a runner of that description and a directory without its token (lost, or
  another host's) fails; `--reset-token` replaces that runner's token.
- Without Owner access, create the runners by hand and give each token in
  `FAIRE_RUNNER_TOKEN_<NAME>` (the name upper-cased, e.g. `FAIRE_RUNNER_TOKEN_SENSITIVE`);
  faire then calls no platform (leave out `--platform`).
- `--dry-run` reports what would be created or reset and changes nothing.

The directory holds the runners' tokens and perhaps storage secrets: keep it out of git, and
remember that whoever reads it, or reaches the Docker socket a runner uses, controls the host.

## Verifying storage

`faire verify` checks that each distribution's storage holds the annexed content of the
checked-out branch (or `--ref …`) that its `wanted` expression selects:

```
faire verify                      # every distribution; exit 1 on any gap
faire verify --distribution "Site storage" --ref dev --ref v1.0
faire verify --fast               # location records only: no request to the storage
```

It reports per distribution the files wanted but never sent, and (without `--fast`) those
recorded as held but found missing when asked, with `git annex fsck --fast --from`, which
downloads nothing. It sends and drops nothing: content found missing is recorded as such and
pushed to `origin` (`--no-push` keeps that local), so the next `faire sync` of that stage sends
it again from another copy. A distribution without a remote yet, such as a release never made,
is reported as not created. The full list goes to `faire-verify.json` (`--report`).

When the dataset sets a number of copies by hand, e.g. `git annex numcopies 2` or
`* annex.numcopies=2` in `.gitattributes`, verify also reports files with fewer recorded
copies. faire never sets it.

To run it regularly, create a pipeline schedule on `dev` (CI/CD > Schedules) with the
variable `FAIRE_VERIFY=1`: such a pipeline runs only a `verify` job, whose report is kept as
an artifact. The job needs the storage credentials (e.g. `AWS_ACCESS_KEY_ID`) like sync does.
Without `--fast`, each held file costs one request to the storage.

## Local collection cache

Container images and other collections a rule reads (e.g. TemplateFlow) can be served from a
RIA store on the runner host instead of being downloaded by every job. A job clones a
collection from the store at the commit its dataset records and uses the store's annex
objects in place: nothing is copied, and the run record is the same as without a cache. When
the store lacks the commit or a needed file, the job warns and uses the online sources.

Regular runners mount the store read-only and name it in their environment
(`config.toml`):

```toml
[[runners]]
  environment = ["FAIRE_COLLECTION_CACHE=ria+file:///data/faire-cache"]
  [runners.docker]
    volumes = ["/data/faire-cache:/data/faire-cache:ro"]
```

The store is filled by the `collection-cache` job (`faire cache`) of the superdataset's `dev` pipeline,
which runs whenever init brings a new ma-DMP there. It renders every dataset's template at the
version the ma-DMP pins, mirrors each collection's branches and tags into the store and adds
the files the container entries use inside collections: images, and `faire-input` paths
without placeholders. It never removes anything, so one store serves several studies. It runs
on a dedicated runner, the only one mounting the store read-write, tagged with the group
variable `FAIRE_CACHE_RUNNER`; `limit = 1` keeps two studies from filling it at once:

```toml
[[runners]]
  limit = 1
  environment = ["FAIRE_COLLECTION_CACHE=ria+file:///data/faire-cache"]
  [runners.docker]
    volumes = ["/data/faire-cache:/data/faire-cache"]
```

To refill it regularly (a store lost or emptied, a collection updated by a new ma-DMP on
another study), create a pipeline schedule on `dev` of the superdataset (CI/CD > Schedules)
with the variable `FAIRE_CACHE=1`: such a pipeline runs only the `collection-cache` job, on the
`FAIRE_CACHE_RUNNER`, and nothing without one. A schedule is a project setting, which no
`.gitlab-ci.yml` can create:

```sh
curl --request POST --header "PRIVATE-TOKEN: $FAIRE_GITLAB_TOKEN" \
     --data-urlencode "description=faire cache" --data "ref=dev" \
     --data-urlencode "cron=0 3 * * 0" "$GITLAB_URL/api/v4/projects/<id>/pipeline_schedules"
curl --request POST --header "PRIVATE-TOKEN: $FAIRE_GITLAB_TOKEN" \
     --data "key=FAIRE_CACHE" --data "value=1" \
     "$GITLAB_URL/api/v4/projects/<id>/pipeline_schedules/<schedule id>/variables"
```

Recent git-annex refuses to send files while a special remote that a clone enabled by itself
is unverified. `faire cache` confirms the special remotes a collection declares without
checking their configuration: collections are trusted and public, and faire only pushes with
explicit `copy --to`. A compromised collection could retarget such a remote; pinning its
expected configuration in the ma-DMP is future work.

Files a tool fetches on its own at run time are neither cached nor available from a cache
clone: list them as `faire-input` (e.g.
`code/templateflow/tpl-MNI152NLin2009cAsym/*_T1w.nii.gz`), which also records them in the run
record.

## Testing against a GitLab instance

`tests/test_gitlab_live.py` runs one session from indexing to a release tag on a real GitLab
with the rendered pipelines. Set `FAIRE_TEST_GITLAB_URL`, `FAIRE_TEST_GITLAB_TOKEN` (a group
access token, Owner, `api` scope) and optionally `FAIRE_TEST_GITLAB_GROUP` (default
`faire_dev`). It works in a new subgroup, pushes this working tree there for `FAIRE_SETUP` to
install on `alpine:3`, and deletes the subgroup afterwards unless `FAIRE_TEST_KEEP` is set. A
run takes about 30 minutes.

With `FAIRE_TEST_GIT_RUNNER` and `FAIRE_TEST_DATA_RUNNER` (tags of online runners that can run
the jobs) the subgroup also gets the variables of the same names, and every job of the run must
carry the tag of its role and have run on a runner holding it. A shorter test of that, on a plain
repository (about 10 minutes), runs with `-k roles`.

When a new instrument is added to the ma-DMP, init creates its project and opens a merge request
`faire/register-<stream>-<instance>` on every dataset derived from the stream.

Secrets for storage hosts are CI variables set by operators; they never appear in the ma-DMP.
