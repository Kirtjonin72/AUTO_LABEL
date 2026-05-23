from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch

from backend.ai.loaders.sam2 import Sam2ModelHandle
from backend.ai.masks import build_grid_points


@dataclass(frozen=True)
class SegmentMask:
    mask: np.ndarray
    score: float
    bbox_xyxy: tuple[float, float, float, float]


def _predictor_set_image(predictor, image_rgb: np.ndarray) -> None:
    predictor.set_image(image_rgb)


def segment_from_boxes(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    boxes_xyxy: list[tuple[float, float, float, float]],
) -> list[np.ndarray]:
    if not boxes_xyxy:
        return []

    predictor = handle.predictor
    assert predictor is not None

    _predictor_set_image(predictor, image_rgb)
    box_array = np.array(boxes_xyxy, dtype=np.float32)
    with torch.inference_mode():
        masks, scores, _ = predictor.predict(
            point_coords=None,
            point_labels=None,
            box=box_array,
            multimask_output=False,
        )

    if masks.ndim == 4:
        masks = masks.squeeze(1)
    return [(masks[i] > 0).astype(np.uint8) for i in range(masks.shape[0])]


def segment_from_grid(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    grid_size: int = 4,
) -> list[SegmentMask]:
    predictor = handle.predictor
    assert predictor is not None

    h, w = image_rgb.shape[:2]
    grid = build_grid_points(w, h, grid_size)
    point_coords = grid[:, :2]
    point_labels = grid[:, 1]

    _predictor_set_image(predictor, image_rgb)
    segments: list[SegmentMask] = []
    seen: set[tuple[int, ...]] = set()

    with torch.inference_mode():
        for coord, label in zip(point_coords, point_labels):
            masks, scores, _ = predictor.predict(
                point_coords=coord.reshape(1, 2),
                point_labels=np.array([label], dtype=np.int32),
                multimask_output=True,
            )
            best_idx = int(np.argmax(scores))
            mask = (masks[best_idx] > 0).astype(np.uint8)
            signature = tuple(np.where(mask > 0)[0][:32].tolist())
            if not mask.any() or signature in seen:
                continue
            seen.add(signature)
            ys, xs = np.where(mask > 0)
            bbox = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
            segments.append(
                SegmentMask(
                    mask=mask,
                    score=float(scores[best_idx]),
                    bbox_xyxy=bbox,
                )
            )
    return segments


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

    _predictor_set_image(predictor, image_rgb)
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
    from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator

    predictor = handle.predictor
    assert predictor is not None

    generator = SAM2AutomaticMaskGenerator(
        predictor.model,
        points_per_side=12,
        pred_iou_thresh=0.86,
        stability_score_thresh=0.92,
        min_mask_region_area=100,
    )
    raw_masks = generator.generate(image_rgb)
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
