from __future__ import annotations

from abc import ABC, abstractmethod


class BaseImageDataset(ABC):
    """Abstract image source for text-to-image candidate retrieval."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable identifier used in logs and backend selection."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True when this source can be queried."""

    @abstractmethod
    def search_candidates(self, query: str, top_k: int) -> list[str]:
        """
        Return up to ``top_k`` local file paths or image URLs ranked by relevance.

        Implementations must be resilient to partial failures and may return
        fewer than ``top_k`` entries when the source is exhausted.
        """

    def reset(self) -> None:
        """Clear pagination state before a new pipeline run."""
