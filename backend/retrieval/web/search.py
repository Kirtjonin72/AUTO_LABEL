"""
Image search over the open web.

Bing Images is queried through ``primp`` with a Chrome TLS fingerprint: plain
HTTP clients get a generic page that ignores the query and pagination
(Firecrawl solves the same problem with its ``tlsclient`` engine).

Like Firecrawl's search, results are over-fetched across several query
variants and pages, and each round's lists are merged with reciprocal rank
fusion so images that several variants agree on come first.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from backend.config import MINING_PHOTOS_ONLY, MINING_SEARCH_PAGES
from backend.retrieval.web.urls import (
    ImageCandidate,
    dedup_key,
    is_stock_photo_url,
    looks_like_content_image,
)

logger = logging.getLogger(__name__)

_RRF_K = 60
_BING_URL = "https://www.bing.com/images/async"
_BING_PAGE_SIZE = 35
_BING_METADATA = re.compile(r'\bm="(\{[^"]+\})"')
_RETRY_DELAYS = (0.5, 1.5, 3.0)
_QUERY_SUFFIXES = ("", " photo", " real photo", " close up", " outdoors", " high resolution")


class ImageSearchEngine(Protocol):
    name: str

    def search(self, query: str, *, offset: int) -> list[ImageCandidate]: ...


def query_variants(prompt: str) -> list[str]:
    base = " ".join(prompt.split())
    if not base:
        return []
    variants: list[str] = []
    for suffix in _QUERY_SUFFIXES:
        candidate = f"{base}{suffix}"
        if suffix.strip() and suffix.strip() in base.lower():
            continue
        if candidate not in variants:
            variants.append(candidate)
    return variants


def rrf_merge(result_lists: Sequence[Sequence[ImageCandidate]]) -> list[ImageCandidate]:
    """Reciprocal rank fusion (k=60) keyed by normalized image URL."""
    scores: dict[str, float] = {}
    first_seen: dict[str, ImageCandidate] = {}
    for results in result_lists:
        for rank, candidate in enumerate(results):
            key = dedup_key(candidate.image_url)
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank + 1)
            first_seen.setdefault(key, candidate)
    ordered = sorted(scores, key=lambda key: -scores[key])
    return [first_seen[key] for key in ordered]


class BingImageSearch:
    name = "bing"

    def __init__(self, *, photos_only: bool = MINING_PHOTOS_ONLY, timeout: float = 15.0) -> None:
        self._photos_only = photos_only
        self._timeout = timeout
        self._local = threading.local()

    def search(self, query: str, *, offset: int) -> list[ImageCandidate]:
        params = {
            "q": query,
            "first": str(offset + 1),
            "count": str(_BING_PAGE_SIZE),
            "async": "1",
        }
        if self._photos_only:
            params["qft"] = "+filterui:photo-photo"

        last_error: Exception | None = None
        for delay in (*_RETRY_DELAYS, None):
            try:
                response = self._http().get(_BING_URL, params=params)
                if response.status_code == 200:
                    return _parse_bing(response.text, query)
                last_error = RuntimeError(f"Bing returned HTTP {response.status_code}")
                if response.status_code not in {429, 500, 502, 503, 504}:
                    break
            except Exception as exc:
                last_error = exc
                self._local.client = None
            if delay is not None:
                time.sleep(delay)
        logger.warning("Bing image search failed for %r: %s", query, last_error)
        return []

    def _http(self):
        client = getattr(self._local, "client", None)
        if client is None:
            import primp

            client = primp.Client(
                impersonate="chrome",
                impersonate_os="windows",
                timeout=self._timeout,
                follow_redirects=True,
            )
            self._local.client = client
        return client


def _parse_bing(text: str, query: str) -> list[ImageCandidate]:
    candidates: list[ImageCandidate] = []
    for raw in _BING_METADATA.findall(text):
        try:
            item = json.loads(html.unescape(raw))
        except ValueError:
            continue
        image_url = item.get("murl")
        if not isinstance(image_url, str) or not looks_like_content_image(image_url):
            continue
        if is_stock_photo_url(item.get("purl")):
            continue
        candidates.append(
            ImageCandidate(
                image_url=image_url,
                page_url=item.get("purl") or None,
                title=str(item.get("t") or "").strip(),
                thumbnail_url=item.get("turl") or None,
                origin="search",
                query=query,
            )
        )
    return candidates


class WebImageSearch:
    """Yields fused rounds of fresh candidates: page N of every query variant."""

    def __init__(
        self,
        prompt: str,
        engine: ImageSearchEngine,
        *,
        max_pages: int = MINING_SEARCH_PAGES,
    ) -> None:
        self._engine = engine
        self._variants = query_variants(prompt)
        self._max_pages = max(1, max_pages)
        self._page = 0
        self._dry: set[str] = set()
        self._returned: set[str] = set()
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, len(self._variants)),
            thread_name_prefix="web-search",
        )

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    @property
    def exhausted(self) -> bool:
        return self._page >= self._max_pages or len(self._dry) >= len(self._variants)

    @property
    def current_query(self) -> str:
        return self._variants[0] if self._variants else ""

    def next_round(self) -> list[ImageCandidate]:
        if self.exhausted:
            return []
        offset = self._page * _BING_PAGE_SIZE
        self._page += 1
        active = [variant for variant in self._variants if variant not in self._dry]
        searches = [
            self._pool.submit(self._engine.search, variant, offset=offset) for variant in active
        ]
        result_lists: list[list[ImageCandidate]] = []
        for variant, future in zip(active, searches):
            try:
                results = future.result()
            except Exception as exc:
                logger.warning("Image search failed for %r: %s", variant, exc)
                results = []
            fresh = [c for c in results if dedup_key(c.image_url) not in self._returned]
            if not fresh:
                self._dry.add(variant)
                continue
            result_lists.append(fresh)
        merged = rrf_merge(result_lists)
        self._returned.update(dedup_key(c.image_url) for c in merged)
        logger.info(
            "Web search round %s: %s new candidates from %s variants",
            self._page,
            len(merged),
            len(result_lists),
        )
        return merged
