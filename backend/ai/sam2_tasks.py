from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch

from backend.ai.loaders.sam2 import Sam2ModelHandle


@dataclass(frozen=True)
class SegmentMask:
    mask: np.ndarray
    score: float
    bbox_xyxy: tuple[float, float, float, float]
    label: str | None = None


def _ensure_rgb_uint8(image_rgb: np.ndarray) -> np.ndarray:
    if image_rgb.dtype != np.uint8:
        image_rgb = np.clip(image_rgb, 0, 255).astype(np.uint8)
    if not image_rgb.flags.c_contiguous:
        image_rgb = np.ascontiguousarray(image_rgb)
    return image_rgb


def segment_from_boxes(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    boxes_xyxy: list[tuple[float, float, float, float]],
) -> list[np.ndarray]:
    if not boxes_xyxy:
        return []

    predictor = handle.predictor
    assert predictor is not None

    predictor.set_image(_ensure_rgb_uint8(image_rgb))
    box_array = np.array(boxes_xyxy, dtype=np.float32)
    with torch.inference_mode():
        masks, _, _ = predictor.predict(
            point_coords=None,
            point_labels=None,
            box=box_array,
            multimask_output=False,
        )

    if masks.ndim == 4:
        masks = masks.squeeze(1)
    return [(masks[i] > 0).astype(np.uint8) for i in range(masks.shape[0])]


def segment_from_points(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    points_xy: list[tuple[float, float]],
    labels: list[int],
) -> np.ndarray:
    if not points_xy:
        raise ValueError("At least one point is required")

    predictor = handle.predictor
    assert predictor is not None

    predictor.set_image(_ensure_rgb_uint8(image_rgb))
    coords = np.array(points_xy, dtype=np.float32)
    point_labels = np.array(labels, dtype=np.int32)

    with torch.inference_mode():
        masks, scores, _ = predictor.predict(
            point_coords=coords,
            point_labels=point_labels,
            multimask_output=len(points_xy) == 1,
        )

    if masks.ndim == 4:
        masks = masks.squeeze(1)
    best_idx = int(np.argmax(scores))
    return (masks[best_idx] > 0).astype(np.uint8)


def automatic_masks(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
) -> list[SegmentMask]:
    image_rgb = _ensure_rgb_uint8(image_rgb)
    raw_masks = handle.get_mask_generator().generate(image_rgb)
    segments: list[SegmentMask] = []
    for item in raw_masks:
        mask = item["segmentation"].astype(np.uint8)
        x, y, w, h = item["bbox"]
        segments.append(
            SegmentMask(
                mask=mask,
                score=float(item.get("predicted_iou", 1.0)),
                bbox_xyxy=(float(x), float(y), float(x + w), float(y + h)),
            )
        )
    return segments
