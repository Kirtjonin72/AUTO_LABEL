from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

MIN_CONTOUR_AREA = 30.0
# Drop chrome, reflections and holes that are tiny next to the object or the photo.
MIN_AREA_IMAGE_FRACTION = 0.0015
MIN_AREA_OF_LARGEST = 0.08
SIMPLIFY_EPSILON_RATIO = 0.002


@dataclass(frozen=True)
class PolygonAnnotation:
    segmentation: list[float]
    bbox: tuple[float, float, float, float]
    area: float


def _simplify_contour(contour: np.ndarray) -> np.ndarray:
    perimeter = float(cv2.arcLength(contour, True))
    epsilon = max(1.0, SIMPLIFY_EPSILON_RATIO * perimeter)
    simplified = cv2.approxPolyDP(contour, epsilon, True)
    if simplified is None or len(simplified) < 3:
        return contour
    return simplified


def mask_to_polygons(mask: np.ndarray, min_area: float = MIN_CONTOUR_AREA) -> list[PolygonAnnotation]:
    arr = np.squeeze(np.asarray(mask))
    if arr.ndim != 2:
        arr = arr.reshape(arr.shape[-2], arr.shape[-1])
    binary = np.ascontiguousarray((arr > 0).astype(np.uint8))
    if not binary.any():
        return []

    image_area = float(arr.shape[0] * arr.shape[1])
    area_floor = max(float(min_area), MIN_AREA_IMAGE_FRACTION * image_area)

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
    externals: list[tuple[np.ndarray, float]] = []
    for index, contour in enumerate(contours):
        # A hole is not its own object. SAM slivers inside a car were exported as extra cars.
        if hierarchy[index][3] >= 0:
            continue
        area = abs(float(cv2.contourArea(contour)))
        if area < area_floor:
            continue
        externals.append((contour, area))
    if not externals:
        return []

    largest = max(area for _, area in externals)
    polygons: list[PolygonAnnotation] = []
    for contour, area in externals:
        if area < largest * MIN_AREA_OF_LARGEST:
            continue
        contour = _simplify_contour(contour)
        points = contour.reshape(-1, 2)
        flat = points.astype(float).flatten().tolist()
        if offset_x or offset_y:
            for coord_index in range(0, len(flat), 2):
                flat[coord_index] += offset_x
                flat[coord_index + 1] += offset_y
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
