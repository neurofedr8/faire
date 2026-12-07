# Proposal

## Why

A DICOM receiver such as `storescp` writes each session to a new folder in a shared incoming directory and can run a command when the study ends. `faire index` only takes the parent directory, which would re-scan every session ever received and pick up sessions still arriving. Passing the session folder instead makes each of its files and series folders a separate item.

## What Changes

- `faire index --item <dataset> <directory>` treats `<directory>` itself as the only item.

## Capabilities

### New Capabilities

### Modified Capabilities
- `data-indexing`: single-item indexing.

## Impact

`indexing.py`, `cli.py`, `docs/lifecycle.md`. Without `--item`, indexing is unchanged.
