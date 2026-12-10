# Tasks

## 1. Command

- [x] 1.1 Add the render of `kind=dmp` into a temporary directory in `templates.py`, passing the creation time and given answers; verify tests with a small template repository cover the written plan, the ref option and a repository without a `dmp` template
- [x] 1.2 Add `faire bootstrap` to `cli.py` (output file, `--vcs-ref`, `--data`, `--data-file`, `--defaults`); verify tests cover each scenario of the spec
- [x] 1.3 Document the command and the `dmp` kind convention (answers file omitted, how to pin) in `docs/`; verify the documented command runs as written

## 2. faire-bids (separate repository)

- [x] 2.1 Add the `dmp` kind: questions in `copier.yml` and `dmp/dmp.json.jinja` (design tables); verify tests render and `faire validate` MRI, diffusion, MEG with anatomy and behaviour-only answers, with each public release choice, and that every dataset is pinned
- [x] 2.2 Verify `bids` renders and plans without a DICOM stream, fixing the template if needed
- [x] 2.3 Point the README's "Use from a ma-DMP" section to `faire bootstrap`; verify the documented command runs as written

## 3. Integration

- [x] 3.1 Run `faire bootstrap` interactively, then `faire init` on its result in a scratch directory
