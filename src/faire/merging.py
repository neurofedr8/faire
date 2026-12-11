"""git merge drivers for tables (TSV) and JSON files changed on two branches.

A dataset opts files in with ``.gitattributes``: ``merge=faire-tsv`` or ``merge=faire-json``,
optionally ``faire-key=<column>[,<column>]`` and ``faire-conflict=keep``. git runs a driver only
where ``merge.<name>.driver`` is set, which :func:`drivers` does around faire's own merges.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import sys
from contextlib import contextmanager
from pathlib import Path

from datalad.runner.exception import CommandError
from datalad.support.gitrepo import GitRepo

logger = logging.getLogger("faire.merging")

KINDS = ("tsv", "json")
# the side of a merge that is already established: "ours" or "theirs"; unset in hand merges
KEEP = "FAIRE_MERGE_KEEP"
MISSING = object()
EMPTY = ("", "n/a")


class Conflict(Exception):
    """The two sides cannot be merged."""


def _choose(ours, theirs, keep: str | None, where: str):
    if keep is None:
        raise Conflict(f"both sides changed {where}")
    return ours if keep == "ours" else theirs


# -- tables ------------------------------------------------------------------------------------


def _table(text: str, side: str) -> tuple[list[str], list[dict[str, str]]]:
    if text.startswith("/annex/objects/"):
        raise Conflict(f"{side} is annexed")
    lines = text.splitlines()
    if not lines:
        return [], []
    columns = lines[0].split("\t")
    if len(set(columns)) != len(columns):
        raise Conflict(f"{side} repeats a column")
    rows = []
    for number, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        if len(cells) != len(columns):
            raise Conflict(f"{side} line {number} has {len(cells)} cells for "
                           f"{len(columns)} columns")
        rows.append(dict(zip(columns, cells, strict=True)))
    return columns, rows


def _by_key(rows: list[dict[str, str]], key: list[str], side: str) -> dict[tuple, dict]:
    out = {}
    for row in rows:
        value = tuple(row[c] for c in key)
        if value in out:
            raise Conflict(f"{side} repeats the key {', '.join(value)}")
        out[value] = row
    return out


def _cell(base: str | None, ours: str, theirs: str, keep: str | None, where: str) -> str:
    if ours == theirs or theirs == base:
        return ours
    if ours == base or ours in EMPTY:
        return theirs
    if theirs in EMPTY:
        return ours
    return _choose(ours, theirs, keep, where)


def merge_table(base: str, ours: str, theirs: str, key: list[str] | None = None,
                keep: str | None = None) -> str:
    """Three-way merge of two TSV files, row by row on ``key`` (default: the first column) and
    cell by cell. ``keep`` names the side whose value wins a disagreement."""
    tables = {side: _table(text, side)
              for side, text in (("base", base), ("ours", ours), ("theirs", theirs))}
    headers = [columns for columns, _ in tables.values() if columns]
    if not headers:
        return ""
    if key is None:
        if len({columns[0] for columns in headers}) > 1:
            raise Conflict("the first column differs")
        key = headers[0][:1]
    if missing := [c for columns in headers for c in key if c not in columns]:
        raise Conflict(f"no key column {missing[0]}")
    before, mine, other = (_by_key(rows, key, side) for side, (_, rows) in tables.items())
    base_columns, our_columns, their_columns = (columns for columns, _ in tables.values())
    columns = our_columns + [c for c in their_columns if c not in our_columns]

    def full(row):  # a column a side lacks counts as n/a
        return {c: row.get(c, "n/a") for c in columns}

    merged = {}
    for value in [*mine, *(v for v in other if v not in mine)]:
        old = full(before[value]) if value in before else None
        if value in mine and value in other:
            a, b = full(mine[value]), full(other[value])
            merged[value] = {c: _cell(old and old[c], a[c], b[c], keep,
                                      f"{c} of {', '.join(value)}") for c in columns}
            continue
        row = full(mine[value] if value in mine else other[value])
        if old is None:
            merged[value] = row
        elif row != old:
            raise Conflict(f"{', '.join(value)} was deleted on one side and changed on the other")
    order = list(merged)
    if list(mine) == sorted(mine) and list(other) == sorted(other):
        order.sort()
    # a column one side removed goes away unless the other filled it
    removed = {c for c in base_columns
               if (c not in our_columns or c not in their_columns)
               and all(row[c] in EMPTY for row in merged.values())}
    columns = [c for c in columns if c not in removed]
    lines = [columns] + [[merged[v][c] for c in columns] for v in order]
    return "".join("\t".join(line) + "\n" for line in lines)


# -- JSON --------------------------------------------------------------------------------------


def _unique(pairs: list[tuple]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("repeated object key")
    return out


def _json(text: str, side: str):
    if not text.strip():
        return MISSING
    try:
        return json.loads(text, object_pairs_hook=_unique)
    except ValueError as exc:
        raise Conflict(f"{side} cannot be parsed: {exc}") from exc


def _same(a, b) -> bool:  # == would take 1, 1.0 and true for one another
    if a is MISSING or b is MISSING:
        return a is b
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _value(base, ours, theirs, keep: str | None, where: str):
    if _same(ours, theirs) or _same(theirs, base):
        return ours
    if _same(ours, base):
        return theirs
    if isinstance(ours, dict) and isinstance(theirs, dict):
        old = base if isinstance(base, dict) else {}
        keys = [*ours, *(k for k in theirs if k not in ours)]
        if list(ours) == sorted(ours) and list(theirs) == sorted(theirs):
            keys.sort()
        out = {k: _value(old.get(k, MISSING), ours.get(k, MISSING), theirs.get(k, MISSING),
                         keep, f"{where}.{k}" if where else k) for k in keys}
        return {k: v for k, v in out.items() if v is not MISSING}
    if ours is MISSING or theirs is MISSING:
        raise Conflict(f"{where} was deleted on one side and changed on the other")
    return _choose(ours, theirs, keep, where or "the whole document")


def merge_json(base: str, ours: str, theirs: str, keep: str | None = None) -> str:
    """Three-way merge of two JSON documents by object key; other values merge as a whole."""
    values = [_json(t, s) for t, s in ((base, "base"), (ours, "ours"), (theirs, "theirs"))]
    merged = _value(*values, keep, "")
    return json.dumps(merged, indent=2, ensure_ascii=False) + "\n"


# -- git ---------------------------------------------------------------------------------------


def run_driver(kind: str, base: str, ours: str, theirs: str, path: str) -> None:
    """What git runs as ``faire merge-driver <kind> %O %A %B %P``: write the merge to ``ours``,
    or leave conflict markers there and raise :class:`Conflict`."""
    repo = GitRepo(".")
    fields = repo.call_git(["check-attr", "-z", "faire-key", "faire-conflict", "--", path],
                           read_only=True).split("\0")
    attrs = dict(zip(fields[1::3], fields[2::3], strict=False))
    keep = os.environ.get(KEEP) if attrs.get("faire-conflict") == "keep" else None
    texts = [Path(p).read_text(encoding="utf-8", errors="surrogateescape")
             for p in (base, ours, theirs)]
    try:
        if kind == "tsv":
            key = attrs.get("faire-key", "unspecified")
            merged = merge_table(*texts, None if key in ("unspecified", "set", "unset")
                                 else key.split(","), keep)
        else:
            merged = merge_json(*texts, keep)
    except Conflict:
        _mark(repo, base, ours, theirs, texts)
        raise
    Path(ours).write_text(merged, encoding="utf-8", errors="surrogateescape")


def _mark(repo: GitRepo, base: str, ours: str, theirs: str, texts: list[str]) -> None:
    try:
        repo.call_git(["merge-file", "-q", "-L", "ours", "-L", "base", "-L", "theirs",
                       ours, base, theirs])
    except CommandError as exc:
        logger.debug("the lines of %s conflict: %s", ours, exc)
        return  # git wrote its markers
    # the lines merge cleanly but the content does not: mark it all, so it is not committed as is
    mine, other = (t if t.endswith("\n") else t + "\n" for t in texts[1:])
    Path(ours).write_text(f"<<<<<<< ours\n{mine}=======\n{other}>>>>>>> theirs\n",
                          encoding="utf-8", errors="surrogateescape")


def _command(kind: str) -> str:
    # -c would put the dataset (git's working directory) on the import path
    code = ("import sys; sys.path[:] = [p for p in sys.path if p]; "
            "from faire.cli import main; main()")
    return (f"{shlex.quote(sys.executable)} -c {shlex.quote(code)} "
            f"merge-driver {kind} %O %A %B %P")


@contextmanager
def drivers(ds, keep: str | None = None):
    """Merge in ``ds`` with faire's drivers; ``keep`` is the side already established."""
    for kind in KINDS:
        ds.config.set(f"merge.faire-{kind}.driver", _command(kind), scope="local")
    previous = os.environ.pop(KEEP, None)
    if keep:
        os.environ[KEEP] = keep
    try:
        yield
    finally:
        os.environ.pop(KEEP, None)
        if previous is not None:
            os.environ[KEEP] = previous
