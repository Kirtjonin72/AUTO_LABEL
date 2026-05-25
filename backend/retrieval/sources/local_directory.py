from __future__ import annotations

import logging
from pathlib import Path

from backend.retrieval.base import BaseImageDataset

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


class LocalDirectoryDataset(BaseImageDataset):
    """Local folder search ranked by path/filename match to the query."""

    def __init__(
        self,
        root: Path,
        *,
        name: str | None = None,
        max_candidates: int = 256,
    ) -> None:
        self._root = root
        self._name = name or f"local:{root.name}"
        self._max_candidates = max(32, max_candidates)
        self._image_paths: list[Path] | None = None
        self._ranked_paths: list[Path] = []
        self._offset = 0
        self._query = ""

    @property
    def name(self) -> str:
        return self._name

    def is_available(self) -> bool:
        return self._root.is_dir()

    def reset(self) -> None:
        self._ranked_paths = []
        self._offset = 0
        self._query = ""

    def search_candidates(self, query: str, top_k: int) -> list[str]:
        if top_k <= 0:
            return []

        if self._query != query:
            self.reset()
            self._query = query
            self._ranked_paths = self._rank_paths(query)

        if not self._ranked_paths:
            return []

        start = self._offset
        end = start + top_k
        batch = self._ranked_paths[start:end]
        self._offset = end
        return [str(path) for path in batch]

    def _rank_paths(self, query: str) -> list[Path]:
        paths = self._collect_image_paths()
        if not paths:
            logger.info("LocalDirectoryDataset %s has no images", self._root)
            return []

        prefiltered = self._prefilter_by_query(paths, query)
        candidates = prefiltered[: self._max_candidates]
        if not candidates:
            candidates = paths[: self._max_candidates]

        ranked = self._rank_lexically(candidates, query)
        logger.info(
            "LocalDirectoryDataset %s ranked %s images for %r",
            self._root,
            len(ranked),
            query,
        )
        return ranked

    def _collect_image_paths(self) -> list[Path]:
        if self._image_paths is not None:
            return self._image_paths

        found: list[Path] = []
        for path in sorted(self._root.rglob("*")):
            if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES:
                found.append(path)
        self._image_paths = found
        return found

    @staticmethod
    def _prefilter_by_query(paths: list[Path], query: str) -> list[Path]:
        tokens = [token.lower() for token in query.split() if len(token) >= 3]
        if not tokens:
            return paths

        matched: list[Path] = []
        for path in paths:
            haystack = str(path).lower()
            if any(token in haystack for token in tokens):
                matched.append(path)
        return matched

    @staticmethod
    def _rank_lexically(paths: list[Path], query: str) -> list[Path]:
        tokens = [token.lower() for token in query.split() if len(token) >= 2]
        if not tokens:
            return paths

        def score(path: Path) -> int:
            haystack = str(path).lower()
            return sum(1 for token in tokens if token in haystack)

        return sorted(paths, key=score, reverse=True)
