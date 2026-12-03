import logging

from datalad.log import log_progress

import faire  # noqa: F401  (installs the filters)


def test_progress_updates_dropped(caplog):
    logger = logging.getLogger("datalad.gitrepo")
    with caplog.at_level(logging.INFO, logger="datalad.gitrepo"):
        log_progress(logger.info, "p", "Start receiving objects", total=10, label="x", unit="")
        log_progress(logger.info, "p", "Receiving objects: 50%", update=5)
        log_progress(logger.info, "p", "Finished receiving objects")
        logger.info("other information")
    assert [r.getMessage() for r in caplog.records] == [
        "Start receiving objects", "Finished receiving objects", "other information"]
