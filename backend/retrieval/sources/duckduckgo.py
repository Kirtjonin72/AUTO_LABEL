from __future__ import annotations

import logging

from backend.config import MINING_SEARCH_BATCH_SIZE
from backend.retrieval.base import BaseImageDataset

logger = logging.getLogger(__name__)


def _ddgs_installed() -> bool:
    try:
        from ddgs import DDGS  # noqa: F401

        return True
    except ImportError:
        return False


class DuckDuckGoImageDataset(BaseImageDataset):
    """DuckDuckGo image search via the ``ddgs`` package (no API key required)."""

    name = "duckduckgo"

    def __init__(self) -> None:
        self._page = 1
        self._seen: set[str] = set()

    def is_available(self) -> bool:
        return _ddgs_installed()

    def reset(self) -> None:
        self._page = 1
        self._seen.clear()

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0 or not _ddgs_installed():
            return []

        from ddgs import DDGS

        batch_size = max(top_k, MINING_SEARCH_BATCH_SIZE)
        try:
            with DDGS() as client:
                rows = client.images(
                    query,
                    max_results=batch_size,
                    page=self._page,
                )
        except Exception as exc:
            logger.warning("DuckDuckGo search failed on page %s: %s", self._page, exc)
            return []

        self._page += 1
        references: list[str] = []
        for row in rows:
            url = str(
                row.get("image")
                or row.get("url")
                or row.get("thumbnail")
                or ""
            ).strip()
            if not url or url in self._seen:
                continue
            self._seen.add(url)
            references.append(url)
            if len(references) >= top_k:
                break

        logger.info(
            "DuckDuckGo: page %s returned %s candidates for %r",
            self._page - 1,
            len(references),
            query,
        )
        return references
