from __future__ import annotations

import logging
import ipaddress
import shutil
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from backend.config import (
    MINING_DOWNLOAD_TIMEOUT,
    MINING_MAX_DOWNLOAD_BYTES,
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
_MAX_REDIRECTS = 10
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
                follow_redirects=False,
                timeout=timeout,
                limits=limits,
                headers=mining_request_headers(),
                trust_env=False,
            )
        return _DOWNLOAD_CLIENT


@dataclass(frozen=True)
class _PinnedRemoteRequest:
    url: str
    host_header: str
    sni_hostname: str


def _is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    effective_ip = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) else None
    effective_ip = effective_ip or ip
    return not (
        effective_ip.is_loopback
        or effective_ip.is_private
        or effective_ip.is_link_local
        or effective_ip.is_multicast
        or effective_ip.is_reserved
        or effective_ip.is_unspecified
        or not effective_ip.is_global
    )


def _validate_remote_url(url: str) -> _PinnedRemoteRequest:
    """Validate a remote URL and pin it to one public DNS result."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS URLs are allowed")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("URL must contain a valid host without credentials")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL contains an invalid port") from exc

    try:
        addresses = list(
            dict.fromkeys(
                item[4][0]
                for item in socket.getaddrinfo(
                    parsed.hostname,
                    port or (443 if parsed.scheme.lower() == "https" else 80),
                    type=socket.SOCK_STREAM,
                )
            )
        )
    except socket.gaierror as exc:
        raise ValueError("URL host could not be resolved") from exc
    if not addresses:
        raise ValueError("URL host could not be resolved")

    for address in addresses:
        if not _is_public_address(address):
            raise ValueError("URL resolves to a non-public network address")

    pinned_address = addresses[0]
    pinned_host = f"[{pinned_address}]" if ":" in pinned_address else pinned_address
    pinned_url = parsed._replace(netloc=f"{pinned_host}:{port}" if port else pinned_host)
    return _PinnedRemoteRequest(
        url=pinned_url.geturl(),
        host_header=parsed.netloc,
        sni_hostname=parsed.hostname,
    )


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
    _purge(dest)

    for attempt in range(_MAX_DOWNLOAD_ATTEMPTS):
        acquired = False
        if governor is not None:
            governor.acquire_download()
            acquired = True
        try:
            current_url = url
            for redirect_count in range(_MAX_REDIRECTS + 1):
                pinned = _validate_remote_url(current_url)
                with client.stream(
                    "GET",
                    pinned.url,
                    headers={
                        "Host": pinned.host_header,
                        "Connection": "close",
                    },
                    extensions={"sni_hostname": pinned.sni_hostname},
                    follow_redirects=False,
                ) as response:
                    if response.status_code == 429:
                        if governor is not None:
                            governor.record_429(response)
                        else:
                            time.sleep(5.0)
                        raise httpx.HTTPStatusError(
                            "429 Too Many Requests",
                            request=response.request,
                            response=response,
                        )
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            response.raise_for_status()
                        if redirect_count >= _MAX_REDIRECTS:
                            raise ValueError("Too many download redirects")
                        current_url = urljoin(current_url, location)
                        continue

                    response.raise_for_status()
                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        try:
                            declared_size = int(content_length)
                        except ValueError as exc:
                            raise ValueError("Invalid Content-Length header") from exc
                        if declared_size > MINING_MAX_DOWNLOAD_BYTES:
                            raise ValueError("Downloaded image exceeds the size limit")

                    downloaded = 0
                    with dest.open("wb") as output:
                        for chunk in response.iter_bytes():
                            downloaded += len(chunk)
                            if downloaded > MINING_MAX_DOWNLOAD_BYTES:
                                raise ValueError("Downloaded image exceeds the size limit")
                            output.write(chunk)
                    if downloaded < 1024:
                        raise ValueError("Downloaded image is too small")
                    break
            else:
                raise ValueError("Too many download redirects")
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
            _purge(dest)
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
