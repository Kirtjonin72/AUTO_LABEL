from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.ai.factory import AIEngineFactory
from backend.ai.masks import mask_to_polygons, normalize_flat_coords
from backend.ai.segmentation_tasks import label_semantic_prompts
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.detection import _resolve_categories
from backend.pipelines.io import save_pipeline_image
from backend.pipelines.prompts import prompts_for_request
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image


def _match_category_id(categories: list[dict[str, Any]], label: str) -> int | None:
    normalized = label.strip().lower()
    for cat in categories:
        if str(cat["name"]).strip().lower() == normalized:
            return int(cat["id"])
    for cat in categories:
        if normalized in str(cat["name"]).strip().lower():
            return int(cat["id"])
    return None


def run_semantic_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    categories = _resolve_categories(request)
    builder = CocoBuilder(categories)
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    if not factory.config.segmentation_model:
        raise ValueError("Semantic pipeline requires segmentation_model in engine_config")

    text_prompts = prompts_for_request(request)

    for file_name, source_path, preloaded_bgr in items:
        bgr = preloaded_bgr if preloaded_bgr is not None else load_bgr_image(source_path)
        rgb = load_rgb_image(None, bgr)
        h, w = rgb.shape[:2]
        image_id = builder.add_image(file_name, w, h)
        image_preview: list[dict[str, Any]] = []

        for label, category_id, segment in label_semantic_prompts(
            factory, request, rgb, categories, text_prompts
        ):
            for poly in mask_to_polygons(segment.mask):
                builder.add_annotation(
                    image_id=image_id,
                    category_id=category_id,
                    bbox=list(poly.bbox),
                    segmentation=[poly.segmentation],
                    area=poly.area,
                )
                image_preview.append(
                    {
                        "category_id": category_id,
                        "label": label,
                        "bbox_norm": normalize_flat_coords(list(segment.bbox_xyxy), w, h),
                        "polygon_norm": normalize_flat_coords(poly.segmentation, w, h),
                    }
                )

        preview.append({"file_name": file_name, "annotations": image_preview})
        saved = save_pipeline_image(request, file_name, source_path, bgr)
        if saved:
            saved_images.append(saved)

    return builder, preview, saved_images
