# Proposal

## Why

Templates only see a dataset's identifier, title and instrument, so contact, description, authors or license already written in the ma-DMP have to be typed again in every dataset.

## What Changes

- Templates get a `meta` value, taken from the ma-DMP, to use in any file with ordinary template syntax. Every key is always present, empty when the plan says nothing, so each template chooses its own fallback text.
- The values seed a dataset when it is created. Later edits are made in the dataset.
- The reference templates' READMEs show contact and description, with TODO text when missing.

Non-goals: propagating later ma-DMP edits into rendered files, post-render scripts or template tasks, new profile fields.

## Capabilities

### New Capabilities

### Modified Capabilities
- `project-init`: templates are rendered with plan metadata, applied at creation only.
- `dataset-templates`: reference READMEs filled from that metadata.

## Impact

`plan.py` and `templates.py` (render context), reference templates and `base/TEMPLATE.md`. `faire-bids` (separate repository) uses the values in its raw and study datasets. No new dependency.
