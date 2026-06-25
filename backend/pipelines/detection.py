"""Florence-2 phrase grounding for auto-labeling pipelines.

Each prompt class is detected independently. Boxes are filtered by score,
size, and simple spatial rules for sky/ground stuff classes. Person classes
use slightly lower thresholds to keep small distant figures.
"""
from __future__ import annotations

import copy
import logging

from backend.ai.florence_tasks import Detection, numpy_rgb_to_pil, phrase_grounding
from backend.pipelines.io import save_pipeline_image
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.categories import category_id_for_label
from backend.pipelines.detection_prompts import detection_prompt_variants
from backend.pipelines.prompts import normalize_class_name, prompts_for_request
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image

logger = logging.getLogger(__name__)

# Florence + SAM 2.1 quality gates (SAM 3.1 uses its own text segmentation path).
_MIN_FLORENCE_SCORE = 0.25
_MIN_LABEL_MATCH = 0.5
_MIN_COMBINED_SCORE = 0.45
_MIN_FLORENCE_SCORE_PERSON = 0.18
_MIN_COMBINED_SCORE_PERSON = 0.30
# Relaxed gates for small / distant people; tighter NMS reduces duplicate boxes.
_MIN_BOX_SIDE_PX = 8
_MIN_BOX_AREA_RATIO = 0.0002
_MAX_BOX_AREA_RATIO = 0.95
_NMS_IOU = 0.55
_NMS_IOU_PERSON = 0.35


def _is_person_class(class_name: str) -> bool:
    name = normalize_class_name(class_name)
    return any(
        token in name
        for token in ("person", "people", "human", "pedestrian", "man", "woman")
    )


def _resolve_categories(request: PipelineRequest) -> list[dict[str, Any]]:
    if request.classes:
        return [copy.deepcopy(category) for category in request.classes]
    prompts = prompts_for_request(request)
    if prompts:
        return [{"id": index + 1, "name": name} for index, name in enumerate(prompts)]
    raise ValueError("Provide at least one class or a prompt")


def _label_match_score(returned_label: str, expected_class: str) -> float:
    returned = normalize_class_name(returned_label)
    expected = normalize_class_name(expected_class)
    if not returned:
        return 0.85
    if returned == expected:
        return 1.0
    if returned.split() == expected.split():
        return 1.0
    returned_tokens = set(returned.split())
    expected_tokens = set(expected.split())
    if returned_tokens & expected_tokens:
        return 0.8
    if expected in returned or returned in expected:
        return 0.7
    return 0.0


def _box_area_ratio(
    bbox_xyxy: tuple[float, float, float, float],
    image_w: int,
    image_h: int,
) -> float:
    x1, y1, x2, y2 = bbox_xyxy
    width = max(0.0, x2 - x1)
    height = max(0.0, y2 - y1)
    image_area = max(1, image_w * image_h)
    return (width * height) / image_area


def _is_valid_box(
    bbox_xyxy: tuple[float, float, float, float],
    image_w: int,
    image_h: int,
) -> bool:
    x1, y1, x2, y2 = bbox_xyxy
    if x2 <= x1 or y2 <= y1:
        return False
    width = x2 - x1
    height = y2 - y1
    if width < _MIN_BOX_SIDE_PX or height < _MIN_BOX_SIDE_PX:
        return False
    area_ratio = _box_area_ratio(bbox_xyxy, image_w, image_h)
    if area_ratio < _MIN_BOX_AREA_RATIO or area_ratio > _MAX_BOX_AREA_RATIO:
        return False
    if x1 >= image_w or y1 >= image_h or x2 <= 0 or y2 <= 0:
        return False
    return True


def _iou(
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


def _nms_detections(detections: list[Detection], iou_threshold: float) -> list[Detection]:
    if len(detections) <= 1:
        return detections

    ordered = sorted(detections, key=lambda item: item.score, reverse=True)
    kept: list[Detection] = []
    for candidate in ordered:
        if any(
            _iou(candidate.bbox_xyxy, kept_item.bbox_xyxy) > iou_threshold
            for kept_item in kept
        ):
            continue
        kept.append(candidate)
    return kept


def _accept_detection(
    detection: Detection,
    class_name: str,
    image_w: int,
    image_h: int,
) -> Detection | None:
    if not _is_valid_box(detection.bbox_xyxy, image_w, image_h):
        return None

    name = normalize_class_name(class_name)
    center_y = (detection.bbox_xyxy[1] + detection.bbox_xyxy[3]) / 2
    if any(token in name for token in ("sky", "cloud")) and center_y > image_h * 0.48:
        return None
    if any(
        token in name
        for token in ("road", "grass", "floor", "ground", "pavement", "asphalt")
    ) and center_y < image_h * 0.38:
        return None

    label_score = _label_match_score(detection.label, class_name)
    if label_score < _MIN_LABEL_MATCH:
        logger.debug(
            "Rejected %r for class %r (label match %.2f)",
            detection.label,
            class_name,
            label_score,
        )
        return None

    florence_score = detection.score
    min_florence = (
        _MIN_FLORENCE_SCORE_PERSON if _is_person_class(class_name) else _MIN_FLORENCE_SCORE
    )
    if florence_score < 1.0 and florence_score < min_florence:
        logger.debug(
            "Rejected %r score %.2f below Florence threshold",
            class_name,
            florence_score,
        )
        return None

    combined = florence_score * label_score
    min_combined = (
        _MIN_COMBINED_SCORE_PERSON if _is_person_class(class_name) else _MIN_COMBINED_SCORE
    )
    if combined < min_combined:
        logger.debug(
            "Rejected %r combined score %.2f",
            class_name,
            combined,
        )
        return None

    return Detection(
        label=class_name,
        bbox_xyxy=detection.bbox_xyxy,
        score=combined,
    )


def _query_variants_for_class(class_name: str) -> list[str]:
    variants: list[str] = []
    seen: set[str] = set()

    def add(query: str) -> None:
        cleaned = query.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            variants.append(cleaned)

    add(class_name)
    for variant in detection_prompt_variants(class_name):
        add(variant)
    return variants


def _detections_for_single_class(
    florence,
    pil_image,
    class_name: str,
    *,
    image_w: int,
    image_h: int,
) -> list[Detection]:
    """One Florence phrase-grounding pass per class."""
    collected: list[Detection] = []
    for query in _query_variants_for_class(class_name):
        raw = phrase_grounding(florence, pil_image, query)
        for detection in raw:
            accepted = _accept_detection(detection, class_name, image_w, image_h)
            if accepted is not None:
                collected.append(accepted)
        if collected:
            break

    nms_iou = _NMS_IOU_PERSON if _is_person_class(class_name) else _NMS_IOU
    return _nms_detections(collected, nms_iou)


def detections_for_class_names(
    factory: AIEngineFactory,
    image_rgb,
    class_names: list[str],
) -> list[Detection]:
    """Run Florence phrase grounding once per class, with score and box filtering."""
    names = [name.strip() for name in class_names if name.strip()]
    if not names:
        return []

    image_h, image_w = image_rgb.shape[:2]
    florence = factory.get_florence()
    pil_image = numpy_rgb_to_pil(image_rgb)

    merged: list[Detection] = []
    for name in names:
        merged.extend(
            _detections_for_single_class(
                florence,
                pil_image,
                name,
                image_w=image_w,
                image_h=image_h,
            )
        )
    return merged


def _detections_for_prompt(
    factory: AIEngineFactory,
    image_rgb,
    request: PipelineRequest,
    categories: list[dict[str, Any]],
) -> list[Detection]:
    class_names = [str(category["name"]) for category in categories]
    if not class_names:
        class_names = prompts_for_request(request)
    return detections_for_class_names(factory, image_rgb, class_names)


def run_detection_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Any, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    categories = _resolve_categories(request)
    builder = CocoBuilder(categories)
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    for file_name, source_path, preloaded_bgr in items:
        bgr = preloaded_bgr if preloaded_bgr is not None else load_bgr_image(source_path)
        rgb = load_rgb_image(None, bgr)
        h, w = rgb.shape[:2]
        detections = _detections_for_prompt(factory, rgb, request, categories)
        image_id = builder.add_image(file_name, w, h)

        image_preview: list[dict[str, Any]] = []
        for det in detections:
            x1, y1, x2, y2 = det.bbox_xyxy
            bbox = [float(x1), float(y1), float(x2 - x1), float(y2 - y1)]
            category_id = category_id_for_label(categories, det.label)
            builder.add_annotation(
                image_id=image_id,
                category_id=category_id,
                bbox=bbox,
                segmentation=[],
                area=float(bbox[2] * bbox[3]),
            )
            image_preview.append(
                {
                    "category_id": category_id,
                    "label": det.label,
                    "bbox_norm": [x1 / w, y1 / h, x2 / w, y2 / h],
                    "polygon_norm": [],
                }
            )

        preview.append({"file_name": file_name, "annotations": image_preview})
        saved = save_pipeline_image(request, file_name, source_path, bgr)
        if saved:
            saved_images.append(saved)

    return builder, preview, saved_images
