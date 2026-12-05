"""Segmentation pipelines for instance, semantic, and panoptic auto-labeling.

SAM 2 path: Florence boxes -> SAM masks, with light heuristics for stuff
(sky/road) and vehicle/person overlap. SAM 3 path: text prompts on a shared
image state.
"""
from __future__ import annotations
import gc
import logging
from typing import Any

import numpy as np
import torch

from backend.ai import sam2_tasks, sam3_tasks
from backend.ai.factory import AIEngineFactory
from backend.ai.registry import is_sam3_model
from backend.ai.sam3_tasks import prepare_image_state, segment_from_text_on_state
from backend.pipelines.categories import category_id_for_label
from backend.pipelines.detection import _detections_for_prompt, detections_for_class_names
from backend.services.types import PipelineRequest

logger = logging.getLogger(__name__)

_SAM2_POINT_FALLBACK = "sam2-small"
_MIN_SAM_BOX_MASK_SCORE = 0.65
_MIN_SAM_BOX_MASK_SCORE_SMALL = 0.45
_SMALL_BOX_AREA_RATIO = 0.004
_SKY_HINTS = ("sky", "cloud")
_GROUND_HINTS = ("road", "grass", "floor", "ground", "pavement", "asphalt")
_PERSON_HINTS = ("person", "people", "human", "pedestrian", "man", "woman", "driver", "rider")
_VEHICLE_HINTS = ("car", "truck", "bus", "van", "vehicle", "motorcycle", "automobile", "bike")


def _name_has_hint(name: str, hints: tuple[str, ...]) -> bool:
    lowered = name.lower()
    return any(hint in lowered for hint in hints)


def _things_process_order(categories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Process vehicles before people so overlap filters have vehicle masks."""
    return sorted(
        categories,
        key=lambda category: (
            1 if _name_has_hint(str(category["name"]), _PERSON_HINTS) else 0
        ),
    )


def _bbox_iou(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _person_on_vehicle(
    bbox_xyxy: tuple[float, float, float, float],
    vehicle_boxes: list[tuple[float, float, float, float]],
    vehicle_mask: np.ndarray | None,
) -> bool:
    """True when a person box sits inside or overlaps a vehicle detection."""
    center_x = (bbox_xyxy[0] + bbox_xyxy[2]) / 2
    center_y = (bbox_xyxy[1] + bbox_xyxy[3]) / 2
    for box in vehicle_boxes:
        if _bbox_iou(bbox_xyxy, box) >= 0.12:
            if box[0] <= center_x <= box[2] and box[1] <= center_y <= box[3]:
                return True
    if vehicle_mask is not None and vehicle_mask.any():
        height, width = vehicle_mask.shape
        row = int(np.clip(center_y, 0, height - 1))
        col = int(np.clip(center_x, 0, width - 1))
        if vehicle_mask[row, col] > 0:
            return True
    return False


def _mask_mostly_on_vehicle(mask: np.ndarray, vehicle_mask: np.ndarray | None) -> bool:
    area = int(mask.sum())
    if area <= 0 or vehicle_mask is None or not vehicle_mask.any():
        return False
    overlap = int((mask.astype(bool) & vehicle_mask.astype(bool)).sum())
    return overlap / area >= 0.35


def _min_sam_box_score(
    bbox_xyxy: tuple[float, float, float, float],
    image_h: int,
    image_w: int,
) -> float:
    x1, y1, x2, y2 = bbox_xyxy
    area_ratio = max(0.0, x2 - x1) * max(0.0, y2 - y1) / max(1, image_h * image_w)
    if area_ratio < _SMALL_BOX_AREA_RATIO:
        return _MIN_SAM_BOX_MASK_SCORE_SMALL
    return _MIN_SAM_BOX_MASK_SCORE


def _stuff_paint_order(categories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        categories,
        key=lambda category: (
            0 if any(hint in str(category["name"]).lower() for hint in _SKY_HINTS) else 1
        ),
    )


def _clip_mask_to_bbox(
    mask: np.ndarray,
    bbox_xyxy: tuple[float, float, float, float],
    *,
    margin: float = 0.06,
) -> np.ndarray:
    height, width = mask.shape
    x1, y1, x2, y2 = bbox_xyxy
    box_w = max(1.0, x2 - x1)
    box_h = max(1.0, y2 - y1)
    pad_x = box_w * margin
    pad_y = box_h * margin
    ix1 = max(0, int(x1 - pad_x))
    iy1 = max(0, int(y1 - pad_y))
    ix2 = min(width, int(x2 + pad_x))
    iy2 = min(height, int(y2 + pad_y))
    clipped = np.zeros_like(mask)
    clipped[iy1:iy2, ix1:ix2] = mask[iy1:iy2, ix1:ix2]
    return clipped


def _filter_stuff_mask(
    class_name: str,
    mask: np.ndarray,
    image_rgb: np.ndarray,
) -> np.ndarray | None:
    """Reject or trim implausible sky/road masks using position and color cues."""
    if mask.sum() <= 0:
        return None

    height = mask.shape[0]
    name = class_name.lower()
    ys, _ = np.where(mask > 0)
    rgb = image_rgb if image_rgb.dtype == np.uint8 else np.clip(image_rgb, 0, 255).astype(np.uint8)

    if any(hint in name for hint in _SKY_HINTS):
        if ys.mean() > height * 0.55:
            return None
        filtered = mask.copy()
        filtered[int(height * 0.58) :] = 0
        bright = (
            0.299 * rgb[..., 0].astype(np.float32)
            + 0.587 * rgb[..., 1].astype(np.float32)
            + 0.114 * rgb[..., 2].astype(np.float32)
        )
        bluish = (rgb[..., 2].astype(np.float32) >= rgb[..., 0].astype(np.float32) - 12.0) & (
            bright >= 90.0
        )
        filtered[~bluish] = 0
        return filtered if filtered.sum() > 0 else None

    if any(hint in name for hint in _GROUND_HINTS):
        if ys.mean() < height * 0.52:
            return None
        if "road" in name or "pavement" in name or "asphalt" in name:
            sample = rgb[mask > 0].astype(np.float32)
            if sample.size == 0:
                return None
            mean = sample.mean(axis=0)
            if mean.mean() > 185:
                return None
            if mean[1] > mean[0] + 25:
                return None
        return mask

    return mask


def _build_sam2_stuff_semantic_map(
    factory: AIEngineFactory,
    request: PipelineRequest,
    image_rgb: np.ndarray,
    stuff_categories: list[dict[str, Any]],
) -> np.ndarray:
    image_h, image_w = image_rgb.shape[:2]
    semantic_map = np.zeros((image_h, image_w), dtype=np.int32)
    if not stuff_categories:
        return semantic_map

    sam2 = factory.get_sam2()
    for category in _stuff_paint_order(stuff_categories):
        class_name = str(category["name"])
        category_id = int(category["id"])
        detections = detections_for_class_names(factory, image_rgb, [class_name])
        for det, segment in _segments_from_florence_detections(
            sam2,
            image_rgb,
            detections,
        ):
            clipped = _clip_mask_to_bbox(segment.mask, det.bbox_xyxy)
            filtered = _filter_stuff_mask(class_name, clipped, image_rgb)
            if filtered is None:
                continue
            _write_mask_to_map(semantic_map, filtered, category_id)

    return semantic_map


def _segments_from_florence_detections(
    sam2: sam2_tasks.Sam2ModelHandle,
    image_rgb: np.ndarray,
    detections: list,
) -> list[tuple[Any, sam2_tasks.SegmentMask]]:
    if not detections:
        return []

    image_h, image_w = image_rgb.shape[:2]
    session = sam2_tasks.Sam2ImageSession(sam2, image_rgb)
    box_segments = session.segment_boxes([det.bbox_xyxy for det in detections])
    labeled: list[tuple[Any, sam2_tasks.SegmentMask]] = []
    for det, segment in zip(detections, box_segments, strict=True):
        min_score = _min_sam_box_score(det.bbox_xyxy, image_h, image_w)
        if segment.score < min_score or segment.mask.sum() <= 0:
            continue
        x1, y1, x2, y2 = det.bbox_xyxy
        labeled.append(
            (
                det,
                sam2_tasks.SegmentMask(
                    mask=segment.mask,
                    score=min(det.score, segment.score),
                    bbox_xyxy=(x1, y1, x2, y2),
                    label=det.label,
                ),
            )
        )
    return labeled


def _build_sam2_thing_instances(
    factory: AIEngineFactory,
    request: PipelineRequest,
    image_rgb: np.ndarray,
    things_categories: list[dict[str, Any]],
) -> list[tuple[int, np.ndarray]]:
    if not things_categories:
        return []

    sam2 = factory.get_sam2()
    image_h, image_w = image_rgb.shape[:2]
    vehicle_boxes: list[tuple[float, float, float, float]] = []
    vehicle_mask = np.zeros((image_h, image_w), dtype=np.uint8)
    instance_masks: list[tuple[int, np.ndarray]] = []

    for category in _things_process_order(things_categories):
        class_name = str(category["name"])
        detections = detections_for_class_names(factory, image_rgb, [class_name])
        if _name_has_hint(class_name, _PERSON_HINTS) and (
            vehicle_boxes or vehicle_mask.any()
        ):
            detections = [
                det
                for det in detections
                if not _person_on_vehicle(det.bbox_xyxy, vehicle_boxes, vehicle_mask)
            ]
        for det, segment in _segments_from_florence_detections(
            sam2,
            image_rgb,
            detections,
        ):
            if _name_has_hint(class_name, _PERSON_HINTS) and _mask_mostly_on_vehicle(
                segment.mask, vehicle_mask
            ):
                continue
            category_id = category_id_for_label(things_categories, det.label)
            instance_masks.append((category_id, segment.mask))
            if _name_has_hint(class_name, _VEHICLE_HINTS):
                vehicle_boxes.append(det.bbox_xyxy)
                vehicle_mask = np.maximum(vehicle_mask, segment.mask)

    return instance_masks


def _write_mask_to_map(
    target: np.ndarray,
    mask: np.ndarray,
    category_id: int,
) -> None:
    mask_arr = np.squeeze(np.asarray(mask))
    if mask_arr.ndim != 2 or mask_arr.shape != target.shape:
        return
    target[mask_arr > 0] = category_id


def preload_segmentation_model(factory: AIEngineFactory) -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.synchronize()
    model_id = factory.config.segmentation_model
    if not model_id:
        raise RuntimeError("No segmentation model configured")
    if is_sam3_model(model_id):
        factory.get_sam3()
    else:
        factory.get_sam2()


def preload_florence_if_needed(factory: AIEngineFactory, pipeline_mode: str) -> None:
    if pipeline_mode == "detection":
        factory.get_florence()
        return
    if is_sam3_model(factory.config.segmentation_model or ""):
        return
    if pipeline_mode in {"instance", "semantic", "panoptic"}:
        factory.get_florence()


def segment_points(
    factory: AIEngineFactory,
    image_rgb: np.ndarray,
    points_xy: list[tuple[float, float]],
    labels: list[int],
) -> tuple[np.ndarray, str | None]:
    if is_sam3_model(factory.config.segmentation_model):
        try:
            mask = sam3_tasks.segment_from_points(
                factory.get_sam3(), image_rgb, points_xy, labels
            )
            return mask, None
        except Exception as exc:
            logger.warning(
                "SAM 3.1 point prompt failed (%s); falling back to %s",
                exc,
                _SAM2_POINT_FALLBACK,
            )
            factory.offload_sam3_only()
            mask = sam2_tasks.segment_from_points(
                factory.get_sam2_point_helper(_SAM2_POINT_FALLBACK),
                image_rgb,
                points_xy,
                labels,
            )
            return (
                mask,
                "SAM 3.1 click mode is unavailable on this build — used SAM 2.1 Small for this click.",
            )
    mask = sam2_tasks.segment_from_points(
        factory.get_sam2(), image_rgb, points_xy, labels
    )
    return mask, None


def label_instance_prompts(
    factory: AIEngineFactory,
    request: PipelineRequest,
    image_rgb: np.ndarray,
    categories: list[dict[str, Any]],
    text_prompts: list[str],
) -> list[tuple[str, int, sam2_tasks.SegmentMask | sam3_tasks.SegmentMask]]:
    if is_sam3_model(factory.config.segmentation_model):
        sam3 = factory.get_sam3()
        labeled: list[tuple[str, int, sam2_tasks.SegmentMask | sam3_tasks.SegmentMask]] = []
        for prompt in text_prompts:
            category_id = category_id_for_label(categories, prompt)
            for segment in sam3_tasks.segment_from_text(sam3, image_rgb, prompt):
                labeled.append((prompt, category_id, segment))
        return labeled

    sam2 = factory.get_sam2()
    detections = _detections_for_prompt(factory, image_rgb, request, categories)
    if not detections:
        logger.warning(
            "No detection boxes for prompt %r; using center-point SAM fallback",
            request.prompt,
        )
        return _center_point_instance_masks(
            sam2,
            image_rgb,
            categories,
            text_prompts,
            request.prompt,
        )

    vehicle_boxes = [
        det.bbox_xyxy
        for det in detections
        if _name_has_hint(det.label, _VEHICLE_HINTS)
    ]
    person_detections = [
        det
        for det in detections
        if _name_has_hint(det.label, _PERSON_HINTS)
        and not _person_on_vehicle(det.bbox_xyxy, vehicle_boxes, None)
    ]
    other_detections = [
        det
        for det in detections
        if not _name_has_hint(det.label, _PERSON_HINTS)
    ]

    labeled: list[tuple[str, int, sam2_tasks.SegmentMask]] = []
    vehicle_mask = np.zeros(image_rgb.shape[:2], dtype=np.uint8)

    for det, segment in _segments_from_florence_detections(
        sam2, image_rgb, other_detections
    ):
        category_id = category_id_for_label(categories, det.label)
        labeled.append((det.label, category_id, segment))
        if _name_has_hint(det.label, _VEHICLE_HINTS):
            vehicle_mask = np.maximum(vehicle_mask, segment.mask)

    for det, segment in _segments_from_florence_detections(
        sam2, image_rgb, person_detections
    ):
        if _mask_mostly_on_vehicle(segment.mask, vehicle_mask if vehicle_mask.any() else None):
            continue
        category_id = category_id_for_label(categories, det.label)
        labeled.append((det.label, category_id, segment))
    return labeled


def _center_point_instance_masks(
    sam2: sam2_tasks.Sam2ModelHandle,
    image_rgb: np.ndarray,
    categories: list[dict[str, Any]],
    text_prompts: list[str],
    prompt: str,
) -> list[tuple[str, int, sam2_tasks.SegmentMask]]:
    height, width = image_rgb.shape[:2]
    if height <= 0 or width <= 0:
        return []

    label = text_prompts[0] if text_prompts else prompt
    category_id = category_id_for_label(categories, label)
    center = (width / 2, height / 2)
    mask = sam2_tasks.segment_from_points(sam2, image_rgb, [center], [1])
    if mask.sum() <= 0:
        return []

    ys, xs = np.where(mask > 0)
    x1, x2 = float(xs.min()), float(xs.max())
    y1, y2 = float(ys.min()), float(ys.max())
    return [
        (
            label,
            category_id,
            sam2_tasks.SegmentMask(
                mask=mask,
                score=1.0,
                bbox_xyxy=(x1, y1, x2, y2),
                label=label,
            ),
        )
    ]


def label_semantic_prompts(
    factory: AIEngineFactory,
    request: PipelineRequest,
    image_rgb: np.ndarray,
    categories: list[dict[str, Any]],
    text_prompts: list[str],
) -> list[tuple[str, int, sam2_tasks.SegmentMask | sam3_tasks.SegmentMask]]:
    if is_sam3_model(factory.config.segmentation_model):
        sam3 = factory.get_sam3()
        labeled: list[tuple[str, int, sam2_tasks.SegmentMask | sam3_tasks.SegmentMask]] = []
        for prompt in text_prompts:
            category_id = category_id_for_label(categories, prompt)
            for segment in sam3_tasks.segment_from_text(sam3, image_rgb, prompt):
                labeled.append((prompt, category_id, segment))
        return labeled

    sam2 = factory.get_sam2()
    class_names = [str(category["name"]) for category in categories]
    prompt_names = text_prompts or class_names
    detections = detections_for_class_names(factory, image_rgb, prompt_names)
    labeled: list[tuple[str, int, sam2_tasks.SegmentMask]] = []
    if not detections:
        return labeled

    for det, segment in _segments_from_florence_detections(sam2, image_rgb, detections):
        category_id = category_id_for_label(categories, det.label)
        clipped = _clip_mask_to_bbox(segment.mask, det.bbox_xyxy)
        filtered = _filter_stuff_mask(det.label, clipped, image_rgb)
        if filtered is None:
            continue
        ys, xs = np.where(filtered > 0)
        if ys.size == 0:
            continue
        x1, x2 = float(xs.min()), float(xs.max())
        y1, y2 = float(ys.min()), float(ys.max())
        labeled.append(
            (
                det.label,
                category_id,
                sam2_tasks.SegmentMask(
                    mask=filtered,
                    score=segment.score,
                    bbox_xyxy=(x1, y1, x2, y2),
                    label=det.label,
                ),
            )
        )
    return labeled


def build_panoptic_layers(
    factory: AIEngineFactory,
    request: PipelineRequest,
    image_rgb: np.ndarray,
    things_categories: list[dict[str, Any]],
    stuff_categories: list[dict[str, Any]],
) -> tuple[np.ndarray, list[tuple[int, np.ndarray]]]:
    """Build semantic (stuff) and instance (things) layers for panoptic export."""
    stuff_prompts = [str(category["name"]) for category in stuff_categories]
    stuff_ids = [int(category["id"]) for category in stuff_categories]
    things_prompts = [str(category["name"]) for category in things_categories]
    h, w = image_rgb.shape[:2]

    if is_sam3_model(factory.config.segmentation_model):
        sam3 = factory.get_sam3()
        state = prepare_image_state(sam3, image_rgb)
        semantic_map = np.zeros((h, w), dtype=np.int32)
        for prompt, category_id in zip(stuff_prompts, stuff_ids):
            segments, state = segment_from_text_on_state(sam3, prompt, state)
            for segment in segments:
                semantic_map[segment.mask > 0] = category_id
        instance_masks: list[tuple[int, np.ndarray]] = []
        for prompt, category in zip(things_prompts, things_categories):
            category_id = int(category["id"])
            segments, state = segment_from_text_on_state(sam3, prompt, state)
            for segment in segments:
                instance_masks.append((category_id, segment.mask))
        return semantic_map, instance_masks

    semantic_map = _build_sam2_stuff_semantic_map(
        factory,
        request,
        image_rgb,
        stuff_categories,
    )

    instance_masks: list[tuple[int, np.ndarray]] = []
    if things_prompts:
        instance_masks = _build_sam2_thing_instances(
            factory,
            request,
            image_rgb,
            things_categories,
        )

    return semantic_map, instance_masks
