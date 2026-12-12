"""Record step: the log format that the load commands share."""

from __future__ import annotations

import logging


def set_up_command_log() -> None:
    """Send INFO and above to the console, each line with its time and its level."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
