from __future__ import annotations

import logging
import re
from pathlib import Path

from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import numpy_rgb_to_pil, open_vocabulary_detection
from backend.utils.image_io import load_bgr_image, load_rgb_image

logger = logging.getLogger(__name__)


def parse_detection_tags(tags_to_find: str) -> list[str]:
    """Split a natural-language or dotted tag clause into Florence class names."""
    normalized = tags_to_find.strip()
    if not normalized:
        return []

    parts = re.split(r"[.,;|]+", normalized)
    tags = [part.strip() for part in parts if part.strip()]
    if tags:
        return tags

    tokens = [token for token in normalized.split() if len(token) >= 3]
    return tokens or [normalized]


class FlorenceValidator:
    """Precision filter using Florence-2 open-vocabulary detection."""

    def __init__(self, factory: AIEngineFactory) -> None:
        self._factory = factory

    def validate_image(self, image_path: str, tags_to_find: str) -> bool:
        """
        Return True when Florence-2 detects at least one requested tag in the image.

        Uses ``<OPEN_VOCABULARY_DETECTION>``; non-empty ``bboxes`` means valid.
        """
        path = Path(image_path)
        if not path.is_file() and not image_path.startswith(("http://", "https://")):
            logger.debug("Skipping missing image path: %s", image_path)
            return False

        class_names = parse_detection_tags(tags_to_find)
        if not class_names:
            logger.warning("No detection tags parsed from %r", tags_to_find)
            return False

        try:
            bgr = load_bgr_image(path)
            rgb = load_rgb_image(None, bgr)
            pil_image = numpy_rgb_to_pil(rgb)
        except Exception as exc:
            logger.debug("Could not read image %s: %s", path.name, exc)
            return False

        try:
            florence = self._factory.get_florence()
            detections = open_vocabulary_detection(florence, pil_image, class_names)
            return len(detections) > 0
        except Exception as exc:
            logger.warning("Florence validation failed for %s: %s", path.name, exc)
            return False
