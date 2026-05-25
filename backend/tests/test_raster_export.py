from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.export.binary_masks import export_coco_to_binary_masks
from backend.export.raster import annotation_binary_mask, rasterize_annotation


def test_rasterize_ring_with_hole() -> None:
    mask = np.zeros((100, 100), dtype=np.uint8)
    cv2.rectangle(mask, (10, 10), (90, 90), 255, -1)
    cv2.rectangle(mask, (30, 30), (70, 70), 0, -1)

    contours, _ = cv2.findContours(
        (mask > 0).astype(np.uint8),
        cv2.RETR_CCOMP,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    segmentation = [
        contour.reshape(-1, 2).astype(float).flatten().tolist() for contour in contours
    ]

    rendered = rasterize_annotation(100, 100, segmentation)
    assert rendered.sum() == mask.sum()
    assert rendered.any()


def test_binary_masks_export_on_project_annotations() -> None:
    annotations_path = ROOT / "user_data" / "projects" / "386fa98d971b" / "annotations.json"
    if not annotations_path.is_file():
        return

    data = json.loads(annotations_path.read_text(encoding="utf-8"))
    ann = data["annotations"][0]
    image = next(item for item in data["images"] if item["id"] == ann["image_id"])
    width = int(image["width"])
    height = int(image["height"])

    rendered = annotation_binary_mask(
        height,
        width,
        list(ann.get("segmentation") or []),
        list(ann.get("bbox") or []),
    )
    assert rendered.any()

    output_dir = annotations_path.parent / "exports" / "_binary_masks_test"
    summary = export_coco_to_binary_masks(data, output_dir)
    assert summary["files_written"] > 0
    png_files = sorted(output_dir.glob("*.png"))
    assert png_files
    assert not any(path.is_dir() for path in output_dir.iterdir())
