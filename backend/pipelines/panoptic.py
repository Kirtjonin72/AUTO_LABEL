from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.ai.factory import AIEngineFactory
from backend.ai.florence_tasks import numpy_rgb_to_pil, region_to_category
from backend.ai.masks import apply_instance_over_semantic, mask_to_polygons, normalize_flat_coords
from backend.ai.sam2_tasks import automatic_masks, segment_from_boxes
from backend.export.coco_builder import CocoBuilder
from backend.pipelines.detection import _category_id_for_label, _detections_for_prompt, _resolve_categories
from backend.pipelines.semantic import _match_category_id
from backend.services.types import PipelineRequest
from backend.utils.image_io import load_bgr_image, load_rgb_image


def run_panoptic_pipeline(
    factory: AIEngineFactory,
    request: PipelineRequest,
    items: list[tuple[str, Path | None, Any]],
) -> tuple[CocoBuilder, list[dict[str, Any]], list[str]]:
    categories = _resolve_categories(request)
    builder = CocoBuilder(categories)
    preview: list[dict[str, Any]] = []
    saved_images: list[str] = []

    if not factory.config.segmentation_model:
        raise ValueError("Panoptic pipeline requires segmentation_model in engine_config")

    florence = factory.get_florence()
    sam2 = factory.get_sam2()

    for file_name, source_path, preloaded_bgr in items:
        bgr = preloaded_bgr if preloaded_bgr is not None else load_bgr_image(source_path)
        rgb = load_rgb_image(None, bgr)
        h, w = rgb.shape[:2]
        pil_image = numpy_rgb_to_pil(rgb)
        image_id = builder.add_image(file_name, w, h)
        image_preview: list[dict[str, Any]] = []

        semantic_map = np.zeros((h, w), dtype=np.int32)
        semantic_segments = automatic_masks(sam2, rgb)
        for segment in semantic_segments:
            label = region_to_category(florence, pil_image, segment.bbox_xyxy)
            category_id = _match_category_id(categories, label)
            if category_id is None:
                continue
            semantic_map[segment.mask > 0] = category_id

        detections = _detections_for_prompt(factory, rgb, request, categories)
        instance_masks: list[tuple[int, np.ndarray]] = []
        if detections:
            boxes = [det.bbox_xyxy for det in detections]
            masks = segment_from_boxes(sam2, rgb, boxes)
            for det, mask in zip(detections, masks):
                category_id = _category_id_for_label(categories, det.label)
                instance_masks.append((category_id, mask))

        panoptic_map = apply_instance_over_semantic(semantic_map, instance_masks)

        for category_id in sorted(set(panoptic_map.flat) - {0}):
            class_mask = (panoptic_map == category_id).astype(np.uint8)
            label = next(
                (str(c["name"]) for c in categories if int(c["id"]) == category_id),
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
                        "bbox_norm": normalize_flat_coords(
                            [x, y, x + bw, y + bh],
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
