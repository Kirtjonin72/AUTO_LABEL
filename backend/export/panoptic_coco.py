from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.raster import build_instance_masks, rasterize_segmentation


def _encode_panoptic_id(segment_id: int) -> tuple[int, int, int]:
    segment_id = int(segment_id)
    r = segment_id % 256
    g = (segment_id // 256) % 256
    b = (segment_id // 65536) % 256
    return r, g, b


def _decode_panoptic_id(r: int, g: int, b: int) -> int:
    return int(r + g * 256 + b * 65536)


def _panoptic_category_sets(coco: dict[str, Any]) -> tuple[set[int], set[int]]:
    info = coco.get("info") or {}
    panoptic = info.get("panoptic") or {}
    things = {int(v) for v in panoptic.get("things_category_ids") or []}
    stuff = {int(v) for v in panoptic.get("stuff_category_ids") or []}
    if things or stuff:
        return things, stuff
    # Fallback: treat every category as a thing instance.
    all_ids = {int(cat["id"]) for cat in coco.get("categories") or []}
    return all_ids, set()


def export_coco_to_panoptic(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    things_ids, stuff_ids = _panoptic_category_sets(coco)
    panoptic_images: list[dict[str, Any]] = []
    png_written = 0

    for image in coco.get("images") or []:
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
        segments_info: list[dict[str, Any]] = []
        next_segment_id = 1

        # Stuff: one segment per category (merged regions).
        for category_id in sorted(stuff_ids):
            class_mask = np.zeros((height, width), dtype=np.uint8)
            for ann in coco.get("annotations") or []:
                if int(ann["image_id"]) != image_id:
                    continue
                if int(ann["category_id"]) != category_id:
                    continue
                rasterize_segmentation(class_mask, list(ann.get("segmentation") or []))
            if not class_mask.any():
                continue
            segment_id = next_segment_id
            next_segment_id += 1
            color = _encode_panoptic_id(segment_id)
            rgb[class_mask > 0] = color
            segments_info.append(
                {
                    "id": segment_id,
                    "category_id": category_id,
                    "area": int(class_mask.sum()),
                    "iscrowd": 0,
                    "isthing": 0,
                }
            )

        # Things: one segment per annotation (instance).
        for ann_id, category_id, mask in build_instance_masks(coco, image_id, height, width):
            if category_id not in things_ids and things_ids:
                continue
            if not mask.any():
                continue
            segment_id = next_segment_id
            next_segment_id += 1
            color = _encode_panoptic_id(segment_id)
            rgb[mask > 0] = color
            segments_info.append(
                {
                    "id": segment_id,
                    "category_id": category_id,
                    "area": int(mask.sum()),
                    "iscrowd": 0,
                    "isthing": 1,
                }
            )

        png_name = f"{Path(file_name).stem}.png"
        cv2.imwrite(str(output_dir / png_name), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        png_written += 1
        panoptic_images.append(
            {
                "image_id": image_id,
                "file_name": png_name,
                "segments_info": segments_info,
            }
        )

    payload = {
        "info": dict(coco.get("info") or {}),
        "categories": list(coco.get("categories") or []),
        "images": list(coco.get("images") or []),
        "annotations": panoptic_images,
    }
    json_path = output_dir / "panoptic.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "dir": str(output_dir),
        "png_written": png_written,
        "json_path": str(json_path),
    }
