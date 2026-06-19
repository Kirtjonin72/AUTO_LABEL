from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx

from backend.config import (
    WIKIMEDIA_API_REQUESTS_PER_MIN,
    WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC,
    WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS,
)

logger = logging.getLogger(__name__)

_MIN_RETRY_AFTER_SEC = 5.0
_RECOVERY_INTERVAL_SEC = 60.0


def parse_retry_after(response: httpx.Response) -> float:
    """Return seconds to wait per Wikimedia Retry-After policy."""
    header = response.headers.get("Retry-After", "").strip()
    if not header:
        return _MIN_RETRY_AFTER_SEC
    if header.isdigit():
        return max(float(header), _MIN_RETRY_AFTER_SEC)
    try:
        retry_at = parsedate_to_datetime(header)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        delta = retry_at.timestamp() - time.time()
        return max(delta, _MIN_RETRY_AFTER_SEC)
    except (TypeError, ValueError, OverflowError):
        return _MIN_RETRY_AFTER_SEC


class _TokenBucket:
    def __init__(self, rate_per_sec: float, *, burst: float | None = None) -> None:
        self._rate = max(rate_per_sec, 0.01)
        self._capacity = burst if burst is not None else max(self._rate * 2.0, 1.0)
        self._tokens = self._capacity
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self, amount: float = 1.0) -> float:
        waited = 0.0
        while True:
            with self._lock:
                now = time.monotonic()
                elapsed = now - self._last
                self._last = now
                self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
                if self._tokens >= amount:
                    self._tokens -= amount
                    return waited
                deficit = amount - self._tokens
                sleep_for = deficit / self._rate
            time.sleep(sleep_for)
            waited += sleep_for

    def scale_rate(self, factor: float) -> None:
        with self._lock:
            self._rate = max(self._rate * factor, 0.01)


@dataclass
class GovernorMetrics:
    api_wait_ms: float = 0.0
    download_wait_ms: float = 0.0
    rate_limit_429_count: int = 0
    effective_download_workers: int = 3
    api_rate_per_min: float = 180.0
    download_rate_per_sec: float = 4.5


class WikimediaRateGovernor:
    """Thread-safe rate limiter for Wikimedia API search and file downloads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._api_sem = threading.Semaphore(1)
        self._max_download_workers = WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS
        self._effective_download_workers = self._max_download_workers
        self._download_sem = threading.Semaphore(self._effective_download_workers)
        api_rate_per_sec = WIKIMEDIA_API_REQUESTS_PER_MIN / 60.0
        self._api_bucket = _TokenBucket(api_rate_per_sec, burst=max(api_rate_per_sec * 3, 3.0))
        self._download_bucket = _TokenBucket(
            WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC,
            burst=max(WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC * 2, 3.0),
        )
        self._metrics = GovernorMetrics(
            effective_download_workers=self._effective_download_workers,
            api_rate_per_min=float(WIKIMEDIA_API_REQUESTS_PER_MIN),
            download_rate_per_sec=WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC,
        )
        self._last_429_at: float | None = None
        self._last_success_at = time.monotonic()

    def reset(self) -> None:
        with self._lock:
            self._effective_download_workers = self._max_download_workers
            self._download_sem = threading.Semaphore(self._effective_download_workers)
            api_rate_per_sec = WIKIMEDIA_API_REQUESTS_PER_MIN / 60.0
            self._api_bucket = _TokenBucket(api_rate_per_sec, burst=max(api_rate_per_sec * 3, 3.0))
            self._download_bucket = _TokenBucket(
                WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC,
                burst=max(WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC * 2, 3.0),
            )
            self._metrics = GovernorMetrics(
                effective_download_workers=self._effective_download_workers,
                api_rate_per_min=float(WIKIMEDIA_API_REQUESTS_PER_MIN),
                download_rate_per_sec=WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC,
            )
            self._last_429_at = None
            self._last_success_at = time.monotonic()

    @property
    def effective_download_workers(self) -> int:
        with self._lock:
            return self._effective_download_workers

    def acquire_api(self) -> None:
        if not self._api_sem.acquire(blocking=False):
            self._api_sem.acquire()
        try:
            wait = self._api_bucket.acquire()
            with self._lock:
                self._metrics.api_wait_ms += wait * 1000.0
        except Exception:
            self._api_sem.release()
            raise

    def release_api(self) -> None:
        self._api_sem.release()

    def acquire_download(self) -> None:
        if not self._download_sem.acquire(blocking=False):
            self._download_sem.acquire()
        try:
            wait = self._download_bucket.acquire()
            with self._lock:
                self._metrics.download_wait_ms += wait * 1000.0
        except Exception:
            self._download_sem.release()
            raise

    def release_download(self) -> None:
        self._download_sem.release()

    def record_429(self, response: httpx.Response) -> None:
        delay = parse_retry_after(response)
        logger.warning(
            "Wikimedia rate limit (429), Retry-After %.1fs",
            delay,
        )
        with self._lock:
            self._metrics.rate_limit_429_count += 1
            self._last_429_at = time.monotonic()
            if self._effective_download_workers > 1:
                self._effective_download_workers -= 1
                self._metrics.effective_download_workers = self._effective_download_workers
            self._api_bucket.scale_rate(0.8)
            self._download_bucket.scale_rate(0.8)
        time.sleep(delay)

    def record_success(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._last_success_at = now
            if self._last_429_at is None:
                return
            if now - self._last_429_at < _RECOVERY_INTERVAL_SEC:
                return
            if self._effective_download_workers < self._max_download_workers:
                self._effective_download_workers += 1
                self._metrics.effective_download_workers = self._effective_download_workers
                logger.info(
                    "Wikimedia governor: recovered download workers to %s",
                    self._effective_download_workers,
                )
            self._last_429_at = None

    def metrics_snapshot(self) -> dict[str, float | int]:
        with self._lock:
            return {
                "api_wait_ms": round(self._metrics.api_wait_ms, 1),
                "download_wait_ms": round(self._metrics.download_wait_ms, 1),
                "429_count": self._metrics.rate_limit_429_count,
                "effective_download_workers": self._metrics.effective_download_workers,
            }

    def progress_suffix(self) -> str:
        metrics = self.metrics_snapshot()
        if (
            metrics["429_count"] == 0
            and metrics["api_wait_ms"] < 2000
            and metrics["download_wait_ms"] < 2000
        ):
            return ""
        return (
            f" · Wikimedia: {metrics['effective_download_workers']}/"
            f"{self._max_download_workers} dl · 429: {metrics['429_count']}"
        )


_governor: WikimediaRateGovernor | None = None
_governor_lock = threading.Lock()


def get_governor() -> WikimediaRateGovernor:
    global _governor
    with _governor_lock:
        if _governor is None:
            _governor = WikimediaRateGovernor()
        return _governor


def reset_governor() -> None:
    get_governor().reset()
