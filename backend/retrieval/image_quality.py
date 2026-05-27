from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def is_degenerate_retrieval_image(path: Path | str) -> bool:
    """
    Reject low-information images: solid colors, smooth gradients, and
    other non-photo junk that sometimes passes semantic scoring.
    """
    image_path = Path(path)
    bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if bgr is None:
        return True

    height, width = bgr.shape[:2]
    if height < 32 or width < 32:
        return True

    sample = cv2.resize(bgr, (96, 96), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gray_std = float(gray.std())
    rgb_std_mean = float(sample.std(axis=(0, 1)).mean())
    color_bins = len({tuple(pixel) for pixel in (sample // 32).reshape(-1, 3)})

    if lap_var < 30 and gray_std < 15:
        return True

    if color_bins <= 18 and rgb_std_mean < 35 and lap_var < 500:
        return True

    if color_bins <= 12 and rgb_std_mean < 60 and lap_var < 3000:
        return True

    return False


def filter_retrieval_candidates(paths: list[Path]) -> list[Path]:
    kept: list[Path] = []
    for path in paths:
        if is_degenerate_retrieval_image(path):
            logger.debug("Rejected low-information retrieval image %s", path.name)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        kept.append(path)
    return kept
