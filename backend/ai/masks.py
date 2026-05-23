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
    binary = (mask > 0).astype(np.uint8)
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


def bbox_xyxy_to_xywh(bbox: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = bbox
    return (float(x1), float(y1), float(max(0.0, x2 - x1)), float(max(0.0, y2 - y1)))


def normalize_flat_coords(coords: list[float], width: int, height: int) -> list[float]:
    if len(coords) < 2:
        return []
    out: list[float] = []
    for i, value in enumerate(coords):
        denom = width if i % 2 == 0 else height
        out.append(round(float(value) / max(denom, 1), 6))
    return out


def normalize_bbox_xyxy(
    bbox: tuple[float, float, float, float],
    width: int,
    height: int,
) -> list[float]:
    x1, y1, x2, y2 = bbox
    return [
        round(x1 / max(width, 1), 6),
        round(y1 / max(height, 1), 6),
        round(x2 / max(width, 1), 6),
        round(y2 / max(height, 1), 6),
    ]


def build_grid_points(width: int, height: int, grid_size: int = 4) -> np.ndarray:
    xs = np.linspace(width * 0.1, width * 0.9, grid_size, dtype=np.float32)
    ys = np.linspace(height * 0.1, height * 0.9, grid_size, dtype=np.float32)
    points = np.array([[x, y] for y in ys for x in xs], dtype=np.float32)
    labels = np.ones(len(points), dtype=np.int32)
    return np.stack([points, labels], axis=1)


def apply_instance_over_semantic(
    semantic_map: np.ndarray,
    instance_masks: list[tuple[int, np.ndarray]],
) -> np.ndarray:
    """Instances overwrite semantic background labels per pixel."""
    output = semantic_map.copy()
    for category_id, mask in instance_masks:
        output[mask > 0] = category_id
    return output
