"""
Hardened HTTP fetching for web images and pages.

Every hop (including redirects) is resolved and pinned to one public IP, so a
search result can never make the backend talk to the local network. On top of
that, modelled on Firecrawl's fetch engine:

* browser-like headers with a ``Referer`` (many CDNs refuse hotlinked images);
* the body is trusted over ``Content-Type``: image bytes are sniffed, so HTML
  block pages served as ``image/jpeg`` are rejected;
* errors are classified as fatal (404, DNS, not an image...) or transient
  (timeouts, resets, 5xx, 429), and only transient ones are retried with
  0.5 s / 1.5 s / 3 s backoff;
* at most ``MINING_PER_HOST_CONNECTIONS`` requests run against one host;
* ``robots.txt`` is honoured for HTML pages (not for image files).
"""

from __future__ import annotations

import ipaddress
import logging
import random
import re
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from backend.config import (
    MINING_DOWNLOAD_TIMEOUT,
    MINING_DOWNLOAD_WORKERS,
    MINING_MAX_DOWNLOAD_BYTES,
    MINING_MAX_PAGE_BYTES,
    MINING_PER_HOST_CONNECTIONS,
)

logger = logging.getLogger(__name__)

ROBOTS_USER_AGENT = "AUTOLABEL"

_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Safari/605.1.15",
)
_IMAGE_ACCEPT = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
_PAGE_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"

_MAX_REDIRECTS = 10
_RETRY_DELAYS = (0.5, 1.5, 3.0)
_MIN_IMAGE_BYTES = 1024
_RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

_DOWNLOAD_CLIENT: httpx.Client | None = None
_DOWNLOAD_CLIENT_LOCK = threading.Lock()
_HOST_SLOTS: dict[str, threading.BoundedSemaphore] = {}
_HOST_SLOTS_LOCK = threading.Lock()
_ROBOTS: dict[str, RobotFileParser | None] = {}
_ROBOTS_LOCK = threading.Lock()


class FetchError(Exception):
    """A failed fetch; ``retryable`` is True for transient network problems."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class FetchAborted(FetchError):
    """The caller asked to stop while the request was running."""


@dataclass(frozen=True)
class _PinnedRemoteRequest:
    url: str
    host_header: str
    sni_hostname: str


@dataclass(frozen=True)
class FetchedBody:
    final_url: str
    content: bytes
    content_type: str


def sniff_image_type(head: bytes) -> str | None:
    """Image format from magic bytes (Firecrawl ``image-formats.ts``), or None."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "avif"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1"):
        return "heic"
    if head[:2] == b"BM":
        return "bmp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    return None


def download_image(
    url: str,
    dest: Path,
    *,
    referer: str | None = None,
    abort: threading.Event | None = None,
) -> str:
    """Download ``url`` to ``dest`` and return the sniffed image format."""
    body = _fetch_with_retries(
        url,
        accept=_IMAGE_ACCEPT,
        referer=referer,
        max_bytes=MINING_MAX_DOWNLOAD_BYTES,
        abort=abort,
        expect_image=True,
    )
    image_format = sniff_image_type(body.content[:16])
    if image_format is None:
        raise FetchError("Response is not an image")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body.content)
    return image_format


def fetch_page(url: str, *, abort: threading.Event | None = None) -> tuple[str, str]:
    """Fetch an HTML page; returns ``(final_url, html)``."""
    body = _fetch_with_retries(
        url,
        accept=_PAGE_ACCEPT,
        referer=None,
        max_bytes=MINING_MAX_PAGE_BYTES,
        abort=abort,
        expect_image=False,
    )
    content_type = body.content_type.lower()
    if content_type and "html" not in content_type and "xml" not in content_type:
        raise FetchError(f"Not an HTML page ({content_type})")
    return body.final_url, _decode_html(body.content, body.content_type)


def allowed_by_robots(page_url: str, *, abort: threading.Event | None = None) -> bool:
    """``robots.txt`` check, cached per origin; unreadable robots allows all."""
    parts = urlsplit(page_url)
    origin = f"{parts.scheme}://{parts.netloc}".lower()
    with _ROBOTS_LOCK:
        cached = _ROBOTS.get(origin, ...)
    if cached is ...:
        cached = _load_robots(origin, abort)
        with _ROBOTS_LOCK:
            _ROBOTS[origin] = cached
    return cached is None or cached.can_fetch(ROBOTS_USER_AGENT, page_url)


def _load_robots(origin: str, abort: threading.Event | None) -> RobotFileParser | None:
    try:
        body = _fetch_once(
            f"{origin}/robots.txt",
            accept="text/plain,*/*;q=0.5",
            referer=None,
            max_bytes=512 * 1024,
            abort=abort,
            expect_image=False,
        )
    except FetchError:
        return None
    parser = RobotFileParser()
    parser.parse(body.content.decode("utf-8", errors="replace").splitlines())
    return parser


def _fetch_with_retries(url: str, **kwargs) -> FetchedBody:
    abort: threading.Event = kwargs.get("abort") or threading.Event()
    for delay in (*_RETRY_DELAYS, None):
        try:
            return _fetch_once(url, **kwargs)
        except FetchAborted:
            raise
        except FetchError as exc:
            if not exc.retryable or delay is None:
                raise
            logger.debug("Retrying %s in %.1fs: %s", url, delay, exc)
            if abort.wait(delay):
                raise FetchAborted("Stopped") from exc
    raise AssertionError("unreachable")


def _fetch_once(
    url: str,
    *,
    accept: str,
    referer: str | None,
    max_bytes: int,
    abort: threading.Event | None,
    expect_image: bool,
) -> FetchedBody:
    client = _download_client()
    headers = {
        "User-Agent": random.choice(_USER_AGENTS),
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        # One TCP/TLS session per pinned request: a pooled connection to a
        # shared CDN IP could otherwise be reused for a different hostname.
        "Connection": "close",
    }
    if referer:
        headers["Referer"] = referer

    current_url = url
    for _ in range(_MAX_REDIRECTS + 1):
        pinned = _validate_remote_url(current_url)
        host = urlsplit(current_url).hostname or ""
        with _host_slot(host):
            try:
                with client.stream(
                    "GET",
                    pinned.url,
                    headers={**headers, "Host": pinned.host_header},
                    extensions={"sni_hostname": pinned.sni_hostname},
                    follow_redirects=False,
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError(f"Redirect without location ({response.status_code})")
                        current_url = urljoin(current_url, location)
                        continue
                    _raise_for_status(response.status_code)
                    content = _read_capped(response, max_bytes, abort, expect_image)
                    return FetchedBody(
                        final_url=current_url,
                        content=content,
                        content_type=response.headers.get("content-type", ""),
                    )
            except httpx.TimeoutException as exc:
                raise FetchError(f"Timed out: {exc}", retryable=True) from exc
            except httpx.TransportError as exc:
                raise FetchError(f"Connection failed: {exc}", retryable=True) from exc
    raise FetchError("Too many redirects")


def _raise_for_status(status: int) -> None:
    if 200 <= status < 300:
        return
    raise FetchError(f"HTTP {status}", retryable=status in _RETRYABLE_STATUS)


def _read_capped(
    response: httpx.Response,
    max_bytes: int,
    abort: threading.Event | None,
    expect_image: bool,
) -> bytes:
    declared = response.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > max_bytes:
                raise FetchError("Response exceeds the size limit")
        except ValueError as exc:
            raise FetchError("Invalid Content-Length header") from exc

    chunks: list[bytes] = []
    size = 0
    sniffed = not expect_image
    for chunk in response.iter_bytes():
        if abort is not None and abort.is_set():
            raise FetchAborted("Stopped")
        size += len(chunk)
        if size > max_bytes:
            raise FetchError("Response exceeds the size limit")
        chunks.append(chunk)
        if not sniffed and size >= 16:
            if sniff_image_type(b"".join(chunks)[:16]) is None:
                raise FetchError("Response is not an image")
            sniffed = True
    content = b"".join(chunks)
    if expect_image and len(content) < _MIN_IMAGE_BYTES:
        raise FetchError("Image is too small")
    return content


def _decode_html(content: bytes, content_type: str) -> str:
    charset = None
    match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    if match:
        charset = match.group(1)
    else:
        meta = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", content[:4096], re.IGNORECASE)
        if meta:
            charset = meta.group(1).decode("ascii", errors="ignore")
    try:
        return content.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


@contextmanager
def _host_slot(host: str) -> Iterator[None]:
    with _HOST_SLOTS_LOCK:
        slot = _HOST_SLOTS.setdefault(
            host.lower(),
            threading.BoundedSemaphore(MINING_PER_HOST_CONNECTIONS),
        )
    with slot:
        yield


def _download_client() -> httpx.Client:
    global _DOWNLOAD_CLIENT
    with _DOWNLOAD_CLIENT_LOCK:
        if _DOWNLOAD_CLIENT is None:
            _DOWNLOAD_CLIENT = httpx.Client(
                follow_redirects=False,
                timeout=httpx.Timeout(MINING_DOWNLOAD_TIMEOUT, connect=5.0),
                limits=httpx.Limits(
                    max_connections=max(8, MINING_DOWNLOAD_WORKERS * 2),
                    max_keepalive_connections=0,
                ),
                trust_env=False,
            )
        return _DOWNLOAD_CLIENT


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
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise FetchError("Only HTTP and HTTPS URLs are allowed")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise FetchError("URL must contain a valid host without credentials")
    try:
        port = parsed.port
    except ValueError as exc:
        raise FetchError("URL contains an invalid port") from exc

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
        raise FetchError("URL host could not be resolved") from exc
    if not addresses:
        raise FetchError("URL host could not be resolved")
    for address in addresses:
        if not _is_public_address(address):
            raise FetchError("URL resolves to a non-public network address")

    pinned_address = addresses[0]
    pinned_host = f"[{pinned_address}]" if ":" in pinned_address else pinned_address
    pinned_url = parsed._replace(netloc=f"{pinned_host}:{port}" if port else pinned_host)
    return _PinnedRemoteRequest(
        url=pinned_url.geturl(),
        host_header=parsed.netloc,
        sni_hostname=parsed.hostname,
    )
