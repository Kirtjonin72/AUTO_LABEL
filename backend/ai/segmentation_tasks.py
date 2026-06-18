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
from backend.pipelines.class_roles import (
    is_human_class,
    is_sky_class,
    is_vehicle_class,
    looks_like_vehicle_bbox,
    ordered_stuff_categories,
    ordered_thing_categories,
    primary_vehicle_category,
)
from backend.pipelines.detection import _detections_for_prompt, detections_for_class_names
from backend.services.types import PipelineRequest

logger = logging.getLogger(__name__)

_SAM2_POINT_FALLBACK = "sam2-small"
_MIN_SAM_BOX_MASK_SCORE = 0.65
_MAX_HUMAN_MASK_AREA_RATIO = 0.22
_MAX_HUMAN_POINT_MASK_RATIO = 0.18
_MAX_DRIVER_ON_VEHICLE_RATIO = 0.035
_MIN_VEHICLE_MASK_RATIO = 0.05
_HUMAN_ON_VEHICLE_OVERLAP = 0.45
_SKY_MAX_Y_RATIO = 0.58
_SKY_MIN_BRIGHTNESS = 100.0


def _refine_sky_mask(mask: np.ndarray, image_rgb: np.ndarray) -> np.ndarray:
    """Keep only upper, bright/bluish pixels — trees and buildings are not sky."""
    if mask.sum() <= 0:
        return mask

    image_h, image_w = mask.shape[:2]
    working = mask.astype(bool)
    y_coords = np.arange(image_h, dtype=np.int32)[:, None]
    working &= y_coords < int(image_h * _SKY_MAX_Y_RATIO)

    rgb = image_rgb
    if rgb.dtype != np.uint8:
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    red = rgb[..., 0].astype(np.float32)
    green = rgb[..., 1].astype(np.float32)
    blue = rgb[..., 2].astype(np.float32)
    brightness = 0.299 * red + 0.587 * green + 0.114 * blue
    bluish = (blue >= red - 12.0) & (blue + 8.0 >= green)
    bright_cloud = brightness >= 175.0
    sky_colored = (brightness >= _SKY_MIN_BRIGHTNESS) & (bluish | bright_cloud)
    working &= sky_colored

    return working.astype(np.uint8)


def _prepare_stuff_mask(
    class_name: str,
    mask: np.ndarray,
    image_rgb: np.ndarray,
) -> np.ndarray | None:
    if not is_sky_class(class_name):
        return mask
    refined = _refine_sky_mask(mask, image_rgb)
    if refined.sum() <= 0:
        return None
    return refined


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
    for category in ordered_stuff_categories(stuff_categories):
        class_name = str(category["name"])
        category_id = int(category["id"])
        detections = detections_for_class_names(
            factory,
            image_rgb,
            [class_name],
            prompt=request.prompt,
        )
        for det, segment in _segments_from_florence_detections(
            sam2,
            image_rgb,
            detections,
        ):
            mask = _prepare_stuff_mask(class_name, segment.mask, image_rgb)
            if mask is None:
                continue
            _write_mask_to_map(semantic_map, mask, category_id)

    return semantic_map


def _mask_bounds(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.where(mask > 0)
    if ys.size == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def looks_like_vehicle_mask(mask: np.ndarray, image_area: int) -> bool:
    """Solid, medium/large silhouettes that cannot be a single person."""
    mask_area = int(mask.sum())
    if mask_area <= 0:
        return False

    area_ratio = mask_area / max(1, image_area)
    if area_ratio < 0.05:
        return False
    if area_ratio > 0.65:
        return False

    bounds = _mask_bounds(mask)
    if bounds is None:
        return False
    x1, y1, x2, y2 = bounds
    width = max(1, x2 - x1 + 1)
    height = max(1, y2 - y1 + 1)
    aspect = max(width / height, height / width)
    fill_ratio = mask_area / max(1, width * height)

    if fill_ratio < 0.3:
        return False
    if area_ratio >= 0.06 and aspect >= 1.08:
        return True
    if area_ratio >= 0.075:
        return True
    return False


def _mask_area_ratio(mask: np.ndarray, image_area: int) -> float:
    return float(mask.sum()) / max(1, image_area)


def _mask_overlap_ratio(human_mask: np.ndarray, other_mask: np.ndarray) -> float:
    human_area = int(human_mask.sum())
    if human_area <= 0:
        return 0.0
    overlap = int((human_mask.astype(bool) & other_mask.astype(bool)).sum())
    return overlap / human_area


def _reject_human_mask_on_vehicle(
    human_mask: np.ndarray,
    vehicle_mask: np.ndarray,
    image_area: int,
) -> bool:
    if vehicle_mask.sum() <= 0:
        return False
    if _mask_area_ratio(vehicle_mask, image_area) < _MIN_VEHICLE_MASK_RATIO:
        return False

    overlap_ratio = _mask_overlap_ratio(human_mask, vehicle_mask)
    human_ratio = _mask_area_ratio(human_mask, image_area)
    if overlap_ratio >= _HUMAN_ON_VEHICLE_OVERLAP:
        if human_ratio <= _MAX_DRIVER_ON_VEHICLE_RATIO:
            return False
        return True
    if overlap_ratio >= 0.85:
        return True
    return False


def _filter_human_detections_for_vehicles(
    human_detections: list,
    vehicle_detections: list,
    vehicle_mask: np.ndarray | None,
) -> list:
    if not human_detections:
        return human_detections

    filtered: list = []
    for det in human_detections:
        center_x, center_y = (
            (det.bbox_xyxy[0] + det.bbox_xyxy[2]) / 2,
            (det.bbox_xyxy[1] + det.bbox_xyxy[3]) / 2,
        )
        rejected = False
        for vehicle in vehicle_detections:
            overlap = _bbox_iou(det.bbox_xyxy, vehicle.bbox_xyxy)
            inside = (
                vehicle.bbox_xyxy[0] <= center_x <= vehicle.bbox_xyxy[2]
                and vehicle.bbox_xyxy[1] <= center_y <= vehicle.bbox_xyxy[3]
            )
            if inside or overlap >= 0.12:
                rejected = True
                break
        if rejected:
            continue
        if vehicle_mask is not None and vehicle_mask.sum() > 0:
            iy = int(np.clip(center_y, 0, vehicle_mask.shape[0] - 1))
            ix = int(np.clip(center_x, 0, vehicle_mask.shape[1] - 1))
            if vehicle_mask[iy, ix] > 0:
                continue
        filtered.append(det)
    return filtered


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
    inter_w = max(0.0, ix2 - ix1)
    inter_h = max(0.0, iy2 - iy1)
    inter = inter_w * inter_h
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    if union <= 0:
        return 0.0
    return inter / union


def _segment_human_detection(
    sam2: sam2_tasks.Sam2ModelHandle,
    image_rgb: np.ndarray,
    det,
) -> sam2_tasks.BoxSegment | None:
    """Use click-style SAM on upper bbox samples — avoids segmenting the whole car as person."""
    image_h, image_w = image_rgb.shape[:2]
    image_area = max(1, image_h * image_w)
    x1, y1, x2, y2 = det.bbox_xyxy
    box_w = max(1.0, x2 - x1)
    box_h = max(1.0, y2 - y1)
    box_area_ratio = (box_w * box_h) / image_area

    if box_area_ratio <= 0.10:
        box_segments = sam2_tasks.segment_from_boxes(sam2, image_rgb, [det.bbox_xyxy])
        if box_segments and box_segments[0].score >= _MIN_SAM_BOX_MASK_SCORE:
            mask_ratio = box_segments[0].mask.sum() / image_area
            if mask_ratio <= _MAX_HUMAN_MASK_AREA_RATIO:
                return box_segments[0]

    sample_points = [
        (x1 + 0.30 * box_w, y1 + 0.28 * box_h),
        (x1 + 0.50 * box_w, y1 + 0.28 * box_h),
        (x1 + 0.70 * box_w, y1 + 0.28 * box_h),
        (x1 + 0.40 * box_w, y1 + 0.45 * box_h),
        (x1 + 0.60 * box_w, y1 + 0.45 * box_h),
    ]

    union = np.zeros((image_h, image_w), dtype=np.uint8)
    best_score = 0.0
    for point in sample_points:
        segment = sam2_tasks.segment_from_point(sam2, image_rgb, point)
        if segment is None or segment.score < _MIN_SAM_BOX_MASK_SCORE:
            continue
        mask_ratio = segment.mask.sum() / image_area
        if mask_ratio > _MAX_HUMAN_POINT_MASK_RATIO:
            continue
        union = np.maximum(union, segment.mask)
        best_score = max(best_score, segment.score)

    if union.sum() <= 0:
        return None
    if union.sum() / image_area > _MAX_HUMAN_MASK_AREA_RATIO:
        return None
    return sam2_tasks.BoxSegment(mask=union, score=best_score)


def _segment_florence_detection(
    sam2: sam2_tasks.Sam2ModelHandle,
    image_rgb: np.ndarray,
    det,
) -> sam2_tasks.BoxSegment | None:
    image_h, image_w = image_rgb.shape[:2]
    if is_human_class(det.label) and looks_like_vehicle_bbox(
        det.bbox_xyxy, image_w, image_h
    ):
        segments = sam2_tasks.segment_from_boxes(sam2, image_rgb, [det.bbox_xyxy])
        if not segments:
            return None
        segment = segments[0]
        if segment.score < _MIN_SAM_BOX_MASK_SCORE or segment.mask.sum() <= 0:
            return None
        return segment

    if is_human_class(det.label):
        return _segment_human_detection(sam2, image_rgb, det)

    segments = sam2_tasks.segment_from_boxes(sam2, image_rgb, [det.bbox_xyxy])
    if not segments:
        return None
    segment = segments[0]
    if segment.score < _MIN_SAM_BOX_MASK_SCORE or segment.mask.sum() <= 0:
        return None
    return segment


def _sort_thing_detections(detections: list) -> list:
    """Paint vehicles before people so small human masks can sit on top of the car."""
    vehicles: list = []
    humans: list = []
    other: list = []
    for det in detections:
        if is_vehicle_class(det.label):
            vehicles.append(det)
        elif is_human_class(det.label):
            humans.append(det)
        else:
            other.append(det)
    return vehicles + other + humans


def _segments_from_florence_detections(
    sam2: sam2_tasks.Sam2ModelHandle,
    image_rgb: np.ndarray,
    detections: list,
    *,
    vehicle_mask: np.ndarray | None = None,
) -> list[tuple[Any, sam2_tasks.SegmentMask]]:
    if not detections:
        return []

    image_area = max(1, image_rgb.shape[0] * image_rgb.shape[1])
    labeled: list[tuple[Any, sam2_tasks.SegmentMask]] = []
    for det in _sort_thing_detections(detections):
        segment = _segment_florence_detection(sam2, image_rgb, det)
        if segment is None:
            continue
        if (
            vehicle_mask is not None
            and is_human_class(det.label)
            and _reject_human_mask_on_vehicle(segment.mask, vehicle_mask, image_area)
        ):
            logger.debug("Rejected %r mask overlapping vehicle region", det.label)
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
    vehicle_mask = np.zeros((image_h, image_w), dtype=np.uint8)
    vehicle_detections: list = []
    instance_masks: list[tuple[int, np.ndarray]] = []

    vehicle_categories, other_categories, human_categories = ordered_thing_categories(
        things_categories
    )

    for category in vehicle_categories + other_categories:
        class_name = str(category["name"])
        detections = detections_for_class_names(
            factory,
            image_rgb,
            [class_name],
            prompt=request.prompt,
        )
        if is_vehicle_class(class_name):
            vehicle_detections.extend(detections)
        for det, segment in _segments_from_florence_detections(
            sam2,
            image_rgb,
            detections,
        ):
            category_id = category_id_for_label(things_categories, det.label)
            if is_vehicle_class(det.label):
                vehicle_mask = np.maximum(vehicle_mask, segment.mask)
            instance_masks.append((category_id, segment.mask))

    for category in human_categories:
        class_name = str(category["name"])
        detections = detections_for_class_names(
            factory,
            image_rgb,
            [class_name],
            prompt=request.prompt,
        )
        detections = _filter_human_detections_for_vehicles(
            detections,
            vehicle_detections,
            vehicle_mask if vehicle_mask.any() else None,
        )
        image_area = max(1, image_h * image_w)
        for det, segment in _segments_from_florence_detections(
            sam2,
            image_rgb,
            detections,
            vehicle_mask=vehicle_mask if vehicle_mask.any() else None,
        ):
            if vehicle_categories and (
                looks_like_vehicle_mask(segment.mask, image_area)
                or looks_like_vehicle_bbox(det.bbox_xyxy, image_w, image_h)
            ):
                vehicle_category = primary_vehicle_category(vehicle_categories)
                if vehicle_category is None:
                    continue
                category_id = int(vehicle_category["id"])
                vehicle_mask = np.maximum(vehicle_mask, segment.mask)
                instance_masks.append((category_id, segment.mask))
                logger.info(
                    "Reclassified a %r silhouette as %r",
                    class_name,
                    vehicle_category["name"],
                )
                continue

            category_id = category_id_for_label(things_categories, det.label)
            instance_masks.append((category_id, segment.mask))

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
    if is_sam3_model(factory.config.segmentation_model or ""):
        return
    if pipeline_mode in {"instance", "detection", "semantic", "panoptic"}:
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

    vehicle_categories, _, human_categories = ordered_thing_categories(
        [{"name": str(category["name"])} for category in categories]
    )
    if vehicle_categories and human_categories:
        things_payload = [
            {"id": int(category["id"]), "name": str(category["name"])}
            for category in categories
        ]
        instance_masks = _build_sam2_thing_instances(
            factory,
            request,
            image_rgb,
            things_payload,
        )
        labeled: list[tuple[str, int, sam2_tasks.SegmentMask]] = []
        for category_id, mask in instance_masks:
            category = next(
                (item for item in categories if int(item["id"]) == category_id),
                categories[0],
            )
            label = str(category["name"])
            ys, xs = np.where(mask > 0)
            if ys.size == 0:
                continue
            x1, x2 = float(xs.min()), float(xs.max())
            y1, y2 = float(ys.min()), float(ys.max())
            labeled.append(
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
            )
        return labeled

    labeled: list[tuple[str, int, sam2_tasks.SegmentMask]] = []
    for det, segment in _segments_from_florence_detections(sam2, image_rgb, detections):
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
    detections = detections_for_class_names(
        factory,
        image_rgb,
        prompt_names,
        prompt=request.prompt,
    )
    labeled: list[tuple[str, int, sam2_tasks.SegmentMask]] = []
    if not detections:
        return labeled

    for det, segment in _segments_from_florence_detections(sam2, image_rgb, detections):
        category_id = category_id_for_label(categories, det.label)
        mask = _prepare_stuff_mask(det.label, segment.mask, image_rgb)
        if mask is None:
            continue
        ys, xs = np.where(mask > 0)
        if ys.size == 0:
            continue
        x1, x2 = float(xs.min()), float(xs.max())
        y1, y2 = float(ys.min()), float(ys.max())
        labeled.append(
            (
                det.label,
                category_id,
                sam2_tasks.SegmentMask(
                    mask=mask,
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
