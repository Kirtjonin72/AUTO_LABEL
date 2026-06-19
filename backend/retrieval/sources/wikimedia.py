from __future__ import annotations

import logging

import httpx

from backend.config import MINING_SEARCH_BATCH_SIZE, WIKIMEDIA_THUMB_WIDTH
from backend.retrieval.base import BaseImageDataset
from backend.retrieval.http_client import mining_request_headers
from backend.retrieval.wikimedia_rate_governor import get_governor
from backend.services.mining_contact import mining_contact_configured

logger = logging.getLogger(__name__)

_COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_PAGE_CAP = 50
_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_MAX_SEARCH_ATTEMPTS = 4


class WikimediaCommonsDataset(BaseImageDataset):
    """Wikimedia Commons file search via the public MediaWiki API."""

    name = "wikimedia"

    def __init__(self) -> None:
        self._continue: dict[str, str] | None = None
        self._seen: set[str] = set()
        self._client: httpx.Client | None = None

    def is_available(self) -> bool:
        return mining_contact_configured()

    def reset(self) -> None:
        self._continue = None
        self._seen.clear()

    @property
    def has_more_pages(self) -> bool:
        return self._continue is not None

    def _client_or_create(self) -> httpx.Client:
        headers = mining_request_headers()
        if self._client is None:
            self._client = httpx.Client(
                timeout=30.0,
                headers=headers,
                follow_redirects=True,
            )
        else:
            self._client.headers.update(headers)
        return self._client

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        batch_size = min(max(top_k, MINING_SEARCH_BATCH_SIZE), _PAGE_CAP)
        params: dict[str, str] = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": "6",
            "gsrlimit": str(batch_size),
            "prop": "imageinfo",
            "iiprop": "url|mime|size|thumburl",
            "iiurlwidth": str(WIKIMEDIA_THUMB_WIDTH),
        }
        if self._continue:
            params.update(self._continue)

        governor = get_governor()
        last_error: Exception | None = None
        payload: dict | None = None

        for attempt in range(_MAX_SEARCH_ATTEMPTS):
            governor.acquire_api()
            try:
                response = self._client_or_create().get(_COMMONS_API, params=params)
                if response.status_code == 403:
                    logger.warning(
                        "Wikimedia Commons blocked the request (403). "
                        "Configure a valid contact email for the HTTP User-Agent."
                    )
                    return []
                if response.status_code == 429:
                    governor.record_429(response)
                    last_error = httpx.HTTPStatusError(
                        "429 Too Many Requests",
                        request=response.request,
                        response=response,
                    )
                    continue
                response.raise_for_status()
                governor.record_success()
                payload = response.json()
                break
            except httpx.HTTPStatusError as exc:
                last_error = exc
                if exc.response.status_code == 429:
                    governor.record_429(exc.response)
                    continue
                logger.warning("Wikimedia Commons search failed: %s", exc)
                return []
            except Exception as exc:
                logger.warning("Wikimedia Commons search failed: %s", exc)
                return []
            finally:
                governor.release_api()
        else:
            if last_error is not None:
                logger.warning("Wikimedia Commons search exhausted retries: %s", last_error)
            return []

        if payload is None:
            return []

        continue_block = payload.get("continue")
        if isinstance(continue_block, dict):
            self._continue = {
                key: str(value)
                for key, value in continue_block.items()
                if key != "continue"
            }
        else:
            self._continue = None

        pages = (payload.get("query") or {}).get("pages") or {}
        references: list[str] = []
        for page in pages.values():
            if int(page.get("ns", -1)) != 6:
                continue
            imageinfo = page.get("imageinfo") or []
            if not imageinfo:
                continue
            info = imageinfo[0]
            mime = str(info.get("mime") or "").lower()
            if mime and mime not in _IMAGE_MIMES:
                continue
            size = int(info.get("size") or 0)
            if size and size < 2048:
                continue

            url = str(info.get("thumburl") or info.get("url") or "").strip()
            if not url or url in self._seen:
                continue
            self._seen.add(url)
            references.append(url)
            if len(references) >= top_k:
                break

        logger.info(
            "Wikimedia Commons: returned %s candidates for %r (thumb=%spx)",
            len(references),
            query,
            WIKIMEDIA_THUMB_WIDTH,
        )
        return references
