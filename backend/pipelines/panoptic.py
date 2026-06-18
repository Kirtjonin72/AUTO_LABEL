from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from backend.ai.factory import AIEngineFactory
from backend.ai.masks import apply_instance_over_semantic, mask_to_polygons, normalize_flat_coords
from backend.ai.segmentation_tasks import build_panoptic_layers
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.categories import resolve_panoptic_categories_for_request
from backend.pipelines.io import save_pipeline_image
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image


def run_panoptic_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    categories, things_categories, stuff_categories = resolve_panoptic_categories_for_request(
        request
    )
    builder = CocoBuilder(categories)
    builder.data.setdefault("info", {})["panoptic"] = {
        "things_category_ids": [int(category["id"]) for category in things_categories],
        "stuff_category_ids": [int(category["id"]) for category in stuff_categories],
    }
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    if not factory.config.segmentation_model:
        raise ValueError("Panoptic pipeline requires segmentation_model in engine_config")

    for file_name, source_path, preloaded_bgr in items:
        bgr = preloaded_bgr if preloaded_bgr is not None else load_bgr_image(source_path)
        rgb = load_rgb_image(None, bgr)
        h, w = rgb.shape[:2]
        image_id = builder.add_image(file_name, w, h)
        image_preview: list[dict[str, Any]] = []

        semantic_map, instance_masks = build_panoptic_layers(
            factory, request, rgb, things_categories, stuff_categories
        )
        panoptic_map = apply_instance_over_semantic(semantic_map, instance_masks)

        for category_id in sorted(int(value) for value in set(panoptic_map.flat) - {0}):
            class_mask = (panoptic_map == category_id).astype(np.uint8)
            label = next(
                (str(category["name"]) for category in categories if int(category["id"]) == category_id),
                str(category_id),
            )
            for poly in mask_to_polygons(class_mask):
                builder.add_annotation(
                    image_id=image_id,
                    category_id=category_id,
                    bbox=list(poly.bbox),
                    segmentation=[poly.segmentation],
                    area=poly.area,
                )
                x, y, bw, bh = poly.bbox
                image_preview.append(
                    {
                        "category_id": category_id,
                        "label": label,
                        "bbox_norm": normalize_flat_coords([x, y, x + bw, y + bh], w, h),
                        "polygon_norm": normalize_flat_coords(poly.segmentation, w, h),
                    }
                )

        preview.append({"file_name": file_name, "annotations": image_preview})
        saved = save_pipeline_image(request, file_name, source_path, bgr)
        if saved:
            saved_images.append(saved)

    return builder, preview, saved_images
