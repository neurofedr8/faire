# Design

## Context

`templates.context(unit)` is the only input to rendering besides template data; init and the collection cache both use it. Copier renders with `unsafe=False`, and a missing nested value raises in Jinja.

## Goals / Non-Goals

See proposal.md.

## Decisions

- **A normalised `meta`, not the raw ma-DMP.** With raw objects, every template would need guards for each optional level (`dmp.project[0].funding` raises when `project` is absent), and would repeat the same fallbacks. A raw pass-through can be added if a template needs a field `meta` lacks.
- **Parsed in `plan.py`**, as a field of each planned dataset, so `context(unit)` keeps its signature and every caller gets it.
- **TODO text belongs to templates.** faire passes empty values: `{{ meta.description or 'TODO: describe the dataset.' }}`. In JSON, `{{ (meta.authors or ['TODO']) | tojson }}`; formatted fields (DOI, URL) are better omitted than filled with TODO.
- **Mapping:**

| `meta` | ma-DMP, first non-empty |
|---|---|
| `contact` | `dmp.contact` |
| `description` | dataset `description`, `dmp.description` |
| `authors` | names in dataset `creator` then `dmp.contributor`, merged, each once |
| `license` | first `license_ref` among the dataset's `release` distributions |
| `funding` | `dmp.project[].funding[]`, as funder identifier and grant identifier |
| `external_sources` | `IsDerivedFrom` identifiers outside the plan whose type is not `other` |

## Risks / Trade-offs

- Contributors are not necessarily authors (data managers, for instance) and all are listed → the seeded file can be edited.
- `domain-template-repos-and-updates` re-renders existing datasets with recorded answers. `meta` is not recorded, so a ma-DMP edit between creation and update could cause conflicts or be lost → that change has to decide which `meta` both renders use.
- A template using `meta` fails to render with a faire that lacks it → release faire before tagging such a template.
