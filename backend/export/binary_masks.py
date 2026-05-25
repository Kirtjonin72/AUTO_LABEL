from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import cv2

from backend.export.raster import build_instance_masks


def export_coco_to_binary_masks(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    files_written = 0
    image_dirs = 0
    for image in coco.get("images") or []:
        image_id = int(image["id"])
        file_name = str(image.get("file_name", ""))
        if not file_name:
            continue
        width = int(image["width"])
        height = int(image["height"])
        if width <= 0 or height <= 0:
            continue

        instance_masks = build_instance_masks(coco, image_id, height, width)
        if not instance_masks:
            continue

        image_dir = output_dir / Path(file_name).stem
        image_dir.mkdir(parents=True, exist_ok=True)
        image_dirs += 1

        for ann_id, category_id, mask in instance_masks:
            out_path = image_dir / f"ann_{ann_id}_cat_{category_id}.png"
            if not cv2.imwrite(str(out_path), mask):
                raise OSError(f"Failed to write binary mask: {out_path}")
            files_written += 1

    return {
        "dir": str(output_dir),
        "image_dirs": image_dirs,
        "files_written": files_written,
    }
