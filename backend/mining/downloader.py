from __future__ import annotations

import logging
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)


async def download_image(client: httpx.AsyncClient, url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    response = await client.get(url, follow_redirects=True, timeout=45.0)
    response.raise_for_status()
    content = response.content
    if len(content) < 1024:
        raise ValueError("Downloaded image is too small")
    dest.write_bytes(content)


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
