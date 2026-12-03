"""Quieter DataLad logs: drop progress updates ("Receiving objects: 42%"), keep the rest.

DataLad logs every progress update at INFO for its progress bars. Its own handler shows them
only on a terminal, but any other handler (a CI job's log capture, pytest) would keep them all.
A logger's filters apply to the records it creates only, hence one filter per logger."""

from __future__ import annotations

import logging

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


def without_progress_updates(record: logging.LogRecord) -> bool:
    return not hasattr(record, "dlm_progress_update")


def quiet_progress() -> None:
    for name in PROGRESS_LOGGERS:
        logger = logging.getLogger(name)
        if without_progress_updates not in logger.filters:
            logger.addFilter(without_progress_updates)
