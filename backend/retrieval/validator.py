from __future__ import annotations

import logging

from backend.retrieval.clip_scorer import ClipScorer

logger = logging.getLogger(__name__)


class ClipValidator:
    """Applies a precomputed CLIP score threshold (no second inference pass)."""

    def __init__(self, clip_scorer: ClipScorer | None) -> None:
        self._threshold = clip_scorer.threshold if clip_scorer is not None else 0.0
        self._confirmed = 0
        self._rejected = 0

    @property
    def threshold(self) -> float:
        return self._threshold

    def stats(self) -> tuple[int, int]:
        return self._confirmed, self._rejected

    def accepts_score(self, score: float, *, path_name: str = "") -> bool:
        if score >= self._threshold:
            self._confirmed += 1
            if path_name:
                logger.info("Accepted %s (score=%.3f)", path_name, score)
            return True

        self._rejected += 1
        if path_name:
            logger.debug("Rejected %s (score=%.3f < %.3f)", path_name, score, self._threshold)
        return False
