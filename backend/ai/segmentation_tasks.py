from __future__ import annotations

import gc
import logging
from typing import Any

import numpy as np
import torch

from backend.ai import sam2_tasks, sam3_tasks
from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import numpy_rgb_to_pil, region_to_category
from backend.ai.registry import is_sam3_model
from backend.ai.sam3_tasks import prepare_image_state, segment_from_text_on_state
from backend.pipelines.categories import category_id_for_label, find_category_id
from backend.pipelines.detection import _detections_for_prompt
from backend.services.types import PipelineRequest

logger = logging.getLogger(__name__)

_SAM2_POINT_FALLBACK = "sam2-small"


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

    boxes = [det.bbox_xyxy for det in detections]
    masks = sam2_tasks.segment_from_boxes(sam2, image_rgb, boxes)
    labeled = []
    for det, mask in zip(detections, masks):
        category_id = category_id_for_label(categories, det.label)
        x1, y1, x2, y2 = det.bbox_xyxy
        labeled.append(
            (
                det.label,
                category_id,
                sam2_tasks.SegmentMask(
                    mask=mask,
                    score=det.score,
                    bbox_xyxy=(x1, y1, x2, y2),
                    label=det.label,
                ),
            )
        )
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
    florence = factory.get_florence()
    pil_image = numpy_rgb_to_pil(image_rgb)
    labeled = []
    for segment in sam2_tasks.automatic_masks(sam2, image_rgb):
        label = region_to_category(florence, pil_image, segment.bbox_xyxy)
        category_id = find_category_id(categories, label)
        if category_id is None:
            for prompt in text_prompts:
                if prompt.strip().lower() in label.strip().lower():
                    category_id = category_id_for_label(categories, prompt)
                    label = prompt
                    break
        if category_id is None:
            continue
        labeled.append((label, category_id, segment))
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

    sam2 = factory.get_sam2()
    florence = factory.get_florence()
    pil_image = numpy_rgb_to_pil(image_rgb)
    semantic_map = np.zeros((h, w), dtype=np.int32)
    for segment in sam2_tasks.automatic_masks(sam2, image_rgb):
        try:
            label = region_to_category(florence, pil_image, segment.bbox_xyxy)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("Florence region label failed: %s", exc)
            continue
        category_id = find_category_id(stuff_categories, label)
        if category_id is None:
            continue
        _write_mask_to_map(semantic_map, segment.mask, category_id)

    detections = _detections_for_prompt(factory, image_rgb, request, things_categories)
    instance_masks = []
    if detections:
        boxes = [det.bbox_xyxy for det in detections]
        masks = sam2_tasks.segment_from_boxes(sam2, image_rgb, boxes)
        for det, mask in zip(detections, masks):
            category_id = category_id_for_label(things_categories, det.label)
            instance_masks.append((category_id, mask))

    return semantic_map, instance_masks
