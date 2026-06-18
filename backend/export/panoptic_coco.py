"""Export COCO panoptic annotations (RGB segment-ID PNGs + panoptic.json).

Each labeled pixel stores a segment ID encoded across RGB channels:

    segment_id = R + G * 256 + B * 256**2

You choose the integer ID; the channels follow from the formula. ID 0 — pixel
(0, 0, 0) — is reserved for void / unlabeled. IDs must be unique within each
image and must match ``segments_info[].id`` in panoptic.json for that image.

This is not a grayscale class mask (no single-channel 1 vs 255).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.coco_helpers import iter_labeled_images
from backend.export.raster import annotation_binary_mask, build_instance_masks

# Stuff uses category_id * BASE; things use category_id * BASE + instance (1..).
_SEGMENT_ID_BASE = 1000


def _encode_panoptic_id(segment_id: int) -> tuple[int, int, int]:
    """Map a segment ID to the RGB triplet stored in the PNG."""
    segment_id = int(segment_id)
    if segment_id <= 0:
        raise ValueError("Panoptic segment IDs must be > 0 (0 is void/unlabeled)")
    red = segment_id % 256
    green = (segment_id // 256) % 256
    blue = (segment_id // 65536) % 256
    return red, green, blue


def _segment_id_for_category(category_id: int, instance_index: int = 0) -> int:
    """Common panopticapi-style ID: category * 1000 + instance (0 for merged stuff)."""
    segment_id = int(category_id) * _SEGMENT_ID_BASE + int(instance_index)
    if segment_id <= 0:
        raise ValueError(f"Invalid panoptic segment id for category {category_id}")
    return segment_id


def _panoptic_category_sets(coco: dict[str, Any]) -> tuple[set[int], set[int]]:
    info = coco.get("info")
    info_dict = info if isinstance(info, dict) else {}
    panoptic = info_dict.get("panoptic") or {}
    if not isinstance(panoptic, dict):
        panoptic = {}
    things = {int(v) for v in panoptic.get("things_category_ids") or []}
    stuff = {int(v) for v in panoptic.get("stuff_category_ids") or []}
    if things or stuff:
        return things, stuff
    categories = coco.get("categories") or []
    things = {
        int(cat["id"])
        for cat in categories
        if isinstance(cat, dict) and int(cat.get("isthing", 1)) != 0
    }
    stuff = {
        int(cat["id"])
        for cat in categories
        if isinstance(cat, dict) and int(cat.get("isthing", 1)) == 0
    }
    if things or stuff:
        return things, stuff
    all_ids = {int(cat["id"]) for cat in categories if isinstance(cat, dict)}
    return all_ids, set()


def export_coco_to_panoptic(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    things_ids, stuff_ids = _panoptic_category_sets(coco)
    panoptic_images: list[dict[str, Any]] = []
    png_written = 0

    for image in iter_labeled_images(coco):
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
        segments_info: list[dict[str, Any]] = []
        used_segment_ids: set[int] = set()
        thing_instance_by_category: dict[int, int] = {}

        def _paint_segment(
            mask: np.ndarray,
            *,
            segment_id: int,
            category_id: int,
            isthing: int,
        ) -> None:
            if segment_id in used_segment_ids:
                raise ValueError(
                    f"Duplicate panoptic segment id {segment_id} in image {image_id}"
                )
            used_segment_ids.add(segment_id)
            rgb[mask > 0] = _encode_panoptic_id(segment_id)
            segments_info.append(
                {
                    "id": segment_id,
                    "category_id": category_id,
                    "area": int(mask.sum()),
                    "iscrowd": 0,
                    "isthing": isthing,
                }
            )

        # Stuff: one segment per category (merged regions).
        for category_id in sorted(stuff_ids):
            class_mask = np.zeros((height, width), dtype=np.uint8)
            for ann in coco.get("annotations") or []:
                if int(ann["image_id"]) != image_id:
                    continue
                if int(ann["category_id"]) != category_id:
                    continue
                mask = annotation_binary_mask(
                    height,
                    width,
                    list(ann.get("segmentation") or []),
                    list(ann.get("bbox") or []),
                )
                if mask.any():
                    cv2.bitwise_or(class_mask, mask, dst=class_mask)
            if not class_mask.any():
                continue
            segment_id = _segment_id_for_category(category_id, instance_index=0)
            _paint_segment(
                class_mask,
                segment_id=segment_id,
                category_id=category_id,
                isthing=0,
            )

        # Things: one segment per annotation (instance).
        for ann_id, category_id, mask in build_instance_masks(coco, image_id, height, width):
            if category_id not in things_ids and things_ids:
                continue
            if not mask.any():
                continue
            instance_index = thing_instance_by_category.get(category_id, 0) + 1
            thing_instance_by_category[category_id] = instance_index
            segment_id = _segment_id_for_category(category_id, instance_index=instance_index)
            _paint_segment(
                mask,
                segment_id=segment_id,
                category_id=category_id,
                isthing=1,
            )

        if not segments_info:
            continue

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
        "images": [
            image
            for image in coco.get("images") or []
            if int(image["id"]) in {entry["image_id"] for entry in panoptic_images}
        ],
        "annotations": panoptic_images,
    }
    json_path = output_dir / "panoptic.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "dir": str(output_dir),
        "png_written": png_written,
        "json_path": str(json_path),
    }
