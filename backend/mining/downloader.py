from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def purge_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not purge %s: %s", path, exc)


def purge_directory(path: Path) -> None:
    if not path.is_dir():
        return
    for item in path.iterdir():
        if item.is_file():
            purge_file(item)
