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


@dataclass(frozen=True)
class BoxSegment:
    mask: np.ndarray
    score: float


class Sam2ImageSession:
    """Encode an image once and run multiple SAM2 box/point prompts."""

    def __init__(self, handle: Sam2ModelHandle, image_rgb: np.ndarray) -> None:
        self._handle = handle
        predictor = handle.predictor
        assert predictor is not None
        self._image_rgb = _ensure_rgb_uint8(image_rgb)
        predictor.set_image(self._image_rgb)

    @property
    def image_rgb(self) -> np.ndarray:
        return self._image_rgb

    def segment_boxes(
        self,
        boxes_xyxy: list[tuple[float, float, float, float]],
    ) -> list[BoxSegment]:
        if not boxes_xyxy:
            return []

        predictor = self._handle.predictor
        assert predictor is not None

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
        segments: list[BoxSegment] = []
        for index in range(masks.shape[0]):
            segments.append(
                BoxSegment(
                    mask=(masks[index] > 0).astype(np.uint8),
                    score=float(scores[index]),
                )
            )
        return segments

    def segment_point(
        self,
        point_xy: tuple[float, float],
        *,
        label: int = 1,
    ) -> BoxSegment | None:
        predictor = self._handle.predictor
        assert predictor is not None

        coords = np.array([point_xy], dtype=np.float32)
        point_labels = np.array([label], dtype=np.int32)

        with torch.inference_mode():
            masks, scores, _ = predictor.predict(
                point_coords=coords,
                point_labels=point_labels,
                multimask_output=True,
            )

        if masks.ndim == 4:
            masks = masks.squeeze(1)
        if masks.shape[0] == 0:
            return None
        best_idx = int(np.argmax(scores))
        mask = (masks[best_idx] > 0).astype(np.uint8)
        if mask.sum() <= 0:
            return None
        return BoxSegment(mask=mask, score=float(scores[best_idx]))


def segment_from_boxes(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    boxes_xyxy: list[tuple[float, float, float, float]],
) -> list[BoxSegment]:
    if not boxes_xyxy:
        return []
    session = Sam2ImageSession(handle, image_rgb)
    return session.segment_boxes(boxes_xyxy)


def segment_from_point(
    handle: Sam2ModelHandle,
    image_rgb: np.ndarray,
    point_xy: tuple[float, float],
    *,
    label: int = 1,
) -> BoxSegment | None:
    session = Sam2ImageSession(handle, image_rgb)
    return session.segment_point(point_xy, label=label)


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
