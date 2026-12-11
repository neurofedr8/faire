# Tasks

## 1. Tool (container collection)

- [ ] 1.1 Read the sidecars and `scans.tsv` of a real converted session; record in design.md which fields hold a date, and change the scope if sidecars do
- [ ] 1.2 Write `src/anonymize/dates.py` per the design, with tests on scratch git-annex datasets: first session, second session, back-dated session, rerun, `n/a` rows, two sessions on one day; verify they pass and that no test leaves an untagged file with a real date
- [ ] 1.3 Run it in the `heudiconv` image on a scratch dataset; verify the tag is gone only from the rewritten file and the old content stays tagged

## 2. faire-bids (separate repository)

- [ ] 2.1 Add the `anonymize` rule to `bids/.datalad/config.jinja` on `sensitive-runner`, after `heudiconv` and the rules that add rows to `scans.tsv`; verify the template tests list it
- [ ] 2.2 Describe it in the README and `docs/setup.md`; verify the docs build
- [ ] 2.3 Remove the `scans.tsv` risk from the `restricted-content` design

## 3. Integration

- [ ] 3.1 Convert two sessions of one participant, and a third acquired earlier, on a real GitLab; verify the open store holds all three `scans.tsv`, the first dated `1800-01-01` and the third before it
