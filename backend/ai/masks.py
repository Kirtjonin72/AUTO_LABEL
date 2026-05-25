from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

MIN_CONTOUR_AREA = 30.0


@dataclass(frozen=True)
class PolygonAnnotation:
    segmentation: list[float]
    bbox: tuple[float, float, float, float]
    area: float


def mask_to_polygons(mask: np.ndarray, min_area: float = MIN_CONTOUR_AREA) -> list[PolygonAnnotation]:
    arr = np.squeeze(np.asarray(mask))
    if arr.ndim != 2:
        arr = arr.reshape(arr.shape[-2], arr.shape[-1])
    binary = (arr > 0).astype(np.uint8)
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None or not contours:
        return []

    hierarchy = hierarchy[0]
    polygons: list[PolygonAnnotation] = []
    for index, contour in enumerate(contours):
        area = abs(float(cv2.contourArea(contour)))
        if area < min_area:
            continue

        points = contour.reshape(-1, 2)
        # Holes use opposite winding so raster + even-odd render subtract them.
        if hierarchy[index][3] >= 0:
            points = points[::-1]

        flat = points.astype(float).flatten().tolist()
        x, y, w, h = cv2.boundingRect(contour)
        polygons.append(
            PolygonAnnotation(
                segmentation=flat,
                bbox=(float(x), float(y), float(w), float(h)),
                area=area,
            )
        )
    return polygons


def normalize_flat_coords(coords: list[float], width: int, height: int) -> list[float]:
    if len(coords) < 2:
        return []
    out: list[float] = []
    for i, value in enumerate(coords):
        denom = width if i % 2 == 0 else height
        out.append(round(float(value) / max(denom, 1), 6))
    return out


def apply_instance_over_semantic(
    semantic_map: np.ndarray,
    instance_masks: list[tuple[int, np.ndarray]],
) -> np.ndarray:
    """Instances overwrite semantic background labels per pixel."""
    output = semantic_map.copy()
    for category_id, mask in instance_masks:
        output[mask > 0] = category_id
    return output
