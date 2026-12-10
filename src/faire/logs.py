"""faire's log level, and quieter DataLad logs.

DataLad's progress updates ("Receiving objects: 42%") are dropped, the rest is kept.

DataLad logs every progress update at INFO for its progress bars. Its own handler shows them
only on a terminal, but any other handler (a CI job's log capture, pytest) would keep them all.
A logger's filters apply to the records it creates only, hence one filter per logger."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

# DataLad loggers reporting progress updates
PROGRESS_LOGGERS = (
    "datalad.gitrepo",
    "datalad.annex",
    "datalad.core.distributed.clone",
    "datalad.core.distributed.push",
    "datalad.distribution.utils",
    "datalad.local.unlock",
    "datalad.parallel",
    "datalad.repodates",
)


LEVEL_ENV = "FAIRE_LOG_LEVEL"
DATALAD_LEVEL_ENV = "DATALAD_LOG_LEVEL"


def parse_level(value: str) -> int:
    """The level named ``value`` ("debug"), or its number ("8")."""
    if value.isdigit():
        return int(value)
    level = logging.getLevelName(value.upper())  # a string back when the name is unknown
    if not isinstance(level, int):
        raise ValueError(f"{LEVEL_ENV}={value!r} is not a log level name or number")
    return level


@contextmanager
def log_level(verbosity: int = 0) -> Iterator[None]:
    """Log faire and DataLad at the level of ``-v`` (``verbosity``) or ``FAIRE_LOG_LEVEL``.

    The level is left in the environment for the faire processes started inside the block.
    ``DATALAD_LOG_LEVEL``, when set, keeps deciding for DataLad. With neither a flag nor
    ``FAIRE_LOG_LEVEL`` nothing changes.
    """
    saved = os.environ.get(LEVEL_ENV)
    value = ("info" if verbosity == 1 else "debug") if verbosity else saved
    if not value:
        yield
        return
    level = parse_level(value)
    import datalad  # noqa: F401  (sets its own level when first imported: before ours)

    faire, datalad_log = logging.getLogger("faire"), logging.getLogger("datalad")
    levels = faire.level, datalad_log.level
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("[%(levelname)s] %(name)s: %(message)s"))
    try:
        os.environ[LEVEL_ENV] = value
        faire.addHandler(handler)
        faire.setLevel(level)
        if not os.environ.get(DATALAD_LEVEL_ENV):
            datalad_log.setLevel(level)
        yield
    finally:
        faire.removeHandler(handler)
        faire.setLevel(levels[0])
        datalad_log.setLevel(levels[1])
        if saved is None:
            os.environ.pop(LEVEL_ENV, None)
        else:
            os.environ[LEVEL_ENV] = saved


def without_progress_updates(record: logging.LogRecord) -> bool:
    return not hasattr(record, "dlm_progress_update")


def quiet_progress() -> None:
    for name in PROGRESS_LOGGERS:
        logger = logging.getLogger(name)
        if without_progress_updates not in logger.filters:
            logger.addFilter(without_progress_updates)
