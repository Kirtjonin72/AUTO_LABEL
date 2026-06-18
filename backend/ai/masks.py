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
    binary = np.ascontiguousarray((arr > 0).astype(np.uint8))
    if not binary.any():
        return []

    offset_x = 0
    offset_y = 0
    ys, xs = np.where(binary > 0)
    if ys.size > 0:
        y0 = max(0, int(ys.min()) - 1)
        y1 = min(binary.shape[0], int(ys.max()) + 2)
        x0 = max(0, int(xs.min()) - 1)
        x1 = min(binary.shape[1], int(xs.max()) + 2)
        if y1 - y0 < binary.shape[0] or x1 - x0 < binary.shape[1]:
            binary = np.ascontiguousarray(binary[y0:y1, x0:x1])
            offset_x = x0
            offset_y = y0

    try:
        contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    except (cv2.error, OSError):
        return []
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
        if offset_x or offset_y:
            for index in range(0, len(flat), 2):
                flat[index] += offset_x
                flat[index + 1] += offset_y
        x, y, w, h = cv2.boundingRect(contour)
        x += offset_x
        y += offset_y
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
