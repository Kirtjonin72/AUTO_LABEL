from __future__ import annotations

import logging
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import httpx

from backend.config import (
    MINING_DOWNLOAD_TIMEOUT,
    MINING_DOWNLOAD_WORKERS,
    WIKIMEDIA_DOWNLOAD_WORKERS,
)
from backend.retrieval.http_client import mining_request_headers

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
_DOWNLOAD_RETRY_DELAYS = (0.0, 1.5, 3.0, 6.0, 10.0)
_DOWNLOAD_CLIENT: httpx.Client | None = None
_DOWNLOAD_CLIENT_LOCK = threading.Lock()


def is_remote_reference(reference: str) -> bool:
    parsed = urlparse(reference)
    return parsed.scheme in {"http", "https"}


def _download_client() -> httpx.Client:
    global _DOWNLOAD_CLIENT
    with _DOWNLOAD_CLIENT_LOCK:
        if _DOWNLOAD_CLIENT is None:
            timeout = httpx.Timeout(MINING_DOWNLOAD_TIMEOUT, connect=5.0)
            limits = httpx.Limits(
                max_connections=max(4, MINING_DOWNLOAD_WORKERS * 2),
                max_keepalive_connections=max(4, MINING_DOWNLOAD_WORKERS),
            )
            _DOWNLOAD_CLIENT = httpx.Client(
                follow_redirects=True,
                timeout=timeout,
                limits=limits,
                headers=mining_request_headers(),
            )
        return _DOWNLOAD_CLIENT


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


def resolve_references_parallel(
    references: list[str],
    cache_dir: Path,
    *,
    source_name: str,
) -> list[Path]:
    """Download or copy candidate references concurrently."""
    if not references:
        return []

    def stage_one(reference: str) -> Path | None:
        cache_key = f"{source_name}_{abs(hash(reference))}"
        return resolve_reference(reference, cache_dir, cache_key)

    workers = _download_workers_for(source_name, len(references))
    if workers <= 1:
        return [path for reference in references if (path := stage_one(reference)) is not None]

    staged: list[Path] = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(stage_one, reference) for reference in references]
        for future in as_completed(futures):
            try:
                path = future.result()
            except Exception as exc:
                logger.debug("Parallel staging failed: %s", exc)
                continue
            if path is not None:
                staged.append(path)
    return staged


def _download_workers_for(source_name: str, reference_count: int) -> int:
    if source_name == "wikimedia":
        cap = WIKIMEDIA_DOWNLOAD_WORKERS
    else:
        cap = MINING_DOWNLOAD_WORKERS
    return min(cap, reference_count)


def _download_url(url: str, dest: Path) -> None:
    client = _download_client()
    last_error: Exception | None = None
    for attempt, delay in enumerate(_DOWNLOAD_RETRY_DELAYS):
        if delay > 0:
            time.sleep(delay)
        try:
            response = client.get(url)
            if response.status_code == 429:
                logger.debug(
                    "Wikimedia rate limit (429) for %s, retry %s/%s",
                    url[:96],
                    attempt + 1,
                    len(_DOWNLOAD_RETRY_DELAYS),
                )
                last_error = httpx.HTTPStatusError(
                    "429 Too Many Requests",
                    request=response.request,
                    response=response,
                )
                continue
            response.raise_for_status()
            content = response.content
            if len(content) < 1024:
                raise ValueError("Downloaded image is too small")
            dest.write_bytes(content)
            return
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                last_error = exc
                continue
            raise
        except Exception as exc:
            last_error = exc
            if attempt >= len(_DOWNLOAD_RETRY_DELAYS) - 1:
                raise
    if last_error is not None:
        raise last_error


def _purge(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
