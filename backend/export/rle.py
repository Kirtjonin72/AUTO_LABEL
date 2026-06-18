from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.coco_helpers import image_ids_with_label_masks, iter_labeled_images
from backend.export.raster import rasterize_annotation


def binary_mask_to_rle(mask: np.ndarray) -> dict[str, Any]:
    binary = (mask > 0).astype(np.uint8)
    height, width = binary.shape
    pixels = binary.flatten(order="F")
    pixels = np.concatenate([[0], pixels, [0]])
    runs = np.where(pixels[1:] != pixels[:-1])[0] + 1
    runs[1::2] -= runs[::2]
    return {"size": [height, width], "counts": runs.astype(int).tolist()}


def export_coco_to_rle_json(coco: dict[str, Any], output_path: Path) -> dict[str, Any]:
    labeled_ids = image_ids_with_label_masks(coco)
    payload = {
        "info": dict(coco.get("info") or {}),
        "images": [
            image
            for image in coco.get("images") or []
            if int(image["id"]) in labeled_ids
        ],
        "categories": list(coco.get("categories") or []),
        "annotations": [],
    }
    for ann in coco.get("annotations") or []:
        if int(ann["image_id"]) not in labeled_ids:
            continue
        image = next(
            (im for im in coco.get("images") or [] if int(im["id"]) == int(ann["image_id"])),
            None,
        )
        if image is None:
            continue
        height = int(image["height"])
        width = int(image["width"])
        segmentation = list(ann.get("segmentation") or [])
        if segmentation:
            mask = rasterize_annotation(height, width, segmentation)
        else:
            bbox = ann.get("bbox") or []
            mask = np.zeros((height, width), dtype=np.uint8)
            if len(bbox) >= 4:
                x, y, w, h = [int(round(v)) for v in bbox[:4]]
                mask[y : y + max(h, 1), x : x + max(w, 1)] = 1
        payload["annotations"].append(
            {
                "id": int(ann["id"]),
                "image_id": int(ann["image_id"]),
                "category_id": int(ann["category_id"]),
                "bbox": list(ann.get("bbox") or []),
                "area": float(ann.get("area", 0.0)),
                "iscrowd": int(ann.get("iscrowd", 0)),
                "segmentation": binary_mask_to_rle(mask),
            }
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "path": str(output_path),
        "annotations": len(payload["annotations"]),
    }
