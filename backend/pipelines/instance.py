from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2

from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import numpy_rgb_to_pil
from backend.ai.masks import mask_to_polygons, normalize_flat_coords
from backend.ai.sam2_tasks import segment_from_boxes
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.detection import _category_id_for_label, _detections_for_prompt, _resolve_categories
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image


def run_instance_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    categories = _resolve_categories(request)
    builder = CocoBuilder(categories)
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    if not factory.config.segmentation_model:
        raise ValueError("Instance pipeline requires segmentation_model in engine_config")

    sam2 = factory.get_sam2()

    for file_name, source_path, preloaded_bgr in items:
        bgr = preloaded_bgr if preloaded_bgr is not None else load_bgr_image(source_path)
        rgb = load_rgb_image(None, bgr)
        h, w = rgb.shape[:2]
        detections = _detections_for_prompt(factory, rgb, request, categories)
        boxes = [det.bbox_xyxy for det in detections]
        masks = segment_from_boxes(sam2, rgb, boxes)
        image_id = builder.add_image(file_name, w, h)

        image_preview: list[dict[str, Any]] = []
        for det, mask in zip(detections, masks):
            category_id = _category_id_for_label(categories, det.label)
            for poly in mask_to_polygons(mask):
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
                        "label": det.label,
                        "bbox_norm": normalize_flat_coords(
                            list(det.bbox_xyxy),
                            w,
                            h,
                        ),
                        "polygon_norm": normalize_flat_coords(poly.segmentation, w, h),
                    }
                )

        preview.append({"file_name": file_name, "annotations": image_preview})
        out_image = Path(request.output_dir) / "images" / file_name
        out_image.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out_image), bgr)
        saved_images.append(str(out_image))

    return builder, preview, saved_images
