from __future__ import annotations

import logging
import shutil
from pathlib import Path
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def is_remote_reference(reference: str) -> bool:
    parsed = urlparse(reference)
    return parsed.scheme in {"http", "https"}


def resolve_reference(reference: str, cache_dir: Path, cache_key: str) -> Path | None:
    """
    Materialize a candidate reference to a local file inside ``cache_dir``.

    Returns None when the reference cannot be resolved (corrupt file, bad URL, etc.).
    """
    cache_dir.mkdir(parents=True, exist_ok=True)

    if is_remote_reference(reference):
        dest = cache_dir / f"{cache_key}.jpg"
        try:
            _download_url(reference, dest)
            return dest
        except Exception as exc:
            logger.debug("Download failed for %s: %s", reference, exc)
            _purge(dest)
            return None

    path = Path(reference)
    if not path.is_file():
        logger.debug("Local candidate missing: %s", reference)
        return None

    suffix = path.suffix.lower() or ".jpg"
    if suffix not in _IMAGE_SUFFIXES:
        logger.debug("Unsupported local image type: %s", reference)
        return None

    dest = cache_dir / f"{cache_key}{suffix}"
    try:
        if path.resolve() == dest.resolve():
            return dest
        shutil.copy2(path, dest)
        return dest
    except OSError as exc:
        logger.debug("Could not stage local file %s: %s", reference, exc)
        _purge(dest)
        return None


def _download_url(url: str, dest: Path) -> None:
    with httpx.Client(follow_redirects=True, timeout=45.0) as client:
        response = client.get(url)
        response.raise_for_status()
        content = response.content
        if len(content) < 1024:
            raise ValueError("Downloaded image is too small")
        dest.write_bytes(content)


def _purge(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
