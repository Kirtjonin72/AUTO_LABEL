from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.export.raster import build_instance_masks


def export_coco_to_binary_masks(
    coco: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    files_written = 0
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

        stem = Path(file_name).stem
        out_path = output_dir / f"{stem}.png"

        if len(instance_masks) == 1:
            mask = instance_masks[0][2]
        else:
            indexed = np.zeros((height, width), dtype=np.uint16)
            for index, (_, _, mask) in enumerate(instance_masks, start=1):
                indexed[mask > 0] = index
            mask = indexed

        if mask.dtype != np.uint8:
            if int(mask.max(initial=0)) <= 255:
                mask = mask.astype(np.uint8)
            else:
                if not cv2.imwrite(str(out_path), mask.astype(np.uint16)):
                    raise OSError(f"Failed to write binary mask: {out_path}")
                files_written += 1
                continue

        if not cv2.imwrite(str(out_path), mask):
            raise OSError(f"Failed to write binary mask: {out_path}")
        files_written += 1

    return {
        "dir": str(output_dir),
        "files_written": files_written,
    }
