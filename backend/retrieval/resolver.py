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
    WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS,
)
from backend.retrieval.http_client import mining_request_headers
from backend.retrieval.openverse_metadata import OpenverseImageMeta, write_sidecar_for_staged_image
from backend.retrieval.wikimedia_rate_governor import get_governor

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
_MAX_DOWNLOAD_ATTEMPTS = 5
_DOWNLOAD_CLIENT: httpx.Client | None = None
_DOWNLOAD_CLIENT_LOCK = threading.Lock()


def is_remote_reference(reference: str) -> bool:
    parsed = urlparse(reference)
    return parsed.scheme in {"http", "https"}


def _download_client() -> httpx.Client:
    global _DOWNLOAD_CLIENT
    with _DOWNLOAD_CLIENT_LOCK:
        if _DOWNLOAD_CLIENT is None:
            pool = max(WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS, MINING_DOWNLOAD_WORKERS)
            timeout = httpx.Timeout(MINING_DOWNLOAD_TIMEOUT, connect=5.0)
            limits = httpx.Limits(
                max_connections=max(4, pool * 2),
                max_keepalive_connections=max(4, pool),
            )
            _DOWNLOAD_CLIENT = httpx.Client(
                follow_redirects=True,
                timeout=timeout,
                limits=limits,
                headers=mining_request_headers(),
            )
        return _DOWNLOAD_CLIENT


def resolve_reference(
    reference: str,
    cache_dir: Path,
    cache_key: str,
    *,
    use_wikimedia_governor: bool = False,
) -> Path | None:
    """
    Materialize a candidate reference to a local file inside ``cache_dir``.

    Returns None when the reference cannot be resolved (corrupt file, bad URL, etc.).
    """
    cache_dir.mkdir(parents=True, exist_ok=True)

    if is_remote_reference(reference):
        dest = cache_dir / f"{cache_key}.jpg"
        try:
            _download_url(reference, dest, use_wikimedia_governor=use_wikimedia_governor)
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
    metadata_by_reference: dict[str, OpenverseImageMeta] | None = None,
) -> list[Path]:
    """Download or copy candidate references concurrently."""
    if not references:
        return []

    use_wikimedia = source_name == "wikimedia"

    def stage_one(reference: str) -> Path | None:
        cache_key = f"{source_name}_{abs(hash(reference))}"
        path = resolve_reference(
            reference,
            cache_dir,
            cache_key,
            use_wikimedia_governor=use_wikimedia,
        )
        if path is not None and metadata_by_reference is not None:
            meta = metadata_by_reference.get(reference)
            if meta is not None:
                write_sidecar_for_staged_image(path, meta)
        return path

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


def reset_download_client() -> None:
    global _DOWNLOAD_CLIENT
    with _DOWNLOAD_CLIENT_LOCK:
        if _DOWNLOAD_CLIENT is not None:
            _DOWNLOAD_CLIENT.close()
            _DOWNLOAD_CLIENT = None


def _download_workers_for(source_name: str, reference_count: int) -> int:
    if source_name == "wikimedia":
        cap = min(
            get_governor().effective_download_workers,
            WIKIMEDIA_DOWNLOAD_WORKERS,
            WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS,
        )
        return min(max(1, cap), reference_count)
    return min(MINING_DOWNLOAD_WORKERS, reference_count)


def _download_url(url: str, dest: Path, *, use_wikimedia_governor: bool = False) -> None:
    client = _download_client()
    governor = get_governor() if use_wikimedia_governor else None
    last_error: Exception | None = None

    for attempt in range(_MAX_DOWNLOAD_ATTEMPTS):
        acquired = False
        if governor is not None:
            governor.acquire_download()
            acquired = True
        try:
            response = client.get(url)
            if response.status_code == 429:
                if governor is not None:
                    governor.record_429(response)
                else:
                    time.sleep(5.0)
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
            if governor is not None:
                governor.record_success()
            return
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                if governor is not None:
                    governor.record_429(exc.response)
                last_error = exc
                continue
            raise
        except Exception as exc:
            last_error = exc
            if attempt >= _MAX_DOWNLOAD_ATTEMPTS - 1:
                raise
        finally:
            if acquired and governor is not None:
                governor.release_download()
    if last_error is not None:
        raise last_error


def _purge(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
