from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.export.raster import rasterize_annotation


def test_rasterize_ring_with_hole() -> None:
    mask = np.zeros((100, 100), dtype=np.uint8)
    cv2.rectangle(mask, (10, 10), (90, 90), 255, -1)
    cv2.rectangle(mask, (30, 30), (70, 70), 0, -1)

    contours, _ = cv2.findContours(
        (mask > 0).astype(np.uint8),
        cv2.RETR_CCOMP,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    segmentation = [
        contour.reshape(-1, 2).astype(float).flatten().tolist() for contour in contours
    ]

    rendered = rasterize_annotation(100, 100, segmentation)
    assert rendered.sum() == mask.sum()
    assert rendered.any()
