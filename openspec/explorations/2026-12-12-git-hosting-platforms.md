# Exploration: git hosting platforms for a multi-repo, git-aware pipeline

Date: 2026-12-12. Status: thought experiment, no decision taken. Nothing in this file changes code or specs.

Saved from a conversation. Links were checked by HTTP status on the date above; a few vendor pages block scripts (403/406) and were read through alternatives.

## Question 1: could GitLab be replaced, and by what?

The user asked whether GitLab, or any classic forge, is the right host for faire, and what newer git platforms (Cloudflare Artifacts, Cursor Origin) could support a multi-repo pipeline.

**What faire uses from GitLab today** (`docs/gitlab.md`, `src/faire/platform/`):

| Job | What GitLab provides | Where it strains |
|---|---|---|
| Git storage | One project per dataset or stream instance, group hierarchy, relative submodule URLs | Fine at today's scale; annexed content lives elsewhere |
| Orchestration | Per-project pipelines, downstream triggers, waves, child pipelines | A DAG across repos is built from triggers between projects: fragile, hard to see whole |
| Execution near data | Tagged runners (`FAIRE_GIT_RUNNER`, `FAIRE_DATA_RUNNER`) that connect outward | Strongest point |
| Governance | Protected branches, merge requests, `faire merge` approval check | GitLab Free cannot restrict pushes or set approval rules |
| Identity and tokens | Group variables, `FAIRE_GITLAB_TOKEN` | Job token cannot work across projects, so one broad token runs everything |

**Options considered:**
- **Agent git stores** (Cloudflare Artifacts, Freestyle, Entire, Git0): good for cheap, short-lived repos; no near-data runners, no governance; maturity low.
- **Cursor Origin**: tied to the Cursor editor and paid teams, no CI; weakest fit.
- **Forges with better multi-repo models**: Gerrit + Zuul (cross-repo testing, `Depends-On`); Forgejo/Gitea with Actions (self-hostable per institution).
- **Separate orchestrator** (Temporal, Argo, Buildkite): forge keeps storage and governance; workflow engine owns the DAG; per-job scoped credentials.
- **Platforms that version data** (Pachyderm, lakeFS, Hugging Face Hub, DagsHub): close in concept, but leave DataLad/git-annex interoperability behind.
- **DataLad-native without a forge** (RIA stores over SSH plus an orchestrator): scales, stays on-site, but no web review UI.

**Recommendation at that point:** split the platform interface by job (storage, orchestration, governance, execution, identity) so providers can be mixed; replace orchestration and identity before storage; treat agent git stores as optional scratch space; use Zuul as the benchmark for a forge treating many repos as one pipeline.

## Question 2: a deeper dive, "with max thinking"

The user reported broken links from the first answer. Results of the link check:

- Broken and replaced: `freestyle.sh/products/git` (404; use `freestyle.sh/docs/git.md`), `github.com/sutyum/Git0` (404; dropped).
- Redirected: `cursor.com/docs/origin` now resolves to `docs.grok.com/build/agents-window/origin`. Cursor was acquired by SpaceX (reported June 2026), and Origin is described as "Grok Build's git forge".
- Other sources checked and kept: Cloudflare blog, limits, pricing, event subscriptions, build-on-push, data localization, TechCrunch, DigitalOcean, The Next Web, The Register, DataLad blog, Codeberg, DataLad Hub, GitLab docs, Radicle CI broker, InfoQ, Zuul, Temporal, Globus, GitHub docs, OpenNeuro.
- Dropped as unverifiable or dead: a tangled.org docs path (404); an elifesciences article (406, not re-checked); a geekwire article (403).

**Key findings:**

1. faire already plans from git state alone (`plan()` in `src/faire/tasks.py`); the GitLab and GitHub renderers only translate the plan into CI config. The forge provides five services: git hosting, push events, runner placement, review and approvals, identity and secrets.
2. Where scale actually bites: the real wall is multi-site credentials. Every runner holds `FAIRE_GITLAB_TOKEN`, and tags are not access control. Git metadata is also pseudonymized personal data, so where the host lives matters more than its speed.
3. The loop is event-driven (each wave starts the next pipeline). A reconciler that recomputes what is due from refs would make the platform choice matter much less.

**Cloudflare Artifacts (confirmed in its docs):**
- Repos created via API; per-repo `read`/`write` tokens; forking; one shared workflow can run for every repo in a namespace; namespace can be pinned to `eu`, `us` or `fedramp` at creation.
- No execution near data (Cloudflare sandboxes); no review UI.
- Limits: 1 GB per repo for repos created on or after 2026-09-29 (10 GB before); 64 MiB and 50,000 objects per push; 32 MiB per file; 100,000 entries per folder; flat names (no `/`).
- Per-repo limit was cut tenfold during beta. Verdict: copy the model, do not adopt the product yet.

**Cursor Origin:** early beta, paid plans, owner changed within months of launch. Not a fit.

**Entire:** distributed git network previewed July 2026; Trails review launched October 2026; self-hosting on the roadmap only.

**Freestyle:** scoped identities, push triggers to webhooks; no self-hosting found; data location unknown.

**Other families:**
- forgejo-aneksajo (runs DataLad Hub): native git-annex, Forgejo Actions; beta.
- Zuul: cross-repo gating; heavy to operate.
- Temporal: durable workflows, per-site task queues; you build logs and review.
- Globus Compute + Flows: identity-mapped endpoints on HPC; not git-aware.
- Radicle: CI on the node holding the repo; private repos reported readable in cleartext by an on-path attacker (InfoQ, September 2026).
- Tangled: knots (hosts) and spindles (CI); private-repo support unclear.
- OpenNeuro: DataLad service with a GitHub org as mirror; precedent for control plane plus forge mirrors.

**GitLab fine-grained job tokens:** GA since 18.3. Merge request access is read-only; pushing with a job token requires enabling a setting and does not trigger pipelines. Partial help only.

**Two end-states:**
- **A. Classic forges per institution (low risk):** GitLab or forgejo-aneksajo; faire as reconciler; a queue per site for jobs; a token broker.
- **B. AI-era control plane (most elastic):** Artifacts EU namespace, session forks, push events to a queue, workers per site, faire or mirrored forge for review. Beta limits and a US vendor.

**Recommendation:** option A, borrowing B's ideas: per-task tokens, one shared workflow definition, isolated session branches.

**Cheap checks before committing:**
1. Time a wave: waiting for pipeline start, job startup, compute.
2. Measure the largest dataset: object count, `git-annex` branch size, largest push, against Artifacts limits.
3. Run `faire plan --ci-render github` against a forgejo-aneksajo instance to measure porting work.
4. Estimate pipelines per day: repos × sessions × waves.

## Open questions

- Target scale: datasets and stream instances per study, number of studies and sites.
- Whether a site may hold a personal-data index outside its own jurisdiction.
- Whether Entire's self-hosting ships; whether Artifacts' limits change again.
