from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2

from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import Detection, numpy_rgb_to_pil, open_vocabulary_detection, phrase_grounding
from backend.export.coco_builder import CocoBuilder
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image


def _resolve_categories(request: PipelineRequest) -> list[dict[str, Any]]:
    if request.classes:
        return [{"id": int(c["id"]), "name": str(c["name"])} for c in request.classes]
    if request.prompt.strip():
        return [{"id": 1, "name": request.prompt.strip()}]
    raise ValueError("Provide at least one class or a prompt")


def _category_id_for_label(categories: list[dict[str, Any]], label: str) -> int:
    normalized = label.strip().lower()
    for cat in categories:
        if str(cat["name"]).strip().lower() == normalized:
            return int(cat["id"])
    return int(categories[0]["id"])


def _detections_for_prompt(
    factory: AIEngineFactory,
    image_rgb,
    request: PipelineRequest,
    categories: list[dict[str, Any]],
) -> list[Detection]:
    florence = factory.get_florence()
    pil_image = numpy_rgb_to_pil(image_rgb)
    if request.prompt.strip():
        return phrase_grounding(florence, pil_image, request.prompt)
    class_names = [str(c["name"]) for c in categories]
    return open_vocabulary_detection(florence, pil_image, class_names)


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
            category_id = _category_id_for_label(categories, det.label)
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
        out_image = Path(request.output_dir) / "images" / file_name
        out_image.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out_image), bgr)
        saved_images.append(str(out_image))

    return builder, preview, saved_images
