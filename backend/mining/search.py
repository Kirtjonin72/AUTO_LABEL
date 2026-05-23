from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator

import httpx

from backend.config import BING_SEARCH_API_KEY, MINING_SEARCH_BATCH_SIZE
from backend.mining.types import ImageCandidate

logger = logging.getLogger(__name__)

BING_IMAGE_SEARCH_URL = "https://api.bing.microsoft.com/v7.0/images/search"
SEARCH_TIMEOUT_SECONDS = 45.0


def available_search_backends() -> list[str]:
    backends = ["duckduckgo"]
    if BING_SEARCH_API_KEY:
        backends.append("bing")
    return backends


def _candidate_from_url(url: str, source: str, seen: set[str]) -> ImageCandidate | None:
    if not url or url in seen:
        return None
    seen.add(url)
    return ImageCandidate(url=url, source=source, photo_id=str(abs(hash(url))))


async def _stream_duckduckgo(
    query: str,
    batch_size: int,
    seen: set[str],
) -> AsyncIterator[ImageCandidate]:
    """Yield DuckDuckGo image hits as they arrive instead of waiting for a full batch."""
    loop = asyncio.get_running_loop()
    out: asyncio.Queue[ImageCandidate | BaseException | None] = asyncio.Queue()

    def worker() -> None:
        try:
            from ddgs import DDGS

            with DDGS() as ddgs:
                for item in ddgs.images(query, max_results=batch_size, safesearch="off"):
                    url = str(item.get("image") or item.get("thumbnail") or "")
                    candidate = _candidate_from_url(url, "duckduckgo", seen)
                    if candidate is not None:
                        loop.call_soon_threadsafe(out.put_nowait, candidate)
        except BaseException as exc:
            loop.call_soon_threadsafe(out.put_nowait, exc)
        finally:
            loop.call_soon_threadsafe(out.put_nowait, None)

    thread = threading.Thread(target=worker, daemon=True, name="ddg-search")
    thread.start()

    while True:
        try:
            item = await asyncio.wait_for(out.get(), timeout=SEARCH_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            logger.warning("DuckDuckGo search timed out for query=%r", query)
            return

        if item is None:
            return
        if isinstance(item, BaseException):
            raise item
        yield item


async def _search_bing(
    client: httpx.AsyncClient,
    query: str,
    offset: int,
    batch_size: int,
    seen: set[str],
) -> list[ImageCandidate]:
    if not BING_SEARCH_API_KEY:
        return []

    response = await client.get(
        BING_IMAGE_SEARCH_URL,
        headers={"Ocp-Apim-Subscription-Key": BING_SEARCH_API_KEY},
        params={"q": query, "count": batch_size, "offset": offset, "safeSearch": "Off"},
        timeout=30.0,
    )
    response.raise_for_status()
    payload = response.json()
    found: list[ImageCandidate] = []
    for item in payload.get("value") or []:
        url = str(item.get("contentUrl") or item.get("thumbnailUrl") or "")
        candidate = _candidate_from_url(url, "bing", seen)
        if candidate is not None:
            found.append(candidate)
    return found


async def stream_image_candidates(
    query: str,
    stop_event: asyncio.Event,
    *,
    backends: list[str] | None = None,
    max_batches: int = 20,
) -> AsyncIterator[ImageCandidate]:
    active = backends or available_search_backends()
    seen: set[str] = set()
    batch_size = MINING_SEARCH_BATCH_SIZE

    async with httpx.AsyncClient() as client:
        for batch_index in range(max_batches):
            if stop_event.is_set():
                return

            batch_found = 0
            if "duckduckgo" in active:
                try:
                    async for candidate in _stream_duckduckgo(query, batch_size, seen):
                        if stop_event.is_set():
                            return
                        batch_found += 1
                        yield candidate
                except Exception as exc:
                    logger.warning("DuckDuckGo search failed: %s", exc)

            if "bing" in active and not stop_event.is_set():
                try:
                    bing_batch = await _search_bing(
                        client,
                        query,
                        offset=batch_index * batch_size,
                        batch_size=batch_size,
                        seen=seen,
                    )
                    for candidate in bing_batch:
                        if stop_event.is_set():
                            return
                        batch_found += 1
                        yield candidate
                except Exception as exc:
                    logger.warning("Bing image search failed: %s", exc)

            if batch_found == 0:
                logger.warning(
                    "Search batch %s returned no candidates for query=%r",
                    batch_index,
                    query,
                )
                continue
