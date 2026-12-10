# Deriving a dataset template

This is faire's base dataset template: the fixed CI, `.gitattributes` and an answers file,
and no rule or check. To make a template of your own:

1. Copy this directory into a new git repository (or start from `standard` or `derivative`,
   which are copies of it with placeholder rules).
2. Add the questions your template needs to `copier.yml`; the ma-DMP answers them in
   `faire.template.data`.
3. Declare a container collection and your rules and checks in `.datalad/config`
   (see the commented example there).
4. To keep commit dates from disclosing when data was acquired, enable DataLad fake dates
   with `datalad.fake-dates = true` in `.datalad/config`: faire then fake-dates every commit
   and tag from the dataset's first, and `faire release` fails on any real date. Storage
   remotes that run git-annex themselves (siblings over SSH) currently record real dates in
   the `git-annex` branch.
5. Keep `.gitlab-ci.yml` as is: it only runs `faire plan` and executes its output.
6. Tag a version and reference repository and tag from the ma-DMP.

## Values from the ma-DMP

Besides your questions, any `.jinja` file can use `dataset_id`, `title` and `meta`:

| `meta` key | Value |
|---|---|
| `contact.name`, `contact.mbox` | the plan's contact |
| `description` | the dataset's description, else the plan's |
| `authors` | list of names: the dataset's creators, then the plan's contributors |
| `license` | license reference of the first `release` distribution declaring one |
| `funding` | list of `funder, grant` identifiers of the plan's projects |
| `external_sources` | list of identifiers the dataset is derived from outside the plan |

Every key is present, empty when the plan has no value, so give your own fallback:

```jinja
{{ meta.description or 'TODO: describe the dataset.' }}
```

In JSON files, escape values with `tojson`, and leave out fields with a strict format
(DOI, URL) rather than filling them with a placeholder:

```jinja
{
  "Authors": {{ (meta.authors or ['TODO: authors']) | tojson }}
  {%- if meta.license %},
  "License": {{ meta.license | tojson }}
  {%- endif %}
}
```

These values are written when a dataset is created; later edits are made in the dataset.

This file is excluded from rendered datasets.
