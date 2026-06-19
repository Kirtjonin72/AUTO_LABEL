from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from backend.config import MINING_SEARCH_BATCH_SIZE, OPENVERSE_API_BASE, OPENVERSE_SEARCH_DELAY_MS
from backend.retrieval.base import BaseImageDataset
from backend.retrieval.http_client import mining_request_headers
from backend.retrieval.openverse_auth import (
    fetch_openverse_access_token,
    openverse_credentials_configured,
)
from backend.retrieval.openverse_metadata import OpenverseImageMeta

logger = logging.getLogger(__name__)

_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}
_MAX_PAGE_SIZE = 500
_SEARCH_RETRY_DELAYS = (0.0, 1.5, 3.0, 6.0, 10.0)


class OpenverseDataset(BaseImageDataset):
    """Openverse image search via the official REST API (API-only, no catalog scraping)."""

    name = "openverse"

    def __init__(self) -> None:
        self._page = 1
        self._seen: set[str] = set()
        self._last_batch_metadata: dict[str, OpenverseImageMeta] = {}
        self._client: httpx.Client | None = None

    def is_available(self) -> bool:
        return openverse_credentials_configured()

    def reset(self) -> None:
        self._page = 1
        self._seen.clear()
        self._last_batch_metadata = {}

    def last_batch_metadata(self) -> dict[str, OpenverseImageMeta]:
        return dict(self._last_batch_metadata)

    def _client_or_create(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=30.0,
                headers=mining_request_headers(),
                follow_redirects=True,
            )
        return self._client

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        self._last_batch_metadata = {}
        batch_size = min(max(top_k, MINING_SEARCH_BATCH_SIZE), _MAX_PAGE_SIZE)
        references: list[str] = []

        while len(references) < top_k:
            page_results = self._fetch_page(query, page_size=batch_size)
            if not page_results:
                break

            for item in page_results:
                url = self._image_url_from_result(item)
                if not url or url in self._seen:
                    continue
                self._seen.add(url)
                self._last_batch_metadata[url] = OpenverseImageMeta.from_api_result(item)
                references.append(url)
                if len(references) >= top_k:
                    break

            if len(page_results) < batch_size:
                break
            self._page += 1
            if OPENVERSE_SEARCH_DELAY_MS > 0:
                time.sleep(OPENVERSE_SEARCH_DELAY_MS / 1000.0)

        logger.info("Openverse: returned %s candidates for %r", len(references), query)
        return references

    def _fetch_page(self, query: str, *, page_size: int) -> list[dict[str, Any]]:
        params = {
            "q": query.strip(),
            "license_type": "commercial",
            "filter_dead": "true",
            "page": str(self._page),
            "page_size": str(page_size),
        }
        search_url = f"{OPENVERSE_API_BASE.rstrip('/')}/images/"

        last_error: Exception | None = None
        for attempt, delay in enumerate(_SEARCH_RETRY_DELAYS):
            if delay > 0:
                time.sleep(delay)
            try:
                token = fetch_openverse_access_token(force_refresh=attempt > 0)
                headers = {
                    **mining_request_headers(),
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                }
                response = self._client_or_create().get(
                    search_url,
                    params=params,
                    headers=headers,
                )
                if response.status_code in {401, 429} and attempt < len(_SEARCH_RETRY_DELAYS) - 1:
                    if response.status_code == 429:
                        logger.warning(
                            "Openverse rate limit (429) on page %s, retry %s/%s",
                            self._page,
                            attempt + 1,
                            len(_SEARCH_RETRY_DELAYS),
                        )
                    last_error = httpx.HTTPStatusError(
                        f"{response.status_code}",
                        request=response.request,
                        response=response,
                    )
                    continue
                response.raise_for_status()
                payload = response.json()
                results = payload.get("results")
                if not isinstance(results, list):
                    return []
                return [item for item in results if isinstance(item, dict)]
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Openverse search failed (page=%s attempt=%s): %s",
                    self._page,
                    attempt + 1,
                    exc,
                )

        if last_error is not None:
            logger.warning("Openverse search exhausted retries: %s", last_error)
        return []

    @staticmethod
    def _image_url_from_result(item: dict[str, Any]) -> str | None:
        filetype = str(item.get("filetype") or "").lower().strip(".")
        if filetype and filetype not in _IMAGE_EXTENSIONS:
            return None

        url = str(item.get("url") or "").strip()
        if not url:
            url = str(item.get("thumbnail") or "").strip()
        if not url:
            return None

        width = int(item.get("width") or 0)
        height = int(item.get("height") or 0)
        if width and height and (width < 64 or height < 64):
            return None
        return url
