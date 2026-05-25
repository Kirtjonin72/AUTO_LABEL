from __future__ import annotations

import logging
from pathlib import Path

import httpx

from backend.mining.types import ImageCandidate

logger = logging.getLogger(__name__)


async def download_image(client: httpx.AsyncClient, url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    response = await client.get(url, follow_redirects=True, timeout=45.0)
    response.raise_for_status()
    content = response.content
    if len(content) < 1024:
        raise ValueError("Downloaded image is too small")
    dest.write_bytes(content)


def stage_candidate_image(candidate: ImageCandidate, dest: Path) -> None:
    """Write a mining candidate to disk from URL, bytes, or a local file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if candidate.local_path is not None:
        dest.write_bytes(candidate.local_path.read_bytes())
    elif candidate.image_bytes is not None:
        if len(candidate.image_bytes) < 1024:
            raise ValueError("ImageNet image is too small")
        dest.write_bytes(candidate.image_bytes)
    else:
        raise ValueError("Candidate has no image payload")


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
