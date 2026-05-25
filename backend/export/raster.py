from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from backend.utils.coords import denormalize_flat_coords


def _coords_look_normalized(values: list[float]) -> bool:
    if len(values) < 2:
        return False
    return max(float(v) for v in values) <= 1.0 and min(float(v) for v in values) >= 0.0


def _to_pixel_polygon(poly: list[float], width: int, height: int) -> list[float]:
    if _coords_look_normalized(poly):
        return denormalize_flat_coords(poly, width, height)
    return poly


def _to_pixel_bbox(bbox: list[float], width: int, height: int) -> list[float]:
    if len(bbox) < 4:
        return bbox
    x, y, w, h = [float(v) for v in bbox[:4]]
    if _coords_look_normalized([x, y, w, h]):
        return [
            x * width,
            y * height,
            w * width,
            h * height,
        ]
    return [x, y, w, h]


def iter_segmentation_polygons(
    segmentation: Any,
    *,
    width: int | None = None,
    height: int | None = None,
) -> list[list[float]]:
    if not segmentation:
        return []
    if isinstance(segmentation, dict):
        return []
    if not isinstance(segmentation, list):
        return []

    raw_polys: list[list[float]] = []
    if isinstance(segmentation[0], (int, float)):
        raw_polys = [[float(value) for value in segmentation]]
    else:
        for part in segmentation:
            if isinstance(part, list) and len(part) >= 6:
                raw_polys.append([float(value) for value in part])

    if width is None or height is None:
        return raw_polys
    return [_to_pixel_polygon(poly, width, height) for poly in raw_polys]


def rasterize_segmentation(
    mask: np.ndarray,
    segmentation: list[Any],
    *,
    width: int | None = None,
    height: int | None = None,
) -> None:
    polys = iter_segmentation_polygons(
        segmentation,
        width=width,
        height=height,
    )
    if not polys:
        return

    mask_height, mask_width = mask.shape[:2]
    contours: list[np.ndarray] = []
    for poly in polys:
        points = np.array(poly, dtype=np.float32).reshape(-1, 2).astype(np.int32)
        if points.shape[0] < 3:
            continue
        points[:, 0] = np.clip(points[:, 0], 0, max(0, mask_width - 1))
        points[:, 1] = np.clip(points[:, 1], 0, max(0, mask_height - 1))
        contours.append(points)

    if not contours:
        return

    # One fillPoly call applies even-odd across all parts (outer + holes).
    layer = np.zeros_like(mask)
    cv2.fillPoly(layer, contours, 255, lineType=cv2.LINE_8)
    cv2.bitwise_or(mask, layer, dst=mask)


def rasterize_annotation(
    height: int,
    width: int,
    segmentation: list[Any],
) -> np.ndarray:
    mask = np.zeros((height, width), dtype=np.uint8)
    rasterize_segmentation(mask, segmentation, width=width, height=height)
    return mask


def rasterize_bbox(
    height: int,
    width: int,
    bbox: list[float],
) -> np.ndarray:
    mask = np.zeros((height, width), dtype=np.uint8)
    if len(bbox) < 4:
        return mask
    x, y, w, h = _to_pixel_bbox(list(bbox), width, height)
    x0 = max(0, int(round(x)))
    y0 = max(0, int(round(y)))
    x1 = min(width, int(round(x + max(w, 1))))
    y1 = min(height, int(round(y + max(h, 1))))
    if x1 > x0 and y1 > y0:
        mask[y0:y1, x0:x1] = 255
    return mask


def annotation_binary_mask(
    height: int,
    width: int,
    segmentation: list[Any],
    bbox: list[float] | None,
) -> np.ndarray:
    polygons = iter_segmentation_polygons(segmentation, width=width, height=height)
    if polygons:
        return rasterize_annotation(height, width, segmentation)
    if bbox:
        return rasterize_bbox(height, width, bbox)
    return np.zeros((height, width), dtype=np.uint8)


def build_category_train_index(categories: list[dict[str, Any]]) -> dict[int, int]:
    mapping: dict[int, int] = {}
    for train_index, category in enumerate(
        sorted(categories, key=lambda item: int(item["id"])),
        start=1,
    ):
        mapping[int(category["id"])] = train_index
    return mapping


def build_semantic_class_map(
    coco: dict[str, Any],
    image_id: int,
    height: int,
    width: int,
) -> np.ndarray:
    categories = list(coco.get("categories") or [])
    id_to_train = build_category_train_index(categories)
    class_map = np.zeros((height, width), dtype=np.uint16)
    for ann in coco.get("annotations") or []:
        if int(ann["image_id"]) != image_id:
            continue
        category_id = int(ann["category_id"])
        train_index = id_to_train.get(category_id)
        if train_index is None:
            continue
        mask = annotation_binary_mask(
            height,
            width,
            list(ann.get("segmentation") or []),
            list(ann.get("bbox") or []),
        )
        class_map[mask > 0] = train_index
    return class_map


def build_instance_masks(
    coco: dict[str, Any],
    image_id: int,
    height: int,
    width: int,
) -> list[tuple[int, int, np.ndarray]]:
    masks: list[tuple[int, int, np.ndarray]] = []
    for ann in coco.get("annotations") or []:
        if int(ann["image_id"]) != image_id:
            continue
        mask = annotation_binary_mask(
            height,
            width,
            list(ann.get("segmentation") or []),
            list(ann.get("bbox") or []),
        )
        if mask.any():
            masks.append((int(ann["id"]), int(ann["category_id"]), mask))
    return masks
